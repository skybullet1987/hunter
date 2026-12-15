#!/usr/bin/env python3
"""PCL-107: Shadow fleet pruning (`T5C`, `T5I`, `T6B`, `T6E`), bounded Gamma held-market
hydration fallback (fixing `T9J` `7591011` fair-prob blindness), `T7E` verified closed-bracket
`negRiskAugmented=True` crypto partition unblock + `offset=50`, `R0` unfilled expiry reason
counters, and `post_maker_exit_order` 60s inventory-shortfall backoff."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys
import tempfile
import types
import unittest
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402, F401

import scripts.barbell_shadow_arena as bsa  # noqa: E402
import scripts.deploy_polymarket_live as deploy_mod  # noqa: E402
import scripts.evaluate_barbell_graduation as ebg  # noqa: E402
from src.paa_os.permissions import PermissionGate  # noqa: E402
from src.polymarket_research.graduated_tournament_live_executor import (  # noqa: E402
    step_v14_graduated_tournament_orchestrator,
)

TEST_REL = "tests/test_pcl107_shadow_pruning_pinned_gamma_t7e_and_tp_backoff.py"
PRUNED_PCL107 = (
    "T5C_SPORTS_ALT_LINE_CURVE_RV",
    "T5I_NEGRISK_ELIMINATION_SPILLOVER",
    "T6B_TOUCH_BARRIER_SURFACE_AND_TERM_RV",
    "T6E_PARTITION_CDF_PROBIT_SPLINE_RV",
)


def _mk_btc_11_brackets(base_id: int = 7537861, *, date_lbl: str = "December 9") -> list[dict]:
    qs = [f"Will the price of Bitcoin be less than $50,000 on {date_lbl}?"]
    gits = ["<50,000"]
    for lo in range(50000, 68000, 2000):
        hi = lo + 2000
        qs.append(f"Will the price of Bitcoin be between ${lo:,} and ${hi:,} on {date_lbl}?")
        gits.append(f"{lo:,}-{hi:,}")
    qs.append(f"Will the price of Bitcoin be greater than $68,000 on {date_lbl}?")
    gits.append(">68,000")
    out = []
    for i, (q, g) in enumerate(zip(qs, gits)):
        mid = str(base_id + i * 2)
        out.append({
            "id": mid,
            "question": q,
            "groupItemTitle": g,
            "closed": False,
            "acceptingOrders": True,
            "negRiskOther": False,
            "clobTokenIds": json.dumps([f"tok_y_{mid}", f"tok_n_{mid}"]),
            "outcomes": json.dumps(["Yes", "No"]),
            "volumeNum": 5000.0,
        })
    return out


def _mk_xrp_11_brackets() -> list[dict]:
    qs = ["Will the price of XRP be less than $0.50 on December 8?"]
    for i in range(5, 14):
        qs.append(f"Will the price of XRP be between ${i/10:.2f} and ${(i+1)/10:.2f} on December 8?")
    qs.append("Will the price of XRP be greater than $1.40 on December 8?")
    return [
        {
            "id": str(7505622 + i),
            "question": q,
            "groupItemTitle": "",
            "closed": False,
            "acceptingOrders": True,
            "negRiskOther": False,
            "clobTokenIds": json.dumps([f"xy_{i}", f"xn_{i}"]),
        }
        for i, q in enumerate(qs)
    ]


class _ShortfallMakerExec:
    def __init__(self, err_msg: str) -> None:
        self.err_msg = err_msg
        self.maker_calls: list[dict] = []
        self.unwind_calls: list[dict] = []

    def execute_unwind_order(self, *args, **kwargs):
        self.unwind_calls.append(dict(kwargs))
        return {"success": False, "outcome_unknown": False, "error": "NO_TAKER"}

    def post_maker_exit_order(self, *args, **kwargs):
        self.maker_calls.append(dict(kwargs))
        return {"success": False, "orderID": None, "error": self.err_msg, "retryable": True}

    def get_order_status(self, _oid: str):
        return {"status": "OPEN", "size_matched": 0.0}

    def cancel_order(self, _oid: str):
        return True


class TestPCL107ShadowPruningPinnedGammaT7EAndTPBackoff(unittest.TestCase):
    def test_01_paused_tracks_pruning_and_fallback_parity(self) -> None:
        for tid in PRUNED_PCL107:
            if tid in (bsa.REPAIRED_PCL158_UNPAUSED_SHADOW_TRACKS - bsa.PAUSED_PCL173_SHADOW_TRACKS - bsa.PAUSED_PCL185_SHADOW_TRACKS):
                self.assertNotIn(tid, bsa.PAUSED_LIVE_SHADOW_TRACKS)
                self.assertNotIn(tid, ebg.PAUSED_LIVE_SHADOW_TRACKS)
            else:
                self.assertIn(tid, bsa.PAUSED_LIVE_SHADOW_TRACKS)
                self.assertIn(tid, ebg.PAUSED_LIVE_SHADOW_TRACKS)
        # Verify defensive except-block literal in evaluate_barbell_graduation.py stays synced
        ebg_src = (REPO_ROOT / "scripts" / "evaluate_barbell_graduation.py").read_text(encoding="utf-8")
        for tid in PRUNED_PCL107:
            self.assertIn(f'"{tid}"', ebg_src, f"Missing fallback paused track {tid}")
        # Active / fixture tracks remain unpaused (T9J pruned in PCL-185)
        for keep_tid in (
            "T2C_DERIBIT_IV_AND_MACRO_LADDERS",
            "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "T8A_KALSHI_EXTENDED_ESPORTS_ORACLE",
            "T8B_KALSHI_TENNIS_SHARP_ORACLE",
        ):
            self.assertNotIn(keep_tid, bsa.PAUSED_LIVE_SHADOW_TRACKS)
        self.assertIn("T9J_EQUITY_COMMODITY_MIDRANGE_SKEW_RV", bsa.PAUSED_LIVE_SHADOW_TRACKS)
        self.assertIn("T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER", bsa.PAUSED_LIVE_SHADOW_TRACKS)

    def test_02_verified_closed_crypto_price_partition_rules(self) -> None:
        btc = _mk_btc_11_brackets()
        self.assertTrue(bsa.is_verified_closed_crypto_price_partition(btc))
        self.assertTrue(bsa.is_verified_closed_crypto_price_partition(_mk_xrp_11_brackets()))

        # Reject "Other" / negRiskOther / placeholder
        bad_other = [dict(m) for m in btc]
        bad_other[3]["negRiskOther"] = True
        self.assertFalse(bsa.is_verified_closed_crypto_price_partition(bad_other))

        bad_q = [dict(m) for m in btc]
        bad_q.append({
            "id": "999",
            "question": "Other outcome on December 9?",
            "groupItemTitle": "Other",
            "closed": False,
            "acceptingOrders": True,
        })
        self.assertFalse(bsa.is_verified_closed_crypto_price_partition(bad_q))

        # Reject missing interior bracket (contiguity gap)
        gapped = [dict(m) for m in btc if "$54,000 and $56,000" not in m["question"]]
        self.assertFalse(bsa.is_verified_closed_crypto_price_partition(gapped))

        # Reject missing upper or lower tail
        self.assertFalse(bsa.is_verified_closed_crypto_price_partition(btc[:-1]))
        self.assertFalse(bsa.is_verified_closed_crypto_price_partition(btc[1:]))

        # Reject closed / non-accepting leg
        closed_leg = [dict(m) for m in btc]
        closed_leg[0]["closed"] = True
        self.assertFalse(bsa.is_verified_closed_crypto_price_partition(closed_leg))

        # Reject < 5 legs
        self.assertFalse(bsa.is_verified_closed_crypto_price_partition(btc[:4]))

    def test_03_fetch_t7e_unblocks_verified_augmented_and_offset50(self) -> None:
        now_ts = 1_796_745_000.0
        end_iso = datetime.fromtimestamp(now_ts + 24.0 * 3600.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        ev_ok_0 = {
            "id": "1496060",
            "title": "Bitcoin price on December 9?",
            "endDate": end_iso,
            "negRisk": True,
            "negRiskAugmented": True,
            "markets": _mk_btc_11_brackets(7537861),
        }
        ev_bad_0 = {
            "id": "1496099",
            "title": "Ethereum price on December 9?",
            "endDate": end_iso,
            "negRisk": True,
            "negRiskAugmented": True,
            "markets": _mk_btc_11_brackets(7600000) + [{
                "id": "7600099",
                "question": "Other Ethereum price on December 9?",
                "groupItemTitle": "Other",
                "closed": False,
                "acceptingOrders": True,
            }],
        }
        ev_ok_50 = {
            "id": "1490577",
            "title": "XRP price on December 8?",
            "endDate": end_iso,
            "negRisk": True,
            "negRiskAugmented": True,
            "markets": _mk_xrp_11_brackets(),
        }
        calls: list[str] = []

        def _fake_http(url: str, timeout: float = 9.0):
            calls.append(url)
            if "tag_slug=up-or-down" in url:
                return []
            if "offset=0" in url:
                return [ev_ok_0, ev_bad_0]
            if "offset=50" in url:
                return [ev_ok_50]
            return []

        with mock.patch.object(bsa, "_http_json", side_effect=_fake_http):
            snap = bsa.fetch_t7e_updown_and_crypto_partitions(now_ts, open_bar_cache={})
        parts = snap["crypto_partitions"]
        self.assertEqual([p["id"] for p in parts], ["1496060", "1490577"])
        # Raw negRiskAugmented is preserved (so downstream R0_13 stays fail-closed!), while verified flag is True
        self.assertTrue(parts[0]["negRiskAugmented"])
        self.assertTrue(parts[0]["_verified_closed_brackets"])
        self.assertTrue(any("offset=50" in u for u in calls))

        # Evaluator rejects unverified augmented event even if injected directly
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            with mock.patch.object(bsa, "evaluate_t7e_crypto_price_partition_rv", side_effect=AssertionError("MUST_NOT_CALL")):
                arena._eval_t7e_updown_and_partitions(
                    t7e_snap={
                        "updown_markets": [],
                        "crypto_partitions": [{
                            "id": "bad_aug",
                            "title": "Bitcoin price on December 9?",
                            "asset": "BTC",
                            "endDate": end_iso,
                            "negRisk": True,
                            "negRiskAugmented": True,
                            "_verified_closed_brackets": False,
                            "markets": _mk_btc_11_brackets(7537861),
                        }],
                    },
                    deribit_snap={"BTC": {"spot": 59000.0, "iv_atm": 0.55}},
                    books={},
                    now_ts=now_ts,
                )

    def test_04_fetch_missing_live_pinned_markets_hydrates_7591011_and_caches(self) -> None:
        now_ts = 1_796_745_000.0
        cache: dict = {}
        # Empty input -> zero HTTP calls
        with mock.patch.object(bsa, "_http_json", side_effect=AssertionError("NO_HTTP")):
            self.assertEqual(bsa.fetch_missing_live_pinned_markets([], cache=cache, now_ts=now_ts), [])

        tsla_raw = [{
            "id": "7591011",
            "question": "Will Tesla (TSLA) close at <$385 on the final day of trading of the week of Dec 7 – Dec 11?",
            "closed": False,
            "acceptingOrders": True,
            "clobTokenIds": json.dumps(["tok_tsla_y", "tok_tsla_n"]),
            "outcomes": json.dumps(["Yes", "No"]),
            "events": [{"id": "1510001"}],
        }]
        closed_raw = [{"id": "7591099", "question": "Ended?", "closed": True, "acceptingOrders": False}]
        http_calls: list[str] = []

        def _fake_http(url: str, timeout: float = 6.0):
            http_calls.append(url)
            if "id=7591011" in url:
                return tsla_raw
            if "id=7591099" in url:
                return closed_raw
            return []

        with mock.patch.object(bsa, "_http_json", side_effect=_fake_http):
            res1 = bsa.fetch_missing_live_pinned_markets(
                ["7591011", "7591099", "not_numeric", "7591011"],
                cache=cache,
                now_ts=now_ts,
                ttl_sec=120.0,
                max_fetch=10,
            )
        self.assertEqual(len(res1), 1)
        self.assertEqual(res1[0]["id"], "7591011")
        self.assertEqual(res1[0]["_event_id"], "1510001")
        self.assertEqual(len(http_calls), 2)
        self.assertIsNotNone(bsa.parse_equity_commodity_question(res1[0]["question"]))

        # Within 120s TTL -> 0 additional HTTP calls for both active and memoized-closed IDs
        with mock.patch.object(bsa, "_http_json", side_effect=AssertionError("MUST_USE_CACHE")):
            res2 = bsa.fetch_missing_live_pinned_markets(
                ["7591011", "7591099"], cache=cache, now_ts=now_ts + 60.0, ttl_sec=120.0
            )
        self.assertEqual(len(res2), 1)

        # Cache size stays bounded <= 64
        for i in range(80):
            cache[str(8000000 + i)] = (now_ts - 100.0 + i, None)
        with mock.patch.object(bsa, "_http_json", return_value=[]):
            bsa.fetch_missing_live_pinned_markets(["9999999"], cache=cache, now_ts=now_ts + 200.0, ttl_sec=120.0)
        self.assertLessEqual(len(cache), 64)  # strictly capped <= 64 (D-010)

    def test_05_r0_unfilled_reasons_counters(self) -> None:
        now_ts = 1_796_745_000.0
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            tid = "R0_26_COMBAT_UFC_DISTANCE_VS_DECISION_DOMINANCE"
            rq = arena.state["tracks"][tid]["resting_quotes"]
            rq["q_ttl"] = {
                "token_id": "a1", "opened_ts": now_ts - 1000.0, "quote_ttl_sec": 900.0,
                "limit_px": 0.40, "r0_structure": "SINGLE_LEG",
            }
            rq["q_pre"] = {
                "token_id": "a1", "opened_ts": now_ts - 10.0, "quote_ttl_sec": 900.0,
                "game_start_ts": now_ts + 60.0, "allow_inplay": False,
                "limit_px": 0.40, "r0_structure": "SINGLE_LEG",
            }
            rq["q_mid"] = {
                "token_id": "a_drop", "opened_ts": now_ts - 10.0, "quote_ttl_sec": 900.0,
                "limit_px": 0.50, "cancel_on_mid_drop": 0.02, "r0_structure": "SINGLE_LEG",
            }
            rq["q_hmiss"] = {
                "token_id": "a_ok", "opened_ts": now_ts - 10.0, "quote_ttl_sec": 900.0,
                "limit_px": 0.40, "r0_structure": "MULTI_LEG_BOX",
                "hedge_leg": {"token_id": "h_missing"},
            }
            rq["q_box"] = {
                "token_id": "a_ok", "opened_ts": now_ts - 10.0, "quote_ttl_sec": 900.0,
                "limit_px": 0.40, "max_box_cost_net": 0.985, "r0_structure": "MULTI_LEG_BOX",
                "hedge_leg": {"token_id": "h_exp", "fee_rate": 0.0, "fee_exponent": 1.0},
            }
            books = {
                "a_drop": bsa.L2BookSnapshot("a_drop", [(0.45, 50.0)], [(0.49, 50.0)], now_ts),
                "a_ok": bsa.L2BookSnapshot("a_ok", [(0.39, 50.0)], [(0.45, 50.0)], now_ts),
                "h_exp": bsa.L2BookSnapshot("h_exp", [(0.59, 50.0)], [(0.61, 50.0)], now_ts),
            }
            arena._process_resting_quotes(books, now_ts)
            ur = arena.state["tracks"][tid].get("unfilled_reasons") or {}
            self.assertEqual(ur.get("TTL_EXPIRED"), 1)
            self.assertEqual(ur.get("PREGAME_CUTOFF"), 1)
            self.assertEqual(ur.get("MID_DROP_CANCEL"), 1)
            self.assertEqual(ur.get("HEDGE_BOOK_MISSING"), 1)
            self.assertEqual(ur.get("BOX_COST_EXCEEDED"), 1)
            self.assertEqual(rq, {})

    def test_06_post_maker_exit_inventory_shortfall_60s_backoff(self) -> None:
        now_f = 1_796_745_000.0
        with tempfile.TemporaryDirectory() as td:
            fp = Path(td) / "fair_probs.json"
            ex = _ShortfallMakerExec(
                "INSUFFICIENT_UNRESERVED_BALANCE: INSUFFICIENT_CONDITIONAL_BALANCE: Unreserved balance 0.00 < requested exit size 15.00"
            )
            rb_cfg = {
                "enable_barbell_graduated_live": True,
                "barbell_graduated_tracks": ["T4G_ESPORTS_BO3_MATH_RV"],
                "graduated_wave1_allowed_barbell_tracks": ["T4G_ESPORTS_BO3_MATH_RV"],
                "barbell_max_open_slots": 18,
                "barbell_max_open_nav_pct": 0.65,
                "barbell_max_resting_quotes": 12,
                "enable_graduated_early_tp_recycling": True,
                "graduated_early_tp_quote_ttl_sec": 600.0,
            }
            pos = {
                "slot_id": "GTRN_7666253_1796700079",
                "market_id": "7666253",
                "source": "BARBELL",
                "track_id": "T4G_ESPORTS_BO3_MATH_RV",
                "live_sleeve": "BARBELL_T4G_ESPORTS_BO3",
                "side": "YES",
                "token_id": "TOK_7666253_YES",
                "shares": 15.0,
                "entry_px": 0.30,
                "cost_usd": 4.50,
                "p_side_model": 0.38,
                "fee_rate_applied": 0.0,
                "fee_exponent_applied": 1.0,
                "entry_ts": now_f - 3600.0,
                "end_ts": now_f + 3600.0 * 4.0,
                "status": "POSITION_CONFIRMED",
                # bid=0.31 > entry=0.30 and >= p_curr (0.25) + 0.04 => triggers NEG_EV_SALVAGE_MAKER directly
                "_override_tp_book": {
                    "bids": [{"price": "0.3100", "size": "100"}],
                    "asks": [{"price": "0.3300", "size": "100"}],
                    "_ws_ts": now_f,
                },
            }
            hv = types.SimpleNamespace(
                dry_run=False,
                executor=ex,
                state_file=Path(td) / "live_harvester_state.json",
                _last_known_collateral=60.0,
                live_bankroll=60.0,
                total_account_equity=185.0,
                reconciled_nav_usd=185.0,
                active_positions={},
                closed_positions=[],
                pending_entry_intents={},
                _grad_tourn_open_positions={"7666253": pos},
                _grad_tourn_pending_quotes={},
                _grad_tourn_auto_paused_tracks={},
                _grad_tourn_recent_exit_lockouts={},
                _grad_tourn_recent_entry_lockouts={},
                _grad_tourn_last_mtm_save_ts=now_f,
                risk_halt=False,
                global_halt=False,
                global_halt_reasons=[],
                control_plane=None,
                save_state=lambda: None,
                _riskless_boxes_cfg=rb_cfg,
                strategy_config={"riskless_boxes": rb_cfg},
                risk_config={
                    "riskless_boxes": rb_cfg,
                    "enable_graduated_tournament_live": True,
                    "graduated_early_tp_enabled": True,
                },
                _get_live_book=lambda _tok: None,
                _wallet_token_balance=lambda _tok: (0.0, "ONCHAIN"),
            )
            for dt in (0.0, 0.5, 5.0, 30.0, 59.0):
                fp.write_text(
                    json.dumps({
                        "updated_ts": now_f + dt,
                        "markets": {"7666253": {"p_yes": 0.25, "ts": now_f + dt - 1.0, "track_id": "T8A_KALSHI_EXTENDED_ESPORTS_ORACLE"}},
                    }),
                    encoding="utf-8",
                )
                pos["_override_tp_book"]["_ws_ts"] = now_f + dt
                step_v14_graduated_tournament_orchestrator(
                    hv, now_ts=now_f + dt, signals_override=[], fair_probs_path=fp, meta_fetcher=lambda _m: None
                )
            self.assertEqual(len(ex.unwind_calls), 0)
            self.assertEqual(len(ex.maker_calls), 1)
            self.assertGreaterEqual(float(pos.get("_salvage_retry_after_ts", 0.0)), now_f + 59.0)
            # After 60s backoff elapses, one retry is permitted
            fp.write_text(
                json.dumps({
                    "updated_ts": now_f + 61.0,
                    "markets": {"7666253": {"p_yes": 0.25, "ts": now_f + 60.0, "track_id": "T8A_KALSHI_EXTENDED_ESPORTS_ORACLE"}},
                }),
                encoding="utf-8",
            )
            pos["_override_tp_book"]["_ws_ts"] = now_f + 61.0
            step_v14_graduated_tournament_orchestrator(
                hv, now_ts=now_f + 61.0, signals_override=[], fair_probs_path=fp, meta_fetcher=lambda _m: None
            )
            self.assertEqual(len(ex.maker_calls), 2)

    def test_07_manifest_lf_ledger_parity_and_permission_gate(self) -> None:
        self.assertIn(TEST_REL, deploy_mod.DEPLOY_MANIFEST)
        self.assertIn(TEST_REL, deploy_mod.LOCAL_DEPLOYED_MODELS_QA_GATE)
        touched = [
            "scripts/barbell_shadow_arena.py",
            "scripts/evaluate_barbell_graduation.py",
            "src/polymarket_research/graduated_tournament_live_executor.py",
            "scripts/deploy_polymarket_live.py",
            "tests/test_pcl073_t6_tournament_expansion.py",
            TEST_REL,
            "POLICY_CHANGE_LEDGER.md",
            "ops/autonomy/POLICY_CHANGE_LEDGER.md",
        ]
        for rel in touched:
            self.assertNotIn(b"\r\n", (REPO_ROOT / rel).read_bytes(), f"CRLF found in {rel}")
        l_root = (REPO_ROOT / "POLICY_CHANGE_LEDGER.md").read_bytes()
        l_ops = (REPO_ROOT / "ops" / "autonomy" / "POLICY_CHANGE_LEDGER.md").read_bytes()
        self.assertEqual(l_root, l_ops)
        hdrs_107 = re.findall(r"^### `PCL-107`:", l_root.decode("utf-8"), flags=re.M)
        self.assertEqual(len(hdrs_107), 1)
        cfg = json.loads((REPO_ROOT / "config" / "paa_autonomy_config.json").read_text(encoding="utf-8"))
        ok, vio = PermissionGate(cfg).inspect_candidate_diff(touched, "")
        self.assertTrue(ok, f"PermissionGate rejected: {vio}")


if __name__ == "__main__":
    unittest.main()
