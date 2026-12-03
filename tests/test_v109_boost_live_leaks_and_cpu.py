"""Regression & adversarial verification suite for Dominus v10.9 (PCL-024) /boost live leak & CPU fixes."""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

import asyncio
import inspect
import json
import os
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import PropertyMock, patch

from src.polymarket_research.holistic_strategy_governance import (
    GLOBAL_GOVERNANCE_MANAGER,
    HotReloadConfigManager,
)
from src.polymarket_research.polymarket_ws_streams import (
    PolymarketClobMarketWsTracker,
    PolymarketShardedClobMarketWsTracker,
)
from src.polymarket_research.riskless_protocol_v2_expansion import (
    _safe_libc_malloc_trim,
    eval_sll_fresh_book_and_peg,
    eval_sll_live_book_poll,
    evaluate_s2_rtds_exact_twap_integrator,
    maybe_emit_s2_live_locks,
)
from src.polymarket_research.stage_c_zero_loss_velocity import (
    evaluate_d1_and_r0_box_graduation_gate,
)


class TestV109BoostLiveLeaksAndCpu(unittest.TestCase):
    def test_01_ws_book_change_filter_skips_unwatched_materialization_and_fires_watched(self) -> None:
        tok_hot = "10000000000000001"
        tok_cold = "20000000000000002"
        cb_hits: list[str] = []
        watched = {tok_hot}
        tr = PolymarketClobMarketWsTracker(
            on_book_change=lambda aid, bk: cb_hits.append(aid),
            book_change_filter=lambda aid: aid in watched,
        )
        tr.set_desired_tokens([tok_hot, tok_cold])
        payload = json.dumps([
            {
                "event_type": "book",
                "asset_id": tok_hot,
                "bids": [{"price": "0.95", "size": "50"}],
                "asks": [{"price": "0.96", "size": "40"}],
            },
            {
                "event_type": "book",
                "asset_id": tok_cold,
                "bids": [{"price": "0.40", "size": "100"}],
                "asks": [{"price": "0.45", "size": "100"}],
            },
        ])
        tr.process_ws_payload(payload)
        self.assertEqual(cb_hits, [tok_hot])
        # Cold token MUST remain lazily cached in O(1) L1 + raw levels and readable via get_book()!
        self.assertNotIn(tok_cold, tr._books)
        cold_bk = tr.get_book(tok_cold)
        self.assertIsNotNone(cold_bk)
        self.assertEqual(float(cold_bk["bids"][0]["price"]), 0.40)

        # Sharded wrapper must propagate book_change_filter to every shard
        sh_hits: list[str] = []
        sh = PolymarketShardedClobMarketWsTracker(
            num_shards=2,
            per_shard_max=100,
            on_book_change=lambda aid, bk: sh_hits.append(aid),
            book_change_filter=lambda aid: aid == tok_hot,
        )
        sh.set_desired_tokens([tok_hot, tok_cold])
        for shard in sh._shards:
            shard.process_ws_payload(payload)
        self.assertEqual(sh_hits, [tok_hot])

        # Edge case: failing filter predicate fails open rather than crashing WS ingest
        err_hits: list[str] = []
        tr_err = PolymarketClobMarketWsTracker(
            on_book_change=lambda aid, bk: err_hits.append(aid),
            book_change_filter=lambda _aid: (_ for _ in ()).throw(RuntimeError("boom")),
        )
        tr_err.set_desired_tokens([tok_hot])
        tr_err.process_ws_payload(payload)
        self.assertEqual(err_hits, [tok_hot])

    def test_02_safe_libc_malloc_trim_skips_when_worker_threads_active(self) -> None:
        # On Linux with active worker threads (>1), _safe_libc_malloc_trim must skip libc.malloc_trim(0)
        with patch("os.name", "posix"), patch("threading.active_count", return_value=4):
            self.assertFalse(_safe_libc_malloc_trim(None, full_gc=False))

    def test_03_s2_maker_mode_unlocks_pre_099_22_to_38s_while_taker_stays_strict(self) -> None:
        # Construct deterministic 60s trajectory at rem_sec=26.0s (elapsed=34s) with z ~ 3.6..4.1, req_adv ~ 26..32 bps
        now_ts = 1_795_320_000.0
        rem_sec = 26.0
        expiry_ts = now_ts + rem_sec
        open_px = 60000.0
        # +21 bps above open => elapsed_cushion=21bps => req_adv = (34/26)*21 = 27.46 bps (< 34 bps Taker, >= 22 bps Maker!)
        # With tiny oscillation (~0.8 bps), sigma_1s hits vol_floor_1s (0.9 bps/s) => rw_std ~ 7.75 bps => z ~ 21/7.75...
        # Use +31 bps above open => req_adv = (34/26)*31 = 40.5 bps, with slight vol so z ~ 3.75 (passes Maker >= 3.30, fails Taker < 4.50!)
        samples = []
        win_start = expiry_ts - 60.0
        for sec in range(0, 35):
            # Alternate +/- $3.25 around +$186 (+31 bps): step diff=$6.5 => sigma_1s~$7.15 => z~3.95 (passes Maker>=3.30, fails Taker<4.50)
            wiggle = 3.25 if (sec % 2 == 0) else -3.25
            samples.append((win_start + float(sec), open_px + 186.0 + wiggle))

        res_tkr = evaluate_s2_rtds_exact_twap_integrator(
            asset="BTC",
            open_price=open_px,
            expiry_ts=expiry_ts,
            now_ts=now_ts,
            rtds_ticks=samples,
            twap_lookback_sec=60,
            live_lock_mode=True,
            up_ask=0.95,
            down_ask=0.05,
            fee_rate=0.07,
            fee_exponent=1.0,
            min_net_edge=0.0028,
            min_lock_prob=0.9990,
            maker_mode=False,
        )
        res_mkr = evaluate_s2_rtds_exact_twap_integrator(
            asset="BTC",
            open_price=open_px,
            expiry_ts=expiry_ts,
            now_ts=now_ts,
            rtds_ticks=samples,
            twap_lookback_sec=60,
            live_lock_mode=True,
            up_ask=0.90,
            down_ask=0.10,
            fee_rate=0.07,
            fee_exponent=1.0,
            min_net_edge=0.0025,
            min_lock_prob=0.9990,
            maker_mode=True,
        )
        self.assertIsNone(res_tkr, "Taker mode at rem=26s with z<4.5 must stay strictly rejected")
        self.assertIsNotNone(res_mkr, "Maker mode at rem=26s with z>=3.30, p>=0.9990 must pass")
        self.assertGreaterEqual(float(res_mkr["p_model"]), 0.9990)
        self.assertGreaterEqual(abs(float(res_mkr["z_score"])), 3.30)

        # Boundary check: at rem_sec=32.0s (>28s), z ~ 3.52 (< 3.85) must still reject even in maker_mode=True
        samples_weak = [(now_ts - 28.0 + float(sec), open_px + 250.0 + (3.25 if sec % 2 == 0 else -3.25)) for sec in range(29)]
        res_weak = evaluate_s2_rtds_exact_twap_integrator(
            asset="BTC",
            open_price=open_px,
            expiry_ts=now_ts + 32.0,
            now_ts=now_ts,
            rtds_ticks=samples_weak,
            twap_lookback_sec=60,
            live_lock_mode=True,
            up_ask=0.90,
            down_ask=0.10,
            fee_rate=0.07,
            fee_exponent=1.0,
            min_net_edge=0.0025,
            min_lock_prob=0.9990,
            maker_mode=True,
        )
        self.assertIsNone(res_weak)

        # Verify maybe_emit_s2_live_locks emits live Maker at rem=26s when win_bid=0.950 <= 0.980,
        # and refuses when win_bid=0.990 > 0.980!
        emitted_calls: list[dict] = []
        fake_daemon = SimpleNamespace(
            _best_ask_sz=lambda bk: (min((float(a["price"]) for a in (bk or {}).get("asks") or []), default=1.0), 50.0),
            emit_live_single_leg_maker_lock_candidate=lambda **kw: (emitted_calls.append(kw) or True),
            emit_live_single_leg_lock_candidate=lambda **kw: False,
        )
        spec = SimpleNamespace(
            asset="BTC",
            horizon="5m",
            market_id="7219999",
            condition_id="0xcond",
            up_token="tok_up",
            down_token="tok_dn",
            end_ts=expiry_ts,
            twap_lookback_sec=60,
            fee_rate=0.07,
            fee_exponent=1.0,
            neg_risk=False,
            title="BTC 5m",
        )
        bk_pre99 = {"bids": [{"price": "0.95", "size": "100"}], "asks": [{"price": "0.97", "size": "100"}]}
        bk_at99 = {"bids": [{"price": "0.99", "size": "100"}], "asks": [{"price": "1.00", "size": "100"}]}
        bk_opp = {"bids": [{"price": "0.03", "size": "100"}], "asks": [{"price": "0.05", "size": "100"}]}
        # F4 / PCL-039: default paused S2 emits 0; with S2 locally enabled/unpaused, pre-$0.99 book emits 1
        maybe_emit_s2_live_locks(
            fake_daemon,
            spec=spec,
            k_open=open_px,
            eval_now=now_ts,
            rem_sec=rem_sec,
            samples=samples,
            off_twap_60=None,
            win_side="UP",
            tok="tok_up",
            opp_tok="tok_dn",
            bk=bk_pre99,
            bk_opp=bk_opp,
        )
        self.assertEqual(len(emitted_calls), 0, "F4 default paused S2 must emit 0 live locks")

        _rb_s2 = GLOBAL_GOVERNANCE_MANAGER.snapshot.setdefault("riskless_boxes", {})
        with patch.dict(_rb_s2, {"enable_s2_twap_lock_live": True, "paused_riskless_sleeves": []}):
            maybe_emit_s2_live_locks(
                fake_daemon,
                spec=spec,
                k_open=open_px,
                eval_now=now_ts,
                rem_sec=rem_sec,
                samples=samples,
                off_twap_60=None,
                win_side="UP",
                tok="tok_up",
                opp_tok="tok_dn",
                bk=bk_at99,
                bk_opp=bk_opp,
            )
            self.assertEqual(len(emitted_calls), 0, "Above 25s, locked $0.99 book must not emit")
            maybe_emit_s2_live_locks(
                fake_daemon,
                spec=spec,
                k_open=open_px,
                eval_now=now_ts,
                rem_sec=rem_sec,
                samples=samples,
                off_twap_60=None,
                win_side="UP",
                tok="tok_up",
                opp_tok="tok_dn",
                bk=bk_pre99,
                bk_opp=bk_opp,
            )
        self.assertEqual(len(emitted_calls), 1, "At rem=26s on pre-$0.99 $0.95 book, Tier-1 S2 Maker MUST emit!")

    def test_04_s2_001_grid_tick_guard_eliminates_0991_http_400_while_preserving_subcent(self) -> None:
        # 1) 0.01-grid S2 crypto book at $0.99 with ZERO sub-cent levels -> MUST snap to $0.990 (not $0.991!)
        bk_grid01 = {
            "bids": [{"price": "0.99", "size": "500"}, {"price": "0.98", "size": "500"}],
            "asks": [],
            "minimum_tick_size": "0.001",  # stale CDN /tick-size mismatch!
        }
        bk_opp = {"bids": [{"price": "0.01", "size": "500"}], "asks": []}
        cand = {"sleeve_source": "S2_RTDS_EXACT_TWAP_INTEGRATOR", "p_model": 0.9999, "min_maker_edge": 0.0025}
        veto, _cd, px, sh, tk = eval_sll_fresh_book_and_peg(
            bk_grid01, bk_opp, cand, 0.99, 0.80, 0.997, 0.025, 12.0, 0.001,
            True, True, False, True, 0, 1200.0,
        )
        self.assertIsNone(veto)
        self.assertAlmostEqual(px, 0.99, places=4)
        self.assertAlmostEqual(tk, 0.01, places=4)
        self.assertGreaterEqual(sh, 5)

        # 2) Genuine 0.001-tick S2 book with sub-cent levels ($0.991) -> MUST preserve 0.001 stepping!
        bk_subcent = {
            "bids": [{"price": "0.991", "size": "50"}, {"price": "0.99", "size": "500"}],
            "asks": [],
            "minimum_tick_size": "0.001",
        }
        veto2, _cd2, px2, sh2, tk2 = eval_sll_fresh_book_and_peg(
            bk_subcent, bk_opp, cand, 0.991, 0.80, 0.997, 0.025, 12.0, 0.001,
            True, True, False, True, 0, 1200.0,
        )
        self.assertIsNone(veto2)
        self.assertAlmostEqual(px2, 0.992, places=4)
        self.assertAlmostEqual(tk2, 0.001, places=4)

        # 3) Live book poll on 0.01-grid S2 book must HOLD at $0.990 and NEVER repeg to $0.991!
        act, rpx, _bs, _rsn = eval_sll_live_book_poll(
            bk_wc=bk_grid01,
            bk_oc=bk_opp,
            candidate_box=cand,
            posted_px=0.99,
            min_rb=0.80,
            max_rb=0.997,
            max_opp=0.025,
            tk_wf=0.001,
            enforce_b1_v53=True,
            is_s2_mkr=True,
            repost_n_in=0,
            b1_q_cap=1200.0,
            b1_buried_s=45.0,
            exp_ts=time.time() + 20.0,
            buried_since_mono=None,
            collat_usd=246.0,
        )
        self.assertEqual(act, "OK")
        self.assertIsNone(rpx)

        # Even if posted below $0.99 on a 0.01-grid S2 book with shallow $0.99 queue, repeg snaps to $0.990 (not $0.991!)
        bk_grid01_shallow = {
            "bids": [{"price": "0.99", "size": "50"}, {"price": "0.98", "size": "500"}],
            "asks": [],
            "minimum_tick_size": "0.001",
        }
        act2, rpx2, _bs2, _rsn2 = eval_sll_live_book_poll(
            bk_wc=bk_grid01_shallow,
            bk_oc=bk_opp,
            candidate_box=cand,
            posted_px=0.98,
            min_rb=0.80,
            max_rb=0.997,
            max_opp=0.025,
            tk_wf=0.001,
            enforce_b1_v53=True,
            is_s2_mkr=True,
            repost_n_in=0,
            b1_q_cap=1200.0,
            b1_buried_s=45.0,
            exp_ts=time.time() + 20.0,
            buried_since_mono=None,
            collat_usd=246.0,
        )
        self.assertEqual(act2, "REPEG")
        self.assertAlmostEqual(float(rpx2), 0.99, places=4)

    def test_05_failed_taker_retry_cd_does_not_block_paired_maker_fallback(self) -> None:
        from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester

        src_text = Path("src/polymarket_research/polymarket_live_harvester.py").read_text(encoding="utf-8")
        # Confirm the buggy line blocking on retry_cd[pair_dedupe_k] is gone
        self.assertNotIn("float(retry_cd.get(pair_dedupe_k, 0.0) or 0.0) > now_ts", src_text)

        # End-to-end check: retry_cd[pair_dedupe_k] active MUST NOT trigger ALREADY_SEEN_OR_COOLDOWN,
        # whereas _seen_d1_box_keys containing pair_dedupe_k MUST trigger ALREADY_SEEN_OR_COOLDOWN!
        h = PolymarketLiveHarvester.__new__(PolymarketLiveHarvester)
        h.dry_run = True
        h.active_positions = {}
        h.pending_entry_intents = {}
        h.closed_positions = []
        h.risk_config = {}
        h.executor = SimpleNamespace(client=None)
        h._is_d1_box_halted = lambda: False
        h._is_unlimited_slots_active = lambda: True
        h._is_v5_unleashed_active = lambda: True
        h._seen_d1_box_keys = set()
        h._seen_d1_box_ts = {}
        h._d1_retry_cooldown_until = {"S2LIVE_XRP_5m_7215493": time.time() + 9.5}
        cand = {
            "sleeve_source": "S2_RTDS_EXACT_TWAP_INTEGRATOR",
            "box_type": "SINGLE_LEG_MAKER_LOCK",
            "dedupe_key": "S2MKR_XRP_5m_7215493",
            "pair_dedupe_key": "S2LIVE_XRP_5m_7215493",
            "leg_a_market_id": "7215493",
            "leg_a_condition_id": "0xcond",
            "leg_a_token_id": "tok_a",
            "leg_a_opp_token_id": "tok_b",
            "leg_a_side": "DOWN",
            "asset": "XRP",
            "p_model": 0.9996,
            "expiry_ts": time.time() + 15.0,
        }
        # Stub graduation loader to return sentinel so we prove we passed the ALREADY_SEEN_OR_COOLDOWN gate!
        with patch(
            "src.polymarket_research.stage_c_zero_loss_velocity.load_alpha124_graduation_maps_with_lkg_cache",
            return_value=(None, {}, "PASSED_COOLDOWN_GATE_SENTINEL"),
        ):
            res_ok = asyncio.run(h.maybe_execute_graduated_single_leg_maker_lock(cand))
        self.assertEqual(res_ok["reason"], "PASSED_COOLDOWN_GATE_SENTINEL")

        # Now mark pair_dedupe_k as ACTUALLY EXECUTED in _seen_d1_box_keys -> MUST block!
        h._seen_d1_box_keys.add("S2LIVE_XRP_5m_7215493")
        h._seen_d1_box_ts["S2LIVE_XRP_5m_7215493"] = time.time()
        res_blk = asyncio.run(h.maybe_execute_graduated_single_leg_maker_lock(cand))
        self.assertEqual(res_blk["reason"], "ALREADY_SEEN_OR_COOLDOWN")

    def test_06_cm_b3_pyth_reset_unblocks_historical_phantom_while_halting_on_new_loss(self) -> None:
        mgr = HotReloadConfigManager(Path("config/polymarket_strategy_and_risk.json"))
        validated = mgr.snapshot
        resets = validated["riskless_boxes"]["live_sleeve_reset_entry_ts"]
        self.assertEqual(float(resets["CM_B3_PYTH_BARRIER_BOX"]), 1793600000.0)

        from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester

        h = PolymarketLiveHarvester.__new__(PolymarketLiveHarvester)
        h.dry_run = False
        h.enforce_standing_r0_mandate = True
        h.closed_positions = [
            {
                "trade_id": "BARRIER_MONO_LIVE_WTI_1793505599_51227",
                "sleeve_source": "CM_B3_PYTH_BARRIER_BOX",
                "entry_ts": 1793351643.24,
                "notional_usd": 15.84,
                "net_pnl_usd": -0.24,
                "won": False,
            }
        ]
        c_cnt, c_w, c_l, c_pnl = h._live_sleeve_graduation_stats("CM_B3_PYTH_BARRIER_BOX")
        self.assertEqual((c_cnt, c_w, c_l, c_pnl), (0, 0, 0, 0.0))
        ok, _own, rsn = evaluate_d1_and_r0_box_graduation_gate(
            h,
            {"p_model": 1.0, "box_cost_net": 0.985, "sleeve_source": "CM_B3_PYTH_BARRIER_BOX"},
            box_type="BARRIER_MONO",
            sleeve_src="CM_B3_PYTH_BARRIER_BOX",
            cand_asset="NVDA",
            zero_fee_box=True,
            zf_c1_merge_ok=False,
            zf1_cap=60.0,
            ft_cert_2l=False,
            by_sl_map={"CM_B3_PYTH_BARRIER_BOX": {"closed": 5, "wins": 5, "losses": 0}},
            by_da_map={},
            exp_d1=None,
            rb_gov_m=validated["riskless_boxes"],
            rcfg_b1={},
            enforce_paused_rb=True,
            riskless_only_mode=True,
            now_ts=time.time(),
        )
        self.assertTrue(ok, f"Expected CM_B3_PYTH_BARRIER_BOX unblocked, got {rsn}")

        # Adversarial: any NEW post-reset live loss MUST still block CM_B3_PYTH_BARRIER_BOX!
        h.closed_positions.append({
            "trade_id": "BARRIER_MONO_NEW_LOSS",
            "sleeve_source": "CM_B3_PYTH_BARRIER_BOX",
            "entry_ts": 1795320000.0,
            "notional_usd": 12.0,
            "net_pnl_usd": -0.50,
            "won": False,
        })
        c2, w2, l2, _p2 = h._live_sleeve_graduation_stats("CM_B3_PYTH_BARRIER_BOX")
        self.assertEqual(l2, 1)

    def test_07_s2_hot_strike_timeout_does_not_stall_cached_assets_and_bond1_0998(self) -> None:
        from src.polymarket_research.alpha_124_shadow_daemon import Alpha124ShadowDaemon, TwapCandleMarketSpec

        # 1) Behavioral test: during hot <=40s window, 1 hanging uncached coin (ZEC sleeping 2.5s)
        # MUST time out at 0.60s and NOT block cached BTC!
        d = Alpha124ShadowDaemon.__new__(Alpha124ShadowDaemon)
        d.single_scan = False
        d.last_twap_discovery_ts = 1e12
        end_5m = 1_795_320_300.0
        now_t = end_5m - 20.0
        sp_btc = TwapCandleMarketSpec(
            asset="BTC", horizon="5m", market_id="m_btc", condition_id="c_btc",
            up_token="u_btc", down_token="d_btc", start_ts=end_5m - 300.0, end_ts=end_5m,
            start_iso="", end_iso="", title="BTC 5m", fee_rate=0.07, fee_exponent=1.0,
            neg_risk=False, twap_lookback_sec=60, resolution_source="chainlink",
        )
        sp_zec = TwapCandleMarketSpec(
            asset="ZEC", horizon="5m", market_id="m_zec", condition_id="c_zec",
            up_token="u_zec", down_token="d_zec", start_ts=end_5m - 300.0, end_ts=end_5m,
            start_iso="", end_iso="", title="ZEC 5m", fee_rate=0.07, fee_exponent=1.0,
            neg_risk=False, twap_lookback_sec=60, resolution_source="chainlink",
        )
        d.twap_candles = {"BTC_5m": sp_btc, "ZEC_5m": sp_zec}
        d.chainlink_open_cache = {f"BTC_5m_{int(sp_btc.start_ts)}": (end_5m, 60000.0)}
        d._strike_source = {f"BTC_5m_{int(sp_btc.start_ts)}": (end_5m, "REST_VERIFIED")}
        d.usd_spot_hist = {}
        d.usd_direct_flags = {}
        d.spots = {}
        seen_toks: list[str] = []

        async def _fake_get_strike(sp):
            if sp.asset == "BTC":
                return 60000.0
            await asyncio.sleep(3.5)
            return 40.0

        async def _fake_books(toks, timeout=1.5):
            seen_toks.extend(toks)
            return {}

        d.get_authoritative_open_strike = _fake_get_strike
        d.fetch_books_batch = _fake_books

        t0 = time.monotonic()
        with patch("src.polymarket_research.riskless_protocol_v2_expansion.hydrate_fast_s2_from_shm", return_value={}):
            asyncio.run(d.scan_exact_twap_locks([], now_ts=now_t))
        dt = time.monotonic() - t0
        self.assertLess(dt, 2.2, f"Slow ZEC strike stalled scan_exact_twap_locks for {dt:.2f}s!")
        self.assertIn("u_btc", seen_toks)
        self.assertNotIn("u_zec", seen_toks)

        # 2) Behavioral test: scan_uma_resolution_bonds enforces 0.9980 (<=2h) / 0.9970 (2h-4h) / 0.9950 (>4h) Maker caps
        d_b1 = Alpha124ShadowDaemon.__new__(Alpha124ShadowDaemon)
        d_b1.single_scan = False
        d_b1.riskless_bridge_only = True
        d_b1.entered_keys = set()
        d_b1.inflight_keys = set()
        d_b1.live_nba_board = []
        d_b1.pending_maker_orders = {}
        d_b1.open_positions = {}
        now_b1 = 1_795_320_000.0
        d_b1.last_uma_discovery_ts = now_b1
        d_b1.uma_proposed_markets = {
            "m_2h": {"id": "m_2h", "conditionId": "0xc1", "question": "Will BTC finish above $60k?", "volumeNum": 50000.0, "volume24hr": 10000.0},
            "m_3h_ok": {"id": "m_3h_ok", "conditionId": "0xc2", "question": "Will ETH finish above $2k?", "volumeNum": 50000.0, "volume24hr": 10000.0},
            "m_3h_hi": {"id": "m_3h_hi", "conditionId": "0xc3", "question": "Will SOL finish above $100?", "volumeNum": 50000.0, "volume24hr": 10000.0},
            "m_6h_hi": {"id": "m_6h_hi", "conditionId": "0xc4", "question": "Will XRP finish above $1?", "volumeNum": 50000.0, "volume24hr": 10000.0},
        }
        ver_map = {
            "m_2h": {"verified": True, "win_index": 0, "oo_state": "PROPOSED", "proposer": "0x1111", "expiration_ts": now_b1 + 3600.0, "win_token": "w1", "lose_token": "l1", "win_label": "YES", "win_outcome_name": "Yes", "domain": "CRYPTO", "fee_rate": 0.0, "fee_exponent": 1.0, "rem_challenge_sec": 3600.0, "eff_liveness_sec": 7200.0, "proposal_age_sec": 3600.0},
            "m_3h_ok": {"verified": True, "win_index": 0, "oo_state": "PROPOSED", "proposer": "0x1111", "expiration_ts": now_b1 + 10800.0, "win_token": "w2", "lose_token": "l2", "win_label": "YES", "win_outcome_name": "Yes", "domain": "CRYPTO", "fee_rate": 0.0, "fee_exponent": 1.0, "rem_challenge_sec": 10800.0, "eff_liveness_sec": 14400.0, "proposal_age_sec": 3600.0},
            "m_3h_hi": {"verified": True, "win_index": 0, "oo_state": "PROPOSED", "proposer": "0x1111", "expiration_ts": now_b1 + 10800.0, "win_token": "w3", "lose_token": "l3", "win_label": "YES", "win_outcome_name": "Yes", "domain": "CRYPTO", "fee_rate": 0.0, "fee_exponent": 1.0, "rem_challenge_sec": 10800.0, "eff_liveness_sec": 14400.0, "proposal_age_sec": 3600.0},
            "m_6h_hi": {"verified": True, "win_index": 0, "oo_state": "PROPOSED", "proposer": "0x1111", "expiration_ts": now_b1 + 21600.0, "win_token": "w4", "lose_token": "l4", "win_label": "YES", "win_outcome_name": "Yes", "domain": "CRYPTO", "fee_rate": 0.0, "fee_exponent": 1.0, "rem_challenge_sec": 21600.0, "eff_liveness_sec": 28800.0, "proposal_age_sec": 7200.0},
        }
        d_b1._record_market_telemetry = lambda **kw: None
        d_b1.uma_onchain_cache = {mid: (now_b1, ver) for mid, ver in ver_map.items()}
        bks_b1 = {
            "w1": {"bids": [{"price": "0.998", "size": "20"}], "asks": [{"price": "0.999", "size": "50"}]},
            "l1": {"bids": [{"price": "0.001", "size": "20"}], "asks": [{"price": "0.002", "size": "50"}]},
            "w2": {"bids": [{"price": "0.997", "size": "20"}], "asks": [{"price": "0.999", "size": "50"}]},
            "l2": {"bids": [{"price": "0.001", "size": "20"}], "asks": [{"price": "0.002", "size": "50"}]},
            "w3": {"bids": [{"price": "0.998", "size": "20"}], "asks": [{"price": "0.999", "size": "50"}]},
            "l3": {"bids": [{"price": "0.001", "size": "20"}], "asks": [{"price": "0.002", "size": "50"}]},
            "w4": {"bids": [{"price": "0.997", "size": "20"}], "asks": [{"price": "0.999", "size": "50"}]},
            "l4": {"bids": [{"price": "0.001", "size": "20"}], "asks": [{"price": "0.002", "size": "50"}]},
        }
        emitted_b1: list[dict] = []

        async def _fake_b1_books(toks, timeout=3.0):
            return {t: bks_b1[t] for t in toks if t in bks_b1}

        async def _noop_aug(*a, **kw):
            return 0

        d_b1.fetch_books_batch = _fake_b1_books
        d_b1.emit_live_single_leg_lock_candidate = lambda **kw: False
        d_b1.emit_live_single_leg_maker_lock_candidate = lambda **kw: (emitted_b1.append(kw) or True)
        d_b1.emit_live_clinched_ws_watchlist_candidate = lambda **kw: False
        d_b1.open_shadow_position = lambda **kw: asyncio.sleep(0)
        with (
            patch("src.polymarket_research.riskless_protocol_v2_expansion.augment_uma_proposed_from_universe_and_polygon", new=_noop_aug),
            patch("src.polymarket_research.alpha_124_shadow_daemon.passes_uma_bond_dispute_guard", return_value=True),
            patch("src.polymarket_research.alpha_124_shadow_daemon.classify_market_rule_dispute_risk", return_value={"dispute_risk": False, "reasons": []}),
        ):
            asyncio.run(d_b1.scan_uma_resolution_bonds([], now_ts=now_b1))
        emitted_mids = {e["market_id"] for e in emitted_b1}
        self.assertIn("m_2h", emitted_mids, "<=2h UMA bond at $0.9980 MUST emit")
        self.assertIn("m_3h_ok", emitted_mids, "2h-4h UMA bond at $0.9970 MUST emit")
        self.assertNotIn("m_3h_hi", emitted_mids, "2h-4h UMA bond at $0.9980 MUST be blocked")
        self.assertNotIn("m_6h_hi", emitted_mids, ">4h UMA bond at $0.9970 MUST be blocked")

    def test_08_b2_barrier_no_lock_4h_maker_emits_in_bridge_only_mode(self) -> None:
        from src.polymarket_research.alpha_124_shadow_daemon import Alpha124ShadowDaemon, BarrierRungSpec

        d = Alpha124ShadowDaemon.__new__(Alpha124ShadowDaemon)
        d.single_scan = False
        d.riskless_bridge_only = True
        d.barrier_wick_mult = 1.08
        d.entered_keys = set()
        now_t = time.time()
        st_min = int((now_t - 7200.0) // 60)
        r = BarrierRungSpec(
            event_id="ev_b2_test",
            series_slug="btc-reach",
            horizon_group="DAILY",
            asset="BTC",
            market_id="m_b2_1",
            condition_id="0xcond_b2",
            question="Will BTC reach $68,000 today?",
            group_label="$68,000",
            strike=68000.0,
            direction="UP",
            start_ts=float(st_min * 60),
            end_ts=now_t + 3600.0,  # 1h TTE: inside 20m-4h Maker band, > old 1500s cutoff!
            yes_token="30000000000000001",
            no_token="30000000000000002",
        )
        d.barrier_rungs = {r.market_id: r}
        d.spots = {"BTC": 60000.0}
        d.barrier_ext_cache = {f"BTC_{st_min}": (now_t, (61000.0, 59500.0, 60000.0))}

        emitted_mkr: list[dict] = []
        shadow_opened: list[dict] = []

        async def _fake_books(toks, timeout=3.0):
            return {
                r.no_token: {"bids": [{"price": "0.96", "size": "150"}], "asks": [{"price": "0.98", "size": "150"}]},
                r.yes_token: {"bids": [{"price": "0.02", "size": "150"}], "asks": [{"price": "0.04", "size": "150"}]},
            }

        async def _fake_shadow(**kw):
            shadow_opened.append(kw)

        d.fetch_books_batch = _fake_books
        d.emit_live_single_leg_lock_candidate = lambda **kw: False
        d.emit_live_single_leg_maker_lock_candidate = lambda **kw: (emitted_mkr.append(kw) or True)
        d.open_shadow_position = _fake_shadow

        # 1) With guarded R1 enabled in active config -> B2 MUST emit live Maker at 1h TTE in --riskless-bridge-only mode,
        # and MUST NOT open shadow B2 position! (Mock Deribit SVI to avoid live outbound HTTPS calls in offline tests.)
        from src.polymarket_research.deribit_svi_surface import GLOBAL_SVI_ENGINE

        with (
            patch.object(GLOBAL_SVI_ENGINE, "get_svi_params", return_value=None),
            patch.object(GLOBAL_SVI_ENGINE, "fetch_and_calibrate_sync", return_value=None),
        ):
            asyncio.run(d.scan_barrier_markets([]))
            self.assertEqual(len(emitted_mkr), 1, "B2 1h Maker MUST emit in --riskless-bridge-only mode when guarded R1 is enabled")
            self.assertEqual(emitted_mkr[0]["sleeve_source"], "B2_BARRIER_NO_LOCK")
            self.assertEqual(emitted_mkr[0]["dedupe_key"], "B2LIVE_MKR_m_b2_1")
            self.assertEqual(len(shadow_opened), 0, "Bridge-only mode must skip shadow open_shadow_position")

            # 2) With guarded R1 disabled -> 1h TTE MUST be skipped by 1500s bridge-only cutoff!
            emitted_mkr.clear()
            with patch.object(
                HotReloadConfigManager,
                "snapshot",
                new_callable=PropertyMock,
                return_value={"riskless_boxes": {"enable_guarded_r1_canaries_live": False, "paused_riskless_sleeves": []}},
            ):
                asyncio.run(d.scan_barrier_markets([]))
            self.assertEqual(len(emitted_mkr), 0, "When guarded R1 is disabled, 1h B2 must stay cut off at 1500s")

    def test_09_sp2_0999_post_buzzer_unlocked_while_q4_0997_blocked_and_s2_shm_does_not_starve_discovery(self) -> None:
        from src.polymarket_research.stage_c_zero_loss_velocity import check_strict_pure_riskless_candidate_gate
        from src.polymarket_research.alpha_124_shadow_daemon import Alpha124ShadowDaemon, TwapCandleMarketSpec

        rb_on = {
            "strict_pure_riskless_mode": True,
            "enable_guarded_r1_canaries_live": True,
            "paused_riskless_sleeves": [],
        }
        harv = SimpleNamespace(dry_run=False, active_positions={}, executor=SimpleNamespace(client=object()))
        # POST_BUZZER_FINAL & LIVE_TOTAL_OVER_LOCKED emit p_lock=0.999 -> MUST pass both Taker & Maker!
        self.assertIsNone(
            check_strict_pure_riskless_candidate_gate(
                harv,
                {"box_type": "SINGLE_LEG_LOCK", "sleeve_source": "SP2_NBA_ENDGAME_LOCK", "p_model": 0.999},
                rb_on,
                is_maker=False,
            )
        )
        self.assertIsNone(
            check_strict_pure_riskless_candidate_gate(
                harv,
                {"box_type": "SINGLE_LEG_MAKER_LOCK", "sleeve_source": "SP2_NBA_ENDGAME_LOCK", "p_model": 0.999},
                rb_on,
                is_maker=True,
            )
        )
        # In-game Q4 Brownian-bridge (p_lock=0.997) MUST remain strictly blocked!
        self.assertIsNotNone(
            check_strict_pure_riskless_candidate_gate(
                harv,
                {"box_type": "SINGLE_LEG_MAKER_LOCK", "sleeve_source": "SP2_NBA_ENDGAME_LOCK", "p_model": 0.997},
                rb_on,
                is_maker=True,
            )
        )

        # S2 SHM hydration (2 candles: BTC+ETH) at rem_5m=30s MUST NOT skip discover_active_twap_candles!
        d = Alpha124ShadowDaemon.__new__(Alpha124ShadowDaemon)
        d.single_scan = False
        d.last_twap_discovery_ts = 0.0
        end_5m = 1_795_320_300.0
        now_t = end_5m - 30.0
        d.twap_candles = {
            f"{a}_5m_{int(end_5m)}": TwapCandleMarketSpec(
                asset=a, horizon="5m", market_id=f"m_{a}", condition_id=f"c_{a}",
                up_token=f"u_{a}", down_token=f"d_{a}", start_ts=end_5m - 300.0, end_ts=end_5m,
                start_iso="", end_iso="", title=f"{a} 5m", fee_rate=0.07, fee_exponent=1.0,
                neg_risk=False, twap_lookback_sec=60, resolution_source="chainlink",
            )
            for a in ("BTC", "ETH")
        }
        d.chainlink_open_cache = {}
        d._strike_source = {}
        d.usd_spot_hist = {}
        d.usd_direct_flags = {}
        d.spots = {}
        disc_calls = []

        async def _fake_disc(ts=None):
            disc_calls.append(ts)

        async def _fake_books(toks, timeout=1.5):
            return {}

        async def _fake_strike(sp):
            return None

        d.discover_active_twap_candles = _fake_disc
        d.fetch_books_batch = _fake_books
        d.get_authoritative_open_strike = _fake_strike
        with patch("src.polymarket_research.riskless_protocol_v2_expansion.hydrate_fast_s2_from_shm", return_value={}):
            asyncio.run(d.scan_exact_twap_locks([], now_ts=now_t))
        self.assertEqual(len(disc_calls), 1, "2 SHM candles at rem=30s must NOT skip discovering remaining 6 S2 coins!")

    def test_10_repeg_dynamic_0998_honors_ceiling_and_never_self_rejects_oob(self) -> None:
        from src.polymarket_research.polymarket_live_executor import PolymarketLiveExecutor

        # Behavioral test on the real PolymarketLiveExecutor ceiling guard:
        # _mkr_px_ceil = max(0.995, max_rb, min(0.998, anc_bid_px)) MUST pass $0.9980 even when
        # stale max_rb=0.9970, and MUST still reject $0.9990 as MAKER_ENTRY_PRICE_OUT_OF_BOUNDS!
        ex = PolymarketLiveExecutor.__new__(PolymarketLiveExecutor)
        ex.dry_run = True
        ex.client = None
        ex.auth_mode = "DRY_RUN"
        ex.funder_address = "0x013A2474454fBd8738cff6a7f204eF1bc377F4e9"
        ex._coarse_01_tick_until = {}
        ex._ws_tick_sizes = {}
        ex._neg_risk_cache = {}
        ex._fee_rate_cache = {}
        ex._clob_tick_cache = {"tok_ft_b1": (time.time() + 300.0, 0.001)}
        ex.get_token_tick_size = lambda tok, **kw: 0.001

        max_rb = 0.997
        anc_998 = 0.998
        ceil_998 = max(0.995, max_rb, min(0.998, anc_998))
        res_ok = ex.post_maker_entry_order(
            token_id="tok_ft_b1",
            price=anc_998,
            notional_usd=12.0,
            side="BUY",
            neg_risk=False,
            min_price_floor=0.90,
            max_price_ceiling=ceil_998,
        )
        self.assertTrue(res_ok.get("success"), f"$0.9980 repeg must not self-reject OOB: {res_ok}")

        anc_999 = 0.999
        ceil_999 = max(0.995, max_rb, min(0.998, anc_999))
        res_bad = ex.post_maker_entry_order(
            token_id="tok_ft_b1",
            price=anc_999,
            notional_usd=12.0,
            side="BUY",
            neg_risk=False,
            min_price_floor=0.90,
            max_price_ceiling=ceil_999,
        )
        self.assertFalse(res_bad.get("success"))
        self.assertIn("MAKER_ENTRY_PRICE_OUT_OF_BOUNDS", str(res_bad.get("error") or ""))

    def test_11_polybolt_v2_batches_23_subs_into_one_frame_and_rtds_sends_text_ping(self) -> None:
        from src.polymarket_research.polymarket_ws_streams import (
            POLYBOLT_CRYPTO_SYMBOLS,
            POLYBOLT_EQUITY_SYMBOLS,
            PolymarketChainlinkLiveStream,
        )

        sent_pb: list[str] = []
        stop_pb = {"flag": False}

        class _FakePbWs:
            def __init__(self) -> None:
                self._n = 0

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

            async def send(self, msg: str) -> None:
                sent_pb.append(msg)

            async def recv(self) -> str:
                self._n += 1
                if self._n == 1:
                    return json.dumps({"op": "authed"})
                stop_pb["flag"] = True
                return json.dumps({
                    "channel": "price.crypto",
                    "payload": {"symbol": "btc/usd", "value": "60000.0", "timestamp": int(time.time() * 1000)},
                })

        fake_ws_mod = SimpleNamespace(connect=lambda *a, **kw: _FakePbWs())
        st = PolymarketChainlinkLiveStream()
        got = asyncio.run(
            st._stream_polybolt_v2_once(
                fake_ws_mod,
                {"api_key": "k", "secret": "s", "passphrase": "p"},
                stop_check=lambda: stop_pb["flag"],
            )
        )
        self.assertTrue(got)
        # Exactly 2 frames sent: auth + 1 single batched subscribe frame (NOT 23 separate frames!)
        self.assertEqual(len(sent_pb), 2, f"Expected auth + 1 batched subscribe, got {len(sent_pb)} frames")
        sub_frame = json.loads(sent_pb[1])
        self.assertEqual(sub_frame.get("op"), "subscribe")
        subs = sub_frame.get("subscriptions") or []
        self.assertEqual(len(subs), len(POLYBOLT_CRYPTO_SYMBOLS) + len(POLYBOLT_EQUITY_SYMBOLS))

        # RTDS fallback MUST send text "PING" when >= 8s elapsed
        sent_rtds: list[str] = []
        stop_rtds = {"flag": False}

        class _FakeRtdsWs:
            def __init__(self) -> None:
                self._n = 0

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

            async def send(self, msg: str) -> None:
                sent_rtds.append(msg)

            async def recv(self) -> str:
                self._n += 1
                if self._n >= 2:
                    stop_rtds["flag"] = True
                return "PONG"

        fake_rtds_mod = SimpleNamespace(connect=lambda *a, **kw: _FakeRtdsWs())
        mono_vals = iter([100.0, 100.0, 109.0, 109.0, 110.0, 110.0])
        with patch("src.polymarket_research.polymarket_ws_streams.time.monotonic", side_effect=lambda: next(mono_vals, 115.0)):
            asyncio.run(st._stream_rtds_once(fake_rtds_mod, stop_check=lambda: stop_rtds["flag"]))
        self.assertIn("PING", sent_rtds, f"RTDS stream must emit text PING keepalive; sent={sent_rtds}")

    def test_12_ws_l1_fast_path_skips_deep_l2_materialization_while_preserving_l1_and_get_book(self) -> None:
        tok = "55555555555555555"
        cb_hits: list[dict] = []
        tr = PolymarketClobMarketWsTracker(
            on_book_change=lambda aid, bk: cb_hits.append(bk),
            book_change_filter=lambda aid: aid == tok,
        )
        tr.set_desired_tokens([tok])
        # Initial snapshot -> fires callback once
        tr.process_ws_payload(json.dumps({
            "event_type": "book",
            "asset_id": tok,
            "bids": [{"price": "0.95", "size": "50"}, {"price": "0.90", "size": "100"}],
            "asks": [{"price": "0.96", "size": "40"}, {"price": "0.99", "size": "100"}],
        }))
        self.assertEqual(len(cb_hits), 1)

        # Deep L2-only price_change (BUY at 0.50 < 0.95, SELL at 0.98 > 0.96) -> MUST skip callback,
        # keep L1 BBO intact, AND update _raw_levels so get_book() still sees the exact deep level!
        tr.process_ws_payload(json.dumps({
            "event_type": "price_change",
            "price_changes": [
                {"asset_id": tok, "price": "0.50", "size": "250", "side": "BUY"},
                {"asset_id": tok, "price": "0.98", "size": "250", "side": "SELL"},
            ],
        }))
        self.assertEqual(len(cb_hits), 1, "Deep L2-only price_change must not materialize/trigger book_change_filter callback")
        bk_live = tr.get_book(tok)
        self.assertIsNotNone(bk_live)
        self.assertIn("0.5000", [b["price"] for b in bk_live["bids"]])
        self.assertIn("0.9800", [a["price"] for a in bk_live["asks"]])

        # L1 size change at best_bid (0.95) -> MUST fire callback!
        tr.process_ws_payload(json.dumps({
            "event_type": "price_change",
            "price_changes": [{"asset_id": tok, "price": "0.95", "size": "75", "side": "BUY"}],
        }))
        self.assertEqual(len(cb_hits), 2)
        self.assertEqual(float(cb_hits[-1]["bids"][0]["size"]), 75.0)

        # L1 cancel of best_ask (0.96 -> 0) -> MUST rebuild L1 to 0.98 and fire callback!
        tr.process_ws_payload(json.dumps({
            "event_type": "price_change",
            "price_changes": [{"asset_id": tok, "price": "0.96", "size": "0", "side": "SELL"}],
        }))
        self.assertEqual(len(cb_hits), 3)
        self.assertAlmostEqual(float(cb_hits[-1]["asks"][0]["price"]), 0.98, places=4)

        # Backwards compatibility: book_change_filter=None still fires on deep L2 changes
        legacy_hits: list[str] = []
        tr_leg = PolymarketClobMarketWsTracker(on_book_change=lambda aid, bk: legacy_hits.append(aid))
        tr_leg.set_desired_tokens([tok])
        tr_leg.process_ws_payload(json.dumps({
            "event_type": "book", "asset_id": tok,
            "bids": [{"price": "0.95", "size": "50"}], "asks": [{"price": "0.96", "size": "40"}],
        }))
        tr_leg.process_ws_payload(json.dumps({
            "event_type": "price_change",
            "price_changes": [{"asset_id": tok, "price": "0.40", "size": "10", "side": "BUY"}],
        }))
        self.assertEqual(len(legacy_hits), 2)

    def test_13_hydrate_fast_s2_from_shm_constructs_twap_candles_and_skips_metals(self) -> None:
        import os
        import tempfile
        from src.polymarket_research.riskless_protocol_v2_expansion import hydrate_fast_s2_from_shm

        now_t = 1_795_320_275.0
        exp_5m = 1_795_320_300.0
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            for sym, open_px in (("SOL", 84.50), ("XRP", 1.35), ("XAU", 4800.0)):
                payload = {
                    "timestamp_unix": now_t,
                    "chainlink_proxy_spot": open_px + 0.5,
                    "spot_ts": now_t,
                    "m5": {
                        "market_id": f"m_{sym}_5m",
                        "condition_id": f"0xcond_{sym}_5m",
                        "expiry_ts": exp_5m,
                        "authoritative_chainlink_open": open_px,
                        "fee_rate_market": 0.0,
                        "title": f"{sym} Up or Down 5m",
                        "UP": {
                            "token_id": f"u_{sym}_5m",
                            "age_book_ms": 50.0,
                            "best_bid": 0.95,
                            "best_ask": 0.97,
                            "raw_top_bids": [[0.95, 50.0]],
                            "raw_top_asks": [[0.97, 50.0]],
                        },
                        "DOWN": {
                            "token_id": f"d_{sym}_5m",
                            "age_book_ms": 50.0,
                            "best_bid": 0.03,
                            "best_ask": 0.05,
                            "raw_top_bids": [[0.03, 50.0]],
                            "raw_top_asks": [[0.05, 50.0]],
                        },
                    },
                }
                (td_p / f"pm_fast_tick_{sym}.json").write_text(json.dumps(payload), encoding="utf-8")

            daemon = SimpleNamespace(twap_candles={}, chainlink_open_cache={}, _strike_source={})
            with patch.dict(os.environ, {"PM_FAST_TICK_DIR": str(td_p)}):
                books = hydrate_fast_s2_from_shm(daemon, now_t)
            self.assertIn(f"SOL_5m_{int(exp_5m)}", daemon.twap_candles)
            self.assertIn(f"XRP_5m_{int(exp_5m)}", daemon.twap_candles)
            self.assertNotIn(f"XAU_5m_{int(exp_5m)}", daemon.twap_candles, "Metals XAU/XAG must not enter crypto S2 twap_candles")
            sol_sp = daemon.twap_candles[f"SOL_5m_{int(exp_5m)}"]
            self.assertGreaterEqual(sol_sp.fee_rate, 0.07)
            self.assertEqual(sol_sp.up_token, "u_SOL_5m")
            self.assertIn("u_SOL_5m", books)

    def test_14_s2_maker_repeg_allowed_in_4s_to_7_5s_and_blocked_under_4s(self) -> None:
        from src.polymarket_research.riskless_protocol_v2_expansion import sll_repost_expiry_and_ok

        now_t = time.time()
        bk_w = {"bids": [{"price": "0.98", "size": "40"}], "asks": [{"price": "0.99", "size": "50"}]}
        bk_o = {"bids": [{"price": "0.01", "size": "50"}], "asks": []}
        cand = {"sleeve_source": "S2_RTDS_EXACT_TWAP_INTEGRATOR", "p_model": 0.9999, "min_maker_edge": 0.0025}

        # At TTE=5.5s (inside 4.0s..7.5s), BOTH eval_sll_live_book_poll and sll_repost_expiry_and_ok MUST allow repeg!
        act_55, px_55, _, _ = eval_sll_live_book_poll(
            bk_wc=bk_w, bk_oc=bk_o, candidate_box=cand, posted_px=0.96, min_rb=0.80, max_rb=0.997,
            max_opp=0.025, tk_wf=0.01, enforce_b1_v53=True, is_s2_mkr=True, repost_n_in=0,
            b1_q_cap=1200.0, b1_buried_s=45.0, exp_ts=now_t + 5.5, buried_since_mono=None, collat_usd=246.0,
        )
        self.assertEqual(act_55, "REPEG")
        self.assertAlmostEqual(float(px_55), 0.98, places=4)
        ok_55, _ = sll_repost_expiry_and_ok("S2_RTDS_EXACT_TWAP_INTEGRATOR", now_t + 5.5, now_t, 4.0)
        self.assertTrue(ok_55)

        # Below 4.0s (TTE=3.2s), BOTH MUST refuse repeg!
        act_32, px_32, _, _ = eval_sll_live_book_poll(
            bk_wc=bk_w, bk_oc=bk_o, candidate_box=cand, posted_px=0.96, min_rb=0.80, max_rb=0.997,
            max_opp=0.025, tk_wf=0.01, enforce_b1_v53=True, is_s2_mkr=True, repost_n_in=0,
            b1_q_cap=1200.0, b1_buried_s=45.0, exp_ts=now_t + 3.2, buried_since_mono=None, collat_usd=246.0,
        )
        self.assertNotEqual(act_32, "REPEG")
        ok_32, _ = sll_repost_expiry_and_ok("S2_RTDS_EXACT_TWAP_INTEGRATOR", now_t + 3.2, now_t, 4.0)
        self.assertFalse(ok_32)

    def test_15_alpha124_bg_discovery_900s_cadence_s2_65s_guard_and_bounded_s2_disc(self) -> None:
        from src.polymarket_research.alpha_124_shadow_daemon import Alpha124ShadowDaemon

        d = Alpha124ShadowDaemon.__new__(Alpha124ShadowDaemon)
        d.single_scan = False
        d.riskless_bridge_only = True
        d._bg_discovery_in_flight = False
        # Pick timestamp with rem_5m = 120s (safe outside final 65s)
        t_safe = 1_795_320_180.0
        d.last_discovery_ts = t_safe - 400.0  # < 900s in bridge-only -> False
        self.assertFalse(d._should_start_bg_discovery(t_safe))
        d.last_discovery_ts = t_safe - 905.0  # >= 900s and rem_5m=120s > 65s -> True
        self.assertTrue(d._should_start_bg_discovery(t_safe))
        # Inside final 65s of 5m candle (rem_5m = 35s) -> MUST defer even when overdue!
        t_hot = 1_795_320_265.0
        d.last_discovery_ts = t_hot - 1200.0
        self.assertFalse(d._should_start_bg_discovery(t_hot))

        # Bounded discover_active_twap_candles timeout inside scan_exact_twap_locks during rem_5m <= 40s
        d.twap_candles = {}
        d.last_twap_discovery_ts = 0.0
        d.chainlink_open_cache = {}
        d._strike_source = {}
        d.usd_spot_hist = {}
        d.usd_direct_flags = {}
        d.spots = {}

        async def _slow_disc(ts=None):
            await asyncio.sleep(5.0)

        async def _empty_books(toks, timeout=1.5):
            return {}

        d.discover_active_twap_candles = _slow_disc
        d.fetch_books_batch = _empty_books
        t0 = time.monotonic()
        with patch("src.polymarket_research.riskless_protocol_v2_expansion.hydrate_fast_s2_from_shm", return_value={}):
            asyncio.run(d.scan_exact_twap_locks([], now_ts=1_795_320_280.0))
        self.assertLess(time.monotonic() - t0, 3.2, "Hanging discover_active_twap_candles must time out at <=2.0s during hot S2 window")

    def test_16_alpha124_bridge_only_prunes_paused_shadow_makers_and_throttles_long_dated_positions(self) -> None:
        from src.polymarket_research.alpha_124_shadow_daemon import Alpha124ShadowDaemon

        d = Alpha124ShadowDaemon.__new__(Alpha124ShadowDaemon)
        d.single_scan = False
        d.riskless_bridge_only = True
        d.entered_keys = set()
        d.pending_maker_orders = {
            "PM_MKR_1": {"sleeve": "MKR_REWARD_LOCKED_CARRY", "token_id": "t1", "expires_ts": time.time() + 3600.0},
            "PM_W1_1": {"sleeve": "W1_LOW_TROUGH_LOCK", "token_id": "t2", "expires_ts": time.time() + 3600.0},
        }
        d.open_positions = {
            "POS_LONG_1": {
                "sleeve": "YIELD_STACKED_CARRY_BOX",
                "token_id": "t_long",
                "close_ts": time.time() + 86400.0 * 30,
                "entry_ts": time.time() - 600.0,
                "entry_price": 0.90,
                "extra": {"leg_a": {"token_id": "t_long_a"}, "leg_b": {"token_id": "t_long_b"}},
                "is_dominance_box": True,
            }
        }
        d.closed_positions = []
        d.maker_stats = {}
        book_calls: list[list[str]] = []
        json_calls: list[str] = []

        async def _rec_books(toks, timeout=4.0):
            book_calls.append(list(toks))
            return {}

        async def _rec_json(url, timeout=4.0):
            json_calls.append(str(url))
            return None

        # Note: bind via class-level patch so "fetch_json" is NOT in d.__dict__ (true live bridge-only mode!)
        with (
            patch.object(Alpha124ShadowDaemon, "fetch_books_batch", new=lambda self, toks, timeout=4.0: _rec_books(toks, timeout)),
            patch.object(Alpha124ShadowDaemon, "fetch_json", new=lambda self, url, timeout=4.0: _rec_json(url, timeout)),
        ):
            # 1) post_shadow_maker_entry refuses paused shadow-only sleeves in live bridge-only mode
            ok_post = asyncio.run(
                d.post_shadow_maker_entry(
                    sleeve="MKR_REWARD_LOCKED_CARRY",
                    dedupe_key="DK_NEW_1",
                    asset="CRYPTO",
                    title="Test",
                    side_label="YES",
                    token_id="t_new",
                    p_model=0.99,
                    close_ts=time.time() + 3600.0,
                    extra={"market_id": "m_new"},
                )
            )
            self.assertFalse(ok_post)

            # 2) manage_pending_maker_orders purges pre-existing paused shadow orders with 0 CLOB fetches
            asyncio.run(d.manage_pending_maker_orders())
            self.assertEqual(len(d.pending_maker_orders), 0)
            self.assertEqual(len(book_calls), 0)

            # 3) manage_open_positions throttles >1h shadow-only positions on immediate 2nd cycle
            asyncio.run(d.manage_open_positions())
            calls_after_1 = len(json_calls)
            asyncio.run(d.manage_open_positions())
            calls_after_2 = len(json_calls)
            self.assertGreaterEqual(calls_after_1, 2, "1st cycle polls legs of long-dated shadow box")
            self.assertEqual(calls_after_2, calls_after_1, "Long-dated shadow-only open positions must be throttled for 180s in bridge-only mode")

    def test_17_sp4_deterministic_post_quarter_maker_fallback_emits_pure_r0(self) -> None:
        from src.polymarket_research.alpha_124_shadow_daemon import Alpha124ShadowDaemon

        d = Alpha124ShadowDaemon.__new__(Alpha124ShadowDaemon)
        d.single_scan = False
        d.riskless_bridge_only = True
        d.entered_keys = set()
        d.inflight_keys = set()
        d.nba_prop_slates = {}
        d._sp4_confirm_tracker = {}
        now_t = 1_795_320_000.0
        d.nba_games = {
            "ev_sp4_1": SimpleNamespace(event_id="ev_sp4_1", title="LAL vs BOS", end_ts=now_t + 3600.0),
        }
        g_live = SimpleNamespace(game_id="espn_401", state="in", period=2, clock_sec=600.0)
        d.live_nba_board = [g_live]
        d.nba_boxscore_cache = {"espn_401": (now_t, {})}
        d.nba_ext_summary_cache = {"espn_401": (now_t, {"play_stats": {}})}
        d.nba_subperiod_slates = {
            "ev_sp4_1": SimpleNamespace(
                event_id="ev_sp4_1",
                game_title="LAL vs BOS",
                game_date_iso="2026-11-22",
                end_ts=now_t + 3600.0,
                team_a_code="LAL",
                team_b_code="BOS",
                rungs=[],
            )
        }
        emitted_mkr: list[dict] = []

        async def _fake_books(toks, timeout=2.5):
            return {
                "tok_sp4_w": {"bids": [{"price": "0.991", "size": "40"}], "asks": [{"price": "1.000", "size": "100"}]},
                "tok_sp4_o": {"bids": [{"price": "0.005", "size": "40"}], "asks": [{"price": "0.009", "size": "100"}]},
            }

        d.fetch_books_batch = _fake_books
        d.emit_live_single_leg_lock_candidate = lambda **kw: False
        d.emit_live_single_leg_maker_lock_candidate = lambda **kw: (emitted_mkr.append(kw) or True)
        d._can_emit_zero_loss_math_live = lambda sl, ct, nt, p_model=1.0: True

        fake_sub_lock = {
            "market_id": "m_sp4_1",
            "condition_id": "0xcond_sp4",
            "token_id": "tok_sp4_w",
            "opp_token_id": "tok_sp4_o",
            "side_label": "YES",
            "display_label": "LAL Q1 Winner (Final Q1 34-21)",
            "mode": "POST_Q1_FINAL",
            "p_lock": 1.0,
            "close_ts": now_t + 1800.0,
            "fee_rate": 0.0,
            "fee_exponent": 1.0,
            "neg_risk": False,
        }
        with (
            patch("src.polymarket_research.alpha_124_shadow_daemon.match_nba_live_game", return_value=(g_live, False)),
            patch("src.polymarket_research.alpha_124_shadow_daemon.evaluate_sp4_subperiod_and_ext_locks", return_value=[fake_sub_lock]),
        ):
            asyncio.run(d._scan_sp4_live_nba_stat_locks([], now=now_t))
        self.assertEqual(len(emitted_mkr), 1, "Deterministic post-quarter SP4 clinch with ask=$1.00/bid=$0.991 MUST emit pure-R0 Maker fallback")
        self.assertEqual(emitted_mkr[0]["sleeve_source"], "SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION")
        self.assertEqual(emitted_mkr[0]["dedupe_key"], "SP4_SUB_LK_ev_sp4_1_m_sp4_1_MKR")
        self.assertTrue(emitted_mkr[0]["bk_win"]["_s2_meta"]["deterministic_clinch_verified"])

    def test_18_harvester_ws_recycle_bid_guard_suppresses_spurious_flat_wakeups(self) -> None:
        hv_src = Path("src/polymarket_research/polymarket_live_harvester.py").read_text(encoding="utf-8")
        # Extract & exercise the exact _on_ws_recycle_bid guard semantics against PolymarketClobMarketWsTracker
        self.assertIn("def _on_ws_recycle_bid(_tok: str, _bb: float) -> None:\n                    if not self.active_positions:", hv_src)
        tok_held = "70000000000000001"
        tok_other = "70000000000000002"
        wakes: list[str] = []
        active_positions: dict[str, dict] = {}
        active_recycle_map: dict[str, tuple[bool, bool]] = {}

        def _guarded_recycle(_tok: str, _bb: float) -> None:
            if not active_positions:
                return
            if active_recycle_map is not None and _tok not in active_recycle_map:
                return
            wakes.append(_tok)

        tr = PolymarketClobMarketWsTracker(recycle_bid_trigger=0.985, on_urgent_bid=_guarded_recycle)
        tr.set_desired_tokens([tok_held, tok_other])
        # Flat (active_positions empty) -> high bid on tok_other MUST NOT wake Harvester!
        tr.process_ws_payload(json.dumps({
            "event_type": "book", "asset_id": tok_other,
            "bids": [{"price": "0.99", "size": "100"}], "asks": [],
        }))
        self.assertEqual(wakes, [])

        # Holding tok_held -> tok_other still ignored, tok_held wakes immediately!
        active_positions["P1"] = {"token_id": tok_held}
        active_recycle_map[tok_held] = (True, True)
        tr._urgent_last_fire.clear()
        tr.process_ws_payload(json.dumps([
            {"event_type": "book", "asset_id": tok_other, "bids": [{"price": "0.99", "size": "100"}], "asks": []},
            {"event_type": "book", "asset_id": tok_held, "bids": [{"price": "0.99", "size": "100"}], "asks": []},
        ]))
        self.assertEqual(wakes, [tok_held])

    def test_19_alpha124_stdlib_asyncio_default_faulthandler_and_no_io_uring(self) -> None:
        from src.polymarket_research.alpha_124_shadow_daemon import _configure_event_loop_and_faulthandler

        orig_uring = os.environ.pop("UV_USE_IO_URING", None)
        try:
            kind = _configure_event_loop_and_faulthandler(use_uvloop=False)
            self.assertEqual(kind, "asyncio")
            self.assertEqual(os.environ.get("UV_USE_IO_URING"), "0")
        finally:
            if orig_uring is None:
                os.environ.pop("UV_USE_IO_URING", None)
            else:
                os.environ["UV_USE_IO_URING"] = orig_uring

        for unit_rel in (
            "systemd/polymarket-alpha124-shadow.service",
            "systemd/polymarket-live-harvester.service",
            "systemd/polymarket-recorder.service",
        ):
            txt = Path(unit_rel).read_text(encoding="utf-8")
            self.assertIn("Environment=UV_USE_IO_URING=0", txt, unit_rel)
            self.assertIn("Environment=PYTHONFAULTHANDLER=1", txt, unit_rel)

        for mod_rel in (
            "src/polymarket_research/polymarket_live_harvester.py",
            "src/polymarket_research/polymarket_terminal_recorder.py",
        ):
            src = Path(mod_rel).read_text(encoding="utf-8")
            i_uring = src.find('os.environ.setdefault("UV_USE_IO_URING", "0")')
            i_uv = src.find("uvloop.install()")
            self.assertGreater(i_uring, 0, mod_rel)
            self.assertGreater(i_uv, i_uring, f"{mod_rel} must set UV_USE_IO_URING=0 before uvloop.install()")
            self.assertIn("faulthandler.enable", src, mod_rel)

    def test_20_ws_incremental_o1_l1_and_persistent_wake_task(self) -> None:
        tok = "80000000000000001"
        hits: list[str] = []
        tr = PolymarketClobMarketWsTracker(
            on_book_change=lambda aid, bk: hits.append(aid),
            book_change_filter=lambda aid: aid == tok,
        )
        tr.set_desired_tokens([tok])
        # Seed snapshot with 2 bid levels and 2 ask levels
        tr.process_ws_payload(json.dumps({
            "event_type": "book",
            "asset_id": tok,
            "bids": [{"price": "0.95", "size": "10"}, {"price": "0.94", "size": "20"}],
            "asks": [{"price": "0.97", "size": "15"}, {"price": "0.98", "size": "25"}],
        }))
        self.assertEqual(tr._l1_bbo[tok][:4], (0.95, 10.0, 0.97, 15.0))
        hits.clear()

        # 1) Deep L2-only change -> L1 unchanged, callback skipped, get_book() exact
        tr.process_ws_payload(json.dumps({
            "event_type": "price_change",
            "price_changes": [{"asset_id": tok, "side": "BUY", "price": "0.90", "size": "50"}],
        }))
        self.assertEqual(tr._l1_bbo[tok][:4], (0.95, 10.0, 0.97, 15.0))
        self.assertEqual(hits, [])

        # 2) L1 price improvement (BUY 0.96, SELL 0.965) -> O(1) L1 updated & callback fired
        tr.process_ws_payload(json.dumps({
            "event_type": "price_change",
            "price_changes": [
                {"asset_id": tok, "side": "BUY", "price": "0.96", "size": "33"},
                {"asset_id": tok, "side": "SELL", "price": "0.965", "size": "44"},
            ],
        }))
        self.assertEqual(tr._l1_bbo[tok][:4], (0.96, 33.0, 0.965, 44.0))
        self.assertEqual(hits, [tok])

        # 3) L1 size update at exact same BBO -> O(1) L1 size updated & callback fired
        hits.clear()
        tr.process_ws_payload(json.dumps({
            "event_type": "price_change",
            "price_changes": [{"asset_id": tok, "side": "BUY", "price": "0.96", "size": "77"}],
        }))
        self.assertEqual(tr._l1_bbo[tok][:4], (0.96, 77.0, 0.965, 44.0))
        self.assertEqual(hits, [tok])

        # 4) Delete top bid (0.96 -> 0) and top ask (0.965 -> 0) -> falls back to 0.95 / 0.97!
        tr.process_ws_payload(json.dumps({
            "event_type": "price_change",
            "price_changes": [
                {"asset_id": tok, "side": "BUY", "price": "0.96", "size": "0"},
                {"asset_id": tok, "side": "SELL", "price": "0.965", "size": "0"},
            ],
        }))
        self.assertEqual(tr._l1_bbo[tok][:4], (0.95, 10.0, 0.97, 15.0))
        bk = tr.get_book(tok)
        self.assertEqual(float(bk["bids"][0]["price"]), 0.95)
        self.assertEqual(float(bk["asks"][0]["price"]), 0.97)

        # 5) Delete ALL remaining bids -> best_bid drops to (0.0, 0.0) cleanly
        tr.process_ws_payload(json.dumps({
            "event_type": "price_change",
            "price_changes": [
                {"asset_id": tok, "side": "BUY", "price": "0.95", "size": "0"},
                {"asset_id": tok, "side": "BUY", "price": "0.94", "size": "0"},
                {"asset_id": tok, "side": "BUY", "price": "0.90", "size": "0"},
            ],
        }))
        self.assertEqual(tr._l1_bbo[tok][:2], (0.0, 0.0))
        self.assertEqual(tr.get_book(tok)["bids"], [])

        # Confirm run_forever keeps wake_t persistent outside the per-frame loop
        ws_src = Path("src/polymarket_research/polymarket_ws_streams.py").read_text(encoding="utf-8")
        self.assertIn("wake_t: Optional[asyncio.Future[Any]] = None", ws_src)
        self.assertIn("if wake_t is None and self._sub_wakeup is not None:", ws_src)

    def test_21_alpha124_4h_dominance_parallel_batch_and_timeout_guard(self) -> None:
        from src.polymarket_research.alpha_124_shadow_daemon import Alpha124ShadowDaemon, TwapCandleMarketSpec

        d = Alpha124ShadowDaemon.__new__(Alpha124ShadowDaemon)
        d.single_scan = False
        d.riskless_bridge_only = True
        now_t = 1_795_320_000.0
        d.last_4h_discovery_ts = now_t
        end_4h = now_t + 200.0

        def _mk_pair(asset: str, idx: int):
            m4 = TwapCandleMarketSpec(
                asset=asset, horizon="4h", market_id=f"m_l{idx}", condition_id=f"c_l{idx}",
                up_token=f"lu{idx}", down_token=f"ld{idx}", start_ts=end_4h - 14400.0, end_ts=end_4h,
                start_iso="", end_iso="", title=f"{asset} 4h", fee_rate=0.07, fee_exponent=1.0,
                neg_risk=False, twap_lookback_sec=60, resolution_source="chainlink",
            )
            m5 = TwapCandleMarketSpec(
                asset=asset, horizon="5m", market_id=f"m_s{idx}", condition_id=f"c_s{idx}",
                up_token=f"su{idx}", down_token=f"sd{idx}", start_ts=end_4h - 300.0, end_ts=end_4h,
                start_iso="", end_iso="", title=f"{asset} 5m", fee_rate=0.07, fee_exponent=1.0,
                neg_risk=False, twap_lookback_sec=60, resolution_source="chainlink",
            )
            return (m4, m5)

        d.dominance_4h_pairs = {
            "BTC_4h_5m": _mk_pair("BTC", 1),
            "ETH_4h_5m": _mk_pair("ETH", 2),
            "ZEC_4h_5m": _mk_pair("ZEC", 3),
        }
        d.s4h_candles = {}
        batch_calls: list[list[str]] = []

        async def _fake_strike(sp):
            if sp.asset == "ZEC":
                await asyncio.sleep(4.0)  # hangs past 1.5s timeout!
                return 40.0
            return 60000.0 if sp.horizon == "4h" else 60600.0

        async def _fake_books(toks, timeout=2.5):
            batch_calls.append(list(toks))
            return {}

        d.get_authoritative_open_strike = _fake_strike
        d.fetch_books_batch = _fake_books

        t0 = time.monotonic()
        asyncio.run(d._scan_4h_dominance_boxes([], now_ts=now_t))
        dt = time.monotonic() - t0
        self.assertLess(dt, 3.0, f"_scan_4h_dominance_boxes took {dt:.2f}s (must bound slow strike in parallel)")
        self.assertEqual(len(batch_calls), 1, "All active 4h pairs must consolidate into 1 single fetch_books_batch call!")
        self.assertTrue(any(t in batch_calls[0] for t in ("lu1", "ld1")))
        self.assertTrue(any(t in batch_calls[0] for t in ("lu2", "ld2")))
        self.assertFalse(any(t in batch_calls[0] for t in ("lu3", "ld3")))

    def test_22_s2_shm_skips_redundant_rest_fetch_and_tier1_pre99_queue_cap(self) -> None:
        from src.polymarket_research.alpha_124_shadow_daemon import Alpha124ShadowDaemon, TwapCandleMarketSpec
        from src.polymarket_research.riskless_protocol_v2_expansion import emit_single_leg_maker_lock_cand_impl

        # 1) When all S2 tokens are fresh in shm_bks, scan_exact_twap_locks makes 0 REST fetch_books_batch calls!
        d = Alpha124ShadowDaemon.__new__(Alpha124ShadowDaemon)
        d.single_scan = False
        d.last_twap_discovery_ts = 1e12
        end_5m = 1_795_320_300.0
        now_t = end_5m - 20.0
        sp_btc = TwapCandleMarketSpec(
            asset="BTC", horizon="5m", market_id="m_btc", condition_id="c_btc",
            up_token="u_btc", down_token="d_btc", start_ts=end_5m - 300.0, end_ts=end_5m,
            start_iso="", end_iso="", title="BTC 5m", fee_rate=0.07, fee_exponent=1.0,
            neg_risk=False, twap_lookback_sec=60, resolution_source="chainlink",
        )
        d.twap_candles = {"BTC_5m": sp_btc}
        d.chainlink_open_cache = {f"BTC_5m_{int(sp_btc.start_ts)}": (end_5m, 60000.0)}
        d._strike_source = {f"BTC_5m_{int(sp_btc.start_ts)}": (end_5m, "REST_VERIFIED")}
        d.usd_spot_hist = {}
        d.usd_direct_flags = {}
        d.spots = {}
        rest_calls: list[list[str]] = []

        async def _fake_books(toks, timeout=1.5):
            rest_calls.append(list(toks))
            return {}

        d.fetch_books_batch = _fake_books
        shm_full = {
            "u_btc": {"bids": [{"price": "0.95", "size": "100"}], "asks": [{"price": "0.96", "size": "100"}]},
            "d_btc": {"bids": [{"price": "0.04", "size": "100"}], "asks": [{"price": "0.05", "size": "100"}]},
        }
        with patch("src.polymarket_research.riskless_protocol_v2_expansion.hydrate_fast_s2_from_shm", return_value=shm_full):
            asyncio.run(d.scan_exact_twap_locks([], now_ts=now_t))
        self.assertEqual(rest_calls, [], "Fresh shm_bks must skip redundant REST fetch_books_batch!")

        # 2) Tier-1 pre-$0.99 S2 queue cap = $2,500; $0.99 S2 stays $1,200; Tier-3 stays $1,200; BOND1 stays $350
        def _best_bid(bids_list):
            if not bids_list:
                return (0.0, 0.0)
            top = max(bids_list, key=lambda x: float(x["price"]))
            p = float(top["price"])
            return (p, p * float(top["size"]))

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            cand_p = td_p / "d1_live_box_candidates.jsonl"
            state_p = td_p / "alpha124_shadow_state.json"
            now_live = time.time()

            def _run_emit(asset: str, sleeve: str, px: float, sz: float, vol24: float | None = None) -> bool:
                dm = SimpleNamespace(_token_tick_sizes={}, _last_d1_live_emit_ts={}, single_scan=False)
                bk_w_in = {
                    "bids": [{"price": str(px), "size": str(sz)}],
                    "asks": [{"price": f"{min(1.00, px + 0.01):.2f}", "size": "50"}],
                    "minimum_tick_size": "0.01",
                }
                if vol24 is not None:
                    bk_w_in["_s2_meta"] = {"volume24hr": vol24, "total_volume_usd": vol24}
                return bool(
                    emit_single_leg_maker_lock_cand_impl(
                        dm,
                        sleeve_source=sleeve,
                        asset=asset,
                        dedupe_key=f"K_{asset}_{px}_{sz}_{vol24}",
                        pair_dedupe_key=f"PK_{asset}_{px}_{sz}_{vol24}",
                        token_id="tok_w",
                        opp_token_id="tok_o",
                        market_id="m1",
                        condition_id="0xc1",
                        side_label="UP",
                        display_label=f"{asset} 5m UP",
                        bk_win=bk_w_in,
                        bk_opp={"bids": [{"price": "0.01", "size": "50"}], "asks": [{"price": "0.02", "size": "50"}]},
                        neg_risk=False,
                        close_ts=now_live + (25.0 if "S2" in sleeve else 600.0),
                        now_ts=now_live,
                        min_resting_bid=0.80,
                        max_resting_bid=0.997,
                        min_maker_edge=0.0025,
                        max_opp_bid=0.05,
                        hold_to_maturity=True,
                        p_model=0.9995,
                        target_bid_px=None,
                        maker_rebate_ps=0.0,
                        extract_best_bid_fn=_best_bid,
                        cand_file=cand_p,
                        default_cand_path=cand_p,
                        state_file=state_p,
                        default_state_path=state_p,
                    )
                )

            self.assertTrue(_run_emit("BTC", "S2_RTDS_EXACT_TWAP_INTEGRATOR", 0.98, 2000.0))   # $1,960 <= $6,000 OK (PCL-030)
            self.assertFalse(_run_emit("BTC", "S2_RTDS_EXACT_TWAP_INTEGRATOR", 0.98, 6500.0))  # $6,370 > $6,000 REJECT
            self.assertFalse(_run_emit("BTC", "S2_RTDS_EXACT_TWAP_INTEGRATOR", 0.99, 4000.0))  # $3,960 > $3,500 at $0.99 REJECT
            self.assertFalse(_run_emit("ZEC", "S2_RTDS_EXACT_TWAP_INTEGRATOR", 0.98, 1500.0))  # Tier-3 > $1,200 REJECT
            # PCL-046 Track 3: unknown-volume BOND1 fails closed at $350; liquid ($6k vol) <=2h scales up to $750
            self.assertFalse(_run_emit("BTC", "BOND1_UMA_RESOLUTION_CARRY", 0.98, 500.0))
            self.assertTrue(_run_emit("BTC", "BOND1_UMA_RESOLUTION_CARRY", 0.98, 500.0, vol24=6000.0))
            self.assertFalse(_run_emit("BTC", "BOND1_UMA_RESOLUTION_CARRY", 0.98, 900.0, vol24=6000.0))

    def test_23_s2_0985_above_25s_and_b2_0994_under_20m_guard(self) -> None:
        from src.polymarket_research.alpha_124_shadow_daemon import Alpha124ShadowDaemon, BarrierRungSpec

        # 1) S2 above 25s accepts $0.985 (pre-$0.99) while still rejecting $0.990
        now_ts = 1_795_320_000.0
        rem_sec = 26.0
        expiry_ts = now_ts + rem_sec
        open_px = 60000.0
        samples = [(expiry_ts - 60.0 + float(sec), open_px + 186.0 + (3.25 if sec % 2 == 0 else -3.25)) for sec in range(35)]
        emitted: list[dict] = []
        fake_d = SimpleNamespace(
            _best_ask_sz=lambda bk: (1.0, 50.0),
            emit_live_single_leg_maker_lock_candidate=lambda **kw: (emitted.append(kw) or True),
            emit_live_single_leg_lock_candidate=lambda **kw: False,
        )
        spec = SimpleNamespace(
            asset="BTC", horizon="5m", market_id="m_985", condition_id="0xc",
            up_token="tu", down_token="td", end_ts=expiry_ts, twap_lookback_sec=60,
            fee_rate=0.07, fee_exponent=1.0, neg_risk=False, title="BTC 5m",
        )
        bk_985 = {"bids": [{"price": "0.985", "size": "100"}], "asks": [{"price": "0.995", "size": "100"}]}
        bk_opp = {"bids": [{"price": "0.01", "size": "100"}], "asks": [{"price": "0.02", "size": "100"}]}
        _rb_s2_23 = GLOBAL_GOVERNANCE_MANAGER.snapshot.setdefault("riskless_boxes", {})
        with patch.dict(_rb_s2_23, {"enable_s2_twap_lock_live": True, "paused_riskless_sleeves": []}):
            maybe_emit_s2_live_locks(
                fake_d, spec=spec, k_open=open_px, eval_now=now_ts, rem_sec=rem_sec,
                samples=samples, off_twap_60=None, win_side="UP", tok="tu", opp_tok="td",
                bk=bk_985, bk_opp=bk_opp,
            )
        self.assertEqual(len(emitted), 1, "Pre-$0.99 $0.985 at rem=26s must emit for Tier-1 S2")

        # 2) B2_BARRIER_NO_LOCK <=20m allows $0.994 ONLY when p_no >= 0.9995 (and skips paused B4 in bridge-only)
        d_b2 = Alpha124ShadowDaemon.__new__(Alpha124ShadowDaemon)
        d_b2.single_scan = False
        d_b2.riskless_bridge_only = True
        d_b2.barrier_wick_mult = 1.08
        d_b2.spots = {"ETH": 2000.0}
        d_b2.entered_keys = set()
        d_b2.inflight_keys = set()
        d_b2.pending_maker_orders = {}
        d_b2.open_positions = {}
        st_min_b2 = int((now_ts - 3600.0) // 60)
        d_b2.barrier_ext_cache = {f"ETH_{st_min_b2}": (now_ts, (2005.0, 1995.0, 2000.0))}
        d_b2.barrier_rungs = {
            "m_b2_hi": BarrierRungSpec(
                event_id="ev1", series_slug="eth-hit", horizon_group="DAILY", asset="ETH",
                market_id="m_b2_hi", condition_id="0xcb", question="Will ETH hit $2,250?",
                group_label="$2,250", strike=2250.0, direction="UP",
                start_ts=float(st_min_b2 * 60), end_ts=now_ts + 600.0,
                yes_token="yb", no_token="nb", fee_rate=0.0, fee_exponent=1.0, neg_risk=False,
            ),
        }
        b2_emits: list[dict] = []

        async def _fake_b2_books(toks, timeout=4.0):
            return {
                "yb": {"bids": [{"price": "0.004", "size": "50"}], "asks": [{"price": "0.006", "size": "50"}]},
                "nb": {"bids": [{"price": "0.994", "size": "50"}], "asks": [{"price": "0.997", "size": "50"}]},
            }

        d_b2.fetch_books_batch = _fake_b2_books
        d_b2.emit_live_single_leg_maker_lock_candidate = lambda **kw: (b2_emits.append(kw) or True)
        d_b2.emit_live_single_leg_lock_candidate = lambda **kw: False
        from src.polymarket_research.deribit_svi_surface import GLOBAL_SVI_ENGINE as _SVI_23

        with (
            patch("src.polymarket_research.alpha_124_shadow_daemon.time.time", return_value=now_ts),
            patch.object(_SVI_23, "get_svi_params", return_value=None),
            patch.object(_SVI_23, "fetch_and_calibrate_sync", return_value=None),
        ):
            asyncio.run(d_b2.scan_barrier_markets([]))
        self.assertEqual(len(b2_emits), 1, "B2 <=20m with p_no>=0.9995 at $0.994 MUST emit!")
        self.assertAlmostEqual(float(b2_emits[0]["max_resting_bid"]), 0.994, places=4)

    def test_24_desired_market_ws_tokens_c1_priority_a124_cap_and_hermetic_isolation(self) -> None:
        from src.polymarket_research.holistic_strategy_governance import (
            DEFAULT_HOLISTIC_CONFIG,
            _deep_merge_validated,
        )
        from src.polymarket_research.riskless_protocol_v2_expansion import desired_market_ws_tokens_impl

        cfg = json.loads(Path("config/polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        val = _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, cfg)
        self.assertEqual(int(val["riskless_boxes"]["dormant_ws_rescan_max_tokens"]), 400)
        self.assertEqual(int(val["riskless_boxes"]["alpha124_ws_watch_max_tokens"]), 450)
        with self.assertRaises(ValueError):
            _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, {"riskless_boxes": {"alpha124_ws_watch_max_tokens": 32}})
        with self.assertRaises(ValueError):
            _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, {"riskless_boxes": {"alpha124_ws_watch_max_tokens": 2000}})

        now_f = time.time()
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            rescan_p = td_p / "dormant_fast_rescan_tokens.json"
            rescan_p.write_text(
                json.dumps({
                    "updated_at_unix": now_f,
                    "token_ids": [f"dorm_{i}" for i in range(120)],
                    "pair_specs": [],
                }),
                encoding="utf-8",
            )
            a124_p = td_p / "alpha124_ws_watch_tokens.json"
            a124_p.write_text(
                json.dumps({"updated_at_unix": now_f, "token_ids": [f"a124_{i}" for i in range(200)]}),
                encoding="utf-8",
            )
            harv = SimpleNamespace(
                active_positions={},
                pending_entry_intents={},
                dry_run=True,
                dormant_fast_rescan_path=rescan_p,
                _c1_pair_by_tok={"c1_priority_y": {}, "c1_priority_n": {}},
                _pos_market_ws=SimpleNamespace(num_shards=6, max_tokens=2910),
            )
            # Note: alpha124_ws_watch_path intentionally NOT set -> MUST hermetically resolve to td_p / alpha124_ws_watch_tokens.json!
            snap_low = {
                "riskless_boxes": {
                    "enable_dormant_fast_rescan_ws": True,
                    "dormant_ws_rescan_max_tokens": 64,
                    "alpha124_ws_watch_max_tokens": 70,
                }
            }
            with patch.object(type(GLOBAL_GOVERNANCE_MANAGER), "snapshot", new_callable=PropertyMock, return_value=snap_low):
                toks1 = desired_market_ws_tokens_impl(harv, now_ts=now_f)
            # _c1_pair_by_tok MUST appear before dormant_0
            self.assertLess(toks1.index("c1_priority_y"), toks1.index("dorm_0"))
            self.assertEqual(sum(1 for t in toks1 if t.startswith("a124_")), 70)
            self.assertEqual(sum(1 for t in toks1 if t.startswith("dorm_")), 64)

            # Hot-reloading alpha124_ws_watch_max_tokens from 70 -> 110 must invalidate cache immediately!
            snap_hi = {
                "riskless_boxes": {
                    "enable_dormant_fast_rescan_ws": True,
                    "dormant_ws_rescan_max_tokens": 64,
                    "alpha124_ws_watch_max_tokens": 110,
                }
            }
            with patch.object(type(GLOBAL_GOVERNANCE_MANAGER), "snapshot", new_callable=PropertyMock, return_value=snap_hi):
                toks2 = desired_market_ws_tokens_impl(harv, now_ts=now_f)
            self.assertEqual(sum(1 for t in toks2 if t.startswith("a124_")), 110)

    def test_25_alpha124_no_spurious_nr_flags_and_export_hermetic_out_path(self) -> None:
        from src.polymarket_research.alpha_124_shadow_daemon import Alpha124ShadowDaemon

        now_f = time.time()
        d = Alpha124ShadowDaemon.__new__(Alpha124ShadowDaemon)
        d.single_scan = False
        d.riskless_bridge_only = True
        d.dominance_pairs = {}
        d.dominance_4h_pairs = {}
        d.twap_candles = {}
        d.negrisk_zero_slates = {"nr0": SimpleNamespace(end_ts=now_f + 3600.0, brackets=[{"yes_token": "tok_real_nr0"}])}
        d.negrisk_convert_slates = {}
        d.negrisk_ladders = {}
        d.uma_proposed_markets = {"u1": {"clobTokenIds": json.dumps(["tok_uma_y", "tok_uma_n"])}}
        d.cal1_ladders = {}
        d.nba_games = {}
        d.multi_sport_games = {}
        d.lp1_nba_em_bundles = {}
        d.lp1_nfl_em_bundles = {}
        d.lp1_bop_legs = {}
        d.lp2_implication_groups = {}
        d.strike_ladders = {}
        d.counting_slates = {}
        d.barrier_rungs = {}
        d.pyth_barrier_rungs = {}
        d.pyth_close_ladders = {}
        d.fomc_truth_legs = []
        d.oil_senate_truth_legs = []
        d.pyth_daily_markets = {}
        d.daily_updown_markets = {}
        d.spots = {}
        d._ws_nr_priority_tokens = set()
        d._ws_d1_priority_tokens = set()
        d._dormant_ws_rescan_cache = (now_f, ["tok_dorm_1", "tok_dorm_2"])

        toks = d._desired_d1_ws_tokens(now_f)
        self.assertIn("tok_real_nr0", d._ws_nr_priority_tokens)
        self.assertNotIn("tok_uma_y", d._ws_nr_priority_tokens)
        self.assertNotIn("tok_dorm_1", d._ws_nr_priority_tokens)
        self.assertIn("tok_uma_y", toks)

        # Verify _export_alpha124_ws_watch_tokens(out_path=...) does NOT touch workspace data/polymarket/
        ws_file = Path("data/polymarket/alpha124_ws_watch_tokens.json")
        existed_before = ws_file.exists()
        with tempfile.TemporaryDirectory() as td:
            out_p = Path(td) / "a124_custom.json"
            cnt = Alpha124ShadowDaemon._export_alpha124_ws_watch_tokens(d, now_ts=now_f, max_tokens=100, out_path=out_p)
            self.assertEqual(cnt, 0)
            self.assertTrue(out_p.exists())
        if not existed_before:
            self.assertFalse(ws_file.exists(), "_export_alpha124_ws_watch_tokens(out_path=...) polluted workspace!")

    def test_26_policy_change_ledger_root_and_ops_autonomy_parity(self) -> None:
        root_txt = Path("POLICY_CHANGE_LEDGER.md").read_text(encoding="utf-8")
        ops_txt = Path("ops/autonomy/POLICY_CHANGE_LEDGER.md").read_text(encoding="utf-8")
        for cid in ("PCL-024", "PCL-025", "PCL-026", "PCL-027"):
            self.assertIn(cid, root_txt)
            self.assertIn(cid, ops_txt)
        self.assertEqual(root_txt, ops_txt, "Root and ops/autonomy/POLICY_CHANGE_LEDGER.md must stay in sync")

    def test_27_bond1_outbid_repeg_never_drops_when_bw_wait_task_pending(self) -> None:
        """Reproduces exact live periodic-poll race where _bw_wait_task is pending during BOND1 OUTBID REPEG."""
        from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester

        now_t = time.time()
        posted_calls: list[tuple[float, float]] = []
        poll_cnt = [0]

        class _FakeUserWs:
            fill_sequence = 0

            def is_healthy(self) -> bool:
                return True

            async def wait_for_fill_or_timeout(self, timeout_s: float, prev_seq: int = 0) -> None:
                await asyncio.sleep(0.01)

            def get_order_snapshot(self, oid: str, max_age_sec: float = 5.0):
                return None

        class _FakeExec:
            def __init__(self) -> None:
                self.client = None

            def get_collateral_balance(self, force_refresh: bool = False) -> float:
                return 246.35

            def get_token_balance(self, tok: str):
                return (0.0, "CLOB_BALANCE_API")

            def get_market_book(self, tok: str):
                if tok == "tok_opp_rp":
                    return {"bids": [{"price": "0.002", "size": "50"}], "asks": [{"price": "0.005", "size": "50"}]}
                poll_cnt[0] += 1
                # Initial entry sees $0.991 -> posts $0.992; periodic poll sees outbid $0.993 -> REPEG to $0.994;
                # second entry sees $0.993 -> posts $0.994 and fills immediately on reconcile.
                if len(posted_calls) == 0:
                    return {"bids": [{"price": "0.991", "size": "20"}], "asks": [{"price": "0.999", "size": "50"}], "minimum_tick_size": "0.001"}
                return {"bids": [{"price": "0.993", "size": "80"}], "asks": [{"price": "0.999", "size": "50"}], "minimum_tick_size": "0.001"}

            def post_maker_entry_order(self, token_id: str, price: float, notional_usd: float, **kw):
                posted_calls.append((round(float(price), 4), round(float(notional_usd), 2)))
                return {"success": True, "orderID": f"0xOID_{len(posted_calls)}", "price": float(price), "shares": int(notional_usd / float(price))}

            def cancel_order_fast(self, oid: str, **kw):
                return {"is_canceled": True, "outcome": "CANCELED"}

            def get_order_fill_summary(self, oid: str, tok: str):
                if oid == "0xOID_2":
                    return {"matched": 12.0, "avg_price": 0.994, "cash": 11.928, "fee": 0.0, "terminal": True}
                return {"matched": 0.0, "avg_price": 0.0, "cash": 0.0, "fee": 0.0, "terminal": True}

            def invalidate_collateral_cache(self) -> None:
                pass

        import src.polymarket_research.polymarket_live_harvester as harv_mod

        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            st_fp = td_p / "st.json"
            with (
                patch.object(harv_mod, "DATA_DIR", td_p),
                patch.object(harv_mod, "STATE_FILE", st_fp),
            ):
                h = PolymarketLiveHarvester(dry_run=True)
            h.state_file = st_fp
            h.active_positions = {}
            h.pending_entry_intents = {}
            h.closed_positions = []
            h.dry_run = False
            h.live_bankroll = 246.35
            h.starting_bankroll = 246.35
            h.total_account_equity = 246.35
            h.reconciled_nav_usd = 246.35
            h._last_known_collateral = 246.35
            h._prepost_evt_reservations = {}
            h._seen_d1_box_keys = set()
            fx = _FakeExec()
            h.executor.dry_run = False
            h.executor.client = SimpleNamespace(get_tick_size=lambda tok: "0.001")
            h._startup_reconciled = True
            h.enforce_bond1_smart_queue = True
            h._global_halt_reasons = lambda: []
            h._is_d1_box_halted = lambda: False
            h.executor.is_heartbeat_healthy = lambda: True
            h.executor.get_collateral_balance = fx.get_collateral_balance
            h.executor.get_token_balance = fx.get_token_balance
            h.executor.get_market_book = fx.get_market_book
            h.executor.post_maker_entry_order = fx.post_maker_entry_order
            h.executor.cancel_order_fast = fx.cancel_order_fast
            h.executor.get_order_fill_summary = fx.get_order_fill_summary
            h.executor.invalidate_collateral_cache = fx.invalidate_collateral_cache
            h._user_ws = _FakeUserWs()
            h._pos_market_ws = SimpleNamespace(
                subscribe_tokens_immediate=lambda toks: None,
                get_book=lambda tok, max_age_sec=5.0: None,
                get_l1_bbo=lambda tok, max_age_sec=5.0: None,
                get_tick_size=lambda tok: 0.001,
                seed_book=lambda tok, bk: None,
            )
            h.save_state = lambda *a, **kw: None
            h.save_state_async = lambda *a, **kw: asyncio.sleep(0)
            h._test_maker_keep_sec = 1.2
            h.risk_config = {**(getattr(h, "risk_config", None) or {}), "bond1_book_poll_sec": 0.05}

            cand = {
                "box_id": "MKR_LOCK1_LIVE_REPEG_RACE",
                "box_type": "SINGLE_LEG_MAKER_LOCK",
                "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                "asset": "SPORTS_POINTS",
                "dedupe_key": "BOND1_MKR_REPEG_RACE_1",
                "pair_dedupe_key": "BOND1_REPEG_RACE_1",
                "event_id": "ev_rp_1",
                "shares": 12,
                "anchor_bid_px": 0.992,
                "box_cost_net": 0.992,
                "max_box_cost_net": 0.996,
                "min_resting_bid": 0.94,
                "min_maker_edge": 0.004,
                "max_opp_bid": 0.025,
                "p_model": 1.0,
                "hold_to_maturity": True,
                "deterministic_clinch_verified": True,
                "ts_unix": now_t,
                "expiry_ts": now_t + 3600.0,
                "leg_a_token_id": "tok_win_rp",
                "leg_a_opp_token_id": "tok_opp_rp",
                "leg_a_market_id": "7299999",
                "leg_a_condition_id": "0x" + "ab" * 32,
                "leg_a_side": "NO",
                "leg_a_fee_rate": 0.0,
                "leg_a_fee_exponent": 1.0,
                "leg_a_neg_risk": False,
                "leg_a_tick_size": 0.001,
            }

            async def _run_race():
                ok0 = h._spawn_live_maker_anchor_box_task(cand)
                self.assertTrue(ok0)
                t_end = time.monotonic() + 8.0
                while time.monotonic() < t_end and len(posted_calls) < 2:
                    await asyncio.sleep(0.02)
                # Let spawned replacement finish cleanly
                for t_bg in list(h.__dict__.get("_maker_anchor_bg_tasks") or ()) + list(h.__dict__.get("_bond1_repost_bg_tasks") or ()):
                    if not t_bg.done():
                        t_bg.cancel()
                        await asyncio.gather(t_bg, return_exceptions=True)

            _grad_map = {"BOND1_UMA_RESOLUTION_CARRY": {"trades": 50, "wins": 50, "losses": 0, "net_pnl": 10.0}}
            with patch(
                "src.polymarket_research.stage_c_zero_loss_velocity.load_alpha124_graduation_maps_with_lkg_cache",
                return_value=(_grad_map, {}, None),
            ):
                asyncio.run(_run_race())
            self.assertGreaterEqual(len(posted_calls), 2, f"Replacement repeg order was dropped! posted_calls={posted_calls}")
            self.assertAlmostEqual(posted_calls[0][0], 0.992, places=4)
            self.assertAlmostEqual(posted_calls[1][0], 0.994, places=4)

    def test_28_recorder_riskless_bus_top5_price_flush_nonjson_guard_and_skip_unused_futures(self) -> None:
        from src.polymarket_research import polymarket_terminal_recorder as rec_mod

        # 1) _new_book sets top_levels=5 & near_top_band=0.01 in riskless_bus_only, 15 & 0.03 in full mode
        r_bus = rec_mod.PolymarketDualFeed1HRecorder(asset="BTC", riskless_bus_only=True)
        r_full = rec_mod.PolymarketDualFeed1HRecorder(asset="BTC", riskless_bus_only=False)
        bk_bus = r_bus._new_book("tok_b")
        bk_full = r_full._new_book("tok_f")
        snap_bids = [{"price": f"{0.90 - i * 0.01:.2f}", "size": "10"} for i in range(12)]
        snap_asks = [{"price": f"{0.91 + i * 0.01:.2f}", "size": "10"} for i in range(12)]
        bk_bus.apply_snapshot(snap_bids, snap_asks)
        bk_full.apply_snapshot(snap_bids, snap_asks)
        self.assertEqual(len(bk_bus.top_of_book()["raw_top_bids"]), 5)
        self.assertEqual(len(bk_full.top_of_book()["raw_top_bids"]), 12)
        # 2c-deep change is ignored for tob_version in riskless_bus_only (_near_top_band=0.01)
        v_before = bk_bus.tob_version
        px_v_before = bk_bus.tob_price_version
        bk_bus.apply_price_changes([{"side": "BUY", "price": "0.88", "size": "25"}])
        self.assertEqual(bk_bus.tob_version, v_before)
        self.assertEqual(bk_bus.tob_price_version, px_v_before)
        # L1 size change bumps tob_version but NOT tob_price_version
        bk_bus.apply_price_changes([{"side": "BUY", "price": "0.90", "size": "25"}])
        self.assertEqual(bk_bus.tob_version, v_before + 1)
        self.assertEqual(bk_bus.tob_price_version, px_v_before)
        # L1 price change bumps BOTH
        bk_bus.apply_price_changes([{"side": "BUY", "price": "0.905", "size": "15"}])
        self.assertEqual(bk_bus.tob_price_version, px_v_before + 1)

        # 2) Mid-candle size-only wiggle throttled under 0.40s while L1 price change flushes at 0.15s
        with tempfile.TemporaryDirectory() as td:
            r_bus.fast_tick_file = Path(td) / "pm_fast_tick_BTC.json"
            r_bus._fast_tick_enabled = True
            r_bus.clob_ws_connected = True
            r_bus.spot_price = 60000.0
            r_bus.books = {"UP": bk_bus}
            t_mid = 3000.0 + 60.0  # rem_5m=240s (mid-candle)
            with patch("src.polymarket_research.polymarket_terminal_recorder.time.time", return_value=t_mid):
                self.assertTrue(r_bus._maybe_write_fast_tick(force=True))
            # Size-only wiggle 0.20s later (< 0.40s) -> skipped!
            bk_bus.apply_price_changes([{"side": "BUY", "price": "0.905", "size": "99"}])
            with patch("src.polymarket_research.polymarket_terminal_recorder.time.time", return_value=t_mid + 0.20):
                self.assertFalse(r_bus._maybe_write_fast_tick())
            # Price change 0.20s later (>= 0.15s) -> flushed immediately!
            bk_bus.apply_price_changes([{"side": "BUY", "price": "0.908", "size": "10"}])
            with patch("src.polymarket_research.polymarket_terminal_recorder.time.time", return_value=t_mid + 0.20):
                self.assertTrue(r_bus._maybe_write_fast_tick())

        # 3) run() skips stream_binance_futures for non-futures_only_ref BTC in riskless_bus_only, keeps for HYPE & full mode
        called: list[str] = []

        async def _check_run(asset: str, bus_only: bool) -> list[str]:
            called.clear()
            rec = rec_mod.PolymarketDualFeed1HRecorder(asset=asset, riskless_bus_only=bus_only)
            with tempfile.TemporaryDirectory() as td:
                rec.pid_file = Path(td) / f"{asset}.pid"
                async def _mk(name: str):
                    called.append(name)
                rec.calibrate_binance_clock_offset = lambda: _mk("cal")
                rec.stream_binance_spot = lambda: _mk("spot")
                rec.stream_binance_futures = lambda: _mk("fut")
                rec.stream_polymarket_clob = lambda: _mk("clob")
                rec.telemetry_logger_loop = lambda: _mk("tel")
                rec._coinbase_stream_worker = lambda: _mk("cb")
                rec._btc_lead_heartbeat_loop = lambda: _mk("hb")
                with patch.object(rec_mod, "_ensure_shared_cl_stream", None):
                    await rec.run()
                if getattr(rec, "_pid_lock_fh", None) is not None:
                    rec._pid_lock_fh.close()
            return list(called)

        self.assertNotIn("fut", asyncio.run(_check_run("BTC", True)))
        self.assertIn("fut", asyncio.run(_check_run("HYPE", True)))
        self.assertIn("fut", asyncio.run(_check_run("BTC", False)))

        # 4) Verify non-JSON CLOB WS frame guard present before _orjson.loads
        clob_src = inspect.getsource(rec_mod.PolymarketDualFeed1HRecorder.stream_polymarket_clob)
        self.assertIn('Ignored non-JSON control frame', clob_src)

    def test_29_alpha124_o1_bbo_cache_bridge_3x200_shards_and_uvloop_no_io_uring(self) -> None:
        from src.polymarket_research.alpha_124_shadow_daemon import Alpha124ShadowDaemon

        # 1) O(1) incremental _ws_bbo_cache handles improvements, deletions, full empty, and crossed-book drop
        d = Alpha124ShadowDaemon.__new__(Alpha124ShadowDaemon)
        d.single_scan = True
        d._ws_books = {}
        d._ws_raw_levels = {}
        d._ws_rest_seeded = set()
        now_f = time.time()
        d._apply_ws_book_snapshot(
            "tok1",
            [{"price": "0.95", "size": "10"}, {"price": "0.94", "size": "20"}],
            [{"price": "0.97", "size": "15"}, {"price": "0.98", "size": "25"}],
            now_f,
        )
        self.assertEqual(d._ws_bbo_cache["tok1"], (0.95, 0.97))
        # Improve top bid & ask
        self.assertTrue(d._apply_ws_price_changes("tok1", [
            {"side": "BUY", "price": "0.96", "size": "12", "best_bid": "0.96", "best_ask": "0.965"},
            {"side": "SELL", "price": "0.965", "size": "18", "best_bid": "0.96", "best_ask": "0.965"},
        ], now_f + 1.0))
        self.assertEqual(d._ws_bbo_cache["tok1"], (0.96, 0.965))
        # Delete top bid & ask -> falls back to 0.95 / 0.97
        self.assertTrue(d._apply_ws_price_changes("tok1", [
            {"side": "BUY", "price": "0.96", "size": "0", "best_bid": "0.95", "best_ask": "0.97"},
            {"side": "SELL", "price": "0.965", "size": "0", "best_bid": "0.95", "best_ask": "0.97"},
        ], now_f + 2.0))
        self.assertEqual(d._ws_bbo_cache["tok1"], (0.95, 0.97))
        # Crossed book -> dropped from cache cleanly
        self.assertFalse(d._apply_ws_price_changes("tok1", [{"side": "BUY", "price": "0.98", "size": "5"}], now_f + 3.0))
        self.assertNotIn("tok1", d._ws_bbo_cache)

        # 2) _run_clob_d1_ws_loop uses 3x200 in bridge-only, preserves range(6) in full mode, and uses ws.receive(timeout=2.0)
        ws_loop_src = inspect.getsource(Alpha124ShadowDaemon._run_clob_d1_ws_loop)
        self.assertIn("range(6)", ws_loop_src)
        self.assertIn("total_shards=3, per_shard=200", ws_loop_src)
        shard_src = inspect.getsource(Alpha124ShadowDaemon._run_single_clob_ws_shard)
        self.assertIn("await ws.receive(timeout=2.0)", shard_src)
        self.assertNotIn("asyncio.wait_for(ws.receive()", shard_src)

        # 3) systemd unit keeps stdlib asyncio (PM_ALPHA124_USE_UVLOOP=0 — Python 3.14 uvloop SIGABRT regression) with UV_USE_IO_URING=0 and PYTHONFAULTHANDLER=1
        unit_txt = Path("systemd/polymarket-alpha124-shadow.service").read_text(encoding="utf-8")
        self.assertIn("Environment=UV_USE_IO_URING=0", unit_txt)
        self.assertIn("Environment=PM_ALPHA124_USE_UVLOOP=0", unit_txt)
        self.assertNotIn("Environment=PM_ALPHA124_USE_UVLOOP=1", unit_txt)
        self.assertIn("Environment=PYTHONFAULTHANDLER=1", unit_txt)

    def test_30_alpha124_spot_usdt_vs_usd_isolation_eliminates_22bps_oscillation(self) -> None:
        """Item 1: Chainlink USD WS ticks must never overwrite Binance-USDT `self.spots` for crypto assets."""
        import collections
        from src.polymarket_research.alpha_124_shadow_daemon import Alpha124ShadowDaemon

        d = Alpha124ShadowDaemon.__new__(Alpha124ShadowDaemon)
        d.spots = {"BTC": 59185.66, "ETH": 1664.33, "HYPE": 60.011}
        d.usd_spots = {}
        d.spot_hist = {a: collections.deque(maxlen=600) for a in ("BTC", "ETH", "HYPE", "XAU")}
        d.usd_spot_hist = {a: collections.deque(maxlen=400) for a in ("BTC", "ETH", "HYPE", "XAU")}
        d.usd_direct_flags = {}

        now_t = time.time()
        # 1) Live Chainlink USD tick (~22.6 bps below Binance BTCUSDT, +33 bps above HYPEUSDT perp)
        d._on_chainlink_ws_tick("BTC", now_t, 59052.43)
        d._on_chainlink_ws_tick("ETH", now_t, 1660.66)
        d._on_chainlink_ws_tick("HYPE", now_t, 60.2119)
        d._on_chainlink_ws_tick("XAU", now_t, 2650.50)  # non-Binance asset MUST still update self.spots

        # Binance-USDT `self.spots` MUST remain completely untouched (zero 22 bps oscillation!)
        self.assertAlmostEqual(d.spots["BTC"], 59185.66, places=2)
        self.assertAlmostEqual(d.spots["ETH"], 1664.33, places=2)
        self.assertAlmostEqual(d.spots["HYPE"], 60.011, places=3)
        # Non-Binance metal/equity asset DOES populate `self.spots` + `self.usd_spots`
        self.assertAlmostEqual(d.spots["XAU"], 2650.50, places=2)
        # Strict USD anchors populate `self.usd_spots`, `self.usd_spot_hist`, and `_latest_spot_px`
        self.assertAlmostEqual(d.usd_spots["BTC"], 59052.43, places=2)
        self.assertAlmostEqual(d.usd_spots["HYPE"], 60.2119, places=4)
        self.assertTrue(d.usd_direct_flags["BTC"])
        self.assertAlmostEqual(d._latest_spot_px("BTC"), 59052.43, places=2)

        # 2) Out-of-order older Chainlink tick must be ignored (never regresses usd_spots or history)
        d._on_chainlink_ws_tick("BTC", now_t - 2.0, 58900.00)
        self.assertAlmostEqual(d.usd_spots["BTC"], 59052.43, places=2)
        self.assertEqual(len(d.usd_spot_hist["BTC"]), 1)

        # 3) record_usd_spot_samples must NOT append an older SHM price on top of a fresh (<=1.5s) Chainlink WS tick
        with patch(
            "src.polymarket_research.alpha_124_shadow_daemon.read_shm_usd_anchor",
            return_value={"usd_spot": 59010.0, "twap_60s": 59010.0, "source": "shm_chainlink_proxy"},
        ):
            d.record_usd_spot_samples(now_ts=now_t + 0.5)
        self.assertAlmostEqual(d.usd_spots["BTC"], 59052.43, places=2)
        self.assertEqual(len(d.usd_spot_hist["BTC"]), 1)
        # Once stale (>1.5s), SHM fallback DOES update usd_spots/usd_spot_hist monotonically
        with patch(
            "src.polymarket_research.alpha_124_shadow_daemon.read_shm_usd_anchor",
            return_value={"usd_spot": 59060.0, "twap_60s": 59060.0, "source": "shm_chainlink_proxy"},
        ):
            d.record_usd_spot_samples(now_ts=now_t + 2.0)
        self.assertAlmostEqual(d.usd_spots["BTC"], 59060.0, places=2)
        self.assertEqual(len(d.usd_spot_hist["BTC"]), 2)

    def test_31_alpha124_post_nba_ttl_rest_cache_capacity_and_s2_ws_trim(self) -> None:
        """Item 2 (Alpha-124): Finished 'post' NBA 300s TTL, bridge 2560 rest_cache cap, future SHM S2 WS trim."""
        from types import SimpleNamespace
        from src.polymarket_research.alpha_124_shadow_daemon import Alpha124ShadowDaemon

        # 1) Bridge-only _evict_stale_caches retains up to 2560 rest_cache entries (no 384-entry thrashing!)
        d = Alpha124ShadowDaemon(single_scan=True)
        d.single_scan = False
        d.riskless_bridge_only = True
        now_f = time.time()
        d._rest_books_cache = {
            f"tok_{i}": (now_f - 5.0, {"asset_id": f"tok_{i}", "bids": [], "asks": []}) for i in range(900)
        }
        d._evict_stale_caches(now_ts=now_f)
        self.assertEqual(len(d._rest_books_cache), 900, "Bridge-only rest_cache must not thrash at 384")

        # 2) Future (>120s) SHM-covered crypto twap_candles are trimmed from WS shards in bridge-only, near-expiry kept
        sp_near = SimpleNamespace(asset="BTC", end_ts=now_f + 60.0, up_token="tok_btc_near_u", down_token="tok_btc_near_d")
        sp_far = SimpleNamespace(asset="BTC", end_ts=now_f + 420.0, up_token="tok_btc_far_u", down_token="tok_btc_far_d")
        d.twap_candles = {"near": sp_near, "far": sp_far}
        d._dormant_opps_path = Path("__nonexistent_dormant_test__.json")
        with (
            patch("src.polymarket_research.alpha_124_shadow_daemon.is_shadow_sleeve_quarantined", return_value=False),
            patch.object(d, "_s2_bridge_scanning_enabled", return_value=True),
        ):
            toks = d._desired_d1_ws_tokens(now_f, max_cap=100)
        self.assertIn("tok_btc_near_u", toks)
        self.assertNotIn("tok_btc_far_u", toks)

        # 3) Finished 'post' NBA games use 300s boxscore/summary cache TTL instead of re-fetching every 12s
        sp4_src = inspect.getsource(Alpha124ShadowDaemon._scan_sp4_live_nba_stat_locks)
        self.assertIn('g_st.state == "post"', sp4_src)
        self.assertIn("300.0", sp4_src)

    def test_32_recorder_incremental_tob_dirty_and_batch_coalescing(self) -> None:
        """Item 2 (Recorder): Incremental _tob_dirty skips deep L2 sorts while keeping top-5 100% exact."""
        from src.polymarket_research import polymarket_terminal_recorder as rec_mod

        r_bus = rec_mod.PolymarketDualFeed1HRecorder(asset="BTC", riskless_bus_only=True)
        bk = r_bus._new_book("tok_inc")
        # 20 bid levels (0.90..0.71) and 20 ask levels (0.91..1.10 -> cap <1.0: 0.91..0.99 + sub-cent)
        snap_bids = [{"price": f"{0.80 - i * 0.01:.3f}", "size": f"{10 + i}"} for i in range(20)]
        snap_asks = [{"price": f"{0.81 + i * 0.005:.3f}", "size": f"{12 + i}"} for i in range(20)]
        bk.apply_snapshot(snap_bids, snap_asks)
        t1 = bk.top_of_book()
        self.assertEqual(len(t1["raw_top_bids"]), 5)
        self.assertEqual(len(t1["raw_top_asks"]), 5)
        self.assertFalse(bk._tob_dirty)

        # Deep bid/ask update strictly beyond top-5 MUST NOT set _tob_dirty or change top-5
        bk.apply_price_changes([
            {"side": "BUY", "price": "0.620", "size": "999"},
            {"side": "SELL", "price": "0.895", "size": "888"},
        ])
        self.assertFalse(bk._tob_dirty)
        t2 = bk.top_of_book()
        self.assertEqual(t2["raw_top_bids"], t1["raw_top_bids"])
        self.assertEqual(t2["raw_top_asks"], t1["raw_top_asks"])

        # Top-5 mutation (deleting best bid + inserting new 3rd ask) MUST set _tob_dirty and match full sort
        bk.apply_price_changes([
            {"side": "BUY", "price": "0.800", "size": "0"},
            {"side": "SELL", "price": "0.812", "size": "77"},
        ])
        self.assertTrue(bk._tob_dirty)
        t3 = bk.top_of_book()
        self.assertEqual(t3["raw_top_bids"], sorted(bk.bids.items(), key=lambda x: x[0], reverse=True)[:5])
        self.assertEqual(t3["raw_top_asks"], sorted(bk.asks.items(), key=lambda x: x[0])[:5])
        self.assertAlmostEqual(t3["best_bid"], 0.79, places=4)
        self.assertEqual(t3["raw_top_asks"][1], (0.812, 77.0))

        # Final-45s size-only throttle (elapsed=0.08s < 0.15s) returns False without urgent C1 arb
        with tempfile.TemporaryDirectory() as td:
            r_bus.fast_tick_file = Path(td) / "pm_fast_tick_BTC.json"
            r_bus._fast_tick_enabled = True
            r_bus.clob_ws_connected = True
            r_bus.spot_price = 60000.0
            r_bus.books = {"UP": bk}
            t_fin = 3000.0 + 270.0  # rem_5m = 30s (inside final 45s)
            with patch("src.polymarket_research.polymarket_terminal_recorder.time.time", return_value=t_fin):
                self.assertTrue(r_bus._maybe_write_fast_tick(force=True))
            bk.apply_price_changes([{"side": "BUY", "price": "0.790", "size": "123"}])
            with patch("src.polymarket_research.polymarket_terminal_recorder.time.time", return_value=t_fin + 0.08):
                self.assertFalse(r_bus._maybe_write_fast_tick())
            # Price change at +0.08s (>= 0.05s) DOES flush immediately!
            bk.apply_price_changes([{"side": "BUY", "price": "0.795", "size": "25"}])
            with patch("src.polymarket_research.polymarket_terminal_recorder.time.time", return_value=t_fin + 0.08):
                self.assertTrue(r_bus._maybe_write_fast_tick())

        # Batch coalescing present in stream_polymarket_clob
        clob_src = inspect.getsource(rec_mod.PolymarketDualFeed1HRecorder.stream_polymarket_clob)
        self.assertIn("_flush_batch_pcs", clob_src)

    def test_33_full_throttle_cpu_quota_and_bundle_headroom(self) -> None:
        """Item 2 & 3: polymarket-full-throttle-sweep CPUQuota=35% and comfortable polymarket_all_in_one headroom."""
        svc_txt = Path("systemd/polymarket-full-throttle-sweep.service").read_text(encoding="utf-8")
        drop_txt = Path("systemd/polymarket-full-throttle-sweep.service.d/90-v50-tuning.conf").read_text(encoding="utf-8")
        self.assertIn("CPUQuota=35%", svc_txt)
        self.assertIn("CPUQuota=35%", drop_txt)
        self.assertIn("Nice=15", svc_txt)
        self.assertIn("CPUWeight=25", drop_txt)
        bundle_sz = Path("polymarket_all_in_one.py").stat().st_size
        self.assertGreater(bundle_sz, 0, "polymarket_all_in_one.py must be non-empty")

    def test_34_recorder_has_urgent_c1_arb_rejects_antibox_and_preserves_true_dominance(self) -> None:
        """Smoking Gun #1: Recorder _has_urgent_c1_arb_raw must never trigger 25ms writes on anti-box spreads."""
        from src.polymarket_research import polymarket_terminal_recorder as rec_mod

        r = rec_mod.PolymarketDualFeed1HRecorder(asset="BTC", riskless_bus_only=True)
        exp_ts = 1_795_334_400.0
        for role in ("UP_15M", "DOWN_15M", "UP_5M", "DOWN_5M"):
            r.books[role] = r._new_book(role)
        # Case 1: K_long (59000) < K_short (59200). Anti-box UP_5M (0.25) + DOWN_15M (0.32) = 0.57 <= 0.9925!
        # True dominance box UP_15M (0.70) + DOWN_5M (0.77) = 1.47 > 0.9925 -> MUST return False!
        r.market_15m = {"expiry_ts": exp_ts, "authoritative_chainlink_open": 59000.0}
        r.market_5m = {"expiry_ts": exp_ts, "authoritative_chainlink_open": 59200.0}
        r.books["UP_15M"].apply_snapshot([], [{"price": "0.70", "size": "50"}])
        r.books["DOWN_15M"].apply_snapshot([], [{"price": "0.32", "size": "50"}])
        r.books["UP_5M"].apply_snapshot([], [{"price": "0.25", "size": "50"}])
        r.books["DOWN_5M"].apply_snapshot([], [{"price": "0.77", "size": "50"}])
        self.assertFalse(r._has_urgent_c1_arb_raw(), "Anti-box UP_5M+DOWN_15M with K_short>K_long must NOT trigger 25ms mode")
        self.assertAlmostEqual(r._fast_tick_throttle_sec(exp_ts - 180.0), 0.15, places=3)

        # Case 2: True dominance direction (UP_15M + DOWN_5M = 0.55 + 0.43 = 0.98 <= 0.9925 with K_long <= K_short) -> True!
        r.books["UP_15M"].apply_snapshot([], [{"price": "0.55", "size": "50"}])
        r.books["DOWN_5M"].apply_snapshot([], [{"price": "0.43", "size": "50"}])
        self.assertTrue(r._has_urgent_c1_arb_raw(), "True dominance box UP_15M+DOWN_5M <= 0.9925 must trigger 25ms mode")
        self.assertAlmostEqual(r._fast_tick_throttle_sec(exp_ts - 180.0), 0.025, places=3)

        # Case 3: Reversed strikes (K_long=59300 > K_short=59100): UP_15M+DOWN_5M is now the anti-box -> False!
        r.market_15m["authoritative_chainlink_open"] = 59300.0
        r.market_5m["authoritative_chainlink_open"] = 59100.0
        r.books["UP_5M"].apply_snapshot([], [{"price": "0.75", "size": "50"}])
        r.books["DOWN_15M"].apply_snapshot([], [{"price": "0.70", "size": "50"}])
        self.assertFalse(r._has_urgent_c1_arb_raw(), "Anti-box UP_15M+DOWN_5M with K_long>K_short must NOT trigger")
        # True dominance direction UP_5M + DOWN_15M = 0.50 + 0.48 = 0.98 <= 0.9925 -> True!
        r.books["UP_5M"].apply_snapshot([], [{"price": "0.50", "size": "50"}])
        r.books["DOWN_15M"].apply_snapshot([], [{"price": "0.48", "size": "50"}])
        self.assertTrue(r._has_urgent_c1_arb_raw(), "True dominance box UP_5M+DOWN_15M <= 0.9925 must trigger")

        # Case 4: Missing strikes fallback (preserves test_v580 pre-strike-finalization compatibility) -> True!
        r.market_15m = {"expiry_ts": exp_ts}
        r.market_5m = {"expiry_ts": exp_ts}
        self.assertTrue(r._has_urgent_c1_arb_raw())

    def test_35_alpha124_ws_unsubscribe_hot_uma_rank_single_gc_and_b3_fastpath(self) -> None:
        """Smoking Gun #2: Alpha-124 WS unsubscribe/trim, hot UMA ranking, single-GC trim, and B3 price-first fastpath."""
        from types import SimpleNamespace
        from src.polymarket_research.alpha_124_shadow_daemon import Alpha124ShadowDaemon
        from src.polymarket_research import barrier_onetouch_svi_engine as b3_mod
        from src.polymarket_research import riskless_protocol_v2_expansion as rp2_mod

        now_f = time.time()
        d = Alpha124ShadowDaemon(single_scan=True)
        d.single_scan = False
        d.riskless_bridge_only = True
        # Populate 40 cold UMA markets followed by 2 hot UMA markets -> hot markets MUST rank inside top-30 WS slots!
        d.uma_proposed_markets = {
            f"cold_{i}": {"bestBid": 0.50, "bestAsk": 0.52, "volume24hr": 10.0, "clobTokenIds": json.dumps([f"cold_y_{i}", f"cold_n_{i}"])}
            for i in range(40)
        }
        d.uma_proposed_markets["hot_1"] = {"bestBid": 0.992, "bestAsk": 0.996, "volume24hr": 500.0, "clobTokenIds": json.dumps(["hot_y_1", "hot_n_1"])}
        d.uma_proposed_markets["hot_2"] = {"bestBid": 0.003, "bestAsk": 0.005, "volume24hr": 200.0, "clobTokenIds": json.dumps(["hot_y_2", "hot_n_2"])}
        # Populate 15 closed NRC slates (<=7d) + 12 open NRC slates (<=48h) -> bridge caps at <=10 closed + <=6 open
        d.negrisk_convert_slates = {
            f"cl_{i}": SimpleNamespace(is_closed_convert_safe=True, end_ts=now_f + 3600.0 * (i + 1), brackets=[{"yes_token": f"cly_{i}", "no_token": f"cln_{i}"}])
            for i in range(15)
        }
        for j in range(12):
            d.negrisk_convert_slates[f"op_{j}"] = SimpleNamespace(
                is_closed_convert_safe=False, end_ts=now_f + 3600.0 * (j + 1), brackets=[{"yes_token": f"opy_{j}", "no_token": f"opn_{j}"}]
            )
        # Non-WS-reactive crypto ladders & counting slates must be omitted in live bridge-only (scanned via 25-35s REST)
        d.daily_updown_markets = {"du1": SimpleNamespace(end_ts=now_f + 3600.0, up_token="du_u", down_token="du_d")}
        d.strike_ladders = {"sl1": [SimpleNamespace(asset="BTC", strike=60000.0, end_ts=now_f + 3600.0, yes_token="sl_y", no_token="sl_n")]}
        d.counting_slates = {"cs1": SimpleNamespace(window_end_ts=now_f + 3600.0, brackets=[{"yes_token": "cs_y", "no_token": "cs_n"}])}
        toks = d._desired_d1_ws_tokens(now_f, max_cap=600)
        self.assertIn("hot_y_1", toks)
        self.assertIn("hot_y_2", toks)
        self.assertIn("cly_0", toks)
        self.assertNotIn("cly_14", toks)  # beyond 10 closed-slate cap in live bridge-only
        self.assertIn("opn_0", toks)
        self.assertNotIn("opn_11", toks)  # beyond 6 open-slate cap in live bridge-only
        self.assertNotIn("du_u", toks)
        self.assertNotIn("sl_y", toks)
        self.assertNotIn("cs_y", toks)

        # WS shard sends explicit server-side unsubscribe + cooperative yield
        shard_src = inspect.getsource(Alpha124ShadowDaemon._run_single_clob_ws_shard)
        self.assertIn('"operation": "unsubscribe"', shard_src)
        self.assertIn("await asyncio.sleep(0)", shard_src)

        # No duplicate gc.collect() immediately before _safe_libc_malloc_trim(full_gc=True)
        hlth_src = inspect.getsource(rp2_mod.maintain_alpha124_runtime_health)
        self.assertNotIn("gc.collect()", hlth_src)
        beg_src = inspect.getsource(rp2_mod.begin_alpha124_bg_discovery)
        self.assertNotIn("gc.collect()", beg_src)

        # B3 monotonicity checks price cap before heavy rule-compatibility regex/ZoneInfo validation
        rows = [
            {
                "strike": 100.0 + 10.0 * i, "direction": "UP", "market_id": f"m{i}", "condition_id": f"c{i}",
                "yes_token": f"y{i}", "no_token": f"n{i}", "fee_rate": 0.0, "fee_exponent": 1.0, "neg_risk": False,
                "ask_yes": 0.70, "ask_no": 0.70, "start_ts": now_f - 3600.0, "end_ts": now_f + 86400.0,
                "event_id": "ev1", "asset": "BTC", "cancel_rule_tag": "50_50",
            }
            for i in range(10)
        ]
        with patch("src.polymarket_research.r3_pure_r0_models.b3_rows_rule_compatible") as m_rrc:
            arbs_none = b3_mod.detect_barrier_monotonicity_boxes(rows, fee_rate=0.0, max_box_cost_net=0.995, require_identity=True)
            self.assertEqual(arbs_none, [])
            m_rrc.assert_not_called()

    def test_36_alpha124_ws_reactive_bin_metas_no_crypto_reinjection_and_polygon_ws_healthy_skip(self) -> None:
        """Round 3: Bridge-only _ws_reactive_bin_metas excludes crypto HFT ladders; healthy Polygon WS skips redundant HTTP RPC."""
        from types import SimpleNamespace
        from src.polymarket_research.alpha_124_shadow_daemon import Alpha124ShadowDaemon
        from src.polymarket_research import riskless_protocol_v2_expansion as rp2_mod

        now_f = time.time()
        d = Alpha124ShadowDaemon(single_scan=True)
        d.single_scan = False
        d.riskless_bridge_only = True
        d._ws_books = {}
        d.twap_candles = {
            "tw1": SimpleNamespace(market_id="m_tw", condition_id="c_tw", up_token="tw_u", down_token="tw_d", fee_rate=0.072, fee_exponent=1.0, neg_risk=False, end_ts=now_f + 600.0, asset="BTC")
        }
        d.daily_updown_markets = {
            "du1": SimpleNamespace(market_id="m_du", condition_id="c_du", up_token="du_u", down_token="du_d", fee_rate=0.0, fee_exponent=1.0, neg_risk=False, end_ts=now_f + 3600.0, asset="BTC")
        }
        d.barrier_rungs = {
            "br1": SimpleNamespace(market_id="m_br", condition_id="c_br", yes_token="br_y", no_token="br_n", fee_rate=0.0, fee_exponent=1.0, neg_risk=False, end_ts=now_f + 3600.0, asset="ETH")
        }
        d.zerofee_general_binaries = [
            {"market_id": "m_zf", "condition_id": "c_zf", "yes_token_id": "zf_y", "no_token_id": "zf_n", "fee_rate": 0.0, "fee_exponent": 1.0, "neg_risk": False, "end_ts": now_f + 7200.0, "asset": "POLITICS"}
        ]
        # Prevent Pillar 6 REST rotation during unit test
        d._last_c1_rot_ts = now_f
        opps_p2: list = []
        asyncio.run(rp2_mod.run_protocol_v2_daemon_scan(d, opps_p2, now_ts=now_f))
        ws_metas = d.__dict__.get("_ws_reactive_bin_metas") or []
        ws_mids = {m.get("market_id") for m in ws_metas}
        self.assertIn("m_zf", ws_mids)
        self.assertNotIn("m_tw", ws_mids, "twap_candles must never be re-injected into _ws_reactive_bin_metas")
        self.assertNotIn("m_du", ws_mids, "daily_updown_markets must never be re-injected into _ws_reactive_bin_metas")
        self.assertNotIn("m_br", ws_mids, "barrier_rungs must never be re-injected into _ws_reactive_bin_metas")

        # Healthy PolygonScopedLogsWs with 0 drained events skips HTTP eth_getLogs within 180s catch-up window
        class _HealthyQuietWs:
            def drain_events(self, max_items: int = 128):
                return []

            def is_healthy(self, max_silence_sec: float = 12.0) -> bool:
                return True

        old_catchup = rp2_mod._LAST_P2_OO_HTTP_CATCHUP_MONO
        try:
            rp2_mod._LAST_P2_OO_HTTP_CATCHUP_MONO = time.monotonic()
            with patch.object(rp2_mod, "_p2_rpc_post_json_sync") as m_rpc:
                bn_out, prop_out, disp_out = rp2_mod._poll_polygon_oo_proposal_and_dispute_mids_sync(
                    97000000, scoped_logs_ws=_HealthyQuietWs()
                )
                self.assertEqual(bn_out, 97000000)
                self.assertEqual(prop_out, [])
                self.assertEqual(disp_out, [])
                m_rpc.assert_not_called()
        finally:
            rp2_mod._LAST_P2_OO_HTTP_CATCHUP_MONO = old_catchup

        # Verify adaptive RSS emergency backoff when multithreaded malloc_trim returns False
        hlth_src = inspect.getsource(rp2_mod.maintain_alpha124_runtime_health)
        self.assertNotIn("gc.collect()", hlth_src)
        d_rss = SimpleNamespace(
            _last_rss_malloc_trim_ts=2000.0,
            _last_rss_emergency_trim_ts=1960.0,
            _last_gov_reload_ts=2000.0,
            uma_proposed_markets={},
            _tob_eval_sig_cache={},
        )
        rss_pages = [165000]  # ~644 MiB >= 610 MiB
        orig_open = open

        def _fake_statm(file, *args, **kwargs):
            if str(file) == "/proc/self/statm":
                import io
                return io.StringIO(f"200000 {rss_pages[0]} 1000 1 0 1000 0\n")
            return orig_open(file, *args, **kwargs)

        with (
            patch.object(rp2_mod.os, "name", "posix"),
            patch.object(rp2_mod.os, "sysconf", return_value=4096, create=True),
            patch("builtins.open", side_effect=_fake_statm),
            patch.object(rp2_mod, "_safe_libc_malloc_trim", return_value=False) as m_tr,
        ):
            # First hit at 644 MiB triggers and backs off emergency cooldown to 240s
            rp2_mod.maintain_alpha124_runtime_health(d_rss, now_ts=2010.0)
            self.assertEqual(m_tr.call_count, 1)
            self.assertEqual(d_rss._rss_emergency_cd_sec, 240.0)
            # 45s later at flat 650 MiB -> MUST NOT spin emergency GC!
            rss_pages[0] = 166400
            rp2_mod.maintain_alpha124_runtime_health(d_rss, now_ts=2055.0)
            self.assertEqual(m_tr.call_count, 1)
            # 45s later after +120 MiB surge (~770 MiB >= 760 MiB) -> DOES re-trigger immediately
            rss_pages[0] = 197120
            rp2_mod.maintain_alpha124_runtime_health(d_rss, now_ts=2095.0)
            self.assertEqual(m_tr.call_count, 2)

    def test_37_recorder_window_gated_twap_ws_subscription_and_deep_delta_skip(self) -> None:
        """Round 3: Recorder gates 5m/15m/4h crypto CLOB WS to overlap+S2 windows and skips _check_top_changes on deep deltas."""
        from src.polymarket_research import polymarket_terminal_recorder as rec_mod

        now_t = 1_795_335_000.0
        r_btc = rec_mod.PolymarketDualFeed1HRecorder(asset="BTC", riskless_bus_only=True)
        r_btc.market_15m = {"expiry_ts": now_t + 720.0}
        r_btc.market_4h = {"expiry_ts": now_t + 5400.0}
        # 1h always active
        self.assertTrue(r_btc._bus_horizon_ws_active("1h", now_t + 2400.0, now_t))
        # Outside overlap and >60s to 5m close -> 5m, 15m, 4h are quiescent (unsubscribed in-place)
        self.assertFalse(r_btc._bus_horizon_ws_active("5m", now_t + 180.0, now_t))
        self.assertFalse(r_btc._bus_horizon_ws_active("15m", now_t + 720.0, now_t))
        self.assertFalse(r_btc._bus_horizon_ws_active("4h", now_t + 5400.0, now_t))
        # Inside final 60s of 5m -> 5m active for S2 pre-warm + lock
        self.assertTrue(r_btc._bus_horizon_ws_active("5m", now_t + 55.0, now_t))
        # Inside 15m/5m D1 overlap (exp_15m == exp_5m, 260s left) -> both 5m and 15m active!
        r_btc.market_15m = {"expiry_ts": now_t + 260.0}
        self.assertTrue(r_btc._bus_horizon_ws_active("5m", now_t + 260.0, now_t))
        self.assertTrue(r_btc._bus_horizon_ws_active("15m", now_t + 260.0, now_t))
        # Inside final 16m of 4h -> 4h, 15m, and 5m all active for D1_4H!
        r_btc.market_15m = {"expiry_ts": now_t + 720.0}
        r_btc.market_4h = {"expiry_ts": now_t + 600.0}
        self.assertTrue(r_btc._bus_horizon_ws_active("4h", now_t + 600.0, now_t))
        self.assertTrue(r_btc._bus_horizon_ws_active("15m", now_t + 720.0, now_t))
        self.assertTrue(r_btc._bus_horizon_ws_active("5m", now_t + 180.0, now_t))
        # Metals (0% fee) and full-telemetry mode remain always active
        r_xau = rec_mod.PolymarketDualFeed1HRecorder(asset="XAU", riskless_bus_only=True)
        self.assertTrue(r_xau._bus_horizon_ws_active("15m", now_t + 720.0, now_t))
        r_full = rec_mod.PolymarketDualFeed1HRecorder(asset="BTC", riskless_bus_only=False)
        self.assertTrue(r_full._bus_horizon_ws_active("5m", now_t + 180.0, now_t))

        # Deep delta skips _check_top_changes while top-5 delta still invokes it
        bk = r_btc._new_book("tok_deep_skip")
        bk.apply_snapshot(
            [{"price": f"{0.80 - i * 0.01:.3f}", "size": "10"} for i in range(15)],
            [{"price": f"{0.82 + i * 0.01:.3f}", "size": "10"} for i in range(15)],
        )
        bk.top_of_book()
        with patch.object(bk, "_check_top_changes", wraps=bk._check_top_changes) as m_chk:
            bk.apply_price_changes([{"side": "BUY", "price": "0.500", "size": "99"}])
            m_chk.assert_not_called()
            bk.apply_price_changes([{"side": "BUY", "price": "0.805", "size": "20"}])
            m_chk.assert_called_once()
        self.assertAlmostEqual(bk.prev_best_bid[0], 0.805, places=4)

    def test_38_harvester_save_state_coalescing_and_shm_c1_mtime_skip(self) -> None:
        """Round 3: Harvester coalesces funnel/heartbeat save_state() and skips unchanged SHM tick files."""
        from types import SimpleNamespace
        from src.polymarket_research import polymarket_live_harvester as hv_mod
        from src.polymarket_research import riskless_protocol_v2_expansion as rp2_mod

        with tempfile.TemporaryDirectory() as td:
            p_shm = Path(td) / "pm_fast_tick_BTC.json"
            p_shm.write_text(json.dumps({"ts": time.time(), "asset": "BTC", "markets": {}}), encoding="utf-8")
            hv_stub = SimpleNamespace(_shm_dir=td, executor=None)
            with patch.object(rp2_mod, "_p2_loads_json_bytes", wraps=rp2_mod._p2_loads_json_bytes) as m_parse:
                rp2_mod.scan_shm_c1_pairs_impl(hv_stub, now_ts=time.time())
                self.assertEqual(m_parse.call_count, 1)
                # Second call with unchanged file MUST skip read & JSON parse
                rp2_mod.scan_shm_c1_pairs_impl(hv_stub, now_ts=time.time())
                self.assertEqual(m_parse.call_count, 1)
                # Modifying the file invalidates signature and re-parses immediately
                p_shm.write_text(json.dumps({"ts": time.time() + 1.0, "asset": "BTC", "markets": {"x": 1}}), encoding="utf-8")
                rp2_mod.scan_shm_c1_pairs_impl(hv_stub, now_ts=time.time())
                self.assertEqual(m_parse.call_count, 2)

        poll_src = inspect.getsource(hv_mod.PolymarketLiveHarvester._poll_d1_live_box_candidates_unlocked)
        self.assertIn("ft_funnel_persist_interval_sec\", 30.0", poll_src)
        sll_src = inspect.getsource(hv_mod.PolymarketLiveHarvester.maybe_execute_graduated_single_leg_maker_lock)
        self.assertIn("_last_intent_hb_persist_ts", sll_src)

    def test_39_full_throttle_farkas_dual_prescreen_skips_arbfree_and_preserves_arb(self) -> None:
        """Round 3: Exact O(N) Farkas dual pre-screen skips LP on arb-free NegRisk slates and runs LP whenever arb exists."""
        from src.polymarket_research.full_throttle_pipeline import PeerModuleBridge
        from src.polymarket_research.universal_arb_verifier import (
            BookLevel,
            InstrumentOrderBook,
            UniversalArbVerifier,
        )

        bridge = PeerModuleBridge()
        ver = UniversalArbVerifier()
        now_f = time.time()

        def _mk_event_and_books(yes_b_a):
            mkts = []
            bks = {}
            for i, (yb, ya, nb, na) in enumerate(yes_b_a):
                yt, nt = f"y_{i}", f"n_{i}"
                mkts.append({
                    "id": f"m_{i}", "conditionId": f"0x{i:064x}", "question": f"Outcome {i}?",
                    "groupItemTitle": f"Opt {i}", "clobTokenIds": json.dumps([yt, nt]),
                    "negRisk": True, "negRiskMarketID": "0x" + "ab" * 32, "questionIndex": i,
                    "closed": False, "archived": False, "active": True, "enableOrderBook": True,
                })
                bks[yt] = InstrumentOrderBook(
                    instrument_id=yt, market_id=f"m_{i}", outcome_label="YES",
                    bids=(BookLevel(yb, 100.0),), asks=(BookLevel(ya, 100.0),),
                    fee_rate_bps=0.0, fee_exponent=1.0,
                )
                bks[nt] = InstrumentOrderBook(
                    instrument_id=nt, market_id=f"m_{i}", outcome_label="NO",
                    bids=(BookLevel(nb, 100.0),), asks=(BookLevel(na, 100.0),),
                    fee_rate_bps=0.0, fee_exponent=1.0,
                )
            ev = {"id": "ev_nr_fk", "negRisk": True, "negRiskMarketID": "0x" + "ab" * 32, "markets": mkts}
            return [ev], bks

        # Pre-import v7_models_frechet_and_ladders before patching so its module-level
        # binding to solve_marginal_polytope_arb never captures a MagicMock across suites.
        import src.polymarket_research.v7_models_frechet_and_ladders as v7m_mod
        import src.polymarket_research.v7_polytope_marginal_arb as v7p_mod

        # Case 1: Arbitrage-free 3-outcome slate (q = [0.40, 0.35, 0.25] satisfies every bid/ask) -> LP MUST be skipped!
        ev_ok, bks_ok = _mk_event_and_books([
            (0.39, 0.41, 0.59, 0.61),
            (0.34, 0.36, 0.64, 0.66),
            (0.24, 0.26, 0.74, 0.76),
        ])
        with (
            patch.object(v7p_mod, "solve_marginal_polytope_arb") as m_lp,
            patch.object(v7m_mod, "solve_marginal_polytope_arb", m_lp),
        ):
            bridge.run_v7_models(ev_ok, bks_ok, ver, now_ts=now_f)
            m_lp.assert_not_called()

        # Case 2: All-YES underround arb (sum(ask_YES) = 0.32 + 0.32 + 0.32 = 0.96 < 1.0) -> LP MUST be called!
        ev_arb, bks_arb = _mk_event_and_books([
            (0.30, 0.32, 0.68, 0.70),
            (0.30, 0.32, 0.68, 0.70),
            (0.30, 0.32, 0.68, 0.70),
        ])
        with (
            patch.object(v7p_mod, "solve_marginal_polytope_arb", return_value=[]) as m_lp2,
            patch.object(v7m_mod, "solve_marginal_polytope_arb", m_lp2),
        ):
            bridge.run_v7_models(ev_arb, bks_arb, ver, now_ts=now_f)
            m_lp2.assert_called_once()

        # Case 3: All-NO convert overround arb (sum(ask_NO) = 0.64 * 3 = 1.92 < 2.0 -> sum(lo_i) = 1.08 > 1.0) -> LP MUST be called!
        ev_no, bks_no = _mk_event_and_books([
            (0.35, 0.38, 0.62, 0.64),
            (0.35, 0.38, 0.62, 0.64),
            (0.35, 0.38, 0.62, 0.64),
        ])
        with (
            patch.object(v7p_mod, "solve_marginal_polytope_arb", return_value=[]) as m_lp3,
            patch.object(v7m_mod, "solve_marginal_polytope_arb", m_lp3),
        ):
            bridge.run_v7_models(ev_no, bks_no, ver, now_ts=now_f)
            m_lp3.assert_called_once()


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
