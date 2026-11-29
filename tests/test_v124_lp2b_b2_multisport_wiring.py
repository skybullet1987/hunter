#!/usr/bin/env python3
"""
Dominus v12.4 Live Orchestrator Integration Tests:
  1. `V8_LP_2B` full `clob_rewards_market_index.json` hydration (`by_condition_id` & `by_market_id`, 300s TTL, fail-safe).
  2. Equity-adaptive `LP_2A` limits wiring in `step_v8_lp_2a_cover_floor_orchestrator` across `$211 -> $2,500` NAV + override parity.
  3. Multi-sport `SP2` discovery & live emission across `NBA`, `NHL`, `NFL`, `CFB`, `NCAAB` (incl. `ncaa-cbb`, women's exclusion, 0-NBA slate).
  4. Per-sport UTC (`>=2` losses/day) & initial-15-trade probation kill switch isolation (halts only offending sport; preserves other sports & pure-R0).
  5. Evidence-gated `B2` / `SP2` clip auto-scaling (`$7.50` default -> `$15/$25/$50`, fail-closed on `<85%` trailing-10 WR or R1 breaker, `<= 15%` D-007).
  6. `CM_B2_PYTH_SESSION_NO_LOCK` shadow recording fix in `--riskless-bridge-only` mode (strictly shadow-only; zero live emits).
"""

from __future__ import annotations

import asyncio
import json
import os
import tempfile
import time
import types
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

from src.polymarket_research import alpha_124_shadow_daemon as a124
from src.polymarket_research import polymarket_live_harvester as plh
from src.polymarket_research import riskless_protocol_v2_expansion as rp2
from src.polymarket_research import stage_c_zero_loss_velocity as scv
from src.polymarket_research.tradfi_sports_zero_fee_engine import NY_TZ, PythBarrierRungSpec
from src.polymarket_research.uma_nba_endgame_engine import LiveSportGameState


class TestV124LP2BB2MultiSportWiring(unittest.TestCase):
    def test_01_lp2b_full_rewards_index_hydration_and_cache_ttl(self) -> None:
        now_ts = 1_795_600_000.0
        cid_bond1 = "0x" + "A1" * 32
        cid_sp2 = "0x" + "B2" * 32
        cid_b2 = "0x" + "C3" * 32

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            # Empty midbook candidate doc — none of these tail winners exist in `v8_lp_cover_floor_candidates.json`!
            cand_p = td_p / "v8_lp_cover_floor_candidates.json"
            cand_p.write_text(json.dumps({"generated_ts": now_ts, "candidates": []}), encoding="utf-8")

            rew_idx_p = td_p / "clob_rewards_market_index.json"
            rew_doc = {
                "schema": "dominus_clob_rewards_index_v1",
                "generated_ts": now_ts,
                "condition_count": 2,
                "market_count": 1,
                "by_condition_id": {
                    cid_bond1.lower(): {
                        "daily_pool_usd": 45.0,
                        "rewards_min_size": 10.0,
                        "rewards_max_spread_cents": 3.5,
                        "holding_rewards_enabled": False,
                    },
                    cid_sp2.lower(): {
                        "daily_pool_usd": 60.0,
                        "rewards_min_size": 10.0,
                        "rewards_max_spread_cents": 3.5,
                        "holding_rewards_enabled": True,
                    },
                },
                "by_market_id": {
                    "MKT_B2_TAIL": {
                        "daily_pool_usd": 35.0,
                        "rewards_min_size": 10.0,
                        "rewards_max_spread_cents": 3.5,
                        "holding_rewards_enabled": False,
                    },
                },
            }
            rew_idx_p.write_text(json.dumps(rew_doc), encoding="utf-8")

            posted_exits = []
            posted_entries = []

            class _FakeEx2B:
                _tick_size_cache = {"T_B1": 0.001, "T_SP2": 0.001, "T_B2": 0.001}
                reservation_records = {}

                def post_maker_exit_order(self, tok, px, sh, side="SELL", neg_risk=False):
                    oid = f"exit_{len(posted_exits) + 1}_{tok}"
                    posted_exits.append((tok, px, sh, side))
                    return {"success": True, "orderID": oid}

                def post_maker_entry_order(self, tok, px, sh, side="BUY", neg_risk=False):
                    oid = f"bid_{len(posted_entries) + 1}_{tok}"
                    posted_entries.append((tok, px, sh, side))
                    return {"success": True, "orderID": oid}

            tail_book_win = {
                "bids": [{"price": "0.994", "size": "200"}],
                "asks": [{"price": "0.998", "size": "200"}],
            }
            tail_book_opp = {
                "bids": [{"price": "0.002", "size": "200"}],
                "asks": [{"price": "0.006", "size": "200"}],
            }

            harv = types.SimpleNamespace(
                dry_run=False,
                executor=_FakeEx2B(),
                _last_known_collateral=180.0,
                _v8_lp_2a_candidates_path=cand_p,
                _v8_clob_rewards_index_path=rew_idx_p,
                _riskless_boxes_cfg={
                    "enable_v8_lp_2b_post_clinch_tail_lock": True,
                    "v8_lp_2b_enable_paired_bid_for_qmin": True,
                },
                active_positions={
                    "POS_BOND1": {
                        "trade_id": "POS_BOND1",
                        "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                        "market_id": "MKT_BOND1_ONLY_CID",
                        "condition_id": cid_bond1,  # Mixed-case matched via by_condition_id!
                        "token_id": "T_B1",
                        "opp_token_id": "T_B1_OPP",
                        "target_token": "YES",
                        "status": "POSITION_CONFIRMED",
                        "remaining_shares": 15.0,
                        "entry_price": 0.985,
                        "_latest_book": tail_book_win,
                        "_latest_opp_book": tail_book_opp,
                    },
                    "POS_SP2": {
                        "trade_id": "POS_SP2",
                        "sleeve": "SP2_NBA_ENDGAME_LOCK",
                        "market_id": "MKT_SP2_ONLY_CID",
                        "condition_id": cid_sp2,  # SP2 winner matched via by_condition_id!
                        "token_id": "T_SP2",
                        "opp_token_id": "T_SP2_OPP",
                        "target_token": "YES",
                        "status": "POSITION_CONFIRMED",
                        "remaining_shares": 12.0,
                        "entry_price": 0.972,
                        # Stale zero/False fields from entry time MUST fall back to hydrated rewards index!
                        "daily_pool_usd": 0.0,
                        "rewards_min_size": 0.0,
                        "rewards_max_spread_cents": None,
                        "holding_rewards_enabled": False,
                        "_latest_book": tail_book_win,
                        "_latest_opp_book": tail_book_opp,
                    },
                    "POS_B2": {
                        "trade_id": "POS_B2",
                        "sleeve": "B2_BARRIER_NO_LOCK",
                        "market_id": "MKT_B2_TAIL",  # B2 winner matched via by_market_id!
                        "condition_id": cid_b2,
                        "token_id": "T_B2",
                        "opp_token_id": "T_B2_OPP",
                        "target_token": "NO",
                        "status": "POSITION_CONFIRMED",
                        "remaining_shares": 12.0,
                        "entry_price": 0.970,
                        "_latest_book": tail_book_win,
                        "_latest_opp_book": tail_book_opp,
                    },
                },
            )

            res = rp2.manage_v8_lp_2b_post_clinch_tail_lock(harv, now_ts=now_ts)
            self.assertTrue(res["enabled"])
            self.assertEqual(res["posted_count"], 3)
            self.assertEqual(res["skipped_count"], 0)
            self.assertEqual(len(posted_exits), 3)
            self.assertTrue(all(px == 0.999 for _, px, _, _ in posted_exits))
            # Two-sided paired passive bids posted for Q_min > 0 on all 3 tail reward pools!
            self.assertEqual(len(posted_entries), 3)
            for pid in ("POS_BOND1", "POS_SP2", "POS_B2"):
                self.assertTrue(harv.active_positions[pid]["v8_lp_2b_active"])
                self.assertTrue(harv.active_positions[pid]["v8_lp_2b_eval"].get("paired_two_sided_qmin_active"))
                self.assertEqual(harv.active_positions[pid]["v8_lp_2b_eval"].get("opportunity_class"), "CLASS_A")

            # Verify 300s TTL in-memory cache hit and reload after 301s
            c1 = harv._lp2b_clob_rewards_index_cache
            self.assertEqual(c1[2], now_ts)
            res2 = rp2.manage_v8_lp_2b_post_clinch_tail_lock(harv, now_ts=now_ts + 120.0)
            self.assertEqual(res2["kept_count"], 3)
            self.assertEqual(harv._lp2b_clob_rewards_index_cache[2], now_ts)  # Cache hit!
            res3 = rp2.manage_v8_lp_2b_post_clinch_tail_lock(harv, now_ts=now_ts + 305.0)
            self.assertEqual(res3["kept_count"], 3)
            self.assertEqual(harv._lp2b_clob_rewards_index_cache[2], now_ts + 305.0)  # Reloaded after TTL!

            # Fail-safe when rewards index is missing or malformed JSON
            harv_miss = types.SimpleNamespace(
                dry_run=False,
                executor=_FakeEx2B(),
                _v8_lp_2a_candidates_path=cand_p,
                _v8_clob_rewards_index_path=td_p / "does_not_exist.json",
                _riskless_boxes_cfg={"enable_v8_lp_2b_post_clinch_tail_lock": True},
                active_positions={"P1": dict(harv.active_positions["POS_BOND1"], exit_order_id=None)},
            )
            r_miss = rp2.manage_v8_lp_2b_post_clinch_tail_lock(harv_miss, now_ts=now_ts)
            self.assertEqual(r_miss["posted_count"], 0)
            self.assertEqual(r_miss["skipped_count"], 1)

            bad_p = td_p / "bad_index.json"
            bad_p.write_text("{broken json", encoding="utf-8")
            harv_miss._v8_clob_rewards_index_path = bad_p
            r_bad = rp2.manage_v8_lp_2b_post_clinch_tail_lock(harv_miss, now_ts=now_ts)
            self.assertEqual(r_bad["posted_count"], 0)
            self.assertEqual(r_bad["skipped_count"], 1)

    def test_02_lp2a_equity_adaptive_limits_wiring_and_override_parity(self) -> None:
        now_ts = 1_795_600_000.0
        with tempfile.TemporaryDirectory() as td:
            cand_p = Path(td) / "v8_lp_cover_floor_candidates.json"
            cand_p.write_text(json.dumps({"generated_ts": now_ts, "candidates": []}), encoding="utf-8")

            class _IdleEx:
                def get_collateral_balance(self):
                    return 0.0

            # 1) Production-style (`_riskless_boxes_cfg` absent -> uses live config + equity-adaptive progression)
            expected_tiers = [
                (211.0, "BASE_LT_280", 8, 25.0, 1.00),
                (285.0, "STAGE1_280", 9, 35.0, 1.23),
                (360.0, "STAGE2_350", 10, 40.0, 1.40),
                (500.0, "STAGE3_QMIN50_480", 12, 60.0, 2.10),
                (1000.0, "STAGE4_QMIN100_950", 18, 115.0, 4.03),
                (2500.0, "STAGE5_QMIN200_2200", 28, 230.0, 8.05),
            ]
            for nav_u, exp_tier, exp_slots, exp_slot_u, exp_scr in expected_tiers:
                harv = types.SimpleNamespace(
                    dry_run=False,
                    executor=_IdleEx(),
                    _last_known_collateral=nav_u,
                    _v8_lp_2a_candidates_path=cand_p,
                    active_positions={},
                    closed_positions=[],
                    pending_entry_intents={},
                )
                rp2.step_v8_lp_2a_cover_floor_orchestrator(harv, now_ts=now_ts)
                summ = harv.lp2a_runtime_summary
                self.assertEqual(summ["adaptive_tier"], exp_tier, msg=f"NAV={nav_u}")
                self.assertEqual(summ["effective_max_slots"], exp_slots, msg=f"NAV={nav_u}")
                self.assertAlmostEqual(summ["effective_max_slot_usd"], exp_slot_u, places=2, msg=f"NAV={nav_u}")
                self.assertAlmostEqual(summ["effective_max_scratch_usd"], exp_scr, places=2, msg=f"NAV={nav_u}")

            # 2) Explicit unit-test overrides in `_riskless_boxes_cfg` MUST be respected even at $1,000 NAV!
            harv_ov = types.SimpleNamespace(
                dry_run=False,
                executor=_IdleEx(),
                _last_known_collateral=1000.0,
                _v8_lp_2a_candidates_path=cand_p,
                _riskless_boxes_cfg={
                    "enable_v8_lp_2a_cover_floor_complete_set": True,
                    "v8_lp_2a_max_concurrent_slots": 3,
                    "v8_lp_2a_max_slot_usd": 20.0,
                    "v8_lp_2a_max_scratch_loss_usd": 0.90,
                },
                active_positions={},
                closed_positions=[],
                pending_entry_intents={},
            )
            rp2.step_v8_lp_2a_cover_floor_orchestrator(harv_ov, now_ts=now_ts)
            self.assertEqual(harv_ov.lp2a_runtime_summary["effective_max_slots"], 3)
            self.assertAlmostEqual(harv_ov.lp2a_runtime_summary["effective_max_slot_usd"], 20.0, places=2)
            self.assertAlmostEqual(harv_ov.lp2a_runtime_summary["effective_max_scratch_usd"], 0.90, places=2)

            # 3) Explicit opt-out (`v8_lp_2a_enable_equity_adaptive_scaling=False`) disables scaling at $1,000 NAV
            harv_off = types.SimpleNamespace(
                dry_run=False,
                executor=_IdleEx(),
                _last_known_collateral=1000.0,
                _v8_lp_2a_candidates_path=cand_p,
                _riskless_boxes_cfg={
                    "enable_v8_lp_2a_cover_floor_complete_set": True,
                    "v8_lp_2a_enable_equity_adaptive_scaling": False,
                },
                active_positions={},
                closed_positions=[],
                pending_entry_intents={},
            )
            rp2.step_v8_lp_2a_cover_floor_orchestrator(harv_off, now_ts=now_ts)
            self.assertEqual(harv_off.lp2a_runtime_summary["adaptive_tier"], "BASE_STATIC")
            self.assertEqual(harv_off.lp2a_runtime_summary["effective_max_slots"], 8)
            self.assertAlmostEqual(harv_off.lp2a_runtime_summary["effective_max_scratch_usd"], 1.00, places=2)

            # 4) Verify Stage 3 ($500 NAV, max_slot_usd=$60, q_min=50) allows >50-share KKT entry (old 50-share ceiling lifted!)
            cand_q50 = {
                "mode": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "opportunity_class": "CLASS_A",
                "managed_faml_quoter": True,
                "market_id": "MKT_Q50",
                "condition_id": "0x" + "55" * 32,
                "event_id": "EVT_Q50",
                "yes_token_id": "TY_50",
                "no_token_id": "TN_50",
                "question": "Will a dozen eggs cost between $2.30 and $2.40 in December?",
                "slug": "dozen-eggs-december-230-240",
                "daily_pool_usd": 300.0,
                "rewards_min_size": 50.0,
                "our_quote_shares": 50.0,
                "rewards_max_spread_cents": 4.5,
                "end_ts": now_ts + 7 * 86400.0,
                "bid_yes_px": 0.48,
                "bid_no_px": 0.48,
                "bid_sum": 0.96,
                "yes_bid_wall_3c": 1800.0,
                "no_bid_wall_3c": 1800.0,
                "market_liquidity_usd": 12000.0,
                "market_age_hours": 120.0,
                "volume_24hr": 1200.0,
                "worst_case_single_fill_pnl_per_share": 0.005,
                "competing_pool_q_upper_bound": 200.0,
                "our_q_min_score": 30.0,
                "alpha_q_factor": 0.60,
                "rest_book_fresh": True,
            }
            cand_p.write_text(json.dumps({"generated_ts": now_ts, "candidates": [cand_q50]}), encoding="utf-8")
            posted_batch = []

            class _BatchEx:
                def get_collateral_balance(self):
                    return 500.0

                def post_maker_entry_orders_batch(self, orders):
                    posted_batch.extend(orders)
                    return [{"success": True, "orderID": f"db_{i}"} for i, _ in enumerate(orders)]

                def get_market_book(self, tok):
                    return {
                        "bids": [
                            {"price": "0.49", "size": "900"},
                            {"price": "0.48", "size": "900"},
                            {"price": "0.47", "size": "900"},
                        ],
                        "asks": [{"price": "0.51", "size": "900"}],
                    }

            class _WsQ50:
                def get_book(self, tok, max_age_sec=5.0):
                    return {
                        "bids": [
                            {"price": "0.49", "size": "900"},
                            {"price": "0.48", "size": "900"},
                            {"price": "0.47", "size": "900"},
                        ],
                        "asks": [{"price": "0.51", "size": "900"}],
                    }

            harv_500 = types.SimpleNamespace(
                dry_run=True,
                executor=_BatchEx(),
                _pos_market_ws=_WsQ50(),
                _last_known_collateral=500.0,
                _v8_lp_2a_candidates_path=cand_p,
                active_positions={},
                closed_positions=[],
                pending_entry_intents={},
            )
            # M1 F1: Default repo config keeps LP_2A paused
            r_paused = rp2.step_v8_lp_2a_cover_floor_orchestrator(harv_500, now_ts=now_ts)
            self.assertIsNone(r_paused.get("entered"))

            # Explicit governance opt-in (without overriding _riskless_boxes_cfg) exercises $500 NAV adaptive upsizing
            from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER

            with mock.patch.dict(
                GLOBAL_GOVERNANCE_MANAGER.snapshot["riskless_boxes"],
                {
                    "enable_v8_lp_2a_cover_floor_complete_set": True,
                    "v8_lp_2a_allow_managed_loss_quoter": True,
                    "v8_lp_2a_defensive_behind_l1_ticks": 0,
                    "v8_lp_2a_enable_domain_a_jump_filter": False,
                    "paused_riskless_sleeves": [],
                },
            ):
                r_500 = rp2.step_v8_lp_2a_cover_floor_orchestrator(harv_500, now_ts=now_ts)
            self.assertIsNotNone(r_500.get("entered"))
            self.assertGreaterEqual(int(r_500["entered"]["entry_shares"]), 55)
            # PCL-038: DUAL_BUY unit_cost=$0.96 allows floor($60/$0.96)=62sh ($59.52 <= $60.00 slot cap).
            self.assertLessEqual(int(r_500["entered"]["entry_shares"]), 63)
            self.assertLessEqual(float(r_500["entered"].get("entry_cost_usd", 0.0)), 60.01)

    def test_03_multisport_sp2_wiring_discovery_emission_and_harvester_sport_tag(self) -> None:
        now_ts = 1_795_600_000.0
        daemon = a124.Alpha124ShadowDaemon(single_scan=True, riskless_bridge_only=True)
        # Ensure NBA games is EMPTY so we prove NHL/NFL/CFB/NCAAB execute independently!
        daemon.nba_games = {}

        def _mk_event(ev_id, slug, series_slug, title, mkt_id, cid, out_a, out_b, tok_a, tok_b):
            return {
                "id": ev_id,
                "slug": slug,
                "seriesSlug": series_slug,
                "title": title,
                "endDate": datetime.fromtimestamp(now_ts + 3600.0, tz=timezone.utc).isoformat(),
                "startTime": datetime.fromtimestamp(now_ts - 7200.0, tz=timezone.utc).isoformat(),
                "negRisk": False,
                "markets": [
                    {
                        "id": mkt_id,
                        "conditionId": cid,
                        "slug": slug,
                        "question": title,
                        "sportsMarketType": "moneyline",
                        "outcomes": json.dumps([out_a, out_b]),
                        "clobTokenIds": json.dumps([tok_a, tok_b]),
                        "acceptingOrders": True,
                        "closed": False,
                        "archived": False,
                        "negRisk": False,
                        "feesEnabled": False,
                        "endDate": datetime.fromtimestamp(now_ts + 3600.0, tz=timezone.utc).isoformat(),
                    }
                ],
            }

        nhl_ev = _mk_event("EV_NHL_1", "nhl-vgk-edm-2026-11-24", "nhl-2026", "Golden Knights vs. Oilers", "M_NHL_1", "0x" + "11" * 32, "Golden Knights", "Oilers", "TOK_NHL_W", "TOK_NHL_L")
        nfl_ev = _mk_event("EV_NFL_1", "nfl-gb-lar-2026-11-24", "nfl-2026", "Packers vs. Rams", "M_NFL_1", "0x" + "22" * 32, "Packers", "Rams", "TOK_NFL_W", "TOK_NFL_L")
        cfb_ev = _mk_event("EV_CFB_1", "cfb-miaoh-wmich-2026-11-24", "cfb-2026", "Miami (OH) vs. Western Michigan", "M_CFB_1", "0x" + "33" * 32, "Miami (OH)", "Western Michigan", "TOK_CFB_W", "TOK_CFB_L")
        cbb_ev = _mk_event("EV_CBB_1", "cbb-tcu-mia-2026-11-24", "ncaa-cbb", "TCU Horned Frogs vs. Miami Hurricanes", "M_CBB_1", "0x" + "44" * 32, "TCU Horned Frogs", "Miami Hurricanes", "TOK_CBB_W", "TOK_CBB_L")

        daemon.multisport_sp2_events = {
            "EV_NHL_1": ("NHL", nhl_ev),
            "EV_NFL_1": ("NFL", nfl_ev),
            "EV_CFB_1": ("CFB", cfb_ev),
            "EV_CBB_1": ("NCAAB", cbb_ev),
        }
        self.assertTrue(daemon.has_live_multisport_sp2_window(now_ts))

        fake_boards = {
            "NHL": [
                LiveSportGameState(
                    sport="NHL", event_id="ESPN_NHL_1",
                    home_team="Edmonton Oilers", away_team="Vegas Golden Knights",
                    home_abbr="EDM", away_abbr="VGK",
                    home_aliases=("oilers", "edmonton oilers", "edmonton"),
                    away_aliases=("golden knights", "vegas golden knights", "vegas"),
                    home_score=1, away_score=4, period=3, clock_sec=90.0,
                    state="in", completed=False, is_overtime=False, fetched_at_ts=now_ts,
                )
            ],
            "NFL": [
                LiveSportGameState(
                    sport="NFL", event_id="ESPN_NFL_1",
                    home_team="Los Angeles Rams", away_team="Green Bay Packers",
                    home_abbr="LAR", away_abbr="GB",
                    home_aliases=("rams", "los angeles rams"),
                    away_aliases=("packers", "green bay packers"),
                    home_score=10, away_score=28, period=4, clock_sec=120.0,
                    state="in", completed=False, is_overtime=False, fetched_at_ts=now_ts,
                )
            ],
            "CFB": [
                LiveSportGameState(
                    sport="CFB", event_id="ESPN_CFB_1",
                    home_team="Western Michigan Broncos", away_team="Miami (OH) RedHawks",
                    home_abbr="WMU", away_abbr="M-OH",
                    home_aliases=("western michigan", "western michigan broncos"),
                    away_aliases=("miami (oh)", "miami oh", "miami (oh) redhawks"),
                    home_score=14, away_score=31, period=4, clock_sec=0.0,
                    state="post", completed=True, is_overtime=False, fetched_at_ts=now_ts,
                )
            ],
            "NCAAB": [
                LiveSportGameState(
                    sport="NCAAB", event_id="ESPN_CBB_1",
                    home_team="Miami Hurricanes", away_team="TCU Horned Frogs",
                    home_abbr="MIA", away_abbr="TCU",
                    home_aliases=("miami hurricanes", "miami (fl)"),
                    away_aliases=("tcu horned frogs", "tcu"),
                    home_score=58, away_score=74, period=2, clock_sec=50.0,
                    state="in", completed=False, is_overtime=False, fetched_at_ts=now_ts,
                )
            ],
        }

        books_map = {}
        for tok_w, tok_l in (
            ("TOK_NHL_W", "TOK_NHL_L"),
            ("TOK_NFL_W", "TOK_NFL_L"),
            ("TOK_CFB_W", "TOK_CFB_L"),
            ("TOK_CBB_W", "TOK_CBB_L"),
        ):
            books_map[tok_w] = {
                "bids": [{"price": "0.955", "size": "150"}],
                "asks": [{"price": "0.962", "size": "150"}],
            }
            books_map[tok_l] = {
                "bids": [{"price": "0.030", "size": "150"}],
                "asks": [{"price": "0.045", "size": "150"}],
            }

        emitted_taker = []
        emitted_maker = []

        async def _fake_books_batch(toks, timeout=3.0):
            return {t: books_map[t] for t in toks if t in books_map}

        async def _fake_open_shadow(**kw):
            return False  # Exercise BOTH taker emit AND maker emit paths!

        async def _fake_post_mkr(**kw):
            return True

        daemon.fetch_books_batch = _fake_books_batch
        daemon.open_shadow_position = _fake_open_shadow
        daemon.post_shadow_maker_entry = _fake_post_mkr
        daemon.emit_live_single_leg_lock_candidate = lambda **kw: emitted_taker.append(kw) or True
        daemon.emit_live_single_leg_maker_lock_candidate = lambda **kw: emitted_maker.append(kw) or True

        opps_out = []
        with mock.patch.object(a124, "fetch_espn_multisport_scoreboards_sync", return_value=fake_boards):
            asyncio.run(daemon.scan_nba_endgame_locks(opps_out, now_ts=now_ts))

        tkr_sports = {e["asset"] for e in emitted_taker}
        mkr_sports = {e["asset"] for e in emitted_maker}
        self.assertEqual(tkr_sports, {"NHL", "NFL", "CFB", "NCAAB"})
        self.assertEqual(mkr_sports, {"NHL", "NFL", "CFB", "NCAAB"})
        for e in emitted_taker:
            self.assertEqual(e["sleeve_source"], "SP2_NBA_ENDGAME_LOCK")
            self.assertEqual(e["bk_win"]["_s2_meta"]["sport"], e["asset"])
            if e["asset"] == "CFB":
                self.assertTrue(e["bk_win"]["_s2_meta"].get("is_final"))
                self.assertTrue(e["deterministic_clinch_verified"])

        # Verify PolymarketLiveHarvester._make_single_leg_lock_pos tags `sport` and `sport_tag`
        harv_stub = types.SimpleNamespace(dry_run=True)
        rec_nhl = plh.PolymarketLiveHarvester._make_single_leg_lock_pos(
            harv_stub, "TID_NHL_1", "SINGLE_LEG_LOCK", "SP2_NBA_ENDGAME_LOCK", "NHL", "lock_1leg",
            "M_NHL_1", "0x" + "11" * 32, "TOK_NHL_W", "YES", False, 7.0, 6.72, 0.0, 0.0, 1.0,
            "zero_fee", now_ts + 600.0, now_ts, 0.0, "OID_1", True,
        )
        self.assertEqual(rec_nhl["sport"], "NHL")
        self.assertEqual(rec_nhl["sport_tag"], "NHL")
        self.assertEqual(rec_nhl["asset"], "NHL")

    def test_04_per_sport_utc_and_probation_kill_switch_isolation(self) -> None:
        now_ts = time.time()
        prev_day_ts = now_ts - 2 * 86400.0
        rb_cfg = {
            "strict_pure_riskless_mode": True,
            "enable_guarded_r1_canaries_live": True,
            "enable_guarded_r1_fillable_bands": True,
            "enable_r1_daily_loss_breaker": True,
            "isolate_faml_and_r1_daily_loss_breakers": True,
            "r1_max_daily_loss_usd": 7.50,
            "r1_max_daily_gross_loss_usd": 12.00,
            "r1_max_daily_losses_per_sleeve": 3,
            "r1_min_p_model_fillable": 0.965,
            "paused_riskless_sleeves": [],
        }

        # 1) NHL suffers 2 small losses today (-$2 each = -$4 total < $7.50 net cap and < 3 sleeve losses).
        #    Must halt ONLY NHL while keeping NBA, NFL, B2, and pure-R0 running!
        harv_nhl = types.SimpleNamespace(
            dry_run=False,
            executor=types.SimpleNamespace(dry_run=False),
            closed_positions=[
                {"sleeve": "SP2_NBA_ENDGAME_LOCK", "sport": "NHL", "asset": "NHL", "notional_usd": 6.0, "net_pnl_usd": -2.0, "won": False, "entry_ts": now_ts - 600, "exit_ts": now_ts - 300},
                {"sleeve": "SP2_NBA_ENDGAME_LOCK", "sport": "NHL", "asset": "NHL", "notional_usd": 6.0, "net_pnl_usd": -2.0, "won": False, "entry_ts": now_ts - 200, "exit_ts": now_ts - 60},
                # Zero-fill record for NBA must be ignored!
                {"sleeve": "SP2_NBA_ENDGAME_LOCK", "sport": "NBA", "asset": "NBA", "status": "NOT_EXECUTED", "notional_usd": 0.0, "net_pnl_usd": -5.0, "won": False, "entry_ts": now_ts - 100, "exit_ts": now_ts - 50},
            ],
        )
        v_nhl = scv.evaluate_sp2_per_sport_kill_switch(harv_nhl, rb_cfg, sport="NHL", now_ts=now_ts)
        self.assertIsNotNone(v_nhl)
        self.assertIn("SP2_SPORT_DAILY_LOSS_KILL_SWITCH:NHL", v_nhl)
        self.assertIsNotNone(scv.evaluate_r1_and_faml_daily_loss_breaker(harv_nhl, rb_cfg, sleeve="SP2_NBA_ENDGAME_LOCK", now_ts=now_ts, sport="NHL"))
        self.assertIsNone(scv.evaluate_r1_and_faml_daily_loss_breaker(harv_nhl, rb_cfg, sleeve="SP2_NBA_ENDGAME_LOCK", now_ts=now_ts, sport="NBA"))
        self.assertIsNone(scv.evaluate_r1_and_faml_daily_loss_breaker(harv_nhl, rb_cfg, sleeve="SP2_NBA_ENDGAME_LOCK", now_ts=now_ts, sport="NFL"))
        self.assertIsNone(scv.evaluate_r1_and_faml_daily_loss_breaker(harv_nhl, rb_cfg, sleeve="B2_BARRIER_NO_LOCK", now_ts=now_ts))

        # Gate check: NHL SP2 vetoed, NBA SP2 allowed, pure-R0 C1 allowed!
        with mock.patch.object(scv, "is_unmocked_live_clob_harvester", return_value=True):
            gate_nhl = scv.check_strict_pure_riskless_candidate_gate(
                harv_nhl,
                {"sleeve_source": "SP2_NBA_ENDGAME_LOCK", "box_type": "SINGLE_LEG_LOCK", "asset": "NHL", "sport": "NHL", "p_model": 0.985},
                rb_cfg,
            )
            self.assertIsNotNone(gate_nhl)
            self.assertIn("SP2_SPORT_DAILY_LOSS_KILL_SWITCH:NHL", gate_nhl)
            gate_nba = scv.check_strict_pure_riskless_candidate_gate(
                harv_nhl,
                {"sleeve_source": "SP2_NBA_ENDGAME_LOCK", "box_type": "SINGLE_LEG_LOCK", "asset": "NBA", "sport": "NBA", "p_model": 0.985},
                rb_cfg,
            )
            self.assertIsNone(gate_nba)
            gate_c1 = scv.check_strict_pure_riskless_candidate_gate(
                harv_nhl,
                {"sleeve_source": "C1_BINARY_COMPLETE_SET", "box_type": "COMPLETE_SET", "asset": "BTC", "box_cost_net": 0.985},
                rb_cfg,
            )
            self.assertIsNone(gate_c1)

        # 2) Initial-15-trade probation kill switch (`>=2` losses in first 15 live trades on DIFFERENT UTC days)
        cfb_trades = [
            {"sleeve": "SP2_NBA_ENDGAME_LOCK", "sport": "CFB", "asset": "CFB", "notional_usd": 6.0, "net_pnl_usd": 0.25, "won": True, "entry_ts": prev_day_ts - 86400 * (10 - i), "exit_ts": prev_day_ts - 86400 * (10 - i) + 600}
            for i in range(10)
        ] + [
            {"sleeve": "SP2_NBA_ENDGAME_LOCK", "sport": "CFB", "asset": "CFB", "notional_usd": 6.0, "net_pnl_usd": -2.0, "won": False, "entry_ts": prev_day_ts, "exit_ts": prev_day_ts + 600},
            {"sleeve": "SP2_NBA_ENDGAME_LOCK", "sport": "CFB", "asset": "CFB", "notional_usd": 6.0, "net_pnl_usd": -2.0, "won": False, "entry_ts": now_ts - 500, "exit_ts": now_ts - 100},
        ]
        # NBA passes first 15 trades cleanly (15W/0L), then has 1 loss yesterday and 1 loss today -> NOT halted!
        nba_trades = [
            {"sleeve": "SP2_NBA_ENDGAME_LOCK", "sport": "NBA", "asset": "NBA", "notional_usd": 6.0, "net_pnl_usd": 0.25, "won": True, "entry_ts": prev_day_ts - 86400 * (20 - i), "exit_ts": prev_day_ts - 86400 * (20 - i) + 600}
            for i in range(15)
        ] + [
            {"sleeve": "SP2_NBA_ENDGAME_LOCK", "sport": "NBA", "asset": "NBA", "notional_usd": 6.0, "net_pnl_usd": -1.5, "won": False, "entry_ts": prev_day_ts, "exit_ts": prev_day_ts + 600},
            {"sleeve": "SP2_NBA_ENDGAME_LOCK", "sport": "NBA", "asset": "NBA", "notional_usd": 6.0, "net_pnl_usd": -1.5, "won": False, "entry_ts": now_ts - 500, "exit_ts": now_ts - 100},
        ]
        harv_prob = types.SimpleNamespace(dry_run=False, closed_positions=cfb_trades + nba_trades)
        v_cfb = scv.evaluate_sp2_per_sport_kill_switch(harv_prob, rb_cfg, sport="CFB", now_ts=now_ts)
        self.assertIsNotNone(v_cfb)
        self.assertIn("SP2_SPORT_PROBATION_KILL_SWITCH:CFB:losses=2/2:n=12", v_cfb)
        self.assertIsNone(scv.evaluate_sp2_per_sport_kill_switch(harv_prob, rb_cfg, sport="NBA", now_ts=now_ts))

    def test_05_evidence_gated_r1_clip_auto_scaling_and_sizing_wiring(self) -> None:
        now_ts = 1_795_600_000.0
        prior_ts = now_ts - 5 * 86400.0

        def _mk_closed(sleeve: str, n_win: int, n_loss: int, *, losses_last: bool = False):
            recs = []
            if losses_last:
                seq = [True] * n_win + [False] * n_loss
            else:
                seq = [False] * n_loss + [True] * n_win
            for idx, is_w in enumerate(seq):
                recs.append({
                    "sleeve": sleeve,
                    "notional_usd": 6.50,
                    "net_pnl_usd": 0.25 if is_w else -3.0,
                    "won": is_w,
                    "entry_ts": prior_ts + idx * 100.0,
                    "exit_ts": prior_ts + idx * 100.0 + 50.0,
                })
            # Add noisy zero-fill / flat records that MUST be ignored!
            recs.append({"sleeve": sleeve, "status": "NOT_EXECUTED", "notional_usd": 0.0, "net_pnl_usd": 1.0, "won": True, "entry_ts": prior_ts})
            recs.append({"sleeve": sleeve, "notional_usd": 6.0, "net_pnl_usd": 0.0, "won": None, "entry_ts": prior_ts})
            return recs

        # 1) Today's baseline: 11W/0L @ $211 -> stays strictly at $7.50
        h_today = types.SimpleNamespace(dry_run=True, closed_positions=_mk_closed("B2_BARRIER_NO_LOCK", 11, 0))
        self.assertAlmostEqual(scv.compute_evidence_gated_r1_clip_cap_usd(h_today, "B2_BARRIER_NO_LOCK", 211.0, 7.50, now_ts=now_ts), 7.50)

        # 2) Needs BOTH wins AND NAV: 25W/0L @ $300 -> $7.50; 15W/0L @ $1000 -> $7.50
        h_25 = types.SimpleNamespace(dry_run=True, closed_positions=_mk_closed("B2_BARRIER_NO_LOCK", 25, 0))
        self.assertAlmostEqual(scv.compute_evidence_gated_r1_clip_cap_usd(h_25, "B2_BARRIER_NO_LOCK", 300.0, 7.50, now_ts=now_ts), 7.50)
        h_15 = types.SimpleNamespace(dry_run=True, closed_positions=_mk_closed("B2_BARRIER_NO_LOCK", 15, 0))
        self.assertAlmostEqual(scv.compute_evidence_gated_r1_clip_cap_usd(h_15, "B2_BARRIER_NO_LOCK", 1000.0, 7.50, now_ts=now_ts), 7.50)

        # 3) Tier 1: wins>=20, losses<=1, nav>=350 -> min(15.0, nav*0.035)
        h_20_1 = types.SimpleNamespace(dry_run=True, closed_positions=_mk_closed("B2_BARRIER_NO_LOCK", 20, 1))
        self.assertAlmostEqual(scv.compute_evidence_gated_r1_clip_cap_usd(h_20_1, "B2_BARRIER_NO_LOCK", 350.0, 7.50, now_ts=now_ts), 12.25)
        self.assertAlmostEqual(scv.compute_evidence_gated_r1_clip_cap_usd(h_20_1, "B2_BARRIER_NO_LOCK", 450.0, 7.50, now_ts=now_ts), 15.00)

        # 4) Tier 2: wins>=30, losses<=1, nav>=500 -> min(25.0, nav*0.035)
        h_30_1 = types.SimpleNamespace(dry_run=True, closed_positions=_mk_closed("SP2_NBA_ENDGAME_LOCK", 30, 1))
        self.assertAlmostEqual(scv.compute_evidence_gated_r1_clip_cap_usd(h_30_1, "SP2_NBA_ENDGAME_LOCK", 500.0, 7.50, now_ts=now_ts), 17.50)
        self.assertAlmostEqual(scv.compute_evidence_gated_r1_clip_cap_usd(h_30_1, "SP2_NBA_ENDGAME_LOCK", 800.0, 7.50, now_ts=now_ts), 25.00)

        # 5) Tier 3: wins>=50, losses<=2, nav>=1000 -> min(50.0, nav*0.035)
        h_50_2 = types.SimpleNamespace(dry_run=True, closed_positions=_mk_closed("B2_BARRIER_NO_LOCK", 50, 2, losses_last=False))
        self.assertAlmostEqual(scv.compute_evidence_gated_r1_clip_cap_usd(h_50_2, "B2_BARRIER_NO_LOCK", 1000.0, 7.50, now_ts=now_ts), 35.00)
        self.assertAlmostEqual(scv.compute_evidence_gated_r1_clip_cap_usd(h_50_2, "B2_BARRIER_NO_LOCK", 1600.0, 7.50, now_ts=now_ts), 50.00)

        # 6) Fail-closed: trailing 10 has 2 losses (80% < 85% WR) -> clamps back to $7.50!
        h_50_bad_tail = types.SimpleNamespace(dry_run=True, closed_positions=_mk_closed("B2_BARRIER_NO_LOCK", 50, 2, losses_last=True))
        self.assertAlmostEqual(scv.compute_evidence_gated_r1_clip_cap_usd(h_50_bad_tail, "B2_BARRIER_NO_LOCK", 1600.0, 7.50, now_ts=now_ts), 7.50)

        # 7) Fail-closed: daily R1 loss breaker tripped -> clamps back to $7.50!
        h_brk = types.SimpleNamespace(
            dry_run=True,
            closed_positions=_mk_closed("B2_BARRIER_NO_LOCK", 30, 0)
            + [{"sleeve": "S2_RTDS_EXACT_TWAP_INTEGRATOR", "notional_usd": 8.0, "net_pnl_usd": -8.0, "won": False, "entry_ts": now_ts - 100, "exit_ts": now_ts - 50}],
        )
        self.assertAlmostEqual(
            scv.compute_evidence_gated_r1_clip_cap_usd(
                h_brk, "B2_BARRIER_NO_LOCK", 600.0, 7.50,
                rb_cfg={"isolate_faml_and_r1_daily_loss_breakers": True, "r1_max_daily_loss_usd": 7.50},
                now_ts=now_ts,
            ),
            7.50,
        )

        # 8) Wired into `maybe_cap_gatling_budget_sync` (today @ $211 -> $6.33; proven 30W/0L @ $500 -> $17.50!)
        rb_wire = {
            "gatling_enabled": True,
            "r1_max_nav_pct": 0.03,
            "b2_canary_clip_cap_usd": 7.50,
            "sp2_canary_clip_cap_usd": 7.50,
        }
        h_wire_211 = types.SimpleNamespace(
            dry_run=True, enforce_gatling_sizing=True, max_exposure=500.0, closed_positions=_mk_closed("B2_BARRIER_NO_LOCK", 11, 0)
        )
        b_211 = rp2.maybe_cap_gatling_budget_sync(
            h_wire_211, 50.0, 211.0, 0.0, "SINGLE_LEG_LOCK", "B2_BARRIER_NO_LOCK", True, rb_wire, cap_usd=50.0, reserve_u=5.0, override_legacy_cap=True
        )
        self.assertAlmostEqual(b_211, 6.33, places=2)

        h_wire_500 = types.SimpleNamespace(
            dry_run=True, enforce_gatling_sizing=True, max_exposure=500.0, closed_positions=_mk_closed("B2_BARRIER_NO_LOCK", 30, 0)
        )
        b_500 = rp2.maybe_cap_gatling_budget_sync(
            h_wire_500, 50.0, 500.0, 0.0, "SINGLE_LEG_LOCK", "B2_BARRIER_NO_LOCK", True, rb_wire, cap_usd=50.0, reserve_u=5.0, override_legacy_cap=True
        )
        self.assertAlmostEqual(b_500, 17.50, places=2)

    def test_06_cm_b2_shadow_bridge_records_in_bridge_only_mode_with_zero_live_emits(self) -> None:
        # Use a deterministic NY trading session timestamp: Tuesday 2026-11-24 14:30 ET -> end 16:00 ET (1.5h same session!)
        dt_now = datetime(2026, 11, 24, 14, 30, 0, tzinfo=NY_TZ)
        dt_end = datetime(2026, 11, 24, 16, 0, 0, tzinfo=NY_TZ)
        now_ts = dt_now.timestamp()
        end_ts = dt_end.timestamp()

        daemon = a124.Alpha124ShadowDaemon(single_scan=False, riskless_bridge_only=True)
        daemon.open_positions = {}
        daemon.pending_maker_orders = {}
        daemon.entered_keys = set()
        daemon.inflight_keys = set()
        daemon.pyth_close_ladders = {}

        # Rung 1: Taker-eligible depth-capped $25 book at $0.930 (previously killed by bridge_only skip, $100 walk, AND L/G ratio 9.0!)
        r_tkr = PythBarrierRungSpec(
            event_id="EV_NVDA_1", market_id="M_NVDA_TKR", condition_id="0x" + "77" * 32,
            asset="NVDA", horizon_group="WEEK", series_slug="nvidia-hit-price-weekly",
            question="Will NVDA hit $160 this week?", strike=160.0, direction="UP",
            yes_token="TY_NVDA_1", no_token="TN_NVDA_1",
            start_ts=now_ts - 7200.0, end_ts=end_ts, fee_rate=0.0, fee_exponent=1.0,
        )
        # Rung 2: Ask too expensive ($0.99), bid at $0.920 -> shadow maker fallback!
        r_mkr = PythBarrierRungSpec(
            event_id="EV_NVDA_2", market_id="M_NVDA_MKR", condition_id="0x" + "88" * 32,
            asset="NVDA", horizon_group="WEEK", series_slug="nvidia-hit-price-weekly",
            question="Will NVDA hit $162 this week?", strike=162.0, direction="UP",
            yes_token="TY_NVDA_2", no_token="TN_NVDA_2",
            start_ts=now_ts - 7200.0, end_ts=end_ts, fee_rate=0.0, fee_exponent=1.0,
        )
        daemon.pyth_barrier_rungs = {"M_NVDA_TKR": r_tkr, "M_NVDA_MKR": r_mkr}

        async def _fake_pyth_intraday(asset, ts):
            return {"spot": 145.0, "sigma_session": 0.42, "bars": [(now_ts - 3600.0, 146.0, 144.0)]}

        bks = {
            "TY_NVDA_1": {"bids": [{"price": "0.05", "size": "50"}], "asks": [{"price": "0.08", "size": "50"}]},
            "TN_NVDA_1": {"bids": [{"price": "0.91", "size": "50"}], "asks": [{"price": "0.93", "size": "30"}]},
            "TY_NVDA_2": {"bids": [{"price": "0.01", "size": "50"}], "asks": [{"price": "0.08", "size": "50"}]},
            "TN_NVDA_2": {"bids": [{"price": "0.92", "size": "50"}], "asks": [{"price": "0.99", "size": "50"}]},
        }

        async def _fake_books(toks, timeout=3.5):
            return {t: bks[t] for t in toks if t in bks}

        live_emits = []
        daemon._get_pyth_intraday = _fake_pyth_intraday
        daemon.fetch_books_batch = _fake_books
        daemon._append_ledger = lambda rec: None
        daemon.emit_live_single_leg_lock_candidate = lambda **kw: live_emits.append(("TAKER", kw)) or True
        daemon.emit_live_single_leg_maker_lock_candidate = lambda **kw: live_emits.append(("MAKER", kw)) or True

        opps_out = []
        asyncio.run(daemon._scan_tradfi_sports_nr_core(opps_out, now_ts))

        cm_b2_open = [p for p in daemon.open_positions.values() if p.get("sleeve") == "CM_B2_PYTH_SESSION_NO_LOCK"]
        cm_b2_mkr = [m for m in daemon.pending_maker_orders.values() if m.get("sleeve") == "CM_B2_PYTH_SESSION_NO_LOCK"]
        self.assertEqual(len(cm_b2_open), 1)
        self.assertEqual(cm_b2_open[0]["dedupe_key"], "CMB2_M_NVDA_TKR")
        self.assertEqual(len(cm_b2_mkr), 1)
        self.assertEqual(cm_b2_mkr[0]["dedupe_key"], "CMB2_MKR_M_NVDA_MKR")
        # STRICT SHADOW-ONLY INVARIANT: ZERO live emissions for CM_B2!
        cm_b2_live = [e for _, e in live_emits if e.get("sleeve_source") == "CM_B2_PYTH_SESSION_NO_LOCK"]
        self.assertEqual(cm_b2_live, [])

    def test_07_discover_markets_fetches_ncaa_cbb_and_excludes_womens_cbb(self) -> None:
        now_ts = 1_795_600_000.0
        daemon = a124.Alpha124ShadowDaemon(single_scan=True, riskless_bridge_only=True)
        fetched_urls = []

        cbb_men = {
            "id": "EV_CBB_MEN",
            "slug": "cbb-tcu-mia-2026-11-24",
            "title": "TCU Horned Frogs vs. Miami Hurricanes",
            "endDate": datetime.fromtimestamp(now_ts + 7200.0, tz=timezone.utc).isoformat(),
            "markets": [
                {
                    "id": "M_CBB_M",
                    "conditionId": "0x" + "91" * 32,
                    "slug": "cbb-tcu-mia-2026-11-24",
                    "question": "TCU Horned Frogs vs. Miami Hurricanes",
                    "sportsMarketType": "moneyline",
                    "outcomes": json.dumps(["TCU Horned Frogs", "Miami Hurricanes"]),
                    "clobTokenIds": json.dumps(["TC_A", "TC_B"]),
                    "acceptingOrders": True,
                    "closed": False,
                }
            ],
        }
        cbb_women = {
            "id": "EV_CBB_WOMEN",
            "slug": "cwbb-uconn-sc-2026-11-24",
            "title": "UConn Huskies (W) vs. South Carolina (W)",
            "endDate": datetime.fromtimestamp(now_ts + 7200.0, tz=timezone.utc).isoformat(),
            "markets": [
                {
                    "id": "M_CBB_W",
                    "conditionId": "0x" + "92" * 32,
                    "slug": "cwbb-uconn-sc-2026-11-24",
                    "question": "UConn Huskies (W) vs. South Carolina (W)",
                    "sportsMarketType": "moneyline",
                    "outcomes": json.dumps(["UConn Huskies (W)", "South Carolina (W)"]),
                    "clobTokenIds": json.dumps(["TW_A", "TW_B"]),
                    "acceptingOrders": True,
                    "closed": False,
                }
            ],
        }
        nhl_ev = {
            "id": "EV_NHL_DISC",
            "slug": "nhl-utah-min-2026-11-24",
            "title": "Utah vs. Wild",
            "endDate": datetime.fromtimestamp(now_ts + 7200.0, tz=timezone.utc).isoformat(),
            "markets": [
                {
                    "id": "M_NHL_D",
                    "conditionId": "0x" + "93" * 32,
                    "slug": "nhl-utah-min-2026-11-24",
                    "question": "Utah vs. Wild",
                    "sportsMarketType": "moneyline",
                    "outcomes": json.dumps(["Utah", "Wild"]),
                    "clobTokenIds": json.dumps(["TN_A", "TN_B"]),
                    "acceptingOrders": True,
                    "closed": False,
                }
            ],
        }

        async def _fake_fetch_json(url, timeout=5.0):
            fetched_urls.append(str(url))
            if "series_slug=ncaa-cbb" in url:
                return [cbb_men, cbb_women]
            if "series_slug=nhl-2026" in url:
                return [nhl_ev]
            return []

        daemon.fetch_json = _fake_fetch_json
        asyncio.run(daemon.discover_all_markets())

        self.assertTrue(any("series_slug=ncaa-cbb" in u for u in fetched_urls))
        self.assertTrue(any("series_slug=nhl-2026" in u for u in fetched_urls))
        self.assertIn("EV_CBB_MEN", daemon.multisport_sp2_events)
        self.assertEqual(daemon.multisport_sp2_events["EV_CBB_MEN"][0], "NCAAB")
        self.assertEqual(daemon.multisport_sp2_events["EV_CBB_MEN"][1].get("seriesSlug"), "ncaa-cbb")
        self.assertNotIn("EV_CBB_WOMEN", daemon.multisport_sp2_events)
        self.assertIn("EV_NHL_DISC", daemon.multisport_sp2_events)
        self.assertEqual(daemon.multisport_sp2_events["EV_NHL_DISC"][0], "NHL")

    def test_08_multisport_sp2_adverse_maker_cancel_on_lead_erosion(self) -> None:
        now_ts = time.time()
        daemon = a124.Alpha124ShadowDaemon(single_scan=True, riskless_bridge_only=False)
        daemon.nba_games = {}
        daemon._append_ledger = lambda rec: None
        daemon.multisport_sp2_events = {
            "EV_NHL_ADV": (
                "NHL",
                {
                    "id": "EV_NHL_ADV",
                    "slug": "nhl-vgk-edm-2026-11-24",
                    "seriesSlug": "nhl-2026",
                    "title": "Golden Knights vs. Oilers",
                    "endDate": datetime.fromtimestamp(now_ts + 3600.0, tz=timezone.utc).isoformat(),
                    "markets": [
                        {
                            "id": "M_NHL_ADV",
                            "conditionId": "0x" + "99" * 32,
                            "slug": "nhl-vgk-edm-2026-11-24",
                            "question": "Golden Knights vs. Oilers",
                            "sportsMarketType": "moneyline",
                            "outcomes": json.dumps(["Golden Knights", "Oilers"]),
                            "clobTokenIds": json.dumps(["TOK_ADV_W", "TOK_ADV_L"]),
                            "acceptingOrders": True,
                            "closed": False,
                        }
                    ],
                },
            )
        }
        # Oilers scored -> lead dropped to 1 goal (NHL 1-goal lead vetoed -> lock invalidated!)
        daemon.live_multisport_sp2_boards = {
            "NHL": [
                LiveSportGameState(
                    sport="NHL", event_id="ESPN_NHL_ADV",
                    home_team="Edmonton Oilers", away_team="Vegas Golden Knights",
                    home_abbr="EDM", away_abbr="VGK",
                    home_aliases=("oilers", "edmonton oilers"),
                    away_aliases=("golden knights", "vegas golden knights"),
                    home_score=3, away_score=4, period=3, clock_sec=90.0,
                    state="in", completed=False, is_overtime=False, fetched_at_ts=now_ts,
                )
            ]
        }
        cancel_reasons = []
        daemon._append_ledger = lambda rec: cancel_reasons.append(rec) if rec.get("event") == "SHADOW_MAKER_CANCEL" else None
        daemon.pending_maker_orders = {
            "MKR_NHL_1": {
                "order_id": "MKR_NHL_1",
                "dedupe_key": "SP2_NHL_ADV",
                "sleeve": "SP2_NBA_ENDGAME_LOCK",
                "asset_or_city": "NHL",
                "title": "Golden Knights vs. Oilers",
                "side": "YES",
                "token_id": "TOK_ADV_W",
                "resting_bid": 0.955,
                "p_model_at_post": 0.985,
                "created_ts": now_ts - 10.0,
                "close_ts": now_ts + 1800.0,
                "ttl_override_sec": 45.0,
                "extra": {"event_id": "EV_NHL_ADV", "sport": "NHL", "sport_tag": "NHL", "market_id": "M_NHL_ADV"},
            }
        }
        async def _fake_books_adv(toks, timeout=3.0):
            return {"TOK_ADV_W": {"bids": [{"price": "0.80", "size": "50"}], "asks": [{"price": "0.97", "size": "50"}]}}

        daemon.fetch_books_batch = _fake_books_adv
        asyncio.run(daemon.manage_pending_maker_orders())
        self.assertNotIn("MKR_NHL_1", daemon.pending_maker_orders)
        self.assertTrue(any(r.get("reason") == "NHL_ENDGAME_LOCK_INVALIDATED" for r in cancel_reasons))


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
