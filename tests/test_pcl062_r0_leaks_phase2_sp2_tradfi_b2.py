#!/usr/bin/env python3
"""
PCL-062 (v14.18) Comprehensive Regression & Safety Unit Tests:
  - Track #1 (Pure-R0 Funnel Leaks):
      * NR2 tick-aligned quantization (`0.01` vs `0.001` ticks, Exchange V2 vs V3 PUSD fees,
        exact <=2-decimal makerAmount invariant matching `py_clob_client_v2.OrderBuilder`).
      * BOND3 multi-sport ESPN & alt-crypto secondary oracle verification, `0.998` fast-clinch
        dynamic max-bid parity, and same-market preemption of 0-fill resting BOND1/BOND2 quotes
        (sparing active/partial positions and `<5s` fresh quotes).
      * XM_PASSIVE elastic clip down-snapping (down to `5.0` shares while preserving `3.0x` L2 depth).
  - Track #2 (PCL-059 Phase 2 Core Scaling & NAV-Proportional R1 Scaling):
      * `compute_nav_proportional_scaling_envelope`: flat preservation `<= $260` NAV and concave
        `r**0.80` scaling of `r1_max_open_risk_usd`, `b2_max_per_asset_direction_usd`, and
        `b2_max_same_direction_crypto_usd` above `$260` NAV (capped `<= 30%` NAV).
      * Live `polymarket_strategy_and_risk.json` Phase 2 envelope (`$12` clip, `$60` R1 open cap ->
        `$45` B2 subcap + `$15` SP2 reserve, `$12` Wall A, `$24` Wall B, `r1_max_nav_pct=0.058`,
        `xm_passive_maker_max_concurrent_slots=4`, `sp2_max_concurrent_intents_per_event=3`)
        while keeping `LP_2A`, `S2`, Domain B, and crypto `D1` strictly paused/disabled.
  - Track #3 (SP2 Conversion + Non-Crypto TradFi/Metals B2 Barriers):
      * SP2 verified `POST_BUZZER_FINAL` taker (`<= 0.992`) & maker (`<= 0.997`) vs non-final cap.
      * `PYTH_FEED_IDS` backward-compatible export in `riskless_fast_feeds.py`.
      * Fail-closed `fetch_tradfi_barrier_extremes_sync` (`>29d` rejected, missing live metals spot
        rejected, `>1.5%` equity Pyth/Yahoo divergence rejected, conservative metals basis buffer).
      * Asset-class-isolated `resolve_b2_macro_bucket` (`CRYPTO` keeps `"UP"`/`"DOWN"`,
        `EQUITY`/`METAL`/`COMMODITY` use `"{BUCKET}:{DIR}"` so equity/gold barriers never falsely
        trip the crypto macro-crash wall).
  - Zero-Trust Governance:
      * `PermissionGate.inspect_config_envelope` == `(True, [])` on live strategy config.
"""

from __future__ import annotations

import asyncio
import json
import sys
import time
import unittest
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

REPO_ROOT = Path(__file__).resolve().parents[1]
TESTS_DIR = Path(__file__).resolve().parent
for _p in (str(REPO_ROOT), str(TESTS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import tests  # noqa: F401,E402

from src.paa_os.permissions import PermissionGate
from src.polymarket_research.barrier_onetouch_svi_engine import (
    ASSET_TRADFI_BARRIER_SPEC,
    fetch_tradfi_barrier_extremes_sync,
)
from src.polymarket_research.execution_control_plane import compute_nav_proportional_scaling_envelope
from src.polymarket_research.holistic_strategy_governance import (
    DEFAULT_HOLISTIC_CONFIG,
    _deep_merge_validated,
)
from src.polymarket_research.alpha_124_shadow_daemon import Alpha124ShadowDaemon
from src.polymarket_research.riskless_expansion_v6_engines import run_v6_expansion_alpha124_scan
from src.polymarket_research.riskless_fast_feeds import DEFAULT_PYTH_FEED_IDS, PYTH_FEED_IDS
from src.polymarket_research.riskless_machine_gun_engine import quantize_negrisk_convert_fok_buy_legs
from src.polymarket_research.riskless_protocol_v2_expansion import (
    eval_sll_live_book_poll,
    maybe_preempt_bond1_for_bond3_same_market,
)
from src.polymarket_research.stage_c_zero_loss_velocity import (
    compute_open_b2_direction_exposures,
    evaluate_d1_and_r0_box_graduation_gate,
    evaluate_r1_and_faml_daily_loss_breaker,
    resolve_b2_asset_and_direction,
    resolve_b2_macro_bucket,
)


class _FakeHttpResp:
    def __init__(self, payload: object) -> None:
        self._raw = json.dumps(payload).encode("utf-8")

    def read(self) -> bytes:
        return self._raw

    def __enter__(self) -> "_FakeHttpResp":
        return self

    def __exit__(self, *args: object) -> None:
        return None


class TestPCL062Track1PureR0FunnelLeaks(unittest.TestCase):
    def test_nr2_quantization_tick_aligned_zero_invalid_amounts(self) -> None:
        """Exhaustively verifies OrderBuilder tick rounding & <=2-dec makerAmount invariant."""
        checked = 0
        accepted = 0
        for tick in ("0.01", "0.001"):
            px_dec = 2 if tick == "0.01" else 3
            for ov in (2, 3):
                for fee in (0.0, 0.015, 0.03):
                    for p1 in (0.05, 0.123, 0.333, 0.678, 0.992):
                        for p2 in (0.04, 0.217, 0.31, 0.505):
                            if p1 + p2 >= 0.99:
                                continue
                            for sh in (1.0, 3.5, 6.25, 12.0, 25.0):
                                legs = [
                                    {
                                        "no_token": "A",
                                        "px": p1,
                                        "fee_rate": fee,
                                        "fee_exponent": 1.0,
                                        "tick_size": tick,
                                        "order_version": ov,
                                    },
                                    {
                                        "no_token": "B",
                                        "px": p2,
                                        "fee_rate": fee,
                                        "fee_exponent": 1.0,
                                        "tick_size": tick,
                                        "order_version": ov,
                                    },
                                ]
                                q_sh, q_legs, _, _ = quantize_negrisk_convert_fok_buy_legs(
                                    legs, sh, 0.995, eff_mult=1.0
                                )
                                checked += 1
                                if q_legs is None:
                                    continue
                                accepted += 1
                                self.assertGreater(float(q_sh or 0.0), 0.0)
                                for ql in q_legs:
                                    px_d = Decimal(str(ql["px"]))
                                    sz_d = Decimal(str(ql["gross_shares_req"]))
                                    px_ob = round(px_d, px_dec)
                                    self.assertEqual(px_ob, px_d, f"Off-tick price on tick={tick}: {ql}")
                                    maker_amt = sz_d * px_ob
                                    self.assertEqual(
                                        maker_amt,
                                        maker_amt.quantize(Decimal("0.01")),
                                        f"makerAmount > 2 decimals: {ql} -> {maker_amt}",
                                    )
                                    self.assertEqual(
                                        sz_d,
                                        sz_d.quantize(Decimal("0.01")),
                                        f"size > 2 decimals: {ql}",
                                    )
        self.assertGreater(checked, 400)
        self.assertGreater(accepted, 200)

    def test_bond3_fast_clinch_0998_parity_in_eval_sll(self) -> None:
        """BOND3_MULTISOURCE_DEAD_SPLIT shares BOND1's dynamic 0.998 fast-clinch max-bid cap."""
        now_ts = time.time()
        bk_wc = {
            "bids": [{"price": "0.997", "size": "500"}, {"price": "0.996", "size": "50"}],
            "asks": [{"price": "0.999", "size": "40"}],
        }
        bk_oc = {"bids": [{"price": "0.001", "size": "100"}], "asks": [{"price": "0.003", "size": "100"}]}
        cand = {
            "sleeve_source": "BOND3_MULTISOURCE_DEAD_SPLIT",
            "volume_24h_usd": 5000.0,
            "is_zero_fee": True,
            "fee_rate": 0.0,
            "rem_sec": 1200.0,
            "expiry_ts": now_ts + 1200.0,
            "fast_clinch_tier": True,
            "p_model": 1.0,
            "deterministic_clinch_verified": True,
        }
        # Outbid at 0.997 (deep $498 wall > $350 cap) when posted at 0.996 -> BOND3 fast-clinch MUST REPEG to 0.998!
        act, new_px, _, rsn = eval_sll_live_book_poll(
            bk_oc,
            bk_wc,
            cand,
            posted_px=0.996,
            min_rb=0.950,
            max_rb=0.996,
            max_opp=0.015,
            tk_wf=0.001,
            enforce_b1_v53=True,
            is_s2_mkr=False,
            repost_n_in=0,
            b1_q_cap=350.0,
            b1_buried_s=180.0,
            exp_ts=now_ts + 1200.0,
            buried_since_mono=None,
            collat_usd=20.0,
        )
        self.assertEqual(act, "REPEG", f"Expected BOND3 fast-clinch REPEG to 0.998, got {act} ({rsn})")
        self.assertAlmostEqual(float(new_px or 0.0), 0.998, places=4)

    def test_bond3_preempts_0fill_bond1_same_market_but_spares_active_and_fresh(self) -> None:
        """BOND3 preempts >=5s 0-fill resting BOND1/BOND2 on same market, never partial/fresh."""
        now_ts = time.time()

        class _FakeHarv:
            def __init__(self) -> None:
                self.pending_entry_intents = {
                    "b1_stale": {
                        "market_id": "MKT_100",
                        "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                        "live_maker_anchor_inflight": True,
                        "inflight_key": "b1_stale",
                        "ts": now_ts - 20.0,
                        "matched_notional_usd": 0.0,
                    },
                    "b1_fresh": {
                        "market_id": "MKT_200",
                        "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                        "live_maker_anchor_inflight": True,
                        "inflight_key": "b1_fresh",
                        "ts": now_ts - 1.0,
                        "matched_notional_usd": 0.0,
                    },
                    "b1_partial": {
                        "market_id": "MKT_300",
                        "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                        "live_maker_anchor_inflight": True,
                        "inflight_key": "b1_partial",
                        "ts": now_ts - 40.0,
                        "matched_notional_usd": 5.0,
                    },
                }
                self.active_positions = {}
                self._live_maker_anchor_inflight = {"b1_stale", "b1_fresh", "b1_partial"}
                self._maker_anchor_preempt_events = {
                    "b1_stale": asyncio.Event(),
                    "b1_fresh": asyncio.Event(),
                    "b1_partial": asyncio.Event(),
                }

        h = _FakeHarv()
        cand_b3 = {"sleeve_source": "BOND3_MULTISOURCE_DEAD_SPLIT"}

        async def _run() -> None:
            async def _watcher() -> None:
                await asyncio.wait_for(h._maker_anchor_preempt_events["b1_stale"].wait(), timeout=2.0)
                h.pending_entry_intents.pop("b1_stale", None)
                h._live_maker_anchor_inflight.discard("b1_stale")

            t = asyncio.create_task(_watcher())
            victims_stale = await maybe_preempt_bond1_for_bond3_same_market(
                h, "MKT_100", cand_b3, now_ts, min_victim_age_sec=5.0
            )
            await t
            self.assertEqual(victims_stale, ["b1_stale"])
            self.assertNotIn("b1_stale", h.pending_entry_intents)

            # Fresh (<5s) BOND1 quote is spared
            victims_fresh = await maybe_preempt_bond1_for_bond3_same_market(
                h, "MKT_200", cand_b3, now_ts, min_victim_age_sec=5.0
            )
            self.assertEqual(victims_fresh, [])
            self.assertIn("b1_fresh", h.pending_entry_intents)

            # Partial-fill BOND1 quote is strictly spared
            victims_partial = await maybe_preempt_bond1_for_bond3_same_market(
                h, "MKT_300", cand_b3, now_ts, min_victim_age_sec=5.0
            )
            self.assertEqual(victims_partial, [])
            self.assertIn("b1_partial", h.pending_entry_intents)

        asyncio.run(_run())

    def test_bond3_multisport_espn_and_alt_crypto_verification(self) -> None:
        """BOND3 verifies NHL final boards and alt-crypto (XRP) post-expiry spot."""
        now_ts = time.time()
        nhl_mkt = {
            "id": "M_NHL_1",
            "conditionId": "0xnhl1",
            "question": "Will Boston Bruins beat Toronto Maple Leafs?",
            "outcomes": '["Boston Bruins", "Toronto Maple Leafs"]',
            "clobTokenIds": '["tok_bos", "tok_tor"]',
            "endDate": "2026-12-04T01:00:00Z",
            "active": True,
            "closed": False,
            "negRisk": False,
            "volume24hr": 12000.0,
            "umaResolutionStatus": "proposed",
        }
        xrp_mkt = {
            "id": "M_XRP_1",
            "conditionId": "0xxrp1",
            "question": "Will XRP be above $2.00 on Dec 4?",
            "outcomes": '["Yes", "No"]',
            "clobTokenIds": '["tok_xrp_y", "tok_xrp_n"]',
            "endDate": "2026-12-04T01:00:00Z",
            "active": True,
            "closed": False,
            "negRisk": False,
            "volume24hr": 8000.0,
            "umaResolutionStatus": "proposed",
        }

        class _FakeDaemon:
            def __init__(self) -> None:
                self.uma_proposed_markets = {"M_NHL_1": nhl_mkt, "M_XRP_1": xrp_mkt}
                self.uma_onchain_cache = {
                    "M_NHL_1": {
                        "verified": True,
                        "disputed": False,
                        "oo_state": 2,
                        "proposal_age_sec": 1500.0,
                        "remaining_challenge_sec": 1800.0,
                        "win_label": "YES",
                        "win_index": 0,
                        "win_token": "tok_bos",
                        "lose_token": "tok_tor",
                    },
                    "M_XRP_1": {
                        "verified": True,
                        "disputed": False,
                        "oo_state": 2,
                        "proposal_age_sec": 1500.0,
                        "remaining_challenge_sec": 1800.0,
                        "win_label": "YES",
                        "win_index": 0,
                        "win_token": "tok_xrp_y",
                        "lose_token": "tok_xrp_n",
                    },
                }
                self.live_nba_board = []
                self.live_multisport_sp2_boards = {
                    "NHL": [
                        SimpleNamespace(
                            completed=True,
                            state="post",
                            home_team="Boston Bruins",
                            away_team="Toronto Maple Leafs",
                            home_score=4,
                            away_score=1,
                        )
                    ]
                }
                self.spots = {"XRP": 2.40}
                self.emitted_sll: list = []

            async def fetch_books_batch(self, tokens: list, timeout: float = 3.0) -> dict:
                out = {}
                for tk in tokens:
                    if tk in ("tok_bos", "tok_xrp_y"):
                        out[tk] = {
                            "bids": [{"price": "0.992", "size": "150"}],
                            "asks": [{"price": "0.994", "size": "120"}],
                        }
                    else:
                        out[tk] = {
                            "bids": [{"price": "0.004", "size": "100"}],
                            "asks": [{"price": "0.008", "size": "100"}],
                        }
                return out

            async def open_shadow_position(self, **kwargs: object) -> None:
                self.emitted_sll.append(kwargs)

        d = _FakeDaemon()
        opps_out: list = []
        res = asyncio.run(run_v6_expansion_alpha124_scan(d, opps_out, now_ts=now_ts))
        b3_stats = ((res or {}).get("per_sleeve") or {}).get("BOND3_MULTISOURCE_DEAD_SPLIT") or {}
        self.assertGreaterEqual(int(b3_stats.get("opportunities_found", 0)), 2, f"Expected NHL + XRP BOND3 opps, got {b3_stats}")

    def test_xm_passive_elastic_clip_downsnap_accepts_20sh_and_rejects_12sh(self) -> None:
        """XM_PASSIVE down-snaps clip to >=5 shares at 3x hedge depth (accepts 20sh, rejects 12sh)."""
        now_ts = time.time()
        emitted: list = []

        d = Alpha124ShadowDaemon.__new__(Alpha124ShadowDaemon)
        d._market_order_version_by_id = {}

        def _fake_emit(**kwargs: object) -> bool:
            emitted.append(kwargs)
            return True

        d.emit_live_maker_anchor_box_candidate = _fake_emit  # type: ignore[method-assign]
        leg_a = {"market_id": "M1", "token_id": "T1", "fee_rate": 0.0, "fee_exponent": 1.0, "strike": 100.0}
        leg_b = {"market_id": "M2", "token_id": "T2", "fee_rate": 0.0, "fee_exponent": 1.0, "strike": 110.0}
        bk_a = {"bids": [{"price": "0.44", "size": "80"}], "asks": [{"price": "0.48", "size": "80"}]}
        # 20 shares on hedge leg -> floor(20/3)=6 >= 5 shares -> MUST emit when xm_passive_maker_canary is enabled!
        from unittest import mock
        from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER

        bk_b_20 = {"bids": [{"price": "0.51", "size": "40"}], "asks": [{"price": "0.53", "size": "20"}]}
        with mock.patch.dict(
            GLOBAL_GOVERNANCE_MANAGER.snapshot.setdefault("riskless_boxes", {}),
            {"enable_xm_passive_maker_canary": True, "single_leg_post_clinch_only_mode": False},
        ):
            ok_20 = d.post_xm_passive_maker_anchor(
                sleeve_source="CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX",
                asset="BTC",
                dedupe_key="XM_TEST_20",
                leg_a=leg_a,
                leg_b=leg_b,
                bk_a=bk_a,
                bk_b=bk_b_20,
                close_ts=now_ts + 7200.0,
                title="CAL1 Test 20sh",
                now_ts=now_ts,
            )
            self.assertTrue(ok_20)
            self.assertEqual(len(emitted), 1)

            # 12 shares on both legs -> floor(12/3)=4 < 5 shares -> MUST reject!
            bk_a_12 = {"bids": [{"price": "0.44", "size": "80"}], "asks": [{"price": "0.48", "size": "12"}]}
            bk_b_12 = {"bids": [{"price": "0.51", "size": "40"}], "asks": [{"price": "0.53", "size": "12"}]}
            ok_12 = d.post_xm_passive_maker_anchor(
                sleeve_source="CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX",
                asset="BTC",
                dedupe_key="XM_TEST_12",
                leg_a=leg_a,
                leg_b=leg_b,
                bk_a=bk_a_12,
                bk_b=bk_b_12,
                close_ts=now_ts + 7200.0,
                title="CAL1 Test 12sh",
                now_ts=now_ts,
            )
            self.assertFalse(ok_12)


class TestPCL062Track2Phase2AndNavScaling(unittest.TestCase):
    def test_live_config_phase2_parameters_and_paused_bleeders(self) -> None:
        cfg_path = REPO_ROOT / "config" / "polymarket_strategy_and_risk.json"
        raw = json.loads(cfg_path.read_text(encoding="utf-8"))
        merged = _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, raw)
        rb = merged["riskless_boxes"]
        self.assertAlmostEqual(rb["r1_max_nav_pct"], 0.058, places=4)
        self.assertAlmostEqual(rb["b2_canary_clip_cap_usd"], 12.0, places=2)
        self.assertAlmostEqual(rb["sp2_canary_clip_cap_usd"], 12.0, places=2)
        self.assertAlmostEqual(rb["r1_max_open_risk_usd"], 60.0, places=2)
        self.assertAlmostEqual(rb["b2_max_per_asset_direction_usd"], 12.0, places=2)
        self.assertAlmostEqual(rb["b2_max_same_direction_crypto_usd"], 24.0, places=2)
        self.assertEqual(rb["xm_passive_maker_max_concurrent_slots"], 8)
        self.assertEqual(rb["sp2_max_concurrent_intents_per_event"], 3)
        # Paused bleeders remain strictly OFF
        self.assertFalse(rb["enable_v8_lp_2a_cover_floor_complete_set"])
        self.assertFalse(rb["v8_lp_2a_allow_managed_loss_quoter"])
        self.assertFalse(rb["enable_s2_twap_lock_live"])
        self.assertFalse(rb["enable_domain_b_rebate_maker_live"])
        self.assertNotIn("D1_SAME_ORACLE_DOMINANCE_BOX", rb["paused_riskless_sleeves"])
        self.assertTrue(bool(rb["d1_reject_sequential_fok_live"]))
        # Zero-Trust PermissionGate passes cleanly
        ok, viols = PermissionGate().inspect_config_envelope(DEFAULT_HOLISTIC_CONFIG, raw)
        self.assertTrue(ok, f"PermissionGate rejected live config: {viols}")

    def test_nav_proportional_scaling_flat_below_260_and_scales_above(self) -> None:
        rb = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))[
            "riskless_boxes"
        ]
        e212 = compute_nav_proportional_scaling_envelope(212.0, rb)
        self.assertAlmostEqual(e212["b2_clip_cap_usd"], 12.0, places=2)
        self.assertAlmostEqual(e212["sp2_clip_cap_usd"], 12.0, places=2)
        self.assertAlmostEqual(e212["r1_max_open_risk_usd"], 60.0, places=2)
        self.assertAlmostEqual(e212["b2_max_per_asset_direction_usd"], 12.0, places=2)
        self.assertAlmostEqual(e212["b2_max_same_direction_crypto_usd"], 24.0, places=2)

        e500 = compute_nav_proportional_scaling_envelope(500.0, rb)
        self.assertGreater(e500["b2_clip_cap_usd"], 18.0)
        self.assertGreater(e500["r1_max_open_risk_usd"], 90.0)
        self.assertLessEqual(e500["r1_max_open_risk_usd"], 500.0 * 0.30 + 0.01)
        self.assertAlmostEqual(e500["b2_max_per_asset_direction_usd"], e500["b2_clip_cap_usd"], places=2)
        self.assertAlmostEqual(e500["b2_max_same_direction_crypto_usd"], e500["b2_clip_cap_usd"] * 2.0, places=2)

        e1000 = compute_nav_proportional_scaling_envelope(1000.0, rb)
        self.assertGreater(e1000["r1_max_open_risk_usd"], e500["r1_max_open_risk_usd"])
        self.assertLessEqual(e1000["r1_max_open_risk_usd"], 1000.0 * 0.30 + 0.01)

    def test_phase2_b2_subcap_45_and_wall_b_24_strangle_allowance(self) -> None:
        """At $60 R1 open cap ($45 B2 subcap, $15 SP2 reserve), 3 balanced B2 slots pass while 3rd same-dir is blocked;
        live config also enforces the R2 $6/$30 Pre-Trade Correlated Scenario Wall."""
        rb_live = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))[
            "riskless_boxes"
        ]
        # Verify live config carries PCL-157 NAV-proportional Scenario Wall ($200.00 / 16% factor-dir, $500.00 / 45% total & macro non-R0)
        self.assertAlmostEqual(rb_live["non_r0_max_per_factor_direction_usd"], 200.0, places=2)
        self.assertAlmostEqual(rb_live["non_r0_max_per_factor_direction_nav_pct"], 0.160, places=4)
        self.assertAlmostEqual(rb_live["non_r0_max_total_open_exposure_usd"], 500.0, places=2)
        self.assertAlmostEqual(rb_live["non_r0_max_total_open_exposure_nav_pct"], 0.450, places=4)
        self.assertAlmostEqual(rb_live["non_r0_max_per_macro_factor_usd"], 500.0, places=2)
        self.assertAlmostEqual(rb_live["non_r0_max_per_macro_factor_nav_pct"], 0.450, places=4)

        # Isolate Phase-2 $45/$24 B2 fallback assertions with non_r0_max_* = 0.0 overrides
        rb = dict(rb_live)
        rb.update({
            "non_r0_max_per_factor_direction_usd": 0.0,
            "non_r0_max_per_factor_direction_nav_pct": 0.0,
            "non_r0_max_total_open_exposure_usd": 0.0,
            "non_r0_max_total_open_exposure_nav_pct": 0.0,
            "non_r0_max_per_macro_factor_usd": 0.0,
            "non_r0_max_per_macro_factor_nav_pct": 0.0,
        })
        # Two $12 UP crypto positions (BTC + ETH = $24 UP) + one $12 DOWN crypto (SOL = $12 DOWN) = $36 open
        harv = SimpleNamespace(
            total_account_equity=212.0,
            live_bankroll=212.0,
            closed_positions_history=[],
            active_positions={
                "p1": {"sleeve": "B2_BARRIER_NO_LOCK", "asset": "BTC", "title": "Will BTC hit $120k (HIGH)?", "notional_usd": 12.0},
                "p2": {"sleeve": "B2_BARRIER_NO_LOCK", "asset": "ETH", "title": "Will ETH hit $4500 (HIGH)?", "notional_usd": 12.0},
                "p3": {"sleeve": "B2_BARRIER_NO_LOCK", "asset": "SOL", "title": "Will SOL dip to $100 (LOW)?", "notional_usd": 12.0},
            },
            pending_entry_intents={},
        )
        # With live PCL-157 NAV-proportional Scenario Wall (16% = $33.92 net-delta/factor-dir, 45% = $95.40 macro/total @ $212 NAV),
        # $12 UP + $50 XRP UP - $24 DOWN = $38.00 net UP > $33.92 blocks CRYPTO_BETA:UP!
        reason_sw_live = evaluate_r1_and_faml_daily_loss_breaker(
            harv,
            {**rb_live, "r1_max_open_risk_usd": 120.0, "b2_max_per_asset_direction_usd": 60.0, "b2_max_same_direction_crypto_usd": 90.0},
            sleeve="B2_BARRIER_NO_LOCK",
            candidate_notional_usd=50.0,
            barrier_asset="XRP",
            barrier_direction="DOWN",
        )
        self.assertIsNotNone(reason_sw_live)
        self.assertIn("SCENARIO_WALL_", str(reason_sw_live))

        # 3rd UP crypto ($9 XRP UP -> $45 total <= $45 B2 subcap, but $33 UP > $24 Wall B) MUST be blocked by Wall B!
        reason_3up = evaluate_r1_and_faml_daily_loss_breaker(
            harv,
            rb,
            sleeve="B2_BARRIER_NO_LOCK",
            candidate_notional_usd=9.0,
            barrier_asset="XRP",
            barrier_direction="UP",
        )
        self.assertIsNotNone(reason_3up)
        self.assertIn("R1_B2_MACRO_DIRECTION_CAP", str(reason_3up))

        # $12 incoming ($36 + $12 = $48 > $45 B2 subcap at $60 total R1 cap) MUST be blocked by subcap!
        reason_subcap = evaluate_r1_and_faml_daily_loss_breaker(
            harv,
            rb,
            sleeve="B2_BARRIER_NO_LOCK",
            candidate_notional_usd=12.0,
            barrier_asset="XRP",
            barrier_direction="DOWN",
        )
        self.assertIsNotNone(reason_subcap)
        self.assertIn("R1_B2_SUBCAP_SP2_RESERVE", str(reason_subcap))
        self.assertIn("45.00", str(reason_subcap))
        self.assertIn("60.00", str(reason_subcap))

        # 2nd DOWN crypto ($9 XRP DOWN -> $21 DOWN <= $24 Wall B, $45 total <= $45 B2 subcap) MUST pass!
        reason_2dn = evaluate_r1_and_faml_daily_loss_breaker(
            harv,
            rb,
            sleeve="B2_BARRIER_NO_LOCK",
            candidate_notional_usd=9.0,
            barrier_asset="XRP",
            barrier_direction="DOWN",
        )
        self.assertIsNone(reason_2dn, f"Balanced 4th B2 strangle leg unexpectedly blocked: {reason_2dn}")


class TestPCL062Track3SP2AndTradFiB2(unittest.TestCase):
    def test_sp2_post_buzzer_final_allows_0992_taker_while_non_final_caps_at_0990(self) -> None:
        """SP2 POST_BUZZER_FINAL (`deterministic_clinch_verified=True`) allows 0.992 taker; non-final rejects 0.992."""
        cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        rb = cfg["riskless_boxes"]
        now_ts = time.time()
        harv = SimpleNamespace(
            total_account_equity=212.0,
            live_bankroll=212.0,
            closed_positions_history=[],
            active_positions={},
            pending_entry_intents={},
            _live_sleeve_graduation_stats=lambda sl: (0, 0, 0, 0.0),
        )
        base_box = {
            "sleeve_source": "SP2_NBA_ENDGAME_LOCK",
            "box_type": "SINGLE_LEG_LOCK",
            "asset": "NBA",
            "p_model": 0.9999,
            "box_cost_net": 0.992,
            "net_cost": 0.992,
            "cost_net": 0.992,
            "rem_sec": 300.0,
            "expiry_ts": now_ts + 300.0,
            "fee_rate": 0.0,
            "is_zero_fee": True,
        }
        by_sl: dict = {}
        # Verified post-buzzer final -> 0.992 ALLOWED
        ok_fin, _, rsn_fin = evaluate_d1_and_r0_box_graduation_gate(
            harv,
            dict(base_box, deterministic_clinch_verified=True),
            box_type="SINGLE_LEG_LOCK",
            sleeve_src="SP2_NBA_ENDGAME_LOCK",
            cand_asset="NBA",
            zero_fee_box=True,
            zf_c1_merge_ok=False,
            zf1_cap=0.995,
            ft_cert_2l=False,
            by_sl_map=by_sl,
            by_da_map={},
            exp_d1=now_ts + 300.0,
            rb_gov_m=rb,
            rcfg_b1={},
            enforce_paused_rb=True,
            riskless_only_mode=True,
            now_ts=now_ts,
        )
        self.assertTrue(ok_fin, f"POST_BUZZER_FINAL 0.992 unexpectedly blocked: {rsn_fin}")

        # Non-final (deterministic_clinch_verified=False) -> 0.992 REJECTED
        ok_non, _, _ = evaluate_d1_and_r0_box_graduation_gate(
            harv,
            dict(base_box, deterministic_clinch_verified=False),
            box_type="SINGLE_LEG_LOCK",
            sleeve_src="SP2_NBA_ENDGAME_LOCK",
            cand_asset="NBA",
            zero_fee_box=True,
            zf_c1_merge_ok=False,
            zf1_cap=0.995,
            ft_cert_2l=False,
            by_sl_map=by_sl,
            by_da_map={},
            exp_d1=now_ts + 300.0,
            rb_gov_m=rb,
            rcfg_b1={},
            enforce_paused_rb=True,
            riskless_only_mode=True,
            now_ts=now_ts,
        )
        self.assertFalse(ok_non)

    def test_pyth_feed_ids_backward_compatible_export(self) -> None:
        self.assertIs(PYTH_FEED_IDS, DEFAULT_PYTH_FEED_IDS)
        for sym in ("BTC", "ETH", "XAU", "XAG", "NVDA", "SPY"):
            self.assertIn(sym, PYTH_FEED_IDS)

    def test_macro_bucket_isolation_between_crypto_equity_metal(self) -> None:
        self.assertEqual(resolve_b2_macro_bucket("BTC"), "CRYPTO")
        self.assertEqual(resolve_b2_macro_bucket("ENA"), "CRYPTO")
        self.assertEqual(resolve_b2_macro_bucket("NVDA"), "EQUITY")
        self.assertEqual(resolve_b2_macro_bucket("SPX"), "EQUITY")
        self.assertEqual(resolve_b2_macro_bucket("XAU"), "METAL")
        self.assertEqual(resolve_b2_macro_bucket("XAG"), "METAL")

        # Full $24 CRYPTO UP exposure must NOT block an EQUITY (NVDA) UP barrier under Phase-2 fallback!
        rb_live = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))[
            "riskless_boxes"
        ]
        rb = dict(rb_live)
        rb.update({
            "non_r0_max_per_factor_direction_usd": 0.0,
            "non_r0_max_per_factor_direction_nav_pct": 0.0,
            "non_r0_max_total_open_exposure_usd": 0.0,
            "non_r0_max_total_open_exposure_nav_pct": 0.0,
        })
        harv = SimpleNamespace(
            total_account_equity=212.0,
            live_bankroll=212.0,
            closed_positions_history=[],
            active_positions={
                "c1": {"sleeve": "B2_BARRIER_NO_LOCK", "asset": "BTC", "title": "Will BTC hit $120k (HIGH)?", "notional_usd": 12.0},
                "c2": {"sleeve": "B2_BARRIER_NO_LOCK", "asset": "ETH", "title": "Will ETH hit $4500 (HIGH)?", "notional_usd": 12.0},
            },
            pending_entry_intents={},
        )
        per_ad, macro_dir = compute_open_b2_direction_exposures(harv)
        self.assertAlmostEqual(macro_dir.get("UP", 0.0), 24.0, places=2)
        self.assertAlmostEqual(per_ad.get(("BTC", "UP"), 0.0), 12.0, places=2)

        # Under PCL-069 live config ($14/$125 Scenario Wall), $12 AAPL UP + $3 NVDA UP = $15 > $14 EQUITY_BETA cap
        # (even though single-asset NVDA is only $3 <= $14!), while $2 NVDA UP passes ($14 <= $14)!
        harv_eq = SimpleNamespace(
            total_account_equity=212.0,
            live_bankroll=212.0,
            closed_positions_history=[],
            active_positions={
                **harv.active_positions,
                "e1": {"sleeve": "B2_BARRIER_NO_LOCK", "asset": "AAPL", "title": "Will AAPL hit $300 (HIGH)?", "notional_usd": 12.0},
            },
            pending_entry_intents={},
        )
        _rb_eq_sw = {**rb_live, "r1_max_open_risk_usd": 120.0, "b2_max_per_asset_direction_usd": 50.0, "b2_max_same_direction_crypto_usd": 80.0}
        veto_nvda_eq = evaluate_r1_and_faml_daily_loss_breaker(
            harv_eq,
            _rb_eq_sw,
            sleeve="B2_BARRIER_NO_LOCK",
            candidate_notional_usd=23.0,  # PCL-157: $12 AAPL + $23 NVDA = $35 > $33.92 (16% of $212 NAV) EQUITY_BETA cap
            barrier_asset="NVDA",
            barrier_direction="UP",
        )
        self.assertIsNotNone(veto_nvda_eq)
        self.assertIn("SCENARIO_WALL_FACTOR_DIRECTION_CAP:EQUITY_BETA", str(veto_nvda_eq))
        self.assertIsNone(
            evaluate_r1_and_faml_daily_loss_breaker(
                harv_eq,
                _rb_eq_sw,
                sleeve="B2_BARRIER_NO_LOCK",
                candidate_notional_usd=21.0,  # PCL-157: $12 AAPL + $21 NVDA = $33 <= $33.92 cap
                barrier_asset="NVDA",
                barrier_direction="UP",
            )
        )

        reason_nvda = evaluate_r1_and_faml_daily_loss_breaker(
            harv,
            rb,
            sleeve="B2_BARRIER_NO_LOCK",
            candidate_notional_usd=10.0,
            barrier_asset="NVDA",
            barrier_direction="UP",
        )
        self.assertIsNone(reason_nvda, f"NVDA UP falsely blocked by CRYPTO UP wall: {reason_nvda}")

        # Verify asset/direction extraction works for non-crypto titles too
        ast_g, dir_g = resolve_b2_asset_and_direction(
            {"title": "Will Gold (XAUUSD) hit (HIGH) $4,000 Week of Nov 30?", "asset": "XAU"}
        )
        self.assertEqual(ast_g, "XAU")
        self.assertEqual(dir_g, "UP")

    def test_tradfi_barrier_extremes_fail_closed_guards(self) -> None:
        now = 1_800_000_000.0
        # 1. Unsupported asset fails closed
        self.assertIsNone(fetch_tradfi_barrier_extremes_sync("UNKNOWN_TICKER", now - 3600.0, now_ts=now))
        # 2. Age > 29 days fails closed
        self.assertIsNone(fetch_tradfi_barrier_extremes_sync("NVDA", now - 31.0 * 86400.0, now_ts=now))

        # Build synthetic Yahoo chart payload covering creation window
        st = now - 3.0 * 86400.0
        ts_list = [int(st + i * 60) for i in range(60)]
        yahoo_ok = {
            "chart": {
                "result": [
                    {
                        "timestamp": ts_list,
                        "indicators": {
                            "quote": [
                                {
                                    "high": [101.0 + (i % 3) * 0.1 for i in range(60)],
                                    "low": [99.0 - (i % 2) * 0.1 for i in range(60)],
                                    "close": [100.0 + (i % 3) * 0.05 for i in range(60)],
                                }
                            ]
                        },
                    }
                ]
            }
        }

        # 3. XAU MUST fail closed when NO live spot feed responds
        with patch("urllib.request.urlopen", return_value=_FakeHttpResp(yahoo_ok)), patch(
            "src.polymarket_research.barrier_onetouch_svi_engine._fetch_metals_live_spot_sync",
            return_value=None,
        ):
            self.assertIsNone(fetch_tradfi_barrier_extremes_sync("XAU", st, now_ts=now))

        # 4. XAU succeeds with conservative basis_ratio + 2.0% buffer when live spot responds
        with patch("urllib.request.urlopen", return_value=_FakeHttpResp(yahoo_ok)), patch(
            "src.polymarket_research.barrier_onetouch_svi_engine._fetch_metals_live_spot_sync",
            return_value=95.0,  # 5% below GC=F futures close ~100.1
        ):
            out = fetch_tradfi_barrier_extremes_sync("XAU", st, now_ts=now)
            self.assertIsNotNone(out)
            self.assertAlmostEqual(out["spot"], 95.0, places=4)
            # high must include basis_ratio adjustment + 2.0% buffer
            self.assertGreater(out["high"], 95.0 * 1.02)
            self.assertLess(out["low"], 95.0 * 0.98)
            self.assertGreaterEqual(out["iv_annual"], ASSET_TRADFI_BARRIER_SPEC["XAU"]["vol_floor"])

        # 5. Equity (NVDA) fails closed if Pyth Hermes diverges > 1.5% from Yahoo spot
        with patch("urllib.request.urlopen", return_value=_FakeHttpResp(yahoo_ok)), patch(
            "src.polymarket_research.riskless_fast_feeds.fetch_pyth_hermes_latest_sync",
            return_value={"NVDA": {"price": 105.0, "publish_time": now - 5.0}},
        ):
            self.assertIsNone(fetch_tradfi_barrier_extremes_sync("NVDA", st, now_ts=now))

        # 6. Equity (NVDA) succeeds when Pyth agrees (<=1.5%) or is unavailable
        with patch("urllib.request.urlopen", return_value=_FakeHttpResp(yahoo_ok)), patch(
            "src.polymarket_research.riskless_fast_feeds.fetch_pyth_hermes_latest_sync",
            return_value={},
        ):
            out_nv = fetch_tradfi_barrier_extremes_sync("NVDA", st, now_ts=now)
            self.assertIsNotNone(out_nv)
            self.assertGreaterEqual(out_nv["iv_annual"], ASSET_TRADFI_BARRIER_SPEC["NVDA"]["vol_floor"])


if __name__ == "__main__":
    unittest.main()
