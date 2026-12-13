#!/usr/bin/env python3
"""PCL-113: Harvester 1 Hz hot-path CPU/latency optimization (`0`-param equivalence) +
`barbell_shadow_arena` pinned non-crypto/esports/sports/macro hydration + WS book `max_age_sec` forwarding."""

from __future__ import annotations

from datetime import datetime, timezone
import sys
import time
import types
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402, F401

import scripts.barbell_shadow_arena as bsa  # noqa: E402
from src.polymarket_research.graduated_tournament_live_executor import (  # noqa: E402
    step_v14_graduated_tournament_orchestrator,
)
from src.polymarket_research.riskless_protocol_v2_expansion import (  # noqa: E402
    _extract_weather_icao_key,
    _v8_fetch_live_book_with_age,
)
from src.polymarket_research.stage_c_zero_loss_velocity import (  # noqa: E402
    _utc_day_bounds_ts,
    evaluate_r1_and_faml_daily_loss_breaker,
    is_pre_pause_legacy_grad_tourn_record,
)


class TestPcl113HotPathAndPinnedHydration(unittest.TestCase):
    def test_01_compiled_weather_icao_lookup_parity_and_boundaries(self) -> None:
        exp = 1796800000
        bkt = exp // 43200
        self.assertEqual(
            _extract_weather_icao_key({"question": "Highest temperature in Chicago (KORD) on Dec 9?", "expiry_ts": exp}),
            f"EVTWX:KORD:{bkt}",
        )
        self.assertEqual(
            _extract_weather_icao_key({"question": "London EGLC max temp Dec 9", "expiry_ts": exp}),
            f"EVTWX:EGLC:{bkt}",
        )
        self.assertEqual(
            _extract_weather_icao_key({"question": "Hong Kong HKO high temperature", "expiry_ts": exp}),
            f"EVTWX:HKO:{bkt}",
        )
        self.assertEqual(
            _extract_weather_icao_key({"question": "Dota 2: Team Liquid vs LGD Gaming", "asset": "DOTA", "expiry_ts": exp}),
            "",
        )
        self.assertEqual(
            _extract_weather_icao_key({"question": "Will Bitcoin be above $95,000?", "asset": "BTC", "expiry_ts": exp}),
            "",
        )

    def test_02_utc_day_bounds_and_daily_breaker_numeric_parity(self) -> None:
        now = 1796760000.0
        today = datetime.fromtimestamp(now, tz=timezone.utc).strftime("%Y-%m-%d")
        bounds = _utc_day_bounds_ts(today)
        self.assertIsNotNone(bounds)
        assert bounds is not None
        self.assertEqual(bounds[1] - bounds[0], 86400.0)

        h = MagicMock()
        h.reconciled_nav_usd = 170.0
        h.active_positions = {}
        h.pending_entry_intents = {}
        h.closed_positions = [
            {
                "trade_id": f"OLD_{i}",
                "sleeve": "BARBELL_T4C_DERIBIT_SKEW",
                "net_pnl_usd": -5.0,
                "entry_ts": bounds[0] - 86400.0,
                "exit_ts": bounds[0] - 1.0,
                "notional_usd": 5.0,
            }
            for i in range(40)
        ] + [
            {
                "trade_id": "TODAY_1",
                "sleeve": "BARBELL_T5B_KALSHI_MACRO_MKR",
                "net_pnl_usd": -2.0,
                "entry_ts": bounds[0] + 60.0,
                "exit_ts": bounds[0] + 120.0,
                "notional_usd": 2.0,
                "sub_engine": "KALSHI_ESPORTS_0FEE_MAKER",
            }
        ]
        cfg = {
            "enable_r1_daily_loss_breaker": True,
            "graduated_tournament_daily_net_loss_usd": 28.0,
            "graduated_tournament_daily_gross_loss_usd": 44.0,
            "graduated_tournament_max_daily_losses_per_sleeve": 5,
            "graduated_isolate_t5b_subdomain_breakers": True,
        }
        self.assertIsNone(
            evaluate_r1_and_faml_daily_loss_breaker(h, cfg, sleeve="BARBELL_T4C_DERIBIT_SKEW", now_ts=now)
        )
        # Verify prior-day boundary exactness in is_pre_pause_legacy_grad_tourn_record
        legacy_wx = {
            "sleeve": "BARBELL_T5B_KALSHI_MACRO_MKR",
            "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
            "entry_ts": 1700000000.0,
            "question": "Highest temperature in NYC in °F?",
        }
        wx_cfg = {"enable_barbell_t5b_weather_live": False, "barbell_t5b_weather_pause_effective_ts": bounds[0] - 10.0}
        self.assertTrue(
            is_pre_pause_legacy_grad_tourn_record(
                legacy_wx, wx_cfg, require_prior_utc_day_for=today, requesting_sleeve="BARBELL_T5B_KALSHI_MACRO_MKR"
            )
        )
        same_day_wx = {**legacy_wx, "entry_ts": bounds[0] + 1.0}
        self.assertFalse(
            is_pre_pause_legacy_grad_tourn_record(
                same_day_wx, wx_cfg, require_prior_utc_day_for=today, requesting_sleeve="BARBELL_T5B_KALSHI_MACRO_MKR"
            )
        )

    def test_03_ws_fetch_forwards_max_age_and_falls_back_cleanly(self) -> None:
        calls = []

        class _Ws:
            def get_book(self, tok: str, max_age_sec: float = 2.0):
                calls.append((tok, max_age_sec))
                return {"bids": [{"price": "0.50", "size": "10"}], "asks": [{"price": "0.52", "size": "10"}]}

        h = MagicMock()
        h._pos_market_ws = _Ws()
        h.executor = None
        bk, _ = _v8_fetch_live_book_with_age(h, "tok_abc", now_ts=1796760000.0, max_ws_age_sec=5.0, allow_rest_fallback=True)
        self.assertIsNotNone(bk)
        self.assertEqual(calls, [("tok_abc", 5.0)])

        class _LegacyWs:
            def get_book(self, tok: str):
                return {"bids": [{"price": "0.40", "size": "5"}], "asks": [{"price": "0.42", "size": "5"}]}

        h2 = MagicMock()
        h2._pos_market_ws = _LegacyWs()
        h2.executor = None
        bk2, _ = _v8_fetch_live_book_with_age(h2, "tok_xyz", now_ts=1796760000.0, max_ws_age_sec=5.0)
        self.assertIsNotNone(bk2)

    def test_04_route_pinned_non_crypto_market_keeps_7666569_esports_hydrated(self) -> None:
        esports_events, sports_events, macro_events, prop_markets = [], [], [], []
        esports_toks, sports_toks, macro_toks, prop_toks = [], [], [], []
        rm_esports = {
            "id": "7666569",
            "question": "Dota 2: Team Liquid vs LGD Gaming - BO3 Winner",
            "slug": "dota2-tl-lgd-2026-12-08",
            "gameStartTime": "2026-12-10 18:00:00+00",
            "endDate": "2026-12-10T22:00:00Z",
            "clobTokenIds": '["tok_y_7666569", "tok_n_7666569"]',
            "outcomes": '["Yes", "No"]',
            "events": [],
        }
        kind = bsa._route_pinned_non_crypto_market(
            rm_esports,
            esports_events=esports_events,
            sports_events=sports_events,
            macro_events=macro_events,
            prop_markets=prop_markets,
            esports_toks=esports_toks,
            sports_toks=sports_toks,
            macro_toks=macro_toks,
            prop_toks=prop_toks,
        )
        self.assertEqual(kind, "ESPORTS")
        self.assertEqual(len(esports_events), 1)
        self.assertEqual(esports_toks, ["tok_y_7666569", "tok_n_7666569"])
        # Calling again on same market idempots (zero duplicate events)
        bsa._route_pinned_non_crypto_market(
            rm_esports,
            esports_events=esports_events,
            sports_events=sports_events,
            macro_events=macro_events,
            prop_markets=prop_markets,
            esports_toks=esports_toks,
            sports_toks=sports_toks,
            macro_toks=macro_toks,
            prop_toks=prop_toks,
        )
        self.assertEqual(len(esports_events), 1)
        pinned = bsa._collect_pinned_market_tokens(
            events=esports_events, pinned_mids=frozenset({"7666569"}), include_event_siblings=True
        )
        self.assertEqual(pinned, ["tok_y_7666569", "tok_n_7666569"])

        rm_macro = {
            "id": "7770001",
            "question": "Will CPI YoY exceed 2.8% in December?",
            "clobTokenIds": '["tok_ym", "tok_nm"]',
            "outcomes": '["Yes", "No"]',
        }
        self.assertEqual(
            bsa._route_pinned_non_crypto_market(
                rm_macro,
                esports_events=esports_events,
                sports_events=sports_events,
                macro_events=macro_events,
                prop_markets=prop_markets,
                esports_toks=esports_toks,
                sports_toks=sports_toks,
                macro_toks=macro_toks,
                prop_toks=prop_toks,
            ),
            "MACRO",
        )
        self.assertEqual(len(macro_events), 1)
        self.assertEqual(len(prop_markets), 1)
        self.assertEqual(macro_toks, ["tok_ym", "tok_nm"])

        # Adversarial false-positive & word-boundary checks + token dedup + zero event cache mutation
        fp_cases = [
            ({"id": "7770002", "question": "Will US YoY inflation exceed 2.8%?", "clobTokenIds": '["ty2","tn2"]', "outcomes": '["Yes","No"]'}, "MACRO"),
            ({"id": "7770003", "question": "Will Coinbase close above $300?", "clobTokenIds": '["ty3","tn3"]', "outcomes": '["Yes","No"]'}, "MACRO"),
            ({"id": "7770004", "question": "Trump vs. Biden favorability > 45%?", "clobTokenIds": '["ty4","tn4"]', "outcomes": '["Yes","No"]'}, "MACRO"),
            ({"id": "7770005", "question": "Lollapalooza 2026 attendance > 400k?", "slug": "lollapalooza-2026-attendance", "clobTokenIds": '["ty5","tn5"]', "outcomes": '["Yes","No"]'}, "MACRO"),
            ({"id": "7770006", "question": "Call of Duty: FaZe vs OpTic - Winner", "slug": "cod-cdl-faze-vs-optic", "clobTokenIds": '["ty6","tn6"]', "outcomes": '["Yes","No"]'}, "ESPORTS"),
            ({"id": "7770007", "question": "Arsenal vs. Chelsea - Winner", "clobTokenIds": '["ty7","tn7"]', "outcomes": '["Yes","No"]'}, "SPORTS"),
        ]
        for rm_fp, exp_cat in fp_cases:
            cat_fp = bsa._route_pinned_non_crypto_market(
                rm_fp,
                esports_events=esports_events,
                sports_events=sports_events,
                macro_events=macro_events,
                prop_markets=prop_markets,
                esports_toks=esports_toks,
                sports_toks=sports_toks,
                macro_toks=macro_toks,
                prop_toks=prop_toks,
            )
            self.assertEqual(cat_fp, exp_cat, f"Misrouted {rm_fp['question']}")

        # Calling twice on the same event must not duplicate tokens or mutate caller event's markets list in-place
        orig_mkts_ref = esports_events[0]["markets"]
        bsa._route_pinned_non_crypto_market(
            {"id": "7666569", "question": "Dota 2: Team Liquid vs LGD Gaming - Winner", "events": [{"id": "7666569", "title": "Dota 2: Team Liquid vs LGD Gaming"}], "clobTokenIds": '["tok_y_7666569","tok_n_7666569"]', "outcomes": '["Yes","No"]'},
            esports_events=esports_events, sports_events=sports_events, macro_events=macro_events, prop_markets=prop_markets,
            esports_toks=esports_toks, sports_toks=sports_toks, macro_toks=macro_toks, prop_toks=prop_toks,
        )
        self.assertEqual(esports_toks.count("tok_y_7666569"), 1)
        self.assertIs(esports_events[0]["markets"], orig_mkts_ref)
        # Merging a sibling market on the same event clones the event & markets list rather than mutating caller cache in-place
        bsa._route_pinned_non_crypto_market(
            {"id": "7666570", "question": "Dota 2: Team Liquid vs LGD Gaming - Map 1 Winner", "events": [{"id": "7666569", "title": "Dota 2: Team Liquid vs LGD Gaming"}], "clobTokenIds": '["tok_y_7666570","tok_n_7666570"]', "outcomes": '["Yes","No"]'},
            esports_events=esports_events, sports_events=sports_events, macro_events=macro_events, prop_markets=prop_markets,
            esports_toks=esports_toks, sports_toks=sports_toks, macro_toks=macro_toks, prop_toks=prop_toks,
        )
        self.assertEqual(len(orig_mkts_ref), 1)
        self.assertEqual(len(esports_events[0]["markets"]), 2)
        self.assertIsNot(esports_events[0]["markets"], orig_mkts_ref)

    def test_05_step_v14_scenario_wall_rejection_and_dlb_cache_fast(self) -> None:
        now = time.time()
        good_bk = {
            "bids": [{"price": "0.58", "size": "50"}],
            "asks": [{"price": "0.60", "size": "50"}],
            "tick_size": "0.01",
            "_ws_ts": now,
        }
        posted_quotes = []
        ex = types.SimpleNamespace(
            dry_run=True,
            get_open_orders=lambda: [],
            get_order_fill_summary=lambda oid, tok=None: {"status": "LIVE", "matched": 0.0},
            get_market_book=lambda tok: good_bk,
            get_market_fee_params=lambda cid, tok=None: (0.0, 1.0),
            peek_cached_fee_params=lambda cid="", tok=None: (0.0, 1.0),
            post_maker_entry_order=lambda **kw: (
                posted_quotes.append(kw)
                or {"success": True, "orderID": f"OID_{len(posted_quotes)}", "price": kw.get("price"), "shares": 8.0}
            ),
            cancel_order=lambda oid: {"is_canceled": True, "matched": 0.0},
        )
        # Open exposure = 3 * $7.40 = $22.20 < $23.66 cap, leaving $1.46 < MIN_ORDER_NOTIONAL_USD ($2.00)
        # so all 10 CRYPTO_BETA:UP signals pass DLB ($0 notional) and hit Phase 3 SCENARIO_WALL_REJECTED.
        h = types.SimpleNamespace(
            dry_run=True,
            executor=ex,
            live_bankroll=84.6,
            total_account_equity=169.0,
            reconciled_nav_usd=169.0,
            _last_known_collateral=84.6,
            active_positions={},
            pending_entry_intents={},
            _grad_tourn_hydrated=True,
            _grad_tourn_active_quotes={},
            _grad_tourn_last_settle_poll_ts=now,
            closed_positions=[
                {
                    "trade_id": f"HIST_{i}",
                    "sleeve": "BARBELL_T5G_BARRIER_REFL",
                    "net_pnl_usd": 0.05,
                    "entry_ts": now - 86400.0,
                    "exit_ts": now - 86400.0,
                    "notional_usd": 5.0,
                }
                for i in range(500)
            ],
            _riskless_boxes_cfg={
                "enable_barbell_graduated_live": True,
                "barbell_graduated_tracks": ["T5G_BARRIER_VS_EXPIRY_REFLECTION_RV"],
                "graduated_wave1_allowed_barbell_tracks": [],
                "wave2_deferred_barbell_tracks": [],
                "barbell_max_open_nav_pct": 0.80,
                "barbell_max_open_slots": 16,
                "enable_r1_daily_loss_breaker": True,
                "graduated_tournament_daily_net_loss_usd": 28.0,
                "graduated_tournament_daily_gross_loss_usd": 44.0,
                "graduated_tournament_max_daily_losses_per_sleeve": 5,
                "non_r0_max_per_factor_direction_usd": 24.0,
                "non_r0_max_per_factor_direction_nav_pct": 0.14,
                "barbell_net_delta_crypto_cap_usd": 24.0,
                "barbell_crypto_convex_max_tte_days": 2.0,
                "non_r0_max_total_open_exposure_usd": 500.0,
                "non_r0_max_total_open_exposure_nav_pct": 0.84,
                "non_r0_max_per_macro_factor_usd": 48.0,
            },
            _grad_tourn_open_positions={
                f"75803{i}": {
                    "market_id": f"75803{i}",
                    "token_id": f"tok_{i}",
                    "track_id": "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV",
                    "live_sleeve": "BARBELL_T5G_BARRIER_REFL",
                    "side": "YES",
                    "shares": 12.0,
                    "entry_px": 0.60,
                    "cost_usd": 7.40,
                    "end_ts": now + 86400.0 * 2.0,
                    "entry_ts": now - 3600.0,
                    "status": "POSITION_CONFIRMED",
                    "question": f"Will Bitcoin reach $9{i},000?",
                    "macro_factor": "CRYPTO_BETA",
                    "macro_direction": "UP",
                }
                for i in range(3)
            },
        )
        sigs = [
            {
                "signal_id": f"s_up_{i}",
                "source": "BARBELL",
                "track_id": "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV",
                "market_id": f"79910{i}",
                "token_id": f"sigtok_{i}",
                "side": "YES",
                "limit_px": 0.60,
                "p_side_model": 0.68,
                "edge_bps": 800.0,
                "tte_days": 2.0,
                "end_ts": now + 86400.0 * 2.0,
                "emitted_ts": now - 5.0,
                "execution_mode": "POST_ONLY_MAKER",
                "question": f"Will Bitcoin reach $9{i+4},000?",
                "suggested_notional_usd": 8.0,
                "_override_book": good_bk,
            }
            for i in range(10)
        ]

        import src.polymarket_research.stage_c_zero_loss_velocity as sc
        dlb_calls = 0
        snap_calls = 0
        orig_dlb = evaluate_r1_and_faml_daily_loss_breaker
        orig_snap = sc._build_scenario_wall_portfolio_snapshot

        def _spy_dlb(*a, **kw):
            nonlocal dlb_calls
            dlb_calls += 1
            return orig_dlb(*a, **kw)

        def _spy_snap(*a, **kw):
            nonlocal snap_calls
            snap_calls += 1
            return orig_snap(*a, **kw)

        with patch("src.polymarket_research.stage_c_zero_loss_velocity.evaluate_r1_and_faml_daily_loss_breaker", side_effect=_spy_dlb),              patch("src.polymarket_research.stage_c_zero_loss_velocity._build_scenario_wall_portfolio_snapshot", side_effect=_spy_snap):
            res = step_v14_graduated_tournament_orchestrator(h, now_ts=now, signals_override=sigs, meta_fetcher=lambda m: None)

        sw_rej = [a for a in res.get("actions", []) if a.get("action") == "SCENARIO_WALL_REJECTED"]
        self.assertEqual(len(sw_rej), 10)
        self.assertTrue(
            all(
                any(
                    p in str(a.get("reason"))
                    for p in ("SCENARIO_WALL_FACTOR_DIRECTION_CAP:CRYPTO_BETA:UP", "SCENARIO_WALL_CRYPTO_NET_DELTA_CAP:CRYPTO_BETA:UP")
                )
                for a in sw_rej
            )
        )
        self.assertEqual(dlb_calls, 1)
        self.assertEqual(snap_calls, 1)

    def test_06_dlb_cache_no_cross_factor_leakage_and_snapshot_parity(self) -> None:
        now = time.time()
        good_bk = {
            "bids": [{"price": "0.40", "size": "100"}],
            "asks": [{"price": "0.42", "size": "100"}],
            "tick_size": "0.01",
            "_ws_ts": now,
        }
        posted = []
        ex = types.SimpleNamespace(
            dry_run=True,
            get_open_orders=lambda: [],
            get_order_fill_summary=lambda oid, tok=None: {"status": "LIVE", "matched": 0.0},
            get_market_book=lambda tok: good_bk,
            get_market_fee_params=lambda cid, tok=None: (0.0, 1.0),
            peek_cached_fee_params=lambda cid="", tok=None: (0.0, 1.0),
            post_maker_entry_order=lambda **kw: (
                posted.append(kw)
                or {"success": True, "orderID": f"OID_D_{len(posted)}", "price": kw.get("price"), "shares": 10.0}
            ),
            cancel_order=lambda oid: {"is_canceled": True, "matched": 0.0},
        )
        # CRYPTO_BETA:UP already >= cap ($24.60 / $23.66), while CRYPTO_BETA:DOWN has $0 open exposure.
        # In the SAME live_sleeve, CRYPTO_BETA:UP must NOT poison CRYPTO_BETA:DOWN via _step_dlb_cache!
        h = types.SimpleNamespace(
            dry_run=True,
            executor=ex,
            live_bankroll=84.6,
            total_account_equity=169.0,
            reconciled_nav_usd=169.0,
            _last_known_collateral=84.6,
            active_positions={},
            pending_entry_intents={},
            _grad_tourn_hydrated=True,
            _grad_tourn_active_quotes={},
            _grad_tourn_last_settle_poll_ts=now,
            closed_positions=[],
            _riskless_boxes_cfg={
                "enable_barbell_graduated_live": True,
                "barbell_graduated_tracks": ["T5G_BARRIER_VS_EXPIRY_REFLECTION_RV"],
                "graduated_wave1_allowed_barbell_tracks": [],
                "wave2_deferred_barbell_tracks": [],
                "barbell_max_open_nav_pct": 0.80,
                "barbell_max_open_slots": 16,
                "barbell_max_resting_quotes": 16,
                "barbell_crypto_convex_max_tte_days": 2.0,
                "enable_r1_daily_loss_breaker": True,
                "non_r0_max_per_factor_direction_usd": 24.0,
                "non_r0_max_per_factor_direction_nav_pct": 0.14,
                "barbell_net_delta_crypto_cap_usd": 24.0,
                "barbell_crypto_convex_max_tte_days": 2.0,
                "non_r0_max_total_open_exposure_usd": 500.0,
                "non_r0_max_total_open_exposure_nav_pct": 0.84,
                "non_r0_max_per_macro_factor_usd": 48.0,
            },
            _grad_tourn_open_positions={
                f"75803{i}": {
                    "market_id": f"75803{i}",
                    "token_id": f"tok_{i}",
                    "track_id": "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV",
                    "live_sleeve": "BARBELL_T5G_BARRIER_REFL",
                    "side": "YES",
                    "shares": 12.0,
                    "entry_px": 0.60,
                    "cost_usd": 8.20,
                    "end_ts": now + 86400.0 * 2.0,
                    "entry_ts": now - 3600.0,
                    "status": "POSITION_CONFIRMED",
                    "question": f"Will Bitcoin reach $9{i},000?",
                    "macro_factor": "CRYPTO_BETA",
                    "macro_direction": "UP",
                }
                for i in range(3)
            },
        )
        sigs = [
            {
                "signal_id": "s_full_up",
                "source": "BARBELL",
                "track_id": "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV",
                "market_id": "799201",
                "token_id": "tok_u1",
                "side": "YES",
                "limit_px": 0.40,
                "p_side_model": 0.68,
                "edge_bps": 1200.0,
                "tte_days": 2.0,
                "end_ts": now + 86400.0 * 2.0,
                "emitted_ts": now - 5.0,
                "execution_mode": "POST_ONLY_MAKER",
                "question": "Will Bitcoin reach $99,000?",
                "suggested_notional_usd": 5.0,
                "_override_book": good_bk,
            },
            {
                "signal_id": "s_free_down",
                "source": "BARBELL",
                "track_id": "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV",
                "market_id": "799202",
                "token_id": "tok_d1",
                "side": "NO",
                "limit_px": 0.40,
                "p_side_model": 0.68,
                "edge_bps": 1200.0,
                "tte_days": 2.0,
                "end_ts": now + 86400.0 * 2.0,
                "emitted_ts": now - 4.0,
                "execution_mode": "POST_ONLY_MAKER",
                "question": "Will Bitcoin reach $99,000?",
                "suggested_notional_usd": 5.0,
                "_override_book": good_bk,
            },
        ]
        res = step_v14_graduated_tournament_orchestrator(h, now_ts=now, signals_override=sigs, meta_fetcher=lambda m: None)
        self.assertNotIn("799201", h._grad_tourn_active_quotes)
        self.assertIn("799202", h._grad_tourn_active_quotes)
        self.assertEqual(len(posted), 1)
        self.assertTrue(any(a.get("market_id") == "799202" and "MAKER" in str(a.get("action")) for a in res.get("actions", [])))

    def test_07_step_sw_cache_key_disambiguation_and_snapshot_parity(self) -> None:
        from src.polymarket_research.stage_c_zero_loss_velocity import (
            _build_scenario_wall_portfolio_snapshot,
            _compute_pretrade_scenario_wall_state,
            _compute_scenario_wall_state_from_portfolio,
        )

        now = time.time()
        h = types.SimpleNamespace(
            reconciled_nav_usd=200.0,
            total_account_equity=200.0,
            live_bankroll=150.0,
            active_positions={
                "GTRN_M1": {
                    "slot_id": "GTRN_M1",
                    "market_id": "M1",
                    "event_id": "EV_NBA_99",
                    "live_sleeve": "BARBELL_T5G_BARRIER_REFL",
                    "question": "Cavaliers vs. Magic",
                    "side": "YES",
                    "remaining_cost_basis": 5.0,
                }
            },
            _grad_tourn_open_positions={},
            pending_entry_intents={},
            _grad_tourn_active_quotes={},
            _prepost_r1_reserved_usd={"B2_PENDING_1": 3.0},
            _prepost_r1_sleeves={},
            _prepost_r1_meta={"B2_PENDING_1": {"question": "Will Bitcoin reach $120,000?", "side": "YES", "live_sleeve": "B2_BARRIER_NO_LOCK"}},
        )
        cfg = {
            "non_r0_max_per_factor_direction_usd": 6.0,
            "non_r0_max_per_factor_direction_nav_pct": 0.03,
            "non_r0_max_total_open_exposure_usd": 30.0,
            "non_r0_max_total_open_exposure_nav_pct": 0.15,
            "non_r0_max_per_macro_factor_usd": 12.0,
        }
        snap = _build_scenario_wall_portfolio_snapshot(h, cfg, now_ts=now)
        cands = [
            ("BARBELL_T5G_BARRIER_REFL", {"question": "Spread: Cavaliers (-3.5)", "side": "NO", "event_id": "EV_NBA_99", "live_sleeve": "BARBELL_T5G_BARRIER_REFL"}),
            ("BARBELL_T5G_BARRIER_REFL", {"question": "Will Bitcoin reach $120,000?", "side": "YES", "live_sleeve": "BARBELL_T5G_BARRIER_REFL"}),
            ("BARBELL_T5G_BARRIER_REFL", {"question": "Will US CPI exceed 3.0%?", "side": "YES", "live_sleeve": "BARBELL_T5G_BARRIER_REFL"}),
        ]
        for slv, cand in cands:
            st_ref = _compute_pretrade_scenario_wall_state(h, cfg, sleeve=slv, candidate_box=cand, now_ts=now)
            st_fast = _compute_scenario_wall_state_from_portfolio(snap, sleeve=slv, candidate_box=cand)
            self.assertEqual(st_fast, st_ref)

        # Verify empty-question signals with different title/event_id do NOT collide in _step_sw_sig_cache
        good_bk = {"bids": [{"price": "0.40", "size": "100"}], "asks": [{"price": "0.42", "size": "100"}], "tick_size": "0.01", "_ws_ts": now}
        posted_t7 = []
        ex = types.SimpleNamespace(
            dry_run=True,
            get_open_orders=lambda: [],
            get_order_fill_summary=lambda oid, tok=None: {"status": "LIVE", "matched": 0.0},
            get_market_book=lambda tok: good_bk,
            get_market_fee_params=lambda cid, tok=None: (0.0, 1.0),
            peek_cached_fee_params=lambda cid="", tok=None: (0.0, 1.0),
            post_maker_entry_order=lambda **kw: (posted_t7.append(kw) or {"success": True, "orderID": f"OID_7_{len(posted_t7)}", "price": kw.get("price"), "shares": 10.0}),
            cancel_order=lambda oid: {"is_canceled": True, "matched": 0.0},
        )
        h2 = types.SimpleNamespace(
            dry_run=True,
            executor=ex,
            live_bankroll=150.0,
            total_account_equity=200.0,
            reconciled_nav_usd=200.0,
            _last_known_collateral=150.0,
            active_positions={},
            pending_entry_intents={},
            _grad_tourn_hydrated=True,
            _grad_tourn_active_quotes={},
            _grad_tourn_last_settle_poll_ts=now,
            closed_positions=[],
            _riskless_boxes_cfg={
                **cfg,
                "enable_barbell_graduated_live": True,
                "barbell_graduated_tracks": ["T5G_BARRIER_VS_EXPIRY_REFLECTION_RV"],
                "graduated_wave1_allowed_barbell_tracks": [],
                "wave2_deferred_barbell_tracks": [],
                "barbell_max_open_nav_pct": 0.80,
                "barbell_max_open_slots": 16,
                "barbell_max_resting_quotes": 16,
                "barbell_crypto_convex_max_tte_days": 2.0,
                "enable_r1_daily_loss_breaker": True,
            },
            _grad_tourn_open_positions={
                "M_FULL_BTC": {
                    "market_id": "M_FULL_BTC",
                    "token_id": "tok_btc",
                    "track_id": "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV",
                    "live_sleeve": "BARBELL_T5G_BARRIER_REFL",
                    "side": "YES",
                    "shares": 12.0,
                    "entry_px": 0.50,
                    "cost_usd": 6.10,
                    "end_ts": now + 86400.0 * 2.0,
                    "entry_ts": now - 3600.0,
                    "status": "POSITION_CONFIRMED",
                    "question": "Will Bitcoin reach $100,000?",
                }
            },
        )
        sigs2 = [
            {
                "signal_id": "s_title_btc",
                "source": "BARBELL",
                "track_id": "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV",
                "market_id": "799300",
                "token_id": "tok_t1",
                "side": "YES",
                "limit_px": 0.40,
                "p_side_model": 0.68,
                "edge_bps": 1200.0,
                "tte_days": 2.0,
                "end_ts": now + 86400.0 * 2.0,
                "emitted_ts": now - 5.0,
                "execution_mode": "POST_ONLY_MAKER",
                "question": "",
                "title": "Will Bitcoin hit $110,000?",
                "event_id": "EV_BTC_110",
                "suggested_notional_usd": 4.0,
                "_override_book": good_bk,
            },
            {
                "signal_id": "s_title_cpi",
                "source": "BARBELL",
                "track_id": "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV",
                "market_id": "799300",
                "token_id": "tok_t2",
                "side": "YES",
                "limit_px": 0.40,
                "p_side_model": 0.68,
                "edge_bps": 1200.0,
                "tte_days": 2.0,
                "end_ts": now + 86400.0 * 2.0,
                "emitted_ts": now - 4.0,
                "execution_mode": "POST_ONLY_MAKER",
                "question": "",
                "title": "Will US CPI exceed 3.2%?",
                "event_id": "EV_CPI_32",
                "suggested_notional_usd": 4.0,
                "_override_book": good_bk,
            },
        ]
        res2 = step_v14_graduated_tournament_orchestrator(h2, now_ts=now, signals_override=sigs2, meta_fetcher=lambda m: None)
        self.assertIn("799300", h2._grad_tourn_active_quotes)
        self.assertEqual(len(posted_t7), 1)
        self.assertEqual(h2._grad_tourn_active_quotes["799300"]["token_id"], "tok_t2")


if __name__ == "__main__":
    unittest.main()
