"""PCL-136 regression tests:
1. Fix 1 (`T4C` Post-Triage Auto-Pause Unblock):
   - `live_sleeve_reset_entry_ts` sets `T4C_MIDRANGE_DERIBIT_IV_SKEW = 1796936600.0` and
     `BARBELL_T4C_DERIBIT_SKEW = 1796936600.0` in both disk config and `DEFAULT_HOLISTIC_CONFIG`,
     passing `PermissionGate.inspect_config_envelope == (True, [])`.
   - Pre-overhaul `1796936499.4714074` fast-fail latch and pre-reset `T4C` losses (including legacy
     archive rows missing `entry_ts` whose `exit_ts < 1796936600.0`) are cleared cleanly, while new
     post-`1796936600.0` consecutive losses immediately re-trip the `2`-loss / `$6.00` fast-fail breaker.
2. Fix 2 (`T8D` Match-Start Effective TTE vs Polymarket `+7d` Rain-Delay `endDate`):
   - `BarbellShadowArena._emit_generic_barbell_live_signal` computes effective match completion
     `tte_days` (`game_start_ts + 4h/5h` or `<= 0.25d` in-play `POST_SET1_BO3`) when Gamma `endDate`
     is `+7.08d` out (`<= 14.5d` rain-delay horizon), while preserving raw `end_ts` for settlement.
   - `step_v14_graduated_tournament_orchestrator` admits today/tomorrow `T8D` `POST_ONLY_MAKER`
     signals with `+7.08d` `end_ts` under `barbell_t5_max_tte_days = 2.0`, while rejecting `> 2.0d`
     `game_start_ts` matches and `> 14.5d` season futures.
   - `_signal_capital_velocity_score` uses effective in-play `tte_days * 24` rather than `+7d` `end_ts`.
3. Fix 3 (`BARBELL_DN_SMILE` & `< $0.25` Cheap OTM `BURIED_WALL` `$100` Notional Floor):
   - `DELTA_NEUTRAL_CRYPTO_SMILE_PAIR` (`delta_neutral_pair=True`) and `< $0.25` OTM wing quotes hold
     FIFO queue priority against `$34-$60` sub-cent queues (`320 sh @ $0.107 = $34.24 < $100.0`),
     cancel on `>= $100.0` walls (`1000 sh @ $0.107 = $107.00`), and preserve `$30.0` wall cancellation
     on `>= $0.25` single-leg quotes.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402, F401

from scripts.barbell_shadow_arena import BarbellShadowArena  # noqa: E402
from src.paa_os.permissions import PermissionGate  # noqa: E402
from src.polymarket_research.graduated_tournament_live_executor import (  # noqa: E402
    _evaluate_track_fast_fail_auto_pause,
    compute_signal_velocity_score,
    step_v14_graduated_tournament_orchestrator,
)
from src.polymarket_research.holistic_strategy_governance import DEFAULT_HOLISTIC_CONFIG  # noqa: E402


def _obk(bid_lvls: list[tuple[float, float]], ask_lvls: list[tuple[float, float]], now_ts: float, tick: float = 0.001) -> dict:
    return {
        "bids": [{"price": str(p), "size": str(s)} for p, s in bid_lvls],
        "asks": [{"price": str(p), "size": str(s)} for p, s in ask_lvls],
        "tick_size": str(tick),
        "_ws_ts": now_ts,
    }


class _PCL136StubExecutor:
    def __init__(self, *, bankroll: float = 135.0) -> None:
        self.dry_run = True
        self.bankroll = bankroll
        self.maker_posts: list[dict] = []
        self.canceled: list[str] = []

    def get_collateral_balance(self, force_refresh: bool = False) -> float:
        return self.bankroll

    def get_token_order_version(self, tok: str) -> int:
        return 2

    def get_market_fee_params(self, cid: str, tok: str | None = None):
        return (0.0, 1.0)

    def get_order_status(self, oid: str):
        return {"status": "LIVE", "size_matched": 0.0}

    def get_order_fill_summary(self, oid: str, tok: str = ""):
        return None

    def cancel_order(self, oid: str, **kwargs):
        self.canceled.append(str(oid))
        return {"is_canceled": True, "outcome": "CANCELED", "matched": 0.0}

    def release_inventory(self, token_id: str = "", size: float = 0.0, reservation_id: str | None = None):
        return None

    def reserve_inventory(self, token_id: str, size: float, reservation_id: str | None = None):
        return reservation_id or "RES_1"

    def post_maker_entry_order(self, **kwargs):
        self.maker_posts.append(dict(kwargs))
        oid = f"MKR_{len(self.maker_posts)}"
        return {
            "success": True,
            "order_id": oid,
            "orderID": oid,
            "price": kwargs.get("price"),
            "shares": kwargs.get("size"),
        }


def _mk_harv(
    bankroll: float = 135.0,
    *,
    quotes: dict | None = None,
    closed_positions: list | None = None,
    paused_tracks: dict | None = None,
    state_path: Path | None = None,
    **cfg_overrides,
) -> tuple[types.SimpleNamespace, _PCL136StubExecutor]:
    ex = _PCL136StubExecutor(bankroll=bankroll)
    rb = {
        "enable_barbell_graduated_live": True,
        "enable_directional_graduated_live": False,
        "enable_r1_daily_loss_breaker": False,
        "barbell_t5_max_tte_days": 2.0,
        "barbell_graduated_tracks": [
            "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV",
            "DELTA_NEUTRAL_CRYPTO_SMILE_PAIR",
        ],
        "graduated_wave1_allowed_barbell_tracks": [
            "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV",
            "DELTA_NEUTRAL_CRYPTO_SMILE_PAIR",
        ],
        "wave2_deferred_barbell_tracks": [],
        "barbell_max_open_slots": 12,
        "barbell_max_resting_quotes": 12,
        "barbell_max_open_nav_pct": 0.45,
        "barbell_canary_max_nav_pct": 0.06,
        "non_r0_max_per_factor_direction_usd": 24.0,
        "barbell_net_delta_crypto_cap_usd": 16.0,
        "non_r0_max_per_factor_range_usd": 12.0,
        "non_r0_max_per_macro_factor_usd": 48.0,
        "non_r0_max_total_open_exposure_usd": 90.0,
        "graduated_daily_max_net_loss_usd": 8.0,
        "graduated_daily_max_gross_loss_usd": 14.0,
        "graduated_daily_max_losses_per_sleeve": 3,
        "graduated_track_fast_fail_max_drawdown_usd": 6.0,
        "graduated_track_fast_fail_max_consecutive_losses": 2,
        "gatling_fast_gun_reserve_usd": 15.0,
        "live_sleeve_reset_entry_ts": {
            "T4C_MIDRANGE_DERIBIT_IV_SKEW": 1796936600.0,
            "BARBELL_T4C_DERIBIT_SKEW": 1796936600.0,
        },
    }
    rb.update(cfg_overrides)
    harv = types.SimpleNamespace(
        dry_run=True,
        executor=ex,
        state_path=str(state_path) if state_path is not None else None,
        live_bankroll=bankroll,
        _last_known_collateral=bankroll,
        reconciled_nav_usd=bankroll,
        total_account_equity=bankroll,
        current_equity_tier="HYPER_GROWTH",
        active_positions={},
        pending_entry_intents={},
        closed_positions=list(closed_positions or []),
        _spot_cache={},
        risk_halt=False,
        global_halt=False,
        global_halt_reasons=[],
        holistic_config={"riskless_boxes": rb},
        _riskless_boxes_cfg=rb,
        _grad_tourn_hydrated=True,
        _grad_tourn_active_quotes=quotes if quotes is not None else {},
        _grad_tourn_open_positions={},
        _grad_tourn_seen_signal_ids={},
        _grad_tourn_tp_cancel_cd={},
        _grad_tourn_early_exit_lockouts={},
        _grad_tourn_auto_paused_tracks=dict(paused_tracks or {}),
    )
    return harv, ex


class TestPCL136T4CUnpauseT8DMatchTTEAndDNWall(unittest.TestCase):
    def test_01_t4c_reset_clears_triage_latch_and_keeps_fast_fail_armed(self) -> None:
        disk_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        ok, viols = PermissionGate().inspect_config_envelope(DEFAULT_HOLISTIC_CONFIG, disk_cfg)
        self.assertTrue(ok, f"PermissionGate rejected PCL-136 config: {viols}")
        self.assertEqual(viols, [])

        rst_disk = disk_cfg["riskless_boxes"]["live_sleeve_reset_entry_ts"]
        rst_def = DEFAULT_HOLISTIC_CONFIG["riskless_boxes"]["live_sleeve_reset_entry_ts"]
        for mp in (rst_disk, rst_def):
            self.assertAlmostEqual(float(mp["T4C_MIDRANGE_DERIBIT_IV_SKEW"]), 1797358800.0, places=1)
            self.assertAlmostEqual(float(mp["BARBELL_T4C_DERIBIT_SKEW"]), 1797120000.0, places=1)

        with tempfile.TemporaryDirectory() as td:
            st_p = Path(td) / "live_harvester_state.json"
            arch_p = Path(td) / "closed_positions_archive.jsonl"
            st_p.write_text("{}", encoding="utf-8")
            # Include a legacy archive row missing entry_ts (entry_ts=0) settled at boot triage 1796936499.47
            arch_rows = [
                {
                    "trade_id": "arch_missing_entry",
                    "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                    "sleeve": "BARBELL_T4C_DERIBIT_SKEW",
                    "entry_ts": 0.0,
                    "exit_ts": 1796936499.4714074,
                    "net_pnl_usd": -4.03,
                },
                {
                    "trade_id": "arch_pre_reset_2",
                    "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                    "sleeve": "BARBELL_T4C_DERIBIT_SKEW",
                    "entry_ts": 1796914098.8,
                    "exit_ts": 1796936499.4714074,
                    "net_pnl_usd": -5.22,
                },
            ]
            arch_p.write_text("\n".join(json.dumps(r) for r in arch_rows) + "\n", encoding="utf-8")

            pre_closed = [
                {
                    "trade_id": f"triage_{i}",
                    "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                    "sleeve": "BARBELL_T4C_DERIBIT_SKEW",
                    "entry_ts": 1796831000.0 + i * 100.0,
                    "exit_ts": 1796936499.4714074,
                    "net_pnl_usd": -2.50,
                }
                for i in range(3)
            ]
            harv, _ = _mk_harv(
                closed_positions=pre_closed,
                paused_tracks={
                    "T4C_MIDRANGE_DERIBIT_IV_SKEW": {
                        "reason": "TRACK_FAST_FAIL_CONSECUTIVE_LOSSES:T4C_MIDRANGE_DERIBIT_IV_SKEW:losses=5>=2",
                        "ts": 1796936499.4714074,
                        "net_pnl_usd": -0.38,
                        "consecutive_losses": 5,
                        "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
                    }
                },
                state_path=st_p,
            )
            now_f = 1797125000.0
            latch_res = _evaluate_track_fast_fail_auto_pause(
                harv,
                "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                "BARBELL_T4C_DERIBIT_SKEW",
                harv._riskless_boxes_cfg,
                now_ts=now_f,
            )
            self.assertIsNone(latch_res, f"Expected T4C triage latch cleared, got: {latch_res}")
            self.assertNotIn("T4C_MIDRANGE_DERIBIT_IV_SKEW", harv._grad_tourn_auto_paused_tracks)

            # Two new post-reset losses MUST immediately re-trip the fast-fail breaker!
            harv.closed_positions.extend(
                [
                    {
                        "trade_id": "post_loss_1",
                        "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                        "sleeve": "BARBELL_T4C_DERIBIT_SKEW",
                        "entry_ts": 1797120400.0,
                        "exit_ts": 1797121000.0,
                        "net_pnl_usd": -1.40,
                    },
                    {
                        "trade_id": "post_loss_2",
                        "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                        "sleeve": "BARBELL_T4C_DERIBIT_SKEW",
                        "entry_ts": 1797122000.0,
                        "exit_ts": 1797123000.0,
                        "net_pnl_usd": -1.55,
                    },
                ]
            )
            latch_post = _evaluate_track_fast_fail_auto_pause(
                harv,
                "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                "BARBELL_T4C_DERIBIT_SKEW",
                harv._riskless_boxes_cfg,
                now_ts=now_f,
            )
            self.assertIsNotNone(latch_post)
            self.assertIn(
                "TRACK_FAST_FAIL_CONSECUTIVE_LOSSES:T4C_MIDRANGE_DERIBIT_IV_SKEW:losses=2>=2",
                str((latch_post or {}).get("reason", "")),
            )

    def test_02_t8d_match_start_effective_tte_in_arena_and_executor(self) -> None:
        now_f = 1796950800.0
        rain_delay_end_ts = now_f + 7.08 * 86400.0
        rain_delay_iso = datetime.fromtimestamp(rain_delay_end_ts, tz=timezone.utc).isoformat().replace("+00:00", "Z")
        gs_soon = now_f + 10.0 * 3600.0  # match starts in 10h

        with tempfile.TemporaryDirectory() as td:
            arena = BarbellShadowArena(out_dir=Path(td))
            emitted: list[tuple[str, dict]] = []
            arena._emit_live_graduated_signal = lambda tid, payload, ts: emitted.append((tid, dict(payload)))  # type: ignore[method-assign]

            m_tennis = {
                "id": "7698811",
                "conditionId": "0xcid_7698811",
                "question": "Set Handicap: Player A (-1.5) vs Player B (+1.5)",
                "endDate": rain_delay_iso,
                "feesEnabled": True,
                "feeType": "zero_fees",
                "negRisk": False,
            }
            cand_pre = {
                "market_id": "7698811",
                "sub_engine": "TTREE_PRE_BO3_HC_A_M15",
                "side": "YES",
                "execution_mode": "POST_ONLY_MAKER",
                "limit_px": 0.44,
                "p_model": 0.495,
                "p_yes_fair": 0.515,
                "edge_bps": 410.0,
                "notional_usd": 6.0,
                "quote_ttl_sec": 600.0,
            }
            arena._emit_generic_barbell_live_signal(
                "T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV",
                sig_prefix="BB_T8D",
                cand=cand_pre,
                m=m_tennis,
                eid="ev_tennis_1",
                tok="TOK_T8D_1",
                category="sports",
                now_ts=now_f,
                execution_mode="POST_ONLY_MAKER",
                game_start_ts=gs_soon,
                allow_inplay=False,
            )
            self.assertEqual(len(emitted), 1)
            _, sig_pre = emitted[0]
            # 10h kickoff + 4h Bo3 duration = 14h = 0.58d (NOT 7.08d!), while raw end_ts stays +7.08d
            self.assertLessEqual(float(sig_pre["tte_days"]), 0.65)
            self.assertAlmostEqual(float(sig_pre["end_ts"]), rain_delay_end_ts, delta=2.0)
            self.assertAlmostEqual(float(sig_pre["game_start_ts"]), gs_soon, delta=1.0)

            # In-play POST_SET1_BO3 also emits <= 0.25d effective TTE despite +7.08d Gamma endDate
            emitted.clear()
            cand_inp = dict(cand_pre, sub_engine="TTREE_POST_SET1_BO3_OVER_25")
            arena._emit_generic_barbell_live_signal(
                "T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV",
                sig_prefix="BB_T8D",
                cand=cand_inp,
                m=m_tennis,
                eid="ev_tennis_1",
                tok="TOK_T8D_2",
                category="sports",
                now_ts=now_f,
                execution_mode="POST_ONLY_MAKER",
                game_start_ts=0.0,
                allow_inplay=True,
            )
            self.assertEqual(len(emitted), 1)
            self.assertLessEqual(float(emitted[0][1]["tte_days"]), 0.25)

        # Velocity score for in-play T8D uses ~4h effective tte_days rather than 170h rain-delay end_ts
        vel_inp = compute_signal_velocity_score(
            {"edge_bps": 410.0, "allow_inplay": True, "tte_days": 0.17, "end_ts": rain_delay_end_ts, "execution_mode": "POST_ONLY_MAKER"},
            now_f,
        )
        self.assertGreater(vel_inp, 180.0)

        # Live executor accepts +7.08d end_ts when game_start_ts is +10h (even if legacy signal had tte_days=7.08)
        sig_live_ok = {
            "source": "BARBELL",
            "track_id": "T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV",
            "sub_engine": "TTREE_PRE_BO3_HC_A_M15",
            "signal_id": "BB_T8D_7698811_YES",
            "emitted_ts": now_f - 2.0,
            "market_id": "7698811",
            "condition_id": "0xcid_7698811",
            "event_id": "ev_tennis_1",
            "token_id": "TOK_T8D_1",
            "side": "YES",
            "order_version": 2,
            "execution_mode": "POST_ONLY_MAKER",
            "limit_px": 0.44,
            "p_side_model": 0.495,
            "edge_bps": 410.0,
            "tte_days": 7.08,
            "end_ts": rain_delay_end_ts,
            "game_start_ts": gs_soon,
            "fee_rate": 0.0,
            "fee_exponent": 1.0,
            "suggested_notional_usd": 6.0,
            "question": "Set Handicap: Player A (-1.5) vs Player B (+1.5)",
            "_override_book": _obk([(0.44, 50.0)], [(0.47, 60.0)], now_f, tick=0.01),
        }
        harv_ok, ex_ok = _mk_harv()
        step_v14_graduated_tournament_orchestrator(harv_ok, now_ts=now_f, signals_override=[sig_live_ok])
        self.assertEqual(len(ex_ok.maker_posts), 1)

        # Far-dated kickoff (60h = 2.5d > 2.0d cap) or season future (+30d raw end_ts) MUST still be rejected
        sig_far_gs = dict(sig_live_ok, signal_id="BB_T8D_FAR_GS", market_id="7698812", game_start_ts=now_f + 60.0 * 3600.0)
        sig_future = dict(sig_live_ok, signal_id="BB_T8D_FUT", market_id="7698813", end_ts=now_f + 30.0 * 86400.0)
        harv_rej, ex_rej = _mk_harv()
        step_v14_graduated_tournament_orchestrator(harv_rej, now_ts=now_f, signals_override=[sig_far_gs, sig_future])
        self.assertEqual(len(ex_rej.maker_posts), 0)

    def test_03_dn_smile_and_cheap_otm_buried_wall_100usd_floor(self) -> None:
        now_f = 1796950800.0
        # 1) DELTA_NEUTRAL_CRYPTO_SMILE_PAIR @ $0.104 with 320 sh @ $0.107 ahead ($34.24 < $100.0, 0.3c < 1.5c) -> HOLD FIFO!
        dn_quote = {
            "source": "BARBELL",
            "market_id": "M_DN_1",
            "token_id": "TOK_DN_L1",
            "side": "YES",
            "track_id": "DELTA_NEUTRAL_CRYPTO_SMILE_PAIR",
            "live_sleeve": "BARBELL_DN_SMILE",
            "order_id": "OID_DN_1",
            "limit_px": 0.104,
            "shares": 30.0,
            "p_side_model": 0.145,
            "ttl_sec": 900.0,
            "quoted_ts": now_f - 20.0,
            "end_ts": now_f + 28800.0,
            "delta_neutral_pair": True,
            "hedge_ratio": 1.0,
            "legs": [
                {"market_id": "M_DN_1", "token_id": "TOK_DN_L1", "shares": 30.0, "p_cons": 0.145},
                {
                    "market_id": "M_DN_2",
                    "token_id": "TOK_DN_L2",
                    "shares": 30.0,
                    "p_cons": 0.210,
                    "fee_rate": 0.0,
                    "fee_exponent": 1.0,
                    "_override_book": _obk([(0.17, 200.0)], [(0.18, 200.0)], now_f, tick=0.01),
                },
            ],
            "_override_book": _obk([(0.107, 320.0), (0.104, 30.0)], [(0.118, 250.0)], now_f, tick=0.001),
        }
        harv_dn, ex_dn = _mk_harv(quotes={"M_DN_1": dict(dn_quote)})
        res_dn = step_v14_graduated_tournament_orchestrator(harv_dn, now_ts=now_f, signals_override=[])
        self.assertEqual(ex_dn.canceled, [], f"DN_SMILE should hold FIFO against $34.24 queue: {res_dn}")

        # 2) Same DN_SMILE quote facing a genuine >= $100 wall (1000 sh @ $0.107 = $107.00) -> cancels as BURIED_WALL_1000SH
        dn_big_wall = dict(
            dn_quote,
            order_id="OID_DN_BIG",
            _override_book=_obk([(0.107, 1000.0), (0.104, 30.0)], [(0.118, 250.0)], now_f, tick=0.001),
        )
        harv_big, ex_big = _mk_harv(quotes={"M_DN_1": dn_big_wall})
        res_big = step_v14_graduated_tournament_orchestrator(harv_big, now_ts=now_f, signals_override=[])
        self.assertEqual(ex_big.canceled, ["OID_DN_BIG"])
        self.assertTrue(any(a.get("reason") == "BURIED_WALL_1000SH" for a in res_big.get("actions", [])))

        # 3) Standard >= $0.25 single-leg quote @ $0.60 with 56 sh @ $0.61 ($34.16 >= $30.00) still cancels immediately
        std_quote = {
            "source": "BARBELL",
            "market_id": "M_STD_60",
            "token_id": "TOK_STD_60",
            "side": "YES",
            "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
            "order_id": "OID_STD_60",
            "limit_px": 0.60,
            "shares": 10.0,
            "p_side_model": 0.68,
            "ttl_sec": 900.0,
            "quoted_ts": now_f - 20.0,
            "end_ts": now_f + 28800.0,
            "_override_book": _obk([(0.61, 56.0), (0.60, 10.0)], [(0.64, 100.0)], now_f, tick=0.01),
        }
        harv_std, ex_std = _mk_harv(quotes={"M_STD_60": std_quote})
        res_std = step_v14_graduated_tournament_orchestrator(harv_std, now_ts=now_f, signals_override=[])
        self.assertEqual(ex_std.canceled, ["OID_STD_60"])
        self.assertTrue(any(a.get("reason") == "BURIED_WALL_56SH" for a in res_std.get("actions", [])))


if __name__ == "__main__":
    unittest.main()
