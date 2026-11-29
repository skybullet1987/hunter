import asyncio
import json
import types
import unittest
from typing import Any, Dict

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

from src.polymarket_research import alpha_124_shadow_daemon as a124_mod
from src.polymarket_research.riskless_protocol_v2_expansion import (
    augment_uma_proposed_from_universe_and_polygon,
    evaluate_clinched_ws_book_snipe_impl,
    register_clinched_ws_watch_cand_impl,
)


def _mk_ws(books: Dict[str, Dict[str, Any]]) -> Any:
    class _FakeWS:
        def get_book(self, tok: str, max_age_sec: float = 2.0):
            return books.get(str(tok))

        def seed_book(self, tok: str, bk: Dict[str, Any]):
            books[str(tok)] = bk

        def subscribe_tokens_immediate(self, toks):
            pass

    return _FakeWS()


def _mk_harvester(books: Dict[str, Dict[str, Any]]) -> Any:
    return types.SimpleNamespace(
        dry_run=True,
        active_positions={},
        pending_entry_intents={},
        _clinched_ws_watchlist={},
        _pos_market_ws=_mk_ws(books),
        _last_known_collateral=220.0,
        live_bankroll=220.0,
        total_account_equity=220.0,
        _current_equity_tier="HYPER_GROWTH",
    )


def _mk_bond1_cand(now_ts: float, tok_win: str, tok_opp: str) -> Dict[str, Any]:
    return {
        "box_type": "SINGLE_LEG_LOCK",
        "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
        "asset": "SPORTS_ASSISTS",
        "dedupe_key": "BOND1_7309517",
        "pair_dedupe_key": "BOND1_7309517",
        "event_id": "1362205",
        "leg_a_token_id": tok_win,
        "leg_a_opp_token_id": tok_opp,
        "leg_a_market_id": "7309517",
        "leg_a_condition_id": "0x" + "4d" * 32,
        "leg_a_side": "YES",
        "leg_a_label": "SPORTS_ASSISTS Yes",
        "leg_a_fee_rate": 0.0,
        "leg_a_fee_exponent": 1.0,
        "leg_a_neg_risk": False,
        "expiry_ts": now_ts + 1800.0,
        "max_box_cost_net": 0.996,
        "max_opp_bid": 0.025,
        "p_model": 1.0,
        "hold_to_maturity": True,
        "umaResolutionStatus": "proposed",
        "proposal_age_sec": 3660.0,
    }


def _mk_gamma_uma_mkt(mid: str, statuses: Any, status: str = "proposed") -> Dict[str, Any]:
    return {
        "id": mid,
        "conditionId": "0x" + "aa" * 32,
        "questionID": "0x" + "bb" * 32,
        "negRisk": False,
        "slug": f"devin-booker-assists-{mid}",
        "question": "Devin Booker: Assists O/U 5.5",
        "description": "NBA official box score resolution.",
        "sportsMarketType": "assists",
        "outcomes": json.dumps(["Yes", "No"]),
        "clobTokenIds": json.dumps([f"1{mid}1", f"1{mid}2"]),
        "outcomePrices": json.dumps(["0.99", "0.01"]),
        "acceptingOrders": True,
        "enableOrderBook": True,
        "closed": False,
        "archived": False,
        "umaResolutionStatus": status,
        "umaResolutionStatuses": json.dumps(statuses) if isinstance(statuses, list) else statuses,
        "resolvedBy": "0x65070be91477460d8a7aeeb94ef92fe056c2f2a7",
        "endDate": "2026-11-26T01:30:00Z",
        "volume24hr": 50000.0,
        "liquidity": 25000.0,
    }


class TestV1285Bond1DisputeGuards(unittest.TestCase):
    def test_01_stale_bond1_ws_watchlist_vetoes_and_evicts_after_90s(self) -> None:
        """v12.8.5 replay of mkt=7309517: WS_SNIPE MUST veto & evict BOND1 watchlist entries >90s stale."""
        t0 = 1_795_668_116.0  # 04:41:56 UTC (last upstream refresh)
        tok_win, tok_opp = "1071341348137502004", "2071341348137502004"
        books = {
            tok_win: {
                "bids": [{"price": "0.990", "size": "50"}],
                "asks": [{"price": "0.995", "size": "14"}],
            },
            tok_opp: {
                "bids": [{"price": "0.004", "size": "50"}],
                "asks": [{"price": "0.020", "size": "50"}],
            },
        }
        h = _mk_harvester(books)
        self.assertTrue(register_clinched_ws_watch_cand_impl(h, _mk_bond1_cand(t0, tok_win, tok_opp), now_ts=t0))
        self.assertIn(tok_win, h._clinched_ws_watchlist)

        # 5 minutes later (04:46:56 UTC): upstream dropped the disputed market -> stale >90s MUST veto & evict
        snipe_stale = evaluate_clinched_ws_book_snipe_impl(h, tok_win, now_ts=t0 + 300.0)
        self.assertIsNone(snipe_stale, "Stale (>90s) BOND1 watchlist entry MUST NOT snipe!")
        self.assertNotIn(tok_win, h._clinched_ws_watchlist, "Stale BOND1 watchlist entry MUST be evicted!")

    def test_02_fresh_bond1_bid_collapse_dispute_shield_blocks_92c_bid_allows_99c_bid(self) -> None:
        """v12.8.5: Fresh BOND1 snipe MUST veto when winning best_bid crashed <$0.94 (dispute dump), allow healthy $0.99 bid."""
        t0 = 1_795_668_400.0
        tok_win, tok_opp = "1071341348137502005", "2071341348137502005"
        books = {
            tok_win: {
                "bids": [{"price": "0.920", "size": "50"}],
                "asks": [{"price": "0.995", "size": "14"}],
            },
            tok_opp: {
                "bids": [{"price": "0.004", "size": "50"}],
                "asks": [{"price": "0.020", "size": "50"}],
            },
        }
        h = _mk_harvester(books)
        self.assertTrue(register_clinched_ws_watch_cand_impl(h, _mk_bond1_cand(t0, tok_win, tok_opp), now_ts=t0))

        # Collapsed bid ($0.920) vs $0.995 panic ask -> VETOED at 0ms latency!
        self.assertIsNone(
            evaluate_clinched_ws_book_snipe_impl(h, tok_win, now_ts=t0 + 10.0),
            "Bid-collapsed ($0.92) BOND1 market MUST be vetoed as probable live dispute!",
        )

        # Healthy undisputed book ($0.990 bid vs $0.995 ask, fresh 15s) -> ALLOWED!
        books[tok_win]["bids"] = [{"price": "0.990", "size": "50"}]
        snipe_ok = evaluate_clinched_ws_book_snipe_impl(h, tok_win, now_ts=t0 + 15.0)
        self.assertIsNotNone(snipe_ok, "Fresh healthy BOND1 snipe ($0.99 bid / $0.995 ask) MUST succeed!")
        assert snipe_ok is not None
        self.assertEqual(snipe_ok["leg_a_market_id"], "7309517")

    def test_03_discover_uma_blocks_registry_resurrection_of_disputed_history_market(self) -> None:
        """v12.8.5: SQLite reg_found (lacking umaResolutionStatuses) MUST NOT resurrect a PRIOR_DISPUTE_HISTORY market."""
        now_ts = 1_795_668_400.0
        disputed_hist_mkt = _mk_gamma_uma_mkt(
            "7309517",
            statuses=["proposed", "disputed", "proposed", "disputed", "proposed"],
            status="proposed",
        )
        clean_mkt = _mk_gamma_uma_mkt("7309999", statuses=["proposed"], status="proposed")
        # Stale SQLite row lacks umaResolutionStatuses (mimics _load_registry_proposed_uma_markets)
        stale_reg_row = dict(disputed_hist_mkt)
        stale_reg_row.pop("umaResolutionStatuses", None)

        async def _run() -> None:
            d = a124_mod.Alpha124ShadowDaemon(single_scan=True, riskless_bridge_only=True)
            d.uma_onchain_cache = {"7309517": (now_ts, {"verified": True})}
            d._load_registry_proposed_uma_markets = lambda _t: {"7309517": stale_reg_row}  # type: ignore[method-assign]

            async def _mock_fetch(url: str, timeout: float = 5.0):
                if "offset=0" in url and "/markets?" in url and "end_date_max" not in url:
                    return [disputed_hist_mkt, clean_mkt]
                return []

            d.fetch_json = _mock_fetch  # type: ignore[method-assign]
            try:
                await d.discover_uma_proposed_markets(now_ts)
                self.assertNotIn("7309517", d.uma_proposed_markets, "Prior-disputed market MUST NOT be resurrected by SQLite!")
                self.assertIn("7309999", d.uma_proposed_markets, "Clean undisputed market MUST still be discovered!")
                self.assertGreater(float(d._uma_poly_disputed_ids.get("7309517", 0.0)), now_ts)
                self.assertNotIn("7309517", d.uma_onchain_cache)
            finally:
                st_ex = d.__dict__.pop("_state_io_executor", None)
                if st_ex is not None:
                    st_ex.shutdown(wait=True)

        asyncio.run(_run())

    def test_04_augment_uma_records_prior_dispute_history_into_disputed_map(self) -> None:
        """v12.8.5: augment_uma_proposed_from_universe_and_polygon quarantines PRIOR_DISPUTE_HISTORY markets for 2h."""
        now_ts = 1_795_668_400.0
        disputed_hist_mkt = _mk_gamma_uma_mkt(
            "7309517",
            statuses=["proposed", "disputed", "proposed"],
            status="proposed",
        )

        async def _mock_fetch(url: str, timeout: float = 4.5):
            if "id=7309517" in url:
                return [disputed_hist_mkt]
            return []

        dm = types.SimpleNamespace(
            uma_proposed_markets={"7309517": {"id": "7309517"}},
            uma_onchain_cache={"7309517": (now_ts, {"verified": True})},
            fetch_json=_mock_fetch,
            universe_markets=[],
        )
        # First force it not in proposed_map so need_mids hydrates it from Gamma
        dm.uma_proposed_markets = {}
        res = asyncio.run(
            augment_uma_proposed_from_universe_and_polygon(
                dm, now_ts, poll_fn=lambda _bn: (101, ["7309517"], [])
            )
        )
        self.assertEqual(res["added"], 0)
        self.assertNotIn("7309517", dm.uma_proposed_markets)
        self.assertNotIn("7309517", dm.uma_onchain_cache)
        self.assertGreater(float(dm._uma_poly_disputed_ids.get("7309517", 0.0)), now_ts)

    def test_05_v1288_htm_passive_recycle_cancels_non_terminal_dust_order_before_close(self) -> None:
        """v12.8.8: When passive HTM recycle fills 8.99/9.00 sh (rem<=0.02) while still LIVE (non-terminal), cancel residual dust before closing."""
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            maybe_manage_passive_htm_early_maker_recycle,
        )

        canceled = []
        released = []
        closed = []

        class _Ex:
            def get_order_fill_summary(self, oid, tok):
                return {"order_id": oid, "matched": 8.99, "terminal": False, "status": "LIVE"}

            def cancel_order(self, oid):
                canceled.append(oid)
                return {"is_canceled": True}

            def release_inventory(self, reservation_id=None):
                released.append(reservation_id)

            def invalidate_collateral_cache(self):
                pass

        pos = {
            "market_id": "7362434",
            "token_id": "TOK_7362434",
            "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
            "hold_to_maturity_lock": True,
            "is_single_leg_lock": True,
            "is_dominance_box": False,
            "is_liquidating": False,
            "entry_price": 0.996,
            "entry_shares": 9.0,
            "remaining_shares": 9.0,
            "target_exit_price": 0.998,
            "exit_order_id": "0xbdae08f1906be4d51b",
            "_htm_passive_recycle_active": True,
            "candle_expiry_ts": 1_795_726_683.0,
        }

        def _rec(p, summ, px, taker=False):
            m = float(summ.get("matched", 0.0))
            p["filled_exit_shares"] = m
            p["realized_exit_cash"] = round(m * px, 6)
            p["remaining_shares"] = round(max(0.0, float(p["entry_shares"]) - m), 6)
            return True

        h = types.SimpleNamespace(
            dry_run=False,
            executor=_Ex(),
            _record_order_summary=_rec,
            save_state=lambda: None,
            _close_position=lambda tid, p, st, rsn, won=True: closed.append((tid, st, rsn, won)),
        )
        ok = asyncio.run(
            maybe_manage_passive_htm_early_maker_recycle(
                h,
                "MKR_LOCK1_LIVE_SPORTS_TOTALS_1795726683_62434",
                pos,
                {"bids": [{"price": 0.997, "size": 100.0}], "asks": [{"price": 0.998, "size": 50.0}]},
                now_ts=1_795_720_000.0,
            )
        )
        self.assertTrue(ok)
        self.assertEqual(canceled, ["0xbdae08f1906be4d51b"], "Non-terminal 0.01sh dust SELL order MUST be canceled before closing!")
        self.assertEqual(released, ["0xbdae08f1906be4d51b"])
        self.assertEqual(len(closed), 1)
        self.assertEqual(closed[0][2], "HTM_PASSIVE_MAKER_RECYCLE_FILLED")

    def test_06_v1289_lp2a_and_v6_ledger_snapshot_shared_dicts_safely(self) -> None:
        """v12.8.9: Shared harvester dicts (pending_entry_intents / active_positions) are snapshot-iterated via list(...) so concurrent asyncio mutations never raise RuntimeError."""
        import threading
        from src.polymarket_research.riskless_protocol_v2_expansion import is_market_busy_for_scaling
        from src.polymarket_research.v6_restriction_and_capital_allocator import (
            build_harvester_exposure_specs,
            sync_harvester_capital_reservation_ledger,
        )

        pend = {f"I_{i}": {"market_id": f"M_{i}", "notional_usd": 5.0} for i in range(40)}
        act = {f"P_{i}": {"market_id": f"M_{i}", "notional_usd": 5.0, "status": "POSITION_CONFIRMED", "hold_to_maturity_lock": True, "inventory_reconciled": True} for i in range(40)}
        h = types.SimpleNamespace(
            pending_entry_intents=pend,
            active_positions=act,
            _prepost_sll_events={},
            _active_maker_orders={},
            live_bankroll=200.0,
            total_account_equity=215.0,
            dry_run=True,
        )
        stop_ev = threading.Event()
        errors = []

        def _mutator():
            n = 100
            while not stop_ev.is_set():
                n += 1
                k = f"DYN_{n % 50}"
                pend[k] = {"market_id": f"M_{n}", "notional_usd": 5.0}
                act[k] = {"market_id": f"M_{n}", "notional_usd": 5.0, "status": "POSITION_CONFIRMED", "hold_to_maturity_lock": True, "inventory_reconciled": True}
                pend.pop(f"DYN_{(n - 10) % 50}", None)
                act.pop(f"DYN_{(n - 10) % 50}", None)

        t = threading.Thread(target=_mutator, daemon=True)
        t.start()
        try:
            for i in range(150):
                try:
                    is_market_busy_for_scaling(h, f"M_{i % 20}")
                    build_harvester_exposure_specs(h, now_ts=1_795_730_000.0)
                    sync_harvester_capital_reservation_ledger(h, now_ts=1_795_730_000.0)
                except RuntimeError as exc:
                    errors.append(str(exc))
                    break
        finally:
            stop_ev.set()
            t.join(timeout=2.0)
        self.assertEqual(errors, [], f"Concurrent dict mutation triggered RuntimeError: {errors}")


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
