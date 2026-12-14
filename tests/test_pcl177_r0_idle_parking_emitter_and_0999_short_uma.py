from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Dict, List
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402, F401

from src.paa_os.accountant import PAAAccountant  # noqa: E402
from src.paa_os.permissions import PermissionGate  # noqa: E402
from src.polymarket_research.alpha_124_shadow_daemon import (  # noqa: E402
    Alpha124ShadowDaemon,
    extract_best_bid,
)
from src.polymarket_research.holistic_strategy_governance import (  # noqa: E402
    GLOBAL_GOVERNANCE_MANAGER,
)
from src.polymarket_research.riskless_protocol_v2_expansion import (  # noqa: E402
    compute_ws_precheck_effective_max_bid_px,
    emit_single_leg_maker_lock_cand_impl,
    eval_sll_fresh_book_and_peg,
    eval_sll_live_book_poll,
    preempt_idle_cash_parking_for_bucket2_sync,
    resolve_sll_effective_max_bid_px,
)
from tests.test_pcl174_harvester_r0_leaks_and_idle_parking import (  # noqa: E402
    _DummyExecutor,
    _make_harvester_stub,
)

TOK_WIN = "91" * 20
TOK_LOSE = "92" * 20
COND_7803875 = "0x" + "78" * 32
COND_RW = "0x" + "79" * 32


class _LiveLikeDaemonStub:
    """Mimics live `--riskless-bridge-only` Alpha124ShadowDaemon (`single_scan=False`, no `fetch_json` override)."""

    def __init__(self, *, idle_pct: float = 0.0, free_usd: float = 0.0, nav_usd: float = 120.68) -> None:
        self.single_scan = False
        self.riskless_bridge_only = True
        self._last_d1_live_emit_ts: Dict[str, float] = {}
        self._token_tick_sizes: Dict[str, float] = {}
        self._authoritative_tick_sizes: Dict[str, float] = {}
        if idle_pct > 0.0 or free_usd > 0.0:
            self._live_idle_cash_pct = float(idle_pct)
            self._live_free_cash_usd = float(free_usd)
            self._live_reconciled_nav_usd = float(nav_usd)

    def _get_fresh_ws_book(self, token_id: str, now_ts: float, max_age: float = 2.5) -> None:
        return None

    def _best_ask_sz(self, bk: Mapping[str, Any]) -> tuple[float, float]:
        asks = [
            (float(a["price"]), float(a.get("size", 0.0) or 0.0))
            for a in (bk.get("asks") or [])
            if isinstance(a, Mapping) and float(a.get("size", 0.0) or 0.0) > 0.0
        ]
        return min(asks, key=lambda x: x[0]) if asks else (1.0, 0.0)


class TestPCL177R0IdleParkingEmitterAnd0999ShortUma(unittest.TestCase):
    def test_01_poll_live_control_plane_hydrates_idle_cash_and_fails_closed(self) -> None:
        now_ts = 1_797_278_000.0
        with tempfile.TemporaryDirectory() as tmp_d:
            tmp_p = Path(tmp_d)
            cp_p = tmp_p / "execution_control_plane_status.json"
            cp_doc = {
                "live_bankroll_usd": 98.948974,
                "reserved_buy_cash_by_engine": {
                    "R0_PURE": 3.50,
                    "GRADUATED_TOURNAMENT": 0.0,
                },
                "nav_scaling_envelope": {"reconciled_nav_usd": 120.68},
                "total_account_equity_usd": 129.033974,
                "d1_probation_breaker_tripped": False,
                "risk_halt": False,
                "global_halt": False,
                "updated_ts": now_ts,
            }
            cp_p.write_text(json.dumps(cp_doc), encoding="utf-8")

            daemon = object.__new__(Alpha124ShadowDaemon)
            daemon.single_scan = False
            daemon.live_account_equity_usd = 100.0

            with mock.patch("src.polymarket_research.alpha_124_shadow_daemon.LIVE_POLYMARKET_DIR", tmp_p):
                daemon._poll_live_control_plane_status(now_ts, force=True)
                self.assertAlmostEqual(daemon.__dict__["_live_free_cash_usd"], 95.448974, places=4)
                self.assertAlmostEqual(daemon.__dict__["_live_reconciled_nav_usd"], 120.68, places=2)
                self.assertAlmostEqual(daemon.__dict__["_live_idle_cash_pct"], 95.448974 / 120.68, places=4)
                self.assertGreaterEqual(daemon.__dict__["_live_idle_cash_pct"], 0.50)

                # Fail closed on risk_halt=True
                cp_doc_halt = {**cp_doc, "risk_halt": True}
                cp_p.write_text(json.dumps(cp_doc_halt), encoding="utf-8")
                # Bump mtime so signature changes
                import os as _os

                _os.utime(cp_p, (now_ts + 5.0, now_ts + 5.0))
                daemon._poll_live_control_plane_status(now_ts + 35.0, force=True)
                self.assertEqual(daemon.__dict__["_live_idle_cash_pct"], 0.0)
                self.assertEqual(daemon.__dict__["_live_free_cash_usd"], 0.0)

                # Restore healthy, then verify stale (>600s) fails closed to 0.0 (even when st_mtime is unchanged!)
                cp_p.write_text(json.dumps(cp_doc), encoding="utf-8")
                _os.utime(cp_p, (now_ts + 10.0, now_ts + 10.0))
                daemon._poll_live_control_plane_status(now_ts + 40.0, force=True)
                self.assertGreater(daemon.__dict__["_live_idle_cash_pct"], 0.75)

                # Unchanged mtime, now_ts advances past updated_ts + 600s -> fails closed via _live_cp_updated_ts
                _os.utime(cp_p, (now_ts + 650.0, now_ts + 650.0))
                cp_p.write_text(json.dumps({**cp_doc, "updated_ts": now_ts - 1200.0}), encoding="utf-8")
                _os.utime(cp_p, (now_ts + 45.0, now_ts + 45.0))
                daemon._poll_live_control_plane_status(now_ts + 50.0, force=True)
                self.assertEqual(daemon.__dict__["_live_idle_cash_pct"], 0.0)
                self.assertEqual(daemon.__dict__["_live_free_cash_usd"], 0.0)

                # Bankroll > NAV clamps _live_idle_cash_pct to <= 1.0 (never > 1.0)
                cp_p.write_text(
                    json.dumps({**cp_doc, "live_bankroll_usd": 180.0, "updated_ts": now_ts + 55.0}),
                    encoding="utf-8",
                )
                _os.utime(cp_p, (now_ts + 55.0, now_ts + 55.0))
                daemon._poll_live_control_plane_status(now_ts + 55.0, force=True)
                self.assertEqual(daemon.__dict__["_live_idle_cash_pct"], 1.0)

                # Corrupt JSON, non-dict JSON, and non-empty global_halt_reasons all fail closed to 0.0
                cp_p.write_text("{corrupt truncated json", encoding="utf-8")
                _os.utime(cp_p, (now_ts + 60.0, now_ts + 60.0))
                daemon._poll_live_control_plane_status(now_ts + 60.0, force=True)
                self.assertEqual(daemon.__dict__["_live_idle_cash_pct"], 0.0)
                self.assertEqual(daemon.__dict__["_live_free_cash_usd"], 0.0)

                cp_p.write_text("[]", encoding="utf-8")
                _os.utime(cp_p, (now_ts + 65.0, now_ts + 65.0))
                daemon._poll_live_control_plane_status(now_ts + 65.0, force=True)
                self.assertEqual(daemon.__dict__["_live_idle_cash_pct"], 0.0)

                cp_p.write_text(
                    json.dumps({**cp_doc, "global_halt_reasons": ["ACCOUNTANT_DRIFT"], "updated_ts": now_ts + 70.0}),
                    encoding="utf-8",
                )
                _os.utime(cp_p, (now_ts + 70.0, now_ts + 70.0))
                daemon._poll_live_control_plane_status(now_ts + 70.0, force=True)
                self.assertEqual(daemon.__dict__["_live_idle_cash_pct"], 0.0)

    def test_02_pcl174_emitter_plumbing_unlocks_1500_2000_queue_at_0998_when_idle_ge_50pct(self) -> None:
        now_ts = time.time()
        with tempfile.TemporaryDirectory() as tmp_d:
            tmp_p = Path(tmp_d)
            cand_p = tmp_p / "d1_live_box_candidates.jsonl"
            state_p = tmp_p / "alpha124_shadow_state.json"
            rw_p = tmp_p / "clob_rewards_market_index.json"
            rw_p.write_text(
                json.dumps(
                    {
                        "schema": "dominus_clob_rewards_index_v1",
                        "by_market_id": {
                            "990002": {
                                "market_id": "990002",
                                "condition_id": COND_RW,
                                "rewardsDailyRate": 30.0,
                                "daily_pool_usd": 30.0,
                                "rewards_min_size": 5.0,
                            }
                        },
                        "by_condition_id": {},
                    }
                ),
                encoding="utf-8",
            )
            bk_900_0998 = {
                "bids": [{"price": "0.998", "size": "901.8"}],  # ~$900 L1 > $350 base cap, <= $1,500 parking cap
                "asks": [],
                "minimum_tick_size": "0.001",
                "_s2_meta": {
                    "umaResolutionStatus": "proposed",
                    "uma_proposed_verified": True,
                    "deterministic_clinch_verified": True,
                    "dispute_risk": False,
                    "volume24hr": 600.0,
                    "total_volume_usd": 1200.0,
                },
            }
            bk_opp = {"bids": [{"price": "0.001", "size": "50"}], "asks": [{"price": "0.002", "size": "50"}]}

            # 1. Low idle cash (20% < 50%) -> fails closed at base queue cap (< $900)
            d_low = _LiveLikeDaemonStub(idle_pct=0.20, free_usd=24.0, nav_usd=120.0)
            emitted_low: List[Dict[str, Any]] = []
            with mock.patch(
                "src.polymarket_research.riskless_protocol_v2_expansion._write_and_notify_live_cand",
                side_effect=lambda _d, c, *_a: emitted_low.append(c) or True,
            ):
                ok_low = emit_single_leg_maker_lock_cand_impl(
                    d_low,
                    sleeve_source="BOND1_UMA_RESOLUTION_CARRY",
                    asset="SPORTS",
                    dedupe_key="BOND1_MKR_990001",
                    pair_dedupe_key="BOND1_990001",
                    token_id=TOK_WIN,
                    opp_token_id=TOK_LOSE,
                    market_id="990001",
                    condition_id=COND_7803875,
                    side_label="YES",
                    display_label="SPORTS YES",
                    bk_win=bk_900_0998,
                    bk_opp=bk_opp,
                    neg_risk=False,
                    close_ts=now_ts + 5400.0,  # 90m (> 60m, <= 24h)
                    now_ts=now_ts,
                    min_resting_bid=0.940,
                    max_resting_bid=0.998,
                    min_maker_edge=0.002,
                    max_opp_bid=0.008,
                    hold_to_maturity=True,
                    p_model=1.0,
                    target_bid_px=None,
                    maker_rebate_ps=0.0,
                    extract_best_bid_fn=extract_best_bid,
                    cand_file=cand_p,
                    default_cand_path=cand_p,
                    state_file=state_p,
                    default_state_path=state_p,
                )
            sll_low = [c for c in emitted_low if c.get("box_type") == "SINGLE_LEG_MAKER_LOCK"]
            self.assertFalse(ok_low)
            self.assertEqual(len(sll_low), 0)

            # 2. High idle cash (82% >= 50%) -> emits $0.998 behind $900 queue and stamps _idle_cash_parking=True!
            d_high = _LiveLikeDaemonStub(idle_pct=0.82, free_usd=98.95, nav_usd=120.68)
            d_high._v8_clob_rewards_index_path = rw_p
            emitted_high: List[Dict[str, Any]] = []
            with mock.patch(
                "src.polymarket_research.riskless_protocol_v2_expansion._write_and_notify_live_cand",
                side_effect=lambda _d, c, *_a: emitted_high.append(c) or True,
            ):
                ok_high = emit_single_leg_maker_lock_cand_impl(
                    d_high,
                    sleeve_source="BOND1_UMA_RESOLUTION_CARRY",
                    asset="SPORTS",
                    dedupe_key="BOND1_MKR_990001",
                    pair_dedupe_key="BOND1_990001",
                    token_id=TOK_WIN,
                    opp_token_id=TOK_LOSE,
                    market_id="990001",
                    condition_id=COND_7803875,
                    side_label="YES",
                    display_label="SPORTS YES",
                    bk_win=bk_900_0998,
                    bk_opp=bk_opp,
                    neg_risk=False,
                    close_ts=now_ts + 5400.0,
                    now_ts=now_ts,
                    min_resting_bid=0.940,
                    max_resting_bid=0.998,
                    min_maker_edge=0.002,
                    max_opp_bid=0.008,
                    hold_to_maturity=True,
                    p_model=1.0,
                    target_bid_px=None,
                    maker_rebate_ps=0.0,
                    extract_best_bid_fn=extract_best_bid,
                    cand_file=cand_p,
                    default_cand_path=cand_p,
                    state_file=state_p,
                    default_state_path=state_p,
                )
            sll_high = [c for c in emitted_high if c.get("box_type") == "SINGLE_LEG_MAKER_LOCK"]
            self.assertTrue(ok_high)
            self.assertEqual(len(sll_high), 1)
            self.assertAlmostEqual(sll_high[0]["anchor_bid_px"], 0.998, places=4)
            self.assertIs(sll_high[0].get("_idle_cash_parking"), True)

            # Blocker #1 regression: >60m (90m) $0.998 _idle_cash_parking candidate MUST stay at $0.998
            # inside live-harvester eval_sll_fresh_book_and_peg & eval_sll_live_book_poll (NEVER auto-upgrade to $0.999!)
            ex_90m = _DummyExecutor(
                books={TOK_WIN: bk_900_0998, TOK_LOSE: bk_opp},
                cancel_ok=True,
                collat=98.95,
            )
            hv_90m = _make_harvester_stub(collat=98.95, nav=120.68, dry_run=False, executor=ex_90m)
            cand_90m = dict(sll_high[0])
            veto_90m, _, peg_px_90m, peg_sh_90m, _ = eval_sll_fresh_book_and_peg(
                bk_900_0998,
                bk_opp,
                cand_90m,
                cand_90m["anchor_bid_px"],
                0.940,
                0.998,
                0.008,
                12.0,
                0.001,
                True,
                True,
                False,
                False,
                0,
                350.0,
                harvester=hv_90m,
                now_ts=now_ts,
            )
            self.assertIsNone(veto_90m)
            self.assertAlmostEqual(peg_px_90m, 0.998, places=4)
            self.assertGreaterEqual(peg_sh_90m, 10)

            # 3. $1,750 queue @ $0.998: rejected without rewards (> $1,500), admitted with rewards (<= $2,000)
            bk_1750 = {**bk_900_0998, "bids": [{"price": "0.998", "size": "1755.0"}]}
            emitted_rw: List[Dict[str, Any]] = []
            with mock.patch(
                "src.polymarket_research.riskless_protocol_v2_expansion._write_and_notify_live_cand",
                side_effect=lambda _d, c, *_a: emitted_rw.append(c) or True,
            ):
                ok_norw_1750 = emit_single_leg_maker_lock_cand_impl(
                    d_high,
                    sleeve_source="BOND1_UMA_RESOLUTION_CARRY",
                    asset="SPORTS",
                    dedupe_key="BOND1_MKR_990003",
                    pair_dedupe_key="BOND1_990003",
                    token_id=TOK_WIN,
                    opp_token_id=TOK_LOSE,
                    market_id="990003",
                    condition_id=COND_7803875,
                    side_label="YES",
                    display_label="SPORTS YES",
                    bk_win=bk_1750,
                    bk_opp=bk_opp,
                    neg_risk=False,
                    close_ts=now_ts + 5400.0,
                    now_ts=now_ts,
                    min_resting_bid=0.940,
                    max_resting_bid=0.998,
                    min_maker_edge=0.002,
                    max_opp_bid=0.008,
                    hold_to_maturity=True,
                    p_model=1.0,
                    target_bid_px=None,
                    maker_rebate_ps=0.0,
                    extract_best_bid_fn=extract_best_bid,
                    cand_file=cand_p,
                    default_cand_path=cand_p,
                    state_file=state_p,
                    default_state_path=state_p,
                )
                ok_rw_1750 = emit_single_leg_maker_lock_cand_impl(
                    d_high,
                    sleeve_source="BOND1_UMA_RESOLUTION_CARRY",
                    asset="SPORTS",
                    dedupe_key="BOND1_MKR_990002",
                    pair_dedupe_key="BOND1_990002",
                    token_id=TOK_WIN,
                    opp_token_id=TOK_LOSE,
                    market_id="990002",
                    condition_id=COND_RW,
                    side_label="YES",
                    display_label="SPORTS RW YES",
                    bk_win=bk_1750,
                    bk_opp=bk_opp,
                    neg_risk=False,
                    close_ts=now_ts + 5400.0,
                    now_ts=now_ts,
                    min_resting_bid=0.940,
                    max_resting_bid=0.998,
                    min_maker_edge=0.002,
                    max_opp_bid=0.008,
                    hold_to_maturity=True,
                    p_model=1.0,
                    target_bid_px=None,
                    maker_rebate_ps=0.0,
                    extract_best_bid_fn=extract_best_bid,
                    cand_file=cand_p,
                    default_cand_path=cand_p,
                    state_file=state_p,
                    default_state_path=state_p,
                )
            sll_rw = [c for c in emitted_rw if c.get("box_type") == "SINGLE_LEG_MAKER_LOCK"]
            self.assertFalse(ok_norw_1750)
            self.assertTrue(ok_rw_1750)
            self.assertEqual(len(sll_rw), 1)
            self.assertIs(sll_rw[0].get("_idle_cash_parking_rewards_priority"), True)

    def test_03_short_60m_0999_parking_emits_pegs_holds_and_preempts_cleanly(self) -> None:
        """End-to-end reproduction of live UMA market 7803875 (rem=706s <= 60m, $161 @ $0.999 <= $500, fee=0.05)."""
        now_ts = time.time()
        with tempfile.TemporaryDirectory() as tmp_d:
            tmp_p = Path(tmp_d)
            cand_p = tmp_p / "d1_live_box_candidates.jsonl"
            state_p = tmp_p / "alpha124_shadow_state.json"

            bk_7803875_win = {
                "bids": [{"price": "0.999", "size": "161.09"}, {"price": "0.994", "size": "103.79"}],
                "asks": [],
                "minimum_tick_size": "0.001",
                "_s2_meta": {
                    "umaResolutionStatus": "proposed",
                    "uma_proposed_verified": True,
                    "deterministic_clinch_verified": True,
                    "dual_book_consensus_confirmed": True,
                    "dispute_risk": False,
                    "leg_a_fee_rate": 0.05,
                    "leg_a_fee_exponent": 1.0,
                    "volume24hr": 46.02,
                    "total_volume_usd": 46.02,
                    "rem_challenge_sec": 706.0,
                },
            }
            bk_7803875_lose = {
                "bids": [],
                "asks": [{"price": "0.001", "size": "161.09"}],
                "minimum_tick_size": "0.001",
            }
            d_live = _LiveLikeDaemonStub(idle_pct=0.82, free_usd=98.95, nav_usd=120.68)
            emitted: List[Dict[str, Any]] = []
            with mock.patch(
                "src.polymarket_research.riskless_protocol_v2_expansion._write_and_notify_live_cand",
                side_effect=lambda _d, c, *_a: emitted.append(c) or True,
            ):
                ok_emit = emit_single_leg_maker_lock_cand_impl(
                    d_live,
                    sleeve_source="BOND1_UMA_RESOLUTION_CARRY",
                    asset="SPORTS_SPREADS",
                    dedupe_key="BOND1_MKR_7803875",
                    pair_dedupe_key="BOND1_7803875",
                    token_id=TOK_WIN,
                    opp_token_id=TOK_LOSE,
                    market_id="7803875",
                    condition_id=COND_7803875,
                    side_label="NO",
                    display_label="SPORTS_SPREADS Queens -4.5",
                    bk_win=bk_7803875_win,
                    bk_opp=bk_7803875_lose,
                    neg_risk=False,
                    close_ts=now_ts + 706.0,
                    now_ts=now_ts,
                    min_resting_bid=0.940,
                    max_resting_bid=0.999,
                    min_maker_edge=0.001,
                    max_opp_bid=0.008,
                    hold_to_maturity=True,
                    p_model=1.0,
                    target_bid_px=None,
                    maker_rebate_ps=0.0,
                    extract_best_bid_fn=extract_best_bid,
                    cand_file=cand_p,
                    default_cand_path=cand_p,
                    state_file=state_p,
                    default_state_path=state_p,
                )
            sll_emitted = [c for c in emitted if c.get("box_type") == "SINGLE_LEG_MAKER_LOCK"]
            self.assertTrue(ok_emit)
            self.assertEqual(len(sll_emitted), 1)
            cand = dict(sll_emitted[0])
            self.assertAlmostEqual(cand["anchor_bid_px"], 0.999, places=4)
            self.assertAlmostEqual(cand["max_box_cost_net"], 0.999, places=4)
            self.assertAlmostEqual(cand["leg_a_tick_size"], 0.001, places=4)
            self.assertIs(cand.get("_idle_cash_parking"), True)

            # Verify live-harvester side resolves max_rb=0.999 (even with fee_rate=0.05 on sports book!), pegs 0.999, and polls OK
            rb_gov = dict(GLOBAL_GOVERNANCE_MANAGER.snapshot.get("riskless_boxes") or {})
            ex = _DummyExecutor(
                books={TOK_WIN: bk_7803875_win, TOK_LOSE: bk_7803875_lose},
                cancel_ok=True,
                collat=98.95,
            )
            hv = _make_harvester_stub(collat=98.95, nav=120.68, dry_run=False, executor=ex)
            eff_max = resolve_sll_effective_max_bid_px(
                cand,
                rb_gov,
                sleeve_source="BOND1_UMA_RESOLUTION_CARRY",
                rem_tte_sec=706.0,
                collat_usd=98.95,
                fee_rate=0.05,
                for_taker_sweep=False,
                executor=ex,
                harvester=hv,
            )
            self.assertAlmostEqual(eff_max, 0.999, places=4)
            self.assertAlmostEqual(
                compute_ws_precheck_effective_max_bid_px(
                    {**cand, "expiry_ts": now_ts + 3500.0, "rem_sec": 3500.0},
                    "BOND1_UMA_RESOLUTION_CARRY",
                    rb_gov,
                    now_ts,
                    harvester=hv,
                ),
                0.999,
                places=4,
            )
            self.assertAlmostEqual(
                compute_ws_precheck_effective_max_bid_px(
                    {
                        **cand,
                        "expiry_ts": now_ts + 28800.0,
                        "rem_sec": 28800.0,
                        "rem_challenge_sec": 28800.0,
                        "max_box_cost_net": 0.998,
                    },
                    "BOND1_UMA_RESOLUTION_CARRY",
                    rb_gov,
                    now_ts,
                    harvester=hv,
                ),
                0.998,
                places=4,
            )

            veto, _, peg_px, peg_sh, peg_tk = eval_sll_fresh_book_and_peg(
                bk_7803875_win,
                bk_7803875_lose,
                cand,
                cand["anchor_bid_px"],
                0.940,
                eff_max,
                0.008,
                12.0,
                0.001,
                True,
                True,
                False,
                False,
                0,
                350.0,
                harvester=hv,
                now_ts=now_ts,
            )
            self.assertIsNone(veto, f"Unexpected peg veto: {veto}")
            self.assertAlmostEqual(peg_px, 0.999, places=4)
            self.assertEqual(peg_sh, 12)
            self.assertAlmostEqual(peg_tk, 0.001, places=4)

            # Live book poll holds cleanly ("OK") on zero-ask $0.999 book without 20s dead-book eviction
            cand["_posted_mono"] = time.monotonic() - 35.0
            cand["_posted_notional_usd"] = round(peg_sh * peg_px, 4)
            poll_act, _, _, poll_rsn = eval_sll_live_book_poll(
                bk_7803875_lose,
                bk_7803875_win,
                cand,
                0.999,
                0.940,
                0.999,
                0.008,
                0.001,
                True,
                False,
                0,
                1500.0,
                45.0,
                now_ts + 706.0,
                None,
                collat_usd=98.95,
                executor=ex,
            )
            self.assertEqual(poll_act, "OK", f"Expected OK hold at $0.999, got {poll_act}:{poll_rsn}")

            # Verify 0s birth-grace Bucket-2 preemption + PAAAccountant $0.00 discrepancy on race partial fill
            hv._maker_anchor_preempt_events["BOND1_MKR_7803875"] = threading.Event()
            hv.pending_entry_intents["MKR_7803875_INTENT"] = {
                "trade_id": "MKR_7803875_INTENT",
                "inflight_key": "BOND1_MKR_7803875",
                "entry_order_id": "OID_7803875",
                "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                "market_id": "7803875",
                "condition_id": COND_7803875,
                "token_id": TOK_WIN,
                "anchor_bid_px": 0.999,
                "notional_usd": 11.988,
                "live_maker_anchor_inflight": True,
                "_idle_cash_parking": True,
                "ts": now_ts - 0.5,
                "expiry_ts": now_ts + 706.0,
            }
            ex._fill_summaries["OID_7803875"] = {"matched": 5.0, "avg_price": 0.999, "cash": 4.995}
            ev_res = preempt_idle_cash_parking_for_bucket2_sync(hv, min_bucket2_free_cash_usd=96.0, now_ts=now_ts)
            self.assertEqual(ev_res["evicted"], ["BOND1_MKR_7803875"])
            self.assertIn("MKR_7803875_INTENT", hv.active_positions)
            self.assertAlmostEqual(hv.live_bankroll, 98.95 - 4.995, places=4)

            acc = PAAAccountant(None, None, data_dir=tmp_p)  # type: ignore[arg-type]
            ok_acc, drift_u, errs_acc = acc.verify_accounting_integrity(
                ledger={
                    "free_cash_pusd": round(hv.live_bankroll, 6),
                    "open_positions": [
                        {
                            "trade_id": "MKR_7803875_INTENT",
                            "token_id": TOK_WIN,
                            "shares_ledger": 5.0,
                            "shares_onchain": 5.0,
                            "best_bid": 0.999,
                            "status": "POSITION_CONFIRMED",
                        }
                    ],
                },
                state_override={
                    "live_bankroll": hv.live_bankroll,
                    "active_positions": hv.active_positions,
                    "pending_entry_intents": hv.pending_entry_intents,
                },
            )
            self.assertTrue(ok_acc, f"Accountant failed: {errs_acc}")
            self.assertAlmostEqual(drift_u, 0.0, places=4)
            self.assertEqual(errs_acc, [])

    def test_04_short_60m_0999_negative_safety_fences(self) -> None:
        """Verifies $0.999 is strictly blocked when TTE > 60m, wall > $500, idle < 50%, coarse 0.01 tick, or disputed."""
        now_ts = time.time()
        with tempfile.TemporaryDirectory() as tmp_d:
            tmp_p = Path(tmp_d)
            cand_p = tmp_p / "d1_live_box_candidates.jsonl"
            state_p = tmp_p / "alpha124_shadow_state.json"
            base_bk_win = {
                "bids": [{"price": "0.999", "size": "161.09"}],
                "asks": [],
                "minimum_tick_size": "0.001",
                "_s2_meta": {
                    "umaResolutionStatus": "proposed",
                    "uma_proposed_verified": True,
                    "deterministic_clinch_verified": True,
                    "dispute_risk": False,
                    "volume24hr": 500.0,
                    "total_volume_usd": 500.0,
                },
            }
            bk_opp = {"bids": [], "asks": [{"price": "0.001", "size": "100.0"}]}

            cases = [
                ("tte_gt_60m", _LiveLikeDaemonStub(idle_pct=0.82, free_usd=98.95, nav_usd=120.68), base_bk_win, 5400.0, "780001"),
                (
                    "wall_gt_500",
                    _LiveLikeDaemonStub(idle_pct=0.82, free_usd=98.95, nav_usd=120.68),
                    {**base_bk_win, "bids": [{"price": "0.999", "size": "2772.0"}]},
                    600.0,
                    "780002",
                ),
                ("idle_lt_50pct", _LiveLikeDaemonStub(idle_pct=0.42, free_usd=50.0, nav_usd=120.0), base_bk_win, 600.0, "780003"),
                (
                    "coarse_01_tick",
                    _LiveLikeDaemonStub(idle_pct=0.82, free_usd=98.95, nav_usd=120.68),
                    {**base_bk_win, "bids": [{"price": "0.99", "size": "100.0"}], "minimum_tick_size": "0.01"},
                    600.0,
                    "780004",
                ),
                (
                    "disputed_d001",
                    _LiveLikeDaemonStub(idle_pct=0.82, free_usd=98.95, nav_usd=120.68),
                    {**base_bk_win, "_s2_meta": {**base_bk_win["_s2_meta"], "umaResolutionStatus": "disputed"}},
                    600.0,
                    "780005",
                ),
                ("frozen_kmia", _LiveLikeDaemonStub(idle_pct=0.82, free_usd=98.95, nav_usd=120.68), base_bk_win, 600.0, "6707502"),
                (
                    "expired_chal_0s",
                    _LiveLikeDaemonStub(idle_pct=0.82, free_usd=98.95, nav_usd=120.68),
                    {**base_bk_win, "_s2_meta": {**base_bk_win["_s2_meta"], "rem_challenge_sec": 0.0}},
                    900.0,
                    "780006",
                ),
            ]
            for label, d_case, bk_case, rem_s, mid_s in cases:
                emitted_c: List[Dict[str, Any]] = []
                with mock.patch(
                    "src.polymarket_research.riskless_protocol_v2_expansion._write_and_notify_live_cand",
                    side_effect=lambda _d, c, *_a: emitted_c.append(c) or True,
                ):
                    emit_single_leg_maker_lock_cand_impl(
                        d_case,
                        sleeve_source="BOND1_UMA_RESOLUTION_CARRY",
                        asset="SPORTS",
                        dedupe_key=f"DK_{label}",
                        pair_dedupe_key=f"PDK_{label}",
                        token_id=TOK_WIN,
                        opp_token_id=TOK_LOSE,
                        market_id=mid_s,
                        condition_id=COND_7803875,
                        side_label="YES",
                        display_label=label,
                        bk_win=bk_case,
                        bk_opp=bk_opp,
                        neg_risk=False,
                        close_ts=now_ts + rem_s,
                        now_ts=now_ts,
                        min_resting_bid=0.940,
                        max_resting_bid=0.999,
                        min_maker_edge=0.001,
                        max_opp_bid=0.008,
                        hold_to_maturity=True,
                        p_model=1.0,
                        target_bid_px=None,
                        maker_rebate_ps=0.0,
                        extract_best_bid_fn=extract_best_bid,
                        cand_file=cand_p,
                        default_cand_path=cand_p,
                        state_file=state_p,
                        default_state_path=state_p,
                    )
                sll_c = [c for c in emitted_c if c.get("box_type") == "SINGLE_LEG_MAKER_LOCK"]
                for c_em in emitted_c:
                    self.assertLess(
                        float(c_em.get("anchor_bid_px") or 0.0),
                        0.9985,
                        f"Case {label} must NEVER emit at $0.999: {c_em}",
                    )
                    self.assertLess(
                        float(c_em.get("max_box_cost_net") or 0.0),
                        0.9985,
                        f"Case {label} must NEVER set max_box_cost_net >= $0.999: {c_em}",
                    )
                if label in {"tte_gt_60m", "wall_gt_500", "idle_lt_50pct", "disputed_d001", "frozen_kmia", "expired_chal_0s"}:
                    self.assertEqual(len(sll_c), 0, f"Case {label} expected 0 SLL emissions, got {sll_c}")

    def test_05_scan_uma_proposed_resolution_bonds_emits_short_60m_0999_and_blocks_deep_walls(self) -> None:
        now_ts = time.time()
        with tempfile.TemporaryDirectory() as tmp_d:
            tmp_p = Path(tmp_d)
            cand_p = tmp_p / "d1_live_box_candidates.jsonl"
            state_p = tmp_p / "alpha124_shadow_state.json"

            with (
                mock.patch("src.polymarket_research.alpha_124_shadow_daemon.STATE_FILE", state_p),
                mock.patch("src.polymarket_research.alpha_124_shadow_daemon.D1_LIVE_CANDIDATES_FILE", cand_p),
            ):
                daemon = Alpha124ShadowDaemon(single_scan=True)
            daemon.single_scan = False
            daemon.riskless_bridge_only = True
            daemon._live_idle_cash_pct = 0.82
            daemon._live_free_cash_usd = 98.95
            daemon._live_reconciled_nav_usd = 120.68
            daemon._record_market_telemetry = lambda **_kw: None
            daemon.post_shadow_maker_entry = mock.AsyncMock(return_value=False)

            ver_good = {
                "verified": True,
                "win_index": 1,
                "win_token": TOK_WIN,
                "lose_token": TOK_LOSE,
                "win_label": "NO",
                "win_outcome_name": "Sacred Heart +4.5",
                "oo_state": 1,
                "proposer": "0x" + "11" * 20,
                "expiration_ts": now_ts + 700.0,
                "rem_challenge_sec": 700.0,
                "eff_liveness_sec": 7200.0,
                "proposal_age_sec": 6500.0,
                "fee_rate": 0.05,
                "fee_exponent": 1.0,
                "domain": "SPORTS_SPREADS",
            }
            TOK_WALL = "93" * 20
            TOK_WALL_L = "94" * 20
            ver_wall = {
                **ver_good,
                "win_token": TOK_WALL,
                "lose_token": TOK_WALL_L,
            }
            daemon.uma_proposed_markets = {
                "7803875": {
                    "id": "7803875",
                    "question": "Spread: Queens (NC) Royals (-4.5)",
                    "conditionId": COND_7803875,
                    "umaResolutionStatus": "proposed",
                    "bestBid": 0.999,
                    "bestAsk": 1.0,
                    "volume24hr": 46.02,
                    "volumeNum": 46.02,
                    "negRisk": False,
                },
                "7804006": {
                    "id": "7804006",
                    "question": "Queens (NC) Royals vs. Sacred Heart Pioneers",
                    "conditionId": COND_RW,
                    "umaResolutionStatus": "proposed",
                    "bestBid": 0.999,
                    "bestAsk": 1.0,
                    "volume24hr": 453.3,
                    "volumeNum": 453.3,
                    "negRisk": False,
                },
            }
            daemon.uma_onchain_cache = {
                "7803875": (now_ts, ver_good),
                "7804006": (now_ts, ver_wall),
            }
            books_map = {
                TOK_WIN: {"bids": [{"price": "0.999", "size": "161.09"}], "asks": [], "minimum_tick_size": "0.001"},
                TOK_LOSE: {"bids": [], "asks": [{"price": "0.001", "size": "161.09"}], "minimum_tick_size": "0.001"},
                TOK_WALL: {"bids": [{"price": "0.999", "size": "3873.0"}], "asks": [], "minimum_tick_size": "0.001"},
                TOK_WALL_L: {"bids": [], "asks": [{"price": "0.001", "size": "500.0"}], "minimum_tick_size": "0.001"},
            }
            daemon.fetch_books_batch = mock.AsyncMock(return_value=books_map)

            emitted_uma: List[Dict[str, Any]] = []
            with (
                mock.patch(
                    "src.polymarket_research.riskless_protocol_v2_expansion.augment_uma_proposed_from_universe_and_polygon",
                    new=mock.AsyncMock(return_value=0),
                ),
                mock.patch(
                    "src.polymarket_research.alpha_124_shadow_daemon.verify_bond2_moov2_final_hour_sync",
                    return_value={"verified": False},
                ),
                mock.patch("src.polymarket_research.alpha_124_shadow_daemon.STATE_FILE", state_p),
                mock.patch("src.polymarket_research.alpha_124_shadow_daemon.D1_LIVE_CANDIDATES_FILE", cand_p),
                mock.patch(
                    "src.polymarket_research.riskless_protocol_v2_expansion._write_and_notify_live_cand",
                    side_effect=lambda _d, c, *_a: emitted_uma.append(c) or True,
                ),
            ):
                daemon.last_uma_discovery_ts = now_ts
                opps: List[Dict[str, Any]] = []
                asyncio.run(daemon.scan_uma_resolution_bonds(opps, now_ts=now_ts))
                # Also verify taker SINGLE_LEG_LOCK emission remains 100% clean (no parking NameError leak)
                ok_tkr = daemon.emit_live_single_leg_lock_candidate(
                    sleeve_source="BOND1_UMA_RESOLUTION_CARRY",
                    asset="SPORTS_SPREADS",
                    dedupe_key="BOND1_TKR_7809999",
                    token_id=TOK_WIN,
                    opp_token_id=TOK_LOSE,
                    market_id="7809999",
                    condition_id=COND_7803875,
                    side_label="YES",
                    display_label="Taker Lock Check",
                    bk_win={"bids": [{"price": "0.990", "size": "50"}], "asks": [{"price": "0.992", "size": "50"}]},
                    bk_opp={"bids": [{"price": "0.001", "size": "50"}], "asks": [{"price": "0.009", "size": "50"}]},
                    fee_rate=0.0,
                    fee_exponent=1.0,
                    neg_risk=False,
                    close_ts=now_ts + 700.0,
                    now_ts=now_ts,
                    max_lock_eff_px=0.996,
                    max_opp_bid=0.008,
                    hold_to_maturity=True,
                    p_model=1.0,
                    deterministic_clinch_verified=True,
                )
                self.assertTrue(ok_tkr)

            sll_emits = [c for c in emitted_uma if c.get("box_type") == "SINGLE_LEG_MAKER_LOCK"]
            self.assertEqual(len(sll_emits), 1, f"Expected only 7803875 ($161 <= $500) to emit, got {sll_emits}")
            self.assertEqual(sll_emits[0]["leg_a_market_id"], "7803875")
            self.assertAlmostEqual(sll_emits[0]["anchor_bid_px"], 0.999, places=4)
            self.assertIs(sll_emits[0].get("_idle_cash_parking"), True)

    def test_06_paused_and_unverified_wprune1_watchlist_spam_muted_and_pure_lf_gate(self) -> None:
        now_ts = time.time()
        with tempfile.TemporaryDirectory() as tmp_d:
            tmp_p = Path(tmp_d)
            cand_p = tmp_p / "d1_live_box_candidates.jsonl"
            state_p = tmp_p / "alpha124_shadow_state.json"

            # 1. Paused sleeve never emits CLINCH_WATCHLIST_REG via _emit_ws_clinch_watch_if_due
            d_live = _LiveLikeDaemonStub(idle_pct=0.82, free_usd=98.95, nav_usd=120.68)
            emitted_paused: List[Dict[str, Any]] = []
            orig_snap = GLOBAL_GOVERNANCE_MANAGER.snapshot
            try:
                GLOBAL_GOVERNANCE_MANAGER._snapshot = {
                    **orig_snap,
                    "riskless_boxes": {
                        **(orig_snap.get("riskless_boxes") or {}),
                        "paused_riskless_sleeves": ["BOND3_MULTISOURCE_DEAD_SPLIT"],
                    },
                }
                with mock.patch(
                    "src.polymarket_research.riskless_protocol_v2_expansion._write_and_notify_live_cand",
                    side_effect=lambda _d, c, *_a: emitted_paused.append(c) or True,
                ):
                    emit_single_leg_maker_lock_cand_impl(
                        d_live,
                        sleeve_source="BOND3_MULTISOURCE_DEAD_SPLIT",
                        asset="SPORTS",
                        dedupe_key="DK_PAUSED",
                        pair_dedupe_key="PDK_PAUSED",
                        token_id=TOK_WIN,
                        opp_token_id=TOK_LOSE,
                        market_id="789999",
                        condition_id=COND_7803875,
                        side_label="YES",
                        display_label="PAUSED",
                        bk_win={"bids": [{"price": "0.999", "size": "900.0"}], "asks": [], "minimum_tick_size": "0.001"},
                        bk_opp={"bids": [], "asks": [{"price": "0.001", "size": "100.0"}]},
                        neg_risk=False,
                        close_ts=now_ts + 1200.0,
                        now_ts=now_ts,
                        min_resting_bid=0.940,
                        max_resting_bid=0.995,
                        min_maker_edge=0.005,
                        max_opp_bid=0.008,
                        hold_to_maturity=True,
                        p_model=1.0,
                        target_bid_px=None,
                        maker_rebate_ps=0.0,
                        extract_best_bid_fn=extract_best_bid,
                        cand_file=cand_p,
                        default_cand_path=cand_p,
                        state_file=state_p,
                        default_state_path=state_p,
                    )
            finally:
                GLOBAL_GOVERNANCE_MANAGER._snapshot = orig_snap
            self.assertEqual(len(emitted_paused), 0)

            # 2. Taker emit_single_leg_lock_cand_impl ALSO mutes unverified W_PRUNE1_DEAD_NO_BOND watchlist spam
            from src.polymarket_research.riskless_protocol_v2_expansion import emit_single_leg_lock_cand_impl
            from src.polymarket_research.alpha_124_shadow_daemon import walk_l2_book_asks_depth_capped

            emitted_wp_unver: List[Dict[str, Any]] = []
            with mock.patch(
                "src.polymarket_research.riskless_protocol_v2_expansion._write_and_notify_live_cand",
                side_effect=lambda _d, c, *_a: emitted_wp_unver.append(c) or True,
            ):
                emit_single_leg_lock_cand_impl(
                    d_live,
                    sleeve_source="W_PRUNE1_DEAD_NO_BOND",
                    asset="KORD",
                    dedupe_key="W_PRUNE1_9991",
                    pair_dedupe_key="W_PRUNE1_MKR_9991",
                    token_id=TOK_WIN,
                    opp_token_id=TOK_LOSE,
                    market_id="789991",
                    condition_id=COND_7803875,
                    side_label="NO",
                    display_label="Chicago DEAD_NO",
                    bk_win={
                        "bids": [{"price": "0.990", "size": "50.0"}],
                        "asks": [],
                        "_s2_meta": {"dual_source_wu_metar_verified": False},
                    },
                    bk_opp={"bids": [], "asks": [{"price": "0.010", "size": "50.0"}]},
                    fee_rate=0.0,
                    fee_exponent=1.0,
                    neg_risk=True,
                    close_ts=now_ts + 3600.0,
                    now_ts=now_ts,
                    max_lock_eff_px=0.9975,
                    max_opp_bid=0.008,
                    hold_to_maturity=True,
                    p_model=1.0,
                    extract_best_bid_fn=extract_best_bid,
                    walk_l2_fn=walk_l2_book_asks_depth_capped,
                    cand_file=cand_p,
                    default_cand_path=cand_p,
                    state_file=state_p,
                    default_state_path=state_p,
                )
            self.assertEqual(len(emitted_wp_unver), 0)

        # 3. Hot-reload governance check preserves resting <=60m $0.999 and <=24h $0.998 _idle_cash_parking intents
        from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester

        preempted_mids: List[Any] = []
        hv_hr = object.__new__(PolymarketLiveHarvester)
        hv_hr._v5_sighup_installed = True
        hv_hr.risk_config = {}
        hv_hr._riskless_boxes_cfg = {}
        hv_hr.min_price_floor = 0.05
        hv_hr.max_price_ceiling = 0.99
        hv_hr.risk_controller = SimpleNamespace(max_daily_loss_usd=10.0, max_consecutive_losses=3, halted=False)
        hv_hr.pending_entry_intents = {
            "INT_0999_40M": {
                "live_maker_anchor_inflight": True,
                "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                "market_id": "7803875",
                "anchor_bid_px": 0.999,
                "expiry_ts": now_ts + 2400.0,
                "_idle_cash_parking": True,
            },
            "INT_0998_8H_PARK": {
                "live_maker_anchor_inflight": True,
                "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                "market_id": "7803876",
                "anchor_bid_px": 0.998,
                "expiry_ts": now_ts + 28800.0,
                "_idle_cash_parking": True,
            },
            "INT_0999_8H_BAD": {
                "live_maker_anchor_inflight": True,
                "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                "market_id": "7803877",
                "anchor_bid_px": 0.999,
                "expiry_ts": now_ts + 28800.0,
                "_idle_cash_parking": True,
            },
        }
        hv_hr._preempt_resting_maker_anchors = lambda reason, market_ids: preempted_mids.append((reason, set(market_ids)))
        with mock.patch.object(
            GLOBAL_GOVERNANCE_MANAGER,
            "maybe_reload",
            return_value=(True, GLOBAL_GOVERNANCE_MANAGER.snapshot),
        ):
            asyncio.run(hv_hr._apply_governance_hot_reload(now_ts))
        self.assertEqual(preempted_mids, [("GOVERNANCE_CAP:BOND1_MAX_BID", {"7803877"})])

        # 4. Pure LF & PermissionGate config envelope verification
        for rel in (
            "src/polymarket_research/alpha_124_shadow_daemon.py",
            "src/polymarket_research/polymarket_live_harvester.py",
            "src/polymarket_research/riskless_protocol_v2_expansion.py",
            "tests/test_pcl177_r0_idle_parking_emitter_and_0999_short_uma.py",
        ):
            raw = (REPO_ROOT / rel).read_bytes()
            self.assertNotIn(b"\r\n", raw, f"CRLF detected in {rel}")

        cfg_doc = json.loads((REPO_ROOT / "config/polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        ok_env, env_errs = PermissionGate().inspect_config_envelope(cfg_doc, cfg_doc)
        self.assertTrue(ok_env, f"Config envelope errors: {env_errs}")


_PM_DATA_ISO = None


def setUpModule() -> None:
    global _PM_DATA_ISO
    _PM_DATA_ISO = tests.PolymarketDataIsolation().enter()


def tearDownModule() -> None:
    global _PM_DATA_ISO
    if _PM_DATA_ISO is not None:
        _PM_DATA_ISO.exit()
        _PM_DATA_ISO = None


if __name__ == "__main__":
    unittest.main()
