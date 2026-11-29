"""
Wave 0 Live Bleed Stoppers + Shadow-Only `B4_TOUCHED_BARRIER_WICK_LOCK` Unquarantine Regression Suite (`PCL-033`):
  1. `v8_lp_2a_enable_domain_a_jump_filter` blocks Anthropic Q4 revenue, Ornn GPU indices, NY Giants NFC East,
     and Kylian Mbappé Champions League futures in exporter, entry evaluator, AND Phase A1 held-slot evacuation
     (at $0.00 loss), while preserving exact legacy `block_domain_a_jump_markets=False` compatibility.
  2. `S2_RTDS_EXACT_TWAP_INTEGRATOR` enforces universal market-disagreement sanity veto (`|p_model - px| <= 0.15`
     Tier-1 / `<= 0.08` Tier-3) AND disables live Taker sweeps on Tier-3 altcoins (`ZEC`/`HYPE`/`DOGE`/`BNB`)
     — replaying the Nov 26 `-$6.08` `ZEC` `$0.66` basis-divergence loss — while preserving Tier-1 guarded Maker/Taker
     and shadow tracking.
  3. `B4_TOUCHED_BARRIER_WICK_LOCK` unquarantines in `alpha_124_shadow_daemon` (BOTH Crypto + Pyth) when
     `PM_UNQUARANTINE_B4_WICK_LOCK=1` is set in `systemd/polymarket-alpha124-shadow.service`, while remaining
     strictly paused in live `config/polymarket_strategy_and_risk.json` and `stage_c_zero_loss_velocity.py`.
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

import copy
import inspect
import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from src.polymarket_research.alpha_124_shadow_daemon import (
    Alpha124ShadowDaemon,
    is_shadow_sleeve_quarantined,
)
from src.polymarket_research.holistic_strategy_governance import (
    DEFAULT_HOLISTIC_CONFIG,
    _deep_merge_validated,
)
from src.polymarket_research.riskless_protocol_v2_expansion import (
    maybe_emit_s2_live_locks,
    step_v8_lp_2a_cover_floor_orchestrator,
)
from src.polymarket_research.stage_c_zero_loss_velocity import PURE_RISKLESS_BLOCKED_SLEEVES
from src.polymarket_research.v8_profit_maximization_engines import (
    classify_lp2a_catalyst_and_cluster,
    is_domain_a_jump_market,
)
from tests.test_v125_priority1_priority2_fortress_and_r1_fixes import (
    _DummyExecutor,
    _make_harvester,
    _seed_dual_buy,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
STRATEGY_CFG_PATH = REPO_ROOT / "config" / "polymarket_strategy_and_risk.json"
ALPHA124_SERVICE_PATH = REPO_ROOT / "systemd" / "polymarket-alpha124-shadow.service"


class TestWave0AndB4ShadowUnquarantine(unittest.TestCase):
    def test_01_domain_a_jump_filter_blocks_live_leaks_and_preserves_legacy_default(self) -> None:
        jump_cases = [
            "Will Anthropic (ANT) Q4 revenue exceed $3.5B?",
            "Will the Ornn RTX 5090 Index close above $4.00?",
            "Will the New York Giants win the NFC East?",
            "Will Kylian Mbappé score the most goals in the Champions League?",
            "Will General Mills Q2 organic net sales beat estimates?",
            "Will US CPI annual inflation exceed 3.0%?",
            "Will there be an airstrike on Iran before Dec 31?",
        ]
        for q in jump_cases:
            self.assertTrue(is_domain_a_jump_market(q), f"Expected jump block for: {q}")
            blk, rsn, _ = classify_lp2a_catalyst_and_cluster(
                q, strict_calm_mode=True, block_weather_markets=True, block_domain_a_jump_markets=True
            )
            self.assertTrue(blk, f"Expected classify block with opt-in flag for: {q}")
            self.assertIn("BLOCKED", rsn)

        # Legacy default (`block_domain_a_jump_markets=False`) MUST remain backward-compatible for Anthropic/Ornn/General Mills!
        for legacy_q in (
            "Will Anthropic (ANT) Q4 revenue exceed $3.5B?",
            "Will the Ornn RTX 5090 Index close above $4.00?",
            "Will General Mills Q2 organic net sales beat estimates?",
        ):
            blk_leg, _, ck_leg = classify_lp2a_catalyst_and_cluster(
                legacy_q, strict_calm_mode=True, block_weather_markets=True
            )
            self.assertFalse(blk_leg, f"Legacy default must NOT break: {legacy_q}")
            self.assertTrue(ck_leg.startswith("CAT_"))

        # Calm non-jump political / structural market stays allowed even with jump filter enabled
        calm_q = "Will Tesla sell a Cybercab for 30k or less in 2026?"
        self.assertFalse(is_domain_a_jump_market(calm_q))
        blk_calm, _, _ = classify_lp2a_catalyst_and_cluster(
            calm_q, strict_calm_mode=True, block_weather_markets=True, block_domain_a_jump_markets=True
        )
        self.assertFalse(blk_calm)

    def test_02_phase_a1_evacuates_held_anthropic_q4_slot_zero_loss_when_filter_enabled(self) -> None:
        now_f = 1_795_900_000.0
        cfg = {
            "enable_v8_lp_2a_cover_floor_complete_set": True,
            "v8_lp_2a_quote_mode": "DUAL_BUY",
            "v8_lp_2a_allow_managed_loss_quoter": True,
            "v8_lp_2a_managed_min_floor_per_share": -0.008,
            "v8_lp_2a_strict_calm_mode": True,
            "v8_lp_2a_block_weather_markets": True,
            "v8_lp_2a_enable_domain_a_jump_filter": True,
            "v8_lp_2a_defensive_behind_l1_ticks": 1,
            "v8_lp_2a_min_bid_wall_3c_shares": 300.0,
        }
        books = {
            "TOK_Y": {
                "best_bid": 0.49, "best_ask": 0.51, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f,
                "bids": [{"price": 0.49, "size": 500.0}, {"price": 0.48, "size": 800.0}],
                "asks": [{"price": 0.51, "size": 500.0}],
            },
            "TOK_N": {
                "best_bid": 0.49, "best_ask": 0.51, "tick_size": 0.01, "_ws_ts": now_f, "ts": now_f,
                "bids": [{"price": 0.49, "size": 500.0}, {"price": 0.48, "size": 800.0}],
                "asks": [{"price": 0.51, "size": 500.0}],
            },
        }
        ex = _DummyExecutor()
        h = _make_harvester(ex, cfg, [], books, now_f)
        try:
            _seed_dual_buy(
                h,
                now_f=now_f,
                mid="7360803",
                b_yes=0.48,
                b_no=0.48,
                meta_extra={
                    "question": "Will Anthropic (ANT) Q4 revenue be above $3.5B?",
                    "slug": "anthropic-q4-revenue-3-5b",
                },
            )
            res = step_v8_lp_2a_cover_floor_orchestrator(h, now_ts=now_f)
            self.assertEqual(h.pending_entry_intents, {})
            self.assertGreaterEqual(len(res.get("closed") or []), 1)
        finally:
            h._td.cleanup()

    def test_03_s2_blocks_zec_066_basis_divergence_and_disables_tier3_live_taker(self) -> None:
        now_f = 1_795_900_100.0
        exp_ts = now_f + 12.0  # 12s TTE
        k_open = 50.0
        # Strong positive move on Binance feed -> p_model ~ 0.9999
        ticks = [(now_f - 48.0 + i, k_open * 1.0060) for i in range(49)]

        fake_snap = {
            "riskless_boxes": {
                "strict_pure_riskless_mode": True,
                "enable_guarded_r1_canaries_live": True,
                "enable_guarded_r1_fillable_bands": True,
                "enable_s2_twap_lock_live": True,
                "s2_disable_tier3_live_taker": True,
                "r1_min_p_model_fillable": 0.965,
                "paused_riskless_sleeves": [],
            }
        }
        emitted_tkr = []
        emitted_mkr = []
        shadow_calls = []
        daemon = SimpleNamespace(
            _best_ask_sz=lambda bk: (min((float(a["price"]) for a in (bk.get("asks") or [])), default=1.0), 100.0),
            emit_live_single_leg_lock_candidate=lambda **kw: (emitted_tkr.append(kw) or True),
            emit_live_single_leg_maker_lock_candidate=lambda **kw: (emitted_mkr.append(kw) or True),
            open_shadow_position=lambda **kw: shadow_calls.append(kw),
        )
        zec_spec = SimpleNamespace(
            asset="ZEC", horizon="5m", market_id="M_ZEC_1", condition_id="C_ZEC_1",
            up_token="TU", down_token="TD", end_ts=exp_ts, twap_lookback_sec=60,
            fee_rate=0.0, fee_exponent=1.0, neg_risk=False, order_version=2,
        )
        with patch("src.polymarket_research.holistic_strategy_governance.GLOBAL_GOVERNANCE_MANAGER", SimpleNamespace(snapshot=fake_snap)):
            # 1) Replay Nov 26 ZEC $0.66 ask (huge p_model - ask = 0.34 >> 0.08) -> REJECTED completely!
            maybe_emit_s2_live_locks(
                daemon, spec=zec_spec, rem_sec=12.0, eval_now=now_f, k_open=k_open,
                samples=ticks, off_twap_60=None,
                bks_s2={
                    "TU": {"bids": [{"price": 0.64, "size": 50.0}], "asks": [{"price": 0.66, "size": 50.0}]},
                    "TD": {"bids": [{"price": 0.34, "size": 50.0}], "asks": [{"price": 0.36, "size": 50.0}]},
                },
            )
            self.assertEqual(len(emitted_tkr), 0)
            self.assertEqual(len(emitted_mkr), 0)

            # 2) Even when ZEC ask = $0.95 (within 0.08 consensus), Tier-3 live Taker stays DISABLED!
            maybe_emit_s2_live_locks(
                daemon, spec=zec_spec, rem_sec=12.0, eval_now=now_f, k_open=k_open,
                samples=ticks, off_twap_60=None,
                bks_s2={
                    "TU": {"bids": [{"price": 0.94, "size": 50.0}], "asks": [{"price": 0.95, "size": 50.0}]},
                    "TD": {"bids": [{"price": 0.05, "size": 50.0}], "asks": [{"price": 0.06, "size": 50.0}]},
                },
            )
            self.assertEqual(len(emitted_tkr), 0, "Tier-3 ZEC MUST NEVER fire live S2 Taker!")

            # 3) Tier-1 BTC with $0.96 ask (p_model ~ 0.9999, disagree = 0.04 <= 0.15) STILL fires live Taker!
            btc_spec = SimpleNamespace(
                asset="BTC", horizon="5m", market_id="M_BTC_1", condition_id="C_BTC_1",
                up_token="TU", down_token="TD", end_ts=exp_ts, twap_lookback_sec=60,
                fee_rate=0.0, fee_exponent=1.0, neg_risk=False, order_version=2,
            )
            btc_ticks = [(now_f - 48.0 + i, 90_000.0 * 1.0040) for i in range(49)]
            maybe_emit_s2_live_locks(
                daemon, spec=btc_spec, rem_sec=12.0, eval_now=now_f, k_open=90_000.0,
                samples=btc_ticks, off_twap_60=None,
                bks_s2={
                    "TU": {"bids": [{"price": 0.95, "size": 50.0}], "asks": [{"price": 0.96, "size": 50.0}]},
                    "TD": {"bids": [{"price": 0.04, "size": 50.0}], "asks": [{"price": 0.05, "size": 50.0}]},
                },
            )
            self.assertEqual(len(emitted_tkr), 1, "Tier-1 BTC consensus-verified S2 Taker must still fire!")

    def test_04_b4_shadow_only_unquarantine_and_live_config_parity(self) -> None:
        # 1) Config key parity & Wave 0 jump filter enabled live, while B4 stays strictly paused live!
        cfg = json.loads(STRATEGY_CFG_PATH.read_text(encoding="utf-8"))
        rb = cfg["riskless_boxes"]
        self.assertEqual(set(rb.keys()), set(DEFAULT_HOLISTIC_CONFIG["riskless_boxes"].keys()))
        merged = _deep_merge_validated(copy.deepcopy(DEFAULT_HOLISTIC_CONFIG), cfg)
        self.assertTrue(bool(merged["riskless_boxes"]["v8_lp_2a_enable_domain_a_jump_filter"]))
        self.assertIn("B4_TOUCHED_BARRIER_WICK_LOCK", {str(x).upper() for x in rb["paused_riskless_sleeves"]})
        self.assertIn("B4_TOUCHED_BARRIER_WICK_LOCK", PURE_RISKLESS_BLOCKED_SLEEVES)

        # 2) systemd alpha124-shadow sets PM_UNQUARANTINE_B4_WICK_LOCK=1
        unit_txt = ALPHA124_SERVICE_PATH.read_text(encoding="utf-8")
        self.assertIn("Environment=PM_UNQUARANTINE_B4_WICK_LOCK=1", unit_txt)

        # 3) Quarantine helper honors env var cleanly
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("PM_UNQUARANTINE_B4_WICK_LOCK", None)
            self.assertTrue(is_shadow_sleeve_quarantined("B4_TOUCHED_BARRIER_WICK_LOCK"))
        with patch.dict(os.environ, {"PM_UNQUARANTINE_B4_WICK_LOCK": "1"}, clear=False):
            self.assertFalse(is_shadow_sleeve_quarantined("B4_TOUCHED_BARRIER_WICK_LOCK"))

        # 4) Pyth B4 check in Alpha124ShadowDaemon honors `not is_shadow_sleeve_quarantined("B4_TOUCHED_BARRIER_WICK_LOCK")`
        src_pyth = inspect.getsource(Alpha124ShadowDaemon._scan_tradfi_sports_nr_core)
        self.assertIn('not is_shadow_sleeve_quarantined("B4_TOUCHED_BARRIER_WICK_LOCK")', src_pyth)
        self.assertTrue(bool(merged["riskless_boxes"]["s2_disable_tier3_live_taker"]))


if __name__ == "__main__":
    unittest.main()
