#!/usr/bin/env python3
"""
Unit & Regression Tests for PCL-043:
  - Option 1: Live SP2 multi-sport spreads/totals/monotonic Overs, B2 sub-$1 & HYPE/LINK/ENA parser,
              BOND1 cash-scarcity recycle gate, R1 B2 anti-starvation reserve, idle-cash stalk guard.
  - Option 2: 0ms Harvester-Native D1 WS Scanner (multi-pair shared token, swapped horizons, guards).
  - Option 3: Closed-positions archive disk seeding, silent-eviction prevention, monotonic lifetime
              reconcile_authoritative_ledger + LP rewards, idempotent backfill, 2-tranche unwind
              accumulation, MODE_4B residual promotion, D1 makingAmount/SHARES fee, LP_2A hygiene.
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

import asyncio
import collections
import json
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER
from src.polymarket_research.riskless_protocol_v2_expansion import (
    D1_WS_NATIVE_MAX_PAIRS,
    build_d1_ws_prewarm_reg,
    eval_ws_d1_dominance_pair_impl,
    maybe_early_profit_recycle_htm_lock,
    maybe_manage_passive_htm_early_maker_recycle,
    on_ws_book_change_impl,
    prepare_sll_stalk_guard,
    register_d1_ws_pair_impl,
    step_v11_mode_4b_maker_fok_canary,
)


def _patch_gov(snap):
    return mock.patch.object(
        type(GLOBAL_GOVERNANCE_MANAGER), "snapshot", new_callable=mock.PropertyMock, return_value=snap
    )


class _DummyWS:
    def __init__(self, books=None):
        self.books = dict(books or {})
        self.subscribed = []

    def get_book(self, tok_id, max_age_sec=2.0):
        return self.books.get(str(tok_id))

    def subscribe_tokens_immediate(self, toks):
        self.subscribed.append(list(toks))


class _DummyLoop:
    def call_soon_threadsafe(self, fn, *args):
        fn(*args)


class _DummyEvent:
    def __init__(self):
        self.set_count = 0

    def set(self):
        self.set_count += 1


def _make_harvester(books=None):
    hv = types.SimpleNamespace(
        active_positions={},
        pending_entry_intents={},
        _pos_market_ws=_DummyWS(books),
        _fast_d1_cand_lines=collections.deque(),
        _main_loop=_DummyLoop(),
        _fast_d1_box_event=_DummyEvent(),
        _trigger_notify_event=_DummyEvent(),
        _seen_d1_box_keys=set(),
        _seen_d1_box_order={},
        _d1_retry_cooldown_until={},
        _d1_market_inflight=set(),
        _d1_inflight_keys=set(),
        _notify_sll_ws_book_change=lambda tok, loop: None,
    )
    from src.polymarket_research.riskless_protocol_v2_expansion import enqueue_fast_d1_cand_impl

    hv._enqueue_fast_d1_cand = lambda cand: enqueue_fast_d1_cand_impl(hv, cand)
    return hv


def _make_reg(
    pair_key="BTC_90001_90002",
    asset="BTC",
    tok_a="tok_a",
    tok_b="tok_b",
    opp_a="opp_a",
    opp_b="opp_b",
    mid_a="90001",
    mid_b="90002",
    horizon_a="15m",
    horizon_b="5m",
    pair_horizons="15m_5m",
    expiry_ts=1_800_000_200.0,
    now_ts=1_800_000_000.0,
    strike_sources_verified=True,
    neg_risk_a=False,
    neg_risk_b=False,
    fee_rate=0.0,
):
    leg_a = {
        "token_id": tok_a,
        "opp_token_id": opp_a,
        "market_id": mid_a,
        "condition_id": f"cid_{mid_a}",
        "label": f"{horizon_a.upper()}_UP",
        "side": "UP",
        "horizon": horizon_a,
        "strike": 90000.0,
        "fee_rate": fee_rate,
        "fee_exponent": 1.0,
        "neg_risk": neg_risk_a,
    }
    leg_b = {
        "token_id": tok_b,
        "opp_token_id": opp_b,
        "market_id": mid_b,
        "condition_id": f"cid_{mid_b}",
        "label": f"{horizon_b.upper()}_DOWN",
        "side": "DOWN",
        "horizon": horizon_b,
        "strike": 90200.0,
        "fee_rate": fee_rate,
        "fee_exponent": 1.0,
        "neg_risk": neg_risk_b,
    }
    dom_info = {
        "regime": f"{horizon_a.upper()}_UP_PLUS_{horizon_b.upper()}_DOWN",
        "k_low": 90000.0,
        "k_high": 90200.0,
        "corridor_bps": 22.2,
    }
    return build_d1_ws_prewarm_reg(
        pair_key,
        asset,
        leg_a,
        leg_b,
        expiry_ts,
        now_ts,
        dom_info=dom_info,
        pair_horizons=pair_horizons,
        volume_24hr=50000.0,
        strike_sources_verified=strike_sources_verified,
    )


class TestPCL043NativeD1WsScanner(unittest.TestCase):
    def test_register_guards_verified_neg_risk_kmia_and_bounds(self):
        now_ts = 1_800_000_000.0
        hv = _make_harvester()

        self.assertFalse(register_d1_ws_pair_impl(hv, _make_reg(strike_sources_verified=False, now_ts=now_ts), now_ts=now_ts))

        reg_no_nr = _make_reg(now_ts=now_ts)
        reg_no_nr.pop("leg_a_neg_risk", None)
        self.assertFalse(register_d1_ws_pair_impl(hv, reg_no_nr, now_ts=now_ts))

        self.assertFalse(register_d1_ws_pair_impl(hv, _make_reg(mid_a="6707502", now_ts=now_ts), now_ts=now_ts))

        self.assertTrue(register_d1_ws_pair_impl(hv, _make_reg(now_ts=now_ts), now_ts=now_ts))
        self.assertEqual(len(hv._d1_ws_pairs), 1)
        self.assertIn("tok_a", hv._d1_ws_pair_by_tok)
        self.assertIn("tok_b", hv._d1_ws_pair_by_tok)
        self.assertEqual(len(hv._pos_market_ws.subscribed), 1)

        reg_4h = _make_reg(
            pair_key="BTC_90009_90001",
            tok_a="tok_4h",
            tok_b="tok_a",
            opp_a="opp_4h",
            opp_b="opp_a",
            mid_a="90009",
            mid_b="90001",
            horizon_a="4h",
            horizon_b="15m",
            pair_horizons="4h_15m",
            expiry_ts=now_ts + 600.0,
            now_ts=now_ts,
        )
        self.assertTrue(register_d1_ws_pair_impl(hv, reg_4h, now_ts=now_ts))
        self.assertEqual(len(hv._d1_ws_pairs), 2)
        self.assertEqual(len(hv._d1_ws_pair_by_tok["tok_a"]), 2)

        hv_cap = _make_harvester()
        for i in range(D1_WS_NATIVE_MAX_PAIRS + 10):
            r = _make_reg(
                pair_key=f"BTC_{1000+i}_{2000+i}",
                tok_a=f"ta_{i}",
                tok_b=f"tb_{i}",
                mid_a=str(1000 + i),
                mid_b=str(2000 + i),
                now_ts=now_ts + i * 0.01,
                expiry_ts=now_ts + 250.0,
            )
            self.assertTrue(register_d1_ws_pair_impl(hv_cap, r, now_ts=now_ts + i * 0.01))
        self.assertLessEqual(len(hv_cap._d1_ws_pairs), D1_WS_NATIVE_MAX_PAIRS)

    def test_eval_triggers_0ms_on_arb_and_enforces_cap_antibox_dedupe_and_killswitch(self):
        now_ts = 1_800_000_000.0
        bk_a = {"bids": [{"price": "0.45", "size": "50"}], "asks": [{"price": "0.47", "size": "40"}]}
        bk_b = {"bids": [{"price": "0.47", "size": "50"}], "asks": [{"price": "0.49", "size": "40"}]}
        opp_ok_a = {"bids": [], "asks": [{"price": "0.55", "size": "40"}]}
        opp_ok_b = {"bids": [], "asks": [{"price": "0.53", "size": "40"}]}
        hv = _make_harvester({"tok_a": bk_a, "tok_b": bk_b, "opp_a": opp_ok_a, "opp_b": opp_ok_b})
        self.assertTrue(register_d1_ws_pair_impl(hv, _make_reg(now_ts=now_ts, expiry_ts=now_ts + 180.0), now_ts=now_ts))

        gov_snap = {
            "riskless_boxes": {
                "enable_internal_d1_ws_scanner": True,
                "d1_max_box_cost_net": 0.985,
                "gatling_base_clip_d1_usd": 22.0,
                "paused_riskless_sleeves": [],
            }
        }
        with _patch_gov(gov_snap):
            cand = eval_ws_d1_dominance_pair_impl(hv, "tok_a", bk_a, now_ts=now_ts)
            self.assertIsNotNone(cand)
            self.assertEqual(cand["box_type"], "DOMINANCE_BOX")
            self.assertEqual(cand["dedupe_key"], "D1_BTC_90001_90002")
            self.assertTrue(cand["native_ws_scan"])
            self.assertEqual(cand["detector_book_src"], "HARVESTER_WS+HARVESTER_WS")
            self.assertLessEqual(cand["box_cost_net"], 0.985)

            self.assertIsNone(eval_ws_d1_dominance_pair_impl(hv, "tok_a", bk_a, now_ts=now_ts + 5.0))

            bk_a_imp = {"bids": [{"price": "0.45", "size": "50"}], "asks": [{"price": "0.46", "size": "40"}]}
            self.assertIsNotNone(eval_ws_d1_dominance_pair_impl(hv, "tok_a", bk_a_imp, now_ts=now_ts + 5.0))

            bk_exp = {"bids": [{"price": "0.49", "size": "50"}], "asks": [{"price": "0.51", "size": "40"}]}
            self.assertIsNone(eval_ws_d1_dominance_pair_impl(hv, "tok_a", bk_exp, now_ts=now_ts + 15.0))

            hv._pos_market_ws.books["opp_a"] = {"bids": [], "asks": [{"price": "0.40", "size": "40"}]}
            hv._pos_market_ws.books["opp_b"] = {"bids": [], "asks": [{"price": "0.40", "size": "40"}]}
            bk_a_imp2 = {"bids": [{"price": "0.44", "size": "50"}], "asks": [{"price": "0.45", "size": "40"}]}
            self.assertIsNone(eval_ws_d1_dominance_pair_impl(hv, "tok_a", bk_a_imp2, now_ts=now_ts + 25.0))

        gov_off = {"riskless_boxes": {"enable_internal_d1_ws_scanner": False}}
        hv._pos_market_ws.books["opp_a"] = opp_ok_a
        hv._pos_market_ws.books["opp_b"] = opp_ok_b
        with _patch_gov(gov_off):
            self.assertIsNone(eval_ws_d1_dominance_pair_impl(hv, "tok_a", bk_a_imp2, now_ts=now_ts + 40.0))

    def test_swapped_horizon_leg_order_uses_shorter_horizon_max_rem(self):
        now_ts = 1_800_000_000.0
        bk_a = {"bids": [{"price": "0.45", "size": "50"}], "asks": [{"price": "0.47", "size": "40"}]}
        bk_b = {"bids": [{"price": "0.47", "size": "50"}], "asks": [{"price": "0.49", "size": "40"}]}
        hv = _make_harvester({"tok_15m": bk_a, "tok_4h": bk_b})
        reg = _make_reg(
            pair_key="BTC_90009_90001",
            tok_a="tok_15m",
            tok_b="tok_4h",
            mid_a="90001",
            mid_b="90009",
            horizon_a="15m",
            horizon_b="4h",
            pair_horizons="4h_15m",
            expiry_ts=now_ts + 600.0,
            now_ts=now_ts,
        )
        self.assertTrue(register_d1_ws_pair_impl(hv, reg, now_ts=now_ts))
        gov_snap = {"riskless_boxes": {"enable_internal_d1_ws_scanner": True, "d1_max_box_cost_net": 0.985}}
        with _patch_gov(gov_snap):
            cand = eval_ws_d1_dominance_pair_impl(hv, "tok_15m", bk_a, now_ts=now_ts)
            self.assertIsNotNone(cand)
            self.assertEqual(cand["sleeve_source"], "D1_4H_DOMINANCE_BOX")
            self.assertEqual(cand["dedupe_key"], "D1_BTC_90009_90001")

    def test_on_ws_book_change_enqueues_multi_pair_shared_token_hits(self):
        now_ts = 1_800_000_000.0
        bk_shared = {"bids": [{"price": "0.45", "size": "50"}], "asks": [{"price": "0.47", "size": "40"}]}
        bk_5m = {"bids": [{"price": "0.47", "size": "50"}], "asks": [{"price": "0.49", "size": "40"}]}
        bk_4h = {"bids": [{"price": "0.47", "size": "50"}], "asks": [{"price": "0.48", "size": "40"}]}
        hv = _make_harvester({"tok_15m": bk_shared, "tok_5m": bk_5m, "tok_4h": bk_4h})
        self.assertTrue(
            register_d1_ws_pair_impl(
                hv,
                _make_reg(
                    pair_key="BTC_90001_90002",
                    tok_a="tok_15m",
                    tok_b="tok_5m",
                    mid_a="90001",
                    mid_b="90002",
                    horizon_a="15m",
                    horizon_b="5m",
                    pair_horizons="15m_5m",
                    expiry_ts=now_ts + 180.0,
                    now_ts=now_ts,
                ),
                now_ts=now_ts,
            )
        )
        self.assertTrue(
            register_d1_ws_pair_impl(
                hv,
                _make_reg(
                    pair_key="BTC_90009_90001",
                    tok_a="tok_4h",
                    tok_b="tok_15m",
                    mid_a="90009",
                    mid_b="90001",
                    horizon_a="4h",
                    horizon_b="15m",
                    pair_horizons="4h_15m",
                    expiry_ts=now_ts + 180.0,
                    now_ts=now_ts,
                ),
                now_ts=now_ts,
            )
        )
        gov_snap = {"riskless_boxes": {"enable_internal_d1_ws_scanner": True, "d1_max_box_cost_net": 0.985}}
        with _patch_gov(gov_snap), mock.patch(
            "src.polymarket_research.riskless_protocol_v2_expansion.time.time", return_value=now_ts
        ):
            on_ws_book_change_impl(hv, "tok_15m", bk_shared, hv._main_loop, hv._trigger_notify_event)
        self.assertEqual(len(hv._fast_d1_cand_lines), 2)
        emitted = [json.loads(ln) for ln in hv._fast_d1_cand_lines]
        self.assertEqual({c["dedupe_key"] for c in emitted}, {"D1_BTC_90001_90002", "D1_BTC_90009_90001"})


class TestPCL043Option1LiveCoverageAndProfitRetention(unittest.TestCase):
    def test_sp2_non_nba_spreads_totals_monotonic_over_and_ot_trap_veto(self):
        from src.polymarket_research.uma_nba_endgame_engine import (
            LiveSportGameState,
            evaluate_multisport_endgame_locks,
        )

        now_ts = 1_796_097_600.0
        # Live MNF Panthers 38-20 Buccaneers, Q4 80s left (58 total pts, +18 margin)
        nfl_game = LiveSportGameState(
            sport="NFL",
            event_id="espn_mnf_1",
            home_team="Carolina Panthers",
            away_team="Tampa Bay Buccaneers",
            home_abbr="CAR",
            away_abbr="TB",
            home_aliases=("carolina panthers", "panthers"),
            away_aliases=("tampa bay buccaneers", "buccaneers"),
            home_score=38,
            away_score=20,
            period=4,
            clock_sec=80.0,
            state="in",
            completed=False,
            is_overtime=False,
            fetched_at_ts=now_ts - 5.0,
            start_ts=now_ts - 9000.0,
        )
        ev = {
            "id": "ev_mnf_1",
            "slug": "nfl-car-tb-2026-12-01",
            "seriesSlug": "nfl-2026",
            "title": "Panthers vs. Buccaneers",
            "tags": [{"slug": "sports"}, {"slug": "nfl"}],
            "endDate": "2026-12-01T06:00:00Z",
            "markets": [
                {
                    "id": "m_sp_75",
                    "conditionId": "c_sp75",
                    "slug": "nfl-car-tb-spread-7pt5",
                    "question": "Spread: Panthers (-7.5)",
                    "sportsMarketType": "spreads",
                    "line": -7.5,
                    "outcomes": '["Panthers", "Buccaneers"]',
                    "clobTokenIds": '["tok_pan_75", "tok_tb_75"]',
                    "gameStartTime": "2026-12-01T01:15:00Z",
                    "negRisk": False,
                },
                {
                    "id": "m_tot_525",
                    "conditionId": "c_tot525",
                    "slug": "nfl-car-tb-total-52pt5",
                    "question": "Panthers vs. Buccaneers: O/U 52.5",
                    "sportsMarketType": "totals",
                    "line": 52.5,
                    "outcomes": '["Over", "Under"]',
                    "clobTokenIds": '["tok_ov_525", "tok_un_525"]',
                    "gameStartTime": "2026-12-01T01:15:00Z",
                    "negRisk": False,
                },
                {
                    "id": "m_1h_veto",
                    "conditionId": "c_1h",
                    "slug": "nfl-car-tb-1h-total",
                    "question": "1H Panthers vs. Buccaneers: O/U 24.5",
                    "sportsMarketType": "totals",
                    "line": 24.5,
                    "outcomes": '["Over", "Under"]',
                    "clobTokenIds": '["tok_1h_o", "tok_1h_u"]',
                    "gameStartTime": "2026-12-01T01:15:00Z",
                    "negRisk": False,
                },
            ],
        }
        # Default (include_spreads_totals=False) preserves exact legacy moneyline-only behavior
        self.assertEqual(evaluate_multisport_endgame_locks([ev], {"NFL": [nfl_game]}, now_ts=now_ts), [])

        # Opt-in include_spreads_totals=True unlocks Panthers -7.5 (cush=10.5 @ 80s -> 0.982) + clinched Over 52.5 (0.999)
        locks = evaluate_multisport_endgame_locks(
            [ev], {"NFL": [nfl_game]}, now_ts=now_ts, include_spreads_totals=True
        )
        by_mid = {c["market_id"]: c for c in locks}
        self.assertEqual(set(by_mid.keys()), {"m_sp_75", "m_tot_525"})
        self.assertEqual(by_mid["m_tot_525"]["mode"], "LIVE_TOTAL_OVER_LOCKED")
        self.assertEqual(by_mid["m_tot_525"]["p_model"], 0.999)
        self.assertEqual(by_mid["m_tot_525"]["token_id"], "tok_ov_525")
        self.assertEqual(by_mid["m_sp_75"]["mode"], "LIVE_SPREAD_ENDGAME_LOCK")
        self.assertEqual(by_mid["m_sp_75"]["token_id"], "tok_pan_75")
        self.assertGreaterEqual(by_mid["m_sp_75"]["p_model"], 0.982)

        # OT-trap veto: close 24-20 game (margin=4 <= 8.5 OT band) MUST NOT lock underdog Buccaneers +14.5!
        close_game = LiveSportGameState(
            sport="NFL",
            event_id="espn_mnf_2",
            home_team="Carolina Panthers",
            away_team="Tampa Bay Buccaneers",
            home_abbr="CAR",
            away_abbr="TB",
            home_aliases=("carolina panthers", "panthers"),
            away_aliases=("tampa bay buccaneers", "buccaneers"),
            home_score=24,
            away_score=20,
            period=4,
            clock_sec=35.0,
            state="in",
            completed=False,
            is_overtime=False,
            fetched_at_ts=now_ts - 5.0,
            start_ts=now_ts - 9000.0,
        )
        ev_ot = dict(ev, markets=[dict(ev["markets"][0], id="m_sp_145", question="Spread: Panthers (-14.5)", line=-14.5)])
        self.assertEqual(
            evaluate_multisport_endgame_locks([ev_ot], {"NFL": [close_game]}, now_ts=now_ts, include_spreads_totals=True),
            [],
        )

    def test_b2_sub1_doge_ena_hype_link_parser_and_altcoin_registry(self):
        from src.polymarket_research.barrier_onetouch_svi_engine import (
            ASSET_BINANCE_SYMBOL,
            HIT_SERIES,
            parse_hit_event,
        )
        from src.polymarket_research.r3_pure_r0_models import b3_parse_barrier_direction

        self.assertIn("LINK", ASSET_BINANCE_SYMBOL)
        self.assertIn("ENA", ASSET_BINANCE_SYMBOL)
        self.assertTrue(any(a == "LINK" for a, _, _ in HIT_SERIES))
        self.assertTrue(any(a == "ENA" for a, _, _ in HIT_SERIES))

        # Explicit arrow-prefixed sub-$1 group labels parse cleanly; bare prose decimals stay fail-closed
        self.assertEqual(b3_parse_barrier_direction("Will Dogecoin reach $0.20 in November?", "↑ 0.20"), "UP")
        self.assertEqual(b3_parse_barrier_direction("Will Ethena dip to $0.08 in November?", "↓ 0.08"), "DOWN")
        self.assertIsNone(b3_parse_barrier_direction("Will Dogecoin reach 0.20 in November?", ""))

        def _mk_ev(slug, title, q, gl, pair_tok, url_path, mid):
            desc = (
                f'This market will immediately resolve to "Yes" if any Binance 1 minute candle for {pair_tok} '
                'during the month specified in the title (from 00:00 AM ET on the first day to 11:59 PM ET on the last) '
                'has a final High price equal to or greater than the price specified in the title. Otherwise, this market will resolve to "No."\n\n'
                f'The resolution source for this market is Binance, specifically the {pair_tok} High prices available at '
                f'https://www.binance.com/en/{url_path}, with the chart settings on "1m" for one-minute candles selected on the top bar.\n\n'
                f'Please note that the outcome of this market depends solely on the price data from the Binance {pair_tok} trading pair. '
                'Prices from other exchanges, different trading pairs, or spot markets will not be considered for the resolution of this market.'
            )
            return {
                "id": f"ev_{mid}",
                "slug": slug,
                "title": title,
                "startDate": "2026-11-01T04:00:00Z",
                "endDate": "2026-12-01T05:00:00Z",
                "markets": [
                    {
                        "id": mid,
                        "conditionId": f"cid_{mid}",
                        "question": q,
                        "groupItemTitle": gl,
                        "description": desc,
                        "startDate": "2026-11-01T04:00:00Z",
                        "endDate": "2026-12-01T05:00:00Z",
                        "outcomes": '["Yes", "No"]',
                        "clobTokenIds": f'["ty_{mid}", "tn_{mid}"]',
                        "closed": False,
                        "active": True,
                    }
                ],
            }

        self.assertEqual(len(parse_hit_event(_mk_ev("doge-nov", "What price will Dogecoin hit in November?", "Will Dogecoin reach $0.20 in November?", "↑ 0.20", "DOGE/USDT", "trade/DOGE_USDT", "m_doge"), "DOGE", "MONTHLY", "dogecoin-hit-price-monthly")), 1)
        self.assertEqual(len(parse_hit_event(_mk_ev("hype-nov", "What price will Hyperliquid hit in November?", "Will Hyperliquid reach $108 in November?", "↑ 108", "HYPEUSDT", "futures/HYPEUSDT", "m_hype"), "HYPE", "MONTHLY", "hyperliquid-hit-price-monthly")), 1)
        self.assertEqual(len(parse_hit_event(_mk_ev("link-nov", "What price will Chainlink hit in November?", "Will Chainlink reach $22 in November?", "↑ 22", "LINK/USDT", "trade/LINK_USDT", "m_link"), "LINK", "MONTHLY", "chainlink-hit-price-monthly")), 1)
        self.assertEqual(len(parse_hit_event(_mk_ev("ena-nov", "What price will Ethena hit in November?", "Will Ethena reach $0.40 in November?", "↑ 0.40", "ENA/USDT", "trade/ENA_USDT", "m_ena"), "ENA", "MONTHLY", "ethena-hit-price-monthly")), 1)

    def test_bond1_early_recycle_gated_on_idle_cash_scarcity(self):
        now_f = 1_800_000_000.0
        posted_idle = []
        posted_tight = []
        unwound_idle = []

        class _Ex:
            def __init__(self, out_p, out_u):
                self._p, self._u = out_p, out_u

            def get_token_tick_size(self, tok, price_hint=None):
                return 0.001

            def post_maker_exit_order(self, token_id, price, size, side="SELL", neg_risk=None):
                self._p.append(float(price))
                return {"success": True, "orderID": "OID_1", "price": float(price)}

            def execute_unwind_order(self, token_id, size, side="SELL", min_price=0.998, neg_risk=None):
                self._u.append(float(min_price))
                return {"success": True, "matched_size": size, "taking_amount": size * min_price, "fee_usd": 0.0}

        pos = {
            "hold_to_maturity_lock": True,
            "is_single_leg_lock": True,
            "is_dominance_box": False,
            "is_liquidating": False,
            "resolved_winning_outcome": None,
            "token_id": "TOK_B1",
            "candle_expiry_ts": now_f + 3600.0,
            "remaining_shares": 10.0,
            "entry_shares": 10.0,
            "entry_price": 0.995,
            "status": "POSITION_CONFIRMED",
            "inventory_reconciled": True,
            "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
        }
        bk_998 = {"bids": [{"price": "0.998", "size": "50"}], "asks": [{"price": "0.999", "size": "50"}]}
        bk_997 = {"bids": [{"price": "0.997", "size": "50"}], "asks": [{"price": "0.999", "size": "50"}]}

        h_idle = types.SimpleNamespace(
            dry_run=False,
            _last_known_collateral=178.0,
            total_account_equity=210.0,
            pending_entry_intents={"i1": {"reserved_usd": 35.0}},
            executor=_Ex(posted_idle, unwound_idle),
            calculate_realized_cash_pnl=lambda p, g, f: float(g) - 9.95 - float(f),
            save_state=lambda: None,
        )
        # With $143 idle cash, passive maker holds for $0.999 (NOT $0.998 giveaway!)
        ok_p = asyncio.run(maybe_manage_passive_htm_early_maker_recycle(h_idle, "T1", dict(pos), bk_997, now_f))
        self.assertTrue(ok_p)
        self.assertEqual(posted_idle, [0.999])
        # With $143 idle cash, taker early recycle skips $0.998 bid (waits for $0.999 or $1.000 redemption)
        ok_t = asyncio.run(maybe_early_profit_recycle_htm_lock(h_idle, "T1", dict(pos), bk_998, now_f))
        self.assertFalse(ok_t)
        self.assertEqual(unwound_idle, [])

        # With tight cash ($15 free), $0.998 passive recycle activates normally to free working capital
        h_tight = types.SimpleNamespace(
            dry_run=False,
            _last_known_collateral=25.0,
            total_account_equity=210.0,
            pending_entry_intents={"i1": {"reserved_usd": 10.0}},
            executor=_Ex(posted_tight, []),
            calculate_realized_cash_pnl=lambda p, g, f: float(g) - 9.95 - float(f),
            save_state=lambda: None,
        )
        ok_pt = asyncio.run(maybe_manage_passive_htm_early_maker_recycle(h_tight, "T2", dict(pos), bk_997, now_f))
        self.assertTrue(ok_pt)
        self.assertEqual(posted_tight, [0.998])

    def test_r1_b2_subcap_reserves_sp2_headroom_inside_45_cap_and_idle_stalk_floor(self):
        from src.polymarket_research.stage_c_zero_loss_velocity import evaluate_r1_and_faml_daily_loss_breaker

        now_ts = 1_800_000_000.0
        cfg = {
            "enable_r1_daily_loss_breaker": True,
            "r1_max_open_risk_usd": 45.0,
            "r1_max_daily_loss_usd": 10.0,
            "r1_max_daily_gross_loss_usd": 15.0,
        }
        hv = types.SimpleNamespace(
            active_positions={
                "B2_1": {"sleeve": "B2_BARRIER_NO_LOCK", "remaining_cost_basis": 31.12},
            },
            pending_entry_intents={},
            closed_positions=[],
            _prepost_r1_reserved_usd={},
        )
        # B2 trying to add $9.60 (total $40.72 > $33.75 B2 sub-cap) is blocked to preserve $11.25 for SP2!
        veto_b2 = evaluate_r1_and_faml_daily_loss_breaker(
            hv, cfg, sleeve="B2_BARRIER_NO_LOCK", now_ts=now_ts, include_open_risk=True, candidate_notional_usd=9.60
        )
        self.assertIn("R1_B2_SUBCAP_SP2_RESERVE", str(veto_b2))
        # Meanwhile SP2 ($10.03 clip) passes cleanly INSIDE the $45.00 pooled cap ($41.15 < $45.00)!
        self.assertIsNone(
            evaluate_r1_and_faml_daily_loss_breaker(
                hv, cfg, sleeve="SP2_NBA_ENDGAME_LOCK", now_ts=now_ts, include_open_risk=True, candidate_notional_usd=10.03
            )
        )
        # Total cap ($45.00) is NEVER loosened: SP2 adding $15.00 ($46.12 >= $45.00) is still blocked!
        veto_tot = evaluate_r1_and_faml_daily_loss_breaker(
            hv, cfg, sleeve="SP2_NBA_ENDGAME_LOCK", now_ts=now_ts, include_open_risk=True, candidate_notional_usd=15.00
        )
        self.assertIn("R1_OPEN_RISK_PLUS_DD_CAP_REACHED", str(veto_tot))

        # Idle-cash stalk guard keeps buried hold at 35s for B2 at 1 strike, and escalates to 10s fast-release at >=2 strikes
        h_idle = types.SimpleNamespace(
            _sll_stalk_strikes={"dk1": (1, now_ts - 5.0)},
            _sll_event_stalk_until={"EVT:e1": now_ts + 40.0},
            _last_known_collateral=178.0,
            total_account_equity=210.0,
            pending_entry_intents={},
        )
        cand_b2 = {"sleeve_source": "B2_BARRIER_NO_LOCK", "expiry_ts": now_ts + 3600.0, "event_id": "e1"}
        hold_idle = prepare_sll_stalk_guard(h_idle, "dk1", cand_b2, 1, 5.0, 3, 60.0, now_ts, is_outbid_now=True)
        self.assertEqual(hold_idle, 35.0)
        h_idle._sll_stalk_strikes["dk1"] = (2, now_ts - 5.0)
        hold_esc = prepare_sll_stalk_guard(h_idle, "dk1", dict(cand_b2), 2, 5.0, 3, 60.0, now_ts, is_outbid_now=True)
        self.assertEqual(hold_esc, 10.0)

    def test_v145_htm_passive_recycle_999_does_not_self_cancel_loop(self):
        """Bottleneck A: Resting $0.999 SELL must not self-cancel on $0.998 bid when sweep would reject."""
        now_f = 1_800_000_000.0
        bk_998 = {"bids": [{"price": 0.998, "size": 100.0}], "asks": [{"price": 0.999, "size": 50.0}]}

        class _Ex:
            def __init__(self):
                self.canceled = []
                self.unwound = []

            def get_order_fill_summary(self, oid, tok):
                return {"order_id": oid, "status": "LIVE", "matched": 0.0, "cash": 0.0, "terminal": False}

            def cancel_order(self, oid):
                self.canceled.append(oid)
                return {"is_canceled": True, "canceled": [oid]}

            def execute_unwind_order(self, **kw):
                self.unwound.append(kw)
                return {"success": True, "orderID": "oid_sw", "matched_size": kw["size"], "taking_amount": kw["size"] * 0.998}

        base_pos = {
            "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
            "token_id": "tok_htm_loop",
            "status": "POSITION_CONFIRMED",
            "inventory_reconciled": True,
            "hold_to_maturity_lock": True,
            "is_single_leg_lock": True,
            "is_dominance_box": False,
            "entry_price": 0.996,
            "entry_shares": 6.97,
            "remaining_shares": 6.97,
            "candle_expiry_ts": now_f + 3600.0,
            "exit_order_id": "oid_999_rest",
            "target_exit_price": 0.999,
            "_htm_passive_recycle_active": True,
            "_htm_passive_post_ts": now_f - 1.0,
        }
        # 1. Abundant idle cash ($180 free): $0.998 sweep would reject (min_recycle_bid=0.999), so DO NOT cancel $0.999
        ex1 = _Ex()
        h1 = types.SimpleNamespace(
            dry_run=False,
            _last_known_collateral=190.0,
            total_account_equity=210.0,
            pending_entry_intents={"p1": {"reserved_usd": 10.0}},
            executor=ex1,
            calculate_realized_cash_pnl=lambda p, g, f: float(g) - float(p["entry_shares"]) * float(p["entry_price"]) - float(f),
            save_state=lambda: None,
        )
        p1 = dict(base_pos)
        self.assertTrue(asyncio.run(maybe_manage_passive_htm_early_maker_recycle(h1, "T1", p1, bk_998, now_f, {"oid_999_rest"})))
        self.assertEqual(ex1.canceled, [])
        self.assertEqual(p1["exit_order_id"], "oid_999_rest")

        # 2. Tight cash ($15 free), but 6.97 sh @ $0.996 -> $0.998 net=$0.0139 < $0.03 hurdle: DO NOT cancel $0.999
        ex2 = _Ex()
        h2 = types.SimpleNamespace(
            dry_run=False,
            _last_known_collateral=25.0,
            total_account_equity=210.0,
            pending_entry_intents={"p1": {"reserved_usd": 10.0}},
            executor=ex2,
            calculate_realized_cash_pnl=lambda p, g, f: float(g) - float(p["entry_shares"]) * float(p["entry_price"]) - float(f),
            save_state=lambda: None,
        )
        p2 = dict(base_pos)
        self.assertTrue(asyncio.run(maybe_manage_passive_htm_early_maker_recycle(h2, "T2", p2, bk_998, now_f, {"oid_999_rest"})))
        self.assertEqual(ex2.canceled, [])
        self.assertEqual(p2["exit_order_id"], "oid_999_rest")

        # 3. Tight cash ($15 free) + profitable 20 sh @ $0.995 -> $0.998 net=$0.06 >= $0.03: MUST cancel and sweep $0.998
        ex3 = _Ex()
        h3 = types.SimpleNamespace(
            dry_run=False,
            _last_known_collateral=25.0,
            total_account_equity=210.0,
            pending_entry_intents={"p1": {"reserved_usd": 10.0}},
            executor=ex3,
            calculate_realized_cash_pnl=lambda p, g, f: float(g) - float(p["entry_shares"]) * float(p["entry_price"]) - float(f),
            _handle_unwind_response=lambda *a, **k: "FILLED",
            save_state=lambda: None,
        )
        p3 = dict(base_pos, entry_price=0.995, entry_shares=20.0, remaining_shares=20.0)
        self.assertTrue(asyncio.run(maybe_manage_passive_htm_early_maker_recycle(h3, "T3", p3, bk_998, now_f, {"oid_999_rest"})))
        self.assertEqual(ex3.canceled, ["oid_999_rest"])
        self.assertEqual(len(ex3.unwound), 1)

    def test_v145_r1_b2_subcap_counts_concurrent_resting_and_prepost_b2(self):
        """Bottleneck B: Concurrent resting & pre-post B2 quotes must respect _b2_sub_cap so SP2 is never starved."""
        from src.polymarket_research.stage_c_zero_loss_velocity import evaluate_r1_and_faml_daily_loss_breaker

        now_ts = 1_800_000_000.0
        cfg = {
            "enable_r1_daily_loss_breaker": True,
            "r1_max_open_risk_usd": 45.0,
            "r1_max_daily_loss_usd": 10.0,
            "r1_max_daily_gross_loss_usd": 15.0,
        }
        hv = types.SimpleNamespace(
            active_positions={},
            pending_entry_intents={
                "MKR_LOCK1_LIVE_ETH_1": {"sleeve": "B2_BARRIER_NO_LOCK", "posted_notional_usd": 8.85, "matched_notional_usd": 0.0, "live_maker_anchor_inflight": True},
                "MKR_LOCK1_LIVE_SOL_2": {"sleeve": "B2_BARRIER_NO_LOCK", "posted_notional_usd": 8.85, "matched_notional_usd": 0.0, "live_maker_anchor_inflight": True},
            },
            closed_positions=[],
            _prepost_r1_reserved_usd={"MKR_LOCK1_LIVE_XRP_3": 8.85},
            _prepost_r1_sleeves={"MKR_LOCK1_LIVE_XRP_3": "B2_BARRIER_NO_LOCK"},
        )
        # 3 concurrent B2 quotes ($26.55) + 4th B2 ($8.85) = $35.40 > $33.75 -> BLOCKED!
        veto_b2_4th = evaluate_r1_and_faml_daily_loss_breaker(
            hv, cfg, sleeve="B2_BARRIER_NO_LOCK", now_ts=now_ts, include_open_risk=True, candidate_notional_usd=8.85
        )
        self.assertIn("R1_B2_SUBCAP_SP2_RESERVE", str(veto_b2_4th))
        # Already-resting B2 supervision (`include_open_risk=False`) MUST NOT self-cancel
        self.assertIsNone(
            evaluate_r1_and_faml_daily_loss_breaker(
                hv, cfg, sleeve="B2_BARRIER_NO_LOCK", now_ts=now_ts, include_open_risk=False, candidate_notional_usd=0.0
            )
        )
        # SP2 ($11.50) passes cleanly alongside the 3 resting B2 quotes (and even after all 3 fill: $26.55+$11.50=$38.05 < $45)!
        self.assertIsNone(
            evaluate_r1_and_faml_daily_loss_breaker(
                hv, cfg, sleeve="SP2_NBA_ENDGAME_LOCK", now_ts=now_ts, include_open_risk=True, candidate_notional_usd=11.50
            )
        )


class TestPCL043Option3LedgerRollupAndUnwindAccounting(unittest.TestCase):
    def test_load_state_seeds_archive_from_jsonl_and_no_silent_eviction_leaks(self):
        from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            sf = td_p / "live_harvester_state.json"
            arch_p = td_p / "closed_positions_archive.jsonl"

            rows_500 = [
                {
                    "trade_id": f"T_{i:04d}",
                    "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                    "market_id": f"m_{i}",
                    "notional_usd": 10.0,
                    "net_pnl_usd": 0.10,
                    "won": True,
                    "status": "SETTLED",
                    "exit_ts": 1_800_000_000.0 + i,
                }
                for i in range(500)
            ]
            # Seed archive with ONLY the last 57 rows (exact prod bug state!)
            with open(arch_p, "w", encoding="utf-8") as af:
                for r in rows_500[443:]:
                    af.write(json.dumps(r) + "\n")
            sf.write_text(
                json.dumps({"active_positions": {}, "closed_positions": rows_500, "pending_entry_intents": {}}),
                encoding="utf-8",
            )

            hv = PolymarketLiveHarvester(dry_run=True)
            hv.state_file = sf
            hv.load_state()
            self.assertEqual(len(hv._archived_closed_trade_ids), 57)
            hv.save_state()
            lines_after = [json.loads(ln) for ln in arch_p.read_text(encoding="utf-8").splitlines() if ln.strip()]
            self.assertEqual(len(lines_after), 500)
            self.assertEqual(len({r["trade_id"] for r in lines_after}), 500)

            # Append 5 more trades and call _evict_stale_caches() BEFORE save_state() -> ZERO silent loss!
            for j in range(500, 505):
                hv.closed_positions.append(
                    {
                        "trade_id": f"T_{j:04d}",
                        "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                        "market_id": f"m_{j}",
                        "notional_usd": 10.0,
                        "net_pnl_usd": 0.25,
                        "won": True,
                        "status": "SETTLED",
                        "exit_ts": 1_800_000_000.0 + j,
                    }
                )
            hv._evict_stale_caches(now_ts=1_800_001_000.0)
            self.assertEqual(len(hv.closed_positions), 500)
            self.assertEqual(hv.archived_closed_pnl_rollup["archived_count"], 5)
            self.assertAlmostEqual(hv.archived_closed_pnl_rollup["archived_net_pnl_usd"], 0.50, places=6)
            all_arch = [json.loads(ln) for ln in arch_p.read_text(encoding="utf-8").splitlines() if ln.strip()]
            self.assertEqual(len(all_arch), 505)

            # Also test _record_seen_shock_id() never silently truncates without rollup
            hv.closed_positions.append(
                {
                    "trade_id": "T_0505",
                    "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                    "market_id": "m_505",
                    "notional_usd": 10.0,
                    "net_pnl_usd": 0.30,
                    "won": True,
                    "status": "SETTLED",
                    "exit_ts": 1_800_000_600.0,
                }
            )
            hv._record_seen_shock_id("shock_1")
            self.assertEqual(len(hv.closed_positions), 500)
            self.assertEqual(hv.archived_closed_pnl_rollup["archived_count"], 6)

    def test_reconcile_authoritative_ledger_monotonic_across_500_eviction_and_lp_rewards(self):
        from scripts.paa_autonomous_controller import reconcile_authoritative_ledger
        from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            sf = td_p / "live_harvester_state.json"
            (td_p / "lp_rewards_ledger.json").write_text(
                json.dumps({"all_recorded_usd": 39.961721}), encoding="utf-8"
            )
            rows = []
            for i in range(500):
                pnl = -20.10 if i == 0 else (12.20 if i == 1 else 0.05)
                rows.append(
                    {
                        "trade_id": f"TR_{i:04d}",
                        "sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET" if i == 0 else "BOND1_UMA_RESOLUTION_CARRY",
                        "market_id": f"m_{i}",
                        "notional_usd": 20.0,
                        "net_pnl_usd": pnl,
                        "won": pnl > 0,
                        "status": "SETTLED",
                        "exit_ts": 1_800_000_000.0 + i,
                    }
                )
            sf.write_text(json.dumps({"active_positions": {}, "closed_positions": rows, "live_bankroll": 200.0}), encoding="utf-8")
            hv = PolymarketLiveHarvester(dry_run=True)
            hv.state_file = sf
            hv.load_state()
            hv.save_state()

            led1 = reconcile_authoritative_ledger(live_rpc_check=False, data_dir=td_p)
            self.assertEqual(led1["closed_trades_lifetime_count"], 500)
            self.assertAlmostEqual(led1["official_lp_rewards_realized_usd"], 39.9617, places=4)
            self.assertAlmostEqual(
                led1["verified_total_realized_pnl_incl_lp_rewards_usd"],
                round(led1["verified_realized_net_profit_usd"] + 39.961721, 4),
                places=3,
            )

            # Append 5 new trades (+0.10 each = +0.50 total), evicting TR_0000 (-20.10) and TR_0001 (+12.20)!
            for j in range(500, 505):
                hv.closed_positions.append(
                    {
                        "trade_id": f"TR_{j:04d}",
                        "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                        "market_id": f"m_{j}",
                        "notional_usd": 10.0,
                        "net_pnl_usd": 0.10,
                        "won": True,
                        "status": "SETTLED",
                        "exit_ts": 1_800_000_000.0 + j,
                    }
                )
            hv.save_state()
            led2 = reconcile_authoritative_ledger(live_rpc_check=False, data_dir=td_p)
            self.assertEqual(led2["closed_trades_lifetime_count"], 505)
            self.assertEqual(led2["archived_evicted_count"], 5)
            # ZERO fake +$20.10 / -$12.20 jump — delta is EXACTLY +$0.50!
            self.assertAlmostEqual(
                led2["verified_realized_net_profit_usd"] - led1["verified_realized_net_profit_usd"],
                0.50,
                places=4,
            )

    def test_idempotent_archive_backfill_and_rollup_rebuild(self):
        from scripts.reconcile_closed_positions_archive import reconcile_closed_positions_archive

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            bak_p = td_p / "live_harvester_state.pre.bak"
            sf = td_p / "live_harvester_state.json"
            arch_p = td_p / "closed_positions_archive.jsonl"

            bak_rows = [
                {"trade_id": f"EV_{i:03d}", "sleeve": "BOND1_UMA_RESOLUTION_CARRY", "net_pnl_usd": -0.50 if i < 20 else 0.25, "won": i >= 20, "status": "SETTLED"}
                for i in range(80)
            ]
            st_rows = [
                {"trade_id": f"ST_{i:03d}", "sleeve": "BOND1_UMA_RESOLUTION_CARRY", "net_pnl_usd": 0.10, "won": True, "status": "SETTLED"}
                for i in range(500)
            ]
            bak_p.write_text(json.dumps({"closed_positions": bak_rows}), encoding="utf-8")
            sf.write_text(json.dumps({"closed_positions": st_rows}), encoding="utf-8")
            orig_57 = [json.dumps(r, separators=(",", ":")) for r in st_rows[443:]]
            arch_p.write_text("\n".join(orig_57) + "\n", encoding="utf-8")

            r1 = reconcile_closed_positions_archive(td_p, seed_backups=[bak_p], apply=True, update_state_rollup=True)
            self.assertEqual(r1["appended_rows"], 523)  # 80 evicted + 443 unarchived
            self.assertEqual(r1["lifetime_unique_count"], 580)
            self.assertEqual(r1["evicted_count"], 80)
            self.assertAlmostEqual(r1["evicted_raw_pnl_usd"], 5.0, places=6)  # 20*(-0.50) + 60*(+0.25) = +5.0
            self.assertEqual(r1["sum_invariant_diff_usd"], 0.0)
            # Original 57 raw lines are 100% untouched at the top of the file!
            lines_now = arch_p.read_text(encoding="utf-8").splitlines()
            self.assertEqual(lines_now[:57], orig_57)
            self.assertEqual(len(lines_now), 580)

            # Second run is 100% idempotent (0 lines appended)
            r2 = reconcile_closed_positions_archive(td_p, seed_backups=[bak_p], apply=True, update_state_rollup=False)
            self.assertEqual(r2["appended_rows"], 0)
            self.assertEqual(r2["lifetime_unique_count"], 580)

    def test_two_tranche_unwind_mode4b_residual_d1_making_amount_and_lp2a_hygiene(self):
        from src.polymarket_research.polymarket_live_executor import PolymarketLiveExecutor
        from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester

        # 1. Two-tranche unwind in execute_maker_anchor_hedge_or_unwind accumulates taking_amount + fee_usd
        ex = PolymarketLiveExecutor(dry_run=True)
        ex.dry_run = False  # force live unwind path under mocked execute_unwind_order
        ex.client = None
        tranches = [
            {"success": True, "partial": True, "matched_size": 10.0, "taking_amount": 3.00, "fee_usd": 0.02, "orderID": "u1"},
            {"success": True, "partial": False, "matched_size": 5.0, "taking_amount": 1.50, "fee_usd": 0.01, "orderID": "u2"},
        ]
        with mock.patch.object(ex, "execute_unwind_order", side_effect=tranches), mock.patch.object(
            ex, "get_token_tick_size", return_value=0.01
        ):
            res = ex.execute_maker_anchor_hedge_or_unwind(
                box_id="MODE4B_TEST",
                anchor_token_id="tok_1",
                anchor_label="YES",
                anchor_price=0.32,
                anchor_matched_shares=15.0,
                anchor_order_id="oid_1",
                hedge_token_id="tok_2",
                hedge_label="NO",
                hedge_limit_price=0.70,  # worst_box_cost_net = 1.02 > cap 0.995 -> triggers pre-hedge unwind!
                max_box_cost_net=0.995,
            )
        self.assertFalse(res["success"])
        self.assertAlmostEqual(float(res["unwind_result"]["matched_size"]), 15.0, places=4)
        self.assertAlmostEqual(float(res["unwind_result"]["taking_amount"]), 4.50, places=4)
        self.assertAlmostEqual(float(res["unwind_result"]["fee_usd"]), 0.03, places=4)

        # 2. MODE_4B failed unwind promotes residual shares to active_positions instead of synthetic -$0.45 drop
        now_f = 1_800_000_000.0
        ex_4b = types.SimpleNamespace(
            get_order=lambda oid: {"status": "MATCHED", "size_matched": "15.0", "price": "0.10"},
            get_order_status=lambda oid: {"status": "MATCHED", "size_matched": "15.0", "price": "0.10"},
            execute_maker_anchor_hedge_or_unwind=lambda **kw: {
                "success": False,
                "unwind_result": {"success": False, "matched_size": 0.0, "taking_amount": 0.0},
                "residual_unhedged_leg": {"unwound_shares": 0.0, "residual_shares": 15.0},
            },
            get_market_book=lambda tok: {"bids": [], "asks": [{"price": "0.95", "size": "50"}]},
        )
        hv_4b = types.SimpleNamespace(
            dry_run=False,
            executor=ex_4b,
            active_positions={},
            closed_positions=[],
            pending_entry_intents={},
            save_state=lambda: None,
            _mode_4b_active_slots={
                "MODE4B_7278755": {
                    "slot_id": "MODE4B_7278755",
                    "market_id": "7278755",
                    "condition_id": "cid_7278755",
                    "leg1_token_id": "tok_l1",
                    "leg2_token_id": "tok_l2",
                    "leg1_order_id": "oid_l1",
                    "leg1_bid_px": 0.10,
                    "leg2_target_px": 0.88,
                    "shares": 15.0,
                    "entry_ts": now_f - 10.0,
                    "leg1_neg_risk": False,
                    "leg2_neg_risk": False,
                    "_override_leg2_book": {"bids": [], "asks": [{"price": "0.95", "size": "50"}]},
                }
            },
        )
        gov_4b = {
            "riskless_boxes": {
                "enable_mode_4b_maker_fok_canary": True,
                "mode_4b_max_concurrent_slots": 1,
                "enable_r1_daily_loss_breaker": False,
            }
        }
        with _patch_gov(gov_4b):
            r4b = step_v11_mode_4b_maker_fok_canary(hv_4b, now_ts=now_f)
        self.assertIn("MODE4B_7278755_RESID", hv_4b.active_positions)
        self.assertEqual(hv_4b.closed_positions, [])
        self.assertEqual(r4b["actions"][0]["action"], "MODE_4B_RESIDUAL_PROMOTED")

        # 3. D1 legged-out residual uses raw makingAmount + entry_fee_asset="SHARES" (exact -$4.32, NOT -$6.99!)
        with tempfile.TemporaryDirectory() as td:
            hv_d1 = PolymarketLiveHarvester(dry_run=True)
            hv_d1.state_file = Path(td) / "st.json"
            cand = {
                "asset": "BTC",
                "box_type": "DOMINANCE_BOX",
                "sleeve_source": "D1_SAME_ORACLE_DOMINANCE_BOX",
                "expiry_ts": now_f + 180.0,
                "leg_a_token_id": "tok_a",
                "leg_b_token_id": "tok_b",
                "leg_a_market_id": "71581",
                "leg_a_limit_price": 0.50,
                "leg_a_fee_rate": 0.05,
                "leg_a_fee_exponent": 1.0,
            }
            resid = {
                "token_id": "tok_a",
                "matched_shares": 45.34,
                "residual_shares": 45.34,
                "price": 0.50,
                "raw": {"makingAmount": "20570000"},
                "orderID": "oid_d1",
            }
            tids = hv_d1._register_legged_out_d1_residual("D1_LIVE_BTC_1795793400_71581", cand, resid, 0.0, 0.0)
            pos_d1 = hv_d1.active_positions[tids[0]]
            self.assertAlmostEqual(pos_d1["notional_usd"], 20.57, places=2)
            self.assertEqual(pos_d1["entry_fee_asset"], "SHARES")
            self.assertEqual(pos_d1["entry_fee_cash_usd"], 0.0)
            exact_pnl = hv_d1.calculate_realized_cash_pnl(pos_d1, 16.78, 0.53)
            self.assertAlmostEqual(exact_pnl, -4.32, places=2)


if __name__ == "__main__":
    unittest.main()
