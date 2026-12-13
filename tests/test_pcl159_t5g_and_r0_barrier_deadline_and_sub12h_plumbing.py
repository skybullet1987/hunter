#!/usr/bin/env python3
"""
PCL-159 Regression Suite:
  1. `extract_question_deadline_ymd` same-month weekly range-end parsing (`"December 7-13"` -> `"2026-12-13"`)
     with adversarial clock/decimal/score lookahead guards (`"December 5 - 9 PM"`, `"December 13 - 4:00 PM"`).
  2. `fetch_gamma_hit_price_barrier_events` short-TTE (`<= 2.5d`) priority sorting ahead of `"in 2026"` annuals.
  3. `select_crypto_sub12h_same_day_expiry_markets` (`0.08 <= tte_d < 0.50`) isolation to `T5G` (`exp_index`
     `05:00-15:00 UTC` anchor) and Bucket-1 pure-`R0` (`R0_01`/`R0_03`/`R0_04`/`R0_05`) with zero sub-12h
     leakage into `T4C` or `T2C` and `<= 600` `fast_refresh` token cap (`D-010`).
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: F401, E402

import scripts.barbell_shadow_arena as bsa
from src.directional_alpha.barbell_shadow_strategies import (
    L2BookSnapshot,
    extract_question_deadline_ymd,
)


def _mk_book(tok: str, bid: float, ask: float, sz: float = 400.0) -> L2BookSnapshot:
    return L2BookSnapshot(token_id=tok, bids=[(bid, sz)], asks=[(ask, sz)])


class TestPcl159T5gAndR0BarrierDeadlinePlumbing(unittest.TestCase):
    def test_01_extract_question_deadline_ymd_same_month_cross_month_and_clock_traps(self) -> None:
        ref = 1_797_145_200.0  # 2026-12-13 07:00 UTC
        # Same-month weekly touch-barrier ranges (previously parsed as 2026-12-07 start day!)
        self.assertEqual(
            extract_question_deadline_ymd(
                "Will Bitcoin reach $50,000 December 7-13?",
                "2026-12-14T05:00:00Z",
                ref_ts=ref,
            ),
            "2026-12-13",
        )
        self.assertEqual(
            extract_question_deadline_ymd(
                "What price will Ethereum hit Dec 7 - 13, 2026?",
                "2026-12-14T05:00:00Z",
                ref_ts=ref,
            ),
            "2026-12-13",
        )
        self.assertEqual(
            extract_question_deadline_ymd(
                "Will Solana reach $60 December 7th to 13th?",
                "2026-12-14T05:00:00Z",
                ref_ts=ref,
            ),
            "2026-12-13",
        )
        # Cross-month and cross-year weekly ranges remain intact
        self.assertEqual(
            extract_question_deadline_ymd(
                "What price will Bitcoin hit November 30-December 6?",
                "2026-12-07T05:00:00Z",
                ref_ts=ref,
            ),
            "2026-12-06",
        )
        self.assertEqual(
            extract_question_deadline_ymd(
                "What price will Bitcoin hit December 29 - January 4?",
                "2027-01-05T05:00:00Z",
                ref_ts=ref,
            ),
            "2027-01-04",
        )
        # Clock / decimal / score suffixes after `-` must NOT be misread as end-of-range days
        self.assertEqual(
            extract_question_deadline_ymd(
                "Will BTC spike on December 5 - 9 PM ET?",
                "2026-12-06T02:00:00Z",
                ref_ts=ref,
            ),
            "2026-12-05",
        )
        self.assertEqual(
            extract_question_deadline_ymd(
                "Will FOMC announce on December 13 - 4:00 PM?",
                "2026-12-13T21:00:00Z",
                ref_ts=ref,
            ),
            "2026-12-13",
        )
        self.assertEqual(
            extract_question_deadline_ymd(
                "Spread on December 5 - 15.5 points?",
                "2026-12-06T00:00:00Z",
                ref_ts=ref,
            ),
            "2026-12-05",
        )
        self.assertEqual(
            extract_question_deadline_ymd(
                "Final score on December 15 - 3?",
                "2026-12-16T00:00:00Z",
                ref_ts=ref,
            ),
            "2026-12-15",
        )
        # Adversarial P1/P2 traps: dotted a.m./p.m., en/em-dashes, %, °, bps, negative numbers, invalid month-end days
        self.assertEqual(
            extract_question_deadline_ymd(
                "Will BTC spike on December 5 - 9 p.m. ET?",
                "2026-12-06T02:00:00Z",
                ref_ts=ref,
            ),
            "2026-12-05",
        )
        self.assertEqual(
            extract_question_deadline_ymd(
                "Will BTC spike on December 5 - 9 a.m.?",
                "2026-12-06T02:00:00Z",
                ref_ts=ref,
            ),
            "2026-12-05",
        )
        self.assertEqual(
            extract_question_deadline_ymd(
                "What price will Ethereum hit Dec 7 – 13, 2026?",
                "2026-12-14T05:00:00Z",
                ref_ts=ref,
            ),
            "2026-12-13",
        )
        self.assertEqual(
            extract_question_deadline_ymd(
                "What price will Ethereum hit Dec 7 — 13, 2026?",
                "2026-12-14T05:00:00Z",
                ref_ts=ref,
            ),
            "2026-12-13",
        )
        self.assertEqual(
            extract_question_deadline_ymd(
                "Spread on December 5 -3.5?",
                "2026-12-06T00:00:00Z",
                ref_ts=ref,
            ),
            "2026-12-05",
        )
        self.assertEqual(
            extract_question_deadline_ymd(
                "Tariff on December 5 - 10%?",
                "2026-12-06T00:00:00Z",
                ref_ts=ref,
            ),
            "2026-12-05",
        )
        self.assertEqual(
            extract_question_deadline_ymd(
                "Temperature on December 5 - 12°F?",
                "2026-12-06T00:00:00Z",
                ref_ts=ref,
            ),
            "2026-12-05",
        )
        self.assertEqual(
            extract_question_deadline_ymd(
                "Rate cut on December 5 - 25 bps?",
                "2026-12-06T00:00:00Z",
                ref_ts=ref,
            ),
            "2026-12-05",
        )
        self.assertEqual(
            extract_question_deadline_ymd(
                "Will Bitcoin reach $60,000 February 25-29, 2026?",
                "2026-03-01T05:00:00Z",
                ref_ts=ref,
            ),
            "2026-02-28",
        )
        self.assertEqual(
            extract_question_deadline_ymd(
                "Will Bitcoin reach $60,000 April 28-31?",
                "2026-05-01T04:00:00Z",
                ref_ts=ref,
            ),
            "2026-04-30",
        )

    def test_02_fetch_gamma_hit_price_barrier_events_prioritizes_short_tte_over_annual(self) -> None:
        now_ts = 1_797_145_200.0  # 2026-12-13 07:00 UTC
        annual_evs = []
        for idx in range(13):
            annual_evs.append({
                "id": f"ann_{idx}",
                "title": f"What price will Bitcoin hit in 2026? #{idx}",
                "endDate": "2027-01-01T05:00:00Z",
                "volume24hr": 500_000 - idx * 1000,
                "markets": [
                    {
                        "id": f"am_{idx}_1",
                        "question": "Will Bitcoin reach $70,000 in 2026?",
                        "endDate": "2027-01-01T05:00:00Z",
                        "acceptingOrders": True,
                        "clobTokenIds": json.dumps([f"ay_{idx}_1", f"an_{idx}_1"]),
                        "outcomes": json.dumps(["Yes", "No"]),
                        "volumeNum": 100_000,
                    },
                    {
                        "id": f"am_{idx}_2",
                        "question": "Will Bitcoin reach $80,000 in 2026?",
                        "endDate": "2027-01-01T05:00:00Z",
                        "acceptingOrders": True,
                        "clobTokenIds": json.dumps([f"ay_{idx}_2", f"an_{idx}_2"]),
                        "outcomes": json.dumps(["Yes", "No"]),
                        "volumeNum": 90_000,
                    },
                ],
            })
        short_weekly = {
            "id": "wk_dec7_13",
            "title": "What price will Bitcoin hit December 7-13?",
            "startDate": "2026-12-07T05:00:00Z",
            "endDate": "2026-12-14T05:00:00Z",
            "volume24hr": 45_000,
            "markets": [
                {
                    "id": "wm_1",
                    "question": "Will Bitcoin reach $50,000 December 7-13?",
                    # Intentionally omit child startDate/endDate to verify event-level fallback propagation
                    "acceptingOrders": True,
                    "clobTokenIds": json.dumps(["wy_1", "wn_1"]),
                    "outcomes": json.dumps(["Yes", "No"]),
                    "volumeNum": 25_000,
                },
                {
                    "id": "wm_2",
                    "question": "Will Bitcoin dip to $46,000 December 7-13?",
                    "endDate": "2026-12-14T05:00:00Z",
                    "acceptingOrders": True,
                    "clobTokenIds": json.dumps(["wy_2", "wn_2"]),
                    "outcomes": json.dumps(["Yes", "No"]),
                    "volumeNum": 20_000,
                },
            ],
        }
        short_daily = {
            "id": "dy_dec13",
            "title": "What price will Ethereum hit on December 13?",
            "endDate": "2026-12-14T05:00:00Z",
            "volume24hr": 18_000,
            "markets": [
                {
                    "id": "dm_1",
                    "question": "Will Ethereum reach $1,500 on December 13?",
                    "endDate": "2026-12-14T05:00:00Z",
                    "acceptingOrders": True,
                    "clobTokenIds": json.dumps(["dy_1", "dn_1"]),
                    "outcomes": json.dumps(["Yes", "No"]),
                    "volumeNum": 10_000,
                },
                {
                    "id": "dm_2",
                    "question": "Will Ethereum dip to $1,400 on December 13?",
                    "endDate": "2026-12-14T05:00:00Z",
                    "acceptingOrders": True,
                    "clobTokenIds": json.dumps(["dy_2", "dn_2"]),
                    "outcomes": json.dumps(["Yes", "No"]),
                    "volumeNum": 8_000,
                },
            ],
        }

        def _fake_http(url: str, timeout: float = 10.0):
            if "tag_slug=hit-price" in url:
                return annual_evs + [short_weekly, short_daily]
            return []

        with mock.patch.object(bsa, "_http_json", side_effect=_fake_http):
            res = bsa.fetch_gamma_hit_price_barrier_events(now_ts, max_events=12)

        self.assertEqual(len(res), 12)
        self.assertEqual([res[0]["id"], res[1]["id"]], ["wk_dec7_13", "dy_dec13"])
        self.assertEqual(res[0].get("startDate"), "2026-12-07T05:00:00Z")
        self.assertEqual(res[0]["markets"][0].get("startDate"), "2026-12-07T05:00:00Z")
        self.assertEqual(res[0]["markets"][0].get("endDate"), "2026-12-14T05:00:00Z")

    def test_03_select_crypto_sub12h_same_day_expiry_and_short_tte_barrier_priority(self) -> None:
        now_ts = 1_797_145_200.0  # 2026-12-13 07:00 UTC
        events = [
            {
                "id": "ev_crp",
                "markets": [
                    {
                        "id": "exp_sub12h_btc",
                        "question": "Will the price of Bitcoin be above $49,000 on December 13?",
                        "endDate": "2026-12-13T17:00:00Z",  # 10h = 0.416d (< 0.50d)
                        "clobTokenIds": json.dumps(["eb_y", "eb_n"]),
                        "outcomes": json.dumps(["Yes", "No"]),
                        "outcomePrices": json.dumps(["0.28", "0.72"]),
                        "volumeNum": 50_000,
                    },
                    {
                        "id": "exp_too_close",
                        "question": "Will the price of Bitcoin be above $48,000 on December 13?",
                        "endDate": "2026-12-13T08:00:00Z",  # 1h = 0.041d (< 0.08d)
                        "clobTokenIds": json.dumps(["ec_y", "ec_n"]),
                        "outcomes": json.dumps(["Yes", "No"]),
                        "outcomePrices": json.dumps(["0.50", "0.50"]),
                        "volumeNum": 50_000,
                    },
                    {
                        "id": "exp_next_day",
                        "question": "Will the price of Bitcoin be above $49,000 on December 14?",
                        "endDate": "2026-12-14T17:00:00Z",  # 1.416d (>= 0.50d)
                        "clobTokenIds": json.dumps(["en_y", "en_n"]),
                        "outcomes": json.dumps(["Yes", "No"]),
                        "outcomePrices": json.dumps(["0.32", "0.68"]),
                        "volumeNum": 50_000,
                    },
                    {
                        "id": "bar_long",
                        "question": "Will Bitcoin reach $54,000 in December?",
                        "endDate": "2026-12-25T05:00:00Z",  # 11.9d
                        "clobTokenIds": json.dumps(["bl_y", "bl_n"]),
                        "outcomes": json.dumps(["Yes", "No"]),
                        "outcomePrices": json.dumps(["0.40", "0.60"]),
                        "volumeNum": 900_000,
                    },
                    {
                        "id": "bar_short",
                        "question": "Will Bitcoin reach $49,000 December 7-13?",
                        "endDate": "2026-12-14T05:00:00Z",  # 0.916d
                        "clobTokenIds": json.dumps(["bs_y", "bs_n"]),
                        "outcomes": json.dumps(["Yes", "No"]),
                        "outcomePrices": json.dumps(["0.50", "0.50"]),
                        "volumeNum": 20_000,
                    },
                ],
            }
        ]
        sub12 = bsa.select_crypto_sub12h_same_day_expiry_markets(events, now_ts)
        self.assertEqual([m["id"] for m in sub12], ["exp_sub12h_btc"])

        bars = bsa.select_crypto_midrange_barrier_markets(events, now_ts)
        self.assertEqual([m["id"] for m in bars], ["bar_short", "bar_long"])

        # Multi-query merge cap (`> 60` markets) preserves `<= 2.5d` daily/weekly barriers in top-20 fast-refresh slots
        merged = [
            {
                "id": f"m14d_{i}",
                "endDate": "2026-12-25T05:00:00Z",
                "volumeNum": 500_000 - i * 1000,
            }
            for i in range(65)
        ] + [
            {
                "id": "wk_short_1",
                "endDate": "2026-12-14T05:00:00Z",
                "volumeNum": 18_000,
            },
            {
                "id": "dy_short_2",
                "endDate": "2026-12-14T05:00:00Z",
                "volumeNum": 12_000,
            },
        ]
        bsa.prioritize_and_cap_crypto_barrier_markets(merged, now_ts, cap=60)
        self.assertEqual(len(merged), 60)
        self.assertEqual([merged[0]["id"], merged[1]["id"]], ["wk_short_1", "dy_short_2"])

    def test_04_t5g_and_r0_05_weekly_range_and_sub12h_anchor_unlock_zero_t4c_leakage(self) -> None:
        now_ts = 1_797_145_200.0  # 2026-12-13 07:00 UTC (Sunday)
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            arena = bsa.BarbellShadowArena(
                out_dir=tmp_p,
                live_state_path=tmp_p / "live_state.json",
            )
            # Sub-12h (0.416d = 10h) same-day noon-ET terminal expiry digital at $49,500 and $49,000
            exp_49000 = {
                "id": "7790001",
                "_event_id": "ev_exp_13",
                "conditionId": "0x" + "11" * 32,
                "question": "Will the price of Bitcoin be above $49,000 on December 13?",
                "description": "Resolves to Binance BTC/USDT 1m candle close on December 13, 2026 12:00 PM ET.",
                "resolutionSource": "https://www.binance.com/en/trade/BTC_USDT",
                "endDate": "2026-12-13T17:00:00Z",
                "clobTokenIds": json.dumps(["tok_e49_y", "tok_e49_n"]),
                "outcomes": json.dumps(["Yes", "No"]),
                "feesEnabled": True,
                "feeType": "crypto_fees",
                "volumeNum": 40_000.0,
                "volume24hr": 40_000.0,
            }
            exp_49500 = {
                "id": "7790002",
                "_event_id": "ev_exp_13",
                "conditionId": "0x" + "22" * 32,
                "question": "Will the price of Bitcoin be above $49,500 on December 13?",
                "description": "Resolves to Binance BTC/USDT 1m candle close on December 13, 2026 12:00 PM ET.",
                "resolutionSource": "https://www.binance.com/en/trade/BTC_USDT",
                "endDate": "2026-12-13T17:00:00Z",
                "clobTokenIds": json.dumps(["tok_e495_y", "tok_e495_n"]),
                "outcomes": json.dumps(["Yes", "No"]),
                "feesEnabled": True,
                "feeType": "crypto_fees",
                "volumeNum": 40_000.0,
                "volume24hr": 40_000.0,
            }
            # Weekly touch barrier "December 7-13" inside hit_barrier_events (0.916d = 22h TTE)
            hit_ev = {
                "id": "1520951",
                "title": "What price will Bitcoin hit December 7-13?",
                "startDate": "2026-12-07T05:00:00Z",
                "endDate": "2026-12-14T05:00:00Z",
                "negRisk": False,
                "markets": [
                    {
                        "id": "7729999",
                        "_event_id": "1520951",
                        "conditionId": "0x" + "33" * 32,
                        "question": "Will Bitcoin reach $49,000 December 7-13?",
                        "description": "Resolves Yes if any Binance BTC/USDT 1m candle High reaches $49,000.",
                        "resolutionSource": "https://www.binance.com/en/trade/BTC_USDT",
                        "startDate": "2026-12-07T05:00:00Z",
                        "endDate": "2026-12-14T05:00:00Z",
                        "clobTokenIds": json.dumps(["tok_b49_y", "tok_b49_n"]),
                        "outcomes": json.dumps(["Yes", "No"]),
                        "feesEnabled": True,
                        "feeType": "crypto_fees",
                        "volumeNum": 85_000.0,
                        "volume24hr": 85_000.0,
                    }
                ],
            }
            # Make barrier YES underpriced (0.40 ask vs ~0.58 fair touch) AND terminal 49.5k NO + barrier 49k YES < $1.00 for R0_05!
            books = {
                "tok_e49_y": _mk_book("tok_e49_y", 0.25, 0.27),
                "tok_e49_n": _mk_book("tok_e49_n", 0.73, 0.75),
                "tok_e495_y": _mk_book("tok_e495_y", 0.47, 0.49),
                "tok_e495_n": _mk_book("tok_e495_n", 0.51, 0.52),
                "tok_b49_y": _mk_book("tok_b49_y", 0.39, 0.41),
                "tok_b49_n": _mk_book("tok_b49_n", 0.59, 0.61),
            }
            der_snap = {
                "BTC": {
                    "spot": 48_400.0,
                    "atm_iv": 0.50,
                    "options": [(0.5, 49_000.0, 0.50), (1.0, 49_000.0, 0.50), (1.0, 49_500.0, 0.50)],
                }
            }

            arena.run_cycle_with_data(
                now_ts=now_ts,
                books=books,
                top_events=[],
                newest_markets=[],
                disputed_markets=[],
                deribit_snap=der_snap,
                espn_games=[],
                xtracker_windows=[],
                hrrr_max_c={},
                reward_pools={},
                clob_delays={},
                hit_barrier_events=[hit_ev],
                crypto_sub12h_expiry_markets=[exp_49000, exp_49500],
            )

            # 1. T5G paired "December 7-13" ("2026-12-13") with sub-12h 7790001 ("2026-12-13"), opened position & wrote fair_probs!
            fp_doc = json.loads(arena.fair_probs_path.read_text(encoding="utf-8"))
            self.assertIn("7729999", fp_doc.get("markets", {}))
            self.assertEqual(fp_doc["markets"]["7729999"].get("track_id"), "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV")
            t5g_open = arena.state["tracks"]["T5G_BARRIER_VS_EXPIRY_REFLECTION_RV"]["open_positions"]
            self.assertIn("5G_7729999_YES", t5g_open)

            # 2. Zero sub-12h directional leakage into T4C or T2C!
            self.assertEqual(len(arena.state["tracks"]["T4C_MIDRANGE_DERIBIT_IV_SKEW"]["open_positions"]), 0)
            self.assertEqual(len(arena.state["tracks"]["T2C_DERIBIT_IV_AND_MACRO_LADDERS"]["open_positions"]), 0)

            # 3. Bucket-1 R0_05 (Close >= $49,500 implies Hit >= $49,000: NO(49.5k)=$0.52 + YES(Hit 49k)=$0.41 = $0.93 < $1.00!) unlocked!
            r05_open = arena.state["tracks"]["R0_05_TERMINAL_IMPLIES_ONETOUCH_INCLUSION_BOX"]["open_positions"]
            r05_rest = arena.state["tracks"]["R0_05_TERMINAL_IMPLIES_ONETOUCH_INCLUSION_BOX"]["resting_quotes"]
            self.assertTrue(bool(r05_open or r05_rest), "Expected R0_05 sub-12h terminal->weekly barrier box to fire")

            # 4. Fast-refresh also refreshes T5G fair_probs using crypto_t5g_sub12h_exp_mkts even when `_fast_toks` has 600 unrelated tokens!
            arena._deribit_cache = (now_ts, der_snap)
            saturated_toks = [f"unrelated_tok_{i}" for i in range(598)] + ["tok_b49_y", "tok_b49_n"]
            arena._last_live_refresh_ctx = {
                "saved_ts": now_ts,
                "live_open_tokens": [],
                "live_tokens": saturated_toks,
                "crypto_pool": [],
                "extra_crypto_mkts": [],
                "crypto_barrier_markets": list(hit_ev["markets"]),
                "extra_crypto_bar_mkts": [],
                "crypto_t5g_sub12h_exp_mkts": [exp_49000],
            }
            fetched_batches = []

            def _fake_batch_fetch(token_ids, ts, **_kw):
                fetched_batches.extend(list(token_ids))
                return {tk: books[tk] for tk in token_ids if tk in books}

            with (
                mock.patch.object(bsa.time, "time", return_value=now_ts),
                mock.patch.object(arena, "_active_promoted_live_tracks", return_value={"T5G_BARRIER_VS_EXPIRY_REFLECTION_RV"}),
                mock.patch.object(bsa, "fetch_clob_books_batch", side_effect=_fake_batch_fetch),
            ):
                fr_res = arena.run_live_fast_refresh()
            self.assertTrue(fr_res.get("fast_refresh"))
            self.assertIn("tok_e49_y", fetched_batches)
            self.assertIn("tok_e49_n", fetched_batches)
            fp_doc2 = json.loads(arena.fair_probs_path.read_text(encoding="utf-8"))
            self.assertEqual(fp_doc2["markets"].get("7729999", {}).get("track_id"), "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV")

    def test_05_permission_gate_pure_lf_and_ledger_mirror_parity(self) -> None:
        from src.paa_os.permissions import PermissionGate

        changed = [
            "src/directional_alpha/barbell_shadow_strategies.py",
            "scripts/barbell_shadow_arena.py",
            "scripts/deploy_polymarket_live.py",
            "tests/test_pcl159_t5g_and_r0_barrier_deadline_and_sub12h_plumbing.py",
            "POLICY_CHANGE_LEDGER.md",
            "ops/autonomy/POLICY_CHANGE_LEDGER.md",
            "ops/autonomy/colab_experiment_ledger.md",
        ]
        gate = PermissionGate()
        for rel in changed:
            p = REPO_ROOT / rel
            raw = p.read_bytes()
            self.assertEqual(raw.count(b"\r\n"), 0, f"CRLF detected in {rel}")
            ok, violations = gate.inspect_candidate_diff([rel], raw.decode("utf-8"))
            self.assertTrue(ok, f"PermissionGate rejected {rel}: {violations}")
            self.assertEqual(violations, [])

        root_ledger = (REPO_ROOT / "POLICY_CHANGE_LEDGER.md").read_bytes()
        mirror_ledger = (REPO_ROOT / "ops/autonomy/POLICY_CHANGE_LEDGER.md").read_bytes()
        self.assertEqual(root_ledger, mirror_ledger)
        self.assertIn(b"### `PCL-159`", root_ledger)


if __name__ == "__main__":
    unittest.main()
