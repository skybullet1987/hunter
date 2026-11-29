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

import tests  # noqa: F401

import src.polymarket_research.polymarket_live_executor as exec_mod
import src.polymarket_research.polymarket_live_harvester as harv_mod
from src.polymarket_research.polymarket_live_executor import (
    PolymarketLiveExecutor,
    is_clob_400_rejection,
)
from src.polymarket_research.polymarket_live_harvester import (
    PolymarketLiveHarvester,
    position_may_post_new_maker_exit,
)
from src.polymarket_research.polymarket_ws_streams import (
    PolymarketClobMarketWsTracker,
    PolymarketShardedClobMarketWsTracker,
)
from src.polymarket_research.riskless_protocol_v2_expansion import (
    eval_ws_c1_complete_set_impl,
    is_torn_binary_complement_book_pair,
    register_c1_ws_pair_impl,
    scan_shm_c1_pairs_impl,
)


def _make_unmocked_live_harvester(td: Path) -> PolymarketLiveHarvester:
    state_fp = td / "state.json"
    with mock.patch.object(harv_mod, "DATA_DIR", td), mock.patch.object(harv_mod, "STATE_FILE", state_fp):
        hv = PolymarketLiveHarvester(dry_run=True)
    hv.dry_run = False
    hv.state_file = state_fp
    hv.trades_log = td / "trades.jsonl"
    hv._last_known_collateral = 48.74
    hv.live_bankroll = 48.74
    hv._shm_dir = str(td)
    hv.executor.dry_run = False
    hv.executor.auth_mode = "AUTHENTICATED_L2"
    hv.executor.is_authenticated = True
    hv.executor.client = types.SimpleNamespace(
        host="https://clob.polymarket.com",
        get_order=lambda _oid: None,
    )
    return hv


class TestV64C1Pair6997741ForensicFixes(unittest.IsolatedAsyncioTestCase):
    def test_01_bug1_torn_sharded_ws_and_shm_binary_books_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            hv = _make_unmocked_live_harvester(td_p)
            now_f = time.time()
            tok_yes = "75827227196859789624518432350222668167486049880431887328955196163700018155320"
            tok_no = "79203121417408214711103594820471474679438661918442600083607312808046464271892"
            reg_ok = register_c1_ws_pair_impl(
                hv,
                {
                    "leg_a_token_id": tok_yes,
                    "leg_b_token_id": tok_no,
                    "leg_a_market_id": "6997741",
                    "leg_b_market_id": "6997741",
                    "leg_a_condition_id": "0x" + "a" * 64,
                    "asset": "XAG",
                    "expiry_ts": now_f + 750.0,
                    "fee_rate_market": 0.0,
                    "leg_a_neg_risk": False,
                },
                now_ts=now_f,
            )
            self.assertTrue(reg_ok)

            # Exact C1_PAIR_6997741 torn snapshot across two WS shards:
            # YES moved to ask=0.61/bid=0.59 on Shard 0 while NO still sat at stale ask=0.37/bid=0.35 on Shard 1.
            bk_yes_new = {
                "bids": [{"price": "0.5900", "size": "15.0"}],
                "asks": [{"price": "0.6100", "size": "15.0"}],
                "rx_mono": 100.120,
            }
            bk_no_stale = {
                "bids": [{"price": "0.3500", "size": "15.0"}],
                "asks": [{"price": "0.3700", "size": "15.0"}],
                "rx_mono": 100.010,
            }
            self.assertTrue(is_torn_binary_complement_book_pair(bk_yes_new, bk_no_stale, neg_risk=False))
            self.assertIsNone(
                eval_ws_c1_complete_set_impl(hv, tok_yes, bk_tok=bk_yes_new, bk_other=bk_no_stale, now_ts=now_f)
            )

            # Even if rx_mono happened within 1ms across shards, mirror violation (0.61 + 0.35 = 0.96 < 0.985) vetoes!
            bk_no_same_ts_torn = dict(bk_no_stale, rx_mono=100.119)
            self.assertTrue(
                is_torn_binary_complement_book_pair(bk_yes_new, bk_no_same_ts_torn, neg_risk=False, check_mirror_parity=True)
            )
            self.assertIsNone(
                eval_ws_c1_complete_set_impl(hv, tok_yes, bk_tok=bk_yes_new, bk_other=bk_no_same_ts_torn, now_ts=now_f)
            )

            # Real PolymarketClobMarketWsTracker stamps rx_mono; _get_d1_books_from_ws refuses sharded WS for single-condition binary
            ws_pool = PolymarketShardedClobMarketWsTracker(num_shards=2)
            ws_pool.set_desired_tokens([tok_yes, tok_no])
            ws_pool.seed_book(tok_yes, bk_yes_new)
            ws_pool.seed_book(tok_no, bk_no_stale)
            got_ws = ws_pool.get_book(tok_yes, max_age_sec=2.0)
            self.assertIsNotNone(got_ws)
            assert got_ws is not None
            self.assertIn("rx_mono", got_ws)
            hv._pos_market_ws = ws_pool
            self.assertEqual(
                hv._get_d1_books_from_ws(
                    {"leg_a_neg_risk": False, "leg_b_neg_risk": False},
                    tok_yes,
                    tok_no,
                    tok_no,
                    tok_yes,
                    need_sep_opp=False,
                    custom_book_fn=False,
                ),
                (None, None, None, None),
            )

            # Torn SHM age_book_ms skew (>50ms) is also skipped
            (td_p / "pm_fast_tick_XAG.json").write_text(
                json.dumps(
                    {
                        "timestamp_unix": now_f,
                        "asset": "XAG",
                        "markets": {
                            "6997741": {
                                "market_id": "6997741",
                                "condition_id": "0x" + "a" * 64,
                                "asset": "XAG",
                                "horizon": "15m",
                                "expiry_ts": now_f + 750.0,
                                "neg_risk": False,
                                "fee_rate_market": 0.0,
                                "UP": {
                                    "token_id": tok_yes,
                                    "age_book_ms": 12.0,
                                    "raw_top_bids": [[0.59, 20.0]],
                                    "raw_top_asks": [[0.61, 20.0]],
                                },
                                "DOWN": {
                                    "token_id": tok_no,
                                    "age_book_ms": 480.0,
                                    "raw_top_bids": [[0.35, 20.0]],
                                    "raw_top_asks": [[0.37, 20.0]],
                                },
                            }
                        },
                    }
                ),
                encoding="utf-8",
            )
            self.assertEqual(scan_shm_c1_pairs_impl(hv, now_ts=now_f), 0)

    async def test_02_bug2_batch_fok_kill_with_order_id_triggers_immediate_unwind(self) -> None:
        # Exact Polymarket batch FOK kill shape: carries BOTH precomputed orderID AND FOK kill errorMsg!
        killed_fok_resp = {
            "errorMsg": "order couldn't be fully filled. FOK orders are fully filled or killed.",
            "orderID": "0x1352004211770a0a8980f77f1b85705fb7430cd738e6f628c85a7938b8da4523",
            "takingAmount": "",
            "makingAmount": "",
            "status": "",
            "success": False,
        }
        filled_fok_resp = {
            "errorMsg": "",
            "orderID": "0x9c5f46bf7ab63967117ef59a0f837f777d2482a7f6e802879fe4b20dbc88a1f0",
            "takingAmount": "5.081966",
            "makingAmount": "3.100000",
            "status": "MATCHED",
            "success": True,
        }
        self.assertTrue(is_clob_400_rejection(None, killed_fok_resp))
        self.assertFalse(is_clob_400_rejection(None, filled_fok_resp))
        self.assertTrue(PolymarketLiveExecutor._is_deterministic_fok_rejection_resp(killed_fok_resp))
        self.assertFalse(PolymarketLiveExecutor._is_deterministic_fok_rejection_resp(filled_fok_resp))
        # Genuine gateway ambiguity MUST still fail closed (False -> UNKNOWN)
        self.assertFalse(
            PolymarketLiveExecutor._is_deterministic_fok_rejection_resp(
                {"errorMsg": "upstream gateway timeout", "orderID": "0xdeadbeef", "status": ""}
            )
        )

        ex = PolymarketLiveExecutor(dry_run=True)
        ex.dry_run = False
        ex.auth_mode = "AUTHENTICATED_L2"
        ex.is_authenticated = True
        ex.client = mock.MagicMock()
        ex.client.host = "https://clob.polymarket.com"
        ex.client._mock_children = None
        ex.client.creds = object()
        ex._async_http_client = object()
        ex._can_use_native_async_post_order = mock.MagicMock(return_value=True)
        ex._tick_size_cache.update({"tok_no": 0.01, "tok_yes": 0.01})
        ex._neg_risk_cache.update({"tok_no": False, "tok_yes": False})
        ex._encode_fast_l2_request = mock.MagicMock(return_value=({"H": "1"}, b"{}"))
        ex._serialize_signed_order_payload = mock.MagicMock(return_value={"order": {}})
        ex._sign_atomic_dominance_box_legs = mock.MagicMock(return_value=("s_no", "s_yes"))
        ex._exec_hot_async_post = mock.AsyncMock(return_value=([killed_fok_resp, filled_fok_resp], None, 1.0))
        ex._unwind_atomic_box_leg_sync = mock.MagicMock(
            return_value=(
                {"success": True, "matched_size": 5.081966, "taking_amount": 3.04918, "fee_usd": 0.0, "outcome_unknown": False},
                {
                    "token_id": "tok_yes",
                    "label": "YES",
                    "price": 0.61,
                    "matched_shares": 5.081966,
                    "unwound_shares": 5.081966,
                    "residual_shares": 0.0,
                    "orderID": filled_fok_resp["orderID"],
                    "raw": filled_fok_resp,
                    "unwind_outcome_unknown": False,
                },
            )
        )
        with mock.patch.object(exec_mod, "OrderArgsV2", object()), \
             mock.patch.object(exec_mod, "OrderType", types.SimpleNamespace(FOK="FOK")), \
             mock.patch.object(ex, "_can_batch_post_dominance_box", return_value=True):
            res = await ex.execute_atomic_dominance_box_async(
                "C1_PAIR_6997741",
                "tok_no",
                "NO",
                0.37,
                "tok_yes",
                "YES",
                0.61,
                5.08,
                max_box_cost_net=0.99,
                fee_rate=0.0,
                fee_rate_a=0.0,
                fee_rate_b=0.0,
                parallel_dispatch=True,
                leg_a_pre_balance=0.0,
                leg_b_pre_balance=0.0,
            )
        self.assertFalse(res["success"])
        self.assertEqual(res["stage"], "LEG_1_REJECTED_LEG_2_UNWOUND")
        self.assertFalse(res["outcome_unknown"])
        self.assertTrue(res["legged_out"])
        ex._unwind_atomic_box_leg_sync.assert_called_once()

    def test_03_bug3_unknown_box_blocks_099_maker_exit_fast_reconciles_fok_and_preserves_sleeve(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            hv = _make_unmocked_live_harvester(Path(td))
            hv.save_state = mock.MagicMock()
            hv._wallet_token_balance = mock.MagicMock(return_value=(0.0, hv.ONCHAIN_SOURCE))
            hv._fetch_entry_evidence = mock.MagicMock(
                return_value={"fills": [], "shares": 0.0, "cash": 0.0, "trade_ids": [], "transactions_hashes": [], "order_ids": [], "fill_ids": []}
            )

            cand = {
                "box_type": "C1_BINARY_COMPLETE_SET",
                "sleeve_source": "ZEROFEE1_C1_COMPLETE_SET",
                "asset": "XAG",
                "shares": 5.08,
                "expiry_ts": time.time() + 600.0,
                "leg_a_token_id": "tok_no",
                "leg_b_token_id": "tok_yes",
                "leg_a_market_id": "6997741",
                "leg_b_market_id": "6997741",
                "leg_a_side": "NO",
                "leg_b_side": "YES",
                "leg_a_limit_price": 0.37,
                "leg_b_limit_price": 0.61,
            }
            res_unk = {
                "leg_1_token_id": "tok_no",
                "leg_1_order_id": "0x135200",
                "leg_2_token_id": "tok_yes",
                "leg_2_order_id": "0x9c5f46",
            }
            hv._register_unknown_d1_box_legs("C1_PAIR_6997741", cand, res_unk, 0.0, 0.0)
            u1 = hv.active_positions["C1_PAIR_6997741_UNK_1"]
            u2 = hv.active_positions["C1_PAIR_6997741_UNK_2"]
            self.assertEqual(u1["sleeve"], "ZEROFEE1_C1_COMPLETE_SET")
            self.assertEqual(u2["sleeve"], "ZEROFEE1_C1_COMPLETE_SET")
            self.assertEqual(u1["entry_order_type"], "FOK")

            # Step 1: Leg 2 (YES) arrives first while Leg 1 (NO) is still ENTRY_OUTCOME_UNKNOWN.
            # Survivor MUST stay gated in AWAITING_PARTNER_ENTRY_RECONCILIATION (NEVER post a $0.99 Maker exit!).
            with mock.patch.object(
                hv,
                "_classify_entry",
                return_value={"verdict": "ARRIVED", "balance": 5.08, "source": hv.ONCHAIN_SOURCE, "delta": 5.08, "evidence": None},
            ):
                self.assertTrue(hv._resolve_unknown_entry("C1_PAIR_6997741_UNK_2", u2))
            self.assertEqual(u2["exit_order_status"], "AWAITING_PARTNER_ENTRY_RECONCILIATION")
            self.assertFalse(position_may_post_new_maker_exit(u2))

            # Step 2: Killed FOK Leg 1 (`client.get_order -> None` without error, 0 fills, 0 delta) resolves in >=2.5s (not 60s!).
            u1["submitted_at_ts"] = time.time() - 3.0
            self.assertTrue(hv._resolve_unknown_entry("C1_PAIR_6997741_UNK_1", u1))
            self.assertNotIn("C1_PAIR_6997741_UNK_1", hv.active_positions)
            self.assertEqual(hv.closed_positions[-1]["non_execution_proof"], "FOK_ORDER_ABSENT_AND_ZERO_FILL")
            self.assertFalse(u2["is_dominance_box"])
            self.assertTrue(u2["is_legged_out_residual"])
            self.assertEqual(u2["exit_order_status"], "UNWIND_RETRY_REQUIRED")


_PM_DATA_ISO = None


def setUpModule() -> None:
    global _PM_DATA_ISO
    import tests as _tests_pkg

    _PM_DATA_ISO = _tests_pkg.PolymarketDataIsolation().enter()


def tearDownModule() -> None:
    global _PM_DATA_ISO
    if _PM_DATA_ISO is not None:
        _PM_DATA_ISO.exit()
        _PM_DATA_ISO = None


if __name__ == "__main__":
    unittest.main()
