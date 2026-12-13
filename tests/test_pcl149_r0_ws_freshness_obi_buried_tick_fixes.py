"""Regression tests for PCL-149 deterministic R0 PLUMBING_0_PARAM fixes.

Verifies:
1. `_v8_fetch_live_book_with_age` measures true WS monotonic `rx_mono` staleness when wall-clock
   timestamps are absent, prefers strictly fresher `_v8_recent_rest_books` over quiet older WS
   snapshots, yields back to newer WS updates, and Phase-2 `R0_MAKER_ANCHOR_BOX` confirms quiet WS
   hedge-evaporation / buried triggers against live REST before pulling working `#1` FIFO quotes.
2. `r0_no_up_chase` blocks BOTH upward chase AND stale-book downward repost loops (`0.63->0.60->0.43`),
   and `load_r0_ws_top30_watchlist_impl` never seeds `mkt_ws` with >5s-stale shadow JSON snapshots.
3. `XM_PASSIVE` / `C1` maker boxes exempt crypto HFT `-0.35` OBI self-cancels & sub-$25 lottery-ask
   compression noise while active crypto `DOMINANCE_MAKER_ANCHOR` rejects negative OBI pre-post,
   and `execute_synthetic_maker_anchor_box` pre-quantizes `anc_bid_px` before share sizing so sub-cent
   orders never fail `MAKER_ENTRY_MIN_SHARES_REJECTED` (`3 < 5 shares at $0.0100`).
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
from typing import Any, Dict, List, Mapping, Optional
import unittest
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402

import src.polymarket_research.graduated_tournament_live_executor as gtle
import src.polymarket_research.polymarket_live_harvester as plh
from src.polymarket_research.polymarket_live_executor import PolymarketLiveExecutor
from src.polymarket_research.polymarket_ws_streams import (
    PolymarketClobMarketWsTracker,
    PolymarketUserWsCache,
)
from src.polymarket_research.riskless_protocol_v2_expansion import (
    _v8_fetch_live_book_with_age,
    load_r0_ws_top30_watchlist_impl,
)
from src.polymarket_research.synthetic_maker_quoter import evaluate_resting_synthetic_quote_tick


class _MockR0Exec:
    def __init__(self, books: Optional[Dict[str, Dict[str, Any]]] = None, *, live_auth: bool = True) -> None:
        self.books: Dict[str, Dict[str, Any]] = dict(books or {})
        self.book_calls: List[str] = []
        self.entry_posts: List[Dict[str, Any]] = []
        self.canceled: List[str] = []
        self.dry_run = False
        self.is_authenticated = live_auth
        self._post_idx = 0

    def get_market_book(self, token_id: str) -> Optional[Dict[str, Any]]:
        self.book_calls.append(str(token_id))
        bk = self.books.get(str(token_id))
        return dict(bk) if isinstance(bk, dict) else None

    def get_market_fee_params(self, _cid: str, _tok: str) -> tuple[float, float]:
        return (0.0, 1.0)

    def prewarm_token_market_cache(self, *args: Any, **kwargs: Any) -> None:
        return None

    def set_token_order_version(self, *args: Any, **kwargs: Any) -> None:
        return None

    def get_collateral_balance(self) -> float:
        return 120.0

    def get_order_status(self, oid: str) -> Dict[str, Any]:
        return {"id": oid, "status": "LIVE", "size_matched": "0"}

    def cancel_order(self, oid: str) -> Dict[str, Any]:
        self.canceled.append(str(oid))
        return {"success": True, "canceled": [str(oid)], "outcome": "CANCELED", "is_canceled": True, "matched_shares": 0.0}

    def post_maker_entry_order(self, **kwargs: Any) -> Dict[str, Any]:
        self._post_idx += 1
        self.entry_posts.append(dict(kwargs))
        px = float(kwargs.get("price") or 0.5)
        notional = float(kwargs.get("notional_usd") or 0.0)
        sh = round(notional / max(px, 1e-6), 4)
        return {"success": True, "orderID": f"OID_P149_{self._post_idx}", "price": px, "shares": sh}


def _make_grad_harvester(ex: Any, *, ws: Any = None, bankroll: float = 125.0) -> SimpleNamespace:
    return SimpleNamespace(
        executor=ex,
        _pos_market_ws=ws,
        dry_run=False,
        live_bankroll=bankroll,
        total_account_equity=bankroll,
        max_exposure=bankroll,
        active_positions={},
        closed_positions=[],
        pending_entry_intents={},
        _grad_tourn_active_quotes={},
        _grad_tourn_active_positions={},
        _grad_tourn_seen_signals={},
        _grad_tourn_buried_backoff={},
        _grad_tourn_oracle_backoff={},
        _grad_tourn_tp_backoff={},
        _riskless_boxes_cfg={
            "single_leg_post_clinch_only_mode": False,
            "enable_barbell_graduated_live": True,
            "barbell_graduated_tracks": ["R0_39_NEGRISK_FAVORITE_PAIR_MAKER_CONVERT"],
            "graduated_wave1_allowed_barbell_tracks": ["R0_39_NEGRISK_FAVORITE_PAIR_MAKER_CONVERT"],
            "wave2_deferred_barbell_tracks": [],
            "maker_ws_book_max_age_sec": 5.0,
        },
        risk_config={
            **plh.RISK_CONFIG,
            "directional_riskless_only_mode": True,
            "enable_barbell_graduated_live": True,
            "enable_r0_shadow_to_live_bridge": True,
            "barbell_graduated_tracks": ["R0_39_NEGRISK_FAVORITE_PAIR_MAKER_CONVERT"],
            "maker_ws_book_max_age_sec": 5.0,
        },
        save_state=lambda: None,
    )


class TestPCL149R0WsFreshnessObiBuriedTick(unittest.TestCase):
    def test_01_v8_fetch_measures_rx_mono_cache_beats_stale_ws_and_phase2_confirms_rest(self) -> None:
        tok_a = "1001" * 5
        tok_b = "1002" * 5
        now_f = 1_800_500_000.0
        mono_now = time.monotonic()

        ws = PolymarketClobMarketWsTracker()
        ws.set_desired_tokens([tok_a, tok_b])
        ws._ws_connected = True
        ws._connected_since_mono = mono_now - 30.0
        ws._last_ws_rx_mono = mono_now - 0.5
        # Inject an 8s-old quiet WS snapshot on tok_b with 0 ask depth (stale empty ask)
        with patch("src.polymarket_research.polymarket_ws_streams.time.monotonic", return_value=mono_now - 8.0):
            ws.process_ws_payload(
                json.dumps([
                    {
                        "asset_id": tok_b,
                        "bids": [{"price": "0.18", "size": "50"}],
                        "asks": [],
                    }
                ])
            )

        ex = _MockR0Exec(
            books={
                tok_a: {"bids": [{"price": "0.62", "size": "50"}], "asks": [{"price": "0.66", "size": "50"}]},
                tok_b: {"bids": [{"price": "0.18", "size": "50"}], "asks": [{"price": "0.21", "size": "148"}]},
            }
        )
        hv = _make_grad_harvester(ex, ws=ws)

        # (a) _v8_fetch_live_book_with_age MUST see age >= 7.5s via rx_mono (not 0.0s!) and fall back to REST!
        bk_b, age_b = _v8_fetch_live_book_with_age(hv, tok_b, now_ts=now_f, max_ws_age_sec=5.0, allow_rest_fallback=True)
        self.assertIsNotNone(bk_b)
        self.assertLess(age_b, 1.0)
        self.assertEqual(len(bk_b["asks"]), 1)
        self.assertEqual(ex.book_calls, [tok_b])

        # (b) Use tok_c where WS snapshot is 3.5s old (<=5s max_ws_age): Entry _resolve_prefer_live_r0_book
        # fetches fresh REST & caches `_v8_recent_rest_books`; 0.3s later Phase 2 sees 148sh from REST cache with 0 extra HTTP!
        tok_c = "1003" * 5
        ws.set_desired_tokens([tok_a, tok_b, tok_c])
        ex.books[tok_c] = {"bids": [{"price": "0.18", "size": "50"}], "asks": [{"price": "0.21", "size": "148"}]}
        mono_2 = time.monotonic()
        with patch("src.polymarket_research.polymarket_ws_streams.time.monotonic", return_value=mono_2 - 3.5):
            ws.process_ws_payload(
                json.dumps([{"asset_id": tok_c, "bids": [{"price": "0.18", "size": "50"}], "asks": []}])
            )
        hv._v8_recent_rest_books.clear()
        ex.book_calls.clear()

        _, st_entry = gtle._resolve_prefer_live_r0_book(
            hv,
            ex,
            tok_c,
            lambda _t, _ov=None: (None, True),
            None,
            now_f=now_f,
            require_fresh_rest=True,
        )
        self.assertFalse(st_entry)
        self.assertEqual(ex.book_calls, [tok_c])
        bk_p2, _ = _v8_fetch_live_book_with_age(hv, tok_c, now_ts=now_f + 0.3, max_ws_age_sec=5.0, allow_rest_fallback=True)
        self.assertEqual(len(bk_p2["asks"]), 1)
        self.assertEqual(ex.book_calls, [tok_c], "0.3s later Phase 2 must reuse fresh REST cache without burning extra HTTP")

        # (c) Once WS receives a genuinely newer live tick (ws_rx_mono > rest_mono), WS regains priority!
        with patch("src.polymarket_research.polymarket_ws_streams.time.monotonic", return_value=time.monotonic() + 0.05):
            ws.process_ws_payload(
                json.dumps([{"asset_id": tok_c, "bids": [{"price": "0.19", "size": "50"}], "asks": [{"price": "0.20", "size": "99"}]}])
            )
        bk_ws_new, _ = _v8_fetch_live_book_with_age(hv, tok_c, now_ts=now_f + 0.35, max_ws_age_sec=5.0, allow_rest_fallback=True)
        self.assertEqual(bk_ws_new["asks"][0]["size"], "99.0000")

        # (d) Phase-2 quiet-WS confirm on fresh token tok_d: expired REST cache + 3.0s-old WS snapshot showing 0 asks
        # must confirm against live REST before canceling working R0_MAKER_ANCHOR_BOX quote `OID_7611431`!
        tok_d = "1004" * 5
        ws.set_desired_tokens([tok_a, tok_b, tok_c, tok_d])
        ex.books[tok_d] = {"bids": [{"price": "0.18", "size": "50"}], "asks": [{"price": "0.21", "size": "148"}]}
        mono_3 = time.monotonic()
        with patch("src.polymarket_research.polymarket_ws_streams.time.monotonic", return_value=mono_3 - 3.0):
            ws.process_ws_payload(
                json.dumps([
                    {"asset_id": tok_a, "bids": [{"price": "0.62", "size": "50"}], "asks": [{"price": "0.66", "size": "50"}]},
                    {"asset_id": tok_d, "bids": [{"price": "0.18", "size": "50"}], "asks": []},
                ])
            )
        hv._v8_recent_rest_books.clear()
        ex.book_calls.clear()
        hv._grad_tourn_active_quotes["7611431"] = {
            "order_id": "OID_7611431",
            "market_id": "7611431",
            "source": "BARBELL",
            "track_id": "R0_39_NEGRISK_FAVORITE_PAIR_MAKER_CONVERT",
            "live_sleeve": "BARBELL_R0_39_NR_FAV_MAKER_CONV",
            "side": "NO",
            "token_id": tok_a,
            "neg_risk": True,
            "limit_px": 0.63,
            "shares": 14.0,
            "notional_usd": 8.82,
            "reserved_usd": 11.76,
            "r0_execution_mode": "R0_MAKER_ANCHOR_BOX",
            "max_box_cost_net": 0.990,
            "hedge_token_id": tok_d,
            "hedge_leg": {"token_id": tok_d, "fee_rate": 0.0},
            "quoted_ts": now_f - 0.3,
            "quote_ttl_sec": 300.0,
            "end_ts": now_f + 36000.0,
        }
        res_p2 = gtle.step_v14_graduated_tournament_orchestrator(
            hv, now_ts=now_f + 1.0, signals_override=[], meta_fetcher=lambda _m: None
        )
        self.assertEqual(ex.canceled, [], f"False quiet-WS R0_HEDGE_DEPTH_EVAPORATED cancel must not fire: {res_p2}")
        self.assertIn("7611431", hv._grad_tourn_active_quotes)
        self.assertIn(tok_d, ex.book_calls)

    def test_02_r0_no_up_chase_blocks_downward_loop_and_stale_watchlist_seed_skipped(self) -> None:
        now_f = 1_800_501_000.0
        # Phase 2 BURIED_2TICKS cancel at 0.63 arms r0_no_up_chase; next cycles send 0.64 (up) AND 0.60/0.43 (down):
        # BOTH upward chase AND downward stale-book repost churn must be blocked!
        ex = _MockR0Exec(
            books={
                "TOK_7717560_A": {
                    "bids": [{"price": "0.65", "size": "25"}, {"price": "0.63", "size": "30"}],
                    "asks": [{"price": "0.70", "size": "30"}],
                },
                "TOK_7717560_B": {
                    "bids": [{"price": "0.30", "size": "40"}],
                    "asks": [{"price": "0.33", "size": "40"}],
                },
            }
        )
        hv = _make_grad_harvester(ex)
        hv._grad_tourn_active_quotes["7717560"] = {
            "order_id": "OID_7717560",
            "market_id": "7717560",
            "source": "BARBELL",
            "track_id": "R0_39_NEGRISK_FAVORITE_PAIR_MAKER_CONVERT",
            "live_sleeve": "BARBELL_R0_39_NR_FAV_MAKER_CONV",
            "side": "NO",
            "token_id": "TOK_7717560_A",
            "neg_risk": True,
            "limit_px": 0.63,
            "shares": 14.0,
            "notional_usd": 8.82,
            "reserved_usd": 13.44,
            "r0_execution_mode": "R0_MAKER_ANCHOR_BOX",
            "max_box_cost_net": 0.990,
            "hedge_token_id": "TOK_7717560_B",
            "hedge_leg": {"token_id": "TOK_7717560_B", "fee_rate": 0.0},
            "quoted_ts": now_f - 0.5,
            "quote_ttl_sec": 300.0,
            "end_ts": now_f + 36000.0,
        }
        sig_base = {
            "signal_id": "WSR0_R0_39_M7717560_1",
            "source": "BARBELL",
            "track_id": "R0_39_NEGRISK_FAVORITE_PAIR_MAKER_CONVERT",
            "r0_execution_mode": "R0_MAKER_ANCHOR_BOX",
            "execution_mode": "R0_MAKER_ANCHOR_BOX",
            "market_id": "7717560",
            "event_id": "1539001",
            "limit_px": 0.64,
            "max_box_cost_net": 0.990,
            "shares": 10.0,
            "volume24hr": 1000.0,
            "suggested_notional_usd": 10.0,
            "end_ts": now_f + 36000.0,
            "emitted_ts": now_f - 1.0,
            "legs": [
                {"market_id": "7717560", "token_id": "TOK_7717560_A", "side": "NO", "neg_risk": True, "limit_px": 0.64, "fee_rate": 0.0},
                {"market_id": "7717561", "token_id": "TOK_7717560_B", "side": "NO", "neg_risk": True, "fee_rate": 0.0},
            ],
        }
        gtle.step_v14_graduated_tournament_orchestrator(hv, now_ts=now_f, signals_override=[sig_base], meta_fetcher=lambda _m: None)
        self.assertIn("OID_7717560", ex.canceled)
        self.assertEqual(ex.entry_posts, [])

        # Book drops to 0.59 / 0.43 seconds later while 120s buried cooldown is still active
        for idx, try_px in enumerate((0.60, 0.43), start=2):
            ex.books["TOK_7717560_A"] = {
                "bids": [{"price": str(try_px), "size": "25"}],
                "asks": [{"price": "0.65", "size": "25"}],
            }
            sig_dn = dict(sig_base)
            sig_dn["signal_id"] = f"WSR0_R0_39_M7717560_{idx}"
            sig_dn["limit_px"] = try_px
            sig_dn["emitted_ts"] = now_f + float(idx)
            sig_dn["legs"] = [
                {"market_id": "7717560", "token_id": "TOK_7717560_A", "side": "NO", "neg_risk": True, "limit_px": try_px, "fee_rate": 0.0},
                {"market_id": "7717561", "token_id": "TOK_7717560_B", "side": "NO", "neg_risk": True, "fee_rate": 0.0},
            ]
            gtle.step_v14_graduated_tournament_orchestrator(
                hv, now_ts=now_f + float(idx), signals_override=[sig_dn], meta_fetcher=lambda _m: None
            )
            self.assertEqual(ex.entry_posts, [], f"Downward buried repost at {try_px} must be blocked during cooldown")

        # Stale shadow watchlist (`updated_ts` 25s old) must NOT poison mkt_ws.seed_book
        with tempfile.TemporaryDirectory() as td:
            wl_p = Path(td) / "r0_ws_top30_watchlist.json"
            ws_real = PolymarketClobMarketWsTracker()
            harv_wl = SimpleNamespace(
                executor=_MockR0Exec(),
                _pos_market_ws=ws_real,
                _r0_ws_watchlist_cache=None,
                _data_dir=Path(td),
                _riskless_boxes_cfg={
                    "single_leg_post_clinch_only_mode": False,
                    "enable_barbell_graduated_live": True,
                    "barbell_graduated_tracks": ["R0_44_HEDGED_LP_REWARD_COMPLETE_SET_SHIELD"],
                    "graduated_wave1_allowed_barbell_tracks": ["R0_44_HEDGED_LP_REWARD_COMPLETE_SET_SHIELD"],
                },
            )
            payload_base = {
                "schema_version": "r0_ws_top30_watchlist_v1",
                "slates": [
                    {
                        "slate_id": "R044:TEST",
                        "kind": "R0_44_PAIR",
                        "markets": [
                            {"id": "101", "conditionId": "0x" + "1" * 64, "clobTokenIds": ["ty1", "tn1"], "outcomes": ["Yes", "No"]},
                            {"id": "102", "conditionId": "0x" + "2" * 64, "clobTokenIds": ["ty2", "tn2"], "outcomes": ["Yes", "No"]},
                        ],
                    }
                ],
                "seed_books": {"ty1": {"bids": [{"price": "0.50", "size": "20"}], "asks": [{"price": "0.52", "size": "20"}]}},
            }
            wl_p.write_text(json.dumps({**payload_base, "updated_ts": now_f - 25.0}), encoding="utf-8")
            load_r0_ws_top30_watchlist_impl(harv_wl, now_ts=now_f)
            self.assertIsNone(ws_real.get_book("ty1", max_age_sec=2.0), "25s-stale watchlist seed must not stamp live mkt_ws")
            self.assertIn("ty1", harv_wl._r0_ws_seed_books)

            harv_wl._r0_ws_watchlist_cache = None
            wl_p.write_text(json.dumps({**payload_base, "updated_ts": now_f - 1.0}), encoding="utf-8")
            load_r0_ws_top30_watchlist_impl(harv_wl, now_ts=now_f)
            self.assertIsNotNone(ws_real.get_book("ty1", max_age_sec=2.0), "Fresh 1s watchlist seed SHOULD hydrate mkt_ws")


class TestPCL149SyntheticMakerObiAndSubcentAsync(unittest.IsolatedAsyncioTestCase):
    def test_03a_synthetic_quoter_xm_passive_obi_and_sub25_compression_guard(self) -> None:
        # Low-price NBA/TSLA book with -0.85 OBI and $0.08 ask compression wall (`20 sh @ $0.004`)
        bk_anc_wing = {"bids": [{"price": "0.002", "size": "5"}], "asks": [{"price": "0.004", "size": "60"}]}
        bk_hdg_ok = {"bids": [{"price": "0.960", "size": "100"}], "asks": [{"price": "0.975", "size": "100"}]}
        ev_hold = evaluate_resting_synthetic_quote_tick(
            posted_bid_px=0.002,
            posted_shares=10.0,
            anchor_book=bk_anc_wing,
            hedge_book=bk_hdg_ok,
            max_entry_box_cost_net=0.990,
            max_keep_box_cost_net=0.991,
            min_keep_depth_mult=3.0,
            min_keep_obi=-1.01,
            min_ask_compression_notional_usd=25.0,
        )
        self.assertEqual(ev_hold["action"], "HOLD", f"Expected HOLD for sub-$25 XM wing OBI/ask noise, got {ev_hold}")

        # Material >= $25 collapsing ask wall MUST still trigger ASK_COMPRESSION_SWEEP_IMMINENT
        bk_anc_heavy_wall = {"bids": [{"price": "0.002", "size": "5"}], "asks": [{"price": "0.003", "size": "10000"}]}
        ev_comp = evaluate_resting_synthetic_quote_tick(
            posted_bid_px=0.002,
            posted_shares=10.0,
            anchor_book=bk_anc_heavy_wall,
            hedge_book=bk_hdg_ok,
            max_entry_box_cost_net=0.990,
            max_keep_box_cost_net=0.991,
            min_keep_depth_mult=3.0,
            min_keep_obi=-1.01,
            min_ask_compression_notional_usd=25.0,
        )
        self.assertEqual(ev_comp["action"], "CANCEL_ADVERSE")
        self.assertEqual(ev_comp["reason"], "ASK_COMPRESSION_SWEEP_IMMINENT")

        # Default crypto HFT settings MUST still trigger ANCHOR_OBI_SWEEP
        ev_def = evaluate_resting_synthetic_quote_tick(
            posted_bid_px=0.002,
            posted_shares=10.0,
            anchor_book=bk_anc_wing,
            hedge_book=bk_hdg_ok,
            max_entry_box_cost_net=0.990,
            max_keep_box_cost_net=0.991,
        )
        self.assertEqual(ev_def["action"], "CANCEL_ADVERSE")
        self.assertIn("ANCHOR_OBI_SWEEP", ev_def["reason"])

        # Explicit 0.01 tick on <=0.04 anchor_book must NOT falsely step up by 0.001 into REPEG_FIFO1 loop!
        bk_anc_01_outbid = {
            "bids": [{"price": "0.02", "size": "20"}, {"price": "0.01", "size": "20"}],
            "asks": [{"price": "0.04", "size": "40"}],
            "minimum_tick_size": "0.01",
        }
        ev_rp_tk = evaluate_resting_synthetic_quote_tick(
            posted_bid_px=0.01,
            posted_shares=10.0,
            anchor_book=bk_anc_01_outbid,
            hedge_book=bk_hdg_ok,
            max_entry_box_cost_net=0.990,
            max_keep_box_cost_net=0.992,
            min_keep_obi=-1.01,
            advance_since_mono=100.0,
            now_mono=101.0,
            advance_debounce_sec=0.5,
        )
        if ev_rp_tk["action"] == "REPEG_FIFO1":
            self.assertAlmostEqual(float(ev_rp_tk["repeg_bid_px"]), 0.03, places=4)

    async def test_03b_live_maker_anchor_subcent_tick_quantize_and_obi_prepost_gate(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            with patch.dict("os.environ", {"POLYMARKET_RESERVATIONS_PATH": str(tmp / "reservations.json")}), patch.object(
                plh, "STATE_FILE", tmp / "state.json"
            ):
                hv = plh.PolymarketLiveHarvester(dry_run=True)
            ex = PolymarketLiveExecutor(dry_run=True)
            ex.reservation_records = {}
            ex.dry_run = False
            ex.is_authenticated = True
            hv.executor = ex
            hv.dry_run = False
            hv._startup_reconciled = True
            hv.risk_halt = False
            hv.global_halt_reasons = []
            hv.live_bankroll = 100.0
            hv._last_known_collateral = 100.0
            hv.max_exposure = 80.0
            hv.active_positions = {}
            hv.pending_entry_intents = {}
            hv.closed_positions = []
            hv._last_global_halt_reason = ""
            hv.get_usd_reference_spot_price = lambda _a: 100.0
            hv._global_halt_reasons = lambda: []
            hv._live_sleeve_graduation_stats = lambda _s: (0, 0, 0, 0.0)
            hv._wallet_token_balance = lambda _t: 0.0
            hv._risk_bearing_positions = lambda: []

            st_dir = tmp / "polymarket"
            st_dir.mkdir(parents=True, exist_ok=True)
            (st_dir / "alpha124_shadow_state.json").write_text(
                json.dumps(
                    {
                        "by_sleeve": {
                            "ZF_INTRADAY_MAKER_BOX": {"closed": 10, "win_rate_pct": 100.0, "realized_pnl_t1000_usd": 10.0, "legging_adjusted_pnl_t1000_usd": 10.0},
                            "SP1_NBA_ZERO_FEE_BOX": {"closed": 10, "win_rate_pct": 100.0, "realized_pnl_t1000_usd": 10.0, "legging_adjusted_pnl_t1000_usd": 10.0},
                        }
                    }
                ),
                encoding="utf-8",
            )
            hv.risk_config = {
                **plh.RISK_CONFIG,
                "enable_live_maker_anchor_boxes": True,
                "max_concurrent_d1_boxes": 4,
                "max_total_portfolio_slots": 4,
                "xm_passive_maker_max_clip_usd": 5.0,
            }

            post_calls: List[Dict[str, Any]] = []

            def _post_sim(**kw: Any) -> Dict[str, Any]:
                post_calls.append(dict(kw))
                qpx = ex.quantize_order_price(float(kw["price"]), str(kw["token_id"]))
                sh = int(float(kw["notional_usd"]) / qpx + 1e-9)
                if sh < 5:
                    return {"success": False, "orderID": None, "error": f"MAKER_ENTRY_MIN_SHARES_REJECTED ({sh} < 5 shares at ${qpx:.4f})"}
                return {"success": True, "orderID": "0xsp1", "price": qpx, "shares": float(sh)}

            # Case 1: Active non-XM ZERO_FEE_MAKER_ANCHOR with -0.70 L1 OBI rejects PREPOST_ANCHOR_OBI_SWEEP cleanly!
            def _book_active_obi(tok: str) -> Dict[str, Any]:
                if tok == "t_act_a":
                    return {"bids": [{"price": "0.48", "size": "15"}], "asks": [{"price": "0.52", "size": "85"}], "minimum_tick_size": "0.01"}
                return {"bids": [{"price": "0.47", "size": "50"}], "asks": [{"price": "0.49", "size": "80"}], "minimum_tick_size": "0.01"}

            cand_act = {
                "box_id": "ACT_OBI_PRE",
                "box_type": "ZERO_FEE_MAKER_ANCHOR",
                "sleeve_source": "ZF_INTRADAY_MAKER_BOX",
                "asset": "BTC",
                "dedupe_key": "ACT_OBI_1",
                "leg_a_market_id": "ma1",
                "leg_b_market_id": "mb1",
                "leg_a_token_id": "t_act_a",
                "leg_b_token_id": "t_act_b",
                "leg_a_fee_rate": 0.0,
                "leg_b_fee_rate": 0.0,
                "anchor_is_a": True,
                "anchor_bid_px": 0.48,
                "hedge_limit_px": 0.49,
                "expiry_ts": time.time() + 1800.0,
                "ts_unix": time.time(),
            }
            with patch.object(plh, "DATA_DIR", st_dir), patch.object(
                ex, "get_collateral_balance", return_value=100.0
            ), patch.object(ex, "get_market_book", side_effect=_book_active_obi), patch.object(
                ex, "post_maker_entry_order", side_effect=_post_sim
            ):
                res_act = await hv.maybe_execute_graduated_maker_anchor_box(cand_act)
            self.assertFalse(res_act["executed"])
            self.assertIn("PREPOST_ANCHOR_OBI_SWEEP", res_act["reason"])
            self.assertEqual(post_calls, [])

            # Case 2: SP1_NBA sub-cent anchor_bid_px=0.006 on 0.01-tick market must pre-quantize to 0.01
            # BEFORE sizing anc_notional (`floor(notional / 0.01) >= 5`), avoiding 3 < 5 shares reject!
            uws = PolymarketUserWsCache("k", "s", "p")
            with uws._lock:
                uws._connected = True
                uws._connected_since_mono = time.monotonic() - 5.0
                uws._last_rx_mono = time.monotonic()
                uws._seeded_since_connect = True
            def _book_sp1_subcent(tok: str) -> Dict[str, Any]:
                if tok == "t_sp1_a":
                    return {"bids": [{"price": "0.005", "size": "5"}], "asks": [{"price": "0.02", "size": "60"}], "minimum_tick_size": "0.01"}
                return {"bids": [{"price": "0.95", "size": "50"}], "asks": [{"price": "0.975", "size": "60"}], "minimum_tick_size": "0.01"}

            ws = PolymarketClobMarketWsTracker()
            ws.seed_book("t_sp1_a", _book_sp1_subcent("t_sp1_a"))
            ws.seed_book("t_sp1_b", _book_sp1_subcent("t_sp1_b"))
            ex._user_ws_cache = uws
            ex.client = SimpleNamespace(cancel_orders=lambda oids: {"canceled": list(oids)}, get_order=lambda oid: {"status": "CANCELED", "size_matched": "0", "original_size": "5"})
            hv._pos_market_ws = ws
            uws.seed_open_orders([{"id": "0xsp1", "status": "LIVE", "original_size": "5", "size_matched": "0"}])

            cand_sp1 = {
                "box_id": "SP1_SUBCENT_1",
                "box_type": "ZERO_FEE_MAKER_ANCHOR",
                "regime": "ZF_SP1_NBA",
                "sleeve_source": "SP1_NBA_ZERO_FEE_BOX",
                "asset": "NBA",
                "dedupe_key": "SP1_SC_1",
                "leg_a_market_id": "ma2",
                "leg_b_market_id": "mb2",
                "leg_a_token_id": "t_sp1_a",
                "leg_b_token_id": "t_sp1_b",
                "leg_a_fee_rate": 0.0,
                "leg_b_fee_rate": 0.0,
                "anchor_is_a": True,
                "anchor_bid_px": 0.006,
                "hedge_limit_px": 0.975,
                "expiry_ts": time.time() + 1800.0,
                "ts_unix": time.time(),
            }

            t_sp1_0 = time.perf_counter()
            def _ws_cancel_after_post() -> None:
                # Hold >=140ms under -0.85 OBI (proving no 5ms-54ms self-cancel loop!), then preempt cleanly
                time.sleep(0.14)
                ev_m = getattr(hv, "_maker_anchor_preempt_events", {}).get("SP1_SC_1")
                if ev_m is not None:
                    ev_m.set()
                uws.process_ws_payload({"event_type": "order", "type": "CANCELLATION", "id": "0xsp1", "original_size": "5", "size_matched": "0"})

            with patch.object(plh, "DATA_DIR", st_dir), patch.object(
                ex, "get_collateral_balance", return_value=100.0
            ), patch.object(ex, "get_market_book", side_effect=_book_sp1_subcent), patch.object(
                ex, "post_maker_entry_order", side_effect=_post_sim
            ):
                th = threading.Thread(target=_ws_cancel_after_post, daemon=True)
                th.start()
                res_sp1 = await hv.maybe_execute_graduated_maker_anchor_box(cand_sp1)
                elapsed_ms = (time.perf_counter() - t_sp1_0) * 1000.0
                th.join(timeout=0.5)

            self.assertEqual(len(post_calls), 1, f"Expected quantized subcent order posted, got {res_sp1}")
            self.assertAlmostEqual(float(post_calls[0]["price"]), 0.01, places=4)
            self.assertGreaterEqual(int(float(post_calls[0]["notional_usd"]) / 0.01 + 1e-9), 5)
            self.assertGreaterEqual(elapsed_ms, 120.0, "SP1_NBA must NOT self-cancel at 5ms-54ms over negative OBI")
            self.assertEqual(res_sp1["reason"], "MAKER_ANCHOR_EXPIRED_UNFILLED")

            # Case 3: IEEE-754 0.003 floor safety & unprewarmed 0.987 boundary tick preservation
            ex._tick_size_cache.pop("t_unprewarmed_a", None)
            cand_unpre = {
                "box_id": "UNPRE_BOUND_1",
                "box_type": "ZERO_FEE_MAKER_ANCHOR",
                "sleeve_source": "ZF_INTRADAY_MAKER_BOX",
                "asset": "BTC",
                "dedupe_key": "UNPRE_1",
                "leg_a_market_id": "ma3",
                "leg_b_market_id": "mb3",
                "leg_a_token_id": "t_unprewarmed_a",
                "leg_b_token_id": "t_unprewarmed_b",
                "leg_a_fee_rate": 0.0,
                "leg_b_fee_rate": 0.0,
                "anchor_is_a": True,
                "anchor_bid_px": 0.987,
                "hedge_limit_px": 0.002,
                "expiry_ts": time.time() + 1800.0,
                "ts_unix": time.time(),
            }
            def _bk_unpre(tok: str) -> Dict[str, Any]:
                if tok == "t_unprewarmed_a":
                    return {"bids": [{"price": "0.985", "size": "30"}], "asks": [{"price": "0.987", "size": "30"}]}
                return {"bids": [{"price": "0.001", "size": "50"}], "asks": [{"price": "0.002", "size": "50"}]}
            with patch.object(plh, "DATA_DIR", st_dir), patch.object(
                ex, "get_collateral_balance", return_value=100.0
            ), patch.object(ex, "get_market_book", side_effect=_bk_unpre):
                res_unpre = await hv.maybe_execute_graduated_maker_anchor_box(cand_unpre)
            self.assertEqual(res_unpre["reason"], "FRESH_BOOK_CROSS_OR_EMPTY")


if __name__ == "__main__":
    unittest.main()
