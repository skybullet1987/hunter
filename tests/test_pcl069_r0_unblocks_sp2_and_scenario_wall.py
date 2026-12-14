"""PCL-069 (v14.25) Verification Suite: Pure-R0 Unblocks, SP2 Scenario Wall, V2 Reconcile, SLL Isolation, Relayer Auth, WS & Config Parity."""

from __future__ import annotations

import asyncio
import copy
import inspect
import json
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import tests  # noqa: E402, F401


class TestPCL069R0UnblocksSP2AndScenarioWall(unittest.TestCase):
    """Comprehensive pure-LF unittest suite covering all PCL-069 @impl-r0-core deliverables."""

    # ------------------------------------------------------------------
    # 1. P0-1: MKR_LOCK1, NR_M1, CLINCH_DEAD_SPLIT_LOCK & MKR_REWARD_SHIELD
    # ------------------------------------------------------------------
    def test_01_alpha124_proven_math_sleeves_nr_m1_typo_and_mkr_lock1_unblock(self) -> None:
        from src.polymarket_research.alpha_124_shadow_daemon import Alpha124ShadowDaemon
        from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER

        now_u = time.time()
        d = Alpha124ShadowDaemon.__new__(Alpha124ShadowDaemon)
        d.single_scan = False
        d.closed_positions = []
        d._pre_cutoff_rollup = {}
        # Simulate live production state where D1 has 1 loss -> grad8_ready = False
        d.is_sleeve_grad8_ready = lambda sl: False

        snap_patch = {
            "directional": {"riskless_only_mode": True},
            "riskless_boxes": {"paused_riskless_sleeves": ["SOC2_EXACT_SCORE_2D_LATTICE", "D1_SAME_ORACLE_DOMINANCE_BOX"]},
        }
        with patch.dict(GLOBAL_GOVERNANCE_MANAGER._snapshot, snap_patch, clear=False):
            # NR_M1 canonical sleeve name (typo fixed!) + legacy string both pass without D1 grad8
            self.assertTrue(d._can_emit_zero_loss_math_live("NR_M1_DEAD_SEED_OVERROUND", now_u + 172800.0, now_u, p_model=1.0))
            self.assertTrue(d._can_emit_zero_loss_math_live("NR_M1_COMPLETE_NEGATIVE_RISK", now_u + 3600.0, now_u, p_model=1.0))
            # Verified post-clinch & deterministic math sleeves pass without D1 grad8
            for sl_ok in (
                "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
                "CL1_MULTISPORT_POST_REVIEW_SCORE_CLINCH",
                "API1_ESPORTS_BO3_MAP1_HANDICAP_LOCK",
                "NFL_PRP1_MILESTONE_AND_MAX_LOCKS",
                "SUM1_FRECHET_SUM_TRIANGLES",
            ):
                self.assertTrue(
                    d._can_emit_zero_loss_math_live(sl_ok, now_u + 3600.0, now_u, p_model=0.999, deterministic_clinch_verified=True),
                    f"Expected {sl_ok} to pass when verified deterministic/post-clinch",
                )
            # Unverified clinch explicitly rejected for post-clinch sleeves
            for sl_det in (
                "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
                "CL1_MULTISPORT_POST_REVIEW_SCORE_CLINCH",
                "API1_ESPORTS_BO3_MAP1_HANDICAP_LOCK",
                "NFL_PRP1_MILESTONE_AND_MAX_LOCKS",
            ):
                self.assertFalse(
                    d._can_emit_zero_loss_math_live(sl_det, now_u + 3600.0, now_u, p_model=0.999, deterministic_clinch_verified=False),
                    f"Expected {sl_det} to fail when deterministic_clinch_verified=False",
                )
                # Omitting deterministic_clinch_verified with p_model < 0.999 must ALSO fail closed
                self.assertFalse(
                    d._can_emit_zero_loss_math_live(sl_det, now_u + 3600.0, now_u, p_model=0.9985),
                    f"Expected {sl_det} to fail when deterministic_clinch_verified is None and p_model < 0.999",
                )
            # SP4_INGAME_MILESTONE_IRREVERSIBLE_LOCK directly MUST remain blocked under riskless_only_mode
            self.assertFalse(d._can_emit_zero_loss_math_live("SP4_INGAME_MILESTONE_IRREVERSIBLE_LOCK", now_u + 3600.0, now_u, p_model=1.0))
            # Paused/toxic parent sleeves MUST still block MKR_LOCK1 when passed as parent
            self.assertFalse(
                d._can_emit_zero_loss_math_live(
                    "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER", now_u + 3600.0, now_u, p_model=0.999, parent="GAS1_AAA_GASOLINE_LOCK"
                )
            )
            self.assertFalse(
                d._can_emit_zero_loss_math_live(
                    "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER", now_u + 3600.0, now_u, p_model=0.999, parent="SOC2_EXACT_SCORE_2D_LATTICE"
                )
            )

        # Verify L15837 call-site restricts parent bypass to verified FINAL/SETTLED/POST maker locks only (never taker sweep!)
        a124_src = Path("src/polymarket_research/alpha_124_shadow_daemon.py").read_text(encoding="utf-8")
        idx_bp = a124_src.index("_mkr_parent_bypass = bool(")
        bp_block = a124_src[idx_bp : idx_bp + 650]
        self.assertIn('any(k in _clk_mode_u for k in ("FINAL", "SETTLED", "POST"))', bp_block)
        self.assertIn('"SP4_INGAME_MILESTONE_IRREVERSIBLE_LOCK"', bp_block)
        self.assertNotIn("or _mkr_parent_bypass", bp_block)
        self.assertIn("parent=_mkr_parent_emit,", a124_src)

    def test_02_clinch_dead_split_lock_enabled_for_bond1_bond2_and_verified_sp2(self) -> None:
        harv_src = Path("src/polymarket_research/polymarket_live_harvester.py").read_text(encoding="utf-8")
        idx = harv_src.index("_split_clinch_eligible = bool(")
        snippet = harv_src[idx : idx + 650]
        for expected in (
            '"MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER"',
            '"BOND1_UMA_RESOLUTION_CARRY"',
            '"BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY"',
            '"SP2_NBA_ENDGAME_LOCK"',
            'candidate_box.get("deterministic_clinch_verified") is True',
            '_uma_st_sp_cl != "disputed"',
        ):
            self.assertIn(expected, snippet)

    def test_03_mkr_reward_complete_set_shield_post_proposal_passes_while_unverified_midbook_blocked(self) -> None:
        from src.polymarket_research.stage_c_zero_loss_velocity import (
            check_strict_pure_riskless_candidate_gate,
            is_verified_post_proposal_reward_shield_lock,
        )

        rb = {
            "strict_pure_riskless_mode": True,
            "enable_single_leg_maker_bond1": True,
            "enable_inventory_backed_maker_completion": True,
            "enable_mkr_reward_complete_set_shield": True,
            "paused_riskless_sleeves": [],
        }
        live_hv = SimpleNamespace(
            dry_run=False,
            enforce_pure_riskless_mode=True,
            executor=SimpleNamespace(get_onchain_erc1155_balance=lambda _tk: 0.0),
            active_positions={},
            pending_entry_intents={},
            _last_known_collateral=200.0,
        )
        # 1) Verified post-proposal UMA lock WITH rule_verified=True and ZERO opp_a inventory MUST PASS!
        cand_uma_post = {
            "box_type": "SINGLE_LEG_MAKER_LOCK",
            "sleeve_source": "MKR_REWARD_COMPLETE_SET_SHIELD",
            "rule_verified": True,
            "uma_proposed_verified": True,
            "p_model": 1.0,
            "leg_a_fee_rate": 0.0,
            "leg_a_market_id": "m_rw_uma",
            "leg_a_token_id": "tok_win",
            "leg_a_opp_token_id": "tok_lose_not_held",
            "shares": 10.0,
            "anchor_bid_px": 0.995,
        }
        self.assertTrue(is_verified_post_proposal_reward_shield_lock(cand_uma_post))
        self.assertIsNone(
            check_strict_pure_riskless_candidate_gate(live_hv, cand_uma_post, rb, is_maker=True)
        )

        # 2) Unverified midbook lock WITH rule_verified=True and ZERO opp_a inventory MUST STAY REJECTED!
        cand_midbook = {
            "box_type": "SINGLE_LEG_MAKER_LOCK",
            "sleeve_source": "MKR_REWARD_COMPLETE_SET_SHIELD",
            "rule_verified": True,
            "min_state_net_payoff_usd": 0.10,
            "leg_count": 1,
            "p_model": 0.55,
            "leg_a_fee_rate": 0.0,
            "leg_a_market_id": "m_rw_mid",
            "leg_a_token_id": "tok_mid_y",
            "leg_a_opp_token_id": "tok_mid_n",
            "shares": 10.0,
            "anchor_bid_px": 0.50,
            "box_cost_net": 0.98,
        }
        self.assertFalse(is_verified_post_proposal_reward_shield_lock(cand_midbook))
        veto_mid = check_strict_pure_riskless_candidate_gate(live_hv, cand_midbook, rb, is_maker=True)
        self.assertIsNotNone(veto_mid)
        self.assertIn("PURE_RISKLESS_UNVERIFIED_OPP_INVENTORY", str(veto_mid))

    # ------------------------------------------------------------------
    # 2. P0-2: SP2 Quadruple Scenario-Wall & Sport-Tag Bug Fix
    # ------------------------------------------------------------------
    def test_04_sp2_direction_resolution_clinch_exemption_dead_pos_and_unfilled_050x_weight(self) -> None:
        from src.polymarket_research.stage_c_zero_loss_velocity import (
            _compute_pretrade_scenario_wall_state,
            evaluate_pretrade_correlated_scenario_wall,
            resolve_non_r0_macro_factor_direction,
        )
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            compute_r1_scenario_wall_clip_cap_usd,
            pending_intents_cash_reserved_usd,
        )

        now_f = 1_800_000_000.0
        # 1) leg_a_side and direction resolve exact YES/NO (no UNKNOWN collisions!)
        self.assertEqual(
            resolve_non_r0_macro_factor_direction(
                {"sleeve_source": "SP2_NBA_ENDGAME_LOCK", "asset": "NCAAB", "event_id": "1435380", "leg_a_side": "NO"}
            ),
            ("SPORTS:NCAAB:1435380", "NO"),
        )
        self.assertEqual(
            resolve_non_r0_macro_factor_direction(
                {"sleeve": "SP2_NBA_ENDGAME_LOCK", "asset": "NHL", "event_id": "1342061", "direction": "YES"}
            ),
            ("SPORTS:NHL:1342061", "YES"),
        )
        # B2 with barrier_direction="UP" and direction="UP" STILL resolves raw_side="NO" -> CRYPTO_BETA:DOWN!
        self.assertEqual(
            resolve_non_r0_macro_factor_direction(
                {"sleeve": "B2_BARRIER_NO_LOCK", "asset": "BTC", "barrier_direction": "UP", "direction": "UP"}
            ),
            ("CRYPTO_BETA", "DOWN"),
        )

        # 2) Scenario Wall:
        #    - Post-FINAL verified SP2 intent ($28.77, deterministic_clinch_verified=True) -> EXEMPT ($0.00)!
        #    - Expired dead position ($8.55, best_bid=0.0, umaResolutionStatus="proposed") -> EXCLUDED ($0.00)!
        #    - Active filled position ($20.00) -> 1.0x ($20.00)
        #    - Unfilled resting non-R0 quote ($60.00, matched_notional_usd=0.0) -> 0.50x ($30.00) for tot_open ONLY,
        #      1.0x ($60.00) for per_factor_direction, AND 1.0x ($60.00) for cash collateral reservation!
        rb_sw = {
            "non_r0_max_per_factor_direction_usd": 18.0,
            "non_r0_max_total_open_exposure_usd": 125.0,
            "non_r0_max_per_macro_factor_usd": 0.0,
        }
        harv = SimpleNamespace(
            reconciled_nav_usd=200.0,
            total_account_equity=200.0,
            _last_known_collateral=170.0,
            live_bankroll=170.0,
            active_positions={
                "GTRN_DEAD_LOSS": {
                    "box_type": "GRADUATED_TOURNAMENT",
                    "live_sleeve": "BARBELL_T2B_SPORTS_SHARP",
                    "event_id": "1342061",
                    "sport": "NHL",
                    "side": "YES",
                    "remaining_cost_basis": 8.55,
                    "best_bid": 0.000,
                    "umaResolutionStatus": "proposed",
                    "end_ts": now_f - 7200.0,
                },
                "GTRN_DEAD_EXP": {
                    "box_type": "GRADUATED_TOURNAMENT",
                    "live_sleeve": "BARBELL_T4B_STRIKE_LADDER",
                    "question": "Will ETH close above $1300?",
                    "side": "NO",
                    "remaining_cost_basis": 5.00,
                    "best_bid": 0.004,
                    "end_ts": now_f - 4000.0,
                },
                "GTRN_ALIVE": {
                    "box_type": "GRADUATED_TOURNAMENT",
                    "live_sleeve": "BARBELL_T4B_STRIKE_LADDER",
                    "question": "Will ETH close above $1500?",
                    "side": "YES",
                    "remaining_cost_basis": 20.00,
                    "best_bid": 0.25,
                    "end_ts": now_f + 86400.0,
                },
            },
            _grad_tourn_open_positions={},
            pending_entry_intents={
                "SP2_FINAL_1": {
                    "sleeve": "SP2_NBA_ENDGAME_LOCK",
                    "asset": "NCAAB",
                    "event_id": "EV_FINAL",
                    "direction": "YES",
                    "notional_usd": 28.77,
                    "reserved_usd": 28.77,
                    "matched_notional_usd": 0.0,
                    "deterministic_clinch_verified": True,
                },
                "GTRN_Q_NFL_1": {
                    "box_type": "GRADUATED_TOURNAMENT",
                    "sleeve": "BARBELL_T5B_KALSHI_MACRO_MKR",
                    "sport": "NFL",
                    "event_id": "EV_NFL_1",
                    "side": "YES",
                    "notional_usd": 14.00,
                    "reserved_usd": 14.00,
                    "matched_notional_usd": 0.0,
                    "graduated_quote_inflight": True,
                },
                "GTRN_Q_NFL_2": {
                    "box_type": "GRADUATED_TOURNAMENT",
                    "sleeve": "BARBELL_T5B_KALSHI_MACRO_MKR",
                    "sport": "NFL",
                    "event_id": "EV_NFL_2",
                    "side": "YES",
                    "notional_usd": 46.00,
                    "reserved_usd": 46.00,
                    "matched_notional_usd": 0.0,
                    "graduated_quote_inflight": True,
                },
            },
            _grad_tourn_active_quotes={},
        )
        # Candidate on EV_NFL_1 YES: tot_open = 20.0 (alive filled) + 0.5*(14+46) = 50.0,
        # while cur_fd for EV_NFL_1 YES is 14.0 (strict 1.0x)!
        st = _compute_pretrade_scenario_wall_state(
            harv,
            rb_sw,
            sleeve="SP2_NBA_ENDGAME_LOCK",
            candidate_box={"sleeve_source": "SP2_NBA_ENDGAME_LOCK", "asset": "NFL", "event_id": "EV_NFL_1", "leg_a_side": "YES"},
            now_ts=now_f,
        )
        self.assertIsNotNone(st)
        self.assertAlmostEqual(st["tot_open"], 50.0, places=2)
        self.assertAlmostEqual(st["cur_fd"], 14.0, places=2)
        # Same-side $5.00 exceeds $18 fd_cap (14 + 5 = 19 > 18) -> STRICT 1.0x REJECT!
        veto_same = evaluate_pretrade_correlated_scenario_wall(
            harv,
            rb_sw,
            sleeve="SP2_NBA_ENDGAME_LOCK",
            candidate_box={"sleeve_source": "SP2_NBA_ENDGAME_LOCK", "asset": "NFL", "event_id": "EV_NFL_1", "leg_a_side": "YES"},
            candidate_notional_usd=5.00,
            now_ts=now_f,
        )
        self.assertIn("SCENARIO_WALL_FACTOR_DIRECTION_CAP", str(veto_same))
        # Opposite-side EV_NFL_1 NO ($10.00) PASSES (no UNKNOWN collision!)
        self.assertIsNone(
            evaluate_pretrade_correlated_scenario_wall(
                harv,
                rb_sw,
                sleeve="SP2_NBA_ENDGAME_LOCK",
                candidate_box={"sleeve_source": "SP2_NBA_ENDGAME_LOCK", "asset": "NFL", "event_id": "EV_NFL_1", "leg_a_side": "NO"},
                candidate_notional_usd=10.00,
                now_ts=now_f,
            )
        )
        # Post-FINAL deterministic SP2 candidate itself is EXEMPT from Scenario Wall
        self.assertIsNone(
            _compute_pretrade_scenario_wall_state(
                harv,
                rb_sw,
                sleeve="SP2_NBA_ENDGAME_LOCK",
                candidate_box={
                    "sleeve_source": "SP2_NBA_ENDGAME_LOCK",
                    "asset": "NFL",
                    "event_id": "EV_NFL_1",
                    "leg_a_side": "YES",
                    "deterministic_clinch_verified": True,
                },
                now_ts=now_f,
            )
        )
        # compute_r1_scenario_wall_clip_cap_usd matches: tot headroom = 125 - 50 = 75, fd headroom on EV_NFL_1 YES = 18 - 14 = 4.0
        r1_cap = compute_r1_scenario_wall_clip_cap_usd(
            harv,
            "SP2_NBA_ENDGAME_LOCK",
            200.0,
            rb_sw,
            candidate_box={"sleeve_source": "SP2_NBA_ENDGAME_LOCK", "asset": "NFL", "event_id": "EV_NFL_1", "leg_a_side": "YES"},
            now_ts=now_f,
        )
        self.assertAlmostEqual(r1_cap, 4.0, places=2)
        # Cash collateral reservation stays full 1.0x!
        self.assertAlmostEqual(
            pending_intents_cash_reserved_usd(harv.pending_entry_intents, only_maker_anchor=False),
            28.77 + 14.00 + 46.00,
            places=2,
        )

    def test_05_sp2_pregate_notional_clamp_and_sport_tag_kill_switch(self) -> None:
        from src.polymarket_research.stage_c_zero_loss_velocity import evaluate_r1_and_faml_daily_loss_breaker

        now_f = 1_800_000_000.0
        # Verify harvester clamps SP2 notional BEFORE check_strict_pure_riskless_candidate_gate
        harv_src = Path("src/polymarket_research/polymarket_live_harvester.py").read_text(encoding="utf-8")
        self.assertIn('_gate_cand_box["notional_usd"] = round(_eff_not_sp2, 2)', harv_src)
        self.assertIn('check_strict_pure_riskless_candidate_gate(\n                self, _gate_cand_box, _rb_mkr_gov, is_maker=True', harv_src)
        # Verify harvester L9430 & L10176 include candidate_box.get("asset") fallback
        self.assertIn('candidate_box.get("sport") or candidate_box.get("league") or candidate_box.get("asset")', harv_src)

        # Verify evaluate_r1_and_faml_daily_loss_breaker trips NCAAB kill switch even when sport="" & only asset="NCAAB"
        harv_ks = SimpleNamespace(
            reconciled_nav_usd=200.0,
            total_account_equity=200.0,
            _last_known_collateral=200.0,
            live_bankroll=200.0,
            active_positions={},
            pending_entry_intents={},
            closed_positions=[
                {"sleeve": "SP2_NBA_ENDGAME_LOCK", "asset": "NCAAB", "won": False, "net_pnl_usd": -4.0, "closed_ts": now_f - 600.0},
                {"sleeve": "SP2_NBA_ENDGAME_LOCK", "asset": "NCAAB", "won": False, "net_pnl_usd": -4.0, "closed_ts": now_f - 300.0},
            ],
        )
        rb_ks = {
            "enable_guarded_r1_canaries_live": True,
            "enable_r1_daily_loss_breaker": True,
            "r1_max_daily_loss_usd": 25.0,
            "r1_max_daily_gross_loss_usd": 40.0,
            "r1_max_daily_losses_per_sleeve": 5,
        }
        veto_ncaab = evaluate_r1_and_faml_daily_loss_breaker(
            harv_ks,
            rb_ks,
            sleeve="SP2_NBA_ENDGAME_LOCK",
            sport="",
            candidate_box={"sleeve_source": "SP2_NBA_ENDGAME_LOCK", "asset": "NCAAB"},
            now_ts=now_f,
        )
        self.assertIsNotNone(veto_ncaab)
        self.assertIn("NCAAB", str(veto_ncaab))
        # Meanwhile NHL (0 losses) is NOT blocked by NCAAB kill switch
        veto_nhl = evaluate_r1_and_faml_daily_loss_breaker(
            harv_ks,
            rb_ks,
            sleeve="SP2_NBA_ENDGAME_LOCK",
            sport="NHL",
            candidate_box={"sleeve_source": "SP2_NBA_ENDGAME_LOCK", "asset": "NHL"},
            now_ts=now_f,
        )
        self.assertIsNone(veto_nhl)

    # ------------------------------------------------------------------
    # 3. P0-1 V2 Reconcile + P0-3 SIGTERM + P0-6 SLL Pool + P1-5 Relayer Auth
    # ------------------------------------------------------------------
    def test_06_v2_reconcile_autoheals_live_t4b_graduated_positions(self) -> None:
        from src.polymarket_research.riskless_protocol_v2_expansion import reconcile_v2_settled_gross_shares_and_cash_fee

        # Exact schema of live T4B positions: entry_fee_asset="SHARES", fee_usd > 0, fee_rate_applied=None, gross=20.0, entry_shares=19.8306
        gt_inner = {
            "slot_id": "GTRN_7454190",
            "market_id": "7454190",
            "token_id": "tok_t4b_1",
            "box_type": "GRADUATED_TOURNAMENT",
            "shares": 19.8306,
            "gross_entry_shares": 20.0,
            "entry_px": 0.153,
            "raw_notional_usd": 3.06,
            "notional_usd": 3.06,
            "cost_usd": 3.06,
            "collateral_usd": 3.06,
            "fee_usd": 0.0259,
            "entry_fee_asset": "SHARES",
            "entry_fee_cash_usd": 0.0,
        }
        pos_mirror = {
            **dict(gt_inner),
            "entry_shares": 19.8306,
            "remaining_shares": 19.8306,
            "entry_price": 0.153,
            "cost_basis_usd": 3.06,
            "remaining_cost_basis": 3.06,
            "hold_to_maturity_lock": True,
            "status": "POSITION_CONFIRMED",
        }
        harv = SimpleNamespace(
            dry_run=False,
            ONCHAIN_SOURCE="POLYGON_ONCHAIN_ERC1155",
            _wallet_token_balance=lambda tid: (20.0, "POLYGON_ONCHAIN_ERC1155") if tid == "tok_t4b_1" else (0.0, "POLYGON_ONCHAIN_ERC1155"),
            active_positions={"GTRN_7454190": pos_mirror},
            _grad_tourn_open_positions={"7454190": gt_inner},
        )
        healed = reconcile_v2_settled_gross_shares_and_cash_fee(harv, pos_mirror, confirm_status="POSITION_CONFIRMED")
        self.assertTrue(healed)
        self.assertAlmostEqual(pos_mirror["entry_shares"], 20.0, places=4)
        self.assertAlmostEqual(pos_mirror["shares"], 20.0, places=4)
        self.assertAlmostEqual(pos_mirror["remaining_shares"], 20.0, places=4)
        self.assertEqual(pos_mirror["entry_fee_asset"], "PUSD")
        self.assertAlmostEqual(pos_mirror["fee_usd"], 0.0259, places=4)
        self.assertAlmostEqual(pos_mirror["entry_fee_cash_usd"], 0.0259, places=4)
        self.assertAlmostEqual(pos_mirror["cost_usd"], 3.0859, places=4)
        # Inner _grad_tourn_open_positions synced so _sync_graduated_state_mirrors never reverts it!
        self.assertAlmostEqual(gt_inner["shares"], 20.0, places=4)
        self.assertEqual(gt_inner["entry_fee_asset"], "PUSD")
        self.assertAlmostEqual(gt_inner["cost_usd"], 3.0859, places=4)

    def test_07_sigterm_calls_graduated_shutdown_cancel_before_save_state(self) -> None:
        harv_src = Path("src/polymarket_research/polymarket_live_harvester.py").read_text(encoding="utf-8")
        idx_sh = harv_src.index("# Graceful SIGTERM/SIGINT shutdown:")
        sh_block = harv_src[idx_sh : idx_sh + 2200]
        idx_cancel = sh_block.index("cancel_graduated_entry_quotes_for_shutdown(self, self.executor)")
        idx_save = sh_block.index("await asyncio.to_thread(self.save_state)")
        self.assertLess(idx_cancel, idx_save, "Graduated entry quotes MUST be canceled BEFORE save_state() on SIGTERM!")

    def test_07b_sp2_pregate_clamps_dummy_16sh_notional_live_runtime(self) -> None:
        from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER
        from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester

        now_f = time.time()
        hv = PolymarketLiveHarvester.__new__(PolymarketLiveHarvester)
        hv.dry_run = False
        hv.enforce_pure_riskless_mode = True
        hv.enforce_paused_riskless_sleeves = True
        hv._startup_reconciled = True
        hv._is_d1_box_halted = lambda: False
        hv._is_unlimited_slots_active = lambda: True
        hv._is_v5_unleashed_active = lambda: True
        hv._global_halt_reasons = lambda: []
        hv._reconciling_market_ids = lambda: set()
        hv._live_sleeve_graduation_stats = lambda _sl: (10, 10, 0, 5.0)
        hv._record_ft_candidate_funnel = lambda *_a, **_kw: None
        hv.reconciled_nav_usd = 196.40
        hv.total_account_equity = 196.40
        hv._last_known_collateral = 170.0
        hv.live_bankroll = 170.0
        hv.active_positions = {
            "POS_FILL_1": {
                "box_type": "GRADUATED_TOURNAMENT",
                "live_sleeve": "BARBELL_T4B_STRIKE_LADDER",
                "question": "Will BTC close above $90000?",
                "side": "YES",
                "remaining_cost_basis": 111.34,
                "best_bid": 0.45,
                "end_ts": now_f + 86400.0,
            }
        }
        hv._grad_tourn_open_positions = {}
        hv.pending_entry_intents = {}
        hv._grad_tourn_active_quotes = {}
        hv.closed_positions = []
        hv.seen_d1_boxes = set()
        hv._seen_d1_box_ts = {}
        hv._d1_retry_cooldown_until = {}
        hv._maker_anchor_inflight = set()
        hv._maker_anchor_type_inflight = set()
        hv.executor = SimpleNamespace(client=SimpleNamespace(), _fee_cache={})
        hv.risk_config = {"enable_bond1_live_bridge": True}

        rb_test = {
            "strict_pure_riskless_mode": True,
            "enable_single_leg_maker_bond1": True,
            "enable_guarded_r1_canaries_live": True,
            "enable_guarded_r1_fillable_bands": True,
            "enable_r1_daily_loss_breaker": True,
            "r1_min_p_model_fillable": 0.965,
            "r1_max_nav_pct": 0.058,
            "sp2_canary_clip_cap_usd": 12.0,
            "r1_max_daily_loss_usd": 10.0,
            "r1_max_daily_gross_loss_usd": 15.0,
            "r1_max_open_risk_usd": 60.0,
            "r1_max_daily_losses_per_sleeve": 3,
            "non_r0_max_per_factor_direction_usd": 18.0,
            "non_r0_max_total_open_exposure_usd": 125.0,
            "paused_riskless_sleeves": [],
        }
        # Dummy 16-share SP2 candidate ($15.94 notional) while $13.66 Scenario Wall headroom is free (125 - 111.34 = 13.66)
        cand_sp2 = {
            "box_type": "SINGLE_LEG_MAKER_LOCK",
            "sleeve_source": "SP2_NBA_ENDGAME_LOCK",
            "asset": "NCAAB",
            "event_id": "EV_NCAAB_LIVE",
            "leg_a_market_id": "7588573",
            "leg_a_token_id": "tok_sp2_y",
            "leg_a_opp_token_id": "tok_sp2_n",
            "leg_a_side": "YES",
            "leg_a_condition_id": "0x" + "aa" * 32,
            "shares": 16,
            "anchor_bid_px": 0.996,
            "p_model": 0.985,
            "expiry_ts": now_f + 30.0,  # short TTE triggers clean exit AFTER passing pre-gate Scenario Wall!
            "ts_unix": now_f,
            "dedupe_key": "SP2_CLAMP_TEST_1",
            "pair_dedupe_key": "SP2_CLAMP_PAIR_1",
        }
        with (
            patch.dict(
                GLOBAL_GOVERNANCE_MANAGER._snapshot,
                {"directional": {"riskless_only_mode": True}, "riskless_boxes": rb_test},
                clear=False,
            ),
            patch(
                "src.polymarket_research.stage_c_zero_loss_velocity.load_alpha124_graduation_maps_with_lkg_cache",
                return_value=({"SP2_NBA_ENDGAME_LOCK": {"closed": 10, "wins": 10, "losses": 0}}, {}, None),
            ),
        ):
            res = asyncio.run(hv.maybe_execute_graduated_single_leg_maker_lock(cand_sp2))
            # Must NOT reject on SCENARIO_WALL_TOTAL_NON_R0_CAP (clamped $15.94 -> $11.39 <= $13.66 headroom!)
            self.assertNotIn("SCENARIO_WALL_TOTAL_NON_R0_CAP", str(res.get("reason") or ""))
            self.assertEqual(str(res.get("reason") or ""), "STALE_OR_OUTSIDE_TTE_WINDOW")

            # Now shrink Scenario Wall headroom to $2.00 (< 5-share min lot ~$4.98) -> MUST reject cleanly!
            hv.active_positions["POS_FILL_1"]["remaining_cost_basis"] = 123.00
            cand_sp2["dedupe_key"] = "SP2_CLAMP_TEST_2"
            res_tight = asyncio.run(hv.maybe_execute_graduated_single_leg_maker_lock(cand_sp2))
            self.assertIn("SCENARIO_WALL_TOTAL_NON_R0_CAP", str(res_tight.get("reason") or ""))

    def test_08_non_r0_notional_partial_fill_and_sll_pool_excludes_gtrn_quotes(self) -> None:
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            _is_graduated_tournament_intent,
            compute_r1_scenario_wall_clip_cap_usd,
            compute_sll_entry_budget,
            pending_intents_cash_reserved_usd,
            pending_intents_synced_equity_usd,
        )

        # 1) _non_r0_notional partial-fill fix: matched=$0.50 on reserved=$10.00 must count $10.00 (not $0.50!)
        rb_sw = {"non_r0_max_per_factor_direction_usd": 12.0, "non_r0_max_total_open_exposure_usd": 50.0}
        harv_pf = SimpleNamespace(
            active_positions={},
            _grad_tourn_open_positions={},
            _grad_tourn_active_quotes={},
            pending_entry_intents={
                "PARTIAL_1": {
                    "sleeve": "SP2_NBA_ENDGAME_LOCK",
                    "asset": "NBA",
                    "event_id": "EV_PF",
                    "direction": "YES",
                    "matched_notional_usd": 0.50,
                    "reserved_usd": 10.00,
                    "notional_usd": 9.50,
                }
            },
        )
        cap_pf = compute_r1_scenario_wall_clip_cap_usd(
            harv_pf,
            "SP2_NBA_ENDGAME_LOCK",
            200.0,
            rb_sw,
            candidate_box={"sleeve_source": "SP2_NBA_ENDGAME_LOCK", "asset": "NBA", "event_id": "EV_PF", "leg_a_side": "YES"},
        )
        # fd_cap=12.0 - 10.0 = 2.0 (if inverted bug were present, it would wrongly return 11.5!)
        self.assertAlmostEqual(cap_pf, 2.0, places=2)

        # 2) GTRN_Q_* / GRADUATED_TOURNAMENT / graduated_quote_inflight excluded from SLL maker pool & slot counters
        intents_mix = {
            "GTRN_Q_101": {
                "box_type": "GRADUATED_TOURNAMENT",
                "notional_usd": 55.60,
                "live_maker_anchor_inflight": True,
                "graduated_quote_inflight": True,
                "collat_drop_usd": 5.0,
            },
            "GTRN_Q_102": {
                "notional_usd": 12.00,
                "live_maker_anchor_inflight": True,
            },
            "BOND1_MKR_201": {
                "box_type": "SINGLE_LEG_MAKER_LOCK",
                "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                "notional_usd": 15.00,
                "live_maker_anchor_inflight": True,
            },
        }
        self.assertTrue(_is_graduated_tournament_intent("GTRN_Q_101", intents_mix["GTRN_Q_101"]))
        self.assertTrue(_is_graduated_tournament_intent("GTRN_Q_102", intents_mix["GTRN_Q_102"]))
        self.assertFalse(_is_graduated_tournament_intent("BOND1_MKR_201", intents_mix["BOND1_MKR_201"]))
        # only_maker_anchor=True counts ONLY BOND1 ($15.00), NOT GTRN_Q_* ($67.60)!
        self.assertAlmostEqual(pending_intents_cash_reserved_usd(intents_mix, only_maker_anchor=True), 15.00, places=2)
        # only_maker_anchor=False STILL counts ALL intents ($82.60) for real free-cash safety!
        self.assertAlmostEqual(pending_intents_cash_reserved_usd(intents_mix, only_maker_anchor=False), 82.60, places=2)
        self.assertAlmostEqual(pending_intents_synced_equity_usd(intents_mix), 0.0, places=2)

        # Verify _act_sll_za and _act_sll_m skip GTRN_Q_* intents cleanly
        rp2_src = Path("src/polymarket_research/riskless_protocol_v2_expansion.py").read_text(encoding="utf-8")
        self.assertIn("and not _is_graduated_tournament_intent(_ik_za, _iv_za)", rp2_src)
        self.assertIn("and not _is_graduated_tournament_intent(_ik_m, _iv_m)", rp2_src)

    def test_09_relayer_v2_auth_uses_has_relayer_v2_auth_for_personal_key(self) -> None:
        from src.polymarket_research.riskless_machine_gun_engine import attempt_onchain_batch_redemptions_impl

        # Mock executor with personal RELAYER_API_KEY only (POLY_BUILDER_API_KEY unset) -> must NOT return early at auth check!
        ex_mock = SimpleNamespace(
            signature_type=3,
            dry_run=False,
            private_key="",  # stops safely right after auth check (proves auth check passed!)
            funder_address="",
            should_defer_relayer_v2_op=lambda _k: (False, ""),
            has_relayer_v2_auth=MagicMock(return_value=True),
        )
        with patch.dict(os.environ, {"POLY_BUILDER_API_KEY": "", "BUILDER_API_KEY": ""}, clear=False):
            res = attempt_onchain_batch_redemptions_impl(
                ex_mock,
                [{"condition_id": "0x" + "11" * 32, "neg_risk": False}, {"condition_id": "0x" + "22" * 32, "neg_risk": False}],
            )
            self.assertIsNone(res)
            ex_mock.has_relayer_v2_auth.assert_called_once()

        # Verify harvester L5543 checks executor.has_relayer_v2_auth()
        harv_src = Path("src/polymarket_research/polymarket_live_harvester.py").read_text(encoding="utf-8")
        self.assertIn('_has_rel_auth_fn = getattr(self.executor, "has_relayer_v2_auth", None)', harv_src)

    # ------------------------------------------------------------------
    # 4. P1-1/2/3: WS Budget Reallocation, Full-Throttle Focus & HYPER_GROWTH Config
    # ------------------------------------------------------------------
    def test_10_alpha124_ws_budget_reallocation_within_450_cap(self) -> None:
        from src.polymarket_research.alpha_124_shadow_daemon import Alpha124ShadowDaemon
        from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER

        now_f = time.time()
        d = Alpha124ShadowDaemon(single_scan=True)
        d.single_scan = False
        d.riskless_bridge_only = True
        d._dormant_opps_path = Path("__nonexistent_pcl069_dormant__.json")

        # Populate paused D1 pairs (must be skipped in bridge-only when D1 is paused!)
        d.dominance_pairs = {
            "d1_0": (
                SimpleNamespace(end_ts=now_f + 900.0, up_token="d1_l_u", down_token="d1_l_d"),
                SimpleNamespace(end_ts=now_f + 300.0, up_token="d1_s_u", down_token="d1_s_d"),
            )
        }
        # Populate 90 UMA markets (180 tokens) -> bridge-only should allocate up to 120 UMA tokens (60 markets, up from 30!)
        d.uma_proposed_markets = {
            f"u_{i}": {
                "bestBid": 0.992 if i < 60 else 0.50,
                "bestAsk": 0.996 if i < 60 else 0.52,
                "volume24hr": 1000.0 - i,
                "clobTokenIds": json.dumps([f"uma_y_{i}", f"uma_n_{i}"]),
            }
            for i in range(90)
        }
        # Populate 14 closed NegRisk convert slates with 6 brackets each (168 tokens) -> capped at 100 NRC tokens
        d.negrisk_convert_slates = {
            f"nrc_{i}": SimpleNamespace(
                is_closed_convert_safe=True,
                end_ts=now_f + 3600.0 * (i + 1),
                brackets=[{"yes_token": f"nrc_y_{i}_{b}", "no_token": f"nrc_n_{i}_{b}"} for b in range(6)],
            )
            for i in range(14)
        }
        # Populate 40 zero-fee binary metas + 30 CAL1 rungs -> combined ZeroFee/CAL1 capped at 80 tokens
        d._ws_reactive_bin_metas = [
            {"yes_token_id": f"zf_y_{i}", "no_token_id": f"zf_n_{i}", "fee_rate": 0.0, "end_ts": now_f + 7200.0 + i}
            for i in range(40)
        ]
        d.cal1_ladders = {
            "cal_0": SimpleNamespace(
                rungs=[SimpleNamespace(yes_token=f"cal_y_{i}", no_token=f"cal_n_{i}", end_ts=now_f + 7200.0 + i) for i in range(30)]
            )
        }
        # Populate 30 sports games + 20 AFF1 bundles -> combined SP2/MKR_LOCK1 capped at 80 tokens
        d.multi_sport_games = {
            f"gm_{i}": SimpleNamespace(end_ts=now_f + 1800.0, ml_a_token=f"sp_a_{i}", ml_b_token=f"sp_b_{i}", spreads=[])
            for i in range(30)
        }
        d.aff1_bundles = {
            f"aff_{i}": SimpleNamespace(
                settle_est_ts=now_f + 1800.0,
                markets=[SimpleNamespace(tok_0=f"aff_0_{i}", tok_1=f"aff_1_{i}")],
            )
            for i in range(20)
        }

        snap_ws = {
            "riskless_boxes": {
                "alpha124_ws_watch_max_tokens": 450,
                "paused_riskless_sleeves": [
                    "D1_SAME_ORACLE_DOMINANCE_BOX",
                    "D1_QUIET_BOOK_BOX",
                    "D1_4H_DOMINANCE_BOX",
                    "S2_EXACT_TWAP_LOCK",
                    "S2_RTDS_EXACT_TWAP_INTEGRATOR",
                ],
            }
        }
        with patch.dict(GLOBAL_GOVERNANCE_MANAGER._snapshot, snap_ws, clear=False):
            toks = d._desired_d1_ws_tokens(now_f, max_cap=1500)

        self.assertLessEqual(len(toks), 450)
        self.assertNotIn("d1_l_u", toks)
        uma_cnt = sum(1 for t in toks if t.startswith("uma_"))
        nrc_cnt = sum(1 for t in toks if t.startswith("nrc_"))
        zf_cal_cnt = sum(1 for t in toks if t.startswith(("zf_", "cal_")))
        sp_aff_cnt = sum(1 for t in toks if t.startswith(("sp_", "aff_")))
        self.assertEqual(uma_cnt, 120)
        self.assertEqual(nrc_cnt, 100)
        self.assertEqual(zf_cal_cnt, 80)
        self.assertEqual(sp_aff_cnt, 80)
        self.assertGreater(sum(1 for t in toks if t.startswith("cal_")), 0, "CAL1 tokens must be pinned on WS!")
        self.assertGreater(sum(1 for t in toks if t.startswith("aff_")), 0, "AFF1/MKR_LOCK1 tokens must be pinned on WS!")

    def test_11_full_throttle_prioritizes_cal1_negrisk_uma_weather_ahead_of_fam_a(self) -> None:
        from src.polymarket_research.full_throttle_pipeline import DormantOpportunityEntry, DormantOpportunityStore

        with tempfile.TemporaryDirectory() as tmp:
            store = DormantOpportunityStore(Path(tmp) / "dorm.json", max_entries=50)
            # Populate 10 static Fam A binaries with tight gaps (2..11 bps) AND Fam E CAL1 (15 bps) + Fam C NegRisk (20 bps)
            for i in range(10):
                store.entries[f"FAM_A_BIN_{i}"] = DormantOpportunityEntry(
                    candidate_id=f"FAM_A_BIN_{i}",
                    family_code="A",
                    sub_type="C1_BINARY",
                    title_summary=f"Static mirrored binary {i}",
                    market_ids=(f"m_a{i}",),
                    event_ids=(f"ev_a{i}",),
                    instrument_ids=(f"tok_a_{i}_y", f"tok_a_{i}_n"),
                    dormant_reason="NEAR_ARB_WITHIN_THRESHOLD",
                    gap_to_breakeven_bps=2.0 + i,
                    best_gap_to_breakeven_bps=2.0 + i,
                    book_top_signature={},
                    structure_dict=None,
                    first_stored_ts=100.0,
                    last_checked_ts=100.0,
                    status="DORMANT",
                )
            store.entries["FAM_E_CAL1"] = DormantOpportunityEntry(
                candidate_id="FAM_E_CAL1",
                family_code="E",
                sub_type="CAL1_SURVIVAL",
                title_summary="Deadline ladder",
                market_ids=("m_e1", "m_e2"),
                event_ids=("ev_e1",),
                instrument_ids=("tok_e_early", "tok_e_late"),
                dormant_reason="NEAR_ARB_WITHIN_THRESHOLD",
                gap_to_breakeven_bps=15.0,
                best_gap_to_breakeven_bps=15.0,
                book_top_signature={},
                structure_dict=None,
                first_stored_ts=100.0,
                last_checked_ts=100.0,
                status="DORMANT",
            )
            store.entries["FAM_C_NR"] = DormantOpportunityEntry(
                candidate_id="FAM_C_NR",
                family_code="C",
                sub_type="NR2_CONVERT",
                title_summary="NegRisk slate",
                market_ids=("m_c1", "m_c2", "m_c3"),
                event_ids=("ev_c1",),
                instrument_ids=("tok_c1", "tok_c2", "tok_c3"),
                dormant_reason="NEAR_ARB_WITHIN_THRESHOLD",
                gap_to_breakeven_bps=20.0,
                best_gap_to_breakeven_bps=20.0,
                book_top_signature={},
                structure_dict=None,
                first_stored_ts=100.0,
                last_checked_ts=100.0,
                status="DORMANT",
            )
            out_p = Path(tmp) / "dormant_fast_rescan_tokens.json"
            toks = store.export_fast_rescan_tokens(out_path=out_p, max_tokens=16)
            # Fam A capped at 70% (11 tokens) so CAL1 + NegRisk tokens & specs are ALWAYS exported!
            self.assertIn("tok_e_early", toks)
            self.assertIn("tok_c1", toks)
            doc = json.loads(out_p.read_text(encoding="utf-8"))
            self.assertEqual(doc["two_leg_box_spec_count"], 1)
            self.assertEqual(doc["negrisk_spec_count"], 1)

        # Verify _select_tokens_for_book_poll prioritizes E/H/C/K ahead of static Fam A
        ft_src = Path("src/polymarket_research/full_throttle_pipeline.py").read_text(encoding="utf-8")
        self.assertIn('fam_order = ("E", "H", "D", "F", "I", "G")', ft_src)
        self.assertIn("int(hot_cap * 0.22)", ft_src)

    def test_12_hyper_growth_config_parity_permission_gate_and_toxic_bleeder_locks(self) -> None:
        from src.paa_os.permissions import PermissionGate
        from src.polymarket_research.holistic_strategy_governance import (
            DEFAULT_HOLISTIC_CONFIG,
            _deep_merge_validated,
            get_unleashed_v5_tier_profile,
        )

        cfg = json.loads(Path("config/polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        vcfg = _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, cfg)
        rb = vcfg["riskless_boxes"]
        self.assertEqual(rb["bond1_free_cash_pct_recovery"], 0.90)
        self.assertEqual(rb["bridged_zero_fee_cap_usd_recovery"], 120.0)
        self.assertEqual(rb["dormant_ws_rescan_max_tokens"], 600)

        # HYPER_GROWTH envelope ($196.40 NAV) picks up 0.90 & $120.0 cleanly
        env_hg = get_unleashed_v5_tier_profile(196.40, 263.94, vcfg)
        self.assertEqual(env_hg["tier"], "HYPER_GROWTH")
        self.assertEqual(env_hg["bond1_free_cash_pct"], 0.90)
        self.assertEqual(env_hg["bridged_zero_fee_cap_usd"], 120.0)

        # Validation rejects out-of-range recovery parameters
        bad1 = copy.deepcopy(cfg)
        bad1["riskless_boxes"]["bond1_free_cash_pct_recovery"] = 0.99
        with self.assertRaises(ValueError):
            _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, bad1)
        bad2 = copy.deepcopy(cfg)
        bad2["riskless_boxes"]["bridged_zero_fee_cap_usd_recovery"] = 999.0
        with self.assertRaises(ValueError):
            _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, bad2)

        # PermissionGate passes cleanly vs pre-PCL-069 baseline
        base_cfg = copy.deepcopy(cfg)
        base_cfg["riskless_boxes"].pop("bond1_free_cash_pct_recovery", None)
        base_cfg["riskless_boxes"].pop("bridged_zero_fee_cap_usd_recovery", None)
        base_cfg["riskless_boxes"]["dormant_ws_rescan_max_tokens"] = 400
        ok, viol = PermissionGate().inspect_config_envelope(base_cfg, cfg)
        self.assertTrue(ok, f"PermissionGate violations: {viol}")
        self.assertEqual(viol, [])

        # Banned toxic bleeders & lock_false_k flags MUST remain strictly disabled
        self.assertTrue(cfg["directional"]["riskless_only_mode"])
        for false_k in (
            "enable_v8_lp_2a_cover_floor_complete_set",
            "v8_lp_2a_allow_managed_loss_quoter",
            "enable_s2_twap_lock_live",
            "enable_domain_b_rebate_maker_live",
            "enable_two_leg_maker_anchor_boxes",
            "enable_pre_split_overround_gun",
            "enable_ungraduated_v3_math_live",
            "allow_nr0_multileg_dynamic_unpause",
        ):
            self.assertFalse(bool(rb.get(false_k)), f"{false_k} must stay strictly False!")
        paused_set = set(rb.get("paused_riskless_sleeves") or [])
        for banned_sl in (
            "B2_BARRIER_NO_LOCK",
            "LP_2A_COVER_FLOOR_COMPLETE_SET",
            "S2_EXACT_TWAP_LOCK",
            "S2_RTDS_EXACT_TWAP_INTEGRATOR",
        ):
            self.assertIn(banned_sl, paused_set, f"{banned_sl} must remain paused!")
        for d1_sl in (
            "D1_SAME_ORACLE_DOMINANCE_BOX",
            "D1_QUIET_BOOK_BOX",
            "D1_4H_DOMINANCE_BOX",
        ):
            self.assertIn(d1_sl, paused_set, f"{d1_sl} explicitly paused in PCL-167!")
        self.assertTrue(bool(rb.get("d1_reject_sequential_fok_live")))
        self.assertAlmostEqual(float(rb.get("d1_min_depth_mult_gate") or 0.0), 2.25, places=4)


if __name__ == "__main__":
    unittest.main()
