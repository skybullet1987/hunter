"""
PCL-146 Unit & Regression Tests:
  1. OPT-022: Fast external-redemption + collateral resync when PAA_ACCOUNTING_SAFEGUARD_HALT
     fires on CASH_LEDGER_MISMATCH surplus and/or CTF_SHARE_DISCREPANCY:*_vs_onchain=0.00
     for active settlement receivables (strictly fail-closed on deficits, partial shares, or
     unsettled non-receivable positions).
  2. OPT-021: BARBELL_DN_SMILE (`execute_delta_neutral_pair_signal`) respects active
     `_grad_tourn_buried_backoff`, steps +1 tick inside wide spreads to clear heavy L1 queue /
     ahead walls when pair edge holds, and aborts pre-post (`DN_SMILE_BURIED_WALL_PRECHECK`)
     when buried or blocked instead of churning 0.7s CLOB POST+DELETE loops.
  3. PCL-143 R0_WS_TOP30 Watchlist Integrity: `build_r0_ws_top30_watchlist_payload` deduplicates
     markets inside each NegRisk event (zero self-paired `l1_trigger_pairs`), and
     `BarbellShadowArena._export_fast_refresh_r0_ws_watchlist_preserving_full` preserves fresh
     full-cycle Top-30 slates across 45s fast-refresh ticks.
"""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402

import src.polymarket_research.polymarket_live_harvester as harv_mod  # noqa: E402
from scripts.barbell_shadow_arena import BarbellShadowArena  # noqa: E402
from src.directional_alpha.barbell_shadow_strategies import L2BookSnapshot  # noqa: E402
from src.polymarket_research.graduated_tournament_live_executor import (  # noqa: E402
    execute_delta_neutral_pair_signal,
)
from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester  # noqa: E402
from src.polymarket_research.r0_shadow_tournament_models import (  # noqa: E402
    build_r0_ws_top30_watchlist_payload,
)


def _bk_l2(tid: str, bids: list, asks: list, ts: float = 1_800_200_000.0) -> L2BookSnapshot:
    return L2BookSnapshot(token_id=tid, bids=bids, asks=asks, ts=ts)


class _DummyDnExecutor:
    def __init__(self) -> None:
        self.maker_posts: list = []

    def post_maker_entry_order(self, **kwargs):
        self.maker_posts.append(dict(kwargs))
        return {
            "success": True,
            "orderID": f"0xoid_{len(self.maker_posts)}",
            "price": float(kwargs["price"]),
            "shares": round(float(kwargs["notional_usd"]) / float(kwargs["price"]), 2),
        }


class _DummyDnHarvester:
    def __init__(self, ex: _DummyDnExecutor, nav: float = 150.0, rb_cfg: dict | None = None) -> None:
        self.executor = ex
        self.dry_run = False
        self.live_bankroll = nav
        self.reconciled_nav_usd = nav
        self.active_positions = {}
        self.closed_positions = []
        self.holistic_governance_cfg = {
            "riskless_boxes": {
                "enable_barbell_graduated_live": True,
                "barbell_graduated_tracks": ["DELTA_NEUTRAL_CRYPTO_SMILE_PAIR"],
                "graduated_wave1_allowed_barbell_tracks": ["DELTA_NEUTRAL_CRYPTO_SMILE_PAIR"],
                **(rb_cfg or {}),
            }
        }


class TestPCL146SafeguardDnBuriedAndWatchlist(unittest.TestCase):
    def _new_harvester(self, tmp_p: Path) -> PolymarketLiveHarvester:
        state_fp = tmp_p / "live_harvester_state.json"
        with (
            mock.patch.object(harv_mod, "DATA_DIR", tmp_p),
            mock.patch.object(harv_mod, "STATE_FILE", state_fp),
        ):
            h = PolymarketLiveHarvester(dry_run=True)
        h.state_file = state_fp
        h.dry_run = False
        h.accounting_safeguard_file = tmp_p / "ACCOUNTING_SAFEGUARD_ACTIVE.json"
        h._last_sg_fast_resync_mono = -999.0
        return h

    def test_01_opt022_external_redemption_safeguard_triggers_fast_resync_and_fails_closed(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            h = self._new_harvester(tmp_p)
            call_order: list = []

            def _fake_poll(force: bool = False, *, respect_item_backoff: bool = False) -> int:
                call_order.append(("poll", force, respect_item_backoff))
                return 1

            async def _fake_collat() -> None:
                call_order.append(("collat",))

            h.poll_onchain_redemptions = _fake_poll  # type: ignore[assignment]
            h._async_refresh_collateral = _fake_collat  # type: ignore[assignment]

            # Case A: Combined positive cash surplus + external CTF redemption (`onchain=0.00`)
            h.accounting_safeguard_file.write_text(
                json.dumps({
                    "anomalies": [
                        "CASH_LEDGER_MISMATCH:onchain=$121.81_vs_state=$119.54(diff=$2.27,grace=$0.00>$1.50)",
                        "CTF_SHARE_DISCREPANCY:GTRN_7703640_1796986527:ledger=2.27_vs_onchain=0.00",
                    ]
                }),
                encoding="utf-8",
            )

            async def _run_trigger() -> tuple[bool, bool]:
                ok = h._maybe_trigger_fast_safeguard_collateral_resync()
                pend_sync = bool(getattr(h, "_pending_collateral_refresh", False))
                await asyncio.sleep(0.05)
                return ok, pend_sync

            triggered_a, pend_sync_a = asyncio.run(_run_trigger())
            self.assertTrue(triggered_a)
            self.assertTrue(pend_sync_a)
            self.assertTrue(getattr(h, "_pending_redemption_poll", False))
            self.assertFalse(getattr(h, "_pending_collateral_refresh", False))
            self.assertEqual(call_order, [("poll", True, False), ("collat",)])

            # Case B: Pure CTF_SHARE_DISCREPANCY after collateral already synced, WHEN trade is a settlement receivable
            h._last_sg_fast_resync_mono = -999.0
            h.active_positions["GTRN_7703640_1796986527"] = {
                "trade_id": "GTRN_7703640_1796986527",
                "status": "AWAITING_ONCHAIN_SETTLEMENT",
                "exit_order_status": "AWAITING_REDEMPTION",
                "winning_shares_held": 2.27,
            }
            h.accounting_safeguard_file.write_text(
                json.dumps({"anomalies": ["CTF_SHARE_DISCREPANCY:GTRN_7703640_1796986527:ledger=2.27_vs_onchain=0.00"]}),
                encoding="utf-8",
            )
            call_order.clear()
            triggered_b, _ = asyncio.run(_run_trigger())
            self.assertTrue(triggered_b)
            self.assertEqual(call_order, [("poll", True, False), ("collat",)])

            # Case C1 (Fail-Closed): Unsettled open position (`FILLED`) losing shares without cash surplus -> MUST stay False
            h._last_sg_fast_resync_mono = -999.0
            h.active_positions["GTRN_OPEN"] = {"trade_id": "GTRN_OPEN", "status": "FILLED", "remaining_shares": 10.0}
            h.accounting_safeguard_file.write_text(
                json.dumps({"anomalies": ["CTF_SHARE_DISCREPANCY:GTRN_OPEN:ledger=10.00_vs_onchain=0.00"]}),
                encoding="utf-8",
            )
            self.assertFalse(h._maybe_trigger_fast_safeguard_collateral_resync())

            # Case C2 (Fail-Closed): Partial CTF mismatch (`onchain=1.00 > 0`) even with cash surplus -> MUST stay False
            h._last_sg_fast_resync_mono = -999.0
            h.accounting_safeguard_file.write_text(
                json.dumps({
                    "anomalies": [
                        "CASH_LEDGER_MISMATCH:onchain=$125.00_vs_state=$119.54(diff=$5.46>$1.50)",
                        "CTF_SHARE_DISCREPANCY:GTRN_7703640_1796986527:ledger=2.27_vs_onchain=1.00",
                    ]
                }),
                encoding="utf-8",
            )
            self.assertFalse(h._maybe_trigger_fast_safeguard_collateral_resync())

            # Case C3 (Fail-Closed): Cash deficit + CTF_SHARE_DISCREPANCY -> MUST stay False
            h._last_sg_fast_resync_mono = -999.0
            h.accounting_safeguard_file.write_text(
                json.dumps({
                    "anomalies": [
                        "CASH_LEDGER_MISMATCH:onchain=$110.00_vs_state=$119.54(diff=$9.54>$1.50)",
                        "CTF_SHARE_DISCREPANCY:GTRN_7703640_1796986527:ledger=2.27_vs_onchain=0.00",
                    ]
                }),
                encoding="utf-8",
            )
            self.assertFalse(h._maybe_trigger_fast_safeguard_collateral_resync())

    def test_02_opt021_dn_smile_respects_buried_backoff_and_prechecks_l1_wall_or_steps_in(self) -> None:
        now_f = 1_800_200_000.0
        sig = {
            "market_id": "7638291",
            "token_id": "tok_no_1",
            "side": "NO",
            "limit_px": 0.12,
            "hedge_ratio": 1.0,
            "suggested_notional_usd": 12.0,
            "legs": [
                {"market_id": "7638291", "token_id": "tok_no_1", "side": "NO", "limit_px": 0.12, "p_cons": 0.16, "delta": -0.3},
                {"market_id": "7638292", "token_id": "tok_yes_2", "side": "YES", "limit_px": 0.80, "p_cons": 0.84, "delta": 0.3},
            ],
        }

        def _make_norm_lookup(bk1: L2BookSnapshot, bk2: L2BookSnapshot):
            def _lookup(tok: str, _ov=None):
                return (bk1 if tok == "tok_no_1" else bk2), False
            return _lookup

        bk2 = _bk_l2("tok_yes_2", bids=[(0.78, 300.0)], asks=[(0.80, 300.0)], ts=now_f)

        # Case A: Active buried backoff using canonical Phase-1 `"price"` key blocks repost while <= price + tk1
        ex_a = _DummyDnExecutor()
        harv_a = _DummyDnHarvester(ex_a)
        harv_a._grad_tourn_buried_backoff = {"7638291:NO": {"until_ts": now_f + 180.0, "price": 0.12}}
        bk1_clean = _bk_l2("tok_no_1", bids=[(0.12, 100.0)], asks=[(0.16, 200.0)], ts=now_f)
        ok_a, _, act_a = execute_delta_neutral_pair_signal(
            harv_a, ex_a, sig=sig, quotes={}, positions={},
            v8_cfg=harv_a.holistic_governance_cfg["riskless_boxes"], nav_f=150.0,
            track_nav_pct=0.08, eng_cap_usd=60.0, eng_used=0.0,
            get_norm_book_fn=_make_norm_lookup(bk1_clean, bk2), now_f=now_f,
        )
        self.assertFalse(ok_a)
        self.assertEqual((act_a or {}).get("action"), "DN_SMILE_BURIED_BACKOFF")
        self.assertEqual(len(ex_a.maker_posts), 0)

        # Case A2: Price moves cleanly > buried `price + tk1` (0.14 > 0.12 + 0.01) -> backoff bypasses & posts
        bk1_cleared = _bk_l2("tok_no_1", bids=[(0.14, 100.0)], asks=[(0.16, 200.0)], ts=now_f)
        ok_a2, _, act_a2 = execute_delta_neutral_pair_signal(
            harv_a, ex_a, sig=sig, quotes={}, positions={},
            v8_cfg=harv_a.holistic_governance_cfg["riskless_boxes"], nav_f=150.0,
            track_nav_pct=0.08, eng_cap_usd=60.0, eng_used=0.0,
            get_norm_book_fn=_make_norm_lookup(bk1_cleared, bk2), now_f=now_f,
        )
        self.assertTrue(ok_a2, f"Expected price-move backoff bypass, got {act_a2}")
        self.assertEqual(len(ex_a.maker_posts), 1)

        # Case B: Massive L1 wall (> configured max join L1 USD) inside tight 1-tick spread aborts pre-post
        ex_b = _DummyDnExecutor()
        harv_b = _DummyDnHarvester(ex_b, rb_cfg={"graduated_max_join_l1_queue_usd": 100.0})
        bk1_tight_wall = _bk_l2("tok_no_1", bids=[(0.12, 1400.0)], asks=[(0.13, 300.0)], ts=now_f)
        ok_b, _, act_b = execute_delta_neutral_pair_signal(
            harv_b, ex_b, sig=sig, quotes={}, positions={},
            v8_cfg=harv_b.holistic_governance_cfg["riskless_boxes"], nav_f=150.0,
            track_nav_pct=0.08, eng_cap_usd=60.0, eng_used=0.0,
            get_norm_book_fn=_make_norm_lookup(bk1_tight_wall, bk2), now_f=now_f,
        )
        self.assertFalse(ok_b)
        self.assertEqual((act_b or {}).get("action"), "DN_SMILE_BURIED_WALL_PRECHECK")
        self.assertEqual(len(ex_b.maker_posts), 0)

        # Case C: Massive L1 wall at 0.12 inside wide spread (`0.12 / 0.15`) steps +1 tick to 0.13 (`#1` queue priority)
        ex_c = _DummyDnExecutor()
        harv_c = _DummyDnHarvester(ex_c, rb_cfg={"graduated_max_join_l1_queue_usd": 100.0})
        bk1_wide_wall = _bk_l2("tok_no_1", bids=[(0.12, 1400.0)], asks=[(0.15, 300.0)], ts=now_f)
        ok_c, _, act_c = execute_delta_neutral_pair_signal(
            harv_c, ex_c, sig=sig, quotes={}, positions={},
            v8_cfg=harv_c.holistic_governance_cfg["riskless_boxes"], nav_f=150.0,
            track_nav_pct=0.08, eng_cap_usd=60.0, eng_used=0.0,
            get_norm_book_fn=_make_norm_lookup(bk1_wide_wall, bk2), now_f=now_f,
        )
        self.assertTrue(ok_c, f"Expected +1 tick step-in post, got {act_c}")
        self.assertEqual(len(ex_c.maker_posts), 1)
        self.assertAlmostEqual(float(ex_c.maker_posts[0]["price"]), 0.13, places=4)

    def test_03_pcl143_watchlist_dedupes_markets_and_fast_refresh_preserves_full_top30(self) -> None:
        now_ts = 1_800_200_000.0
        nrm_id = "0x" + "a" * 62 + "00"
        m1 = {
            "id": "7611448",
            "conditionId": "0x" + "1" * 64,
            "question": "Will outcome A happen?",
            "outcomes": '["Yes","No"]',
            "clobTokenIds": '["1001","1002"]',
            "negRisk": True,
            "negRiskMarketID": nrm_id,
            "questionID": "0x" + "a" * 62 + "00",
            "endDate": "2027-02-01T00:00:00Z",
            "feesEnabled": False,
            "volumeNum": 5000.0,
        }
        m2 = {
            "id": "7611452",
            "conditionId": "0x" + "2" * 64,
            "question": "Will outcome B happen?",
            "outcomes": '["Yes","No"]',
            "clobTokenIds": '["2001","2002"]',
            "negRisk": True,
            "negRiskMarketID": nrm_id,
            "questionID": "0x" + "a" * 62 + "01",
            "endDate": "2027-02-01T00:00:00Z",
            "feesEnabled": False,
            "volumeNum": 5000.0,
        }
        m3 = {
            "id": "7611453",
            "conditionId": "0x" + "3" * 64,
            "question": "Will outcome C happen?",
            "outcomes": '["Yes","No"]',
            "clobTokenIds": '["3001","3002"]',
            "negRisk": True,
            "negRiskMarketID": nrm_id,
            "questionID": "0x" + "a" * 62 + "02",
            "endDate": "2027-02-01T00:00:00Z",
            "feesEnabled": False,
            "volumeNum": 5000.0,
        }
        dup_ev_2 = {
            "id": "1512239",
            "title": "Duplicate fast pool 2-market event (must NOT qualify as >=3-market NegRisk)",
            "negRisk": True,
            "negRiskMarketID": nrm_id,
            "endDate": "2027-02-01T00:00:00Z",
            "markets": [dict(m1), dict(m1), dict(m2), dict(m2)],
        }
        dup_ev_3 = {
            "id": "1512240",
            "title": "Duplicate 3-market NegRisk event (must dedupe to 3 distinct markets, 0 self-pairs)",
            "negRisk": True,
            "negRiskMarketID": nrm_id,
            "endDate": "2027-02-01T00:00:00Z",
            "markets": [dict(m1), dict(m1), dict(m2), dict(m2), dict(m3)],
        }
        books = {
            "1001": _bk_l2("1001", bids=[(0.48, 200.0)], asks=[(0.50, 200.0)], ts=now_ts),
            "1002": _bk_l2("1002", bids=[(0.50, 200.0)], asks=[(0.52, 200.0)], ts=now_ts),
            "2001": _bk_l2("2001", bids=[(0.49, 200.0)], asks=[(0.51, 200.0)], ts=now_ts),
            "2002": _bk_l2("2002", bids=[(0.49, 200.0)], asks=[(0.51, 200.0)], ts=now_ts),
            "3001": _bk_l2("3001", bids=[(0.49, 200.0)], asks=[(0.51, 200.0)], ts=now_ts),
            "3002": _bk_l2("3002", bids=[(0.49, 200.0)], asks=[(0.51, 200.0)], ts=now_ts),
        }
        wl_dup = build_r0_ws_top30_watchlist_payload(
            nr_events=[dup_ev_2, dup_ev_3], r44_markets=[], books=books, rewards_by_mid={}, now_ts=now_ts, nav_usd=145.0
        )
        # 2-market event with duplicated rows must NOT masquerade as a 4-leg NegRisk event
        dup_sids = {sl["slate_id"] for sl in wl_dup["slates"]}
        self.assertNotIn("NR:1512239", dup_sids)
        self.assertIn("NR:1512240", dup_sids)
        for sl in wl_dup["slates"]:
            for pr in sl.get("l1_trigger_pairs") or []:
                self.assertNotEqual(str(pr[0]), str(pr[1]), f"Self-pair leaked in watchlist: {pr}")
            mk_ids = [str(m.get("id") or m.get("market_id")) for m in (sl.get("event") or {}).get("markets") or []]
            self.assertEqual(len(mk_ids), len(set(mk_ids)))

        # Verify fast refresh merges fresh fast slates without truncating fresh full-cycle Top-30 watchlist
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            arena_dir = root / "barbell_shadow_arena"
            pm_dir = root / "polymarket"
            arena_dir.mkdir(parents=True, exist_ok=True)
            pm_dir.mkdir(parents=True, exist_ok=True)
            wl_path = pm_dir / "r0_ws_top30_watchlist.json"
            arena = BarbellShadowArena(out_dir=arena_dir, nav_usd=145.0, paused_tracks=())
            arena.r0_ws_watchlist_path = wl_path
            # Equal/larger full_slates test + separate 1-slate test where prev_has_unseen merges disjoint IDs
            full_slates_1 = [
                {"slate_id": "R044:DISJOINT_1", "kind": "R0_44_PAIR", "tokens": ["d_0", "d_1"], "l1_trigger_pairs": [["d_0", "d_1", "ANCHOR_BB_PLUS_HEDGE_BA", 0.996]]},
            ] + [
                {"slate_id": "NR:CORRUPT_SELF", "kind": "NEGRISK_39_42", "tokens": ["bad_tok"], "l1_trigger_pairs": [["bad_tok", "bad_tok", "MIN_2NO", 0.996]]}
            ]
            wl_path.write_text(json.dumps({
                "schema_version": "r0_ws_top30_watchlist_v1",
                "updated_ts": now_ts - 45.0,
                "r0_44_slate_count": 1,
                "negrisk_slate_count": 1,
                "total_slate_count": 2,
                "token_count": 3,
                "tokens": ["bad_tok", "d_0", "d_1"],
                "slates": full_slates_1,
                "seed_books": {},
            }), encoding="utf-8")
            merged_eq = arena._export_fast_refresh_r0_ws_watchlist_preserving_full(
                nr_events=[dup_ev_3], r44_markets=(), books=books, rewards_by_mid={}, now_ts=now_ts
            )
            self.assertIsInstance(merged_eq, dict)
            sids_eq = {s["slate_id"] for s in json.loads(wl_path.read_text(encoding="utf-8"))["slates"]}
            self.assertEqual(sids_eq, {"NR:1512240", "R044:DISJOINT_1"})

            full_slates = [
                {"slate_id": f"NR:FULL_{i}", "kind": "NEGRISK_39_42", "tokens": [f"f_{i}_0", f"f_{i}_1"], "l1_trigger_pairs": [[f"f_{i}_0", f"f_{i}_1", "MIN_2NO", 0.996]]}
                for i in range(6)
            ] + [
                {"slate_id": "NR:CORRUPT_SELF", "kind": "NEGRISK_39_42", "tokens": ["bad_tok"], "l1_trigger_pairs": [["bad_tok", "bad_tok", "MIN_2NO", 0.996]]}
            ]
            wl_path.write_text(json.dumps({
                "schema_version": "r0_ws_top30_watchlist_v1",
                "updated_ts": now_ts - 15.0,
                "r0_44_slate_count": 0,
                "negrisk_slate_count": 7,
                "total_slate_count": 7,
                "token_count": 13,
                "tokens": sorted({t for s in full_slates for t in s["tokens"]}),
                "slates": full_slates,
                "seed_books": {"f_0_0": {"bids": [{"price": "0.50", "size": "100"}], "asks": []}},
            }), encoding="utf-8")

            merged = arena._export_fast_refresh_r0_ws_watchlist_preserving_full(
                nr_events=[dup_ev_3], r44_markets=(), books=books, rewards_by_mid={}, now_ts=now_ts + 30.0
            )
            self.assertIsInstance(merged, dict)
            on_disk = json.loads(wl_path.read_text(encoding="utf-8"))
            sids = {s["slate_id"] for s in on_disk["slates"]}
            self.assertIn("NR:1512240", sids)
            for i in range(6):
                self.assertIn(f"NR:FULL_{i}", sids)
            self.assertNotIn("NR:CORRUPT_SELF", sids)
            self.assertEqual(on_disk["total_slate_count"], 7)


if __name__ == "__main__":
    unittest.main()
