"""Regression tests for v12.8 PLUMBING_0_PARAM WS seed_book clobber & LP_2A L2 depth fixes.

Reproduces and verifies the exact 2026-11-25 06:17–06:49 UTC production bug where:
1. `evaluate_and_export_v8_lp_cover_floor_candidates` exported only `bids[:2]`/`asks[:2]` into
   `v8_lp_cover_floor_candidates.json`, chopping off 100% of bid levels below behind-L1 quotes.
2. `PolymarketClobMarketWsTracker.seed_book` checked `self._books.get(tok)` instead of
   `self._raw_levels` / `self._last_rx_by_aid`; because `_apply_changes_locked` lazily pops
   `self._books[tok]`, every 90s FAST REFRESH clobbered live full-depth WS orderbooks with
   the truncated 2-level candidate snapshot, triggering false 0s `BELOW_BID_AIR_POCKET` evacuations.
3. `_v8_fetch_live_book_with_age` accepted `is_partial_delta=True` WS books without falling
   through to full REST L2 repair.
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

import json
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

from src.polymarket_research.full_throttle_pipeline import InstrumentOrderBook, PeerModuleBridge
from src.polymarket_research.polymarket_ws_streams import (
    PolymarketClobMarketWsTracker,
    PolymarketShardedClobMarketWsTracker,
)
from src.polymarket_research.riskless_protocol_v2_expansion import (
    _v8_fetch_live_book_with_age,
    step_v8_lp_2a_cover_floor_orchestrator,
)


class TestLp2aV128WsSeedBookDepthFix(unittest.TestCase):
    def _make_deep_levels(self, prices_sizes):
        return [{"price": f"{p:.2f}", "size": f"{s:.2f}"} for p, s in prices_sizes]

    def test_01_seed_book_does_not_clobber_dirty_live_ws_snapshot_after_price_change(self) -> None:
        tok = "2965188" * 3
        ws = PolymarketClobMarketWsTracker()
        ws.set_desired_tokens([tok])
        ws._ws_connected = True
        ws._connected_since_mono = 100.0
        ws._last_ws_rx_mono = 105.0

        deep_bids = self._make_deep_levels([
            (0.35, 1532.59),
            (0.34, 2386.00),
            (0.33, 1492.52),
            (0.32, 5771.80),
            (0.31, 483.86),
            (0.30, 54.97),
        ])
        deep_asks = self._make_deep_levels([
            (0.36, 142.09),
            (0.37, 654.15),
            (0.38, 9867.74),
            (0.39, 1253.35),
        ])

        with mock.patch("src.polymarket_research.polymarket_ws_streams.time.monotonic", return_value=105.0):
            ws.process_ws_payload(json.dumps([{"asset_id": tok, "bids": deep_bids, "asks": deep_asks}]))
            # Live WS price_change pops self._books[tok] via lazy materialization!
            ws.process_ws_payload(
                json.dumps([
                    {
                        "event_type": "price_change",
                        "price_changes": [{"asset_id": tok, "side": "BUY", "price": "0.35", "size": "1540.00"}],
                    }
                ])
            )
            self.assertNotIn(tok, ws._books)
            self.assertIn(tok, ws._raw_levels)
            self.assertIn(tok, ws._snapshot_tokens)

        # 0.5s later, FAST REFRESH tries to seed a truncated 2-level book from JSON: MUST be rejected!
        with mock.patch("src.polymarket_research.polymarket_ws_streams.time.monotonic", return_value=105.5):
            ws._last_ws_rx_mono = 105.5
            seeded = ws.seed_book(
                tok,
                {"bids": deep_bids[:2], "asks": deep_asks[:2]},
                max_existing_age_sec=4.5,
            )
            self.assertFalse(seeded)
            self.assertNotIn(tok, getattr(ws, "_seeded_only_tokens", set()))
            bk = ws.get_book(tok, max_age_sec=2.0)
            self.assertIsNotNone(bk)
            self.assertEqual(len(bk["bids"]), 6)
            below_034 = sum(float(r["size"]) for r in bk["bids"] if 0.3099 <= float(r["price"]) < 0.3399)
            self.assertGreater(below_034, 7000.0)

    def test_02_seed_book_blocks_shallow_downgrade_on_quiet_connected_ws_token(self) -> None:
        tok = "7179306" * 3
        ws = PolymarketClobMarketWsTracker()
        ws.set_desired_tokens([tok])
        ws._ws_connected = True
        ws._connected_since_mono = 100.0
        ws._last_ws_rx_mono = 105.0

        deep_bids = self._make_deep_levels([
            (0.24, 815.98),
            (0.23, 14262.00),
            (0.22, 3461.67),
            (0.21, 9681.95),
            (0.20, 20.00),
        ])
        deep_asks = self._make_deep_levels([
            (0.25, 547.35),
            (0.26, 2498.16),
            (0.27, 1505.21),
            (0.28, 757.53),
        ])

        with mock.patch("src.polymarket_research.polymarket_ws_streams.time.monotonic", return_value=105.0):
            ws.process_ws_payload(json.dumps([{"asset_id": tok, "bids": deep_bids, "asks": deep_asks}]))

        # Quiet calm market: 150s later (> 120s quiet extension), WS still connected & receiving heartbeats.
        # Shallow 2-level seed MUST NOT downgrade our 5-level live WS snapshot; full 5-level seed MAY refresh.
        with mock.patch("src.polymarket_research.polymarket_ws_streams.time.monotonic", return_value=255.0):
            ws._last_ws_rx_mono = 252.0
            self.assertFalse(ws.seed_book(tok, {"bids": deep_bids[:2], "asks": deep_asks[:2]}, max_existing_age_sec=4.5))
            self.assertEqual(len(ws._raw_levels[tok][0]), 5)
            self.assertTrue(ws.seed_book(tok, {"bids": deep_bids, "asks": deep_asks}, max_existing_age_sec=4.5))
            self.assertEqual(len(ws._raw_levels[tok][0]), 5)

    def test_03_partial_delta_ws_book_triggers_rest_repair_and_seeds_full_book(self) -> None:
        tok = "567688" * 4
        ws = PolymarketShardedClobMarketWsTracker(num_shards=2)
        ws.set_desired_tokens([tok])
        mono = time.monotonic()
        # Inject a single-level partial delta (not in _snapshot_tokens -> is_partial_delta=True)
        sh_idx = ws._token_to_shard[tok]
        ws._shards[sh_idx]._apply_changes_locked(
            tok, [{"asset_id": tok, "side": "BUY", "price": "0.45", "size": "2472.63"}], mono
        )
        partial = ws.get_book(tok, max_age_sec=5.0)
        self.assertIsNotNone(partial)
        self.assertTrue(partial["is_partial_delta"])

        full_rest_bk = {
            "bids": self._make_deep_levels([
                (0.45, 2472.63),
                (0.44, 768.49),
                (0.43, 1722.86),
                (0.42, 745.50),
                (0.41, 191.95),
            ]),
            "asks": self._make_deep_levels([
                (0.46, 620.75),
                (0.47, 1312.40),
            ]),
            "timestamp": str(int((time.time() - 900.0) * 1000)),  # calm market last mutated 15m ago
        }
        rest_calls = []

        class _FakeExec:
            def get_market_book(self, tid: str):
                rest_calls.append(tid)
                return dict(full_rest_bk)

        harv = types.SimpleNamespace(_pos_market_ws=ws, executor=_FakeExec())
        now_f = time.time()
        bk_out, age_out = _v8_fetch_live_book_with_age(harv, tok, now_ts=now_f, allow_rest_fallback=False)
        self.assertEqual(rest_calls, [tok])
        self.assertIsNotNone(bk_out)
        self.assertEqual(len(bk_out["bids"]), 5)
        self.assertLess(age_out, 1.0)
        # WS cache should now be repaired with full non-partial snapshot!
        repaired = ws.get_book(tok, max_age_sec=5.0)
        self.assertIsNotNone(repaired)
        self.assertFalse(repaired["is_partial_delta"])
        self.assertEqual(len(repaired["bids"]), 5)

    def test_04_candidate_exporter_preserves_up_to_15_bid_ask_levels_not_2(self) -> None:
        now_f = time.time()
        yes_tok = "111111111111111111111"
        no_tok = "222222222222222222222"
        market = {
            "id": "9999001",
            "conditionId": "0x" + "ab" * 32,
            "question": "Will the deep test candidate preserve below-bid L2 levels by 2027?",
            "slug": "will-deep-test-candidate-preserve-l2-levels",
            "clobTokenIds": json.dumps([yes_tok, no_tok]),
            "outcomes": json.dumps(["Yes", "No"]),
            "active": True,
            "closed": False,
            "enableOrderBook": True,
            "acceptingOrders": True,
            "negRisk": False,
            "liquidityNum": 28000.0,
            "volume24hr": 1200.0,
            "createdAt": "2026-08-01T00:00:00Z",
            "endDate": "2027-03-31T00:00:00Z",
            "rewardsMinSize": 20.0,
            "rewardsMaxSpread": 4.5,
            "clobRewards": [{"rewardsDailyRate": 175.0}],
            "orderPriceMinTickSize": 0.01,
            "orderMinSize": 5.0,
        }
        yes_book = {
            "bids": self._make_deep_levels([
                (0.35, 1500.0),
                (0.34, 2400.0),
                (0.33, 1500.0),
                (0.32, 5700.0),
                (0.31, 500.0),
                (0.30, 300.0),
                (0.29, 250.0),
            ]),
            "asks": self._make_deep_levels([
                (0.36, 150.0),
                (0.37, 650.0),
                (0.38, 9800.0),
                (0.39, 1250.0),
                (0.40, 900.0),
            ]),
            "tick_size": "0.01",
            "min_order_size": "5",
            "timestamp": str(int(now_f * 1000)),
        }
        no_book = {
            "bids": self._make_deep_levels([
                (0.64, 150.0),
                (0.63, 650.0),
                (0.62, 9800.0),
                (0.61, 1250.0),
                (0.60, 900.0),
                (0.59, 400.0),
            ]),
            "asks": self._make_deep_levels([
                (0.65, 1500.0),
                (0.66, 2400.0),
                (0.67, 1500.0),
                (0.68, 5700.0),
                (0.69, 500.0),
            ]),
            "tick_size": "0.01",
            "min_order_size": "5",
            "timestamp": str(int(now_f * 1000)),
        }

        typed_bks = {
            yes_tok: InstrumentOrderBook.from_raw(
                yes_tok,
                yes_book,
                market_id="9999001",
                condition_id=market["conditionId"],
                outcome_label="Yes",
                fee_rate_bps=0,
                fee_exponent=1.0,
                tick_size=0.01,
                min_order_size=5.0,
                enable_order_book=True,
                book_timestamp_sec=now_f,
            ),
            no_tok: InstrumentOrderBook.from_raw(
                no_tok,
                no_book,
                market_id="9999001",
                condition_id=market["conditionId"],
                outcome_label="No",
                fee_rate_bps=0,
                fee_exponent=1.0,
                tick_size=0.01,
                min_order_size=5.0,
                enable_order_book=True,
                book_timestamp_sec=now_f,
            ),
        }

        with tempfile.TemporaryDirectory() as td:
            out_p = Path(td) / "v8_lp_cover_floor_candidates.json"
            bridge = PeerModuleBridge()
            res = bridge.evaluate_and_export_v8_lp_cover_floor_candidates(
                [{"id": "ev1", "negRisk": False, "markets": [market]}],
                typed_bks,
                out_path=out_p,
                now_ts=now_f,
                reconciled_nav_usd=215.51,
                max_tte_days=180.0,
                allow_managed_faml=True,
                managed_min_floor_per_share=-0.008,
                strict_calm_mode=True,
                min_entry_midpoint=0.20,
                max_entry_midpoint=0.80,
                defensive_behind_l1_ticks=1,
                min_bid_wall_3c_shares=500.0,
                lp2a_cfg={
                    "v8_lp_2a_min_liquidity_hard_usd": 3000.0,
                    "v8_lp_2a_min_below_bid_3c_shares": 150.0,
                },
                quote_mode="DUAL_BUY",
                preserve_lkg_on_partial_cycle=False,
            )
            self.assertEqual(int((res.get("payload") or {}).get("candidate_count") or res.get("candidate_count") or 0), 1)
            doc = json.loads(out_p.read_text(encoding="utf-8"))
            cand = doc["candidates"][0]
            self.assertEqual(len(cand["yes_book"]["bids"]), 7)
            self.assertEqual(len(cand["no_book"]["bids"]), 6)
            self.assertEqual(len(cand["yes_book"]["asks"]), 5)
            self.assertEqual(len(cand["no_book"]["asks"]), 5)
            # Confirm full below-bid cushion survives inside exported yes_book/no_book
            blw_y = sum(float(r["size"]) for r in cand["yes_book"]["bids"] if 0.3099 <= float(r["price"]) < 0.3399)
            blw_n = sum(float(r["size"]) for r in cand["no_book"]["bids"] if 0.5999 <= float(r["price"]) < 0.6299)
            self.assertGreater(blw_y, 7000.0)
            self.assertGreater(blw_n, 11000.0)

    def test_05_lp2a_supervision_no_false_air_pocket_evacuation_after_fast_refresh_seed(self) -> None:
        """End-to-end replay of 2965188 at 06:49:12Z: WS delta + FAST REFRESH seed must NOT evacuate."""
        now_f = time.time()
        y_tok = "296518800000000000001"
        n_tok = "296518800000000000002"
        ws = PolymarketClobMarketWsTracker()
        ws.set_desired_tokens([y_tok, n_tok])
        ws._ws_connected = True
        ws._connected_since_mono = time.monotonic() - 60.0
        ws._last_ws_rx_mono = time.monotonic()

        y_bids = self._make_deep_levels([
            (0.35, 1532.59),
            (0.34, 2408.00),  # includes our 22sh
            (0.33, 1492.52),
            (0.32, 5771.80),
            (0.31, 483.86),
        ])
        y_asks = self._make_deep_levels([(0.36, 142.09), (0.37, 654.15)])
        n_bids = self._make_deep_levels([
            (0.64, 142.09),
            (0.63, 676.15),  # includes our 22sh
            (0.62, 9867.74),
            (0.61, 1253.35),
            (0.60, 3009.99),
        ])
        n_asks = self._make_deep_levels([(0.65, 1532.59), (0.66, 2386.00)])

        # Live WS full snapshots + live price_change delta (clears _books[tok])
        ws.process_ws_payload(
            json.dumps([
                {"asset_id": y_tok, "bids": y_bids, "asks": y_asks},
                {"asset_id": n_tok, "bids": n_bids, "asks": n_asks},
            ])
        )
        ws.process_ws_payload(
            json.dumps([
                {
                    "event_type": "price_change",
                    "price_changes": [
                        {"asset_id": y_tok, "side": "BUY", "price": "0.35", "size": "1535.00"},
                        {"asset_id": n_tok, "side": "BUY", "price": "0.64", "size": "145.00"},
                    ],
                }
            ])
        )
        # Simulate FAST REFRESH attempting to seed shallow 2-level snapshots
        self.assertFalse(ws.seed_book(y_tok, {"bids": y_bids[:2], "asks": y_asks[:2]}, max_existing_age_sec=4.5))
        self.assertFalse(ws.seed_book(n_tok, {"bids": n_bids[:2], "asks": n_asks[:2]}, max_existing_age_sec=4.5))

        class _DummyExec:
            is_authenticated = True
            def get_order(self, oid: str):
                return {"id": oid, "status": "LIVE", "size_matched": "0"}
            def cancel_order(self, oid: str):
                raise AssertionError(f"Unexpected cancel on healthy deep book: {oid}")
            def get_collateral_balance(self):
                return 215.51

        slot_id = "LP2A_DB_2965188_REPLAY"
        common = {
            "sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET",
            "sleeve_source": "LP_2A_COVER_FLOOR_COMPLETE_SET",
            "quote_mode": "DUAL_BUY",
            "lp2a_slot_id": slot_id,
            "market_id": "2965188",
            "event_id": "715392",
            "condition_id": "0x" + "11" * 32,
            "yes_token_id": y_tok,
            "no_token_id": n_tok,
            "question": "Will Lindsay Clancy be the #1 searched person on Google this year?",
            "slug": "will-lindsay-clancy-be-the-1-searched-person-on-google-this-year",
            "entry_shares": 22.0,
            "bid_yes_px": 0.34,
            "bid_no_px": 0.63,
            "daily_pool_usd": 175.0,
            "rewards_max_spread_cents": 4.5,
            "tick_size": 0.01,
            "fee_rate": 0.0,
            "fee_exponent": 1.0,
            "neg_risk": True,
            "managed_faml_quoter": True,
            "market_liquidity_usd": 26437.0,
            "volume_24hr": 1500.0,
            "market_age_hours": 1000.0,
            "candle_expiry_ts": now_f + 30.0 * 86400.0,
            "entry_ts": now_f - 600.0,
            "heartbeat_ts": now_f - 2.0,
        }
        pend = {
            f"{slot_id}_YES": {**common, "lp2a_leg": "YES", "token_id": y_tok, "bid_px": 0.34, "order_id": "oid_y_1", "entry_order_id": "oid_y_1", "notional_usd": 7.48},
            f"{slot_id}_NO": {**common, "lp2a_leg": "NO", "token_id": n_tok, "bid_px": 0.63, "order_id": "oid_n_1", "entry_order_id": "oid_n_1", "notional_usd": 13.86},
        }
        with tempfile.TemporaryDirectory() as td:
            empty_cands = Path(td) / "v8_lp_cover_floor_candidates.json"
            empty_cands.write_text(json.dumps({"candidates": []}), encoding="utf-8")
            harv = types.SimpleNamespace(
                dry_run=False,
                executor=_DummyExec(),
                _pos_market_ws=ws,
                _v8_lp_2a_candidates_path=empty_cands,
                _last_known_collateral=215.51,
                state={
                    "live_bankroll": 215.51,
                    "active_positions": {},
                    "pending_entry_intents": pend,
                    "closed_positions": [],
                    "risk_halt": False,
                },
                strategy_cfg={
                    "riskless_boxes": {
                        "enable_v8_lp_2a_cover_floor_complete_set": True,
                        "v8_lp_2a_quote_mode": "DUAL_BUY",
                        "v8_lp_2a_strict_calm_mode": True,
                        "v8_lp_2a_allow_managed_loss_quoter": True,
                        "v8_lp_2a_defensive_behind_l1_ticks": 1,
                        "v8_lp_2a_front_exposed_wait_sec": 3.0,
                        "v8_lp_2a_min_bid_wall_3c_shares": 500.0,
                        "v8_lp_2a_min_below_bid_3c_shares": 150.0,
                        "v8_lp_2a_min_liquidity_hard_usd": 3000.0,
                        "v8_lp_2a_enable_in_place_repeg": True,
                    }
                },
                save_state=lambda: None,
            )
            res = step_v8_lp_2a_cover_floor_orchestrator(harv, now_ts=now_f)
            self.assertEqual(len(res.get("closed") or []), 0)
            self.assertIn(f"{slot_id}_YES", harv.state["pending_entry_intents"])
            self.assertIn(f"{slot_id}_NO", harv.state["pending_entry_intents"])


if __name__ == "__main__":
    unittest.main()
