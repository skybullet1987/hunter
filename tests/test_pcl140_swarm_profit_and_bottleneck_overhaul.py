#!/usr/bin/env python3
"""
PCL-140 Swarm Profit & Bottleneck Overhaul — Adversarial Regression Suite:
  (a) `R0_44_HEDGED_LP_REWARD_COMPLETE_SET_SHIELD` `35%` NAV candidate budget unlocking
      `min_size = 20..35` pools at `$135` NAV (`min_size = 50` at `$145+`), active Gamma
      reward market 120-ID / 3-batch open-pool scanning, `fetch_sampling_reward_pools`
      4-page cursor pagination, `_slim_gamma_event` `64`-market `negRisk` preservation,
      and `R0_02` + `R0_16` promotion.
  (b) `R0_26` / `R0_MAKER_ANCHOR_BOX` `300s` default TTL + in-place `MAKER_QUOTE_TTL_RENEWED`
      when hedge depth & net box cost hold + `+1` tick FIFO #1 step-in / L1 wall skip +
      fee-asymmetric midrange maker orientation + `R0_42` free-tail `YES` ask tracking in
      `collect_all_tracked_order_ids()` (orphan-sweep shielded + 100% freeroll `pUSD` fill).
  (c) `T4B` `5`-share floor bump on `$0.69–$0.80` `0%`-fee maker rungs + `5.0d` convex TTE
      (`barbell_t4b_maker_max_tte_days` / `barbell_dn_smile_max_tte_days`) + `T13A`
      delta-neutral routing + `T12C`/`T10A`/`T10B`/`T10C` sharp contradiction veto +
      immediate Phase-1 state flush eliminating the `540ms` `PAAAccountant` stale-state window.
  (d) `SP3_SPORTS_CORRIDOR_DOMINANCE_BOX` pre-game & `D1_SAME_ORACLE_DOMINANCE_BOX` (`XRP`/`HYPE`)
      standing R0 graduation pass (while `SP3_NFL_EXACT_MARGIN_AND_KEY_NUMBER_MIDDLE` and in-play
      `SP3` stay strictly blocked!), `D1` `direct=None` `pre_split_held=False` fast fail before
      `SPLIT_POSITION_FAILED`, `$0.9990` `CONGESTED_0999_WALL` `<=20s` fast release & pre-entry
      skip, and `holistic_strategy_governance` `[0.005, 0.35]` R0 hot-reload acceptance.
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: F401, E402

import scripts.barbell_shadow_arena as bsa  # noqa: E402
from src.directional_alpha.barbell_shadow_strategies import L2BookSnapshot  # noqa: E402
from src.polymarket_research.execution_control_plane import (  # noqa: E402
    collect_all_tracked_order_ids,
)
from src.polymarket_research.graduated_tournament_live_executor import (  # noqa: E402
    BARBELL_TRACK_TO_LIVE_SLEEVE,
    _check_institutional_oracle_disagreement_veto,
    step_v14_graduated_tournament_orchestrator,
)
from src.polymarket_research.holistic_strategy_governance import (  # noqa: E402
    DEFAULT_HOLISTIC_CONFIG,
    HotReloadConfigManager,
    _deep_merge_validated,
)
from src.polymarket_research.r0_shadow_tournament_models import (  # noqa: E402
    PROMOTED_LIQUID_R0_TRACK_SET,
    evaluate_r0_42_negrisk_favorite_triple_and_tail_convert,
    evaluate_r0_44_hedged_lp_reward_complete_set_shield,
    evaluate_r0_multi_leg_box,
)
from src.polymarket_research.riskless_protocol_v2_expansion import (  # noqa: E402
    XM_PASSIVE_MAKER_CANARY_SLEEVES,
    eval_sll_fresh_book_and_peg,
    eval_sll_live_book_poll,
    evaluate_d1_box_synth_split_upgrade,
    execute_d1_box_with_synth_split_router,
)
from src.polymarket_research.stage_c_zero_loss_velocity import (  # noqa: E402
    STANDING_MANDATE_D1_SAME_ORACLE_CRYPTO_ASSETS,
    check_strict_pure_riskless_candidate_gate,
    evaluate_d1_and_r0_box_graduation_gate,
    is_minor_d1_full_inline_unwind_scratch,
)
from src.polymarket_research.v8_profit_maximization_engines import (  # noqa: E402
    FeeScheduleSpec,
    V8NormalizedBook,
    evaluate_binary_synth_acquisition_route,
    is_ctf_v1_onchain_split_eligible,
    upgrade_two_leg_box_with_synth_routing,
)

TEST_REL = "tests/test_pcl140_swarm_profit_and_bottleneck_overhaul.py"
NRM_64 = "c3d4e5f60718293a4b5c6d7e8f90112233445566778899aabbccddeeff001122"


def _bk(tok: str, bid: float, ask: float, sz: float = 300.0, ts: float = 1_800_000_000.0) -> L2BookSnapshot:
    return L2BookSnapshot(token_id=tok, bids=[(bid, sz)], asks=[(ask, sz)], ts=ts)


def _raw_book(
    tok: str,
    bid: float,
    ask: float,
    *,
    bid_sz: float = 300.0,
    ask_sz: float = 300.0,
    ts: float = 1_800_000_000.0,
    tick_size: float = 0.01,
) -> Dict[str, Any]:
    return {
        "asset_id": tok,
        "minimum_tick_size": f"{tick_size:.4f}",
        "bids": [{"price": f"{bid:.4f}", "size": f"{bid_sz:.2f}"}] if bid > 0 else [],
        "asks": [{"price": f"{ask:.4f}", "size": f"{ask_sz:.2f}"}] if ask > 0 else [],
        "_ws_ts": ts,
    }


class _MockPCL140Executor:
    def __init__(
        self,
        books: Dict[str, Dict[str, Any]],
        *,
        convert_ok: bool = True,
        merge_ok: bool = True,
        token_balances: Dict[str, float] | None = None,
    ) -> None:
        self.dry_run = True
        self.auth_mode = "DRY_RUN"
        self.books = books
        self.convert_ok = convert_ok
        self.merge_ok = merge_ok
        self.token_balances: Dict[str, float] = dict(token_balances or {})
        self.orders: Dict[str, Dict[str, Any]] = {}
        self.maker_calls: List[Dict[str, Any]] = []
        self.exit_maker_calls: List[Dict[str, Any]] = []
        self.snipe_calls: List[Dict[str, Any]] = []
        self.cancel_calls: List[str] = []
        self.convert_calls: List[Dict[str, Any]] = []
        self.merge_calls: List[Dict[str, Any]] = []
        self.split_calls: List[Dict[str, Any]] = []
        self.event_log: List[str] = []

    def get_market_book(self, token_id: str) -> Dict[str, Any]:
        return dict(self.books.get(token_id) or {})

    def get_conditional_token_balance(self, token_id: str) -> float:
        return float(self.token_balances.get(token_id, 0.0))

    def post_maker_entry_order(self, **kwargs: Any) -> Dict[str, Any]:
        self.event_log.append("POST_MAKER_ENTRY")
        oid = f"0xmk_{len(self.maker_calls) + 1}"
        px = float(kwargs["price"])
        notional = float(kwargs.get("notional_usd") or (float(kwargs.get("size", 10.0)) * px))
        sh = round(notional / max(1e-6, px), 4)
        rec = {"oid": oid, "status": "LIVE", "price": px, "shares": sh, "size_matched": 0.0, **kwargs}
        self.orders[oid] = rec
        self.maker_calls.append(rec)
        return {"success": True, "orderID": oid, "price": px, "shares": sh, "status": "LIVE"}

    def post_maker_exit_order(self, **kwargs: Any) -> Dict[str, Any]:
        self.event_log.append("POST_MAKER_EXIT")
        oid = f"0xtail_{len(self.exit_maker_calls) + 1}"
        px = float(kwargs["price"])
        sh = float(kwargs.get("size", 0.0))
        rec = {"oid": oid, "status": "LIVE", "price": px, "shares": sh, "size_matched": 0.0, **kwargs}
        self.orders[oid] = rec
        self.exit_maker_calls.append(rec)
        return {"success": True, "orderID": oid, "price": px, "shares": sh, "status": "LIVE"}

    def get_order_status(self, oid: str) -> Dict[str, Any]:
        rec = self.orders.get(oid) or {}
        return {
            "status": rec.get("status", "LIVE"),
            "size_matched": rec.get("size_matched", 0.0),
            "price": rec.get("price", 0.0),
            "original_size": rec.get("shares", 0.0),
        }

    def execute_snipe_order(self, **kwargs: Any) -> Any:
        self.event_log.append("EXECUTE_SNIPE")
        px = float(kwargs["target_price"])
        notional = float(kwargs["notional_usd"])
        sh = round(notional / max(1e-6, px), 4)
        oid = f"0xfok_{len(self.snipe_calls) + 1}"
        self.snipe_calls.append({"oid": oid, "shares": sh, "price": px, "notional_usd": notional, **kwargs})
        return SimpleNamespace(
            success=True,
            order_id=oid,
            size=sh,
            price=px,
            avg_price=px,
            notional_usd=notional,
            fee_usd=0.0,
        )

    def cancel_order(self, oid: str) -> bool:
        self.event_log.append(f"CANCEL:{oid}")
        self.cancel_calls.append(oid)
        if oid in self.orders:
            self.orders[oid]["status"] = "CANCELED"
        return True

    def attempt_negrisk_convert_positions(
        self,
        market_id: str,
        question_indices: List[int],
        shares: float,
        *,
        prefer_v2_pusd_adapter: bool = True,
    ) -> Dict[str, Any]:
        self.convert_calls.append(
            {
                "market_id": market_id,
                "question_indices": list(question_indices),
                "shares": float(shares),
                "prefer_v2_pusd_adapter": prefer_v2_pusd_adapter,
            }
        )
        if not self.convert_ok:
            return {"success": False, "tx_hash": None, "error": "RELAYER_DEFERRED"}
        return {"success": True, "tx_hash": "0xconv_pcl140_ok"}

    def merge_complete_set_positions(
        self,
        condition_id: str,
        shares: float,
        *,
        neg_risk: bool = False,
    ) -> Dict[str, Any]:
        self.merge_calls.append(
            {
                "condition_id": condition_id,
                "shares": float(shares),
                "neg_risk": bool(neg_risk),
            }
        )
        if not self.merge_ok:
            return {"merged": False, "tx_hash": None, "error": "MERGE_DEFERRED"}
        return {"merged": True, "tx_hash": "0xmerge_pcl140_ok"}

    def attempt_onchain_split_position(self, condition_id: str, shares: float, **kwargs: Any) -> Dict[str, Any]:
        self.split_calls.append({"condition_id": condition_id, "shares": shares, **kwargs})
        return {"success": False, "error": "SPLIT_POSITION_FAILED"}

    def execute_v8_binary_synth_acquisition(self, *args: Any, **kwargs: Any) -> Dict[str, Any]:
        self.split_calls.append({"via": "execute_v8_binary_synth_acquisition", **kwargs})
        return {"success": False, "error": "SPLIT_POSITION_FAILED"}


class _MockHarvester:
    def __init__(
        self,
        executor: Any,
        *,
        nav_usd: float,
        cash_usd: float | None = None,
        rb_cfg: Dict[str, Any] | None = None,
    ) -> None:
        cash = float(nav_usd if cash_usd is None else cash_usd)
        self.executor = executor
        self.dry_run = True
        self.live_bankroll = cash
        self._last_known_collateral = cash
        self.total_account_equity = float(nav_usd)
        self.reconciled_nav_usd = float(nav_usd)
        self.risk_halt = False
        self.active_positions: Dict[str, Any] = {}
        self.pending_entry_intents: Dict[str, Any] = {}
        self.closed_positions: List[Dict[str, Any]] = []
        self._grad_tourn_open_positions: Dict[str, Dict[str, Any]] = {}
        self._grad_tourn_active_quotes: Dict[str, Dict[str, Any]] = {}
        self.save_snapshots: List[Dict[str, Any]] = []
        rb = dict(rb_cfg or {})
        self._riskless_boxes_cfg = rb
        self.holistic_config = _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, {"riskless_boxes": rb})

    def _live_sleeve_graduation_stats(self, sleeve: str, asset: str | None = None) -> tuple[int, int, int, float]:
        return (0, 0, 0, 0.0)

    def save_state(self) -> None:
        self.executor.event_log.append("SAVE_STATE")
        self.save_snapshots.append(
            {
                "live_bankroll": round(float(self.live_bankroll), 6),
                "open_mids": sorted(self._grad_tourn_open_positions.keys()),
                "active_mids": sorted(self.active_positions.keys()),
                "closed_count": len(self.closed_positions),
            }
        )


class TestPCL140SwarmProfitAndBottleneckOverhaul(unittest.TestCase):
    def test_01_r0_44_35pct_nav_budget_gamma_batching_pagination_and_negrisk_64_slim_cap(self) -> None:
        now_ts = 1_800_000_000.0
        mkts = [
            {
                "id": "7350020",
                "conditionId": "0x" + "1" * 64,
                "_event_id": "EV_RW_20",
                "question": "Will policy bill A pass?",
                "negRisk": False,
                "outcomes": '["Yes","No"]',
                "clobTokenIds": '["y20","n20"]',
                "endDate": "2027-02-10T00:00:00Z",
                "volume24hr": 40000.0,
                "feesEnabled": False,
                "feeType": "zero_fee",
            },
            {
                "id": "7350035",
                "conditionId": "0x" + "2" * 64,
                "_event_id": "EV_RW_35",
                "question": "Will policy bill B pass?",
                "negRisk": False,
                "outcomes": '["Yes","No"]',
                "clobTokenIds": '["y35","n35"]',
                "endDate": "2027-02-10T00:00:00Z",
                "volume24hr": 40000.0,
                "feesEnabled": False,
                "feeType": "zero_fee",
            },
            {
                "id": "7350050",
                "conditionId": "0x" + "3" * 64,
                "_event_id": "EV_RW_50",
                "question": "Will policy bill C pass?",
                "negRisk": False,
                "outcomes": '["Yes","No"]',
                "clobTokenIds": '["y50","n50"]',
                "endDate": "2027-02-10T00:00:00Z",
                "volume24hr": 40000.0,
                "feesEnabled": False,
                "feeType": "zero_fee",
            },
        ]
        books = {
            "y20": _bk("y20", 0.47, 0.50, sz=250.0, ts=now_ts),
            "n20": _bk("n20", 0.48, 0.50, sz=250.0, ts=now_ts),
            "y35": _bk("y35", 0.47, 0.50, sz=250.0, ts=now_ts),
            "n35": _bk("n35", 0.48, 0.50, sz=250.0, ts=now_ts),
            "y50": _bk("y50", 0.47, 0.50, sz=250.0, ts=now_ts),
            "n50": _bk("n50", 0.48, 0.50, sz=250.0, ts=now_ts),
        }
        rewards_map = {
            "7350020": {"daily_pool_usd": 600.0, "rewards_min_size": 20.0, "rewards_max_spread_cents": 4.5},
            "7350035": {"daily_pool_usd": 850.0, "rewards_min_size": 35.0, "rewards_max_spread_cents": 4.5},
            "7350050": {"daily_pool_usd": 1200.0, "rewards_min_size": 50.0, "rewards_max_spread_cents": 4.5},
        }
        # 1. At $135 NAV (35% = $47.25): min_size=20 and min_size=35 BOTH qualify; min_size=50 (~$49) is skipped!
        cands_135 = evaluate_r0_44_hedged_lp_reward_complete_set_shield(
            mkts, books, rewards_map, now_ts=now_ts, nav_usd=135.0
        )
        mids_135 = {c["market_id"] for c in cands_135}
        self.assertEqual(mids_135, {"7350020", "7350035"})
        for c in cands_135:
            self.assertAlmostEqual(float(c.get("quote_ttl_sec", 0.0)), 300.0, places=1)

        # Headroom clamp: when headroom_fn restricts budget to $24.00, min_size=20 qualifies while min_size=35 is clamped out!
        cands_hr = evaluate_r0_44_hedged_lp_reward_complete_set_shield(
            mkts, books, rewards_map, now_ts=now_ts, nav_usd=135.0, headroom_fn=lambda _fk: 24.0
        )
        self.assertEqual({c["market_id"] for c in cands_hr}, {"7350020"})

        # Above $143 NAV ($148 * 0.35 = $51.80): min_size=50 unlocks too!
        cands_148 = evaluate_r0_44_hedged_lp_reward_complete_set_shield(
            mkts, books, rewards_map, now_ts=now_ts, nav_usd=148.0
        )
        self.assertEqual({c["market_id"] for c in cands_148}, {"7350020", "7350035", "7350050"})

        # 2. Active Gamma reward batching skips 45 stale closed markets in batch 1 and collects open markets across batches!
        with tempfile.TemporaryDirectory() as tmp:
            arena = bsa.BarbellShadowArena(out_dir=Path(tmp), nav_usd=135.0, paused_tracks=())
            fake_index: Dict[str, Dict[str, Any]] = {}
            for idx in range(1, 95):
                fake_index[str(8000000 + idx)] = {
                    "daily_pool_usd": float(2000 - idx * 10),
                    "rewards_min_size": 25.0 if idx <= 85 else 50.0,  # ms=50 filtered out at $135 NAV!
                    "rewards_max_spread_cents": 4.0,
                }
            gamma_urls: List[str] = []

            def _fake_http(url: str, timeout: float = 8.0) -> Any:
                gamma_urls.append(url)
                ids_in_q = [seg.split("=", 1)[1] for seg in url.split("?", 1)[1].split("&") if seg.startswith("id=")]
                out_rows = []
                for mid_q in ids_in_q:
                    k_i = int(mid_q) - 8000000
                    is_closed = k_i <= 45  # First 45 ranked IDs are historical closed pools!
                    out_rows.append(
                        {
                            "id": mid_q,
                            "conditionId": f"0x{k_i:064x}",
                            "question": f"Reward market {mid_q}?",
                            "active": not is_closed,
                            "closed": is_closed,
                            "archived": False,
                            "acceptingOrders": not is_closed,
                            "outcomes": '["Yes","No"]',
                            "clobTokenIds": f'["y_{k_i}","n_{k_i}"]',
                            "endDate": "2027-03-01T00:00:00Z",
                        }
                    )
                return out_rows

            with mock.patch.object(arena, "_load_clob_rewards_by_mid", return_value=fake_index), mock.patch.object(
                bsa, "_http_json", side_effect=_fake_http
            ):
                active_rw = arena._fetch_top_small_min_reward_markets(now_ts, max_markets=32)

            self.assertEqual(len(active_rw), 32)
            self.assertGreaterEqual(len(gamma_urls), 2, "Must query subsequent Gamma batches when batch 1 is closed!")
            self.assertTrue(all(not m.get("closed") and m.get("acceptingOrders") for m in active_rw))
            # Highest open pool is idx=46 (8000046), descending order preserved!
            self.assertEqual(active_rw[0]["id"], "8000046")

        # 3. fetch_sampling_reward_pools paginates up to 4 cursor pages stopping at "LTE="
        pages = {
            "": {"data": [{"condition_id": "0xc1", "rewards": {"rates": [{"rewards_daily_rate": 75.0}]}}], "next_cursor": "CUR_2"},
            "CUR_2": {"data": [{"condition_id": "0xc2", "rewards": {"rates": [{"rewards_daily_rate": 125.0}]}}], "next_cursor": "LTE="},
        }
        seen_cursors: List[str] = []

        def _fake_sampling_http(url: str, timeout: float = 8.0) -> Any:
            cur = url.split("next_cursor=", 1)[1].split("&", 1)[0]
            seen_cursors.append(cur)
            return pages[cur]

        with mock.patch.object(bsa, "_http_json", side_effect=_fake_sampling_http):
            pools = bsa.fetch_sampling_reward_pools(max_pages=4)
        self.assertEqual(pools, {"0xc1": 75.0, "0xc2": 125.0})
        self.assertEqual(seen_cursors, ["", "CUR_2"])

        # 4. _slim_gamma_event keeps up to 64 submarkets for negRisk=True vs 24 for negRisk=False, and R0_02 + R0_16 promoted
        big_mkts = [{"id": str(i), "conditionId": f"0x{i:064x}", "question": f"Outcome {i}"} for i in range(50)]
        slim_nr = bsa._slim_gamma_event({"id": "ev_nr", "negRisk": True, "markets": big_mkts})
        slim_std = bsa._slim_gamma_event({"id": "ev_std", "negRisk": False, "markets": big_mkts})
        self.assertEqual(len(slim_nr["markets"]), 50)
        self.assertEqual(len(slim_std["markets"]), 24)
        self.assertIn("R0_02_EQUITY_COMMODITY_STRIKE_LADDER_DOMINANCE", PROMOTED_LIQUID_R0_TRACK_SET)
        self.assertIn("R0_16_WEATHER_DISJOINT_BRACKET_NO_PAIR_BOX", PROMOTED_LIQUID_R0_TRACK_SET)

    def test_02_r0_maker_anchor_300s_ttl_inplace_renewal_step_in_l1_wall_skip_and_fee_orientation(self) -> None:
        now_ts = 1_800_000_000.0
        end_ts = now_ts + 12.0 * 3600.0
        # 1. Fee-asymmetric orientation: Leg A is midrange 0.48/0.50 fee-bearing (crypto_fees), Leg B is 0.47/0.49 0%-fee
        # Putting ANCHOR_MAKER (0% fee) on fee-bearing midrange Leg A saves full V2 taker peak fee!
        legs_asym = [
            {
                "market_id": "m_fee_mid",
                "condition_id": "c_fee_mid",
                "event_id": "ev_asym",
                "question": "Midrange fee-bearing leg?",
                "side": "YES",
                "token_id": "tok_fee_mid",
                "book": _bk("tok_fee_mid", 0.48, 0.50, sz=250.0, ts=now_ts),
                "fees_enabled": True,
                "fee_type": "crypto_fees",
                "category": "crypto",
                "end_ts": end_ts,
                "tte_days": 0.5,
                "volume24hr": 15000.0,
            },
            {
                "market_id": "m_zf_hdg",
                "condition_id": "c_zf_hdg",
                "event_id": "ev_asym",
                "question": "Zero-fee hedge leg?",
                "side": "NO",
                "token_id": "tok_zf_hdg",
                "book": _bk("tok_zf_hdg", 0.47, 0.49, sz=250.0, ts=now_ts),
                "fees_enabled": False,
                "fee_type": "zero_fee",
                "category": "politics",
                "end_ts": end_ts,
                "tte_days": 0.5,
                "volume24hr": 15000.0,
            },
        ]
        cand_asym = evaluate_r0_multi_leg_box(
            track_id="R0_01_CRYPTO_STRICT_STRIKE_LADDER_DOMINANCE",
            sub_engine="FEE_ORIENT_TEST",
            cluster_id="C_ASYM",
            factor_key="C_ASYM",
            event_id="ev_asym",
            legs_spec=legs_asym,
            nav_usd=150.0,
        )
        self.assertIsNotNone(cand_asym)
        assert cand_asym is not None
        self.assertEqual(cand_asym["execution_mode"], "R0_MAKER_ANCHOR_BOX")
        self.assertEqual(cand_asym["market_id"], "m_fee_mid", "Midrange fee-bearing leg MUST be chosen as 0%-fee ANCHOR_MAKER!")
        self.assertAlmostEqual(float(cand_asym["quote_ttl_sec"]), 300.0, places=1)

        # 2. Live R0_26 Maker Anchor: +1 tick FIFO step-in (0.67 -> 0.68 when ask=0.70), 300s TTL, and in-place renewal at +305s!
        bks_ufc = {
            "ufc_anc": _raw_book("ufc_anc", 0.67, 0.70, bid_sz=2500.0, ask_sz=300.0, ts=now_ts),
            "ufc_hdg": _raw_book("ufc_hdg", 0.28, 0.30, bid_sz=300.0, ask_sz=300.0, ts=now_ts),
            # 1-tick spread with massive $3,400 L1 wall (5,000 sh @ $0.68 > $1,000 max join queue) -> MUST skip!
            "ufc_wall": _raw_book("ufc_wall", 0.68, 0.69, bid_sz=5000.0, ask_sz=300.0, ts=now_ts),
        }
        ex = _MockPCL140Executor(bks_ufc)
        rb_cfg = {
            "enable_barbell_graduated_live": True,
            "barbell_graduated_tracks": ["R0_26_COMBAT_UFC_DISTANCE_VS_DECISION_DOMINANCE"],
            "graduated_wave1_allowed_barbell_tracks": ["R0_26_COMBAT_UFC_DISTANCE_VS_DECISION_DOMINANCE"],
            "barbell_track_nav_pct_overrides": {"R0_26_COMBAT_UFC_DISTANCE_VS_DECISION_DOMINANCE": 0.25},
            "graduated_max_join_l1_queue_usd": 1000.0,
        }
        harv = _MockHarvester(ex, nav_usd=135.0, rb_cfg=rb_cfg)

        def _mk_ufc_sig(sig_id: str, m_anc: str, t_anc: str, lim_px: float) -> Dict[str, Any]:
            return {
                "source": "BARBELL",
                "signal_id": sig_id,
                "emitted_ts": now_ts,
                "track_id": "R0_26_COMBAT_UFC_DISTANCE_VS_DECISION_DOMINANCE",
                "market_id": m_anc,
                "condition_id": f"c_{m_anc}",
                "event_id": f"EV_{m_anc}",
                "cluster_id": f"R0_UFC:{m_anc}",
                "factor_key": f"R0_UFC:{m_anc}",
                "question": "Fight goes distance?",
                "side": "YES",
                "token_id": t_anc,
                "execution_mode": "R0_MAKER_ANCHOR_BOX",
                "r0_execution_mode": "R0_MAKER_ANCHOR_BOX",
                "r0_structure": "MULTI_LEG_BOX",
                "limit_px": lim_px,
                "box_eff_px": round(lim_px + 0.30, 4),
                "max_box_cost_net": 0.991,
                "p_side_model": 1.0,
                "edge_bps": 180.0,
                "game_start_ts": now_ts + 24.0 * 3600.0,
                "tte_days": 1.0,
                "end_ts": now_ts + 27.0 * 3600.0,
                "fee_rate": 0.0,
                "fee_exponent": 1.0,
                "shares": 25.0,
                "volume24hr": 20000.0,
                "spread": 0.02,
                "legs": [
                    {
                        "market_id": m_anc,
                        "condition_id": f"c_{m_anc}",
                        "event_id": f"EV_{m_anc}",
                        "question": "Leg A",
                        "side": "YES",
                        "token_id": t_anc,
                        "limit_px": lim_px,
                        "fee_rate": 0.0,
                        "fee_exponent": 1.0,
                        "end_ts": now_ts + 27.0 * 3600.0,
                    },
                    {
                        "market_id": "m_ufc_hdg",
                        "condition_id": "c_ufc_hdg",
                        "event_id": f"EV_{m_anc}",
                        "question": "Leg B",
                        "side": "NO",
                        "token_id": "ufc_hdg",
                        "fee_rate": 0.0,
                        "fee_exponent": 1.0,
                        "end_ts": now_ts + 27.0 * 3600.0,
                    },
                ],
                "hedge_leg": {
                    "market_id": "m_ufc_hdg",
                    "condition_id": "c_ufc_hdg",
                    "event_id": f"EV_{m_anc}",
                    "question": "Leg B",
                    "side": "NO",
                    "token_id": "ufc_hdg",
                    "fee_rate": 0.0,
                    "fee_exponent": 1.0,
                    "end_ts": now_ts + 27.0 * 3600.0,
                },
            }

        # Signal 1 passes limit_px=0.66 (< bid_a=0.67) on a 3c spread -> steps +1 tick inside to 0.68 (0.68 + 0.30 = 0.98 <= 0.991)!
        # Signal 2 rests on a 1c spread (0.68/0.69) behind a $3,400 L1 wall -> skipped cleanly!
        res_t0 = step_v14_graduated_tournament_orchestrator(
            harv,
            now_ts=now_ts,
            signals_override=[
                _mk_ufc_sig("SIG_STEP_IN", "m_ufc_anc", "ufc_anc", 0.66),
                _mk_ufc_sig("SIG_L1_WALL", "m_ufc_wall", "ufc_wall", 0.68),
            ],
            meta_fetcher=lambda _m: {"closed": False, "umaResolutionStatus": ""},
        )
        self.assertIn("m_ufc_anc", harv._grad_tourn_active_quotes)
        self.assertNotIn("m_ufc_wall", harv._grad_tourn_active_quotes, "Congested L1 wall MUST be skipped pre-post!")
        q_anc = harv._grad_tourn_active_quotes["m_ufc_anc"]
        self.assertAlmostEqual(q_anc["limit_px"], 0.68, places=4)
        self.assertAlmostEqual(q_anc["quote_ttl_sec"], 300.0, places=1)

        # At +65s (previously fatal 60s self-cancel!): quote stays untouched without canceling
        bks_ufc["ufc_anc"] = _raw_book("ufc_anc", 0.68, 0.70, bid_sz=25.0, ask_sz=300.0, ts=now_ts + 65.0)
        bks_ufc["ufc_hdg"] = _raw_book("ufc_hdg", 0.28, 0.30, bid_sz=300.0, ask_sz=300.0, ts=now_ts + 65.0)
        step_v14_graduated_tournament_orchestrator(
            harv,
            now_ts=now_ts + 65.0,
            signals_override=[],
            meta_fetcher=lambda _m: {"closed": False, "umaResolutionStatus": ""},
        )
        self.assertEqual(ex.cancel_calls, [])
        self.assertIn("m_ufc_anc", harv._grad_tourn_active_quotes)

        # At +305s (past 300s TTL, hedge depth & cost 0.68 + 0.30 = 0.98 <= 0.991 still hold): renews TTL in-place!
        bks_ufc["ufc_anc"] = _raw_book("ufc_anc", 0.68, 0.70, bid_sz=25.0, ask_sz=300.0, ts=now_ts + 305.0)
        bks_ufc["ufc_hdg"] = _raw_book("ufc_hdg", 0.28, 0.30, bid_sz=300.0, ask_sz=300.0, ts=now_ts + 305.0)
        res_renew = step_v14_graduated_tournament_orchestrator(
            harv,
            now_ts=now_ts + 305.0,
            signals_override=[],
            meta_fetcher=lambda _m: {"closed": False, "umaResolutionStatus": ""},
        )
        acts_renew = [a["action"] for a in res_renew["actions"]]
        self.assertIn("MAKER_QUOTE_TTL_RENEWED", acts_renew)
        self.assertEqual(ex.cancel_calls, [], "In-place TTL renewal must preserve FIFO queue with 0 CLOB cancels!")
        self.assertIn("m_ufc_anc", harv._grad_tourn_active_quotes)

        # If hedge ask jumps to $0.35 (0.68 + 0.35 = 1.03 > 0.991), next tick cancels immediately!
        bks_ufc["ufc_anc"] = _raw_book("ufc_anc", 0.68, 0.70, bid_sz=25.0, ask_sz=300.0, ts=now_ts + 310.0)
        bks_ufc["ufc_hdg"] = _raw_book("ufc_hdg", 0.33, 0.35, bid_sz=300.0, ask_sz=300.0, ts=now_ts + 310.0)
        step_v14_graduated_tournament_orchestrator(
            harv,
            now_ts=now_ts + 310.0,
            signals_override=[],
            meta_fetcher=lambda _m: {"closed": False, "umaResolutionStatus": ""},
        )
        self.assertEqual(len(ex.cancel_calls), 1)
        self.assertNotIn("m_ufc_anc", harv._grad_tourn_active_quotes)

    def test_03_r0_42_free_tail_yes_ask_tracking_orphan_shield_and_freeroll_profit_booking(self) -> None:
        now_ts = 1_800_000_000.0
        nrm = f"0x{NRM_64}"
        end_iso = "2027-11-01T00:00:00Z"
        mkts = []
        books: Dict[str, L2BookSnapshot] = {}
        raw_books: Dict[str, Dict[str, Any]] = {}
        for idx, name, yb, ya, nb, na in [
            (0, "Alice", 0.48, 0.50, 0.47, 0.49),
            (1, "Bob", 0.46, 0.48, 0.48, 0.50),
            (2, "Carol", 0.05, 0.07, 0.93, 0.95),
            (3, "Dave", 0.03, 0.05, 0.95, 0.97),
        ]:
            mkts.append(
                {
                    "id": f"m42_{idx}",
                    "conditionId": f"0x{'b' * 63}{idx}",
                    "question": f"Will {name} win?",
                    "negRisk": True,
                    "negRiskMarketID": nrm,
                    "questionID": f"0x{NRM_64[:62]}0{idx}",
                    "outcomes": '["Yes","No"]',
                    "clobTokenIds": f'["y42_{idx}","n42_{idx}"]',
                    "endDate": end_iso,
                    "volume24hr": 18000.0,
                    "feesEnabled": False,
                    "feeType": "zero_fee",
                }
            )
            books[f"y42_{idx}"] = _bk(f"y42_{idx}", yb, ya, ts=now_ts)
            books[f"n42_{idx}"] = _bk(f"n42_{idx}", nb, na, ts=now_ts)
            raw_books[f"y42_{idx}"] = _raw_book(f"y42_{idx}", yb, ya, ts=now_ts)
            raw_books[f"n42_{idx}"] = _raw_book(f"n42_{idx}", nb, na, ts=now_ts)

        ev = {"id": "EV_NR42", "title": "Winner?", "negRisk": True, "negRiskMarketID": nrm, "negRiskFeeBips": 0, "markets": mkts}
        cands = evaluate_r0_42_negrisk_favorite_triple_and_tail_convert([ev], books, now_ts=now_ts, nav_usd=150.0)
        self.assertGreaterEqual(len(cands), 1)
        c0 = cands[0]

        ex = _MockPCL140Executor(raw_books, convert_ok=True, token_balances={"n42_2": 80.0, "y42_3": 80.0})
        rb_cfg = {
            "enable_barbell_graduated_live": True,
            "barbell_graduated_tracks": ["R0_42_NEGRISK_FAVORITE_TRIPLE_AND_TAIL_CONVERT"],
            "graduated_wave1_allowed_barbell_tracks": ["R0_42_NEGRISK_FAVORITE_TRIPLE_AND_TAIL_CONVERT"],
            "barbell_track_nav_pct_overrides": {"R0_42_NEGRISK_FAVORITE_TRIPLE_AND_TAIL_CONVERT": 0.35},
        }
        harv = _MockHarvester(ex, nav_usd=135.0, rb_cfg=rb_cfg)
        harv._grad_tourn_open_positions["m42_2"] = {
            "slot_id": "GTRN_m42_2",
            "market_id": "m42_2",
            "condition_id": f"0x{'b' * 63}2",
            "event_id": "EV_NR42",
            "source": "BARBELL",
            "track_id": "T2C_DERIBIT_IV_AND_MACRO_LADDERS",
            "live_sleeve": "BARBELL_T2C_DERIBIT_IV",
            "side": "NO",
            "token_id": "n42_2",
            "neg_risk": True,
            "neg_risk_market_id": nrm,
            "question_index": 2,
            "shares": 60.0,
            "entry_px": 0.88,
            "cost_usd": 52.80,
            "notional_usd": 52.80,
            "end_ts": now_ts + 200.0 * 86400.0,
            "entry_ts": now_ts - 60.0,
        }
        sig_42 = {
            **dict(c0),
            "source": "BARBELL",
            "signal_id": "BB_R0_42_TAIL_TRACK_1",
            "emitted_ts": now_ts,
            "execution_mode": "R0_TAKER_BOX",
            "r0_execution_mode": "R0_TAKER_BOX",
        }
        res_conv = step_v14_graduated_tournament_orchestrator(
            harv,
            now_ts=now_ts,
            signals_override=[sig_42],
            meta_fetcher=lambda _m: {"closed": False, "umaResolutionStatus": ""},
        )
        self.assertIn("R0_NEGRISK_INSTANT_CONVERTED", [a["action"] for a in res_conv["actions"]])
        self.assertEqual(len(ex.exit_maker_calls), 1)
        tail_oid = ex.exit_maker_calls[0]["oid"]

        # 1. Verify tail_oid is booked as a $0-cost freeroll position AND tracked by collect_all_tracked_order_ids()!
        tracked_oids = collect_all_tracked_order_ids(harv)
        self.assertIn(tail_oid, tracked_oids, "R0_42 free-tail SELL ask OID MUST be tracked to prevent 20s orphan sweeps!")
        tail_positions = [p for p in harv._grad_tourn_open_positions.values() if p.get("is_negrisk_free_tail")]
        self.assertEqual(len(tail_positions), 1)
        tp0 = tail_positions[0]
        self.assertEqual(tp0["exit_order_id"], tail_oid)
        self.assertAlmostEqual(float(tp0["cost_usd"]), 0.0, places=6)
        self.assertAlmostEqual(float(tp0["collateral_usd"]), 0.0, places=6)

        # 2. Simulate full fill on free-tail YES ask -> Phase 1 books 100% pure freeroll pUSD profit!
        cash_before_tail = float(harv.live_bankroll)
        tail_sh = float(ex.orders[tail_oid]["shares"])
        tail_px = float(ex.orders[tail_oid]["price"])
        ex.orders[tail_oid]["status"] = "MATCHED"
        ex.orders[tail_oid]["size_matched"] = tail_sh

        res_tail_fill = step_v14_graduated_tournament_orchestrator(
            harv,
            now_ts=now_ts + 25.0,
            signals_override=[],
            meta_fetcher=lambda _m: {"closed": False, "umaResolutionStatus": ""},
        )
        acts_tail = [a["action"] for a in res_tail_fill["actions"]]
        self.assertIn("NEGRISK_FREE_TAIL_YES_FILLED", acts_tail)
        self.assertAlmostEqual(harv.live_bankroll - cash_before_tail, round(tail_sh * tail_px, 6), places=4)
        self.assertEqual([p for p in harv._grad_tourn_open_positions.values() if p.get("is_negrisk_free_tail")], [])

    def test_04_t4b_5share_floor_bump_5d_convex_tte_t13a_dn_routing_t12c_t10a_veto_and_phase1_state_flush(self) -> None:
        now_ts = 1_800_000_000.0
        # Canonical sleeve mappings wired for PCL-140
        self.assertEqual(
            BARBELL_TRACK_TO_LIVE_SLEEVE["R0_02_EQUITY_COMMODITY_STRIKE_LADDER_DOMINANCE"],
            "BARBELL_R0_02_EQ_CMDTY_STRIKE_DOM",
        )
        self.assertEqual(
            BARBELL_TRACK_TO_LIVE_SLEEVE["R0_16_WEATHER_DISJOINT_BRACKET_NO_PAIR_BOX"],
            "BARBELL_R0_16_WX_2LEG_NO_BOX",
        )
        self.assertEqual(
            BARBELL_TRACK_TO_LIVE_SLEEVE["T13A_DELTA_NEUTRAL_RANGE_VS_STRIKE_GAMMA_PAIR"],
            "BARBELL_T13A_DN_RANGE_GAMMA",
        )
        self.assertEqual(BARBELL_TRACK_TO_LIVE_SLEEVE["T4I_CLOSING_HOUR_DRIFT"], "BARBELL_T4I_CLOSING_DRIFT")
        self.assertEqual(
            BARBELL_TRACK_TO_LIVE_SLEEVE["T10C_KALSHI_LONGTAIL_LOWFEE_ORACLE"],
            "BARBELL_T10C_KALSHI_LONGTAIL",
        )

        # 1. T4B 5-share floor bump on $0.76 0%-fee maker rung at $125 NAV (3% = $3.75 < 5 * $0.76 = $3.80 <= min($5.00, 4.5%=$5.62))
        #    AND 4.28d TTE accepted under barbell_t4b_maker_max_tte_days = 5.0 (while 1.5d default stays intact!),
        #    PLUS Phase-1 EARLY_TP_MAKER_FILLED immediate state flush BEFORE Phase-3 post_maker_entry_order!
        bks = {
            "tok_tp_open": _raw_book("tok_tp_open", 0.92, 0.93, ts=now_ts),
            "tok_t4b_76": _raw_book("tok_t4b_76", 0.76, 0.78, ts=now_ts),
            "tok_t4b_6d": _raw_book("tok_t4b_6d", 0.72, 0.74, ts=now_ts),
            "tok_t13a_1": _raw_book("tok_t13a_1", 0.34, 0.36, ts=now_ts),
            "tok_t13a_2": _raw_book("tok_t13a_2", 0.32, 0.34, ts=now_ts),
        }
        ex = _MockPCL140Executor(bks)
        tp_oid = ex.post_maker_exit_order(token_id="tok_tp_open", price=0.93, size=8.0, side="SELL")["orderID"]
        ex.orders[tp_oid]["status"] = "MATCHED"
        ex.orders[tp_oid]["size_matched"] = 8.0
        ex.event_log.clear()

        rb_cfg = {
            "enable_barbell_graduated_live": True,
            "barbell_graduated_tracks": [
                "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                "T4B_STRIKE_LADDER_CONVEXITY_RV",
                "T13A_DELTA_NEUTRAL_RANGE_VS_STRIKE_GAMMA_PAIR",
            ],
            "graduated_wave1_allowed_barbell_tracks": [
                "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                "T4B_STRIKE_LADDER_CONVEXITY_RV",
                "T13A_DELTA_NEUTRAL_RANGE_VS_STRIKE_GAMMA_PAIR",
            ],
            "barbell_t4b_maker_only_live": True,
            "barbell_crypto_convex_max_tte_days": 1.5,
            "barbell_t4b_maker_max_tte_days": 5.0,
            "barbell_dn_smile_max_tte_days": 5.0,
            "barbell_track_nav_pct_overrides": {
                "T4B_STRIKE_LADDER_CONVEXITY_RV": 0.03,
                "T13A_DELTA_NEUTRAL_RANGE_VS_STRIKE_GAMMA_PAIR": 0.10,
            },
            "graduated_kelly_min_nav_pct_overrides": {
                "T4B_STRIKE_LADDER_CONVEXITY_RV": 0.025,
            },
        }
        harv = _MockHarvester(ex, nav_usd=125.0, cash_usd=100.36, rb_cfg=rb_cfg)
        # Seed open T4C position with matched EARLY_TP_MAKER order (exact reproduction of 07:48:11 UTC mkt=7580402!)
        harv._grad_tourn_open_positions["7580402"] = {
            "slot_id": "GTRN_7580402_1796952479",
            "market_id": "7580402",
            "condition_id": "0x" + "7" * 64,
            "event_id": "EV_ETH_1500",
            "source": "BARBELL",
            "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
            "side": "NO",
            "token_id": "tok_tp_open",
            "shares": 8.0,
            "entry_px": 0.80,
            "cost_usd": 6.40,
            "notional_usd": 6.40,
            "exit_order_id": tp_oid,
            "exit_order_status": "RESTING_TP_MAKER",
            "target_exit_price": 0.93,
            "tp_posted_ts": now_ts - 120.0,
            "tp_reason": "NEAR_PAR_LOCK",
            "end_ts": now_ts + 12.0 * 3600.0,
            "entry_ts": now_ts - 3600.0,
        }

        sig_t4b_ok = {
            "source": "BARBELL",
            "signal_id": "BB_T4B_5SH_428D",
            "emitted_ts": now_ts,
            "track_id": "T4B_STRIKE_LADDER_CONVEXITY_RV",
            "market_id": "m_t4b_76",
            "condition_id": "c_t4b_76",
            "event_id": "EV_BTC_DEC15",
            "cluster_id": "T4B:BTC:DEC15",
            "factor_key": "T4B:BTC:DEC15",
            "question": "Will Bitcoin be above $92,000 on December 15?",
            "asset": "BTC",
            "strike": 92000.0,
            "side": "YES",
            "token_id": "tok_t4b_76",
            "execution_mode": "POST_ONLY_MAKER",
            "limit_px": 0.76,
            "p_side_model": 0.85,
            "edge_bps": 900.0,
            "tte_days": 4.28,
            "end_ts": now_ts + 4.28 * 86400.0,
            "fee_rate": 0.0,
            "fee_exponent": 1.0,
            "volume24hr": 35000.0,
            "spread": 0.02,
        }
        sig_t4b_too_long = {
            **dict(sig_t4b_ok),
            "signal_id": "BB_T4B_6D_REJECT",
            "market_id": "m_t4b_6d",
            "condition_id": "c_t4b_6d",
            "token_id": "tok_t4b_6d",
            "limit_px": 0.72,
            "tte_days": 5.8,
            "end_ts": now_ts + 5.8 * 86400.0,
        }
        sig_t13a_dn = {
            "source": "BARBELL",
            "signal_id": "BB_T13A_DN_428D",
            "emitted_ts": now_ts,
            "track_id": "T13A_DELTA_NEUTRAL_RANGE_VS_STRIKE_GAMMA_PAIR",
            "market_id": "m_t13a_1",
            "condition_id": "c_t13a_1",
            "event_id": "EV_ETH_RANGE_DEC15",
            "cluster_id": "T13A:ETH:DEC15",
            "factor_key": "T13A:ETH:DEC15",
            "question": "ETH range vs strike gamma pair",
            "asset": "ETH",
            "side": "YES",
            "token_id": "tok_t13a_1",
            "execution_mode": "POST_ONLY_MAKER",
            "delta_neutral_pair": True,
            "limit_px": 0.34,
            "p_side_model": 0.42,
            "edge_bps": 650.0,
            "tte_days": 4.28,
            "end_ts": now_ts + 4.28 * 86400.0,
            "fee_rate": 0.0,
            "fee_exponent": 1.0,
            "volume24hr": 25000.0,
            "spread": 0.02,
            "legs": [
                {
                    "market_id": "m_t13a_1",
                    "condition_id": "c_t13a_1",
                    "event_id": "EV_ETH_RANGE_DEC15",
                    "question": "ETH between $2,800 and $3,000?",
                    "side": "YES",
                    "token_id": "tok_t13a_1",
                    "limit_px": 0.34,
                    "p_leg_model": 0.42,
                    "shares": 10.0,
                    "fee_rate": 0.0,
                    "fee_exponent": 1.0,
                    "end_ts": now_ts + 4.28 * 86400.0,
                },
                {
                    "market_id": "m_t13a_2",
                    "condition_id": "c_t13a_2",
                    "event_id": "EV_ETH_RANGE_DEC15",
                    "question": "ETH above $3,000?",
                    "side": "YES",
                    "token_id": "tok_t13a_2",
                    "limit_px": 0.32,
                    "p_leg_model": 0.40,
                    "shares": 10.0,
                    "fee_rate": 0.0,
                    "fee_exponent": 1.0,
                    "end_ts": now_ts + 4.28 * 86400.0,
                },
            ],
        }

        res = step_v14_graduated_tournament_orchestrator(
            harv,
            now_ts=now_ts,
            signals_override=[sig_t4b_ok, sig_t4b_too_long, sig_t13a_dn],
            meta_fetcher=lambda _m: {"closed": False, "umaResolutionStatus": ""},
        )
        # Forensic check: SAVE_STATE after Phase-1 EARLY_TP_MAKER_FILLED MUST occur BEFORE Phase-3 POST_MAKER_ENTRY!
        idx_save = ex.event_log.index("SAVE_STATE")
        idx_post = ex.event_log.index("POST_MAKER_ENTRY")
        self.assertLess(
            idx_save,
            idx_post,
            f"Phase-1 balance-mutating close MUST flush state before Phase-3 CLOB HTTP post! log={ex.event_log}",
        )
        self.assertNotIn("7580402", harv.save_snapshots[0]["open_mids"])
        self.assertAlmostEqual(harv.save_snapshots[0]["live_bankroll"], 107.80, places=2)

        # T4B 4.28d $0.76 rung bumped to >= 5.0 shares ($3.80), while >5.0d T4B (5.8d) rejected!
        self.assertIn("m_t4b_76", harv._grad_tourn_active_quotes)
        self.assertGreaterEqual(harv._grad_tourn_active_quotes["m_t4b_76"]["shares"], 5.0 - 1e-6)
        self.assertNotIn("m_t4b_6d", harv._grad_tourn_active_quotes)

        # T13A routed through delta-neutral pair executor preserving BARBELL_T13A_DN_RANGE_GAMMA
        dn_quotes = [
            q for q in harv._grad_tourn_active_quotes.values() if q.get("track_id") == "T13A_DELTA_NEUTRAL_RANGE_VS_STRIKE_GAMMA_PAIR"
        ]
        self.assertEqual(len(dn_quotes), 1)
        self.assertEqual(dn_quotes[0]["live_sleeve"], "BARBELL_T13A_DN_RANGE_GAMMA")
        self.assertTrue(dn_quotes[0]["delta_neutral_pair"])

        # 2. Multi-oracle sharp contradiction veto: T12C and T10A veto synthetic single-leg tracks EVEN when an earlier fallback agrees!
        fair_cat_t12c = {
            "ts": now_ts,
            "by_track": {
                "m_syn_1": {
                    "T8A_KALSHI_EXTENDED_ESPORTS_ORACLE": (0.61, True, now_ts),  # Earlier oracle agrees with p_model=0.62
                    "T12C_META_ENSEMBLE_AND_CONTRADICTION_VETO_TRACK": (0.49, True, now_ts),  # Meta-ensemble contradicts (<= 0.54)!
                },
                "m_syn_2": {
                    "T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER": (0.44, True, now_ts),  # Sharp Pinnacle contradicts YES @ 0.52!
                },
                "m_syn_3": {
                    "T10C_KALSHI_LONGTAIL_LOWFEE_ORACLE": (0.65, True, now_ts),  # NO side: p_no = 0.35 <= 0.45 contradicts p_model=0.53!
                },
            },
        }
        v_t12c = _check_institutional_oracle_disagreement_veto(
            fair_cat_t12c, market_id="m_syn_1", track_id="T4G_ESPORTS_BO3_MATH_RV", side="YES", limit_px=0.54, p_side_model=0.62
        )
        self.assertIsNotNone(v_t12c)
        assert v_t12c is not None
        self.assertEqual(v_t12c[0], "T12C_META_ENSEMBLE_AND_CONTRADICTION_VETO_TRACK")

        v_t10a = _check_institutional_oracle_disagreement_veto(
            fair_cat_t12c, market_id="m_syn_2", track_id="T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV", side="YES", limit_px=0.52, p_side_model=0.60
        )
        self.assertIsNotNone(v_t10a)
        assert v_t10a is not None
        self.assertEqual(v_t10a[0], "T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER")

        v_t10c = _check_institutional_oracle_disagreement_veto(
            fair_cat_t12c, market_id="m_syn_3", track_id="T4I_CLOSING_HOUR_DRIFT", side="NO", limit_px=0.45, p_side_model=0.53
        )
        self.assertIsNotNone(v_t10c)
        assert v_t10c is not None
        self.assertEqual(v_t10c[0], "T10C_KALSHI_LONGTAIL_LOWFEE_ORACLE")

    def test_05_sp3_pregame_and_d1_xrp_hype_standing_r0_gates_and_xm_passive_fee_pricing(self) -> None:
        now_ts = 1_800_000_000.0
        harv = _MockHarvester(_MockPCL140Executor({}), nav_usd=135.0)
        harv.dry_run = False
        harv.enforce_pure_riskless_mode = True
        rb_gov = dict(DEFAULT_HOLISTIC_CONFIG["riskless_boxes"])
        rb_gov["strict_pure_riskless_mode"] = True
        rb_gov["standing_r0_mandate_graduation_enabled"] = True
        rb_gov["enable_xm_passive_maker_canary"] = True

        # 1. Pre-game SP3_SPORTS_CORRIDOR_DOMINANCE_BOX passes both strict live riskless gate & graduation gate with <8 shadow fills!
        cand_sp3_pregame = {
            "box_id": "XMP_SP3_NHL_1",
            "box_type": "ZERO_FEE_MAKER_ANCHOR",
            "xm_passive_maker_canary": True,
            "rule_verified": True,
            "sleeve_source": "SP3_SPORTS_CORRIDOR_DOMINANCE_BOX",
            "asset": "NHL",
            "game_start_ts": now_ts + 7200.0,
            "expiry_ts": now_ts + 18000.0,
            "in_play": False,
            "in_play_sports": False,
            "box_cost_net": 0.985,
            "leg_a_market_id": "m_sp3_a",
            "leg_b_market_id": "m_sp3_b",
            "leg_a_token_id": "t_sp3_a",
            "leg_b_token_id": "t_sp3_b",
        }
        veto_pre = check_strict_pure_riskless_candidate_gate(harv, cand_sp3_pregame, rb_gov, is_maker=True, now_ts=now_ts)
        self.assertIsNone(veto_pre, f"Pre-game SP3_SPORTS_CORRIDOR_DOMINANCE_BOX must pass strict R0 gate! got={veto_pre}")

        ok_sp3, _, rsn_sp3 = evaluate_d1_and_r0_box_graduation_gate(
            harv,
            cand_sp3_pregame,
            box_type="SPORTS_CORRIDOR",
            sleeve_src="SP3_SPORTS_CORRIDOR_DOMINANCE_BOX",
            cand_asset="NHL",
            zero_fee_box=False,
            zf_c1_merge_ok=False,
            zf1_cap=0.992,
            ft_cert_2l=False,
            by_sl_map={"SP3_SPORTS_CORRIDOR_DOMINANCE_BOX": {"wins": 2, "losses": 0, "grad8_live_promoted": False}},
            by_da_map={},
            exp_d1=set(),
            rb_gov_m=rb_gov,
            rcfg_b1={"enable_graduated_d1_box": True},
            enforce_paused_rb=True,
            riskless_only_mode=True,
            now_ts=now_ts,
        )
        self.assertTrue(ok_sp3, f"Pre-game SP3 must pass standing R0 graduation gate! rsn={rsn_sp3}")

        # In-play SP3 (game already started) AND SP3_NFL_EXACT_MARGIN_AND_KEY_NUMBER_MIDDLE MUST remain blocked!
        cand_sp3_inplay = {**cand_sp3_pregame, "game_start_ts": now_ts - 600.0, "in_play": True, "in_play_sports": True}
        veto_sp3_inplay = check_strict_pure_riskless_candidate_gate(harv, cand_sp3_inplay, rb_gov, is_maker=True, now_ts=now_ts)
        self.assertIsNotNone(veto_sp3_inplay, "In-play SP3 maker anchor MUST be blocked by strict R0 gate!")
        ok_sp3_inplay, _, _ = evaluate_d1_and_r0_box_graduation_gate(
            harv,
            cand_sp3_inplay,
            box_type="SPORTS_CORRIDOR",
            sleeve_src="SP3_SPORTS_CORRIDOR_DOMINANCE_BOX",
            cand_asset="NHL",
            zero_fee_box=False,
            zf_c1_merge_ok=False,
            zf1_cap=0.992,
            ft_cert_2l=False,
            by_sl_map={},
            by_da_map={},
            exp_d1=set(),
            rb_gov_m=rb_gov,
            rcfg_b1={"enable_graduated_d1_box": True},
            enforce_paused_rb=True,
            riskless_only_mode=True,
            now_ts=now_ts,
        )
        self.assertFalse(ok_sp3_inplay, "In-play SP3 MUST NOT pass pre-game standing R0 gate!")

        cand_sp3_nfl_em = {
            **cand_sp3_pregame,
            "sleeve_source": "SP3_NFL_EXACT_MARGIN_AND_KEY_NUMBER_MIDDLE",
        }
        veto_nfl_em = check_strict_pure_riskless_candidate_gate(harv, cand_sp3_nfl_em, rb_gov, is_maker=True, now_ts=now_ts)
        self.assertIsNotNone(veto_nfl_em, "SP3_NFL_EXACT_MARGIN_AND_KEY_NUMBER_MIDDLE MUST stay strictly blocked!")
        ok_nfl_em_grad, _, _ = evaluate_d1_and_r0_box_graduation_gate(
            harv,
            cand_sp3_nfl_em,
            box_type="SPORTS_CORRIDOR",
            sleeve_src="SP3_NFL_EXACT_MARGIN_AND_KEY_NUMBER_MIDDLE",
            cand_asset="NFL",
            zero_fee_box=False,
            zf_c1_merge_ok=False,
            zf1_cap=0.992,
            ft_cert_2l=False,
            by_sl_map={"SP3_NFL_EXACT_MARGIN_AND_KEY_NUMBER_MIDDLE": {"wins": 20, "losses": 0, "grad8_live_promoted": True}},
            by_da_map={},
            exp_d1=set(),
            rb_gov_m=rb_gov,
            rcfg_b1={"enable_graduated_d1_box": True},
            enforce_paused_rb=True,
            riskless_only_mode=True,
            now_ts=now_ts,
        )
        self.assertFalse(ok_nfl_em_grad, "SP3_NFL_EXACT_MARGIN_AND_KEY_NUMBER_MIDDLE MUST fail graduation gate even if grad8=True!")

        # 2. D1_SAME_ORACLE_DOMINANCE_BOX standing R0 authorization across XRP & HYPE + minor 1-tick inline scratch exemption
        self.assertTrue({"BTC", "ETH", "SOL", "XRP", "BNB", "DOGE", "HYPE"}.issubset(STANDING_MANDATE_D1_SAME_ORACLE_CRYPTO_ASSETS))
        scratch_rec = {
            "trade_id": "D1_WS_XRP_1796966100_17162_LEG_INLINE_UNWIND",
            "sleeve": "D1_SAME_ORACLE_DOMINANCE_BOX",
            "asset": "XRP",
            "remaining_shares": 0.0,
            "net_pnl_usd": -0.10,
            "close_reason": "D1_LEG2_MISS_INLINE_UNWIND",
        }
        self.assertTrue(is_minor_d1_full_inline_unwind_scratch(scratch_rec))
        hard_loss_rec = {
            "trade_id": "D1_WS_XRP_1796966100_17162_LEG_RESID",
            "sleeve": "D1_SAME_ORACLE_DOMINANCE_BOX",
            "asset": "XRP",
            "remaining_shares": 5.0,
            "net_pnl_usd": -2.10,
            "close_reason": "SETTLED_LOSS",
        }
        self.assertFalse(is_minor_d1_full_inline_unwind_scratch(hard_loss_rec))

        for asset_d1 in ("XRP", "HYPE"):
            ok_d1, _, rsn_d1 = evaluate_d1_and_r0_box_graduation_gate(
                harv,
                {"box_id": f"D1_LIVE_{asset_d1}_1", "asset": asset_d1, "sleeve_source": "D1_SAME_ORACLE_DOMINANCE_BOX"},
                box_type="DOMINANCE",
                sleeve_src="D1_SAME_ORACLE_DOMINANCE_BOX",
                cand_asset=asset_d1,
                zero_fee_box=False,
                zf_c1_merge_ok=False,
                zf1_cap=0.992,
                ft_cert_2l=False,
                by_sl_map={"D1_SAME_ORACLE_DOMINANCE_BOX": {"wins": 3, "losses": 0, "grad8_live_promoted": False}},
                by_da_map={asset_d1: {"wins": 1, "losses": 0, "legging_adjusted_pnl_t1000_usd": 1.2}},
                exp_d1={"XRP", "BNB", "DOGE", "HYPE"},
                rb_gov_m=rb_gov,
                rcfg_b1={"enable_graduated_d1_box": True, "enable_exp_d1_bridge": True},
                enforce_paused_rb=True,
                riskless_only_mode=True,
                now_ts=now_ts,
            )
            self.assertTrue(ok_d1, f"D1_SAME_ORACLE_DOMINANCE_BOX ({asset_d1}) must pass standing R0 gate! rsn={rsn_d1}")

        for sl_xm in (
            "SP3_SPORTS_CORRIDOR_DOMINANCE_BOX",
            "B3_BARRIER_MONO_BOX",
            "CM_B3_PYTH_BARRIER_BOX",
            "SP1_NBA_ZERO_FEE_BOX",
        ):
            self.assertIn(sl_xm, XM_PASSIVE_MAKER_CANARY_SLEEVES)

    def test_06_d1_zero_ask_synth_split_fast_fail_congested_0999_wall_20s_release_and_r0_hot_reload(self) -> None:
        now_ts = 1_800_000_000.0
        # 1. D1_WS_HYPE (mkt=7721058) V2 20-byte zero-padded conditionId + direct=None + pre_split_held=False -> FAST FAIL before splitPosition!
        v2_padded_cid = "0x012f8028e74c55fa55310fe9b264d947e6000000000000000000000000000000"
        v1_full_cid = "0x9f3b8c28e74c55fa55310fe9b264d947e6123456789abcdef0123456789abcde"
        ok_v2, _ = is_ctf_v1_onchain_split_eligible(condition_id=v2_padded_cid)
        self.assertFalse(ok_v2, "20-byte zero-padded Protocol V2 conditionId MUST fail CTF V1 splitPosition eligibility!")
        ok_v3, _ = is_ctf_v1_onchain_split_eligible(condition_id=v1_full_cid, order_version=3)
        self.assertFalse(ok_v3)
        ok_nr, _ = is_ctf_v1_onchain_split_eligible(condition_id=v1_full_cid, neg_risk=True)
        self.assertFalse(ok_nr)
        ok_unver_za, _ = is_ctf_v1_onchain_split_eligible(condition_id=v1_full_cid, require_verified_for_zero_ask=True)
        self.assertFalse(ok_unver_za, "Zero-ask live synth split without explicit ctf_v1_split_verified=True MUST fail closed!")
        ok_ver_v1, _ = is_ctf_v1_onchain_split_eligible(
            condition_id=v1_full_cid, ctf_v1_split_verified=True, require_verified_for_zero_ask=True
        )
        self.assertTrue(ok_ver_v1)

        empty_ask_bk = V8NormalizedBook(token_id="hype_l2_yes", bids=((0.12, 50.0),), asks=())
        opp_bid_bk = V8NormalizedBook(token_id="hype_l2_no", bids=((0.86, 50.0),), asks=((0.88, 50.0),))
        crypto_fee = FeeScheduleSpec(fee_type="crypto_fees", rate=0.072, exponent=1.0, fees_enabled=True)

        # pre_split_held=False + ctf_v1_split_eligible=False -> UNFILLABLE (zero splitPosition attempt!)
        q_blocked = evaluate_binary_synth_acquisition_route(
            market_id="7721058",
            target_side="YES",
            target_book=empty_ask_bk,
            opp_book=opp_bid_bk,
            fee_spec=crypto_fee,
            shares=6.0,
            pre_split_held=False,
            ctf_v1_split_eligible=False,
            min_opp_bid_depth_mult=1.5,
            max_synth_unit_cost=0.20,
        )
        self.assertEqual(q_blocked.recommended_route, "UNFILLABLE")

        # Thin opposite bid depth (< 1.5x * 6 = 9 sh) when pre_split_held=False -> UNFILLABLE even if ctf_v1_split_eligible=True!
        thin_opp_bk = V8NormalizedBook(token_id="hype_l2_no", bids=((0.86, 7.0),), asks=((0.88, 50.0),))
        q_thin = evaluate_binary_synth_acquisition_route(
            market_id="7721058",
            target_side="YES",
            target_book=empty_ask_bk,
            opp_book=thin_opp_bk,
            fee_spec=crypto_fee,
            shares=6.0,
            pre_split_held=False,
            ctf_v1_split_eligible=True,
            min_opp_bid_depth_mult=1.5,
            max_synth_unit_cost=0.20,
        )
        self.assertEqual(q_thin.recommended_route, "UNFILLABLE")

        # Box cost > max_box_unit_cost (0.85 + ~0.151 > 0.985) -> live_eligible=False!
        leg1_bk = V8NormalizedBook(token_id="hype_l1", bids=((0.83, 50.0),), asks=((0.85, 50.0),))
        leg1_opp = V8NormalizedBook(token_id="hype_l1_opp", bids=((0.14, 50.0),), asks=((0.16, 50.0),))
        box_over_cap = upgrade_two_leg_box_with_synth_routing(
            box_id="D1_WS_HYPE_1796985000_21058",
            leg_a_market_id="7721057",
            leg_a_side="YES",
            leg_a_target_book=leg1_bk,
            leg_a_opp_book=leg1_opp,
            leg_a_fee=crypto_fee,
            leg_b_market_id="7721058",
            leg_b_side="YES",
            leg_b_target_book=empty_ask_bk,
            leg_b_opp_book=opp_bid_bk,
            leg_b_fee=crypto_fee,
            shares=6.0,
            leg_a_pre_split_held=False,
            leg_b_pre_split_held=False,
            leg_a_ctf_v1_split_eligible=True,
            leg_b_ctf_v1_split_eligible=True,
            min_unsplit_opp_depth_mult=1.5,
            max_box_unit_cost=0.985,
        )
        self.assertFalse(box_over_cap.live_eligible)

        # End-to-end Harvester hook: evaluate_d1_box_synth_split_upgrade & execute_d1_box_with_synth_split_router issue 0 split calls on V2 zero-ask leg!
        raw_l1 = _raw_book("hype_l1", 0.80, 0.81, bid_sz=50.0, ask_sz=50.0, ts=now_ts)
        raw_l1_opp = _raw_book("hype_l1_opp", 0.18, 0.20, bid_sz=50.0, ask_sz=50.0, ts=now_ts)
        raw_l2_empty = {"asset_id": "hype_l2_yes", "bids": [{"price": "0.1200", "size": "50.00"}], "asks": [], "_ws_ts": now_ts}
        raw_l2_opp = _raw_book("hype_l2_no", 0.87, 0.89, bid_sz=50.0, ask_sz=50.0, ts=now_ts)
        ex_d1 = _MockPCL140Executor(
            {"hype_l1": raw_l1, "hype_l1_opp": raw_l1_opp, "hype_l2_yes": raw_l2_empty, "hype_l2_no": raw_l2_opp}
        )
        harv_d1 = _MockHarvester(ex_d1, nav_usd=135.0)
        cand_hype = {
            "box_id": "D1_WS_HYPE_1796985000_21058",
            "sleeve_source": "D1_SAME_ORACLE_DOMINANCE_BOX",
            "asset": "HYPE",
            "enable_synth_split_router_dry_run": True,
            "leg_a_condition_id": v1_full_cid,
            "leg_b_condition_id": v2_padded_cid,
            "leg_a_token_id": "hype_l1",
            "leg_b_token_id": "hype_l2_yes",
            "leg_a_side": "UP",
            "leg_b_side": "DOWN",
            "leg_a_fee_rate": 0.072,
            "leg_b_fee_rate": 0.072,
        }
        upg = evaluate_d1_box_synth_split_upgrade(
            harv_d1,
            s1={
                "candidate_box": cand_hype,
                "m_a": "7721057",
                "m_b": "7721058",
                "tok_a": "hype_l1",
                "tok_b": "hype_l2_yes",
                "fr_a": 0.072,
                "fr_b": 0.072,
                "now_ts": now_ts,
            },
            s2={"need_books": True, "need_sep_opp": True, "opp_a": "hype_l1_opp", "opp_b": "hype_l2_no", "target_budget": 12.0},
            bk_a=raw_l1,
            bk_b=raw_l2_empty,
            bk_oa=raw_l1_opp,
            bk_ob=raw_l2_opp,
            live_walk_cap=0.985,
            direct_filled=False,
        )
        self.assertIsNone(upg, "V2 condition with direct=None & pre_split_held=False MUST abort before generating synth split plan!")
        self.assertEqual(len(ex_d1.split_calls), 0)

        # Even if a stale plan reaches execute_d1_box_with_synth_split_router, pre-flight aborts before splitPosition or Leg 1!
        exec_abort = execute_d1_box_with_synth_split_router(
            harv_d1,
            {
                "_synth_route_plan": {
                    "box_id": "D1_WS_HYPE_1796985000_21058",
                    "q_int": 6,
                    "live_walk_cap": 0.985,
                    "direct_fallback_ok": False,
                    "legs": [
                        {
                            "idx": 1,
                            "mkt": "7721057",
                            "cid": v1_full_cid,
                            "tok": "hype_l1",
                            "opp": "hype_l1_opp",
                            "side": "YES",
                            "route": SimpleNamespace(
                                recommended_route="DIRECT_ASK",
                                effective_unit_cost=0.81,
                                direct_unit_cost=0.81,
                            ),
                            "fr": 0.072,
                            "fe": 1.0,
                        },
                        {
                            "idx": 2,
                            "mkt": "7721058",
                            "cid": v2_padded_cid,
                            "tok": "hype_l2_yes",
                            "opp": "hype_l2_no",
                            "side": "YES",
                            "route": SimpleNamespace(
                                recommended_route="SYNTH_SPLIT_SELL",
                                effective_unit_cost=0.151275,
                                direct_unit_cost=None,
                            ),
                            "fr": 0.072,
                            "fe": 1.0,
                        },
                    ],
                }
            },
        )
        self.assertFalse(exec_abort.get("success", True))
        self.assertEqual(len(ex_d1.split_calls), 0, "Zero splitPosition calls allowed on V2 condition!")
        self.assertEqual(len(ex_d1.snipe_calls), 0, "Zero Leg-1 snipe calls allowed when Leg-2 synth split is ineligible!")

        # 2. $0.9990 Mega-Wall (20,005 sh @ $0.9990, best_ask=$1.00): pre-entry skip AND <=20s buried fast release!
        bk_wall_0999 = {
            "minimum_tick_size": "0.001",
            "bids": [
                {"price": "0.999", "size": "20005.0"},
                {"price": "0.980", "size": "50.0"},
            ],
            "asks": [{"price": "1.000", "size": "500.0"}],
        }
        bk_opp_dead = {"minimum_tick_size": "0.001", "bids": [], "asks": [{"price": "0.020", "size": "500.0"}]}
        cand_bond1 = {
            "box_id": "FT_BOND1_WALL_TEST",
            "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
            "p_model": 0.9995,
            "min_maker_edge": 0.002,
            "expiry_ts": now_ts + 1800.0,
            "_posted_mono": 100.0,
        }
        skip_rsn, _, _, _, _ = eval_sll_fresh_book_and_peg(
            bk_wall_0999,
            bk_opp_dead,
            cand_bond1,
            anc_bid_px=0.980,
            min_rb=0.950,
            max_rb=0.998,
            max_opp=0.020,
            budget=15.0,
            tk_wf=0.001,
            real_clob_sll=True,
            enforce_b1_v53=True,
            is_mlk1=False,
            is_s2_mkr=False,
            repost_n_in=0,
            b1_q_cap=500.0,
        )
        self.assertIsNotNone(skip_rsn)
        self.assertIn("CONGESTED_0999_WALL", str(skip_rsn))

        # Resting $0.980 bid outbid by 20,005 sh @ $0.9990 with max_rb=0.998 (zero profitable repeg room):
        # At 16.0s buried (<= 20.0s! previously trapped 467.6s!), eval_sll_live_book_poll evicts immediately!
        with mock.patch("time.monotonic", return_value=125.0):
            act_poll, _, _, rsn_poll = eval_sll_live_book_poll(
                bk_opp_dead,
                bk_wall_0999,
                dict(cand_bond1, v8_evict_congested_0999=False),
                posted_px=0.980,
                min_rb=0.950,
                max_rb=0.998,
                max_opp=0.020,
                tk_wf=0.001,
                enforce_b1_v53=True,
                is_s2_mkr=False,
                repost_n_in=0,
                b1_q_cap=500.0,
                b1_buried_s=480.0,
                exp_ts=now_ts + 1800.0,
                buried_since_mono=109.0,  # 16.0s elapsed (<= 20.0s!)
            )
        self.assertIn(act_poll, ("BURIED", "CANCEL", "EVICT"), f"Expected fast <=20s release on CONGESTED_0999_WALL, got {act_poll}:{rsn_poll}")
        self.assertIn("0999", str(rsn_poll).upper())

        # 3. Holistic strategy governance hot-reload accepts [0.005, 0.35] for R0_* / BARBELL_R0_* while rejecting >0.15 for non-R0!
        merged_r0 = _deep_merge_validated(
            DEFAULT_HOLISTIC_CONFIG,
            {
                "riskless_boxes": {
                    "barbell_t4b_maker_max_tte_days": 5.0,
                    "barbell_dn_smile_max_tte_days": 5.0,
                    "barbell_track_nav_pct_overrides": {
                        "R0_01_CRYPTO_STRICT_STRIKE_LADDER_DOMINANCE": 0.25,
                        "R0_44_HEDGED_LP_REWARD_COMPLETE_SET_SHIELD": 0.35,
                        "BARBELL_R0_16_WX_2LEG_NO_BOX": 0.15,
                    },
                }
            },
        )
        self.assertAlmostEqual(
            merged_r0["riskless_boxes"]["barbell_track_nav_pct_overrides"]["R0_01_CRYPTO_STRICT_STRIKE_LADDER_DOMINANCE"],
            0.25,
            places=4,
        )
        self.assertAlmostEqual(
            merged_r0["riskless_boxes"]["barbell_track_nav_pct_overrides"]["R0_44_HEDGED_LP_REWARD_COMPLETE_SET_SHIELD"],
            0.35,
            places=4,
        )

        for non_r0_key in ("T4C_MIDRANGE_DERIBIT_IV_SKEW", "SP3_NFL_EXACT_MARGIN_AND_KEY_NUMBER_MIDDLE"):
            with self.assertRaises(ValueError):
                _deep_merge_validated(
                    DEFAULT_HOLISTIC_CONFIG,
                    {"riskless_boxes": {"barbell_track_nav_pct_overrides": {non_r0_key: 0.25}}},
                )

        with tempfile.TemporaryDirectory() as tmp:
            cfg_p = Path(tmp) / "strategy.json"
            ov_p = Path(tmp) / "overlay.json"
            base_doc = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
            base_doc.setdefault("riskless_boxes", {}).setdefault("barbell_track_nav_pct_overrides", {})[
                "R0_01_CRYPTO_STRICT_STRIKE_LADDER_DOMINANCE"
            ] = 0.25
            base_doc["riskless_boxes"]["barbell_track_nav_pct_overrides"]["R0_44_HEDGED_LP_REWARD_COMPLETE_SET_SHIELD"] = 0.35
            cfg_p.write_text(json.dumps(base_doc), encoding="utf-8", newline="\n")
            ov_p.write_text("{}", encoding="utf-8", newline="\n")
            mgr = HotReloadConfigManager(config_path=cfg_p, overlay_path=ov_p, poll_interval_sec=0.01)
            self.assertEqual(mgr.rejected_reload_count, 0)
            self.assertAlmostEqual(
                mgr.snapshot["riskless_boxes"]["barbell_track_nav_pct_overrides"]["R0_01_CRYPTO_STRICT_STRIKE_LADDER_DOMINANCE"],
                0.25,
                places=4,
            )

        # 4. Pure LF (\n, 0 \r\n) across PCL-140 touched modules & this test file
        for rel in (
            "src/polymarket_research/r0_shadow_tournament_models.py",
            "scripts/barbell_shadow_arena.py",
            "src/polymarket_research/tournament_graduation_evaluator.py",
            "src/polymarket_research/graduated_tournament_live_executor.py",
            "src/polymarket_research/stage_c_zero_loss_velocity.py",
            "src/polymarket_research/v8_profit_maximization_engines.py",
            "src/polymarket_research/riskless_protocol_v2_expansion.py",
            "src/polymarket_research/holistic_strategy_governance.py",
            TEST_REL,
        ):
            raw = (REPO_ROOT / rel).read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF detected in {rel}")


if __name__ == "__main__":
    unittest.main()
