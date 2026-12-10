#!/usr/bin/env python3
"""
Unit & adversarial tests for `PCL-098` (`PLUMBING_0_PARAM` — Harvester 1 Hz I/O Cache,
4 Hz Flash-Overround Short-Circuit, SLL Pre-Post Near-Expiry/TTL Guard, & Barbell Live Oracle Freshness):
  1. `(path, mtime_ns, size, ino)` bounded memoization (`<= 16` entries, `D-010`) + `orjson` fast-path
     for `_read_recent_signals`, `_load_barbell_live_fair_probs_catalog`, and `_load_closed_archive_tail_cached`
     (live `now_ts` TTL/staleness filtering, caller mutation isolation, corrupt-line tolerance, instant invalidation).
  2. `_evaluate_track_fast_fail_auto_pause` archive cache hit (`1` read across repeated ticks/signals).
  3. `_launch_v8_ws_flash_overround_bg` skips `asyncio.create_task` + `to_thread` when disabled/paused,
     while preserving instance-monkeypatched unit tests.
  4. SLL pre-post `PRE_EXPIRY_CANCEL_WINDOW_VETO` & `SLL_TTL_EXHAUSTED_PREPOST_VETO` block doomed 0ms
     CLOB POST+DELETE churn (`MKR_LOCK1 < $0.990` in `[45s, 60s]`, `SP2` `<= 60s`, exhausted repost)
     and release `_prepost_*` reservation maps cleanly.
  5. `BarbellShadowArena` mid-cycle `_persist_live_fair_probs` flush ahead of slow `T6*–T9*`/`R0_*`
     shadow tracks, polite `>= 75s` `_kalshi_t5b_cache` refresh in `run_live_fast_refresh` w/ backoff
     & `BarbellStopRequested` propagation, and `--full-cycle-interval-sec 300` in systemd unit.
  6. `DEPLOY_MANIFEST`, `LOCAL_DEPLOYED_MODELS_QA_GATE`, pure LF (`0` CRLF), byte-identical ledger mirror,
     and `PermissionGate.inspect_candidate_diff == (True, [])`.
"""

from __future__ import annotations

import asyncio
from collections import OrderedDict
import json
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import tests  # noqa: F401,E402

from scripts import barbell_shadow_arena as bsa  # noqa: E402
from scripts import deploy_polymarket_live as deploy_mod  # noqa: E402
from src.paa_os.permissions import PermissionGate  # noqa: E402
from src.polymarket_research import graduated_tournament_live_executor as gtle  # noqa: E402
from src.polymarket_research import polymarket_live_harvester as plh  # noqa: E402


class TestPCL098HarvesterIoCacheFreshnessAndSllPrepost(unittest.TestCase):
    def setUp(self) -> None:
        with gtle._IO_CACHE_LOCK:
            gtle._SIGNAL_FILE_TAIL_CACHE.clear()
            gtle._FAIR_PROBS_FILE_CACHE.clear()
            gtle._CLOSED_ARCHIVE_TAIL_CACHE.clear()

    def test_01_graduated_io_caches_hit_invalidate_isolate_and_bound(self) -> None:
        now_f = 1_800_000_000.0
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            # 1a. _read_recent_signals: 1 read across repeated calls, live TTL expiry, mutation isolation, invalidation
            sig_p = td / "live_graduated_signals.jsonl"
            sig_p.write_text(
                "\n".join([
                    "{corrupt json line",
                    json.dumps({"signal_id": "s1", "market_id": "101", "emitted_ts": now_f - 10.0, "ttl_sec": 60.0}),
                    json.dumps({"signal_id": "s2", "market_id": "102", "emitted_ts": now_f - 50.0, "ttl_sec": 60.0}),
                ]) + "\n",
                encoding="utf-8",
            )
            orig_rb = Path.read_bytes
            reads: list[str] = []

            def _counting_rb(self_p: Path) -> bytes:
                reads.append(self_p.name)
                return orig_rb(self_p)

            with mock.patch.object(Path, "read_bytes", _counting_rb):
                r1 = gtle._read_recent_signals(sig_p, now_ts=now_f, max_age_sec=90.0)
                self.assertEqual([x["signal_id"] for x in r1], ["s1", "s2"])
                # Caller mutation must NOT pollute cached copy
                r1[0]["market_id"] = "MUTATED"
                r2 = gtle._read_recent_signals(sig_p, now_ts=now_f, max_age_sec=90.0)
                self.assertEqual(r2[0]["market_id"], "101")
                # Live TTL expiry must still filter cached rows as `now_ts` advances
                r3 = gtle._read_recent_signals(sig_p, now_ts=now_f + 20.0, max_age_sec=90.0)
                self.assertEqual([x["signal_id"] for x in r3], ["s1"])
                self.assertEqual(reads.count("live_graduated_signals.jsonl"), 1)

                # Overwriting with new size + bumped mtime invalidates cache immediately
                sig_p.write_text(
                    json.dumps({"signal_id": "s3", "market_id": "103", "emitted_ts": now_f, "ttl_sec": 60.0, "extra": "x"}) + "\n",
                    encoding="utf-8",
                )
                os.utime(sig_p, ns=(int((now_f + 5) * 1e9), int((now_f + 5) * 1e9)))
                r4 = gtle._read_recent_signals(sig_p, now_ts=now_f, max_age_sec=90.0)
                self.assertEqual([x["signal_id"] for x in r4], ["s3"])
                self.assertEqual(reads.count("live_graduated_signals.jsonl"), 2)

            # 1b. _load_barbell_live_fair_probs_catalog: cached reads + live staleness filter
            fp_p = td / "barbell_live_fair_probs.json"
            fp_p.write_text(
                json.dumps({
                    "updated_ts": now_f,
                    "markets": {
                        "M1": {"p_yes": 0.62, "ts": now_f - 10.0, "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE"},
                        "M2": {"p_yes": 0.44, "ts": now_f - 280.0, "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW"},
                    },
                }),
                encoding="utf-8",
            )
            reads.clear()
            with mock.patch.object(Path, "read_bytes", _counting_rb):
                c1 = gtle._load_barbell_live_fair_probs_catalog(now_f, primary_path=fp_p, max_age_sec=300.0)
                self.assertEqual(set(c1["primary"].keys()), {"M1", "M2"})
                c2 = gtle._load_barbell_live_fair_probs_catalog(now_f + 30.0, primary_path=fp_p, max_age_sec=300.0)
                self.assertEqual(set(c2["primary"].keys()), {"M1"})
                self.assertEqual(reads.count("barbell_live_fair_probs.json"), 1)

            # 1c. _load_closed_archive_tail_cached: corrupt-line tolerant + bounded <= 16 entries (D-010)
            arch_p = td / "closed_positions_archive.jsonl"
            arch_p.write_text(
                "\n".join([
                    json.dumps({"trade_id": "t1", "net_pnl_usd": -2.0}),
                    "not-json",
                    json.dumps({"trade_id": "t2", "net_pnl_usd": 1.5}),
                ]) + "\n",
                encoding="utf-8",
            )
            reads.clear()
            with mock.patch.object(Path, "read_bytes", _counting_rb):
                a1 = gtle._load_closed_archive_tail_cached(arch_p, limit=500)
                a2 = gtle._load_closed_archive_tail_cached(arch_p, limit=500)
                self.assertEqual([r["trade_id"] for r in a1], ["t1", "t2"])
                self.assertIs(a1, a2)
                self.assertEqual(reads.count("closed_positions_archive.jsonl"), 1)

            c_test: OrderedDict[str, int] = OrderedDict()
            for i in range(gtle._IO_CACHE_MAX_ENTRIES + 10):
                gtle._bounded_cache_put(c_test, f"k{i}", i)
            self.assertEqual(len(c_test), gtle._IO_CACHE_MAX_ENTRIES)
            self.assertNotIn("k0", c_test)

    def test_02_fast_fail_auto_pause_reuses_cached_archive_and_invalidates_on_append(self) -> None:
        now_f = 1_800_000_000.0
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            st_p = td / "live_harvester_state.json"
            arch_p = td / "closed_positions_archive.jsonl"
            arch_p.write_text(
                json.dumps({
                    "trade_id": "A1", "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                    "sleeve": "BARBELL_T4C_DERIBIT_SKEW", "status": "SETTLED",
                    "entry_ts": now_f - 200.0, "exit_ts": now_f - 100.0, "net_pnl_usd": -4.0, "won": False,
                }) + "\n",
                encoding="utf-8",
            )
            hv = types.SimpleNamespace(state_path=st_p, closed_positions=[], dry_run=False)
            orig_rb = Path.read_bytes
            cnt = 0

            def _count(self_p: Path) -> bytes:
                nonlocal cnt
                if self_p.name == "closed_positions_archive.jsonl":
                    cnt += 1
                return orig_rb(self_p)

            with mock.patch.object(Path, "read_bytes", _count):
                for _ in range(10):
                    self.assertIsNone(
                        gtle._evaluate_track_fast_fail_auto_pause(
                            hv, "T4C_MIDRANGE_DERIBIT_IV_SKEW", "BARBELL_T4C_DERIBIT_SKEW", {}, now_ts=now_f
                        )
                    )
                self.assertEqual(cnt, 1)

                # Appending a loss pushes cumulative drawdown to -$11 <= -$10 and must invalidate immediately
                with arch_p.open("a", encoding="utf-8") as fh:
                    fh.write(json.dumps({
                        "trade_id": "A2", "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                        "sleeve": "BARBELL_T4C_DERIBIT_SKEW", "status": "SETTLED",
                        "entry_ts": now_f - 80.0, "exit_ts": now_f - 10.0, "net_pnl_usd": -7.0, "won": False,
                    }) + "\n")
                res = gtle._evaluate_track_fast_fail_auto_pause(
                    hv, "T4C_MIDRANGE_DERIBIT_IV_SKEW", "BARBELL_T4C_DERIBIT_SKEW", {}, now_ts=now_f
                )
                self.assertIsNotNone(res)
                self.assertIn("TRACK_FAST_FAIL_DRAWDOWN", str(res.get("reason") or ""))
                self.assertEqual(cnt, 2)

    def test_03_flash_overround_bg_short_circuits_when_disabled_or_paused(self) -> None:
        hv = object.__new__(plh.PolymarketLiveHarvester)
        hv._v8_ws_ovr_inflight = False
        hv._c1_pair_by_tok = {"1234567890123456": {"tok_a": "1234567890123456", "tok_b": "1234567890123457"}}
        hv._riskless_boxes_cfg = {"enable_v8_ws_flash_split_overround": False, "paused_riskless_sleeves": []}

        # Disabled -> returns False without requiring running loop or creating a task
        with mock.patch("asyncio.create_task") as m_ct:
            self.assertFalse(hv._launch_v8_ws_flash_overround_bg(1000.0))
            m_ct.assert_not_called()
            self.assertFalse(hv._v8_ws_ovr_inflight)

        # Enabled but paused sleeve -> still returns False without creating a task
        hv._riskless_boxes_cfg = {
            "enable_v8_ws_flash_split_overround": True,
            "paused_riskless_sleeves": ["CTF_OVERROUND_MINT_SELL"],
        }
        with mock.patch("asyncio.create_task") as m_ct:
            self.assertFalse(hv._launch_v8_ws_flash_overround_bg(1001.0))
            m_ct.assert_not_called()

        # Instance-monkeypatched `_scan_v8_ws_flash_overround` still executes (preserves legacy unit tests)
        hv._riskless_boxes_cfg = {"enable_v8_ws_flash_split_overround": False, "paused_riskless_sleeves": []}
        seen: list[float] = []
        hv._scan_v8_ws_flash_overround = lambda ts: (seen.append(ts) or 0)

        async def _run() -> None:
            self.assertTrue(hv._launch_v8_ws_flash_overround_bg(1002.0))
            for _ in range(25):
                if not hv._v8_ws_ovr_inflight:
                    break
                await asyncio.sleep(0.01)

        asyncio.run(_run())
        self.assertEqual(seen, [1002.0])
        self.assertFalse(hv._v8_ws_ovr_inflight)

    def test_04_sll_prepost_guard_blocks_near_expiry_and_exhausted_ttl(self) -> None:
        src_txt = (REPO_ROOT / "src" / "polymarket_research" / "polymarket_live_harvester.py").read_text(encoding="utf-8")
        self.assertIn("PRE_EXPIRY_CANCEL_WINDOW_VETO", src_txt)
        self.assertIn("SLL_TTL_EXHAUSTED_PREPOST_VETO", src_txt)

        from src.polymarket_research.riskless_protocol_v2_expansion import compute_sll_maker_keep_and_renew

        now_f = 1_800_000_000.0
        # 1. MKR_LOCK1 < $0.990 inside [45s, 60s] dead zone -> cancel_near_exp = True (caught pre-post!)
        _, _, near_low = compute_sll_maker_keep_and_renew(
            "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
            uws_ok=True, exp_ts=now_f + 50.0, now_ts=now_f, created_mono=100.0, posted_px=0.985,
        )
        self.assertTrue(near_low)

        # 2. MKR_LOCK1 >= $0.990 at 50s -> pre-expiry exempt (allowed!)
        keep_hi, _, near_hi = compute_sll_maker_keep_and_renew(
            "MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER",
            uws_ok=True, exp_ts=now_f + 50.0, now_ts=now_f, created_mono=100.0, posted_px=0.992,
        )
        self.assertFalse(near_hi)
        self.assertGreaterEqual(keep_hi, 2.0)

        # 3. SP2_NBA_ENDGAME_LOCK drifting <= 60s -> cancel_near_exp = True (caught pre-post!)
        _, _, near_sp2 = compute_sll_maker_keep_and_renew(
            "SP2_NBA_ENDGAME_LOCK",
            uws_ok=True, exp_ts=now_f + 55.0, now_ts=now_f, created_mono=100.0, posted_px=0.982,
        )
        self.assertTrue(near_sp2)

        # 4. SP2_NBA_ENDGAME_LOCK with 120s left -> allowed
        keep_sp2_ok, _, near_sp2_ok = compute_sll_maker_keep_and_renew(
            "SP2_NBA_ENDGAME_LOCK",
            uws_ok=True, exp_ts=now_f + 120.0, now_ts=now_f, created_mono=100.0, posted_px=0.982,
        )
        self.assertFalse(near_sp2_ok)
        self.assertGreaterEqual(keep_sp2_ok, 2.0)

        # 5. Repost whose first_post_elapsed_s exhausted 7200s lifetime -> keep < 2.0s (caught pre-post!)
        keep_exh, _, _ = compute_sll_maker_keep_and_renew(
            "SP2_NBA_ENDGAME_LOCK",
            uws_ok=True, exp_ts=now_f + 3600.0, now_ts=now_f, created_mono=100.0, posted_px=0.982,
            first_post_elapsed_s=7199.5,
        )
        self.assertLess(keep_exh, 2.0)

    def test_05_barbell_mid_cycle_flush_t5b_fast_refresh_and_unit_flag(self) -> None:
        # 5a. Mid-cycle _persist_live_fair_probs occurs right after T5J and before T6A
        bsa_txt = (REPO_ROOT / "scripts" / "barbell_shadow_arena.py").read_text(encoding="utf-8")
        idx_t5j = bsa_txt.index("self._eval_t5j_behavioral_maker(ev, books=books, now_ts=now_ts)")
        idx_t6a = bsa_txt.index("self._eval_t6a_soccer_trees(soccer_paired_events=soccer_paired_events")
        mid_slice = bsa_txt[idx_t5j:idx_t6a]
        self.assertIn("self._persist_live_fair_probs(now_ts)", mid_slice)

        # 5b. run_live_fast_refresh refreshes _kalshi_t5b_cache when >= 75s stale (with T5B unpaused), skips when fresh, backs off on error
        with tempfile.TemporaryDirectory() as tmp:
            arena = bsa.BarbellShadowArena(out_dir=Path(tmp), paused_tracks=bsa.PAUSED_LIVE_SHADOW_TRACKS - {"T5B_KALSHI_MACRO_AND_MAKER_ORACLE"})
            now_f = 1_800_000_000.0
            arena._deribit_cache = (now_f, {"BTC": {"spot": 100000.0, "options": []}})
            arena._kalshi_cache = (now_f, {"sports": [{"ticker": "K1"}]})
            arena._kalshi_t5b_cache = (now_f - 80.0, {"macro": [{"ticker": "OLD"}]})
            arena._last_live_refresh_ctx = {
                "saved_ts": now_f, "live_tokens": ["T1"], "crypto_pool": [], "crypto_barrier_markets": [],
                "equity_pool": [], "metar_pool": [], "esports_events": [], "ufc_events": [],
                "tennis_events": [], "macro_events": [], "sport_evs": [], "prop_markets": [], "t5j_events": [],
            }
            fake_new = {"macro": [{"ticker": "FRESH"}], "ext_sports": [], "ext_spreads": [], "ext_totals": [], "props": []}
            with (
                mock.patch("time.time", return_value=now_f),
                mock.patch.object(bsa, "fetch_kalshi_t5b_macro_and_ext_sports", return_value=fake_new) as m_t5b,
                mock.patch.object(bsa, "fetch_clob_books_batch", return_value={}),
            ):
                arena.run_live_fast_refresh()
                m_t5b.assert_called_once()
                self.assertEqual(arena._kalshi_t5b_cache[1]["macro"][0]["ticker"], "FRESH")
                self.assertEqual(arena._kalshi_t5b_cache[0], now_f)

            # Still fresh (< 75s) -> skipped
            with (
                mock.patch("time.time", return_value=now_f + 45.0),
                mock.patch.object(bsa, "fetch_kalshi_t5b_macro_and_ext_sports") as m_t5b_skip,
                mock.patch.object(bsa, "fetch_clob_books_batch", return_value={}),
            ):
                arena.run_live_fast_refresh()
                m_t5b_skip.assert_not_called()

            # Error when stale -> retains LKG cache with polite 30s backoff (`now - 45.0`)
            t_err = now_f + 85.0
            with (
                mock.patch("time.time", return_value=t_err),
                mock.patch.object(bsa, "fetch_kalshi_t5b_macro_and_ext_sports", side_effect=RuntimeError("HTTP 429")),
                mock.patch.object(bsa, "fetch_clob_books_batch", return_value={}),
            ):
                arena.run_live_fast_refresh()
                self.assertEqual(arena._kalshi_t5b_cache[0], t_err - 45.0)
                self.assertEqual(arena._kalshi_t5b_cache[1]["macro"][0]["ticker"], "FRESH")

            # BarbellStopRequested propagates cleanly (returns stopped=True)
            t_stop = now_f + 200.0
            with (
                mock.patch("time.time", return_value=t_stop),
                mock.patch.object(bsa, "fetch_kalshi_t5b_macro_and_ext_sports", side_effect=bsa.BarbellStopRequested()),
                mock.patch.object(bsa, "fetch_clob_books_batch", return_value={}),
            ):
                res_stop = arena.run_live_fast_refresh()
                self.assertTrue(res_stop.get("stopped"))

        # 5c. Systemd unit keeps --interval-sec 45, swapless fence, and adds --full-cycle-interval-sec 300
        svc_txt = (REPO_ROOT / "systemd" / "polymarket-barbell-shadow-arena.service").read_text(encoding="utf-8")
        self.assertIn("--interval-sec 45", svc_txt)
        self.assertIn("--full-cycle-interval-sec 300", svc_txt)
        self.assertIn("CPUQuota=38%", svc_txt)
        self.assertIn("MemorySwapMax=0", svc_txt)

    def test_06_manifest_lf_ledger_parity_and_permission_gate(self) -> None:
        rel_test = "tests/test_pcl098_harvester_io_cache_freshness_and_sll_prepost.py"
        self.assertIn(rel_test, deploy_mod.DEPLOY_MANIFEST)
        self.assertIn(rel_test, deploy_mod.LOCAL_DEPLOYED_MODELS_QA_GATE)

        touched = [
            "src/polymarket_research/graduated_tournament_live_executor.py",
            "src/polymarket_research/polymarket_live_harvester.py",
            "scripts/barbell_shadow_arena.py",
            "systemd/polymarket-barbell-shadow-arena.service",
            "scripts/deploy_polymarket_live.py",
            rel_test,
            "POLICY_CHANGE_LEDGER.md",
            "ops/autonomy/POLICY_CHANGE_LEDGER.md",
        ]
        paa_cfg = json.loads((REPO_ROOT / "config" / "paa_autonomy_config.json").read_text(encoding="utf-8"))
        ok, violations = PermissionGate(paa_cfg).inspect_candidate_diff(touched, "")
        self.assertTrue(ok, f"PermissionGate rejected: {violations}")

        for rel in touched:
            raw = (REPO_ROOT / rel).read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF detected in {rel}")

        self.assertEqual(
            (REPO_ROOT / "POLICY_CHANGE_LEDGER.md").read_bytes(),
            (REPO_ROOT / "ops" / "autonomy" / "POLICY_CHANGE_LEDGER.md").read_bytes(),
        )
        cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        self.assertTrue(bool((cfg.get("directional") or {}).get("riskless_only_mode")))


if __name__ == "__main__":
    unittest.main()
