#!/usr/bin/env python3
"""
PCL-176 Regression Suite: SP2 Zero-Breach Foul-Boosted NBA Q4 Ceiling & 2-Tick Non-Wall FIFO Queue-Hold
(`COLAB_B1_SP2_QUEUE_HOLD_V1` / `colab/07_sp2_endgame_physics_and_bucket1_fill_unlock.ipynb`).

Verifies:
  1. Discrete 3-point-possession floor (`sp2_min_safe_lead_pts`) eliminates all `< 3`-possession
     NBA Q4 comeback breach states (`+4 @ 10.7s`, `+7 @ 15s`, `+6 @ 41.3s`, `+8 @ 40s`, `+9 @ 55s`,
     `+10 @ 85s`, `+11 @ 115s`, `+13 @ 175s`) even under `min_p_lock = 0.965`, while admitting all
     7 `0`-breach table tiers (`0/331` holdout breaches across `22` games).
  2. Downstream `emit_single_leg_maker_lock_cand_impl`, `eval_sll_fresh_book_and_peg`, and
     `compute_ws_precheck_effective_max_bid_px` unlock `$0.995` (`<=180s/+14`) and `$0.996`
     (`<=120s..15s/+12..+8`) initial maker ceilings without clamping back to `$0.992`/`$0.994`.
  3. `eval_sll_live_book_poll` holds `SP2` resting FIFO bids across `1-2` sub-cent tick (`$0.001-$0.002`)
     non-wall outbids up to `sp2_hysteresis_hold_ceiling_px` (`$0.997`/`$0.998` < `$0.9985`) for `>= 90s`
     instead of canceling after `10s`, and skips cancel/repeg churn on `<= $25` micro-scalper step-aheads.
  4. Fail-closed fast release (`10s` `"BURIED"` or `"ADVERSE"`) remains 100% intact on `$0.999` walls,
     `>= 3`-tick jumps (`> $0.002`), coarse `0.01`-tick books, `p_model < 0.994`, and `disputed` markets.
  5. `colab/09_historical_time_machine_sports_and_options_smile.ipynb` `TICKER_MAP` excludes unscaled
     commodity/index ETF unit-basis mismatches (`wti`/`crude oil` -> `USO`, `gold` -> `GLD`, `s&p 500` -> `SPY`).
  6. Manifest, QA gate, full bundle, pure LF (`0` CRLF), byte-identical `POLICY_CHANGE_LEDGER.md` mirror,
     `0/16` protected files touched, and `PermissionGate.inspect_candidate_diff == (True, [])`.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
import time
import types
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402,F401

from scripts.bundle_polymarket_full_codebase import HARVESTER_TEST_MODULES as FULL_BUNDLE_MODULES  # noqa: E402
from scripts.deploy_polymarket_live import DEPLOY_MANIFEST, LOCAL_DEPLOYED_MODELS_QA_GATE  # noqa: E402
from src.paa_os.permissions import PermissionGate  # noqa: E402
from src.polymarket_research.riskless_protocol_v2_expansion import (  # noqa: E402
    compute_ws_precheck_effective_max_bid_px,
    emit_single_leg_maker_lock_cand_impl,
    eval_sll_fresh_book_and_peg,
    eval_sll_live_book_poll,
    evaluate_sp2_two_tick_hysteresis_hold,
    resolve_sp2_hysteresis_hold_ceiling_px,
)
from src.polymarket_research.tradfi_sports_zero_fee_engine import NbaGameSpec, NbaOutcomeLeg  # noqa: E402
from src.polymarket_research.uma_nba_endgame_engine import (  # noqa: E402
    SP2_NBA_Q4_FOUL_BOOSTED_CEILING_TABLE,
    LiveNbaGameState,
    LiveSportGameState,
    evaluate_multisport_endgame_locks,
    evaluate_nba_endgame_locks,
    evaluate_single_sport_game_endgame_prob,
    resolve_sp2_nba_q4_foul_boosted_ceiling_tier,
    sp2_min_safe_lead_pts,
)

TEST_REL = "tests/test_pcl176_sp2_endgame_ceiling_and_queue_hold.py"


class TestPCL176Sp2EndgameCeilingAndQueueHold(unittest.TestCase):
    def setUp(self) -> None:
        self.now_ts = 1_797_270_000.0
        self.spec = NbaGameSpec(
            event_id="ev_lal_uta",
            slug="nba-uta-lal-2026-12-10",
            title="Jazz vs. Lakers",
            team_a="Jazz",
            team_b="Lakers",
            tipoff_ts=self.now_ts - 7200.0,
            settle_est_ts=self.now_ts + 1800.0,
            margin_legs=[
                NbaOutcomeLeg("m_ml", "0xcond_ml", "moneyline", "tok_uta", "tok_lal", 0, "YES", "Jazz ML", "GT", 0.0),
                NbaOutcomeLeg("m_ml", "0xcond_ml", "moneyline", "tok_lal", "tok_uta", 1, "NO", "Lakers ML", "LT", 0.0),
            ],
            total_legs=[],
        )

    def test_01_discrete_3pt_possession_floor_eliminates_utah_lal_breach_states(self) -> None:
        self.assertEqual(len(SP2_NBA_Q4_FOUL_BOOSTED_CEILING_TABLE), 7)
        # Exact breach & sub-floor states (including 2026-12-10 UTAH @ LAL +4 @ 10.7s and +6 @ 41.3s)
        unsafe_states = [
            (10.7, 4),
            (15.0, 7),
            (29.5, 7),
            (41.3, 6),
            (44.0, 8),
            (58.0, 9),
            (88.0, 10),
            (118.0, 11),
            (175.0, 13),
        ]
        for sec_left, lead in unsafe_states:
            self.assertLess(lead, sp2_min_safe_lead_pts(sec_left))
            self.assertIsNone(resolve_sp2_nba_q4_foul_boosted_ceiling_tier(float(lead), sec_left))
            g_nba = LiveNbaGameState("g1", self.now_ts - 7200.0, "in", False, 4, sec_left, "Lakers", "LAL", 100, "Jazz", "UTA", 100 + lead)
            self.assertEqual(evaluate_nba_endgame_locks(self.spec, g_nba, 100 + lead, 100, min_p_lock=0.965), [])
            g_ms = LiveSportGameState(
                "NBA", "g1", "Los Angeles Lakers", "Utah Jazz", "LAL", "UTA",
                ("lakers", "los angeles lakers"), ("jazz", "utah jazz"),
                100, 100 + lead, 4, sec_left, "in", False, False, self.now_ts,
            )
            self.assertIsNone(evaluate_single_sport_game_endgame_prob(g_ms, min_p_lock=0.965))

        # Exact 7-row 0-breach qualifying states
        safe_states = [
            (15.0, 8, 0.996, 0.998),
            (30.0, 8, 0.996, 0.998),
            (45.0, 9, 0.996, 0.998),
            (60.0, 10, 0.996, 0.998),
            (90.0, 11, 0.996, 0.998),
            (120.0, 12, 0.996, 0.998),
            (180.0, 14, 0.995, 0.997),
        ]
        for sec_left, lead, exp_init_cap, exp_hyst_cap in safe_states:
            g_nba = LiveNbaGameState("g1", self.now_ts - 7200.0, "in", False, 4, sec_left, "Lakers", "LAL", 100, "Jazz", "UTA", 100 + lead)
            locks = evaluate_nba_endgame_locks(self.spec, g_nba, 100 + lead, 100, min_p_lock=0.993)
            self.assertEqual(len(locks), 1, f"Expected lock at {sec_left}s +{lead}")
            row = locks[0]
            self.assertTrue(row["sp2_q4_zero_breach_verified"])
            self.assertLessEqual(row["p_lock"], 0.997)
            self.assertGreaterEqual(row["p_win_foul_boosted"], 0.9992)
            self.assertAlmostEqual(row["sp2_max_initial_bid_px"], exp_init_cap, places=4)
            self.assertAlmostEqual(row["sp2_hysteresis_hold_ceiling_px"], exp_hyst_cap, places=4)

            g_ms = LiveSportGameState(
                "NBA", "g1", "Los Angeles Lakers", "Utah Jazz", "LAL", "UTA",
                ("lakers", "los angeles lakers"), ("jazz", "utah jazz"),
                100, 100 + lead, 4, sec_left, "in", False, False, self.now_ts,
            )
            mkt = {
                "id": "m_ml",
                "conditionId": "0xcond_ml",
                "slug": "nba-uta-lal-2026-12-10",
                "question": "Jazz vs. Lakers",
                "sportsMarketType": "moneyline",
                "outcomes": '["Jazz", "Lakers"]',
                "clobTokenIds": '["tok_uta_12345678", "tok_lal_87654321"]',
                "closed": False,
                "archived": False,
                "acceptingOrders": True,
                "events": [{"id": "ev_lal_uta", "slug": "nba-uta-lal-2026-12-10", "seriesSlug": "nba-2026", "tags": [{"slug": "nba"}]}],
            }
            ms_cands = evaluate_multisport_endgame_locks([mkt], [g_ms], now_ts=self.now_ts, min_p_lock=0.993)
            self.assertEqual(len(ms_cands), 1)
            self.assertTrue(ms_cands[0]["sp2_q4_zero_breach_verified"])
            self.assertAlmostEqual(ms_cands[0]["sp2_max_initial_bid_px"], exp_init_cap, places=4)
            self.assertAlmostEqual(ms_cands[0]["sp2_hysteresis_hold_ceiling_px"], exp_hyst_cap, places=4)

    def test_02_downstream_emitter_peg_and_ws_precheck_unlock_0995_0996_without_0992_clamp(self) -> None:
        import tempfile

        with tempfile.TemporaryDirectory() as td:
            cand_f = Path(td) / "cands.jsonl"
            state_f = Path(td) / "state.json"
            dm = types.SimpleNamespace(
                single_scan=True,
                _last_d1_live_emit_ts={},
                _token_tick_sizes={"tok_uta": 0.001},
                _authoritative_tick_sizes={"tok_uta": 0.001},
            )
            bk_win = {
                "bids": [{"price": "0.995", "size": "25"}],
                "asks": [{"price": "0.999", "size": "40"}],
                "minimum_tick_size": "0.001",
                "_s2_meta": {
                    "sport": "NBA",
                    "sport_tag": "NBA",
                    "clinch_mode": "LIVE_Q4_ENDGAME_LOCK",
                    "sp2_q4_zero_breach_verified": True,
                    "p_win_foul_boosted": 0.99979,
                    "sp2_max_initial_bid_px": 0.996,
                    "sp2_hysteresis_hold_ceiling_px": 0.998,
                    "sp2_hysteresis_hold_ticks": 2,
                },
            }
            bk_opp = {"bids": [{"price": "0.002", "size": "50"}], "asks": [{"price": "0.006", "size": "50"}]}
            ok = emit_single_leg_maker_lock_cand_impl(
                dm,
                sleeve_source="SP2_NBA_ENDGAME_LOCK",
                asset="NBA",
                dedupe_key="SP2_Q4_ZB_1",
                pair_dedupe_key="SP2_Q4_ZB_PAIR_1",
                token_id="tok_uta",
                opp_token_id="tok_lal",
                market_id="7888001",
                condition_id="0xcond_ml",
                side_label="YES",
                display_label="NBA P4 80s Jazz 112-100 Lakers Jazz ML",
                bk_win=bk_win,
                bk_opp=bk_opp,
                neg_risk=False,
                close_ts=self.now_ts + 900.0,
                now_ts=self.now_ts,
                min_resting_bid=0.900,
                max_resting_bid=0.996,
                min_maker_edge=0.001,
                max_opp_bid=0.025,
                hold_to_maturity=True,
                p_model=0.997,
                target_bid_px=None,
                maker_rebate_ps=0.0,
                extract_best_bid_fn=lambda bids: (0.995, 24.875) if bids and float(bids[0]["price"]) > 0.5 else (0.002, 0.1),
                cand_file=cand_f,
                default_cand_path=Path(td) / "default_cands.jsonl",
                state_file=state_f,
                default_state_path=state_f,
                event_id="ev_lal_uta",
            )
            self.assertTrue(ok)
            emitted = json.loads(cand_f.read_text(encoding="utf-8").strip())
            self.assertAlmostEqual(emitted["anchor_bid_px"], 0.996, places=4)
            self.assertTrue(emitted["sp2_q4_zero_breach_verified"])
            self.assertAlmostEqual(emitted["sp2_hysteresis_hold_ceiling_px"], 0.998, places=4)

            veto, _, peg_px, sh, _ = eval_sll_fresh_book_and_peg(
                bk_win, bk_opp, dict(emitted), 0.996, 0.900, 0.996, 0.025, 11.5,
                0.001, True, True, False, False, 0, 350.0,
            )
            self.assertIsNone(veto)
            self.assertAlmostEqual(peg_px, 0.996, places=4)
            self.assertGreaterEqual(sh, 5)

            ws_cap = compute_ws_precheck_effective_max_bid_px(emitted, "SP2_NBA_ENDGAME_LOCK", {}, self.now_ts)
            self.assertAlmostEqual(ws_cap, 0.996, places=4)

    def test_03_sp2_two_tick_non_wall_hysteresis_holds_fifo_instead_of_10s_cancel(self) -> None:
        cand = {
            "sleeve_source": "SP2_NBA_ENDGAME_LOCK",
            "clinch_mode": "LIVE_Q4_ENDGAME_LOCK",
            "p_model": 0.997,
            "min_maker_edge": 0.001,
            "sp2_q4_zero_breach_verified": True,
            "p_win_foul_boosted": 0.99979,
            "sp2_max_initial_bid_px": 0.996,
            "sp2_hysteresis_hold_ceiling_px": 0.998,
        }
        self.assertAlmostEqual(resolve_sp2_hysteresis_hold_ceiling_px(cand), 0.998, places=4)

        # Case A: Resting at $0.996 ceiling, outbid by 2 ticks at $0.998 (< $0.9985 non-wall) for 45s -> MUST HOLD ("OK"), NOT 10s BURIED!
        bk_opp = {"bids": [{"price": "0.001", "size": "50"}], "asks": []}
        bk_win_998 = {"bids": [{"price": "0.998", "size": "60"}, {"price": "0.996", "size": "12"}], "asks": [{"price": "0.999", "size": "30"}], "minimum_tick_size": "0.001"}
        buried_t0 = time.monotonic() - 45.0
        live_exp_ts = time.time() + 600.0
        act, rp_px, bur_out, msg = eval_sll_live_book_poll(
            bk_opp, bk_win_998, cand, 0.996, 0.900, 0.996, 0.025, 0.001,
            True, False, 0, 350.0, 45.0, live_exp_ts, buried_t0,
        )
        self.assertEqual(act, "OK", f"2-tick non-wall outbid should hold >=90s, got {act}: {msg}")
        self.assertIsNone(rp_px)
        self.assertIsNotNone(bur_out)
        self.assertTrue(cand["_sp2_hysteresis_hold_active"])

        # Case B: Resting at $0.994 below $0.996 ceiling, tiny $15 transient scalper steps 1 tick to $0.995 -> HOLD FIFO (no repeg churn!)
        cand_micro = dict(cand)
        bk_win_micro = {"bids": [{"price": "0.995", "size": "15"}, {"price": "0.994", "size": "12"}], "asks": [{"price": "0.998", "size": "30"}], "minimum_tick_size": "0.001"}
        act_m, rp_m, _, msg_m = eval_sll_live_book_poll(
            bk_opp, bk_win_micro, cand_micro, 0.994, 0.900, 0.996, 0.025, 0.001,
            True, False, 0, 350.0, 45.0, live_exp_ts, None,
        )
        self.assertEqual(act_m, "OK", msg_m)
        self.assertIsNone(rp_m)
        self.assertTrue(cand_micro["_sp2_hysteresis_hold_active"])

        # Case C: Larger $60 institutional queue (> $25) at $0.995 while we have headroom up to $0.996 -> REPEGs cleanly to $0.996!
        cand_step = dict(cand)
        bk_win_big = {"bids": [{"price": "0.995", "size": "65"}, {"price": "0.994", "size": "12"}], "asks": [{"price": "0.998", "size": "30"}], "minimum_tick_size": "0.001"}
        act_s, rp_s, _, _ = eval_sll_live_book_poll(
            bk_opp, bk_win_big, cand_step, 0.994, 0.900, 0.996, 0.025, 0.001,
            True, False, 0, 350.0, 45.0, live_exp_ts, None,
        )
        self.assertEqual(act_s, "REPEG")
        self.assertAlmostEqual(rp_s, 0.996, places=4)

    def test_04_sp2_hysteresis_fail_closed_on_0999_wall_3tick_jump_coarse_01_and_dispute(self) -> None:
        cand = {
            "sleeve_source": "SP2_NBA_ENDGAME_LOCK",
            "p_model": 0.997,
            "min_maker_edge": 0.001,
            "sp2_q4_zero_breach_verified": True,
            "p_win_foul_boosted": 0.9999,
            "sp2_hysteresis_hold_ceiling_px": 0.998,
        }
        bk_opp = {"bids": [{"price": "0.001", "size": "50"}], "asks": []}

        # 1. $0.999 wall (even though only 2 ticks above $0.997!) -> rejected by < 0.9985 wall guard, releases in 10s!
        ok_w, _ = evaluate_sp2_two_tick_hysteresis_hold(
            cand, posted_px=0.997, win_b_live=0.999, tick_size=0.001, above_queue_usd=50.0, queue_cap_usd=350.0
        )
        self.assertFalse(ok_w)
        act_w, _, _, msg_w = eval_sll_live_book_poll(
            bk_opp,
            {"bids": [{"price": "0.999", "size": "200"}], "asks": [], "minimum_tick_size": "0.001"},
            dict(cand),
            0.996, 0.900, 0.996, 0.025, 0.001, True, False, 0, 350.0, 45.0, self.now_ts + 600.0, time.monotonic() - 12.0,
        )
        self.assertEqual(act_w, "BURIED")
        self.assertIn("10s", msg_w)

        # 2. 3-tick jump ($0.994 -> $0.997 = $0.003 > $0.002) above $0.996 ceiling -> releases in 10s!
        ok_3t, _ = evaluate_sp2_two_tick_hysteresis_hold(
            cand, posted_px=0.994, win_b_live=0.997, tick_size=0.001, above_queue_usd=50.0, queue_cap_usd=350.0
        )
        self.assertFalse(ok_3t)

        # 3. Coarse 0.01 tick grid -> False
        ok_01, _ = evaluate_sp2_two_tick_hysteresis_hold(
            cand, posted_px=0.98, win_b_live=0.99, tick_size=0.01, above_queue_usd=10.0, queue_cap_usd=350.0
        )
        self.assertFalse(ok_01)

        # 4. Lower-confidence p_model < 0.994 -> ceiling == 0.0 -> False
        low_p_cand = {"sleeve_source": "SP2_NBA_ENDGAME_LOCK", "p_model": 0.985, "min_maker_edge": 0.015}
        self.assertEqual(resolve_sp2_hysteresis_hold_ceiling_px(low_p_cand), 0.0)

        # 5. Disputed UMA status -> immediate ADVERSE cancel
        disp_cand = {**cand, "umaResolutionStatus": "disputed"}
        self.assertEqual(resolve_sp2_hysteresis_hold_ceiling_px(disp_cand), 0.0)
        act_d, _, _, _ = eval_sll_live_book_poll(
            bk_opp,
            {"bids": [{"price": "0.997", "size": "15"}], "asks": [{"price": "0.999", "size": "20"}]},
            disp_cand,
            0.996, 0.900, 0.996, 0.025, 0.001, True, False, 0, 350.0, 45.0, self.now_ts + 600.0, None,
        )
        self.assertEqual(act_d, "ADVERSE")

    def test_05_colab_nb09_ticker_map_excludes_etf_futures_unit_basis_mismatch(self) -> None:
        nb09 = json.loads((REPO_ROOT / "colab" / "09_historical_time_machine_sports_and_options_smile.ipynb").read_text(encoding="utf-8"))
        src = "\n".join("".join(c.get("source") or []) for c in nb09.get("cells") or [] if c.get("cell_type") == "code")
        for bad_pair in ('"wti": "USO"', '"crude oil": "USO"', '"gold": "GLD"', '"s&p 500": "SPY"'):
            self.assertNotIn(bad_pair, src, f"ETF-vs-futures/index unit basis mismatch still present in NB09: {bad_pair}")

    def test_06_manifest_lf_ledger_parity_and_zero_trust_permission_gate(self) -> None:
        self.assertIn(TEST_REL, DEPLOY_MANIFEST)
        self.assertIn(TEST_REL, LOCAL_DEPLOYED_MODELS_QA_GATE)
        self.assertTrue(any(rel == TEST_REL for rel, _ in FULL_BUNDLE_MODULES))

        ledger_root = (REPO_ROOT / "POLICY_CHANGE_LEDGER.md").read_bytes()
        ledger_mirror = (REPO_ROOT / "ops" / "autonomy" / "POLICY_CHANGE_LEDGER.md").read_bytes()
        self.assertEqual(ledger_root, ledger_mirror, "POLICY_CHANGE_LEDGER.md mirror byte drift detected!")
        self.assertIn(b"PCL-176", ledger_root)

        touched = [
            "src/polymarket_research/uma_nba_endgame_engine.py",
            "src/polymarket_research/alpha_124_shadow_daemon.py",
            "src/polymarket_research/riskless_protocol_v2_expansion.py",
            "src/polymarket_research/polymarket_live_harvester.py",
            "scripts/deploy_polymarket_live.py",
            "scripts/bundle_polymarket_full_codebase.py",
            "POLICY_CHANGE_LEDGER.md",
            "ops/autonomy/POLICY_CHANGE_LEDGER.md",
            "colab/09_historical_time_machine_sports_and_options_smile.ipynb",
            TEST_REL,
        ]
        diff_lines = []
        for rel in touched:
            raw = (REPO_ROOT / rel).read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF violation in {rel}")
            if rel.endswith(".py"):
                for ln in raw.decode("utf-8").splitlines():
                    diff_lines.append("+" + ln)

        pg = PermissionGate()
        ok, violations = pg.inspect_candidate_diff(touched, "\n".join(diff_lines))
        self.assertTrue(ok, f"PermissionGate rejected PCL-176 diff: {violations}")
        self.assertEqual(violations, [])


if __name__ == "__main__":
    unittest.main()
