#!/usr/bin/env python3
"""
Hermetic Regression Suite for PCL-183 (Phase 2A + Phase 2B + Phase 2C):
  1. Phase 2A (`COLAB_R0_UMA_DISPUTE_GUARDRAIL_V1` + Empty-Book/Air-Gap First-Mover `BOND1`):
     - Deterministic NB02 pre-entry hard dispute vetoes (`PRIOR_UMA_DISPUTE_HISTORY`,
       `GEOPOLITICS_HARD_DISPUTE_VETO`, `NEWS_ARTICLE_NON_ORACLE_SOURCE`,
       `NB02_AMBIGUOUS_DISPUTE_PHRASE`, `NEGRISK_MISSING_OFFICIAL_URL_VETO`) across
       `BOND1`, `BOND2`, `MKR_LOCK1`, `SP4`, `is_clean_r0_market`, `R0_40`, and
       `_execute_graduated_r0_box`.
     - Unblocks `PCL-155` `<$5.00` top-dust air-gap `near_bid_usd` deadlock AND enables
       first-mover `$0.995-$0.996` (`$0.990` on `0.01`-tick books) `postOnly` maker bids
       strictly on verified on-chain `PROPOSED_UNDISPUTED` `BOND1` empty/low-bid books.
  2. Phase 2B (Protocol V2 `PositionManager` Gasless Complete-Set Merge + `eth_call` Preflight):
     - Unified Collateral Router (`0x12121212006e4CD160D18e3F00711dA5C3372600`) `0x5b63685e`
       merge calldata for `0x01...` binary and `0x02...` NegRisk V2 conditions.
     - Mandatory static `w3.eth.call` preflight before Relayer V2 submission; automatic
       fail-closed fallback (`0` Relayer submits + hold-to-redemption latch) on revert.
     - Conservative `S4A` disputed V2 entry block preserved while unlocking V2 merges for
       Bucket-2 `EARLY_TP` complement exits, `C1`, and `R0_44`.
  3. Phase 2C (Wave-4 Shadow Arena 2-In / 2-Out Sub-Niche Split, `0` Extra HTTP/CPU):
     - Adds shadow-only `T15E_ISOLATED_SOCCER_ML_SHARP_MAKER` and
       `T15F_ISOLATED_EQUITY_THRESHOLD_IV_MAKER`; pauses `T2B_SPORTS_SHARP_ANCHOR` and
       `T4A_CRYPTO_RANGE_VS_ABOVE_PARITY` (`107` total `dsr_n_trials`, `77` paused, `30` active).
"""

from __future__ import annotations

import asyncio
import copy
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
import tempfile
import types
from typing import Any, Dict
import unittest
from unittest.mock import MagicMock, patch

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402, F401

import scripts.barbell_shadow_arena as bsa  # noqa: E402
from scripts.deploy_polymarket_live import (  # noqa: E402
    DEPLOY_MANIFEST,
    LOCAL_DEPLOYED_MODELS_QA_GATE,
)
import scripts.evaluate_barbell_graduation as ebg  # noqa: E402
from src.directional_alpha.barbell_shadow_strategies import (  # noqa: E402
    L2BookSnapshot,
    T15E_SOCCER_ESPN_LEAGUES,
    T15F_ALLOWED_EQUITY_TICKERS,
    TRACK_IDS,
    TRACK_ORACLE_FAMILY,
    evaluate_t15e_isolated_soccer_ml_sharp_maker,
    evaluate_t15f_isolated_equity_threshold_iv_maker,
)
from src.paa_os.permissions import PermissionGate  # noqa: E402
from src.polymarket_research.graduated_tournament_live_executor import (  # noqa: E402
    _execute_graduated_r0_box,
    _execute_or_defer_complement_merge,
    step_v14_graduated_tournament_orchestrator,
)
from src.polymarket_research.holistic_strategy_governance import (  # noqa: E402
    DEFAULT_HOLISTIC_CONFIG,
)
from src.polymarket_research.polymarket_live_executor import (  # noqa: E402
    PolymarketLiveExecutor,
)
from src.polymarket_research.r0_shadow_tournament_models import (  # noqa: E402
    evaluate_r0_40_cross_market_implication_maker_boxes,
    is_clean_r0_market,
)
from src.polymarket_research.redeem_settled_positions import (  # noqa: E402
    CTF_CONTRACT,
    PROTOCOL_V2_COLLATERAL_ROUTER,
    encode_ctf_merge_or_split_calldata,
)
from src.polymarket_research.riskless_protocol_v2_expansion import (  # noqa: E402
    check_sll_cand_dispute_guard,
    classify_market_rule_dispute_risk,
    emit_single_leg_maker_lock_cand_impl,
    eval_sll_fresh_book_and_peg,
    is_v2_position_manager_merge_blocked,
    passes_uma_bond_dispute_guard,
)
from src.polymarket_research.tournament_graduation_evaluator import (  # noqa: E402
    BARBELL_LIVE_ELIGIBLE_SPECS,
)

TEST_REL = "tests/test_pcl183_phase2_r0_dispute_v2_merge_and_wave4_shadow.py"
V2_CID_BIN = "0x01a7d73e5e6b3530ee76404085b78a582d000000000000000000000000000000"
V2_CID_NR = "0x0207c02cb5d01b6511fb23007f571d5347000000000000000000000000000200"
V1_CID_STD = "0x" + "ab" * 32


def _bk(tid: str, bid: float, ask: float, sz: float = 200.0, ts: float = 1_797_336_000.0) -> L2BookSnapshot:
    return L2BookSnapshot(
        token_id=tid,
        bids=[(round(bid, 4), sz), (round(max(0.001, bid - 0.01), 4), sz)],
        asks=[(round(ask, 4), sz), (round(min(0.999, ask + 0.01), 4), sz)],
        ts=ts,
    )


def _extract_best_bid(bids: list[dict[str, Any]]) -> tuple[float, float]:
    best_p = 0.0
    best_u = 0.0
    for row in bids or []:
        p = float(row.get("price") or 0.0)
        s = float(row.get("size") or 0.0)
        if p > 0.0 and s > 0.0 and p > best_p:
            best_p = p
            best_u = p * s
    return best_p, best_u


class TestPCL183Phase2R0DisputeV2MergeAndWave4Shadow(unittest.TestCase):
    def test_01_phase2a_nb02_dispute_shield_blocks_iran_7393476_and_preserves_clean_oracles(self) -> None:
        iran_7393476 = {
            "id": "7393476",
            "question": "Will Iran agree to end enrichment of uranium by December 31?",
            "description": "Resolves via consensus of credible reporting.",
            "category": "geopolitics",
            "resolutionSource": "https://www.iranintl.com",
            "umaResolutionStatus": "proposed",
            "umaResolutionStatuses": '["proposed", "disputed", "proposed"]',
            "outcomes": '["Yes", "No"]',
            "clobTokenIds": '["IR_Y1", "IR_N1"]',
            "endDate": "2026-12-31T23:59:59Z",
            "feesEnabled": False,
            "volume24hr": 50000.0,
        }
        iran_early = {
            **iran_7393476,
            "id": "7393475",
            "question": "Will Iran agree to end enrichment of uranium by December 15?",
            "clobTokenIds": '["IR_Y0", "IR_N0"]',
            "endDate": "2026-12-15T23:59:59Z",
        }
        risk = classify_market_rule_dispute_risk(iran_7393476)
        self.assertTrue(risk["dispute_risk"])
        self.assertTrue(risk["hard_dispute_veto"])
        for expected_rsn in (
            "PRIOR_UMA_DISPUTE_HISTORY",
            "GEOPOLITICS_HARD_DISPUTE_VETO",
            "NEWS_ARTICLE_NON_ORACLE_SOURCE",
            "NB02_AMBIGUOUS_DISPUTE_PHRASE",
        ):
            self.assertIn(expected_rsn, risk["reasons"])

        # Hard-veto blocks BOND1 even after 7,200s seasoning & blocks BOND2 / MKR_LOCK1 / SP4
        self.assertFalse(passes_uma_bond_dispute_guard(iran_7393476, {"proposal_age_sec": 7200.0}))
        for slv in (
            "BOND1_UMA_RESOLUTION_CARRY",
            "BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY",
            "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
            "SP4_SOCCER_STOPPAGE_TIME_2GOAL_LOCK",
        ):
            veto_msg = check_sll_cand_dispute_guard(
                {**iran_7393476, "sleeve_source": slv, "proposal_age_sec": 7200.0, "is_final": True}
            )
            self.assertIsNotNone(veto_msg)
            self.assertIn("DISPUTE_HARD_HAZARD_VETO", str(veto_msg))

        # Universal R0 filter + R0_40 Branch 3 + live _execute_graduated_r0_box reject Iran/news/geopolitics
        self.assertFalse(is_clean_r0_market(iran_7393476))
        now_ts = 1_797_336_000.0
        bks_r40 = {
            "IR_Y0": _bk("IR_Y0", 0.50, 0.52, ts=now_ts),
            "IR_N0": _bk("IR_N0", 0.45, 0.48, ts=now_ts),
            "IR_Y1": _bk("IR_Y1", 0.48, 0.50, ts=now_ts),
            "IR_N1": _bk("IR_N1", 0.48, 0.50, ts=now_ts),
        }
        self.assertEqual(
            evaluate_r0_40_cross_market_implication_maker_boxes(
                [iran_early, iran_7393476],
                bks_r40,
                now_ts=now_ts,
                extract_tokens_fn=bsa.extract_yes_no_tokens,
            ),
            [],
        )
        # Parent event geopolitics tag propagation on sub-markets without market-level category
        sub_mkt_ev_tag = {
            "id": "990011",
            "question": "Will talks conclude by Friday?",
            "_event_tags": [{"slug": "diplomacy-ceasefire"}],
            "outcomes": '["Yes", "No"]',
            "clobTokenIds": '["T1", "T2"]',
        }
        self.assertTrue(classify_market_rule_dispute_risk(sub_mkt_ev_tag)["hard_dispute_veto"])
        self.assertFalse(is_clean_r0_market(sub_mkt_ev_tag))

        # Live graduated R0 box bridge defense-in-depth veto
        ok_box, _, _, _ = _execute_graduated_r0_box(
            types.SimpleNamespace(dry_run=True),
            types.SimpleNamespace(dry_run=True),
            {
                "r0_execution_mode": "R0_MAKER_ANCHOR_BOX",
                "legs": [
                    {"market_id": "7393475", "condition_id": V1_CID_STD, "token_id": "IR_N0", "side": "NO", "question": iran_early["question"]},
                    {"market_id": "7393476", "condition_id": "0x" + "cd" * 32, "token_id": "IR_Y1", "side": "YES", "question": iran_7393476["question"]},
                ],
            },
            quotes={},
            positions={},
            seen_sigs={},
            get_norm_book_fn=lambda *_a, **_k: (None, True),
            v8_cfg={},
            now_f=now_ts,
            nav_f=125.0,
            eng_used=0.0,
            eng_cap_usd=100.0,
            track_nav_pct=0.08,
            tid="R0_40_CROSS_MARKET_IMPLICATION_MAKER_BOX",
            live_slv="BARBELL_R0_40_IMPLICATION_MAKER_BOX",
            src="BARBELL",
            sig_id="SIG_IR_1",
            sig_end_ts=now_ts + 86400.0,
        )
        self.assertFalse(ok_box)

        # Clean official URLs & career retirement announcement stay clean; non-empty prose non-NegRisk seasons
        prose_non_nr = {
            "question": "Will Team A win Trophy Z?",
            "category": "sports",
            "resolutionSource": "Official league announcement",
            "negRisk": False,
        }
        r_prose = classify_market_rule_dispute_risk(prose_non_nr)
        self.assertTrue(r_prose["dispute_risk"])
        self.assertFalse(r_prose["hard_dispute_veto"])
        self.assertEqual(r_prose["min_proposal_age_sec"], 3600.0)
        self.assertFalse(
            classify_market_rule_dispute_risk(
                {"question": "Will Novak Djokovic announce his retirement before 2027?", "description": "Official announcement."}
            )["dispute_risk"]
        )

    def test_02_phase2a_bond1_air_gap_dust_unblock_and_first_mover_empty_book_pricing(self) -> None:
        import time as _time_mod

        now_ts = _time_mod.time()
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            cand_file = td_p / "cands.jsonl"
            state_file = td_p / "state.json"
            daemon_live = types.SimpleNamespace(
                single_scan=False,
                _last_d1_live_emit_ts={},
                _token_tick_sizes={},
                _authoritative_tick_sizes={},
            )

            # 1. PCL-155 air-gap unblock: $1.98 L1 dust at 0.992 above $114 depth at 0.950 now emits live!
            bk_air_gap = {
                "bids": [{"price": "0.992", "size": "2.0"}, {"price": "0.950", "size": "120.0"}],
                "asks": [{"price": "0.999", "size": "200.0"}],
                "minimum_tick_size": "0.001",
                "_s2_meta": {
                    "uma_proposed_verified": True,
                    "umaResolutionStatus": "proposed",
                    "dispute_risk": False,
                    "volume24hr": 1500.0,
                    "total_volume_usd": 3000.0,
                    "rem_challenge_sec": 3600.0,
                },
            }
            bk_opp_clean = {"bids": [{"price": "0.001", "size": "500.0"}], "asks": [{"price": "0.020", "size": "500.0"}]}
            emitted_gap = emit_single_leg_maker_lock_cand_impl(
                daemon_live,
                cand_file=cand_file,
                state_file=state_file,
                default_cand_path=td_p / "other_cands.jsonl",
                default_state_path=td_p / "other_state.json",
                extract_best_bid_fn=_extract_best_bid,
                sleeve_source="BOND1_UMA_RESOLUTION_CARRY",
                asset="SPORTS",
                dedupe_key="BOND1_MKR_GAP1",
                pair_dedupe_key="BOND1_GAP1",
                token_id="tok_win_gap",
                opp_token_id="tok_opp_gap",
                market_id="881001",
                condition_id=V1_CID_STD,
                side_label="YES",
                display_label="SPORTS Celtics",
                bk_win=bk_air_gap,
                bk_opp=bk_opp_clean,
                neg_risk=False,
                close_ts=now_ts + 3600.0,
                now_ts=now_ts,
                min_resting_bid=0.950,
                max_resting_bid=0.997,
                min_maker_edge=0.003,
                max_opp_bid=0.008,
                hold_to_maturity=True,
                p_model=1.0,
                maker_rebate_ps=0.0,
                target_bid_px=None,
            )
            self.assertTrue(emitted_gap, "Air-gap book with $1.98 top dust + $114 @ 0.95 must emit!")

            # 2. First-mover empty-book verified UMA_PROPOSED BOND1 (`bids == []`) emits at $0.996 (and $0.990 on 0.01 tick)
            bk_empty_win = {
                "bids": [],
                "asks": [{"price": "0.999", "size": "150.0"}],
                "minimum_tick_size": "0.001",
                "_s2_meta": {
                    "bond1_first_mover_empty_book": True,
                    "uma_proposed_verified": True,
                    "umaResolutionStatus": "proposed",
                    "dispute_risk": False,
                    "is_zero_fee": True,
                    "volume24hr": 800.0,
                    "total_volume_usd": 1200.0,
                    "rem_challenge_sec": 3600.0,
                },
            }
            emitted_empty = emit_single_leg_maker_lock_cand_impl(
                daemon_live,
                cand_file=cand_file,
                state_file=state_file,
                default_cand_path=td_p / "other_cands.jsonl",
                default_state_path=td_p / "other_state.json",
                extract_best_bid_fn=_extract_best_bid,
                sleeve_source="BOND1_UMA_RESOLUTION_CARRY",
                asset="SPORTS",
                dedupe_key="BOND1_MKR_EMPTY1",
                pair_dedupe_key="BOND1_EMPTY1",
                token_id="tok_win_empty",
                opp_token_id="tok_opp_empty",
                market_id="881002",
                condition_id=V1_CID_STD,
                side_label="YES",
                display_label="SPORTS Knicks",
                bk_win=bk_empty_win,
                bk_opp=bk_opp_clean,
                neg_risk=False,
                close_ts=now_ts + 3600.0,
                now_ts=now_ts,
                min_resting_bid=0.940,
                max_resting_bid=0.998,
                min_maker_edge=0.002,
                max_opp_bid=0.004,
                hold_to_maturity=True,
                p_model=1.0,
                maker_rebate_ps=0.0,
                target_bid_px=0.9960,
            )
            self.assertTrue(emitted_empty)
            rows = [json.loads(ln) for ln in cand_file.read_text(encoding="utf-8").splitlines() if ln.strip()]
            rec_empty = next(r for r in rows if r["leg_a_market_id"] == "881002")
            self.assertAlmostEqual(float(rec_empty["anchor_bid_px"]), 0.9960, places=4)
            self.assertTrue(rec_empty.get("bond1_first_mover_empty_book"))

            # Harvester fresh-book peg accepts verified BOND1 empty book at $0.996 (0.001 tick) and $0.990 (0.01 tick)
            veto_001, _, px_001, sh_001, _ = eval_sll_fresh_book_and_peg(
                {"bids": [], "asks": [{"price": 0.999, "size": 150.0}], "minimum_tick_size": 0.001},
                bk_opp_clean,
                rec_empty,
                anc_bid_px=0.996,
                min_rb=0.940,
                max_rb=0.998,
                max_opp=0.004,
                budget=12.0,
                tk_wf=0.001,
                real_clob_sll=True,
                enforce_b1_v53=True,
                is_mlk1=False,
                is_s2_mkr=False,
                repost_n_in=0,
                b1_q_cap=500.0,
            )
            self.assertIsNone(veto_001, msg=f"Unexpected 0.001-tick veto: {veto_001}")
            self.assertAlmostEqual(px_001, 0.9960, places=4)
            self.assertGreaterEqual(sh_001, 5)

            veto_01, _, px_01, _, _ = eval_sll_fresh_book_and_peg(
                {"bids": [], "asks": [], "minimum_tick_size": 0.01},
                bk_opp_clean,
                rec_empty,
                anc_bid_px=0.996,
                min_rb=0.940,
                max_rb=0.998,
                max_opp=0.004,
                budget=12.0,
                tk_wf=0.01,
                real_clob_sll=True,
                enforce_b1_v53=True,
                is_mlk1=False,
                is_s2_mkr=False,
                repost_n_in=0,
                b1_q_cap=500.0,
                coarse_01_pinned=True,
            )
            self.assertIsNone(veto_01, msg=f"Unexpected 0.01-tick veto: {veto_01}")
            self.assertAlmostEqual(px_01, 0.9900, places=4)

            # Fail-closed checks: unverified MKR_LOCK1 empty book, dispute_risk=True, or opp_bid > 0.004 MUST veto!
            veto_mlk, _, _, _, _ = eval_sll_fresh_book_and_peg(
                {"bids": [], "asks": [{"price": 0.999, "size": 150.0}]},
                bk_opp_clean,
                {**rec_empty, "sleeve_source": "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER"},
                anc_bid_px=0.980,
                min_rb=0.960,
                max_rb=0.992,
                max_opp=0.008,
                budget=12.0,
                tk_wf=0.001,
                real_clob_sll=True,
                enforce_b1_v53=True,
                is_mlk1=True,
                is_s2_mkr=False,
                repost_n_in=0,
                b1_q_cap=500.0,
            )
            self.assertIn("DUAL_BOOK_CONSENSUS_VETO", str(veto_mlk))

            veto_opp_hi, _, _, _, _ = eval_sll_fresh_book_and_peg(
                {"bids": [], "asks": [{"price": 0.999, "size": 150.0}]},
                {"bids": [{"price": "0.007", "size": "100.0"}], "asks": []},
                rec_empty,
                anc_bid_px=0.996,
                min_rb=0.940,
                max_rb=0.998,
                max_opp=0.008,
                budget=12.0,
                tk_wf=0.001,
                real_clob_sll=True,
                enforce_b1_v53=True,
                is_mlk1=False,
                is_s2_mkr=False,
                repost_n_in=0,
                b1_q_cap=500.0,
            )
            self.assertIn("DUAL_BOOK_CONSENSUS_VETO", str(veto_opp_hi))

    def test_03_phase2b_protocol_v2_router_merge_eth_call_preflight_batch_and_fallback(self) -> None:
        # 1. Calldata encoding for V2 binary (`0x01...`), V2 NegRisk (`0x02...`), and V1 CTF (`0xab...`)
        for v2_cid in (V2_CID_BIN, V2_CID_NR):
            tgt_m, cd_m = encode_ctf_merge_or_split_calldata(v2_cid, 12.0, is_merge=True)
            tgt_s, cd_s = encode_ctf_merge_or_split_calldata(v2_cid, 12.0, is_split=True)
            self.assertEqual(tgt_m, PROTOCOL_V2_COLLATERAL_ROUTER)
            self.assertEqual(tgt_s, PROTOCOL_V2_COLLATERAL_ROUTER)
            self.assertTrue(cd_m.startswith("0x5b63685e"))
            self.assertTrue(cd_s.startswith("0x82d3b9f1"))
            self.assertEqual(len(cd_m), 2 + 8 + 64 + 64)  # 68 bytes ABI payload
            self.assertTrue(cd_m.endswith(f"{12_000_000:064x}"))

        tgt_v1, cd_v1 = encode_ctf_merge_or_split_calldata(V1_CID_STD, 12.0, is_merge=True)
        self.assertEqual(tgt_v1, CTF_CONTRACT)
        self.assertTrue(cd_v1.startswith("0x9e7212ad"))

        # 2. Live executor capability flag + static `eth_call` preflight pass vs revert
        with tempfile.TemporaryDirectory() as tmp:
            ex = PolymarketLiveExecutor(dry_run=True, ledger_path=str(Path(tmp) / "orders.jsonl"))
            self.assertTrue(ex.supports_v2_position_manager_merge)
            ex.dry_run = False
            ex.signature_type = 3
            ex.funder_address = "0x013A2474454fBd8738cff6a7f204eF1bc377F4e9"
            ex.private_key = "0x" + "11" * 32

            with patch.dict(os.environ, {"POLY_RELAYER_API_KEY": "", "RELAYER_API_KEY": "", "POLY_BUILDER_API_KEY": "", "BUILDER_API_KEY": ""}, clear=False):
                self.assertFalse(ex.supports_v2_position_manager_merge)
                self.assertTrue(is_v2_position_manager_merge_blocked({}, V2_CID_BIN, ex=ex))

            tok0_int = int(V2_CID_BIN[2:], 16) & ~1
            tok1_int = tok0_int | 1
            tok_nr0_int = int(V2_CID_NR[2:], 16) & ~1
            tok_nr1_int = tok_nr0_int | 1
            bals = {
                tok0_int: 12_000_000,
                tok1_int: 12_000_000,
                tok_nr0_int: 8_000_000,
                tok_nr1_int: 8_000_000,
            }

            class _CallRes:
                def __init__(self, val: Any) -> None:
                    self._val = val

                def call(self) -> Any:
                    return self._val

            class _FakePMFns:
                def balanceOf(self, _owner: str, tid_int: int) -> _CallRes:
                    return _CallRes(bals.get(int(tid_int), 0))

                def isApprovedForAll(self, _acc: str, _op: str) -> _CallRes:
                    return _CallRes(True)

            class _FakeContract:
                functions = _FakePMFns()

            fake_w3 = MagicMock()
            fake_w3.eth.account.from_key.return_value = types.SimpleNamespace(address="0x9703b71686219d34869e8fb89a93263f9e0d50a5")
            fake_w3.eth.contract.return_value = _FakeContract()
            fake_w3.eth.call.return_value = b""
            fake_w3.eth.wait_for_transaction_receipt.return_value = {"status": 1}

            dispatched: list[tuple[int, list[tuple[str, str]], str]] = []
            wrap_calls: list[float] = []
            ex._dispatch_funder_calls = lambda _w3, _W3, _pk, st, _fc, _sc, calls, tag: (  # type: ignore[method-assign]
                dispatched.append((st, list(calls), tag)) or ("0x" + "ee" * 32)
            )
            ex.wrap_idle_usdce_to_pusd = lambda min_usd=1.0: (  # type: ignore[method-assign]
                wrap_calls.append(min_usd) or {"wrapped": False}
            )
            ex.should_defer_relayer_v2_op = lambda *_a, **_k: (False, 0.0, "")  # type: ignore[method-assign]

            with (
                patch.dict(os.environ, {"POLY_BUILDER_API_KEY": "test_bk"}, clear=False),
                patch("src.polymarket_research.riskless_machine_gun_engine.get_fast_polygon_web3", return_value=fake_w3),
            ):
                self.assertTrue(ex.supports_v2_position_manager_merge)
                self.assertFalse(is_v2_position_manager_merge_blocked({}, V2_CID_BIN, ex=ex))

                res_ok = ex.attempt_onchain_complete_set_merge(V2_CID_BIN, min_pairs=5.0, max_pairs=12.0, neg_risk=False)
                self.assertEqual(res_ok, ("0x" + "ee" * 32, 12.0))
                self.assertEqual(len(dispatched), 1)
                self.assertEqual(len(dispatched[0][1]), 1)
                self.assertEqual(dispatched[0][1][0][0].lower(), PROTOCOL_V2_COLLATERAL_ROUTER.lower())
                self.assertTrue(dispatched[0][1][0][1].startswith("0x5b63685e"))
                self.assertEqual(wrap_calls, [], "Native pUSD V2 merge must NOT invoke legacy USDC.e wrap!")

                # Batch V2 merge (0x01 binary + 0x02 NegRisk V2 in a single Relayer batch)
                dispatched.clear()
                b_res = ex.attempt_onchain_batch_complete_set_merges(
                    [
                        {"key": "K_BIN", "condition_id": V2_CID_BIN, "min_pairs": 5.0, "max_pairs": 12.0, "neg_risk": False},
                        {"key": "K_NR", "condition_id": V2_CID_NR, "min_pairs": 5.0, "max_pairs": 8.0, "neg_risk": True},
                    ]
                )
                self.assertEqual(b_res, ("0x" + "ee" * 32, {"K_BIN": 12.0, "K_NR": 8.0}))
                self.assertEqual(len(dispatched), 1)
                self.assertEqual(len(dispatched[0][1]), 2)

                # Static eth_call preflight revert -> ZERO Relayer V2 dispatches + immediate condition quarantine!
                dispatched.clear()
                fake_w3.eth.call.side_effect = RuntimeError("execution reverted: 0xf4d678b8")
                self.assertIsNone(ex.attempt_onchain_complete_set_merge(V2_CID_BIN, min_pairs=5.0, max_pairs=12.0))
                self.assertIn(V2_CID_BIN.lower(), ex._v2_merge_blocked_conditions)
                self.assertIsNone(
                    ex.attempt_onchain_batch_complete_set_merges(
                        [{"key": "K_BIN", "condition_id": V2_CID_BIN, "min_pairs": 5.0, "max_pairs": 12.0}]
                    )
                )
                self.assertEqual(dispatched, [])

                # Bucket-2 EARLY_TP complement merge retries transient 1-block 0-balance lag once, then latches hold-to-settlement on 2nd failed V2 retry
                ex._v2_merge_blocked_conditions.clear()
                fake_w3.eth.call.side_effect = None
                bals[tok0_int] = 0
                hv_stub = types.SimpleNamespace(dry_run=False, _last_known_collateral=100.0, live_bankroll=100.0)
                pos_v2: Dict[str, Any] = {
                    "market_id": "7808006",
                    "condition_id": V2_CID_BIN,
                    "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
                    "token_id": str(tok0_int),
                    "opp_token_id": str(tok1_int),
                    "shares": 12.0,
                    "entry_px": 0.30,
                    "cost_usd": 3.60,
                    "neg_risk": False,
                }
                acts: list[dict[str, Any]] = []
                now_f = 1_797_336_000.0
                ok1 = _execute_or_defer_complement_merge(
                    hv_stub, ex, mid="7808006", pos=pos_v2, positions={"7808006": pos_v2},
                    tp_cancel_cd={}, merged_qty_req=12.0, comp_raw_cash=6.60, comp_fee_usd=0.0,
                    comp_total_cost=6.60, already_debited=True, now_f=now_f, actions=acts,
                )
                self.assertFalse(ok1)
                self.assertFalse(pos_v2.get("_comp_merge_v2_hold_to_settlement", False))
                ok2 = _execute_or_defer_complement_merge(
                    hv_stub, ex, mid="7808006", pos=pos_v2, positions={"7808006": pos_v2},
                    tp_cancel_cd={}, merged_qty_req=12.0, comp_raw_cash=6.60, comp_fee_usd=0.0,
                    comp_total_cost=6.60, already_debited=True, now_f=now_f + 65.0, actions=acts,
                )
                self.assertFalse(ok2)
                self.assertTrue(pos_v2.get("_comp_merge_v2_hold_to_settlement"))
                self.assertEqual(acts[-1]["action"], "EARLY_TP_COMPLEMENT_V2_HOLD_TO_SETTLEMENT")

                # S4A disputed V2 entry stays blocked EVEN WHEN supports_v2_position_manager_merge is True
                with tempfile.TemporaryDirectory() as sig_td:
                    sig_p = Path(sig_td) / "signals.jsonl"
                    sig_p.write_text(
                        json.dumps({
                            "signal_id": "BB_S4A_V2_DISP",
                            "emitted_ts": now_f,
                            "ttl_sec": 90.0,
                            "track_id": "S4A_DISPUTED_COMPLETE_SET_MERGE",
                            "market_id": "7808006",
                            "condition_id": V2_CID_BIN,
                            "yes_token_id": str(tok0_int),
                            "no_token_id": str(tok1_int),
                            "neg_risk": False,
                            "uma_status": "disputed",
                            "execution_mode": "TAKER_INSTANT_MERGE",
                        }) + "\n",
                        encoding="utf-8",
                    )
                    rb_s4 = copy.deepcopy(DEFAULT_HOLISTIC_CONFIG["riskless_boxes"])
                    rb_s4.update({"enable_barbell_graduated_live": True, "barbell_graduated_tracks": ["S4A_DISPUTED_COMPLETE_SET_MERGE"]})
                    ex_s4 = MagicMock()
                    ex_s4.dry_run = False
                    ex_s4.supports_v2_position_manager_merge = True
                    ex_s4.get_token_neg_risk.return_value = False
                    hv_s4 = types.SimpleNamespace(
                        dry_run=True, executor=ex_s4, holistic_config={"riskless_boxes": rb_s4},
                        config={"riskless_boxes": rb_s4}, _riskless_boxes_cfg=dict(rb_s4),
                        live_bankroll=120.0, _last_known_collateral=120.0, total_account_equity=120.0,
                        reconciled_nav_usd=120.0, active_positions={}, pending_entry_intents={}, closed_positions=[],
                    )
                    res_s4 = step_v14_graduated_tournament_orchestrator(
                        hv_s4,
                        now_ts=now_f,
                        barbell_signals_path=sig_p,
                        directional_signals_path=Path(sig_td) / "dir.jsonl",
                    )
                    self.assertEqual(res_s4.get("entries", 0), 0)
                    ex_s4.execute_snipe_order.assert_not_called()

    def test_04_phase2c_wave4_t15e_soccer_ml_and_t15f_equity_threshold_shadow_2in_2out(self) -> None:
        # 1. Exact 107 / 77 / 30 shadow slot budget & strict shadow-only isolation
        t15e_tid = "T15E_ISOLATED_SOCCER_ML_SHARP_MAKER"
        t15f_tid = "T15F_ISOLATED_EQUITY_THRESHOLD_IV_MAKER"
        self.assertEqual(len(TRACK_IDS), 111)
        self.assertEqual(len(set(TRACK_IDS)), 111)
        self.assertEqual(len(ebg.TRACK_SPECS), 111)
        self.assertEqual(len(bsa.PAUSED_LIVE_SHADOW_TRACKS), 81)
        self.assertEqual(len(TRACK_IDS) - len(bsa.PAUSED_LIVE_SHADOW_TRACKS), 30)
        self.assertEqual(bsa.PAUSED_LIVE_SHADOW_TRACKS, ebg.PAUSED_LIVE_SHADOW_TRACKS)
        self.assertEqual(
            bsa.PAUSED_PCL183_SHADOW_TRACKS,
            frozenset({"T2B_SPORTS_SHARP_ANCHOR", "T4A_CRYPTO_RANGE_VS_ABOVE_PARITY"}),
        )
        self.assertEqual(len(BARBELL_LIVE_ELIGIBLE_SPECS), 98)
        for tid, fam in ((t15e_tid, "ESPN_BOOK"), (t15f_tid, "YAHOO_VOL")):
            self.assertIn(tid, TRACK_IDS)
            self.assertIn(tid, ebg.TRACK_SPECS)
            self.assertIn(tid, ebg.TRACK_INTRODUCED_UTC)
            self.assertEqual(TRACK_ORACLE_FAMILY.get(tid), fam)
            self.assertNotIn(tid, bsa.PAUSED_LIVE_SHADOW_TRACKS)
            self.assertNotIn(tid, BARBELL_LIVE_ELIGIBLE_SPECS)

        # 2. T15E unit invariants: accepts 3-way regulation soccer team-win; rejects DNB, draw, advance, totals, NBA, >48h
        yb_soc = _bk("SOC_Y", 0.50, 0.55)
        nb_soc = _bk("SOC_N", 0.45, 0.50)
        ok_15e = evaluate_t15e_isolated_soccer_ml_sharp_maker(
            league="EPL",
            market_id="910001",
            event_id="EPL_1",
            question="Will Arsenal FC win on 2026-12-16?",
            team_name="Arsenal FC",
            p_sharp=0.56,
            game_state="PREGAME",
            yes_book=yb_soc,
            no_book=nb_soc,
            volume_usd=25000.0,
            fees_enabled=True,
            fee_type="sports_fees_v2",
            three_way=True,
            p_home=0.56,
            p_away=0.20,
            p_draw=0.24,
            outcomes=["Yes", "No"],
            tte_hours=18.0,
        )
        self.assertIsNotNone(ok_15e)
        assert ok_15e is not None
        self.assertEqual(ok_15e["track"], t15e_tid)
        self.assertEqual(ok_15e["execution_mode"], "PREGAME_PASSIVE_MAKER")
        self.assertEqual(ok_15e["cluster_id"], "SOCCER_ML:EPL_1")
        self.assertIn("EPL", T15E_SOCCER_ESPN_LEAGUES)

        # Reject 2-way DNB (p_home + p_away == 1.0, p_draw=None), draw market, cup advance, >48h TTE, non-soccer
        self.assertIsNone(
            evaluate_t15e_isolated_soccer_ml_sharp_maker(
                league="EPL", market_id="910002", event_id="EPL_1", question="Will Arsenal FC win on 2026-12-16?",
                team_name="Arsenal FC", p_sharp=0.56, game_state="PREGAME", yes_book=yb_soc, no_book=nb_soc,
                volume_usd=25000.0, fees_enabled=False, fee_type=None, three_way=True,
                p_home=0.70, p_away=0.30, p_draw=None, outcomes=["Yes", "No"], tte_hours=18.0,
            )
        )
        for bad_q in (
            "Will Arsenal FC vs. Chelsea FC end in a draw?",
            "Will Arsenal FC advance to the next round?",
            "Will Arsenal FC win the UEFA Champions League?",
            "Arsenal FC vs. Chelsea FC: Over 2.5 goals",
        ):
            self.assertIsNone(
                evaluate_t15e_isolated_soccer_ml_sharp_maker(
                    league="EPL", market_id="910003", event_id="EPL_1", question=bad_q,
                    team_name="Arsenal FC", p_sharp=0.56, game_state="PREGAME", yes_book=yb_soc, no_book=nb_soc,
                    volume_usd=25000.0, fees_enabled=False, fee_type=None, three_way=True,
                    p_home=0.56, p_away=0.20, p_draw=0.24, outcomes=["Yes", "No"], tte_hours=18.0,
                )
            )
        self.assertIsNone(
            evaluate_t15e_isolated_soccer_ml_sharp_maker(
                league="NBA", market_id="910004", event_id="NBA_1", question="Will Celtics win?",
                team_name="Celtics", p_sharp=0.56, game_state="PREGAME", yes_book=yb_soc, no_book=nb_soc,
                volume_usd=25000.0, fees_enabled=False, fee_type=None, three_way=True,
                p_draw=0.10, outcomes=["Yes", "No"], tte_hours=12.0,
            )
        )

        # 3. T15F unit invariants: accepts pure 1:1 single-stock EXPIRY_DIGITAL; rejects commodities, indices, barriers, weekend
        wed_ts = datetime(2026, 12, 16, 16, 0, tzinfo=timezone.utc).timestamp()
        sat_ts = datetime(2026, 12, 19, 16, 0, tzinfo=timezone.utc).timestamp()
        yb_eq = _bk("NV_Y", 0.62, 0.66, ts=wed_ts)
        nb_eq = _bk("NV_N", 0.34, 0.38, ts=wed_ts)
        ok_15f = evaluate_t15f_isolated_equity_threshold_iv_maker(
            market_id="920001",
            event_id="EV_NVDA",
            question="Will NVIDIA (NVDA) close above $140 on December 18?",
            spot_symbol="NVDA",
            asset_class="EQUITY",
            contract_kind="EXPIRY_DIGITAL",
            direction="ABOVE",
            contract_strike=140.0,
            underlying_spot=143.0,
            base_iv_annual=0.42,
            tte_days=2.2,
            tte_var_days=2.0,
            expiry_date_tag="2026-12-18",
            yes_book=yb_eq,
            no_book=nb_eq,
            volume_usd=15000.0,
            fees_enabled=False,
            fee_type="zero_fee",
            now_ts=wed_ts,
        )
        self.assertIsNotNone(ok_15f)
        assert ok_15f is not None
        self.assertEqual(ok_15f["track"], t15f_tid)
        self.assertEqual(ok_15f["execution_mode"], "POST_ONLY_MAKER")
        self.assertIn("NVDA", T15F_ALLOWED_EQUITY_TICKERS)

        # Reject commodities (CL=F / GC=F / USO), indices (^GSPC / SPY), barriers (BARRIER_ONETOUCH), weekend, >7d TTE
        for bad_sym, bad_ac, bad_kind, ts_use, tte_use in (
            ("CL=F", "COMMODITY_FUTURES", "EXPIRY_DIGITAL", wed_ts, 2.2),
            ("USO", "ETF", "EXPIRY_DIGITAL", wed_ts, 2.2),
            ("^GSPC", "INDEX", "EXPIRY_DIGITAL", wed_ts, 2.2),
            ("NVDA", "EQUITY", "BARRIER_ONETOUCH", wed_ts, 2.2),
            ("NVDA", "EQUITY", "EXPIRY_DIGITAL", sat_ts, 2.2),
            ("NVDA", "EQUITY", "EXPIRY_DIGITAL", wed_ts, 12.0),
        ):
            self.assertIsNone(
                evaluate_t15f_isolated_equity_threshold_iv_maker(
                    market_id="920002", event_id="EV_X", question="Will asset close above $140?",
                    spot_symbol=bad_sym, asset_class=bad_ac, contract_kind=bad_kind, direction="ABOVE",
                    contract_strike=140.0, underlying_spot=143.0, base_iv_annual=0.42,
                    tte_days=tte_use, tte_var_days=2.0, expiry_date_tag="2026-12-18",
                    yes_book=yb_eq, no_book=nb_eq, volume_usd=15000.0, fees_enabled=False,
                    fee_type="zero_fee", now_ts=ts_use,
                )
            )

        # 4. End-to-end BarbellShadowArena integration: T2B paused (0 quotes), T15E & T15F post shadow quotes, 0 live signals
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0, paused_tracks=bsa.PAUSED_LIVE_SHADOW_TRACKS)
            gs_iso = datetime.fromtimestamp(wed_ts + 6 * 3600.0, tz=timezone.utc).isoformat()
            eq_end_iso = datetime.fromtimestamp(wed_ts + 48 * 3600.0, tz=timezone.utc).isoformat()
            ev_soc = {
                "id": "ev_epl_ars",
                "title": "Arsenal FC vs. Everton FC",
                "endDate": gs_iso,
                "markets": [
                    {
                        "id": "m_epl_ars",
                        "conditionId": "0x" + "11" * 32,
                        "question": "Will Arsenal FC win on 2026-12-16?",
                        "outcomes": '["Yes", "No"]',
                        "clobTokenIds": '["SOC_Y", "SOC_N"]',
                        "gameStartTime": gs_iso,
                        "endDate": gs_iso,
                        "volumeNum": 30000.0,
                        "feesEnabled": False,
                    }
                ],
            }
            g_soc = {
                "event_id": "ESPN_EPL_99",
                "league": "EPL",
                "game_state": "PREGAME",
                "start_ts": wed_ts + 6 * 3600.0,
                "home_short": "Arsenal",
                "home_name": "Arsenal FC",
                "away_short": "Everton",
                "away_name": "Everton FC",
                "home_aliases": ["arsenal", "arsenal fc"],
                "away_aliases": ["everton", "everton fc"],
                "p_home": 0.56,
                "p_away": 0.20,
                "p_draw": 0.24,
                "three_way": True,
            }
            m_nvda = {
                "id": "m_nvda_140",
                "_event_id": "ev_nvda_wk",
                "_event_title": "NVIDIA (NVDA) Weekly Price",
                "conditionId": "0x" + "22" * 32,
                "question": "Will NVIDIA (NVDA) close above $140 on December 18?",
                "outcomes": '["Yes", "No"]',
                "clobTokenIds": '["NV_Y", "NV_N"]',
                "endDate": eq_end_iso,
                "volumeNum": 18000.0,
                "feesEnabled": False,
            }
            arena.run_cycle_with_data(
                now_ts=wed_ts,
                top_events=[],
                newest_markets=[],
                disputed_markets=[],
                books={"SOC_Y": yb_soc, "SOC_N": nb_soc, "NV_Y": yb_eq, "NV_N": nb_eq},
                deribit_snap={},
                espn_games=[g_soc],
                xtracker_windows=[],
                hrrr_max_c={},
                reward_pools={},
                clob_delays={},
                sports_events=[ev_soc],
                espn_fetched_ts=wed_ts - 5.0,
                t15a_markets=[m_nvda],
                t15a_unit_safe_snap={"NVDA": {"spot": 143.0, "vol_annual": 0.42}},
                yahoo_vol_indices={"VIX": 18.0, "VXN": 22.0},
            )
            self.assertEqual(arena.state["tracks"]["T2B_SPORTS_SHARP_ANCHOR"]["resting_quotes"], {})
            self.assertIn("15E_Q_m_epl_ars", arena.state["tracks"][t15e_tid]["resting_quotes"])
            self.assertEqual(len(arena.state["tracks"][t15f_tid]["resting_quotes"]), 1)
            sig_file = Path(td) / "live_graduated_signals.jsonl"
            if sig_file.exists():
                sig_txt = sig_file.read_text(encoding="utf-8")
                self.assertNotIn(t15e_tid, sig_txt)
                self.assertNotIn(t15f_tid, sig_txt)

    def test_05_zero_trust_permission_gate_manifest_and_pure_lf(self) -> None:
        self.assertIn(TEST_REL, DEPLOY_MANIFEST)
        self.assertIn(TEST_REL, LOCAL_DEPLOYED_MODELS_QA_GATE)

        # Live Bucket-2 roster remains untouched (Item 4 HOLD)
        cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        live_grad = set(((cfg.get("riskless_boxes") or {}).get("barbell_graduated_tracks") or []))
        self.assertNotIn("T15E_ISOLATED_SOCCER_ML_SHARP_MAKER", live_grad)
        self.assertNotIn("T15F_ISOLATED_EQUITY_THRESHOLD_IV_MAKER", live_grad)

        touched_rels = [
            "src/polymarket_research/redeem_settled_positions.py",
            "src/polymarket_research/polymarket_live_executor.py",
            "src/polymarket_research/graduated_tournament_live_executor.py",
            "src/polymarket_research/riskless_protocol_v2_expansion.py",
            "src/polymarket_research/alpha_124_shadow_daemon.py",
            "src/polymarket_research/r0_shadow_tournament_models.py",
            "src/polymarket_research/stage_c_zero_loss_velocity.py",
            "src/directional_alpha/barbell_shadow_strategies.py",
            "scripts/barbell_shadow_arena.py",
            "scripts/evaluate_barbell_graduation.py",
            "scripts/deploy_polymarket_live.py",
            "scripts/bundle_polymarket_full_codebase.py",
            TEST_REL,
        ]
        gate = PermissionGate()
        ok, violations = gate.inspect_candidate_diff(
            changed_files=touched_rels,
            diff_text="+PROTOCOL_V2_COLLATERAL_ROUTER_ADDRESS\n+COLAB_R0_UMA_DISPUTE_GUARDRAIL_V1\n+PAUSED_PCL183_SHADOW_TRACKS\n",
        )
        self.assertTrue(ok, f"PermissionGate rejected PCL-183 touched files: {violations}")
        self.assertEqual(violations, [])

        for rel in touched_rels:
            raw = (REPO_ROOT / rel).read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF detected in {rel}")

        root_ledger = (REPO_ROOT / "POLICY_CHANGE_LEDGER.md").read_bytes()
        ops_ledger = (REPO_ROOT / "ops" / "autonomy" / "POLICY_CHANGE_LEDGER.md").read_bytes()
        self.assertEqual(root_ledger, ops_ledger, "POLICY_CHANGE_LEDGER mirror drift detected")
        self.assertNotIn(b"\r\n", root_ledger)

    def test_06_adversarial_qa_p0_p1_p2_remediations(self) -> None:
        from src.directional_alpha.barbell_shadow_strategies import parse_t15a_unit_safe_options_question
        from src.polymarket_research.polymarket_live_executor import PolymarketLiveExecutor
        from src.polymarket_research.riskless_protocol_v2_expansion import is_v2_position_manager_merge_blocked
        from src.polymarket_research.stage_c_zero_loss_velocity import is_verified_same_condition_disputed_c1_instant_merge

        # P0-1(a): Real Gamma NegRisk sub-markets (`resolutionSource: ""`, URL in `description`) must NOT be hard-vetoed!
        gamma_wx_nr = {
            "id": "890101",
            "question": "Will the highest temperature in New York City be 50-51°F on Dec 16?",
            "description": "This market resolves to Weather Underground https://www.wunderground.com/history/daily/us/ny/new-york-city/KLGA",
            "category": "weather",
            "resolutionSource": "",
            "negRisk": True,
            "outcomes": '["Yes", "No"]',
            "clobTokenIds": '["WX1", "WX2"]',
        }
        r_wx = classify_market_rule_dispute_risk(gamma_wx_nr)
        self.assertFalse(r_wx["hard_dispute_veto"])
        self.assertFalse(r_wx["dispute_risk"])
        self.assertTrue(is_clean_r0_market(gamma_wx_nr))

        # Meanwhile, explicit non-empty prose resolutionSource on NegRisk with NO URL anywhere MUST still hard-veto!
        prose_nr_no_url = {
            "id": "890102",
            "question": "Who will win Reality Show Z?",
            "description": "Resolves according to official announcement.",
            "category": "culture",
            "resolutionSource": "Official network announcement",
            "negRisk": True,
        }
        r_prose_nr = classify_market_rule_dispute_risk(prose_nr_no_url)
        self.assertTrue(r_prose_nr["hard_dispute_veto"])
        self.assertIn("NEGRISK_MISSING_OFFICIAL_URL_VETO", r_prose_nr["reasons"])

        # P0-1(b): Standard Polymarket sports postponement boilerplate (`originally scheduled date`) must NOT hard-veto!
        clean_nba_boilerplate = {
            "id": "890103",
            "question": "Celtics vs. Knicks",
            "description": "This market refers to the NBA game originally scheduled for December 16. https://www.nba.com",
            "category": "sports",
            "resolutionSource": "",
            "negRisk": False,
        }
        self.assertFalse(classify_market_rule_dispute_risk(clean_nba_boilerplate)["hard_dispute_veto"])
        self.assertTrue(is_clean_r0_market(clean_nba_boilerplate))

        # P0-1(c): Numerical market-data feeds (`wsj.com/market-data`, `cnbc.com/quotes`, `bloomberg.com/quote`) are exempt from news hard-veto
        spx_wsj = {
            "id": "890104",
            "question": "Will S&P 500 (SPX) close above 6,100 on December 16?",
            "resolutionSource": "https://www.wsj.com/market-data/stocks",
            "category": "finance",
            "negRisk": False,
        }
        self.assertFalse(classify_market_rule_dispute_risk(spx_wsj)["hard_dispute_veto"])
        self.assertTrue(is_clean_r0_market(spx_wsj))

        # P0-2: Real PolymarketLiveExecutor fails closed on non-V2 condition_id even when supports_v2_position_manager_merge is True,
        #       AND disputed V2 C1 entry remains blocked by default under D-001!
        ex_real = PolymarketLiveExecutor.__new__(PolymarketLiveExecutor)
        ex_real.dry_run = False
        ex_real.signature_type = 3
        ex_real.funder_address = "0x013A2474454fBd8738cff6a7f204eF1bc377F4e9"
        ex_real.private_key = "0x" + "11" * 32
        ex_real._order_version_cache = {"tok_v2_a": 3, "tok_v2_b": 3}
        ex_real.has_relayer_v2_auth = lambda: True
        self.assertTrue(ex_real.supports_v2_position_manager_merge)
        self.assertTrue(is_v2_position_manager_merge_blocked({"order_version": 3}, V1_CID_STD, ex=ex_real))
        self.assertFalse(is_v2_position_manager_merge_blocked({"order_version": 3}, V2_CID_BIN, ex=ex_real))

        hv_disp = types.SimpleNamespace(executor=ex_real, holistic_config={"riskless_boxes": {}})
        c1_v2_disputed = {
            "box_type": "COMPLETE_SET",
            "sleeve_source": "C1_BINARY_COMPLETE_SET",
            "execution_mode": "TAKER_INSTANT_MERGE",
            "market_id": "99501",
            "condition_id": V2_CID_BIN,
            "leg_a_condition_id": V2_CID_BIN,
            "leg_b_condition_id": V2_CID_BIN,
            "leg_a_market_id": "99501",
            "leg_b_market_id": "99501",
            "leg_a_token_id": "tok_v2_a",
            "leg_b_token_id": "tok_v2_b",
            "leg_a_side": "YES",
            "leg_b_side": "NO",
            "neg_risk": False,
            "order_version": 3,
            "box_cost_net": 0.975,
            "shares": 10.0,
            "leg_a_avail_shares": 30.0,
            "leg_b_avail_shares": 30.0,
            "fee_rate": 0.0,
            "c1_instant_merge_eligible": True,
        }
        self.assertFalse(is_verified_same_condition_disputed_c1_instant_merge(c1_v2_disputed, harvester=hv_disp, is_maker=False))

        # P1-1: Unapproved sig_type==3 V2 merge probes 0x5b63685e eth_call and fails closed + quarantines condition on non-approval revert!
        ex_real._v2_merge_blocked_conditions = set()
        ex_real._record_v2_merge_blocked_condition(V2_CID_BIN)
        self.assertTrue(is_v2_position_manager_merge_blocked({"order_version": 3}, V2_CID_BIN, ex=ex_real))

        # P1-3: Intraday "drop below" / "fall below" parsed as BARRIER_ONETOUCH and rejected by T15F
        p_drop = parse_t15a_unit_safe_options_question("Will NVDA drop below $130 this week?")
        self.assertIsNotNone(p_drop)
        self.assertEqual(p_drop["contract_kind"], "BARRIER_ONETOUCH")
        yb_eq = L2BookSnapshot("NV_Y", [(0.40, 200.0)], [(0.44, 200.0)], 1_797_346_800.0)
        nb_eq = L2BookSnapshot("NV_N", [(0.56, 200.0)], [(0.60, 200.0)], 1_797_346_800.0)
        self.assertIsNone(
            evaluate_t15f_isolated_equity_threshold_iv_maker(
                market_id="99502",
                event_id="EV_DROP",
                question="Will NVDA fall below $130 at any point this week?",
                spot_symbol="NVDA",
                asset_class="EQUITY",
                contract_kind="EXPIRY_DIGITAL",
                direction="BELOW",
                contract_strike=130.0,
                underlying_spot=135.0,
                base_iv_annual=0.42,
                tte_days=2.0,
                tte_var_days=2.0,
                expiry_date_tag="2026-12-18",
                yes_book=yb_eq,
                no_book=nb_eq,
                volume_usd=5000.0,
                fees_enabled=False,
                fee_type="zero_fee",
                now_ts=1_797_346_800.0,
            )
        )

        # P1-2: T15F updates `_t15f_fair_prob_map` even when `cand_f is None` (adverse spot move -> STEAM_CANCELED works!)
        wed_ts = 1_797_346_800.0
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0, paused_tracks=bsa.PAUSED_LIVE_SHADOW_TRACKS)
            eq_end_iso = datetime.fromtimestamp(wed_ts + 48 * 3600.0, tz=timezone.utc).isoformat()
            m_nvda = {
                "id": "m_nvda_steam",
                "_event_id": "ev_nvda_steam",
                "_event_title": "NVIDIA (NVDA) Weekly Price",
                "conditionId": "0x" + "33" * 32,
                "question": "Will NVIDIA (NVDA) close above $140 on December 18?",
                "outcomes": '["Yes", "No"]',
                "clobTokenIds": '["NVS_Y", "NVS_N"]',
                "endDate": eq_end_iso,
                "volumeNum": 18000.0,
                "feesEnabled": False,
            }
            # No edge vs [0.55, 0.57] book (`cand_f is None`), yet `_t15f_fair_prob_map["m_nvda_steam"]` MUST populate!
            yb_tight = L2BookSnapshot("NVS_Y", [(0.55, 200.0)], [(0.57, 200.0)], wed_ts)
            nb_tight = L2BookSnapshot("NVS_N", [(0.43, 200.0)], [(0.45, 200.0)], wed_ts)
            arena._eval_t15f_isolated_equity_threshold_shadow(
                t15a_snap={"NVDA": {"spot": 141.0, "vol_annual": 0.42}},
                yahoo_vol_indices={"VIX": 18.0, "VXN": 22.0},
                deribit_snap={},
                candidate_markets=[m_nvda],
                books={"NVS_Y": yb_tight, "NVS_N": nb_tight},
                now_ts=wed_ts,
            )
            self.assertIn("m_nvda_steam", arena._t15f_fair_prob_map)


_PM_DATA_ISO_PCL183 = None


def setUpModule() -> None:
    global _PM_DATA_ISO_PCL183
    _PM_DATA_ISO_PCL183 = tests.PolymarketDataIsolation().enter()


def tearDownModule() -> None:
    global _PM_DATA_ISO_PCL183
    if _PM_DATA_ISO_PCL183 is not None:
        _PM_DATA_ISO_PCL183.exit()
        _PM_DATA_ISO_PCL183 = None


if __name__ == "__main__":
    unittest.main()
