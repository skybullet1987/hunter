"""PCL-046 Track 3 unit tests: Volume/flow-aware BOND1 dynamic queue cap, cross-source
MKT_SLL_CD cooldown & $0.999-wall / zero-ask stalker backoff, alpha124 post-liveness
spin-loop elimination, full_throttle dispute-risk cap parity, SP2 10s unreachable-$0.999
fast-release bonus, and governance/PermissionGate invariants.
"""

from __future__ import annotations

import sys as _sys
from pathlib import Path as _Path

_REPO_ROOT_ISO = str(_Path(__file__).resolve().parents[1])
if _REPO_ROOT_ISO not in _sys.path:
    _sys.path.insert(0, _REPO_ROOT_ISO)
import tests  # noqa: F401

import asyncio
import json
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

from src.paa_os.permissions import PermissionGate
from src.polymarket_research.alpha_124_shadow_daemon import Alpha124ShadowDaemon
from src.polymarket_research.full_throttle_pipeline import (
    HarvesterCandidateBridge,
    InstrumentOrderBook,
    _UMA_VERIFIED_ADAPTERS,
)
from src.polymarket_research.holistic_strategy_governance import (
    DEFAULT_HOLISTIC_CONFIG,
    _deep_merge_validated,
)
from src.polymarket_research.polymarket_live_harvester import PolymarketLiveHarvester
from src.polymarket_research.riskless_protocol_v2_expansion import (
    check_ws_precheck_dust_outbid_impl,
    eval_sll_fresh_book_and_peg,
    eval_sll_live_book_poll,
    prepare_sll_stalk_guard,
    record_sll_exit_cooldown,
    resolve_sll_effective_join_queue_cap_usd,
)


class TestTrack3Bond1QueueAndWallChurn(unittest.TestCase):
    def test_dynamic_bond1_queue_cap_liquid_vs_illiquid(self) -> None:
        rb = {
            "bond1_max_join_queue_usd": 350.0,
            "bond1_short_tte_max_join_l1_usd": 750.0,
            "bond1_liquid_max_join_queue_usd": 1200.0,
        }
        # Liquid books that MUST pass:
        cap_7446382 = resolve_sll_effective_join_queue_cap_usd(
            "BOND1_UMA_RESOLUTION_CARRY", rb, volume_24h_usd=43370.0, rem_tte_sec=1548.0
        )
        self.assertGreaterEqual(cap_7446382, 458.8)
        self.assertAlmostEqual(cap_7446382, 1200.0, places=2)

        cap_7398896 = resolve_sll_effective_join_queue_cap_usd(
            "BOND1_UMA_RESOLUTION_CARRY", rb, volume_24h_usd=4526.0, rem_tte_sec=3600.0
        )
        self.assertGreater(cap_7398896, 498.0)
        self.assertAlmostEqual(cap_7398896, 543.12, places=2)

        cap_7468896 = resolve_sll_effective_join_queue_cap_usd(
            "B2_BARRIER_NO_LOCK", rb, total_volume_usd=71281.0, abundant_idle_cash=True
        )
        self.assertGreater(cap_7468896, 965.0)
        self.assertAlmostEqual(cap_7468896, round(71281.0 * 0.5 * 0.03, 2), places=2)

        # Illiquid / wall / unknown-volume books that MUST remain blocked:
        for desc, slv, v24, vtot, q_usd in [
            ("7501727", "BOND1_UMA_RESOLUTION_CARRY", 100.0, 100.0, 736.8),
            ("7493861", "BOND1_UMA_RESOLUTION_CARRY", 310.0, 310.0, 489.6),
            ("7521656", "BOND1_UMA_RESOLUTION_CARRY", 0.0, 0.0, 508.4),
            ("7487066", "BOND2_MOOV2_WHITELIST_FINAL_HOUR_CARRY", 33422.0, 33422.0, 5005.2),
            ("unknown", "BOND1_UMA_RESOLUTION_CARRY", None, None, 400.0),
        ]:
            cap_v = resolve_sll_effective_join_queue_cap_usd(
                slv, rb, volume_24h_usd=v24, total_volume_usd=vtot, ask_depth_usd=0.0, rem_tte_sec=1800.0
            )
            self.assertLess(cap_v, q_usd, f"{desc} must stay blocked: cap={cap_v}, Q={q_usd}")

        # Non-whitelisted sleeve (SP2) stays at base 350.0
        self.assertAlmostEqual(
            resolve_sll_effective_join_queue_cap_usd("SP2_NBA_ENDGAME_LOCK", rb, volume_24h_usd=50000.0, rem_tte_sec=600.0),
            350.0,
            places=2,
        )

    def test_cross_source_market_cooldown_blocks_alpha124_ft_pingpong(self) -> None:
        now = time.time()
        with tempfile.TemporaryDirectory() as tmpd:
            hv = PolymarketLiveHarvester(dry_run=True)
            hv.state_path = Path(tmpd) / "st.json"
            hv.dry_run = False
            hv._startup_reconciled = True
            hv.executor.client = types.SimpleNamespace()

            # Simulate FT_BOND1_SLL_MKR_7528942_982759920404 releasing buried -> sets MKT:7528942 + MKT_SLL_CD:7528942
            cd_ft = record_sll_exit_cooldown(
                hv,
                "FT_BOND1_SLL_MKR_7528942_982759920404",
                True,
                False,
                False,
                1,
                now,
                market_id="7528942",
                buried_reason="outbid at $0.9970",
                ask_depth_usd=0.0,
            )
            self.assertGreaterEqual(cd_ft, 180.0)
            hv.__dict__.setdefault("_d1_retry_cooldown_until", {})["MKT_SLL_CD:7528942"] = now + cd_ft
            self.assertIn("MKT:7528942", hv._sll_stalk_strikes)

            # alpha124 candidate with DIFFERENT dedupe_key MUST be blocked by MKT_SLL_CD:7528942!
            a124_cand = {
                "box_id": "MKR_LOCK1_LIVE_CS_7528942",
                "dedupe_key": "BOND1_MKR_7528942",
                "pair_dedupe_key": "BOND1_7528942",
                "box_type": "SINGLE_LEG_MAKER_LOCK",
                "sleeve_source": "BOND1_UMA_RESOLUTION_CARRY",
                "asset": "SPORTS",
                "leg_a_market_id": "7528942",
                "leg_a_condition_id": "0x7528942",
                "leg_a_token_id": "tok_win_7528942",
                "leg_a_opp_token_id": "tok_opp_7528942",
                "leg_a_side": "YES",
                "expiry_ts": now + 3600.0,
                "ts_unix": now,
            }
            res = asyncio.run(hv.maybe_execute_graduated_single_leg_maker_lock(a124_cand))
            self.assertFalse(res["executed"])
            self.assertEqual(res["reason"], "ALREADY_SEEN_OR_COOLDOWN")

            # prepare_sll_stalk_guard reads shared MKT:7528942 strike even for alpha124's fresh dedupe_key
            cand_guard = {"sleeve_source": "BOND1_UMA_RESOLUTION_CARRY", "leg_a_market_id": "7528942", "expiry_ts": now + 1800.0}
            eff_b = prepare_sll_stalk_guard(hv, "BOND1_MKR_7528942", cand_guard, 0, 5.0, 3, 45.0, now + 10.0)
            self.assertTrue(cand_guard.get("_stalk_capped_active"))
            self.assertLessEqual(eff_b, 30.0)

            # WS precheck dust outbid writes MKT_SLL_CD:7528942 (300s for >=$250 $0.999 wall)
            retry_cd = {}
            hv._pos_market_ws = types.SimpleNamespace(
                get_l1_bbo=lambda tok, max_age_sec=1.5: None,
                get_book=lambda tok, max_age_sec=1.5: {"bids": [{"price": "0.999", "size": "400"}]},
            )
            rej = check_ws_precheck_dust_outbid_impl(
                hv, a124_cand, "tok_win_7528942", "BOND1_UMA_RESOLUTION_CARRY", "BOND1_MKR_7528942", retry_cd, {}, now
            )
            self.assertIsNotNone(rej)
            self.assertAlmostEqual(retry_cd["MKT_SLL_CD:7528942"] - now, 300.0, places=2)

            # eval_sll_fresh_book_and_peg returns 300.0s cooldown on >=$250 $0.999 wall
            veto_w, cd_w, _, _, _ = eval_sll_fresh_book_and_peg(
                {"bids": [{"price": "0.999", "size": "350"}], "asks": []},
                {"bids": [{"price": "0.001", "size": "50"}], "asks": []},
                {"sleeve_source": "BOND1_UMA_RESOLUTION_CARRY", "p_model": 1.0, "min_maker_edge": 0.004},
                0.996,
                0.940,
                0.996,
                0.008,
                20.0,
                0.001,
                True,
                True,
                False,
                False,
                0,
                350.0,
            )
            self.assertTrue(str(veto_w).startswith("BOND1_OUTBID_ABOVE_CAP:"))
            self.assertAlmostEqual(cd_w, 300.0, places=2)

    def test_congested_0999_wall_and_zero_ask_stalker_backoff(self) -> None:
        now = 1_800_000_000.0
        # 1) $0.999 wall backoff: 300 -> 600 -> 1200 -> 1800
        h_wall = types.SimpleNamespace()
        cds_wall = [
            record_sll_exit_cooldown(
                h_wall, f"DK_{i}", True, False, False, 0, now + i * 60.0,
                market_id="7528942", buried_reason="v8_CONGESTED_0999_WALL:size=350.0", ask_depth_usd=50.0,
            )
            for i in range(4)
        ]
        self.assertEqual(cds_wall, [300.0, 600.0, 1200.0, 1800.0])

        # 2) Zero-ask stalker backoff: strike 1=45, strike 2=180, strike 3=900, strike 4=1800, strike 5=3600
        h_za = types.SimpleNamespace()
        cds_za = [
            record_sll_exit_cooldown(
                h_za, f"SRC_{i}", True, False, False, 0, now + i * 60.0,
                market_id="7528942", buried_reason="outbid at $0.9970 (posted $0.9960) >= 30s", ask_depth_usd=0.0,
            )
            for i in range(5)
        ]
        self.assertEqual(cds_za, [45.0, 180.0, 900.0, 1800.0, 3600.0])

        # 3) Legacy 7-positional-arg backward compatibility (exact test_v560 sequence)
        h_leg = types.SimpleNamespace()
        self.assertAlmostEqual(record_sll_exit_cooldown(h_leg, "BOND1_ONCE", True, False, False, 0, now), 45.0, places=2)
        self.assertAlmostEqual(record_sll_exit_cooldown(h_leg, "BOND1_MKR_6698646", True, False, False, 1, now), 180.0, places=2)
        self.assertAlmostEqual(record_sll_exit_cooldown(h_leg, "BOND1_MKR_6698646", True, False, False, 0, now + 200.0), 360.0, places=2)
        self.assertAlmostEqual(record_sll_exit_cooldown(h_leg, "BOND1_MKR_6698646", True, False, False, 0, now + 600.0), 720.0, places=2)
        self.assertAlmostEqual(record_sll_exit_cooldown(h_leg, "BOND1_MKR_6698646", True, False, False, 0, now + 1350.0), 720.0, places=2)
        self.assertAlmostEqual(record_sll_exit_cooldown(h_leg, "BOND1_MKR_6698646", True, False, False, 0, now + 3300.0), 45.0, places=2)

        # 4) SP2 bonus: unreachable $0.999 final-buzzer releases in 10s instead of 45s (while partial-fill keeps 120s)
        sp2_cand = {"sleeve_source": "SP2_NBA_ENDGAME_LOCK", "p_model": 0.999, "min_maker_edge": 0.005}
        bk_win_999 = {"bids": [{"price": "0.999", "size": "500"}], "asks": []}
        bk_opp_001 = {"bids": [{"price": "0.001", "size": "500"}], "asks": []}
        t0 = time.monotonic() - 12.0
        act_sp2, _, _, msg_sp2 = eval_sll_live_book_poll(
            bk_opp_001, bk_win_999, sp2_cand, 0.990, 0.940, 0.994, 0.020, 0.001, True, False, 0, 350.0, 45.0, now + 600.0, t0
        )
        self.assertEqual(act_sp2, "BURIED", msg_sp2)
        self.assertIn("10s", msg_sp2)

        # Partial fill SP2 keeps 120s hold
        sp2_pf = {**sp2_cand, "_matched_notional_usd": 5.0}
        act_pf, _, _, _ = eval_sll_live_book_poll(
            bk_opp_001, bk_win_999, sp2_pf, 0.990, 0.940, 0.994, 0.020, 0.001, True, False, 0, 350.0, 45.0, now + 600.0, t0
        )
        self.assertNotEqual(act_pf, "BURIED")

    def test_alpha124_skips_shadow_maker_repost_after_uma_liveness_expired(self) -> None:
        now = time.time()
        d = Alpha124ShadowDaemon.__new__(Alpha124ShadowDaemon)
        d.single_scan = False
        d.riskless_bridge_only = True
        d.last_uma_discovery_ts = now
        d.live_nba_board = []
        d.nba_boxscore_cache = {}
        d.entered_keys = set()
        d.inflight_keys = set()
        d.positions = {}
        d.pending_maker_orders = {}
        d.uma_proposed_markets = {
            "7528942": {
                "id": "7528942",
                "conditionId": "0x7528942",
                "question": "Map 1 Rounds Handicap: Vitality (-6.5) vs G2 (+6.5)",
                "description": "Resolves based on official HLTV score. If a walkover or forfeit occurs, market resolves 50-50.",
                "clobTokenIds": '["tok_w", "tok_l"]',
                "outcomes": '["Vitality", "G2"]',
                "umaResolutionStatus": "proposed",
                "volume24hr": 315.0,
                "volumeNum": 315.0,
                "negRisk": False,
            }
        }
        d.uma_onchain_cache = {
            "7528942": (
                now,
                {
                    "verified": True,
                    "ok": True,
                    "win_index": 0,
                    "win_token": "tok_w",
                    "lose_token": "tok_l",
                    "win_label": "YES",
                    "win_outcome_name": "Vitality",
                    "domain": "ESPORTS",
                    "oo_state": "Proposed",
                    "proposer": "0x1",
                    "expiration_ts": now - 600.0,
                    "rem_challenge_sec": 0.0,
                    "proposal_age_sec": 8000.0,
                    "fee_rate": 0.0,
                    "fee_exponent": 1.0,
                },
            )
        }
        d.uma_verify_cache = d.uma_onchain_cache
        cur_bid = [0.995]

        async def _fake_fetch_books(toks, timeout=3.0):
            return {
                "tok_w": {"bids": [{"price": f"{cur_bid[0]:.3f}", "size": "235"}], "asks": []},
                "tok_l": {"bids": [{"price": "0.001", "size": "50"}], "asks": [{"price": "0.005", "size": "50"}]},
            }

        d.fetch_books_batch = _fake_fetch_books
        d._record_market_telemetry = lambda *a, **k: None
        d._verify_uma_proposed_market = mock.AsyncMock(return_value=d.uma_verify_cache["7528942"][1])
        d.post_shadow_maker_entry = mock.AsyncMock(return_value=True)
        d.emit_live_single_leg_lock_candidate = mock.MagicMock(return_value=False)
        d.emit_live_single_leg_maker_lock_candidate = mock.MagicMock(return_value=True)
        d.open_shadow_position = mock.AsyncMock(return_value=False)

        opps = []
        # Scan 1: post-liveness expired -> MUST NOT call post_shadow_maker_entry; MUST emit live once
        asyncio.run(d.scan_uma_resolution_bonds(opps))
        self.assertEqual(d.post_shadow_maker_entry.call_count, 0)
        self.assertEqual(d.emit_live_single_leg_maker_lock_candidate.call_count, 1)

        # Scan 2 (immediately, unchanged win_bid=0.995): throttled for 180s -> still 1 emit, 0 shadow posts
        asyncio.run(d.scan_uma_resolution_bonds(opps))
        self.assertEqual(d.post_shadow_maker_entry.call_count, 0)
        self.assertEqual(d.emit_live_single_leg_maker_lock_candidate.call_count, 1)

        # Scan 3 (win_bid changed to 0.994): allowed to re-emit -> count becomes 2
        cur_bid[0] = 0.994
        asyncio.run(d.scan_uma_resolution_bonds(opps))
        self.assertEqual(d.post_shadow_maker_entry.call_count, 0)
        self.assertEqual(d.emit_live_single_leg_maker_lock_candidate.call_count, 2)

    def test_ft_bridge_honors_dispute_risk_0996_cap(self) -> None:
        now = 1_800_000_000.0
        with tempfile.TemporaryDirectory() as tmpd:
            pipe = HarvesterCandidateBridge(
                candidates_jsonl_path=Path(tmpd) / "cands.jsonl",
                dedupe_state_path=Path(tmpd) / "dedupe.json",
                live_harvester_state_path=Path(tmpd) / "nonexistent_state.json",
                min_velocity_bps_per_hr=10.0,
            )
            books = {
                "tok_w_disp": InstrumentOrderBook.from_raw(
                    "tok_w_disp",
                    {"bids": [{"price": "0.995", "size": "100"}], "asks": []},
                    market_id="7528942",
                    condition_id="0x7528942",
                    outcome_label="YES",
                    tick_size=0.001,
                ),
                "tok_l_disp": InstrumentOrderBook.from_raw(
                    "tok_l_disp",
                    {"bids": [{"price": "0.001", "size": "100"}], "asks": [{"price": "0.005", "size": "100"}]},
                    market_id="7528942",
                    condition_id="0x7528942",
                    outcome_label="NO",
                    tick_size=0.001,
                ),
                "tok_w_clean": InstrumentOrderBook.from_raw(
                    "tok_w_clean",
                    {"bids": [{"price": "0.997", "size": "100"}], "asks": []},
                    market_id="7529000",
                    condition_id="0x7529000",
                    outcome_label="YES",
                    tick_size=0.001,
                ),
                "tok_l_clean": InstrumentOrderBook.from_raw(
                    "tok_l_clean",
                    {"bids": [{"price": "0.001", "size": "100"}], "asks": [{"price": "0.003", "size": "100"}]},
                    market_id="7529000",
                    condition_id="0x7529000",
                    outcome_label="NO",
                    tick_size=0.001,
                ),
            }
            verified_adapter = "0x157ce2d672854c848c9b79c49a8cc6cc89176a49"
            self.assertIn(verified_adapter, _UMA_VERIFIED_ADAPTERS)
            events = [
                {
                    "id": "ev_7528942",
                    "slug": "cs2-vitality-g2",
                    "title": "CS2: Vitality vs G2",
                    "markets": [
                        {
                            "id": "7528942",
                            "conditionId": "0x" + "11" * 32,
                            "questionID": "0x" + "aa" * 32,
                            "resolvedBy": verified_adapter,
                            "question": "Counter-Strike: Map 1 Rounds Handicap: Vitality (-6.5) vs G2 (+6.5)",
                            "description": "Resolves according to official HLTV match score. If a walkover, forfeit, or retirement occurs, this market resolves 50-50.",
                            "resolutionSource": "https://www.hltv.org/",
                            "sportsMarketType": "spreads",
                            "umaResolutionStatus": "proposed",
                            "customLiveness": 3600,
                            "endDate": "2027-01-15T00:00:00Z",
                            "clobTokenIds": '["tok_w_disp", "tok_l_disp"]',
                            "outcomes": '["Yes", "No"]',
                            "outcomePrices": '["0.995", "0.005"]',
                            "volume24hr": 315.0,
                            "volumeNum": 315.0,
                            "enableOrderBook": True,
                            "acceptingOrders": True,
                            "orderPriceMinTickSize": 0.001,
                        }
                    ],
                },
                {
                    "id": "ev_7529000",
                    "slug": "nba-clean-game",
                    "title": "NBA: Lakers vs Celtics",
                    "markets": [
                        {
                            "id": "7529000",
                            "conditionId": "0x" + "22" * 32,
                            "questionID": "0x" + "bb" * 32,
                            "resolvedBy": verified_adapter,
                            "question": "NBA: Will the Lakers beat the Celtics on Dec 2?",
                            "description": "Resolves to Yes if the official NBA final box score shows Lakers won.",
                            "resolutionSource": "https://www.nba.com/",
                            "sportsMarketType": "moneyline",
                            "umaResolutionStatus": "proposed",
                            "customLiveness": 3600,
                            "endDate": "2027-01-15T00:00:00Z",
                            "clobTokenIds": '["tok_w_clean", "tok_l_clean"]',
                            "outcomes": '["Yes", "No"]',
                            "outcomePrices": '["0.997", "0.003"]',
                            "volume24hr": 25000.0,
                            "volumeNum": 25000.0,
                            "enableOrderBook": True,
                            "acceptingOrders": True,
                            "orderPriceMinTickSize": 0.001,
                        }
                    ],
                },
            ]
            out = pipe.emit_verified_candidates(
                [],
                books,
                events=events,
                enable_passive_maker_bridge=True,
                fallback_reconciled_nav_usd=210.0,
                now_ts=now,
            )
            emitted_rows = [
                json.loads(line)
                for line in (Path(tmpd) / "cands.jsonl").read_text(encoding="utf-8").splitlines()
                if line.strip()
            ]
            by_mid = {p["leg_a_market_id"]: p for p in emitted_rows}
            self.assertIn("7528942", by_mid)
            self.assertLessEqual(float(by_mid["7528942"]["max_box_cost_net"]), 0.996)
            self.assertFalse(bool(by_mid["7528942"]["deterministic_clinch_verified"]))
            self.assertTrue(bool(by_mid["7528942"].get("dispute_risk")))

            self.assertIn("7529000", by_mid)
            self.assertAlmostEqual(float(by_mid["7529000"]["max_box_cost_net"]), 0.998, places=4)
            self.assertTrue(bool(by_mid["7529000"]["deterministic_clinch_verified"]))

    def test_governance_bounds_and_permission_gate_clean(self) -> None:
        merged_ok = _deep_merge_validated(
            DEFAULT_HOLISTIC_CONFIG,
            {
                "riskless_boxes": {
                    "bond1_max_join_queue_usd": 350.0,
                    "bond1_short_tte_max_join_l1_usd": 750.0,
                    "bond1_liquid_max_join_queue_usd": 1200.0,
                }
            },
        )
        self.assertAlmostEqual(float(merged_ok["riskless_boxes"]["bond1_liquid_max_join_queue_usd"]), 1200.0, places=2)

        for bad_key, bad_val in (
            ("bond1_max_join_queue_usd", 50.0),
            ("bond1_max_join_queue_usd", 1500.0),
            ("bond1_short_tte_max_join_l1_usd", 300.0),
            ("bond1_short_tte_max_join_l1_usd", 2500.0),
            ("bond1_liquid_max_join_queue_usd", 300.0),
            ("bond1_liquid_max_join_queue_usd", 3000.0),
        ):
            with self.assertRaises(ValueError):
                _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, {"riskless_boxes": {bad_key: bad_val}})

        cfg = json.loads(Path("config/polymarket_strategy_and_risk.json").read_text(encoding="utf-8"))
        self.assertAlmostEqual(float(cfg["riskless_boxes"]["bond1_max_join_queue_usd"]), 350.0, places=2)
        self.assertAlmostEqual(float(cfg["riskless_boxes"]["bond1_short_tte_max_join_l1_usd"]), 750.0, places=2)
        self.assertAlmostEqual(float(cfg["riskless_boxes"]["bond1_liquid_max_join_queue_usd"]), 1200.0, places=2)

        pg = PermissionGate()
        ok, reasons = pg.inspect_candidate_diff(
            [
                "config/polymarket_strategy_and_risk.json",
                "src/polymarket_research/holistic_strategy_governance.py",
                "src/polymarket_research/riskless_protocol_v2_expansion.py",
                "src/polymarket_research/polymarket_live_harvester.py",
                "src/polymarket_research/alpha_124_shadow_daemon.py",
                "src/polymarket_research/full_throttle_pipeline.py",
            ],
            diff_text="",
        )
        self.assertTrue(ok, reasons)
        self.assertEqual(reasons, [])


if __name__ == "__main__":
    unittest.main()
