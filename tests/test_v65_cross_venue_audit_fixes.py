from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

import asyncio
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from src.ontario_viability.on_event_and_sports_engine import (
    OntarioEventAndSportsEngine,
    OntarioTelemetryStore,
)
from src.polymarket_research.cross_venue_connectors import (
    ForecastExIBKRConnector,
    KalshiPublicConnector,
    LimitlessConnector,
    PredictFunConnector,
    ResilientReadOnlyTransport,
    STXOntarioConnector,
    SXBetOBv3Connector,
    evaluate_extended_venues_authorization,
    is_cross_venue_live_execution_enabled,
)
from src.polymarket_research.cross_venue_l2_and_baskets import (
    LegSpec,
    Level2ExecutionSimulator,
    MultiVenueArbitrageAnalyzer,
)
from src.polymarket_research.cross_venue_riskless_shadow import (
    CrossVenueRuleVerifier,
    NormalizedBinaryMarket,
    OrderLevel,
    compute_venue_taker_fee_usd,
    parse_limitless_market,
    parse_polymarket_gamma_market,
)
from src.polymarket_research.cross_venue_telemetry_and_watchdog import ShadowTelemetryStore
from src.polymarket_research.tradfi_sports_zero_fee_engine import _extract_market_fee_rate


class TestV65CrossVenueAuditFixes(unittest.TestCase):
    """Comprehensive QA regression suite for all cross-venue & non-Polymarket audit fixes."""

    def test_01_kalshi_fee_cancel_rule_and_orderbook_fp(self) -> None:
        raw_mkt = {
            "ticker": "KXFED-26DEC-T4.25",
            "title": "Fed Funds above 4.25%?",
            "category": "Economics",
            "status": "open",
        }
        book_fp = {
            "orderbook_fp": {
                "yes_dollars": [["0.40", "50"]],
                "no_dollars": [["0.55", "40"]],
            }
        }
        mkt = KalshiPublicConnector.parse_public_market(raw_mkt, book_fp)
        self.assertIsNotNone(mkt)
        assert mkt is not None
        self.assertEqual(mkt.venue, "kalshi")
        self.assertEqual(mkt.fee_rate_bps, 700.0)
        self.assertEqual(mkt.cancel_rule, "VOID")
        self.assertEqual(mkt.oracle_family, "kalshi_official_rules")
        # Parabolic taker fee at p=0.45: ceil(0.07 * 0.45 * 0.55 * 100) / 100 = ceil(1.7325)/100 = 0.02 per contract
        self.assertAlmostEqual(compute_venue_taker_fee_usd(mkt, 10.0, 0.45, is_maker=False), 0.20, places=6)
        self.assertEqual(compute_venue_taker_fee_usd(mkt, 10.0, 0.45, is_maker=True), 0.0)

    def test_02_polymarket_and_tradfi_fee_calibration_crypto_15m_and_taker_base_fee_stub(self) -> None:
        # 1. crypto_15_min quadratic schedule (0.25, exp=2.0) even without feeSchedule dict
        r_15m, e_15m = _extract_market_fee_rate({"feesEnabled": True, "feeType": "crypto_15_min", "takerBaseFee": 1000})
        self.assertAlmostEqual(r_15m, 0.25, places=6)
        self.assertAlmostEqual(e_15m, 2.0, places=6)

        # 2. sports_fees_nfl_cfb_oct26 (0.03, exp=1.0) must NOT be overridden by legacy takerBaseFee=1000
        r_nfl, e_nfl = _extract_market_fee_rate(
            {"feesEnabled": True, "feeType": "sports_fees_nfl_cfb_oct26", "takerBaseFee": 1000}
        )
        self.assertAlmostEqual(r_nfl, 0.03, places=6)
        self.assertAlmostEqual(e_nfl, 1.0, places=6)

        # 3. parse_polymarket_gamma_market parity on zero_fees & crypto_15_min with takerBaseFee=1000 stub
        pm_zero = parse_polymarket_gamma_market(
            {
                "id": "pm_z",
                "slug": "zero-test",
                "question": "Zero fee test?",
                "clobTokenIds": ["t1", "t2"],
                "outcomes": ["Yes", "No"],
                "feesEnabled": False,
                "feeType": "zero_fees",
                "takerBaseFee": 1000,
            }
        )
        assert pm_zero is not None
        self.assertEqual(pm_zero.fee_rate_bps, 0.0)
        self.assertFalse(pm_zero.fee_enabled)

        pm_15m = parse_polymarket_gamma_market(
            {
                "id": "pm_15m",
                "slug": "btc-updown-15m-1800000000",
                "question": "Bitcoin Up or Down 15m",
                "clobTokenIds": ["t3", "t4"],
                "outcomes": ["Up", "Down"],
                "feesEnabled": True,
                "feeType": "crypto_15_min",
                "takerBaseFee": 1000,
                "fallbackResolutionType": "equal_split",
            }
        )
        assert pm_15m is not None
        self.assertEqual(pm_15m.fee_rate_bps, 2500.0)
        self.assertEqual(pm_15m.fee_exponent, 2.0)
        self.assertEqual(pm_15m.fallback_resolution_type, "equal_split")
        # At p=0.50: fee = 100 * 0.25 * (0.5 * 0.5)^2 = 100 * 0.25 * 0.0625 = $1.5625
        self.assertAlmostEqual(compute_venue_taker_fee_usd(pm_15m, 100.0, 0.50, is_maker=False), 1.5625, places=6)

    def test_03_double_zero_fallback_resolution_and_1h_vs_fg_vetoes(self) -> None:
        rv = CrossVenueRuleVerifier()
        an = MultiVenueArbitrageAnalyzer()

        # (A) fallbackResolutionType mismatch blocked by verify_pair and pair_all_venues
        m_eq = NormalizedBinaryMarket(
            venue="polymarket",
            market_id="p1",
            slug="m-1",
            title="Event M",
            category="macro",
            rules_hash="rh1",
            end_ts=1_800_000_000,
            fallback_resolution_type="equal_split",
            yes_asks=[OrderLevel(0.45, 100.0)],
            no_asks=[OrderLevel(0.55, 100.0)],
        )
        m_none = NormalizedBinaryMarket(
            venue="limitless",
            market_id="l1",
            slug="m-1",
            title="Event M",
            category="macro",
            rules_hash="rh1",
            end_ts=1_800_000_000,
            fallback_resolution_type="none",
            yes_asks=[OrderLevel(0.48, 100.0)],
            no_asks=[OrderLevel(0.49, 100.0)],
        )
        self.assertEqual(an.pair_all_venues([m_eq, m_none]), [])
        res_fb = rv.verify_pair(m_eq, m_none, side_a="YES", side_b="NO", price_a=0.45, price_b=0.49)
        self.assertFalse(res_fb.passed)
        self.assertTrue(any(f.startswith("GATE1_FALLBACK_RESOLUTION_TYPE_MISMATCH") for f in res_fb.gate_failures))

        # (B) 1H => FG sports period mismatch vetoed even if horizon was marked uniformly
        sp_1h = NormalizedBinaryMarket(
            venue="polymarket",
            market_id="sp_1h",
            slug="nba-bos-nyk-2026-11-20-1h-spread",
            title="Celtics vs. Knicks: 1st Half Spread",
            category="sports",
            sport="nba",
            asset="NBA_BOS_NYK@2026-11-20",
            horizon="spread_or_period",
            end_ts=1_800_000_000,
            yes_label="Celtics",
            no_label="Knicks",
        )
        sp_fg = NormalizedBinaryMarket(
            venue="sx_bet",
            market_id="sp_fg",
            slug="nba-bos-nyk-2026-11-20-spread",
            title="Celtics vs. Knicks Spread (-3.5)",
            category="sports",
            sport="nba",
            asset="NBA_BOS_NYK@2026-11-20",
            horizon="spread_or_period",
            end_ts=1_800_000_000,
            yes_label="Celtics",
            no_label="Knicks",
            cancel_rule="VOID",
        )
        self.assertEqual(an.pair_all_venues([sp_1h, sp_fg]), [])
        res_per = rv.verify_pair(sp_1h, sp_fg, side_a="YES", side_b="NO", price_a=0.45, price_b=0.45)
        self.assertFalse(res_per.passed)
        self.assertIn("GATE1_SPORTS_PERIOD_MISMATCH(1H!=FG)", res_per.gate_failures)

        # (C) Limitless parse_limitless_market propagates fallbackResolutionType
        lm = parse_limitless_market(
            {
                "slug": "lim-fb-test",
                "title": "Fallback Test",
                "fallbackResolutionType": "equal_split",
            }
        )
        assert lm is not None
        self.assertEqual(lm.fallback_resolution_type, "equal_split")

    def test_04_multi_leg_partition_fallback_cancel_and_k_caps(self) -> None:
        an = MultiVenueArbitrageAnalyzer()
        # Cross-venue partition mixing RESOLVE_NO and 50_50 must be rejected
        legs_bad = [
            NormalizedBinaryMarket(
                venue="limitless",
                market_id="k1",
                slug="k1",
                title="A",
                category="macro",
                oracle_family="official",
                end_ts=1_800_000_000,
                partition_group_id="grp_bad",
                partition_label="A",
                partition_expected_legs=2,
                cancel_rule="RESOLVE_NO",
                yes_asks=[OrderLevel(0.40, 200.0)],
            ),
            NormalizedBinaryMarket(
                venue="polymarket",
                market_id="k2",
                slug="k2",
                title="B",
                category="macro",
                oracle_family="official",
                end_ts=1_800_000_000,
                partition_group_id="grp_bad",
                partition_label="B",
                partition_expected_legs=2,
                cancel_rule="50_50",
                yes_asks=[OrderLevel(0.45, 200.0)],
            ),
        ]
        ev_bad, rej_bad = an.scan_multi_leg_complete_baskets(legs_bad)
        self.assertEqual(ev_bad, [])
        self.assertEqual(rej_bad[0]["reason"], "PARTITION_ASYMMETRIC_CANCEL_RULE_MISMATCH")

        # Mixed fallback_resolution_type in partition rejected
        legs_fb = [
            NormalizedBinaryMarket(
                venue="polymarket",
                market_id="f1",
                slug="f1",
                title="A",
                category="macro",
                oracle_family="official",
                end_ts=1_800_000_000,
                partition_group_id="grp_fb",
                partition_label="A",
                partition_expected_legs=2,
                fallback_resolution_type="equal_split",
                yes_asks=[OrderLevel(0.40, 200.0)],
            ),
            NormalizedBinaryMarket(
                venue="polymarket",
                market_id="f2",
                slug="f2",
                title="B",
                category="macro",
                oracle_family="official",
                end_ts=1_800_000_000,
                partition_group_id="grp_fb",
                partition_label="B",
                partition_expected_legs=2,
                fallback_resolution_type="none",
                yes_asks=[OrderLevel(0.45, 200.0)],
            ),
        ]
        ev_fb, rej_fb = an.scan_multi_leg_complete_baskets(legs_fb)
        self.assertEqual(ev_fb, [])
        self.assertEqual(rej_fb[0]["reason"], "PARTITION_FALLBACK_RESOLUTION_TYPE_MISMATCH")

        # k=8 non-NegRisk cross-venue partition must stay capped at k<=6
        legs_k8 = [
            NormalizedBinaryMarket(
                venue="polymarket" if i % 2 == 0 else "predict_fun",
                market_id=f"m{i}",
                slug=f"m{i}",
                title=f"O{i}",
                category="macro",
                oracle_family="official",
                end_ts=1_800_000_000,
                partition_group_id="grp_k8",
                partition_label=f"O{i}",
                partition_expected_legs=8,
                neg_risk=False,
                yes_asks=[OrderLevel(0.10, 200.0)],
            )
            for i in range(8)
        ]
        ev_k8, rej_k8 = an.scan_multi_leg_complete_baskets(legs_k8)
        self.assertEqual(ev_k8, [])
        self.assertEqual(rej_k8[0]["reason"], "UNSUPPORTED_LEG_COUNT(8)")

    def test_05_stx_cad_fx_tier3_post_delay_consistency(self) -> None:
        now_ms = 1_800_000_000_000
        pm = NormalizedBinaryMarket(
            venue="polymarket",
            market_id="pm_nhl",
            slug="nhl-tor-mtl",
            title="Maple Leafs vs Canadiens",
            category="sports",
            sport="nhl",
            collateral_asset="USDC",
            quote_ts_ms=now_ms,
            end_ts=1_800_007_200,
            yes_asks=[OrderLevel(0.45, 500.0)],
            yes_bids=[OrderLevel(0.43, 500.0)],
            no_asks=[OrderLevel(0.57, 500.0)],
            no_bids=[OrderLevel(0.55, 500.0)],
        )
        stx = NormalizedBinaryMarket(
            venue="stx_ontario",
            market_id="stx_nhl",
            slug="stx-tor-mtl",
            title="Maple Leafs vs Canadiens",
            category="sports",
            sport="nhl",
            collateral_asset="CAD",
            fee_rate_bps=1000.0,
            quote_ts_ms=now_ms,
            end_ts=1_800_007_200,
            yes_asks=[OrderLevel(0.44, 500.0)],
            yes_bids=[OrderLevel(0.42, 500.0)],
            no_asks=[OrderLevel(0.50, 500.0)],  # 0.50 CAD * 0.725 = $0.3625 USD + STX taker fee
            no_bids=[OrderLevel(0.48, 500.0)],
        )
        sim = Level2ExecutionSimulator()
        ev = sim.evaluate_basket(
            basket_id="FX_CAD_T3",
            basket_type="CROSS_VENUE_2LEG",
            legs=[LegSpec(market=pm, side="YES"), LegSpec(market=stx, side="NO")],
            target_notional_usd=100.0,
            post_delay_legs=[pm, stx],
            now_ms=now_ms,
        )
        self.assertTrue(ev.simulated_executable.executable)
        self.assertTrue(ev.observed.survived_post_delay)
        assert ev.observed.observed_net_pnl_usd is not None
        # Tier-3 CAD conversion must account for 0.725 CAD->USD ask & 0.710 floor payout (aligning tightly with Tier-2)
        self.assertGreater(ev.observed.observed_net_pnl_usd, 0.0)
        self.assertAlmostEqual(
            ev.observed.observed_net_pnl_usd,
            ev.simulated_executable.net_executable_edge_usd,
            delta=2.0,
        )

    def test_06_connector_cache_clearing_forecastex_derive_and_ops_gates(self) -> None:
        # 1. Cache clearing across PredictFun, STXOntario, SXBet
        pf = PredictFunConnector(env={})
        pf._rest_seeded_at_ms["m1"] = 12345
        pf._category_count_cache["cat1"] = (1.0, 5)
        pf.clear_short_lived_book_cache()
        self.assertEqual(pf._rest_seeded_at_ms, {})
        self.assertEqual(pf._category_count_cache, {})

        stx_c = STXOntarioConnector(env={})
        self.assertIsNone(stx_c.clear_short_lived_book_cache())

        sx_c = SXBetOBv3Connector(env={})
        sx_c._league_lines_cache = (1.0, [])
        sx_c.clear_short_lived_book_cache()
        self.assertIsNone(sx_c._league_lines_cache)

        # 2. ForecastEx public CFTC CSV parser invariants
        mkts_fx, disc_fx, exp_fx = ForecastExIBKRConnector.parse_public_portal_csvs(
            summary_csv="product_id,product_name,product_category\nCPI,US CPI YoY,Economic Indicators\n",
            prices_csv=(
                "event_contract,subtype,expiration_date,open_interest,end_price\n"
                "CPI_20261215_2.8,YES,2026-12-15T14:30:00Z,100,0.45\n"
                "CPI_20261215_2.8,NO,2026-12-15T14:30:00Z,100,0.52\n"
            ),
            now_s=1_780_000_000,
        )
        self.assertEqual(disc_fx, 1)
        self.assertEqual(exp_fx, 0)
        self.assertEqual(len(mkts_fx), 1)
        self.assertEqual(mkts_fx[0].cancel_rule, "VOID")
        self.assertFalse(mkts_fx[0].supports_split_merge)
        self.assertEqual(mkts_fx[0].tick_size, 0.01)
        self.assertEqual(mkts_fx[0].data_origin, "REGULATORY_PUBLIC_DELAYED")

        # 3. Ops mode defaults: CROSS_VENUE_LIVE_EXECUTION_ENABLED=false fail-closed + TRADING=RESTRICTED
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("CROSS_VENUE_LIVE_EXECUTION_ENABLED", None)
            self.assertFalse(is_cross_venue_live_execution_enabled())
        self.assertFalse(is_cross_venue_live_execution_enabled({"CROSS_VENUE_LIVE_EXECUTION_ENABLED": "false"}))
        self.assertTrue(is_cross_venue_live_execution_enabled({"CROSS_VENUE_LIVE_EXECUTION_ENABLED": "true"}))

        auth = evaluate_extended_venues_authorization(
            {
                "DOMINUS_NETWORK_MODE": "live_public",
                "DOMINUS_OPERATOR_JURISDICTION": "CA-ON",
                "DOMINUS_SERVER_REGION": "FI",
            }
        )
        for v_name, dec in auth.items():
            self.assertEqual(dec.scope_permissions.get("TRADING"), "RESTRICTED", msg=f"{v_name} trading must be RESTRICTED")

        with tempfile.TemporaryDirectory() as tmpd:
            st_store = OntarioTelemetryStore(db_path=Path(tmpd) / "on.sqlite3")
            sh_store = ShadowTelemetryStore(Path(tmpd) / "sh")
            try:
                eng = OntarioEventAndSportsEngine(store=st_store, env_cfg={})
                summ = eng.get_live_state_summary()
                self.assertTrue(summ["read_only_mode"])
                self.assertFalse(summ["live_execution_enabled"])
                self.assertEqual(sh_store.prune_expired_telemetry(now_unix=1_800_000_000.0), 0)
            finally:
                st_store.close()
                sh_store.close()

    def test_07_limitless_live_football_cancel_fail_closed_and_group_hydration(self) -> None:
        live_team_desc = (
            'This market resolves to "YES" if the listed club wins after 90 minutes plus stoppage time, '
            'excluding extra time and penalty shootouts, in the match scheduled for November 15, 2026, 14:00 UTC. '
            'Otherwise, it will resolve to "NO."\n'
            'If the match is postponed, this market will remain open until the match has been completed.\n'
            'If the match is not completed as scheduled for any reason (for example, if it is abandoned, canceled, '
            'or awarded), and an official final result is recognized by the governing body or event organizers, '
            'this market will resolve based on that result.\n'
            'If no official final result is recognized and no make-up match is scheduled, this market will resolve "NO."\n'
            'Revisions to officially declared final scores made after market resolution will not be accounted for.'
        )
        live_draw_desc = (
            'This market will resolve to "YES" if the match specified in the title ends in a draw after 90 minutes '
            'plus stoppage time, excluding extra time and penalty shootouts. Otherwise, it will resolve to "NO."\n'
            'If the match is postponed, this market will remain open until the match has been completed.\n'
            'If the match is not completed as scheduled for any reason (for example, if it is abandoned, canceled, '
            'or awarded), and an official final result is recognized by the governing body or event organizers, '
            'this market will resolve based on that result.\n'
            'If no official final result is recognized and no make-up match is scheduled, this market will resolve "YES."\n'
            'Revisions to officially declared final scores made after market resolution will not be accounted for.'
        )

        # 1) Live UEFA NL group sub-markets parsed directly through parse_limitless_market
        m_team = parse_limitless_market(
            {
                "slug": "latvia-1794301201905",
                "title": "Latvia",
                "categories": ["Football Matches"],
                "description": live_team_desc,
                "expirationTimestamp": 1_800_000_000_000,
                "metadata": {"sportType": "football", "groupSlug": "uefa-nl-latvia-vs-armenia-1794301201892"},
            }
        )
        m_draw = parse_limitless_market(
            {
                "slug": "draw-1794301201927",
                "title": "Draw",
                "categories": ["Football Matches"],
                "description": live_draw_desc,
                "expirationTimestamp": 1_800_000_000_000,
                "metadata": {"sportType": "football", "groupSlug": "uefa-nl-latvia-vs-armenia-1794301201892"},
            }
        )
        assert m_team is not None and m_draw is not None
        self.assertEqual(m_team.category, "sports")
        self.assertEqual(m_team.sport, "soccer")
        self.assertEqual(m_team.cancel_rule, "RESOLVE_NO")
        self.assertTrue(m_team.has_unlisted_draw)
        self.assertEqual(m_draw.category, "sports")
        self.assertEqual(m_draw.sport, "soccer")
        self.assertEqual(m_draw.cancel_rule, "RESOLVE_YES")
        self.assertTrue(m_draw.has_unlisted_draw)

        # 2) Verifier probe: primary rule says "Resolves no", postpone says "remains open" -> MUST fail closed UNKNOWN!
        m_probe = parse_limitless_market(
            {
                "slug": "uefa-nl-probe-missing-cancel",
                "title": "Probe Team",
                "categories": ["Football Matches"],
                "description": "Resolves no if the team loses. If the game is postponed, the market remains open.",
                "expirationTimestamp": 1_800_000_000_000,
            }
        )
        assert m_probe is not None
        self.assertEqual(m_probe.category, "sports")
        self.assertEqual(m_probe.sport, "soccer")
        self.assertEqual(m_probe.cancel_rule, "UNKNOWN")

        # Unknown cancel_rule must be vetoed by Gate 3 (even on non-soccer macro market)
        m_unk = NormalizedBinaryMarket(
            venue="limitless",
            market_id="m_unk",
            slug="m-unk",
            title="Macro Unk",
            category="macro",
            rules_hash="h_unk",
            oracle_family="official",
            cancel_rule="UNKNOWN",
            end_ts=1_800_000_000,
        )
        m_pm = NormalizedBinaryMarket(
            venue="polymarket",
            market_id="m_pm",
            slug="m-pm",
            title="Macro Unk",
            category="macro",
            rules_hash="h_unk",
            oracle_family="official",
            cancel_rule="50_50",
            end_ts=1_800_000_000,
        )
        rv = CrossVenueRuleVerifier()
        res_unk = rv.verify_pair(m_unk, m_pm, side_a="YES", side_b="NO", price_a=0.45, price_b=0.45)
        self.assertFalse(res_unk.passed)
        self.assertTrue(any(f.startswith("GATE3_UNKNOWN_CANCEL_RULE") for f in res_unk.gate_failures))

        # 3) LimitlessConnector flattens group `markets` AND hydrates missing `description` via `/markets/{slug}`
        now_s = 1_794_200_000
        async def _mock_lim(url: str, headers: dict, timeout_sec: float):
            if "markets/active?" in url:
                if "page=1" in url:
                    return (
                        200,
                        json.dumps(
                            {
                                "data": [
                                    {
                                        "slug": "uefa-nl-finland-vs-san-marino-1794301205506",
                                        "marketType": "group",
                                        "tradeType": "clob",
                                        "categories": ["Football Matches"],
                                        "expirationTimestamp": (now_s + 7200) * 1000,
                                        "markets": [
                                            {"id": 1, "slug": "finland-1", "title": "Finland", "tradeType": "clob", "tokens": {"yes": "y1", "no": "n1"}},
                                            {"id": 2, "slug": "draw-2", "title": "Draw", "tradeType": "clob", "tokens": {"yes": "y2", "no": "n2"}},
                                        ],
                                    }
                                ]
                            }
                        ),
                        {},
                        5.0,
                    )
                return (200, json.dumps({"data": []}), {}, 5.0)
            if url.endswith("/markets/finland-1/orderbook") or url.endswith("/markets/draw-2/orderbook"):
                return (200, json.dumps({"asks": [{"price": 0.50, "size": 50_000_000}], "bids": [{"price": 0.45, "size": 50_000_000}]}), {}, 5.0)
            if url.endswith("/markets/finland-1"):
                return (200, json.dumps({"slug": "finland-1", "description": live_team_desc}), {}, 5.0)
            if url.endswith("/markets/draw-2"):
                return (200, json.dumps({"slug": "draw-2", "description": live_draw_desc}), {}, 5.0)
            return (404, "{}", {}, 5.0)

        lim_c = LimitlessConnector(max_pages=1, enable_realtime_ws=False)
        mkts = asyncio.run(lim_c.poll_markets(ResilientReadOnlyTransport(raw_requester=_mock_lim), now_ts=now_s))
        by_slug = {m.slug: m for m in mkts}
        self.assertEqual(by_slug["finland-1"].cancel_rule, "RESOLVE_NO")
        self.assertEqual(by_slug["finland-1"].sport, "soccer")
        self.assertEqual(by_slug["draw-2"].cancel_rule, "RESOLVE_YES")
        self.assertEqual(by_slug["draw-2"].sport, "soccer")

    def test_08_sqlite_vacuum_never_runs_in_loop_and_offline_uses_temp_store_file(self) -> None:
        executed_sql: list[str] = []

        class RecordingConnection(sqlite3.Connection):
            def cursor(self, *args, **kwargs):
                cur = super().cursor(*args, **kwargs)
                orig_exec = cur.execute

                class RecordingCursor:
                    def __init__(self, inner):
                        self._inner = inner

                    def execute(self, sql, params=()):
                        executed_sql.append(str(sql))
                        return self._inner.execute(sql, params)

                    def executescript(self, sql):
                        executed_sql.append(str(sql))
                        return self._inner.executescript(sql)

                    def __getattr__(self, name):
                        return getattr(self._inner, name)

                return RecordingCursor(cur)

            def execute(self, sql, params=()):
                executed_sql.append(str(sql))
                return super().execute(sql, params)

        with tempfile.TemporaryDirectory() as tmpd:
            store = ShadowTelemetryStore(Path(tmpd))
            try:
                now = 1_800_000_000.0
                # Insert and expire rows cleanly via real store first
                store.ingest_markets(
                    [
                        NormalizedBinaryMarket(
                            venue="polymarket",
                            market_id="m_old",
                            slug="m-old",
                            title="Old",
                            category="crypto",
                            yes_asks=[OrderLevel(0.50, 100.0)],
                            no_asks=[OrderLevel(0.50, 100.0)],
                            data_origin="LIVE_VERIFIED",
                        )
                    ],
                    now_unix=now - 30 * 86_400,
                )
                executed_sql.clear()
                orig_connect = sqlite3.connect

                def _rec_connect(*args, **kwargs):
                    kwargs["factory"] = RecordingConnection
                    return orig_connect(*args, **kwargs)

                with patch("src.polymarket_research.cross_venue_telemetry_and_watchdog.sqlite3.connect", side_effect=_rec_connect):
                    deleted = store.prune_expired_telemetry(now_unix=now, retention_sec=15 * 86_400)
                    self.assertGreaterEqual(deleted, 1)
                    self.assertFalse(
                        any("VACUUM" in s.upper() for s in executed_sql),
                        msg=f"prune_expired_telemetry must NEVER run VACUUM in-loop: {executed_sql}",
                    )

                    executed_sql.clear()
                    # Run compact_database_offline with min_freelist_mb=0.0 to force VACUUM path
                    compacted = store.compact_database_offline(min_freelist_mb=0.0)
                    self.assertTrue(compacted)
                    vacuum_idxs = [i for i, s in enumerate(executed_sql) if s.strip().upper().startswith("VACUUM")]
                    temp_file_idxs = [i for i, s in enumerate(executed_sql) if "TEMP_STORE=FILE" in s.upper()]
                    self.assertTrue(vacuum_idxs, msg="compact_database_offline should run VACUUM")
                    self.assertTrue(temp_file_idxs, msg="PRAGMA temp_store=FILE must be set")
                    self.assertLess(temp_file_idxs[0], vacuum_idxs[0])
                    self.assertFalse(any("TEMP_STORE=MEMORY" in s.upper() for s in executed_sql))
            finally:
                store.close()


if __name__ == "__main__":
    unittest.main()
