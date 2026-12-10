"""
PCL-081 Regression Suite:
  1. Cross-date crypto strike cap (`graduated_tournament_live_executor.py`): range contracts
     (`"between $1,300 and $1,400"`) never falsely collide with single-strike threshold contracts
     (`"above $1,300"`), while identical ranges across dates remain capped and restart-safe.
  2. `R0_MAKER_ANCHOR_BOX` 2-leg hedge verification & `ExactNetShareSweep` field alignment
     (`r0_shadow_tournament_models.py` + `scripts/barbell_shadow_arena.py`): verifies both
     explicit `"hedge_leg"` and `legs[1]` fallback, honest `R0_ANCHOR_UNHEDGED_UNWIND`, and zero
     `AttributeError` on `eff_px`/`eff_px_15x`/`vwap_px`/`spent_usd`/`fee_usd`.
  3. `FT_BOND1` UMA on-chain seasoning propagation (`full_throttle_pipeline.py`): propagates
     verified `proposal_age_sec`, `eff_liveness_sec`, `rem_challenge_sec`, and `oo_state` onto
     emitted candidates so seasoned `dispute_risk` props pass `check_sll_cand_dispute_guard`,
     unseasoned ones filter cleanly before taking maker slots, and disputed/settled assertions veto.
"""

from __future__ import annotations

import json
from pathlib import Path
import sys as _sys
import tempfile
import types
import unittest
from unittest import mock

_REPO_ROOT_PCL081 = str(Path(__file__).resolve().parents[1])
if _REPO_ROOT_PCL081 not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_PCL081)
import tests  # noqa: F401

from scripts.barbell_shadow_arena import BarbellShadowArena, L2BookSnapshot
from src.polymarket_research.execution_control_plane import UnifiedExecutionCoordinator
from src.polymarket_research.full_throttle_pipeline import (
    HarvesterCandidateBridge,
    InstrumentOrderBook,
)
from src.polymarket_research.graduated_tournament_live_executor import (
    _extract_crypto_strike_contract,
    _extract_crypto_strike_key,
    step_v14_graduated_tournament_orchestrator,
)
from src.polymarket_research.r0_shadow_tournament_models import evaluate_r0_multi_leg_box
from src.polymarket_research.riskless_protocol_v2_expansion import check_sll_cand_dispute_guard


class _PCL081StubExecutor:
    def __init__(self, *, bankroll: float = 250.0, dry_run: bool = True) -> None:
        self.dry_run = dry_run
        self.bankroll = bankroll
        self.maker_posts: list[dict] = []
        self.exit_posts: list[dict] = []
        self.snipe_calls: list[dict] = []
        self.unwind_calls: list[dict] = []
        self.canceled: list[str] = []
        self.batch_canceled: list[list[str]] = []
        self.released: list[str] = []
        self.reserved: list[tuple] = []
        self.order_statuses: dict[str, dict] = {}
        self.fill_summaries: dict[str, dict] = {}
        self.cancel_results: dict[str, dict] = {}
        self.batch_cancel_results: dict[str, dict] = {}
        self.order_versions: dict[str, int] = {}
        self.live_fees: dict[str, tuple[float, float]] = {}
        self._user_ws_cache = None

    def get_collateral_balance(self, force_refresh: bool = False) -> float:
        return self.bankroll

    def get_token_order_version(self, tok: str) -> int:
        return int(self.order_versions.get(tok, 2))

    def get_market_fee_params(self, cid: str, tok: str | None = None):
        if tok and tok in self.live_fees:
            return self.live_fees[tok]
        if cid in self.live_fees:
            return self.live_fees[cid]
        return (0.0, 1.0)

    def get_order_status(self, oid: str):
        st = self.order_statuses.get(oid)
        return dict(st) if isinstance(st, dict) else {"status": "LIVE", "size_matched": 0.0}

    def get_order_fill_summary(self, oid: str, tok: str = ""):
        sm = self.fill_summaries.get(oid)
        return dict(sm) if isinstance(sm, dict) else None

    def cancel_order(self, oid: str, **kwargs):
        self.canceled.append(oid)
        return {"is_canceled": True, "outcome": "CANCELED", "matched": 0.0}

    def cancel_orders_batch(self, oids: list[str]):
        self.batch_canceled.append(list(oids))
        return {o: {"is_canceled": True, "outcome": "CANCELED", "matched": 0.0} for o in oids}

    def release_inventory(self, token_id: str = "", size: float = 0.0, reservation_id: str | None = None):
        if reservation_id:
            self.released.append(reservation_id)

    def reserve_inventory(self, token_id: str, size: float, reservation_id: str | None = None):
        self.reserved.append((token_id, float(size), reservation_id))

    def execute_snipe_order(self, **kw):
        self.snipe_calls.append(dict(kw))
        sh = float(kw.get("max_shares") or 10.0)
        px = float(kw.get("max_price") or 0.50)
        return types.SimpleNamespace(
            success=True,
            order_id=f"OID_SNIPE_{len(self.snipe_calls)}",
            size=sh,
            price=px,
            notional_usd=round(sh * px, 4),
            fee_usd=0.0,
            details={},
        )

    def post_maker_entry_order(self, **kw):
        self.maker_posts.append(dict(kw))
        return {"success": True, "order_id": f"OID_MKR_{len(self.maker_posts)}"}


def _mk_stub_harv(now_ts: float = 1_800_000_000.0, bankroll: float = 250.0) -> tuple[types.SimpleNamespace, _PCL081StubExecutor]:
    ex = _PCL081StubExecutor(bankroll=bankroll, dry_run=True)
    rb = {
        "enable_barbell_graduated_live": True,
        "enable_directional_graduated_live": False,
        "barbell_graduated_tracks": ["T4B_STRIKE_LADDER_CONVEXITY_RV", "T4C_MIDRANGE_DERIBIT_IV_SKEW"],
        "graduated_wave1_allowed_barbell_tracks": [],
        "wave2_deferred_barbell_tracks": [],
        "barbell_canary_max_nav_pct": 0.052,
        "barbell_max_open_nav_pct": 0.65,
        "barbell_max_open_slots": 16,
        "barbell_max_resting_quotes": 12,
        "enable_r1_daily_loss_breaker": False,
        "non_r0_max_per_factor_direction_usd": 60.0,
        "non_r0_max_per_factor_direction_nav_pct": 0.30,
        "non_r0_max_per_macro_factor_usd": 100.0,
        "non_r0_max_per_macro_factor_nav_pct": 0.45,
        "non_r0_max_total_open_exposure_usd": 160.0,
        "gatling_fast_gun_reserve_usd": 15.0,
        "graduated_max_cross_date_same_strike_slots": 1,
        "barbell_crypto_convex_max_tte_days": 7.5,
    }
    harv = types.SimpleNamespace(
        dry_run=True,
        executor=ex,
        live_bankroll=bankroll,
        _last_known_collateral=bankroll,
        reconciled_nav_usd=bankroll,
        total_account_equity=bankroll,
        current_equity_tier="SCALE",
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
    return harv, ex


def _l2_snap(tok: str, bid: float, ask: float, sz: float = 400.0, ts: float = 1_800_000_000.0) -> L2BookSnapshot:
    b = round(max(0.005, min(0.990, bid)), 4)
    a = round(max(b + 0.005, min(0.994, ask)), 4)
    return L2BookSnapshot(
        token_id=tok,
        bids=[(b, sz), (round(max(0.001, b - 0.01), 4), sz)],
        asks=[(a, sz), (round(min(0.998, a + 0.01), 4), sz)],
        ts=ts,
    )


class TestPCL081CrossDateRangeR0AnchorAndFtUma(unittest.TestCase):
    def test_01_crypto_range_vs_single_strike_cross_date_cap_and_restart(self) -> None:
        now_f = 1_800_000_000.0

        # Single-strike keeps exact legacy 3-tuple; bounded range distinguishes [lo, hi] cleanly.
        self.assertEqual(
            _extract_crypto_strike_key({"question": "Will the price of Ethereum be above $1,300 on December 8?", "side": "NO"}),
            ("ETH", 1300.0, "NO"),
        )
        self.assertIsNone(
            _extract_crypto_strike_key(
                {"question": "Will the price of Ethereum be between $1,300 and $1,400 on December 8?", "asset": "ETH", "strike": 1300.0, "side": "NO"}
            )
        )
        self.assertEqual(
            _extract_crypto_strike_contract(
                {"question": "Will the price of Ethereum be between $1,300 and $1,400 on December 8?", "asset": "ETH", "strike": 1300.0, "side": "NO"}
            ),
            ("ETH", 1300.0, 1400.0, True, "NO"),
        )
        # Shorthand ranges (`$lo-$hi`), reversed explicit bounds, comma decimals, & negative dollar guards
        self.assertEqual(
            _extract_crypto_strike_contract({"question": "ETH $1,300-$1,400 Dec 8", "side": "NO"}),
            ("ETH", 1300.0, 1400.0, True, "NO"),
        )
        self.assertIsNone(_extract_crypto_strike_key({"question": "ETH $1,300-$1,400 Dec 8", "side": "NO"}))
        self.assertEqual(
            _extract_crypto_strike_contract({"asset": "ETH", "strike": 1400.0, "strike_hi": 1300.0, "side": "NO"}),
            ("ETH", 1300.0, 1400.0, True, "NO"),
        )
        self.assertEqual(
            _extract_crypto_strike_key({"question": "Will ETH be above $1,300.50 on Dec 8?", "side": "YES"}),
            ("ETH", 1300.5, "YES"),
        )
        self.assertIsNone(
            _extract_crypto_strike_key({"question": "Will BTC change by - $1,300 today?", "side": "NO"})
        )

        harv, _ex = _mk_stub_harv(now_ts=now_f, bankroll=260.0)
        # Seed exact live state: two existing ETH above-$1,300 NO positions (`7477735` + `7505457`)
        harv._grad_tourn_open_positions["7477735"] = {
            "slot_id": "GTRN_7477735",
            "market_id": "7477735",
            "source": "BARBELL",
            "track_id": "T4B_STRIKE_LADDER_CONVEXITY_RV",
            "live_sleeve": "BARBELL_T4B_CONVEXITY_RV",
            "side": "NO",
            "asset": "ETH",
            "strike": 1300.0,
            "question": "Will the price of Ethereum be above $1,300 on December 7?",
            "cost_usd": 3.65,
            "notional_usd": 3.62,
            "end_ts": now_f + 24 * 3600.0,
            "entry_ts": now_f - 3600.0,
        }
        harv._grad_tourn_open_positions["7505457"] = {
            "slot_id": "GTRN_7505457",
            "market_id": "7505457",
            "source": "BARBELL",
            "track_id": "T4B_STRIKE_LADDER_CONVEXITY_RV",
            "live_sleeve": "BARBELL_T4B_CONVEXITY_RV",
            "side": "NO",
            "asset": "ETH",
            "strike": 1300.0,
            "question": "Will the price of Ethereum be above $1,300 on December 8?",
            "cost_usd": 8.43,
            "notional_usd": 8.36,
            "end_ts": now_f + 48 * 3600.0,
            "entry_ts": now_f - 1800.0,
        }

        bk_rng = {"bids": [{"price": "0.78", "size": "200"}], "asks": [{"price": "0.80", "size": "200"}], "_ws_ts": now_f}
        sig_7505511 = {
            "source": "BARBELL",
            "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "signal_id": "sig_eth_rng_dec8",
            "emitted_ts": now_f,
            "market_id": "7505511",
            "condition_id": "0x" + "b1" * 32,
            "event_id": "EV_ETH_DEC8_RNG",
            "question": "Will the price of Ethereum be between $1,300 and $1,400 on December 8?",
            "side": "NO",
            "token_id": "TOK_7505511_NO",
            "p_side_model": 0.87,
            "execution_mode": "TAKER",
            "end_ts": now_f + 48 * 3600.0,
            "_override_book": bk_rng,
        }
        sig_rng_dec9_same = {
            "source": "BARBELL",
            "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "signal_id": "sig_eth_rng_dec9_same",
            "emitted_ts": now_f,
            "market_id": "7505599",
            "condition_id": "0x" + "b2" * 32,
            "event_id": "EV_ETH_DEC9_RNG",
            "question": "Will the price of Ethereum be between $1,300 and $1,400 on December 9?",
            "side": "NO",
            "token_id": "TOK_7505599_NO",
            "p_side_model": 0.87,
            "execution_mode": "TAKER",
            "end_ts": now_f + 72 * 3600.0,
            "_override_book": bk_rng,
        }
        sig_rng_dec9_diff = {
            "source": "BARBELL",
            "track_id": "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            "signal_id": "sig_eth_rng_dec9_diff",
            "emitted_ts": now_f,
            "market_id": "7505600",
            "condition_id": "0x" + "b3" * 32,
            "event_id": "EV_ETH_DEC9_RNG2",
            "question": "Will the price of Ethereum be between $1,400 and $1,500 on December 9?",
            "side": "NO",
            "token_id": "TOK_7505600_NO",
            "p_side_model": 0.87,
            "execution_mode": "TAKER",
            "end_ts": now_f + 72 * 3600.0,
            "_override_book": bk_rng,
        }

        res1 = step_v14_graduated_tournament_orchestrator(
            harv, now_ts=now_f, signals_override=[sig_7505511, sig_rng_dec9_same, sig_rng_dec9_diff]
        )
        # 7505511 AND 7505600 both open cleanly; 7505599 blocked against 7505511 as identical [1300, 1400] range!
        self.assertIn("7505511", harv._grad_tourn_open_positions)
        self.assertIn("7505600", harv._grad_tourn_open_positions)
        self.assertNotIn("7505599", harv._grad_tourn_open_positions)
        cap_acts = [a for a in res1["actions"] if a.get("action") == "CROSS_DATE_SAME_STRIKE_CAP"]
        self.assertEqual(len(cap_acts), 1)
        self.assertEqual(cap_acts[0]["market_id"], "7505599")
        self.assertIn("ETH:1300-1400:NO", str(cap_acts[0]["reason"]))

        # Persist restart-safe range metadata (`strike_hi`, `is_range_contract`) even if `question` omitted
        p_5511 = harv._grad_tourn_open_positions["7505511"]
        self.assertEqual(p_5511.get("asset"), "ETH")
        self.assertAlmostEqual(p_5511.get("strike"), 1300.0, places=4)
        self.assertAlmostEqual(p_5511.get("strike_hi"), 1400.0, places=4)
        self.assertTrue(p_5511.get("is_range_contract"))

        p_5511_no_q = {k: v for k, v in p_5511.items() if k != "question"}
        self.assertEqual(
            _extract_crypto_strike_contract(p_5511_no_q),
            ("ETH", 1300.0, 1400.0, True, "NO"),
        )
        self.assertIsNone(_extract_crypto_strike_key(p_5511_no_q))

    def test_02_r0_maker_anchor_box_hedge_sweep_and_unhedged_unwind(self) -> None:
        now_ts = 1_800_000_000.0
        bk_a = _l2_snap("tok_a", 0.45, 0.51, sz=400.0, ts=now_ts)
        bk_h = _l2_snap("tok_h", 0.47, 0.49, sz=400.0, ts=now_ts)
        cand_mk = evaluate_r0_multi_leg_box(
            track_id="R0_19_US_SPORTS_ML_VS_FAVORITE_SPREAD_CORRIDOR",
            sub_engine="TEST_CORR",
            cluster_id="CL_R0_81",
            factor_key="FK_R0_81",
            event_id="EV_R0_81",
            legs_spec=[
                {
                    "market_id": "m_anc",
                    "condition_id": "0x1",
                    "question": "Team A ML",
                    "side": "YES",
                    "token_id": "tok_a",
                    "book": bk_a,
                    "fees_enabled": False,
                    "fee_type": "zero_fees",
                    "end_ts": now_ts + 7200.0,
                    "tte_days": 0.1,
                },
                {
                    "market_id": "m_hdg",
                    "condition_id": "0x2",
                    "question": "Team B +3.5",
                    "side": "NO",
                    "token_id": "tok_h",
                    "book": bk_h,
                    "fees_enabled": False,
                    "fee_type": "zero_fees",
                    "end_ts": now_ts + 7200.0,
                    "tte_days": 0.1,
                },
            ],
            nav_usd=500.0,
        )
        self.assertIsNotNone(cand_mk)
        assert cand_mk is not None
        self.assertEqual(cand_mk["execution_mode"], "R0_MAKER_ANCHOR_BOX")
        self.assertIsInstance(cand_mk.get("hedge_leg"), dict)
        self.assertEqual(cand_mk["hedge_leg"]["token_id"], "tok_h")

        with tempfile.TemporaryDirectory() as tmp:
            arena = BarbellShadowArena(out_dir=Path(tmp), nav_usd=500.0, paused_tracks=())
            r0_tid = "R0_19_US_SPORTS_ML_VS_FAVORITE_SPREAD_CORRIDOR"
            tr_r0 = arena.state["tracks"][r0_tid]

            # (a) Legacy quote WITHOUT `hedge_leg` (fallback `legs[1]`) fills + sweeps hedge cleanly!
            legacy_q = dict(cand_mk)
            legacy_q.pop("hedge_leg", None)
            legacy_q["opened_ts"] = now_ts
            tr_r0["resting_quotes"]["Q_LEG"] = legacy_q

            lim_px = float(legacy_q["limit_px"])
            books_fill = {
                "tok_a": _l2_snap("tok_a", round(lim_px - 0.01, 4), lim_px, sz=400.0, ts=now_ts + 10.0),
                "tok_h": _l2_snap("tok_h", 0.47, 0.49, sz=400.0, ts=now_ts + 10.0),
            }
            arena._process_resting_quotes(books_fill, now_ts + 10.0)
            self.assertEqual(len(tr_r0["resting_quotes"]), 0)
            self.assertEqual(len(tr_r0["open_positions"]), 1)
            pos = next(iter(tr_r0["open_positions"].values()))
            self.assertAlmostEqual(pos["entry_px"], lim_px + 0.4915, places=4)
            self.assertLess(pos["entry_px_15x"], 0.999)
            self.assertEqual(pos["legs"][1]["spent_usd"], round(float(pos["shares"]) * 0.4915, 4))

            # (b) Hedge spikes above 0.998 total box cost on anchor fill -> honest R0_ANCHOR_UNHEDGED_UNWIND!
            q_unwind = dict(cand_mk)
            q_unwind["opened_ts"] = now_ts + 20.0
            tr_r0["resting_quotes"]["Q_UNW"] = q_unwind
            books_unwind = {
                "tok_a": _l2_snap("tok_a", 0.44, lim_px, sz=400.0, ts=now_ts + 30.0),
                "tok_h": _l2_snap("tok_h", 0.56, 0.58, sz=400.0, ts=now_ts + 30.0),
            }
            arena._process_resting_quotes(books_unwind, now_ts + 30.0)
            self.assertEqual(len(tr_r0["resting_quotes"]), 0)
            self.assertEqual(len(tr_r0["closed_trades"]), 1)
            self.assertEqual(tr_r0["closed_trades"][0]["exit_reason"], "R0_ANCHOR_UNHEDGED_UNWIND")
            self.assertAlmostEqual(tr_r0["closed_trades"][0]["entry_px"], lim_px, places=4)
            self.assertLess(tr_r0["closed_trades"][0]["realized_pnl_usd"], 0.0)

            # (c) Hedge book asks vanish on the exact tick anchor fills -> STILL books honest R0_ANCHOR_UNHEDGED_UNWIND (no silent deletion!)
            q_vanish = dict(cand_mk)
            q_vanish["opened_ts"] = now_ts + 40.0
            tr_r0["resting_quotes"]["Q_VANISH"] = q_vanish
            books_vanish = {
                "tok_a": _l2_snap("tok_a", 0.44, lim_px, sz=400.0, ts=now_ts + 50.0),
                "tok_h": L2BookSnapshot(token_id="tok_h", bids=[(0.40, 100.0)], asks=[], ts=now_ts + 50.0),
            }
            arena._process_resting_quotes(books_vanish, now_ts + 50.0)
            self.assertEqual(len(tr_r0["resting_quotes"]), 0)
            self.assertEqual(len(tr_r0["closed_trades"]), 2)
            self.assertEqual(tr_r0["closed_trades"][1]["exit_reason"], "R0_ANCHOR_UNHEDGED_UNWIND")
            self.assertLess(tr_r0["closed_trades"][1]["realized_pnl_usd"], 0.0)

    def test_03_ft_bond1_uma_seasoning_propagation_cache_and_dispute_veto(self) -> None:
        now_f = 1_800_000_000.0
        with tempfile.TemporaryDirectory() as tmp:
            tmp_p = Path(tmp)
            cand_jsonl = tmp_p / "d1_live_box_candidates.jsonl"
            st_path = tmp_p / "live_harvester_state.json"
            st_path.write_text(json.dumps({"live_bankroll": 250.0, "total_account_equity": 250.0}), encoding="utf-8")
            bridge = HarvesterCandidateBridge(
                candidates_jsonl_path=cand_jsonl,
                dedupe_state_path=tmp_p / "dedupe.json",
                live_harvester_state_path=st_path,
                min_velocity_bps_per_hr=15.0,
            )

            events = [
                {
                    "id": "EV_PROP_1",
                    "title": "Lakers vs Knicks",
                    "slug": "nba-lal-nyk",
                    "markets": [
                        {
                            "id": "7625773",
                            "conditionId": "0x" + "c1" * 32,
                            "question": "Jake LaRavia: Rebounds O/U 1.5",
                            "outcomes": '["Over", "Under"]',
                            "outcomePrices": '["0.99", "0.01"]',
                            "clobTokenIds": '["tok_over_7625773", "tok_under_7625773"]',
                            "umaResolutionStatus": "proposed",
                            "sportsMarketType": "rebounds",
                            "resolvedBy": "0x6A9D222616C90FcA5754cd1333cFD9b7fb6a4F74",
                            "questionID": "0x" + "d1" * 32,
                            "customLiveness": 900,
                            "enableOrderBook": True,
                            "acceptingOrders": True,
                            "orderPriceMinTickSize": 0.001,
                            "feesEnabled": False,
                            "volume24hr": 1200.0,
                            "volumeNum": 1500.0,
                        }
                    ],
                },
                {
                    "id": "EV_DISP_2",
                    "title": "Bulls vs Celtics",
                    "slug": "nba-chi-bos",
                    "markets": [
                        {
                            "id": "7699999",
                            "conditionId": "0x" + "c2" * 32,
                            "question": "NBA Game Winner: Celtics",
                            "outcomes": '["Yes", "No"]',
                            "outcomePrices": '["0.99", "0.01"]',
                            "clobTokenIds": '["tok_yes_7699999", "tok_no_7699999"]',
                            "umaResolutionStatus": "proposed",
                            "sportsMarketType": "moneyline",
                            "resolvedBy": "0x6A9D222616C90FcA5754cd1333cFD9b7fb6a4F74",
                            "questionID": "0x" + "d2" * 32,
                            "customLiveness": 900,
                            "enableOrderBook": True,
                            "acceptingOrders": True,
                            "orderPriceMinTickSize": 0.001,
                            "feesEnabled": False,
                            "volume24hr": 1200.0,
                            "volumeNum": 1500.0,
                        }
                    ],
                },
            ]
            raw_books = {
                "tok_over_7625773": {
                    "bids": [{"price": "0.990", "size": "40"}],
                    "asks": [{"price": "0.999", "size": "40"}],
                    "minimum_tick_size": "0.001",
                },
                "tok_under_7625773": {
                    "bids": [{"price": "0.001", "size": "100"}],
                    "asks": [{"price": "0.010", "size": "100"}],
                    "minimum_tick_size": "0.001",
                },
                "tok_yes_7699999": {
                    "bids": [{"price": "0.991", "size": "40"}],
                    "asks": [{"price": "0.999", "size": "40"}],
                    "minimum_tick_size": "0.001",
                },
                "tok_no_7699999": {
                    "bids": [{"price": "0.001", "size": "100"}],
                    "asks": [{"price": "0.009", "size": "100"}],
                    "minimum_tick_size": "0.001",
                },
            }
            books = {
                tid: InstrumentOrderBook.from_raw(tid, b, market_id="m", tick_size=0.001, book_timestamp_sec=now_f)
                for tid, b in raw_books.items()
            }
            jit_fetch = lambda tids: ({k: raw_books[k] for k in tids if k in raw_books}, {"fetch_timestamp_sec": now_f + 0.05})

            calls: list[str] = []

            def _verifier_unseasoned(m_in: dict) -> dict:
                mid_m = str(m_in.get("id"))
                calls.append(mid_m)
                if mid_m == "7625773":
                    return {
                        "verified": True,
                        "oo_state": 2,
                        "eff_liveness_sec": 900,
                        "proposal_age_sec": 3216.2,
                        "rem_challenge_sec": 0.0,
                    }
                return {"verified": False, "reason": "OO_STATE_4"}

            from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER as _ggm

            with mock.patch.dict(
                _ggm.snapshot["riskless_boxes"],
                {"bond1_max_resting_bid_px": 0.996, "bond1_postonly_maker_fast_clinch_max_bid_px": 0.996},
            ):
                res_1 = bridge.emit_verified_candidates(
                    [],
                    books,
                    events=events,
                    jit_book_fetcher=jit_fetch,
                    uma_proposal_verifier=_verifier_unseasoned,
                    enable_passive_maker_bridge=True,
                    max_maker_locks_per_cycle=5,
                    fallback_reconciled_nav_usd=250.0,
                    now_ts=now_f,
                )
                self.assertEqual(res_1["maker_locks_emitted_this_cycle"], 0)
                self.assertEqual(res_1["skipped_by_reason"].get("BOND1_DISPUTE_UNSEASONED"), 1)
                self.assertEqual(res_1["skipped_by_reason"].get("UMA_ONCHAIN_INVALID_OR_DISPUTED"), 1)
                self.assertEqual(len(calls), 2)

                # Step 2: Within 35s cache TTL, no duplicate RPC calls on unseasoned/disputed entries
                res_cached = bridge.emit_verified_candidates(
                    [],
                    books,
                    events=events,
                    jit_book_fetcher=jit_fetch,
                    uma_proposal_verifier=_verifier_unseasoned,
                    enable_passive_maker_bridge=True,
                    max_maker_locks_per_cycle=5,
                    fallback_reconciled_nav_usd=250.0,
                    now_ts=now_f + 20.0,
                )
                self.assertEqual(res_cached["maker_locks_emitted_this_cycle"], 0)
                self.assertEqual(len(calls), 2)

                # Step 2b: Stale customLiveness=1800 vs actual rem_challenge_sec=6500 must NOT inflate velocity!
                def _verifier_long_rem(m_in: dict) -> dict:
                    mid_m = str(m_in.get("id"))
                    if mid_m == "7625773":
                        return {
                            "verified": True,
                            "oo_state": 2,
                            "eff_liveness_sec": 7200,
                            "proposal_age_sec": 3700.0,
                            "rem_challenge_sec": 7000.0,  # 90bps/1.94h > 15 works, wait test 0.996 bid -> ~20bps/1.94h
                            "win_token": "tok_under_7625773",  # Mismatched winning token -> must veto!
                        }
                    return {"verified": False, "reason": "OO_STATE_4"}

                res_mismatch = bridge.emit_verified_candidates(
                    [],
                    books,
                    events=events,
                    jit_book_fetcher=jit_fetch,
                    uma_proposal_verifier=_verifier_long_rem,
                    enable_passive_maker_bridge=True,
                    max_maker_locks_per_cycle=5,
                    fallback_reconciled_nav_usd=250.0,
                    now_ts=now_f + 45.0,
                )
                self.assertEqual(res_mismatch["maker_locks_emitted_this_cycle"], 0)
                self.assertEqual(res_mismatch["skipped_by_reason"].get("UMA_ONCHAIN_OUTCOME_MISMATCH"), 1)

                # Step 3: After TTL expires (>120s), 7625773 passes 3600s (`3620.0`) -> emits & passes check_sll_cand_dispute_guard!
                def _verifier_seasoned(m_in: dict) -> dict:
                    mid_m = str(m_in.get("id"))
                    if mid_m == "7625773":
                        return {
                            "verified": True,
                            "oo_state": 2,
                            "eff_liveness_sec": 900,
                            "proposal_age_sec": 3620.0,
                            "rem_challenge_sec": 0.0,
                            "win_token": "tok_over_7625773",
                        }
                    return {"verified": False, "reason": "OO_STATE_4"}

                res_2 = bridge.emit_verified_candidates(
                    [],
                    books,
                    events=events,
                    jit_book_fetcher=jit_fetch,
                    uma_proposal_verifier=_verifier_seasoned,
                    enable_passive_maker_bridge=True,
                    max_maker_locks_per_cycle=5,
                    fallback_reconciled_nav_usd=250.0,
                    now_ts=now_f + 170.0,
                )
                self.assertEqual(res_2["maker_locks_emitted_this_cycle"], 1)
                emitted_recs = [json.loads(ln) for ln in cand_jsonl.read_text(encoding="utf-8").splitlines() if ln.strip()]
                self.assertEqual(len(emitted_recs), 1)
                rec = emitted_recs[0]
                self.assertEqual(rec["leg_a_market_id"], "7625773")
                self.assertAlmostEqual(rec["proposal_age_sec"], 3620.0, places=1)
                self.assertEqual(rec["eff_liveness_sec"], 900)
                self.assertAlmostEqual(rec["rem_challenge_sec"], 0.0, places=1)
                self.assertEqual(rec["oo_state"], 2)
                self.assertTrue(rec["dispute_risk"])
                self.assertIsNone(check_sll_cand_dispute_guard(rec))


_PM_DATA_ISO_PCL081 = None


def setUpModule() -> None:
    global _PM_DATA_ISO_PCL081
    _PM_DATA_ISO_PCL081 = tests.PolymarketDataIsolation().enter()


def tearDownModule() -> None:
    global _PM_DATA_ISO_PCL081
    if _PM_DATA_ISO_PCL081 is not None:
        _PM_DATA_ISO_PCL081.exit()
        _PM_DATA_ISO_PCL081 = None


if __name__ == "__main__":
    unittest.main()
