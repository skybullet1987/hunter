"""
Regression tests for PCL-123:
  1. `_find_cross_date_same_strike_conflicts` exempts unsellable partial-TP dust stubs
     (`< MIN_ORDER_SHARES - 1e-9` and `<= $2.50` cost basis) on settled-in-wallet held positions
     while blocking real `>= MIN_ORDER_SHARES` positions, pending settlement fills, and resting quotes,
     and keeping Scenario Wall dollar accounting intact.
  2. `eval_sll_fresh_book_and_peg` & `_repost_outbid_bond1` preserve verified `0.001`
     outbid repegs when competing sub-cent L1 flickers between cancel & repost, while
     blocking integer-grid `0.95->0.96` stale-CDN poisoning and respecting CLOB-400 pins.
"""

from __future__ import annotations

import asyncio
import json
import pathlib
import sys
import tempfile
import time
import types
import unittest
from unittest.mock import patch

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
import tests  # noqa: E402, F401

import src.polymarket_research.polymarket_live_harvester as plh
from src.polymarket_research.graduated_tournament_live_executor import (
    _find_cross_date_same_strike_conflicts,
    step_v14_graduated_tournament_orchestrator,
)
from src.polymarket_research.riskless_protocol_v2_expansion import eval_sll_fresh_book_and_peg


class TestPCL123DustStrikeAndSubcentRepegFixes(unittest.TestCase):
    def test_01_cross_date_same_strike_exempts_unsellable_dust_only_and_keeps_scenario_wall(self) -> None:
        now_f = 1_800_000_000.0
        harv = types.SimpleNamespace(
            active_positions={
                "GTRN_7580430_1": {
                    "slot_id": "GTRN_7580430_1",
                    "market_id": "7580430",
                    "box_type": "GRADUATED_TOURNAMENT",
                    "asset": "BTC",
                    "strike": 48000.0,
                    "side": "YES",
                    "question": "Will the price of Bitcoin be above $48,000 on December 11?",
                    "shares": 0.89,
                    "remaining_shares": 0.89,
                    "cost_usd": 0.3649,
                    "remaining_cost_basis": 0.3649,
                    "status": "POSITION_CONFIRMED",
                }
            },
            pending_entry_intents={},
            _grad_tourn_open_positions={
                "7580430": {
                    "slot_id": "GTRN_7580430_1",
                    "market_id": "7580430",
                    "asset": "BTC",
                    "strike": 48000.0,
                    "side": "YES",
                    "question": "Will the price of Bitcoin be above $48,000 on December 11?",
                    "shares": 0.89,
                    "remaining_shares": 0.89,
                    "cost_usd": 0.3649,
                    "remaining_cost_basis": 0.3649,
                    "status": "POSITION_CONFIRMED",
                }
            },
            _grad_tourn_active_quotes={},
        )
        cand_key = ("BTC", 48000.0, 0.0, False, "YES")
        self.assertEqual(
            _find_cross_date_same_strike_conflicts(
                harv,
                harv._grad_tourn_open_positions,
                harv._grad_tourn_active_quotes,
                cand_key,
                exclude_mid="7561371",
            ),
            [],
        )

        # Real >= MIN_ORDER_SHARES held position MUST still conflict
        harv._grad_tourn_open_positions["7580430"]["remaining_shares"] = 5.0
        harv._grad_tourn_open_positions["7580430"]["remaining_cost_basis"] = 2.05
        self.assertEqual(
            _find_cross_date_same_strike_conflicts(
                harv,
                harv._grad_tourn_open_positions,
                harv._grad_tourn_active_quotes,
                cand_key,
                exclude_mid="7561371",
            ),
            ["7580430"],
        )

        # MATCHED_PENDING_SETTLEMENT <5sh MUST still conflict
        harv._grad_tourn_open_positions["7580430"]["remaining_shares"] = 2.0
        harv._grad_tourn_open_positions["7580430"]["remaining_cost_basis"] = 0.80
        harv._grad_tourn_open_positions["7580430"]["status"] = "MATCHED_PENDING_SETTLEMENT"
        self.assertEqual(
            _find_cross_date_same_strike_conflicts(
                harv,
                harv._grad_tourn_open_positions,
                harv._grad_tourn_active_quotes,
                cand_key,
                exclude_mid="7561371",
            ),
            ["7580430"],
        )
        harv._grad_tourn_open_positions["7580430"]["status"] = "POSITION_CONFIRMED"

        # Even <5 shares with > $2.50 cost basis MUST still conflict
        harv._grad_tourn_open_positions["7580430"]["remaining_shares"] = 4.0
        harv._grad_tourn_open_positions["7580430"]["remaining_cost_basis"] = 3.60
        harv.active_positions["GTRN_7580430_1"]["remaining_shares"] = 4.0
        harv.active_positions["GTRN_7580430_1"]["remaining_cost_basis"] = 3.60
        self.assertEqual(
            _find_cross_date_same_strike_conflicts(
                harv,
                harv._grad_tourn_open_positions,
                harv._grad_tourn_active_quotes,
                cand_key,
                exclude_mid="7561371",
            ),
            ["7580430"],
        )

        # Resting quotes MUST NEVER be exempted even if shares/cost look tiny
        harv._grad_tourn_open_positions.clear()
        harv.active_positions.clear()
        harv._grad_tourn_active_quotes["7580430"] = {
            "market_id": "7580430",
            "asset": "BTC",
            "strike": 48000.0,
            "side": "YES",
            "question": "Will the price of Bitcoin be above $48,000 on December 11?",
            "shares": 1.0,
            "cost_usd": 0.40,
        }
        self.assertEqual(
            _find_cross_date_same_strike_conflicts(
                harv,
                harv._grad_tourn_open_positions,
                harv._grad_tourn_active_quotes,
                cand_key,
                exclude_mid="7561371",
            ),
            ["7580430"],
        )

        # End-to-end orchestrator check: 0.89sh / $0.3649 dust no longer fires CROSS_DATE_SAME_STRIKE_CAP
        sig = {
            "source": "BARBELL",
            "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "signal_id": "sig_7561371_e2e",
            "emitted_ts": now_f,
            "market_id": "7561371",
            "condition_id": "0x" + "75" * 32,
            "event_id": "1501350",
            "question": "Will the price of Bitcoin be above $48,000 on December 10?",
            "side": "YES",
            "token_id": "tok_7561371",
            "factor_key": "DER_SKEW:BTC",
            "p_side_model": 0.75,
            "limit_px": 0.68,
            "execution_mode": "POST_ONLY_MAKER",
            "end_ts": now_f + 3600.0 * 14.0,
            "suggested_notional_usd": 7.50,
            "_override_book": {"bids": [{"price": "0.68", "size": "50"}], "asks": [{"price": "0.70", "size": "50"}], "_ws_ts": now_f},
        }
        ex_mock = types.SimpleNamespace(
            post_maker_entry=lambda *a, **kw: {"success": False, "dry_run_check": True},
            post_maker_entry_order=lambda *a, **kw: {"success": True, "orderID": "0xmock_q1", "shares": 10},
        )
        harv_e2e = types.SimpleNamespace(
            dry_run=True,
            live_bankroll=160.0,
            total_account_equity=160.0,
            executor=ex_mock,
            _riskless_boxes_cfg={
                "single_leg_post_clinch_only_mode": False,
                "enable_barbell_graduated_live": True,
                "barbell_graduated_tracks": ["T4C_MIDRANGE_DERIBIT_IV_SKEW"],
                "graduated_wave1_allowed_barbell_tracks": ["T4C_MIDRANGE_DERIBIT_IV_SKEW"],
            },
            closed_positions=[],
            active_positions={
                "GTRN_7580430_1": {
                    "slot_id": "GTRN_7580430_1",
                    "market_id": "7580430",
                    "condition_id": "0x" + "80" * 32,
                    "event_id": "1506984",
                    "box_type": "GRADUATED_TOURNAMENT",
                    "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                    "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
                    "source": "BARBELL",
                    "asset": "BTC",
                    "strike": 48000.0,
                    "side": "YES",
                    "token_id": "tok_7580430",
                    "question": "Will the price of Bitcoin be above $48,000 on December 11?",
                    "entry_px": 0.41,
                    "shares": 0.89,
                    "remaining_shares": 0.89,
                    "cost_usd": 0.3649,
                    "remaining_cost_basis": 0.3649,
                    "entry_ts": now_f - 1000.0,
                    "end_ts": now_f + 3600.0 * 38.0,
                    "status": "POSITION_CONFIRMED",
                }
            },
            pending_entry_intents={},
            _grad_tourn_hydrated=True,
            _grad_tourn_open_positions={},
            _grad_tourn_active_quotes={},
            _grad_tourn_seen_signal_ids={},
            _grad_tourn_last_state_save_ts=now_f,
            _ws_books={},
            _books_by_token={},
            _save_state=lambda: None,
        )
        harv_e2e._grad_tourn_open_positions["7580430"] = dict(harv_e2e.active_positions["GTRN_7580430_1"])
        _mf_open = lambda m: {"closed": False, "umaResolutionStatus": ""} if str(m) in {"7580430", "7611457", "7561371"} else None
        res = step_v14_graduated_tournament_orchestrator(harv_e2e, now_ts=now_f, signals_override=[sig], meta_fetcher=_mf_open)
        self.assertFalse(
            any(a.get("action") == "CROSS_DATE_SAME_STRIKE_CAP" for a in (res.get("actions") or [])),
            res,
        )

        # Scenario Wall accounting check: $0.3649 dust MUST still count toward CRYPTO_BETA:UP cap
        harv_e2e._grad_tourn_active_quotes.clear()
        harv_e2e.pending_entry_intents.clear()
        harv_e2e._grad_tourn_seen_signal_ids.clear()
        harv_e2e.active_positions["GTRN_7611457_BIG"] = {
            "slot_id": "GTRN_7611457_BIG",
            "market_id": "7611457",
            "condition_id": "0x" + "61" * 32,
            "event_id": "EV_61",
            "box_type": "GRADUATED_TOURNAMENT",
            "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "live_sleeve": "BARBELL_T4C_DERIBIT_SKEW",
            "source": "BARBELL",
            "asset": "BTC",
            "strike": 50000.0,
            "side": "YES",
            "token_id": "tok_7611457",
            "question": "Will the price of Bitcoin be above $50,000 on December 14?",
            "entry_px": 0.50,
            "shares": 47.5,
            "remaining_shares": 47.5,
            "cost_usd": 23.75,
            "remaining_cost_basis": 23.75,
            "entry_ts": now_f - 500.0,
            "end_ts": now_f + 3600.0 * 72.0,
            "status": "POSITION_CONFIRMED",
        }
        harv_e2e._grad_tourn_open_positions["7611457"] = dict(harv_e2e.active_positions["GTRN_7611457_BIG"])
        import logging

        sig2 = {**sig, "signal_id": "sig_7561371_wall_chk", "suggested_notional_usd": 5.0}
        with self.assertLogs(logging.getLogger("GraduatedTournamentLive"), level="INFO") as wall_cm:
            step_v14_graduated_tournament_orchestrator(harv_e2e, now_ts=now_f + 1.0, signals_override=[sig2], meta_fetcher=_mf_open)
        self.assertTrue(
            any("SCENARIO_WALL_CRYPTO_NET_DELTA_CAP:CRYPTO_BETA:UP:net=26.11/cap=25.60" in m for m in wall_cm.output),
            wall_cm.output,
        )

    def test_02_eval_sll_preserves_verified_subcent_outbid_repeg_without_downsnap(self) -> None:
        # Exact live repro of mkt=7709151: posted $0.9700, outbid at $0.9710 -> repeg target $0.9720.
        # In the fresh book 50ms later, $0.9710 momentarily pulled so L1 is back at $0.9700.
        bk_flicker = {
            "minimum_tick_size": "0.001",
            "bids": [{"price": "0.97", "size": "15"}],
            "asks": [{"price": "0.98", "size": "25"}],
        }
        bk_opp = {"bids": [{"price": "0.01", "size": "20"}], "asks": []}
        cand_repeg = {
            "sleeve_source": "SP2_NBA_ENDGAME_LOCK",
            "p_model": 0.999,
            "min_maker_edge": 0.002,
            "leg_a_tick_size": 0.001,
            "_subcent_outbid_verified": True,
        }
        veto, _cd, px_out, sh_out, tk_out = eval_sll_fresh_book_and_peg(
            bk_flicker, bk_opp, cand_repeg, 0.972, 0.85, 0.9965, 0.08, 12.0,
            0.001, True, True, False, False, 1, 350.0,
        )
        self.assertIsNone(veto)
        self.assertAlmostEqual(tk_out, 0.001, places=4)
        self.assertAlmostEqual(px_out, 0.972, places=4)
        self.assertGreaterEqual(sh_out, 5)

        # CLOB-400 pin MUST still override unconditionally to 0.01 even with _subcent_outbid_verified=True
        veto_p, _cdp, px_p, _shp, tk_p = eval_sll_fresh_book_and_peg(
            bk_flicker, bk_opp, cand_repeg, 0.972, 0.85, 0.9965, 0.08, 12.0,
            0.001, True, True, False, False, 1, 350.0, coarse_01_pinned=True,
        )
        self.assertIsNone(veto_p)
        self.assertAlmostEqual(tk_p, 0.01, places=4)
        self.assertAlmostEqual(px_p, 0.97, places=4)

        # Initial entry (repost_n_in=0, no _subcent_outbid_verified) on integer-grid >=0.96 book MUST keep 0.01 stale-CDN guard
        bk_stale_cdn = {"bids": [{"price": "0.99", "size": "50"}], "asks": [], "minimum_tick_size": "0.001"}
        veto_i, _cdi, px_i, _shi, tk_i = eval_sll_fresh_book_and_peg(
            bk_stale_cdn, {"bids": [{"price": "0.005", "size": "10"}], "asks": []},
            {"sleeve_source": "BOND1_UMA_RESOLUTION_CARRY", "p_model": 0.999, "min_maker_edge": 0.002},
            0.991, 0.94, 0.996, 0.05, 12.0, 0.001, True, True, False, False, 0, 350.0,
        )
        self.assertIsNone(veto_i)
        self.assertAlmostEqual(tk_i, 0.01, places=4)
        self.assertAlmostEqual(px_i, 0.99, places=4)

    def _run_repeg_scenario(self, book_fn, cand_extra=None, init_400_after_first=False):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = pathlib.Path(tmp)
            now_u = time.time()
            (tmp_p / "alpha124_shadow_state.json").write_text(
                json.dumps(
                    {
                        "updated_ts": now_u,
                        "updated_at_unix": now_u,
                        "by_sleeve": {
                            "BOND1_UMA_RESOLUTION_CARRY": {
                                "closed": 20,
                                "wins": 20,
                                "losses": 0,
                                "win_rate_pct": 100.0,
                                "realized_pnl_t1000_usd": 15.0,
                            },
                        },
                    }
                ),
                encoding="utf-8",
            )
            st_file = tmp_p / "harv_repeg_7709151.json"
            with patch.object(plh, "DATA_DIR", tmp_p), patch.object(plh, "STATE_FILE", st_file):
                h = plh.PolymarketLiveHarvester(dry_run=True)
                h.dry_run = False
                h._startup_reconciled = True
                h.holistic_v5_live_mode = True
                h.enforce_bond1_smart_queue = True
                h.risk_config = dict(h.risk_config or {}, bond1_book_poll_sec=0.04, bond1_buried_cancel_sec=0.05)
                h.executor.auth_mode = "LIVE"
                h._last_known_collateral = 75.01
                h.executor.get_collateral_balance = lambda: 75.01
                h._wallet_token_balance = lambda _tok: (0.0, h.ONCHAIN_SOURCE)

                class _HealthyUws:
                    fill_sequence = 0

                    def is_healthy(self, max_age_sec=25.0):
                        return True

                    async def wait_for_fill_or_timeout(self, timeout_sec, prev_seq=None):
                        await asyncio.sleep(min(timeout_sec, 0.02))
                        return self.fill_sequence

                    def get_order_snapshot(self, oid, max_age_sec=5.0):
                        return None

                h.executor._user_ws_cache = _HealthyUws()
                posted_prices = []
                spawned_cands = []
                spawned_bg = []
                _orig_spawn = h._spawn_live_maker_anchor_box_task

                def _track_spawn(cbox):
                    spawned_cands.append(dict(cbox))
                    ok = _orig_spawn(cbox)
                    for tk in getattr(h, "_maker_anchor_bg_tasks", set()):
                        if tk not in spawned_bg:
                            spawned_bg.append(tk)
                    return ok

                h._spawn_live_maker_anchor_box_task = _track_spawn

                canceled_oids = set()
                phase = {"posted": 0, "canceled": 0}

                def _book_wrap(_s, tok):
                    return book_fn(_s, tok, phase)

                def _cancel(_s, oid, **kw):
                    canceled_oids.add(str(oid))
                    phase["canceled"] += 1
                    if init_400_after_first:
                        h.executor._enforced_tick_override_until = {
                            "tok_7709151": (0.01, time.monotonic() + 300.0)
                        }
                    return {"is_canceled": True, "outcome": "CANCELED", "matched": 0.0}

                def _fill_sum(_s, oid, tok):
                    if str(oid) in canceled_oids:
                        return {"terminal": True, "resting": False, "matched": 0.0}
                    return {"terminal": False, "resting": True, "matched": 0.0, "status": "LIVE"}

                def _post_mkr(_s, token_id, price, notional_usd=0.0, **kw):
                    posted_prices.append(price)
                    phase["posted"] += 1
                    return {"success": True, "orderID": f"0xrp_{len(posted_prices)}", "price": price, "shares": 10}

                with (
                    patch.object(type(h.executor), "get_market_book", _book_wrap),
                    patch.object(type(h.executor), "post_maker_entry_order", _post_mkr),
                    patch.object(h.executor, "cancel_order", lambda oid, **kw: _cancel(h.executor, oid, **kw)),
                    patch.object(type(h.executor), "get_order_fill_summary", _fill_sum),
                ):
                    async def _drive() -> dict:
                        cand = {
                            "box_id": "MKR_LOCK1_LIVE_NCAAB_7709151",
                            "box_type": "SINGLE_LEG_MAKER_LOCK",
                            "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                            "dedupe_key": "DK_7709151",
                            "pair_dedupe_key": "PK_7709151",
                            "asset": "NCAAB",
                            "leg_a_market_id": "7709151",
                            "leg_a_condition_id": "0x" + "77" * 32,
                            "leg_a_token_id": "tok_7709151",
                            "leg_a_opp_token_id": "opp_7709151",
                            "leg_a_side": "YES",
                            "anchor_bid_px": 0.97,
                            "min_resting_bid": 0.94,
                            "max_box_cost_net": 0.996,
                            "min_maker_edge": 0.004,
                            "max_opp_bid": 0.01,
                            "p_model": 1.0,
                            "expiry_ts": now_u + 120.0,
                            "_dead_book_max_hold_sec": 1.5,
                            "_explicit_dead_book_hold": True,
                            "ts_unix": now_u,
                            **(cand_extra or {}),
                        }
                        res1 = await h.maybe_execute_graduated_single_leg_maker_lock(cand)
                        for t_rp in list(getattr(h, "_bond1_repost_bg_tasks", set())):
                            await t_rp
                        for _ in range(40):
                            if len(posted_prices) >= 2:
                                break
                            await asyncio.sleep(0.02)
                        h._shutdown_requested = True
                        for t_bg in list(spawned_bg):
                            if not t_bg.done():
                                t_bg.cancel()
                            try:
                                await t_bg
                            except BaseException:
                                pass
                        return res1

                    res1 = asyncio.run(asyncio.wait_for(_drive(), timeout=10.0))
                return res1, posted_prices, spawned_cands

    def test_03_repost_outbid_bond1_end_to_end_subcent_vs_coarse_and_c400(self) -> None:
        # 3a. True 0.001 market ($0.9700 -> outbid $0.9710 -> repeg $0.9720) with L1 flicker back to $0.9700
        call_a = {"bk": 0}

        def _bk_subcent(_s, tok, phase):
            if tok != "tok_7709151":
                return {"bids": [{"price": "0.005", "size": "50"}], "asks": []}
            call_a["bk"] += 1
            if phase["posted"] == 0:
                bids = [{"price": "0.969", "size": "5"}]
            elif phase["posted"] == 1 and phase["canceled"] == 0:
                bids = [{"price": "0.971", "size": "200"}, {"price": "0.97", "size": "5"}]
            else:
                bids = [{"price": "0.97", "size": "5"}]
            return {"bids": bids, "asks": [{"price": "0.99", "size": "80"}], "minimum_tick_size": "0.001"}

        res_a, prices_a, sp_a = self._run_repeg_scenario(_bk_subcent)
        self.assertEqual(res_a.get("reason"), "BOND1_OUTBID_REPEGGED")
        self.assertTrue(sp_a and sp_a[0].get("_subcent_outbid_verified"))
        self.assertEqual(len(prices_a), 2, f"prices_a={prices_a}")
        self.assertAlmostEqual(prices_a[0], 0.970, places=4)
        self.assertAlmostEqual(prices_a[1], 0.972, places=4)

        # 3b. Coarse 0.01-grid integer repeg (0.95 -> outbid 0.96 -> repeg 0.96) with stale CDN 0.001 MUST NOT set _subcent_outbid_verified!
        call_b = {"bk": 0}

        def _bk_coarse(_s, tok, phase):
            if tok != "tok_7709151":
                return {"bids": [{"price": "0.005", "size": "50"}], "asks": []}
            call_b["bk"] += 1
            if phase["posted"] == 0:
                bids = [{"price": "0.949", "size": "5"}]
            elif phase["posted"] == 1 and phase["canceled"] == 0:
                bids = [{"price": "0.96", "size": "200"}, {"price": "0.95", "size": "5"}]
            else:
                bids = [{"price": "0.95", "size": "5"}]
            return {"bids": bids, "asks": [{"price": "0.99", "size": "80"}], "minimum_tick_size": "0.001"}

        res_b, prices_b, sp_b = self._run_repeg_scenario(
            _bk_coarse, cand_extra={"anchor_bid_px": 0.95, "leg_a_tick_size": 0.001}
        )
        self.assertEqual(res_b.get("reason"), "BOND1_OUTBID_REPEGGED")
        self.assertTrue(sp_b and not sp_b[0].get("_subcent_outbid_verified"))
        self.assertAlmostEqual(prices_b[0], 0.95, places=4)

        # 3c. Active coarse override arriving before _repost_outbid_bond1 clears _subcent_outbid_verified & sets leg_a_tick_size=0.01
        call_c = {"bk": 0}

        def _bk_c400(_s, tok, phase):
            if tok != "tok_7709151":
                return {"bids": [{"price": "0.005", "size": "50"}], "asks": []}
            call_c["bk"] += 1
            if phase["posted"] == 0:
                bids = [{"price": "0.969", "size": "5"}]
            elif phase["posted"] == 1 and phase["canceled"] == 0:
                bids = [{"price": "0.971", "size": "200"}, {"price": "0.97", "size": "5"}]
            else:
                bids = [{"price": "0.97", "size": "5"}]
            return {"bids": bids, "asks": [{"price": "0.98", "size": "80"}], "minimum_tick_size": "0.001"}

        res_c, prices_c, sp_c = self._run_repeg_scenario(_bk_c400, init_400_after_first=True)
        self.assertEqual(res_c.get("reason"), "BOND1_OUTBID_REPEGGED")
        self.assertTrue(sp_c)
        self.assertFalse(bool(sp_c[0].get("_subcent_outbid_verified")))
        self.assertAlmostEqual(float(sp_c[0].get("leg_a_tick_size") or 0.0), 0.01, places=4)
        self.assertEqual(len(prices_c), 2)
        self.assertAlmostEqual(prices_c[1], 0.97, places=4)


if __name__ == "__main__":
    unittest.main()
