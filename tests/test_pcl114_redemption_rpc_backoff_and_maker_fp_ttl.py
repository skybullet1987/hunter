#!/usr/bin/env python3
"""
PCL-114 (PLUMBING_0_PARAM): Redemption RPC cooldown + AutoRedeemer PUSD topic + AWAITING_REDEMPTION
polling backoff + Phase-1 resolution_block stamping + Phase-2 stepped-in maker TTL renewal via fresh
own-track `barbell_live_fair_probs.json`.
"""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(REPO_ROOT / "scripts") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "scripts"))
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))
import tests  # noqa: E402, F401

from polymarket_research.graduated_tournament_live_executor import (  # noqa: E402
    step_v14_graduated_tournament_orchestrator,
)
from polymarket_research.holistic_strategy_governance import (  # noqa: E402
    DEFAULT_HOLISTIC_CONFIG,
    _deep_merge_validated,
)
from polymarket_research.polymarket_live_executor import PolymarketLiveExecutor  # noqa: E402
import polymarket_research.polymarket_live_harvester as plh  # noqa: E402


def _make_harvester_stub(
    tmp_dir: Path,
    *,
    now_ts: float,
    dry_run: bool = True,
    quotes: dict | None = None,
    positions: dict | None = None,
    ex_overrides: dict | None = None,
):
    disk_cfg = json.loads((REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
    merged = _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, disk_cfg)
    rb_cfg = dict(merged["riskless_boxes"])
    rb_cfg["single_leg_post_clinch_only_mode"] = False
    rb_cfg["enable_barbell_graduated_live"] = True
    rb_cfg["graduated_tournament_signal_max_age_sec"] = 120.0
    rb_cfg["wave2_deferred_barbell_tracks"] = []
    rb_cfg["barbell_graduated_tracks"] = list(dict.fromkeys(list(rb_cfg.get("barbell_graduated_tracks") or []) + ["T4G_ESPORTS_BO3_MATH_RV"]))
    rb_cfg["graduated_wave1_allowed_barbell_tracks"] = list(rb_cfg["barbell_graduated_tracks"])

    class _StubEx:
        def __init__(self) -> None:
            self.dry_run = dry_run
            self.canceled: list[str] = []
            self.redeem_calls: list[str] = []

        def get_order_status(self, oid):
            return {"status": "LIVE", "matched": 0.0}

        def cancel_order(self, oid):
            self.canceled.append(str(oid))
            return {"is_canceled": True, "matched": 0.0}

        def get_token_order_version(self, tok):
            return 2

        def get_collateral_balance(self, force_refresh: bool = False):
            return 100.0

        def attempt_onchain_redemption(self, cond_id: str, neg_risk: bool = False):
            self.redeem_calls.append(cond_id)
            return None

        def get_current_block_number(self):
            return 70_002_500

    ex = _StubEx()
    for k, v in (ex_overrides or {}).items():
        setattr(ex, k, v)

    harv = types.SimpleNamespace(
        dry_run=dry_run,
        executor=ex,
        holistic_config=merged,
        _riskless_boxes_cfg=rb_cfg,
        live_bankroll=100.0,
        _last_known_collateral=100.0,
        total_account_equity=175.0,
        get_reconciled_nav_usd=lambda: 175.0,
        risk_halt=False,
        active_positions={},
        pending_entry_intents={},
        closed_positions=[],
        closed_positions_history=[],
        _grad_tourn_open_positions=dict(positions or {}),
        _grad_tourn_active_quotes=dict(quotes or {}),
        _grad_tourn_resting_quotes={},
        _grad_tourn_seen_signal_ids={},
        _grad_tourn_last_state_save_ts=now_ts,
        _grad_tourn_hydrated=True,
        _cp_closed_oids={},
        _ws_books={},
        _books_by_token={},
        _save_state=lambda: None,
        save_state=lambda: None,
        _state_save_lock=None,
    )
    return harv, ex, tmp_dir


class TestPcl114RedemptionRpcBackoffAndMakerFpTtl(unittest.TestCase):
    def test_01_auto_redeem_pusd_topic0_parsing_and_find_logs(self) -> None:
        # Exact V2 AutoRedeemer log from Polygon tx 0xa04cdfcce1ae267dd55bbc196019448528f7f8a08cf2ca734622f3c60b09fe06
        funder = "0x013a2474454fbd8738cff6a7f204ef1bc377f4e9"
        cond = "0x111122223333444455556666777788889999aaaabbbbccccddddeeeeffff0000"
        pad_funder = "0x" + "0" * 24 + funder[2:].lower()
        tx_v2 = "0xa04cdfcce1ae267dd55bbc196019448528f7f8a08cf2ca734622f3c60b09fe06"
        log_pusd = {
            "address": PolymarketLiveExecutor.AUTOREDEEMER_ADDRESS,
            "topics": [PolymarketLiveExecutor.AUTO_REDEEM_PUSD_TOPIC0, pad_funder, cond],
            "data": "0x" + f"{0x1cd279:064x}",  # 1,888,889 -> $1.888889 pUSD
            "transactionHash": tx_v2,
            "blockNumber": hex(85_000_123),
            "logIndex": "0x2",
        }

        ex = PolymarketLiveExecutor(dry_run=True)
        ex.funder_address = funder
        parsed = ex.parse_payout_redemption_logs([log_pusd], cond)
        self.assertEqual(len(parsed), 1)
        self.assertAlmostEqual(parsed[0]["payout_usd"], 1.888889, places=6)
        self.assertEqual(parsed[0]["transaction_hash"], tx_v2)

        seen_ar_topics: list[list[str]] = []

        class _FakeResp:
            def __init__(self, payload: dict) -> None:
                self.status_code = 200
                self._payload = payload

            def json(self) -> dict:
                return self._payload

        class _FakeSess:
            def post(self, url, json=None, timeout=4.0):
                m = (json or {}).get("method")
                if m == "eth_blockNumber":
                    return _FakeResp({"jsonrpc": "2.0", "id": 1, "result": hex(85_000_500)})
                if m == "eth_getLogs":
                    flt = (json or {}).get("params", [{}])[0]
                    if str(flt.get("address", "")).lower() == PolymarketLiveExecutor.AUTOREDEEMER_ADDRESS.lower():
                        seen_ar_topics.append(list(flt.get("topics", [None])[0] or []))
                        return _FakeResp({"jsonrpc": "2.0", "id": 1, "result": [log_pusd]})
                    return _FakeResp({"jsonrpc": "2.0", "id": 1, "result": []})
                return _FakeResp({"jsonrpc": "2.0", "id": 1, "result": None})

        ex.dry_run = False
        ex._sync_session = _FakeSess()
        found = ex.find_redemption_payouts(cond, from_block=85_000_000, max_span=600)
        self.assertIsNotNone(found)
        self.assertEqual(len(found), 1)
        self.assertAlmostEqual(found[0]["payout_usd"], 1.888889, places=6)
        self.assertTrue(any(PolymarketLiveExecutor.AUTO_REDEEM_PUSD_TOPIC0 in ts for ts in seen_ar_topics))

    def test_02_rpc_cooldown_skips_dead_401_and_32001_urls_until_expiry(self) -> None:
        ex = PolymarketLiveExecutor(dry_run=True)
        hit_urls: list[str] = []

        class _FakeResp:
            def __init__(self, status_code: int, payload: dict) -> None:
                self.status_code = status_code
                self._payload = payload

            def json(self) -> dict:
                return self._payload

        class _FakeSess:
            def post(self, url, json=None, timeout=4.0):
                hit_urls.append(url)
                if "dead-401" in url:
                    return _FakeResp(401, {"error": "tenant disabled"})
                if "limit-32001" in url:
                    return _FakeResp(200, {"jsonrpc": "2.0", "id": 1, "error": {"code": -32001, "message": "usage limit reached"}})
                if "rate-429" in url:
                    return _FakeResp(429, {"error": "rate limit"})
                if "blk-limit" in url:
                    return _FakeResp(200, {"jsonrpc": "2.0", "id": 1, "error": {"code": -32005, "message": "eth_getLogs block range limit exceeded"}})
                return _FakeResp(200, {"jsonrpc": "2.0", "id": 1, "result": "0x10"})

        ex._sync_session = _FakeSess()
        # Hit 401 primary -> falls back to publicnode
        with mock.patch.dict("os.environ", {"POLYGON_RPC_URL": "https://dead-401.invalid"}):
            self.assertEqual(ex._rpc("eth_blockNumber", []), "0x10")
            self.assertEqual(hit_urls, ["https://dead-401.invalid", "https://polygon-bor-rpc.publicnode.com"])

            # Second call within 300s goes straight to healthy publicnode without burning dead-401 again.
            hit_urls.clear()
            self.assertEqual(ex._rpc("eth_blockNumber", []), "0x10")
            self.assertEqual(hit_urls, ["https://polygon-bor-rpc.publicnode.com"])

        # Exercise JSON-RPC -32001 and HTTP 429 cooldowns directly
        ex2 = PolymarketLiveExecutor(dry_run=True)
        ex2._sync_session = _FakeSess()
        hit_urls.clear()
        with mock.patch.dict("os.environ", {"POLYGON_RPC_URL": "https://limit-32001.invalid"}):
            self.assertEqual(ex2._rpc("eth_blockNumber", []), "0x10")
            self.assertEqual(hit_urls, ["https://limit-32001.invalid", "https://polygon-bor-rpc.publicnode.com"])
            self.assertGreater(ex2._rpc_cooldown_until.get("https://limit-32001.invalid", 0.0), time.time() + 100.0)
            hit_urls.clear()
            self.assertEqual(ex2._rpc("eth_blockNumber", []), "0x10")
            self.assertEqual(hit_urls, ["https://polygon-bor-rpc.publicnode.com"])

        with mock.patch.dict("os.environ", {"POLYGON_RPC_URL": "https://rate-429.invalid"}):
            hit_urls.clear()
            self.assertEqual(ex2._rpc("eth_blockNumber", []), "0x10")
            self.assertGreater(ex2._rpc_cooldown_until.get("https://rate-429.invalid", 0.0), time.time() + 20.0)
            hit_urls.clear()
            self.assertEqual(ex2._rpc("eth_blockNumber", []), "0x10")
            self.assertEqual(hit_urls, ["https://polygon-bor-rpc.publicnode.com"])

        # Generic block-range limit error must NOT wrongly blacklist a node via broad 'limit' substring
        with mock.patch.dict("os.environ", {"POLYGON_RPC_URL": "https://blk-limit.invalid"}):
            self.assertEqual(ex2._rpc("eth_getLogs", [{}]), "0x10")
            self.assertNotIn("https://blk-limit.invalid", ex2._rpc_cooldown_until)

        # Clock backward-jump / future-epoch clamp clears stale cooldown entries
        ex2._rpc_cooldown_until["https://rate-429.invalid"] = time.time() + 999_999.0
        with mock.patch.dict("os.environ", {"POLYGON_RPC_URL": "https://rate-429.invalid"}):
            ex2._rpc("eth_blockNumber", [])
            self.assertLessEqual(ex2._rpc_cooldown_until.get("https://rate-429.invalid", 0.0), time.time() + 65.0)

        # Verify when ALL candidates are cooled down, `_rpc` falls back to trying candidates rather than skipping all.
        for u in ("https://dead-401.invalid", "https://polygon-bor-rpc.publicnode.com", "https://polygon-rpc.com", "https://1rpc.io/matic"):
            ex._rpc_cooldown_until[u] = time.time() + 120.0
        with mock.patch.dict("os.environ", {"POLYGON_RPC_URL": "https://dead-401.invalid"}):
            hit_urls.clear()
            self.assertEqual(ex._rpc("eth_blockNumber", []), "0x10")
            self.assertGreaterEqual(len(hit_urls), 2)

    def test_03_poll_onchain_redemptions_60s_backoff_and_force_red_gate(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            hv = plh.PolymarketLiveHarvester(dry_run=True)
            hv.dry_run = False
            hv.executor.dry_run = False
            hv.state_path = Path(tmp) / "live_harvester_state.json"
            hv.save_state = lambda: None  # type: ignore[method-assign]
            hv.executor.get_onchain_erc1155_balance = lambda tok, cid="": 0.5
            hv.executor.attempt_onchain_redemption = lambda cid, neg_risk=False, **kw: None
            hv.executor.invalidate_collateral_cache = lambda: None
            hv.executor.get_collateral_balance = lambda force_refresh=False: 100.0
            hv.executor.find_redemption_payouts = lambda cond_id, from_block=None, tx_hash=None: None

            tid = "GTRN_7645411_1796751443"
            hv.active_positions[tid] = {
                "trade_id": tid,
                "slot_id": tid,
                "market_id": "7645411",
                "condition_id": "0x" + "aa" * 32,
                "token_id": "123456",
                "target_token": "NO",
                "side": "NO",
                "box_type": "GRADUATED_TOURNAMENT",
                "status": "AWAITING_REDEMPTION",
                "exit_order_status": "AWAITING_REDEMPTION",
                "neg_risk": False,
                "winning_shares_held": 0.5,
                "expected_terminal_payout_usd": 0.5,
                "redemption_receivable_usd": 0.5,
            }

            confirm_calls = 0
            orig_confirm = hv.confirm_onchain_redemption

            def _counting_confirm(trade_id: str, verified_usdc_received=None, tx_hash=None) -> bool:
                nonlocal confirm_calls
                confirm_calls += 1
                return orig_confirm(trade_id, verified_usdc_received=verified_usdc_received, tx_hash=tx_hash)

            hv.confirm_onchain_redemption = _counting_confirm  # type: ignore[method-assign]

            fake_now = [1_800_000_000.0]

            class _FakeResp200:
                status_code = 200

                def json(self) -> dict:
                    return {"id": "7645411", "umaResolutionStatus": "", "outcomePrices": '["0", "1"]', "clobTokenIds": '["999", "123456"]'}

            hv.executor._sync_session = types.SimpleNamespace(get=lambda *_a, **_kw: _FakeResp200())
            with mock.patch.object(plh.time, "time", side_effect=lambda: fake_now[0]):
                hv._last_redemption_poll = 0.0
                self.assertEqual(hv.poll_onchain_redemptions(force=False), 0)
                self.assertEqual(confirm_calls, 1)
                self.assertAlmostEqual(hv._redemption_backoff_until[tid], fake_now[0] + 60.0, places=2)
                self.assertAlmostEqual(hv._last_redemption_poll, fake_now[0], places=2)

                # 20s later (>15s interval, <60s per-position backoff): confirm_onchain_redemption MUST be skipped!
                fake_now[0] += 20.0
                self.assertEqual(hv.poll_onchain_redemptions(force=False), 0)
                self.assertEqual(confirm_calls, 1)

                # Early return (<15s interval): _last_redemption_poll must NOT advance to hide future runs.
                prev_poll = hv._last_redemption_poll
                fake_now[0] += 5.0
                self.assertEqual(hv.poll_onchain_redemptions(force=False), 0)
                self.assertEqual(hv._last_redemption_poll, prev_poll)

                # Past 60s backoff: polls again cleanly.
                fake_now[0] += 45.0
                self.assertEqual(hv.poll_onchain_redemptions(force=False), 0)
                self.assertEqual(confirm_calls, 2)

            # Verify check_resolutions_and_manage_positions section 1b `_force_red` gate:
            seen_force_flags: list[bool] = []

            async def _noop_cp() -> None:
                return None

            hv._step_control_plane_supervision = _noop_cp  # type: ignore[method-assign]
            hv.poll_onchain_redemptions = lambda f=False: seen_force_flags.append(bool(f)) or 0  # type: ignore[method-assign]
            hv._last_redemption_poll = time.time() - 6.0  # > 5.0s, but NO pending_redemption_tx_hash
            with mock.patch.object(hv, "executor", hv.executor):
                hv.executor.auth_mode = "READONLY"
                asyncio.run(hv.check_resolutions_and_manage_positions())
            self.assertEqual(seen_force_flags, [False])

            # With fresh pending_redemption_tx_hash (0..120s) and elapsed >= 5.0s -> `_force_red == True`!
            now_real = time.time()
            hv.active_positions[tid]["pending_redemption_tx_hash"] = "0x" + "de" * 32
            hv.active_positions[tid]["pending_redemption_submitted_ts"] = now_real - 15.0
            seen_force_flags.clear()
            asyncio.run(hv.check_resolutions_and_manage_positions())
            self.assertEqual(seen_force_flags, [True])

            # With OLD pending_redemption_tx_hash (> 120s) -> stops urgent 5s spin (`_force_red == False`)!
            hv.active_positions[tid]["pending_redemption_submitted_ts"] = now_real - 150.0
            seen_force_flags.clear()
            asyncio.run(hv.check_resolutions_and_manage_positions())
            self.assertEqual(seen_force_flags, [False])

            # Verify respect_item_backoff=True isolates backed-off non-tx sibling when urgent sibling forces poll,
            # AND verifies >= 180s stale pending_redemption_tx_hash gets cleared from both active_positions & mirror.
            hv_iso = plh.PolymarketLiveHarvester(dry_run=True)
            hv_iso.dry_run = False
            hv_iso.executor.dry_run = False
            hv_iso.state_path = Path(tmp) / "live_harvester_state_iso.json"
            hv_iso.save_state = lambda: None  # type: ignore[method-assign]
            hv_iso.executor.invalidate_collateral_cache = lambda: None
            hv_iso.executor.get_collateral_balance = lambda force_refresh=False: 100.0
            hv_iso.executor.attempt_onchain_redemption = lambda cid, neg_risk=False, **kw: None
            hv_iso.executor._sync_session = types.SimpleNamespace(get=lambda *_a, **_kw: _FakeResp200())
            hv_iso.active_positions["POS_URGENT"] = {
                **dict(hv.active_positions[tid]),
                "trade_id": "POS_URGENT",
                "slot_id": "POS_URGENT",
                "market_id": "7645412",
                "pending_redemption_tx_hash": "0x" + "ab" * 32,
                "pending_redemption_submitted_ts": 1_800_000_000.0 - 200.0,  # stale > 180s
            }
            hv_iso._grad_tourn_open_positions = {"7645412": {"slot_id": "POS_URGENT", "pending_redemption_tx_hash": "0x" + "ab" * 32, "pending_redemption_submitted_ts": 1_800_000_000.0 - 200.0}}
            hv_iso.active_positions["POS_BACKED"] = {
                **dict(hv.active_positions[tid]),
                "trade_id": "POS_BACKED",
                "slot_id": "POS_BACKED",
                "market_id": "7645413",
            }
            hv_iso.active_positions["POS_BACKED"].pop("pending_redemption_tx_hash", None)
            hv_iso.active_positions["POS_BACKED"].pop("pending_redemption_submitted_ts", None)
            hv_iso._redemption_backoff_until = {"POS_BACKED": 1_800_000_045.0}
            seen_tids: list[str] = []
            hv_iso.confirm_onchain_redemption = lambda trade_id, **_kw: seen_tids.append(trade_id) or False  # type: ignore[method-assign]
            with mock.patch.object(plh.time, "time", return_value=1_800_000_000.0):
                hv_iso.poll_onchain_redemptions(force=True, respect_item_backoff=True)
            self.assertEqual(seen_tids, ["POS_URGENT"])
            self.assertNotIn("pending_redemption_tx_hash", hv_iso.active_positions["POS_URGENT"])
            self.assertNotIn("pending_redemption_tx_hash", hv_iso._grad_tourn_open_positions["7645412"])

            # Verify settling clears per-position backoff entry cleanly
            hv2 = plh.PolymarketLiveHarvester(dry_run=True)
            hv2.dry_run = False
            hv2.executor.dry_run = False
            hv2.state_path = Path(tmp) / "live_harvester_state2.json"
            hv2.save_state = lambda: None  # type: ignore[method-assign]
            hv2.executor.invalidate_collateral_cache = lambda: None
            hv2.executor.get_collateral_balance = lambda force_refresh=False: 100.0
            hv2.executor.attempt_onchain_redemption = lambda cid, neg_risk=False, **kw: None
            hv2.active_positions[tid] = dict(hv.active_positions[tid])
            hv2.active_positions[tid].pop("pending_redemption_tx_hash", None)
            hv2._redemption_backoff_until = {tid: 0.0}
            hv2.confirm_onchain_redemption = lambda trade_id, verified_usdc_received=None, tx_hash=None: True  # type: ignore[method-assign]
            hv2._last_redemption_poll = 0.0
            self.assertEqual(hv2.poll_onchain_redemptions(force=False), 1)
            self.assertNotIn(tid, hv2._redemption_backoff_until)

    def test_04_phase1_stamps_resolution_block_on_awaiting_redemption(self) -> None:
        now_ts = 1_800_005_000.0
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            pos = {
                "slot_id": "GTRN_7670001_1800000000",
                "market_id": "7670001",
                "condition_id": "0x" + "cc" * 32,
                "token_id": "TOK_NO_1",
                "side": "NO",
                "track_id": "T4G_ESPORTS_BO3_MATH_RV",
                "live_sleeve": "T4G_ESPORTS_BO3_MATH_RV",
                "shares": 5.0,
                "cost_usd": 3.50,
                "entry_px": 0.70,
                "neg_risk": False,
                "entry_ts": now_ts - 1000.0,
                "end_ts": now_ts - 100.0,
            }
            harv, _, _ = _make_harvester_stub(
                td,
                now_ts=now_ts,
                dry_run=False,
                positions={"7670001": pos},
            )
            harv.active_positions = {pos["slot_id"]: dict(pos, box_type="GRADUATED_TOURNAMENT")}
            p_empty = td / "empty.jsonl"
            p_empty.write_text("", encoding="utf-8")

            def _meta(mid: str) -> dict:
                return {
                    "id": mid,
                    "closed": True,
                    "umaResolutionStatus": "resolved",
                    "outcomes": '["Yes", "No"]',
                    "outcomePrices": '["0", "1"]',
                }

            step_v14_graduated_tournament_orchestrator(
                harv,
                now_ts=now_ts,
                barbell_signals_path=p_empty,
                directional_signals_path=p_empty,
                fair_probs_path=td / "missing_fp.json",
                meta_fetcher=_meta,
            )
            st_pos = harv._grad_tourn_open_positions["7670001"]
            self.assertEqual(st_pos["status"], "AWAITING_REDEMPTION")
            self.assertEqual(st_pos["resolution_block"], 70_002_500 - 2500)

            # Verify _sync_graduated_state_mirrors preserves pending_redemption_tx_hash / submitted_ts / resolution_block
            # written by poll_onchain_redemptions on harvester.active_positions across subsequent step_v14 ticks!
            harv.active_positions[pos["slot_id"]]["pending_redemption_tx_hash"] = "0x" + "ef" * 32
            harv.active_positions[pos["slot_id"]]["pending_redemption_submitted_ts"] = now_ts + 5.0
            step_v14_graduated_tournament_orchestrator(
                harv,
                now_ts=now_ts + 10.0,
                barbell_signals_path=p_empty,
                directional_signals_path=p_empty,
                fair_probs_path=td / "missing_fp.json",
                meta_fetcher=_meta,
            )
            act_rec = harv.active_positions[pos["slot_id"]]
            self.assertEqual(act_rec.get("pending_redemption_tx_hash"), "0x" + "ef" * 32)
            self.assertEqual(act_rec.get("pending_redemption_submitted_ts"), now_ts + 5.0)
            self.assertEqual(act_rec.get("resolution_block"), 70_002_500 - 2500)

    def test_05_phase2_stepped_in_maker_ttl_renewal_via_fair_probs_and_strict_vetoes(self) -> None:
        now_ts = 1_800_010_000.0
        with tempfile.TemporaryDirectory() as tmp:
            td = Path(tmp)
            p_empty = td / "empty.jsonl"
            p_empty.write_text("", encoding="utf-8")
            fp_seq = [0]

            def _write_fp(p_yes: float, ts_val: float, track_id: str = "T4G_ESPORTS_BO3_MATH_RV") -> Path:
                fp_seq[0] += 1
                fp_p = td / f"barbell_live_fair_probs_{fp_seq[0]}.json"
                fp_p.write_text(
                    json.dumps({
                        "updated_ts": ts_val,
                        "markets": {"7676436": {"p_yes": p_yes, "ts": ts_val, "track_id": track_id}},
                        "markets_by_track": {"7676436": {track_id: {"p_yes": p_yes, "ts": ts_val}}},
                    }),
                    encoding="utf-8",
                )
                return fp_p

            def _base_quote(
                *,
                limit_px: float = 0.72,
                best_bid: float = 0.72,
                best_ask: float = 0.74,
                quoted_ts: float = now_ts - 605.0,
                first_quoted_ts: float | None = None,
                end_ts: float = now_ts + 7200.0,
                track_id: str = "T4G_ESPORTS_BO3_MATH_RV",
            ) -> dict:
                q = {
                    "source": "BARBELL",
                    "market_id": "7676436",
                    "condition_id": "0x" + "dd" * 32,
                    "event_id": "E_7676436",
                    "token_id": "TOK_7676436_N",
                    "side": "NO",
                    "track_id": track_id,
                    "live_sleeve": track_id,
                    "order_id": "OID_STEP_IN_1",
                    "limit_px": limit_px,
                    "shares": 10.0,
                    "notional_usd": round(10.0 * limit_px, 4),
                    "quoted_ts": quoted_ts,
                    "quote_ttl_sec": 600.0,
                    "p_side_model": 0.7381,
                    "end_ts": end_ts,
                    "tick_size": 0.01,
                    "_override_book": {
                        "bids": [{"price": f"{best_bid:.2f}", "size": "20"}],
                        "asks": [{"price": f"{best_ask:.2f}", "size": "25"}],
                        "_ws_ts": now_ts,
                    },
                }
                if first_quoted_ts is not None:
                    q["first_quoted_ts"] = first_quoted_ts
                return q

            # Case 1: Stepped-in 7676436 replay (p_yes=0.2619 -> p_no=0.7381, limit_px=0.72, edge=181 bps, fresh_sigs=[])
            fp_path = _write_fp(0.2619, now_ts - 30.0, "T4G_ESPORTS_BO3_MATH_RV")
            harv, ex, _ = _make_harvester_stub(td, now_ts=now_ts, quotes={"7676436": _base_quote()})
            res1 = step_v14_graduated_tournament_orchestrator(
                harv,
                now_ts=now_ts,
                barbell_signals_path=p_empty,
                directional_signals_path=p_empty,
                fair_probs_path=fp_path,
            )
            acts1 = [a.get("action") for a in (res1.get("actions") or [])]
            self.assertIn("MAKER_QUOTE_TTL_RENEWED", acts1)
            self.assertEqual(ex.canceled, [])
            self.assertIn("7676436", harv._grad_tourn_active_quotes)
            self.assertAlmostEqual(harv._grad_tourn_active_quotes["7676436"]["quoted_ts"], now_ts, places=2)

            # Veto (a): Buried 1 tick below best_bid -> MUST NOT renew via fair probs, cancels at TTL expiry
            fp_path = _write_fp(0.2619, now_ts - 20.0, "T4G_ESPORTS_BO3_MATH_RV")
            harv_a, ex_a, _ = _make_harvester_stub(td, now_ts=now_ts, quotes={"7676436": _base_quote(limit_px=0.72, best_bid=0.73, best_ask=0.75)})
            res_a = step_v14_graduated_tournament_orchestrator(
                harv_a, now_ts=now_ts, barbell_signals_path=p_empty, directional_signals_path=p_empty, fair_probs_path=fp_path,
            )
            self.assertNotIn("MAKER_QUOTE_TTL_RENEWED", [a.get("action") for a in (res_a.get("actions") or [])])
            self.assertEqual(ex_a.canceled, ["OID_STEP_IN_1"])

            # Veto (b): Stale barbell_live_fair_probs (> 300s) -> cancels at TTL expiry
            fp_path = _write_fp(0.2619, now_ts - 400.0, "T4G_ESPORTS_BO3_MATH_RV")
            harv_b, ex_b, _ = _make_harvester_stub(td, now_ts=now_ts, quotes={"7676436": _base_quote()})
            res_b = step_v14_graduated_tournament_orchestrator(
                harv_b, now_ts=now_ts, barbell_signals_path=p_empty, directional_signals_path=p_empty, fair_probs_path=fp_path,
            )
            self.assertNotIn("MAKER_QUOTE_TTL_RENEWED", [a.get("action") for a in (res_b.get("actions") or [])])
            self.assertEqual(ex_b.canceled, ["OID_STEP_IN_1"])

            # Veto (c): Cross-track mismatch (T7F wrote p_yes, quote belongs to T4G) -> MUST NOT renew
            fp_path = _write_fp(0.2619, now_ts - 20.0, "T7F_SPORTS_INPLAY_LIVE")
            harv_c, ex_c, _ = _make_harvester_stub(td, now_ts=now_ts, quotes={"7676436": _base_quote()})
            res_c = step_v14_graduated_tournament_orchestrator(
                harv_c, now_ts=now_ts, barbell_signals_path=p_empty, directional_signals_path=p_empty, fair_probs_path=fp_path,
            )
            self.assertNotIn("MAKER_QUOTE_TTL_RENEWED", [a.get("action") for a in (res_c.get("actions") or [])])
            self.assertEqual(ex_c.canceled, ["OID_STEP_IN_1"])

            # Veto (d): Adverse edge decay via fair_probs (p_no drops to 0.725 -> 50 bps < 120 bps) BEFORE TTL expiry!
            fp_path = _write_fp(0.2750, now_ts - 15.0, "T4G_ESPORTS_BO3_MATH_RV")
            harv_d, ex_d, _ = _make_harvester_stub(td, now_ts=now_ts, quotes={"7676436": _base_quote(quoted_ts=now_ts - 60.0)})
            res_d = step_v14_graduated_tournament_orchestrator(
                harv_d, now_ts=now_ts, barbell_signals_path=p_empty, directional_signals_path=p_empty, fair_probs_path=fp_path,
            )
            self.assertEqual(ex_d.canceled, ["OID_STEP_IN_1"])
            self.assertEqual(res_d.get("actions", [{}])[0].get("reason"), "ADVERSE_EDGE_DECAY")

            # Veto (e): Near market expiry (end_ts - now <= 300s) -> MUST NOT renew
            fp_path = _write_fp(0.2619, now_ts - 15.0, "T4G_ESPORTS_BO3_MATH_RV")
            harv_e, ex_e, _ = _make_harvester_stub(td, now_ts=now_ts, quotes={"7676436": _base_quote(end_ts=now_ts + 180.0)})
            res_e = step_v14_graduated_tournament_orchestrator(
                harv_e, now_ts=now_ts, barbell_signals_path=p_empty, directional_signals_path=p_empty, fair_probs_path=fp_path,
            )
            self.assertNotIn("MAKER_QUOTE_TTL_RENEWED", [a.get("action") for a in (res_e.get("actions") or [])])
            self.assertEqual(ex_e.canceled, ["OID_STEP_IN_1"])

            # Veto (f): Cumulative 4h lifetime cap reached -> MUST NOT renew
            fp_path = _write_fp(0.2619, now_ts - 15.0, "T4G_ESPORTS_BO3_MATH_RV")
            harv_f, ex_f, _ = _make_harvester_stub(td, now_ts=now_ts, quotes={"7676436": _base_quote(first_quoted_ts=now_ts - 14500.0)})
            res_f = step_v14_graduated_tournament_orchestrator(
                harv_f, now_ts=now_ts, barbell_signals_path=p_empty, directional_signals_path=p_empty, fair_probs_path=fp_path,
            )
            self.assertNotIn("MAKER_QUOTE_TTL_RENEWED", [a.get("action") for a in (res_f.get("actions") or [])])
            self.assertEqual(ex_f.canceled, ["OID_STEP_IN_1"])

            # Veto (g): T2B excluded even when track is enabled
            fp_path = _write_fp(0.2619, now_ts - 15.0, "T2B_SPORTS_SHARP_ANCHOR")
            harv_g, ex_g, _ = _make_harvester_stub(td, now_ts=now_ts, quotes={"7676436": _base_quote(track_id="T2B_SPORTS_SHARP_ANCHOR")})
            harv_g._riskless_boxes_cfg["barbell_graduated_tracks"] = list(
                set(harv_g._riskless_boxes_cfg.get("barbell_graduated_tracks") or []) | {"T2B_SPORTS_SHARP_ANCHOR"}
            )
            harv_g._riskless_boxes_cfg["graduated_wave1_allowed_barbell_tracks"] = list(
                set(harv_g._riskless_boxes_cfg.get("graduated_wave1_allowed_barbell_tracks") or []) | {"T2B_SPORTS_SHARP_ANCHOR"}
            )
            res_g = step_v14_graduated_tournament_orchestrator(
                harv_g, now_ts=now_ts, barbell_signals_path=p_empty, directional_signals_path=p_empty, fair_probs_path=fp_path,
            )
            self.assertNotIn("MAKER_QUOTE_TTL_RENEWED", [a.get("action") for a in (res_g.get("actions") or [])])
            self.assertEqual(ex_g.canceled, ["OID_STEP_IN_1"])
            self.assertEqual(res_g.get("actions", [{}])[0].get("reason"), "TTL_EXPIRED")

            # Veto (h): Cross-track same-side confirming signal in fresh_sigs_by_mid MUST NOT renew T4G OR block T4G ADVERSE_EDGE_DECAY
            p_cross = td / "cross_sig.jsonl"
            p_cross.write_text(
                json.dumps({
                    "source": "BARBELL",
                    "track_id": "T7F_SPORTS_INPLAY_LIVE",
                    "signal_id": "sig_cross_t7f",
                    "emitted_ts": now_ts - 10.0,
                    "market_id": "7676436",
                    "condition_id": "0x" + "dd" * 32,
                    "side": "NO",
                    "token_id": "TOK_7676436_N",
                    "execution_mode": "POST_ONLY_MAKER",
                    "limit_px": 0.72,
                    "p_side_model": 0.80,
                    "ttl_sec": 300.0,
                }) + "\n",
                encoding="utf-8",
            )
            fp_path = _write_fp(0.2750, now_ts - 5.0, "T4G_ESPORTS_BO3_MATH_RV")  # own-track edge decayed to 50 bps
            harv_h, ex_h, _ = _make_harvester_stub(td, now_ts=now_ts, quotes={"7676436": _base_quote()})
            harv_h._riskless_boxes_cfg["graduated_wave1_allowed_barbell_tracks"] = list(
                set(harv_h._riskless_boxes_cfg.get("graduated_wave1_allowed_barbell_tracks") or []) | {"T7F_SPORTS_INPLAY_LIVE"}
            )
            res_h = step_v14_graduated_tournament_orchestrator(
                harv_h, now_ts=now_ts, barbell_signals_path=p_cross, directional_signals_path=p_empty, fair_probs_path=fp_path,
            )
            self.assertEqual(ex_h.canceled, ["OID_STEP_IN_1"])
            self.assertEqual(res_h.get("actions", [{}])[0].get("reason"), "ADVERSE_EDGE_DECAY")

            # Veto (i): Stale same-track confirming signal (-90s) + fresher own-track fair_probs (-5s) decayed -> cancels ADVERSE_EDGE_DECAY
            p_stale_t4g = td / "stale_t4g.jsonl"
            p_stale_t4g.write_text(
                json.dumps({
                    "source": "BARBELL",
                    "track_id": "T4G_ESPORTS_BO3_MATH_RV",
                    "signal_id": "sig_old_t4g",
                    "emitted_ts": now_ts - 90.0,
                    "market_id": "7676436",
                    "condition_id": "0x" + "dd" * 32,
                    "side": "NO",
                    "token_id": "TOK_7676436_N",
                    "execution_mode": "POST_ONLY_MAKER",
                    "limit_px": 0.72,
                    "p_side_model": 0.78,
                    "ttl_sec": 300.0,
                }) + "\n",
                encoding="utf-8",
            )
            fp_path = _write_fp(0.2750, now_ts - 5.0, "T4G_ESPORTS_BO3_MATH_RV")
            harv_i, ex_i, _ = _make_harvester_stub(td, now_ts=now_ts, quotes={"7676436": _base_quote(quoted_ts=now_ts - 120.0)})
            res_i = step_v14_graduated_tournament_orchestrator(
                harv_i, now_ts=now_ts, barbell_signals_path=p_stale_t4g, directional_signals_path=p_empty, fair_probs_path=fp_path,
            )
            self.assertEqual(ex_i.canceled, ["OID_STEP_IN_1"])
            self.assertEqual(res_i.get("actions", [{}])[0].get("reason"), "ADVERSE_EDGE_DECAY")

            # Veto (j): Pre-quote fair_probs (ts = quoted_ts - 200s, still < 300s old) MUST NOT kill OR renew newer quote;
            # also verify explicit `first_quoted_ts=None` backfills to `quoted_ts` cleanly instead of breaking!
            fp_path = _write_fp(0.2750, now_ts - 250.0, "T4G_ESPORTS_BO3_MATH_RV")  # before quoted_ts = now_ts - 60s
            q_none_fq = _base_quote(quoted_ts=now_ts - 60.0)
            q_none_fq["first_quoted_ts"] = None  # type: ignore[assignment]
            harv_j, ex_j, _ = _make_harvester_stub(td, now_ts=now_ts, quotes={"7676436": q_none_fq})
            res_j = step_v14_graduated_tournament_orchestrator(
                harv_j, now_ts=now_ts, barbell_signals_path=p_empty, directional_signals_path=p_empty, fair_probs_path=fp_path,
            )
            self.assertEqual(ex_j.canceled, [])
            self.assertEqual(res_j.get("actions"), [])
            self.assertAlmostEqual(harv_j._grad_tourn_active_quotes["7676436"]["first_quoted_ts"], now_ts - 60.0, places=2)


if __name__ == "__main__":
    unittest.main()
