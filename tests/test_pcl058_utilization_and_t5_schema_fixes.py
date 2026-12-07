"""
PCL-058 Unit Tests: Live Harvester Capital Utilization Unlock + Wave-3 T5 Live-Schema Fixes.
Pure stdlib unittest, zero live network calls, deterministic, pure LF.
"""

from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: F401

import scripts.auto_graduate_shadow_winners as agsw
import scripts.barbell_shadow_arena as bsa
from src.directional_alpha.barbell_shadow_strategies import L2BookSnapshot
from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER
from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester
from src.polymarket_research.riskless_protocol_v2_expansion import (
    manage_v8_lp_2b_post_clinch_tail_lock,
    prepare_sll_stalk_guard,
    record_sll_exit_cooldown,
)


def _mk_book(tid: str, bid: float, ask: float, size: float = 500.0, ts: float = 1796360000.0) -> L2BookSnapshot:
    return L2BookSnapshot(
        token_id=tid,
        bids=((round(bid, 4), size),),
        asks=((round(ask, 4), size),),
        ts=ts,
    )


class TestPCL058HarvesterUtilizationFixes(unittest.TestCase):
    def test_01_auto_graduate_overlay_skips_noop_rewrite_and_strips_dirty(self) -> None:
        now_ts = 1796360000.0
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            lab_dir = root / "shadow_rewards_lab"
            prod_dir = root / "polymarket"
            lab_dir.mkdir(parents=True, exist_ok=True)
            prod_dir.mkdir(parents=True, exist_ok=True)
            cfg_p = root / "strategy.json"
            ov_p = prod_dir / "auto_grad_config_overlay.json"
            log_p = lab_dir / "auto_graduation_events.jsonl"
            live_p = prod_dir / "live_harvester_state.json"
            bb_p = root / "barbell_shadow_state.json"

            base_cfg = {
                "directional": {"riskless_only_mode": True},
                "riskless_boxes": {
                    "enable_v8_lp_2a_cover_floor_complete_set": False,
                    "freeze_domain_a_auto_graduation": True,
                    "paused_riskless_sleeves": ["LP_2A_COVER_FLOOR_COMPLETE_SET"],
                },
            }
            cfg_p.write_text(json.dumps(base_cfg, indent=2) + "\n", encoding="utf-8")
            live_p.write_text(json.dumps({"live_bankroll": 210.0, "reconciled_nav_usd": 210.0}) + "\n", encoding="utf-8")
            bb_p.write_text(json.dumps({"tracks": {}, "updated_at_utc": "2026-12-04T04:00:00Z"}) + "\n", encoding="utf-8")

            # Dirty overlay has a stale v8_lp_2a_* key -> first run MUST clean it and log once.
            dirty_ov = {
                "schema": "dominus_auto_grad_config_overlay_v1",
                "updated_at_utc": "2026-11-29T00:00:00+00:00",
                "domain_a_frozen": True,
                "set_deltas": {
                    "riskless_boxes.v8_lp_2a_stale_param": 123,
                    "riskless_boxes.enable_v8_lp_2a_cover_floor_complete_set": False,
                    "riskless_boxes.v8_lp_2a_allow_managed_loss_quoter": False,
                },
                "remove_paused_riskless_sleeves": [],
                "add_paused_riskless_sleeves": ["LP_2A_COVER_FLOOR_COMPLETE_SET"],
            }
            ov_p.write_text(json.dumps(dirty_ov, indent=2) + "\n", encoding="utf-8")

            agsw.run_auto_graduation_cycle(
                lab_dir=lab_dir,
                prod_data_dir=prod_dir,
                strategy_config_path=cfg_p,
                master_stop_paths=(),
                barbell_state_path=bb_p,
                apply=True,
                now_ts=now_ts,
            )
            cleaned_ov = json.loads(ov_p.read_text(encoding="utf-8"))
            self.assertNotIn("riskless_boxes.v8_lp_2a_stale_param", cleaned_ov["set_deltas"])
            ev_lines_1 = [json.loads(x) for x in log_p.read_text(encoding="utf-8").splitlines() if x.strip()]
            strip_cnt_1 = sum(1 for e in ev_lines_1 if e.get("action") == "STRIPPED_STALE_DOMAIN_A_OVERLAY")
            self.assertEqual(strip_cnt_1, 1)

            # Pin an explicit old mtime; second run on the ALREADY-CLEAN overlay must NOT rewrite overlay_path!
            pinned_mtime = 1796000000.0
            os.utime(ov_p, (pinned_mtime, pinned_mtime))
            agsw.run_auto_graduation_cycle(
                lab_dir=lab_dir,
                prod_data_dir=prod_dir,
                strategy_config_path=cfg_p,
                master_stop_paths=(),
                barbell_state_path=bb_p,
                apply=True,
                now_ts=now_ts + 1800.0,
            )
            self.assertAlmostEqual(ov_p.stat().st_mtime, pinned_mtime, places=2)
            ev_lines_2 = [json.loads(x) for x in log_p.read_text(encoding="utf-8").splitlines() if x.strip()]
            strip_cnt_2 = sum(1 for e in ev_lines_2 if e.get("action") == "STRIPPED_STALE_DOMAIN_A_OVERLAY")
            self.assertEqual(strip_cnt_2, 1)

    def test_02_hot_reload_preserves_fast_clinch_0998_and_preempts_overcap(self) -> None:
        GLOBAL_GOVERNANCE_MANAGER.maybe_reload(force=True)
        now_f = 1796360000.0
        hv = PolymarketLiveHarvester(dry_run=True)
        preempted_calls: list[tuple[str, set[str]]] = []
        hv._preempt_resting_maker_anchors = lambda reason="", market_ids=None: preempted_calls.append(
            (str(reason), set(market_ids or ()))
        )
        hv.pending_entry_intents = {
            # Fast-clinch BOND1 at $0.998 with expiry_ts within 14400s -> MUST survive!
            "i_fc_exp": {
                "live_maker_anchor_inflight": True,
                "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                "market_id": "M_FC_EXP_998",
                "anchor_bid_px": 0.998,
                "expiry_ts": now_f + 3600.0,
                "matched_notional_usd": 0.0,
            },
            # Fast-clinch BOND2 at $0.998 with fast_clinch_tier=True -> MUST survive!
            "i_fc_flag": {
                "live_maker_anchor_inflight": True,
                "sleeve_source": "BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY",
                "market_id": "M_FC_FLAG_998",
                "anchor_bid_px": 0.998,
                "fast_clinch_tier": True,
                "matched_notional_usd": 0.0,
            },
            # Already partially filled intent -> MUST NOT be preempted by hot reload!
            "i_partial": {
                "live_maker_anchor_inflight": True,
                "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                "market_id": "M_PARTIAL_998",
                "anchor_bid_px": 0.998,
                "matched_notional_usd": 12.0,
            },
            # Generic BOND1 at $0.998 with >14400s lockup & no fast-clinch flag -> MUST be preempted!
            "i_slow_over": {
                "live_maker_anchor_inflight": True,
                "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                "market_id": "M_SLOW_OVER_998",
                "anchor_bid_px": 0.998,
                "expiry_ts": now_f + 30000.0,
                "matched_notional_usd": 0.0,
            },
            # Generic BOND1 at $0.998 with missing expiry & no fast-clinch flag (legacy test_v82 case) -> MUST be preempted!
            "i_generic_over": {
                "live_maker_anchor_inflight": True,
                "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                "market_id": "M_GEN_OVER_998",
                "anchor_bid_px": 0.998,
            },
        }
        GLOBAL_GOVERNANCE_MANAGER.request_sighup_reload()
        asyncio.run(hv._apply_governance_hot_reload(now_f))
        cap_calls = [mids for rsn, mids in preempted_calls if rsn == "GOVERNANCE_CAP:BOND1_MAX_BID"]
        self.assertEqual(len(cap_calls), 1)
        self.assertEqual(cap_calls[0], {"M_SLOW_OVER_998", "M_GEN_OVER_998"})

    def test_03_lp2b_commits_target_exit_price_before_paired_bid_error(self) -> None:
        now_f = 1796360000.0
        cancel_calls: list[str] = []
        post_calls: list[tuple[str, float, float]] = []
        cp_calls: list[int] = []

        class _FakeExec:
            def __init__(self) -> None:
                self.reservation_records: dict = {}

            def post_maker_exit_order(self, tok_id: str, ask_px: float, rem_sh: float, side: str = "SELL", neg_risk=None):
                post_calls.append((tok_id, ask_px, rem_sh))
                return {"success": True, "orderID": f"oid_exit_{len(post_calls)}"}

            def post_maker_entry_order(self, *args, **kwargs):
                return {"success": True, "orderID": "oid_pb"}

            def cancel_order(self, oid: str):
                cancel_calls.append(oid)
                return {"is_canceled": True, "matched": 0.0}

        def _old_sig_free_collat(for_engine: str = ""):
            # Reproduces exact production bug: old signature lacks `rb_cfg` kwarg!
            cp_calls.append(1)
            return 150.0

        tail_bk_win = {"bids": [{"price": "0.996", "size": "100"}], "asks": [{"price": "0.999", "size": "100"}], "minimum_tick_size": "0.001"}
        tail_bk_opp = {"bids": [{"price": "0.001", "size": "100"}], "asks": [{"price": "0.004", "size": "100"}], "minimum_tick_size": "0.001"}
        pos = {
            "trade_id": "pos_1",
            "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
            "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
            "status": "POSITION_CONFIRMED",
            "market_id": "7562424",
            "condition_id": "cid_7562424",
            "token_id": "tok_7562424_y",
            "opp_token_id": "tok_7562424_n",
            "target_token": "YES",
            "remaining_shares": 25.0,
            "notional_usd": 24.90,
            "entry_price": 0.996,
            "expiry_ts": now_f + 3600.0,
            "neg_risk": False,
            "daily_pool_usd": 50.0,
            "rewards_min_size": 5.0,
            "rewards_max_spread_cents": 3.5,
            "holding_rewards_enabled": True,
            "_latest_book": tail_bk_win,
            "_latest_opp_book": tail_bk_opp,
        }
        rb_cfg = {
            "enable_v8_lp_2b_post_clinch_tail_lock": True,
            "v8_lp_2b_enable_paired_bid_for_qmin": True,
        }
        hv = types.SimpleNamespace(
            dry_run=False,
            live_bankroll=180.0,
            _last_known_collateral=180.0,
            active_positions={"pos_1": pos},
            pending_entry_intents={},
            executor=_FakeExec(),
            control_plane=types.SimpleNamespace(available_free_collateral_usd=_old_sig_free_collat),
            _lp_reward_market_meta={},
            _pos_market_ws=types.SimpleNamespace(
                get_book=lambda tok, max_age_sec=15.0: tail_bk_win if tok == "tok_7562424_y" else tail_bk_opp
            ),
            save_state=lambda: None,
        )

        with mock.patch(
            "src.polymarket_research.riskless_protocol_v2_expansion.get_v8_riskless_boxes_config",
            return_value=rb_cfg,
        ), mock.patch(
            "src.polymarket_research.riskless_protocol_v2_expansion._load_clob_rewards_market_index_cached",
            return_value=({}, {}),
        ):
            r1 = manage_v8_lp_2b_post_clinch_tail_lock(hv, now_ts=now_f)
            self.assertEqual(r1["posted_count"], 1)
            self.assertEqual(pos["exit_order_id"], "oid_exit_1")
            self.assertAlmostEqual(float(pos["target_exit_price"]), 0.999, places=4)
            self.assertTrue(pos["v8_lp_2b_active"])

            # Second pass 1s later MUST keep the existing exit order with 0 cancels / 0 reposts!
            r2 = manage_v8_lp_2b_post_clinch_tail_lock(hv, now_ts=now_f + 1.0)
            self.assertEqual(r2["kept_count"], 1)
            self.assertEqual(r2["posted_count"], 0)
            self.assertEqual(len(cancel_calls), 0)
            self.assertEqual(len(post_calls), 1)

    def test_04_sp2_liquid_convergence_vs_wall_and_illiquid_controls(self) -> None:
        now_t = 1796360000.0
        # 1) Liquid SP2 (vol=$12,500) during natural endgame convergence (repost_n_in=2, elapsed=5s)
        #    MUST NOT trigger fast-stalk or poison sibling game markets in evt_stalk_map!
        hv_liq = types.SimpleNamespace(live_bankroll=180.0)
        cand_liq = {
            "sleeve_source": "SP2_NBA_ENDGAME_LOCK",
            "event_id": "1422138",
            "leg_a_market_id": "7562424",
            "expiry_ts": now_t + 900.0,
            "volume_24h_usd": 12500.0,
        }
        prepare_sll_stalk_guard(
            hv_liq, "dk_sp2_liq", cand_liq,
            repost_n_in=2, posted_elapsed_s=5.0,
            default_max_repegs=3, b1_buried_s=20.0, now_ts=now_t, is_outbid_now=True,
        )
        self.assertFalse(bool(cand_liq.get("_fast_stalk_detected")))
        self.assertEqual(getattr(hv_liq, "_sll_event_stalk_until", {}), {})
        self.assertEqual(cand_liq["_max_outbid_repegs"], 5)

        # 2) Liquid SP2 non-$0.999-wall buried cooldowns: [20, 45, 90, 180]s
        cds_liq = [
            record_sll_exit_cooldown(
                hv_liq, f"SP2_LIQ_{i}", True, False, False, 0, now_t + i * 30.0,
                market_id="7562424",
                buried_reason="outbid at $0.9550 (posted $0.9540) >= 35s",
                ask_depth_usd=200.0,
                volume_24h_usd=12500.0,
                sleeve_src="SP2_NBA_ENDGAME_LOCK",
            )
            for i in range(4)
        ]
        self.assertEqual(cds_liq, [20.0, 45.0, 90.0, 180.0])

        # First buried exit after 1 repeg on liquid SP2 -> 45s (NOT 600s!)
        hv_rp = types.SimpleNamespace(live_bankroll=180.0)
        cd_rp = record_sll_exit_cooldown(
            hv_rp, "SP2_RP", True, False, False, 1, now_t,
            market_id="7562425",
            buried_reason="outbid at $0.9600 (posted $0.9590) >= 35s",
            ask_depth_usd=200.0,
            volume_24h_usd=5000.0,
            sleeve_src="SP2_NBA_ENDGAME_LOCK",
        )
        self.assertEqual(cd_rp, 45.0)

        # 3) Control: Liquid SP2 hitting $0.999 wall STILL gets [600, 1200, 2400, 3600]s!
        hv_wall = types.SimpleNamespace()
        cds_wall = [
            record_sll_exit_cooldown(
                hv_wall, f"SP2_W_{i}", True, False, False, 0, now_t + i * 30.0,
                market_id="7562426",
                buried_reason="outbid at $0.9990 (posted $0.9920) >= 10s",
                ask_depth_usd=50.0,
                volume_24h_usd=25000.0,
                sleeve_src="SP2_NBA_ENDGAME_LOCK",
            )
            for i in range(4)
        ]
        self.assertEqual(cds_wall, [600.0, 1200.0, 2400.0, 3600.0])

        # 4) Control: Illiquid SP2 (<$500 vol) STILL gets [180, 600, 1800]s!
        hv_ill = types.SimpleNamespace()
        cds_ill = [
            record_sll_exit_cooldown(
                hv_ill, f"SP2_ILL_{i}", True, False, False, 0, now_t + i * 30.0,
                market_id="7562427",
                buried_reason="outbid at $0.9500 (posted $0.9490) >= 35s",
                ask_depth_usd=50.0,
                volume_24h_usd=200.0,
                sleeve_src="SP2_NBA_ENDGAME_LOCK",
            )
            for i in range(3)
        ]
        self.assertEqual(cds_ill, [180.0, 600.0, 1800.0])


class TestPCL058Wave3T5SchemaFixes(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.arena = bsa.BarbellShadowArena(out_dir=Path(self._tmp.name), nav_usd=1000.0)

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_05_t5a_aggregates_split_fills_per_wallet_before_100_floor(self) -> None:
        now_ts = 1796360000.0
        cid_ok = "0x" + "a" * 64
        cid_small = "0x" + "b" * 64

        def _fake_http(url: str, *args, **kwargs):
            if "/v2/leaderboard" in url:
                if "category=POLITICS" in url:
                    return {
                        "data": [
                            {"user_id": "0xspec1", "pnl": 20000.0, "volume": 100000.0},
                            {"user_id": "0xspec2", "pnl": 18000.0, "volume": 100000.0},
                            {"user_id": "0xspec3", "pnl": 15000.0, "volume": 100000.0},
                        ]
                    }
                return {"data": []}
            if "/v2/activity?user=0xspec1" in url:
                return {
                    "data": [
                        {"timestamp": now_ts - 600, "side": "BUY", "condition_id": cid_ok, "usdc_size": 50.0, "price": 0.45, "outcome": "Yes"}
                        for _ in range(5)
                    ] + [
                        {"timestamp": now_ts - 600, "side": "BUY", "condition_id": cid_small, "usdc_size": 40.0, "price": 0.45, "outcome": "Yes"}
                        for _ in range(2)
                    ]
                }
            if "/v2/activity?user=0xspec2" in url:
                return {
                    "data": [
                        {"timestamp": now_ts - 300, "side": "BUY", "condition_id": cid_ok, "usdc_size": 50.0, "price": 0.47, "outcome": "Yes"}
                        for _ in range(5)
                    ] + [
                        {"timestamp": now_ts - 300, "side": "BUY", "condition_id": cid_small, "usdc_size": 40.0, "price": 0.47, "outcome": "Yes"}
                        for _ in range(2)
                    ]
                }
            return {"data": []}

        with mock.patch.object(bsa, "_http_json", side_effect=_fake_http):
            cohorts = bsa.fetch_smart_money_cohort_signals(now_ts, max_wallets=8)

        self.assertIn(cid_ok, cohorts)
        self.assertEqual(cohorts[cid_ok]["n_specialists"], 2)
        self.assertAlmostEqual(cohorts[cid_ok]["cohort_notional_usd"], 500.0, places=2)
        self.assertAlmostEqual(cohorts[cid_ok]["cohort_avg_entry_px"], 0.46, places=3)
        # Wallets with total < $100 remain excluded!
        self.assertNotIn(cid_small, cohorts)

    def test_06_t5c_supplements_nba_cfb_and_balances_spreads_plus_totals(self) -> None:
        now_ts = 1796360000.0
        future_gs = "2026-12-05 23:00:00+00"

        def _mk_full_game(eid: str, title: str, slug: str, team_a: str) -> dict:
            mkts = []
            # 10 spreads listed BEFORE 10 totals (exact live Gamma ordering that starved totals!)
            for k in range(1, 11):
                mid_p = 0.50 + (k - 5) * 0.04
                mkts.append({
                    "id": f"{eid}_sp_{k}",
                    "question": f"Spread: {team_a} (-{k}.5)",
                    "groupItemTitle": f"Spread -{k}.5",
                    "sportsMarketType": "spreads",
                    "gameStartTime": future_gs,
                    "bestBid": round(mid_p - 0.01, 2),
                    "bestAsk": round(mid_p + 0.01, 2),
                    "clobTokenIds": json.dumps([f"{eid}_sy_{k}", f"{eid}_sn_{k}"]),
                    "outcomes": json.dumps(["Yes", "No"]),
                    "volumeNum": 20000.0,
                })
            for k in range(1, 11):
                mid_p = 0.50 + (k - 5) * 0.04
                mkts.append({
                    "id": f"{eid}_tot_{k}",
                    "question": f"{title}: O/U {215 + k}.5",
                    "groupItemTitle": f"O/U {215 + k}.5",
                    "sportsMarketType": "totals",
                    "gameStartTime": future_gs,
                    "bestBid": round(mid_p - 0.01, 2),
                    "bestAsk": round(mid_p + 0.01, 2),
                    "clobTokenIds": json.dumps([f"{eid}_ty_{k}", f"{eid}_tn_{k}"]),
                    "outcomes": json.dumps(["Over", "Under"]),
                    "volumeNum": 20000.0,
                })
            return {
                "id": eid,
                "title": title,
                "tags": [{"slug": slug}],
                "endDate": "2026-12-06T03:00:00Z",
                "markets": mkts,
            }

        cfb_ev = _mk_full_game("ev_cfb_1", "Texas vs. Georgia", "college-football", "Georgia")
        nba_ev = _mk_full_game("ev_nba_1", "Celtics vs. Knicks", "nba", "Celtics")

        def _fake_http(url: str, *args, **kwargs):
            if "tag_slug=games" in url:
                return [cfb_ev]
            if "tag_slug=nba" in url:
                return [nba_ev]
            return []

        with mock.patch.object(bsa, "_http_json", side_effect=_fake_http):
            snap = bsa.fetch_gamma_sports_alt_trees_and_combat(now_ts)

        trees = {e["id"]: e for e in snap["alt_trees"]}
        self.assertIn("ev_cfb_1", trees)
        self.assertIn("ev_nba_1", trees)
        self.assertEqual(trees["ev_cfb_1"]["league"], "CFB")
        self.assertEqual(trees["ev_nba_1"]["league"], "NBA")
        for eid_k in ("ev_cfb_1", "ev_nba_1"):
            smts = [m["sportsMarketType"] for m in trees[eid_k]["markets"]]
            self.assertEqual(smts.count("spreads"), 6)
            self.assertEqual(smts.count("totals"), 6)

    def test_07_t5h_ufc_decision_retention_wide_anchor_veto_and_tennis_futures_filter(self) -> None:
        now_ts = 1796360000.0
        future_gs = "2026-12-07 03:00:00+00"

        # A) UFC 5-round main event: 5 round totals appear BEFORE ufc_method_of_finish!
        ufc_ev_raw = {
            "id": "ufc_main_1",
            "title": "UFC: Adesanya vs. Magomedov",
            "endDate": "2026-12-07T06:00:00Z",
            "markets": [
                {"id": "u_ml", "question": "Adesanya vs. Magomedov", "sportsMarketType": "moneyline", "gameStartTime": future_gs, "clobTokenIds": json.dumps(["uml_y", "uml_n"]), "outcomes": json.dumps(["Yes", "No"])},
                *[
                    {"id": f"u_tot_{r}", "question": f"O/U {r}.5 Rounds", "sportsMarketType": "totals", "gameStartTime": future_gs, "clobTokenIds": json.dumps([f"ut_{r}_y", f"ut_{r}_n"]), "outcomes": json.dumps(["Over", "Under"])}
                    for r in range(5)
                ],
                {"id": "u_dist", "question": "Fight to Go the Distance?", "sportsMarketType": "ufc_go_the_distance", "gameStartTime": future_gs, "clobTokenIds": json.dumps(["ud_y", "ud_n"]), "outcomes": json.dumps(["Yes", "No"]), "volumeNum": 5000.0},
                {"id": "u_ko", "question": "Will the fight be won by KO or TKO?", "sportsMarketType": "ufc_method_of_victory", "gameStartTime": future_gs, "clobTokenIds": json.dumps(["uko_y", "uko_n"]), "outcomes": json.dumps(["Yes", "No"]), "volumeNum": 3000.0},
                {"id": "u_sub", "question": "Will the fight be won by submission?", "sportsMarketType": "ufc_method_of_victory", "gameStartTime": future_gs, "clobTokenIds": json.dumps(["usub_y", "usub_n"]), "outcomes": json.dumps(["Yes", "No"]), "volumeNum": 3000.0},
                {"id": "u_dec", "question": "Will the fight be won by decision?", "sportsMarketType": "ufc_method_of_finish", "gameStartTime": future_gs, "clobTokenIds": json.dumps(["udec_y", "udec_n"]), "outcomes": json.dumps(["Yes", "No"]), "volumeNum": 3000.0},
            ],
        }
        # B) Tennis futures (NO moneyline) vs real BO3 match (has moneyline + set 1 + total sets)
        tennis_futures = {
            "id": "ten_fut_1",
            "title": "2027 Men's Australian Open Winner",
            "endDate": "2027-01-31T00:00:00Z",
            "markets": [
                {"id": f"tf_{k}", "question": f"Will Player {k} win?", "sportsMarketType": "", "clobTokenIds": json.dumps([f"tfy_{k}", f"tfn_{k}"]), "outcomes": json.dumps(["Yes", "No"])}
                for k in range(5)
            ],
        }
        tennis_match = {
            "id": "ten_bo3_1",
            "title": "ATP: Alcaraz vs. Sinner",
            "endDate": "2026-12-06T00:00:00Z",
            "markets": [
                {"id": "tm_s1", "question": "Set 1 Winner: Alcaraz vs. Sinner", "sportsMarketType": "tennis_first_set_winner", "gameStartTime": future_gs, "clobTokenIds": json.dumps(["ts1_y", "ts1_n"]), "outcomes": json.dumps(["Yes", "No"])},
                {"id": "tm_ts", "question": "Total Sets O/U 2.5", "sportsMarketType": "tennis_set_totals", "gameStartTime": future_gs, "clobTokenIds": json.dumps(["tts_y", "tts_n"]), "outcomes": json.dumps(["Over", "Under"])},
                {"id": "tm_ml", "question": "Alcaraz vs. Sinner", "sportsMarketType": "moneyline", "gameStartTime": future_gs, "clobTokenIds": json.dumps(["tml_y", "tml_n"]), "outcomes": json.dumps(["Yes", "No"])},
            ],
        }

        def _fake_http(url: str, *args, **kwargs):
            if "tag_slug=ufc" in url:
                return [ufc_ev_raw]
            if "tag_slug=tennis" in url:
                return [tennis_futures, tennis_match]
            return []

        with mock.patch.object(bsa, "_http_json", side_effect=_fake_http):
            snap = bsa.fetch_gamma_sports_alt_trees_and_combat(now_ts)

        self.assertEqual(len(snap["ufc"]), 1)
        ufc_smts = [m["sportsMarketType"] for m in snap["ufc"][0]["markets"]]
        self.assertNotIn("totals", ufc_smts)
        self.assertIn("ufc_method_of_finish", ufc_smts)

        self.assertEqual([e["id"] for e in snap["tennis"]], ["ten_bo3_1"])
        self.assertEqual(snap["tennis"][0]["markets"][0]["sportsMarketType"], "moneyline")

        # C) Wide-anchor UFC phantom midpoint MUST be vetoed!
        books_wide = {
            "ud_y": _mk_book("ud_y", 0.56, 0.59, ts=now_ts),       # tight Distance book (spr=0.03)
            "ud_n": _mk_book("ud_n", 0.41, 0.44, ts=now_ts),
            "udec_y": _mk_book("udec_y", 0.30, 0.50, ts=now_ts),   # WIDE phantom Decision book (spr=0.20!)
            "udec_n": _mk_book("udec_n", 0.50, 0.70, ts=now_ts),
            "uko_y": _mk_book("uko_y", 0.10, 0.65, ts=now_ts),     # WIDE KO book (spr=0.55!)
            "uko_n": _mk_book("uko_n", 0.35, 0.90, ts=now_ts),
            "usub_y": _mk_book("usub_y", 0.05, 0.45, ts=now_ts),   # WIDE Sub book (spr=0.40!)
            "usub_n": _mk_book("usub_n", 0.55, 0.95, ts=now_ts),
        }
        self.arena._cycle_track_diag = {}
        self.arena._eval_t5h_combat_and_esports_trees(
            esports_events=[], ufc_events=snap["ufc"], tennis_events=[], books=books_wide, now_ts=now_ts,
        )
        t5h_tr = self.arena.state["tracks"]["T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES"]
        self.assertEqual(t5h_tr.get("resting_quotes") or {}, {})
        self.assertGreaterEqual(int(self.arena._cycle_track_diag["T5H"].get("ufc_wide_anchor", 0)), 2)

        # D) Tight anchor Decision book (0.42/0.46, spr=0.04) vs mispriced Distance (0.56/0.59) DOES fire!
        books_tight = {
            "ud_y": _mk_book("ud_y", 0.56, 0.59, ts=now_ts),
            "ud_n": _mk_book("ud_n", 0.41, 0.44, ts=now_ts),
            "udec_y": _mk_book("udec_y", 0.42, 0.46, ts=now_ts),
            "udec_n": _mk_book("udec_n", 0.54, 0.58, ts=now_ts),
        }
        self.arena._eval_t5h_combat_and_esports_trees(
            esports_events=[], ufc_events=snap["ufc"], tennis_events=[], books=books_tight, now_ts=now_ts,
        )
        self.assertGreaterEqual(len(t5h_tr.get("resting_quotes") or {}), 1)


if __name__ == "__main__":
    unittest.main()
