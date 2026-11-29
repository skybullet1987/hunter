"""
DOMINUS v8.0 — Track 2A Deep QA & Regression Suite (`tests/test_v8_harvester_and_executor_qa.py`)

Covers deterministic bug fixes and safety invariants across:
  1. `v6_restriction_and_capital_allocator.py`:
     - `CapitalReservationLedger` orphan leak & double-reservation prevention (`reserve_on_accept=True` ->
       CLOB `order_id != cand_id` promotion & cancellation/settlement cleanup, plus `temporary_candidate_reservation`
       exception rollback and `expire_stale_reservations`).
     - `build_harvester_hierarchical_risk_budget` dynamic hot-reload when `paused_riskless_sleeves` or
       `harvester._riskless_boxes_cfg` changes at runtime, while honoring custom explicit instances.
  2. `polymarket_ws_streams.py` & `v7_ms_shedding_engine.py`:
     - `PolymarketPerpsLeadLagStream` prevailing step-function reference price across quiet-book intervals
       (`> window_ms` quiet book followed by single-tick adverse jump fires `_on_adverse_tick` and
       `get_adverse_velocity_bps` / `should_precancel_binary_maker`, ages out cleanly, and ignores stale reconnects).
     - `PolymarketClobMarketWsTracker.get_numeric_book` `rx_mono`, `bids_num`/`asks_num`, and `minimum_tick_size`
       propagation into `PreSignDeadOpportunityShedder` (`STALE_WS_BOOK` detection).
  3. `net_alpha_opportunity_engine.py`:
     - `publish_global_positions_shm` / `read_global_positions_shm` `_SHM_READ_CACHE` invalidation, `_orjson.loads`
       round-trip verification, and caller mutation isolation.
  4. `polymarket_live_harvester.py`:
     - `save_state()` crash-proof RFC-8259 serialization across `Decimal`, `set`, `frozenset`, `deque`,
       custom `@dataclass`, `Enum`, `Path`, tuple-keyed dicts, `NaN`, and `Inf` under both `orjson` and stdlib `json`.
  5. `polymarket_live_executor.py` & `riskless_protocol_v2_expansion.py`:
     - Protection against `0.991` vs `0.01` tick-size cache poisoning in `prewarm_token_market_cache`
       (`_clob_400_tick_until` / `_enforced_tick_override_until`) and `eval_sll_live_book_poll`
       (`minimum_tick_size = "0.01"`).
  6. `stage_c_zero_loss_velocity.py`, `polymarket_live_harvester.py` & `riskless_protocol_v2_expansion.py`:
     - `Family-L` (`FAMILY_L_MAKER_FOK_ENVELOPE` / `V7_FAMILY_L_MAKER_FOK_ENVELOPE`) strict live firewall vs
       legitimate `C1`/`D1`/`CAL1`/`COND1`/`BOND1`/`MKR_LOCK1`/`NR_M1`/`NR2`/`Stage C` allowlist.
     - Reconciled-NAV invariants (`15%` event cap excluding frozen `KMIA` cost basis, `$30` riskless ruin floor
       decoupled from `$62` directional halt, and `< $500` `>= 3`-leg sequential CLOB quarantine).
"""

from __future__ import annotations

import asyncio
from collections import deque
from dataclasses import dataclass
from decimal import Decimal
from enum import Enum
import json
from pathlib import Path
import sys
import tempfile
import time
from types import SimpleNamespace
import unittest
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: F401

import src.polymarket_research.net_alpha_opportunity_engine as nao_mod
import src.polymarket_research.polymarket_live_harvester as harv_mod
from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER
from src.polymarket_research.polymarket_live_executor import PolymarketLiveExecutor
from src.polymarket_research.polymarket_live_harvester import (
    EmergencyRiskController,
    PolymarketLiveHarvester,
)
from src.polymarket_research.polymarket_ws_streams import (
    PolymarketClobMarketWsTracker,
    PolymarketPerpsLeadLagStream,
)
from src.polymarket_research.riskless_protocol_v2_expansion import (
    check_per_event_concentration_cap,
    compute_reconciled_concentration_nav_usd,
    eval_sll_live_book_poll,
)
from src.polymarket_research.stage_c_zero_loss_velocity import (
    check_strict_pure_riskless_candidate_gate,
)
from src.polymarket_research.v6_restriction_and_capital_allocator import (
    CapitalReservationLedger,
    HierarchicalRiskBudgetConfig,
    SleeveRiskConfig,
    build_harvester_hierarchical_risk_budget,
    evaluate_candidate_v6_cwce_and_reservation,
    release_harvester_candidate_reservation,
    sync_harvester_capital_reservation_ledger,
    temporary_candidate_reservation,
)
from src.polymarket_research.v7_ms_shedding_engine import PreSignDeadOpportunityShedder


class _SampleStateEnum(Enum):
    LOCKED = "LOCKED_MODE"


@dataclass
class _SamplePositionMeta:
    venue: str
    edge_bps: float


class TestV8HarvesterAndExecutorQA(unittest.TestCase):
    """Comprehensive v8.0 Track 2A regression suite."""

    def test_capital_reservation_ledger_no_orphan_leak_or_double_reservation(self) -> None:
        """Verifies `reserve_on_accept=True` neither double-reserves on order_id!=cand_id nor leaks on cancel/exception."""
        harv = SimpleNamespace(
            _last_known_collateral=50.0,
            live_bankroll=50.0,
            dry_run=False,
            active_positions={},
            pending_entry_intents={},
            _active_maker_orders={},
            _prepost_sll_events={},
            _riskless_boxes_cfg={"paused_riskless_sleeves": []},
        )
        t0 = 1763200000.0

        # 1. Pre-trade reservation under candidate_id="BOX_123" ($4.50)
        res = evaluate_candidate_v6_cwce_and_reservation(
            harv,
            {
                "candidate_id": "BOX_123",
                "market_id": "910001",
                "token_id": "tok_yes_910001",
                "asset": "BTC",
                "sleeve_source": "C1_BINARY_COMPLETE_SET",
                "box_type": "COMPLETE_SET",
                "is_same_condition_mergeable_box": True,
            },
            requested_notional_usd=4.50,
            now_ts=t0,
            reserve_on_accept=True,
        )
        self.assertTrue(res["allowed"], res["reason"])
        ledger = harv._capital_reservation_ledger
        self.assertAlmostEqual(ledger.total_reserved_cash_usd, 4.50, places=4)
        self.assertEqual([r.reservation_id for r in ledger.active_records], ["BOX_123"])

        # 2. Order lands in pending_entry_intents under CLOB order_id="0xord1" != "BOX_123"
        harv.pending_entry_intents["0xord1"] = {
            "market_id": "910001",
            "token_id": "tok_yes_910001",
            "asset": "BTC",
            "sleeve_source": "C1_BINARY_COMPLETE_SET",
            "notional_usd": 4.50,
            "is_same_condition_mergeable_box": True,
        }
        sync_harvester_capital_reservation_ledger(harv, now_ts=t0 + 0.05)
        self.assertEqual([r.reservation_id for r in ledger.active_records], ["0xord1"])
        self.assertAlmostEqual(ledger.total_reserved_cash_usd, 4.50, places=4)
        self.assertAlmostEqual(ledger.available_deployable_cash_usd, 45.50, places=4)

        # 3. Order cancels/settles and leaves pending_entry_intents -> zero leaked reservation remains
        harv.pending_entry_intents.clear()
        sync_harvester_capital_reservation_ledger(harv, now_ts=t0 + 1.0)
        self.assertEqual(ledger.active_records, [])
        self.assertAlmostEqual(ledger.total_reserved_cash_usd, 0.0, places=4)
        self.assertAlmostEqual(ledger.available_deployable_cash_usd, 50.0, places=4)

        # 4. Exception path inside temporary_candidate_reservation rolls back immediately while protecting inflight sync
        cand_exc = {
            "candidate_id": "BOX_EXC_99",
            "market_id": "910002",
            "token_id": "tok_yes_910002",
            "asset": "ETH",
            "sleeve_source": "C1_BINARY_COMPLETE_SET",
            "box_type": "COMPLETE_SET",
            "is_same_condition_mergeable_box": True,
        }
        with self.assertRaises(RuntimeError):
            with temporary_candidate_reservation(
                harv, cand_exc, requested_notional_usd=6.25, now_ts=t0 + 2.0
            ) as v_in:
                self.assertTrue(v_in["allowed"])
                # Nested sync while inflight MUST preserve BOX_EXC_99
                sync_harvester_capital_reservation_ledger(harv, now_ts=t0 + 2.01)
                self.assertAlmostEqual(ledger.total_reserved_cash_usd, 6.25, places=4)
                raise RuntimeError("simulated CLOB HTTP timeout")
        self.assertEqual(ledger.active_records, [])
        self.assertAlmostEqual(ledger.total_reserved_cash_usd, 0.0, places=4)

        # 5. Standalone ledger TTL expiry cleans up stale PENDING reservations
        standalone = CapitalReservationLedger(total_wallet_cash_usd=40.0)
        ok_s, _, _ = standalone.reserve_order(
            reservation_id="STALE_1",
            market_id="M1",
            instrument_id="T1",
            family_code="F1",
            sleeve_name="C1_BINARY_COMPLETE_SET",
            requested_notional_usd=5.0,
            now_ts=100.0,
        )
        self.assertTrue(ok_s)
        expired = standalone.expire_stale_reservations(max_age_sec=10.0, now_ts=115.0)
        self.assertEqual(expired, ["STALE_1"])
        self.assertAlmostEqual(standalone.total_reserved_cash_usd, 0.0, places=4)

    def test_hierarchical_risk_budget_hot_reload_and_custom_override(self) -> None:
        """Verifies auto-built risk budgets hot-reload governance sleeve pauses while honoring custom overrides."""
        harv = SimpleNamespace(
            _last_known_collateral=100.0,
            live_bankroll=100.0,
            dry_run=False,
            active_positions={},
            pending_entry_intents={},
            _active_maker_orders={},
            _prepost_sll_events={},
            _riskless_boxes_cfg={"paused_riskless_sleeves": []},
        )
        cfg1 = build_harvester_hierarchical_risk_budget(harv)
        self.assertNotIn("BOND1_UMA_RESOLUTION_CARRY", cfg1.sleeve_configs)

        # Hot-reload pauses BOND1_UMA_RESOLUTION_CARRY on harvester._riskless_boxes_cfg
        harv._riskless_boxes_cfg = {"paused_riskless_sleeves": ["BOND1_UMA_RESOLUTION_CARRY"]}
        cfg2 = build_harvester_hierarchical_risk_budget(harv)
        self.assertIsNot(cfg1, cfg2)
        self.assertFalse(cfg2.sleeve_configs["BOND1_UMA_RESOLUTION_CARRY"].enabled)

        chk_paused = evaluate_candidate_v6_cwce_and_reservation(
            harv,
            {
                "candidate_id": "BOND1_HOT_PAUSE",
                "market_id": "920001",
                "token_id": "tok_b1",
                "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
            },
            requested_notional_usd=5.0,
            now_ts=1763200100.0,
        )
        self.assertFalse(chk_paused["allowed"])
        self.assertIn("SLEEVE_DISABLED_BY_RISK_CONFIG:BOND1_UMA_RESOLUTION_CARRY", chk_paused["reason"])

        # Explicit custom assignment on harvester must NOT be overwritten when rb_cfg is None
        custom_cfg = HierarchicalRiskBudgetConfig(
            sleeve_configs={"CUSTOM_PAUSED": SleeveRiskConfig(sleeve_name="CUSTOM_PAUSED", enabled=False)},
            default_market_max_nav_pct=0.15,
        )
        harv.hierarchical_risk_budget_config = custom_cfg
        self.assertIs(build_harvester_hierarchical_risk_budget(harv), custom_cfg)

        # Explicit rb_cfg parameter always builds fresh from rb_cfg
        explicit_cfg = build_harvester_hierarchical_risk_budget(
            harv, rb_cfg={"paused_riskless_sleeves": ["EXPLICIT_ONLY"]}
        )
        self.assertFalse(explicit_cfg.sleeve_configs["EXPLICIT_ONLY"].enabled)

    def test_perps_lead_lag_stream_quiet_book_single_tick_jump_and_aging(self) -> None:
        """Verifies single-tick adverse jumps after >window_ms quiet book fire callbacks and velocity checks."""
        fired_events = []
        perps = PolymarketPerpsLeadLagStream(
            on_adverse_tick=lambda sym, vel, mid, ts: fired_events.append((sym, vel, mid, ts)),
            adverse_trigger_bps=8.0,
            adverse_trigger_window_ms=50.0,
        )
        t0 = 1763201000.0
        # Initial quote, then 150ms quiet book (> 50ms window), then single-tick -25 bps drop
        self.assertTrue(
            perps.process_ws_frame(
                {"symbol": "BTC-PERP", "bestBid": 100000.0, "bestAsk": 100000.0, "timestamp": t0 * 1000.0},
                now_ts=t0,
            )
        )
        t1 = t0 + 0.150
        self.assertTrue(
            perps.process_ws_frame(
                {"symbol": "BTC-PERP", "bestBid": 99750.0, "bestAsk": 99750.0, "timestamp": t1 * 1000.0},
                now_ts=t1,
            )
        )
        self.assertEqual(len(fired_events), 1)
        self.assertEqual(fired_events[0][0], "BTC")
        self.assertAlmostEqual(fired_events[0][1], -25.0, places=2)

        vel_50ms = perps.get_adverse_velocity_bps("BTC", window_ms=50.0, now_ts=t1)
        self.assertIsNotNone(vel_50ms)
        self.assertAlmostEqual(float(vel_50ms), -25.0, places=2)
        self.assertTrue(
            perps.should_precancel_binary_maker("BTC", "UP", threshold_bps=8.0, window_ms=50.0, now_ts=t1)
        )
        self.assertFalse(
            perps.should_precancel_binary_maker("BTC", "DOWN", threshold_bps=8.0, window_ms=50.0, now_ts=t1)
        )

        # 200ms later at the same flat price, the earlier jump has aged out -> 0.0 bps
        t2 = t1 + 0.200
        perps.process_ws_frame(
            {"symbol": "BTC-PERP", "bestBid": 99750.0, "bestAsk": 99750.0, "timestamp": t2 * 1000.0},
            now_ts=t2,
        )
        self.assertEqual(len(fired_events), 1)
        self.assertAlmostEqual(float(perps.get_adverse_velocity_bps("BTC", window_ms=50.0, now_ts=t2)), 0.0, places=4)

        # Reconnect after >15s silence must NOT compare against stale pre-disconnect price
        t3 = t2 + 20.0
        perps.process_ws_frame(
            {"symbol": "BTC-PERP", "bestBid": 101000.0, "bestAsk": 101000.0, "timestamp": t3 * 1000.0},
            now_ts=t3,
        )
        self.assertEqual(len(fired_events), 1)
        self.assertIsNone(perps.get_adverse_velocity_bps("BTC", window_ms=50.0, now_ts=t3))

    def test_ws_numeric_book_rx_mono_propagates_to_presign_shedder(self) -> None:
        """Verifies `get_numeric_book` exposes `rx_mono` & `minimum_tick_size` so `PreSignDeadOpportunityShedder` catches stale books."""
        tracker = PolymarketClobMarketWsTracker()
        tok_a = "tok_ws_num_a"
        tok_b = "tok_ws_num_b"
        now_m = time.monotonic()
        with tracker._lock:
            tracker._ws_connected = True
            tracker._connected_since_mono = now_m - 30.0
            tracker._last_ws_rx_mono = now_m
            tracker._desired_tokens.update({tok_a, tok_b})
            tracker._snapshot_tokens.update({tok_a, tok_b})
            tracker._raw_levels[tok_a] = ({0.47: 25.0}, {0.48: 25.0})
            tracker._raw_levels[tok_b] = ({0.47: 25.0}, {0.48: 25.0})
            tracker._dirty_tokens.update({tok_a, tok_b})
            tracker._tick_sizes[tok_a] = "0.01"
            # tok_a received 1.2s ago (within quiet-book 120s window, but > 500ms shedder max_book_age_ms)
            tracker._last_rx_by_aid[tok_a] = now_m - 1.20
            tracker._last_rx_by_aid[tok_b] = now_m - 0.05

        nb_a = tracker.get_numeric_book(tok_a, max_age_sec=2.0)
        nb_b = tracker.get_numeric_book(tok_b, max_age_sec=2.0)
        self.assertIsNotNone(nb_a)
        self.assertIsNotNone(nb_b)
        assert nb_a is not None and nb_b is not None
        self.assertIn("rx_mono", nb_a)
        self.assertEqual(nb_a.get("minimum_tick_size"), "0.01")

        shedder = PreSignDeadOpportunityShedder(default_max_book_age_ms=500.0)
        dec_stale = shedder.evaluate_two_leg_box(
            nb_a,
            nb_b,
            min_shares=10.0,
            max_book_age_ms=500.0,
        )
        self.assertTrue(dec_stale.shed)
        self.assertEqual(dec_stale.reason, "STALE_WS_BOOK")

        # Refresh tok_a -> fresh book passes shedder
        with tracker._lock:
            tracker._last_rx_by_aid[tok_a] = time.monotonic()
        nb_a_fresh = tracker.get_numeric_book(tok_a, max_age_sec=2.0)
        dec_ok = shedder.evaluate_two_leg_box(
            nb_a_fresh,
            nb_b,
            min_shares=10.0,
            max_book_age_ms=500.0,
        )
        self.assertFalse(dec_ok.shed, dec_ok.reason)

    def test_shm_positions_cache_roundtrip_and_caller_isolation(self) -> None:
        """Verifies `_SHM_READ_CACHE` pre-warms same-process reads, parses cold reads via `_orjson.loads`, and isolates caller mutations."""
        with tempfile.TemporaryDirectory() as td:
            shm_file = Path(td) / "pm_global_positions.json"
            loads_counter = {"n": 0}
            real_oj = nao_mod._orjson

            class _ProxyOrjson:
                def dumps(self, obj):
                    return real_oj.dumps(obj) if real_oj is not None else json.dumps(obj).encode("utf-8")

                def loads(self, b):
                    loads_counter["n"] += 1
                    return real_oj.loads(b) if real_oj is not None else json.loads(b.decode("utf-8"))

            with (
                mock.patch.object(nao_mod, "_global_positions_shm_path", return_value=shm_file),
                mock.patch.object(nao_mod, "_orjson", _ProxyOrjson()),
            ):
                nao_mod._SHM_READ_CACHE.clear()
                ok = nao_mod.publish_global_positions_shm(
                    "live_harvester",
                    [{"trade_id": "T1", "sleeve": "C1", "asset": "BTC", "side": "YES", "notional_usd": 9.85}],
                )
                self.assertTrue(ok)
                # Same-process publish pre-warms cache (0 loads) and isolates caller mutations
                r1 = nao_mod.read_global_positions_shm()
                self.assertEqual(loads_counter["n"], 0)
                self.assertEqual(len(r1["daemons"]["live_harvester"]["positions"]), 1)
                r1["daemons"]["live_harvester"]["positions"].clear()
                r2 = nao_mod.read_global_positions_shm()
                self.assertEqual(len(r2["daemons"]["live_harvester"]["positions"]), 1)

                # Cross-process / cold read parses via _orjson.loads and caches subsequent stat reads
                nao_mod._SHM_READ_CACHE.clear()
                r3 = nao_mod.read_global_positions_shm()
                self.assertEqual(loads_counter["n"], 1)
                self.assertEqual(len(r3["daemons"]["live_harvester"]["positions"]), 1)
                _ = nao_mod.read_global_positions_shm()
                self.assertEqual(loads_counter["n"], 1)

    def test_harvester_save_state_handles_decimal_set_dataclass_and_nan_strictly(self) -> None:
        """Verifies `save_state()` never crashes or emits non-RFC-8259 NaN/Infinity tokens under orjson or stdlib json."""
        with tempfile.TemporaryDirectory() as td:
            st_path = Path(td) / "live_harvester_state.json"
            harv = PolymarketLiveHarvester(dry_run=True)
            harv.state_file = st_path
            harv._last_known_collateral = 263.86
            harv.active_positions["EXOTIC_POS_1"] = {
                "trade_id": "EXOTIC_POS_1",
                "notional_usd": Decimal("12.3450"),
                "tags": {"c1", "mergeable"},
                "frozen_tags": frozenset({"zero_loss"}),
                "recent_fills": deque([Decimal("6.1725"), Decimal("6.1725")]),
                "mode_enum": _SampleStateEnum.LOCKED,
                "meta_dc": _SamplePositionMeta(venue="polymarket", edge_bps=42.5),
                "artifact_path": Path("/tmp/box_proof.json"),
                "tuple_key_map": {("BTC", "UP"): 1},
                "nan_metric": float("nan"),
                "inf_metric": float("inf"),
            }

            # 1. With native _orjson enabled
            harv.save_state()
            raw_txt_1 = st_path.read_text(encoding="utf-8")
            parsed_1 = json.loads(
                raw_txt_1,
                parse_constant=lambda c: (_ for _ in ()).throw(ValueError(f"Invalid JSON token: {c}")),
            )
            pos_1 = parsed_1["active_positions"]["EXOTIC_POS_1"]
            self.assertAlmostEqual(pos_1["notional_usd"], 12.345, places=4)
            self.assertEqual(sorted(pos_1["tags"]), ["c1", "mergeable"])
            self.assertEqual(pos_1["mode_enum"], "LOCKED_MODE")
            self.assertEqual(pos_1["meta_dc"]["venue"], "polymarket")
            self.assertIsNone(pos_1["nan_metric"])
            self.assertIsNone(pos_1["inf_metric"])

            # 2. With _orjson forced to None (stdlib json fallback)
            with mock.patch.object(harv_mod, "_orjson", None):
                harv.save_state()
            raw_txt_2 = st_path.read_text(encoding="utf-8")
            parsed_2 = json.loads(
                raw_txt_2,
                parse_constant=lambda c: (_ for _ in ()).throw(ValueError(f"Invalid JSON token: {c}")),
            )
            pos_2 = parsed_2["active_positions"]["EXOTIC_POS_1"]
            self.assertAlmostEqual(pos_2["notional_usd"], 12.345, places=4)
            self.assertIsNone(pos_2["nan_metric"])
            self.assertIsNone(pos_2["inf_metric"])

    def test_tick_size_001_vs_01_poisoning_guard_in_executor_and_sll_poll(self) -> None:
        """Verifies CLOB-enforced `0.01` ticks cannot be overwritten to `0.001` by prewarm or SLL poll."""
        ex = PolymarketLiveExecutor(dry_run=True)
        fake_client = SimpleNamespace(_ClobClient__tick_sizes={}, _ClobClient__neg_risk={}, _ClobClient__fee_rates={})
        ex.client = fake_client
        tok_id = "tok_strict_001_guard"

        # Simulate CLOB HTTP 400 tick enforcement (`minimum tick size rule 0.01`)
        ex._apply_enforced_tick_size(tok_id, 0.01, "0.01", ttl_sec=60.0, from_clob_400=True)
        self.assertEqual(ex._tick_size_cache[tok_id], 0.01)

        # Stale metadata prewarm attempting to inject "0.001" MUST preserve "0.01"
        ex.prewarm_token_market_cache(tok_id, tick_size="0.001", neg_risk=False, fee_rate_bps=0)
        self.assertEqual(ex._tick_size_cache[tok_id], 0.01)
        self.assertEqual(fake_client._ClobClient__tick_sizes[tok_id], "0.01")

        # `eval_sll_live_book_poll` with explicit `minimum_tick_size: "0.01"` on `bk_wc` must NOT step to `0.991`
        cand_sll = {
            "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
            "p_model": 0.999,
            "min_maker_edge": 0.004,
        }
        bk_wc = {
            "minimum_tick_size": "0.01",
            "bids": [{"price": "0.980", "size": "50"}, {"price": "0.955", "size": "10"}],
            "asks": [],
        }
        bk_oc = {"bids": [{"price": "0.001", "size": "50"}], "asks": [{"price": "0.010", "size": "50"}]}
        status, repeg_px, _, _ = eval_sll_live_book_poll(
            bk_oc=bk_oc,
            bk_wc=bk_wc,
            candidate_box=cand_sll,
            posted_px=0.97,
            min_rb=0.90,
            max_rb=0.995,
            max_opp=0.02,
            tk_wf=0.01,
            enforce_b1_v53=True,
            is_s2_mkr=False,
            repost_n_in=0,
            b1_q_cap=500.0,
            b1_buried_s=3.0,
            exp_ts=time.time() + 3600.0,
            buried_since_mono=time.monotonic() - 5.0,
            collat_usd=263.86,
        )
        self.assertEqual(status, "REPEG")
        self.assertIsNotNone(repeg_px)
        assert repeg_px is not None
        # Must be whole-cent aligned (0.99, NEVER sub-cent 0.981!)
        self.assertAlmostEqual(repeg_px, 0.99, places=6)

    def test_family_l_firewall_and_reconciled_nav_invariants(self) -> None:
        """Verifies Family-L live firewall, legitimate riskless pass-through, 15% KMIA-safe NAV cap, $30 floor & D-007."""
        with (
            tempfile.TemporaryDirectory() as td_fl,
            mock.patch.object(harv_mod, "DATA_DIR", Path(td_fl)),
            mock.patch.object(harv_mod, "STATE_FILE", Path(td_fl) / "live_harvester_state.json"),
        ):
            harv = PolymarketLiveHarvester(dry_run=True)
            harv.state_file = Path(td_fl) / "live_harvester_state.json"
        harv.enforce_pure_riskless_mode = True
        rb_cfg = dict(GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes", {}) or {})
        rb_cfg["strict_pure_riskless_mode"] = True

        # 1. Family-L candidate is blocked unconditionally unless stateful orchestrator + explicit flag exist
        fam_l_cand = {
            "box_type": "FAMILY_L_MAKER_FOK_ENVELOPE",
            "sleeve_source": "V7_FAMILY_L_MAKER_FOK_ENVELOPE",
            "leg_a_market_id": "M_A",
            "leg_b_market_id": "M_B",
            "leg_a_token_id": "T_A",
            "leg_b_token_id": "T_B",
        }
        veto_fl = check_strict_pure_riskless_candidate_gate(harv, fam_l_cand, rb_cfg, is_maker=False)
        self.assertEqual(veto_fl, "PURE_RISKLESS_TWO_LEG_MAKER_BLOCKED:V7_FAMILY_L_MAKER_FOK_ENVELOPE")
        s1_fl = harv._d1_step1_gate_and_preempt(dict(fam_l_cand))
        self.assertFalse(s1_fl["executed"])
        self.assertEqual(s1_fl["reason"], "PURE_RISKLESS_TWO_LEG_MAKER_BLOCKED:V7_FAMILY_L_MAKER_FOK_ENVELOPE")

        # 2. Legitimate C1 / CAL1 / NR2 / BOND1 candidates pass `check_strict_pure_riskless_candidate_gate`
        c1_cand = {
            "box_type": "COMPLETE_SET",
            "sleeve_source": "C1_BINARY_COMPLETE_SET",
            "leg_a_market_id": "M1",
            "leg_b_market_id": "M1",
            "leg_a_condition_id": "0xcond_c1_m1",
            "leg_b_condition_id": "0xcond_c1_m1",
            "leg_a_token_id": "T1_Y",
            "leg_b_token_id": "T1_N",
        }
        self.assertIsNone(check_strict_pure_riskless_candidate_gate(harv, c1_cand, rb_cfg, is_maker=False))

        cal1_cand = {
            "box_type": "MACRO_DOMINANCE",
            "sleeve_source": "CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX",
            "leg_a_market_id": "M_CAL_EARLY",
            "leg_b_market_id": "M_CAL_LATE",
            "leg_a_token_id": "T_CAL_A",
            "leg_b_token_id": "T_CAL_B",
            "leg_a_fee_rate": 0.0,
            "leg_b_fee_rate": 0.0,
            "t_early_ts": 1765000000.0,
            "t_late_ts": 1766000000.0,
        }
        self.assertIsNone(check_strict_pure_riskless_candidate_gate(harv, cal1_cand, rb_cfg, is_maker=False))

        nr2_cand = {
            "box_type": "NEGRISK_CONVERT",
            "convert_mode": "NR2_PURE_CASH_CONVERT",
            "sleeve_source": "NR2_CONVERT_NO_SUBSET_ARB",
            "no_legs": [{"token_id": "NO_1"}, {"token_id": "NO_2"}],
        }
        self.assertIsNone(check_strict_pure_riskless_candidate_gate(harv, nr2_cand, rb_cfg, is_maker=False))

        bond1_cand = {
            "box_type": "SINGLE_LEG_LOCK",
            "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
            "leg_a_market_id": "M_B1",
            "leg_a_token_id": "T_B1_Y",
            "leg_a_opp_token_id": "T_B1_N",
        }
        self.assertIsNone(check_strict_pure_riskless_candidate_gate(harv, bond1_cand, rb_cfg, is_maker=True))

        # 3. < $500 >= 3-leg sequential CLOB bundle quarantine (`D-007`)
        harv._last_known_collateral = 263.86
        mlb_cand = {
            "box_type": "MULTI_LEG_BUNDLE",
            "sleeve_source": "NR1_EXHAUSTIVE_SLATE_COMPLETE_SET",
            "legs": [{"token_id": "1"}, {"token_id": "2"}, {"token_id": "3"}],
            "atomic_onchain_execution": False,
        }
        veto_mlb = check_strict_pure_riskless_candidate_gate(harv, mlb_cand, rb_cfg, is_maker=False)
        self.assertIsNotNone(veto_mlb)
        self.assertIn("PURE_RISKLESS_MULTILEG_3PLUS_BLOCKED_BELOW_500_NAV", str(veto_mlb))

        # 4. Reconciled NAV excludes $50.51 disputed KMIA book cost and enforces 15% correlated event cap
        harv._last_known_collateral = 47.38
        harv.active_positions = {
            "WS_SNIPE_Miami_KMIA_242960": {
                "trade_id": "WS_SNIPE_Miami_KMIA_242960",
                "market_id": "6707503",
                "notional_usd": 50.51,
                "remaining_shares": 52.0,
                "best_bid": 0.0027,
                "umaResolutionStatus": "disputed",
                "candle_expiry_ts": 1762500000.0,
            },
            "EXISTING_EVT_1": {
                "trade_id": "EXISTING_EVT_1",
                "market_id": "930001",
                "event_id": "EVT_MACRO_93",
                "notional_usd": 7.20,
                "remaining_shares": 8.0,
                "best_bid": 0.90,
                "status": "POSITION_CONFIRMED",
            },
        }
        rec_nav = compute_reconciled_concentration_nav_usd(harv, now_ts=1763202000.0)
        # $47.38 cash + $7.20 healthy pos + ~$0.14 KMIA bid ~= $54.72 (strictly excluding $50.51 KMIA book cost!)
        self.assertLess(rec_nav, 56.0)
        harv.enforce_event_concentration_cap = True
        ok_conc, rsn_conc, _, _ = check_per_event_concentration_cap(
            harv,
            {"market_id": "930002", "event_id": "EVT_MACRO_93", "box_type": "SINGLE_LEG_LOCK"},
            min_headroom_usd=2.0,
            now_ts=1763202000.0,
        )
        self.assertFalse(ok_conc)
        self.assertEqual(rsn_conc, "MAX_CONCURRENT_PER_EVENT_REACHED")

        ok_cap, rsn_cap, rem_usd, _ = check_per_event_concentration_cap(
            harv,
            {"market_id": "930001", "event_id": "EVT_MACRO_93", "box_type": "MACRO_DOMINANCE"},
            market_ids=["930001"],
            min_headroom_usd=2.0,
            now_ts=1763202000.0,
        )
        # 15% of ~$54.72 = ~$8.21 -> $8.21 - $7.20 = ~$1.01 < $2.00 min headroom -> blocked!
        self.assertFalse(ok_cap)
        self.assertEqual(rsn_cap, "MAX_EVENT_NOTIONAL_CAP_REACHED")
        self.assertLess(rem_usd, 1.50)

        # 5. $30 riskless hard ruin floor is decoupled from $62 directional CIRCUIT_BREAKER_HALT
        rc = EmergencyRiskController()
        rc.check_equity_drawdown(47.38)
        self.assertTrue(rc.is_halted())
        self.assertIn("circuit-breaker threshold", rc.halt_reason.lower())
        self.assertFalse(rc.is_riskless_box_halted())
        rc.check_equity_drawdown(29.50)
        self.assertTrue(rc.is_riskless_box_halted())

    # ------------------------------------------------------------------
    # 9. Hook A (`v8` Sibling `proposed` Queue-Jump & Coarse `0.01` Tick Guard)
    # ------------------------------------------------------------------
    def test_hook_a_v8_proposed_sibling_queue_jump_coarse_01_and_sll_poll(self) -> None:
        """Verifies Hook A sibling `proposed` sub-market scanning, `_clob_400_tick_until` coarse `0.01` guard, and SLL poll vetoes."""
        import asyncio
        from types import SimpleNamespace
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            augment_uma_proposed_from_universe_and_polygon,
            evaluate_v8_sibling_proposed_queue_jump_plans,
        )

        now_ts = 1_763_202_000.0
        ex_stub = SimpleNamespace(
            _clob_400_tick_until={"TOK_COARSE_Y": (0.01, time.monotonic() + 180.0)},
            _enforced_tick_override_until={},
        )
        sibling_markets = [
            # Headline game market: saturated $0.999 bid wall (500 sh) -> skipped
            {
                "id": "6605600",
                "question": "Will Arizona beat Utah?",
                "umaResolutionStatus": "proposed",
                "clobTokenIds": '["TOK_HEAD_Y", "TOK_HEAD_N"]',
                "event_end_ts": now_ts - 3600.0,
            },
            # Sibling 4Q O/U sub-market: wide open at $0.961 bid -> high-velocity rank #1
            {
                "id": "6605621",
                "question": "Utah vs. Arizona: 4Q O/U 13.5",
                "umaResolutionStatus": "proposed",
                "clobTokenIds": '["TOK_4Q_Y", "TOK_4Q_N"]',
                "event_end_ts": now_ts - 3600.0,
            },
            # Sibling prop with active CLOB HTTP-400 `0.01` tick lock -> forced onto `0.01` grid (`0.98`, never `0.981`)
            {
                "id": "6605622",
                "question": "Utah vs. Arizona: 2H Spread -3.5",
                "umaResolutionStatus": "proposed",
                "clobTokenIds": '["TOK_COARSE_Y", "TOK_COARSE_N"]',
                "event_end_ts": now_ts - 3600.0,
            },
            # Premature future-dated proposal -> blocked via `EARLY_UMA_PROPOSAL_DISPUTE_HAZARD`
            {
                "id": "6605699",
                "question": "Will Utah win Big 12 Championship next month?",
                "umaResolutionStatus": "proposed",
                "clobTokenIds": '["TOK_FUT_Y", "TOK_FUT_N"]',
                "event_end_ts": now_ts + 86_400.0,
            },
            # D-001 frozen KMIA market -> blocked unconditionally
            {
                "id": "6707503",
                "question": "KMIA Nov 7 disputed",
                "umaResolutionStatus": "proposed",
                "clobTokenIds": '["TOK_KMIA_Y", "TOK_KMIA_N"]',
                "event_end_ts": now_ts - 86_400.0,
            },
        ]
        books = {
            "TOK_HEAD_Y": {"bids": [{"price": "0.999", "size": "500"}], "asks": []},
            "TOK_HEAD_N": {"bids": [], "asks": [{"price": "0.002", "size": "500"}]},
            "TOK_4Q_Y": {"bids": [{"price": "0.961", "size": "40"}], "asks": [{"price": "0.998", "size": "80"}]},
            "TOK_4Q_N": {"bids": [], "asks": [{"price": "0.040", "size": "40"}]},
            "TOK_COARSE_Y": {"bids": [{"price": "0.970", "size": "60"}], "asks": [{"price": "0.995", "size": "60"}]},
            "TOK_COARSE_N": {"bids": [], "asks": [{"price": "0.020", "size": "60"}]},
            "TOK_FUT_Y": {"bids": [{"price": "0.975", "size": "40"}], "asks": [{"price": "0.995", "size": "40"}]},
            "TOK_FUT_N": {"bids": [], "asks": [{"price": "0.025", "size": "40"}]},
            "TOK_KMIA_Y": {"bids": [{"price": "0.970", "size": "40"}], "asks": [{"price": "0.995", "size": "40"}]},
            "TOK_KMIA_N": {"bids": [], "asks": [{"price": "0.030", "size": "40"}]},
        }
        plans = evaluate_v8_sibling_proposed_queue_jump_plans(
            sibling_markets,
            books,
            executor=ex_stub,
            now_ts=now_ts,
            reconciled_nav_usd=263.8585,
        )
        mids_ranked = [p["market_id"] for p in plans]
        self.assertIn("6605621", mids_ranked)
        self.assertIn("6605622", mids_ranked)
        self.assertNotIn("6605600", mids_ranked)
        self.assertNotIn("6605699", mids_ranked)
        self.assertNotIn("6707503", mids_ranked)

        coarse_plan = next(p for p in plans if p["market_id"] == "6605622")
        self.assertEqual(coarse_plan["tick_regime"], "COARSE_01_PRE_FLIP_WINDOW")
        self.assertAlmostEqual(coarse_plan["optimal_entry_px"], 0.98, places=4)

        # Verify `augment_uma_proposed_from_universe_and_polygon` hydrates sibling `proposed` sub-markets from parent event
        base_uma_fields = {
            "enableOrderBook": True,
            "acceptingOrders": True,
            "closed": False,
            "resolvedBy": "0x65070be91477460d8a7aeeb94ef92fe056c2f2a7",
            "questionID": "0x" + "11" * 32,
            "clobTokenIds": '["TOK_A", "TOK_B"]',
            "outcomes": '["Yes", "No"]',
            "sportsMarketType": "totals",
        }

        async def _fake_fetch_json(url: str, timeout: float = 4.0):
            if "/markets?" in url:
                return [
                    {
                        **base_uma_fields,
                        "id": "6605600",
                        "question": "Arizona vs Utah Moneyline",
                        "umaResolutionStatus": "proposed",
                        "events": [{"id": "EVT_UTAH_ARIZ"}],
                    }
                ]
            if "/events?id=EVT_UTAH_ARIZ" in url:
                return [
                    {
                        "id": "EVT_UTAH_ARIZ",
                        "markets": [
                            {
                                **base_uma_fields,
                                "id": "6605621",
                                "question": "Utah vs Arizona: 4Q O/U 13.5",
                                "umaResolutionStatus": "proposed",
                            },
                            {
                                **base_uma_fields,
                                "id": "6605688",
                                "question": "Utah vs Arizona disputed prop",
                                "umaResolutionStatus": "disputed",
                            },
                            {
                                **base_uma_fields,
                                "id": "6707502",
                                "question": "KMIA frozen",
                                "umaResolutionStatus": "proposed",
                            },
                        ],
                    }
                ]
            return []

        daemon_stub = SimpleNamespace(
            uma_proposed_markets={},
            uma_onchain_cache={},
            fetch_json=_fake_fetch_json,
        )
        aug_res = asyncio.run(
            augment_uma_proposed_from_universe_and_polygon(
                daemon_stub,
                now_ts,
                poll_fn=lambda _bn: (100, ["6605600"], []),
            )
        )
        self.assertIn("6605600", daemon_stub.uma_proposed_markets)
        self.assertIn("6605621", daemon_stub.uma_proposed_markets)
        self.assertNotIn("6605688", daemon_stub.uma_proposed_markets)
        self.assertNotIn("6707502", daemon_stub.uma_proposed_markets)
        self.assertGreaterEqual(aug_res["added"], 2)

        # Verify `eval_sll_live_book_poll` vetoes premature future proposal & evicts congested $0.999 wall
        bk_oc = {"bids": [{"price": "0.001", "size": "50"}], "asks": []}
        st_haz, _, _, msg_haz = eval_sll_live_book_poll(
            bk_oc=bk_oc,
            bk_wc=books["TOK_FUT_Y"],
            candidate_box={
                "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                "umaResolutionStatus": "proposed",
                "leg_a_market_id": "6605699",
                "leg_a_token_id": "TOK_FUT_Y",
                "event_end_ts": time.time() + 86_400.0,
            },
            posted_px=0.975,
            min_rb=0.94,
            max_rb=0.996,
            max_opp=0.03,
            tk_wf=0.001,
            enforce_b1_v53=True,
            is_s2_mkr=False,
            repost_n_in=0,
            b1_q_cap=300.0,
            b1_buried_s=60.0,
            exp_ts=time.time() + 3600.0,
            buried_since_mono=None,
        )
        self.assertEqual(st_haz, "ADVERSE")
        self.assertEqual(msg_haz, "v8_early_uma_proposal_dispute_hazard")

        st_cong, _, _, msg_cong = eval_sll_live_book_poll(
            bk_oc=bk_oc,
            bk_wc=books["TOK_HEAD_Y"],
            candidate_box={
                "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                "umaResolutionStatus": "proposed",
                "leg_a_market_id": "6605600",
                "leg_a_token_id": "TOK_HEAD_Y",
            },
            posted_px=0.992,
            min_rb=0.94,
            max_rb=0.996,
            max_opp=0.03,
            tk_wf=0.001,
            enforce_b1_v53=True,
            is_s2_mkr=False,
            repost_n_in=0,
            b1_q_cap=300.0,
            b1_buried_s=120.0,
            exp_ts=time.time() + 3600.0,
            buried_since_mono=None,
        )
        self.assertEqual(st_cong, "BURIED")
        self.assertIn("CONGESTED_0999_WALL", msg_cong)

    # ------------------------------------------------------------------
    # 10. Hook A (`v8` `$0.999` Parabolic-Fee Instant Carry Recycle + Live Unwind Sig)
    # ------------------------------------------------------------------
    def test_hook_a_v8_0999_parabolic_fee_instant_carry_recycle_and_live_executor_sig(self) -> None:
        """Verifies `$0.999` parabolic-fee instant carry recycle against real `PolymarketLiveExecutor.execute_unwind_order`."""
        from types import SimpleNamespace
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            try_recycle_open_carry_for_fast_arb_v2,
        )

        now_ts = 1_763_202_000.0
        with tempfile.TemporaryDirectory() as tmp:
            ex = PolymarketLiveExecutor(dry_run=True, ledger_path=str(Path(tmp) / "orders.jsonl"))
            ex._fee_cache["TOK_SP3_WIN"] = (0.03, 2.0)  # sports_v3 parabolic fee -> ~0.00 bps at $0.999!
            harv = SimpleNamespace(
                executor=ex,
                active_positions={
                    "KMIA_FROZEN_1": {
                        "market_id": "6707502",
                        "token_id": "TOK_KMIA",
                        "shares": 17.0,
                        "cost_per_share": 0.950,
                        "umaResolutionStatus": "disputed",
                        "_latest_book": {"bids": [{"price": "0.999", "size": "100"}], "asks": []},
                    },
                    "BOND1_UTAH_4Q": {
                        "market_id": "6605621",
                        "token_id": "TOK_SP3_WIN",
                        "shares": 25.0,
                        "cost_per_share": 0.961,
                        "fee_rate_market": 0.03,
                        "fee_exponent": 2.0,
                        "uma_expiration_ts": now_ts + 7200.0,
                        "_latest_book": {"bids": [{"price": "0.999", "size": "80"}], "asks": []},
                    },
                },
                closed_trades=[],
                _last_known_collateral=10.0,
            )
            # Challenger has 50 bps net edge (`net_cost=0.995`) over 15m (`900s` -> ~200 bps/hr >> ~5 bps/hr UMA wait)
            res = try_recycle_open_carry_for_fast_arb_v2(
                harv,
                needed_cash_gap_usd=20.0,
                challenger_net_cost=0.995,
                challenger_rem_tte_sec=900.0,
                challenger_sleeve="C1_BINARY_COMPLETE_SET",
                now_ts=now_ts,
            )
            self.assertEqual(res["recycled_count"], 1)
            self.assertEqual(res["tier"], "v8_0999_parabolic_fee_instant_recycle")
            self.assertIn("BOND1_UTAH_4Q", res["recycled_positions"])
            self.assertGreater(res["freed_cash_usd"], 24.90)
            # D-001 KMIA disputed position MUST remain untouched in active_positions!
            self.assertIn("KMIA_FROZEN_1", harv.active_positions)
            self.assertNotIn("BOND1_UTAH_4Q", harv.active_positions)

    # ------------------------------------------------------------------
    # 11. Hook B (`v8` `SYNTH_SPLIT_ROUTER` Gate, Pre-Split, Relayer Quota & Polygon Race Guard)
    # ------------------------------------------------------------------
    def test_hook_b_v8_synth_split_router_gate_pre_split_relayer_quota_and_polygon_race_merge(self) -> None:
        """Verifies Hook B config gate (`False`), telemetry, pre-split bypass, `<$1` OTM buy, Relayer quota & Polygon race merge."""
        from src.polymarket_research.polymarket_live_executor import RISK_CONFIG, RelayerRateLimiter

        self.assertFalse(RISK_CONFIG["enable_live_synth_split_router"])

        with tempfile.TemporaryDirectory() as tmp:
            ex = PolymarketLiveExecutor(dry_run=True, ledger_path=str(Path(tmp) / "orders.jsonl"))
            target_bk = {"bids": [{"price": "0.52", "size": "50"}], "asks": [{"price": "0.56", "size": "50"}]}
            opp_bk = {"bids": [{"price": "0.47", "size": "50"}], "asks": [{"price": "0.49", "size": "50"}]}

            # (a) Default gate (`enable_live_synth_split_router=False`) & no pre-split -> telemetry only, 0 splits!
            split_calls = []
            merge_calls = []
            ex.attempt_onchain_split_position = lambda cid, sh, **kw: (
                split_calls.append((cid, sh)) or {"success": True, "shares": sh, "tx_hash": "0xsplit"}
            )
            ex.merge_complete_set_positions = lambda cid, sh, **kw: (
                merge_calls.append((cid, sh)) or {"merged": True, "success": True, "merged_pairs": sh, "tx_hash": "0xmerge"}
            )

            res_gated = ex.execute_v8_binary_synth_acquisition(
                trade_id="T_GATE_0",
                market_id="7028403",
                condition_id="0x" + "a1" * 32,
                target_side="YES",
                target_token_id="TOK_T_YES",
                opp_token_id="TOK_T_NO",
                shares=10.0,
                target_book=target_bk,
                opp_book=opp_bk,
                fee_rate=0.072,
                fee_exponent=1.0,
                enable_live_synth_split_router=False,
            )
            self.assertEqual(res_gated["route_decision"], "SHADOW_TELEMETRY_ONLY_GATE_CLOSED")
            self.assertFalse(res_gated["executed_synth"])
            self.assertEqual(len(split_calls), 0)
            self.assertGreater(ex._v8_synth_telemetry_stats["cumulative_shadow_savings_usd"], 0.10)

            # (b) Pre-split complete-set inventory ALREADY held -> executes EVEN WITH `enable_live_synth_split_router=False`
            # including `< $1.00` OTM buy notional (`10` sh @ `$0.06` ask = `$0.60 < $1.00` direct CLOB min)!
            ex._pre_split_inventory = {"TOK_OTM_YES": 12.0, "TOK_OTM_NO": 12.0}
            otm_target_bk = {"bids": [{"price": "0.04", "size": "50"}], "asks": [{"price": "0.06", "size": "50"}]}
            otm_opp_bk = {"bids": [{"price": "0.95", "size": "50"}], "asks": [{"price": "0.97", "size": "50"}]}
            ord_otm = ex.execute_snipe_order(
                trade_id="T_PRESPLIT_OTM",
                token_id="TOK_OTM_YES",
                target_token="YES",
                notional_usd=0.60,
                target_price=0.06,
                side="BUY",
                market_id="7028999",
                condition_id="0x" + "b2" * 32,
                market_fee_rate=0.0,
                market_fee_exponent=1.0,
                prefetched_book=otm_target_bk,
                opp_token_id="TOK_OTM_NO",
                prefetched_opp_book=otm_opp_bk,
            )
            self.assertTrue(ord_otm.success)
            self.assertEqual(ord_otm.details.get("execution_route"), "SYNTH_SPLIT_SELL")
            self.assertTrue(ord_otm.details.get("pre_split_used"))
            self.assertEqual(ord_otm.size, 10.0)
            self.assertEqual(len(split_calls), 0)  # Used pre-split inventory (`0` new on-chain splits)
            self.assertAlmostEqual(ex._pre_split_inventory["TOK_OTM_YES"], 2.0, places=4)

            # (c) Relayer-quota headroom guard (`< 4` free slots out of `24/min`) blocks BEFORE calling `splitPosition`
            rl = RelayerRateLimiter(max_per_min=24, window_sec=60.0)
            for _ in range(21):
                rl.allow_and_record()
            ex._relayer_rate_limiter = rl
            res_quota = ex.execute_v8_binary_synth_acquisition(
                trade_id="T_QUOTA_GUARD",
                market_id="7028403",
                condition_id="0x" + "c3" * 32,
                target_side="YES",
                target_token_id="TOK_T_YES",
                opp_token_id="TOK_T_NO",
                shares=10.0,
                target_book=target_bk,
                opp_book=opp_bk,
                fee_rate=0.072,
                fee_exponent=1.0,
                enable_live_synth_split_router=True,
            )
            self.assertEqual(res_quota["route_decision"], "RELAYER_QUOTA_BLOCKED")
            self.assertEqual(len(split_calls), 0)

            # (d) Polygon `2-4s` `splitPosition` confirmation race guard: opp bids vanish post-split -> instant $0-loss merge!
            ex._relayer_rate_limiter = RelayerRateLimiter(max_per_min=24, window_sec=60.0)
            ex.dry_run = False
            ex.get_collateral_balance = lambda *_a, **_kw: 50.0
            split_minted = {"done": False}
            ex.attempt_onchain_split_position = lambda cid, sh, **kw: (
                split_calls.append((cid, sh))
                or split_minted.__setitem__("done", True)
                or {"success": True, "shares": sh, "tx_hash": "0xsplit"}
            )
            ex.get_unreserved_conditional_balance = (
                lambda tid: 10.0 if (split_minted["done"] and tid == "TOK_T_NO") else 0.0
            )
            ex.get_market_book = lambda _tid: {"bids": [], "asks": [{"price": "0.55", "size": "50"}]}
            try:
                res_race = ex.execute_v8_binary_synth_acquisition(
                    trade_id="T_POLY_RACE",
                    market_id="7028403",
                    condition_id="0x" + "d4" * 32,
                    target_side="YES",
                    target_token_id="TOK_T_YES",
                    opp_token_id="TOK_T_NO",
                    shares=10.0,
                    target_book=target_bk,
                    opp_book=opp_bk,
                    fee_rate=0.072,
                    fee_exponent=1.0,
                    enable_live_synth_split_router=True,
                    confirm_timeout_sec=0.6,
                )
            finally:
                ex.dry_run = True
                ex.__dict__.pop("get_collateral_balance", None)
            self.assertEqual(res_race["route_decision"], "RACED_DURING_SPLIT_MERGED_ZERO_LOSS")
            self.assertEqual(res_race["reason"], "OPP_BID_RACED_DURING_POLYGON_SPLIT")
            self.assertTrue(res_race["raced_fallback_merged"])
            self.assertEqual(len(split_calls), 1)
            self.assertEqual(len(merge_calls), 1)

            # (e) Wire FOK `SELL` kill (`matched_size=0`, `outcome_unknown=False`) -> merges back, whereas `outcome_unknown=True` never double-merges!
            ex.execute_unwind_order = lambda *_a, **_kw: {
                "success": False,
                "matched_size": 0.0,
                "outcome_unknown": False,
                "error": "fok_order_not_filled",
            }
            res_fok_kill = ex.execute_v8_binary_synth_acquisition(
                trade_id="T_FOK_KILL",
                market_id="7028403",
                condition_id="0x" + "e5" * 32,
                target_side="YES",
                target_token_id="TOK_T_YES",
                opp_token_id="TOK_T_NO",
                shares=10.0,
                target_book=target_bk,
                opp_book=opp_bk,
                fee_rate=0.072,
                fee_exponent=1.0,
                enable_live_synth_split_router=True,
            )
            self.assertEqual(res_fok_kill["route_decision"], "FOK_SELL_RACED_MERGED_ZERO_LOSS")
            self.assertTrue(res_fok_kill["raced_fallback_merged"])
            self.assertEqual(len(merge_calls), 2)

            ex.execute_unwind_order = lambda *_a, **_kw: {
                "success": False,
                "matched_size": 0.0,
                "outcome_unknown": True,
                "error": "Status: delayed",
            }
            res_delayed = ex.execute_v8_binary_synth_acquisition(
                trade_id="T_FOK_DELAYED",
                market_id="7028403",
                condition_id="0x" + "f6" * 32,
                target_side="YES",
                target_token_id="TOK_T_YES",
                opp_token_id="TOK_T_NO",
                shares=10.0,
                target_book=target_bk,
                opp_book=opp_bk,
                fee_rate=0.072,
                fee_exponent=1.0,
                enable_live_synth_split_router=True,
            )
            self.assertEqual(res_delayed["route_decision"], "FOK_SELL_AMBIGUOUS_PENDING_RECONCILE")
            self.assertFalse(res_delayed["raced_fallback_merged"])
            self.assertEqual(len(merge_calls), 2)  # Must NOT merge while sell outcome is unknown!

            # D-001 KMIA guard blocks unconditionally
            res_kmia = ex.execute_v8_binary_synth_acquisition(
                trade_id="T_KMIA_BLOCK",
                market_id="6707503",
                condition_id="0x" + "99" * 32,
                target_side="NO",
                target_token_id="TOK_K_NO",
                opp_token_id="TOK_K_YES",
                shares=10.0,
                target_book=target_bk,
                opp_book=opp_bk,
                enable_live_synth_split_router=True,
            )
            self.assertEqual(res_kmia["route_decision"], "BLOCKED_SAFETY_GUARD")

    # ------------------------------------------------------------------
    # 12. `#18.1`: `80-199 bps` Carry Recycler Against Real `stage_c_zero_loss_velocity`
    # ------------------------------------------------------------------
    def test_12_v8_80_199_bps_carry_recycler_live_stage_c_signature_and_keys(self) -> None:
        """Verifies `try_recycle_open_carry_for_fast_arb_v2` (`101 bps`) works end-to-end with real `find_recyclable_zero_loss_open_carries`."""
        from types import SimpleNamespace
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            try_recycle_open_carry_for_fast_arb_v2,
        )

        now_ts = 1_763_202_000.0
        with tempfile.TemporaryDirectory() as tmp:
            ex = PolymarketLiveExecutor(dry_run=True, ledger_path=str(Path(tmp) / "orders.jsonl"))
            ex._fee_cache["TOK_ZERO_CARRY"] = (0.0, 1.0)
            ex._tick_size_cache["TOK_ZERO_CARRY"] = 0.001
            ex.get_market_book = lambda _tid: {
                "bids": [{"price": "0.994", "size": "80"}],
                "asks": [{"price": "0.998", "size": "80"}],
            }
            harv = SimpleNamespace(
                executor=ex,
                active_positions={
                    "BOND1_CARRY_101BPS": {
                        "trade_id": "BOND1_CARRY_101BPS",
                        "box_id": "BOND1_CARRY_101BPS",
                        "market_id": "6608811",
                        "token_id": "TOK_ZERO_CARRY",
                        "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                        "is_dominance_box": False,
                        "is_single_leg_lock": True,
                        "box_type": "SINGLE_LEG_MAKER_LOCK",
                        "inventory_reconciled": True,
                        "status": "POSITION_CONFIRMED",
                        "fee_rate_applied": 0.0,
                        "fee_rate_market": 0.0,
                        "remaining_shares": 25.0,
                        "shares": 25.0,
                        "remaining_cost_basis": 24.80,  # $0.992/sh -> 80 bps over 4h = 20 bps/hr victim <= 45 bps/hr
                        "notional_usd": 24.80,
                        "cost_per_share": 0.992,
                        "candle_expiry_ts": now_ts + 14400.0,
                    }
                },
                closed_trades=[],
                _last_known_collateral=5.0,
            )
            res = try_recycle_open_carry_for_fast_arb_v2(
                harv,
                needed_cash_gap_usd=20.0,
                challenger_net_cost=0.990,  # 101.01 bps over 900s (~404 bps/hr)
                challenger_rem_tte_sec=900.0,
                challenger_sleeve="C1_BINARY_COMPLETE_SET",
                now_ts=now_ts,
            )
            self.assertEqual(res["tier"], "80_199bps_ceiling_gate")
            self.assertEqual(res["recycled_count"], 1)
            self.assertIn("BOND1_CARRY_101BPS", res["recycled_positions"])
            self.assertGreater(res["freed_cash_usd"], 24.80)
            self.assertNotIn("BOND1_CARRY_101BPS", harv.active_positions)

    # ------------------------------------------------------------------
    # 13. `#18.2`: Partial FAK Unwind Accounting, Cancel Verification & `**kwargs` Sig
    # ------------------------------------------------------------------
    def test_13_carry_recycler_partial_fak_fill_no_orphan_shares_cancel_verify_and_var_kw_sig(self) -> None:
        """Verifies partial FAK fills never orphan shares, `outcome_unknown` persists, failed `cancel_order` aborts, and `(size, **kwargs)` uses `size=`."""
        from types import SimpleNamespace
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            _dispatch_carry_recycle_unwind_v2,
            try_recycle_open_carry_for_fast_arb_v2,
        )

        # (a) Wrapper with `(token_id, size=..., **kwargs)` MUST receive `size=` (not legacy `shares=`)
        captured_kw = {}

        class _ModernWithKwExecutor:
            def execute_unwind_order(self, token_id: str, size: float = 0.0, **kwargs):
                captured_kw["size"] = size
                captured_kw["kwargs"] = kwargs
                return {"success": True, "orderID": "OID_1", "matched_size": size, "taking_amount": size * 0.999, "fee_usd": 0.0}

        ok_w, proc_w, m_w, unk_w = _dispatch_carry_recycle_unwind_v2(
            _ModernWithKwExecutor(), {"token_id": "T1"}, 15.0, 0.999, "M1"
        )
        self.assertTrue(ok_w)
        self.assertFalse(unk_w)
        self.assertEqual(m_w, 15.0)
        self.assertEqual(captured_kw["size"], 15.0)
        self.assertNotIn("shares", captured_kw["kwargs"])

        # (b) Failed/matched `cancel_order` (`matched=2.0 > 0.001`) aborts carry unwind before double-selling
        now_ts = 1_763_202_000.0
        unwind_invocations = []
        ex_cancel_fail = SimpleNamespace(
            cancel_order=lambda oid, **kw: {"is_canceled": False, "matched": 2.0, "outcome": "MATCHED"},
            execute_unwind_order=lambda token_id, size=0.0, **kw: (
                unwind_invocations.append(size) or {"success": True, "matched_size": size, "taking_amount": size * 0.999}
            ),
        )
        harv_cf = SimpleNamespace(
            executor=ex_cancel_fail,
            active_positions={
                "CARRY_CF": {
                    "market_id": "6605621",
                    "token_id": "TOK_CF",
                    "shares": 25.0,
                    "remaining_shares": 25.0,
                    "cost_per_share": 0.960,
                    "exit_order_id": "RESTING_ASK_1",
                    "_latest_book": {"bids": [{"price": "0.999", "size": "80"}], "asks": []},
                }
            },
            closed_trades=[],
        )
        res_cf = try_recycle_open_carry_for_fast_arb_v2(
            harv_cf, needed_cash_gap_usd=20.0, challenger_net_cost=0.995, challenger_rem_tte_sec=900.0,
            challenger_sleeve="C1_BINARY_COMPLETE_SET", now_ts=now_ts,
        )
        self.assertEqual(res_cf["recycled_count"], 0)
        self.assertEqual(len(unwind_invocations), 0)
        self.assertIn("CARRY_CF", harv_cf.active_positions)

        # (c) Partial FAK fill (`10.0` of `25.0` sh) keeps `15.0` sh in `active_positions` with proportional basis (`$0` orphaned!)
        ex_partial = SimpleNamespace(
            cancel_order=lambda oid, **kw: {"is_canceled": True, "matched": 0.0, "outcome": "CANCELED"},
            execute_unwind_order=lambda token_id, size=0.0, **kw: {
                "success": False,
                "partial": True,
                "orderID": "OID_PARTIAL_10",
                "matched_size": 10.0,
                "taking_amount": 9.99,
                "fee_usd": 0.0,
            },
        )
        harv_part = SimpleNamespace(
            executor=ex_partial,
            active_positions={
                "CARRY_PART": {
                    "market_id": "6605621",
                    "token_id": "TOK_PART",
                    "shares": 25.0,
                    "remaining_shares": 25.0,
                    "notional_usd": 24.00,
                    "remaining_cost_basis": 24.00,
                    "cost_per_share": 0.960,
                    "exit_order_id": "RESTING_ASK_2",
                    "_latest_book": {"bids": [{"price": "0.999", "size": "80"}], "asks": []},
                }
            },
            closed_trades=[],
        )
        res_part = try_recycle_open_carry_for_fast_arb_v2(
            harv_part, needed_cash_gap_usd=20.0, challenger_net_cost=0.995, challenger_rem_tte_sec=900.0,
            challenger_sleeve="C1_BINARY_COMPLETE_SET", now_ts=now_ts,
        )
        self.assertEqual(res_part["recycled_count"], 1)
        self.assertAlmostEqual(res_part["freed_cash_usd"], 9.99, places=3)
        self.assertIn("CARRY_PART", harv_part.active_positions)  # NOT popped!
        rem_pos = harv_part.active_positions["CARRY_PART"]
        self.assertAlmostEqual(rem_pos["remaining_shares"], 15.0, places=4)
        self.assertAlmostEqual(rem_pos["shares"], 15.0, places=4)
        self.assertAlmostEqual(rem_pos["remaining_cost_basis"], 14.40, places=4)
        self.assertIsNone(rem_pos["exit_order_id"])

        # (d) `outcome_unknown=True` records `unwind_order_id` & `UNWIND_OUTCOME_UNKNOWN` without popping
        ex_unk = SimpleNamespace(
            execute_unwind_order=lambda token_id, size=0.0, **kw: {
                "success": False,
                "orderID": "OID_DELAYED_99",
                "matched_size": 0.0,
                "outcome_unknown": True,
            },
        )
        harv_unk = SimpleNamespace(
            executor=ex_unk,
            active_positions={
                "CARRY_UNK": {
                    "market_id": "6605621",
                    "token_id": "TOK_UNK",
                    "shares": 25.0,
                    "remaining_shares": 25.0,
                    "cost_per_share": 0.960,
                    "_latest_book": {"bids": [{"price": "0.999", "size": "80"}], "asks": []},
                }
            },
            closed_trades=[],
        )
        res_unk = try_recycle_open_carry_for_fast_arb_v2(
            harv_unk, needed_cash_gap_usd=20.0, challenger_net_cost=0.995, challenger_rem_tte_sec=900.0,
            challenger_sleeve="C1_BINARY_COMPLETE_SET", now_ts=now_ts,
        )
        self.assertEqual(res_unk["recycled_count"], 0)
        self.assertEqual(harv_unk.active_positions["CARRY_UNK"]["unwind_order_id"], "OID_DELAYED_99")
        self.assertEqual(harv_unk.active_positions["CARRY_UNK"]["exit_order_status"], "UNWIND_OUTCOME_UNKNOWN")

    # ------------------------------------------------------------------
    # 14. `#18.3`: Hook B Double-Buy Prevention + Budget & Collateral Guards
    # ------------------------------------------------------------------
    def test_14_hook_b_no_double_buy_on_ambiguous_or_unmerged_split_and_budget_collateral_guards(self) -> None:
        """Verifies sync+async `execute_snipe_order` never double-buys on ambiguous/unmerged synth route and honors budget/collateral."""
        import asyncio
        from src.polymarket_research.polymarket_live_executor import ExecutionStatus

        with tempfile.TemporaryDirectory() as tmp:
            ex = PolymarketLiveExecutor(
                dry_run=True,
                ledger_path=str(Path(tmp) / "orders.jsonl"),
            )
            ex.risk_config = {**dict(getattr(ex, "risk_config", {}) or {}), "enable_live_synth_split_router": True}
            target_bk = {"bids": [{"price": "0.52", "size": "50"}], "asks": [{"price": "0.56", "size": "50"}]}
            opp_bk = {"bids": [{"price": "0.47", "size": "50"}], "asks": [{"price": "0.49", "size": "50"}]}

            # (a) `notional_usd=2.00` @ `target_price=0.56` (`3` sh < `5` min) MUST NOT inflate to `5` sh ($2.74 > $2.00 budget)!
            split_calls = []
            ex.attempt_onchain_split_position = lambda cid, sh, **kw: (
                split_calls.append(sh) or {"success": True, "shares": sh, "tx_hash": "0xsp"}
            )
            res_b = ex.execute_v8_binary_synth_acquisition(
                trade_id="T_BUDGET_CAP",
                market_id="7028403",
                condition_id="0x" + "12" * 32,
                target_side="YES",
                target_token_id="TOK_B_Y",
                opp_token_id="TOK_B_N",
                shares=5.0,
                target_book=target_bk,
                opp_book=opp_bk,
                fee_rate=0.072,
                fee_exponent=1.0,
                enable_live_synth_split_router=True,
                max_notional_usd=2.00,
            )
            self.assertEqual(res_b["route_decision"], "BUDGET_INSUFFICIENT")
            self.assertFalse(res_b["executed_synth"])
            self.assertEqual(len(split_calls), 0)

            ord_snipe_2usd = ex.execute_snipe_order(
                trade_id="T_SNIPE_BUDGET_2USD",
                token_id="TOK_B_Y",
                target_token="YES",
                notional_usd=2.00,
                target_price=0.56,
                side="BUY",
                market_id="7028403",
                condition_id="0x" + "12" * 32,
                market_fee_rate=0.072,
                prefetched_book=target_bk,
                opp_token_id="TOK_B_N",
                prefetched_opp_book=opp_bk,
            )
            self.assertEqual(len(split_calls), 0)
            self.assertLessEqual(ord_snipe_2usd.notional_usd, 2.00 + 1e-6)

            # (b) Collateral `< q_int` blocks BEFORE `attempt_onchain_split_position`
            ex.get_collateral_balance = lambda *_a, **_kw: 6.00  # < $10.00 required for 10-share split
            res_col = ex.execute_v8_binary_synth_acquisition(
                trade_id="T_LOW_COLLAT",
                market_id="7028403",
                condition_id="0x" + "13" * 32,
                target_side="YES",
                target_token_id="TOK_B_Y",
                opp_token_id="TOK_B_N",
                shares=10.0,
                target_book=target_bk,
                opp_book=opp_bk,
                fee_rate=0.072,
                fee_exponent=1.0,
                enable_live_synth_split_router=True,
            )
            self.assertEqual(res_col["route_decision"], "COLLATERAL_INSUFFICIENT_FOR_SPLIT")
            self.assertEqual(len(split_calls), 0)
            ex.get_collateral_balance = lambda *_a, **_kw: 50.0

            # (c) Ambiguous `outcome_unknown=True` FOK sell (both live split AND pre-split) + failed merge MUST return
            # `POSTED_UNVERIFIED` immediately (`0` fallthrough direct CLOB buy!) and reserve `opp_token_id` inventory!
            ex.execute_unwind_order = lambda *_a, **_kw: {
                "success": False,
                "orderID": "OID_AMBIG_SELL_1",
                "matched_size": 0.0,
                "outcome_unknown": True,
                "error": "Status: delayed",
            }
            ord_sync_amb = ex.execute_snipe_order(
                trade_id="T_SYNC_AMBIG",
                token_id="TOK_B_Y",
                target_token="YES",
                notional_usd=5.60,
                target_price=0.56,
                side="BUY",
                market_id="7028403",
                condition_id="0x" + "14" * 32,
                market_fee_rate=0.072,
                prefetched_book=target_bk,
                opp_token_id="TOK_B_N",
                prefetched_opp_book=opp_bk,
            )
            self.assertFalse(ord_sync_amb.success)
            self.assertEqual(ord_sync_amb.mode, "LIVE_AMBIGUOUS_SUBMISSION")
            self.assertEqual(ord_sync_amb.execution_status, ExecutionStatus.SUBMITTED)
            self.assertTrue(ord_sync_amb.details["outcome_unknown"])
            self.assertGreaterEqual(ex.reserved_inventory.get("TOK_B_N", 0.0), 10.0)

            # Pre-split ambiguous FOK sell via `execute_snipe_order_async` -> ALSO halts fallthrough & decrements pre-split!
            ps_y, ps_n = "99887766554433221101", "99887766554433221102"
            ex._pre_split_inventory = {ps_y: 10.0, ps_n: 10.0}
            ord_async_amb = asyncio.run(
                ex.execute_snipe_order_async(
                    trade_id="T_ASYNC_PS_AMBIG",
                    token_id=ps_y,
                    target_token="YES",
                    notional_usd=5.60,
                    target_price=0.56,
                    side="BUY",
                    market_id="7028404",
                    condition_id="0x" + "15" * 32,
                    market_fee_rate=0.072,
                    prefetched_book=target_bk,
                    opp_token_id=ps_n,
                    prefetched_opp_book=opp_bk,
                )
            )
            self.assertFalse(ord_async_amb.success)
            self.assertEqual(ord_async_amb.mode, "LIVE_AMBIGUOUS_SUBMISSION")
            self.assertEqual(ord_async_amb.execution_status, ExecutionStatus.SUBMITTED)
            self.assertTrue(ord_async_amb.details["outcome_unknown"])
            self.assertEqual(ex._pre_split_inventory[ps_y], 0.0)
            self.assertGreaterEqual(ex.reserved_inventory.get(ps_n, 0.0), 10.0)

            # Unmerged live split (`merge_complete_set_positions` returns `merged=False` after FOK kill) -> halts fallthrough!
            ex.execute_unwind_order = lambda *_a, **_kw: {
                "success": False,
                "matched_size": 0.0,
                "outcome_unknown": False,
                "error": "fok_killed",
            }
            ex.merge_complete_set_positions = lambda *_a, **_kw: {"merged": False, "success": False, "error": "relayer_down"}
            ord_unmerged = ex.execute_snipe_order(
                trade_id="T_UNMERGED_SPLIT",
                token_id="TOK_B_Y",
                target_token="YES",
                notional_usd=5.60,
                target_price=0.56,
                side="BUY",
                market_id="7028403",
                condition_id="0x" + "16" * 32,
                market_fee_rate=0.072,
                prefetched_book=target_bk,
                opp_token_id="TOK_B_N",
                prefetched_opp_book=opp_bk,
            )
            self.assertFalse(ord_unmerged.success)
            self.assertEqual(ord_unmerged.mode, "LIVE_AMBIGUOUS_SUBMISSION")
            self.assertEqual(ord_unmerged.execution_status, ExecutionStatus.SUBMITTED)
            self.assertTrue(ord_unmerged.details["outcome_unknown"])

    # ------------------------------------------------------------------
    # 15. `#18.4`: `execute_unwind_order` 4-Decimal USDC Guard Preserves `$0.999` Limit
    # ------------------------------------------------------------------
    def test_15_execute_unwind_order_4dec_usdc_preserves_0999_min_price_zero_principal_loss(self) -> None:
        """Verifies `19.63` sh @ `$0.999` submits at `price=0.999, size=19.6` (NEVER `price=0.99`) and `strict_fok` rejects dust lot mismatch."""
        from types import SimpleNamespace

        with tempfile.TemporaryDirectory() as tmp:
            ex = PolymarketLiveExecutor(dry_run=True, ledger_path=str(Path(tmp) / "orders.jsonl"))
            ex.dry_run = False
            ex.is_authenticated = True
            ex._tick_size_cache["TOK_0999"] = 0.001
            ex._tick_size_cache["TOK_0475"] = 0.001
            ex._fee_cache["TOK_0999"] = (0.03, 2.0)

            created_orders = []

            class _StubClient:
                def get_tick_size(self, _tid):
                    return "0.001"

                def create_order(self, order_args, options=None):
                    created_orders.append((order_args.price, order_args.size, order_args.side))
                    return {"signed": True}

                def post_order(self, _signed, _otype, post_only=False, defer_exec=True):
                    px, sz, _ = created_orders[-1]
                    return {
                        "orderID": f"OID_{len(created_orders)}",
                        "status": "MATCHED",
                        "makingAmount": str(sz),
                        "takingAmount": str(round(sz * px, 4)),
                    }

            ex.client = _StubClient()

            # (a) Profit-locked carry recycle: `19.63` sh @ `min_price=0.999` -> keeps `price=0.999`, floors `size=19.6` (`19.5804` exact 4 dec)!
            ex.get_unreserved_conditional_balance = lambda _tid: 19.63
            res_999 = ex.execute_unwind_order("TOK_0999", size=19.63, side="SELL", min_price=0.999, neg_risk=False)
            self.assertTrue(res_999["success"])
            self.assertAlmostEqual(created_orders[-1][0], 0.999, places=4)
            self.assertAlmostEqual(created_orders[-1][1], 19.6, places=4)

            # (b) `strict_fok=True` with wallet dust `9.99` (requested `10.0`) @ `min_price=0.475` -> `9.9 < 10.0 - 0.05` -> rejected before post!
            ex.get_unreserved_conditional_balance = lambda _tid: 9.99
            n_before = len(created_orders)
            res_fok_dust = ex.execute_unwind_order(
                "TOK_0475", size=10.0, side="SELL", min_price=0.475, neg_risk=False, strict_fok=True
            )
            self.assertFalse(res_fok_dust["success"])
            self.assertIn("STRICT_FOK_4DEC_LOT_MISMATCH", res_fok_dust["error"])
            self.assertEqual(len(created_orders), n_before)

            # (c) Distress stop-loss (`min_price=0.025 <= 0.05`, `strict_fok=False`) on `19.63` sh -> floors price to `0.02` so all `19.63` sh exit
            ex.get_unreserved_conditional_balance = lambda _tid: 19.63
            res_sl = ex.execute_unwind_order("TOK_0999", size=19.63, side="SELL", min_price=0.025, neg_risk=False)
            self.assertTrue(res_sl["success"])
            self.assertAlmostEqual(created_orders[-1][0], 0.02, places=4)
            self.assertAlmostEqual(created_orders[-1][1], 19.63, places=4)

    # ------------------------------------------------------------------
    # 16. `D-011`: Owner-Authorized `v8` Live Config & `PermissionGate` Envelope
    # ------------------------------------------------------------------
    def test_16_d011_strategy_config_v8_keys_and_permission_gate_envelope(self) -> None:
        """Verifies all 11 `D-011` `v8` keys in `polymarket_strategy_and_risk.json` and `PermissionGate == (True, [])`."""
        import copy
        from src.paa_os.permissions import PermissionGate
        from src.polymarket_research.riskless_protocol_v2_expansion import get_v8_riskless_boxes_config

        cfg_path = REPO_ROOT / "config/polymarket_strategy_and_risk.json"
        cand_cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        rb = cand_cfg["riskless_boxes"]
        v8_keys = (
            "enable_live_synth_split_router",
            "synth_split_min_savings_bps",
            "synth_split_min_relayer_quota_headroom",
            "synth_split_min_opp_depth_mult",
            "synth_split_confirm_timeout_sec",
            "enable_v8_lp_2b_post_clinch_tail_lock",
            "enable_v8_lp_2a_cover_floor_complete_set",
            "v8_lp_2a_max_concurrent_slots",
            "v8_lp_2a_max_nav_pct",
            "v8_lp_2a_min_unwind_floor_per_share",
            "enable_v8_ws_flash_split_overround",
        )
        for k in v8_keys:
            self.assertIn(k, rb, f"Missing {k}")
        self.assertIsInstance(rb["enable_v8_ws_flash_split_overround"], bool)
        self.assertIsInstance(rb["enable_live_synth_split_router"], bool)
        self.assertIsInstance(rb["enable_v8_lp_2b_post_clinch_tail_lock"], bool)
        self.assertIsInstance(rb["enable_v8_lp_2a_cover_floor_complete_set"], bool)
        self.assertTrue(5.0 <= float(rb["synth_split_min_savings_bps"]) <= 50.0)
        self.assertTrue(2 <= int(rb["synth_split_min_relayer_quota_headroom"]) <= 25)
        self.assertTrue(1.2 <= float(rb["synth_split_min_opp_depth_mult"]) <= 5.0)
        self.assertTrue(1.0 <= float(rb["synth_split_confirm_timeout_sec"]) <= 15.0)
        self.assertTrue(1 <= int(rb["v8_lp_2a_max_concurrent_slots"]) <= 8)
        self.assertTrue(0.05 <= float(rb["v8_lp_2a_max_nav_pct"]) <= 0.35)
        self.assertTrue(0.0005 <= float(rb["v8_lp_2a_min_unwind_floor_per_share"]) <= 0.01)

        base_cfg = copy.deepcopy(cand_cfg)
        for k in v8_keys:
            base_cfg["riskless_boxes"].pop(k, None)
        self.assertEqual(PermissionGate().inspect_config_envelope(base_cfg, cand_cfg), (True, []))

        with tempfile.TemporaryDirectory() as tmp:
            ex = PolymarketLiveExecutor(dry_run=True, ledger_path=str(Path(tmp) / "orders.jsonl"))
            self.assertEqual(ex._resolve_live_synth_router_enabled(), bool(rb["enable_live_synth_split_router"]))
            v8_ex = ex._resolve_v8_synth_cfg()
            self.assertEqual(v8_ex["synth_split_min_savings_bps"], float(rb["synth_split_min_savings_bps"]))
            self.assertEqual(v8_ex["synth_split_min_relayer_quota_headroom"], int(rb["synth_split_min_relayer_quota_headroom"]))
            self.assertEqual(v8_ex["synth_split_min_opp_depth_mult"], float(rb["synth_split_min_opp_depth_mult"]))
            self.assertEqual(v8_ex["synth_split_confirm_timeout_sec"], float(rb["synth_split_confirm_timeout_sec"]))
            v8_rb = get_v8_riskless_boxes_config()
            for k in v8_keys:
                self.assertEqual(v8_rb.get(k), rb.get(k))

    # ------------------------------------------------------------------
    # 17. `D-011` Hook B: `opp_bid_depth >= 2.0 * q_int` Guard Before Live Split
    # ------------------------------------------------------------------
    def test_17_hook_b_opp_bid_depth_2x_guard_blocks_thin_book_and_executes_deep_book(self) -> None:
        """Verifies Hook B rejects thin complementary bids (`< 2.0 * q_int`) BEFORE `splitPosition` and executes at `>= 2.0 * q_int`."""
        with tempfile.TemporaryDirectory() as tmp:
            ex = PolymarketLiveExecutor(dry_run=True, ledger_path=str(Path(tmp) / "orders.jsonl"))
            split_calls = []
            ex.attempt_onchain_split_position = lambda cid, sh, **kw: (
                split_calls.append((cid, sh)) or {"success": True, "shares": sh, "tx_hash": "0xsplit_2x"}
            )
            target_bk = {"bids": [{"price": "0.52", "size": "50"}], "asks": [{"price": "0.56", "size": "50"}]}
            thin_opp_bk = {"bids": [{"price": "0.47", "size": "15"}], "asks": [{"price": "0.49", "size": "50"}]}

            # 15 shares < 2.0 * 10 = 20 shares -> MUST block BEFORE splitPosition!
            res_thin = ex.execute_v8_binary_synth_acquisition(
                trade_id="T_THIN_OPP",
                market_id="7029001",
                condition_id="0x" + "11" * 32,
                target_side="YES",
                target_token_id="900101",
                opp_token_id="900102",
                shares=10.0,
                target_book=target_bk,
                opp_book=thin_opp_bk,
                fee_rate=0.072,
                fee_exponent=1.0,
            )
            self.assertEqual(res_thin["route_decision"], "OPP_BID_DEPTH_INSUFFICIENT")
            self.assertFalse(res_thin["executed_synth"])
            self.assertEqual(len(split_calls), 0)

            # 24 shares >= 2.0 * 10 = 20 shares & live config enabled -> splits & FOK-sells cleanly!
            deep_opp_bk = {"bids": [{"price": "0.47", "size": "24"}], "asks": [{"price": "0.49", "size": "50"}]}
            res_deep = ex.execute_v8_binary_synth_acquisition(
                trade_id="T_DEEP_OPP",
                market_id="7029001",
                condition_id="0x" + "11" * 32,
                target_side="YES",
                target_token_id="900101",
                opp_token_id="900102",
                shares=10.0,
                target_book=target_bk,
                opp_book=deep_opp_bk,
                fee_rate=0.072,
                fee_exponent=1.0,
            )
            self.assertEqual(res_deep["route_decision"], "SYNTH_SPLIT_SELL_FILLED")
            self.assertTrue(res_deep["executed_synth"])
            self.assertEqual(len(split_calls), 1)

    # ------------------------------------------------------------------
    # 18. Engine 2B (`LP_2B_POST_CLINCH_TAIL_LOCK`): `$0.999` Resting Exit Ask
    # ------------------------------------------------------------------
    def test_18_engine_2b_lp_post_clinch_tail_lock_0999_resting_ask_and_safety_guards(self) -> None:
        """Verifies Engine 2B maintains `$0.999` resting exit ask on held post-clinch carry (`basis <= 0.998`) and blocks unsafe/KMIA."""
        from types import SimpleNamespace
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            manage_v8_lp_2b_post_clinch_tail_lock,
        )

        now_ts = 1_794_733_200.0
        with tempfile.TemporaryDirectory() as tmp:
            ex = PolymarketLiveExecutor(dry_run=True, ledger_path=str(Path(tmp) / "orders.jsonl"))
            ex._tick_size_cache["910201"] = 0.001
            harv = SimpleNamespace(
                executor=ex,
                active_positions={
                    "CLINCH_WIN_1": {
                        "trade_id": "CLINCH_WIN_1",
                        "market_id": "910200",
                        "condition_id": "0x" + "22" * 32,
                        "token_id": "910201",
                        "opp_token_id": "910202",
                        "target_token": "YES",
                        "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                        "is_single_leg_lock": True,
                        "status": "POSITION_CONFIRMED",
                        "remaining_shares": 25.0,
                        "cost_per_share": 0.975,
                        "daily_pool_usd": 120.0,
                        "rewards_min_size": 20.0,
                        "rewards_max_spread_cents": 2.0,
                        "holding_rewards_enabled": True,
                        "_latest_book": {
                            "bids": [{"price": "0.992", "size": "100"}],
                            "asks": [{"price": "0.999", "size": "80"}],
                        },
                    },
                    "BASIS_TOO_HIGH": {
                        "trade_id": "BASIS_TOO_HIGH",
                        "market_id": "910205",
                        "token_id": "910206",
                        "target_token": "YES",
                        "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                        "is_single_leg_lock": True,
                        "status": "POSITION_CONFIRMED",
                        "remaining_shares": 25.0,
                        "cost_per_share": 0.999,
                        "daily_pool_usd": 100.0,
                        "rewards_min_size": 20.0,
                        "rewards_max_spread_cents": 2.0,
                        "_latest_book": {
                            "bids": [{"price": "0.992", "size": "100"}],
                            "asks": [{"price": "0.999", "size": "80"}],
                        },
                    },
                    "KMIA_LOCKED": {
                        "trade_id": "KMIA_LOCKED",
                        "market_id": "6707503",
                        "token_id": "910299",
                        "target_token": "NO",
                        "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                        "is_single_leg_lock": True,
                        "status": "POSITION_CONFIRMED",
                        "remaining_shares": 35.0,
                        "cost_per_share": 0.95,
                        "daily_pool_usd": 100.0,
                    },
                },
            )
            r1 = manage_v8_lp_2b_post_clinch_tail_lock(harv, now_ts=now_ts)
            self.assertEqual(r1["posted_count"], 1)
            p_win = harv.active_positions["CLINCH_WIN_1"]
            self.assertTrue(p_win.get("v8_lp_2b_active"))
            self.assertAlmostEqual(p_win["target_exit_price"], 0.999, places=4)
            self.assertGreaterEqual(p_win["v8_lp_2b_eval"]["worst_case_single_fill_pnl_per_share"], 0.0)
            self.assertIsNone(harv.active_positions["BASIS_TOO_HIGH"].get("exit_order_id"))
            self.assertIsNone(harv.active_positions["KMIA_LOCKED"].get("exit_order_id"))

            # Subsequent poll keeps existing $0.999 order without churning
            r2 = manage_v8_lp_2b_post_clinch_tail_lock(harv, now_ts=now_ts + 1.0)
            self.assertEqual(r2["kept_count"], 1)
            self.assertEqual(r2["posted_count"], 0)

    # ------------------------------------------------------------------
    # 19. Engine 2A (`LP_2A_COVER_FLOOR_COMPLETE_SET`): Entry Gates & Branch (a) Both Filled
    # ------------------------------------------------------------------
    def test_19_engine_2a_cover_floor_complete_set_entry_gates_and_branch_a_both_filled(self) -> None:
        """Verifies Engine 2A candidate JSON ingestion (`<=22%` NAV = $58 at $264, 1-slot cap, reservation) & Branch (a) both asks filled."""
        from types import SimpleNamespace
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            step_v8_lp_2a_cover_floor_orchestrator,
        )

        now_ts = 1_794_733_200.0
        with tempfile.TemporaryDirectory() as tmp:
            cand_file = Path(tmp) / "v8_lp_cover_floor_candidates.json"
            cand_doc = {
                "schema_version": "dominus_v8_lp_2a_cover_floor_v1",
                "generated_ts": now_ts,
                "candidates": [
                    {
                        "market_id": "910001",
                        "event_id": "ev_910001",
                        "condition_id": "0x" + "33" * 32,
                        "yes_token_id": "9100011",
                        "no_token_id": "9100012",
                        "neg_risk": False,
                        "uma_status": "none",
                        "end_ts": now_ts + 86400.0,
                        "mode": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "opportunity_class": "CLASS_B",
                        "a_yes": 0.51,
                        "ask_yes_px": 0.51,
                        "a_no": 0.51,
                        "ask_no_px": 0.51,
                        "tick_size": 0.001,
                        "min_order_size": 5.0,
                        "our_quote_shares": 50.0,  # $50 <= 22% * $264.05 = $58.09!
                        "rewards_min_size": 50.0,
                        "rewards_max_spread_cents": 3.0,
                        "daily_pool_usd": 180.0,
                        "holding_rewards_enabled": True,
                        "fee_rate": 0.0,
                        "fee_exponent": 1.0,
                    },
                    {
                        "market_id": "910002",
                        "event_id": "ev_910002",
                        "condition_id": "0x" + "44" * 32,
                        "yes_token_id": "9100021",
                        "no_token_id": "9100022",
                        "mode": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "opportunity_class": "CLASS_B",
                        "a_yes": 0.51,
                        "a_no": 0.51,
                        "our_quote_shares": 20.0,
                        "rewards_min_size": 20.0,
                        "rewards_max_spread_cents": 3.0,
                        "daily_pool_usd": 120.0,
                    },
                ],
            }
            cand_file.write_text(json.dumps(cand_doc), encoding="utf-8")

            ex = PolymarketLiveExecutor(dry_run=True, ledger_path=str(Path(tmp) / "orders.jsonl"))
            ex.attempt_onchain_split_position = lambda cid, sh, **kw: {
                "success": True, "shares": sh, "tx_hash": "0xsplit_lp2a"
            }
            books = {
                "9100011": {
                    "_ws_ts": now_ts - 0.5,
                    "bids": [{"price": "0.495", "size": "150"}],
                    "asks": [{"price": "0.505", "size": "150"}],
                },
                "9100012": {
                    "_ws_ts": now_ts - 0.5,
                    "bids": [{"price": "0.495", "size": "150"}],
                    "asks": [{"price": "0.505", "size": "150"}],
                },
            }
            ex.get_market_book = lambda tid: books[str(tid)]

            harv = SimpleNamespace(
                dry_run=True,
                executor=ex,
                active_positions={},
                closed_positions=[],
                closed_trades=[],
                _last_known_collateral=264.05,
                _v8_lp_2a_candidates_path=str(cand_file),
                _riskless_boxes_cfg={"enable_v8_lp_2a_cover_floor_complete_set": True},
            )
            r_enter = step_v8_lp_2a_cover_floor_orchestrator(harv, now_ts=now_ts)
            self.assertIsNotNone(r_enter["entered"])
            self.assertEqual(r_enter["active_slots"], 1)
            self.assertEqual(r_enter["entered"]["entry_shares"], 50.0)
            # Liquid cash remaining: $264.05 - $50.00 = $214.05 (>= $206 fast-arb liquidity!)
            self.assertAlmostEqual(harv._last_known_collateral, 214.05, places=2)
            ledger = harv._capital_reservation_ledger
            self.assertEqual(len(ledger.active_records), 1)

            # 1-slot concurrency cap blocks entering second market while slot 1 is active
            r_cap = step_v8_lp_2a_cover_floor_orchestrator(harv, now_ts=now_ts + 1.0)
            self.assertIsNone(r_cap["entered"])
            self.assertEqual(r_cap["active_slots"], 1)

            # Branch (a): Both asks fill @ $0.51 + $0.51 = $1.02/sh -> +$1.00 profit on 50 sh, reservation released!
            pos_open = next(iter(harv.active_positions.values()))
            oid_y = pos_open["ask_yes_order_id"]
            oid_n = pos_open["ask_no_order_id"]
            ex.get_order_fill_summary = lambda oid, _tid=None: {
                "matched_size": 50.0,
                "avg_fill_price": 0.51,
                "gross_cash": 25.50,
                "fee_usd": 0.0,
                "status": "MATCHED",
            } if oid in (oid_y, oid_n) else None
            cand_file.unlink()  # prevent immediate re-entry after close
            r_close_a = step_v8_lp_2a_cover_floor_orchestrator(harv, now_ts=now_ts + 2.0)
            self.assertEqual(len(r_close_a["closed"]), 1)
            self.assertEqual(r_close_a["closed"][0]["close_reason"], "LP_2A_BOTH_ASKS_FILLED_COMPLETE_SET")
            self.assertAlmostEqual(r_close_a["closed"][0]["net_pnl_usd"], 1.00, places=4)
            self.assertEqual(len(harv.active_positions), 0)
            self.assertEqual(len(ledger.active_records), 0)
            self.assertAlmostEqual(harv._last_known_collateral, 265.05, places=2)

    # ------------------------------------------------------------------
    # 20. Engine 2A Branch (b): `0` Legs Filled + Floor Breach / Stale WS -> Cancel & `$0`-Loss Merge
    # ------------------------------------------------------------------
    def test_20_engine_2a_branch_b_zero_legs_filled_floor_drop_or_ws_stale_cancels_and_merges_zero_loss(self) -> None:
        """Verifies Branch (b) cancels both unfilled asks & merges complete set (`$0.00` loss) on floor drop or `>5s` WS staleness."""
        from types import SimpleNamespace
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            step_v8_lp_2a_cover_floor_orchestrator,
            sync_harvester_capital_reservation_ledger,
        )

        now_ts = 1_794_733_500.0
        with tempfile.TemporaryDirectory() as tmp:
            ex = PolymarketLiveExecutor(dry_run=True, ledger_path=str(Path(tmp) / "orders.jsonl"))
            merged_calls = []
            ex.merge_complete_set_positions = lambda cid, sh, **kw: (
                merged_calls.append((cid, sh)) or {"merged": True, "success": True, "merged_pairs": sh}
            )
            harv = SimpleNamespace(
                dry_run=True,
                executor=ex,
                active_positions={},
                closed_positions=[],
                closed_trades=[],
                _last_known_collateral=244.05,
                _v8_lp_2a_candidates_path=str(Path(tmp) / "none.json"),
                _riskless_boxes_cfg={"enable_v8_lp_2a_cover_floor_complete_set": True},
            )
            ledger = sync_harvester_capital_reservation_ledger(harv, now_ts=now_ts)
            ledger.reserve_order(
                reservation_id="RES_B1",
                market_id="910010",
                instrument_id="Y|N",
                family_code="RISKLESS_LP_2A",
                sleeve_name="LP_2A_COVER_FLOOR_COMPLETE_SET",
                requested_notional_usd=20.0,
                now_ts=now_ts,
            )
            ledger.record_partial_fill("RES_B1", delta_filled_notional_usd=20.0, collat_drop_delta_usd=20.0, now_ts=now_ts)
            harv._inflight_candidate_reservations = {"RES_B1"}

            # Subcase 1: NO bid drops from 0.495 to 0.488 -> 1-leg floor = 0.51 + 0.488 - 1.0 = -0.002 < +0.0005 -> instant merge!
            harv.active_positions["LP2A_B1"] = {
                "trade_id": "LP2A_B1",
                "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "market_id": "910010",
                "condition_id": "0x" + "55" * 32,
                "yes_token_id": "9100101",
                "no_token_id": "9100102",
                "ask_yes_order_id": "OID_B1_Y",
                "ask_no_order_id": "OID_B1_N",
                "ask_yes_px": 0.51,
                "ask_no_px": 0.51,
                "entry_shares": 20.0,
                "notional_usd": 20.0,
                "v6_reservation_id": "RES_B1",
                "_latest_yes_book": {"_ws_ts": now_ts - 0.5, "bids": [{"price": "0.502", "size": "80"}], "asks": [{"price": "0.512", "size": "80"}]},
                "_latest_no_book": {"_ws_ts": now_ts - 0.5, "bids": [{"price": "0.488", "size": "80"}], "asks": [{"price": "0.498", "size": "80"}]},
            }
            rb1 = step_v8_lp_2a_cover_floor_orchestrator(harv, now_ts=now_ts)
            self.assertEqual(len(rb1["closed"]), 1)
            self.assertEqual(rb1["closed"][0]["close_reason"], "MERGED_ZERO_LOSS_FLOOR_BREACH")
            self.assertAlmostEqual(rb1["closed"][0]["net_pnl_usd"], 0.0, places=6)
            self.assertEqual(len(merged_calls), 1)
            self.assertEqual(len(ledger.active_records), 0)

            # Subcase 2: WS book stale `> 5.0s` (`_ws_ts = now_ts - 7.5`) -> instant cancel & $0-loss merge!
            harv.active_positions["LP2A_B2"] = {
                "trade_id": "LP2A_B2",
                "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "market_id": "910011",
                "condition_id": "0x" + "66" * 32,
                "yes_token_id": "9100111",
                "no_token_id": "9100112",
                "ask_yes_order_id": "OID_B2_Y",
                "ask_no_order_id": "OID_B2_N",
                "ask_yes_px": 0.51,
                "ask_no_px": 0.51,
                "entry_shares": 20.0,
                "notional_usd": 20.0,
                "_latest_yes_book": {"_ws_ts": now_ts - 7.5, "bids": [{"price": "0.495", "size": "80"}], "asks": [{"price": "0.505", "size": "80"}]},
                "_latest_no_book": {"_ws_ts": now_ts - 7.5, "bids": [{"price": "0.495", "size": "80"}], "asks": [{"price": "0.505", "size": "80"}]},
            }
            rb2 = step_v8_lp_2a_cover_floor_orchestrator(harv, now_ts=now_ts)
            self.assertEqual(len(rb2["closed"]), 1)
            self.assertEqual(rb2["closed"][0]["close_reason"], "MERGED_ZERO_LOSS_WS_STALE")
            self.assertAlmostEqual(rb2["closed"][0]["net_pnl_usd"], 0.0, places=6)
            self.assertEqual(len(merged_calls), 2)

    # ------------------------------------------------------------------
    # 21. Engine 2A Branch (c): 1 Leg Filled Cover-Floor FOK Unwind + `CLASS_C` Firewall
    # ------------------------------------------------------------------
    def test_21_engine_2a_branch_c_single_leg_filled_fok_cover_unwind_and_class_c_firewall(self) -> None:
        """Verifies Branch (c) cancels unfilled ask & FOK-sells remaining leg locking positive profit, and `CLASS_C`/`Family-L` stay blocked."""
        from types import SimpleNamespace
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            step_v8_lp_2a_cover_floor_orchestrator,
        )
        from src.polymarket_research.stage_c_zero_loss_velocity import (
            check_strict_pure_riskless_candidate_gate,
        )

        now_ts = 1_794_733_800.0
        with tempfile.TemporaryDirectory() as tmp:
            ex = PolymarketLiveExecutor(dry_run=True, ledger_path=str(Path(tmp) / "orders.jsonl"))
            # YES ask filled 20 sh @ $0.51 ($10.20); NO bid steps down to $0.4903 -> floor +$0.0003/sh (< +$0.0005 trigger, still > $0.00!)
            ex.get_order_fill_summary = lambda oid, _tid=None: (
                {"matched_size": 20.0, "avg_fill_price": 0.51, "gross_cash": 10.20, "fee_usd": 0.0, "status": "MATCHED"}
                if oid == "OID_C_Y"
                else {"matched_size": 0.0, "avg_fill_price": 0.0, "gross_cash": 0.0, "fee_usd": 0.0, "status": "LIVE"}
            )
            unwind_calls = []
            ex.execute_unwind_order = lambda tok, size, side="SELL", min_price=0.01, **kw: (
                unwind_calls.append((tok, size, min_price, kw.get("strict_fok")))
                or {"success": True, "matched_size": size, "taking_amount": round(size * 0.492, 4), "fee_usd": 0.0}
            )
            harv = SimpleNamespace(
                dry_run=True,
                enforce_pure_riskless_mode=True,
                executor=ex,
                active_positions={
                    "LP2A_C1": {
                        "trade_id": "LP2A_C1",
                        "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "market_id": "910020",
                        "condition_id": "0x" + "77" * 32,
                        "token_id": "9100201",
                        "yes_token_id": "9100201",
                        "no_token_id": "9100202",
                        "ask_yes_order_id": "OID_C_Y",
                        "ask_no_order_id": "OID_C_N",
                        "ask_yes_px": 0.51,
                        "ask_no_px": 0.51,
                        "entry_shares": 20.0,
                        "remaining_shares": 20.0,
                        "entry_cost_usd": 20.0,
                        "credited_leg_cash_usd": 0.0,
                        "notional_usd": 20.0,
                        "tick_size": 0.0001,
                        "_latest_yes_book": {"_ws_ts": now_ts - 0.3, "bids": [{"price": "0.505", "size": "80"}], "asks": [{"price": "0.515", "size": "80"}]},
                        "_latest_no_book": {"_ws_ts": now_ts - 0.3, "bids": [{"price": "0.4950", "size": "80"}], "asks": [{"price": "0.505", "size": "80"}]},
                    }
                },
                closed_positions=[],
                closed_trades=[],
                _last_known_collateral=244.05,
                _v8_lp_2a_candidates_path=str(Path(tmp) / "none.json"),
                _riskless_boxes_cfg={"enable_v8_lp_2a_cover_floor_complete_set": True},
            )
            # Step 1: YES ask filled ($10.20), NO cover floor intact (+$0.005/sh >= +$0.0005) -> keeps resting & syncs bankroll + token_id!
            rc_hold = step_v8_lp_2a_cover_floor_orchestrator(harv, now_ts=now_ts)
            self.assertEqual(len(rc_hold["closed"]), 0)
            self.assertAlmostEqual(harv._last_known_collateral, 254.25, places=4)
            self.assertEqual(harv.active_positions["LP2A_C1"]["token_id"], "9100202")
            self.assertEqual(harv.active_positions["LP2A_C1"]["remaining_shares"], 20.0)

            # Step 2: NO bid steps down to $0.4902 -> floor +$0.0002/sh (< +$0.0005 trigger, still > $0.00!) -> instant FOK unwind!
            harv.active_positions["LP2A_C1"]["_latest_no_book"] = {
                "_ws_ts": now_ts + 0.5,
                "bids": [{"price": "0.4902", "size": "80"}],
                "asks": [{"price": "0.502", "size": "80"}],
            }
            rc = step_v8_lp_2a_cover_floor_orchestrator(harv, now_ts=now_ts + 1.0)
            self.assertEqual(len(rc["closed"]), 1)
            self.assertEqual(rc["closed"][0]["close_reason"], "LP_2A_SINGLE_LEG_COVER_FLOOR_FOK_UNWOUND")
            # $10.20 (YES maker) + $9.84 (NO FOK @ 0.492) - $20.00 = +$0.04 positive cover-floor profit, zero double-count ($244.05 + $20.04 = $264.09)!
            self.assertAlmostEqual(rc["closed"][0]["net_pnl_usd"], 0.04, places=4)
            self.assertAlmostEqual(harv._last_known_collateral, 264.09, places=4)
            self.assertEqual(len(unwind_calls), 1)
            self.assertEqual(unwind_calls[0][0], "9100202")
            self.assertTrue(unwind_calls[0][3])  # strict_fok=True

            # Verify CLASS_C (`LP_2A_UNHEDGED_MIDBOOK_SHADOW`) and `FAMILY_L_MAKER_FOK_ENVELOPE` stay HARD-BLOCKED in Stage C!
            rb_strict = {"strict_pure_riskless_mode": True}
            v_cls_c = check_strict_pure_riskless_candidate_gate(
                harv,
                {"mode": "LP_2A_UNHEDGED_MIDBOOK_SHADOW", "opportunity_class": "CLASS_C", "market_id": "910099"},
                rb_strict,
            )
            self.assertIsNotNone(v_cls_c)
            v_mode_c = check_strict_pure_riskless_candidate_gate(
                harv,
                {"mode": "LP_2A_UNHEDGED_MIDBOOK_SHADOW", "opportunity_class": "CLASS_B", "market_id": "910099"},
                rb_strict,
            )
            self.assertIn("PURE_RISKLESS_UNHEDGED_MIDBOOK_LP_BLOCKED", str(v_mode_c))
            v_fam_l = check_strict_pure_riskless_candidate_gate(
                harv,
                {"box_type": "FAMILY_L_MAKER_FOK_ENVELOPE", "sleeve_source": "V7_FAMILY_L_MAKER_FOK_ENVELOPE"},
                rb_strict,
            )
            self.assertIn("PURE_RISKLESS_TWO_LEG_MAKER_BLOCKED", str(v_fam_l))

    # ------------------------------------------------------------------
    # 22. Engine 3 (`enable_v8_ws_flash_split_overround`): Dual FOK + `$0`-Loss Merge Fallback
    # ------------------------------------------------------------------
    def test_22_engine_3_ws_flash_split_overround_dual_fok_and_merge_fallback(self) -> None:
        """Verifies Engine 3 `splitPosition(Q)` -> dual FOK `SELL YES + SELL NO` (`>1.004`, `depth>=2x`, Relayer>=6) & merge fallback."""
        from types import SimpleNamespace
        from src.polymarket_research.polymarket_live_executor import RelayerRateLimiter
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            execute_v8_ws_flash_split_overround,
        )
        from src.polymarket_research.stage_c_zero_loss_velocity import (
            check_strict_pure_riskless_candidate_gate,
            is_verified_full_throttle_2leg_box,
        )

        now_ts = 1_794_734_000.0
        with tempfile.TemporaryDirectory() as tmp:
            ex = PolymarketLiveExecutor(dry_run=True, ledger_path=str(Path(tmp) / "orders.jsonl"))
            split_calls = []
            merge_calls = []
            ex.attempt_onchain_split_position = lambda cid, sh, **kw: (
                split_calls.append((cid, sh)) or {"success": True, "shares": sh, "tx_hash": "0xsplit_ovr"}
            )
            ex.merge_complete_set_positions = lambda cid, sh, **kw: (
                merge_calls.append((cid, sh)) or {"merged": True, "success": True, "merged_pairs": sh}
            )
            harv = SimpleNamespace(
                dry_run=True,
                enforce_pure_riskless_mode=True,
                executor=ex,
                risk_config={"enable_v8_ws_flash_split_overround": True, "v8_ws_flash_split_max_clip_usd": 20.0},
                active_positions={},
                closed_positions=[],
                closed_trades=[],
                _last_known_collateral=264.05,
            )

            # Stage C allowlist check for `V8_FLASH_SPLIT_OVERROUND`
            ft_cand = {
                "box_type": "CTF_OVERROUND",
                "sleeve_source": "V8_FLASH_SPLIT_OVERROUND",
                "opportunity_class": "CLASS_B",
                "rule_verified": True,
                "atomic_split_sell_rollback_verified": True,
                "min_state_net_payoff_usd": 0.12,
                "market_id": "920001",
                "condition_id": "0x" + "88" * 32,
                "yes_token_id": "9200011",
                "no_token_id": "9200012",
                "neg_risk": False,
            }
            self.assertTrue(is_verified_full_throttle_2leg_box(ft_cand))
            self.assertIsNone(check_strict_pure_riskless_candidate_gate(harv, ft_cand, {"strict_pure_riskless_mode": True}))

            # (a) Thin depth (`8` shares -> `8 / 2.0 = 4 < 5` min shares) -> blocked before split!
            r_thin = execute_v8_ws_flash_split_overround(
                harv,
                market_id="920001",
                condition_id="0x" + "88" * 32,
                yes_token_id="9200011",
                no_token_id="9200012",
                yes_book={"bids": [{"price": "0.52", "size": "8"}], "asks": [{"price": "0.55", "size": "50"}]},
                no_book={"bids": [{"price": "0.50", "size": "8"}], "asks": [{"price": "0.53", "size": "50"}]},
                now_ts=now_ts,
            )
            self.assertFalse(r_thin["executed"])
            self.assertEqual(r_thin["reason"], "INSUFFICIENT_DEPTH_2X_OR_BUDGET")
            self.assertEqual(len(split_calls), 0)

            # (b) Deep overround (`0.52 + 0.50 = 1.02 > 1.004`, `40` sh depth -> `Q = 20` sh) -> splits & dual-FOK fills!
            y_deep = {"bids": [{"price": "0.52", "size": "40"}], "asks": [{"price": "0.55", "size": "50"}]}
            n_deep = {"bids": [{"price": "0.50", "size": "40"}], "asks": [{"price": "0.53", "size": "50"}]}
            r_ok = execute_v8_ws_flash_split_overround(
                harv,
                market_id="920001",
                condition_id="0x" + "88" * 32,
                yes_token_id="9200011",
                no_token_id="9200012",
                yes_book=y_deep,
                no_book=n_deep,
                now_ts=now_ts,
            )
            self.assertTrue(r_ok["executed"])
            self.assertEqual(r_ok["shares"], 20.0)
            self.assertAlmostEqual(r_ok["net_pnl_usd"], 0.40, places=4)
            self.assertEqual(len(split_calls), 1)

            # (c) Dual FOK kill on the wire -> instant `$0.00`-loss `merge_complete_set_positions` fallback!
            ex.execute_atomic_box_overround_unwind = lambda *_a, **_kw: {
                "success": False,
                "partial_leg_unwind": False,
                "outcome_unknown": False,
            }
            r_kill = execute_v8_ws_flash_split_overround(
                harv,
                market_id="920002",
                condition_id="0x" + "99" * 32,
                yes_token_id="9200021",
                no_token_id="9200022",
                yes_book=y_deep,
                no_book=n_deep,
                now_ts=now_ts + 1.0,
            )
            self.assertFalse(r_kill["executed"])
            self.assertEqual(r_kill["reason"], "FOK_KILLED_MERGED_ZERO_LOSS")
            self.assertTrue(r_kill["raced_fallback_merged"])
            self.assertEqual(len(merge_calls), 1)

            # (d) Relayer headroom `< 6` blocks BEFORE calling `splitPosition`
            rl = RelayerRateLimiter(max_per_min=24, window_sec=60.0)
            for _ in range(19):  # 5 free < 6 required
                rl.allow_and_record()
            ex._relayer_rate_limiter = rl
            r_rl = execute_v8_ws_flash_split_overround(
                harv,
                market_id="920003",
                condition_id="0x" + "aa" * 32,
                yes_token_id="9200031",
                no_token_id="9200032",
                yes_book=y_deep,
                no_book=n_deep,
                now_ts=now_ts + 2.0,
            )
            self.assertFalse(r_rl["executed"])
            self.assertIn("RELAYER_QUOTA_BLOCKED", r_rl["reason"])
            self.assertEqual(len(split_calls), 2)

    # ------------------------------------------------------------------
    # 23. `#37` Fixes 1 & 5: `LP_2A` Partial-Fill Merge+Unwind, Partial-FAK Persistence, Entry Rollback & Live Collateral Sync
    # ------------------------------------------------------------------
    def test_23_engine_2a_partial_retail_fill_merge_plus_partial_fak_persist_and_entry_rollback_safety(self) -> None:
        """Verifies `#37` Fixes 1 & 5: partial retail fill merges `paired_rem` + unwinds `excess_sh` (persisting partial FAK), rollback failure registers `pos_entry`, and live mode syncs RPC collateral."""
        from types import SimpleNamespace
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            _v8_sync_harvester_collateral,
            step_v8_lp_2a_cover_floor_orchestrator,
        )

        now_ts = 1_794_735_000.0
        with tempfile.TemporaryDirectory() as tmp:
            ex = PolymarketLiveExecutor(dry_run=True, ledger_path=str(Path(tmp) / "orders.jsonl"))

            # --- Subcase (a): Partial retail fill (5/20 YES @ $0.51 = $2.55) + WS stale -> merges 15 pairs ($15) + partial FAK 2/5 then 3/3 NO unwind ---
            ex.get_order_fill_summary = lambda oid, _tid=None: (
                {"matched_size": 5.0, "avg_fill_price": 0.51, "gross_cash": 2.55, "fee_usd": 0.0, "status": "LIVE"}
                if oid == "OID_P_Y"
                else {"matched_size": 0.0, "avg_fill_price": 0.0, "gross_cash": 0.0, "fee_usd": 0.0, "status": "LIVE"}
            )
            merged_pairs_log = []
            ex.merge_complete_set_positions = lambda cid, sh, **kw: (
                merged_pairs_log.append((cid, sh)) or {"merged": True, "success": True, "merged_pairs": sh}
            )
            unwind_calls_p = []

            def _partial_then_complete_unwind(tok, size, side="SELL", min_price=0.01, **kw):
                unwind_calls_p.append((tok, round(float(size), 4), bool(kw.get("strict_fok"))))
                if len(unwind_calls_p) == 1:
                    # First call: strict_fok=True misses full size -> triggers FAK fallback
                    return {"success": False, "matched_size": 0.0, "outcome_unknown": False}
                if len(unwind_calls_p) == 2:
                    # Second call (FAK fallback on Tick 1): partially fills 2.0 of 5.0 excess NO shares @ $0.495 ($0.99)
                    return {"success": False, "partial": True, "matched_size": 2.0, "taking_amount": 0.99, "fee_usd": 0.0}
                # Third call (Tick 2): fills ONLY the remaining 3.0 excess NO shares @ $0.495 ($1.485)
                return {"success": True, "matched_size": float(size), "taking_amount": round(float(size) * 0.495, 4), "fee_usd": 0.0}

            ex.execute_unwind_order = _partial_then_complete_unwind
            harv_p = SimpleNamespace(
                dry_run=True,
                executor=ex,
                active_positions={
                    "LP2A_PART_1": {
                        "trade_id": "LP2A_PART_1",
                        "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "market_id": "930001",
                        "condition_id": "0x" + "a1" * 32,
                        "yes_token_id": "9300011",
                        "no_token_id": "9300012",
                        "ask_yes_order_id": "OID_P_Y",
                        "ask_no_order_id": "OID_P_N",
                        "ask_yes_px": 0.51,
                        "ask_no_px": 0.51,
                        "entry_shares": 20.0,
                        "entry_cost_usd": 20.0,
                        "notional_usd": 20.0,
                        "tick_size": 0.001,
                        "_latest_yes_book": {"_ws_ts": now_ts - 8.0, "bids": [{"price": "0.495", "size": "80"}], "asks": [{"price": "0.505", "size": "80"}]},
                        "_latest_no_book": {"_ws_ts": now_ts - 8.0, "bids": [{"price": "0.495", "size": "80"}], "asks": [{"price": "0.505", "size": "80"}]},
                    }
                },
                closed_positions=[],
                closed_trades=[],
                _last_known_collateral=244.05,
                _v8_lp_2a_candidates_path=str(Path(tmp) / "none.json"),
                _riskless_boxes_cfg={"enable_v8_lp_2a_cover_floor_complete_set": True},
            )
            r_t1 = step_v8_lp_2a_cover_floor_orchestrator(harv_p, now_ts=now_ts)
            self.assertEqual(len(r_t1["closed"]), 0)
            self.assertEqual(merged_pairs_log, [("0x" + "a1" * 32, 15.0)])
            pos_mid = harv_p.active_positions["LP2A_PART_1"]
            self.assertEqual(pos_mid["status_note"], "LP_2A_PARTIAL_FAK_UNWIND_PERSISTED")
            self.assertAlmostEqual(pos_mid["merged_pair_shares"], 15.0, places=4)
            self.assertAlmostEqual(pos_mid["filled_no_shares"], 2.0, places=4)
            self.assertAlmostEqual(pos_mid["remaining_shares"], 3.0, places=4)
            self.assertEqual(pos_mid["token_id"], "9300012")

            # Tick 2: unwinds ONLY the 3.0 remaining NO shares (zero double-sell!) and closes cleanly
            r_t2 = step_v8_lp_2a_cover_floor_orchestrator(harv_p, now_ts=now_ts + 1.0)
            self.assertEqual(len(r_t2["closed"]), 1)
            self.assertEqual(unwind_calls_p[-1][1], 3.0)
            self.assertEqual(r_t2["closed"][0]["close_reason"], "LP_2A_PARTIAL_FILL_MERGED_AND_UNWOUND")
            # Payout = $2.55 (5 YES) + $15.00 (15 merged pairs) + $0.99 (2 NO FAK) + $1.485 (3 NO FOK) = $20.025 -> +$0.025 net PnL!
            self.assertAlmostEqual(r_t2["closed"][0]["net_pnl_usd"], 0.025, places=4)
            self.assertAlmostEqual(harv_p._last_known_collateral, 244.05 + 20.025, places=4)
            self.assertEqual(len(harv_p.active_positions), 0)

            # --- Subcase (b): Post-split entry rollback failure / `outcome_unknown` registers `pos_entry` (`0` orphaned split shares!) ---
            cand_rb = Path(tmp) / "cand_rb.json"
            cand_rb.write_text(
                json.dumps(
                    {
                        "generated_ts": now_ts,
                        "candidates": [
                            {
                                "market_id": "930010",
                                "event_id": "ev_930010",
                                "condition_id": "0x" + "b2" * 32,
                                "yes_token_id": "9300101",
                                "no_token_id": "9300102",
                                "mode": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                                "opportunity_class": "CLASS_B",
                                "a_yes": 0.51,
                                "a_no": 0.51,
                                "tick_size": 0.001,
                                "our_quote_shares": 20.0,
                                "rewards_min_size": 20.0,
                                "rewards_max_spread_cents": 3.0,
                                "daily_pool_usd": 150.0,
                                "holding_rewards_enabled": True,
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            ex_rb = PolymarketLiveExecutor(dry_run=True, ledger_path=str(Path(tmp) / "orders_rb.jsonl"))
            ex_rb.attempt_onchain_split_position = lambda cid, sh, **kw: {"success": True, "shares": sh, "tx_hash": "0xsp_rb"}
            ex_rb.get_market_book = lambda _tid: {
                "_ws_ts": now_ts - 0.2,
                "bids": [{"price": "0.495", "size": "120"}],
                "asks": [{"price": "0.505", "size": "120"}],
            }
            rb_merge_calls = []
            # Subcase b1: `py_res` returns `outcome_unknown=True` -> MUST NOT merge while post is ambiguous, MUST register in `active_positions`!
            ex_rb.post_maker_exit_orders_batch = None
            ex_rb.post_maker_exit_order = lambda *_a, **_kw: {"success": False, "orderID": "", "outcome_unknown": True}
            ex_rb.merge_complete_set_positions = lambda cid, sh, **kw: (
                rb_merge_calls.append((cid, sh)) or {"merged": True, "success": True}
            )
            harv_rb = SimpleNamespace(
                dry_run=True,
                executor=ex_rb,
                active_positions={},
                closed_positions=[],
                closed_trades=[],
                _last_known_collateral=264.05,
                _v8_lp_2a_candidates_path=str(cand_rb),
                _riskless_boxes_cfg={
                    "enable_v8_lp_2a_cover_floor_complete_set": True,
                    "v8_lp_2a_quote_mode": "SPLIT_SELL",
                },
            )
            from unittest.mock import patch as _mock_patch
            from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER as _ggm_rb

            with _mock_patch.dict(
                _ggm_rb.snapshot["riskless_boxes"],
                {
                    "enable_v8_lp_2a_cover_floor_complete_set": True,
                    "v8_lp_2a_quote_mode": "SPLIT_SELL",
                    "v8_lp_2a_min_daily_pool_usd": 0.0,
                    "v8_lp_2a_min_est_daily_yield_usd": 0.0,
                    "v8_lp_2a_strict_calm_mode": False,
                },
            ):
                r_rb1 = step_v8_lp_2a_cover_floor_orchestrator(harv_rb, now_ts=now_ts)
            self.assertIsNotNone(r_rb1["entered"])
            self.assertEqual(len(rb_merge_calls), 0)  # Must NOT merge on ambiguous post!
            self.assertEqual(len(harv_rb.active_positions), 1)
            pos_rb = next(iter(harv_rb.active_positions.values()))
            self.assertTrue(pos_rb["post_outcome_unknown"])

            # Next tick: `get_open_orders` returns `[]` -> reconciles `post_outcome_unknown=False`, sees missing resting asks, merges 20 pairs cleanly!
            cand_rb.unlink()
            ex_rb.get_open_orders = lambda: []
            with _mock_patch.dict(
                _ggm_rb.snapshot["riskless_boxes"],
                {"enable_v8_lp_2a_cover_floor_complete_set": True, "v8_lp_2a_quote_mode": "SPLIT_SELL"},
            ):
                r_rb2 = step_v8_lp_2a_cover_floor_orchestrator(harv_rb, now_ts=now_ts + 2.0)
            self.assertEqual(len(r_rb2["closed"]), 1)
            self.assertEqual(len(rb_merge_calls), 1)
            self.assertEqual(len(harv_rb.active_positions), 0)
            self.assertEqual(len(harv_rb._capital_reservation_ledger.active_records), 0)
            self.assertAlmostEqual(harv_rb._last_known_collateral, 264.05, places=4)

            # Subcase b2: `pn_res` fails cleanly AND rollback `merge_complete_set_positions` returns `merged=False` -> registers `pos_entry`!
            cand_rb.write_text(
                json.dumps(
                    {
                        "generated_ts": now_ts + 3.0,
                        "candidates": [
                            {
                                "market_id": "930011",
                                "event_id": "ev_930011",
                                "condition_id": "0x" + "c3" * 32,
                                "yes_token_id": "9300111",
                                "no_token_id": "9300112",
                                "mode": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                                "opportunity_class": "CLASS_B",
                                "a_yes": 0.51,
                                "a_no": 0.51,
                                "tick_size": 0.001,
                                "our_quote_shares": 20.0,
                                "rewards_min_size": 20.0,
                                "rewards_max_spread_cents": 3.0,
                                "daily_pool_usd": 150.0,
                                "holding_rewards_enabled": True,
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            post_seq = [0]

            def _py_ok_pn_fail(*_a, **_kw):
                post_seq[0] += 1
                if post_seq[0] == 1:
                    return {"success": True, "orderID": "OID_RB_Y1"}
                return {"success": False, "orderID": "", "outcome_unknown": False, "error": "post_only_crossed"}

            ex_rb.post_maker_exit_order = _py_ok_pn_fail
            ex_rb.cancel_order = lambda *_a, **_kw: {"is_canceled": True, "matched": 0.0}
            ex_rb.merge_complete_set_positions = lambda *_a, **_kw: {"merged": False, "success": False, "error": "relayer_down"}
            r_rb3 = step_v8_lp_2a_cover_floor_orchestrator(harv_rb, now_ts=now_ts + 3.0)
            self.assertIsNotNone(r_rb3["entered"])
            self.assertEqual(len(harv_rb.active_positions), 1)  # Supervised instead of orphaned!

            # --- Subcase (c): Live authenticated mode uses authoritative `ex.get_collateral_balance()` (`0` arithmetic double-count) ---
            inval_cnt = [0]
            ex_live_sync = SimpleNamespace(
                is_authenticated=True,
                invalidate_collateral_cache=lambda: inval_cnt.__setitem__(0, inval_cnt[0] + 1),
                get_collateral_balance=lambda: 265.05,
            )
            harv_live_sync = SimpleNamespace(dry_run=False, _last_known_collateral=214.05, live_bankroll=214.05)
            synced_val = _v8_sync_harvester_collateral(harv_live_sync, ex_live_sync, delta_dry_run=51.00)
            self.assertEqual(inval_cnt[0], 1)
            self.assertAlmostEqual(synced_val, 265.05, places=4)
            self.assertAlmostEqual(harv_live_sync._last_known_collateral, 265.05, places=4)
            self.assertAlmostEqual(harv_live_sync.live_bankroll, 265.05, places=4)

    # ------------------------------------------------------------------
    # 24. `#37` Fix 2 & `#38.1`: Engine 3 Partial-Leg / Unmerged-Pair Supervision & WS Pair Key Resolution
    # ------------------------------------------------------------------
    def test_24_engine_3_ws_flash_split_overround_partial_leg_and_unmerged_pair_supervision(self) -> None:
        """Verifies Engine 3 supervises `partial_leg_unwind` & unmerged complete-set fallbacks in `active_positions` (`0` `PAAAccountant` drift)."""
        from types import SimpleNamespace
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            execute_v8_ws_flash_split_overround,
            register_c1_ws_pair_impl,
            scan_v8_ws_flash_split_overround_books,
        )

        now_ts = 1_794_736_000.0
        y_deep = {"_ws_ts": now_ts - 0.2, "bids": [{"price": "0.52", "size": "40"}], "asks": [{"price": "0.55", "size": "50"}]}
        n_deep = {"_ws_ts": now_ts - 0.2, "bids": [{"price": "0.50", "size": "40"}], "asks": [{"price": "0.53", "size": "50"}]}

        with tempfile.TemporaryDirectory() as tmp:
            ex = PolymarketLiveExecutor(dry_run=True, ledger_path=str(Path(tmp) / "orders.jsonl"))
            ex.attempt_onchain_split_position = lambda cid, sh, **kw: {"success": True, "shares": sh, "tx_hash": "0xsp_e3"}

            # (a) `partial_leg_unwind=True` + immediate unwind fails -> registers `CTFOVR_RESID_...` in `active_positions`
            ex.execute_atomic_box_overround_unwind = lambda *_a, **_kw: {
                "success": False,
                "partial_leg_unwind": True,
                "leg_a": {"filled": True, "taking_amount": 10.40, "fee_usd": 0.0},
                "leg_b": {"filled": False, "outcome_unknown": False},
            }
            ex.execute_unwind_order = lambda *_a, **_kw: {"success": False, "matched_size": 0.0, "outcome_unknown": False}
            harv_a = SimpleNamespace(
                dry_run=True,
                executor=ex,
                risk_config={"enable_v8_ws_flash_split_overround": True, "v8_ws_flash_split_max_clip_usd": 20.0},
                active_positions={},
                closed_positions=[],
                closed_trades=[],
                _last_known_collateral=264.05,
            )
            ra = execute_v8_ws_flash_split_overround(
                harv_a,
                market_id="940001",
                condition_id="0x" + "d4" * 32,
                yes_token_id="9400011",
                no_token_id="9400012",
                yes_book=y_deep,
                no_book=n_deep,
                now_ts=now_ts,
            )
            self.assertFalse(ra["executed"])
            self.assertTrue(ra.get("residual_supervised"))
            self.assertEqual(len(harv_a.active_positions), 1)
            resid_pos = next(iter(harv_a.active_positions.values()))
            self.assertEqual(resid_pos["token_id"], "9400012")
            self.assertAlmostEqual(resid_pos["remaining_shares"], 20.0, places=4)

            # (b) `partial_leg_unwind=True` + immediate unwind succeeds -> records `OVERROUND_PARTIAL_LEG_UNWOUND` in `closed_positions`
            ex.execute_unwind_order = lambda *_a, **_kw: {
                "success": True, "matched_size": 20.0, "taking_amount": 9.80, "fee_usd": 0.0
            }
            harv_b = SimpleNamespace(
                dry_run=True,
                executor=ex,
                risk_config={"enable_v8_ws_flash_split_overround": True, "v8_ws_flash_split_max_clip_usd": 20.0},
                active_positions={},
                closed_positions=[],
                closed_trades=[],
                _last_known_collateral=264.05,
            )
            rb = execute_v8_ws_flash_split_overround(
                harv_b,
                market_id="940002",
                condition_id="0x" + "e5" * 32,
                yes_token_id="9400021",
                no_token_id="9400022",
                yes_book=y_deep,
                no_book=n_deep,
                now_ts=now_ts,
            )
            self.assertFalse(rb["executed"])
            self.assertTrue(rb.get("partial_leg_unwound"))
            self.assertEqual(len(harv_b.active_positions), 0)
            self.assertEqual(len(harv_b.closed_positions), 1)
            self.assertEqual(harv_b.closed_positions[0]["close_reason"], "OVERROUND_PARTIAL_LEG_UNWOUND")
            # $10.40 + $9.80 - $20.00 = +$0.20 net PnL
            self.assertAlmostEqual(harv_b.closed_positions[0]["net_pnl_usd"], 0.20, places=4)
            self.assertAlmostEqual(harv_b._last_known_collateral, 264.25, places=4)

            # (c) `0` legs filled + rollback `merge_complete_set_positions` fails -> supervises BOTH legs (`CTFOVR_CSET_..._L1/_L2`)!
            ex.execute_atomic_box_overround_unwind = lambda *_a, **_kw: {
                "success": False,
                "partial_leg_unwind": False,
                "outcome_unknown": False,
            }
            ex.merge_complete_set_positions = lambda *_a, **_kw: {"merged": False, "success": False, "error": "relayer_down"}
            harv_c = SimpleNamespace(
                dry_run=True,
                executor=ex,
                risk_config={"enable_v8_ws_flash_split_overround": True},
                active_positions={},
                closed_positions=[],
                closed_trades=[],
                _last_known_collateral=264.05,
            )
            rc = execute_v8_ws_flash_split_overround(
                harv_c,
                market_id="940003",
                condition_id="0x" + "f6" * 32,
                yes_token_id="9400031",
                no_token_id="9400032",
                yes_book=y_deep,
                no_book=n_deep,
                now_ts=now_ts,
            )
            self.assertFalse(rc["executed"])
            self.assertTrue(rc.get("complete_set_supervised"))
            self.assertEqual(len(harv_c.active_positions), 2)
            self.assertTrue(
                all(p.get("box_type") == "COMPLETE_SET" and p.get("is_locked_arbitrage_box") for p in harv_c.active_positions.values())
            )

            # (d) `scan_v8_ws_flash_split_overround_books` resolves `"tok_a"` / `"tok_b"` registered by `register_c1_ws_pair_impl`
            ex_scan = PolymarketLiveExecutor(dry_run=True, ledger_path=str(Path(tmp) / "orders_sc.jsonl"))
            ex_scan.attempt_onchain_split_position = lambda cid, sh, **kw: {"success": True, "shares": sh, "tx_hash": "0xsp_sc"}
            ex_scan.get_market_book = lambda tid: y_deep if str(tid).endswith("1") else n_deep
            harv_sc = SimpleNamespace(
                dry_run=True,
                executor=ex_scan,
                risk_config={"enable_v8_ws_flash_split_overround": True},
                active_positions={},
                closed_positions=[],
                closed_trades=[],
                _last_known_collateral=264.05,
                _schedule_bg_token_fee_resolve=lambda *_a, **_kw: None,
            )
            ok_reg = register_c1_ws_pair_impl(
                harv_sc,
                {
                    "leg_a_token_id": "9400091",
                    "leg_b_token_id": "9400092",
                    "leg_a_market_id": "940009",
                    "leg_b_market_id": "940009",
                    "leg_a_condition_id": "0x" + "9a" * 32,
                    "expiry_ts": now_ts + 600.0,
                    "fee_rate_market": 0.0,
                    "asset": "XAU",
                },
                now_ts=now_ts,
            )
            self.assertTrue(ok_reg)
            from unittest.mock import patch as _mock_patch_sc
            from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER as _ggm_sc

            with _mock_patch_sc.dict(
                _ggm_sc.snapshot["riskless_boxes"],
                {"enable_v8_ws_flash_split_overround": True, "paused_riskless_sleeves": []},
            ):
                cnt_exec = scan_v8_ws_flash_split_overround_books(harv_sc, now_ts=now_ts)
            self.assertEqual(cnt_exec, 1)

    # ------------------------------------------------------------------
    # 25. `#37` Fixes 3 & 4: `reconcile_with_exchange` Preserves `LP_2A` Asks & Non-Blocking WS Overround Task
    # ------------------------------------------------------------------
    def test_25_reconcile_with_exchange_preserves_lp2a_asks_and_bg_ws_overround_nonblocking(self) -> None:
        """Verifies `reconcile_with_exchange` never cancels `LP_2A` `ask_yes_order_id`/`ask_no_order_id` and `_launch_v8_ws_flash_overround_bg` offloads off-loop with re-entrancy guard."""
        import asyncio
        import time as _time
        from types import SimpleNamespace
        from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester

        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            hv = PolymarketLiveHarvester.__new__(PolymarketLiveHarvester)
            hv.dry_run = False
            hv.state_file = td / "state.json"
            hv.trades_log = td / "trades.jsonl"
            hv._last_known_collateral = 214.05
            hv.live_bankroll = 214.05
            hv.risk_halt = False
            hv.global_halt_reasons = []
            hv.closed_positions = []
            hv.closed_trades = []
            hv.pending_entry_intents = {}
            hv.risk_controller = SimpleNamespace(
                min_equity_floor_usd=30.0,
                check_equity_drawdown=lambda *_a, **_kw: None,
            )
            hv._update_equity_tier = lambda *_a, **_kw: None
            hv._refresh_global_halt = lambda **_kw: None
            hv.active_positions = {
                "LP2A_RECON_1": {
                    "trade_id": "LP2A_RECON_1",
                    "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                    "sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                    "status": "POSITION_CONFIRMED",
                    "market_id": "950001",
                    "condition_id": "0x" + "ab" * 32,
                    "token_id": "9500011",
                    "yes_token_id": "9500011",
                    "no_token_id": "9500012",
                    "ask_yes_order_id": "OID_LP2A_YES_1",
                    "ask_no_order_id": "OID_LP2A_NO_1",
                    "entry_shares": 50.0,
                    "remaining_shares": 50.0,
                    "notional_usd": 50.0,
                }
            }
            canceled_oids = []
            maker_exit_posts = []
            ex_stub = PolymarketLiveExecutor(dry_run=True, ledger_path=str(td / "orders.jsonl"))
            ex_stub.is_authenticated = True
            ex_stub.get_collateral_balance = lambda: 214.05
            ex_stub.rebuild_reservations_from_exchange = lambda _oo: True
            open_orders_live = [
                {"id": "OID_LP2A_YES_1", "asset_id": "9500011", "side": "SELL"},
                {"id": "OID_LP2A_NO_1", "asset_id": "9500012", "side": "SELL"},
                {"id": "OID_GENUINE_ORPHAN_99", "asset_id": "9999999", "side": "SELL"},
            ]
            hv._strict_open_orders = lambda: list(open_orders_live)
            ex_stub.cancel_order = lambda oid, **kw: (
                canceled_oids.append(str(oid)) or {"is_canceled": True, "matched": 0.0}
            )
            hv.executor = ex_stub
            hv._attempt_maker_exit_post = lambda tid, pos, *a: maker_exit_posts.append(tid)
            hv.save_state = lambda: None

            hv.reconcile_with_exchange()
            # Genuine orphan IS canceled, while BOTH `LP_2A` resting asks stay untouched and `_attempt_maker_exit_post` is NOT called!
            self.assertEqual(canceled_oids, ["OID_GENUINE_ORPHAN_99"])
            self.assertEqual(maker_exit_posts, [])

            # Verify `_launch_v8_ws_flash_overround_bg` runs in worker thread without blocking event loop & enforces `_v8_ws_ovr_inflight`
            hv._c1_pair_by_tok = {"9500011": {"tok_a": "9500011", "tok_b": "9500012", "market_id": "950001", "condition_id": "0x" + "ab" * 32}}
            scan_invocations = []

            def _slow_thread_scan(ts_arg):
                _time.sleep(0.06)
                scan_invocations.append(ts_arg)
                return 0

            hv._scan_v8_ws_flash_overround = _slow_thread_scan

            async def _exercise_bg():
                t0 = _time.perf_counter()
                launched_1 = hv._launch_v8_ws_flash_overround_bg(12345.0)
                dt_ms = (_time.perf_counter() - t0) * 1000.0
                self.assertTrue(launched_1)
                self.assertLess(dt_ms, 20.0)  # Immediate return on event loop (<20ms vs 60ms worker sleep)
                self.assertTrue(hv._v8_ws_ovr_inflight)
                launched_2 = hv._launch_v8_ws_flash_overround_bg(12346.0)
                self.assertFalse(launched_2)  # Re-entrancy guard blocks concurrent duplicate scan!
                for _ in range(18):
                    if not hv._v8_ws_ovr_inflight:
                        break
                    await asyncio.sleep(0.02)
                self.assertFalse(hv._v8_ws_ovr_inflight)
                self.assertEqual(scan_invocations, [12345.0])

            asyncio.run(_exercise_bg())

    # ------------------------------------------------------------------
    # 26. `#47` & `#48`: Forensic Remediation for `V8FLOVR_UNW_7035912_1794738209` + Sister Sites
    # ------------------------------------------------------------------
    def test_26_v8flovr_forensic_remediation_post_split_rewalk_breakeven_floor_exact_cash_and_d005_quarantine(self) -> None:
        """Locks `#47` Fix A/B/C & `#48` Items 1/2/3: D-005 quarantine, post-split L2 re-walk, zero-loss break-even floor (no 0.02 dump), and exact fill cash."""
        import asyncio
        from types import SimpleNamespace
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            _v8_ceil_breakeven_sell_px,
            compute_exact_taker_fee_per_share,
            execute_binary_ctf_overround_mint_sell,
            execute_v8_ws_flash_split_overround,
            finish_protocol_v2_special_box_sync,
            scan_v8_ws_flash_split_overround_books,
            step_v8_lp_2a_cover_floor_orchestrator,
        )
        from src.polymarket_research.stage_c_zero_loss_velocity import check_strict_pure_riskless_candidate_gate

        now_ts = 1_794_738_300.0
        live_rb_cfg = json.loads((REPO_ROOT / "config/polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))["riskless_boxes"]
        self.assertIsInstance(live_rb_cfg["enable_v8_ws_flash_split_overround"], bool)
        self.assertLessEqual(float(live_rb_cfg.get("v8_ws_flash_split_max_clip_usd", 15.0)), 25.0)
        self.assertIsInstance(live_rb_cfg["enable_live_synth_split_router"], bool)
        self.assertIsInstance(live_rb_cfg["enable_v8_lp_2a_cover_floor_complete_set"], bool)
        self.assertIsInstance(live_rb_cfg["enable_v8_lp_2b_post_clinch_tail_lock"], bool)

        with tempfile.TemporaryDirectory() as tmp:
            ex_q = PolymarketLiveExecutor(dry_run=True, ledger_path=str(Path(tmp) / "orders_q.jsonl"))
            harv_q = SimpleNamespace(
                dry_run=False,
                executor=ex_q,
                risk_config={"enable_v8_ws_flash_split_overround": False},
                active_positions={},
                closed_positions=[],
                _last_known_collateral=263.70,
            )

            # --- 1. Fix C (`D-005` Quarantine): disabled by default across WS Engine 3, Stage C gate, and `finish_protocol_v2_special_box_sync` ---
            y_deep = {"_ws_ts": now_ts - 0.1, "bids": [{"price": "0.53", "size": "40"}], "asks": [{"price": "0.55", "size": "40"}]}
            n_deep = {"_ws_ts": now_ts - 0.1, "bids": [{"price": "0.50", "size": "40"}], "asks": [{"price": "0.52", "size": "40"}]}
            r_dis = execute_v8_ws_flash_split_overround(
                harv_q,
                market_id="7035912",
                condition_id="0x" + "71" * 32,
                yes_token_id="70359121",
                no_token_id="70359122",
                yes_book=y_deep,
                no_book=n_deep,
                now_ts=now_ts,
            )
            self.assertFalse(r_dis["executed"])
            self.assertEqual(r_dis["reason"], "V8_WS_FLASH_SPLIT_OVERROUND_DISABLED")
            self.assertEqual(scan_v8_ws_flash_split_overround_books(harv_q, now_ts=now_ts), 0)

            v8_cand = {
                "box_type": "CTF_OVERROUND",
                "sleeve_source": "V8_FLASH_SPLIT_OVERROUND",
                "rule_verified": True,
                "min_state_net_payoff_usd": 0.12,
                "condition_id": "0x" + "71" * 32,
                "yes_token_id": "70359121",
                "no_token_id": "70359122",
                "max_fillable_shares": 30.0,
                "yes_bid": 0.53,
                "no_bid": 0.50,
            }
            c1_unsplit_cand = {**v8_cand, "sleeve_source": "C1_SPLIT_AND_SELL_OVERROUND"}
            rb_v8_disabled = {**live_rb_cfg, "enable_v8_ws_flash_split_overround": False}
            self.assertEqual(
                check_strict_pure_riskless_candidate_gate(harv_q, v8_cand, rb_v8_disabled),
                "PURE_RISKLESS_V8_FLASH_SPLIT_OVERROUND_DISABLED",
            )
            self.assertEqual(
                check_strict_pure_riskless_candidate_gate(harv_q, c1_unsplit_cand, rb_v8_disabled),
                "PURE_RISKLESS_UNSPLIT_CTF_OVERROUND_QUARANTINED",
            )
            ex_q.get_market_book = lambda tid: y_deep if str(tid).endswith("1") else n_deep
            from unittest.mock import patch as _p_d005
            from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER as _ggm_d005
            with _p_d005.dict(_ggm_d005.snapshot["riskless_boxes"], {"enable_v8_ws_flash_split_overround": False}):
                fin_q = finish_protocol_v2_special_box_sync(harv_q, c1_unsplit_cand, "DK_Q1", {}, now_ts, {}, own_grad=True)
            self.assertFalse(fin_q["executed"])
            self.assertEqual(fin_q["reason"], "PURE_RISKLESS_UNSPLIT_CTF_OVERROUND_QUARANTINED")
            with mock.patch.dict(GLOBAL_GOVERNANCE_MANAGER.snapshot["riskless_boxes"], {"strict_pure_riskless_mode": False}):
                fin_q_fallback = finish_protocol_v2_special_box_sync(harv_q, c1_unsplit_cand, "DK_Q1", {}, now_ts, {}, own_grad=True)
            self.assertFalse(fin_q_fallback["executed"])
            self.assertEqual(fin_q_fallback["reason"], "UNSPLIT_CTF_OVERROUND_QUARANTINED_D005")

            # --- 2. Fix A (Post-Split Fresh REST L2 Re-Walk + Torn Book Guard): `0` CLOB sells & `$0.00`-loss merge when book slips ---
            ex_a = PolymarketLiveExecutor(dry_run=True, ledger_path=str(Path(tmp) / "orders_a.jsonl"))
            clob_sell_calls = []
            merge_calls_a = []
            ex_a.attempt_onchain_split_position = lambda cid, sh, **kw: {"success": True, "shares": sh, "tx_hash": "0xsp_a"}
            ex_a.execute_atomic_box_overround_unwind = lambda *a, **kw: clob_sell_calls.append(a) or {"success": True}
            ex_a.merge_complete_set_positions = lambda cid, sh, **kw: (
                merge_calls_a.append((cid, sh)) or {"merged": True, "success": True, "merged_pairs": sh}
            )
            # Post-split REST L2 shows NO bid collapsed from $0.50 -> $0.22 during the 3.5s Polygon block confirmation!
            ex_a.get_market_book = lambda tid: (
                y_deep if str(tid).endswith("1") else {"bids": [{"price": "0.22", "size": "40"}], "asks": [{"price": "0.52", "size": "40"}]}
            )
            harv_fa = SimpleNamespace(
                dry_run=True,
                executor=ex_a,
                risk_config={"enable_v8_ws_flash_split_overround": True},
                active_positions={},
                closed_positions=[],
                closed_trades=[],
                _last_known_collateral=263.70,
            )
            # Pre-split torn WS frame (`age_book_ms` skew > 50ms) rejected BEFORE `splitPosition`
            r_torn = execute_v8_ws_flash_split_overround(
                harv_fa,
                market_id="7035912",
                condition_id="0x" + "72" * 32,
                yes_token_id="70359121",
                no_token_id="70359122",
                yes_book={**y_deep, "age_book_ms": 5.0},
                no_book={**n_deep, "age_book_ms": 95.0},
                now_ts=now_ts,
            )
            self.assertEqual(r_torn["reason"], "TORN_COMPLEMENT_BOOK_PAIR")

            r_slipped = execute_v8_ws_flash_split_overround(
                harv_fa,
                market_id="7035912",
                condition_id="0x" + "72" * 32,
                yes_token_id="70359121",
                no_token_id="70359122",
                yes_book=y_deep,
                no_book=n_deep,
                now_ts=now_ts + 1.0,
            )
            self.assertFalse(r_slipped["executed"])
            self.assertEqual(r_slipped["reason"], "POST_SPLIT_L2_OVERROUND_RACED_MERGED_ZERO_LOSS")
            self.assertTrue(r_slipped["raced_fallback_merged"])
            self.assertEqual(len(clob_sell_calls), 0)  # ZERO CLOB sells submitted!
            self.assertEqual(len(merge_calls_a), 1)
            self.assertEqual(len(harv_fa.closed_positions), 0)

            # --- 3. Fix B (Zero-Loss Residual Floor & Exact Fill Cash — Exact `7035912` Fee Reproduction) ---
            # 8.0 shares split ($8.00), leg A sold for $5.97786 net -> rem_cost = $2.02214 ($0.2527675/sh), fee_rate=0.10, exp=1.0
            be_7035 = _v8_ceil_breakeven_sell_px(2.02214 / 8.0, fee_rate=0.10, fee_exponent=1.0, tick_size=0.01)
            self.assertAlmostEqual(be_7035, 0.28, places=4)
            self.assertGreaterEqual(0.28 - compute_exact_taker_fee_per_share(0.28, 0.10, 1.0), 2.02214 / 8.0 - 1e-9)
            self.assertLess(0.27 - compute_exact_taker_fee_per_share(0.27, 0.10, 1.0), 2.02214 / 8.0)

            ex_b = PolymarketLiveExecutor(dry_run=True, ledger_path=str(Path(tmp) / "orders_b.jsonl"))
            ex_b.attempt_onchain_split_position = lambda cid, sh, **kw: {"success": True, "shares": sh, "tx_hash": "0xsp_b"}
            ex_b.execute_atomic_box_overround_unwind = lambda *_a, **_kw: {
                "success": False,
                "partial_leg_unwind": True,
                "leg_a": {"filled": True, "taking_amount": 5.97786, "fee_usd": 0.0},
                "leg_b": {"filled": False, "outcome_unknown": False},
            }
            unw_limits_seen = []
            # Subcase 3a: Bid collapsed to $0.22 (< $0.28 break-even) -> strict FOK at $0.28 kills -> supervised, $0.00 realized loss!
            ex_b.execute_unwind_order = lambda tok, size, side="SELL", min_price=0.01, **kw: (
                unw_limits_seen.append((min_price, kw.get("strict_fok")))
                or {"success": False, "matched_size": 0.0, "outcome_unknown": False}
            )
            harv_fb1 = SimpleNamespace(
                dry_run=True,
                executor=ex_b,
                risk_config={"enable_v8_ws_flash_split_overround": True},
                active_positions={},
                closed_positions=[],
                closed_trades=[],
                _last_known_collateral=8.50,
            )
            y_fee_bk = {"bids": [{"price": "0.58", "size": "20"}], "asks": [{"price": "0.62", "size": "20"}]}
            n_fee_bk = {"bids": [{"price": "0.49", "size": "20"}], "asks": [{"price": "0.53", "size": "20"}]}
            rb_hold = execute_v8_ws_flash_split_overround(
                harv_fb1,
                market_id="7035912",
                condition_id="0x" + "73" * 32,
                yes_token_id="70359121",
                no_token_id="70359122",
                yes_book=y_fee_bk,
                no_book=n_fee_bk,
                fee_rate=0.10,
                fee_exponent=1.0,
                now_ts=now_ts + 2.0,
            )
            self.assertFalse(rb_hold["executed"])
            self.assertTrue(rb_hold["residual_supervised"])
            self.assertEqual(len(harv_fb1.closed_positions), 0)
            self.assertEqual(len(unw_limits_seen), 1)
            self.assertGreaterEqual(unw_limits_seen[0][0], 0.28)  # NEVER 0.02!
            self.assertTrue(unw_limits_seen[0][1])  # strict_fok=True!

            # Subcase 3b: Break-even FOK fills with `taking_is_estimated=True` -> reconciles exact `get_order_fill_summary` cash!
            ex_b.execute_unwind_order = lambda tok, size, side="SELL", min_price=0.01, **kw: {
                "success": True,
                "orderID": "OID_EST_7035",
                "matched_size": size,
                "taking_amount": round(size * min_price, 4),
                "fee_usd": 0.16,
                "taking_is_estimated": True,
            }
            ex_b.get_order_fill_summary = lambda oid, _tid=None: {
                "order_id": oid,
                "matched": 8.0,
                "cash": 2.48,  # $0.31/sh actual fill vs $0.28/sh limit estimate!
                "status": "CONFIRMED",
            }
            harv_fb2 = SimpleNamespace(
                dry_run=True,
                executor=ex_b,
                risk_config={"enable_v8_ws_flash_split_overround": True},
                active_positions={},
                closed_positions=[],
                closed_trades=[],
                _last_known_collateral=8.50,
            )
            rb_fill = execute_v8_ws_flash_split_overround(
                harv_fb2,
                market_id="7035912",
                condition_id="0x" + "74" * 32,
                yes_token_id="70359121",
                no_token_id="70359122",
                yes_book=y_fee_bk,
                no_book=n_fee_bk,
                fee_rate=0.10,
                fee_exponent=1.0,
                now_ts=now_ts + 3.0,
            )
            self.assertTrue(rb_fill["partial_leg_unwound"])
            self.assertEqual(len(harv_fb2.closed_positions), 1)
            expected_unw_fee = round(8.0 * compute_exact_taker_fee_per_share(2.48 / 8.0, 0.10, 1.0), 6)
            expected_payout = round(5.97786 + (2.48 - expected_unw_fee), 6)
            self.assertAlmostEqual(harv_fb2.closed_positions[0]["payout_usd"], expected_payout, places=5)
            self.assertGreater(harv_fb2.closed_positions[0]["net_pnl_usd"], 0.0)

            # --- 4. `#48` Sister Sites: `execute_binary_ctf_overround_mint_sell`, `finish_protocol_v2_special_box_sync`, & `LP_2A` ---
            sister_unw_px = []

            class _SisterExec:
                def split_collateral_to_complete_set(self, cid, sh, neg_risk=False):
                    return {"success": True, "tx_hash": "0xsis"}

                def execute_atomic_box_overround_unwind(self, *a, **kw):
                    sh_arg = float(a[5]) if len(a) > 5 else 10.0
                    return {
                        "success": False,
                        "partial_leg_unwind": True,
                        "leg_a": {"filled": True, "taking_amount": round(sh_arg * 0.53, 4), "fee_usd": 0.0},
                        "leg_b": {"filled": False, "outcome_unknown": False},
                    }

                def execute_unwind_order(self, tok, size=0.0, side="SELL", min_price=0.01, **kw):
                    sister_unw_px.append((min_price, kw.get("strict_fok")))
                    return {"success": True, "matched_size": size, "taking_amount": round(size * 0.49, 4), "fee_usd": 0.0}

                def get_collateral_balance(self):
                    return 80.0

                def get_market_book(self, _tid):
                    return {"bids": [{"price": "0.53", "size": "40"}], "asks": [{"price": "0.55", "size": "40"}]}

                def invalidate_collateral_cache(self):
                    pass

            sis_ex = _SisterExec()
            res_sis_async = asyncio.run(
                execute_binary_ctf_overround_mint_sell(
                    sis_ex,
                    condition_id="0x" + "75" * 32,
                    yes_token_id="751",
                    no_token_id="752",
                    yes_min_bid=0.53,
                    no_min_bid=0.50,
                    shares=10.0,
                )
            )
            self.assertEqual(res_sis_async["reason"], "OVERROUND_PARTIAL_LEG_UNWOUND")
            self.assertAlmostEqual(sister_unw_px[-1][0], 0.47, places=4)  # (10.0 - 5.30)/10 = 0.47, NEVER 0.02!
            self.assertTrue(sister_unw_px[-1][1])

            harv_sis = SimpleNamespace(
                dry_run=False,
                executor=sis_ex,
                risk_config={"enable_pre_split_overround_gun": True},
                active_positions={},
                closed_positions=[],
                closed_trades=[],
                _last_known_collateral=80.0,
            )
            with mock.patch.dict(GLOBAL_GOVERNANCE_MANAGER.snapshot["riskless_boxes"], {"enable_pre_split_overround_gun": True}):
                fin_sis = finish_protocol_v2_special_box_sync(
                    harv_sis,
                    {**c1_unsplit_cand, "yes_token_id": "751", "no_token_id": "752", "max_fillable_shares": 15.0},
                    "DK_SIS",
                    {},
                    now_ts + 4.0,
                    {"enable_pre_split_overround_gun": True},
                    own_grad=True,
                )
            self.assertTrue(fin_sis["partial_leg_unwound"])
            self.assertEqual(len(harv_sis.closed_positions), 1)  # Appends closed_positions record!
            self.assertGreater(harv_sis.closed_positions[0]["net_pnl_usd"], 0.0)

            # `#48` Items 2 & 3: `LP_2A` clamps `min_px_fok >= breakeven_rem_px` when book gaps to $0.22 AND reconciles estimated cash!
            ex_lp = PolymarketLiveExecutor(dry_run=True, ledger_path=str(Path(tmp) / "orders_lp.jsonl"))
            lp_unw_prices = []
            ex_lp.get_order_fill_summary = lambda oid, _tid=None: (
                {"matched_size": 20.0, "avg_fill_price": 0.51, "gross_cash": 10.20, "fee_usd": 0.0, "status": "MATCHED"}
                if oid == "OID_LP_Y"
                else (
                    {"matched": 20.0, "cash": 10.00, "status": "CONFIRMED"}
                    if oid == "OID_LP_UNW_EST"
                    else {"matched_size": 0.0, "gross_cash": 0.0, "status": "LIVE"}
                )
            )
            ex_lp.execute_unwind_order = lambda tok, size, side="SELL", min_price=0.01, **kw: (
                lp_unw_prices.append((min_price, kw.get("strict_fok")))
                or {
                    "success": True,
                    "orderID": "OID_LP_UNW_EST",
                    "matched_size": size,
                    "taking_amount": round(size * min_price, 4),  # $9.80 estimated vs $10.00 authoritative!
                    "fee_usd": 0.0,
                    "taking_is_estimated": True,
                }
            )
            harv_lp = SimpleNamespace(
                dry_run=True,
                executor=ex_lp,
                active_positions={
                    "LP2A_GAP_1": {
                        "trade_id": "LP2A_GAP_1",
                        "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "market_id": "960001",
                        "condition_id": "0x" + "76" * 32,
                        "token_id": "9600011",
                        "yes_token_id": "9600011",
                        "no_token_id": "9600012",
                        "ask_yes_order_id": "OID_LP_Y",
                        "ask_no_order_id": "OID_LP_N",
                        "ask_yes_px": 0.51,
                        "ask_no_px": 0.51,
                        "entry_shares": 20.0,
                        "entry_cost_usd": 20.0,
                        "notional_usd": 20.0,
                        "tick_size": 0.01,
                        "_latest_yes_book": {"_ws_ts": now_ts - 0.2, "bids": [{"price": "0.50", "size": "80"}], "asks": [{"price": "0.52", "size": "80"}]},
                        # NO bid gapped down to $0.22 (< $0.49 break-even)!
                        "_latest_no_book": {"_ws_ts": now_ts - 0.2, "bids": [{"price": "0.22", "size": "80"}], "asks": [{"price": "0.52", "size": "80"}]},
                    }
                },
                closed_positions=[],
                closed_trades=[],
                _last_known_collateral=243.70,
                _v8_lp_2a_candidates_path=str(Path(tmp) / "none_lp.json"),
            )
            rc_lp = step_v8_lp_2a_cover_floor_orchestrator(harv_lp, now_ts=now_ts)
            self.assertEqual(len(rc_lp["closed"]), 1)
            self.assertAlmostEqual(lp_unw_prices[0][0], 0.49, places=4)  # Clamped to 0.49 break-even, NEVER 0.22!
            # Reconciled $10.20 + $10.00 authoritative fill = $20.20 -> +$0.20 net PnL (vs $9.80 estimated)!
            self.assertAlmostEqual(rc_lp["closed"][0]["payout_usd"], 20.20, places=4)
            self.assertAlmostEqual(rc_lp["closed"][0]["net_pnl_usd"], 0.20, places=4)

    # ------------------------------------------------------------------
    # 27. `LP_2A` `<= 14d` Max-TTE Cap (`MERGED_ZERO_LOSS_MAX_TTE_CAP`) + Command Center Complete-Set UI Valuation
    # ------------------------------------------------------------------
    def test_27_lp2a_max_tte_14d_cap_and_command_center_complete_set_display(self) -> None:
        """Verifies Market #2054227 (2027 French ballot) merges back to $50.00 at $0.00 loss & Command Center values YES+NO complete sets at $50.00 (+$0.00)."""
        import contextlib
        import io
        import os
        from types import SimpleNamespace
        import scripts.dominus_command_center as cc_mod
        from src.polymarket_research.riskless_protocol_v2_expansion import step_v8_lp_2a_cover_floor_orchestrator

        now_ts = 1_794_761_700.0  # 2026-11-15T16:55:00Z
        cid_2054227 = "0x3b47c2421039537e78187b98312abfd065e15e9dc04405f39dbf5c65379799ea"
        exp_2027 = 1_808_092_740.0  # 2027-04-18T23:59:00Z (~154.3d > 14.0d cap)

        # --- Part A: Command Center Offline Probe accurately renders intact 50-share `LP_2A` complete set (`$50.00` MTM, `+$0.00` PnL, `0` orphans) ---
        with tempfile.TemporaryDirectory() as tmp_cc:
            cc_root = Path(tmp_cc)
            (cc_root / "config").mkdir(parents=True, exist_ok=True)
            (cc_root / "data/polymarket").mkdir(parents=True, exist_ok=True)
            (cc_root / "config/polymarket_strategy_and_risk.json").write_text(
                (REPO_ROOT / "config/polymarket_strategy_and_risk.json").read_text(encoding="utf-8"),
                encoding="utf-8",
            )
            state_doc = {
                "live_bankroll": 213.71,
                "total_account_equity": 263.71,
                "_mock_onchain_cash": 213.71,
                "_mock_open_orders": [
                    {
                        "id": "0xa414bcc8",
                        "status": "LIVE",
                        "asset_id": "2054227_YES",
                        "side": "SELL",
                        "price": 0.88,
                        "original_size": 50.0,
                        "size_matched": 0.0,
                        "created_at": now_ts - 7200.0,  # >1h old -> must NOT be counted as orphan!
                    },
                    {
                        "id": "0xba5a0d86",
                        "status": "LIVE",
                        "asset_id": "2054227_NO",
                        "side": "SELL",
                        "price": 0.15,
                        "original_size": 50.0,
                        "size_matched": 0.0,
                        "created_at": now_ts - 7200.0,
                    },
                ],
                "active_positions": {
                    "LP2A_LIVE_2054227_1794760833": {
                        "trade_id": "LP2A_LIVE_2054227_1794760833",
                        "box_id": "LP2A_LIVE_2054227_1794760833",
                        "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "status": "POSITION_CONFIRMED",
                        "market_id": "2054227",
                        "condition_id": cid_2054227,
                        "token_id": "2054227_YES",
                        "yes_token_id": "2054227_YES",
                        "no_token_id": "2054227_NO",
                        "ask_yes_order_id": "0xa414bcc8",
                        "ask_no_order_id": "0xba5a0d86",
                        "ask_yes_px": 0.88,
                        "ask_no_px": 0.15,
                        "entry_shares": 50.0,
                        "remaining_shares": 50.0,
                        "filled_yes_shares": 0.0,
                        "filled_no_shares": 0.0,
                        "merged_pair_shares": 0.0,
                        "entry_cost_usd": 50.0,
                        "notional_usd": 50.0,
                        "remaining_cost_basis": 50.0,
                        "question": "Will David Lisnard be on the ballot for the 2027 French presidential election?",
                        "candle_expiry_ts": exp_2027,
                        "_latest_yes_book": {"bids": [{"price": "0.86", "size": "200"}], "asks": [{"price": "0.87", "size": "200"}]},
                        "_latest_no_book": {"bids": [{"price": "0.13", "size": "200"}], "asks": [{"price": "0.14", "size": "200"}]},
                    }
                },
                "closed_positions": [],
                "pending_entry_intents": {},
            }
            (cc_root / "data/polymarket/live_harvester_state.json").write_text(
                json.dumps(state_doc), encoding="utf-8"
            )
            prev_root = os.environ.get("DOMINUS_QUANT_ROOT")
            prev_off = os.environ.get("DOMINUS_OFFLINE_PROBE")
            os.environ["DOMINUS_QUANT_ROOT"] = str(cc_root)
            os.environ["DOMINUS_OFFLINE_PROBE"] = "1"
            buf = io.StringIO()
            saved_src_mods = {k: v for k, v in sys.modules.items() if k == "src" or k.startswith("src.")}
            try:
                with contextlib.redirect_stdout(buf):
                    exec(compile(cc_mod.REMOTE_PROBE_PY, "<test_cc_lp2a>", "exec"), {"__name__": "__main__"})
                snap_cc = json.loads(buf.getvalue().strip().splitlines()[-1])
            finally:
                for _mk in [m for m in list(sys.modules.keys()) if m == "src" or m.startswith("src.")]:
                    if _mk not in saved_src_mods:
                        sys.modules.pop(_mk, None)
                sys.modules.update(saved_src_mods)
                if prev_root is None:
                    os.environ.pop("DOMINUS_QUANT_ROOT", None)
                else:
                    os.environ["DOMINUS_QUANT_ROOT"] = prev_root
                if prev_off is None:
                    os.environ.pop("DOMINUS_OFFLINE_PROBE", None)
                else:
                    os.environ["DOMINUS_OFFLINE_PROBE"] = prev_off

            pm_live = snap_cc["polymarket_live"]
            self.assertEqual(pm_live["orphan_orders_count"], 0)
            self.assertAlmostEqual(pm_live["guaranteed_redemption_equity_usd"], 263.71, places=2)
            self.assertAlmostEqual(pm_live["mtm_bid_equity_usd"], 263.71, places=2)
            self.assertAlmostEqual(pm_live["tp_target_equity_usd"], 265.21, places=2)  # 213.71 + 51.50
            self.assertEqual(len(pm_live["active_positions"]), 1)
            ap = pm_live["active_positions"][0]
            self.assertEqual(ap["side"], "YES+NO")
            self.assertAlmostEqual(ap["shares"], 50.0, places=2)
            self.assertAlmostEqual(ap["entry_px"], 1.0, places=4)
            self.assertAlmostEqual(ap["mtm_bid_usd"], 50.0, places=2)
            self.assertAlmostEqual(ap["unreal_bid_pnl_usd"], 0.0, places=2)
            self.assertAlmostEqual(ap["tp_val_usd"], 51.50, places=2)
            self.assertAlmostEqual(ap["unreal_tp_pnl_usd"], 1.50, places=2)
            self.assertIn("Merge $1.000", ap["bid_ask_text"])
            self.assertIn("SELL Y@$0.880 + N@$0.150 ($51.50)", ap["exit_text"])
            ro_slvs = {r["order_id"]: (r["sleeve"], r["edge_bps"]) for r in pm_live["resting_orders"]}
            self.assertEqual(ro_slvs["0xa414bcc8"], ("LP_2A_COVER_FLOOR_COMPLETE_SET", 300.0))
            self.assertEqual(ro_slvs["0xba5a0d86"], ("LP_2A_COVER_FLOOR_COMPLETE_SET", 300.0))

        # --- Part B: Orchestrator merges over-horizon open `LP_2A` back to `$50.00` cash (`$0.00` loss) & blocks `> 14d` candidate entry ---
        with tempfile.TemporaryDirectory() as tmp_h:
            cand_p = Path(tmp_h) / "cands_tte.json"
            cand_p.write_text(
                json.dumps(
                    {
                        "generated_ts": now_ts,
                        "candidates": [
                            {
                                "market_id": "2054227",
                                "event_id": "ev_2027",
                                "condition_id": cid_2054227,
                                "yes_token_id": "2054227_YES",
                                "no_token_id": "2054227_NO",
                                "mode": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                                "opportunity_class": "CLASS_B",
                                "a_yes": 0.88,
                                "a_no": 0.15,
                                "tick_size": 0.01,
                                "our_quote_shares": 35.0,
                                "rewards_min_size": 20.0,
                                "rewards_max_spread_cents": 3.0,
                                "daily_pool_usd": 250.0,
                                "end_ts": exp_2027,  # > 14d -> MUST be blocked from entering!
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            ex_t = PolymarketLiveExecutor(dry_run=True, ledger_path=str(Path(tmp_h) / "orders_t.jsonl"))
            canceled_t = []
            merged_t = []
            split_t = []
            ex_t.get_order_fill_summary = lambda oid, _tid=None: {"matched_size": 0.0, "gross_cash": 0.0, "status": "LIVE"}
            ex_t.cancel_order = lambda oid, **kw: canceled_t.append(oid) or {"is_canceled": True, "matched": 0.0}
            ex_t.merge_complete_set_positions = lambda cid, sh, **kw: (
                merged_t.append((cid, sh)) or {"merged": True, "success": True, "merged_pairs": sh}
            )
            ex_t.attempt_onchain_split_position = lambda cid, sh, **kw: (
                split_t.append((cid, sh)) or {"success": True, "shares": sh, "tx_hash": "0xsp"}
            )
            ex_t.get_market_book = lambda tid: (
                {"_ws_ts": now_ts - 0.1, "bids": [{"price": "0.86", "size": "200"}], "asks": [{"price": "0.87", "size": "200"}]}
                if str(tid).endswith("YES")
                else {"_ws_ts": now_ts - 0.1, "bids": [{"price": "0.13", "size": "200"}], "asks": [{"price": "0.14", "size": "200"}]}
            )
            harv_t = SimpleNamespace(
                dry_run=True,
                executor=ex_t,
                active_positions={
                    "LP2A_LIVE_2054227_1794760833": {
                        "trade_id": "LP2A_LIVE_2054227_1794760833",
                        "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "market_id": "2054227",
                        "condition_id": cid_2054227,
                        "token_id": "2054227_YES",
                        "yes_token_id": "2054227_YES",
                        "no_token_id": "2054227_NO",
                        "ask_yes_order_id": "0xa414bcc8",
                        "ask_no_order_id": "0xba5a0d86",
                        "ask_yes_px": 0.88,
                        "ask_no_px": 0.15,
                        "entry_shares": 50.0,
                        "remaining_shares": 50.0,
                        "entry_cost_usd": 50.0,
                        "notional_usd": 50.0,
                        "tick_size": 0.01,
                        "candle_expiry_ts": exp_2027,
                        "_latest_yes_book": {"_ws_ts": now_ts - 0.1, "bids": [{"price": "0.86", "size": "200"}], "asks": [{"price": "0.87", "size": "200"}]},
                        "_latest_no_book": {"_ws_ts": now_ts - 0.1, "bids": [{"price": "0.13", "size": "200"}], "asks": [{"price": "0.14", "size": "200"}]},
                    }
                },
                closed_positions=[],
                closed_trades=[],
                _last_known_collateral=213.71,
                _v8_lp_2a_candidates_path=str(cand_p),
                _riskless_boxes_cfg={
                    "enable_v8_lp_2a_cover_floor_complete_set": True,
                    "v8_lp_2a_max_tte_days": 14.0,
                },
            )
            out_t = step_v8_lp_2a_cover_floor_orchestrator(harv_t, now_ts=now_ts)
            self.assertEqual(canceled_t, ["0xa414bcc8", "0xba5a0d86"])
            self.assertEqual(merged_t, [(cid_2054227, 50.0)])
            self.assertEqual(len(out_t["closed"]), 1)
            self.assertEqual(out_t["closed"][0]["close_reason"], "MERGED_ZERO_LOSS_MAX_TTE_CAP")
            self.assertAlmostEqual(out_t["closed"][0]["payout_usd"], 50.0, places=4)
            self.assertAlmostEqual(out_t["closed"][0]["net_pnl_usd"], 0.0, places=4)
            self.assertAlmostEqual(harv_t._last_known_collateral, 263.71, places=2)
            self.assertEqual(len(harv_t.active_positions), 0)
            # And Phase B rejected re-entering the 2027 candidate (`0` splits)!
            self.assertIsNone(out_t["entered"])
            self.assertEqual(split_t, [])


class TestV81LiveLossMonitorAndRisklessGovernance(unittest.TestCase):
    def test_hot_reload_config_manager_preserves_v8_keys_and_live_quarantines(self) -> None:
        from src.polymarket_research.holistic_strategy_governance import (
            DEFAULT_HOLISTIC_CONFIG,
            HotReloadConfigManager,
        )

        cfg_path = REPO_ROOT / "config" / "polymarket_strategy_and_risk.json"
        mgr = HotReloadConfigManager(cfg_path)
        _, snap = mgr.maybe_reload(force=True)
        rb = snap["riskless_boxes"]
        self.assertIs(rb["enable_wprune1_weather_maker_live"], False)
        self.assertIsInstance(rb["enable_s2_twap_lock_live"], bool)
        if rb["enable_s2_twap_lock_live"]:
            self.assertTrue(rb.get("enable_guarded_r1_canaries_live"))
        self.assertLessEqual(float(rb["s2_max_candle_nav_pct"]), 0.05)
        self.assertIsInstance(rb["enable_v8_ws_flash_split_overround"], bool)
        self.assertIsInstance(rb["enable_live_synth_split_router"], bool)
        self.assertIsInstance(rb["enable_v8_lp_2a_cover_floor_complete_set"], bool)
        self.assertIsInstance(rb["enable_v8_lp_2b_post_clinch_tail_lock"], bool)
        self.assertTrue(set(DEFAULT_HOLISTIC_CONFIG["riskless_boxes"]).issubset(set(rb)))
        self.assertGreaterEqual(len(rb), 74)

    def test_prod_gates_reject_s2_and_maker_wprune1_and_hot_reload_preempts(self) -> None:
        import asyncio
        from src.polymarket_research.holistic_strategy_governance import HotReloadConfigManager

        snap = HotReloadConfigManager(REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").snapshot
        rb = snap["riskless_boxes"]

        class _UnmockedExec:
            dry_run = False
            auth_mode = "LIVE"
            client = object()

        live_harv = SimpleNamespace(dry_run=False, executor=_UnmockedExec(), active_positions={}, closed_positions=[])
        veto_unanchored_s2 = check_strict_pure_riskless_candidate_gate(
            live_harv,
            {"box_type": "SINGLE_LEG_LOCK", "sleeve_source": "S2_RTDS_EXACT_TWAP_INTEGRATOR", "p_model": 1.0},
            rb,
            is_maker=False,
        )
        self.assertTrue(
            "PURE_RISKLESS_S2_TWAP_UNANCHORED" in str(veto_unanchored_s2)
            or "PURE_RISKLESS_S2_TWAP_LIVE_DISABLED" in str(veto_unanchored_s2),
            f"Unanchored S2 must always be vetoed, got {veto_unanchored_s2}",
        )

        snap_s2_off = json.loads(json.dumps(snap))
        snap_s2_off["riskless_boxes"]["enable_s2_twap_lock_live"] = False
        snap_s2_off["riskless_boxes"]["paused_riskless_sleeves"] = list(
            dict.fromkeys([*(snap_s2_off["riskless_boxes"].get("paused_riskless_sleeves") or []), "S2_RTDS_EXACT_TWAP_INTEGRATOR"])
        )
        rb_off = snap_s2_off["riskless_boxes"]
        veto_s2_taker = check_strict_pure_riskless_candidate_gate(
            live_harv,
            {"box_type": "SINGLE_LEG_LOCK", "sleeve_source": "S2_RTDS_EXACT_TWAP_INTEGRATOR", "p_model": 1.0},
            rb_off,
            is_maker=False,
        )
        veto_s2_maker = check_strict_pure_riskless_candidate_gate(
            live_harv,
            {"box_type": "SINGLE_LEG_MAKER_LOCK", "sleeve_source": "S2_RTDS_EXACT_TWAP_INTEGRATOR", "p_model": 1.0},
            rb_off,
            is_maker=True,
        )
        self.assertIn("PURE_RISKLESS_S2_TWAP_LIVE_DISABLED", str(veto_s2_taker))
        self.assertIn("PURE_RISKLESS_S2_TWAP_LIVE_DISABLED", str(veto_s2_maker))

        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            (tmp_p / "alpha124_shadow_state.json").write_text(
                json.dumps(
                    {
                        "by_sleeve": {
                            "D1_SAME_ORACLE_DOMINANCE_BOX": {"closed": 12, "losses": 0, "win_rate_pct": 100.0, "realized_pnl_t1000_usd": 45.0},
                            "W_PRUNE1_DEAD_NO_BOND": {"closed": 10, "losses": 0, "win_rate_pct": 100.0, "realized_pnl_t1000_usd": 5.0},
                        },
                        "by_d1_asset": {},
                    }
                ),
                encoding="utf-8",
            )
            with (
                mock.patch.object(
                    type(GLOBAL_GOVERNANCE_MANAGER),
                    "snapshot",
                    new_callable=mock.PropertyMock,
                    return_value=snap,
                ),
                mock.patch.object(harv_mod, "DATA_DIR", tmp_p),
                mock.patch.object(harv_mod, "PIPELINE_ROOT", tmp_p),
            ):
                hv = PolymarketLiveHarvester.__new__(PolymarketLiveHarvester)
                hv.dry_run = False
                hv._startup_reconciled = True
                hv.enforce_paused_riskless_sleeves = True
                hv.holistic_v5_live_mode = True
                hv.state_file = tmp_p / "harv_state.json"
                hv.executor = _UnmockedExec()
                hv._pos_market_ws = None
                hv.risk_config = {"enable_single_leg_maker_bond1": True, "bond1_book_poll_sec": 5.0}
                hv.max_exposure = 300.0
                hv.max_concurrent_positions = 10
                hv.ticket_notional = 8.0
                hv.dynamic_sizing = True
                hv.active_positions = {}
                hv.closed_positions = []
                hv.closed_trades = []
                hv.pending_entry_intents = {}
                hv._last_known_collateral = 263.70
                hv._last_equity_tier = "SCALE"
                hv._halt_logged_active = False
                hv.min_price_floor = 0.50
                hv.max_price_ceiling = 0.99
                hv.save_state = lambda: None
                hv._is_d1_box_halted = lambda: False
                hv._is_v5_live_strict = lambda: True
                hv._is_unlimited_slots_active = lambda: True
                hv._is_v5_unleashed_active = lambda: True
                hv._global_halt_reasons = lambda: []
                hv._reconciling_market_ids = lambda: set()
                hv._active_box_ids = lambda: set()
                hv._risk_bearing_positions = lambda: []
                hv.seen_shock_ids = set()
                hv.traded_market_ids = set()
                hv.trades_per_market = {}
                hv.trades_per_market_direction = {}
                hv.trades_this_hour = 0
                hv.current_hour_window = 0
                hv._update_equity_tier = lambda *a, **k: None
                hv._effective_sizing_equity_usd = lambda eq, _ts=None: (eq, 0.0)
                hv.get_position_market_value = lambda p, _ts=None: 0.0
                hv.risk_controller = EmergencyRiskController(min_equity_floor_usd=30.0)
                hv.risk_controller.halted = False
                hv.risk_controller.halt_reason = ""
                preempted: list = []
                hv._preempt_resting_maker_anchors = lambda reason="", market_ids=None: preempted.append((reason, set(market_ids or ())))

                res_wp = asyncio.run(
                    hv.maybe_execute_graduated_single_leg_maker_lock(
                        {
                            "box_id": "WP_TEST",
                            "dedupe_key": "WP_TEST",
                            "box_type": "SINGLE_LEG_MAKER_LOCK",
                            "sleeve_source": "W_PRUNE1_DEAD_NO_BOND",
                            "leg_a_market_id": "M_WP_CAND",
                            "leg_a_token_id": "101",
                            "leg_a_opp_token_id": "102",
                            "leg_a_max_price": 0.996,
                            "max_box_cost_net": 0.996,
                            "rule_verified": True,
                            "anchor_bid_px": 0.996,
                            "p_model": 1.0,
                            "expiry_ts": time.time() + 3600.0,
                        }
                    )
                )
                self.assertFalse(res_wp.get("executed"))
                self.assertEqual(res_wp.get("reason"), "WPRUNE1_WEATHER_MAKER_DISABLED")

                hv.pending_entry_intents = {
                    "INT_WP": {"market_id": "M_WP", "sleeve_source": "W_PRUNE1_DEAD_NO_BOND", "live_maker_anchor_inflight": True},
                    "INT_S2": {"market_id": "M_S2", "sleeve_source": "S2_RTDS_EXACT_TWAP_INTEGRATOR", "live_maker_anchor_inflight": True},
                    "INT_B1": {"market_id": "M_B1", "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY", "live_maker_anchor_inflight": True},
                }
                with mock.patch.object(GLOBAL_GOVERNANCE_MANAGER, "maybe_reload", return_value=(True, snap_s2_off)):
                    reloaded = asyncio.run(hv._apply_governance_hot_reload(time.time()))
                self.assertTrue(reloaded)
                self.assertEqual(len(preempted), 1)
                self.assertEqual(preempted[0][1], {"M_WP", "M_S2"})

    def test_audit_losing_trades_forensic_classification_and_live_riskless_invariants(self) -> None:
        import audit_losing_trades as alt

        self.assertEqual(
            alt.classify_losing_trade_forensics({"close_reason": "MARKET_RESOLVED"})["suggested_classification"],
            "EXPECTED_VARIANCE_NO_CHANGE",
        )
        self.assertEqual(
            alt.classify_losing_trade_forensics(
                {"trade_id": "SPORTS_CORRIDOR_LIVE_1", "sleeve": "SOC2_EXACT_SCORE_2D_LATTICE", "close_reason": "MARKET_RESOLVED"}
            )["suggested_classification"],
            "EXPECTED_VARIANCE_NO_CHANGE",
        )
        self.assertEqual(
            alt.classify_losing_trade_forensics(
                {"trade_id": "RISK_LOSS_1", "sleeve": "D1_SAME_ORACLE_DOMINANCE_BOX", "exit_ts": 1794758000.0, "net_pnl_usd": -0.40}
            )["suggested_classification"],
            "PLUMBING_0_PARAM",
        )

        cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            with (
                mock.patch.object(alt, "DATA_DIR", tmp_p),
                mock.patch.object(alt, "AUDIT_STATE_FILE", tmp_p / "audit_st.json"),
                mock.patch.object(alt, "AUDIT_LOCK_FILE", tmp_p / "audit.lock"),
                mock.patch.object(alt, "AUDIT_LEDGER_FILE", tmp_p / "audit.jsonl"),
            ):
                clean = alt.check_losses(
                    remote_override={
                        "service_status": "active",
                        "state": {
                            "status": "RUNNING",
                            "risk_halt": False,
                            "live_bankroll": 263.70,
                            "total_account_equity": 263.70,
                            "active_positions": {},
                            "closed_positions": [],
                            "pending_entry_intents": {
                                "MKR_B1": {"sleeve_source": "BOND1_UMA_RESOLUTION_CARRY", "inflight_usd": 35.0, "live_maker_anchor_inflight": True}
                            },
                        },
                        "ledger": {"free_cash_pusd": 263.70, "open_positions": []},
                        "safeguard_active": False,
                        "strategy_cfg": cfg,
                    }
                )
                self.assertEqual(clean["status"], "ALL_GOOD")
                self.assertEqual(clean["uninspected_losses_count"], 0)
                self.assertEqual(clean["live_riskless_anomalies_count"], 0)

                disputed_ok = alt.check_losses(
                    remote_override={
                        "service_status": "active",
                        "state": {
                            "status": "RUNNING",
                            "risk_halt": False,
                            "live_bankroll": 263.70,
                            "total_account_equity": 263.70,
                            "active_positions": {
                                "KMIA_DISP": {
                                    "umaResolutionStatus": "disputed",
                                    "sleeve": "W_PRUNE1_DEAD_NO_BOND",
                                    "entry_mode": "MAKER",
                                    "worst_case_pnl_usd": -12.0,
                                }
                            },
                            "closed_positions": [],
                            "pending_entry_intents": {},
                        },
                        "ledger": {
                            "free_cash_pusd": 263.70,
                            "open_positions": [{"trade_id": "KMIA_DISP", "token_id": "T_KMIA", "shares_ledger": 17.0, "shares_onchain": 0.0, "umaResolutionStatus": "disputed"}],
                        },
                        "safeguard_active": False,
                        "strategy_cfg": cfg,
                    }
                )
                self.assertEqual(disputed_ok["status"], "ALL_GOOD")
                self.assertEqual(disputed_ok["live_riskless_anomalies_count"], 0)

                cfg_s2_off = json.loads(json.dumps(cfg))
                cfg_s2_off["riskless_boxes"]["enable_s2_twap_lock_live"] = False
                dirty = alt.check_losses(
                    remote_override={
                        "service_status": "active",
                        "state": {
                            "status": "RUNNING",
                            "risk_halt": False,
                            "live_bankroll": 263.70,
                            "total_account_equity": 263.70,
                            "active_positions": {
                                "BAD_POS": {"status": "UNRESOLVED_BALANCE_DISCREPANCY", "worst_case_pnl_usd": -1.25}
                            },
                            "closed_positions": [],
                            "pending_entry_intents": {
                                "I_WP": {"sleeve_source": "W_PRUNE1_DEAD_NO_BOND", "live_maker_anchor_inflight": True},
                                "I_GAS": {"sleeve_source": "GAS1_AAA_GASOLINE_LOCK", "live_maker_anchor_inflight": True},
                                "I_S2": {"sleeve_source": "S2_RTDS_EXACT_TWAP_INTEGRATOR", "live_maker_anchor_inflight": True},
                            },
                        },
                        "ledger": {"free_cash_pusd": 255.00, "untracked_positions_count": 1, "open_positions": []},
                        "safeguard_active": True,
                        "safeguard": {"reason": "DRIFT_DETECTED"},
                        "strategy_cfg": cfg_s2_off,
                    }
                )
                self.assertEqual(dirty["status"], "ACTION_REQUIRED")
                codes = {a["code"] for a in dirty["live_riskless_anomalies"]}
                self.assertEqual(
                    codes,
                    {
                        "ACCOUNTING_SAFEGUARD_ACTIVE",
                        "WALLET_CASH_DISCREPANCY",
                        "UNTRACKED_OR_SHORTFALL_ONCHAIN_POSITIONS",
                        "OPEN_POSITION_ANOMALY",
                        "QUARANTINED_LIVE_SLEEVE_ACTIVE",
                    },
                )
                self.assertEqual(sum(1 for a in dirty["live_riskless_anomalies"] if a["code"] == "QUARANTINED_LIVE_SLEEVE_ACTIVE"), 3)

                intertick_ok = alt.check_losses(
                    remote_override={
                        "service_status": "active",
                        "state": {
                            "status": "RUNNING",
                            "risk_halt": False,
                            "live_bankroll": 257.64,
                            "total_account_equity": 257.64,
                            "active_positions": {},
                            "closed_positions": [
                                {
                                    "trade_id": "LP2A_1",
                                    "settled_at_utc": "2026-11-15T16:02:29Z",
                                    "payout_usd": 20.0,
                                    "net_pnl_usd": 0.0,
                                    "won": True,
                                }
                            ],
                            "pending_entry_intents": {},
                        },
                        "ledger": {
                            "reconciled_at_utc": "2026-11-15T16:02:12+00:00",
                            "free_cash_pusd": 237.64,
                            "open_positions": [
                                {"trade_id": "LP2A_1", "token_id": "T_LP2A", "cost_basis_usd": 20.0, "shares_ledger": 20.0, "shares_onchain": 0.0}
                            ],
                        },
                        "safeguard_active": False,
                        "strategy_cfg": cfg,
                    }
                )
                self.assertEqual(intertick_ok["status"], "ALL_GOOD")
                self.assertEqual(intertick_ok["live_riskless_anomalies_count"], 0)

                post_reconcile_drift = alt.check_losses(
                    remote_override={
                        "service_status": "active",
                        "state": {
                            "status": "RUNNING",
                            "risk_halt": False,
                            "live_bankroll": 257.64,
                            "total_account_equity": 257.64,
                            "active_positions": {},
                            "closed_positions": [
                                {
                                    "trade_id": "LP2A_1",
                                    "settled_at_utc": "2026-11-15T16:02:29Z",
                                    "payout_usd": 20.0,
                                    "net_pnl_usd": 0.0,
                                    "won": True,
                                }
                            ],
                            "pending_entry_intents": {},
                        },
                        "ledger": {
                            "reconciled_at_utc": "2026-11-15T16:04:12+00:00",
                            "free_cash_pusd": 237.64,
                            "open_positions": [],
                        },
                        "safeguard_active": False,
                        "strategy_cfg": cfg,
                    }
                )
                self.assertEqual(post_reconcile_drift["status"], "ACTION_REQUIRED")
                self.assertEqual([a["code"] for a in post_reconcile_drift["live_riskless_anomalies"]], ["WALLET_CASH_DISCREPANCY"])

    def test_leg1_unknown_never_fabricates_phantom_unk2_and_unwinds_if_arrived(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            hv = PolymarketLiveHarvester(dry_run=True)
            hv.save_state = mock.MagicMock()
            hv._refresh_global_halt = mock.MagicMock()
            hv.executor = mock.MagicMock()
            hv.executor.get_order_fill_summary = mock.MagicMock(
                return_value={"status": "UNKNOWN", "matched_shares": 0.0, "terminal": False}
            )
            hv._verify_entry_finality = mock.MagicMock(return_value=(False, False))
            hv._wallet_token_balance = mock.MagicMock(return_value=(0.0, hv.ONCHAIN_SOURCE))
            cand = {
                "box_id": "SPORTS_CORRIDOR_LIVE_NFL_1794779100_03462",
                "box_type": "SPORTS_CORRIDOR",
                "sleeve_source": "SP3_SPORTS_CORRIDOR_DOMINANCE_BOX",
                "asset": "NFL",
                "shares": 22.0,
                "expiry_ts": time.time() + 1800.0,
                "leg_a_token_id": "tok_nfl_panthers",
                "leg_b_token_id": "tok_nfl_saints",
                "leg_a_market_id": "6303462",
                "leg_b_market_id": "6303460",
                "leg_a_side": "NO",
                "leg_b_side": "YES",
                "leg_a_limit_price": 0.83,
                "leg_b_limit_price": 0.07,
            }
            res_leg1_unknown = {
                "success": False,
                "stage": "LEG_1_UNKNOWN",
                "legged_out": False,
                "outcome_unknown": True,
                "leg_1_token_id": "tok_nfl_panthers",
                "leg_1_order_id": "0xleg1_delayed_oid",
            }
            hv._register_unknown_d1_box_legs("SPORTS_CORRIDOR_LIVE_NFL_1794779100_03462", cand, res_leg1_unknown, 0.0, 0.0)
            self.assertEqual(sorted(hv.active_positions.keys()), ["SPORTS_CORRIDOR_LIVE_NFL_1794779100_03462_UNK_1"])
            u1 = hv.active_positions["SPORTS_CORRIDOR_LIVE_NFL_1794779100_03462_UNK_1"]
            self.assertEqual(u1["entry_order_id"], "0xleg1_delayed_oid")
            self.assertTrue(u1["partner_never_submitted"])
            self.assertEqual(u1["box_partner_trade_id"], "")

            # Case 1: Delayed Leg 1 never filled -> resolves NOT_EXECUTED cleanly with zero phantom UNK_2 left over.
            with mock.patch.object(
                hv,
                "_classify_entry",
                return_value={"verdict": "NOT_EXECUTED", "proof": "FOK_ORDER_ABSENT_AND_ZERO_FILL"},
            ):
                self.assertTrue(hv._resolve_unknown_entry("SPORTS_CORRIDOR_LIVE_NFL_1794779100_03462_UNK_1", u1))
            self.assertEqual(hv.active_positions, {})
            self.assertEqual(hv.closed_positions[-1]["non_execution_proof"], "FOK_ORDER_ABSENT_AND_ZERO_FILL")

            # Case 2: Delayed Leg 1 actually matched -> MUST immediately flip to UNWIND_RETRY_REQUIRED (never hold single leg as a box!).
            hv.active_positions.clear()
            hv.closed_positions.clear()
            hv._register_unknown_d1_box_legs("SPORTS_CORRIDOR_LIVE_NFL_1794779100_03462", cand, res_leg1_unknown, 0.0, 0.0)
            u1_filled = hv.active_positions["SPORTS_CORRIDOR_LIVE_NFL_1794779100_03462_UNK_1"]
            with (
                mock.patch.object(harv_mod, "STATE_FILE", tmp_p / "state.json"),
                mock.patch.object(
                    hv,
                    "_classify_entry",
                    return_value={"verdict": "ARRIVED", "balance": 22.0, "source": hv.ONCHAIN_SOURCE, "delta": 22.0, "evidence": None},
                ),
            ):
                self.assertTrue(hv._resolve_unknown_entry("SPORTS_CORRIDOR_LIVE_NFL_1794779100_03462_UNK_1", u1_filled))
            self.assertFalse(u1_filled["is_dominance_box"])
            self.assertTrue(u1_filled["is_legged_out_residual"])
            self.assertEqual(u1_filled["pending_unwind_tag"], "D1_LEGGED_OUT_RESIDUAL_UNWIND")
            self.assertEqual(u1_filled["exit_order_status"], "UNWIND_RETRY_REQUIRED")

    def test_reconcile_authoritative_ledger_skips_unconfirmed_entry_outcome_unknown_safeguard(self) -> None:
        import scripts.paa_autonomous_controller as pac
        from src.paa_os.accountant import PAAAccountant

        tok_decimal = "12345678901234567890"
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            state_payload = {
                "live_bankroll": 263.94,
                "active_positions": {
                    "SPORTS_CORRIDOR_LIVE_NFL_1794779100_03462_UNK_1": {
                        "trade_id": "SPORTS_CORRIDOR_LIVE_NFL_1794779100_03462_UNK_1",
                        "token_id": tok_decimal,
                        "status": "ENTRY_OUTCOME_UNKNOWN",
                        "exit_order_status": "ENTRY_OUTCOME_UNKNOWN",
                        "inventory_reconciled": False,
                        "pre_token_balance": 0.0,
                        "entry_shares": 22.0,
                        "remaining_shares": 22.0,
                        "notional_usd": 18.26,
                        "remaining_cost_basis": 18.26,
                        "trade_ids": [],
                        "transactions_hashes": [],
                        "sleeve": "SP3_SPORTS_CORRIDOR_DOMINANCE_BOX",
                    }
                },
                "closed_positions": [],
                "pending_entry_intents": {},
            }
            (tmp_p / "live_harvester_state.json").write_text(json.dumps(state_payload), encoding="utf-8")

            pusd_hex = "0x" + format(263_940_000, "064x")
            zero_hex = "0x" + format(0, "064x")

            class _FakeResp:
                def __init__(self, body: bytes) -> None:
                    self._body = body

                def read(self) -> bytes:
                    return self._body

                def __enter__(self) -> "_FakeResp":
                    return self

                def __exit__(self, *args: object) -> None:
                    return None

            rpc_body = json.dumps([
                {"id": "pusd", "result": pusd_hex},
                {"id": "usdce", "result": zero_hex},
                {"id": f"tok:{tok_decimal}", "result": zero_hex},
            ]).encode("utf-8")

            with (
                mock.patch.object(pac, "_http_get_json", return_value={"bids": [{"price": "0.17", "size": "10"}], "asks": [{"price": "0.83", "size": "25"}]}),
                mock.patch.object(pac.urllib.request, "urlopen", return_value=_FakeResp(rpc_body)),
            ):
                ledger_unk = pac.reconcile_authoritative_ledger(live_rpc_check=True, data_dir=tmp_p)

            acc = PAAAccountant(db=SimpleNamespace(), budget=SimpleNamespace(), data_dir=tmp_p)
            ok_unk, disc_unk, anom_unk = acc.verify_accounting_integrity(ledger_unk, state_override=state_payload)
            self.assertTrue(ok_unk, anom_unk)
            self.assertEqual(anom_unk, [])
            self.assertEqual(disc_unk, 0.0)
            self.assertEqual(ledger_unk["open_positions"][0]["shares_ledger"], 0.0)
            self.assertEqual(ledger_unk["open_positions"][0]["unconfirmed_intended_shares"], 22.0)

            # Confirmed position missing on-chain shares MUST still fail accounting verification cleanly!
            confirmed_state = json.loads(json.dumps(state_payload))
            confirmed_state["active_positions"]["SPORTS_CORRIDOR_LIVE_NFL_1794779100_03462_UNK_1"]["status"] = "POSITION_CONFIRMED"
            confirmed_state["active_positions"]["SPORTS_CORRIDOR_LIVE_NFL_1794779100_03462_UNK_1"]["inventory_reconciled"] = True
            (tmp_p / "live_harvester_state.json").write_text(json.dumps(confirmed_state), encoding="utf-8")
            with (
                mock.patch.object(pac, "_http_get_json", return_value={"bids": [{"price": "0.50", "size": "10"}], "asks": [{"price": "0.83", "size": "25"}]}),
                mock.patch.object(pac.urllib.request, "urlopen", return_value=_FakeResp(rpc_body)),
            ):
                ledger_conf = pac.reconcile_authoritative_ledger(live_rpc_check=True, data_dir=tmp_p)
            ok_conf, disc_conf, anom_conf = acc.verify_accounting_integrity(ledger_conf, state_override=confirmed_state)
            self.assertFalse(ok_conf)
            self.assertGreater(disc_conf, 1.5)
            self.assertTrue(any(a.startswith("CTF_SHARE_DISCREPANCY:") for a in anom_conf))

    def test_in_play_sports_2leg_corridor_blocked_and_empty_unwind_bid_book_rejected(self) -> None:
        from src.polymarket_research.stage_c_zero_loss_velocity import check_strict_pure_riskless_candidate_gate

        now_ts = time.time()
        harv_live = SimpleNamespace(
            dry_run=False,
            executor=SimpleNamespace(dry_run=False, client=object()),
            _last_known_collateral=263.94,
            active_positions={},
        )
        rb_cfg = {"strict_pure_riskless_mode": True}
        sp3_base = {
            "box_id": "SPORTS_CORRIDOR_LIVE_NFL_1794779100_03462",
            "sleeve_source": "SP3_SPORTS_CORRIDOR_DOMINANCE_BOX",
            "box_type": "SPORTS_CORRIDOR",
            "rule_verified": True,
            "min_state_net_payoff_usd": 1.98,
            "leg_a_market_id": "6303462",
            "leg_b_market_id": "6303460",
            "leg_a_token_id": "tok_panthers_no",
            "leg_b_token_id": "tok_saints_yes",
            "k_low": 2.5,
            "k_high": 4.5,
            "middle_width_pts": 2.0,
        }
        veto_inplay = check_strict_pure_riskless_candidate_gate(
            harv_live,
            {**sp3_base, "game_start_ts": now_ts - 300.0, "in_play_sports": True},
            rb_cfg,
        )
        self.assertEqual(veto_inplay, "PURE_RISKLESS_IN_PLAY_DELAYED_SPORTS_2LEG_BLOCKED:SP3_SPORTS_CORRIDOR_DOMINANCE_BOX")
        allow_pregame = check_strict_pure_riskless_candidate_gate(
            harv_live,
            {**sp3_base, "game_start_ts": now_ts + 7200.0, "in_play_sports": False},
            rb_cfg,
        )
        self.assertIsNone(allow_pregame)

        # Verify Alpha124ShadowDaemon gates live emission on in-play SP3 while preserving shadow tracking.
        import asyncio
        import src.polymarket_research.alpha_124_shadow_daemon as a124_mod

        with tempfile.TemporaryDirectory() as tmp_d:
            tmp_dp = Path(tmp_d)
            with (
                mock.patch.object(a124_mod, "DATA_DIR", tmp_dp),
                mock.patch.object(a124_mod, "STATE_FILE", tmp_dp / "a124_state.json"),
                mock.patch.object(a124_mod, "OPPS_FILE", tmp_dp / "a124_opps.json"),
                mock.patch.object(a124_mod, "LIVE_ALPHA124_STATE_MIRROR_FILE", tmp_dp / "a124_mirror.json"),
            ):
                daemon = a124_mod.Alpha124ShadowDaemon(single_scan=True)
            daemon.is_sleeve_grad8_ready = lambda _sl: True  # type: ignore[method-assign]
            emitted_sp3: list[dict[str, object]] = []
            shadow_sp3: list[str] = []

            async def _fake_shadow_2l(sleeve: str, dedupe_key: str, *args: object, **kwargs: object) -> None:
                shadow_sp3.append(dedupe_key)

            daemon.emit_live_two_leg_box_candidate = lambda **kw: (emitted_sp3.append(kw) or True)  # type: ignore[method-assign]
            daemon.open_shadow_two_leg_box = _fake_shadow_2l  # type: ignore[method-assign]
            sp3_inplay_spec = a124_mod.MultiSportCorridorSpec(
                event_id="ev_sp3_inplay",
                slug="sp3-inplay",
                sport="NFL",
                title="Panthers vs Saints",
                team_a="Panthers",
                team_b="Saints",
                start_ts=now_ts - 300.0,
                settle_est_ts=now_ts + 3600.0,
                legs_by_scope={
                    "Q1:SPREAD": [
                        SimpleNamespace(
                            relation="LT",
                            token_id="tok_panthers_no",
                            opp_token_id="tok_panthers_yes",
                            condition_id="c_pan_1",
                            market_id="6303462",
                            side_label="NO",
                            display_label="Panthers +4.5",
                            fee_rate=0.03,
                            fee_exponent=1.0,
                            threshold=4.5,
                            neg_risk=False,
                        ),
                        SimpleNamespace(
                            relation="GT",
                            token_id="tok_saints_yes",
                            opp_token_id="tok_saints_no",
                            condition_id="c_sai_1",
                            market_id="6303460",
                            side_label="YES",
                            display_label="Saints -2.5",
                            fee_rate=0.03,
                            fee_exponent=1.0,
                            threshold=2.5,
                            neg_risk=False,
                        ),
                        SimpleNamespace(
                            relation="GT",
                            token_id="tok_panthers_yes",
                            opp_token_id="tok_panthers_no",
                            condition_id="c_pan_1",
                            market_id="6303462",
                            side_label="YES",
                            display_label="Saints -4.5",
                            fee_rate=0.03,
                            fee_exponent=1.0,
                            threshold=4.5,
                            neg_risk=False,
                        ),
                        SimpleNamespace(
                            relation="LT",
                            token_id="tok_saints_no",
                            opp_token_id="tok_saints_yes",
                            condition_id="c_sai_1",
                            market_id="6303460",
                            side_label="NO",
                            display_label="Panthers +2.5",
                            fee_rate=0.03,
                            fee_exponent=1.0,
                            threshold=2.5,
                            neg_risk=False,
                        ),
                    ]
                },
            )
            daemon.multi_sport_games = {"ev_sp3_inplay": sp3_inplay_spec}
            daemon.nba_games = {}
            daemon.tennis_matches = {}
            daemon.esports_matches = {}
            daemon.soccer_trees = {}
            sp3_books = {
                "tok_panthers_no": {"asks": [{"price": "0.83", "size": "40.0"}], "bids": [{"price": "0.17", "size": "10.0"}]},
                "tok_saints_yes": {"asks": [{"price": "0.07", "size": "40.0"}], "bids": []},
                "tok_panthers_yes": {"asks": [{"price": "0.90", "size": "40.0"}], "bids": [{"price": "0.15", "size": "10.0"}]},
                "tok_saints_no": {"asks": [{"price": "0.99", "size": "40.0"}], "bids": [{"price": "0.92", "size": "10.0"}]},
            }

            async def _fetch_sp3(toks: list[str], timeout: float = 3.5) -> dict[str, dict[str, object]]:
                return {t: sp3_books[t] for t in toks if t in sp3_books}

            daemon.fetch_books_batch = _fetch_sp3  # type: ignore[method-assign]
            asyncio.run(daemon._scan_tradfi_sports_nr_core([], now_ts))
            self.assertEqual(emitted_sp3, [])
            self.assertGreaterEqual(len(shadow_sp3), 1)

            # Same fixture BEFORE kickoff MUST still emit live candidate cleanly!
            sp3_inplay_spec.start_ts = now_ts + 7200.0
            asyncio.run(daemon._scan_tradfi_sports_nr_core([], now_ts))
            self.assertEqual(len(emitted_sp3), 1)
            self.assertEqual(emitted_sp3[0]["extra_fields"]["in_play_sports"], False)

        # Real-CLOB _d1_step3_walk_and_call MUST reject empty unwind bid book (`"bids": []`).
        with (
            tempfile.TemporaryDirectory() as td_sp3,
            mock.patch.object(harv_mod, "DATA_DIR", Path(td_sp3)),
            mock.patch.object(harv_mod, "STATE_FILE", Path(td_sp3) / "live_harvester_state.json"),
        ):
            hv = PolymarketLiveHarvester(dry_run=True)
            hv.state_file = Path(td_sp3) / "live_harvester_state.json"
        hv.dry_run = False
        hv.executor = SimpleNamespace(dry_run=False, client=object())
        s2_stub = {
            "s1": {
                "candidate_box": sp3_base,
                "box_type": "SPORTS_CORRIDOR",
                "sleeve_src": "SP3_SPORTS_CORRIDOR_DOMINANCE_BOX",
                "cand_asset": "NFL",
                "tok_a": "tok_panthers_no",
                "tok_b": "tok_saints_yes",
                "lbl_a": "NO",
                "lbl_b": "YES",
                "px_a_lim": 0.83,
                "px_b_lim": 0.07,
                "sh_req": 22.0,
                "sh_a_gross": 22.0,
                "sh_b_gross": 22.0,
                "cap_net": 0.988,
                "fresh_box_net": 0.92,
                "avail_a": 40.0,
                "avail_b": 40.0,
                "fr_a": 0.0,
                "fr_b": 0.0,
                "fe_a": 1.0,
                "fe_b": 1.0,
                "ipc_age_ms": 1.0,
                "is_live_ctf_box": True,
                "now_ts": now_ts,
                "dedupe_k": "SP3_DK",
                "own_grad": True,
                "zero_fee_box": False,
                "_ft_cert_2l": True,
                "_v3_7d": False,
                "_zf1_cap": 0.9985,
                "_zf_c1_merge_ok": False,
            },
            "need_books": True,
            "need_sep_opp": True,
            "target_budget": 20.0,
            "rem_tte_s": 1800.0,
        }
        bk_a_with_bid = {"bids": [{"price": "0.17", "size": "15"}], "asks": [{"price": "0.83", "size": "40"}]}
        bk_b_empty_bids = {"bids": [], "asks": [{"price": "0.07", "size": "40"}]}
        bk_oa = {"bids": [{"price": "0.16", "size": "30"}], "asks": [{"price": "0.18", "size": "30"}]}
        bk_ob = {"bids": [{"price": "0.92", "size": "30"}], "asks": [{"price": "0.94", "size": "30"}]}
        rej_empty_bids = hv._d1_step3_walk_and_call(
            s2_stub, bk_a_with_bid, bk_b_empty_bids, bk_oa, bk_ob, 0.0, 0.0, 0.5, time.perf_counter_ns()
        )
        self.assertEqual(rej_empty_bids, {"executed": False, "reason": "FRESH_BOOK_WALK_REJECT:EMPTY_UNWIND_BID_BOOK"})

    def test_lp2a_purged_sell_cancel_recovery_simultaneous_cancel_and_stuck_monitor(self) -> None:
        """Verifies SELL purged-cancel verification, fill fallback, dual-ask cancel resilience, and >180s stuck monitor."""
        from unittest.mock import patch
        from src.polymarket_research.polymarket_live_executor import PolymarketLiveExecutor
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            _v8_query_order_fill_state,
            is_verified_zero_fill_cancel_purge,
            step_v8_lp_2a_cover_floor_orchestrator,
        )
        import audit_losing_trades as alt

        now_f = 1_794_805_000.0
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            y_tok = "tok_lp2a_yes_6367372"
            n_tok = "tok_lp2a_no_6367372"
            oid_y = "0xe364_oid_y"
            oid_n = "0xd52a_oid_n"

            with patch.dict("os.environ", {"POLYMARKET_RESERVATIONS_PATH": str(tmp_p / "reservations_1.json")}):
                # 1. Live-replica scenario: both zero-fill SELL asks purged from `/data/order/<id>` -> `None`,
                #    `cancel_orders` returns "already canceled or matched", 50.0 YES & 50.0 NO intact on-chain, 0 fills.
                ex1 = PolymarketLiveExecutor(dry_run=True, ledger_path=str(tmp_p / "orders1.jsonl"))
                ex1.dry_run = False
                ex1.is_authenticated = True
                ex1.auth_mode = "AUTHENTICATED_L2"
                ex1._purged_ghost_orders_file = tmp_p / "purged_ghosts_1.json"
                ex1.reserve_inventory(y_tok, 50.0, reservation_id=oid_y)
                ex1.reserve_inventory(n_tok, 50.0, reservation_id=oid_n)
                self.assertEqual(len(ex1.reservation_records), 2)
                collat_1 = {"usd": 214.02}
                ex1.client = SimpleNamespace(
                    cancel_orders=lambda oids: {
                        "canceled": [],
                        "not_canceled": {str(oids[0]): "order can't be found - already canceled or matched"},
                    },
                    get_order=lambda _oid: None,
                    get_open_orders=lambda: [],
                )
                ex1.get_order_status = lambda _oid: None  # type: ignore[method-assign]
                ex1.get_open_orders = lambda: []  # type: ignore[method-assign]
                ex1.get_conditional_balance = lambda _tok: 50.0  # type: ignore[method-assign]
                ex1.get_account_fills = lambda *_a, **_kw: []  # type: ignore[method-assign]
                ex1.get_collateral_balance = lambda: collat_1["usd"]  # type: ignore[method-assign]
                merged_calls: list[tuple[str, float]] = []

                def _merge_1(cid, sh, **_kw):
                    merged_calls.append((cid, sh))
                    collat_1["usd"] = round(collat_1["usd"] + float(sh), 6)
                    return {"merged": True, "success": True, "merged_pairs": sh}

                ex1.merge_complete_set_positions = _merge_1  # type: ignore[method-assign]
                harv1 = SimpleNamespace(
                    dry_run=False,
                    executor=ex1,
                    active_positions={
                        "LP2A_LIVE_6367372": {
                            "trade_id": "LP2A_LIVE_6367372",
                            "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                            "market_id": "6367372",
                            "condition_id": "0xcond_6367372",
                            "token_id": y_tok,
                            "yes_token_id": y_tok,
                            "no_token_id": n_tok,
                            "ask_yes_order_id": oid_y,
                            "ask_no_order_id": oid_n,
                            "ask_yes_px": 0.94,
                            "ask_no_px": 0.09,
                            "entry_shares": 50.0,
                            "remaining_shares": 50.0,
                            "entry_cost_usd": 50.0,
                            "notional_usd": 50.0,
                            "status_note": "LP_2A_CANCEL_PENDING_RECONCILE",
                            "_latest_yes_book": {"_ws_ts": now_f - 0.5, "bids": [{"price": "0.90", "size": "80"}], "asks": [{"price": "0.94", "size": "80"}]},
                            "_latest_no_book": {"_ws_ts": now_f - 0.5, "bids": [{"price": "0.05", "size": "80"}], "asks": [{"price": "0.09", "size": "80"}]},
                        }
                    },
                    closed_positions=[],
                    closed_trades=[],
                    _last_known_collateral=214.02,
                    _v8_lp_2a_candidates_path=str(tmp_p / "none.json"),
                    _riskless_boxes_cfg={"enable_v8_lp_2a_cover_floor_complete_set": True},
                )
                res1 = step_v8_lp_2a_cover_floor_orchestrator(harv1, now_ts=now_f)
                self.assertEqual(len(res1["closed"]), 1)
                self.assertEqual(res1["closed"][0]["close_reason"], "MERGED_ZERO_LOSS_FLOOR_BREACH")
                self.assertAlmostEqual(res1["closed"][0]["net_pnl_usd"], 0.0, places=6)
                self.assertAlmostEqual(res1["closed"][0]["payout_usd"], 50.0, places=6)
                self.assertEqual(merged_calls, [("0xcond_6367372", 50.0)])
                self.assertEqual(len(ex1.reservation_records), 0)
                self.assertEqual(len(harv1.active_positions), 0)
                self.assertAlmostEqual(harv1._last_known_collateral, 264.02, places=2)

            with patch.dict("os.environ", {"POLYMARKET_RESERVATIONS_PATH": str(tmp_p / "reservations_2.json")}):
                # 2. Adversarial silent SELL fill: YES filled 50 sh @ $0.94 ($47.00) while `/data/order/<id>` returns None;
                #    `is_verified_zero_fill_cancel_purge` MUST return False, `_v8_query_order_fill_state` recovers 50/$47,
                #    NO ask cancels cleanly, and `LP_2A` FOK-unwinds 50 NO locking positive profit!
                ex2 = PolymarketLiveExecutor(dry_run=True, ledger_path=str(tmp_p / "orders2.jsonl"))
                ex2.dry_run = False
                ex2.is_authenticated = True
                ex2.auth_mode = "AUTHENTICATED_L2"
                ex2._purged_ghost_orders_file = tmp_p / "purged_ghosts_2.json"
                ex2.reserve_inventory(y_tok, 50.0, reservation_id=oid_y)
                ex2.reserve_inventory(n_tok, 50.0, reservation_id=oid_n)
                ex2.client = SimpleNamespace(
                    cancel_orders=lambda oids: {
                        "canceled": [],
                        "not_canceled": {str(oids[0]): "order can't be found - already canceled or matched"},
                    },
                    get_order=lambda _oid: None,
                )
                ex2.get_order_status = lambda _oid: None  # type: ignore[method-assign]
                ex2.get_open_orders = lambda: []  # type: ignore[method-assign]
                ex2.get_conditional_balance = lambda tok: 0.0 if tok == y_tok else 50.0  # type: ignore[method-assign]
                collat_2 = {"usd": 214.02}
                ex2.get_collateral_balance = lambda: collat_2["usd"]  # type: ignore[method-assign]
                y_fill_rec = [
                    {
                        "fill_id": "f_y_1:0xe364",
                        "trade_id": "t_y_1",
                        "order_id": oid_y,
                        "side": "SELL",
                        "size": 50.0,
                        "price": 0.94,
                        "cash": 47.0,
                        "transaction_hash": "0xtx_y_1",
                        "status": "CONFIRMED",
                        "fee_usd": 0.0,
                    }
                ]
                ex2.get_account_fills = lambda tok, _since=0.0, _side=None, oid=None: (  # type: ignore[method-assign]
                    y_fill_rec if tok == y_tok else []
                )
                self.assertFalse(
                    is_verified_zero_fill_cancel_purge(
                        ex2,
                        oid_y,
                        0.0,
                        "order can't be found - already canceled or matched",
                        None,
                        token_id=y_tok,
                        pre_token_balance=50.0,
                        order_side="SELL",
                    )
                )
                q_sh, q_cash, q_fee, q_st = _v8_query_order_fill_state(ex2, oid_y, y_tok, 0.94)
                self.assertAlmostEqual(q_sh, 50.0, places=6)
                self.assertAlmostEqual(q_cash, 47.0, places=6)
                self.assertAlmostEqual(q_fee, 0.0, places=6)
                self.assertEqual(q_st, "MATCHED")

                unwind_calls_2: list[tuple[str, float, float]] = []

                def _unwind_2(tok, size, side="SELL", min_price=0.01, **_kw):
                    unwind_calls_2.append((tok, size, min_price))
                    collat_2["usd"] = round(collat_2["usd"] + 47.0 + float(size) * 0.062, 6)
                    return {"success": True, "matched_size": size, "taking_amount": round(size * 0.062, 4), "fee_usd": 0.0}

                ex2.execute_unwind_order = _unwind_2  # type: ignore[method-assign]
                harv2 = SimpleNamespace(
                    dry_run=False,
                    executor=ex2,
                    active_positions={
                        "LP2A_ADV_FILL": {
                            "trade_id": "LP2A_ADV_FILL",
                            "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                            "market_id": "6367372",
                            "condition_id": "0xcond_6367372",
                            "token_id": y_tok,
                            "yes_token_id": y_tok,
                            "no_token_id": n_tok,
                            "ask_yes_order_id": oid_y,
                            "ask_no_order_id": oid_n,
                            "ask_yes_px": 0.94,
                            "ask_no_px": 0.09,
                            "entry_shares": 50.0,
                            "remaining_shares": 50.0,
                            "entry_cost_usd": 50.0,
                            "credited_leg_cash_usd": 0.0,
                            "notional_usd": 50.0,
                            "tick_size": 0.0001,
                            "_latest_yes_book": {"_ws_ts": now_f - 0.3, "bids": [{"price": "0.93", "size": "80"}], "asks": [{"price": "0.95", "size": "80"}]},
                            "_latest_no_book": {"_ws_ts": now_f - 0.3, "bids": [{"price": "0.0604", "size": "80"}], "asks": [{"price": "0.070", "size": "80"}]},
                        }
                    },
                    closed_positions=[],
                    closed_trades=[],
                    _last_known_collateral=214.02,
                    _v8_lp_2a_candidates_path=str(tmp_p / "none.json"),
                    _riskless_boxes_cfg={"enable_v8_lp_2a_cover_floor_complete_set": True},
                )
                res2 = step_v8_lp_2a_cover_floor_orchestrator(harv2, now_ts=now_f)
                self.assertEqual(len(unwind_calls_2), 1)
                self.assertEqual(unwind_calls_2[0][0], n_tok)
                self.assertEqual(len(res2["closed"]), 1)
                self.assertEqual(res2["closed"][0]["close_reason"], "LP_2A_SINGLE_LEG_COVER_FLOOR_FOK_UNWOUND")
                self.assertGreater(res2["closed"][0]["net_pnl_usd"], 0.0)
                self.assertEqual(len(ex2.reservation_records), 0)

            with patch.dict("os.environ", {"POLYMARKET_RESERVATIONS_PATH": str(tmp_p / "reservations_3.json")}):
                # 3. Simultaneous dual-ask cancel on transient oid_y failure MUST still attempt & cancel oid_n in same pass!
                ex3 = PolymarketLiveExecutor(dry_run=True, ledger_path=str(tmp_p / "orders3.jsonl"))
                ex3.dry_run = False
                ex3.is_authenticated = True
                ex3.auth_mode = "AUTHENTICATED_L2"
                ex3._purged_ghost_orders_file = tmp_p / "purged_ghosts_3.json"
                ex3.reserve_inventory(y_tok, 50.0, reservation_id=oid_y)
                ex3.reserve_inventory(n_tok, 50.0, reservation_id=oid_n)
                canceled_attempted: list[str] = []

                def _cancel_3(oid_arg, **_kw):
                    canceled_attempted.append(str(oid_arg))
                    if str(oid_arg) == oid_y:
                        return {"order_id": oid_y, "is_canceled": False, "outcome": "UNKNOWN", "matched": 0.0, "not_canceled_reason": "TEMP_BUSY"}
                    ex3.release_inventory(reservation_id=str(oid_arg))
                    return {"order_id": oid_n, "is_canceled": True, "outcome": "CANCELED", "matched": 0.0}

                ex3.cancel_order = _cancel_3  # type: ignore[method-assign]
                ex3.get_order_fill_summary = lambda _oid, _tok=None: {"matched_size": 0.0, "status": "LIVE"}  # type: ignore[method-assign]
                ex3.get_collateral_balance = lambda: 214.02  # type: ignore[method-assign]
                harv3 = SimpleNamespace(
                    dry_run=False,
                    executor=ex3,
                    active_positions={
                        "LP2A_SIMUL_CANCEL": {
                            "trade_id": "LP2A_SIMUL_CANCEL",
                            "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                            "market_id": "6367372",
                            "condition_id": "0xcond_6367372",
                            "token_id": y_tok,
                            "yes_token_id": y_tok,
                            "no_token_id": n_tok,
                            "ask_yes_order_id": oid_y,
                            "ask_no_order_id": oid_n,
                            "ask_yes_px": 0.94,
                            "ask_no_px": 0.09,
                            "entry_shares": 50.0,
                            "remaining_shares": 50.0,
                            "entry_cost_usd": 50.0,
                            "notional_usd": 50.0,
                            "_latest_yes_book": {"_ws_ts": now_f - 0.5, "bids": [{"price": "0.90", "size": "80"}], "asks": [{"price": "0.94", "size": "80"}]},
                            "_latest_no_book": {"_ws_ts": now_f - 0.5, "bids": [{"price": "0.05", "size": "80"}], "asks": [{"price": "0.09", "size": "80"}]},
                        }
                    },
                    closed_positions=[],
                    closed_trades=[],
                    _last_known_collateral=214.02,
                    _v8_lp_2a_candidates_path=str(tmp_p / "none.json"),
                    _riskless_boxes_cfg={"enable_v8_lp_2a_cover_floor_complete_set": True},
                )
                step_v8_lp_2a_cover_floor_orchestrator(harv3, now_ts=now_f)
                self.assertEqual(canceled_attempted, [oid_y, oid_n])
                pos3 = harv3.active_positions["LP2A_SIMUL_CANCEL"]
                self.assertEqual(pos3["ask_yes_order_id"], oid_y)
                self.assertEqual(pos3["ask_no_order_id"], "")
                self.assertEqual(pos3["status_note"], "LP_2A_CANCEL_PENDING_RECONCILE")
                self.assertNotIn(oid_n, ex3.reservation_records)
                self.assertIn(oid_y, ex3.reservation_records)

            # 4. audit_losing_trades stuck >180s detector flags OPEN_POSITION_ANOMALY while ignoring <180s and disputed
            now_wall = time.time()
            st_stuck = {
                "active_positions": {
                    "LP2A_STUCK_OLD": {
                        "trade_id": "LP2A_STUCK_OLD",
                        "status": "POSITION_CONFIRMED",
                        "status_note": "LP_2A_CANCEL_PENDING_RECONCILE",
                        "_lp2a_stuck_since_ts": now_wall - 240.0,
                    },
                    "LP2A_FRESH": {
                        "trade_id": "LP2A_FRESH",
                        "status": "POSITION_CONFIRMED",
                        "status_note": "LP_2A_CANCEL_PENDING_RECONCILE",
                        "_lp2a_stuck_since_ts": now_wall - 60.0,
                    },
                    "KMIA_DISPUTED": {
                        "trade_id": "KMIA_DISPUTED",
                        "status": "POSITION_CONFIRMED",
                        "status_note": "LP_2A_CANCEL_PENDING_RECONCILE",
                        "_lp2a_stuck_since_ts": now_wall - 500.0,
                        "umaResolutionStatus": "disputed",
                    },
                }
            }
            anoms = alt.inspect_live_riskless_invariants(st_stuck)
            stuck_anoms = [a for a in anoms if a["code"] == "OPEN_POSITION_ANOMALY" and "LP_2A_CANCEL_PENDING_RECONCILE" in a["detail"]]
            self.assertEqual(len(stuck_anoms), 1)
            self.assertIn("LP2A_STUCK_OLD", stuck_anoms[0]["detail"])

    def test_relayer_v2_quota_circuit_breaker_negrisk_v2_5arg_abi_and_lp2a_quota_wait(self) -> None:
        """Verifies NegRiskV2 5-arg ABI, Relayer 400/429 circuit breakers, LP_2A quota-wait, and monitor rules."""
        from types import SimpleNamespace
        from unittest.mock import patch
        import audit_losing_trades as alt
        from src.polymarket_research.polymarket_live_executor import PolymarketLiveExecutor
        from src.polymarket_research.redeem_settled_positions import (
            CTF_ADAPTER_V2,
            NEG_RISK_ADAPTER,
            NEG_RISK_ADAPTER_V2,
            PUSD_ADDRESS,
            USDC_ADDRESS,
            encode_ctf_merge_or_split_calldata,
        )
        from src.polymarket_research.riskless_machine_gun_engine import (
            attempt_onchain_split_position,
            build_nr3_atomic_mint_all_yes_calls,
        )
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            _v8_relayer_headroom_ok,
            step_v8_lp_2a_cover_floor_orchestrator,
        )

        cid_hex = "0x" + "ab" * 32
        # 1. NegRiskAdapterV2 (pUSD) uses 5-arg 0x72ce4275/0x9e7212ad vs V1 (USDC.e) 2-arg 0xa3d7da1d/0xb10c5c17
        tgt_s_nr2, cd_s_nr2 = encode_ctf_merge_or_split_calldata(cid_hex, 25.0, collateral=PUSD_ADDRESS, is_split=True, neg_risk=True)
        tgt_m_nr2, cd_m_nr2 = encode_ctf_merge_or_split_calldata(cid_hex, 25.0, collateral=PUSD_ADDRESS, is_split=False, neg_risk=True)
        tgt_s_nr1, cd_s_nr1 = encode_ctf_merge_or_split_calldata(cid_hex, 25.0, collateral=USDC_ADDRESS, is_split=True, neg_risk=True)
        tgt_m_nr1, cd_m_nr1 = encode_ctf_merge_or_split_calldata(cid_hex, 25.0, collateral=USDC_ADDRESS, is_split=False, neg_risk=True)
        tgt_s_std2, _ = encode_ctf_merge_or_split_calldata(cid_hex, 25.0, collateral=PUSD_ADDRESS, is_split=True, neg_risk=False)
        self.assertEqual(tgt_s_nr2, NEG_RISK_ADAPTER_V2)
        self.assertTrue(cd_s_nr2.startswith("0x72ce4275"))
        self.assertEqual(tgt_m_nr2, NEG_RISK_ADAPTER_V2)
        self.assertTrue(cd_m_nr2.startswith("0x9e7212ad"))
        self.assertEqual(tgt_s_nr1, NEG_RISK_ADAPTER)
        self.assertTrue(cd_s_nr1.startswith("0xa3d7da1d"))
        self.assertEqual(tgt_m_nr1, NEG_RISK_ADAPTER)
        self.assertTrue(cd_m_nr1.startswith("0xb10c5c17"))
        self.assertEqual(tgt_s_std2, CTF_ADAPTER_V2)

        nr3_v2_calls = build_nr3_atomic_mint_all_yes_calls(
            "0x" + "cd" * 32, "0x" + "01" * 32, "0x" + "02" * 32, 0, 1, 15.0, collateral=PUSD_ADDRESS
        )
        self.assertTrue(nr3_v2_calls[0][1].startswith("0x72ce4275"))
        self.assertTrue(nr3_v2_calls[1][1].startswith("0x72ce4275"))

        # 2 & 3. Relayer HTTP 400 quarantine and HTTP 429 quota circuit breaker + pre-RPC short-circuit
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            with (
                patch.dict(
                    "os.environ",
                    {
                        "POLYMARKET_RESERVATIONS_PATH": str(tmp_p / "res.json"),
                        "BUILDER_API_KEY": "bk",
                        "BUILDER_SECRET": "c2VjcmV0",
                        "BUILDER_PASS_PHRASE": "bp",
                    },
                ),
            ):
                ex = PolymarketLiveExecutor(dry_run=True, ledger_path=str(tmp_p / "orders.jsonl"))
                pk_dummy = "0x" + "11" * 32
                ex.dry_run = False
                ex.signature_type = 3
                ex.private_key = pk_dummy
                ex.funder_address = "0x013A2474454fBd8738cff6a7f204eF1bc377F4e9"
                ex._relayer_backoff_until_wall_ts = 0.0
                ex._relayer_quota_reset_wall_ts = 0.0
                submit_responses = [
                    SimpleNamespace(status_code=400, text='{"error":"call blocked"}', content=b"{}"),
                    SimpleNamespace(
                        status_code=429,
                        text='{"error":"quota exceeded: 0 units remaining, resets in 54349 seconds"}',
                        content=b"{}",
                    ),
                ]
                submit_calls: list[str] = []

                class _Sess:
                    def post(self, url, **_kw):
                        submit_calls.append(url)
                        return submit_responses.pop(0)

                ex._sync_session = _Sess()
                r_400 = ex._submit_deposit_wallet_relayer_redemption(
                    pk=pk_dummy, funder_cs=ex.funder_address, nonce=1, calls=[{"target": NEG_RISK_ADAPTER_V2, "value": "0", "data": cd_s_nr2}], condition_id="split:0xbad"
                )
                self.assertIsNone(r_400)
                self.assertTrue(ex.should_defer_relayer_v2_op("split:0xbad")[0])
                sp_def = attempt_onchain_split_position(ex, "0xbad", 10.0)
                self.assertFalse(sp_def["success"])
                self.assertEqual(sp_def["error"], "SPLIT_RELAYER_DEFERRED")

                r_429 = ex._submit_deposit_wallet_relayer_redemption(
                    pk=pk_dummy, funder_cs=ex.funder_address, nonce=2, calls=[{"target": CTF_ADAPTER_V2, "value": "0", "data": cd_m_nr2}], condition_id="merge:0xgood"
                )
                self.assertIsNone(r_429)
                self.assertTrue(ex.is_relayer_quota_exhausted())
                self.assertEqual(_v8_relayer_headroom_ok(ex, 2), (False, 0))
                self.assertTrue(ex.should_defer_relayer_v2_op("merge:0xgood")[0])
                self.assertEqual(len(submit_calls), 2)
                # Subsequent merge retry MUST short-circuit without calling _sync_session.post
                self.assertIsNone(
                    ex.attempt_onchain_complete_set_merge("0xgood", min_pairs=5.0, max_pairs=50.0)
                )
                self.assertEqual(len(submit_calls), 2)

                # LP_2A transitions zero-ask complete set into LP_2A_AWAITING_RELAYER_QUOTA_RESET and skips intermediate ticks
                now_f = time.time()
                y_tok, n_tok = "tok_q_y", "tok_q_n"
                book_calls = 0

                def _cnt_bk(*_a, **_kw):
                    nonlocal book_calls
                    book_calls += 1
                    return None

                ex.get_order_book = _cnt_bk  # type: ignore[method-assign]
                ex.get_open_orders = lambda: []  # type: ignore[method-assign]
                ex.get_conditional_balance = lambda _t: 50.0  # type: ignore[method-assign]
                ex.merge_complete_set_positions = lambda *_a, **_kw: {"merged": False, "success": False}  # type: ignore[method-assign]
                harv = SimpleNamespace(
                    dry_run=False,
                    executor=ex,
                    active_positions={
                        "LP2A_QUOTA": {
                            "trade_id": "LP2A_QUOTA",
                            "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                            "market_id": "6367372",
                            "condition_id": "0xcond_q",
                            "token_id": y_tok,
                            "yes_token_id": y_tok,
                            "no_token_id": n_tok,
                            "ask_yes_order_id": "",
                            "ask_no_order_id": "",
                            "ask_yes_px": 0.94,
                            "ask_no_px": 0.09,
                            "entry_shares": 50.0,
                            "remaining_shares": 50.0,
                            "entry_cost_usd": 50.0,
                            "notional_usd": 50.0,
                            "_latest_yes_book": {"_ws_ts": now_f - 0.5, "bids": [{"price": "0.90", "size": "80"}], "asks": [{"price": "0.94", "size": "80"}]},
                            "_latest_no_book": {"_ws_ts": now_f - 0.5, "bids": [{"price": "0.05", "size": "80"}], "asks": [{"price": "0.09", "size": "80"}]},
                        }
                    },
                    closed_positions=[],
                    closed_trades=[],
                    _last_known_collateral=214.02,
                    _v8_lp_2a_candidates_path=str(tmp_p / "none.json"),
                    _riskless_boxes_cfg={"enable_v8_lp_2a_cover_floor_complete_set": True},
                )
                step_v8_lp_2a_cover_floor_orchestrator(harv, now_ts=now_f)
                p_q = harv.active_positions["LP2A_QUOTA"]
                self.assertEqual(p_q["status_note"], "LP_2A_AWAITING_RELAYER_QUOTA_RESET")
                self.assertGreater(p_q["relayer_quota_reset_ts"], now_f + 50000.0)
                first_stuck_ts = p_q["_lp2a_stuck_since_ts"]
                retry_ts = p_q["_lp2a_retry_after_ts"]
                self.assertGreaterEqual(retry_ts, now_f + 30.0)

                # Intermediate tick before retry_after_ts performs ZERO REST probes or merges
                p_q.pop("_latest_yes_book", None)
                book_calls = 0
                step_v8_lp_2a_cover_floor_orchestrator(harv, now_ts=now_f + 5.0)
                self.assertEqual(book_calls, 0)

                # Non-quota merge retry preserves original _lp2a_stuck_since_ts (never resets stuck clock)
                ex._relayer_quota_reset_wall_ts = 0.0
                p_q["status_note"] = "LP_2A_MERGE_RETRY_PENDING"
                p_q["_latest_yes_book"] = {"_ws_ts": retry_ts + 0.5, "bids": [{"price": "0.90", "size": "80"}], "asks": [{"price": "0.94", "size": "80"}]}
                p_q["_latest_no_book"] = {"_ws_ts": retry_ts + 0.5, "bids": [{"price": "0.05", "size": "80"}], "asks": [{"price": "0.09", "size": "80"}]}
                step_v8_lp_2a_cover_floor_orchestrator(harv, now_ts=retry_ts + 1.0)
                self.assertEqual(p_q["status_note"], "LP_2A_MERGE_RETRY_PENDING")
                self.assertEqual(p_q["_lp2a_stuck_since_ts"], first_stuck_ts)

        # 4. audit_losing_trades accepts valid LP_2A_AWAITING_RELAYER_QUOTA_RESET, flags overdue / open-ask / >180s retry
        now_wall = time.time()
        st_mon = {
            "active_positions": {
                "Q_WAIT_OK": {
                    "trade_id": "Q_WAIT_OK",
                    "status": "POSITION_CONFIRMED",
                    "status_note": "LP_2A_AWAITING_RELAYER_QUOTA_RESET",
                    "relayer_quota_reset_ts": now_wall + 10000.0,
                },
                "Q_WAIT_OVERDUE": {
                    "trade_id": "Q_WAIT_OVERDUE",
                    "status": "POSITION_CONFIRMED",
                    "status_note": "LP_2A_AWAITING_RELAYER_QUOTA_RESET",
                    "relayer_quota_reset_ts": now_wall - 700.0,
                },
                "M_RETRY_STUCK": {
                    "trade_id": "M_RETRY_STUCK",
                    "status": "POSITION_CONFIRMED",
                    "status_note": "LP_2A_MERGE_RETRY_PENDING",
                    "_lp2a_stuck_since_ts": now_wall - 240.0,
                },
            }
        }
        mon_anoms = [a for a in alt.inspect_live_riskless_invariants(st_mon) if a["code"] == "OPEN_POSITION_ANOMALY"]
        details_blob = " | ".join(a["detail"] for a in mon_anoms)
        self.assertEqual(len(mon_anoms), 2)
        self.assertNotIn("Q_WAIT_OK", details_blob)
        self.assertIn("Q_WAIT_OVERDUE", details_blob)
        self.assertIn("M_RETRY_STUCK", details_blob)

    def test_d1_xag_legged_out_forensic_regression_parallel_poison_and_unwind_depth(self) -> None:
        """
        Regression for `D1_LIVE_XAG_1794830400_64128_LEG_RESID`:
          1. `evaluate_d1_box_synth_split_upgrade` checks Relayer V2 quota headroom, per-leg `savings_bps >= 12.0`,
             and `opp_bid_depth >= 2.0 * shares`, preserving `use_parallel_d1 = True` (`parallel_dispatch=True`).
          2. `_fallback_direct` in `_call_atomic_box_sync` restores `_direct_use_parallel_d1`.
          3. `is_depth_verified_quiet_book` and `_passes_quiet_book_filter` reject 1-share dust top-of-book bids
             over an L2 vacuum (`0.37` x `1.0`, `0.32` x `15.0` vs ask `0.41`), and real-CLOB cross-market walk
             rejects with `FRESH_BOOK_WALK_REJECT:INSUFFICIENT_UNWIND_BID_DEPTH` (preserving `EMPTY_UNWIND_BID_BOOK`).
          4. Candle `DOMINANCE_BOX` (`D1_QUIET_BOOK_BOX`) maps to `DOMINANCE` (enforcing corridor invariant),
             while `FT_DUP1_EXACT_CROSS_EVENT_BOX` preserves `MACRO_DOMINANCE`.
          5. `_unwind_atomic_box_leg_sync` on `avail_u=None` + `not enough balance` defers cleanly in 1 Stage-1 call.
        """
        from src.polymarket_research import alpha_124_shadow_daemon as a124_mod
        from src.polymarket_research import stage_c_zero_loss_velocity as sc_mod
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            evaluate_d1_box_synth_split_upgrade,
            is_depth_verified_quiet_book,
            verify_cross_market_2leg_unwind_bid_depth,
        )

        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            hv = PolymarketLiveHarvester(dry_run=True)
            hv.state_file = tmp_p / "hv_xag.json"
            hv.dry_run = False
            hv.holistic_v5_live_mode = True
            hv._startup_reconciled = True
            hv.live_bankroll = 214.02
            hv._last_known_collateral = 214.02
            hv._effective_sizing_equity_usd = lambda eq, _t: (float(eq), {})
            hv._wallet_token_balance = lambda _t: (0.0, True)
            hv.save_state = lambda: None
            hv.executor.dry_run = False
            hv.executor.auth_mode = "LIVE"
            hv.executor.is_authenticated = True
            hv.executor.signature_type = 3
            hv.executor._relayer_quota_state_path = tmp_p / "rq.json"
            hv.executor.client = SimpleNamespace(_mock_children=None)
            hv.executor.get_collateral_balance = lambda: 214.02
            hv.executor._resolve_live_synth_router_enabled = lambda _=None: True
            hv.executor._has_pre_split_complete_set_inventory = lambda *_a: False
            hv.executor.prewarm_token_market_cache = lambda **_kw: None
            hv.executor.invalidate_collateral_cache = lambda: None

            tok_a, opp_a = "70641281" * 3, "70641282" * 3
            tok_b, opp_b = "70638011" * 3, "70638012" * 3
            now_ts = time.time()
            cand_xag = {
                "box_id": "D1_LIVE_XAG_TEST_1",
                "dedupe_key": "dk_xag_test_1",
                "box_type": "DOMINANCE_BOX",
                "sleeve_source": "D1_QUIET_BOOK_BOX",
                "asset": "XAG",
                "corridor_bps": 10.0,
                "is_quiet_book": True,
                "ts_unix": now_ts,
                "expiry_ts": now_ts + 500.0,
                "max_box_cost_net": 0.989,
                "box_cost_net": 0.981,
                "shares": 10.0,
                "leg_a_token_id": tok_a,
                "leg_a_opp_token_id": opp_a,
                "leg_a_market_id": "7064128",
                "leg_a_condition_id": "0x" + "aa" * 32,
                "leg_a_side": "UP",
                "leg_a_label": "15M_UP",
                "leg_a_strike": 47.79,
                "leg_a_limit_price": 0.53,
                "leg_a_fee_rate": 0.07,
                "leg_a_fee_exponent": 1.0,
                "leg_a_neg_risk": False,
                "leg_b_token_id": tok_b,
                "leg_b_opp_token_id": opp_b,
                "leg_b_market_id": "7063801",
                "leg_b_condition_id": "0x" + "bb" * 32,
                "leg_b_side": "DOWN",
                "leg_b_label": "1H_DOWN",
                "leg_b_strike": 47.84,
                "leg_b_limit_price": 0.41,
                "leg_b_fee_rate": 0.07,
                "leg_b_fee_exponent": 1.0,
                "leg_b_neg_risk": False,
            }
            s1_stub = {
                "candidate_box": cand_xag,
                "box_type": "DOMINANCE",
                "sleeve_src": "D1_QUIET_BOOK_BOX",
                "cand_asset": "XAG",
                "tok_a": tok_a,
                "tok_b": tok_b,
                "lbl_a": "15M_UP",
                "lbl_b": "1H_DOWN",
                "m_a": "7064128",
                "m_b": "7063801",
                "px_a_lim": 0.53,
                "px_b_lim": 0.41,
                "sh_req": 9.3,
                "sh_a_gross": 10.0,
                "sh_b_gross": 10.0,
                "cap_net": 0.985,
                "fresh_box_net": 0.975,
                "avail_a": 80.0,
                "avail_b": 15.0,
                "fr_a": 0.07,
                "fr_b": 0.07,
                "fe_a": 1.0,
                "fe_b": 1.0,
                "ipc_age_ms": 1.0,
                "is_live_ctf_box": True,
                "now_ts": now_ts,
                "dedupe_k": "dk_xag_test_1",
                "own_grad": True,
                "zero_fee_box": False,
                "_ft_cert_2l": False,
                "_v3_7d": False,
                "_zf1_cap": 0.9985,
                "_zf_c1_merge_ok": False,
            }
            s2_stub = {
                "s1": s1_stub,
                "need_books": True,
                "need_sep_opp": True,
                "opp_a": opp_a,
                "opp_b": opp_b,
                "target_budget": 10.0,
                "rem_tte_s": 500.0,
            }

            # 1a. Healthy bids + exhausted Relayer V2 quota => MUST return None and preserve parallel_dispatch=True!
            bk_a_deep = {"bids": [{"price": "0.50", "size": "30"}], "asks": [{"price": "0.53", "size": "80"}]}
            bk_b_deep = {"bids": [{"price": "0.38", "size": "30"}], "asks": [{"price": "0.41", "size": "15"}]}
            bk_oa_good = {"bids": [{"price": "0.48", "size": "50"}], "asks": [{"price": "0.52", "size": "50"}]}
            bk_ob_flat = {"bids": [{"price": "0.55", "size": "50"}], "asks": [{"price": "0.59", "size": "50"}]}
            hv.executor._relayer_quota_reset_wall_ts = now_ts + 3600.0
            s3_par = hv._d1_step3_walk_and_call(s2_stub, bk_a_deep, bk_b_deep, bk_oa_good, bk_ob_flat, 0.0, 0.0, 0.5, time.perf_counter_ns())
            self.assertTrue(s3_par.get("_s3_ok"), s3_par)
            self.assertIsNone(s3_par.get("_synth_route_plan"))
            self.assertTrue(s3_par["use_parallel_d1"])
            self.assertTrue(s3_par["box_call_kw"]["parallel_dispatch"])

            # 1b. Healthy Relayer quota + sub-hurdle savings (<12 bps, ~9.96 bps on opp_a @ 0.471) => MUST return None!
            hv.executor._relayer_quota_reset_wall_ts = 0.0
            (tmp_p / "rq.json").unlink(missing_ok=True)
            bk_oa_sub = {"bids": [{"price": "0.471", "size": "50"}], "asks": [{"price": "0.52", "size": "50"}]}
            self.assertIsNone(
                evaluate_d1_box_synth_split_upgrade(
                    hv, s1=s1_stub, s2=s2_stub, bk_a=bk_a_deep, bk_b=bk_b_deep,
                    bk_oa=bk_oa_sub, bk_ob=bk_ob_flat, live_walk_cap=0.985, direct_filled=True,
                )
            )
            # 1c. Healthy Relayer quota + >12 bps savings + thin opp_a depth (< 2.0 * shares) => MUST return None!
            bk_oa_thin = {"bids": [{"price": "0.485", "size": "6"}], "asks": [{"price": "0.52", "size": "50"}]}
            self.assertIsNone(
                evaluate_d1_box_synth_split_upgrade(
                    hv, s1=s1_stub, s2=s2_stub, bk_a=bk_a_deep, bk_b=bk_b_deep,
                    bk_oa=bk_oa_thin, bk_ob=bk_ob_flat, live_walk_cap=0.985, direct_filled=True,
                )
            )

            # 2. _fallback_direct in _call_atomic_box_sync restores _direct_use_parallel_d1=True even if runtime aborts
            fb_calls = []
            hv.executor.execute_v8_binary_synth_acquisition = lambda **_kw: {
                "executed_synth": False, "route_decision": "DIRECT_ASK", "must_abort_direct_fallback": False,
            }
            hv.executor.execute_atomic_dominance_box = lambda **kw: (
                fb_calls.append(dict(kw))
                or {
                    "success": True, "shares": kw["shares"],
                    "leg_1": {"token_id": tok_a, "label": "15M_UP", "price": 0.54, "matched_shares": kw["shares"], "raw": {"makingAmount": 5.0}},
                    "leg_2": {"token_id": tok_b, "label": "1H_DOWN", "price": 0.41, "matched_shares": kw["shares"], "raw": {"makingAmount": 4.0}},
                }
            )
            synth_pl_mock = evaluate_d1_box_synth_split_upgrade(
                hv, s1=s1_stub, s2=s2_stub, bk_a=bk_a_deep, bk_b=bk_b_deep,
                bk_oa=bk_oa_good, bk_ob=bk_ob_flat, live_walk_cap=0.985, direct_filled=True,
            )
            self.assertIsNotNone(synth_pl_mock)
            s3_fb_test = dict(s3_par)
            s3_fb_test["_synth_route_plan"] = synth_pl_mock
            s3_fb_test["use_parallel_d1"] = False
            s3_fb_test["_direct_use_parallel_d1"] = True
            s3_fb_test["box_call_kw"] = {**s3_par["box_call_kw"], "parallel_dispatch": False}
            hv._call_atomic_box_sync(s3_fb_test)
            self.assertEqual(len(fb_calls), 1)
            self.assertTrue(fb_calls[0]["parallel_dispatch"])

            # 3. 1-share dust bid (`0.37` x `1.0`) masking `$0.32` vacuum fails quiet-book & unwind bid-depth gates
            bk_b_dust = {
                "bids": [{"price": "0.37", "size": "1.0"}, {"price": "0.32", "size": "15.0"}],
                "asks": [{"price": "0.41", "size": "15.0"}],
            }
            self.assertFalse(is_depth_verified_quiet_book(bk_b_dust, min_shares=9.3, max_spread=0.041))
            d_shadow = a124_mod.Alpha124ShadowDaemon(single_scan=True)
            d_shadow.get_return_bps = lambda *_a: 0.0
            d_shadow._last_any_shock_ts_by_asset = {}
            w_stub = {
                "shares": 9, "net_paired_shares": 9.3, "avail_a_shares": 80.0, "avail_b_shares": 15.0,
                "leg_a_walk": {"best_ask": 0.53}, "leg_b_walk": {"best_ask": 0.41},
            }
            self.assertFalse(d_shadow._passes_quiet_book_filter("XAG", bk_a_deep, bk_b_dust, w_stub, now_ts))
            rej_vacuum = hv._d1_step3_walk_and_call(s2_stub, bk_a_deep, bk_b_dust, bk_oa_good, bk_ob_flat, 0.0, 0.0, 0.5, time.perf_counter_ns())
            self.assertEqual(rej_vacuum, {"executed": False, "reason": "FRESH_BOOK_WALK_REJECT:INSUFFICIENT_UNWIND_BID_DEPTH"})
            self.assertEqual(
                verify_cross_market_2leg_unwind_bid_depth(bk_a_deep, {"bids": [], "asks": [{"price": "0.41", "size": "15"}]}, 9.3, 0.54, 0.41),
                "FRESH_BOOK_WALK_REJECT:EMPTY_UNWIND_BID_BOOK",
            )

            # 4. Candle DOMINANCE_BOX (`D1_QUIET_BOOK_BOX`) maps to DOMINANCE (corridor check) vs FT_DUP1 -> MACRO_DOMINANCE
            hv.executor.get_market_book = lambda tid: {
                tok_a: bk_a_deep, tok_b: bk_b_deep, opp_a: bk_oa_good, opp_b: bk_ob_flat,
            }[tid]
            hv.executor.get_market_books_batch = lambda toks: {
                t: {tok_a: bk_a_deep, tok_b: bk_b_deep, opp_a: bk_oa_good, opp_b: bk_ob_flat}[t] for t in toks
            }
            grad_xag = (
                {
                    "D1_QUIET_BOOK_BOX": {"closed": 12, "win_rate_pct": 100.0, "realized_pnl_t1000_usd": 5.0},
                    "FT_DUP1_EXACT_CROSS_EVENT_BOX": {"closed": 12, "win_rate_pct": 100.0, "realized_pnl_t1000_usd": 5.0},
                },
                {},
                None,
            )
            with mock.patch.object(sc_mod, "load_alpha124_graduation_maps_with_lkg_cache", return_value=grad_xag):
                res_dom = hv.maybe_execute_graduated_d1_box({**cand_xag, "corridor_bps": 2.0})
            self.assertFalse(res_dom["executed"])
            self.assertIn("CORRIDOR_TOO_NARROW_OR_MISSING", res_dom["reason"])

            ft_macro_cand = {
                "box_id": "FT_DUP1_MAP_CHK",
                "dedupe_key": "dk_ft_dup1_chk",
                "box_type": "DOMINANCE_BOX",
                "sleeve_source": "FT_DUP1_EXACT_CROSS_EVENT_BOX",
                "opportunity_class": "CLASS_B",
                "rule_verified": True,
                "min_state_net_payoff_usd": 0.20,
                "leg_count": 2,
                "asset": "MACRO",
                "ts_unix": now_ts,
                "expiry_ts": now_ts + 7200.0,
                "shares": 10.0,
                "box_cost_net": 0.95,
                "max_box_cost_net": 0.992,
                "leg_a_token_id": tok_a, "leg_a_opp_token_id": opp_a, "leg_a_market_id": "7064128",
                "leg_a_condition_id": "0x" + "aa" * 32, "leg_a_side": "YES", "leg_a_limit_price": 0.54,
                "leg_a_fee_rate": 0.0, "leg_a_neg_risk": False,
                "leg_b_token_id": tok_b, "leg_b_opp_token_id": opp_b, "leg_b_market_id": "7063801",
                "leg_b_condition_id": "0x" + "bb" * 32, "leg_b_side": "NO", "leg_b_limit_price": 0.41,
                "leg_b_fee_rate": 0.0, "leg_b_neg_risk": False,
            }
            s1_ft = hv._d1_step1_gate_and_preempt(ft_macro_cand, concurrent_ok=True)
            self.assertTrue(s1_ft.get("_s1_ok"), s1_ft)
            self.assertEqual(s1_ft["box_type"], "MACRO_DOMINANCE")
            hv._d1_release_inflight_slot(s1_ft["slot_info"])

            # 5. Pre-settlement `not enough balance` unwind defers cleanly after Stage-1 without Stage-2 400 spam
            uw_calls = []
            hv.executor.get_unreserved_conditional_balance = lambda _t: None
            hv.executor.execute_unwind_order = lambda *_a, **_kw: (
                uw_calls.append(dict(_kw))
                or {"success": False, "outcome_unknown": False, "error": "PolyApiException[status_code=400, error_message={'error': 'not enough balance / allowance'}]"}
            )
            uw_res, resid_rec = hv.executor._unwind_atomic_box_leg_sync(
                {"pre_bal_map": {tok_b: 0.0}, "worst_box_cost_net": 0.98},
                tok_b, "1H_DOWN", 9.3, 0.41, False, "0xfbd6", {},
            )
            self.assertEqual(len(uw_calls), 1)
            self.assertEqual(uw_res["error"], "DEFERRED_TO_ASYNC_SUPERVISOR_PENDING_SETTLEMENT")
            self.assertEqual(resid_rec["unwound_shares"], 0.0)
            self.assertAlmostEqual(resid_rec["residual_shares"], 9.3, places=4)

    def test_d1_xau_v2_gross_share_and_pusd_fee_htm_reconciliation_prevents_safeguard(self) -> None:
        """
        Regression for `D1_LIVE_XAU_1794837600_69051` `ACCOUNTING_SAFEGUARD_ACTIVE`:
          1. Protocol V2 settles 100% of gross BUY shares on-chain (`12.25` L1, `13.00` L2) and charges
             fees in `pUSD` cash (`$0.1372` L1, `$0.0745` L2).
          2. `reconcile_v2_settled_gross_shares_and_cash_fee` upgrades `entry_shares`, `remaining_shares`,
             `entry_fee_asset="USDC"`, `fee_usd`, `box_total_cost_usd`, and `box_cost_net` across BOTH
             `MATCHED_PENDING_SETTLEMENT` and already-`POSITION_CONFIRMED` / `AWAITING_REDEMPTION` HTM legs,
             while skipping `D-001` KMIA / disputed positions.
          3. `PAAAccountant.verify_accounting_integrity` returns `(True, 0.0, [])` with zero `CTF_SHARE_DISCREPANCY`.
        """
        from src.paa_os.accountant import PAAAccountant
        from src.paa_os.budget import BudgetManager
        from src.paa_os.task_db import PAATaskDB
        from src.polymarket_research.polymarket_live_harvester import ExecutionStatus
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            reconcile_v2_settled_gross_shares_and_cash_fee,
        )

        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            hv = PolymarketLiveHarvester(dry_run=True)
            hv.state_file = tmp_p / "hv_xau_v2.json"
            hv.dry_run = False
            hv.live_bankroll = 201.83
            hv._last_known_collateral = 201.83
            hv._last_entry_debit_window = None
            hv.executor.invalidate_collateral_cache = lambda: None
            tok_l1 = "67732031704027065837152210449830025821975835582755270826653283957623199772032"
            tok_l2 = "101261217914566875638189824840542609418458160803977512262768516307138287260095"
            pos_l1 = {
                "trade_id": "D1_LIVE_XAU_1794837600_69051_L1",
                "box_id": "D1_LIVE_XAU_1794837600_69051",
                "is_dominance_box": True,
                "hold_to_maturity_lock": True,
                "asset": "XAU",
                "token_id": tok_l1,
                "status": ExecutionStatus.MATCHED_PENDING_SETTLEMENT,
                "exit_order_status": "DETERMINISTIC_TERMINAL_HOLD",
                "entry_shares": 12.07,
                "gross_entry_shares": 12.25,
                "remaining_shares": 12.07,
                "remaining_exit_shares": 12.07,
                "exit_order_size": 12.07,
                "filled_exit_shares": 0.0,
                "notional_usd": 9.80,
                "entry_price": 0.8119,
                "fee_usd": 0.0,
                "entry_fee_cash_usd": 0.0,
                "entry_fee_asset": "SHARES",
                "fee_rate_applied": 0.07,
                "fee_exponent_applied": 1.0,
                "pre_token_balance": 0.0,
                "inventory_reconciled": False,
            }
            pos_l2 = {
                "trade_id": "D1_LIVE_XAU_1794837600_69051_L2",
                "box_id": "D1_LIVE_XAU_1794837600_69051",
                "is_dominance_box": True,
                "hold_to_maturity_lock": True,
                "asset": "XAU",
                "token_id": tok_l2,
                "status": ExecutionStatus.POSITION_CONFIRMED,
                "exit_order_status": "DETERMINISTIC_TERMINAL_HOLD",
                "entry_shares": 12.17,
                "gross_entry_shares": 13.00,
                "remaining_shares": 12.17,
                "remaining_exit_shares": 12.17,
                "exit_order_size": 12.17,
                "filled_exit_shares": 0.0,
                "notional_usd": 1.17,
                "entry_price": 0.0961,
                "fee_usd": 0.0,
                "entry_fee_cash_usd": 0.0,
                "entry_fee_asset": "SHARES",
                "fee_rate_applied": 0.07,
                "fee_exponent_applied": 1.0,
                "pre_token_balance": 0.0,
                "inventory_reconciled": True,
            }
            kmia_pos = {
                "trade_id": "KMIA_LIVE_6707502",
                "asset": "KMIA",
                "token_id": "kmia_tok",
                "status": ExecutionStatus.POSITION_CONFIRMED,
                "entry_shares": 10.0,
                "gross_entry_shares": 11.0,
                "entry_fee_asset": "SHARES",
                "fee_usd": 0.0,
                "umaResolutionStatus": "disputed",
            }
            hv.active_positions = {
                pos_l1["trade_id"]: pos_l1,
                pos_l2["trade_id"]: pos_l2,
                kmia_pos["trade_id"]: kmia_pos,
            }
            bals = {tok_l1: (12.25, hv.ONCHAIN_SOURCE), tok_l2: (13.00, hv.ONCHAIN_SOURCE), "kmia_tok": (11.0, hv.ONCHAIN_SOURCE)}
            hv._wallet_token_balance = lambda t: bals[t]

            self.assertFalse(reconcile_v2_settled_gross_shares_and_cash_fee(hv, kmia_pos, confirm_status=ExecutionStatus.POSITION_CONFIRMED))
            self.assertTrue(reconcile_v2_settled_gross_shares_and_cash_fee(hv, pos_l1, confirm_status=ExecutionStatus.POSITION_CONFIRMED))
            self.assertTrue(reconcile_v2_settled_gross_shares_and_cash_fee(hv, pos_l2, confirm_status=ExecutionStatus.POSITION_CONFIRMED))

            self.assertEqual(pos_l1["status"], ExecutionStatus.POSITION_CONFIRMED)
            self.assertTrue(pos_l1["inventory_reconciled"])
            self.assertAlmostEqual(pos_l1["entry_shares"], 12.25, places=4)
            self.assertEqual(pos_l1["entry_fee_asset"], "USDC")
            self.assertAlmostEqual(pos_l1["fee_usd"], 0.1372, places=4)
            self.assertAlmostEqual(pos_l1["entry_price"], 0.80, places=4)

            self.assertAlmostEqual(pos_l2["entry_shares"], 13.00, places=4)
            self.assertAlmostEqual(pos_l2["remaining_shares"], 13.00, places=4)
            self.assertEqual(pos_l2["entry_fee_asset"], "USDC")
            self.assertAlmostEqual(pos_l2["fee_usd"], 0.0745, places=4)
            self.assertAlmostEqual(pos_l2["entry_price"], 0.09, places=4)
            self.assertAlmostEqual(pos_l2["box_total_cost_usd"], 11.1817, places=4)
            self.assertAlmostEqual(pos_l2["box_cost_net"], round(11.1817 / 12.25, 5), places=5)

            db = PAATaskDB(tmp_p / "paa.db")
            budget = BudgetManager(db)
            acct = PAAAccountant(db, budget, data_dir=tmp_p)
            ledger_ok = {
                "free_cash_pusd": 201.83,
                "free_cash_pusd_only": 201.83,
                "open_positions": [
                    {"trade_id": pos_l1["trade_id"], "token_id": tok_l1, "status": "POSITION_CONFIRMED", "shares_ledger": pos_l1["entry_shares"], "shares_onchain": 12.25, "best_bid": 0.73},
                    {"trade_id": pos_l2["trade_id"], "token_id": tok_l2, "status": "POSITION_CONFIRMED", "shares_ledger": pos_l2["entry_shares"], "shares_onchain": 13.00, "best_bid": 0.06},
                ],
            }
            ok_acct, disc_usd, anomalies = acct.verify_accounting_integrity(
                ledger_ok, state_override={"live_bankroll": 201.83, "active_positions": {pos_l1["trade_id"]: pos_l1, pos_l2["trade_id"]: pos_l2}}
            )
            self.assertTrue(ok_acct, anomalies)
            self.assertEqual(disc_usd, 0.0)
            self.assertEqual(anomalies, [])

    def test_permission_gate_envelope_and_protected_files_intact(self) -> None:
        import inspect
        from src.paa_os.permissions import PermissionGate
        from src.polymarket_research.polymarket_live_executor import PolymarketLiveExecutor
        from src.polymarket_research.redeem_settled_positions import encode_ctf_merge_or_split_calldata
        from src.polymarket_research.riskless_machine_gun_engine import build_nr3_atomic_mint_all_yes_calls
        from src.polymarket_research import riskless_protocol_v2_expansion as rp2

        gate = PermissionGate()
        cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        prev_cfg = json.loads(json.dumps(cfg))
        prev_cfg["riskless_boxes"]["enable_s2_twap_lock_live"] = True
        ok_env, vio_env = gate.inspect_config_envelope(prev_cfg, cfg)
        self.assertTrue(ok_env, vio_env)
        changed_files = [
            "config/polymarket_strategy_and_risk.json",
            "src/polymarket_research/holistic_strategy_governance.py",
            "src/polymarket_research/polymarket_live_harvester.py",
            "src/polymarket_research/polymarket_live_executor.py",
            "src/polymarket_research/redeem_settled_positions.py",
            "src/polymarket_research/riskless_machine_gun_engine.py",
            "src/polymarket_research/riskless_protocol_v2_expansion.py",
            "src/polymarket_research/alpha_124_shadow_daemon.py",
            "src/polymarket_research/stage_c_zero_loss_velocity.py",
            "scripts/paa_autonomous_controller.py",
            "audit_losing_trades.py",
            "tests/test_stage_c_zero_loss_velocity.py",
            "tests/test_v8_harvester_and_executor_qa.py",
        ]
        safe_diff_chunks = [
            (REPO_ROOT / rel).read_text(encoding="utf-8")
            for rel in (
                "config/polymarket_strategy_and_risk.json",
                "src/polymarket_research/alpha_124_shadow_daemon.py",
                "src/polymarket_research/stage_c_zero_loss_velocity.py",
                "scripts/paa_autonomous_controller.py",
                "audit_losing_trades.py",
            )
        ] + [
            inspect.getsource(encode_ctf_merge_or_split_calldata),
            inspect.getsource(build_nr3_atomic_mint_all_yes_calls),
            inspect.getsource(rp2.is_verified_zero_fill_cancel_purge),
            inspect.getsource(rp2._v8_relayer_headroom_ok),
            inspect.getsource(rp2._v8_query_order_fill_state),
            inspect.getsource(rp2._v8_cancel_sell_order_safe),
            inspect.getsource(rp2.step_v8_lp_2a_cover_floor_orchestrator),
            inspect.getsource(rp2.is_depth_verified_quiet_book),
            inspect.getsource(rp2.verify_cross_market_2leg_unwind_bid_depth),
            inspect.getsource(rp2.evaluate_d1_box_synth_split_upgrade),
            inspect.getsource(rp2.reconcile_v2_settled_gross_shares_and_cash_fee),
            inspect.getsource(rp2.reconcile_zero_cash_matched_exit_closed_records),
            inspect.getsource(PolymarketLiveExecutor._resolve_relayer_quota_state_path),
            inspect.getsource(PolymarketLiveExecutor.is_relayer_quota_exhausted),
            inspect.getsource(PolymarketLiveExecutor.should_defer_relayer_v2_op),
            inspect.getsource(PolymarketLiveExecutor._handle_relayer_v2_http_failure),
            inspect.getsource(PolymarketLiveExecutor._unwind_atomic_box_leg_sync),
            inspect.getsource(PolymarketLiveExecutor.cancel_order),
            inspect.getsource(PolymarketLiveExecutor._verify_and_release_canceled_reservation_bg),
            inspect.getsource(PolymarketLiveExecutor.cancel_order_fast),
            inspect.getsource(PolymarketLiveHarvester._d1_step1_gate_and_preempt),
            inspect.getsource(PolymarketLiveHarvester._d1_step3_walk_and_call),
            inspect.getsource(PolymarketLiveHarvester._call_atomic_box_sync),
            inspect.getsource(PolymarketLiveHarvester._record_order_summary),
            inspect.getsource(PolymarketLiveHarvester.record_fill_and_update_position),
            inspect.getsource(PolymarketLiveHarvester.reconcile_with_exchange),
            inspect.getsource(PolymarketLiveHarvester.check_resolutions_and_manage_positions),
        ]
        synth_diff = "\n".join("+" + ln for chunk in safe_diff_chunks for ln in chunk.splitlines())
        ok_diff, vio_diff = gate.inspect_candidate_diff(
            changed_files,
            synth_diff,
            baseline_cfg=prev_cfg,
            candidate_cfg=cfg,
        )
        self.assertTrue(ok_diff, vio_diff)

    def test_unresolved_settlement_invalid_evicted_zero_match_race_preserves_estimate_and_heals(self) -> None:
        from src.polymarket_research import riskless_protocol_v2_expansion as rp2

        hv = PolymarketLiveHarvester.__new__(PolymarketLiveHarvester)
        hv.dry_run = False
        hv.active_positions = {}
        hv.closed_positions = []
        hv.save_state = lambda: None
        hv._exit_taker_fee_rate = lambda _p: 0.0

        oid = "0x6aba8576771daf0c035b493531126b230eea6581d84bdc88157cd500e9344f4a"
        tok = "60272914436030960182550621845757602046391307627949083607366352190030001345326"
        pos = {
            "trade_id": "MKR_LOCK1_LIVE_SPORTS_TOTALS_1794950990_98534",
            "box_id": "MKR_LOCK1_LIVE_SPORTS_TOTALS_1794950990_98534",
            "market_id": "7098534",
            "token_id": tok,
            "is_single_leg_lock": True,
            "entry_shares": 13.0,
            "remaining_shares": 13.0,
            "notional_usd": 12.909,
            "fee_usd": 0.0,
            "target_exit_price": 1.0,
            "exit_order_id": oid,
            "exit_order_size": 13.0,
        }
        # Step 1: Initial matched GTC recycle fill before Polygon mines tx (`estimated_cash=12.987`).
        hv.record_fill_and_update_position(pos, oid, 13.0, 12.987, 0.0, cash_is_estimated=True)
        pos["exit_cash_estimated"] = True
        self.assertAlmostEqual(pos["estimated_exit_cash"], 12.987, places=4)
        self.assertEqual(pos["confirmed_realized_cash"], 0.0)

        # Step 2: 147 ms later CLOB evicts filled order (`status="INVALID", matched=0.0, cash=None, cash_is_estimated=False`).
        evicted_summary = {
            "order_id": oid,
            "matched": 0.0,
            "cash": None,
            "cash_is_estimated": False,
            "is_canceled": True,
        }
        booked = hv._record_order_summary(pos, evicted_summary, fallback_px=0.999, taker=False)
        self.assertFalse(booked)
        self.assertTrue(pos["order_records"][oid]["cash_is_estimated"])
        self.assertAlmostEqual(pos["order_records"][oid]["estimated_cash"], 12.987, places=4)
        self.assertAlmostEqual(pos["estimated_exit_cash"], 12.987, places=4)

        # Defense-in-depth: direct call with matched_shares=0.0, taking_cash=0.0, cash_is_estimated=False also preserves estimate.
        hv.record_fill_and_update_position(pos, oid, 0.0, 0.0, 0.0, cash_is_estimated=False)
        self.assertTrue(pos["order_records"][oid]["cash_is_estimated"])
        self.assertAlmostEqual(pos["estimated_exit_cash"], 12.987, places=4)

        # Step 3: Self-heal of historical closed record + duplicate trade_id disambiguation (`_SEQ2`).
        clip1 = {
            "trade_id": "MKR_LOCK1_LIVE_SPORTS_TOTALS_1794950990_98534",
            "box_id": "MKR_LOCK1_LIVE_SPORTS_TOTALS_1794950990_98534",
            "is_single_leg_lock": True,
            "notional_usd": 12.909,
            "filled_exit_shares": 12.9814,
            "payout_usd": 12.9684,
            "net_pnl_usd": 0.06,
            "won": True,
        }
        clip2_phantom = {
            "trade_id": "MKR_LOCK1_LIVE_SPORTS_TOTALS_1794950990_98534",
            "box_id": "MKR_LOCK1_LIVE_SPORTS_TOTALS_1794950990_98534",
            "token_id": tok,
            "is_single_leg_lock": True,
            "close_reason": "HTM_PASSIVE_MAKER_RECYCLE_FILLED",
            "status": "FILLED",
            "notional_usd": 12.909,
            "fee_usd": 0.0,
            "filled_exit_shares": 13.0,
            "payout_usd": 0.0,
            "confirmed_realized_cash": 0.0,
            "realized_exit_cash": 0.0,
            "average_exit_price": 0.0,
            "net_pnl_usd": -12.91,
            "won": False,
            "order_records": {
                oid: {"size": 13.0, "matched": 13.0, "cash": 0.0, "confirmed_cash": 0.0, "estimated_cash": 0.0, "fee": 0.0, "cash_is_estimated": False}
            },
        }
        hv.closed_positions = [clip1, clip2_phantom]

        class _StubEx:
            def get_account_fills(self, token_id: str, side: str = "SELL", order_id: str = "") -> list:
                return [{
                    "fill_id": f"4c8652b2:{order_id}",
                    "trade_id": "4c8652b2-0626-4f2a-a1f0-9f8966e7842f",
                    "order_id": order_id,
                    "side": "SELL",
                    "size": 13.0,
                    "price": 0.999,
                    "cash": 12.987,
                    "status": "CONFIRMED",
                    "transaction_hash": "0xe6d8835688213b45d59bdcec18538b8445d5fec5b0324c3d66663d19a24b95ce",
                }]

        hv.executor = _StubEx()
        repaired = rp2.reconcile_zero_cash_matched_exit_closed_records(hv, now_ts=1794972000.0)
        self.assertGreaterEqual(repaired, 2)
        self.assertEqual(clip2_phantom["trade_id"], "MKR_LOCK1_LIVE_SPORTS_TOTALS_1794950990_98534_SEQ2")
        self.assertAlmostEqual(clip2_phantom["payout_usd"], 12.987, places=3)
        self.assertAlmostEqual(clip2_phantom["average_exit_price"], 0.999, places=3)
        self.assertAlmostEqual(clip2_phantom["net_pnl_usd"], 0.078, places=2)
        self.assertTrue(clip2_phantom["won"])

    def test_relayer_v2_wallet_busy_http_400_sets_short_backoff_not_900s_cooldown(self) -> None:
        ex = PolymarketLiveExecutor(dry_run=True)
        ex.dry_run = False
        ex.signature_type = 3
        ex._relayer_daily_submit_count = 5
        ex._relayer_redemption_cooldown = {}
        ex._relayer_backoff_until_wall_ts = 0.0
        ex._persist_relayer_quota_to_disk = lambda _t=None: None
        ex._sync_relayer_quota_from_disk = lambda _t=None: None

        now_s = 1794975482.0
        op_tag = "merge:0xdcb431c45911812e13749c7e71f376c97abf70b02f619b6c24558819fecf5766"
        ex._handle_relayer_v2_http_failure(
            400,
            '{"error":"wallet busy: active action exists"}',
            op_tag,
            ex._relayer_redemption_cooldown,
            now_s,
        )
        self.assertNotIn(op_tag, ex._relayer_redemption_cooldown)
        self.assertEqual(ex._relayer_daily_submit_count, 5)
        self.assertAlmostEqual(ex._relayer_backoff_until_wall_ts, now_s + 4.0, places=3)
        self.assertTrue(ex.should_defer_relayer_v2_op(op_tag, now_ts=now_s + 2.0)[0])
        self.assertFalse(ex.should_defer_relayer_v2_op(op_tag, now_ts=now_s + 4.5)[0])

        # Non-busy malformed 400 still applies 900s op cooldown.
        ex._handle_relayer_v2_http_failure(400, '{"error":"invalid calldata"}', op_tag, ex._relayer_redemption_cooldown, now_s)
        self.assertAlmostEqual(ex._relayer_redemption_cooldown[op_tag], now_s + 900.0, places=3)

    def test_probe_onchain_ctf_resolution_outcome_distinguishes_auto_redeemed_win_vs_loss(self) -> None:
        from src.polymarket_research import riskless_protocol_v2_expansion as rp2

        ex = PolymarketLiveExecutor(dry_run=True)
        hv = PolymarketLiveHarvester.__new__(PolymarketLiveHarvester)
        hv.executor = ex

        class _Call:
            def __init__(self, val: object) -> None:
                self._val = val

            def call(self) -> object:
                return self._val

        class _Fns:
            def __init__(self, nums: tuple[int, int]) -> None:
                self._nums = nums

            def payoutDenominator(self, _cb: bytes) -> _Call:
                return _Call(1)

            def payoutNumerators(self, _cb: bytes, idx: int) -> _Call:
                return _Call(self._nums[idx])

            def getCollectionId(self, _p: bytes, _cb: bytes, idx_set: int) -> _Call:
                return _Call(bytes([idx_set]) * 32)

            def getPositionId(self, _col: str, col_id: bytes) -> _Call:
                return _Call(111111 if col_id[0] == 1 else 222222)

        class _Ctf:
            def __init__(self, nums: tuple[int, int]) -> None:
                self.functions = _Fns(nums)

        class _Eth:
            def __init__(self, nums: tuple[int, int]) -> None:
                self._nums = nums

            def contract(self, **_kw: object) -> _Ctf:
                return _Ctf(self._nums)

        class _W3:
            def __init__(self, nums: tuple[int, int]) -> None:
                self.eth = _Eth(nums)

        pos = {
            "market_id": "7111695",
            "condition_id": "0x" + "ab" * 32,
            "token_id": "111111",
            "target_token": "UP",
            "umaResolutionStatus": "proposed",
        }
        self.assertEqual(rp2.probe_onchain_ctf_resolution_outcome(hv, pos, w3_override=_W3((1, 0))), ("UP", True))
        self.assertEqual(rp2.probe_onchain_ctf_resolution_outcome(hv, pos, w3_override=_W3((0, 1))), ("DOWN", False))
        pos_disputed = dict(pos, umaResolutionStatus="disputed")
        self.assertIsNone(rp2.probe_onchain_ctf_resolution_outcome(hv, pos_disputed, w3_override=_W3((1, 0))))

    def test_eval_sll_live_book_poll_stale_cdn_001_snaps_to_01_with_non_subcent_ask_lt_1(self) -> None:
        """Stale CDN minimum_tick_size='0.001' on 0.01-grid >=$0.96 book must snap to 0.01 even when is_s2_mkr=False and asks=[0.99]."""
        bk_oc = {"bids": [{"price": "0.005", "size": "50"}], "asks": [{"price": "0.01", "size": "50"}]}
        cand = {"sleeve_source": "BOND1_UMA_RESOLUTION_CARRY", "p_model": 1.0, "min_maker_edge": 0.002}
        exp_ts = time.time() + 3600.0

        bk_wc_outbid = {
            "bids": [{"price": "0.98", "size": "500"}],
            "asks": [{"price": "0.99", "size": "50"}],
            "minimum_tick_size": "0.001",
        }
        act1, px1, _, _ = eval_sll_live_book_poll(
            bk_oc, bk_wc_outbid, cand, 0.97, 0.90, 0.996, 0.025, 0.001, True, False, 0, 350.0, 45.0, exp_ts, None
        )
        self.assertEqual(act1, "OK")
        self.assertIsNone(px1)

        bk_wc_whale = {
            "bids": [{"price": "0.97", "size": "500"}],
            "asks": [{"price": "0.99", "size": "50"}],
            "minimum_tick_size": "0.001",
        }
        cand_whale = {**cand, "_whale_q_since_mono": time.monotonic() - 25.0}
        act2, px2, _, _ = eval_sll_live_book_poll(
            bk_oc, bk_wc_whale, cand_whale, 0.97, 0.90, 0.996, 0.025, 0.001, True, False, 0, 350.0, 45.0, exp_ts, None
        )
        self.assertEqual(act2, "REPEG")
        self.assertAlmostEqual(float(px2 or 0.0), 0.98, places=6)

    def test_scan_weather_markets_paused_wp_case_and_whitespace_normalized(self) -> None:
        """Lowercase/whitespace-padded ' w_prune1_dead_no_bond ' in paused_riskless_sleeves must block W_PRUNE1 watchlist & live maker emission."""
        import datetime as _dt
        import src.polymarket_research.alpha_124_shadow_daemon as a124_mod
        import src.polymarket_research.riskless_protocol_v2_expansion as rp2
        from src.polymarket_research.weather_metar_engine import WeatherBucket, WeatherEventSpec

        daemon = a124_mod.Alpha124ShadowDaemon.__new__(a124_mod.Alpha124ShadowDaemon)
        now_s = time.time()
        obs_dt = _dt.datetime.now(_dt.timezone.utc)
        obs_d = obs_dt.date()
        end_iso = _dt.datetime.fromtimestamp(now_s + 7200.0, tz=_dt.timezone.utc).isoformat()
        b_dead = WeatherBucket(
            market_id="mkt_wp_dead_1",
            condition_id="0x" + "11" * 32,
            label="50-51F",
            question="Will NYC high temp be 50-51F?",
            yes_token="tok_wp_y_1",
            no_token="tok_wp_n_1",
            unit="F",
            low_bound=50.0,
            high_bound=51.0,
            neg_risk=True,
        )
        b_live1 = WeatherBucket(
            market_id="mkt_wp_live_2",
            condition_id="0x" + "22" * 32,
            label="70-71F",
            question="Will NYC high temp be 70-71F?",
            yes_token="tok_wp_y_2",
            no_token="tok_wp_n_2",
            unit="F",
            low_bound=70.0,
            high_bound=71.0,
            neg_risk=True,
        )
        b_live2 = WeatherBucket(
            market_id="mkt_wp_live_3",
            condition_id="0x" + "33" * 32,
            label="72-73F",
            question="Will NYC high temp be 72-73F?",
            yes_token="tok_wp_y_3",
            no_token="tok_wp_n_3",
            unit="F",
            low_bound=72.0,
            high_bound=73.0,
            neg_risk=True,
        )
        sp = WeatherEventSpec(
            event_id="ev_wp_1",
            slug="highest-temperature-in-nyc-test",
            series_slug="highest-temperature-in-nyc",
            title="Highest temperature in NYC?",
            icao="KLGA",
            city="NYC",
            lat=40.77,
            lon=-73.87,
            tz_name="UTC",
            obs_date=obs_d,
            metric="HIGH",
            unit="F",
            fee_type="zero_fees",
            end_date_iso=end_iso,
            buckets=[b_dead, b_live1, b_live2],
        )
        daemon.weather_events = {sp.event_id: sp}
        daemon.single_scan = False
        daemon.metar_cache = {f"{sp.icao}_{sp.obs_date.isoformat()}": (now_s, [SimpleNamespace(utc_dt=obs_dt, temp_c=22.0)])}
        daemon.taf_cache = {f"{sp.icao}_{sp.obs_date.isoformat()}": (now_s, {"HIGH": 23.0})}
        daemon.ensemble_cache = {sp.icao: (now_s, [{"temp_c": 22.0}])}
        daemon._last_w3_slate_chk_ts = {}
        daemon.entered_keys = set()
        daemon.inflight_keys = set()
        daemon.weather_sigma_c = 1.0
        daemon._open_meteo_sem = asyncio.Semaphore(2)
        daemon.by_sleeve = {}
        daemon.negrisk_convert_slates = {}
        daemon._record_market_telemetry = lambda **_kw: None

        async def _fake_fetch_books_batch(_toks: object, timeout: float = 3.0) -> dict:
            return {
                b_dead.yes_token: {"bids": [{"price": "0.01", "size": "100"}], "asks": [{"price": "0.02", "size": "100"}]},
                b_dead.no_token: {"bids": [{"price": "0.98", "size": "100"}], "asks": [{"price": "0.99", "size": "100"}]},
                b_live1.yes_token: {"bids": [{"price": "0.49", "size": "100"}], "asks": [{"price": "0.51", "size": "100"}]},
                b_live1.no_token: {"bids": [{"price": "0.49", "size": "100"}], "asks": [{"price": "0.51", "size": "100"}]},
                b_live2.yes_token: {"bids": [{"price": "0.49", "size": "100"}], "asks": [{"price": "0.51", "size": "100"}]},
                b_live2.no_token: {"bids": [{"price": "0.49", "size": "100"}], "asks": [{"price": "0.51", "size": "100"}]},
            }

        daemon.fetch_books_batch = _fake_fetch_books_batch
        daemon.open_shadow_two_leg_box = lambda *a, **k: asyncio.sleep(0)
        daemon.execute_ctf_overround_mint_sell = lambda *a, **k: asyncio.sleep(0)

        watch_calls: list = []
        mkr_calls: list = []
        daemon.emit_live_single_leg_maker_lock_candidate = lambda **kw: mkr_calls.append(kw) or True

        orig_snap = GLOBAL_GOVERNANCE_MANAGER.snapshot
        try:
            with (
                mock.patch.object(a124_mod, "is_shadow_sleeve_quarantined", side_effect=lambda s: s in {"W2_ENSEMBLE_VALUE", "W2_MAKER_OVERROUND"}),
                mock.patch.object(
                    a124_mod,
                    "compute_weather_probabilities",
                    return_value={
                        "is_solar_lock": False,
                        "locked_bucket_idx": None,
                        "p_locked_bucket": 0.0,
                        "obs_count": 3,
                        "latest_temp_c": 22.0,
                        "running_ext_c": 22.0,
                        "peak_iqr_c": 0.5,
                        "rem_hours_count": 2,
                        "has_corrected_obs": False,
                        "has_oracle_contradiction": False,
                        "has_maintenance_obs": False,
                        "dual_source_wu_metar_verified": True,
                        "probs": [0.0, 0.5, 0.5],
                    },
                ),
                mock.patch.object(rp2, "resolve_weather_effective_end_ts", return_value=now_s + 7200.0),
                mock.patch.object(rp2, "emit_wprune_clinch_watch_if_allowed", side_effect=lambda *a, **k: watch_calls.append((a, k)) or False),
            ):
                # 1. Paused with lowercase & padded whitespace -> 0 watchlist and 0 maker calls
                GLOBAL_GOVERNANCE_MANAGER._snapshot = {
                    **orig_snap,
                    "riskless_boxes": {
                        **(orig_snap.get("riskless_boxes") or {}),
                        "enable_wprune1_weather_maker_live": True,
                        "paused_riskless_sleeves": [" w_prune1_dead_no_bond "],
                    },
                }
                asyncio.run(daemon.scan_weather_markets([]))
                self.assertEqual(len(watch_calls), 0)
                self.assertEqual(len(mkr_calls), 0)

                # 2. Positive control: unpaused -> emits both watchlist and live maker lock
                daemon._last_w3_slate_chk_ts.clear()
                daemon.__dict__.pop("_last_wprune_ws_reg_ts", None)
                GLOBAL_GOVERNANCE_MANAGER._snapshot = {
                    **orig_snap,
                    "riskless_boxes": {
                        **(orig_snap.get("riskless_boxes") or {}),
                        "enable_wprune1_weather_maker_live": True,
                        "paused_riskless_sleeves": [],
                    },
                }
                asyncio.run(daemon.scan_weather_markets([]))
                self.assertGreaterEqual(len(watch_calls), 1)
                self.assertGreaterEqual(len(mkr_calls), 1)
        finally:
            GLOBAL_GOVERNANCE_MANAGER._snapshot = orig_snap

    def test_maybe_execute_graduated_single_leg_maker_lock_dry_run_no_unbound_local(self) -> None:
        """dry_run=True SLL execution must initialize bk_win_f/_deferred_maker_veto/_deferred_maker_cd_s and reach L9511 simulation."""
        import src.polymarket_research.stage_c_zero_loss_velocity as scz

        with tempfile.TemporaryDirectory() as td:
            hv = PolymarketLiveHarvester(dry_run=True)
            hv.state_file = Path(td) / "dry_sll_state.json"
            hv.enforce_paused_riskless_sleeves = False
            hv.live_bankroll = 263.94
            hv.total_account_equity = 263.94
            hv._last_known_collateral = 263.94
            hv.executor.get_market_book = lambda _t: {"bids": [], "asks": []}

            lkg_maps = (
                {"BOND1_UMA_RESOLUTION_CARRY": {"trades": 30, "wins": 30, "live_promoted": True}},
                {},
                None,
            )
            now_s = time.time()
            cand_norm = {
                "box_id": "dry_sll_norm_1",
                "box_type": "SINGLE_LEG_MAKER_LOCK",
                "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                "asset": "POL",
                "leg_a_market_id": "m_dry_norm_1",
                "leg_a_condition_id": "0x" + "1" * 64,
                "leg_a_token_id": "tok_dry_norm_1",
                "leg_a_opp_token_id": "tok_dry_norm_opp_1",
                "leg_a_side": "YES",
                "anchor_bid_px": 0.97,
                "expiry_ts": now_s + 7200.0,
                "p_model": 0.9995,
            }
            cand_zerofee = {
                "box_id": "dry_sll_zf_1",
                "box_type": "SINGLE_LEG_MAKER_LOCK",
                "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                "asset": "POL",
                "leg_a_market_id": "m_dry_zf_1",
                "leg_a_condition_id": "0x" + "2" * 64,
                "leg_a_token_id": "tok_dry_zf_1",
                "leg_a_opp_token_id": "tok_dry_zf_opp_1",
                "leg_a_side": "YES",
                "leg_a_market_fee_rate": 0.0,
                "feesEnabled": False,
                "umaResolutionStatus": "proposed",
                "customLiveness": 3600.0,
                "deterministic_clinch_verified": True,
                "anchor_bid_px": 0.97,
                "expiry_ts": now_s + 1800.0,
                "p_model": 1.0,
            }

            with mock.patch.object(scz, "load_alpha124_graduation_maps_with_lkg_cache", return_value=lkg_maps):
                res_norm = asyncio.run(hv.maybe_execute_graduated_single_leg_maker_lock(cand_norm))
                res_zf = asyncio.run(hv.maybe_execute_graduated_single_leg_maker_lock(cand_zerofee))

            for box_id, res in (("dry_sll_norm_1", res_norm), ("dry_sll_zf_1", res_zf)):
                self.assertTrue(res.get("executed"), f"{box_id} failed: {res}")
                summary = res.get("result") or {}
                self.assertTrue(summary.get("terminal"))
                self.assertAlmostEqual(float(summary.get("avg_price") or 0.0), 0.97, places=4)
                self.assertGreater(float(summary.get("matched") or 0.0), 0.0)
                self.assertEqual(float(summary.get("fee") or 0.0), 0.0)
                self.assertIn(box_id, hv.active_positions)
                self.assertEqual(hv.active_positions[box_id].get("sleeve"), "BOND1_UMA_RESOLUTION_CARRY")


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
