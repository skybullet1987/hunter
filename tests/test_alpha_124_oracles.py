#!/usr/bin/env python3
"""
Unit Tests for Polymarket Alpha-124 Oracle Parsers & Pricing Kernels
====================================================================
Verifies bit-for-bit parity against every official Polymarket contract example:
  1. Weather METAR parser (`SPECI` exclusion, 8-digit T-group tenths of °C,
     body integer °C fallback, °C -> °F conversion, and half-up rounding).
  2. One-Touch Barrier First-Passage monotonicity (`P_touch >= P_terminal`,
     `P_touch(K1) > P_touch(K2)` for `S < K1 < K2`).
  3. Multi-Strike SVI Breeden-Litzenberger digital probability & monotonicity box detector.
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

import sys
from datetime import datetime, timezone
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.polymarket_research.barrier_onetouch_svi_engine import (
    first_passage_touch_prob,
    parse_barrier_direction,
    parse_strike_from_text,
)
from src.polymarket_research.multistrike_svi_scalper import (
    detect_ladder_monotonicity_boxes,
    evaluate_svi_digital_fair_value,
)
from src.polymarket_research.weather_metar_engine import (
    celsius_to_market_int,
    parse_bucket_bounds,
    parse_metar_line,
    round_half_up_polymarket,
)


def test_polymarket_weather_rounding_spec_examples() -> None:
    # Exact examples from Polymarket RJTT Tokyo spec:
    # "13.9°C counts as 14°C; 17.4°C counts as 17°C; 16.5°C counts as 17°C;
    #  −1.7°C counts as −2°C; −8.5°C counts as −8°C."
    assert round_half_up_polymarket(13.9) == 14
    assert round_half_up_polymarket(17.4) == 17
    assert round_half_up_polymarket(16.5) == 17
    assert round_half_up_polymarket(-1.7) == -2
    assert round_half_up_polymarket(-8.5) == -8

    # Exact examples from Polymarket KHOU Houston (°F) spec:
    # "18.3°C is 64.94°F and counts as 65°F; 17.8°C is 64.04°F and counts as 64°F;
    #  19°C is 66.2°F and counts as 66°F; −22.5°C is exactly −8.5°F and counts as −8°F."
    assert celsius_to_market_int(18.3, "F") == 65
    assert celsius_to_market_int(17.8, "F") == 64
    assert celsius_to_market_int(19.0, "F") == 66
    assert celsius_to_market_int(-22.5, "F") == -8


def test_metar_parser_speci_and_t_remark() -> None:
    ref = datetime(2026, 10, 25, 16, 0, tzinfo=timezone.utc)

    # 1. SPECI must be strictly excluded
    speci = parse_metar_line(
        "SPECI RJTT 251545Z 08010KT 9999 SCT015 24/20 Q1016 RMK T02440200",
        "RJTT",
        ref,
        "Asia/Tokyo",
    )
    assert speci is None

    # 2. Routine METAR with 8-digit T-remark (T01390133 = 13.9°C, T10171022 = -1.7°C)
    m_pos = parse_metar_line(
        "METAR KHOU 251253Z 12005KT 10SM FEW033 14/13 A3002 RMK AO2 T01390133",
        "KHOU",
        ref,
        "America/Chicago",
    )
    assert m_pos is not None and m_pos.has_t_remark and abs(m_pos.temp_c - 13.9) < 1e-6

    m_neg = parse_metar_line(
        "KORD 251051Z 29012KT 10SM CLR M02/M02 A3015 RMK AO2 T10171022",
        "KORD",
        ref,
        "America/Chicago",
    )
    assert m_neg is not None and m_neg.has_t_remark and abs(m_neg.temp_c - (-1.7)) < 1e-6

    # 3. Routine METAR without T-remark falls back to body whole °C (18/12 -> 18°C, M11/M17 -> -11°C)
    m_body = parse_metar_line(
        "METAR RJTT 250600Z 08007KT 9999 FEW020 18/12 Q1017 NOSIG",
        "RJTT",
        ref,
        "Asia/Tokyo",
    )
    assert m_body is not None and (not m_body.has_t_remark) and abs(m_body.temp_c - 18.0) < 1e-6

    m_body_neg = parse_metar_line(
        "METAR UUWW 250300Z 18004KT 9999 OVC015 M11/M17 Q1021",
        "UUWW",
        ref,
        "Europe/Moscow",
    )
    assert m_body_neg is not None and abs(m_body_neg.temp_c - (-11.0)) < 1e-6


def test_bucket_bounds_parser() -> None:
    assert parse_bucket_bounds("16°C or below") == ("C", float("-inf"), 16.0)
    assert parse_bucket_bounds("17°C") == ("C", 17.0, 17.0)
    assert parse_bucket_bounds("26°C or higher") == ("C", 26.0, float("inf"))
    assert parse_bucket_bounds("72-73°F") == ("F", 72.0, 73.0)


def test_barrier_and_svi_monotonicity() -> None:
    assert parse_barrier_direction("Will Bitcoin reach $88,000 on October 25?", "↑ 88,000") == "UP"
    assert parse_barrier_direction("Will Bitcoin dip to $76,000 on October 25?", "↓ 76,000") == "DOWN"
    assert parse_strike_from_text("Will Bitcoin reach $88,000 on October 25?") == 88000.0

    p_84k = first_passage_touch_prob(82000.0, 84000.0, 86400.0, 0.45, "UP", wick_vol_multiplier=1.0)
    p_86k = first_passage_touch_prob(82000.0, 86000.0, 86400.0, 0.45, "UP", wick_vol_multiplier=1.0)
    sv_84k = evaluate_svi_digital_fair_value("BTC", 82000.0, 84000.0, 86400.0, dvol_annual_override=0.45)

    assert p_84k > p_86k > 0.0
    # First-passage touch probability must strictly exceed terminal digital probability
    assert p_84k > sv_84k["p_yes"] * 1.6

    # Monotonicity box detector
    arbs = detect_ladder_monotonicity_boxes([
        {"strike": 80000.0, "is_downward": False, "market_id": "1", "yes_token": "ty1", "no_token": "tn1", "ask_yes": 0.55, "ask_no": 0.46},
        {"strike": 82000.0, "is_downward": False, "market_id": "2", "yes_token": "ty2", "no_token": "tn2", "ask_yes": 0.62, "ask_no": 0.39},
    ])
    assert len(arbs) == 1 and arbs[0]["box_cost_net"] < 0.996


def test_svi_sticky_delta_no_butterfly_arb_on_sol_and_xrp() -> None:
    from src.polymarket_research.deribit_svi_surface import (
        SVIParams,
        compute_breeden_litzenberger_digital,
        scale_svi_sticky_delta,
    )

    t_5d = 5.0 / 365.25
    # Realistic Deribit BTC 5-day SVI slice (~44% ATM IV, moderate downside skew)
    w_atm = (0.44 ** 2) * t_5d
    btc_svi = SVIParams(
        a=w_atm * 0.82,
        b=w_atm * 0.42,
        rho=-0.18,
        m=0.0,
        sigma=0.06,
        t_years=t_5d,
        forward_price=84000.0,
        calibrated_at=1000.0,
    )
    sol_svi = scale_svi_sticky_delta(btc_svi, 1.75, 103.5)
    xrp_svi = scale_svi_sticky_delta(btc_svi, 1.85, 2.15)

    # ATM vol must scale linearly by mult
    assert abs(sol_svi.implied_vol(0.0) - btc_svi.implied_vol(0.0) * 1.75) < 1e-6
    assert abs(xrp_svi.implied_vol(0.0) - btc_svi.implied_vol(0.0) * 1.85) < 1e-6

    # SOL > $100 at Spot=$103.5 over 5 days (~3.4% ITM at ~77% annual vol) must NEVER inflate to 0.82!
    p_sol_100 = compute_breeden_litzenberger_digital(103.5, 100.0, t_5d, sol_svi)
    assert 0.50 <= p_sol_100 <= 0.68, f"Expected realistic SOL > $100 digital prob, got {p_sol_100}"


def test_kmia_convective_rain_cold_pool_bias_guard() -> None:
    from datetime import date, timedelta
    from src.polymarket_research.weather_metar_engine import (
        WeatherBucket,
        WeatherEventSpec,
        compute_weather_probabilities,
    )

    eval_utc = datetime(2026, 10, 25, 17, 0, tzinfo=timezone.utc)  # 13:00 EDT midday shower
    kmia_rain = parse_metar_line(
        "METAR KMIA 251653Z 07009KT 6SM RA SCT025CB BKN050 OVC110 25/21 A3004 RMK AO2 SLP173 CB OHD MOV SW P0004 T02500211",
        "KMIA",
        eval_utc,
        "America/New_York",
    )
    assert kmia_rain is not None and kmia_rain.has_convective_precip is True

    buckets = [
        WeatherBucket("m1", "c1", "78-79°F", "78-79°F", "y1", "n1", "F", 78.0, 79.0),
        WeatherBucket("m2", "c2", "80-81°F", "80-81°F", "y2", "n2", "F", 80.0, 81.0),
        WeatherBucket("m3", "c3", "82-83°F", "82-83°F", "y3", "n3", "F", 82.0, 83.0),
        WeatherBucket("m4", "c4", "84°F or higher", "84°F+", "y4", "n4", "F", 84.0, float("inf")),
    ]
    spec = WeatherEventSpec(
        event_id="ev_mia",
        slug="miami-oct-25",
        series_slug="miami-daily-weather",
        title="Highest temperature in Miami on October 25?",
        icao="KMIA",
        city="Miami",
        lat=25.7959,
        lon=-80.2870,
        tz_name="America/New_York",
        obs_date=date(2026, 10, 25),
        metric="HIGH",
        unit="F",
        fee_type="zero_fees",
        end_date_iso="2026-10-26T04:00:00Z",
        buckets=buckets,
    )
    # 60-member ensemble forecasting sunny post-shower rebound to 28.3°C (83°F) at 19Z-20Z
    base_hr = int(datetime(2026, 10, 25, 17, 0, tzinfo=timezone.utc).timestamp())
    ens_hourly = {
        base_hr + h * 3600: [27.3 + (0.9 if h in (2, 3) else 0.2) + (m - 30) * 0.02 for m in range(60)]
        for h in range(0, 10)
    }
    res = compute_weather_probabilities(spec, eval_utc, [kmia_rain], ens_hourly)
    assert res["convective_cold_pool"] is True
    assert res["bias_c"] >= -0.50
    assert res["ensemble_member_count"] == 60
    # 78-79°F must NOT be inflated to 92.6% by the transient midday shower!
    assert res["probs"][0] < 0.35


def test_anchored_strike_regex_ignores_dates() -> None:
    from src.polymarket_research.multistrike_svi_scalper import _extract_threshold_strike

    assert parse_strike_from_text("Will Bitcoin hit a new high on October 30, 2026?", "") is None
    assert parse_strike_from_text("Will Bitcoin reach 105k on October 30?", "") == 105000.0
    assert _extract_threshold_strike("Will Solana close higher on October 30, 2026?", "October 30") is None
    assert _extract_threshold_strike("Will Solana be above $105 on October 30?", "$105") == 105.0


def test_alpha124_l2_depth_maker_queue_and_gamma_404_settlement(tmp_path: Path, monkeypatch) -> None:
    import asyncio
    import src.polymarket_research.alpha_124_shadow_daemon as a124

    # 1. Thin L1 depth ($11) and <98% partial fill must be strictly rejected
    thin = a124.walk_l2_book_asks([{"price": "0.22", "size": "50"}], notional_usd=50.0, fee_rate=0.0)
    assert thin["filled"] is False and thin["reason"] == "THIN_L1_DEPTH"

    partial = a124.walk_l2_book_asks([{"price": "0.50", "size": "60"}], notional_usd=50.0, fee_rate=0.0)
    assert partial["filled"] is False and partial["reason"] == "INSUFFICIENT_DEPTH"

    good = a124.walk_l2_book_asks([{"price": "0.50", "size": "250"}], notional_usd=50.0, fee_rate=0.0)
    assert good["filled"] is True and good["fill_ratio"] == 1.0

    # 2. Resting Maker queue + Gamma 404 settlement
    monkeypatch.setattr(a124, "STATE_FILE", tmp_path / "state.json")
    monkeypatch.setattr(a124, "LEDGER_FILE", tmp_path / "ledger.jsonl")
    monkeypatch.setattr(a124, "OPPS_FILE", tmp_path / "opps.json")

    async def _run_sim() -> None:
        d = a124.Alpha124ShadowDaemon(single_scan=True)
        d.spots["BTC"] = 84000.0
        books = {
            "tok_m1": {"bids": [{"price": "0.48", "size": "200"}], "asks": [{"price": "0.50", "size": "200"}]},
        }

        async def fake_fetch_json(url: str, timeout: float = 5.0):
            if "/book?token_id=tok_m1" in url:
                return books["tok_m1"]
            if "/book?token_id=tok_w1_closed" in url:
                return None  # Simulates 404 on closed Polymarket Weather market
            if "/markets/mkt_w1" in url:
                return {
                    "id": "mkt_w1",
                    "closed": True,
                    "umaResolutionStatus": "resolved",
                    "clobTokenIds": '["tok_w1_closed", "tok_w1_no"]',
                    "outcomePrices": '["1", "0"]',
                }
            return None

        monkeypatch.setattr(d, "fetch_json", fake_fetch_json)
        posted = await d.post_shadow_maker_entry(
            sleeve="M1_SVI_MAKER_SCALP",
            dedupe_key="M1_test_YES",
            asset="BTC",
            title="BTC above $84,000?",
            side_label="YES",
            token_id="tok_m1",
            p_model=0.58,
            close_ts=1999999999.0,
            extra={"market_id": "m_btc", "strike": 84000.0, "is_downward": False},
        )
        assert posted is True
        assert len(d.pending_maker_orders) == 1
        assert len(d.open_positions) == 0  # Must NOT fill immediately!

        # Age order 15s while ask is still 0.50 (> resting_bid 0.49) -> still resting
        oid = next(iter(d.pending_maker_orders))
        d.pending_maker_orders[oid]["created_ts"] -= 15.0
        monkeypatch.setattr(
            a124,
            "evaluate_svi_digital_fair_value",
            lambda *args, **kwargs: {"p_yes": 0.58, "p_no": 0.42, "iv_annual": 0.45, "z_sigma": 0.5, "source": "TEST"},
        )
        await d.manage_pending_maker_orders()
        assert len(d.pending_maker_orders) == 1 and len(d.open_positions) == 0

        # Now trade through resting_bid (best_ask drops to 0.49 while SVI edge remains valid) -> passive Maker fill!
        books["tok_m1"] = {"bids": [{"price": "0.48", "size": "200"}], "asks": [{"price": "0.49", "size": "150"}]}
        await d.manage_pending_maker_orders()
        assert len(d.pending_maker_orders) == 0 and len(d.open_positions) == 1

        # Add closed Weather position whose /book returns 404 -> settles via Gamma /markets/mkt_w1!
        d.open_positions["W1_test"] = {
            "position_id": "W1_test",
            "dedupe_key": "W1_ev_mkt_w1",
            "sleeve": "W1_SOLAR_PEAK_LOCK",
            "asset_or_city": "Tokyo_RJTT",
            "title": "Tokyo 21°C",
            "side": "YES",
            "token_id": "tok_w1_closed",
            "fee_rate": 0.0,
            "entry_ts": 1000.0,
            "close_ts": 2000.0,
            "p_model_entry": 0.92,
            "entry_eff_px_t1000": 0.80,
            "entry_vwap_t1000": 0.80,
            "maker_tp_px": 0.98,
            "tier_fills": {"T1000": {"spent_usd": 100.0, "fee_usd": 0.0, "shares": 125.0}},
            "extra": {"market_id": "mkt_w1"},
            "status": "OPEN",
        }
        await d.manage_open_positions()
        assert "W1_test" not in d.open_positions
        settled_w1 = [p for p in d.closed_positions if p["position_id"] == "W1_test"]
        assert len(settled_w1) == 1 and settled_w1[0]["won"] is True and settled_w1[0]["tier_pnls_usd"]["T1000"] == 25.0

    asyncio.run(_run_sim())


def test_live_executor_min_price_floor_zero_fees_neg_risk_and_maker_entry(tmp_path: Path) -> None:
    from src.polymarket_research.polymarket_live_executor import PolymarketLiveExecutor

    ex = PolymarketLiveExecutor(dry_run=True, ledger_path=tmp_path / "dry.jsonl")
    # 1. Verify custom min_price_floor=0.20 + zero_fees (rate=0.0, exp=0.0) + neg_risk=True succeeds
    book_25c = {"asks": [{"price": "0.25", "size": "500"}], "bids": [{"price": "0.24", "size": "500"}]}
    res = ex.execute_snipe_order(
        token_id="12345678901234567890",
        target_token="YES",
        notional_usd=25.0,
        target_price=0.25,
        trade_id="TEST_W2_ZERO_FEE",
        market_fee_rate=0.0,
        market_fee_exponent=0.0,
        min_price_floor=0.15,
        max_price_ceiling=0.65,
        prefetched_book=book_25c,
        neg_risk=True,
    )
    assert res.success is True and res.fee_usd == 0.0
    assert ex.get_token_neg_risk("12345678901234567890") is True

    # 2. Verify passive Maker entry dry-run quantization and >=5 share lot enforcement
    m_res = ex.post_maker_entry_order(
        token_id="12345678901234567890",
        price=0.42,
        notional_usd=25.0,
        neg_risk=True,
    )
    assert m_res["success"] is True and m_res["shares"] == 59.0 and m_res["post_only"] is True


def test_same_oracle_dominance_box_math_equal_shares_and_strike_guard() -> None:
    from src.polymarket_research.same_oracle_dominance_box import (
        compute_dominance_box_payout_from_close,
        determine_dominance_legs,
        parse_authoritative_open_price,
        parse_twap_candle_event,
        walk_equal_shares_dominance_box,
    )

    ev_15m = {
        "title": "Ethereum Up or Down - 7:00PM-7:15PM ET",
        "markets": [
            {
                "id": "6033093",
                "conditionId": "0xc15",
                "question": "Ethereum Up or Down - 7:00PM-7:15PM ET",
                "eventStartTime": "2026-10-25T23:00:00Z",
                "endDate": "2026-10-25T23:15:00Z",
                "outcomes": '["Up", "Down"]',
                "clobTokenIds": '["tok_15m_up", "tok_15m_dn"]',
                "feesEnabled": True,
                "feeSchedule": {"rate": 0.07, "exponent": 1.0},
                "cryptoMarketConfig": {"twapEnabled": True, "twapLookbackSeconds": 60},
                "resolutionSource": "https://data.chain.link/streams/eth-usd-twap-60s-streams",
            }
        ],
    }
    ev_5m = {
        "title": "Ethereum Up or Down - 7:10PM-7:15PM ET",
        "markets": [
            {
                "id": "6033145",
                "conditionId": "0xc5",
                "question": "Ethereum Up or Down - 7:10PM-7:15PM ET",
                "eventStartTime": "2026-10-25T23:10:00Z",
                "endDate": "2026-10-25T23:15:00Z",
                "outcomes": '["Up", "Down"]',
                "clobTokenIds": '["tok_5m_up", "tok_5m_dn"]',
                "feesEnabled": True,
                "feeSchedule": {"rate": 0.07, "exponent": 1.0},
                "cryptoMarketConfig": {"twapEnabled": True, "twapLookbackSeconds": 60},
                "resolutionSource": "https://data.chain.link/streams/eth-usd-twap-60s-streams",
            }
        ],
    }
    m15 = parse_twap_candle_event(ev_15m, "ETH", "15m")
    m5 = parse_twap_candle_event(ev_5m, "ETH", "5m")
    assert m15 is not None and m5 is not None

    # Non-TWAP (e.g. Binance spot) must be rejected
    ev_bad = {"markets": [{**ev_5m["markets"][0], "cryptoMarketConfig": {"twapEnabled": False}, "resolutionSource": "binance"}]}
    assert parse_twap_candle_event(ev_bad, "ETH", "5m") is None

    # Authoritative 60s-TWAP guard strictly rejects legacy crypto-price spot payloads and unclosed Gamma events
    assert parse_authoritative_open_price({"openPrice": 2393.534264, "completed": False, "cached": True}) is None
    assert parse_authoritative_open_price([{"closed": False, "eventMetadata": {"finalPrice": 2393.534264}}]) is None
    assert parse_authoritative_open_price([{"closed": True, "eventMetadata": {"finalPrice": 2393.534264}}]) == 2393.534264

    # Case 1: K_15m > K_5m -> 5M_UP + 15M_DOWN
    dom = determine_dominance_legs(m15, 2393.5343, m5, 2392.8455)
    assert dom is not None and dom["regime"] == "5M_UP_PLUS_15M_DOWN"
    assert dom["leg_a"]["token_id"] == "tok_5m_up" and dom["leg_b"]["token_id"] == "tok_15m_dn"

    # Payout across all 3 regions of R must be >= $1.00 (and $2.00 inside [K_low, K_high))
    assert compute_dominance_box_payout_from_close(2389.55, dom["k_low"], dom["k_high"]) == 1.0
    assert compute_dominance_box_payout_from_close(2393.10, dom["k_low"], dom["k_high"]) == 2.0
    assert compute_dominance_box_payout_from_close(2399.00, dom["k_low"], dom["k_high"]) == 1.0

    # Equal-share L2 walk caps to thinner leg (45 shares) and includes both 7% p(1-p) taker fees
    w_box = walk_equal_shares_dominance_box(
        asks_a_raw=[{"price": "0.35", "size": "45"}],
        asks_b_raw=[{"price": "0.56", "size": "200"}],
        target_budget_usd=100.0,
        max_box_cost_net=0.995,
    )
    assert w_box["filled"] is True
    assert w_box["shares"] == 45
    assert w_box["leg_a_walk"]["shares"] == 45 and w_box["leg_b_walk"]["shares"] == 45
    assert w_box["box_cost_net"] < 0.95 and w_box["guaranteed_min_profit_usd"] > 2.0

    # Expensive box (> $0.995) is rejected
    w_exp = walk_equal_shares_dominance_box(
        asks_a_raw=[{"price": "0.52", "size": "200"}],
        asks_b_raw=[{"price": "0.47", "size": "200"}],
        target_budget_usd=100.0,
        max_box_cost_net=0.995,
    )
    assert w_exp["filled"] is False

    # Regression (SOL D1_QUIET_BOOK_BOX 23:56 UTC): 11 shares @ $0.90 + 138 @ $0.91 with Leg B @ $0.07 ($13.50 budget, 0.985 cap)
    # 11 x $0.07 = $0.77 Leg B is below Polymarket's $1 marketable-BUY minimum -> must reject (would leave a naked leg).
    from src.polymarket_research.polymarket_live_executor import PolymarketLiveExecutor
    w_sol_sub1 = walk_equal_shares_dominance_box(
        asks_a_raw=[{"price": "0.90", "size": "11"}, {"price": "0.91", "size": "138.36"}],
        asks_b_raw=[{"price": "0.07", "size": "66.7"}],
        target_budget_usd=13.50,
        max_box_cost_net=0.985,
        min_shares=8,
        min_box_notional_usd=7.0,
    )
    assert w_sol_sub1["filled"] is False
    assert w_sol_sub1["reason"] == "LEG_BELOW_1USD_MIN"

    # Same trim geometry with a >= $1 Leg B: must trim to the 11 L1 shares so worst_px never breaches 0.985.
    w_sol_trim = walk_equal_shares_dominance_box(
        asks_a_raw=[{"price": "0.86", "size": "11"}, {"price": "0.88", "size": "138.36"}],
        asks_b_raw=[{"price": "0.10", "size": "66.7"}],
        target_budget_usd=13.50,
        max_box_cost_net=0.985,
        min_shares=8,
        min_box_notional_usd=7.0,
    )
    assert w_sol_trim["filled"] is True
    assert w_sol_trim["shares"] == 11
    assert w_sol_trim["leg_a_walk"]["worst_px"] == 0.86
    assert w_sol_trim["leg_b_walk"]["worst_px"] == 0.10
    assert w_sol_trim["box_cost_net"] <= 0.985
    ex_dry = PolymarketLiveExecutor(dry_run=True)
    r_exec_trim = ex_dry.execute_atomic_dominance_box(
        box_id="D1_SOL_TRIM_TEST",
        leg_a_token_id="tok_sol_15m_up",
        leg_a_label="15M_UP",
        leg_a_limit_price=w_sol_trim["leg_a_walk"]["worst_px"],
        leg_b_token_id="tok_sol_5m_dn",
        leg_b_label="5M_DOWN",
        leg_b_limit_price=w_sol_trim["leg_b_walk"]["worst_px"],
        shares=w_sol_trim["shares"],
        max_box_cost_net=0.985,
    )
    assert r_exec_trim["success"] is True

    # If L1 has < min_shares (e.g. only 4 shares @ $0.90) and L2 worst_px breaches 0.985, walker cleanly rejects
    w_sol_too_thin = walk_equal_shares_dominance_box(
        asks_a_raw=[{"price": "0.90", "size": "4"}, {"price": "0.91", "size": "138.36"}],
        asks_b_raw=[{"price": "0.07", "size": "66.7"}],
        target_budget_usd=13.50,
        max_box_cost_net=0.985,
        min_shares=8,
        min_box_notional_usd=7.0,
    )
    assert w_sol_too_thin["filled"] is False and w_sol_too_thin["reason"] == "WORST_LIMIT_COST_ABOVE_CAP"


def test_alpha124_d1_same_oracle_dominance_box_entry_and_settlement(tmp_path: Path, monkeypatch) -> None:
    import asyncio
    import src.polymarket_research.alpha_124_shadow_daemon as a124
    from src.polymarket_research.same_oracle_dominance_box import TwapCandleMarketSpec

    monkeypatch.setattr(a124, "STATE_FILE", tmp_path / "state_d1.json")
    monkeypatch.setattr(a124, "LEDGER_FILE", tmp_path / "ledger_d1.jsonl")
    monkeypatch.setattr(a124, "OPPS_FILE", tmp_path / "opps_d1.json")

    async def _sim_d1() -> None:
        d = a124.Alpha124ShadowDaemon(single_scan=True)
        now_sim = 1792970000.0
        end_sim = now_sim + 180.0
        m15 = TwapCandleMarketSpec(
            asset="ETH", horizon="15m", market_id="6033093", condition_id="0xc15",
            title="ETH 15m", start_iso="2026-10-25T23:00:00Z", end_iso="2026-10-25T23:15:00Z",
            start_ts=end_sim - 900.0, end_ts=end_sim, up_token="tok_15m_up", down_token="tok_15m_dn",
            fee_rate=0.07, fee_exponent=1.0, neg_risk=False, twap_lookback_sec=60,
            resolution_source="https://data.chain.link/streams/eth-usd-twap-60s-streams",
        )
        m5 = TwapCandleMarketSpec(
            asset="ETH", horizon="5m", market_id="6033145", condition_id="0xc5",
            title="ETH 5m", start_iso="2026-10-25T23:10:00Z", end_iso="2026-10-25T23:15:00Z",
            start_ts=end_sim - 300.0, end_ts=end_sim, up_token="tok_5m_up", down_token="tok_5m_dn",
            fee_rate=0.07, fee_exponent=1.0, neg_risk=False, twap_lookback_sec=60,
            resolution_source="https://data.chain.link/streams/eth-usd-twap-60s-streams",
        )
        d.dominance_pairs[f"ETH_{int(end_sim)}"] = (m15, m5)

        prev_15m_slug = f"slug=eth-updown-5m-{int(round(m15.start_ts)) - 300}"
        prev_5m_slug = f"slug=eth-updown-5m-{int(round(m5.start_ts)) - 300}"

        async def fake_fetch(url: str, timeout: float = 5.0):
            if prev_15m_slug in url:
                return [{"slug": url.split("slug=", 1)[1], "closed": True, "eventMetadata": {"finalPrice": 2390.00}}]
            if prev_5m_slug in url:
                return [{"slug": url.split("slug=", 1)[1], "closed": True, "eventMetadata": {"finalPrice": 2394.00}}]
            if "token_id=tok_15m_up" in url:
                return {"bids": [{"price": "0.52", "size": "150"}], "asks": [{"price": "0.54", "size": "150"}]}
            if "token_id=tok_5m_dn" in url:
                return {"bids": [{"price": "0.38", "size": "150"}], "asks": [{"price": "0.40", "size": "150"}]}
            if "token_id=tok_15m_dn" in url or "token_id=tok_5m_up" in url:
                return {"bids": [{"price": "0.47", "size": "150"}], "asks": [{"price": "0.50", "size": "150"}]}
            if "/markets/6033093" in url:
                # Corridor finish (e.g. 2392.00): 15m UP wins ($1) AND 5m DOWN wins ($1) -> 2X double payout!
                return {
                    "id": "6033093", "closed": True, "umaResolutionStatus": "resolved",
                    "clobTokenIds": '["tok_15m_up", "tok_15m_dn"]', "outcomePrices": '["1", "0"]',
                }
            if "/markets/6033145" in url:
                return {
                    "id": "6033145", "closed": True, "umaResolutionStatus": "resolved",
                    "clobTokenIds": '["tok_5m_up", "tok_5m_dn"]', "outcomePrices": '["0", "1"]',
                }
            return None

        monkeypatch.setattr(d, "fetch_json", fake_fetch)
        opps: list = []
        await d.scan_same_oracle_dominance_boxes(opps, now_ts=now_sim)
        assert len(d.open_positions) == 1
        pos = next(iter(d.open_positions.values()))
        assert pos["sleeve"] == "D1_SAME_ORACLE_DOMINANCE_BOX"
        assert pos["entry_eff_px_t1000"] < 0.995

        # Expire box and verify 2X corridor settlement
        pos["close_ts"] = 1000.0
        await d.manage_open_positions()
        assert len(d.open_positions) == 0 and len(d.closed_positions) == 1
        closed = d.closed_positions[0]
        assert closed["status"] == "SETTLED_DOMINANCE_DOUBLE_2X"
        assert closed["net_payout_per_share"] == 2.0
        assert closed["tier_pnls_usd"]["T1000"] > 100.0

    asyncio.run(_sim_d1())


def test_live_executor_atomic_dominance_box_and_legging_unwind(tmp_path: Path, monkeypatch) -> None:
    from src.polymarket_research.polymarket_live_executor import PolymarketLiveExecutor

    ex = PolymarketLiveExecutor(dry_run=True, ledger_path=tmp_path / "box.jsonl")
    # 1. Dry-run: thinner leg (leg_b_avail=30 < leg_a_avail=120) must dispatch first
    r_ok = ex.execute_atomic_dominance_box(
        box_id="BOX_ETH_1",
        leg_a_token_id="tok_a",
        leg_a_label="15M_UP",
        leg_a_limit_price=0.54,
        leg_b_token_id="tok_b",
        leg_b_label="5M_DOWN",
        leg_b_limit_price=0.40,
        shares=25,
        max_box_cost_net=0.995,
        leg_a_avail_shares=120.0,
        leg_b_avail_shares=30.0,
    )
    assert r_ok["success"] is True and r_ok["leg_1"]["label"] == "5M_DOWN"

    # 2. Pre-flight cap guard rejects box whose limit prices + fees > 0.995
    r_cap = ex.execute_atomic_dominance_box(
        box_id="BOX_EXP",
        leg_a_token_id="tok_a",
        leg_a_label="15M_UP",
        leg_a_limit_price=0.55,
        leg_b_token_id="tok_b",
        leg_b_label="5M_DOWN",
        leg_b_limit_price=0.44,
        shares=25,
        max_box_cost_net=0.995,
    )
    assert r_cap["success"] is False and "WORST_LIMIT_BOX_COST_EXCEEDS_CAP" in r_cap["error"]

    # 3. Live mocked legging failure: Leg 1 fills, Leg 2 FOK rejects -> immediate Leg 1 unwind!
    ex.dry_run = False
    ex.is_authenticated = True

    class FakeClient:
        def __init__(self) -> None:
            self.posts = 0

        def create_order(self, args, options=None):
            return {"token_id": args.token_id, "price": args.price, "size": args.size}

        def post_order(self, signed, order_type):
            self.posts += 1
            if self.posts == 1:
                return {"orderID": "OID_LEG1_FILLED"}
            return {"errorMsg": "FOK order couldn't be fully filled"}

    ex.client = FakeClient()
    monkeypatch.setattr(ex, "get_token_tick_size", lambda tid: 0.01)
    monkeypatch.setattr(ex, "get_token_neg_risk", lambda tid, explicit_neg_risk=None: False)
    unwind_calls: list = []

    def fake_unwind(token_id: str, size: float, side: str = "SELL", min_price: float = 0.01, neg_risk=None):
        unwind_calls.append((token_id, size, side, min_price))
        return {"success": True, "orderID": "OID_UNWIND_1", "matched_size": size}

    monkeypatch.setattr(ex, "execute_unwind_order", fake_unwind)
    r_leg = ex.execute_atomic_dominance_box(
        box_id="BOX_LEG_FAIL",
        leg_a_token_id="tok_a",
        leg_a_label="15M_UP",
        leg_a_limit_price=0.54,
        leg_b_token_id="tok_b",
        leg_b_label="5M_DOWN",
        leg_b_limit_price=0.40,
        shares=20,
        max_box_cost_net=0.995,
        leg_a_avail_shares=25.0,
        leg_b_avail_shares=100.0,
    )
    assert r_leg["success"] is False
    assert r_leg["stage"] == "LEG_2_REJECTED_UNWOUND"
    assert r_leg["legged_out"] is True
    assert len(unwind_calls) == 1 and unwind_calls[0][0] == "tok_a" and unwind_calls[0][1] == 20.0


def test_exact_twap_lock_engine_math_and_whipsaw_guard() -> None:
    import math
    from src.polymarket_research.exact_twap_lock_engine import (
        compute_exact_twap_lock_probability,
        student_t_df5_cdf,
    )

    assert abs(student_t_df5_cdf(0.0) - 0.5) < 1e-12
    assert abs(student_t_df5_cdf(2.5) + student_t_df5_cdf(-2.5) - 1.0) < 1e-12
    normal_3 = 0.5 * (1.0 + math.erf(3.0 / math.sqrt(2.0)))
    assert 0.96 < student_t_df5_cdf(3.0) < normal_3  # Fat tails strictly more conservative than Gaussian

    end_ts = 1792970300.0
    now_ts = end_ts - 18.0  # 18s remaining => 42s (70%) of 60s TWAP already banked!
    samples = [(end_ts - 60.0 + i, 2404.50) for i in range(43)]

    lock = compute_exact_twap_lock_probability(
        asset="ETH",
        open_price=2400.123456789012,
        current_usd_spot=2404.60,
        rem_seconds=18.0,
        now_ts=now_ts,
        end_ts=end_ts,
        spot_samples=samples,
        iv_annual=0.65,
        usd_direct_feed=True,
    )
    assert lock["eligible"] is True
    assert lock["side"] == "UP"
    assert lock["eff_alpha"] > 0.65
    assert lock["p_lock"] >= 0.975

    # Whipsaw guard: banked mean above K_open (mu_twap > K_open) while current_usd_spot crashed below K_open
    whipsaw = compute_exact_twap_lock_probability(
        asset="ETH",
        open_price=2400.123456789012,
        current_usd_spot=2399.50,
        rem_seconds=18.0,
        now_ts=now_ts,
        end_ts=end_ts,
        spot_samples=samples,
        iv_annual=0.65,
        usd_direct_feed=True,
    )
    assert whipsaw["eligible"] is False and whipsaw["reason"] == "WHIPSAW_SPLIT_ACROSS_STRIKE"

    # Out-of-window (> 45s) rejected
    early = compute_exact_twap_lock_probability(
        asset="ETH",
        open_price=2400.0,
        current_usd_spot=2405.0,
        rem_seconds=52.0,
        now_ts=end_ts - 52.0,
        end_ts=end_ts,
        spot_samples=[],
    )
    assert early["eligible"] is False


def test_r01_relayer_hmac_deposit_wallet_eip712_and_negrisk_payout_logs(tmp_path: Path) -> None:
    from src.polymarket_research.polymarket_live_executor import PolymarketLiveExecutor

    # 1. Exact py_clob_client / py-builder-signing-sdk HMAC signature parity
    hdrs = PolymarketLiveExecutor.build_relayer_builder_headers(
        api_key="test-api-key",
        secret="AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=",
        passphrase="test-passphrase",
        method="POST",
        request_path="/orders",
        body={"hash": "0x123"},
        timestamp=1000000,
    )
    assert hdrs["POLY_BUILDER_SIGNATURE"] == "wdXSC4akzPKG0yFk9FJrIb7-rg73v_M7QDxIBp-P1CQ="
    assert hdrs["POLY_BUILDER_TIMESTAMP"] == "1000000"
    try:
        from py_clob_client.signing.hmac import build_hmac_signature
        assert hdrs["POLY_BUILDER_SIGNATURE"] == build_hmac_signature(
            "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=", "1000000", "POST", "/orders", {"hash": "0x123"}
        )
    except ImportError:
        pass

    # 2. DepositWallet EIP-712 batch payload & NegRiskAdapter PayoutRedemption log parsing
    ex = PolymarketLiveExecutor(dry_run=True, ledger_path=tmp_path / "r01.jsonl")
    ex.funder_address = "0x013A2474454fBd8738cff6a7f204eF1bc377F4e9"
    cond_id = "0x" + ("ab" * 32)
    me_topic = "0x" + ex.funder_address.lower().replace("0x", "").rjust(64, "0")

    try:
        import eth_account  # noqa: F401
        import eth_utils  # noqa: F401
        import web3  # noqa: F401

        test_pk = "0x" + ("11" * 32)
        batch = PolymarketLiveExecutor.build_deposit_wallet_relayer_batch(
            private_key=test_pk,
            wallet_address=ex.funder_address,
            nonce=7,
            deadline=1900000000,
            calls=[{"target": PolymarketLiveExecutor.CTF_ADDRESS, "value": "0", "data": "0x12345678"}],
            chain_id=137,
        )
        assert batch["type"] == "WALLET"
        assert batch["nonce"] == "7"
        assert batch["signature"].startswith("0x") and len(batch["signature"]) == 132
        assert batch["depositWalletParams"]["depositWallet"].lower() == ex.funder_address.lower()

        ctf_log = {
            "address": PolymarketLiveExecutor.CTF_ADDRESS,
            "topics": [PolymarketLiveExecutor._payout_redemption_topic(), me_topic, "0x" + ("00" * 32)],
            "data": "0x" + ("ab" * 32) + ("00" * 32) + f"{25_500_000:064x}",
            "transactionHash": "0xtx_ctf",
            "blockNumber": "0x100",
        }
        nr_log = {
            "address": PolymarketLiveExecutor.NEG_RISK_ADAPTER_ADDRESS,
            "topics": [PolymarketLiveExecutor._neg_risk_payout_redemption_topic(), me_topic, cond_id],
            "data": "0x" + ("00" * 32) + f"{42_250_000:064x}",
            "transactionHash": "0xtx_nr",
            "blockNumber": "0x101",
        }
        parsed = ex.parse_payout_redemption_logs([ctf_log, nr_log], cond_id)
        assert len(parsed) == 2
        assert abs(parsed[0]["payout_usd"] - 25.50) < 1e-6
        assert abs(parsed[1]["payout_usd"] - 42.25) < 1e-6
    except ImportError:
        pass


def test_alpha124_w2_maker_overround_m4_shock_wakeup_and_s2_twap_lock(tmp_path: Path, monkeypatch) -> None:
    import asyncio
    import json
    import time
    import src.polymarket_research.alpha_124_shadow_daemon as a124
    from src.polymarket_research.multistrike_svi_scalper import StrikeRungSpec
    from src.polymarket_research.same_oracle_dominance_box import TwapCandleMarketSpec

    monkeypatch.setattr(a124, "STATE_FILE", tmp_path / "state_all.json")
    monkeypatch.setattr(a124, "LEDGER_FILE", tmp_path / "ledger_all.jsonl")
    monkeypatch.setattr(a124, "OPPS_FILE", tmp_path / "opps_all.json")
    shock_file = tmp_path / "live_shock_triggers.jsonl"
    shock_file.write_text("", encoding="utf-8")
    monkeypatch.setattr(a124, "SHOCK_TRIGGER_FILE", shock_file)

    async def _sim_new_sleeves() -> None:
        d = a124.Alpha124ShadowDaemon(single_scan=True)
        now_sim = time.time()

        books = {
            "tok_w2m": {"bids": [{"price": "0.26", "size": "150"}], "asks": [{"price": "0.30", "size": "150"}]},
            "tok_m1_yes": {"bids": [{"price": "0.49", "size": "200"}], "asks": [{"price": "0.51", "size": "200"}]},
            "tok_m4_no": {"bids": [{"price": "0.46", "size": "250"}], "asks": [{"price": "0.48", "size": "250"}]},
            "tok_s2_up": {"bids": [{"price": "0.86", "size": "250"}], "asks": [{"price": "0.88", "size": "250"}]},
        }

        async def fake_fetch(url: str, timeout: float = 5.0):
            for tid, bk in books.items():
                if f"token_id={tid}" in url:
                    return bk
            if "slug=eth-updown-5m-1792969800" in url:
                return [{"slug": url.split("slug=", 1)[1], "closed": True, "eventMetadata": {"finalPrice": 2405.80}}]
            if "slug=eth-updown-5m-" in url:
                return [{"slug": url.split("slug=", 1)[1], "closed": True, "eventMetadata": {"finalPrice": 2400.123456789012}}]
            return None

        monkeypatch.setattr(d, "fetch_json", fake_fetch)

        # 1. W2_MAKER_OVERROUND: post resting 0%-fee bid inside 0.26 / 0.30 spread -> resting_bid = 0.27
        ok_w2m = await d.post_shadow_maker_entry(
            sleeve="W2_MAKER_OVERROUND",
            dedupe_key="W2M_ev1_m1",
            asset="Miami_KMIA",
            title="Miami 82-83°F",
            side_label="YES",
            token_id="tok_w2m",
            p_model=0.40,
            close_ts=now_sim + 28800.0,
            extra={"event_id": "ev1", "market_id": "m1", "icao": "KMIA", "obs_date": "2026-10-25"},
        )
        assert ok_w2m is True
        oid_w2m = next(iter(d.pending_maker_orders))
        assert d.pending_maker_orders[oid_w2m]["resting_bid"] == 0.27
        d.pending_maker_orders[oid_w2m]["created_ts"] -= 15.0
        books["tok_w2m"] = {"bids": [{"price": "0.26", "size": "150"}], "asks": [{"price": "0.27", "size": "150"}]}
        await d.manage_pending_maker_orders()
        assert any(p["sleeve"] == "W2_MAKER_OVERROUND" for p in d.open_positions.values())

        # 2. M4_SHOCK_STRIKE_CATCHUP + <250ms Adverse M1 Maker Cancel
        d.spots["BTC"] = 84000.0
        await d.post_shadow_maker_entry(
            sleeve="M1_SVI_MAKER_SCALP",
            dedupe_key="M1_btc_84k_YES",
            asset="BTC",
            title="BTC above $84,000?",
            side_label="YES",
            token_id="tok_m1_yes",
            p_model=0.58,
            close_ts=now_sim + 43200.0,
            extra={"market_id": "m_btc_84k", "strike": 84000.0, "is_downward": False},
        )
        assert len(d.pending_maker_orders) == 1
        d.strike_ladders["BTC_ev"] = [
            StrikeRungSpec(
                asset="BTC",
                series_slug="btc-multi-strikes",
                event_id="ev_btc",
                market_id="m_btc_84k",
                condition_id="0xc_btc",
                title="Bitcoin above ___ on Oct 25?",
                question="Bitcoin above $84,000 on Oct 25?",
                strike=84000.0,
                is_downward=False,
                end_ts=now_sim + 43200.0,
                yes_token="tok_m1_yes",
                no_token="tok_m4_no",
            )
        ]
        monkeypatch.setattr(
            a124,
            "evaluate_svi_digital_fair_value",
            lambda *args, **kwargs: {"p_yes": 0.38, "p_no": 0.62, "iv_annual": 0.45, "z_sigma": 0.8, "source": "TEST"},
        )
        # Append a fresh -35 bps SELL shock (84000 -> 83700) to live_shock_triggers.jsonl
        shock_payload = {
            "shock_id": "SHK_BTC_1",
            "t0_unix": time.time(),
            "shock_source": "FUTURES",
            "asset": "BTC",
            "shock_direction": "SELL",
            "shock_ofi": -0.88,
            "shock_volume_100ms": 3200000.0,
            "spot_at_t0": 83700.0,
        }
        with open(shock_file, "a", encoding="utf-8") as sf:
            sf.write(json.dumps(shock_payload) + "\n")

        shocks = d.poll_fresh_shock_triggers()
        assert len(shocks) == 1
        s_opps: list = []
        await d.handle_shock_triggers(shocks, s_opps)
        # Resting YES maker order must be cancelled BEFORE passive fill, and M4 NO snipe opened!
        assert len(d.pending_maker_orders) == 0
        assert any(p["sleeve"] == "M4_SHOCK_STRIKE_CATCHUP" and p["side"] == "NO" for p in d.open_positions.values())

        # 3. S2_EXACT_TWAP_LOCK: final-18s 5m ETH candle lock + authoritative Chainlink TWAP settlement
        end_5m = now_sim + 18.0
        sp5 = TwapCandleMarketSpec(
            asset="ETH",
            horizon="5m",
            market_id="6055555",
            condition_id="0xc_s2",
            title="ETH Up or Down 5m",
            start_iso="2026-10-25T23:10:00Z",
            end_iso="2026-10-25T23:15:00Z",
            start_ts=end_5m - 300.0,
            end_ts=end_5m,
            up_token="tok_s2_up",
            down_token="tok_s2_dn",
            fee_rate=0.07,
            fee_exponent=1.0,
            neg_risk=False,
            twap_lookback_sec=60,
            resolution_source="https://data.chain.link/streams/eth-usd-twap-60s-streams",
        )
        d.twap_candles[f"ETH_5m_{int(end_5m)}"] = sp5
        d.spots["ETH"] = 2406.00
        d.usd_direct_flags["ETH"] = True
        for i in range(43):
            d.usd_spot_hist["ETH"].append((end_5m - 60.0 + i, 2405.80))
        monkeypatch.setattr(a124, "get_wing_implied_vol", lambda *args, **kwargs: (0.65, "TEST"))

        tw_opps: list = []
        await d.scan_exact_twap_locks(tw_opps, now_ts=now_sim)
        s2_positions = [p for p in d.open_positions.values() if p["sleeve"] == "S2_EXACT_TWAP_LOCK"]
        assert len(s2_positions) == 1
        s2_pos = s2_positions[0]
        assert s2_pos["side"] == "UP" and s2_pos["p_model_entry"] >= 0.97

        # Settle S2 via authoritative Chainlink closePrice fallback
        s2_pos["close_ts"] = now_sim - 200.0
        await d.manage_open_positions()
        settled_s2 = [p for p in d.closed_positions if p["sleeve"] == "S2_EXACT_TWAP_LOCK"]
        assert len(settled_s2) == 1 and settled_s2[0]["won"] is True
        assert settled_s2[0]["status"] == "SETTLED_ORACLE_TWAP_WIN"

    asyncio.run(_sim_new_sleeves())


def test_live_daily_projections_working_capital_and_monotonicity():
    """
    Verifies the live day-by-day projection engine enforces:
      1. Exact 3-tier `v3.9.3` sizing (`<$88 -> $12`, `$88..$110 -> 18%`, `>=$110 -> 22%`)
      2. Strict scenario monotonicity (`P25 < P50 < P75`) on every day D1..D30
      3. Working-capital partition + L2 depth slippage decay (`_depth_decay`)
    """
    from scripts.polymarket_daily_projections import (
        _depth_decay,
        build_live_projections,
        compute_v393_ticket_size,
    )

    assert compute_v393_ticket_size(60.00) == 12.0
    assert compute_v393_ticket_size(73.01) == 13.14
    assert compute_v393_ticket_size(76.80) == 13.82
    assert compute_v393_ticket_size(95.00) == 17.10
    assert compute_v393_ticket_size(120.00) == 26.40
    assert _depth_decay(15.0) == 1.0
    assert 0.58 <= _depth_decay(150.0) < 0.85

    proj = build_live_projections(days=30, fallback_equity=76.80)
    rows = proj["day_by_day_schedule"]
    assert len(rows) == 30
    quarantined_check = {
        "B1_CONVEX_TAIL_YES",
        "M4_SHOCK_STRIKE_CATCHUP",
        "W2_ENSEMBLE_VALUE",
        "W2_MAKER_OVERROUND",
        "M1_SVI_MAKER_SCALP",
        "M2_STRIKE_CONVERGENCE",
        "P1_PREOPEN_MAKER_STRADDLE",
        "SLEEVE_XRP_V392_SHADOW",
    }
    assert all(g["sleeve"] not in quarantined_check for g in proj["sleeve_graduation_live_tracker"])
    for r in rows:
        assert r["p25_end_equity_usd"] < r["p50_end_equity_usd"] < r["p75_end_equity_usd"]
        assert r["p50_daily_pnl_usd"] > 0
        for bad_k in ("B1_convex_barrier_tails", "W2_weather_maker_and_mos", "M1_M4_svi_maker_and_shock"):
            assert bad_k not in r["p50_sleeve_pnl_breakdown_usd"]


def test_external_dual_audit_alpha124_and_oracle_regressions(tmp_path: Path, monkeypatch) -> None:
    """
    Regression suite covering ChatGPT + Gemini dual adversarial audit findings across Alpha-124:
      - F-08: METAR missing-dewpoint 8-digit T-group remarks (`T0023////`, `T1017////`)
      - M-02: `COR` amended METAR priority + deterministic ensemble alignment
      - H-02: Local 23:00-23:59 observation window does NOT prematurely lock day-end at 100%
      - F-12: Weather `feeSchedule` dynamic fee parsing (`fees_enabled` vs `zero_fees`)
      - H-01 / F-11 / H-06 / F-15: Strict USD `/dev/shm` anchor, clock-skew guard, & trapezoidal TWAP integral
      - F-18: `verify_same_oracle_pair` rejects empty `resolution_source`
      - H-04: `fetch_binance_window_extremes_sync` stitches initial partial-hour `1m` klines
      - C-02 / F-10 / F-03 / M-04 / F-19: `inflight_keys` race guard, cancel-window adverse fill, corrupt JSONL skip
    """
    import asyncio
    import json
    import time
    from datetime import date
    from src.polymarket_research.riskless_protocol_v2_expansion import safe_zoneinfo as ZoneInfo

    import src.polymarket_research.alpha_124_shadow_daemon as a124
    import src.polymarket_research.barrier_onetouch_svi_engine as b_eng
    import src.polymarket_research.exact_twap_lock_engine as etwap
    from src.polymarket_research.same_oracle_dominance_box import (
        TwapCandleMarketSpec,
        verify_same_oracle_pair,
    )
    from src.polymarket_research.weather_metar_engine import (
        WeatherBucket,
        WeatherEventSpec,
        compute_weather_probabilities,
        parse_weather_event,
    )

    ref = datetime(2026, 10, 25, 16, 0, tzinfo=timezone.utc)

    # 1. F-08 + M-02: Missing-dewpoint T-remarks (`T0023////`) and `COR` METAR flag
    m_slash_pos = parse_metar_line(
        "METAR RJTT 250600Z 08007KT 9999 FEW020 02/// Q1017 RMK AO2 T0023////",
        "RJTT",
        ref,
        "Asia/Tokyo",
    )
    assert m_slash_pos is not None and m_slash_pos.has_t_remark is True and abs(m_slash_pos.temp_c - 2.3) < 1e-6

    m_slash_neg = parse_metar_line(
        "METAR KORD 251051Z 29012KT 10SM CLR M02/// A3015 RMK AO2 T1017//// SLP210",
        "KORD",
        ref,
        "America/Chicago",
    )
    assert m_slash_neg is not None and m_slash_neg.has_t_remark is True and abs(m_slash_neg.temp_c - (-1.7)) < 1e-6

    m_cor = parse_metar_line(
        "METAR COR RJTT 250600Z 08007KT 9999 FEW020 19/12 Q1017 RMK AO2 T01940120",
        "RJTT",
        ref,
        "Asia/Tokyo",
    )
    assert m_cor is not None and m_cor.is_corrected is True and abs(m_cor.temp_c - 19.4) < 1e-6

    # 2. H-02: 23:30 local time must NOT deterministically lock day-end before 23:53-23:59 METAR!
    tz_ny = ZoneInfo("America/New_York")
    obs_2253 = parse_metar_line(
        "METAR KLGA 260251Z 31012KT 10SM CLR 15/06 A3012 RMK AO2 T01500061",
        "KLGA",
        datetime(2026, 10, 26, 3, 0, tzinfo=timezone.utc),
        "America/New_York",
    )
    assert obs_2253 is not None and obs_2253.local_dt.date() == date(2026, 10, 25)
    low_buckets = [
        WeatherBucket("b1", "c1", "14°C or below", "14°C-", "y1", "n1", "C", float("-inf"), 14.0),
        WeatherBucket("b2", "c2", "15°C", "15°C", "y2", "n2", "C", 15.0, 15.0),
        WeatherBucket("b3", "c3", "16°C", "16°C", "y3", "n3", "C", 16.0, 16.0),
        WeatherBucket("b4", "c4", "17°C or higher", "17°C+", "y4", "n4", "C", 17.0, float("inf")),
    ]
    low_spec = WeatherEventSpec(
        event_id="ev_klga_low",
        slug="nyc-low",
        series_slug="nyc-daily-weather",
        title="Lowest temperature in NYC on October 25?",
        icao="KLGA",
        city="NYC",
        lat=40.7769,
        lon=-73.8740,
        tz_name="America/New_York",
        obs_date=date(2026, 10, 25),
        metric="LOW",
        unit="C",
        fee_type="zero_fees",
        end_date_iso="2026-10-26T05:00:00Z",
        buckets=low_buckets,
    )
    eval_2330_local = datetime(2026, 10, 25, 23, 30, tzinfo=tz_ny).astimezone(timezone.utc)
    midnight_utc_ts = int(datetime(2026, 10, 26, 0, 0, tzinfo=tz_ny).astimezone(timezone.utc).timestamp())
    ens_cold_midnight = {midnight_utc_ts: [12.0] * 30}
    res_2330 = compute_weather_probabilities(low_spec, eval_2330_local, [obs_2253], ens_cold_midnight)
    assert res_2330["rem_hours_count"] == 1
    assert res_2330["probs"][0] > 0.50  # <=14°C reflects plunging 23:54 forecast instead of false 15°C lock!

    eval_0005_next = datetime(2026, 10, 26, 0, 5, tzinfo=tz_ny).astimezone(timezone.utc)
    res_after_midnight = compute_weather_probabilities(low_spec, eval_0005_next, [obs_2253], ens_cold_midnight)
    assert res_after_midnight["probs"][1] > 0.99  # After 00:00 local, 15°C deterministically locks!

    # 3. F-12: Weather `feeSchedule` parsed dynamically if Polymarket enables fees
    w_ev_fees = {
        "id": "ev_fee_test",
        "title": "Highest temperature in Tokyo on October 26?",
        "endDate": "2026-10-26T15:00:00Z",
        "markets": [
            {
                "id": f"m_{idx}",
                "conditionId": f"0xc_{idx}",
                "groupItemTitle": lbl,
                "description": "Resolves via https://aviationweather.gov/api/data/metar?ids=RJTT excluding SPECI on 26 Oct '26.",
                "clobTokenIds": f'["y_{idx}", "n_{idx}"]',
                "feesEnabled": True,
                "feeSchedule": {"rate": 0.05, "exponent": 1.0},
            }
            for idx, lbl in enumerate(["18°C or below", "19°C", "20°C", "21°C or higher"])
        ],
    }
    parsed_fee_ev = parse_weather_event(w_ev_fees)
    assert parsed_fee_ev is not None and parsed_fee_ev.fee_type == "fees_enabled"
    assert all(abs(b.fee_rate - 0.05) < 1e-9 for b in parsed_fee_ev.buckets)

    # 4. H-01 + F-11 + H-06: Strict USD `/dev/shm` anchor & trapezoidal TWAP integration
    monkeypatch.setattr(etwap, "SHM_DIR", tmp_path)
    now_u = 1792975000.0
    shm_btc = tmp_path / "pm_fast_tick_BTC.json"
    # USDT-only payload must NOT be accepted as USD anchor (`H-01`)
    shm_btc.write_text(json.dumps({"timestamp_unix": now_u, "spot_price": 84100.0}), encoding="utf-8")
    assert etwap.read_shm_usd_anchor("BTC", now_u)["usd_spot"] is None
    # Future clock skew > 1.5s rejected (`F-11`)
    shm_btc.write_text(json.dumps({"timestamp_unix": now_u + 4.0, "chainlink_proxy_spot": 84050.0}), encoding="utf-8")
    assert etwap.read_shm_usd_anchor("BTC", now_u)["usd_spot"] is None
    # Verified Chainlink USD proxy accepted
    shm_btc.write_text(json.dumps({"timestamp_unix": now_u - 0.5, "chainlink_proxy_spot": 84050.0}), encoding="utf-8")
    assert etwap.read_shm_usd_anchor("BTC", now_u)["usd_spot"] == 84050.0

    # Bursty uneven samples + >12s `shm_twap_60s` contamination check (`H-06`)
    end_tw = now_u + 30.0
    no_bank = etwap.compute_exact_twap_lock_probability(
        asset="ETH",
        open_price=2400.0,
        current_usd_spot=2403.0,
        rem_seconds=30.0,
        now_ts=now_u,
        end_ts=end_tw,
        spot_samples=[],
        shm_twap_60s=2415.0,
        usd_direct_feed=True,
    )
    assert no_bank["eff_alpha"] == 0.0  # Rolling 60s TWAP rejected at rem=30s (50% pre-window contamination!)

    # 5. F-18: `verify_same_oracle_pair` rejects missing/empty `resolution_source`
    m15_empty = TwapCandleMarketSpec(
        "ETH", "15m", "1", "0x1", "ETH 15m", "2026-10-25T23:00:00Z", "2026-10-25T23:15:00Z",
        100.0, 1000.0, "u1", "d1", 0.07, 1.0, False, 60, "",
    )
    m5_empty = TwapCandleMarketSpec(
        "ETH", "5m", "2", "0x2", "ETH 5m", "2026-10-25T23:10:00Z", "2026-10-25T23:15:00Z",
        700.0, 1000.0, "u2", "d2", 0.07, 1.0, False, 60, "",
    )
    assert verify_same_oracle_pair(m15_empty, m5_empty) is False

    # 6. H-04: `fetch_binance_window_extremes_sync` stitches initial partial-hour `1m` klines
    st_mid_hr = 1792931400.0  # 12:30:00 UTC (mid-hour!)
    en_48h = st_mid_hr + 48 * 3600.0

    def fake_klines(sym: str, st_ms: int, en_ms: int, interval: str, timeout: float):
        if interval == "1m" and st_ms == int(st_mid_hr * 1000):
            # Wick to 89,500 at 12:40 UTC during initial partial hour!
            return [[st_ms, "84000", "89500", "83900", "84100", "10", st_ms + 60_000]]
        return [[int((st_mid_hr + 3600) * 1000), "84100", "85000", "83500", "84200", "100", int(en_48h * 1000)]]

    monkeypatch.setattr(b_eng, "_fetch_finalized_klines", fake_klines)
    ext_res = b_eng.fetch_binance_window_extremes_sync("BTC", st_mid_hr, en_48h, "1m")
    assert ext_res is not None and ext_res[0] == 89500.0

    # 7. C-02 / F-10 / F-03 / M-04 / F-19: Concurrency race, cancel-window adverse fill, corrupt JSONL skip
    state_p = tmp_path / "a124_race_state.json"
    ledger_p = tmp_path / "a124_race_ledger.jsonl"
    opps_p = tmp_path / "a124_race_opps.json"
    # Pre-seed ledger with a truncated/corrupt line + a valid open entry (`F-19`)
    ledger_p.write_text(
        '{"event": "SHADOW_ENTRY", "corrupt_json": \n'
        + json.dumps({
            "event": "SHADOW_ENTRY",
            "position_id": "S2_VALID_HYDRATE",
            "dedupe_key": "S2_BTC_5m_1",
            "sleeve": "S2_EXACT_TWAP_LOCK",
            "asset_or_city": "BTC",
            "title": "BTC 5m",
            "side": "UP",
            "token_id": "tok_h",
            "fee_rate": 0.07,
            "entry_ts": 1000.0,
            "close_ts": 2000.0,
            "tier_fills": {"T1000": {"spent_usd": 100.0, "fee_usd": 0.5, "shares": 115.0}},
            "extra": {},
            "status": "OPEN",
        })
        + "\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(a124, "STATE_FILE", state_p)
    monkeypatch.setattr(a124, "LEDGER_FILE", ledger_p)
    monkeypatch.setattr(a124, "OPPS_FILE", opps_p)

    async def _sim_concurrency_and_adverse_fill() -> None:
        d = a124.Alpha124ShadowDaemon(single_scan=True)
        assert "S2_VALID_HYDRATE" in d.open_positions

        books = {
            "tok_race": {"bids": [{"price": "0.84", "size": "300"}], "asks": [{"price": "0.85", "size": "300"}]},
            "tok_adv": {"bids": [{"price": "0.49", "size": "200"}], "asks": [{"price": "0.51", "size": "200"}]},
        }

        async def fake_fetch(url: str, timeout: float = 5.0):
            await asyncio.sleep(0.01)
            for tid, bk in books.items():
                if f"token_id={tid}" in url:
                    return bk
            return None

        monkeypatch.setattr(d, "fetch_json", fake_fetch)
        # Concurrent duplicate calls with identical dedupe_key must open strictly 1 position (`C-02` / `F-10`)
        r1, r2 = await asyncio.gather(
            d.open_shadow_position(
                "W1_SOLAR_PEAK_LOCK", "W1_RACE_KEY", "Tokyo_RJTT", "Tokyo 20°C",
                "YES", "tok_race", 0.0, 0.94, time.time() + 7200.0, {"event_id": "ev_r"},
            ),
            d.open_shadow_position(
                "W1_SOLAR_PEAK_LOCK", "W1_RACE_KEY", "Tokyo_RJTT", "Tokyo 20°C",
                "YES", "tok_race", 0.0, 0.94, time.time() + 7200.0, {"event_id": "ev_r"},
            ),
        )
        assert (r1, r2) in ((True, False), (False, True))
        assert sum(1 for p in d.open_positions.values() if p.get("dedupe_key") == "W1_RACE_KEY") == 1

        # Cancel-latency adverse fill (`F-03` / `M-04`): spot crashes -40 bps AND fast taker already swept ask to 0.49 <= 0.50
        d.spots["BTC"] = 84000.0
        ok_m = await d.post_shadow_maker_entry(
            "M1_SVI_MAKER_SCALP", "M1_ADV_RACE", "BTC", "BTC > 84k", "YES",
            "tok_adv", 0.58, time.time() + 43200.0, {"market_id": "m_adv", "strike": 84000.0, "is_downward": False},
        )
        assert ok_m is True
        oid_adv = next(iter(d.pending_maker_orders))
        d.pending_maker_orders[oid_adv]["created_ts"] -= 2.0  # Rested 2s >= 0.35s
        d.spots["BTC"] = 83650.0  # -41.7 bps adverse shock!
        books["tok_adv"] = {"bids": [{"price": "0.48", "size": "200"}], "asks": [{"price": "0.49", "size": "250"}]}
        monkeypatch.setattr(
            a124,
            "evaluate_svi_digital_fair_value",
            lambda *a, **kw: {"p_yes": 0.36, "p_no": 0.64, "iv_annual": 0.45, "z_sigma": 0.9, "source": "TEST"},
        )
        await d.manage_pending_maker_orders()
        adv_pos = [p for p in d.open_positions.values() if p.get("dedupe_key") == "M1_ADV_RACE"]
        assert len(adv_pos) == 1 and adv_pos[0]["extra"].get("adverse_fill_during_cancel_window") is True

    asyncio.run(_sim_concurrency_and_adverse_fill())


def test_v40_profit_maximization_upgrades(tmp_path: Path, monkeypatch) -> None:
    """
    Comprehensive v4.0 test suite verifying all 20 profit-maximization upgrades:
      - ChatGPT #9: Explicit missing-feature hygiene on real 20+-digit CTF tokens (zero optimistic defaults)
      - ChatGPT #1: Calibrated event-time quote-survival & net-alpha scorer + ledger calibration
      - ChatGPT #2 + Gemini #9: Adaptive Maker/Taker/Skip router + 3.5s reactive `post_only` M4 maker quote
      - ChatGPT #3 + Gemini #6 + Gemini #13: Optimal-stopping `$0.985-$0.99` pre-expiry cash recycling,
        complementary opposite-outcome merge dominance, and OBI maker step-down
      - ChatGPT #4: `C1_BINARY_COMPLETE_SET` same-market binary `YES+NO <= $0.994` scanner & shadow execution
      - ChatGPT #6: Probabilistic cross-oracle basis box expectancy (`PROBABILISTIC_CROSS_ORACLE_RV`)
      - Gemini #15 + ChatGPT #10: `/dev/shm/pm_global_positions.json` bus + capital-efficiency auction (`EV/($*hr)`)
      - Gemini #14 + ChatGPT #8: Deribit SVI `index_price` carry drift + PAVA monotone strike-ladder projection
      - ChatGPT #7: `first_passage_touch_prob` forward drift & `realized_vol_ratio` regime-switching jump weight + `evaluate_barrier_no_net_ev`
      - Gemini #11 + Gemini #10 + ChatGPT #5: 10s station-release METAR TTL, TAF `TX`/`TN` parser, and `W3_WEATHER_SLATE_ARB`
      - Gemini #8: `M3_LADDER_MONO_BOX` cross-strike monotonicity box execution & settlement
    """
    import asyncio
    import time
    from datetime import date
    import src.polymarket_research.alpha_124_shadow_daemon as a124
    from src.polymarket_research.net_alpha_opportunity_engine import (
        estimate_quote_survival_and_net_alpha,
        evaluate_cross_oracle_basis_box_ev,
        evaluate_optimal_stopping_exit,
        fit_quote_survival_from_ledger,
        inspect_microstructure_feature_completeness,
        publish_global_positions_shm,
        rank_opportunities_capital_auction,
        read_global_positions_shm,
        scan_binary_complete_set_arb,
        select_maker_taker_skip_route,
    )
    from src.polymarket_research.deribit_svi_surface import (
        DeribitSVISurfaceEngine,
        SVIParams,
        enforce_monotone_ladder_probabilities,
    )
    from src.polymarket_research.multistrike_svi_scalper import (
        StrikeRungSpec,
        evaluate_coherent_strike_ladder,
    )
    from src.polymarket_research.barrier_onetouch_svi_engine import (
        evaluate_barrier_no_net_ev,
        first_passage_touch_prob,
    )
    from src.polymarket_research.weather_metar_engine import (
        WeatherBucket,
        WeatherEventSpec,
        compute_adaptive_metar_poll_ttl,
        evaluate_weather_event_slate,
        parse_taf_temperature_extremes,
        verify_weather_slate_partition,
    )

    real_ctf_tok = "100434764618174237135201777197981253576172734064131101154122934005557319214073"

    # 1. Explicit missing-feature hygiene (ChatGPT #9)
    inc_age = inspect_microstructure_feature_completeness(
        {"fee_metadata": {"fee_rate_market": 0.07}, "shock_ofi": 0.9, "pre_shock_features_t0": {"UP": {"token_id": real_ctf_tok, "age_ask_ms": None, "obi_l1": 0.2}}},
        "UP",
        real_ctf_tok,
    )
    assert inc_age["hard_veto_live"] is True and "age_ask_ms" in inc_age["missing_fields"]
    inc_ofi = inspect_microstructure_feature_completeness(
        {"fee_metadata": {"fee_rate_market": 0.07}, "shock_ofi": None, "pre_shock_features_t0": {"UP": {"token_id": real_ctf_tok, "age_ask_ms": 180.0, "obi_l1": 0.2}}},
        "UP",
        real_ctf_tok,
    )
    assert inc_ofi["hard_veto_live"] is True and "shock_ofi" in inc_ofi["missing_fields"]

    # 2. Event-time quote-survival & +2c price-improved FAK net alpha (ChatGPT #1)
    surv_base = estimate_quote_survival_and_net_alpha(
        p_win=0.90, ask_price=0.74, limit_price=0.74, p_max=0.80, clob_rtt_ms=260.0, age_ask_ms=280.0
    )
    surv_impr = estimate_quote_survival_and_net_alpha(
        p_win=0.90, ask_price=0.74, limit_price=0.76, p_max=0.80, clob_rtt_ms=260.0, age_ask_ms=280.0
    )
    assert surv_impr["p_fill"] > surv_base["p_fill"]
    assert surv_impr["eff_limit_px"] == 0.76 <= 0.80
    assert surv_impr["eligible"] is True and surv_impr["ev_net_usd"] > 0.0

    cal = fit_quote_survival_from_ledger(
        [
            {"mode": "LIVE_CLOB", "success": True, "latency_ms": 210.0},
            {"mode": "LIVE_CLOB", "success": True, "latency_ms": 225.0},
            {"mode": "FAK_KILLED_NO_MATCH", "success": False, "latency_ms": 280.0},
            {"mode": "LIVE_CLOB", "success": True, "latency_ms": 195.0},
            {"mode": "FAK_KILLED_NO_MATCH", "success": False, "latency_ms": 265.0},
        ]
    )
    assert cal["sample_count"] == 5 and abs(cal["empirical_fill_rate"] - 0.6) < 1e-6

    # 3. Maker / Taker / Skip Router (ChatGPT #2 + Gemini #9)
    r_taker = select_maker_taker_skip_route(p_win=0.92, best_bid=0.73, best_ask=0.74, p_max=0.81, clob_rtt_ms=190.0)
    assert r_taker["route"] == "TAKER_PRICE_IMPROVED_FAK" and r_taker["taker_limit_px"] == 0.76
    r_maker = select_maker_taker_skip_route(p_win=0.77, best_bid=0.69, best_ask=0.75, p_max=0.74, clob_rtt_ms=280.0)
    assert r_maker["route"] == "MAKER_POST_ONLY_3P5S" and r_maker["maker_bid_px"] == 0.70
    r_skip = select_maker_taker_skip_route(p_win=0.60, best_bid=0.68, best_ask=0.70, p_max=0.58)
    assert r_skip["route"] == "SKIP"

    # 4. Optimal-stopping exit controller: $0.99 recycle, complement merge, and OBI step-down (ChatGPT #3 + Gemini #6/#13)
    ex_rec = evaluate_optimal_stopping_exit(
        entry_px=0.74, rem_shares=18.0, best_bid=0.99, best_ask=1.00, curr_target_px=0.99, tte_sec=15.0
    )
    assert ex_rec["action"] == "PRE_EXPIRY_99C_RECYCLE" and ex_rec["taker_fee_ps"] < 0.001

    ex_comp = evaluate_optimal_stopping_exit(
        entry_px=0.70, rem_shares=18.0, best_bid=0.84, best_ask=0.93, curr_target_px=0.95, tte_sec=30.0, opp_ask_complement=0.09
    )
    assert ex_comp["action"] == "SYNTHETIC_COMPLEMENT_MERGE" and ex_comp["net_proceeds_ps"] > 0.90

    ex_obi = evaluate_optimal_stopping_exit(
        entry_px=0.74, rem_shares=18.0, best_bid=0.92, best_ask=0.95, curr_target_px=0.95, tte_sec=90.0, obi_l1=-0.65, v_spot_15s_pct=-0.02
    )
    assert ex_obi["action"] == "OBI_MAKER_STEP_DOWN" and ex_obi["target_px"] == 0.93

    # 5. Same-market binary complete-set scanner (`C1`) & Cross-oracle probabilistic basis EV (ChatGPT #4 & #6)
    c1 = scan_binary_complete_set_arb(
        market_id="m_c1",
        condition_id="0xc1",
        yes_token="tok_y_c1",
        no_token="tok_n_c1",
        asks_yes_raw=[{"price": "0.47", "size": "60"}],
        asks_no_raw=[{"price": "0.48", "size": "60"}],
        target_budget_usd=30.0,
        fee_rate=0.07,
        max_complete_set_cost=0.994,
    )
    assert c1["filled"] is True and c1["box_cost_net"] < 0.994 and c1["guaranteed_min_profit_usd"] > 0.0

    basis_ev = evaluate_cross_oracle_basis_box_ev(
        spot_px=84100.0, k_low=84000.0, k_high=84200.0, c_taker_net=0.975, tte_sec=600.0
    )
    assert basis_ev["classification"] == "PROBABILISTIC_CROSS_ORACLE_RV" and basis_ev["is_riskless"] is False

    # 6. Cross-daemon `/dev/shm` position bus & Capital-efficiency opportunity auction (Gemini #15 + ChatGPT #10)
    monkeypatch.setenv("PM_FAST_TICK_DIR", str(tmp_path))
    now_bus = time.time()
    assert publish_global_positions_shm(
        "live_harvester",
        [{"trade_id": "T1", "sleeve": "LIVE", "asset": "BTC", "target_token": "UP", "candle_open_spot": 84000.0, "candle_expiry_ts": now_bus + 600.0, "notional_usd": 14.0}],
    ) is True
    bus_state = read_global_positions_shm()
    glob_pos = bus_state["daemons"]["live_harvester"]["positions"]
    assert len(glob_pos) == 1 and glob_pos[0]["asset"] == "BTC"

    ranked = rank_opportunities_capital_auction(
        [
            {"sleeve": "W2", "asset": "NYC", "side": "YES", "ask_vwap": 0.50, "net_edge": 0.05, "tte_sec": 36000.0, "expiry_ts": now_bus + 36000.0},
            {"sleeve": "S2", "asset": "BTC", "side": "DOWN", "strike": 84250.0, "ask_vwap": 0.85, "net_edge": 0.04, "tte_sec": 300.0, "expiry_ts": now_bus + 600.0},
        ],
        active_global_positions=glob_pos,
    )
    assert ranked[0]["sleeve"] == "S2" and ranked[0].get("synthetic_corridor_completion") is True

    # 7. Deribit SVI carry drift + PAVA monotone ladder projection + Barrier jump/EV gate (Gemini #14 + ChatGPT #7/#8)
    eng = DeribitSVISurfaceEngine()
    eng._cache["BTC"] = SVIParams(
        a=0.0004, b=0.0002, rho=-0.15, m=0.0, sigma=0.05,
        t_years=30.0 / 365.25, forward_price=86000.0, index_price=84000.0, calibrated_at=time.time(),
    )
    assert eng._cache["BTC"].implied_forward_drift_rate() > 0.15
    p_carry = eng.evaluate_strike_probability("BTC", spot=84000.0, strike=85000.0, tte_seconds=14 * 86400.0, allow_sync_fetch=False)
    eng._cache["BTC"].index_price = 86000.0  # zero carry basis
    p_flat = eng.evaluate_strike_probability("BTC", spot=84000.0, strike=85000.0, tte_seconds=14 * 86400.0, allow_sync_fetch=False)
    assert p_carry["p_above_strike"] > p_flat["p_above_strike"]

    mono = enforce_monotone_ladder_probabilities([(80000.0, 0.72), (82000.0, 0.55), (84000.0, 0.61), (86000.0, 0.30)])
    assert mono["probs"] == sorted(mono["probs"], reverse=True)
    assert all(iv >= 0.0 for iv in mono["interval_probs"]) and mono["max_adjustment"] > 0.0

    rungs_test = [
        StrikeRungSpec("ev1", "btc-daily", "BTC", "BTC Daily", f"m_{k}", f"0x{k}", f"BTC > {k}", float(k), False, now_bus + 7200.0, f"ty_{k}", f"tn_{k}")
        for k in (82000, 84000, 86000)
    ]
    monkeypatch.setenv("PM_SVI_DISABLE_BG_REFRESH", "1")
    monkeypatch.setattr("src.polymarket_research.deribit_svi_surface.GLOBAL_SVI_ENGINE.get_svi_params", lambda *a, **kw: None)
    monkeypatch.setattr("src.polymarket_research.deribit_svi_surface.GLOBAL_SVI_ENGINE.fetch_and_calibrate_sync", lambda *a, **kw: None)
    coh = evaluate_coherent_strike_ladder("BTC", 84000.0, rungs_test, 7200.0, now_ts=now_bus)
    assert coh["probs"][0] >= coh["probs"][1] >= coh["probs"][2]

    pt_calm = first_passage_touch_prob(84000.0, 88000.0, 86400.0, 0.50, "UP", realized_vol_ratio=1.0, forward_drift_annual=0.0)
    pt_stress = first_passage_touch_prob(84000.0, 88000.0, 86400.0, 0.50, "UP", realized_vol_ratio=2.2, forward_drift_annual=0.12)
    assert pt_stress > pt_calm
    assert evaluate_barrier_no_net_ev(p_touch=0.04, ask_no=0.88)["eligible"] is True
    assert evaluate_barrier_no_net_ev(p_touch=0.01, ask_no=0.95)["eligible"] is False  # 19x loss/gain asymmetry vetoed!

    # 8. Weather 10s release-window TTL, TAF `TX`/`TN` parser, and `W3_WEATHER_SLATE_ARB` (Gemini #10/#11 + ChatGPT #5)
    assert compute_adaptive_metar_poll_ttl("KLGA", None, datetime(2026, 10, 26, 14, 52, tzinfo=timezone.utc)) == 10.0
    assert compute_adaptive_metar_poll_ttl("KLGA", None, datetime(2026, 10, 26, 14, 25, tzinfo=timezone.utc)) == 300.0

    taf_parsed = parse_taf_temperature_extremes(
        "TAF KLGA 261130Z 2612/2718 30012KT P6SM FEW050 TX19/2619Z TNM02/2710Z",
        "KLGA",
        datetime(2026, 10, 26, 12, 0, tzinfo=timezone.utc),
        "America/New_York",
    )
    assert taf_parsed[date(2026, 10, 26)]["HIGH"] == 19.0
    assert taf_parsed[date(2026, 10, 27)]["LOW"] == -2.0

    w_spec = WeatherEventSpec(
        event_id="ev_w3",
        slug="tokyo-w3",
        series_slug="tokyo-daily-weather",
        title="Highest temperature in Tokyo on October 26?",
        icao="RJTT",
        city="Tokyo",
        lat=35.5494,
        lon=139.7798,
        tz_name="Asia/Tokyo",
        obs_date=date(2026, 10, 26),
        metric="HIGH",
        unit="C",
        fee_type="zero_fees",
        end_date_iso="2026-10-26T20:00:00Z",
        buckets=[
            WeatherBucket("wb1", "0xwb1", "18°C or below", "18°C or below", "wy1", "wn1", "C", float("-inf"), 18.0),
            WeatherBucket("wb2", "0xwb2", "19°C", "19°C", "wy2", "wn2", "C", 19.0, 19.0),
            WeatherBucket("wb3", "0xwb3", "20°C or higher", "20°C or higher", "wy3", "wn3", "C", 20.0, float("inf")),
        ],
    )
    assert verify_weather_slate_partition(w_spec) is True
    slate_eval = evaluate_weather_event_slate(
        w_spec,
        [0.20, 0.50, 0.30],
        {
            "wb1": {"ask_yes": 0.19, "ask_yes_shares": 40.0},
            "wb2": {"ask_yes": 0.46, "ask_yes_shares": 40.0},
            "wb3": {"ask_yes": 0.31, "ask_yes_shares": 40.0},
        },
        target_budget_usd=10.0,
    )
    assert slate_eval["full_slate_arb"] is not None
    assert abs(slate_eval["full_slate_arb"]["sum_asks"] - 0.96) < 1e-6

    # 9. Shadow daemon end-to-end execution & settlement for `M3`, `C1`, `W3`, and `M4` 3.5s Maker
    async def _sim_v40_sleeves() -> None:
        monkeypatch.setattr(a124, "STATE_FILE", tmp_path / "a124_v40_state.json")
        monkeypatch.setattr(a124, "LEDGER_FILE", tmp_path / "a124_v40_ledger.jsonl")
        monkeypatch.setattr(a124, "OPPS_FILE", tmp_path / "a124_v40_opps.json")
        d = a124.Alpha124ShadowDaemon(single_scan=True)
        d.spots["BTC"] = 84500.0

        books_v40 = {
            "tok_c1_y": {"bids": [{"price": "0.46", "size": "80"}], "asks": [{"price": "0.47", "size": "80"}]},
            "tok_c1_n": {"bids": [{"price": "0.47", "size": "80"}], "asks": [{"price": "0.48", "size": "80"}]},
            "tok_m3_lo": {"bids": [{"price": "0.52", "size": "80"}], "asks": [{"price": "0.53", "size": "80"}]},
            "tok_m3_hi": {"bids": [{"price": "0.41", "size": "80"}], "asks": [{"price": "0.42", "size": "80"}]},
            "tok_m4_mkr": {"bids": [{"price": "0.50", "size": "60"}], "asks": [{"price": "0.54", "size": "60"}]},
        }

        async def fake_fetch_v40(url: str, timeout: float = 5.0):
            if "/book?token_id=" in url:
                return books_v40.get(url.split("token_id=")[1])
            if "/markets/m_c1" in url:
                return {"closed": True, "outcomePrices": '["1", "0"]'}
            if "/markets/m_lo" in url:
                return {"closed": True, "outcomePrices": '["1", "0"]'}
            if "/markets/m_hi" in url:
                return {"closed": True, "outcomePrices": '["0", "1"]'}  # Lands inside corridor -> $2.00 DOUBLE WIN!
            if "/markets/wb2" in url:
                return {"closed": True, "outcomePrices": '["1", "0"]'}
            if "/markets/wb1" in url or "/markets/wb3" in url:
                return {"closed": True, "outcomePrices": '["0", "1"]'}
            return None

        monkeypatch.setattr(d, "fetch_json", fake_fetch_v40)

        # Open C1 complete set, M3 ladder monotonicity box, and W3 weather full-slate arb
        ok_c1 = await d.open_shadow_two_leg_box(
            sleeve="C1_BINARY_COMPLETE_SET",
            dedupe_key="C1_TEST_1",
            asset="BTC",
            title="BTC > 84k [YES+NO Complete Set]",
            leg_a={"token_id": "tok_c1_y", "side": "YES", "market_id": "m_c1", "fee_rate": 0.07},
            leg_b={"token_id": "tok_c1_n", "side": "NO", "market_id": "m_c1", "fee_rate": 0.07},
            bk_a=books_v40["tok_c1_y"],
            bk_b=books_v40["tok_c1_n"],
            close_ts=time.time() - 60.0,
            max_box_cost_net=0.994,
            extra={"market_id": "m_c1"},
        )
        ok_m3 = await d.open_shadow_two_leg_box(
            sleeve="M3_LADDER_MONO_BOX",
            dedupe_key="M3_TEST_1",
            asset="BTC",
            title="BTC Ladder Box [84000..85000]",
            leg_a={"token_id": "tok_m3_lo", "side": "YES", "market_id": "m_lo", "fee_rate": 0.07},
            leg_b={"token_id": "tok_m3_hi", "side": "NO", "market_id": "m_hi", "fee_rate": 0.07},
            bk_a=books_v40["tok_m3_lo"],
            bk_b=books_v40["tok_m3_hi"],
            close_ts=time.time() - 60.0,
            max_box_cost_net=0.995,
            extra={"low_market_id": "m_lo", "high_market_id": "m_hi", "low_strike": 84000.0, "high_strike": 85000.0},
        )
        ok_w3 = await d.open_shadow_weather_slate(w_spec, slate_eval["full_slate_arb"], close_ts=time.time() - 60.0)
        assert ok_c1 is True and ok_m3 is True and ok_w3 is True

        # Settle all 3 riskless box/slate positions!
        await d.manage_open_positions()
        by_slv = {p["sleeve"]: p for p in d.closed_positions}
        assert by_slv["C1_BINARY_COMPLETE_SET"]["won"] is True and by_slv["C1_BINARY_COMPLETE_SET"]["tier_pnls_usd"]["T1000"] > 0.0
        assert by_slv["M3_LADDER_MONO_BOX"]["won"] is True and by_slv["M3_LADDER_MONO_BOX"]["status"] == "SETTLED_DOMINANCE_DOUBLE_2X"
        assert by_slv["W3_WEATHER_SLATE_ARB"]["won"] is True and by_slv["W3_WEATHER_SLATE_ARB"]["tier_pnls_usd"]["T1000"] > 0.0

        # Verify 3.5s reactive M4 post_only Maker quote fills passively at 1.0s and auto-cancels after 3.5s
        ok_m4m = await d.post_shadow_maker_entry(
            sleeve="M4_SHOCK_STRIKE_CATCHUP",
            dedupe_key="M4MKR_TEST",
            asset="BTC",
            title="BTC > 84500",
            side_label="YES",
            token_id="tok_m4_mkr",
            p_model=0.62,
            close_ts=time.time() + 7200.0,
            extra={"market_id": "m_m4", "strike": 84500.0, "is_downward": False},
            prefetched_book=books_v40["tok_m4_mkr"],
            ttl_override_sec=3.5,
        )
        assert ok_m4m is True
        oid_m4 = next(iter(d.pending_maker_orders))
        d.pending_maker_orders[oid_m4]["created_ts"] -= 1.2  # 1.2s >= 0.5s min_rest_sec and < 3.5s TTL
        books_v40["tok_m4_mkr"] = {"bids": [{"price": "0.50", "size": "60"}], "asks": [{"price": "0.51", "size": "80"}]}
        monkeypatch.setattr(
            a124,
            "evaluate_svi_digital_fair_value",
            lambda *a, **kw: {"p_yes": 0.62, "p_no": 0.38, "iv_annual": 0.45, "z_sigma": 0.5, "source": "TEST"},
        )
        await d.manage_pending_maker_orders()
        assert any(p["sleeve"] == "M4_SHOCK_STRIKE_CATCHUP" for p in d.open_positions.values())
        d.write_state_files([{"sleeve": "D1_SAME_ORACLE_DOMINANCE_BOX", "ask_vwap": 0.98, "net_edge": 0.02, "tte_sec": 180.0}])
        assert "alpha124_shadow" in read_global_positions_shm()["daemons"]

    asyncio.run(_sim_v40_sleeves())


def test_v42_seven_new_shadow_additions_and_quarantine(tmp_path, monkeypatch):
    """
    Verifies all 7 new Shadow Trading Additions + Production Quarantine (`PM_QUARANTINE_LOSING_SLEEVES=1`):
      1. `D1_4H_DOMINANCE_BOX`: 4h (`variant=fourhour`) vs 15m/5m Same-Oracle Chainlink 60s-TWAP Boxes.
      2. `D1_QUIET_BOOK_BOX`: Quiet-book spread/impulse filter blocking toxic sweeps while passing calm books.
      3. `S5M_CHAINLINK_SNIPER`: Standalone 5m BTC & ETH directional sniper (`$0.96` Maker TP + `fiveminute` fallback).
      4. `N1_NEGRISK_CROSS_BOX`: NegRisk bracket (`72,000-74,000`) vs Multi-Strike (`Above $72k/$74k`) 2-leg & 3-leg boxes.
      5. `P1_PREOPEN_MAKER_STRADDLE`: Pre-open `$0.48 + $0.48 = $0.96` Maker pair (both 2-leg lock AND 1-leg scratch!).
      6. `U1_DAILY_UPDOWN_LOCK`: Daily BTC/ETH Up-or-Down final-90m convergence lock.
      7. `HIGH_VOLUME_WEATHER_SERIES`: Chengdu (`ZUUU`), Beijing (`ZBAA`), Seoul (`RKSI`) 0%-fee Asian METAR mapping.
      8. Production Quarantine (`PM_QUARANTINE_LOSING_SLEEVES=1`) blocks `M4`, `W2`, `W2_MAKER`, `M1`, `M2`.
    """
    import asyncio
    import time
    from src.polymarket_research import alpha_124_shadow_daemon as a124
    from src.polymarket_research.multistrike_svi_scalper import (
        build_negrisk_cross_box_bundles,
        parse_daily_updown_event,
        parse_multistrike_event,
        parse_negrisk_bracket_event,
    )
    from src.polymarket_research.same_oracle_dominance_box import (
        build_crypto_price_query_url,
        determine_dominance_legs,
        parse_twap_candle_event,
        verify_same_oracle_pair,
        walk_equal_shares_multi_leg_box,
    )
    from src.polymarket_research.weather_metar_engine import HIGH_VOLUME_WEATHER_SERIES, parse_weather_event

    # 1. Verify Production Quarantine blocks all retired negative-EV sleeves (including S5M_CHAINLINK_SNIPER in v5.0)
    monkeypatch.setenv("PM_QUARANTINE_LOSING_SLEEVES", "1")
    for sl_q in (
        "M4_SHOCK_STRIKE_CATCHUP",
        "W2_ENSEMBLE_VALUE",
        "W2_MAKER_OVERROUND",
        "M1_SVI_MAKER_SCALP",
        "M2_STRIKE_CONVERGENCE",
        "P1_PREOPEN_MAKER_STRADDLE",
        "S5M_CHAINLINK_SNIPER",
    ):
        assert a124.is_shadow_sleeve_quarantined(sl_q) is True
    for sl_ok in (
        "W1_SOLAR_PEAK_LOCK",
        "D1_4H_DOMINANCE_BOX",
        "D1_QUIET_BOOK_BOX",
        "N1_NEGRISK_CROSS_BOX",
        "U1_DAILY_UPDOWN_LOCK",
    ):
        assert a124.is_shadow_sleeve_quarantined(sl_ok) is False

    # 2. Verify Asian Daily Weather (`ZUUU`, `ZBAA`, `RKSI`) 0%-fee METAR parsing
    assert {"chengdu-daily-weather", "beijing-daily-weather", "seoul-daily-weather"} <= set(HIGH_VOLUME_WEATHER_SERIES)
    zuuu_desc = (
        "This market will resolve to the highest temperature recorded at Chengdu Shuangliu International Airport "
        "according to https://aviationweather.gov/api/data/metar?ids=ZUUU on 27 Oct '26 (SPECI reports excluded)."
    )
    ev_zuuu = {
        "id": "ev_chengdu",
        "title": "Highest temperature in Chengdu on October 27?",
        "seriesSlug": "chengdu-daily-weather",
        "description": zuuu_desc,
        "markets": [
            {"id": "m_zuuu_1", "conditionId": "0xc1", "groupItemTitle": "19°C or below", "question": "19°C or below?", "description": zuuu_desc, "endDate": "2026-10-27T16:00:00Z", "clobTokenIds": '["tok_z1_y", "tok_z1_n"]'},
            {"id": "m_zuuu_2", "conditionId": "0xc2", "groupItemTitle": "20°C", "question": "20°C?", "description": zuuu_desc, "endDate": "2026-10-27T16:00:00Z", "clobTokenIds": '["tok_z2_y", "tok_z2_n"]'},
            {"id": "m_zuuu_3", "conditionId": "0xc3", "groupItemTitle": "21°C", "question": "21°C?", "description": zuuu_desc, "endDate": "2026-10-27T16:00:00Z", "clobTokenIds": '["tok_z3_y", "tok_z3_n"]'},
            {"id": "m_zuuu_4", "conditionId": "0xc4", "groupItemTitle": "22°C or higher", "question": "22°C or higher?", "description": zuuu_desc, "endDate": "2026-10-27T16:00:00Z", "clobTokenIds": '["tok_z4_y", "tok_z4_n"]'},
        ],
    }
    w_zuuu = parse_weather_event(ev_zuuu, series_slug_hint="chengdu-daily-weather")
    assert w_zuuu is not None and w_zuuu.icao == "ZUUU" and w_zuuu.unit == "C"

    # 3. Verify 4h (`variant=fourhour`) vs 15m Same-Oracle Dominance Box math & URL
    ev_4h = {
        "id": "ev_btc_4h",
        "title": "Bitcoin Up or Down - Oct 26, 8:00AM-12:00PM ET",
        "endDate": "2026-10-26T16:00:00Z",
        "markets": [
            {
                "id": "m_btc_4h",
                "conditionId": "0x4h",
                "eventStartTime": "2026-10-26T12:00:00Z",
                "endDate": "2026-10-26T16:00:00Z",
                "outcomes": '["Up", "Down"]',
                "clobTokenIds": '["tok_4h_up", "tok_4h_dn"]',
                "feesEnabled": True,
                "feeSchedule": {"rate": 0.072, "exponent": 1},
                "cryptoMarketConfig": {"twapEnabled": True, "twapLookbackSeconds": 60},
                "resolutionSource": "https://data.chain.link/streams/btc-usd",
            }
        ],
    }
    ev_15m = {
        "id": "ev_btc_15m",
        "title": "Bitcoin Up or Down - Oct 26, 11:45AM-12:00PM ET",
        "endDate": "2026-10-26T16:00:00Z",
        "markets": [
            {
                "id": "m_btc_15m",
                "conditionId": "0x15m",
                "eventStartTime": "2026-10-26T15:45:00Z",
                "endDate": "2026-10-26T16:00:00Z",
                "outcomes": '["Up", "Down"]',
                "clobTokenIds": '["tok_15m_up", "tok_15m_dn"]',
                "feesEnabled": True,
                "feeSchedule": {"rate": 0.072, "exponent": 1},
                "cryptoMarketConfig": {"twapEnabled": True, "twapLookbackSeconds": 60},
                "resolutionSource": "https://data.chain.link/streams/btc-usd",
            }
        ],
    }
    sp_4h = parse_twap_candle_event(ev_4h, "BTC", "4h")
    sp_15m = parse_twap_candle_event(ev_15m, "BTC", "15m")
    assert sp_4h is not None and sp_15m is not None
    u_4h = build_crypto_price_query_url(sp_4h)
    assert "variant=fourhour" in u_4h and "twapEnabled=true&twapLookbackSeconds=60" in u_4h
    assert verify_same_oracle_pair(sp_4h, sp_15m) is True
    dom_4h = determine_dominance_legs(sp_4h, 80000.0, sp_15m, 80500.0)
    assert dom_4h is not None and dom_4h["regime"] == "4H_UP_PLUS_15M_DOWN"

    # 4. Verify NegRisk Bracket (`bitcoin-neg-risk-weekly`) vs Multi-Strike (`btc-multi-strikes-weekly`) 2-leg & 3-leg bundles
    ev_ms = {
        "id": "ev_ms",
        "title": "Bitcoin above ___ on Oct 26?",
        "endDate": "2026-10-26T16:00:00Z",
        "markets": [
            {"id": "ms_72", "conditionId": "0xms72", "question": "Will the price of Bitcoin be above $72,000 on Oct 26?", "endDate": "2026-10-26T16:00:00Z", "clobTokenIds": '["ms72_y", "ms72_n"]'},
            {"id": "ms_74", "conditionId": "0xms74", "question": "Will the price of Bitcoin be above $74,000 on Oct 26?", "endDate": "2026-10-26T16:00:00Z", "clobTokenIds": '["ms74_y", "ms74_n"]'},
        ],
    }
    ev_nr = {
        "id": "ev_nr",
        "title": "Bitcoin price on Oct 26?",
        "endDate": "2026-10-26T16:00:00Z",
        "markets": [
            {"id": "nr_lt72", "conditionId": "0xnr1", "groupItemTitle": "<72,000", "question": "Will BTC be less than $72,000?", "endDate": "2026-10-26T16:00:00Z", "clobTokenIds": '["nr_lt72_y", "nr_lt72_n"]'},
            {"id": "nr_72_74", "conditionId": "0xnr2", "groupItemTitle": "72,000-74,000", "question": "Will BTC be between $72,000 and $74,000?", "endDate": "2026-10-26T16:00:00Z", "clobTokenIds": '["nr_7274_y", "nr_7274_n"]'},
            {"id": "nr_gt74", "conditionId": "0xnr3", "groupItemTitle": ">74,000", "question": "Will BTC be greater than $74,000?", "endDate": "2026-10-26T16:00:00Z", "clobTokenIds": '["nr_gt74_y", "nr_gt74_n"]'},
        ],
    }
    ms_rungs = parse_multistrike_event(ev_ms, "BTC", "btc-multi-strikes-weekly")
    nr_brackets = parse_negrisk_bracket_event(ev_nr, "BTC", "bitcoin-neg-risk-weekly")
    bundles = build_negrisk_cross_box_bundles(ms_rungs, nr_brackets)
    # 2 lower tail + 2 interior (partition $1 + complement $2) + 2 upper tail = 6 deterministic bundles!
    assert len(bundles) == 6
    part_b = [b for b in bundles if b["guaranteed_payout"] == 1.0 and len(b["legs"]) == 3][0]
    w_3leg = walk_equal_shares_multi_leg_box(
        [
            {"asks": [{"price": "0.28", "size": "80"}], "fee_rate": 0.07, "fee_exponent": 1.0},
            {"asks": [{"price": "0.30", "size": "80"}], "fee_rate": 0.07, "fee_exponent": 1.0},
            {"asks": [{"price": "0.31", "size": "80"}], "fee_rate": 0.07, "fee_exponent": 1.0},
        ],
        target_budget_usd=100.0,
        guaranteed_payout_per_bundle=part_b["guaranteed_payout"],
        max_bundle_cost_net=0.992,
    )
    assert w_3leg["filled"] is True and w_3leg["guaranteed_min_profit_usd"] > 3.0

    # 5. Verify Daily Up-or-Down parser (`U1_DAILY_UPDOWN_LOCK`)
    ev_u1 = {
        "id": "ev_u1",
        "title": "Bitcoin Up or Down on October 27?",
        "endDate": "2026-10-27T16:00:00Z",
        "markets": [
            {
                "id": "m_u1",
                "conditionId": "0xu1",
                "eventStartTime": "2026-10-26T16:00:00Z",
                "endDate": "2026-10-27T16:00:00Z",
                "outcomes": '["Up", "Down"]',
                "clobTokenIds": '["u1_up", "u1_dn"]',
            }
        ],
    }
    sp_u1 = parse_daily_updown_event(ev_u1, "BTC", "btc-up-or-down-daily")
    assert sp_u1 is not None and sp_u1.up_token == "u1_up" and sp_u1.down_token == "u1_dn"

    # 6. End-to-end async simulation of P1 Pre-Open Maker Straddle (both 2-leg lock & 1-leg scratch!) + S5M Sniper
    async def _sim_new_sleeves() -> None:
        monkeypatch.setattr(a124, "STATE_FILE", tmp_path / "a124_v42_state.json")
        monkeypatch.setattr(a124, "LEDGER_FILE", tmp_path / "a124_v42_ledger.jsonl")
        monkeypatch.setattr(a124, "OPPS_FILE", tmp_path / "a124_v42_opps.json")
        d = a124.Alpha124ShadowDaemon(single_scan=True)
        now_t = 1793026680.0  # 120s before next 15m boundary 1793026800.0!
        d.spots["BTC"] = 84000.0
        d.spots["ETH"] = 2500.0

        sp_pre_btc = a124.TwapCandleMarketSpec(
            asset="BTC", horizon="15m", market_id="m_pre_btc", condition_id="0xpreb",
            title="BTC PreOpen 15m", start_iso="2026-10-26T15:00:00Z", end_iso="2026-10-26T15:15:00Z",
            start_ts=1793026800.0, end_ts=1793027700.0,
            up_token="p1_btc_up", down_token="p1_btc_dn", fee_rate=0.072, fee_exponent=1.0, neg_risk=False,
            twap_lookback_sec=60, resolution_source="https://data.chain.link/streams/btc-usd",
        )
        sp_pre_eth = a124.TwapCandleMarketSpec(
            asset="ETH", horizon="15m", market_id="m_pre_eth", condition_id="0xpree",
            title="ETH PreOpen 15m", start_iso="2026-10-26T15:00:00Z", end_iso="2026-10-26T15:15:00Z",
            start_ts=1793026800.0, end_ts=1793027700.0,
            up_token="p1_eth_up", down_token="p1_eth_dn", fee_rate=0.072, fee_exponent=1.0, neg_risk=False,
            twap_lookback_sec=60, resolution_source="https://data.chain.link/streams/eth-usd",
        )
        d.preopen_15m_candles = {"BTC_pre15m_1793026800": sp_pre_btc, "ETH_pre15m_1793026800": sp_pre_eth}

        books = {
            "p1_btc_up": {"bids": [{"price": "0.49", "size": "100"}], "asks": [{"price": "0.51", "size": "100"}]},
            "p1_btc_dn": {"bids": [{"price": "0.49", "size": "100"}], "asks": [{"price": "0.51", "size": "100"}]},
            "p1_eth_up": {"bids": [{"price": "0.49", "size": "100"}], "asks": [{"price": "0.51", "size": "100"}]},
            "p1_eth_dn": {"bids": [{"price": "0.49", "size": "100"}], "asks": [{"price": "0.51", "size": "100"}]},
            "s5m_btc_up": {"bids": [{"price": "0.78", "size": "600"}], "asks": [{"price": "0.80", "size": "600"}]},
        }

        async def fake_fetch(url: str, timeout: float = 5.0):
            if "/book?token_id=" in url:
                return books.get(url.split("token_id=")[1])
            return None

        monkeypatch.setattr(d, "fetch_json", fake_fetch)

        # Under PM_QUARANTINE_LOSING_SLEEVES=1, P1 must be blocked completely
        opps_p1 = []
        await d.scan_and_manage_preopen_maker_straddles(opps_p1, now_ts=now_t)
        assert len(d.pending_preopen_straddles) == 0

        # Disable quarantine in isolated test mode to verify P1 2-leg lock & 1-leg scratch accounting
        monkeypatch.setenv("PM_QUARANTINE_LOSING_SLEEVES", "0")
        await d.scan_and_manage_preopen_maker_straddles(opps_p1, now_ts=now_t)
        assert len(d.pending_preopen_straddles) == 2

        # BTC fills BOTH legs -> locks $0.96 -> $1.00 complete set; ETH fills ONLY UP leg -> scratches at T-8s!
        books["p1_btc_up"]["asks"] = [{"price": "0.48", "size": "100"}]
        books["p1_btc_dn"]["asks"] = [{"price": "0.48", "size": "100"}]
        books["p1_eth_up"]["asks"] = [{"price": "0.48", "size": "100"}]
        books["p1_eth_up"]["bids"] = [{"price": "0.47", "size": "100"}]
        await d.scan_and_manage_preopen_maker_straddles([], now_ts=1793026792.0)  # T-8s cutoff!

        assert any(p["sleeve"] == "P1_PREOPEN_MAKER_STRADDLE" for p in d.open_positions.values())
        scratches = [c for c in d.closed_positions if c["status"] == "PREOPEN_ONE_LEG_SCRATCH"]
        assert len(scratches) == 1 and scratches[0]["tier_pnls_usd"]["T1000"] < 0.0

        # Test S5M_CHAINLINK_SNIPER entry at TTE=90s (requires verified direct USD flag — never unverified USDT!)
        sp_5m = a124.TwapCandleMarketSpec(
            asset="BTC", horizon="5m", market_id="m_s5m", condition_id="0xs5m",
            title="BTC 5m", start_iso="2026-10-26T14:55:00Z", end_iso="2026-10-26T15:00:00Z",
            start_ts=1793026500.0, end_ts=1793026800.0,
            up_token="s5m_btc_up", down_token="s5m_btc_dn", fee_rate=0.072, fee_exponent=1.0, neg_risk=False,
            twap_lookback_sec=60, resolution_source="https://data.chain.link/streams/btc-usd",
        )
        d.s5m_candles = {"BTC_5m_1793026800": sp_5m}
        d.chainlink_open_cache[f"BTC_5m_{int(sp_5m.start_ts)}"] = (sp_5m.end_ts, 83800.0)  # +23.8 bps cushion!
        d.usd_direct_flags["BTC"] = False
        await d.scan_s5m_chainlink_sniper([], now_ts=1793026710.0)
        assert not any(p["sleeve"] == "S5M_CHAINLINK_SNIPER" for p in d.open_positions.values())
        d.usd_direct_flags["BTC"] = True
        await d.scan_s5m_chainlink_sniper([], now_ts=1793026710.0)
        assert any(p["sleeve"] == "S5M_CHAINLINK_SNIPER" for p in d.open_positions.values())

        # Regression: get_return_bps must NEVER self-compare hist[-1] -> 0.0 bps when scan cadence > 5.0s!
        d.spot_hist["ETH"].clear()
        d.usd_spot_hist["ETH"].clear()
        d.spot_hist["ETH"].append((100.0, 2306.50))
        d.spot_hist["ETH"].append((110.0, 2309.50))  # 10.0s gap (> 5.0s lookback), +13.007 bps surge!
        ret_eth = d.get_return_bps("ETH", 5.0)
        assert ret_eth > 12.5
        w_q_stub = {"shares": 13, "avail_a_shares": 100.0, "avail_b_shares": 100.0, "leg_a_walk": {"best_ask": 0.80}, "leg_b_walk": {"best_ask": 0.16}}
        bk_q_a = {"bids": [{"price": "0.78", "size": "100"}], "asks": [{"price": "0.80", "size": "100"}]}
        bk_q_b = {"bids": [{"price": "0.14", "size": "100"}], "asks": [{"price": "0.16", "size": "100"}]}
        assert d._passes_quiet_book_filter("ETH", bk_q_a, bk_q_b, w_q_stub, 110.0) is False

    asyncio.run(_sim_new_sleeves())


def test_oct27_0655_strike_inversion_and_antibox_veto(tmp_path: Path) -> None:
    """
    Exact production regression test for 2026-10-27 10:55 UTC (06:55 AM ET, window 1793098800):
      1. Rejects legacy `crypto-price` spot (`99.964442` vs `99.951949`) and resolves exact closed
         `prev_5m` Gamma `eventMetadata.finalPrice` (`99.8571312195911` < `99.97149156931644`),
         selecting `15M_UP + 5M_DOWN` (`$2.00` double corridor winner at `99.90631053937364`).
      2. Deterministically vetoes inverted anti-boxes (`< $0.900` net) in both `walk_equal_shares_dominance_box`
         and `execute_atomic_dominance_box`, plus 4-token complement-bid sums `> 1.03`.
      3. Dispatches thinner-depth leg (`173` shares) BEFORE deeper tail leg (`442` shares @ `$0.24`).
    """
    from src.polymarket_research.same_oracle_dominance_box import (
        TwapCandleMarketSpec,
        build_prev_5m_gamma_event_url,
        compute_dominance_box_payout_from_close,
        determine_dominance_legs,
        parse_authoritative_open_price,
        walk_equal_shares_dominance_box,
    )
    from src.polymarket_research.polymarket_live_executor import PolymarketLiveExecutor

    m15_sol = TwapCandleMarketSpec(
        asset="SOL", horizon="15m", market_id="6247248", condition_id="0xsol15",
        title="SOL 6:45-7:00AM ET", start_iso="2026-10-27T10:45:00Z", end_iso="2026-10-27T11:00:00Z",
        start_ts=1793097900.0, end_ts=1793098800.0, up_token="sol_15m_up", down_token="sol_15m_dn",
        fee_rate=0.07, fee_exponent=1.0, neg_risk=False, twap_lookback_sec=60,
        resolution_source="https://data.chain.link/streams/sol-usd-twap-60s-streams",
    )
    m5_sol = TwapCandleMarketSpec(
        asset="SOL", horizon="5m", market_id="6247315", condition_id="0xsol5",
        title="SOL 6:55-7:00AM ET", start_iso="2026-10-27T10:55:00Z", end_iso="2026-10-27T11:00:00Z",
        start_ts=1793098500.0, end_ts=1793098800.0, up_token="sol_5m_up", down_token="sol_5m_dn",
        fee_rate=0.07, fee_exponent=1.0, neg_risk=False, twap_lookback_sec=60,
        resolution_source="https://data.chain.link/streams/sol-usd-twap-60s-streams",
    )
    assert build_prev_5m_gamma_event_url(m15_sol).endswith("slug=sol-updown-5m-1793097600")
    assert build_prev_5m_gamma_event_url(m5_sol).endswith("slug=sol-updown-5m-1793098200")

    # Legacy spot payloads (missing twapEnabled=true&twapLookbackSeconds=60 URL) MUST return None
    assert parse_authoritative_open_price({"openPrice": 99.9644420334347, "completed": False, "cached": True}) is None
    assert parse_authoritative_open_price(
        {"openPrice": 99.9644420334347, "completed": False, "cached": True},
        request_url="https://polymarket.com/api/crypto/crypto-price?symbol=SOL&variant=fifteen",
    ) is None

    # Exact twapEnabled=true&twapLookbackSeconds=60 URL AND closed prev_5m Gamma TWAP finalPrice both resolve 14-digit TWAP!
    from src.polymarket_research.same_oracle_dominance_box import build_crypto_price_query_url, parse_closed_gamma_event_settlement
    u15_twap = build_crypto_price_query_url(m15_sol)
    u5_twap = build_crypto_price_query_url(m5_sol)
    assert "twapEnabled=true&twapLookbackSeconds=60" in u15_twap
    assert parse_authoritative_open_price({"openPrice": 99.8571312195911, "completed": False, "cached": True}, request_url=u15_twap) == 99.8571312195911
    assert parse_authoritative_open_price({"openPrice": 99.97149156931644, "completed": False, "cached": True}, request_url=u5_twap) == 99.97149156931644
    k15_true = parse_authoritative_open_price([{"closed": True, "eventMetadata": {"finalPrice": 99.8571312195911}}])
    k5_true = parse_authoritative_open_price([{"closed": True, "eventMetadata": {"finalPrice": 99.97149156931644}}])
    assert k15_true == 99.8571312195911 and k5_true == 99.97149156931644
    # Verify honest per-leg Gamma settlement records $0.00 on inverted legs (never fake 1x/2x)
    ev_sol15_closed = [{"closed": True, "eventMetadata": {"priceToBeat": 99.8571312195911, "finalPrice": 99.90631053937364}}]
    ev_sol5_closed = [{"closed": True, "eventMetadata": {"priceToBeat": 99.97149156931644, "finalPrice": 99.90631053937364}}]
    assert parse_closed_gamma_event_settlement(ev_sol15_closed, "DOWN") == 0.0
    assert parse_closed_gamma_event_settlement(ev_sol5_closed, "UP") == 0.0
    assert parse_closed_gamma_event_settlement(ev_sol15_closed, "UP") + parse_closed_gamma_event_settlement(ev_sol5_closed, "DOWN") == 2.0
    dom_sol = determine_dominance_legs(m15_sol, k15_true, m5_sol, k5_true, min_corridor_bps=3.0)
    assert dom_sol is not None and dom_sol["regime"] == "15M_UP_PLUS_5M_DOWN"
    assert dom_sol["leg_a"]["opp_token_id"] == "sol_15m_dn" and dom_sol["leg_b"]["opp_token_id"] == "sol_5m_up"
    assert compute_dominance_box_payout_from_close(99.90631053937364, dom_sol["k_low"], dom_sol["k_high"]) == 2.0

    # Orderbook anti-box veto blocks 6:55 AM inverted asks ($0.195 + $0.574 = $0.793 net < $0.900)
    w_anti = walk_equal_shares_dominance_box(
        asks_a_raw=[{"price": "0.195", "size": "100"}],
        asks_b_raw=[{"price": "0.574", "size": "100"}],
        target_budget_usd=60.0,
        max_box_cost_net=0.985,
    )
    assert w_anti["filled"] is False and w_anti["reason"] == "SUSPECT_INVERTED_ANTI_BOX"

    ex = PolymarketLiveExecutor(dry_run=True, ledger_path=tmp_path / "antibox.jsonl")
    r_anti_exec = ex.execute_atomic_dominance_box(
        box_id="ANTI_BOX_VETO_TEST", leg_a_token_id="tok_a", leg_a_label="15M_DOWN", leg_a_limit_price=0.22,
        leg_b_token_id="tok_b", leg_b_label="5M_UP", leg_b_limit_price=0.48, shares=25, max_box_cost_net=0.985,
    )
    assert r_anti_exec["success"] is False and "ANTI_BOX_COST_FLOOR_VETO" in r_anti_exec["error"]

    # Thinner-leg-first dispatch: Leg A @ $0.24 (442 avail) vs Leg B @ $0.70 (173 avail) MUST send thinner Leg B first!
    r_thin_first = ex.execute_atomic_dominance_box(
        box_id="ETH_THINNER_FIRST", leg_a_token_id="eth_15m", leg_a_label="15M_LEG", leg_a_limit_price=0.24,
        leg_b_token_id="eth_5m", leg_b_label="5M_LEG", leg_b_limit_price=0.70, shares=25, max_box_cost_net=0.985,
        leg_a_avail_shares=442.0, leg_b_avail_shares=173.0,
    )
    assert r_thin_first["success"] is True and r_thin_first["leg_1"]["label"] == "5M_LEG"

    # Slug-echo guard: a closed Gamma event for the WRONG slug must never be accepted as a strike
    g_url = build_prev_5m_gamma_event_url(m15_sol)
    ev_ok = [{"slug": "sol-updown-5m-1793097600", "closed": True, "eventMetadata": {"finalPrice": 99.8571312195911}}]
    ev_wrong = [{"slug": "sol-updown-5m-1793097300", "closed": True, "eventMetadata": {"finalPrice": 99.0}}]
    assert parse_authoritative_open_price(ev_ok, request_url=g_url) == 99.8571312195911
    assert parse_authoritative_open_price(ev_wrong, request_url=g_url) is None

    # Complement anti-box check FAILS CLOSED (missing opp tokens / missing books / empty bids / sum > 1.0)
    import asyncio
    import src.polymarket_research.alpha_124_shadow_daemon as a124_fc
    monkey_state = tmp_path / "fc_state.json"
    a124_fc.STATE_FILE = monkey_state
    d_fc = a124_fc.Alpha124ShadowDaemon(single_scan=True)
    books_fc = {}

    async def _fc_fetch(url: str, timeout: float = 5.0):
        for tk, bk in books_fc.items():
            if f"token_id={tk}" in url:
                return bk
        return None

    d_fc.fetch_json = _fc_fetch
    la = {"opp_token_id": "oa", "label": "A"}
    lb = {"opp_token_id": "ob", "label": "B"}
    assert asyncio.run(d_fc._passes_complement_anti_box_check({"label": "A"}, {"label": "B"})) is False
    assert asyncio.run(d_fc._passes_complement_anti_box_check(la, lb)) is False
    books_fc["oa"] = {"bids": [{"price": "0.40", "size": "50"}]}
    books_fc["ob"] = {"bids": []}
    assert asyncio.run(d_fc._passes_complement_anti_box_check(la, lb)) is False
    books_fc["ob"] = {"bids": [{"price": "0.55", "size": "50"}]}
    assert asyncio.run(d_fc._passes_complement_anti_box_check(la, lb)) is True
    books_fc["ob"] = {"bids": [{"price": "0.61", "size": "50"}]}
    assert asyncio.run(d_fc._passes_complement_anti_box_check(la, lb)) is False
    # Asymmetric deep-ITM box: one complement has 0.985 bid, other complement is deep-OTM with 0.000 bid & 0.030 ask -> MUST pass!
    books_fc["oa"] = {"bids": [{"price": "0.985", "size": "50"}], "asks": [{"price": "0.995", "size": "50"}]}
    books_fc["ob"] = {"bids": [], "asks": [{"price": "0.030", "size": "80"}]}
    assert asyncio.run(d_fc._passes_complement_anti_box_check(la, lb)) is True
    # But if zero-bid complement ask implies upper-bound sum > 1.035 (e.g. 0.960 + 0.100 = 1.060), MUST fail closed!
    books_fc["oa"] = {"bids": [{"price": "0.960", "size": "50"}], "asks": [{"price": "0.970", "size": "50"}]}
    books_fc["ob"] = {"bids": [], "asks": [{"price": "0.100", "size": "80"}]}
    assert asyncio.run(d_fc._passes_complement_anti_box_check(la, lb)) is False


def test_riskless_expansion_7coins_b3_w3no_pyth_and_maker_anchor(tmp_path, monkeypatch):
    """Verify 7-coin D1 expansion, t+35s Gamma strike fallback, B3 barrier boxes, W3 ALL_BUCKETS_NO, Pyth 0%-fee, and D1_MAKER_ANCHOR_BOX."""
    import asyncio
    import time
    from datetime import date
    import src.polymarket_research.alpha_124_shadow_daemon as a124_exp
    from src.polymarket_research.same_oracle_dominance_box import (
        DOMINANCE_ASSETS,
        MIN_CORRIDOR_BPS_BY_ASSET,
        build_crypto_price_query_url,
        determine_dominance_legs,
        parse_twap_candle_event,
    )
    from src.polymarket_research.barrier_onetouch_svi_engine import detect_barrier_monotonicity_boxes
    from src.polymarket_research.multistrike_svi_scalper import ZERO_FEE_PYTH_DAILY_SERIES
    from src.polymarket_research.weather_metar_engine import (
        WeatherBucket,
        WeatherEventSpec,
        evaluate_weather_event_slate,
    )

    # 1. 8-coin Dominance catalog (BNB, DOGE, HYPE, ZEC) + expansion corridor guard
    assert set(DOMINANCE_ASSETS) == {"BTC", "ETH", "SOL", "XRP", "BNB", "DOGE", "HYPE", "ZEC"}
    assert len(ZERO_FEE_PYTH_DAILY_SERIES) == 8
    specs_exp = {}
    for sym, slug_p, stream in (
        ("BNB", "bnb", "bnb-usd"),
        ("DOGE", "doge", "doge-usd"),
        ("HYPE", "hype", "hype-usd"),
    ):
        ev15 = {
            "slug": f"{slug_p}-updown-15m-1793100000",
            "endDate": "2026-10-27T11:15:00Z",
            "markets": [{
                "id": f"m15_{sym}", "conditionId": "0x" + "11" * 32, "question": f"{sym} Up or Down 15m",
                "eventStartTime": "2026-10-27T11:00:00Z", "endDate": "2026-10-27T11:15:00Z",
                "resolutionSource": f"https://data.chain.link/streams/{stream}-twap-60s-streams",
                "cryptoMarketConfig": {"twapEnabled": True, "twapLookbackSeconds": 60},
                "outcomes": '["Up", "Down"]', "clobTokenIds": f'["{sym}_15_up", "{sym}_15_dn"]',
                "orderMinSize": 5, "feesEnabled": True, "feeSchedule": {"rate": 0.07, "exponent": 1},
            }],
        }
        ev5 = {
            "slug": f"{slug_p}-updown-5m-1793100600",
            "endDate": "2026-10-27T11:15:00Z",
            "markets": [{
                "id": f"m5_{sym}", "conditionId": "0x" + "22" * 32, "question": f"{sym} Up or Down 5m",
                "eventStartTime": "2026-10-27T11:10:00Z", "endDate": "2026-10-27T11:15:00Z",
                "resolutionSource": f"https://data.chain.link/streams/{stream}-twap-60s-streams",
                "cryptoMarketConfig": {"twapEnabled": True, "twapLookbackSeconds": 60},
                "outcomes": '["Up", "Down"]', "clobTokenIds": f'["{sym}_5_up", "{sym}_5_dn"]',
                "orderMinSize": 5, "feesEnabled": True, "feeSchedule": {"rate": 0.07, "exponent": 1},
            }],
        }
        s15 = parse_twap_candle_event(ev15, sym, "15m")
        s5 = parse_twap_candle_event(ev5, sym, "5m")
        assert s15 is not None and s5 is not None and s15.asset == sym
        assert f"symbol={sym}" in build_crypto_price_query_url(s15)
        specs_exp[sym] = (s15, s5)

    dg15, dg5 = specs_exp["DOGE"]
    assert determine_dominance_legs(dg15, 0.20000, dg5, 0.20007, min_corridor_bps=MIN_CORRIDOR_BPS_BY_ASSET["DOGE"]) is None
    assert determine_dominance_legs(dg15, 0.20000, dg5, 0.20014, min_corridor_bps=MIN_CORRIDOR_BPS_BY_ASSET["DOGE"]) is not None

    # 2. Proactive t+35s prev_5m Gamma eventMetadata.finalPrice strike recovery when crypto-price returns HTTP 429 (None)
    monkeypatch.setattr(a124_exp, "STATE_FILE", tmp_path / "exp_state.json")
    monkeypatch.setattr(a124_exp, "LEDGER_FILE", tmp_path / "exp_ledger.jsonl")
    monkeypatch.setattr(a124_exp, "LIVE_ALPHA124_STATE_MIRROR_FILE", tmp_path / "exp_mirror.json")
    monkeypatch.setattr(a124_exp, "D1_LIVE_CANDIDATES_FILE", tmp_path / "exp_d1_cands.jsonl")
    d_exp = a124_exp.Alpha124ShadowDaemon(single_scan=False)
    prev_slug = f"doge-updown-5m-{int(dg15.start_ts) - 300}"

    async def _fetch_429_fallback(url: str, timeout: float = 5.0):
        if "crypto-price" in url:
            return None  # Simulated Chainlink HTTP 429
        if prev_slug in url:
            return [{"slug": prev_slug, "closed": True, "eventMetadata": {"finalPrice": 0.21456}}]
        return None

    d_exp.fetch_json = _fetch_429_fallback
    orig_time = a124_exp.time.time
    try:
        a124_exp.time.time = lambda: dg15.start_ts + 45.0
        k_rec = asyncio.run(d_exp.get_authoritative_open_strike(dg15))
        assert k_rec == 0.21456
    finally:
        a124_exp.time.time = orig_time

    # 3. B3_BARRIER_MONO_BOX monotonicity detector (UP & DOWN barriers)
    _b3_st = time.time() - 3600
    b3_rows = [
        {"direction": "UP", "strike": 100000.0, "ask_yes": 0.50, "ask_no": 0.52, "market_id": "m_lo", "condition_id": "0x1", "yes_token": "t_lo_y", "no_token": "t_lo_n", "start_ts": _b3_st, "end_ts": time.time() + 3600},
        {"direction": "UP", "strike": 105000.0, "ask_yes": 0.58, "ask_no": 0.43, "market_id": "m_hi", "condition_id": "0x2", "yes_token": "t_hi_y", "no_token": "t_hi_n", "start_ts": _b3_st, "end_ts": time.time() + 3600},
        {"direction": "DOWN", "strike": 80000.0, "ask_yes": 0.58, "ask_no": 0.44, "market_id": "m_dlo", "condition_id": "0x3", "yes_token": "t_dlo_y", "no_token": "t_dlo_n", "start_ts": _b3_st, "end_ts": time.time() + 3600},
        {"direction": "DOWN", "strike": 85000.0, "ask_yes": 0.50, "ask_no": 0.52, "market_id": "m_dhi", "condition_id": "0x4", "yes_token": "t_dhi_y", "no_token": "t_dhi_n", "start_ts": _b3_st, "end_ts": time.time() + 3600},
    ]
    b3_found = detect_barrier_monotonicity_boxes(b3_rows, fee_rate=0.07, max_box_cost_net=0.985)
    assert len(b3_found) == 2
    assert {b["direction"] for b in b3_found} == {"UP", "DOWN"}

    # 4. W3_WEATHER_SLATE_ARB ALL_BUCKETS_NO ($2.00 guaranteed payout on 3-bucket slate) + settlement
    b1 = WeatherBucket("w1", "c1", "<=69F", "NYC <= 69F", "w1_y", "w1_n", "F", -float("inf"), 69.0)
    b2 = WeatherBucket("w2", "c2", "70-71F", "NYC 70-71F", "w2_y", "w2_n", "F", 70.0, 71.0)
    b3 = WeatherBucket("w3", "c3", ">=72F", "NYC >= 72F", "w3_y", "w3_n", "F", 72.0, float("inf"))
    sp_w = WeatherEventSpec(
        "W_EV_NO", "nyc-oct-27", "nyc-daily-weather", "NYC High", "KLGA", "NYC",
        40.77, -73.87, "America/New_York", date(2026, 10, 27), "HIGH", "F",
        "zero_fees", "2026-10-28T04:00:00Z", [b1, b2, b3],
    )
    w_res = evaluate_weather_event_slate(
        sp_w,
        [0.34, 0.33, 0.33],
        {
            "w1": {"ask_yes": 0.42, "ask_yes_shares": 50.0, "ask_no": 0.62, "ask_no_shares": 60.0},
            "w2": {"ask_yes": 0.42, "ask_yes_shares": 50.0, "ask_no": 0.62, "ask_no_shares": 60.0},
            "w3": {"ask_yes": 0.42, "ask_yes_shares": 50.0, "ask_no": 0.62, "ask_no_shares": 60.0},
        },
        target_budget_usd=35.0,
    )
    full_arb = w_res["full_slate_arb"]
    assert full_arb is not None and full_arb["mode"] == "FULL_SLATE_NO_COMPLEMENT_ARB"
    assert full_arb["guaranteed_payout_per_set"] == 2.0
    assert asyncio.run(d_exp.open_shadow_weather_slate(sp_w, full_arb, time.time() - 60.0)) is True

    async def _fetch_w_closed(url: str, timeout: float = 5.0):
        if "/markets/w1" in url:
            return {"id": "w1", "closed": True, "umaResolutionStatus": "resolved", "clobTokenIds": '["w1_y","w1_n"]', "outcomePrices": '["1","0"]'}
        if "/markets/w2" in url:
            return {"id": "w2", "closed": True, "umaResolutionStatus": "resolved", "clobTokenIds": '["w2_y","w2_n"]', "outcomePrices": '["0","1"]'}
        if "/markets/w3" in url:
            return {"id": "w3", "closed": True, "umaResolutionStatus": "resolved", "clobTokenIds": '["w3_y","w3_n"]', "outcomePrices": '["0","1"]'}
        return None

    d_exp.fetch_json = _fetch_w_closed
    asyncio.run(d_exp.manage_open_positions())
    w_closed = [c for c in d_exp.closed_positions if c["sleeve"] == "W3_WEATHER_SLATE_ARB"]
    assert len(w_closed) == 1 and w_closed[0]["won"] is True and w_closed[0]["status"] == "SETTLED_WEATHER_SLATE_NX"
    assert w_closed[0]["tier_pnls_usd"]["T100"] > 0.0

    # 5. Tier-2 D1_MAKER_ANCHOR_BOX: passive fill -> atomic hedge in open_positions, and cancel-on-thinning (<2x depth)
    from dataclasses import replace as dc_replace
    now_ma = time.time()
    dg15 = dc_replace(dg15, end_ts=now_ma + 180.0)
    dg5 = dc_replace(dg5, end_ts=now_ma + 180.0)
    dom_dg = determine_dominance_legs(dg15, 0.20000, dg5, 0.20020, min_corridor_bps=5.0)
    assert dom_dg is not None
    tok_anc = dom_dg["leg_a"]["token_id"]
    tok_hdg = dom_dg["leg_b"]["token_id"]
    ma_books = {
        tok_anc: {"bids": [{"price": "0.50", "size": "80"}], "asks": [{"price": "0.53", "size": "80"}]},
        tok_hdg: {"bids": [{"price": "0.45", "size": "220"}], "asks": [{"price": "0.46", "size": "220"}]},
    }

    async def _fetch_ma(url: str, timeout: float = 5.0):
        for tk, bk in ma_books.items():
            if tk in url:
                return bk
        return None

    d_exp.fetch_json = _fetch_ma
    assert d_exp.post_maker_anchor_candidate(dg15, dg5, dom_dg, ma_books[tok_anc], ma_books[tok_hdg], now_ts=now_ma - 2.0) is True
    assert len(d_exp.pending_maker_anchors) == 1
    # Simulate trade through passive anchor bid ($0.51 >= ask $0.51) while hedge ask $0.46 has 220 shares (>=3x) -> hedged box!
    ma_books[tok_anc] = {"bids": [{"price": "0.50", "size": "80"}], "asks": [{"price": "0.51", "size": "40"}]}
    asyncio.run(d_exp.manage_pending_maker_anchors(now_ts=now_ma))
    assert len(d_exp.pending_maker_anchors) == 0
    ma_open = [p for p in d_exp.open_positions.values() if p["sleeve"] == "D1_MAKER_ANCHOR_BOX"]
    assert len(ma_open) == 1 and ma_open[0]["extra"]["is_maker_anchor_box"] is True

    # Cancel-on-thinning when opposite hedge leg depth drops below 2.0x
    bnb15, bnb5 = specs_exp["BNB"]
    bnb15 = dc_replace(bnb15, end_ts=now_ma + 180.0)
    bnb5 = dc_replace(bnb5, end_ts=now_ma + 180.0)
    dom_bnb = determine_dominance_legs(bnb15, 600.0, bnb5, 600.6, min_corridor_bps=5.0)
    assert dom_bnb is not None
    tok_b_anc = dom_bnb["leg_a"]["token_id"]
    tok_b_hdg = dom_bnb["leg_b"]["token_id"]
    ma_books[tok_b_anc] = {"bids": [{"price": "0.50", "size": "80"}], "asks": [{"price": "0.53", "size": "80"}]}
    ma_books[tok_b_hdg] = {"bids": [{"price": "0.45", "size": "220"}], "asks": [{"price": "0.46", "size": "220"}]}
    assert d_exp.post_maker_anchor_candidate(bnb15, bnb5, dom_bnb, ma_books[tok_b_anc], ma_books[tok_b_hdg], now_ts=now_ma - 2.0) is True
    assert len(d_exp.pending_maker_anchors) == 1
    ma_books[tok_b_hdg] = {"bids": [{"price": "0.45", "size": "5"}], "asks": [{"price": "0.46", "size": "5"}]}  # Thinned < 2x!
    asyncio.run(d_exp.manage_pending_maker_anchors(now_ts=now_ma))
    assert len(d_exp.pending_maker_anchors) == 0

    # Verify continuous history/SHM recorder covers all 7 DOMINANCE_ASSETS + 5m/15m/1h/4h files + corridor/slate telemetry
    import json as _json_t
    from src.polymarket_research.polymarket_terminal_recorder import ASSET_CONFIGS, PolymarketDualFeed1HRecorder
    for sym in DOMINANCE_ASSETS:
        assert sym in ASSET_CONFIGS
        rec_i = PolymarketDualFeed1HRecorder(asset=sym)
        assert rec_i.coinbase_product == f"{sym}-USD"
        assert rec_i.telemetry_5m_file.name == f"polymarket_5m_telemetry_{sym.lower()}.jsonl"
        assert rec_i.telemetry_15m_file.name == f"polymarket_15m_telemetry_{sym.lower()}.jsonl"
        assert rec_i.telemetry_4h_file.name == f"polymarket_4h_telemetry_{sym.lower()}.jsonl"
    assert ASSET_CONFIGS["HYPE"].get("futures_only_ref") is True
    assert ASSET_CONFIGS["DOGE"]["series_slug"] == "doge-up-or-down-hourly"
    assert ASSET_CONFIGS["BNB"]["series_slug"] == "bnb-up-or-down-hourly"

    d_exp._record_d1_corridor_telemetry(
        "15m_5m",
        bnb15,
        bnb5,
        dom_bnb,
        {"bids": [{"price": "0.50", "size": "80"}], "asks": [{"price": "0.53", "size": "80"}]},
        {"bids": [{"price": "0.45", "size": "80"}], "asks": [{"price": "0.49", "size": "80"}]},
        now_ma,
    )
    t_file = tmp_path / "alpha124_market_telemetry.jsonl"
    assert t_file.exists()
    t_rows = [_json_t.loads(ln) for ln in t_file.read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert any(r["type"] == "D1_CORRIDOR" and r["asset"] == "BNB" and r["gross_box_l1"] == 1.02 for r in t_rows)


def test_telemetry_compact_encoding_delta_dedupe_and_inode_safe_gzip_compactor(tmp_path: Path, monkeypatch) -> None:
    import json as _json_c
    import src.polymarket_research.alpha_124_shadow_daemon as a124
    from scripts.honest_purged_wfo_optimizer import iter_jsonl_lines_with_archives
    from scripts.polymarket_telemetry_compactor import compact_jsonl_file, is_protected_path
    from src.polymarket_research.polymarket_terminal_recorder import L2OrderBook, _dumps_compact

    # 1. Layer 1: L2OrderBook compact=True vs compact=False backward compatibility & byte savings
    bk = L2OrderBook("tok_test")
    bk.apply_snapshot(
        bids=[{"price": str(round(0.49 - 0.01 * i, 2)), "size": "120"} for i in range(15)],
        asks=[{"price": str(round(0.51 + 0.01 * i, 2)), "size": "120"} for i in range(15)],
    )
    t_obs = bk.last_book_update_ts + 0.5
    full_m = bk.get_metrics(obs_ts=t_obs, compact=False)
    comp_m = bk.get_metrics(obs_ts=t_obs, compact=True)
    assert "microprice_formula" in full_m and "vwap_$250" in full_m and len(full_m["raw_top_bids"]) == 15
    assert "microprice_formula" not in comp_m and "vwap_$250" not in comp_m and len(comp_m["raw_top_bids"]) == 10
    for k in ("best_bid", "best_ask", "q_mid", "q_micro", "obi_l1", "obi_depth", "vwap_$20", "vwap_$25", "vwap_$50", "effective_price_$50", "fill_fees_$50"):
        assert comp_m[k] == full_m[k]
    raw_bytes_full = len(_json_c.dumps({"UP": full_m, "DOWN": full_m}).encode("utf-8"))
    raw_bytes_comp = len(_dumps_compact({"UP": comp_m, "DOWN": comp_m}).encode("utf-8"))
    assert raw_bytes_comp < 0.45 * raw_bytes_full

    # 2. Layer 2b: Delta deduplication in _record_market_telemetry
    monkeypatch.setattr(a124, "STATE_FILE", tmp_path / "st.json")
    monkeypatch.setattr(a124, "LEDGER_FILE", tmp_path / "ldg.jsonl")
    monkeypatch.setattr(a124, "MARKET_TELEMETRY_FILE", tmp_path / "m_telem.jsonl")
    d_t = a124.Alpha124ShadowDaemon(single_scan=True)
    d_t._record_market_telemetry("W_SLATE_1", 10.0, {"type": "WEATHER_SLATE", "sum_yes_l1": 1.02}, now_ts=1000.0, sig=(1.02,))
    d_t._record_market_telemetry("W_SLATE_1", 10.0, {"type": "WEATHER_SLATE", "sum_yes_l1": 1.02}, now_ts=1025.0, sig=(1.02,))  # unchanged -> skipped!
    d_t._record_market_telemetry("W_SLATE_1", 10.0, {"type": "WEATHER_SLATE", "sum_yes_l1": 0.99}, now_ts=1040.0, sig=(0.99,))  # changed -> logged!
    m_lines = (tmp_path / "m_telem.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(m_lines) == 2

    # 3. Layer 3 & 4: Protected ledgers + lossless inode-safe gzip compaction + sibling stem isolation + WFO streaming
    assert is_protected_path(tmp_path / "live_orders.jsonl") is True
    assert is_protected_path(tmp_path / "finalized_market_resolutions.jsonl") is True
    assert is_protected_path(tmp_path / "alpha124_shadow_ledger.jsonl") is True
    assert is_protected_path(tmp_path / "d1_live_box_candidates.jsonl") is True
    assert is_protected_path(tmp_path / "polymarket_hourly_telemetry.jsonl") is False
    assert is_protected_path(tmp_path / "alpha124_market_telemetry.jsonl") is False
    assert is_protected_path(tmp_path / "counterfactual_candidates.jsonl") is False

    pm_dir = tmp_path / "polymarket"
    pm_dir.mkdir(parents=True, exist_ok=True)
    hot_btc = pm_dir / "polymarket_hourly_telemetry.jsonl"
    hot_eth = pm_dir / "polymarket_hourly_telemetry_eth.jsonl"
    expected_btc_ids = [f"btc_{i}" for i in range(400)]
    hot_btc.write_text(
        "".join(_dumps_compact({"seq": i, "id": f"btc_{i}", "UP": comp_m}) + "\n" for i in range(400)),
        encoding="utf-8",
    )
    hot_eth.write_text(
        "".join(_dumps_compact({"seq": i, "id": f"eth_{i}", "UP": comp_m}) + "\n" for i in range(400)),
        encoding="utf-8",
    )

    res_btc = compact_jsonl_file(hot_btc, hot_threshold_bytes=20_000, keep_tail_bytes=15_000, min_archive_bytes=10_000)
    res_eth = compact_jsonl_file(hot_eth, hot_threshold_bytes=20_000, keep_tail_bytes=15_000, min_archive_bytes=10_000)
    assert res_btc["status"] == "COMPACTED" and res_btc["inode_preserved"] is True and res_btc["compression_ratio_x"] > 3.0
    assert res_eth["status"] == "COMPACTED"
    assert hot_btc.stat().st_size < 25_000

    # Stream back BTC archive + hot tail and verify 100% lossless order with zero ETH cross-contamination!
    streamed_btc = [_json_c.loads(ln)["id"] for ln in iter_jsonl_lines_with_archives(pm_dir, "polymarket_hourly_telemetry.jsonl") if ln.strip()]
    assert streamed_btc == expected_btc_ids


def test_multi_vertical_zero_fee_expansion_sleeves(tmp_path: Path, monkeypatch) -> None:
    """
    Verifies all new zero-lookahead expansion sleeves:
      1. Weather v2: `HKO` Hong Kong Observatory CSV parsing (isolating HK Observatory from Chek Lap Kok airport)
         + `W1_LOW` morning post-sunrise trough lock & evening cold-front veto.
      2. TradFi Pyth `0%`-Fee: NYSE (`6.5h/day`) & CME (`23h/day`) session variance clocks, `CM_B3` calendar
         inclusion (`NO_Week + YES_Month`) and `Close ⊂ Hit` path-vs-terminal dominance boxes.
      3. Sports `SP1_NBA_ZERO_FEE_BOX`: Full-game Polish Middle (`ML + underdog spread`), spread monotonicity,
         totals O/U middle, and strict rejection of anti-boxes (`-4.5 + -1.5`), 1H markets, and push lines.
      4. `NR0_ZERO_FEE_SLATE_ARB` early-`NO` bracket handling & `B4_TOUCHED_BARRIER_WICK_LOCK` finalized-1m sweep.
    """
    import asyncio
    import time
    from datetime import date
    from src.polymarket_research.riskless_protocol_v2_expansion import safe_zoneinfo as ZoneInfo

    import src.polymarket_research.alpha_124_shadow_daemon as a124
    from src.polymarket_research.barrier_onetouch_svi_engine import BarrierRungSpec
    from src.polymarket_research.tradfi_sports_zero_fee_engine import (
        compute_effective_trading_hours,
        detect_nba_dominance_boxes,
        detect_pyth_calendar_inclusion_boxes,
        detect_pyth_close_vs_hit_boxes,
        parse_nba_zero_fee_event,
        parse_zero_fee_negrisk_slate,
    )
    from src.polymarket_research.weather_metar_engine import (
        MetarObservation,
        WeatherBucket,
        WeatherEventSpec,
        compute_weather_probabilities,
        parse_hko_csv_observations,
        parse_weather_event,
    )

    # 1A. HKO parser must extract `HK Observatory` (26.3C max / 24.8C min / 26.2C cur) and ignore Chek Lap Kok (28.7C)!
    csv_1m = "Date time,Automatic Weather Station,Air Temperature(degree Celsius)\n202610281020,Chek Lap Kok,28.7\n202610281020,HK Observatory,26.2\n"
    csv_mm = "Date time,Automatic Weather Station,Max,Min\n202610281020,Chek Lap Kok,28.7,26.0\n202610281020,HK Observatory,26.3,24.8\n"
    hko_obs = parse_hko_csv_observations(csv_1m, csv_mm, date(2026, 10, 28))
    assert len(hko_obs) == 3
    assert max(o.temp_c for o in hko_obs) == 26.3
    assert min(o.temp_c for o in hko_obs) == 24.8
    assert hko_obs[-1].temp_c == 26.2

    hko_ev = {
        "id": "ev_hko_1",
        "title": "Highest temperature in Hong Kong on October 28?",
        "endDate": "2026-10-28T16:00:00Z",
        "markets": [
            {
                "id": f"hk_{i}",
                "conditionId": f"0xhk_{i}",
                "groupItemTitle": lbl,
                "description": "Resolves to highest temperature recorded by the Hong Kong Observatory on 28 Oct '26 via https://www.weather.gov.hk/en/cis/climat.htm",
                "clobTokenIds": f'["hy_{i}", "hn_{i}"]',
                "feeType": "zero_fees",
                "feesEnabled": True,
                "feeSchedule": {"rate": 0},
            }
            for i, lbl in enumerate(["25°C or below", "26°C", "27°C", "28°C or higher"])
        ],
    }
    sp_hko = parse_weather_event(hko_ev)
    assert sp_hko is not None and sp_hko.icao == "HKO" and sp_hko.fee_type == "zero_fees"

    # 1B. W1_LOW morning trough lock + strict evening cold-front veto
    tz_ny = ZoneInfo("America/New_York")
    low_buckets = [
        WeatherBucket("b0", "c0", "9°C or below", "9-", "y0", "n0", "C", float("-inf"), 9.0),
        WeatherBucket("b1", "c1", "10°C", "10", "y1", "n1", "C", 10.0, 10.0),
        WeatherBucket("b2", "c2", "11°C", "11", "y2", "n2", "C", 11.0, 11.0),
        WeatherBucket("b3", "c3", "12°C or higher", "12+", "y3", "n3", "C", 12.0, float("inf")),
    ]
    sp_low = WeatherEventSpec(
        "ev_low", "nyc-low", "nyc-daily-lowest-temperature", "Lowest temperature in NYC on October 28?",
        "KLGA", "NYC", 40.7769, -73.8740, "America/New_York", date(2026, 10, 28), "LOW", "C", "zero_fees",
        "2026-10-29T04:00:00Z", low_buckets,
    )
    dt_06 = datetime(2026, 10, 28, 6, 0, tzinfo=tz_ny)
    dt_11 = datetime(2026, 10, 28, 11, 0, tzinfo=tz_ny)
    obs_low = [
        MetarObservation("KLGA", dt_06.astimezone(timezone.utc), dt_06, 10.1, True, "T0101"),
        MetarObservation("KLGA", dt_11.astimezone(timezone.utc), dt_11, 14.5, True, "T0145"),
    ]
    # Warm evening ensemble (all 20 members >= 13.0C through midnight -> +2.9C above 10.1C morning trough) -> LOCKS!
    ens_warm = {
        int(datetime(2026, 10, 28, h, 0, tzinfo=tz_ny).astimezone(timezone.utc).timestamp()): [13.5] * 20
        for h in range(12, 24)
    }
    ens_warm[int(datetime(2026, 10, 29, 0, 0, tzinfo=tz_ny).astimezone(timezone.utc).timestamp())] = [13.2] * 20
    r_warm = compute_weather_probabilities(sp_low, dt_11.astimezone(timezone.utc), obs_low, ens_warm)
    assert r_warm["is_solar_lock"] is True and r_warm["locked_bucket_idx"] == 1

    # Cold-front evening ensemble (drops to 10.8C at 23:00 < 10.1 + 1.8 = 11.9C) -> MUST VETO morning lock!
    ens_front = dict(ens_warm)
    ens_front[int(datetime(2026, 10, 28, 23, 0, tzinfo=tz_ny).astimezone(timezone.utc).timestamp())] = [10.8] * 20
    r_front = compute_weather_probabilities(sp_low, dt_11.astimezone(timezone.utc), obs_low, ens_front)
    assert r_front["is_solar_lock"] is False

    # 2. NYSE (`6.5h/day`) & CME (`23h/day`) session variance clocks + Pyth `CM_B3` inclusion boxes
    fri_15_et = datetime(2026, 10, 30, 15, 0, tzinfo=tz_ny).timestamp()
    mon_1030_et = datetime(2026, 11, 2, 10, 30, tzinfo=tz_ny).timestamp()
    # Fri 15:00->16:00 (1.0h) + Sat/Sun (0.0h) + Mon 09:30->10:30 (1.0h) = exactly 2.0h RTH!
    assert abs(compute_effective_trading_hours(fri_15_et, mon_1030_et, "EQUITY_RTH") - 2.0) < 1e-6

    cal_boxes = detect_pyth_calendar_inclusion_boxes([
        {"asset": "WTI", "direction": "UP", "strike": 105.0, "fee_rate": 0.0, "start_ts": 1000.0, "end_ts": 50000.0, "ask_yes": 0.45, "ask_no": 0.56, "market_id": "w1", "condition_id": "cw1", "yes_token": "wy", "no_token": "wn"},
        {"asset": "WTI", "direction": "UP", "strike": 105.0, "fee_rate": 0.0, "start_ts": 900.0, "end_ts": 200000.0, "ask_yes": 0.42, "ask_no": 0.59, "market_id": "m1", "condition_id": "cm1", "yes_token": "my", "no_token": "mn"},
    ])
    assert len(cal_boxes) == 1 and abs(cal_boxes[0]["box_cost_net"] - 0.98) < 1e-6

    cvh_boxes = detect_pyth_close_vs_hit_boxes(
        close_rows=[{"asset": "SPY", "strike": 775.0, "is_downward": False, "fee_rate": 0.0, "end_ts": 5000.0, "ask_no": 0.55, "market_id": "c1", "condition_id": "cc1", "yes_token": "cy", "no_token": "cn"}],
        hit_rows=[{"asset": "SPY", "strike": 775.0, "direction": "UP", "fee_rate": 0.0, "start_ts": 1000.0, "end_ts": 9000.0, "ask_yes": 0.43, "market_id": "h1", "condition_id": "ch1", "yes_token": "hy", "no_token": "hn"}],
        now_ts=2000.0,
    )
    assert len(cvh_boxes) == 1 and abs(cvh_boxes[0]["box_cost_net"] - 0.98) < 1e-6

    # 3. NBA Zero-Fee Polish Middle & Dominance Box invariants (and rejection of anti-boxes & 1H markets)
    nba_ev = {
        "id": "nba_1",
        "slug": "nba-bkn-bos",
        "title": "Nets vs. Celtics",
        "endDate": "2026-10-28T23:30:00Z",
        "markets": [
            {"id": "ml", "conditionId": "c_ml", "sportsMarketType": "moneyline", "question": "Nets vs. Celtics", "outcomes": '["Nets", "Celtics"]', "clobTokenIds": '["t_nets_ml", "t_bos_ml"]', "feeType": "zero_fees", "feesEnabled": True, "feeSchedule": {"rate": 0}},
            {"id": "sp_bos", "conditionId": "c_sp1", "sportsMarketType": "spreads", "question": "Spread: Celtics (-4.5)", "outcomes": '["Celtics", "Nets"]', "line": -4.5, "clobTokenIds": '["t_bos_m45", "t_nets_p45"]', "feeType": "zero_fees", "feesEnabled": True, "feeSchedule": {"rate": 0}},
            {"id": "sp_1h", "conditionId": "c_1h", "sportsMarketType": "first_half_spreads", "question": "1H Spread: Celtics (-2.5)", "outcomes": '["Celtics", "Nets"]', "line": -2.5, "clobTokenIds": '["t_1h_a", "t_1h_b"]', "feeType": "zero_fees"},
            {"id": "tot_lo", "conditionId": "c_tl", "sportsMarketType": "totals", "question": "Nets vs. Celtics: O/U 215.5", "outcomes": '["Over", "Under"]', "line": 215.5, "clobTokenIds": '["t_ov_215", "t_un_215"]', "feeType": "zero_fees"},
            {"id": "tot_hi", "conditionId": "c_th", "sportsMarketType": "totals", "question": "Nets vs. Celtics: O/U 220.5", "outcomes": '["Over", "Under"]', "line": 220.5, "clobTokenIds": '["t_ov_220", "t_un_220"]', "feeType": "zero_fees"},
        ],
    }
    sp_nba = parse_nba_zero_fee_event(nba_ev, now_ts=1793220000.0)
    assert sp_nba is not None
    # 1H spread must be strictly excluded!
    assert all("1h" not in lg.token_id for lg in sp_nba.margin_legs)
    nba_arbs = detect_nba_dominance_boxes(
        sp_nba,
        {
            "t_bos_ml": 0.56,      # Celtics ML (M < 0)
            "t_nets_p45": 0.425,   # Nets +4.5 (M > -4.5) -> Celtics ML + Nets +4.5 = $0.985 Polish Middle (wins $2 if BOS wins by 1..4)!
            "t_bos_m45": 0.58,     # Celtics -4.5 (anti-box with Nets ML must NOT pair!)
            "t_nets_ml": 0.40,     # Nets ML + Celtics -4.5 = $0.98 ANTI-BOX (loses if BOS wins by 1..4) -> MUST BE REJECTED!
            "t_ov_215": 0.52,
            "t_un_220": 0.465,     # Over 215.5 + Under 220.5 = $0.985 Total Middle!
        },
        max_box_cost_net=0.994,
    )
    labels = {a["label"] for a in nba_arbs}
    assert "Nets +4.5 + Celtics ML" in labels
    assert "Over 215.5 + Under 220.5" in labels
    assert not any("Nets ML" in lbl and "Celtics -4.5" in lbl for lbl in labels), "Anti-box must never be emitted!"

    # 4. Zero-Fee NegRisk Slate early-NO bracket acceptance vs YES-resolved rejection
    nr_ev = {
        "id": "nr_elon",
        "title": "Elon tweets 48h?",
        "negRisk": True,
        "endDate": "2026-10-30T16:00:00Z",
        "markets": [
            {"id": "e0", "closed": True, "outcomePrices": '["0", "1"]'},  # <40 already resolved NO -> safe!
            {"id": "e1", "conditionId": "ce1", "groupItemTitle": "40-64", "clobTokenIds": '["ey1","en1"]', "feeType": "zero_fees"},
            {"id": "e2", "conditionId": "ce2", "groupItemTitle": "65-89", "clobTokenIds": '["ey2","en2"]', "feeType": "zero_fees"},
            {"id": "e3", "conditionId": "ce3", "groupItemTitle": "90+", "clobTokenIds": '["ey3","en3"]', "feeType": "zero_fees"},
        ],
    }
    assert parse_zero_fee_negrisk_slate(nr_ev, "elon-tweets-48h") is not None
    nr_ev["markets"][0]["outcomePrices"] = '["1", "0"]'
    assert parse_zero_fee_negrisk_slate(nr_ev, "elon-tweets-48h") is None

    # 5. B4_TOUCHED_BARRIER_WICK_LOCK finalized-1m sweep in Alpha124ShadowDaemon (explicitly unquarantined for legacy unit test)
    monkeypatch.setenv("PM_UNQUARANTINE_B4_WICK_LOCK", "1")
    monkeypatch.setattr(a124, "STATE_FILE", tmp_path / "b4_st.json")
    monkeypatch.setattr(a124, "LEDGER_FILE", tmp_path / "b4_ldg.jsonl")
    monkeypatch.setattr(a124, "OPPS_FILE", tmp_path / "b4_opps.json")

    async def _run_b4():
        d = a124.Alpha124ShadowDaemon(single_scan=True)
        now_b4 = time.time()
        d.spots["BTC"] = 84200.0
        d.barrier_rungs["m_b4"] = BarrierRungSpec(
            asset="BTC", horizon_group="WEEK", series_slug="btc-hit", event_id="ev_b4", market_id="m_b4",
            condition_id="0xcb4", group_label="↑ 85,000", question="Will BTC hit $85,000?", strike=85000.0,
            direction="UP", start_ts=now_b4 - 7200.0, end_ts=now_b4 + 86400.0, yes_token="t_b4_y", no_token="t_b4_n", fee_rate=0.07,
        )
        # Newly minted mid-month rung with low $0.085 ask must NEVER be falsely swept by B4!
        d.barrier_rungs["m_b4_stale"] = BarrierRungSpec(
            asset="BTC", horizon_group="MONTH", series_slug="btc-hit", event_id="ev_b4", market_id="m_b4_stale",
            condition_id="0xcst", group_label="↑ 85,000", question="Will BTC reach $85,000 in Oct?", strike=85000.0,
            direction="UP", start_ts=now_b4 - 600.0, end_ts=now_b4 + 86400.0, yes_token="t_b4_stale_y", no_token="t_b4_stale_n", fee_rate=0.07,
        )
        # Finalized 1m candle already wicked to $85,120 (>= 85000 * 1.0005), then spot faded to $84,200!
        d.barrier_ext_cache["ev_b4"] = (now_b4, (85120.0, 83900.0, 84200.0))

        async def fake_batch(toks, timeout=3.0):
            return {
                "t_b4_y": {"bids": [{"price": "0.95", "size": "200"}], "asks": [{"price": "0.97", "size": "200"}]},
                "t_b4_stale_y": {"bids": [{"price": "0.07", "size": "200"}], "asks": [{"price": "0.085", "size": "200"}]},
            }

        monkeypatch.setattr(d, "fetch_books_batch", fake_batch)
        opps_b4: list = []
        await d.scan_barrier_markets(opps_b4)
        assert any(p["sleeve"] == "B4_TOUCHED_BARRIER_WICK_LOCK" and p["dedupe_key"] == "B4_m_b4" for p in d.open_positions.values())
        assert not any(p["dedupe_key"] == "B4_m_b4_stale" for p in d.open_positions.values())

    asyncio.run(_run_b4())

    # 6. Per-market mid-month `m.startDate` isolation + `is_same_continuous_session` earnings-gap veto
    from src.polymarket_research.barrier_onetouch_svi_engine import parse_hit_event
    from src.polymarket_research.tradfi_sports_zero_fee_engine import is_same_continuous_session

    mid_ev = {
        "id": "ev_oct",
        "startDate": "2026-10-01T05:00:00Z",
        "endDate": "2026-11-01T03:59:59Z",
        "markets": [
            {
                "id": "m_init", "conditionId": "c1", "question": "Will ETH reach $3,000 in October?",
                "groupItemTitle": "↑ 3,000", "clobTokenIds": '["y1","n1"]', "startDate": "2026-10-01T05:00:00Z",
            },
            {
                "id": "m_minted", "conditionId": "c2", "question": "Will ETH reach $2,600 in October?",
                "groupItemTitle": "↑ 2,600", "clobTokenIds": '["y2","n2"]', "startDate": "2026-10-22T16:18:20Z",
                "description": "from the creation of this market through 11:59 PM ET",
            },
        ],
    }
    parsed_hit = {r.market_id: r for r in parse_hit_event(mid_ev, "ETH", "MONTHLY", "ethereum-hit-price-monthly")}
    assert parsed_hit["m_minted"].start_ts > parsed_hit["m_init"].start_ts + 15 * 86400.0
    ny_tz = ZoneInfo("America/New_York")
    t_tue_after = a124.datetime(2026, 10, 27, 23, 0, tzinfo=ny_tz).timestamp()
    t_fri_aft = a124.datetime(2026, 10, 30, 14, 0, tzinfo=ny_tz).timestamp()
    t_fri_close = a124.datetime(2026, 10, 30, 16, 0, tzinfo=ny_tz).timestamp()
    assert not is_same_continuous_session(t_tue_after, t_fri_close, "EQUITY_RTH"), "Multi-day / overnight earnings gap must be vetoed!"
    assert is_same_continuous_session(t_fri_aft, t_fri_close, "EQUITY_RTH"), "Friday same-session RTH final 2h must pass!"


def test_phase2_macro_counting_ctf_aaa_and_maker_anchors(monkeypatch, tmp_path) -> None:
    """Verifies Phase-2 roadmap sleeves (`TW1`, `FED1`, `COND1`, `CTF_OVR`, `GAS1`, `CM_SHOCK`, `AI1`, `D2`, `ZF_MAKER`)."""
    import asyncio
    from datetime import datetime
    from src.polymarket_research.riskless_protocol_v2_expansion import safe_zoneinfo as ZoneInfo
    from src.polymarket_research import alpha_124_shadow_daemon as a124
    from src.polymarket_research.macro_counting_ctf_engine import (
        ALL_FOMC_MASK,
        ALL_OIL_SENATE_MASK,
        build_fomc_truth_table_legs,
        build_oil_senate_truth_table_legs,
        detect_counting_subwindow_boxes,
        detect_d2_12pm_binance_boxes,
        evaluate_ai_elo_ci_lock,
        evaluate_counting_dead_no_locks,
        evaluate_locked_market_reward_carry,
        evaluate_pyth_catalyst_shock,
        find_cross_event_bitmask_boxes,
        parse_aaa_gas_html,
        parse_counting_slate_event,
        walk_equal_shares_overround_bids,
    )
    from src.polymarket_research.redeem_settled_positions import (
        encode_ctf_merge_or_split_calldata,
        inspect_mergeable_complete_set,
    )

    # 1. `TW1`: Counting truncation (`max(gamma_closed_floor, xtracker_total)`) + `48h ⊂ 7d` sub-window box
    ev_7d = {
        "id": "ev_elon_7d",
        "slug": "elon-musk-of-tweets-october-27-november-3",
        "title": "Elon Musk # tweets October 27 - November 3, 2026?",
        "endDate": "2026-11-03T17:00:00Z",
        "description": "from October 27, 2026, 12:00 PM ET to November 3, 2026, 12:00 PM ET",
        "markets": [
            {"id": "c7_0", "closed": True, "groupItemTitle": "<40", "outcomePrices": '["0","1"]'},
            {"id": "c7_1", "conditionId": "0xc71", "groupItemTitle": "40-64", "clobTokenIds": '["t7_y1","t7_n1"]', "feeType": "zero_fees", "rewardsMinSize": 50, "rewardsMaxSpread": 3.5},
            {"id": "c7_2", "conditionId": "0xc72", "groupItemTitle": "65-89", "clobTokenIds": '["t7_y2","t7_n2"]', "feeType": "zero_fees"},
            {"id": "c7_3", "conditionId": "0xc73", "groupItemTitle": "140+", "clobTokenIds": '["t7_yup","t7_nup"]', "feeType": "zero_fees"},
        ],
    }
    ev_48h = {
        "id": "ev_elon_48h",
        "slug": "elon-musk-of-tweets-october-29-october-31",
        "title": "Elon Musk # tweets October 29 - October 31, 2026?",
        "endDate": "2026-10-31T16:00:00Z",
        "description": "from October 29, 2026, 12:00 PM ET to October 31, 2026, 12:00 PM ET",
        "markets": [
            {"id": "c2_0", "conditionId": "0xc20", "groupItemTitle": "<40", "clobTokenIds": '["t2_ylo","t2_nlo"]', "feeType": "zero_fees"},
            {"id": "c2_1", "conditionId": "0xc21", "groupItemTitle": "40-89", "clobTokenIds": '["t2_ym","t2_nm"]', "feeType": "zero_fees"},
            {"id": "c2_2", "conditionId": "0xc22", "groupItemTitle": "90+", "clobTokenIds": '["t2_yup","t2_nup"]', "feeType": "zero_fees"},
        ],
    }
    s7 = parse_counting_slate_event(ev_7d, "elon-tweets", "elonmusk")
    s2 = parse_counting_slate_event(ev_48h, "elon-tweets-48h", "elonmusk")
    assert s7 is not None and s2 is not None and s7.gamma_closed_floor == 40
    xt_map = {
        s7.slug: {"total": 68, "hourly": [(s7.window_start_ts + 3600.0, 55)]},
    }
    v_floor, dead = evaluate_counting_dead_no_locks(s7, xt_map, safety_post_buffer=2)
    assert v_floor == 68 and [b.market_id for b in dead] == ["c7_1"]
    rw = evaluate_locked_market_reward_carry(1.0, 0.975, 0.990, 50.0, 3.5, 0.0)
    assert rw["eligible"] is True and 0.975 <= rw["resting_bid"] <= 0.985
    # With 55 banked posts prior to 48h start, 48h `90+` implies 7d `>= 145 >= 140+`!
    tw_boxes = detect_counting_subwindow_boxes([s7, s2], {"t2_nup": 0.44, "t7_yup": 0.54}, {"elonmusk": xt_map}, max_box_cost_net=0.99)
    assert any(b["box_kind"] == "TW1_UPPER_SUBWINDOW" and abs(b["box_cost_net"] - 0.98) < 1e-6 for b in tw_boxes)

    # 2. `FED1`: Exact 125-state FOMC vs `fed-3-parlay` bitmask dominance
    fomc_evs = [
        {"slug": "fed-decision-in-october-2026", "endDate": "2026-10-29T18:00:00Z", "markets": [
            {"id": "fo_p", "conditionId": "0xfop", "groupItemTitle": "No change", "clobTokenIds": '["fop_y","fop_n"]', "feeType": "zero_fees"},
        ]},
    ]
    par_evs = [
        {"slug": "fed-decisions-oct-jan", "endDate": "2027-01-29T19:00:00Z", "markets": [
            {"id": "fp_1", "conditionId": "0xfp1", "groupItemTitle": "Pause-Pause-Pause", "clobTokenIds": '["fp1_y","fp1_n"]', "feeType": "zero_fees"},
            {"id": "fp_2", "conditionId": "0xfp2", "groupItemTitle": "Hike-Pause-Pause", "clobTokenIds": '["fp2_y","fp2_n"]', "feeType": "zero_fees"},
            {"id": "fp_o", "conditionId": "0xfpo", "groupItemTitle": "Other", "clobTokenIds": '["fpo_y","fpo_n"]', "feeType": "zero_fees"},
        ]},
    ]
    f_legs = build_fomc_truth_table_legs(fomc_evs, par_evs)
    # `YES(OCT:PAUSE)` + `NO(PARLAY:Pause-Pause-Pause)` covers 100% of 125 states (`Pause-Pause-Pause` is a strict subset of `OCT:PAUSE`)!
    f_boxes = find_cross_event_bitmask_boxes(f_legs, {"fop_y": 0.88, "fp1_n": 0.105}, ALL_FOMC_MASK, max_2leg_cost=0.995)
    assert len(f_boxes) == 1 and f_boxes[0]["n_legs"] == 2 and f_boxes[0]["box_cost_net"] == 0.985

    # 3. `COND1`: Exact 9-state Oil x Senate 3-leg partition & `$80` vs `$85` 2-leg dominance
    os_evs = {
        "which-party-will-win-the-senate-in-2026": {"endDate": "2026-11-04T00:00:00Z", "markets": [
            {"id": "sm_d", "conditionId": "0xsmd", "groupItemTitle": "Democratic Party", "clobTokenIds": '["smd_y","smd_n"]', "feeType": "zero_fees"},
        ]},
        "who-wins-the-senate-pending-oil-above-or-below-80-before-the-midterms": {"endDate": "2026-11-04T00:00:00Z", "markets": [
            {"id": "s80_ld", "conditionId": "0x80ld", "groupItemTitle": "Oil < $80; D Senate", "clobTokenIds": '["o80ld_y","o80ld_n"]', "feeType": "zero_fees"},
            {"id": "s80_gd", "conditionId": "0x80gd", "groupItemTitle": "Oil ≥ $80; D Senate", "clobTokenIds": '["o80gd_y","o80gd_n"]', "feeType": "zero_fees"},
        ]},
        "who-wins-the-senate-pending-oil-below-85-before-the-midterms": {"endDate": "2026-11-04T00:00:00Z", "markets": [
            {"id": "s85_ld", "conditionId": "0x85ld", "groupItemTitle": "Oil < $85; D Senate", "clobTokenIds": '["o85ld_y","o85ld_n"]', "feeType": "zero_fees"},
        ]},
    }
    os_legs = build_oil_senate_truth_table_legs(os_evs)
    os_boxes = find_cross_event_bitmask_boxes(
        os_legs,
        {"o80ld_y": 0.01, "o80gd_y": 0.64, "smd_n": 0.335, "o80ld_n": 0.97, "o85ld_y": 0.015},
        ALL_OIL_SENATE_MASK,
        max_2leg_cost=0.995,
        max_3leg_cost=0.995,
    )
    assert any(b["n_legs"] == 3 and abs(b["box_cost_net"] - 0.985) < 1e-6 for b in os_boxes)
    assert any(b["n_legs"] == 2 and abs(b["box_cost_net"] - 0.985) < 1e-6 for b in os_boxes)

    # 4. `CTF_OVERROUND_MINT_SELL` & Polygon CTF Merge/Split ABI selectors
    ovr = walk_equal_shares_overround_bids(
        [
            {"bids": [{"price": "0.52", "size": "50"}], "fee_rate": 0.0, "fee_exponent": 1.0},
            {"bids": [{"price": "0.49", "size": "50"}], "fee_rate": 0.0, "fee_exponent": 1.0},
        ],
        target_mint_budget_usd=40.0,
        min_net_proceeds_per_set=1.004,
    )
    assert ovr["filled"] is True and ovr["net_proceeds_per_set"] == 1.01
    cid_hex = "0x" + "ab" * 32
    from src.polymarket_research import redeem_settled_positions as rsp
    _, cd_m_std = encode_ctf_merge_or_split_calldata(cid_hex, 25.0, is_split=False, neg_risk=False)
    _, cd_s_std = encode_ctf_merge_or_split_calldata(cid_hex, 25.0, is_split=True, neg_risk=False)
    _, cd_m_nr = encode_ctf_merge_or_split_calldata(cid_hex, 25.0, is_split=False, neg_risk=True)
    _, cd_s_nr = encode_ctf_merge_or_split_calldata(cid_hex, 25.0, is_split=True, neg_risk=True)
    assert cd_m_std[:10] == "0x9e7212ad" and cd_s_std[:10] == "0x72ce4275"
    assert cd_m_nr[:10] == "0xb10c5c17" and cd_s_nr[:10] == "0xa3d7da1d"
    monkeypatch.setattr(rsp, "get_token_balance_onchain", lambda addr, tok: 12.5 if tok == "tok_y" else 15.0)
    assert inspect_mergeable_complete_set("0x1111111111111111111111111111111111111111", "tok_y", "tok_n") == 12.5

    # 5. `GAS1`, `CM_SHOCK`, `AI1` staleness guard, `D2_12PM_BINANCE_BOX` & `ZERO_FEE_MAKER_ANCHOR_BOX`
    aaa_html = '<div>Price as of 10/27/26</div><td>$4.2661</td><td>$4.2661</td><td>$4.7966</td><td>$5.1822</td><td>$5.5656</td><td>$3.2856</td><td>$4.2602</td>'
    aaa_p = parse_aaa_gas_html(aaa_html)
    assert aaa_p == {"as_of_date": "2026-10-27", "current_regular": 4.2661, "yesterday_regular": 4.2602}

    # Pre-listed named-month guard: `"in November?"` listed Oct 25 must NOT start before Nov 1 ET
    from src.polymarket_research.tradfi_sports_zero_fee_engine import detect_pyth_calendar_inclusion_boxes, parse_pyth_hit_event
    nov_ev = {"id": "ev_nov", "startDate": "2026-10-25T04:02:00Z", "endDate": "2026-12-01T04:59:59Z", "markets": [{"id": "6172752", "conditionId": "0xnov", "question": "Will WTI Crude Oil (WTI) hit (HIGH) $100 in November?", "groupItemTitle": "↑ $100", "clobTokenIds": '["ny","nn"]', "feeType": "zero_fees", "description": "during a trading session of November 2026, any Pyth 1-minute candle"}]}
    nov_r = parse_pyth_hit_event(nov_ev, "WTI", "MONTHLY", "wti-hit")
    oct28_ts = datetime(2026, 10, 28, 12, 0, tzinfo=ZoneInfo("America/New_York")).timestamp()
    assert len(nov_r) == 1 and nov_r[0].start_ts > oct28_ts
    assert detect_pyth_calendar_inclusion_boxes([{"asset": "WTI", "direction": "UP", "strike": 100.0, "start_ts": oct28_ts - 86400.0, "end_ts": oct28_ts + 86400.0, "ask_no": 0.4, "ask_yes": 0.6, "fee_rate": 0.0}, {"asset": "WTI", "direction": "UP", "strike": 100.0, "start_ts": nov_r[0].start_ts, "end_ts": nov_r[0].end_ts, "ask_no": 0.5, "ask_yes": 0.5, "fee_rate": 0.0}], now_ts=oct28_ts) == []

    ny = ZoneInfo("America/New_York")
    t_eia = datetime(2026, 10, 28, 10, 31, tzinfo=ny).timestamp()  # Wed 10:31 AM ET EIA Crude
    t_off = datetime(2026, 10, 28, 11, 30, tzinfo=ny).timestamp()
    sh_ok = evaluate_pyth_catalyst_shock("WTI", 69.0, 70.2, 71.0, "UP", 3.0, 0.35, t_eia)
    sh_no = evaluate_pyth_catalyst_shock("WTI", 69.0, 70.2, 71.0, "UP", 3.0, 0.35, t_off)
    assert sh_ok["eligible"] is True and sh_ok["catalyst"] == "EIA_1030_PETROLEUM" and sh_ok["side"] == "YES"
    assert sh_no["eligible"] is False

    rows_ai = [{"organization": "Google", "rating": 1395, "rating_q025": 1388, "rating_q975": 1402}, {"organization": "OpenAI", "rating": 1372, "rating_q025": 1365, "rating_q975": 1379}]
    assert evaluate_ai_elo_ci_lock(rows_ai, 1000.0, 50000.0, 36000.0)["eligible"] is False, "Stale >6h snapshot must be rejected!"
    assert evaluate_ai_elo_ci_lock(rows_ai, 48000.0, 50000.0, 36000.0)["eligible"] is True

    d2 = detect_d2_12pm_binance_boxes(
        {"asset": "BTC", "market_id": "h1", "condition_id": "0xh1", "end_ts": 1793203200.0, "up_token": "h_up", "down_token": "h_dn", "fee_rate": 0.07},
        83800.0,
        [{"market_id": "d1", "condition_id": "0xd1", "end_ts": 1793203200.0, "strike": 84400.0, "is_downward": False, "yes_token": "d_y", "no_token": "d_n", "fee_rate": 0.07}],
    )
    assert len(d2) == 1 and d2[0]["leg_a"]["token_id"] == "h_up" and d2[0]["leg_b"]["token_id"] == "d_n"

    # End-to-end `ZERO_FEE_MAKER_ANCHOR_BOX` hedged fill + unhedged scratch in Alpha124ShadowDaemon
    monkeypatch.setattr(a124, "STATE_FILE", tmp_path / "zfa_st.json")
    monkeypatch.setattr(a124, "LEDGER_FILE", tmp_path / "zfa_ldg.jsonl")
    monkeypatch.setattr(a124, "OPPS_FILE", tmp_path / "zfa_opps.json")

    async def _run_zfa():
        d = a124.Alpha124ShadowDaemon(single_scan=True)
        now_z = 1793220000.0
        la = {"token_id": "za1", "opp_token_id": "za2", "condition_id": "0x1", "side": "YES", "label": "Nets +4.5", "market_id": "m1", "fee_rate": 0.0}
        lb = {"token_id": "zb1", "opp_token_id": "zb2", "condition_id": "0x2", "side": "YES", "label": "Celtics ML", "market_id": "m2", "fee_rate": 0.0}
        bk_a0 = {"bids": [{"price": "0.41", "size": "200"}], "asks": [{"price": "0.45", "size": "200"}]}
        bk_b0 = {"bids": [{"price": "0.54", "size": "300"}], "asks": [{"price": "0.56", "size": "300"}]}
        ok = d.post_zero_fee_maker_anchor_box("SP1_NBA", "NBA", "ZFA_TEST_1", la, lb, bk_a0, bk_b0, now_z + 7200.0, "Nets vs Celtics", now_z)
        assert ok is True and d.pending_zero_fee_maker_anchors["ZFA_TEST_1"]["bid_px"] == 0.42

        async def fake_bks_fill(toks, timeout=3.0):
            return {
                "za1": {"bids": [{"price": "0.41", "size": "200"}], "asks": [{"price": "0.42", "size": "200"}]},
                "zb1": {"bids": [{"price": "0.54", "size": "300"}], "asks": [{"price": "0.56", "size": "300"}]},
            }

        monkeypatch.setattr(d, "fetch_books_batch", fake_bks_fill)
        await d.manage_pending_zero_fee_maker_anchors(now_z + 2.0)
        assert any(p["sleeve"] in ("ZF_INTRADAY_MAKER_BOX", "ZERO_FEE_MAKER_ANCHOR_BOX") and p["entry_eff_px_t1000"] == 0.98 for p in d.open_positions.values())

    asyncio.run(_run_zfa())


def test_exp406_hardened_d1_maker_leg1_wfo_and_microstructure_shields(tmp_path: Path, monkeypatch) -> None:
    """EXP-PM-406: Verifies Purged-WFO Maker-Leg-1 calibration, 1c mid-book join OBI shield, 0.001-tick tail anchor, and directional cancel-on-move."""
    import asyncio
    import src.polymarket_research.alpha_124_shadow_daemon as a124
    from src.polymarket_research.orderflow_wfo_simulators import calibrate_d1_maker_leg1_wfo
    from src.polymarket_research.same_oracle_dominance_box import TwapCandleMarketSpec, determine_dominance_legs

    wfo = calibrate_d1_maker_leg1_wfo()
    assert wfo["sealed_holdout"]["legging_adjusted_pnl_usd"] > 0.0
    assert wfo["sealed_holdout"]["scratches"] == 0
    assert wfo["sealed_holdout"]["legging_adjusted_pnl_usd"] > wfo["unguarded_maker_holdout_baseline"]["legging_adjusted_pnl_usd"]

    monkeypatch.setattr(a124, "STATE_FILE", tmp_path / "m406_st.json")
    monkeypatch.setattr(a124, "LEDGER_FILE", tmp_path / "m406_ldg.jsonl")
    monkeypatch.setattr(a124, "OPPS_FILE", tmp_path / "m406_opps.json")
    monkeypatch.setenv("PM_QUARANTINE_LOSING_SLEEVES", "0")

    d = a124.Alpha124ShadowDaemon(single_scan=True)
    now_t = 1793226000.0
    s15 = TwapCandleMarketSpec(
        asset="BTC",
        horizon="15m",
        market_id="m15_btc",
        condition_id="0xc15",
        title="BTC 15m",
        start_iso="2026-10-28T22:15:00Z",
        end_iso="2026-10-28T22:30:00Z",
        start_ts=now_t - 700,
        end_ts=now_t + 200,
        up_token="t15u",
        down_token="t15d",
        fee_rate=0.07,
        fee_exponent=1.0,
        neg_risk=False,
        twap_lookback_sec=60,
        resolution_source="https://data.chain.link/streams/btc-usd-twap-60s-streams",
    )
    s5 = TwapCandleMarketSpec(
        asset="BTC",
        horizon="5m",
        market_id="m5_btc",
        condition_id="0xc5",
        title="BTC 5m",
        start_iso="2026-10-28T22:25:00Z",
        end_iso="2026-10-28T22:30:00Z",
        start_ts=now_t - 100,
        end_ts=now_t + 200,
        up_token="t5u",
        down_token="t5d",
        fee_rate=0.07,
        fee_exponent=1.0,
        neg_risk=False,
        twap_lookback_sec=60,
        resolution_source="https://data.chain.link/streams/btc-usd-twap-60s-streams",
    )
    dom = determine_dominance_legs(s15, 81000.0, s5, 81050.0, min_corridor_bps=3.0)
    assert dom is not None
    ta, tb = dom["leg_a"]["token_id"], dom["leg_b"]["token_id"]

    # 1. Collapsing L1 OBI (-0.50 < -0.15) on 1c mid-book spread MUST be vetoed
    bk_toxic = {"bids": [{"price": "0.48", "size": "20"}], "asks": [{"price": "0.49", "size": "60"}]}
    bk_hdg = {"bids": [{"price": "0.48", "size": "80"}], "asks": [{"price": "0.49", "size": "80"}]}
    assert d.post_maker_anchor_candidate(s15, s5, dom, bk_toxic, bk_toxic, now_ts=now_t) is False

    # 2. Healthy 1c mid-book spread ($0.48/$0.49 + $0.48/$0.49, taker=$1.0143) joins $0.48 (net=$0.9871 <= $0.988, saving 2.72c!)
    d.spots["BTC"] = 81025.0
    bk_calm = {"bids": [{"price": "0.48", "size": "90"}], "asks": [{"price": "0.49", "size": "80"}]}
    assert d.post_maker_anchor_candidate(s15, s5, dom, bk_calm, bk_hdg, now_ts=now_t) is True
    dk = f"D1_MKR_BTC_{s15.market_id}_{s5.market_id}"
    assert d.pending_maker_anchors[dk]["bid_px"] == 0.48 and d.pending_maker_anchors[dk]["queue_front"] is False

    # 3. Directional asymmetric spot shield: +3.0 bps favorable move for UP(K_low) keeps resting, -3.0 bps adverse drop cancels!
    bks_live = {ta: bk_calm, tb: bk_hdg}

    async def _fb(toks, timeout=2.5):
        return {t: bks_live[t] for t in toks if t in bks_live}

    monkeypatch.setattr(d, "fetch_books_batch", _fb)
    if dom["leg_a"]["side"] == "UP":
        d.spots["BTC"] = 81025.0 * 1.0003  # +3.0 bps favorable for UP
    else:
        d.spots["BTC"] = 81025.0 * 0.9997
    asyncio.run(d.manage_pending_maker_anchors(now_ts=now_t + 0.5))
    assert dk in d.pending_maker_anchors, "Favorable spot move must NOT cancel resting anchor!"

    if dom["leg_a"]["side"] == "UP":
        d.spots["BTC"] = 81025.0 * 0.99965  # -3.5 bps adverse for UP
    else:
        d.spots["BTC"] = 81025.0 * 1.00035
    asyncio.run(d.manage_pending_maker_anchors(now_ts=now_t + 0.8))
    assert dk not in d.pending_maker_anchors, "Adverse spot move > 2.5 bps MUST cancel resting anchor at $0 cost!"

    # 4. 0.001-tick sub-cent 4h/15m tail anchor ($0.964/$0.999 + $0.019/$0.020 -> taker=$1.0204, maker=$0.9854, saving 3.5c!)
    x4 = TwapCandleMarketSpec(
        asset="XRP",
        horizon="4h",
        market_id="m4_xrp",
        condition_id="0xx4",
        title="XRP 4h",
        start_iso="2026-10-28T20:00:00Z",
        end_iso="2026-10-29T00:00:00Z",
        start_ts=now_t - 14000,
        end_ts=now_t + 200,
        up_token="tx4u",
        down_token="tx4d",
        fee_rate=0.07,
        fee_exponent=1.0,
        neg_risk=False,
        twap_lookback_sec=60,
        resolution_source="https://data.chain.link/streams/xrp-usd-twap-60s-streams",
    )
    x15 = TwapCandleMarketSpec(
        asset="XRP",
        horizon="15m",
        market_id="m15_xrp",
        condition_id="0xx15",
        title="XRP 15m",
        start_iso="2026-10-28T23:45:00Z",
        end_iso="2026-10-29T00:00:00Z",
        start_ts=now_t - 700,
        end_ts=now_t + 200,
        up_token="tx15u",
        down_token="tx15d",
        fee_rate=0.07,
        fee_exponent=1.0,
        neg_risk=False,
        twap_lookback_sec=60,
        resolution_source="https://data.chain.link/streams/xrp-usd-twap-60s-streams",
    )
    dom_x = determine_dominance_legs(x4, 0.5200, x15, 0.5220, min_corridor_bps=3.0)
    assert dom_x is not None
    txa, txb = dom_x["leg_a"]["token_id"], dom_x["leg_b"]["token_id"]
    d.spots["XRP"] = 0.5210
    bks_live[txa] = {"bids": [{"price": "0.963", "size": "80"}], "asks": [{"price": "0.999", "size": "80"}]}
    bks_live[txb] = {"bids": [{"price": "0.018", "size": "80"}], "asks": [{"price": "0.020", "size": "80"}]}
    assert d.post_maker_anchor_candidate(x4, x15, dom_x, bks_live[txa], bks_live[txb], now_ts=now_t) is True
    dk_x = f"D1_MKR_XRP_{x4.market_id}_{x15.market_id}"
    assert d.pending_maker_anchors[dk_x]["bid_px"] == 0.964
    bks_live[txa] = {"bids": [{"price": "0.963", "size": "80"}], "asks": [{"price": "0.964", "size": "40"}]}
    asyncio.run(d.manage_pending_maker_anchors(now_ts=now_t + 1.0))
    open_x = [p for p in d.open_positions.values() if p["dedupe_key"] == dk_x]
    assert len(open_x) == 1 and open_x[0]["entry_eff_px_t1000"] < 0.988
    assert open_x[0]["extra"]["legging_drag_usd_by_tier"]["T1000"] > 0.0


def test_overround_bid_unwind_ctf_merge_and_corridor_preservation(tmp_path: Path, monkeypatch) -> None:
    import asyncio
    import time
    import src.polymarket_research.alpha_124_shadow_daemon as a124
    from src.polymarket_research.macro_counting_ctf_engine import walk_position_overround_bid_unwind
    from src.polymarket_research.polymarket_live_executor import PolymarketLiveExecutor

    # 1. Direct L2 bid-walk verification: partial-depth rejection + exact fee deduction
    thin_res = walk_position_overround_bid_unwind(
        [
            {"bids": [{"price": "0.52", "size": "25"}], "fee_rate": 0.0, "fee_exponent": 1.0},
            {"bids": [{"price": "0.52", "size": "15"}], "fee_rate": 0.0, "fee_exponent": 1.0},
        ],
        exact_shares=25.0,
        min_net_proceeds_per_set=1.005,
    )
    assert thin_res["filled"] is False, "Must reject partial unwind if any leg lacks 100% of exact_shares!"

    full_res = walk_position_overround_bid_unwind(
        [
            {"bids": [{"price": "0.52", "size": "40"}], "fee_rate": 0.0, "fee_exponent": 1.0},
            {"bids": [{"price": "0.51", "size": "40"}], "fee_rate": 0.0, "fee_exponent": 1.0},
        ],
        exact_shares=25.0,
        min_net_proceeds_per_set=1.005,
    )
    assert full_res["filled"] is True
    assert abs(full_res["net_proceeds_per_set"] - 1.030) < 1e-6

    # 2. Shadow daemon manage_open_positions:
    #   (a) FED1 long-dated FOMC box (TTE = 2000h > 1h) with L2 bids = $1.030 unwinds early (`EARLY_OVERROUND_BID_UNWIND`)
    #   (b) Near-expiry D1 box (TTE = 120s <= 1h) with L2 bids = $1.030 stays OPEN to preserve $2.00 corridor jackpot
    #   (c) Single-market C1_BINARY_COMPLETE_SET (age >= 15s) recycles immediately via `CTF_COMPLETE_SET_MERGED` at $1.00
    monkeypatch.setattr(a124, "STATE_FILE", tmp_path / "st_uw.json")
    monkeypatch.setattr(a124, "LEDGER_FILE", tmp_path / "ld_uw.jsonl")
    monkeypatch.setattr(a124, "OPPS_FILE", tmp_path / "op_uw.json")
    monkeypatch.setattr(a124, "LIVE_ALPHA124_STATE_MIRROR_FILE", tmp_path / "mirror_uw.json")
    d = a124.Alpha124ShadowDaemon(single_scan=True)
    now_t = time.time()

    d.open_positions["FED1_TEST"] = {
        "position_id": "FED1_TEST",
        "dedupe_key": "FED1_DK",
        "sleeve": "FED1_CENTRAL_BANK_LP_BOX",
        "asset_or_city": "FOMC",
        "title": "FOMC 2-Leg Box",
        "side": "BOX",
        "token_id": "tok_fomc_a+tok_fomc_b",
        "fee_rate": 0.0,
        "entry_ts": now_t - 60.0,
        "close_ts": now_t + 2000.0 * 3600.0,
        "entry_eff_px_t1000": 0.990,
        "p_model_entry": 1.0,
        "tier_fills": {"T100": {"shares": 10.0, "spent_usd": 9.90, "fee_usd": 0.0}, "T1000": {"shares": 25.0, "spent_usd": 24.75, "fee_usd": 0.0}},
        "extra": {
            "is_two_leg_box": True,
            "guaranteed_payout": 1.0,
            "leg_a": {"token_id": "tok_fomc_a", "market_id": "m_fomc_1", "side": "YES", "fee_rate": 0.0},
            "leg_b": {"token_id": "tok_fomc_b", "market_id": "m_fomc_2", "side": "NO", "fee_rate": 0.0},
        },
    }
    d.open_positions["D1_NEAR_TEST"] = {
        "position_id": "D1_NEAR_TEST",
        "dedupe_key": "D1_NEAR_DK",
        "sleeve": "D1_SAME_ORACLE_DOMINANCE_BOX",
        "asset_or_city": "BTC",
        "title": "BTC 15m/5m Corridor Box",
        "side": "BOX",
        "token_id": "tok_d1_a+tok_d1_b",
        "fee_rate": 0.07,
        "entry_ts": now_t - 45.0,
        "close_ts": now_t + 120.0,
        "entry_eff_px_t1000": 0.980,
        "p_model_entry": 1.0,
        "tier_fills": {"T1000": {"shares": 25.0, "spent_usd": 24.50, "fee_usd": 0.0}},
        "extra": {
            "guaranteed_payout": 1.0,
            "leg_a": {"token_id": "tok_d1_a", "market_id": "m_d1_1", "side": "UP", "fee_rate": 0.07},
            "leg_b": {"token_id": "tok_d1_b", "market_id": "m_d1_2", "side": "DOWN", "fee_rate": 0.07},
        },
    }
    d.open_positions["C1_MERGE_TEST"] = {
        "position_id": "C1_MERGE_TEST",
        "dedupe_key": "C1_DK",
        "sleeve": "C1_BINARY_COMPLETE_SET",
        "asset_or_city": "BTC",
        "title": "BTC Single-Condition Complete Set",
        "side": "COMPLETE_SET",
        "token_id": "tok_c1_y+tok_c1_n",
        "fee_rate": 0.0,
        "entry_ts": now_t - 30.0,
        "close_ts": now_t + 7200.0,
        "entry_eff_px_t1000": 0.985,
        "p_model_entry": 1.0,
        "tier_fills": {"T1000": {"shares": 20.0, "spent_usd": 19.70, "fee_usd": 0.0}},
        "extra": {
            "guaranteed_payout": 1.0,
            "leg_a": {"token_id": "tok_c1_y", "market_id": "m_c1_same", "side": "YES", "fee_rate": 0.0},
            "leg_b": {"token_id": "tok_c1_n", "market_id": "m_c1_same", "side": "NO", "fee_rate": 0.0},
        },
    }

    books_map = {
        "tok_fomc_a": {"bids": [{"price": "0.52", "size": "50"}], "asks": [{"price": "0.54", "size": "50"}]},
        "tok_fomc_b": {"bids": [{"price": "0.51", "size": "50"}], "asks": [{"price": "0.53", "size": "50"}]},
        "tok_d1_a": {"bids": [{"price": "0.53", "size": "50"}], "asks": [{"price": "0.54", "size": "50"}]},
        "tok_d1_b": {"bids": [{"price": "0.52", "size": "50"}], "asks": [{"price": "0.53", "size": "50"}]},
        "tok_c1_y": {"bids": [{"price": "0.49", "size": "50"}], "asks": [{"price": "0.50", "size": "50"}]},
        "tok_c1_n": {"bids": [{"price": "0.49", "size": "50"}], "asks": [{"price": "0.50", "size": "50"}]},
    }

    async def _fake_fetch(url: str, timeout: float = 2.5):
        for tk, bk in books_map.items():
            if f"token_id={tk}" in url:
                return bk
        return None

    monkeypatch.setattr(d, "fetch_json", _fake_fetch)
    asyncio.run(d.manage_open_positions())

    assert "D1_NEAR_TEST" in d.open_positions, "Near-expiry D1 box must NOT unwind early on +3c overround; preserve $2.00 corridor!"
    assert "FED1_TEST" not in d.open_positions
    assert "C1_MERGE_TEST" not in d.open_positions
    closed_by_id = {c["position_id"]: c for c in d.closed_positions}
    assert closed_by_id["FED1_TEST"]["status"] == "EARLY_OVERROUND_BID_UNWIND"
    assert abs(closed_by_id["FED1_TEST"]["tier_pnls_usd"]["T1000"] - 1.00) < 1e-6
    assert closed_by_id["C1_MERGE_TEST"]["status"] == "CTF_COMPLETE_SET_MERGED"
    assert abs(closed_by_id["C1_MERGE_TEST"]["tier_pnls_usd"]["T1000"] - 0.30) < 1e-6

    # 3. Executor CTF / NegRiskAdapter mergePositions calldata verification
    ex = PolymarketLiveExecutor(dry_run=True, ledger_path=tmp_path / "merge_ex.jsonl")
    cond_hex = "0x" + ("cd" * 32)
    m_ctf = ex.merge_complete_set_positions(cond_hex, 25.0, neg_risk=False)
    m_nr = ex.merge_complete_set_positions(cond_hex, 25.0, neg_risk=True)
    assert m_ctf["merged"] is True and m_ctf["target_contract"].lower() == ex.CTF_ADDRESS.lower()
    assert m_ctf["calldata"].startswith("0x9e7212ad")
    assert m_nr["merged"] is True and m_nr["target_contract"].lower() == ex.NEG_RISK_ADAPTER_ADDRESS.lower()
    assert m_nr["calldata"].startswith("0xb10c5c17")


def test_d1_quiet_book_graduation_and_close_position_growth_tier_promotion(tmp_path: Path, monkeypatch) -> None:
    import json
    import time
    import src.polymarket_research.polymarket_live_harvester as harvester_mod
    from src.polymarket_research.polymarket_live_harvester import ExecutionStatus, PolymarketLiveHarvester

    live_dir = tmp_path / "live_pm"
    live_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(harvester_mod, "DATA_DIR", live_dir)
    monkeypatch.setattr(harvester_mod, "STATE_FILE", live_dir / "live_harvester_state.json")
    monkeypatch.setenv("PM_DISABLE_NYSE_BLACKOUT", "1")

    # D1_SAME_ORACLE_DOMINANCE_BOX has only 5 settled (<8), whereas D1_QUIET_BOOK_BOX is 13/13 graduated!
    (live_dir / "alpha124_shadow_state.json").write_text(
        json.dumps(
            {
                "by_sleeve": {
                    "D1_SAME_ORACLE_DOMINANCE_BOX": {
                        "closed": 5,
                        "win_rate_pct": 100.0,
                        "realized_pnl_t1000_usd": 15.0,
                        "legging_adjusted_pnl_t1000_usd": 12.0,
                    },
                    "D1_QUIET_BOOK_BOX": {
                        "closed": 13,
                        "win_rate_pct": 100.0,
                        "realized_pnl_t1000_usd": 43.25,
                        "legging_adjusted_pnl_t1000_usd": 42.18,
                    },
                },
                "by_d1_asset": {},
            }
        ),
        encoding="utf-8",
    )

    h = PolymarketLiveHarvester(
        dry_run=True, dynamic_sizing=True, hold_to_maturity=False, ticket_notional=12.0,
        max_exposure=76.25, max_concurrent=2, allowed_assets={"BTC", "ETH"},
    )
    h.dry_run = False
    h.executor.dry_run = False
    h.executor.auth_mode = "AUTHENTICATED_L2"
    h.executor.is_authenticated = True
    h.executor.is_heartbeat_healthy = lambda: True
    h.state_file = live_dir / "live_harvester_state.json"
    h._startup_reconciled = True
    h._last_known_collateral = 138.98
    h.high_water_mark_equity = 138.98
    h._update_equity_tier(138.98)
    assert h.current_equity_tier == "RECOVERY"

    tok_a = "111111111111111111111111111111"
    tok_oa = "222222222222222222222222222222"
    tok_b = "333333333333333333333333333333"
    tok_ob = "444444444444444444444444444444"
    now_u = time.time()
    base_cand = {
        "box_id": "D1_QUIET_BTC_1",
        "dedupe_key": "D1_QB_BTC_1",
        "box_type": "DOMINANCE",
        "ts_unix": now_u,
        "expiry_ts": now_u + 180.0,
        "asset": "BTC",
        "corridor_bps": 8.0,
        "k_low": 80000.0,
        "k_high": 80064.0,
        "is_quiet_book": True,
        "shares": 25,
        "box_cost_net": 0.981,
        "max_box_cost_net": 0.985,
        "leg_a_token_id": tok_a,
        "leg_a_opp_token_id": tok_oa,
        "leg_a_label": "15M_UP",
        "leg_a_side": "UP",
        "leg_a_horizon": "15m",
        "leg_a_market_id": "610001",
        "leg_a_condition_id": "0x" + ("11" * 32),
        "leg_a_strike": 80000.0,
        "leg_a_limit_price": 0.47,
        "leg_a_avail_shares": 120.0,
        "leg_a_fee_rate": 0.07,
        "leg_a_fee_exponent": 1.0,
        "leg_b_token_id": tok_b,
        "leg_b_opp_token_id": tok_ob,
        "leg_b_label": "5M_DOWN",
        "leg_b_side": "DOWN",
        "leg_b_horizon": "5m",
        "leg_b_market_id": "610002",
        "leg_b_condition_id": "0x" + ("22" * 32),
        "leg_b_strike": 80064.0,
        "leg_b_limit_price": 0.47,
        "leg_b_avail_shares": 120.0,
        "leg_b_fee_rate": 0.07,
        "leg_b_fee_exponent": 1.0,
    }
    # Ungraduated D1_SAME_ORACLE_DOMINANCE_BOX is rejected while D1_QUIET_BOOK_BOX is accepted!
    res_core_blk = h.maybe_execute_graduated_d1_box({**base_cand, "sleeve_source": "D1_SAME_ORACLE_DOMINANCE_BOX", "dedupe_key": "D1_CORE_BLK"})
    assert res_core_blk["executed"] is False and res_core_blk["reason"] == "D1_NOT_YET_8_OF_8_GRADUATED"

    qb_books = {
        tok_a: {"asks": [{"price": "0.47", "size": "120"}], "bids": [{"price": "0.45", "size": "120"}]},
        tok_b: {"asks": [{"price": "0.47", "size": "120"}], "bids": [{"price": "0.45", "size": "120"}]},
        tok_oa: {"asks": [{"price": "0.55", "size": "120"}], "bids": [{"price": "0.52", "size": "120"}]},
        tok_ob: {"asks": [{"price": "0.55", "size": "120"}], "bids": [{"price": "0.47", "size": "120"}]},
    }
    h.executor.get_market_book = lambda tid: qb_books[tid]
    h._wallet_token_balance = lambda tid: (0.0, h.ONCHAIN_SOURCE)
    captured_qb = {}

    def _mock_qb_box(**kw):
        captured_qb.update(kw)
        sh = float(kw["shares"])
        return {
            "success": True,
            "box_id": kw["box_id"],
            "shares": sh,
            "leg_1": {"token_id": tok_a, "label": kw["leg_a_label"], "price": 0.47, "orderID": "OID_QBA", "raw": {"makingAmount": round(sh * 0.47, 2)}},
            "leg_2": {"token_id": tok_b, "label": kw["leg_b_label"], "price": 0.47, "orderID": "OID_QBB", "raw": {"makingAmount": round(sh * 0.47, 2)}},
        }

    h.executor.execute_atomic_dominance_box = _mock_qb_box
    res_qb_ok = h.maybe_execute_graduated_d1_box({**base_cand, "sleeve_source": "D1_QUIET_BOOK_BOX"})
    assert res_qb_ok["executed"] is True
    assert captured_qb["parallel_dispatch"] is False, "Tighter (0.975..0.985] quiet box must preserve sequential Leg-1 dispatch!"
    assert h.active_positions["D1_QUIET_BTC_1_L1"]["sleeve_source"] == "D1_QUIET_BOOK_BOX"
    h.active_positions.clear()

    # Deterministic RECOVERY -> GROWTH tier promotion on _close_position ($108.78 free + $32.90 exit cash = $141.68)
    h._last_known_collateral = 108.78
    h.active_positions["LIVE_WIN_141"] = {
        "trade_id": "LIVE_WIN_141",
        "token_id": "tok_eth_up",
        "target_token": "UP",
        "asset": "ETH",
        "entry_price": 0.85,
        "entry_shares": 35.0,
        "remaining_shares": 0.0,
        "filled_exit_shares": 35.0,
        "notional_usd": 29.75,
        "fee_usd": 0.45,
        "confirmed_realized_cash": 32.90,
        "realized_exit_cash": 32.90,
        "realized_exit_fee": 0.0,
        "entry_ts": now_u - 120.0,
        "candle_expiry_ts": now_u + 1800.0,
        "status": ExecutionStatus.POSITION_CONFIRMED,
    }
    net_pnl = h._close_position("LIVE_WIN_141", h.active_positions["LIVE_WIN_141"], ExecutionStatus.FILLED, "MAKER_SCALP_FILLED_CLOB", won=True)
    assert abs(net_pnl - 2.70) < 1e-2
    assert h.current_equity_tier == "GROWTH"
    assert abs(h.max_exposure - 106.26) < 1e-2
    assert h.max_concurrent_positions == 3
    assert abs(h.dynamic_bankroll_pct - 0.26) < 1e-6
    persisted = json.loads((live_dir / "live_harvester_state.json").read_text(encoding="utf-8"))
    assert persisted["equity_tier"] == "GROWTH"
    assert abs(float(persisted["max_exposure"]) - 106.26) < 1e-2
    assert int(persisted["max_concurrent_positions"]) == 3


def test_bond1_uma_resolution_carry_onchain_and_settlement_guard(tmp_path: Path, monkeypatch) -> None:
    import asyncio
    import src.polymarket_research.alpha_124_shadow_daemon as a124
    import src.polymarket_research.uma_nba_endgame_engine as uma_mod
    from src.polymarket_research.uma_nba_endgame_engine import (
        HALF_E18,
        ONE_E18,
        is_objective_uma_market,
        verify_uma_onchain_proposal_sync,
    )

    base_mkt = {
        "id": "990001",
        "conditionId": "0x" + ("aa" * 32),
        "questionID": "0x" + ("bb" * 32),
        "negRisk": True,
        "negRiskRequestID": "0x" + ("cc" * 32),
        "resolvedBy": "0x69c47De9D4D3Dad79590d61b9e05918E03775f24",
        "closed": False,
        "archived": False,
        "acceptingOrders": True,
        "umaResolutionStatus": "proposed",
        "umaResolutionStatuses": '["proposed"]',
        "outcomes": '["Yes", "No"]',
        "outcomePrices": '["0.004", "0.996"]',
        "clobTokenIds": '["tok_uma_yes", "tok_uma_no"]',
        "question": "Will the highest temperature in Tokyo be 21°C on October 28?",
        "description": "Resolves via https://aviationweather.gov/api/data/metar?ids=RJTT routine METAR; SPECI excluded.",
        "feesEnabled": False,
    }
    ok_w, tag_w = is_objective_uma_market(base_mkt)
    assert ok_w is True and tag_w == "VERIFIED_PRIMARY_ORACLE"

    # Reject speech/editorial markets, prior disputes, and missing negRiskRequestID
    ok_sp, rsn_sp = is_objective_uma_market({**base_mkt, "question": 'Will Trump say "Tariff" during his speech?'})
    assert ok_sp is False and rsn_sp == "SUBJECTIVE_OR_SPEECH_VETO"
    ok_disp, rsn_disp = is_objective_uma_market({**base_mkt, "umaResolutionStatuses": '["proposed", "disputed", "proposed"]'})
    assert ok_disp is False and rsn_disp == "PRIOR_DISPUTE_HISTORY"
    ok_nr_miss, rsn_nr = is_objective_uma_market({**base_mkt, "negRiskRequestID": ""})
    assert ok_nr_miss is False and rsn_nr == "MISSING_REQUEST_ID"

    def _build_gq_hex(req_ts: int, anc: bytes, reset: bool = False) -> str:
        words = [b"\x00" * 32 for _ in range(13)]
        words[1] = req_ts.to_bytes(32, "big")
        words[4] = (7200).to_bytes(32, "big")
        words[8] = (1 if reset else 0).to_bytes(32, "big")
        words[12] = (12 * 32).to_bytes(32, "big")  # 384 -> offset 32 + 384 = 416 = 13 * 32
        pad = b"\x00" * ((32 - (len(anc) % 32)) % 32)
        return "0x" + b"".join(words).hex() + len(anc).to_bytes(32, "big").hex() + (anc + pad).hex()

    def _build_rq_hex(proposer_hex: str, disputer_hex: str, prop_price: int, exp_ts: int) -> str:
        w = [b"\x00" * 32 for _ in range(16)]
        w[0] = bytes.fromhex(proposer_hex.replace("0x", "").rjust(64, "0"))
        w[1] = bytes.fromhex(disputer_hex.replace("0x", "").rjust(64, "0"))
        w[10] = (7200).to_bytes(32, "big")
        p_u256 = prop_price if prop_price >= 0 else (1 << 256) + prop_price
        w[11] = p_u256.to_bytes(32, "big")
        w[13] = exp_ts.to_bytes(32, "big")
        return "0x" + b"".join(w).hex()

    now_u = 1793200000.0
    exp_u = int(now_u + 3600)  # proposed 3600s ago (>=120s), 3600s remaining (<=7500s)
    anc_b = b"q: title: Tokyo 21C, res_data: p1: 0, p2: 1, p3: 0.5."
    oo_addr_hex = "0x" + "2c0367a9db231ddebd88a94b4f6461a6e47c58b1".rjust(64, "0")
    prop_addr = "0x" + ("11" * 20)

    rpc_state = {"oo_state": 2, "disputer": uma_mod.ZERO_ADDR, "price": 0, "reset": False, "exp": exp_u}

    def _fake_rpc_post(rpc_url: str, payload, timeout: float = 5.0):
        out = []
        for item in payload:
            cid = item["id"]
            if cid == 1:
                out.append({"id": 1, "result": _build_gq_hex(1793190000, anc_b, reset=rpc_state["reset"])})
            elif cid == 2:
                out.append({"id": 2, "result": oo_addr_hex})
            elif cid == 10:
                out.append({"id": 10, "result": hex(rpc_state["oo_state"])})
            elif cid == 11:
                out.append({"id": 11, "result": _build_rq_hex(prop_addr, rpc_state["disputer"], rpc_state["price"], rpc_state["exp"])})
        return out

    uma_mod._OO_ADDR_CACHE.clear()
    monkeypatch.setattr(uma_mod, "_rpc_post", _fake_rpc_post)

    # 1. Valid proposedPrice == 0 (p1) -> maps to outcomes[1] == "No" (`tok_uma_no`)
    v_ok = verify_uma_onchain_proposal_sync(base_mkt, rpc_url="http://mock", now_ts=now_u)
    assert v_ok["verified"] is True
    assert v_ok["win_index"] == 1 and v_ok["win_outcome_name"] == "No" and v_ok["win_token"] == "tok_uma_no"

    # 2. Reject active disputer, 50/50 tie split, question reset, and too-fresh (<120s) proposal
    rpc_state["disputer"] = "0x" + ("99" * 20)
    assert verify_uma_onchain_proposal_sync(base_mkt, rpc_url="http://mock", now_ts=now_u)["verified"] is False
    rpc_state["disputer"] = uma_mod.ZERO_ADDR
    rpc_state["price"] = HALF_E18
    assert verify_uma_onchain_proposal_sync(base_mkt, rpc_url="http://mock", now_ts=now_u)["reason"] == "TIE_50_50_PROPOSAL_VETO"
    rpc_state["price"] = 0
    rpc_state["reset"] = True
    assert verify_uma_onchain_proposal_sync(base_mkt, rpc_url="http://mock", now_ts=now_u)["verified"] is False
    rpc_state["reset"] = False
    rpc_state["exp"] = int(now_u + 7150)  # only 50s old (< 120s)
    assert "PROPOSAL_TOO_FRESH" in verify_uma_onchain_proposal_sync(base_mkt, rpc_url="http://mock", now_ts=now_u)["reason"]
    rpc_state["exp"] = exp_u

    # 3. Daemon scan + Settlement Guard: must NOT self-settle on best_bid=0.992 while UMA is still "proposed"!
    monkeypatch.setattr(a124, "STATE_FILE", tmp_path / "b1_state.json")
    monkeypatch.setattr(a124, "LEDGER_FILE", tmp_path / "b1_ledger.jsonl")
    monkeypatch.setattr(a124, "OPPS_FILE", tmp_path / "b1_opps.json")
    gamma_resolved = {"done": False}

    async def _run_bond_sim() -> None:
        d = a124.Alpha124ShadowDaemon(single_scan=True)
        d.uma_proposed_markets = {"990001": base_mkt}
        d.last_uma_discovery_ts = now_u

        async def _fake_disc(ts: float) -> None:
            d.uma_proposed_markets = {"990001": base_mkt}

        async def _fake_fetch(url: str, timeout: float = 4.0):
            if "tok_uma_no" in url:
                return {"bids": [{"price": "0.991", "size": "500"}], "asks": [{"price": "0.992", "size": "500"}]}
            if "tok_uma_yes" in url:
                return {"bids": [{"price": "0.001", "size": "200"}], "asks": [{"price": "0.004", "size": "500"}]}
            if "/markets/990001" in url:
                if gamma_resolved["done"]:
                    return {**base_mkt, "closed": True, "umaResolutionStatus": "resolved", "outcomePrices": '["0", "1"]'}
                return {**base_mkt, "closed": False, "umaResolutionStatus": "proposed"}
            return None

        async def _fake_batch(toks, timeout: float = 3.5):
            return {t: await _fake_fetch(t) for t in toks}

        monkeypatch.setattr(d, "discover_uma_proposed_markets", _fake_disc)
        monkeypatch.setattr(d, "fetch_json", _fake_fetch)
        monkeypatch.setattr(d, "fetch_books_batch", _fake_batch)

        opps: list = []
        await d.scan_uma_resolution_bonds(opps, now_ts=now_u)
        assert len(d.open_positions) == 1
        pid = next(iter(d.open_positions))
        pos = d.open_positions[pid]
        assert pos["sleeve"] == "BOND1_UMA_RESOLUTION_CARRY"
        assert abs(float(pos["entry_eff_px_t1000"]) - 0.992) < 1e-4

        # Force close_ts into the past while market is still UMA "proposed" and best_bid=0.991 (>=0.99!)
        pos["close_ts"] = time.time() - 120.0
        await d.manage_open_positions()
        assert pid in d.open_positions, "BOND1 must NEVER self-settle on CLOB best_bid >= 0.99 while UMA is still proposed!"

        # Once UMA resolves on Gamma, settles cleanly at $1.00
        gamma_resolved["done"] = True
        await d.manage_open_positions()
        assert pid not in d.open_positions
        assert d.closed_positions[-1]["won"] is True
        assert abs(d.closed_positions[-1]["tier_pnls_usd"]["T1000"] - round(120.0 / 0.992 - 120.0, 2)) < 0.05

    import time
    asyncio.run(_run_bond_sim())


def test_w1_v2_cape_town_fact_and_low_trough_lock_cold_front_veto() -> None:
    from datetime import date
    from src.polymarket_research.weather_metar_engine import (
        HIGH_VOLUME_WEATHER_SERIES,
        STATION_CATALOG,
        WeatherBucket,
        WeatherEventSpec,
        compute_weather_probabilities,
        parse_metar_line,
        parse_weather_event,
    )

    assert "FACT" in STATION_CATALOG
    for req_s in (
        "atlanta-daily-weather",
        "san-francisco-daily-weather",
        "seattle-daily-weather",
        "amsterdam-daily-weather",
        "cape-town-daily-weather",
        "tokyo-daily-lowest-temperature",
    ):
        assert req_s in HIGH_VOLUME_WEATHER_SERIES

    # Cape Town (FACT) routine METAR description without aviationweather.gov link parses cleanly in live mode
    ev_fact = {
        "id": "ev_fact_1",
        "title": "Highest temperature in Cape Town on October 29?",
        "series": [{"slug": "cape-town-daily-weather"}],
        "endDate": "2026-10-29T22:00:00Z",
        "markets": [
            {
                "id": f"m_{i}",
                "conditionId": f"0x{i}",
                "groupItemTitle": lbl,
                "clobTokenIds": f'["y_{i}", "n_{i}"]',
                "description": "Resolves to the highest temperature recorded in a routine (METAR) observation for Cape Town International Airport (FACT) on October 29, 2026. SPECI reports are excluded.",
            }
            for i, lbl in enumerate(["18°C or below", "19°C", "20°C", "21°C or higher"])
        ],
    }
    sp_fact = parse_weather_event(ev_fact)
    assert sp_fact is not None and sp_fact.icao == "FACT" and sp_fact.city == "Cape Town"

    # Legacy Wunderground station without SPECI/routine(METAR) is still rejected in live mode
    ev_legacy = {
        **ev_fact,
        "markets": [{**m, "description": "Resolves via Wunderground station history for Cape Town (FACT)."} for m in ev_fact["markets"]],
    }
    assert parse_weather_event(ev_legacy, allow_historical_same_station=False) is None

    # Morning LOW trough lock: 11:00 JST (02:00 UTC) after 05:00 JST trough of 12.0°C, now warmed to 15.4°C (+3.4°C cushion)
    eval_utc = datetime(2026, 10, 29, 2, 0, tzinfo=timezone.utc)
    obs_trough = parse_metar_line("METAR RJTT 282000Z 34008KT 9999 FEW030 12/06 Q1018 RMK T01200060", "RJTT", eval_utc, "Asia/Tokyo")
    obs_warm = parse_metar_line("METAR RJTT 290200Z 02009KT 9999 FEW035 15/07 Q1019 RMK T01540070", "RJTT", eval_utc, "Asia/Tokyo")
    assert obs_trough is not None and obs_warm is not None

    buckets = [
        WeatherBucket("b1", "c1", "11°C or below", "11C-", "y1", "n1", "C", float("-inf"), 11.0),
        WeatherBucket("b2", "c2", "12°C", "12C", "y2", "n2", "C", 12.0, 12.0),
        WeatherBucket("b3", "c3", "13°C", "13C", "y3", "n3", "C", 13.0, 13.0),
        WeatherBucket("b4", "c4", "14°C or higher", "14C+", "y4", "n4", "C", 14.0, float("inf")),
    ]
    sp_low = WeatherEventSpec(
        event_id="ev_rjtt_low",
        slug="tokyo-low-oct-29",
        series_slug="tokyo-daily-lowest-temperature",
        title="Lowest temperature in Tokyo on October 29?",
        icao="RJTT",
        city="Tokyo",
        lat=35.5523,
        lon=139.7798,
        tz_name="Asia/Tokyo",
        obs_date=date(2026, 10, 29),
        metric="LOW",
        unit="C",
        fee_type="zero_fees",
        end_date_iso="2026-10-29T15:00:00Z",
        buckets=buckets,
    )
    base_hr = int(eval_utc.timestamp())
    # Case A: Warm afternoon/evening NWP ensemble (all 40 members >= 15.0°C >= 12.0 + 2.0°C) -> locks 12°C!
    ens_safe = {base_hr + h * 3600: [15.5 + 0.02 * m for m in range(40)] for h in range(0, 14)}
    res_safe = compute_weather_probabilities(sp_low, eval_utc, [obs_trough, obs_warm], ens_safe)
    assert res_safe["is_solar_lock"] is True and res_safe["locked_bucket_idx"] == 1 and res_safe["p_locked_bucket"] >= 0.93

    # Case B: Evening cold front in NWP ensemble dropping to 13.2°C (< 12.0 + 2.0°C) -> morning lock VETOED!
    ens_cold_front = {
        base_hr + h * 3600: ([13.2 + 0.05 * m for m in range(40)] if h == 11 else [15.5 for _ in range(40)])
        for h in range(0, 14)
    }
    res_veto = compute_weather_probabilities(sp_low, eval_utc, [obs_trough, obs_warm], ens_cold_front)
    assert res_veto["is_solar_lock"] is False


def test_sp2_nba_endgame_lock_espn_parser_and_overtime_trap_veto() -> None:
    from src.polymarket_research.tradfi_sports_zero_fee_engine import NbaGameSpec, NbaOutcomeLeg
    from src.polymarket_research.uma_nba_endgame_engine import (
        LiveNbaGameState,
        evaluate_nba_endgame_locks,
        match_nba_live_game,
        parse_espn_nba_scoreboard,
        verify_uma_against_nba_live,
    )

    espn_sample = {
        "events": [
            {
                "id": "401700001",
                "date": "2026-10-29T00:00Z",
                "competitions": [
                    {
                        "date": "2026-10-29T00:00Z",
                        "status": {"clock": 35.0, "displayClock": "0:35", "period": 4, "type": {"state": "in", "completed": False}},
                        "competitors": [
                            {"homeAway": "home", "score": "114", "team": {"name": "Celtics", "abbreviation": "BOS"}},
                            {"homeAway": "away", "score": "103", "team": {"name": "Heat", "abbreviation": "MIA"}},
                        ],
                    }
                ],
            }
        ]
    }
    board = parse_espn_nba_scoreboard(espn_sample)
    assert len(board) == 1 and board[0].home_score == 114 and board[0].away_score == 103 and board[0].clock_sec == 35.0

    tip_ts = 1793232000.0
    board[0].start_ts = tip_ts
    spec = NbaGameSpec(
        event_id="nba_1",
        slug="nba-mia-bos",
        title="Heat vs. Celtics",
        team_a="Heat",
        team_b="Celtics",
        tipoff_ts=tip_ts,
        settle_est_ts=tip_ts + 9600.0,
        margin_legs=[
            NbaOutcomeLeg("m_ml", "c_ml", "moneyline", "tok_mia", "tok_bos", 0, "YES", "ML Heat", "GT", 0.0),
            NbaOutcomeLeg("m_ml", "c_ml", "moneyline", "tok_bos", "tok_mia", 1, "NO", "ML Celtics", "LT", 0.0),
            NbaOutcomeLeg("m_sp", "c_sp", "spreads", "tok_mia_p75", "tok_bos_m75", 0, "YES", "Heat +7.5", "GT", -7.5),
            NbaOutcomeLeg("m_sp", "c_sp", "spreads", "tok_bos_m75", "tok_mia_p75", 1, "NO", "Celtics -7.5", "LT", -7.5),
        ],
        total_legs=[
            NbaOutcomeLeg("m_tot", "c_tot", "totals", "tok_ov", "tok_un", 0, "YES", "Over 214.5", "OVER", 214.5),
            NbaOutcomeLeg("m_tot", "c_tot", "totals", "tok_un", "tok_ov", 1, "NO", "Under 214.5", "UNDER", 214.5),
        ],
    )
    matched = match_nba_live_game(spec, board)
    assert matched is not None
    g_st, sc_mia, sc_bos = matched
    assert sc_mia == 103 and sc_bos == 114

    # Premature UMA proposal while game is still "in" must be VETOED!
    ok_prem, rsn_prem = verify_uma_against_nba_live(
        {"question": "Heat vs. Celtics", "sportsMarketType": "moneyline", "outcomes": '["Heat", "Celtics"]', "gameStartTime": "2026-10-29T00:00:00Z"},
        1,
        board,
    )
    assert ok_prem is False and rsn_prem == "NBA_GAME_NOT_FINAL_YET"

    # Q4 35s left, Celtics up 114-103 (+11 margin, Total=217 >= 214.5 + 2.5) -> locks Over 214.5 AND ML Celtics!
    locks_q4 = evaluate_nba_endgame_locks(spec, g_st, sc_mia, sc_bos)
    locked_labels = {c["leg"].display_label: c for c in locks_q4}
    assert "Over 214.5" in locked_labels and locked_labels["Over 214.5"]["mode"] == "LIVE_TOTAL_OVER_LOCKED"
    assert "ML Celtics" in locked_labels and locked_labels["ML Celtics"]["p_lock"] >= 0.993
    assert "Celtics -7.5" not in locked_labels  # Only 3.5pt cushion on -7.5 spread -> must NOT lock!

    # CRITICAL Overtime-Extension Trap Veto: Tied 105-105 with 10s left in Q4!
    # Even though Heat +7.5 has a 7.5pt numerical cushion (> 5.5 floor at <=12s), game can go to OT where Celtics win by 9!
    g_tied = LiveNbaGameState("401", tip_ts, "in", False, 4, 10.0, "Celtics", "BOS", 105, "Heat", "MIA", 105)
    locks_tied = evaluate_nba_endgame_locks(spec, g_tied, 105, 105)
    assert all(c["leg"].display_label != "Heat +7.5" for c in locks_tied), "Must veto +7.5 spread when tied (Overtime trap)!"

    # Post-buzzer FINAL: locks all winning margin & total legs at p_lock=0.998
    g_fin = LiveNbaGameState("401", tip_ts, "post", True, 4, 0.0, "Celtics", "BOS", 114, "Heat", "MIA", 103)
    locks_fin = evaluate_nba_endgame_locks(spec, g_fin, 103, 114)
    fin_labels = {c["leg"].display_label for c in locks_fin}
    assert {"ML Celtics", "Celtics -7.5", "Over 214.5"} <= fin_labels


def test_focus_upgrades_locked_maker_depth_cap_and_tight_zf_boxes(tmp_path: Path, monkeypatch) -> None:
    """
    Verifies the 3 shadow focus upgrades:
      1. T100 ($15-$20) depth-capped taker unblocking + Empty-Ask Top-of-Book `post_only` Maker Bid
         with real `data-api.polymarket.com/trades` fill verification & safe `TP=HOLD_SETTLE`.
      2. 1c-tight `SP1_NBA` `ZF_INTRADAY_MAKER_BOX` Polish Middle join (`queue_front=False`, `<= $0.992`)
         + Dual-date ESPN NBA scoreboard rollover (`?dates=YYYYMMDD` across yesterday + today ET).
    """
    import asyncio
    import io
    import json
    import time
    import urllib.request
    import src.polymarket_research.alpha_124_shadow_daemon as a124
    import src.polymarket_research.uma_nba_endgame_engine as u_eng

    monkeypatch.setattr(a124, "STATE_FILE", tmp_path / "foc_st.json")
    monkeypatch.setattr(a124, "LEDGER_FILE", tmp_path / "foc_ldg.jsonl")
    monkeypatch.setattr(a124, "OPPS_FILE", tmp_path / "foc_opps.json")
    monkeypatch.setenv("PM_QUARANTINE_LOSING_SLEEVES", "0")

    # 1. Dual-date ESPN NBA scoreboard fetch (yesterday + today ET deduplicated by game_id)
    seen_urls: list[str] = []

    class _FakeResp(io.BytesIO):
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass

    def _fake_urlopen(req, timeout=4.5):
        u = req.full_url if hasattr(req, "full_url") else str(req)
        seen_urls.append(u)
        gid = "401_YEST" if len(seen_urls) == 1 else "401_TODAY"
        ev = {
            "events": [{
                "id": gid,
                "date": "2026-10-29T02:00Z",
                "status": {"period": 4, "clock": 18.0, "type": {"state": "in", "completed": False}},
                "competitions": [{"competitors": [
                    {"homeAway": "home", "score": "112", "team": {"shortDisplayName": "Lakers", "abbreviation": "LAL"}},
                    {"homeAway": "away", "score": "101", "team": {"shortDisplayName": "Suns", "abbreviation": "PHX"}},
                ]}],
            }]
        }
        return _FakeResp(json.dumps(ev).encode("utf-8"))

    monkeypatch.setattr(urllib.request, "urlopen", _fake_urlopen)
    games_dual = u_eng.fetch_espn_nba_scoreboard_sync(now_ts=1793250000.0)
    assert len(seen_urls) == 2 and all("?dates=" in u for u in seen_urls)
    assert {g.game_id for g in games_dual} == {"401_YEST", "401_TODAY"}

    async def _run_focus():
        d = a124.Alpha124ShadowDaemon(single_scan=True)
        now_f = time.time()

        # 2A. Depth-capped T100 taker fill on $18.43 L1 ask (`Wellington LOW 13°C`: 24 sh @ $0.768)
        bk_wellington = {
            "bids": [{"price": "0.60", "size": "50"}],
            "asks": [{"price": "0.768", "size": "24.0"}],
        }
        bk_milan_empty_ask = {"bids": [{"price": "0.87", "size": "120"}], "asks": []}
        bk_uma_empty_ask = {"bids": [{"price": "0.991", "size": "500"}], "asks": []}
        tape_state = {"uma_created_ts": now_f}

        async def _fake_fetch_tape(url: str, timeout: float = 3.0):
            if "token_id=tok_nzwn_y" in url:
                return bk_wellington
            if "token_id=tok_uma_w" in url:
                return bk_uma_empty_ask
            if "token_id=tok_uma_l" in url:
                return {"bids": [{"price": "0.001", "size": "100"}], "asks": []}
            if "token_id=tok_limc_y" in url:
                return bk_milan_empty_ask
            if "data-api.polymarket.com/trades?market=0xcond_uma" in url:
                c_ts = int(tape_state["uma_created_ts"])
                return [
                    # Historical print before created_ts + 2 must be ignored!
                    {"timestamp": c_ts - 5, "asset": "tok_uma_w", "price": 0.990, "size": 500, "transactionHash": "0xold"},
                    # Fresh seller hitting $0.992 bid (25 shares >= 5.0 min) -> fills Maker order with TP=None ("HOLD_SETTLE")!
                    {"timestamp": c_ts + 5, "asset": "tok_uma_w", "price": 0.992, "size": 25.0, "transactionHash": "0xfresh"},
                ]
            return []

        monkeypatch.setattr(d, "fetch_json", _fake_fetch_tape)
        ok_tkr = await d.open_shadow_position(
            sleeve="W1_LOW_TROUGH_LOCK",
            dedupe_key="W1LOW_NZWN_13C",
            asset_or_city="Wellington_NZWN",
            title="Wellington Lowest Temp [13°C]",
            side_label="YES",
            token_id="tok_nzwn_y",
            fee_rate=0.0,
            p_model=0.990,
            close_ts=now_f + 14400.0,
            extra={"condition_id": "0xcond_nzwn"},
            prefetched_book=bk_wellington,
        )
        assert ok_tkr is True
        pos_nz = next(p for p in d.open_positions.values() if p["dedupe_key"] == "W1LOW_NZWN_13C")
        assert pos_nz["tier_fills"]["T100"]["spent_usd"] == 15.0
        assert pos_nz["tier_fills"]["T1000"]["spent_usd"] == 18.43
        assert pos_nz["tier_fills"]["T1000"]["depth_capped"] is True

        # 2B. Empty-ask locked weather (`Milan LOW 5°C`, bid=$0.87, asks=[]) & UMA bond (`win_bid=$0.991`, asks=[])
        ok_mkr_w1 = await d.post_shadow_maker_entry(
            sleeve="W1_LOW_TROUGH_LOCK",
            dedupe_key="W1LOW_LIMC_5C",
            asset="Milan_LIMC",
            title="Milan Lowest Temp [5°C]",
            side_label="YES",
            token_id="tok_limc_y",
            p_model=0.990,
            close_ts=now_f + 21600.0,
            extra={"condition_id": "0xcond_limc", "opp_token_id": "tok_limc_n"},
            prefetched_book=bk_milan_empty_ask,
        )
        assert ok_mkr_w1 is True
        ord_w1 = next(v for v in d.pending_maker_orders.values() if v["dedupe_key"] == "W1LOW_LIMC_5C")
        assert ord_w1["resting_bid"] == 0.88 and ord_w1["queue_ahead_usd"] == 0.0

        ok_mkr_uma = await d.post_shadow_maker_entry(
            sleeve="BOND1_UMA_RESOLUTION_CARRY",
            dedupe_key="BOND1_NBA_FIN",
            asset="SPORTS",
            title="Celtics vs Heat [Celtics]",
            side_label="YES",
            token_id="tok_uma_w",
            p_model=1.0,
            close_ts=now_f + 3600.0,
            extra={"condition_id": "0xcond_uma", "opp_token_id": "tok_uma_l"},
            prefetched_book=bk_uma_empty_ask,
        )
        assert ok_mkr_uma is True
        ord_uma = next(v for v in d.pending_maker_orders.values() if v["dedupe_key"] == "BOND1_NBA_FIN")
        assert ord_uma["resting_bid"] == 0.992

        # Simulate real IOC trade print on `data-api.polymarket.com/trades` while `/book` asks stay empty!
        ord_uma["created_ts"] = now_f - 20.0
        ord_w1["created_ts"] = now_f - 20.0
        tape_state["uma_created_ts"] = ord_uma["created_ts"]

        await d.manage_pending_maker_orders()
        pos_uma = [p for p in d.open_positions.values() if p["dedupe_key"] == "BOND1_NBA_FIN"]
        assert len(pos_uma) == 1
        assert pos_uma[0]["maker_tp_px"] is None
        assert pos_uma[0]["extra"].get("filled_via_trade_tape") is True
        assert pos_uma[0]["tier_fills"]["T100"]["shares"] == round(20.0 / 0.992, 4)
        assert pos_uma[0]["tier_fills"]["T1000"]["shares"] == 25.0

        # 3. 1c-tight `SP1_NBA` Polish Middle (`0.43/0.44` + `0.54/0.55` -> `0.43 + 0.55 = 0.980 <= 0.992`, `queue_front=False`)
        la_sp1 = {"token_id": "sp1_a", "opp_token_id": "sp1_ao", "condition_id": "0xsp1", "side": "YES", "label": "Suns +4.5", "market_id": "msp1", "fee_rate": 0.0}
        lb_sp1 = {"token_id": "sp1_b", "opp_token_id": "sp1_bo", "condition_id": "0xsp2", "side": "YES", "label": "Lakers -2.5", "market_id": "msp2", "fee_rate": 0.0}
        bk_sp1_a = {"bids": [{"price": "0.43", "size": "120"}], "asks": [{"price": "0.44", "size": "100"}]}
        bk_sp1_b = {"bids": [{"price": "0.43", "size": "120"}], "asks": [{"price": "0.55", "size": "100"}]}
        bk_sp1_b["bids"] = [{"price": "0.54", "size": "120"}]
        ok_zf1 = d.post_zero_fee_maker_anchor_box(
            "SP1_NBA", "NBA", "ZFA_TIGHT_1C", la_sp1, lb_sp1, bk_sp1_a, bk_sp1_b, now_f + 5400.0, "Suns vs Lakers", now_f
        )
        assert ok_zf1 is True
        st_zf1 = d.pending_zero_fee_maker_anchors["ZFA_TIGHT_1C"]
        assert st_zf1["queue_front"] is False and st_zf1["pair_est"] == 0.98

    asyncio.run(_run_focus())


def test_sp3_sports_corridor_and_negrisk_convert_sleeves(monkeypatch, tmp_path):
    """Verifies SP3 multi-sport corridor boxes, NR_CONV 2-leg + closed-partition convertPositions, and S2 live quarantine pruning."""
    from src.polymarket_research.tradfi_sports_zero_fee_engine import (
        parse_multi_sport_corridor_event,
        detect_multi_sport_corridor_boxes,
        parse_negrisk_convert_event,
        detect_negrisk_no_pair_boxes,
        detect_negrisk_convert_positions_arbs,
    )
    from src.polymarket_research.alpha_124_shadow_daemon import Alpha124ShadowDaemon

    # 1. SP3: NBA 1H (0% fee) spread corridor + NBA FG skipped (handled by SP1) + NFL FG (0.03 fee) total corridor
    ev_sports = {
        "id": "ev_sp3_1",
        "slug": "nfl-kc-buf-2027-11-01",
        "title": "Chiefs vs. Bills",
        "endDate": "2027-11-02T01:00:00Z",
        "markets": [
            {
                "id": "901001", "conditionId": "0xc1", "sportsMarketType": "spreads", "line": -2.5,
                "question": "Spread: Chiefs (-2.5)", "outcomes": '["Chiefs", "Bills"]',
                "clobTokenIds": '["111111111111111111111", "111111111111111111112"]',
                "feeType": "sports_fees_nfl_cfb_oct26", "feesEnabled": True,
            },
            {
                "id": "901002", "conditionId": "0xc2", "sportsMarketType": "spreads", "line": -6.5,
                "question": "Spread: Chiefs (-6.5)", "outcomes": '["Chiefs", "Bills"]',
                "clobTokenIds": '["222222222222222222221", "222222222222222222222"]',
                "feeType": "sports_fees_nfl_cfb_oct26", "feesEnabled": True,
            },
            {
                "id": "901003", "conditionId": "0xc3", "sportsMarketType": "totals", "line": 44.5,
                "question": "Chiefs vs. Bills: O/U 44.5", "outcomes": '["Over", "Under"]',
                "clobTokenIds": '["333333333333333333331", "333333333333333333332"]',
                "feeType": "sports_fees_nfl_cfb_oct26", "feesEnabled": True,
            },
            {
                "id": "901004", "conditionId": "0xc4", "sportsMarketType": "totals", "line": 48.5,
                "question": "Chiefs vs. Bills: O/U 48.5", "outcomes": '["Over", "Under"]',
                "clobTokenIds": '["444444444444444444441", "444444444444444444442"]',
                "feeType": "sports_fees_nfl_cfb_oct26", "feesEnabled": True,
            },
            # Integer hook 46.0 MUST be ignored (push/tie risk)
            {
                "id": "901005", "conditionId": "0xc5", "sportsMarketType": "totals", "line": 46.0,
                "question": "Chiefs vs. Bills: O/U 46.0", "outcomes": '["Over", "Under"]',
                "clobTokenIds": '["555555555555555555551", "555555555555555555552"]',
                "feeType": "sports_fees_nfl_cfb_oct26", "feesEnabled": True,
            },
        ],
    }
    sp_spec = parse_multi_sport_corridor_event(ev_sports)
    assert sp_spec is not None and sp_spec.sport == "NFL"
    assert len(sp_spec.legs) == 8  # 4 half-integer markets * 2 sides; integer 46.0 ("901005") excluded!
    assert "901005" not in {lg.market_id for lg in sp_spec.legs}
    assert all(abs(lg.fee_rate - 0.03) < 1e-9 for lg in sp_spec.legs)

    best_asks_sp3 = {
        "111111111111111111111": 0.46,
        "222222222222222222222": 0.49,
        "333333333333333333331": 0.47,
        "444444444444444444442": 0.48,
    }
    cands_sp3 = detect_multi_sport_corridor_boxes(sp_spec, best_asks_sp3, max_box_cost_net=0.985)
    assert len(cands_sp3) == 2  # Chiefs -2.5 + Bills +6.5 AND Over 44.5 + Under 48.5
    assert all(0.95 < c["box_cost_net"] <= 0.985 for c in cands_sp3)

    # NBA 1H vs FG overlap test: skip_nba_fg_zero_fee=True skips FG 0%-fee legs while keeping 1H 0%-fee legs
    ev_nba = {
        "id": "ev_nba_1h", "slug": "nba-bos-mia-2027-11-01", "title": "Celtics vs. Heat",
        "endDate": "2027-11-02T01:00:00Z",
        "markets": [
            {
                "id": "902001", "conditionId": "0xn1", "sportsMarketType": "first_half_spreads", "line": -1.5,
                "question": "1H Spread: Celtics (-1.5)", "outcomes": '["Celtics", "Heat"]',
                "clobTokenIds": '["611111111111111111111", "611111111111111111112"]', "feesEnabled": False,
            },
            {
                "id": "902002", "conditionId": "0xn2", "sportsMarketType": "first_half_spreads", "line": -4.5,
                "question": "1H Spread: Celtics (-4.5)", "outcomes": '["Celtics", "Heat"]',
                "clobTokenIds": '["622222222222222222221", "622222222222222222222"]', "feesEnabled": False,
            },
            {
                "id": "902003", "conditionId": "0xn3", "sportsMarketType": "spreads", "line": -3.5,
                "question": "Spread: Celtics (-3.5)", "outcomes": '["Celtics", "Heat"]',
                "clobTokenIds": '["633333333333333333331", "633333333333333333332"]', "feesEnabled": False,
            },
            {
                "id": "902004", "conditionId": "0xn4", "sportsMarketType": "spreads", "line": -7.5,
                "question": "Spread: Celtics (-7.5)", "outcomes": '["Celtics", "Heat"]',
                "clobTokenIds": '["644444444444444444441", "644444444444444444442"]', "feesEnabled": False,
            },
        ],
    }
    nba_spec = parse_multi_sport_corridor_event(ev_nba, skip_nba_fg_zero_fee=True)
    nba_asks = {
        "611111111111111111111": 0.48,
        "622222222222222222222": 0.49,
        "633333333333333333331": 0.48,
        "644444444444444444442": 0.49,
    }
    nba_cands = detect_multi_sport_corridor_boxes(nba_spec, nba_asks, max_box_cost_net=0.988)
    assert len(nba_cands) == 1 and nba_cands[0]["scope"] == "1H:SPREAD"

    # 2. NR_CONV: Closed 3-outcome NegRisk partition vs Augmented NegRisk event
    nr_closed_ev = {
        "id": "ev_nr_closed", "slug": "fed-chair-vote-margin", "title": "Vote Margin Partition",
        "enableNegRisk": True, "negRiskAugmented": False,
        "negRiskMarketID": "0x" + "ab" * 32,
        "endDate": "2027-11-05T18:00:00Z",
        "markets": [
            {
                "id": "910001", "conditionId": "0xd1", "negRisk": True, "groupItemTitle": "Bucket A",
                "questionID": "0x" + "ab" * 31 + "00",
                "clobTokenIds": '["711111111111111111111", "711111111111111111112"]', "feesEnabled": False,
            },
            {
                "id": "910002", "conditionId": "0xd2", "negRisk": True, "groupItemTitle": "Bucket B",
                "questionID": "0x" + "ab" * 31 + "01",
                "clobTokenIds": '["722222222222222222221", "722222222222222222222"]', "feesEnabled": False,
            },
            {
                "id": "910003", "conditionId": "0xd3", "negRisk": True, "groupItemTitle": "Bucket C",
                "questionID": "0x" + "ab" * 31 + "02",
                "clobTokenIds": '["733333333333333333331", "733333333333333333332"]', "feesEnabled": False,
            },
        ],
    }
    sl_closed = parse_negrisk_convert_event(nr_closed_ev)
    assert sl_closed is not None and sl_closed.is_closed_convert_safe is True
    bks_nr = {
        "711111111111111111112": {"asks": [{"price": "0.46", "size": "100"}]},  # NO_0
        "722222222222222222222": {"asks": [{"price": "0.51", "size": "100"}]},  # NO_1 -> pair = 0.97!
        "733333333333333333331": {"bids": [{"price": "0.08", "size": "100"}]},  # YES_2 bid = 0.08 -> convert eff = 0.97 - 0.08 = 0.89!
        "733333333333333333332": {"asks": [{"price": "0.94", "size": "100"}]},
    }
    no_asks_nr = {
        "711111111111111111112": 0.46,
        "722222222222222222222": 0.51,
        "733333333333333333332": 0.94,
    }
    pairs_closed = detect_negrisk_no_pair_boxes(sl_closed, no_asks_nr, max_box_cost_net=0.990)
    assert len(pairs_closed) == 1 and abs(pairs_closed[0]["box_cost_net"] - 0.97) < 1e-6
    conv_closed = detect_negrisk_convert_positions_arbs(sl_closed, bks_nr, min_net_edge_per_share=0.012)
    assert len(conv_closed) >= 1 and conv_closed[0]["net_edge_per_share"] > 0.08

    # Augmented NegRisk: 2-leg NO pair is STILL 100% riskless, while convertPositions MUST be blocked!
    nr_aug_ev = dict(nr_closed_ev, id="ev_nr_aug", negRiskAugmented=True)
    sl_aug = parse_negrisk_convert_event(nr_aug_ev)
    assert sl_aug is not None and sl_aug.is_closed_convert_safe is False
    assert len(detect_negrisk_no_pair_boxes(sl_aug, no_asks_nr, max_box_cost_net=0.990)) == 1
    assert detect_negrisk_convert_positions_arbs(sl_aug, bks_nr, min_net_edge_per_share=0.012) == []

    # 3. Live Quarantine CPU Pruning + Lazy WS Book Materialization + End-to-End execute_negrisk_convert_positions_arb
    import asyncio
    import src.polymarket_research.alpha_124_shadow_daemon as a124_mod
    monkeypatch.setattr(a124_mod, "STATE_FILE", tmp_path / "a124_q.json")
    monkeypatch.setattr(a124_mod, "LEDGER_FILE", tmp_path / "a124_q_ledger.jsonl")
    monkeypatch.setenv("PM_QUARANTINE_LOSING_SLEEVES", "1")
    d_live = Alpha124ShadowDaemon(single_scan=False)
    d_live.twap_candles = {"dummy": 1}
    asyncio.run(d_live.scan_exact_twap_locks([]))
    assert d_live.twap_candles == {}
    # Lazy WS book materialization on 100Hz price_change deltas
    d_live._apply_ws_book_snapshot("tok_lazy", [{"price": "0.45", "size": "50"}], [{"price": "0.47", "size": "50"}], 1000.0)
    assert d_live._apply_ws_price_changes("tok_lazy", [{"price": "0.46", "size": "60", "side": "BUY"}], 1001.0) is True
    assert "tok_lazy" in d_live._ws_books._dirty  # not sorted yet!
    bk_lz = d_live._ws_books["tok_lazy"]
    assert bk_lz[0] == 1001.0 and bk_lz[1]["bids"][0]["price"] == "0.4600"
    # End-to-end execute_negrisk_convert_positions_arb
    async def _mock_fetch_batch(toks, timeout=3.0):
        return bks_nr
    d_live.fetch_books_batch = _mock_fetch_batch
    opps_conv = []
    assert asyncio.run(d_live.execute_negrisk_convert_positions_arb(sl_closed, conv_closed[0], bks_nr, opps_conv)) is True
    assert d_live.closed_positions[-1]["sleeve"] == "NR_CONV_NO_BASKET_ARB" and d_live.closed_positions[-1]["won"] is True


def test_riskless_frontier_v2_all_six_sleeves(monkeypatch, tmp_path) -> None:
    from src.polymarket_research.riskless_frontier_v2_engine import (
        MOOV2_ORACLE_ADDR,
        build_lp1_bop_2026_truth_legs,
        build_lp1_nba_exact_margin_bundle,
        detect_nr2_convert_no_subset_arbs,
        detect_soc1_regulation_boxes,
        detect_sp4_milestone_ladder_boxes,
        evaluate_api1_esports_bo3_opportunities,
        evaluate_sp4_ingame_clinch_locks,
        find_state_matrix_dominance_boxes,
        link_and_parse_soccer_regulation_trees,
        parse_espn_nba_boxscore_players,
        parse_esports_bo3_event,
        parse_nba_player_props_from_event,
        verify_bond2_moov2_final_hour_sync,
    )
    from src.polymarket_research.tradfi_sports_zero_fee_engine import (
        detect_negrisk_convert_positions_arbs,
        parse_negrisk_convert_event,
    )
    from src.polymarket_research.uma_nba_endgame_engine import LiveNbaGameState
    import src.polymarket_research.riskless_frontier_v2_engine as rfv2

    # 1. NR2_CONVERT_NO_SUBSET_ARB: 5-outcome closed partition with 2 liquid frontrunners (m=2),
    #    1 liquid mid-tier YES bid (L={2}), and 2 dead empty-bid tail brackets (U={3, 4}).
    nr5_ev = {
        "id": "ev_nr5", "slug": "closed-5way-slate", "title": "Closed 5-Way Slate",
        "enableNegRisk": True, "negRiskAugmented": False,
        "negRiskMarketID": "0x" + "cd" * 32,
        "endDate": "2026-11-10T18:00:00Z",
        "markets": [
            {
                "id": f"92000{i}", "conditionId": f"0xe{i}", "negRisk": True, "active": True,
                "groupItemTitle": f"Contender {i}", "questionID": "0x" + "cd" * 31 + f"0{i}",
                "clobTokenIds": f'["8{i}1111111111111111111", "8{i}2222222222222222222"]', "feesEnabled": False,
            }
            for i in range(5)
        ],
    }
    sp5 = parse_negrisk_convert_event(nr5_ev)
    assert sp5 is not None and sp5.is_closed_convert_safe is True
    # Verify placeholder child ("Party A") strictly blocks is_closed_convert_safe even if negRiskAugmented=False!
    nr_ph = {**nr5_ev, "markets": [*nr5_ev["markets"][:4], {**nr5_ev["markets"][4], "groupItemTitle": "Party A"}]}
    assert parse_negrisk_convert_event(nr_ph).is_closed_convert_safe is False

    bks_nr5 = {
        "802222222222222222222": {"asks": [{"price": "0.48", "size": "100"}]},  # NO_0
        "812222222222222222222": {"asks": [{"price": "0.56", "size": "100"}]},  # NO_1 -> sum(NO_0, NO_1) = 1.04
        "821111111111111111111": {"bids": [{"price": "0.08", "size": "100"}]},  # YES_2 bid = 0.08 -> 1.00 + 0.08 - 1.04 = +0.04/sh!
        "831111111111111111111": {"bids": []},                                   # Tail YES_3 empty bids -> retained free!
        "841111111111111111111": {"bids": []},                                   # Tail YES_4 empty bids -> retained free!
    }
    # Legacy m in {N-1, N-2} fails because tail YES bids are empty, whereas NR2 succeeds and retains 2 free tails!
    assert detect_negrisk_convert_positions_arbs(sp5, bks_nr5) == []
    nr2_hits = detect_nr2_convert_no_subset_arbs(sp5, bks_nr5, target_budget_usd=100.0)
    assert len(nr2_hits) == 1
    assert nr2_hits[0]["m_no_legs"] == 2 and nr2_hits[0]["retained_tail_count"] == 2
    assert abs(nr2_hits[0]["net_edge_per_share"] - 0.04) < 1e-4

    # 2. SP4_INGAME_MILESTONE_IRREVERSIBLE_LOCK: 3B ladder box + 3A live Secaucus +2 buffer vs Final +1 clinch
    nba_ev = {
        "id": "ev_nba_sp4", "slug": "nba-sas-uta-2026-10-30", "title": "Spurs vs. Jazz",
        "startTime": "2026-10-30T23:00:00Z",
        "markets": [
            {
                "id": "p1", "conditionId": "0xc1", "sportsMarketType": "points", "line": 23.5, "feeType": "zero_fees",
                "groupItemTitle": "Victor Wembanyama: Points O/U 23.5", "outcomes": '["Yes", "No"]',
                "clobTokenIds": '["90011", "90012"]',
            },
            {
                "id": "p2", "conditionId": "0xc2", "sportsMarketType": "points", "line": 27.5, "feeType": "zero_fees",
                "groupItemTitle": "Victor Wembanyama: Points O/U 27.5", "outcomes": '["Yes", "No"]',
                "clobTokenIds": '["90021", "90022"]',
            },
        ],
    }
    sl_sp4 = parse_nba_player_props_from_event(nba_ev)
    assert sl_sp4 is not None
    b_3b = detect_sp4_milestone_ladder_boxes(sl_sp4, {"90011": 0.61, "90022": 0.37}, max_box_cost_net=0.992)
    assert len(b_3b) == 1 and abs(b_3b[0]["box_cost_net"] - 0.98) < 1e-6

    espn_mock = {
        "boxscore": {
            "players": [{
                "statistics": [{
                    "keys": ["minutes", "points", "rebounds", "assists", "threePointFieldGoalsMade-threePointFieldGoalsAttempted"],
                    "athletes": [
                        {"athlete": {"displayName": "Victor Wembanyama"}, "didNotPlay": False, "stats": ["28", "24", "9", "4", "3-7"]},
                        {"athlete": {"displayName": "DNP Bench"}, "didNotPlay": True, "stats": ["0", "30", "0", "0", "0-0"]},
                    ],
                }]
            }]
        }
    }
    p_stats = parse_espn_nba_boxscore_players(espn_mock)
    assert "dnp bench" not in p_stats and p_stats["victor wembanyama"]["points"] == 24
    # At 24 pts vs 23.5 line: blocked while live ("in") due to +2 Secaucus 3PT->2PT buffer, clinched once Final ("post")!
    g_in = LiveNbaGameState("g1", 1000.0, "in", False, 3, 120.0, "Jazz", "UTA", 80, "Spurs", "SAS", 84)
    g_post = LiveNbaGameState("g1", 1000.0, "post", True, 4, 0.0, "Jazz", "UTA", 102, "Spurs", "SAS", 108)
    assert evaluate_sp4_ingame_clinch_locks(sl_sp4, g_in, p_stats) == []
    assert len(evaluate_sp4_ingame_clinch_locks(sl_sp4, g_post, p_stats)) == 1
    p_stats["victor wembanyama"]["points"] = 25
    assert len(evaluate_sp4_ingame_clinch_locks(sl_sp4, g_in, p_stats)) == 1

    # 3. BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY: Whitelist + MOOv2 + Final-Hour decay verification
    monkeypatch.setattr(
        rfv2, "verify_uma_onchain_proposal_sync",
        lambda m, **kw: {
            "verified": True, "adapter": "0x65070be91477460d8a7aeeb94ef92fe056c2f2a7",
            "oo_address": MOOV2_ORACLE_ADDR, "proposer": "0x" + "11" * 20,
            "proposal_age_sec": 4200.0, "rem_challenge_sec": 1800.0,
            "win_index": 0, "win_label": "YES", "win_outcome_name": "Yes",
            "win_token": "t_w", "lose_token": "t_l", "expiration_ts": 5000.0,
            "fee_rate": 0.0, "fee_exponent": 1.0, "domain": "SPORTS_POINTS", "oo_state": 2,
        },
    )
    monkeypatch.setattr(rfv2, "verify_proposer_whitelisted_sync", lambda addr, **kw: addr.endswith("1111"))
    assert verify_bond2_moov2_final_hour_sync({"id": "m_b2"})["verified"] is True
    monkeypatch.setattr(rfv2, "verify_proposer_whitelisted_sync", lambda addr, **kw: False)
    assert verify_bond2_moov2_final_hour_sync({"id": "m_b2"})["reason"] == "PROPOSER_NOT_WHITELISTED"

    # 4. SOC1_THREE_WAY_REGULATION_SYNTHETIC_BOX: Fee-exact (sports_fees_v3 = 0.05) 3-way + Over 0.5 & advance veto
    soc_3w = {
        "id": "s3", "slug": "epl-ars-che-2026-11-01", "title": "Arsenal vs. Chelsea", "gameId": "99001",
        "negRisk": True, "negRiskAugmented": False, "negRiskMarketID": "0x" + "ef" * 32,
        "startTime": "2026-11-01T16:30:00Z",
        "markets": [
            {"id": "s_h", "conditionId": "0x1", "sportsMarketType": "moneyline", "feeType": "sports_fees_v3", "groupItemTitle": "Arsenal", "question": "Will Arsenal win?", "outcomes": '["Yes","No"]', "clobTokenIds": '["sh1","sh2"]', "questionID": "0x" + "ef"*31 + "00"},
            {"id": "s_d", "conditionId": "0x2", "sportsMarketType": "moneyline", "feeType": "sports_fees_v3", "groupItemTitle": "Draw", "question": "Will Arsenal vs Chelsea end in a draw?", "outcomes": '["Yes","No"]', "clobTokenIds": '["sd1","sd2"]', "questionID": "0x" + "ef"*31 + "01"},
            {"id": "s_a", "conditionId": "0x3", "sportsMarketType": "moneyline", "feeType": "sports_fees_v3", "groupItemTitle": "Chelsea", "question": "Will Chelsea win?", "outcomes": '["Yes","No"]', "clobTokenIds": '["sa1","sa2"]', "questionID": "0x" + "ef"*31 + "02"},
        ],
    }
    soc_mm = {
        "id": "s_mm", "slug": "epl-ars-che-2026-11-01-more-markets", "gameId": "99001", "negRisk": False,
        "markets": [
            {"id": "s_o05", "conditionId": "0x4", "sportsMarketType": "totals", "line": 0.5, "feeType": "sports_fees_v3", "groupItemTitle": "O/U 0.5", "question": "O/U 0.5", "outcomes": '["Over","Under"]', "clobTokenIds": '["so1","so2"]'},
        ],
    }
    trees = link_and_parse_soccer_regulation_trees([soc_3w, soc_mm])
    assert "99001" in trees and trees["99001"].over05_leg is not None
    # Gross 0.22 + 0.76 = 0.980, AFTER 5% sports_fees_v3 -> 0.22*(1+0.05*0.78) + 0.76*(1+0.05*0.24) = 0.22858 + 0.76912 = 0.9977 (> 0.988, MUST REJECT!)
    assert detect_soc1_regulation_boxes(trees["99001"], {}, {"sd1": 0.22, "so1": 0.76}, max_2leg_cost_net=0.988)["two_leg_boxes"] == []
    # Gross 0.20 + 0.75 = 0.950 -> net 0.208 + 0.759375 = 0.9674 (<= 0.988, MUST PASS!)
    assert len(detect_soc1_regulation_boxes(trees["99001"], {}, {"sd1": 0.20, "so1": 0.75}, max_2leg_cost_net=0.988)["two_leg_boxes"]) == 1

    # 5. LP1_CROSS_MARKET_PARTITION_IMPLICATION_BOX: 9-State BOP (incl. Other) & 11-State NBA Exact-Margin (incl. Canceled 50-50)
    bop_legs = build_lp1_bop_2026_truth_legs({
        "balance-of-power-2026-midterms": {
            "markets": [
                {"id": "b1", "conditionId": "0xb1", "question": "2026 Balance of Power: D Senate, D House", "feeType": "zero_fees", "endDate": "2026-11-04T00:00:00Z", "clobTokenIds": '["by1","bn1"]'},
                {"id": "b5", "conditionId": "0xb5", "question": "2026 Balance of Power: Other", "feeType": "zero_fees", "endDate": "2026-11-04T00:00:00Z", "clobTokenIds": '["by5","bn5"]'},
            ]
        },
        "which-party-will-win-the-senate-in-2026": {
            "markets": [
                {"id": "s1", "conditionId": "0xs1", "groupItemTitle": "Democratic Party", "feeType": "zero_fees", "endDate": "2026-11-04T00:00:00Z", "clobTokenIds": '["sy1","sn1"]'},
            ]
        },
    })
    lp_hits = find_state_matrix_dominance_boxes(bop_legs, {"bn1": 0.30, "sy1": 0.67}, max_2leg_cost_net=0.993)
    assert len(lp_hits) == 1 and lp_hits[0]["min_payout"] == 1.0 and lp_hits[0]["jackpot_states"] == 2

    nba_p = {
        "id": "np1", "slug": "nba-bos-nyk-2026-10-30", "title": "Celtics vs. Knicks", "startTime": "2026-10-30T23:30:00Z",
        "markets": [{"id": "ml1", "conditionId": "0xm1", "sportsMarketType": "moneyline", "feeType": "zero_fees", "outcomes": '["Celtics","Knicks"]', "clobTokenIds": '["mla","mlb"]'}],
    }
    em_bands = [("Celtics", "1-5"), ("Celtics", "6-10"), ("Celtics", "11-15"), ("Celtics", "16-20"), ("Celtics", "21+"),
                ("Knicks", "1-5"), ("Knicks", "6-10"), ("Knicks", "11-15"), ("Knicks", "16-20"), ("Knicks", "21+")]
    nba_em = {
        "id": "ne1", "slug": "nba-bos-nyk-2026-10-30-exact-margin", "negRisk": True, "negRiskAugmented": False,
        "negRiskMarketID": "0x" + "aa" * 32,
        "markets": [
            {"id": f"em{k}", "conditionId": f"0xem{k}", "feeType": "zero_fees", "groupItemTitle": f"Exact Margin: {tm} by {bd}", "clobTokenIds": f'["emy{k}","emn{k}"]', "questionID": "0x" + "aa"*31 + f"{k:02x}"}
            for k, (tm, bd) in enumerate(em_bands)
        ] + [{"id": "em10", "conditionId": "0xem10", "feeType": "zero_fees", "groupItemTitle": "Other", "clobTokenIds": '["emy10","emn10"]', "questionID": "0x" + "aa"*31 + "0a"}],
    }
    em_bundle = build_lp1_nba_exact_margin_bundle(nba_p, nba_em)
    assert em_bundle is not None and len(em_bundle["legs"]) == 24
    # ML[Celtics] + EM_N[Celtics by 6-10] -> $1.00 on Celtics 6-10 & Knicks wins, $2.00 on other Celtics wins, $1.50 if Canceled!
    em_hits = find_state_matrix_dominance_boxes(em_bundle["legs"], {"mla": 0.58, "emn1": 0.40}, max_2leg_cost_net=0.993)
    assert len(em_hits) == 1 and em_hits[0]["min_payout"] == 1.0 and em_hits[0]["max_payout"] == 2.0

    # 6. API1_ESPORTS_BO3_MAP1_HANDICAP_LOCK: BO5 veto + Map 1 Underdog +1.5 lock + BO3 2-1 Polish Middle
    esp_bo3 = {
        "id": "esp1", "slug": "cs2-navi-faze-2026-10-30", "title": "Counter-Strike: NAVI vs FaZe (BO3)",
        "startTime": "2026-10-30T20:00:00Z",
        "markets": [
            {"id": "eml", "conditionId": "0x1", "sportsMarketType": "moneyline", "feeType": "sports_fees_v2", "outcomes": '["NAVI","FaZe"]', "clobTokenIds": '["mla_e","mlb_e"]'},
            {"id": "ehc", "conditionId": "0x2", "sportsMarketType": "map_handicap", "line": -1.5, "feeType": "sports_fees_v2", "groupItemTitle": "Map Handicap: NAVI (-1.5) vs FaZe (+1.5)", "description": 'This market will resolve to "NAVI" if NAVI wins 2 or more maps than FaZe', "outcomes": '["NAVI","FaZe"]', "clobTokenIds": '["hcm_e","hcp_e"]'},
            {"id": "em1", "conditionId": "0x3", "sportsMarketType": "child_moneyline", "feeType": "sports_fees_v2", "groupItemTitle": "Map 1 Winner", "outcomes": '["NAVI","FaZe"]', "clobTokenIds": '["m1a_e","m1b_e"]', "outcomePrices": '["0", "1"]', "closed": True},
        ],
    }
    sp_bo3 = parse_esports_bo3_event(esp_bo3)
    assert sp_bo3 is not None and sp_bo3.hc_fav_is_a is True and sp_bo3.map1_resolved_winner == "B"
    # Verify BO5 (with Map 4) is strictly rejected!
    esp_bo5 = {**esp_bo3, "title": "NAVI vs FaZe (BO5)", "markets": [*esp_bo3["markets"], {"id": "em4", "sportsMarketType": "child_moneyline", "groupItemTitle": "Map 4 Winner"}]}
    assert parse_esports_bo3_event(esp_bo5) is None
    res_api1 = evaluate_api1_esports_bo3_opportunities(sp_bo3, {}, {"mla_e": 0.55, "hcp_e": 0.41}, max_middle_cost_net=0.988)
    assert len(res_api1["single_leg_locks"]) == 1 and res_api1["single_leg_locks"][0]["token_id"] == "hcp_e"
    assert len(res_api1["two_leg_boxes"]) == 1 and res_api1["two_leg_boxes"][0]["post_m1_forfeit_immune"] is True

    # 7. Verify Live Harvester IPC Candidate Bridge (`d1_live_box_candidates.jsonl`) for Zero-Fee SP4 & LP1
    import asyncio
    import json
    import time as _time_m
    import src.polymarket_research.alpha_124_shadow_daemon as a124_mod
    cand_out = tmp_path / "d1_cands.jsonl"
    monkeypatch.setattr(a124_mod, "STATE_FILE", tmp_path / "a124_fv2.json")
    monkeypatch.setattr(a124_mod, "LEDGER_FILE", tmp_path / "a124_fv2_ledger.jsonl")
    monkeypatch.setattr(a124_mod, "MARKET_TELEMETRY_FILE", tmp_path / "a124_fv2_telem.jsonl")
    monkeypatch.setattr(a124_mod, "D1_LIVE_CANDIDATES_FILE", cand_out)
    d_fv2 = a124_mod.Alpha124ShadowDaemon(single_scan=True)
    now_t = _time_m.time()
    sl_sp4.settle_est_ts = now_t + 7200.0
    for lg_x in em_bundle["legs"]:
        lg_x["end_ts"] = now_t + 7200.0
    em_bundle["end_ts"] = now_t + 7200.0
    d_fv2.nba_prop_slates = {sl_sp4.event_id: sl_sp4}
    d_fv2.lp1_nba_em_bundles = {em_bundle["event_id"]: em_bundle}

    mock_books = {
        "90011": {"bids": [{"price": "0.60", "size": "150"}], "asks": [{"price": "0.62", "size": "150"}]},
        "90012": {"bids": [{"price": "0.36", "size": "150"}], "asks": [{"price": "0.38", "size": "150"}]},
        "90021": {"bids": [{"price": "0.62", "size": "150"}], "asks": [{"price": "0.65", "size": "150"}]},
        "90022": {"bids": [{"price": "0.33", "size": "150"}], "asks": [{"price": "0.35", "size": "150"}]},
        "mla": {"bids": [{"price": "0.56", "size": "200"}], "asks": [{"price": "0.58", "size": "200"}]},
        "mlb": {"bids": [{"price": "0.40", "size": "200"}], "asks": [{"price": "0.42", "size": "200"}]},
        "emy1": {"bids": [{"price": "0.58", "size": "200"}], "asks": [{"price": "0.60", "size": "200"}]},
        "emn1": {"bids": [{"price": "0.38", "size": "200"}], "asks": [{"price": "0.40", "size": "200"}]},
    }
    async def _mock_fb_fv2(toks, timeout=3.5):
        return {t: mock_books[t] for t in toks if t in mock_books}
    d_fv2.fetch_books_batch = _mock_fb_fv2
    opps_fv2 = []
    asyncio.run(d_fv2._scan_frontier_v2_sleeves(opps_fv2, now_t))
    emitted_lines = [json.loads(x) for x in cand_out.read_text(encoding="utf-8").splitlines() if x.strip()]
    emitted_sleeves = {c["sleeve_source"] for c in emitted_lines}
    assert "SP4_INGAME_MILESTONE_IRREVERSIBLE_LOCK" in emitted_sleeves
    assert "LP1_CROSS_MARKET_PARTITION_IMPLICATION_BOX" in emitted_sleeves


if __name__ == "__main__":
    test_polymarket_weather_rounding_spec_examples()
    test_metar_parser_speci_and_t_remark()
    test_bucket_bounds_parser()
    test_barrier_and_svi_monotonicity()
    test_exact_twap_lock_engine_math_and_whipsaw_guard()
    print("ALL ALPHA-124 ORACLE & PRICING UNIT TESTS PASSED!")

# ==============================================================================
# STDLIB UNITTEST WRAPPER
# ==============================================================================
import unittest
import sys
from tests.unittest_fixture_bridge import wrap_module_tests
wrap_module_tests(sys.modules[__name__])

