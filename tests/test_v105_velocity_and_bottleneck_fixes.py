
import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401
import json
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from src.polymarket_research.polymarket_live_harvester import (
    ExecutionStatus,
    PolymarketLiveHarvester,
)
from src.polymarket_research.r3_pure_r0_models import (
    b3_rows_rule_compatible,
    discover_hit_price_events_by_tag,
)
from src.polymarket_research.riskless_protocol_v2_expansion import (
    compute_sll_and_carry_gatling_budget,
    eval_sll_fresh_book_and_peg,
    eval_sll_live_book_poll,
    resolve_harvester_sll_tick_size,
    resolve_sll_effective_max_bid_px,
)
from src.polymarket_research.stage_c_zero_loss_velocity import (
    evaluate_d1_and_r0_box_graduation_gate,
    evaluate_sll_maker_r0_graduation_gate,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
STRATEGY_CFG_PATH = REPO_ROOT / "config" / "polymarket_strategy_and_risk.json"


class TestV105VelocityAndBottleneckFixes(unittest.TestCase):
    def test_01_postonly_maker_0pct_fee_unlocks_0998_on_taker_fee_sports_book_while_taker_sweep_stays_fee_capped(self):
        cand_sports_b1 = {
            "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
            "umaResolutionStatus": "proposed",
            "deterministic_clinch_verified": True,
            "p_model": 0.9999,
            "expiry_ts": time.time() - 3600.0,  # past event endDate, UMA proposed live
            "rem_sec": 219.0,
            "fee_rate_bps": 500,
            "leg_a_fee_rate": 0.05,
            "leg_a_market_fee_rate": 0.05,
            "feesEnabled": True,
        }
        rb_v105 = {
            "bond1_max_resting_bid_px": 0.996,
            "bond1_fast_clinch_zerofee_max_bid_px": 0.998,
            "bond1_postonly_maker_fast_clinch_max_bid_px": 0.998,
            "bond1_fast_clinch_max_lockup_sec": 10800.0,
            "bond1_fast_clinch_zerofee_taker_sweep": True,
        }
        # 1. postOnly Maker pays 0% fee (+ earns rebates) -> unlocks 0.998 even with fee_rate_bps=500
        mkr_cap = resolve_sll_effective_max_bid_px(
            cand_sports_b1,
            rb_v105,
            sleeve_source="BOND1_UMA_RESOLUTION_CARRY",
            collat_usd=246.29,
            fee_rate=0.05,
            for_taker_sweep=False,
        )
        self.assertAlmostEqual(mkr_cap, 0.998, places=4)

        # 2. Taker sweep on the exact same fee-bearing book MUST stay strictly fee-capped (<= 0.996)
        tkr_cap = resolve_sll_effective_max_bid_px(
            cand_sports_b1,
            rb_v105,
            sleeve_source="BOND1_UMA_RESOLUTION_CARRY",
            collat_usd=246.29,
            fee_rate=0.05,
            for_taker_sweep=True,
        )
        self.assertLessEqual(tkr_cap, 0.996)

        # 3. Disputed UMA market (D-001) MUST NEVER unlock above base_cap (0.996)
        cand_disputed = {**cand_sports_b1, "umaResolutionStatus": "disputed"}
        disp_cap = resolve_sll_effective_max_bid_px(
            cand_disputed,
            rb_v105,
            sleeve_source="BOND1_UMA_RESOLUTION_CARRY",
            collat_usd=246.29,
            fee_rate=0.05,
            for_taker_sweep=False,
        )
        self.assertAlmostEqual(disp_cap, 0.996, places=4)

        # 4. Legacy config without opt-in postOnly key preserves 0.996 on fee-bearing books
        rb_legacy = {
            "bond1_max_resting_bid_px": 0.996,
            "bond1_fast_clinch_zerofee_max_bid_px": 0.998,
            "bond1_fast_clinch_max_lockup_sec": 10800.0,
        }
        leg_cap = resolve_sll_effective_max_bid_px(
            cand_sports_b1,
            rb_legacy,
            sleeve_source="BOND1_UMA_RESOLUTION_CARRY",
            collat_usd=246.29,
            fee_rate=0.05,
            for_taker_sweep=False,
        )
        self.assertAlmostEqual(leg_cap, 0.996, places=4)

    def test_02_liquid_volume_idle_cash_sll_sizing_scales_within_d007_and_fails_closed_when_illiquid_or_tight(self):
        rb_cfg = dict(json.loads(STRATEGY_CFG_PATH.read_text(encoding="utf-8"))["riskless_boxes"])
        harv_mock = SimpleNamespace(
            dry_run=False,
            enforce_gatling_sizing=True,
            live_bankroll=246.29,
            active_positions={},
            pending_entry_intents={
                f"int_{i}": {
                    "notional_usd": 11.95,
                    "box_type": "SINGLE_LEG_MAKER_LOCK",
                    "live_maker_anchor_inflight": True,
                }
                for i in range(5)
            },
            _prepost_reserved_usd={},
        )
        liquid_cand = {
            "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
            "umaResolutionStatus": "proposed",
            "deterministic_clinch_verified": True,
            "volume_24h_usd": 6033.0,
            "rem_sec": 219.0,
            "velocity_bps_hr": 61.0,
            "has_active_asks": False,
        }
        # High-volume ($6k) + 76% idle cash ($186.54 free / $246.29 NAV) + 5 active slots -> scales up cleanly (<= 15% NAV $36.94)
        scaled_bud = compute_sll_and_carry_gatling_budget(
            harv_mock,
            legacy_budget=186.54,
            collat_f=186.54,
            cur_exp=59.75,
            box_type="SINGLE_LEG_MAKER_LOCK",
            sleeve_src="BOND1_UMA_RESOLUTION_CARRY",
            own_grad=True,
            rb_cfg=rb_cfg,
            rem_tte_sec=219.0,
            active_passing_event_count=2,
            has_active_asks=False,
            candidate_box=liquid_cand,
        )
        self.assertGreaterEqual(scaled_bud, 24.0)
        self.assertLessEqual(scaled_bud, 36.94)  # D-007 15% NAV invariant

        # Low-volume ($200 < $1,000) MUST fail closed to <= $13.00
        illiquid_cand = {**liquid_cand, "volume_24h_usd": 200.0}
        illiquid_bud = compute_sll_and_carry_gatling_budget(
            harv_mock,
            legacy_budget=186.54,
            collat_f=186.54,
            cur_exp=59.75,
            box_type="SINGLE_LEG_MAKER_LOCK",
            sleeve_src="BOND1_UMA_RESOLUTION_CARRY",
            own_grad=True,
            rb_cfg=rb_cfg,
            rem_tte_sec=219.0,
            active_passing_event_count=2,
            has_active_asks=False,
            candidate_box=illiquid_cand,
        )
        self.assertLessEqual(illiquid_bud, 13.0 + 1e-6)

        # Tight cash ($50 < 35% of $246.29) MUST fail closed to <= $13.00
        harv_tight = SimpleNamespace(
            dry_run=False,
            enforce_gatling_sizing=True,
            live_bankroll=246.29,
            active_positions={},
            pending_entry_intents={
                f"int_{i}": {
                    "notional_usd": 39.25,
                    "box_type": "SINGLE_LEG_MAKER_LOCK",
                    "live_maker_anchor_inflight": True,
                }
                for i in range(5)
            },
            _prepost_reserved_usd={},
        )
        tight_bud = compute_sll_and_carry_gatling_budget(
            harv_tight,
            legacy_budget=50.0,
            collat_f=50.0,
            cur_exp=196.29,
            box_type="SINGLE_LEG_MAKER_LOCK",
            sleeve_src="BOND1_UMA_RESOLUTION_CARRY",
            own_grad=True,
            rb_cfg=rb_cfg,
            rem_tte_sec=219.0,
            active_passing_event_count=2,
            has_active_asks=False,
            candidate_box=liquid_cand,
        )
        self.assertLessEqual(tight_bud, 13.0 + 1e-6)

        # Unverified non-proposed non-clinched book MUST fail closed to <= $13.00
        unver_cand = {**liquid_cand, "umaResolutionStatus": "", "deterministic_clinch_verified": False}
        unver_bud = compute_sll_and_carry_gatling_budget(
            harv_mock,
            legacy_budget=186.54,
            collat_f=186.54,
            cur_exp=59.75,
            box_type="SINGLE_LEG_MAKER_LOCK",
            sleeve_src="BOND1_UMA_RESOLUTION_CARRY",
            own_grad=True,
            rb_cfg=rb_cfg,
            rem_tte_sec=219.0,
            active_passing_event_count=2,
            has_active_asks=False,
            candidate_box=unver_cand,
        )
        self.assertLessEqual(unver_bud, 13.0 + 1e-6)

    def test_03_confirm_onchain_redemption_reconciles_partial_exit_without_phantom_loss(self):
        # Reproduce exact 7179337 incident: 2.06 sh entered ($2.0559), 0 sh exited, stale winning_shares_held=1.70,
        # verified on-chain payout = $2.06. Must credit $2.06 (+0.0041 win), NEVER phantom -$0.36 loss!
        harv = object.__new__(PolymarketLiveHarvester)
        harv.dry_run = False
        harv.live_bankroll = 244.0
        harv.redeemed_tx_hashes = []
        harv.redeemed_tx_consumed_usd = {}
        harv.closed_positions = []
        harv.active_positions = {
            "MKR_LOCK1_7179337": {
                "trade_id": "MKR_LOCK1_7179337",
                "status": "AWAITING_ONCHAIN_SETTLEMENT",
                "sleeve_source": "BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY",
                "market_id": "7179337",
                "condition_id": "0x" + "11" * 32,
                "token_id": "tok_win_7179337",
                "entry_shares": 2.06,
                "filled_exit_shares": 0.0,
                "winning_shares_held": 1.70,
                "notional_usd": 2.0559,
                "entry_fee_usd": 0.0,
                "realized_exit_cash": 0.0,
                "realized_exit_fee": 0.0,
            }
        }
        harv.save_state = lambda: None
        harv._record_realized_close_metrics = lambda *a, **kw: None
        harv.risk_controller = SimpleNamespace(record_trade_pnl=lambda *a, **kw: None)
        harv.executor = SimpleNamespace(
            find_redemption_payouts=lambda cid, **kw: [
                {"transaction_hash": "0xdeadbeef", "payout_usd": 2.06}
            ],
            invalidate_collateral_cache=lambda: None,
        )
        ok = harv.confirm_onchain_redemption("MKR_LOCK1_7179337")
        self.assertTrue(ok)
        self.assertEqual(len(harv.closed_positions), 1)
        closed = harv.closed_positions[0]
        self.assertAlmostEqual(float(closed["payout_usd"]), 2.06, places=4)
        self.assertTrue(closed["won"])
        self.assertGreater(float(closed["net_pnl_usd"]), 0.0)

        # Genuine partial exit (10 sh entered, 5 sh already exited for $4.99, 5 sh redeemed for $5.00) -> $9.99 total
        harv.closed_positions.clear()
        harv.active_positions["PARTIAL_EXIT_TEST"] = {
            "trade_id": "PARTIAL_EXIT_TEST",
            "status": "AWAITING_ONCHAIN_SETTLEMENT",
            "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
            "market_id": "7999999",
            "condition_id": "0x" + "22" * 32,
            "token_id": "tok_win_part",
            "entry_shares": 10.0,
            "filled_exit_shares": 5.0,
            "winning_shares_held": 5.0,
            "notional_usd": 9.95,
            "entry_fee_usd": 0.0,
            "realized_exit_cash": 4.99,
            "realized_exit_fee": 0.0,
        }
        harv.executor = SimpleNamespace(
            find_redemption_payouts=lambda cid, **kw: [
                {"transaction_hash": "0xfeedface", "payout_usd": 5.0}
            ],
            invalidate_collateral_cache=lambda: None,
        )
        ok2 = harv.confirm_onchain_redemption("PARTIAL_EXIT_TEST")
        self.assertTrue(ok2)
        self.assertEqual(len(harv.closed_positions), 1)
        self.assertAlmostEqual(float(harv.closed_positions[0]["payout_usd"]), 9.99, places=4)

    def test_04_live_sleeve_reset_entry_ts_unblocks_d1_and_bond2_in_authoritative_config(self):
        cfg = json.loads(STRATEGY_CFG_PATH.read_text(encoding="utf-8"))
        self.assertTrue(cfg["directional"]["riskless_only_mode"])
        rb = cfg["riskless_boxes"]
        # PCL-030 / v11.5 (Owner-Authorized): Fam L LP_2A enabled with strict bounded risk caps
        if rb.get("enable_v8_lp_2a_cover_floor_complete_set"):
            self.assertLessEqual(float(rb.get("v8_lp_2a_max_total_nav_pct", 1.0)), 0.75)
            self.assertLessEqual(float(rb.get("v8_lp_2a_max_scratch_loss_usd", 99.0)), 1.50)
            self.assertTrue(bool(rb.get("enable_r1_daily_loss_breaker", False)))
            self.assertLessEqual(float(rb.get("r1_max_daily_loss_usd", 99.0)), 7.50)
        self.assertAlmostEqual(float(rb["bond1_postonly_maker_fast_clinch_max_bid_px"]), 0.998, places=4)
        self.assertAlmostEqual(float(rb["sll_liquid_zero_ask_max_clip_usd"]), 32.0, places=4)

        resets = rb["live_sleeve_reset_entry_ts"]
        self.assertGreaterEqual(float(resets.get("D1_SAME_ORACLE_DOMINANCE_BOX", 0.0)), 1795045200.0)
        self.assertGreaterEqual(float(resets.get("BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY", 0.0)), 1795215600.0)

        from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER

        ggm_rb = GLOBAL_GOVERNANCE_MANAGER.snapshot["riskless_boxes"]
        self.assertAlmostEqual(float(ggm_rb["bond1_postonly_maker_fast_clinch_max_bid_px"]), 0.998, places=4)
        self.assertAlmostEqual(float(ggm_rb["sll_liquid_zero_ask_max_clip_usd"]), 32.0, places=4)
        self.assertGreaterEqual(float(ggm_rb["live_sleeve_reset_entry_ts"]["D1_SAME_ORACLE_DOMINANCE_BOX"]), 1795045200.0)
        self.assertGreaterEqual(float(ggm_rb["live_sleeve_reset_entry_ts"]["BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY"]), 1795215600.0)

        # Pre-reset losses filtered out -> D1 and BOND2 unblocked under standing R0 mandate
        harv_pre = object.__new__(PolymarketLiveHarvester)
        harv_pre.dry_run = False
        harv_pre.closed_positions = [
            {
                "sleeve_source": "D1_SAME_ORACLE_DOMINANCE_BOX",
                "entry_ts": 1795039200.0,  # BEFORE reset 1795045200.0
                "won": False,
                "net_pnl_usd": -12.36,
                "notional_usd": 11.92,
            },
            {
                "sleeve_source": "BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY",
                "entry_ts": 1795213843.0,  # BEFORE reset 1795215600.0
                "won": False,
                "net_pnl_usd": -0.36,
                "notional_usd": 2.06,
            },
        ]
        rb_d1_synth = {
            **rb,
            "paused_riskless_sleeves": [
                s for s in (rb.get("paused_riskless_sleeves") or [])
                if str(s).strip().upper() != "D1_SAME_ORACLE_DOMINANCE_BOX"
            ],
        }
        d1_ok, _, d1_rsn = evaluate_d1_and_r0_box_graduation_gate(
            harv_pre,
            {"rule_verified": True, "box_cost_net": 0.985, "umaResolutionStatus": ""},
            box_type="DOMINANCE",
            sleeve_src="D1_SAME_ORACLE_DOMINANCE_BOX",
            cand_asset="ETH",
            zero_fee_box=True,
            zf_c1_merge_ok=False,
            zf1_cap=0.995,
            ft_cert_2l=False,
            by_sl_map={},
            by_da_map={},
            exp_d1=(),
            rb_gov_m=rb_d1_synth,
            rcfg_b1=rb_d1_synth,
            enforce_paused_rb=True,
            riskless_only_mode=True,
            now_ts=time.time(),
        )
        self.assertTrue(d1_ok, f"D1 should unblock when losses are pre-reset, got {d1_rsn}")

        b2_ok, _, b2_rsn = evaluate_sll_maker_r0_graduation_gate(
            harv_pre,
            {"deterministic_clinch_verified": True, "p_model": 0.9999, "umaResolutionStatus": "proposed"},
            "BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY",
            {},
            rb,
            rb,
            is_inv_comp_mkr=False,
            enforce_paused_mkr=True,
            riskless_only_mode=True,
        )
        self.assertTrue(b2_ok, f"BOND2 should unblock when losses are pre-reset, got {b2_rsn}")

        # Any NEW post-reset live loss MUST still fail closed!
        harv_post_loss = object.__new__(PolymarketLiveHarvester)
        harv_post_loss.dry_run = False
        harv_post_loss.closed_positions = [
            {
                "sleeve_source": "D1_SAME_ORACLE_DOMINANCE_BOX",
                "entry_ts": float(resets["D1_SAME_ORACLE_DOMINANCE_BOX"]) + 3600.0,  # AFTER configured D1 reset
                "won": False,
                "net_pnl_usd": -2.50,
                "notional_usd": 10.0,
            }
        ]
        d1_ok_loss, _, _ = evaluate_d1_and_r0_box_graduation_gate(
            harv_post_loss,
            {"rule_verified": True, "box_cost_net": 0.985, "umaResolutionStatus": ""},
            box_type="DOMINANCE",
            sleeve_src="D1_SAME_ORACLE_DOMINANCE_BOX",
            cand_asset="ETH",
            zero_fee_box=True,
            zf_c1_merge_ok=False,
            zf1_cap=0.995,
            ft_cert_2l=False,
            by_sl_map={},
            by_da_map={},
            exp_d1=(),
            rb_gov_m=rb,
            rcfg_b1=rb,
            enforce_paused_rb=True,
            riskless_only_mode=True,
            now_ts=time.time(),
        )
        self.assertFalse(d1_ok_loss)

    def test_05_b3_polymarket_binance_hit_price_normalizer_admits_daily_monthly_yearly_and_rejects_adversarial(self):
        daily_up_desc = (
            'This market will immediately resolve to "Yes" if any Binance 1-minute candle for Bitcoin (BTC/USDT) '
            'on the date specified in the title, between 12:00 AM ET and 11:59 PM ET has a final "High" price '
            'equal to or greater than the price specified in the title. Otherwise, this market will resolve to "No".\n\n'
            'The resolution source for this market is Binance, specifically the BTC/USDT "High" prices available at '
            'https://www.binance.com/en/trade/BTC_USDT, with the chart settings on "1m" candles selected on the top bar.\n\n'
            'Please note that the outcome of this market depends solely on the price data from the Binance BTC/USDT trading pair. '
            'Prices from other exchanges, different trading pairs, or spot markets will not be considered for the resolution of this market.'
        )
        monthly_dn_desc = (
            'This market will immediately resolve to "Yes" if any Binance 1 minute candle for BTC/USDT '
            'during the month specified in the title (from 00:00 AM ET on the first day to 11:59 PM ET on the last), '
            'has a final Low price equal to or lower than the price specified in the title. Otherwise, this market will resolve to "No."\n\n'
            'The resolution source for this market is Binance, specifically the BTC/USDT Low prices available at '
            'https://www.binance.com/en/trade/BTC_USDT, with the chart settings on "1m" for one-minute candles selected on the top bar.\n\n'
            'Please note that the outcome of this market depends solely on the price data from the Binance BTC/USDT trading pair. '
            'Prices from other exchanges, different trading pairs, or spot markets will not be considered for the resolution of this market.'
        )
        yearly_dual_desc = (
            'This market will resolve to \u201cYes\u201d if any Binance 1-minute candle for XRP (XRP/USDT) '
            'from the creation of this market through 11:59 PM ET on the last day of the year specified in the title '
            'has a final "High" or "Low" price equal to or beyond (above for \u2191 High Prices, below for \u2193 Low Prices) '
            'the listed price. Otherwise, this market will resolve to "No\u201d. Price action before this market\'s creation will not be considered.\n\n'
            'The resolution source for this market is Binance, specifically the XRP/USDT \u201cHigh\u201d and \u201cLow\u201d prices available at:\n'
            'https://www.binance.com/en/trade/XRP_USDT with the chart settings on \u201c1m\u201d (one-minute candles) selected on the top bar.\n\n'
            'Please note that the outcome of this market depends solely on the price data from the Binance XRP/USDT trading pair. '
            'Prices from other exchanges, different trading pairs, or spot markets will not be considered for the resolution of this market.'
        )

        evs = [
            {
                "id": "ev_daily_btc",
                "title": "What price will Bitcoin hit on November 21?",
                "slug": "what-price-will-bitcoin-hit-on-november-21",
                "tags": [{"slug": "hit-price"}],
                "description": "What price will Bitcoin hit on November 21?",
                "active": True,
                "closed": False,
                "startDate": "2026-11-21T05:00:12Z",
                "endDate": "2026-11-22T05:00:00Z",
                "markets": [
                    {
                        "id": "m_d1",
                        "conditionId": "0x" + "aa" * 32,
                        "question": "Will Bitcoin reach $64,000 on November 21?",
                        "groupItemTitle": "\u2191 64,000",
                        "description": daily_up_desc,
                        "clobTokenIds": ["tok_d1_y", "tok_d1_n"],
                        "outcomes": ["Yes", "No"],
                        "active": True,
                        "closed": False,
                        "startDate": "2026-11-21T05:00:13Z",
                        "endDate": "2026-11-22T05:00:00Z",
                    },
                    {
                        "id": "m_d2",
                        "conditionId": "0x" + "ab" * 32,
                        "question": "Will Bitcoin reach $68,000 on November 21?",
                        "groupItemTitle": "\u2191 68,000",
                        "description": daily_up_desc,
                        "clobTokenIds": ["tok_d2_y", "tok_d2_n"],
                        "outcomes": ["Yes", "No"],
                        "active": True,
                        "closed": False,
                        "startDate": "2026-11-21T05:00:13Z",
                        "endDate": "2026-11-22T05:00:00Z",
                    },
                ],
            },
            {
                "id": "ev_mo_btc",
                "title": "What price will Bitcoin hit in November?",
                "slug": "what-price-will-bitcoin-hit-in-november",
                "tags": [{"slug": "hit-price"}],
                "description": "What price will Bitcoin hit in November?",
                "active": True,
                "closed": False,
                "startDate": "2026-11-01T05:07:10Z",
                "endDate": "2026-12-01T05:00:00Z",
                "markets": [
                    {
                        "id": "m_m1",
                        "conditionId": "0x" + "ba" * 32,
                        "question": "Will Bitcoin dip to $55,000 in November?",
                        "groupItemTitle": "\u2193 55,000",
                        "description": monthly_dn_desc,
                        "clobTokenIds": ["tok_m1_y", "tok_m1_n"],
                        "outcomes": ["Yes", "No"],
                        "active": True,
                        "closed": False,
                        "startDate": "2026-11-01T05:07:10Z",
                        "endDate": "2026-12-01T05:00:00Z",
                    },
                ],
            },
            {
                "id": "ev_yr_xrp",
                "title": "What price will XRP hit in 2026?",
                "slug": "what-price-will-xrp-hit-in-2026",
                "tags": [{"slug": "hit-price"}],
                "description": "What price will XRP hit before 2027?",
                "active": True,
                "closed": False,
                "startDate": "2025-11-24T19:54:54Z",
                "endDate": "2027-01-01T05:00:00Z",
                "markets": [
                    {
                        "id": "m_y1",
                        "conditionId": "0x" + "ca" * 32,
                        "question": "Will XRP reach $8.00 by December 31, 2026?",
                        "groupItemTitle": "\u2191 8.00",
                        "description": yearly_dual_desc,
                        "clobTokenIds": ["tok_y1_y", "tok_y1_n"],
                        "outcomes": ["Yes", "No"],
                        "active": True,
                        "closed": False,
                        "startDate": "2026-08-25T04:21:58Z",
                        "endDate": "2027-01-01T05:00:00Z",
                    },
                ],
            },
        ]
        rungs = discover_hit_price_events_by_tag(evs)
        self.assertEqual({r.market_id for r in rungs}, {"m_d1", "m_d2", "m_m1", "m_y1"})

        d_rungs = [r for r in rungs if r.event_id == "ev_daily_btc"]
        q0 = {k: getattr(d_rungs[0], k, "") for k in ("event_id", "asset", "direction", "strike", "start_ts", "end_ts", "question", "group_label", "neg_risk", "cancel_rule_tag", "tz_tag", "oracle_feed", "desc_rule_sig")}
        q1 = {k: getattr(d_rungs[1], k, "") for k in ("event_id", "asset", "direction", "strike", "start_ts", "end_ts", "question", "group_label", "neg_risk", "cancel_rule_tag", "tz_tag", "oracle_feed", "desc_rule_sig")}
        self.assertTrue(b3_rows_rule_compatible(q0, q1))

        # Adversarial mutations MUST all fail closed (0 rungs)
        adv_evs = [
            {**evs[0], "id": "adv1", "markets": [{**evs[0]["markets"][0], "id": "adv_m1", "description": daily_up_desc + " Excluding weekends."}]},
            {**evs[0], "id": "adv2", "markets": [{**evs[0]["markets"][0], "id": "adv_m2", "description": monthly_dn_desc}]},
            {**evs[2], "id": "adv3", "description": "What price will XRP hit before 2025?", "markets": [{**evs[2]["markets"][0], "id": "adv_m3"}]},
            {**evs[0], "id": "adv4", "description": "What price will Bitcoin hit on November 20?", "markets": [{**evs[0]["markets"][0], "id": "adv_m4"}]},
        ]
        self.assertEqual(discover_hit_price_events_by_tag(adv_evs), [])

    def test_06_mid_fill_partial_hold_tick_override_honor_and_repeg_0998(self):
        # 1. Partial fill hold prevents $1.11 mid-fill chop-offs on normal outbids (<= max_rb + 0.002, non-0.999 wall)
        cand_pf = {
            "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
            "umaResolutionStatus": "proposed",
            "deterministic_clinch_verified": True,
            "p_model": 0.9999,
            "leg_a_fee_rate": 0.05,
            "fee_rate_bps": 500,
            "_matched_notional_usd": 1.11,
            "_dead_book_max_hold_sec": 20.0,
        }
        bk_win = {"bids": [{"price": 0.998, "size": 50.0}, {"price": 0.997, "size": 25.0}], "asks": []}
        bk_opp = {"bids": [{"price": 0.001, "size": 500.0}], "asks": []}
        now_m = time.monotonic()
        act_keep, _, _, _ = eval_sll_live_book_poll(
            bk_opp,
            bk_win,
            cand_pf,
            posted_px=0.997,
            min_rb=0.94,
            max_rb=0.998,
            max_opp=0.015,
            tk_wf=0.001,
            enforce_b1_v53=True,
            is_s2_mkr=False,
            repost_n_in=5,  # out of repegs -> exercises buried hold timer (120s > 30s)
            b1_q_cap=350.0,
            b1_buried_s=20.0,
            exp_ts=time.time() + 1200.0,
            buried_since_mono=now_m - 30.0,
            collat_usd=246.29,
        )
        self.assertEqual(act_keep, "OK")

        # Adverse jump on opposing side MUST STILL cancel immediately even during partial fill!
        bk_opp_adv = {"bids": [{"price": 0.15, "size": 50.0}], "asks": []}
        act_adv, _, _, _ = eval_sll_live_book_poll(
            bk_opp_adv,
            bk_win,
            cand_pf,
            posted_px=0.997,
            min_rb=0.94,
            max_rb=0.998,
            max_opp=0.015,
            tk_wf=0.001,
            enforce_b1_v53=True,
            is_s2_mkr=False,
            repost_n_in=5,
            b1_q_cap=350.0,
            b1_buried_s=20.0,
            exp_ts=time.time() + 1200.0,
            buried_since_mono=now_m - 30.0,
            collat_usd=246.29,
        )
        self.assertEqual(act_adv, "ADVERSE")

        # 2. _enforced_tick_override_until (0.01) honored unconditionally at >= 0.96 -> zero 0.991 HTTP 400s
        ex_mock = SimpleNamespace(
            _enforced_tick_override_until={"tok_coarse": (0.01, time.monotonic() + 300.0)},
            _clob_400_tick_until={},
        )
        bk_sub = {"bids": [{"price": 0.995, "size": 200.0}], "asks": [{"price": 0.999, "size": 100.0}]}
        tk_res = resolve_harvester_sll_tick_size(
            ex_mock,
            "tok_coarse",
            {"leg_a_tick_size": 0.001},
            bk_win=bk_sub,
            price_hint=0.995,
        )
        self.assertAlmostEqual(tk_res, 0.01, places=4)

        # 3. eval_sll_fresh_book_and_peg unlocks 0.998 postOnly peg on fee-bearing BOND1 book
        cand_peg = {
            "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
            "umaResolutionStatus": "proposed",
            "deterministic_clinch_verified": True,
            "p_model": 0.9999,
            "rem_sec": 300.0,
            "fee_rate_bps": 500,
            "leg_a_fee_rate": 0.05,
        }
        bk_w_997 = {"bids": [{"price": 0.997, "size": 50.0}], "asks": [{"price": 0.999, "size": 100.0}], "minimum_tick_size": "0.001"}
        bk_o_001 = {"bids": [{"price": 0.001, "size": 100.0}], "asks": []}
        veto, _, px_out, sh_out, _ = eval_sll_fresh_book_and_peg(
            bk_w_997,
            bk_o_001,
            cand_peg,
            anc_bid_px=0.996,
            budget=30.0,
            min_rb=0.94,
            max_rb=0.996,
            max_opp=0.015,
            tk_wf=0.001,
            enforce_b1_v53=True,
            is_mlk1=False,
            is_s2_mkr=False,
            repost_n_in=0,
            b1_q_cap=350.0,
            real_clob_sll=True,
        )
        self.assertIsNone(veto, f"Expected postOnly peg at 0.998, got veto={veto}")
        self.assertAlmostEqual(px_out, 0.998, places=4)
        self.assertGreaterEqual(sh_out, 30)

    def test_07_pyth_equities_and_metals_hit_price_normalizer_and_adversarial_rejection(self):
        from src.polymarket_research.alpha_124_shadow_daemon import parse_pyth_hit_event

        nvda_desc = (
            'This market will resolve to "Yes" if, at any point after market creation and during November 2026, '
            'any 1-minute candle for NVIDIA (NVDA) has a final "High" or "Low" price equal to or beyond '
            '(above for \u2191 High Prices, below for \u2193 Low Prices) the listed price. Otherwise, this market will resolve to "No".\n\n'
            'Only prices achieved during the regular trading hours of the primary exchange on which the listed security trades '
            '(typically 9:30 AM \u2013 4:00 PM ET) will be considered. Prices occurring during pre-market or after-hours trading will not qualify.\n\n'
            'Prices will be used exactly as published by Pyth, without rounding.\n\n'
            'In the event of a stock split, reverse stock split, or similar corporate action affecting the listed company during the listed time frame, '
            'this market will resolve based on split-adjusted prices as displayed on Pyth.\n\n'
            'The target price will be adjusted proportionally to reflect any stock splits. Resolution will be based on the historical price data '
            'as shown on Pyth after any adjustments have been applied.\n\n'
            'The resolution source for this market is Pyth \u2014 specifically, the NVIDIA (NVDA) "High" and "Low" prices available at '
            'https://pythdata.app/explore/Equity.US.NVDA%2FUSD, with the chart settings configured for 1-minute candles.\n\n'
            'Historical 1-minute candles may be accessed by appending a Unix timestamp (seconds) to the Pyth chart URL using the "t=" parameter. '
            'Any timestamp within the listed market time frame may be used to view the relevant candle data '
            '(e.g., https://pythdata.app/explore/Equity.US.NVDA%2FUSD?t=1773432000)\n\n'
            'If the relevant Pyth data is unavailable due to a system outage, data failure, or other technical disruption that prevents verification '
            'of the required 1-minute candle data, the official daily high/low price published by the primary exchange on which the listed security trades '
            'will be used to determine whether the listed price was reached during the applicable trading session.'
        )
        ev_nvda = {
            "id": "ev_nvda_nov",
            "title": "What will NVIDIA (NVDA) hit in November 2026?",
            "description": "What will NVIDIA (NVDA) hit in November 2026?",
            "active": True,
            "closed": False,
            "startDate": "2026-10-25T04:00:00Z",
            "endDate": "2026-12-01T04:59:59Z",
            "markets": [
                {
                    "id": "m_nv1",
                    "conditionId": "0x" + "dd" * 32,
                    "question": "Will NVIDIA (NVDA) hit (HIGH) $220 in November?",
                    "groupItemTitle": "\u2191 $220",
                    "description": nvda_desc,
                    "clobTokenIds": ["t_nv1_y", "t_nv1_n"],
                    "outcomes": ["Yes", "No"],
                    "active": True,
                    "closed": False,
                    "startDate": "2026-10-25T04:00:10Z",
                    "endDate": "2026-12-01T04:59:59Z",
                },
                {
                    "id": "m_nv2",
                    "conditionId": "0x" + "de" * 32,
                    "question": "Will NVIDIA (NVDA) hit (HIGH) $264 in November?",
                    "groupItemTitle": "\u2191 $264",
                    "description": nvda_desc,
                    "clobTokenIds": ["t_nv2_y", "t_nv2_n"],
                    "outcomes": ["Yes", "No"],
                    "active": True,
                    "closed": False,
                    "startDate": "2026-10-25T04:00:10Z",
                    "endDate": "2026-12-01T04:59:59Z",
                },
            ],
        }
        rungs = parse_pyth_hit_event(ev_nvda, "NVDA", "MONTHLY", "nvda-hit")
        self.assertEqual({r.market_id for r in rungs}, {"m_nv1", "m_nv2"})
        q0 = {k: getattr(rungs[0], k, "") for k in ("event_id", "asset", "direction", "strike", "start_ts", "end_ts", "question", "group_label", "description", "event_title", "neg_risk", "cancel_rule_tag", "tz_tag", "oracle_feed", "desc_rule_sig")}
        q1 = {k: getattr(rungs[1], k, "") for k in ("event_id", "asset", "direction", "strike", "start_ts", "end_ts", "question", "group_label", "description", "event_title", "neg_risk", "cancel_rule_tag", "tz_tag", "oracle_feed", "desc_rule_sig")}
        self.assertTrue(b3_rows_rule_compatible(q0, q1))

        # Adversarial mutation (extra clause) MUST fail closed
        ev_adv = {**ev_nvda, "markets": [{**ev_nvda["markets"][0], "description": nvda_desc + " Excluding holidays and Mondays."}]}
        self.assertEqual(parse_pyth_hit_event(ev_adv, "NVDA", "MONTHLY", "nvda-hit"), [])

    def test_08_owner_authorized_guarded_r1_canaries_admitted_while_gas1_w1_stay_blocked_and_loss_auto_disarms(self):
        from src.polymarket_research.holistic_strategy_governance import GLOBAL_GOVERNANCE_MANAGER
        from src.polymarket_research.riskless_protocol_v2_expansion import check_executor_strict_r0_sleeve_impl
        from src.polymarket_research.stage_c_zero_loss_velocity import check_strict_pure_riskless_candidate_gate

        cfg = json.loads(STRATEGY_CFG_PATH.read_text(encoding="utf-8"))
        rb = cfg["riskless_boxes"]
        self.assertTrue(rb["strict_pure_riskless_mode"])
        self.assertTrue(rb["enable_guarded_r1_canaries_live"])
        # M1 F4: S2 live remains paused unconditionally in production config
        self.assertFalse(rb["enable_s2_twap_lock_live"])

        harv_live = object.__new__(PolymarketLiveHarvester)
        harv_live.dry_run = False
        harv_live.closed_positions = []
        harv_live.executor = SimpleNamespace(client=SimpleNamespace())

        # Default config blocks S2_* while admitting guarded SP2/B2 R1 canaries
        for s2_slv in ("S2_EXACT_TWAP_LOCK", "S2_RTDS_EXACT_TWAP_INTEGRATOR"):
            self.assertIsNotNone(
                check_strict_pure_riskless_candidate_gate(
                    harv_live,
                    {"sleeve_source": s2_slv, "box_type": "SINGLE_LEG_MAKER_LOCK", "p_model": 0.9995, "leg_count": 1, "rem_sec": 12.0, "s2_n_locked": 48},
                    rb,
                    is_maker=True,
                ),
                s2_slv,
            )

        # Test-local opt-in config enabling S2 validates R1 admission & loss auto-disarm mechanics
        rb_s2 = {
            **rb,
            "enable_s2_twap_lock_live": True,
            "paused_riskless_sleeves": [s for s in rb.get("paused_riskless_sleeves", []) if not str(s).startswith("S2_")],
        }
        snap_s2 = {**GLOBAL_GOVERNANCE_MANAGER.snapshot, "riskless_boxes": rb_s2}

        # 1. Authorized R1 canaries pass strict gate at required p_model / TTE (anchored S2 <=25s, B2 <=20m, SP2 >=0.9992)
        for slv, bt, is_mkr, extra_f in (
            ("S2_EXACT_TWAP_LOCK", "SINGLE_LEG_MAKER_LOCK", True, {"rem_sec": 12.0, "s2_n_locked": 48}),
            ("S2_RTDS_EXACT_TWAP_INTEGRATOR", "SINGLE_LEG_MAKER_LOCK", True, {"rem_sec": 12.0, "s2_n_locked": 48}),
            ("SP2_NBA_ENDGAME_LOCK", "SINGLE_LEG_LOCK", False, {"rem_sec": 300.0}),
            ("B2_BARRIER_NO_LOCK", "SINGLE_LEG_LOCK", False, {"rem_sec": 300.0}),
        ):
            cand = {"sleeve_source": slv, "box_type": bt, "p_model": 0.9995, "leg_count": 1, **extra_f}
            self.assertIsNone(check_strict_pure_riskless_candidate_gate(harv_live, cand, rb_s2, is_maker=is_mkr), slv)
        # Out-of-window / unanchored S2 MUST ALWAYS be rejected even when enabled
        self.assertIsNotNone(
            check_strict_pure_riskless_candidate_gate(
                harv_live,
                {"sleeve_source": "S2_EXACT_TWAP_LOCK", "box_type": "SINGLE_LEG_LOCK", "p_model": 0.9995, "rem_sec": 300.0},
                rb_s2,
                is_maker=False,
            )
        )

        # 2. Unauthorized losing R1 sleeves (GAS1, W1_SOLAR_PEAK_LOCK, SOC2) MUST stay HARD-BLOCKED!
        for blocked_slv in ("GAS1_AAA_GASOLINE_LOCK", "W1_SOLAR_PEAK_LOCK", "SOC2_EXACT_SCORE_2D_LATTICE"):
            cand_b = {"sleeve_source": blocked_slv, "box_type": "SINGLE_LEG_LOCK", "p_model": 0.9999, "rem_sec": 300.0, "leg_count": 1}
            self.assertIsNotNone(check_strict_pure_riskless_candidate_gate(harv_live, cand_b, rb_s2, is_maker=False), blocked_slv)

        # 3. Executor defense-in-depth blocks S2 by default and admits when governance opts in
        ex_live = SimpleNamespace(dry_run=False)
        self.assertIsNotNone(check_executor_strict_r0_sleeve_impl(ex_live, "S2_EXACT_TWAP_LOCK"))
        with mock.patch.object(type(GLOBAL_GOVERNANCE_MANAGER), "snapshot", new_callable=mock.PropertyMock, return_value=snap_s2):
            for ok_r1 in ("S2_EXACT_TWAP_LOCK", "S2_RTDS_EXACT_TWAP_INTEGRATOR", "SP2_NBA_ENDGAME_LOCK", "B2_BARRIER_NO_LOCK"):
                self.assertIsNone(check_executor_strict_r0_sleeve_impl(ex_live, ok_r1), ok_r1)
        self.assertIsNotNone(check_executor_strict_r0_sleeve_impl(ex_live, "GAS1_AAA_GASOLINE_LOCK"))

        # 4. Daily loss cap (PCL-030) AND legacy 1-loss auto-disarm MUST block R1 across candidate & graduation gates!
        harv_loss = object.__new__(PolymarketLiveHarvester)
        harv_loss.dry_run = False
        harv_loss.executor = SimpleNamespace(client=SimpleNamespace())
        harv_loss.closed_positions = [
            {"sleeve_source": "S2_EXACT_TWAP_LOCK", "entry_ts": time.time(), "won": False, "net_pnl_usd": -12.0, "notional_usd": 12.0}
        ]
        veto_live = str(
            check_strict_pure_riskless_candidate_gate(
                harv_loss,
                {"sleeve_source": "S2_EXACT_TWAP_LOCK", "box_type": "SINGLE_LEG_LOCK", "p_model": 0.9995, "rem_sec": 12.0, "s2_n_locked": 48},
                rb_s2,
                is_maker=False,
            )
        )
        self.assertTrue("R1_DAILY_LOSS_CAP_REACHED" in veto_live or "R1_AUTO_DISARMED_ON_LOSS" in veto_live, veto_live)
        rb_legacy_1loss = {**rb_s2, "enable_r1_daily_loss_breaker": False}
        self.assertIn(
            "R1_AUTO_DISARMED_ON_LOSS",
            str(
                check_strict_pure_riskless_candidate_gate(
                    harv_loss,
                    {"sleeve_source": "S2_EXACT_TWAP_LOCK", "box_type": "SINGLE_LEG_LOCK", "p_model": 0.9995, "rem_sec": 12.0, "s2_n_locked": 48},
                    rb_legacy_1loss,
                    is_maker=False,
                )
            ),
        )
        ok_after_loss, _, _ = evaluate_sll_maker_r0_graduation_gate(
            harv_loss,
            {"p_model": 0.9995, "rem_sec": 12.0},
            "S2_EXACT_TWAP_LOCK",
            {},
            rb_s2,
            rb_s2,
            enforce_paused_mkr=True,
            riskless_only_mode=True,
        )
        self.assertFalse(ok_after_loss)

    def test_09_alpha124_ws_watch_export_handles_mixed_empty_list_and_tuple_nba_legs(self):
        from src.polymarket_research.alpha_124_shadow_daemon import Alpha124ShadowDaemon

        dm = object.__new__(Alpha124ShadowDaemon)
        dm.single_scan = False
        dm.barrier_rungs = {}
        dm.pyth_barrier_rungs = {}
        dm.pyth_close_ladders = {}
        dm.cal1_ladders = {}
        dm.negrisk_convert_slates = {}
        dm.multi_sport_games = {}
        dm.nba_games = {
            "g1": SimpleNamespace(
                moneyline_legs=[],
                spread_legs=[SimpleNamespace(token_id="1" * 28, market_id="m1")],
                total_legs=None,
            )
        }
        dm.fomc_truth_legs = []
        dm.oil_senate_truth_legs = [{"token_id": "2" * 28, "market_id": "m2"}]
        with tempfile.TemporaryDirectory() as td:
            out_file = Path(td) / "alpha124_ws_watch_tokens.json"
            cnt = Alpha124ShadowDaemon._export_alpha124_ws_watch_tokens(dm, time.time(), out_path=out_file)
            self.assertEqual(cnt, 2)
            self.assertTrue(out_file.exists())


if __name__ == "__main__":
    unittest.main()
