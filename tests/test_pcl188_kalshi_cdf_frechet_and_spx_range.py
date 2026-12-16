"""PCL-188 regression tests for Kalshi partition Frechet CDF bounds and SPX range/inequality parsing."""

from __future__ import annotations

from pathlib import Path as _Path
import sys as _sys
import unittest
from unittest.mock import patch

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401, E402

from scripts import barbell_shadow_arena as arena
from scripts import deploy_polymarket_live as dep
from src.directional_alpha import barbell_shadow_strategies as bss


def _make_book(bid: float, ask: float, size: float = 500.0, token_id: str = "tok") -> bss.L2BookSnapshot:
    return bss.L2BookSnapshot(
        token_id=token_id,
        bids=[(bid, size)],
        asks=[(ask, size)],
        ts=1797360000.0,
    )


class TestPCL188KalshiCDFFrechetAndSPXRange(unittest.TestCase):
    def test_01_kalshi_wide_mid_sum_partition_builds_monotone_frechet_cdf(self) -> None:
        rows = [
            {
                "strike_type": "less",
                "floor_strike": None,
                "cap_strike": 6700.0,
                "yes_bid": 0.01,
                "yes_ask": 0.03,
            },
            {
                "strike_type": "greater",
                "floor_strike": 7100.0,
                "cap_strike": None,
                "yes_bid": 0.01,
                "yes_ask": 0.03,
            },
        ]
        # 16 contiguous 25-pt bins with 0.05/0.09 around center -> mid_sum > 1.15, valid bid/ask sum
        for i in range(16):
            lo = 6700.0 + i * 25.0
            hi = lo + 24.9999
            yb, ya = (0.09, 0.14) if 5 <= i <= 10 else (0.035, 0.065)
            rows.append(
                {
                    "strike_type": "between",
                    "floor_strike": lo,
                    "cap_strike": hi,
                    "yes_bid": yb,
                    "yes_ask": ya,
                }
            )
        cdf = arena._build_kalshi_event_survival_cdf(rows)
        self.assertEqual(len(cdf), 17)
        for idx in range(len(cdf) - 1):
            self.assertLess(cdf[idx][0], cdf[idx + 1][0])
            self.assertGreaterEqual(cdf[idx][1], cdf[idx + 1][1])
            self.assertGreaterEqual(cdf[idx][2], cdf[idx + 1][2])
            self.assertGreaterEqual(cdf[idx][3], cdf[idx + 1][3])
        for _k, s_lo, s_mid, s_hi in cdf:
            self.assertLessEqual(s_lo, s_mid)
            self.assertLessEqual(s_mid, s_hi)

    def test_02_kalshi_zero_bid_sentinel_does_not_hallucinate_tail_edge(self) -> None:
        # 10 zero-bid sub-6000 buckets (0.00/0.01 each) + interior + upper tail: sum(bid)=0.90, sum(ask)=1.15
        rows = [
            {
                "strike_type": "less",
                "floor_strike": None,
                "cap_strike": 4000.0,
                "yes_bid": 0.001,
                "yes_ask": 0.01,
                "yes_bid_zero": True,
            },
        ]
        for k in range(4000, 6000, 200):
            rows.append(
                {
                    "strike_type": "between",
                    "floor_strike": float(k),
                    "cap_strike": float(k) + 199.99,
                    "yes_bid": 0.001,
                    "yes_ask": 0.01,
                    "yes_bid_zero": True,
                }
            )
        # Central mass [6000, 7600] in 8x 200-pt bins + upper tail >= 7600
        central_quotes = [
            (0.02, 0.04),
            (0.04, 0.06),
            (0.14, 0.16),
            (0.24, 0.26),
            (0.24, 0.26),
            (0.14, 0.16),
            (0.05, 0.07),
            (0.02, 0.04),
        ]
        for j, (yb, ya) in enumerate(central_quotes):
            k = 6000.0 + j * 200.0
            rows.append(
                {
                    "strike_type": "between",
                    "floor_strike": k,
                    "cap_strike": k + 199.99,
                    "yes_bid": yb,
                    "yes_ask": ya,
                }
            )
        rows.append(
            {
                "strike_type": "greater",
                "floor_strike": 7600.0,
                "cap_strike": None,
                "yes_bid": 0.01,
                "yes_ask": 0.02,
            }
        )
        cdf = arena._build_kalshi_event_survival_cdf(rows)
        self.assertGreaterEqual(len(cdf), 10)
        b_tail = bss.interpolate_kalshi_cdf_prob_bounds(cdf, 6000.0, direction="BELOW")
        self.assertIsNotNone(b_tail)
        p_lo, _p_mid, p_hi = b_tail
        self.assertLessEqual(p_lo, 0.002)
        self.assertGreaterEqual(p_hi, 0.09)
        cand = bss.evaluate_t17c_kalshi_cdf_and_fed_rates_maker(
            sub_domain="KXINXY",
            event_code="KXINXY-26DEC31H1600",
            event_id="148015",
            market_id="m-tail",
            question="Will S&P 500 (SPX) close at <$6,000 in December?",
            p_yes_lo=p_lo,
            p_yes_hi=p_hi,
            yes_book=_make_book(0.01, 0.013),
            no_book=_make_book(0.987, 0.990),
            tte_days=16.0,
            fees_enabled=False,
            fee_type="NONE",
            n_kalshi_strikes=len(cdf),
        )
        self.assertIsNone(cand)

    def test_03_fetch_kalshi_retains_007_zero_bid_upper_tail_and_fails_closed_on_holes(self) -> None:
        fake_mkts = [
            {
                "event_ticker": "KXINXY-27DEC31H1600",
                "title": "S&P 500 2027",
                "ticker": "KXINXY-27DEC31H1600-T4600",
                "strike_type": "less",
                "floor_strike": None,
                "cap_strike": 4600.0,
                "yes_bid_dollars": "0.0800",
                "yes_ask_dollars": "0.1000",
                "expiration_time": "2027-12-31T21:00:00Z",
            },
            {
                "event_ticker": "KXINXY-27DEC31H1600",
                "title": "S&P 500 2027",
                "ticker": "KXINXY-27DEC31H1600-B7300",
                "strike_type": "between",
                "floor_strike": 4600.0,
                "cap_strike": 9999.99,
                "yes_bid_dollars": "0.8600",
                "yes_ask_dollars": "0.9400",
                "expiration_time": "2027-12-31T21:00:00Z",
            },
            {
                "event_ticker": "KXINXY-27DEC31H1600",
                "title": "S&P 500 2027",
                "ticker": "KXINXY-27DEC31H1600-B10100",
                "strike_type": "between",
                "floor_strike": 10000.0,
                "cap_strike": 10199.99,
                "yes_bid_dollars": "0.0000",
                "yes_ask_dollars": "0.0700",
                "expiration_time": "2027-12-31T21:00:00Z",
            },
            {
                "event_ticker": "KXINXY-27DEC31H1600",
                "title": "S&P 500 2027",
                "ticker": "KXINXY-27DEC31H1600-T10200",
                "strike_type": "greater",
                "floor_strike": 10200.0,
                "cap_strike": None,
                "yes_bid_dollars": "0.0000",
                "yes_ask_dollars": "0.0700",
                "expiration_time": "2027-12-31T21:00:00Z",
            },
        ]

        def _fake_http(url: str, timeout: float = 10.0):
            if "series_ticker=KXINXY" in url:
                return {
                    "events": [
                        {
                            "event_ticker": "KXINXY-27DEC31H1600",
                            "title": "S&P 500 2027",
                            "markets": fake_mkts,
                        }
                    ]
                }
            return {"events": []}

        with patch.object(arena, "_http_json", side_effect=_fake_http):
            snap = arena.fetch_kalshi_wave17_cdf_snapshot(1797360000.0)
        rows = snap.get("KXINXY") or []
        self.assertEqual(len(rows), 4)
        self.assertTrue(any(r.get("strike_type") == "greater" and r.get("yes_bid_zero") for r in rows))
        cdf = arena._build_kalshi_event_survival_cdf(rows)
        self.assertEqual(len(cdf), 3)

        # Wide zero-bid interior book (`0.00/0.12`) -> fail closed (`[]`) instead of punching silent hole
        broken_rows = list(rows)
        broken_rows[2] = {**broken_rows[2], "yes_ask": 0.12, "wide_spread": True}
        self.assertEqual(arena._build_kalshi_event_survival_cdf(broken_rows), [])

        # Missing upper tail -> fail closed (`[]`)
        no_up = [r for r in rows if r.get("strike_type") != "greater"]
        self.assertEqual(arena._build_kalshi_event_survival_cdf(no_up), [])

        # Overlapping between brackets -> fail closed (`[]`)
        overlap = list(rows)
        overlap[2] = {**overlap[2], "floor_strike": 9900.0}
        self.assertEqual(arena._build_kalshi_event_survival_cdf(overlap), [])

        # Arbitrage-crossed bid sum > 1.02 -> fail closed (`[]`)
        crossed = list(rows)
        crossed[1] = {**crossed[1], "yes_bid": 0.96, "yes_ask": 0.99}
        self.assertEqual(arena._build_kalshi_event_survival_cdf(crossed), [])

    def test_04_parse_t17a_supports_spx_dollar_hyphen_ranges_and_inequalities(self) -> None:
        et = "What will S&P 500 (SPX) close at end of 2026?"
        p_lo = bss.parse_t17a_strike_chain_question(
            "Will S&P 500 (SPX) close at <$6,000 in December?", event_title=et
        )
        self.assertEqual(p_lo["contract_kind"], "EXPIRY_DIGITAL")
        self.assertEqual(p_lo["direction"], "BELOW")
        self.assertEqual(p_lo["strike"], 6000.0)

        p_rng = bss.parse_t17a_strike_chain_question(
            "Will S&P 500 (SPX) close at $6,500-$7,000 in December?", event_title=et
        )
        self.assertEqual(p_rng["contract_kind"], "EXPIRY_RANGE")
        self.assertEqual(p_rng["direction"], "RANGE")
        self.assertEqual(p_rng["strike"], 6500.0)
        self.assertEqual(p_rng["strike_hi"], 7000.0)

        p_en = bss.parse_t17a_strike_chain_question(
            "Will S&P 500 (SPX) close at $6,500\u2013$7,000 in December?", event_title=et
        )
        self.assertEqual(p_en["strike"], 6500.0)
        self.assertEqual(p_en["strike_hi"], 7000.0)

        p_hi = bss.parse_t17a_strike_chain_question(
            "Will S&P 500 (SPX) close at >$8,000 in December?", event_title=et
        )
        self.assertEqual(p_hi["contract_kind"], "EXPIRY_DIGITAL")
        self.assertEqual(p_hi["direction"], "ABOVE")
        self.assertEqual(p_hi["strike"], 8000.0)

        # Reject date ranges, barrier range ambiguity, commercial price ranges, and billion-scaled prices
        for bad in (
            "Will S&P 500 (SPX) close above $7,000 in May 5-6 2026?",
            "Will S&P 500 (SPX) hit $6,500-$7,000 in December?",
            "Will Nvidia launch a $500-$1,000 GPU in 2026?",
            "Will Nvidia sell GPU for <$300 in 2026?",
            "Will S&P 500 (SPX) close at $5-$10 billion in December?",
            "Will Apple (AAPL) close at <$50 billion in December?",
        ):
            self.assertIsNone(bss.parse_t17a_strike_chain_question(bad, event_title=""), msg=bad)

        # Preserve T15A behavior unchanged (`parse_t15a_unit_safe_options_question` untouched)
        self.assertIsNone(
            bss.parse_t15a_unit_safe_options_question(
                "Will S&P 500 (SPX) close at <$6,000 in December?", event_title=et
            )
        )

    def test_05_shadow_only_edits_preserve_zero_harvester_and_alpha124_restart(self) -> None:
        pre = {"scripts/barbell_shadow_arena.py": "aaa", "scripts/deploy_polymarket_live.py": "bbb"}
        loc = {"scripts/barbell_shadow_arena.py": "ccc", "scripts/deploy_polymarket_live.py": "ddd"}
        manifest = ("scripts/barbell_shadow_arena.py", "scripts/deploy_polymarket_live.py")
        self.assertFalse(dep.compute_harvester_code_changed(manifest, pre, loc))
        self.assertFalse(dep.compute_alpha124_code_changed(manifest, pre, loc))


if __name__ == "__main__":
    unittest.main()
