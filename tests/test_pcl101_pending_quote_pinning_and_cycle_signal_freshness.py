#!/usr/bin/env python3
"""
PCL-101 (PLUMBING_0_PARAM): Pending maker quote pinning, sibling hydration,
same-bucket `emitted_ts` refresh, and mid-cycle `fast_refresh` continuity tests.

Covers the exact 3-part live root cause behind `0 / 57` `MAKER_QUOTE_TTL_RENEWED`
on working `GTRN_Q_*` maker quotes:
  1. `_load_live_harvester_state_ids` / `_load_live_open_and_quoted_market_and_token_ids`
     extract BOTH held `active_positions` AND working `pending_entry_intents` (`GTRN_Q_*`)
     in a single memoized read while keeping `_load_live_open_market_and_token_ids()` strictly
     limited to `active_positions` (preserving in-play Bellman guards).
  2. `_collect_pinned_market_tokens(..., include_event_siblings=True)` + dynamic pool merge in
     `run_live_fast_refresh()` immediately hydrate newly quoted markets AND sibling `moneyline` /
     `child_moneyline` markets beyond slice caps (`esports_events[:12]`, `esports_toks[:76]`, etc.)
     so `T4G` / `T5B` emit fresh confirming signals on the next 45s tick.
  3. `_emit_live_graduated_signal` refreshes `emitted_ts` when `>= 10s` elapsed inside the same
     `signal_id` window, and `_maybe_run_midcycle_fast_refresh` prevents `> 120s` signal gaps
     during slow full 88-track cycles, enabling `MAKER_QUOTE_TTL_RENEWED` without harvester restart.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))
import tests  # noqa: E402, F401

import barbell_shadow_arena as bsa
import deploy_polymarket_live as dpl
from polymarket_research.graduated_tournament_live_executor import (
    step_v14_graduated_tournament_orchestrator,
)
from polymarket_research.holistic_strategy_governance import (
    DEFAULT_HOLISTIC_CONFIG,
    _deep_merge_validated,
)


def _book(tok: str, bid: float, ask: float, ts: float, *, bid_sz: float = 40.0, ask_sz: float = 40.0) -> bsa.L2BookSnapshot:
    return bsa.L2BookSnapshot(
        token_id=tok,
        bids=[(round(bid, 4), bid_sz)],
        asks=[(round(ask, 4), ask_sz)],
        ts=ts,
    )


def _iso_z(ts: float) -> str:
    return datetime.fromtimestamp(float(ts), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _make_bo3_event(eid: str, mid_prefix: str, *, gs_ts: float, end_iso: str, m2_5_yes_bid: float, m2_5_yes_ask: float) -> dict:
    return {
        "id": eid,
        "title": f"Alpha vs Beta (BO3) - {eid}",
        "endDate": end_iso,
        "negRisk": False,
        "negRiskAugmented": False,
        "_series_format": "bo3",
        "_is_inplay": False,
        "markets": [
            {
                "id": f"{mid_prefix}_ML",
                "question": "Match Winner: Alpha vs Beta",
                "sportsMarketType": "moneyline",
                "gameStartTime": _iso_z(gs_ts),
                "endDate": end_iso,
                "outcomes": json.dumps(["Alpha", "Beta"]),
                "clobTokenIds": json.dumps([f"{mid_prefix}_ML_Y", f"{mid_prefix}_ML_N"]),
                "volumeNum": 25000.0,
            },
            {
                "id": f"{mid_prefix}_M1",
                "question": "Map 1 Winner: Alpha vs Beta",
                "sportsMarketType": "child_moneyline",
                "endDate": end_iso,
                "outcomes": json.dumps(["Alpha", "Beta"]),
                "clobTokenIds": json.dumps([f"{mid_prefix}_M1_Y", f"{mid_prefix}_M1_N"]),
                "volumeNum": 5000.0,
            },
            {
                "id": f"{mid_prefix}_M2",
                "question": "Map 2 Winner: Alpha vs Beta",
                "sportsMarketType": "child_moneyline",
                "endDate": end_iso,
                "outcomes": json.dumps(["Alpha", "Beta"]),
                "clobTokenIds": json.dumps([f"{mid_prefix}_M2_Y", f"{mid_prefix}_M2_N"]),
                "volumeNum": 5000.0,
            },
            {
                "id": f"{mid_prefix}_TOT",
                "question": "Total Maps Over/Under 2.5",
                "sportsMarketType": "totals",
                "endDate": end_iso,
                "outcomes": json.dumps(["Over", "Under"]),
                "clobTokenIds": json.dumps([f"{mid_prefix}_TOT_Y", f"{mid_prefix}_TOT_N"]),
                "volumeNum": 5000.0,
                "orderPriceMinTickSize": 0.01,
                "feesEnabled": False,
                "feeType": "",
                "_m_bids": (m2_5_yes_bid, m2_5_yes_ask),
            },
        ],
    }


class TestPcl101PendingQuotePinningAndCycleFreshness(unittest.TestCase):
    def test_01_live_state_reader_separates_open_vs_quoted_in_single_read(self) -> None:
        now_ts = 1_800_000_000.0
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            st_p = td / "live_harvester_state.json"
            st_p.write_text(
                json.dumps(
                    {
                        "active_positions": {
                            "OPEN_1": {"market_id": "M_OPEN", "token_id": "T_OPEN_Y"},
                        },
                        "pending_entry_intents": {
                            "MISC_OTHER": {"market_id": "M_MISC", "token_id": "T_MISC_Y"},
                            "GTRN_Q_M_QUOTE": {
                                "market_id": "M_QUOTE",
                                "box_type": "GRADUATED_TOURNAMENT",
                                "token_id": "T_QUOTE_Y",
                                "target_token": "T_QUOTE_Y",
                            },
                        },
                    }
                ),
                encoding="utf-8",
            )
            arena = bsa.BarbellShadowArena(out_dir=td, live_state_path=st_p)
            orig_rt = Path.read_text
            reads: list[str] = []

            def _cnt_rt(self_p: Path, *a, **kw) -> str:
                reads.append(self_p.name)
                return orig_rt(self_p, *a, **kw)

            with mock.patch.object(Path, "read_text", _cnt_rt):
                open_m, open_t = arena._load_live_open_market_and_token_ids()
                comb_open_m, quote_m, comb_t = arena._load_live_open_and_quoted_market_and_token_ids()
                self.assertEqual(reads.count("live_harvester_state.json"), 1)
                self.assertEqual(open_m, frozenset({"M_OPEN"}))
                self.assertEqual(open_t, ("T_OPEN_Y",))
                self.assertEqual(comb_open_m, frozenset({"M_OPEN"}))
                self.assertEqual(quote_m, frozenset({"M_QUOTE", "M_MISC"}))
                # GTRN_Q_* prioritized before MISC_OTHER in combined token list
                self.assertEqual(comb_t[:3], ("T_OPEN_Y", "T_QUOTE_Y", "T_MISC_Y"))

                # Corrupt write preserves last valid state fail-soft
                st_p.write_text("{corrupt", encoding="utf-8")
                os.utime(st_p, ns=(int((now_ts + 2) * 1e9), int((now_ts + 2) * 1e9)))
                _, quote_bad, _ = arena._load_live_open_and_quoted_market_and_token_ids()
                self.assertEqual(quote_bad, frozenset({"M_QUOTE", "M_MISC"}))

    def test_02_dynamic_fast_refresh_pins_new_pending_quote_and_t4g_siblings(self) -> None:
        now_ts = 1_800_000_000.0
        end_iso = _iso_z(now_ts + 6.0 * 3600.0)
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            st_p = td / "live_harvester_state.json"
            # Empty at initial cycle end; quote arrives dynamically BEFORE next fast_refresh
            st_p.write_text(json.dumps({"active_positions": {}, "pending_entry_intents": {}}), encoding="utf-8")
            arena = bsa.BarbellShadowArena(out_dir=td, live_state_path=st_p)
            arena._deribit_cache = (now_ts, {"BTC": {"spot": 100000.0, "options": []}})
            arena._kalshi_cache = (now_ts, {"sports": [], "esports": []})
            arena._kalshi_t5b_cache = (now_ts, {"macro": []})

            # 16 pregame esports events; event #15 has mispriced BO3 Over 2.5 market (M15_TOT)
            # With p_match = 0.50, P(3 maps) = 2 * 0.5 * 0.5 = 0.50; if Over 2.5 YES asks 0.42 (bid 0.40),
            # maker/taker on M15_TOT has huge positive edge!
            events = [
                _make_bo3_event(
                    f"E{i}",
                    f"M{i}",
                    gs_ts=now_ts + 3600.0,
                    end_iso=end_iso,
                    m2_5_yes_bid=0.40 if i == 15 else 0.49,
                    m2_5_yes_ask=0.42 if i == 15 else 0.51,
                )
                for i in range(16)
            ]
            arena._esports_cache = (now_ts, events)
            # Old ctx only cached events[:12] and 660 unrelated filler tokens (E15 completely absent!)
            arena._last_live_refresh_ctx = {
                "saved_ts": now_ts - 40.0,
                "live_open_tokens": [],
                "live_tokens": [f"FILL_{j}" for j in range(660)],
                "crypto_pool": [
                    {
                        "id": "C_OVF",
                        "question": "Bitcoin above $120,000?",
                        "clobTokenIds": json.dumps(["C_OVF_Y", "C_OVF_N"]),
                    }
                ],
                "extra_crypto_mkts": [
                    {
                        "id": "C_EXTRA",
                        "question": "Bitcoin above $130,000?",
                        "clobTokenIds": json.dumps(["C_EX_Y", "C_EX_N"]),
                    }
                ],
                "crypto_barrier_markets": [],
                "equity_pool": [],
                "metar_pool": [],
                "esports_events": events[:12],
                "ufc_events": [],
                "tennis_events": [],
                "macro_events": [],
                "sport_evs": [],
                "prop_markets": [],
                "t5j_events": [],
            }

            # Harvester now posts resting BUY quotes on M15_TOT AND overflow crypto C_EXTRA
            st_p.write_text(
                json.dumps(
                    {
                        "active_positions": {},
                        "pending_entry_intents": {
                            "GTRN_Q_M15_TOT": {
                                "market_id": "M15_TOT",
                                "box_type": "GRADUATED_TOURNAMENT",
                                "token_id": "M15_TOT_Y",
                                "target_token": "M15_TOT_Y",
                            },
                            "GTRN_Q_C_EXTRA": {
                                "market_id": "C_EXTRA",
                                "box_type": "GRADUATED_TOURNAMENT",
                                "token_id": "C_EX_Y",
                                "target_token": "C_EX_Y",
                            },
                        },
                    }
                ),
                encoding="utf-8",
            )
            os.utime(st_p, ns=(int((now_ts + 5) * 1e9), int((now_ts + 5) * 1e9)))

            seen_req: list[str] = []

            def _fake_fetch(toks, eval_ts_in, **kw):
                seen_req.extend(toks)
                bks = {}
                for i, ev in enumerate(events):
                    pfx = f"M{i}"
                    bks[f"{pfx}_ML_Y"] = _book(f"{pfx}_ML_Y", 0.49, 0.51, eval_ts_in)
                    bks[f"{pfx}_ML_N"] = _book(f"{pfx}_ML_N", 0.49, 0.51, eval_ts_in)
                    bks[f"{pfx}_M1_Y"] = _book(f"{pfx}_M1_Y", 0.49, 0.51, eval_ts_in)
                    bks[f"{pfx}_M1_N"] = _book(f"{pfx}_M1_N", 0.49, 0.51, eval_ts_in)
                    bks[f"{pfx}_M2_Y"] = _book(f"{pfx}_M2_Y", 0.49, 0.51, eval_ts_in)
                    bks[f"{pfx}_M2_N"] = _book(f"{pfx}_M2_N", 0.49, 0.51, eval_ts_in)
                    yb, ya = (0.40, 0.42) if i == 15 else (0.49, 0.51)
                    bks[f"{pfx}_TOT_Y"] = _book(f"{pfx}_TOT_Y", yb, ya, eval_ts_in)
                    bks[f"{pfx}_TOT_N"] = _book(f"{pfx}_TOT_N", round(1.0 - ya, 2), round(1.0 - yb, 2), eval_ts_in)
                return bks

            with (
                mock.patch("time.time", return_value=now_ts),
                mock.patch.object(bsa, "fetch_clob_books_batch", side_effect=_fake_fetch),
            ):
                res = arena.run_live_fast_refresh()

            self.assertTrue(res.get("fast_refresh"))
            self.assertEqual(len(seen_req), 650)
            # Both raw quote tokens AND E15 sibling ML/M1/M2 tokens were placed BEFORE [:650] truncation!
            for tok_must in ("M15_TOT_Y", "M15_TOT_N", "M15_ML_Y", "M15_M1_Y", "M15_M2_Y", "C_EX_Y", "C_EX_N"):
                self.assertIn(tok_must, seen_req)

            sig_lines = [
                json.loads(ln)
                for ln in (td / "live_graduated_signals.jsonl").read_text(encoding="utf-8").splitlines()
                if ln.strip()
            ]
            t4g_15 = [s for s in sig_lines if s.get("track_id") == "T4G_ESPORTS_BO3_MATH_RV" and s.get("market_id") == "M15_TOT"]
            self.assertEqual(len(t4g_15), 1, f"Expected fresh T4G signal for dynamically pinned E15, got {sig_lines}")

    def test_03_same_bucket_ts_refresh_enables_phase2_maker_quote_ttl_renewal(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            arena = bsa.BarbellShadowArena(out_dir=td)
            t0 = 1_800_000_000.0  # // 120 == 15000000; +40s stays in SAME 120s bucket!
            sig = {
                "signal_id": f"BB_T2C_LAD_M_Q1_NO_{int(t0 // 120)}",
                "market_id": "M_Q1",
                "condition_id": "C_Q1",
                "event_id": "E_Q1",
                "token_id": "TOK_Q1_N",
                "side": "NO",
                "execution_mode": "POST_ONLY_MAKER",
                "limit_px": 0.47,
                "p_side_model": 0.62,
                "edge_bps": 1500.0,
                "end_ts": t0 + 86400.0,
                "suggested_notional_usd": 6.0,
                "ttl_sec": 150.0,
            }
            arena._emit_live_graduated_signal("T4G_ESPORTS_BO3_MATH_RV", sig, t0)
            # Duplicate emit < 10s later skips rewrite
            arena._emit_live_graduated_signal("T4G_ESPORTS_BO3_MATH_RV", sig, t0 + 3.0)
            p_sig = td / "live_graduated_signals.jsonl"
            rows_1 = [json.loads(ln) for ln in p_sig.read_text(encoding="utf-8").splitlines() if ln.strip()]
            self.assertEqual(len(rows_1), 1)
            self.assertAlmostEqual(float(rows_1[0]["emitted_ts"]), t0, places=2)

            # Refresh >= 10s later inside SAME bucket updates emitted_ts to t0 + 40.0!
            t1 = t0 + 40.0
            arena._emit_live_graduated_signal("T4G_ESPORTS_BO3_MATH_RV", sig, t1)
            rows_2 = [json.loads(ln) for ln in p_sig.read_text(encoding="utf-8").splitlines() if ln.strip()]
            self.assertEqual(len(rows_2), 1)
            self.assertAlmostEqual(float(rows_2[0]["emitted_ts"]), t1, places=2)

            # Verify Phase 2 executor renews TTL in-place rather than canceling & resetting FIFO!
            now_exec = t0 + 155.0  # quoted_ts=t0 exceeded 150s TTL, t1=t0+40s is 115s < 120s signal max_age
            disk_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
            merged = _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, disk_cfg)
            rb_cfg = dict(merged["riskless_boxes"])
            rb_cfg["single_leg_post_clinch_only_mode"] = False
            rb_cfg["enable_barbell_graduated_live"] = True
            rb_cfg["graduated_tournament_signal_max_age_sec"] = 120.0
            rb_cfg["wave2_deferred_barbell_tracks"] = []
            rb_cfg["barbell_graduated_tracks"] = list(dict.fromkeys(list(rb_cfg.get("barbell_graduated_tracks") or []) + ["T4G_ESPORTS_BO3_MATH_RV"]))
            rb_cfg["graduated_wave1_allowed_barbell_tracks"] = list(rb_cfg["barbell_graduated_tracks"])

            class _StubEx:
                dry_run = True
                canceled: list[str] = []

                def __init__(self) -> None:
                    self.canceled = []

                def get_order_status(self, oid):
                    return {"status": "LIVE", "matched": 0.0}

                def cancel_order(self, oid):
                    self.canceled.append(oid)
                    return {"is_canceled": True, "matched": 0.0}

                def get_token_order_version(self, tok):
                    return 2

            ex = _StubEx()
            harv = types.SimpleNamespace(
                dry_run=True,
                executor=ex,
                holistic_config=merged,
                _riskless_boxes_cfg=rb_cfg,
                live_bankroll=110.0,
                _last_known_collateral=110.0,
                total_account_equity=185.0,
                get_reconciled_nav_usd=lambda: 185.0,
                risk_halt=False,
                active_positions={},
                pending_entry_intents={},
                closed_positions=[],
                closed_positions_history=[],
                _grad_tourn_open_positions={},
                _grad_tourn_active_quotes={
                    "M_Q1": {
                        "source": "BARBELL",
                        "market_id": "M_Q1",
                        "condition_id": "C_Q1",
                        "event_id": "E_Q1",
                        "token_id": "TOK_Q1_N",
                        "side": "NO",
                        "track_id": "T4G_ESPORTS_BO3_MATH_RV",
                        "live_sleeve": "T4G_ESPORTS_BO3_MATH_RV",
                        "order_id": "OID_FIFO_1",
                        "limit_px": 0.47,
                        "shares": 12.0,
                        "notional_usd": 5.64,
                        "quoted_ts": t0,
                        "quote_ttl_sec": 150.0,
                        "p_side_model": 0.62,
                        "end_ts": t0 + 86400.0,
                        "tick_size": 0.01,
                        "_override_book": {
                            "bids": [{"price": "0.47", "size": "12"}],
                            "asks": [{"price": "0.50", "size": "20"}],
                            "_ws_ts": now_exec,
                        },
                    }
                },
                _grad_tourn_resting_quotes={},
                _grad_tourn_seen_signal_ids={},
                _grad_tourn_last_state_save_ts=now_exec,
                _cp_closed_oids={},
                _ws_books={},
                _books_by_token={},
                _save_state=lambda: None,
            )

            out = step_v14_graduated_tournament_orchestrator(
                harv,
                now_ts=now_exec,
                barbell_signals_path=p_sig,
                directional_signals_path=td / "empty_dir.jsonl",
            )
            acts = [a.get("action") for a in (out.get("actions") or [])]
            self.assertIn("MAKER_QUOTE_TTL_RENEWED", acts, f"Expected TTL renewal, got {out}")
            self.assertEqual(ex.canceled, [])

    def test_04_midcycle_fast_refresh_fires_on_slow_cycle_and_exempts_harvester_restart(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            arena = bsa.BarbellShadowArena(out_dir=td)
            t0 = 1_800_000_000.0
            arena._last_fast_refresh_ts = t0
            arena._last_live_signals_eval_ts = t0
            arena._last_live_refresh_ctx = {
                "saved_ts": t0,
                "live_open_tokens": [],
                "live_tokens": ["T_DUMMY"],
            }
            calls: list[str] = []

            def _fake_fast(**kw):
                calls.append("fast")
                arena._last_fast_refresh_ts = t0 + 50.0
                return {"fast_refresh": True, "fast_refresh_count": len(calls)}

            with mock.patch.object(arena, "run_live_fast_refresh", side_effect=_fake_fast):
                # < min_age_sec: skipped
                with mock.patch("time.time", return_value=t0 + 20.0):
                    self.assertIsNone(arena._maybe_run_midcycle_fast_refresh(min_age_sec=35.0))
                self.assertEqual(calls, [])

                # >= min_age_sec: fires cleanly once and resets guard
                with mock.patch("time.time", return_value=t0 + 48.0):
                    r_ok = arena._maybe_run_midcycle_fast_refresh(min_age_sec=35.0)
                self.assertEqual(calls, ["fast"])
                self.assertTrue((r_ok or {}).get("fast_refresh"))
                self.assertFalse(arena._in_midcycle_fast_refresh)

                # Reentrancy guard prevents nested recursion
                arena._in_midcycle_fast_refresh = True
                try:
                    with mock.patch("time.time", return_value=t0 + 120.0):
                        self.assertIsNone(arena._maybe_run_midcycle_fast_refresh(min_age_sec=35.0))
                    self.assertEqual(calls, ["fast"])
                finally:
                    arena._in_midcycle_fast_refresh = False

        # Production deploy contract: PCL-101 touches only barbell_shadow_arena + tests/ + deploy script
        # so live harvester is NEVER restarted and working maker FIFO queues stay 100% intact.
        manifest = dpl.DEPLOY_MANIFEST
        base_h = {rel: f"hash_{rel}" for rel in manifest}
        changed_h = dict(base_h)
        changed_h["scripts/barbell_shadow_arena.py"] = "new_hash_arena"
        changed_h["scripts/deploy_polymarket_live.py"] = "new_hash_dpl"
        changed_h["tests/test_pcl101_pending_quote_pinning_and_cycle_signal_freshness.py"] = "new_hash_t"
        self.assertTrue(dpl.compute_barbell_code_changed(manifest, base_h, changed_h))
        self.assertFalse(dpl.compute_harvester_code_changed(manifest, base_h, changed_h))
        self.assertFalse(dpl.compute_alpha124_code_changed(manifest, base_h, changed_h))

    def test_05_extra_tokens_never_starved_by_sibling_expansion_when_max_tokens_full(self) -> None:
        events = [
            _make_bo3_event(
                f"E{i}",
                f"M{i}",
                gs_ts=1_800_003_600.0,
                end_iso=_iso_z(1_800_021_600.0),
                m2_5_yes_bid=0.48,
                m2_5_yes_ask=0.52,
            )
            for i in range(12)
        ]
        # Pin M0_TOT .. M11_TOT (12 * 2 = 24 direct tokens) + 12 * 6 sibling tokens (= 72 siblings > cap 40!)
        pinned = frozenset({f"M{i}_TOT" for i in range(12)})
        extra = ["DIRECT_STATE_Y", "DIRECT_STATE_N", "DIRECT_UNLISTED_1"]
        toks = bsa._collect_pinned_market_tokens(
            events=events,
            pinned_mids=pinned,
            extra_tokens=extra,
            max_tokens=40,
            include_event_siblings=True,
        )
        self.assertEqual(len(toks), 40)
        for tv in extra:
            self.assertIn(tv, toks, f"Expected direct live token {tv} before sibling expansion; got {toks}")
        # Ensure remaining capacity after 24 direct + 3 extra was still filled with ML siblings!
        self.assertIn("M0_ML_Y", toks)


if __name__ == "__main__":
    unittest.main()
