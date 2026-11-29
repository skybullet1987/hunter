
import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401
import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from src.polymarket_research.full_throttle_pipeline import (
    PeerModuleBridge,
    _fetch_supplementary_top_lp2a_reward_markets,
    export_clob_rewards_market_index,
)
from src.polymarket_research.holistic_strategy_governance import (
    DEFAULT_HOLISTIC_CONFIG,
    _deep_merge_validated,
)
from src.polymarket_research.v8_profit_maximization_engines import (
    classify_lp2a_catalyst_and_cluster,
    passes_lp2a_fortress_calm_hard_gate,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
STRATEGY_CFG_PATH = REPO_ROOT / "config" / "polymarket_strategy_and_risk.json"


class _FakeHttpResp:
    def __init__(self, payload):
        self._raw = json.dumps(payload).encode("utf-8")

    def read(self):
        return self._raw

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


class _DummyScannerClient:
    def fetch_clob_books_batched(self, token_ids):
        out = {}
        for tid in token_ids:
            out[str(tid)] = {
                "bids": [{"price": "0.48", "size": "700"}, {"price": "0.47", "size": "700"}],
                "asks": [{"price": "0.52", "size": "700"}],
            }
        return out, {}


class TestLP2Av126DeepBookAndHydration(unittest.TestCase):
    def test_01_live_config_and_governance_validation_v126(self):
        cfg = json.loads(STRATEGY_CFG_PATH.read_text(encoding="utf-8"))
        rb = cfg["riskless_boxes"]
        self.assertEqual(set(rb.keys()), set(DEFAULT_HOLISTIC_CONFIG["riskless_boxes"].keys()))

        merged = _deep_merge_validated(copy.deepcopy(DEFAULT_HOLISTIC_CONFIG), cfg)
        m_rb = merged["riskless_boxes"]
        self.assertGreaterEqual(float(m_rb["v8_lp_2a_min_liquidity_hard_usd"]), 2000.0)
        self.assertGreaterEqual(float(m_rb["v8_lp_2a_min_bid_wall_3c_shares"]), 350.0)

        for bad_val in (250.0, 100000.0):
            bad_cfg = copy.deepcopy(cfg)
            bad_cfg["riskless_boxes"]["v8_lp_2a_min_liquidity_hard_usd"] = bad_val
            with self.assertRaises(ValueError):
                _deep_merge_validated(copy.deepcopy(DEFAULT_HOLISTIC_CONFIG), bad_cfg)

    def test_02_fortress_calm_hard_gate_blocks_thin_1632_ornn_and_allows_deep_3178_eggs(self):
        # Reproduces live 2026-11-25 05:15Z Ornn H200 5166847 ($1,632 liq -> -$3.41 gap)
        ok_ornn, rsn_ornn = passes_lp2a_fortress_calm_hard_gate(
            600.0,
            1070.0,
            market_liquidity_usd=1631.7,
            market_age_hours=1320.0,
            tte_hours=140.0,
            strict_calm_mode=True,
            min_liquidity_hard_usd=3000.0,
        )
        self.assertFalse(ok_ornn)
        self.assertEqual(rsn_ornn, "LP2A_FORTRESS_THIN_LIQ_LT_3000")

        # Deep calm pool ($3,178 liq Dozen Eggs) passes cleanly
        ok_eggs, rsn_eggs = passes_lp2a_fortress_calm_hard_gate(
            650.0,
            5.0,
            market_liquidity_usd=3178.0,
            market_age_hours=500.0,
            tte_hours=300.0,
            strict_calm_mode=True,
            min_liquidity_hard_usd=3000.0,
        )
        self.assertTrue(ok_eggs, rsn_eggs)

        # Genuine seasoned mega-wall (>= 5,000 sh) override still honored
        ok_mega, rsn_mega = passes_lp2a_fortress_calm_hard_gate(
            5200.0,
            500.0,
            market_liquidity_usd=1631.7,
            market_age_hours=1320.0,
            tte_hours=300.0,
            strict_calm_mode=True,
            min_liquidity_hard_usd=3000.0,
        )
        self.assertTrue(ok_mega, rsn_mega)

        # Backward compatibility when default min_liquidity_hard_usd=1000.0 is used
        ok_legacy, _ = passes_lp2a_fortress_calm_hard_gate(
            600.0,
            500.0,
            market_liquidity_usd=1500.0,
            market_age_hours=500.0,
            tte_hours=300.0,
            strict_calm_mode=True,
        )
        self.assertTrue(ok_legacy)

    def test_03_outage_and_live_tv_finale_catalyst_blocks(self):
        blk1, _, cl1 = classify_lp2a_catalyst_and_cluster(
            "Will GitHub's longest critical incident in November 2026 be between 1 and 3 hours?",
            strict_calm_mode=True,
        )
        self.assertTrue(blk1)
        self.assertEqual(cl1, "CAT_NEWS_OUTAGE")

        blk2, _, cl2 = classify_lp2a_catalyst_and_cluster(
            "Will Ezra Frech win Dancing With the Stars: Season 35?",
            strict_calm_mode=True,
        )
        self.assertTrue(blk2)
        self.assertEqual(cl2, "CAT_POP_CULTURE_CLIFF")

        blk3, _, cl3 = classify_lp2a_catalyst_and_cluster(
            "Will Contestant A win Reality Show X?",
            description="The resolution source will be the official broadcast of the final episode.",
            strict_calm_mode=True,
        )
        self.assertTrue(blk3)
        self.assertEqual(cl3, "CAT_POP_CULTURE_CLIFF")

    def test_04_liquidity_first_gamma_scan_discovers_deep_calm_pools_and_filters_thin(self):
        seen_urls = []
        now_ts = 1795580000.0
        end_iso = "2026-12-20T00:00:00Z"
        created_iso = "2026-10-01T00:00:00Z"

        thin_mkt = {
            "id": "5166847",
            "conditionId": "0xthin5166847",
            "question": "Will the Ornn H200 Index be at least $6.50 on November 30, 2026?",
            "slug": "ornn-h200-thin",
            "active": True,
            "closed": False,
            "archived": False,
            "acceptingOrders": True,
            "rewardsDailyRate": 97.0,
            "rewardsMinSize": 20.0,
            "rewardsMaxSpread": 6.5,
            "liquidityNum": 1631.7,
            "volume24hr": 1070.0,
            "endDate": end_iso,
            "createdAt": created_iso,
            "clobTokenIds": json.dumps(["tok_thin_y", "tok_thin_n"]),
            "outcomes": json.dumps(["Yes", "No"]),
        }
        deep_calm_mkt = {
            "id": "9900001",
            "conditionId": "0xdeep9900001",
            "question": "Will the median home value in Denver be between $550,000 and $575,000 in December 2026?",
            "slug": "median-home-value-denver-dec-2026",
            "active": True,
            "closed": False,
            "archived": False,
            "acceptingOrders": True,
            "rewardsDailyRate": 75.0,
            "rewardsMinSize": 20.0,
            "rewardsMaxSpread": 5.5,
            "liquidityNum": 14500.0,
            "volume24hr": 45.0,
            "endDate": end_iso,
            "createdAt": created_iso,
            "clobTokenIds": json.dumps(["tok_deep_y", "tok_deep_n"]),
            "outcomes": json.dumps(["Yes", "No"]),
        }

        def fake_urlopen(req, timeout=8.0):
            url = req.full_url if hasattr(req, "full_url") else str(req)
            seen_urls.append(url)
            if "order=volume24hr" in url:
                return _FakeHttpResp([thin_mkt] if "offset=0" in url else [])
            if "order=liquidityNum" in url:
                return _FakeHttpResp([deep_calm_mkt] if "offset=0" in url else [])
            return _FakeHttpResp([])

        idx_rows = []
        with mock.patch("urllib.request.urlopen", side_effect=fake_urlopen):
            evs, bks = _fetch_supplementary_top_lp2a_reward_markets(
                _DummyScannerClient(),
                rewards_by_cond={"0xdeep9900001": {"daily_pool_usd": 75.0, "rewards_min_size": 20.0, "rewards_max_spread": 5.5}},
                max_pages=1,
                max_liquidity_pages=2,
                max_top_markets=50,
                strict_calm_mode=True,
                block_weather_markets=True,
                enable_clob_rewards_deep_discovery=False,
                min_daily_pool_usd=20.0,
                min_liquidity_hard_usd=3000.0,
                rewards_index_markets_out=idx_rows,
                now_ts=now_ts,
            )

        self.assertTrue(any("order=liquidityNum" in u for u in seen_urls))
        mids = [str(ev["markets"][0]["id"]) for ev in evs]
        self.assertIn("9900001", mids)
        self.assertNotIn("5166847", mids)
        self.assertIn("tok_deep_y", bks)
        self.assertIn("tok_deep_n", bks)
        self.assertGreaterEqual(len(idx_rows), 2)

    def test_05_clob_rewards_index_retains_up_to_5000_markets(self):
        mkts = [
            {
                "id": str(100000 + i),
                "conditionId": f"0xcid_{i:05d}",
                "rewardsDailyRate": 25.0 + (i % 50),
                "rewardsMinSize": 20.0,
                "rewardsMaxSpread": 4.5,
                "holdingRewardsEnabled": False,
            }
            for i in range(3200)
        ]
        with tempfile.TemporaryDirectory() as td:
            out_p = Path(td) / "clob_rewards_market_index.json"
            rep = export_clob_rewards_market_index(
                gamma_markets=mkts,
                out_path=out_p,
                merge_existing=False,
                now_ts=1795580000.0,
            )
            self.assertEqual(int(rep["market_count"]), 3200)
            self.assertLess(int(rep["written_bytes"]), 1_500_000)

    def test_06_exporter_respects_v126_min_liquidity_hard_usd_from_lp2a_cfg(self):
        from src.polymarket_research.detectors_microstructure_and_portfolio import InstrumentOrderBook

        now_ts = 1795580000.0
        end_iso = "2026-12-20T00:00:00Z"
        created_iso = "2026-10-01T00:00:00Z"

        def _mk_ev(mid, cid, liq, q):
            return {
                "id": f"ev_{mid}",
                "title": q,
                "slug": f"slug-{mid}",
                "active": True,
                "closed": False,
                "negRisk": False,
                "endDate": end_iso,
                "markets": [
                    {
                        "id": mid,
                        "conditionId": cid,
                        "question": q,
                        "slug": f"slug-{mid}",
                        "active": True,
                        "closed": False,
                        "acceptingOrders": True,
                        "rewardsDailyRate": 80.0,
                        "rewardsMinSize": 20.0,
                        "rewardsMaxSpread": 6.5,
                        "liquidityNum": liq,
                        "volume24hr": 200.0,
                        "endDate": end_iso,
                        "createdAt": created_iso,
                        "clobTokenIds": json.dumps([f"{mid}_y", f"{mid}_n"]),
                        "outcomes": json.dumps(["Yes", "No"]),
                    }
                ],
            }

        evs = [
            _mk_ev("5166847", "0x5166847", 1631.7, "Will the Ornn H200 Index be at least $6.50 on November 30, 2026?"),
            _mk_ev("7024549", "0x7024549", 3500.0, "Will a dozen eggs cost between $2.30 and $2.40 in December 2026?"),
        ]
        bks = {}
        for mid, cid in (("5166847", "0x5166847"), ("7024549", "0x7024549")):
            bks[f"{mid}_y"] = InstrumentOrderBook.from_raw(
                f"{mid}_y",
                {"bids": [{"price": "0.48", "size": "650"}, {"price": "0.47", "size": "650"}], "asks": [{"price": "0.52", "size": "650"}]},
                market_id=mid, condition_id=cid, outcome_label="Yes",
                fee_rate_bps=0, fee_exponent=1.0, tick_size=0.01, min_order_size=5.0,
                enable_order_book=True, book_timestamp_sec=now_ts,
            )
            bks[f"{mid}_n"] = InstrumentOrderBook.from_raw(
                f"{mid}_n",
                {"bids": [{"price": "0.48", "size": "650"}, {"price": "0.47", "size": "650"}], "asks": [{"price": "0.52", "size": "650"}]},
                market_id=mid, condition_id=cid, outcome_label="No",
                fee_rate_bps=0, fee_exponent=1.0, tick_size=0.01, min_order_size=5.0,
                enable_order_book=True, book_timestamp_sec=now_ts,
            )

        bridge = PeerModuleBridge()
        with tempfile.TemporaryDirectory() as td:
            out_p = Path(td) / "v8_lp_cover_floor_candidates.json"
            res = bridge.evaluate_and_export_v8_lp_cover_floor_candidates(
                evs,
                bks,
                out_path=out_p,
                reconciled_nav_usd=215.0,
                max_tte_days=45.0,
                allow_managed_faml=True,
                strict_calm_mode=True,
                quote_mode="DUAL_BUY",
                defensive_behind_l1_ticks=1,
                min_bid_wall_3c_shares=500.0,
                lp2a_cfg={"v8_lp_2a_min_liquidity_hard_usd": 3000.0},
                now_ts=now_ts,
            )
            exported = json.loads(out_p.read_text(encoding="utf-8"))
            mids = [str(c["market_id"]) for c in exported["candidates"]]
            self.assertNotIn("5166847", mids)
            self.assertIn("7024549", mids)
            self.assertGreaterEqual(int(res["skipped_by_reason"].get("LP2A_FORTRESS_THIN_LIQ_LT_3000", 0)), 1)

    def test_07_harvester_entry_book_check_enforces_v126_min_liquidity_hard_usd(self):
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            evaluate_v8_lp_2a_entry_books_and_cover_floor,
        )

        now_ts = 1795580000.0

        class _FakeExec:
            def get_market_book(self, tid):
                return {
                    "bids": [
                        {"price": "0.48", "size": "650"},
                        {"price": "0.47", "size": "650"},
                        {"price": "0.46", "size": "650"},
                        {"price": "0.45", "size": "650"},
                    ],
                    "asks": [{"price": "0.52", "size": "650"}],
                }

        class _FakeHv:
            def __init__(self):
                self.executor = _FakeExec()
                self.dry_run = True
                self._pos_market_ws = None

        hv = _FakeHv()
        base_cand = {
            "market_id": "5166847",
            "condition_id": "0x5166847",
            "yes_token_id": "y1",
            "no_token_id": "n1",
            "question": "Will the Ornn H200 Index be at least $6.50 on December 20, 2026?",
            "slug": "ornn-h200-dec-20",
            "end_ts": now_ts + 25 * 86400.0,
            "daily_pool_usd": 97.0,
            "rewards_min_size": 20.0,
            "rewards_max_spread_cents": 6.5,
            "volume_24hr": 1070.0,
            "market_age_hours": 1320.0,
            "market_liquidity_usd": 1631.7,
            "fee_rate": 0.0,
            "fee_exponent": 1.0,
            "tick_size": 0.01,
        }
        ok_thin, meta_thin = evaluate_v8_lp_2a_entry_books_and_cover_floor(
            hv,
            base_cand,
            now_ts=now_ts,
            q_shares=20,
            allow_managed_loss=True,
            strict_calm_mode=True,
            quote_mode="DUAL_BUY",
            defensive_behind_l1_ticks=1,
            min_bid_wall_3c_shares=500.0,
            min_liquidity_hard_usd=3000.0,
        )
        self.assertFalse(ok_thin)
        self.assertEqual(meta_thin.get("reason"), "LP2A_FORTRESS_THIN_LIQ_LT_3000")

        deep_cand = dict(base_cand, market_id="7024549", market_liquidity_usd=3500.0)
        ok_deep, meta_deep = evaluate_v8_lp_2a_entry_books_and_cover_floor(
            hv,
            deep_cand,
            now_ts=now_ts,
            q_shares=20,
            allow_managed_loss=True,
            strict_calm_mode=True,
            quote_mode="DUAL_BUY",
            defensive_behind_l1_ticks=1,
            min_bid_wall_3c_shares=500.0,
            min_liquidity_hard_usd=3000.0,
        )
        self.assertTrue(ok_deep, meta_deep)

    def test_08_v127_below_bid_cushion_gate_jolts_block_and_phase_a1_air_pocket_evacuation(self):
        from types import SimpleNamespace
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            evaluate_v8_lp_2a_entry_books_and_cover_floor,
            step_v8_lp_2a_cover_floor_orchestrator,
        )

        # 1. Config parity & bounds validation for v8_lp_2a_min_below_bid_3c_shares == 150.0
        cfg = json.loads(STRATEGY_CFG_PATH.read_text(encoding="utf-8"))
        merged = _deep_merge_validated(copy.deepcopy(DEFAULT_HOLISTIC_CONFIG), cfg)
        self.assertAlmostEqual(float(merged["riskless_boxes"]["v8_lp_2a_min_below_bid_3c_shares"]), 150.0, places=2)
        for bad_v in (-5.0, 9999.0):
            bad_c = copy.deepcopy(cfg)
            bad_c["riskless_boxes"]["v8_lp_2a_min_below_bid_3c_shares"] = bad_v
            with self.assertRaises(ValueError):
                _deep_merge_validated(copy.deepcopy(DEFAULT_HOLISTIC_CONFIG), bad_c)

        # 2. JOLTS / Job Openings / Retail Sales / PPI / ISM blocked in strict_calm_mode
        for q_m in (
            "Will JOLTS Job Openings be below 7.2M in October?",
            "Will US retail sales beat consensus?",
            "Will ISM Manufacturing PMI exceed 50?",
            "Will US Producer Price Index rise in November?",
        ):
            blk, rsn, _ = classify_lp2a_catalyst_and_cluster(q_m, strict_calm_mode=True)
            self.assertTrue(blk, f"Expected macro print blocked: {q_m} ({rsn})")

        # 3. Entry gate: air-pocket trap (700sh AHEAD at 0.49, only 20sh BELOW our 0.48 bid!) -> REJECTED!
        now_ts = 1795585000.0
        air_pocket_books = {
            "TY_AP": {
                "_ws_ts": now_ts,
                "ts": now_ts,
                "tick_size": 0.01,
                "best_bid": 0.49,
                "best_ask": 0.51,
                "bids": [{"price": 0.49, "size": 700.0}, {"price": 0.48, "size": 100.0}, {"price": 0.47, "size": 20.0}],
                "asks": [{"price": 0.51, "size": 700.0}],
            },
            "TN_AP": {
                "_ws_ts": now_ts,
                "ts": now_ts,
                "tick_size": 0.01,
                "best_bid": 0.49,
                "best_ask": 0.51,
                "bids": [{"price": 0.49, "size": 700.0}, {"price": 0.48, "size": 100.0}, {"price": 0.47, "size": 20.0}],
                "asks": [{"price": 0.51, "size": 700.0}],
            },
        }
        deep_cushion_books = {
            "TY_DC": {
                "_ws_ts": now_ts,
                "ts": now_ts,
                "tick_size": 0.01,
                "best_bid": 0.49,
                "best_ask": 0.51,
                "bids": [{"price": 0.49, "size": 300.0}, {"price": 0.48, "size": 200.0}, {"price": 0.47, "size": 400.0}, {"price": 0.46, "size": 600.0}],
                "asks": [{"price": 0.51, "size": 700.0}],
            },
            "TN_DC": {
                "_ws_ts": now_ts,
                "ts": now_ts,
                "tick_size": 0.01,
                "best_bid": 0.49,
                "best_ask": 0.51,
                "bids": [{"price": 0.49, "size": 300.0}, {"price": 0.48, "size": 200.0}, {"price": 0.47, "size": 400.0}, {"price": 0.46, "size": 600.0}],
                "asks": [{"price": 0.51, "size": 700.0}],
            },
        }

        class _WS:
            def __init__(self, bks):
                self._bks = bks
            def get_book_snapshot(self, tok):
                return self._bks.get(tok)

        cand_ap = {
            "market_id": "5194710",
            "condition_id": "0x5194710",
            "yes_token_id": "TY_AP",
            "no_token_id": "TN_AP",
            "question": "Will the median home value in the Chicago Metro be between $310k and $315k?",
            "slug": "chicago-home-val",
            "daily_pool_usd": 90.0,
            "rewards_max_spread_cents": 4.5,
            "volume_24hr": 100.0,
            "market_age_hours": 1000.0,
            "market_liquidity_usd": 4000.0,
            "fee_rate": 0.0,
            "fee_exponent": 1.0,
            "tick_size": 0.01,
        }
        hv_ap = SimpleNamespace(dry_run=False, _pos_market_ws=_WS(air_pocket_books), _ws_books=air_pocket_books, executor=SimpleNamespace())
        ok_ap, meta_ap = evaluate_v8_lp_2a_entry_books_and_cover_floor(
            hv_ap, cand_ap, now_ts=now_ts, q_shares=20, allow_managed_loss=True, strict_calm_mode=True,
            quote_mode="DUAL_BUY", defensive_behind_l1_ticks=1, min_bid_wall_3c_shares=500.0,
            min_liquidity_hard_usd=3000.0, min_below_bid_3c_shares=150.0,
        )
        self.assertFalse(ok_ap)
        self.assertEqual(meta_ap.get("reason"), "LP_2A_THIN_BELOW_BID_CUSHION")

        cand_dc = dict(cand_ap, market_id="2965188", yes_token_id="TY_DC", no_token_id="TN_DC", market_liquidity_usd=24000.0)
        hv_dc = SimpleNamespace(dry_run=False, _pos_market_ws=_WS(deep_cushion_books), _ws_books=deep_cushion_books, executor=SimpleNamespace())
        ok_dc, meta_dc = evaluate_v8_lp_2a_entry_books_and_cover_floor(
            hv_dc, cand_dc, now_ts=now_ts, q_shares=20, allow_managed_loss=True, strict_calm_mode=True,
            quote_mode="DUAL_BUY", defensive_behind_l1_ticks=1, min_bid_wall_3c_shares=500.0,
            min_liquidity_hard_usd=3000.0, min_below_bid_3c_shares=150.0,
        )
        self.assertTrue(ok_dc, meta_dc)

        # 4. Phase A1 live supervision: active slot with < 40% below-bid cushion (20sh < 60sh) evacuates INSTANTLY at $0.00 loss!
        cancels = []
        class _Ex:
            def get_collateral_balance(self): return 215.0
            def get_open_orders(self): return []
            def get_order_status(self, oid): return {"id": oid, "status": "LIVE", "size_matched": "0"}
            def cancel_order(self, oid): cancels.append(oid); return {"canceled": [oid]}

        with tempfile.TemporaryDirectory() as td:
            cp = Path(td) / "cands.json"
            cp.write_text(json.dumps({"generated_ts": now_ts, "candidates": []}), encoding="utf-8")
            shared = {
                "strategy_family": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "quote_mode": "DUAL_BUY",
                "lp2a_slot_id": "LP2A_DB_5194710_1",
                "side": "BUY",
                "market_id": "5194710",
                "event_id": "EV_5194710",
                "condition_id": "0x5194710",
                "neg_risk": False,
                "fee_rate": 0.0,
                "fee_exponent": 1.0,
                "tick_size": 0.01,
                "question": "Will median home value in Chicago Metro be $310k-$315k?",
                "slug": "chicago-home-val",
                "posted_shares": 20.0,
                "entry_shares": 20.0,
                "daily_pool_usd": 90.0,
                "rewards_max_spread_cents": 4.5,
                "managed_faml_quoter": True,
                "candle_expiry_ts": now_ts + 30 * 86400.0,
                "entry_ts": now_ts - 300.0,
                "ts": now_ts - 300.0,
                "heartbeat_ts": now_ts,
                "live_maker_anchor_inflight": True,
                "volume_24hr": 100.0,
                "market_liquidity_usd": 4000.0,
                "market_age_hours": 1000.0,
            }
            h_live = SimpleNamespace(
                dry_run=False,
                executor=_Ex(),
                active_positions={},
                pending_entry_intents={
                    "LP2A_DB_5194710_1_YES": {**shared, "token_id": "TY_AP", "outcome": "YES", "bid_px": 0.48, "order_id": "OY1", "notional_usd": 9.60},
                    "LP2A_DB_5194710_1_NO": {**shared, "token_id": "TN_AP", "outcome": "NO", "bid_px": 0.48, "order_id": "ON1", "notional_usd": 9.60},
                },
                closed_positions=[],
                closed_trades=[],
                _riskless_boxes_cfg={
                    "enable_v8_lp_2a_cover_floor_complete_set": True,
                    "v8_lp_2a_quote_mode": "DUAL_BUY",
                    "v8_lp_2a_allow_managed_loss_quoter": True,
                    "v8_lp_2a_managed_min_floor_per_share": -0.008,
                    "v8_lp_2a_strict_calm_mode": True,
                    "v8_lp_2a_block_weather_markets": True,
                    "v8_lp_2a_defensive_behind_l1_ticks": 1,
                    "v8_lp_2a_min_bid_wall_3c_shares": 500.0,
                    "v8_lp_2a_min_below_bid_3c_shares": 150.0,
                    "v8_lp_2a_min_liquidity_hard_usd": 3000.0,
                    "v8_lp_2a_max_concurrent_slots": 8,
                },
                _v8_lp_2a_candidates_path=cp,
                _pos_market_ws=_WS(air_pocket_books),
                _ws_books=air_pocket_books,
                _last_known_collateral=215.0,
                live_bankroll=215.0,
                total_account_equity=215.0,
                max_exposure=250.0,
            )
            res_evac = step_v8_lp_2a_cover_floor_orchestrator(h_live, now_ts=now_ts)
            self.assertEqual(h_live.pending_entry_intents, {}, "Air-pocket slot (<60sh below bid) MUST evacuate immediately!")
            self.assertTrue(
                any(c.get("close_reason") == "DUAL_BUY_CANCELLED_ZERO_LOSS_BELOW_BID_AIR_POCKET" for c in (res_evac.get("closed") or [])),
                f"Expected BELOW_BID_AIR_POCKET evacuation, got {res_evac}",
            )
            cd_ap = float(h_live.__dict__.get("_v8_lp_2a_reentry_cd", {}).get("5194710", 0.0)) - now_ts
            self.assertGreaterEqual(cd_ap, 595.0, f"BELOW_BID_AIR_POCKET MUST apply 600s toxic cooldown, got {cd_ap:.1f}s")

    def test_09_v1281_live_h2h_chess_block_annual_inflation_and_missing_bid_fast_reentry(self) -> None:
        """v12.8.1: Block live H2H matches ('vs.'/'chess'/'draw') & annual inflation, and fast-recover MISSING_BID."""
        import json
        import tempfile
        import time
        from types import SimpleNamespace
        from src.polymarket_research.riskless_protocol_v2_expansion import step_v8_lp_2a_cover_floor_orchestrator

        # 1. Live H2H chess & Brazil Annual Inflation MUST be blocked in strict_calm_mode
        for q, expected_cat in (
            ("Will Gukesh Dommaraju vs. Javokhir Sindarov end in a draw?", "CAT_LIVE_MATCH_H2H"),
            ("Will Team A vs Team B win on penalties?", "CAT_LIVE_MATCH_H2H"),
            ("Will Brazil\u2019s Annual Inflation in 2026 be between 5.00% and 5.49%?", "CAT_MACRO_INFLATION"),
        ):
            blk, rsn, cat = classify_lp2a_catalyst_and_cluster(q, strict_calm_mode=True, block_weather_markets=True)
            self.assertTrue(blk, f"Expected catalyst block for: {q}")
            self.assertEqual(cat, expected_cat, f"Unexpected category for {q}: {rsn}")

        # 2. Core deep-cushion Fortresses MUST remain allowed
        for q_ok in (
            "Will Carlos Alcaraz win the 2027 Australian Open?",
            "Will NVIDIA resume China AI chip shipments by March 31, 2027?",
            "Will Lindsay Clancy be the #1 searched person on Google this year?",
            "Howard Lutnick out as Secretary of Commerce by March 31, 2027?",
            "Will Tesla sell a Cybercab for 30k or less in 2026?",
            "Will the median home value in Miami be between $830,000 and $851,000 on December 31?",
        ):
            blk_ok, rsn_ok, _ = classify_lp2a_catalyst_and_cluster(q_ok, strict_calm_mode=True, block_weather_markets=True)
            self.assertFalse(blk_ok, f"Healthy Fortress MUST NOT be blocked ({rsn_ok}): {q_ok}")

        # 3. Startup missing_bid_db MUST emit DUAL_BUY_CANCELLED_ZERO_LOSS_MISSING_BID with 10s fast cooldown (not 600s FLOOR_BREACH)
        now_ts = time.time()
        deep_books = {
            "TY_MB": {
                "bids": [{"price": "0.35", "size": "1500"}, {"price": "0.34", "size": "2400"}, {"price": "0.33", "size": "4000"}],
                "asks": [{"price": "0.36", "size": "1500"}],
            },
            "TN_MB": {
                "bids": [{"price": "0.64", "size": "1500"}, {"price": "0.63", "size": "2400"}, {"price": "0.62", "size": "4000"}],
                "asks": [{"price": "0.65", "size": "1500"}],
            },
        }

        class _WS:
            def __init__(self, bks):
                self._bks = bks
            def get_book_with_age(self, tok, max_age_sec=30.0):
                return self._bks.get(tok), 0.5

        class _ExMissing:
            is_authenticated = True
            def get_order_status(self, oid):
                return {"id": oid, "status": "CANCELED", "size_matched": "0"}
            def cancel_order(self, oid):
                return {"canceled": [oid]}
            def get_collateral_balance(self):
                return 215.0

        with tempfile.TemporaryDirectory() as td:
            cp = Path(td) / "v8_lp_cover_floor_candidates.json"
            cp.write_text(json.dumps({"candidates": []}), encoding="utf-8")
            shared = {
                "strategy_family": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "quote_mode": "DUAL_BUY",
                "lp2a_slot_id": "LP2A_DB_2965188_MB",
                "side": "BUY",
                "market_id": "2965188",
                "event_id": "715392",
                "condition_id": "0x2965188",
                "neg_risk": True,
                "fee_rate": 0.0,
                "fee_exponent": 1.0,
                "tick_size": 0.01,
                "question": "Will Lindsay Clancy be the #1 searched person on Google this year?",
                "slug": "lindsay-clancy-google",
                "posted_shares": 22.0,
                "entry_shares": 22.0,
                "daily_pool_usd": 179.0,
                "rewards_max_spread_cents": 4.5,
                "managed_faml_quoter": True,
                "candle_expiry_ts": now_ts + 30 * 86400.0,
                "entry_ts": now_ts - 300.0,
                "ts": now_ts - 300.0,
                "heartbeat_ts": now_ts,
                "live_maker_anchor_inflight": True,
                "volume_24hr": 1500.0,
                "market_liquidity_usd": 25000.0,
                "market_age_hours": 1000.0,
            }
            h_mb = SimpleNamespace(
                dry_run=False,
                executor=_ExMissing(),
                active_positions={},
                pending_entry_intents={
                    "LP2A_DB_2965188_MB_YES": {**shared, "token_id": "TY_MB", "outcome": "YES", "bid_px": 0.34, "order_id": "OY_DEAD", "notional_usd": 7.48},
                    "LP2A_DB_2965188_MB_NO": {**shared, "token_id": "TN_MB", "outcome": "NO", "bid_px": 0.63, "order_id": "ON_DEAD", "notional_usd": 13.86},
                },
                closed_positions=[],
                closed_trades=[],
                _riskless_boxes_cfg={
                    "enable_v8_lp_2a_cover_floor_complete_set": True,
                    "v8_lp_2a_quote_mode": "DUAL_BUY",
                    "v8_lp_2a_allow_managed_loss_quoter": True,
                    "v8_lp_2a_managed_min_floor_per_share": -0.008,
                    "v8_lp_2a_strict_calm_mode": True,
                    "v8_lp_2a_block_weather_markets": True,
                    "v8_lp_2a_defensive_behind_l1_ticks": 1,
                    "v8_lp_2a_min_bid_wall_3c_shares": 500.0,
                    "v8_lp_2a_min_below_bid_3c_shares": 150.0,
                    "v8_lp_2a_min_liquidity_hard_usd": 3000.0,
                    "v8_lp_2a_max_concurrent_slots": 8,
                },
                _v8_lp_2a_candidates_path=cp,
                _pos_market_ws=_WS(deep_books),
                _ws_books=deep_books,
                _last_known_collateral=215.0,
                live_bankroll=215.0,
                total_account_equity=215.0,
                max_exposure=250.0,
            )
            res_mb = step_v8_lp_2a_cover_floor_orchestrator(h_mb, now_ts=now_ts)
            self.assertTrue(
                any(c.get("close_reason") == "DUAL_BUY_CANCELLED_ZERO_LOSS_MISSING_BID" for c in (res_mb.get("closed") or [])),
                f"Expected MISSING_BID close_reason (not FLOOR_BREACH), got {res_mb}",
            )
            cd_mb = float(h_mb.__dict__.get("_v8_lp_2a_reentry_cd", {}).get("2965188", 0.0)) - now_ts
            self.assertLessEqual(cd_mb, 15.0, f"MISSING_BID MUST apply fast <=10s cooldown (not 600s), got {cd_mb:.1f}s")

    def test_10_v1282_d007_netanyahu_cross_event_cluster_cap_and_earnings_desc_block(self) -> None:
        """v12.8.2: Enforce D-007 <=15% NAV across cross-event leader duplicates (Netanyahu 2750302+6254929) & earnings desc."""
        import json
        import tempfile
        import time
        from types import SimpleNamespace
        from src.polymarket_research.riskless_protocol_v2_expansion import step_v8_lp_2a_cover_floor_orchestrator

        # 1. Cross-event Netanyahu markets map to the same non-blocking D-007 cluster key
        b1, _, ck1 = classify_lp2a_catalyst_and_cluster(
            "Will Benjamin Netanyahu be the next leader out before 2027?", strict_calm_mode=True, block_weather_markets=True
        )
        b2, _, ck2 = classify_lp2a_catalyst_and_cluster(
            "Netanyahu out by March 31, 2027?", strict_calm_mode=True, block_weather_markets=True
        )
        self.assertFalse(b1)
        self.assertFalse(b2)
        self.assertEqual(ck1, "CAT_LEADER_NETANYAHU")
        self.assertEqual(ck2, "CAT_LEADER_NETANYAHU")

        # 2. Cross-event French presidential candidate brackets share CAT_POLITICS_FRANCE_ELECTION (non-blocking)
        bf1, _, cf1 = classify_lp2a_catalyst_and_cluster(
            "Will Édouard Philippe, but not Gabriel Attal, be on the ballot?",
            strict_calm_mode=True,
            block_weather_markets=True,
        )
        bf2, _, cf2 = classify_lp2a_catalyst_and_cluster(
            "Will neither Gabriel Attal nor Édouard Philippe be on the ballot?",
            strict_calm_mode=True,
            block_weather_markets=True,
        )
        self.assertFalse(bf1)
        self.assertFalse(bf2)
        self.assertEqual(cf1, "CAT_POLITICS_FRANCE_ELECTION")
        self.assertEqual(cf2, "CAT_POLITICS_FRANCE_ELECTION")

        # 3. Phase A1 with two held Netanyahu slots ($21.12 + $21.12 = $42.24 > 15% of $217.21 = $32.58)
        # MUST keep older 2750302 and immediately evacuate newer 6254929 at $0.00 loss!
        now_ts = time.time()
        books = {
            "TY_A": {"bids": [{"price": "0.38", "size": "500"}, {"price": "0.37", "size": "1000"}, {"price": "0.36", "size": "4000"}], "asks": [{"price": "0.39", "size": "500"}]},
            "TN_A": {"bids": [{"price": "0.60", "size": "500"}, {"price": "0.59", "size": "1000"}, {"price": "0.58", "size": "1500"}], "asks": [{"price": "0.61", "size": "500"}]},
            "TY_B": {"bids": [{"price": "0.58", "size": "500"}, {"price": "0.57", "size": "1000"}, {"price": "0.56", "size": "2500"}], "asks": [{"price": "0.59", "size": "500"}]},
            "TN_B": {"bids": [{"price": "0.40", "size": "500"}, {"price": "0.39", "size": "1000"}, {"price": "0.38", "size": "1000"}], "asks": [{"price": "0.41", "size": "500"}]},
        }

        class _WS:
            def get_book_with_age(self, tok, max_age_sec=30.0):
                return books.get(tok), 0.5

        class _Ex:
            is_authenticated = True
            def get_order_status(self, oid):
                return {"id": oid, "status": "LIVE", "size_matched": "0"}
            def cancel_order(self, oid):
                return {"canceled": [oid]}
            def get_collateral_balance(self):
                return 217.21

        with tempfile.TemporaryDirectory() as td:
            cp = Path(td) / "v8_lp_cover_floor_candidates.json"
            cp.write_text(json.dumps({"candidates": []}), encoding="utf-8")
            base_a = {
                "strategy_family": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                "quote_mode": "DUAL_BUY",
                "lp2a_slot_id": "LP2A_DB_2750302_1",
                "side": "BUY",
                "market_id": "2750302",
                "event_id": "EV_2750302",
                "condition_id": "0x2750302",
                "cluster_key": "",
                "neg_risk": True,
                "fee_rate": 0.0,
                "fee_exponent": 1.0,
                "tick_size": 0.01,
                "question": "Will Benjamin Netanyahu be the next leader out before 2027?",
                "slug": "benjamin-netanyahu-next-leader-out",
                "posted_shares": 22.0,
                "entry_shares": 22.0,
                "daily_pool_usd": 23.0,
                "rewards_max_spread_cents": 4.5,
                "managed_faml_quoter": True,
                "candle_expiry_ts": now_ts + 30 * 86400.0,
                "entry_ts": now_ts - 6000.0,
                "ts": now_ts - 6000.0,
                "heartbeat_ts": now_ts,
                "live_maker_anchor_inflight": True,
                "volume_24hr": 1000.0,
                "market_liquidity_usd": 15000.0,
                "market_age_hours": 1000.0,
            }
            base_b = {
                **base_a,
                "lp2a_slot_id": "LP2A_DB_6254929_1",
                "market_id": "6254929",
                "event_id": "EV_6254929",
                "condition_id": "0x6254929",
                "question": "Netanyahu out by March 31, 2027?",
                "slug": "netanyahu-out-by-march-31-2027",
                "daily_pool_usd": 50.0,
                "entry_ts": now_ts - 600.0,
                "ts": now_ts - 600.0,
            }
            h_cl = SimpleNamespace(
                dry_run=False,
                executor=_Ex(),
                active_positions={},
                pending_entry_intents={
                    "LP2A_DB_2750302_1_YES": {**base_a, "token_id": "TY_A", "outcome": "YES", "bid_px": 0.37, "order_id": "OYA", "notional_usd": 8.14},
                    "LP2A_DB_2750302_1_NO": {**base_a, "token_id": "TN_A", "outcome": "NO", "bid_px": 0.59, "order_id": "ONA", "notional_usd": 12.98},
                    "LP2A_DB_6254929_1_YES": {**base_b, "token_id": "TY_B", "outcome": "YES", "bid_px": 0.57, "order_id": "OYB", "notional_usd": 12.54},
                    "LP2A_DB_6254929_1_NO": {**base_b, "token_id": "TN_B", "outcome": "NO", "bid_px": 0.39, "order_id": "ONB", "notional_usd": 8.58},
                },
                closed_positions=[],
                closed_trades=[],
                _riskless_boxes_cfg={
                    "enable_v8_lp_2a_cover_floor_complete_set": True,
                    "v8_lp_2a_quote_mode": "DUAL_BUY",
                    "v8_lp_2a_allow_managed_loss_quoter": True,
                    "v8_lp_2a_managed_min_floor_per_share": -0.008,
                    "v8_lp_2a_strict_calm_mode": True,
                    "v8_lp_2a_block_weather_markets": True,
                    "v8_lp_2a_defensive_behind_l1_ticks": 1,
                    "v8_lp_2a_min_bid_wall_3c_shares": 500.0,
                    "v8_lp_2a_min_below_bid_3c_shares": 150.0,
                    "v8_lp_2a_min_liquidity_hard_usd": 3000.0,
                    "v8_lp_2a_max_cluster_nav_pct": 0.15,
                    "v8_lp_2a_max_concurrent_slots": 8,
                },
                _v8_lp_2a_candidates_path=cp,
                _pos_market_ws=_WS(),
                _ws_books=books,
                _last_known_collateral=217.21,
                live_bankroll=217.21,
                total_account_equity=217.21,
                max_exposure=250.0,
            )
            res_cl = step_v8_lp_2a_cover_floor_orchestrator(h_cl, now_ts=now_ts)
            self.assertIn("LP2A_DB_2750302_1_YES", h_cl.pending_entry_intents, "Older established Netanyahu slot MUST stay")
            self.assertEqual(h_cl.pending_entry_intents["LP2A_DB_2750302_1_YES"]["cluster_key"], "CAT_LEADER_NETANYAHU")
            self.assertNotIn("LP2A_DB_6254929_1_YES", h_cl.pending_entry_intents, "Duplicate Netanyahu slot MUST evacuate!")
            self.assertTrue(
                any(
                    c.get("trade_id") == "LP2A_DB_6254929_1"
                    and c.get("close_reason") == "DUAL_BUY_CANCELLED_ZERO_LOSS_CLUSTER_CAP"
                    for c in (res_cl.get("closed") or [])
                ),
                f"Expected CLUSTER_CAP evacuation of 6254929, got {res_cl}",
            )

    def test_11_v1283_north_korea_missile_boe_central_bank_and_houthis_blocks(self) -> None:
        """v12.8.3: Block North Korea missile tests, BoE/BoJ/RBA central bank rate decisions, Houthis, and 'announces'."""
        for q, expected_cat in (
            ("Will there be exactly 2 North Korea tests in November 2026?", "CAT_NEWS_GEOPOLITICS"),
            ("Will the Bank of England make no change to the Bank Rate at the March meeting?", "CAT_MACRO_CENTRAL_BANK"),
            ("Will the Bank of England increase the Bank Rate by 25 bps at the March meeting?", "CAT_MACRO_CENTRAL_BANK"),
            ("Houthis enter Aden by December 31, 2026?", "CAT_NEWS_GEOPOLITICS"),
            ("US announces end of Iranian blockade by January 31, 2027?", "CAT_NEWS_GEOPOLITICS"),
            ("Company X announces new product by December 31?", "CAT_ANNOUNCEMENT_CLIFF"),
        ):
            blk, rsn, cat = classify_lp2a_catalyst_and_cluster(q, strict_calm_mode=True, block_weather_markets=True)
            self.assertTrue(blk, f"Expected strict_calm block for: {q}")
            self.assertEqual(cat, expected_cat, f"Unexpected category for {q}: {rsn}")
        # Core non-catalyst Fortresses must remain unaffected
        for q_ok in (
            "Will Tesla sell a Cybercab for 30k or less in 2026?",
            "Will NVIDIA resume China AI chip shipments by March 31, 2027?",
            "Will Lindsay Clancy be the #1 searched person on Google this year?",
            "Will neither Gabriel Attal nor Édouard Philippe be on the ballot for the 2027 French presidential election?",
        ):
            blk_ok, rsn_ok, _ = classify_lp2a_catalyst_and_cluster(q_ok, strict_calm_mode=True, block_weather_markets=True)
            self.assertFalse(blk_ok, f"Healthy Fortress MUST NOT be blocked ({rsn_ok}): {q_ok}")

    def test_12_v1284_live_tournament_imminent_election_blackouts_and_d007_clusters(self) -> None:
        """v12.8.4: Block in-progress tournaments (<=14d / Davis Cup) & final-week elections (<=5d), preserve far-dated Fortresses & cluster D-007."""
        # 1. Davis Cup Finals (95.8h live knockout tournament) blocked both with TTE and with rem_tte_sec=None
        blk_dc1, rsn_dc1, _ = classify_lp2a_catalyst_and_cluster(
            "Will Spain win the 2026 Davis Cup Finals?",
            "will-spain-win-the-2026-davis-cup-finals",
            rem_tte_sec=95.8 * 3600.0,
            strict_calm_mode=True,
            block_weather_markets=True,
        )
        self.assertTrue(blk_dc1, f"Live Davis Cup Finals MUST be blocked: {rsn_dc1}")
        blk_dc2, _, _ = classify_lp2a_catalyst_and_cluster(
            "Will Spain win the 2026 Davis Cup Finals?",
            strict_calm_mode=True,
            block_weather_markets=True,
        )
        self.assertTrue(blk_dc2, "Davis Cup Finals MUST be blocked even when rem_tte_sec is None")

        # 2. Far-dated 2027 Australian Open (66d) ALLOWED, but inside 14d (10d) BLOCKED
        blk_ao_far, rsn_ao_far, _ = classify_lp2a_catalyst_and_cluster(
            "Will Carlos Alcaraz win the 2027 Australian Open?",
            rem_tte_sec=66.0 * 86400.0,
            strict_calm_mode=True,
            block_weather_markets=True,
        )
        self.assertFalse(blk_ao_far, f"66d-out Australian Open future MUST stay allowed: {rsn_ao_far}")
        blk_ao_near, _, cat_ao_near = classify_lp2a_catalyst_and_cluster(
            "Will Carlos Alcaraz win the 2027 Australian Open?",
            rem_tte_sec=10.0 * 86400.0,
            strict_calm_mode=True,
            block_weather_markets=True,
        )
        self.assertTrue(blk_ao_near, "10d-out Australian Open (in-progress/imminent) MUST be blocked")
        self.assertEqual(cat_ao_near, "CAT_LIVE_TOURNAMENT")

        # 3. Imminent Taiwan (77h) & Spain (101h) elections BLOCKED (<=5d)
        for q_el, tte_h in (
            ("Will the DPP win the New Taipei and Kaohsiung mayoral elections?", 76.8),
            ("Will the Democratic Progressive Party (DPP) win the most head of local government elections in the 2026 Taiwan local elections?", 77.1),
            ("Will PSOE win the most seats in Navarre in the 2026 Spanish general election?", 101.1),
            ("Will voter turnout be between 68% and 70% in the 2026 Spanish general election?", 101.1),
            ("Will Vox win the Ceuta seat in the 2026 Spanish general election?", 101.1),
        ):
            blk_e, rsn_e, cat_e = classify_lp2a_catalyst_and_cluster(
                q_el, rem_tte_sec=tte_h * 3600.0, strict_calm_mode=True, block_weather_markets=True
            )
            self.assertTrue(blk_e, f"Imminent election ({tte_h}h) MUST be blocked: {q_el} -> {rsn_e}")
            self.assertEqual(cat_e, "CAT_IMMINENT_ELECTION")

        # 4. Far-dated 2027 French Presidential Election (144d) ALLOWED & D-007 clustered
        blk_fr, rsn_fr, ck_fr = classify_lp2a_catalyst_and_cluster(
            "Will David Lisnard win the 2027 French presidential election?",
            rem_tte_sec=144.0 * 86400.0,
            strict_calm_mode=True,
            block_weather_markets=True,
        )
        self.assertFalse(blk_fr, f"Far-dated French election MUST stay allowed: {rsn_fr}")
        self.assertEqual(ck_fr, "CAT_POLITICS_FRANCE_ELECTION")

        # 5. Google Year-in-Search 2026 markets share D-007 cluster CAT_GOOGLE_MOST_SEARCHED (non-blocking)
        blk_g1, _, ck_g1 = classify_lp2a_catalyst_and_cluster(
            "Will Lindsay Clancy be the #1 searched person on Google this year?",
            rem_tte_sec=35.0 * 86400.0,
            strict_calm_mode=True,
            block_weather_markets=True,
        )
        blk_g2, _, ck_g2 = classify_lp2a_catalyst_and_cluster(
            "Will Erling Haaland rank in Google’s Top 5 Most Searched People of 2026?",
            rem_tte_sec=35.0 * 86400.0,
            strict_calm_mode=True,
            block_weather_markets=True,
        )
        self.assertFalse(blk_g1)
        self.assertFalse(blk_g2)
        self.assertEqual(ck_g1, "CAT_GOOGLE_MOST_SEARCHED")
        self.assertEqual(ck_g2, "CAT_GOOGLE_MOST_SEARCHED")

    def test_13_v1286_repeat_toxic_evac_exponential_backoff_no_listed_leader_block_and_revenue_clusters(self) -> None:
        """v12.8.6: Block 'no listed leader', cluster Anthropic Q4 revenue / General Mills, and escalate repeat toxic evacuations (600s->1800s->3600s)."""
        # 1. 'no listed leader' (mkt=2750319 union leader-out basket) blocked under strict_calm_mode
        blk_nl, rsn_nl, cat_nl = classify_lp2a_catalyst_and_cluster(
            "Will no listed leader be out before 2027?",
            strict_calm_mode=True,
            block_weather_markets=True,
        )
        self.assertTrue(blk_nl, f"Expected strict_calm block for 'no listed leader', got {rsn_nl}")
        self.assertEqual(cat_nl, "CAT_NEWS_GEOPOLITICS")

        # 2. Separate Anthropic Q4 revenue brackets share CAT_REVENUE_ANTHROPIC (non-blocking)
        for q_ant in (
            "Will Anthropic (ANT) Q4 revenue be above $20.5B?",
            "Will Anthropic (ANT) Q4 revenue be above $21.5B?",
            "Will Anthropic (ANT) Q4 revenue be above $22B?",
        ):
            blk_a, _, ck_a = classify_lp2a_catalyst_and_cluster(q_ant, strict_calm_mode=True, block_weather_markets=True)
            self.assertFalse(blk_a)
            self.assertEqual(ck_a, "CAT_REVENUE_ANTHROPIC")

        # 3. General Mills & Kroger Q2/Q3 brackets share company cluster (non-blocking)
        blk_gm, _, ck_gm = classify_lp2a_catalyst_and_cluster(
            "Will General Mills Q2 organic net sales growth be between 0% and 1.5%?",
            strict_calm_mode=True,
            block_weather_markets=True,
        )
        self.assertFalse(blk_gm)
        self.assertEqual(ck_gm, "CAT_EARNINGS_GENERAL_MILLS")

        # 4. Repeat toxic DUAL_BUY evacuations escalate cooldown 600s -> 1800s -> 3600s
        from types import SimpleNamespace
        from src.polymarket_research.riskless_protocol_v2_expansion import step_v8_lp_2a_cover_floor_orchestrator
        with tempfile.TemporaryDirectory() as td:
            cp = Path(td) / "cands.json"
            cp.write_text(json.dumps({"candidates": []}), encoding="utf-8")
            t0 = 1_795_680_000.0
            books = {
                "TY_BO": {
                    "_ws_ts": t0,
                    "bids": [{"price": "0.50", "size": "200"}, {"price": "0.49", "size": "22"}],
                    "asks": [{"price": "0.51", "size": "200"}],
                },
                "TN_BO": {
                    "_ws_ts": t0,
                    "bids": [{"price": "0.49", "size": "200"}, {"price": "0.48", "size": "22"}, {"price": "0.47", "size": "500"}],
                    "asks": [{"price": "0.50", "size": "200"}],
                },
            }

            class _WS:
                def get_book(self, tid: str, max_age_sec: float = 120.0):
                    return books.get(tid)

            ex = SimpleNamespace(
                dry_run=False,
                get_order_fill_summary=lambda oid, **kw: {"matched": 0.0, "status": "LIVE"},
                cancel_order=lambda oid: {"success": True},
                get_open_orders=lambda: [{"id": "OY_BO", "status": "LIVE"}, {"id": "ON_BO", "status": "LIVE"}],
            )
            h_bo = SimpleNamespace(
                dry_run=False,
                executor=ex,
                active_positions={},
                pending_entry_intents={},
                closed_positions=[],
                closed_trades=[],
                _riskless_boxes_cfg={
                    "enable_v8_lp_2a_cover_floor_complete_set": True,
                    "v8_lp_2a_quote_mode": "DUAL_BUY",
                    "v8_lp_2a_allow_managed_loss_quoter": True,
                    "v8_lp_2a_managed_min_floor_per_share": -0.008,
                    "v8_lp_2a_strict_calm_mode": True,
                    "v8_lp_2a_block_weather_markets": True,
                    "v8_lp_2a_defensive_behind_l1_ticks": 1,
                    "v8_lp_2a_min_bid_wall_3c_shares": 200.0,
                    "v8_lp_2a_min_below_bid_3c_shares": 150.0,
                    "v8_lp_2a_max_concurrent_slots": 8,
                },
                _v8_lp_2a_candidates_path=cp,
                _pos_market_ws=_WS(),
                _ws_books=books,
                _last_known_collateral=220.0,
                live_bankroll=220.0,
                total_account_equity=220.0,
                max_exposure=250.0,
            )
            expected_cds = [600.0, 1800.0, 3600.0]
            for idx, exp_cd in enumerate(expected_cds):
                t_i = t0 + idx * 100.0
                books["TY_BO"]["_ws_ts"] = t_i
                books["TN_BO"]["_ws_ts"] = t_i
                shared = {
                    "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                    "lp2a_slot_id": f"LP2A_DB_999001_{idx}",
                    "quote_mode": "DUAL_BUY",
                    "market_id": "999001",
                    "event_id": "EV_999001",
                    "condition_id": "0x999001",
                    "posted_shares": 22.0,
                    "entry_shares": 22.0,
                    "fee_rate": 0.0,
                    "fee_exponent": 1.0,
                    "managed_faml_quoter": True,
                    "live_maker_anchor_inflight": True,
                    "ts": t_i - 60.0,
                    "heartbeat_ts": t_i - 5.0,
                    "candle_expiry_ts": t_i + 86400.0 * 30.0,
                    "question": "Will Calm Event X happen in 2026?",
                    "slug": "calm-event-x-2026",
                    "daily_pool_usd": 40.0,
                    "rewards_max_spread_cents": 4.5,
                    "neg_risk": False,
                    "tick_size": 0.01,
                }
                h_bo.pending_entry_intents = {
                    f"LP2A_DB_999001_{idx}_YES": {**shared, "token_id": "TY_BO", "outcome": "YES", "bid_px": 0.49, "order_id": "OY_BO", "notional_usd": 10.78},
                    f"LP2A_DB_999001_{idx}_NO": {**shared, "token_id": "TN_BO", "outcome": "NO", "bid_px": 0.48, "order_id": "ON_BO", "notional_usd": 10.56},
                }
                step_v8_lp_2a_cover_floor_orchestrator(h_bo, now_ts=t_i)
                got_cd = float(h_bo.__dict__["_v8_lp_2a_reentry_cd"]["999001"]) - t_i
                self.assertAlmostEqual(got_cd, exp_cd, delta=1.0, msg=f"Evac #{idx+1} expected {exp_cd}s cd, got {got_cd}s")

    def test_14_v1287_falling_knife_step_back_breaker_cluster_loss_cooldown_and_sa_cluster(self) -> None:
        """
        v12.8.7 regression:
          1. South African inflation markets cluster under CAT_INFLATION_SOUTH_AFRICA (non-blocking D-007 cap).
          2. First gentle 1c DEFENSIVE STEP-BACK succeeds and records timestamp; a 2nd front-exposure inside
             15m (falling-knife waterfall like mkt=7360794 at 13:21 UTC) evacuates at $0.00 loss with
             DUAL_BUY_CANCELLED_ZERO_LOSS_RAPID_DRIFT_STEP_BACK instead of chasing down into a fill.
          3. Live loss unwinds set escalating cluster-wide cooldowns (30m -> 2h -> 6h) in
             `_v8_lp_2a_cluster_reentry_cd`, blocking immediate sibling-strike entry during an active sell-off.
        """
        from types import SimpleNamespace
        from src.polymarket_research.riskless_protocol_v2_expansion import step_v8_lp_2a_cover_floor_orchestrator

        # 1. South African inflation D-007 cluster (non-blocking)
        blk_sa, _, ck_sa = classify_lp2a_catalyst_and_cluster(
            "Will South African inflation be between 4.7% and 5.0% in 2026?",
            "will-south-african-inflation-be-between-47-and-50-in-2026",
            rem_tte_sec=55.0 * 86400.0,
            strict_calm_mode=True,
        )
        self.assertFalse(blk_sa)
        self.assertEqual(ck_sa, "CAT_INFLATION_SOUTH_AFRICA")

        # 2. Falling-knife defensive step-back breaker (using canonical _DummyHarvester/_FakeDualBuyExecutor)
        from tests.test_v112_lp_rewards_maximization import _DummyHarvester, _FakeDualBuyExecutor
        from tests.test_v116_quad_step_in_and_recenter import _seed_dual_buy_slot

        t0 = 1_795_700_000.0
        cfg_fk = {
            "enable_v8_lp_2a_cover_floor_complete_set": True,
            "v8_lp_2a_quote_mode": "DUAL_BUY",
            "v8_lp_2a_allow_managed_loss_quoter": True,
            "v8_lp_2a_managed_min_floor_per_share": -0.008,
            "v8_lp_2a_strict_calm_mode": True,
            "v8_lp_2a_block_weather_markets": True,
            "v8_lp_2a_defensive_behind_l1_ticks": 1,
            "v8_lp_2a_front_exposed_wait_sec": 3.0,
            "v8_lp_2a_min_bid_wall_3c_shares": 200.0,
            "v8_lp_2a_min_below_bid_3c_shares": 150.0,
            "v8_lp_2a_enable_tight_qmin_offset": True,
            "v8_lp_2a_enable_in_place_repeg": True,
            "v8_lp_2a_enable_quad_recenter": False,
            "v8_lp_2a_max_concurrent_slots": 4,
        }
        books_step1 = {
            "Y_DB": {
                "best_bid": 0.65, "best_ask": 0.66, "tick_size": 0.01, "_ws_ts": t0, "ts": t0,
                "bids": [
                    {"price": 0.65, "size": 322.0}, {"price": 0.64, "size": 500.0},
                    {"price": 0.63, "size": 500.0}, {"price": 0.62, "size": 500.0}, {"price": 0.61, "size": 500.0},
                ],
                "asks": [{"price": 0.66, "size": 500.0}],
            },
            "N_DB": {
                "best_bid": 0.34, "best_ask": 0.35, "tick_size": 0.01, "_ws_ts": t0, "ts": t0,
                "bids": [
                    {"price": 0.34, "size": 500.0}, {"price": 0.33, "size": 500.0},
                    {"price": 0.32, "size": 522.0}, {"price": 0.31, "size": 500.0}, {"price": 0.30, "size": 500.0},
                ],
                "asks": [{"price": 0.35, "size": 500.0}],
            },
        }
        ex_fk = _FakeDualBuyExecutor(collat=220.0, rl_defer=True)
        h_fk = _DummyHarvester(ex_fk, cfg=cfg_fk, cands=[], books=books_step1, now_ts=t0)
        h_fk.dry_run = False
        _seed_dual_buy_slot(h_fk, ex_fk, now_f=t0, b_yes=0.65, b_no=0.32, q_sh=22.0, pool=400.0, max_sp_c=4.5)
        try:
            # T+0: starts 3s front-exposure timer
            step_v8_lp_2a_cover_floor_orchestrator(h_fk, now_ts=t0)
            # T+4s: 1st gentle 1c drop -> performs ONE defensive step-back (0.65->0.64, 0.32->0.33) and records ts!
            for bk in h_fk._ws_books.values():
                bk["_ws_ts"] = t0 + 4.0
                bk["ts"] = t0 + 4.0
            step_v8_lp_2a_cover_floor_orchestrator(h_fk, now_ts=t0 + 4.0)
            self.assertEqual(len(ex_fk.entry_batch_calls), 1, "First gentle 1c drop must perform 1 defensive step-back")
            it_y_after = h_fk.pending_entry_intents["LP2A_DB_TEST1_YES"]
            self.assertAlmostEqual(float(it_y_after["bid_px"]), 0.64, places=4)
            self.assertEqual(len(it_y_after.get("_lp2a_step_back_ts_hist") or []), 1)

            # T+34s (30s later, <=900s): falling knife drops another 1c -> 0.64 is front-exposed!
            # MUST evacuate at $0.00 loss (DUAL_BUY_CANCELLED_ZERO_LOSS_RAPID_DRIFT_STEP_BACK) instead of chasing to 0.63!
            t1 = t0 + 34.0
            h_fk._ws_books["Y_DB"].update({
                "best_bid": 0.64, "best_ask": 0.65, "tick_size": 0.01, "_ws_ts": t1, "ts": t1,
                "bids": [
                    {"price": 0.64, "size": 322.0}, {"price": 0.63, "size": 500.0},
                    {"price": 0.62, "size": 500.0}, {"price": 0.61, "size": 500.0}, {"price": 0.60, "size": 500.0},
                ],
                "asks": [{"price": 0.65, "size": 500.0}],
            })
            h_fk._ws_books["N_DB"].update({
                "best_bid": 0.35, "best_ask": 0.36, "tick_size": 0.01, "_ws_ts": t1, "ts": t1,
                "bids": [
                    {"price": 0.35, "size": 500.0}, {"price": 0.34, "size": 500.0},
                    {"price": 0.33, "size": 522.0}, {"price": 0.32, "size": 500.0}, {"price": 0.31, "size": 500.0},
                ],
                "asks": [{"price": 0.36, "size": 500.0}],
            })
            it_y_after.pop("_latest_yes_book", None)
            it_y_after.pop("_latest_no_book", None)
            step_v8_lp_2a_cover_floor_orchestrator(h_fk, now_ts=t1)
            for bk in h_fk._ws_books.values():
                bk["_ws_ts"] = t1 + 4.0
                bk["ts"] = t1 + 4.0
            res2 = step_v8_lp_2a_cover_floor_orchestrator(h_fk, now_ts=t1 + 4.0)
            self.assertEqual(len(ex_fk.entry_batch_calls), 1, "Second step-back inside 15m MUST NOT re-post into falling knife")
            self.assertEqual(h_fk.pending_entry_intents, {}, "Falling knife must evacuate at $0.00 loss")
            closed2 = res2.get("closed") or res2.get("closed_actions") or []
            self.assertTrue(
                any(c.get("close_reason") == "DUAL_BUY_CANCELLED_ZERO_LOSS_RAPID_DRIFT_STEP_BACK" for c in closed2),
                f"Expected RAPID_DRIFT_STEP_BACK evacuation, got {closed2}",
            )
            self.assertGreaterEqual(float(h_fk.__dict__["_v8_lp_2a_reentry_cd"]["MKT_DB_1"]) - (t1 + 4.0), 599.0)
        finally:
            h_fk.cleanup()

        # 3. Cluster-wide loss cooldown blocks immediate sibling-strike entry (30m -> 2h -> 6h)
        sibling_cand = {
            "market_id": "7360808",
            "event_id": "EV_ANT_Q4",
            "condition_id": "0x7360808",
            "yes_token_id": "TY_SIB",
            "no_token_id": "TN_SIB",
            "mode": "LP_2A_COVER_FLOOR_COMPLETE_SET",
            "opportunity_class": "CLASS_C",
            "managed_faml_quoter": True,
            "daily_pool_usd": 400.0,
            "rewards_min_size": 20.0,
            "our_quote_shares": 22.0,
            "rewards_max_spread_cents": 4.5,
            "question": "Will Anthropic (ANT) Q4 revenue be above $22.5B?",
            "slug": "will-anthropic-ant-q4-revenue-be-above-225b",
            "end_ts": t0 + 86400.0 * 90.0,
            "volume_24hr": 1000.0,
            "market_liquidity_usd": 12000.0,
            "market_age_hours": 100.0,
        }
        sib_books = {
            "TY_SIB": {
                "best_bid": 0.33, "best_ask": 0.34, "tick_size": 0.01, "_ws_ts": t0, "ts": t0,
                "bids": [{"price": 0.33, "size": 1500.0}, {"price": 0.32, "size": 800.0}, {"price": 0.31, "size": 800.0}, {"price": 0.30, "size": 800.0}],
                "asks": [{"price": 0.34, "size": 1500.0}],
            },
            "TN_SIB": {
                "best_bid": 0.66, "best_ask": 0.67, "tick_size": 0.01, "_ws_ts": t0, "ts": t0,
                "bids": [{"price": 0.66, "size": 1500.0}, {"price": 0.65, "size": 800.0}, {"price": 0.64, "size": 800.0}, {"price": 0.63, "size": 800.0}],
                "asks": [{"price": 0.67, "size": 1500.0}],
            },
            "TY_LOSS": {
                "best_bid": 0.615, "best_ask": 0.625, "tick_size": 0.01, "_ws_ts": t0, "ts": t0,
                "bids": [{"price": 0.615, "size": 500.0}],
                "asks": [{"price": 0.625, "size": 500.0}],
            },
            "TN_LOSS": {
                "best_bid": 0.375, "best_ask": 0.385, "tick_size": 0.01, "_ws_ts": t0, "ts": t0,
                "bids": [{"price": 0.375, "size": 500.0}],
                "asks": [{"price": 0.385, "size": 500.0}],
            },
        }

        class _ExCL(_FakeDualBuyExecutor):
            def get_conditional_token_balance(self, tok):
                return 22.0 if tok == "TY_LOSS" else 0.0

            def execute_unwind_order(self, token_id, size=0.0, side="SELL", min_price=0.0, **kwargs):
                sh_u = float(size or kwargs.get("shares") or 22.0)
                return {
                    "matched_size": sh_u,
                    "filled_shares": sh_u,
                    "proceeds_usd": round(sh_u * 0.615, 4),
                    "net_proceeds_usd": round(sh_u * 0.615, 4),
                    "status": "MATCHED",
                }

        ex_cl = _ExCL(collat=220.0, rl_defer=True)
        h_cl = _DummyHarvester(ex_cl, cfg=cfg_fk, cands=[sibling_cand], books=sib_books, now_ts=t0)
        h_cl.dry_run = False
        try:
            for loss_idx, exp_cl_cd in enumerate((1800.0, 7200.0, 21600.0)):
                ti = t0 + loss_idx * 10.0
                for b in h_cl._ws_books.values():
                    b["_ws_ts"] = ti
                    b["ts"] = ti
                h_cl.active_positions = {
                    f"LP2A_DB_7360794_{loss_idx}": {
                        "trade_id": f"LP2A_DB_7360794_{loss_idx}",
                        "box_id": f"LP2A_DB_7360794_{loss_idx}",
                        "box_type": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "sleeve": "LP_2A_COVER_FLOOR_COMPLETE_SET",
                        "quote_mode": "DUAL_BUY",
                        "market_id": f"736079{loss_idx}",
                        "event_id": "EV_ANT_Q4",
                        "condition_id": f"0x736079{loss_idx}",
                        "token_id": "TY_LOSS",
                        "yes_token_id": "TY_LOSS",
                        "no_token_id": "TN_LOSS",
                        "held_yes_shares": 22.0,
                        "held_no_shares": 0.0,
                        "entry_shares": 22.0,
                        "entry_cost_usd": 13.86,
                        "notional_usd": 13.86,
                        "remaining_cost_basis": 13.86,
                        "bid_yes_px": 0.63,
                        "bid_no_px": 0.34,
                        "question": "Will Anthropic (ANT) Q4 revenue be above $21B?",
                        "slug": "will-anthropic-ant-q4-revenue-be-above-21b",
                        "cluster_key": "CAT_REVENUE_ANTHROPIC",
                        "managed_faml_quoter": True,
                        "candle_expiry_ts": ti + 86400.0 * 90.0,
                        "entry_ts": ti - 30.0,
                    }
                }
                step_v8_lp_2a_cover_floor_orchestrator(h_cl, now_ts=ti)
                got_cl_cd = float(h_cl.__dict__["_v8_lp_2a_cluster_reentry_cd"]["CAT_REVENUE_ANTHROPIC"]) - ti
                self.assertAlmostEqual(got_cl_cd, exp_cl_cd, delta=1.0, msg=f"Cluster loss #{loss_idx+1} expected {exp_cl_cd}s")
            self.assertEqual(len(ex_cl.entry_batch_calls), 0, "Sibling strike 7360808 MUST NOT enter during CAT_REVENUE_ANTHROPIC cluster cooldown")
        finally:
            h_cl.cleanup()


if __name__ == "__main__":
    unittest.main()
