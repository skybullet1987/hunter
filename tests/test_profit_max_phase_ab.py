
import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401
import asyncio
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import src.polymarket_research.alpha_124_shadow_daemon as a124_mod
import src.polymarket_research.polymarket_live_harvester as harv_mod
from src.polymarket_research.alpha_124_shadow_daemon import Alpha124ShadowDaemon, TwapCandleMarketSpec
from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester


class TestProfitMaxPhaseAB(unittest.TestCase):
    def test_01_lp2a_ws_candidate_guard_blocks_when_disabled_and_allows_when_enabled(self) -> None:
        now_ts = 1794965000.0
        with tempfile.TemporaryDirectory() as td:
            td_p = Path(td)
            cand_p = td_p / "v8_lp_cover_floor_candidates.json"
            cand_p.write_text(
                json.dumps(
                    {
                        "candidates": [
                            {
                                "market_id": "5375147",
                                "condition_id": "0x" + "1" * 64,
                                "yes_token_id": "tok_lp2a_yes_1",
                                "no_token_id": "tok_lp2a_no_1",
                                "tick_size": "0.01",
                                "fee_rate_bps": 0,
                                "is_zero_fee": True,
                            },
                            {
                                "market_id": "6707503",
                                "yes_token_id": "tok_kmia_disputed_yes",
                                "no_token_id": "tok_kmia_disputed_no",
                                "umaResolutionStatus": "disputed",
                            },
                        ]
                    }
                ),
                encoding="utf-8",
            )

            h = PolymarketLiveHarvester.__new__(PolymarketLiveHarvester)
            h.dry_run = False
            h.executor = SimpleNamespace()
            h._lp2a_ws_candidates_path = cand_p
            h._v8_lp2a_ws_cand_cache = (("stale", 1, 1), ["stale_tok"])
            h._v8_lp2a_ws_lkg_tokens = (now_ts, ["stale_lkg_tok"])
            h.active_positions = {"POS_1": {"token_id": "tok_active_pos_1"}}
            h.pending_entry_intents = {}
            h._clinched_ws_watchlist = {}
            h._recent_candidate_ws_tokens = {}
            h._c1_pair_by_tok = {}

            # Disabled in config/instance -> clears stale caches & returns [] freeing WS slots
            h._riskless_boxes_cfg = {"enable_v8_lp_2a_cover_floor_complete_set": False}
            self.assertEqual(h._load_v8_lp2a_ws_candidate_tokens(now_ts), [])
            self.assertIsNone(h._v8_lp2a_ws_cand_cache)
            self.assertIsNone(h._v8_lp2a_ws_lkg_tokens)
            desired_off = h._desired_market_ws_tokens(now_ts)
            self.assertIn("tok_active_pos_1", desired_off)
            self.assertNotIn("tok_lp2a_yes_1", desired_off)
            self.assertNotIn("tok_lp2a_no_1", desired_off)

            # Enabled on instance -> loads clean non-disputed tokens
            h._riskless_boxes_cfg = {"enable_v8_lp_2a_cover_floor_complete_set": True}
            toks_on = h._load_v8_lp2a_ws_candidate_tokens(now_ts)
            self.assertEqual(toks_on, ["tok_lp2a_yes_1", "tok_lp2a_no_1"])

    def test_02_opt008_dynamic_scale_d1_clip_sizing_and_d007_cap(self) -> None:
        dm = Alpha124ShadowDaemon.__new__(Alpha124ShadowDaemon)
        dm.live_account_equity_usd = 269.83

        # SCALE $269.83 NAV -> D-007 15% cap = $40.47
        self.assertAlmostEqual(dm._resolve_d1_live_clip_budget_usd("BTC", is_4h_mixed=False), 40.47, places=2)
        self.assertAlmostEqual(dm._resolve_d1_live_clip_budget_usd("ETH", is_4h_mixed=False), 40.47, places=2)
        # 4h mixed scales smoothly (0.60 * $57.88 = $34.73 <= $40.47)
        self.assertAlmostEqual(dm._resolve_d1_live_clip_budget_usd("BTC", is_4h_mixed=True), 34.73, places=2)
        # Asset empirical caps preserved for thinner metals & alt pairs
        self.assertAlmostEqual(dm._resolve_d1_live_clip_budget_usd("XAU", is_4h_mixed=False), 22.00, places=2)
        self.assertAlmostEqual(dm._resolve_d1_live_clip_budget_usd("XAG", is_4h_mixed=False), 22.00, places=2)
        self.assertAlmostEqual(dm._resolve_d1_live_clip_budget_usd("DOGE", is_4h_mixed=False), 15.00, places=2)
        self.assertAlmostEqual(dm._resolve_d1_live_clip_budget_usd("ZEC", is_4h_mixed=False), 10.00, places=2)

        # Seed NAV ($49.12) obeys 15% D-007 cap ($7.37)
        dm.live_account_equity_usd = 49.12
        self.assertAlmostEqual(dm._resolve_d1_live_clip_budget_usd("BTC", is_4h_mixed=False), 7.37, places=2)

        # Safe fallback when live equity & state file are unavailable -> 15% of $160.00 = $24.00
        dm.live_account_equity_usd = None
        with mock.patch.object(a124_mod, "LIVE_POLYMARKET_DIR", Path(tempfile.gettempdir()) / "nonexistent_dominus_dir"):
            self.assertAlmostEqual(dm._resolve_d1_live_clip_budget_usd("BTC", is_4h_mixed=False), 24.00, places=2)

        # Verify fallback ladder steps down cleanly from $40.47 -> $20.00 when thin L2 ($0.996 box) causes negative EV after legging drag at 40 shares
        bk_a = {"asks": [{"price": 0.498, "size": 20.0}, {"price": 0.498, "size": 22.0}]}
        bk_b = {"asks": [{"price": 0.498, "size": 20.0}, {"price": 0.498, "size": 22.0}]}
        leg0 = {"fee_rate": 0.0, "fee_exponent": 1.0}
        w_step = dm._walk_d1_live_clip_with_fallback(
            bk_a, bk_b, leg0, leg0, primary_budget_usd=40.47, max_box_cost_net=0.997, is_4h_mixed=False
        )
        self.assertTrue(w_step.get("filled"))
        self.assertEqual(int(w_step["shares"]), 20)

    def test_03_opt008_xau_xag_pre_overlap_discovery_and_075s_strike_backoff(self) -> None:
        # 1. Pre-overlap window 60s ahead of 905s hourly overlap (rem_1h = 945s)
        hour_end = 1795003200  # divisible by 3600
        now_pre = float(hour_end) - 945.0
        self.assertTrue(Alpha124ShadowDaemon.is_in_same_oracle_overlap_window(now_pre))

        dm = Alpha124ShadowDaemon.__new__(Alpha124ShadowDaemon)
        dm.single_scan = False
        dm.dominance_pairs = {}
        dm.chainlink_open_cache = {}
        dm._strike_source = {}
        dm._strike_fail_backoff_ts = {}

        def _make_metal_ev(metal: str, slug_sfx: str, dur_s: int) -> list:
            start_s = hour_end - dur_s
            return [
                {
                    "id": f"ev_{metal}_{slug_sfx}",
                    "slug": f"{metal.lower()}-updown-{slug_sfx}-{start_s}",
                    "title": f"{metal} Up or Down",
                    "resolutionSource": f"https://data.chain.link/streams/{metal.lower()}-usd-forexprice-streams",
                    "markets": [
                        {
                            "id": f"mkt_{metal}_{slug_sfx}",
                            "conditionId": "0x" + ("a" if slug_sfx == "1h" else "b") * 64,
                            "question": f"{metal} Up or Down {slug_sfx}",
                            "eventStartTime": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(start_s)),
                            "endDate": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(hour_end)),
                            "resolutionSource": f"https://data.chain.link/streams/{metal.lower()}-usd-forexprice-streams",
                            "clobTokenIds": json.dumps([f"up_{metal}_{slug_sfx}", f"dn_{metal}_{slug_sfx}"]),
                            "outcomes": json.dumps(["Up", "Down"]),
                            "feesEnabled": False,
                            "negRisk": False,
                        }
                    ],
                }
            ]

        async def _fake_fetch_series(series_slug: str, limit: int, timeout: float, now_iso: str):
            if "gold" in series_slug:
                return _make_metal_ev("XAU", "1h" if "1h" in series_slug else "15m", 3600 if "1h" in series_slug else 900)
            if "silver" in series_slug:
                return _make_metal_ev("XAG", "1h" if "1h" in series_slug else "15m", 3600 if "1h" in series_slug else 900)
            return []

        async def _fake_fetch_json(url: str, timeout: float = 3.5):
            return []

        dm._fetch_series = _fake_fetch_series
        dm.fetch_json = _fake_fetch_json

        with mock.patch.dict(os.environ, {"PM_FORCE_METAL_D1_TEST": "1"}):
            asyncio.run(dm.discover_dominance_pairs(now_pre))

        self.assertIn(f"XAU_1h15m_{hour_end}", dm.dominance_pairs)
        self.assertIn(f"XAG_1h15m_{hour_end}", dm.dominance_pairs)

        # 2. Metal strike-fail backoff is 0.75s (blocks at +0.50s, retries at +0.85s)
        spec_m = TwapCandleMarketSpec(
            asset="XAU",
            horizon="15m",
            market_id="m_xau_15m",
            condition_id="0x" + "c" * 64,
            title="Gold 15m",
            start_iso="",
            end_iso="",
            start_ts=1795000000.0,
            end_ts=1795000900.0,
            up_token="u_xau",
            down_token="d_xau",
            fee_rate=0.0,
            fee_exponent=1.0,
            neg_risk=False,
            twap_lookback_sec=0,
            resolution_source="https://data.chain.link/streams/xau-usd-forexprice-streams",
        )
        c_key = f"{spec_m.asset}_{spec_m.horizon}_{int(spec_m.start_ts)}"
        fetch_calls = []

        async def _metal_fetch_json(url: str, timeout: float = 3.0):
            fetch_calls.append(url)
            return [{"slug": "xau-updown-15m-1794999100", "closed": True, "eventMetadata": {"finalPrice": 2650.25}}]

        dm_b = Alpha124ShadowDaemon.__new__(Alpha124ShadowDaemon)
        dm_b.single_scan = False
        dm_b.chainlink_open_cache = {}
        dm_b._strike_source = {}
        dm_b._strike_fail_backoff_ts = {c_key: 1795000010.0}

        with mock.patch.object(Alpha124ShadowDaemon, "fetch_json", side_effect=_metal_fetch_json):
            # At +0.50s (< 0.75s): still in backoff, 0 HTTP calls
            with mock.patch("src.polymarket_research.alpha_124_shadow_daemon.time.time", return_value=1795000010.50):
                self.assertIsNone(asyncio.run(dm_b.get_authoritative_open_strike(spec_m)))
            self.assertEqual(len(fetch_calls), 0)

            # At +0.85s (>= 0.75s, < old 2.5s): backoff cleared, retries immediately
            with mock.patch("src.polymarket_research.alpha_124_shadow_daemon.time.time", return_value=1795000010.85):
                val_ok = asyncio.run(dm_b.get_authoritative_open_strike(spec_m))
        self.assertEqual(len(fetch_calls), 2)
        self.assertAlmostEqual(float(val_ok), 2650.25, places=2)

    def test_04_cal1_cond1_tradfi_sports_cadence_5s(self) -> None:
        self.assertEqual(Alpha124ShadowDaemon._tradfi_sports_scan_cadence_sec(time.time()), 5.0)
        src_txt = Path(a124_mod.__file__).read_text(encoding="utf-8")
        self.assertIn("tradfi_cadence = self._tradfi_sports_scan_cadence_sec(t0)", src_txt)
        self.assertNotIn("8.0 if (self.has_live_sports_window(t0) or self.pending_zero_fee_maker_anchors) else 20.0", src_txt)


if __name__ == "__main__":
    unittest.main()
