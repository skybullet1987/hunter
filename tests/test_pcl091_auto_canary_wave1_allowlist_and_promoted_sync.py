#!/usr/bin/env python3
"""PCL-091: Selective auto-canary wave1 allowlist sync, dynamic promoted-track priority & T6D/T7C continuous fair-prob parity tests."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import py_compile
import sys
import tempfile
import types
import unittest
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402, F401

import scripts.auto_graduate_shadow_winners as ag  # noqa: E402
import scripts.barbell_shadow_arena as bsa  # noqa: E402
from scripts.deploy_polymarket_live import DEPLOY_MANIFEST, LOCAL_DEPLOYED_MODELS_QA_GATE  # noqa: E402
from src.directional_alpha.barbell_shadow_strategies import (  # noqa: E402
    L2BookSnapshot,
    evaluate_t6d_us_sports_ml_spread_triangle_rv,
)
from src.paa_os.permissions import PermissionGate  # noqa: E402
from src.polymarket_research.execution_control_plane import UnifiedExecutionCoordinator  # noqa: E402
from src.polymarket_research.graduated_tournament_live_executor import (  # noqa: E402
    step_v14_graduated_tournament_orchestrator,
)
from src.polymarket_research.holistic_strategy_governance import _apply_auto_grad_overlay_dict  # noqa: E402
from src.polymarket_research.sleeve_registry import BARBELL_TRACK_TO_LIVE_SLEEVE  # noqa: E402


class _PCL091StubExecutor:
    def __init__(self, *, bankroll: float = 220.0) -> None:
        self.dry_run = True
        self.bankroll = bankroll
        self.maker_posts: list[dict] = []
        self.canceled: list[str] = []

    def get_collateral_balance(self, force_refresh: bool = False) -> float:
        return self.bankroll

    def get_token_order_version(self, tok: str) -> int:
        return 2

    def get_market_fee_params(self, cid: str, tok: str | None = None):
        return (0.0, 1.0)

    def get_order_status(self, oid: str):
        return {"status": "LIVE", "size_matched": 0.0}

    def get_order_fill_summary(self, oid: str, tok: str = ""):
        return None

    def cancel_order(self, oid: str, **kwargs):
        self.canceled.append(oid)
        return {"is_canceled": True, "outcome": "CANCELED", "matched": 0.0}

    def release_inventory(self, token_id: str = "", size: float = 0.0, reservation_id: str | None = None):
        return None

    def reserve_inventory(self, token_id: str, size: float, reservation_id: str | None = None):
        return None

    def post_maker_entry_order(self, **kw):
        self.maker_posts.append(dict(kw))
        return {"success": True, "order_id": f"OID_091_{len(self.maker_posts)}"}


def _mk_book(tok: str, bid: float, ask: float, now_ts: float, sz: float = 250.0) -> L2BookSnapshot:
    return L2BookSnapshot(token_id=tok, bids=[(bid, sz)], asks=[(ask, sz)], ts=now_ts)


def _seed_env(td: Path, overlay_doc: dict, *, empty_wave1: bool = False) -> dict:
    lab = td / "lab"
    prod = td / "prod"
    lab.mkdir(parents=True, exist_ok=True)
    prod.mkdir(parents=True, exist_ok=True)
    (td / "backups").mkdir(parents=True, exist_ok=True)
    base_cfg = json.loads((REPO_ROOT / "config/polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
    base_cfg.setdefault("riskless_boxes", {})["single_leg_post_clinch_only_mode"] = False
    if empty_wave1:
        base_cfg["riskless_boxes"]["graduated_wave1_allowed_barbell_tracks"] = []
    elif not base_cfg["riskless_boxes"].get("graduated_wave1_allowed_barbell_tracks"):
        base_cfg["riskless_boxes"]["graduated_wave1_allowed_barbell_tracks"] = ["T4B_STRIKE_LADDER_CONVEXITY_RV"]
    cfg_p = td / "polymarket_strategy_and_risk.json"
    cfg_p.write_text(json.dumps(base_cfg, indent=2) + "\n", encoding="utf-8")
    ov_p = prod / "auto_grad_config_overlay.json"
    ov_p.write_text(json.dumps(overlay_doc, indent=2) + "\n", encoding="utf-8")
    lh_p = prod / "live_harvester_state.json"
    lh_p.write_text(
        json.dumps({"risk_halt": False, "live_bankroll": 210.0, "total_account_equity": 210.0, "closed_positions": []}),
        encoding="utf-8",
    )
    bb_p = td / "barbell_shadow_state.json"
    bb_p.write_text(json.dumps({"updated_ts": 1_800_000_000.0, "tracks": {}}), encoding="utf-8")
    return {
        "kwargs": {
            "lab_dir": lab,
            "prod_data_dir": prod,
            "strategy_config_path": cfg_p,
            "barbell_state_path": bb_p,
            "directional_db_path": td / "nonexistent_dir.db",
            "master_stop_paths": (),
        },
        "cfg_path": cfg_p,
        "overlay_path": ov_p,
        "live_state_path": lh_p,
    }


def _fake_bb_eval(ready_tracks: list[str]) -> dict:
    tracks = {}
    for tid in ready_tracks:
        tracks[tid] = {
            "status": "READY_FOR_LIVE_GRADUATION",
            "promotion_manifest": {
                "live_sleeve": BARBELL_TRACK_TO_LIVE_SLEEVE[tid],
                "canary_nav_pct": 0.045,
                "scaled_nav_pct": 0.050,
            },
        }
    return {"status": "READY", "stale": False, "ready_tracks": list(ready_tracks), "tracks": tracks}


class TestPCL091AutoCanaryWave1AllowlistAndPromotedSync(unittest.TestCase):
    def test_01_selective_canary_syncs_wave1_allowlist_routes_live_and_cleans_on_rollback(self) -> None:
        now_f = 1_800_000_000.0
        t6d = "T6D_US_SPORTS_ML_SPREAD_TRIANGLE_RV"
        t7c = "T7C_KALSHI_EXTENDED_PROPS_1H_AND_EU_SOCCER_ORACLE"
        r0_unpromoted = "R0_10_EARTHQUAKE_COUNT_THRESHOLD_LADDER_BOX"
        fake_eval = _fake_bb_eval([r0_unpromoted, t6d, t7c])
        unpaused_ag = bsa.PAUSED_LIVE_SHADOW_TRACKS - {t6d, t7c, r0_unpromoted}

        with tempfile.TemporaryDirectory() as td:
            env = _seed_env(Path(td), {
                "schema": "dominus_auto_grad_config_overlay_v1",
                "manual_graduation_only": True,
                "domain_a_frozen": True,
                "allow_r0_tournament_auto_canary": True,
                "allow_barbell_auto_canary": True,
                "set_deltas": {"riskless_boxes.enable_domain_b_rebate_maker_live": False},
            })
            with (
                mock.patch.object(ag, "evaluate_barbell_tournament_graduation", return_value=fake_eval),
                mock.patch.object(bsa, "PAUSED_LIVE_SHADOW_TRACKS", unpaused_ag),
            ):
                res = ag.run_auto_graduation_cycle(apply=True, now_ts=now_f, **env["kwargs"])
            self.assertEqual(set(res["selective_auto_canary"]["promoted_this_cycle"]), {r0_unpromoted, t6d, t7c})

            ov = json.loads(env["overlay_path"].read_text(encoding="utf-8"))
            w1_ov = ov["set_deltas"]["riskless_boxes.graduated_wave1_allowed_barbell_tracks"]
            self.assertIn(t6d, w1_ov)
            self.assertIn(t7c, w1_ov)
            self.assertNotIn(r0_unpromoted, w1_ov)

            # Merge base + overlay and verify live executor actually posts T6D maker quote end-to-end!
            base_d = json.loads(env["cfg_path"].read_text(encoding="utf-8"))
            merged = _apply_auto_grad_overlay_dict(base_d, ov)
            rb = dict(merged["riskless_boxes"])
            rb["enable_r1_daily_loss_breaker"] = False
            ex = _PCL091StubExecutor(bankroll=220.0)
            harv = types.SimpleNamespace(
                dry_run=True,
                executor=ex,
                live_bankroll=220.0,
                _last_known_collateral=220.0,
                reconciled_nav_usd=220.0,
                total_account_equity=220.0,
                current_equity_tier="HYPER_GROWTH",
                active_positions={},
                pending_entry_intents={},
                closed_positions=[],
                risk_halt=False,
                global_halt=False,
                global_halt_reasons=[],
                holistic_config={"riskless_boxes": rb},
                _riskless_boxes_cfg=rb,
                _grad_tourn_hydrated=True,
                _grad_tourn_active_quotes={},
                _grad_tourn_open_positions={},
                _grad_tourn_seen_signal_ids={},
                _grad_tourn_auto_paused_tracks={},
                save_state=lambda: None,
            )
            harv.control_plane = UnifiedExecutionCoordinator(harv)
            sig_t6d = {
                "signal_id": "sig_t6d_091_1",
                "source": "BARBELL",
                "track_id": t6d,
                "emitted_ts": now_f,
                "ttl_sec": 150.0,
                "market_id": "7648223",
                "condition_id": "0xabc7648223",
                "event_id": "1472340",
                "factor_key": "ML_SPR:1472340",
                "question": "Spread: Pacers (-1.5)",
                "category": "sports",
                "side": "YES",
                "token_id": "TOK_T6D_YES",
                "p_side_model": 0.565,
                "p_yes_fair": 0.578,
                "limit_px": 0.52,
                "execution_mode": "POST_ONLY_MAKER",
                "game_start_ts": now_f + 3600.0,
                "_override_book": {
                    "bids": [{"price": "0.51", "size": "40"}],
                    "asks": [{"price": "0.55", "size": "40"}],
                    "_ws_ts": now_f,
                },
            }
            live_res = step_v14_graduated_tournament_orchestrator(harv, now_ts=now_f, signals_override=[sig_t6d])
            self.assertEqual([a["action"] for a in live_res["actions"]], ["MAKER_QUOTE_POSTED"])
            self.assertEqual(len(ex.maker_posts), 1)
            # Capped at <= 3.0% NAV (~$6.60 on $220 NAV)
            self.assertLessEqual(harv._grad_tourn_active_quotes["7648223"]["notional_usd"], 220.0 * 0.030 + 0.55)

            # Simulate post-graduation live single-trade loss breach on T6D -> rollback removes T6D from wave1 allowlist too!
            env["live_state_path"].write_text(
                json.dumps({
                    "risk_halt": False,
                    "live_bankroll": 195.0,
                    "total_account_equity": 195.0,
                    "closed_positions": [{
                        "trade_id": "GTRN_7648223_LOSS",
                        "sleeve": BARBELL_TRACK_TO_LIVE_SLEEVE[t6d],
                        "entry_ts": now_f + 30.0,
                        "exit_ts": now_f + 120.0,
                        "net_pnl_usd": -16.50,
                    }],
                }),
                encoding="utf-8",
            )
            with (
                mock.patch.object(ag, "evaluate_barbell_tournament_graduation", return_value=_fake_bb_eval([])),
                mock.patch.object(bsa, "PAUSED_LIVE_SHADOW_TRACKS", unpaused_ag),
            ):
                res_rb = ag.run_auto_graduation_cycle(apply=True, now_ts=now_f + 180.0, **env["kwargs"])
            self.assertTrue(any(a.get("action") == "ROLLED_BACK" and a.get("track") == t6d for a in res_rb["actions"]))
            ov_after = json.loads(env["overlay_path"].read_text(encoding="utf-8"))
            self.assertNotIn(t6d, ov_after["set_deltas"]["riskless_boxes.barbell_graduated_tracks"])
            self.assertNotIn(t6d, ov_after["set_deltas"]["riskless_boxes.graduated_wave1_allowed_barbell_tracks"])
            self.assertIn(t7c, ov_after["set_deltas"]["riskless_boxes.graduated_wave1_allowed_barbell_tracks"])

        # Also verify empty `graduated_wave1_allowed_barbell_tracks: []` remains untouched (wildcard semantics preserved)
        with tempfile.TemporaryDirectory() as td2:
            env_empty = _seed_env(
                Path(td2),
                {
                    "schema": "dominus_auto_grad_config_overlay_v1",
                    "manual_graduation_only": True,
                    "allow_barbell_auto_canary": True,
                },
                empty_wave1=True,
            )
            with (
                mock.patch.object(ag, "evaluate_barbell_tournament_graduation", return_value=_fake_bb_eval([t6d])),
                mock.patch.object(bsa, "PAUSED_LIVE_SHADOW_TRACKS", unpaused_ag),
            ):
                ag.run_auto_graduation_cycle(apply=True, now_ts=now_f, **env_empty["kwargs"])
            ov_emp = json.loads(env_empty["overlay_path"].read_text(encoding="utf-8"))
            self.assertNotIn("riskless_boxes.graduated_wave1_allowed_barbell_tracks", ov_emp["set_deltas"])

    def test_02_dynamic_promoted_live_tracks_ring_buffer_and_fair_probs_hot_reload(self) -> None:
        now_ts = 1_800_000_000.0
        t6d = "T6D_US_SPORTS_ML_SPREAD_TRIANGLE_RV"
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            # 1) Hermetic temp-out_dir without explicit config falls back to PROMOTED_LIVE_BARBELL_TRACKS
            hermetic_arena = bsa.BarbellShadowArena(out_dir=td_p / "hermetic", nav_usd=1000.0)
            self.assertEqual(hermetic_arena._active_promoted_live_tracks(), bsa.PROMOTED_LIVE_BARBELL_TRACKS)

            # 2) Explicit strategy_config_path + overlay_path hot-reloads newly promoted tracks
            cfg_p = td_p / "cfg.json"
            ov_p = td_p / "overlay.json"
            base_cfg = json.loads((REPO_ROOT / "config/polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
            base_cfg.setdefault("riskless_boxes", {})["single_leg_post_clinch_only_mode"] = False
            base_cfg["riskless_boxes"]["enable_barbell_graduated_live"] = True
            cfg_p.write_text(json.dumps(base_cfg, indent=2) + "\n", encoding="utf-8")
            ov_p.write_text(json.dumps({"schema": "dominus_auto_grad_config_overlay_v1", "set_deltas": {}}), encoding="utf-8")

            arena = bsa.BarbellShadowArena(
                out_dir=td_p / "arena",
                nav_usd=1000.0,
                paused_tracks=bsa.PAUSED_LIVE_SHADOW_TRACKS - {t6d, "T5D_ORNN_ASIAN_AVG_COMPUTE"},
                strategy_config_path=cfg_p,
                overlay_path=ov_p,
            )
            self.assertNotIn(t6d, arena._active_promoted_live_tracks())

            # Emit 12 T6D signals before promotion -> capped to <= 8 by unpromoted ring-buffer cap
            for idx in range(12):
                arena._emit_live_graduated_signal(
                    t6d,
                    {"signal_id": f"pre_{idx}", "market_id": f"m_pre_{idx}", "side": "YES", "p_side_model": 0.56},
                    now_ts + idx,
                )
            sig_lines_pre = (arena.out_dir / "live_graduated_signals.jsonl").read_text(encoding="utf-8").splitlines()
            self.assertEqual(sum(1 for ln in sig_lines_pre if t6d in ln), 8)

            # Hot-update overlay promoting T6D (and attempting to sneak in paused T4D -> must stay excluded!)
            new_grad = list(base_cfg["riskless_boxes"]["barbell_graduated_tracks"]) + [
                t6d,
                "T4D_FAVORITE_LONGSHOT_BIAS_NO",
            ]
            ov_p.write_text(
                json.dumps({
                    "schema": "dominus_auto_grad_config_overlay_v1",
                    "set_deltas": {"riskless_boxes.barbell_graduated_tracks": new_grad},
                }),
                encoding="utf-8",
            )
            st_ov = ov_p.stat()
            os.utime(ov_p, ns=(st_ov.st_atime_ns, st_ov.st_mtime_ns + 5_000_000))

            prom_now = arena._active_promoted_live_tracks()
            self.assertIn(t6d, prom_now)
            self.assertNotIn("T4D_FAVORITE_LONGSHOT_BIAS_NO", prom_now)

            # Emit 12 fresh T6D signals + 70 unpromoted T5D flood signals -> ALL 12 fresh T6D signals survive at tail!
            for idx in range(12):
                arena._emit_live_graduated_signal(
                    t6d,
                    {"signal_id": f"post_{idx}", "market_id": f"m_post_{idx}", "side": "YES", "p_side_model": 0.57},
                    now_ts + 100.0 + idx,
                )
            for idx in range(70):
                arena._emit_live_graduated_signal(
                    "T5D_ORNN_ASIAN_AVG_COMPUTE",
                    {"signal_id": f"t5d_{idx}", "market_id": f"m_5d_{idx}", "side": "NO", "p_side_model": 0.62},
                    now_ts + 200.0 + idx,
                )
            sig_lines_post = (arena.out_dir / "live_graduated_signals.jsonl").read_text(encoding="utf-8").splitlines()
            post_t6d_ids = [json.loads(ln)["signal_id"] for ln in sig_lines_post if json.loads(ln)["track_id"] == t6d]
            for idx in range(12):
                self.assertIn(f"post_{idx}", post_t6d_ids)
            # Promoted tracks sit at the newest tail after unpromoted lines
            self.assertEqual(json.loads(sig_lines_post[-1])["track_id"], t6d)

            # Promoted T6D fair prob is protected from unpromoted overwrite within 120s
            arena._record_live_fair_prob("m_shared_sp", 0.612, now_ts + 300.0, t6d)
            arena._record_live_fair_prob("m_shared_sp", 0.410, now_ts + 330.0, "T5D_ORNN_ASIAN_AVG_COMPUTE")
            self.assertEqual(arena._live_fair_probs_cache["m_shared_sp"]["track_id"], t6d)
            self.assertAlmostEqual(arena._live_fair_probs_cache["m_shared_sp"]["p_yes"], 0.612, places=4)

    def test_03_t6d_and_t7c_continuous_fair_prob_refresh_on_no_edge_cycles(self) -> None:
        now_ts = datetime(2026, 12, 7, 15, 0, 0, tzinfo=timezone.utc).timestamp()
        gs_iso = "2026-12-08T01:00:00Z"  # 20:00 ET on 2026-12-07
        gs_ts = datetime(2026, 12, 8, 1, 0, 0, tzinfo=timezone.utc).timestamp()
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            arena._cycle_track_diag = {"T6D": {}, "T7C": {}}
            arena._cycle_meta_by_mid = {}

            # A) T6D: spread book tightly aligned with ML -> no_triangle_edge (0 signals), yet fair prob recorded
            ml_yb = _mk_book("ML_Y", 0.59, 0.61, now_ts)
            ml_nb = _mk_book("ML_N", 0.39, 0.41, now_ts)
            # Compute exact expected fair prob from strategy evaluator on an artificially wide edge book
            ref_cand = evaluate_t6d_us_sports_ml_spread_triangle_rv(
                event_id="ev_6d",
                league="NBA",
                match_title="Pacers vs. Heat",
                ml_team0_prob=ml_yb.midpoint,
                ml_team1_prob=ml_nb.midpoint,
                ml_spread_raw=ml_yb.spread,
                ml_volume_usd=10000.0,
                spread_rows=[{
                    "market_id": "m_6d_sp",
                    "event_id": "ev_6d",
                    "question": "Spread: Pacers (-2.5)",
                    "line": -2.5,
                    "team_idx": 0,
                    "yes_book": _mk_book("SP_Y", 0.40, 0.42, now_ts),
                    "no_book": _mk_book("SP_N", 0.58, 0.60, now_ts),
                    "volume_usd": 5000.0,
                    "uma_status": "",
                }],
                game_start_ts=gs_ts,
                now_ts=now_ts,
                min_edge=0.01,
                max_edge_sanity=0.50,
            )
            self.assertIsNotNone(ref_cand)
            exp_p_6d = float(ref_cand["p_yes_fair"])

            # Now set spread book right on exp_p_6d so 0 entry edge exists
            sp_yb_tight = _mk_book("SP_Y", round(exp_p_6d - 0.01, 2), round(exp_p_6d + 0.01, 2), now_ts)
            sp_nb_tight = _mk_book("SP_N", round(1.0 - exp_p_6d - 0.01, 2), round(1.0 - exp_p_6d + 0.01, 2), now_ts)
            arena._eval_t6d_ml_spread_triangles(
                game_events=[{
                    "id": "ev_6d",
                    "league": "NBA",
                    "title": "Pacers vs. Heat",
                    "markets": [
                        {
                            "id": "m_6d_ml",
                            "sportsMarketType": "moneyline",
                            "question": "Pacers vs. Heat",
                            "outcomes": '["Pacers", "Heat"]',
                            "clobTokenIds": '["ML_Y", "ML_N"]',
                            "gameStartTime": gs_iso,
                            "volumeNum": 10000.0,
                        },
                        {
                            "id": "m_6d_sp",
                            "sportsMarketType": "spreads",
                            "question": "Spread: Pacers (-2.5)",
                            "outcomes": '["Pacers", "Heat"]',
                            "clobTokenIds": '["SP_Y", "SP_N"]',
                            "gameStartTime": gs_iso,
                            "volumeNum": 5000.0,
                        },
                    ],
                }],
                books={"ML_Y": ml_yb, "ML_N": ml_nb, "SP_Y": sp_yb_tight, "SP_N": sp_nb_tight},
                now_ts=now_ts,
            )
            self.assertEqual(arena._cycle_track_diag["T6D"].get("no_triangle_edge"), 1)
            self.assertIn("m_6d_sp", arena._live_fair_probs_cache)
            self.assertAlmostEqual(arena._live_fair_probs_cache["m_6d_sp"]["p_yes"], exp_p_6d, places=4)

            # B) T7C: all 3 sub-domains (props, US 1H, EU soccer) with 0 entry edge record exact Kalshi midpoint,
            # while disputed markets fail closed.
            arena._eval_t7c_kalshi_extended_oracle(
                kalshi_t7c_snap={
                    "nba_ext_props": [{
                        "ticker": "KXNBAREB-TEST",
                        "player_norm": "nikola jokic",
                        "stat_type": "REB",
                        "ou_line": 12.5,
                        "yes_bid": 0.54,
                        "yes_ask": 0.56,
                        "game_date_ymd": "2026-12-07",
                    }],
                    "us_1h_lines": [{
                        "ticker": "KXNBA1HTOTAL-TEST",
                        "league": "NBA",
                        "kind": "FIRST_HALF_TOTAL",
                        "team0": "Chicago",
                        "team1": "Brooklyn",
                        "ou_line": 115.5,
                        "yes_bid": 0.48,
                        "yes_ask": 0.50,
                        "game_date_ymd": "2026-12-07",
                    }],
                    "eu_soccer": [{
                        "ticker": "KXUCLTOTAL-TEST",
                        "league": "UCL",
                        "kind": "TOTAL",
                        "team0": "Arsenal",
                        "team1": "Inter",
                        "ou_line": 2.5,
                        "yes_bid": 0.60,
                        "yes_ask": 0.62,
                        "game_date_ymd": "2026-12-07",
                    }],
                },
                prop_markets=[
                    {
                        "id": "m_prop_ok",
                        "_event_id": "ev_prop",
                        "sportsMarketType": "rebounds",
                        "question": "Nikola Jokic: Rebounds O/U 12.5",
                        "outcomes": '["Over", "Under"]',
                        "clobTokenIds": '["P_Y", "P_N"]',
                        "gameStartTime": gs_iso,
                        "volumeNum": 5000.0,
                    },
                    {
                        "id": "m_prop_disp",
                        "_event_id": "ev_prop",
                        "sportsMarketType": "rebounds",
                        "question": "Nikola Jokic: Rebounds O/U 12.5",
                        "outcomes": '["Over", "Under"]',
                        "clobTokenIds": '["P_Y", "P_N"]',
                        "gameStartTime": gs_iso,
                        "volumeNum": 5000.0,
                        "umaResolutionStatus": "disputed",
                    },
                ],
                alt_trees=[{
                    "id": "ev_1h",
                    "league": "NBA",
                    "title": "Nets vs. Bulls",
                    "t7b_submarkets": [{
                        "id": "m_1h_ok",
                        "sportsMarketType": "first_half_totals",
                        "question": "Nets vs. Bulls: 1H O/U 115.5",
                        "outcomes": '["Over", "Under"]',
                        "clobTokenIds": '["H_Y", "H_N"]',
                        "gameStartTime": gs_iso,
                        "volumeNum": 5000.0,
                    }],
                }],
                soccer_paired_events=[{
                    "id": "ev_ucl",
                    "home_team": "Arsenal",
                    "away_team": "Inter",
                    "game_start_ts": gs_ts,
                    "submarkets": [{
                        "id": "m_eu_ok",
                        "sportsMarketType": "totals",
                        "question": "Arsenal vs. Inter: O/U 2.5",
                        "outcomes": '["Over", "Under"]',
                        "clobTokenIds": '["E_Y", "E_N"]',
                        "volumeNum": 5000.0,
                    }],
                }],
                books={
                    "P_Y": _mk_book("P_Y", 0.54, 0.56, now_ts),
                    "P_N": _mk_book("P_N", 0.44, 0.46, now_ts),
                    "H_Y": _mk_book("H_Y", 0.48, 0.50, now_ts),
                    "H_N": _mk_book("H_N", 0.50, 0.52, now_ts),
                    "E_Y": _mk_book("E_Y", 0.60, 0.62, now_ts),
                    "E_N": _mk_book("E_N", 0.38, 0.40, now_ts),
                },
                now_ts=now_ts,
            )
            self.assertEqual(arena._cycle_track_diag["T7C"].get("props_no_edge"), 2)
            self.assertEqual(arena._cycle_track_diag["T7C"].get("us_1h_no_edge"), 1)
            self.assertEqual(arena._cycle_track_diag["T7C"].get("eu_soccer_no_edge"), 1)
            self.assertAlmostEqual(arena._live_fair_probs_cache["m_prop_ok"]["p_yes"], 0.55, places=4)
            self.assertAlmostEqual(arena._live_fair_probs_cache["m_1h_ok"]["p_yes"], 0.49, places=4)
            self.assertAlmostEqual(arena._live_fair_probs_cache["m_eu_ok"]["p_yes"], 0.61, places=4)
            self.assertNotIn("m_prop_disp", arena._live_fair_probs_cache)

    def test_04_manifest_lf_ledger_parity_and_permission_gate(self) -> None:
        rel_test = "tests/test_pcl091_auto_canary_wave1_allowlist_and_promoted_sync.py"
        self.assertIn(rel_test, DEPLOY_MANIFEST)
        self.assertIn(rel_test, LOCAL_DEPLOYED_MODELS_QA_GATE)
        touched = [
            "scripts/auto_graduate_shadow_winners.py",
            "scripts/barbell_shadow_arena.py",
            "scripts/deploy_polymarket_live.py",
            rel_test,
            "POLICY_CHANGE_LEDGER.md",
            "ops/autonomy/POLICY_CHANGE_LEDGER.md",
        ]
        for rel in touched:
            p = REPO_ROOT / rel
            self.assertTrue(p.exists(), rel)
            self.assertNotIn(b"\r\n", p.read_bytes(), f"CRLF detected in {rel}")
            if rel.endswith(".py"):
                py_compile.compile(str(p), doraise=True)
        self.assertEqual(
            (REPO_ROOT / "POLICY_CHANGE_LEDGER.md").read_bytes(),
            (REPO_ROOT / "ops/autonomy/POLICY_CHANGE_LEDGER.md").read_bytes(),
        )
        cfg = json.loads((REPO_ROOT / "config/paa_autonomy_config.json").read_text(encoding="utf-8"))
        ok, reasons = PermissionGate(cfg).inspect_candidate_diff(changed_files=touched, diff_text="")
        self.assertTrue(ok, reasons)
        self.assertEqual(reasons, [])


if __name__ == "__main__":
    unittest.main()
