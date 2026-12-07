"""Regression & adversarial verification suite for Dominus v10.6 (PCL-021) non-BOND1 Pure-R0 Unlocks."""

from __future__ import annotations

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

from src.polymarket_research.detectors_logical_and_specialized import (
    collect_candidate_token_ids_d_to_i,
    normalize_universe_to_canonical_markets,
    parse_strike_contract,
    parse_weather_measurable_contract,
)
from src.polymarket_research.full_throttle_pipeline import (
    DormantOpportunityEntry,
    DormantOpportunityStore,
)
from src.polymarket_research.r3_pure_r0_models import (
    b3_enrich_pyth_rungs,
    discover_pyth_hit_events_by_tag,
)
from src.polymarket_research.riskless_protocol_v2_expansion import (
    desired_market_ws_tokens_impl,
    hydrate_dormant_ws_near_arb_pairs_impl,
)
from src.polymarket_research.tradfi_sports_zero_fee_engine import (
    parse_pyth_close_event,
    parse_pyth_hit_event,
)


def _sample_pyth_equity_hit_event(
    *,
    title: str = "What will Microsoft Corporation (MSFT) hit Week of November 23 2026?",
    question: str = "Will Microsoft Corporation (MSFT) hit (HIGH) $495 Week of November 23 2026?",
    desc_extra: str = "",
    end_iso: str = "2026-11-27T21:00:00Z",
    start_iso: str = "2026-11-20T23:00:00Z",
) -> dict:
    desc = (
        'This market will resolve to "Yes" if, at any point after market creation and during the week of November 23 2026, '
        'any 1-minute candle for Microsoft Corporation (MSFT) has a final "High" or "Low" price equal to or beyond '
        '(above for ↑ High Prices, below for ↓ Low Prices) the listed price. Otherwise, this market will resolve to "No".\n\n'
        'Only prices achieved during the regular trading hours of the primary exchange on which the listed security trades '
        '(typically 9:30 AM – 4:00 PM ET) will be considered. Prices occurring during pre-market or after-hours trading will not qualify.\n\n'
        'Prices will be used exactly as published by Pyth, without rounding.\n\n'
        'In the event of a stock split, reverse stock split, or similar corporate action affecting the listed company during the listed time frame, '
        'this market will resolve based on split-adjusted prices as displayed on Pyth.\n\n'
        'The target price will be adjusted proportionally to reflect any stock splits. Resolution will be based on the historical price data as shown on Pyth after any adjustments have been applied.\n\n'
        'The resolution source for this market is Pyth — specifically, the Microsoft Corporation (MSFT) "High" and "Low" prices available at '
        'https://pythdata.app/explore/Equity.US.MSFT%2FUSD, with the chart settings configured for 1-minute candles.\n\n'
        'Historical 1-minute candles may be accessed by appending a Unix timestamp (seconds) to the Pyth chart URL using the "t=" parameter. '
        'Any timestamp within the listed market time frame may be used to view the relevant candle data (e.g., https://pythdata.app/explore/Equity.US.MSFT%2FUSD?t=1773432000)\n\n'
        'If the relevant Pyth data is unavailable due to a system outage, data failure, or other technical disruption that prevents verification of the required 1-minute candle data, '
        'the official daily high/low price published by the primary exchange on which the listed security trades will be used to determine whether the listed price was reached during the applicable trading session.'
        + (f"\n\n{desc_extra}" if desc_extra else "")
    )
    return {
        "id": "ev_msft_wk",
        "slug": "will-msft-hit-week-of-november-23-2026",
        "title": title,
        "description": title,
        "active": True,
        "closed": False,
        "enableOrderBook": True,
        "acceptingOrders": True,
        "startDate": start_iso,
        "endDate": end_iso,
        "markets": [
            {
                "id": "m_msft_495",
                "conditionId": "0xcond_msft_495",
                "question": question,
                "groupItemTitle": "↑ $495",
                "description": desc,
                "active": True,
                "closed": False,
                "enableOrderBook": True,
                "acceptingOrders": True,
                "startDate": start_iso,
                "endDate": end_iso,
                "clobTokenIds": json.dumps(["tok_msft_495_y", "tok_msft_495_n"]),
                "outcomes": json.dumps(["Yes", "No"]),
                "feesEnabled": True,
                "feeSchedule": {"rate": 0.05, "exponent": 1, "takerOnly": True, "rebateRate": 0.25},
            }
        ],
    }


def _sample_pyth_close_event(*, desc_extra: str = "", end_iso: str = "2026-11-23T21:00:00Z") -> dict:
    desc = (
        'This market will resolve to "Yes" if the Close price for Microsoft Corporation (MSFT) on November 23, 2026 is higher than the listed price. '
        'Otherwise, this market will resolve to "No."\n\n'
        'If the two specified prices are exactly equal, this market will resolve to "No".\n\n'
        'Closing prices will be used exactly as published by Pyth, without rounding.\n\n'
        'If Microsoft Corporation (MSFT) does not trade at all during the regular session, the market will resolve 50-50.\n\n'
        'For a standard full trading session, the closing price refers to the Pyth "Close" value of the 1-minute candle corresponding to the final minute of regular trading hours on the primary exchange.\n\n'
        'If the specified day has no valid Pyth Close value for the 1-minute candle corresponding to the end of regular trading hours on the primary exchange, '
        'the market will use the last valid Pyth price achieved during the regular trading hours of the primary exchange as the effective closing price. '
        'If no valid Pyth price exists for that trading day due to a system outage, data failure, or other technical disruption, '
        'the official closing price published by the primary exchange on which the listed security trades will be used to determine the closing price for that day.\n\n'
        'If the listed date is not a trading day under the applicable trading-hours schedule as listed on Pyth, this market will resolve 50-50.\n\n'
        'In the event of a stock split, reverse stock split, or similar corporate action affecting the listed security during the listed time frame, '
        'this market will resolve based on split-adjusted prices as displayed on Pyth. The target price will be adjusted proportionally to reflect any stock splits. '
        'Resolution will be based on the historical price data as shown on Pyth after any adjustments have been applied.\n\n'
        'The resolution source for this market will be Pyth, specifically the "Close" values for the relevant 1-minute candle available at https://pythdata.app/explore/Equity.US.MSFT%2FUSD.'
        + (f"\n\n{desc_extra}" if desc_extra else "")
    )
    return {
        "id": "ev_msft_cl",
        "slug": "msft-close-above-on-november-23-2026",
        "title": "Microsoft (MSFT) closes above ___ on November 23?",
        "description": desc,
        "active": True,
        "closed": False,
        "enableOrderBook": True,
        "acceptingOrders": True,
        "endDate": end_iso,
        "markets": [
            {
                "id": "m_msft_cl_470",
                "conditionId": "0xcond_msft_cl_470",
                "question": "Will Microsoft (MSFT) close above $470 on November 23?",
                "groupItemTitle": "$470",
                "description": desc,
                "active": True,
                "closed": False,
                "enableOrderBook": True,
                "acceptingOrders": True,
                "endDate": end_iso,
                "clobTokenIds": json.dumps(["tok_msft_cl_470_y", "tok_msft_cl_470_n"]),
                "outcomes": json.dumps(["Yes", "No"]),
            }
        ],
    }


class TestV106NonBond1R0Unlocks(unittest.TestCase):
    def test_01_pyth_hit_and_close_official_accepted_and_adversarial_rejected(self) -> None:
        ev_ok = _sample_pyth_equity_hit_event()
        rungs_ok = discover_pyth_hit_events_by_tag([ev_ok])
        self.assertEqual(len(rungs_ok), 1)
        self.assertEqual(rungs_ok[0].asset, "MSFT")
        self.assertEqual(rungs_ok[0].direction, "UP")
        self.assertAlmostEqual(rungs_ok[0].strike, 495.0)

        # Adversarial clause injection MUST fail closed!
        ev_adv_clause = _sample_pyth_equity_hit_event(desc_extra="Except if the stock is halted, resolve 50-50.")
        self.assertEqual(len(discover_pyth_hit_events_by_tag([ev_adv_clause])), 0)

        # Adversarial wrong-week endDate mismatch MUST fail closed!
        ev_adv_date = _sample_pyth_equity_hit_event(end_iso="2026-12-10T21:00:00Z")
        self.assertEqual(len(discover_pyth_hit_events_by_tag([ev_adv_date])), 0)

        # Official Pyth Close ladder accepted with tz_tag == ET, adversarial rejected
        ev_cl_ok = _sample_pyth_close_event()
        cl_rungs = parse_pyth_close_event(ev_cl_ok, "MSFT", "msft-multi-strikes-weekly")
        self.assertEqual(len(cl_rungs), 1)
        self.assertEqual(getattr(cl_rungs[0], "tz_tag", ""), "ET")

        ev_cl_adv = _sample_pyth_close_event(desc_extra="After-hours trades count toward the close.")
        self.assertEqual(len(parse_pyth_close_event(ev_cl_adv, "MSFT", "msft-multi-strikes-weekly")), 0)

    def test_02_dormant_entry_persists_condition_id_and_hydrates_6_shard_ws(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            store = DormantOpportunityStore(td_p / "dormant.json")
            ent = DormantOpportunityEntry(
                candidate_id="FAM_A_BUY_MERGE_m1",
                family_code="A",
                sub_type="BUY_YES_NO_MERGE",
                title_summary="Test Binary C1",
                market_ids=("m1",),
                event_ids=("e1",),
                instrument_ids=("tok_c1_y", "tok_c1_n"),
                dormant_reason="NEAR_ARB_WITHIN_THRESHOLD",
                gap_to_breakeven_bps=25.0,
                best_gap_to_breakeven_bps=25.0,
                book_top_signature={},
                structure_dict=None,
                first_stored_ts=1000.0,
                last_checked_ts=1000.0,
                condition_id="0xcond_c1_m1",
                expiry_ts=time.time() + 86400.0,
                fee_rate_bps=0.0,
                fee_exponent=1.0,
                neg_risk=False,
            )
            store.entries[ent.candidate_id] = ent
            store.save()

            # Reload from disk (empty books & empty market_meta_by_id!) -> pair_spec MUST still export!
            store2 = DormantOpportunityStore(td_p / "dormant.json")
            rescan_p = td_p / "dormant_fast_rescan_tokens.json"
            store2.export_fast_rescan_tokens(rescan_p, typed_books={}, market_meta_by_id={}, now_ts=time.time())
            exported = json.loads(rescan_p.read_text(encoding="utf-8"))
            self.assertEqual(exported["pair_spec_count"], 1)
            self.assertEqual(exported["pair_specs"][0]["condition_id"], "0xcond_c1_m1")

            # Also test Alpha-124 WS watchlist + two_leg_box_specs hydration into Harvester desired tokens!
            a124_p = td_p / "alpha124_ws_watch_tokens.json"
            a124_p.write_text(
                json.dumps({"updated_at_unix": time.time(), "token_ids": ["tok_b3_1", "tok_pyth_1", "tok_nr2_1"]}),
                encoding="utf-8",
            )
            harv = SimpleNamespace(
                active_positions={},
                pending_entry_intents={},
                dry_run=False,
                dormant_fast_rescan_path=rescan_p,
                alpha124_ws_watch_path=a124_p,
                _pos_market_ws=SimpleNamespace(num_shards=6, max_tokens=2910),
            )
            added = hydrate_dormant_ws_near_arb_pairs_impl(harv, rb_gov={"enable_dormant_fast_rescan_ws": True}, path=rescan_p)
            self.assertEqual(added, 1)
            desired = desired_market_ws_tokens_impl(harv)
            for expected_tok in ("tok_c1_y", "tok_c1_n", "tok_b3_1", "tok_pyth_1", "tok_nr2_1"):
                self.assertIn(expected_tok, desired)

    def test_03_fam_f_and_fam_h_official_polymarket_boilerplates_parse_and_reject_adversarial(self) -> None:
        now_f = time.time()
        metar_desc = (
            "This market will resolve to the temperature range that contains the highest temperature reported at London City Airport (EGLC) on 21 Nov '26.\n\n"
            "The qualifying value is the highest temperature reported in the hourly temperature remark of any routine (METAR) observation for London City Airport (EGLC) on that date, in tenths of a degree Celsius as reported. A report whose line begins with SPECI is a special observation and does not count. Every other report is routine, including one issued off the nominal hour and one that carries no METAR or SPECI label.\n\n"
            "For How to Read the METAR Report, see: https://polymarket-upload.s3.us-east-2.amazonaws.com/market_products/Weather/How+to+Read+the+METAR+Report.pdf\n\n"
            "The hourly temperature remark is the group beginning with the letter T followed by exactly eight digits. After the T, one digit for sign (0 positive, 1 negative) and three for tenths of a degree Celsius give the temperature; the following four are the dew point and are not used. T01390133 is 13.9°C; T10171022 is −1.7°C.\n\n"
            "If a routine observation does not carry the hourly temperature remark, the temperature group in the body of that observation governs for that observation, in whole degrees Celsius as reported. It appears as temperature and dew point separated by a slash, with M marking a negative value: 18/12 is 18°C; M11/M17 is −11°C. An observation that reports no temperature in either place is disregarded.\n\n"
            "Each market in this event states its range in whole degrees Celsius. The qualifying value is rounded to the nearest whole degree, with a value ending in exactly half rounded up to the next higher whole degree, and that whole Celsius value determines which range contains it. For example, 13.9°C counts as 14°C; 17.4°C counts as 17°C; 16.5°C counts as 17°C; −1.7°C counts as −2°C; −8.5°C counts as −8°C.\n\n"
            "An observation counts if its time stamp, converted to the station's local time (including any daylight-saving shift in effect), falls on the observation date.\n\n"
            "This market will resolve at the issuance of the first METAR observation for the station on the day following the observation date or by 11:59 PM ET on the day following the observation date, whichever comes first. Resolution is determined from the observations the resolution source shows for the observation date.\n\n"
            "In the event that the Aviation Weather Center has published no routine observation reporting a temperature for the observation date by 11:59 PM ET on the day following the observation date, the Weather Underground Daily Observations table will be used as the resolution source. In the event that neither source has published data sufficient to determine a temperature for the observation date by 11:59 PM ET on the day following the observation date, this market will resolve to the lowest bracket.\n\n"
            "The report the resolution source shows for a given observation time is the one that counts, whether or not it is marked as a correction (COR). Changes to observations within this market's timeframe will be considered until the first datapoint for the following date has been published, after which any alterations will not be considered. Where the first routine observation for the following date is published before that deadline, resolution is determined from a read taken after it. Where it is not, resolution is determined from a read taken at that deadline.\n\n"
            "In the case that the Resolution Source publishes data, sufficient to settle a Market, that is clearly erroneous and the result of technical or operational error, or of unauthorized interference with the Resolution Source or its data, the Market may remain open for a period of up to seven (7) calendar days (ET) from the time of the original release, in anticipation of a correction by the Resolution Source. If the Resolution Source publishes a corrected value within that period, that value will be eligible for resolution. If no corrected value is published within that period, Polymarket will issue a Clarification to determine whether the originally published value may be eligible for resolution, or whether other action is required to preserve the orderly functioning of the Market.\n\n"
            "The resolution source for this market will be the routine observations for London City Airport (EGLC) published here:\n"
            "https://aviationweather.gov/api/data/metar?ids=EGLC&format=raw&date=2026-11-22T03:00:00Z&hours=30"
        )
        wx_ev = {
            "id": "ev_lon_wx",
            "slug": "highest-temperature-in-london-on-november-21-2026",
            "title": "Highest temperature in London on November 21?",
            "active": True,
            "closed": False,
            "enableOrderBook": True,
            "acceptingOrders": True,
            "endDate": "2026-11-22T03:00:00Z",
            "markets": [
                {
                    "id": "wx_lon_1",
                    "conditionId": "0xwx1",
                    "question": "Will the highest temperature in London be 10°C or below on November 21?",
                    "groupItemTitle": "10°C or below",
                    "description": metar_desc,
                    "resolutionSource": "https://aviationweather.gov/api/data/metar?ids=EGLC&format=raw&date=2026-11-22T03:00:00Z&hours=30",
                    "clobTokenIds": json.dumps(["wx_y1", "wx_n1"]),
                    "outcomes": json.dumps(["Yes", "No"]),
                    "active": True,
                    "closed": False,
                    "enableOrderBook": True,
                    "acceptingOrders": True,
                    "endDate": "2026-11-22T03:00:00Z",
                },
                {
                    "id": "wx_lon_2",
                    "conditionId": "0xwx2",
                    "question": "Will the highest temperature in London be 11°C on November 21?",
                    "groupItemTitle": "11°C",
                    "description": metar_desc,
                    "resolutionSource": "https://aviationweather.gov/api/data/metar?ids=EGLC&format=raw&date=2026-11-22T03:00:00Z&hours=30",
                    "clobTokenIds": json.dumps(["wx_y2", "wx_n2"]),
                    "outcomes": json.dumps(["Yes", "No"]),
                    "active": True,
                    "closed": False,
                    "enableOrderBook": True,
                    "acceptingOrders": True,
                    "endDate": "2026-11-22T03:00:00Z",
                },
            ],
        }
        wx_cms = normalize_universe_to_canonical_markets([wx_ev])
        self.assertEqual(len(wx_cms), 2)
        self.assertIsNotNone(parse_weather_measurable_contract(wx_cms[0]))
        self.assertIsNotNone(parse_weather_measurable_contract(wx_cms[1]))
        wx_adv_ev = json.loads(json.dumps(wx_ev))
        wx_adv_ev["markets"][0]["description"] = metar_desc + "\n\nPays 50-50 if wind exceeds 20kt."
        self.assertIsNone(parse_weather_measurable_contract(normalize_universe_to_canonical_markets([wx_adv_ev])[0]))

        bn_desc = (
            'This market will resolve to "Yes" if the Binance 1 minute candle for BTC/USDT closing at 12:00 in the ET timezone (noon) '
            'on the date specified in the title has a final "Close" price higher than the price specified in the title. '
            'Otherwise, this market will resolve to "No".\n\n'
            'The resolution source for this market is Binance, specifically the BTC/USDT "Close" prices currently available at '
            'https://www.binance.com/en/trade/BTC_USDT with "1m" and "Candles" selected on the top bar.\n\n'
            'Please note that this market is about the price according to Binance BTC/USDT, not according to other exchanges or trading pairs.\n\n'
            'Price precision is determined by the number of decimal places in the source.'
        )
        from datetime import datetime, timedelta, timezone
        fut_dt = datetime.fromtimestamp(now_f + 4.0 * 86400.0, timezone.utc)
        fut_lbl = f"{fut_dt.strftime('%B')} {fut_dt.day}"
        fut_iso = fut_dt.strftime("%Y-%m-%dT17:00:00Z")
        f_ev = {
            "id": "ev_btc_s",
            "slug": f"bitcoin-above-on-{fut_dt.strftime('%B').lower()}-{fut_dt.day}",
            "title": f"Bitcoin above ___ on {fut_lbl}?",
            "active": True,
            "closed": False,
            "enableOrderBook": True,
            "acceptingOrders": True,
            "endDate": fut_iso,
            "markets": [
                {
                    "id": "btc_s1",
                    "conditionId": "0xbs1",
                    "question": f"Will the price of Bitcoin be above $54,000 on {fut_lbl}?",
                    "groupItemTitle": "54,000",
                    "description": bn_desc,
                    "resolutionSource": "https://www.binance.com/en/trade/BTC_USDT",
                    "clobTokenIds": json.dumps(["bs_y1", "bs_n1"]),
                    "outcomes": json.dumps(["Yes", "No"]),
                    "active": True,
                    "closed": False,
                    "enableOrderBook": True,
                    "acceptingOrders": True,
                    "endDate": fut_iso,
                },
                {
                    "id": "btc_s2",
                    "conditionId": "0xbs2",
                    "question": f"Will the price of Bitcoin be above $56,000 on {fut_lbl}?",
                    "groupItemTitle": "56,000",
                    "description": bn_desc,
                    "resolutionSource": "https://www.binance.com/en/trade/BTC_USDT",
                    "clobTokenIds": json.dumps(["bs_y2", "bs_n2"]),
                    "outcomes": json.dumps(["Yes", "No"]),
                    "active": True,
                    "closed": False,
                    "enableOrderBook": True,
                    "acceptingOrders": True,
                    "endDate": fut_iso,
                },
            ],
        }
        f_cms = normalize_universe_to_canonical_markets([f_ev])
        self.assertIsNotNone(parse_strike_contract(f_cms[0]))
        self.assertIsNotNone(parse_strike_contract(f_cms[1]))
        di = collect_candidate_token_ids_d_to_i(wx_cms + f_cms, now_ts=now_f)
        self.assertEqual(len(di["H"]), 4)
        self.assertEqual(len(di["F"]), 4)

    def test_04_pure_r0_config_invariant_cm_b3_unpaused_and_unsafe_sleeves_paused(self) -> None:
        cfg = json.loads(Path("config/polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        rb = cfg["riskless_boxes"]
        paused = set(rb["paused_riskless_sleeves"])
        # Pure-R0 deterministic barrier monotonicity unpaused
        self.assertNotIn("CM_B3_PYTH_BARRIER_BOX", paused)
        # All 17 historical losing / unsafe / unhedged sleeves strictly remain paused
        for blocked_sleeve in (
            "GAS1_AAA_GASOLINE_LOCK",
            "W_PRUNE1_NR0_BASKET",
            "W_SOLAR1_POST_2351_LOCK",
            "W2_FORECAST_TAIL",
            "SOC1_THREE_WAY_REGULATION_SYNTHETIC_BOX",
            "SOC1_THREE_WAY_REGULATION_BOX",
            "SOC2_EXACT_SCORE_2D_LATTICE",
            "SOC2_SCORE_TOTAL_BTTS_LATTICE",
            "B4_TOUCHED_BARRIER_WICK_LOCK",
            "MKR_REWARD_LOCKED_CARRY",
            "D1_MAKER_ANCHOR_BOX",
            "ZERO_FEE_MAKER_ANCHOR_BOX",
            "NR0_ALL_YES_COMPLETE_SET",
            "NR0_ZERO_FEE_SLATE_ARB",
        ):
            self.assertIn(blocked_sleeve, paused, f"Unsafe sleeve {blocked_sleeve} MUST remain paused!")
        self.assertFalse(rb.get("enable_two_leg_maker_anchor_boxes", True))
        # PCL-030 / v11.5 (Owner-Authorized): Fam L LP_2A enabled ONLY under strict portfolio/scratch/daily caps
        if rb.get("enable_v8_lp_2a_cover_floor_complete_set", False):
            self.assertLessEqual(float(rb.get("v8_lp_2a_max_total_nav_pct", 1.0)), 0.75)
            self.assertLessEqual(float(rb.get("v8_lp_2a_max_scratch_loss_usd", 99.0)), 1.50)
            self.assertTrue(bool(rb.get("enable_r1_daily_loss_breaker", False)))
        if rb.get("enable_guarded_r1_canaries_live", False):
            self.assertLessEqual(float(rb.get("r1_max_nav_pct", 1.0)), 0.06)
            self.assertLessEqual(float(rb.get("s2_max_candle_nav_pct", 1.0)), 0.05)

    def test_05_alpha124_ws_watch_balanced_quotas_prevent_b3_starvation(self) -> None:
        from src.polymarket_research.alpha_124_shadow_daemon import Alpha124ShadowDaemon

        now_f = time.time()
        fut = now_f + 86400.0
        # Simulate 400 B3 rungs (800 tokens) + 200 PythH rungs (400 tokens) + CAL1 + NR2 + SP3 + MACRO
        b3 = {f"b{i}": SimpleNamespace(end_ts=fut + i, yes_token=f"100000000000000{i:04d}1", no_token=f"100000000000000{i:04d}2", market_id=f"bm{i}", uma_resolution_status="") for i in range(400)}
        pyth = {f"p{i}": SimpleNamespace(end_ts=fut + i, yes_token=f"200000000000000{i:04d}1", no_token=f"200000000000000{i:04d}2", market_id=f"pm{i}", uma_resolution_status="") for i in range(200)}
        cal1 = {"c0": SimpleNamespace(rungs=[SimpleNamespace(end_ts=fut, yes_token=f"300000000000000{i:04d}1", no_token=f"300000000000000{i:04d}2", market_id=f"cm{i}") for i in range(30)])}
        nr2 = {"n0": SimpleNamespace(end_ts=fut, is_closed_convert_safe=True, brackets=[{"no_token": f"400000000000000{i:04d}2", "yes_token": f"400000000000000{i:04d}1", "market_id": f"nm{i}"} for i in range(40)])}
        ms = {"g0": SimpleNamespace(legs=[SimpleNamespace(token_id=f"500000000000000{i:04d}1", market_id=f"sm{i}") for i in range(6)])}
        dummy = SimpleNamespace(
            single_scan=False,
            barrier_rungs=b3,
            pyth_barrier_rungs=pyth,
            pyth_close_ladders={},
            cal1_ladders=cal1,
            negrisk_convert_slates=nr2,
            nba_games={},
            multi_sport_games=ms,
            fomc_truth_legs=[{"token_id": "60000000000000000001", "market_id": "fm1"}],
            oil_senate_truth_legs=[],
        )
        with tempfile.TemporaryDirectory() as td:
            out_file = Path(td) / "alpha124_ws_watch_tokens.json"
            n = Alpha124ShadowDaemon._export_alpha124_ws_watch_tokens(dummy, now_ts=now_f, max_tokens=1000, out_path=out_file)
            self.assertEqual(n, 1000)
            bs = json.loads(out_file.read_text(encoding="utf-8"))["by_sleeve"]
            self.assertGreaterEqual(bs.get("B3", 0), 220)
            self.assertGreaterEqual(bs.get("PythH", 0), 260)
            self.assertGreater(bs.get("CAL1", 0), 0)
            self.assertGreater(bs.get("NR2", 0), 0)
            self.assertGreater(bs.get("SP3", 0), 0)
            self.assertGreater(bs.get("MACRO", 0), 0)

    def test_06_v108_r1_leak_fixes_d1_per_asset_grad8_and_idle_cash_sll_sizing(self) -> None:
        from src.polymarket_research.holistic_strategy_governance import (
            DEFAULT_HOLISTIC_CONFIG,
            _deep_merge_validated,
        )
        from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester
        from src.polymarket_research.riskless_protocol_v2_expansion import compute_sll_entry_budget
        from src.polymarket_research.stage_c_zero_loss_velocity import (
            check_strict_pure_riskless_candidate_gate,
            evaluate_d1_and_r0_box_graduation_gate,
            evaluate_sll_maker_r0_graduation_gate,
        )

        cfg = json.loads(Path("config/polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        validated = _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, cfg)
        rb = validated["riskless_boxes"]
        self.assertGreaterEqual(int(rb["s2_maker_max_concurrent_slots"]), 6)
        self.assertAlmostEqual(float(rb["sll_liquid_zero_ask_min_vol24_usd"]), 250.0, places=4)
        self.assertEqual(int(rb["sll_liquid_zero_ask_max_active_slots"]), 16)

        harv = object.__new__(PolymarketLiveHarvester)
        harv.dry_run = False
        harv.closed_positions = []
        harv.active_positions = {}
        harv.pending_entry_intents = {}
        harv._prepost_sll_reserved_usd = {}
        harv._current_equity_tier = "SCALE"
        harv.max_exposure = 246.29
        harv.enforce_gatling_sizing = True
        harv.enforce_gatling_fast_gun_reserve = True
        harv.enforce_bond1_smart_queue = False
        harv._is_v5_unleashed_active = lambda: True
        harv.executor = SimpleNamespace(client=SimpleNamespace())

        # 1. Live F4 mandate pauses S2_RTDS_EXACT_TWAP_INTEGRATOR; isolated S2 config accepts pre-$0.99 Maker up to 38.5s while Taker stays <=25.5s & 300s rejected
        s2_early = {"sleeve_source": "S2_RTDS_EXACT_TWAP_INTEGRATOR", "box_type": "SINGLE_LEG_MAKER_LOCK", "p_model": 0.9995, "rem_sec": 34.0, "s2_n_locked": 26}
        self.assertEqual(check_strict_pure_riskless_candidate_gate(harv, s2_early, rb, is_maker=True), "PURE_RISKLESS_S2_TWAP_LIVE_DISABLED:S2_RTDS_EXACT_TWAP_INTEGRATOR")
        rb_s2_test = {
            **rb,
            "enable_s2_twap_lock_live": True,
            "paused_riskless_sleeves": [s for s in rb.get("paused_riskless_sleeves", []) if "S2_" not in str(s).upper()],
        }
        self.assertIsNone(check_strict_pure_riskless_candidate_gate(harv, s2_early, rb_s2_test, is_maker=True))
        self.assertIsNotNone(check_strict_pure_riskless_candidate_gate(harv, s2_early, rb_s2_test, is_maker=False))
        self.assertIsNotNone(check_strict_pure_riskless_candidate_gate(harv, {**s2_early, "rem_sec": 300.0}, rb_s2_test, is_maker=True))

        # 2. B2 guarded 20m-4h 0%-fee Maker accepted at p>=0.994; with fillable bands disabled, Taker stays <=1200s & p=0.985 rejected
        b2_2h = {"sleeve_source": "B2_BARRIER_NO_LOCK", "box_type": "SINGLE_LEG_MAKER_LOCK", "p_model": 0.995, "rem_sec": 7200.0}
        self.assertIsNone(check_strict_pure_riskless_candidate_gate(harv, b2_2h, rb, is_maker=True))
        rb_b2_strict = {**rb, "enable_guarded_r1_fillable_bands": False}
        self.assertIsNotNone(check_strict_pure_riskless_candidate_gate(harv, b2_2h, rb_b2_strict, is_maker=False))
        self.assertIsNotNone(check_strict_pure_riskless_candidate_gate(harv, {**b2_2h, "p_model": 0.985}, rb_b2_strict, is_maker=True))
        ok_b2_m, _, _ = evaluate_sll_maker_r0_graduation_gate(
            harv, b2_2h, "B2_BARRIER_NO_LOCK", {}, rb, rb, enforce_paused_mkr=True, riskless_only_mode=True
        )
        self.assertTrue(ok_b2_m)

        # 3. D1 per-asset Grad-8 admits undefeated SOL (25W/0L) even when aggregate D1 sleeve has legacy BTC losses
        by_sl_legacy = {"D1_SAME_ORACLE_DOMINANCE_BOX": {"closed": 115, "wins": 109, "losses": 6, "grad8_live_promoted": False}}
        by_da = {
            "SOL": {"closed": 25, "wins": 25, "losses": 0, "win_rate_pct": 100.0, "realized_pnl_t1000_usd": 142.12, "legging_adjusted_pnl_t1000_usd": 132.91},
            "BTC": {"closed": 32, "wins": 27, "losses": 5, "win_rate_pct": 84.38, "realized_pnl_t1000_usd": 209.14, "legging_adjusted_pnl_t1000_usd": 204.9},
        }
        rb_no_mandate = {
            **rb,
            "standing_r0_mandate_graduation_enabled": False,
            "paused_riskless_sleeves": [
                s for s in (rb.get("paused_riskless_sleeves") or [])
                if str(s).strip().upper() != "D1_SAME_ORACLE_DOMINANCE_BOX"
            ],
        }
        ok_sol, _, _ = evaluate_d1_and_r0_box_graduation_gate(
            harv, {"rule_verified": True}, box_type="DOMINANCE", sleeve_src="D1_SAME_ORACLE_DOMINANCE_BOX",
            cand_asset="SOL", zero_fee_box=True, zf_c1_merge_ok=False, zf1_cap=0.995, ft_cert_2l=False,
            by_sl_map=by_sl_legacy, by_da_map=by_da, exp_d1={"SOL", "XRP"}, rb_gov_m=rb_no_mandate,
            rcfg_b1={}, enforce_paused_rb=True, riskless_only_mode=True, now_ts=time.time(),
        )
        ok_btc, _, rsn_btc = evaluate_d1_and_r0_box_graduation_gate(
            harv, {"rule_verified": True}, box_type="DOMINANCE", sleeve_src="D1_SAME_ORACLE_DOMINANCE_BOX",
            cand_asset="BTC", zero_fee_box=True, zf_c1_merge_ok=False, zf1_cap=0.995, ft_cert_2l=False,
            by_sl_map=by_sl_legacy, by_da_map=by_da, exp_d1={"SOL", "XRP"}, rb_gov_m=rb_no_mandate,
            rcfg_b1={}, enforce_paused_rb=True, riskless_only_mode=True, now_ts=time.time(),
        )
        self.assertTrue(ok_sol)
        self.assertFalse(ok_btc)
        self.assertEqual(rsn_btc, "D1_NOT_YET_8_OF_8_GRADUATED")

        # 4. Idle-cash BOND1 FIFO #1 scaling: unverified/micro-vol ($200) stays <=$13, verified vol24=$300 or total_vol=$1200 scales up to <=$32 (<=15% NAV)
        now_u = time.time()
        bud_unv, _, _ = compute_sll_entry_budget(
            harv, "BOND1_UMA_RESOLUTION_CARRY", "m_unv", 246.29, True, True, rb, {}, validated, 7200.0, now_u
        )
        self.assertLessEqual(bud_unv, 13.05)
        bud_liq, _, _ = compute_sll_entry_budget(
            harv, "BOND1_UMA_RESOLUTION_CARRY", "m_liq", 246.29, True, True, rb, {}, validated, 7200.0, now_u,
            candidate_box={"volume_24h_usd": 300.0, "umaResolutionStatus": "proposed", "deterministic_clinch_verified": True, "p_model": 0.9995, "ask_depth_usd": 0.0},
            has_active_asks=False, ask_depth_usd=0.0,
        )
        self.assertGreaterEqual(bud_liq, 20.0)
        self.assertLessEqual(bud_liq, 32.01)
        bud_tot, _, _ = compute_sll_entry_budget(
            harv, "BOND1_UMA_RESOLUTION_CARRY", "m_tot", 246.29, True, True, rb, {}, validated, 7200.0, now_u,
            candidate_box={"volume_24h_usd": 100.0, "total_volume_usd": 1200.0, "umaResolutionStatus": "proposed", "deterministic_clinch_verified": True, "p_model": 0.9995, "ask_depth_usd": 0.0},
            has_active_asks=False, ask_depth_usd=0.0,
        )
        self.assertGreaterEqual(bud_tot, 20.0)
        self.assertLessEqual(bud_tot, 32.01)


if __name__ == "__main__":
    unittest.main()
