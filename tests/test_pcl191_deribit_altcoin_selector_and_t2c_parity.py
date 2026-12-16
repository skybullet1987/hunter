from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import tests  # noqa: F401,E402
import scripts.barbell_shadow_arena as bsa  # noqa: E402
from src.directional_alpha.barbell_shadow_strategies import (  # noqa: E402
    L2BookSnapshot,
    evaluate_t2c_deribit_iv_crypto_no,
)


def _mk_book(tok: str, bid: float, ask: float, ts: float, sz: float = 250.0) -> L2BookSnapshot:
    return L2BookSnapshot(
        token_id=tok,
        bids=((round(bid, 4), float(sz)), (round(max(0.001, bid - 0.01), 4), float(sz))),
        asks=((round(ask, 4), float(sz)), (round(min(0.999, ask + 0.01), 4), float(sz))),
        ts=float(ts),
    )


class TestPCL191DeribitAltcoinSelectorAndT2CParity(unittest.TestCase):
    def test_01_select_crypto_iv_admits_deribit_usdc_expiry_alts_and_rejects_touch_barriers_and_trx(self) -> None:
        now_ts = datetime(2026, 12, 16, 2, 30, 0, tzinfo=timezone.utc).timestamp()
        end_2d = datetime.fromtimestamp(now_ts + 2.0 * 86400.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        raw_events = [
            {
                "id": "ev_alt_mix",
                "title": "Crypto strikes Dec 18",
                "endDate": end_2d,
                "markets": [
                    {
                        "id": "m_btc_ok",
                        "question": "Will the price of Bitcoin be above $52,000 on December 18?",
                        "endDate": end_2d,
                        "outcomePrices": '["0.06", "0.94"]',
                        "outcomes": '["Yes", "No"]',
                        "clobTokenIds": '["yb1", "nb1"]',
                        "volumeNum": 15000.0,
                    },
                    {
                        "id": "m_xrp_exp_ok",
                        "question": "Will the price of XRP be above $0.90 on December 18?",
                        # Market-level endDate omitted -> must inherit parent event endDate!
                        "outcomePrices": '["0.03", "0.97"]',
                        "outcomes": '["Yes", "No"]',
                        "clobTokenIds": '["yx1", "nx1"]',
                        "volumeNum": 2416.0,
                    },
                    {
                        "id": "m_sol_rng_ok",
                        "question": "Will the price of Solana be between $60 and $70 on December 18?",
                        "endDate": end_2d,
                        "outcomePrices": '["0.12", "0.88"]',
                        "outcomes": '["Yes", "No"]',
                        "clobTokenIds": '["ys1", "ns1"]',
                        "volumeNum": 2100.0,
                    },
                    {
                        "id": "m_hype_exp_ok",
                        "question": "Will the price of Hyperliquid be above $75 on December 18?",
                        "endDate": end_2d,
                        "outcomePrices": '["0.08", "0.92"]',
                        "outcomes": '["Yes", "No"]',
                        "clobTokenIds": '["yh1", "nh1"]',
                        "volumeNum": 1800.0,
                    },
                    {
                        "id": "m_sol_touch_reject",
                        "question": "Will Solana reach $80 by December 18?",
                        "endDate": end_2d,
                        "outcomePrices": '["0.05", "0.95"]',
                        "outcomes": '["Yes", "No"]',
                        "clobTokenIds": '["yst", "nst"]',
                        "volumeNum": 9000.0,
                    },
                    {
                        "id": "m_trx_reject",
                        "question": "Will the price of TRX be above $0.35 on December 18?",
                        "endDate": end_2d,
                        "outcomePrices": '["0.05", "0.95"]',
                        "outcomes": '["Yes", "No"]',
                        "clobTokenIds": '["ytr", "ntr"]',
                        "volumeNum": 9000.0,
                    },
                    {
                        "id": "m_sui_reject",
                        "question": "Will the price of Sui be above $5 on December 18?",
                        "endDate": end_2d,
                        "outcomePrices": '["0.05", "0.95"]',
                        "outcomes": '["Yes", "No"]',
                        "clobTokenIds": '["ysu", "nsu"]',
                        "volumeNum": 9000.0,
                    },
                ],
            }
        ]
        sel = bsa.select_crypto_iv_candidate_markets(raw_events, now_ts)
        sel_ids = [m["id"] for m in sel]
        self.assertEqual(sel_ids, ["m_btc_ok", "m_xrp_exp_ok", "m_sol_rng_ok", "m_hype_exp_ok"])
        self.assertEqual(sel[1]["endDate"], end_2d)

    def test_02_belly_and_ladder_rebalancer_prevents_90_slot_btc_eth_crowding_and_round_robins_short_tte_alts(self) -> None:
        now_ts = datetime(2026, 12, 16, 2, 30, 0, tzinfo=timezone.utc).timestamp()
        short_iso = datetime.fromtimestamp(now_ts + 1.5 * 86400.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        long_iso = datetime.fromtimestamp(now_ts + 8.0 * 86400.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        pool = []
        # 45 short-TTE BTC/ETH markets ($30k-$74k vol) + 75 long-TTE BTC/ETH markets ($80k-$154k vol!)
        for i in range(45):
            pool.append({
                "id": f"btc_short_{i}",
                "question": f"Will the price of Bitcoin be above ${40000 + i * 500:,} on December 17?",
                "endDate": short_iso,
                "volumeNum": 74000.0 - i * 500.0,
            })
        for i in range(75):
            pool.append({
                "id": f"eth_long_{i}",
                "question": f"Will the price of Ethereum be above ${1200 + i * 25:,} on December 24?",
                "endDate": long_iso,
                "volumeNum": 154000.0 - i * 500.0,
            })
        # Lower-volume ($400-$2,500) short-TTE Deribit-USDC altcoins across SOL, XRP, HYPE, AVAX + $0-vol ghosts
        for c_idx, (coin_lbl, base_k) in enumerate((("Solana", 50), ("XRP", 0.70), ("Hyperliquid", 55), ("Avalanche", 5.0))):
            for j in range(6):
                strike_s = f"{base_k + j * (0.05 if base_k < 2 else 2):.2f}".rstrip("0").rstrip(".")
                pool.append({
                    "id": f"alt_{coin_lbl.lower()}_{j}",
                    "question": f"Will the price of {coin_lbl} be above ${strike_s} on December 17?",
                    "endDate": short_iso,
                    "volumeNum": 2500.0 - c_idx * 100.0 - j * 250.0,
                })
            pool.append({
                "id": f"alt_zero_{coin_lbl.lower()}",
                "question": f"Will the price of {coin_lbl} be above ${base_k * 2} on December 17?",
                "endDate": short_iso,
                "volumeNum": 0.0,
            })

        bsa.prioritize_and_cap_crypto_belly_and_ladder_markets(pool, now_ts, cap=90)
        self.assertEqual(len(pool), 90)
        # Slot 0 remains the highest-volume short-TTE major (not displaced by 8-day $154k ETH!)
        self.assertEqual(pool[0]["id"], "btc_short_0")

        # Fast-refresh slice [:44] (crypto_lad_toks[:88]) must hold 14 round-robin positive-vol short-TTE alts
        fast_44 = pool[:44]
        fast_alt_coins = []
        for m in fast_44:
            pdc = bsa._parse_deribit_crypto_market(m["question"])
            self.assertIsNotNone(pdc)
            tte = (bsa.parse_iso_ts(m["endDate"]) - now_ts) / 86400.0
            self.assertLessEqual(tte, 3.60)
            self.assertGreater(m["volumeNum"], 0.0)
            if pdc[0] in ("SOL", "XRP", "HYPE", "AVAX"):
                fast_alt_coins.append(pdc[0])
        self.assertEqual(len(fast_alt_coins), 14)
        for c in ("SOL", "XRP", "HYPE", "AVAX"):
            self.assertGreaterEqual(fast_alt_coins.count(c), 3, f"Expected round-robin coverage for {c}")

        # Full-cycle hydrated slice [:75] (crypto_lad_toks[:150]) holds all 24 positive-vol alts and 0 zero-vol ghosts
        hyd_75_ids = {m["id"] for m in pool[:75]}
        self.assertEqual(sum(1 for i in hyd_75_ids if i.startswith("alt_") and not i.startswith("alt_zero_")), 24)
        self.assertEqual(sum(1 for i in hyd_75_ids if i.startswith("alt_zero_")), 0)

    def test_03_t2c_iv_and_barrier_rebalancers_preserve_caps_and_zero_alt_backward_compat(self) -> None:
        now_ts = datetime(2026, 12, 16, 2, 30, 0, tzinfo=timezone.utc).timestamp()
        short_iso = datetime.fromtimestamp(now_ts + 1.2 * 86400.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        long_iso = datetime.fromtimestamp(now_ts + 9.0 * 86400.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        # 1) Zero-alt backward-compatibility check (matching test_pcl159 question-less dicts)
        legacy_bar = [
            {"id": f"long_{i}", "endDate": long_iso, "volumeNum": 50000.0 - i * 100.0}
            for i in range(65)
        ] + [
            {"id": "short_1", "endDate": short_iso, "volumeNum": 18000.0},
            {"id": "short_2", "endDate": short_iso, "volumeNum": 12000.0},
        ]
        bsa.prioritize_and_cap_crypto_barrier_markets(legacy_bar, now_ts, cap=60)
        self.assertEqual(len(legacy_bar), 60)
        self.assertEqual([legacy_bar[0]["id"], legacy_bar[1]["id"]], ["short_1", "short_2"])

        # 2) Barrier pool with 30 short-TTE BTC/ETH barriers + 8 short-TTE SOL/XRP barriers
        bar_mix = [
            {
                "id": f"btc_bar_{i}",
                "question": f"Will Bitcoin dip to ${40000 - i * 500:,} on December 17?",
                "endDate": short_iso,
                "volumeNum": 30000.0 - i * 200.0,
            }
            for i in range(30)
        ] + [
            {
                "id": f"sol_bar_{i}",
                "question": f"Will Solana dip to ${50 - i * 2} on December 17?",
                "endDate": short_iso,
                "volumeNum": 1500.0 - i * 100.0,
            }
            for i in range(4)
        ] + [
            {
                "id": f"xrp_bar_{i}",
                "question": f"Will XRP dip to ${0.70 - i * 0.05:.2f} on December 17?",
                "endDate": short_iso,
                "volumeNum": 1200.0 - i * 100.0,
            }
            for i in range(4)
        ]
        bsa.prioritize_and_cap_crypto_barrier_markets(bar_mix, now_ts, cap=60)
        fast_20_ids = [m["id"] for m in bar_mix[:20]]
        self.assertEqual(fast_20_ids[0], "btc_bar_0")
        self.assertEqual(sum(1 for x in fast_20_ids if x.startswith(("sol_bar_", "xrp_bar_"))), 6)

    def test_04_eval_t2c_prices_xrp_and_sol_expiry_digitals_while_blocking_alt_touch_barriers(self) -> None:
        now_ts = datetime(2026, 12, 16, 2, 30, 0, tzinfo=timezone.utc).timestamp()
        end_iso = datetime.fromtimestamp(now_ts + 2.6 * 86400.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        # Sub-$10 precision check in evaluate_t2c_deribit_iv_crypto_no
        nb_xrp = _mk_book("nx_90", 0.959, 0.989, now_ts, sz=300.0)
        cand_direct = evaluate_t2c_deribit_iv_crypto_no(
            market_id="7747426",
            asset="XRP",
            question="Will the price of XRP be above $0.90 on December 18?",
            spot=0.7434,
            strike=0.90,
            iv_annual=0.779,
            tte_days=2.60,
            direction="UP",
            is_expiry_digital=True,
            no_book=nb_xrp,
            volume_usd=2416.0,
            fees_enabled=True,
            fee_type="crypto_fees_v2",
        )
        self.assertIsNotNone(cand_direct)
        assert cand_direct is not None
        self.assertEqual(cand_direct["execution_mode"], "POST_ONLY_MAKER")
        self.assertEqual(cand_direct["spot"], 0.7434)
        self.assertEqual(cand_direct["strike"], 0.9)
        self.assertGreater(cand_direct["edge_bps"], 300.0)

        m_xrp_exp = {
            "id": "7747426",
            "conditionId": "0x" + "ab" * 32,
            "question": "Will the price of XRP be above $0.90 on December 18?",
            "endDate": end_iso,
            "clobTokenIds": json.dumps(["yx_90", "nx_90"]),
            "outcomes": json.dumps(["Yes", "No"]),
            "volumeNum": 2416.0,
            "feesEnabled": True,
            "feeType": "crypto_fees_v2",
            "negRisk": False,
            "_event_id": "ev_xrp_18",
        }
        m_sol_touch = {
            "id": "7747999",
            "conditionId": "0x" + "cd" * 32,
            "question": "Will Solana reach $80 on December 18?",
            "endDate": end_iso,
            "clobTokenIds": json.dumps(["ys_80", "ns_80"]),
            "outcomes": json.dumps(["Yes", "No"]),
            "volumeNum": 8000.0,
            "feesEnabled": True,
            "feeType": "crypto_fees_v2",
            "negRisk": False,
            "_event_id": "ev_sol_bar",
        }
        der_snap = {
            "XRP": {"spot": 0.7434, "options": [(2.6, 0.90, 0.779)]},
            "SOL": {"spot": 55.35, "options": [(2.6, 80.0, 0.80)]},
        }
        books = {
            "yx_90": _mk_book("yx_90", 0.011, 0.041, now_ts),
            "nx_90": nb_xrp,
            "ys_80": _mk_book("ys_80", 0.04, 0.06, now_ts),
            "ns_80": _mk_book("ns_80", 0.94, 0.96, now_ts),
        }

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            arena = bsa.BarbellShadowArena(out_dir=td_p, nav_usd=1000.0)
            arena._eval_t2c_iv_and_t3a_market(
                m_xrp_exp,
                eid="ev_xrp_18",
                books=books,
                deribit_snap=der_snap,
                hrrr_max_c={},
                now_ts=now_ts,
            )
            arena._eval_t2c_iv_and_t3a_market(
                m_sol_touch,
                eid="ev_sol_bar",
                books=books,
                deribit_snap=der_snap,
                hrrr_max_c={},
                now_ts=now_ts,
            )
            arena._persist_live_fair_probs(now_ts)
            fp_doc = json.loads(arena.fair_probs_path.read_text(encoding="utf-8"))
            self.assertIn("7747426", fp_doc["markets"])
            self.assertEqual(fp_doc["markets"]["7747426"]["track_id"], "T2C_DERIBIT_IV_AND_MACRO_LADDERS")
            # Touch barrier on SOL must NOT be priced or quoted by T2C!
            self.assertNotIn("7747999", fp_doc.get("markets", {}))
            self.assertNotIn("7747999", fp_doc.get("markets_by_track", {}))
            t2c_rqs = arena.state["tracks"]["T2C_DERIBIT_IV_AND_MACRO_LADDERS"]["resting_quotes"]
            self.assertIn("2C_Q_7747426_NO", t2c_rqs)
            self.assertNotIn("2C_Q_7747999_NO", t2c_rqs)

            sig_lines = [
                json.loads(ln)
                for ln in (td_p / "live_graduated_signals.jsonl").read_text(encoding="utf-8").splitlines()
                if ln.strip()
            ]
            xrp_sigs = [s for s in sig_lines if s.get("market_id") == "7747426"]
            self.assertEqual(len(xrp_sigs), 1)
            self.assertEqual(xrp_sigs[0]["asset"], "XRP")
            self.assertEqual(xrp_sigs[0]["execution_mode"], "POST_ONLY_MAKER")
            self.assertEqual([s for s in sig_lines if s.get("market_id") == "7747999"], [])

    def test_05_fast_refresh_deduplicates_overlapping_ladder_and_iv_crypto_pool_markets(self) -> None:
        now_ts = datetime(2026, 12, 16, 2, 30, 0, tzinfo=timezone.utc).timestamp()
        end_iso = datetime.fromtimestamp(now_ts + 1.5 * 86400.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        dup_mkt = {
            "id": "7747426",
            "question": "Will the price of XRP be above $0.90 on December 18?",
            "endDate": end_iso,
            "clobTokenIds": json.dumps(["yx_90", "nx_90"]),
            "outcomes": json.dumps(["Yes", "No"]),
            "volumeNum": 2416.0,
            "_event_id": "ev_xrp_18",
        }
        books = {
            "yx_90": _mk_book("yx_90", 0.011, 0.041, now_ts),
            "nx_90": _mk_book("nx_90", 0.959, 0.989, now_ts),
        }
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            arena._deribit_cache = (now_ts, {"XRP": {"spot": 0.7434, "options": [(1.5, 0.90, 0.779)]}})
            arena._kalshi_cache = (now_ts, {"price": [{"dummy": 1}]})
            arena._last_live_refresh_ctx = {
                "saved_ts": now_ts,
                "live_open_tokens": [],
                "live_tokens": ["yx_90", "nx_90"],
                # Simulate duplicate market appearing in crypto_pool list
                "crypto_pool": [dup_mkt, dict(dup_mkt)],
                "extra_crypto_mkts": [dict(dup_mkt)],
                "crypto_barrier_markets": [],
                "extra_crypto_bar_mkts": [],
            }
            t4c_calls: list[str] = []
            t2c_calls: list[str] = []
            orig_4c = arena._eval_t4c_midrange_deribit_market
            orig_2c = arena._eval_t2c_iv_and_t3a_market
            with (
                mock.patch.object(
                    arena,
                    "_active_promoted_live_tracks",
                    return_value=frozenset({"T4C_MIDRANGE_DERIBIT_IV_SKEW", "T2C_DERIBIT_IV_AND_MACRO_LADDERS"}),
                ),
                mock.patch.object(
                    arena,
                    "_eval_t4c_midrange_deribit_market",
                    side_effect=lambda m, **kw: (t4c_calls.append(str(m.get("id"))), orig_4c(m, **kw))[1],
                ),
                mock.patch.object(
                    arena,
                    "_eval_t2c_iv_and_t3a_market",
                    side_effect=lambda m, **kw: (t2c_calls.append(str(m.get("id"))), orig_2c(m, **kw))[1],
                ),
            ):
                res = arena.run_live_fast_refresh(books_override=books)
            self.assertTrue(res.get("fast_refresh"))
            self.assertEqual(t4c_calls, ["7747426"])
            self.assertEqual(t2c_calls, ["7747426"])

    def test_06_gamma_crypto_ev_queries_cover_200_events_in_two_calls_and_pure_lf_invariants(self) -> None:
        bsa_bytes = (REPO_ROOT / "scripts" / "barbell_shadow_arena.py").read_bytes()
        strat_bytes = (REPO_ROOT / "src" / "directional_alpha" / "barbell_shadow_strategies.py").read_bytes()
        this_bytes = Path(__file__).read_bytes()
        self.assertNotIn(b"\r\n", bsa_bytes)
        self.assertNotIn(b"\r\n", strat_bytes)
        self.assertNotIn(b"\r\n", this_bytes)
        bsa_txt = bsa_bytes.decode("utf-8")
        self.assertIn("tag_slug=crypto&limit=100&order=volume24hr&ascending=false", bsa_txt)
        self.assertIn("tag_slug=crypto&limit=100&offset=100&order=volume24hr&ascending=false", bsa_txt)

    def test_07_adversarial_p1_1_and_p1_2_long_tte_non_deribit_and_zero_vol_never_displace_short_tte_in_fast_block(self) -> None:
        now_ts = datetime(2026, 12, 16, 2, 30, 0, tzinfo=timezone.utc).timestamp()
        short_iso = datetime.fromtimestamp(now_ts + 1.2 * 86400.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        long_iso = datetime.fromtimestamp(now_ts + 9.0 * 86400.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        pool = []
        # 36 positive-vol short-TTE BTC markets + 10 $0-vol short-TTE BTC ghosts
        for i in range(36):
            pool.append({
                "id": f"btc_s_{i}",
                "question": f"Will the price of Bitcoin be above ${42000 + i * 250:,} on December 17?",
                "endDate": short_iso,
                "volumeNum": 50000.0 - i * 200.0,
            })
        for i in range(10):
            pool.append({
                "id": f"btc_zero_{i}",
                "question": f"Will the price of Bitcoin be above ${70000 + i * 500:,} on December 17?",
                "endDate": short_iso,
                "volumeNum": 0.0,
            })
        # 12 positive-vol short-TTE SOL/XRP markets + 20 high-vol 9d SOL/HYPE markets + 15 high-vol DOGE/BNB/SUI/TRX markets
        for i in range(12):
            coin_l = "Solana" if i % 2 == 0 else "XRP"
            strike_l = 55 + i if i % 2 == 0 else round(0.70 + i * 0.02, 2)
            pool.append({
                "id": f"alt_s_{i}",
                "question": f"Will the price of {coin_l} be above ${strike_l} on December 17?",
                "endDate": short_iso,
                "volumeNum": 1800.0 - i * 50.0,
            })
        for i in range(20):
            pool.append({
                "id": f"alt_long_{i}",
                "question": f"Will the price of Hyperliquid be above ${60 + i} on December 25?",
                "endDate": long_iso,
                "volumeNum": 25000.0 - i * 100.0,
            })
        for i, nl_coin in enumerate(("Dogecoin", "BNB", "Sui", "TRX")):
            for j in range(4):
                pool.append({
                    "id": f"nonder_{nl_coin.lower()}_{j}",
                    "question": f"Will the price of {nl_coin} be above ${1 + j} on December 17?",
                    "endDate": short_iso,
                    "volumeNum": 95000.0 - j * 1000.0,
                })

        bsa.prioritize_and_cap_crypto_belly_and_ladder_markets(pool, now_ts, cap=90)
        fast_44_ids = [m["id"] for m in pool[:44]]
        # Fast-refresh 44 slots must be 100% live-eligible short-TTE positive-vol Deribit markets (32 BTC + 12 SOL/XRP)
        self.assertEqual(len(fast_44_ids), 44)
        self.assertTrue(all(x.startswith(("btc_s_", "alt_s_")) for x in fast_44_ids), fast_44_ids)
        self.assertEqual(sum(1 for x in fast_44_ids if x.startswith("alt_s_")), 12)
        self.assertEqual(sum(1 for x in fast_44_ids if x.startswith(("alt_long_", "nonder_", "btc_zero_"))), 0)

    def test_08_adversarial_p1_3_drop_below_fall_below_and_dual_dollar_touch_barriers_blocked_from_expiry(self) -> None:
        now_ts = datetime(2026, 12, 16, 2, 30, 0, tzinfo=timezone.utc).timestamp()
        end_2d = datetime.fromtimestamp(now_ts + 2.0 * 86400.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        for q_bar in (
            "Will XRP drop below $0.60 by December 18?",
            "Will Solana fall below $50 in December?",
            "Will Solana hits $80 by December 18?",
            "Will XRP reach $0.80 to $0.90 by December 18?",
        ):
            pa = bsa.parse_altcoin_question(q_bar)
            self.assertIsNotNone(pa, q_bar)
            assert pa is not None
            self.assertFalse(pa[4], f"Touch barrier leaked as expiry digital: {q_bar} -> {pa}")
        evs = [{
            "id": "ev_bar_leak",
            "endDate": end_2d,
            "markets": [
                {
                    "id": "m_drop",
                    "question": "Will XRP drop below $0.60 by December 18?",
                    "endDate": end_2d,
                    "outcomePrices": '["0.05", "0.95"]',
                    "outcomes": '["Yes", "No"]',
                    "clobTokenIds": '["yd", "nd"]',
                    "volumeNum": 9000.0,
                },
                {
                    "id": "m_fall",
                    "question": "Will Solana fall below $45 by December 18?",
                    "endDate": end_2d,
                    "outcomePrices": '["0.05", "0.95"]',
                    "outcomes": '["Yes", "No"]',
                    "clobTokenIds": '["yf", "nf"]',
                    "volumeNum": 9000.0,
                },
            ],
        }]
        self.assertEqual(bsa.select_crypto_iv_candidate_markets(evs, now_ts), [])
        self.assertEqual(bsa.select_crypto_belly_and_ladder_markets(evs, now_ts), [])

    def test_09_adversarial_p1_4_sub12h_held_live_altcoin_refreshes_fair_prob_across_t9k_extra_and_weekly_gap(self) -> None:
        now_ts = datetime(2026, 12, 16, 11, 0, 0, tzinfo=timezone.utc).timestamp()
        # Test BOTH sub-12h (6h = 0.25d) AND mid-horizon (18h = 0.75d >= 0.50d with L2 books present)
        # where Deribit XRP_USDC weekly option is 3.2d away (|3.2-0.75|/1.0 = 2.45 > 1.5, <= 5.25)!
        xrp_snap = {"spot": 0.7434, "options": [(3.2, 0.75, 0.78), (3.2, 0.80, 0.76), (3.2, 0.85, 0.79)]}
        self.assertIsNone(bsa.lookup_deribit_iv(xrp_snap, 0.80, 0.25))
        self.assertIsNone(bsa.lookup_deribit_iv(xrp_snap, 0.80, 0.75))
        self.assertIsNotNone(bsa.lookup_deribit_iv(xrp_snap, 0.80, 0.25, max_t_dist=5.25))
        self.assertIsNotNone(bsa.lookup_deribit_iv(xrp_snap, 0.80, 0.75, max_t_dist=5.25))

        for hrs_rem in (6.0, 18.0):
            end_iso = datetime.fromtimestamp(now_ts + hrs_rem * 3600.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            held_xrp = {
                "id": "7705799",
                "question": "Will the price of XRP be above $0.80 on December 16?",
                "endDate": end_iso,
                "clobTokenIds": json.dumps(["yx_h", "nx_h"]),
                "outcomes": json.dumps(["Yes", "No"]),
                "volumeNum": 3200.0,
                "_event_id": "ev_xrp_16",
            }
            books = {
                "yx_h": _mk_book("yx_h", 0.04, 0.06, now_ts),
                "nx_h": _mk_book("nx_h", 0.94, 0.96, now_ts),
            }
            with tempfile.TemporaryDirectory() as td:
                arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
                arena._deribit_cache = (now_ts, {"XRP": xrp_snap})
                arena._kalshi_cache = (now_ts, {"price": [{"dummy": 1}]})
                arena._last_live_refresh_ctx = {
                    "saved_ts": now_ts,
                    "live_open_tokens": ["yx_h", "nx_h"],
                    "live_tokens": ["yx_h", "nx_h"],
                    "crypto_pool": [],
                    "extra_crypto_mkts": [],
                    "t9k_extra_mkts": [held_xrp],
                    "crypto_barrier_markets": [],
                    "extra_crypto_bar_mkts": [],
                }
                with (
                    mock.patch.object(bsa.time, "time", return_value=now_ts),
                    mock.patch.object(
                        arena,
                        "_active_promoted_live_tracks",
                        return_value=frozenset({"T4C_MIDRANGE_DERIBIT_IV_SKEW", "T2C_DERIBIT_IV_AND_MACRO_LADDERS"}),
                    ),
                    mock.patch.object(
                        arena,
                        "_load_live_open_and_quoted_market_and_token_ids",
                        return_value=(frozenset({"7705799"}), frozenset(), ("yx_h", "nx_h")),
                    ),
                    mock.patch.object(
                        arena,
                        "_load_live_open_market_and_token_ids",
                        return_value=(frozenset({"7705799"}), ("yx_h", "nx_h")),
                    ),
                ):
                    res = arena.run_live_fast_refresh(books_override=books)
                self.assertTrue(res.get("fast_refresh"))
                fp_doc = json.loads(arena.fair_probs_path.read_text(encoding="utf-8"))
                self.assertIn("7705799", fp_doc.get("markets_by_track", {}), f"hrs_rem={hrs_rem}")
                self.assertIn("T4C_MIDRANGE_DERIBIT_IV_SKEW", fp_doc["markets_by_track"]["7705799"])
                self.assertIn("T2C_DERIBIT_IV_AND_MACRO_LADDERS", fp_doc["markets_by_track"]["7705799"])
                # Held-position fallback mode must NOT emit new entry signals when max_t_dist > 1.5
                self.assertFalse((Path(td) / "live_graduated_signals.jsonl").exists(), f"hrs_rem={hrs_rem}")

    def test_10_adversarial_p1_5_and_p2_1_avax_range_spot_delta_and_manifest_permission_gate(self) -> None:
        import scripts.bundle_polymarket_full_codebase as bpfc
        import scripts.deploy_polymarket_live as dpl
        from src.paa_os.permissions import PermissionGate
        from src.polymarket_research.stage_c_zero_loss_velocity import resolve_non_r0_macro_factor_direction

        now_ts = datetime(2026, 12, 16, 2, 30, 0, tzinfo=timezone.utc).timestamp()
        end_iso = datetime.fromtimestamp(now_ts + 2.0 * 86400.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        m_avax_rng = {
            "id": "7748888",
            "conditionId": "0x" + "ef" * 32,
            "question": "Will the price of Avalanche be between $8 and $10 on December 18?",
            "endDate": end_iso,
            "clobTokenIds": json.dumps(["ya_r", "na_r"]),
            "outcomes": json.dumps(["Yes", "No"]),
            "volumeNum": 3500.0,
            "feesEnabled": True,
            "feeType": "crypto_fees_v2",
            "negRisk": True,
            "_event_id": "ev_avax_18",
        }
        der_snap = {"AVAX": {"spot": 5.556, "options": [(2.0, 8.0, 0.85), (2.0, 9.0, 0.88), (2.0, 10.0, 0.90)]}}
        books = {
            "ya_r": _mk_book("ya_r", 0.03, 0.06, now_ts),
            "na_r": _mk_book("na_r", 0.94, 0.97, now_ts),
        }
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            arena = bsa.BarbellShadowArena(out_dir=td_p, nav_usd=1000.0)
            arena._eval_t2c_iv_and_t3a_market(
                m_avax_rng,
                eid="ev_avax_18",
                books=books,
                deribit_snap=der_snap,
                hrrr_max_c={},
                now_ts=now_ts,
            )
            sigs = [
                json.loads(ln)
                for ln in (td_p / "live_graduated_signals.jsonl").read_text(encoding="utf-8").splitlines()
                if ln.strip()
            ]
            self.assertEqual(len(sigs), 1)
            self.assertAlmostEqual(float(sigs[0]["spot"]), 5.556, places=3)
            # With spot_by_asset={} (no AVAX SHM recorder), embedded spot=5.556 < strike=8.0 classifies BUY NO as DOWN!
            fac, mdir = resolve_non_r0_macro_factor_direction(
                sigs[0], spot_by_asset={}
            )
            self.assertEqual((fac, mdir), ("CRYPTO_BETA", "DOWN"))

        rel = "tests/test_pcl191_deribit_altcoin_selector_and_t2c_parity.py"
        self.assertIn(rel, dpl.DEPLOY_MANIFEST)
        self.assertIn(rel, dpl.LOCAL_DEPLOYED_MODELS_QA_GATE)
        self.assertIn(rel, [p for p, _ in bpfc.HARVESTER_TEST_MODULES])
        ok_pg, viol_pg = PermissionGate().inspect_candidate_diff(
            [
                "scripts/barbell_shadow_arena.py",
                "src/directional_alpha/barbell_shadow_strategies.py",
                rel,
                "POLICY_CHANGE_LEDGER.md",
                "ops/autonomy/POLICY_CHANGE_LEDGER.md",
            ],
            "",
        )
        self.assertTrue(ok_pg, viol_pg)
        self.assertEqual(viol_pg, [])
        self.assertEqual(
            (REPO_ROOT / "POLICY_CHANGE_LEDGER.md").read_bytes(),
            (REPO_ROOT / "ops" / "autonomy" / "POLICY_CHANGE_LEDGER.md").read_bytes(),
        )


if __name__ == "__main__":
    unittest.main()
