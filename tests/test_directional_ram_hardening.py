"""Service C (RT-10 Isolated Directional Alpha Shadow) RAM Hardening Unit Tests.

Verifies C1-C4 + critical `budget_ok` resume fix:
  - C1: Sequential 1-tag-at-a-time Gamma discovery (`max_in_flight == 1`), immediate
        slimming (zero retained multi-KB descriptions), and chunked `keep_urls` (4-6).
  - C2: `systemd/polymarket-directional-alpha-shadow.service` malloc thresholds while
        preserving `MALLOC_ARENA_MAX=2`, `MemoryHigh=200M`, `MemoryMax=256M`, `0` CRLF.
  - C3: Single persistent reused `aiohttp.ClientSession` (`TCPConnector(limit=8, ttl_dns_cache=300)`)
        across discovery, CLOB bootstrap, and L2 book cycles, cleanly closed on shutdown.
  - C4: Tightened `LiveSignalConfig` (`max_markets=max(120, args.max_markets+32)`,
        `max_events_tracked=128`), `bootstrapped_mids` pruning, `_history_by_market` cap +
        refresh eviction, SQLite `PRAGMA cache_size=-2048`, and fresh per-session
        `session_peak_rss_mib` so `memory_fence["budget_ok"]` is not poisoned by pre-fix
        historical `peak_rss_mib=87.29` on `resume_existing=True`.
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

import asyncio
import json
from pathlib import Path
import sqlite3
import tempfile
import types
import unittest
from typing import Any, Dict, List, Optional
from unittest import mock

from src.directional_alpha import live_shadow_signals as lss_mod
from src.directional_alpha import shadow_runner as sr_mod
from src.directional_alpha.execution_microstructure import resolve_fee_schedule
from src.directional_alpha.live_shadow_signals import LiveDirectionalSignalSuite, LiveSignalConfig
from src.directional_alpha.shadow_runner import ForwardShadowRunner, ShadowConfig
from src.paa_os.permissions import PermissionGate
from scripts.directional_alpha.run_directional_shadow_daemon import (
    build_live_signal_config,
    parse_args,
    prune_bootstrapped_mids,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


def _make_fake_aiohttp(
    get_handler: Any,
    post_handler: Optional[Any] = None,
) -> types.SimpleNamespace:
    """Constructs a lightweight fake `aiohttp` module that tracks connector/session creation and concurrency."""
    connectors: List[Any] = []
    sessions: List[Any] = []

    class _FakeResp:
        def __init__(self, status: int, body_obj: Any) -> None:
            self.status = status
            self._raw = json.dumps(body_obj).encode("utf-8")

        async def read(self) -> bytes:
            return self._raw

        async def __aenter__(self) -> "_FakeResp":
            return self

        async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> bool:
            return False

    class _FakeReqCtx:
        def __init__(self, coro: Any) -> None:
            self._coro = coro
            self._resp: Optional[_FakeResp] = None

        async def __aenter__(self) -> _FakeResp:
            self._resp = await self._coro
            return self._resp

        async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> bool:
            return False

    class _FakeConnector:
        def __init__(self, **kwargs: Any) -> None:
            self.kwargs = dict(kwargs)
            self.closed = False
            connectors.append(self)

    class _FakeClientTimeout:
        def __init__(self, total: float = 10.0) -> None:
            self.total = total

    class _FakeClientSession:
        def __init__(self, *, connector: Any = None, headers: Any = None, trust_env: bool = True) -> None:
            self.connector = connector
            self.headers = dict(headers or {})
            self.trust_env = trust_env
            self.closed = False
            self.get_urls: List[str] = []
            self.post_calls: List[Any] = []
            sessions.append(self)

        def get(self, url: str, timeout: Any = None) -> _FakeReqCtx:
            self.get_urls.append(url)

            async def _run() -> _FakeResp:
                res = get_handler(url)
                if asyncio.iscoroutine(res):
                    res = await res
                return _FakeResp(200, res)

            return _FakeReqCtx(_run())

        def post(self, url: str, json: Any = None, timeout: Any = None) -> _FakeReqCtx:
            self.post_calls.append((url, json))

            async def _run() -> _FakeResp:
                if post_handler is None:
                    return _FakeResp(200, [])
                res = post_handler(url, json)
                if asyncio.iscoroutine(res):
                    res = await res
                return _FakeResp(200, res)

            return _FakeReqCtx(_run())

        async def close(self) -> None:
            self.closed = True
            if self.connector is not None:
                self.connector.closed = True

        async def __aenter__(self) -> "_FakeClientSession":
            return self

        async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> bool:
            await self.close()
            return False

    return types.SimpleNamespace(
        TCPConnector=_FakeConnector,
        ClientSession=_FakeClientSession,
        ClientTimeout=_FakeClientTimeout,
        connectors=connectors,
        sessions=sessions,
    )


class TestDirectionalRamHardening(unittest.TestCase):
    def test_c1_sequential_tag_discovery_slimming_and_chunked_keep_urls(self) -> None:
        tag_in_flight = 0
        max_tag_in_flight = 0
        keep_in_flight = 0
        max_keep_in_flight = 0
        keep_batch_sizes: List[int] = []
        tags_seen_urls: List[str] = []

        huge_desc = "X" * 8192

        async def _fake_get(url: str) -> Any:
            nonlocal tag_in_flight, max_tag_in_flight, keep_in_flight, max_keep_in_flight
            if "/events?" in url:
                tag_in_flight += 1
                max_tag_in_flight = max(max_tag_in_flight, tag_in_flight)
                tags_seen_urls.append(url)
                # Yield control so any concurrent asyncio.gather would overlap here!
                await asyncio.sleep(0.01)
                tag_name = url.split("tag_slug=")[1].split("&")[0]
                tag_in_flight -= 1
                return [
                    {
                        "id": f"ev_{tag_name}_{i}",
                        "title": f"{tag_name} event {i}",
                        "description": huge_desc,
                        "markets": [
                            {
                                "id": f"{tag_name}_m{i}",
                                "conditionId": f"0xcond_{tag_name}_{i}",
                                "active": True,
                                "closed": False,
                                "question": f"Will {tag_name} outcome {i} happen?",
                                "slug": f"{tag_name}-outcome-{i}",
                                "description": huge_desc,
                                "clobTokenIds": json.dumps([f"tok_y_{tag_name}_{i}", f"tok_n_{tag_name}_{i}"]),
                                "volumeNum": 25000.0 + i * 100.0,
                                "liquidityNum": 5000.0 + i * 50.0,
                                "volume24hr": 3000.0 + i * 25.0,
                            }
                        ],
                    }
                    for i in range(4)
                ]
            if "/markets/" in url:
                keep_in_flight += 1
                max_keep_in_flight = max(max_keep_in_flight, keep_in_flight)
                await asyncio.sleep(0.01)
                mid_k = url.rsplit("/", 1)[-1]
                keep_in_flight -= 1
                return {
                    "id": mid_k,
                    "conditionId": f"0xkeep_{mid_k}",
                    "question": f"Kept position {mid_k}?",
                    "slug": f"kept-{mid_k}",
                    "description": huge_desc,
                    "clobTokenIds": json.dumps([f"ky_{mid_k}", f"kn_{mid_k}"]),
                    "volumeNum": 15000.0,
                    "liquidityNum": 2000.0,
                    "volume24hr": 500.0,
                    "umaResolutionStatus": "open",
                    "closed": False,
                }
            return []

        fake_aio = _make_fake_aiohttp(_fake_get)

        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / "c1_test.sqlite3"
            runner = ForwardShadowRunner(
                config=ShadowConfig(db_path=db_path, max_tracked_markets=32),
                strategies=[],
            )
            # Seed 12 OPEN positions to exercise keep_urls chunking (expect chunks of 5, 5, 2)
            for idx in range(12):
                runner._conn.execute(
                    """
                    INSERT INTO shadow_positions (
                        position_id, shadow_order_id, run_id, strategy_id, market_id, condition_id,
                        event_id, category, token_id, side_label, opened_at_utc, opened_epoch,
                        shares, entry_vwap_px, entry_cost_with_fees_usd, exit_policy,
                        target_exit_px, stop_exit_px, max_hold_sec, latest_executable_bid_px,
                        latest_mid_px, unrealized_mtb_pnl_usd, status
                    ) VALUES (?, ?, ?, 'TEST_SLV', ?, '0xc', 'EV_K', 'politics', ?, 'YES',
                              '2026-12-02T00:00:00Z', 1795000000.0, 10.0, 0.5, 5.0,
                              'HOLD_TO_SETTLEMENT', 0.9, 0.1, 3600.0, 0.49, 0.5, -0.1, 'OPEN')
                    """,
                    (f"POS_K_{idx:02d}", f"ORD_K_{idx:02d}", runner.run_id, f"KEEP_{idx:02d}", f"ky_KEEP_{idx:02d}"),
                )
            runner._conn.commit()

            orig_many = ForwardShadowRunner._http_get_many_json

            async def _spy_many(self_r: ForwardShadowRunner, urls: Any) -> List[Any]:
                keep_batch_sizes.append(len(urls))
                return await orig_many(self_r, urls)

            async def _run() -> List[Dict[str, Any]]:
                try:
                    return await runner.discover_live_watchlist(limit=32)
                finally:
                    await runner.aclose_http_session()

            try:
                with (
                    mock.patch.object(sr_mod, "_aiohttp", fake_aio),
                    mock.patch.object(ForwardShadowRunner, "_http_get_many_json", _spy_many),
                ):
                    wl = asyncio.run(_run())
            finally:
                runner.close()

        # C1 assertions:
        self.assertEqual(len(tags_seen_urls), 8)
        self.assertEqual(max_tag_in_flight, 1, f"Gamma tag discovery must be strictly sequential, saw {max_tag_in_flight}")
        self.assertEqual(keep_batch_sizes, [5, 5, 2], f"keep_urls must be chunked in 4-6 batches, got {keep_batch_sizes}")
        self.assertLessEqual(max_keep_in_flight, 5)
        self.assertEqual(len(wl), 32)
        # All 8 tags represented after the 12 kept positions (20 remaining slots across 8 tags)
        source_tags = {m.get("source_tag") for m in wl if m.get("source_tag")}
        self.assertEqual(len(source_tags), 8)
        # Multi-KB description never retained in slimmed watchlist dicts
        for item in wl:
            self.assertNotIn("description", item)

    def test_c2_systemd_unit_malloc_tuning_and_red_team_invariants(self) -> None:
        unit_path = REPO_ROOT / "systemd" / "polymarket-directional-alpha-shadow.service"
        raw = unit_path.read_bytes()
        self.assertNotIn(b"\r\n", raw, "systemd unit must have 0 CRLF bytes")
        txt = raw.decode("utf-8")
        self.assertNotIn("EnvironmentFile", txt)
        for directive in (
            "Environment=PAA_SIGNING_DISABLED=1",
            "Environment=MALLOC_ARENA_MAX=2",
            "Environment=MALLOC_MMAP_THRESHOLD_=32768",
            "Environment=MALLOC_TRIM_THRESHOLD_=32768",
            "MemoryHigh=200M",
            "MemoryMax=256M",
            "MemorySwapMax=0",
        ):
            self.assertIn(directive, txt)

    def test_c3_persistent_aiohttp_session_reused_and_closed_cleanly(self) -> None:
        async def _fake_get(url: str) -> Any:
            if "/events?" in url:
                tag = url.split("tag_slug=")[1].split("&")[0]
                return [
                    {
                        "id": f"ev_{tag}",
                        "title": f"{tag} ev",
                        "markets": [
                            {
                                "id": f"{tag}_m0",
                                "conditionId": f"0x{tag}",
                                "active": True,
                                "closed": False,
                                "question": f"Will {tag} happen?",
                                "slug": f"{tag}-slug",
                                "clobTokenIds": json.dumps([f"tok_y_{tag}", f"tok_n_{tag}"]),
                                "volumeNum": 50000.0,
                                "liquidityNum": 8000.0,
                                "volume24hr": 4000.0,
                            }
                        ],
                    }
                ]
            if "/prices-history?" in url:
                return {
                    "history": [
                        {"t": 1794990000, "p": 0.45},
                        {"t": 1794993600, "p": 0.46},
                    ]
                }
            return []

        async def _fake_post(_url: str, body: Any) -> Any:
            return [
                {
                    "asset_id": str(row["token_id"]),
                    "bids": [{"price": "0.49", "size": "200"}],
                    "asks": [{"price": "0.51", "size": "200"}],
                    "tick_size": "0.01",
                }
                for row in (body or [])
            ]

        fake_aio = _make_fake_aiohttp(_fake_get, _fake_post)

        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / "c3_test.sqlite3"
            runner = ForwardShadowRunner(
                config=ShadowConfig(db_path=db_path, max_tracked_markets=50),
                strategies=[],
            )
            suite = LiveDirectionalSignalSuite(LiveSignalConfig(max_markets=128, max_events_tracked=128))

            async def _run_shared_session_lifecycle() -> None:
                wl = await runner.discover_live_watchlist(limit=50)
                shared_sess = await runner.get_http_session()
                boot = await suite.bootstrap_from_clob_prices_history(
                    wl,
                    now_epoch=1795000000.0,
                    session=shared_sess,
                )
                self.assertEqual(boot["seeded_markets"], len(wl))
                # Expand to 50 synthetic markets -> 2 POST /books batches x 3 cycles = 6 POST calls
                many_wl = [
                    {"market_id": f"M_{i}", "yes_token_id": f"tok_m_{i}"}
                    for i in range(50)
                ]
                for _ in range(3):
                    books, _rtt = await runner.fetch_live_books_for_watchlist(many_wl)
                    self.assertEqual(len(books), 50)
                await suite.aclose_http_session()
                await runner.aclose_http_session()

            try:
                with (
                    mock.patch.object(sr_mod, "_aiohttp", fake_aio),
                    mock.patch.object(lss_mod, "_aiohttp", fake_aio),
                ):
                    asyncio.run(_run_shared_session_lifecycle())
            finally:
                runner.close()

        # Exactly ONE ClientSession & ONE TCPConnector(limit=8, ttl_dns_cache=300) across the entire lifecycle!
        self.assertEqual(len(fake_aio.sessions), 1)
        self.assertEqual(len(fake_aio.connectors), 1)
        self.assertEqual(fake_aio.connectors[0].kwargs, {"limit": 8, "ttl_dns_cache": 300})
        self.assertFalse(fake_aio.sessions[0].trust_env)
        self.assertTrue(fake_aio.sessions[0].closed)
        self.assertEqual(len(fake_aio.sessions[0].post_calls), 6)
        self.assertGreaterEqual(len(fake_aio.sessions[0].get_urls), 16)  # 8 tags + 8 prices-history

        # Standalone LiveDirectionalSignalSuite also reuses a single persistent session across calls
        fake_aio_suite = _make_fake_aiohttp(_fake_get)
        suite2 = LiveDirectionalSignalSuite(LiveSignalConfig(max_markets=120, max_events_tracked=128))
        wl_small = [{"market_id": "S_1", "yes_token_id": "tok_s1"}]

        async def _run_suite_standalone() -> None:
            await suite2.bootstrap_from_clob_prices_history(wl_small, now_epoch=1795000000.0)
            await suite2.bootstrap_from_clob_prices_history(wl_small, now_epoch=1795000060.0)
            await suite2.aclose_http_session()

        with mock.patch.object(lss_mod, "_aiohttp", fake_aio_suite):
            asyncio.run(_run_suite_standalone())

        self.assertEqual(len(fake_aio_suite.sessions), 1)
        self.assertEqual(fake_aio_suite.connectors[0].kwargs, {"limit": 8, "ttl_dns_cache": 300})
        self.assertTrue(fake_aio_suite.sessions[0].closed)

    def test_c4_sqlite_cache_tight_signal_config_history_cap_and_bootstrapped_mids_pruning(self) -> None:
        # 1. Tightened LiveSignalConfig helper
        cfg_96 = build_live_signal_config(parse_args(["--max-markets", "96"]))
        self.assertEqual(cfg_96.max_markets, 128)
        self.assertEqual(cfg_96.max_events_tracked, 128)

        cfg_60 = build_live_signal_config(parse_args(["--max-markets", "60"]))
        self.assertEqual(cfg_60.max_markets, 120)
        self.assertEqual(cfg_60.max_events_tracked, 128)

        # 2. bootstrapped_mids pruning keeps active watchlist + ring keys and drops stale IDs
        boot_set = {"M_ACTIVE", "M_IN_RING", "M_STALE_1", "M_STALE_2"}
        prune_bootstrapped_mids(
            boot_set,
            watchlist=[{"market_id": "M_ACTIVE"}],
            ring_keys={"M_IN_RING"},
        )
        self.assertEqual(boot_set, {"M_ACTIVE", "M_IN_RING"})

        # 3. PRAGMA cache_size == -2048, _history_by_market cap == max(128, max_tracked_markets + 32),
        #    and non-watchlist eviction on discover_live_watchlist refresh
        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / "c4_cap.sqlite3"
            runner = ForwardShadowRunner(
                config=ShadowConfig(db_path=db_path, max_tracked_markets=96),
                strategies=[],
            )
            try:
                cache_sz = int(runner._conn.execute("PRAGMA cache_size;").fetchone()[0])
                self.assertEqual(cache_sz, -2048)

                sched = resolve_fee_schedule({"feesEnabled": False})
                book = {
                    "bids": [{"price": 0.49, "size": 200.0}],
                    "asks": [{"price": 0.51, "size": 200.0}],
                    "tick_size": 0.01,
                }
                # Rotate 220 distinct markets across 3 cycles -> cap must hold at 128!
                for batch in range(3):
                    wl = [
                        {
                            "market_id": f"ROT_{batch}_{i}",
                            "condition_id": f"0xr_{batch}_{i}",
                            "event_id": f"EV_{batch}_{i}",
                            "category": "geopolitics",
                            "yes_token_id": f"ty_{batch}_{i}",
                            "no_token_id": f"tn_{batch}_{i}",
                            "fee_schedule": sched,
                            "tick_size": 0.01,
                            "liquidity_usd": 20000.0,
                            "uma_resolution_status": "open",
                            "closed": False,
                        }
                        for i in range(80)
                    ]
                    bks = {m["market_id"]: book for m in wl}
                    runner.step_cycle(batch, wl, bks, http_rtt_ms=42.0, now_epoch=1795000000.0 + batch * 60.0)
                    self.assertLessEqual(len(runner._history_by_market), 128)

                # On refresh, non-watchlist markets are evicted immediately from _history_by_market
                runner._history_by_market["STALE_OLD_MKT"] = [{"cycle_idx": 0, "mid_px": 0.5}]

                async def _fake_refresh_get(url: str) -> Any:
                    tag = url.split("tag_slug=")[1].split("&")[0]
                    if tag != "politics":
                        return []
                    return [
                        {
                            "id": "ev_fresh",
                            "title": "Fresh Event",
                            "markets": [
                                {
                                    "id": "ROT_2_0",
                                    "conditionId": "0xr_2_0",
                                    "active": True,
                                    "closed": False,
                                    "question": "Fresh active market?",
                                    "slug": "fresh-active",
                                    "clobTokenIds": json.dumps(["ty_2_0", "tn_2_0"]),
                                    "volumeNum": 50000.0,
                                    "liquidityNum": 9000.0,
                                    "volume24hr": 4000.0,
                                }
                            ],
                        }
                    ]

                fake_aio = _make_fake_aiohttp(_fake_refresh_get)

                async def _do_refresh() -> List[Dict[str, Any]]:
                    try:
                        return await runner.discover_live_watchlist(limit=96)
                    finally:
                        await runner.aclose_http_session()

                with mock.patch.object(sr_mod, "_aiohttp", fake_aio):
                    wl_refreshed = asyncio.run(_do_refresh())

                self.assertEqual([m["market_id"] for m in wl_refreshed], ["ROT_2_0"])
                self.assertEqual(set(runner._history_by_market.keys()), {"ROT_2_0"})
            finally:
                runner.close()

    def test_c4_critical_budget_ok_resets_session_peak_on_resume(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            db_path = Path(td) / "resume_budget.sqlite3"
            # Seed a pre-fix historical run in SQLite with peak_rss_mib = 87.29 (> 75.0 budget)
            conn = sqlite3.connect(str(db_path))
            conn.executescript(sr_mod.SCHEMA_SQL)
            conn.execute(
                """
                INSERT INTO shadow_runs (
                    run_id, started_at_utc, completed_at_utc, cycles_completed,
                    starting_virtual_bankroll_usd, peak_rss_mib, isolation_verified, config_json
                ) VALUES ('DAEMON_FINLAND_DIRECTIONAL_V1', '2026-11-20T00:00:00Z', NULL, 19588, 500.0, 87.29, 1, '{}')
                """
            )
            conn.commit()
            conn.close()

            rss_reading = {"val": 55.0}

            def _fake_rss() -> float:
                return rss_reading["val"]

            with mock.patch.object(sr_mod, "measure_process_rss_mib", side_effect=_fake_rss):
                runner = ForwardShadowRunner(
                    config=ShadowConfig(
                        db_path=db_path,
                        max_rss_mib_budget=75.0,
                        resume_existing=True,
                        persistent_run_id="DAEMON_FINLAND_DIRECTIONAL_V1",
                    ),
                    strategies=[],
                )
                try:
                    self.assertEqual(runner.run_id, "DAEMON_FINLAND_DIRECTIONAL_V1")
                    self.assertEqual(runner.cycles_completed_offset, 19588)
                    self.assertAlmostEqual(runner.historical_peak_rss_mib, 87.29, places=2)
                    self.assertAlmostEqual(runner.session_peak_rss_mib, 55.0, places=2)

                    summary = runner.step_cycle(19588, [], {}, http_rtt_ms=45.0, now_epoch=1795000000.0)
                    status = runner.build_daemon_status_payload(summary)
                    report = runner.generate_run_report([summary])

                    self.assertAlmostEqual(summary["session_peak_rss_mib"], 55.0, places=2)
                    self.assertAlmostEqual(summary["historical_peak_rss_mib"], 87.29, places=2)
                    self.assertAlmostEqual(status["memory_fence"]["session_peak_rss_mib"], 55.0, places=2)
                    self.assertAlmostEqual(status["memory_fence"]["peak_rss_mib"], 55.0, places=2)
                    self.assertAlmostEqual(status["memory_fence"]["historical_peak_rss_mib"], 87.29, places=2)
                    self.assertTrue(status["memory_fence"]["budget_ok"])
                    self.assertTrue(report["swapless_ram_budget_ok"])

                    # Verify budget_ok turns False if the CURRENT session actually breaches 75.0 MiB
                    rss_reading["val"] = 78.5
                    summary2 = runner.step_cycle(19589, [], {}, http_rtt_ms=45.0, now_epoch=1795000060.0)
                    status2 = runner.build_daemon_status_payload(summary2)
                    self.assertAlmostEqual(status2["memory_fence"]["session_peak_rss_mib"], 78.5, places=2)
                    self.assertAlmostEqual(status2["memory_fence"]["historical_peak_rss_mib"], 87.29, places=2)
                    self.assertFalse(status2["memory_fence"]["budget_ok"])
                finally:
                    runner.close(mark_completed=False)

            # Verify historical lifetime peak in SQLite was preserved (never erased)
            conn2 = sqlite3.connect(str(db_path))
            try:
                db_peak = float(
                    conn2.execute(
                        "SELECT peak_rss_mib FROM shadow_runs WHERE run_id = 'DAEMON_FINLAND_DIRECTIONAL_V1'"
                    ).fetchone()[0]
                )
                self.assertAlmostEqual(db_peak, 87.29, places=2)
            finally:
                conn2.close()

    def test_zero_trust_permission_gate_and_lf_only_on_service_c_files(self) -> None:
        owned_rel = [
            "src/directional_alpha/shadow_runner.py",
            "src/directional_alpha/live_shadow_signals.py",
            "scripts/directional_alpha/run_directional_shadow_daemon.py",
            "systemd/polymarket-directional-alpha-shadow.service",
            "tests/test_directional_ram_hardening.py",
        ]
        chunks: List[str] = []
        for rel in owned_rel:
            p = REPO_ROOT / rel
            self.assertTrue(p.exists(), f"Missing owned file: {rel}")
            raw = p.read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF detected in {rel}")
            added = "\n".join("+" + ln for ln in raw.decode("utf-8").splitlines())
            chunks.append(f"diff --git a/{rel} b/{rel}\n+++ b/{rel}\n{added}\n")

        ok, violations = PermissionGate().inspect_candidate_diff(owned_rel, "\n".join(chunks))
        self.assertTrue(ok, f"PermissionGate rejected Service C files: {violations}")
        self.assertEqual(violations, [])


if __name__ == "__main__":
    unittest.main()
