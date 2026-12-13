#!/usr/bin/env python3
"""PCL-090: Owner-authorized T5H 3.0% canary tightening, T5B sub-engine WFO clip-weight split, and Antigravity 2.0 config.json detection tests."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402, F401

import scripts.barbell_shadow_arena as bsa  # noqa: E402
import scripts.deploy_polymarket_live as dpl  # noqa: E402
from src.paa_os.permissions import PermissionGate  # noqa: E402
from src.paa_os.profit_orchestrator import _detect_antigravity_sidecar_enabled  # noqa: E402
from src.polymarket_research.graduated_tournament_live_executor import (  # noqa: E402
    _classify_t5b_subengine_domain,
    step_v14_graduated_tournament_orchestrator,
)
from src.polymarket_research.holistic_strategy_governance import (  # noqa: E402
    DEFAULT_HOLISTIC_CONFIG,
    _deep_merge_validated,
)


class _StubExecutor:
    def __init__(self, bankroll: float = 200.0) -> None:
        self.dry_run = True
        self._collat = float(bankroll)
        self.posted_maker = []
        self.sniped_taker = []
        self._oid_seq = 0

    def get_available_collateral(self) -> float:
        return self._collat

    def peek_cached_fee_params(self, cid: str, tok: str):
        return (0.0, 1.0)

    def get_token_order_version(self, tok: str) -> int:
        return 2

    def post_maker_entry_order(self, **kwargs):
        self._oid_seq += 1
        oid = f"OID_MKR_{self._oid_seq}"
        px = float(kwargs["price"])
        notional = float(kwargs["notional_usd"])
        sh = round(notional / px, 4)
        rec = {
            "orderID": oid,
            "market_id": kwargs.get("market_id"),
            "price": px,
            "shares": sh,
            "notional_usd": round(sh * px, 4),
        }
        self.posted_maker.append(rec)
        return rec

    def execute_snipe_order(self, **kwargs):
        self._oid_seq += 1
        oid = f"OID_TKR_{self._oid_seq}"
        px = float(kwargs["target_price"])
        notional = float(kwargs["notional_usd"])
        sh = round(notional / px, 4)
        self._collat = round(self._collat - notional, 4)
        self.sniped_taker.append({"order_id": oid, "market_id": kwargs.get("market_id"), "notional_usd": notional})
        return SimpleNamespace(
            success=True,
            order_id=oid,
            size=sh,
            price=px,
            fee_usd=0.0,
            notional_usd=notional,
            details={},
        )


def _mk_harvester(now_ts: float, bankroll: float = 200.0):
    ex = _StubExecutor(bankroll=bankroll)
    disk_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
    merged = _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, disk_cfg)
    rb_cfg = dict(merged["riskless_boxes"])
    rb_cfg["single_leg_post_clinch_only_mode"] = False
    rb_cfg["enable_barbell_graduated_live"] = True
    rb_cfg["barbell_max_open_slots"] = 16
    rb_cfg["barbell_max_resting_quotes"] = 16
    rb_cfg["barbell_t5b_max_resting_quotes"] = 12
    # Isolate PCL-090 subengine-split unit fixture from live PCL-119 esports pause
    rb_cfg["wave2_deferred_barbell_tracks"] = []
    rb_cfg["barbell_graduated_tracks"] = list(dict.fromkeys(list(rb_cfg.get("barbell_graduated_tracks") or []) + [
        "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
        "T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES",
    ]))
    rb_cfg["graduated_wave1_allowed_barbell_tracks"] = list(rb_cfg["barbell_graduated_tracks"])
    _ov = dict(rb_cfg.get("barbell_track_nav_pct_overrides") or {})
    _ov["T5B_KALSHI_MACRO_AND_MAKER_ORACLE"] = 0.105
    _ov["T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES"] = 0.035
    rb_cfg["barbell_track_nav_pct_overrides"] = _ov
    _mov = dict(rb_cfg.get("graduated_kelly_min_nav_pct_overrides") or {})
    _mov["T5B_KALSHI_MACRO_AND_MAKER_ORACLE"] = 0.055
    _mov["T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES"] = 0.025
    rb_cfg["graduated_kelly_min_nav_pct_overrides"] = _mov
    rb_cfg["graduated_kelly_mult"] = 0.65
    rb_cfg["non_r0_max_per_factor_direction_usd"] = 24.0
    rb_cfg["non_r0_max_per_factor_direction_nav_pct"] = 0.14
    rb_cfg["non_r0_max_per_macro_factor_usd"] = 48.0
    rb_cfg["non_r0_max_total_open_exposure_nav_pct"] = 0.84
    rb_cfg["barbell_max_open_nav_pct"] = 0.84
    rb_cfg["barbell_t5_max_tte_days"] = 7.5
    merged["riskless_boxes"] = rb_cfg
    harv = SimpleNamespace(
        dry_run=True,
        executor=ex,
        live_bankroll=bankroll,
        reconciled_nav_usd=bankroll,
        total_account_equity=bankroll,
        _last_known_collateral=bankroll,
        holistic_config=merged,
        v8_config=rb_cfg,
        _riskless_boxes_cfg=rb_cfg,
        closed_positions=[],
        active_boxes={},
        _grad_tourn_open_positions={},
        _grad_tourn_active_quotes={},
        _grad_tourn_seen_signals={},
        control_plane=None,
    )
    return harv, ex


class TestPcl090T5bSubengineWfoAndT5hTightening(unittest.TestCase):
    def test_01_live_config_envelope_and_schema_bounds(self) -> None:
        disk_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        merged = _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, disk_cfg)
        rb = merged["riskless_boxes"]
        ov = rb["barbell_track_nav_pct_overrides"]

        # PCL-119: T5H & T5B demoted from live overrides and locked in wave2_deferred_barbell_tracks
        self.assertNotIn("T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES", ov)
        self.assertNotIn("T5B_KALSHI_MACRO_AND_MAKER_ORACLE", ov)
        self.assertIn("T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES", rb["wave2_deferred_barbell_tracks"])
        self.assertIn("T5B_KALSHI_MACRO_AND_MAKER_ORACLE", rb["wave2_deferred_barbell_tracks"])
        self.assertAlmostEqual(rb["barbell_t5b_sports_max_nav_pct"], 0.030, places=4)
        self.assertAlmostEqual(rb["barbell_t5b_macro_max_nav_pct"], 0.030, places=4)
        self.assertAlmostEqual(rb["barbell_t5b_props_max_nav_pct"], 0.030, places=4)
        self.assertFalse(rb["enable_barbell_t5b_weather_live"])
        self.assertFalse(rb["enable_barbell_t5b_sports_live"])

        ok_env, vio = PermissionGate().inspect_config_envelope(DEFAULT_HOLISTIC_CONFIG, disk_cfg)
        self.assertTrue(ok_env, f"PermissionGate rejected PCL-090 config: {vio}")

        for bad_key in (
            "barbell_t5b_sports_max_nav_pct",
            "barbell_t5b_macro_max_nav_pct",
            "barbell_t5b_props_max_nav_pct",
        ):
            with self.assertRaises(ValueError):
                _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, {"riskless_boxes": {bad_key: 0.12}})

    def test_02_classify_t5b_subengine_domain_fail_closed(self) -> None:
        self.assertEqual(
            _classify_t5b_subengine_domain({"sub_engine": "KALSHI_ESPORTS_0FEE_MAKER"}),
            "ESPORTS",
        )
        self.assertEqual(
            _classify_t5b_subengine_domain(
                {"factor_key": "KMKR:KXCS2GAME:1519999", "question": "Counter-Strike: Alpha vs Beta (BO3)"}
            ),
            "ESPORTS",
        )
        self.assertEqual(
            _classify_t5b_subengine_domain(
                {"factor_key": "KMKR:KXNBAGAME:401800", "question": "Clippers vs. Timberwolves"}
            ),
            "SPORTS",
        )
        self.assertEqual(
            _classify_t5b_subengine_domain(
                {"factor_key": "KMKR:KXFEDDECISION:26DEC", "question": "Fed decision in December?"}
            ),
            "MACRO",
        )
        self.assertEqual(
            _classify_t5b_subengine_domain(
                {"factor_key": "KMKR:KXNBAPTS:12345", "question": "LeBron James: 25+ points?"}
            ),
            "PROPS",
        )
        self.assertEqual(
            _classify_t5b_subengine_domain(
                {
                    "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
                    "factor_key": "KMKR:KXHIGHLAX:2026-12-08",
                    "question": "Will the highest temperature in Los Angeles be between 66-67°F?",
                }
            ),
            "WEATHER",
        )
        # Ambiguous / unlabeled T5B payload must fail closed to SPORTS (3.0% cap), never 6.8% ESPORTS!
        self.assertEqual(_classify_t5b_subengine_domain({"question": "Unclassified Kalshi match"}), "SPORTS")

    def test_03_live_orchestrator_t5b_subengine_split_and_t5h_cap(self) -> None:
        now_f = 1_800_000_000.0
        harv, ex = _mk_harvester(now_ts=now_f, bankroll=200.0)
        bk_50 = {
            "bids": [{"price": "0.50", "size": "100"}],
            "asks": [{"price": "0.51", "size": "100"}],
            "_ws_ts": now_f,
        }

        sigs = [
            # 1. T5B Esports -> keeps full 6.8% NAV cap ($13.60 at $200 NAV)
            {
                "source": "BARBELL",
                "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
                "sub_engine": "KALSHI_ESPORTS_0FEE_MAKER",
                "signal_id": "sig_esp",
                "emitted_ts": now_f,
                "market_id": "M_T5B_ESP",
                "condition_id": "0x" + "1" * 64,
                "token_id": "TOK_ESP",
                "event_id": "EV_ESP",
                "factor_key": "KMKR:KXCS2GAME:EV_ESP",
                "question": "Counter-Strike: Team A vs Team B (BO3)",
                "side": "YES",
                "execution_mode": "POST_ONLY_MAKER",
                "limit_px": 0.50,
                "p_side_model": 0.80,
                "edge_bps": 3000.0,
                "suggested_notional_usd": 40.0,
                "game_start_ts": now_f + 3600.0,
                "end_ts": now_f + 7200.0,
                "_override_book": bk_50,
            },
            # 2. T5B US Sports -> capped <= 3.0% NAV ($6.00 at $200 NAV)
            {
                "source": "BARBELL",
                "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
                "sub_engine": "KALSHI_SPORTS_0FEE_MAKER",
                "signal_id": "sig_spt",
                "emitted_ts": now_f,
                "market_id": "M_T5B_SPT",
                "condition_id": "0x" + "2" * 64,
                "token_id": "TOK_SPT",
                "event_id": "EV_SPT",
                "factor_key": "KMKR:KXNBAGAME:EV_SPT",
                "question": "Magic vs. Cavaliers",
                "side": "YES",
                "execution_mode": "POST_ONLY_MAKER",
                "limit_px": 0.50,
                "p_side_model": 0.80,
                "edge_bps": 3000.0,
                "suggested_notional_usd": 40.0,
                "game_start_ts": now_f + 3600.0,
                "end_ts": now_f + 7200.0,
                "_override_book": bk_50,
            },
            # 3. T5B Macro -> capped <= 3.0% NAV ($6.00 at $200 NAV)
            {
                "source": "BARBELL",
                "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
                "sub_engine": "KALSHI_MACRO_0FEE_MAKER",
                "signal_id": "sig_mac",
                "emitted_ts": now_f,
                "market_id": "M_T5B_MAC",
                "condition_id": "0x" + "3" * 64,
                "token_id": "TOK_MAC",
                "event_id": "EV_MAC",
                "factor_key": "KMKR:KXFEDDECISION:26DEC",
                "question": "Fed decreases interest rates by 25 bps after December meeting?",
                "side": "YES",
                "execution_mode": "POST_ONLY_MAKER",
                "limit_px": 0.50,
                "p_side_model": 0.80,
                "edge_bps": 3000.0,
                "suggested_notional_usd": 40.0,
                "end_ts": now_f + 5.0 * 86400.0,
                "_override_book": bk_50,
            },
            # 4. T5B Props -> capped <= 3.0% NAV ($6.00 at $200 NAV)
            {
                "source": "BARBELL",
                "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
                "sub_engine": "KALSHI_PROPS_0FEE_MAKER",
                "signal_id": "sig_prp",
                "emitted_ts": now_f,
                "market_id": "M_T5B_PRP",
                "condition_id": "0x" + "4" * 64,
                "token_id": "TOK_PRP",
                "event_id": "EV_PRP",
                "factor_key": "KMKR:KXNBAPTS:EV_PRP",
                "question": "Nikola Jokic: 25+ points?",
                "side": "YES",
                "execution_mode": "POST_ONLY_MAKER",
                "limit_px": 0.50,
                "p_side_model": 0.80,
                "edge_bps": 3000.0,
                "suggested_notional_usd": 40.0,
                "game_start_ts": now_f + 3600.0,
                "end_ts": now_f + 7200.0,
                "_override_book": bk_50,
            },
            # 5. T5H Post-Map-1 -> tightened from 6.2% ($12.40) down to 3.0% ($6.00 at $200 NAV)
            {
                "source": "BARBELL",
                "track_id": "T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES",
                "sub_engine": "ESPORTS_POST_MAP1",
                "signal_id": "sig_t5h",
                "emitted_ts": now_f,
                "market_id": "M_T5H",
                "condition_id": "0x" + "5" * 64,
                "token_id": "TOK_T5H",
                "event_id": "EV_T5H",
                "factor_key": "T5H:EV_T5H",
                "question": "Dota 2: Spirit vs Liquid (BO3)",
                "side": "YES",
                "execution_mode": "POST_ONLY_MAKER",
                "allow_inplay": True,
                "limit_px": 0.50,
                "p_side_model": 0.80,
                "edge_bps": 3000.0,
                "suggested_notional_usd": 40.0,
                "end_ts": now_f + 7200.0,
                "_override_book": bk_50,
            },
        ]

        step_v14_graduated_tournament_orchestrator(
            harv,
            now_ts=now_f,
            signals_override=sigs,
            meta_fetcher=lambda _mid: {"closed": False},
        )
        by_mid = {p["market_id"]: p["notional_usd"] for p in ex.posted_maker}
        self.assertGreaterEqual(by_mid["M_T5B_ESP"], 11.00)  # PCL-111: 5.5%..10.5% * $200 = $11..$21
        self.assertLessEqual(by_mid["M_T5B_ESP"], 21.00 + 1e-6)  # PCL-111: 10.5% * $200 = $21.00
        self.assertNotIn("M_T5B_SPT", by_mid)  # PCL-102: enable_barbell_t5b_sports_live=False pauses NBA/NHL sports
        self.assertLessEqual(by_mid["M_T5B_MAC"], 6.00 + 1e-6)
        self.assertLessEqual(by_mid["M_T5B_PRP"], 6.00 + 1e-6)
        self.assertLessEqual(by_mid["M_T5H"], 7.00 + 1e-6)  # PCL-111: 3.5% * $200 = $7.00

        # Verify `sub_engine` is persisted onto resting quotes
        self.assertEqual(harv._grad_tourn_active_quotes["M_T5B_ESP"]["sub_engine"], "KALSHI_ESPORTS_0FEE_MAKER")
        self.assertEqual(harv._grad_tourn_active_quotes["M_T5H"]["sub_engine"], "ESPORTS_POST_MAP1")

    def test_04_arena_live_signal_emits_sub_engine(self) -> None:
        now_ts = datetime(2026, 12, 7, 18, 0, 0, tzinfo=timezone.utc).timestamp()
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            arena._emit_generic_barbell_live_signal(
                "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
                sig_prefix="BB_T5B",
                cand={
                    "sub_engine": "KALSHI_ESPORTS_0FEE_MAKER",
                    "market_id": "991122",
                    "cluster_id": "KMKR:KXCS2GAME:991122",
                    "factor_key": "KMKR:KXCS2GAME:991122",
                    "side": "YES",
                    "limit_px": 0.48,
                    "p_model": 0.56,
                    "edge_bps": 800.0,
                    "notional_usd": 12.0,
                    "execution_mode": "POST_ONLY_MAKER",
                },
                m={"id": "991122", "conditionId": "0x" + "a" * 64, "question": "CS2: A vs B", "endDate": "2026-12-08T18:00:00Z"},
                eid="991122",
                tok="TOK_991122",
                category="sports",
                now_ts=now_ts,
                execution_mode="POST_ONLY_MAKER",
                game_start_ts=now_ts + 3600.0,
            )
            sig_file = Path(td) / "live_graduated_signals.jsonl"
            rows = [json.loads(ln) for ln in sig_file.read_text(encoding="utf-8").splitlines() if ln.strip()]
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["sub_engine"], "KALSHI_ESPORTS_0FEE_MAKER")

    def test_05_antigravity_v2_config_json_sidecar_detection(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            cfg_dir = Path(td)
            # 1. Antigravity 2.0 `config.json` enabled
            (cfg_dir / "config.json").write_text(
                json.dumps({"sidecars": {"dominus-profit-orchestrator": {"enabled": True}}}),
                encoding="utf-8",
            )
            en, p = _detect_antigravity_sidecar_enabled("dominus-profit-orchestrator", gemini_cfg_dir=cfg_dir)
            self.assertTrue(en)
            self.assertEqual(p.name, "config.json")

            # 2. Disabled in `config.json`
            (cfg_dir / "config.json").write_text(
                json.dumps({"sidecars": {"dominus-profit-orchestrator": {"enabled": False}}}),
                encoding="utf-8",
            )
            en2, _ = _detect_antigravity_sidecar_enabled("dominus-profit-orchestrator", gemini_cfg_dir=cfg_dir)
            self.assertFalse(en2)

            # 3. Legacy `user_config.json` fallback when `config.json` lacks sidecar entry
            (cfg_dir / "config.json").unlink()
            (cfg_dir / "user_config.json").write_text(
                json.dumps({"sidecars": {"dominus-profit-orchestrator": {"enabled": True}}}),
                encoding="utf-8",
            )
            en3, p3 = _detect_antigravity_sidecar_enabled("dominus-profit-orchestrator", gemini_cfg_dir=cfg_dir)
            self.assertTrue(en3)
            self.assertEqual(p3.name, "user_config.json")

    def test_06_deploy_manifest_pure_lf_and_ledger_parity(self) -> None:
        rel_self = "tests/test_pcl090_t5b_subengine_wfo_and_t5h_tightening.py"
        self.assertIn(rel_self, dpl.DEPLOY_MANIFEST)
        self.assertIn(rel_self, dpl.LOCAL_DEPLOYED_MODELS_QA_GATE)
        for rel in (
            rel_self,
            "config/polymarket_strategy_and_risk.json",
            "src/polymarket_research/holistic_strategy_governance.py",
            "src/polymarket_research/graduated_tournament_live_executor.py",
            "scripts/barbell_shadow_arena.py",
            "src/paa_os/profit_orchestrator.py",
            "POLICY_CHANGE_LEDGER.md",
            "ops/autonomy/POLICY_CHANGE_LEDGER.md",
        ):
            raw = (REPO_ROOT / rel).read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF detected in {rel}")
        self.assertEqual(
            (REPO_ROOT / "POLICY_CHANGE_LEDGER.md").read_bytes(),
            (REPO_ROOT / "ops" / "autonomy" / "POLICY_CHANGE_LEDGER.md").read_bytes(),
        )


if __name__ == "__main__":
    unittest.main()
