from __future__ import annotations

import asyncio
import sys
import unittest
from pathlib import Path
from typing import Any, Dict, List
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import tests  # noqa: F401


def _sample_clean_nba_proposed_market(mid: str = "7816260", statuses: str = '["proposed", "proposed"]') -> Dict[str, Any]:
    return {
        "id": mid,
        "question": "Timberwolves vs. Nuggets: Total Points O/U 224.5",
        "description": "Resolves to official NBA box score per https://www.nba.com.",
        "resolutionSource": "https://www.nba.com",
        "sportsMarketType": "totals",
        "category": "Sports",
        "acceptingOrders": True,
        "closed": False,
        "archived": False,
        "enableOrderBook": True,
        "resolvedBy": "0x6a9d222616c90fca5754cd1333cfd9b7fb6a4f74",
        "questionID": "0x" + ("2" * 64),
        "outcomes": '["Over", "Under"]',
        "umaResolutionStatus": "proposed",
        "umaResolutionStatuses": statuses,
        "outcomePrices": '["0.97", "0.03"]',
        "clobTokenIds": '["311111111111111111111", "322222222222222222222"]',
        "conditionId": f"0xabc{mid}",
        "bestBid": 0.96,
        "bestAsk": 0.98,
        "volume24hr": 12500.0,
    }


def _sample_iran_geopolitics_negrisk_market(mid: str = "7393476") -> Dict[str, Any]:
    return {
        "id": mid,
        "question": "Will Iran close the Strait of Hormuz by June 30?",
        "description": "This market will resolve according to a consensus of credible reporting.",
        "resolutionSource": "https://iranintl.com/en/story/123",
        "category": "Politics",
        "negRisk": True,
        "negRiskRequestID": "0x" + ("4" * 64),
        "acceptingOrders": True,
        "closed": False,
        "archived": False,
        "enableOrderBook": True,
        "resolvedBy": "0x2f5e3684cb1f318ec5f50007e26b00e422e2487a",
        "outcomes": '["Yes", "No"]',
        "umaResolutionStatus": "proposed",
        "umaResolutionStatuses": '["proposed", "disputed", "proposed"]',
        "clobTokenIds": '["411111111111111111111", "422222222222222222222"]',
        "conditionId": f"0xdef{mid}",
        "tags": [{"slug": "geopolitics", "label": "Geopolitics"}],
        "categories": [{"slug": "geopolitics", "label": "Geopolitics"}],
        "clobRewards": [{"id": "rw1"}],
        "events": [
            {
                "id": "ev_iran_7393476",
                "slug": "iran-hormuz-june",
                "category": "Geopolitics",
                "tags": [{"slug": "israel-x-iran", "label": "Israel x Iran"}],
            }
        ],
    }


class TestPCL184UmaDeepSweepHistoryAndDisputeMeta(unittest.IsolatedAsyncioTestCase):
    def test_01_prior_uma_dispute_history_allows_gamma_double_proposed_and_blocks_disputes(self) -> None:
        from src.polymarket_research.r0_shadow_tournament_models import is_clean_r0_market
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            _has_prior_uma_dispute_history,
            classify_market_rule_dispute_risk,
        )

        clean_nba = _sample_clean_nba_proposed_market("7816260", '["proposed", "proposed"]')
        self.assertFalse(_has_prior_uma_dispute_history(clean_nba))
        risk_clean = classify_market_rule_dispute_risk(clean_nba)
        self.assertFalse(risk_clean["hard_dispute_veto"])
        self.assertNotIn("PRIOR_UMA_DISPUTE_HISTORY", risk_clean["reasons"])
        self.assertTrue(is_clean_r0_market(clean_nba))

        clean_nba_list = _sample_clean_nba_proposed_market("7806454", ["proposed", "proposed"])  # type: ignore[arg-type]
        self.assertFalse(_has_prior_uma_dispute_history(clean_nba_list))

        for bad_hist in (
            '["proposed", "disputed", "proposed"]',
            '["proposed", "flagged"]',
            '["proposed", "reset"]',
            '["proposed", "proposed", "proposed"]',
        ):
            bad_mkt = _sample_clean_nba_proposed_market("7899999", bad_hist)
            self.assertTrue(_has_prior_uma_dispute_history(bad_mkt), msg=f"Expected dispute vetos on {bad_hist}")
            risk_bad = classify_market_rule_dispute_risk(bad_mkt)
            self.assertTrue(risk_bad["hard_dispute_veto"], msg=f"Expected hard_dispute_veto on {bad_hist}")
            self.assertIn("PRIOR_UMA_DISPUTE_HISTORY", risk_bad["reasons"])
            self.assertFalse(is_clean_r0_market(bad_mkt))

    async def test_02_slim_and_strip_preserve_compact_dispute_meta_while_dropping_bloat(self) -> None:
        from src.polymarket_research.alpha_124_shadow_daemon import Alpha124ShadowDaemon
        from src.polymarket_research.r0_shadow_tournament_models import extract_r0_oracle_tag, is_clean_r0_market
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            augment_uma_proposed_from_universe_and_polygon,
            cap_and_slim_uma_proposed_markets,
            classify_market_rule_dispute_risk,
        )

        # 1. `_strip_gamma_bloat_inplace` propagates event tags/category & preserves resolutionSource before popping bloat
        child_iran = _sample_iran_geopolitics_negrisk_market("7393476")
        child_iran["umaResolutionStatuses"] = '["proposed"]'
        child_iran["description"] = "Resolves per official report."
        child_iran.pop("tags", None)
        child_iran.pop("categories", None)
        child_iran.pop("events", None)
        ev_wrap = {
            "id": "ev_iran_wrap",
            "slug": "iran-hormuz-wrap",
            "category": "Geopolitics",
            "tags": [{"slug": "geopolitics"}],
            "chats": [{"id": "chat_bloat"}],
            "markets": [child_iran],
        }
        Alpha124ShadowDaemon._strip_gamma_bloat_inplace(ev_wrap)
        self.assertNotIn("tags", child_iran)
        self.assertNotIn("events", child_iran)
        self.assertEqual(child_iran.get("_event_category"), "geopolitics")
        self.assertIn("geopolitics", child_iran.get("_event_tags") or [])
        self.assertEqual(child_iran.get("_uma_resolution_source"), "https://iranintl.com/en/story/123")
        risk_stripped = classify_market_rule_dispute_risk(child_iran)
        self.assertTrue(risk_stripped["hard_dispute_veto"])
        self.assertIn("NEWS_ARTICLE_NON_ORACLE_SOURCE", risk_stripped["reasons"])
        self.assertIn("GEOPOLITICS_HARD_DISPUTE_VETO", risk_stripped["reasons"])
        self.assertFalse(is_clean_r0_market(child_iran))

        # 2. `cap_and_slim_uma_proposed_markets` pops raw bloat keys yet retains NB02 checks & oracle tags
        prose_negrisk = {
            "id": "9002",
            "question": "Will City X pass ordinance by Friday?",
            "description": "Resolves Yes if enacted.",
            "negRisk": True,
            "resolutionSource": "AP credible consensus",
            "tags": [{"slug": "politics"}],
            "categories": [{"slug": "politics"}],
            "clobRewards": [{"id": "r"}],
            "umaResolutionStatus": "proposed",
        }
        binance_perp = {
            "id": "9003",
            "question": "Will BTC hit 120k?",
            "resolutionSource": "https://fapi.binance.com/futures/BTCUSDT",
            "tags": [{"slug": "crypto"}],
            "umaResolutionStatus": "proposed",
        }
        uma_map = {"9002": prose_negrisk, "9003": binance_perp}
        cap_and_slim_uma_proposed_markets(uma_map, max_items=50)
        for dropped_k in ("tags", "categories", "resolutionSource", "clobRewards"):
            self.assertNotIn(dropped_k, uma_map["9002"])
            self.assertNotIn(dropped_k, uma_map["9003"])
        risk_nr = classify_market_rule_dispute_risk(uma_map["9002"])
        self.assertTrue(risk_nr["hard_dispute_veto"])
        self.assertIn("NEGRISK_MISSING_OFFICIAL_URL_VETO", risk_nr["reasons"])
        self.assertEqual(extract_r0_oracle_tag(uma_map["9003"]), "BINANCE_PERP")

        # 3. `is_clean_r0_market` rejects HKO oracle even after resolutionSource bloat pop
        hko_slim = {
            "id": "9004",
            "question": "High temperature in Hong Kong?",
            "resolutionSource": "https://www.hko.gov.hk/en/wxinfo/currwx/fnd.htm",
            "acceptingOrders": True,
            "enableOrderBook": True,
            "closed": False,
        }
        cap_and_slim_uma_proposed_markets({"9004": hko_slim}, max_items=50)
        self.assertNotIn("resolutionSource", hko_slim)
        self.assertFalse(is_clean_r0_market(hko_slim))

        # 3b. Multi-category shadowing & >16 tag truncation still prioritize hazard/geopolitics tags
        noisy_geo = {
            "id": "9005",
            "question": "Noisy election question",
            "category": "Politics",
            "categories": [{"slug": "politics"}, {"slug": "geopolitics"}],
            "tags": [{"slug": f"aaa_noise_{i:02d}"} for i in range(20)] + [{"slug": "israel-x-iran"}],
            "umaResolutionStatus": "proposed",
        }
        noisy_map = {"9005": noisy_geo}
        cap_and_slim_uma_proposed_markets(noisy_map, max_items=50)
        kept_tags = noisy_map["9005"].get("_event_tags") or []
        self.assertLessEqual(len(kept_tags), 16)
        self.assertIn("geopolitics", kept_tags)
        self.assertIn("israel-x-iran", kept_tags)
        risk_noisy_geo = classify_market_rule_dispute_risk(noisy_map["9005"])
        self.assertIn("GEOPOLITICS_HARD_DISPUTE_VETO", risk_noisy_geo["reasons"])
        self.assertTrue(risk_noisy_geo["hard_dispute_veto"])

        # 4. Hook A resolves `_parent_event_id` on slimmed markets and preserves parent event metadata on siblings
        daemon = Alpha124ShadowDaemon.__new__(Alpha124ShadowDaemon)
        daemon.uma_proposed_markets = {
            "7816260": {
                "id": "7816260",
                "_parent_event_id": "ev_nba_sib_1",
                "umaResolutionStatus": "proposed",
            }
        }
        daemon.uma_onchain_cache = {}
        sib_q4 = _sample_clean_nba_proposed_market("7816261", '["proposed", "proposed"]')

        async def _fake_fetch(url: str, timeout: float = 4.0) -> Any:
            if "events?id=ev_nba_sib_1" in url:
                return [{"id": "ev_nba_sib_1", "slug": "wolves-nuggets", "category": "Sports", "tags": [{"slug": "nba"}], "markets": [sib_q4]}]
            return []

        daemon.fetch_json = _fake_fetch
        res_aug = await augment_uma_proposed_from_universe_and_polygon(
            daemon,
            1_800_000_000.0,
            poll_fn=lambda _bn: (100, [], []),
        )
        self.assertEqual(res_aug["added"], 1)
        self.assertIn("7816261", daemon.uma_proposed_markets)
        self.assertEqual(daemon.uma_proposed_markets["7816261"].get("_parent_event_id"), "ev_nba_sib_1")
        self.assertEqual(daemon.uma_proposed_markets["7816261"].get("_event_category"), "sports")
        self.assertIn("nba", daemon.uma_proposed_markets["7816261"].get("_event_tags") or [])

    async def test_03_deep_uma_sweep_preserves_and_refreshes_polygon_markets_and_evicts_closed_disputed(self) -> None:
        from src.polymarket_research.alpha_124_shadow_daemon import Alpha124ShadowDaemon

        daemon = Alpha124ShadowDaemon.__new__(Alpha124ShadowDaemon)
        daemon.single_scan = False
        daemon.riskless_bridge_only = True
        daemon._hydrate_prev_uma_in_mock = True
        daemon._last_deep_uma_sweep_ts = 0.0
        daemon.last_uma_discovery_ts = 0.0
        daemon.uma_onchain_cache = {"7816262": (999.0, {"verified": True})}
        daemon._load_registry_proposed_uma_markets = lambda _now: {}
        daemon._release_unused_heap_memory = lambda: None

        p_clean_old = _sample_clean_nba_proposed_market("7816260")
        p_clean_old["bestBid"] = 0.94
        p_closed_old = _sample_clean_nba_proposed_market("7816261")
        p_disputed_old = _sample_clean_nba_proposed_market("7816262")
        p_timeout_old = _sample_clean_nba_proposed_market("7816263")
        daemon.uma_proposed_markets = {
            "7816260": p_clean_old,
            "7816261": p_closed_old,
            "7816262": p_disputed_old,
            "7816263": p_timeout_old,
        }

        async def _fake_fetch_json(url: str, timeout: float = 5.0) -> Any:
            if "/markets?limit=50&" in url:
                return [
                    {**_sample_clean_nba_proposed_market("7816260"), "bestBid": 0.97, "bestAsk": 0.985},
                    {**_sample_clean_nba_proposed_market("7816261"), "closed": True, "umaResolutionStatus": "resolved"},
                    {**_sample_clean_nba_proposed_market("7816262"), "umaResolutionStatus": "disputed"},
                    {**_sample_clean_nba_proposed_market("7816263"), "bestBid": 0.95},
                ]
            # Generic Gamma top-volume / endDate pages return empty (mimicking Polygon-only proposed tail on kraken-finland)
            return []

        daemon.fetch_json = _fake_fetch_json
        now_t = 1_800_000_000.0
        await daemon.discover_uma_proposed_markets(now_t)

        # Clean active Polygon markets remain preserved & freshly updated; closed & disputed are evicted cleanly.
        self.assertIn("7816260", daemon.uma_proposed_markets)
        self.assertAlmostEqual(float(daemon.uma_proposed_markets["7816260"]["bestBid"]), 0.97, places=6)
        self.assertIn("7816263", daemon.uma_proposed_markets)
        self.assertNotIn("7816261", daemon.uma_proposed_markets)
        self.assertNotIn("7816262", daemon.uma_proposed_markets)
        self.assertNotIn("7816262", daemon.uma_onchain_cache)
        self.assertGreater(float(daemon._uma_poly_disputed_ids.get("7816262", 0.0)), now_t)

        # Now simulate transient Gamma timeout on the next 300s deep sweep: valid non-disputed _prev_uma stays intact!
        async def _timeout_batch_fetch(url: str, timeout: float = 5.0) -> Any:
            if "/markets?limit=50&" in url:
                raise TimeoutError("gamma batch timeout")
            return []

        daemon.fetch_json = _timeout_batch_fetch
        daemon.uma_onchain_cache["7816263"] = (now_t + 300.0, {"verified": False, "reason": "OO_STATE_4"})
        await daemon.discover_uma_proposed_markets(now_t + 305.0)
        self.assertIn("7816260", daemon.uma_proposed_markets)
        self.assertNotIn("7816263", daemon.uma_proposed_markets)

        # Without OO_STATE_4 cache rejection, transient Gamma timeout retains clean 7816260
        daemon.uma_onchain_cache.pop("7816263", None)
        daemon.uma_proposed_markets["7816263"] = p_timeout_old
        await daemon.discover_uma_proposed_markets(now_t + 610.0)
        self.assertIn("7816260", daemon.uma_proposed_markets)
        self.assertIn("7816263", daemon.uma_proposed_markets)

    async def test_04_scan_uma_resolution_bonds_permanent_reject_900s_ttl_on_bridge(self) -> None:
        from src.polymarket_research.alpha_124_shadow_daemon import Alpha124ShadowDaemon

        class _BridgeTestDaemon(Alpha124ShadowDaemon):
            async def fetch_json(self, url: str, timeout: float = 5.0) -> Any:
                return []

            async def fetch_books_batch(self, token_ids: List[str], timeout: float = 3.5) -> Dict[str, Any]:
                return {}

        daemon = _BridgeTestDaemon.__new__(_BridgeTestDaemon)
        daemon.single_scan = False
        daemon.riskless_bridge_only = True
        daemon.last_uma_discovery_ts = 1340.0
        daemon.inflight_keys = set()
        daemon.entered_keys = set()
        daemon.live_nba_board = []
        daemon.nba_boxscore_cache = {}
        daemon.uma_proposed_markets = {
            "tie_mkt": {
                **_sample_clean_nba_proposed_market("tie_mkt"),
                "bestBid": 0.0,
                "bestAsk": 0.999,
                "volume24hr": 500.0,
            },
            "oo4_mkt": {
                **_sample_clean_nba_proposed_market("oo4_mkt"),
                "bestBid": 0.0,
                "bestAsk": 0.999,
                "volume24hr": 500.0,
            },
            "premature_mkt": {
                **_sample_clean_nba_proposed_market("premature_mkt"),
                "bestBid": 0.0,
                "bestAsk": 0.999,
                "volume24hr": 500.0,
            },
        }
        daemon.uma_onchain_cache = {
            "tie_mkt": (1000.0, {"verified": False, "reason": "TIE_50_50_PROPOSAL_VETO"}),
            "oo4_mkt": (1000.0, {"verified": False, "reason": "OO_STATE_4"}),
            "premature_mkt": (1000.0, {"verified": False, "reason": "PREMATURE_PROPOSAL"}),
        }
        daemon.__dict__["_last_uma_poly_log_ts"] = 1350.0  # Skip Polygon log poll

        rpc_called_mids: List[str] = []

        def _fake_verify_rpc(m_obj: Dict[str, Any], _rc: Any = None, _now: float = 0.0) -> Dict[str, Any]:
            mid_v = str(m_obj.get("id") or "")
            rpc_called_mids.append(mid_v)
            return {"verified": False, "reason": "PREMATURE_PROPOSAL"}

        with mock.patch(
            "src.polymarket_research.alpha_124_shadow_daemon.verify_uma_onchain_proposal_sync",
            side_effect=_fake_verify_rpc,
        ):
            await daemon.scan_uma_resolution_bonds([], now_ts=1350.0)

        # At +350s: permanent TIE_50_50_PROPOSAL_VETO & OO_STATE_4 respect 900s bridge TTL,
        # while temporal PREMATURE_PROPOSAL refreshes cleanly after 300s.
        self.assertEqual(rpc_called_mids, ["premature_mkt"])
        self.assertNotIn("tie_mkt", rpc_called_mids)
        self.assertNotIn("oo4_mkt", rpc_called_mids)


if __name__ == "__main__":
    unittest.main()
