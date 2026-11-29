import json
import os
import secrets
import tempfile
import time
import unittest
from pathlib import Path

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

from src.polymarket_research.net_alpha_opportunity_engine import (
    compute_capital_efficiency_utility,
    publish_global_positions_shm,
    rank_microbatch_shock_tournament,
    rank_opportunities_capital_auction,
    read_global_positions_shm,
)
from src.polymarket_research.polymarket_live_executor import (
    PolymarketLiveExecutor,
    PreSignedOrderLadderCache,
)


class TestV61MsReduction(unittest.TestCase):
    def test_shm_global_positions_roundtrip_cache_invalidation_and_speed(self) -> None:
        with tempfile.TemporaryDirectory(prefix="v61_shm_") as td:
            prev = os.environ.get("PM_FAST_TICK_DIR")
            os.environ["PM_FAST_TICK_DIR"] = td
            try:
                pos1 = [
                    {
                        "trade_id": "T1",
                        "sleeve": "D1",
                        "asset": "btc",
                        "target_token": "up",
                        "candle_open_spot": 95000.0,
                        "candle_expiry_ts": time.time() + 300.0,
                        "notional_usd": 12.0,
                    }
                ]
                self.assertTrue(publish_global_positions_shm("daemon_a", pos1))
                res1 = read_global_positions_shm(max_age_sec=60.0)
                self.assertIn("daemon_a", res1["daemons"])
                self.assertEqual(res1["daemons"]["daemon_a"]["positions"][0]["asset"], "BTC")

                # Cached read speed check (100 reads should be well under 15ms total = 150us/call)
                t0 = time.perf_counter()
                for _ in range(100):
                    r_cached = read_global_positions_shm(max_age_sec=60.0)
                dt_ms = (time.perf_counter() - t0) * 1000.0
                self.assertIn("daemon_a", r_cached["daemons"])
                self.assertLess(dt_ms, 50.0, f"Cached SHM reads too slow: {dt_ms:.2f}ms for 100 calls")

                # External file mutation invalidates stat cache
                shm_file = Path(td) / "pm_global_positions.json"
                raw = json.loads(shm_file.read_text(encoding="utf-8"))
                raw["daemons"]["daemon_b"] = {"updated_ts": time.time(), "positions": []}
                shm_file.write_text(json.dumps(raw) + " ", encoding="utf-8")
                res2 = read_global_positions_shm(max_age_sec=60.0)
                self.assertIn("daemon_b", res2["daemons"])

                # Stale filtering works even on cached dict
                raw["daemons"]["daemon_stale"] = {"updated_ts": time.time() - 500.0, "positions": []}
                shm_file.write_text(json.dumps(raw) + "  ", encoding="utf-8")
                res3 = read_global_positions_shm(max_age_sec=60.0)
                self.assertNotIn("daemon_stale", res3["daemons"])
            finally:
                if prev is None:
                    os.environ.pop("PM_FAST_TICK_DIR", None)
                else:
                    os.environ["PM_FAST_TICK_DIR"] = prev

    def test_capital_auction_and_microbatch_tournament_parity(self) -> None:
        now = time.time()
        active = [
            {"asset": "BTC", "side": "UP", "expiry_ts": now + 300.0, "strike": 94500.0},
            {"asset": "ETH", "side": "UP", "expiry_ts": now + 300.0, "strike": 2500.0},
        ]
        opps = [
            {
                "asset": "BTC",
                "side": "DOWN",
                "expiry_ts": now + 300.0,
                "strike": 95500.0,
                "net_edge": 0.03,
                "ask_vwap": 0.65,
                "p_model": 0.78,
                "tte_sec": 300.0,
            },
            {
                "asset": "ETH",
                "side": "UP",
                "expiry_ts": now + 300.0,
                "strike": 2500.0,
                "net_edge": 0.03,
                "ask_vwap": 0.65,
                "p_model": 0.78,
                "tte_sec": 300.0,
            },
        ]
        ranked = rank_opportunities_capital_auction(opps, active_global_positions=active)
        self.assertEqual(ranked[0]["asset"], "BTC")
        self.assertTrue(ranked[0].get("synthetic_corridor_completion"))
        btc_util = compute_capital_efficiency_utility(opps[0], active_global_positions=active)
        self.assertEqual(ranked[0]["utility_score"], btc_util["utility_score"])
        self.assertEqual(btc_util["corridor_completion_bonus"], 0.25)

        shocks = [
            {
                "shock_id": "S_ETH",
                "asset": "ETH",
                "shock_direction": "BUY",
                "candle_distance_pct": 0.10,
                "seconds_to_expiry": 300.0,
                "candle_sigma": 0.0025,
                "candle_expiry_ts": now + 300.0,
                "candle_open_spot": 2500.0,
                "shock_ofi": 0.85,
                "pre_shock_features_t0": {"UP": {"best_ask": 0.65, "age_ask_ms": 300.0}},
            },
            {
                "shock_id": "S_BTC",
                "asset": "BTC",
                "shock_direction": "SELL",
                "candle_distance_pct": 0.12,
                "seconds_to_expiry": 300.0,
                "candle_sigma": 0.0025,
                "candle_expiry_ts": now + 300.0,
                "candle_open_spot": 95500.0,
                "shock_ofi": 0.85,
                "pre_shock_features_t0": {"DOWN": {"best_ask": 0.65, "age_ask_ms": 300.0}},
            },
        ]
        tourn = rank_microbatch_shock_tournament(shocks, active_positions=active)
        self.assertEqual(tourn[0]["shock_id"], "S_BTC")

    def test_verify_pre_trade_depth_and_fok_sweep_single_pass_parity(self) -> None:
        with tempfile.TemporaryDirectory(prefix="v61_exec_") as td:
            ex = PolymarketLiveExecutor(
                private_key="0x" + secrets.token_hex(32),
                funder_address="0x" + secrets.token_hex(20),
                signature_type=0,
                dry_run=True,
                ledger_path=str(Path(td) / "ledger.jsonl"),
            )
            # Unsorted book (both asks & bids out of order)
            book = {
                "asks": [
                    {"price": "0.68", "size": "50"},
                    {"price": "0.65", "size": "20"},
                    {"price": "0.66", "size": "30"},
                ],
                "bids": [
                    {"price": "0.61", "size": "40"},
                    {"price": "0.64", "size": "25"},
                    {"price": "0.62", "size": "35"},
                ],
            }
            ok, ratio, best_px, adj = ex.verify_pre_trade_depth(
                book, 20.0, side="BUY", depth_hurdle_ratio=1.2, max_price_ceiling=0.70, min_price_floor=0.50, return_adjusted=True
            )
            self.assertTrue(ok)
            self.assertAlmostEqual(best_px, 0.65, places=6)
            self.assertGreater(ratio, 1.2)
            self.assertEqual(adj, 20.0)

            # Out-of-range ceiling returns best_all_px and passed=False
            ok_oob, ratio_oob, best_oob, adj_oob = ex.verify_pre_trade_depth(
                book, 20.0, side="BUY", max_price_ceiling=0.60, min_price_floor=0.50, return_adjusted=True
            )
            self.assertFalse(ok_oob)
            self.assertEqual(ratio_oob, 0.0)
            self.assertAlmostEqual(best_oob, 0.65, places=6)
            self.assertEqual(adj_oob, 0.0)

            # SELL side
            ok_s, _, best_s = ex.verify_pre_trade_depth(
                book, 20.0, side="SELL", depth_hurdle_ratio=1.2, max_price_ceiling=0.70, min_price_floor=0.60
            )
            self.assertTrue(ok_s)
            self.assertAlmostEqual(best_s, 0.64, places=6)

            # FOK sweep BUY across unsorted asks
            fillable, vwap, shares, worst_px, fee_usd, legs = ex.simulate_fok_sweep(
                book, 20.0, side="BUY", max_acceptable_price=0.70, min_acceptable_price=0.50, return_legs=True
            )
            self.assertTrue(fillable)
            self.assertAlmostEqual(worst_px, 0.66, places=6)
            self.assertAlmostEqual(legs[0][0], 0.65, places=6)
            self.assertAlmostEqual(legs[0][1], 20.0, places=6)
            self.assertGreater(fee_usd, 0.0)
            self.assertGreater(shares, 30.0)
            self.assertGreater(vwap, 0.65)

            # Malformed levels fail closed
            bad_book = {"asks": [{"price": "1.05", "size": "10"}], "bids": []}
            self.assertFalse(ex.verify_pre_trade_depth(bad_book, 10.0, side="BUY")[0])
            self.assertFalse(ex.simulate_fok_sweep(bad_book, 10.0, side="BUY")[0])

            nan_book = {"asks": [{"price": "nan", "size": "10"}], "bids": []}
            self.assertFalse(ex.verify_pre_trade_depth(nan_book, 10.0, side="BUY")[0])
            self.assertFalse(ex.simulate_fok_sweep(nan_book, 10.0, side="BUY")[0])

    def test_fast_l2_headers_bytes_parity_and_ladder_cache(self) -> None:
        with tempfile.TemporaryDirectory(prefix="v61_l2_") as td:
            ex = PolymarketLiveExecutor(
                private_key="0x" + secrets.token_hex(32),
                funder_address="0x" + secrets.token_hex(20),
                signature_type=0,
                dry_run=True,
                ledger_path=str(Path(td) / "ledger.jsonl"),
            )
            ex._fast_l2_secret_bytes = os.urandom(32)
            ex._fast_l2_signer_addr = "0x" + "11" * 20
            ex._fast_l2_api_key = "00000000-0000-0000-0000-000000000000"
            ex._fast_l2_passphrase = "test_passphrase"
            ex._fast_l2_static_headers = {
                "POLY_ADDRESS": ex._fast_l2_signer_addr,
                "POLY_API_KEY": ex._fast_l2_api_key,
                "POLY_PASSPHRASE": ex._fast_l2_passphrase,
                "User-Agent": "py_clob_client_v2",
                "Accept": "*/*",
                "Connection": "keep-alive",
                "Content-Type": "application/json",
            }
            ex._cached_builder_hmac_creds = None

            payload_str = '{"order":{"salt":123},"owner":"k","orderType":"FAK"}'
            h_str = ex._build_fast_l2_headers("POST", "/order", payload_str, ts_override=1760000000)
            h_bytes = ex._build_fast_l2_headers(
                "POST", "/order", ts_override=1760000000, body_bytes=payload_str.encode("utf-8")
            )
            self.assertEqual(h_str, h_bytes)

            # PreSignedOrderLadderCache invalid key & single-use pop
            cache = PreSignedOrderLadderCache(ttl_seconds=60.0)
            self.assertIsNone(cache.get_presigned_order("tok1", 0.665, 10.0))
            self.assertEqual(cache.misses, 1)
            self.assertTrue(cache.store_presigned_order("tok1", 0.66, 10.0, {"signed": 1}))
            self.assertEqual(cache.get_presigned_order("tok1", 0.66, 10.0), {"signed": 1})
            self.assertIsNone(cache.get_presigned_order("tok1", 0.66, 10.0))
            self.assertEqual(cache.hits, 1)
            self.assertEqual(cache.misses, 2)

    def test_validate_cross_asset_directional_conflict(self) -> None:
        now = time.time()
        self.assertTrue(
            PolymarketLiveExecutor.validate_cross_asset_directional_conflict("BTC", "UP", now + 300.0, [])[0]
        )
        self.assertTrue(
            PolymarketLiveExecutor.validate_cross_asset_directional_conflict(
                "KMIA", "YES", now + 300.0, [{"asset": "BTC", "target_token": "DOWN", "candle_expiry_ts": now + 300.0}]
            )[0]
        )
        ok, msg = PolymarketLiveExecutor.validate_cross_asset_directional_conflict(
            "ETH",
            "UP",
            now + 300.0,
            [{"asset": "BTC", "target_token": "DOWN", "candle_expiry_ts": now + 300.0}],
            candidate_duration_s=900.0,
        )
        self.assertFalse(ok)
        self.assertIn("REJECT_CROSS_ASSET_CONFLICT", msg)


_PM_DATA_ISO = None


def setUpModule() -> None:
    global _PM_DATA_ISO
    import tests as _tests_pkg

    _PM_DATA_ISO = _tests_pkg.PolymarketDataIsolation().enter()


def tearDownModule() -> None:
    global _PM_DATA_ISO
    if _PM_DATA_ISO is not None:
        _PM_DATA_ISO.exit()
        _PM_DATA_ISO = None


if __name__ == "__main__":
    unittest.main()
