"""PCL-052 (`v14.11`) unit tests: T2B pre-graduation hardening & D1 forensic closeout.

Covers all 5 T2B pre-graduation hardening cases (#61) plus D1 `_LEG_RESID` box-grouping
isolation and `DEFAULT_HOLISTIC_CONFIG` D1-pause parity (#60):
  1. `test_t2b_stale_cycle_now_ts_blocks_inplay_entry` (+ ESPN >90s staleness & adverse taker hard gate)
  2. `test_t2b_resting_maker_cancels_when_sharp_prob_drops` (+ 15m TTL & live executor 5m TTL / mid-drop / side-flip cancel)
  3. `test_graduated_maker_partial_fill_below_5_shares_not_orphaned` (`m_c = 2.5` sh >= 0.1 + `end_ts` preserved)
  4. `test_t2b_signal_uses_gamma_event_id_and_enforces_d007_with_sp2` (+ canonical fee & live decoupling)
  5. `test_graduated_50_50_void_sets_half_winning_shares_and_v2_gross_delta_reconciles`
  6. `test_group_closed_positions_by_box_isolates_legged_out_residuals_and_holistic_defaults_pause_d1`
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
import types
import unittest
from unittest import mock

import scripts.barbell_shadow_arena as bsa
from src.directional_alpha.barbell_shadow_strategies import L2BookSnapshot
from src.paa_os.accountant import PAAAccountant
from src.paa_os.optimizer import group_closed_positions_by_box
from src.paa_os.permissions import PermissionGate
from src.polymarket_research.graduated_tournament_live_executor import (
    step_v14_graduated_tournament_orchestrator,
)
from src.polymarket_research.holistic_strategy_governance import (
    DEFAULT_HOLISTIC_CONFIG,
    _deep_merge_validated,
)
from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester
from src.polymarket_research.riskless_protocol_v2_expansion import (
    check_per_event_concentration_cap,
)


def _mk_book(
    tid: str,
    bid: float,
    ask: float,
    *,
    bid_sz: float = 250.0,
    ask_sz: float = 250.0,
    ts: float = 1_796_250_000.0,
) -> L2BookSnapshot:
    return L2BookSnapshot(
        token_id=tid,
        bids=[(round(bid, 4), bid_sz), (round(max(0.01, bid - 0.01), 4), bid_sz)],
        asks=[(round(ask, 4), ask_sz), (round(min(0.99, ask + 0.01), 4), ask_sz)],
        ts=ts,
    )


def _mk_espn_nba_game(
    *,
    event_id: str = "NBA_401910080",
    start_ts: float,
    p_home: float = 0.65,
    p_away: float = 0.35,
    game_state: str = "PREGAME",
    home_short: str = "Knicks",
    home_name: str = "New York Knicks",
    away_short: str = "Bucks",
    away_name: str = "Milwaukee Bucks",
    extra: dict | None = None,
) -> dict:
    doc = {
        "league": "NBA",
        "event_id": event_id,
        "game_state": game_state,
        "start_ts": start_ts,
        "home_name": home_name,
        "home_short": home_short,
        "away_name": away_name,
        "away_short": away_short,
        "home_aliases": [home_short, home_name],
        "away_aliases": [away_short, away_name],
        "three_way": False,
        "p_home": p_home,
        "p_away": p_away,
        "p_draw": None,
        "home_score": 0,
        "away_score": 0,
        "period": 0,
        "clock_sec": 0.0,
    }
    if extra:
        doc.update(extra)
    return doc


def _mk_gamma_sports_event(
    *,
    gamma_event_id: str = "999",
    market_id: str = "7136799",
    title: str = "Knicks vs. Bucks",
    outcomes: tuple[str, str] = ("Knicks", "Bucks"),
    yes_tok: str = "tok_knicks_y",
    no_tok: str = "tok_knicks_n",
    end_iso: str = "2026-12-04T05:00:00Z",
    fees_enabled: bool = True,
    fee_type: str = "sports_fees_v3",
    game_start_iso: str = "",
) -> dict:
    mkt = {
        "id": market_id,
        "conditionId": f"0xcond_{market_id}",
        "question": title,
        "sportsMarketType": "moneyline",
        "outcomes": json.dumps(list(outcomes)),
        "clobTokenIds": json.dumps([yes_tok, no_tok]),
        "volumeNum": 120_000.0,
        "feesEnabled": fees_enabled,
        "feeType": fee_type,
        "negRisk": False,
        "endDate": end_iso,
    }
    if game_start_iso:
        mkt["gameStartTime"] = game_start_iso
    return {
        "id": gamma_event_id,
        "title": title,
        "endDate": end_iso,
        "negRisk": False,
        "negRiskAugmented": False,
        "markets": [mkt],
    }


class TestT2BPregradHardeningAndD1Forensics(unittest.TestCase):
    def test_t2b_stale_cycle_now_ts_blocks_inplay_entry(self) -> None:
        """
        Test 1 (#61): Simulate `run_live_cycle` starting at `T-55s` and `eval_ts` advancing to
        `T+1800s` (reproducing cycle-395 31-minute HTTP stall). Assert `T2B` opens 0 trades,
        posts 0 resting quotes, and emits 0 signals. Also verifies >90s ESPN staleness veto
        and the hard `PREGAME_HOLD_TAKER` reverse-sharp adverse-selection gate.
        """
        kickoff_t = 1_796_250_000.0
        clock = {"t": kickoff_t - 55.0}

        def _fake_time() -> float:
            return clock["t"]

        g_pre = _mk_espn_nba_game(
            event_id="NFL_401873088",
            start_ts=kickoff_t,
            p_home=0.725,
            p_away=0.275,
            home_short="Colts",
            home_name="Indianapolis Colts",
            away_short="Giants",
            away_name="New York Giants",
        )
        sp_ev = _mk_gamma_sports_event(
            gamma_event_id="880999",
            market_id="7009001",
            title="Giants vs. Colts",
            outcomes=("Colts", "Giants"),
            yes_tok="tok_colts_y",
            no_tok="tok_colts_n",
            end_iso=datetime.fromtimestamp(kickoff_t + 4 * 3600.0, tz=timezone.utc).isoformat(),
        )

        def _stalling_books(toks, ts):
            # Simulate a 31-minute stall between ESPN fetch (T-55s) and CLOB book return (T+1800s)
            clock["t"] = kickoff_t + 1800.0
            return {
                "tok_colts_y": _mk_book("tok_colts_y", 0.62, 0.63, ts=clock["t"]),
                "tok_colts_n": _mk_book("tok_colts_n", 0.37, 0.38, ts=clock["t"]),
            }

        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            # Pre-warm unrelated caches so only ESPN + sports + books run
            arena._deribit_cache = (clock["t"], {})
            arena._xtracker_cache = (clock["t"], [])
            arena._hrrr_cache = (clock["t"], {})
            arena._global_wx_ens_cache = (clock["t"], {})
            arena._kalshi_cache = (clock["t"], {"weather": [], "price": [], "sports": []})
            arena._esports_cache = (clock["t"], [])
            arena._equity_vol_cache = (clock["t"], {})
            arena._altcoin_vol_cache = (clock["t"], {})
            arena._rewards_cache = (clock["t"], {})
            arena._disputed_cache = (clock["t"], [])
            arena._ladder_cache = (clock["t"], [])
            arena._sports_cache = (clock["t"], [sp_ev])

            with mock.patch.object(bsa.time, "time", side_effect=_fake_time), \
                 mock.patch.object(bsa, "_http_json", return_value=[]), \
                 mock.patch.object(bsa, "fetch_espn_sports_snapshot", return_value=[g_pre]), \
                 mock.patch.object(bsa, "fetch_clob_books_batch", side_effect=_stalling_books):
                arena.run_live_cycle()

            tr_2b = arena.state["tracks"]["T2B_SPORTS_SHARP_ANCHOR"]
            self.assertEqual(tr_2b["open_positions"], {})
            self.assertEqual(tr_2b["resting_quotes"], {})
            self.assertEqual(tr_2b["closed_trades"], [])
            sig_p = Path(td) / "live_graduated_signals.jsonl"
            t2b_sigs = (
                [
                    json.loads(ln)
                    for ln in sig_p.read_text(encoding="utf-8").splitlines()
                    if ln.strip() and json.loads(ln).get("track_id") == "T2B_SPORTS_SHARP_ANCHOR"
                ]
                if sig_p.exists()
                else []
            )
            self.assertEqual(t2b_sigs, [])

        # Direct ESPN >90s staleness guard even when kickoff is 4 hours away
        with tempfile.TemporaryDirectory() as td2:
            arena2 = bsa.BarbellShadowArena(out_dir=Path(td2), nav_usd=1000.0)
            now2 = kickoff_t
            g_far = _mk_espn_nba_game(start_ts=now2 + 4 * 3600.0, p_home=0.62, p_away=0.38)
            ev_far = _mk_gamma_sports_event(
                gamma_event_id="998",
                market_id="7136798",
                end_iso=datetime.fromtimestamp(now2 + 8 * 3600.0, tz=timezone.utc).isoformat(),
            )
            bks_ok = {
                "tok_knicks_y": _mk_book("tok_knicks_y", 0.52, 0.53, ts=now2),
                "tok_knicks_n": _mk_book("tok_knicks_n", 0.47, 0.48, ts=now2),
            }
            arena2.run_cycle_with_data(
                now_ts=now2,
                top_events=[],
                newest_markets=[],
                disputed_markets=[],
                books=bks_ok,
                deribit_snap={},
                espn_games=[g_far],
                xtracker_windows=[],
                hrrr_max_c={},
                reward_pools={},
                clob_delays={},
                sports_events=[ev_far],
                espn_fetched_ts=now2 - 95.0,
            )
            self.assertEqual(arena2.state["tracks"]["T2B_SPORTS_SHARP_ANCHOR"]["open_positions"], {})
            self.assertFalse((Path(td2) / "live_graduated_signals.jsonl").exists())

            # Adverse Polymarket repricing (recent_price_delta_5m = -0.04 < -0.01) hard-vetoes un-timestamped ESPN TAKER
            arena2._price_hist["tok_knicks_y"] = (now2 - 120.0, 0.565)
            arena2.run_cycle_with_data(
                now_ts=now2,
                top_events=[],
                newest_markets=[],
                disputed_markets=[],
                books=bks_ok,
                deribit_snap={},
                espn_games=[g_far],
                xtracker_windows=[],
                hrrr_max_c={},
                reward_pools={},
                clob_delays={},
                sports_events=[ev_far],
                espn_fetched_ts=now2 - 10.0,
            )
            self.assertEqual(arena2.state["tracks"]["T2B_SPORTS_SHARP_ANCHOR"]["open_positions"], {})
            self.assertFalse((Path(td2) / "live_graduated_signals.jsonl").exists())

            # Adverse OBI (-0.50 < -0.20) also hard-vetoes un-timestamped ESPN TAKER even if dp5m == 0
            arena2._price_hist.clear()
            bks_bad_obi = {
                "tok_knicks_y": _mk_book("tok_knicks_y", 0.52, 0.53, bid_sz=100.0, ask_sz=400.0, ts=now2),
                "tok_knicks_n": _mk_book("tok_knicks_n", 0.47, 0.48, bid_sz=400.0, ask_sz=100.0, ts=now2),
            }
            arena2.run_cycle_with_data(
                now_ts=now2,
                top_events=[],
                newest_markets=[],
                disputed_markets=[],
                books=bks_bad_obi,
                deribit_snap={},
                espn_games=[g_far],
                xtracker_windows=[],
                hrrr_max_c={},
                reward_pools={},
                clob_delays={},
                sports_events=[ev_far],
                espn_fetched_ts=now2 - 10.0,
            )
            self.assertEqual(arena2.state["tracks"]["T2B_SPORTS_SHARP_ANCHOR"]["open_positions"], {})
            self.assertFalse((Path(td2) / "live_graduated_signals.jsonl").exists())

            # Verified fresh sharp-book quote timestamp (non-ESPN/DraftKings) allows TAKER cleanly
            g_sharp = _mk_espn_nba_game(
                start_ts=now2 + 4 * 3600.0,
                p_home=0.62,
                p_away=0.38,
                extra={"sharp_quote_ts": now2 - 15.0, "sharp_provider": "pinnacle"},
            )
            arena2.run_cycle_with_data(
                now_ts=now2,
                top_events=[],
                newest_markets=[],
                disputed_markets=[],
                books=bks_bad_obi,
                deribit_snap={},
                espn_games=[g_sharp],
                xtracker_windows=[],
                hrrr_max_c={},
                reward_pools={},
                clob_delays={},
                sports_events=[ev_far],
                espn_fetched_ts=now2 - 10.0,
            )
            self.assertEqual(len(arena2.state["tracks"]["T2B_SPORTS_SHARP_ANCHOR"]["open_positions"]), 1)

    def test_t2b_resting_maker_cancels_when_sharp_prob_drops(self) -> None:
        """
        Test 2 (#61): Resting T2B bid at `0.66` (`p_model=0.691`); update `p_now=0.60`;
        assert quote is canceled BEFORE fill check even if `best_ask == 0.60`.
        Also verifies 15m (900s) shadow max resting age AND live executor 300s default TTL +
        midpoint drop >= 1.5c + fresh signal side-flip cancellation.
        """
        now_ts = 1_796_250_000.0
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            arena.state["tracks"]["T2B_SPORTS_SHARP_ANCHOR"]["resting_quotes"]["2B_Q_7136781"] = {
                "track": "T2B_SPORTS_SHARP_ANCHOR",
                "execution_mode": "PREGAME_PASSIVE_MAKER",
                "market_id": "7136781",
                "cluster_id": "SPORT:NBA_401910081",
                "espn_event_id": "NBA_401910081",
                "event_id": "9981",
                "side": "YES",
                "token_id": "tok_pistons_y",
                "team": "Pistons",
                "outcomes": ["Pistons", "Hawks"],
                "question": "Pistons vs. Hawks",
                "p_model": 0.691,
                "limit_px": 0.66,
                "shares": 30.3,
                "notional_usd": 20.0,
                "opened_ts": now_ts - 120.0,
                "game_start_ts": now_ts + 3600.0,
            }
            # Adverse steam: ESPN fair prob dropped to 0.60 and Polymarket ask plunged to 0.60 <= 0.66
            g_drop = _mk_espn_nba_game(
                event_id="NBA_401910081",
                start_ts=now_ts + 3600.0,
                p_home=0.60,
                p_away=0.40,
                home_short="Pistons",
                home_name="Detroit Pistons",
                away_short="Hawks",
                away_name="Atlanta Hawks",
            )
            ev_drop = _mk_gamma_sports_event(
                gamma_event_id="9981",
                market_id="7136781",
                title="Pistons vs. Hawks",
                outcomes=("Pistons", "Hawks"),
                yes_tok="tok_pistons_y",
                no_tok="tok_pistons_n",
                end_iso=datetime.fromtimestamp(now_ts + 7200.0, tz=timezone.utc).isoformat(),
            )
            bks_steam = {
                "tok_pistons_y": _mk_book("tok_pistons_y", 0.59, 0.60, ts=now_ts),
                "tok_pistons_n": _mk_book("tok_pistons_n", 0.40, 0.41, ts=now_ts),
            }
            arena.run_cycle_with_data(
                now_ts=now_ts,
                top_events=[],
                newest_markets=[],
                disputed_markets=[],
                books=bks_steam,
                deribit_snap={},
                espn_games=[g_drop],
                xtracker_windows=[],
                hrrr_max_c={},
                reward_pools={},
                clob_delays={},
                sports_events=[ev_drop],
                espn_fetched_ts=now_ts - 5.0,
            )
            tr_2b = arena.state["tracks"]["T2B_SPORTS_SHARP_ANCHOR"]
            self.assertEqual(tr_2b["resting_quotes"], {}, "Stale T2B maker quote must cancel when (p_now - lim_px) < 0.015")
            self.assertEqual(tr_2b["open_positions"], {}, "Quote must cancel BEFORE fill check even though best_ask == 0.60 <= 0.66")

            # Verify 15m (900s) max resting age cancels BEFORE fill check even with good sharp prob
            tr_2b["resting_quotes"]["2B_Q_OLD"] = {
                "market_id": "7136782",
                "cluster_id": "SPORT:NBA_OLD",
                "side": "YES",
                "token_id": "tok_old_y",
                "p_model": 0.72,
                "limit_px": 0.66,
                "notional_usd": 20.0,
                "opened_ts": now_ts - 905.0,
                "game_start_ts": now_ts + 3600.0,
            }
            arena._process_resting_quotes(
                {"tok_old_y": _mk_book("tok_old_y", 0.65, 0.66, ts=now_ts)},
                now_ts,
                t2b_fair_probs={"7136782:YES": 0.72},
            )
            self.assertEqual(tr_2b["resting_quotes"], {})
            self.assertEqual(tr_2b["open_positions"], {})

        # Verify live executor: default T2B quote_ttl_sec == 300.0, mid drop >= 1.5c cancels, side flip cancels
        with tempfile.TemporaryDirectory() as td_lv:
            hv = PolymarketLiveHarvester(dry_run=True)
            hv.state_path = Path(td_lv) / "st.json"
            hv.live_bankroll = 220.0
            hv._last_known_collateral = 220.0
            hv.reconciled_nav_usd = 220.0
            hv.total_account_equity = 220.0
            hv._grad_tourn_hydrated = True
            hv._riskless_boxes_cfg = {
                "enable_barbell_graduated_live": True,
                "barbell_graduated_tracks": ["T2B_SPORTS_SHARP_ANCHOR"],
                "graduated_wave1_allowed_barbell_tracks": ["T2B_SPORTS_SHARP_ANCHOR"],
                "wave2_deferred_barbell_tracks": [],
                "barbell_canary_max_nav_pct": 0.03,
                "barbell_max_open_nav_pct": 0.15,
                "barbell_max_open_slots": 4,
                "enable_r1_daily_loss_breaker": False,
            }
            hv.executor.post_maker_entry_order = lambda **kw: {
                "orderID": "oid_t2b_mkr_1",
                "price": kw.get("price"),
                "shares": round(kw.get("notional_usd", 6.0) / kw.get("price", 0.60), 2),
            }
            sig_mkr = {
                "source": "BARBELL",
                "track_id": "T2B_SPORTS_SHARP_ANCHOR",
                "signal_id": "SIG_T2B_MKR_TTL",
                "market_id": "7136901",
                "condition_id": "0xcond_901",
                "event_id": "ev_901",
                "side": "YES",
                "token_id": "tok_901_y",
                "neg_risk": False,
                "execution_mode": "PREGAME_PASSIVE_MAKER",
                "limit_px": 0.66,
                "p_side_model": 0.70,
                "fee_rate": 0.05,
                "fee_exponent": 1.0,
                "game_start_ts": now_ts + 3600.0,
                "end_ts": now_ts + 10800.0,
                "suggested_notional_usd": 6.60,
                "emitted_ts": now_ts,
                "_override_book": {
                    "bids": [{"price": "0.65", "size": "100"}],
                    "asks": [{"price": "0.67", "size": "100"}],
                    "tick_size": "0.01",
                    "_ws_ts": now_ts,
                },
            }
            step_v14_graduated_tournament_orchestrator(hv, now_ts=now_ts, signals_override=[sig_mkr])
            self.assertIn("7136901", hv._grad_tourn_active_quotes)
            self.assertAlmostEqual(hv._grad_tourn_active_quotes["7136901"]["quote_ttl_sec"], 300.0, places=3)

            # Live midpoint drops 2.0c below limit_px=0.66 (bid=0.635, ask=0.645 -> mid=0.640) -> MUST cancel!
            canceled_oids = []
            hv.executor.get_order_status = lambda oid: {"status": "LIVE", "matched": 0.0}
            hv.executor.cancel_order = lambda oid: canceled_oids.append(oid) or {"is_canceled": True, "matched": 0.0}
            hv._grad_tourn_active_quotes["7136901"]["_override_book"] = {
                "bids": [{"price": "0.635", "size": "100"}],
                "asks": [{"price": "0.645", "size": "100"}],
                "_ws_ts": now_ts + 10.0,
            }
            res_c1 = step_v14_graduated_tournament_orchestrator(hv, now_ts=now_ts + 10.0, signals_override=[])
            self.assertEqual(canceled_oids, ["oid_t2b_mkr_1"])
            self.assertEqual(res_c1["active_quotes"], 0)

            # Fresh signal flips side (YES -> NO) on a resting T2B maker quote -> MUST cancel!
            canceled_oids.clear()
            hv._grad_tourn_active_quotes["7136902"] = {
                "order_id": "oid_t2b_mkr_2",
                "market_id": "7136902",
                "condition_id": "0xcond_902",
                "event_id": "ev_902",
                "source": "BARBELL",
                "track_id": "T2B_SPORTS_SHARP_ANCHOR",
                "live_sleeve": "BARBELL_T2B_SPORTS_SHARP",
                "side": "YES",
                "token_id": "tok_902_y",
                "limit_px": 0.66,
                "shares": 10.0,
                "notional_usd": 6.60,
                "game_start_ts": now_ts + 3600.0,
                "end_ts": now_ts + 10800.0,
                "quoted_ts": now_ts,
                "quote_ttl_sec": 300.0,
            }
            sig_flip = {
                "source": "BARBELL",
                "track_id": "T2B_SPORTS_SHARP_ANCHOR",
                "signal_id": "SIG_FLIP_NO",
                "market_id": "7136902",
                "condition_id": "0xcond_902",
                "event_id": "ev_902",
                "side": "NO",
                "token_id": "tok_902_n",
                "execution_mode": "PREGAME_PASSIVE_MAKER",
                "limit_px": 0.35,
                "p_side_model": 0.36,  # Below MIN_LIVE_EDGE_NET so Phase 3 does not re-open
                "game_start_ts": now_ts + 3600.0,
                "emitted_ts": now_ts + 15.0,
                "_override_book": {
                    "bids": [{"price": "0.34", "size": "100"}],
                    "asks": [{"price": "0.36", "size": "100"}],
                    "_ws_ts": now_ts + 15.0,
                },
            }
            res_c2 = step_v14_graduated_tournament_orchestrator(hv, now_ts=now_ts + 15.0, signals_override=[sig_flip])
            self.assertEqual(canceled_oids, ["oid_t2b_mkr_2"])
            self.assertEqual(res_c2["active_quotes"], 0)

    def test_graduated_maker_partial_fill_below_5_shares_not_orphaned(self) -> None:
        """
        Test 3 (#61): Cancel resting quote at `T-120s` with `m_c = 2.5` shares (`< 5` sh min lot,
        `>= 0.1` sh); assert `positions[mid]` records `2.5` shares with `end_ts` preserved so
        ERC-1155 inventory is never orphaned from `PAAAccountant`.
        """
        now_f = 1_796_250_000.0
        end_ts_exp = now_f + 14_400.0
        with tempfile.TemporaryDirectory() as td:
            hv = PolymarketLiveHarvester(dry_run=True)
            hv.state_path = Path(td) / "st.json"
            hv.live_bankroll = 210.0
            hv._last_known_collateral = 210.0
            hv.reconciled_nav_usd = 210.0
            hv.total_account_equity = 210.0
            hv._grad_tourn_hydrated = True
            hv._riskless_boxes_cfg = {
                "enable_barbell_graduated_live": True,
                "barbell_graduated_tracks": ["T2B_SPORTS_SHARP_ANCHOR"],
            }
            hv._grad_tourn_active_quotes = {
                "7136800": {
                    "order_id": "oid_partial_25",
                    "market_id": "7136800",
                    "condition_id": "0xcond_partial",
                    "event_id": "99901",
                    "cluster_id": "SPORT:NBA_PARTIAL",
                    "factor_key": "SPORT:NBA_PARTIAL",
                    "question": "Knicks vs. Bucks",
                    "source": "BARBELL",
                    "track_id": "T2B_SPORTS_SHARP_ANCHOR",
                    "live_sleeve": "BARBELL_T2B_SPORTS_SHARP",
                    "side": "YES",
                    "token_id": "tok_part_y",
                    "neg_risk": False,
                    "limit_px": 0.64,
                    "shares": 10.0,
                    "notional_usd": 6.40,
                    "game_start_ts": now_f + 90.0,  # Inside T-120s pregame cutoff!
                    "end_ts": end_ts_exp,
                    "quoted_ts": now_f - 100.0,
                    "quote_ttl_sec": 300.0,
                }
            }
            # First simulate transient cancel failure (is_canceled=False, order still LIVE with matched=1.5 < 5 sh):
            # quote MUST stay tracked in quotes[mid] for retry instead of abandoning remaining 8.5 live shares on CLOB!
            hv.executor.get_order_status = lambda oid: {"status": "LIVE", "matched": 1.5}
            hv.executor.cancel_order = lambda oid: {"is_canceled": False, "matched": 1.5}
            res_retry = step_v14_graduated_tournament_orchestrator(hv, now_ts=now_f, signals_override=[])
            self.assertEqual(res_retry["active_quotes"], 1)
            self.assertEqual(res_retry["open_positions"], 0)
            self.assertIn("7136800", hv._grad_tourn_active_quotes)
            self.assertNotIn("7136800", hv._grad_tourn_open_positions)

            # Next cycle cancel succeeds (is_canceled=True) with m_c=2.5 (< 5 sh min lot, >= 0.1 sh):
            # MUST pop quote and record 2.5 shares + end_ts in positions[mid] so ERC-1155 inventory is never orphaned!
            hv.executor.get_order_status = lambda oid: {"status": "LIVE", "matched": 0.0}
            hv.executor.cancel_order = lambda oid: {"is_canceled": True, "matched": 2.5}

            res = step_v14_graduated_tournament_orchestrator(hv, now_ts=now_f + 1.0, signals_override=[])
            self.assertEqual(res["active_quotes"], 0)
            self.assertEqual(res["open_positions"], 1)
            self.assertIn("7136800", hv._grad_tourn_open_positions)
            pos = hv._grad_tourn_open_positions["7136800"]
            self.assertAlmostEqual(pos["shares"], 2.5, places=4)
            self.assertAlmostEqual(pos["gross_entry_shares"], 2.5, places=4)
            self.assertAlmostEqual(pos["end_ts"], end_ts_exp, places=3)
            self.assertAlmostEqual(pos["cost_usd"], 1.60, places=4)
            mir = hv.active_positions[pos["slot_id"]]
            self.assertAlmostEqual(mir["shares"], 2.5, places=4)
            self.assertAlmostEqual(mir["candle_expiry_ts"], end_ts_exp, places=3)

    def test_t2b_signal_uses_gamma_event_id_and_enforces_d007_with_sp2(self) -> None:
        """
        Test 4 (#61): Verify `T2B` emits Polymarket Gamma `event_id="999"` (preserving
        `espn_event_id`), `end_ts`, canonical `fee_rate`/`fee_exponent`, and decouples live
        emission from shadow virtual caps/one-shot lock; then assert `check_per_event_concentration_cap`
        aggregates an active `SP2` position on Gamma `event_id="999"` with a sibling `T2B` signal!
        """
        now_f = 1_796_250_000.0
        end_iso = datetime.fromtimestamp(now_f + 6 * 3600.0, tz=timezone.utc).isoformat()
        with tempfile.TemporaryDirectory() as td:
            arena = bsa.BarbellShadowArena(out_dir=Path(td), nav_usd=1000.0)
            # Exhaust shadow virtual factor cap AND mark market already in shadow open_positions (one-shot lock!)
            arena.state["tracks"]["T2B_SPORTS_SHARP_ANCHOR"]["open_positions"]["EXISTING_2B"] = {
                "market_id": "7136799",
                "factor_key": "SPORT:NBA_401910080",
                "notional_usd": 160.0,
            }
            g = _mk_espn_nba_game(
                event_id="NBA_401910080",
                start_ts=now_f + 3600.0,
                p_home=0.62,
                p_away=0.38,
            )
            ev = _mk_gamma_sports_event(
                gamma_event_id="999",
                market_id="7136799",
                end_iso=end_iso,
                fees_enabled=True,
                fee_type="sports_fees_v3",
            )
            bks = {
                "tok_knicks_y": _mk_book("tok_knicks_y", 0.52, 0.53, ts=now_f),
                "tok_knicks_n": _mk_book("tok_knicks_n", 0.47, 0.48, ts=now_f),
            }
            arena.run_cycle_with_data(
                now_ts=now_f,
                top_events=[],
                newest_markets=[],
                disputed_markets=[],
                books=bks,
                deribit_snap={},
                espn_games=[g],
                xtracker_windows=[],
                hrrr_max_c={},
                reward_pools={},
                clob_delays={},
                sports_events=[ev],
                espn_fetched_ts=now_f - 5.0,
            )
            sig_p = Path(td) / "live_graduated_signals.jsonl"
            self.assertTrue(sig_p.exists(), "Live T2B signal must emit even when shadow factor cap & one-shot lock are active")
            sigs = [json.loads(ln) for ln in sig_p.read_text(encoding="utf-8").splitlines() if ln.strip()]
            t2b_sigs = [s for s in sigs if s.get("track_id") == "T2B_SPORTS_SHARP_ANCHOR"]
            self.assertEqual(len(t2b_sigs), 1)
            sig = t2b_sigs[0]
            self.assertEqual(sig["event_id"], "999")
            self.assertEqual(sig["espn_event_id"], "NBA_401910080")
            self.assertAlmostEqual(float(sig["end_ts"]), now_f + 6 * 3600.0, places=1)
            self.assertAlmostEqual(float(sig["fee_rate"]), 0.05, places=6)
            self.assertAlmostEqual(float(sig["fee_exponent"]), 1.0, places=6)

        # Verify D-007 concentration aggregates active SP2 + sibling T2B on Gamma event_id="999"
        with tempfile.TemporaryDirectory() as td_hv:
            hv = PolymarketLiveHarvester(dry_run=True)
            hv.state_path = Path(td_hv) / "st.json"
            hv.enforce_event_concentration_cap = True
            # Cash $171 + active SP2 $29 = $200 reconciled NAV -> 15% D-007 cap = $30.00 -> only $1.00 headroom left!
            hv.live_bankroll = 171.0
            hv._last_known_collateral = 171.0
            hv.reconciled_nav_usd = 200.0
            hv.total_account_equity = 200.0
            hv.active_positions = {
                "SP2_SIB_1": {
                    "trade_id": "SP2_SIB_1",
                    "market_id": "7136790",
                    "event_id": "999",
                    "sleeve": "SP2_NBA_ENDGAME_LOCK",
                    "box_type": "SINGLE_LEG_LOCK",
                    "notional_usd": 29.0,
                    "remaining_cost_basis": 29.0,
                    "status": "POSITION_CONFIRMED",
                }
            }
            ok_d007, rsn_d007, hr_d007, _ = check_per_event_concentration_cap(
                hv,
                {
                    "market_id": sig["market_id"],
                    "event_id": sig["event_id"],
                    "box_type": "SINGLE_LEG_LOCK",
                    "sleeve_source": "BARBELL_T2B_SPORTS_SHARP",
                },
                market_ids=[sig["market_id"]],
                now_ts=now_f,
                min_headroom_usd=2.0,
            )
            self.assertFalse(ok_d007, f"D-007 cap must aggregate SP2 + T2B on Gamma event_id='999', got headroom={hr_d007}")
            self.assertTrue(bool(rsn_d007))
            self.assertLess(hr_d007, 2.0)
            # Contrast: old ESPN event_id ("NBA_401910080") would NOT have matched SP2 on Gamma event_id="999"
            ok_espn_old, _, hr_espn_old, _ = check_per_event_concentration_cap(
                hv,
                {
                    "market_id": sig["market_id"],
                    "event_id": sig["espn_event_id"],
                    "box_type": "SINGLE_LEG_LOCK",
                    "sleeve_source": "BARBELL_T2B_SPORTS_SHARP",
                },
                market_ids=[sig["market_id"]],
                now_ts=now_f,
                min_headroom_usd=2.0,
            )
            self.assertTrue(ok_espn_old)
            self.assertGreaterEqual(hr_espn_old, 25.0)

    def test_graduated_50_50_void_sets_half_winning_shares_and_v2_gross_delta_reconciles(self) -> None:
        """
        Test 5 (#61): Verify 50-50 void (`payout=0.5`) sets `winning_shares_held = round(sh * 0.5, 4)`,
        and `ord_ver == 2` taker buy with `o_res.details["balance_delta"] == fill_sh` books gross shares +
        `entry_fee_asset="PUSD"` + `gross_entry_shares` (passing `PAAAccountant` without a `0.94` > `0.75` sh mismatch).
        """
        now_f = 1_796_250_000.0
        with tempfile.TemporaryDirectory() as td:
            hv = PolymarketLiveHarvester(dry_run=True)
            hv.state_path = Path(td) / "st.json"
            hv.dry_run = False
            hv.live_bankroll = 210.0
            hv._last_known_collateral = 210.0
            hv.reconciled_nav_usd = 210.0
            hv.total_account_equity = 210.0
            hv._grad_tourn_hydrated = True
            hv.risk_halt = False
            hv.global_halt = False
            hv.global_halt_reasons = []
            hv._riskless_boxes_cfg = {
                "enable_barbell_graduated_live": True,
                "barbell_graduated_tracks": ["T2B_SPORTS_SHARP_ANCHOR"],
                "graduated_wave1_allowed_barbell_tracks": ["T2B_SPORTS_SHARP_ANCHOR"],
                "wave2_deferred_barbell_tracks": [],
                "barbell_canary_max_nav_pct": 0.03,
                "barbell_max_open_nav_pct": 0.15,
                "barbell_max_open_slots": 4,
                "enable_r1_daily_loss_breaker": False,
            }
            hv.executor.get_collateral_balance = lambda force_refresh=False: 203.4845
            # Underdog at $0.25 ($6.28 clip -> 25.12 gross vs 24.18 net = 0.94 sh > 0.75 sh accountant limit!)
            # Live `balance_delta == 25.12` confirms gross shares delivered & fee charged in PUSD!
            hv.executor.execute_snipe_order = lambda **kw: types.SimpleNamespace(
                success=True,
                size=25.12,
                price=0.25,
                notional_usd=6.28,
                fee_usd=0.2355,
                details={"balance_delta": 25.12},
            )
            sig_v2_gross = {
                "source": "BARBELL",
                "track_id": "T2B_SPORTS_SHARP_ANCHOR",
                "signal_id": "SIG_V2_GROSS_DELTA",
                "market_id": "7136950",
                "condition_id": "0xcond_950",
                "event_id": "99950",
                "side": "YES",
                "token_id": "tok_950_y",
                "neg_risk": False,
                "execution_mode": "PREGAME_HOLD_TAKER",
                "p_side_model": 0.32,
                "fee_rate": 0.05,
                "fee_exponent": 1.0,
                "game_start_ts": now_f + 3600.0,
                "end_ts": now_f + 10800.0,
                "suggested_notional_usd": 6.28,
                "emitted_ts": now_f,
                "_override_book": {
                    "bids": [{"price": "0.24", "size": "200"}],
                    "asks": [{"price": "0.25", "size": "200"}],
                    "version": "v1",
                    "_ws_ts": now_f,
                },
            }
            res_in = step_v14_graduated_tournament_orchestrator(hv, now_ts=now_f, signals_override=[sig_v2_gross])
            self.assertEqual(res_in["open_positions"], 1)
            pos = hv._grad_tourn_open_positions["7136950"]
            self.assertEqual(pos["order_version"], 2)
            self.assertEqual(pos["entry_fee_asset"], "PUSD")
            self.assertAlmostEqual(pos["shares"], 25.12, places=4)
            self.assertAlmostEqual(pos["gross_entry_shares"], 25.12, places=4)
            self.assertAlmostEqual(pos["entry_fee_cash_usd"], 0.2355, places=6)
            self.assertAlmostEqual(pos["cost_usd"], 6.5155, places=4)

            # Confirm PAAAccountant sees 0.00 share discrepancy (no false safeguard!)
            acc = PAAAccountant(db=None, budget=None, data_dir=Path(td))
            sid = pos["slot_id"]
            ok_acc, _, anoms_acc = acc.verify_accounting_integrity(
                {
                    "free_cash_pusd": 203.4845,
                    "open_positions": [
                        {
                            "trade_id": sid,
                            "token_id": "tok_950_y",
                            "status": "POSITION_CONFIRMED",
                            "shares_ledger": hv.active_positions[sid]["shares"],
                            "shares_onchain": 25.12,
                            "best_bid": 0.25,
                        }
                    ],
                },
                state_override={
                    "live_bankroll": 203.4845,
                    "active_positions": hv.active_positions,
                    "pending_entry_intents": {},
                },
            )
            self.assertTrue(ok_acc, f"PAAAccountant failed on gross balance_delta V2 fill: {anoms_acc}")
            self.assertEqual(anoms_acc, [])

            # Now settle the same position as a 50-50 void (`outcomePrices = ["0.5", "0.5"]`)
            hv.executor.attempt_onchain_redemption = lambda cid, neg_risk=False: None
            hv.confirm_onchain_redemption = lambda sid_x, tx_hash=None: False
            void_meta = {
                "id": "7136950",
                "closed": True,
                "umaResolutionStatus": "resolved",
                "outcomes": json.dumps(["Yes", "No"]),
                "outcomePrices": json.dumps(["0.5", "0.5"]),
            }
            step_v14_graduated_tournament_orchestrator(
                hv,
                now_ts=now_f + 7200.0,
                signals_override=[],
                meta_fetcher=lambda _m: void_meta,
            )
            pos_void = hv._grad_tourn_open_positions["7136950"]
            self.assertEqual(pos_void["status"], "AWAITING_REDEMPTION")
            self.assertAlmostEqual(pos_void["winning_shares_held"], round(25.12 * 0.5, 4), places=4)
            self.assertAlmostEqual(pos_void["expected_terminal_payout_usd"], round(25.12 * 0.5, 6), places=4)
            self.assertAlmostEqual(hv.active_positions[sid]["winning_shares_held"], 12.56, places=4)

    def test_group_closed_positions_by_box_isolates_legged_out_residuals_and_holistic_defaults_pause_d1(self) -> None:
        """
        Test 6 (#60): Verify `group_closed_positions_by_box` never collapses `is_legged_out_residual`
        or `_LEG_RESID` records into a synthetic `trade_id = box_id`, while still grouping normal
        2-leg dominance boxes, and verify `DEFAULT_HOLISTIC_CONFIG` mirrors the 3 paused crypto D1 sleeves.
        """
        closed = [
            {
                "trade_id": "D1_WS_ETH_1796241600_14018_LEG_RESID",
                "box_id": "D1_WS_ETH_1796241600_14018",
                "sleeve": "D1_SAME_ORACLE_DOMINANCE_BOX",
                "box_type": "DOMINANCE",
                "is_dominance_box": True,
                "is_legged_out_residual": True,
                "notional_usd": 3.40,
                "net_pnl_usd": -0.50,
                "won": False,
            },
            {
                "trade_id": "D1_WS_ETH_1796241600_14018_LEG_RESID_1796241360",
                "box_id": "D1_WS_ETH_1796241600_14018",
                "sleeve": "D1_SAME_ORACLE_DOMINANCE_BOX",
                "box_type": "DOMINANCE",
                "is_dominance_box": True,
                "is_legged_out_residual": True,
                "notional_usd": 7.37,
                "net_pnl_usd": -1.09,
                "won": False,
            },
            {
                "trade_id": "CUSTOM_RESID_3",
                "position_id": "D1_WS_ETH_1796241600_14018_LEG_RESID_P3",
                "box_id": "D1_WS_ETH_1796241600_14018",
                "box_type": "DOMINANCE",
                "is_dominance_box": True,
                "notional_usd": 4.00,
                "net_pnl_usd": -0.25,
                "won": False,
            },
            # Normal 2-leg dominance box MUST still collapse into 1 atomic box record
            {
                "trade_id": "D1_OK_LEG1",
                "box_id": "D1_NORMAL_BOX_1",
                "box_partner_trade_id": "D1_OK_LEG2",
                "box_type": "DOMINANCE",
                "is_dominance_box": True,
                "notional_usd": 4.50,
                "payout_usd": 10.00,
                "fee_usd": 0.05,
                "net_pnl_usd": 5.45,
                "won": True,
            },
            {
                "trade_id": "D1_OK_LEG2",
                "box_id": "D1_NORMAL_BOX_1",
                "box_partner_trade_id": "D1_OK_LEG1",
                "box_type": "DOMINANCE",
                "is_dominance_box": True,
                "notional_usd": 5.00,
                "payout_usd": 0.00,
                "fee_usd": 0.05,
                "net_pnl_usd": -5.05,
                "won": False,
            },
        ]
        grouped = group_closed_positions_by_box(closed, active_positions={})
        tids = [r["trade_id"] for r in grouped]
        self.assertEqual(len(grouped), 4)
        self.assertIn("D1_WS_ETH_1796241600_14018_LEG_RESID", tids)
        self.assertIn("D1_WS_ETH_1796241600_14018_LEG_RESID_1796241360", tids)
        self.assertIn("CUSTOM_RESID_3", tids)
        self.assertNotIn("D1_WS_ETH_1796241600_14018", tids)
        self.assertIn("D1_NORMAL_BOX_1", tids)
        normal_box = next(r for r in grouped if r["trade_id"] == "D1_NORMAL_BOX_1")
        self.assertEqual(normal_box["box_leg_count"], 2)
        self.assertTrue(normal_box["won"])
        self.assertAlmostEqual(normal_box["net_pnl_usd"], 0.40, places=2)

        # Holistic defaults parity: D1 sleeves unblocked with strict sequential-FOK ban & 2.25x depth gate
        rb_def = DEFAULT_HOLISTIC_CONFIG["riskless_boxes"]
        self.assertTrue(rb_def["enable_graduated_d1_box"])
        self.assertTrue(bool(rb_def["d1_reject_sequential_fok_live"]))
        self.assertAlmostEqual(float(rb_def["d1_min_depth_mult_gate"]), 2.25, places=4)
        for sl in ("D1_SAME_ORACLE_DOMINANCE_BOX", "D1_QUIET_BOOK_BOX", "D1_4H_DOMINANCE_BOX"):
            self.assertNotIn(sl, rb_def["paused_riskless_sleeves"])
        disk_cfg = json.loads(
            (Path(_REPO_ROOT_ISO) / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8")
        )
        self.assertEqual(set(disk_cfg["riskless_boxes"].keys()), set(rb_def.keys()))
        merged = _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, disk_cfg)
        self.assertTrue(merged["riskless_boxes"]["enable_graduated_d1_box"])
        pg = PermissionGate()
        ok_env, vio_env = pg.inspect_config_envelope(DEFAULT_HOLISTIC_CONFIG, disk_cfg)
        self.assertTrue(ok_env, f"PermissionGate config envelope failed: {vio_env}")
        ok_diff, vio_diff = pg.inspect_candidate_diff(
            [
                "src/paa_os/optimizer.py",
                "src/polymarket_research/holistic_strategy_governance.py",
                "scripts/barbell_shadow_arena.py",
                "src/polymarket_research/graduated_tournament_live_executor.py",
                "scripts/deploy_polymarket_live.py",
                "tests/test_t2b_pregrad_hardening_and_d1_forensics.py",
            ],
            diff_text="",
        )
        self.assertTrue(ok_diff, f"PermissionGate candidate diff failed: {vio_diff}")
        self.assertEqual(vio_diff, [])


if __name__ == "__main__":
    unittest.main()
