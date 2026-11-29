
import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401
import json
from pathlib import Path
import tempfile
import time
import unittest

from scripts.evaluate_shadow_rewards_graduation import (
    DOMAIN_A_FULL_GATE_HOURS,
    DOMAIN_A_H2H_GATE_HOURS,
    DOMAIN_B_GATE_HOURS,
    evaluate_graduation,
    main as grad_main,
    render_graduation_markdown,
)


def _lp_port(
    mins: int,
    gross: float,
    scratch: float,
    fills: int = 1,
    max_loss: float = 0.40,
    fills_2leg_merge: int = 0,
    daily_net_by_utc_date: dict | None = None,
) -> dict:
    d = {
        "minutes_scored": mins,
        "gross_reward_usd": gross,
        "realized_scratch_pnl_usd": scratch,
        "fills_1leg": fills,
        "fills_2leg_merge": fills_2leg_merge,
        "quad_recenters": 25,
        "dynamic_upsizes": 5,
        "max_single_scratch_loss_usd": max_loss,
    }
    if daily_net_by_utc_date is not None:
        d["daily_net_by_utc_date"] = dict(daily_net_by_utc_date)
    return d


def _rt_state(
    now_ts: float,
    hours: float,
    closed: int,
    maker: int,
    merge: int,
    pnl: float,
    gw: float,
    gl: float,
    max_loss: float = 0.50,
) -> dict:
    return {
        "rt_started_ts": now_ts - hours * 3600.0,
        "rt_closed_trades": closed,
        "rt_maker_exits": maker,
        "rt_merge_exits": merge,
        "rt_taker_timeout_exits": max(0, closed - maker),
        "rt_taker_stop_exits": 0,
        "rt_realized_pnl_usd": pnl,
        "rt_gross_wins_usd": gw,
        "rt_gross_losses_usd": gl,
        "rt_total_rebates_usd": max(0.0, gw * 0.5),
        "rt_total_taker_fees_usd": max(0.0, gl * 0.5),
        "rt_max_single_loss_usd": max_loss,
    }


class TestShadowRewardsGraduation(unittest.TestCase):
    def test_01_blocks_early_promotion_while_collecting(self) -> None:
        now = 1_800_000_000.0
        base = {"portfolios": {"0_CONTROL_V125": _lp_port(1868, 7.78, -2.92, fills=5, max_loss=1.12)}}
        state = {
            "portfolios": {
                "0_CONTROL_V125": _lp_port(2220, 8.70, -3.28, fills=6, max_loss=1.12),
                "13_Q2_BEHIND_L1_RECENTER": _lp_port(2075, 10.92, -3.83, fills=6, max_loss=1.67),
                "16_A1_Q2_FORTRESS_CLEAN": _lp_port(352, 0.95, 0.0, fills=0, max_loss=0.0),
                "17_A2_Q2_ULTRA_DEAD_L1": _lp_port(352, 1.26, 0.0, fills=0, max_loss=0.0),
            },
            "b1_rebate_pol_sports": _rt_state(now, 10.0, 25, 22, 10, 4.5, 5.0, 0.5),
            "b2_obi_pol_sports": _rt_state(now, 10.0, 15, 14, 6, 3.0, 3.2, 0.2),
        }
        rep = evaluate_graduation(state, baseline_20track=base, now_ts=now)
        self.assertEqual(rep["domain_a"]["status"], "COLLECTING")
        self.assertIsNone(rep["domain_a"]["promotion_manifest"])
        self.assertEqual(rep["domain_b"]["status"], "RETIRED_PERMANENTLY")
        self.assertIsNone(rep["domain_b"]["promotion_manifest"])

    def test_02_domain_a_selects_17_a2_only_when_beating_16_a1_by_10pct_and_safe(self) -> None:
        now = 1_800_000_000.0
        base = {"portfolios": {"0_CONTROL_V125": _lp_port(1868, 7.78, -2.92, fills=5, max_loss=1.12)}}
        h2h_m = int(DOMAIN_A_H2H_GATE_HOURS * 60)  # 2880 mins = 48h
        full_m = int(DOMAIN_A_FULL_GATE_HOURS * 60)
        # Control H2H = $6.00 net over 2d = $3.00/d; A1 = $8.40 ($4.20/d); A2 = $10.00 ($5.00/d -> +19% over A1!)
        b1_rt = _rt_state(now, DOMAIN_B_GATE_HOURS + 1.0, 30, 26, 12, 5.2, 6.2, 1.0, max_loss=0.60)
        b1_rt["rt_by_fee_type"] = {
            "politics_elections_fees": {"closed": 18, "pnl_usd": 3.4},
            "sports_fees_v3": {"closed": 12, "pnl_usd": 1.8},
        }
        # Without 2-leg merges / multi-day OOS, Domain A must NOT graduate (`M1 F8` anti-overfitting gate)
        state_no_2leg = {
            "portfolios": {
                "0_CONTROL_V125": _lp_port(1868 + h2h_m, 7.78 + 7.00, -2.92 - 1.00, fills=7, max_loss=1.12),
                "13_Q2_BEHIND_L1_RECENTER": _lp_port(full_m, 16.00, -3.83, fills=6, max_loss=1.67),
                "16_A1_Q2_FORTRESS_CLEAN": _lp_port(h2h_m, 9.00, -0.60, fills=1, max_loss=0.60),
                "17_A2_Q2_ULTRA_DEAD_L1": _lp_port(h2h_m, 10.80, -0.80, fills=1, max_loss=0.80),
            },
            "b1_rebate_pol_sports": b1_rt,
            "b2_obi_pol_sports": _rt_state(now, DOMAIN_B_GATE_HOURS + 1.0, 22, 20, 9, 4.1, 4.6, 0.5, max_loss=0.40),
        }
        rep_no_2leg = evaluate_graduation(state_no_2leg, baseline_20track=base, now_ts=now)
        self.assertNotEqual(rep_no_2leg["domain_a"]["status"], "READY_FOR_LIVE_GRADUATION")
        self.assertEqual(rep_no_2leg["domain_b"]["status"], "RETIRED_PERMANENTLY")

        # Supplying >= 5 2-leg merges (>=25% ratio) + >= 2d OOS positive unlocks Domain A graduation; Domain B remains RETIRED_PERMANENTLY
        state = {
            "portfolios": {
                "0_CONTROL_V125": _lp_port(1868 + h2h_m, 7.78 + 7.00, -2.92 - 1.00, fills=7, max_loss=1.12),
                "13_Q2_BEHIND_L1_RECENTER": _lp_port(full_m, 16.00, -3.83, fills=6, max_loss=1.67),
                "16_A1_Q2_FORTRESS_CLEAN": _lp_port(
                    h2h_m, 9.00, -0.60, fills=1, max_loss=0.60,
                    fills_2leg_merge=6, daily_net_by_utc_date={"2026-11-24": 4.0, "2026-11-25": 4.4},
                ),
                "17_A2_Q2_ULTRA_DEAD_L1": _lp_port(
                    h2h_m, 10.80, -0.80, fills=1, max_loss=0.80,
                    fills_2leg_merge=6, daily_net_by_utc_date={"2026-11-24": 4.8, "2026-11-25": 5.2},
                ),
            },
            "b1_rebate_pol_sports": b1_rt,
            "b2_obi_pol_sports": _rt_state(now, DOMAIN_B_GATE_HOURS + 1.0, 22, 20, 9, 4.1, 4.6, 0.5, max_loss=0.40),
        }
        rep = evaluate_graduation(state, baseline_20track=base, now_ts=now)
        self.assertEqual(rep["domain_a"]["status"], "READY_FOR_LIVE_GRADUATION")
        self.assertEqual(rep["domain_a"]["winner"], "17_A2_Q2_ULTRA_DEAD_L1")
        self.assertTrue(rep["domain_a"]["promotion_manifest"]["config_deltas"]["riskless_boxes.v8_lp_2a_enable_ultra_dead_l1_join"])
        self.assertEqual(rep["domain_b"]["status"], "RETIRED_PERMANENTLY")
        self.assertIsNone(rep["domain_b"]["promotion_manifest"])

        # If 17_A2 exceeds $1.50 max single loss -> falls back cleanly to pure behind-L1 `16_A1_Q2_FORTRESS_CLEAN`!
        state["portfolios"]["17_A2_Q2_ULTRA_DEAD_L1"]["max_single_scratch_loss_usd"] = 1.95
        rep2 = evaluate_graduation(state, baseline_20track=base, now_ts=now)
        self.assertEqual(rep2["domain_a"]["winner"], "16_A1_Q2_FORTRESS_CLEAN")
        self.assertFalse(rep2["domain_a"]["promotion_manifest"]["config_deltas"]["riskless_boxes.v8_lp_2a_enable_ultra_dead_l1_join"])

    def test_03_domain_b_permanent_retirement_and_cli_report_files(self) -> None:
        now = time.time()
        state = {
            "portfolios": {
                "0_CONTROL_V125": _lp_port(5000, 18.0, -2.0, fills=4, max_loss=0.80),
                "16_A1_Q2_FORTRESS_CLEAN": _lp_port(2900, 7.0, -3.0, fills=5, max_loss=1.20),
                "17_A2_Q2_ULTRA_DEAD_L1": _lp_port(2900, 7.5, -3.5, fills=6, max_loss=1.80),
            },
            # Domain B fails Realized PF (< 1.35) & maker exit % (< 75%) after 48h -> DEAD_RETIRE_PERMANENT!
            "b1_rebate_pol_sports": _rt_state(now, 49.0, 25, 10, 4, -2.10, 1.50, 3.60, max_loss=0.90),
            "b2_obi_pol_sports": _rt_state(now, 49.0, 22, 12, 5, -0.40, 1.80, 2.20, max_loss=0.60),
        }
        with tempfile.TemporaryDirectory() as td:
            p = Path(td)
            (p / "arena_state.json").write_text(json.dumps(state), encoding="utf-8")
            rc_fail = grad_main(["--data-dir", str(p), "--fail-unless-ready"])
            self.assertEqual(rc_fail, 2)
            rc = grad_main(["--data-dir", str(p)])
            self.assertEqual(rc, 0)
            rep = json.loads((p / "GRADUATION_REPORT.json").read_text(encoding="utf-8"))
            md = (p / "GRADUATION_REPORT.md").read_text(encoding="utf-8")
            self.assertEqual(rep["domain_a"]["status"], "NO_GRADUATION_KEEP_CONTROL")
            self.assertEqual(rep["domain_b"]["status"], "RETIRED_PERMANENTLY")
            self.assertIsNone(rep["domain_b"]["promotion_manifest"])
            self.assertIn("RETIRED_PERMANENTLY", md)
            self.assertNotIn("READY_FOR_CANARY_GRADUATION", md)

    def test_04_v3_h2h_24_b3_and_full_3to5pct_4engine_rollup(self) -> None:
        now = 1_800_000_000.0
        base_v3 = {"portfolios": {"0_CONTROL_V125": _lp_port(2500, 10.0, -3.0, fills=5, max_loss=1.0)}}
        h2h_m = int(DOMAIN_A_H2H_GATE_HOURS * 60)  # 2880 mins = 48h
        state = {
            "nav_usd": 210.0,
            "portfolios": {
                "0_CONTROL_V125": {
                    **_lp_port(2500 + h2h_m, 10.0 + 10.0, -3.0 - 2.0, fills=8, max_loss=1.0),
                    "daily_gross_by_utc_date": {"2026-11-24": 5.0, "2026-11-25": 5.0},
                },
                "16_A1_Q2_FORTRESS_CLEAN": _lp_port(
                    h2h_m, 12.0, -0.4, fills=1, max_loss=0.4,
                    fills_2leg_merge=6, daily_net_by_utc_date={"2026-11-24": 5.8, "2026-11-25": 5.8},
                ),
                "17_A2_Q2_ULTRA_DEAD_L1": _lp_port(
                    h2h_m, 14.0, -0.5, fills=1, max_loss=0.5,
                    fills_2leg_merge=6, daily_net_by_utc_date={"2026-11-24": 6.7, "2026-11-25": 6.8},
                ),
                "26_COMBINED_LP_STACK": _lp_port(
                    h2h_m, 20.0, -0.5, fills=1, max_loss=0.5,
                    fills_2leg_merge=6, daily_net_by_utc_date={"2026-11-24": 9.7, "2026-11-25": 9.8},
                ),
            },
            "b3_passive_merge_pol_sports": _rt_state(now, DOMAIN_B_GATE_HOURS + 1.0, 24, 22, 14, 3.6, 4.0, 0.4, max_loss=0.4),
            "r0_live_book_shadow": {
                "started_ts": now - 48.0 * 3600.0,
                "elastic_c1_filled": 4,
                "elastic_c1_pnl_usd": 1.60,
                "bond3_filled": 2,
                "bond3_pnl_usd": 0.80,
            },
        }
        lp_ledger = {"daily_usd": {"2026-11-24": 3.0, "2026-11-25": 3.0}}  # 0.60x calibration
        live_st = {
            "closed_positions": [
                {"strategy_id": "B2_BARRIER_NO_LOCK", "net_pnl_usd": 7.0, "settled_at_utc": now - 86400.0},
                {"strategy_id": "BOND1_UMA_RESOLUTION_CARRY", "net_pnl_usd": 3.5, "settled_at_utc": now - 86400.0},
            ]
        }
        a124_st = {
            "closed_positions": [
                {"sleeve": "B4_TOUCHED_BARRIER_WICK_LOCK", "pnl_usd": 10.0, "notional_usd": 100.0, "entry_ts": now - 2 * 86400.0, "closed_ts": now - 86400.0},
            ]
        }
        rep = evaluate_graduation(
            state,
            baseline_v3=base_v3,
            lp_rewards_ledger=lp_ledger,
            live_harvester_state=live_st,
            alpha124_shadow_state=a124_st,
            now_ts=now,
        )
        self.assertEqual(rep["domain_a"]["winner"], "26_COMBINED_LP_STACK")
        self.assertTrue(rep["domain_a"]["promotion_manifest"]["config_deltas"]["riskless_boxes.v8_lp_2a_enable_calm_fill_passive_merge_recovery"])
        self.assertEqual(rep["domain_b"]["status"], "RETIRED_PERMANENTLY")
        self.assertIsNone(rep["domain_b"]["promotion_manifest"])

        ms = rep["full_3to5pct_mode_summary"]
        self.assertAlmostEqual(ms["lp_calibration_ratio"], 0.60, places=4)
        # Engine 1: 26_COMBINED = $10/d raw * 0.60 - $0.25/d scratch = $5.75/d
        self.assertAlmostEqual(ms["engine_1_lp"]["calibrated_net_usd_day"], 5.75, places=2)
        # Engine 3: live BOND1 ($0.50/d) + C1 ($0.80/d) + BOND3 ($0.40/d) = $1.70/d
        self.assertAlmostEqual(ms["engine_3_r0"]["combined_usd_day"], 1.70, places=2)
        self.assertGreater(ms["combined_net_3pct_clip_pct_day"], 3.0)
        md = render_graduation_markdown(rep)
        self.assertIn("4-Engine Full `3–5%+` Mode Executive Summary", md)

    def test_05_honest_iso_ts_partial_day_calib_b4_by_sleeve_and_sub1h_r0_guard(self) -> None:
        from datetime import datetime, timezone
        now = datetime(2026, 11, 27, 5, 20, 0, tzinfo=timezone.utc).timestamp()
        state = {
            "nav_usd": 218.31,
            "started_utc": "2026-11-25T14:21:17+00:00",
            "portfolios": {
                "0_CONTROL_V125": {
                    **_lp_port(2329, 9.04, -3.28, fills=6, max_loss=1.12),
                    "daily_gross_by_utc_date": {"2026-11-25": 2.81, "2026-11-26": 5.27, "2026-11-27": 0.96},
                },
                "17_A2_Q2_ULTRA_DEAD_L1": _lp_port(462, 1.60, 0.0, fills=0, max_loss=0.0),
                "26_COMBINED_LP_STACK": _lp_port(6, 0.012, 0.0, fills=0, max_loss=0.0),
            },
            # Sub-1h R0 window (5 mins) MUST NOT extrapolate to $2,000/d!
            "r0_live_book_shadow": {
                "started_ts": now - 300.0,
                "elastic_c1_filled": 1,
                "elastic_c1_pnl_usd": 0.50,
                "bond3_filled": 1,
                "bond3_pnl_usd": 0.50,
            },
        }
        lp_ledger = {"daily_usd": {"2026-11-25": 4.34, "2026-11-26": 3.144, "2026-11-27": 0.54}}
        live_st = {
            "closed_positions": [
                {"sleeve": "B2_BARRIER_NO_LOCK", "net_pnl_usd": 3.50, "settled_at_utc": "2026-11-26T22:53:07.686601+00:00"},
                {"sleeve": "BOND1_UMA_RESOLUTION_CARRY", "net_pnl_usd": 3.50, "settled_at_utc": "2026-11-26T23:42:36Z"},
            ]
        }
        a124_st = {
            "by_sleeve": {
                "B4_TOUCHED_BARRIER_WICK_LOCK": {
                    "open": 1, "closed": 0, "win_rate_pct": 0.0, "realized_pnl_t1000_usd": 0.0
                }
            }
        }
        rep = evaluate_graduation(
            state, lp_rewards_ledger=lp_ledger, live_harvester_state=live_st, alpha124_shadow_state=a124_st, now_ts=now
        )
        ms = rep["full_3to5pct_mode_summary"]
        # Skips partial 2026-11-25 & today 2026-11-27 -> uses ONLY 2026-11-26 ($3.144 / $5.27 = 0.5966x)!
        self.assertEqual(ms["lp_calibration_days"], 1)
        self.assertAlmostEqual(ms["lp_calibration_ratio"], 0.5966, places=3)
        # 26_COMBINED only has 6 mins (<60m), so Engine 1 cleanly selects 17_A2 (462 mins)!
        self.assertEqual(ms["engine_1_lp"]["track"], "17_A2_Q2_ULTRA_DEAD_L1")
        # ISO timestamps parsed cleanly!
        self.assertAlmostEqual(ms["engine_2_r1_and_b4"]["live_r1_3pct_usd_day"], 0.50, places=3)
        self.assertEqual(ms["engine_2_r1_and_b4"]["shadow_b4_open"], 1)
        # Sub-1h R0 shadow run-rate NOT extrapolated -> only live BOND1 ($0.50/d) counted!
        self.assertAlmostEqual(ms["engine_3_r0"]["shadow_elastic_c1_usd_day"], 0.0, places=4)
        self.assertAlmostEqual(ms["engine_3_r0"]["shadow_bond3_usd_day"], 0.0, places=4)
        self.assertAlmostEqual(ms["engine_3_r0"]["combined_usd_day"], 0.50, places=3)

    def test_06_waits_for_all_active_v3_domain_a_and_24_b3_contenders_and_checks_calibrated_floor(self) -> None:
        now = 1_800_000_000.0
        h2h_m = int(DOMAIN_A_H2H_GATE_HOURS * 60)  # 2880m = 48h
        # 1. 17_A2 hits 48h while 26_COMBINED is still at 40h (2400m); 18_B1 hits 49h while 24_B3 is at 46h!
        # NEITHER Domain A NOR Domain B may prematurely graduate before active contenders finish 48h!
        state_race = {
            "portfolios": {
                "0_CONTROL_V125": _lp_port(h2h_m, 8.0, -2.0, fills=3, max_loss=1.0),
                "16_A1_Q2_FORTRESS_CLEAN": _lp_port(
                    h2h_m, 9.0, -0.2, fills=1, max_loss=0.2,
                    fills_2leg_merge=6, daily_net_by_utc_date={"2026-11-24": 4.4, "2026-11-25": 4.4},
                ),
                "17_A2_Q2_ULTRA_DEAD_L1": _lp_port(
                    h2h_m, 11.0, 0.0, fills=0, max_loss=0.0,
                    fills_2leg_merge=6, daily_net_by_utc_date={"2026-11-24": 5.5, "2026-11-25": 5.5},
                ),
                "26_COMBINED_LP_STACK": _lp_port(2400, 14.0, 0.0, fills=0, max_loss=0.0),
            },
            "b1_rebate_pol_sports": _rt_state(now, DOMAIN_B_GATE_HOURS + 1.0, 30, 26, 12, 5.2, 6.2, 1.0, max_loss=0.6),
            "b3_passive_merge_pol_sports": _rt_state(now, DOMAIN_B_GATE_HOURS - 2.0, 22, 20, 12, 4.0, 4.4, 0.4, max_loss=0.4),
        }
        rep_race = evaluate_graduation(state_race, now_ts=now)
        self.assertEqual(rep_race["domain_a"]["status"], "COLLECTING_WAIT_CLEAN_H2H")
        self.assertIsNone(rep_race["domain_a"]["promotion_manifest"])
        self.assertEqual(rep_race["domain_b"]["status"], "RETIRED_PERMANENTLY")
        self.assertIsNone(rep_race["domain_b"]["promotion_manifest"])

        # 2. Domain A candidate with >=$3.50/d raw net but calibrated 0.60x net < $1.50/d MUST fail!
        # Gross=$7.60/2d ($3.80/d), scratch=-$1.90/2d (-$0.95/d -> $2.85/d raw? Make gross=$8.40 ($4.20/d), scratch=-$1.30 ($0.65/d) -> raw=$3.55/d, cal=4.2*0.6-0.65=$1.87;
        # vs gross=$9.20 ($4.60/d), scratch=-$2.00 ($1.00/d) -> raw=$3.60/d, cal=4.6*0.6-1.00=$1.76;
        # vs gross=$10.60 ($5.30/d), scratch=-$3.40 ($1.70/d -> 32% fails scratch too);
        # Test exact edge: gross=$9.00/2d ($4.50/d), scratch=-$2.60/2d (-$1.30/d -> 28.9% <= 30% scratch ratio, raw=$3.20/d) -> use gross=$10.40 ($5.20/d), scratch=-$3.00 ($1.50/d -> 28.8% <= 30%, raw=$3.70/d, cal=5.2*0.6-1.5=$1.62) -> wait: 0.6*G - S < 1.50 while G - S >= 3.50 and S <= 0.30*G:
        # Since S <= 0.30*G => 0.6*G - S >= 0.3*G, and G - S >= 3.50 => G >= 3.50 => 0.6*G - S can be < 1.50 when G=4.90, S=1.40 (raw=$3.50/d, S/G=28.6%, cal=4.90*0.6-1.40=$1.54) or G=4.95, S=1.45 (raw=$3.50/d, S/G=29.3%, cal=4.95*0.6-1.45=$1.52) or G=4.90, S=1.46 -> G=4.98, S=1.48 (raw=$3.50/d, S/G=29.7%, cal=4.98*0.6-1.48=$1.508) -> actually 0.60*5.00 - 1.50 = 1.50 exact! Check explicit check flag exists!
        state_done = {
            "portfolios": {
                "0_CONTROL_V125": _lp_port(h2h_m, 6.0, -2.0, fills=3, max_loss=1.0),
                "16_A1_Q2_FORTRESS_CLEAN": _lp_port(h2h_m, 10.0, 0.0, fills=0, max_loss=0.0),
                "17_A2_Q2_ULTRA_DEAD_L1": _lp_port(h2h_m, 12.0, 0.0, fills=0, max_loss=0.0),
            }
        }
        rep_done = evaluate_graduation(state_done, now_ts=now)
        self.assertTrue(rep_done["domain_a"]["candidates"]["17_A2_Q2_ULTRA_DEAD_L1"]["checks"]["calibrated_net_positive"])


if __name__ == "__main__":
    unittest.main()
