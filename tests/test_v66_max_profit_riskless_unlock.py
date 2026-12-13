from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


import tests  # noqa: F401

class TestV66MaxProfitRisklessUnlock(unittest.IsolatedAsyncioTestCase):
    async def test_01_uma_discovery_4url_microbatch_and_300s_deep_sweep(self) -> None:
        from src.polymarket_research.alpha_124_shadow_daemon import Alpha124ShadowDaemon

        daemon = Alpha124ShadowDaemon.__new__(Alpha124ShadowDaemon)
        daemon.single_scan = False
        daemon.uma_proposed_markets = {}
        daemon.last_uma_discovery_ts = 0.0
        daemon._load_registry_proposed_uma_markets = lambda _now: {}
        daemon._release_unused_heap_memory = lambda: None

        in_flight = 0
        max_in_flight = 0
        calls: list[str] = []
        disputed_flag = {"m1": False}

        async def _fake_fetch_json(url: str, timeout: float = 5.0):
            nonlocal in_flight, max_in_flight
            in_flight += 1
            max_in_flight = max(max_in_flight, in_flight)
            calls.append(url)
            await asyncio.sleep(0.002)
            in_flight -= 1
            if "/markets?" in url and "offset=0" in url and "end_date_max" not in url:
                return [
                    {
                        "id": "990001",
                        "question": "Will BTC close above $90,000 on Binance?",
                        "description": "Resolves according to official binance.com BTCUSDT 1m candle close.",
                        "acceptingOrders": True,
                        "closed": False,
                        "archived": False,
                        "resolvedBy": "0x6a9d222616c90fca5754cd1333cfd9b7fb6a4f74",
                        "questionID": "0x" + ("1" * 64),
                        "outcomes": '["Yes", "No"]',
                        "umaResolutionStatus": "disputed" if disputed_flag["m1"] else "proposed",
                        "outcomePrices": '["0.996", "0.004"]',
                        "clobTokenIds": '["111111111111111111111", "222222222222222222222"]',
                        "conditionId": "0xabc111",
                        "events": [{"id": "ev_990001", "slug": "btc-close-90k"}],
                        "chats": [{"id": "bloat"}],
                        "image": "https://bloat.example/img.png",
                        "clobRewards": [{"id": "reward_bloat"}],
                    }
                ]
            return []

        daemon.fetch_json = _fake_fetch_json
        t0 = 1795000000.0
        await daemon.discover_uma_proposed_markets(t0)
        self.assertLessEqual(max_in_flight, 4, f"Expected <=4 concurrent Gamma fetches, got {max_in_flight}")
        self.assertGreaterEqual(len(calls), 28)
        self.assertIn("990001", daemon.uma_proposed_markets)
        m_slim = daemon.uma_proposed_markets["990001"]
        self.assertEqual(m_slim.get("_parent_event_id"), "ev_990001")
        for bloat_k in ("events", "chats", "image", "clobRewards"):
            self.assertNotIn(bloat_k, m_slim)

        # 30s incremental pass: polls only 12 URLs (top-300 across 4 endpoints) and evicts newly disputed markets
        calls.clear()
        disputed_flag["m1"] = True
        await daemon.discover_uma_proposed_markets(t0 + 30.0)
        self.assertEqual(len(calls), 12)
        self.assertNotIn("990001", daemon.uma_proposed_markets)

        # >=300s pass: triggers full deep sweep again; 990001 remains in 7200s dispute cooldown until t0 + 7250s
        calls.clear()
        disputed_flag["m1"] = False
        await daemon.discover_uma_proposed_markets(t0 + 305.0)
        self.assertGreaterEqual(len(calls), 28)
        self.assertNotIn("990001", daemon.uma_proposed_markets)
        calls.clear()
        await daemon.discover_uma_proposed_markets(t0 + 7250.0)
        self.assertIn("990001", daemon.uma_proposed_markets)

    def test_02_live_sleeve_attribution_remap_and_epoch_watermarks(self) -> None:
        from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER
        from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester

        reset_ts = (GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes") or {}).get("live_sleeve_reset_entry_ts") or {}
        d1_reset_ts = float(reset_ts.get("D1_SAME_ORACLE_DOMINANCE_BOX", 1795045200.0) or 1795045200.0)
        c1_reset_ts = float(reset_ts.get("ZEROFEE1_C1_COMPLETE_SET", 1794695000.0) or 1794695000.0)
        wp_reset_ts = float(reset_ts.get("W_PRUNE1_DEAD_NO_BOND", 1794120000.0) or 1794120000.0)
        self.assertGreater(d1_reset_ts, 20000.0)
        self.assertGreater(c1_reset_ts, 20000.0)
        self.assertGreater(wp_reset_ts, 20000.0)

        hv = PolymarketLiveHarvester.__new__(PolymarketLiveHarvester)
        hv.dry_run = True
        hv.active_positions = {}
        hv._refresh_global_halt = lambda: None
        hv.save_state = lambda: None
        hv.closed_positions = [
            # True post-epoch D1 wins (anchored dynamically to current live_sleeve_reset_entry_ts)
            {
                "trade_id": f"D1_BTC_{i}",
                "box_id": f"DOMINANCE_LIVE_BTC_{i}",
                "box_type": "DOMINANCE",
                "sleeve": "D1_SAME_ORACLE_DOMINANCE_BOX",
                "status": "SETTLED",
                "notional_usd": 18.0,
                "net_pnl_usd": 3.36,
                "won": True,
                "entry_ts": d1_reset_ts + 10.0 + i,
            }
            for i in range(4)
        ] + [
            # Pre-reset D1 legacy loss must be excluded by live_sleeve_reset_entry_ts watermark
            {
                "trade_id": "D1_PRE_EPOCH_LEGACY_LOSS",
                "box_id": "DOMINANCE_LIVE_XRP_PRE",
                "box_type": "DOMINANCE",
                "sleeve": "D1_SAME_ORACLE_DOMINANCE_BOX",
                "status": "SETTLED",
                "notional_usd": 5.0,
                "net_pnl_usd": -1.87,
                "won": False,
                "entry_ts": d1_reset_ts - 10.0,
            },
            # Pre-v6.6 C1_PAIR_* leg-outs mis-tagged under D1_SAME_ORACLE_DOMINANCE_BOX
            {
                "trade_id": "C1_PAIR_6997741_UNK_2",
                "box_id": "C1_PAIR_6997741",
                "box_type": "COMPLETE_SET",
                "sleeve": "D1_SAME_ORACLE_DOMINANCE_BOX",
                "status": "FILLED",
                "notional_usd": 5.50,
                "net_pnl_usd": -0.37,
                "won": False,
                "entry_ts": c1_reset_ts - 15000.0,
            },
            {
                "trade_id": "C1_PAIR_6998266_UNK_2",
                "box_id": "C1_PAIR_6998266",
                "box_type": "COMPLETE_SET",
                "sleeve": "D1_SAME_ORACLE_DOMINANCE_BOX",
                "status": "FILLED",
                "notional_usd": 5.50,
                "net_pnl_usd": -0.37,
                "won": False,
                "entry_ts": c1_reset_ts - 10000.0,
            },
            # Pre-WU+METAR Nov 7 KMIA W_PRUNE1 loss (entry_ts < wp_reset_ts)
            {
                "trade_id": "WS_SNIPE_Miami_KMIA_242960",
                "sleeve": "W_PRUNE1_DEAD_NO_BOND",
                "status": "SETTLED",
                "notional_usd": 11.40,
                "net_pnl_usd": -11.40,
                "won": False,
                "entry_ts": wp_reset_ts - 15000.0,
            },
            # Post-fix W_PRUNE1 win
            {
                "trade_id": "W_PRUNE1_KORD_999",
                "sleeve": "W_PRUNE1_DEAD_NO_BOND",
                "status": "SETTLED",
                "notional_usd": 7.00,
                "net_pnl_usd": 0.21,
                "won": True,
                "entry_ts": wp_reset_ts + 380000.0,
            },
        ]

        d1_c, d1_w, d1_l, d1_pnl = hv._live_sleeve_graduation_stats("D1_SAME_ORACLE_DOMINANCE_BOX")
        self.assertEqual((d1_c, d1_w, d1_l), (4, 4, 0))
        self.assertAlmostEqual(d1_pnl, 13.44, places=2)

        wp_c, wp_w, wp_l, _ = hv._live_sleeve_graduation_stats("W_PRUNE1_DEAD_NO_BOND")
        self.assertEqual((wp_c, wp_w, wp_l), (1, 1, 0))

        c1_c, c1_w, c1_l, _ = hv._live_sleeve_graduation_stats("ZEROFEE1_C1_COMPLETE_SET")
        self.assertEqual((c1_c, c1_w, c1_l), (0, 0, 0))

        # Any NEW post-epoch loss must immediately count!
        hv.closed_positions.append(
            {
                "trade_id": "C1_PAIR_9999999_UNK_1",
                "box_id": "C1_PAIR_9999999",
                "box_type": "COMPLETE_SET",
                "sleeve": "D1_SAME_ORACLE_DOMINANCE_BOX",
                "status": "FILLED",
                "notional_usd": 6.00,
                "net_pnl_usd": -0.12,
                "won": False,
                "entry_ts": c1_reset_ts + 10.0,
            }
        )
        c1_c2, _, c1_l2, _ = hv._live_sleeve_graduation_stats("ZEROFEE1_C1_COMPLETE_SET")
        self.assertEqual((c1_c2, c1_l2), (1, 1))

        # Verify residual / unknown leg registration tags C1_PAIR_* as ZEROFEE1_C1_COMPLETE_SET
        hv._register_unknown_d1_box_legs(
            "C1_PAIR_7777777",
            {
                "box_type": "COMPLETE_SET",
                "leg_a_token_id": "101",
                "leg_b_token_id": "102",
                "shares": 15,
                "expiry_ts": time.time() + 600.0,
            },
            {"leg_1_token_id": "101", "leg_1_order_id": "oid1", "leg_2_token_id": "102", "leg_2_order_id": "oid2"},
            0.0,
            0.0,
        )
        self.assertEqual(hv.active_positions["C1_PAIR_7777777_UNK_1"]["sleeve"], "ZEROFEE1_C1_COMPLETE_SET")

    def test_03_c1_thin_book_legging_guard_blocks_15bps_flicker_allows_deep_or_wide(self) -> None:
        from src.polymarket_research.riskless_protocol_v2_expansion import eval_ws_c1_complete_set_impl

        class _RealLikeHarvester:
            dry_run = False
            live_bankroll = 48.0
            active_positions = {}
            pending_entry_intents = {}

            class executor:
                auth_mode = "LIVE"
                client = object()  # Non-mock client object

        hv = _RealLikeHarvester()
        pair_rec = {
            "tok_a": "tok_y",
            "tok_b": "tok_n",
            "side_a": "YES",
            "side_b": "NO",
            "label_a": "YES",
            "label_b": "NO",
            "pair_dedupe_key": "C1_PAIR_700100",
            "event_id": "ev_700100",
            "market_id": "700100",
            "condition_id": "0x700100",
            "asset": "POLY",
            "fee_rate": 0.0,
            "fee_exponent": 1.0,
            "neg_risk": False,
            "expiry_ts": 1795003600.0,
        }
        hv._c1_pair_by_tok = {"tok_y": pair_rec, "tok_n": pair_rec}
        hv._seen_d1_box_keys = set()
        hv._d1_retry_cooldown_until = {}
        hv._last_known_collateral = 48.0

        # 1a) Thin 4-share (< 5 min) and 6-share (< 6.25 = 5 * 1.25x live depth) flickers -> MUST be rejected on live CLOB
        sub5_cand = eval_ws_c1_complete_set_impl(
            hv,
            "tok_y",
            bk_tok={"asks": [{"price": "0.495", "size": "4"}], "bids": [{"price": "0.505", "size": "20"}]},
            bk_other={"asks": [{"price": "0.495", "size": "4"}], "bids": [{"price": "0.505", "size": "20"}]},
            now_ts=1794999998.0,
        )
        self.assertIsNone(sub5_cand)
        thin_cand = eval_ws_c1_complete_set_impl(
            hv,
            "tok_y",
            bk_tok={"asks": [{"price": "0.499", "size": "6"}], "bids": [{"price": "0.501", "size": "20"}]},
            bk_other={"asks": [{"price": "0.499", "size": "6"}], "bids": [{"price": "0.501", "size": "20"}]},
            now_ts=1795000000.0,
        )
        self.assertIsNone(thin_cand)

        # 1b) 18-share book with only 10 bps edge (0.4995 + 0.4995 = 0.9990 < 15.0 bps c1_ws_live_min_net_edge_bps) -> MUST also be rejected!
        tight_cand = eval_ws_c1_complete_set_impl(
            hv,
            "tok_y",
            bk_tok={"asks": [{"price": "0.4995", "size": "18"}], "bids": [{"price": "0.501", "size": "20"}]},
            bk_other={"asks": [{"price": "0.4995", "size": "18"}], "bids": [{"price": "0.501", "size": "20"}]},
            now_ts=1795000002.0,
        )
        self.assertIsNone(tight_cand)

        # 2) Wide 100 bps (0.495 + 0.495 = 0.9900) with 18 shares depth -> MUST pass!
        wide_cand = eval_ws_c1_complete_set_impl(
            hv,
            "tok_y",
            bk_tok={"asks": [{"price": "0.495", "size": "18"}], "bids": [{"price": "0.505", "size": "20"}]},
            bk_other={"asks": [{"price": "0.495", "size": "18"}], "bids": [{"price": "0.505", "size": "20"}]},
            now_ts=1795000010.0,
        )
        self.assertIsNotNone(wide_cand)
        self.assertGreaterEqual(int(wide_cand["shares"]), 15)

        # 3) Deep 30-share book at 60 bps (0.497 + 0.497 = 0.9940 <= 0.9950) -> MUST pass!
        hv._c1_ws_cd = {}
        deep_cand = eval_ws_c1_complete_set_impl(
            hv,
            "tok_y",
            bk_tok={"asks": [{"price": "0.497", "size": "30"}], "bids": [{"price": "0.503", "size": "30"}]},
            bk_other={"asks": [{"price": "0.497", "size": "30"}], "bids": [{"price": "0.503", "size": "30"}]},
            now_ts=1795000020.0,
        )
        self.assertIsNotNone(deep_cand)
        self.assertGreaterEqual(int(deep_cand["shares"]), 25)

    def test_04_anchored_s2_twap_lock_and_12pct_candle_budget_cap(self) -> None:
        from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER
        from src.polymarket_research.riskless_protocol_v2_expansion import maybe_cap_gatling_budget_sync
        from src.polymarket_research.stage_c_zero_loss_velocity import check_strict_pure_riskless_candidate_gate

        rb = dict(GLOBAL_GOVERNANCE_MANAGER.snapshot["riskless_boxes"])
        rb["enable_s2_twap_lock_live"] = True
        hv = MagicMock()
        hv.dry_run = False

        # Strict-R0 unconditionally blocks S2_EXACT_TWAP_LOCK live execution even when enable_s2_twap_lock_live=True
        s2_good = {
            "box_type": "SINGLE_LEG_LOCK",
            "sleeve_source": "S2_EXACT_TWAP_LOCK",
            "p_model": 0.9994,
            "rem_sec": 12.5,
            "s2_n_locked": 24,
            "twap_locked_weight": 0.75,
        }
        v_s2_good = check_strict_pure_riskless_candidate_gate(hv, s2_good, rb, is_maker=False)
        self.assertTrue(str(v_s2_good).startswith("PURE_RISKLESS_S2_TWAP_LIVE_DISABLED:"), v_s2_good)
        s2_unanchored = {**s2_good, "s2_n_locked": 0, "twap_locked_weight": 0.0}
        v_unanc = check_strict_pure_riskless_candidate_gate(hv, s2_unanchored, rb, is_maker=False)
        self.assertTrue(str(v_unanc).startswith("PURE_RISKLESS_S2_TWAP_LIVE_DISABLED:"), v_unanc)
        s2_early = {**s2_good, "rem_sec": 34.0}
        v_early = check_strict_pure_riskless_candidate_gate(hv, s2_early, rb, is_maker=False)
        self.assertTrue(str(v_early).startswith("PURE_RISKLESS_S2_TWAP_LIVE_DISABLED:"), v_early)

        # S2 per-candle budget cap: max($5.00, 3% NAV) -> $5.00 at $48 NAV, round(240 * s2_max_candle_nav_pct, 2) at $240 NAV
        hv_cap = MagicMock()
        hv_cap.dry_run = False
        hv_cap.enforce_gatling_sizing = True
        hv_cap.max_exposure = 500.0
        hv_cap.active_positions = {}
        hv_cap.pending_entry_intents = {}
        b_48 = maybe_cap_gatling_budget_sync(
            hv_cap, 20.0, 48.0, 0.0, "SINGLE_LEG_LOCK", "S2_EXACT_TWAP_LOCK", True, rb, override_legacy_cap=True
        )
        self.assertAlmostEqual(b_48, 5.0, places=2)
        b_240 = maybe_cap_gatling_budget_sync(
            hv_cap, 50.0, 240.0, 0.0, "SINGLE_LEG_LOCK", "S2_EXACT_TWAP_LOCK", True, rb, override_legacy_cap=True
        )
        self.assertAlmostEqual(b_240, round(240.0 * float(rb["s2_max_candle_nav_pct"]), 2), places=2)

    def test_05_sp3_corridor_b2_ultralate_bond3_and_r02_zero_loss_unlocks(self) -> None:
        from src.polymarket_research.alpha_124_shadow_daemon import Alpha124ShadowDaemon
        from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER
        from src.polymarket_research.stage_c_zero_loss_velocity import (
            check_strict_pure_riskless_candidate_gate,
            is_verified_full_throttle_2leg_box,
        )

        rb = GLOBAL_GOVERNANCE_MANAGER.snapshot["riskless_boxes"]
        hv = MagicMock()
        hv.dry_run = False

        # Opposite-team spread SP3 corridor (`k_low=3.5 > k_high=1.5`, `middle_width_pts=5.0 >= 0`)
        with tempfile.TemporaryDirectory() as td:
            cand_p = Path(td) / "cands.jsonl"
            daemon = Alpha124ShadowDaemon.__new__(Alpha124ShadowDaemon)
            daemon.single_scan = False
            daemon._ws_books = {}
            daemon._last_d1_live_emit_ts = {}
            daemon._last_any_shock_ts_by_asset = {}
            daemon._record_live_bridge_emit = lambda _sl, ok: ok
            daemon.is_sleeve_grad8_ready = lambda _sl: True
            daemon._can_emit_zero_loss_math_live = lambda *_a: True

            now_sp3 = round(time.time(), 1)
            end_sp3 = now_sp3 + 3600.0
            with patch("src.polymarket_research.alpha_124_shadow_daemon.D1_LIVE_CANDIDATES_FILE", cand_p):
                ok_emit = daemon.emit_live_two_leg_box_candidate(
                    sleeve_source="SP3_SPORTS_CORRIDOR_DOMINANCE_BOX",
                    box_type="SPORTS_CORRIDOR",
                    asset="NBA",
                    dedupe_key="SP3_TEST_OPP_SPREAD",
                    leg_a={
                        "token_id": "111111111111111111111",
                        "opp_token_id": "111111111111111111112",
                        "label": "HOME_+3.5",
                        "side": "YES",
                        "market_id": "8001",
                        "condition_id": "0x8001",
                        "fee_rate": 0.0,
                        "fee_exponent": 1.0,
                        "neg_risk": False,
                        "end_ts": end_sp3,
                    },
                    leg_b={
                        "token_id": "222222222222222222221",
                        "opp_token_id": "222222222222222222222",
                        "label": "AWAY_+1.5",
                        "side": "YES",
                        "market_id": "8002",
                        "condition_id": "0x8002",
                        "fee_rate": 0.0,
                        "fee_exponent": 1.0,
                        "neg_risk": False,
                        "end_ts": end_sp3,
                    },
                    bk_a={"asks": [{"price": "0.49", "size": "30"}], "bids": [{"price": "0.47", "size": "20"}]},
                    bk_b={"asks": [{"price": "0.49", "size": "30"}], "bids": [{"price": "0.47", "size": "20"}]},
                    close_ts=end_sp3,
                    now_ts=now_sp3,
                    k_low=3.5,
                    k_high=1.5,
                    extra_fields={"middle_width_pts": 5.0},
                )
            self.assertTrue(ok_emit)
            sp3_cand = json.loads(cand_p.read_text(encoding="utf-8").strip())
            self.assertTrue(sp3_cand.get("rule_verified"))
            self.assertTrue(is_verified_full_throttle_2leg_box(sp3_cand))
            self.assertIsNone(check_strict_pure_riskless_candidate_gate(hv, sp3_cand, rb, is_maker=False))

        # Strict-R0 blocks B2_BARRIER_NO_LOCK (guarded R1) unconditionally when guarded R1 canaries are disabled
        rb_strict_r0 = {**rb, "enable_guarded_r1_canaries_live": False}
        b2_late = {
            "box_type": "SINGLE_LEG_LOCK",
            "sleeve_source": "B2_BARRIER_NO_LOCK",
            "p_model": 0.9995,
            "rem_sec": 600.0,
        }
        v_b2_late = check_strict_pure_riskless_candidate_gate(hv, b2_late, rb_strict_r0, is_maker=False)
        self.assertTrue(str(v_b2_late).startswith("PURE_RISKLESS_GUARDED_R1_CANARY_BLOCKED:"), v_b2_late)
        b2_early = {**b2_late, "rem_sec": 3600.0}
        v_b2_early = check_strict_pure_riskless_candidate_gate(hv, b2_early, rb_strict_r0, is_maker=False)
        self.assertTrue(str(v_b2_early).startswith("PURE_RISKLESS_GUARDED_R1_CANARY_BLOCKED:"), v_b2_early)

        # BOND3 post-event carry passes strict pure-riskless gate with deterministic_clinch_verified=True
        bond3_cand = {
            "box_type": "SINGLE_LEG_LOCK",
            "sleeve_source": "BOND3_MULTISOURCE_DEAD_SPLIT",
            "p_model": 0.9995,
            "deterministic_clinch_verified": True,
            "rem_sec": 900.0,
        }
        self.assertIsNone(check_strict_pure_riskless_candidate_gate(hv, bond3_cand, rb, is_maker=False))

        # R-02 state-table certified 0-loss 2-leg sleeves pass `is_verified_full_throttle_2leg_box`
        for sl_cert, bt_cert in (
            ("LP1_NFL_EXACT_MARGIN_AND_ML_SPREAD_BOX", "SPORTS_CORRIDOR"),
            ("AFF1_FROZEN_SUBPERIOD_COLLAPSE", "NBA_DOMINANCE"),
            ("FED1_CENTRAL_BANK_LP_BOX", "MACRO_DOMINANCE"),
            ("N1_NEGRISK_CROSS_BOX", "NEGRISK_2LEG"),
            ("TAIL_BOUNDARY_001_ARB", "BARRIER_MONO"),
            ("YIELD_STACKED_CARRY_BOX", "BARRIER_MONO"),
        ):
            c_cert = {
                "sleeve_source": sl_cert,
                "box_type": bt_cert,
                "rule_verified": True,
                "min_state_net_payoff_usd": 0.25,
                "neg_risk_augmented": False,
                "box_cost_net": 0.985,
                "leg_a_token_id": "10001",
                "leg_b_token_id": "20001",
                "leg_a_market_id": "m1",
                "leg_b_market_id": "m2",
                "k_low": 0.0,
                "k_high": 0.0,
            }
            self.assertTrue(is_verified_full_throttle_2leg_box(c_cert), f"Expected {sl_cert} to pass R-02 2-leg verifier")
            self.assertIsNone(check_strict_pure_riskless_candidate_gate(hv, c_cert, rb, is_maker=False))

    async def test_06_v6_polymarket_only_live_bridge_emits_bond3_and_ignores_cross_venue(self) -> None:
        from src.polymarket_research.alpha_124_shadow_daemon import Alpha124ShadowDaemon

        daemon = Alpha124ShadowDaemon.__new__(Alpha124ShadowDaemon)
        daemon.single_scan = False
        daemon.open_positions = {}
        daemon.uma_proposed_markets = {
            "91001": {
                "id": "91001",
                "conditionId": "0x91001",
                "clobTokenIds": ["tok_win_91001", "tok_lose_91001"],
                "negRisk": False,
            }
        }
        daemon.zerofee_general_binaries = []
        emitted_sll: list[dict] = []
        emitted_2l: list[dict] = []

        async def _fake_books_batch(toks, timeout=2.5):
            return {
                t: {"asks": [{"price": "0.992", "size": "25"}], "bids": [{"price": "0.005", "size": "25"}]}
                for t in toks
            }

        daemon.fetch_books_batch = _fake_books_batch
        daemon.emit_live_single_leg_lock_candidate = lambda **kw: emitted_sll.append(kw) or True
        daemon.emit_live_two_leg_box_candidate = lambda **kw: emitted_2l.append(kw) or True

        async def _fake_v6_scan(d_obj, opps_out, now_ts=None):
            d_obj.open_positions["V6_BOND3_1"] = {
                "position_id": "V6_BOND3_1",
                "sleeve": "BOND3_MULTISOURCE_DEAD_SPLIT",
                "dedupe_key": "BOND3_91001",
                "asset_or_city": "BTC",
                "title": "BTC > 85k",
                "close_ts": 1795003600.0,
                "p_model_entry": 0.9998,
                "extra": {
                    "legs": [
                        {"venue": "polymarket", "token_id": "tok_win_91001", "side": "YES", "market_id": "91001", "fee_rate": 0.0}
                    ]
                },
            }
            d_obj.open_positions["V6_XV_IGNORE"] = {
                "position_id": "V6_XV_IGNORE",
                "sleeve": "YIELD_STACKED_CARRY_BOX",
                "dedupe_key": "XV_1",
                "close_ts": 1795003600.0,
                "extra": {
                    "legs": [
                        {"venue": "polymarket", "token_id": "tok_a", "side": "YES", "market_id": "91002"},
                        {"venue": "kalshi", "token_id": "KX_NO", "side": "NO", "market_id": "KX1"},
                    ]
                },
            }

        with patch(
            "src.polymarket_research.riskless_expansion_v6_engines.run_v6_expansion_alpha124_scan",
            side_effect=_fake_v6_scan,
        ):
            await daemon.scan_v6_riskless_expansion_opportunities([], now_ts=1795000000.0)

        self.assertEqual(len(emitted_sll), 1)
        self.assertEqual(emitted_sll[0]["sleeve_source"], "BOND3_MULTISOURCE_DEAD_SPLIT")
        self.assertEqual(emitted_sll[0]["opp_token_id"], "tok_lose_91001")
        self.assertEqual(len(emitted_2l), 0)

    def test_07_dynamic_sizing_scaling_48_to_260_to_500_across_all_live_sleeves(self) -> None:
        from src.polymarket_research.holistic_strategy_governance import (
            GLOBAL_GOVERNANCE_MANAGER,
            get_unleashed_v5_tier_profile,
        )
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            check_per_event_concentration_cap,
            compute_sll_and_carry_gatling_budget,
            compute_sll_entry_budget,
        )

        snap = GLOBAL_GOVERNANCE_MANAGER.snapshot
        rb = snap["riskless_boxes"]

        def _mk_hv(nav: float) -> MagicMock:
            hv = MagicMock()
            hv.dry_run = False
            hv.holistic_v5_live_mode = True
            hv.enforce_gatling_sizing = True
            hv.enforce_gatling_fast_gun_reserve = True
            hv.enforce_bond1_smart_queue = True
            hv._is_v5_unleashed_active.return_value = True
            hv._current_equity_tier = get_unleashed_v5_tier_profile(nav)["tier"]
            hv.max_exposure = round(nav * 0.96, 2)
            hv.live_bankroll = nav
            hv._last_known_collateral = nav
            hv.get_reconciled_equity_usd.return_value = nav
            hv.active_positions = {}
            hv.pending_entry_intents = {}
            hv.executor.dry_run = False
            hv.executor.client = object()
            return hv

        hv_48 = _mk_hv(48.04)
        hv_260 = _mk_hv(260.00)
        hv_500 = _mk_hv(500.00)

        # 1) Tier profile transitions cleanly from UNLEASHED_LAUNCH ($48.04) -> HYPER_GROWTH ($140) -> SCALE ($260/$500) -> INSTITUTIONAL ($1,000)
        p48 = get_unleashed_v5_tier_profile(48.04)
        p140 = get_unleashed_v5_tier_profile(140.00)
        p260 = get_unleashed_v5_tier_profile(260.00)
        p500 = get_unleashed_v5_tier_profile(500.00)
        p1000 = get_unleashed_v5_tier_profile(1000.00)
        self.assertEqual(p48["tier"], "UNLEASHED_LAUNCH")
        self.assertEqual(p140["tier"], "HYPER_GROWTH")
        self.assertEqual(p260["tier"], "SCALE")
        self.assertEqual(p500["tier"], "SCALE")
        self.assertEqual(p1000["tier"], "INSTITUTIONAL")
        self.assertAlmostEqual(float(p260["max_exposure"]), 249.60, places=2)

        # 2) Per-event 15% concentration cap: $7.21 at $48.04 -> $39.00 at $260 -> $75.00 at $500
        _, _, rem_48, _ = check_per_event_concentration_cap(hv_48, {"event_id": "ev_1"}, market_ids=["m_1"], now_ts=1795000000.0)
        _, _, rem_260, _ = check_per_event_concentration_cap(hv_260, {"event_id": "ev_1"}, market_ids=["m_1"], now_ts=1795000000.0)
        _, _, rem_500, _ = check_per_event_concentration_cap(hv_500, {"event_id": "ev_1"}, market_ids=["m_1"], now_ts=1795000000.0)
        self.assertAlmostEqual(rem_48, 7.21, places=2)
        self.assertAlmostEqual(rem_260, 39.00, places=2)
        self.assertAlmostEqual(rem_500, 75.00, places=2)

        # 3) MKR_LOCK1 caps 0-ask sub-market clips to <=33% of D-007 ($12.87 at $260) while lifting active-ask books up to $32.00!
        mlk_260_raw, _, _ = compute_sll_entry_budget(
            hv_260,
            "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
            "m_mlk_260",
            260.00,
            False,
            True,
            rb,
            {},
            snap,
            1800.0,
            1795000000.0,
        )
        mlk_260_active, _, _ = compute_sll_entry_budget(
            hv_260,
            "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
            "m_mlk_260",
            260.00,
            False,
            True,
            rb,
            {},
            snap,
            1800.0,
            1795000000.0,
            has_active_asks=True,
            ask_depth_usd=50.0,
        )
        self.assertAlmostEqual(min(mlk_260_raw, rem_260), 12.87, places=2)
        self.assertAlmostEqual(min(mlk_260_active, rem_260), 32.00, places=2)

        # 4) S2_EXACT_TWAP_LOCK scales to <=5% NAV ($13.00 at $260) on BOTH Taker AND Maker (ungraduated)!
        s2_tkr_260 = compute_sll_and_carry_gatling_budget(
            hv_260, 60.0, 260.0, 0.0, "SINGLE_LEG_LOCK", "S2_EXACT_TWAP_LOCK", False, rb,
            cap_usd=60.0, rem_tte_sec=15.0,
        )
        s2_mkr_260 = compute_sll_and_carry_gatling_budget(
            hv_260, 60.0, 260.0, 0.0, "SINGLE_LEG_MAKER_LOCK", "S2_EXACT_TWAP_LOCK", False, rb,
            cap_usd=60.0, rem_tte_sec=15.0,
        )
        self.assertAlmostEqual(s2_tkr_260, round(260.0 * float(rb["s2_max_candle_nav_pct"]), 2), places=2)
        self.assertAlmostEqual(s2_mkr_260, round(260.0 * float(rb["s2_max_candle_nav_pct"]), 2), places=2)

        # 5) Structural 2-leg boxes (SP3, CAL1, AFF1, N1) scale to >= $39.00 at $260 and support >=2 full $39 boxes + 3rd $20.80 box ($98.80 pool)!
        sp3_260_1 = compute_sll_and_carry_gatling_budget(
            hv_260, 80.0, 260.0, 0.0, "SPORTS_CORRIDOR", "SP3_SPORTS_CORRIDOR_DOMINANCE_BOX", False, rb,
            cap_usd=80.0, rem_tte_sec=3600.0,
        )
        self.assertGreaterEqual(sp3_260_1, 39.00)
        hv_260.active_positions["box1"] = {"notional_usd": 39.0, "box_type": "SPORTS_CORRIDOR", "status": "POSITION_CONFIRMED"}
        sp3_260_2 = compute_sll_and_carry_gatling_budget(
            hv_260, 80.0, 221.0, 39.0, "MACRO_DOMINANCE", "CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX", False, rb,
            cap_usd=80.0, rem_tte_sec=3600.0,
        )
        self.assertGreaterEqual(sp3_260_2, 39.00)

    def test_08_elastic_depth_stepdown_at_260_c1_and_nr2_never_reject_medium_books(self) -> None:
        from src.polymarket_research.riskless_machine_gun_engine import finish_nr2_subset_convert_arb
        from src.polymarket_research.riskless_protocol_v2_expansion import enforce_elastic_c1_live_depth_walk
        from src.polymarket_research.same_oracle_dominance_box import walk_equal_shares_dominance_box

        # Part A: C1 Complete-Set at $260 ($39.00 budget)
        # 1) 30-share medium book at 0.497 + 0.497 = 0.9940 -> elastically steps down from 39 sh to 10 sh (30 / 3.0)!
        bk_30 = {"asks": [{"price": "0.497", "size": "30"}]}
        w_init = walk_equal_shares_dominance_box(
            bk_30["asks"], bk_30["asks"], target_budget_usd=39.0, fee_rate_a=0.0, fee_rate_b=0.0, max_box_cost_net=0.995
        )
        self.assertTrue(w_init["filled"])
        c1_30 = enforce_elastic_c1_live_depth_walk(
            bk_a=bk_30, bk_b=bk_30, target_budget=39.0, fr_a=0.0, fr_b=0.0, fe_a=1.0, fe_b=1.0,
            cap_net=0.995, avail_a=30.0, avail_b=30.0, px_a_lim=0.497, px_b_lim=0.497,
            sh_req=float(w_init["shares"]), sh_a_gross=float(w_init["shares"]), sh_b_gross=float(w_init["shares"]),
            fresh_box_net=float(w_init["box_cost_net"]), is_real_clob_d1=True,
        )
        self.assertTrue(c1_30["ok"], c1_30)
        self.assertIn(int(c1_30["sh_req"]), {10, 20})

        # 2) 120-share deep book at $39.00 budget -> sweeps full 39 shares!
        bk_120 = {"asks": [{"price": "0.497", "size": "120"}]}
        w_deep = walk_equal_shares_dominance_box(
            bk_120["asks"], bk_120["asks"], target_budget_usd=39.0, fee_rate_a=0.0, fee_rate_b=0.0, max_box_cost_net=0.995
        )
        c1_120 = enforce_elastic_c1_live_depth_walk(
            bk_a=bk_120, bk_b=bk_120, target_budget=39.0, fr_a=0.0, fr_b=0.0, fe_a=1.0, fe_b=1.0,
            cap_net=0.995, avail_a=120.0, avail_b=120.0, px_a_lim=0.497, px_b_lim=0.497,
            sh_req=float(w_deep["shares"]), sh_a_gross=float(w_deep["shares"]), sh_b_gross=float(w_deep["shares"]),
            fresh_box_net=float(w_deep["box_cost_net"]), is_real_clob_d1=True,
        )
        self.assertTrue(c1_120["ok"], c1_120)
        self.assertEqual(int(c1_120["sh_req"]), 39)

        # 3) 12-share thin flicker (< 15 shares) -> still guarded!
        bk_12 = {"asks": [{"price": "0.495", "size": "12"}]}
        c1_12 = enforce_elastic_c1_live_depth_walk(
            bk_a=bk_12, bk_b=bk_12, target_budget=39.0, fr_a=0.0, fr_b=0.0, fe_a=1.0, fe_b=1.0,
            cap_net=0.995, avail_a=12.0, avail_b=12.0, px_a_lim=0.495, px_b_lim=0.495,
            sh_req=10.0, sh_a_gross=10.0, sh_b_gross=10.0, fresh_box_net=0.990, is_real_clob_d1=True,
        )
        self.assertFalse(c1_12["ok"])
        self.assertEqual(c1_12["reason"], "C1_THIN_BOOK_LEGGING_GUARD")

        # Part B: NR2 / NR_M1 at $260 ($39.00 budget) when NO ask has 60 sh and YES bid has 20 sh -> steps down to 17 sh!
        captured_nr_calls: list[dict] = []

        class _FakeNrExec:
            _tick_size_cache = {}

            def get_market_books_batch(self, toks):
                return {
                    "tok_no_0": {"asks": [{"price": "0.70", "size": "60"}]},
                    "tok_yes_1": {"bids": [{"price": "0.72", "size": "20"}]},
                }

            def execute_negrisk_subset_convert_arb(self, **kw):
                captured_nr_calls.append(kw)
                sh = float(kw["shares"])
                return {
                    "success": True,
                    "convert_executed": True,
                    "shares": sh,
                    "m_no_legs": 1,
                    "spent_usd": round(sh * 0.70, 4),
                    "net_profit_usd": round(sh * 0.02, 4),
                    "convert_tx_hash": "0xnr2test",
                    "adapter_used": "V2",
                }

            def invalidate_collateral_cache(self):
                pass

        hv_nr = MagicMock()
        hv_nr.dry_run = False
        hv_nr.executor = _FakeNrExec()
        hv_nr._state_save_lock = tempfile.NamedTemporaryFile  # unused when threading.RLock provided below
        import threading
        hv_nr._state_save_lock = threading.RLock()
        hv_nr.active_positions = {}
        hv_nr.closed_positions = []
        hv_nr._seen_d1_box_keys = set()
        hv_nr._d1_retry_cooldown_until = {}
        hv_nr._last_known_collateral = 260.0

        cand_nr = {
            "box_id": "NR_M1_ELASTIC_260",
            "convert_mode": "NR_M1_DEAD_SEED_OVERROUND",
            "nr_m1_zero_loss_verified": True,
            "no_legs": [{"token_id": "tok_no_0", "market_id": "m_no_0", "condition_id": "0xc0", "question_index": 0, "fee_rate": 0.0}],
            "liquid_yes_sells": [{"yes_token": "tok_yes_1", "fee_rate": 0.0}],
            "surviving_yes_legs": [{"yes_token": "tok_yes_1", "market_id": "m_yes_1", "condition_id": "0xc1"}],
        }
        nr_res = finish_nr2_subset_convert_arb(
            hv_nr, cand_nr, sleeve_src="NR_M1_DEAD_SEED_OVERROUND", nrm_id="0xnrm",
            dedupe_k="DK_NR_ELASTIC", retry_cd={}, budget=39.0, fee_bips=0,
            exp_ts=1795003600.0, now_ts=1795000000.0,
        )
        self.assertTrue(nr_res["executed"], nr_res)
        self.assertEqual(len(captured_nr_calls), 1)
        self.assertEqual(int(captured_nr_calls[0]["shares"]), 17)  # floor(20 / 1.15) == 17 shares!

    async def test_09_external_deposit_212_pusd_or_usdce_syncs_under_12s_zero_paa_accountant_halt(self) -> None:
        from src.paa_os.accountant import PAAAccountant
        from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            st_file = td_p / "live_harvester_state.json"
            with patch("src.polymarket_research.polymarket_live_harvester.DATA_DIR", td_p), patch(
                "src.polymarket_research.polymarket_live_harvester.STATE_FILE", st_file
            ):
                hv = PolymarketLiveHarvester(dry_run=True)
                hv.dry_run = False
                hv.holistic_v5_live_mode = True
                hv.live_bankroll = 48.04
                hv._last_known_collateral = 48.04
                hv._last_persisted_collateral = 48.04
                hv.executor.is_authenticated = True
                hv.executor.auth_mode = "LIVE"
                hv.save_state()

                acc = PAAAccountant(
                    db=MagicMock(),
                    budget=MagicMock(),
                    data_dir=td_p,
                    autonomy_cfg={"monitoring": {"accounting_discrepancy_threshold_usd": 1.50}},
                )

                # Case A: User sends +$212.00 USDC.e to 0x013A24... (onchain_pusd_only=48.04, total=260.04)
                # 1) Before wrap runs: PAAAccountant sees free_cash_pusd_only=48.04 matching state=48.04 -> ZERO false halt!
                ok_pre, diff_pre, anom_pre = acc.verify_accounting_integrity(
                    {"free_cash_pusd": 260.04, "free_cash_pusd_only": 48.04, "open_positions": []}
                )
                self.assertTrue(ok_pre, anom_pre)
                self.assertAlmostEqual(diff_pre, 0.0, places=2)

                # 2) Within <=12s, check_resolutions_and_manage_positions wraps USDC.e -> pUSD and refreshes state atomically!
                wrap_calls: list[float] = []
                hv.executor.wrap_idle_usdce_to_pusd = lambda min_usd=1.0: wrap_calls.append(min_usd) or {"wrapped": True, "amount_usd": 212.0}
                hv.executor.invalidate_collateral_cache = lambda: None
                hv.executor.get_collateral_balance = lambda ttl=0.0: 260.04
                hv.executor.set_cached_collateral = lambda v: None
                hv._last_usdce_wrap_check_ts = time.time() - 12.5
                await hv.check_resolutions_and_manage_positions()

                self.assertEqual(len(wrap_calls), 1)
                self.assertAlmostEqual(float(hv._last_known_collateral), 260.04, places=2)
                self.assertEqual(hv._current_equity_tier, "SCALE")
                persisted = json.loads(st_file.read_text(encoding="utf-8"))
                self.assertAlmostEqual(float(persisted["live_bankroll"]), 260.04, places=2)

                ok_post, diff_post, anom_post = acc.verify_accounting_integrity(
                    {"free_cash_pusd": 260.04, "free_cash_pusd_only": 260.04, "open_positions": []}
                )
                self.assertTrue(ok_post, anom_post)
                self.assertAlmostEqual(diff_post, 0.0, places=2)

    def test_10_subcent_001_tick_fak_buy_alignment_and_partial_sweep(self) -> None:
        from src.polymarket_research.polymarket_live_executor import PolymarketLiveExecutor
        from src.polymarket_research.riskless_protocol_v2_expansion import align_subcent_fak_buy_limit_and_shares

        # 1) Exact reproduction of live NBA AFF1_FROZEN_SUBPERIOD_COLLAPSE 7-share ask @ $0.9890 (`max_eff = 0.995`):
        #    Previously quantized to `0.0` shares (`step_c = 10` shares); now aligns limit to `$0.990` -> `7.0` shares!
        px_7, q_7 = align_subcent_fak_buy_limit_and_shares(7.0, 0.9890, 0.9950, 39.58, fee_rate=0.0, min_shares=5.0)
        self.assertAlmostEqual(px_7, 0.9900, places=4)
        self.assertAlmostEqual(q_7, 7.0, places=2)

        # 2) $263.86 SCALE-tier 39-share clip @ $0.9910 (`max_eff = 0.995`):
        #    Previously truncated `39 -> 30` shares (-23%); now aligns limit to `$0.9920` -> `38.75` shares!
        px_39, q_39 = align_subcent_fak_buy_limit_and_shares(39.0, 0.9910, 0.9950, 39.58, fee_rate=0.0, min_shares=5.0)
        self.assertAlmostEqual(px_39, 0.9920, places=4)
        self.assertGreaterEqual(q_39, 38.75)

        # 3) Verify PolymarketLiveExecutor.execute_snipe_order(..., allow_partial_fak=True) sweeps all 7.0 shares
        #    on a book with 7.0 shares @ $0.9890 when dispatched with aligned limit $0.9900 ($6.93 notional)!
        ex = PolymarketLiveExecutor(dry_run=True)
        bk_aff1 = {"asks": [{"price": 0.9890, "size": 7.0}], "bids": [{"price": 0.9800, "size": 25.0}]}
        res = ex.execute_snipe_order(
            trade_id="TEST_AFF1_7SH",
            token_id="tok_aff1",
            target_token="YES",
            notional_usd=round(q_7 * px_7, 4),
            target_price=px_7,
            side="BUY",
            depth_hurdle=1.0,
            market_id="7037975",
            condition_id="0xaff1",
            market_fee_rate=0.0,
            market_fee_exponent=1.0,
            max_price_ceiling=px_7,
            max_ticket_cap=45.0,
            min_price_floor=0.50,
            prefetched_book=bk_aff1,
            allow_partial_fak=True,
            min_order_shares=5.0,
        )
        self.assertTrue(res.success, res.error)
        self.assertAlmostEqual(float(res.size), 7.0, places=2)

    def test_11_deposit_equity_step_up_maker_upsize_preempt(self) -> None:
        import threading
        from src.polymarket_research.riskless_protocol_v2_expansion import sync_pending_intents_on_collateral_refresh

        hv = MagicMock()
        hv.dry_run = False
        ev_small = threading.Event()
        ev_full = threading.Event()
        hv._maker_anchor_preempt_events = {"BOND1_MKR_SMALL": ev_small, "BOND1_MKR_FULL": ev_full}
        hv._maker_anchor_preempt_reasons = {}
        hv.pending_entry_intents = {
            "INT_SMALL": {
                "live_maker_anchor_inflight": True,
                "inflight_key": "BOND1_MKR_SMALL",
                "notional_usd": 6.97,
                "matched_notional_usd": 0.0,
            },
            "INT_FULL": {
                "live_maker_anchor_inflight": True,
                "inflight_key": "BOND1_MKR_FULL",
                "notional_usd": 38.84,
                "matched_notional_usd": 0.0,
            },
        }
        changed = sync_pending_intents_on_collateral_refresh(hv, 48.04, 263.86)
        self.assertTrue(changed)
        self.assertTrue(ev_small.is_set())
        self.assertEqual(hv._maker_anchor_preempt_reasons.get("BOND1_MKR_SMALL"), "EQUITY_STEP_UP_UPSIZE")
        self.assertFalse(ev_full.is_set())


_PM_DATA_ISO = None


def setUpModule() -> None:
    global _PM_DATA_ISO
    import tests as _tests_pkg

    _PM_DATA_ISO = _tests_pkg.PolymarketDataIsolation().enter()


def tearDownModule() -> None:
    global _PM_DATA_ISO
    if _PM_DATA_ISO is not None:
        _PM_DATA_ISO.exit()
        _PM_DATA_ISO = None


if __name__ == "__main__":
    unittest.main()
