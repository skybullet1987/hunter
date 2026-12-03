"""PCL-047 Track B unit tests: Core swapless kraken-finland RAM hardening (S0, A2, A3, A4, A5, B2, Advisory D).

Verifies zero-coverage-loss RAM optimizations:
  - S0: Pure-Python stdlib deribit_svi_surface (ZERO numpy/scipy imports in fresh subprocess)
    with SVI fit and Breeden-Litzenberger digital probability parity within 1e-4.
  - A2: get_cached_negrisk_fee_bips uses precomputed 0x2582cb5e with ZERO web3/pydantic imports.
  - A3/A5: Alpha-124 incremental ledger offset/inode hydration, inode-change cold replay,
    cache caps (_market_order_version_by_id <= 2048, _rest_books_cache write cap 1280 / keep 1024),
    and execution_control_plane_status.json lightweight equity polling.
  - B2: Full-throttle resolve_live_portfolio_state drops closed_positions list while preserving
    summarized pure-riskless live metrics, Stage 10 still exports clob_rewards_market_index.json
    for LP_2B, and systemd malloc thresholds are lowered cleanly.
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

import inspect
import json
import math
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from src.paa_os.permissions import PermissionGate
from src.polymarket_research import alpha_124_shadow_daemon as a124
from src.polymarket_research import deribit_svi_surface as svi_mod
from src.polymarket_research import full_throttle_pipeline as ftp
from src.polymarket_research import riskless_protocol_v2_expansion as rp2
from scripts import run_dominus_full_throttle as run_ft

REPO_ROOT = Path(__file__).resolve().parents[1]


class TestPCL047RamHardening(unittest.TestCase):
    def test_01_svi_pure_python_zero_numpy_scipy_and_analytical_parity(self) -> None:
        # 1) Fresh subprocess proves zero numpy/scipy import across all S0 target modules
        code = (
            "import sys; "
            "from src.polymarket_research import deribit_svi_surface, macro_counting_ctf_engine, "
            "r3_pure_r0_models, full_throttle_pipeline; "
            "assert 'numpy' not in sys.modules, 'numpy loaded!'; "
            "assert 'scipy' not in sys.modules, 'scipy loaded!'; "
            "print('ZERO_NUMPY_SCIPY_OK')"
        )
        proc = subprocess.run(
            [sys.executable, "-c", code],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, f"Subprocess failed: {proc.stderr}\n{proc.stdout}")
        self.assertIn("ZERO_NUMPY_SCIPY_OK", proc.stdout)

        # 2) Analytical Black-Scholes CDF parity & SVI fit accuracy within 1e-4
        for z in (-3.0, -1.5, -0.5, 0.0, 0.5, 1.5, 3.0):
            expected = 0.5 * (1.0 + math.erf(z / math.sqrt(2.0)))
            self.assertAlmostEqual(svi_mod._norm_cdf(z), expected, delta=1e-12)

        t_y = 5.0 / 365.25
        fwd = 85000.0
        true_svi = svi_mod.SVIParams(
            a=0.0022, b=0.0085, rho=-0.25, m=0.01, sigma=0.08,
            t_years=t_y, forward_price=fwd, calibrated_at=time.time(),
        )
        ks = [-0.18, -0.12, -0.08, -0.04, -0.01, 0.0, 0.02, 0.05, 0.09, 0.14, 0.20]
        ivs = [true_svi.implied_vol(k) for k in ks]
        fitted = svi_mod.fit_svi_slice(ks, ivs, t_y, fwd)
        self.assertGreater(fitted.a, 0.0)
        self.assertGreater(fitted.b, 0.0)
        self.assertTrue(-0.90 <= fitted.rho <= 0.90)
        self.assertTrue(-0.35 <= fitted.m <= 0.35)
        self.assertTrue(0.020 <= fitted.sigma <= 0.50)
        for k in ks:
            self.assertLess(abs(fitted.implied_vol(k) - true_svi.implied_vol(k)), 1e-4)
            strike = fwd * math.exp(k)
            p_fit = svi_mod.compute_breeden_litzenberger_digital(fwd, strike, t_y, fitted)
            p_true = svi_mod.compute_breeden_litzenberger_digital(fwd, strike, t_y, true_svi)
            self.assertLess(abs(p_fit - p_true), 1e-4)

        # GLOBAL_SVI_ENGINE API intact
        self.assertIsInstance(svi_mod.GLOBAL_SVI_ENGINE, svi_mod.DeribitSVISurfaceEngine)

    def test_02_negrisk_fee_bips_precomputed_selector_zero_web3_pydantic(self) -> None:
        code = (
            "import json, sys, urllib.request\n"
            "from unittest.mock import patch\n"
            "from src.polymarket_research import riskless_protocol_v2_expansion as rp2\n"
            "rp2._NEGRISK_FEE_BIPS_CACHE.clear()\n"
            "captured = []\n"
            "class _Resp:\n"
            "    def read(self):\n"
            "        return json.dumps({'result': '0x000000000000000000000000000000000000000000000000000000000000001e'}).encode()\n"
            "    def __enter__(self): return self\n"
            "    def __exit__(self, *a): return False\n"
            "def _fake_open(req, timeout=2.5):\n"
            "    captured.append(json.loads(req.data.decode()))\n"
            "    return _Resp()\n"
            "with patch.object(urllib.request, 'urlopen', side_effect=_fake_open):\n"
            "    bips = rp2.get_cached_negrisk_fee_bips('0x' + 'ab'*32, rpc_url='https://rpc.test')\n"
            "assert bips == 30, f'expected 30 got {bips}'\n"
            "assert captured[0]['params'][0]['data'].startswith('0x2582cb5e'), captured\n"
            "assert 'web3' not in sys.modules, 'web3 loaded!'\n"
            "assert 'pydantic' not in sys.modules, 'pydantic loaded!'\n"
            "print('ZERO_WEB3_PYDANTIC_OK')\n"
        )
        proc = subprocess.run(
            [sys.executable, "-c", code],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, f"Subprocess failed: {proc.stderr}\n{proc.stdout}")
        self.assertIn("ZERO_WEB3_PYDANTIC_OK", proc.stdout)

    def test_03_alpha124_incremental_ledger_hydration_inode_fallback_and_cache_caps(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            st_p = td_p / "alpha124_shadow_state.json"
            led_p = td_p / "alpha124_shadow_ledger.jsonl"
            opps_p = td_p / "alpha124_opps.json"
            mir_p = td_p / "mirror.json"

            now = time.time()
            # Write 2 initial closed positions into ledger
            lines_1 = [
                json.dumps({
                    "event": "SHADOW_CLOSE",
                    "position_id": f"pos_{i}",
                    "dedupe_key": f"dk_{i}",
                    "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                    "asset_or_city": "BTC",
                    "entry_ts": now - 1000.0 + i,
                    "closed_ts": now - 500.0 + i,
                    "won": True,
                    "tier_fills": {"T100": {"net_pnl_usd": 0.1}, "T1000": {"net_pnl_usd": 1.0}, "T5000": {"net_pnl_usd": 5.0}},
                })
                for i in range(2)
            ]
            led_p.write_text("\n".join(lines_1) + "\n", encoding="utf-8")

            with (
                patch.object(a124, "STATE_FILE", st_p),
                patch.object(a124, "LEDGER_FILE", led_p),
                patch.object(a124, "OPPS_FILE", opps_p),
                patch.object(a124, "LIVE_ALPHA124_STATE_MIRROR_FILE", mir_p),
            ):
                d1 = a124.Alpha124ShadowDaemon(single_scan=True)
                self.assertEqual(len(d1.closed_positions), 2)
                self.assertTrue(d1._ledger_hydrated_clean)
                self.assertEqual(d1._ledger_hydrated_offset, led_p.stat().st_size)
                d1.write_state_files([])

                # Append 1 new tail line to the SAME inode
                tail_line = json.dumps({
                    "event": "SHADOW_CLOSE",
                    "position_id": "pos_2",
                    "dedupe_key": "dk_2",
                    "sleeve": "BOND1_UMA_RESOLUTION_CARRY",
                    "asset_or_city": "BTC",
                    "entry_ts": now - 900.0,
                    "closed_ts": now - 400.0,
                    "won": True,
                    "tier_fills": {"T100": {"net_pnl_usd": 0.1}, "T1000": {"net_pnl_usd": 1.0}, "T5000": {"net_pnl_usd": 5.0}},
                }) + "\n"
                prev_off = led_p.stat().st_size
                with open(led_p, "a", encoding="utf-8") as fa:
                    fa.write(tail_line)

                # Restart on same inode -> MUST seek(prev_off) and parse ONLY new tail!
                seek_calls: list[int] = []
                real_open = open

                def _tracking_open(file, mode="r", *args, **kwargs):
                    fh = real_open(file, mode, *args, **kwargs)
                    if Path(file) == led_p and "b" in mode:
                        orig_seek = fh.seek

                        def _wrap_seek(pos, *sa, **skw):
                            seek_calls.append(int(pos))
                            return orig_seek(pos, *sa, **skw)

                        fh.seek = _wrap_seek  # type: ignore[method-assign]
                    return fh

                with patch("builtins.open", side_effect=_tracking_open):
                    d2 = a124.Alpha124ShadowDaemon(single_scan=True)
                self.assertIn(prev_off, seek_calls, f"Expected seek({prev_off}) on incremental hydration, got {seek_calls}")
                self.assertEqual(len(d2.closed_positions), 3)

                # Truncation / inode-mismatch fallback -> falls back cleanly to cold replay (no seek)
                st_doc = json.loads(st_p.read_text(encoding="utf-8"))
                st_doc["ledger_hydrated_inode"] = int(st_doc["ledger_hydrated_inode"]) + 999999
                st_doc["recent_closed_positions"] = []
                st_p.write_text(json.dumps(st_doc), encoding="utf-8")
                seek_calls.clear()
                with patch("builtins.open", side_effect=_tracking_open):
                    d3 = a124.Alpha124ShadowDaemon(single_scan=True)
                self.assertEqual(seek_calls, [], "Inode mismatch must trigger cold replay without seek")
                self.assertEqual(len(d3.closed_positions), 3)

        # Cache caps & test_v109 >= 900 retention & test_v9 active_count() > 1 guard
        d_cap = a124.Alpha124ShadowDaemon(single_scan=True)
        d_cap.single_scan = False
        d_cap.riskless_bridge_only = True
        now_f = time.time()
        d_cap._market_order_version_by_id = {f"m_{i}": 3 for i in range(2500)}
        d_cap._uma_poly_reject_ids = {f"r_{i}": now_f - 10.0 for i in range(50)}
        d_cap._sp4_confirm_tracker = {f"s_{i}": (now_f - 700.0, 1) for i in range(20)}
        d_cap._rest_books_cache = {f"tok_{i}": (now_f - 5.0, {"bids": [], "asks": []}) for i in range(900)}
        d_cap._evict_stale_caches(now_ts=now_f)
        self.assertLessEqual(len(d_cap._market_order_version_by_id), 2048)
        self.assertEqual(len(d_cap._uma_poly_reject_ids), 0)
        self.assertEqual(len(d_cap._sp4_confirm_tracker), 0)
        self.assertEqual(len(d_cap._rest_books_cache), 900)
        # Verify write cap lowered to 1280/1024 in fetch_books_batch & fetch_json
        fb_src = inspect.getsource(a124.Alpha124ShadowDaemon.fetch_books_batch)
        self.assertIn("_rb_cap_b = 1280 if _bridge_trim else 384", fb_src)
        self.assertIn("_rb_keep_b = 1024 if _bridge_trim else 320", fb_src)

        # Verify active_count() > 1 malloc_trim guard intact
        stop_evt = threading.Event()
        worker = threading.Thread(target=lambda: stop_evt.wait(5.0), daemon=True)
        worker.start()
        try:
            self.assertGreater(threading.active_count(), 1)
            self.assertFalse(d_cap._release_unused_heap_memory())
        finally:
            stop_evt.set()
            worker.join(timeout=2.0)

    def test_04_full_throttle_portfolio_slim_rewards_index_preserved_and_systemd_malloc(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            st_p = td_p / "live_harvester_state.json"
            st_p.write_text(
                json.dumps({
                    "live_bankroll": 180.50,
                    "total_account_equity": 212.00,
                    "active_positions": {"p1": {"market_id": "m1", "remaining_cost_basis": 31.50}},
                    "closed_positions": [
                        {
                            "strategy_id": "BOND1_UMA_RESOLUTION_CARRY",
                            "shares": 10.0,
                            "net_pnl_usd": 0.25,
                            "fees_paid_usd": 0.0,
                        }
                        for _ in range(50)
                    ],
                }),
                encoding="utf-8",
            )
            p_state, eff_nav = run_ft.resolve_live_portfolio_state(st_p)
            self.assertIsNotNone(p_state)
            self.assertAlmostEqual(eff_nav, 212.00, places=4)
            self.assertNotIn("closed_positions", p_state, "Slim portfolio_state must drop closed_positions list")
            self.assertIn("active_positions", p_state)
            self.assertIn("closed_positions_summary", p_state)
            self.assertEqual(p_state["closed_positions_summary"]["cumulative_pure_riskless_live_wins"], 50)

            # Verify export_clob_rewards_market_index is still wired in Stage 10 for LP_2B
            rc_src = inspect.getsource(ftp.FullThrottlePipeline.run_cycle)
            self.assertIn("export_clob_rewards_market_index(", rc_src)
            self.assertIn("clob_rewards_market_index.json", rc_src)

            # Verify Stage 10 gamma threadpools capped at <= 2
            supp_src = inspect.getsource(ftp._fetch_supplementary_top_lp2a_reward_markets)
            self.assertIn("max_workers=min(2, _liq_pages_n)", supp_src)
            self.assertIn("max_workers=min(2, len(cid_chunks))", supp_src)

        # Verify systemd malloc thresholds updated cleanly
        a124_svc = (REPO_ROOT / "systemd" / "polymarket-alpha124-shadow.service").read_text(encoding="utf-8")
        self.assertIn("Environment=MALLOC_MMAP_THRESHOLD_=16384", a124_svc)
        self.assertIn("Environment=MALLOC_TRIM_THRESHOLD_=32768", a124_svc)
        ft_svc = (REPO_ROOT / "systemd" / "polymarket-full-throttle-sweep.service").read_text(encoding="utf-8")
        self.assertIn('Environment="MALLOC_MMAP_THRESHOLD_=16384"', ft_svc)
        bb_svc = (REPO_ROOT / "systemd" / "polymarket-barbell-shadow-arena.service").read_text(encoding="utf-8")
        self.assertIn("Environment=MALLOC_MMAP_THRESHOLD_=32768", bb_svc)
        self.assertIn("Environment=MALLOC_TRIM_THRESHOLD_=32768", bb_svc)

        ok, viols = PermissionGate().inspect_candidate_diff([
            "src/polymarket_research/deribit_svi_surface.py",
            "src/polymarket_research/macro_counting_ctf_engine.py",
            "src/polymarket_research/r3_pure_r0_models.py",
            "src/polymarket_research/full_throttle_pipeline.py",
            "scripts/run_dominus_full_throttle.py",
            "systemd/polymarket-alpha124-shadow.service",
            "systemd/polymarket-full-throttle-sweep.service",
            "systemd/polymarket-barbell-shadow-arena.service",
        ], "")
        self.assertTrue(ok, f"Unexpected PermissionGate violations: {viols}")


if __name__ == "__main__":
    unittest.main()
