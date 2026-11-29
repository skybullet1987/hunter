"""
Dominus v12.0 — Fortress-Only Defensive Behind-L1 LP Test Suite:
  1. Production config parity & validators for v12.0 Fortress-Only Defensive LP settings.
  2. Complete block of ALL weather, FX/currency (Iranian rial), domestic gross/box office, and diplomat jump traps
     while admitting deep calm elections/politics/tech Fortresses.
  3. Defensive behind-L1 quoting (`defensive_behind_l1_ticks=1`) places DUAL_BUY bids strictly <= best_bid - 1 tick
     and fails closed (`None`) if behind-L1 cannot score inside `v` (never falls back to L1 or step-in).
  4. 300-share Fortress bid-wall gate & >=40-share real external ahead-of-us queue shield (rejects thin Keelung-style
     books AND 1-share spoofed L1 bids).
  5. Phase A1 Front-Of-Book Exposure Shield (evacuates at $0.00 loss after 15s when external L1 pulls ahead of us)
     + immediate zero-loss weather slot evacuation when `block_weather_markets=True`.
  6. Candidate exporter end-to-end enforcement (weather + FX + thin books dropped; only deep Fortresses exported behind L1).
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from src.polymarket_research.detectors_microstructure_and_portfolio import BookLevel, FeeScheduleSpec
from src.polymarket_research.full_throttle_pipeline import InstrumentOrderBook, PeerModuleBridge
from src.polymarket_research.holistic_strategy_governance import (
    DEFAULT_HOLISTIC_CONFIG,
    GLOBAL_GOVERNANCE_MANAGER,
    _deep_merge_validated,
)
from src.polymarket_research.riskless_protocol_v2_expansion import (
    evaluate_v8_lp_2a_entry_books_and_cover_floor,
    step_v8_lp_2a_cover_floor_orchestrator,
)
from src.polymarket_research.v8_profit_maximization_engines import (
    V8NormalizedBook,
    classify_lp2a_catalyst_and_cluster,
    evaluate_lp_reward_and_rebate_market,
)
from tests.test_v112_lp_rewards_maximization import _DummyHarvester, _FakeDualBuyExecutor
from tests.test_v116_quad_step_in_and_recenter import _seed_dual_buy_slot

REPO_ROOT = Path(__file__).resolve().parents[1]
STRATEGY_CFG_PATH = REPO_ROOT / "config/polymarket_strategy_and_risk.json"


def _mk_bk(tok: str, bids, asks, tick: float = 0.01) -> V8NormalizedBook:
    return V8NormalizedBook(
        token_id=tok,
        bids=tuple((float(p), float(s)) for p, s in bids),
        asks=tuple((float(p), float(s)) for p, s in asks),
        tick_size=tick,
    )


class TestV120DefensiveBehindL1FortressLP(unittest.TestCase):
    def test_01_production_config_v120_fortress_defensive_settings_and_validators(self):
        cfg = json.loads(STRATEGY_CFG_PATH.read_text(encoding="utf-8"))
        rb = cfg["riskless_boxes"]
        def_rb = DEFAULT_HOLISTIC_CONFIG["riskless_boxes"]
        self.assertEqual(set(rb.keys()), set(def_rb.keys()))

        merged = _deep_merge_validated(copy.deepcopy(DEFAULT_HOLISTIC_CONFIG), cfg)
        m_rb = merged["riskless_boxes"]
        self.assertTrue(bool(m_rb["v8_lp_2a_block_weather_markets"]))
        self.assertEqual(int(m_rb["v8_lp_2a_defensive_behind_l1_ticks"]), 1)
        self.assertGreaterEqual(float(m_rb["v8_lp_2a_min_bid_wall_3c_shares"]), 300.0)
        self.assertFalse(bool(m_rb["v8_lp_2a_enable_calm_in_spread_step_in"]))
        self.assertIsInstance(m_rb["v8_lp_2a_enable_quad_recenter"], bool)
        self.assertFalse(bool(m_rb["v8_lp_2a_enable_dynamic_upsize"]))
        self.assertFalse(bool(m_rb["enable_mode_4b_maker_fok_canary"]))
        self.assertGreaterEqual(float(m_rb["v8_lp_2a_min_daily_pool_usd"]), 12.0)
        self.assertGreaterEqual(float(m_rb["v8_lp_2a_max_tte_days"]), 180.0)
        self.assertLessEqual(float(m_rb["v8_lp_2a_max_slot_usd"]), 25.0)
        self.assertLessEqual(int(m_rb["v8_lp_2a_max_concurrent_slots"]), 8)
        self.assertLessEqual(float(m_rb["v8_lp_2a_max_total_nav_pct"]), 0.75)
        self.assertLessEqual(float(m_rb["v8_lp_2a_max_scratch_loss_usd"]), 1.00)
        self.assertGreaterEqual(float(m_rb["v8_lp_2a_min_entry_midpoint"]), 0.15)
        self.assertLessEqual(float(m_rb["v8_lp_2a_max_entry_midpoint"]), 0.85)

        for bad in (
            {"v8_lp_2a_defensive_behind_l1_ticks": 4},
            {"v8_lp_2a_defensive_behind_l1_ticks": -1},
            {"v8_lp_2a_min_bid_wall_3c_shares": 10.0},
            {"v8_lp_2a_min_bid_wall_3c_shares": 10000.0},
        ):
            with self.assertRaises(ValueError):
                _deep_merge_validated(copy.deepcopy(DEFAULT_HOLISTIC_CONFIG), {"riskless_boxes": bad})

    def test_02_weather_fx_boxoffice_diplomat_all_blocked_fortress_allowed(self):
        blocked_cases = [
            ("Will the highest temperature in Hong Kong be 21°C on November 25?", "highest-temperature-in-hong-kong"),
            ("Will the highest temperature in Atlanta be between 52-53°F on November 25?", "highest-temperature-in-atlanta"),
            ("Will USD be between 2.7M and 2.8M Iranian rials on November 28?", "usd-iranian-rials"),
            ("Will the total domestic gross for \"The Cat in the Hat\" be between $45M and $55M?", "cat-in-the-hat-gross"),
            ("EU country expels a Russian diplomat by December 31?", "eu-expels-russian-diplomat"),
        ]
        for q, sl in blocked_cases:
            blk, rsn, _ = classify_lp2a_catalyst_and_cluster(q, sl, strict_calm_mode=True, block_weather_markets=True)
            self.assertTrue(blk, f"Expected BLOCKED for {q}, got rsn={rsn}")

        allowed_cases = [
            ("Will PSOE win the second-most seats in Toledo in the 2026 election?", "psoe-toledo-seats"),
            ("Will PP win the most seats in Burgos in the 2026 election?", "pp-burgos-seats"),
            ("Will Meta be the third-best AI lab at the end of 2026?", "meta-third-best-ai-lab"),
            ("Will Trump's approval rating be at least 38.0 on November 30?", "trump-approval-38"),
        ]
        for q, sl in allowed_cases:
            blk, rsn, _ = classify_lp2a_catalyst_and_cluster(q, sl, strict_calm_mode=True, block_weather_markets=True)
            self.assertFalse(blk, f"Expected ALLOWED for {q}, got blocked={rsn}")

    def test_03_defensive_behind_l1_quotes_strictly_below_best_bid_and_fails_closed_if_too_wide(self):
        fee0 = FeeScheduleSpec(fee_type="zero", fees_enabled=False, rate=0.0, exponent=1.0)
        yb = _mk_bk("Y", [(0.49, 400.0), (0.48, 500.0)], [(0.51, 400.0), (0.52, 500.0)])
        nb = _mk_bk("N", [(0.49, 400.0), (0.48, 500.0)], [(0.51, 400.0), (0.52, 500.0)])
        ev = evaluate_lp_reward_and_rebate_market(
            market_id="M_FORT",
            condition_id="C_FORT",
            yes_book=yb,
            no_book=nb,
            fee_spec=fee0,
            daily_pool_usd=100.0,
            rewards_min_size=20.0,
            rewards_max_spread_cents=6.5,
            min_live_cover_floor_per_share=-0.008,
            enable_tight_qmin_offset=True,
            quote_mode="DUAL_BUY",
            allow_in_spread_step_in=True,  # MUST be overridden by defensive_behind_l1_ticks=1!
            defensive_behind_l1_ticks=1,
        )
        self.assertIsNotNone(ev)
        self.assertAlmostEqual(ev.recommended_bid_px, 0.48, places=4)
        self.assertAlmostEqual(ev.recommended_bid_no_px, 0.48, places=4)
        self.assertGreaterEqual(ev.worst_case_single_fill_pnl_per_share, 0.0)  # v12.1 strips L1 >= bid -> 0.00/sh floor
        self.assertGreater(ev.our_q_min_score / 20.0, 0.45)

        # Wide book (0.45/0.55) with v=4.5c: behind-L1 (0.44) is 6c >= v -> MUST fail closed (None), never fall back to L1!
        yb_w = _mk_bk("YW", [(0.45, 400.0)], [(0.55, 400.0)])
        nb_w = _mk_bk("NW", [(0.45, 400.0)], [(0.55, 400.0)])
        ev_w = evaluate_lp_reward_and_rebate_market(
            market_id="M_WIDE_FAIL",
            condition_id="C_WF",
            yes_book=yb_w,
            no_book=nb_w,
            fee_spec=fee0,
            daily_pool_usd=100.0,
            rewards_min_size=20.0,
            rewards_max_spread_cents=4.5,
            min_live_cover_floor_per_share=-0.008,
            enable_tight_qmin_offset=True,
            quote_mode="DUAL_BUY",
            defensive_behind_l1_ticks=1,
        )
        self.assertIsNone(ev_w, "Must fail closed instead of falling back to L1 when behind-L1 is outside v")

    def test_04_300sh_fortress_wall_and_ahead_queue_reject_keelung_and_spoofed_1sh_l1(self):
        now_f = 1_795_590_000.0
        ex = _FakeDualBuyExecutor(collat=220.0, rl_defer=False)
        thin_bk = {"best_bid": 0.49, "best_ask": 0.51, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.49, "size": 60.0}, {"price": 0.48, "size": 60.0}, {"price": 0.47, "size": 60.0}], "asks": [{"price": 0.51, "size": 120.0}]}
        spoof_bk = {"best_bid": 0.49, "best_ask": 0.51, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.49, "size": 2.0}, {"price": 0.48, "size": 500.0}, {"price": 0.47, "size": 200.0}], "asks": [{"price": 0.51, "size": 500.0}]}
        fort_bk = {"best_bid": 0.49, "best_ask": 0.51, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.49, "size": 180.0}, {"price": 0.48, "size": 300.0}, {"price": 0.47, "size": 200.0}], "asks": [{"price": 0.51, "size": 400.0}]}
        h = _DummyHarvester(
            ex, cfg={},
            books={"YT": thin_bk, "NT": thin_bk, "YS": spoof_bk, "NS": spoof_bk, "YF": fort_bk, "NF": fort_bk},
            now_ts=now_f,
        )
        base_c = {
            "market_id": "M_F",
            "condition_id": "0xF",
            "daily_pool_usd": 90.0,
            "rewards_min_size": 20.0,
            "rewards_max_spread_cents": 6.5,
            "managed_faml_quoter": True,
            "end_ts": now_f + 86400.0 * 7.0,
            "question": "Will PSOE win the second-most seats in Toledo?",
            "slug": "psoe-toledo-seats",
        }
        try:
            # Thin 120sh wall rejected by 300sh Fortress wall gate
            ok_t, m_t = evaluate_v8_lp_2a_entry_books_and_cover_floor(
                h, {**base_c, "yes_token_id": "YT", "no_token_id": "NT"},
                now_ts=now_f, q_shares=20, min_rew_sz=20.0, allow_managed_loss=True, managed_min_floor_ps=-0.008,
                strict_calm_mode=True, enable_tight_qmin_offset=True, quote_mode="DUAL_BUY",
                block_weather_markets=True, defensive_behind_l1_ticks=1, min_bid_wall_3c_shares=300.0,
            )
            self.assertFalse(ok_t)
            self.assertEqual(m_t["reason"], "LP_2A_THIN_BID_WALL_3C")

            # 2-share spoofed L1 rejected by ahead-queue shield
            ok_s, m_s = evaluate_v8_lp_2a_entry_books_and_cover_floor(
                h, {**base_c, "yes_token_id": "YS", "no_token_id": "NS"},
                now_ts=now_f, q_shares=20, min_rew_sz=20.0, allow_managed_loss=True, managed_min_floor_ps=-0.008,
                strict_calm_mode=True, enable_tight_qmin_offset=True, quote_mode="DUAL_BUY",
                block_weather_markets=True, defensive_behind_l1_ticks=1, min_bid_wall_3c_shares=300.0,
            )
            self.assertFalse(ok_s)
            self.assertEqual(m_s["reason"], "LP_2A_THIN_AHEAD_QUEUE")

            # Deep Fortress (180sh at L1 + 300sh at L2 = 480sh wall) PASSES strictly behind L1 (0.48/0.48)!
            ok_f, m_f = evaluate_v8_lp_2a_entry_books_and_cover_floor(
                h, {**base_c, "yes_token_id": "YF", "no_token_id": "NF"},
                now_ts=now_f, q_shares=20, min_rew_sz=20.0, allow_managed_loss=True, managed_min_floor_ps=-0.008,
                strict_calm_mode=True, enable_tight_qmin_offset=True, quote_mode="DUAL_BUY",
                block_weather_markets=True, defensive_behind_l1_ticks=1, min_bid_wall_3c_shares=300.0,
            )
            self.assertTrue(ok_f, f"Expected deep Fortress to pass, got {m_f}")
            self.assertAlmostEqual(float(m_f["b_yes"]), 0.48, places=4)
            self.assertAlmostEqual(float(m_f["b_no"]), 0.48, places=4)
            self.assertGreaterEqual(float(m_f["unwind_floor_ps"]), 0.0)
        finally:
            h.cleanup()

    def test_05_phase_a1_front_exposed_15s_shield_and_weather_evacuation_zero_loss(self):
        now_f = 1_795_595_000.0
        cfg = {
            "enable_v8_lp_2a_cover_floor_complete_set": True,
            "v8_lp_2a_quote_mode": "DUAL_BUY",
            "v8_lp_2a_allow_managed_loss_quoter": True,
            "v8_lp_2a_strict_calm_mode": True,
            "v8_lp_2a_block_weather_markets": True,
            "v8_lp_2a_defensive_behind_l1_ticks": 1,
            "v8_lp_2a_min_bid_wall_3c_shares": 300.0,
            "v8_lp_2a_enable_in_place_repeg": False,
            "v8_lp_2a_max_concurrent_slots": 1,
        }
        # (a) External L1 at 0.49 pulls out, leaving our 0.48 bid exposed at top of book (<10sh ahead)
        exposed_books = {
            "Y_DB": {"best_bid": 0.48, "best_ask": 0.51, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.48, "size": 400.0}], "asks": [{"price": 0.51, "size": 400.0}]},
            "N_DB": {"best_bid": 0.49, "best_ask": 0.52, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.49, "size": 200.0}, {"price": 0.48, "size": 300.0}], "asks": [{"price": 0.52, "size": 400.0}]},
        }
        ex = _FakeDualBuyExecutor(collat=220.0, rl_defer=False)
        h = _DummyHarvester(ex, cfg=cfg, cands=[], books=exposed_books, now_ts=now_f)
        _seed_dual_buy_slot(h, ex, now_f=now_f, b_yes=0.48, b_no=0.48, q_sh=20.0, pool=90.0, max_sp_c=6.5)
        try:
            # T+0: starts 15s exposure hysteresis timer (does not panic-cancel on a 1s blip)
            step_v8_lp_2a_cover_floor_orchestrator(h, now_ts=now_f)
            self.assertEqual(len(h.pending_entry_intents), 2)
            # T+16s: sustained front-of-book exposure -> cancels cleanly at $0.00 loss!
            for bk in h._ws_books.values():
                bk["_ws_ts"] = now_f + 16.0
                bk["ts"] = now_f + 16.0
            step_v8_lp_2a_cover_floor_orchestrator(h, now_ts=now_f + 16.0)
            self.assertEqual(h.pending_entry_intents, {}, "Must evacuate at $0 loss after 15s front-of-book exposure")
            self.assertEqual({c[0] for c in ex.cancel_calls}, {"OID_Y_OLD", "OID_N_OLD"})
        finally:
            h.cleanup()

        # (b) Existing weather slot immediately cancels at $0.00 loss when block_weather_markets=True!
        ok_books = {
            "Y_DB": {"best_bid": 0.49, "best_ask": 0.51, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.49, "size": 200.0}, {"price": 0.48, "size": 300.0}], "asks": [{"price": 0.51, "size": 400.0}]},
            "N_DB": {"best_bid": 0.49, "best_ask": 0.51, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.49, "size": 200.0}, {"price": 0.48, "size": 300.0}], "asks": [{"price": 0.51, "size": 400.0}]},
        }
        ex_w = _FakeDualBuyExecutor(collat=220.0, rl_defer=False)
        h_w = _DummyHarvester(ex_w, cfg=cfg, cands=[], books=ok_books, now_ts=now_f)
        _seed_dual_buy_slot(
            h_w, ex_w, now_f=now_f, b_yes=0.48, b_no=0.48,
            question="Will the highest temperature in Tokyo be 14°C on November 26?",
            slug="highest-temperature-in-tokyo-14c",
        )
        try:
            step_v8_lp_2a_cover_floor_orchestrator(h_w, now_ts=now_f)
            self.assertEqual(h_w.pending_entry_intents, {}, "Weather slot must cancel at $0 loss when weather is blocked")
        finally:
            h_w.cleanup()

    def test_06_candidate_exporter_enforces_weather_ban_behind_l1_and_300sh_wall(self):
        now_f = 1_795_599_000.0
        end_iso = "2026-12-01T12:00:00Z"

        def _ev(eid: str, mid: str, q: str, sl: str, yt: str, nt: str, pool: float = 95.0):
            return {
                "id": eid,
                "title": q,
                "markets": [{
                    "id": mid,
                    "conditionId": f"0x{mid}",
                    "question": q,
                    "slug": sl,
                    "clobTokenIds": json.dumps([yt, nt]),
                    "outcomes": json.dumps(["Yes", "No"]),
                    "active": True,
                    "closed": False,
                    "enableOrderBook": True,
                    "endDate": end_iso,
                    "rewardsMinSize": 20.0,
                    "rewardsMaxSpread": 6.5,
                    "clobRewards": [{"rewardsDailyRate": pool}],
                    "orderPriceMinTickSize": 0.01,
                }],
            }

        events = [
            _ev("E_WX", "M_WX", "Will the highest temperature in Hong Kong be 21°C on December 1?", "wx-hk", "YWX", "NWX"),
            _ev("E_FX", "M_FX", "Will USD be between 2.7M and 2.8M Iranian rials on December 1?", "fx-rial", "YFX", "NFX"),
            _ev("E_THIN", "M_THIN", "Will Tung Tzu-wei win the next Keelung Mayor election?", "keelung", "YTH", "NTH"),
            _ev("E_FORT", "M_FORT", "Will PSOE win the second-most seats in Toledo?", "psoe-toledo", "YFT", "NFT"),
        ]
        deep_bids = (BookLevel(price=0.49, size=250.0), BookLevel(price=0.48, size=350.0))
        deep_asks = (BookLevel(price=0.51, size=250.0), BookLevel(price=0.52, size=350.0))
        thin_bids = (BookLevel(price=0.49, size=60.0), BookLevel(price=0.48, size=60.0))
        thin_asks = (BookLevel(price=0.51, size=60.0), BookLevel(price=0.52, size=60.0))
        books = {}
        for yt, nt, b, a in (
            ("YWX", "NWX", deep_bids, deep_asks),
            ("YFX", "NFX", deep_bids, deep_asks),
            ("YTH", "NTH", thin_bids, thin_asks),
            ("YFT", "NFT", deep_bids, deep_asks),
        ):
            books[yt] = InstrumentOrderBook(instrument_id=yt, bids=b, asks=a, min_order_size=5.0, tick_size=0.01, book_timestamp_sec=now_f)
            books[nt] = InstrumentOrderBook(instrument_id=nt, bids=b, asks=a, min_order_size=5.0, tick_size=0.01, book_timestamp_sec=now_f)

        with tempfile.TemporaryDirectory() as tmp:
            res = PeerModuleBridge().evaluate_and_export_v8_lp_cover_floor_candidates(
                events,
                books,
                out_path=Path(tmp) / "cands.json",
                reconciled_nav_usd=216.16,
                allow_managed_faml=True,
                managed_min_floor_per_share=-0.008,
                strict_calm_mode=True,
                min_entry_midpoint=0.20,
                max_entry_midpoint=0.80,
                enable_tight_qmin_offset=True,
                quote_mode="DUAL_BUY",
                block_weather_markets=True,
                defensive_behind_l1_ticks=1,
                min_bid_wall_3c_shares=300.0,
                now_ts=now_f,
            )
            cands = (res.get("payload") or {}).get("candidates") or []
            mids = [str(c["market_id"]) for c in cands]
            self.assertEqual(mids, ["M_FORT"], f"Only deep non-weather non-FX Fortress must export, got {mids}")
            self.assertAlmostEqual(float(cands[0]["bid_yes_px"]), 0.48, places=4)
            self.assertAlmostEqual(float(cands[0]["bid_no_px"]), 0.48, places=4)

    def test_07_v121_speech_tweet_blocks_repeat_condition_ids_and_lkg_purge(self):
        from unittest.mock import patch
        from src.polymarket_research.full_throttle_pipeline import _fetch_supplementary_top_lp2a_reward_markets

        # 1. Live speech mentions & tweet/X-post cliff traps MUST be blocked; deep Fortresses allowed
        for q, sl in (
            ('Will Trump or Melania say "Ballroom" during the Thanksgiving turkey pardon?', "trump-turkey-pardon-ballroom"),
            ("Will Jensen Huang post again on X by November 30?", "jensen-huang-post-x"),
            ("Will Elon Musk tweet 250 times this week?", "elon-tweet-count"),
        ):
            blk, _, _ = classify_lp2a_catalyst_and_cluster(q, sl, strict_calm_mode=True, block_weather_markets=True)
            self.assertTrue(blk, f"Expected live speech/tweet trap blocked: {q}")
        for q, sl in (
            ("Will AI solve the Riemann Hypothesis in 2026?", "ai-riemann-hypothesis-2026"),
            ("Will Israel win the public vote for Eurovision 2027?", "israel-eurovision-2027"),
        ):
            blk, _, _ = classify_lp2a_catalyst_and_cluster(q, sl, strict_calm_mode=True, block_weather_markets=True)
            self.assertFalse(blk, f"Expected calm Fortress allowed: {q}")

        # 2. Deep Gamma hydration MUST use repeated condition_ids=0xA&condition_ids=0xB (never comma-separated!)
        seen_urls = []

        class _FakeResp:
            def __init__(self, b):
                self._b = b

            def read(self):
                return self._b

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def _fake_open(req, timeout=8.0):
            u = req.full_url if hasattr(req, "full_url") else str(req)
            seen_urls.append(u)
            return _FakeResp(b"[]")

        class _FakeRest:
            def fetch_clob_books_batched(self, toks):
                return {}, {}

        rmap = {
            "0xaaa1": {"daily_pool_usd": 90.0, "rewards_min_size": 20.0, "rewards_max_spread": 3.5},
            "0xbbb2": {"daily_pool_usd": 80.0, "rewards_min_size": 20.0, "rewards_max_spread": 3.5},
        }
        with patch("urllib.request.urlopen", side_effect=_fake_open):
            _fetch_supplementary_top_lp2a_reward_markets(
                _FakeRest(),
                rewards_by_cond=rmap,
                max_pages=1,
                enable_clob_rewards_deep_discovery=True,
                min_daily_pool_usd=20.0,
            )
        cid_urls = [u for u in seen_urls if "condition_ids=" in u]
        self.assertTrue(cid_urls, "Expected deep hydration URL to be called")
        self.assertIn("condition_ids=0xaaa1&condition_ids=0xbbb2", cid_urls[0])
        self.assertNotIn("0xaaa1,0xbbb2", cid_urls[0])

        # 3. LKG retention MUST purge stale weather & thin-wall (<300sh) entries from previous file!
        now_f = 1_795_524_000.0
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "cands.json"
            p.write_text(
                json.dumps(
                    {
                        "generated_ts": now_f - 30.0,
                        "candidates": [
                            {
                                "market_id": "OLD_WX",
                                "yes_token_id": "YWX_OLD",
                                "no_token_id": "NWX_OLD",
                                "question": "Will the highest temperature in Busan be 9°C on November 25?",
                                "slug": "busan-temp",
                                "midpoint": 0.50,
                                "yes_bid_wall_3c": 600.0,
                                "no_bid_wall_3c": 600.0,
                                "managed_faml_quoter": True,
                                "worst_case_single_fill_pnl_per_share": 0.005,
                                "velocity_bps_per_hr": 20.0,
                                "total_yield_usd_per_day": 2.0,
                                "end_ts": now_f + 86400.0 * 3.0,
                            },
                            {
                                "market_id": "OLD_THIN",
                                "yes_token_id": "YTH_OLD",
                                "no_token_id": "NTH_OLD",
                                "question": "Will PSOE win the second-most seats in Toledo?",
                                "slug": "psoe-toledo",
                                "midpoint": 0.50,
                                "yes_bid_wall_3c": 120.0,
                                "no_bid_wall_3c": 120.0,
                                "managed_faml_quoter": True,
                                "worst_case_single_fill_pnl_per_share": 0.005,
                                "velocity_bps_per_hr": 20.0,
                                "total_yield_usd_per_day": 2.0,
                                "end_ts": now_f + 86400.0 * 3.0,
                            },
                        ],
                    }
                ),
                encoding="utf-8",
            )
            res = PeerModuleBridge().evaluate_and_export_v8_lp_cover_floor_candidates(
                [],
                {},
                out_path=p,
                reconciled_nav_usd=216.16,
                preserve_lkg_on_partial_cycle=True,
                allow_managed_faml=True,
                managed_min_floor_per_share=-0.008,
                strict_calm_mode=True,
                block_weather_markets=True,
                min_bid_wall_3c_shares=300.0,
                now_ts=now_f,
            )
            cands = (res.get("payload") or {}).get("candidates") or []
            self.assertEqual(cands, [], f"Stale LKG weather & thin-wall entries MUST be purged, got {cands}")

    def test_08_v122_defensive_step_back_keeps_fortress_alive_and_subpenny_behind_l1(self):
        # 1. Sub-penny 0.001 tick book: defensive_behind_l1_ticks=1 MUST sit >= 0.003 behind L1 (not just 0.001!)
        yb_sp = _mk_bk("YSP", [(0.490, 500.0), (0.487, 500.0), (0.485, 500.0)], [(0.510, 500.0)], tick=0.001)
        nb_sp = _mk_bk("NSP", [(0.490, 500.0), (0.487, 500.0), (0.485, 500.0)], [(0.510, 500.0)], tick=0.001)
        opp_sp = evaluate_lp_reward_and_rebate_market(
            market_id="M_SUBP",
            condition_id="0xSP",
            yes_book=yb_sp,
            no_book=nb_sp,
            fee_spec=FeeScheduleSpec(fee_type="lp2a", fees_enabled=False, rate=0.0, exponent=1.0),
            daily_pool_usd=80.0,
            rewards_min_size=20.0,
            rewards_max_spread_cents=3.5,
            min_live_cover_floor_per_share=-0.008,
            enable_tight_qmin_offset=True,
            quote_mode="DUAL_BUY",
            defensive_behind_l1_ticks=1,
        )
        self.assertIsNotNone(opp_sp)
        self.assertLessEqual(float(opp_sp.recommended_bid_px), 0.487 + 1e-6)
        self.assertLessEqual(float(opp_sp.recommended_bid_no_px), 0.487 + 1e-6)

        # 2. Healthy mega-Fortress (Riemann-style): L1 shifts 1c down (0.72 -> 0.71 with 350sh at 0.71, NO L1=0.27 with 130sh).
        # At T+16s, Phase A1 MUST step back in-place to 0.70 / 0.26 (0 Relayer ops, keeping slot alive)!
        now_f = 1_795_605_000.0
        cfg = {
            "enable_v8_lp_2a_cover_floor_complete_set": True,
            "v8_lp_2a_quote_mode": "DUAL_BUY",
            "v8_lp_2a_allow_managed_loss_quoter": True,
            "v8_lp_2a_managed_min_floor_per_share": -0.008,
            "v8_lp_2a_strict_calm_mode": True,
            "v8_lp_2a_block_weather_markets": True,
            "v8_lp_2a_defensive_behind_l1_ticks": 1,
            "v8_lp_2a_min_bid_wall_3c_shares": 300.0,
            "v8_lp_2a_enable_tight_qmin_offset": True,
            "v8_lp_2a_enable_in_place_repeg": True,
            "v8_lp_2a_enable_quad_recenter": False,
            "v8_lp_2a_max_concurrent_slots": 1,
            "paused_riskless_sleeves": [],
        }
        fortress_shifted = {
            "Y_DB": {"best_bid": 0.71, "best_ask": 0.73, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.71, "size": 350.0}, {"price": 0.70, "size": 800.0}, {"price": 0.69, "size": 200.0}], "asks": [{"price": 0.73, "size": 200.0}]},
            "N_DB": {"best_bid": 0.27, "best_ask": 0.29, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.27, "size": 130.0}, {"price": 0.26, "size": 900.0}, {"price": 0.24, "size": 200.0}], "asks": [{"price": 0.29, "size": 350.0}]},
        }
        _unpause_v120 = {
            "enable_v8_lp_2a_cover_floor_complete_set": True,
            "v8_lp_2a_allow_managed_loss_quoter": True,
            "paused_riskless_sleeves": [],
        }
        ex = _FakeDualBuyExecutor(collat=220.0, rl_defer=True)
        h = _DummyHarvester(ex, cfg=cfg, cands=[], books=fortress_shifted, now_ts=now_f)
        _seed_dual_buy_slot(h, ex, now_f=now_f, b_yes=0.71, b_no=0.25, q_sh=22.0, pool=385.0, max_sp_c=4.5)
        try:
            with mock.patch.dict(GLOBAL_GOVERNANCE_MANAGER.snapshot["riskless_boxes"], _unpause_v120):
                step_v8_lp_2a_cover_floor_orchestrator(h, now_ts=now_f)
                self.assertEqual(len(ex.cancel_calls), 0)
                for bk in h._ws_books.values():
                    bk["_ws_ts"] = now_f + 16.0
                    bk["ts"] = now_f + 16.0
                step_v8_lp_2a_cover_floor_orchestrator(h, now_ts=now_f + 16.0)
            self.assertEqual(len(h.pending_entry_intents), 2, "Mega-Fortress must step back in-place instead of evicting!")
            self.assertEqual(len(ex.split_calls), 0)
            self.assertEqual(len(ex.entry_batch_calls), 1)
            it_y = h.pending_entry_intents["LP2A_DB_TEST1_YES"]
            it_n = h.pending_entry_intents["LP2A_DB_TEST1_NO"]
            self.assertAlmostEqual(float(it_y["bid_px"]), 0.70, places=4)
            self.assertAlmostEqual(float(it_n["bid_px"]), 0.26, places=4)
            self.assertNotIn("_lp2a_front_exposed_since_ts", it_y)
        finally:
            h.cleanup()

        # 3. Thin new external L1 (15sh at 0.71 after stripping own 22sh, tight v=2.5c so 0.69 cannot score) ->
        # step-back MUST REFUSE (only 15sh < 40sh ahead at 0.70) and fall through to $0-loss evacuation!
        thin_shifted = {
            "Y_DB": {"best_bid": 0.71, "best_ask": 0.73, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.71, "size": 37.0}, {"price": 0.70, "size": 800.0}, {"price": 0.69, "size": 200.0}], "asks": [{"price": 0.73, "size": 200.0}]},
            "N_DB": {"best_bid": 0.27, "best_ask": 0.29, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f, "bids": [{"price": 0.27, "size": 130.0}, {"price": 0.26, "size": 900.0}, {"price": 0.24, "size": 200.0}], "asks": [{"price": 0.29, "size": 350.0}]},
        }
        ex2 = _FakeDualBuyExecutor(collat=220.0, rl_defer=True)
        h2 = _DummyHarvester(ex2, cfg=cfg, cands=[], books=thin_shifted, now_ts=now_f)
        _seed_dual_buy_slot(h2, ex2, now_f=now_f, b_yes=0.71, b_no=0.25, q_sh=22.0, pool=385.0, max_sp_c=2.5)
        try:
            with mock.patch.dict(GLOBAL_GOVERNANCE_MANAGER.snapshot["riskless_boxes"], _unpause_v120):
                step_v8_lp_2a_cover_floor_orchestrator(h2, now_ts=now_f)
                for bk in h2._ws_books.values():
                    bk["_ws_ts"] = now_f + 16.0
                    bk["ts"] = now_f + 16.0
                res2 = step_v8_lp_2a_cover_floor_orchestrator(h2, now_ts=now_f + 16.0)
            self.assertEqual(h2.pending_entry_intents, {}, "Thin new L1 must evacuate at $0 loss, NOT step back behind 15sh!")
            self.assertTrue(any(a.get("close_reason") == "DUAL_BUY_CANCELLED_ZERO_LOSS_FRONT_EXPOSED_15S" for a in (res2.get("closed") or res2.get("closed_actions") or [])))
        finally:
            h2.cleanup()

    def test_09_v126_outage_incident_and_fed_ai_catalyst_blocks(self):
        # 1. Live mkt=6598314 (-$2.55 GitHub outage gap-stop) and service outage/downtime cliffs ALWAYS blocked
        for q, sl in (
            (
                "Will GitHub's longest critical incident in November 2026 be between 1 and 3 hours?",
                "will-githubs-longest-critical-incident-in-november-2026-be-between-1-and-3-hours",
            ),
            ("Will AWS suffer a major outage in December 2026?", "aws-major-outage-dec-2026"),
            ("Will Cloudflare total downtime exceed 60 minutes?", "cloudflare-downtime-60m"),
            ("Will OpenAI have a major incident this week?", "openai-major-incident"),
        ):
            for strict_flag in (False, True):
                blk, rsn, cl = classify_lp2a_catalyst_and_cluster(
                    q, sl, strict_calm_mode=strict_flag, block_weather_markets=True
                )
                self.assertTrue(blk, f"Expected outage/incident blocked (strict={strict_flag}): {q}")
                self.assertEqual(cl, "CAT_NEWS_OUTAGE", f"Expected CAT_NEWS_OUTAGE for {q}, got {cl} ({rsn})")

        # 2. Hidden status-page resolution source in description caught in strict_calm_mode
        blk_d, rsn_d, cl_d = classify_lp2a_catalyst_and_cluster(
            "Will GitHub have a 2h event in November?",
            "github-2h-nov",
            strict_calm_mode=True,
            description="This market resolves according to githubstatus.com official status page history.",
        )
        self.assertTrue(blk_d)
        self.assertEqual(cl_d, "CAT_NEWS_OUTAGE")

        # 3. Live pool Fed rate phrasing & AI benchmark jump traps caught in strict_calm_mode
        for q, sl, exp_cl in (
            (
                "Hike 25 bps or No change favored for January Fed on December 10?",
                "hike-25-bps-january-fed-dec-10",
                "CAT_MACRO_CENTRAL_BANK",
            ),
            (
                "Will the Fed increase interest rates by 25 bps after the March 2027 meeting?",
                "fed-increase-interest-rates-march-2027",
                "CAT_MACRO_CENTRAL_BANK",
            ),
            (
                "Will the highest score achieved by an Anthropic Claude model on Humanity\u2019s Last Exam in 2026 be 70% or higher?",
                "anthropic-claude-humanitys-last-exam-2026",
                "CAT_TECH_NEWS",
            ),
            (
                "Will Amber Glenn win Dancing With the Stars: Season 35?",
                "will-amber-glenn-win-dancing-with-the-stars-season-35",
                "CAT_POP_CULTURE_CLIFF",
            ),
        ):
            blk, rsn, cl = classify_lp2a_catalyst_and_cluster(
                q, sl, strict_calm_mode=True, block_weather_markets=True
            )
            self.assertTrue(blk, f"Expected catalyst jump trap blocked: {q}")
            self.assertEqual(cl, exp_cl, f"Expected {exp_cl} for {q}, got {cl} ({rsn})")

        # 4. Zero false positives on all 8 live calm Fortress pools
        for q, sl in (
            ("Will a dozen eggs cost between $2.30 and $2.40 in November?", "dozen-eggs-nov"),
            ("Will the median home value in Miami be between $830,000 and $851,000 on December 31?", "miami-home-value"),
            ("Will the Ornn RTX 5090 Index be between $0.65 and $0.70 on November 30, 2026?", "ornn-rtx-5090"),
            ("Will Tesla sell a Cybercab for 30k or less in 2026?", "tesla-cybercab-2026"),
            ("Will Urmas Reinsalu be the next Prime Minister of Estonia?", "estonia-pm"),
            ("Will General Mills Q2 organic net sales growth be between 0% and 1.5%?", "general-mills-q2"),
            ("Will OpenAI\u2019s valuation be between $1.15T and $1.30T at the end of December 2026?", "openai-valuation"),
            ("Will Elon Musk\u2019s net worth be between $800B and $900B on November 30?", "elon-musk-net-worth"),
        ):
            blk, rsn, _ = classify_lp2a_catalyst_and_cluster(
                q, sl, strict_calm_mode=True, block_weather_markets=True
            )
            self.assertFalse(blk, f"False positive block on calm Fortress {q}: {rsn}")

        # 5. D-007 cross-month underlying clustering (OpenAI Nov vs Dec separate event_ids share cluster_key!)
        blk_nov, _, ck_nov = classify_lp2a_catalyst_and_cluster(
            "Will OpenAI\u2019s valuation be between $1.20T and $1.30T at the end of November 2026?",
            "openai-valuation-nov-2026",
            strict_calm_mode=True,
            block_weather_markets=True,
        )
        blk_dec, _, ck_dec = classify_lp2a_catalyst_and_cluster(
            "Will OpenAI\u2019s valuation be between $1.15T and $1.30T at the end of December 2026?",
            "openai-valuation-dec-2026",
            strict_calm_mode=True,
            block_weather_markets=True,
        )
        self.assertFalse(blk_nov)
        self.assertFalse(blk_dec)
        self.assertEqual(ck_nov, "CAT_VALUATION_OPENAI")
        self.assertEqual(ck_dec, "CAT_VALUATION_OPENAI")
        _, _, ck_hv = classify_lp2a_catalyst_and_cluster(
            "Will the median home value in Miami be between $851,000 and $870,000 on December 31?",
            "miami-home-val-dec",
            strict_calm_mode=True,
        )
        self.assertEqual(ck_hv, "CAT_HOMEVAL_MIAMI")
        _, _, ck_5090 = classify_lp2a_catalyst_and_cluster(
            "Will the Ornn RTX 5090 Index be between $0.65 and $0.70 on November 30, 2026?",
            "ornn-rtx-5090",
            strict_calm_mode=True,
        )
        _, _, ck_h200 = classify_lp2a_catalyst_and_cluster(
            "Will the Ornn H200 Index be between $6.00 and $6.50 on November 30, 2026?",
            "ornn-h200",
            strict_calm_mode=True,
        )
        self.assertEqual(ck_5090, "CAT_ORNN_RTX_5090")
        self.assertEqual(ck_h200, "CAT_ORNN_H200")


if __name__ == "__main__":
    unittest.main()
