"""
PCL-154 Unit & Regression Tests:
  OPT-022 Gap #2 (`polymarket_live_harvester.py`):
  1. When `PAA_ACCOUNTING_SAFEGUARD_HALT` triggers on a positive cash surplus (`onchain > state`)
     plus `CTF_SHARE_DISCREPANCY:*_vs_onchain=0.00` for an active `POSITION_CONFIRMED` (non-receivable)
     position externally pre-redeemed on-chain:
       - `_refresh_global_halt()` keeps `risk_halt=True` (100% fail-closed) while logging `WARNING`
         (not spurious `CRITICAL` runtime bug alert) once async fast resync is scheduled.
       - `_run_fast_safeguard_redemption_and_collateral()` probes & resolves the pre-redeemed
         `POSITION_CONFIRMED` position via `_apply_market_resolution()`, runs `poll_onchain_redemptions`,
         refreshes collateral, invokes authoritative `PAAAccountant.measure_and_record(live_rpc_check=True)`
         to clear `ACCOUNTING_SAFEGUARD_ACTIVE.json`, and clears `risk_halt` immediately instead of
         waiting up to 60s for the next monitor cron tick.
  2. Fail-closed parity:
       - If `PAAAccountant` finds a persistent discrepancy (safeguard remains on disk / `accounting_ok=False`),
         `_run_fast_safeguard_redemption_and_collateral()` logs `CRITICAL` and preserves `risk_halt=True`.
       - Cash deficits, partial CTF discrepancies, or disputed `D-001` positions NEVER trigger fast resync
         or skip `[CRITICAL]` logging.
  3. Concurrent `_apply_market_resolution()` calls for the same `trade_id` are single-flight guarded.
"""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402, F401

import src.paa_os.accountant as acc_mod  # noqa: E402
import src.polymarket_research.polymarket_live_harvester as harv_mod  # noqa: E402
import src.polymarket_research.riskless_protocol_v2_expansion as rpv2_mod  # noqa: E402
from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester  # noqa: E402


class TestPCL154FastSafeguardHoldingResyncAndClear(unittest.TestCase):
    def _make_harvester(self, tmp_p: Path) -> tuple[PolymarketLiveHarvester, Path, Path]:
        data_dir = tmp_p
        paa_dir = data_dir / "paa"
        paa_dir.mkdir(parents=True, exist_ok=True)
        state_fp = data_dir / "live_harvester_state.json"
        sg_fp = paa_dir / "ACCOUNTING_SAFEGUARD_ACTIVE.json"
        with (
            mock.patch.object(harv_mod, "DATA_DIR", data_dir),
            mock.patch.object(harv_mod, "STATE_FILE", state_fp),
        ):
            h = PolymarketLiveHarvester(dry_run=True)
        h.state_file = state_fp
        h.dry_run = False
        h._startup_reconciled = True
        h.accounting_safeguard_file = sg_fp
        h._last_sg_fast_resync_mono = -999.0
        h._enable_fast_safeguard_accountant_reverify = True
        return h, state_fp, sg_fp

    def test_01_holding_pre_redeemed_safeguard_resolves_and_clears_via_accountant(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            h, state_fp, sg_fp = self._make_harvester(tmp_p)
            tid = "MKR_LOCK1_LIVE_SPORTS_TOTALS_1797126705_55522"
            h.active_positions[tid] = {
                "trade_id": tid,
                "market_id": "7755522",
                "condition_id": "0x" + "ab" * 32,
                "token_id": "99887766",
                "target_token": "NO",
                "status": "POSITION_CONFIRMED",
                "entry_shares": 11.0,
                "remaining_shares": 11.0,
                "notional_usd": 10.989,
                "hold_to_maturity_lock": True,
                "is_single_leg_lock": True,
            }
            sg_fp.write_text(
                json.dumps({
                    "active": True,
                    "discrepancy_usd": 11.0,
                    "anomalies": [
                        "CASH_LEDGER_MISMATCH:onchain=$104.92_vs_state=$93.92(diff=$11.00,grace=$0.00>$1.50)",
                        f"CTF_SHARE_DISCREPANCY:{tid}:ledger=11.00_vs_onchain=0.00",
                    ],
                }),
                encoding="utf-8",
            )

            events: list = []

            def _fake_wal(tok: str):
                events.append(("wal", tok))
                return 0.0, h.ONCHAIN_SOURCE

            def _fake_probe(_harv, pos):
                events.append(("probe", pos["trade_id"]))
                return ("NO", True)

            async def _fake_apply(t_id: str, pos: dict, outcome: str):
                events.append(("apply", t_id, outcome, bool(pos.get("_pre_redeemed_onchain"))))
                pos["status"] = "AWAITING_ONCHAIN_SETTLEMENT"
                pos["exit_order_status"] = "AWAITING_REDEMPTION"
                pos["winning_shares_held"] = 11.0

            def _fake_poll(force: bool = False, *, respect_item_backoff: bool = False) -> int:
                events.append(("poll", force, respect_item_backoff))
                h.active_positions.pop(tid, None)
                h._last_known_collateral = 104.916244
                return 1

            async def _fake_collat() -> None:
                events.append(("collat",))

            class _FakeAccountant:
                def __init__(self, db, budget, data_dir=None, autonomy_cfg=None) -> None:
                    self.data_dir = Path(data_dir)
                    self.safeguard_file = self.data_dir / "paa" / "ACCOUNTING_SAFEGUARD_ACTIVE.json"

                def measure_and_record(self, live_rpc_check: bool = True):
                    events.append(("reverify", live_rpc_check))
                    sg_fp.unlink(missing_ok=True)
                    return {"accounting_ok": True}

            h._wallet_token_balance = _fake_wal  # type: ignore[assignment]
            h._apply_market_resolution = _fake_apply  # type: ignore[assignment]
            h.poll_onchain_redemptions = _fake_poll  # type: ignore[assignment]
            h._async_refresh_collateral = _fake_collat  # type: ignore[assignment]
            h.save_state = lambda: state_fp.write_text("{}", encoding="utf-8")  # type: ignore[assignment]

            async def _run() -> bool:
                with (
                    mock.patch.object(harv_mod, "STATE_FILE", state_fp),
                    mock.patch.object(rpv2_mod, "probe_onchain_ctf_resolution_outcome", side_effect=_fake_probe),
                    mock.patch.object(acc_mod, "PAAAccountant", _FakeAccountant),
                    mock.patch.object(harv_mod.logger, "critical") as crit_log,
                    mock.patch.object(harv_mod.logger, "warning") as warn_log,
                ):
                    halted_now = h._refresh_global_halt()
                    self.assertTrue(halted_now)
                    self.assertEqual(crit_log.call_count, 0)
                    self.assertGreaterEqual(warn_log.call_count, 1)
                    if getattr(h, "_sg_fast_resync_task", None) is not None:
                        await h._sg_fast_resync_task
                    self.assertEqual(crit_log.call_count, 0)
                return h.risk_halt

            final_halt = asyncio.run(_run())
            self.assertFalse(final_halt)
            self.assertFalse(sg_fp.exists())
            self.assertEqual(
                events,
                [
                    ("wal", "99887766"),
                    ("probe", tid),
                    ("apply", tid, "NO", True),
                    ("poll", True, False),
                    ("collat",),
                    ("reverify", True),
                ],
            )

    def test_02_persistent_or_deficit_safeguard_still_logs_critical_and_stays_halted(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            h, state_fp, sg_fp = self._make_harvester(tmp_p)

            # Case A: Cash deficit -> fast resync MUST NOT trigger; logs CRITICAL immediately
            sg_fp.write_text(
                json.dumps({
                    "active": True,
                    "anomalies": ["CASH_LEDGER_MISMATCH:onchain=$80.00_vs_state=$95.00(diff=$15.00,grace=$0.00>$1.50)"],
                }),
                encoding="utf-8",
            )
            async def _run_deficit() -> None:
                with (
                    mock.patch.object(harv_mod, "STATE_FILE", state_fp),
                    mock.patch.object(harv_mod.logger, "critical") as crit_log,
                ):
                    self.assertTrue(h._refresh_global_halt())
                    self.assertEqual(crit_log.call_count, 1)

            asyncio.run(_run_deficit())

            # Case B: Surplus triggered fast resync, but Accountant still rejects -> MUST log CRITICAL & stay halted
            h.risk_halt = False
            h.global_halt_reasons = []
            h._last_sg_fast_resync_mono = -999.0
            sg_fp.write_text(
                json.dumps({
                    "active": True,
                    "anomalies": ["CASH_LEDGER_MISMATCH:onchain=$105.00_vs_state=$95.00(diff=$10.00,grace=$0.00>$1.50)"],
                }),
                encoding="utf-8",
            )

            async def _fake_collat_noop() -> None:
                return None

            class _FailingAccountant:
                def __init__(self, db, budget, data_dir=None, autonomy_cfg=None) -> None:
                    self.data_dir = Path(data_dir)
                    self.safeguard_file = self.data_dir / "paa" / "ACCOUNTING_SAFEGUARD_ACTIVE.json"

                def measure_and_record(self, live_rpc_check: bool = True):
                    return {"accounting_ok": False}

            h._async_refresh_collateral = _fake_collat_noop  # type: ignore[assignment]
            h.save_state = lambda: state_fp.write_text("{}", encoding="utf-8")  # type: ignore[assignment]

            async def _run_persisted() -> None:
                with (
                    mock.patch.object(harv_mod, "STATE_FILE", state_fp),
                    mock.patch.object(acc_mod, "PAAAccountant", _FailingAccountant),
                    mock.patch.object(harv_mod.logger, "critical") as crit_log,
                ):
                    self.assertTrue(h._refresh_global_halt())
                    if getattr(h, "_sg_fast_resync_task", None) is not None:
                        await h._sg_fast_resync_task
                    self.assertEqual(crit_log.call_count, 1)
                    self.assertTrue(h.risk_halt)
                    self.assertTrue(sg_fp.exists())

            asyncio.run(_run_persisted())

    def test_03_apply_market_resolution_is_single_flight_and_skips_disputed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            h, state_fp, sg_fp = self._make_harvester(tmp_p)
            tid = "BOND1_DISPUTED_D001"
            h.active_positions[tid] = {
                "trade_id": tid,
                "market_id": "7770001",
                "token_id": "12345",
                "status": "POSITION_CONFIRMED",
                "umaResolutionStatus": "disputed",
            }
            called = {"wal": 0}
            h._wallet_token_balance = lambda _tok: (called.__setitem__("wal", called["wal"] + 1) or (0.0, h.ONCHAIN_SOURCE))  # type: ignore[assignment]

            async def _run() -> None:
                acted = await h._reconcile_safeguard_pre_redeemed_positions([tid])
                self.assertFalse(acted)
                self.assertEqual(called["wal"], 0)

                inner_state = {"n": 0, "done": False}
                caller_saw_done = []

                async def _slow_inner(t_id: str, pos: dict, outcome: str) -> None:
                    inner_state["n"] += 1
                    await asyncio.sleep(0.03)
                    inner_state["done"] = True

                async def _join_caller() -> None:
                    await h._apply_market_resolution("T_RACE", h.active_positions["T_RACE"], "YES")
                    caller_saw_done.append(bool(inner_state["done"]))

                h._apply_market_resolution_inner = _slow_inner  # type: ignore[assignment]
                h.active_positions["T_RACE"] = {"trade_id": "T_RACE"}
                await asyncio.gather(_join_caller(), _join_caller())
                self.assertEqual(inner_state["n"], 1)
                self.assertEqual(caller_saw_done, [True, True])

                # Non-LIVE auth_mode must still log CRITICAL when reverify is disabled
                h.executor = type("_NonLiveEx", (), {"auth_mode": "PAPER"})()
                h._enable_fast_safeguard_accountant_reverify = False
                h.risk_halt = False
                h.global_halt_reasons = []
                h._last_sg_fast_resync_mono = -999.0
                h._async_refresh_collateral = lambda: asyncio.sleep(0)  # type: ignore[assignment]
                h.save_state = lambda: state_fp.write_text("{}", encoding="utf-8")  # type: ignore[assignment]
                sg_fp.write_text(
                    json.dumps({
                        "active": True,
                        "anomalies": ["CASH_LEDGER_MISMATCH:onchain=$105.00_vs_state=$95.00(diff=$10.00,grace=$0.00>$1.50)"],
                    }),
                    encoding="utf-8",
                )
                with (
                    mock.patch.object(harv_mod, "STATE_FILE", state_fp),
                    mock.patch.object(harv_mod.logger, "critical") as crit_log,
                ):
                    self.assertTrue(h._refresh_global_halt())
                    if getattr(h, "_sg_fast_resync_task", None) is not None:
                        await h._sg_fast_resync_task
                    self.assertEqual(crit_log.call_count, 1)

            asyncio.run(_run())


if __name__ == "__main__":
    unittest.main()
