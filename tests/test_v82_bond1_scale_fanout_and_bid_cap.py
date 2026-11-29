"""
v8.2 Step-1 Profit Maximization Regression Suite:
1. Continuous `0.70`-exponent concave `BOND1` / `BOND2` Maker fanout above `$150` NAV (`SCALE` `$263.71` -> `~$19.10` / `12` slots),
   eliminating the `< $150.0` cliff while keeping `MKR_LOCK1` (`15%`) and `S2` (`12%`) scaling intact.
2. Lifted background `SINGLE_LEG_MAKER_LOCK` task ceiling (`sll_maker_max_concurrent_slots = 14`) so slots `9..12+` never stall at `8`.
3. Live `BOND1` / `BOND2` `$0.996` resting bid ceiling (`bond1_max_resting_bid_px = 0.996`) + hot-reload preemption of `> $0.996` orders.
4. Live `HarvesterCandidateBridge` (`FT_BOND1`) occupied-market filtering above `$150` NAV + `$0.996` bid cap enforcement.

Uses Python 3.12 stdlib `unittest.TestCase` (`D-010` swapless-safe).
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

import asyncio
import copy
import json
import math
from pathlib import Path
import sys
import tempfile
import time
import types
import unittest
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.polymarket_research.full_throttle_pipeline import (
    HarvesterCandidateBridge,
    InstrumentOrderBook,
)
from src.polymarket_research.holistic_strategy_governance import (
    DEFAULT_HOLISTIC_CONFIG,
    GLOBAL_GOVERNANCE_MANAGER,
    _deep_merge_validated,
)
from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester
from src.polymarket_research.riskless_protocol_v2_expansion import (
    compute_sll_and_carry_gatling_budget,
    compute_sll_entry_budget,
    spawn_live_maker_anchor_box_task_impl,
)


def _raw_book(
    asset_id: str,
    market_id: str,
    asks: list[tuple[float, float]],
    bids: list[tuple[float, float]],
    tick_size: str = "0.001",
) -> dict:
    return {
        "asset_id": asset_id,
        "market": market_id,
        "asks": [{"price": str(px), "size": str(sz)} for px, sz in asks],
        "bids": [{"price": str(px), "size": str(sz)} for px, sz in bids],
        "minimum_tick_size": tick_size,
    }


class TestV82Bond1ScaleFanoutAndBidCap(unittest.TestCase):
    def test_governance_schema_and_live_json_invariants(self) -> None:
        GLOBAL_GOVERNANCE_MANAGER.maybe_reload(force=True)
        snap = GLOBAL_GOVERNANCE_MANAGER.snapshot
        rb = snap["riskless_boxes"]
        self.assertIsInstance(rb["bond1_maker_scale_fanout_enabled"], bool)
        self.assertTrue(6 <= int(rb["sll_maker_max_concurrent_slots"]) <= 32)
        self.assertTrue(0.985 <= float(rb["bond1_max_resting_bid_px"]) <= 0.998)

        bad_slots = copy.deepcopy(snap)
        bad_slots["riskless_boxes"]["sll_maker_max_concurrent_slots"] = 2
        with self.assertRaises(ValueError):
            _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, bad_slots)

        bad_bid = copy.deepcopy(snap)
        bad_bid["riskless_boxes"]["bond1_max_resting_bid_px"] = 0.999
        with self.assertRaises(ValueError):
            _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, bad_bid)

    def test_bond1_scale_fanout_spawns_12_slots_at_263_nav_without_breaking_mlk1_or_s2(self) -> None:
        GLOBAL_GOVERNANCE_MANAGER.maybe_reload(force=True)
        gsn = copy.deepcopy(GLOBAL_GOVERNANCE_MANAGER.snapshot)
        rb = gsn["riskless_boxes"]
        now_u = 1_795_000_000.0
        collat_u = 263.713518

        hv = types.SimpleNamespace(
            dry_run=False,
            enforce_gatling_sizing=True,
            enforce_gatling_fast_gun_reserve=True,
            enforce_seed_zero_loss_focus=False,
            enforce_bond1_smart_queue=False,
            risk_config={},
            active_positions={},
            pending_entry_intents={},
            _prepost_sll_reserved_usd={},
            executor=types.SimpleNamespace(dry_run=False, client=object()),
            _is_v5_unleashed_active=lambda: True,
        )

        # 1. Verify Slot 1 at $263.71 NAV sizes to $13.00 on 0-ask books (v9 0-ask sub-market fan-out cap) and $19.10 on active-ask books:
        b_fast_1, _, _ = compute_sll_entry_budget(
            hv, "BOND1_UMA_RESOLUTION_CARRY", "MKT_1", collat_u, True, True, rb, {}, gsn, 1800.0, now_u
        )
        b_slow_1, _, _ = compute_sll_entry_budget(
            hv, "BOND1_UMA_RESOLUTION_CARRY", "MKT_1", collat_u, True, True, rb, {}, gsn, 5400.0, now_u
        )
        b_active_1, _, _ = compute_sll_entry_budget(
            hv,
            "BOND1_UMA_RESOLUTION_CARRY",
            "MKT_1",
            collat_u,
            True,
            True,
            rb,
            {},
            gsn,
            1800.0,
            now_u,
            has_active_asks=True,
            ask_depth_usd=50.0,
        )
        from src.polymarket_research.execution_control_plane import compute_nav_proportional_scaling_envelope

        _env_scale = compute_nav_proportional_scaling_envelope(collat_u, rb)
        expected_zero_ask_clip = float(_env_scale["sll_zero_ask_max_clip_usd"])
        expected_active_clip = float(_env_scale["sll_active_ask_max_topup_usd"])
        self.assertAlmostEqual(b_fast_1, expected_zero_ask_clip, places=2)
        self.assertAlmostEqual(b_slow_1, expected_zero_ask_clip, places=2)
        self.assertAlmostEqual(b_active_1, expected_active_clip, places=2)

        # 2. Simulate filling sequential resting 0-ask BOND1 slots across uncorrelated games (18 full 13-sh slots + 19th 8-sh slot):
        px = 0.995
        shares_posted: list[int] = []
        for idx in range(1, 21):
            bud_i, _, _ = compute_sll_entry_budget(
                hv,
                "BOND1_UMA_RESOLUTION_CARRY",
                f"MKT_{idx}",
                collat_u,
                True,
                True,
                rb,
                {},
                gsn,
                2100.0,
                now_u,
            )
            sh_i = int(math.floor(bud_i / px))
            if sh_i < 5:
                break
            shares_posted.append(sh_i)
            hv.pending_entry_intents[f"INT_{idx}"] = {
                "live_maker_anchor_inflight": True,
                "inflight_key": f"BOND1_MKT_{idx}",
                "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                "market_id": f"MKT_{idx}",
                "shares": float(sh_i),
                "anchor_bid_px": px,
                "notional_usd": round(sh_i * px, 4),
                "expiry_ts": now_u + 2100.0,
                "ts": now_u - 10.0,
            }

        self.assertEqual(len(shares_posted), 19)
        self.assertTrue(all(sh == 13 for sh in shares_posted[:18]), f"Unexpected slot shares: {shares_posted}")
        self.assertGreaterEqual(shares_posted[18], 8)
        self.assertLessEqual(shares_posted[18], 9)

        # 3. MKR_LOCK1 sizes to $13.00 on 0-ask books, lifts to $32.00 on active-ask books, and S2 (12% cap = $31.65) remains untouched:
        hv_clean = copy.copy(hv)
        hv_clean.pending_entry_intents = {}
        mlk_bud_0ask, _, _ = compute_sll_entry_budget(
            hv_clean,
            "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
            "MKT_MLK",
            collat_u,
            True,
            True,
            rb,
            {},
            gsn,
            900.0,
            now_u,
        )
        mlk_bud_act, _, _ = compute_sll_entry_budget(
            hv_clean,
            "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
            "MKT_MLK",
            collat_u,
            True,
            True,
            rb,
            {},
            gsn,
            900.0,
            now_u,
            has_active_asks=True,
            ask_depth_usd=50.0,
        )
        self.assertAlmostEqual(mlk_bud_0ask, expected_zero_ask_clip, places=2)
        self.assertAlmostEqual(mlk_bud_act, expected_active_clip, places=2)
        s2_bud = compute_sll_and_carry_gatling_budget(
            hv_clean,
            80.0,
            collat_u,
            0.0,
            "SINGLE_LEG_MAKER_LOCK",
            "S2_RTDS_EXACT_TWAP_INTEGRATOR",
            False,
            rb,
            rem_tte_sec=25.0,
            now_ts=now_u,
            cap_usd=80.0,
        )
        self.assertAlmostEqual(s2_bud, round(collat_u * float(rb["s2_max_candle_nav_pct"]), 2), places=2)

    def test_sll_maker_bg_task_ceiling_allows_12_plus_concurrent_slots(self) -> None:
        GLOBAL_GOVERNANCE_MANAGER.maybe_reload(force=True)

        async def _run_bg_test() -> tuple[int, bool]:
            release_ev = asyncio.Event()

            class _FakeHarv:
                def _is_unlimited_slots_active(self) -> bool:
                    return True

                def _is_v5_unleashed_active(self) -> bool:
                    return True

                def _notify_maker_preempt_released(self) -> None:
                    pass

                async def maybe_execute_graduated_single_leg_maker_lock(self, cand: dict) -> dict:
                    await release_ev.wait()
                    return {"executed": True, "box_id": cand.get("box_id")}

            fh = _FakeHarv()
            spawned = 0
            for i in range(22):
                ok = spawn_live_maker_anchor_box_task_impl(
                    fh,
                    {
                        "box_id": f"B1_{i}",
                        "dedupe_key": f"DK_{i}",
                        "box_type": "SINGLE_LEG_MAKER_LOCK",
                        "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                        "leg_a_market_id": f"M_{i}",
                    },
                )
                if ok:
                    spawned += 1
            blocked_23rd = spawn_live_maker_anchor_box_task_impl(
                fh,
                {
                    "box_id": "B1_23",
                    "dedupe_key": "DK_23",
                    "box_type": "SINGLE_LEG_MAKER_LOCK",
                    "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                    "leg_a_market_id": "M_23",
                },
            )
            release_ev.set()
            await asyncio.gather(*list(fh._maker_anchor_bg_tasks))
            return spawned, blocked_23rd

        spawned_n, twenty_third_ok = asyncio.run(_run_bg_test())
        self.assertEqual(spawned_n, 22)
        self.assertFalse(twenty_third_ok)

    def test_bond1_max_resting_bid_0996_clamps_live_peg_and_hot_reload_preempts(self) -> None:
        GLOBAL_GOVERNANCE_MANAGER.maybe_reload(force=True)
        now_f = time.time()

        def _fake_grad(*_a, **_kw):
            return (
                {"BOND1_UMA_RESOLUTION_CARRY"},
                {"BOND1_UMA_RESOLUTION_CARRY": {"closed": 25, "wins": 25, "losses": 0, "win_rate_pct": 100.0, "realized_pnl_t1000_usd": 15.0}},
                False,
            )

        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            (tmp_p / "alpha124_shadow_state.json").write_text(
                json.dumps(
                    {
                        "by_sleeve": {
                            "D1_SAME_ORACLE_DOMINANCE_BOX": {"closed": 30, "wins": 30, "losses": 0, "win_rate_pct": 100.0, "realized_pnl_t1000_usd": 120.0},
                            "BOND1_UMA_RESOLUTION_CARRY": {"closed": 25, "wins": 25, "losses": 0, "win_rate_pct": 100.0, "realized_pnl_t1000_usd": 15.0},
                        }
                    }
                ),
                encoding="utf-8",
            )
            with (
                mock.patch("src.polymarket_research.polymarket_live_harvester.DATA_DIR", tmp_p),
                mock.patch("src.polymarket_research.polymarket_live_harvester.STATE_FILE", tmp_p / "st.json"),
            ):
                hv = PolymarketLiveHarvester(dry_run=True)
            hv.state_file = tmp_p / "st.json"
            hv.dry_run = False
            hv.executor.dry_run = False
            hv.executor.auth_mode = "AUTHENTICATED_L2"
            hv.executor.is_authenticated = True
            hv._startup_reconciled = True
            hv._is_d1_box_halted = lambda: False
            hv._global_halt_reasons = lambda: []
            hv._live_sleeve_graduation_stats = lambda _s: (12, 12, 0, 5.0)
            hv.holistic_v5_live_mode = True
            hv.enforce_bond1_smart_queue = True
            hv.enforce_gatling_sizing = True
            hv._last_known_collateral = 263.71
            hv.live_bankroll = 263.71
            hv._last_collateral_sync_ts = now_f
            hv.executor.get_collateral_balance = lambda: 263.71
            hv._resolve_fast_pre_token_balance_async = mock.AsyncMock(return_value=0.0)

            posted_orders: list[dict] = []

            def _fake_post_mkr(**kw):
                posted_orders.append(dict(kw))
                return {"success": False, "errorMsg": "TEST_STOP_AFTER_POST"}

            hv.executor.post_maker_entry_order = _fake_post_mkr

            # Case A: Upstream candidate requests 0.997 (max_box_cost_net=0.998), book top bid is 0.995 -> clamps & posts at $0.996!
            ws_ok = mock.MagicMock()
            ws_ok.get_book = mock.MagicMock(
                side_effect=lambda tid, max_age_sec=1.5: (
                    {"bids": [{"price": 0.995, "size": 50.0}], "asks": [{"price": 0.999, "size": 50.0}], "minimum_tick_size": "0.001"}
                    if tid == "tok_win_ok"
                    else {"bids": [{"price": 0.001, "size": 50.0}], "asks": [{"price": 0.005, "size": 50.0}]}
                )
            )
            hv._pos_market_ws = ws_ok
            cand_clamp = {
                "box_id": "B1_CLAMP",
                "dedupe_key": "DK_CLAMP",
                "box_type": "SINGLE_LEG_MAKER_LOCK",
                "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                "event_id": "ev_clamp",
                "asset": "SPORTS",
                "expiry_ts": now_f + 1800.0,
                "p_model": 1.0,
                "max_box_cost_net": 0.998,
                "anchor_bid_px": 0.997,
                "leg_a_token_id": "tok_win_ok",
                "leg_a_opp_token_id": "tok_opp_ok",
                "leg_a_market_id": "m_clamp",
                "leg_a_condition_id": "0x" + "1" * 64,
                "leg_a_fee_rate": 0.0,
                "leg_a_tick_size": 0.001,
                "volume_24h_usd": 5000.0,
                "ask_depth_usd": 50.0,
            }
            with (
                mock.patch("src.polymarket_research.polymarket_live_harvester.DATA_DIR", tmp_p),
                mock.patch("src.polymarket_research.polymarket_live_harvester.STATE_FILE", tmp_p / "st.json"),
            ):
                res_ok = asyncio.run(hv.maybe_execute_graduated_single_leg_maker_lock(cand_clamp))

            self.assertEqual(len(posted_orders), 1, f"Expected post, got {res_ok}")
            self.assertAlmostEqual(posted_orders[0]["price"], 0.996, places=4)
            self.assertAlmostEqual(posted_orders[0]["max_price_ceiling"], 0.996, places=4)
            sh_posted = int(round(posted_orders[0]["notional_usd"] / posted_orders[0]["price"]))
            self.assertEqual(sh_posted, 32)  # Active-ask book ($50 depth) tops up to $32.00 Mandate ceiling

            # Thin zero-ask book (`asks=[]`, `ask_depth_usd=0.0`, `volume_24h_usd=100.0 < 250.0`) still strictly caps at 13 shares!
            ws_zask = mock.MagicMock()
            ws_zask.get_book = mock.MagicMock(
                side_effect=lambda tid, max_age_sec=1.5: (
                    {"bids": [{"price": 0.995, "size": 50.0}], "asks": [], "minimum_tick_size": "0.001"}
                    if tid == "tok_win_ok"
                    else {"bids": [{"price": 0.001, "size": 50.0}], "asks": [{"price": 0.005, "size": 50.0}]}
                )
            )
            hv._pos_market_ws = ws_zask
            cand_zero_ask = dict(
                cand_clamp,
                box_id="B1_ZASK",
                dedupe_key="DK_ZASK",
                event_id="ev_zask",
                leg_a_market_id="m_zask",
                ask_depth_usd=0.0,
                volume_24h_usd=100.0,
            )
            with (
                mock.patch("src.polymarket_research.polymarket_live_harvester.DATA_DIR", tmp_p),
                mock.patch("src.polymarket_research.polymarket_live_harvester.STATE_FILE", tmp_p / "st.json"),
            ):
                asyncio.run(hv.maybe_execute_graduated_single_leg_maker_lock(cand_zero_ask))
            hv._pos_market_ws = ws_ok
            self.assertEqual(len(posted_orders), 2)
            self.assertEqual(int(round(posted_orders[1]["notional_usd"] / posted_orders[1]["price"])), 13)
            posted_orders.pop()

            # Case B: Book top bid is 0.997 -> rejected with BOND1_OUTBID_ABOVE_CAP:0.9970>0.9960!
            ws_high = mock.MagicMock()
            ws_high.get_book = mock.MagicMock(
                side_effect=lambda tid, max_age_sec=1.5: (
                    {"bids": [{"price": 0.997, "size": 80.0}], "asks": [{"price": 0.999, "size": 50.0}], "minimum_tick_size": "0.001"}
                    if tid == "tok_win_hi"
                    else {"bids": [{"price": 0.001, "size": 50.0}], "asks": [{"price": 0.004, "size": 50.0}]}
                )
            )
            hv._pos_market_ws = ws_high
            cand_hi = dict(
                cand_clamp,
                box_id="B1_HI",
                dedupe_key="DK_HI",
                event_id="ev_hi",
                leg_a_token_id="tok_win_hi",
                leg_a_opp_token_id="tok_opp_hi",
                leg_a_market_id="m_hi",
            )
            with (
                mock.patch("src.polymarket_research.polymarket_live_harvester.DATA_DIR", tmp_p),
                mock.patch("src.polymarket_research.polymarket_live_harvester.STATE_FILE", tmp_p / "st.json"),
            ):
                res_hi = asyncio.run(hv.maybe_execute_graduated_single_leg_maker_lock(cand_hi))
            self.assertFalse(res_hi["executed"])
            self.assertIn("BOND1_OUTBID_ABOVE_CAP:0.9970>0.9960", str(res_hi["reason"]))
            self.assertEqual(len(posted_orders), 1)

            # Case C: Hot-reload preempts resting $0.998 BOND1 intent while keeping $0.995 resting intent untouched!
            preempted_calls: list[tuple[str, set[str]]] = []
            hv._preempt_resting_maker_anchors = lambda reason="", market_ids=None: preempted_calls.append(
                (str(reason), set(market_ids or ()))
            )
            hv.pending_entry_intents = {
                "i_998": {
                    "live_maker_anchor_inflight": True,
                    "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                    "market_id": "M_OVER_998",
                    "anchor_bid_px": 0.998,
                },
                "i_995": {
                    "live_maker_anchor_inflight": True,
                    "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                    "market_id": "M_OK_995",
                    "anchor_bid_px": 0.995,
                },
            }
            GLOBAL_GOVERNANCE_MANAGER.request_sighup_reload()
            asyncio.run(hv._apply_governance_hot_reload(now_f))
            self.assertIn(("GOVERNANCE_CAP:BOND1_MAX_BID", {"M_OVER_998"}), preempted_calls)

    def test_ft_bridge_filters_occupied_markets_above_150_nav_and_caps_bid_at_0996(self) -> None:
        GLOBAL_GOVERNANCE_MANAGER.maybe_reload(force=True)
        now_v = 1_795_000_000.0
        adapter_hex = "0x65070be91477460d8a7aeeb94ef92fe056c2f2a7"
        qid_hex = "0x" + "c" * 64

        events = [
            {
                "id": "ev_occ_1",
                "slug": "nba-occupied-market",
                "title": "Celtics vs Knicks",
                "markets": [
                    {
                        "id": "8100001",
                        "question": "Will Celtics beat Knicks?",
                        "description": "Official NBA box score on nba.com.",
                        "resolutionSource": "https://www.nba.com",
                        "resolvedBy": adapter_hex,
                        "questionID": qid_hex,
                        "clobTokenIds": json.dumps(["t_occ_y", "t_occ_n"]),
                        "outcomes": '["Yes","No"]',
                        "active": True,
                        "closed": False,
                        "enableOrderBook": True,
                        "feesEnabled": False,
                        "umaResolutionStatus": "proposed",
                        "customLiveness": 3600,
                        "orderPriceMinTickSize": 0.001,
                    },
                    {
                        "id": "8100002",
                        "question": "Celtics vs Knicks O/U 220.5?",
                        "description": "Official NBA box score on nba.com.",
                        "resolutionSource": "https://www.nba.com",
                        "resolvedBy": adapter_hex,
                        "questionID": qid_hex,
                        "clobTokenIds": json.dumps(["t_sib_y", "t_sib_n"]),
                        "outcomes": '["Yes","No"]',
                        "active": True,
                        "closed": False,
                        "enableOrderBook": True,
                        "feesEnabled": False,
                        "umaResolutionStatus": "proposed",
                        "customLiveness": 1800,
                        "orderPriceMinTickSize": 0.001,
                    },
                ],
            },
            {
                "id": "ev_high_997",
                "slug": "eth-high-bid",
                "title": "ETH close above $3100 on Binance?",
                "markets": [
                    {
                        "id": "8100003",
                        "question": "Will ETH close above $3,100 on Binance?",
                        "description": "Resolves via https://www.binance.com/en/trade/ETH_USDT.",
                        "resolutionSource": "https://www.binance.com/en/trade/ETH_USDT",
                        "resolvedBy": adapter_hex,
                        "questionID": qid_hex,
                        "clobTokenIds": json.dumps(["t_hi_y", "t_hi_n"]),
                        "outcomes": '["Yes","No"]',
                        "active": True,
                        "closed": False,
                        "enableOrderBook": True,
                        "feesEnabled": False,
                        "umaResolutionStatus": "proposed",
                        "customLiveness": 1800,
                        "orderPriceMinTickSize": 0.001,
                    }
                ],
            },
        ]

        raw_books = {
            "t_occ_y": _raw_book("t_occ_y", "8100001", [(0.999, 50.0)], [(0.994, 50.0)]),
            "t_occ_n": _raw_book("t_occ_n", "8100001", [(0.006, 50.0)], [(0.001, 50.0)]),
            # Sibling market has top bid 0.996 ($60 queue <= $350): must JOIN 0.996 (NOT step to 0.997) with max_box_cost_net=0.996!
            "t_sib_y": _raw_book("t_sib_y", "8100002", [(0.999, 50.0)], [(0.996, 60.0)]),
            "t_sib_n": _raw_book("t_sib_n", "8100002", [(0.005, 50.0)], [(0.001, 50.0)]),
            # Market at 0.997 top bid (> 0.996 cap): must NOT emit!
            "t_hi_y": _raw_book("t_hi_y", "8100003", [(0.999, 50.0)], [(0.997, 40.0)]),
            "t_hi_n": _raw_book("t_hi_n", "8100003", [(0.004, 50.0)], [(0.001, 50.0)]),
        }
        books = {
            tid: InstrumentOrderBook.from_raw(tid, b, market_id=b["market"], tick_size=0.001, book_timestamp_sec=now_v)
            for tid, b in raw_books.items()
        }

        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            cand_jsonl = tmp_p / "d1_live_box_candidates.jsonl"
            st_path = tmp_p / "live_harvester_state.json"
            st_path.write_text(
                json.dumps(
                    {
                        "live_bankroll": 263.71,
                        "total_account_equity": 263.71,
                        "active_positions": {},
                        "pending_entry_intents": {
                            "INT_OCC": {
                                "market_id": "8100001",
                                "event_id": "ev_occ_1",
                                "shares": 19.0,
                                "anchor_bid_px": 0.994,
                                "reserved_usd": 18.886,
                                "live_maker_anchor_inflight": True,
                            }
                        },
                    }
                ),
                encoding="utf-8",
            )
            bridge = HarvesterCandidateBridge(
                candidates_jsonl_path=cand_jsonl,
                dedupe_state_path=tmp_p / "dedupe.json",
                live_harvester_state_path=st_path,
                min_velocity_bps_per_hr=7.5,
            )

            from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER as _ggm_ft

            with mock.patch.dict(
                _ggm_ft.snapshot["riskless_boxes"],
                {
                    "bond1_max_resting_bid_px": 0.996,
                    "bond1_fast_clinch_zerofee_max_bid_px": 0.996,
                    "bond1_postonly_maker_fast_clinch_max_bid_px": 0.996,
                },
            ):
                res = bridge.emit_verified_candidates(
                    [],
                    books,
                    events=events,
                    jit_book_fetcher=lambda tids: ({k: raw_books[k] for k in tids if k in raw_books}, {"fetch_timestamp_sec": now_v + 0.05}),
                    enable_passive_maker_bridge=True,
                    max_maker_locks_per_cycle=5,
                    fallback_reconciled_nav_usd=263.71,
                    now_ts=now_v,
                )
            self.assertEqual(res["maker_locks_emitted_this_cycle"], 1)
            emitted = {r["leg_a_market_id"]: r for r in (json.loads(ln) for ln in cand_jsonl.read_text(encoding="utf-8").splitlines())}
            # 8100001 skipped (already resting), 8100003 skipped (0.997 > 0.996 cap), 8100002 emitted @ 0.996!
            self.assertEqual(set(emitted.keys()), {"8100002"})
            self.assertAlmostEqual(emitted["8100002"]["leg_a_limit_price"], 0.996, places=4)
            self.assertAlmostEqual(emitted["8100002"]["max_box_cost_net"], 0.996, places=4)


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
