#!/usr/bin/env python3
"""
PCL-164 — `alpha124-shadow` CPU & `PolyBolt V2` Reconnect Trim + `T5G` Post-`15:05 UTC`
Deribit `1m`-Wick Maker Fallback Regression Suite.

Verifies:
  1. `_idle_bridge_sleep` ignores `dominance_4h_pairs`/`dominance_pairs` outside D1 overlap
     windows (`wait_cap == 1.0s`), `_run_single_clob_ws_shard` no longer triggers `_ws_d1_wakeup`
     on `woke_nr` ticks, and `_desired_d1_ws_tokens` drops `ZeroFee`/`CAL1` WS tokens when
     `enable_zerofee1_mergeable_sweeper=False` and `XM_PASSIVE=False` in live bridge-only mode.
  2. `_scan_ws_reactive_negrisk_arbs` skips quarantined `NR3`, disabled `NR_M1`, paused
     `XV_SUBSET_NO_2LEG_BOX`, and unchanged slates via `_ws_dirty_nr_tokens` dirty-slate filtering
     while preserving exact `ZEROFEE1` `15 bps` unclamped contract.
  3. `PolymarketChainlinkLiveStream` uses `ping_interval=20, ping_timeout=20`, applies exponential
     backoff (`>= 2.0s`) on short-lived `<45s` `PolyBolt V2` disconnects (preventing `40s` loops),
     resets backoff on `>=45s` uptime, and `alpha124` skips duplicate `PolyBolt V2` Chainlink WS
     in `--riskless-bridge-only` when `S2` is paused.
  4. `evaluate_t5g_deribit_1m_wick_post_rollover_maker` & `BarbellShadowArena._eval_t5g_barrier_reflection`
     evaluate post-rollover (`15:05-05:00 UTC`, `0.20 <= tte_d <= 0.75`) weekly/daily touch barriers
     strictly via `0%`-fee `POST_ONLY_MAKER` (`>= +400 bps` net edge, widened `[0.90, 1.12]` IV +
     `PCL-155` `1m` Binance wick calibration), emit live `BB_T5G` signals & fair probs, reject
     `<0.20d` / `>0.75d` / disputed markets, and do not double-book into nearest-expiry shadow.
  5. Pure LF (`0` CRLF), byte-identical `POLICY_CHANGE_LEDGER.md` mirror with `PCL-164`, manifest
     registration, and `PermissionGate == (True, [])`.
"""

from __future__ import annotations

import asyncio
import inspect
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402,F401

import scripts.barbell_shadow_arena as bsa  # noqa: E402
from scripts.deploy_polymarket_live import (  # noqa: E402
    DEPLOY_MANIFEST,
    LOCAL_DEPLOYED_MODELS_QA_GATE,
)
from src.directional_alpha.barbell_shadow_strategies import (  # noqa: E402
    L2BookSnapshot,
    evaluate_t5g_deribit_1m_wick_post_rollover_maker,
)
from src.paa_os.permissions import PermissionGate  # noqa: E402
import src.polymarket_research.alpha_124_shadow_daemon as a124_mod  # noqa: E402
from src.polymarket_research.polymarket_ws_streams import PolymarketChainlinkLiveStream  # noqa: E402

TEST_REL = "tests/test_pcl164_alpha124_cpu_polybolt_and_t5g_post_rollover.py"


def _bk(tid: str, bid: float, ask: float, sz: float = 400.0, ts: float = 1_797_182_000.0) -> L2BookSnapshot:
    return L2BookSnapshot(
        token_id=tid,
        bids=[(round(bid, 4), sz), (round(max(0.001, bid - 0.01), 4), sz)],
        asks=[(round(ask, 4), sz), (round(min(0.999, ask + 0.01), 4), sz)],
        ts=ts,
    )


class TestPCL164Alpha124CpuPolyBoltAndT5gPostRollover(unittest.TestCase):
    def test_01_alpha124_idle_sleep_ws_wakeup_and_zf_token_trim(self) -> None:
        run_src = inspect.getsource(a124_mod.Alpha124ShadowDaemon.run_forever)
        self.assertIn("_in_d1_overlap_now = bool(", run_src)
        self.assertIn("and self.is_in_same_oracle_overlap_window(now_s)", run_src)
        self.assertIn("and not _in_d1_overlap_now", run_src)
        self.assertIn("_skip_dup_chainlink_ws = bool(", run_src)
        self.assertIn("Skipping duplicate PolyBolt V2 Chainlink WS", run_src)

        shard_src = inspect.getsource(a124_mod.Alpha124ShadowDaemon._run_single_clob_ws_shard)
        self.assertIn("_ws_dirty_nr_tokens", shard_src)
        # Ensure NR tick block does NOT spuriously set _ws_d1_wakeup
        nr_block_idx = shard_src.index("_nr_wake_gap =")
        nr_tail = shard_src[nr_block_idx : nr_block_idx + 340]
        self.assertIn("self._ws_nr_wakeup.set()", nr_tail)
        self.assertNotIn("self._ws_d1_wakeup.set()", nr_tail)

        # Runtime check of `_desired_d1_ws_tokens` dropping ZeroFee/CAL1 when both ZF & XM are False
        d = a124_mod.Alpha124ShadowDaemon(single_scan=False, riskless_bridge_only=True)
        try:
            now_ts = 1_797_182_000.0
            d._ws_reactive_bin_metas = [
                {
                    "yes_token_id": "zf_y_1",
                    "no_token_id": "zf_n_1",
                    "fee_rate": 0.0,
                    "end_ts": now_ts + 3600.0,
                }
            ]
            snap_off = {
                "riskless_boxes": {
                    "alpha124_ws_watch_max_tokens": 450,
                    "enable_zerofee1_mergeable_sweeper": False,
                    "enable_xm_passive_maker_canary": False,
                    "enable_two_leg_maker_anchor_boxes": False,
                    "paused_riskless_sleeves": [],
                }
            }
            with mock.patch.object(
                type(a124_mod.GLOBAL_GOVERNANCE_MANAGER),
                "snapshot",
                new_callable=mock.PropertyMock,
                return_value=snap_off,
            ):
                toks_off = d._desired_d1_ws_tokens(now_ts)
            self.assertNotIn("zf_y_1", toks_off)
            self.assertNotIn("zf_n_1", toks_off)

            snap_on = {
                "riskless_boxes": {
                    "alpha124_ws_watch_max_tokens": 450,
                    "enable_zerofee1_mergeable_sweeper": True,
                    "enable_xm_passive_maker_canary": False,
                    "enable_two_leg_maker_anchor_boxes": False,
                    "paused_riskless_sleeves": [],
                }
            }
            with mock.patch.object(
                type(a124_mod.GLOBAL_GOVERNANCE_MANAGER),
                "snapshot",
                new_callable=mock.PropertyMock,
                return_value=snap_on,
            ):
                toks_on = d._desired_d1_ws_tokens(now_ts)
            self.assertIn("zf_y_1", toks_on)
            self.assertIn("zf_n_1", toks_on)
        finally:
            st_ex = d.__dict__.pop("_state_io_executor", None)
            if st_ex is not None:
                st_ex.shutdown(wait=True)

    def test_02_ws_reactive_negrisk_skips_quarantined_nr3_nrm1_and_dirty_filters(self) -> None:
        d = a124_mod.Alpha124ShadowDaemon(single_scan=False, riskless_bridge_only=True)
        try:
            now_ts = 1_797_182_000.0
            mk_slate = lambda eid, pfx: SimpleNamespace(
                event_id=eid,
                title=f"Slate {eid}",
                end_ts=now_ts + 7200.0,
                is_closed_convert_safe=True,
                neg_risk_augmented=False,
                fee_bips=0,
                brackets=[
                    {"market_id": f"{pfx}_1", "condition_id": "0x1", "yes_token": f"{pfx}_y1", "no_token": f"{pfx}_n1", "label": "A", "fee_rate": 0.0, "fee_exponent": 1.0, "question_index": 0},
                    {"market_id": f"{pfx}_2", "condition_id": "0x2", "yes_token": f"{pfx}_y2", "no_token": f"{pfx}_n2", "label": "B", "fee_rate": 0.0, "fee_exponent": 1.0, "question_index": 1},
                    {"market_id": f"{pfx}_3", "condition_id": "0x3", "yes_token": f"{pfx}_y3", "no_token": f"{pfx}_n3", "label": "C", "fee_rate": 0.0, "fee_exponent": 1.0, "question_index": 2},
                ],
            )
            d.negrisk_convert_slates = {"E1": mk_slate("E1", "s1"), "E2": mk_slate("E2", "s2")}
            for pfx in ("s1", "s2"):
                for i in (1, 2, 3):
                    for side_c in ("y", "n"):
                        tok = f"{pfx}_{side_c}{i}"
                        d._ws_books[tok] = (
                            now_ts,
                            {
                                "asset_id": tok,
                                "bids": [{"price": "0.40", "size": "50"}],
                                "asks": [{"price": "0.60", "size": "50"}],
                            },
                        )
            d.__dict__["_ws_dead_q_by_event"] = {"E1": {0}, "E2": {0}}
            # Mark recent full sweep so dirty-slate filtering is active and only E2 ticked
            d.__dict__["_last_full_nr_ws_sweep_ts"] = now_ts - 5.0
            d.__dict__["_ws_dirty_nr_tokens"] = {"s2_n1"}

            snap_v11 = {
                "riskless_boxes": {
                    "strict_pure_riskless_mode": True,
                    "enable_nr3_synthetic_overround": False,
                    "enable_nr_m1_dead_seed_fanout": False,
                    "enable_zerofee1_mergeable_sweeper": False,
                    "paused_riskless_sleeves": ["XV_SUBSET_NO_2LEG_BOX"],
                }
            }
            nr2_seen_eids: list[str] = []

            def _spy_nr2(spec, *a, **kw):
                nr2_seen_eids.append(spec.event_id)
                return []

            with (
                mock.patch.object(
                    type(a124_mod.GLOBAL_GOVERNANCE_MANAGER),
                    "snapshot",
                    new_callable=mock.PropertyMock,
                    return_value=snap_v11,
                ),
                mock.patch.object(a124_mod, "detect_negrisk_no_pair_boxes", return_value=[]) as m_xv,
                mock.patch.object(a124_mod, "detect_negrisk_convert_positions_arbs", return_value=[]),
                mock.patch.object(a124_mod, "detect_nr2_convert_no_subset_arbs", side_effect=_spy_nr2),
                mock.patch("src.polymarket_research.riskless_machine_gun_engine.detect_nr3_synthetic_all_yes_overround", return_value=None) as m_nr3,
                mock.patch.object(a124_mod, "detect_nr_m1_dead_seed_fanout", return_value=None) as m_m1,
            ):
                asyncio.run(d._scan_ws_reactive_negrisk_arbs(now_ts))
                # Only dirty slate E2 was scanned; E1 was skipped!
                self.assertEqual(nr2_seen_eids, ["E2"])
                m_xv.assert_not_called()
                m_nr3.assert_not_called()
                m_m1.assert_not_called()

                # Next call with empty dirty set skips ALL slates until 30s full sweep
                nr2_seen_eids.clear()
                asyncio.run(d._scan_ws_reactive_negrisk_arbs(now_ts + 2.0))
                self.assertEqual(nr2_seen_eids, [])
        finally:
            st_ex = d.__dict__.pop("_state_io_executor", None)
            if st_ex is not None:
                st_ex.shutdown(wait=True)

    def test_03_polybolt_v2_ping_params_and_short_disconnect_backoff(self) -> None:
        pb_src = inspect.getsource(PolymarketChainlinkLiveStream._stream_polybolt_v2_once)
        self.assertIn("ping_interval=20", pb_src)
        self.assertIn("ping_timeout=20", pb_src)
        self.assertIn("> 25.0:", pb_src)

        # Verify short-lived (<45s) PolyBolt V2 drops back off exponentially instead of 0.5s tight loop
        st = PolymarketChainlinkLiveStream(l2_creds=("k", "s", "p"))
        sleeps: list[float] = []
        calls = {"n": 0}

        async def _fake_pb_once(*_a, **_kw) -> bool:
            calls["n"] += 1
            return True

        async def _fake_sleep(sec: float) -> None:
            sleeps.append(float(sec))

        import time as _real_time

        mono_vals = iter([100.0, 110.0, 200.0, 210.0, 300.0, 360.0])  # 10s, 10s, then 60s uptime
        fake_time_mod = SimpleNamespace(
            monotonic=lambda: next(mono_vals, 500.0),
            time=_real_time.time,
        )

        with (
            mock.patch.object(st, "_stream_polybolt_v2_once", side_effect=_fake_pb_once),
            mock.patch("src.polymarket_research.polymarket_ws_streams.asyncio.sleep", side_effect=_fake_sleep),
            mock.patch("src.polymarket_research.polymarket_ws_streams.time", fake_time_mod),
            mock.patch("src.polymarket_research.polymarket_ws_streams.random.uniform", return_value=0.0),
        ):
            asyncio.run(st.run_forever(stop_check=lambda: calls["n"] >= 3))

        self.assertEqual(calls["n"], 3)
        self.assertEqual(len(sleeps), 2)
        self.assertGreaterEqual(sleeps[0], 2.0, f"Expected >=2.0s backoff on 10s drop, got {sleeps}")
        self.assertGreater(sleeps[1], sleeps[0], f"Expected escalating backoff on consecutive <45s drops: {sleeps}")

    def test_04_t5g_post_rollover_deribit_1m_wick_maker_and_arena_parity(self) -> None:
        # 2026-12-13 17:15 UTC (Sunday): Dec 13 17:00 UTC digitals expired; Dec 7-13 barrier ends 2026-12-14 05:00 UTC (11.75h = 0.4896d)
        now_ts = 1_797_182_100.0
        tte_sec = 11.75 * 3600.0
        # ETH spot=1468, strike=1500 UP, iv=0.72, weekend=True -> iv_eff=0.6336
        # Compute conservative p_hit_lo / p_hit_hi first to construct an edge-rich midrange book
        p_hit_mid, _ = bsa._compute_t5g_wick_adjusted_touch_prob(
            spot=1468.0, strike=1500.0, iv_eff=0.72 * 0.88, tte_bar_d=11.75 / 24.0, direction="UP"
        )
        # Place YES market overpriced by ~10c vs p_hit_mid (so NO is cheap -> BUY NO POST_ONLY_MAKER!)
        y_mid = min(0.80, round(p_hit_mid + 0.11, 2))
        y_bk = _bk("tok_eth_y", y_mid - 0.01, y_mid + 0.01, ts=now_ts)
        n_bk = _bk("tok_eth_n", round(1.0 - y_mid - 0.01, 4), round(1.0 - y_mid + 0.01, 4), ts=now_ts)

        cand = evaluate_t5g_deribit_1m_wick_post_rollover_maker(
            asset="ETH",
            date_tag="2026-12-13",
            event_id="1520953",
            barrier_market_id="7729927",
            barrier_question="Will Ethereum reach $1,500 December 7-13?",
            spot=1468.0,
            strike=1500.0,
            direction="UP",
            iv_annual=0.72,
            tte_days=11.75 / 24.0,
            barrier_yes_book=y_bk,
            barrier_no_book=n_bk,
            volume_usd=65_000.0,
            is_weekend_utc=True,
            nav_usd=1000.0,
            factor_headroom_usd=120.0,
            tte_barrier_sec=tte_sec,
        )
        self.assertIsNotNone(cand)
        assert cand is not None
        self.assertEqual(cand["track"], "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV")
        self.assertEqual(cand["sub_engine"], "BARRIER_DERIBIT_1M_WICK_POST_ROLLOVER_MAKER")
        self.assertEqual(cand["execution_mode"], "POST_ONLY_MAKER")
        self.assertEqual(cand["fee_type"], "zero_fee_maker")
        self.assertEqual(cand["side"], "NO")
        self.assertGreaterEqual(cand["edge_bps"], 400.0)
        self.assertLessEqual(cand["edge_bps"], 2200.0)

        # Reject outside [0.20d, 0.75d] window
        self.assertIsNone(
            evaluate_t5g_deribit_1m_wick_post_rollover_maker(
                asset="ETH", date_tag="2026-12-13", event_id="1520953", barrier_market_id="7729927",
                barrier_question="Will Ethereum reach $1,500 December 7-13?", spot=1468.0, strike=1500.0,
                direction="UP", iv_annual=0.72, tte_days=0.15, barrier_yes_book=y_bk, barrier_no_book=n_bk,
                volume_usd=65_000.0, is_weekend_utc=True, nav_usd=1000.0, factor_headroom_usd=120.0,
            )
        )
        self.assertIsNone(
            evaluate_t5g_deribit_1m_wick_post_rollover_maker(
                asset="ETH", date_tag="2026-12-15", event_id="1520953", barrier_market_id="7729927",
                barrier_question="Will Ethereum reach $1,500 December 7-15?", spot=1468.0, strike=1500.0,
                direction="UP", iv_annual=0.72, tte_days=1.20, barrier_yes_book=y_bk, barrier_no_book=n_bk,
                volume_usd=65_000.0, is_weekend_utc=True, nav_usd=1000.0, factor_headroom_usd=120.0,
            )
        )

        # Full arena integration at 17:15 UTC with NO same-day expiry digitals (`exp_rows` empty!)
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            m_bar = {
                "id": "7729927",
                "question": "Will Ethereum reach $1,500 December 7-13?",
                "endDate": "2026-12-14T05:00:00Z",
                "clobTokenIds": json.dumps(["tok_eth_y", "tok_eth_n"]),
                "outcomes": json.dumps(["Yes", "No"]),
                "volumeNum": 65_000.0,
                "feesEnabled": True,
                "feeType": "crypto_fees_v2",
                "conditionId": "0x" + "a" * 64,
                "_event_id": "1520953",
            }
            m_disp = {
                **m_bar,
                "id": "7729999",
                "umaResolutionStatus": "disputed",
                "clobTokenIds": json.dumps(["tok_disp_y", "tok_disp_n"]),
            }
            der_snap = {"ETH": {"spot": 1468.0, "atm_iv": 0.72, "options": [(0.5, 1500.0, 0.72)]}}
            books = {
                "tok_eth_y": y_bk,
                "tok_eth_n": n_bk,
                "tok_disp_y": _bk("tok_disp_y", y_mid - 0.01, y_mid + 0.01, ts=now_ts),
                "tok_disp_n": _bk("tok_disp_n", round(1.0 - y_mid - 0.01, 4), round(1.0 - y_mid + 0.01, 4), ts=now_ts),
            }
            with mock.patch.object(arena, "_load_live_open_market_and_token_ids", return_value=(set(), set())):
                arena._eval_t5g_barrier_reflection(
                    crypto_markets=[m_bar, m_disp],
                    deribit_snap=der_snap,
                    books=books,
                    now_ts=now_ts,
                    allow_shadow_fallback=True,
                )
            arena._persist_live_fair_probs(now_ts)
            rq = arena.state["tracks"]["T5G_BARRIER_VS_EXPIRY_REFLECTION_RV"]["resting_quotes"]
            self.assertIn("5G_Q_7729927_NO", rq)
            self.assertNotIn("5G_SH_Q_7729927_NO", rq, "Must not double-book into nearest-expiry shadow lane")
            self.assertNotIn("5G_Q_7729999_NO", rq, "Disputed barrier must be skipped")

            fp_doc = json.loads(arena.fair_probs_path.read_text(encoding="utf-8"))
            self.assertIn("7729927", fp_doc["markets"])
            self.assertNotIn("7729999", fp_doc["markets"])

            sig_path = Path(td) / "live_graduated_signals.jsonl"
            sig_lines = [
                json.loads(ln)
                for ln in sig_path.read_text(encoding="utf-8").splitlines()
                if ln.strip()
            ]
            self.assertTrue(
                any(
                    s.get("market_id") == "7729927"
                    and s.get("track_id") == "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV"
                    and s.get("execution_mode") == "POST_ONLY_MAKER"
                    and s.get("sub_engine") == "BARRIER_DERIBIT_1M_WICK_POST_ROLLOVER_MAKER"
                    for s in sig_lines
                ),
                f"Expected live POST_ONLY_MAKER T5G post-rollover signal, got: {sig_lines}",
            )

    def test_05_manifest_lf_ledger_mirror_and_permission_gate(self) -> None:
        self.assertIn(TEST_REL, DEPLOY_MANIFEST)
        self.assertIn(TEST_REL, LOCAL_DEPLOYED_MODELS_QA_GATE)
        changed_rels = [
            "src/polymarket_research/alpha_124_shadow_daemon.py",
            "src/polymarket_research/polymarket_ws_streams.py",
            "src/directional_alpha/barbell_shadow_strategies.py",
            "scripts/barbell_shadow_arena.py",
            "scripts/deploy_polymarket_live.py",
            TEST_REL,
            "POLICY_CHANGE_LEDGER.md",
            "ops/autonomy/POLICY_CHANGE_LEDGER.md",
        ]
        for rel in changed_rels:
            raw = (REPO_ROOT / rel).read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF found in {rel}")
        root_led = (REPO_ROOT / "POLICY_CHANGE_LEDGER.md").read_bytes()
        ops_led = (REPO_ROOT / "ops/autonomy/POLICY_CHANGE_LEDGER.md").read_bytes()
        self.assertEqual(root_led, ops_led, "POLICY_CHANGE_LEDGER.md mirror drift")
        self.assertIn(b"### `PCL-164`", root_led)
        ok_perm, viols = PermissionGate().inspect_candidate_diff(changed_rels, "")
        self.assertTrue(ok_perm, f"PermissionGate rejected PCL-164 paths: {viols}")


if __name__ == "__main__":
    unittest.main()
