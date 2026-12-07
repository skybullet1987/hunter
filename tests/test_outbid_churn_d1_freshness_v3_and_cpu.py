"""Regression tests for outbid-churn reduction, stale D1 cache gating, Gamma V3 propagation, and CPU quotas."""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

import pathlib
import tempfile
import time
import types
import unittest

from scripts import deploy_polymarket_live as dep
from src.polymarket_research.alpha_124_shadow_daemon import Alpha124ShadowDaemon
from src.polymarket_research.full_throttle_pipeline import (
    HarvesterCandidateBridge,
    InstrumentOrderBook,
)
from src.polymarket_research.riskless_protocol_v2_expansion import (
    check_ws_precheck_dust_outbid_impl,
    emit_single_leg_maker_lock_cand_impl,
    eval_sll_fresh_book_and_peg,
    eval_sll_live_book_poll,
    is_detector_book_fresh_for_live_d1,
    prepare_sll_stalk_guard,
    record_sll_exit_cooldown,
)


PROJECT_ROOT = pathlib.Path(__file__).resolve().parents[1]


class TestOutbidChurnD1FreshnessV3AndCpu(unittest.TestCase):
    def test_01_bond1_and_sp2_emitter_blocks_0999_wall_even_with_explicit_target_bid(self) -> None:
        now = 1_800_000_000.0
        with tempfile.TemporaryDirectory() as td:
            cand_f = pathlib.Path(td) / "cands.jsonl"
            state_f = pathlib.Path(td) / "state.json"
            dm = types.SimpleNamespace(
                single_scan=True,
                _last_d1_live_emit_ts={},
                _token_tick_sizes={},
                _authoritative_tick_sizes={},
            )
            extract_bb = lambda bids: (
                (max((float(b["price"]) for b in bids), default=0.0), sum(float(b["price"]) * float(b["size"]) for b in bids if float(b["price"]) == max((float(x["price"]) for x in bids), default=0.0)))
                if bids
                else (0.0, 0.0)
            )
            bk_wall = {"bids": [{"price": "0.999", "size": "300"}, {"price": "0.998", "size": "50"}], "asks": []}
            bk_opp = {"bids": [{"price": "0.001", "size": "50"}], "asks": []}
            ok_b1 = emit_single_leg_maker_lock_cand_impl(
                dm,
                sleeve_source="BOND1_UMA_RESOLUTION_CARRY",
                asset="SPORTS",
                dedupe_key="BOND1_MKR_WALL_1",
                pair_dedupe_key="BOND1_WALL_1",
                token_id="tok_w1",
                opp_token_id="tok_o1",
                market_id="900001",
                condition_id="0x1",
                side_label="YES",
                display_label="Wall Test",
                bk_win=bk_wall,
                bk_opp=bk_opp,
                neg_risk=False,
                close_ts=now + 3600.0,
                now_ts=now,
                min_resting_bid=0.945,
                max_resting_bid=0.998,
                min_maker_edge=0.002,
                max_opp_bid=0.008,
                hold_to_maturity=True,
                p_model=1.0,
                target_bid_px=0.998,
                maker_rebate_ps=0.0,
                extract_best_bid_fn=extract_bb,
                cand_file=cand_f,
                default_cand_path=cand_f,
                state_file=state_f,
                default_state_path=state_f,
            )
            self.assertFalse(ok_b1)
            self.assertFalse(cand_f.exists())

            # SP2 outbid at $0.995 when target_bid_px=$0.990 MUST also be blocked
            bk_sp2_outbid = {"bids": [{"price": "0.995", "size": "100"}], "asks": [{"price": "0.998", "size": "50"}]}
            ok_sp2 = emit_single_leg_maker_lock_cand_impl(
                dm,
                sleeve_source="SP2_NBA_ENDGAME_LOCK",
                asset="NBA",
                dedupe_key="SP2_MKR_OUTBID_1",
                pair_dedupe_key="SP2_OUTBID_1",
                token_id="tok_s1",
                opp_token_id="tok_so1",
                market_id="900002",
                condition_id="0x2",
                side_label="YES",
                display_label="SP2 Outbid",
                bk_win=bk_sp2_outbid,
                bk_opp=bk_opp,
                neg_risk=False,
                close_ts=now + 600.0,
                now_ts=now,
                min_resting_bid=0.940,
                max_resting_bid=0.994,
                min_maker_edge=0.005,
                max_opp_bid=0.020,
                hold_to_maturity=True,
                p_model=0.995,
                target_bid_px=0.990,
                maker_rebate_ps=0.0,
                extract_best_bid_fn=extract_bb,
                cand_file=cand_f,
                default_cand_path=cand_f,
                state_file=state_f,
                default_state_path=state_f,
            )
            self.assertFalse(ok_sp2)

    def test_02_fresh_book_and_ws_precheck_wall_and_sp2_fair_cap_cooldowns(self) -> None:
        now = 1_800_000_000.0
        # $80 $0.999 wall (previously only 30s) now gets 300s cooldown
        veto_50, cd_50, _, _, _ = eval_sll_fresh_book_and_peg(
            {"bids": [{"price": "0.999", "size": "80"}], "asks": []},
            {"bids": [{"price": "0.001", "size": "50"}], "asks": []},
            {"sleeve_source": "BOND1_UMA_RESOLUTION_CARRY", "p_model": 1.0, "min_maker_edge": 0.002},
            0.998, 0.945, 0.998, 0.008, 20.0, 0.001, True, True, False, False, 0, 350.0,
        )
        self.assertTrue(str(veto_50).startswith("BOND1_OUTBID_ABOVE_CAP:"))
        self.assertAlmostEqual(cd_50, 300.0, places=2)

        # SP2 on $0.999 book gets 600s cooldown
        veto_sp2, cd_sp2, _, _, _ = eval_sll_fresh_book_and_peg(
            {"bids": [{"price": "0.999", "size": "60"}], "asks": []},
            {"bids": [{"price": "0.001", "size": "50"}], "asks": []},
            {"sleeve_source": "SP2_NBA_ENDGAME_LOCK", "p_model": 0.995, "min_maker_edge": 0.005},
            0.990, 0.940, 0.998, 0.020, 10.0, 0.001, True, True, False, False, 0, 350.0,
        )
        self.assertTrue(str(veto_sp2).startswith("BOND1_OUTBID_ABOVE_CAP:"))
        self.assertAlmostEqual(cd_sp2, 600.0, places=2)

        # WS precheck respects SP2 fair cap (p_model - min_maker_edge = 0.990) even when max_box_cost_net=0.998
        retry_cd: dict[str, float] = {}
        hv = types.SimpleNamespace(
            _pos_market_ws=types.SimpleNamespace(
                get_l1_bbo=lambda tok, max_age_sec=1.5: None,
                get_book=lambda tok, max_age_sec=1.5: {"bids": [{"price": "0.995", "size": "100"}]},
            )
        )
        rej = check_ws_precheck_dust_outbid_impl(
            hv,
            {
                "leg_a_market_id": "7480969",
                "max_box_cost_net": 0.998,
                "p_model": 0.995,
                "min_maker_edge": 0.005,
            },
            "tok_sp2",
            "SP2_NBA_ENDGAME_LOCK",
            "SP2_DK_1",
            retry_cd,
            {},
            now,
        )
        self.assertIsNotNone(rej)
        self.assertAlmostEqual(retry_cd["MKT_SLL_CD:7480969"] - now, 300.0, places=2)

        # Full-throttle quote evaluator rejects $0.999 wall > $15
        win_bk = InstrumentOrderBook.from_raw(
            "tw",
            {"bids": [{"price": "0.998", "size": "20"}, {"price": "0.999", "size": "50"}], "asks": []},
        )
        opp_bk = InstrumentOrderBook.from_raw(
            "to",
            {"bids": [{"price": "0.001", "size": "20"}], "asks": []},
        )
        px_ft, rsn_ft = HarvesterCandidateBridge._evaluate_bond1_maker_quote(
            win_bk, opp_bk, 0.001, max_bid_cap=0.998
        )
        self.assertIsNone(px_ft)
        self.assertEqual(rsn_ft, "JIT_BOOK_REVERIFY_0999_WALL")

    def test_03_b2_stalker_escalation_and_sp2_fast_release_with_high_max_rb(self) -> None:
        now = 1_800_000_000.0
        # B2 stalker escalation: 120 -> 600 -> 1800 -> 3600 (and 2h memory window)
        h_b2 = types.SimpleNamespace(live_bankroll=210.0)
        cds_b2 = [
            record_sll_exit_cooldown(
                h_b2,
                f"B2LIVE_MKR_7468974",
                True,
                False,
                False,
                0,
                now + i * 300.0,
                market_id="7468974",
                buried_reason="outbid at $0.9850 (posted $0.9840) >= 35s",
                ask_depth_usd=100.0,
                sleeve_src="B2_BARRIER_NO_LOCK",
            )
            for i in range(4)
        ]
        self.assertEqual(cds_b2, [120.0, 600.0, 1800.0, 3600.0])

        # Once B2 has >=2 strikes, prepare_sll_stalk_guard caps repegs to 1 and drops buried hold to <=15s
        cand_b2 = {"sleeve_source": "B2_BARRIER_NO_LOCK", "leg_a_market_id": "7468974", "expiry_ts": now + 3600.0}
        eff_b2 = prepare_sll_stalk_guard(h_b2, "B2LIVE_MKR_7468974", cand_b2, 0, 5.0, 6, 45.0, now + 1500.0)
        self.assertEqual(cand_b2["_max_outbid_repegs"], 1)
        self.assertLessEqual(eff_b2, 15.0)

        # SP2 with max_rb=0.998 but fair cap ceil_l=0.992 releases in 10s when live bid jumps to $0.999
        sp2_cand = {"sleeve_source": "SP2_NBA_ENDGAME_LOCK", "p_model": 0.997, "min_maker_edge": 0.005}
        t0 = time.monotonic() - 12.0
        act, _, _, msg = eval_sll_live_book_poll(
            {"bids": [{"price": "0.001", "size": "100"}], "asks": []},
            {"bids": [{"price": "0.999", "size": "500"}], "asks": []},
            sp2_cand,
            0.992,
            0.940,
            0.998,
            0.020,
            0.001,
            True,
            False,
            0,
            350.0,
            45.0,
            now + 600.0,
            t0,
        )
        self.assertEqual(act, "BURIED", msg)
        self.assertIn("10s", msg)

        # SP2 $0.999 exit cooldown escalates 600 -> 1200 -> 2400 -> 3600
        h_sp2 = types.SimpleNamespace()
        cds_sp2 = [
            record_sll_exit_cooldown(
                h_sp2,
                f"SP2_{i}",
                True,
                False,
                False,
                0,
                now + i * 60.0,
                market_id="7480969",
                buried_reason="outbid at $0.9990 (posted $0.9920) >= 10s",
                ask_depth_usd=50.0,
                sleeve_src="SP2_NBA_ENDGAME_LOCK",
            )
            for i in range(4)
        ]
        self.assertEqual(cds_sp2, [600.0, 1200.0, 2400.0, 3600.0])

    def test_04_stale_d1_rest_cache_and_superseded_books_blocked(self) -> None:
        ok_ws, _ = is_detector_book_fresh_for_live_d1(
            {"detector_l1": {"leg_a": {"src": "WS", "ws_live": True, "age_ms": 20.0}, "leg_b": {"src": "REST_CACHE", "age_ms": 400.0}}}
        )
        self.assertTrue(ok_ws)

        ok_stale, rsn_stale = is_detector_book_fresh_for_live_d1(
            {"detector_l1": {"leg_a": {"src": "WS", "ws_live": True, "age_ms": 20.0}, "leg_b": {"src": "REST_CACHE", "age_ms": 5200.0}}}
        )
        self.assertFalse(ok_stale)
        self.assertIn("STALE_DETECTOR_REST_CACHE", rsn_stale)

        ok_sup, rsn_sup = is_detector_book_fresh_for_live_d1(
            {"detector_l1": {"leg_a": {"src": "SUPERSEDED_SINCE_DETECT", "age_ms": 15.0}, "leg_b": {"src": "WS", "ws_live": True}}}
        )
        self.assertFalse(ok_sup)
        self.assertIn("STALE_DETECTOR_BOOK_SUPERSEDED", rsn_sup)

        ok_unk, _ = is_detector_book_fresh_for_live_d1(
            {"detector_l1": {"leg_a": {"src": "UNKNOWN"}, "leg_b": {"src": "UNKNOWN"}}}
        )
        self.assertTrue(ok_unk)

    def test_05_gamma_order_version_v3_indexed_by_market_and_token_above_2000(self) -> None:
        dm = Alpha124ShadowDaemon(single_scan=True)
        # Seed 2500 markets (exceeding old 2000 cap) + our target B2 market 7525270
        evts = [
            {
                "markets": [
                    {
                        "id": str(7000000 + i),
                        "version": "v2",
                        "positionIds": [f"tok_{i}_y", f"tok_{i}_n"],
                    }
                    for i in range(2500)
                ]
            },
            {
                "markets": [
                    {
                        "id": "7525270",
                        "version": "v2",
                        "positionIds": ["861604366349930526861525328313888455680399038985994621745681367156182220800", "861604366349930526861525328313888455680399038985994621745681367156182220801"],
                    }
                ]
            },
        ]
        dm._record_gamma_order_versions(evts)
        self.assertEqual(dm._market_order_version_by_id.get("7000000"), 3)
        self.assertEqual(dm._market_order_version_by_id.get("7525270"), 3)
        self.assertEqual(
            dm._token_order_version_by_id.get("861604366349930526861525328313888455680399038985994621745681367156182220801"),
            3,
        )
        # Token-only enrichment fallback when market_id isn't in map
        enr = dm._enrich_single_leg_book_meta(
            {"asset_id": "861604366349930526861525328313888455680399038985994621745681367156182220801", "asks": []},
            market_id="unmapped_mid",
            fee_rate=0.0,
            close_ts=1_800_003_600.0,
            now_ts=1_800_000_000.0,
        )
        self.assertEqual(enr["_s2_meta"]["order_version"], 3)
        self.assertEqual(enr["_s2_meta"]["leg_a_order_version"], 3)

    def test_06_systemd_cpu_quotas_synced(self) -> None:
        a124_file = (PROJECT_ROOT / "systemd/polymarket-alpha124-shadow.service.d/90-v50-tuning.conf").read_text(encoding="utf-8")
        self.assertIn("CPUQuota=40%", a124_file)
        self.assertIn("CPUQuota=40%", dep.USER_SYSTEMD_TUNING_DROPINS["polymarket-alpha124-shadow.service"])
        self.assertIn("CPUQuota=38%", (PROJECT_ROOT / "systemd/polymarket-barbell-shadow-arena.service").read_text(encoding="utf-8"))
        self.assertIn("CPUQuota=15%", (PROJECT_ROOT / "systemd/polymarket-directional-alpha-shadow.service").read_text(encoding="utf-8"))

    def test_07_nr2_convert_fok_buy_precision_quantization(self) -> None:
        from src.polymarket_research.riskless_machine_gun_engine import (
            execute_negrisk_subset_convert_arb_impl,
            quantize_negrisk_convert_fok_buy_legs,
        )

        # Case 1: Sub-cent 0.001 ticks (0.995 + 0.002 = 0.997) on sh=17 -> aligns down to 10 sh
        # so every leg's makerAmount (size * price) has <= 2 decimals (eliminates live HTTP 400!)
        legs_sub = [
            {"token_id": "no_0", "market_id": "m0", "condition_id": "c0", "question_index": 0, "label": "NO_0", "px": 0.995, "fee_rate": 0.0, "fee_exponent": 1.0, "fee_ps": 0.0, "share_haircut": 0.0, "gross_shares_req": 17.0},
            {"token_id": "no_1", "market_id": "m1", "condition_id": "c1", "question_index": 1, "label": "NO_1", "px": 0.002, "fee_rate": 0.0, "fee_exponent": 1.0, "fee_ps": 0.0, "share_haircut": 0.0, "gross_shares_req": 17.0},
        ]
        sh_q, q_legs, w_cost, q_err = quantize_negrisk_convert_fok_buy_legs(legs_sub, 17.0, 0.998)
        self.assertIsNone(q_err)
        self.assertEqual(sh_q, 10.0)
        self.assertAlmostEqual(w_cost, 0.997, places=6)
        for lg in q_legs:
            sc = int(round(lg["gross_shares_req"] * 100.0))
            p1e4 = int(round(lg["px"] * 10000.0))
            self.assertEqual((sc * p1e4) % 10000, 0, lg)

        # Case 2: Small lot sh=7 with odd 0.001 tick (0.487 + 0.495 = 0.982, cap=0.990):
        # Picks minimal extra cost (+0.002 -> 0.488 + 0.496 = 0.984) at sh=5 so 5*0.488=2.44 & 5*0.496=2.48 (<=2 dec!)
        legs_small = [
            {"token_id": "no_0", "market_id": "m0", "condition_id": "c0", "question_index": 0, "label": "NO_0", "px": 0.487, "fee_rate": 0.0, "fee_exponent": 1.0, "fee_ps": 0.0, "share_haircut": 0.0, "gross_shares_req": 7.0},
            {"token_id": "no_1", "market_id": "m1", "condition_id": "c1", "question_index": 1, "label": "NO_1", "px": 0.495, "fee_rate": 0.0, "fee_exponent": 1.0, "fee_ps": 0.0, "share_haircut": 0.0, "gross_shares_req": 7.0},
        ]
        sh_s, s_legs, s_cost, s_err = quantize_negrisk_convert_fok_buy_legs(legs_small, 7.0, 0.990)
        self.assertIsNone(s_err)
        self.assertEqual(sh_s, 5.0)
        self.assertAlmostEqual(s_cost, 0.984, places=6)
        for lg in s_legs:
            sc = int(round(lg["gross_shares_req"] * 100.0))
            p1e4 = int(round(lg["px"] * 10000.0))
            self.assertEqual((sc * p1e4) % 10000, 0, lg)

        # Case 3: Tight cap that cannot fit any 2-dec alignment fails cleanly BEFORE posting
        sh_f, _, _, err_f = quantize_negrisk_convert_fok_buy_legs(legs_small, 7.0, 0.9825)
        self.assertIsNone(sh_f)
        self.assertIn("NR_CONVERT_PRECISION_QUANTIZATION_UNFEASIBLE", str(err_f))

        # Case 4: End-to-end dry_run execution aligns shares cleanly to 10.0 on 0.995/0.002 ticks
        fake_ex = types.SimpleNamespace(
            dry_run=True,
            quantize_order_price=lambda px, tok, rounding=None: round(float(px), 4),
            attempt_negrisk_convert_positions=lambda nrm_id, q_idx, sh: {"success": True, "tx_hash": "0xmock"},
        )
        res_dry = execute_negrisk_subset_convert_arb_impl(
            fake_ex,
            convert_id="NRCONV_PRECISION_TEST",
            neg_risk_market_id="0xnr",
            no_legs=[
                {"token_id": "no_0", "market_id": "m0", "condition_id": "c0", "question_index": 0, "limit_price": 0.995, "fee_rate": 0.0},
                {"token_id": "no_1", "market_id": "m1", "condition_id": "c1", "question_index": 1, "limit_price": 0.002, "fee_rate": 0.0},
            ],
            shares=17.0,
            max_no_cost_per_share=0.998,
        )
        self.assertTrue(res_dry.get("success"), res_dry)
        self.assertEqual(res_dry.get("shares"), 10.0)

    def test_08_subcent_15_to_20_deadzone_and_negrisk_2leg_freshness_gate(self) -> None:
        # 1. Sub-cent L1 bid of $17.84 (18 sh @ $0.991) without explicit tick unlocks 0.001 instead of dead-zone veto
        bk_1784 = {"bids": [{"price": "0.991", "size": "18"}], "asks": [{"price": "0.999", "size": "50"}]}
        bk_opp = {"bids": [{"price": "0.005", "size": "100"}], "asks": []}
        cand_sp2 = {"sleeve_source": "SP2_NBA_ENDGAME_LOCK", "p_model": 0.999, "min_maker_edge": 0.005}
        veto, _, px_out, sh_out, tk_out = eval_sll_fresh_book_and_peg(
            bk_1784, bk_opp, cand_sp2, 0.990, 0.900, 0.994, 0.050, 11.5, 0.01, True, True, False, False, 0, 350.0
        )
        self.assertIsNone(veto)
        self.assertAlmostEqual(tk_out, 0.001, places=4)
        self.assertAlmostEqual(px_out, 0.992, places=4)
        self.assertGreaterEqual(sh_out, 5)

        # 2. When ceil_f (0.990) < max_rb (0.994), BOND1_OUTBID_ABOVE_CAP logs the true effective cap 0.9900 (not 0.9940)
        cand_995 = {"sleeve_source": "SP2_NBA_ENDGAME_LOCK", "p_model": 0.995, "min_maker_edge": 0.005}
        veto_c, _, _, _, _ = eval_sll_fresh_book_and_peg(
            bk_1784, bk_opp, cand_995, 0.990, 0.900, 0.994, 0.050, 11.5, 0.001, True, True, False, False, 0, 350.0
        )
        self.assertIsNotNone(veto_c)
        self.assertIn("BOND1_OUTBID_ABOVE_CAP:0.9910>0.9900", str(veto_c))


if __name__ == "__main__":
    unittest.main()
