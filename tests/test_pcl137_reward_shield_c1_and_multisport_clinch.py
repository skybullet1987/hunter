"""PCL-137 Phase 1B & Phase 3 unit tests:
  1. Fix B5 / Path R0_40: Unbury verified non-disputed UMA-proposed & clinched reward pools
     (`0.970..0.9985`, `pool >= $10`, `rewards_min_size <= 25`, `verified_post_proposal_reward_shield=True`)
     while preserving legacy `<= 0.995` `MKR_REWARD_COMPLETE_SET_SHIELD` compatibility.
  2. Fix B6: Calm-book `0%`-fee `C1_BINARY_COMPLETE_SET` passive maker-first bridge emission
     (`c1_passive_maker_first=True`, `c1_maker_first_hint=True`, `>= 3.5x` hedge depth,
     `r0_reemit_suppressor` dedupe) + Linux `stage_c_zero_loss_velocity` firewall parity.
  3. New Path R0_41: 24/7 Multi-Sport irreversible mid-game Soccer milestone clinches
     (`.5`-hook `Over 0.5..4.5` & `BTTS == YES` under `>= 150s` / `Halftime` / `Final` anti-VAR guard)
     and completed sub-period clinches (`NBA`, `NCAAB`, `NHL`, `NFL` `Q1`/`1H`/`P1` Winner, `.5`-hook Spread,
     `.5`-hook Total) with `0` extra HTTP polling loops.
"""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402, F401

from src.paa_os.permissions import PermissionGate
from src.polymarket_research import alpha_124_shadow_daemon as a124
from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER
from src.polymarket_research.stage_c_zero_loss_velocity import evaluate_strict_pure_riskless_candidate
from src.polymarket_research.uma_nba_endgame_engine import (
    LiveNbaGameState,
    LiveSportGameState,
    clear_soccer_score_stability_cache,
    evaluate_multisport_subperiod_clinch_locks,
    evaluate_soccer_midgame_milestone_locks,
    extract_soccer_milestone_markets_from_events,
    parse_espn_nba_scoreboard,
    parse_espn_sport_scoreboard,
)

TOK_YES = "11111111111111111111111111111111"
TOK_NO = "22222222222222222222222222222222"


def _mk_book(bid_px: float, ask_px: float | None, *, bid_sz: float = 40.0, ask_sz: float = 40.0, tick: str = "0.001") -> dict:
    return {
        "bids": [{"price": f"{bid_px:.4f}", "size": f"{bid_sz:.2f}"}] if bid_px > 0 else [],
        "asks": [{"price": f"{ask_px:.4f}", "size": f"{ask_sz:.2f}"}] if (ask_px is not None and ask_px < 1.0) else [],
        "minimum_tick_size": tick,
        "_book_fetch_ts": time.time(),
    }


class TestPcl137RewardShieldC1AndMultisportClinch(unittest.TestCase):
    def setUp(self) -> None:
        clear_soccer_score_stability_cache()

    def _build_uma_daemon(self, now: float, win_bid: float, win_ask: float, pool_usd: float, rem_chal_sec: float = 3600.0, fee_rate: float = 0.0, uma_status: str = "proposed"):
        daemon = a124.Alpha124ShadowDaemon.__new__(a124.Alpha124ShadowDaemon)
        daemon.single_scan = False
        daemon.riskless_bridge_only = True
        daemon.entered_keys = set()
        daemon.inflight_keys = set()
        daemon.live_nba_board = []
        daemon.nba_boxscore_cache = {}
        daemon._live_emitted_lock_calls = []
        daemon._record_market_telemetry = lambda *a, **kw: None
        daemon.emit_live_single_leg_lock_candidate = lambda *a, **kw: False
        daemon.emit_live_single_leg_maker_lock_candidate = lambda **kw: daemon._live_emitted_lock_calls.append(dict(kw)) or True
        daemon.open_shadow_position = mock.AsyncMock(return_value=False)
        daemon.post_shadow_maker_entry = mock.AsyncMock(return_value=False)
        daemon._best_bid_sz = staticmethod(lambda bk: (win_bid, 30.0) if (bk or {}).get("bids") else (0.0, 0.0))
        daemon._best_ask_sz = staticmethod(lambda bk: (win_ask, 2.0) if (bk or {}).get("asks") else (0.0, 0.0))
        daemon._extract_gamma_daily_reward_pool = staticmethod(
            lambda m: float(m.get("dailyRewardUsd") or 0.0) if m.get("dailyRewardUsd") is not None else None
        )
        mkt = {
            "id": "m-rw-pcl137",
            "conditionId": "0x" + "a" * 64,
            "question": "Will ETH close above $2,500 on Friday?",
            "umaResolutionStatus": uma_status,
            "negRisk": False,
            "clobTokenIds": json.dumps([TOK_YES, TOK_NO]),
            "outcomes": json.dumps(["YES", "NO"]),
            "outcomePrices": json.dumps([0.997, 0.003]),
            "endDateIso": "2026-12-31T23:59:59Z",
            "eventId": "evt-rw-pcl137",
            "rewardsMinSize": 15.0,
            "rewardsMaxSpread": 0.01,
            "dailyRewardUsd": pool_usd,
            "feeRateBps": int(round(fee_rate * 10000)),
            "volume24hr": 2400.0,
        }
        ver_ok = {
            "verified": True,
            "domain": "CRYPTO",
            "win_index": 0,
            "win_label": "YES",
            "win_outcome_name": "Yes",
            "win_token": TOK_YES,
            "lose_token": TOK_NO,
            "fee_rate": fee_rate,
            "fee_exponent": 1.0,
            "rem_challenge_sec": rem_chal_sec,
            "proposal_age_sec": 1800.0,
            "oo_state": "proposed",
            "proposer": "0x1",
            "expiration_ts": now + rem_chal_sec,
        }
        daemon.uma_proposed_markets = {"m-rw-pcl137": mkt}
        daemon.last_uma_discovery_ts = now
        daemon.uma_onchain_cache = {"m-rw-pcl137": (now, ver_ok)}
        bk_w = _mk_book(win_bid, win_ask, bid_sz=30.0, ask_sz=2.0, tick="0.001")
        bk_l = _mk_book(0.001, 0.004, bid_sz=50.0, ask_sz=50.0, tick="0.001")
        daemon.fetch_books_batch = mock.AsyncMock(return_value={TOK_YES: bk_w, TOK_NO: bk_l})
        return daemon

    def test_01_b5_unburies_high_l1_and_10usd_reward_pools_while_preserving_legacy_band(self) -> None:
        now = time.time()
        # Case A: L1 win_bid = 0.9975 (<=2h fast liveness, 0% fee, $45/day pool) -> unburied up to 0.9985 with reward metadata!
        d_hi = self._build_uma_daemon(now, win_bid=0.9975, win_ask=0.999, pool_usd=45.0, rem_chal_sec=3600.0)
        with mock.patch(
            "src.polymarket_research.riskless_protocol_v2_expansion.augment_uma_proposed_from_universe_and_polygon",
            new=mock.AsyncMock(return_value=None),
        ), mock.patch(
            "src.polymarket_research.riskless_protocol_v2_expansion._load_clob_rewards_market_index_cached",
            return_value=({}, {}),
        ), mock.patch(
            "src.polymarket_research.alpha_124_shadow_daemon.passes_uma_bond_dispute_guard",
            return_value=True,
        ), mock.patch(
            "src.polymarket_research.alpha_124_shadow_daemon.verify_uma_against_nba_live",
            return_value=(True, "OK"),
        ), mock.patch(
            "src.polymarket_research.alpha_124_shadow_daemon.classify_market_rule_dispute_risk",
            return_value={"dispute_risk": False, "reasons": []},
        ), mock.patch.dict(
            GLOBAL_GOVERNANCE_MANAGER.snapshot.setdefault("riskless_boxes", {}),
            {"enable_mkr_reward_complete_set_shield": True},
        ):
            asyncio.run(d_hi.scan_uma_resolution_bonds([], now_ts=now))

        self.assertEqual(len(d_hi._live_emitted_lock_calls), 1)
        call_hi = d_hi._live_emitted_lock_calls[0]
        self.assertEqual(call_hi["sleeve_source"], "BOND1_UMA_RESOLUTION_CARRY")
        self.assertAlmostEqual(float(call_hi["min_resting_bid"]), 0.970, places=4)
        self.assertAlmostEqual(float(call_hi["max_resting_bid"]), 0.9985, places=4)
        self.assertAlmostEqual(float(call_hi["min_maker_edge"]), 0.0015, places=4)
        meta_hi = call_hi["bk_win"]["_s2_meta"]
        self.assertTrue(meta_hi["verified_post_proposal_reward_shield"])
        self.assertAlmostEqual(float(meta_hi["daily_pool_usd"]), 45.0, places=2)
        self.assertAlmostEqual(float(meta_hi["rewards_min_size"]), 15.0, places=2)
        self.assertAlmostEqual(float(meta_hi["rewards_max_spread_cents"]), 1.0, places=2)

        # Case B: $12/day pool (`10 <= pool < 25`) at `win_bid = 0.976` & `rem_chal_sec = 9000s (>2h)` -> max_resting_bid = 0.9980
        d_mid = self._build_uma_daemon(now, win_bid=0.976, win_ask=0.999, pool_usd=12.0, rem_chal_sec=9000.0)
        with mock.patch(
            "src.polymarket_research.riskless_protocol_v2_expansion.augment_uma_proposed_from_universe_and_polygon",
            new=mock.AsyncMock(return_value=None),
        ), mock.patch(
            "src.polymarket_research.riskless_protocol_v2_expansion._load_clob_rewards_market_index_cached",
            return_value=({}, {}),
        ), mock.patch(
            "src.polymarket_research.alpha_124_shadow_daemon.passes_uma_bond_dispute_guard",
            return_value=True,
        ), mock.patch(
            "src.polymarket_research.alpha_124_shadow_daemon.verify_uma_against_nba_live",
            return_value=(True, "OK"),
        ), mock.patch(
            "src.polymarket_research.alpha_124_shadow_daemon.classify_market_rule_dispute_risk",
            return_value={"dispute_risk": False, "reasons": []},
        ), mock.patch.dict(
            GLOBAL_GOVERNANCE_MANAGER.snapshot.setdefault("riskless_boxes", {}),
            {"enable_mkr_reward_complete_set_shield": True},
        ):
            asyncio.run(d_mid.scan_uma_resolution_bonds([], now_ts=now))

        self.assertEqual(len(d_mid._live_emitted_lock_calls), 1)
        call_mid = d_mid._live_emitted_lock_calls[0]
        self.assertAlmostEqual(float(call_mid["min_resting_bid"]), 0.970, places=4)
        self.assertAlmostEqual(float(call_mid["max_resting_bid"]), 0.9980, places=4)
        self.assertTrue(call_mid["bk_win"]["_s2_meta"]["verified_post_proposal_reward_shield"])

        # Case C: Disputed or sub-$10 pool never attaches verified_post_proposal_reward_shield
        d_low = self._build_uma_daemon(now, win_bid=0.990, win_ask=0.999, pool_usd=5.0, rem_chal_sec=3600.0)
        with mock.patch(
            "src.polymarket_research.riskless_protocol_v2_expansion.augment_uma_proposed_from_universe_and_polygon",
            new=mock.AsyncMock(return_value=None),
        ), mock.patch(
            "src.polymarket_research.riskless_protocol_v2_expansion._load_clob_rewards_market_index_cached",
            return_value=({}, {}),
        ), mock.patch(
            "src.polymarket_research.alpha_124_shadow_daemon.passes_uma_bond_dispute_guard",
            return_value=True,
        ), mock.patch(
            "src.polymarket_research.alpha_124_shadow_daemon.verify_uma_against_nba_live",
            return_value=(True, "OK"),
        ), mock.patch(
            "src.polymarket_research.alpha_124_shadow_daemon.classify_market_rule_dispute_risk",
            return_value={"dispute_risk": False, "reasons": []},
        ):
            asyncio.run(d_low.scan_uma_resolution_bonds([], now_ts=now))
        self.assertEqual(len(d_low._live_emitted_lock_calls), 1)
        self.assertNotIn("verified_post_proposal_reward_shield", d_low._live_emitted_lock_calls[0]["bk_win"]["_s2_meta"])

    def test_02_b6_calm_c1_maker_first_bridge_dedupe_vetoes_and_linux_firewall_parity(self) -> None:
        now = time.time()
        with tempfile.TemporaryDirectory() as td:
            cand_p = Path(td) / "c1_cands.jsonl"
            d = a124.Alpha124ShadowDaemon(single_scan=True)
            leg_a = {
                "token_id": TOK_YES,
                "opp_token_id": TOK_NO,
                "market_id": "m_c1_calm_1",
                "condition_id": "0x" + "c" * 64,
                "side": "YES",
                "label": "YES",
                "fee_rate": 0.0,
                "fee_exponent": 1.0,
                "neg_risk": True,
                "neg_risk_augmented": False,
                "end_ts": now + 7200.0,
            }
            leg_b = {
                **leg_a,
                "token_id": TOK_NO,
                "opp_token_id": TOK_YES,
                "side": "NO",
                "label": "NO",
            }
            # Dual-taker ask_Y + ask_N = 0.53 + 0.48 = 1.01 > par, but YES maker (0.50 + 0.01 = 0.51) + NO ask (0.48) = 0.990 <= 0.992!
            bk_y = _mk_book(0.50, 0.53, bid_sz=40.0, ask_sz=25.0, tick="0.01")
            bk_n = _mk_book(0.45, 0.48, bid_sz=40.0, ask_sz=35.0, tick="0.01")

            with mock.patch("src.polymarket_research.alpha_124_shadow_daemon.D1_LIVE_CANDIDATES_FILE", cand_p), mock.patch.dict(
                GLOBAL_GOVERNANCE_MANAGER.snapshot.setdefault("riskless_boxes", {}),
                {"enable_c1_passive_maker_first": True, "c1_passive_maker_min_net_edge": 0.008, "paused_riskless_sleeves": []},
            ):
                ok1 = d.post_c1_passive_maker_anchor(
                    asset="POLITICS",
                    dedupe_key="C1MKR_m_c1_calm_1",
                    leg_a=leg_a,
                    leg_b=leg_b,
                    bk_a=bk_y,
                    bk_b=bk_n,
                    close_ts=now + 7200.0,
                    title="Calm Zero-Fee C1 Binary",
                    now_ts=now,
                    sleeve_source="C1_BINARY_COMPLETE_SET",
                )
                self.assertTrue(ok1)
                docs = [json.loads(line) for line in cand_p.read_text(encoding="utf-8").splitlines() if line.strip()]
                self.assertEqual(len(docs), 1)
                doc0 = docs[0]
                self.assertEqual(doc0["sleeve_source"], "C1_BINARY_COMPLETE_SET")
                self.assertEqual(doc0["box_type"], "ZERO_FEE_MAKER_ANCHOR")
                self.assertTrue(doc0["c1_passive_maker_first"])
                self.assertTrue(doc0["c1_maker_first_hint"])
                self.assertAlmostEqual(float(doc0["anchor_bid_px"]), 0.51, places=4)
                self.assertAlmostEqual(float(doc0["hedge_limit_px"]), 0.48, places=4)

                # Immediate re-scan on identical L1 book is suppressed by r0_reemit_suppressor (even past 12s emit cooldown)
                d._last_d1_live_emit_ts.clear()
                ok_dup = d.post_c1_passive_maker_anchor(
                    asset="POLITICS",
                    dedupe_key="C1MKR_m_c1_calm_1",
                    leg_a=leg_a,
                    leg_b=leg_b,
                    bk_a=bk_y,
                    bk_b=bk_n,
                    close_ts=now + 7200.0,
                    title="Calm Zero-Fee C1 Binary",
                    now_ts=now + 15.0,
                    sleeve_source="C1_BINARY_COMPLETE_SET",
                )
                self.assertFalse(ok_dup, "Unchanged L1 book must be deduped by r0_reemit_suppressor")

                # Vetoes: wide spread (>0.04), thin hedge depth (< 3.5 * 5 = 17.5 sh), disputed, KMIA, non-zero fee
                bk_wide = _mk_book(0.47, 0.53, bid_sz=40.0, ask_sz=30.0, tick="0.01")  # spread 0.06 > 0.04 on both sides if NO also wide
                bk_n_wide = _mk_book(0.41, 0.48, bid_sz=40.0, ask_sz=30.0, tick="0.01")
                self.assertFalse(
                    d.post_c1_passive_maker_anchor(
                        asset="POL", dedupe_key="C1_WIDE", leg_a=leg_a, leg_b=leg_b, bk_a=bk_wide, bk_b=bk_n_wide,
                        close_ts=now + 7200.0, now_ts=now, sleeve_source="C1_BINARY_COMPLETE_SET",
                    )
                )
                bk_thin_hdg = _mk_book(0.45, 0.48, bid_sz=40.0, ask_sz=12.0, tick="0.01")  # 12 < 17.5 sh (and YES ask_sz=10 < 17.5)
                bk_y_thin = _mk_book(0.50, 0.53, bid_sz=40.0, ask_sz=10.0, tick="0.01")
                self.assertFalse(
                    d.post_c1_passive_maker_anchor(
                        asset="POL", dedupe_key="C1_THIN", leg_a=leg_a, leg_b=leg_b, bk_a=bk_y_thin, bk_b=bk_thin_hdg,
                        close_ts=now + 7200.0, now_ts=now, sleeve_source="C1_BINARY_COMPLETE_SET",
                    )
                )
                self.assertFalse(
                    d.post_c1_passive_maker_anchor(
                        asset="POL", dedupe_key="C1_DISP", leg_a=leg_a, leg_b=leg_b, bk_a=bk_y, bk_b=bk_n,
                        close_ts=now + 7200.0, now_ts=now, sleeve_source="C1_BINARY_COMPLETE_SET", uma_status="disputed",
                    )
                )
                self.assertFalse(
                    d.post_c1_passive_maker_anchor(
                        asset="KMIA", dedupe_key="C1_KMIA", leg_a=leg_a, leg_b=leg_b, bk_a=bk_y, bk_b=bk_n,
                        close_ts=now + 7200.0, now_ts=now, sleeve_source="C1_BINARY_COMPLETE_SET",
                    )
                )
                self.assertFalse(
                    d.post_c1_passive_maker_anchor(
                        asset="CRYPTO", dedupe_key="C1_FEE", leg_a={**leg_a, "fee_rate": 0.01}, leg_b={**leg_b, "fee_rate": 0.01},
                        bk_a=bk_y, bk_b=bk_n, close_ts=now + 7200.0, now_ts=now, sleeve_source="C1_BINARY_COMPLETE_SET",
                    )
                )

                # Linux production parity (`evaluate_strict_pure_riskless_candidate` with `enable_two_leg_maker_anchor_boxes=False`)
                gov_linux = {
                    "riskless_boxes": {
                        "strict_pure_riskless_mode": True,
                        "enable_two_leg_maker_anchor_boxes": False,
                        "enable_c1_passive_maker_first": True,
                        "enable_xm_passive_maker_canary": True,
                        "paused_riskless_sleeves": [],
                    }
                }
                ok_pure, rsn_pure = evaluate_strict_pure_riskless_candidate(doc0, gov_linux)
                self.assertTrue(ok_pure, f"Linux firewall must admit 0%-fee C1 passive maker-first, got {rsn_pure}")

                # XM passive maker canary with rule_verified=True also passes when enabled
                xm_cand = {
                    **doc0,
                    "sleeve_source": "CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX",
                    "c1_passive_maker_first": False,
                    "xm_passive_maker_canary": True,
                    "rule_verified": True,
                    "leg_a_market_id": "m_cal_early",
                    "leg_b_market_id": "m_cal_late",
                }
                ok_xm, rsn_xm = evaluate_strict_pure_riskless_candidate(xm_cand, gov_linux)
                self.assertTrue(ok_xm, f"Linux firewall must admit rule-verified XM passive maker canary, got {rsn_xm}")

                # Unflagged 2-leg maker anchor remains strictly blocked
                unflagged = {**doc0, "c1_passive_maker_first": False}
                ok_blk, rsn_blk = evaluate_strict_pure_riskless_candidate(unflagged, gov_linux)
                self.assertFalse(ok_blk)
                self.assertIn("PURE_RISKLESS_TWO_LEG_MAKER_BLOCKED", rsn_blk)

    def test_03_r0_41_soccer_midgame_over_and_btts_anti_var_guard(self) -> None:
        from datetime import datetime, timezone
        t0 = float(datetime(2026, 12, 11, 20, 30, 0, tzinfo=timezone.utc).timestamp())
        soc_ev = {
            "id": "ev_epl_ars_che",
            "slug": "epl-ars-che-2026-12-11-more-markets",
            "title": "Arsenal FC vs. Chelsea FC - More Markets",
            "startTime": "2026-12-11T20:00:00Z",
            "endDate": "2026-12-11T22:30:00Z",
            "markets": [
                {
                    "id": "m_soc_ou15",
                    "conditionId": "0x" + "1" * 64,
                    "sportsMarketType": "totals",
                    "line": 1.5,
                    "question": "Arsenal FC vs. Chelsea FC: O/U 1.5",
                    "outcomes": '["Over", "Under"]',
                    "clobTokenIds": '["tok_ov15", "tok_un15"]',
                    "feeRateBps": 0,
                    "acceptingOrders": True,
                },
                {
                    "id": "m_soc_ou25",
                    "conditionId": "0x" + "2" * 64,
                    "sportsMarketType": "totals",
                    "line": 2.5,
                    "question": "Arsenal FC vs. Chelsea FC: O/U 2.5",
                    "outcomes": '["Over", "Under"]',
                    "clobTokenIds": '["tok_ov25", "tok_un25"]',
                    "feeRateBps": 0,
                    "acceptingOrders": True,
                },
                {
                    "id": "m_soc_btts",
                    "conditionId": "0x" + "3" * 64,
                    "sportsMarketType": "btts",
                    "question": "Arsenal FC vs. Chelsea FC: Both Teams To Score",
                    "outcomes": '["Yes", "No"]',
                    "clobTokenIds": '["tok_btts_y", "tok_btts_n"]',
                    "feeRateBps": 0,
                    "acceptingOrders": True,
                },
                # Combo & sub-half markets must NEVER falsely clinch from 1-1 full-game score
                {
                    "id": "m_soc_btts_combo",
                    "conditionId": "0x" + "4" * 64,
                    "question": "Arsenal FC vs. Chelsea FC: Both Teams To Score and Over 2.5",
                    "outcomes": '["Yes", "No"]',
                    "clobTokenIds": '["tok_bad_1", "tok_bad_2"]',
                    "acceptingOrders": True,
                },
                {
                    "id": "m_soc_1h_ou",
                    "conditionId": "0x" + "5" * 64,
                    "line": 1.5,
                    "question": "Arsenal FC vs. Chelsea FC: 1st Half O/U 1.5",
                    "outcomes": '["Over", "Under"]',
                    "clobTokenIds": '["tok_bad_3", "tok_bad_4"]',
                    "acceptingOrders": True,
                },
            ],
        }
        slim_mkts = extract_soccer_milestone_markets_from_events([soc_ev], now_ts=t0)
        self.assertEqual({m["id"] for m in slim_mkts}, {"m_soc_ou15", "m_soc_ou25", "m_soc_btts"})

        var_cache: dict = {}
        game_live = {
            "game_id": "espn_soc_1",
            "home_name": "Arsenal",
            "away_name": "Chelsea",
            "home_score": 1,
            "away_score": 1,
            "state": "in",
            "completed": False,
            "is_halftime": False,
            "period": 1,
            "start_ts": t0 - 1800.0,
            "fetched_at_ts": t0,
        }
        # 1) Fresh goal at t0 (0s unchanged < 150s) -> anti-VAR guard blocks premature emission!
        self.assertEqual(
            evaluate_soccer_midgame_milestone_locks(slim_mkts, [game_live], now_ts=t0, stability_cache=var_cache),
            [],
        )
        # 2) At t0 + 149s -> still < 150s -> blocked
        game_149 = {**game_live, "fetched_at_ts": t0 + 149.0}
        self.assertEqual(
            evaluate_soccer_midgame_milestone_locks(slim_mkts, [game_149], now_ts=t0 + 149.0, stability_cache=var_cache),
            [],
        )
        # 3) At t0 + 150s -> stable >= 150s! Over 1.5 (score_sum=2 >= 1.5+0.5) & BTTS YES clinch, while Over 2.5 does NOT!
        game_150 = {**game_live, "fetched_at_ts": t0 + 150.0}
        locks_150 = evaluate_soccer_midgame_milestone_locks(slim_mkts, [game_150], now_ts=t0 + 150.0, stability_cache=var_cache)
        by_mid = {c["market_id"]: c for c in locks_150}
        self.assertEqual(set(by_mid.keys()), {"m_soc_ou15", "m_soc_btts"})
        for c in locks_150:
            self.assertEqual(c["p_model"], 1.0)
            self.assertTrue(c["deterministic_clinch_verified"])
            self.assertEqual(c["anti_var_reason"], "SCORE_STABLE_150S")

        # 4) Sudden 2-1 goal at t0 + 200s resets stability timer (0s unchanged -> Over 2.5 blocked until +350s or Halftime!)
        game_21_fresh = {**game_live, "home_score": 2, "away_score": 1, "fetched_at_ts": t0 + 200.0}
        self.assertEqual(
            evaluate_soccer_midgame_milestone_locks(slim_mkts, [game_21_fresh], now_ts=t0 + 200.0, stability_cache=var_cache),
            [],
        )
        # 5) Whistle blows for Halftime at t0 + 220s -> anti-VAR guard passes immediately on Halftime!
        game_21_ht = {**game_21_fresh, "is_halftime": True, "status_name": "STATUS_HALFTIME", "fetched_at_ts": t0 + 220.0}
        locks_ht = evaluate_soccer_midgame_milestone_locks(slim_mkts, [game_21_ht], now_ts=t0 + 220.0, stability_cache=var_cache)
        self.assertEqual({c["market_id"] for c in locks_ht}, {"m_soc_ou15", "m_soc_ou25", "m_soc_btts"})
        self.assertTrue(all(c["anti_var_reason"] == "HALFTIME" for c in locks_ht))

    def test_04_r0_41_completed_subperiods_across_nba_ncaab_nhl_nfl_and_daemon_zero_http(self) -> None:
        from datetime import datetime, timezone
        now = float(datetime(2026, 12, 11, 1, 15, 0, tzinfo=timezone.utc).timestamp())
        # Verify ESPN scoreboard parsers extract linescores & is_halftime with 0 extra HTTP requests
        espn_nba_payload = {
            "events": [
                {
                    "id": "espn_nba_41",
                    "date": "2026-12-11T00:00:00Z",
                    "competitions": [
                        {
                            "date": "2026-12-11T00:00:00Z",
                            "status": {"period": 2, "clock": 0.0, "type": {"state": "in", "completed": False, "name": "STATUS_HALFTIME", "description": "Halftime"}},
                            "competitors": [
                                {"homeAway": "home", "score": "58", "team": {"name": "Celtics", "abbreviation": "BOS"}, "linescores": [{"period": 1, "value": 31}, {"period": 2, "value": 27}]},
                                {"homeAway": "away", "score": "49", "team": {"name": "Lakers", "abbreviation": "LAL"}, "linescores": [{"period": 1, "value": 31}, {"period": 2, "value": 18}]},
                            ],
                        }
                    ],
                }
            ]
        }
        parsed_nba = parse_espn_nba_scoreboard(espn_nba_payload)
        self.assertEqual(len(parsed_nba), 1)
        self.assertTrue(parsed_nba[0].is_halftime)
        self.assertEqual(parsed_nba[0].linescores_home, {1: 31, 2: 27})
        self.assertEqual(parsed_nba[0].linescores_away, {1: 31, 2: 18})

        espn_nhl_payload = {
            "events": [
                {
                    "id": "espn_nhl_41",
                    "date": "2026-12-11T00:00:00Z",
                    "competitions": [
                        {
                            "date": "2026-12-11T00:00:00Z",
                            "status": {"period": 2, "clock": 900.0, "type": {"state": "in", "completed": False, "name": "STATUS_IN_PROGRESS", "shortDetail": "15:00 - 2nd"}},
                            "competitors": [
                                {"homeAway": "home", "score": "2", "team": {"displayName": "Boston Bruins", "shortDisplayName": "Bruins", "name": "Bruins", "location": "Boston", "abbreviation": "BOS"}, "linescores": [{"period": 1, "value": 2}, {"period": 2, "value": 0}]},
                                {"homeAway": "away", "score": "1", "team": {"displayName": "Toronto Maple Leafs", "shortDisplayName": "Maple Leafs", "name": "Maple Leafs", "location": "Toronto", "abbreviation": "TOR"}, "linescores": [{"period": 1, "value": 0}, {"period": 2, "value": 1}]},
                            ],
                        }
                    ],
                }
            ]
        }
        parsed_nhl = parse_espn_sport_scoreboard(espn_nhl_payload, "NHL", fetched_at_ts=now)
        self.assertEqual(parsed_nhl[0].linescores_home, {1: 2, 2: 0})

        # Build multi-sport events: NBA (Q1 tied 31-31 -> Q1 ML vetoed, Q1 Spread +1.5 & 1H ML/Spread/Total clinched at Halftime!),
        # NHL (P1 2-0 -> P1 Winner, P1 -0.5 Spread, P1 O/U 1.5 Over clinched in P2!),
        # NCAAB (1H 42-30 -> clinched in Period 2 / 2nd Half!),
        # NFL (Q2 in-play not halftime -> Q1 clinched, 1H NOT clinched yet!)
        ev_nba = {
            "id": "ev_nba_sub",
            "slug": "nba-lal-bos-2026-12-11",
            "title": "Lakers vs. Celtics",
            "markets": [
                {"id": "m_nba_q1_ml_tie", "conditionId": "0x11", "sportsMarketType": "q1_moneyline", "question": "Lakers vs. Celtics: 1Q Moneyline", "outcomes": '["Lakers", "Celtics"]', "clobTokenIds": '["t_q1_l", "t_q1_c"]', "acceptingOrders": True},
                {"id": "m_nba_q1_sp", "conditionId": "0x12", "sportsMarketType": "q1_spreads", "line": -1.5, "question": "1Q Spread: Celtics (-1.5)", "outcomes": '["Celtics", "Lakers"]', "clobTokenIds": '["t_q1_sp_c", "t_q1_sp_l"]', "acceptingOrders": True},
                {"id": "m_nba_1h_ml", "conditionId": "0x13", "sportsMarketType": "first_half_moneyline", "question": "Lakers vs. Celtics: 1H Moneyline", "outcomes": '["Lakers", "Celtics"]', "clobTokenIds": '["t_1h_l", "t_1h_c"]', "acceptingOrders": True},
                {"id": "m_nba_1h_tot", "conditionId": "0x14", "sportsMarketType": "first_half_totals", "line": 110.5, "question": "Lakers vs. Celtics: 1H O/U 110.5", "outcomes": '["Over", "Under"]', "clobTokenIds": '["t_1h_ov", "t_1h_un"]', "acceptingOrders": True},
            ],
        }
        ev_nhl = {
            "id": "ev_nhl_sub",
            "slug": "nhl-tor-bos-2026-12-11",
            "title": "Maple Leafs vs. Bruins",
            "markets": [
                {"id": "m_nhl_p1_ml", "conditionId": "0x21", "question": "Maple Leafs vs. Bruins: 1st Period Winner", "outcomes": '["Maple Leafs", "Bruins"]', "clobTokenIds": '["t_p1_tor", "t_p1_bos"]', "acceptingOrders": True},
                {"id": "m_nhl_p1_tot", "conditionId": "0x22", "line": 1.5, "question": "Maple Leafs vs. Bruins: 1st Period O/U 1.5", "outcomes": '["Over", "Under"]', "clobTokenIds": '["t_p1_ov", "t_p1_un"]', "acceptingOrders": True},
            ],
        }
        ev_ncaab = {
            "id": "ev_cbb_sub",
            "slug": "cbb-duke-unc-2026-12-11",
            "title": "Duke Blue Devils vs. North Carolina Tar Heels",
            "markets": [
                {"id": "m_cbb_1h_sp", "conditionId": "0x31", "sportsMarketType": "first_half_spreads", "line": -6.5, "question": "1H Spread: Duke Blue Devils (-6.5)", "outcomes": '["Duke Blue Devils", "North Carolina Tar Heels"]', "clobTokenIds": '["t_cbb_duke", "t_cbb_unc"]', "acceptingOrders": True},
            ],
        }
        ev_nfl = {
            "id": "ev_nfl_sub",
            "slug": "nfl-buf-kc-2026-12-11",
            "title": "Bills vs. Chiefs",
            "markets": [
                {"id": "m_nfl_q1_ml", "conditionId": "0x41", "sportsMarketType": "q1_moneyline", "question": "Bills vs. Chiefs: Q1 Winner", "outcomes": '["Bills", "Chiefs"]', "clobTokenIds": '["t_nfl_q1_buf", "t_nfl_q1_kc"]', "acceptingOrders": True},
                {"id": "m_nfl_1h_ml_premature", "conditionId": "0x42", "sportsMarketType": "first_half_moneyline", "question": "Bills vs. Chiefs: 1H Winner", "outcomes": '["Bills", "Chiefs"]', "clobTokenIds": '["t_nfl_1h_buf", "t_nfl_1h_kc"]', "acceptingOrders": True},
            ],
        }
        g_ncaab = LiveSportGameState(
            sport="NCAAB", event_id="espn_cbb_1", home_team="North Carolina Tar Heels", away_team="Duke Blue Devils",
            home_abbr="UNC", away_abbr="DUKE", home_aliases=("north carolina", "north carolina tar heels", "unc"),
            away_aliases=("duke", "duke blue devils"), home_score=50, away_score=65, period=2, clock_sec=600.0,
            state="in", completed=False, is_overtime=False, fetched_at_ts=now,
            linescores_home={1: 30, 2: 20}, linescores_away={1: 42, 2: 23}, is_halftime=False,
        )
        g_nfl_q2 = LiveSportGameState(
            sport="NFL", event_id="espn_nfl_1", home_team="Kansas City Chiefs", away_team="Buffalo Bills",
            home_abbr="KC", away_abbr="BUF", home_aliases=("chiefs", "kansas city chiefs"),
            away_aliases=("bills", "buffalo bills"), home_score=14, away_score=7, period=2, clock_sec=420.0,
            state="in", completed=False, is_overtime=False, fetched_at_ts=now,
            linescores_home={1: 7, 2: 7}, linescores_away={1: 0, 2: 7}, is_halftime=False,
        )

        locks = evaluate_multisport_subperiod_clinch_locks(
            [ev_nba, ev_nhl, ev_ncaab, ev_nfl],
            {"NBA": parsed_nba, "NHL": parsed_nhl, "NCAAB": [g_ncaab], "NFL": [g_nfl_q2]},
            now_ts=now,
        )
        by_id = {c["market_id"]: c for c in locks}
        # Tied Q1 ML (31-31) and in-progress Q2 NFL 1H ML MUST be absent!
        self.assertNotIn("m_nba_q1_ml_tie", by_id)
        self.assertNotIn("m_nfl_1h_ml_premature", by_id)
        # Settled non-push/non-tied subperiods MUST all clinch with p_model=1.0 & deterministic_clinch_verified=True!
        self.assertEqual(
            set(by_id.keys()),
            {"m_nba_q1_sp", "m_nba_1h_ml", "m_nba_1h_tot", "m_nhl_p1_ml", "m_nhl_p1_tot", "m_cbb_1h_sp", "m_nfl_q1_ml"},
        )
        self.assertEqual(by_id["m_nba_q1_sp"]["token_id"], "t_q1_sp_l")  # Tied 31-31 -> Lakers +1.5 covers!
        self.assertEqual(by_id["m_nba_1h_ml"]["token_id"], "t_1h_c")     # Celtics 58-49
        self.assertEqual(by_id["m_nba_1h_tot"]["token_id"], "t_1h_un")   # 58+49=107 < 110.5 -> Under clinched!
        self.assertEqual(by_id["m_nhl_p1_ml"]["token_id"], "t_p1_bos")   # Bruins 2-0 in P1
        self.assertEqual(by_id["m_nhl_p1_tot"]["token_id"], "t_p1_ov")   # 2 > 1.5 -> Over clinched!
        self.assertEqual(by_id["m_cbb_1h_sp"]["token_id"], "t_cbb_duke") # Duke 42-30 (-6.5) covers!
        self.assertEqual(by_id["m_nfl_q1_ml"]["token_id"], "t_nfl_q1_kc")# Chiefs 7-0 in Q1
        for c in locks:
            self.assertEqual(c["p_model"], 1.0)
            self.assertTrue(c["deterministic_clinch_verified"])

        # Daemon integration: _scan_r0_41_completed_subperiod_locks emits SP4 maker fallback when ask=$1.00 / bid=$0.992 with 0 HTTP calls
        d = a124.Alpha124ShadowDaemon(single_scan=True)
        d.multisport_sp2_events = {"ev_nhl_sub": ("NHL", ev_nhl)}
        d.live_multisport_sp2_boards = {"NHL": parsed_nhl}
        emitted_mkr: list[dict] = []
        d.fetch_books_batch = mock.AsyncMock(
            return_value={
                "t_p1_bos": _mk_book(0.992, None, bid_sz=30.0),
                "t_p1_tor": _mk_book(0.004, 0.010, bid_sz=30.0),
                "t_p1_ov": _mk_book(0.993, None, bid_sz=30.0),
                "t_p1_un": _mk_book(0.003, 0.010, bid_sz=30.0),
            }
        )
        d.emit_live_single_leg_lock_candidate = lambda **kw: False
        d.emit_live_single_leg_maker_lock_candidate = lambda **kw: emitted_mkr.append(dict(kw)) or True
        d._can_emit_zero_loss_math_live = lambda *a, **kw: True
        asyncio.run(d._scan_r0_41_completed_subperiod_locks([], now))
        self.assertEqual(len(emitted_mkr), 2)
        self.assertTrue(all(x["sleeve_source"] == "SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION" for x in emitted_mkr))
        self.assertTrue(all(x["bk_win"]["_s2_meta"]["deterministic_clinch_verified"] is True for x in emitted_mkr))

    def test_05_daemon_e2e_8e_soccer_cl1_and_mkr_lock1_zero_extra_http(self) -> None:
        from datetime import datetime, timezone

        now = float(datetime(2026, 12, 11, 20, 45, 0, tzinfo=timezone.utc).timestamp())
        soc_ev = {
            "id": "ev_soc_8e",
            "slug": "ucl-rma-bay-2026-12-11-more-markets",
            "title": "Real Madrid vs. Bayern Munich - More Markets",
            "startTime": "2026-12-11T20:00:00Z",
            "endDate": "2026-12-11T22:00:00Z",
            "markets": [
                {
                    "id": "m_soc_8e_btts",
                    "conditionId": "0x" + "7" * 64,
                    "sportsMarketType": "btts",
                    "question": "Real Madrid vs. Bayern Munich: Both Teams To Score",
                    "outcomes": '["Yes", "No"]',
                    "clobTokenIds": '["tok_8e_y", "tok_8e_n"]',
                    "feeRateBps": 0,
                    "acceptingOrders": True,
                    "volume24hr": 1800.0,
                }
            ],
        }
        d = a124.Alpha124ShadowDaemon(single_scan=True)
        d.riskless_bridge_only = True
        d.single_scan = False
        d.soccer_milestone_markets = extract_soccer_milestone_markets_from_events([soc_ev], now_ts=now)
        self.assertTrue(d.has_live_sports_window(now))
        # Fresh cached SOCCER board at Halftime (1-1 -> BTTS YES clinched immediately with 0 HTTP calls!)
        d.live_multisport_boards["SOCCER"] = (
            now,
            [
                {
                    "game_id": "espn_ucl_8e",
                    "home_name": "Real Madrid",
                    "away_name": "Bayern Munich",
                    "home_score": 1,
                    "away_score": 1,
                    "state": "in",
                    "completed": False,
                    "is_halftime": True,
                    "status_name": "STATUS_HALFTIME",
                    "period": 1,
                    "start_ts": now - 2700.0,
                    "fetched_at_ts": now,
                }
            ],
        )
        d.fetch_books_batch = mock.AsyncMock(
            return_value={
                "tok_8e_y": _mk_book(0.993, None, bid_sz=40.0),
                "tok_8e_n": _mk_book(0.003, 0.009, bid_sz=40.0),
            }
        )
        emitted_1l_tkr: list[dict] = []
        emitted_1l_mkr: list[dict] = []
        d.emit_live_single_leg_lock_candidate = lambda **kw: emitted_1l_tkr.append(dict(kw)) or False
        d.emit_live_single_leg_maker_lock_candidate = lambda **kw: emitted_1l_mkr.append(dict(kw)) or True
        d._can_emit_zero_loss_math_live = lambda *a, **kw: True

        with mock.patch("src.polymarket_research.alpha_124_shadow_daemon.fetch_espn_multisport_board_sync") as m_http:
            opps: list[dict] = []
            asyncio.run(d._scan_frontier_v4_sleeves(opps, now))
            m_http.assert_not_called()

        self.assertEqual(len(emitted_1l_tkr), 1)
        self.assertEqual(emitted_1l_tkr[0]["sleeve_source"], "CL1_MULTISPORT_POST_REVIEW_SCORE_CLINCH")
        self.assertTrue(emitted_1l_tkr[0]["bk_win"]["_s2_meta"]["deterministic_clinch_verified"])
        self.assertEqual(len(emitted_1l_mkr), 1)
        self.assertEqual(emitted_1l_mkr[0]["sleeve_source"], "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER")

    def test_06_permission_gate_and_pure_lf_invariants(self) -> None:
        owned_files = [
            "src/polymarket_research/alpha_124_shadow_daemon.py",
            "src/polymarket_research/uma_nba_endgame_engine.py",
            "src/polymarket_research/stage_c_zero_loss_velocity.py",
            "tests/test_pcl137_reward_shield_c1_and_multisport_clinch.py",
        ]
        ok, viols = PermissionGate().inspect_candidate_diff(owned_files, "")
        self.assertTrue(ok, f"PermissionGate violations: {viols}")
        for rel_p in owned_files:
            raw_b = (REPO_ROOT / rel_p).read_bytes()
            self.assertNotIn(b"\r\n", raw_b, f"CRLF detected in {rel_p}")


if __name__ == "__main__":
    unittest.main()
