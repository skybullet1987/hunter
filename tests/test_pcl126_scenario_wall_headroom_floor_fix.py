"""
PCL-126 Regression Suite:
Verifies that:
  1. `_scenario_wall_headroom_from_state` floors remaining Scenario Wall headroom to whole cents
     (never rounding >= $0.005 up), preventing live `T4C`/`T2C`/`SP2` clamped clips from
     self-vetoing with `SCENARIO_WALL_*:proj=cap/cap`.
  2. `compute_r1_scenario_wall_clip_cap_usd` applies the exact same whole-cent floor so `SP2`/`B2`
     clipped entries never self-veto inside `evaluate_r1_and_faml_daily_loss_breaker`.
  3. `graduated_tournament_live_executor` eliminates the `[5*px, 5*px + 0.05)` dead zone and
     IEEE-754 5-share division underflow (e.g. `4.05 / 0.81 == 4.999999999999999`).
"""

from __future__ import annotations

import math
import sys
import types
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402, F401

import scripts.deploy_polymarket_live as deploy_mod
from src.paa_os.permissions import PermissionGate
from src.polymarket_research.graduated_tournament_live_executor import (
    MIN_ORDER_NOTIONAL_USD,
    MIN_ORDER_SHARES,
    step_v14_graduated_tournament_orchestrator,
)
from src.polymarket_research.riskless_protocol_v2_expansion import compute_r1_scenario_wall_clip_cap_usd
from src.polymarket_research.stage_c_zero_loss_velocity import (
    _evaluate_scenario_wall_from_state,
    _scenario_wall_headroom_from_state,
    compute_pretrade_scenario_wall_headroom_usd,
    evaluate_pretrade_correlated_scenario_wall,
    evaluate_r1_and_faml_daily_loss_breaker,
)


def _state(
    *,
    cur_fd: float = 0.0,
    fd_cap: float = 38.0,
    cur_mf: float = 0.0,
    mf_cap: float = 80.0,
    tot_open: float = 0.0,
    tot_cap: float = 129.49,
    cand_mf: str = "CRYPTO_BETA",
    cand_md: str = "UP",
) -> dict:
    return {
        "cur_fd": float(cur_fd),
        "fd_cap": float(fd_cap),
        "cur_mf": float(cur_mf),
        "mf_cap": float(mf_cap),
        "tot_open": float(tot_open),
        "tot_cap": float(tot_cap),
        "cand_mf": cand_mf,
        "cand_md": cand_md,
    }


class TestPcl126ScenarioWallHeadroomFloorFix(unittest.TestCase):
    def test_01_exhaustive_subcent_offsets_and_edge_boundaries(self) -> None:
        # Exhaustive 0.0000..0.0200 (0.0001 increments) across all three linear caps.
        for bp in range(201):
            offset = bp / 10000.0
            for mode in ("fd", "mf", "tot"):
                if mode == "fd":
                    cap = 38.0
                    cur = 30.04 + offset
                    st = _state(cur_fd=cur, fd_cap=cap, cur_mf=cur, mf_cap=80.0, tot_open=cur, tot_cap=150.0)
                elif mode == "mf":
                    cap = 80.0
                    cur = 72.04 + offset
                    st = _state(cur_fd=20.0, fd_cap=38.0, cur_mf=cur, mf_cap=cap, tot_open=cur, tot_cap=150.0)
                else:
                    cap = 129.49
                    cur = 121.53 + offset
                    st = _state(cur_fd=20.0, fd_cap=38.0, cur_mf=40.0, mf_cap=80.0, tot_open=cur, tot_cap=cap)
                hr = _scenario_wall_headroom_from_state(st)
                self.assertIsNotNone(hr)
                self.assertGreaterEqual(hr, 0.0)
                raw_hr = cap - cur
                self.assertLessEqual(hr, raw_hr + 1e-9, f"mode={mode} offset={offset}: hr={hr} > raw={raw_hr}")
                self.assertIsNone(
                    _evaluate_scenario_wall_from_state(st, candidate_notional_usd=float(hr)),
                    f"mode={mode} offset={offset}: clamped hr={hr} still vetoed",
                )

        # Disabled/zero caps -> None; over/at cap -> 0.0; negative synthetic cur -> bounded headroom.
        self.assertIsNone(_scenario_wall_headroom_from_state(None))
        self.assertIsNone(_scenario_wall_headroom_from_state(_state(fd_cap=0.0, mf_cap=0.0, tot_cap=0.0)))
        self.assertEqual(_scenario_wall_headroom_from_state(_state(cur_fd=38.00, fd_cap=38.00)), 0.0)
        self.assertEqual(_scenario_wall_headroom_from_state(_state(cur_fd=38.25, fd_cap=38.00)), 0.0)
        self.assertEqual(_scenario_wall_headroom_from_state(_state(cur_fd=-5.0, fd_cap=38.00)), 43.0)

        # Whole-cent boundary at small and $100k NAV scale (including summed-fill ULP drift).
        self.assertEqual(_scenario_wall_headroom_from_state(_state(cur_fd=30.05, fd_cap=38.00)), 7.95)
        st_big = _state(cur_fd=99992.05, fd_cap=100000.0, cur_mf=99992.05, mf_cap=200000.0, tot_open=99992.05, tot_cap=300000.0)
        self.assertEqual(_scenario_wall_headroom_from_state(st_big), 7.95)
        self.assertIsNone(_evaluate_scenario_wall_from_state(st_big, candidate_notional_usd=7.95))
        summed_cur = 33330.06 + 33333.33 + 33331.11
        st_sum = _state(cur_fd=summed_cur, fd_cap=100000.0, cur_mf=summed_cur, mf_cap=200000.0, tot_open=summed_cur, tot_cap=300000.0)
        hr_sum = _scenario_wall_headroom_from_state(st_sum)
        self.assertIsNotNone(hr_sum)
        self.assertIn(hr_sum, (5.49, 5.50))
        self.assertIsNone(_evaluate_scenario_wall_from_state(st_sum, candidate_notional_usd=float(hr_sum)))

        # Micro-epsilon just past fd_cap - 7.95 (> 1e-9 evaluator tolerance) steps down cleanly to 7.94.
        st_eps = _state(cur_fd=30.050000005, fd_cap=38.00)
        hr_eps = _scenario_wall_headroom_from_state(st_eps)
        self.assertEqual(hr_eps, 7.94)
        self.assertIsNone(_evaluate_scenario_wall_from_state(st_eps, candidate_notional_usd=float(hr_eps)))

    def test_02_live_crypto_beta_up_replay_7660142_and_7650815(self) -> None:
        # Exact 2026-12-10 08:00 UTC book: cur_fd=$30.0549 vs fd_cap=$38.00 (raw headroom $7.9451).
        st = _state(
            cur_fd=30.0549,
            fd_cap=38.00,
            cur_mf=55.6449,
            mf_cap=80.00,
            tot_open=118.8749,
            tot_cap=129.488,
            cand_mf="CRYPTO_BETA",
            cand_md="UP",
        )
        hr = _scenario_wall_headroom_from_state(st)
        self.assertEqual(hr, 7.94)
        for px, kelly_clip in ((0.86, 10.0), (0.82, 9.50)):
            min_fillable = max(MIN_ORDER_NOTIONAL_USD, round(math.ceil(MIN_ORDER_SHARES * px * 100.0 - 1e-9) / 100.0, 2))
            self.assertGreaterEqual(float(hr), min_fillable)
            clamped = round(min(kelly_clip, float(hr)), 2)
            self.assertEqual(clamped, 7.94)
            self.assertIsNone(_evaluate_scenario_wall_from_state(st, candidate_notional_usd=clamped))

    def test_03_live_crypto_beta_range_subcent_cases(self) -> None:
        # Earlier 2026-12-10 live range rejections: cur_fd=12.1526 (hr=6.8474) and cur_fd=14.245 (hr=4.755).
        st1 = _state(cur_fd=12.1526, fd_cap=19.00, cur_mf=42.2075, mf_cap=80.00, tot_open=95.0, tot_cap=129.49, cand_md="RANGE")
        self.assertEqual(_scenario_wall_headroom_from_state(st1), 6.84)
        self.assertIsNone(_evaluate_scenario_wall_from_state(st1, candidate_notional_usd=6.84))

        st2 = _state(cur_fd=14.245, fd_cap=19.00, cur_mf=44.30, mf_cap=80.00, tot_open=97.1, tot_cap=129.49, cand_md="RANGE")
        self.assertEqual(_scenario_wall_headroom_from_state(st2), 4.75)
        self.assertIsNone(_evaluate_scenario_wall_from_state(st2, candidate_notional_usd=4.75))

    def test_04_sp2_and_r1_clip_cap_headroom_floor_parity(self) -> None:
        rb_cfg = {
            "non_r0_max_per_factor_direction_usd": 38.0,
            "non_r0_max_per_factor_direction_nav_pct": 0.25,
            "non_r0_max_per_macro_factor_usd": 80.0,
            "non_r0_max_total_open_exposure_nav_pct": 0.80,
            "max_r1_and_fam_l_daily_net_drawdown_usd": 50.0,
            "max_r1_and_fam_l_daily_gross_loss_usd": 50.0,
            "max_r1_daily_losses_per_sleeve": 10,
            "r1_max_open_risk_usd": 200.0,
        }
        # 1) Crypto pretrade SP2 parity at 30.0549 / 38.00
        harv = types.SimpleNamespace(
            reconciled_nav_usd=160.0,
            total_account_equity=160.0,
            _last_known_collateral=49.96,
            live_bankroll=49.96,
            active_positions={
                "GTRN_BTC_UP_A": {
                    "sleeve_source": "BARBELL_T4C_DERIBIT_SKEW",
                    "title": "Will the price of Bitcoin be above $50,000 on December 12?",
                    "asset": "BTC",
                    "direction": "YES",
                    "cost_basis_usd": 30.0549,
                },
            },
            pending_entry_intents={},
            _grad_tourn_open_positions={},
            _grad_tourn_active_quotes={},
            _prepost_r1_reserved_usd={},
            _prepost_r1_sleeves={},
            _prepost_r1_meta={},
        )
        cand_box = {
            "sleeve_source": "SP2_CRYPTO_BARRIER_ENDGAME_LOCK",
            "title": "Will Bitcoin close above $49,000 today?",
            "asset": "BTC",
            "direction": "YES",
        }
        hr = compute_pretrade_scenario_wall_headroom_usd(
            harv,
            rb_cfg,
            sleeve="SP2_CRYPTO_BARRIER_ENDGAME_LOCK",
            candidate_box=cand_box,
        )
        self.assertEqual(hr, 7.94)
        self.assertIsNone(
            evaluate_pretrade_correlated_scenario_wall(
                harv,
                rb_cfg,
                sleeve="SP2_CRYPTO_BARRIER_ENDGAME_LOCK",
                candidate_box=cand_box,
                candidate_notional_usd=float(hr),
            )
        )

        # 2) Active R1 SP2_NBA_ENDGAME_LOCK compute_r1_scenario_wall_clip_cap_usd sub-cent floor (fd + tot)
        sp2_cand = {
            "sleeve_source": "SP2_NBA_ENDGAME_LOCK",
            "asset": "NBA",
            "event_id": "EV_LAL_BOS",
            "question": "Will the Lakers win?",
            "direction": "YES",
        }
        harv_sp2_fd = types.SimpleNamespace(
            reconciled_nav_usd=161.86,
            total_account_equity=161.86,
            active_positions={
                "SP2_1": {
                    "sleeve": "SP2_NBA_ENDGAME_LOCK",
                    "asset": "NBA",
                    "event_id": "EV_LAL_BOS",
                    "question": "Will the Lakers win?",
                    "direction": "YES",
                    "cost_basis_usd": 32.304,
                    "status": "POSITION_CONFIRMED",
                }
            },
            pending_entry_intents={},
            _grad_tourn_open_positions={},
            _grad_tourn_active_quotes={},
            _prepost_r1_reserved_usd={},
            _prepost_r1_sleeves={},
            _prepost_r1_meta={},
            daily_settled_trades=[],
        )
        # fd_cap=38.00 - 32.304 = 5.696 -> floored to 5.69 (previously rounded up to 5.70 and self-vetoed!).
        r1_fd_cap = compute_r1_scenario_wall_clip_cap_usd(
            harv_sp2_fd, "SP2_NBA_ENDGAME_LOCK", 161.86, rb_cfg, candidate_box=sp2_cand
        )
        self.assertEqual(r1_fd_cap, 5.69)
        self.assertIsNone(
            evaluate_r1_and_faml_daily_loss_breaker(
                harv_sp2_fd,
                rb_cfg,
                sleeve="SP2_NBA_ENDGAME_LOCK",
                candidate_box=sp2_cand,
                candidate_notional_usd=float(r1_fd_cap),
            )
        )

        harv_sp2_tot = types.SimpleNamespace(
            reconciled_nav_usd=161.86,
            total_account_equity=161.86,
            active_positions={
                "GTRN_OTHER": {
                    "sleeve_source": "BARBELL_T2C_DERIBIT_IV",
                    "asset": "ETH",
                    "title": "Will Ethereum be above $3,000?",
                    "direction": "YES",
                    "cost_basis_usd": 121.8949,
                    "status": "POSITION_CONFIRMED",
                }
            },
            pending_entry_intents={},
            _grad_tourn_open_positions={},
            _grad_tourn_active_quotes={},
            _prepost_r1_reserved_usd={},
            _prepost_r1_sleeves={},
            _prepost_r1_meta={},
            daily_settled_trades=[],
        )
        # tot_cap=round(161.86*0.80,2)=129.49 - 121.8949 = 7.5951 -> floored to 7.59.
        r1_tot_cap = compute_r1_scenario_wall_clip_cap_usd(
            harv_sp2_tot, "SP2_NBA_ENDGAME_LOCK", 161.86, rb_cfg, candidate_box=sp2_cand
        )
        self.assertEqual(r1_tot_cap, 7.59)
        self.assertIsNone(
            evaluate_r1_and_faml_daily_loss_breaker(
                harv_sp2_tot,
                rb_cfg,
                sleeve="SP2_NBA_ENDGAME_LOCK",
                candidate_box=sp2_cand,
                candidate_notional_usd=float(r1_tot_cap),
            )
        )

    def test_05_five_share_min_fillable_eliminates_dead_zone_and_ieee754_underflow(self) -> None:
        # Across all 1-cent ticks (0.02..0.99), exact 5*px cent budget yields q_sh >= 5 without +0.05 dead zone.
        for cents in range(2, 100):
            px = cents / 100.0
            min_fill = max(MIN_ORDER_NOTIONAL_USD, round(math.ceil(MIN_ORDER_SHARES * px * 100.0 - 1e-9) / 100.0, 2))
            q_sh = math.floor(min_fill / max(0.02, px) + 1e-9)
            self.assertGreaterEqual(q_sh, MIN_ORDER_SHARES, f"px={px} min_fill={min_fill} -> q_sh={q_sh}")
            if px >= 0.40:
                self.assertAlmostEqual(min_fill, round(5.0 * px, 2), places=2)

        # Step integration: lim_px=0.80 (5*0.80=$4.00) with Scenario Wall headroom=$4.02 posts 5 shares ($4.00) cleanly!
        now_f = 1_800_000_000.0
        posted = []

        class _Ex:
            dry_run = False
            client = object()

            def get_token_order_version(self, _tok):
                return 2

            def get_market_fee_params(self, _cid, _tok=None):
                return (0.0, 1.0)

            def peek_cached_fee_params(self, _cid="", _tok=None):
                return (0.0, 1.0)

            def post_maker_entry_order(self, **kw):
                posted.append(kw)
                return {"success": True, "orderID": "OID_PCL126_402", "price": kw.get("price", 0.80), "shares": 5.0}

        rb_step = {
            "enable_barbell_graduated_live": True,
            "barbell_graduated_tracks": ["T4C_MIDRANGE_DERIBIT_IV_SKEW"],
            "graduated_wave1_allowed_barbell_tracks": [],
            "wave2_deferred_barbell_tracks": [],
            "barbell_max_open_slots": 4,
            "barbell_max_open_nav_pct": 0.45,
            "non_r0_max_per_factor_direction_usd": 12.0,
            "non_r0_max_per_factor_direction_nav_pct": 0.25,
            "non_r0_max_total_open_exposure_nav_pct": 0.80,
        }
        harv = types.SimpleNamespace(
            dry_run=True,
            executor=_Ex(),
            reconciled_nav_usd=100.0,
            total_account_equity=100.0,
            _last_known_collateral=50.0,
            live_bankroll=50.0,
            _grad_tourn_hydrated=True,
            _riskless_boxes_cfg=rb_step,
            active_positions={
                "OPEN_BTC_UP": {
                    "sleeve_source": "BARBELL_T4C_DERIBIT_SKEW",
                    "asset": "BTC",
                    "title": "Will Bitcoin be above $45,000 on December 12?",
                    "direction": "YES",
                    "cost_basis_usd": 7.975,
                }
            },
            pending_entry_intents={},
            closed_positions=[],
        )
        sig = {
            "source": "BARBELL",
            "signal_id": "sig_pcl126_deadzone",
            "emitted_ts": now_f,
            "market_id": "M_PCL126_DEADZONE",
            "condition_id": "CID_PCL126",
            "event_id": "EV_PCL126",
            "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "side": "YES",
            "token_id": "TOK_Y_126",
            "question": "Will Bitcoin be above $50,000 on December 12?",
            "asset": "BTC",
            "p_side_model": 0.86,
            "edge_bps": 600.0,
            "suggested_notional_usd": 10.0,
            "execution_mode": "POST_ONLY_MAKER",
            "end_ts": now_f + 1.25 * 86400.0,
            "_override_book": {
                "bids": [{"price": "0.79", "size": "200"}],
                "asks": [{"price": "0.81", "size": "200"}],
                "_ws_ts": now_f,
            },
        }
        res = step_v14_graduated_tournament_orchestrator(harv, now_ts=now_f, signals_override=[sig])
        self.assertTrue(posted, f"Expected maker quote posted in [4.00, 4.05) window, got actions={res.get('actions')}")
        self.assertEqual(float(posted[0]["notional_usd"]), 4.0)

    def test_06_manifest_permissions_lf_and_ledger_parity(self) -> None:
        rel_test = "tests/test_pcl126_scenario_wall_headroom_floor_fix.py"
        self.assertIn(rel_test, deploy_mod.DEPLOY_MANIFEST)
        self.assertIn(rel_test, deploy_mod.LOCAL_DEPLOYED_MODELS_QA_GATE)

        changed = [
            "src/polymarket_research/stage_c_zero_loss_velocity.py",
            "src/polymarket_research/riskless_protocol_v2_expansion.py",
            "src/polymarket_research/graduated_tournament_live_executor.py",
            "scripts/deploy_polymarket_live.py",
            rel_test,
            "POLICY_CHANGE_LEDGER.md",
            "ops/autonomy/POLICY_CHANGE_LEDGER.md",
        ]
        ok, blocked = PermissionGate().inspect_candidate_diff(changed, "")
        self.assertTrue(ok and not blocked, f"PermissionGate blocked: {blocked}")
        for rel in changed:
            raw = (REPO_ROOT / rel).read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF found in {rel}")
        self.assertEqual(
            (REPO_ROOT / "POLICY_CHANGE_LEDGER.md").read_bytes(),
            (REPO_ROOT / "ops/autonomy/POLICY_CHANGE_LEDGER.md").read_bytes(),
        )


if __name__ == "__main__":
    unittest.main()
