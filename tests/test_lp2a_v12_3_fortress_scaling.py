"""
Dominus v12.3 — LP_2A Fortress Volume-Armor, Freshness/Liquidity Defense & KKT 8-Slot Scaling Test Suite:
  1. Step 3 KKT Sweet-Spot Scaling config parity (`8` slots / `75%` NAV, `$25` slot cap, `$1.00` scratch cap,
     `defensive_behind_l1_ticks=1`, `300sh` wall, weather blocked) & governance validator pass.
  2. Fortress Volume-Armor ratio, bounded multiplier, and `dynamic_p_fill_scratch`:
     - Dead-calm `CLASS_B` Fortresses (`Eggs` `$4/d`, `General Mills` `$9/d`) outrank high-vol headlines
       (`Netanyahu` `$25k/d`, `Riemann` `$101k/d`) while massive `5,000+`-sh wall mega-pools are NOT banned.
     - Legacy backward compatibility when `min_bid_wall_3c_shares=None`.
  3. Live `mkt=7212482` (`-$5.34`) defense:
     - Weekly pop-culture chart patterns (`#2 song this week`, `top song`, `apple music`, `hot 100`, etc.) blocked.
     - Structural `<24h` fresh-market & `<$800` / `<$1,500` short-TTE liquidity gates in `strict_calm_mode` + LKG purge.
  4. `allocate_concave_lp2a_portfolio` v12.3 KKT audit & bugfixes:
     - Positive-floor (`fl_ps >= 0`) adverse-sweep cost floor so `dynamic_p_fill_scratch` penalizes headline/thin risk.
     - Shared `event_id` `D-007` 15% per-event cap across sibling brackets with `cluster_key=""`.
     - 8-slot / 75% NAV packing vs 6-slot / 60% NAV lift, `prune_cap` expansion, `existing_slots_used`, 1-for-2 backfill,
       and strict `max_scratch_usd=0.0` enforcement.
     - Full `NaN`/`inf`/degenerate-book/crossed-book/bad-string crash immunity.
  5. `full_throttle_pipeline.py` bugfixes:
     - `volume24hr == 0.0` NOT clobbered by lifetime `volumeNum` fallback!
     - `fortress_armor_ratio`, `dynamic_p_fill_scratch`, `market_liquidity_usd`, `market_age_hours` exported + LKG backfill.
     - `max_candidates=35` / `max_payload_bytes=65_536` honored without silent clipping to 25 / 49 KB.
     - `_fetch_supplementary_top_lp2a_reward_markets` calm-volume priority & early thin-liquidity screen.
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

import copy
import json
import math
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src.polymarket_research.detectors_microstructure_and_portfolio import BookLevel, FeeScheduleSpec
from src.polymarket_research.full_throttle_pipeline import (
    InstrumentOrderBook,
    PeerModuleBridge,
    _fetch_supplementary_top_lp2a_reward_markets,
)
from src.polymarket_research.holistic_strategy_governance import (
    DEFAULT_HOLISTIC_CONFIG,
    _deep_merge_validated,
)
from src.polymarket_research.v8_profit_maximization_engines import (
    V8NormalizedBook,
    allocate_concave_lp2a_portfolio,
    classify_lp2a_catalyst_and_cluster,
    compute_lp2a_composite_rank_score,
    compute_lp2a_dynamic_p_fill_scratch,
    compute_lp2a_fortress_armor_multiplier,
    compute_lp2a_fortress_armor_ratio,
    evaluate_lp_reward_and_rebate_market,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
STRATEGY_CFG_PATH = REPO_ROOT / "config/polymarket_strategy_and_risk.json"


def _mk_bk(tok: str, bids, asks, tick: float = 0.01) -> V8NormalizedBook:
    return V8NormalizedBook(
        token_id=tok,
        bids=tuple((float(p), float(s)) for p, s in bids),
        asks=tuple((float(p), float(s)) for p, s in asks),
        tick_size=tick,
    )


class TestLP2Av123FortressScaling(unittest.TestCase):
    def test_01_step3_kkt_sweet_spot_config_and_hard_safety_invariants(self) -> None:
        cfg = json.loads(STRATEGY_CFG_PATH.read_text(encoding="utf-8"))
        rb = cfg["riskless_boxes"]
        def_rb = DEFAULT_HOLISTIC_CONFIG["riskless_boxes"]
        self.assertEqual(set(rb.keys()), set(def_rb.keys()))

        merged = _deep_merge_validated(copy.deepcopy(DEFAULT_HOLISTIC_CONFIG), cfg)
        m_rb = merged["riskless_boxes"]

        # Step 3 KKT Sweet-Spot Scaling: 8 slots / 75% NAV
        self.assertEqual(int(m_rb["v8_lp_2a_max_concurrent_slots"]), 8)
        self.assertAlmostEqual(float(m_rb["v8_lp_2a_max_total_nav_pct"]), 0.75, places=4)

        # Hard v12.2 Fortress safety invariants strictly preserved
        self.assertTrue(bool(merged["directional"]["riskless_only_mode"]))
        self.assertAlmostEqual(float(m_rb["v8_lp_2a_max_slot_usd"]), 25.0, places=2)
        self.assertEqual(int(m_rb["v8_lp_2a_defensive_behind_l1_ticks"]), 1)
        self.assertGreaterEqual(float(m_rb["v8_lp_2a_min_bid_wall_3c_shares"]), 300.0)
        self.assertTrue(bool(m_rb["v8_lp_2a_block_weather_markets"]))
        self.assertAlmostEqual(float(m_rb["v8_lp_2a_max_scratch_loss_usd"]), 1.00, places=2)
        self.assertAlmostEqual(float(m_rb["v8_lp_2a_max_cluster_nav_pct"]), 0.15, places=4)
        self.assertEqual(str(m_rb["v8_lp_2a_quote_mode"]), "DUAL_BUY")

    def test_02_fortress_armor_ratio_multiplier_and_dynamic_p_fill_ranking_lift(self) -> None:
        # Ultra-calm Fortresses vs high-turnover headlines vs mega-wall vs thin trap
        r_eggs = compute_lp2a_fortress_armor_ratio(1227.1, 4.2)
        r_gmills = compute_lp2a_fortress_armor_ratio(551.5, 9.4)
        r_iran_mega = compute_lp2a_fortress_armor_ratio(10278.4, 21742.0)
        r_netanyahu = compute_lp2a_fortress_armor_ratio(2979.4, 25171.1)
        r_riemann = compute_lp2a_fortress_armor_ratio(8941.5, 100776.5)
        r_thin_trap = compute_lp2a_fortress_armor_ratio(350.0, 80000.0)

        self.assertGreater(r_eggs, 10.0)
        self.assertGreater(r_gmills, 5.0)
        self.assertGreater(r_iran_mega, 0.40)
        self.assertLess(r_netanyahu, 0.15)
        self.assertLess(r_riemann, 0.10)
        self.assertLess(r_thin_trap, 0.01)

        # Multiplier bounds: calm lifted up to 1.30x, mega-wall >= 0.72x (never banned), thin trap dampened
        m_eggs = compute_lp2a_fortress_armor_multiplier(1227.1, 4.2)
        m_net = compute_lp2a_fortress_armor_multiplier(2979.4, 25171.1)
        m_riemann = compute_lp2a_fortress_armor_multiplier(8941.5, 100776.5)
        m_thin = compute_lp2a_fortress_armor_multiplier(350.0, 80000.0)
        self.assertGreater(m_eggs, 1.25)
        self.assertLessEqual(m_eggs, 1.30)
        self.assertGreater(m_eggs, m_net * 1.55)
        self.assertGreaterEqual(m_riemann, 0.72)  # 8,941sh mega-wall NOT banned!
        self.assertLess(m_thin, m_riemann)

        # Dynamic scratch hazard strictly orders calm < mega-wall < high-vol headline < thin trap
        p_eggs = compute_lp2a_dynamic_p_fill_scratch(min_bid_wall_3c_shares=1227.1, volume_24hr=4.2)
        p_gmills = compute_lp2a_dynamic_p_fill_scratch(min_bid_wall_3c_shares=551.5, volume_24hr=9.4)
        p_iran = compute_lp2a_dynamic_p_fill_scratch(min_bid_wall_3c_shares=10278.4, volume_24hr=21742.0)
        p_net = compute_lp2a_dynamic_p_fill_scratch(min_bid_wall_3c_shares=2979.4, volume_24hr=25171.1)
        p_riem = compute_lp2a_dynamic_p_fill_scratch(min_bid_wall_3c_shares=8941.5, volume_24hr=100776.5)
        p_thin = compute_lp2a_dynamic_p_fill_scratch(min_bid_wall_3c_shares=350.0, volume_24hr=80000.0)
        p_7212482 = compute_lp2a_dynamic_p_fill_scratch(
            min_bid_wall_3c_shares=350.0,
            volume_24hr=549.5,
            tte_hours=72.0,
            market_liquidity_usd=451.0,
            market_age_hours=6.0,
        )
        self.assertLessEqual(p_eggs, 0.025)
        self.assertLess(p_eggs, p_gmills)
        self.assertLess(p_gmills, p_iran)
        self.assertLess(p_iran, p_net)
        self.assertLess(p_net, p_riem)
        self.assertLess(p_riem, p_thin)
        self.assertAlmostEqual(p_thin, 0.45, places=4)
        self.assertGreater(p_7212482, 0.22)

        # Equal yield: calm Fortress (`Eggs`) strictly outranks `$100k/d` headline (`Riemann`)
        sc_calm = compute_lp2a_composite_rank_score(
            scaled_daily_lp_plus_hold_usd=3.0,
            daily_pool_usd=100.0,
            holding_reward_usd_per_day=0.0,
            volume_24hr=4.2,
            worst_case_single_fill_pnl_per_share=0.008,
            min_bid_wall_3c_shares=1227.0,
            midpoint=0.45,
        )
        sc_headline = compute_lp2a_composite_rank_score(
            scaled_daily_lp_plus_hold_usd=3.0,
            daily_pool_usd=100.0,
            holding_reward_usd_per_day=0.0,
            volume_24hr=100776.5,
            worst_case_single_fill_pnl_per_share=0.008,
            min_bid_wall_3c_shares=8941.5,
            midpoint=0.45,
        )
        self.assertGreater(sc_calm, sc_headline * 1.6)
        self.assertGreater(sc_headline, 0.0)

        # Legacy caller omitting `min_bid_wall_3c_shares` preserves `armor_mult == 1.0`
        self.assertEqual(compute_lp2a_fortress_armor_multiplier(None, 50000.0), 1.0)

    def test_03_evaluate_lp_market_exposes_fortress_telemetry_and_rejects_degenerate_books(self) -> None:
        fee0 = FeeScheduleSpec(fee_type="zero", fees_enabled=False, rate=0.0, exponent=1.0)
        yb = _mk_bk("Y", [(0.49, 400.0), (0.48, 800.0)], [(0.51, 400.0), (0.52, 800.0)])
        nb = _mk_bk("N", [(0.49, 400.0), (0.48, 800.0)], [(0.51, 400.0), (0.52, 800.0)])

        ev_calm = evaluate_lp_reward_and_rebate_market(
            market_id="M_CALM",
            condition_id="0xCALM",
            yes_book=yb,
            no_book=nb,
            fee_spec=fee0,
            daily_pool_usd=100.0,
            rewards_min_size=20.0,
            rewards_max_spread_cents=5.5,
            volume_24hr=10.0,
            min_live_cover_floor_per_share=-0.008,
            enable_tight_qmin_offset=True,
            quote_mode="DUAL_BUY",
            defensive_behind_l1_ticks=1,
            market_liquidity_usd=4500.0,
            market_age_hours=240.0,
            tte_hours=400.0,
        )
        ev_hot = evaluate_lp_reward_and_rebate_market(
            market_id="M_HOT",
            condition_id="0xHOT",
            yes_book=yb,
            no_book=nb,
            fee_spec=fee0,
            daily_pool_usd=100.0,
            rewards_min_size=20.0,
            rewards_max_spread_cents=5.5,
            volume_24hr=100_000.0,
            min_live_cover_floor_per_share=-0.008,
            enable_tight_qmin_offset=True,
            quote_mode="DUAL_BUY",
            defensive_behind_l1_ticks=1,
            market_liquidity_usd=4500.0,
            market_age_hours=240.0,
            tte_hours=400.0,
        )
        self.assertIsNotNone(ev_calm)
        self.assertIsNotNone(ev_hot)
        self.assertGreater(ev_calm.fortress_armor_ratio, 10.0)
        self.assertLess(ev_hot.fortress_armor_ratio, 0.02)
        self.assertLess(ev_calm.dynamic_p_fill_scratch, 0.03)
        self.assertGreater(ev_hot.dynamic_p_fill_scratch, 0.30)
        self.assertGreater(ev_calm.composite_rank_score, ev_hot.composite_rank_score * 1.5)
        self.assertEqual(ev_calm.market_liquidity_usd, 4500.0)
        self.assertEqual(ev_calm.market_age_hours, 240.0)

        # Degenerate NaN / inf / crossed-book inputs MUST return None cleanly without crashing
        for bad_pool, bad_sp, bad_min in (
            (float("nan"), 5.0, 20.0),
            (float("inf"), 5.0, 20.0),
            (100.0, float("nan"), 20.0),
            (100.0, 5.0, float("nan")),
        ):
            self.assertIsNone(
                evaluate_lp_reward_and_rebate_market(
                    market_id="M_BAD",
                    condition_id="0xBAD",
                    yes_book=yb,
                    no_book=nb,
                    fee_spec=fee0,
                    daily_pool_usd=bad_pool,
                    rewards_min_size=bad_min,
                    rewards_max_spread_cents=bad_sp,
                )
            )
        crossed_y = _mk_bk("YC", [(0.55, 500.0)], [(0.50, 500.0)])
        self.assertIsNone(
            evaluate_lp_reward_and_rebate_market(
                market_id="M_CROSS",
                condition_id="0xCROSS",
                yes_book=crossed_y,
                no_book=nb,
                fee_spec=fee0,
                daily_pool_usd=100.0,
                rewards_min_size=20.0,
                rewards_max_spread_cents=5.0,
            )
        )

    def test_04_7212482_weekly_chart_catalyst_and_fresh_thin_liquidity_gates(self) -> None:
        # Weekly pop-culture chart cliffs blocked in strict_calm_mode
        for q, sl in (
            ('Will "Flower In A Hurricane" be the #2 song this week?', "flower-in-a-hurricane-2-song-this-week"),
            ("Will Drake have the #1 song on Apple Music?", "drake-1-song-apple-music"),
            ("Will Wicked be the #1 movie this week?", "wicked-1-movie-this-week"),
            ("Will Stranger Things be the #1 show this week?", "stranger-things-1-show"),
            ("Will Sabrina Carpenter hit #1 on Hot 100?", "sabrina-hot-100"),
        ):
            blk, rsn, _ = classify_lp2a_catalyst_and_cluster(q, sl, strict_calm_mode=True, block_weather_markets=True)
            self.assertTrue(blk, f"Expected chart cliff BLOCKED for {q}, got {rsn}")

        # Healthy calm Fortresses remain allowed (macro inflation now properly blocked under CAT_MACRO_INFLATION)
        blk_inf, rsn_inf, _ = classify_lp2a_catalyst_and_cluster(
            "Will Mexico's 2026 Annual Inflation be between 3.50% and 4.00%?",
            "mexico-2026-inflation",
            strict_calm_mode=True,
            block_weather_markets=True,
        )
        self.assertTrue(blk_inf)
        self.assertIn("CAT_MACRO_INFLATION", str(rsn_inf))
        for q, sl in (
            ("Will a dozen eggs cost between $2.30 and $2.40 in November?", "dozen-eggs-230-240"),
            ("Will General Mills Q2 organic net sales growth beat consensus?", "general-mills-q2-organic"),
            ("Will Carlos Alcaraz win the 2027 Australian Open?", "carlos-alcaraz-2027-ao"),
        ):
            blk, rsn, _ = classify_lp2a_catalyst_and_cluster(q, sl, strict_calm_mode=True, block_weather_markets=True)
            self.assertFalse(blk, f"Expected calm Fortress ALLOWED for {q}, got {rsn}")

        # Exporter enforces structural <24h fresh-market & <$800 / <$1500 thin-liquidity gates + volume24hr==0.0 fix
        now_f = 1_795_600_000.0  # ~2026-11-25 09:46:40Z
        from datetime import datetime, timezone

        def _iso(ts: float) -> str:
            return datetime.fromtimestamp(ts, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

        def _mk_ev(mid: str, q: str, yt: str, nt: str, **extra):
            m = {
                "id": mid,
                "conditionId": f"0x{mid}",
                "question": q,
                "slug": f"slug-{mid.lower()}",
                "clobTokenIds": json.dumps([yt, nt]),
                "outcomes": json.dumps(["Yes", "No"]),
                "active": True,
                "closed": False,
                "enableOrderBook": True,
                "endDate": _iso(now_f + 86400.0 * 14.0),
                "startDate": _iso(now_f - 86400.0 * 10.0),
                "liquidityNum": 5000.0,
                "volume24hr": 50.0,
                "rewardsMinSize": 20.0,
                "rewardsMaxSpread": 6.5,
                "clobRewards": [{"rewardsDailyRate": 80.0}],
                "orderPriceMinTickSize": 0.01,
            }
            m.update(extra)
            return {"id": f"EV_{mid}", "title": q, "markets": [m]}

        events = [
            # 1. Exact 7212482-style thin liquidity ($451) + brand-new (4h old) EVEN WITHOUT chart keywords!
            _mk_ev("M_THIN_LIQ", "Will generic benign market A resolve yes?", "Y1", "N1", liquidityNum=451.0, startDate=_iso(now_f - 3600.0 * 4.0), endDate=_iso(now_f + 86400.0 * 3.0)),
            # 2. Brand-new <24h market (6h old) with $2,000 liquidity and normal 450sh wall -> blocked
            _mk_ev("M_FRESH_6H", "Will generic benign market B resolve yes?", "Y2", "N2", liquidityNum=2000.0, startDate=_iso(now_f - 3600.0 * 6.0)),
            # 3. 36h old (<48h) + short 72h TTE (<120h) binary catalyst -> blocked
            _mk_ev("M_FRESH_36H_SHORT", "Will generic benign market C resolve yes?", "Y3", "N3", liquidityNum=2000.0, startDate=_iso(now_f - 3600.0 * 36.0), endDate=_iso(now_f + 86400.0 * 3.0)),
            # 4. Dead-calm seasoned Fortress with explicit volume24hr=0.0 & huge lifetime volumeNum=250000 -> MUST keep volume_24hr=0.0!
            _mk_ev("M_CALM_ZERO_VOL", "Will a dozen eggs cost between $2.30 and $2.40?", "Y4", "N4", volume24hr=0.0, volumeNum=250000.0, liquidityNum=4500.0),
            # 5. High-turnover headline market ($100k/d) with only 600sh wall (armor=0.006 < 0.015) -> blocked by v12.5 Fortress armor!
            _mk_ev("M_HEADLINE_100K", "Will AI solve the Riemann Hypothesis in 2026?", "Y5", "N5", volume24hr=100000.0, liquidityNum=50000.0),
            # 6. Moderate-turnover seasoned pool ($2k/d, armor=0.475 >= 0.25) -> exported, ranked strictly BELOW dead-calm Fortress!
            _mk_ev("M_MOD_5K", "Will AI solve the Hodge Conjecture in 2026?", "Y6", "N6", volume24hr=2000.0, liquidityNum=15000.0),
        ]
        deep_b = (BookLevel(price=0.49, size=250.0), BookLevel(price=0.48, size=350.0), BookLevel(price=0.47, size=350.0))
        deep_a = (BookLevel(price=0.51, size=250.0), BookLevel(price=0.52, size=350.0))
        books = {}
        for i in range(1, 7):
            books[f"Y{i}"] = InstrumentOrderBook(instrument_id=f"Y{i}", bids=deep_b, asks=deep_a, min_order_size=5.0, tick_size=0.01, book_timestamp_sec=now_f)
            books[f"N{i}"] = InstrumentOrderBook(instrument_id=f"N{i}", bids=deep_b, asks=deep_a, min_order_size=5.0, tick_size=0.01, book_timestamp_sec=now_f)

        with tempfile.TemporaryDirectory() as tmp:
            out_p = Path(tmp) / "cands.json"
            res = PeerModuleBridge().evaluate_and_export_v8_lp_cover_floor_candidates(
                events,
                books,
                out_path=out_p,
                reconciled_nav_usd=216.19,
                allow_managed_faml=True,
                managed_min_floor_per_share=-0.008,
                strict_calm_mode=True,
                min_entry_midpoint=0.20,
                max_entry_midpoint=0.80,
                enable_tight_qmin_offset=True,
                quote_mode="DUAL_BUY",
                block_weather_markets=True,
                defensive_behind_l1_ticks=1,
                min_bid_wall_3c_shares=300.0,
                now_ts=now_f,
            )
            cands = (res.get("payload") or {}).get("candidates") or []
            mids = [c["market_id"] for c in cands]
            self.assertEqual(mids, ["M_CALM_ZERO_VOL", "M_MOD_5K"], f"Unexpected exported mids: {mids}")
            c_zero, c_hot = cands[0], cands[1]
            # Bugfix check: explicit volume24hr == 0.0 MUST NOT fall back to lifetime volumeNum=250000!
            self.assertEqual(float(c_zero["volume_24hr"]), 0.0)
            self.assertGreater(float(c_zero["fortress_armor_ratio"]), 5.0)
            self.assertLess(float(c_zero["dynamic_p_fill_scratch"]), 0.03)
            self.assertGreater(float(c_hot["dynamic_p_fill_scratch"]), float(c_zero["dynamic_p_fill_scratch"]))
            self.assertGreater(float(c_zero["composite_rank_score"]), float(c_hot["composite_rank_score"]))
            self.assertEqual(c_zero["market_liquidity_usd"], 4500.0)
            self.assertAlmostEqual(float(c_zero["market_age_hours"]), 240.0, delta=1.0)

            # LKG retention purges stale thin-liquidity/fresh entries and backfills missing v12.3 telemetry fields
            prev_doc = json.loads(out_p.read_text(encoding="utf-8"))
            prev_doc["candidates"].append(
                {
                    "market_id": "OLD_7212482_TRAP",
                    "yes_token_id": "Y_OLD_T",
                    "no_token_id": "N_OLD_T",
                    "question": "Generic thin trap",
                    "slug": "generic-thin-trap",
                    "midpoint": 0.50,
                    "yes_bid_wall_3c": 400.0,
                    "no_bid_wall_3c": 400.0,
                    "market_liquidity_usd": 451.0,
                    "market_age_hours": 5.0,
                    "worst_case_single_fill_pnl_per_share": 0.008,
                    "velocity_bps_per_hr": 20.0,
                    "total_yield_usd_per_day": 2.0,
                    "end_ts": now_f + 86400.0 * 3.0,
                }
            )
            legacy_calm = dict(c_zero)
            legacy_calm["market_id"] = "LEGACY_V122_CALM"
            legacy_calm["yes_token_id"] = "Y_LEG"
            legacy_calm["no_token_id"] = "N_LEG"
            legacy_calm.pop("fortress_armor_ratio", None)
            legacy_calm.pop("dynamic_p_fill_scratch", None)
            prev_doc["candidates"].append(legacy_calm)
            out_p.write_text(json.dumps(prev_doc), encoding="utf-8")

            res_lkg = PeerModuleBridge().evaluate_and_export_v8_lp_cover_floor_candidates(
                [],
                {},
                out_path=out_p,
                reconciled_nav_usd=216.19,
                preserve_lkg_on_partial_cycle=True,
                allow_managed_faml=True,
                managed_min_floor_per_share=-0.008,
                strict_calm_mode=True,
                min_entry_midpoint=0.20,
                max_entry_midpoint=0.80,
                enable_tight_qmin_offset=True,
                quote_mode="DUAL_BUY",
                block_weather_markets=True,
                defensive_behind_l1_ticks=1,
                min_bid_wall_3c_shares=300.0,
                now_ts=now_f + 30.0,
            )
            lkg_by_id = {c["market_id"]: c for c in (res_lkg.get("payload") or {}).get("candidates") or []}
            self.assertNotIn("OLD_7212482_TRAP", lkg_by_id)
            self.assertIn("LEGACY_V122_CALM", lkg_by_id)
            self.assertIn("fortress_armor_ratio", lkg_by_id["LEGACY_V122_CALM"])
            self.assertIn("dynamic_p_fill_scratch", lkg_by_id["LEGACY_V122_CALM"])

    def test_05_kkt_positive_floor_adverse_sweep_hazard_and_shared_event_id_d007_cap(self) -> None:
        # 1. Bug #3a fix: Positive-floor (+0.01/sh) calm Fortress MUST beat equal-yield $100k/d headline in KKT!
        pools_armor = [
            {
                "market_id": "HEADLINE_POS_FL",
                "event_id": "EV_H",
                "daily_pool_usd": 80.0,
                "k_eff": 1000.0,
                "rewards_min_size": 20.0,
                "unit_cost_usd": 0.96,
                "worst_case_single_fill_pnl_per_share": 0.010,  # positive static floor!
                "volume_24hr": 100000.0,
                "yes_bid_wall_3c": 2000.0,
                "no_bid_wall_3c": 2000.0,
            },
            {
                "market_id": "CALM_POS_FL",
                "event_id": "EV_C",
                "daily_pool_usd": 80.0,
                "k_eff": 1000.0,
                "rewards_min_size": 20.0,
                "unit_cost_usd": 0.96,
                "worst_case_single_fill_pnl_per_share": 0.010,  # identical static floor & pool!
                "volume_24hr": 10.0,
                "yes_bid_wall_3c": 1200.0,
                "no_bid_wall_3c": 1200.0,
            },
        ]
        res1 = allocate_concave_lp2a_portfolio(
            pools_armor,
            max_slots=1,
            max_slot_usd=25.0,
            max_total_usd=25.0,
            max_cluster_usd=32.43,
            max_scratch_usd=1.00,
        )
        self.assertEqual(res1["slots_allocated"], 1)
        self.assertEqual(res1["allocations"][0]["market_id"], "CALM_POS_FL")
        self.assertGreater(res1["allocations"][0]["expected_scratch_drag_usd_day"], 0.0)
        self.assertGreater(res1["allocations"][0]["fortress_armor_ratio"], 5.0)
        self.assertLess(res1["allocations"][0]["dynamic_p_fill_scratch"], 0.03)

        # 2. Shared event_id D-007 cap with cluster_key="" (live Ornn/Mexico bugfix!):
        #    Two sibling brackets share event_id="EV_ORN" with event_rem_usd=$32.43 (< 2 * $19.20 = $38.40).
        #    KKT MUST pick ONLY the better bracket and fill slot #2 with independent calm market!
        pools_ev = [
            {
                "market_id": "ORN_BRACKET_A",
                "event_id": "EV_ORN",
                "cluster_key": "",
                "event_rem_usd": 32.43,
                "daily_pool_usd": 120.0,
                "k_eff": 600.0,
                "rewards_min_size": 20.0,
                "unit_cost_usd": 0.96,
                "worst_case_single_fill_pnl_per_share": 0.005,
                "volume_24hr": 200.0,
                "yes_bid_wall_3c": 500.0,
                "no_bid_wall_3c": 500.0,
            },
            {
                "market_id": "ORN_BRACKET_B",
                "event_id": "EV_ORN",
                "cluster_key": "",
                "event_rem_usd": 32.43,
                "daily_pool_usd": 100.0,
                "k_eff": 600.0,
                "rewards_min_size": 20.0,
                "unit_cost_usd": 0.96,
                "worst_case_single_fill_pnl_per_share": 0.005,
                "volume_24hr": 200.0,
                "yes_bid_wall_3c": 500.0,
                "no_bid_wall_3c": 500.0,
            },
            {
                "market_id": "INDEP_EGGS",
                "event_id": "EV_EGGS",
                "cluster_key": "",
                "event_rem_usd": 32.43,
                "daily_pool_usd": 60.0,
                "k_eff": 900.0,
                "rewards_min_size": 20.0,
                "unit_cost_usd": 0.96,
                "worst_case_single_fill_pnl_per_share": 0.008,
                "volume_24hr": 4.2,
                "yes_bid_wall_3c": 1200.0,
                "no_bid_wall_3c": 1200.0,
            },
        ]
        res_ev = allocate_concave_lp2a_portfolio(
            pools_ev,
            max_slots=2,
            max_slot_usd=25.0,
            max_total_usd=50.0,
            max_cluster_usd=32.43,
            max_scratch_usd=1.00,
        )
        picked_mids = {a["market_id"] for a in res_ev["allocations"]}
        self.assertEqual(picked_mids, {"ORN_BRACKET_A", "INDEP_EGGS"})

    def test_06_kkt_8_slot_75pct_scaling_existing_slots_backfill_and_nan_safety(self) -> None:
        nav = 216.19
        # 22 pools: 4 sibling pairs (8 pools in 4 events) + 14 diverse calm pools (> legacy prune_cap=14!)
        pools = []
        for g in range(4):
            for s in range(2):
                pools.append(
                    {
                        "market_id": f"SIB_{g}_{s}",
                        "event_id": f"EV_SIB_{g}",
                        "cluster_key": "",
                        "event_rem_usd": nav * 0.15,
                        "daily_pool_usd": 95.0 - g * 5.0 - s * 10.0,
                        "k_eff": 600.0 + g * 80.0,
                        "rewards_min_size": 20.0,
                        "unit_cost_usd": 0.96,
                        "worst_case_single_fill_pnl_per_share": 0.005,
                        "volume_24hr": 300.0,
                        "yes_bid_wall_3c": 500.0,
                        "no_bid_wall_3c": 500.0,
                    }
                )
        for i in range(14):
            pools.append(
                {
                    "market_id": f"CALM_{i}",
                    "event_id": f"EV_CALM_{i}",
                    "cluster_key": f"CL_{i}",
                    "event_rem_usd": nav * 0.15,
                    "daily_pool_usd": 70.0 - i * 2.5,
                    "k_eff": 850.0 + i * 60.0,
                    "rewards_min_size": 20.0,
                    "unit_cost_usd": 0.96,
                    "worst_case_single_fill_pnl_per_share": 0.006,
                    "volume_24hr": 10.0 + i * 25.0,
                    "yes_bid_wall_3c": 900.0,
                    "no_bid_wall_3c": 900.0,
                }
            )
        # Inject degenerate NaN/inf/bad rows to verify zero crashes
        pools.extend(
            [
                {"market_id": "NAN_POOL", "daily_pool_usd": float("nan"), "k_eff": 100.0, "rewards_min_size": 20.0},
                {"market_id": "INF_KEFF", "daily_pool_usd": 100.0, "k_eff": float("inf"), "rewards_min_size": 20.0},
                {"market_id": "NAN_FL", "daily_pool_usd": 50.0, "k_eff": 500.0, "rewards_min_size": float("nan"), "unit_cost_usd": float("nan"), "worst_case_single_fill_pnl_per_share": float("nan"), "max_depth_shares": float("inf")},
            ]
        )

        res6 = allocate_concave_lp2a_portfolio(
            pools,
            max_slots=6,
            max_slot_usd=25.0,
            max_total_usd=nav * 0.60,
            max_cluster_usd=nav * 0.15,
            max_scratch_usd=1.00,
            full_portfolio_budget_usd=nav * 0.60,
        )
        res8 = allocate_concave_lp2a_portfolio(
            pools,
            max_slots=8,
            max_slot_usd=25.0,
            max_total_usd=nav * 0.75,
            max_cluster_usd=nav * 0.15,
            max_scratch_usd=1.00,
            full_portfolio_budget_usd=nav * 0.75,
        )
        self.assertEqual(res6["slots_allocated"], 6)
        # PCL-038: max_slot_usd >= 20.0 lifts fair-share lean cap so top Fortresses get full $25 clips (7 slots at $162.14 budget)
        self.assertEqual(res8["slots_allocated"], 7)
        self.assertLessEqual(res8["total_allocated_usd"], nav * 0.75 + 1e-6)
        self.assertGreater(res8["total_expected_net_usd_day"], res6["total_expected_net_usd_day"] * 1.10)
        # Strictly unique events across all allocated slots (zero D-007 sibling breaches!)
        ev_ids_8 = [a["event_id"] for a in res8["allocations"] if a["event_id"]]
        self.assertEqual(len(ev_ids_8), len(set(ev_ids_8)))
        for a in res8["allocations"]:
            self.assertLessEqual(a["capital_usd"], 25.0 + 1e-6)
            self.assertTrue(math.isfinite(a["expected_net_usd_day"]))

        # When max_slot_usd < 20.0 (e.g. $19.50), fair-share packing fills all 8 unique slots cleanly
        res8_lean = allocate_concave_lp2a_portfolio(
            pools,
            max_slots=8,
            max_slot_usd=19.5,
            max_total_usd=nav * 0.75,
            max_cluster_usd=nav * 0.15,
            max_scratch_usd=1.00,
            full_portfolio_budget_usd=nav * 0.75,
        )
        self.assertEqual(res8_lean["slots_allocated"], 8)
        ev_ids_lean = [a["event_id"] for a in res8_lean["allocations"] if a["event_id"]]
        self.assertEqual(len(ev_ids_lean), len(set(ev_ids_lean)))

        # Partial refill (`existing_slots_used=5` of `8`, `$62` remaining cash) packs remaining 3 slots cleanly
        res_part = allocate_concave_lp2a_portfolio(
            pools,
            max_slots=8,
            max_slot_usd=25.0,
            max_total_usd=62.0,
            max_cluster_usd=nav * 0.15,
            max_scratch_usd=1.00,
            existing_slots_used=5,
            full_portfolio_budget_usd=nav * 0.75,
        )
        self.assertEqual(res_part["slots_allocated"], 3)
        self.assertLessEqual(res_part["total_allocated_usd"], 62.0 + 1e-6)

        # Explicit max_scratch_usd=0.0 blocks negative-floor pools
        res_zero_scr = allocate_concave_lp2a_portfolio(
            [{"market_id": "NEG_FL", "daily_pool_usd": 100.0, "k_eff": 100.0, "rewards_min_size": 20.0, "worst_case_single_fill_pnl_per_share": -0.005}],
            max_slots=4,
            max_slot_usd=25.0,
            max_total_usd=50.0,
            max_scratch_usd=0.0,
        )
        self.assertEqual(res_zero_scr["slots_allocated"], 0)

        # 1-for-2 slot backfill: 1 big qmin=36 pool ($2.50/d) vs 6 smaller qmin=20 pools ($1.80/d each) on $120 budget
        # (max_slots=6, max_slot_usd=40, n_pool=11 -> enters greedy+1-swap+backfill branch!)
        bf_pools = [
            {
                "market_id": "BIG_TRAP",
                "event_id": "EV_BIG",
                "daily_pool_usd": 200.0,
                "k_eff": 2800.0,
                "rewards_min_size": 38.0,
                "unit_cost_usd": 1.0,
                "worst_case_single_fill_pnl_per_share": 0.005,
            }
        ] + [
            {
                "market_id": f"SM_{i}",
                "event_id": f"EV_SM_{i}",
                "daily_pool_usd": 90.0,
                "k_eff": 980.0,
                "rewards_min_size": 20.0,
                "unit_cost_usd": 1.0,
                "worst_case_single_fill_pnl_per_share": 0.005,
            }
            for i in range(10)
        ]
        res_bf = allocate_concave_lp2a_portfolio(
            bf_pools,
            max_slots=6,
            max_slot_usd=40.0,
            max_total_usd=120.0,
            max_cluster_usd=40.0,
            max_scratch_usd=1.00,
        )
        self.assertEqual(res_bf["slots_allocated"], 6)
        self.assertNotIn("BIG_TRAP", res_bf["by_market_id"])

    def test_07_exporter_honors_max_candidates_35_and_discovery_prioritizes_calm_pools(self) -> None:
        # 1. max_candidates=35 and max_payload_bytes=65_536 are no longer silently clipped to 25 / 49_152
        now_f = 1_795_600_000.0
        events = []
        books = {}
        deep_b = (BookLevel(price=0.49, size=250.0), BookLevel(price=0.48, size=350.0))
        deep_a = (BookLevel(price=0.51, size=250.0), BookLevel(price=0.52, size=350.0))
        for i in range(32):
            yt, nt = f"YT_{i}", f"NT_{i}"
            events.append(
                {
                    "id": f"EV_{i}",
                    "title": f"Calm Election Region {i}",
                    "markets": [
                        {
                            "id": f"M_{i}",
                            "conditionId": f"0x{i:064x}",
                            "question": f"Will Party A win Region {i}?",
                            "slug": f"party-a-region-{i}",
                            "clobTokenIds": json.dumps([yt, nt]),
                            "outcomes": json.dumps(["Yes", "No"]),
                            "active": True,
                            "closed": False,
                            "enableOrderBook": True,
                            "endDate": "2026-12-20T12:00:00Z",
                            "rewardsMinSize": 20.0,
                            "rewardsMaxSpread": 6.5,
                            "clobRewards": [{"rewardsDailyRate": 40.0 + i}],
                            "volume24hr": 50.0,
                            "orderPriceMinTickSize": 0.01,
                        }
                    ],
                }
            )
            books[yt] = InstrumentOrderBook(instrument_id=yt, bids=deep_b, asks=deep_a, min_order_size=5.0, tick_size=0.01, book_timestamp_sec=now_f)
            books[nt] = InstrumentOrderBook(instrument_id=nt, bids=deep_b, asks=deep_a, min_order_size=5.0, tick_size=0.01, book_timestamp_sec=now_f)

        with tempfile.TemporaryDirectory() as tmp:
            res = PeerModuleBridge().evaluate_and_export_v8_lp_cover_floor_candidates(
                events,
                books,
                out_path=Path(tmp) / "cands35.json",
                reconciled_nav_usd=216.19,
                max_candidates=35,
                max_payload_bytes=65_536,
                max_tte_days=180.0,
                allow_managed_faml=True,
                managed_min_floor_per_share=-0.008,
                strict_calm_mode=True,
                enable_tight_qmin_offset=True,
                quote_mode="DUAL_BUY",
                block_weather_markets=True,
                defensive_behind_l1_ticks=1,
                min_bid_wall_3c_shares=300.0,
                now_ts=now_f,
            )
            self.assertEqual(res["candidate_count"], 32)

        # 2. Supplementary discovery drops thin <$800 liquidity early & ranks calm pools above $50k/d equal-pool markets
        class _FakeResp:
            def __init__(self, payload: bytes) -> None:
                self._p = payload

            def read(self) -> bytes:
                return self._p

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        batch_rows = [
            {
                "id": "M_THIN_DISC",
                "conditionId": "0x111",
                "question": "Will Region X pass bill?",
                "slug": "region-x",
                "clobTokenIds": json.dumps(["YT_TH", "NT_TH"]),
                "endDate": "2026-12-20T12:00:00Z",
                "liquidityNum": 450.0,
                "volume24hr": 100.0,
                "rewardsMinSize": 20.0,
                "rewardsMaxSpread": 6.5,
                "rewardsDailyRate": 100.0,
            },
            {
                "id": "M_HOT_DISC",
                "conditionId": "0x222",
                "question": "Will Region Y pass bill?",
                "slug": "region-y",
                "clobTokenIds": json.dumps(["YT_HO", "NT_HO"]),
                "endDate": "2026-12-20T12:00:00Z",
                "liquidityNum": 50000.0,
                "volume24hr": 50000.0,
                "rewardsMinSize": 20.0,
                "rewardsMaxSpread": 6.5,
                "rewardsDailyRate": 80.0,
            },
            {
                "id": "M_CALM_DISC",
                "conditionId": "0x333",
                "question": "Will Region Z pass bill?",
                "slug": "region-z",
                "clobTokenIds": json.dumps(["YT_CA", "NT_CA"]),
                "endDate": "2026-12-20T12:00:00Z",
                "liquidityNum": 5000.0,
                "volume24hr": 20.0,
                "rewardsMinSize": 20.0,
                "rewardsMaxSpread": 6.5,
                "rewardsDailyRate": 80.0,
            },
        ]

        class _FakeRest:
            def fetch_clob_books_batched(self, toks):
                return {}, {}

        with patch("urllib.request.urlopen", return_value=_FakeResp(json.dumps(batch_rows).encode("utf-8"))):
            supp_evs, _ = _fetch_supplementary_top_lp2a_reward_markets(
                _FakeRest(),
                max_pages=1,
                max_top_markets=1,  # Only top-1 kept -> calm pool MUST beat equal-pool $50k/d hot market!
                strict_calm_mode=True,
                block_weather_markets=True,
                enable_clob_rewards_deep_discovery=False,
                now_ts=now_f,
            )
        self.assertEqual(len(supp_evs), 1)
        self.assertEqual(supp_evs[0]["markets"][0]["id"], "M_CALM_DISC")

    def test_08_corrupt_keff_inf_rejected_and_bad_string_gamma_fields_safe(self) -> None:
        # 1. Corrupt `k_eff=inf` MUST be rejected rather than falling back to `k_i=0` (fake 100% pool share!)
        res = allocate_concave_lp2a_portfolio(
            [
                {"market_id": "INF_KEFF", "daily_pool_usd": 100.0, "k_eff": float("inf"), "rewards_min_size": 20.0},
                {"market_id": "NAN_FL", "daily_pool_usd": 100.0, "k_eff": 200.0, "rewards_min_size": 20.0, "worst_case_single_fill_pnl_per_share": float("nan")},
                {"market_id": "VALID_POOL", "daily_pool_usd": 60.0, "k_eff": 600.0, "rewards_min_size": 20.0, "unit_cost_usd": 0.96, "worst_case_single_fill_pnl_per_share": 0.005},
            ],
            max_slots=4,
            max_slot_usd=25.0,
            max_total_usd=80.0,
            max_cluster_usd=35.0,
            max_scratch_usd=1.00,
        )
        self.assertEqual(res["slots_allocated"], 1)
        self.assertEqual(res["allocations"][0]["market_id"], "VALID_POOL")
        self.assertLess(res["total_expected_net_usd_day"], 5.0)

        # 2. Malformed string `volume24hr` / `liquidityNum` in Gamma market dict MUST NOT crash candidate export
        now_f = 1_795_600_000.0
        events = [
            {
                "id": "EV_STR",
                "title": "Calm String Edge Test",
                "markets": [
                    {
                        "id": "M_STR_SAFE",
                        "conditionId": "0x" + ("ab" * 32),
                        "question": "Will Region K pass budget in 2026?",
                        "slug": "region-k-budget-2026",
                        "clobTokenIds": json.dumps(["YS_1", "NS_1"]),
                        "outcomes": json.dumps(["Yes", "No"]),
                        "active": True,
                        "closed": False,
                        "enableOrderBook": True,
                        "endDate": "2026-12-20T12:00:00Z",
                        "volume24hr": "N/A",
                        "liquidityNum": "NaN",
                        "rewardsMinSize": 20.0,
                        "rewardsMaxSpread": 6.5,
                        "clobRewards": [{"rewardsDailyRate": 60.0}],
                        "orderPriceMinTickSize": 0.01,
                    }
                ],
            }
        ]
        deep_b = (BookLevel(price=0.49, size=250.0), BookLevel(price=0.48, size=350.0))
        deep_a = (BookLevel(price=0.51, size=250.0), BookLevel(price=0.52, size=350.0))
        books = {
            "YS_1": InstrumentOrderBook(instrument_id="YS_1", bids=deep_b, asks=deep_a, min_order_size=5.0, tick_size=0.01, book_timestamp_sec=now_f),
            "NS_1": InstrumentOrderBook(instrument_id="NS_1", bids=deep_b, asks=deep_a, min_order_size=5.0, tick_size=0.01, book_timestamp_sec=now_f),
        }
        res_s = PeerModuleBridge().evaluate_and_export_v8_lp_cover_floor_candidates(
            events,
            books,
            reconciled_nav_usd=216.19,
            max_tte_days=180.0,
            allow_managed_faml=True,
            managed_min_floor_per_share=-0.008,
            strict_calm_mode=True,
            enable_tight_qmin_offset=True,
            quote_mode="DUAL_BUY",
            block_weather_markets=True,
            defensive_behind_l1_ticks=1,
            min_bid_wall_3c_shares=300.0,
            now_ts=now_f,
        )
        cands_s = (res_s.get("payload") or {}).get("candidates") or []
        self.assertEqual(len(cands_s), 1)
        self.assertEqual(cands_s[0]["market_id"], "M_STR_SAFE")
        self.assertTrue(math.isfinite(float(cands_s[0]["fortress_armor_ratio"])))
        self.assertTrue(math.isfinite(float(cands_s[0]["dynamic_p_fill_scratch"])))

    def test_09_long_question_and_slug_preserve_catalyst_suffix_past_84_chars(self) -> None:
        # Regression for live 2026-11-24 bug: market 7212472 had a 117-char question & 115-char slug
        # whose "#1 song this week" suffix fell past the legacy [:84]/[:56] truncation, bypassing LKG/entry checks.
        now_f = 1_795_600_000.0
        long_safe_q = (
            'Will "Ultra Long Benchmark Title For Annual Macroeconomic Index Survey Across Regional Markets '
            'And Central Banks" finish between 3.50% and 4.00% in 2026?'
        )
        long_safe_slug = (
            "will-ultra-long-benchmark-title-for-annual-macroeconomic-index-survey-across-"
            "regional-markets-finish-between-350-and-400-in-2026"
        )
        long_trap_q = (
            'Will "Flower In A Hurricane - Justice, Tame Impala, SZA, King Gizzard & the Lizard Wizard" '
            "be the #1 song this week?"
        )
        long_trap_slug = (
            "will-flower-in-a-hurricane-justice-tame-impala-sza-king-gizzard-the-lizard-wizard-"
            "be-the-1-song-this-week-20261127"
        )
        events = [
            {
                "id": "EV_LONG_SAFE",
                "title": long_safe_q,
                "markets": [
                    {
                        "id": "M_LONG_SAFE",
                        "conditionId": "0xLONG_SAFE",
                        "question": long_safe_q,
                        "slug": long_safe_slug,
                        "clobTokenIds": json.dumps(["YLS", "NLS"]),
                        "outcomes": json.dumps(["Yes", "No"]),
                        "active": True,
                        "closed": False,
                        "enableOrderBook": True,
                        "endDate": "2026-12-28T12:00:00Z",
                        "startDate": "2026-11-01T00:00:00Z",
                        "volume24hr": 120.0,
                        "liquidityNum": 8000.0,
                        "rewardsMinSize": 20.0,
                        "rewardsMaxSpread": 6.5,
                        "clobRewards": [{"rewardsDailyRate": 85.0}],
                        "orderPriceMinTickSize": 0.01,
                    }
                ],
            },
            {
                "id": "EV_LONG_TRAP",
                "title": long_trap_q,
                "markets": [
                    {
                        "id": "7212472",
                        "conditionId": "0x7212472",
                        "question": long_trap_q,
                        "slug": long_trap_slug,
                        "clobTokenIds": json.dumps(["YLT", "NLT"]),
                        "outcomes": json.dumps(["Yes", "No"]),
                        "active": True,
                        "closed": False,
                        "enableOrderBook": True,
                        "endDate": "2026-12-28T12:00:00Z",
                        "startDate": "2026-11-01T00:00:00Z",
                        "volume24hr": 500.0,
                        "liquidityNum": 8000.0,
                        "rewardsMinSize": 20.0,
                        "rewardsMaxSpread": 6.5,
                        "clobRewards": [{"rewardsDailyRate": 103.0}],
                        "orderPriceMinTickSize": 0.01,
                    }
                ],
            },
        ]
        deep_b = (BookLevel(price=0.49, size=250.0), BookLevel(price=0.48, size=350.0))
        deep_a = (BookLevel(price=0.51, size=250.0), BookLevel(price=0.52, size=350.0))
        books = {
            "YLS": InstrumentOrderBook(instrument_id="YLS", bids=deep_b, asks=deep_a, min_order_size=5.0, tick_size=0.01, book_timestamp_sec=now_f),
            "NLS": InstrumentOrderBook(instrument_id="NLS", bids=deep_b, asks=deep_a, min_order_size=5.0, tick_size=0.01, book_timestamp_sec=now_f),
            "YLT": InstrumentOrderBook(instrument_id="YLT", bids=deep_b, asks=deep_a, min_order_size=5.0, tick_size=0.01, book_timestamp_sec=now_f),
            "NLT": InstrumentOrderBook(instrument_id="NLT", bids=deep_b, asks=deep_a, min_order_size=5.0, tick_size=0.01, book_timestamp_sec=now_f),
        }
        res_l = PeerModuleBridge().evaluate_and_export_v8_lp_cover_floor_candidates(
            events,
            books,
            reconciled_nav_usd=216.19,
            max_tte_days=180.0,
            allow_managed_faml=True,
            managed_min_floor_per_share=-0.008,
            strict_calm_mode=True,
            enable_tight_qmin_offset=True,
            quote_mode="DUAL_BUY",
            block_weather_markets=True,
            defensive_behind_l1_ticks=1,
            min_bid_wall_3c_shares=300.0,
            now_ts=now_f,
        )
        cands_l = (res_l.get("payload") or {}).get("candidates") or []
        mids_l = [c["market_id"] for c in cands_l]
        self.assertIn("M_LONG_SAFE", mids_l)
        self.assertNotIn("7212472", mids_l)
        self.assertGreater(len(cands_l[0]["question"]), 110)
        self.assertIn("between 3.50% and 4.00% in 2026", cands_l[0]["question"])
        self.assertGreater(len(cands_l[0]["slug"]), 90)


if __name__ == "__main__":
    unittest.main()
