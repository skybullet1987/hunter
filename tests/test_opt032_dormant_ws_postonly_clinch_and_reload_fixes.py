"""Regression & adversarial tests for OPT-032 / PCL-061:
1. Continuous 24/7 0ms dormant WS hydration across the 60-minute full-throttle-sweep cadence (`5400s` TTL).
2. Exact 1-to-1 leg alignment, `condition_id`, and `side` parsing in `two_leg_box_specs` (including word-boundary safety).
3. Post-only 0%-maker-fee fast-clinch parity (`$0.998`) on fee-enabled sports clinches without mislabeling `is_zero_fee`.
4. Hot-reload `GOVERNANCE_CAP:BOND1_MAX_BID` post-expiry protection & preservation of genuine cap tightening.
5. `FRESH_BOOK_WALK_REJECT:MIN_SHARES` retry cooldown preventing B2 dust-headroom REST churn.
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
from unittest.mock import MagicMock, patch

_REPO_ROOT = str(Path(__file__).resolve().parents[1])
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)
import tests  # noqa: F401  # installs stdlib shims when running on LibreOffice Python


class TestOpt032DormantWsPostonlyClinchAndReloadFixes(unittest.TestCase):
    def test_governance_config_loads_5400s_dormant_rescan_age(self) -> None:
        from src.polymarket_research.holistic_strategy_governance import (
            DEFAULT_HOLISTIC_CONFIG,
            _deep_merge_validated,
        )

        self.assertEqual(
            float(DEFAULT_HOLISTIC_CONFIG["riskless_boxes"]["dormant_fast_rescan_max_age_sec"]),
            5400.0,
        )
        cfg_path = Path(__file__).resolve().parents[1] / "config" / "polymarket_strategy_and_risk.json"
        raw = json.loads(cfg_path.read_text(encoding="utf-8"))
        merged = _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, raw)
        self.assertEqual(float(merged["riskless_boxes"]["dormant_fast_rescan_max_age_sec"]), 5400.0)

        bad = json.loads(cfg_path.read_text(encoding="utf-8"))
        bad["riskless_boxes"]["dormant_fast_rescan_max_age_sec"] = 60.0
        with self.assertRaises(ValueError):
            _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, bad)

    def test_dormant_ws_hydration_survives_50min_hourly_sweep_gap(self) -> None:
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            desired_market_ws_tokens_impl,
            hydrate_dormant_ws_near_arb_pairs_impl,
        )

        now_ts = time.time()
        exported_50m_ago = now_ts - 3000.0  # 50 min old (between 30m old cutoff and 60m timer)
        payload = {
            "updated_at_unix": exported_50m_ago,
            "exported_at_ts": exported_50m_ago,
            "max_gap_bps": 75.0,
            "token_count": 2,
            "token_ids": ["tok_yes_1", "tok_no_1"],
            "pair_spec_count": 1,
            "pair_specs": [
                {
                    "market_id": "900001",
                    "condition_id": "0x" + "ab" * 32,
                    "event_id": "evt_1",
                    "yes_token_id": "tok_yes_1",
                    "no_token_id": "tok_no_1",
                    "fee_rate": 0.0,
                    "fee_exponent": 1.0,
                    "expiry_ts": now_ts + 86400.0,
                }
            ],
            "negrisk_spec_count": 1,
            "negrisk_specs": [
                {
                    "candidate_id": "NR_1",
                    "event_id": "evt_nr",
                    "market_ids": ["900010", "900011"],
                    "token_ids": ["tok_nr_a", "tok_nr_b"],
                    "expiry_ts": now_ts + 86400.0,
                }
            ],
            "two_leg_box_spec_count": 1,
            "two_leg_box_specs": [
                {
                    "candidate_id": "WS2L_1",
                    "sleeve_source": "CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX",
                    "market_ids": ["900020", "900021"],
                    "condition_ids": ["0x" + "11" * 32, "0x" + "22" * 32],
                    "token_ids": ["tok_2l_a", "tok_2l_b"],
                    "sides": ["NO", "YES"],
                    "expiry_ts": now_ts + 86400.0,
                }
            ],
        }
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "dormant_fast_rescan_tokens.json"
            p.write_text(json.dumps(payload), encoding="utf-8")
            hv = SimpleNamespace(
                active_positions={},
                pending_entry_intents={},
                dry_run=True,
                dormant_fast_rescan_path=p,
            )
            added = hydrate_dormant_ws_near_arb_pairs_impl(hv, rb_gov={}, now_ts=now_ts, path=p)
            self.assertEqual(added, 1)
            self.assertIn("tok_yes_1", hv._c1_pair_by_tok)
            self.assertIn("tok_nr_a", hv._nr_ws_watch_tokens)
            self.assertGreaterEqual(hv._nr_ws_watch_tokens["tok_nr_a"] - now_ts, 1790.0)
            self.assertIn("tok_2l_a", hv._two_leg_box_ws_by_tok)

            toks = desired_market_ws_tokens_impl(hv, now_ts=now_ts)
            self.assertIn("tok_yes_1", toks)
            self.assertIn("tok_nr_a", toks)

            # P1-4 adversarial check: 760 expired tokens in _nr_ws_watch_tokens MUST be pruned, never deadlocking new tokens!
            hv_full = SimpleNamespace(
                active_positions={},
                pending_entry_intents={},
                dry_run=True,
                dormant_fast_rescan_path=p,
                _nr_ws_watch_tokens={f"old_nr_{i}": now_ts - 60.0 for i in range(760)},
            )
            hydrate_dormant_ws_near_arb_pairs_impl(hv_full, rb_gov={}, now_ts=now_ts, path=p)
            self.assertIn("tok_nr_a", hv_full._nr_ws_watch_tokens)
            self.assertNotIn("old_nr_0", hv_full._nr_ws_watch_tokens)
            self.assertLessEqual(len(hv_full._nr_ws_watch_tokens), 760)

            # Files older than 5400s (90 min) still fail closed as stale.
            hv_stale = SimpleNamespace(
                active_positions={},
                pending_entry_intents={},
                dry_run=True,
                dormant_fast_rescan_path=p,
            )
            added_stale = hydrate_dormant_ws_near_arb_pairs_impl(hv_stale, rb_gov={}, now_ts=exported_50m_ago + 5500.0, path=p)
            self.assertEqual(added_stale, 0)

    def test_two_leg_box_specs_aligns_legs_condition_ids_and_word_boundary_sides(self) -> None:
        from src.polymarket_research.full_throttle_pipeline import (
            DormantOpportunityEntry,
            DormantOpportunityStore,
        )

        now_ts = time.time()
        with tempfile.TemporaryDirectory() as td:
            store = DormantOpportunityStore(Path(td) / "dormant.json")
            # Intentionally place market_ids in reverse order of instrument_ids and include "November" to test \bNO\b!
            ent = DormantOpportunityEntry(
                candidate_id="FT_E_TEST_NOV",
                family_code="E",
                sub_type="TEMPORAL_DEADLINE_IMPLICATION",
                title_summary="Will event occur by November vs December?",
                event_ids=("ev_nov",),
                market_ids=("m_late", "m_early"),
                instrument_ids=("tok_early_no", "tok_late_yes"),
                status="DORMANT",
                dormant_reason="NEAR_ARB_WITHIN_THRESHOLD",
                gap_to_breakeven_bps=8.0,
                best_gap_to_breakeven_bps=8.0,
                book_top_signature={},
                first_stored_ts=now_ts,
                last_checked_ts=now_ts,
                structure_dict={
                    "legs": [
                        {
                            "instrument_id": "tok_early_no",
                            "market_id": "m_early",
                            "label": "BUY NO [By November]",
                        },
                        {
                            "instrument_id": "tok_late_yes",
                            "market_id": "m_late",
                            "label": "BUY YES [No rate cut in Norway by November]",
                        },
                    ]
                },
            )
            store.entries[ent.candidate_id] = ent
            meta_map = {
                "m_early": {"conditionId": "0x" + "aa" * 32, "endDate": "2026-12-06T00:00:00Z", "feesEnabled": True},
                "m_late": {"conditionId": "0x" + "bb" * 32, "endDate": "2026-12-10T00:00:00Z"},
            }
            out_p = Path(td) / "dormant_fast_rescan_tokens.json"
            store.export_fast_rescan_tokens(
                out_path=out_p,
                max_tokens=100,
                max_gap_bps=75.0,
                typed_books={},
                market_meta_by_id=meta_map,
                now_ts=now_ts,
            )
            doc = json.loads(out_p.read_text(encoding="utf-8"))
            self.assertEqual(doc["two_leg_box_spec_count"], 1)
            sp = doc["two_leg_box_specs"][0]
            self.assertEqual(sp["token_ids"], ["tok_early_no", "tok_late_yes"])
            self.assertEqual(sp["market_ids"], ["m_early", "m_late"])
            self.assertEqual(sp["condition_ids"], ["0x" + "aa" * 32, "0x" + "bb" * 32])
            # P1-1: "BUY YES [No rate cut in Norway by November]" MUST resolve to YES, never inverted to NO!
            self.assertEqual(sp["sides"], ["NO", "YES"])
            # P1-2: feesEnabled=True with missing bps fails closed to 0.07; unknown metadata emits None (never 0.0!).
            self.assertEqual(sp["fee_rates"], [0.07, None])

            # Verify eval_ws_dormant_two_leg_box_pairs_impl preserves leg_b_fee_rate=None and refuses 0.992 zero-fee cap!
            from src.polymarket_research.riskless_protocol_v2_expansion import (
                eval_ws_dormant_two_leg_box_pairs_impl,
                hydrate_dormant_ws_near_arb_pairs_impl,
            )

            hv_2l = SimpleNamespace(
                active_positions={},
                pending_entry_intents={},
                live_bankroll=210.0,
                dry_run=True,
                dormant_fast_rescan_path=out_p,
                _pos_market_ws=SimpleNamespace(
                    get_book=lambda tid, max_age_sec=4.0: {"asks": [{"price": 0.48, "size": 20.0}], "bids": [{"price": 0.45, "size": 20.0}]}
                ),
            )
            hydrate_dormant_ws_near_arb_pairs_impl(hv_2l, rb_gov={}, now_ts=now_ts, path=out_p)
            pair_rec = next(iter(hv_2l._two_leg_box_ws_pairs.values()))
            self.assertAlmostEqual(pair_rec["fee_rate_a"], 0.07, places=4)
            self.assertIsNone(pair_rec["fee_rate_b"])
            # Make leg A 0.0 and leg B None (unknown): box cost 0.990 MUST be rejected (cap=0.985, not 0.992), and 0.960 emits leg_b_fee_rate=None!
            pair_rec["fee_rate_a"] = 0.0
            pair_rec["expiry_ts"] = now_ts + 3600.0
            hv_2l._pos_market_ws = SimpleNamespace(
                get_book=lambda tid, max_age_sec=4.0: {"asks": [{"price": 0.495, "size": 20.0}], "bids": [{"price": 0.48, "size": 20.0}]}
            )
            self.assertEqual(
                eval_ws_dormant_two_leg_box_pairs_impl(hv_2l, "tok_early_no", {"asks": [{"price": 0.495, "size": 20.0}], "bids": []}, now_ts=now_ts),
                [],
            )
            hv_2l._pos_market_ws = SimpleNamespace(
                get_book=lambda tid, max_age_sec=4.0: {"asks": [{"price": 0.48, "size": 20.0}], "bids": [{"price": 0.46, "size": 20.0}]}
            )
            em_2l = eval_ws_dormant_two_leg_box_pairs_impl(hv_2l, "tok_early_no", {"asks": [{"price": 0.48, "size": 20.0}], "bids": []}, now_ts=now_ts)
            self.assertEqual(len(em_2l), 1)
            self.assertAlmostEqual(em_2l[0]["max_box_cost_net"], 0.985, places=4)
            self.assertEqual(em_2l[0]["leg_a_fee_rate"], 0.0)
            self.assertIsNone(em_2l[0]["leg_b_fee_rate"])

    def test_postonly_maker_fast_clinch_unlocks_0998_on_fee_enabled_sports_without_mislabeling_zero_fee(self) -> None:
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            emit_single_leg_maker_lock_cand_impl,
            resolve_sll_effective_max_bid_px,
        )

        now_ts = time.time()
        with tempfile.TemporaryDirectory() as td:
            cand_f = Path(td) / "cands.jsonl"
            state_f = Path(td) / "state.json"
            daemon = SimpleNamespace(
                single_scan=False,
                _last_d1_live_emit_ts={},
                _token_tick_sizes={},
                _authoritative_tick_sizes={},
                _live_bridge_emits_by_sleeve={},
                _live_bridge_emits_total=0,
                _live_bridge_last_emit_ts=0.0,
            )
            bk_win = {
                "bids": [{"price": 0.996, "size": 50.0}],
                "asks": [{"price": 0.999, "size": 50.0}],
                "minimum_tick_size": 0.001,
                "_s2_meta": {
                    "feesEnabled": True,
                    "fee_rate_bps": 300,
                    "fee_rate": 0.03,
                    "umaResolutionStatus": "proposed",
                    "dispute_risk": False,
                    "dual_book_consensus_confirmed": True,
                    "volume24hr": 5000.0,
                },
            }
            bk_opp = {"bids": [{"price": 0.001, "size": 100.0}], "asks": [{"price": 0.004, "size": 100.0}]}
            emitted_ok = emit_single_leg_maker_lock_cand_impl(
                daemon,
                sleeve_source="BOND1_UMA_RESOLUTION_CARRY",
                asset="SPORTS_ROUND_OVER_UNDER_GAME_1",
                dedupe_key="BOND1_MKR_TEST_FEE_SPORTS",
                pair_dedupe_key="BOND1_TEST_FEE_SPORTS",
                token_id="tok_sp_w",
                opp_token_id="tok_sp_l",
                market_id="7536636",
                condition_id="0x" + "cc" * 32,
                side_label="YES",
                display_label="SPORTS_ROUND_OVER_UNDER_GAME_1 YES",
                bk_win=bk_win,
                bk_opp=bk_opp,
                neg_risk=False,
                close_ts=now_ts + 3600.0,
                now_ts=now_ts,
                min_resting_bid=0.940,
                max_resting_bid=0.996,
                min_maker_edge=0.004,
                max_opp_bid=0.008,
                hold_to_maturity=True,
                p_model=1.0,
                target_bid_px=None,
                maker_rebate_ps=0.0,
                extract_best_bid_fn=lambda bids: (
                    (float(bids[0]["price"]), float(bids[0]["price"]) * float(bids[0]["size"]))
                    if bids
                    else (0.0, 0.0)
                ),
                cand_file=cand_f,
                default_cand_path=cand_f,
                state_file=state_f,
                default_state_path=state_f,
            )
            self.assertTrue(emitted_ok)
            rec = json.loads(cand_f.read_text(encoding="utf-8").strip().splitlines()[-1])
            self.assertAlmostEqual(float(rec["max_box_cost_net"]), 0.998, places=4)
            self.assertAlmostEqual(float(rec["anchor_bid_px"]), 0.997, places=4)
            self.assertTrue(rec.get("deterministic_clinch_verified"))
            # Critical safety invariant: fee-enabled sports market MUST NOT be mislabeled is_zero_fee!
            self.assertFalse(bool(rec.get("is_zero_fee", False)))

            # Adversarial check: explicit deterministic_clinch_verified=False MUST NOT unlock $0.998!
            bk_unverified = {
                **bk_win,
                "_s2_meta": {
                    **bk_win["_s2_meta"],
                    "deterministic_clinch_verified": False,
                },
            }
            emitted_unver = emit_single_leg_maker_lock_cand_impl(
                daemon,
                sleeve_source="BOND1_UMA_RESOLUTION_CARRY",
                asset="SPORTS_ROUND_OVER_UNDER_GAME_1",
                dedupe_key="BOND1_MKR_TEST_UNVERIFIED",
                pair_dedupe_key="BOND1_TEST_UNVERIFIED",
                token_id="tok_sp_w2",
                opp_token_id="tok_sp_l2",
                market_id="7536637",
                condition_id="0x" + "dd" * 32,
                side_label="YES",
                display_label="SPORTS_UNVERIFIED YES",
                bk_win=bk_unverified,
                bk_opp=bk_opp,
                neg_risk=False,
                close_ts=now_ts + 3600.0,
                now_ts=now_ts,
                min_resting_bid=0.940,
                max_resting_bid=0.996,
                min_maker_edge=0.004,
                max_opp_bid=0.008,
                hold_to_maturity=True,
                p_model=1.0,
                target_bid_px=None,
                maker_rebate_ps=0.0,
                extract_best_bid_fn=lambda bids: (
                    (float(bids[0]["price"]), float(bids[0]["price"]) * float(bids[0]["size"]))
                    if bids
                    else (0.0, 0.0)
                ),
                cand_file=cand_f,
                default_cand_path=cand_f,
                state_file=state_f,
                default_state_path=state_f,
            )
            self.assertTrue(emitted_unver)
            rec_u = json.loads(cand_f.read_text(encoding="utf-8").strip().splitlines()[-1])
            self.assertAlmostEqual(float(rec_u["max_box_cost_net"]), 0.996, places=4)
            self.assertAlmostEqual(float(rec_u["anchor_bid_px"]), 0.996, places=4)

            # Verify resolve_sll_effective_max_bid_px honors shorter UMA proposed rem_sec over stale Gamma endDate
            uma_cand = {
                "umaResolutionStatus": "proposed",
                "expiry_ts": now_ts + 86400.0,  # stale 24h Gamma endDate
                "rem_sec": 3600.0,  # 1h remaining UMA liveness
                "p_model": 1.0,
                "deterministic_clinch_verified": True,
                "feesEnabled": True,
                "fee_rate": 0.03,
            }
            rb = {
                "bond1_max_resting_bid_px": 0.996,
                "bond1_postonly_maker_fast_clinch_max_bid_px": 0.998,
                "bond1_fast_clinch_max_lockup_sec": 14400.0,
            }
            self.assertAlmostEqual(
                resolve_sll_effective_max_bid_px(
                    uma_cand, rb, sleeve_source="BOND1_UMA_RESOLUTION_CARRY", for_taker_sweep=False
                ),
                0.998,
                places=4,
            )
            # Explicit rem_tte_sec > 14400 MUST still return base_cap (not overridden by cand.rem_sec)
            self.assertAlmostEqual(
                resolve_sll_effective_max_bid_px(
                    uma_cand, rb, sleeve_source="BOND1_UMA_RESOLUTION_CARRY", rem_tte_sec=20000.0, for_taker_sweep=False
                ),
                0.996,
                places=4,
            )

    def test_hot_reload_preserves_post_expiry_fast_clinch_and_preempts_genuine_overcap(self) -> None:
        from src.polymarket_research.polymarket_live_harvester import (
            GLOBAL_GOVERNANCE_MANAGER,
            PolymarketLiveHarvester,
        )

        now_ts = time.time()
        hv = object.__new__(PolymarketLiveHarvester)
        hv._v5_sighup_installed = True
        hv.risk_config = {}
        hv.risk_controller = SimpleNamespace(
            max_daily_loss_usd=16.57,
            max_consecutive_losses=4,
            halted=False,
            halt_reason="",
            daily_realized_loss=0.0,
            consecutive_losses=0,
        )
        hv._last_known_collateral = None
        hv.pending_entry_intents = {
            "fast_post_expiry": {
                "live_maker_anchor_inflight": True,
                "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                "market_id": "m_fast_expired",
                "anchor_bid_px": 0.998,
                "expiry_ts": now_ts - 120.0,  # already passed end_ts, awaiting UMA settlement
                "matched_notional_usd": 0.0,
            },
            "slow_overcap": {
                "live_maker_anchor_inflight": True,
                "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                "market_id": "m_slow_overcap",
                "anchor_bid_px": 0.996,
                "expiry_ts": now_ts + 86400.0,  # 24h away (NOT fast clinch)
                "matched_notional_usd": 0.0,
            },
            "explicit_non_fc_expired": {
                "live_maker_anchor_inflight": True,
                "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                "market_id": "m_explicit_non_fc",
                "anchor_bid_px": 0.996,
                "expiry_ts": now_ts - 60.0,
                "fast_clinch_tier": False,
                "deterministic_clinch_verified": False,
                "matched_notional_usd": 0.0,
            },
            "ancient_stale_legacy": {
                "live_maker_anchor_inflight": True,
                "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                "market_id": "m_ancient_stale",
                "anchor_bid_px": 0.996,
                "expiry_ts": now_ts - 86400.0,  # 24h past expiry (> _b1_fast_lock_s)
                "matched_notional_usd": 0.0,
            },
        }
        preempt_calls = []
        hv._preempt_resting_maker_anchors = lambda reason="", market_ids=None: preempt_calls.append((reason, set(market_ids or ())))

        fake_snap = {
            "directional": {},
            "risk_controller": {},
            "riskless_boxes": {
                "enable_single_leg_maker_bond1": True,
                "bond1_max_resting_bid_px": 0.994,
                "bond1_postonly_maker_fast_clinch_max_bid_px": 0.998,
                "bond1_fast_clinch_max_lockup_sec": 14400.0,
            },
        }
        with patch.object(GLOBAL_GOVERNANCE_MANAGER, "maybe_reload", return_value=(True, fake_snap)):
            asyncio.run(hv._apply_governance_hot_reload(now_ts))

        # m_slow_overcap, m_explicit_non_fc, and m_ancient_stale MUST be preempted; m_fast_expired MUST survive!
        self.assertEqual(len(preempt_calls), 1)
        self.assertEqual(preempt_calls[0][0], "GOVERNANCE_CAP:BOND1_MAX_BID")
        self.assertEqual(preempt_calls[0][1], {"m_slow_overcap", "m_explicit_non_fc", "m_ancient_stale"})

    def test_sll_min_shares_reject_sets_retry_cooldown(self) -> None:
        from src.polymarket_research.riskless_protocol_v2_expansion import _hv__finish_single_leg_lock

        now_ts = time.time()
        retry_cd = {}
        hv = SimpleNamespace(
            dry_run=False,
            active_positions={},
            pending_entry_intents={},
            max_exposure=200.0,
            _last_known_collateral=210.0,
            _is_v5_unleashed_active=lambda: False,
            executor=SimpleNamespace(
                get_market_book=lambda tok: (
                    {"asks": [{"price": 0.97, "size": 50.0}], "bids": [{"price": 0.95, "size": 50.0}]}
                    if tok == "tok_a"
                    else {"asks": [{"price": 0.05, "size": 50.0}], "bids": [{"price": 0.02, "size": 50.0}]}
                ),
            ),
        )
        # Budget $4.60 clears >= $4.50 floor, but floor(4.60 / 0.97) = 4 < 5 -> FRESH_BOOK_WALK_REJECT:MIN_SHARES + 20s cooldown
        cand = {
            "box_id": "WS_SNIPE_ETH_123456",
            "dedupe_key": "B2_ETH_TEST_MINSH",
            "sleeve_source": "B2_BARRIER_NO_LOCK",
            "asset": "ETH",
            "leg_a_token_id": "tok_a",
            "leg_a_opp_token_id": "tok_o",
            "leg_a_market_id": "7552190",
            "leg_a_fee_rate": 0.0,
            "leg_a_fee_exponent": 1.0,
            "max_box_cost_net": 0.990,
            "max_opp_bid": 0.04,
            "p_model": 0.975,
            "ts_unix": now_ts,
            "expiry_ts": now_ts + 7200.0,
        }
        res = _hv__finish_single_leg_lock(
            hv,
            cand,
            "B2_BARRIER_NO_LOCK",
            "tok_a",
            "7552190",
            "B2_ETH_TEST_MINSH",
            retry_cd,
            now_ts,
            {"d1_box_max_budget_usd": 4.60},
            own_grad=True,
        )
        self.assertEqual(res.get("reason"), "FRESH_BOOK_WALK_REJECT:MIN_SHARES")
        self.assertAlmostEqual(retry_cd.get("B2_ETH_TEST_MINSH", 0.0), now_ts + 20.0, delta=0.5)


if __name__ == "__main__":
    unittest.main()
