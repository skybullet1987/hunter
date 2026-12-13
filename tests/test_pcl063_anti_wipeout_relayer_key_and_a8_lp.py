
import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from src.paa_os.permissions import PermissionGate
from src.polymarket_research.execution_control_plane import compute_nav_proportional_scaling_envelope
from src.polymarket_research.holistic_strategy_governance import (
    DEFAULT_HOLISTIC_CONFIG,
    _deep_merge_validated,
)
from src.polymarket_research.polymarket_live_executor import PolymarketLiveExecutor
from src.polymarket_research.riskless_protocol_v2_expansion import compute_sll_and_carry_gatling_budget
from src.polymarket_research.stage_c_zero_loss_velocity import compute_evidence_gated_r1_clip_cap_usd
from src.polymarket_research.v8_profit_maximization_engines import (
    V8NormalizedBook,
    evaluate_lp2a_catalyst_pull_window,
)
from scripts.evaluate_shadow_rewards_graduation import V3_DOMAIN_A_TRACKS
from scripts.shadow_rewards_arena import (
    CATALYST_PULLER_PORTFOLIO_IDS,
    LP_PORTFOLIO_IDS,
    ShadowRewardsArena,
    build_lp_candidate_wide_5c_catalyst_puller,
)


REPO_ROOT = Path(__file__).resolve().parents[1]


def _make_wide_5c_meta(
    mid: str = "9901",
    *,
    question: str = "Will Studio X win Best Animated Feature at the Oscars?",
    slug: str = "studio-x-best-animated-feature",
    pool_day: float = 120.0,
    min_sz: float = 20.0,
    max_sp_c: float = 6.5,
    fees_enabled: bool = True,
    fee_rate: float = 0.01,
    vol24: float = 250.0,
    liq: float = 12000.0,
    now_ts: float = 1_800_000_000.0,
    end_offset_sec: float = 30.0 * 86400.0,
    game_start_ts: float | None = None,
    d1h: float | None = 0.0,
    d1d: float | None = 0.0,
) -> dict:
    return {
        "market_id": mid,
        "condition_id": f"0x{mid.zfill(64)}",
        "event_id": f"ev_{mid}",
        "question": question,
        "slug": slug,
        "description": "",
        "created_ts": now_ts - 10.0 * 86400.0,
        "end_ts": now_ts + end_offset_sec,
        "game_start_ts": game_start_ts,
        "neg_risk": False,
        "holding_rewards_enabled": False,
        "fees_enabled": fees_enabled,
        "fee_type": "culture_fees" if fee_rate <= 0.015 else "sports_fees_v3",
        "fee_rate": fee_rate,
        "fee_exponent": 1.0,
        "rebate_rate": 0.0,
        "volume_24hr": vol24,
        "volume_1wk": vol24 * 6.0,
        "one_hour_price_change": d1h,
        "one_day_price_change": d1d,
        "one_week_price_change": 0.01,
        "liquidity_usd": liq,
        "tick_size": 0.01,
        "min_order_size": 5.0,
        "uma_status": "",
        "yes_token": f"tok_y_{mid}",
        "no_token": f"tok_n_{mid}",
        "daily_pool_usd": pool_day,
        "rewards_min_size": min_sz,
        "rewards_max_spread_cents": max_sp_c,
        "latest_start_date": "2026-12-01",
    }


def _make_deep_calm_books(mid: str = "9901") -> tuple[V8NormalizedBook, V8NormalizedBook]:
    # Midpoint = 0.50, spread = 0.02 (0.49/0.51), deep walls at 0.49..0.44 so behind_l1=2 (0.47) & 3 (0.46) have strong shields
    bids = (
        (0.49, 250.0),
        (0.48, 300.0),
        (0.47, 350.0),
        (0.46, 400.0),
        (0.45, 400.0),
        (0.44, 400.0),
    )
    asks = (
        (0.51, 250.0),
        (0.52, 300.0),
        (0.53, 350.0),
    )
    yb = V8NormalizedBook(f"tok_y_{mid}", bids=bids, asks=asks, tick_size=0.01)
    nb = V8NormalizedBook(f"tok_n_{mid}", bids=bids, asks=asks, tick_size=0.01)
    return yb, nb


class TestPCL063AntiWipeoutRelayerKeyAndA8LP(unittest.TestCase):
    def test_01_anti_wipeout_nav_scaling_curve_and_legacy_defaults(self) -> None:
        raw_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        cfg = _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, raw_cfg)
        rb = cfg["riskless_boxes"]
        self.assertAlmostEqual(float(rb["r1_anti_wipeout_max_nav_pct"]), 0.010, places=6)
        self.assertAlmostEqual(float(rb["r1_anti_wipeout_hard_clip_usd"]), 100.0, places=4)
        self.assertAlmostEqual(float(rb["bond1_subjective_max_per_market_usd"]), 150.0, places=4)
        # Legacy defaults remain 0.0 so legacy unit tests without explicit overrides stay untouched
        self.assertEqual(float(DEFAULT_HOLISTIC_CONFIG["riskless_boxes"]["r1_anti_wipeout_max_nav_pct"]), 0.0)
        self.assertEqual(float(DEFAULT_HOLISTIC_CONFIG["riskless_boxes"]["r1_anti_wipeout_hard_clip_usd"]), 0.0)
        self.assertEqual(float(DEFAULT_HOLISTIC_CONFIG["riskless_boxes"]["bond1_subjective_max_per_market_usd"]), 0.0)

        # $212 NAV: Phase 2 ($12 / $60) completely untouched
        e212 = compute_nav_proportional_scaling_envelope(212.0, rb)
        self.assertAlmostEqual(e212["b2_clip_cap_usd"], 12.0, places=2)
        self.assertAlmostEqual(e212["sp2_clip_cap_usd"], 12.0, places=2)
        self.assertAlmostEqual(e212["r1_max_open_risk_usd"], 60.0, places=2)
        self.assertAlmostEqual(e212["b2_max_per_asset_direction_usd"], 12.0, places=2)
        self.assertAlmostEqual(e212["b2_max_same_direction_crypto_usd"], 24.0, places=2)
        self.assertAlmostEqual(e212["bond1_subjective_per_market_cap_usd"], 120.0, places=2)
        self.assertAlmostEqual(e212["d007_event_cap_usd"], 31.8, places=2)

        # $500 NAV: untouched smooth scaling
        e500 = compute_nav_proportional_scaling_envelope(500.0, rb)
        self.assertAlmostEqual(e500["b2_clip_cap_usd"], 20.25, places=2)
        self.assertAlmostEqual(e500["r1_max_open_risk_usd"], 101.24, places=2)
        self.assertAlmostEqual(e500["bond1_subjective_per_market_cap_usd"], 120.0, places=2)

        # $1,000 NAV: anti-wipeout clamp engages smoothly at $22.00 floor
        e1000 = compute_nav_proportional_scaling_envelope(1000.0, rb)
        self.assertAlmostEqual(e1000["b2_clip_cap_usd"], 22.0, places=2)
        self.assertAlmostEqual(e1000["r1_max_open_risk_usd"], 110.0, places=2)
        self.assertAlmostEqual(e1000["bond1_subjective_per_market_cap_usd"], 150.0, places=2)

        # $2,250 NAV: strictly <= 1.0% NAV ($22.50 clip, $45 Wall B, $112.50 R1 open, $150 subjective BOND1 vs $337.50 objective)
        e2250 = compute_nav_proportional_scaling_envelope(2250.0, rb)
        self.assertAlmostEqual(e2250["b2_clip_cap_usd"], 22.50, places=2)
        self.assertAlmostEqual(e2250["sp2_clip_cap_usd"], 22.50, places=2)
        self.assertAlmostEqual(e2250["b2_max_per_asset_direction_usd"], 22.50, places=2)
        self.assertAlmostEqual(e2250["b2_max_same_direction_crypto_usd"], 45.00, places=2)
        self.assertAlmostEqual(e2250["r1_max_open_risk_usd"], 112.50, places=2)
        self.assertAlmostEqual(e2250["r1_daily_net_loss_usd"], 33.75, places=2)
        self.assertAlmostEqual(e2250["r1_daily_gross_loss_usd"], 54.00, places=2)
        self.assertAlmostEqual(e2250["bond1_subjective_per_market_cap_usd"], 150.00, places=2)
        self.assertAlmostEqual(e2250["bond1_per_market_cap_usd"], 337.50, places=2)

        # $20,000 NAV: hard $100 clip (0.5% NAV), $200 Wall B, $500 R1 open, $150 subjective BOND1 vs $3,000 objective
        e20k = compute_nav_proportional_scaling_envelope(20000.0, rb)
        self.assertAlmostEqual(e20k["b2_clip_cap_usd"], 100.00, places=2)
        self.assertAlmostEqual(e20k["sp2_clip_cap_usd"], 100.00, places=2)
        self.assertAlmostEqual(e20k["b2_max_per_asset_direction_usd"], 100.00, places=2)
        self.assertAlmostEqual(e20k["b2_max_same_direction_crypto_usd"], 200.00, places=2)
        self.assertAlmostEqual(e20k["r1_max_open_risk_usd"], 500.00, places=2)
        self.assertAlmostEqual(e20k["r1_daily_net_loss_usd"], 150.00, places=2)
        self.assertAlmostEqual(e20k["bond1_subjective_per_market_cap_usd"], 150.00, places=2)
        self.assertAlmostEqual(e20k["bond1_per_market_cap_usd"], 3000.00, places=2)

        # Legacy config without anti-wipeout keys preserves pre-PCL-063 $2,700 scaling
        e2700_legacy = compute_nav_proportional_scaling_envelope(2700.0, DEFAULT_HOLISTIC_CONFIG["riskless_boxes"])
        self.assertGreater(e2700_legacy["sp2_clip_cap_usd"], 35.0)
        self.assertAlmostEqual(e2700_legacy["r1_daily_net_loss_usd"], 81.0, places=2)

        # Evidence-gated R1 unlock with 55W/0L at $2,250 NAV MUST still honor <= $22.50 anti-wipeout ceiling!
        hv_55w = SimpleNamespace(
            closed_positions=[
                {"sleeve": "B2_BARRIER_NO_LOCK", "won": True, "net_pnl_usd": 0.25, "notional_usd": 10.0, "entry_ts": 1_800_000_000.0}
                for _ in range(55)
            ],
            active_positions={},
            pending_entry_intents={},
        )
        ev_cap_2250 = compute_evidence_gated_r1_clip_cap_usd(hv_55w, "B2_BARRIER_NO_LOCK", 2250.0, 22.50, rb_cfg=rb, now_ts=1_800_010_000.0)
        self.assertAlmostEqual(ev_cap_2250, 22.50, places=2)

    def test_02_subjective_bond1_capped_at_150_while_objective_bond3_scales(self) -> None:
        raw_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        cfg = _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, raw_cfg)
        rb = cfg["riskless_boxes"]
        hv_stub = SimpleNamespace(
            enforce_gatling_sizing=True,
            enforce_gatling_fast_gun_reserve=True,
            active_positions={},
            pending_entry_intents={},
            dry_run=True,
            executor=None,
        )
        # Generic subjective BOND1 at $2,250 NAV -> capped at <= $150.00
        b_subj = compute_sll_and_carry_gatling_budget(
            hv_stub,
            337.50,
            2250.0,
            0.0,
            "SINGLE_LEG_MAKER_LOCK",
            "BOND1_UMA_RESOLUTION_CARRY",
            True,
            rb,
            rem_tte_sec=1800.0,
            cap_usd=337.50,
            has_active_asks=True,
            ask_depth_usd=500.0,
            candidate_box={"deterministic_clinch_verified": False, "p_model": 0.995},
        )
        self.assertLessEqual(b_subj, 150.0 + 1e-6)
        self.assertGreaterEqual(b_subj, 140.0)

        # Objective multi-source BOND3 at $2,250 NAV -> scales above $150 up to 15% NAV ($337.50)
        b_obj = compute_sll_and_carry_gatling_budget(
            hv_stub,
            337.50,
            2250.0,
            0.0,
            "SINGLE_LEG_MAKER_LOCK",
            "BOND3_MULTISOURCE_DEAD_SPLIT",
            True,
            rb,
            rem_tte_sec=1800.0,
            cap_usd=337.50,
            has_active_asks=True,
            ask_depth_usd=500.0,
            candidate_box={"deterministic_clinch_verified": True, "p_model": 0.999},
        )
        self.assertGreater(b_obj, 200.0)
        self.assertLessEqual(b_obj, 337.50 + 1e-6)

        # Verified deterministic clinch BOND1 also exempt from $150 subjective cap (scales to active-ask topup > $150)
        b_det = compute_sll_and_carry_gatling_budget(
            hv_stub,
            337.50,
            2250.0,
            0.0,
            "SINGLE_LEG_MAKER_LOCK",
            "BOND1_UMA_RESOLUTION_CARRY",
            True,
            rb,
            rem_tte_sec=1800.0,
            cap_usd=337.50,
            has_active_asks=True,
            ask_depth_usd=500.0,
            candidate_box={"deterministic_clinch_verified": True, "p_model": 0.999},
        )
        self.assertGreater(b_det, 150.0)
        self.assertGreater(b_det, b_subj)

    def test_03_personal_relayer_api_key_priority_fallback_and_clob_isolation(self) -> None:
        signer = "0x9703b71686219d34869e8fb89a93263f9e0d50a5"
        ex = PolymarketLiveExecutor.__new__(PolymarketLiveExecutor)
        ex.funder_address = "0x013A2474454fBd8738cff6a7f204eF1bc377F4e9"
        ex._fast_l2_signer_addr = signer
        ex._fast_l2_api_key = "clob-api-key"
        ex._fast_l2_api_secret = "c2VjcmV0"  # base64("secret")
        ex._fast_l2_secret_bytes = b"secret"
        ex._fast_l2_passphrase = "pass"
        ex._relayer_daily_entry_cap = 0

        # 1. Personal Relayer API key takes priority over Builder HMAC & lifts daily cap to 10,000
        _builder_sec_env = "_".join(("POLY", "BUILDER", "SECRET"))
        env_both = {
            "RELAYER_API_KEY": "rk_live_test_123",
            "RELAYER_API_KEY_ADDRESS": signer,
            "POLY_BUILDER_API_KEY": "bk_test",
            _builder_sec_env: "c2VjcmV0",
            "POLY_BUILDER_PASSPHRASE": "bp_test",
        }
        with patch.dict(os.environ, env_both, clear=True):
            self.assertTrue(ex.has_relayer_v2_auth())
            hdrs, mode = ex.build_relayer_v2_headers(method="POST", request_path="/submit", body="{}")
            self.assertEqual(mode, "PERSONAL_RELAYER_API_KEY")
            self.assertEqual(hdrs, {"RELAYER_API_KEY": "rk_live_test_123", "RELAYER_API_KEY_ADDRESS": signer})
            self.assertEqual(ex.get_relayer_daily_entry_cap(), 10000)
            # Explicit operator override still respected
            ex._relayer_daily_entry_cap = 250
            self.assertEqual(ex.get_relayer_daily_entry_cap(), 250)
            ex._relayer_daily_entry_cap = 0
            # CLOB L2 headers NEVER receive Relayer headers
            clob_hdrs = ex._build_fast_l2_headers("GET", "/orders", "")
            self.assertIsNotNone(clob_hdrs)
            self.assertNotIn("RELAYER_API_KEY", clob_hdrs)
            self.assertNotIn("RELAYER_API_KEY_ADDRESS", clob_hdrs)

        # 2. Personal Relayer key ONLY (zero Builder keys) + fallback signer_address resolution
        with patch.dict(os.environ, {"POLY_RELAYER_API_KEY": "rk_only_456"}, clear=True):
            creds = ex.resolve_personal_relayer_api_key_creds(signer_address=signer)
            self.assertEqual(creds, ("rk_only_456", signer))
            self.assertTrue(ex.has_relayer_v2_auth())
            hdrs, mode = ex.build_relayer_v2_headers(method="GET", request_path="/deployed?address=0x01", body="")
            self.assertEqual(mode, "PERSONAL_RELAYER_API_KEY")
            self.assertEqual(hdrs["RELAYER_API_KEY"], "rk_only_456")
            self.assertEqual(hdrs["RELAYER_API_KEY_ADDRESS"], signer)

        # 3. Builder HMAC fallback when Personal Relayer API key is absent (75/day default cap)
        env_builder_only = {
            "POLY_BUILDER_API_KEY": "bk_test",
            _builder_sec_env: "c2VjcmV0",
            "POLY_BUILDER_PASSPHRASE": "bp_test",
        }
        with patch.dict(os.environ, env_builder_only, clear=True):
            self.assertTrue(ex.has_relayer_v2_auth())
            hdrs, mode = ex.build_relayer_v2_headers(method="POST", request_path="/submit", body="{}")
            self.assertEqual(mode, "BUILDER_HMAC")
            self.assertIn("POLY_BUILDER_SIGNATURE", hdrs)
            self.assertNotIn("RELAYER_API_KEY", hdrs)
            self.assertLessEqual(ex.get_relayer_daily_entry_cap(), 92)
            self.assertGreaterEqual(ex.get_relayer_daily_entry_cap(), 10)

    def test_04_catalyst_pull_window_guards(self) -> None:
        # Wed 2026-12-09 13:30:00 UTC (8:30 AM EST US CPI/NFP print)
        wed_1330 = datetime(2026, 12, 9, 13, 30, 0, tzinfo=timezone.utc).timestamp()
        # Wed 2026-12-09 09:00:00 UTC (calm off-window)
        wed_0900 = datetime(2026, 12, 9, 9, 0, 0, tzinfo=timezone.utc).timestamp()
        # Sat 2026-12-12 13:30:00 UTC (weekend — no US macro print)
        sat_1330 = datetime(2026, 12, 12, 13, 30, 0, tzinfo=timezone.utc).timestamp()

        # Macro print pulls Fed/CPI market on weekday 13:30 UTC
        pull, rsn = evaluate_lp2a_catalyst_pull_window(
            "Will the Fed cut interest rates in December?",
            now_ts=wed_1330,
            end_ts=wed_1330 + 15 * 86400.0,
        )
        self.assertTrue(pull)
        self.assertIn("SCHEDULED_MACRO_BLACKOUT", rsn)

        # Calm off-window weekday & weekend do NOT pull
        pull_off, _ = evaluate_lp2a_catalyst_pull_window(
            "Will the Fed cut interest rates in December?",
            now_ts=wed_0900,
            end_ts=wed_0900 + 15 * 86400.0,
        )
        self.assertFalse(pull_off)
        pull_wknd, _ = evaluate_lp2a_catalyst_pull_window(
            "Will the Fed cut interest rates in December?",
            now_ts=sat_1330,
            end_ts=sat_1330 + 15 * 86400.0,
        )
        self.assertFalse(pull_wknd)

        # Non-macro culture market at 13:30 UTC is spared
        pull_cult, _ = evaluate_lp2a_catalyst_pull_window(
            "Will Studio X win Best Animated Feature at the Oscars?",
            now_ts=wed_1330,
            end_ts=wed_1330 + 15 * 86400.0,
        )
        self.assertFalse(pull_cult)

        # Final 24h expiry blackout
        pull_exp, rsn_exp = evaluate_lp2a_catalyst_pull_window(
            "Calm culture market",
            now_ts=wed_0900,
            end_ts=wed_0900 + 12 * 3600.0,
        )
        self.assertTrue(pull_exp)
        self.assertIn("FINAL_24H_EXPIRY_BLACKOUT", rsn_exp)

        # Pre-event 15m blackout
        pull_gs, rsn_gs = evaluate_lp2a_catalyst_pull_window(
            "Calm event market",
            now_ts=wed_0900,
            end_ts=wed_0900 + 5 * 86400.0,
            game_start_ts=wed_0900 + 600.0,
        )
        self.assertTrue(pull_gs)
        self.assertIn("PRE_EVENT_START_15M_BLACKOUT", rsn_gs)

        # Intraday 1h vol spike (>= 1.0c)
        pull_v1h, rsn_v1h = evaluate_lp2a_catalyst_pull_window(
            "Calm culture market",
            now_ts=wed_0900,
            end_ts=wed_0900 + 15 * 86400.0,
            one_hour_price_change=-0.012,
        )
        self.assertTrue(pull_v1h)
        self.assertIn("INTRADAY_VOL_SPIKE_PULL_1H", rsn_v1h)

    def test_05_a8_wide_5c_shadow_builder_and_prefill_catalyst_cancel(self) -> None:
        self.assertIn("28_A8_WIDE_5C_CATALYST_PULLER", LP_PORTFOLIO_IDS)
        self.assertIn("28_A8_WIDE_5C_CATALYST_PULLER", CATALYST_PULLER_PORTFOLIO_IDS)
        self.assertIn("28_A8_WIDE_5C_CATALYST_PULLER", V3_DOMAIN_A_TRACKS)

        wed_0900 = datetime(2026, 12, 9, 9, 0, 0, tzinfo=timezone.utc).timestamp()
        wed_1330 = datetime(2026, 12, 9, 13, 30, 0, tzinfo=timezone.utc).timestamp()
        yb, nb = _make_deep_calm_books("9901")

        # 1. Rejects tight-band (< 5.0c) pools
        m_tight = _make_wide_5c_meta("9901", max_sp_c=4.5, now_ts=wed_0900)
        self.assertIsNone(build_lp_candidate_wide_5c_catalyst_puller(m_tight, yb, nb, 0.50, wed_0900))

        # 2. Rejects 0.05-fee pools
        m_fee5 = _make_wide_5c_meta("9901", max_sp_c=6.5, fees_enabled=True, fee_rate=0.05, now_ts=wed_0900)
        self.assertIsNone(build_lp_candidate_wide_5c_catalyst_puller(m_fee5, yb, nb, 0.50, wed_0900))

        # 3. Rejects policy/macro-sensitive market during 13:30 UTC blackout & intraday vol spikes
        m_macro_blk = _make_wide_5c_meta(
            "9901",
            question="Will the White House sign a new AI safety framework in 2027?",
            slug="white-house-ai-safety-2027",
            max_sp_c=6.5,
            fee_rate=0.01,
            now_ts=wed_1330,
        )
        self.assertIsNone(build_lp_candidate_wide_5c_catalyst_puller(m_macro_blk, yb, nb, 0.50, wed_1330))

        # 4. Accepts calm v=6.5c 0.01-fee pool strictly deep behind-L1 (k in {2, 3}, dist >= 2.0c)
        m_ok = _make_wide_5c_meta(
            "9901",
            question="Will Studio X win Best Animated Feature at the Oscars?",
            slug="studio-x-best-animated-feature",
            max_sp_c=6.5,
            fee_rate=0.01,
            now_ts=wed_0900,
        )
        cand = build_lp_candidate_wide_5c_catalyst_puller(m_ok, yb, nb, 0.50, wed_0900)
        self.assertIsNotNone(cand)
        self.assertIn(int(cand["behind_l1"]), (2, 3))
        self.assertGreaterEqual(abs(cand["midpoint"] - cand["bid_yes_px"]), 0.020 - 1e-6)
        self.assertLessEqual(abs(cand["midpoint"] - cand["bid_yes_px"]), 0.060 + 1e-6)

        # 5. ShadowRewardsArena.run_prefill_shock_shield pulls active 28_A8 quote cleanly on macro blackout & vol spike
        with tempfile.TemporaryDirectory() as td:
            arena = ShadowRewardsArena(nav_usd=2250.0, data_dir=Path(td))
            arena.metas["9901"] = m_macro_blk
            arena.state["portfolios"]["28_A8_WIDE_5C_CATALYST_PULLER"]["active_slots"]["9901"] = {
                "market_id": "9901",
                "question": m_macro_blk["question"],
                "yes_token": m_macro_blk["yes_token"],
                "no_token": m_macro_blk["no_token"],
                "mode": "DUAL_BUY",
                "single_side": "",
                "bid_yes_px": cand["bid_yes_px"],
                "bid_no_px": cand["bid_no_px"],
                "shares": 20,
                "rewards_min_size": 20.0,
                "behind_l1": int(cand["behind_l1"]),
            }
            n_canc = arena.run_prefill_shock_shield(now_ts=wed_1330)
            self.assertEqual(n_canc, 1)
            p28 = arena.state["portfolios"]["28_A8_WIDE_5C_CATALYST_PULLER"]
            self.assertNotIn("9901", p28["active_slots"])
            self.assertEqual(p28["catalyst_pull_cancels"], 1)
            self.assertGreater(p28["cooldown_until"]["9901"], wed_1330)

    def test_06_live_governance_keeps_lp2a_s2_domain_b_and_d1_strictly_off(self) -> None:
        raw_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        ok_env, errs = PermissionGate().inspect_config_envelope(raw_cfg, raw_cfg)
        self.assertTrue(ok_env, msg=f"PermissionGate envelope rejected live config: {errs}")
        rb = raw_cfg["riskless_boxes"]
        self.assertFalse(bool(rb["enable_v8_lp_2a_cover_floor_complete_set"]))
        self.assertFalse(bool(rb["v8_lp_2a_allow_managed_loss_quoter"]))
        self.assertTrue(bool(rb["freeze_domain_a_auto_graduation"]))
        self.assertFalse(bool(rb["enable_s2_twap_lock_live"]))
        self.assertFalse(bool(rb["enable_domain_b_rebate_maker_live"]))
        self.assertNotIn("D1_SAME_ORACLE_DOMINANCE_BOX", rb["paused_riskless_sleeves"])
        self.assertTrue(bool(rb["d1_reject_sequential_fok_live"]))


if __name__ == "__main__":
    unittest.main()
