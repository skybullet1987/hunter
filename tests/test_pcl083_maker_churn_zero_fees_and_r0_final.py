"""
PCL-083 Regression Suite:
  1. Live Maker FIFO Queue Preservation (`graduated_tournament_live_executor.py`):
     - Prevents T5B self-outbid binary-complement ping-pong flip churn (`YES <-> NO` every 60s on
       markets like `7577470`) while continuing to cancel immediately on genuine edge erosion,
       opposite `TAKER` signals, cross-track conflicts, or `R0` box tracks.
     - Preserves 1-tick (`<0.015`) thin-queue (`<50sh`) maker orders at 65s instead of destructive
       60s cancel-repost churn (`7642147`), while keeping instant cancel on `>=2`-tick drops and
       `>=50sh` queue walls, and logs `[V14 MAKER_QUOTE_CANCELED]` with explicit `reason`.
  2. Wave-6 `R0` `zero_fees` + `feesEnabled=True` Phantom 500 bps Fix (`r0_shadow_tournament_models.py`):
     - Resolves `fees_enabled=True, fee_type="zero_fees"` and `fee_schedule={"rate": 0}` cleanly
       to `(0.0, 1.0, 0.0, "zero_fee")` matching Polymarket Gamma/CLOB truth, while keeping
       stringified `"none"` fail-closed at `500 bps`.
     - Unblocks `R0_11` Ornn / `R0_08` / `R0_13..R0_17` pairs previously crushed by phantom `500 bps`.
  3. Deterministic `R0_27..R0_31` `50 bps` (`<= 0.995`) Edge & ESPN `STATUS_FINAL` Wiring:
     - Aligns `R0_27..R0_31` deterministic settlement floor locks to `50 bps` (`<= 0.995`).
     - Retains `STATUS_FINAL` -> `game_state="FINAL"` in `fetch_espn_sports_snapshot` with zero extra
       HTTP requests (`len(fetched_urls) == 3`) and feeds cleanly into `R0_31`.
"""

from __future__ import annotations

import logging
from pathlib import Path
import sys as _sys
import types
import unittest
from unittest import mock

_REPO_ROOT_PCL083 = str(Path(__file__).resolve().parents[1])
if _REPO_ROOT_PCL083 not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_PCL083)
import tests  # noqa: F401

import scripts.barbell_shadow_arena as bsa
from scripts.barbell_shadow_arena import (
    L2BookSnapshot,
    fetch_espn_sports_snapshot,
    match_game_to_event_title,
    parse_ornn_market_question,
    parse_temp_bucket_with_tails_c,
    extract_question_date_ymd,
    resolve_sports_outcome0_sharp_prob,
    GLOBAL_WEATHER_STATIONS,
)
from scripts.deploy_polymarket_live import DEPLOY_MANIFEST, LOCAL_DEPLOYED_MODELS_QA_GATE
from src.paa_os.permissions import PermissionGate
from src.polymarket_research.execution_control_plane import UnifiedExecutionCoordinator
from src.polymarket_research.graduated_tournament_live_executor import (
    logger as _gtle_logger,
    step_v14_graduated_tournament_orchestrator,
)
from src.polymarket_research.r0_shadow_tournament_models import (
    evaluate_r0_11_ornn_strike_monotonicity,
    evaluate_r0_30_metar_strict_exceeded_locks,
    evaluate_r0_31_official_final_scoreboard_bonds,
    evaluate_r0_deterministic_single_leg_lock,
    evaluate_r0_multi_leg_box,
    resolve_r0_fee_params,
)


class _PCL083StubExecutor:
    def __init__(self, *, bankroll: float = 250.0, dry_run: bool = True) -> None:
        self.dry_run = dry_run
        self.bankroll = bankroll
        self.maker_posts: list[dict] = []
        self.canceled: list[str] = []
        self.released: list[str] = []
        self.reserved: list[tuple] = []
        self.order_statuses: dict[str, dict] = {}

    def get_collateral_balance(self, force_refresh: bool = False) -> float:
        return self.bankroll

    def get_token_order_version(self, tok: str) -> int:
        return 2

    def get_market_fee_params(self, cid: str, tok: str | None = None):
        return (0.0, 1.0)

    def get_order_status(self, oid: str):
        st = self.order_statuses.get(oid)
        return dict(st) if isinstance(st, dict) else {"status": "LIVE", "size_matched": 0.0}

    def get_order_fill_summary(self, oid: str, tok: str = ""):
        return None

    def cancel_order(self, oid: str, **kwargs):
        self.canceled.append(oid)
        return {"is_canceled": True, "outcome": "CANCELED", "matched": 0.0}

    def release_inventory(self, token_id: str = "", size: float = 0.0, reservation_id: str | None = None):
        if reservation_id:
            self.released.append(reservation_id)

    def reserve_inventory(self, token_id: str, size: float, reservation_id: str | None = None):
        self.reserved.append((token_id, float(size), reservation_id))

    def post_maker_entry_order(self, **kw):
        self.maker_posts.append(dict(kw))
        return {"success": True, "order_id": f"OID_083_{len(self.maker_posts)}"}


def _mk_harv_083(bankroll: float = 220.0) -> tuple[types.SimpleNamespace, _PCL083StubExecutor]:
    ex = _PCL083StubExecutor(bankroll=bankroll, dry_run=True)
    rb = {
        "enable_barbell_graduated_live": True,
        "enable_directional_graduated_live": False,
        "barbell_graduated_tracks": [
            "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
            "T4G_ESPORTS_BO3_MATH_RV",
            "R0_01_CRYPTO_STRICT_STRIKE_LADDER_DOMINANCE",
        ],
        "graduated_wave1_allowed_barbell_tracks": [
            "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
            "T4G_ESPORTS_BO3_MATH_RV",
            "R0_01_CRYPTO_STRICT_STRIKE_LADDER_DOMINANCE",
        ],
        "wave2_deferred_barbell_tracks": [],
        "barbell_canary_max_nav_pct": 0.052,
        "barbell_max_open_nav_pct": 0.65,
        "barbell_max_open_slots": 16,
        "barbell_max_resting_quotes": 12,
        "barbell_t5b_max_resting_quotes": 6,
        "enable_r1_daily_loss_breaker": False,
        "non_r0_max_per_factor_direction_usd": 60.0,
        "non_r0_max_per_factor_direction_nav_pct": 0.30,
        "non_r0_max_per_macro_factor_usd": 100.0,
        "non_r0_max_per_macro_factor_nav_pct": 0.45,
        "non_r0_max_total_open_exposure_usd": 160.0,
        "gatling_fast_gun_reserve_usd": 15.0,
    }
    harv = types.SimpleNamespace(
        dry_run=True,
        executor=ex,
        live_bankroll=bankroll,
        _last_known_collateral=bankroll,
        reconciled_nav_usd=bankroll,
        total_account_equity=bankroll,
        current_equity_tier="HYPER_GROWTH",
        active_positions={},
        pending_entry_intents={},
        closed_positions=[],
        risk_halt=False,
        global_halt=False,
        global_halt_reasons=[],
        holistic_config={"riskless_boxes": rb},
        _riskless_boxes_cfg=rb,
        _grad_tourn_hydrated=True,
        _grad_tourn_active_quotes={},
        _grad_tourn_open_positions={},
        _grad_tourn_seen_signal_ids={},
        _grad_tourn_auto_paused_tracks={},
        save_state=lambda: None,
    )
    harv.control_plane = UnifiedExecutionCoordinator(harv)
    return harv, ex


def _bk(tok: str, bb: float, ba: float, sz: float = 200.0, ts: float = 1_800_000_000.0) -> L2BookSnapshot:
    return L2BookSnapshot(
        token_id=tok,
        bids=[(round(bb, 4), sz)],
        asks=[(round(ba, 4), sz)],
        ts=ts,
    )


class TestPCL083MakerChurnZeroFeesAndR0Final(unittest.TestCase):
    def test_01_t5b_self_outbid_binary_complement_preserves_queue_while_real_reversal_cancels(self) -> None:
        now_f = 1_800_000_000.0
        harv, ex = _mk_harv_083(bankroll=220.0)

        # Replay mkt=7577470: resting T5B BUY YES @ 0.75 (stepped in from 0.74->0.75).
        sig_yes = {
            "source": "BARBELL",
            "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
            "signal_id": "sig_syn_yes",
            "emitted_ts": now_f,
            "market_id": "7577470",
            "condition_id": "0x7577",
            "event_id": "EV_DOTA",
            "factor_key": "KMKR:KXDOTA2GAME:SYN_HOK",
            "question": "Dota 2: Team Synapse vs Hokori",
            "side": "YES",
            "token_id": "TOK_SYN_YES",
            "order_version": 2,
            "p_side_model": 0.77,
            "limit_px": 0.74,
            "execution_mode": "POST_ONLY_MAKER",
            "game_start_ts": now_f + 7200.0,
            "end_ts": now_f + 14400.0,
            "suggested_notional_usd": 5.0,
            "_override_book": {"bids": [{"price": "0.74", "size": "20"}], "asks": [{"price": "0.80", "size": "20"}], "_ws_ts": now_f},
        }
        res_post = step_v14_graduated_tournament_orchestrator(harv, now_ts=now_f, signals_override=[sig_yes])
        self.assertEqual([a["action"] for a in res_post["actions"]], ["MAKER_QUOTE_POSTED"])
        self.assertAlmostEqual(harv._grad_tourn_active_quotes["7577470"]["limit_px"], 0.75, places=3)
        oid_yes = harv._grad_tourn_active_quotes["7577470"]["order_id"]

        # 60s later: our own 0.75 YES order makes YES L1=0.75 (edge 0.765-0.75=1.5c < 2c), so T5B emits
        # opposite POST_ONLY_MAKER BUY NO @ 0.21 with p_side_model=0.235 -> implied YES=0.765 (+1.5c >= 0.8c).
        # Resting YES @ 0.75 MUST stay alive (0 cancels, 0 repost churn)!
        harv._grad_tourn_active_quotes["7577470"]["_override_book"] = {
            "bids": [{"price": "0.75", "size": "5"}],
            "asks": [{"price": "0.80", "size": "20"}],
            "_ws_ts": now_f + 60.0,
        }
        sig_opp_keep = {
            **sig_yes,
            "signal_id": "sig_syn_no_pingpong",
            "emitted_ts": now_f + 60.0,
            "side": "NO",
            "token_id": "TOK_SYN_NO",
            "p_side_model": 0.235,
            "limit_px": 0.21,
            "_override_book": {"bids": [{"price": "0.20", "size": "20"}], "asks": [{"price": "0.25", "size": "5"}], "_ws_ts": now_f + 60.0},
        }
        res_keep = step_v14_graduated_tournament_orchestrator(harv, now_ts=now_f + 60.0, signals_override=[sig_opp_keep])
        self.assertEqual(res_keep["actions"], [])
        self.assertEqual(ex.canceled, [])
        self.assertIn("7577470", harv._grad_tourn_active_quotes)
        self.assertEqual(len(ex.maker_posts), 1)

        # Set quote_ttl_sec=900 on resting quote (mirrors T5B config TTL override) and test renewal cleanly.
        harv._grad_tourn_active_quotes["7577470"]["quote_ttl_sec"] = 900.0
        # At 920s (> 900s TTL), valid complement signal renews TTL cleanly in-place!
        sig_opp_ttl = {**sig_opp_keep, "signal_id": "sig_syn_no_ttl", "emitted_ts": now_f + 920.0}
        harv._grad_tourn_active_quotes["7577470"]["_override_book"]["_ws_ts"] = now_f + 920.0
        res_ttl = step_v14_graduated_tournament_orchestrator(harv, now_ts=now_f + 920.0, signals_override=[sig_opp_ttl])
        self.assertIn("MAKER_QUOTE_TTL_RENEWED", [a["action"] for a in res_ttl["actions"]])
        self.assertEqual(ex.canceled, [])
        self.assertAlmostEqual(harv._grad_tourn_active_quotes["7577470"]["quoted_ts"], now_f + 920.0, places=2)

        # Real adverse reversal: opposite signal has p_side_model=0.35 (implied YES=0.65 < 0.75) -> cancels immediately!
        sig_opp_real = {
            **sig_opp_keep,
            "signal_id": "sig_syn_no_real_rev",
            "emitted_ts": now_f + 940.0,
            "p_side_model": 0.35,
        }
        harv._grad_tourn_active_quotes["7577470"]["_override_book"]["_ws_ts"] = now_f + 940.0
        with self.assertLogs(_gtle_logger, level="INFO") as cm:
            res_rev = step_v14_graduated_tournament_orchestrator(harv, now_ts=now_f + 940.0, signals_override=[sig_opp_real])
        self.assertEqual([a["action"] for a in res_rev["actions"]], ["MAKER_QUOTE_CANCELED"])
        self.assertEqual(res_rev["actions"][0]["reason"], "ADVERSE_OPP_SIGNAL")
        self.assertEqual(ex.canceled, [oid_yes])
        self.assertTrue(any("MAKER_QUOTE_CANCELED" in ln and "ADVERSE_OPP_SIGNAL" in ln for ln in cm.output))

        # Opposite TAKER signal MUST always trigger adverse cancel even if implied p slightly > limit.
        harv2, ex2 = _mk_harv_083(bankroll=220.0)
        harv2._grad_tourn_active_quotes["7577470"] = {
            "source": "BARBELL",
            "market_id": "7577470",
            "token_id": "TOK_SYN_YES",
            "side": "YES",
            "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
            "live_sleeve": "BARBELL_T5B_KALSHI_MACRO_MKR",
            "order_id": "OID_TKR_TST",
            "limit_px": 0.75,
            "shares": 6.0,
            "ttl_sec": 900.0,
            "quoted_ts": now_f,
            "end_ts": now_f + 14400.0,
            "game_start_ts": now_f + 7200.0,
            "_override_book": {"bids": [{"price": "0.75", "size": "10"}], "asks": [{"price": "0.80", "size": "10"}], "_ws_ts": now_f + 20.0},
        }
        sig_opp_taker = {
            **sig_opp_keep,
            "signal_id": "sig_opp_taker",
            "emitted_ts": now_f + 20.0,
            "execution_mode": "TAKER",
            "p_side_model": 0.235,
        }
        res_tkr = step_v14_graduated_tournament_orchestrator(harv2, now_ts=now_f + 20.0, signals_override=[sig_opp_taker])
        self.assertEqual([a["action"] for a in res_tkr["actions"]], ["MAKER_QUOTE_CANCELED"])
        self.assertEqual(res_tkr["actions"][0]["reason"], "ADVERSE_OPP_SIGNAL")
        self.assertEqual(ex2.canceled, ["OID_TKR_TST"])

    def test_02_micro_buried_thin_queue_spared_at_65s_while_wall_and_2ticks_cancel_immediately(self) -> None:
        now_f = 1_800_000_000.0
        harv, ex = _mk_harv_083(bankroll=220.0)
        harv._grad_tourn_active_quotes["7642147"] = {
            "source": "BARBELL",
            "market_id": "7642147",
            "token_id": "TOK_WBT",
            "side": "YES",
            "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
            "live_sleeve": "BARBELL_T5B_KALSHI_MACRO_MKR",
            "order_id": "OID_7642147",
            "limit_px": 0.79,
            "shares": 7.0,
            "ttl_sec": 900.0,
            "quoted_ts": now_f,
            "end_ts": now_f + 14400.0,
            "game_start_ts": now_f + 7200.0,
            "_override_book": {
                "bids": [{"price": "0.80", "size": "10.0"}, {"price": "0.79", "size": "25.0"}],
                "asks": [{"price": "0.84", "size": "50.0"}],
                "_ws_ts": now_f + 65.0,
            },
        }
        # 65s old, only 1 tick below L1 (0.79 vs 0.80), only 10sh ahead (<15sh / <50sh): NO cancel churn!
        res_65 = step_v14_graduated_tournament_orchestrator(harv, now_ts=now_f + 65.0, signals_override=[])
        self.assertEqual(res_65["actions"], [])
        self.assertEqual(ex.canceled, [])

        # At +250s (185s >= 180s since first 1-tick buried observation at +65s, with >=15sh ahead):
        # releases cleanly as BURIED_STALE_185S.
        harv._grad_tourn_active_quotes["7642147"]["_override_book"] = {
            "bids": [{"price": "0.80", "size": "20.0"}],
            "asks": [{"price": "0.84", "size": "50.0"}],
            "_ws_ts": now_f + 250.0,
        }
        res_190 = step_v14_graduated_tournament_orchestrator(harv, now_ts=now_f + 250.0, signals_override=[])
        self.assertEqual([a["action"] for a in res_190["actions"]], ["MAKER_QUOTE_CANCELED_BURIED"])
        self.assertEqual(res_190["actions"][0]["reason"], "BURIED_STALE_185S")
        self.assertEqual(ex.canceled, ["OID_7642147"])

        # Instant cancel at +5s when >=50sh wall appears 1c above!
        harv._grad_tourn_active_quotes["M_WALL"] = {
            "source": "BARBELL",
            "market_id": "M_WALL",
            "token_id": "TOK_WALL",
            "side": "YES",
            "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
            "live_sleeve": "BARBELL_T5B_KALSHI_MACRO_MKR",
            "order_id": "OID_WALL",
            "limit_px": 0.79,
            "shares": 7.0,
            "ttl_sec": 900.0,
            "quoted_ts": now_f,
            "end_ts": now_f + 14400.0,
            "game_start_ts": now_f + 7200.0,
            "_override_book": {
                "bids": [{"price": "0.80", "size": "55.0"}],
                "asks": [{"price": "0.84", "size": "50.0"}],
                "_ws_ts": now_f + 5.0,
            },
        }
        res_wall = step_v14_graduated_tournament_orchestrator(harv, now_ts=now_f + 5.0, signals_override=[])
        self.assertEqual([a["action"] for a in res_wall["actions"]], ["MAKER_QUOTE_CANCELED_BURIED"])
        self.assertEqual(res_wall["actions"][0]["reason"], "BURIED_WALL_55SH")

    def test_03_resolve_r0_zero_fees_with_fees_enabled_true_and_ornn_unlock(self) -> None:
        # Polymarket Gamma sets feesEnabled=True + feeType="zero_fees" + feeSchedule={"rate": 0}.
        self.assertEqual(
            resolve_r0_fee_params(fees_enabled=True, fee_type="zero_fees"),
            (0.0, 1.0, 0.0, "zero_fee"),
        )
        self.assertEqual(
            resolve_r0_fee_params(fees_enabled=True, fee_type="zero_fee", fee_schedule={"rate": 0, "exponent": 1}),
            (0.0, 1.0, 0.0, "zero_fee"),
        )
        # Stringified "none" with fees_enabled=True STILL stays conservative (500 bps general_fees)!
        rate_none, _, _, ft_none = resolve_r0_fee_params(fees_enabled=True, fee_type="none")
        self.assertAlmostEqual(rate_none, 0.05, places=6)
        self.assertEqual(ft_none, "general_fees")

        # End-to-end R0_11 Ornn strike pair at 0.486 + 0.496 = 0.982 with Gamma feesEnabled=True, feeType="zero_fees"
        # Previously FAILED due to phantom 500 bps fee + 0.985 cap; now SUCCEEDS as 0%-fee R0_TAKER_BOX!
        now_ts = 1_796_600_000.0
        ornn_ev = [
            {
                "id": "ev_ornn_zf",
                "title": "H100 average rental price in December 2026?",
                "endDate": "2026-12-31T23:59:59Z",
                "markets": [
                    {
                        "id": "o_lo",
                        "conditionId": "0xo_lo",
                        "question": "Will the average Ornn H100 rental price in December 2026 be above $2.80?",
                        "outcomes": '["Yes", "No"]',
                        "clobTokenIds": '["yo_lo", "no_lo"]',
                        "feesEnabled": True,
                        "feeType": "zero_fees",
                        "endDate": "2026-12-31T23:59:59Z",
                        "acceptingOrders": True,
                        "closed": False,
                    },
                    {
                        "id": "o_hi",
                        "conditionId": "0xo_hi",
                        "question": "Will the average Ornn H100 rental price in December 2026 be above $3.00?",
                        "outcomes": '["Yes", "No"]',
                        "clobTokenIds": '["yo_hi", "no_hi"]',
                        "feesEnabled": True,
                        "feeType": "zero_fees",
                        "endDate": "2026-12-31T23:59:59Z",
                        "acceptingOrders": True,
                        "closed": False,
                    },
                ],
            }
        ]
        books = {
            "yo_lo": _bk("yo_lo", 0.48, 0.486, sz=200.0, ts=now_ts),
            "no_lo": _bk("no_lo", 0.51, 0.520, sz=200.0, ts=now_ts),
            "yo_hi": _bk("yo_hi", 0.49, 0.504, sz=200.0, ts=now_ts),
            "no_hi": _bk("no_hi", 0.49, 0.496, sz=200.0, ts=now_ts),
        }
        r11 = evaluate_r0_11_ornn_strike_monotonicity(
            ornn_ev, books, now_ts=now_ts, parse_ornn_q_fn=parse_ornn_market_question
        )
        self.assertEqual(len(r11), 1)
        self.assertEqual(r11[0]["execution_mode"], "R0_TAKER_BOX")
        self.assertLess(r11[0]["entry_px"], 0.990)

    def test_04_r0_deterministic_50bps_clinch_and_espn_status_final_ingestion(self) -> None:
        now_ts = 1_796_650_000.0

        # 1. R0_30 METAR deterministic clinch at best_ask=0.993 (eff=0.9945, 55 bps edge; previously blocked by 80 bps)
        wx_m = {
            "id": "wx_0994",
            "conditionId": "0xwx994",
            "question": "Will the highest temperature in Tokyo be 12°C or below on December 7?",
            "outcomes": '["Yes", "No"]',
            "clobTokenIds": '["ywx994", "nwx994"]',
            "feesEnabled": True,
            "feeType": "zero_fees",
            "endDate": "2026-12-07T23:59:59Z",
            "resolutionSource": "https://aviationweather.gov/api/data/metar?ids=RJTT",
            "acceptingOrders": True,
            "closed": False,
        }
        obs = {
            "RJTT": {
                "2026-12-07": {
                    "max_c": 14.2,
                    "second_max_c": 14.0,
                    "latest_c": 14.0,
                    "local_hour": 15.0,
                    "obs_count": 4,
                    "has_maintenance_flag": False,
                }
            }
        }
        bks = {
            "ywx994": _bk("ywx994", 0.005, 0.007, sz=200.0, ts=now_ts),
            "nwx994": _bk("nwx994", 0.990, 0.993, sz=200.0, ts=now_ts),
        }
        r30 = evaluate_r0_30_metar_strict_exceeded_locks(
            [wx_m],
            obs,
            GLOBAL_WEATHER_STATIONS,
            bks,
            now_ts=now_ts,
            parse_temp_tails_c_fn=parse_temp_bucket_with_tails_c,
            extract_date_fn=extract_question_date_ymd,
            extract_tokens_fn=bsa.extract_yes_no_tokens,
        )
        self.assertEqual(len(r30), 1)
        self.assertEqual(r30[0]["execution_mode"], "TAKER")
        self.assertAlmostEqual(r30[0]["entry_px"], 0.9945, places=4)

        # 2. fetch_espn_sports_snapshot preserves STATUS_FINAL -> FINAL while keeping exact 3 URLs & filtering POSTPONED
        fetched_urls: list[str] = []

        def _fake_http(url: str, timeout: float = 7.0):
            fetched_urls.append(url)
            if "football/nfl" in url:
                return {
                    "events": [
                        {
                            "id": "NFL_PPD",
                            "date": "2026-12-07T18:00Z",
                            "competitions": [
                                {
                                    "status": {"type": {"name": "STATUS_POSTPONED"}},
                                    "competitors": [
                                        {"homeAway": "home", "team": {"displayName": "Buffalo Bills", "shortDisplayName": "Bills"}},
                                        {"homeAway": "away", "team": {"displayName": "Miami Dolphins", "shortDisplayName": "Dolphins"}},
                                    ],
                                }
                            ],
                        }
                    ]
                }
            if "dates=" in url:
                return {"events": []}
            return {
                "events": [
                    {
                        "id": "NBA_FIN_1",
                        "date": "2026-12-07T01:00Z",
                        "competitions": [
                            {
                                "status": {"type": {"name": "STATUS_FINAL"}},
                                "competitors": [
                                    {"homeAway": "home", "score": "118", "team": {"displayName": "Boston Celtics", "shortDisplayName": "Celtics"}},
                                    {"homeAway": "away", "score": "104", "team": {"displayName": "Los Angeles Lakers", "shortDisplayName": "Lakers"}},
                                ],
                            }
                        ],
                    }
                ]
            }

        with mock.patch.object(bsa, "_http_json", side_effect=_fake_http):
            gs = fetch_espn_sports_snapshot(
                endpoints=[
                    ("NBA", "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard", False),
                    ("NFL", "https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard", False),
                ]
            )
        self.assertEqual(len(fetched_urls), 3)
        self.assertEqual(len(gs), 1)
        self.assertEqual(gs[0]["game_state"], "FINAL")
        self.assertEqual(gs[0]["home_score"], 118)
        self.assertEqual(gs[0]["away_score"], 104)

        # Verify that parsed FINAL game executes in R0_31 even at 0.994 (60 bps) when >=3.5h post-tipoff!
        start_fin = float(gs[0]["start_ts"])
        ev_fin = {
            "id": "EV_NBA_FIN_1",
            "title": "Lakers vs. Celtics",
            "markets": [
                {
                    "id": "m_fin_1",
                    "conditionId": "0xmfin1",
                    "question": "Lakers vs. Celtics",
                    "outcomes": '["Lakers", "Celtics"]',
                    "clobTokenIds": '["tlak", "tcel"]',
                    "sportsMarketType": "moneyline",
                    "gameStartTime": "2026-12-07T01:00:00Z",
                    "feesEnabled": False,
                    "feeType": "zero_fees",
                    "acceptingOrders": True,
                    "closed": False,
                }
            ],
        }
        r31 = evaluate_r0_31_official_final_scoreboard_bonds(
            gs,
            [ev_fin],
            {"tlak": _bk("tlak", 0.004, 0.007, ts=start_fin + 14400.0), "tcel": _bk("tcel", 0.993, 0.995, ts=start_fin + 14400.0)},
            now_ts=start_fin + 14400.0,
            match_game_fn=match_game_to_event_title,
            resolve_pol_fn=resolve_sports_outcome0_sharp_prob,
            parse_json_list_fn=bsa._parse_json_list_field,
            extract_tokens_fn=bsa.extract_yes_no_tokens,
        )
        self.assertEqual(len(r31), 1)
        self.assertEqual(r31[0]["side"], "NO")
        self.assertEqual(r31[0]["execution_mode"], "POST_ONLY_MAKER")
        self.assertAlmostEqual(r31[0]["limit_px"], 0.994, places=4)

    def test_05_manifest_permission_gate_and_pure_lf_contracts(self) -> None:
        self.assertIn("tests/test_pcl083_maker_churn_zero_fees_and_r0_final.py", DEPLOY_MANIFEST)
        self.assertIn("tests/test_pcl083_maker_churn_zero_fees_and_r0_final.py", LOCAL_DEPLOYED_MODELS_QA_GATE)
        changed = [
            "src/polymarket_research/graduated_tournament_live_executor.py",
            "src/polymarket_research/r0_shadow_tournament_models.py",
            "src/polymarket_research/polymarket_live_harvester.py",
            "src/polymarket_research/riskless_protocol_v2_expansion.py",
            "scripts/barbell_shadow_arena.py",
            "scripts/deploy_polymarket_live.py",
            "scripts/paa_flat_harvester_redeploy_once.py",
            "tests/test_pcl069_barbell_zero_signal_and_alpha_feeds.py",
            "tests/test_pcl083_maker_churn_zero_fees_and_r0_final.py",
            "POLICY_CHANGE_LEDGER.md",
            "ops/autonomy/POLICY_CHANGE_LEDGER.md",
        ]
        ok, reasons = PermissionGate().inspect_candidate_diff(changed_files=changed, diff_text="+PCL-083\n+PCL-085\n")
        self.assertTrue(ok, f"PermissionGate rejected: {reasons}")
        self.assertEqual(reasons, [])
        for rel in changed:
            raw = (Path(_REPO_ROOT_PCL083) / rel).read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF detected in {rel}")

    def test_06_adversarial_complement_edge_floor_uncertainty_fail_closed_and_ttl_burial_clock(self) -> None:
        now_f = 1_800_100_000.0
        # 1. Conservative uncertainty-band tracks (e.g. T4C) MUST fail closed against bare 1 - p_opp_cons!
        harv_c, ex_c = _mk_harv_083(bankroll=220.0)
        harv_c._riskless_boxes_cfg["barbell_graduated_tracks"].append("T4C_MIDRANGE_DERIBIT_IV_SKEW")
        harv_c._riskless_boxes_cfg["graduated_wave1_allowed_barbell_tracks"].append("T4C_MIDRANGE_DERIBIT_IV_SKEW")
        q_t4c_base = {
            "source": "BARBELL",
            "market_id": "M_T4C_NEG",
            "token_id": "TOK_T4C_YES",
            "side": "YES",
            "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "live_sleeve": "BARBELL_T4C_MIDRANGE_IV_SKEW",
            "order_id": "OID_T4C_NEG",
            "limit_px": 0.52,
            "shares": 10.0,
            "ttl_sec": 900.0,
            "quoted_ts": now_f,
            "end_ts": now_f + 14400.0,
            "_override_book": {"bids": [{"price": "0.52", "size": "10"}], "asks": [{"price": "0.56", "size": "10"}], "_ws_ts": now_f + 20.0},
        }
        harv_c._grad_tourn_active_quotes["M_T4C_NEG"] = dict(q_t4c_base)
        sig_t4c_opp = {
            "source": "BARBELL",
            "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "signal_id": "sig_t4c_no_band",
            "emitted_ts": now_f + 20.0,
            "market_id": "M_T4C_NEG",
            "condition_id": "0xt4cneg",
            "event_id": "EV_T4C",
            "factor_key": "CRYPTO_IV:BTC",
            "side": "NO",
            "token_id": "TOK_T4C_NO",
            "p_side_model": 0.44,  # Conservative p_cons = 0.50 - 0.06; 1 - 0.44 = 0.56 would falsely look +400 bps!
            "limit_px": 0.41,
            "execution_mode": "POST_ONLY_MAKER",
            "end_ts": now_f + 14400.0,
            "_override_book": {"bids": [{"price": "0.41", "size": "10"}], "asks": [{"price": "0.48", "size": "10"}], "_ws_ts": now_f + 20.0},
        }
        res_t4c = step_v14_graduated_tournament_orchestrator(harv_c, now_ts=now_f + 20.0, signals_override=[sig_t4c_opp])
        self.assertEqual(res_t4c["actions"][0]["action"], "MAKER_QUOTE_CANCELED")
        self.assertEqual(res_t4c["actions"][0]["reason"], "ADVERSE_OPP_SIGNAL")
        self.assertEqual(ex_c.canceled, ["OID_T4C_NEG"])

        # 2. Explicit p_yes_fair + uncertainty band STILL subtracts delta cleanly and rejects -800 bps!
        harv_f, ex_f = _mk_harv_083(bankroll=220.0)
        harv_f._riskless_boxes_cfg["barbell_graduated_tracks"].append("T4C_MIDRANGE_DERIBIT_IV_SKEW")
        harv_f._riskless_boxes_cfg["graduated_wave1_allowed_barbell_tracks"].append("T4C_MIDRANGE_DERIBIT_IV_SKEW")
        harv_f._grad_tourn_active_quotes["M_T4C_FAIR"] = {
            **q_t4c_base,
            "market_id": "M_T4C_FAIR",
            "order_id": "OID_T4C_FAIR",
            "_override_book": {"bids": [{"price": "0.52", "size": "10"}], "asks": [{"price": "0.56", "size": "10"}], "_ws_ts": now_f + 20.0},
        }
        sig_t4c_fair = {**sig_t4c_opp, "market_id": "M_T4C_FAIR", "p_yes_fair": 0.50}
        res_t4c_f = step_v14_graduated_tournament_orchestrator(harv_f, now_ts=now_f + 20.0, signals_override=[sig_t4c_fair])
        self.assertEqual(res_t4c_f["actions"][0]["action"], "MAKER_QUOTE_CANCELED")
        self.assertEqual(res_t4c_f["actions"][0]["reason"], "ADVERSE_OPP_SIGNAL")
        self.assertEqual(ex_f.canceled, ["OID_T4C_FAIR"])

        # 3. Point-symmetric T5B MUST reject sub-hurdle 90 bps implied edge (must clear full >= 120 bps!).
        harv_80, ex_80 = _mk_harv_083(bankroll=220.0)
        harv_80._grad_tourn_active_quotes["M_SUB_120"] = {
            "source": "BARBELL",
            "market_id": "M_SUB_120",
            "token_id": "TOK_SUB_Y",
            "side": "YES",
            "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
            "live_sleeve": "BARBELL_T5B_KALSHI_MACRO_MKR",
            "order_id": "OID_SUB_120",
            "limit_px": 0.75,
            "shares": 8.0,
            "ttl_sec": 900.0,
            "quoted_ts": now_f,
            "end_ts": now_f + 14400.0,
            "_override_book": {"bids": [{"price": "0.75", "size": "10"}], "asks": [{"price": "0.80", "size": "10"}], "_ws_ts": now_f + 20.0},
        }
        sig_sub120 = {
            "source": "BARBELL",
            "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
            "signal_id": "sig_sub120",
            "emitted_ts": now_f + 20.0,
            "market_id": "M_SUB_120",
            "condition_id": "0xsub120",
            "event_id": "EV_SUB",
            "factor_key": "KMKR:SUB120",
            "side": "NO",
            "token_id": "TOK_SUB_N",
            "p_side_model": 0.241,  # 1 - 0.241 = 0.759 -> +90 bps < 120 bps hurdle
            "limit_px": 0.21,
            "execution_mode": "POST_ONLY_MAKER",
            "end_ts": now_f + 14400.0,
            "_override_book": {"bids": [{"price": "0.20", "size": "10"}], "asks": [{"price": "0.25", "size": "10"}], "_ws_ts": now_f + 20.0},
        }
        res_80 = step_v14_graduated_tournament_orchestrator(harv_80, now_ts=now_f + 20.0, signals_override=[sig_sub120])
        self.assertEqual(res_80["actions"][0]["action"], "MAKER_QUOTE_CANCELED")
        self.assertEqual(res_80["actions"][0]["reason"], "ADVERSE_OPP_SIGNAL")
        self.assertEqual(ex_80.canceled, ["OID_SUB_120"])

        # 4. 240s TTL renewal MUST preserve buried_1tick_since_ts so 180s+ burial still cancels cleanly;
        # conversely, an older unburied quote newly buried by 10sh gets real burial grace!
        harv_b, ex_b = _mk_harv_083(bankroll=220.0)
        harv_b._grad_tourn_active_quotes["M_TTL_BUR"] = {
            "source": "BARBELL",
            "market_id": "M_TTL_BUR",
            "token_id": "TOK_TTL_BUR",
            "side": "YES",
            "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
            "live_sleeve": "BARBELL_T5B_KALSHI_MACRO_MKR",
            "order_id": "OID_TTL_BUR",
            "limit_px": 0.70,
            "shares": 8.0,
            "quote_ttl_sec": 240.0,
            "quoted_ts": now_f,
            "end_ts": now_f + 14400.0,
            "_override_book": {"bids": [{"price": "0.70", "size": "10"}], "asks": [{"price": "0.75", "size": "10"}], "_ws_ts": now_f + 40.0},
        }
        # First buried at +150s with 20sh ahead
        harv_b._grad_tourn_active_quotes["M_TTL_BUR"]["_override_book"] = {
            "bids": [{"price": "0.71", "size": "20.0"}],
            "asks": [{"price": "0.75", "size": "20.0"}],
            "_ws_ts": now_f + 150.0,
        }
        r_b1 = step_v14_graduated_tournament_orchestrator(harv_b, now_ts=now_f + 150.0, signals_override=[])
        self.assertEqual(r_b1["actions"], [])
        self.assertAlmostEqual(harv_b._grad_tourn_active_quotes["M_TTL_BUR"]["buried_1tick_since_ts"], now_f + 150.0, places=2)
        # At +250s (> 240s TTL, only 100s buried): confirming signal renews TTL WITHOUT resetting buried_1tick_since_ts!
        sig_conf = {
            "source": "BARBELL",
            "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
            "signal_id": "sig_conf_bur",
            "emitted_ts": now_f + 250.0,
            "market_id": "M_TTL_BUR",
            "condition_id": "0xttlbur",
            "event_id": "EV_BUR",
            "factor_key": "KMKR:BUR",
            "side": "YES",
            "token_id": "TOK_TTL_BUR",
            "p_side_model": 0.74,
            "limit_px": 0.70,
            "execution_mode": "POST_ONLY_MAKER",
            "end_ts": now_f + 14400.0,
            "_override_book": {"bids": [{"price": "0.71", "size": "20.0"}], "asks": [{"price": "0.75", "size": "20.0"}], "_ws_ts": now_f + 250.0},
        }
        harv_b._grad_tourn_active_quotes["M_TTL_BUR"]["_override_book"]["_ws_ts"] = now_f + 250.0
        r_ren = step_v14_graduated_tournament_orchestrator(harv_b, now_ts=now_f + 250.0, signals_override=[sig_conf])
        self.assertEqual([a["action"] for a in r_ren["actions"]], ["MAKER_QUOTE_TTL_RENEWED"])
        self.assertAlmostEqual(harv_b._grad_tourn_active_quotes["M_TTL_BUR"]["buried_1tick_since_ts"], now_f + 150.0, places=2)
        # At +335s (buried 185s >= 180s with 20sh >= 15sh, even though quoted_ts was renewed at +250s!): MUST cancel!
        harv_b._grad_tourn_active_quotes["M_TTL_BUR"]["_override_book"]["_ws_ts"] = now_f + 335.0
        r_b2 = step_v14_graduated_tournament_orchestrator(harv_b, now_ts=now_f + 335.0, signals_override=[])
        self.assertEqual([a["action"] for a in r_b2["actions"]], ["MAKER_QUOTE_CANCELED_BURIED"])
        self.assertEqual(ex_b.canceled, ["OID_TTL_BUR"])

    def test_07_r0_fee_schedule_canonical_safety_nan_json_and_slim_market_wiring(self) -> None:
        # Canonical fee-bearing schedules MUST NOT be bypassed by rate=0 or NaN!
        r_cry, e_cry, _, ft_cry = resolve_r0_fee_params(
            fees_enabled=True, fee_type="crypto_fees", fee_schedule={"rate": 0}
        )
        self.assertAlmostEqual(r_cry, 0.01, places=6)
        self.assertEqual(ft_cry, "crypto_fees")
        self.assertEqual(e_cry, 1.0)

        r_nan, _, _, ft_nan = resolve_r0_fee_params(
            fees_enabled=True, fee_type="crypto_fees", fee_schedule={"rate": float("nan")}
        )
        self.assertAlmostEqual(r_nan, 0.01, places=6)
        self.assertEqual(ft_nan, "crypto_fees")

        # JSON string feeSchedule on canonical schedule overrides cleanly when rate > 0
        r_sp, _, _, ft_sp = resolve_r0_fee_params(
            fees_enabled=True, fee_type="sports_fees_v3", fee_schedule='{"rate": 0.03}'
        )
        self.assertAlmostEqual(r_sp, 0.03, places=6)
        self.assertEqual(ft_sp, "sports_fees_v3")

        # NaN on unknown tag fails closed conservatively to 500 bps general_fees
        r_u_nan, _, _, ft_u_nan = resolve_r0_fee_params(
            fees_enabled=True, fee_type="unknown_tag", fee_schedule={"rate": float("nan")}
        )
        self.assertAlmostEqual(r_u_nan, 0.05, places=6)
        self.assertEqual(ft_u_nan, "general_fees")

        # Valid unknown zero tag + feeSchedule={"rate": 0.0} flows into BOTH single-leg lock AND multi-leg box!
        now_ts = 1_800_200_000.0
        m_unk = {
            "id": "m_unk_z",
            "conditionId": "0xunkz",
            "question": "Custom zero schedule test",
            "feesEnabled": True,
            "feeType": "unknown_zero_tag",
            "feeSchedule": {"rate": 0.0, "exponent": 1},
            "endDate": "2026-12-10T23:59:59Z",
        }
        cand_lock = evaluate_r0_deterministic_single_leg_lock(
            track_id="R0_30_METAR_STRICT_EXCEEDED_LOCK",
            sub_engine="TEST_UNK_ZERO",
            market=m_unk,
            event_id="EV_U",
            cluster_id="C_U",
            factor_key="F_U",
            side="YES",
            token_id="tok_u",
            book=_bk("tok_u", 0.985, 0.990, sz=200.0, ts=now_ts),
            category="weather",
            now_ts=now_ts,
            max_taker_eff_px=0.995,
            max_maker_px=0.995,
            min_edge_bps=50.0,
        )
        self.assertIsNotNone(cand_lock)
        self.assertEqual(cand_lock["fee_type"], "zero_fee")

        cand_box = evaluate_r0_multi_leg_box(
            track_id="R0_11_ORNN_STRIKE_MONOTONICITY_BOX",
            sub_engine="TEST_BOX_UNK_ZERO",
            cluster_id="C_BOX_U",
            factor_key="F_BOX_U",
            event_id="EV_BOX_U",
            legs_spec=[
                {
                    "market_id": "m1_u", "condition_id": "0x1", "event_id": "EV_BOX_U",
                    "question": "L1", "side": "YES", "token_id": "t1_u",
                    "book": _bk("t1_u", 0.48, 0.485, sz=200.0, ts=now_ts),
                    "fees_enabled": True, "fee_type": "unknown_zero_tag", "fee_schedule": {"rate": 0.0},
                    "category": "tech", "neg_risk": False, "order_version": 2,
                    "end_ts": now_ts + 86400.0, "tte_days": 1.0,
                },
                {
                    "market_id": "m2_u", "condition_id": "0x2", "event_id": "EV_BOX_U",
                    "question": "L2", "side": "NO", "token_id": "t2_u",
                    "book": _bk("t2_u", 0.48, 0.485, sz=200.0, ts=now_ts),
                    "fees_enabled": True, "fee_type": "unknown_zero_tag", "fee_schedule": {"rate": 0.0},
                    "category": "tech", "neg_risk": False, "order_version": 2,
                    "end_ts": now_ts + 86400.0, "tte_days": 1.0,
                },
            ],
            nav_usd=250.0,
        )
        self.assertIsNotNone(cand_box)
        self.assertEqual(cand_box["fee_type"], "zero_fee")
        self.assertIn("feeSchedule", bsa._SLIM_MARKET_KEYS)

    def test_08_awaiting_redemption_receivable_deadlock_and_external_settlement_reconciles(self) -> None:
        import tempfile
        from src.polymarket_research import polymarket_live_harvester as plh
        from src.polymarket_research import riskless_protocol_v2_expansion as rpv2

        from scripts.paa_flat_harvester_redeploy_once import _safe_to_restart

        self.assertIn("AWAITING_REDEMPTION", plh.SETTLEMENT_RECEIVABLE_STATUSES)
        self.assertIn("AWAITING_REDEMPTION", rpv2.SETTLEMENT_RECEIVABLE_STATUSES)
        self.assertTrue(plh.position_is_settlement_receivable({"status": "AWAITING_REDEMPTION"}))
        self.assertTrue(rpv2.position_is_settlement_receivable({"status": "AWAITING_REDEMPTION"}))
        self.assertTrue(
            _safe_to_restart(
                {
                    "active_positions": {
                        "GTRN_7626977_1796560592": {
                            "box_type": "GRADUATED_TOURNAMENT",
                            "status": "AWAITING_REDEMPTION",
                            "exit_order_status": "AWAITING_REDEMPTION",
                            "hold_to_maturity_lock": True,
                        }
                    },
                    "pending_entry_intents": {},
                }
            )
        )
        self.assertFalse(
            _safe_to_restart(
                {
                    "active_positions": {
                        "GTRN_BAD": {
                            "box_type": "GRADUATED_TOURNAMENT",
                            "status": "UNRESOLVED_BALANCE_DISCREPANCY",
                            "exit_order_status": "UNRESOLVED_BALANCE_DISCREPANCY",
                            "hold_to_maturity_lock": True,
                        }
                    },
                    "pending_entry_intents": {},
                }
            )
        )

        with tempfile.TemporaryDirectory() as tmpd:
            hv = plh.PolymarketLiveHarvester(dry_run=True)
            hv.dry_run = False
            hv.executor.dry_run = False
            hv.state_path = Path(tmpd) / "live_harvester_state.json"
            hv.live_bankroll = 126.265974
            hv._last_known_collateral = 126.265974
            hv.save_state = lambda: None  # type: ignore[method-assign]
            hv.executor.get_onchain_erc1155_balance = lambda tok, cid="": 0.0
            hv.executor.attempt_onchain_redemption = lambda cid, neg_risk=False, **kw: None
            hv.executor.invalidate_collateral_cache = lambda: None
            hv.executor.get_collateral_balance = lambda force_refresh=False: 126.265974

            pos_7626977 = {
                "trade_id": "GTRN_7626977_1796560592",
                "slot_id": "GTRN_7626977_1796560592",
                "market_id": "7626977",
                "condition_id": "0x01988f6020307901bbf4abbd8d242ab49f000000000000000000000000000000",
                "token_id": "721863143701985742023811829468326348435392180601635391806396200802853060609",
                "target_token": "NO",
                "side": "NO",
                "box_type": "GRADUATED_TOURNAMENT",
                "live_sleeve": "BARBELL_T4G_ESPORTS_BO3",
                "sleeve": "BARBELL_T4G_ESPORTS_BO3",
                "track_id": "T4G_ESPORTS_BO3_MATH_RV",
                "source": "BARBELL",
                "status": "AWAITING_REDEMPTION",
                "exit_order_status": "AWAITING_REDEMPTION",
                "neg_risk": False,
                "order_version": 3,
                "entry_shares": 3.9811,
                "shares": 3.9811,
                "filled_exit_shares": 0.0,
                "entry_price": 0.5,
                "entry_px": 0.5,
                "notional_usd": 1.9905,
                "cost_usd": 1.9905,
                "fee_usd": 0.0,
                "winning_shares_held": 3.9811,
                "expected_terminal_payout_usd": 3.9811,
                "redemption_receivable_usd": 3.9811,
                "resolved_winning_outcome": "NO",
                "entry_ts": 1796560592.96864,
            }
            hv.active_positions["GTRN_7626977_1796560592"] = dict(pos_7626977)
            hv._grad_tourn_open_positions = {"7626977": dict(pos_7626977)}
            hv._grad_tourn_hydrated = True

            class _FakeGammaResp:
                status_code = 200
                def json(self):
                    return {
                        "id": "7626977",
                        "closed": False,
                        "outcomes": '["BAR", "Procyon Gaming"]',
                        "outcomePrices": '["0.0005", "0.9995"]',
                        "clobTokenIds": '["111", "721863143701985742023811829468326348435392180601635391806396200802853060609"]',
                    }

            with mock.patch("requests.get", return_value=_FakeGammaResp()):
                settled_cnt = hv.poll_onchain_redemptions(force=True)

            self.assertEqual(settled_cnt, 1)
            self.assertEqual(hv.active_positions, {})
            self.assertEqual(len(hv.closed_positions), 1)
            cl = hv.closed_positions[0]
            self.assertEqual(cl["status"], plh.ExecutionStatus.SETTLED)
            self.assertTrue(cl["won"])
            self.assertAlmostEqual(cl["net_pnl_usd"], 1.99, places=2)
            self.assertEqual(cl["redemption_tx_hash"], "EXTERNAL_REDEMPTION_GTRN_7626977_1796560592")
            # External redemption cash was ALREADY in wallet -> must NOT double-credit _last_known_collateral!
            self.assertAlmostEqual(hv._last_known_collateral, 126.265974, places=6)

            # Next step_v14 clears the settled AWAITING_REDEMPTION entry out of _grad_tourn_open_positions cleanly
            hv._riskless_boxes_cfg = {"enable_barbell_graduated_live": False, "barbell_graduated_tracks": []}
            step_v14_graduated_tournament_orchestrator(hv, now_ts=1796622000.0, signals_override=[])
            self.assertEqual(hv._grad_tourn_open_positions, {})


if __name__ == "__main__":
    unittest.main()
