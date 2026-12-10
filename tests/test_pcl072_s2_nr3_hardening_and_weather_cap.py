"""
PCL-072 Unit Tests:
1. Live disk config disables `enable_s2_negrisk_presplit_yes_live`, enforces weather city-day cap
   (`graduated_max_weather_positions_per_city_day == 1`, `barbell_t5b_weather_max_nav_pct == 0.035`),
   raises `barbell_t5b_max_resting_quotes == 8`, boosts Esports/Crypto RV Kelly ceilings cleanly inside
   `[0.005, 0.08]`, and passes `PermissionGate().inspect_config_envelope(...)`.
2. `S2_NEGRISK_PRESPLIT_YES` pre-game guard rejects expired / in-play events (`end_ts <= now + 300s`,
   reproducing `CA Osasuna vs. Elche CF` `entry_ts = end_ts + 291s`) and `game_start_ts <= now + 300s`.
3. `S2_NEGRISK_PRESPLIT_YES` authoritative live CLOB fee lookup rejects `sports_fees_v3` signals when
   net bid sum drops below `1.00`, and fails closed when `get_market_fee_params` raises.
4. `execute_nr3_synthetic_all_yes_overround` preserves complete set (zero FAK dump) on post-mint
   bid drift below `mint_cost_ps`, and resolves `status="delayed"` + ERC-1155 balance checks with exact
   residual cost basis `(spent_usd - yes_net_usd)` so sold legs NEVER produce phantom ledger shares.
5. Weather city-day stacking cap blocks a second correlated `T5B` forecast-weather bracket on the same
   city-day regardless of `YES`/`NO` side (Houston `76-77F NO` + `78-79F YES`, Austin `74-75F YES` +
   `76-77F YES`), allows different cities, and keeps physical `T3E_LIVE_METAR_WEATHER_LOCK` exempt.
6. `T5B` forecast weather clips cap at `3.5%` NAV while `T5B` Esports receives the `6.8%` NAV override.
7. Marketable BUY `< $1.00` CLOB minimum notional guard skips sub-`$1.00` quantized BUY sweeps cleanly.
"""
from __future__ import annotations

import json
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parents[1]
TESTS_DIR = Path(__file__).resolve().parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

import tests  # noqa: F401, E402
from src.paa_os.permissions import PermissionGate
from src.polymarket_research.graduated_tournament_live_executor import (
    _extract_weather_city_day_key,
    _find_weather_city_day_conflicts,
    step_v14_graduated_tournament_orchestrator,
)
from src.polymarket_research.holistic_strategy_governance import (
    DEFAULT_HOLISTIC_CONFIG,
    _deep_merge_validated,
)
from src.polymarket_research.riskless_machine_gun_engine import (
    execute_nr3_synthetic_all_yes_overround,
)


def _mk_stub_harv(
    *,
    now_ts: float,
    dry_run: bool = True,
    bankroll: float = 200.0,
    rb_cfg: dict | None = None,
    fee_fn=None,
):
    ex_dict = {
        "dry_run": dry_run,
        "auth_mode": "DRY_RUN" if dry_run else "AUTHENTICATED_L2",
        "posted_maker": [],
        "sniped": [],
        "reserved": [],
    }

    class _StubEx:
        def __init__(self):
            self.dry_run = dry_run
            self.auth_mode = ex_dict["auth_mode"]
            self.posted_maker = ex_dict["posted_maker"]
            self.sniped = ex_dict["sniped"]
            self.reserved = ex_dict["reserved"]

        def get_collateral_balance(self, **kw):
            return bankroll

        def post_maker_entry_order(self, **kw):
            self.posted_maker.append(dict(kw))
            return {
                "orderID": f"OID_MKR_{len(self.posted_maker)}",
                "price": kw.get("price", 0.50),
                "shares": kw.get("notional_usd", 5.0) / max(0.01, float(kw.get("price", 0.50))),
            }

        def execute_snipe_order(self, **kw):
            self.sniped.append(dict(kw))
            return types.SimpleNamespace(
                success=True,
                order_id=f"OID_SNP_{len(self.sniped)}",
                size=round(float(kw.get("notional_usd", 5.0)) / max(0.01, float(kw.get("target_price", 0.50))), 2),
                price=float(kw.get("target_price", 0.50)),
                notional_usd=float(kw.get("notional_usd", 5.0)),
                fee_usd=0.0,
                details={},
            )

        def reserve_inventory(self, *a, **kw):
            self.reserved.append((a, kw))

    ex = _StubEx()
    if fee_fn is not None:
        ex.get_market_fee_params = fee_fn

    base_rb = dict(DEFAULT_HOLISTIC_CONFIG["riskless_boxes"])
    base_rb.update(
        {
            "enable_barbell_graduated_live": True,
            "barbell_graduated_tracks": [
                "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
                "T4G_ESPORTS_BO3_MATH_RV",
                "T3E_LIVE_METAR_WEATHER_LOCK",
            ],
            "graduated_wave1_allowed_barbell_tracks": [
                "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
                "T4G_ESPORTS_BO3_MATH_RV",
                "T3E_LIVE_METAR_WEATHER_LOCK",
            ],
            "barbell_canary_max_nav_pct": 0.052,
            "barbell_max_open_nav_pct": 0.65,
            "barbell_max_open_slots": 16,
            "barbell_max_resting_quotes": 12,
            "barbell_t5b_max_resting_quotes": 8,
            "barbell_t5b_weather_max_nav_pct": 0.035,
            "graduated_max_weather_positions_per_city_day": 1,
            "non_r0_max_per_factor_direction_usd": 14.0,
            "non_r0_max_per_factor_direction_nav_pct": 0.075,
            "non_r0_max_total_open_exposure_usd": 125.0,
            "non_r0_max_total_open_exposure_nav_pct": 0.65,
        }
    )
    if rb_cfg:
        base_rb.update(rb_cfg)

    harv = types.SimpleNamespace(
        dry_run=dry_run,
        executor=ex,
        live_bankroll=bankroll,
        total_account_equity=bankroll,
        reconciled_nav_usd=bankroll,
        _last_known_collateral=bankroll,
        _riskless_boxes_cfg=dict(base_rb),
        _grad_tourn_hydrated=True,
        active_positions={},
        closed_positions=[],
        pending_entry_intents={},
        global_halt_reasons=[],
        risk_halt=False,
        enforce_pure_riskless_mode=False,
        control_plane=None,
        _grad_tourn_open_positions={},
        _grad_tourn_active_quotes={},
        _grad_tourn_seen_signal_ids={},
        save_state=lambda: None,
    )
    return harv, ex


def _mk_s2_sig(now_f: float, bid_each: float, ask_each: float, *, end_ts: float = 0.0, game_start_ts: float = 0.0):
    legs = []
    for i in range(3):
        legs.append(
            {
                "market_id": f"741764{6 + i}",
                "condition_id": f"0x{'a' * 63}{i}",
                "question_index": i,
                "label": f"Leg_{i}",
                "token_id": f"{10**25 + i}",
                "neg_risk": True,
                "end_ts": end_ts,
                "_override_book": {
                    "bids": [{"price": str(bid_each), "size": "100"}],
                    "asks": [{"price": str(ask_each), "size": "100"}],
                    "_ws_ts": now_f,
                },
            }
        )
    return {
        "source": "BARBELL",
        "track_id": "S2_NEGRISK_PRESPLIT_YES",
        "signal_id": f"BB_S2_1472957_{end_ts}_{bid_each}",
        "emitted_ts": now_f,
        "ttl_sec": 120.0,
        "event_id": "1472957",
        "neg_risk": True,
        "neg_risk_augmented": False,
        "neg_risk_market_id": "0x" + "bc" * 32,
        "n_outcomes": 3,
        "ask_sum": round(3 * ask_each, 4),
        "bid_sum": round(3 * bid_each, 4),
        "end_ts": end_ts,
        "game_start_ts": game_start_ts,
        "execution_mode": "NR3_SYNTHETIC_ALL_YES_OVERROUND",
        "legs": legs,
    }


class TestPCL072S2NR3HardeningAndWeatherCap(unittest.TestCase):
    def test_01_live_disk_config_pcl072_and_permission_gate(self) -> None:
        disk_cfg = json.loads(
            (REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8")
        )
        merged = _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, disk_cfg)
        rb = merged["riskless_boxes"]
        self.assertFalse(rb["enable_s2_negrisk_presplit_yes_live"])
        self.assertEqual(rb["graduated_max_weather_positions_per_city_day"], 1)
        self.assertAlmostEqual(rb["barbell_t5b_weather_max_nav_pct"], 0.035, places=4)
        self.assertEqual(rb["barbell_t5b_max_resting_quotes"], 4)  # PCL-119 (was 12 in PCL-111)
        ov = rb["barbell_track_nav_pct_overrides"]
        # PCL-119: T5B, T4G, T5H demoted from live overrides and locked in wave2_deferred_barbell_tracks
        for demoted in (
            "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
            "T4G_ESPORTS_BO3_MATH_RV",
            "T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES",
        ):
            self.assertNotIn(demoted, ov)
            self.assertIn(demoted, rb["wave2_deferred_barbell_tracks"])
        self.assertAlmostEqual(rb["barbell_t5b_sports_max_nav_pct"], 0.030, places=4)
        self.assertAlmostEqual(rb["barbell_t5b_macro_max_nav_pct"], 0.030, places=4)
        self.assertAlmostEqual(rb["barbell_t5b_props_max_nav_pct"], 0.030, places=4)
        for k, v in ov.items():
            self.assertGreaterEqual(v, 0.005, k)
            self.assertLessEqual(v, 0.150, k)  # D-007 15.0% single-event ceiling (PCL-102)
        ok_env, vio = PermissionGate().inspect_config_envelope(DEFAULT_HOLISTIC_CONFIG, disk_cfg)
        self.assertTrue(ok_env, f"PermissionGate rejected PCL-072 config: {vio}")

    def test_02_s2_blocks_inplay_and_expired_events(self) -> None:
        now_f = 1_796_562_291.44
        harv, _ = _mk_stub_harv(
            now_ts=now_f,
            dry_run=True,
            rb_cfg={"enable_barbell_graduated_live": False, "enable_s2_negrisk_presplit_yes_live": True},
        )
        # Exact CA Osasuna vs Elche reproduction: end_ts = now_f - 291.44s (already kicked off!)
        sig_expired = _mk_s2_sig(now_f, 0.35, 0.36, end_ts=1_796_562_000.0)
        res_exp = step_v14_graduated_tournament_orchestrator(harv, now_ts=now_f, signals_override=[sig_expired])
        self.assertEqual(res_exp["actions"], [])

        # Within 300s of kickoff via game_start_ts -> blocked!
        sig_soon = _mk_s2_sig(now_f, 0.35, 0.36, end_ts=now_f + 7200.0, game_start_ts=now_f + 120.0)
        res_soon = step_v14_graduated_tournament_orchestrator(harv, now_ts=now_f, signals_override=[sig_soon])
        self.assertEqual(res_soon["actions"], [])

        # Strictly pre-game (> 300s out) -> accepted when explicitly enabled in unit test
        sig_ok = _mk_s2_sig(now_f, 0.35, 0.36, end_ts=now_f + 3600.0, game_start_ts=now_f + 1800.0)
        res_ok = step_v14_graduated_tournament_orchestrator(harv, now_ts=now_f, signals_override=[sig_ok])
        self.assertEqual([a["action"] for a in res_ok["actions"]], ["S2_PRESPLIT_NR3_COMPLETED"])

    def test_03_s2_authoritative_live_clob_fee_and_fail_closed(self) -> None:
        now_f = 1_800_000_000.0
        # Gross bid sum = 3 * 0.34 = 1.02 (> 1.015), but 5% sports_fees_v3 fee = 3 * 0.05 * 0.34 * 0.66 = 0.03366 -> net 0.986 < 1.00!
        harv_fee, ex_fee = _mk_stub_harv(
            now_ts=now_f,
            dry_run=False,
            rb_cfg={"enable_barbell_graduated_live": False, "enable_s2_negrisk_presplit_yes_live": True},
            fee_fn=lambda cid, tok: (0.05, 1.0),
        )
        ex_fee.execute_nr3_synthetic_all_yes_overround = lambda **kw: self.fail("Should NOT execute negative-net sports fee signal")
        res_fee = step_v14_graduated_tournament_orchestrator(
            harv_fee, now_ts=now_f, signals_override=[_mk_s2_sig(now_f, 0.34, 0.36, end_ts=now_f + 7200.0)]
        )
        self.assertTrue(res_fee["s2_presplit_enabled"])
        self.assertEqual(res_fee["actions"], [])

        # Control: exact same 3*0.34=1.02 signal SUCCEEDS when live CLOB confirms 0.0% fee!
        called_zero = []
        harv_z, ex_z = _mk_stub_harv(
            now_ts=now_f,
            dry_run=False,
            rb_cfg={"enable_barbell_graduated_live": False, "enable_s2_negrisk_presplit_yes_live": True},
            fee_fn=lambda cid, tok: (0.0, 1.0),
        )
        ex_z.execute_nr3_synthetic_all_yes_overround = lambda **kw: (
            called_zero.append(kw) or {"success": True, "convert_executed": True, "spent_usd": 15.0, "net_profit_usd": 0.30, "leg_fills": []}
        )
        res_z = step_v14_graduated_tournament_orchestrator(
            harv_z, now_ts=now_f, signals_override=[_mk_s2_sig(now_f, 0.34, 0.36, end_ts=now_f + 7200.0)]
        )
        self.assertEqual([a["action"] for a in res_z["actions"]], ["S2_PRESPLIT_NR3_COMPLETED"])
        self.assertEqual(len(called_zero), 1)

        # Fail-closed when get_market_fee_params raises!
        def _boom(cid, tok):
            raise RuntimeError("CLOB timeout")

        harv_err, ex_err = _mk_stub_harv(
            now_ts=now_f,
            dry_run=False,
            rb_cfg={"enable_barbell_graduated_live": False, "enable_s2_negrisk_presplit_yes_live": True},
            fee_fn=_boom,
        )
        ex_err.execute_nr3_synthetic_all_yes_overround = lambda **kw: self.fail("Should fail closed on fee lookup error")
        res_err = step_v14_graduated_tournament_orchestrator(
            harv_err, now_ts=now_f, signals_override=[_mk_s2_sig(now_f, 0.36, 0.37, end_ts=now_f + 7200.0)]
        )
        self.assertEqual(res_err["actions"], [])

    def _run_mocked_nr3_live(self, *, fresh_bids: list[float], post_resps: list, order_statuses: dict, erc_bals: dict):
        tok_ids = [str(10**25 + i) for i in range(3)]
        y_legs = [
            {
                "yes_token": tok_ids[i],
                "market_id": f"741764{6 + i}",
                "condition_id": f"0x{'1' * 63}{i}",
                "label": f"Leg_{i}",
                "min_bid_price": [0.62, 0.25, 0.18][i],
                "bid_vwap": [0.62, 0.25, 0.18][i],
                "fee_rate": 0.05,
                "fee_exponent": 1.0,
            }
            for i in range(3)
        ]

        class _FakeClient:
            def __init__(self):
                self.posted = 0

            def create_order(self, args, opts=None):
                return {"token_id": args.token_id, "price": args.price, "size": args.size}

            def post_order(self, sg, *a):
                self.posted += 1
                return {}

        class _FakeEx:
            dry_run = False
            auth_mode = "LIVE"
            signature_type = 3
            private_key = "0x" + "11" * 32
            funder_address = "0x" + "22" * 20
            client = _FakeClient()

            def _dispatch_funder_calls(self, *a, **kw):
                return "0x" + "aa" * 32

            def invalidate_collateral_cache(self):
                pass

            def get_order_book(self, tid):
                idx = tok_ids.index(str(tid))
                return {"bids": [{"price": str(fresh_bids[idx]), "size": "50"}], "asks": []}

            def quantize_order_price(self, px, tid, rounding=None):
                return round(float(px), 2)

            def get_token_tick_size(self, tid, price_hint=None):
                return "0.01"

            def _extract_fok_matched_shares(self, rx, sh):
                if isinstance(rx, dict) and str(rx.get("status", "")).lower() == "matched":
                    return float(rx.get("size_matched", 0.0))
                return 0.0

            def get_order_status(self, oid):
                return order_statuses.get(oid)

            def get_onchain_erc1155_balance(self, tid):
                return erc_bals.get(str(tid))

        class _FakeFn:
            def __init__(self, val):
                self._val = val

            def call(self):
                return self._val

        class _FakeContract:
            def __init__(self):
                self.functions = types.SimpleNamespace(
                    balanceOf=lambda a: _FakeFn(100_000_000),
                    allowance=lambda o, s: _FakeFn(100_000_000),
                    isApprovedForAll=lambda o, s: _FakeFn(True),
                )

        fake_w3 = types.SimpleNamespace(
            eth=types.SimpleNamespace(
                account=types.SimpleNamespace(from_key=lambda pk: types.SimpleNamespace(address="0x" + "33" * 20)),
                contract=lambda address, abi: _FakeContract(),
                wait_for_transaction_receipt=lambda tx, timeout=60, poll_latency=1.5: {"status": 1},
            )
        )
        fake_web3_cls = types.SimpleNamespace(to_checksum_address=lambda x: x)
        fake_web3_mod = types.SimpleNamespace(Web3=fake_web3_cls)
        ex = _FakeEx()

        with mock.patch.dict(sys.modules, {"web3": fake_web3_mod}), \
             mock.patch("src.polymarket_research.riskless_machine_gun_engine.get_fast_polygon_web3", return_value=fake_w3), \
             mock.patch("src.polymarket_research.riskless_machine_gun_engine.wait_for_erc1155_delivery", return_value=True), \
             mock.patch("src.polymarket_research.riskless_machine_gun_engine.build_nr3_atomic_mint_all_yes_calls", return_value=[]), \
             mock.patch("src.polymarket_research.riskless_machine_gun_engine.batch_post_fok_orders", return_value=post_resps) as bp_mock, \
             mock.patch("src.polymarket_research.riskless_machine_gun_engine.time.sleep", return_value=None):
            res = execute_nr3_synthetic_all_yes_overround(
                ex,
                convert_id="TEST_NR3",
                neg_risk_market_id="0x" + "ab" * 32,
                split_cond_0="0x" + "1" * 64,
                split_cond_1="0x" + "2" * 64,
                split_q_idx_0=0,
                split_q_idx_1=1,
                yes_sell_legs=y_legs,
                shares=15.0,
                fee_bips=0,
                sleeve_source="S2_NEGRISK_PRESPLIT_YES",
            )
            return res, bp_mock.call_count

    def test_04_nr3_preserves_complete_set_on_post_mint_drift(self) -> None:
        # Post-mint bids drifted so sum(fresh_bids) = 0.72 + 0.18 + 0.08 = 0.98 (< 1.00) -> ZERO FAK dumps!
        res, bp_calls = self._run_mocked_nr3_live(
            fresh_bids=[0.72, 0.18, 0.08],
            post_resps=[],
            order_statuses={},
            erc_bals={},
        )
        self.assertTrue(res["success"])
        self.assertTrue(res.get("complete_set_preserved"))
        self.assertEqual(bp_calls, 0)
        self.assertEqual(len(res["leg_fills"]), 3)
        tot_cost = sum(u["matched_shares"] * u["price"] for u in res["leg_fills"])
        self.assertAlmostEqual(tot_cost, 15.0, delta=0.05)

    def test_05_nr3_reconciles_delayed_sports_fills_and_residual_cost(self) -> None:
        # Exact Osasuna delayed-match scenario: legs 0 & 1 return status="delayed", takingAmount="0",
        # then settle via get_order_status (leg 0) and on-chain ERC-1155 balance (leg 1), while leg 2 stays 15sh!
        tok0, tok1, tok2 = [str(10**25 + i) for i in range(3)]
        res, bp_calls = self._run_mocked_nr3_live(
            fresh_bids=[0.66, 0.25, 0.18],  # net bid sum > 1.00 after 5% fee
            post_resps=[
                ({"orderID": "OID_0", "status": "delayed", "takingAmount": "0"}, None),
                ({"orderID": "OID_1", "status": "delayed", "takingAmount": "0"}, None),
                ({"orderID": "OID_2", "status": "delayed", "takingAmount": "0"}, None),
            ],
            order_statuses={
                "OID_0": {"status": "matched", "size_matched": "15", "takingAmount": "9.15"},
                "OID_1": {"status": "unmatched", "size_matched": "0"},  # stale CLOB, but on-chain bal == 0.0!
                "OID_2": {"status": "unmatched", "size_matched": "0"},
            },
            erc_bals={tok0: 0.0, tok1: 0.0, tok2: 15.0},
        )
        self.assertTrue(res["success"])
        self.assertEqual(bp_calls, 1)
        # ONLY leg 2 (Elche) held — zero phantom shares for sold legs 0 & 1!
        self.assertEqual(len(res["leg_fills"]), 1)
        held = res["leg_fills"][0]
        self.assertEqual(held["market_id"], "7417648")
        self.assertAlmostEqual(held["matched_shares"], 15.0, places=3)
        # Residual cost basis must equal spent_usd - yes_sell_net_usd (NOT fake 0.3333 * 15 = $5.00!)
        expected_resid = round((15.0 - res["yes_sell_net_usd"]) / 15.0, 4)
        self.assertAlmostEqual(held["price"], expected_resid, places=4)
        self.assertLess(held["price"], 0.25)

    def test_06_weather_city_day_cap_and_esports_sizing_boost(self) -> None:
        now_f = 1_800_000_000.0
        # Key extraction checks
        self.assertEqual(
            _extract_weather_city_day_key({
                "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
                "factor_key": "KMKR:KXHIGHTHOU:2026-12-06",
                "question": "Will the highest temperature in Houston be between 76-77°F on December 6?",
            }),
            "KXHIGHTHOU:2026-12-06",
        )
        # Deterministic physical T3E METAR locks are EXEMPT!
        self.assertIsNone(
            _extract_weather_city_day_key({
                "track_id": "T3E_LIVE_METAR_WEATHER_LOCK",
                "factor_key": "METAR:KDAL:2026-12-06",
                "question": "Will the highest temperature in Dallas be between 70-71°F on December 6?",
            })
        )
        # Non-weather T5B Esports is NOT weather!
        self.assertIsNone(
            _extract_weather_city_day_key({
                "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
                "factor_key": "KMKR:KXCS2GAME:1510340",
                "question": "Counter-Strike: DENDELE CS vs ShindeN (BO3)",
            })
        )

        # Live orchestrator: existing Houston 76-77F NO blocks Houston 78-79F YES (opposite side, same city-day!)
        harv, ex = _mk_stub_harv(
            now_ts=now_f,
            dry_run=True,
            bankroll=200.0,
            rb_cfg={
                "barbell_track_nav_pct_overrides": {"T5B_KALSHI_MACRO_AND_MAKER_ORACLE": 0.068},
                "barbell_t5b_weather_max_nav_pct": 0.035,
                "graduated_max_weather_positions_per_city_day": 1,
            },
        )
        harv._grad_tourn_open_positions["7572197"] = {
            "market_id": "7572197",
            "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
            "live_sleeve": "BARBELL_T5B_KALSHI_MACRO_MKR",
            "factor_key": "KMKR:KXHIGHTHOU:2026-12-06",
            "side": "NO",
            "cost_usd": 6.0,
            "source": "BARBELL",
            "status": "POSITION_CONFIRMED",
        }
        sig_hou_2 = {
            "source": "BARBELL",
            "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
            "signal_id": "sig_hou_2",
            "emitted_ts": now_f,
            "ttl_sec": 120.0,
            "market_id": "7572198",
            "condition_id": "0x" + "c" * 64,
            "token_id": "TOK_HOU_2",
            "event_id": "1504885",
            "factor_key": "KMKR:KXHIGHTHOU:2026-12-06",
            "question": "Will the highest temperature in Houston be between 78-79°F on December 6?",
            "side": "YES",
            "execution_mode": "POST_ONLY_MAKER",
            "limit_px": 0.41,
            "p_side_model": 0.55,
            "edge_bps": 1400.0,
            "end_ts": now_f + 36000.0,
            "_override_book": {"bids": [{"price": "0.41", "size": "50"}], "asks": [{"price": "0.43", "size": "50"}], "_ws_ts": now_f},
        }
        # Different city (LA) succeeds AND its clip is capped at <= 3.5% NAV ($7.00 at $200 NAV)!
        sig_lax = {
            "source": "BARBELL",
            "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
            "signal_id": "sig_lax_1",
            "emitted_ts": now_f,
            "ttl_sec": 120.0,
            "market_id": "7572988",
            "condition_id": "0x" + "d" * 64,
            "token_id": "TOK_LAX_1",
            "event_id": "1505293",
            "factor_key": "KMKR:KXHIGHLAX:2026-12-06",
            "question": "Will the highest temperature in Los Angeles be between 66-67°F on December 6?",
            "side": "NO",
            "execution_mode": "POST_ONLY_MAKER",
            "limit_px": 0.47,
            "p_side_model": 0.72,
            "edge_bps": 2500.0,
            "end_ts": now_f + 36000.0,
            "_override_book": {"bids": [{"price": "0.47", "size": "50"}], "asks": [{"price": "0.48", "size": "50"}], "_ws_ts": now_f},
        }
        # T5B Esports gets boosted 6.8% NAV ceiling (up to $13.60 at $200 NAV, well above $7.00 weather cap)!
        sig_cs2 = {
            "source": "BARBELL",
            "track_id": "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
            "signal_id": "sig_cs2_1",
            "emitted_ts": now_f,
            "ttl_sec": 120.0,
            "market_id": "7599999",
            "condition_id": "0x" + "e" * 64,
            "token_id": "TOK_CS2_1",
            "event_id": "1519999",
            "factor_key": "KMKR:KXCS2GAME:1519999",
            "question": "Counter-Strike: Alpha vs Beta (BO3)",
            "side": "YES",
            "execution_mode": "POST_ONLY_MAKER",
            "limit_px": 0.50,
            "p_side_model": 0.80,
            "edge_bps": 3000.0,
            "end_ts": now_f + 7200.0,
            "_override_book": {"bids": [{"price": "0.50", "size": "50"}], "asks": [{"price": "0.51", "size": "50"}], "_ws_ts": now_f},
        }
        res = step_v14_graduated_tournament_orchestrator(
            harv, now_ts=now_f, signals_override=[sig_hou_2, sig_lax, sig_cs2],
            meta_fetcher=lambda _mid: {"closed": False},
        )
        acts_by_mid = {a["market_id"]: a["action"] for a in res["actions"]}
        self.assertEqual(acts_by_mid.get("7572198"), "WEATHER_CITY_DAY_CAP")
        self.assertEqual(acts_by_mid.get("7572988"), "MAKER_QUOTE_POSTED")
        self.assertEqual(acts_by_mid.get("7599999"), "MAKER_QUOTE_POSTED")
        posted_by_mid = {p["market_id"]: p["notional_usd"] for p in ex.posted_maker}
        self.assertLessEqual(posted_by_mid["7572988"], 7.0 + 1e-6)
        self.assertGreater(posted_by_mid["7599999"], 10.0)

        # Verify conflict scanner sees resting quotes too
        self.assertEqual(
            _find_weather_city_day_conflicts(harv, harv._grad_tourn_open_positions, harv._grad_tourn_active_quotes, "KXHIGHLAX:2026-12-06"),
            ["7572988"],
        )

    def test_07_marketable_buy_min_notional_guard_source_present(self) -> None:
        src = (REPO_ROOT / "src" / "polymarket_research" / "polymarket_live_executor.py").read_text(encoding="utf-8")
        # Both sync `execute_snipe_order` and async `execute_snipe_order_async` enforce $1.00 CLOB min marketable BUY!
        self.assertEqual(
            src.count("round(shares_to_buy * worst_acceptable_px, 6) < 1.0 - 1e-9"),
            2,
        )

    def test_08_s2_nr3_id_fallback_and_fail_closed_delayed_fak_reconciliation(self) -> None:
        now_f = 1_800_000_000.0
        tok0, tok1, tok2 = [str(10**25 + i) for i in range(3)]
        res, _ = self._run_mocked_nr3_live(
            fresh_bids=[0.66, 0.25, 0.18],
            post_resps=[
                ({"id": "OID_ID_0", "status": "delayed", "takingAmount": "0"}, None),
                ({"id": "OID_ID_1", "status": "delayed", "takingAmount": "0"}, None),
                ({"id": "OID_ID_2", "status": "delayed", "takingAmount": "0"}, None),
            ],
            order_statuses={
                "OID_ID_0": {"status": "matched", "size_matched": "15", "takingAmount": "9.15"},
                "OID_ID_1": {"status": "matched", "size_matched": "15", "takingAmount": "3.75"},
                "OID_ID_2": {"status": "delayed", "size_matched": "0"},
            },
            erc_bals={tok0: 0.0, tok1: 0.0, tok2: 15.0},
        )
        self.assertEqual(len(res["leg_fills"]), 1)
        self.assertEqual(res["leg_fills"][0]["orderID"], "OID_ID_2")
        self.assertIn("sell_limit_price", res["leg_fills"][0])

        # Register into orchestrator, then disable enable_s2_negrisk_presplit_yes_live and supervise!
        harv, ex = _mk_stub_harv(
            now_ts=now_f,
            dry_run=False,
            bankroll=150.0,
            rb_cfg={"enable_barbell_graduated_live": False, "enable_s2_negrisk_presplit_yes_live": True},
        )
        ex.execute_nr3_synthetic_all_yes_overround = lambda **kw: {
            "success": True,
            "convert_executed": False,
            "shares": 15.0,
            "spent_usd": 15.0,
            "leg_fills": [
                {
                    "token_id": tok2,
                    "market_id": "7417648",
                    "condition_id": "0x" + "1" * 63 + "2",
                    "label": "Leg_2",
                    "matched_shares": 15.0,
                    "price": 0.171,
                    "sell_limit_price": 0.18,
                    "orderID": "OID_ID_2",
                }
            ],
        }
        sig_ok = _mk_s2_sig(now_f, 0.35, 0.36, end_ts=now_f + 7200.0, game_start_ts=now_f + 3600.0)
        res_ent = step_v14_graduated_tournament_orchestrator(harv, now_ts=now_f, signals_override=[sig_ok])
        self.assertEqual([a["action"] for a in res_ent["actions"]], ["S2_PRESPLIT_NR3_PARTIAL_HELD"])
        pos = harv._grad_tourn_open_positions["7417648"]
        self.assertEqual(pos["exit_order_id"], "OID_ID_2")
        self.assertEqual(pos["exit_order_status"], "FAK_DELAYED_PENDING")

        # Disable live S2 entry flag; supervision MUST still run!
        harv._riskless_boxes_cfg["enable_s2_negrisk_presplit_yes_live"] = False
        ex.canceled = []
        ex.cancel_order = lambda oid: ex.canceled.append(oid) or {"is_canceled": True}
        ex.get_order_status = lambda oid: {"status": "DELAYED", "matched": 0.0}
        ex.get_onchain_erc1155_balance = lambda tid: None  # RPC unavailable -> MUST FAIL CLOSED (never close!)
        pos["_override_tp_book"] = {"bids": [{"price": "0.19", "size": "50"}], "asks": [{"price": "0.21", "size": "50"}], "_ws_ts": now_f + 10.0}
        _open_meta = lambda _mid: {"closed": False, "umaResolutionStatus": ""}
        res_fc = step_v14_graduated_tournament_orchestrator(
            harv, now_ts=now_f + 10.0, signals_override=[], meta_fetcher=_open_meta
        )
        self.assertEqual(ex.canceled, [])  # Never canceled as RESTING_TP_MAKER!
        self.assertEqual(res_fc["open_positions"], 1)
        self.assertAlmostEqual(pos["best_bid"], 0.19, places=3)  # Refreshed best_bid!

        # Explicit numeric ERC-1155 == 0.0 past grace window reconciles & closes cleanly!
        ex.get_onchain_erc1155_balance = lambda tid: 0.0
        res_ok = step_v14_graduated_tournament_orchestrator(
            harv, now_ts=now_f + 12.0, signals_override=[], meta_fetcher=_open_meta
        )
        self.assertEqual(res_ok["open_positions"], 0)
        self.assertEqual([a["action"] for a in res_ok["actions"]], ["S2_NR3_DELAYED_ERC1155_RECONCILED"])
        self.assertAlmostEqual(harv.live_bankroll, 150.0 - 15.0 * 0.171 + 15.0 * 0.18, places=3)


if __name__ == "__main__":
    unittest.main()
