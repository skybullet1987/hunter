"""PCL-187 regression tests:
1. Signed-boundary adjacent crypto range conflict guard (`_range_contracts_share_directional_boundary`
   and `_find_cross_date_same_strike_conflicts` in `graduated_tournament_live_executor.py`):
   - Blocks adjacent opposite-side crypto range buckets sharing a boundary strike `K` with the SAME
     directional payoff jump sign (exact Dec 15 live incident: `7681552` ETH `$1,400-$1,500 YES` +
     `7681549` ETH `$1,300-$1,400 NO` both jump `+1` across `$1,400` and lose 100% simultaneously on
     `[$1,300, $1,400]`; symmetric bearish mirror `YES [a, K]` + `NO [K, b]` both jump `-1` across `K`).
   - Blocks nested same-side ranges sharing a boundary strike (e.g. `YES [1200, 1400]` + `YES [1300, 1400]`).
   - Preserves `PCL-081` / `PCL-123` / `PCL-180` parity: mutually exclusive adjacent `NO+NO` wings,
     wider-band adjacent `YES+YES` ranges, opposite-side exact-range hedges, non-adjacent ranges,
     different assets, range-vs-single-strike separation, partial-TP dust stubs, and hedged complete sets.
2. Clean `T4C_MIDRANGE_DERIBIT_IV_SKEW` fast-fail re-arm preserving the `2026-12-15` `00:00 UTC`
   Bucket-2 daily loss breaker (`POL-30`):
   - Bumping ONLY `live_sleeve_reset_entry_ts["T4C_MIDRANGE_DERIBIT_IV_SKEW"] = 1797358800.0` while
     keeping `live_sleeve_reset_entry_ts["BARBELL_T4C_DERIBIT_SKEW"] = 1797120000.0` clears the
     `07:10 UTC` fast-fail latch (`ts=1797318626.28`) while keeping today's `GRAD_TOURN_DAILY_LOSS_CAP_REACHED`
     (`dd=7.74/6.22:2026-12-15`) 100% armed until `2026-12-16T00:00:00Z`, then resumes `T4C` cleanly at
     UTC rollover with the `3`-loss fast-fail breaker intact.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
import types
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402, F401

from src.paa_os.permissions import PermissionGate  # noqa: E402
from src.polymarket_research.graduated_tournament_live_executor import (  # noqa: E402
    _evaluate_track_fast_fail_auto_pause,
    _find_cross_date_same_strike_conflicts,
    _range_contracts_share_directional_boundary,
    step_v14_graduated_tournament_orchestrator,
)
from src.polymarket_research.holistic_strategy_governance import DEFAULT_HOLISTIC_CONFIG  # noqa: E402
from src.polymarket_research.stage_c_zero_loss_velocity import (  # noqa: E402
    evaluate_r1_and_faml_daily_loss_breaker,
)

PCL187_T4C_FAST_FAIL_RESET_TS = 1797358800.0  # 2026-12-15T18:20:00Z
V11_T4C_SLEEVE_RESET_TS = 1797120000.0  # 2026-12-13T00:00:00Z


def _obk(
    bid_px: float,
    ask_px: float,
    now_ts: float,
    sz: float = 200.0,
    tick: float = 0.01,
) -> dict:
    return {
        "bids": [{"price": f"{bid_px:.4f}", "size": f"{sz:.1f}"}],
        "asks": [{"price": f"{ask_px:.4f}", "size": f"{sz:.1f}"}],
        "tick_size": f"{tick:.4f}",
        "_ws_ts": now_ts,
    }


class _PCL187StubExecutor:
    def __init__(self, *, bankroll: float = 125.0) -> None:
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
    *,
    bankroll: float = 124.49,
    closed_positions: list | None = None,
    paused_tracks: dict | None = None,
    open_positions: dict | None = None,
    quotes: dict | None = None,
    enable_daily_breaker: bool = False,
    **cfg_overrides,
) -> tuple[types.SimpleNamespace, _PCL187StubExecutor]:
    ex = _PCL187StubExecutor(bankroll=bankroll)
    rb = {
        "enable_barbell_graduated_live": True,
        "enable_directional_graduated_live": False,
        "enable_r1_daily_loss_breaker": enable_daily_breaker,
        "barbell_enforce_maker_only_bucket2": True,
        "barbell_crypto_convex_max_tte_days": 2.0,
        "barbell_t2c_max_tte_days": 3.5,
        "barbell_t5_max_tte_days": 2.0,
        "barbell_graduated_tracks": [
            "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "T2C_DERIBIT_IV_AND_MACRO_LADDERS",
            "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV",
        ],
        "graduated_wave1_allowed_barbell_tracks": [
            "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "T2C_DERIBIT_IV_AND_MACRO_LADDERS",
            "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV",
        ],
        "wave2_deferred_barbell_tracks": [],
        "barbell_max_open_slots": 12,
        "barbell_max_resting_quotes": 10,
        "barbell_max_open_nav_pct": 0.45,
        "barbell_canary_max_nav_pct": 0.06,
        "barbell_track_nav_pct_overrides": {"T4C_MIDRANGE_DERIBIT_IV_SKEW": 0.09},
        "non_r0_max_per_factor_direction_usd": 200.0,
        "non_r0_max_per_factor_direction_nav_pct": 0.16,
        "barbell_net_delta_crypto_cap_usd": 200.0,
        "barbell_net_delta_crypto_cap_nav_pct": 0.16,
        "non_r0_max_per_macro_factor_usd": 500.0,
        "non_r0_max_per_macro_factor_nav_pct": 0.45,
        "non_r0_max_total_open_exposure_usd": 500.0,
        "non_r0_max_total_open_exposure_nav_pct": 0.45,
        "graduated_tournament_daily_net_loss_nav_pct": 0.05,
        "graduated_tournament_daily_gross_loss_nav_pct": 0.08,
        "graduated_tournament_max_daily_losses_per_sleeve": 3,
        "graduated_track_fast_fail_max_drawdown_usd": 6.0,
        "graduated_track_fast_fail_max_consecutive_losses": 3,
        "graduated_minor_salvage_strike_exempt_usd": 1.0,
        "graduated_minor_salvage_strike_exempt_nav_pct": 0.0075,
        "gatling_fast_gun_reserve_usd": 15.0,
        "live_sleeve_reset_entry_ts": {
            "T4C_MIDRANGE_DERIBIT_IV_SKEW": PCL187_T4C_FAST_FAIL_RESET_TS,
            "BARBELL_T4C_DERIBIT_SKEW": V11_T4C_SLEEVE_RESET_TS,
        },
    }
    rb.update(cfg_overrides)
    harv = types.SimpleNamespace(
        dry_run=True,
        executor=ex,
        state_path=None,
        live_bankroll=bankroll,
        _last_known_collateral=bankroll,
        reconciled_nav_usd=bankroll,
        total_account_equity=bankroll,
        current_equity_tier="HYPER_GROWTH",
        active_positions={},
        pending_entry_intents={},
        closed_positions=list(closed_positions or []),
        _spot_cache={"ETH": (1415.0, 1797379260.0), "BTC": (46800.0, 1797379260.0)},
        risk_halt=False,
        global_halt=False,
        global_halt_reasons=[],
        holistic_config={"riskless_boxes": rb},
        _riskless_boxes_cfg=rb,
        _grad_tourn_hydrated=True,
        _grad_tourn_active_quotes=dict(quotes or {}),
        _grad_tourn_open_positions=dict(open_positions or {}),
        _grad_tourn_seen_signal_ids={},
        _grad_tourn_tp_cancel_cd={},
        _grad_tourn_early_exit_lockouts={},
        _grad_tourn_auto_paused_tracks=dict(paused_tracks or {}),
    )
    return harv, ex


class TestPCL187AdjacentRangeBoundaryAndT4CRearm(unittest.TestCase):
    def test_01_signed_boundary_range_conflict_matrix(self) -> None:
        # Exact Dec 15 live double-dip: NO [1300, 1400] + YES [1400, 1500] both jump +1 across $1,400
        self.assertTrue(_range_contracts_share_directional_boundary(1300.0, 1400.0, "NO", 1400.0, 1500.0, "YES"))
        self.assertTrue(_range_contracts_share_directional_boundary(1400.0, 1500.0, "YES", 1300.0, 1400.0, "NO"))
        # Symmetric bearish mirror: YES [44000, 46000] + NO [46000, 48000] both jump -1 across $46,000
        self.assertTrue(_range_contracts_share_directional_boundary(44000.0, 46000.0, "YES", 46000.0, 48000.0, "NO"))
        self.assertTrue(_range_contracts_share_directional_boundary(46000.0, 48000.0, "NO", 44000.0, 46000.0, "YES"))
        # Exact same range + same side (PCL-081)
        self.assertTrue(_range_contracts_share_directional_boundary(1300.0, 1400.0, "NO", 1300.0, 1400.0, "NO"))
        # Nested same-side sharing boundary (weekly + daily)
        self.assertTrue(_range_contracts_share_directional_boundary(1200.0, 1400.0, "YES", 1300.0, 1400.0, "YES"))
        self.assertTrue(_range_contracts_share_directional_boundary(1300.0, 1500.0, "NO", 1300.0, 1400.0, "NO"))

        # Allowed non-conflicting combinations (opposite jump sign or disjoint):
        # 1. Adjacent same-side NO+NO (mutually exclusive wings; PCL-081 invariant)
        self.assertFalse(_range_contracts_share_directional_boundary(1300.0, 1400.0, "NO", 1400.0, 1500.0, "NO"))
        # 2. Adjacent same-side YES+YES (wider band [1300, 1500]; cancelling jump at $1,400)
        self.assertFalse(_range_contracts_share_directional_boundary(1300.0, 1400.0, "YES", 1400.0, 1500.0, "YES"))
        # 3. Same range opposite-side hedge (NO + YES)
        self.assertFalse(_range_contracts_share_directional_boundary(1300.0, 1400.0, "NO", 1300.0, 1400.0, "YES"))
        # 4. Non-adjacent disjoint ranges
        self.assertFalse(_range_contracts_share_directional_boundary(1200.0, 1300.0, "NO", 1400.0, 1500.0, "YES"))
        # 5. Degenerate / invalid bounds
        self.assertFalse(_range_contracts_share_directional_boundary(1400.0, 1400.0, "NO", 1400.0, 1500.0, "YES"))
        self.assertFalse(_range_contracts_share_directional_boundary(0.0, 1400.0, "NO", 1400.0, 1500.0, "YES"))

    def test_02_orchestrator_blocks_same_cycle_and_open_adjacent_eth_range_double_dip(self) -> None:
        now_f = 1797379260.0  # 2026-12-16T00:01:00Z
        harv, _ex = _mk_harv(bankroll=180.0, enable_daily_breaker=False)
        sig_7681552 = {
            "source": "BARBELL",
            "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "signal_id": "sig_eth_1400_1500_yes",
            "emitted_ts": now_f,
            "market_id": "7681552",
            "condition_id": "0x" + "a1" * 32,
            "event_id": "1529425",
            "question": "Will the price of Ethereum be between $1,400 and $1,500 on December 16?",
            "side": "YES",
            "token_id": "TOK_7681552_YES",
            "p_side_model": 0.56,
            "execution_mode": "POST_ONLY_MAKER",
            "end_ts": now_f + 17 * 3600.0,
            "_override_book": _obk(0.43, 0.45, now_f),
        }
        sig_7681549 = {
            "source": "BARBELL",
            "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "signal_id": "sig_eth_1300_1400_no",
            "emitted_ts": now_f,
            "market_id": "7681549",
            "condition_id": "0x" + "a2" * 32,
            "event_id": "1529425",
            "question": "Will the price of Ethereum be between $1,300 and $1,400 on December 16?",
            "side": "NO",
            "token_id": "TOK_7681549_NO",
            "p_side_model": 0.62,
            "execution_mode": "POST_ONLY_MAKER",
            "end_ts": now_f + 17 * 3600.0,
            "_override_book": _obk(0.50, 0.52, now_f),
        }
        # Different asset (BTC) and adjacent same-side YES [1300, 1400] (opposite boundary jump) stay allowed!
        sig_btc_ok = {
            "source": "BARBELL",
            "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "signal_id": "sig_btc_46_48_yes",
            "emitted_ts": now_f,
            "market_id": "7681509",
            "condition_id": "0x" + "a3" * 32,
            "event_id": "1529424",
            "question": "Will the price of Bitcoin be between $46,000 and $48,000 on December 16?",
            "side": "YES",
            "token_id": "TOK_7681509_YES",
            "p_side_model": 0.49,
            "execution_mode": "POST_ONLY_MAKER",
            "end_ts": now_f + 17 * 3600.0,
            "_override_book": _obk(0.36, 0.38, now_f),
        }

        res = step_v14_graduated_tournament_orchestrator(
            harv,
            now_ts=now_f,
            signals_override=[sig_7681552, sig_7681549, sig_btc_ok],
        )
        self.assertIn("7681552", harv._grad_tourn_active_quotes)
        self.assertNotIn("7681549", harv._grad_tourn_active_quotes)
        self.assertIn("7681509", harv._grad_tourn_active_quotes)
        cap_acts = [a for a in res["actions"] if a.get("action") == "CROSS_DATE_SAME_STRIKE_CAP"]
        self.assertEqual(len(cap_acts), 1)
        self.assertEqual(cap_acts[0]["market_id"], "7681549")
        self.assertEqual(cap_acts[0]["existing_market_ids"], ["7681552"])

    def test_03_exemptions_preserved_for_dust_hedged_and_single_strike(self) -> None:
        harv, _ = _mk_harv()
        cand_eth_1300_1400_no = ("ETH", 1300.0, 1400.0, True, "NO")

        # 1. Partial-TP dust stub (<5 sh, <=$2.50) remains exempt (PCL-123)
        dust_pos = {
            "7681552": {
                "market_id": "7681552",
                "side": "YES",
                "question": "Will the price of Ethereum be between $1,400 and $1,500 on December 15?",
                "remaining_shares": 2.0,
                "remaining_cost_basis": 0.88,
                "status": "POSITION_CONFIRMED",
            }
        }
        self.assertEqual(
            _find_cross_date_same_strike_conflicts(harv, dust_pos, {}, cand_eth_1300_1400_no, exclude_mid="7681549"),
            [],
        )

        # 2. Hedged complete-set pending merge remains exempt (PCL-180)
        hedged_pos = {
            "7681552": {
                "market_id": "7681552",
                "side": "YES",
                "question": "Will the price of Ethereum be between $1,400 and $1,500 on December 15?",
                "shares": 12.0,
                "_pending_comp_merge_shares": 12.0,
                "remaining_shares": 12.0,
                "remaining_cost_basis": 5.28,
                "status": "POSITION_CONFIRMED",
                "exit_order_status": "PENDING_COMPLEMENT_MERGE",
            }
        }
        self.assertEqual(
            _find_cross_date_same_strike_conflicts(harv, hedged_pos, {}, cand_eth_1300_1400_no, exclude_mid="7681549"),
            [],
        )

        # 3. Single-strike contract does not collide with range contract (PCL-081)
        single_pos = {
            "7505457": {
                "market_id": "7505457",
                "side": "YES",
                "question": "Will the price of Ethereum be above $1,400 on December 15?",
                "remaining_shares": 10.0,
                "remaining_cost_basis": 5.0,
                "status": "POSITION_CONFIRMED",
            }
        }
        self.assertEqual(
            _find_cross_date_same_strike_conflicts(harv, single_pos, {}, cand_eth_1300_1400_no, exclude_mid="7681549"),
            [],
        )

    def test_04_t4c_rearm_clears_fast_fail_latch_without_bypassing_daily_breaker(self) -> None:
        disk_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        ok, viols = PermissionGate().inspect_config_envelope(DEFAULT_HOLISTIC_CONFIG, disk_cfg)
        self.assertTrue(ok, f"PermissionGate rejected PCL-187 config: {viols}")
        self.assertEqual(viols, [])

        for mp in (
            disk_cfg["riskless_boxes"]["live_sleeve_reset_entry_ts"],
            DEFAULT_HOLISTIC_CONFIG["riskless_boxes"]["live_sleeve_reset_entry_ts"],
        ):
            self.assertAlmostEqual(float(mp["T4C_MIDRANGE_DERIBIT_IV_SKEW"]), PCL187_T4C_FAST_FAIL_RESET_TS, places=1)
            self.assertAlmostEqual(float(mp["BARBELL_T4C_DERIBIT_SKEW"]), V11_T4C_SLEEVE_RESET_TS, places=1)

        # Replay exact 2026-12-15 live closed trades (-$7.74 Bucket-2 net vs $6.22 cap) + latched T4C pause
        closed_dec15 = [
            {"trade_id": "t1", "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW", "sleeve": "BARBELL_T4C_DERIBIT_SKEW", "entry_ts": 1797287697.8, "exit_ts": 1797308028.5, "notional_usd": 8.61, "net_pnl_usd": -2.70029, "won": False, "close_reason": "GRAD_TOURN:NEG_EV_SALVAGE_MAKER_PARTIAL"},
            {"trade_id": "t2", "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW", "sleeve": "BARBELL_T4C_DERIBIT_SKEW", "entry_ts": 1797287654.6, "exit_ts": 1797308126.3, "notional_usd": 6.60, "net_pnl_usd": -2.40, "won": False, "close_reason": "GRAD_TOURN:NEG_EV_SALVAGE_MAKER"},
            {"trade_id": "t3", "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW", "sleeve": "BARBELL_T4C_DERIBIT_SKEW", "entry_ts": 1797287697.8, "exit_ts": 1797308126.3, "notional_usd": 0.06, "net_pnl_usd": -0.019711, "won": False, "close_reason": "GRAD_TOURN:NEG_EV_SALVAGE_MAKER"},
            {"trade_id": "t4", "track_id": "T2C_DERIBIT_IV_AND_MACRO_LADDERS", "sleeve": "BARBELL_T2C_DERIBIT_IV", "entry_ts": 1797269912.0, "exit_ts": 1797310860.8, "notional_usd": 5.00, "net_pnl_usd": 0.52, "won": True, "close_reason": "GRAD_TOURN:EARLY_TP_MAKER_FILLED"},
            {"trade_id": "t5", "track_id": "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV", "sleeve": "BARBELL_T5G_BARRIER_REFL", "entry_ts": 1797289509.3, "exit_ts": 1797312140.3, "notional_usd": 3.06, "net_pnl_usd": -3.06, "won": False, "close_reason": "GRAD_TOURN:SETTLED_LOSS"},
            {"trade_id": "t6", "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW", "sleeve": "BARBELL_T4C_DERIBIT_SKEW", "entry_ts": 1797287654.6, "exit_ts": 1797318626.3, "notional_usd": 4.44, "net_pnl_usd": -3.00, "won": False, "close_reason": "GRAD_TOURN:NEG_EV_SALVAGE_MAKER"},
            {"trade_id": "t7", "track_id": "T2C_DERIBIT_IV_AND_MACRO_LADDERS", "sleeve": "BARBELL_T2C_DERIBIT_IV", "entry_ts": 1797287287.0, "exit_ts": 1797345688.0, "notional_usd": 5.00, "net_pnl_usd": 0.515, "won": True, "close_reason": "GRAD_TOURN:EARLY_TP_MAKER_FILLED"},
            {"trade_id": "t8", "track_id": "T2C_DERIBIT_IV_AND_MACRO_LADDERS", "sleeve": "BARBELL_T2C_DERIBIT_IV", "entry_ts": 1797290161.0, "exit_ts": 1797346312.0, "notional_usd": 5.00, "net_pnl_usd": 0.3079, "won": True, "close_reason": "GRAD_TOURN:EARLY_TP_MAKER_FILLED"},
            {"trade_id": "t9", "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW", "sleeve": "BARBELL_T4C_DERIBIT_SKEW", "entry_ts": 1797306217.3, "exit_ts": 1797347791.9, "notional_usd": 3.50, "net_pnl_usd": 2.10, "won": True, "close_reason": "GRAD_TOURN:EARLY_TP_MAKER_FILLED"},
        ]
        harv, _ = _mk_harv(
            bankroll=124.49,
            closed_positions=closed_dec15,
            paused_tracks={
                "T4C_MIDRANGE_DERIBIT_IV_SKEW": {
                    "reason": "TRACK_FAST_FAIL_CONSECUTIVE_LOSSES:T4C_MIDRANGE_DERIBIT_IV_SKEW:losses=3>=3",
                    "ts": 1797318626.2814515,
                    "net_pnl_usd": 1.686629,
                    "consecutive_losses": 3,
                    "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
                }
            },
            enable_daily_breaker=True,
        )

        # A. Same UTC day (2026-12-15T18:30:00Z): fast-fail latch clears, daily breaker STAYS TRIPPED!
        same_day_ts = 1797359400.0
        latch_res = _evaluate_track_fast_fail_auto_pause(
            harv,
            "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "BARBELL_T4C_DERIBIT_SKEW",
            harv._riskless_boxes_cfg,
            now_ts=same_day_ts,
        )
        self.assertIsNone(latch_res)
        self.assertNotIn("T4C_MIDRANGE_DERIBIT_IV_SKEW", harv._grad_tourn_auto_paused_tracks)

        brk_t4c = evaluate_r1_and_faml_daily_loss_breaker(
            harv, harv._riskless_boxes_cfg, sleeve="BARBELL_T4C_DERIBIT_SKEW", now_ts=same_day_ts
        )
        brk_t2c = evaluate_r1_and_faml_daily_loss_breaker(
            harv, harv._riskless_boxes_cfg, sleeve="BARBELL_T2C_DERIBIT_IV", now_ts=same_day_ts
        )
        self.assertIsNotNone(brk_t4c)
        self.assertIn("GRAD_TOURN_DAILY_LOSS_CAP_REACHED", str(brk_t4c))
        self.assertIsNotNone(brk_t2c)
        self.assertIn("GRAD_TOURN_DAILY_LOSS_CAP_REACHED", str(brk_t2c))

        # B. Next UTC day (2026-12-16T00:01:00Z): daily breaker resets cleanly and T4C resumes!
        next_day_ts = 1797379260.0
        self.assertIsNone(
            evaluate_r1_and_faml_daily_loss_breaker(
                harv, harv._riskless_boxes_cfg, sleeve="BARBELL_T4C_DERIBIT_SKEW", now_ts=next_day_ts
            )
        )
        # C. 3 NEW post-reset T4C losses immediately re-latch fast-fail (risk control 100% intact)
        for i in range(3):
            harv.closed_positions.append(
                {
                    "trade_id": f"post_reset_loss_{i}",
                    "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                    "sleeve": "BARBELL_T4C_DERIBIT_SKEW",
                    "entry_ts": next_day_ts + i * 120.0,
                    "exit_ts": next_day_ts + i * 120.0 + 60.0,
                    "notional_usd": 4.0,
                    "net_pnl_usd": -1.50,
                    "won": False,
                    "close_reason": "GRAD_TOURN:NEG_EV_SALVAGE_MAKER",
                }
            )
        relatch = _evaluate_track_fast_fail_auto_pause(
            harv,
            "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "BARBELL_T4C_DERIBIT_SKEW",
            harv._riskless_boxes_cfg,
            now_ts=next_day_ts + 500.0,
        )
        self.assertIsNotNone(relatch)
        self.assertIn("TRACK_FAST_FAIL_CONSECUTIVE_LOSSES", str(relatch.get("reason")))


if __name__ == "__main__":
    unittest.main()
