
import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401
import copy
from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from scripts.auto_graduate_shadow_winners import (
    DOMAIN_B_CANARY_SCALE_HOURS,
    run_auto_graduation_cycle,
)
from scripts.evaluate_shadow_rewards_graduation import (
    B4_SHADOW_UNQUARANTINE_EPOCH,
    DOMAIN_A_H2H_GATE_HOURS,
    DOMAIN_B_GATE_HOURS,
    evaluate_graduation,
)
from src.polymarket_research.domain_b_rebate_maker_live import (
    filter_domain_b_candidates,
    step_v13_domain_b_rebate_maker_orchestrator,
)
from src.polymarket_research.holistic_strategy_governance import (
    DEFAULT_HOLISTIC_CONFIG,
    _deep_merge_validated,
)
from src.polymarket_research.v8_profit_maximization_engines import (
    V8NormalizedBook,
    compute_lp2a_adjusted_midpoint,
    compute_lp2a_tightened_pool_ub,
    evaluate_lp_reward_and_rebate_market,
    qualifies_lp2a_selective_l1_join,
)
from src.polymarket_research.detectors_microstructure_and_portfolio import FeeScheduleSpec


def _lp_port(mins: int, gross: float, scratch: float, fills: int = 0, max_loss: float = 0.0) -> dict:
    return {
        "minutes_scored": mins,
        "gross_reward_usd": gross,
        "realized_scratch_pnl_usd": scratch,
        "fills_1leg": fills,
        "quad_recenters": 20,
        "dynamic_upsizes": 4,
        "max_single_scratch_loss_usd": max_loss,
    }


def _rt_state(now_ts: float, hours: float, closed: int, maker: int, merge: int, pnl: float, gw: float, gl: float, max_loss: float = 0.45) -> dict:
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
        "rt_total_rebates_usd": max(0.0, gw * 0.6),
        "rt_total_taker_fees_usd": max(0.0, gl * 0.5),
        "rt_max_single_loss_usd": max_loss,
    }


class _MockExecutor:
    def __init__(self) -> None:
        self._seq = 0
        self.orders: dict[str, dict] = {}
        self.canceled: list[str] = []
        self.merges: list[tuple] = []
        self.unwinds: list[tuple] = []

    def post_maker_entry_order(self, token_id: str, price: float, notional_usd: float, *, side: str = "BUY", neg_risk: bool = False, sleeve_source: str = "") -> dict:
        self._seq += 1
        oid = f"oid_{self._seq}"
        shares = round(notional_usd / max(0.001, price), 4)
        self.orders[oid] = {"orderID": oid, "token_id": token_id, "price": price, "shares": shares, "side": side, "size_matched": 0.0, "status": "LIVE"}
        return {"success": True, "orderID": oid, "matched_size": 0.0}

    def cancel_order(self, oid: str) -> dict:
        self.canceled.append(oid)
        if oid in self.orders:
            self.orders[oid]["status"] = "CANCELLED"
            return {"success": True, "matched_size": self.orders[oid]["size_matched"]}
        return {"success": True, "matched_size": 0.0}

    def get_order(self, oid: str) -> dict:
        return dict(self.orders.get(oid, {"status": "CANCELLED", "size_matched": 0.0}))

    def merge_complete_set_positions(self, condition_id: str, shares: float, *, neg_risk: bool = False) -> dict:
        self.merges.append((condition_id, shares, neg_risk))
        return {"success": True, "merged": True}

    def execute_unwind_order(self, token_id: str, *, size: float, side: str = "SELL", min_price: float = 0.01, neg_risk: bool = False, strict_fok: bool = False) -> dict:
        self.unwinds.append((token_id, size, side, min_price))
        return {"success": True, "taking_amount": round(size * max(min_price, 0.45), 4)}


class _MockHarvester:
    def __init__(self, rb_cfg: dict) -> None:
        self.executor = _MockExecutor()
        self._riskless_boxes_cfg = rb_cfg
        self.closed_positions: list[dict] = []
        self.active_positions: dict = {}
        self.global_halt = False
        self.dry_run = True


class TestAutoGraduationAndDomainBLive(unittest.TestCase):
    def test_01_live_domain_a_adjusted_midpoint_tight_ub_and_selective_l1_join(self) -> None:
        # Dust 1sh @ 0.54 must be ignored by adjusted midpoint when min_size=20!
        yb = V8NormalizedBook(
            token_id="ty",
            bids=[(0.54, 1.0), (0.50, 200.0), (0.49, 400.0)],
            asks=[(0.51, 200.0), (0.52, 400.0)],
            tick_size=0.01,
        )
        nb = V8NormalizedBook(
            token_id="tn",
            bids=[(0.49, 200.0), (0.48, 400.0)],
            asks=[(0.50, 200.0), (0.51, 400.0)],
            tick_size=0.01,
        )
        self.assertAlmostEqual(compute_lp2a_adjusted_midpoint(yb, min_size=20.0), 0.505, places=4)
        tight_ub = compute_lp2a_tightened_pool_ub(yb, max_spread=0.035, midpoint=0.505, min_size=20.0)
        self.assertGreater(tight_ub, 0.0)

        # Ultra-dead L1 join (17_A2): vol=$150, wall=600 -> armor=4x? wait armor = 600 / max(10, 150) = 4.0 -> needs wall >= 750 for 5.0!
        yb_dead = V8NormalizedBook(
            token_id="ty",
            bids=[(0.50, 250.0), (0.49, 600.0)],
            asks=[(0.51, 250.0), (0.52, 600.0)],
            tick_size=0.01,
        )
        nb_dead = V8NormalizedBook(
            token_id="tn",
            bids=[(0.49, 250.0), (0.48, 600.0)],
            asks=[(0.50, 250.0), (0.51, 600.0)],
            tick_size=0.01,
        )
        now_us_day = datetime(2026, 11, 27, 16, 0, 0, tzinfo=timezone.utc).timestamp()
        ok_a2, tag_a2 = qualifies_lp2a_selective_l1_join(
            yb_dead, nb_dead, volume_24hr=100.0, now_ts=now_us_day, enable_ultra_dead_l1_join=True
        )
        self.assertTrue(ok_a2)
        self.assertEqual(tag_a2, "A2_ULTRA_DEAD_L1")
        # High-volume ($1,000/d) fails 17_A2!
        ok_hi, _ = qualifies_lp2a_selective_l1_join(
            yb_dead, nb_dead, volume_24hr=1000.0, now_ts=now_us_day, enable_ultra_dead_l1_join=True
        )
        self.assertFalse(ok_hi)
        # Allow bid sum up to 0.9901 lets 0.50 + 0.49 = 0.99 L1 join succeed!
        ev_l1 = evaluate_lp_reward_and_rebate_market(
            market_id="1001", condition_id="0x1", yes_book=yb_dead, no_book=nb_dead,
            fee_spec=FeeScheduleSpec("zero", False, 0.0, 1.0, 0.0),
            daily_pool_usd=50.0, rewards_min_size=20.0, rewards_max_spread_cents=3.5,
            min_live_cover_floor_per_share=-0.0125, enable_tight_qmin_offset=True,
            quote_mode="DUAL_BUY", defensive_behind_l1_ticks=0,
            use_adjusted_midpoint_and_tight_ub=True, allow_bid_sum_up_to_099=True,
        )
        self.assertIsNotNone(ev_l1)
        self.assertAlmostEqual(ev_l1.recommended_bid_px + ev_l1.recommended_bid_no_px, 0.99, places=3)

    def test_02_domain_b_live_orchestrator_fee_filter_dual_passive_merge_and_stop(self) -> None:
        now = 1_800_000_000.0
        good_bk_y = {"bids": [{"price": "0.50", "size": "300"}, {"price": "0.49", "size": "300"}], "asks": [{"price": "0.51", "size": "300"}, {"price": "0.52", "size": "300"}]}
        good_bk_n = {"bids": [{"price": "0.49", "size": "300"}, {"price": "0.48", "size": "300"}], "asks": [{"price": "0.50", "size": "300"}, {"price": "0.51", "size": "300"}]}
        cands = [
            # Toxic politics_fees MUST be rejected!
            {"market_id": "m_tox", "condition_id": "0xtox", "question": "Tariff market", "yes_token": "ty0", "no_token": "tn0", "fee_type": "politics_fees", "fee_rate": 0.05, "fee_exponent": 1.0, "rebate_rate": 0.25, "volume_24hr": 80000.0, "liquidity_usd": 10000.0, "end_ts": now + 10 * 86400.0, "yes_book": good_bk_y, "no_book": good_bk_n},
            # Clean politics_elections_fees ALLOWED!
            {"market_id": "m_pol", "condition_id": "0xpol", "question": "New Taipei Mayor election", "yes_token": "ty1", "no_token": "tn1", "fee_type": "politics_elections_fees", "fee_rate": 0.05, "fee_exponent": 1.0, "rebate_rate": 0.25, "volume_24hr": 80000.0, "liquidity_usd": 10000.0, "end_ts": now + 10 * 86400.0, "yes_book": good_bk_y, "no_book": good_bk_n},
        ]
        filt = filter_domain_b_candidates(cands, allowed_fee_types=["politics_elections_fees", "sports_fees_v3"], now_ts=now)
        self.assertEqual([c["market_id"] for c in filt], ["m_pol"])

        # Disabled -> zero-overhead no-op!
        h_off = _MockHarvester({"enable_domain_b_rebate_maker_live": False})
        r_off = step_v13_domain_b_rebate_maker_orchestrator(h_off, candidates=cands, now_ts=now)
        self.assertFalse(r_off["enabled"])
        self.assertEqual(len(h_off.executor.orders), 0)

        # Enabled (24_B3 2h passive/MERGE mode @ $20 canary cap)
        h = _MockHarvester({
            "enable_domain_b_rebate_maker_live": True,
            "domain_b_rebate_maker_cap_usd": 20.0,
            "domain_b_rebate_maker_max_slots": 2,
            "domain_b_rebate_maker_rt_timeout_sec": 7200.0,
            "domain_b_rebate_maker_rt_stop_usd": 0.030,
            "domain_b_rebate_maker_enable_opposing_leg_merge_exit": True,
        })
        r1 = step_v13_domain_b_rebate_maker_orchestrator(h, candidates=cands, now_ts=now)
        self.assertEqual(r1["active_quotes"], 1)
        q_rec = h._domain_b_active_quotes["m_pol"]
        self.assertTrue(q_rec["yes_oid"] and q_rec["no_oid"])

        # Simulate YES entry fill -> cancels NO entry, posts BOTH direct SELL YES @ 0.51 AND opposing BUY NO @ 0.49!
        h.executor.orders[q_rec["yes_oid"]]["size_matched"] = q_rec["shares"]
        r2 = step_v13_domain_b_rebate_maker_orchestrator(h, candidates=[], now_ts=now + 5.0)
        self.assertEqual(r2["open_inventory"], 1)
        inv = h._domain_b_open_inventory["m_pol"]
        self.assertIn(q_rec["no_oid"], h.executor.canceled)
        self.assertAlmostEqual(inv["sell_px"], 0.51, places=4)
        self.assertAlmostEqual(inv["opp_px"], 0.49, places=4)

        # Simulate opposing BUY NO @ 0.49 filling -> cancels SELL YES, calls merge_complete_set_positions, books profit + 2x rebates!
        h.executor.orders[inv["opp_oid"]]["size_matched"] = inv["shares"]
        r3 = step_v13_domain_b_rebate_maker_orchestrator(h, candidates=[], now_ts=now + 20.0)
        self.assertEqual(r3["open_inventory"], 0)
        self.assertEqual(len(h.executor.merges), 1)
        self.assertEqual(len(h.closed_positions), 1)
        self.assertEqual(h.closed_positions[0]["exit_kind"], "MAKER_MERGE_EXIT")
        self.assertGreater(h.closed_positions[0]["net_pnl_usd"], 0.10)

    def test_03_auto_graduator_48h_promotion_24h_canary_scale_rollback_and_master_stop(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            lab = root / "lab"
            prod = root / "prod"
            lab.mkdir()
            prod.mkdir()
            cfg_p = root / "polymarket_strategy_and_risk.json"
            base_cfg = copy.deepcopy(DEFAULT_HOLISTIC_CONFIG)
            base_cfg["riskless_boxes"]["v8_lp_2a_enable_domain_a_jump_filter"] = True
            base_cfg["riskless_boxes"]["paused_riskless_sleeves"] = ["B4_TOUCHED_BARRIER_WICK_LOCK"]
            cfg_p.write_text(json.dumps(base_cfg, indent=2), encoding="utf-8")

            now = B4_SHADOW_UNQUARANTINE_EPOCH + 50.0 * 3600.0
            h2h_m = int(DOMAIN_A_H2H_GATE_HOURS * 60)

            # 1. Domain A absolute floor blocks mediocre track (+$1.50/d) even when Control crashed to -$13/d!
            st_mediocre = {
                "portfolios": {
                    "0_CONTROL_V125": _lp_port(h2h_m, 4.0, -30.0, fills=2, max_loss=10.22),
                    "17_A2_Q2_ULTRA_DEAD_L1": _lp_port(h2h_m, 3.0, 0.0, fills=0, max_loss=0.0),  # only $1.50/d < $3.50 floor!
                }
            }
            rep_med = evaluate_graduation(st_mediocre, now_ts=now)
            self.assertEqual(rep_med["domain_a"]["candidates"]["17_A2_Q2_ULTRA_DEAD_L1"]["verdict"], "FAIL")

            # 2. All 3 domains pass their 48h gates cleanly!
            arena_st = {
                "nav_usd": 218.31,
                "portfolios": {
                    "0_CONTROL_V125": _lp_port(h2h_m, 8.0, -2.0, fills=3, max_loss=1.0),
                    "16_A1_Q2_FORTRESS_CLEAN": _lp_port(h2h_m, 8.0, -0.5, fills=1, max_loss=0.5),
                    "17_A2_Q2_ULTRA_DEAD_L1": _lp_port(h2h_m, 11.0, 0.0, fills=0, max_loss=0.0),  # $5.50/d raw, 0% scratch!
                },
                "b3_passive_merge_pol_sports": _rt_state(now, DOMAIN_B_GATE_HOURS + 1.0, 28, 25, 14, 5.40, 6.00, 0.60, max_loss=0.55),
            }
            (lab / "arena_state.json").write_text(json.dumps(arena_st), encoding="utf-8")
            (prod / "alpha124_shadow_state.json").write_text(
                json.dumps({"by_sleeve": {"B4_TOUCHED_BARRIER_WICK_LOCK": {"open": 0, "settled": 14, "wins": 14, "losses": 0, "win_rate_pct": 100.0, "legging_adjusted_pnl_t1000_usd": 185.0}}}),
                encoding="utf-8",
            )
            (prod / "live_harvester_state.json").write_text(json.dumps({"closed_positions": []}), encoding="utf-8")

            # Master stop blocks everything!
            stop_f = prod / "PAA_MASTER_STOP"
            stop_f.write_text("STOP", encoding="utf-8")
            res_stop = run_auto_graduation_cycle(
                lab_dir=lab, prod_data_dir=prod, strategy_config_path=cfg_p,
                master_stop_paths=[stop_f], apply=True, max_arena_age_sec=0.0, now_ts=now,
            )
            self.assertEqual(res_stop["status"], "SKIPPED_MASTER_STOP")
            stop_f.unlink()

            # Apply 48h auto-graduation WITHOUT explicit human approval JSON:
            # Under default F1/F8 policy, Domain A is FROZEN_BY_POLICY & Domain B is RETIRED_PERMANENTLY,
            # while B4 STILL fails closed via PermissionGate!
            res_grad = run_auto_graduation_cycle(
                lab_dir=lab, prod_data_dir=prod, strategy_config_path=cfg_p,
                master_stop_paths=[stop_f], apply=True, max_arena_age_sec=0.0, now_ts=now,
            )
            self.assertEqual(res_grad["status"], "APPLIED")
            cfg_after = json.loads(cfg_p.read_text(encoding="utf-8"))
            _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, cfg_after)  # Must pass strict governance validation!
            self.assertFalse(cfg_after["riskless_boxes"]["v8_lp_2a_enable_ultra_dead_l1_join"])
            self.assertFalse(cfg_after["riskless_boxes"]["enable_domain_b_rebate_maker_live"])
            self.assertEqual(res_grad["domains_state"]["domain_a"]["status"], "FROZEN_BY_POLICY")
            self.assertEqual(res_grad["domains_state"]["domain_b"]["status"], "RETIRED_PERMANENTLY")
            self.assertIn("B4_TOUCHED_BARRIER_WICK_LOCK", cfg_after["riskless_boxes"]["paused_riskless_sleeves"])
            self.assertEqual(res_grad["domains_state"]["b4_wick_lock"]["status"], "READY_AWAITING_EXPLICIT_APPROVAL")

            # Now place an explicit human operator approval JSON in prod/paa/approvals -> B4 unpauses cleanly!
            appr_dir = prod / "paa" / "approvals"
            appr_dir.mkdir(parents=True, exist_ok=True)
            (appr_dir / "approve_b4.json").write_text(
                json.dumps({
                    "approved": True,
                    "approved_by": "Anton",
                    "scopes": ["NEW_LIVE_TRADING_ACTIVATION"],
                    "target_id": "*",
                    "expires_at_utc": "2099-01-01T00:00:00Z",
                }),
                encoding="utf-8",
            )
            res_b4_ok = run_auto_graduation_cycle(
                lab_dir=lab, prod_data_dir=prod, strategy_config_path=cfg_p,
                master_stop_paths=[stop_f], apply=True, max_arena_age_sec=0.0, now_ts=now + 60.0,
            )
            self.assertEqual(res_b4_ok["status"], "APPLIED")
            cfg_b4_ok = json.loads(cfg_p.read_text(encoding="utf-8"))
            self.assertNotIn("B4_TOUCHED_BARRIER_WICK_LOCK", cfg_b4_ok["riskless_boxes"]["paused_riskless_sleeves"])
            self.assertEqual(res_b4_ok["domains_state"]["b4_wick_lock"]["status"], "GRADUATED")

            # 3. Verify underlying Domain A graduation (meeting F8 2-leg & OOS gates), Phase A Domain B
            #    24h canary scaling ($20->$40), and rollback watchdog mechanics when F1/F8 freezes are locally lifted.
            leg_root = root / "legacy_mechanics"
            leg_lab = leg_root / "lab"
            leg_prod = leg_root / "prod"
            leg_lab.mkdir(parents=True)
            leg_prod.mkdir(parents=True)
            leg_cfg_p = leg_root / "polymarket_strategy_and_risk.json"
            leg_cfg = copy.deepcopy(base_cfg)
            leg_cfg["riskless_boxes"]["freeze_domain_a_auto_graduation"] = False
            leg_cfg["riskless_boxes"]["enable_v8_lp_2a_cover_floor_complete_set"] = True
            leg_cfg_p.write_text(json.dumps(leg_cfg, indent=2), encoding="utf-8")
            leg_arena = copy.deepcopy(arena_st)
            leg_arena["portfolios"]["16_A1_Q2_FORTRESS_CLEAN"].update({
                "fills_1leg": 6,
                "fills_2leg_merge": 5,
                "daily_net_by_utc_date": {"2026-11-26": 3.50, "2026-11-27": 4.00},
            })
            leg_arena["portfolios"]["17_A2_Q2_ULTRA_DEAD_L1"].update({
                "fills_1leg": 8,
                "fills_2leg_merge": 6,
                "daily_net_by_utc_date": {"2026-11-26": 5.00, "2026-11-27": 6.00},
            })
            (leg_lab / "arena_state.json").write_text(json.dumps(leg_arena), encoding="utf-8")
            (leg_prod / "alpha124_shadow_state.json").write_text(
                json.dumps({"by_sleeve": {"B4_TOUCHED_BARRIER_WICK_LOCK": {"open": 0, "settled": 14, "wins": 14, "losses": 0, "win_rate_pct": 100.0, "legging_adjusted_pnl_t1000_usd": 185.0}}}),
                encoding="utf-8",
            )
            (leg_prod / "live_harvester_state.json").write_text(json.dumps({"closed_positions": []}), encoding="utf-8")
            with (
                mock.patch("scripts.auto_graduate_shadow_winners.FREEZE_DOMAIN_A_AUTO_GRADUATION", False),
                mock.patch("scripts.auto_graduate_shadow_winners.RETIRED_DOMAIN_B_PREFIXES", ()),
                mock.patch("scripts.evaluate_shadow_rewards_graduation.DOMAIN_B_RETIRED", False),
            ):
                res_leg = run_auto_graduation_cycle(
                    lab_dir=leg_lab, prod_data_dir=leg_prod, strategy_config_path=leg_cfg_p,
                    master_stop_paths=[], apply=True, max_arena_age_sec=0.0, now_ts=now,
                )
                self.assertEqual(res_leg["status"], "APPLIED")
                self.assertEqual(res_leg["domains_state"]["domain_a"]["status"], "GRADUATED")
                leg_after = json.loads(leg_cfg_p.read_text(encoding="utf-8"))
                self.assertTrue(leg_after["riskless_boxes"]["v8_lp_2a_enable_ultra_dead_l1_join"])

                # Seed a GRADUATED_CANARY Domain B state to exercise Phase A 24h canary scaling ($20 -> $40) & rollback
                ag_st = json.loads((leg_lab / "auto_graduation_state.json").read_text(encoding="utf-8"))
                ag_st["domains"]["domain_b"] = {
                    "status": "GRADUATED_CANARY",
                    "winner_track": "24_B3_NO_TAKER_DUMP_POLITICS",
                    "graduated_at_ts": now,
                    "previous_config_values": {"riskless_boxes.enable_domain_b_rebate_maker_live": False, "riskless_boxes.domain_b_rebate_maker_cap_usd": 20.0},
                    "scaled_config_deltas_after_24h_canary": {"riskless_boxes.domain_b_rebate_maker_cap_usd": 40.0, "riskless_boxes.domain_b_rebate_maker_max_slots": 3},
                }
                (leg_lab / "auto_graduation_state.json").write_text(json.dumps(ag_st), encoding="utf-8")

                # 25h later with profitable live Domain B canary trades -> auto-scales $20 -> $40!
                now_25h = now + (DOMAIN_B_CANARY_SCALE_HOURS + 1.0) * 3600.0
                (leg_prod / "live_harvester_state.json").write_text(
                    json.dumps({"closed_positions": [
                        {"sleeve": "DOMAIN_B_REBATE_MAKER", "net_pnl_usd": 0.40, "exit_ts": now + 3600.0},
                        {"sleeve": "DOMAIN_B_REBATE_MAKER", "net_pnl_usd": 0.35, "exit_ts": now + 7200.0},
                        {"sleeve": "DOMAIN_B_REBATE_MAKER", "net_pnl_usd": 0.30, "exit_ts": now + 10800.0},
                        {"sleeve": "DOMAIN_B_REBATE_MAKER", "net_pnl_usd": 0.45, "exit_ts": now + 14400.0},
                    ]}),
                    encoding="utf-8",
                )
                res_sc = run_auto_graduation_cycle(
                    lab_dir=leg_lab, prod_data_dir=leg_prod, strategy_config_path=leg_cfg_p,
                    master_stop_paths=[], apply=True, max_arena_age_sec=0.0, now_ts=now_25h,
                )
                self.assertEqual(res_sc["domains_state"]["domain_b"]["status"], "GRADUATED")
                cfg_sc = json.loads(leg_cfg_p.read_text(encoding="utf-8"))
                self.assertAlmostEqual(cfg_sc["riskless_boxes"]["domain_b_rebate_maker_cap_usd"], 40.0, places=1)
                self.assertEqual(cfg_sc["riskless_boxes"]["domain_b_rebate_maker_max_slots"], 3)

                # Simulate live Domain B drawdown (-$3.50) & Domain A single scratch ($1.60 > $1.50 tightened limit) -> BOTH auto-rollback & lock!
                (leg_prod / "live_harvester_state.json").write_text(
                    json.dumps({"closed_positions": [
                        {"sleeve": "DOMAIN_B_REBATE_MAKER", "net_pnl_usd": -3.50, "exit_ts": now_25h + 100.0},
                        {"sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET", "net_pnl_usd": -1.60, "exit_ts": now_25h + 200.0},
                    ]}),
                    encoding="utf-8",
                )
                res_rb = run_auto_graduation_cycle(
                    lab_dir=leg_lab, prod_data_dir=leg_prod, strategy_config_path=leg_cfg_p,
                    master_stop_paths=[], apply=True, max_arena_age_sec=0.0, now_ts=now_25h + 300.0,
                )
                self.assertEqual(res_rb["domains_state"]["domain_b"]["status"], "ROLLED_BACK")
                self.assertEqual(res_rb["domains_state"]["domain_a"]["status"], "ROLLED_BACK")
                cfg_rb = json.loads(leg_cfg_p.read_text(encoding="utf-8"))
                self.assertFalse(cfg_rb["riskless_boxes"]["enable_domain_b_rebate_maker_live"])
                self.assertFalse(cfg_rb["riskless_boxes"]["v8_lp_2a_enable_ultra_dead_l1_join"])
                # Wave 0 jump filter MUST remain armed even after rollback!
                self.assertTrue(cfg_rb["riskless_boxes"]["v8_lp_2a_enable_domain_a_jump_filter"])

    def test_04_domain_b_paa_accountant_parity_restart_hydration_exit_order_and_merge_retry(self) -> None:
        from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester

        class _LiveLikeExecutor(_MockExecutor):
            def __init__(self) -> None:
                super().__init__()
                self.exit_orders: list[tuple] = []
                self.reserved: dict[str, tuple[str, float]] = {}
                self.released: list[str] = []
                self.merge_should_succeed = False
                self.collateral = 200.0

            def post_maker_exit_order(self, token_id: str, price: float, size: float, side: str = "SELL", neg_risk: bool = False) -> dict:
                self._seq += 1
                oid = f"exit_oid_{self._seq}"
                self.exit_orders.append((oid, token_id, price, size, side, neg_risk))
                self.orders[oid] = {"orderID": oid, "token_id": token_id, "price": price, "shares": size, "side": side, "size_matched": 0.0, "status": "LIVE"}
                return {"success": True, "orderID": oid, "matched_size": 0.0}

            def reserve_inventory(self, token_id: str, shares: float, *, reservation_id: str) -> None:
                self.reserved[reservation_id] = (token_id, shares)

            def release_inventory(self, *, reservation_id: str) -> None:
                self.released.append(reservation_id)
                self.reserved.pop(reservation_id, None)

            def merge_complete_set_positions(self, condition_id: str, shares: float, *, neg_risk: bool = False) -> dict:
                self.merges.append((condition_id, shares, neg_risk))
                if not self.merge_should_succeed:
                    return {"success": False, "error": "RELAYER_429"}
                return {"success": True, "merged": True}

            def get_collateral_balance(self) -> float:
                return self.collateral

        now = 1_800_000_000.0
        good_bk_y = {"bids": [{"price": "0.50", "size": "300"}, {"price": "0.49", "size": "300"}], "asks": [{"price": "0.51", "size": "300"}, {"price": "0.52", "size": "300"}]}
        good_bk_n = {"bids": [{"price": "0.49", "size": "300"}, {"price": "0.48", "size": "300"}], "asks": [{"price": "0.50", "size": "300"}, {"price": "0.51", "size": "300"}]}
        cands = [
            {"market_id": "m_pol", "condition_id": "0xpol", "question": "Mayor election", "yes_token": "ty1", "no_token": "tn1", "fee_type": "politics_elections_fees", "fee_rate": 0.05, "fee_exponent": 1.0, "rebate_rate": 0.25, "volume_24hr": 80000.0, "liquidity_usd": 10000.0, "end_ts": now + 10 * 86400.0, "yes_book": good_bk_y, "no_book": good_bk_n},
        ]

        h = _MockHarvester({
            "enable_domain_b_rebate_maker_live": True,
            "domain_b_rebate_maker_cap_usd": 20.0,
            "domain_b_rebate_maker_max_slots": 2,
            "domain_b_rebate_maker_rt_timeout_sec": 7200.0,
            "domain_b_rebate_maker_rt_stop_usd": 0.030,
            "domain_b_rebate_maker_enable_opposing_leg_merge_exit": True,
        })
        h.executor = _LiveLikeExecutor()
        h._last_known_collateral = 200.0
        h.pending_entry_intents = {}
        saves = {"n": 0}
        h.save_state = lambda: saves.__setitem__("n", saves["n"] + 1)

        # 1. Post quotes -> mirrored into pending_entry_intents & recognized as orchestrator-supervised (zero global_halt!)
        step_v13_domain_b_rebate_maker_orchestrator(h, candidates=cands, now_ts=now)
        self.assertIn("DOMB_Q_m_pol_YES", h.pending_entry_intents)
        self.assertIn("DOMB_Q_m_pol_NO", h.pending_entry_intents)
        self.assertTrue(PolymarketLiveHarvester._is_lp2a_dual_buy_intent(h.pending_entry_intents["DOMB_Q_m_pol_YES"]))
        self.assertGreaterEqual(saves["n"], 1)

        # 2. YES leg fills -> uses post_maker_exit_order + reserve_inventory, mirrors active_positions, updates collateral!
        q_rec = h._domain_b_active_quotes["m_pol"]
        h.executor.orders[q_rec["yes_oid"]]["size_matched"] = q_rec["shares"]
        step_v13_domain_b_rebate_maker_orchestrator(h, candidates=[], now_ts=now + 5.0)
        self.assertEqual(len(h.pending_entry_intents), 0)
        self.assertEqual(len(h.executor.exit_orders), 1)
        inv = h._domain_b_open_inventory["m_pol"]
        self.assertIn(inv["sell_oid"], h.executor.reserved)
        self.assertIn(inv["slot_id"], h.active_positions)
        self.assertEqual(h.active_positions[inv["slot_id"]]["box_type"], "DOMAIN_B_REBATE_MAKER")
        self.assertEqual(h.active_positions[inv["slot_id"]]["opp_buy_order_id"], inv["opp_oid"])
        self.assertLess(h._last_known_collateral, 200.0)

        # 3. Simulate process restart (wipe RAM caches, keep active_positions) -> hydrates cleanly & steps breakeven at 31m (<60m)!
        h._domain_b_open_inventory.clear()
        h._domain_b_active_quotes.clear()
        old_sell_oid = inv["sell_oid"]
        r_be = step_v13_domain_b_rebate_maker_orchestrator(h, candidates=[], now_ts=now + 1865.0)
        self.assertEqual(r_be["open_inventory"], 1)
        self.assertIn(old_sell_oid, h.executor.released)
        inv_be = h._domain_b_open_inventory["m_pol"]
        self.assertTrue(inv_be["stepped_breakeven"])
        self.assertAlmostEqual(inv_be["sell_px"], 0.50, places=4)
        self.assertAlmostEqual(inv_be["opp_px"], 0.50, places=4)

        # 4. Opposing BUY fills while Relayer returns failure -> MUST retain position as AWAITING_ONCHAIN_SETTLEMENT & retry after 60s!
        h.executor.orders[inv_be["opp_oid"]]["size_matched"] = inv_be["shares"]
        r_fail = step_v13_domain_b_rebate_maker_orchestrator(h, candidates=[], now_ts=now + 1900.0)
        self.assertEqual(r_fail["open_inventory"], 1)
        self.assertEqual(len(h.closed_positions), 0)
        self.assertEqual(h.active_positions[inv_be["slot_id"]]["status"], "AWAITING_ONCHAIN_SETTLEMENT")

        # 65s later Relayer recovers -> merge succeeds, position closes, active_positions cleared!
        h.executor.merge_should_succeed = True
        r_ok = step_v13_domain_b_rebate_maker_orchestrator(h, candidates=[], now_ts=now + 1965.0)
        self.assertEqual(r_ok["open_inventory"], 0)
        self.assertEqual(len(h.active_positions), 0)
        self.assertEqual(len(h.closed_positions), 1)
        self.assertEqual(h.closed_positions[0]["exit_kind"], "MAKER_MERGE_EXIT")

    def test_05_auto_graduator_safety_halt_blocks_promotion_allows_rollback_and_domain_b_retire(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            lab = root / "lab"
            prod = root / "prod"
            (prod / "paa").mkdir(parents=True)
            lab.mkdir()
            cfg_p = root / "polymarket_strategy_and_risk.json"
            base_cfg = copy.deepcopy(DEFAULT_HOLISTIC_CONFIG)
            base_cfg["riskless_boxes"]["v8_lp_2a_enable_domain_a_jump_filter"] = True
            cfg_p.write_text(json.dumps(base_cfg, indent=2), encoding="utf-8")

            now = B4_SHADOW_UNQUARANTINE_EPOCH + 50.0 * 3600.0
            h2h_m = int(DOMAIN_A_H2H_GATE_HOURS * 60)
            arena_st = {
                "nav_usd": 218.31,
                "portfolios": {
                    "0_CONTROL_V125": _lp_port(h2h_m, 8.0, -2.0, fills=3, max_loss=1.0),
                    "16_A1_Q2_FORTRESS_CLEAN": _lp_port(h2h_m, 8.0, -0.5, fills=1, max_loss=0.5),
                    "17_A2_Q2_ULTRA_DEAD_L1": _lp_port(h2h_m, 11.0, 0.0, fills=0, max_loss=0.0),
                },
                # Domain B fails after 48h -> DEAD_RETIRE_PERMANENT
                "b3_passive_merge_pol_sports": _rt_state(now, DOMAIN_B_GATE_HOURS + 1.0, 26, 10, 4, -2.50, 1.50, 4.00, max_loss=0.90),
            }
            (lab / "arena_state.json").write_text(json.dumps(arena_st), encoding="utf-8")
            (prod / "live_harvester_state.json").write_text(json.dumps({"closed_positions": []}), encoding="utf-8")

            # Accounting safeguard active MUST block Phase B promotions!
            sf_file = prod / "paa" / "ACCOUNTING_SAFEGUARD_ACTIVE.json"
            sf_file.write_text(json.dumps({"active": True}), encoding="utf-8")
            res_blk = run_auto_graduation_cycle(
                lab_dir=lab, prod_data_dir=prod, strategy_config_path=cfg_p,
                master_stop_paths=[], apply=True, max_arena_age_sec=0.0, now_ts=now,
            )
            self.assertEqual(res_blk["status"], "SKIPPED_PROMOTION_SAFETY_HALT")
            self.assertFalse(json.loads(cfg_p.read_text(encoding="utf-8"))["riskless_boxes"]["v8_lp_2a_enable_ultra_dead_l1_join"])

            # Clear safeguard -> Under default F1/F8 policy, Domain A stays FROZEN_BY_POLICY & Domain B is RETIRED_PERMANENTLY!
            sf_file.unlink()
            res_ok = run_auto_graduation_cycle(
                lab_dir=lab, prod_data_dir=prod, strategy_config_path=cfg_p,
                master_stop_paths=[], apply=True, max_arena_age_sec=0.0, now_ts=now + 60.0,
            )
            self.assertEqual(res_ok["status"], "APPLIED")
            self.assertEqual(res_ok["domains_state"]["domain_a"]["status"], "FROZEN_BY_POLICY")
            self.assertEqual(res_ok["domains_state"]["domain_b"]["status"], "RETIRED_PERMANENTLY")

            # Verify Phase A rollback bypasses accounting safeguard even when Domain A was graduated under un-frozen policy
            leg_root = root / "legacy_safeguard_mechanics"
            leg_lab = leg_root / "lab"
            leg_prod = leg_root / "prod"
            (leg_prod / "paa").mkdir(parents=True)
            leg_lab.mkdir(parents=True)
            leg_cfg_p = leg_root / "polymarket_strategy_and_risk.json"
            leg_cfg = copy.deepcopy(base_cfg)
            leg_cfg["riskless_boxes"]["freeze_domain_a_auto_graduation"] = False
            leg_cfg["riskless_boxes"]["enable_v8_lp_2a_cover_floor_complete_set"] = True
            leg_cfg_p.write_text(json.dumps(leg_cfg, indent=2), encoding="utf-8")
            leg_arena5 = copy.deepcopy(arena_st)
            leg_arena5["portfolios"]["16_A1_Q2_FORTRESS_CLEAN"].update({
                "fills_1leg": 6,
                "fills_2leg_merge": 5,
                "daily_net_by_utc_date": {"2026-11-26": 3.50, "2026-11-27": 4.00},
            })
            leg_arena5["portfolios"]["17_A2_Q2_ULTRA_DEAD_L1"].update({
                "fills_1leg": 8,
                "fills_2leg_merge": 6,
                "daily_net_by_utc_date": {"2026-11-26": 5.00, "2026-11-27": 6.00},
            })
            (leg_lab / "arena_state.json").write_text(json.dumps(leg_arena5), encoding="utf-8")
            (leg_prod / "live_harvester_state.json").write_text(json.dumps({"closed_positions": []}), encoding="utf-8")
            with (
                mock.patch("scripts.auto_graduate_shadow_winners.FREEZE_DOMAIN_A_AUTO_GRADUATION", False),
                mock.patch("scripts.auto_graduate_shadow_winners.RETIRED_DOMAIN_B_PREFIXES", ()),
                mock.patch("scripts.evaluate_shadow_rewards_graduation.DOMAIN_B_RETIRED", False),
            ):
                res_leg_ok = run_auto_graduation_cycle(
                    lab_dir=leg_lab, prod_data_dir=leg_prod, strategy_config_path=leg_cfg_p,
                    master_stop_paths=[], apply=True, max_arena_age_sec=0.0, now_ts=now + 60.0,
                )
                self.assertEqual(res_leg_ok["status"], "APPLIED")
                self.assertEqual(res_leg_ok["domains_state"]["domain_a"]["status"], "GRADUATED")
                self.assertEqual(res_leg_ok["domains_state"]["domain_b"]["status"], "RETIRED_PERMANENTLY")

                # Re-enable accounting safeguard while Domain A suffers -$1.60 loss -> Phase A rollback STILL executes!
                (leg_prod / "paa" / "ACCOUNTING_SAFEGUARD_ACTIVE.json").write_text(json.dumps({"active": True}), encoding="utf-8")
                (leg_prod / "live_harvester_state.json").write_text(
                    json.dumps({"closed_positions": [{"sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET", "net_pnl_usd": -1.60, "exit_ts": now + 120.0}]}),
                    encoding="utf-8",
                )
                res_rb_halt = run_auto_graduation_cycle(
                    lab_dir=leg_lab, prod_data_dir=leg_prod, strategy_config_path=leg_cfg_p,
                    master_stop_paths=[], apply=True, max_arena_age_sec=0.0, now_ts=now + 180.0,
                )
                self.assertEqual(res_rb_halt["domains_state"]["domain_a"]["status"], "ROLLED_BACK")
                self.assertFalse(json.loads(leg_cfg_p.read_text(encoding="utf-8"))["riskless_boxes"]["v8_lp_2a_enable_ultra_dead_l1_join"])

    def test_06_lp2a_5usd_pool_acceptance_and_a3_calm_fill_passive_recovery(self) -> None:
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            evaluate_v8_lp_2a_entry_books_and_cover_floor,
            step_v8_lp_2a_cover_floor_orchestrator,
        )

        now = 1_800_000_000.0
        # 1. $6/day pool rejected at default $12 threshold, accepted when min_daily_pool_usd=5.0!
        yb = {"bids": [{"price": "0.50", "size": "300"}, {"price": "0.49", "size": "400"}, {"price": "0.48", "size": "400"}], "asks": [{"price": "0.52", "size": "300"}], "_rest_fetched_ts": now}
        nb = {"bids": [{"price": "0.48", "size": "300"}, {"price": "0.47", "size": "400"}, {"price": "0.46", "size": "400"}], "asks": [{"price": "0.50", "size": "300"}], "_rest_fetched_ts": now}
        cand = {
            "market_id": "m_6usd", "condition_id": "0x6usd", "question": "Long-horizon quiet market",
            "yes_token_id": "ty6", "no_token_id": "tn6", "daily_pool_usd": 6.0, "rewards_max_spread_cents": 3.5,
            "tick_size": 0.01, "volume_24hr": 150.0, "liquidity_usd": 5000.0, "end_ts": now + 10 * 86400.0,
            "yes_book": yb, "no_book": nb, "rest_book_fresh": True,
        }
        h_eval = _MockHarvester({})
        ok_12, _ = evaluate_v8_lp_2a_entry_books_and_cover_floor(
            h_eval, cand, now_ts=now, q_shares=20.0, min_rew_sz=20.0, allow_managed_loss=True,
            managed_min_floor_ps=-0.015, enable_tight_qmin_offset=True, quote_mode="DUAL_BUY",
            defensive_behind_l1_ticks=1, min_daily_pool_usd=12.0,
        )
        ok_5, _ = evaluate_v8_lp_2a_entry_books_and_cover_floor(
            h_eval, cand, now_ts=now, q_shares=20.0, min_rew_sz=20.0, allow_managed_loss=True,
            managed_min_floor_ps=-0.015, enable_tight_qmin_offset=True, quote_mode="DUAL_BUY",
            defensive_behind_l1_ticks=1, min_daily_pool_usd=5.0,
        )
        self.assertFalse(ok_12)
        self.assertTrue(ok_5)

        # 2. Calm-fill passive recovery (`20_A3` / `26_COMBINED`) bypasses immediate taker dump on -1c calm 1-leg fill!
        class _RecoveryExec(_MockExecutor):
            def __init__(self) -> None:
                super().__init__()
                self.exit_posts: list[tuple] = []

            def post_maker_exit_order(self, token_id: str, price: float, size: float, side: str = "SELL", neg_risk: bool = False) -> dict:
                self._seq += 1
                oid = f"rec_ask_{self._seq}"
                self.exit_posts.append((oid, token_id, price, size))
                self.orders[oid] = {"orderID": oid, "token_id": token_id, "price": price, "shares": size, "side": side, "size_matched": 0.0, "status": "LIVE"}
                return {"success": True, "orderID": oid}

            def get_order_fill_summary(self, oid: str, tok: str) -> dict:
                o = self.orders.get(oid, {})
                return {"status": o.get("status", "LIVE"), "matched_size": o.get("size_matched", 0.0), "taking_amount": 0.0, "making_amount": 0.0}

        class _WSStub:
            def __init__(self, books: dict) -> None:
                self._books = books

            def get_book_with_age(self, tok: str, now_ts: float = 0.0):
                return self._books.get(tok), 0.2

        h_rec = _MockHarvester({
            "enable_v8_lp_2a_cover_floor_complete_set": True,
            "v8_lp_2a_allow_managed_loss_quoter": True,
            "v8_lp_2a_enable_calm_fill_passive_merge_recovery": True,
            "v8_lp_2a_max_scratch_loss_usd": 1.50,
            "v8_lp_2a_max_scratch_loss_per_share": 0.025,
            "v8_lp_2a_quote_mode": "DUAL_BUY",
        })
        h_rec.dry_run = False
        h_rec.executor = _RecoveryExec()
        h_rec.pending_entry_intents = {}
        h_rec._pos_market_ws = _WSStub({
            "ty_c": {"bids": [{"price": "0.49", "size": "200"}, {"price": "0.48", "size": "200"}], "asks": [{"price": "0.51", "size": "200"}], "_ws_ts": now},
            "tn_c": {"bids": [{"price": "0.49", "size": "200"}, {"price": "0.48", "size": "200"}], "asks": [{"price": "0.51", "size": "200"}], "_ws_ts": now},
        })
        # 20sh YES bought @ 0.50, current bid = 0.49 (-$0.01/sh = -$0.20 unrealized, calm!)
        h_rec.active_positions = {
            "LP2A_CALM_1": {
                "trade_id": "LP2A_CALM_1",
                "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "quote_mode": "DUAL_BUY",
                "market_id": "m_calm",
                "condition_id": "0xcalm",
                "yes_token_id": "ty_c",
                "no_token_id": "tn_c",
                "token_id": "ty_c",
                "entry_shares": 20.0,
                "remaining_shares": 20.0,
                "held_yes_shares": 20.0,
                "held_no_shares": 0.0,
                "bought_yes_shares": 20.0,
                "bought_no_shares": 0.0,
                "bought_yes_cost_usd": 10.0,
                "bought_no_cost_usd": 0.0,
                "filled_yes_shares": 0.0,
                "filled_no_shares": 0.0,
                "filled_yes_cash_usd": 0.0,
                "filled_no_cash_usd": 0.0,
                "entry_cost_usd": 10.0,
                "remaining_cost_basis": 10.0,
                "ask_yes_order_id": "",
                "ask_no_order_id": "",
                "ask_yes_px": 0.51,
                "ask_no_px": 0.51,
                "tick_size": 0.01,
                "daily_pool_usd": 30.0,
                "rewards_max_spread_cents": 3.5,
                "status": "POSITION_CONFIRMED",
                "entry_ts": now - 10.0,
            }
        }
        # Tick 1: posts passive recovery ask instead of taker-dumping!
        step_v8_lp_2a_cover_floor_orchestrator(h_rec, now_ts=now)
        self.assertEqual(len(h_rec.executor.unwinds), 0)
        self.assertEqual(len(h_rec.executor.exit_posts), 1)
        rec_oid_1 = h_rec.active_positions["LP2A_CALM_1"]["recovery_ask_order_id"]
        self.assertTrue(rec_oid_1)
        self.assertTrue(h_rec.active_positions["LP2A_CALM_1"].get("_lp2a_calm_passive_recovery_mode"))
        # Tick 2 (10s later): MUST NOT cancel/churn resting calm recovery ask!
        step_v8_lp_2a_cover_floor_orchestrator(h_rec, now_ts=now + 10.0)
        self.assertEqual(len(h_rec.executor.unwinds), 0)
        self.assertEqual(len(h_rec.executor.exit_posts), 1)
        self.assertEqual(h_rec.active_positions["LP2A_CALM_1"]["recovery_ask_order_id"], rec_oid_1)

        # 3. A6_OFFPEAK_WEEKEND_L1 resting slot MUST evacuate cleanly at $0.00 loss during US peak hours (16:00 UTC weekday)!
        now_peak = datetime(2026, 11, 27, 16, 0, 0, tzinfo=timezone.utc).timestamp()
        h_a6 = _MockHarvester({
            "enable_v8_lp_2a_cover_floor_complete_set": True,
            "v8_lp_2a_allow_managed_loss_quoter": True,
            "v8_lp_2a_enable_in_place_repeg": True,
            "v8_lp_2a_enable_offpeak_weekend_l1": True,
            "v8_lp_2a_quote_mode": "DUAL_BUY",
            "v8_lp_2a_defensive_behind_l1_ticks": 1,
        })
        h_a6.dry_run = False
        h_a6.executor = _RecoveryExec()
        h_a6.executor.orders["oy_a6"] = {"orderID": "oy_a6", "token_id": "ty_a6", "price": 0.50, "shares": 20.0, "side": "BUY", "size_matched": 0.0, "status": "LIVE"}
        h_a6.executor.orders["on_a6"] = {"orderID": "on_a6", "token_id": "tn_a6", "price": 0.49, "shares": 20.0, "side": "BUY", "size_matched": 0.0, "status": "LIVE"}
        h_a6._pos_market_ws = _WSStub({
            "ty_a6": {"bids": [{"price": "0.50", "size": "300"}, {"price": "0.49", "size": "400"}], "asks": [{"price": "0.51", "size": "300"}], "_ws_ts": now_peak},
            "tn_a6": {"bids": [{"price": "0.49", "size": "300"}, {"price": "0.48", "size": "400"}], "asks": [{"price": "0.50", "size": "300"}], "_ws_ts": now_peak},
        })
        h_a6.pending_entry_intents = {
            "LP2A_A6_YES": {
                "trade_id": "LP2A_A6_YES", "pair_id": "LP2A_A6", "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "quote_mode": "DUAL_BUY", "outcome": "YES", "market_id": "m_a6", "condition_id": "0xa6",
                "token_id": "ty_a6", "yes_token_id": "ty_a6", "no_token_id": "tn_a6",
                "order_id": "oy_a6", "entry_order_id": "oy_a6", "price": 0.50, "shares": 20.0, "notional_usd": 10.0,
                "daily_pool_usd": 40.0, "rewards_max_spread_cents": 3.5, "tick_size": 0.01,
                "is_l1_join_slot": True, "l1_join_tag": "A6_OFFPEAK_WEEKEND_L1",
                "submitted_at_ts": now_peak - 300.0, "heartbeat_ts": now_peak,
            },
            "LP2A_A6_NO": {
                "trade_id": "LP2A_A6_NO", "pair_id": "LP2A_A6", "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "quote_mode": "DUAL_BUY", "outcome": "NO", "market_id": "m_a6", "condition_id": "0xa6",
                "token_id": "tn_a6", "yes_token_id": "ty_a6", "no_token_id": "tn_a6",
                "order_id": "on_a6", "entry_order_id": "on_a6", "price": 0.49, "shares": 20.0, "notional_usd": 9.8,
                "daily_pool_usd": 40.0, "rewards_max_spread_cents": 3.5, "tick_size": 0.01,
                "is_l1_join_slot": True, "l1_join_tag": "A6_OFFPEAK_WEEKEND_L1",
                "submitted_at_ts": now_peak - 300.0, "heartbeat_ts": now_peak,
            },
        }
        step_v8_lp_2a_cover_floor_orchestrator(h_a6, now_ts=now_peak)
        self.assertEqual(len(h_a6.pending_entry_intents), 0)
        self.assertIn("oy_a6", h_a6.executor.canceled)
        self.assertIn("on_a6", h_a6.executor.canceled)


if __name__ == "__main__":
    unittest.main()
