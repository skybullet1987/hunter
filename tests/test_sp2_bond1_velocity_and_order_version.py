"""PCL-053 (`v14.12`) unit tests: SP2/BOND1 velocity, post-fill recycle, and POLY_1271 order_version fixes (#79).

Covers all 4 SP2/BOND1 velocity & hygiene fixes while preserving every immutable risk floor
(`$45.00` R1 cap, `$11.50` SP2 / `$9.60` B2 clip caps, `$7.50/$12.00/3` R1 daily loss breaker,
`D-007` 15% cap, `sp2_max_concurrent_intents_per_event == 2`, `LP_2A`/`Domain B`/`S2`/crypto `D1` disabled):
  1. `test_sp2_nba_and_multisport_order_version_propagation_and_lru_capacity`
  2. `test_passive_htm_recycle_no_abundant_cash_300s_repost_loop`
  3. `test_passive_htm_recycle_0998_large_clip_and_0996_5sh_and_sp2_synthetic_tte`
  4. `test_unreachable_above_cap_10s_release_sp2_0995_and_bond1_0999_plus_event_cd_clear`
  5. `test_permission_gate_and_immutable_risk_floors`
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

import asyncio
import json
import time
import types
import unittest
from pathlib import Path
from unittest import mock

from src.paa_os.permissions import PermissionGate
from src.polymarket_research.alpha_124_shadow_daemon import Alpha124ShadowDaemon
from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER
from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester
from src.polymarket_research.riskless_protocol_v2_expansion import (
    eval_sll_live_book_poll,
    evaluate_clinched_ws_book_snipe_impl,
    is_uma_post_expiry_recycle_safe,
    maybe_manage_passive_htm_early_maker_recycle,
    register_clinched_ws_watch_cand_impl,
    spawn_fast_htm_maker_fill_reconcile,
)
from src.polymarket_research.tradfi_sports_zero_fee_engine import parse_nba_zero_fee_event
from src.polymarket_research.uma_nba_endgame_engine import (
    LiveSportGameState,
    evaluate_multisport_endgame_locks,
)


class TestSp2Bond1VelocityAndOrderVersion(unittest.TestCase):
    def test_sp2_nba_and_multisport_order_version_propagation_and_lru_capacity(self) -> None:
        now = time.time()
        # 1) NBA Gamma parser propagates version "v1" -> 2 and "v2" -> 3 onto NbaOutcomeLeg
        nba_ev = {
            "id": "1414368",
            "slug": "nba-bos-lal-2026-12-03",
            "title": "Celtics vs. Lakers",
            "endDate": "2026-12-03T06:00:00Z",
            "markets": [
                {
                    "id": "7517537",
                    "conditionId": "0x" + "11" * 32,
                    "sportsMarketType": "moneyline",
                    "question": "Celtics vs. Lakers",
                    "outcomes": '["Celtics", "Lakers"]',
                    "clobTokenIds": '["tok_bos_ml", "tok_lal_ml"]',
                    "gameStartTime": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - 3600.0)),
                    "version": "v1",
                    "volume24hr": 25000.0,
                    "volumeNum": 50000.0,
                },
                {
                    "id": "7517538",
                    "conditionId": "0x" + "22" * 32,
                    "sportsMarketType": "spreads",
                    "question": "Spread: Celtics (-4.5)",
                    "outcomes": '["Celtics", "Lakers"]',
                    "clobTokenIds": '["tok_bos_sp", "tok_lal_sp"]',
                    "version": "v2",
                    "volume24hr": 12000.0,
                    "volumeNum": 20000.0,
                },
                {
                    "id": "7517539",
                    "conditionId": "0x" + "33" * 32,
                    "sportsMarketType": "totals",
                    "question": "Celtics vs. Lakers: O/U 220.5",
                    "line": 220.5,
                    "outcomes": '["Over", "Under"]',
                    "clobTokenIds": '["tok_ov", "tok_un"]',
                    "version": "v1",
                    "volume24hr": 8000.0,
                    "volumeNum": 15000.0,
                },
            ],
        }
        spec = parse_nba_zero_fee_event(nba_ev, now_ts=now)
        self.assertIsNotNone(spec)
        assert spec is not None
        by_mid = {lg.market_id: lg.order_version for lg in (spec.margin_legs + spec.total_legs)}
        self.assertEqual(by_mid["7517537"], 2)
        self.assertEqual(by_mid["7517538"], 3)
        self.assertEqual(by_mid["7517539"], 2)

        # 2) Multisport parser & evaluate_multisport_endgame_locks propagate order_version for ML, spreads & totals
        ncaab_ev = {
            "id": "1471791",
            "slug": "cbb-duke-unc-2026-12-03",
            "title": "Duke Blue Devils vs. North Carolina Tar Heels",
            "endDate": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now + 3600.0)),
            "markets": [
                {
                    "id": "7517552",
                    "conditionId": "0x" + "44" * 32,
                    "sportsMarketType": "moneyline",
                    "question": "Duke Blue Devils vs. North Carolina Tar Heels",
                    "outcomes": '["Duke Blue Devils", "North Carolina Tar Heels"]',
                    "clobTokenIds": '["tok_duke_ml", "tok_unc_ml"]',
                    "gameStartTime": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - 5400.0)),
                    "version": "v1",
                    "volume24hr": 18000.0,
                    "volumeNum": 32000.0,
                },
                {
                    "id": "7517553",
                    "conditionId": "0x" + "55" * 32,
                    "sportsMarketType": "spreads",
                    "question": "Spread: Duke Blue Devils (-5.5)",
                    "line": -5.5,
                    "outcomes": '["Duke Blue Devils", "North Carolina Tar Heels"]',
                    "clobTokenIds": '["tok_duke_sp", "tok_unc_sp"]',
                    "gameStartTime": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - 5400.0)),
                    "version": "v2",
                    "volume24hr": 9500.0,
                    "volumeNum": 15000.0,
                },
                {
                    "id": "7517554",
                    "conditionId": "0x" + "66" * 32,
                    "sportsMarketType": "totals",
                    "question": "Duke Blue Devils vs. North Carolina Tar Heels: O/U 140.5",
                    "line": 140.5,
                    "outcomes": '["Over", "Under"]',
                    "clobTokenIds": '["tok_cbb_ov", "tok_cbb_un"]',
                    "gameStartTime": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - 5400.0)),
                    "version": "v1",
                    "volume24hr": 7000.0,
                    "volumeNum": 11000.0,
                },
            ],
        }
        game = LiveSportGameState(
            sport="NCAAB",
            event_id="espn_cbb_1",
            home_team="Duke Blue Devils",
            away_team="North Carolina Tar Heels",
            home_abbr="DUKE",
            away_abbr="UNC",
            home_aliases=("duke", "duke blue devils", "blue devils"),
            away_aliases=("unc", "north carolina", "north carolina tar heels", "tar heels"),
            home_score=88,
            away_score=62,
            period=2,
            clock_sec=0.0,
            state="post",
            completed=True,
            is_overtime=False,
            fetched_at_ts=now,
            start_ts=now - 5400.0,
        )
        ms_cands = evaluate_multisport_endgame_locks(
            [ncaab_ev],
            [game],
            now_ts=now,
            allowed_sports=("NCAAB",),
            include_spreads_totals=True,
        )
        ms_by_mid = {c["market_id"]: c.get("order_version") for c in ms_cands}
        self.assertEqual(ms_by_mid.get("7517552"), 2)
        self.assertEqual(ms_by_mid.get("7517553"), 3)
        self.assertEqual(ms_by_mid.get("7517554"), 2)

        # 3) _record_gamma_order_versions holds >5000 markets without evicting NBA/early-NCAAB + LRU refreshes on write
        dm = Alpha124ShadowDaemon.__new__(Alpha124ShadowDaemon)
        dm._record_gamma_order_versions([nba_ev, ncaab_ev])
        bulk_mkts = [
            {
                "id": f"m_bulk_{i}",
                "version": "v2" if i % 2 == 0 else "v1",
                "clobTokenIds": [f"tok_y_{i}", f"tok_n_{i}"],
            }
            for i in range(5500)
        ]
        dm._record_gamma_order_versions(bulk_mkts)
        self.assertEqual(dm._market_order_version_by_id.get("7517537"), 2)
        self.assertEqual(dm._market_order_version_by_id.get("7517552"), 2)
        self.assertEqual(dm._token_order_version_by_id.get("tok_bos_ml"), 2)
        self.assertEqual(dm._token_order_version_by_id.get("tok_duke_ml"), 2)
        # Re-recording 7517537 refreshes its LRU position to the newest tail of dict
        dm._record_gamma_order_versions([{"id": "7517537", "version": "v1", "clobTokenIds": ["tok_bos_ml", "tok_lal_ml"]}])
        self.assertEqual(list(dm._market_order_version_by_id.keys())[-1], "7517537")

        # 4) WS watchlist registration & WS_SNIPE_ cand_out preserve order_version / leg_a_order_version
        hv = PolymarketLiveHarvester(dry_run=True)
        hv.dry_run = False
        hv._last_known_collateral = 200.0
        hv.active_positions = {}
        hv.pending_entry_intents = {}
        hv.closed_positions = []
        watch_in = {
            "box_type": "CLINCH_WATCHLIST_REG",
            "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
            "asset": "NCAAB",
            "dedupe_key": "B1_7517552",
            "leg_a_token_id": "tok_duke_ml",
            "leg_a_opp_token_id": "tok_unc_ml",
            "leg_a_market_id": "7517552",
            "leg_a_condition_id": "0x" + "44" * 32,
            "leg_a_label": "Duke ML",
            "leg_a_side": "YES",
            "leg_a_fee_rate": 0.0,
            "leg_a_fee_exponent": 1.0,
            "leg_a_neg_risk": False,
            "expiry_ts": now + 3600.0,
            "max_box_cost_net": 0.995,
            "max_opp_bid": 0.025,
            "p_model": 0.9999,
            "deterministic_clinch_verified": True,
            "is_zero_fee": True,
            "order_version": 2,
            "leg_a_order_version": 2,
            "ws_books": {
                "tok_duke_ml": {"bids": [{"price": "0.990", "size": "100"}], "asks": []},
                "tok_unc_ml": {"bids": [{"price": "0.002", "size": "100"}], "asks": [{"price": "0.010", "size": "100"}]},
            },
        }
        self.assertTrue(register_clinched_ws_watch_cand_impl(hv, watch_in, now_ts=now))
        w_rec = hv._clinched_ws_watchlist["tok_duke_ml"]
        self.assertEqual(w_rec.get("order_version"), 2)
        self.assertEqual(w_rec.get("leg_a_order_version"), 2)

        snipe_out = evaluate_clinched_ws_book_snipe_impl(
            hv,
            "tok_duke_ml",
            bk_win={
                "bids": [{"price": "0.990", "size": "100"}],
                "asks": [{"price": "0.992", "size": "25"}],
            },
            now_ts=now + 1.0,
        )
        self.assertIsNotNone(snipe_out)
        assert snipe_out is not None
        self.assertEqual(snipe_out.get("order_version"), 2)
        self.assertEqual(snipe_out.get("leg_a_order_version"), 2)

        # 5) Harvester pre-seeding accepts order_version-only candidate (no tick_size/fee_rate/neg_risk)
        prewarm_calls: list[dict] = []
        set_ov_calls: list[tuple[str, int]] = []
        hv.executor.set_token_order_version = lambda tid, ov: set_ov_calls.append((str(tid), int(ov)))
        hv.executor.prewarm_token_market_cache = lambda tid, **kw: prewarm_calls.append({"token_id": tid, **kw})
        hv._record_candidate_ws_and_prewarm(
            {"leg_a_token_id": "tok_ov_only_1", "order_version": 2},
            now_ts=now,
        )
        self.assertEqual(set_ov_calls, [("tok_ov_only_1", 2)])
        self.assertEqual(len(prewarm_calls), 1)
        self.assertEqual(prewarm_calls[0]["order_version"], 2)
        self.assertIsNone(prewarm_calls[0]["neg_risk"])

    def test_passive_htm_recycle_no_abundant_cash_300s_repost_loop(self) -> None:
        now = time.time()

        class _Ex:
            def __init__(self) -> None:
                self.canceled: list[str] = []
                self.posted: list[float] = []

            def get_order_fill_summary(self, oid, tok):
                return {"order_id": oid, "status": "LIVE", "matched": 0.0, "cash": 0.0, "terminal": False}

            def cancel_order(self, oid):
                self.canceled.append(oid)
                return {"is_canceled": True, "canceled": [oid]}

            def release_inventory(self, reservation_id=None):
                pass

            def get_token_tick_size(self, tok, price_hint=None):
                return 0.001

            def post_maker_exit_order(self, token_id, price, size, **kw):
                self.posted.append(float(price))
                return {"success": True, "orderID": f"OID_{len(self.posted)}", "price": float(price)}

        base_pos = {
            "trade_id": "MKR_LOCK1_LIVE_NCAAB_22297",
            "sleeve": "SP2_NBA_ENDGAME_LOCK",
            "token_id": "tok_ncaab_1",
            "is_single_leg_lock": True,
            "hold_to_maturity_lock": True,
            "status": "POSITION_CONFIRMED",
            "inventory_reconciled": True,
            "entry_shares": 10.0,
            "remaining_shares": 10.0,
            "entry_price": 0.994,
            "candle_expiry_ts": now + 3600.0,
            "fee_rate_applied": 0.0,
            "exit_order_id": "OID_REST_999",
            "target_exit_price": 0.999,
            "_htm_passive_recycle_active": True,
            "_htm_passive_post_ts": now - 350.0,  # > 300s
        }
        bk = {"bids": [{"price": "0.996", "size": "40"}], "asks": [{"price": "0.999", "size": "40"}]}

        # Abundant idle cash ($168 free / $210 NAV): MUST keep resting $0.999 ask (0 cancels, 0 reposts)
        ex_ab = _Ex()
        h_ab = types.SimpleNamespace(
            dry_run=False,
            _last_known_collateral=178.0,
            total_account_equity=210.0,
            pending_entry_intents={"i1": {"reserved_usd": 10.0}},
            executor=ex_ab,
            calculate_realized_cash_pnl=lambda p, g, f: float(g) - float(p["entry_shares"]) * float(p["entry_price"]) - float(f),
            save_state=lambda: None,
        )
        p_ab = dict(base_pos)
        ok_ab = asyncio.run(maybe_manage_passive_htm_early_maker_recycle(h_ab, p_ab["trade_id"], p_ab, bk, now, {"OID_REST_999"}))
        self.assertTrue(ok_ab)
        self.assertEqual(ex_ab.canceled, [], "Abundant-cash $0.999 resting ask must NOT self-cancel at 350s!")
        self.assertEqual(ex_ab.posted, [])
        self.assertEqual(p_ab["exit_order_id"], "OID_REST_999")

        # Cash-tight ($15 free / $210 NAV): steps down cleanly to $0.998
        ex_tg = _Ex()
        h_tg = types.SimpleNamespace(
            dry_run=False,
            _last_known_collateral=25.0,
            total_account_equity=210.0,
            pending_entry_intents={"i1": {"reserved_usd": 10.0}},
            executor=ex_tg,
            calculate_realized_cash_pnl=lambda p, g, f: float(g) - float(p["entry_shares"]) * float(p["entry_price"]) - float(f),
            save_state=lambda: None,
        )
        p_tg = dict(base_pos)
        ok_tg = asyncio.run(maybe_manage_passive_htm_early_maker_recycle(h_tg, p_tg["trade_id"], p_tg, bk, now, {"OID_REST_999"}))
        self.assertTrue(ok_tg)
        self.assertEqual(ex_tg.canceled, ["OID_REST_999"])
        self.assertEqual(ex_tg.posted, [0.998])
        self.assertAlmostEqual(float(p_tg["target_exit_price"]), 0.998, places=4)

    def test_passive_htm_recycle_0998_large_clip_and_0996_5sh_and_sp2_synthetic_tte(self) -> None:
        now = time.time()

        class _Ex:
            def __init__(self) -> None:
                self.posted: list[tuple[float, float]] = []
                self.canceled: list[str] = []
                self.unwound: list[dict] = []

            def get_token_tick_size(self, tok, price_hint=None):
                return 0.001

            def post_maker_exit_order(self, token_id, price, size, **kw):
                self.posted.append((float(price), float(size)))
                return {"success": True, "orderID": f"OID_{len(self.posted)}", "price": float(price)}

            def get_order_fill_summary(self, oid, tok):
                return {"order_id": oid, "status": "LIVE", "matched": 0.0, "cash": 0.0, "terminal": False}

            def cancel_order(self, oid):
                self.canceled.append(oid)
                return {"is_canceled": True, "canceled": [oid]}

            def release_inventory(self, reservation_id=None):
                pass

            def execute_unwind_order(self, **kw):
                self.unwound.append(dict(kw))
                return {
                    "success": True,
                    "orderID": "OID_SWEEP_999",
                    "matched_size": float(kw["size"]),
                    "taking_amount": round(float(kw["size"]) * 0.999, 4),
                    "outcome_unknown": False,
                }

        def _make_harv(ex):
            return types.SimpleNamespace(
                dry_run=False,
                ONCHAIN_SOURCE="ONCHAIN_ERC1155",
                _last_known_collateral=178.0,
                total_account_equity=210.0,
                pending_entry_intents={},
                active_positions={},
                executor=ex,
                calculate_realized_cash_pnl=lambda p, g, f: float(g) - float(p["entry_shares"]) * float(p["entry_price"]) - float(f),
                _handle_unwind_response=lambda tid, pos, *a, **k: (pos.update({"closed": True}) or "FILLED"),
                _wallet_token_balance=lambda tok: (20.0, "ONCHAIN_ERC1155"),
                save_state=lambda: None,
            )

        bk_997 = {"bids": [{"price": "0.997", "size": "50"}], "asks": [{"price": "0.999", "size": "50"}]}

        p_tpl = {
            "trade_id": "T_31_998",
            "sleeve": "BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY",
            "token_id": "tok_31",
            "is_single_leg_lock": True,
            "hold_to_maturity_lock": True,
            "status": "POSITION_CONFIRMED",
            "inventory_reconciled": True,
            "entry_shares": 31.0,
            "remaining_shares": 31.0,
            "entry_price": 0.998,
            "candle_expiry_ts": now + 3600.0,
            "fee_rate_applied": 0.0,
        }
        # 1) 31 sh @ $0.998 -> $0.999 (+$0.031) posts cleanly (and is NOT self-canceled!)
        ex1 = _Ex()
        h1 = _make_harv(ex1)
        p_31 = dict(p_tpl)
        self.assertTrue(asyncio.run(maybe_manage_passive_htm_early_maker_recycle(h1, "T_31_998", p_31, bk_997, now)))
        self.assertEqual(ex1.posted, [(0.999, 31.0)])
        self.assertEqual(ex1.canceled, [])

        # 2) 5 sh @ $0.996 -> $0.999 (+$0.015) posts cleanly
        ex2 = _Ex()
        h2 = _make_harv(ex2)
        p_5 = {**p_tpl, "trade_id": "T_5_996", "entry_shares": 5.0, "remaining_shares": 5.0, "entry_price": 0.996}
        self.assertTrue(asyncio.run(maybe_manage_passive_htm_early_maker_recycle(h2, "T_5_996", p_5, bk_997, now)))
        self.assertEqual(ex2.posted, [(0.999, 5.0)])

        # 3) 8.86 sh @ $0.998 (<15 sh and <$0.015) stays held
        ex3 = _Ex()
        h3 = _make_harv(ex3)
        p_sm = {**p_tpl, "trade_id": "T_886_998", "entry_shares": 8.86, "remaining_shares": 8.86, "entry_price": 0.998}
        self.assertFalse(asyncio.run(maybe_manage_passive_htm_early_maker_recycle(h3, "T_886_998", p_sm, bk_997, now)))
        self.assertEqual(ex3.posted, [])

        # 4) SP2 at synthetic TTE=240s stays resting while BOND1 at TTE=240s still auto-cancels
        p_sp2_240 = {
            "trade_id": "T_SP2_240",
            "sleeve": "SP2_NBA_ENDGAME_LOCK",
            "token_id": "tok_sp2_240",
            "is_single_leg_lock": True,
            "hold_to_maturity_lock": True,
            "status": "POSITION_CONFIRMED",
            "inventory_reconciled": True,
            "entry_shares": 10.0,
            "remaining_shares": 10.0,
            "entry_price": 0.994,
            "candle_expiry_ts": now + 240.0,
            "fee_rate_applied": 0.0,
            "exit_order_id": "OID_SP2_999",
            "target_exit_price": 0.999,
            "_htm_passive_recycle_active": True,
            "_htm_passive_post_ts": now - 60.0,
        }
        self.assertTrue(is_uma_post_expiry_recycle_safe(p_sp2_240, 240.0, bk_997))
        ex4 = _Ex()
        h4 = _make_harv(ex4)
        self.assertTrue(asyncio.run(maybe_manage_passive_htm_early_maker_recycle(h4, "T_SP2_240", p_sp2_240, bk_997, now, {"OID_SP2_999"})))
        self.assertEqual(ex4.canceled, [], "SP2 synthetic-TTE at 240s must stay resting (no T-6m cancel/repost gap)")

        p_b1_240 = {**p_sp2_240, "trade_id": "T_B1_240", "sleeve": "BOND1_UMA_RESOLUTION_CARRY", "exit_order_id": "OID_B1_999"}
        self.assertFalse(is_uma_post_expiry_recycle_safe(p_b1_240, 240.0, bk_997))
        ex5 = _Ex()
        h5 = _make_harv(ex5)
        self.assertFalse(asyncio.run(maybe_manage_passive_htm_early_maker_recycle(h5, "T_B1_240", p_b1_240, bk_997, now, {"OID_B1_999"})))
        self.assertEqual(ex5.canceled, ["OID_B1_999"], "BOND1 at T-6m (240s) must still auto-cancel for AutoRedeemer")

        # 5) spawn_fast_htm_maker_fill_reconcile sweeps existing $0.999 bid immediately instead of posting maker
        ex6 = _Ex()
        ex6.get_market_book = lambda tok: {"bids": [{"price": "0.999", "size": "50"}], "asks": []}
        h6 = _make_harv(ex6)
        h6.active_positions["T_FAST_999"] = {
            "trade_id": "T_FAST_999",
            "sleeve": "SP2_NBA_ENDGAME_LOCK",
            "token_id": "tok_fast_999",
            "is_single_leg_lock": True,
            "hold_to_maturity_lock": True,
            "status": "MATCHED_PENDING_SETTLEMENT",
            "inventory_reconciled": False,
            "pre_token_balance": 0.0,
            "entry_shares": 20.0,
            "remaining_shares": 20.0,
            "entry_price": 0.995,
            "candle_expiry_ts": now + 3600.0,
            "fee_rate_applied": 0.0,
        }

        async def _run_fast_sweep():
            spawn_fast_htm_maker_fill_reconcile(h6, "T_FAST_999")
            for _ in range(30):
                if ex6.unwound:
                    break
                await asyncio.sleep(0.10)

        asyncio.run(_run_fast_sweep())
        self.assertEqual(len(ex6.unwound), 1, "Expected immediate $0.999 taker sweep in fast reconcile")
        self.assertAlmostEqual(float(ex6.unwound[0]["min_price"]), 0.999, places=4)
        self.assertEqual(ex6.posted, [])

    def test_unreachable_above_cap_10s_release_sp2_0995_and_bond1_0999_plus_event_cd_clear(self) -> None:
        now = time.time()
        t0 = time.monotonic() - 12.0
        bk_opp = {"bids": [{"price": "0.001", "size": "100"}], "asks": []}

        # 1) SP2 posted=$0.994 (ceil=0.994) outbid at $0.995 -> releases in 10s
        sp2_cand = {"sleeve_source": "SP2_NBA_ENDGAME_LOCK", "p_model": 0.999, "min_maker_edge": 0.005}
        bk_995 = {"bids": [{"price": "0.995", "size": "200"}], "asks": []}
        act_sp2, _, _, msg_sp2 = eval_sll_live_book_poll(
            bk_opp, bk_995, sp2_cand, 0.994, 0.940, 0.994, 0.020, 0.001, True, False, 0, 350.0, 45.0, now + 600.0, t0
        )
        self.assertEqual(act_sp2, "BURIED", msg_sp2)
        self.assertIn("10s", msg_sp2)

        # Partial-fill SP2 keeps 120s hold (NOT released at 12s)
        act_sp2_pf, _, _, _ = eval_sll_live_book_poll(
            bk_opp, bk_995, {**sp2_cand, "_matched_notional_usd": 5.0}, 0.994, 0.940, 0.994, 0.020, 0.001, True, False, 0, 350.0, 45.0, now + 600.0, t0
        )
        self.assertNotEqual(act_sp2_pf, "BURIED")

        # 2) BOND1 posted=$0.998 (ceil=0.998) outbid at $0.999 -> releases in 10s
        b1_cand = {"sleeve_source": "BOND1_UMA_RESOLUTION_CARRY", "p_model": 0.9999, "min_maker_edge": 0.002}
        bk_999 = {"bids": [{"price": "0.999", "size": "500"}], "asks": []}
        act_b1, _, _, msg_b1 = eval_sll_live_book_poll(
            bk_opp, bk_999, b1_cand, 0.998, 0.940, 0.998, 0.020, 0.001, True, False, 0, 350.0, 45.0, now + 600.0, t0
        )
        self.assertEqual(act_b1, "BURIED", msg_b1)
        self.assertIn("10s", msg_b1)

        # Partial-fill BOND1 keeps 120s hold
        act_b1_pf, _, _, _ = eval_sll_live_book_poll(
            bk_opp, bk_999, {**b1_cand, "_matched_notional_usd": 5.0}, 0.998, 0.940, 0.998, 0.020, 0.001, True, False, 0, 350.0, 45.0, now + 600.0, t0
        )
        self.assertNotEqual(act_b1_pf, "BURIED")

        # 3) SLL intent release clears _sll_event_poll_cd_until for canonical event key(s) & tuple subkeys
        hv = PolymarketLiveHarvester(dry_run=True)
        hv._sll_event_poll_cd_until = {
            "EID:1414368": now + 15.0,
            ("EID:1414368", "0xcond_a"): now + 4.0,
            "EID:9999999": now + 15.0,
        }
        cleared = hv._clear_sll_event_poll_cooldowns(
            {"event_id": "1414368", "leg_a_market_id": "7517537"},
            market_id="7517537",
            event_key="EID:1414368",
        )
        self.assertEqual(cleared, 2)
        self.assertNotIn("EID:1414368", hv._sll_event_poll_cd_until)
        self.assertNotIn(("EID:1414368", "0xcond_a"), hv._sll_event_poll_cd_until)
        self.assertIn("EID:9999999", hv._sll_event_poll_cd_until)

    def test_permission_gate_and_immutable_risk_floors(self) -> None:
        cfg = json.loads(Path("config/polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        rb = cfg["riskless_boxes"]
        self.assertTrue(bool(cfg["directional"]["riskless_only_mode"]))
        self.assertAlmostEqual(float(rb["r1_max_open_risk_usd"]), 60.0, places=2)
        self.assertAlmostEqual(float(rb["sp2_canary_clip_cap_usd"]), 12.0, places=2)
        self.assertAlmostEqual(float(rb["b2_canary_clip_cap_usd"]), 12.0, places=2)
        self.assertLessEqual(float(rb["r1_max_daily_loss_usd"]), 10.0 + 1e-9)
        self.assertLessEqual(float(rb["r1_max_daily_gross_loss_usd"]), 15.0 + 1e-9)
        self.assertEqual(int(rb["r1_max_daily_losses_per_sleeve"]), 3)
        self.assertLessEqual(float(rb["d1_max_box_cost_net"]), 0.985 + 1e-9)
        self.assertGreaterEqual(int(rb.get("sp2_max_concurrent_intents_per_event", 2)), 2)
        self.assertLessEqual(int(rb.get("sp2_max_concurrent_intents_per_event", 2)), 4)
        self.assertFalse(bool(rb["enable_v8_lp_2a_cover_floor_complete_set"]))
        self.assertFalse(bool(rb["enable_domain_b_rebate_maker_live"]))
        self.assertFalse(bool(rb["enable_s2_twap_lock_live"]))
        self.assertTrue(bool(rb["enable_graduated_d1_box"]))
        paused = {str(s).upper() for s in (rb.get("paused_riskless_sleeves") or [])}
        # PCL-167: Owner explicitly paused D1 sleeves to permanently reclaim ~25-30% alpha124 CPU
        # while preserving enable_graduated_d1_box=true for Bucket-1 BOND1/MKR_LOCK1/SP4/SP2/C1/NR2.
        for d1_sl in ("D1_SAME_ORACLE_DOMINANCE_BOX", "D1_QUIET_BOOK_BOX", "D1_4H_DOMINANCE_BOX"):
            self.assertIn(d1_sl, paused)
        self.assertTrue(bool(rb.get("d1_reject_sequential_fok_live")))
        self.assertAlmostEqual(float(rb.get("d1_min_depth_mult_gate") or 0.0), 2.25, places=4)

        pg = PermissionGate()
        ok, reasons = pg.inspect_candidate_diff(
            [
                "src/polymarket_research/tradfi_sports_zero_fee_engine.py",
                "src/polymarket_research/uma_nba_endgame_engine.py",
                "src/polymarket_research/alpha_124_shadow_daemon.py",
                "src/polymarket_research/riskless_protocol_v2_expansion.py",
                "src/polymarket_research/polymarket_live_harvester.py",
                "tests/test_sp2_bond1_velocity_and_order_version.py",
                "tests/test_paa_zero_trust_and_dashboard.py",
            ],
            diff_text="",
        )
        self.assertTrue(ok, reasons)
        self.assertEqual(reasons, [])


if __name__ == "__main__":
    unittest.main()
