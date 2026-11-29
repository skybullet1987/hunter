"""
Unit & Integration Tests for Universal Polymarket Directional Market Discovery
(`tests/test_directional_alpha_universe.py`).

Compatible with both `.venv` Python 3.12 (`orjson`) and LibreOffice stdlib Python 3.12 (`unittest`).
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

import json
import sys
import unittest
from pathlib import Path
from typing import Any, Optional, Tuple
import urllib.parse

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.append(str(SRC_DIR))

from directional_alpha.universe_discovery import (  # noqa: E402
    CANONICAL_CATEGORIES,
    COMPUTATIONAL_DEPRIORITIZATION_CODES,
    KMIA_D001_FROZEN_MARKET_IDS,
    PERMANENT_EXCLUSION_CODES,
    PublicPolymarketDiscoveryClient,
    build_directional_market_record,
    classify_market_taxonomy,
    compute_polymarket_taker_fee_metrics,
    discover_full_directional_universe,
    extract_contract_semantics,
)


FIXED_NOW_TS = 1794495600.0  # 2026-11-12T15:00:00Z


def _valid_cid(idx: int) -> str:
    return "0x" + f"{idx:064x}"


class TestDirectionalUniverseDiscovery(unittest.TestCase):
    def test_host_allowlist_blocks_non_polymarket_domains(self) -> None:
        client = PublicPolymarketDiscoveryClient(
            requester_override=lambda m, u, b: (200, {})
        )
        try:
            st, _ = client.request_json("GET", "https://gamma-api.polymarket.com/events/keyset?limit=25")
            self.assertEqual(st, 200)
            with self.assertRaises(ValueError):
                client.request_json("GET", "https://api.binance.com/api/v3/ping")
            with self.assertRaises(ValueError):
                client.request_json("POST", "https://evil.example.com/books", json_body=[])
        finally:
            client.close()

    def test_unrestricted_ten_category_and_dynamic_symbol_taxonomy(self) -> None:
        cases = [
            (["crypto"], "btc-15m", "btc-up-or-down-15m", "BTC 15m", "Bitcoin up in 15 min?", "crypto_15_min", "crypto", "crypto_subhourly_5m_15m", "BTC"),
            (["crypto"], "hype-strike", "hyperliquid-above-50", "HYPE", "Will Hyperliquid ($HYPE) trade above $50?", "crypto_fees_v2", "crypto", "crypto_strike_threshold", "HYPE"),
            (["crypto"], "alt-launch", "render-token-hit-20", "Altcoin", "Will $RNDR reach $20 this month?", "crypto_fees_v2", "crypto", "crypto_strike_threshold", "RNDR"),
            (["sports", "nba"], "nba-lal-bos", "nba-lal-bos-spread", "Lakers vs Celtics", "Lakers -4.5 spread vs Celtics?", "sports_fees_v3", "sports", "sports_spread_handicap", "NBA"),
            (["sports", "soccer"], "epl-ars-che", "epl-ars-che-exact-score-2-1", "Arsenal vs Chelsea", "Exact score 2-1?", "sports_fees_v3", "sports", "sports_exact_score_margin", "SOCCER"),
            (["politics"], "us-midterms", "gop-win-senate-2026", "2026 Senate", "Will Republicans control the US Senate?", "politics_fees", "politics", "politics_us_election", "US_ELECTIONS"),
            (["politics"], "uk-pm", "next-uk-prime-minister", "UK Politics", "Will Labour win the next UK parliament election?", "politics_fees", "politics", "politics_global_election", "GLOBAL_ELECTIONS"),
            (["economics"], "us-cpi-nov", "us-cpi-above-3pct", "US CPI", "Will US CPI inflation exceed 3.0% YoY?", "economics_fees", "economics_macro", "macro_inflation_cpi_pce", "INFLATION_PRICES"),
            (["fed"], "fomc-dec", "fed-cut-25bps-dec", "Fed Rates", "Will the Fed cut interest rates by 25 bps at FOMC?", "economics_fees", "economics_macro", "macro_central_bank_rates", "CENTRAL_BANKS"),
            (["finance"], "nvda-earnings", "nvda-q3-eps-beat", "NVDA Earnings", "Will Nvidia beat Q3 quarterly EPS estimates?", "finance_prices_fees", "finance", "finance_earnings_revenue", "EARNINGS"),
            (["weather"], "miami-high-temp", "highest-temperature-in-miami-kmia", "Miami Temp", "Highest temperature in Miami (KMIA) between 82-83F?", "weather_fees", "weather", "weather_daily_temperature_bucket", "MIAMI_KMIA"),
            (["geopolitics"], "ukraine-truce", "russia-ukraine-ceasefire-2026", "Ukraine", "Russia-Ukraine ceasefire before Dec 31?", "zero_fee", "geopolitics", "geopolitics_conflict_ceasefire", "GEOPOLITICS"),
            (["ai"], "frontier-llm", "gpt6-chatbot-arena-1", "AI Arena", "Will OpenAI GPT hold #1 on LMSYS Chatbot Arena?", "tech_fees", "tech_ai", "tech_ai_models_benchmarks", "AI_MODELS"),
            (["culture"], "elon-tweets", "elon-musk-tweets-nov", "Elon X Posts", "Elon Musk # of tweets on X between 100 and 120?", "culture_fees", "culture_entertainment", "culture_social_tweet_counts", "SOCIAL_TWEETS"),
            (["science"], "starship-flight", "spacex-starship-orbital-catch", "SpaceX", "Will SpaceX Starship complete booster catch?", "tech_fees", "science", "science_space_aerospace", "SPACE_AEROSPACE"),
        ]
        seen_cats = set()
        for tags, ev_slug, m_slug, title, q, ft, exp_cat, exp_sub, exp_ent in cases:
            cat, sub, ent = classify_market_taxonomy(
                tags=tags,
                event_slug=ev_slug,
                market_slug=m_slug,
                event_title=title,
                question=q,
                fee_type=ft,
                start_ts=FIXED_NOW_TS - 3600,
                end_ts=FIXED_NOW_TS + 86400,
                now_ts=FIXED_NOW_TS,
            )
            self.assertEqual(cat, exp_cat, msg=q)
            self.assertEqual(sub, exp_sub, msg=q)
            self.assertEqual(ent, exp_ent, msg=q)
            seen_cats.add(cat)
        self.assertEqual(seen_cats, set(CANONICAL_CATEGORIES))

    def test_contract_semantics_and_negation_detection(self) -> None:
        pol1, neg1 = extract_contract_semantics("Will the Fed NOT cut rates in December?", "", ["Yes", "No"])
        self.assertEqual(pol1, "NEGATED_EVENT")
        self.assertTrue(neg1)

        pol2, neg2 = extract_contract_semantics("Bitcoin Up or Down on Nov 13?", "", ["Up", "Down"])
        self.assertEqual(pol2, "UP_OR_HIGHER")
        self.assertFalse(neg2)

        pol3, neg3 = extract_contract_semantics("Will ETH dip below $2,400 this week?", "", ["Yes", "No"])
        self.assertEqual(pol3, "BELOW_OR_UNDER_THRESHOLD")
        self.assertFalse(neg3)

        pol4, neg4 = extract_contract_semantics("Highest temperature in NYC between 54 and 55F?", "54-55F", ["Yes", "No"])
        self.assertEqual(pol4, "INTERIOR_BUCKET_OR_EXACT")
        self.assertFalse(neg4)

    def test_curved_taker_fee_math_and_no_vs_yes_asymmetry(self) -> None:
        # Zero fee contract
        fps0, by0, bn0 = compute_polymarket_taker_fee_metrics(
            mid_price=0.50,
            best_ask=0.51,
            best_bid=0.49,
            fees_enabled=False,
            fee_schedule_rate=0.0,
            fee_exponent=1.0,
            taker_base_fee_bps=0.0,
        )
        self.assertEqual((fps0, by0, bn0), (0.0, 0.0, 0.0))

        # Crypto v2 (`rate=0.07, exp=1.0`) at 50c ask: 0.07 * 0.25 = $0.0175/sh = 350 bps of $0.50 outlay
        fps50, by50, bn50 = compute_polymarket_taker_fee_metrics(
            mid_price=0.50,
            best_ask=0.50,
            best_bid=0.50,
            fees_enabled=True,
            fee_schedule_rate=0.07,
            fee_exponent=1.0,
            taker_base_fee_bps=1000.0,
        )
        self.assertAlmostEqual(fps50, 0.0175, places=6)
        self.assertAlmostEqual(by50, 350.0, places=1)
        self.assertAlmostEqual(bn50, 350.0, places=1)

        # Longshot YES at 8c (`best_ask=0.08`, `best_bid=0.08` => NO ask = `0.92`) on Politics (`rate=0.04`):
        # fee_ps = 0.04 * (0.08 * 0.92) = 0.002944.
        # YES bps = 0.002944 / 0.08 = 368.0 bps; NO bps = 0.002944 / 0.92 = 32.0 bps (>11x lower fee drag on NO!)
        fps_tail, by_tail, bn_tail = compute_polymarket_taker_fee_metrics(
            mid_price=0.08,
            best_ask=0.08,
            best_bid=0.08,
            fees_enabled=True,
            fee_schedule_rate=0.04,
            fee_exponent=1.0,
            taker_base_fee_bps=1000.0,
        )
        self.assertAlmostEqual(fps_tail, 0.002944, places=6)
        self.assertAlmostEqual(by_tail, 368.0, places=1)
        self.assertAlmostEqual(bn_tail, 32.0, places=1)
        self.assertGreater(by_tail / bn_tail, 11.0)

    def test_v2_fee_sentinel_1000_and_zero_fees_and_continuous_payouts(self) -> None:
        # RT-03a: `feeType == 'zero_fees'` with `feesEnabled=True` and `takerBaseFee=1000` must resolve to 0 fee
        rec_zf = build_directional_market_record(
            {
                "id": "770001",
                "conditionId": _valid_cid(770001),
                "question": "Russia-Ukraine ceasefire in 2026?",
                "slug": "russia-ukraine-ceasefire",
                "outcomes": '["Yes", "No"]',
                "clobTokenIds": '["991001", "991002"]',
                "active": True,
                "closed": False,
                "enableOrderBook": True,
                "acceptingOrders": True,
                "bestBid": 0.49,
                "bestAsk": 0.51,
                "liquidityNum": 25000.0,
                "volumeNum": 100000.0,
                "feesEnabled": True,
                "feeType": "zero_fees",
                "takerBaseFee": 1000,
                "feeSchedule": {"rate": 0.0, "exponent": 1, "takerOnly": True, "rebateRate": 0.0},
                "endDate": "2026-12-31T23:59:59Z",
            },
            now_ts=FIXED_NOW_TS,
        )
        self.assertFalse(rec_zf["fees_enabled"])
        self.assertEqual(rec_zf["fee_schedule_rate"], 0.0)
        self.assertEqual(rec_zf["taker_base_fee_bps"], 0.0)
        self.assertEqual(rec_zf["effective_taker_fee_per_share"], 0.0)
        self.assertEqual(rec_zf["effective_taker_fee_bps_on_yes"], 0.0)

        # RT-03b: Missing `feeSchedule` with CLOB `takerBaseFee=1000` V2 sentinel must NEVER treat 1000 as 10% flat fee!
        rec_sentinel = build_directional_market_record(
            {
                "id": "770002",
                "conditionId": _valid_cid(770002),
                "question": "Will Republicans win 2028 Presidential Election?",
                "slug": "us-presidential-election-2028-gop",
                "outcomes": '["Yes", "No"]',
                "clobTokenIds": '["992001", "992002"]',
                "active": True,
                "closed": False,
                "enableOrderBook": True,
                "acceptingOrders": True,
                "bestBid": 0.50,
                "bestAsk": 0.50,
                "liquidityNum": 50000.0,
                "volumeNum": 250000.0,
                "feesEnabled": True,
                "takerBaseFee": 1000,
                "endDate": "2028-11-07T23:59:59Z",
            },
            now_ts=FIXED_NOW_TS,
        )
        self.assertTrue(rec_sentinel["fees_enabled"])
        self.assertAlmostEqual(rec_sentinel["fee_schedule_rate"], 0.04, places=4)
        self.assertAlmostEqual(rec_sentinel["effective_taker_fee_per_share"], 0.01, places=5)
        self.assertLess(rec_sentinel["effective_taker_fee_bps_on_yes"], 250.0)

        # RT-04: Voided 50-50 contract settles at `settlement_payout_yes == 0.5`
        rec_void = build_directional_market_record(
            {
                "id": "770003",
                "conditionId": _valid_cid(770003),
                "question": "Postponed tennis match outcome?",
                "slug": "atp-match-voided",
                "outcomes": '["Player A", "Player B"]',
                "outcomePrices": '["0.5", "0.5"]',
                "clobTokenIds": '["993001", "993002"]',
                "active": False,
                "closed": True,
                "closedTime": "2026-11-11T18:00:00Z",
            },
            now_ts=FIXED_NOW_TS,
        )
        self.assertEqual(rec_void["resolved_outcome"], "SPLIT_50_50")
        self.assertEqual(rec_void["settlement_payout_yes"], 0.5)
        self.assertEqual(rec_void["exclusion_tier"], "RESOLVED_RESEARCH_UNIVERSE")

    def test_kmia_d001_lock_and_permanent_vs_computational_exclusion(self) -> None:
        for locked_mid in KMIA_D001_FROZEN_MARKET_IDS:
            rec_kmia = build_directional_market_record(
                {
                    "id": locked_mid,
                    "conditionId": _valid_cid(int(locked_mid)),
                    "question": "Highest temperature in Miami KMIA Nov 7?",
                    "outcomes": '["Yes", "No"]',
                    "clobTokenIds": '["111111111111111111111", "222222222222222222222"]',
                    "active": True,
                    "closed": False,
                    "enableOrderBook": True,
                    "acceptingOrders": True,
                    "umaResolutionStatus": "disputed",
                    "bestBid": 0.003,
                    "bestAsk": 0.049,
                    "liquidityNum": 500.0,
                    "endDate": "2026-11-08T05:00:00Z",
                },
                now_ts=FIXED_NOW_TS,
            )
            self.assertTrue(rec_kmia["is_kmia_d001_locked"])
            self.assertEqual(rec_kmia["exclusion_tier"], "PERMANENT_EXCLUSION")
            self.assertIn("PERM_KMIA_D001_PROTECTED_LOCK", rec_kmia["exclusion_reasons"])
            self.assertIn("PERM_UMA_DISPUTED_FROZEN", rec_kmia["exclusion_reasons"])
            self.assertEqual(rec_kmia["directional_opportunity_score"], 0.0)

        # Computationally deprioritized market (valid active contract, low liquidity $45, wide spread)
        rec_deprio = build_directional_market_record(
            {
                "id": "990001",
                "conditionId": _valid_cid(990001),
                "question": "Will minor soccer team win 4-3?",
                "slug": "epl-minor-exact-score-4-3",
                "outcomes": '["Yes", "No"]',
                "clobTokenIds": '["333333333333333333333", "444444444444444444444"]',
                "active": True,
                "closed": False,
                "enableOrderBook": True,
                "acceptingOrders": True,
                "bestBid": 0.02,
                "bestAsk": 0.28,
                "liquidityNum": 45.0,
                "volumeNum": 10.0,
                "createdAt": "2026-11-10T12:00:00Z",
                "endDate": "2026-11-15T12:00:00Z",
                "feesEnabled": True,
                "feeType": "sports_fees_v3",
                "feeSchedule": {"rate": 0.05, "exponent": 1, "takerOnly": True, "rebateRate": 0.15},
            },
            now_ts=FIXED_NOW_TS,
        )
        self.assertEqual(rec_deprio["exclusion_tier"], "COMPUTATIONAL_DEPRIORITIZATION")
        self.assertTrue(all(c in COMPUTATIONAL_DEPRIORITIZATION_CODES for c in rec_deprio["exclusion_reasons"]))
        self.assertTrue(all(c not in PERMANENT_EXCLUSION_CODES for c in rec_deprio["exclusion_reasons"]))
        self.assertIn("DEPRIO_SUB_100_USD_LIQUIDITY", rec_deprio["exclusion_reasons"])
        self.assertIn("DEPRIO_EXTREME_SPREAD_GT_20C", rec_deprio["exclusion_reasons"])

    def test_opportunity_score_favors_inefficiency_over_raw_mega_volume(self) -> None:
        # Candidate 1: Newly listed (<18h), tight 1c spread, multi-outcome NegRisk weather bucket ($8k liq, $12k vol24)
        rec_ineff = build_directional_market_record(
            {
                "id": "880001",
                "conditionId": _valid_cid(880001),
                "question": "Will highest temperature in NYC on Nov 13 be between 56-57F?",
                "slug": "highest-temperature-in-nyc-nov-13-56-57f",
                "outcomes": '["Yes", "No"]',
                "clobTokenIds": '["555555555555555555555", "666666666666666666666"]',
                "active": True,
                "closed": False,
                "enableOrderBook": True,
                "acceptingOrders": True,
                "negRisk": True,
                "bestBid": 0.09,
                "bestAsk": 0.10,
                "liquidityNum": 8500.0,
                "volume24hr": 12000.0,
                "volumeNum": 15000.0,
                "oneDayPriceChange": 0.06,
                "createdAt": "2026-11-11T22:00:00Z",
                "endDate": "2026-11-14T04:00:00Z",
                "feesEnabled": True,
                "feeType": "weather_fees",
                "feeSchedule": {"rate": 0.05, "exponent": 1, "takerOnly": True, "rebateRate": 0.25},
                "resolutionSource": "Weather Underground KNYC",
            },
            sibling_market_count=7,
            event_structure_type="MULTI_OUTCOME_NEGRISK",
            now_ts=FIXED_NOW_TS,
        )

        # Candidate 2: HFT-arbed 15m BTC candle with $500,000 volume and 7% fee curve at 50c
        rec_hft_btc = build_directional_market_record(
            {
                "id": "880002",
                "conditionId": _valid_cid(880002),
                "question": "Bitcoin Up or Down in next 15 minutes?",
                "slug": "btc-up-or-down-15m-test",
                "outcomes": '["Up", "Down"]',
                "clobTokenIds": '["777777777777777777777", "888888888888888888888"]',
                "active": True,
                "closed": False,
                "enableOrderBook": True,
                "acceptingOrders": True,
                "bestBid": 0.48,
                "bestAsk": 0.52,
                "liquidityNum": 60000.0,
                "volume24hr": 500000.0,
                "volumeNum": 500000.0,
                "createdAt": "2026-11-01T00:00:00Z",
                "endDate": "2026-11-12T15:15:00Z",
                "feesEnabled": True,
                "feeType": "crypto_15_min",
                "feeSchedule": {"rate": 0.07, "exponent": 1, "takerOnly": True, "rebateRate": 0.20},
                "resolutionSource": "Binance BTCUSDT",
            },
            sibling_market_count=1,
            event_structure_type="SINGLE_BINARY",
            now_ts=FIXED_NOW_TS,
        )

        self.assertGreater(rec_ineff["directional_opportunity_score"], 65.0)
        self.assertGreater(
            rec_ineff["directional_opportunity_score"],
            rec_hft_btc["directional_opportunity_score"] + 15.0,
        )

    def test_end_to_end_mocked_pagination_and_l2_enrichment(self) -> None:
        def fake_requester(method: str, url: str, body: Optional[bytes]) -> Tuple[int, Any]:
            parsed = urllib.parse.urlsplit(url)
            qs = urllib.parse.parse_qs(parsed.query)
            if parsed.path == "/sampling-markets":
                return 200, {
                    "data": [
                        {
                            "condition_id": _valid_cid(101),
                            "question_id": "101",
                            "market_slug": "fed-cut-dec",
                            "active": True,
                            "closed": False,
                            "accepting_orders": True,
                            "enable_order_book": True,
                            "taker_base_fee": 1000,
                            "maker_base_fee": 1000,
                            "minimum_order_size": 5,
                            "minimum_tick_size": 0.01,
                        }
                    ],
                    "next_cursor": "LTE=",
                }
            if parsed.path == "/events/keyset":
                if "after_cursor" not in qs:
                    return 200, {
                        "events": [
                            {
                                "id": "ev_1",
                                "slug": "fomc-dec-2026",
                                "title": "Fed December 2026 Rate Decision",
                                "tags": [{"slug": "fed"}, {"slug": "economics"}],
                                "active": True,
                                "closed": False,
                                "negRisk": True,
                                "markets": [
                                    {
                                        "id": "101",
                                        "conditionId": _valid_cid(101),
                                        "slug": "fed-cut-25bps-dec",
                                        "question": "Will the Fed cut rates by 25 bps in December?",
                                        "outcomes": '["Yes", "No"]',
                                        "clobTokenIds": '["101001", "101002"]',
                                        "outcomePrices": '["0.65", "0.35"]',
                                        "active": True,
                                        "closed": False,
                                        "enableOrderBook": True,
                                        "acceptingOrders": True,
                                        "bestBid": 0.64,
                                        "bestAsk": 0.66,
                                        "liquidityNum": 42000,
                                        "volume24hr": 18000,
                                        "volumeNum": 210000,
                                        "feesEnabled": True,
                                        "feeType": "economics_fees",
                                        "feeSchedule": {"rate": 0.05, "exponent": 1, "takerOnly": True, "rebateRate": 0.25},
                                        "createdAt": "2026-10-15T00:00:00Z",
                                        "endDate": "2026-12-18T19:00:00Z",
                                    }
                                ],
                            }
                        ],
                        "next_cursor": "CUR_PAGE_2",
                    }
                return 200, {"events": [], "next_cursor": ""}
            if parsed.path == "/events" and qs.get("closed") == ["true"]:
                if qs.get("offset") == ["0"] and "tag_slug" not in qs:
                    return 200, [
                        {
                            "id": "ev_closed_1",
                            "slug": "btc-above-90k-nov-10",
                            "title": "Bitcoin above $90k on Nov 10?",
                            "tags": [{"slug": "crypto"}],
                            "active": False,
                            "closed": True,
                            "markets": [
                                {
                                    "id": "202",
                                    "conditionId": _valid_cid(202),
                                    "slug": "btc-above-90k-nov-10",
                                    "question": "Bitcoin above $90,000 on Nov 10?",
                                    "outcomes": '["Yes", "No"]',
                                    "clobTokenIds": '["202001", "202002"]',
                                    "outcomePrices": '["0", "1"]',
                                    "active": False,
                                    "closed": True,
                                    "closedTime": "2026-11-10T23:59:59Z",
                                    "volumeNum": 120.0,
                                    "feesEnabled": True,
                                    "feeType": "crypto_fees_v2",
                                }
                            ],
                        }
                    ]
                return 200, []
            if parsed.path == "/books" and method == "POST":
                req_items = json.loads((body or b"[]").decode("utf-8"))
                out_books = []
                for item in req_items:
                    tid = item["token_id"]
                    if tid == "101001":
                        out_books.append(
                            {
                                "asset_id": "101001",
                                "bids": [{"price": "0.64", "size": "500"}],
                                "asks": [{"price": "0.65", "size": "400"}],
                            }
                        )
                return 200, out_books
            if parsed.path == "/fee-rate":
                return 200, {"base_fee": 1000}
            return 404, {}

        client = PublicPolymarketDiscoveryClient(requester_override=fake_requester)
        inv, summ = discover_full_directional_universe(
            client=client,
            closed_events_pages=2,
            closed_category_tag_pages=1,
            max_l2_sample_markets=10,
        )
        client.close()

        self.assertEqual(inv["total_records"], 2)
        by_id = {m["market_id"]: m for m in inv["markets"]}
        self.assertIn("101", by_id)
        self.assertIn("202", by_id)
        self.assertTrue(by_id["101"]["l2_sampled"])
        self.assertEqual(by_id["101"]["data_quality_flag"], "OBSERVED_CLOB_L2_AND_GAMMA")
        self.assertEqual(by_id["101"]["best_ask"], 0.65)
        self.assertEqual(by_id["202"]["exclusion_tier"], "RESOLVED_RESEARCH_UNIVERSE")
        self.assertEqual(by_id["202"]["resolved_outcome"], "No")
        self.assertEqual(summ["universe_overview"]["total_active_unclosed_markets"], 1)
        self.assertEqual(summ["universe_overview"]["total_resolved_research_markets_retained"], 1)

    def test_live_generated_universe_summary_if_present(self) -> None:
        summary_path = REPO_ROOT / "data" / "directional_alpha" / "universe_summary.json"
        if not summary_path.exists():
            self.skipTest("universe_summary.json not yet generated")
        doc = json.loads(summary_path.read_text(encoding="utf-8"))
        self.assertFalse(doc["sweep_truncated"])
        self.assertGreater(doc["universe_overview"]["total_active_unclosed_markets"], 50000)
        self.assertGreater(doc["universe_overview"]["total_resolved_research_markets_retained"], 1000)
        for cat in CANONICAL_CATEGORIES:
            self.assertIn(cat, doc["category_breakdown"])
            self.assertGreater(doc["category_breakdown"][cat]["active_markets"], 0, msg=f"Empty active category: {cat}")
        # Verify exact reconciliation: zero_fee + fee_enabled == total_active_unclosed_markets
        ov = doc["universe_overview"]
        self.assertEqual(
            ov["zero_fee_active_markets"] + ov["fee_enabled_active_markets"],
            ov["total_active_unclosed_markets"],
        )
        # Verify both KMIA D-001 disputed markets (`6707502`, `6707503`) are detected and permanently locked
        gov = doc["safety_and_governance_verification"]
        self.assertEqual(set(gov["kmia_d001_markets_observed_and_locked"]), set(KMIA_D001_FROZEN_MARKET_IDS))

    def test_permission_gate_candidate_diff_clean_across_owned_files(self) -> None:
        from paa_os.permissions import PermissionGate

        gate = PermissionGate()
        owned_code_and_doc_paths = [
            "src/directional_alpha/universe_discovery.py",
            "scripts/directional_alpha/run_universe_inventory.py",
            "tests/test_directional_alpha_universe.py",
            "docs/directional_alpha/A_DIRECTIONAL_MARKET_UNIVERSE_REPORT.md",
            "data/directional_alpha/universe_summary.json",
        ]
        diff_chunks = []
        changed_rel = []
        for rel in owned_code_and_doc_paths:
            fpath = REPO_ROOT / rel
            if not fpath.exists():
                continue
            changed_rel.append(rel)
            text = fpath.read_text(encoding="utf-8")
            plus_lines = "\n".join("+" + line for line in text.splitlines())
            diff_chunks.append(f"--- /dev/null\n+++ b/{rel}\n@@ -0,0 +1 @@\n{plus_lines}")
        synthetic_diff = "\n".join(diff_chunks)
        ok, violations = gate.inspect_candidate_diff(changed_rel, synthetic_diff)
        self.assertTrue(ok, msg=f"PermissionGate violations: {violations}")
        self.assertEqual(violations, [])


if __name__ == "__main__":
    unittest.main()
