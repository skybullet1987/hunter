#!/usr/bin/env python3
"""
DOMINUS — Wave B Barbell Multi-Strategy Read-Only Shadow Arena (`scripts/barbell_shadow_arena.py`)
==================================================================================================
Lightweight (`< 80 MiB` RSS), strictly read-only, zero-credential 24/7 shadow tournament daemon
for `kraken-finland`, evaluating the 9 surviving net-new Barbell strategies side-by-side against
real live Polymarket L2 orderbooks and `$0/mo` public data feeds (`Deribit`, `ESPN`, `XTracker`,
`Open-Meteo 3km HRRR`, `Gamma`, `CLOB`).

Hard Operational & Safety Invariants:
  1. ZERO LIVE ORDERS & ZERO CREDENTIALS: Never loads `.env`; strips signing env keys on startup;
     raises `BarbellShadowIsolationError` on any order/cancel/auth/relayer path or non-allowlisted host.
  2. COMPLETE PROD ISOLATION: Writes strictly inside `data/barbell_shadow_arena/` (or explicit test dir).
  3. PERMANENT `D-001` PROTECTION: Hard-excludes `KMIA` markets `6707502` and `6707503`.
  4. SWAPLESS MEMORY FENCE (`D-010`): Bounded caches, `gc.collect()` + `libc.malloc_trim(0)` each cycle.
"""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor
import contextvars
import ctypes
from datetime import datetime, timezone
import gc
import gzip
import hashlib
import json
import math
import os
from pathlib import Path
import re
import signal
import sys
import threading
import time
from typing import Any, Callable, Dict, FrozenSet, List, Mapping, Optional, Sequence, Set, Tuple
import urllib.error
import urllib.parse
import urllib.request

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.directional_alpha.barbell_shadow_strategies import (  # noqa: E402
    ALTCOIN_VOL_SPECS,
    DEFAULT_VIRTUAL_NAV_USD,
    EQUITY_COMMODITY_TICKERS,
    FROZEN_KMIA_MARKET_IDS,
    GLOBAL_WEATHER_STATIONS,
    HRRR_US_STATIONS,
    KALSHI_EXACT_WEATHER_SERIES,
    L2BookSnapshot,
    ORNN_GPU_INDEX_SLUGS,
    STERN_LEAGUE_PARAMS,
    TRACK_IDS,
    _US_SPORTS_SIGMA_DEFAULTS,
    american_odds_to_implied_prob,
    cme_fedwatch_step_probs,
    compute_parkinson_and_cc_vol,
    devig_two_way_power,
    devig_multi_way_power,
    evaluate_flow_toxicity_veto_flag,
    evaluate_s1_inplay_delay_quote,
    evaluate_s2_negrisk_presplit_yes,
    evaluate_s3_anchored_ipo,
    evaluate_s4a_disputed_merge,
    evaluate_t2b_sports_sharp_anchor,
    evaluate_t2c_deribit_iv_crypto_no,
    evaluate_t2c_zero_fee_deadline_ladder_rv,
    evaluate_t2d_hawkes_count_bucket,
    evaluate_t2e_equity_commodity_iv_no,
    evaluate_t2g_altcoin_conservative_vol_no,
    evaluate_t3a_global_ensemble_weather_no,
    evaluate_t3a_hrrr_weather_no,
    evaluate_t3b_p4_premature_uma_panic,
    evaluate_t3c_sibling_liquidity_vacuum,
    evaluate_t3e_live_metar_weather_lock,
    evaluate_t4a_crypto_range_vs_above_parity,
    evaluate_t4b_calendar_monotone_maker_rv,
    evaluate_t4b_strike_ladder_convexity_rv,
    evaluate_t4c_midrange_deribit_iv_skew,
    evaluate_t4d_favorite_longshot_bias_no,
    evaluate_t4d_maker_tail_no,
    evaluate_t4e_sports_heavy_fav_maker,
    evaluate_t4f_live_scoreboard_winprob,
    evaluate_t4g_esports_bo3_math_rv,
    evaluate_t4g_esports_bo5_math_rv,
    evaluate_t4h_kalshi_oracle_lag,
    evaluate_t4i_closing_hour_drift,
    evaluate_t5a_smart_money_cohort_flow,
    evaluate_t5b_kalshi_macro_and_maker_oracle,
    evaluate_t5c_sports_alt_line_curve_rv,
    evaluate_t5d_ornn_asian_avg_compute,
    evaluate_t5e_fed_sofr_and_sum_convolution,
    evaluate_t5f_multi_vertical_accumulators,
    evaluate_t5g_barrier_vs_expiry_reflection_rv,
    evaluate_t5h_esports_postmap1_and_combat_trees,
    evaluate_t5i_negrisk_elimination_spillover,
    _T4D_ALLOWED_LOW_FEE_TYPES,
    _T4D_SUBJECTIVE_BLOCK_WORDS,
    is_t5j_hyp012r_fundamental_excluded,
    evaluate_t5j_zero_fee_upspike_fade_and_polarity,
    compute_btc_polymarket_vol_ratio,
    evaluate_t6a_soccer_dixon_coles_tree_rv,
    evaluate_t6b_touch_barrier_surface_and_term_rv,
    evaluate_t6c_ornn_compute_ladder_and_term_rv,
    evaluate_t6d_us_sports_ml_spread_triangle_rv,
    evaluate_t6e_partition_cdf_probit_spline_rv,
    evaluate_t7a_esports_live_map1_and_series_triangle_rv,
    evaluate_t7b_sports_halftime_and_team_total_tree_rv,
    evaluate_t7c_kalshi_extended_oracle_rv,
    evaluate_t7d_survival_hazard_and_fdv_surface_rv,
    compute_tennis_tree_fair_prob,
    devig_kalshi_three_way_soccer,
    evaluate_t7e_crypto_price_partition_rv,
    evaluate_t7e_crypto_updown_intraday_drift,
    evaluate_t7f_cross_asset_btc_calibrated_surface_rv,
    compute_multi_venue_bl_consensus,
    cornish_fisher_digital_above_prob,
    evaluate_t8a_kalshi_extended_esports_oracle,
    evaluate_t8b_kalshi_tennis_sharp_oracle,
    evaluate_t8c_kalshi_eu_soccer_oracle,
    evaluate_t8d_tennis_tree_rv,
    evaluate_t9e_kalshi_movies_tech_ndx_oracle,
    evaluate_t9j_equity_commodity_midrange_skew_rv,
    evaluate_t9k_multi_venue_crypto_smile_consensus,
    evaluate_t9l_sibling_validated_liquidity_snapback,
    extract_question_date_ymd,
    extract_question_deadline_ymd,
    grade_barbell_track,
    has_negation_polarity,
    invert_bo3_match_prob,
    invert_bo5_match_prob,
    is_decreasing_survival_question,
    kalshi_weather_bracket_implied_bid_ask,
    lognormal_barrier_hit_prob,
    lognormal_range_expiry_prob,
    nfl_key_number_margin_prob,
    nhl_poisson_puckline_prob,
    norm_cdf,
    norm_ppf,
    parse_altcoin_question,
    parse_clob_book_payload,
    parse_count_bucket_bounds,
    parse_crypto_updown_asset,
    parse_earthquake_question,
    parse_equity_commodity_question,
    parse_fdv_mcap_strike_question,
    parse_fed_decision_bucket,
    parse_iso_ts,
    parse_kalshi_event_ticker_date_ymd,
    parse_ornn_markdown_history,
    parse_ornn_market_question,
    parse_sports_alt_line,
    parse_temp_bucket_f,
    parse_temp_bucket_with_tails_c,
    parse_touch_barrier_ladder_question,
    poisson_binomial_pmf,
    power_devig_probs,
    resolve_canonical_fee_params,
    sf,
    skew_index_to_gamma1,
    tennis_player_name_matches,
)
from src.polymarket_research.r0_shadow_tournament_models import (  # noqa: E402
    R0_TOURNAMENT_TRACK_IDS,
    R0_TOURNAMENT_TRACK_SET,
    compute_r0_buy_eff_px,
    evaluate_r0_08_deadline_survival_event,
    evaluate_r0_10_earthquake_ladder_event,
    evaluate_r0_11_ornn_strike_monotonicity,
    evaluate_r0_12_macro_threshold_event,
    evaluate_r0_26_ufc_combat_trees,
    evaluate_r0_27_ornn_arithmetic_floor_locks,
    evaluate_r0_28_usgs_exceeded_count_locks,
    evaluate_r0_29_xtracker_exceeded_count_locks,
    evaluate_r0_30_metar_strict_exceeded_locks,
    evaluate_r0_31_official_final_scoreboard_bonds,
    evaluate_r0_32_cross_event_duplicate_parity,
    evaluate_r0_33_tennis_set_dominance_boxes,
    evaluate_r0_34_soccer_dc_and_clean_sheet_boxes,
    evaluate_r0_35_player_prop_monotonicity_boxes,
    evaluate_r0_36_box_office_and_steam_locks,
    evaluate_r0_esports_boxes,
    evaluate_r0_negrisk_partition_event,
    evaluate_r0_soccer_paired_trees,
    evaluate_r0_us_sports_and_alt_trees,
    parse_box_office_mojo_weekend_html,
    scan_r0_price_family_models,
    simulate_l2_buy_exact_net_shares,
)
from src.polymarket_research.sleeve_registry import BARBELL_TRACK_TO_LIVE_SLEEVE  # noqa: E402

DEFAULT_OUT_DIR = REPO_ROOT / "data" / "barbell_shadow_arena"

# S4A is structurally impossible on Polymarket's mirrored binary books (see run_cycle_with_data §2).
S4A_RETIRED_STRUCTURAL: bool = True

# PCL-069 / PCL-070: Promoted live Barbell tracks prioritized in `live_graduated_signals.jsonl` ring buffer
# so high-frequency unpromoted shadow tracks (`T5D`, `T5F`, etc.) can NEVER crowd out live tracks!
PROMOTED_LIVE_BARBELL_TRACKS: FrozenSet[str] = frozenset({
    "T2C_DERIBIT_IV_AND_MACRO_LADDERS",
    "T2E_EQUITY_COMMODITY_IV_NO",
    "T4G_ESPORTS_BO3_MATH_RV",
    "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
    "T4C_MIDRANGE_DERIBIT_IV_SKEW",
    "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV",
    "T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES",
    "T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY",
    "T3E_LIVE_METAR_WEATHER_LOCK",
})

DERIBIT_USDC_LINEAR_ASSETS: FrozenSet[str] = frozenset({"SOL", "XRP", "HYPE", "AVAX", "TRX"})

# Tier 2 live-arena pruning & PCL-084 archive: pause structurally fake/impossible, contaminated-history,
# negative-EV, or 0-signal shadow tracks in production `main()` runtime to eliminate HTTP/CPU waste and
# block selective auto-canary promotion off tainted pre-fix shadow data, while preserving all unit tests
# and continuing to settle any pre-existing open positions cleanly.
PAUSED_LIVE_SHADOW_TRACKS: FrozenSet[str] = frozenset({
    "S1_INPLAY_DELAY_MM",
    "S2_NEGRISK_PRESPLIT_YES",
    "S3_IPO_ANCHORED_FIRST_PRICER",
    "S4A_DISPUTED_COMPLETE_SET_MERGE",
    "T2D_MENTIONS_AND_HAWKES_COUNTS",
    "T2G_ALTCOIN_CONSERVATIVE_VOL_NO",
    "T3A_HRRR_WEATHER_NO",
    "T3A_GLOBAL_ENSEMBLE_WEATHER_NO",
    "T3B_P4_PREMATURE_UMA_PANIC",
    "T3C_SIBLING_LIQUIDITY_VACUUM",
    "T4B_STRIKE_LADDER_CONVEXITY_RV",
    "T4D_FAVORITE_LONGSHOT_BIAS_NO",
    "T4E_SPORTS_HEAVY_FAV_MAKER",
    "T4F_LIVE_SCOREBOARD_WINPROB",
    "T4H_KALSHI_ORACLE_LAG",
    "T5C_SPORTS_ALT_LINE_CURVE_RV",
    "T5I_NEGRISK_ELIMINATION_SPILLOVER",
    "T6B_TOUCH_BARRIER_SURFACE_AND_TERM_RV",
    "T6E_PARTITION_CDF_PROBIT_SPLINE_RV",
})

# PCL-086: Sub-engines disabled in production `main()` due to verified structural oracle/latency basis:
#   - `KALSHI_WEATHER_{ORACLE_TAKER,0FEE_MAKER,ORACLE_MAKER}`: Kalshi NWS CLI 1m peak vs Polymarket :53 METAR (`0W/8L -$183.41` shadow, matching PCL-074 live off)
#   - `UPDOWN_INTRADAY_BS_DRIFT`: 45s-lagged Binance REST + 1d IV vs sub-second Chainlink streams (`0W/9L -$124.40`, `BSS=-0.620`)
PAUSED_LIVE_SHADOW_SUBENGINES: FrozenSet[str] = frozenset({
    "KALSHI_WEATHER_ORACLE_TAKER",
    "KALSHI_WEATHER_0FEE_MAKER",
    "KALSHI_WEATHER_ORACLE_MAKER",
    "UPDOWN_INTRADAY_BS_DRIFT",
})

# Static fallback UTC offsets (seconds) for `GLOBAL_WEATHER_STATIONS` so `T3E_LIVE_METAR_WEATHER_LOCK`
# operates with ZERO Open-Meteo dependency even when `T3A_GLOBAL_ENSEMBLE_WEATHER_NO` is paused.
_STATIC_STATION_TZ_OFFSETS: Dict[str, int] = {
    code: int(round(lon / 15.0)) * 3600
    for code, (_lat, lon, _al) in GLOBAL_WEATHER_STATIONS.items()
}
_STATIC_STATION_TZ_OFFSETS.update({
    "KLGA": -18000, "KJFK": -18000, "KATL": -18000, "KORD": -21600, "KDAL": -21600,
    "KDFW": -21600, "KHOU": -21600, "KAUS": -21600, "KDEN": -25200, "KSEA": -28800,
    "KLAX": -28800, "KSFO": -28800, "KMIA": -18000, "CYYZ": -18000, "MMMX": -21600,
    "MPMG": -18000, "SAEZ": -10800, "SBGR": -10800, "EGLC": 0, "LFPB": 3600,
    "LEMD": 3600, "EDDM": 3600, "LIMC": 3600, "EPWA": 3600, "EHAM": 3600,
    "EFHK": 7200, "LLBG": 7200, "FACT": 7200, "LTFM": 10800, "LTAC": 10800,
    "UUWW": 10800, "OEJN": 10800, "VILK": 19800, "WSSS": 28800, "HKO": 28800,
    "ZBAA": 28800, "ZSPD": 28800, "ZHHH": 28800, "ZGGG": 28800, "RKSI": 32400,
    "RKPK": 32400, "RJTT": 32400, "NZWN": 46800,
    "ZUUU": 28800, "RCSS": 28800, "ZGSZ": 28800, "ZUCK": 28800, "ZSQD": 28800, "WMKK": 28800,
})

ALLOWED_PUBLIC_HOSTS = frozenset({
    "gamma-api.polymarket.com",
    "clob.polymarket.com",
    "data-api.polymarket.com",
    "www.deribit.com",
    "site.api.espn.com",
    "api.open-meteo.com",
    "ensemble-api.open-meteo.com",
    "xtracker.polymarket.com",
    "query1.finance.yahoo.com",
    "api.binance.com",
    "aviationweather.gov",
    "api.elections.kalshi.com",
    "data.ornn.com",
    "earthquake.usgs.gov",
    # PCL-095 Wave-8 unauthenticated public read-only feeds (HTTP 200 verified from europe-north1-b)
    "www.okx.com",
    "api.bybit.com",
    "www.boxofficemojo.com",
    "api.steampowered.com",
})

FORBIDDEN_PATH_SUBSTRINGS = (
    "/order",
    "/orders",
    "/cancel",
    "/cancel-all",
    "/cancel-market-orders",
    "/auth/",
    "/data/orders",
    "/data/trades",
    "/balance-allowance",
    "/submit",
    "/relay",
)

_SENSITIVE_ENV_TOKENS = ("PRIVATE_KEY", "SECRET", "PASSPHRASE", "MNEMONIC", "EXECUTION_LIVE_CONFIRMED")


class BarbellShadowIsolationError(RuntimeError):
    """Raised immediately on any attempt to touch order/signing endpoints or production state paths."""


class BarbellStopRequested(BaseException):
    """Cooperative shutdown interrupt raised between/before HTTP phases when SIGTERM/SIGINT arrives."""


_COOP_STOP_CHECK_CTX: contextvars.ContextVar[Optional[Callable[[], bool]]] = contextvars.ContextVar(
    "barbell_coop_stop_check", default=None
)
_HTTP_TIMEOUT_CAP_CTX: contextvars.ContextVar[Optional[float]] = contextvars.ContextVar(
    "barbell_http_timeout_cap", default=None
)


def strip_sensitive_env_inplace() -> int:
    removed = 0
    for k in list(os.environ.keys()):
        ku = k.upper()
        if ku.startswith(("POLY_", "POLYGON_", "HYPERLIQUID_")) or any(t in ku for t in _SENSITIVE_ENV_TOKENS):
            os.environ.pop(k, None)
            removed += 1
    os.environ["PAA_SIGNING_DISABLED"] = "1"
    return removed


def assert_public_readonly_url(method: str, url: str) -> None:
    m = str(method or "GET").strip().upper()
    parsed = urllib.parse.urlparse(str(url or ""))
    host = (parsed.hostname or "").lower()
    path = (parsed.path or "").lower()
    if parsed.scheme != "https" or host not in ALLOWED_PUBLIC_HOSTS:
        raise BarbellShadowIsolationError(f"Blocked non-allowlisted host/scheme: {method} {url}")
    if any(bad in path for bad in FORBIDDEN_PATH_SUBSTRINGS):
        raise BarbellShadowIsolationError(f"Blocked forbidden endpoint path: {method} {url}")
    if m == "GET":
        return
    if m == "POST" and host == "clob.polymarket.com" and path.rstrip("/") == "/books":
        return
    raise BarbellShadowIsolationError(f"Blocked non-readonly HTTP method: {method} {url}")


def assert_safe_output_path(path: Path, allowed_root: Path) -> None:
    rp = Path(path).resolve()
    ar = Path(allowed_root).resolve()
    prod_dir = (REPO_ROOT / "data" / "polymarket").resolve()
    cfg_dir = (REPO_ROOT / "config").resolve()
    if str(rp).startswith(str(prod_dir)) or str(rp).startswith(str(cfg_dir)):
        raise BarbellShadowIsolationError(f"Blocked write to protected production path: {rp}")
    try:
        rp.relative_to(ar)
    except ValueError as exc:
        raise BarbellShadowIsolationError(f"Output path {rp} escapes allowed sandbox {ar}") from exc


def measure_rss_mib() -> float:
    ps = Path("/proc/self/status")
    if ps.exists():
        try:
            for ln in ps.read_text(encoding="utf-8").splitlines():
                if ln.startswith("VmRSS:"):
                    return round(int(ln.split()[1]) / 1024.0, 2)
        except Exception:
            pass
    return 0.0


_LIBC = None
if os.name == "posix":
    try:
        _LIBC = ctypes.CDLL("libc.so.6")
    except Exception:
        _LIBC = None


def trim_memory() -> None:
    gc.collect()
    if _LIBC is not None:
        try:
            _LIBC.malloc_trim(0)
        except Exception:
            pass


def _utc_iso(ts: Optional[float] = None) -> str:
    return datetime.fromtimestamp(time.time() if ts is None else ts, tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")


def _atomic_write_text(path: Path, text: str, allowed_root: Path) -> None:
    assert_safe_output_path(path, allowed_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + f".{os.getpid()}.tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _append_jsonl(path: Path, rec: Mapping[str, Any], allowed_root: Path) -> None:
    assert_safe_output_path(path, allowed_root)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, sort_keys=True) + "\n")


def _http_json(
    url: str,
    *,
    method: str = "GET",
    body: Optional[Any] = None,
    timeout: float = 8.0,
) -> Any:
    stop_cb = _COOP_STOP_CHECK_CTX.get()
    if stop_cb is not None and stop_cb():
        raise BarbellStopRequested("Cooperative shutdown requested before HTTP JSON request")
    assert_public_readonly_url(method, url)
    headers = {
        "User-Agent": "DominusBarbellShadow/1.0",
        "Accept": "application/json",
        "Accept-Encoding": "gzip",
    }
    data_bytes: Optional[bytes] = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data_bytes = json.dumps(body).encode("utf-8")
    t_cap = _HTTP_TIMEOUT_CAP_CTX.get()
    eff_timeout = min(float(timeout), float(t_cap)) if (t_cap is not None and t_cap > 0.0) else float(timeout)
    req = urllib.request.Request(url, data=data_bytes, headers=headers, method=method.upper())
    with urllib.request.urlopen(req, timeout=eff_timeout) as resp:
        raw = resp.read()
        if str(resp.headers.get("Content-Encoding") or "").lower() == "gzip":
            raw = gzip.decompress(raw)
        return json.loads(raw.decode("utf-8"))


def _http_text(url: str, *, timeout: float = 8.0) -> str:
    stop_cb = _COOP_STOP_CHECK_CTX.get()
    if stop_cb is not None and stop_cb():
        raise BarbellStopRequested("Cooperative shutdown requested before HTTP text request")
    assert_public_readonly_url("GET", url)
    headers = {"User-Agent": "DominusBarbellShadow/1.0", "Accept-Encoding": "gzip"}
    t_cap = _HTTP_TIMEOUT_CAP_CTX.get()
    eff_timeout = min(float(timeout), float(t_cap)) if (t_cap is not None and t_cap > 0.0) else float(timeout)
    req = urllib.request.Request(url, headers=headers, method="GET")
    with urllib.request.urlopen(req, timeout=eff_timeout) as resp:
        raw = resp.read()
        if str(resp.headers.get("Content-Encoding") or "").lower() == "gzip":
            raw = gzip.decompress(raw)
        return raw.decode("utf-8", errors="replace")


# ---------------------------------------------------------------------------
# Public Live Feed Clients (`$0/mo`, Strict Read-Only Allowlist)
# ---------------------------------------------------------------------------

def _parse_json_list_field(val: Any) -> List[Any]:
    if isinstance(val, list):
        return val
    if isinstance(val, str):
        try:
            parsed = json.loads(val)
            if isinstance(parsed, list):
                return parsed
        except Exception:
            pass
    return []


def extract_yes_no_tokens(mkt: Mapping[str, Any]) -> Tuple[Optional[str], Optional[str]]:
    toks = _parse_json_list_field(mkt.get("clobTokenIds"))
    outs = [str(x).strip().lower() for x in _parse_json_list_field(mkt.get("outcomes"))]
    if len(toks) < 2:
        return None, None
    if len(outs) >= 2 and outs[0] == "no" and outs[1] == "yes":
        return str(toks[1]), str(toks[0])
    return str(toks[0]), str(toks[1])


DEFAULT_CLOB_BOOKS_CHUNK_SIZE: int = 100
DEFAULT_CLOB_BOOKS_FALLBACK_CHUNK_SIZE: int = 40
DEFAULT_CLOB_BOOKS_MAX_WORKERS: int = 3


def _fetch_clob_books_chunk(chunk: Sequence[str], now_ts: float) -> Optional[Dict[str, L2BookSnapshot]]:
    payload = [{"token_id": tid} for tid in chunk]
    resp = _http_json("https://clob.polymarket.com/books", method="POST", body=payload, timeout=10.0)
    if not isinstance(resp, list):
        return None
    sub_out: Dict[str, L2BookSnapshot] = {}
    for item in resp:
        if isinstance(item, Mapping):
            tid = str(item.get("asset_id") or item.get("token_id") or "")
            if tid:
                sub_out[tid] = parse_clob_book_payload(tid, item, ts=now_ts)
    return sub_out


def _fetch_clob_books_chunk_with_fallback(
    chunk: Sequence[str],
    now_ts: float,
    fallback_size: int = DEFAULT_CLOB_BOOKS_FALLBACK_CHUNK_SIZE,
) -> Dict[str, L2BookSnapshot]:
    try:
        got = _fetch_clob_books_chunk(chunk, now_ts)
        if got is not None:
            return got
    except BarbellStopRequested:
        raise
    except Exception:
        pass
    fb = max(1, int(fallback_size))
    if len(chunk) <= fb:
        return {}
    out_fb: Dict[str, L2BookSnapshot] = {}
    for j in range(0, len(chunk), fb):
        sub = chunk[j : j + fb]
        try:
            got_fb = _fetch_clob_books_chunk(sub, now_ts)
            if got_fb:
                out_fb.update(got_fb)
        except BarbellStopRequested:
            raise
        except Exception:
            continue
    return out_fb


def fetch_clob_books_batch(
    token_ids: Sequence[str],
    now_ts: float,
    *,
    chunk_size: int = DEFAULT_CLOB_BOOKS_CHUNK_SIZE,
    max_workers: int = DEFAULT_CLOB_BOOKS_MAX_WORKERS,
    fallback_chunk_size: int = DEFAULT_CLOB_BOOKS_FALLBACK_CHUNK_SIZE,
) -> Dict[str, L2BookSnapshot]:
    """
    PCL-095: Batched read-only `POST /books` hydration (`chunk_size=100`, live-benchmarked
    `145ms` vs `121ms` for `40` on `kraken-finland`, with automatic `40`-token sub-chunk fallback
    and conservative bounded `ThreadPoolExecutor(max_workers=3)` preserving contextvars).
    """
    out: Dict[str, L2BookSnapshot] = {}
    uniq = list(dict.fromkeys(str(t) for t in token_ids if t))
    if not uniq:
        return out
    cs = max(1, min(150, int(chunk_size)))
    chunks = [uniq[i : i + cs] for i in range(0, len(uniq), cs)]
    workers = max(1, min(4, int(max_workers), len(chunks)))
    if workers <= 1 or len(chunks) <= 1:
        for ch in chunks:
            out.update(_fetch_clob_books_chunk_with_fallback(ch, now_ts, fallback_size=fallback_chunk_size))
        return out
    stop_cb = _COOP_STOP_CHECK_CTX.get()
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = []
        for ch in chunks:
            if callable(stop_cb) and stop_cb():
                raise BarbellStopRequested()
            ctx = contextvars.copy_context()
            futs.append(pool.submit(ctx.run, _fetch_clob_books_chunk_with_fallback, ch, now_ts, fallback_chunk_size))
        for fut in futs:
            got = fut.result()
            if got:
                out.update(got)
    return out


def fetch_deribit_iv_snapshot() -> Dict[str, Dict[str, Any]]:
    """
    Fetches public BTC & ETH coin-settled options PLUS Deribit `currency=USDC` linear options
    (`SOL_USDC`, `XRP_USDC`, `HYPE_USDC`, `AVAX_USDC` in 1 single HTTP call, `$0/mo`).
    """
    result: Dict[str, Dict[str, Any]] = {}
    month_map = {
        "JAN": 1, "FEB": 2, "MAR": 3, "APR": 4, "MAY": 5, "JUN": 6,
        "JUL": 7, "AUG": 8, "SEP": 9, "OCT": 10, "NOV": 11, "DEC": 12,
    }
    now_ts = time.time()
    for ccy in ("BTC", "ETH"):
        try:
            idx_spot = 0.0
            try:
                idx_doc = _http_json(
                    f"https://www.deribit.com/api/v2/public/get_index_price?index_name={ccy.lower()}_usd",
                    timeout=5.0,
                )
                idx_res = idx_doc.get("result") if isinstance(idx_doc, Mapping) else None
                if isinstance(idx_res, Mapping):
                    idx_spot = sf(idx_res.get("index_price"))
            except Exception:
                idx_spot = 0.0

            doc = _http_json(
                f"https://www.deribit.com/api/v2/public/get_book_summary_by_currency?currency={ccy}&kind=option",
                timeout=8.0,
            )
            rows = doc.get("result") if isinstance(doc, Mapping) else []
            has_quote_fields = any(
                isinstance(r, Mapping) and ("bid_price" in r or "ask_price" in r)
                for r in (rows or [])
            )
            spot = idx_spot
            nearest_tte = 1e18
            nearest_upx = 0.0
            opts: List[Tuple[float, float, float]] = []  # (tte_days, strike, iv_dec)
            opts_rich: List[Tuple[float, float, float, float, float]] = []  # (tte_days, strike, iv_dec, bid_px, ask_px)
            for r in rows or []:
                if not isinstance(r, Mapping):
                    continue
                upx = sf(r.get("underlying_price"))
                iv = sf(r.get("mark_iv")) / 100.0
                iname = str(r.get("instrument_name") or "")
                m = re.match(rf"^{ccy}-(\d{{1,2}})([A-Z]{{3}})(\d{{2}})-(\d+)-(C|P)$", iname)
                if not m:
                    continue
                day, mon_s, yr2, k_s = int(m.group(1)), m.group(2), int(m.group(3)), float(m.group(4))
                mon = month_map.get(mon_s)
                if not mon:
                    continue
                exp_ts = datetime(2000 + yr2, mon, day, 8, 0, 0, tzinfo=timezone.utc).timestamp()
                tte_d = (exp_ts - now_ts) / 86400.0
                if upx > 0.0 and tte_d > 0.0 and tte_d < nearest_tte:
                    nearest_tte = tte_d
                    nearest_upx = upx
                if iv <= 0.05 or iv > 3.5:
                    continue
                if not (0.25 <= tte_d <= 35.0):
                    continue
                if has_quote_fields:
                    bid_px = sf(r.get("bid_price"), 0.0)
                    ask_px = sf(r.get("ask_price"), 0.0)
                    if bid_px <= 0.0 or ask_px <= bid_px:
                        continue
                    rel_sp = (ask_px - bid_px) / max(1e-9, 0.5 * (bid_px + ask_px))
                    if rel_sp > 0.60:
                        continue
                    opts.append((tte_d, k_s, iv))
                    opts_rich.append((tte_d, k_s, iv, bid_px, ask_px))
                else:
                    opts.append((tte_d, k_s, iv))
            spot_source = "deribit_index" if idx_spot > 0.0 else "nearest_option_underlying"
            if spot <= 0.0 and nearest_upx > 0.0:
                spot = nearest_upx
            if spot > 0.0 and opts:
                entry: Dict[str, Any] = {"spot": spot, "spot_source": spot_source, "options": opts, "ts": now_ts}
                if opts_rich:
                    entry["options_rich"] = opts_rich
                result[ccy] = entry
        except Exception:
            continue

    # PCL-069 Tier-2: Single HTTP call covers ALL Deribit USDC linear options (`SOL`, `XRP`, `HYPE`, `AVAX`)!
    try:
        usdc_doc = _http_json(
            "https://www.deribit.com/api/v2/public/get_book_summary_by_currency?currency=USDC&kind=option",
            timeout=9.0,
        )
        usdc_rows = usdc_doc.get("result") if isinstance(usdc_doc, Mapping) else []
        by_base: Dict[str, List[Mapping[str, Any]]] = {}
        _usdc_pat = re.compile(
            r"^(SOL|XRP|HYPE|AVAX|TRX)_USDC-(\d{1,2})([A-Z]{3})(\d{2})-(\d+(?:[d.]\d+)?)-(C|P)$"
        )
        for r in usdc_rows or []:
            if not isinstance(r, Mapping):
                continue
            iname = str(r.get("instrument_name") or "")
            m_u = _usdc_pat.match(iname)
            if not m_u:
                continue
            base_ccy = m_u.group(1)
            by_base.setdefault(base_ccy, []).append(r)

        for base_ccy, b_rows in by_base.items():
            has_q = any(("bid_price" in r or "ask_price" in r) for r in b_rows)
            nearest_tte_u = 1e18
            nearest_upx_u = 0.0
            opts_u: List[Tuple[float, float, float]] = []
            opts_rich_u: List[Tuple[float, float, float, float, float]] = []
            for r in b_rows:
                iname = str(r.get("instrument_name") or "")
                m_u = _usdc_pat.match(iname)
                if not m_u:
                    continue
                day_u, mon_su, yr2_u = int(m_u.group(2)), m_u.group(3), int(m_u.group(4))
                mon_u = month_map.get(mon_su)
                if not mon_u:
                    continue
                try:
                    k_u = float(m_u.group(5).replace("d", "."))
                except ValueError:
                    continue
                if k_u <= 0.0:
                    continue
                exp_ts_u = datetime(2000 + yr2_u, mon_u, day_u, 8, 0, 0, tzinfo=timezone.utc).timestamp()
                tte_du = (exp_ts_u - now_ts) / 86400.0
                upx_u = sf(r.get("underlying_price"))
                if upx_u > 0.0 and tte_du > 0.0 and tte_du < nearest_tte_u:
                    nearest_tte_u = tte_du
                    nearest_upx_u = upx_u
                iv_u = sf(r.get("mark_iv")) / 100.0
                if iv_u <= 0.05 or iv_u > 3.5 or not (0.25 <= tte_du <= 35.0):
                    continue
                if has_q:
                    bid_u = sf(r.get("bid_price"), 0.0)
                    ask_u = sf(r.get("ask_price"), 0.0)
                    if bid_u <= 0.0 or ask_u <= bid_u:
                        continue
                    rel_sp_u = (ask_u - bid_u) / max(1e-9, 0.5 * (bid_u + ask_u))
                    if rel_sp_u > 0.60:
                        continue
                    opts_u.append((tte_du, k_u, iv_u))
                    opts_rich_u.append((tte_du, k_u, iv_u, bid_u, ask_u))
                else:
                    opts_u.append((tte_du, k_u, iv_u))
            if nearest_upx_u > 0.0 and opts_u:
                ent_u: Dict[str, Any] = {
                    "spot": round(nearest_upx_u, 6),
                    "spot_source": "deribit_usdc_underlying",
                    "settlement_currency": "USDC",
                    "options": opts_u,
                    "ts": now_ts,
                }
                if opts_rich_u:
                    ent_u["options_rich"] = opts_rich_u
                result[base_ccy] = ent_u
    except Exception:
        pass
    return result


def lookup_deribit_iv(snap: Mapping[str, Any], strike: float, tte_days: float) -> Optional[float]:
    """
    Interpolates Deribit implied volatility across strike (`log(K)`) and expiry (`T`) using
    total variance `w(K, T) = iv^2 * T`. Supports 3-tuple `(tte, k, iv)` and 4/5-tuple
    `(tte, k, iv, bid, ask)` entries (filtering invalid bid/ask quotes when present).
    """
    if not isinstance(snap, Mapping) or strike <= 0.0 or tte_days <= 0.0:
        return None
    raw_opts = snap.get("options") or snap.get("options_rich") or []
    if not raw_opts:
        return None

    valid_opts: List[Tuple[float, float, float]] = []
    for item in raw_opts:
        if not isinstance(item, (tuple, list)) or len(item) < 3:
            continue
        o_tte = sf(item[0], -1.0)
        o_k = sf(item[1], -1.0)
        o_iv = sf(item[2], -1.0)
        if len(item) >= 5:
            o_bid = sf(item[3], 0.0)
            o_ask = sf(item[4], 0.0)
            if o_bid <= 0.0 or o_ask <= o_bid:
                continue
            rel_sp = (o_ask - o_bid) / max(1e-9, 0.5 * (o_bid + o_ask))
            if rel_sp > 0.60:
                continue
        elif len(item) == 4:
            o_bid = sf(item[3], 0.0)
            if o_bid <= 0.0:
                continue
        if o_tte <= 0.0 or o_k <= 0.0 or not (0.05 < o_iv <= 3.5):
            continue
        valid_opts.append((o_tte, o_k, o_iv))

    if not valid_opts:
        return None

    t_req = float(tte_days)
    k_req = float(strike)
    nearest_t_dist = min(abs(o_tte - t_req) / max(1.0, t_req) for o_tte, _, _ in valid_opts)
    nearest_log_m = min(abs(math.log(o_k / k_req)) for _, o_k, _ in valid_opts)
    if nearest_t_dist > 1.5 or nearest_log_m > 0.65:
        return None

    # Group valid options by expiry `tte` (tolerance <= 0.05d)
    valid_opts.sort(key=lambda x: (x[0], x[1]))
    exp_groups: List[List[Tuple[float, float, float]]] = []
    for opt in valid_opts:
        if not exp_groups or abs(opt[0] - exp_groups[-1][0][0]) > 0.05:
            exp_groups.append([opt])
        else:
            exp_groups[-1].append(opt)

    log_k_req = math.log(k_req)
    w_by_expiry: List[Tuple[float, float]] = []
    for grp in exp_groups:
        # Exclude expiry groups whose nearest strike exceeds log-moneyness sanity bound
        if min(abs(math.log(ok / k_req)) for _, ok, _ in grp) > 0.65:
            continue
        t_grp = sum(x[0] for x in grp) / len(grp)
        if abs(t_grp - t_req) / max(1.0, t_req) > 1.5:
            continue
        # Deduplicate strikes (e.g., Call & Put at same strike) by averaging IV
        by_strike: Dict[float, List[float]] = {}
        for _, ok, oiv in grp:
            by_strike.setdefault(round(ok, 6), []).append(oiv)
        pts = sorted(
            (math.log(k_u), ((sum(ivs) / len(ivs)) ** 2) * t_grp)
            for k_u, ivs in by_strike.items()
        )
        if not pts:
            continue
        if len(pts) == 1 or log_k_req <= pts[0][0]:
            w_k = pts[0][1]
        elif log_k_req >= pts[-1][0]:
            w_k = pts[-1][1]
        else:
            w_k = pts[-1][1]
            for idx_k in range(len(pts) - 1):
                lk0, w0 = pts[idx_k]
                lk1, w1 = pts[idx_k + 1]
                if lk0 <= log_k_req <= lk1:
                    alpha_k = (log_k_req - lk0) / max(1e-12, lk1 - lk0)
                    w_k = (1.0 - alpha_k) * w0 + alpha_k * w1
                    break
        w_by_expiry.append((t_grp, max(1e-8, w_k)))

    if not w_by_expiry:
        return None
    w_by_expiry.sort(key=lambda x: x[0])

    if len(w_by_expiry) == 1 or t_req <= w_by_expiry[0][0]:
        t0, w0 = w_by_expiry[0]
        return math.sqrt(max(1e-6, w0) / max(1e-5, t0))
    if t_req >= w_by_expiry[-1][0]:
        t_last, w_last = w_by_expiry[-1]
        return math.sqrt(max(1e-6, w_last) / max(1e-5, t_last))

    for idx_t in range(len(w_by_expiry) - 1):
        t1, w1 = w_by_expiry[idx_t]
        t2, w2 = w_by_expiry[idx_t + 1]
        if t1 <= t_req <= t2:
            alpha_t = (t_req - t1) / max(1e-9, t2 - t1)
            w_interp = (1.0 - alpha_t) * w1 + alpha_t * w2
            return math.sqrt(max(1e-6, w_interp) / max(1e-5, t_req))
    return None


def lookup_deribit_iv_and_skew(
    snap: Mapping[str, Any],
    strike: float,
    tte_days: float,
    rel_dk: float = 0.02,
) -> Tuple[Optional[float], float, Optional[float], Optional[float], float]:
    """
    Returns `(iv_mid, d_sigma_dK, iv_lo, iv_hi, dk_usd)` where `dk_usd = max(1.0, strike * rel_dk)`
    and `d_sigma_dK = (iv_hi - iv_lo) / (2 * dk_usd)` when both wing IVs exist (else `0.0`).
    """
    k_f = float(strike)
    dk_usd = max(1e-4, k_f * float(rel_dk))
    if k_f > 0.0 and dk_usd >= 0.5 * k_f:
        dk_usd = max(1e-4, 0.25 * k_f)
    iv_mid = lookup_deribit_iv(snap, k_f, tte_days)
    if iv_mid is None:
        return None, 0.0, None, None, dk_usd
    iv_lo = lookup_deribit_iv(snap, k_f - dk_usd, tte_days)
    iv_hi = lookup_deribit_iv(snap, k_f + dk_usd, tte_days)
    if iv_lo is not None and iv_hi is not None and dk_usd > 0.0:
        d_sigma_dk = (iv_hi - iv_lo) / (2.0 * dk_usd)
    else:
        d_sigma_dk = 0.0
    return iv_mid, d_sigma_dk, iv_lo, iv_hi, dk_usd


def lookup_deribit_atm_iv(snap: Optional[Mapping[str, Any]], tte_days: float) -> Optional[float]:
    """Returns ATM implied volatility from a Deribit snapshot (`ETH` used as altcoin vol floor)."""
    if not isinstance(snap, Mapping):
        return None
    spot = sf(snap.get("spot"))
    if spot <= 0.0:
        return None
    return lookup_deribit_iv(snap, spot, tte_days)


def _bl_digital_above_from_smile(
    *,
    spot: float,
    strike: float,
    tte_days: float,
    iv_annual: float,
    d_sigma_dk: Optional[float] = None,
    iv_lo: Optional[float] = None,
    iv_hi: Optional[float] = None,
    dk_usd: Optional[float] = None,
) -> Optional[float]:
    """
    PCL-069 / PCL-080: Exact `mult=1.0` Breeden-Litzenberger digital `P(S_T > strike)`:
    uses centered vanilla call-spread finite difference `(C(K-dK, iv_lo) - C(K+dK, iv_hi)) / (2*dK)`
    when smile wings exist, else skew-adjusted `N(d2) - S * phi(d1) * sqrt(T) * (dsigma/dK)`.
    Matches `evaluate_t4c_midrange_deribit_iv_skew._digital_above_prob(..., mult=1.0)` directly.
    Returns value clamped to `[0.0, 1.0]`, or `None` if inputs are invalid.
    """
    s_val = float(spot)
    k_val = float(strike)
    tte_f = float(tte_days)
    iv_f = float(iv_annual)
    if s_val <= 0.0 or k_val <= 0.0 or tte_f <= 0.0 or iv_f <= 0.05:
        return None
    t_yr = max(1e-5, tte_f / 365.0)
    rt_t = math.sqrt(t_yr)
    if (
        iv_lo is not None
        and iv_hi is not None
        and dk_usd is not None
        and float(dk_usd) > 0.0
        and (k_val - float(dk_usd)) > 0.0
        and float(iv_lo) > 0.01
        and float(iv_hi) > 0.01
    ):
        dk_f = float(dk_usd)

        def _bs_c(kk: float, sig: float) -> float:
            s_rt = max(1e-9, sig * rt_t)
            d1_c = (math.log(s_val / kk) + 0.5 * sig * sig * t_yr) / s_rt
            d2_c = d1_c - s_rt
            return s_val * norm_cdf(d1_c) - kk * norm_cdf(d2_c)

        p_fd = (
            _bs_c(k_val - dk_f, max(0.05, float(iv_lo)))
            - _bs_c(k_val + dk_f, max(0.05, float(iv_hi)))
        ) / (2.0 * dk_f)
        return max(0.0, min(1.0, p_fd))
    sig_rt = max(1e-9, iv_f * rt_t)
    d2 = (math.log(s_val / k_val) - 0.5 * iv_f * iv_f * t_yr) / sig_rt
    d1 = d2 + sig_rt
    phi_d1 = math.exp(-0.5 * d1 * d1) / math.sqrt(2.0 * math.pi)
    slope_eff = float(d_sigma_dk) if d_sigma_dk is not None else 0.0
    p_bl = norm_cdf(d2) - (s_val * phi_d1 * rt_t) * slope_eff
    return max(0.0, min(1.0, p_bl))


def _deribit_bl_digital_above_prob(
    ds: Optional[Mapping[str, Any]],
    strike: float,
    tte_days: float,
) -> Optional[float]:
    """
    PCL-069 (`T4B` Deribit Wing-Disagreement Veto): Computes Breeden-Litzenberger / BS digital
    `P(S_T > strike)` from a live Deribit asset snapshot (`BTC`/`ETH`/`SOL`/`XRP`/`HYPE`/`AVAX`)
    using centered vanilla call-spread finite difference when smile wings exist, else skew-adjusted
    `N(d2) - S * phi(d1) * sqrt(T) * (dsigma/dK)`. Returns `None` if Deribit spot/IV unavailable.
    """
    if not isinstance(ds, Mapping) or float(strike) <= 0.0 or float(tte_days) <= 0.0:
        return None
    spot = sf(ds.get("spot"), 0.0)
    if spot <= 0.0:
        return None
    iv, d_sigma_dk, iv_lo, iv_hi, dk_usd = lookup_deribit_iv_and_skew(ds, float(strike), float(tte_days))
    if iv is None or iv <= 0.05:
        return None
    p_raw = _bl_digital_above_from_smile(
        spot=spot,
        strike=float(strike),
        tte_days=float(tte_days),
        iv_annual=float(iv),
        d_sigma_dk=d_sigma_dk,
        iv_lo=iv_lo,
        iv_hi=iv_hi,
        dk_usd=dk_usd,
    )
    if p_raw is None:
        return None
    return max(0.001, min(0.999, p_raw))


def _logit_prob(p: float) -> float:
    pc = max(1e-4, min(1.0 - 1e-4, float(p)))
    return math.log(pc / (1.0 - pc))


def is_t4b_deribit_wing_vetoed(
    p_side_4b: float,
    p_der_side: Optional[float],
    *,
    max_abs_gap: float = 0.05,
    rel_tail_frac: float = 0.30,
    max_logit_gap: float = 0.25,
) -> bool:
    """
    Probability-scaled & log-odds Deribit wing veto for `T4B`.
    Prevents thin tail errors (e.g. `0.187` vs `0.107`, `+7.99c` / `+75%` relative)
    from slipping past a flat `8c` cap, while bounding belly discrepancies to `<= 5c`.
    """
    if p_der_side is None:
        return False
    p_der_c = max(1e-4, min(1.0 - 1e-4, float(p_der_side)))
    p_4b_c = max(1e-4, min(1.0 - 1e-4, float(p_side_4b)))
    prob_gap = p_4b_c - p_der_c
    prob_limit = min(float(max_abs_gap), float(rel_tail_frac) * min(p_der_c, 1.0 - p_der_c))
    logit_gap = _logit_prob(p_4b_c) - _logit_prob(p_der_c)
    return (prob_gap > prob_limit) or (logit_gap >= float(max_logit_gap))


_ESPN_BASE = "https://site.api.espn.com/apis/site/v2/sports"
# (league_tag, scoreboard_url, is_three_way_1x2). NCAAB uses `groups=50` (all Division I) because the
# default scoreboard only lists a handful of featured games; CFB default group is FBS.
ESPN_SCOREBOARD_ENDPOINTS: Tuple[Tuple[str, str, bool], ...] = (
    ("NBA", f"{_ESPN_BASE}/basketball/nba/scoreboard", False),
    ("NHL", f"{_ESPN_BASE}/hockey/nhl/scoreboard", False),
    ("NFL", f"{_ESPN_BASE}/football/nfl/scoreboard", False),
    ("NCAAB", f"{_ESPN_BASE}/basketball/mens-college-basketball/scoreboard?groups=50&limit=200", False),
    ("NCAAW", f"{_ESPN_BASE}/basketball/womens-college-basketball/scoreboard?groups=50&limit=200", False),
    ("CFB", f"{_ESPN_BASE}/football/college-football/scoreboard", False),
    ("EPL", f"{_ESPN_BASE}/soccer/eng.1/scoreboard", True),
    ("EFL", f"{_ESPN_BASE}/soccer/eng.2/scoreboard", True),
    ("LALIGA", f"{_ESPN_BASE}/soccer/esp.1/scoreboard", True),
    ("SERIEA", f"{_ESPN_BASE}/soccer/ita.1/scoreboard", True),
    ("BUNDESLIGA", f"{_ESPN_BASE}/soccer/ger.1/scoreboard", True),
    ("LIGUE1", f"{_ESPN_BASE}/soccer/fra.1/scoreboard", True),
    ("PRIMEIRA", f"{_ESPN_BASE}/soccer/por.1/scoreboard", True),
    ("UCL", f"{_ESPN_BASE}/soccer/uefa.champions/scoreboard", True),
    ("UEL", f"{_ESPN_BASE}/soccer/uefa.europa/scoreboard", True),
    ("MLS", f"{_ESPN_BASE}/soccer/usa.1/scoreboard", True),
)


def _espn_ml_odds(o0: Mapping[str, Any], side: str) -> float:
    """American moneyline for `home` / `away` / `draw` from an ESPN odds block (`0.0` when OFF/missing)."""
    if side in ("home", "away"):
        v = sf(((o0.get(f"{side}TeamOdds") or {}) if isinstance(o0.get(f"{side}TeamOdds"), Mapping) else {}).get("moneyLine"), 0.0)
    else:
        v = sf(((o0.get("drawOdds") or {}) if isinstance(o0.get("drawOdds"), Mapping) else {}).get("moneyLine"), 0.0)
    if v == 0.0:
        ml_obj = o0.get("moneyline") if isinstance(o0.get("moneyline"), Mapping) else {}
        v = sf((((ml_obj.get(side) or {}).get("close") or {}).get("odds")), 0.0)
    return v


def parse_espn_devigged_moneyline(
    o0: Mapping[str, Any], *, three_way: bool
) -> Tuple[Optional[float], Optional[float], Optional[float]]:
    """Returns de-vigged `(p_home, p_away, p_draw)`; `p_draw` is `None` for two-way sports."""
    ph_raw = american_odds_to_implied_prob(_espn_ml_odds(o0, "home"))
    pa_raw = american_odds_to_implied_prob(_espn_ml_odds(o0, "away"))
    if ph_raw is None or pa_raw is None:
        return None, None, None
    if three_way:
        pd_raw = american_odds_to_implied_prob(_espn_ml_odds(o0, "draw"))
        if pd_raw is None:
            return None, None, None
        dv3 = devig_multi_way_power((ph_raw, pa_raw, pd_raw))
        if dv3 is None:
            return None, None, None
        return dv3[0], dv3[1], dv3[2]
    dv = devig_two_way_power(ph_raw, pa_raw)
    if dv is None:
        return None, None, None
    return dv[0], dv[1], None


def _parse_espn_american_odds(val: Any) -> Optional[float]:
    """Parses ESPN American odds strings (`"-116"`, `"+220"`, `"EVEN"`) into raw implied probability."""
    if val is None:
        return None
    s = str(val).strip().upper()
    if not s or s in ("OFF", "N/A", "NONE", "--"):
        return None
    if s in ("EVEN", "EV", "PK", "PICK"):
        return american_odds_to_implied_prob(100.0)
    try:
        num = float(s)
    except ValueError:
        return None
    return american_odds_to_implied_prob(num)


def _parse_espn_line_float(val: Any) -> Optional[float]:
    """Parses ESPN spread/total line strings (`"-3.5"`, `"+1.5"`, `"o222.5"`, `"u6.5"`, `"PK"`)."""
    if val is None:
        return None
    s = str(val).strip()
    if not s:
        return None
    su = s.upper()
    if su in ("PK", "PICK", "EVEN"):
        return 0.0
    if s[0] in ("o", "O", "u", "U"):
        s = s[1:].strip()
    try:
        return float(s)
    except ValueError:
        return None


def parse_espn_devigged_spread_and_total(o0: Mapping[str, Any]) -> Dict[str, Optional[float]]:
    """
    Extracts de-vigged full-game point-spread and Over/Under probabilities from ESPN `comp["odds"][0]`.
    Strictly fail-closed on missing odds, asymmetric lines, or abnormal overround outside `[0.98, 1.12]`.
    """
    out: Dict[str, Optional[float]] = {
        "home_spread_line": None,
        "away_spread_line": None,
        "p_home_spread": None,
        "p_away_spread": None,
        "ou_line": None,
        "p_over": None,
        "p_under": None,
    }
    if not isinstance(o0, Mapping):
        return out

    # 1. Point spread (`pointSpread.{home,away}.close.{line,odds}` with fallback to `spread` + `spreadOdds`)
    ps = o0.get("pointSpread") if isinstance(o0.get("pointSpread"), Mapping) else {}
    h_close = ((ps.get("home") or {}).get("close") or {}) if isinstance(ps.get("home"), Mapping) else {}
    a_close = ((ps.get("away") or {}).get("close") or {}) if isinstance(ps.get("away"), Mapping) else {}
    h_line = _parse_espn_line_float(h_close.get("line")) if isinstance(h_close, Mapping) else None
    a_line = _parse_espn_line_float(a_close.get("line")) if isinstance(a_close, Mapping) else None
    ph_sp_raw = _parse_espn_american_odds(h_close.get("odds")) if isinstance(h_close, Mapping) else None
    pa_sp_raw = _parse_espn_american_odds(a_close.get("odds")) if isinstance(a_close, Mapping) else None
    if h_line is None and o0.get("spread") is not None:
        h_line = _parse_espn_line_float(o0.get("spread"))
        if h_line is not None and a_line is None:
            a_line = -h_line
    if ph_sp_raw is None:
        hto = o0.get("homeTeamOdds") if isinstance(o0.get("homeTeamOdds"), Mapping) else {}
        ph_sp_raw = _parse_espn_american_odds(hto.get("spreadOdds"))
    if pa_sp_raw is None:
        ato = o0.get("awayTeamOdds") if isinstance(o0.get("awayTeamOdds"), Mapping) else {}
        pa_sp_raw = _parse_espn_american_odds(ato.get("spreadOdds"))
    if (
        h_line is not None
        and a_line is not None
        and abs(h_line + a_line) <= 0.05
        and ph_sp_raw is not None
        and pa_sp_raw is not None
        and 0.98 <= (ph_sp_raw + pa_sp_raw) <= 1.12
    ):
        dv_sp = devig_two_way_power(ph_sp_raw, pa_sp_raw)
        if dv_sp is not None:
            out["home_spread_line"] = round(float(h_line), 2)
            out["away_spread_line"] = round(float(a_line), 2)
            out["p_home_spread"] = round(float(dv_sp[0]), 6)
            out["p_away_spread"] = round(float(dv_sp[1]), 6)

    # 2. Full-game Over/Under (`total.{over,under}.close.{line,odds}` with fallback to `overUnder` + `overOdds`/`underOdds`)
    tot = o0.get("total") if isinstance(o0.get("total"), Mapping) else {}
    o_close = ((tot.get("over") or {}).get("close") or {}) if isinstance(tot.get("over"), Mapping) else {}
    u_close = ((tot.get("under") or {}).get("close") or {}) if isinstance(tot.get("under"), Mapping) else {}
    ou_o = _parse_espn_line_float(o_close.get("line")) if isinstance(o_close, Mapping) else None
    ou_u = _parse_espn_line_float(u_close.get("line")) if isinstance(u_close, Mapping) else None
    po_raw = _parse_espn_american_odds(o_close.get("odds")) if isinstance(o_close, Mapping) else None
    pu_raw = _parse_espn_american_odds(u_close.get("odds")) if isinstance(u_close, Mapping) else None
    if ou_o is None and o0.get("overUnder") is not None:
        ou_o = _parse_espn_line_float(o0.get("overUnder"))
    if ou_u is None and ou_o is not None:
        ou_u = ou_o
    if po_raw is None:
        po_raw = _parse_espn_american_odds(o0.get("overOdds"))
    if pu_raw is None:
        pu_raw = _parse_espn_american_odds(o0.get("underOdds"))
    if (
        ou_o is not None
        and ou_u is not None
        and ou_o > 0.5
        and abs(ou_o - ou_u) <= 0.05
        and po_raw is not None
        and pu_raw is not None
        and 0.98 <= (po_raw + pu_raw) <= 1.12
    ):
        dv_tot = devig_two_way_power(po_raw, pu_raw)
        if dv_tot is not None:
            out["ou_line"] = round(float(ou_o), 2)
            out["p_over"] = round(float(dv_tot[0]), 6)
            out["p_under"] = round(float(dv_tot[1]), 6)
    return out


def _espn_team_aliases(team: Mapping[str, Any]) -> List[str]:
    out: List[str] = []
    for k in ("shortDisplayName", "displayName", "location", "name"):
        v = str(team.get(k) or "").strip()
        if v and v not in out:
            out.append(v)
    return out


def fetch_espn_sports_snapshot(
    endpoints: Sequence[Tuple[str, str, bool]] = ESPN_SCOREBOARD_ENDPOINTS,
    *,
    include_tomorrow_daily: bool = True,
) -> List[Dict[str, Any]]:
    """
    Fetches NBA/NHL/NFL/NCAAB/CFB + major soccer scoreboards with de-vigged moneylines/spreads/totals (`$0/mo`).
    PCL-068: Queries BOTH today (base URL) AND tomorrow US Eastern (`?dates=YYYYMMDD`) for daily-schedule
    leagues (non-NFL/CFB) so evening/night cycles never miss tomorrow's 20–50+ pregame NBA/NHL/NCAAB/Soccer slates!
    """
    games: List[Dict[str, Any]] = []
    seen_eids: Set[str] = set()
    tom_ymd = ""
    if include_tomorrow_daily:
        # US Eastern (~UTC-5) tomorrow date tag for ESPN scoreboard `?dates=YYYYMMDD`
        tom_ymd = datetime.fromtimestamp(time.time() - 5.0 * 3600.0 + 86400.0, tz=timezone.utc).strftime("%Y%m%d")

    for league, url, three_way in endpoints:
        urls_to_fetch = [url]
        if tom_ymd and str(league).upper() not in ("NFL", "CFB") and "dates=" not in url:
            sep = "&" if "?" in url else "?"
            urls_to_fetch.append(f"{url}{sep}dates={tom_ymd}")
        for req_url in urls_to_fetch:
            try:
                doc = _http_json(req_url, timeout=7.0)
                for ev in (doc.get("events") or []):
                    ev_key = f"{league}_{ev.get('id')}"
                    if ev_key in seen_eids:
                        continue
                    comp = (ev.get("competitions") or [{}])[0]
                    st_name = str(((comp.get("status") or {}).get("type") or {}).get("name") or "")
                    if st_name == "STATUS_SCHEDULED":
                        gstate = "PREGAME"
                    elif st_name == "STATUS_FINAL":
                        gstate = "FINAL"
                    elif st_name in ("STATUS_HALFTIME", "STATUS_END_PERIOD"):
                        gstate = "PAUSE"
                    elif st_name in ("STATUS_IN_PROGRESS", "STATUS_FIRST_HALF", "STATUS_SECOND_HALF"):
                        gstate = "LIVE"
                    else:
                        continue
                    comps = comp.get("competitors") or []
                    if len(comps) < 2:
                        continue
                    home = next((c for c in comps if c.get("homeAway") == "home"), comps[0])
                    away = next((c for c in comps if c.get("homeAway") == "away"), comps[1])
                    h_team = home.get("team") or {}
                    a_team = away.get("team") or {}
                    h_name = str(h_team.get("displayName") or "")
                    h_short = str(h_team.get("shortDisplayName") or h_name)
                    a_name = str(a_team.get("displayName") or "")
                    a_short = str(a_team.get("shortDisplayName") or a_name)

                    p_home: Optional[float] = None
                    p_away: Optional[float] = None
                    p_draw: Optional[float] = None
                    sp_tot: Dict[str, Optional[float]] = {
                        "home_spread_line": None,
                        "away_spread_line": None,
                        "p_home_spread": None,
                        "p_away_spread": None,
                        "ou_line": None,
                        "p_over": None,
                        "p_under": None,
                    }
                    odds_list = comp.get("odds") or []
                    if odds_list and isinstance(odds_list[0], Mapping):
                        p_home, p_away, p_draw = parse_espn_devigged_moneyline(odds_list[0], three_way=three_way)
                        if not three_way:
                            sp_tot = parse_espn_devigged_spread_and_total(odds_list[0])
                    st_obj = comp.get("status") if isinstance(comp.get("status"), Mapping) else {}
                    h_score_raw = home.get("score")
                    a_score_raw = away.get("score")
                    h_score = int(sf(h_score_raw, -1)) if h_score_raw not in (None, "") else None
                    a_score = int(sf(a_score_raw, -1)) if a_score_raw not in (None, "") else None
                    period_v = int(sf(st_obj.get("period"), 0))
                    clock_v = sf(st_obj.get("clock"), -1.0)
                    seen_eids.add(ev_key)
                    games.append({
                        "league": league,
                        "event_id": ev_key,
                        "game_state": gstate,
                        "start_ts": parse_iso_ts(ev.get("date") or comp.get("date")),
                        "home_name": h_name,
                        "home_short": h_short,
                        "away_name": a_name,
                        "away_short": a_short,
                        "home_aliases": _espn_team_aliases(h_team),
                        "away_aliases": _espn_team_aliases(a_team),
                        "three_way": bool(three_way),
                        "p_home": p_home,
                        "p_away": p_away,
                        "p_draw": p_draw,
                        "home_spread_line": sp_tot["home_spread_line"],
                        "away_spread_line": sp_tot["away_spread_line"],
                        "p_home_spread": sp_tot["p_home_spread"],
                        "p_away_spread": sp_tot["p_away_spread"],
                        "ou_line": sp_tot["ou_line"],
                        "p_over": sp_tot["p_over"],
                        "p_under": sp_tot["p_under"],
                        "home_score": h_score,
                        "away_score": a_score,
                        "period": period_v,
                        "clock_sec": clock_v if clock_v >= 0.0 else None,
                    })
            except Exception:
                continue
    return games


# ---------------------------------------------------------------------------
# Sports team-name matching (exact normalized side equality; no loose substrings)
# ---------------------------------------------------------------------------

_TEAM_STOPWORDS = frozenset({"fc", "cf", "afc", "sc", "ac", "the", "club", "cd", "rcd", "ssc", "as", "fk", "sk"})
_TEAM_ALIAS_CANON = {"uconn": "connecticut"}


def normalize_team_label(label: str, *, strip_club_tokens: bool = False) -> str:
    s = str(label or "").lower().replace("&", " ").replace("'", "").replace("’", "")
    s = re.sub(r"[^a-z0-9()]+", " ", s)
    toks = [t for t in s.split() if t]
    toks = [_TEAM_ALIAS_CANON.get(t, t) for t in toks]
    if strip_club_tokens:
        toks = [t for t in toks if t not in _TEAM_STOPWORDS]
    return " ".join(toks)


def team_label_matches(label: str, aliases: Sequence[str], *, allow_word_contains: bool = False) -> bool:
    """
    Exact normalized equality between a Polymarket side label and ANY ESPN alias. For 3-way soccer
    leagues (`allow_word_contains=True`) club tokens (`FC`, `AFC`, `CF`...) are stripped and a
    whole-word alias of >= 5 chars contained in the label also matches (e.g. `Sport Lisboa e Benfica`).
    """
    lab = normalize_team_label(label)
    lab_c = normalize_team_label(label, strip_club_tokens=True)
    if not lab:
        return False
    for al in aliases:
        a = normalize_team_label(al)
        if not a:
            continue
        if a == lab:
            return True
        if allow_word_contains:
            a_c = normalize_team_label(al, strip_club_tokens=True)
            if a_c and a_c == lab_c:
                return True
            if a_c and len(a_c) >= 5 and re.search(rf"(?:^| ){re.escape(a_c)}(?: |$)", lab_c):
                return True
    return False


def split_matchup_title(title: str) -> Optional[Tuple[str, str]]:
    t = str(title or "").strip()
    t = re.split(r"\s+-\s+(?:more markets|exact score|halftime result)", t, flags=re.IGNORECASE)[0]
    t = t.split(":")[0].strip().rstrip("?")
    parts = re.split(r"\s+(?:vs\.?|v\.?|@|at)\s+", t, maxsplit=1, flags=re.IGNORECASE)
    if len(parts) != 2 or not parts[0].strip() or not parts[1].strip():
        return None
    return parts[0].strip(), parts[1].strip()


def match_game_to_event_title(title: str, game: Mapping[str, Any]) -> bool:
    """True iff the event title is exactly `<team A> vs. <team B>` for the ESPN game's two teams."""
    sides = split_matchup_title(title)
    if sides is None:
        return False
    h_al = list(game.get("home_aliases") or [game.get("home_short") or "", game.get("home_name") or ""])
    a_al = list(game.get("away_aliases") or [game.get("away_short") or "", game.get("away_name") or ""])
    wc = bool(game.get("three_way"))
    s0, s1 = sides
    s0_h, s0_a = team_label_matches(s0, h_al, allow_word_contains=wc), team_label_matches(s0, a_al, allow_word_contains=wc)
    s1_h, s1_a = team_label_matches(s1, h_al, allow_word_contains=wc), team_label_matches(s1, a_al, allow_word_contains=wc)
    return (s0_h and s1_a and not (s0_a or s1_h)) or (s0_a and s1_h and not (s0_h or s1_a))


_T2B_NON_FULLGAME_RE = re.compile(
    r"\b(1h|2h|1st half|2nd half|first half|second half|1q|2q|3q|4q|"
    r"1st quarter|2nd quarter|3rd quarter|4th quarter|1st period|2nd period|3rd period|"
    r"exact margin|team total|points|rebounds|assists|yards|touchdown|shots on goal|saves|strikeouts)\b",
    re.IGNORECASE,
)
_T2B_SPREAD_Q_RE = re.compile(r"spread\s*:\s*(.+?)\s*\(\s*([+-]?\d+(?:\.\d+)?)\s*\)", re.IGNORECASE)
_T2B_TOTAL_Q_RE = re.compile(r"(?:o/u|over/under)\s*[:\s]*(\d+(?:\.\d+)?)", re.IGNORECASE)


def _is_half_point_line(val: float) -> bool:
    """True iff `val` is a half-point line (`.5`), eliminating push-rule mismatch vs sportsbooks."""
    av = abs(float(val))
    return abs((av * 2.0) - round(av * 2.0)) <= 0.02 and abs(av - round(av)) >= 0.25


def resolve_t2b_spread_or_total_sharp_prob(
    m: Mapping[str, Any],
    game: Mapping[str, Any],
) -> Optional[Tuple[float, str]]:
    """
    Fail-closed resolver mapping a Gamma full-game `spreads` or `totals` market to the exact
    de-vigged ESPN probability for `outcome[0]` (YES token):
      - Rejects 3-way soccer, half/quarter/period/team-total markets, and integer pushable lines.
      - For `spreads`: requires BOTH `question` (`Spread: <Team> (<signed line>)`) AND `outcomes[0]`
        to match the exact same ESPN team (with `outcomes[1]` matching the opponent), `m["line"]`
        matching the parsed line, and `abs(pm_line - espn_side_line) <= 0.05`.
      - For `totals`: requires `outcomes == ["Over", "Under"]`, `m["line"]` matching `O/U <num>`,
        and `abs(pm_line - espn_ou_line) <= 0.05`.
    """
    if bool(game.get("three_way")):
        return None
    smt = str(m.get("sportsMarketType") or "").strip().lower()
    if smt not in ("spreads", "totals"):
        return None
    q = str(m.get("question") or "").strip()
    if not q or _T2B_NON_FULLGAME_RE.search(q):
        return None
    outs = [str(x).strip() for x in _parse_json_list_field(m.get("outcomes"))]
    if len(outs) != 2 or not outs[0] or not outs[1]:
        return None
    raw_line = m.get("line")
    pm_line_field = _parse_espn_line_float(raw_line) if raw_line is not None else None

    if smt == "spreads":
        mo = _T2B_SPREAD_Q_RE.search(q)
        if not mo:
            return None
        q_team = mo.group(1).strip()
        try:
            q_line = float(mo.group(2))
        except ValueError:
            return None
        if pm_line_field is not None and abs(pm_line_field - q_line) > 0.02:
            return None
        if not _is_half_point_line(q_line):
            return None
        h_al = list(game.get("home_aliases") or [game.get("home_short") or "", game.get("home_name") or ""])
        a_al = list(game.get("away_aliases") or [game.get("away_short") or "", game.get("away_name") or ""])
        qt_h, qt_a = team_label_matches(q_team, h_al), team_label_matches(q_team, a_al)
        o0_h, o0_a = team_label_matches(outs[0], h_al), team_label_matches(outs[0], a_al)
        o1_h, o1_a = team_label_matches(outs[1], h_al), team_label_matches(outs[1], a_al)
        if qt_h and o0_h and o1_a and not (qt_a or o0_a or o1_h):
            h_line = game.get("home_spread_line")
            p_hs = game.get("p_home_spread")
            if h_line is None or p_hs is None or abs(q_line - float(h_line)) > 0.05:
                return None
            return float(p_hs), f"{game.get('home_short') or outs[0]} ({q_line:+.1f})"
        if qt_a and o0_a and o1_h and not (qt_h or o0_h or o1_a):
            a_line = game.get("away_spread_line")
            p_as = game.get("p_away_spread")
            if a_line is None or p_as is None or abs(q_line - float(a_line)) > 0.05:
                return None
            return float(p_as), f"{game.get('away_short') or outs[0]} ({q_line:+.1f})"
        return None

    # `smt == "totals"`
    if outs[0].lower() != "over" or outs[1].lower() != "under":
        return None
    mo_t = _T2B_TOTAL_Q_RE.search(q)
    if not mo_t:
        return None
    try:
        q_ou = float(mo_t.group(1))
    except ValueError:
        return None
    if pm_line_field is not None and abs(pm_line_field - q_ou) > 0.02:
        return None
    if q_ou <= 0.5 or not _is_half_point_line(q_ou):
        return None
    espn_ou = game.get("ou_line")
    p_over = game.get("p_over")
    if espn_ou is None or p_over is None or abs(q_ou - float(espn_ou)) > 0.05:
        return None
    return float(p_over), f"Over {q_ou:.1f}"


def blend_espn_kalshi_consensus(
    p_espn: float,
    kalshi_bid: Optional[float],
    kalshi_ask: Optional[float],
    *,
    max_spread: float = 0.05,
    max_disagree: float = 0.055,
) -> Tuple[Optional[float], str]:
    """
    Dual-oracle sharp consensus combining ESPN/DraftKings and CFTC-regulated Kalshi institutional book:
      - Tight Kalshi quote (`ask - bid <= 5c`) agreeing within `<= 5.5c`: blends `0.55*Kalshi + 0.45*ESPN`
        (`CONSENSUS_KALSHI_ESPN`), increasing true-prob precision & unlocking verified-sharp taker timing.
      - Sharp disagreement (`|ESPN - Kalshi| > 5.5c`): returns `(None, "KALSHI_ESPN_STALE_DISAGREE_VETO")`
        to block stale pre-scratch DraftKings lines from trading into repriced books.
      - Missing or wide Kalshi quote: falls back cleanly to `(p_espn, "ESPN_ONLY")`.
    """
    if kalshi_bid is None or kalshi_ask is None:
        return float(p_espn), "ESPN_ONLY"
    kb = float(kalshi_bid)
    ka = float(kalshi_ask)
    if not (0.02 <= kb < ka <= 0.98) or (ka - kb) > float(max_spread) + 1e-9:
        return float(p_espn), "ESPN_ONLY"
    k_mid = 0.5 * (kb + ka)
    if abs(float(p_espn) - k_mid) > float(max_disagree) + 1e-9:
        return None, "KALSHI_ESPN_STALE_DISAGREE_VETO"
    return round(0.55 * k_mid + 0.45 * float(p_espn), 6), "CONSENSUS_KALSHI_ESPN"


def fetch_xtracker_elon_trackings(now_ts: float) -> List[Dict[str, Any]]:
    """
    Fetches ALL active Polymarket XTracker count windows (Elon Musk X tweets, Donald Trump
    Truth Social posts, and any future official xTracker handle) in one primary query (`$0/mo`),
    falling back to `/api/users/elonmusk/trackings`.
    """
    out: List[Dict[str, Any]] = []
    rows: List[Any] = []
    try:
        doc = _http_json("https://xtracker.polymarket.com/api/trackings?active=true", timeout=8.0)
        raw_rows = doc.get("data") if isinstance(doc, Mapping) else (doc if isinstance(doc, list) else [])
        if isinstance(raw_rows, list) and raw_rows:
            rows = raw_rows
    except Exception:
        rows = []
    if not rows:
        try:
            doc_fb = _http_json("https://xtracker.polymarket.com/api/users/elonmusk/trackings", timeout=8.0)
            raw_fb = doc_fb.get("data") if isinstance(doc_fb, Mapping) else []
            if isinstance(raw_fb, list):
                rows = raw_fb
        except Exception:
            rows = []

    for tr in (rows or [])[:24]:
        if not isinstance(tr, Mapping):
            continue
        tid = str(tr.get("id") or "")
        s_ts = parse_iso_ts(tr.get("startDate"))
        e_ts = parse_iso_ts(tr.get("endDate"))
        if not tid or s_ts <= 0.0 or e_ts <= now_ts or s_ts > now_ts:
            continue
        u_meta = tr.get("user") if isinstance(tr.get("user"), Mapping) else {}
        handle = str(u_meta.get("handle") or tr.get("handle") or "").strip().lower()
        platform = str(u_meta.get("platform") or tr.get("platform") or "").strip().upper()
        title_s = str(tr.get("title") or "")
        if not handle:
            tl_x = title_s.lower()
            handle = "realdonaldtrump" if ("trump" in tl_x or "truth social" in tl_x) else "elonmusk"
        # Fetch detail endpoint for live count
        cnt: Optional[int] = None
        try:
            det = _http_json(f"https://xtracker.polymarket.com/api/trackings/{tid}?includeStats=true", timeout=6.0)
            dd = det.get("data") if isinstance(det, Mapping) else det
            if isinstance(dd, Mapping):
                stats = dd.get("stats") if isinstance(dd.get("stats"), Mapping) else {}
                raw_c = stats.get("total", dd.get("total", dd.get("count")))
                if raw_c is not None:
                    cnt = int(sf(raw_c, -1))
        except Exception:
            cnt = None
        if cnt is not None and cnt >= 0:
            out.append({
                "id": tid,
                "handle": handle,
                "platform": platform or ("TRUTH_SOCIAL" if "trump" in handle else "X"),
                "title": title_s,
                "start_ts": s_ts,
                "end_ts": e_ts,
                "count": cnt,
                "elapsed_h": (now_ts - s_ts) / 3600.0,
                "remaining_h": (e_ts - now_ts) / 3600.0,
            })
    return out


def fetch_hrrr_station_max_c() -> Dict[str, Dict[str, float]]:
    """
    Fetches 3km `ncep_hrrr_conus` daily max Celsius across US weather stations (`$0/mo`).
    Coverage audit fixes: daily maxima are bucketed by the station's LOCAL calendar day
    (`timezone=auto`, matching Polymarket's local-day resolution) and a day is only emitted when
    `>= 20` hourly values exist, so a truncated HRRR horizon can never fake a low daily max.
    """
    out: Dict[str, Dict[str, float]] = {}
    for icao, (lat, lon, _) in HRRR_US_STATIONS.items():
        try:
            url = (
                f"https://api.open-meteo.com/v1/forecast?latitude={lat:.4f}&longitude={lon:.4f}"
                f"&hourly=temperature_2m&models=ncep_hrrr_conus&forecast_days=2&timezone=auto"
            )
            doc = _http_json(url, timeout=6.0)
            hourly = doc.get("hourly") if isinstance(doc, Mapping) else {}
            times = hourly.get("time") or []
            temps = hourly.get("temperature_2m") or []
            by_date: Dict[str, float] = {}
            n_by_date: Dict[str, int] = {}
            for t_str, val in zip(times, temps):
                if val is None:
                    continue
                d_key = str(t_str)[:10]
                v_f = sf(val, -999.0)
                if v_f > -90.0:
                    n_by_date[d_key] = n_by_date.get(d_key, 0) + 1
                    if d_key not in by_date or v_f > by_date[d_key]:
                        by_date[d_key] = v_f
            by_date = {d: v for d, v in by_date.items() if n_by_date.get(d, 0) >= 20}
            if by_date:
                out[icao] = by_date
        except Exception:
            continue
    return out


def fetch_global_weather_ensemble_max_c(
    tz_offsets_out: Optional[Dict[str, int]] = None,
) -> Dict[str, Dict[str, List[float]]]:
    """
    Fetches 4-agency global NWP consensus (`ecmwf_ifs025`, `gfs_seamless`, `icon_seamless`,
    `gem_seamless`) daily-max Celsius across all 40 `GLOBAL_WEATHER_STATIONS` in ONE quota-safe
    batch HTTP request (`$0/mo`, `timezone=auto` matching local-day resolution; ~20x lower
    Open-Meteo credit burn than 51-member ensemble calls so free daily quota never trips 429).
    Returns `{station_code: {YYYY-MM-DD: [agency_max_c, ...]}}` and optionally populates
    `tz_offsets_out[station_code] = utc_offset_seconds` for DST-aware METAR local-day conversion.
    """
    out: Dict[str, Dict[str, List[float]]] = {}
    items = [(code, lat, lon) for code, (lat, lon, _) in GLOBAL_WEATHER_STATIONS.items() if code != "KMIA"]
    if not items:
        return out
    lats = ",".join(f"{lat:.4f}" for _, lat, _ in items)
    lons = ",".join(f"{lon:.4f}" for _, _, lon in items)
    url = (
        f"https://api.open-meteo.com/v1/forecast?latitude={lats}&longitude={lons}"
        f"&daily=temperature_2m_max&forecast_days=3"
        f"&models=ecmwf_ifs025,gfs_seamless,icon_seamless,gem_seamless&timezone=auto"
    )
    try:
        doc = _http_json(url, timeout=14.0)
    except Exception:
        return out
    rows = doc if isinstance(doc, list) else ([doc] if isinstance(doc, Mapping) else [])
    for (code, _, _), item in zip(items, rows):
        if not isinstance(item, Mapping):
            continue
        if tz_offsets_out is not None and item.get("utc_offset_seconds") is not None:
            tz_offsets_out[code] = int(sf(item.get("utc_offset_seconds"), 0))
        daily = item.get("daily")
        if not isinstance(daily, Mapping):
            continue
        times = daily.get("time") or []
        model_cols = [
            daily[k]
            for k in daily.keys()
            if str(k).startswith("temperature_2m_max") and isinstance(daily[k], list)
        ]
        if not times or not model_cols:
            continue
        by_date: Dict[str, List[float]] = {}
        for idx, d_str in enumerate(times):
            d_key = str(d_str)[:10]
            vals: List[float] = []
            for col in model_cols:
                if idx < len(col) and col[idx] is not None:
                    vf = sf(col[idx], -999.0)
                    if -85.0 <= vf <= 65.0:
                        vals.append(vf)
            if len(vals) >= 3:
                by_date[d_key] = vals
        if by_date:
            out[code] = by_date
    return out


def fetch_metar_station_obs(
    station_tz_offsets: Mapping[str, int],
    now_ts: float,
) -> Dict[str, Dict[str, Dict[str, Any]]]:
    """
    PCL-050: Fetches live 24h airport METAR observations for all 4-letter ICAO stations in
    `GLOBAL_WEATHER_STATIONS` (`KMIA` permanently excluded) in ONE batch request to
    `aviationweather.gov` (`$0/mo`). Buckets observations by exact station LOCAL calendar day
    using Open-Meteo `utc_offset_seconds` so daily observed maxima match Polymarket's resolution day.
    Returns `{icao: {YYYY-MM-DD: {"max_c", "latest_c", "latest_ts", "obs_count", "local_hour"}}}`.
    """
    icaos = [
        code for code in GLOBAL_WEATHER_STATIONS.keys()
        if code != "KMIA" and len(code) == 4 and code.isalpha() and code in station_tz_offsets
    ]
    if not icaos:
        return {}
    rows: List[Mapping[str, Any]] = []
    # Query in chunks of 12 stations so every airport stays well below aviationweather.gov's 400-row API cap
    for idx in range(0, len(icaos), 12):
        chunk = icaos[idx : idx + 12]
        url = f"https://aviationweather.gov/api/data/metar?ids={','.join(chunk)}&format=json&hours=24"
        try:
            part = _http_json(url, timeout=10.0)
            if isinstance(part, list):
                rows.extend(r for r in part if isinstance(r, Mapping))
        except Exception:
            continue
    if not rows:
        return {}
    out: Dict[str, Dict[str, Dict[str, Any]]] = {}
    for row in rows:
        if not isinstance(row, Mapping):
            continue
        icao = str(row.get("icaoId") or "").strip().upper()
        if not icao or icao == "KMIA" or icao not in station_tz_offsets:
            continue
        temp_raw = row.get("temp")
        if temp_raw is None:
            continue
        temp_c = sf(temp_raw, -999.0)
        if not (-80.0 <= temp_c <= 62.0):
            continue
        obs_ts = sf(row.get("obsTime"), 0.0)
        rep_ts = obs_ts if obs_ts > 1_600_000_000.0 else parse_iso_ts(row.get("reportTime"))
        if rep_ts <= 0.0 or (now_ts - rep_ts) > 26.0 * 3600.0 or (rep_ts - now_ts) > 600.0:
            continue
        tz_off = int(station_tz_offsets[icao])
        loc_dt = datetime.fromtimestamp(rep_ts + tz_off, tz=timezone.utc)
        d_key = loc_dt.strftime("%Y-%m-%d")
        loc_h = loc_dt.hour + (loc_dt.minute / 60.0)
        raw_ob = str(row.get("rawOb") or "")
        has_maint = bool("$" in raw_ob)
        st_bucket = out.setdefault(icao, {})
        cur = st_bucket.get(d_key)
        if cur is None:
            st_bucket[d_key] = {
                "max_c": temp_c,
                "second_max_c": -999.0,
                "latest_c": temp_c,
                "latest_ts": rep_ts,
                "min_local_hour": loc_h,
                "obs_count": 1,
                "utc_offset_sec": tz_off,
                "has_maintenance_flag": has_maint,
            }
        else:
            cur["obs_count"] = int(cur["obs_count"]) + 1
            if loc_h < float(cur["min_local_hour"]):
                cur["min_local_hour"] = loc_h
            if has_maint:
                cur["has_maintenance_flag"] = True
            if temp_c >= cur["max_c"]:
                cur["second_max_c"] = float(cur["max_c"])
                cur["max_c"] = temp_c
            elif temp_c > float(cur.get("second_max_c", -999.0)):
                cur["second_max_c"] = temp_c
            if rep_ts > cur["latest_ts"]:
                cur["latest_ts"] = rep_ts
                cur["latest_c"] = temp_c
    # Attach exact current local hour + `is_today` flag (only valid if latest obs <= 3.5h old)
    for icao, by_d in out.items():
        tz_off = int(station_tz_offsets[icao])
        now_loc = datetime.fromtimestamp(now_ts + tz_off, tz=timezone.utc)
        now_loc_date = now_loc.strftime("%Y-%m-%d")
        now_loc_h = now_loc.hour + (now_loc.minute / 60.0)
        for d_key, rec in by_d.items():
            rec["max_c"] = round(float(rec["max_c"]), 2)
            if float(rec.get("second_max_c", -999.0)) > -900.0:
                rec["second_max_c"] = round(float(rec["second_max_c"]), 2)
            rec["latest_c"] = round(float(rec["latest_c"]), 2)
            rec["min_local_hour"] = round(float(rec["min_local_hour"]), 2)
            rec["is_today"] = bool(d_key == now_loc_date)
            if d_key == now_loc_date and (now_ts - float(rec["latest_ts"])) <= 3.5 * 3600.0:
                rec["local_hour"] = round(now_loc_h, 2)
            elif d_key < now_loc_date:
                rec["local_hour"] = 24.0
            else:
                rec["local_hour"] = 0.0
    return out


def fetch_kalshi_oracle_snapshot(now_ts: float) -> Dict[str, List[Dict[str, Any]]]:
    """
    PCL-050: Read-only public Kalshi v2 API snapshot (`$0/mo`, zero credentials, zero Kalshi orders!)
    serving strictly as an institutional pricing oracle for 100% Polymarket execution (`D-013`).
    Fetches:
      1. Exact single-airport US weather series (`KALSHI_EXACT_WEATHER_SERIES`: LAX/AUS/DEN/SEA/ATL/BOS)
      2. Daily S&P 500 (`KXINX`) and BTC/ETH (`KXBTCD`, `KXETHD`) tight-spread contracts (`spread <= 4.5c`).
    """
    weather_rows: List[Dict[str, Any]] = []
    price_rows: List[Dict[str, Any]] = []

    for series, station in KALSHI_EXACT_WEATHER_SERIES.items():
        try:
            doc = _http_json(
                f"https://api.elections.kalshi.com/trade-api/v2/markets?series_ticker={series}&status=open&limit=24",
                timeout=7.0,
            )
        except Exception:
            continue
        for m in (doc.get("markets") or []) if isinstance(doc, Mapping) else []:
            if not isinstance(m, Mapping):
                continue
            yb = sf(m.get("yes_bid_dollars"), -1.0)
            ya = sf(m.get("yes_ask_dollars"), -1.0)
            if not (0.01 <= yb < ya <= 0.99) or (ya - yb) > 0.045:
                continue
            title = str(m.get("title") or "")
            d_ymd = extract_question_date_ymd(title, str(m.get("close_time") or ""), ref_ts=now_ts)
            if not d_ymd:
                continue
            stype = str(m.get("strike_type") or "").strip().lower()
            fl = sf(m.get("floor_strike"), -999.0)
            cp = sf(m.get("cap_strike"), -999.0)
            weather_rows.append({
                "series": series,
                "station": station,
                "ticker": str(m.get("ticker") or ""),
                "date_ymd": d_ymd,
                "strike_type": stype,
                "floor_strike": fl if fl > -900.0 else None,
                "cap_strike": cp if cp > -900.0 else None,
                "yes_bid": round(yb, 4),
                "yes_ask": round(ya, 4),
            })

    for series, asset in (("KXINX", "SPX"), ("KXBTCD", "BTC"), ("KXETHD", "ETH")):
        try:
            doc = _http_json(
                f"https://api.elections.kalshi.com/trade-api/v2/markets?series_ticker={series}&status=open&limit=80",
                timeout=7.0,
            )
        except Exception:
            continue
        for m in (doc.get("markets") or []) if isinstance(doc, Mapping) else []:
            if not isinstance(m, Mapping):
                continue
            yb = sf(m.get("yes_bid_dollars"), -1.0)
            ya = sf(m.get("yes_ask_dollars"), -1.0)
            if not (0.01 <= yb < ya <= 0.99) or (ya - yb) > 0.045:
                continue
            close_ts = parse_iso_ts(m.get("close_time"))
            if close_ts <= now_ts:
                continue
            stype = str(m.get("strike_type") or "").strip().lower()
            if stype not in ("greater", "less", "between"):
                continue
            fl = sf(m.get("floor_strike"), -1.0)
            cp = sf(m.get("cap_strike"), -1.0)
            d_ymd = str(m.get("close_time") or "")[:10]
            price_rows.append({
                "series": series,
                "asset": asset,
                "ticker": str(m.get("ticker") or ""),
                "close_ts": close_ts,
                "date_ymd": d_ymd,
                "strike_type": stype,
                "floor_strike": fl if fl > 0.0 else None,
                "cap_strike": cp if cp > 0.0 else None,
                "yes_bid": round(yb, 4),
                "yes_ask": round(ya, 4),
            })

    sports_rows: List[Dict[str, Any]] = []
    for series, league in (("KXNBAGAME", "NBA"), ("KXNHLGAME", "NHL"), ("KXNFLGAME", "NFL")):
        try:
            doc = _http_json(
                f"https://api.elections.kalshi.com/trade-api/v2/markets?series_ticker={series}&status=open&limit=60",
                timeout=7.0,
            )
        except Exception:
            continue
        by_ev: Dict[str, List[Dict[str, Any]]] = {}
        for m in (doc.get("markets") or []) if isinstance(doc, Mapping) else []:
            if not isinstance(m, Mapping):
                continue
            ev_tk = str(m.get("event_ticker") or "").strip()
            sub = str(m.get("yes_sub_title") or "").strip()
            yb = sf(m.get("yes_bid_dollars"), -1.0)
            ya = sf(m.get("yes_ask_dollars"), -1.0)
            if not ev_tk or not sub or not (0.02 <= yb < ya <= 0.98):
                continue
            by_ev.setdefault(ev_tk, []).append({
                "ticker": str(m.get("ticker") or ""),
                "sub": sub,
                "yes_bid": round(yb, 4),
                "yes_ask": round(ya, 4),
                "close_time": str(m.get("close_time") or ""),
            })
        for ev_tk, legs in by_ev.items():
            if len(legs) != 2:
                continue
            l0, l1 = legs[0], legs[1]
            if (l0["yes_ask"] - l0["yes_bid"]) > 0.045 and (l1["yes_ask"] - l1["yes_bid"]) > 0.045:
                continue
            game_d_ymd = parse_kalshi_event_ticker_date_ymd(ev_tk)
            sports_rows.append({
                "series": series,
                "league": league,
                "event_ticker": ev_tk,
                "game_date_ymd": game_d_ymd,
                "date_ymd": game_d_ymd or str(l0["close_time"])[:10],
                "team0": l0["sub"],
                "team1": l1["sub"],
                "t0_bid": l0["yes_bid"],
                "t0_ask": l0["yes_ask"],
                "t0_ticker": l0["ticker"],
                "t1_bid": l1["yes_bid"],
                "t1_ask": l1["yes_ask"],
                "t1_ticker": l1["ticker"],
            })

    # PCL-067: CFTC-regulated Kalshi NBA/NFL/NHL half-point spreads & totals joined 1-to-1 on (league, event_suffix)
    game_by_suffix: Dict[Tuple[str, str], Mapping[str, Any]] = {}
    for sr in sports_rows:
        etk = str(sr.get("event_ticker") or "")
        if "-" in etk:
            game_by_suffix[(str(sr.get("league") or "").upper(), etk.split("-", 1)[1].upper())] = sr

    _k_sp_re = re.compile(r"^(.+?)\s+wins\s+by\s+over\s+(\d+(?:\.\d+)?)\b", re.IGNORECASE)
    spread_rows: List[Dict[str, Any]] = []
    total_rows: List[Dict[str, Any]] = []
    for series, league, kind in (
        ("KXNBASPREAD", "NBA", "spreads"),
        ("KXNBATOTAL", "NBA", "totals"),
        ("KXNFLSPREAD", "NFL", "spreads"),
        ("KXNFLTOTAL", "NFL", "totals"),
        ("KXNHLSPREAD", "NHL", "spreads"),
        ("KXNHLTOTAL", "NHL", "totals"),
    ):
        try:
            doc = _http_json(
                f"https://api.elections.kalshi.com/trade-api/v2/markets?series_ticker={series}&status=open&limit=1000",
                timeout=8.0,
            )
        except Exception:
            continue
        for m in (doc.get("markets") or []) if isinstance(doc, Mapping) else []:
            if not isinstance(m, Mapping):
                continue
            ev_tk = str(m.get("event_ticker") or "").strip()
            if "-" not in ev_tk:
                continue
            sfx = ev_tk.split("-", 1)[1].upper()
            base_g = game_by_suffix.get((league, sfx))
            if base_g is None:
                continue
            yb = sf(m.get("yes_bid_dollars"), -1.0)
            ya = sf(m.get("yes_ask_dollars"), -1.0)
            if not (0.10 <= yb < ya <= 0.90) or (ya - yb) > 0.05:
                continue
            fl = sf(m.get("floor_strike"), -1.0)
            if fl <= 0.5 or not _is_half_point_line(fl):
                continue
            ttl_s = str(m.get("yes_sub_title") or m.get("title") or "").strip()
            if kind == "spreads":
                mo = _k_sp_re.match(ttl_s) or _k_sp_re.match(str(m.get("title") or "").strip())
                if not mo:
                    continue
                fav_team = mo.group(1).strip()
                parsed_fl = sf(mo.group(2), -1.0)
                if abs(parsed_fl - fl) > 0.02:
                    continue
                spread_rows.append({
                    "series": series,
                    "league": league,
                    "event_ticker": ev_tk,
                    "ticker": str(m.get("ticker") or ""),
                    "game_date_ymd": str(base_g.get("game_date_ymd") or parse_kalshi_event_ticker_date_ymd(ev_tk)),
                    "team0": str(base_g.get("team0") or ""),
                    "team1": str(base_g.get("team1") or ""),
                    "fav_team": fav_team,
                    "pm_line": round(-float(fl), 2),
                    "yes_bid": round(yb, 4),
                    "yes_ask": round(ya, 4),
                })
            else:
                if "over" not in ttl_s.lower() and "over" not in str(m.get("title") or "").lower():
                    continue
                total_rows.append({
                    "series": series,
                    "league": league,
                    "event_ticker": ev_tk,
                    "ticker": str(m.get("ticker") or ""),
                    "game_date_ymd": str(base_g.get("game_date_ymd") or parse_kalshi_event_ticker_date_ymd(ev_tk)),
                    "team0": str(base_g.get("team0") or ""),
                    "team1": str(base_g.get("team1") or ""),
                    "ou_line": round(float(fl), 2),
                    "yes_bid": round(yb, 4),
                    "yes_ask": round(ya, 4),
                })

    # PCL-069: Kalshi Esports (`KXCS2GAME`, `KXDOTA2GAME`, `KXLOLGAME`) read-only oracle for T5B 0%-fee maker
    esports_rows: List[Dict[str, Any]] = []
    for series, game_code in (("KXCS2GAME", "CS2"), ("KXDOTA2GAME", "DOTA2"), ("KXLOLGAME", "LOL")):
        try:
            doc = _http_json(
                f"https://api.elections.kalshi.com/trade-api/v2/markets?series_ticker={series}&status=open&limit=100",
                timeout=7.0,
            )
        except Exception:
            continue
        by_ev_es: Dict[str, List[Dict[str, Any]]] = {}
        for m in (doc.get("markets") or []) if isinstance(doc, Mapping) else []:
            if not isinstance(m, Mapping):
                continue
            ev_tk = str(m.get("event_ticker") or "").strip()
            sub = str(m.get("yes_sub_title") or "").strip()
            yb = sf(m.get("yes_bid_dollars"), -1.0)
            ya = sf(m.get("yes_ask_dollars"), -1.0)
            if not ev_tk or not sub or not (0.02 <= yb < ya <= 0.98):
                continue
            by_ev_es.setdefault(ev_tk, []).append({
                "ticker": str(m.get("ticker") or ""),
                "sub": sub,
                "yes_bid": round(yb, 4),
                "yes_ask": round(ya, 4),
                "close_time": str(m.get("close_time") or ""),
            })
        for ev_tk, legs in by_ev_es.items():
            if len(legs) != 2:
                continue
            l0, l1 = legs[0], legs[1]
            if (l0["yes_ask"] - l0["yes_bid"]) > 0.05 and (l1["yes_ask"] - l1["yes_bid"]) > 0.05:
                continue
            gdate_e = parse_kalshi_event_ticker_date_ymd(ev_tk)
            esports_rows.append({
                "series": series,
                "game": game_code,
                "event_ticker": ev_tk,
                "game_date_ymd": gdate_e,
                "date_ymd": gdate_e or str(l0["close_time"])[:10],
                "team0": l0["sub"],
                "team1": l1["sub"],
                "t0_bid": l0["yes_bid"],
                "t0_ask": l0["yes_ask"],
                "t0_ticker": l0["ticker"],
                "t1_bid": l1["yes_bid"],
                "t1_ask": l1["yes_ask"],
                "t1_ticker": l1["ticker"],
            })

    # PCL-069: EPL 2-way half-point spreads & totals (`KXEPLSPREAD`, `KXEPLTOTAL`; skipping 3-way ML per #7!)
    _epl_vs_re = re.compile(r"^\s*([^:?]+?)\s+(?:vs\.?|v\.?|at|@)\s+([^:?]+?)(?:\s*:|\s+total|\s+spread|\?|$)", re.IGNORECASE)
    for series, kind in (("KXEPLSPREAD", "spreads"), ("KXEPLTOTAL", "totals")):
        try:
            doc = _http_json(
                f"https://api.elections.kalshi.com/trade-api/v2/markets?series_ticker={series}&status=open&limit=200",
                timeout=7.0,
            )
        except Exception:
            continue
        for m in (doc.get("markets") or []) if isinstance(doc, Mapping) else []:
            if not isinstance(m, Mapping):
                continue
            ev_tk = str(m.get("event_ticker") or "").strip()
            gdate_epl = parse_kalshi_event_ticker_date_ymd(ev_tk)
            if not ev_tk or not gdate_epl:
                continue
            yb = sf(m.get("yes_bid_dollars"), -1.0)
            ya = sf(m.get("yes_ask_dollars"), -1.0)
            if not (0.10 <= yb < ya <= 0.90) or (ya - yb) > 0.05:
                continue
            fl = sf(m.get("floor_strike"), -1.0)
            if fl <= 0.4 or not _is_half_point_line(fl):
                continue
            raw_title = str(m.get("title") or "").strip()
            ttl_s = str(m.get("yes_sub_title") or raw_title).strip()
            m_vs = _epl_vs_re.search(raw_title)
            if not m_vs:
                continue
            et0, et1 = m_vs.group(1).strip(), m_vs.group(2).strip()
            if not et0 or not et1:
                continue
            if kind == "spreads":
                mo = _k_sp_re.match(ttl_s) or _k_sp_re.search(raw_title)
                if not mo:
                    continue
                fav_team = mo.group(1).strip()
                parsed_fl = sf(mo.group(2), -1.0)
                if abs(parsed_fl - fl) > 0.02:
                    continue
                spread_rows.append({
                    "series": series,
                    "league": "EPL",
                    "event_ticker": ev_tk,
                    "ticker": str(m.get("ticker") or ""),
                    "game_date_ymd": gdate_epl,
                    "team0": et0,
                    "team1": et1,
                    "fav_team": fav_team,
                    "pm_line": round(-float(fl), 2),
                    "yes_bid": round(yb, 4),
                    "yes_ask": round(ya, 4),
                })
            else:
                if "over" not in ttl_s.lower() and "over" not in raw_title.lower():
                    continue
                total_rows.append({
                    "series": series,
                    "league": "EPL",
                    "event_ticker": ev_tk,
                    "ticker": str(m.get("ticker") or ""),
                    "game_date_ymd": gdate_epl,
                    "team0": et0,
                    "team1": et1,
                    "ou_line": round(float(fl), 2),
                    "yes_bid": round(yb, 4),
                    "yes_ask": round(ya, 4),
                })

    return {
        "weather": weather_rows,
        "price": price_rows,
        "sports": sports_rows,
        "sports_spreads": spread_rows[:600],
        "sports_totals": total_rows[:600],
        "esports": esports_rows[:200],
    }


_ESPORTS_KEEP_SMTS = frozenset({"moneyline", "child_moneyline", "totals", "map_handicap"})


def fetch_gamma_esports_bo3_events(
    now_ts: float,
    *,
    max_events: int = 15,
    include_inplay_max: int = 0,
    pinned_market_ids: Optional[FrozenSet[str]] = None,
) -> List[Dict[str, Any]]:
    """
    PCL-050 / PCL-069 / PCL-070 / PCL-099: Fetches active high-volume Polymarket Esports BO3 & BO5 events
    (`tag_slug=esports`, `limit=40`).
      - Keeps up to `max_events` pre-match BO3/BO5 events (`(ml_gs_ts - now_ts) >= 120s`) for `T4G`
        and `T5B` Kalshi Esports.
      - When `include_inplay_max > 0`, ALSO collects up to `include_inplay_max` already-started
        in-play BO3 events (tagged `"_is_inplay": True`) so `T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES`
        receives live Post-Map-1 series without consuming pregame `T4G` slots!
      - When `pinned_market_ids` is provided (active live-harvester open positions), retains any
        matching open event even past `max_events`/`include_inplay_max` or `_ml_done`/`_m2_done`
        (tagging late in-play overflow with `"_pinned_fair_prob_only": True`) so `T5B` Bellman
        exit fair-probs stay live without consuming discovery slots.
    """
    pregame_out: List[Dict[str, Any]] = []
    inplay_out: List[Dict[str, Any]] = []
    pinned_out: List[Dict[str, Any]] = []
    _pinned_set: FrozenSet[str] = frozenset(str(x) for x in (pinned_market_ids or ()) if str(x))
    _pinned_seen: Set[str] = set()
    max_pre = max(1, int(max_events))
    max_inplay = max(0, int(include_inplay_max))
    fetch_lim = max(50 if max_inplay > 0 else 40, max_pre + max_inplay)
    try:
        res = _http_json(
            f"https://gamma-api.polymarket.com/events?active=true&closed=false&tag_slug=esports&limit={fetch_lim}&order=volume24hr&ascending=false",
            timeout=10.0,
        )
    except Exception:
        return []
    if not isinstance(res, list):
        return []
    for ev in res:
        if not isinstance(ev, Mapping):
            continue
        if (
            len(pregame_out) >= max_pre
            and len(inplay_out) >= max_inplay
            and (not _pinned_set or _pinned_set.issubset(_pinned_seen))
        ):
            break
        eid = str(ev.get("id") or "")
        title = str(ev.get("title") or "")
        tl = title.lower()
        is_bo3 = "bo3" in tl
        is_bo5 = ("bo5" in tl) and not is_bo3
        if not eid or (not is_bo3 and not is_bo5):
            continue
        kept: List[Dict[str, Any]] = []
        resolved_map1: List[Dict[str, Any]] = []
        ml_gs_ts = 0.0
        for m in (ev.get("markets") or []):
            if not isinstance(m, Mapping):
                continue
            smt_raw = str(m.get("sportsMarketType") or "").strip().lower()
            ql_raw = str(m.get("question") or "").lower()
            if (
                smt_raw == "child_moneyline"
                and any(k in ql_raw for k in ("game 1", "map 1"))
                and str(m.get("umaResolutionStatus") or "").strip().lower() == "resolved"
                and len(resolved_map1) < 2
            ):
                resolved_map1.append(_slim_gamma_market(m))
            if m.get("closed") or m.get("acceptingOrders") is False:
                continue
            smt = str(m.get("sportsMarketType") or "").strip().lower()
            if smt not in _ESPORTS_KEEP_SMTS:
                continue
            if smt == "moneyline":
                ml_gs_ts = parse_game_start_ts(m.get("gameStartTime") or ev.get("startTime") or ev.get("gameStartTime"))
            q = str(m.get("question") or "")
            ql = q.lower()
            if smt == "child_moneyline":
                _cm_keys = ("game 1", "map 1", "game 2", "map 2", "game 3", "map 3", "game 4", "map 4") if is_bo5 else ("game 1", "map 1", "game 2", "map 2", "game 3", "map 3")
                if not any(k in ql for k in _cm_keys):
                    continue
            if smt == "totals":
                if is_bo5:
                    if ("3.5" not in ql) and ("4.5" not in ql):
                        continue
                elif "2.5" not in ql:
                    continue
            if smt == "map_handicap":
                if is_bo5:
                    if ("1.5" not in ql) and ("2.5" not in ql):
                        continue
                elif "1.5" not in ql:
                    continue
            kept.append(_slim_gamma_market(m))
            if len(kept) >= 10:
                break
        if ml_gs_ts <= 0.0:
            ml_gs_ts = parse_game_start_ts(ev.get("startTime") or ev.get("gameStartTime"))
        is_inplay = bool(ml_gs_ts > 0.0 and (ml_gs_ts - float(now_ts)) < 120.0)
        _ev_pinned = {str(x.get("id") or "") for x in kept if _pinned_set and str(x.get("id") or "") in _pinned_set}
        _has_ml_kept = any(str(x.get("sportsMarketType") or "").lower() == "moneyline" for x in kept)
        if not (_has_ml_kept and (len(kept) >= 2 or _ev_pinned)):
            continue
        rec_ev = {
            "id": eid,
            "title": title[:140],
            "endDate": ev.get("endDate"),
            "negRisk": bool(ev.get("negRisk")),
            "negRiskAugmented": bool(ev.get("negRiskAugmented")),
            "_series_format": "bo5" if is_bo5 else "bo3",
            "_is_inplay": is_inplay,
            "markets": kept,
        }
        if resolved_map1:
            rec_ev["_resolved_map1_markets"] = resolved_map1
        if is_inplay:
            # PCL-071 / PCL-074: Filter out ALREADY-FINISHED / SETTLED in-play BO3/BO5 matches
            # BEFORE consuming `include_inplay_max` slots so live active Map-1/Map-2/BO5 series ALWAYS reach `T5H` & `T7A`!
            _added_ip = False
            if (is_bo3 or is_bo5) and len(inplay_out) < max_inplay:
                _ml_m_ip = next((x for x in kept if str(x.get("sportsMarketType") or "").lower() == "moneyline"), None)
                _m2_m_ip = next((x for x in kept if str(x.get("sportsMarketType") or "").lower() == "child_moneyline" and any(k in str(x.get("question") or "").lower() for k in ("map 2", "game 2"))), None)
                _ml_p_ip = _outcome0_price(_ml_m_ip) if _ml_m_ip is not None else None
                _m2_p_ip = _outcome0_price(_m2_m_ip) if _m2_m_ip is not None else None
                _ml_done = _ml_p_ip is not None and (_ml_p_ip >= 0.97 or _ml_p_ip <= 0.03)
                _m2_done = is_bo3 and _m2_p_ip is not None and (_m2_p_ip >= 0.96 or _m2_p_ip <= 0.04)
                if (not _ml_done) and (not _m2_done):
                    inplay_out.append(rec_ev)
                    _added_ip = True
            if _ev_pinned:
                _pinned_seen.update(_ev_pinned)
                if not _added_ip:
                    rec_ev["_pinned_fair_prob_only"] = True
                    pinned_out.append(rec_ev)
        else:
            if len(pregame_out) < max_pre:
                pregame_out.append(rec_ev)
                if _ev_pinned:
                    _pinned_seen.update(_ev_pinned)
            elif _ev_pinned:
                _pinned_seen.update(_ev_pinned)
                pinned_out.append(rec_ev)
    return pregame_out + inplay_out + pinned_out


# ---------------------------------------------------------------------------
# PCL-056 Wave-3 Public Read-Only Feed Fetchers (`$0/mo`, Swapless RAM-Safe)
# ---------------------------------------------------------------------------

def fetch_smart_money_cohort_signals(now_ts: float, *, max_wallets: int = 75) -> Dict[str, Dict[str, Any]]:
    """
    PCL-056/PCL-057/PCL-070 (`T5A`): Read-only Polymarket Data API v2 category-specialist consensus tracker.
    1. Queries `/v2/leaderboard` across all `9` live categories (`SPORTS`, `CRYPTO`, `WEATHER`,
       `FINANCE`, `POLITICS`, `ECONOMICS`, `TECH`, `CULTURE`, `OVERALL`) on `DAY`, `WEEK` & `MONTH`.
    2. Isolates true directional specialists (`pnl >= $5k`, `$20k <= vol <= $25M`, `roi >= 8%`),
       excluding two-sided MMs and tiny-volume lucky bets.
    3. Polls recent `TRADE` activity (`limit=100`, `<= 12h`) per specialist (capturing multi-fill splits)
       and returns ONLY `(condition_id)` entries where `>= 2` independent specialists bought the SAME side
       (`>= $400` total cohort notional).
    """
    # PCL-071: Rank each category by `pnl * min(roi, 0.50)` and round-robin across all 9 categories
    # so active `$100k+` PnL sharps aren't displaced by dormant `$6k` 1-bet lottery wallets!
    _t5a_cats = ("SPORTS", "CRYPTO", "WEATHER", "FINANCE", "POLITICS", "ECONOMICS", "TECH", "CULTURE", "OVERALL")
    by_cat_spec: Dict[str, List[Tuple[str, Tuple[str, float, float]]]] = {}
    for cat in _t5a_cats:
        cat_map: Dict[str, Tuple[str, float, float]] = {}
        for period in ("DAY", "WEEK", "MONTH"):
            try:
                doc = _http_json(
                    f"https://data-api.polymarket.com/v2/leaderboard?category={cat}&time_period={period}&sort_by=PNL&limit=20",
                    timeout=7.0,
                )
            except Exception:
                continue
            rows = doc.get("data") if isinstance(doc, Mapping) else (doc if isinstance(doc, list) else [])
            for r in rows or []:
                if not isinstance(r, Mapping):
                    continue
                w = str(r.get("user_id") or r.get("proxyWallet") or "").strip().lower()
                pnl = sf(r.get("pnl"), 0.0)
                vol = sf(r.get("volume"), 0.0)
                if not w or pnl < 5000.0 or not (20000.0 <= vol <= 25_000_000.0):
                    continue
                roi = pnl / vol
                if roi < 0.08:
                    continue
                score = pnl * min(roi, 0.50)
                if w not in cat_map or score > cat_map[w][2]:
                    cat_map[w] = (cat.lower(), round(roi, 4), score)
        by_cat_spec[cat] = sorted(cat_map.items(), key=lambda kv: -kv[1][2])

    cap_w = max(4, int(max_wallets))
    ranked_map: Dict[str, Tuple[str, float]] = {}
    max_depth = max((len(v) for v in by_cat_spec.values()), default=0)
    for idx in range(max_depth):
        if len(ranked_map) >= cap_w:
            break
        for cat in _t5a_cats:
            lst = by_cat_spec.get(cat) or []
            if idx < len(lst) and len(ranked_map) < cap_w:
                w, (c_low, roi_v, _sc) = lst[idx]
                if w not in ranked_map:
                    ranked_map[w] = (c_low, roi_v)
    ranked = list(ranked_map.items())

    def _fetch_wallet_activity(wallet: str) -> List[Any]:
        try:
            doc = _http_json(
                f"https://data-api.polymarket.com/v2/activity?user={wallet}&type=TRADE&limit=100",
                timeout=6.0,
            )
            rows = doc.get("data") if isinstance(doc, Mapping) else (doc if isinstance(doc, list) else [])
            return list(rows or [])
        except Exception:
            return []

    if len(ranked) > 10:
        with ThreadPoolExecutor(max_workers=6) as pool:
            activity_batches = list(pool.map(lambda kv: _fetch_wallet_activity(kv[0]), ranked))
    else:
        activity_batches = [_fetch_wallet_activity(w) for w, _ in ranked]

    # (condition_id, side_outcome) -> {wallets: set, notional, sum_px_notional, sum_roi, cat}
    buckets: Dict[Tuple[str, str], Dict[str, Any]] = {}
    cutoff_ts = float(now_ts) - 12.0 * 3600.0
    for (wallet, (cat, roi)), rows in zip(ranked, activity_batches):
        wallet_agg: Dict[Tuple[str, str], List[float]] = {}
        for tr in rows:
            if not isinstance(tr, Mapping):
                continue
            ts = sf(tr.get("timestamp"), 0.0)
            if ts < cutoff_ts:
                continue
            if str(tr.get("side") or "").strip().upper() != "BUY":
                continue
            cid = str(tr.get("condition_id") or tr.get("conditionId") or "").strip().lower()
            usdc = sf(tr.get("usdc_size") or tr.get("usdcSize"), 0.0)
            px = sf(tr.get("price"), 0.0)
            if not cid or usdc <= 0.0 or not (0.06 <= px <= 0.94):
                continue
            # Determine YES vs NO outcome bought (`outcome_index == 0` or `outcome == "Yes"`)
            out_raw = str(tr.get("outcome") or "").strip().upper()
            oi = tr.get("outcome_index")
            if out_raw in ("YES", "NO"):
                side_out = out_raw
            elif oi in (0, "0"):
                side_out = "YES"
            elif oi in (1, "1"):
                side_out = "NO"
            else:
                continue
            wa = wallet_agg.setdefault((cid, side_out), [0.0, 0.0])
            wa[0] += usdc
            wa[1] += px * usdc
        for (cid, side_out), (w_usdc, w_px_usdc) in wallet_agg.items():
            if w_usdc < 100.0:
                continue
            bk = buckets.setdefault(
                (cid, side_out),
                {"wallets": set(), "notional": 0.0, "px_notional": 0.0, "roi_sum": 0.0, "category": cat},
            )
            if wallet not in bk["wallets"]:
                bk["wallets"].add(wallet)
                bk["roi_sum"] += roi
            bk["notional"] += w_usdc
            bk["px_notional"] += w_px_usdc

    cohorts: Dict[str, Dict[str, Any]] = {}
    for (cid, side_out), b in buckets.items():
        n_w = len(b["wallets"])
        if n_w < 2 or b["notional"] < 400.0:
            continue
        vwap = b["px_notional"] / max(1e-6, b["notional"])
        rec = {
            "condition_id": cid,
            "side": side_out,
            "n_specialists": n_w,
            "cohort_notional_usd": round(b["notional"], 2),
            "cohort_avg_entry_px": round(vwap, 4),
            "cohort_avg_roi": round(b["roi_sum"] / n_w, 4),
            "category": b["category"],
        }
        if cid not in cohorts or rec["n_specialists"] > cohorts[cid]["n_specialists"]:
            cohorts[cid] = rec
    return cohorts


_PLAYER_SUFFIX_TOKENS = frozenset({"jr", "sr", "ii", "iii", "iv", "v"})
_PROP_COMBO_BLOCK_WORDS = (
    "pts+reb", "reb+ast", "pts+ast", "points + ", "rebounds + ", "assists + ",
    "points and ", "rebounds and ", "double-double", "triple-double",
    "pra", "pass+rush", "rushing", "touchdown",
    "1st quarter", "2nd quarter", "3rd quarter", "4th quarter", "1q", "2q", "3q", "4q",
    "1st half", "2nd half", "1h", "2h", "steals", "blocks",
)


def normalize_player_name(name: str) -> str:
    """Canonical lowercase player name (`>= 2` tokens, strips generational suffixes like Jr./III)."""
    s = str(name or "").lower().replace("'", "").replace("’", "").replace(".", " ").replace("-", " ")
    s = re.sub(r"[^a-z0-9]+", " ", s)
    toks = [t for t in s.split() if t and t not in _PLAYER_SUFFIX_TOKENS]
    return " ".join(toks)


def _parse_kalshi_player_prop_row(
    m: Mapping[str, Any],
    *,
    series: str,
    league: str,
    stat_type: str,
) -> Optional[Dict[str, Any]]:
    """
    PCL-069: Fail-closed parser for Kalshi NBA/NFL player props (`KXNBAPTS`, `KXNFLPASSYDS`, `KXNFLRECYDS`).
    Requires tight Kalshi quote (`spread <= 5c`), exact event date, `>= 2`-token player name, exact stat
    type consistency, and mathematically verified `.5` Over/Under line!
    """
    ev_tk = str(m.get("event_ticker") or "").strip()
    gdate = parse_kalshi_event_ticker_date_ymd(ev_tk)
    if not ev_tk or not gdate:
        return None
    yb = sf(m.get("yes_bid_dollars"), -1.0)
    ya = sf(m.get("yes_ask_dollars"), -1.0)
    if not (0.05 <= yb < ya <= 0.95) or (ya - yb) > 0.05:
        return None
    title = str(m.get("title") or "").strip()
    sub = str(m.get("yes_sub_title") or "").strip()
    txt = f"{sub} {title}".strip()
    txt_l = txt.lower()
    if any(b in txt_l for b in _PROP_COMBO_BLOCK_WORDS):
        return None
    if stat_type == "PTS" and ("point" not in txt_l or "rebound" in txt_l or "assist" in txt_l or "three" in txt_l or "3-point" in txt_l):
        return None
    if stat_type == "REB" and ("rebound" not in txt_l or "point" in txt_l or "assist" in txt_l):
        return None
    if stat_type == "AST" and ("assist" not in txt_l or "point" in txt_l or "rebound" in txt_l):
        return None
    if stat_type == "3PT" and (not ("three" in txt_l or "3-point" in txt_l) or "rebound" in txt_l or "assist" in txt_l):
        return None
    if stat_type == "PASS_YDS" and not ("pass" in txt_l and "yard" in txt_l):
        return None
    if stat_type == "REC_YDS" and not ("receiv" in txt_l and "yard" in txt_l):
        return None

    player_raw = ""
    for src_s in (sub, title):
        if not src_s:
            continue
        m_col = re.match(r"^\s*([^:?]+?)\s*:\s*\d", src_s)
        if m_col:
            player_raw = m_col.group(1).strip()
            break
        m_will = re.match(
            r"^\s*(?:will\s+)?([A-Za-z][A-Za-z'.\-\s]{2,45}?)\s+(?:to\s+)?(?:score|record|have|throw|catch|get|finish\s+with|over\s+\d|\d+\+)",
            src_s,
            flags=re.IGNORECASE,
        )
        if m_will:
            player_raw = m_will.group(1).strip()
            break
    player_norm = normalize_player_name(player_raw)
    if len(player_norm.split()) < 2:
        return None

    fl = sf(m.get("floor_strike"), -1.0)
    stype = str(m.get("strike_type") or "").strip().lower()
    ou_line: Optional[float] = None
    if fl > 0.5 and _is_half_point_line(fl):
        ou_line = round(fl, 2)
    elif fl >= 1.0 and abs(fl - round(fl)) < 1e-6:
        m_plus = re.search(r"\b(\d+(?:\.\d+)?)\+", txt) or re.search(r"at least\s+(\d+(?:\.\d+)?)", txt_l)
        if m_plus:
            n_txt = sf(m_plus.group(1), -1.0)
            if stype == "greater" and abs(n_txt - (fl + 1.0)) <= 0.05:
                ou_line = round(fl + 0.5, 2)
            elif abs(n_txt - fl) <= 0.05:
                ou_line = round(fl - 0.5, 2)
        else:
            m_ov = re.search(r"over\s+(\d+(?:\.\d+)?)", txt_l)
            if m_ov:
                v_ov = sf(m_ov.group(1), -1.0)
                if _is_half_point_line(v_ov) and abs(v_ov - (fl + 0.5)) <= 0.6:
                    ou_line = round(v_ov, 2)
    if ou_line is None or ou_line <= 0.5 or not _is_half_point_line(ou_line):
        return None

    return {
        "series": series,
        "league": league,
        "stat_type": stat_type,
        "player_norm": player_norm,
        "ou_line": ou_line,
        "event_ticker": ev_tk,
        "ticker": str(m.get("ticker") or ""),
        "game_date_ymd": gdate,
        "yes_bid": round(yb, 4),
        "yes_ask": round(ya, 4),
    }


def parse_pm_player_prop_question(
    question: str,
    sports_market_type: str = "",
) -> Optional[Tuple[str, str, float]]:
    """
    PCL-069: Fail-closed Polymarket NBA/NFL player prop parser -> `(player_norm, stat_type, ou_line)`.
    Supports `"Player Name: Points O/U 29.5"`, `"Player Name: Passing Yards O/U 249.5"`,
    `"Player Name: Receiving Yards O/U 84.5"`, and `"Will Player Name record over 249.5 passing yards?"`.
    """
    q = str(question or "").strip()
    ql = q.lower()
    smt = str(sports_market_type or "").strip().lower()
    if not q or any(b in ql for b in _PROP_COMBO_BLOCK_WORDS):
        return None
    if "team total" in ql or "total points" in ql:
        return None

    stat_type = ""
    if "passing yards" in ql or smt == "passing_yards":
        stat_type = "PASS_YDS"
    elif "receiving yards" in ql or smt == "receiving_yards":
        stat_type = "REC_YDS"
    elif ("rebounds" in ql and "points" not in ql and "assists" not in ql) or smt == "rebounds":
        stat_type = "REB"
    elif ("assists" in ql and "points" not in ql and "rebounds" not in ql) or smt == "assists":
        stat_type = "AST"
    elif ("3-pointers" in ql or "three-pointers" in ql or "threes" in ql) or smt == "threes":
        stat_type = "3PT"
    elif ("points" in ql and "rebound" not in ql and "assist" not in ql and "vs." not in ql and " vs " not in ql) or smt == "points":
        stat_type = "PTS"
    else:
        return None

    m_ou = re.search(r"(?:o/u|over/under|over)\s*[:\s]*(\d+(?:\.\d+)?)", ql)
    if not m_ou:
        return None
    ou_val = sf(m_ou.group(1), -1.0)
    if ou_val <= 0.4 or not _is_half_point_line(ou_val):
        return None

    player_raw = ""
    m_col = re.match(
        r"^\s*([^:?]+?)\s*:\s*(?:points|rebounds|assists|3-pointers(?:\s+made)?|threes|passing yards|receiving yards|o/u)",
        q,
        flags=re.IGNORECASE,
    )
    if m_col:
        player_raw = m_col.group(1).strip()
    else:
        m_w = re.match(
            r"^\s*will\s+([A-Za-z][A-Za-z'.\-\s]{2,45}?)\s+(?:score|record|have|throw|catch|get|finish\s+with)\s+(?:over|more than)\s+\d",
            q,
            flags=re.IGNORECASE,
        )
        if m_w:
            player_raw = m_w.group(1).strip()
        else:
            m_p = re.match(
                r"^\s*([A-Za-z][A-Za-z'.\-\s]{2,45}?)\s+(?:points|passing yards|receiving yards)\s+(?:o/u|over/under)",
                q,
                flags=re.IGNORECASE,
            )
            if m_p:
                player_raw = m_p.group(1).strip()
    player_norm = normalize_player_name(player_raw)
    if len(player_norm.split()) < 2:
        return None
    return player_norm, stat_type, round(ou_val, 2)


def fetch_kalshi_t5b_macro_and_ext_sports(now_ts: float) -> Dict[str, List[Dict[str, Any]]]:
    """
    PCL-056 / PCL-069 (`T5B`): Read-only Kalshi institutional quotes for:
      - Macro & Commodities (`KXFEDDECISION`, `KXCPI`, `KXCPICORE`, `KXU3`, `KXGDP`, `KXJOBLESSCLAIMS`, `KXWTI`)
      - Extended Pro/College Sports ML (`KXNCAAMBGAME` limit=200, `KXNCAAWBGAME`, `KXNCAAFGAME`, `KXUFCFIGHT`)
      - College Sports Spreads & Totals (`KXNCAAMBSPREAD`/`TOTAL`, `KXNCAAFSPREAD`/`TOTAL`)
      - NBA/NFL Player Props (`KXNBAPTS`, `KXNFLPASSYDS`, `KXNFLRECYDS`)
    """
    macro_rows: List[Dict[str, Any]] = []
    _macro_specs: Tuple[Tuple[str, str, int], ...] = (
        ("KXFEDDECISION", "FED", 100),
        ("KXCPI", "CPI", 100),
        ("KXCPICORE", "CPICORE", 100),
        ("KXU3", "U3", 100),
        ("KXGDP", "GDP", 100),
        ("KXJOBLESSCLAIMS", "JOBLESS", 100),
        ("KXWTI", "WTI", 100),
    )
    for series, mkind, lim in _macro_specs:
        try:
            doc = _http_json(
                f"https://api.elections.kalshi.com/trade-api/v2/markets?series_ticker={series}&status=open&limit={lim}",
                timeout=7.0,
            )
        except Exception:
            continue
        for m in (doc.get("markets") or []) if isinstance(doc, Mapping) else []:
            if not isinstance(m, Mapping):
                continue
            yb = sf(m.get("yes_bid_dollars"), -1.0)
            ya = sf(m.get("yes_ask_dollars"), -1.0)
            if not (0.01 <= yb < ya <= 0.99) or (ya - yb) > 0.045:
                continue
            close_ts = parse_iso_ts(m.get("close_time"))
            if close_ts <= now_ts or (close_ts - now_ts) > 120.0 * 86400.0:
                continue
            tk = str(m.get("ticker") or "")
            sub = str(m.get("yes_sub_title") or "")
            bucket_k = parse_fed_decision_bucket(tk) or parse_fed_decision_bucket(sub) if mkind == "FED" else None
            fl = sf(m.get("floor_strike"), -999.0)
            cp = sf(m.get("cap_strike"), -999.0)
            macro_rows.append({
                "series": series,
                "kind": mkind,
                "event_ticker": str(m.get("event_ticker") or ""),
                "ticker": tk,
                "title": str(m.get("title") or "")[:120],
                "sub_title": sub[:80],
                "fed_bucket": bucket_k,
                "strike_type": str(m.get("strike_type") or "").strip().lower(),
                "floor_strike": fl if fl > -900.0 else None,
                "cap_strike": cp if cp > -900.0 else None,
                "close_ts": close_ts,
                "date_ymd": str(m.get("close_time") or "")[:10],
                "yes_bid": round(yb, 4),
                "yes_ask": round(ya, 4),
            })

    ext_sports: List[Dict[str, Any]] = []
    for series, league, lim in (
        ("KXNCAAMBGAME", "NCAAB", 200),
        ("KXNCAAWBGAME", "NCAAW", 200),
        ("KXNCAAFGAME", "CFB", 100),
        ("KXUFCFIGHT", "UFC", 60),
    ):
        try:
            doc = _http_json(
                f"https://api.elections.kalshi.com/trade-api/v2/markets?series_ticker={series}&status=open&limit={lim}",
                timeout=7.0,
            )
        except Exception:
            continue
        by_ev: Dict[str, List[Dict[str, Any]]] = {}
        for m in (doc.get("markets") or []) if isinstance(doc, Mapping) else []:
            if not isinstance(m, Mapping):
                continue
            ev_tk = str(m.get("event_ticker") or "").strip()
            sub = str(m.get("yes_sub_title") or "").strip()
            yb = sf(m.get("yes_bid_dollars"), -1.0)
            ya = sf(m.get("yes_ask_dollars"), -1.0)
            if not ev_tk or not sub or not (0.02 <= yb < ya <= 0.98):
                continue
            by_ev.setdefault(ev_tk, []).append({
                "ticker": str(m.get("ticker") or ""),
                "sub": sub,
                "yes_bid": round(yb, 4),
                "yes_ask": round(ya, 4),
                "close_time": str(m.get("close_time") or ""),
            })
        for ev_tk, legs in by_ev.items():
            if len(legs) != 2:
                continue
            l0, l1 = legs[0], legs[1]
            if (l0["yes_ask"] - l0["yes_bid"]) > 0.045 and (l1["yes_ask"] - l1["yes_bid"]) > 0.045:
                continue
            gdate = parse_kalshi_event_ticker_date_ymd(ev_tk)
            ext_sports.append({
                "series": series,
                "league": league,
                "event_ticker": ev_tk,
                "game_date_ymd": gdate,
                "date_ymd": gdate or str(l0["close_time"])[:10],
                "team0": l0["sub"],
                "team1": l1["sub"],
                "t0_bid": l0["yes_bid"],
                "t0_ask": l0["yes_ask"],
                "t0_ticker": l0["ticker"],
                "t1_bid": l1["yes_bid"],
                "t1_ask": l1["yes_ask"],
                "t1_ticker": l1["ticker"],
            })

    # PCL-069: College sports spreads & totals (`KXNCAAMBSPREAD`/`TOTAL`, `KXNCAAFSPREAD`/`TOTAL`)
    ext_by_suffix: Dict[Tuple[str, str], Mapping[str, Any]] = {}
    for sr in ext_sports:
        etk = str(sr.get("event_ticker") or "")
        if "-" in etk:
            ext_by_suffix[(str(sr.get("league") or "").upper(), etk.split("-", 1)[1].upper())] = sr
    _k_sp_re_ext = re.compile(r"^(.+?)\s+wins\s+by\s+over\s+(\d+(?:\.\d+)?)\b", re.IGNORECASE)
    ext_spreads: List[Dict[str, Any]] = []
    ext_totals: List[Dict[str, Any]] = []
    for series, league, kind, lim in (
        ("KXNCAAMBSPREAD", "NCAAB", "spreads", 400),
        ("KXNCAAMBTOTAL", "NCAAB", "totals", 400),
        ("KXNCAAFSPREAD", "CFB", "spreads", 300),
        ("KXNCAAFTOTAL", "CFB", "totals", 300),
    ):
        try:
            doc = _http_json(
                f"https://api.elections.kalshi.com/trade-api/v2/markets?series_ticker={series}&status=open&limit={lim}",
                timeout=8.0,
            )
        except Exception:
            continue
        for m in (doc.get("markets") or []) if isinstance(doc, Mapping) else []:
            if not isinstance(m, Mapping):
                continue
            ev_tk = str(m.get("event_ticker") or "").strip()
            if "-" not in ev_tk:
                continue
            sfx = ev_tk.split("-", 1)[1].upper()
            base_g = ext_by_suffix.get((league, sfx))
            if base_g is None:
                continue
            yb = sf(m.get("yes_bid_dollars"), -1.0)
            ya = sf(m.get("yes_ask_dollars"), -1.0)
            if not (0.10 <= yb < ya <= 0.90) or (ya - yb) > 0.05:
                continue
            fl = sf(m.get("floor_strike"), -1.0)
            if fl <= 0.5 or not _is_half_point_line(fl):
                continue
            ttl_s = str(m.get("yes_sub_title") or m.get("title") or "").strip()
            if kind == "spreads":
                mo = _k_sp_re_ext.match(ttl_s) or _k_sp_re_ext.match(str(m.get("title") or "").strip())
                if not mo:
                    continue
                fav_team = mo.group(1).strip()
                parsed_fl = sf(mo.group(2), -1.0)
                if abs(parsed_fl - fl) > 0.02:
                    continue
                ext_spreads.append({
                    "series": series,
                    "league": league,
                    "event_ticker": ev_tk,
                    "ticker": str(m.get("ticker") or ""),
                    "game_date_ymd": str(base_g.get("game_date_ymd") or parse_kalshi_event_ticker_date_ymd(ev_tk)),
                    "team0": str(base_g.get("team0") or ""),
                    "team1": str(base_g.get("team1") or ""),
                    "fav_team": fav_team,
                    "pm_line": round(-float(fl), 2),
                    "yes_bid": round(yb, 4),
                    "yes_ask": round(ya, 4),
                })
            else:
                if "over" not in ttl_s.lower() and "over" not in str(m.get("title") or "").lower():
                    continue
                ext_totals.append({
                    "series": series,
                    "league": league,
                    "event_ticker": ev_tk,
                    "ticker": str(m.get("ticker") or ""),
                    "game_date_ymd": str(base_g.get("game_date_ymd") or parse_kalshi_event_ticker_date_ymd(ev_tk)),
                    "team0": str(base_g.get("team0") or ""),
                    "team1": str(base_g.get("team1") or ""),
                    "ou_line": round(float(fl), 2),
                    "yes_bid": round(yb, 4),
                    "yes_ask": round(ya, 4),
                })

    # PCL-069 Tier-2 Feed 5: Kalshi NBA/NFL Player Props (`KXNBAPTS`, `KXNFLPASSYDS`, `KXNFLRECYDS`)
    prop_rows: List[Dict[str, Any]] = []
    for series, league, stat_type in (
        ("KXNBAPTS", "NBA", "PTS"),
        ("KXNFLPASSYDS", "NFL", "PASS_YDS"),
        ("KXNFLRECYDS", "NFL", "REC_YDS"),
    ):
        try:
            doc = _http_json(
                f"https://api.elections.kalshi.com/trade-api/v2/markets?series_ticker={series}&status=open&limit=200",
                timeout=7.0,
            )
        except Exception:
            continue
        for m in (doc.get("markets") or []) if isinstance(doc, Mapping) else []:
            if not isinstance(m, Mapping):
                continue
            parsed_p = _parse_kalshi_player_prop_row(m, series=series, league=league, stat_type=stat_type)
            if parsed_p is not None:
                prop_rows.append(parsed_p)

    return {
        "macro": macro_rows,
        "ext_sports": ext_sports,
        "ext_spreads": ext_spreads[:400],
        "ext_totals": ext_totals[:400],
        "props": prop_rows[:300],
    }


def fetch_ornn_index_snapshot() -> Dict[str, Dict[str, Any]]:
    """
    PCL-056 (`T5D`): Fetches live daily settled `OCPI-{H100,H200,B200,B300}` markdown tables
    from `https://data.ornn.com/markets/{slug}.md` (`~4.3 KB` each, `$0/mo`).
    """
    out: Dict[str, Dict[str, Any]] = {}
    for gpu, slug in ORNN_GPU_INDEX_SLUGS.items():
        try:
            md = _http_text(f"https://data.ornn.com/markets/{slug}.md", timeout=8.0)
            parsed = parse_ornn_markdown_history(md)
            if parsed.get("spot", 0.0) > 0.0:
                out[gpu] = parsed
        except Exception:
            continue
    return out


def fetch_yahoo_fed_funds_futures() -> Dict[str, float]:
    """
    PCL-056 (`T5E`): Fetches 30-day Fed Funds Futures (`ZQZ26.CBT`, `ZQF27.CBT`, `ZQH27.CBT`, `ZQ=F`)
    and 3-Month SOFR (`SR3=F`) from Yahoo Finance (`already allowlisted`, `$0/mo`) -> implied rates `%`.
    """
    out: Dict[str, float] = {}
    for sym in ("ZQZ26.CBT", "ZQF27.CBT", "ZQH27.CBT", "ZQ=F", "SR3=F"):
        try:
            url = f"https://query1.finance.yahoo.com/v8/finance/chart/{urllib.parse.quote(sym)}?range=5d&interval=1d"
            d = _http_json(url, timeout=7.0)
            px = sf((((d.get("chart") or {}).get("result") or [{}])[0].get("meta") or {}).get("regularMarketPrice"), 0.0)
            if 85.0 <= px <= 100.0:
                out[sym] = round(100.0 - px, 4)
        except Exception:
            continue
    return out


def fetch_usgs_earthquakes_snapshot(now_ts: float) -> List[Tuple[float, float]]:
    """
    PCL-056 (`T5F`): Fetches global M5.0+ earthquakes over the trailing 14 days from USGS FDSNWS
    GeoJSON (`$0/mo`, official resolution source for Polymarket earthquake count markets).
    Returns compact list of `(event_ts_sec, magnitude)` tuples (`< 15 KB` RAM).
    """
    start_iso = datetime.fromtimestamp(float(now_ts) - 14.0 * 86400.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%S")
    url = f"https://earthquake.usgs.gov/fdsnws/event/1/query?format=geojson&starttime={start_iso}&minmagnitude=5.0"
    try:
        doc = _http_json(url, timeout=10.0)
    except Exception:
        return []
    out: List[Tuple[float, float]] = []
    for feat in (doc.get("features") or []) if isinstance(doc, Mapping) else []:
        if not isinstance(feat, Mapping):
            continue
        props = feat.get("properties") or {}
        t_ms = sf(props.get("time"), 0.0)
        mag = sf(props.get("mag"), 0.0)
        if t_ms > 0.0 and mag >= 5.0:
            out.append((round(t_ms / 1000.0, 1), round(mag, 2)))
    return out


def fetch_gamma_ornn_events(now_ts: float, *, max_events: int = 12) -> List[Dict[str, Any]]:
    """Fetches `0%`-fee Ornn GPU rental price events (`tag_slug=ornn`), retaining `<= 16` rungs/event."""
    out: List[Dict[str, Any]] = []
    try:
        res = _http_json(
            f"https://gamma-api.polymarket.com/events?active=true&closed=false&tag_slug=ornn&limit={max(4, int(max_events))}&order=volume24hr&ascending=false",
            timeout=10.0,
        )
    except Exception:
        return out
    for ev in res if isinstance(res, list) else []:
        if not isinstance(ev, Mapping) or not ev.get("id"):
            continue
        raw_all_o = [m for m in (ev.get("markets") or []) if isinstance(m, Mapping)]
        mkts = [_slim_gamma_market(m) for m in raw_all_o if not m.get("closed") and m.get("acceptingOrders") is not False][:16]
        if mkts:
            out.append({
                "id": str(ev["id"]),
                "title": str(ev.get("title") or "")[:140],
                "startDate": ev.get("startDate"),
                "endDate": ev.get("endDate"),
                "negRisk": bool(ev.get("negRisk")),
                "negRiskAugmented": bool(ev.get("negRiskAugmented")),
                "_unfiltered_market_count": len(raw_all_o),
                "markets": mkts,
            })
    return out


def fetch_gamma_macro_fed_events(now_ts: float) -> List[Dict[str, Any]]:
    """Fetches high-volume Fed/CPI/Unemployment/Macro events (`economics_fees = 1%`)."""
    out: List[Dict[str, Any]] = []
    seen: Set[str] = set()
    for tag in ("fed", "economy"):
        try:
            res = _http_json(
                f"https://gamma-api.polymarket.com/events?active=true&closed=false&tag_slug={tag}&limit=14&order=volume24hr&ascending=false",
                timeout=10.0,
            )
        except Exception:
            continue
        for ev in res if isinstance(res, list) else []:
            if not isinstance(ev, Mapping):
                continue
            eid = str(ev.get("id") or "")
            if not eid or eid in seen:
                continue
            seen.add(eid)
            raw_all_m = [m for m in (ev.get("markets") or []) if isinstance(m, Mapping)]
            mkts = [_slim_gamma_market(m) for m in raw_all_m if not m.get("closed") and m.get("acceptingOrders") is not False][:16]
            if mkts:
                out.append({
                    "id": eid,
                    "title": str(ev.get("title") or "")[:140],
                    "startDate": ev.get("startDate"),
                    "endDate": ev.get("endDate"),
                    "negRisk": bool(ev.get("negRisk")),
                    "negRiskAugmented": bool(ev.get("negRiskAugmented")),
                    "negRiskMarketID": str(ev.get("negRiskMarketID") or ""),
                    "_unfiltered_market_count": len(raw_all_m),
                    "markets": mkts,
                })
    return out


def fetch_gamma_earthquake_events(now_ts: float, *, max_events: int = 8) -> List[Dict[str, Any]]:
    """
    PCL-057 (`T5F`): Fetches active weekly worldwide earthquake count events (`tag_slug=earthquakes`)
    whose end date lies within `(now_ts + 1h, now_ts + 14d]`, matching USGS FDSNWS 14-day window.
    """
    out: List[Dict[str, Any]] = []
    try:
        res = _http_json(
            "https://gamma-api.polymarket.com/events?active=true&closed=false&tag_slug=earthquakes&limit=20&order=volume24hr&ascending=false",
            timeout=9.0,
        )
    except Exception:
        return out
    for ev in res if isinstance(res, list) else []:
        if not isinstance(ev, Mapping) or not ev.get("id"):
            continue
        title = str(ev.get("title") or "")
        tl = title.lower()
        if "earthquake" not in tl or "how many" not in tl or "worldwide" not in tl:
            continue
        end_ts = parse_iso_ts(ev.get("endDate"))
        if end_ts <= float(now_ts) + 3600.0 or (end_ts - float(now_ts)) > 14.0 * 86400.0:
            continue
        raw_all_q = [m for m in (ev.get("markets") or []) if isinstance(m, Mapping)]
        mkts = [
            _slim_gamma_market(m)
            for m in raw_all_q
            if not m.get("closed") and m.get("acceptingOrders") is not False
        ][:16]
        if mkts:
            out.append({
                "id": str(ev["id"]),
                "title": title[:140],
                "startDate": ev.get("startDate"),
                "endDate": ev.get("endDate"),
                "negRisk": bool(ev.get("negRisk")),
                "negRiskAugmented": bool(ev.get("negRiskAugmented")),
                "_unfiltered_market_count": len(raw_all_q),
                "markets": mkts,
            })
            if len(out) >= max(2, int(max_events)):
                break
    return out


def fetch_gamma_markets_by_condition_ids(condition_ids: Sequence[str], *, max_markets: int = 8) -> List[Dict[str, Any]]:
    """
    PCL-057 (`T5A`): Resolves smart-money cohort `condition_id`s directly via Gamma `/markets?condition_ids=`
    so specialist consensus on non-top-32 markets still receives full metadata and CLOB books.
    """
    out: List[Dict[str, Any]] = []
    seen: Set[str] = set()
    for cid in condition_ids:
        c = str(cid or "").strip().lower()
        if not c or c in seen:
            continue
        seen.add(c)
        try:
            res = _http_json(
                f"https://gamma-api.polymarket.com/markets?condition_ids={urllib.parse.quote(c)}",
                timeout=6.0,
            )
            if isinstance(res, list):
                for m in res:
                    if isinstance(m, Mapping) and not m.get("closed") and m.get("acceptingOrders") is not False:
                        out.append(_slim_gamma_market(m))
                        break
        except Exception:
            continue
        if len(out) >= max(1, int(max_markets)):
            break
    return out


def _kickoff_horizon_tier(gs_ts: float, now_ts: float) -> int:
    """
    Deterministic imminent-kickoff priority tier (`PCL-096` `0`-parameter hydration plumbing):
      - Tier 0 (`<= 18h`): Tonight / overnight APAC, EU morning & West-Coast slates (plus valid post-Set-1 live)
      - Tier 1 (`18h..36h`): Next-day slates
      - Tier 2 (`gs_ts <= 0` or `now_ts <= 0`): Unknown kickoff timestamp (preserves synthetic fixture ordering)
      - Tier 3 (`36h..48h`): Day+2 slates
      - Tier 4 (`> 48h`): Multi-day-out weekend/NFL slates (never allowed to starve `<= 36h` slates)
    """
    if gs_ts <= 0.0 or now_ts <= 0.0:
        return 2
    dt_h = (float(gs_ts) - float(now_ts)) / 3600.0
    if dt_h <= 18.0:
        return 0
    if dt_h <= 36.0:
        return 1
    if dt_h <= 48.0:
        return 3
    return 4


def fetch_gamma_sports_alt_trees_and_combat(now_ts: float) -> Dict[str, List[Dict[str, Any]]]:
    """
    PCL-056/PCL-057/PCL-096 (`T5C` + `T5H` + `T6D` + `T7B` + `T8B` + `T8D` + `R0_19..21/26/33`):
    Fetches bounded tight-book PREGAME alt-spread/total sports game trees (NBA/NHL/NCAAB/CFB/NFL,
    prioritized by imminent kickoff tier `<=18h -> 18-36h -> >36h` and round-robined across leagues so
    weekend NFL never starves tonight/tomorrow NBA/NHL/NCAAB), plus UFC (`tag_slug=ufc`) and tradeable
    imminent-first Tennis (`tag_slug=tennis`) trees.
    """
    alt_trees: List[Dict[str, Any]] = []
    ufc_evs: List[Dict[str, Any]] = []
    tennis_evs: List[Dict[str, Any]] = []

    # 1. High-volume PREGAME pro sports game trees: query daily leagues (`nba`, `nhl`, `ncaab`, `college-football`,
    #    `nfl`) before generic `games` so multi-day-out Sunday NFL `volume24hr` never short-circuits at 16 ahead
    #    of tonight/tomorrow `<= 36h` slates (`PCL-096`).
    seen_alt_eids: Set[str] = set()
    staged_alt: List[Tuple[int, str, int, Dict[str, Any]]] = []
    for _alt_slug, _alt_lim in (
        ("nba", 16),
        ("nhl", 16),
        ("ncaab", 16),
        ("college-football", 12),
        ("nfl", 16),
        ("games", 30),
    ):
        if _alt_slug == "games" and sum(1 for t_k, _, _, _ in staged_alt if t_k <= 1) >= 16:
            break
        if len(staged_alt) >= 90:
            break
        try:
            res = _http_json(
                f"https://gamma-api.polymarket.com/events?active=true&closed=false&tag_slug={_alt_slug}&limit={_alt_lim}&order=volume24hr&ascending=false",
                timeout=10.0,
            )
        except Exception:
            continue
        for ev in res if isinstance(res, list) else []:
            if not isinstance(ev, Mapping) or len(staged_alt) >= 90:
                continue
            eid = str(ev.get("id") or "")
            title = str(ev.get("title") or "")
            if not eid or eid in seen_alt_eids or (" vs. " not in title.lower() and " vs " not in title.lower()):
                continue
            raw_mkts = ev.get("markets") or []
            if len(raw_mkts) < 2:
                continue
            tags_l = {str(t.get("slug") or "").lower() for t in (ev.get("tags") or []) if isinstance(t, Mapping)}
            if any(x in tags_l for x in ("esports", "dota-2", "counter-strike-2", "valorant", "soccer", "tennis", "ufc")):
                continue
            league = (
                "NBA" if "nba" in tags_l
                else ("NFL" if "nfl" in tags_l
                else ("NHL" if "nhl" in tags_l
                else ("CFB" if ("cfb" in tags_l or "college-football" in tags_l)
                else ("NCAAB" if ("ncaab" in tags_l or "ncaa" in tags_l or "cbb" in tags_l) else "PRO"))))
            )
            spread_by_team: Dict[str, List[Tuple[float, Dict[str, Any]]]] = {}
            total_cands: List[Tuple[float, Dict[str, Any]]] = []
            ml_cands: List[Dict[str, Any]] = []
            t7b_cands: List[Tuple[float, Dict[str, Any]]] = []
            ev_gs_ts: float = 0.0
            _t7b_us_smts = frozenset({
                "first_half_moneyline", "first_half_spreads", "first_half_totals",
                "team_totals", "first_half_team_totals",
            })
            for m in raw_mkts:
                if not isinstance(m, Mapping) or m.get("closed") or m.get("acceptingOrders") is False:
                    continue
                gs_m = parse_game_start_ts(m.get("gameStartTime"))
                if gs_m > 0.0 and (gs_m - float(now_ts)) < 180.0:
                    continue
                if gs_m > 0.0:
                    ev_gs_ts = gs_m if ev_gs_ts <= 0.0 else min(ev_gs_ts, gs_m)
                smt = str(m.get("sportsMarketType") or "").strip().lower()
                bb, ba = sf(m.get("bestBid"), 0.0), sf(m.get("bestAsk"), 0.0)
                if smt in _t7b_us_smts:
                    if bb > 0.04 and ba > bb and (ba - bb) <= 0.06:
                        sm_7b = _slim_gamma_market(m)
                        sm_7b["_event_id"] = eid
                        t7b_cands.append((abs(((bb + ba) * 0.5) - 0.50), sm_7b))
                    continue
                if smt not in ("spreads", "totals", "moneyline"):
                    continue
                if bb > 0.0 and ba > bb and (ba - bb) > 0.08:
                    continue
                mid_dist = abs(((bb + ba) * 0.5) - 0.50) if (bb > 0.0 and ba > bb) else 0.50
                if smt == "moneyline":
                    if not ml_cands:
                        ml_cands.append(_slim_gamma_market(m))
                    continue
                parsed_alt = parse_sports_alt_line(str(m.get("question") or ""), smt, str(m.get("groupItemTitle") or ""))
                if parsed_alt is None:
                    continue
                ckind, albl, _ = parsed_alt
                slim_m = _slim_gamma_market(m)
                if ckind == "TOTAL":
                    total_cands.append((mid_dist, slim_m))
                elif ckind == "SPREAD":
                    spread_by_team.setdefault(albl, []).append((mid_dist, slim_m))
            if ev_gs_ts <= 0.0:
                ev_gs_ts = parse_game_start_ts(ev.get("startTime") or ev.get("gameStartTime"))
            kept_spreads: List[Dict[str, Any]] = []
            if spread_by_team:
                ranked_teams = sorted(spread_by_team.values(), key=lambda rows_t: -len(rows_t))
                kept_spreads.extend(row_m for _, row_m in sorted(ranked_teams[0], key=lambda x: x[0])[:6])
                if len(ranked_teams) >= 2:
                    kept_spreads.extend(row_m for _, row_m in sorted(ranked_teams[1], key=lambda x: x[0])[:2])
            kept_totals = [row_m for _, row_m in sorted(total_cands, key=lambda x: x[0])[:6]]
            kept_t7b = [row_m for _, row_m in sorted(t7b_cands, key=lambda x: x[0])[:10]]
            kept = kept_spreads + kept_totals + ml_cands[:1]
            if len(kept) >= 4 or len(kept_spreads) >= 3 or len(kept_totals) >= 3 or (ml_cands and (kept_spreads or kept_t7b)):
                seen_alt_eids.add(eid)
                t_tier = _kickoff_horizon_tier(ev_gs_ts, float(now_ts))
                staged_alt.append((
                    t_tier,
                    league,
                    len(staged_alt),
                    {
                        "id": eid,
                        "title": title[:140],
                        "league": league,
                        "endDate": ev.get("endDate"),
                        "game_start_ts": round(ev_gs_ts, 3) if ev_gs_ts > 0.0 else 0.0,
                        "negRisk": bool(ev.get("negRisk")),
                        "markets": kept,
                        "t7b_submarkets": kept_t7b,
                    },
                ))

    # Prioritize imminent kickoff tiers (`<=18h -> 18-36h -> unk -> 36-48h -> >48h`) and round-robin across leagues
    for tier_k in (0, 1, 2, 3, 4):
        if len(alt_trees) >= 16:
            break
        lg_buckets: Dict[str, List[Dict[str, Any]]] = {}
        lg_order: List[str] = []
        for t_k, lg_k, _ord_k, ev_obj in staged_alt:
            if t_k != tier_k:
                continue
            if lg_k not in lg_buckets:
                lg_buckets[lg_k] = []
                lg_order.append(lg_k)
            lg_buckets[lg_k].append(ev_obj)
        r_idx = 0
        while len(alt_trees) < 16 and lg_order:
            progressed = False
            for lg_k in lg_order:
                rows_lg = lg_buckets[lg_k]
                if r_idx < len(rows_lg):
                    alt_trees.append(rows_lg[r_idx])
                    progressed = True
                    if len(alt_trees) >= 16:
                        break
            if not progressed:
                break
            r_idx += 1

    # 2. UFC fight partition trees (`moneyline`, `ufc_go_the_distance`, `ufc_method_of_victory`, `ufc_method_of_finish`)
    #    Omit unused `totals` (round O/U) so 5-round main events never push `ufc_method_of_finish` past `[:10]`.
    _ufc_smts = frozenset({"moneyline", "ufc_go_the_distance", "ufc_method_of_victory", "ufc_method_of_finish"})
    try:
        res = _http_json(
            "https://gamma-api.polymarket.com/events?active=true&closed=false&tag_slug=ufc&limit=8&order=volume24hr&ascending=false",
            timeout=9.0,
        )
        for ev in res if isinstance(res, list) else []:
            if not isinstance(ev, Mapping) or not ev.get("id"):
                continue
            def _ufc_prio(m_obj: Mapping[str, Any]) -> Tuple[int, int]:
                s_u = str(m_obj.get("sportsMarketType") or "").strip().lower()
                if s_u == "moneyline":
                    return (0, 0)
                if s_u == "ufc_go_the_distance":
                    return (1, 0)
                return (2, 0)
            kept = [
                _slim_gamma_market(m)
                for m in sorted(
                    (
                        m
                        for m in (ev.get("markets") or [])
                        if isinstance(m, Mapping) and not m.get("closed") and m.get("acceptingOrders") is not False
                        and str(m.get("sportsMarketType") or "").strip().lower() in _ufc_smts
                    ),
                    key=_ufc_prio,
                )
            ][:10]
            if len(kept) >= 3:
                ufc_evs.append({
                    "id": str(ev["id"]),
                    "title": str(ev.get("title") or "")[:140],
                    "endDate": ev.get("endDate"),
                    "negRisk": bool(ev.get("negRisk")),
                    "markets": kept,
                })
    except Exception:
        pass

    # 3. Tennis BO3/BO5 match trees (`moneyline` required to exclude tournament futures like Australian Open Winner)
    #    PCL-091 + PCL-096: Keep up to 8 prioritized markets (incl. set handicap & set 2 winner), capture authoritative
    #    UMA-resolved Set-1 markets (`_resolved_set1_markets`) for `T8D` post-Set-1 parity, retain pre-match single-ML
    #    Challenger/ATP matches (`len(kept) >= 1`) for `T8B`, drop un-tradeable `_is_inplay` events lacking both
    #    resolved Set-1 and a derivative leg, and sort by imminent kickoff tier (`<=18h -> 18-36h -> >36h`) so
    #    tonight's APAC/EU Challenger slates are never pushed past `[:16]` (`0` extra HTTP calls).
    _tennis_smts = frozenset({
        "moneyline", "tennis_first_set_winner", "tennis_set_winner",
        "tennis_set_totals", "tennis_set_handicap", "totals", "spreads",
    })
    try:
        res = _http_json(
            "https://gamma-api.polymarket.com/events?active=true&closed=false&tag_slug=tennis&limit=32&order=volume24hr&ascending=false",
            timeout=9.0,
        )
        staged_tennis: List[Tuple[int, int, int, Dict[str, Any]]] = []
        for ev in res if isinstance(res, list) else []:
            if not isinstance(ev, Mapping) or not ev.get("id"):
                continue
            title_t = str(ev.get("title") or "").strip()
            tl_t = title_t.lower()
            if "doubles" in tl_t or "mixed" in tl_t or "/" in title_t:
                continue
            raw_t_mkts = [m for m in (ev.get("markets") or []) if isinstance(m, Mapping)]
            resolved_set1: List[Dict[str, Any]] = []
            for m_r in raw_t_mkts:
                smt_r = str(m_r.get("sportsMarketType") or "").strip().lower()
                ql_r = str(m_r.get("question") or "").lower()
                if (
                    (
                        smt_r == "tennis_first_set_winner"
                        or (
                            ("set 1" in ql_r or "1st set" in ql_r)
                            and not any(bad_k in ql_r for bad_k in ("total", "games", "o/u", "handicap", "spread"))
                        )
                    )
                    and str(m_r.get("umaResolutionStatus") or "").strip().lower() == "resolved"
                    and len(resolved_set1) < 2
                ):
                    resolved_set1.append(_slim_gamma_market(m_r))
            open_t = [
                m
                for m in raw_t_mkts
                if not m.get("closed") and m.get("acceptingOrders") is not False
            ]
            ml_t = next((m for m in open_t if str(m.get("sportsMarketType") or "").strip().lower() == "moneyline"), None)
            if ml_t is None:
                continue
            ml_gs_t = parse_game_start_ts(ml_t.get("gameStartTime") or ev.get("startTime") or ev.get("gameStartTime"))
            is_inplay_t = bool(ml_gs_t > 0.0 and (ml_gs_t - float(now_ts)) < 120.0)
            def _t_prio(m_obj: Mapping[str, Any]) -> Tuple[int, int]:
                smt_t = str(m_obj.get("sportsMarketType") or "").strip().lower()
                ql_t = str(m_obj.get("question") or "").lower()
                if smt_t == "moneyline":
                    return (0, 0)
                if smt_t in ("tennis_set_handicap", "tennis_first_set_winner", "tennis_set_totals") or ("set handicap" in ql_t) or ("set 1" in ql_t) or ("1st set" in ql_t) or ("set 2" in ql_t) or ("2nd set" in ql_t) or ("total sets" in ql_t):
                    return (1, 0)
                if smt_t in _tennis_smts:
                    return (2, 0)
                return (3, 0)
            kept = [
                _slim_gamma_market(m)
                for m in sorted(open_t, key=_t_prio)
                if str(m.get("sportsMarketType") or "").strip().lower() in _tennis_smts
                or any(k in str(m.get("question") or "").lower() for k in ("set 1", "1st set", "set 2", "2nd set", "total sets", "set handicap", "set spread"))
            ][:8]
            # PCL-096: Already-started tennis matches without an authoritative UMA-resolved Set-1 AND a derivative
            # leg are rejected by all tennis tracks (`T5H`, `T8B`, `T8D`, `R0_33`); skip them so they never squat slots.
            if is_inplay_t and (not resolved_set1 or len(kept) < 2):
                continue
            if len(kept) >= 1:
                t_tier = 0 if is_inplay_t else _kickoff_horizon_tier(ml_gs_t, float(now_ts))
                is_single_ml_only = 0 if len(kept) >= 2 else 1
                staged_tennis.append((
                    t_tier,
                    is_single_ml_only,
                    len(staged_tennis),
                    {
                        "id": str(ev["id"]),
                        "title": str(ev.get("title") or "")[:140],
                        "endDate": ev.get("endDate"),
                        "startTime": ev.get("startTime") or ev.get("gameStartTime"),
                        "game_start_ts": round(ml_gs_t, 3) if ml_gs_t > 0.0 else 0.0,
                        "negRisk": bool(ev.get("negRisk")),
                        "_is_inplay": is_inplay_t,
                        "_resolved_set1_markets": resolved_set1,
                        "markets": kept,
                    },
                ))
        staged_tennis.sort(key=lambda row_t: (row_t[0], row_t[1], row_t[2]))
        tennis_evs = [row_t[3] for row_t in staged_tennis]
    except Exception:
        pass

    return {"alt_trees": alt_trees, "ufc": ufc_evs, "tennis": tennis_evs}


_SOCCER_SUBMKT_TYPES = frozenset({
    "spreads", "totals", "both_teams_to_score", "soccer_team_totals",
    "double_chance", "soccer_double_chance", "clean_sheet", "soccer_clean_sheet",
})


def fetch_gamma_soccer_paired_events(
    now_ts: float,
    *,
    max_pairs: int = 12,
    max_ml_only: int = 0,
    horizon_days: float = 10.0,
) -> List[Dict[str, Any]]:
    """
    PCL-073 (`T6A`) + PCL-094 (`T8C` / `R0_18`): Fetches upcoming pre-game Soccer 3-Way Moneyline events
    and pairs them with their companion `<Match> - More Markets` derivative events (`spreads`, `totals`,
    `both_teams_to_score`, `soccer_team_totals`, `double_chance`, `clean_sheet`). When `max_ml_only > 0`,
    also appends standalone 3-way `1X2` fixtures (`submarkets=[]`, `_ml_only=True`) from the same HTTP
    response (`0` extra HTTP calls) so `T8C` 3-way Kalshi de-vigged ML and `R0_18` cover full 10-day slates.
    """
    min_iso = datetime.fromtimestamp(float(now_ts) + 180.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    max_iso = datetime.fromtimestamp(float(now_ts) + max(1.0, float(horizon_days)) * 86400.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    raw_all: List[Mapping[str, Any]] = []
    for off in (0, 60):
        try:
            res = _http_json(
                f"https://gamma-api.polymarket.com/events?active=true&closed=false&tag_slug=soccer"
                f"&end_date_min={min_iso}&end_date_max={max_iso}&limit=60&offset={off}"
                f"&order=volume24hr&ascending=false",
                timeout=10.0,
            )
            if isinstance(res, list) and res:
                raw_all.extend(e for e in res if isinstance(e, Mapping))
                if len(res) < 60:
                    break
            else:
                break
        except Exception:
            break

    by_key: Dict[Tuple[str, str, str], Dict[str, Any]] = {}
    for ev in raw_all:
        eid = str(ev.get("id") or "")
        title = str(ev.get("title") or "").strip()
        if not eid or not title:
            continue
        sides = split_matchup_title(title)
        if sides is None:
            continue
        t_home, t_away = sides[0], sides[1]
        nh = normalize_team_label(t_home, strip_club_tokens=True) or normalize_team_label(t_home)
        na = normalize_team_label(t_away, strip_club_tokens=True) or normalize_team_label(t_away)
        if not nh or not na or nh == na:
            continue
        gs_ev = parse_game_start_ts(ev.get("startTime") or ev.get("gameStartTime") or ev.get("endDate"))
        if gs_ev <= 0.0:
            for m0 in (ev.get("markets") or [])[:4]:
                if isinstance(m0, Mapping):
                    gs_ev = parse_game_start_ts(m0.get("gameStartTime") or m0.get("endDate"))
                    if gs_ev > 0.0:
                        break
        if gs_ev <= float(now_ts) + 180.0 or (gs_ev - float(now_ts)) > max(1.0, float(horizon_days)) * 86400.0:
            continue
        day_tag = datetime.fromtimestamp(gs_ev, tz=timezone.utc).strftime("%Y-%m-%d")
        pair_k = (nh, na, day_tag)
        slot = by_key.setdefault(
            pair_k,
            {
                "id": "",
                "more_event_id": "",
                "title": f"{t_home} vs. {t_away}"[:120],
                "home_team": t_home[:60],
                "away_team": t_away[:60],
                "game_start_ts": gs_ev,
                "ml_markets": [],
                "submarkets": [],
                "t7b_submarkets": [],
                "vol24": 0.0,
            },
        )
        slot["vol24"] += sf(ev.get("volume24hr", ev.get("volume")), 0.0)
        tl_soc = title.lower()
        is_more = any(s in tl_soc for s in ("more markets", "exact score", "halftime result"))
        if not is_more and not slot["id"]:
            slot["id"] = eid
        elif "more markets" in tl_soc and not slot["more_event_id"]:
            slot["more_event_id"] = eid

        _t7b_soc_smts = frozenset({
            "first_half_totals", "both_teams_to_score_first_half",
            "soccer_first_half_team_totals", "soccer_exact_score", "soccer_halftime_result",
        })
        for m in (ev.get("markets") or []):
            if not isinstance(m, Mapping) or m.get("closed") or m.get("acceptingOrders") is False:
                continue
            smt = str(m.get("sportsMarketType") or "").strip().lower()
            if smt == "moneyline" and not is_more:
                if len(slot["ml_markets"]) < 4:
                    slot["ml_markets"].append(_slim_gamma_market(m))
            elif smt in _t7b_soc_smts:
                bb, ba = sf(m.get("bestBid"), 0.0), sf(m.get("bestAsk"), 0.0)
                if bb >= 0.04 and ba > bb and (ba - bb) <= 0.055:
                    sm_7b = _slim_gamma_market(m)
                    sm_7b["_event_id"] = eid
                    slot["t7b_submarkets"].append(sm_7b)
            elif smt in _SOCCER_SUBMKT_TYPES:
                ql = str(m.get("question") or "").lower()
                if any(w in ql for w in ("1st half", "2nd half", "first half", "second half", "1h ", "2h ")):
                    continue
                bb, ba = sf(m.get("bestBid"), 0.0), sf(m.get("bestAsk"), 0.0)
                if bb > 0.0 and ba > bb and (ba - bb) > 0.08:
                    continue
                sm_slim = _slim_gamma_market(m)
                sm_slim["_event_id"] = eid
                slot["submarkets"].append(sm_slim)

    paired: List[Dict[str, Any]] = []
    ml_only: List[Dict[str, Any]] = []
    for slot in sorted(by_key.values(), key=lambda s: -sf(s.get("vol24"), 0.0)):
        if not slot["id"] or len(slot["ml_markets"]) < 3:
            continue
        if not slot["submarkets"] and not slot["t7b_submarkets"]:
            if int(max_ml_only) > 0 and len(slot["ml_markets"]) == 3 and len(ml_only) < int(max_ml_only):
                slot["_ml_only"] = True
                ml_only.append(slot)
            continue
        if len(paired) >= max(2, int(max_pairs)):
            continue
        # Prioritize O/U 2.5 first (calibration anchor), then highest volume full-game submarkets (<= 12)
        subs_sorted = sorted(
            slot["submarkets"],
            key=lambda sm: (
                0 if (str(sm.get("sportsMarketType") or "").lower() == "totals" and "2.5" in str(sm.get("question") or "")) else 1,
                -sf(sm.get("volumeNum", sm.get("volume")), 0.0),
            ),
        )[:12]
        slot["submarkets"] = subs_sorted
        slot["t7b_submarkets"] = sorted(
            slot["t7b_submarkets"],
            key=lambda sm: -sf(sm.get("volumeNum", sm.get("volume")), 0.0),
        )[:10]
        paired.append(slot)
        if len(paired) >= max(2, int(max_pairs)) and (int(max_ml_only) <= 0 or len(ml_only) >= int(max_ml_only)):
            break
    return paired + ml_only


def fetch_gamma_hit_price_barrier_events(now_ts: float, *, max_events: int = 16) -> List[Dict[str, Any]]:
    """
    PCL-073 (`T6B`): Fetches dedicated multi-strike `hit-price` touch-barrier events (`tag_slug=hit-price`
    + `commodities` + `stocks`) with `0.20 <= tte_days <= 32.0`, retaining up to `14` liquid strikes/event.
    """
    out: List[Dict[str, Any]] = []
    seen: Set[str] = set()
    for tag, lim in (("hit-price", 30), ("commodities", 20), ("stocks", 20)):
        if len(out) >= max(4, int(max_events)):
            break
        try:
            res = _http_json(
                f"https://gamma-api.polymarket.com/events?active=true&closed=false&tag_slug={tag}&limit={lim}&order=volume24hr&ascending=false",
                timeout=10.0,
            )
        except Exception:
            continue
        for ev in res if isinstance(res, list) else []:
            if not isinstance(ev, Mapping) or len(out) >= max(4, int(max_events)):
                continue
            eid = str(ev.get("id") or "")
            title = str(ev.get("title") or "")
            if not eid or eid in seen:
                continue
            kept: List[Dict[str, Any]] = []
            for m in (ev.get("markets") or []):
                if not isinstance(m, Mapping) or m.get("closed") or m.get("acceptingOrders") is False:
                    continue
                end_ts = parse_iso_ts(m.get("endDate") or ev.get("endDate"))
                tte_d = (end_ts - float(now_ts)) / 86400.0 if end_ts > 0.0 else 0.0
                if not (0.20 <= tte_d <= 32.0):
                    continue
                if parse_touch_barrier_ladder_question(str(m.get("question") or ""), title) is None:
                    continue
                sm = _slim_gamma_market(m)
                sm["_event_id"] = eid
                sm["_event_title"] = title[:120]
                kept.append(sm)
            if len(kept) >= 2:
                kept.sort(key=lambda x: -sf(x.get("volumeNum", x.get("volume")), 0.0))
                seen.add(eid)
                out.append({
                    "id": eid,
                    "title": title[:140],
                    "endDate": ev.get("endDate"),
                    "negRisk": bool(ev.get("negRisk")),
                    "markets": kept[:14],
                })
    return out


def fetch_kalshi_t7c_extended_oracle_snapshot(
    now_ts: float,
    *,
    kalshi_sports: Sequence[Mapping[str, Any]] = (),
) -> Dict[str, List[Dict[str, Any]]]:
    """
    PCL-074 (`T7C`): Read-only CFTC-regulated Kalshi institutional books across 1,100+ tight series
    untouched by `T4H`/`T5B` (`100%` Polymarket execution per `D-013`):
      1. `nba_ext_props`: `KXNBAREB`, `KXNBAAST`, `KXNBA3PT` (`<= 240` tight rows)
      2. `us_1h_lines`  : `KXNBA1HSPREAD`/`TOTAL`, `KXNFL1HSPREAD`/`TOTAL` joined on `(league, event_suffix)` (`<= 240` rows)
      3. `eu_soccer`    : `KXLALIGA*`, `KXSERIEA*`, `KXBUNDESLIGA*`, `KXUCL*` 2-way `.5`-hook spreads/totals (`<= 240` rows)
    """
    nba_props: List[Dict[str, Any]] = []
    for series, stat_type in (("KXNBAREB", "REB"), ("KXNBAAST", "AST"), ("KXNBA3PT", "3PT")):
        try:
            doc = _http_json(
                f"https://api.elections.kalshi.com/trade-api/v2/markets?series_ticker={series}&status=open&limit=200",
                timeout=7.0,
            )
        except Exception:
            continue
        for m in (doc.get("markets") or []) if isinstance(doc, Mapping) else []:
            if isinstance(m, Mapping):
                pp = _parse_kalshi_player_prop_row(m, series=series, league="NBA", stat_type=stat_type)
                if pp is not None:
                    nba_props.append(pp)

    game_by_sfx: Dict[Tuple[str, str], Mapping[str, Any]] = {}
    for sr in kalshi_sports:
        etk = str(sr.get("event_ticker") or "")
        if "-" in etk:
            game_by_sfx[(str(sr.get("league") or "").upper(), etk.split("-", 1)[1].upper())] = sr

    _k_1h_sp_re = re.compile(
        r"^(.+?)\s+wins(?:\s+(?:the\s+)?(?:1st\s+half|first\s+half|1h))?\s+by\s+(?:over|more than)\s+(\d+(?:\.\d+)?)\b",
        re.IGNORECASE,
    )
    us_1h_lines: List[Dict[str, Any]] = []
    for series, league, kind in (
        ("KXNBA1HSPREAD", "NBA", "spreads"),
        ("KXNBA1HTOTAL", "NBA", "totals"),
        ("KXNFL1HSPREAD", "NFL", "spreads"),
        ("KXNFL1HTOTAL", "NFL", "totals"),
    ):
        try:
            doc = _http_json(
                f"https://api.elections.kalshi.com/trade-api/v2/markets?series_ticker={series}&status=open&limit=200",
                timeout=7.0,
            )
        except Exception:
            continue
        for m in (doc.get("markets") or []) if isinstance(doc, Mapping) else []:
            if not isinstance(m, Mapping):
                continue
            ev_tk = str(m.get("event_ticker") or "").strip()
            if "-" not in ev_tk:
                continue
            sfx = ev_tk.split("-", 1)[1].upper()
            base_g = game_by_sfx.get((league, sfx))
            if base_g is None:
                continue
            yb, ya = sf(m.get("yes_bid_dollars"), -1.0), sf(m.get("yes_ask_dollars"), -1.0)
            if not (0.06 <= yb < ya <= 0.94) or (ya - yb) > 0.045:
                continue
            fl = sf(m.get("floor_strike"), -1.0)
            if fl <= 0.4 or not _is_half_point_line(fl):
                continue
            raw_title = str(m.get("title") or "").strip()
            ttl_s = str(m.get("yes_sub_title") or raw_title).strip()
            if kind == "spreads":
                mo = _k_1h_sp_re.match(ttl_s) or _k_1h_sp_re.match(raw_title)
                if not mo or abs(sf(mo.group(2), -1.0) - fl) > 0.02:
                    continue
                us_1h_lines.append({
                    "series": series,
                    "league": league,
                    "kind": "FIRST_HALF_SPREAD",
                    "event_ticker": ev_tk,
                    "ticker": str(m.get("ticker") or ""),
                    "game_date_ymd": str(base_g.get("game_date_ymd") or parse_kalshi_event_ticker_date_ymd(ev_tk)),
                    "team0": str(base_g.get("team0") or ""),
                    "team1": str(base_g.get("team1") or ""),
                    "fav_team": mo.group(1).strip(),
                    "pm_line": round(-float(fl), 2),
                    "yes_bid": round(yb, 4),
                    "yes_ask": round(ya, 4),
                })
            else:
                if "over" not in ttl_s.lower() and "over" not in raw_title.lower():
                    continue
                us_1h_lines.append({
                    "series": series,
                    "league": league,
                    "kind": "FIRST_HALF_TOTAL",
                    "event_ticker": ev_tk,
                    "ticker": str(m.get("ticker") or ""),
                    "game_date_ymd": str(base_g.get("game_date_ymd") or parse_kalshi_event_ticker_date_ymd(ev_tk)),
                    "team0": str(base_g.get("team0") or ""),
                    "team1": str(base_g.get("team1") or ""),
                    "ou_line": round(float(fl), 2),
                    "yes_bid": round(yb, 4),
                    "yes_ask": round(ya, 4),
                })

    _eu_vs_re = re.compile(r"^\s*([^:?]+?)\s+(?:vs\.?|v\.?|at|@)\s+([^:?]+?)(?:\s*:|\s+total|\s+spread|\?|$)", re.IGNORECASE)
    _eu_sp_re = re.compile(r"^(.+?)\s+wins\s+by\s+(?:over|more than)\s+(\d+(?:\.\d+)?)\b", re.IGNORECASE)
    eu_raw_rows: List[Dict[str, Any]] = []
    eu_spread_teams: Dict[Tuple[str, str], List[str]] = {}
    eu_spread_norms: Dict[Tuple[str, str], Set[str]] = {}

    def _record_eu_team(sfx_key: Tuple[str, str], raw_name: str) -> None:
        clean = str(raw_name or "").strip()
        if not clean:
            return
        norm = normalize_team_label(clean)
        if not norm or norm in ("yes", "no", "over", "under"):
            return
        seen_n = eu_spread_norms.setdefault(sfx_key, set())
        if norm not in seen_n:
            seen_n.add(norm)
            eu_spread_teams.setdefault(sfx_key, []).append(clean)

    for series, league, kind in (
        ("KXLALIGASPREAD", "LALIGA", "spreads"),
        ("KXLALIGATOTAL", "LALIGA", "totals"),
        ("KXSERIEASPREAD", "SERIEA", "spreads"),
        ("KXSERIEATOTAL", "SERIEA", "totals"),
        ("KXBUNDESLIGASPREAD", "BUNDESLIGA", "spreads"),
        ("KXBUNDESLIGATOTAL", "BUNDESLIGA", "totals"),
        ("KXUCLSPREAD", "UCL", "spreads"),
        ("KXUCLTOTAL", "UCL", "totals"),
    ):
        try:
            doc = _http_json(
                f"https://api.elections.kalshi.com/trade-api/v2/markets?series_ticker={series}&status=open&limit=150",
                timeout=7.0,
            )
        except Exception:
            continue
        for m in (doc.get("markets") or []) if isinstance(doc, Mapping) else []:
            if not isinstance(m, Mapping):
                continue
            ev_tk = str(m.get("event_ticker") or "").strip()
            gdate_eu = parse_kalshi_event_ticker_date_ymd(ev_tk)
            if not ev_tk or not gdate_eu:
                continue
            yb, ya = sf(m.get("yes_bid_dollars"), -1.0), sf(m.get("yes_ask_dollars"), -1.0)
            if not (0.06 <= yb < ya <= 0.94) or (ya - yb) > 0.045:
                continue
            fl = sf(m.get("floor_strike"), -1.0)
            if fl <= 0.4 or not _is_half_point_line(fl):
                continue
            raw_title = str(m.get("title") or "").strip()
            ttl_s = str(m.get("yes_sub_title") or raw_title).strip()
            m_vs = _eu_vs_re.search(raw_title)
            et0 = m_vs.group(1).strip() if m_vs else ""
            et1 = m_vs.group(2).strip() if m_vs else ""
            ev_sfx = ev_tk.split("-", 1)[1].upper() if "-" in ev_tk else ev_tk.upper()
            sfx_key = (league, ev_sfx)
            if kind == "spreads":
                mo = _eu_sp_re.match(ttl_s) or _eu_sp_re.search(raw_title)
                if not mo or abs(sf(mo.group(2), -1.0) - fl) > 0.02:
                    continue
                fav_nm = mo.group(1).strip()
                _record_eu_team(sfx_key, et0)
                _record_eu_team(sfx_key, et1)
                _record_eu_team(sfx_key, fav_nm)
                eu_raw_rows.append({
                    "series": series,
                    "league": league,
                    "kind": "SPREAD",
                    "event_ticker": ev_tk,
                    "ticker": str(m.get("ticker") or ""),
                    "game_date_ymd": gdate_eu,
                    "team0": et0,
                    "team1": et1,
                    "fav_team": fav_nm,
                    "pm_line": round(-float(fl), 2),
                    "yes_bid": round(yb, 4),
                    "yes_ask": round(ya, 4),
                    "_sfx_key": sfx_key,
                })
            else:
                if "over" not in ttl_s.lower() and "over" not in raw_title.lower():
                    continue
                eu_raw_rows.append({
                    "series": series,
                    "league": league,
                    "kind": "TOTAL",
                    "event_ticker": ev_tk,
                    "ticker": str(m.get("ticker") or ""),
                    "game_date_ymd": gdate_eu,
                    "team0": et0,
                    "team1": et1,
                    "ou_line": round(float(fl), 2),
                    "yes_bid": round(yb, 4),
                    "yes_ask": round(ya, 4),
                    "_sfx_key": sfx_key,
                })

    eu_soccer: List[Dict[str, Any]] = []
    for row in eu_raw_rows:
        sfx_key = row.pop("_sfx_key")
        teams = eu_spread_teams.get(sfx_key)
        if (not row["team0"] or not row["team1"]) and teams and len(teams) == 2:
            row["team0"], row["team1"] = teams[0], teams[1]
        if row.get("kind") == "TOTAL" and (not row["team0"] or not row["team1"]):
            # PCL-079/PCL-088: Remain strictly fail-closed on teamless TOTAL rows without exact 2-team SPREAD proof.
            continue
        eu_soccer.append(row)

    return {
        "nba_ext_props": nba_props[:240],
        "us_1h_lines": us_1h_lines[:240],
        "eu_soccer": eu_soccer[:240],
    }


def fetch_kalshi_wave7_oracle_snapshot(
    now_ts: float,
    *,
    prev_snap: Optional[Mapping[str, List[Dict[str, Any]]]] = None,
    sleep_sec: float = 0.10,
) -> Dict[str, List[Dict[str, Any]]]:
    """
    PCL-091 Wave-7 (`T8A` / `T8B` / `T8C`) Read-Only Kalshi Public Oracle Fetcher (`$0/mo`, `180s` TTL):
      - `T8A` Extended Esports: `KXCODGAME`, `KXCS2MAP`, `KXDOTA2MAP`, `KXCS2SPREAD`.
      - `T8B` Tennis: `KXATPCHALLENGERMATCH`, `KXATPMATCH`, `KXWTAMATCH`, `KXATPCHALLENGERSETWINNER`.
      - `T8C` EU Soccer Extended & 3-Way ML: `KXLIGUE1SPREAD`/`TOTAL`, `KXUELSPREAD`/`TOTAL`,
        `KXEPLGAME`, `KXLALIGAGAME`, `KXSERIEAGAME`, `KXBUNDESLIGAGAME`, `KXLIGUE1GAME`, `KXUCLGAME`, `KXUELGAME`.
    Polite spacing (`sleep_sec`) + fail-soft HTTP `429` protection retains prior cached rows per domain
    instead of wiping snapshots or tripping rate limits on `T5B`/`T7C`.
    """
    _prev = prev_snap if isinstance(prev_snap, Mapping) else {}
    rate_limited = False

    def _get_series(series: str, limit: int = 100) -> Optional[List[Mapping[str, Any]]]:
        nonlocal rate_limited
        if rate_limited:
            return None
        if sleep_sec > 0.0:
            time.sleep(float(sleep_sec))
        try:
            doc = _http_json(
                f"https://api.elections.kalshi.com/trade-api/v2/markets?series_ticker={series}&status=open&limit={int(limit)}",
                timeout=7.0,
            )
            return [m for m in (doc.get("markets") or []) if isinstance(m, Mapping)] if isinstance(doc, Mapping) else []
        except urllib.error.HTTPError as he:
            if int(getattr(he, "code", 0) or 0) == 429:
                rate_limited = True
            return None
        except Exception:
            return None

    # 1. T8A Extended Esports
    esports_cod: List[Dict[str, Any]] = []
    esports_maps: List[Dict[str, Any]] = []
    esports_spreads: List[Dict[str, Any]] = []
    _map_num_re = re.compile(r"\b(?:map|game)\s*([1-5])\b", re.IGNORECASE)
    _esp_sp_re = re.compile(r"^(.+?)\s+wins\s+by\s+(?:over|more than)\s+(\d+(?:\.\d+)?)\s+maps?\b", re.IGNORECASE)

    cod_ms = _get_series("KXCODGAME", 80)
    if cod_ms is not None:
        by_ev: Dict[str, List[Dict[str, Any]]] = {}
        for m in cod_ms:
            ev_tk = str(m.get("event_ticker") or "").strip()
            sub = str(m.get("yes_sub_title") or "").strip()
            yb, ya = sf(m.get("yes_bid_dollars"), -1.0), sf(m.get("yes_ask_dollars"), -1.0)
            if not ev_tk or not sub or not (0.02 <= yb < ya <= 0.98):
                continue
            by_ev.setdefault(ev_tk, []).append({
                "ticker": str(m.get("ticker") or ""), "sub": sub,
                "yes_bid": round(yb, 4), "yes_ask": round(ya, 4),
                "close_time": str(m.get("close_time") or ""),
            })
        for ev_tk, legs in by_ev.items():
            if len(legs) != 2:
                continue
            l0, l1 = legs[0], legs[1]
            if (l0["yes_ask"] - l0["yes_bid"]) > 0.065 and (l1["yes_ask"] - l1["yes_bid"]) > 0.065:
                continue
            gd = parse_kalshi_event_ticker_date_ymd(ev_tk)
            esports_cod.append({
                "series": "KXCODGAME", "game": "COD", "event_ticker": ev_tk,
                "game_date_ymd": gd, "date_ymd": gd or l0["close_time"][:10],
                "team0": l0["sub"], "team1": l1["sub"],
                "t0_bid": l0["yes_bid"], "t0_ask": l0["yes_ask"], "t0_ticker": l0["ticker"],
                "t1_bid": l1["yes_bid"], "t1_ask": l1["yes_ask"], "t1_ticker": l1["ticker"],
            })
    elif _prev.get("esports_cod"):
        esports_cod = list(_prev["esports_cod"])

    maps_ok = False
    for s_m, gc_m in (("KXCS2MAP", "CS2"), ("KXDOTA2MAP", "DOTA2")):
        rows_m = _get_series(s_m, 100)
        if rows_m is None:
            continue
        maps_ok = True
        by_ev_m: Dict[str, List[Dict[str, Any]]] = {}
        for m in rows_m:
            ev_tk = str(m.get("event_ticker") or "").strip()
            sub = str(m.get("yes_sub_title") or "").strip()
            ttl = str(m.get("title") or "").strip()
            yb, ya = sf(m.get("yes_bid_dollars"), -1.0), sf(m.get("yes_ask_dollars"), -1.0)
            if not ev_tk or not sub or not (0.02 <= yb < ya <= 0.98):
                continue
            mm = _map_num_re.search(ttl)
            map_num = int(mm.group(1)) if mm else 0
            if map_num <= 0:
                msfx = re.search(r"-([1-5])$", ev_tk)
                map_num = int(msfx.group(1)) if msfx else 0
            if map_num not in (1, 2, 3, 4, 5):
                continue
            by_ev_m.setdefault(ev_tk, []).append({
                "ticker": str(m.get("ticker") or ""), "sub": sub, "map_num": map_num,
                "yes_bid": round(yb, 4), "yes_ask": round(ya, 4),
                "close_time": str(m.get("close_time") or ""),
            })
        for ev_tk, legs in by_ev_m.items():
            if len(legs) != 2 or legs[0]["map_num"] != legs[1]["map_num"]:
                continue
            l0, l1 = legs[0], legs[1]
            if (l0["yes_ask"] - l0["yes_bid"]) > 0.065 and (l1["yes_ask"] - l1["yes_bid"]) > 0.065:
                continue
            gd = parse_kalshi_event_ticker_date_ymd(ev_tk)
            esports_maps.append({
                "series": s_m, "game": gc_m, "event_ticker": ev_tk, "map_num": l0["map_num"],
                "game_date_ymd": gd, "date_ymd": gd or l0["close_time"][:10],
                "team0": l0["sub"], "team1": l1["sub"],
                "t0_bid": l0["yes_bid"], "t0_ask": l0["yes_ask"], "t0_ticker": l0["ticker"],
                "t1_bid": l1["yes_bid"], "t1_ask": l1["yes_ask"], "t1_ticker": l1["ticker"],
            })
    if not maps_ok and _prev.get("esports_maps"):
        esports_maps = list(_prev["esports_maps"])

    sp_ms = _get_series("KXCS2SPREAD", 80)
    if sp_ms is not None:
        by_ev_sp_teams: Dict[str, List[str]] = {}
        raw_sp: List[Dict[str, Any]] = []
        for m in sp_ms:
            ev_tk = str(m.get("event_ticker") or "").strip()
            ttl = str(m.get("yes_sub_title") or m.get("title") or "").strip()
            fl = sf(m.get("floor_strike"), -1.0)
            yb, ya = sf(m.get("yes_bid_dollars"), -1.0), sf(m.get("yes_ask_dollars"), -1.0)
            mo = _esp_sp_re.match(ttl)
            if not ev_tk or not mo or fl not in (1.5, 2.5):
                continue
            fav = mo.group(1).strip()
            tms = by_ev_sp_teams.setdefault(ev_tk, [])
            if fav and all(normalize_team_label(fav) != normalize_team_label(x) for x in tms):
                tms.append(fav)
            if not (0.04 <= yb < ya <= 0.96) or (ya - yb) > 0.065:
                continue
            gd = parse_kalshi_event_ticker_date_ymd(ev_tk)
            raw_sp.append({
                "series": "KXCS2SPREAD", "game": "CS2", "event_ticker": ev_tk,
                "ticker": str(m.get("ticker") or ""), "fav_team": fav,
                "pm_line": round(-float(fl), 2), "game_date_ymd": gd,
                "date_ymd": gd or str(m.get("close_time") or "")[:10],
                "yes_bid": round(yb, 4), "yes_ask": round(ya, 4),
            })
        for r in raw_sp:
            tms = by_ev_sp_teams.get(r["event_ticker"]) or []
            if len(tms) == 2:
                r["team0"], r["team1"] = tms[0], tms[1]
                esports_spreads.append(r)
    elif _prev.get("esports_spreads"):
        esports_spreads = list(_prev["esports_spreads"])

    # 2. T8B Tennis (`KXATPCHALLENGERMATCH`, `KXATPMATCH`, `KXWTAMATCH`, `KXATPCHALLENGERSETWINNER`)
    tennis_ml: List[Dict[str, Any]] = []
    tennis_sets: List[Dict[str, Any]] = []
    ten_ml_ok = False
    for s_t, tour in (("KXATPCHALLENGERMATCH", "ATP_CH"), ("KXATPMATCH", "ATP"), ("KXWTAMATCH", "WTA")):
        rows_t = _get_series(s_t, 100)
        if rows_t is None:
            continue
        ten_ml_ok = True
        by_ev_t: Dict[str, List[Dict[str, Any]]] = {}
        for m in rows_t:
            ev_tk = str(m.get("event_ticker") or "").strip()
            sub = str(m.get("yes_sub_title") or "").strip()
            yb, ya = sf(m.get("yes_bid_dollars"), -1.0), sf(m.get("yes_ask_dollars"), -1.0)
            if not ev_tk or not sub or "/" in sub or not (0.02 <= yb < ya <= 0.98):
                continue
            by_ev_t.setdefault(ev_tk, []).append({
                "ticker": str(m.get("ticker") or ""), "sub": sub,
                "yes_bid": round(yb, 4), "yes_ask": round(ya, 4),
                "close_time": str(m.get("close_time") or ""),
            })
        for ev_tk, legs in by_ev_t.items():
            if len(legs) != 2:
                continue
            l0, l1 = legs[0], legs[1]
            if (l0["yes_ask"] - l0["yes_bid"]) > 0.06 and (l1["yes_ask"] - l1["yes_bid"]) > 0.06:
                continue
            gd = parse_kalshi_event_ticker_date_ymd(ev_tk)
            tennis_ml.append({
                "series": s_t, "tour": tour, "event_ticker": ev_tk,
                "game_date_ymd": gd, "date_ymd": gd or l0["close_time"][:10],
                "player0": l0["sub"], "player1": l1["sub"],
                "p0_bid": l0["yes_bid"], "p0_ask": l0["yes_ask"], "p0_ticker": l0["ticker"],
                "p1_bid": l1["yes_bid"], "p1_ask": l1["yes_ask"], "p1_ticker": l1["ticker"],
            })
    if not ten_ml_ok and _prev.get("tennis_ml"):
        tennis_ml = list(_prev["tennis_ml"])

    _set_num_re = re.compile(r"\bset\s*([1-3])\b", re.IGNORECASE)
    ts_ms = _get_series("KXATPCHALLENGERSETWINNER", 100)
    if ts_ms is not None:
        by_ev_ts: Dict[str, List[Dict[str, Any]]] = {}
        for m in ts_ms:
            ev_tk = str(m.get("event_ticker") or "").strip()
            sub = str(m.get("yes_sub_title") or "").strip()
            ttl = str(m.get("title") or "").strip()
            yb, ya = sf(m.get("yes_bid_dollars"), -1.0), sf(m.get("yes_ask_dollars"), -1.0)
            if not ev_tk or not sub or "/" in sub or not (0.02 <= yb < ya <= 0.98):
                continue
            ms = _set_num_re.search(ttl)
            sn = int(ms.group(1)) if ms else 0
            if sn not in (1, 2):
                continue
            by_ev_ts.setdefault(ev_tk, []).append({
                "ticker": str(m.get("ticker") or ""), "sub": sub, "set_num": sn,
                "yes_bid": round(yb, 4), "yes_ask": round(ya, 4),
                "close_time": str(m.get("close_time") or ""),
            })
        for ev_tk, legs in by_ev_ts.items():
            if len(legs) != 2 or legs[0]["set_num"] != legs[1]["set_num"]:
                continue
            l0, l1 = legs[0], legs[1]
            if (l0["yes_ask"] - l0["yes_bid"]) > 0.06 and (l1["yes_ask"] - l1["yes_bid"]) > 0.06:
                continue
            gd = parse_kalshi_event_ticker_date_ymd(ev_tk)
            tennis_sets.append({
                "series": "KXATPCHALLENGERSETWINNER", "tour": "ATP_CH", "event_ticker": ev_tk,
                "set_num": l0["set_num"], "game_date_ymd": gd, "date_ymd": gd or l0["close_time"][:10],
                "player0": l0["sub"], "player1": l1["sub"],
                "p0_bid": l0["yes_bid"], "p0_ask": l0["yes_ask"], "p0_ticker": l0["ticker"],
                "p1_bid": l1["yes_bid"], "p1_ask": l1["yes_ask"], "p1_ticker": l1["ticker"],
            })
    elif _prev.get("tennis_sets"):
        tennis_sets = list(_prev["tennis_sets"])

    # 3. T8C EU Soccer 3-Way ML (`KXEPLGAME`, `KXLALIGAGAME`, `KXSERIEAGAME`, `KXBUNDESLIGAGAME`, `KXLIGUE1GAME`, `KXUCLGAME`, `KXUELGAME`)
    eu_soccer_3way: List[Dict[str, Any]] = []
    sfx_teams_idx: Dict[Tuple[str, str], List[str]] = {}
    soc_3w_ok = False
    for s_3, lg_3 in (
        ("KXEPLGAME", "EPL"),
        ("KXLALIGAGAME", "LALIGA"),
        ("KXSERIEAGAME", "SERIEA"),
        ("KXBUNDESLIGAGAME", "BUNDESLIGA"),
        ("KXLIGUE1GAME", "LIGUE1"),
        ("KXUCLGAME", "UCL"),
        ("KXUELGAME", "UEL"),
    ):
        rows_3 = _get_series(s_3, 100)
        if rows_3 is None:
            continue
        soc_3w_ok = True
        by_ev_3: Dict[str, List[Dict[str, Any]]] = {}
        for m in rows_3:
            ev_tk = str(m.get("event_ticker") or "").strip()
            sub = str(m.get("yes_sub_title") or "").strip()
            yb, ya = sf(m.get("yes_bid_dollars"), -1.0), sf(m.get("yes_ask_dollars"), -1.0)
            if not ev_tk or not sub or not (0.02 <= yb < ya <= 0.96):
                continue
            by_ev_3.setdefault(ev_tk, []).append({
                "ticker": str(m.get("ticker") or ""), "sub": sub,
                "yes_bid": round(yb, 4), "yes_ask": round(ya, 4),
                "close_time": str(m.get("close_time") or ""),
            })
        for ev_tk, legs in by_ev_3.items():
            if len(legs) != 3:
                continue
            tie_l = [l for l in legs if l["sub"].strip().lower() in ("tie", "draw")]
            tm_ls = [l for l in legs if l["sub"].strip().lower() not in ("tie", "draw")]
            if len(tie_l) != 1 or len(tm_ls) != 2:
                continue
            t0, t1, td = tm_ls[0], tm_ls[1], tie_l[0]
            sfx = ev_tk.split("-", 1)[1] if "-" in ev_tk else ev_tk
            sfx_teams_idx[(lg_3, sfx)] = [t0["sub"], t1["sub"]]
            dv = devig_kalshi_three_way_soccer(
                home_bid=t0["yes_bid"], home_ask=t0["yes_ask"],
                draw_bid=td["yes_bid"], draw_ask=td["yes_ask"],
                away_bid=t1["yes_bid"], away_ask=t1["yes_ask"],
            )
            if dv is None:
                continue
            gd = parse_kalshi_event_ticker_date_ymd(ev_tk)
            eu_soccer_3way.append({
                "series": s_3, "league": lg_3, "event_ticker": ev_tk,
                "game_date_ymd": gd, "date_ymd": gd or t0["close_time"][:10],
                "team0": t0["sub"], "team1": t1["sub"],
                "t0_ticker": t0["ticker"], "t1_ticker": t1["ticker"], "draw_ticker": td["ticker"],
                "p_t0": dv["p_home"], "p_t1": dv["p_away"], "p_draw": dv["p_draw"],
                "hw_t0": dv["hw_home"], "hw_t1": dv["hw_away"], "hw_draw": dv["hw_draw"],
            })
    if not soc_3w_ok and _prev.get("eu_soccer_3way"):
        eu_soccer_3way = list(_prev["eu_soccer_3way"])

    # 4. T8C Extended EU Soccer 2-Way (`KXLIGUE1SPREAD`/`TOTAL`, `KXUELSPREAD`/`TOTAL`)
    eu_soccer_ext: List[Dict[str, Any]] = []
    _eu_sp_re = re.compile(r"^(.+?)\s+wins\s+by\s+(?:over|more than)\s+(\d+(?:\.\d+)?)\b", re.IGNORECASE)
    raw_ext: List[Dict[str, Any]] = []
    ext_sp_teams: Dict[Tuple[str, str], List[str]] = {}
    ext_ok = False
    for s_e, lg_e, kind_e in (
        ("KXLIGUE1SPREAD", "LIGUE1", "SPREAD"),
        ("KXLIGUE1TOTAL", "LIGUE1", "TOTAL"),
        ("KXUELSPREAD", "UEL", "SPREAD"),
        ("KXUELTOTAL", "UEL", "TOTAL"),
    ):
        rows_e = _get_series(s_e, 120)
        if rows_e is None:
            continue
        ext_ok = True
        for m in rows_e:
            ev_tk = str(m.get("event_ticker") or "").strip()
            fl = sf(m.get("floor_strike"), -1.0)
            yb, ya = sf(m.get("yes_bid_dollars"), -1.0), sf(m.get("yes_ask_dollars"), -1.0)
            if not ev_tk or fl < 0.5 or abs((fl * 2.0) - round(fl * 2.0)) > 0.02 or abs(fl - round(fl)) < 0.25:
                continue
            sfx = ev_tk.split("-", 1)[1] if "-" in ev_tk else ev_tk
            sk = (lg_e, sfx)
            raw_ttl = str(m.get("title") or "").strip()
            sub_ttl = str(m.get("yes_sub_title") or raw_ttl).strip()
            gd = parse_kalshi_event_ticker_date_ymd(ev_tk)
            if kind_e == "SPREAD":
                mo = _eu_sp_re.match(sub_ttl) or _eu_sp_re.match(raw_ttl)
                if not mo or abs(sf(mo.group(2), -1.0) - fl) > 0.02:
                    continue
                fav = mo.group(1).strip()
                tms = ext_sp_teams.setdefault(sk, [])
                if fav and all(normalize_team_label(fav) != normalize_team_label(x) for x in tms):
                    tms.append(fav)
                if not (0.04 <= yb < ya <= 0.96) or (ya - yb) > 0.055:
                    continue
                raw_ext.append({
                    "series": s_e, "league": lg_e, "kind": "SPREAD", "event_ticker": ev_tk,
                    "ticker": str(m.get("ticker") or ""), "game_date_ymd": gd,
                    "fav_team": fav, "pm_line": round(-float(fl), 2),
                    "yes_bid": round(yb, 4), "yes_ask": round(ya, 4), "_sk": sk,
                })
            else:
                if ("over" not in sub_ttl.lower() and "over" not in raw_ttl.lower()) or not (0.04 <= yb < ya <= 0.96) or (ya - yb) > 0.055:
                    continue
                raw_ext.append({
                    "series": s_e, "league": lg_e, "kind": "TOTAL", "event_ticker": ev_tk,
                    "ticker": str(m.get("ticker") or ""), "game_date_ymd": gd,
                    "ou_line": round(float(fl), 2),
                    "yes_bid": round(yb, 4), "yes_ask": round(ya, 4), "_sk": sk,
                })
    if ext_ok:
        for r in raw_ext:
            sk = r.pop("_sk")
            tms = sfx_teams_idx.get(sk) or ext_sp_teams.get(sk) or []
            if len(tms) == 2:
                r["team0"], r["team1"] = tms[0], tms[1]
                eu_soccer_ext.append(r)
            elif r.get("kind") == "SPREAD":
                r["team0"], r["team1"] = "", ""
                eu_soccer_ext.append(r)
    elif _prev.get("eu_soccer_ext"):
        eu_soccer_ext = list(_prev["eu_soccer_ext"])

    return {
        "esports_cod": esports_cod[:120],
        "esports_maps": esports_maps[:160],
        "esports_spreads": esports_spreads[:120],
        "tennis_ml": tennis_ml[:180],
        "tennis_sets": tennis_sets[:120],
        "eu_soccer_ext": eu_soccer_ext[:180],
        "eu_soccer_3way": eu_soccer_3way[:180],
    }


_OKX_OPT_ID_RE = re.compile(r"^(BTC|ETH)-USD-(\d{2})(\d{2})(\d{2})-(\d+(?:\.\d+)?)-(C|P)$")
_BYBIT_OPT_SYM_RE = re.compile(r"^(BTC|ETH|SOL)-(\d{1,2})([A-Z]{3})(\d{2})-(\d+(?:\.\d+)?)-(C|P)(?:-USDT)?$")
_OPT_MONTH_MAP: Dict[str, int] = {
    "JAN": 1, "FEB": 2, "MAR": 3, "APR": 4, "MAY": 5, "JUN": 6,
    "JUL": 7, "AUG": 8, "SEP": 9, "OCT": 10, "NOV": 11, "DEC": 12,
}


def fetch_multi_venue_crypto_options_snapshot(
    now_ts: float,
    *,
    prev_snap: Optional[Mapping[str, Dict[str, Dict[str, Any]]]] = None,
) -> Dict[str, Dict[str, Dict[str, Any]]]:
    """
    PCL-095 (`T9K`): Unauthenticated read-only OKX (`BTC-USD`, `ETH-USD`) and Bybit (`BTC`, `ETH`, `SOL`)
    public options chains formatted identically to `fetch_deribit_iv_snapshot()` (`{"spot", "options": [(tte_d, strike, iv_dec)], "ts"}`)
    so `lookup_deribit_iv_and_skew()` + `_bl_digital_above_from_smile()` reuse zero-dup exact math.
    Filters strictly to two-sided quotes (`bid > 0`, `ask > bid`, `rel_spread <= 0.60`).
    """
    _prev = prev_snap if isinstance(prev_snap, Mapping) else {}
    okx_out: Dict[str, Dict[str, Any]] = {}
    for ccy in ("BTC", "ETH"):
        try:
            doc = _http_json(
                f"https://www.okx.com/api/v5/public/opt-summary?instFamily={ccy}-USD",
                timeout=9.0,
            )
            rows = doc.get("data") if isinstance(doc, Mapping) else None
            if not isinstance(rows, list):
                continue
            opts: List[Tuple[float, float, float]] = []
            nearest_tte = 1e18
            spot = 0.0
            for r in rows:
                if not isinstance(r, Mapping):
                    continue
                iid = str(r.get("instId") or "")
                m = _OKX_OPT_ID_RE.match(iid)
                if not m:
                    continue
                yr2, mon, day, k_s = int(m.group(2)), int(m.group(3)), int(m.group(4)), sf(m.group(5), 0.0)
                if k_s <= 0.0 or not (1 <= mon <= 12 and 1 <= day <= 31):
                    continue
                try:
                    exp_ts = datetime(2000 + yr2, mon, day, 8, 0, 0, tzinfo=timezone.utc).timestamp()
                except ValueError:
                    continue
                tte_d = (exp_ts - now_ts) / 86400.0
                fpx = sf(r.get("fwdPx"), 0.0)
                if fpx > 0.0 and tte_d > 0.0 and tte_d < nearest_tte:
                    nearest_tte = tte_d
                    spot = fpx
                if not (0.25 <= tte_d <= 35.0):
                    continue
                bv = sf(r.get("bidVol"), 0.0)
                av = sf(r.get("askVol"), 0.0)
                mv = sf(r.get("markVol"), 0.0)
                if bv <= 0.0 or av <= bv or not (0.05 <= mv <= 3.50):
                    continue
                if (av - bv) / max(0.01, mv) > 0.60:
                    continue
                opts.append((round(tte_d, 4), k_s, round(mv, 5)))
            del doc, rows
            if spot > 0.0 and len(opts) >= 6:
                okx_out[ccy] = {"spot": spot, "spot_source": "okx_fwd", "options": opts, "ts": now_ts}
        except BarbellStopRequested:
            raise
        except Exception:
            continue
    if not okx_out and isinstance(_prev.get("OKX"), Mapping):
        okx_out = dict(_prev["OKX"])

    bybit_out: Dict[str, Dict[str, Any]] = {}
    for ccy in ("BTC", "ETH", "SOL"):
        try:
            doc = _http_json(
                f"https://api.bybit.com/v5/market/tickers?category=option&baseCoin={ccy}",
                timeout=9.0,
            )
            res = doc.get("result") if isinstance(doc, Mapping) else None
            rows = res.get("list") if isinstance(res, Mapping) else None
            if not isinstance(rows, list):
                continue
            opts_b: List[Tuple[float, float, float]] = []
            nearest_tte_b = 1e18
            spot_b = 0.0
            for r in rows:
                if not isinstance(r, Mapping):
                    continue
                sym = str(r.get("symbol") or "")
                m = _BYBIT_OPT_SYM_RE.match(sym)
                if not m:
                    continue
                day, mon_s, yr2, k_s = int(m.group(2)), m.group(3), int(m.group(4)), sf(m.group(5), 0.0)
                mon = _OPT_MONTH_MAP.get(mon_s, 0)
                if k_s <= 0.0 or not mon:
                    continue
                try:
                    exp_ts = datetime(2000 + yr2, mon, day, 8, 0, 0, tzinfo=timezone.utc).timestamp()
                except ValueError:
                    continue
                tte_d = (exp_ts - now_ts) / 86400.0
                ipx = sf(r.get("indexPrice"), 0.0) or sf(r.get("underlyingPrice"), 0.0)
                if ipx > 0.0 and tte_d > 0.0 and tte_d < nearest_tte_b:
                    nearest_tte_b = tte_d
                    spot_b = ipx
                if not (0.25 <= tte_d <= 35.0):
                    continue
                bp = sf(r.get("bid1Price"), 0.0)
                ap = sf(r.get("ask1Price"), 0.0)
                miv = sf(r.get("markIv"), 0.0)
                if bp <= 0.0 or ap <= bp or not (0.05 <= miv <= 3.50):
                    continue
                mid_p = 0.5 * (bp + ap)
                if (ap - bp) / max(1e-9, mid_p) > 0.60:
                    continue
                opts_b.append((round(tte_d, 4), k_s, round(miv, 5)))
            del doc, res, rows
            if spot_b > 0.0 and len(opts_b) >= 6:
                bybit_out[ccy] = {"spot": spot_b, "spot_source": "bybit_index", "options": opts_b, "ts": now_ts}
        except BarbellStopRequested:
            raise
        except Exception:
            continue
    if not bybit_out and isinstance(_prev.get("BYBIT"), Mapping):
        bybit_out = dict(_prev["BYBIT"])
    gc.collect(0)
    return {"OKX": okx_out, "BYBIT": bybit_out}


def fetch_yahoo_macro_vol_indices(
    now_ts: float,
    *,
    prev_snap: Optional[Mapping[str, float]] = None,
) -> Dict[str, float]:
    """
    PCL-095 (`T9J`): Unauthenticated Yahoo `v8` implied-volatility & skew indices (`180s` TTL):
    `^VIX`, `^VXN`, `^GVZ`, `^OVX`, `^SKEW`, `^MOVE` (all HTTP `200` verified from Finland).
    """
    out: Dict[str, float] = dict(prev_snap) if isinstance(prev_snap, Mapping) else {}
    for key, sym in (
        ("VIX", "^VIX"),
        ("VXN", "^VXN"),
        ("GVZ", "^GVZ"),
        ("OVX", "^OVX"),
        ("SKEW", "^SKEW"),
        ("MOVE", "^MOVE"),
    ):
        try:
            enc = urllib.parse.quote(sym, safe="")
            doc = _http_json(
                f"https://query1.finance.yahoo.com/v8/finance/chart/{enc}?range=5d&interval=1d",
                timeout=7.0,
            )
            chart = doc.get("chart") if isinstance(doc, Mapping) else None
            res_l = chart.get("result") if isinstance(chart, Mapping) else None
            if not isinstance(res_l, list) or not res_l:
                continue
            r0 = res_l[0] if isinstance(res_l[0], Mapping) else {}
            meta = r0.get("meta") if isinstance(r0.get("meta"), Mapping) else {}
            px = sf(meta.get("regularMarketPrice"), 0.0)
            if px <= 0.0:
                ind = r0.get("indicators") if isinstance(r0.get("indicators"), Mapping) else {}
                ql = ind.get("quote") if isinstance(ind.get("quote"), list) else []
                closes = ql[0].get("close") if (ql and isinstance(ql[0], Mapping)) else []
                for cv in reversed(closes or []):
                    cf = sf(cv, 0.0)
                    if cf > 0.0:
                        px = cf
                        break
            if key == "SKEW":
                if 70.0 <= px <= 220.0:
                    out[key] = round(px, 3)
            elif 3.0 <= px <= 250.0:
                out[key] = round(px, 3)
        except BarbellStopRequested:
            raise
        except Exception:
            continue
    return out


def fetch_kalshi_wave8_movies_tech_ndx_snapshot(
    now_ts: float,
    *,
    prev_snap: Optional[Mapping[str, List[Dict[str, Any]]]] = None,
    sleep_sec: float = 0.12,
) -> Dict[str, List[Dict[str, Any]]]:
    """
    PCL-095 (`T9E`): Selective unwired Kalshi public oracle fetcher (`240s` TTL, polite spacing,
    fail-soft HTTP `429` cache retention). Covers ONLY active liquid series:
      - `KXRT`: Rotten Tomatoes Tomatometer movie scores (`rt_score`)
      - `KXNASDAQ100`: Nasdaq-100 4pm ET close digitals (`ndx_close`)
      - `KXTSLA`: Tesla quarterly deliveries (`tsla_deliv`, filtered `TTE <= 45d` in evaluator)
    Intentionally excludes dead FX series (`$1k`/24h).
    """
    _prev = prev_snap if isinstance(prev_snap, Mapping) else {}
    rate_limited = False

    def _get(series: str, limit: int = 120) -> Optional[List[Mapping[str, Any]]]:
        nonlocal rate_limited
        if rate_limited:
            return None
        if sleep_sec > 0.0:
            time.sleep(float(sleep_sec))
        try:
            doc = _http_json(
                f"https://api.elections.kalshi.com/trade-api/v2/markets?series_ticker={series}&status=open&limit={int(limit)}",
                timeout=7.0,
            )
            return [m for m in (doc.get("markets") or []) if isinstance(m, Mapping)] if isinstance(doc, Mapping) else []
        except urllib.error.HTTPError as he:
            if int(getattr(he, "code", 0) or 0) == 429:
                rate_limited = True
            return None
        except BarbellStopRequested:
            raise
        except Exception:
            return None

    def _parse_rows(series: str, rows: Optional[List[Mapping[str, Any]]], prev_key: str) -> List[Dict[str, Any]]:
        if rows is None:
            return list(_prev.get(prev_key) or ())
        parsed: List[Dict[str, Any]] = []
        for m in rows:
            yb = sf(m.get("yes_bid_dollars"), -1.0)
            ya = sf(m.get("yes_ask_dollars"), -1.0)
            if not (0.04 <= yb < ya <= 0.96) or (ya - yb) > 0.065:
                continue
            fl = sf(m.get("floor_strike"), -1.0)
            cp = sf(m.get("cap_strike"), -1.0)
            sub_t = str(m.get("yes_sub_title") or "").strip()
            ttl = str(m.get("title") or "").strip()
            ev_tk = str(m.get("event_ticker") or "").strip()
            tk = str(m.get("ticker") or "").strip()
            if not tk or not ttl:
                continue
            # Only clean single-threshold above/below rows (exclude range buckets where both floor & cap set)
            comb_l = f"{ttl} {sub_t}".lower()
            if fl > 0.0 and cp > fl:
                continue
            if fl > 0.0:
                strike_v = fl
                direction = "BELOW" if any(w in sub_t.lower() for w in ("below", "under", "less than")) else "ABOVE"
            elif cp > 0.0:
                strike_v = cp
                direction = "BELOW"
            else:
                continue
            ct = str(m.get("close_time") or "")
            gd = parse_kalshi_event_ticker_date_ymd(ev_tk) or (ct[:10] if len(ct) >= 10 else "")
            if series == "KXRT" and any(w in comb_l for w in ("audience", "popcornmeter", "top critics")):
                continue
            parsed.append({
                "series": series,
                "ticker": tk,
                "event_ticker": ev_tk,
                "title": ttl[:140],
                "sub_title": sub_t[:80],
                "strike": round(float(strike_v), 4),
                "direction": direction,
                "yes_bid": round(yb, 4),
                "yes_ask": round(ya, 4),
                "close_time": ct,
                "date_ymd": gd,
            })
        return parsed[:160]

    return {
        "rt_score": _parse_rows("KXRT", _get("KXRT", 140), "rt_score"),
        "ndx_close": _parse_rows("KXNASDAQ100", _get("KXNASDAQ100", 140), "ndx_close"),
        "tsla_deliv": _parse_rows("KXTSLA", _get("KXTSLA", 100), "tsla_deliv"),
    }


def fetch_box_office_mojo_actuals(
    now_ts: float,
    *,
    prev_snap: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """
    PCL-095 (`R0_36`): Fetches Box Office Mojo `/weekend/chart/` (`3600s` TTL) and parses ONLY
    finalized official actuals (`require_actuals=True`; studio estimates return `rows: []`).
    """
    try:
        html_txt = _http_text("https://www.boxofficemojo.com/weekend/chart/", timeout=9.0)
        if not html_txt:
            return dict(prev_snap) if isinstance(prev_snap, Mapping) else {"is_actual": False, "rows": []}
        parsed = parse_box_office_mojo_weekend_html(html_txt, require_actuals=True)
        parsed["fetched_ts"] = round(float(now_ts), 3)
        return parsed
    except BarbellStopRequested:
        raise
    except Exception:
        return dict(prev_snap) if isinstance(prev_snap, Mapping) else {"is_actual": False, "rows": []}


_STEAM_KNOWN_APPIDS: Dict[str, int] = {
    "counter strike 2": 730,
    "dota 2": 570,
    "pubg": 578080,
    "apex legends": 1172470,
    "grand theft auto v": 271590,
    "path of exile 2": 2694490,
    "marvel rivals": 2767030,
    "monster hunter wilds": 2246340,
    "elden ring": 1245620,
    "baldur s gate 3": 1086940,
    "hollow knight silksong": 1030300,
    "arc raiders": 1808500,
    "deadlock": 1422450,
}


def fetch_steam_concurrent_snapshot(
    markets: Sequence[Mapping[str, Any]],
) -> Dict[str, int]:
    """
    PCL-095 (`R0_36`): Lazy unauthenticated Steam `GetNumberOfCurrentPlayers` fetcher.
    Issues ZERO HTTP calls unless an active Polymarket question asks about Steam concurrent players.
    """
    needed: Dict[str, int] = {}
    for m in markets or ():
        ql = str(m.get("question") or "").lower()
        if "steam" not in ql or "player" not in ql or ("concurrent" not in ql and "peak" not in ql):
            continue
        qn = re.sub(r"[^a-z0-9\s]+", " ", ql)
        qn = f" {' '.join(qn.split())} "
        for gname, aid in _STEAM_KNOWN_APPIDS.items():
            if f" {gname} " in qn:
                needed[gname] = aid
    if not needed:
        return {}
    out: Dict[str, int] = {}
    for gname, aid in list(needed.items())[:8]:
        try:
            doc = _http_json(
                f"https://api.steampowered.com/ISteamUserStats/GetNumberOfCurrentPlayers/v1/?appid={int(aid)}",
                timeout=6.0,
            )
            resp = doc.get("response") if isinstance(doc, Mapping) else None
            cnt = int(sf(resp.get("player_count"), 0.0)) if isinstance(resp, Mapping) else 0
            if cnt > 0:
                out[gname] = cnt
        except BarbellStopRequested:
            raise
        except Exception:
            continue
    return out


def fetch_gamma_movies_and_box_office_events(now_ts: float, *, max_events: int = 12) -> List[Dict[str, Any]]:
    """
    PCL-095 (`T9E` `KXRT` & `R0_36` Box Office Mojo): Light cached (`600s` TTL) Gamma event slice
    for `movies` and `box-office` (`_slim_gamma_event` keeps `_official_source_tag = 'box_office_mojo'`).
    """
    out: List[Dict[str, Any]] = []
    seen: Set[str] = set()
    for slug, lim in (("box-office", 15), ("movies", 20)):
        if len(out) >= max(2, int(max_events)):
            break
        try:
            res = _http_json(
                f"https://gamma-api.polymarket.com/events?active=true&closed=false&tag_slug={slug}&limit={lim}&order=volume24hr&ascending=false",
                timeout=8.0,
            )
            if not isinstance(res, list):
                continue
            for ev in res:
                if not isinstance(ev, Mapping):
                    continue
                eid = str(ev.get("id") or "")
                if not eid or eid in seen:
                    continue
                tl = str(ev.get("title") or "").lower()
                mkts = ev.get("markets") or []
                if not mkts:
                    continue
                if any(k in tl for k in ("rotten tomatoes", "tomatometer", "box office", "opening weekend", "gross")):
                    seen.add(eid)
                    out.append(_slim_gamma_event(ev))
                    if len(out) >= max_events:
                        break
        except BarbellStopRequested:
            raise
        except Exception:
            continue
    return out


def fetch_t7d_survival_and_fdv_events(now_ts: float, *, max_events: int = 18) -> List[Dict[str, Any]]:
    """
    PCL-074 (`T7D`): Fetches multi-rung survival (`continues through`), question-date cumulative (`by <date>?`),
    and spot-free `FDV`/`market cap` strike ladders across `geopolitics`, `politics`, `ai`, `tech`, `crypto`.
    """
    out: List[Dict[str, Any]] = []
    seen: Set[str] = set()
    for slug, lim in (("geopolitics", 30), ("ai", 25), ("tech", 25), ("politics", 25), ("crypto", 35)):
        if len(out) >= max(4, int(max_events)):
            break
        try:
            res = _http_json(
                f"https://gamma-api.polymarket.com/events?active=true&closed=false&tag_slug={slug}&limit={lim}&order=volume24hr&ascending=false",
                timeout=9.0,
            )
        except Exception:
            continue
        for ev in res if isinstance(res, list) else []:
            if not isinstance(ev, Mapping) or len(out) >= max(4, int(max_events)):
                continue
            eid = str(ev.get("id") or "")
            title = str(ev.get("title") or "")
            tl = title.lower()
            if not eid or eid in seen or bool(ev.get("negRisk")):
                continue
            is_surv = is_decreasing_survival_question("", title)
            is_fdv = any(w in tl for w in ("fdv", "fully diluted", "market cap"))
            is_by = (" by" in tl) and not any(w in tl for w in ("hit", "reach", "dip", "bitcoin", "ethereum", "solana"))
            if not (is_surv or is_fdv or is_by):
                continue
            kept: List[Dict[str, Any]] = []
            for m in (ev.get("markets") or []):
                if not isinstance(m, Mapping) or m.get("closed") or m.get("acceptingOrders") is False:
                    continue
                q_m = str(m.get("question") or "")
                if is_fdv and parse_fdv_mcap_strike_question(q_m, title) is None:
                    continue
                kept.append(_slim_gamma_market(m))
                if len(kept) >= 16:
                    break
            if len(kept) >= 3:
                seen.add(eid)
                out.append({
                    "id": eid,
                    "title": title[:140],
                    "endDate": ev.get("endDate"),
                    "negRisk": False,
                    "_surface_hint": "FDV_STRIKE_PROBIT" if is_fdv else ("SURVIVAL_DECREASING" if is_surv else "CUMULATIVE_QDATE"),
                    "_category": slug,
                    "markets": kept,
                })
    return out


_UPDOWN_BINANCE_MAP: Dict[str, str] = {
    "BTC": "BTCUSDT",
    "ETH": "ETHUSDT",
    "SOL": "SOLUSDT",
    "XRP": "XRPUSDT",
}


_T7E_LT_RE = re.compile(r"(?:less than|below|under|<)\s*\$\s*([0-9][0-9,]*(?:\.[0-9]+)?)", re.IGNORECASE)
_T7E_UT_RE = re.compile(r"(?:above|over|more than|greater than|>)\s*\$\s*([0-9][0-9,]*(?:\.[0-9]+)?)", re.IGNORECASE)
_T7E_BW_RE = re.compile(r"\$\s*([0-9][0-9,]*(?:\.[0-9]+)?)\s*(?:and|to|-|–|—)\s*\$\s*([0-9][0-9,]*(?:\.[0-9]+)?)", re.IGNORECASE)
_T7E_OTHER_TOK_RE = re.compile(r"\b(?:other|placeholder|unnamed)\b", re.IGNORECASE)


def is_verified_closed_crypto_price_partition(raw_markets: Sequence[Mapping[str, Any]]) -> bool:
    """
    PCL-107 (`T7E`): Returns True strictly when ALL unfiltered markets in a Polymarket
    `"<Asset> price on <Date>?"` NegRisk event form a complete, contiguous real-line partition
    `(-inf, K_1] U [K_1, K_2] U ... U [K_{n-1}, +inf)` with `5 <= N <= 18`, zero closed/disabled
    legs, and ZERO `"Other"` / placeholder slots (even when Gamma flags `negRiskAugmented=True`).
    """
    if not isinstance(raw_markets, Sequence) or not (5 <= len(raw_markets) <= 18):
        return False
    lower_tails: List[float] = []
    upper_tails: List[float] = []
    interiors: List[Tuple[float, float]] = []
    for m in raw_markets:
        if not isinstance(m, Mapping):
            return False
        if bool(m.get("closed")) or m.get("acceptingOrders") is False:
            return False
        if bool(m.get("negRiskOther")) or bool(m.get("isPlaceholder")):
            return False
        q = str(m.get("question") or "")
        git = str(m.get("groupItemTitle") or "")
        if _T7E_OTHER_TOK_RE.search(q) or _T7E_OTHER_TOK_RE.search(git):
            return False
        mbw = _T7E_BW_RE.search(q)
        mlt = _T7E_LT_RE.search(q)
        mut = _T7E_UT_RE.search(q)
        if mbw:
            lo_v = sf(mbw.group(1).replace(",", ""), 0.0)
            hi_v = sf(mbw.group(2).replace(",", ""), 0.0)
            if not (0.0 < lo_v < hi_v):
                return False
            interiors.append((lo_v, hi_v))
        elif mlt and not mut:
            hi_v = sf(mlt.group(1).replace(",", ""), 0.0)
            if hi_v <= 0.0:
                return False
            lower_tails.append(hi_v)
        elif mut and not mlt:
            lo_v = sf(mut.group(1).replace(",", ""), 0.0)
            if lo_v <= 0.0:
                return False
            upper_tails.append(lo_v)
        else:
            return False
    if len(lower_tails) != 1 or len(upper_tails) != 1 or len(interiors) != (len(raw_markets) - 2):
        return False
    interiors.sort(key=lambda x: (x[0], x[1]))
    prev_hi = lower_tails[0]
    for lo_v, hi_v in interiors:
        tol = max(1e-6, 1e-4 * max(prev_hi, lo_v))
        if abs(lo_v - prev_hi) > tol:
            return False
        prev_hi = hi_v
    up_lo = upper_tails[0]
    tol_u = max(1e-6, 1e-4 * max(prev_hi, up_lo))
    return abs(up_lo - prev_hi) <= tol_u


def fetch_missing_live_pinned_markets(
    missing_mids: Sequence[str],
    *,
    cache: Dict[str, Tuple[float, Optional[Dict[str, Any]]]],
    now_ts: float,
    ttl_sec: float = 120.0,
    max_fetch: int = 10,
) -> List[Dict[str, Any]]:
    """
    PCL-107: Bounded Gamma `/markets?id=<mid>` fallback strictly for active live-harvester
    held/quoted market IDs that dropped out of top-N `volume24hr` tag queries (e.g. `T9J` `7591011`).
    Makes ZERO HTTP calls when `missing_mids` is empty or cached within `ttl_sec`.
    """
    out: List[Dict[str, Any]] = []
    if not missing_mids:
        return out
    now_f = float(now_ts)
    ttl_f = max(10.0, float(ttl_sec))
    fetched = 0
    seen: Set[str] = set()
    for raw_mid in missing_mids:
        mid = str(raw_mid or "").strip()
        if not mid or mid in seen or not mid.isdigit():
            continue
        seen.add(mid)
        hit = cache.get(mid)
        if hit is not None and (now_f - float(hit[0])) < ttl_f:
            if hit[1] is not None:
                out.append(dict(hit[1]))
            continue
        if fetched >= max(1, int(max_fetch)):
            continue
        fetched += 1
        slim: Optional[Dict[str, Any]] = None
        try:
            doc = _http_json(
                f"https://gamma-api.polymarket.com/markets?id={urllib.parse.quote(mid)}",
                timeout=6.0,
            )
            m_obj = doc[0] if (isinstance(doc, list) and doc and isinstance(doc[0], Mapping)) else (doc if isinstance(doc, Mapping) else None)
            if isinstance(m_obj, Mapping) and str(m_obj.get("id") or "") == mid:
                if not bool(m_obj.get("closed")) and m_obj.get("acceptingOrders") is not False:
                    slim = _slim_gamma_market(m_obj)
                    evs_m = m_obj.get("events")
                    if isinstance(evs_m, list) and evs_m and isinstance(evs_m[0], Mapping) and evs_m[0].get("id"):
                        slim["_event_id"] = str(evs_m[0]["id"])
        except Exception:
            continue
        while len(cache) >= 64:
            oldest_k = min(cache.items(), key=lambda kv: float(kv[1][0]))[0]
            cache.pop(oldest_k, None)
        cache[mid] = (now_f, slim)
        if slim is not None:
            out.append(dict(slim))
    return out


def fetch_t7e_updown_and_crypto_partitions(
    now_ts: float,
    open_bar_cache: Dict[Tuple[str, int], Tuple[float, float]],
) -> Dict[str, List[Dict[str, Any]]]:
    """
    PCL-074 (`T7E`): Fetches in-window `1h` / `4h` / `24h` Crypto `"Up or Down"` contracts (hydrating &
    memoizing the immutable historical `1m` Binance opening bar `[low, high]`) plus closed `negRisk`
    daily/weekly `"<Asset> price on <Date>?"` partitions (`BTC`, `ETH`, `SOL`, `XRP`).
    """
    updown_mkts: List[Dict[str, Any]] = []
    part_events: List[Dict[str, Any]] = []
    seen_ud: Set[str] = set()
    seen_pe: Set[str] = set()

    for slug, lim, off in (("up-or-down", 35, 0), ("crypto", 50, 0), ("crypto", 50, 50)):
        if slug == "crypto" and off > 0 and len(part_events) >= 6:
            continue
        try:
            res = _http_json(
                f"https://gamma-api.polymarket.com/events?active=true&closed=false&tag_slug={slug}&limit={lim}&offset={off}&order=volume24hr&ascending=false",
                timeout=9.0,
            )
        except Exception:
            continue
        for ev in res if isinstance(res, list) else []:
            if not isinstance(ev, Mapping):
                continue
            eid = str(ev.get("id") or "")
            title = str(ev.get("title") or "")
            tl = title.lower()
            if not eid:
                continue

            # 1. In-window 1h / 4h / 24h Crypto Up or Down (`dur >= 3500s`, blocking 5m/15m!)
            if "up or down" in tl and len(updown_mkts) < 12:
                asset_ud = parse_crypto_updown_asset(title)
                if asset_ud in _UPDOWN_BINANCE_MAP:
                    for m in (ev.get("markets") or [])[:2]:
                        if not isinstance(m, Mapping) or m.get("closed") or m.get("acceptingOrders") is False:
                            continue
                        mid = str(m.get("id") or "")
                        if not mid or mid in seen_ud:
                            continue
                        ft_l = str(m.get("feeType") or "").strip().lower()
                        if ft_l in ("crypto_btc_5m_15m_fees", "crypto_15_min"):
                            continue
                        w_start = parse_iso_ts(ev.get("startTime") or m.get("eventStartTime") or m.get("gameStartTime"))
                        w_end = parse_iso_ts(m.get("endDate") or ev.get("endDate"))
                        dur_s = w_end - w_start
                        if w_start <= 0.0 or dur_s < 3500.0 or dur_s > 90000.0:
                            continue
                        if (float(now_ts) - w_start) < 120.0 or (w_end - float(now_ts)) < 900.0:
                            continue
                        ck = (asset_ud, int(w_start // 60) * 60)
                        if ck not in open_bar_cache:
                            try:
                                bsym = _UPDOWN_BINANCE_MAP[asset_ud]
                                start_ms = ck[1] * 1000
                                kdoc = _http_json(
                                    f"https://api.binance.com/api/v3/klines?symbol={bsym}&interval=1m&startTime={start_ms}&limit=1",
                                    timeout=5.0,
                                )
                                if isinstance(kdoc, list) and kdoc and isinstance(kdoc[0], list) and len(kdoc[0]) >= 5:
                                    b_hi = sf(kdoc[0][2], 0.0)
                                    b_lo = sf(kdoc[0][3], 0.0)
                                    if 0.0 < b_lo <= b_hi:
                                        if len(open_bar_cache) >= 64:
                                            open_bar_cache.pop(next(iter(open_bar_cache)), None)
                                        open_bar_cache[ck] = (round(b_lo, 6), round(b_hi, 6))
                            except Exception:
                                pass
                        bar_lh = open_bar_cache.get(ck)
                        if bar_lh is None:
                            continue
                        seen_ud.add(mid)
                        sm_u = _slim_gamma_market(m)
                        sm_u["_event_id"] = eid
                        sm_u["_asset"] = asset_ud
                        sm_u["_window_start_ts"] = w_start
                        sm_u["_window_end_ts"] = w_end
                        sm_u["_open_bar_low"] = bar_lh[0]
                        sm_u["_open_bar_high"] = bar_lh[1]
                        updown_mkts.append(sm_u)
                continue

            # 2. Closed NegRisk Crypto Price Range Partitions (`"Bitcoin price on December 7?"`)
            # PCL-107: Polymarket flags `"<Asset> price on <Date>?"` events `negRiskAugmented=True`
            # even with 11 strict contiguous real-line brackets and zero `"Other"` placeholders.
            # Admit augmented events strictly when `is_verified_closed_crypto_price_partition` passes,
            # while preserving raw `negRiskAugmented` so downstream `R0_13` all-YES stays fail-closed.
            if (
                eid not in seen_pe
                and len(part_events) < 8
                and bool(ev.get("negRisk"))
                and " price on " in tl
            ):
                is_aug_ev = bool(ev.get("negRiskAugmented"))
                raw_ev_mkts = ev.get("markets") or []
                verified_closed_part = is_verified_closed_crypto_price_partition(raw_ev_mkts)
                if is_aug_ev and not verified_closed_part:
                    continue
                p_asset = ""
                for acode, toks in (
                    ("BTC", ("bitcoin", "btc")),
                    ("ETH", ("ethereum", "eth")),
                    ("SOL", ("solana", "sol")),
                    ("XRP", ("xrp", "ripple")),
                ):
                    if any(tk in tl for tk in toks):
                        p_asset = acode
                        break
                if not p_asset:
                    continue
                end_ts_p = parse_iso_ts(ev.get("endDate"))
                tte_h_p = (end_ts_p - float(now_ts)) / 3600.0 if end_ts_p > 0.0 else 0.0
                if not (2.0 <= tte_h_p <= 168.0):
                    continue
                p_mkts = [
                    _slim_gamma_market(m)
                    for m in raw_ev_mkts
                    if isinstance(m, Mapping) and not m.get("closed") and m.get("acceptingOrders") is not False
                ]
                if 5 <= len(p_mkts) <= 18:
                    seen_pe.add(eid)
                    part_events.append({
                        "id": eid,
                        "title": title[:140],
                        "asset": p_asset,
                        "endDate": ev.get("endDate"),
                        "negRisk": True,
                        "negRiskAugmented": is_aug_ev,
                        "_verified_closed_brackets": bool(verified_closed_part),
                        "markets": p_mkts,
                    })

    return {"updown_markets": updown_mkts, "crypto_partitions": part_events}


def fetch_yahoo_equity_commodity_vol_snapshot() -> Dict[str, Dict[str, Any]]:
    """
    Fetches live spot + 1-month daily OHLC Parkinson/CC realized volatility for Equities/ETFs/Commodities
    plus `^VIX` floor from public Yahoo Finance chart API (`$0/mo`, read-only).
    """
    now_ts = time.time()
    out: Dict[str, Dict[str, Any]] = {}
    vix_dec = 0.0
    try:
        vdoc = _http_json("https://query1.finance.yahoo.com/v8/finance/chart/%5EVIX?interval=1d&range=5d", timeout=6.0)
        vres = ((vdoc.get("chart") or {}).get("result") or [None])[0]
        if isinstance(vres, Mapping):
            vpx = sf((vres.get("meta") or {}).get("regularMarketPrice"))
            if 5.0 <= vpx <= 150.0:
                vix_dec = vpx / 100.0
    except Exception:
        vix_dec = 0.0

    for ticker, (ysym, min_floor, ann_days, _) in EQUITY_COMMODITY_TICKERS.items():
        try:
            qsym = urllib.parse.quote(ysym, safe="")
            doc = _http_json(
                f"https://query1.finance.yahoo.com/v8/finance/chart/{qsym}?interval=1d&range=1mo",
                timeout=6.0,
            )
            res = ((doc.get("chart") or {}).get("result") or [None])[0]
            if not isinstance(res, Mapping):
                continue
            meta = res.get("meta") or {}
            spot = sf(meta.get("regularMarketPrice"))
            q0 = ((res.get("indicators") or {}).get("quote") or [{}])[0]
            highs = q0.get("high") or []
            lows = q0.get("low") or []
            closes = q0.get("close") or []
            bars: List[Tuple[float, float, float]] = []
            for h, l, c in zip(highs, lows, closes):
                if h is not None and l is not None and c is not None:
                    bars.append((sf(h), sf(l), sf(c)))
            if spot <= 0.0 and bars:
                spot = bars[-1][2]
            rv = compute_parkinson_and_cc_vol(bars, annualization_days=ann_days)
            if spot > 0.0 and rv is not None:
                vol_eff = max(rv, min_floor)
                if ticker == "SPY" and vix_dec > 0.0:
                    vol_eff = max(vol_eff, vix_dec)
                elif ticker == "QQQ" and vix_dec > 0.0:
                    vol_eff = max(vol_eff, vix_dec * 1.15)
                out[ticker] = {
                    "spot": round(spot, 4),
                    "vol_annual": round(vol_eff, 4),
                    "rv_raw": rv,
                    "vix": round(vix_dec, 4),
                    "ts": now_ts,
                }
        except Exception:
            continue
    return out


def fetch_binance_altcoin_vol_snapshot() -> Dict[str, Dict[str, Any]]:
    """
    Fetches live spot + 15-day daily OHLC Parkinson/CC realized volatility for Polymarket altcoins
    (`SOL`, `XRP`, `BNB`, `DOGE`, `SUI`, `AVAX`, `LINK`, `ADA`) from public Binance klines (`$0/mo`).
    """
    now_ts = time.time()
    out: Dict[str, Dict[str, Any]] = {}
    for asset, (bsym, _, min_floor, _) in ALTCOIN_VOL_SPECS.items():
        try:
            rows = _http_json(
                f"https://api.binance.com/api/v3/klines?symbol={bsym}&interval=1d&limit=15",
                timeout=6.0,
            )
            if not isinstance(rows, list) or len(rows) < 6:
                continue
            bars: List[Tuple[float, float, float]] = []
            for r in rows:
                if isinstance(r, list) and len(r) >= 5:
                    bars.append((sf(r[2]), sf(r[3]), sf(r[4])))
            if not bars:
                continue
            spot = bars[-1][2]
            rv = compute_parkinson_and_cc_vol(bars, annualization_days=365.0)
            if spot > 0.0 and rv is not None:
                out[asset] = {
                    "spot": round(spot, 6),
                    "rv_annual": round(max(rv, min_floor), 4),
                    "ts": now_ts,
                }
        except Exception:
            continue
    return out


def fetch_sampling_reward_pools() -> Dict[str, float]:
    """Returns `{condition_id: daily_reward_pool_usd}` from public CLOB sampling endpoint."""
    pools: Dict[str, float] = {}
    try:
        doc = _http_json("https://clob.polymarket.com/sampling-simplified-markets?next_cursor=", timeout=8.0)
        for item in (doc.get("data") or []):
            if not isinstance(item, Mapping):
                continue
            cid = str(item.get("condition_id") or "")
            rates = ((item.get("rewards") or {}).get("rates") or [])
            tot = sum(sf(r.get("rewards_daily_rate")) for r in rates if isinstance(r, Mapping))
            if cid and tot > 0.0:
                pools[cid] = tot
    except Exception:
        pass
    return pools


# ---------------------------------------------------------------------------
# Coverage-expansion feeds (2026-11-30): sports moneylines, disputed markets,
# crypto-strike and US-weather candidate selection. All read-only, bounded, slimmed.
# ---------------------------------------------------------------------------

# (league_hint, gamma tag_id, pages of 50). `/markets?sports_market_types=moneyline` returns ONLY
# full-game moneylines (~6-8 KB/market) instead of 500-market sports events (~400 KB/event).
GAMMA_SPORTS_MONEYLINE_TAGS: Tuple[Tuple[str, int, int], ...] = (
    ("NBA", 745, 1),
    ("NHL", 899, 1),
    ("NFL", 450, 1),
    ("NCAAB", 102114, 2),
    ("CFB", 100351, 1),
    ("SOCCER", 100350, 3),
)

# Two-way US sports + Soccer 2-way spreads/totals eligible for T2B/T5B exact-line half-point matching.
GAMMA_SPORTS_SPREAD_TOTAL_TAGS: Tuple[Tuple[str, int, int], ...] = (
    ("NBA", 745, 1),
    ("NHL", 899, 1),
    ("NFL", 450, 1),
    ("NCAAB", 102114, 1),
    ("CFB", 100351, 1),
    ("SOCCER", 100350, 1),
)


def fetch_gamma_sports_player_prop_markets(
    now_ts: float,
    *,
    kalshi_props: Sequence[Mapping[str, Any]] = (),
    max_markets: int = 80,
) -> List[Dict[str, Any]]:
    """
    PCL-069 Tier-2 Feed 5: Fetches pregame NBA/NFL player prop markets (`points`, `passing_yards`,
    `receiving_yards`) from Gamma, pre-filtering against active Kalshi prop keys `(league, player_norm, stat_type, ou_line)`
    when supplied so ONLY Kalshi-matched prop markets consume CLOB hydration tokens!
    """
    wanted_keys: Optional[Set[Tuple[str, str, str, float]]] = None
    if kalshi_props:
        wanted_keys = {
            (
                str(kp.get("league") or "").upper(),
                str(kp.get("player_norm") or ""),
                str(kp.get("stat_type") or "").upper(),
                round(sf(kp.get("ou_line"), 0.0), 2),
            )
            for kp in kalshi_props
            if kp.get("player_norm") and sf(kp.get("ou_line"), 0.0) >= 0.5
        }
        if not wanted_keys:
            return []

    cap_mkts = max(1, int(max_markets))
    per_smt_rows: List[List[Tuple[int, Dict[str, Any]]]] = []
    seen: Set[str] = set()
    for league, tag_id, smt, st_code in (
        ("NBA", 745, "points", "PTS"),
        ("NBA", 745, "rebounds", "REB"),
        ("NBA", 745, "assists", "AST"),
        ("NBA", 745, "threes", "3PT"),
        ("NFL", 450, "passing_yards", "PASS_YDS"),
        ("NFL", 450, "receiving_yards", "REC_YDS"),
    ):
        if wanted_keys is not None and not any(k[0] == league and k[2] == st_code for k in wanted_keys):
            continue
        url = (
            "https://gamma-api.polymarket.com/markets?active=true&closed=false"
            f"&sports_market_types={smt}&tag_id={int(tag_id)}&limit=100&order=volume24hr&ascending=false"
        )
        try:
            res = _http_json(url, timeout=9.0)
        except Exception:
            continue
        if not isinstance(res, list):
            continue
        # PCL-094 + PCL-096 (`R0_35` Multi-Rung Prop Ladder Retention + Imminent Kickoff Priority, `0` extra HTTP calls):
        # Parse all valid pregame prop rows in `res` once, sort by imminent kickoff tier (`<=18h -> 18-36h -> >36h`)
        # before selecting `R0_35` multi-threshold ladders, and interleave tier-first across stat types so multi-day-out
        # weekend NFL props never crowd out tonight/tomorrow `<= 36h` NBA/NFL props!
        staged_rows: List[Tuple[int, int, str, str, str, str, str, float, Mapping[str, Any]]] = []
        ladder_lines: Dict[Tuple[str, str, str, str, str], Set[float]] = {}
        for m in res:
            if not isinstance(m, Mapping) or m.get("closed") or m.get("acceptingOrders") is False:
                continue
            mid = str(m.get("id") or "")
            if not mid or mid in seen or mid in FROZEN_KMIA_MARKET_IDS:
                continue
            gs_ts = parse_game_start_ts(m.get("gameStartTime"))
            if gs_ts <= 0.0 or (gs_ts - float(now_ts)) < 180.0 or (gs_ts - float(now_ts)) > 168.0 * 3600.0:
                continue
            parsed = parse_pm_player_prop_question(str(m.get("question") or ""), str(m.get("sportsMarketType") or smt))
            if parsed is None:
                continue
            p_norm, st_type, ou_ln = parsed
            outs_p = [str(x).strip().lower() for x in _parse_json_list_field(m.get("outcomes"))]
            out_style = "OU" if outs_p == ["over", "under"] else "YN"
            evs = m.get("events") or []
            ev0 = evs[0] if evs and isinstance(evs[0], Mapping) else {}
            ev_id = str(ev0.get("id") or mid)
            ln_r = round(ou_ln, 2)
            t_tier = _kickoff_horizon_tier(gs_ts, float(now_ts))
            staged_rows.append((t_tier, len(staged_rows), mid, ev_id, p_norm, st_type, out_style, ln_r, m))
            if ev0.get("id"):
                ladder_lines.setdefault((league, ev_id, p_norm, st_type, out_style), set()).add(ln_r)
        staged_rows.sort(key=lambda r_p: (r_p[0], r_p[1]))
        max_r0_only_per_smt = max(16, cap_mkts // 5)
        r0_only_added = 0
        smt_kept: List[Tuple[int, Dict[str, Any]]] = []
        for t_tier, _ord_p, mid, ev_id, p_norm, st_type, out_style, ln_r, m in staged_rows:
            if mid in seen:
                continue
            is_kalshi_match = wanted_keys is None or (league, p_norm, st_type, ln_r) in wanted_keys
            is_r0_ladder = len(ladder_lines.get((league, ev_id, p_norm, st_type, out_style), ())) >= 2
            if not is_kalshi_match:
                if not is_r0_ladder or r0_only_added >= max_r0_only_per_smt:
                    continue
                r0_only_added += 1
            seen.add(mid)
            sm = _slim_gamma_market(m)
            sm["_event_id"] = ev_id
            sm["_league_hint"] = league
            smt_kept.append((t_tier, sm))
        if smt_kept:
            per_smt_rows.append(smt_kept)
        del res

    out: List[Dict[str, Any]] = []
    for tier_k in (0, 1, 2, 3, 4):
        if len(out) >= cap_mkts:
            break
        tier_buckets: List[List[Dict[str, Any]]] = []
        for rows_s in per_smt_rows:
            b_tier = [sm for t_row, sm in rows_s if t_row == tier_k]
            if b_tier:
                tier_buckets.append(b_tier)
        r_idx = 0
        while len(out) < cap_mkts and tier_buckets:
            progressed = False
            for b_s in tier_buckets:
                if r_idx < len(b_s):
                    out.append(b_s[r_idx])
                    progressed = True
                    if len(out) >= cap_mkts:
                        break
            if not progressed:
                break
            r_idx += 1
    return out


def parse_game_start_ts(val: Any) -> float:
    s = str(val or "").strip()
    if not s:
        return 0.0
    if re.search(r"[+-]\d{2}$", s):
        s = s + ":00"
    return parse_iso_ts(s.replace(" ", "T", 1))


def fetch_gamma_sports_moneyline_events(
    now_ts: float,
    *,
    tags: Sequence[Tuple[str, int, int]] = GAMMA_SPORTS_MONEYLINE_TAGS,
    spread_total_tags: Sequence[Tuple[str, int, int]] = GAMMA_SPORTS_SPREAD_TOTAL_TAGS,
    include_spreads_totals: bool = True,
    max_markets: int = 700,
    lookback_h: float = 12.0,
    lookahead_h: float = 168.0,
) -> List[Dict[str, Any]]:
    """
    Builds slim per-game synthetic events (`{"id","title","markets":[...]}`) for T2B/S1 matching
    from Gamma `/markets?sports_market_types=moneyline` plus full-game half-point `spreads` and
    `totals` for two-way US sports (NBA/NHL/NFL/NCAAB/CFB).
    """
    by_ev: Dict[str, Dict[str, Any]] = {}
    n_total = 0

    def _ingest_type(tag_rows: Sequence[Tuple[str, int, int]], smt_req: str, per_ev_cap: int) -> None:
        nonlocal n_total
        for league_hint, tag_id, pages in tag_rows:
            for pg in range(max(1, int(pages))):
                if n_total >= max_markets:
                    break
                url = (
                    "https://gamma-api.polymarket.com/markets?active=true&closed=false"
                    f"&sports_market_types={smt_req}&tag_id={int(tag_id)}&limit=50&offset={pg * 50}"
                    "&order=volume24hr&ascending=false"
                )
                try:
                    res = _http_json(url, timeout=10.0)
                except Exception:
                    break
                if not isinstance(res, list) or not res:
                    break
                for m in res:
                    if not isinstance(m, Mapping) or m.get("closed") or m.get("acceptingOrders") is False:
                        continue
                    if str(m.get("sportsMarketType") or "").strip().lower() != smt_req:
                        continue
                    if smt_req in ("spreads", "totals"):
                        q_chk = str(m.get("question") or "")
                        if _T2B_NON_FULLGAME_RE.search(q_chk):
                            continue
                        ln_v = _parse_espn_line_float(m.get("line"))
                        if ln_v is not None and not _is_half_point_line(ln_v):
                            continue
                    gst = parse_game_start_ts(m.get("gameStartTime"))
                    if gst > 0.0 and not (now_ts - lookback_h * 3600.0 <= gst <= now_ts + lookahead_h * 3600.0):
                        continue
                    evs = m.get("events") or []
                    ev0 = evs[0] if evs and isinstance(evs[0], Mapping) else {}
                    eid = str(ev0.get("id") or "")
                    if not eid:
                        continue
                    slot = by_ev.setdefault(eid, {
                        "id": eid,
                        "title": str(ev0.get("title") or m.get("question") or "")[:140],
                        "endDate": ev0.get("endDate"),
                        "negRisk": bool(ev0.get("negRisk", m.get("negRisk", False))),
                        "negRiskAugmented": bool(ev0.get("negRiskAugmented", False)),
                        "league_hint": league_hint,
                        "markets": [],
                    })
                    same_type_cnt = sum(
                        1 for x in slot["markets"]
                        if str(x.get("sportsMarketType") or "").strip().lower() == smt_req
                    )
                    if (
                        len(slot["markets"]) < 16
                        and same_type_cnt < per_ev_cap
                        and not any(str(x.get("id")) == str(m.get("id")) for x in slot["markets"])
                    ):
                        slot["markets"].append(_slim_gamma_market(m))
                        n_total += 1
                del res

    _ingest_type(tags, "moneyline", 4)
    if include_spreads_totals and spread_total_tags:
        _ingest_type(spread_total_tags, "spreads", 6)
        _ingest_type(spread_total_tags, "totals", 6)
    # PCL-069: Supplement NCAAW women's college basketball moneylines via tag_slug=ncaaw (`KXNCAAWBGAME` + ESPN NCAAW)
    try:
        ncaaw_res = _http_json(
            "https://gamma-api.polymarket.com/events?active=true&closed=false&tag_slug=ncaaw&limit=25&order=volume24hr&ascending=false",
            timeout=8.0,
        )
        if isinstance(ncaaw_res, list):
            for ev_w in ncaaw_res:
                if not isinstance(ev_w, Mapping):
                    continue
                eid_w = str(ev_w.get("id") or "")
                if not eid_w or eid_w in by_ev:
                    continue
                w_mkts: List[Dict[str, Any]] = []
                for m_w in (ev_w.get("markets") or []):
                    if not isinstance(m_w, Mapping) or m_w.get("closed") or m_w.get("acceptingOrders") is False:
                        continue
                    if str(m_w.get("sportsMarketType") or "").strip().lower() != "moneyline":
                        continue
                    gs_w = parse_game_start_ts(m_w.get("gameStartTime"))
                    if gs_w > 0.0 and not (now_ts - lookback_h * 3600.0 <= gs_w <= now_ts + lookahead_h * 3600.0):
                        continue
                    w_mkts.append(_slim_gamma_market(m_w))
                    if len(w_mkts) >= 2:
                        break
                if w_mkts:
                    by_ev[eid_w] = {
                        "id": eid_w,
                        "title": str(ev_w.get("title") or "")[:140],
                        "endDate": ev_w.get("endDate"),
                        "negRisk": bool(ev_w.get("negRisk", False)),
                        "negRiskAugmented": bool(ev_w.get("negRiskAugmented", False)),
                        "league_hint": "NCAAW",
                        "markets": w_mkts,
                    }
        del ncaaw_res
    except Exception:
        pass
    return list(by_ev.values())


def fetch_gamma_disputed_markets(max_pages: int = 2) -> List[Dict[str, Any]]:
    """
    All currently-disputed markets via Gamma `uma_resolution_status=disputed` (54 live on
    2026-11-30) instead of scraping the 45 most-recently-updated markets (which found ~1).
    """
    out: List[Dict[str, Any]] = []
    seen: Set[str] = set()
    for pg in range(max(1, int(max_pages))):
        try:
            res = _http_json(
                f"https://gamma-api.polymarket.com/markets?uma_resolution_status=disputed&closed=false&limit=50&offset={pg * 50}",
                timeout=10.0,
            )
        except Exception:
            break
        if not isinstance(res, list) or not res:
            break
        for m in res:
            if not isinstance(m, Mapping):
                continue
            mid = str(m.get("id") or "")
            if not mid or mid in seen or mid in FROZEN_KMIA_MARKET_IDS:
                continue
            if str(m.get("umaResolutionStatus") or "").lower() != "disputed":
                continue
            seen.add(mid)
            out.append(_slim_gamma_market(m))
        del res
    out.sort(key=lambda x: -sf(x.get("volumeNum", x.get("volume"))))
    return out


def _outcome0_price(m: Mapping[str, Any]) -> Optional[float]:
    prices = _parse_json_list_field(m.get("outcomePrices"))
    outs = [str(x).strip().lower() for x in _parse_json_list_field(m.get("outcomes"))]
    if len(prices) < 2:
        return None
    yes_idx = 1 if (len(outs) >= 2 and outs[0] == "no" and outs[1] == "yes") else 0
    p = sf(prices[yes_idx], -1.0)
    return p if 0.0 <= p <= 1.0 else None


def select_crypto_iv_candidate_markets(
    events: Sequence[Mapping[str, Any]],
    now_ts: float,
    *,
    max_markets: int = 70,
    yes_px_band: Tuple[float, float] = (0.015, 0.16),
) -> List[Dict[str, Any]]:
    """
    From RAW crypto events (before the 24-market slim cap truncates far-OTM strikes), keep only
    BTC/ETH strike/bucket markets in the T2C IV window (`0.5d <= TTE <= 14d`) whose Gamma YES price
    implies a NO ask plausibly inside the `>= 0.88` band. Books are still re-checked live.
    """
    cands: List[Tuple[float, Dict[str, Any]]] = []
    seen: Set[str] = set()
    for ev in events:
        eid = str(ev.get("id") or "")
        for m in (ev.get("markets") or []):
            if not isinstance(m, Mapping) or m.get("closed"):
                continue
            mid = str(m.get("id") or "")
            if not mid or mid in seen or mid in FROZEN_KMIA_MARKET_IDS:
                continue
            q = str(m.get("question") or "")
            if parse_crypto_range_question(q) is None and parse_crypto_strike_question(q) is None:
                continue
            tte_d = (parse_iso_ts(m.get("endDate")) - now_ts) / 86400.0
            if not (0.5 <= tte_d <= 14.0):
                continue
            p_yes = _outcome0_price(m)
            if p_yes is not None and not (yes_px_band[0] <= p_yes <= yes_px_band[1]):
                continue
            seen.add(mid)
            sm = _slim_gamma_market(m)
            sm["_event_id"] = eid
            cands.append((-sf(m.get("volumeNum", m.get("volume"))), sm))
    cands.sort(key=lambda kv: kv[0])
    return [c for _, c in cands[: max(0, int(max_markets))]]


def select_us_weather_candidate_markets(
    events: Sequence[Mapping[str, Any]],
    *,
    max_markets: int = 40,
    yes_px_band: Tuple[float, float] = (0.03, 0.24),
) -> List[Dict[str, Any]]:
    """
    Keeps only HIGHEST-temperature bracket markets at configured HRRR US stations whose Gamma YES
    price implies a NO ask plausibly inside T3A's `0.78-0.95` band (international cities and
    `Lowest temperature` events are excluded; HRRR is CONUS-only and models daily MAX).
    """
    out: List[Dict[str, Any]] = []
    for ev in events:
        etitle = str(ev.get("title") or "").lower()
        if "lowest" in etitle or "temperature" not in etitle:
            continue
        if not any(any(al in etitle for al in aliases) for (_, _, aliases) in HRRR_US_STATIONS.values()):
            continue
        for m in (ev.get("markets") or []):
            if not isinstance(m, Mapping) or m.get("closed"):
                continue
            mid = str(m.get("id") or "")
            if not mid or mid in FROZEN_KMIA_MARKET_IDS:
                continue
            p_yes = _outcome0_price(m)
            if p_yes is not None and not (yes_px_band[0] <= p_yes <= yes_px_band[1]):
                continue
            sm = _slim_gamma_market(m)
            sm["_event_id"] = str(ev.get("id") or "")
            out.append(sm)
            if len(out) >= max_markets:
                return out
    return out


def select_global_weather_candidate_markets(
    events: Sequence[Mapping[str, Any]],
    *,
    max_markets: int = 80,
    yes_px_band: Tuple[float, float] = (0.03, 0.24),
) -> List[Dict[str, Any]]:
    """
    Selects HIGHEST-temperature narrow-bracket candidates across all verified `GLOBAL_WEATHER_STATIONS`
    (US + 20 international resolution airports, `KMIA` permanently excluded per D-001) whose Gamma
    YES price implies a NO ask plausibly inside `0.78-0.96`. Spreads round-robin across cities.
    """
    by_city: Dict[str, List[Dict[str, Any]]] = {}
    seen: Set[str] = set()
    for ev in events:
        etitle = str(ev.get("title") or "").lower()
        if "lowest" in etitle or "temperature" not in etitle or "miami" in etitle:
            continue
        matched_st = ""
        for st_code, (_, _, aliases) in GLOBAL_WEATHER_STATIONS.items():
            if st_code != "KMIA" and any(al in etitle for al in aliases):
                matched_st = st_code
                break
        if not matched_st:
            continue
        for m in (ev.get("markets") or []):
            if not isinstance(m, Mapping) or m.get("closed"):
                continue
            mid = str(m.get("id") or "")
            if not mid or mid in seen or mid in FROZEN_KMIA_MARKET_IDS:
                continue
            p_yes = _outcome0_price(m)
            if p_yes is not None and not (yes_px_band[0] <= p_yes <= yes_px_band[1]):
                continue
            seen.add(mid)
            sm = _slim_gamma_market(m)
            sm["_event_id"] = str(ev.get("id") or "")
            by_city.setdefault(matched_st, []).append(sm)

    # Round-robin across stations so no single city hogs the token budget
    out: List[Dict[str, Any]] = []
    city_lists = list(by_city.values())
    idx = 0
    while len(out) < max_markets and city_lists:
        progressed = False
        for lst in city_lists:
            if idx < len(lst):
                out.append(lst[idx])
                progressed = True
                if len(out) >= max_markets:
                    break
        if not progressed:
            break
        idx += 1
    return out


def select_equity_commodity_candidate_markets(
    events: Sequence[Mapping[str, Any]],
    now_ts: float,
    *,
    max_markets: int = 60,
    yes_px_band: Tuple[float, float] = (0.015, 0.16),
) -> List[Dict[str, Any]]:
    """Selects `0.5d–14d` Polymarket stock/ETF/commodity strike/barrier markets for `T2E_EQUITY_COMMODITY_IV_NO`."""
    cands: List[Tuple[float, Dict[str, Any]]] = []
    seen: Set[str] = set()
    for ev in events:
        eid = str(ev.get("id") or "")
        for m in (ev.get("markets") or []):
            if not isinstance(m, Mapping) or m.get("closed"):
                continue
            mid = str(m.get("id") or "")
            if not mid or mid in seen or mid in FROZEN_KMIA_MARKET_IDS:
                continue
            q = str(m.get("question") or "")
            if parse_equity_commodity_question(q) is None:
                continue
            tte_d = (parse_iso_ts(m.get("endDate")) - now_ts) / 86400.0
            if not (0.5 <= tte_d <= 14.0):
                continue
            p_yes = _outcome0_price(m)
            if p_yes is not None and not (yes_px_band[0] <= p_yes <= yes_px_band[1]):
                continue
            seen.add(mid)
            sm = _slim_gamma_market(m)
            sm["_event_id"] = eid
            cands.append((-sf(m.get("volumeNum", m.get("volume"))), sm))
    cands.sort(key=lambda kv: kv[0])
    return [c for _, c in cands[: max(0, int(max_markets))]]


def select_altcoin_iv_candidate_markets(
    events: Sequence[Mapping[str, Any]],
    now_ts: float,
    *,
    max_markets: int = 60,
    yes_px_band: Tuple[float, float] = (0.015, 0.16),
) -> List[Dict[str, Any]]:
    """Selects `0.5d–14d` Polymarket altcoin strike/barrier/range markets for `T2G_ALTCOIN_CONSERVATIVE_VOL_NO`."""
    cands: List[Tuple[float, Dict[str, Any]]] = []
    seen: Set[str] = set()
    for ev in events:
        eid = str(ev.get("id") or "")
        for m in (ev.get("markets") or []):
            if not isinstance(m, Mapping) or m.get("closed"):
                continue
            mid = str(m.get("id") or "")
            if not mid or mid in seen or mid in FROZEN_KMIA_MARKET_IDS:
                continue
            q = str(m.get("question") or "")
            if parse_altcoin_question(q) is None:
                continue
            tte_d = (parse_iso_ts(m.get("endDate")) - now_ts) / 86400.0
            if not (0.5 <= tte_d <= 14.0):
                continue
            p_yes = _outcome0_price(m)
            if p_yes is not None and not (yes_px_band[0] <= p_yes <= yes_px_band[1]):
                continue
            seen.add(mid)
            sm = _slim_gamma_market(m)
            sm["_event_id"] = eid
            cands.append((-sf(m.get("volumeNum", m.get("volume"))), sm))
    cands.sort(key=lambda kv: kv[0])
    return [c for _, c in cands[: max(0, int(max_markets))]]


def select_crypto_belly_and_ladder_markets(
    events: Sequence[Mapping[str, Any]],
    now_ts: float,
    *,
    max_markets: int = 90,
) -> List[Dict[str, Any]]:
    """
    PCL-050: Selects short-dated (`0.5d–14d`) expiry crypto `"above $K"` and `"between $K1 and $K2"`
    markets across `BTC/ETH/SOL/XRP` in the full `0.03–0.97` range so `T4A` (Range vs Above Parity),
    `T4B` (Probit Convexity), `T4C` (Midrange Deribit IV Belly), and `T4H` (Kalshi) see intact ladders.
    """
    cands: List[Tuple[float, Dict[str, Any]]] = []
    seen: Set[str] = set()
    for ev in events:
        eid = str(ev.get("id") or "")
        for m in (ev.get("markets") or []):
            if not isinstance(m, Mapping) or m.get("closed"):
                continue
            mid = str(m.get("id") or "")
            if not mid or mid in seen or mid in FROZEN_KMIA_MARKET_IDS:
                continue
            q = str(m.get("question") or "")
            pr = parse_crypto_range_question(q)
            ps = parse_crypto_strike_question(q) if pr is None else None
            pa = parse_altcoin_question(q) if (pr is None and ps is None) else None
            if pr is None:
                if ps is not None:
                    if not ps[3]:  # expiry digital only (no touch barriers)
                        continue
                elif pa is not None:
                    if not pa[4]:  # expiry digital/range only
                        continue
                else:
                    continue
            tte_d = (parse_iso_ts(m.get("endDate")) - now_ts) / 86400.0
            if not (0.5 <= tte_d <= 14.0):
                continue
            p_yes = _outcome0_price(m)
            if p_yes is not None and not (0.03 <= p_yes <= 0.97):
                continue
            seen.add(mid)
            sm = _slim_gamma_market(m)
            sm["_event_id"] = eid
            cands.append((-sf(m.get("volumeNum", m.get("volume"))), sm))
    cands.sort(key=lambda kv: kv[0])
    return [c for _, c in cands[: max(0, int(max_markets))]]


def select_crypto_midrange_barrier_markets(
    events: Sequence[Mapping[str, Any]],
    now_ts: float,
    *,
    max_markets: int = 60,
    yes_px_band: Tuple[float, float] = (0.15, 0.85),
) -> List[Dict[str, Any]]:
    """
    PCL-069 (`T5G`): Dedicated midrange (`0.15 <= mid <= 0.85`, `<= 14d` TTE) crypto touch-barrier
    selector across BTC/ETH + Deribit USDC linear assets (`SOL/XRP/HYPE/AVAX`), unblocking `T5G`
    from `select_crypto_iv_candidate_markets` (`p_yes <= 0.16`) and `select_crypto_belly_and_ladder_markets`
    (expiry digitals only)!
    """
    cands: List[Tuple[float, Dict[str, Any]]] = []
    seen: Set[str] = set()
    for ev in events:
        eid = str(ev.get("id") or "")
        for m in (ev.get("markets") or []):
            if not isinstance(m, Mapping) or m.get("closed"):
                continue
            mid = str(m.get("id") or "")
            if not mid or mid in seen or mid in FROZEN_KMIA_MARKET_IDS:
                continue
            q = str(m.get("question") or "")
            ps = parse_crypto_strike_question(q)
            if ps is not None:
                is_exp = ps[3]
            else:
                pa = parse_altcoin_question(q)
                if pa is None or pa[0] not in DERIBIT_USDC_LINEAR_ASSETS or pa[2] is not None:
                    continue
                is_exp = pa[4]
            if is_exp:
                continue
            tte_d = (parse_iso_ts(m.get("endDate")) - now_ts) / 86400.0
            if not (0.20 <= tte_d <= 14.0):
                continue
            p_yes = _outcome0_price(m)
            if p_yes is not None and not (yes_px_band[0] <= p_yes <= yes_px_band[1]):
                continue
            seen.add(mid)
            sm = _slim_gamma_market(m)
            sm["_event_id"] = eid
            cands.append((-sf(m.get("volumeNum", m.get("volume"))), sm))
    cands.sort(key=lambda kv: kv[0])
    return [c for _, c in cands[: max(0, int(max_markets))]]


def select_equity_ladder_markets(
    events: Sequence[Mapping[str, Any]],
    now_ts: float,
    *,
    max_markets: int = 45,
) -> List[Dict[str, Any]]:
    """PCL-050: Selects short-dated (`0.5d–14d`) equity/commodity expiry strike ladders for `T4B` & `T4H`."""
    cands: List[Tuple[float, Dict[str, Any]]] = []
    seen: Set[str] = set()
    for ev in events:
        eid = str(ev.get("id") or "")
        for m in (ev.get("markets") or []):
            if not isinstance(m, Mapping) or m.get("closed"):
                continue
            mid = str(m.get("id") or "")
            if not mid or mid in seen or mid in FROZEN_KMIA_MARKET_IDS:
                continue
            q = str(m.get("question") or "")
            pe = parse_equity_commodity_question(q)
            if pe is None or not pe[4] or pe[2] is not None:  # single-strike expiry only
                continue
            tte_d = (parse_iso_ts(m.get("endDate")) - now_ts) / 86400.0
            if not (0.5 <= tte_d <= 14.0):
                continue
            p_yes = _outcome0_price(m)
            if p_yes is not None and not (0.03 <= p_yes <= 0.97):
                continue
            seen.add(mid)
            sm = _slim_gamma_market(m)
            sm["_event_id"] = eid
            cands.append((-sf(m.get("volumeNum", m.get("volume"))), sm))
    cands.sort(key=lambda kv: kv[0])
    return [c for _, c in cands[: max(0, int(max_markets))]]


def select_metar_today_weather_markets(
    events: Sequence[Mapping[str, Any]],
    now_ts: float,
    *,
    max_markets: int = 65,
    station_tz_offsets: Optional[Mapping[str, int]] = None,
) -> List[Dict[str, Any]]:
    """
    PCL-050 / PCL-069: Selects today/near-term (`TTE <= 2.5d`) global highest-temperature markets
    (INCLUDING lower/upper open-ended tails & `0.008 <= p_yes <= 0.992` so both `NO <= 0.992` and
    already-hit upper-tail `YES <= 0.992` locks survive!) for `T3E_LIVE_METAR_WEATHER_LOCK` and
    `T5B` exact-airport Kalshi weather (`KMIA` hard-excluded).
    Sorts local-TODAY markets FIRST across all cities before any yesterday/tomorrow/day+2 markets!
    """
    tz_map = station_tz_offsets if isinstance(station_tz_offsets, Mapping) else _STATIC_STATION_TZ_OFFSETS
    by_tier_city: Dict[int, Dict[str, List[Dict[str, Any]]]] = {0: {}, 1: {}, 2: {}}
    seen: Set[str] = set()
    for ev in events:
        etitle = str(ev.get("title") or "").lower()
        if "lowest" in etitle or "temperature" not in etitle or "miami" in etitle:
            continue
        matched_st = ""
        for st_code, (_, _, aliases) in GLOBAL_WEATHER_STATIONS.items():
            if st_code not in ("KMIA", "HKO") and any(al in etitle for al in aliases):
                matched_st = st_code
                break
        if not matched_st:
            continue
        tz_off = int(tz_map.get(matched_st, 0))
        loc_today = datetime.fromtimestamp(float(now_ts) + tz_off, tz=timezone.utc).strftime("%Y-%m-%d")
        for m in (ev.get("markets") or []):
            if not isinstance(m, Mapping) or m.get("closed"):
                continue
            mid = str(m.get("id") or "")
            if not mid or mid in seen or mid in FROZEN_KMIA_MARKET_IDS:
                continue
            end_ts = parse_iso_ts(m.get("endDate"))
            if end_ts > 0.0 and ((end_ts - now_ts) < -4.0 * 3600.0 or (end_ts - now_ts) > 2.5 * 86400.0):
                continue
            p_yes = _outcome0_price(m)
            if p_yes is not None and not (0.008 <= p_yes <= 0.992):
                continue
            seen.add(mid)
            q_str = str(m.get("question") or ev.get("title") or "")
            m_ymd = extract_question_date_ymd(q_str, str(m.get("endDate") or ""), ref_ts=now_ts)
            if m_ymd == loc_today:
                tier = 0
            elif m_ymd and m_ymd < loc_today:
                tier = 1
            else:
                tier = 2
            sm = _slim_gamma_market(m)
            sm["_event_id"] = str(ev.get("id") or "")
            by_tier_city[tier].setdefault(matched_st, []).append(sm)

    out: List[Dict[str, Any]] = []
    for tier in (0, 1, 2):
        if len(out) >= max_markets:
            break
        city_lists = list(by_tier_city[tier].values())
        idx = 0
        while len(out) < max_markets and city_lists:
            progressed = False
            for lst in city_lists:
                if idx < len(lst):
                    out.append(lst[idx])
                    progressed = True
                    if len(out) >= max_markets:
                        break
            if not progressed:
                break
            idx += 1
    return out


_FLB_EXCL_WORDS = (
    "temperature", "highest temp", "lowest temp", "vs.", " vs ", "nba", "nhl", "nfl",
    "premier league", "la liga", "bundesliga", "serie a", "champions league", "dota 2",
    "counter-strike", "league of legends", "valorant", "bo3", "bitcoin", "ethereum",
    "solana", "xrp",
)


def select_flb_negrisk_events(
    events: Sequence[Mapping[str, Any]],
    now_ts: float,
    *,
    max_events: int = 10,
) -> List[Dict[str, Any]]:
    """
    PCL-050: Selects closed multi-outcome NegRisk slates (`4 <= N <= 25`, `negRiskAugmented==False`,
    non-sports/non-weather/non-crypto, `0.5d <= TTE <= 21d`) for `T4D_FAVORITE_LONGSHOT_BIAS_NO`,
    retaining all outcomes so `sum(YES_mid)` overround is exact.
    """
    out: List[Dict[str, Any]] = []
    seen: Set[str] = set()
    for ev in events:
        if ev.get("negRisk") is not True or bool(ev.get("negRiskAugmented")):
            continue
        eid = str(ev.get("id") or "")
        title = str(ev.get("title") or "")
        tl = title.lower()
        if not eid or eid in seen or any(w in tl for w in _FLB_EXCL_WORDS):
            continue
        raw_mkts = [m for m in (ev.get("markets") or []) if isinstance(m, Mapping) and not m.get("closed")]
        if not (4 <= len(raw_mkts) <= 25):
            continue
        if any(str(m.get("id") or "") in FROZEN_KMIA_MARKET_IDS for m in raw_mkts):
            continue
        tte_ds = [(parse_iso_ts(m.get("endDate")) - now_ts) / 86400.0 for m in raw_mkts]
        if not any(0.5 <= td <= 30.0 for td in tte_ds):
            continue
        seen.add(eid)
        out.append({
            "id": eid,
            "title": title[:140],
            "startDate": ev.get("startDate"),
            "endDate": ev.get("endDate"),
            "negRisk": True,
            "negRiskAugmented": False,
            "negRiskMarketID": str(ev.get("negRiskMarketID") or ""),
            "_unfiltered_market_count": sum(1 for m in (ev.get("markets") or []) if isinstance(m, Mapping)),
            "markets": [_slim_gamma_market(m) for m in raw_mkts],
        })
        if len(out) >= max_events:
            break
    return out


_T4I_EXTRA_EXCL_WORDS = ("elon musk", "tweet", "tweets", "between ")


def select_closing_drift_markets(
    events: Sequence[Mapping[str, Any]],
    now_ts: float,
    *,
    max_markets: int = 40,
) -> List[Dict[str, Any]]:
    """
    PCL-050 / PCL-051: Selects standalone binary (`negRisk == False`) non-sports/weather/crypto/tweet
    markets expiring in `1h–72h` with dominant side `0.82–0.965` and `volume >= $3,000` for `T4I`.
    """
    cands: List[Tuple[float, Dict[str, Any]]] = []
    seen: Set[str] = set()
    for ev in events:
        if bool(ev.get("negRisk")):
            continue
        eid = str(ev.get("id") or "")
        tl = str(ev.get("title") or "").lower()
        if any(w in tl for w in _FLB_EXCL_WORDS) or any(w in tl for w in _T4I_EXTRA_EXCL_WORDS):
            continue
        for m in (ev.get("markets") or []):
            if not isinstance(m, Mapping) or m.get("closed"):
                continue
            if bool(m.get("negRisk")):
                continue
            mid = str(m.get("id") or "")
            if not mid or mid in seen or mid in FROZEN_KMIA_MARKET_IDS:
                continue
            ql = str(m.get("question") or "").lower()
            if any(w in ql for w in _FLB_EXCL_WORDS) or any(w in ql for w in _T4I_EXTRA_EXCL_WORDS):
                continue
            if str(m.get("sportsMarketType") or "").strip():
                continue
            if str(m.get("umaResolutionStatus") or "").strip().lower() == "disputed":
                continue
            tte_h = (parse_iso_ts(m.get("endDate")) - now_ts) / 3600.0
            if not (1.0 <= tte_h <= 72.0):
                continue
            vol = sf(m.get("volumeNum", m.get("volume")))
            if vol < 3000.0:
                continue
            p_yes = _outcome0_price(m)
            if p_yes is not None:
                dom = max(p_yes, 1.0 - p_yes)
                if not (0.82 <= dom <= 0.965):
                    continue
            seen.add(mid)
            sm = _slim_gamma_market(m)
            sm["_event_id"] = eid
            cands.append((-vol, sm))
    cands.sort(key=lambda kv: kv[0])
    return [c for _, c in cands[: max(0, int(max_markets))]]


def select_zero_fee_deadline_ladder_events(
    events: Sequence[Mapping[str, Any]],
    now_ts: float,
    *,
    max_events: int = 20,
    max_rungs: int = 12,
) -> List[Dict[str, Any]]:
    """
    Cumulative `"... by ...?"` deadline ladders with `>= 3` live `0%`-fee rungs on `>= 3` distinct
    end dates (politics / geopolitics; crypto/economy/Fed ladders all carry fees as of 2026-11-30).
    Only the zero-fee rungs are kept so the T2C ladder RV sees exactly the markets it can price.
    """
    out: List[Dict[str, Any]] = []
    seen: Set[str] = set()
    for ev in events:
        eid = str(ev.get("id") or "")
        title = str(ev.get("title") or "")
        if not eid or eid in seen or not re.search(r"\bby\b", title.lower()):
            continue
        rungs: List[Dict[str, Any]] = []
        for m in (ev.get("markets") or []):
            if not isinstance(m, Mapping) or m.get("closed") or m.get("feesEnabled") is not False:
                continue
            if str(m.get("id") or "") in FROZEN_KMIA_MARKET_IDS:
                continue
            if (parse_iso_ts(m.get("endDate")) - now_ts) / 86400.0 <= 0.5:
                continue
            rungs.append(_slim_gamma_market(m))
        ends = {str(r.get("endDate") or "")[:10] for r in rungs}
        if len(rungs) >= 3 and len(ends) >= 3:
            rungs.sort(key=lambda r: parse_iso_ts(r.get("endDate")))
            seen.add(eid)
            out.append({
                "id": eid,
                "title": title[:140],
                "endDate": ev.get("endDate"),
                "negRisk": bool(ev.get("negRisk")),
                "negRiskAugmented": bool(ev.get("negRiskAugmented")),
                "markets": rungs[:max_rungs],
            })
            if len(out) >= max_events:
                break
    return out


def fetch_zero_fee_deadline_ladder_events(now_ts: float) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    seen: Set[str] = set()
    for slug in ("geopolitics", "politics"):
        try:
            res = _http_json(
                f"https://gamma-api.polymarket.com/events?active=true&closed=false&tag_slug={slug}&limit=50&order=volume24hr&ascending=false",
                timeout=12.0,
            )
        except Exception:
            continue
        if isinstance(res, list):
            for ev in select_zero_fee_deadline_ladder_events([e for e in res if isinstance(e, Mapping)], now_ts):
                if ev["id"] not in seen:
                    seen.add(ev["id"])
                    out.append(ev)
        del res
    return out[:24]


# ---------------------------------------------------------------------------
# Crypto Strike & Question Parsers
# ---------------------------------------------------------------------------

def resolve_sports_outcome0_sharp_prob(
    *,
    outcomes: Sequence[Any],
    question: str,
    home_short: str,
    home_name: str,
    away_short: str,
    away_name: str,
    p_home: float,
    p_away: Optional[float] = None,
    home_aliases: Optional[Sequence[str]] = None,
    away_aliases: Optional[Sequence[str]] = None,
    three_way: bool = False,
) -> Optional[Tuple[float, str]]:
    """
    Safely resolves the sharp probability corresponding to `clobTokenIds[0]` (`outcomes[0]`):
      - Two-team markets (e.g. `["Raiders", "Browns"]`): strictly requires 1-to-1 match of
        `outcomes[0]` and `outcomes[1]` against home vs away so polarity can NEVER invert.
        Rejected outright for 3-way (draw-possible) sports, where a two-team label is ambiguous.
      - Binary `["Yes", "No"]` markets: `Will <team> win ...?` is matched by exact alias; draw
        questions are rejected. For 3-way sports the away-win probability is the de-vigged
        `p_away` (NEVER `1 - p_home`, which would silently absorb the draw).
    Returns `(p_outcome0, team_label)` or `None` if ambiguous.
    """
    outs = [str(x).strip().lower() for x in outcomes if str(x).strip()]
    if len(outs) != 2:
        return None
    h_low, h_full = home_short.strip().lower(), home_name.strip().lower()
    a_low, a_full = away_short.strip().lower(), away_name.strip().lower()
    if len(h_low) < 3 or len(a_low) < 3:
        return None
    if three_way and p_away is None:
        return None
    p_away_eff = float(p_away) if p_away is not None else 1.0 - p_home
    h_al = list(home_aliases or [home_short, home_name])
    a_al = list(away_aliases or [away_short, away_name])

    if set(outs) == {"yes", "no"}:
        ql = question.lower()
        if "draw" in ql or " tie" in ql:
            return None
        m_win = re.match(r"^\s*will\s+(.+?)\s+win\b", question, flags=re.IGNORECASE)
        if m_win:
            lab = m_win.group(1)
            is_h = team_label_matches(lab, h_al, allow_word_contains=three_way)
            is_a = team_label_matches(lab, a_al, allow_word_contains=three_way)
            if is_h != is_a:
                return (p_home, home_short) if is_h else (p_away_eff, away_short)
            if three_way:
                return None
        elif three_way:
            return None
        has_h = h_low in ql
        has_a = a_low in ql
        if has_h == has_a:
            return None  # Reject "Team A vs. Team B" Yes/No ambiguity
        return (p_home, home_short) if has_h else (p_away_eff, away_short)

    if three_way:
        return None
    o0, o1 = outs[0], outs[1]
    o0_h = (h_low in o0) or (len(o0) >= 3 and o0 in h_full)
    o0_a = (a_low in o0) or (len(o0) >= 3 and o0 in a_full)
    o1_h = (h_low in o1) or (len(o1) >= 3 and o1 in h_full)
    o1_a = (a_low in o1) or (len(o1) >= 3 and o1 in a_full)
    if not ((o0_h and o1_a and not (o0_a or o1_h)) or (o0_a and o1_h and not (o0_h or o1_a))):
        # Exact alias fallback (e.g. NCAAB `Connecticut Huskies` vs ESPN `UConn Huskies`)
        o0_h = team_label_matches(outcomes[0], h_al)
        o0_a = team_label_matches(outcomes[0], a_al)
        o1_h = team_label_matches(outcomes[1], h_al)
        o1_a = team_label_matches(outcomes[1], a_al)
    if o0_h and o1_a and not (o0_a or o1_h):
        return p_home, home_short
    if o0_a and o1_h and not (o0_h or o1_a):
        return p_away_eff, away_short
    return None


def _extract_month_day_tokens(text: str) -> List[Tuple[str, int]]:
    matches = re.findall(
        r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})\b",
        str(text or "").lower(),
    )
    return [(m, int(d)) for m, d in matches]


def _xtracker_subject_key(text: str, handle: str = "") -> str:
    """Canonical subject key preventing cross-handle collisions (e.g. Elon X vs Trump Truth Social)."""
    h_l = str(handle or "").strip().lower()
    t_l = str(text or "").strip().lower()
    if "trump" in h_l or "trump" in t_l or "truth social" in t_l:
        return "realdonaldtrump"
    if "elon" in h_l or "elon musk" in t_l:
        return "elonmusk"
    return h_l


def match_xtracker_window(
    event_title: str,
    event_end_ts: float,
    xtracker_windows: Sequence[Mapping[str, Any]],
) -> Optional[Mapping[str, Any]]:
    """
    Matches a Polymarket XTracker count event (Elon Musk tweets, Donald Trump Truth Social posts, etc.)
    strictly to the exact XTracker window by subject (`elonmusk` vs `realdonaldtrump`),
    date-range tokens (`(month, day)` list equality) AND end-timestamp proximity (`<= 24h`),
    preventing cross-handle and cross-window contamination.
    """
    ev_dates = _extract_month_day_tokens(event_title)
    if not ev_dates:
        return None
    ev_subj = _xtracker_subject_key(event_title)
    for x in xtracker_windows:
        x_title = str(x.get("title") or "")
        x_subj = _xtracker_subject_key(x_title, str(x.get("handle") or ""))
        if ev_subj and x_subj and ev_subj != x_subj:
            continue
        x_dates = _extract_month_day_tokens(x_title)
        if x_dates != ev_dates:
            continue
        x_end = sf(x.get("end_ts"))
        if event_end_ts > 0.0 and x_end > 0.0 and abs(event_end_ts - x_end) > 24.0 * 3600.0:
            continue
        return x
    return None


_SLIM_MARKET_KEYS = (
    "id", "conditionId", "question", "outcomes", "clobTokenIds",
    "volumeNum", "volume", "feesEnabled", "feeType", "feeSchedule", "fee_schedule",
    "umaResolutionStatus", "startDate", "endDate", "createdAt", "closed", "outcomePrices",
    "acceptingOrders", "enableOrderBook", "orderPriceMinTickSize", "minimum_tick_size",
    "negRiskOther", "slug",
    # Coverage audit 2026-11-30: `negRisk` MUST survive slimming so emitted live signals sign
    # against the correct exchange (soccer 1X2 + crypto bucket events are negRisk=True), and
    # `sportsMarketType` / `gameStartTime` let T2B restrict to full-game moneylines only.
    # R3 S2_NEGRISK_PRESPLIT_YES: preserve `negRiskMarketID`, `questionIndex`, `groupItemThreshold`, `questionID`.
    "negRisk", "negRiskMarketID", "questionIndex", "question_index", "groupItemThreshold", "questionID",
    "sportsMarketType", "gameStartTime", "groupItemTitle", "line", "version", "positionIds", "resolutionSource",
)


def _infer_signal_order_version(m: Mapping[str, Any]) -> int:
    """Explicit Exchange V2 (`2`) vs V3 (`3`) version from Gamma metadata (prevents speculative 3 -> 2 HTTP 400s)."""
    ver_s = str(m.get("version") or m.get("market_version") or "").strip().lower()
    if ver_s in {"v2", "3", "v3", "exchange_v3", "protocol_v2", "v2_position"}:
        return 3
    if ver_s in {"v1", "2", "ctf"}:
        return 2
    pv = m.get("positionIds")
    if isinstance(pv, (list, tuple)) and len(pv) > 0:
        return 3
    if isinstance(pv, str) and pv.strip() and pv.strip() not in {"[]", "null", "None", "none"}:
        return 3
    return 2
_PROP_DROP_WORDS = ("points", "rebounds", "assists", "yards", "touchdown", "receptions", "completions", "rushing", "passing", "saves", "shots on goal", "strikeouts")


def _extract_negrisk_question_index(m: Mapping[str, Any], fallback_idx: int) -> int:
    for key in ("question_index", "questionIndex"):
        if m.get(key) is not None:
            try:
                val = int(m[key])
                if 0 <= val <= 512:
                    return val
            except (TypeError, ValueError):
                pass
    git = m.get("groupItemThreshold")
    if git is not None and str(git).strip() != "":
        try:
            val = int(str(git).strip())
            if 0 <= val <= 512:
                return val
        except ValueError:
            pass
    q_id = str(m.get("questionID") or m.get("question_id") or "").strip().lower()
    if q_id.startswith("0x") and len(q_id) == 66:
        try:
            return int(q_id[-2:], 16)
        except ValueError:
            pass
    return int(fallback_idx)


def _slim_gamma_market(m: Mapping[str, Any]) -> Dict[str, Any]:
    out = {k: m[k] for k in _SLIM_MARKET_KEYS if k in m}
    if "question" in out and isinstance(out["question"], str):
        out["question"] = out["question"][:180]
    raw_desc = m.get("description")
    if isinstance(raw_desc, str) and raw_desc.strip():
        dn = " ".join(raw_desc.lower().split())
        out["_desc_hash"] = hashlib.sha256(dn.encode("utf-8")).hexdigest()[:16]
        for _okw in ("fapi.binance", "perpetual", "futures", "gc=f", "si=f", "cl=f", "xauusd", "brent", "wti"):
            if _okw in dn:
                out["_desc_oracle"] = _okw
                break
        if "retir" in dn:
            for _sent in re.split(r"(?<=[.!?])\s+|\n+", raw_desc):
                _sl = _sent.lower()
                if not re.search(r"\bretir(?:e|ed|ement|es)\b", _sl):
                    continue
                if re.search(r"\b(?:void(?:ed)?|refund(?:ed)?|cancel(?:ed|led)?|50[\s/\-]+50|resolved\s+50)\b", _sl) or re.search(
                    r"\b(?:unequivocally|unconditionally)\s+determined\b", _sl
                ):
                    out["_retire_rule"] = "VOID_50_50"
                    break
                if re.search(r"\b(?:advanc(?:e|es|ing)|winner|wins)\b", _sl):
                    out["_retire_rule"] = "ADVANCE_WINS"
                    break
        if "result awarded that differs from the score as played" in dn:
            out["_abandon_award_rule"] = "DIFFERS_50_50"
        elif "based on the awarded result, regardless of the score as played" in dn:
            out["_abandon_award_rule"] = "AWARDED_STANDS"
        if "box office mojo" in dn or "boxofficemojo" in dn:
            out["_official_source_tag"] = "box_office_mojo"
    return out


def _slim_gamma_event(ev: Mapping[str, Any]) -> Dict[str, Any]:
    raw_mkts = ev.get("markets") or []
    slim_mkts: List[Dict[str, Any]] = []
    huge_sports = len(raw_mkts) > 30 and not bool(ev.get("negRisk"))
    for m in raw_mkts:
        if not isinstance(m, Mapping):
            continue
        if huge_sports:
            ql = str(m.get("question") or "").lower()
            if any(w in ql for w in _PROP_DROP_WORDS):
                continue
        slim_mkts.append(_slim_gamma_market(m))
        if len(slim_mkts) >= 24:
            break
    out: Dict[str, Any] = {
        "id": ev.get("id"),
        "title": str(ev.get("title") or "")[:140],
        "startDate": ev.get("startDate"),
        "endDate": ev.get("endDate"),
        "negRisk": bool(ev.get("negRisk")),
        "negRiskAugmented": bool(ev.get("negRiskAugmented")),
        "_unfiltered_market_count": sum(1 for m in raw_mkts if isinstance(m, Mapping)),
        "markets": slim_mkts,
    }
    nrm_id = ev.get("negRiskMarketID") or ev.get("neg_risk_market_id") or ev.get("negRiskMarketId")
    if nrm_id:
        out["negRiskMarketID"] = str(nrm_id)
    return out


def _open_market_ids(tr: Mapping[str, Any]) -> Set[str]:
    mids: Set[str] = set()
    for p in (tr.get("open_positions") or {}).values():
        if p.get("market_id"):
            mids.add(str(p["market_id"]))
        for lg in (p.get("legs") or ()):
            if isinstance(lg, Mapping) and lg.get("market_id"):
                mids.add(str(lg["market_id"]))
    return mids


def parse_crypto_strike_question(question: str) -> Optional[Tuple[str, float, str, bool]]:
    """
    Parses BTC/ETH strike & barrier questions:
      - "Will Bitcoin hit $100,000 by ..." -> ("BTC", 100000.0, "UP", False)
      - "Will Bitcoin dip to $50,000 ..."  -> ("BTC", 50000.0, "DOWN", False)
      - "Will Bitcoin be above $70,000 on ..." -> ("BTC", 70000.0, "UP", True)
    """
    q = question.lower().replace(",", "")
    if "bitcoin" in q or " btc " in f" {q} ":
        asset = "BTC"
    elif "ethereum" in q or " eth " in f" {q} ":
        asset = "ETH"
    else:
        return None
    m_k = re.search(r"\$(\d+(?:\.\d+)?)\s*(k)?\b", q)
    if not m_k:
        return None
    val = float(m_k.group(1))
    if m_k.group(2) == "k":
        val *= 1000.0
    if val < 500.0:
        return None
    if re.search(r"\b(dip|dips|drop|drops|fall|falls|below|under|less than|low|lower|lows)\b", q):
        direction = "DOWN"
    else:
        direction = "UP"
    is_expiry = any(w in q for w in ("above", "below", "between", "close", "end of", "greater than", "less than")) and not any(
        w in q for w in ("hit", "reach", "touch", "dip")
    )
    return asset, val, direction, is_expiry


def parse_crypto_range_question(question: str) -> Optional[Tuple[str, float, float]]:
    """
    Parses BTC/ETH expiry bucket questions, e.g.
    "Will the price of Bitcoin be between $86,000 and $88,000 on December 1?" -> ("BTC", 86000.0, 88000.0).
    Previously these were mis-modelled as `above $lo` digitals (conservative but wrong); the bucket
    is now priced with `lognormal_range_expiry_prob`.
    """
    q = question.lower().replace(",", "")
    if "between" not in q:
        return None
    if any(w in q for w in ("hit", "reach", "touch", "dip")):
        return None
    if "bitcoin" in q or " btc " in f" {q} ":
        asset = "BTC"
    elif "ethereum" in q or " eth " in f" {q} ":
        asset = "ETH"
    else:
        return None
    vals = re.findall(r"\$(\d+(?:\.\d+)?)\s*(k)?\b", q)
    if len(vals) != 2:
        return None
    nums = [float(v) * (1000.0 if k == "k" else 1.0) for v, k in vals]
    lo, hi = min(nums), max(nums)
    if lo < 500.0 or hi <= lo:
        return None
    return asset, lo, hi


def _parse_deribit_crypto_market(
    question: str,
) -> Optional[Tuple[str, float, Optional[float], str, bool]]:
    """
    PCL-069: Unified Deribit-eligible crypto parser covering BOTH BTC/ETH (coin-settled options)
    AND `SOL`/`XRP`/`HYPE`/`AVAX` (Deribit `currency=USDC` linear options) without modifying
    `parse_crypto_strike_question`/`parse_crypto_range_question` BTC/ETH contracts.
    Returns `(asset, strike_or_lo, strike_hi_or_None, direction, is_expiry_digital)`.
    """
    pr = parse_crypto_range_question(question)
    if pr is not None:
        return pr[0], pr[1], pr[2], "UP", True
    ps = parse_crypto_strike_question(question)
    if ps is not None:
        return ps[0], ps[1], None, ps[2], ps[3]
    pa = parse_altcoin_question(question)
    if pa is not None and pa[0] in DERIBIT_USDC_LINEAR_ASSETS:
        return pa
    return None


def _crypto_event_date_ymd(question: str, end_date: Any, end_ts: float, now_ts: float) -> str:
    """
    PCL-069 (`T5G`): Resolves Polymarket crypto event calendar date `YYYY-MM-DD` from question prose
    first, falling back to US Eastern date (`end_ts - 5h01m`) so midnight-ET touch barriers
    (`2026-12-07T05:00:00Z` -> `"2026-12-06"`) align 1-to-1 with same-day noon-ET expiries
    (`2026-12-06T17:00:00Z` -> `"2026-12-06"`) instead of rolling over to the next UTC day!
    """
    us_et_fb = (
        datetime.fromtimestamp(float(end_ts) - 18060.0, tz=timezone.utc).strftime("%Y-%m-%d")
        if end_ts > 0.0
        else str(end_date or "")[:10]
    )
    return extract_question_deadline_ymd(str(question or ""), us_et_fb, ref_ts=now_ts)


_ESPORTS_ORG_STRIP_RE = re.compile(r"\b(?:team|esports|gaming|club|gg)\b", re.IGNORECASE)


def _normalize_esports_team(name: str, *, strip_org: bool = False) -> str:
    s = str(name or "").lower().replace("&", " ").replace("'", "").replace("’", "")
    s = re.sub(r"[^a-z0-9]+", " ", s)
    if strip_org:
        s = _ESPORTS_ORG_STRIP_RE.sub(" ", s)
    return " ".join(s.split())


def _esports_team_matches(pm_name: str, k_name: str) -> bool:
    p0 = _normalize_esports_team(pm_name, strip_org=False)
    k0 = _normalize_esports_team(k_name, strip_org=False)
    if not p0 or not k0:
        return False
    if p0 == k0:
        return True
    p1 = _normalize_esports_team(pm_name, strip_org=True)
    k1 = _normalize_esports_team(k_name, strip_org=True)
    return bool(p1 and k1 and p1 == k1)


def _kalshi_game_date_matches_ts(k_rec: Mapping[str, Any], start_ts: float) -> bool:
    """
    PCL-069: Strict US Eastern calendar-date verification between a Kalshi sports event ticker/record
    (`game_date_ymd` e.g. `"2026-12-06"`) and ESPN/Polymarket `start_ts`, preventing cross-game
    contamination across back-to-back rematches!
    """
    k_gd = str(
        k_rec.get("game_date_ymd") or parse_kalshi_event_ticker_date_ymd(str(k_rec.get("event_ticker") or ""))
    ).strip()
    if not k_gd:
        return False
    if start_ts <= 0.0:
        return True
    espn_et_ymd = datetime.fromtimestamp(float(start_ts) - 5.0 * 3600.0, tz=timezone.utc).strftime("%Y-%m-%d")
    return k_gd == espn_et_ymd


_KALSHI_US_CITY_ALIASES_BY_LEAGUE: Dict[str, Dict[str, Tuple[str, ...]]] = {
    "NBA": {
        "atlanta": ("hawks",),
        "boston": ("celtics",),
        "brooklyn": ("nets",),
        "charlotte": ("hornets",),
        "chicago": ("bulls",),
        "cleveland": ("cavaliers", "cavs"),
        "dallas": ("mavericks", "mavs"),
        "denver": ("nuggets",),
        "detroit": ("pistons",),
        "golden state": ("warriors",),
        "houston": ("rockets",),
        "indiana": ("pacers",),
        "los angeles c": ("clippers",),
        "la clippers": ("clippers",),
        "los angeles l": ("lakers",),
        "la lakers": ("lakers",),
        "memphis": ("grizzlies",),
        "miami": ("heat",),
        "milwaukee": ("bucks",),
        "minnesota": ("timberwolves", "wolves"),
        "new orleans": ("pelicans",),
        "new york": ("knicks",),
        "new york k": ("knicks",),
        "new york b": ("nets",),
        "oklahoma city": ("thunder",),
        "orlando": ("magic",),
        "philadelphia": ("76ers", "sixers"),
        "phoenix": ("suns",),
        "portland": ("trail blazers", "blazers"),
        "sacramento": ("kings",),
        "san antonio": ("spurs",),
        "toronto": ("raptors",),
        "utah": ("jazz",),
        "washington": ("wizards",),
    },
    "NFL": {
        "arizona": ("cardinals",),
        "atlanta": ("falcons",),
        "baltimore": ("ravens",),
        "buffalo": ("bills",),
        "carolina": ("panthers",),
        "chicago": ("bears",),
        "cincinnati": ("bengals",),
        "cleveland": ("browns",),
        "dallas": ("cowboys",),
        "denver": ("broncos",),
        "detroit": ("lions",),
        "green bay": ("packers",),
        "houston": ("texans",),
        "indianapolis": ("colts",),
        "jacksonville": ("jaguars",),
        "kansas city": ("chiefs",),
        "las vegas": ("raiders",),
        "los angeles c": ("chargers",),
        "la chargers": ("chargers",),
        "los angeles r": ("rams",),
        "la rams": ("rams",),
        "miami": ("dolphins",),
        "minnesota": ("vikings",),
        "new england": ("patriots",),
        "new orleans": ("saints",),
        "new york g": ("giants",),
        "ny giants": ("giants",),
        "new york j": ("jets",),
        "ny jets": ("jets",),
        "philadelphia": ("eagles",),
        "pittsburgh": ("steelers",),
        "san francisco": ("49ers",),
        "seattle": ("seahawks",),
        "tampa bay": ("buccaneers", "bucs"),
        "tennessee": ("titans",),
        "washington": ("commanders",),
    },
}


def _expand_kalshi_us_team_aliases(
    raw_team: str,
    *,
    league: str = "",
    espn_games: Sequence[Mapping[str, Any]] = (),
) -> List[str]:
    """Expands Kalshi US city labels into league-safe team aliases without ambiguous cross-sport collisions."""
    raw = str(raw_team or "").strip()
    if not raw:
        return []
    out: List[str] = [raw]
    seen: Set[str] = {raw.lower()}

    def _add(lbl: str) -> None:
        s = str(lbl or "").strip()
        if s and s.lower() not in seen:
            seen.add(s.lower())
            out.append(s)

    lg_u = str(league or "").strip().upper()
    norm = normalize_team_label(raw)
    if norm and norm != raw.lower():
        _add(norm)
    lg_map = _KALSHI_US_CITY_ALIASES_BY_LEAGUE.get(lg_u) or {}
    for alias in lg_map.get(norm, ()):
        _add(alias)
    for g in espn_games or ():
        for side in ("home", "away"):
            side_aliases = [str(x) for x in (g.get(f"{side}_aliases") or ())]
            for k_cand in (g.get(f"{side}_short"), g.get(f"{side}_name")):
                if k_cand:
                    side_aliases.append(str(k_cand))
            if any(normalize_team_label(a) == norm for a in side_aliases if a):
                for a in side_aliases:
                    _add(a)
    return out


def _interleave_markets_by_type(
    markets: Sequence[Mapping[str, Any]],
    *,
    type_field: str = "sportsMarketType",
    now_ts: float = 0.0,
) -> List[Mapping[str, Any]]:
    """
    Round-robin interleaves markets across `type_field` buckets so early feeds never starve later ones.
    When `now_ts > 0`, drains imminent kickoff tiers (`<=18h -> 18-36h -> unk -> 36-48h -> >48h`) first.
    """
    tiers: Tuple[int, ...] = (0, 1, 2, 3, 4) if float(now_ts) > 0.0 else (0,)
    out: List[Mapping[str, Any]] = []
    for tier_k in tiers:
        buckets: Dict[str, List[Mapping[str, Any]]] = {}
        order: List[str] = []
        for m in markets:
            if float(now_ts) > 0.0:
                gs_m = parse_game_start_ts(m.get("gameStartTime"))
                if _kickoff_horizon_tier(gs_m, float(now_ts)) != tier_k:
                    continue
            k = str(m.get(type_field) or "").strip().lower()
            if k not in buckets:
                buckets[k] = []
                order.append(k)
            buckets[k].append(m)
        idx = 0
        while order:
            added = False
            for k in order:
                b = buckets[k]
                if idx < len(b):
                    out.append(b[idx])
                    added = True
            if not added:
                break
            idx += 1
    return out


def _compute_lognormal_fair_p_yes(
    *,
    spot: float,
    strike: float,
    strike_hi: Optional[float],
    iv_annual: float,
    tte_days: float,
    direction: str,
    is_expiry_digital: bool,
    vol_safety_mult: Optional[float] = None,
) -> Optional[float]:
    """Shared lognormal fair YES probability computation matching T2C/T2E strategy evaluation."""
    if spot <= 0.0 or strike <= 0.0 or iv_annual <= 0.05 or tte_days <= 0.0:
        return None
    vol_eff = (
        min(3.50, float(iv_annual))
        if (vol_safety_mult is not None and vol_safety_mult > 1.0)
        else float(iv_annual)
    )
    extra_kw: Dict[str, Any] = {"vol_safety_mult": float(vol_safety_mult)} if vol_safety_mult is not None else {}
    if strike_hi is not None and strike_hi > strike:
        return lognormal_range_expiry_prob(
            spot=spot,
            strike_lo=strike,
            strike_hi=float(strike_hi),
            iv_annual=vol_eff,
            tte_days=tte_days,
            **extra_kw,
        )
    return lognormal_barrier_hit_prob(
        spot=spot,
        strike=strike,
        iv_annual=vol_eff,
        tte_days=tte_days,
        direction=direction,
        is_expiry_digital=is_expiry_digital,
        **extra_kw,
    )


def _compute_t6d_spread_fair_p_yes(
    *,
    league: str,
    p0_ml: float,
    p1_ml: float,
    line: float,
    team_idx: int,
    total_goals_est: Optional[float] = None,
) -> Optional[float]:
    """
    PCL-091: Computes neutral `p_yes_fair` (`p_yes_mid_hat`) for a `T6D` spread row matching
    `evaluate_t6d_us_sports_ml_spread_triangle_rv()` 1-to-1 so `barbell_live_fair_probs.json`
    stays continuously refreshed on non-signaling cycles.
    """
    lg = str(league or "").strip().upper()
    if team_idx not in (0, 1) or not (0.06 <= p0_ml <= 0.94):
        return None
    av = abs(float(line))
    if av < 0.5 or abs((av * 2.0) - round(av * 2.0)) > 0.02 or abs(av - round(av)) < 0.25:
        return None
    p_ml_t = p0_ml if team_idx == 0 else p1_ml
    preds: List[float] = []
    if lg in ("NBA", "NCAAB"):
        if av > 24.5:
            return None
        sig0 = _US_SPORTS_SIGMA_DEFAULTS[lg]
        z_ml = norm_ppf(p_ml_t)
        for mult in (0.88, 1.00, 1.12):
            preds.append(norm_cdf(z_ml + (float(line) / (sig0 * mult))))
    elif lg in ("NFL", "CFB"):
        if av > 24.5:
            return None
        sig0 = _US_SPORTS_SIGMA_DEFAULTS[lg]
        for mult in (0.88, 1.00, 1.12):
            preds.append(nfl_key_number_margin_prob(p_ml_t, float(line), sigma_pts=sig0 * mult))
    elif lg == "NHL":
        if av > 3.5:
            return None
        g_base = (
            float(total_goals_est)
            if (total_goals_est is not None and 4.0 <= float(total_goals_est) <= 8.0)
            else 6.0
        )
        g_grid = (g_base - 0.30, g_base + 0.30) if total_goals_est is not None else (5.5, 6.5)
        for g_est in g_grid:
            for en_b in (0.015, 0.065):
                preds.append(nhl_poisson_puckline_prob(p_ml_t, g_est, float(line), empty_net_boost=en_b))
    if not preds:
        return None
    return sum(preds) / len(preds)


def _parse_macro_threshold_and_dir(text: str) -> Optional[Tuple[float, str]]:
    """
    Parses `(threshold_value, "greater" | "less")` from cumulative Polymarket CPI/U3/GDP/Jobless questions.
    Fail-closed against exact-point & range buckets (`between`, `to`, `exactly`) and strips
    `month-over-month` / `year-over-year` so `"over"` inside hyphenated period phrases NEVER triggers
    a false-positive `"greater"` match!
    """
    tl = str(text or "").lower().replace(",", "")
    tl = re.sub(r"\b(?:month|year|quarter)[\s-]+over[\s-]+(?:month|year|quarter)\b", " ", tl)
    if re.search(r"\b(?:between|exactly)\b", tl):
        return None
    if re.search(r"\b\d+(?:\.\d+)?%?\s*(?:to|–|—|-)\s*\d+(?:\.\d+)?%?", tl):
        return None
    is_less = bool(
        re.search(r"\b(?:below|under|less than|lower than|fewer than|or lower|or less|at most)\b", tl)
        or re.search(r"(?:<=|≤|<)\s*-?\d", tl)
    )
    is_greater = bool(
        re.search(r"\b(?:above|over|more than|greater than|higher than|at least|or higher|or more)\b", tl)
        or re.search(r"(?:>=|≥|>)\s*-?\d", tl)
    )
    if is_less == is_greater:
        return None
    m_pct = re.search(r"(-?\d+(?:\.\d+)?)\s*%", tl)
    if m_pct:
        return float(m_pct.group(1)), ("less" if is_less else "greater")
    m_k = re.search(r"\b(\d+(?:\.\d+)?)\s*k\b", tl)
    if m_k:
        return float(m_k.group(1)) * 1000.0, ("less" if is_less else "greater")
    m_big = re.search(r"\b(\d{5,7})\b", tl)
    if m_big:
        return float(m_big.group(1)), ("less" if is_less else "greater")
    return None


def _esports_game_family_matches(k_game: str, ev_title: str, q_txt: str) -> bool:
    """Fail-closed esports game-title verifier preventing CS2 vs Dota2 vs LoL org collisions (e.g. Liquid/NAVI)."""
    txt = f" {ev_title} {q_txt} ".lower()
    kg = str(k_game or "").upper()
    is_cs2 = any(w in txt for w in ("counter-strike", "counter strike", " cs2", "cs:go", "csgo"))
    is_dota = "dota" in txt
    is_lol = any(w in txt for w in ("league of legends", " lol ", "lol:", "lck", "lpl", "lec", "lcs"))
    is_val = "valorant" in txt
    if is_val:
        return False
    if kg == "CS2":
        return is_cs2 and not (is_dota or is_lol)
    if kg == "DOTA2":
        return is_dota and not (is_cs2 or is_lol)
    if kg == "LOL":
        return is_lol and not (is_cs2 or is_dota)
    return False


# ---------------------------------------------------------------------------
# Stateful Wave B Barbell Shadow Arena Engine
# ---------------------------------------------------------------------------

def _pin_markets_by_ids(
    items: Sequence[Mapping[str, Any]],
    cap: int,
    pinned_mids: FrozenSet[str],
) -> List[Mapping[str, Any]]:
    """PCL-099: Keep active live-position markets ahead of slice `cap` (preserving order & zero duplicates)."""
    lim = max(0, int(cap))
    if not pinned_mids:
        return list(items)[:lim]
    pinned: List[Mapping[str, Any]] = []
    rest: List[Mapping[str, Any]] = []
    seen: Set[str] = set()
    for m in items:
        if not isinstance(m, Mapping):
            continue
        mid = str(m.get("id") or "")
        if mid:
            if mid in seen:
                continue
            seen.add(mid)
        if mid and mid in pinned_mids:
            pinned.append(m)
        else:
            rest.append(m)
    rem = max(0, lim - len(pinned))
    return pinned + rest[:rem]


def _pin_events_by_market_ids(
    events: Sequence[Mapping[str, Any]],
    cap: int,
    pinned_mids: FrozenSet[str],
) -> List[Mapping[str, Any]]:
    """PCL-099: Keep events containing any active live-position `market_id` ahead of slice `cap`."""
    lim = max(0, int(cap))
    if not pinned_mids:
        return list(events)[:lim]
    pinned: List[Mapping[str, Any]] = []
    rest: List[Mapping[str, Any]] = []
    seen: Set[str] = set()
    for ev in events:
        if not isinstance(ev, Mapping):
            continue
        eid = str(ev.get("id") or "")
        if eid:
            if eid in seen:
                continue
            seen.add(eid)
        has_pin = any(
            isinstance(m, Mapping) and str(m.get("id") or "") in pinned_mids
            for m in (ev.get("markets") or ())
        )
        if has_pin:
            pinned.append(ev)
        else:
            rest.append(ev)
    rem = max(0, lim - len(pinned))
    return pinned + rest[:rem]


def _collect_pinned_market_tokens(
    *,
    markets: Sequence[Mapping[str, Any]] = (),
    events: Sequence[Mapping[str, Any]] = (),
    pinned_mids: FrozenSet[str] = frozenset(),
    extra_tokens: Sequence[str] = (),
    max_tokens: int = 128,
    include_event_siblings: bool = False,
) -> List[str]:
    """
    PCL-099 / PCL-101: Extract unique YES+NO CLOB token pairs for active live open & quoted `market_id`s.
    When `include_event_siblings=True`, also prioritizes matched-event `moneyline` / `child_moneyline`
    (then bounded sibling markets) so event-math models like `T4G`/`T5H`/`T5J` stay pricing-ready on fast ticks.
    """
    out: List[str] = []
    seen: Set[str] = set()
    sibling_ev_mkts: List[Mapping[str, Any]] = []

    def _add(tv: str) -> None:
        if tv and tv not in seen and len(out) < max_tokens:
            seen.add(tv)
            out.append(tv)

    if pinned_mids:
        for m in markets:
            if isinstance(m, Mapping) and str(m.get("id") or "") in pinned_mids:
                yt, nt = extract_yes_no_tokens(m)
                _add(yt)
                _add(nt)
        for ev in events:
            if not isinstance(ev, Mapping):
                continue
            ev_mkts = [m for m in (ev.get("markets") or ()) if isinstance(m, Mapping)]
            ev_has_pin = False
            for m in ev_mkts:
                if str(m.get("id") or "") in pinned_mids:
                    ev_has_pin = True
                    yt, nt = extract_yes_no_tokens(m)
                    _add(yt)
                    _add(nt)
            if include_event_siblings and ev_has_pin:
                pri_sibs = [
                    m for m in ev_mkts
                    if str(m.get("id") or "") not in pinned_mids
                    and str(m.get("sportsMarketType") or "").strip().lower() in ("moneyline", "child_moneyline")
                ]
                other_sibs = [
                    m for m in ev_mkts
                    if str(m.get("id") or "") not in pinned_mids
                    and str(m.get("sportsMarketType") or "").strip().lower() not in ("moneyline", "child_moneyline")
                ]
                sibling_ev_mkts.extend((pri_sibs + other_sibs)[:10])
    for tv in extra_tokens:
        _add(str(tv or "").strip())
    for m in sibling_ev_mkts:
        yt, nt = extract_yes_no_tokens(m)
        _add(yt)
        _add(nt)
    return out


def _compute_t5j_behavioral_view(
    *,
    market_id: str,
    question: str,
    yes_book: L2BookSnapshot,
    no_book: L2BookSnapshot,
    volume_usd: float,
    tte_days: float,
    fees_enabled: Optional[bool],
    fee_type: Optional[str],
    uma_status: str = "",
    neg_risk_augmented: bool = False,
    event_market_count: int = 1,
    event_yes_mid_sum: float = 1.0,
    spike_delta_4h: Optional[float] = None,
    dp5m_yes: Optional[float] = None,
    max_tte_days: float = 30.0,
) -> Optional[Tuple[str, str, float, float]]:
    """
    PCL-103: Self-contained `DEPLOY_MANIFEST`-atomic behavioral T5J fair-view helper (`HYP-012R`,
    `HYP-007R`, `HYP-018`) matching `evaluate_t5j_zero_fee_upspike_fade_and_polarity` 1:1 for continuous
    Bellman `p_curr` refresh on non-entry cycles.
    """
    mid_s = str(market_id or "")
    ql = str(question or "").lower()
    if not mid_s or mid_s in FROZEN_KMIA_MARKET_IDS or "kmia" in ql or "miami" in ql:
        return None
    if str(uma_status or "").strip().lower() == "disputed":
        return None
    if any(w in ql for w in _T4D_SUBJECTIVE_BLOCK_WORDS):
        return None
    if not (0.5 <= float(tte_days) <= float(max_tte_days)) or float(volume_usd) < 3500.0:
        return None
    ft_low = str(fee_type or "").strip().lower()
    if fees_enabled is True and ft_low not in _T4D_ALLOWED_LOW_FEE_TYPES:
        return None
    if not yes_book.bids or not yes_book.asks or not no_book.bids or not no_book.asks:
        return None
    if yes_book.spread > 0.05 or no_book.spread > 0.05:
        return None

    y_mid = yes_book.midpoint
    if (
        (not is_t5j_hyp012r_fundamental_excluded(question))
        and spike_delta_4h is not None
        and float(spike_delta_4h) >= 0.10
        and (dp5m_yes is None or float(dp5m_yes) <= 0.005)
        and yes_book.top_k_obi() <= 0.15
        and 0.18 <= y_mid <= 0.78
    ):
        p_yes_hat = max(0.05, y_mid - 0.35 * max(0.0, float(spike_delta_4h) - 0.06))
        return ("HYP012R_UPSPIKE_FADE_MAKER", "NO", 1.0 - p_yes_hat, 0.030)

    if (
        neg_risk_augmented
        and int(event_market_count) >= 5
        and float(event_yes_mid_sum) >= 1.06
        and 0.08 <= y_mid <= 0.28
        and "other" not in ql
    ):
        p_yes_hat = y_mid / max(1.06, float(event_yes_mid_sum))
        return ("HYP007R_AUGMENTED_NO_MAKER", "NO", max(0.70, min(0.96, 1.0 - p_yes_hat)), 0.025)

    if has_negation_polarity(question) and 0.84 <= y_mid <= 0.96:
        p_no_mkt = 1.0 - y_mid
        p_yes_hat = max(0.85, min(0.990, 1.0 - 0.80 * p_no_mkt))
        return ("HYP018_POLARITY_YES_MAKER", "YES", p_yes_hat, 0.025)

    return None


def _compute_t7a_esports_live_bands(
    *,
    series_format: str,
    map_probs_team0: Mapping[int, Tuple[float, float, float]],
) -> Optional[Dict[str, Tuple[float, float, str]]]:
    """
    PCL-103: Self-contained `DEPLOY_MANIFEST`-atomic Team0-perspective `[lo, hi]` triangle/Fréchet
    fair-prob band helper matching `evaluate_t7a_esports_live_map1_and_series_triangle_rv` 1:1.
    """
    fmt = str(series_format or "bo3").strip().lower()
    if fmt not in ("bo3", "bo5"):
        return None
    m1 = map_probs_team0.get(1)
    m2 = map_probs_team0.get(2)
    m3 = map_probs_team0.get(3)
    m4 = map_probs_team0.get(4)
    if m1 is None or m2 is None:
        return None

    p1, s1, v1 = sf(m1[0], -1.0), sf(m1[1], 1.0), sf(m1[2], 0.0)
    p2, s2, v2 = sf(m2[0], -1.0), sf(m2[1], 1.0), sf(m2[2], 0.0)
    bands_t0: Dict[str, Tuple[float, float, str]] = {}

    if fmt == "bo3":
        if 0.06 <= p1 <= 0.94 and s1 <= 0.05 and v1 >= 1000.0 and 0.14 <= p2 <= 0.86 and s2 <= 0.05 and (v2 >= 150.0 or s2 <= 0.03):
            p1_g = (max(0.03, p1 - 0.5 * s1), min(0.97, p1 + 0.5 * s1))
            p2_g = (max(0.10, p2 - 0.5 * s2), min(0.90, p2 + 0.5 * s2))
            if m3 is not None and 0.12 <= sf(m3[0]) <= 0.88 and sf(m3[1], 1.0) <= 0.05:
                q3_g = (max(0.10, sf(m3[0]) - 0.5 * sf(m3[1]) - 0.02), min(0.90, sf(m3[0]) + 0.5 * sf(m3[1]) + 0.02))
            else:
                q3_g = (max(0.15, p2_g[0] - 0.10), min(0.85, p2_g[1] + 0.10))
            hc_m15 = [a * b for a in p1_g for b in p2_g]
            hc_p15 = [1.0 - (1.0 - a) * (1.0 - b) for a in p1_g for b in p2_g]
            ov_25 = [a * (1.0 - b) + (1.0 - a) * b for a in p1_g for b in p2_g]
            mw_vals = [
                a * b + (a * (1.0 - b) + (1.0 - a) * b) * q3
                for a in p1_g for b in p2_g for q3 in q3_g
            ]
            bands_t0["HANDICAP_TEAM0_MINUS_1_5"] = (min(hc_m15), max(hc_m15), "BO3_LIVE_M1_HC_M15")
            bands_t0["HANDICAP_TEAM1_MINUS_1_5"] = (min(hc_p15), max(hc_p15), "BO3_LIVE_M1_HC_P15")
            bands_t0["TOTAL_OVER_2_5"] = (min(ov_25), max(ov_25), "BO3_LIVE_M1_OVER25")
            bands_t0["MATCH_WINNER"] = (min(mw_vals), max(mw_vals), "BO3_LIVE_M1_MATCH")
        elif (p1 >= 0.96 or p1 <= 0.04) and 0.06 <= p2 <= 0.94 and s2 <= 0.05 and v2 >= 500.0:
            t0_won_m1 = p1 >= 0.96
            p2_g = (max(0.03, p2 - 0.5 * s2), min(0.97, p2 + 0.5 * s2))
            if m3 is not None and 0.10 <= sf(m3[0]) <= 0.90 and sf(m3[1], 1.0) <= 0.05:
                q3_g = (max(0.08, sf(m3[0]) - 0.5 * sf(m3[1]) - 0.02), min(0.92, sf(m3[0]) + 0.5 * sf(m3[1]) + 0.02))
            else:
                q3_g = (0.18, 0.82)
            mw_vals = []
            for b in p2_g:
                for q3 in q3_g:
                    mw_vals.append(b + (1.0 - b) * q3 if t0_won_m1 else b * q3)
            bands_t0["MATCH_WINNER"] = (min(mw_vals), max(mw_vals), "BO3_POST_M1_MATCH")
    elif fmt == "bo5":
        m1_done = p1 >= 0.96 or p1 <= 0.04
        m2_done = p2 >= 0.96 or p2 <= 0.04
        if m1_done and m2_done and m3 is not None:
            p3, s3, v3 = sf(m3[0], -1.0), sf(m3[1], 1.0), sf(m3[2], 0.0)
            if 0.06 <= p3 <= 0.94 and s3 <= 0.05 and v3 >= 400.0:
                p3_g = (max(0.03, p3 - 0.5 * s3), min(0.97, p3 + 0.5 * s3))
                wins_t0 = (1 if p1 >= 0.96 else 0) + (1 if p2 >= 0.96 else 0)
                if wins_t0 == 2:
                    bands_t0["HANDICAP_TEAM0_MINUS_2_5"] = (p3_g[0], p3_g[1], "BO5_2_0_HC_M25")
                    bands_t0["TOTAL_OVER_3_5"] = (1.0 - p3_g[1], 1.0 - p3_g[0], "BO5_2_0_OVER35")
                elif wins_t0 == 0:
                    bands_t0["HANDICAP_TEAM1_MINUS_2_5"] = (p3_g[0], p3_g[1], "BO5_0_2_HC_P25")
                    bands_t0["TOTAL_OVER_3_5"] = (p3_g[0], p3_g[1], "BO5_0_2_OVER35")
                elif wins_t0 == 1 and m4 is not None:
                    p4, s4, v4 = sf(m4[0], -1.0), sf(m4[1], 1.0), sf(m4[2], 0.0)
                    if 0.14 <= p4 <= 0.86 and s4 <= 0.05 and (v4 >= 100.0 or s4 <= 0.03):
                        p4_g = (max(0.10, p4 - 0.5 * s4), min(0.90, p4 + 0.5 * s4))
                        q5_g = (max(0.15, p4_g[0] - 0.10), min(0.85, p4_g[1] + 0.10))
                        hc_m15 = [a * b for a in p3_g for b in p4_g]
                        hc_p15 = [1.0 - (1.0 - a) * (1.0 - b) for a in p3_g for b in p4_g]
                        ov_45 = [a * (1.0 - b) + (1.0 - a) * b for a in p3_g for b in p4_g]
                        mw_5 = [a * b + (a * (1.0 - b) + (1.0 - a) * b) * q5 for a in p3_g for b in p4_g for q5 in q5_g]
                        bands_t0["HANDICAP_TEAM0_MINUS_1_5"] = (min(hc_m15), max(hc_m15), "BO5_1_1_HC_M15")
                        bands_t0["HANDICAP_TEAM1_MINUS_1_5"] = (min(hc_p15), max(hc_p15), "BO5_1_1_HC_P15")
                        bands_t0["TOTAL_OVER_4_5"] = (min(ov_45), max(ov_45), "BO5_1_1_OVER45")
                        bands_t0["MATCH_WINNER"] = (min(mw_5), max(mw_5), "BO5_1_1_MATCH")
    return bands_t0 or None


class BarbellShadowArena:
    """
    Stateful read-only shadow runner persisting exclusively under `out_dir`.
    """

    def __init__(
        self,
        *,
        out_dir: Path = DEFAULT_OUT_DIR,
        nav_usd: float = DEFAULT_VIRTUAL_NAV_USD,
        paused_tracks: Optional[Sequence[str]] = None,
        paused_subengines: Optional[Sequence[str]] = None,
        max_t5b_macro_tte_days: float = 14.5,
        min_t5b_sports_maker_edge_bps: float = 0.0,
        fail_closed_missing_macro_tte: bool = False,
        strategy_config_path: Optional[Path] = None,
        overlay_path: Optional[Path] = None,
        live_state_path: Optional[Path] = None,
    ) -> None:
        self.out_dir = Path(out_dir)
        self.nav_usd = float(nav_usd)
        self.paused_tracks: FrozenSet[str] = frozenset(str(x) for x in (paused_tracks or ()))
        self.paused_subengines: FrozenSet[str] = frozenset(str(x).strip().upper() for x in (paused_subengines or ()))
        self.max_t5b_macro_tte_days: float = max(1.0, float(max_t5b_macro_tte_days))
        self.min_t5b_sports_maker_edge_bps: float = max(0.0, float(min_t5b_sports_maker_edge_bps))
        self.fail_closed_missing_macro_tte: bool = bool(fail_closed_missing_macro_tte)
        # PCL-091: Attach runtime strategy config + auto-grad overlay in production (`DEFAULT_OUT_DIR`) or when
        # explicitly supplied, preserving hermetic isolation for temp-`out_dir` unit tests.
        _is_default_out = False
        try:
            _is_default_out = self.out_dir.resolve() == DEFAULT_OUT_DIR.resolve()
        except Exception:
            _is_default_out = (self.out_dir == DEFAULT_OUT_DIR)
        if strategy_config_path is not None:
            self._strategy_config_path: Optional[Path] = Path(strategy_config_path)
        elif overlay_path is not None or _is_default_out:
            self._strategy_config_path = REPO_ROOT / "config" / "polymarket_strategy_and_risk.json"
        else:
            self._strategy_config_path = None
        if overlay_path is not None:
            self._overlay_path: Optional[Path] = Path(overlay_path)
        elif _is_default_out:
            self._overlay_path = REPO_ROOT / "data" / "polymarket" / "auto_grad_config_overlay.json"
        else:
            self._overlay_path = None
        if live_state_path is not None:
            self._live_state_path: Optional[Path] = Path(live_state_path)
        elif _is_default_out:
            self._live_state_path = REPO_ROOT / "data" / "polymarket" / "live_harvester_state.json"
        else:
            self._live_state_path = None
        self._live_open_cache_sig: Tuple[int, int, int] = (-1, -1, -1)
        self._live_open_cache_val: Tuple[FrozenSet[str], Tuple[str, ...]] = (frozenset(), ())
        self._promoted_tracks_cache_sig: Tuple[int, int, int, int] = (-2, -2, -2, -2)
        self._promoted_tracks_cached: Optional[FrozenSet[str]] = None
        self._cycle_meta_by_mid: Mapping[str, Mapping[str, Any]] = {}
        self._stop_event = threading.Event()
        self.state_path = self.out_dir / "barbell_shadow_state.json"
        self.events_path = self.out_dir / "barbell_shadow_events.jsonl"
        self.scoreboard_path = self.out_dir / "BARBELL_SHADOW_SCOREBOARD.md"
        self.fair_probs_path = self.out_dir / "barbell_live_fair_probs.json"
        assert_safe_output_path(self.state_path, self.out_dir)

        self.state: Dict[str, Any] = self._load_or_init_state()
        # Ephemeral bounded caches (cleared/refreshed periodically to keep RAM < 80 MiB)
        self._deribit_cache: Tuple[float, Dict[str, Dict[str, Any]]] = (0.0, {})
        self._espn_cache: Tuple[float, List[Dict[str, Any]]] = (0.0, [])
        self._xtracker_cache: Tuple[float, List[Dict[str, Any]]] = (0.0, [])
        self._hrrr_cache: Tuple[float, Dict[str, Dict[str, float]]] = (0.0, {})
        self._global_wx_ens_cache: Tuple[float, Dict[str, Dict[str, List[float]]]] = (0.0, {})
        self._station_tz_offsets: Dict[str, int] = dict(_STATIC_STATION_TZ_OFFSETS)
        self._metar_cache: Tuple[float, Dict[str, Dict[str, Dict[str, Any]]]] = (0.0, {})
        self._kalshi_cache: Tuple[float, Dict[str, List[Dict[str, Any]]]] = (0.0, {"weather": [], "price": []})
        self._esports_cache: Tuple[float, List[Dict[str, Any]]] = (0.0, [])
        self._equity_vol_cache: Tuple[float, Dict[str, Dict[str, Any]]] = (0.0, {})
        self._altcoin_vol_cache: Tuple[float, Dict[str, Dict[str, Any]]] = (0.0, {})
        self._rewards_cache: Tuple[float, Dict[str, float]] = (0.0, {})
        self._delay_cache: Dict[str, Tuple[float, float]] = {}  # cid -> (ts, seconds_delay)
        self._sports_cache: Tuple[float, List[Dict[str, Any]]] = (0.0, [])
        self._disputed_cache: Tuple[float, List[Dict[str, Any]]] = (0.0, [])
        self._ladder_cache: Tuple[float, List[Dict[str, Any]]] = (0.0, [])
        self._price_hist: Dict[str, Tuple[float, float]] = {}  # token_id -> (ts_5m, mid_5m)
        self._sibling_mid_hist: Dict[str, Tuple[float, float]] = {}  # token_id -> (ts_15m, mid_15m)
        # PCL-056/PCL-057 Wave-3 bounded caches
        self._smart_money_cache: Tuple[float, Dict[str, Dict[str, Any]]] = (0.0, {})
        self._smart_money_meta_cache: Tuple[float, List[Dict[str, Any]]] = (0.0, [])
        self._kalshi_t5b_cache: Tuple[float, Dict[str, List[Dict[str, Any]]]] = (0.0, {"macro": [], "ext_sports": []})
        self._ornn_cache: Tuple[float, Dict[str, Dict[str, Any]]] = (0.0, {})
        self._fed_futures_cache: Tuple[float, Dict[str, float]] = (0.0, {})
        self._usgs_cache: Tuple[float, List[Tuple[float, float]]] = (0.0, [])
        self._quake_ev_cache: Tuple[float, List[Dict[str, Any]]] = (0.0, [])
        self._ornn_ev_cache: Tuple[float, List[Dict[str, Any]]] = (0.0, [])
        self._macro_ev_cache: Tuple[float, List[Dict[str, Any]]] = (0.0, [])
        self._sports_tree_cache: Tuple[float, Dict[str, List[Dict[str, Any]]]] = (0.0, {"alt_trees": [], "ufc": [], "tennis": []})
        self._prop_mkts_cache: Tuple[float, List[Dict[str, Any]]] = (0.0, [])
        # PCL-073 Wave-4 bounded caches (`T6A` paired soccer trees + `T6B` hit-price barrier surfaces)
        self._soccer_paired_cache: Tuple[float, List[Dict[str, Any]]] = (0.0, [])
        self._hit_barrier_ev_cache: Tuple[float, List[Dict[str, Any]]] = (0.0, [])
        # PCL-074 Wave-5 bounded caches (`T7C` extended Kalshi + `T7D` survival/FDV + `T7E` Up/Down & partitions)
        self._kalshi_t7c_cache: Tuple[float, Dict[str, List[Dict[str, Any]]]] = (0.0, {"nba_ext_props": [], "us_1h_lines": [], "eu_soccer": []})
        # PCL-091 Wave-7 bounded cache (`T8A`/`T8B`/`T8C` Kalshi oracle, `180s` TTL + 429 fail-soft retention)
        self._kalshi_wave7_cache: Tuple[float, Dict[str, List[Dict[str, Any]]]] = (
            0.0,
            {"esports_cod": [], "esports_maps": [], "esports_spreads": [], "tennis_ml": [], "tennis_sets": [], "eu_soccer_ext": [], "eu_soccer_3way": []},
        )
        # PCL-095 Wave-8 bounded caches (`T9K` OKX/Bybit, `T9J` Yahoo vol indices, `T9E` Kalshi W8, `R0_36` BOM/Steam, Fast-Loop live ctx)
        self._mv_opt_cache: Tuple[float, Dict[str, Dict[str, Dict[str, Any]]]] = (0.0, {"OKX": {}, "BYBIT": {}})
        self._yahoo_vol_idx_cache: Tuple[float, Dict[str, float]] = (0.0, {})
        self._kalshi_wave8_cache: Tuple[float, Dict[str, List[Dict[str, Any]]]] = (
            0.0,
            {"rt_score": [], "ndx_close": [], "tsla_deliv": []},
        )
        self._bom_cache: Tuple[float, Dict[str, Any]] = (0.0, {"is_actual": False, "rows": []})
        self._steam_cache: Tuple[float, Dict[str, int]] = (0.0, {})
        self._movie_ev_cache: Tuple[float, List[Dict[str, Any]]] = (0.0, [])
        self._snapback_mid_hist: Dict[str, Tuple[float, float, float]] = {}  # market_id -> (ts, mid, vol_usd)
        self._last_live_refresh_ctx: Optional[Dict[str, Any]] = None
        self._fast_refresh_count: int = 0
        self._last_fast_refresh_ts: float = 0.0
        self._last_live_signals_eval_ts: float = 0.0
        self._in_midcycle_fast_refresh: bool = False
        self._t7d_ev_cache: Tuple[float, List[Dict[str, Any]]] = (0.0, [])
        self._t7e_ev_cache: Tuple[float, Dict[str, List[Dict[str, Any]]]] = (0.0, {"updown_markets": [], "crypto_partitions": []})
        self._updown_open_bar_cache: Dict[Tuple[str, int], Tuple[float, float]] = {}
        self._rolling_mid_hist_4h: Dict[str, Tuple[float, float]] = {}  # token_id -> (ts_base, mid_base)
        self._live_fair_probs_cache: Dict[str, Dict[str, Any]] = {}  # market_id -> {"p_yes", "ts", "track_id"}
        self._cycle_t4c_views: Dict[str, Dict[str, Any]] = {}  # market_id / (asset,strike) -> T4C Deribit IV priority view
        self._pinned_gamma_cache: Dict[str, Tuple[float, Optional[Dict[str, Any]]]] = {}  # PCL-107 bounded held-mkt fallback

    def _load_or_init_state(self) -> Dict[str, Any]:
        if self.state_path.exists():
            try:
                loaded = json.loads(self.state_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict) and loaded.get("schema") == "dominus_barbell_shadow_v1":
                    for tid in TRACK_IDS:
                        loaded.setdefault("tracks", {}).setdefault(tid, self._empty_track_state())
                    loaded.setdefault("s1_delay_histogram", {})
                    return loaded
            except Exception:
                pass
        now_ts = time.time()
        return {
            "schema": "dominus_barbell_shadow_v1",
            "started_ts": now_ts,
            "started_utc": _utc_iso(now_ts),
            "updated_ts": now_ts,
            "updated_utc": _utc_iso(now_ts),
            "nav_usd": self.nav_usd,
            "cycle_count": 0,
            "rss_mib": 0.0,
            "s1_delay_histogram": {},
            "tracks": {tid: self._empty_track_state() for tid in TRACK_IDS},
        }

    @staticmethod
    def _empty_track_state() -> Dict[str, Any]:
        return {
            "open_positions": {},      # key -> position dict
            "resting_quotes": {},      # key -> resting maker quote dict
            "closed_trades": [],       # list of settled/closed trade dicts
            "signals_seen": 0,
            "observations": 0,
            "veto_flagged_signals": 0,
        }

    def _factor_exposure_usd(self, factor_key: str) -> float:
        tot = 0.0
        for tr in self.state["tracks"].values():
            for pos in (tr.get("open_positions") or {}).values():
                if pos.get("factor_key") == factor_key:
                    tot += sf(pos.get("notional_usd"))
        return tot

    def _record_event(self, ev: Mapping[str, Any]) -> None:
        _append_jsonl(self.events_path, ev, self.out_dir)

    def _bump_track_diag(self, track_short: str, reason: str) -> None:
        diag = getattr(self, "_cycle_track_diag", None)
        if isinstance(diag, dict):
            bucket = diag.setdefault(track_short, {})
            bucket[reason] = int(bucket.get(reason, 0)) + 1

    @staticmethod
    def _classify_ge88c_reject(nb: L2BookSnapshot, vol_usd: float, min_vol: float) -> str:
        if vol_usd < min_vol:
            return "vol_low"
        if not nb.asks or not nb.bids:
            return "empty_book"
        if nb.best_ask < 0.88:
            return "ask_lt_88c"
        if nb.best_ask > 0.965:
            return "ask_gt_965c"
        return "edge_or_fill"

    def _active_promoted_live_tracks(self) -> FrozenSet[str]:
        """
        PCL-091: Dynamically resolves active promoted live Barbell/R0 tracks from `strategy_config_path` +
        `auto_grad_config_overlay.json` (`st_mtime_ns`-cached O(1) stat per cycle) so selective auto-canary
        promotions (`T6*`/`T7*`/`T4I`/`R0_*`) immediately gain `live_graduated_signals.jsonl` tail priority
        and `barbell_live_fair_probs.json` retention without daemon restart, while rolled-back or paused
        tracks lose priority automatically. Hermetic temp-`out_dir` unit tests without explicit config paths
        fall back cleanly to `PROMOTED_LIVE_BARBELL_TRACKS`.
        """
        fallback = frozenset(t for t in PROMOTED_LIVE_BARBELL_TRACKS if not self._is_track_paused(t))
        cfg_p = getattr(self, "_strategy_config_path", None)
        if cfg_p is None:
            return fallback
        ov_p = getattr(self, "_overlay_path", None)
        try:
            b_st = cfg_p.stat() if cfg_p.exists() else None
            o_st = ov_p.stat() if (ov_p is not None and ov_p.exists()) else None
            sig = (
                int(b_st.st_mtime_ns) if b_st is not None else -1,
                int(b_st.st_size) if b_st is not None else -1,
                int(o_st.st_mtime_ns) if o_st is not None else -1,
                int(o_st.st_size) if o_st is not None else -1,
            )
        except Exception:
            return getattr(self, "_promoted_tracks_cached", None) or fallback
        cached = getattr(self, "_promoted_tracks_cached", None)
        if cached is not None and sig == getattr(self, "_promoted_tracks_cache_sig", (-2, -2, -2, -2)):
            return cached
        if b_st is None:
            self._promoted_tracks_cache_sig = sig
            self._promoted_tracks_cached = fallback
            return fallback
        try:
            from src.polymarket_research.holistic_strategy_governance import _apply_auto_grad_overlay_dict

            base_d = json.loads(cfg_p.read_text(encoding="utf-8"))
            if not isinstance(base_d, dict):
                return cached if cached is not None else fallback
            ov_d: Optional[Dict[str, Any]] = None
            if o_st is not None and ov_p is not None:
                loaded_ov = json.loads(ov_p.read_text(encoding="utf-8"))
                if isinstance(loaded_ov, dict):
                    ov_d = loaded_ov
            merged = _apply_auto_grad_overlay_dict(base_d, ov_d) if isinstance(ov_d, dict) else base_d
            rb = merged.get("riskless_boxes")
            if isinstance(rb, Mapping):
                if rb.get("enable_barbell_graduated_live") is False:
                    res: FrozenSet[str] = frozenset()
                elif isinstance(rb.get("barbell_graduated_tracks"), list):
                    res = frozenset(
                        str(t).strip()
                        for t in rb["barbell_graduated_tracks"]
                        if str(t).strip() and not self._is_track_paused(str(t).strip())
                    )
                else:
                    res = fallback
            else:
                res = fallback
            self._promoted_tracks_cache_sig = sig
            self._promoted_tracks_cached = res
            return res
        except Exception:
            return cached if cached is not None else fallback

    def _record_live_fair_prob(self, market_id: str, p_yes: float, now_ts: float, track_id: str) -> None:
        """
        PCL-069: Records live evaluated `p_yes` for `barbell_live_fair_probs.json` so
        `graduated_tournament_live_executor.py` always gets refreshed `p_curr` for Bellman EV
        profit-taking & negative-EV salvage exits even when a market stops emitting BUY signals!
        """
        mid = str(market_id or "").strip()
        if not mid:
            return
        py = sf(p_yes, -1.0)
        if not (0.0 <= py <= 1.0):
            return
        py_c = round(max(0.0005, min(0.9995, py)), 5)
        ts_c = round(float(now_ts), 3)
        tid_s = str(track_id or "")
        cache = getattr(self, "_live_fair_probs_cache", None)
        if not isinstance(cache, dict):
            cache = {}
            self._live_fair_probs_cache = cache
        # PCL-080: Always retain per-track fair probability so cross-track evaluations
        # (e.g. T4B/T7F vs T4C on the same crypto strike) never overwrite each other's exit model!
        if tid_s:
            by_track = getattr(self, "_live_fair_probs_by_track", None)
            if not isinstance(by_track, dict):
                by_track = {}
                self._live_fair_probs_by_track = by_track
            tmap = by_track.get(mid)
            if not isinstance(tmap, dict):
                tmap = {}
                by_track[mid] = tmap
            tmap[tid_s] = {"p_yes": py_c, "ts": ts_c}
        prev = cache.get(mid)
        if isinstance(prev, Mapping):
            prom_tracks = self._active_promoted_live_tracks()
            prev_prom = str(prev.get("track_id") or "") in prom_tracks
            new_prom = tid_s in prom_tracks
            if prev_prom and not new_prom and (ts_c - sf(prev.get("ts"), 0.0)) < 120.0:
                return
        cache[mid] = {"p_yes": py_c, "ts": ts_c, "track_id": tid_s}

    @staticmethod
    def _extract_live_state_ids_and_tokens(
        raw_coll: Any,
        *,
        token_cap: int = 128,
        prioritized_key_prefixes: Tuple[str, ...] = (),
    ) -> Tuple[FrozenSet[str], Tuple[str, ...]]:
        if isinstance(raw_coll, Mapping):
            entries = list(raw_coll.items())
            if prioritized_key_prefixes:
                entries.sort(
                    key=lambda kv: (
                        0
                        if (
                            any(str(kv[0]).startswith(px) for px in prioritized_key_prefixes)
                            or (
                                isinstance(kv[1], Mapping)
                                and str(kv[1].get("box_type") or "").strip().upper() == "GRADUATED_TOURNAMENT"
                            )
                        )
                        else 1
                    )
                )
            items = [v for _, v in entries]
        elif isinstance(raw_coll, list):
            items = list(raw_coll)
        else:
            items = []
        mids: Set[str] = set()
        toks: List[str] = []
        seen_t: Set[str] = set()
        for pos in items[:128]:
            if not isinstance(pos, Mapping):
                continue
            mid = str(pos.get("market_id") or "").strip()
            if mid:
                mids.add(mid)
            for tk_k in ("token_id", "target_token", "yes_token", "no_token"):
                tv = str(pos.get(tk_k) or "").strip()
                if tv and tv not in seen_t and len(toks) < token_cap:
                    seen_t.add(tv)
                    toks.append(tv)
        return (frozenset(mids), tuple(toks))

    def _load_live_harvester_state_ids(
        self,
    ) -> Tuple[FrozenSet[str], Tuple[str, ...], FrozenSet[str], Tuple[str, ...]]:
        """
        PCL-099 / PCL-101: Strictly read-only, single-read `(mtime_ns, size, ino)`-memoized reader
        extracting BOTH held `active_positions` AND working `pending_entry_intents` (`GTRN_Q_*` BUY
        maker quotes) from `live_harvester_state.json`. Disabled in isolated temp-dir unit tests
        unless `live_state_path` is explicitly supplied. Zero credentials, zero writes.
        """
        default_val: Tuple[FrozenSet[str], Tuple[str, ...], FrozenSet[str], Tuple[str, ...]] = (
            frozenset(),
            (),
            frozenset(),
            (),
        )
        sp = getattr(self, "_live_state_path", None)
        if sp is None:
            return default_val
        try:
            st = sp.stat()
            sig = (int(st.st_mtime_ns), int(st.st_size), int(st.st_ino))
        except OSError:
            self._live_open_cache_sig = (-1, -1, -1)
            self._live_open_cache_val = default_val
            return default_val
        if sig == getattr(self, "_live_open_cache_sig", (-1, -1, -1)):
            prev_cached = getattr(self, "_live_open_cache_val", default_val)
            if isinstance(prev_cached, tuple) and len(prev_cached) == 4:
                return prev_cached
        try:
            doc = json.loads(sp.read_text(encoding="utf-8"))
        except Exception:
            prev_cached = getattr(self, "_live_open_cache_val", default_val)
            return prev_cached if (isinstance(prev_cached, tuple) and len(prev_cached) == 4) else default_val
        if not isinstance(doc, Mapping):
            self._live_open_cache_sig = sig
            self._live_open_cache_val = default_val
            return default_val
        open_mids, open_toks = self._extract_live_state_ids_and_tokens(
            doc.get("active_positions"),
            token_cap=128,
        )
        quote_mids, quote_toks = self._extract_live_state_ids_and_tokens(
            doc.get("pending_entry_intents"),
            token_cap=128,
            prioritized_key_prefixes=("GTRN_Q_",),
        )
        res_val = (open_mids, open_toks, quote_mids, quote_toks)
        self._live_open_cache_sig = sig
        self._live_open_cache_val = res_val
        return res_val

    def _load_live_open_market_and_token_ids(self) -> Tuple[FrozenSet[str], Tuple[str, ...]]:
        """
        PCL-099: Backward-compatible reader returning ONLY active held positions (`active_positions`)
        so in-play Bellman fair-prob exemptions NEVER treat un-filled pregame working quotes as open holdings.
        """
        open_mids, open_toks, _, _ = self._load_live_harvester_state_ids()
        return (open_mids, open_toks)

    def _load_live_open_and_quoted_market_and_token_ids(
        self,
    ) -> Tuple[FrozenSet[str], FrozenSet[str], Tuple[str, ...]]:
        """
        PCL-101: Return `(open_mids, quote_mids, combined_unique_tokens)` across both `active_positions`
        and `pending_entry_intents` (`GTRN_Q_*`) so resting maker quotes never get dropped or TTL-starved.
        """
        open_mids, open_toks, quote_mids, quote_toks = self._load_live_harvester_state_ids()
        combined = tuple(dict.fromkeys(list(open_toks) + list(quote_toks)))[:200]
        return (open_mids, quote_mids, combined)

    def _persist_live_fair_probs(self, now_ts: float) -> None:
        """
        PCL-069 / PCL-080 / PCL-099: Atomically persists `self.out_dir / "barbell_live_fair_probs.json"`
        (strictly inside Zero-Trust sandbox!), capped to <= 500 evaluated markets and < 80 KB.
        Preserves exact `{"p_yes", "ts", "track_id"}` entry schema inside `"markets"` and attaches
        compact top-level `"markets_by_track"` ONLY for markets with `>= 2` fresh distinct tracks.
        """
        cache = getattr(self, "_live_fair_probs_cache", None)
        if not isinstance(cache, dict):
            cache = {}
            self._live_fair_probs_cache = cache
        cutoff = float(now_ts) - 360.0
        fresh = {
            mid: rec
            for mid, rec in cache.items()
            if isinstance(rec, Mapping) and sf(rec.get("ts"), 0.0) >= cutoff
        }
        prom_tracks = self._active_promoted_live_tracks()
        _live_open_fp, _live_quote_fp, _ = self._load_live_open_and_quoted_market_and_token_ids()
        live_open_mids = _live_open_fp | _live_quote_fp
        # Prioritize active live open + quoted positions, then promoted live tracks, then newest timestamps (cap <= 500)
        ranked = sorted(
            fresh.items(),
            key=lambda kv: (
                0 if kv[0] in live_open_mids else 1,
                0 if str(kv[1].get("track_id") or "") in prom_tracks else 1,
                -sf(kv[1].get("ts"), 0.0),
                kv[0],
            ),
        )[:500]
        capped: Dict[str, Dict[str, Any]] = {k: dict(v) for k, v in ranked}
        self._live_fair_probs_cache = capped
        raw_bt = getattr(self, "_live_fair_probs_by_track", None)
        kept_bt_full: Dict[str, Dict[str, Dict[str, Any]]] = {}
        emit_bt: Dict[str, Dict[str, Dict[str, Any]]] = {}
        if isinstance(raw_bt, Mapping):
            for mid_k in capped:
                tmap_raw = raw_bt.get(mid_k)
                if not isinstance(tmap_raw, Mapping):
                    continue
                tmap_fresh = {
                    str(tk): {"p_yes": sf(tv.get("p_yes"), 0.0), "ts": sf(tv.get("ts"), 0.0)}
                    for tk, tv in tmap_raw.items()
                    if tk and isinstance(tv, Mapping) and sf(tv.get("ts"), 0.0) >= cutoff and 0.0 < sf(tv.get("p_yes"), -1.0) < 1.0
                }
                if tmap_fresh:
                    kept_bt_full[mid_k] = tmap_fresh
                    if len(tmap_fresh) >= 2:
                        emit_bt[mid_k] = dict(tmap_fresh)
        self._live_fair_probs_by_track = kept_bt_full

        def _build_fp_payload() -> Dict[str, Any]:
            pl: Dict[str, Any] = {"updated_ts": round(float(now_ts), 3), "markets": capped}
            if emit_bt:
                pl["markets_by_track"] = emit_bt
            return pl

        raw_txt = json.dumps(_build_fp_payload(), separators=(",", ":"), sort_keys=True) + "\n"
        # Hard size safety guard (< 80 KB): first prune unpromoted tracks from multi-track side map
        if len(raw_txt.encode("utf-8")) >= 80000 and emit_bt:
            pruned_bt: Dict[str, Dict[str, Dict[str, Any]]] = {}
            for mid_k, tmap_v in emit_bt.items():
                prom_only = {tk: tv for tk, tv in tmap_v.items() if tk in prom_tracks}
                if prom_only:
                    pruned_bt[mid_k] = prom_only
            emit_bt = pruned_bt
            raw_txt = json.dumps(_build_fp_payload(), separators=(",", ":"), sort_keys=True) + "\n"
        while len(raw_txt.encode("utf-8")) >= 80000 and len(capped) > 50:
            drop_n = max(1, len(capped) // 10)
            keys_tail = list(capped.keys())[-drop_n:]
            for dk in keys_tail:
                capped.pop(dk, None)
                emit_bt.pop(dk, None)
            raw_txt = json.dumps(_build_fp_payload(), separators=(",", ":"), sort_keys=True) + "\n"
        try:
            _atomic_write_text(self.fair_probs_path, raw_txt, self.out_dir)
        except Exception:
            pass

    def _emit_live_graduated_signal(self, track_id: str, payload: Mapping[str, Any], now_ts: float) -> None:
        """
        Writes a read-only candidate signal into `data/barbell_shadow_arena/live_graduated_signals.jsonl`.
        PCL-069: Prioritizes promoted live tracks (`PROMOTED_LIVE_BARBELL_TRACKS`) at the newest tail
        and caps unpromoted shadow tracks (`<= 8` per track, `<= 60` total) so `T5D`/`T5F` can NEVER
        crowd out live signals!
        """
        _live_emit_exempt = ("S2_NEGRISK_PRESPLIT_YES",)
        if self._is_track_paused(track_id) or (
            track_id not in BARBELL_TRACK_TO_LIVE_SLEEVE and track_id not in _live_emit_exempt
        ):
            return
        # Record fair prob into sidecar as universal safety net whenever a live signal fires.
        # Guard (CLI-vs-METAR Oracle Basis): Never publish unshifted Kalshi `KXHIGH*` (NWS CLI
        # 1-min ASOS max) probabilities into `barbell_live_fair_probs.json` for `T5B` weather
        # (even D+1+ markets) — Polymarket hourly `:53` METAR prices sit systematically cooler,
        # so unshifted CLI fair probs corrupt Bellman EV / NEG_EV_SALVAGE exit checks.
        _pm_sig = sf(payload.get("p_side_model"), -1.0)
        _mid_sig = str(payload.get("market_id") or "")
        _sd_sig = str(payload.get("side") or "YES").upper()
        _is_kalshi_cli_wx_sig = bool(
            track_id in ("T5B_KALSHI_MACRO_AND_MAKER_ORACLE", "T4H_KALSHI_ORACLE_LAG")
            and (
                str(payload.get("category") or "").strip().lower() == "weather"
                or "KXHIGH" in str(payload.get("factor_key") or "").upper()
                or "KXHIGH" in str(payload.get("kalshi_ticker") or "").upper()
                or str(payload.get("sub_engine") or "").strip().upper().startswith("WEATHER")
            )
        )
        # PCL-080: Preserve same-cycle neutral `mult=1.0` Breeden-Litzenberger `T4C` fair prob
        # rather than overwriting it with asymmetric `±5%`-vol worst-case `p_cons` on signal cycles.
        _skip_t4c_pcons_overwrite = False
        if track_id == "T4C_MIDRANGE_DERIBIT_IV_SKEW" and _mid_sig:
            _bt_map = getattr(self, "_live_fair_probs_by_track", None)
            _prev_t4c = (_bt_map.get(_mid_sig) or {}).get(track_id) if isinstance(_bt_map, Mapping) else None
            if isinstance(_prev_t4c, Mapping) and abs(float(now_ts) - sf(_prev_t4c.get("ts"), -1e9)) <= 1.0:
                _skip_t4c_pcons_overwrite = True
        if _mid_sig and 0.0 < _pm_sig < 1.0 and not _is_kalshi_cli_wx_sig and not _skip_t4c_pcons_overwrite:
            self._record_live_fair_prob(_mid_sig, _pm_sig if _sd_sig == "YES" else (1.0 - _pm_sig), now_ts, track_id)

        sig_p = self.out_dir / "live_graduated_signals.jsonl"
        assert_safe_output_path(sig_p, self.out_dir)
        rec = dict(payload)
        rec["source"] = "BARBELL"
        rec["track_id"] = track_id
        rec["emitted_ts"] = round(float(now_ts), 3)
        rec.setdefault("ttl_sec", 150.0)
        try:
            sig_p.parent.mkdir(parents=True, exist_ok=True)
            existing = sig_p.read_text(encoding="utf-8", errors="ignore").splitlines() if sig_p.exists() else []
            sig_id = str(rec.get("signal_id") or "")
            if sig_id:
                for tail_line in existing:
                    if f'"signal_id": "{sig_id}"' in tail_line or f'"signal_id":"{sig_id}"' in tail_line:
                        try:
                            _prev_rec = json.loads(tail_line)
                            _prev_ets = sf(_prev_rec.get("emitted_ts"), float(now_ts))
                        except Exception:
                            _prev_ets = float(now_ts)
                        if (float(now_ts) - _prev_ets) < 10.0:
                            return
            # PCL-071: Deduplicate by `(track_id, market_id)` so when a track flips sides (`NO -> YES`),
            # the new signal cleanly replaces the stale opposite-side record instead of causing 0.8s cancel churn!
            dedup_key = (
                str(rec.get("track_id") or ""),
                str(rec.get("market_id") or ""),
            )
            parsed_rows: List[Tuple[str, str]] = []  # (track_id, json_line)
            for ln in existing:
                if not ln.strip():
                    continue
                try:
                    prev = json.loads(ln)
                    p_tid = str(prev.get("track_id") or "")
                    if dedup_key[0] and dedup_key[1] and (
                        p_tid,
                        str(prev.get("market_id") or ""),
                    ) == dedup_key:
                        continue
                    parsed_rows.append((p_tid, ln))
                except Exception:
                    continue
            parsed_rows.append((track_id, json.dumps(rec, sort_keys=True)))

            # Partition promoted live tracks vs unpromoted shadow tracks; cap each unpromoted track <= 8!
            prom_tracks_sig = self._active_promoted_live_tracks()
            promoted_lines: List[str] = []
            unpromoted_by_tid: Dict[str, List[str]] = {}
            unpromoted_order: List[Tuple[str, str]] = []
            for p_tid, ln_s in parsed_rows:
                if p_tid in prom_tracks_sig:
                    promoted_lines.append(ln_s)
                else:
                    unpromoted_by_tid.setdefault(p_tid, []).append(ln_s)
                    unpromoted_order.append((p_tid, ln_s))
            keep_set_by_tid = {k: set(v[-8:]) for k, v in unpromoted_by_tid.items()}
            unpromoted_kept = [ln_s for p_tid, ln_s in unpromoted_order if ln_s in keep_set_by_tid.get(p_tid, ())]
            # Keep unpromoted capped <= 60 BEFORE promoted <= 540 so promoted tracks ALWAYS sit at newest tail!
            trimmed = unpromoted_kept[-60:] + promoted_lines[-540:]
            tmp_p = sig_p.with_suffix(".jsonl.tmp")
            tmp_p.write_text("\n".join(trimmed) + "\n", encoding="utf-8")
            os.replace(tmp_p, sig_p)
        except Exception:
            pass

    def _peek_price_delta_5m(self, token_id: str, mid: float) -> float:
        """Non-mutating 5m price delta peek (safe to call before `_open_shadow_position`)."""
        prev = self._price_hist.get(token_id)
        if prev is None:
            return 0.0
        return mid - prev[1]

    def _t2b_taker_allowed(
        self,
        g: Mapping[str, Any],
        cand: Mapping[str, Any],
        tok: str,
        bk: L2BookSnapshot,
        eval_ts: float,
    ) -> Tuple[bool, str]:
        """
        PCL-052: Hard-gates `T2B` `PREGAME_HOLD_TAKER` so stale un-timestamped ESPN/DraftKings odds
        cannot take into adverse Polymarket repricing. Allows taker entry ONLY when either:
          1. The game carries a verified fresh sharp-book quote timestamp (`<= 60s` old, non-DraftKings/ESPN), OR
          2. Polymarket book confirms non-adverse flow (`obi >= -0.20`, `recent_price_delta_5m >= -0.01`,
             and `evaluate_flow_toxicity_veto_flag` is clean).
        """
        if "TAKER" not in str(cand.get("execution_mode") or "").upper():
            return True, "MAKER"
        sharp_q_ts = sf(g.get("sharp_quote_ts"), 0.0)
        sharp_src = str(g.get("sharp_provider") or "").strip().lower()
        if sharp_q_ts > 0.0 and 0.0 <= (eval_ts - sharp_q_ts) <= 60.0 and sharp_src not in ("draftkings", "espn"):
            return True, "VERIFIED_SHARP_TS"
        obi_v = sf(cand.get("obi"), bk.top_k_obi())
        dp5m_v = self._peek_price_delta_5m(tok, bk.midpoint)
        veto_f, veto_r = evaluate_flow_toxicity_veto_flag(
            side=str(cand.get("side") or "YES"),
            obi=obi_v,
            recent_price_delta_5m=dp5m_v,
        )
        if veto_f or obi_v < -0.20 or dp5m_v < -0.01:
            return False, f"T2B_ADVERSE_TAKER_VETO(obi={obi_v:.2f},dp5m={dp5m_v:+.3f},{veto_r})"
        return True, "PM_NON_ADVERSE_OK"

    def _update_price_delta_5m(self, token_id: str, mid: float, now_ts: float) -> float:
        prev = self._price_hist.get(token_id)
        if prev is None:
            self._price_hist[token_id] = (now_ts, mid)
            if len(self._price_hist) > 600:
                self._price_hist.pop(next(iter(self._price_hist)))
            return 0.0
        age = now_ts - prev[0]
        dp = mid - prev[1]
        if age >= 300.0:
            self._price_hist[token_id] = (now_ts, mid)
        return dp

    def _get_price_delta_5m_if_ready(
        self,
        token_id: str,
        mid: float,
        now_ts: float,
        *,
        min_age_sec: float = 180.0,
    ) -> Optional[float]:
        """
        PCL-051: Causal 5-minute trend helper for `T4I_CLOSING_HOUR_DRIFT` that returns `None`
        on cold first sight (`age < min_age_sec`), preventing cold-start `0.0` false passes!
        """
        prev = self._price_hist.get(token_id)
        if prev is None:
            self._price_hist[token_id] = (now_ts, mid)
            if len(self._price_hist) > 600:
                self._price_hist.pop(next(iter(self._price_hist)))
            return None
        age = now_ts - prev[0]
        if age < float(min_age_sec):
            return None
        dp = mid - prev[1]
        if age >= 300.0:
            self._price_hist[token_id] = (now_ts, mid)
        return dp

    def _update_sibling_mid_history(self, token_id: str, mid: float, now_ts: float) -> Optional[Tuple[float, float]]:
        """
        Rolling 10–20 minute midpoint reference for `T3C_SIBLING_LIQUIDITY_VACUUM`.
        Returns `(prev_mid, mid_now - prev_mid)` once anchor age >= 120s, rolling anchor after 900s.
        """
        prev = self._sibling_mid_hist.get(token_id)
        if prev is None:
            self._sibling_mid_hist[token_id] = (now_ts, mid)
            if len(self._sibling_mid_hist) > 1200:
                self._sibling_mid_hist.pop(next(iter(self._sibling_mid_hist)))
            return None
        age = now_ts - prev[0]
        if age < 120.0:
            return None
        prev_mid = prev[1]
        delta = mid - prev_mid
        if age >= 900.0:
            self._sibling_mid_hist[token_id] = (now_ts, mid)
        return prev_mid, delta

    def _is_track_paused(self, track_id: str) -> bool:
        return str(track_id) in self.paused_tracks

    def _is_subengine_paused(self, sub_engine: Any) -> bool:
        return str(sub_engine or "").strip().upper() in self.paused_subengines

    def _resolve_candidate_end_ts_and_tte_days(
        self,
        cand: Mapping[str, Any],
        now_ts: float,
    ) -> Tuple[float, float]:
        end_ts = sf(cand.get("end_ts"), 0.0)
        if end_ts <= 0.0:
            mid = str(cand.get("market_id") or "")
            meta = (self._cycle_meta_by_mid or {}).get(mid) if mid else None
            if isinstance(meta, Mapping):
                end_ts = parse_iso_ts(meta.get("endDate") or meta.get("_event_endDate"))
        tte_d = sf(cand.get("tte_days"), 0.0)
        if end_ts > 0.0 and now_ts > 0.0:
            tte_from_end = max(0.0, (end_ts - float(now_ts)) / 86400.0)
            if tte_d <= 0.0:
                tte_d = tte_from_end
        return end_ts, tte_d

    def _candidate_policy_block_reason(
        self,
        track_id: str,
        cand: Mapping[str, Any],
        *,
        now_ts: float = 0.0,
    ) -> Optional[str]:
        """Unified PCL-086 gate across shadow quotes, shadow fills, and live signal emission."""
        if self._is_track_paused(track_id):
            return "TRACK_PAUSED"
        sub_u = str(cand.get("sub_engine") or "").strip().upper()
        if sub_u and sub_u in self.paused_subengines:
            return f"SUBENGINE_PAUSED:{sub_u}"
        if str(track_id) == "T5B_KALSHI_MACRO_AND_MAKER_ORACLE":
            if "MACRO" in sub_u:
                end_eff, tte_eff = self._resolve_candidate_end_ts_and_tte_days(cand, now_ts)
                if self.fail_closed_missing_macro_tte and end_eff <= 0.0 and sf(cand.get("tte_days"), 0.0) <= 0.0:
                    return "MACRO_TTE_MISSING"
                if tte_eff > self.max_t5b_macro_tte_days + 1e-9:
                    return "MACRO_TTE_CAP"
            if (
                sub_u == "KALSHI_SPORTS_0FEE_MAKER"
                and self.min_t5b_sports_maker_edge_bps > 0.0
                and sf(cand.get("edge_bps"), 0.0) < self.min_t5b_sports_maker_edge_bps - 1e-9
            ):
                return "SPORTS_THIN_EDGE_BELOW_250BPS"
        return None

    def _post_maker_shadow_quote(
        self,
        track_id: str,
        quote_key: str,
        cand: Dict[str, Any],
        token_id: str,
        now_ts: float,
        *,
        max_resting: int = 15,
    ) -> bool:
        """Queues a `0%`-fee `POST_ONLY_MAKER` resting shadow quote (deduped by market & cluster)."""
        if self._candidate_policy_block_reason(track_id, cand, now_ts=now_ts) is not None:
            return False
        tr = self.state["tracks"].get(track_id)
        if not isinstance(tr, dict):
            return False
        mid = str(cand.get("market_id") or "")
        cid_c = str(cand.get("cluster_id") or "")
        if (
            quote_key in tr["resting_quotes"]
            or len(tr["resting_quotes"]) >= max_resting
            or (mid and mid in _open_market_ids(tr))
            or any(c.get("market_id") == mid for c in tr["closed_trades"][-200:])
        ):
            return False
        if cid_c and (
            any(str(op.get("cluster_id") or "") == cid_c for op in tr["open_positions"].values())
            or any(str(rq.get("cluster_id") or "") == cid_c for rq in tr["resting_quotes"].values())
        ):
            return False
        q_rec = dict(cand)
        q_rec["token_id"] = str(token_id)
        q_rec["opened_ts"] = float(now_ts)
        tr["resting_quotes"][quote_key] = q_rec
        return True

    def _open_shadow_position(
        self,
        track_id: str,
        pos_key: str,
        cand: Dict[str, Any],
        token_id: str,
        mid_now: float,
        now_ts: float,
    ) -> bool:
        if self._candidate_policy_block_reason(track_id, cand, now_ts=now_ts) is not None:
            return False
        tr = self.state["tracks"][track_id]
        if pos_key in tr["open_positions"]:
            return False
        cand_mids: Set[str] = set()
        if cand.get("market_id"):
            cand_mids.add(str(cand["market_id"]))
        for _lg_c in (cand.get("legs") or ()):
            if isinstance(_lg_c, Mapping) and _lg_c.get("market_id"):
                cand_mids.add(str(_lg_c["market_id"]))
        if cand_mids & _open_market_ids(tr):
            return False
        # PCL-044/049/050: Cap per-cluster concentration so 25 open slots diversify across independent clusters!
        _cid_op = str(cand.get("cluster_id") or "")
        _single_cluster_prefixes = (
            "LADDER:", "PARITY:", "CONVEX:", "FLB_NR:", "VACUUM:",
            "HFAV:", "LIVE_WP:", "ESPORTS_BO3:", "DRIFT:",
            "SMFLOW:", "SPCURVE:", "CTREE:", "SPILL:", "BEHAV:",
            "SOCCER_DC:", "ML_SPR:", "R0_",
        )
        _pair_cluster_prefixes = (
            "WX_ENS:", "METAR:", "DER_SKEW:", "KALSHI:", "KMKR:",
            "ORNN:", "FEDCONV:", "REFL:", "BAR_SURF:", "ORNN_SURF:",
        )
        if _cid_op.startswith(_single_cluster_prefixes) and any(
            str(op.get("cluster_id") or "") == _cid_op for op in tr["open_positions"].values()
        ):
            return False
        if _cid_op.startswith(_pair_cluster_prefixes) and sum(
            1 for op in tr["open_positions"].values() if str(op.get("cluster_id") or "") == _cid_op
        ) >= 2:
            return False
        # PCL-051 / PCL-073: For mutually exclusive partitions (`COUNT:` / `ACCUM:` / `SPLINE:`), allow AT MOST 1 open YES
        # position per event cluster (stacking 3 mutually exclusive YES brackets guarantees 2 losses!)
        # while still permitting up to 2 non-overlapping NO tail locks per cluster.
        if _cid_op.startswith(("COUNT:", "ACCUM:", "SPLINE:")):
            _cand_side = str(cand.get("side") or "").upper()
            _same_cid_side = sum(
                1 for op in tr["open_positions"].values()
                if str(op.get("cluster_id") or "") == _cid_op
                and str(op.get("side") or "").upper() == _cand_side
            )
            if (_cand_side == "YES" and _same_cid_side >= 1) or (_cand_side == "NO" and _same_cid_side >= 2):
                return False
        if len(tr["open_positions"]) >= 25:
            return False
        # Avoid duplicate settled cluster in same track unless different market
        if any(
            str(c.get("market_id") or "") in cand_mids
            or any(str(_lg_cl.get("market_id") or "") in cand_mids for _lg_cl in (c.get("legs") or ()) if isinstance(_lg_cl, Mapping))
            for c in tr["closed_trades"][-200:]
        ):
            return False

        dp5m = self._update_price_delta_5m(token_id, mid_now, now_ts)
        veto_flag, veto_rsn = evaluate_flow_toxicity_veto_flag(
            side=str(cand.get("side") or "YES"),
            obi=sf(cand.get("obi")),
            recent_price_delta_5m=dp5m,
        )
        pos = dict(cand)
        _end_res, _tte_res = self._resolve_candidate_end_ts_and_tte_days(cand, now_ts)
        if _end_res > 0.0 and not pos.get("end_ts"):
            pos["end_ts"] = round(_end_res, 3)
        if _tte_res > 0.0 and not pos.get("tte_days"):
            pos["tte_days"] = round(_tte_res, 3)
        pos["pos_key"] = pos_key
        pos["token_id"] = token_id
        pos["opened_ts"] = now_ts
        pos["opened_utc"] = _utc_iso(now_ts)
        pos["veto_flagged"] = veto_flag
        pos["veto_reason"] = veto_rsn
        tr["open_positions"][pos_key] = pos
        tr["signals_seen"] = int(tr.get("signals_seen", 0)) + 1
        if veto_flag:
            tr["veto_flagged_signals"] = int(tr.get("veto_flagged_signals", 0)) + 1
        self._record_event({"event": "OPEN", "ts": round(now_ts, 2), "utc": _utc_iso(now_ts), **pos})
        return True

    def _settle_open_positions(self, now_ts: float, market_meta_cache: Mapping[str, Mapping[str, Any]]) -> int:
        """Resolves settled `HOLD_TO_SETTLEMENT` positions via Gamma resolution metadata."""
        settled_cnt = 0
        # Collect unique market IDs across open positions (including multi-leg R0 boxes)
        open_mids: Set[str] = set()
        for tid in TRACK_IDS:
            for pos in self.state["tracks"][tid]["open_positions"].values():
                mid = str(pos.get("market_id") or "")
                if mid:
                    open_mids.add(mid)
                for _lg_om in (pos.get("legs") or ()):
                    if isinstance(_lg_om, Mapping) and _lg_om.get("market_id"):
                        open_mids.add(str(_lg_om["market_id"]))

        fetched_meta: Dict[str, Mapping[str, Any]] = dict(market_meta_cache)
        # Only markets missing from the live cache count against the per-cycle fetch budget, and the
        # window rotates by cycle so > budget open positions can never be starved of settlement.
        pending_mids = sorted(m for m in open_mids if m not in fetched_meta)
        budget = 30
        if len(pending_mids) > budget:
            off = (int(self.state.get("cycle_count", 0)) * budget) % len(pending_mids)
            pending_mids = (pending_mids[off:] + pending_mids[:off])[:budget]
        for mid in pending_mids:
            if mid in fetched_meta:
                continue
            try:
                doc = _http_json(f"https://gamma-api.polymarket.com/markets/{mid}", timeout=6.0)
                if isinstance(doc, Mapping):
                    fetched_meta[mid] = doc
            except Exception:
                continue

        for tid in TRACK_IDS:
            tr = self.state["tracks"][tid]
            for pk in list(tr["open_positions"].keys()):
                pos = tr["open_positions"][pk]
                mid = str(pos.get("market_id") or "")
                # Special handling for S3 IPO (`6h` exit via mergePositions)
                if tid == "S3_IPO_ANCHORED_FIRST_PRICER":
                    held_h = (now_ts - sf(pos.get("opened_ts"), now_ts)) / 3600.0
                    if held_h >= 6.0:
                        gross_rew = sf(pos.get("est_calib_daily_usd")) * (held_h / 24.0)
                        # Enforce Polymarket $1.00/mkt/day payout cliff
                        realized = gross_rew if gross_rew >= 1.0 else 0.0
                        rec = dict(pos)
                        rec["closed_ts"] = now_ts
                        rec["closed_utc"] = _utc_iso(now_ts)
                        rec["exit_reason"] = "IPO_6H_MERGE_EXIT" if realized > 0 else "BELOW_1USD_CLIFF"
                        rec["realized_pnl_usd"] = round(realized, 4)
                        rec["realized_pnl_15x_usd"] = round(realized * 0.85, 4)
                        tr["closed_trades"].append(rec)
                        del tr["open_positions"][pk]
                        self._record_event({"event": "CLOSE", "ts": round(now_ts, 2), **rec})
                        settled_cnt += 1
                    continue

                # Multi-Leg Pure-R0 Box Settlement (`R0_01`..`R0_26`, `R0_32`):
                # Settles atomically once EVERY leg resolves (non-disputed) on Gamma so `1.0 + 0.0 = $1.00`
                # box payoffs (and `1.0 + 1.0 = $2.00` corridor double-wins) are graded accurately at the box level!
                if str(pos.get("r0_structure") or "") == "MULTI_LEG_BOX" and isinstance(pos.get("legs"), list) and pos["legs"]:
                    leg_payouts: List[float] = []
                    all_legs_ready = True
                    for _lg_s in pos["legs"]:
                        _lmid = str(_lg_s.get("market_id") or "")
                        _gm_l = fetched_meta.get(_lmid)
                        if not isinstance(_gm_l, Mapping):
                            all_legs_ready = False
                            break
                        _uma_l = str(_gm_l.get("umaResolutionStatus") or "").strip().lower()
                        if _uma_l == "disputed":
                            all_legs_ready = False
                            break
                        if not (_gm_l.get("closed") is True or _uma_l == "resolved"):
                            all_legs_ready = False
                            break
                        _prices_l = [sf(x, -1.0) for x in _parse_json_list_field(_gm_l.get("outcomePrices"))]
                        _outs_l = [str(x).strip().lower() for x in _parse_json_list_field(_gm_l.get("outcomes"))]
                        if len(_prices_l) < 2:
                            all_legs_ready = False
                            break
                        _y_idx = 1 if (len(_outs_l) >= 2 and _outs_l[0] == "no" and _outs_l[1] == "yes") else 0
                        _p_yl, _p_nl = _prices_l[_y_idx], _prices_l[1 - _y_idx]
                        if max(_p_yl, _p_nl) < 0.45:
                            all_legs_ready = False
                            break
                        _side_l = str(_lg_s.get("side") or "YES").upper()
                        if abs(_p_yl - 0.5) <= 0.05 and abs(_p_nl - 0.5) <= 0.05:
                            leg_payouts.append(0.5)
                        else:
                            leg_payouts.append(1.0 if ((_side_l == "YES" and _p_yl >= 0.95) or (_side_l == "NO" and _p_nl >= 0.95)) else 0.0)
                    if not all_legs_ready:
                        continue
                    box_payout = sum(leg_payouts)
                    shares_b = sf(pos.get("shares"))
                    spent_b = sf(pos.get("notional_usd"))
                    eff_15x_b = sf(pos.get("entry_px_15x"), sf(pos.get("entry_px"), 0.985))
                    shares_15x_b = spent_b / max(1e-6, eff_15x_b)
                    pnl_b = round(shares_b * box_payout - spent_b, 4)
                    pnl_15x_b = round(shares_15x_b * box_payout - spent_b, 4)
                    rec_b = dict(pos)
                    rec_b["closed_ts"] = now_ts
                    rec_b["closed_utc"] = _utc_iso(now_ts)
                    rec_b["leg_payouts"] = [round(lp, 4) for lp in leg_payouts]
                    rec_b["box_payout_per_share"] = round(box_payout, 4)
                    rec_b["outcome"] = 1.0 if box_payout >= 0.99 else (0.5 if abs(box_payout - 0.5) <= 0.05 else 0.0)
                    rec_b["exit_reason"] = (
                        "SETTLED_R0_CORRIDOR_DOUBLE_WIN"
                        if box_payout >= 1.90
                        else ("SETTLED_R0_BOX" if box_payout >= 0.99 else "SETTLED_R0_ANOMALY")
                    )
                    rec_b["realized_pnl_usd"] = pnl_b
                    rec_b["realized_pnl_15x_usd"] = pnl_15x_b
                    tr["closed_trades"].append(rec_b)
                    del tr["open_positions"][pk]
                    self._record_event({"event": "SETTLE", "ts": round(now_ts, 2), **rec_b})
                    settled_cnt += 1
                    continue

                gm = fetched_meta.get(mid)
                if not isinstance(gm, Mapping):
                    continue
                if not (gm.get("closed") is True or str(gm.get("umaResolutionStatus") or "").lower() == "resolved"):
                    continue
                prices = [sf(x, -1.0) for x in _parse_json_list_field(gm.get("outcomePrices"))]
                outs = [str(x).strip().lower() for x in _parse_json_list_field(gm.get("outcomes"))]
                if len(prices) < 2:
                    continue
                yes_idx = 1 if (len(outs) >= 2 and outs[0] == "no" and outs[1] == "yes") else 0
                no_idx = 1 - yes_idx
                p_y, p_n = prices[yes_idx], prices[no_idx]
                if max(p_y, p_n) < 0.45:
                    continue
                # Determine settlement payout (handles 50-50 void cleanly!)
                side = str(pos.get("side") or "YES").upper()
                if abs(p_y - 0.5) <= 0.05 and abs(p_n - 0.5) <= 0.05:
                    payout = 0.5
                    outcome_bin = 0.5
                else:
                    payout = 1.0 if ((side == "YES" and p_y >= 0.95) or (side == "NO" and p_n >= 0.95)) else 0.0
                    outcome_bin = payout
                shares = sf(pos.get("shares"))
                spent = sf(pos.get("notional_usd"))
                eff_15x = sf(pos.get("entry_px_15x"), sf(pos.get("entry_px"), 0.5))
                shares_15x = spent / max(1e-6, eff_15x)
                pnl = round(shares * payout - spent, 4)
                pnl_15x = round(shares_15x * payout - spent, 4)
                rec = dict(pos)
                rec["closed_ts"] = now_ts
                rec["closed_utc"] = _utc_iso(now_ts)
                rec["exit_reason"] = "SETTLED_50_50_VOID" if outcome_bin == 0.5 else "SETTLED_BINARY"
                rec["outcome"] = outcome_bin
                rec["realized_pnl_usd"] = pnl
                rec["realized_pnl_15x_usd"] = pnl_15x
                tr["closed_trades"].append(rec)
                del tr["open_positions"][pk]
                self._record_event({"event": "SETTLE", "ts": round(now_ts, 2), **rec})
                settled_cnt += 1
        return settled_cnt

    def _resolve_resting_t2b_fair_prob(
        self,
        q: Mapping[str, Any],
        qk: str,
        *,
        t2b_fair_probs: Optional[Mapping[str, float]] = None,
        espn_games: Sequence[Mapping[str, Any]] = (),
        meta_by_mid: Optional[Mapping[str, Mapping[str, Any]]] = None,
    ) -> Tuple[Optional[float], str]:
        """
        PCL-052: Resolves current ESPN sharp fair probability `p_now` for a resting `T2B` maker quote
        (or returns a cancel reason if the matched game left `PREGAME`).
        """
        mid = str(q.get("market_id") or "")
        side = str(q.get("side") or "YES").upper()
        tid = str(q.get("token_id") or "")
        cid_s = str(q.get("cluster_id") or "")
        espn_eid = str(
            q.get("espn_event_id")
            or (cid_s[6:] if cid_s.startswith("SPORT:") else "")
            or q.get("event_id")
            or ""
        ).strip()

        matched_g: Optional[Mapping[str, Any]] = None
        if espn_eid and espn_games:
            for g in espn_games:
                if str(g.get("event_id") or "") == espn_eid:
                    matched_g = g
                    break
        if matched_g is not None and str(matched_g.get("game_state") or "") != "PREGAME":
            return None, f"GAME_NOT_PREGAME:{matched_g.get('game_state')}"

        if isinstance(t2b_fair_probs, Mapping):
            for k in (qk, f"{mid}:{side}", tid, mid):
                if k and k in t2b_fair_probs and t2b_fair_probs[k] is not None:
                    return float(t2b_fair_probs[k]), ""

        if matched_g is not None and matched_g.get("p_home") is not None:
            m_meta = (meta_by_mid or {}).get(mid) if isinstance(meta_by_mid, Mapping) else None
            outs_raw = (m_meta.get("outcomes") if isinstance(m_meta, Mapping) else None) or q.get("outcomes")
            q_txt = str((m_meta.get("question") if isinstance(m_meta, Mapping) else None) or q.get("question") or "")
            outs = _parse_json_list_field(outs_raw)
            if outs:
                res_sp = resolve_sports_outcome0_sharp_prob(
                    outcomes=outs,
                    question=q_txt,
                    home_short=str(matched_g.get("home_short") or ""),
                    home_name=str(matched_g.get("home_name") or ""),
                    away_short=str(matched_g.get("away_short") or ""),
                    away_name=str(matched_g.get("away_name") or ""),
                    p_home=sf(matched_g["p_home"]),
                    p_away=(sf(matched_g["p_away"]) if matched_g.get("p_away") is not None else None),
                    home_aliases=matched_g.get("home_aliases"),
                    away_aliases=matched_g.get("away_aliases"),
                    three_way=bool(matched_g.get("three_way")),
                )
                if res_sp is not None:
                    p0 = float(res_sp[0])
                    return (p0 if side == "YES" else (1.0 - p0)), ""
            team_q = str(q.get("team") or "").strip()
            if team_q and not bool(matched_g.get("three_way")):
                h_al = list(matched_g.get("home_aliases") or [matched_g.get("home_short") or "", matched_g.get("home_name") or ""])
                a_al = list(matched_g.get("away_aliases") or [matched_g.get("away_short") or "", matched_g.get("away_name") or ""])
                is_h = team_label_matches(team_q, h_al)
                is_a = team_label_matches(team_q, a_al)
                if is_h != is_a:
                    p_team = sf(matched_g["p_home"]) if is_h else (
                        sf(matched_g["p_away"]) if matched_g.get("p_away") is not None else (1.0 - sf(matched_g["p_home"]))
                    )
                    return (p_team if side == "YES" else (1.0 - p_team)), ""
        return None, ""

    def _process_resting_quotes(
        self,
        books: Mapping[str, L2BookSnapshot],
        now_ts: float,
        *,
        t2b_fair_probs: Optional[Mapping[str, float]] = None,
        espn_games: Sequence[Mapping[str, Any]] = (),
        meta_by_mid: Optional[Mapping[str, Mapping[str, Any]]] = None,
    ) -> None:
        """
        Updates FIFO resting maker quotes for:
          - `T2B_SPORTS_SHARP_ANCHOR` (`PREGAME_PASSIVE_MAKER`): cancels immediately if sharp fair
            prob drops so `(p_now - lim_px) < 0.015`, game leaves `PREGAME`, or `age_s > 900s` (15m max),
            BEFORE checking fills so stale quotes cannot be picked off by adverse steam!
          - `S1_INPLAY_DELAY_MM`: tracks `+120s` real markout on simulated fills (`N>=100` gate).
          - `S2_NEGRISK_PRESPLIT_YES`: tracks leg completion vs 1-leg adverse fill skew over `6h` window.
        """
        # 1. Pre-Game Passive Maker FIFO checks (`T2B_SPORTS_SHARP_ANCHOR` + `T4E_SPORTS_HEAVY_FAV_MAKER`)
        for mk_tid, mk_pfx in (
            ("T2B_SPORTS_SHARP_ANCHOR", "2B_MK"),
            ("T4E_SPORTS_HEAVY_FAV_MAKER", "4E_MK"),
        ):
            tr_mk = self.state["tracks"].get(mk_tid)
            if not isinstance(tr_mk, dict):
                continue
            max_age_s = 900.0 if mk_tid == "T2B_SPORTS_SHARP_ANCHOR" else (6.0 * 3600.0)
            for qk in list(tr_mk["resting_quotes"].keys()):
                q = tr_mk["resting_quotes"][qk]
                tid = str(q.get("token_id") or "")
                bk = books.get(tid)
                age_s = now_ts - sf(q.get("opened_ts"), now_ts)
                gs_ts = sf(q.get("game_start_ts"), 0.0)
                # Auto-cancel resting pre-game passive maker quotes at T-120s or TTL expiry so they NEVER fill in-play!
                if age_s > max_age_s or (gs_ts > 0.0 and now_ts >= gs_ts - 120.0):
                    del tr_mk["resting_quotes"][qk]
                    continue
                lim_px = sf(q.get("limit_px"))
                if mk_tid == "T2B_SPORTS_SHARP_ANCHOR":
                    p_now, cancel_rsn = self._resolve_resting_t2b_fair_prob(
                        q,
                        qk,
                        t2b_fair_probs=t2b_fair_probs,
                        espn_games=espn_games,
                        meta_by_mid=meta_by_mid,
                    )
                    if cancel_rsn or (p_now is not None and (p_now - lim_px) < 0.015):
                        del tr_mk["resting_quotes"][qk]
                        continue
                if bk is None or not bk.asks:
                    continue
                # Conservative FIFO fill: fills only when live ask trades <= our resting limit bid
                if bk.best_ask <= lim_px + 1e-9:
                    pos = dict(q)
                    pos["entry_px"] = lim_px
                    pos["entry_px_15x"] = round(min(0.99, lim_px + 0.005), 5)
                    self._open_shadow_position(mk_tid, f"{mk_pfx}_{q['market_id']}_{q['side']}", pos, tid, bk.midpoint, now_ts)
                    del tr_mk["resting_quotes"][qk]

        # 1b. Polymarket-Native 0%-Fee `POST_ONLY_MAKER` FIFO + Cancel-on-Adverse-Move (`T4D`, `T4B`, `T3E`, `T5*`, `T6*`)
        for mk_tid, mk_pfx in (
            ("T4D_FAVORITE_LONGSHOT_BIAS_NO", "4D_MK"),
            ("T4B_STRIKE_LADDER_CONVEXITY_RV", "4B_MK"),
            ("T3E_LIVE_METAR_WEATHER_LOCK", "3E_MK"),
            ("T5A_SMART_MONEY_COHORT_FLOW", "5A_MK"),
            ("T5B_KALSHI_MACRO_AND_MAKER_ORACLE", "5B_MK"),
            ("T5C_SPORTS_ALT_LINE_CURVE_RV", "5C_MK"),
            ("T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES", "5H_MK"),
            ("T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY", "5J_MK"),
            ("T6A_SOCCER_DIXON_COLES_3WAY_TREE_RV", "6A_MK"),
            ("T6B_TOUCH_BARRIER_SURFACE_AND_TERM_RV", "6B_MK"),
            ("T6C_ORNN_COMPUTE_LADDER_AND_TERM_RV", "6C_MK"),
            ("T6D_US_SPORTS_ML_SPREAD_TRIANGLE_RV", "6D_MK"),
            ("T6E_PARTITION_CDF_PROBIT_SPLINE_RV", "6E_MK"),
            ("T7A_ESPORTS_LIVE_MAP1_AND_SERIES_TRIANGLE_RV", "7A_MK"),
            ("T7B_SPORTS_HALFTIME_AND_TEAM_TOTAL_TREE_RV", "7B_MK"),
            ("T7C_KALSHI_EXTENDED_PROPS_1H_AND_EU_SOCCER_ORACLE", "7C_MK"),
            ("T7D_SURVIVAL_HAZARD_AND_FDV_SURFACE_RV", "7D_MK"),
            ("T7E_CRYPTO_UPDOWN_INTRADAY_DRIFT_AND_PARTITION_RV", "7E_MK"),
            ("T7F_CROSS_ASSET_BTC_CALIBRATED_CRYPTO_SURFACE_RV", "7F_MK"),
            ("T8A_KALSHI_EXTENDED_ESPORTS_ORACLE", "8A_MK"),
            ("T8B_KALSHI_TENNIS_SHARP_ORACLE", "8B_MK"),
            ("T8C_KALSHI_EU_SOCCER_EXTENDED_AND_3WAY_ORACLE", "8C_MK"),
            ("T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV", "8D_MK"),
            ("T9E_KALSHI_MOVIES_TECH_NDX_ORACLE", "9E_MK"),
            ("T9J_EQUITY_COMMODITY_MIDRANGE_SKEW_RV", "9J_MK"),
            ("T9K_MULTI_VENUE_CRYPTO_SMILE_CONSENSUS", "9K_MK"),
            ("T9L_SIBLING_VALIDATED_LIQUIDITY_SNAPBACK", "9L_MK"),
        ):
            tr_m2 = self.state["tracks"].get(mk_tid)
            if not isinstance(tr_m2, dict):
                continue
            for qk in list(tr_m2["resting_quotes"].keys()):
                q = tr_m2["resting_quotes"][qk]
                _blk_q = self._candidate_policy_block_reason(mk_tid, q, now_ts=now_ts)
                if _blk_q is not None and _blk_q != "TRACK_PAUSED":
                    del tr_m2["resting_quotes"][qk]
                    continue
                tid = str(q.get("token_id") or "")
                bk = books.get(tid)
                age_s = now_ts - sf(q.get("opened_ts"), now_ts)
                ttl_s = sf(q.get("quote_ttl_sec"), 3600.0)
                gs_ts_m2 = sf(q.get("game_start_ts"), 0.0)
                # Cancel expired quotes OR pre-game sports maker quotes at T-120s BEFORE any fill check!
                if age_s > ttl_s or (gs_ts_m2 > 0.0 and now_ts >= gs_ts_m2 - 120.0):
                    del tr_m2["resting_quotes"][qk]
                    continue
                if bk is None or not bk.asks or not bk.bids:
                    continue
                lim_px = sf(q.get("limit_px"), sf(q.get("entry_px")))
                drop_lim = sf(q.get("cancel_on_mid_drop"), 0.020)
                # Adverse-selection protection: cancel BEFORE fill check if midpoint dropped >= 2c (YES rallied!)
                if bk.midpoint <= (lim_px - drop_lim):
                    del tr_m2["resting_quotes"][qk]
                    continue
                if bk.best_ask <= lim_px + 1e-9:
                    pos = dict(q)
                    pos["entry_px"] = lim_px
                    pos["entry_px_15x"] = round(min(0.993, lim_px + 0.004), 5)
                    self._open_shadow_position(mk_tid, f"{mk_pfx}_{q['market_id']}_{q['side']}", pos, tid, bk.midpoint, now_ts)
                    del tr_m2["resting_quotes"][qk]

            # Early Profit Recycle (`$0.990+` / `$0.994+`): lock 75%-90% of gain & recycle cash before settlement!
            for pk in list(tr_m2["open_positions"].keys()):
                pos = tr_m2["open_positions"][pk]
                rec_px = sf(pos.get("early_recycle_bid_px"), 0.0)
                if rec_px <= 0.0:
                    continue
                tid = str(pos.get("token_id") or "")
                bk = books.get(tid)
                if bk is None or not bk.bids or bk.best_bid < rec_px - 1e-9:
                    continue
                exit_px = float(bk.best_bid)
                shares = sf(pos.get("shares"))
                spent = sf(pos.get("notional_usd"))
                if shares <= 0.0 or spent <= 0.0:
                    continue
                eff_15x = sf(pos.get("entry_px_15x"), sf(pos.get("entry_px"), 0.5))
                sh_15x = spent / max(1e-6, eff_15x)
                pnl = round(shares * exit_px - spent, 4)
                pnl_15x = round(sh_15x * max(0.0, exit_px - 0.002) - spent, 4)
                rec = dict(pos)
                rec["closed_ts"] = now_ts
                rec["closed_utc"] = _utc_iso(now_ts)
                rec["exit_reason"] = f"EARLY_RECYCLE_{int(round(rec_px * 1000)):04d}"
                rec["exit_px"] = round(exit_px, 4)
                rec["outcome"] = 1.0 if pnl > 0.0 else 0.0
                rec["realized_pnl_usd"] = pnl
                rec["realized_pnl_15x_usd"] = pnl_15x
                tr_m2["closed_trades"].append(rec)
                del tr_m2["open_positions"][pk]
                self._record_event({"event": "EARLY_RECYCLE", "ts": round(now_ts, 2), **rec})

        # 1c. Pure-R0 Shadow Tournament Resting Quotes (`POST_ONLY_MAKER` + 2-Leg `R0_MAKER_ANCHOR_BOX`)
        for r0_tid in R0_TOURNAMENT_TRACK_IDS:
            tr_r0 = self.state["tracks"].get(r0_tid)
            if not isinstance(tr_r0, dict):
                continue
            for qk in list(tr_r0["resting_quotes"].keys()):
                q = tr_r0["resting_quotes"][qk]
                a_tok = str(q.get("token_id") or "")
                a_bk = books.get(a_tok)
                age_s = now_ts - sf(q.get("opened_ts"), now_ts)
                ttl_s = sf(q.get("quote_ttl_sec"), 900.0)
                gs_ts_r0 = sf(q.get("game_start_ts"), 0.0)
                if age_s > ttl_s or (gs_ts_r0 > 0.0 and not bool(q.get("allow_inplay")) and now_ts >= gs_ts_r0 - 120.0):
                    _u_rsn = "PREGAME_CUTOFF" if (gs_ts_r0 > 0.0 and not bool(q.get("allow_inplay")) and now_ts >= gs_ts_r0 - 120.0) else "TTL_EXPIRED"
                    _ur = tr_r0.setdefault("unfilled_reasons", {})
                    _ur[_u_rsn] = int(_ur.get(_u_rsn, 0)) + 1
                    del tr_r0["resting_quotes"][qk]
                    continue
                if a_bk is None or not a_bk.asks:
                    continue
                lim_px = sf(q.get("limit_px"), sf(q.get("entry_px")))
                hedge_leg_raw = q.get("hedge_leg")
                if not isinstance(hedge_leg_raw, Mapping):
                    legs_q = q.get("legs")
                    if isinstance(legs_q, list) and len(legs_q) >= 2 and isinstance(legs_q[1], Mapping):
                        hedge_leg_raw = legs_q[1]
                is_anchor_box = (
                    str(q.get("r0_structure") or "") == "MULTI_LEG_BOX"
                    and isinstance(hedge_leg_raw, Mapping)
                )
                if not is_anchor_box:
                    drop_lim_r0 = sf(q.get("cancel_on_mid_drop"), 0.020)
                    if a_bk.bids and a_bk.midpoint <= (lim_px - drop_lim_r0):
                        _ur = tr_r0.setdefault("unfilled_reasons", {})
                        _ur["MID_DROP_CANCEL"] = int(_ur.get("MID_DROP_CANCEL", 0)) + 1
                        del tr_r0["resting_quotes"][qk]
                        continue
                    if a_bk.best_ask <= lim_px + 1e-9:
                        pos_r0 = dict(q)
                        pos_r0["entry_px"] = lim_px
                        pos_r0["entry_px_15x"] = round(min(0.996, lim_px + 0.002), 5)
                        self._open_shadow_position(
                            r0_tid,
                            f"R0MK_{q.get('market_id')}_{q.get('side')}",
                            pos_r0,
                            a_tok,
                            a_bk.midpoint,
                            now_ts,
                        )
                        del tr_r0["resting_quotes"][qk]
                    continue

                h_leg = dict(hedge_leg_raw)
                h_tok = str(h_leg.get("token_id") or "")
                h_bk = books.get(h_tok)
                max_box_c = sf(q.get("max_box_cost_net"), sf(q.get("max_box_cost"), 0.985))
                anchor_hit = (a_bk.best_ask <= lim_px + 1e-9)
                if not anchor_hit:
                    if h_bk is None or not h_bk.asks:
                        _ur = tr_r0.setdefault("unfilled_reasons", {})
                        _ur["HEDGE_BOOK_MISSING"] = int(_ur.get("HEDGE_BOOK_MISSING", 0)) + 1
                        del tr_r0["resting_quotes"][qk]
                        continue
                    h_rate = sf(h_leg.get("fee_rate"), 0.0)
                    h_exp = sf(h_leg.get("fee_exponent"), 1.0)
                    h_eff_now, _ = compute_r0_buy_eff_px(
                        h_bk.best_ask, fee_rate=h_rate, fee_exponent=h_exp, is_maker=False, cost_stress_mult=1.0
                    )
                    if lim_px + h_eff_now > max_box_c + 0.002:
                        _ur = tr_r0.setdefault("unfilled_reasons", {})
                        _ur["BOX_COST_EXCEEDED"] = int(_ur.get("BOX_COST_EXCEEDED", 0)) + 1
                        del tr_r0["resting_quotes"][qk]
                    continue

                target_q = sf(q.get("shares"), 5.0)
                h_sweep = None
                if h_bk is not None and h_bk.asks:
                    h_rate = sf(h_leg.get("fee_rate"), 0.0)
                    h_exp = sf(h_leg.get("fee_exponent"), 1.0)
                    h_sweep = simulate_l2_buy_exact_net_shares(
                        h_bk,
                        target_q,
                        fee_rate=h_rate,
                        fee_exponent=h_exp,
                        max_price=0.995,
                        latency_drift_cents=0.15,
                    )
                box_cap_fill = min(0.998, max_box_c + 0.002)
                if (
                    h_sweep is not None
                    and h_sweep.filled
                    and (lim_px + h_sweep.eff_px) <= box_cap_fill + 1e-9
                    and (lim_px + 0.003 + h_sweep.eff_px_15x) < 1.0
                ):
                    box_px = round(lim_px + h_sweep.eff_px, 5)
                    box_px_15x = round(lim_px + 0.003 + h_sweep.eff_px_15x, 5)
                    spent_tot = round(target_q * lim_px + h_sweep.spent_usd, 4)
                    pos_box = dict(q)
                    pos_box["entry_px"] = box_px
                    pos_box["entry_px_15x"] = box_px_15x
                    pos_box["notional_usd"] = spent_tot
                    pos_box["edge_bps"] = round((1.0 - box_px) * 10000.0, 1)
                    legs_upd = [dict(lg) for lg in (q.get("legs") or [])]
                    if len(legs_upd) >= 2:
                        legs_upd[1]["entry_px"] = round(h_sweep.eff_px, 5)
                        legs_upd[1]["entry_px_15x"] = round(h_sweep.eff_px_15x, 5)
                        legs_upd[1]["vwap_px"] = round(h_sweep.vwap_px, 5)
                        legs_upd[1]["gross_shares"] = round(h_sweep.gross_shares, 4)
                        legs_upd[1]["spent_usd"] = round(h_sweep.spent_usd, 4)
                        legs_upd[1]["fee_usd"] = round(h_sweep.fee_usd, 5)
                        if isinstance(pos_box.get("hedge_leg"), dict):
                            pos_box["hedge_leg"] = dict(legs_upd[1])
                    pos_box["legs"] = legs_upd
                    self._open_shadow_position(
                        r0_tid,
                        f"R0AB_{q.get('cluster_id')}_{q.get('market_id')}",
                        pos_box,
                        a_tok,
                        a_bk.midpoint,
                        now_ts,
                    )
                else:
                    # Honest legged-execution unwind if hedge evaporated on the exact anchor-fill tick!
                    unwind_bid = float(a_bk.best_bid) if a_bk.bids else max(0.01, lim_px - 0.03)
                    pnl_u = round(target_q * (unwind_bid - lim_px), 4)
                    pnl_u_15x = round(target_q * (max(0.0, unwind_bid - 0.005) - lim_px), 4)
                    rec_u = dict(q)
                    rec_u["entry_px"] = lim_px
                    rec_u["exit_px"] = unwind_bid
                    rec_u["notional_usd"] = round(target_q * lim_px, 4)
                    rec_u["closed_ts"] = now_ts
                    rec_u["closed_utc"] = _utc_iso(now_ts)
                    rec_u["exit_reason"] = "R0_ANCHOR_UNHEDGED_UNWIND"
                    rec_u["outcome"] = 1.0 if pnl_u >= 0.0 else 0.0
                    rec_u["realized_pnl_usd"] = pnl_u
                    rec_u["realized_pnl_15x_usd"] = pnl_u_15x
                    tr_r0["closed_trades"].append(rec_u)
                    self._record_event({"event": "R0_UNWIND", "ts": round(now_ts, 2), **rec_u})
                del tr_r0["resting_quotes"][qk]

        # 2. S1 In-Play Delay MM Markout Audit
        tr_s1 = self.state["tracks"]["S1_INPLAY_DELAY_MM"]
        for qk in list(tr_s1["resting_quotes"].keys()):
            q = tr_s1["resting_quotes"][qk]
            tid = str(q.get("token_id") or "")
            bk = books.get(tid)
            if bk is None or not bk.bids or not bk.asks:
                continue
            if not q.get("fill_side"):
                if bk.best_ask <= sf(q.get("quote_bid")) + 1e-9:
                    q["fill_side"] = "BUY"
                    q["fill_px"] = sf(q.get("quote_bid"))
                    q["fill_ts"] = now_ts
                elif bk.best_bid >= sf(q.get("quote_ask")) - 1e-9:
                    q["fill_side"] = "SELL"
                    q["fill_px"] = sf(q.get("quote_ask"))
                    q["fill_ts"] = now_ts
                elif now_ts - sf(q.get("opened_ts"), now_ts) > 900.0:
                    del tr_s1["resting_quotes"][qk]
            else:
                if now_ts - sf(q.get("fill_ts"), now_ts) >= 120.0:
                    fpx = sf(q.get("fill_px"))
                    # Markout to executable exit side + 15% sports maker rebate credit
                    mark_pnl_ps = (bk.best_bid - fpx) if q["fill_side"] == "BUY" else (fpx - bk.best_ask)
                    reb_ps = 0.15 * 0.05 * fpx * (1.0 - fpx)
                    sh = 20.0
                    net = round(sh * (mark_pnl_ps + reb_ps), 4)
                    net_15x = round(sh * (mark_pnl_ps - 0.005), 4)
                    rec = dict(q)
                    rec["closed_ts"] = now_ts
                    rec["closed_utc"] = _utc_iso(now_ts)
                    rec["realized_pnl_usd"] = net
                    rec["realized_pnl_15x_usd"] = net_15x
                    rec["exit_reason"] = "S1_120S_MARKOUT"
                    tr_s1["closed_trades"].append(rec)
                    del tr_s1["resting_quotes"][qk]
                    self._record_event({"event": "S1_MARKOUT", "ts": round(now_ts, 2), **rec})

        # 3. S2 Pre-Split NegRisk YES Completion vs 1-Leg Skew Audit
        tr_s2 = self.state["tracks"]["S2_NEGRISK_PRESPLIT_YES"]
        for qk in list(tr_s2["resting_quotes"].keys()):
            q = tr_s2["resting_quotes"][qk]
            legs = q.get("legs") or []
            for leg in legs:
                if leg.get("filled"):
                    continue
                bk = books.get(str(leg.get("token_id") or ""))
                if bk is not None and bk.bids and bk.best_bid >= sf(leg.get("target_sell_px")) - 1e-9:
                    leg["filled"] = True
                    leg["fill_px"] = sf(leg.get("target_sell_px"))
            filled_n = sum(1 for lg in legs if lg.get("filled"))
            age_h = (now_ts - sf(q.get("opened_ts"), now_ts)) / 3600.0
            if filled_n == len(legs) or age_h >= 6.0:
                sh = 10.0
                # If all legs sold -> guaranteed overround profit (`sum(fill_px) - 1.0`)
                # If 0 legs sold -> intact pre-split NegRisk complete set merges back at par `$1.00` (`$0.00` PnL)!
                # If partial -> mark unsold legs conservatively to live `best_bid` (capturing true 1-leg adverse skew!)
                if filled_n == 0:
                    pnl = 0.0
                    pnl_15x = 0.0
                    exit_rsn = "S2_6H_ZERO_FILL_MERGE"
                else:
                    proceeds = 0.0
                    for lg in legs:
                        if lg.get("filled"):
                            proceeds += sf(lg.get("fill_px"))
                        else:
                            bk = books.get(str(lg.get("token_id") or ""))
                            proceeds += bk.best_bid if (bk and bk.bids) else sf(lg.get("initial_bid"))
                    pnl = round(sh * (proceeds - 1.0), 4)
                    pnl_15x = round(sh * (proceeds - 1.0 - 0.005 * (len(legs) - filled_n)), 4)
                    exit_rsn = "S2_FULL_COMPLETE" if filled_n == len(legs) else "S2_6H_PARTIAL_MTM"
                rec = dict(q)
                rec["closed_ts"] = now_ts
                rec["closed_utc"] = _utc_iso(now_ts)
                rec["filled_legs"] = filled_n
                rec["completion_pct"] = round(100.0 * filled_n / max(1, len(legs)), 1)
                rec["realized_pnl_usd"] = pnl
                rec["realized_pnl_15x_usd"] = pnl_15x
                rec["exit_reason"] = exit_rsn
                tr_s2["closed_trades"].append(rec)
                del tr_s2["resting_quotes"][qk]
                self._record_event({"event": "S2_CLOSE", "ts": round(now_ts, 2), **rec})

    def _eval_t2c_iv_and_t3a_market(
        self,
        m: Mapping[str, Any],
        *,
        eid: str,
        books: Mapping[str, L2BookSnapshot],
        deribit_snap: Mapping[str, Mapping[str, Any]],
        hrrr_max_c: Mapping[str, Mapping[str, float]],
        now_ts: float,
        metar_obs: Optional[Mapping[str, Mapping[str, Mapping[str, Any]]]] = None,
    ) -> bool:
        """Per-market T2C Deribit-IV `>= 88c` NO + T3A HRRR NO. Returns True if the market was evaluable."""
        mid = str(m.get("id") or "")
        q = str(m.get("question") or "")
        if not mid or mid in FROZEN_KMIA_MARKET_IDS:
            return False
        yt, nt = extract_yes_no_tokens(m)
        if not yt or not nt or nt not in books:
            return False
        nb = books[nt]
        vol = sf(m.get("volumeNum", m.get("volume")))

        # Deribit IV crypto barrier/strike/bucket check
        parsed_rng = parse_crypto_range_question(q)
        parsed_c = parse_crypto_strike_question(q) if parsed_rng is None else None
        if parsed_rng is not None or parsed_c is not None:
            if parsed_rng is not None:
                asset, strike, strike_hi = parsed_rng
                direction, is_exp = "UP", True
                iv_strike = math.sqrt(strike * strike_hi)
            else:
                asset, strike, direction, is_exp = parsed_c  # type: ignore[misc]
                strike_hi = None
                iv_strike = strike
            ds = deribit_snap.get(asset)
            tte_d = (parse_iso_ts(m.get("endDate")) - now_ts) / 86400.0
            if ds and 0.5 <= tte_d <= 14.0:
                iv = lookup_deribit_iv(ds, iv_strike, tte_d)
                if iv is not None:
                    _spot_2c = sf(ds.get("spot"))
                    _p_yes_2c = _compute_lognormal_fair_p_yes(
                        spot=_spot_2c,
                        strike=strike,
                        strike_hi=strike_hi,
                        iv_annual=iv,
                        tte_days=tte_d,
                        direction=direction,
                        is_expiry_digital=is_exp,
                    )
                    if _p_yes_2c is not None:
                        self._record_live_fair_prob(mid, _p_yes_2c, now_ts, "T2C_DERIBIT_IV_AND_MACRO_LADDERS")
                    fkey = f"CRYPTO:{asset}"
                    headroom = max(0.0, self.nav_usd * 0.15 - self._factor_exposure_usd(fkey))
                    _iv_end_ts = parse_iso_ts(m.get("endDate"))
                    c_iv = evaluate_t2c_deribit_iv_crypto_no(
                        market_id=mid,
                        asset=asset,
                        question=q,
                        spot=sf(ds.get("spot")),
                        strike=strike,
                        iv_annual=iv,
                        tte_days=tte_d,
                        direction=direction,
                        is_expiry_digital=is_exp,
                        no_book=nb,
                        volume_usd=vol,
                        fees_enabled=m.get("feesEnabled"),
                        fee_type=m.get("feeType"),
                        nav_usd=self.nav_usd,
                        factor_headroom_usd=headroom,
                        strike_hi=strike_hi,
                        expiry_date_tag=str(m.get("endDate") or "")[:10],
                    )
                    if c_iv:
                        self._bump_track_diag("T2C", "passed")
                        self._open_shadow_position(
                            "T2C_DERIBIT_IV_AND_MACRO_LADDERS", f"2C_IV_{mid}", c_iv, nt, nb.midpoint, now_ts
                        )
                    else:
                        self._bump_track_diag("T2C", self._classify_ge88c_reject(nb, vol, 5000.0))
                    # PCL-048 [P1-4]: Decouple live graduated signal emission from shadow virtual factor cap
                    # and re-emit while edge holds (Harvester deduplicates via seen_sigs / active positions).
                    c_iv_live = c_iv
                    if c_iv_live is None and headroom < (self.nav_usd * 0.05):
                        c_iv_live = evaluate_t2c_deribit_iv_crypto_no(
                            market_id=mid,
                            asset=asset,
                            question=q,
                            spot=sf(ds.get("spot")),
                            strike=strike,
                            iv_annual=iv,
                            tte_days=tte_d,
                            direction=direction,
                            is_expiry_digital=is_exp,
                            no_book=nb,
                            volume_usd=vol,
                            fees_enabled=m.get("feesEnabled"),
                            fee_type=m.get("feeType"),
                            nav_usd=self.nav_usd,
                            factor_headroom_usd=None,
                            strike_hi=strike_hi,
                            expiry_date_tag=str(m.get("endDate") or "")[:10],
                        )
                    if c_iv_live:
                        _t2c_rate, _t2c_exp, _, _ = resolve_canonical_fee_params(
                            fees_enabled=m.get("feesEnabled"), fee_type=m.get("feeType"), category="crypto"
                        )
                        self._emit_live_graduated_signal(
                            "T2C_DERIBIT_IV_AND_MACRO_LADDERS",
                            {
                                "signal_id": f"BB_T2C_IV_{mid}_NO_{int(now_ts // 120)}",
                                "market_id": mid,
                                "condition_id": str(m.get("conditionId") or ""),
                                "event_id": eid,
                                "cluster_id": str(c_iv_live.get("cluster_id") or fkey),
                                "factor_key": fkey,
                                "question": q[:140],
                                "side": "NO",
                                "token_id": nt,
                                "neg_risk": bool(m.get("negRisk", False)),
                                "order_version": _infer_signal_order_version(m),
                                "uma_status": str(m.get("umaResolutionStatus") or ""),
                                "execution_mode": "TAKER",
                                "limit_px": sf(c_iv_live.get("entry_px")),
                                "p_side_model": sf(c_iv_live.get("p_model")),
                                "edge_bps": sf(c_iv_live.get("edge_bps")),
                                "tte_days": round(tte_d, 2),
                                "end_ts": round(_iv_end_ts, 3),
                                "fee_rate": _t2c_rate,
                                "fee_exponent": _t2c_exp,
                                "suggested_notional_usd": sf(c_iv_live.get("notional_usd"), 10.0),
                            },
                            now_ts,
                        )

        # HRRR 3km weather narrow-bracket BUY NO (daily MAX only: `lowest temperature` markets excluded)
        ql = q.lower()
        if (not self._is_track_paused("T3A_HRRR_WEATHER_NO")) and ("temperature" in ql or "°f" in ql or "°c" in ql) and "lowest" not in ql and "low temperature" not in ql:
            for icao, (_, _, aliases) in HRRR_US_STATIONS.items():
                if any(al in ql for al in aliases):
                    d_map = hrrr_max_c.get(icao) or {}
                    # PCL-051: Use question local calendar date (not UTC endDate[:10]!) + live METAR veto
                    end_date_s = extract_question_date_ymd(q, str(m.get("endDate") or ""), ref_ts=now_ts)
                    hrrr_v = d_map.get(end_date_s)
                    if hrrr_v is not None:
                        _m_day = ((metar_obs or {}).get(icao) or {}).get(end_date_s)
                        _obs_max = sf(_m_day.get("max_c"), -999.0) if isinstance(_m_day, Mapping) else -999.0
                        fkey = f"WX:{icao}:{end_date_s}"
                        headroom = max(0.0, self.nav_usd * 0.15 - self._factor_exposure_usd(fkey))
                        c_wx = evaluate_t3a_hrrr_weather_no(
                            station=icao,
                            date_tag=end_date_s,
                            market_id=mid,
                            question=q,
                            hrrr_max_c=hrrr_v,
                            no_book=nb,
                            volume_usd=vol,
                            fees_enabled=m.get("feesEnabled"),
                            fee_type=m.get("feeType"),
                            nav_usd=self.nav_usd,
                            factor_headroom_usd=headroom,
                            observed_max_c=(_obs_max if _obs_max > -90.0 else None),
                        )
                        if c_wx:
                            self._open_shadow_position(
                                "T3A_HRRR_WEATHER_NO", f"3A_{mid}", c_wx, nt, nb.midpoint, now_ts
                            )
                    break
        return True

    def _eval_t2c_ladder_event(
        self,
        *,
        eid: str,
        mkts: Sequence[Mapping[str, Any]],
        books: Mapping[str, L2BookSnapshot],
        now_ts: float,
    ) -> None:
        """T2C `0%`-fee deadline-ladder smoothness RV on one event (shared by top events + ladder feed)."""
        zero_fee_rungs: List[Dict[str, Any]] = []
        for m in mkts:
            if m.get("feesEnabled") is False:
                yt, nt = extract_yes_no_tokens(m)
                tte_d = (parse_iso_ts(m.get("endDate")) - now_ts) / 86400.0
                if yt and nt and yt in books and nt in books and tte_d > 0.5:
                    zero_fee_rungs.append({
                        "market_id": str(m.get("id") or ""),
                        "question": str(m.get("question") or ""),
                        "tte_days": tte_d,
                        "yes_book": books[yt],
                        "no_book": books[nt],
                        "volume_usd": sf(m.get("volumeNum", m.get("volume"))),
                        "yes_token": yt,
                        "no_token": nt,
                    })
        # 2. T4B Pure-Polymarket `0%`-Fee `postOnly` Maker Calendar/Deadline Monotonicity RV (`<= 30d` TTE)
        cal_rungs: List[Dict[str, Any]] = []
        for m in mkts:
            yt, nt = extract_yes_no_tokens(m)
            tte_d = (parse_iso_ts(m.get("endDate")) - now_ts) / 86400.0
            if yt and nt and yt in books and nt in books and tte_d >= 0.5:
                cal_rungs.append({
                    "market_id": str(m.get("id") or ""),
                    "question": str(m.get("question") or ""),
                    "tte_days": tte_d,
                    "yes_book": books[yt],
                    "no_book": books[nt],
                    "volume_usd": sf(m.get("volumeNum", m.get("volume"))),
                    "fees_enabled": m.get("feesEnabled"),
                    "fee_type": m.get("feeType"),
                    "yes_token": yt,
                    "no_token": nt,
                    "m": m,
                })
        if len(cal_rungs) >= 2 and not self._is_track_paused("T4B_STRIKE_LADDER_CONVEXITY_RV"):
            fkey_cal = f"CONVEX:CAL:{eid}"
            hr_cal = max(0.0, self.nav_usd * 0.12 - self._factor_exposure_usd(fkey_cal))
            c_cal = evaluate_t4b_calendar_monotone_maker_rv(
                event_id=eid,
                rungs=cal_rungs,
                nav_usd=self.nav_usd,
                factor_headroom_usd=hr_cal,
                max_tte_days=30.0,
            )
            if c_cal:
                rm_c = next((r for r in cal_rungs if r["market_id"] == c_cal["market_id"]), None)
                if rm_c:
                    self._bump_track_diag("T4B", "cal_maker_passed")
                    if self._post_maker_shadow_quote(
                        "T4B_STRIKE_LADDER_CONVEXITY_RV",
                        f"4B_CAL_{c_cal['market_id']}",
                        c_cal,
                        rm_c["no_token"],
                        now_ts,
                    ):
                        self._emit_generic_barbell_live_signal(
                            "T4B_STRIKE_LADDER_CONVEXITY_RV",
                            sig_prefix="BB_T4B_CAL",
                            cand=c_cal,
                            m=rm_c["m"],
                            eid=eid,
                            tok=rm_c["no_token"],
                            category="politics",
                            now_ts=now_ts,
                            execution_mode="POST_ONLY_MAKER",
                        )

        if len(zero_fee_rungs) >= 3:
            fkey = f"LADDER:{eid}"
            headroom = max(0.0, self.nav_usd * 0.15 - self._factor_exposure_usd(fkey))
            # PCL-049: Cap T2C deadline ladders to `<= 14d` TTE so far-dated 2027 geopolitical rungs
            # never clog T2C's 4 live slots or dilute fast-turnover daily Deribit IV compounding.
            c_lad = evaluate_t2c_zero_fee_deadline_ladder_rv(
                ladder_key=eid,
                rungs=zero_fee_rungs,
                nav_usd=self.nav_usd,
                factor_headroom_usd=headroom,
                max_tte_days=14.0,
            )
            if c_lad:
                rm = next((r for r in zero_fee_rungs if r["market_id"] == c_lad["market_id"]), None)
                if rm:
                    tok = rm["yes_token"] if c_lad["side"] == "YES" else rm["no_token"]
                    bk = rm["yes_book"] if c_lad["side"] == "YES" else rm["no_book"]
                    opened_lad = self._open_shadow_position(
                        "T2C_DERIBIT_IV_AND_MACRO_LADDERS", f"2C_LAD_{c_lad['market_id']}", c_lad, tok, bk.midpoint, now_ts
                    )
                    if opened_lad:
                        m_lad = next((mx for mx in mkts if str(mx.get("id") or "") == str(c_lad["market_id"])), {})
                        _lad_end_ts = parse_iso_ts(m_lad.get("endDate"))
                        _lad_tte = round(sf(c_lad.get("tte_days"), sf(rm.get("tte_days"))), 2)
                        if _lad_tte <= 14.0:
                            self._emit_live_graduated_signal(
                                "T2C_DERIBIT_IV_AND_MACRO_LADDERS",
                                {
                                    "signal_id": f"BB_T2C_LAD_{c_lad['market_id']}_{c_lad['side']}_{int(now_ts // 120)}",
                                    "market_id": str(c_lad["market_id"]),
                                    "condition_id": str(m_lad.get("conditionId") or ""),
                                    "event_id": eid,
                                    "cluster_id": str(c_lad.get("cluster_id") or fkey),
                                    "factor_key": fkey,
                                    "question": str(rm.get("question") or "")[:140],
                                    "side": str(c_lad["side"]),
                                    "token_id": tok,
                                    "neg_risk": bool(m_lad.get("negRisk", False)),
                                    "uma_status": str(m_lad.get("umaResolutionStatus") or ""),
                                    "execution_mode": "TAKER",
                                    "limit_px": sf(c_lad.get("entry_px")),
                                    "p_side_model": sf(c_lad.get("p_model")),
                                    "edge_bps": sf(c_lad.get("edge_bps")),
                                    "tte_days": _lad_tte,
                                    "end_ts": round(_lad_end_ts, 3),
                                    "fee_rate": 0.0,
                                    "fee_exponent": 1.0,
                                    "suggested_notional_usd": sf(c_lad.get("notional_usd"), 10.0),
                                },
                                now_ts,
                            )

    def _eval_t3a_global_weather_market(
        self,
        m: Mapping[str, Any],
        *,
        eid: str,
        books: Mapping[str, L2BookSnapshot],
        global_weather_ens: Mapping[str, Mapping[str, Sequence[float]]],
        now_ts: float,
        metar_obs: Optional[Mapping[str, Mapping[str, Mapping[str, Any]]]] = None,
    ) -> None:
        """PCL-049 / PCL-051: 4-agency global ensemble weather narrow-bracket `BUY NO` (`KMIA` blocked)."""
        if self._is_track_paused("T3A_GLOBAL_ENSEMBLE_WEATHER_NO") or not global_weather_ens:
            return
        mid = str(m.get("id") or "")
        q = str(m.get("question") or "")
        if not mid or mid in FROZEN_KMIA_MARKET_IDS:
            return
        ql = q.lower()
        if not (("temperature" in ql or "°f" in ql or "°c" in ql) and "lowest" not in ql and "low temperature" not in ql and "miami" not in ql):
            return
        yt, nt = extract_yes_no_tokens(m)
        if not yt or not nt or nt not in books:
            return
        nb = books[nt]
        vol = sf(m.get("volumeNum", m.get("volume")))
        # PCL-051: Extract question local calendar date (not UTC endDate[:10]!) to prevent day rollover mismatch
        end_date_s = extract_question_date_ymd(q, str(m.get("endDate") or ""), ref_ts=now_ts)
        if not end_date_s:
            return
        end_ts = parse_iso_ts(m.get("endDate"))
        if end_ts > 0.0 and end_ts <= now_ts:
            return
        for st_code, (_, _, aliases) in GLOBAL_WEATHER_STATIONS.items():
            if st_code == "KMIA" or not any(al in ql for al in aliases):
                continue
            members = (global_weather_ens.get(st_code) or {}).get(end_date_s)
            if not members:
                break
            _m_day = ((metar_obs or {}).get(st_code) or {}).get(end_date_s)
            _obs_max = sf(_m_day.get("max_c"), -999.0) if isinstance(_m_day, Mapping) else -999.0
            _obs_arg = _obs_max if _obs_max > -90.0 else None
            fkey = f"WX_ENS:{st_code}:{end_date_s}"
            headroom = max(0.0, self.nav_usd * 0.15 - self._factor_exposure_usd(fkey))
            c_wx = evaluate_t3a_global_ensemble_weather_no(
                station=st_code,
                date_tag=end_date_s,
                market_id=mid,
                question=q,
                ensemble_max_c_members=members,
                no_book=nb,
                volume_usd=vol,
                fees_enabled=m.get("feesEnabled"),
                fee_type=m.get("feeType"),
                nav_usd=self.nav_usd,
                factor_headroom_usd=headroom,
                observed_max_c=_obs_arg,
            )
            if c_wx:
                self._open_shadow_position(
                    "T3A_GLOBAL_ENSEMBLE_WEATHER_NO", f"3AG_{mid}", c_wx, nt, nb.midpoint, now_ts
                )
            c_wx_live = c_wx
            if c_wx_live is None and headroom < (self.nav_usd * 0.04):
                c_wx_live = evaluate_t3a_global_ensemble_weather_no(
                    station=st_code,
                    date_tag=end_date_s,
                    market_id=mid,
                    question=q,
                    ensemble_max_c_members=members,
                    no_book=nb,
                    volume_usd=vol,
                    fees_enabled=m.get("feesEnabled"),
                    fee_type=m.get("feeType"),
                    nav_usd=self.nav_usd,
                    factor_headroom_usd=None,
                    observed_max_c=_obs_arg,
                )
            if c_wx_live:
                rate, exp, _, _ = resolve_canonical_fee_params(
                    fees_enabled=m.get("feesEnabled"), fee_type=m.get("feeType"), category="weather"
                )
                end_ts = parse_iso_ts(m.get("endDate"))
                tte_d = max(0.0, (end_ts - now_ts) / 86400.0)
                self._emit_live_graduated_signal(
                    "T3A_GLOBAL_ENSEMBLE_WEATHER_NO",
                    {
                        "signal_id": f"BB_T3AG_{mid}_NO_{int(now_ts // 120)}",
                        "market_id": mid,
                        "condition_id": str(m.get("conditionId") or ""),
                        "event_id": eid,
                        "cluster_id": str(c_wx_live.get("cluster_id") or fkey),
                        "factor_key": fkey,
                        "question": q[:140],
                        "side": "NO",
                        "token_id": nt,
                        "neg_risk": bool(m.get("negRisk", False)),
                        "uma_status": str(m.get("umaResolutionStatus") or ""),
                        "execution_mode": "TAKER",
                        "limit_px": sf(c_wx_live.get("entry_px")),
                        "p_side_model": sf(c_wx_live.get("p_model")),
                        "edge_bps": sf(c_wx_live.get("edge_bps")),
                        "tte_days": round(tte_d, 2),
                        "end_ts": round(end_ts, 3),
                        "fee_rate": rate,
                        "fee_exponent": exp,
                        "suggested_notional_usd": sf(c_wx_live.get("notional_usd"), 10.0),
                    },
                    now_ts,
                )
            break

    def _eval_t2e_equity_market(
        self,
        m: Mapping[str, Any],
        *,
        eid: str,
        books: Mapping[str, L2BookSnapshot],
        equity_vol_snap: Mapping[str, Mapping[str, Any]],
        now_ts: float,
    ) -> None:
        """PCL-049: Equity/ETF/Commodity `>= 88c` `BUY NO` anchored by live 20d OHLC + VIX floor."""
        if not equity_vol_snap:
            return
        mid = str(m.get("id") or "")
        q = str(m.get("question") or "")
        if not mid or mid in FROZEN_KMIA_MARKET_IDS:
            return
        parsed = parse_equity_commodity_question(q)
        if parsed is None:
            return
        ticker, strike, strike_hi, direction, is_exp = parsed
        es = equity_vol_snap.get(ticker)
        if not isinstance(es, Mapping):
            return
        yt, nt = extract_yes_no_tokens(m)
        if not yt or not nt or nt not in books:
            return
        end_ts = parse_iso_ts(m.get("endDate"))
        tte_d = (end_ts - now_ts) / 86400.0
        if not (0.5 <= tte_d <= 14.0):
            return
        nb = books[nt]
        vol_usd = sf(m.get("volumeNum", m.get("volume")))
        _spot_2e = sf(es.get("spot"))
        _vol_2e = sf(es.get("vol_annual"))
        _p_yes_2e = _compute_lognormal_fair_p_yes(
            spot=_spot_2e,
            strike=strike,
            strike_hi=strike_hi,
            iv_annual=_vol_2e,
            tte_days=tte_d,
            direction=direction,
            is_expiry_digital=is_exp,
            vol_safety_mult=1.10,
        )
        if _p_yes_2e is not None:
            self._record_live_fair_prob(mid, _p_yes_2e, now_ts, "T2E_EQUITY_COMMODITY_IV_NO")
        fkey = f"EQ:{ticker}"
        headroom = max(0.0, self.nav_usd * 0.15 - self._factor_exposure_usd(fkey))
        c_eq = evaluate_t2e_equity_commodity_iv_no(
            market_id=mid,
            ticker=ticker,
            question=q,
            spot=sf(es.get("spot")),
            strike=strike,
            vol_annual=sf(es.get("vol_annual")),
            tte_days=tte_d,
            direction=direction,
            is_expiry_digital=is_exp,
            no_book=nb,
            volume_usd=vol_usd,
            fees_enabled=m.get("feesEnabled"),
            fee_type=m.get("feeType"),
            nav_usd=self.nav_usd,
            factor_headroom_usd=headroom,
            strike_hi=strike_hi,
            expiry_date_tag=str(m.get("endDate") or "")[:10],
        )
        if c_eq:
            self._bump_track_diag("T2E", "passed")
            self._open_shadow_position(
                "T2E_EQUITY_COMMODITY_IV_NO", f"2E_{mid}", c_eq, nt, nb.midpoint, now_ts
            )
        else:
            self._bump_track_diag("T2E", self._classify_ge88c_reject(nb, vol_usd, 300.0))
        c_eq_live = c_eq
        if c_eq_live is None and headroom < (self.nav_usd * 0.05):
            c_eq_live = evaluate_t2e_equity_commodity_iv_no(
                market_id=mid,
                ticker=ticker,
                question=q,
                spot=sf(es.get("spot")),
                strike=strike,
                vol_annual=sf(es.get("vol_annual")),
                tte_days=tte_d,
                direction=direction,
                is_expiry_digital=is_exp,
                no_book=nb,
                volume_usd=vol_usd,
                fees_enabled=m.get("feesEnabled"),
                fee_type=m.get("feeType"),
                nav_usd=self.nav_usd,
                factor_headroom_usd=None,
                strike_hi=strike_hi,
                expiry_date_tag=str(m.get("endDate") or "")[:10],
            )
        if c_eq_live:
            rate, exp, _, _ = resolve_canonical_fee_params(
                fees_enabled=m.get("feesEnabled"), fee_type=m.get("feeType"), category="finance"
            )
            self._emit_live_graduated_signal(
                "T2E_EQUITY_COMMODITY_IV_NO",
                {
                    "signal_id": f"BB_T2E_{mid}_NO_{int(now_ts // 120)}",
                    "market_id": mid,
                    "condition_id": str(m.get("conditionId") or ""),
                    "event_id": eid,
                    "cluster_id": str(c_eq_live.get("cluster_id") or fkey),
                    "factor_key": fkey,
                    "question": q[:140],
                    "side": "NO",
                    "token_id": nt,
                    "neg_risk": bool(m.get("negRisk", False)),
                    "order_version": _infer_signal_order_version(m),
                    "uma_status": str(m.get("umaResolutionStatus") or ""),
                    "execution_mode": "TAKER",
                    "limit_px": sf(c_eq_live.get("entry_px")),
                    "p_side_model": sf(c_eq_live.get("p_model")),
                    "edge_bps": sf(c_eq_live.get("edge_bps")),
                    "tte_days": round(tte_d, 2),
                    "end_ts": round(end_ts, 3),
                    "fee_rate": rate,
                    "fee_exponent": exp,
                    "suggested_notional_usd": sf(c_eq_live.get("notional_usd"), 10.0),
                },
                now_ts,
            )

    def _eval_t2g_altcoin_market(
        self,
        m: Mapping[str, Any],
        *,
        eid: str,
        books: Mapping[str, L2BookSnapshot],
        altcoin_vol_snap: Mapping[str, Mapping[str, Any]],
        deribit_snap: Mapping[str, Mapping[str, Any]],
        now_ts: float,
    ) -> None:
        """PCL-049: Altcoin `>= 88c` `BUY NO` anchored by `max(ETH_IV*beta, Binance_14d_RV*1.25)`."""
        if self._is_track_paused("T2G_ALTCOIN_CONSERVATIVE_VOL_NO") or not altcoin_vol_snap:
            return
        mid = str(m.get("id") or "")
        q = str(m.get("question") or "")
        if not mid or mid in FROZEN_KMIA_MARKET_IDS:
            return
        parsed = parse_altcoin_question(q)
        if parsed is None:
            return
        asset, strike, strike_hi, direction, is_exp = parsed
        asnap = altcoin_vol_snap.get(asset)
        if not isinstance(asnap, Mapping):
            return
        yt, nt = extract_yes_no_tokens(m)
        if not yt or not nt or nt not in books:
            return
        end_ts = parse_iso_ts(m.get("endDate"))
        tte_d = (end_ts - now_ts) / 86400.0
        if not (0.5 <= tte_d <= 14.0):
            return
        nb = books[nt]
        vol_usd = sf(m.get("volumeNum", m.get("volume")))
        eth_iv = lookup_deribit_atm_iv(deribit_snap.get("ETH"), tte_d)
        fkey = f"ALT:{asset}"
        headroom = max(0.0, self.nav_usd * 0.15 - self._factor_exposure_usd(fkey))
        c_alt = evaluate_t2g_altcoin_conservative_vol_no(
            market_id=mid,
            asset=asset,
            question=q,
            spot=sf(asnap.get("spot")),
            strike=strike,
            rv_annual=sf(asnap.get("rv_annual")),
            eth_iv_atm=eth_iv,
            tte_days=tte_d,
            direction=direction,
            is_expiry_digital=is_exp,
            no_book=nb,
            volume_usd=vol_usd,
            fees_enabled=m.get("feesEnabled"),
            fee_type=m.get("feeType"),
            nav_usd=self.nav_usd,
            factor_headroom_usd=headroom,
            strike_hi=strike_hi,
            expiry_date_tag=str(m.get("endDate") or "")[:10],
        )
        if c_alt:
            self._bump_track_diag("T2G", "passed")
            self._open_shadow_position(
                "T2G_ALTCOIN_CONSERVATIVE_VOL_NO", f"2G_{mid}", c_alt, nt, nb.midpoint, now_ts
            )
        else:
            self._bump_track_diag("T2G", self._classify_ge88c_reject(nb, vol_usd, 300.0))
        c_alt_live = c_alt
        if c_alt_live is None and headroom < (self.nav_usd * 0.05):
            c_alt_live = evaluate_t2g_altcoin_conservative_vol_no(
                market_id=mid,
                asset=asset,
                question=q,
                spot=sf(asnap.get("spot")),
                strike=strike,
                rv_annual=sf(asnap.get("rv_annual")),
                eth_iv_atm=eth_iv,
                tte_days=tte_d,
                direction=direction,
                is_expiry_digital=is_exp,
                no_book=nb,
                volume_usd=vol_usd,
                fees_enabled=m.get("feesEnabled"),
                fee_type=m.get("feeType"),
                nav_usd=self.nav_usd,
                factor_headroom_usd=None,
                strike_hi=strike_hi,
                expiry_date_tag=str(m.get("endDate") or "")[:10],
            )
        if c_alt_live:
            rate, exp, _, _ = resolve_canonical_fee_params(
                fees_enabled=m.get("feesEnabled"), fee_type=m.get("feeType"), category="crypto"
            )
            self._emit_live_graduated_signal(
                "T2G_ALTCOIN_CONSERVATIVE_VOL_NO",
                {
                    "signal_id": f"BB_T2G_{mid}_NO_{int(now_ts // 120)}",
                    "market_id": mid,
                    "condition_id": str(m.get("conditionId") or ""),
                    "event_id": eid,
                    "cluster_id": str(c_alt_live.get("cluster_id") or fkey),
                    "factor_key": fkey,
                    "question": q[:140],
                    "side": "NO",
                    "token_id": nt,
                    "neg_risk": bool(m.get("negRisk", False)),
                    "order_version": _infer_signal_order_version(m),
                    "uma_status": str(m.get("umaResolutionStatus") or ""),
                    "execution_mode": "TAKER",
                    "limit_px": sf(c_alt_live.get("entry_px")),
                    "p_side_model": sf(c_alt_live.get("p_model")),
                    "edge_bps": sf(c_alt_live.get("edge_bps")),
                    "tte_days": round(tte_d, 2),
                    "end_ts": round(end_ts, 3),
                    "fee_rate": rate,
                    "fee_exponent": exp,
                    "suggested_notional_usd": sf(c_alt_live.get("notional_usd"), 10.0),
                },
                now_ts,
            )

    def _emit_generic_barbell_live_signal(
        self,
        track_id: str,
        *,
        sig_prefix: str,
        cand: Mapping[str, Any],
        m: Mapping[str, Any],
        eid: str,
        tok: str,
        category: str,
        now_ts: float,
        execution_mode: Optional[str] = None,
        game_start_ts: float = 0.0,
        allow_inplay: bool = False,
    ) -> None:
        rate, exp, _, _ = resolve_canonical_fee_params(
            fees_enabled=m.get("feesEnabled"), fee_type=m.get("feeType"), category=category
        )
        end_ts = parse_iso_ts(m.get("endDate"))
        if allow_inplay and str(cand.get("sub_engine") or "").upper() == "ESPORTS_POST_MAP1":
            # In-play BO3 Post-Map-1 settles within ~2-4h; guard against Gamma endDate == past gameStartTime or +7d tournament endDate
            end_ts = now_ts + 4.0 * 3600.0 if (end_ts <= now_ts or (end_ts - now_ts) > 86400.0) else end_ts
            tte_d = min(0.25, max(0.05, (end_ts - now_ts) / 86400.0))
        else:
            if game_start_ts > now_ts and end_ts <= now_ts:
                end_ts = game_start_ts + 4.0 * 3600.0
            tte_d = max(0.0, (end_ts - now_ts) / 86400.0) if end_ts > 0.0 else sf(cand.get("tte_days"), 0.0)
        mid = str(m.get("id") or cand.get("market_id") or "")
        side = str(cand.get("side") or "YES").upper()
        if track_id == "T4B_STRIKE_LADDER_CONVEXITY_RV" and self._is_t4b_blocked_by_t4c_view(
            market_id=mid,
            side=side,
            asset=str(cand.get("asset") or ""),
            strike=sf(cand.get("strike"), 0.0),
            date_tag="",
            entry_px=sf(cand.get("entry_px"), sf(cand.get("limit_px"), 0.0)),
        ):
            return
        if self._candidate_policy_block_reason(
            track_id,
            {**dict(cand), "end_ts": end_ts, "tte_days": tte_d},
            now_ts=now_ts,
        ) is not None:
            return
        exec_mode_eff = str(execution_mode or cand.get("execution_mode") or "TAKER")
        payload: Dict[str, Any] = {
            "signal_id": f"{sig_prefix}_{mid}_{side}_{int(now_ts // 45)}",
            "market_id": mid,
            "condition_id": str(m.get("conditionId") or ""),
            "event_id": eid,
            "cluster_id": str(cand.get("cluster_id") or eid),
            "factor_key": str(cand.get("factor_key") or eid),
            "question": str(m.get("question") or cand.get("question") or "")[:140],
            "side": side,
            "token_id": tok,
            "neg_risk": bool(m.get("negRisk", False)),
            "order_version": _infer_signal_order_version(m),
            "uma_status": str(m.get("umaResolutionStatus") or ""),
            "execution_mode": exec_mode_eff,
            "limit_px": sf(cand.get("limit_px"), sf(cand.get("entry_px"))),
            "p_side_model": sf(cand.get("p_model")),
            "edge_bps": sf(cand.get("edge_bps")),
            "tte_days": round(tte_d, 2),
            "end_ts": round(end_ts, 3),
            "fee_rate": rate,
            "fee_exponent": exp,
            "suggested_notional_usd": sf(cand.get("notional_usd"), 10.0),
        }
        _p_yf_sig = sf(cand.get("p_yes_fair"), -1.0)
        if not (0.0 < _p_yf_sig < 1.0):
            _bt_sig_map = getattr(self, "_live_fair_probs_by_track", None)
            _bt_sig_rec = (_bt_sig_map.get(mid) or {}).get(track_id) if isinstance(_bt_sig_map, Mapping) else None
            if isinstance(_bt_sig_rec, Mapping) and 0.0 <= (now_ts - sf(_bt_sig_rec.get("ts"), -1e9)) <= 5.0:
                _p_yf_sig = sf(_bt_sig_rec.get("p_yes"), -1.0)
        if not (0.0 < _p_yf_sig < 1.0):
            _pm_cand = sf(cand.get("p_model"), -1.0)
            if 0.0 < _pm_cand < 1.0:
                _p_yf_sig = _pm_cand if side == "YES" else (1.0 - _pm_cand)
        if 0.0 < _p_yf_sig < 1.0:
            payload["p_yes_fair"] = round(_p_yf_sig, 5)
        if cand.get("asset"):
            payload["asset"] = str(cand["asset"]).strip().upper()
        for _opt_k in ("sub_engine", "direction", "gpu_code", "league", "station", "partition_domain"):
            if cand.get(_opt_k):
                payload[_opt_k] = str(cand[_opt_k]).strip().upper()
        _strike_sig = sf(
            cand.get("strike"),
            sf(cand.get("strike_usd"), sf(cand.get("strike_lo"), sf(m.get("strike"), sf(m.get("strike_lo"), 0.0)))),
        )
        if _strike_sig > 0.0:
            payload["strike"] = round(_strike_sig, 4)
        _strike_hi_sig = sf(
            cand.get("strike_hi"),
            sf(cand.get("strike_hi_usd"), sf(m.get("strike_hi"), sf(m.get("strike_hi_usd"), 0.0))),
        )
        if _strike_hi_sig > 0.0:
            payload["strike_hi"] = round(_strike_hi_sig, 4)
        if "MAKER" in exec_mode_eff.upper():
            payload["quote_ttl_sec"] = round(max(60.0, sf(cand.get("quote_ttl_sec"), 900.0)), 1)
        if allow_inplay:
            payload["allow_inplay"] = True
        if game_start_ts > 0.0 and not allow_inplay:
            payload["game_start_ts"] = round(game_start_ts, 3)
        self._emit_live_graduated_signal(track_id, payload, now_ts)

    def _route_r0_candidate(
        self,
        cand: Mapping[str, Any],
        *,
        books: Mapping[str, L2BookSnapshot],
        now_ts: float,
    ) -> bool:
        track_id = str(cand.get("track_id") or cand.get("track") or "")
        if track_id not in R0_TOURNAMENT_TRACK_SET or self._is_track_paused(track_id):
            return False
        tr = self.state["tracks"][track_id]
        exec_mode = str(cand.get("execution_mode") or "TAKER").upper()
        tok = str(cand.get("token_id") or "")
        mid = str(cand.get("market_id") or "")
        cid_s = str(cand.get("cluster_id") or mid)
        bk = books.get(tok)
        mid_now = bk.midpoint if bk is not None else sf(cand.get("entry_px"), 0.5)

        if "MAKER" in exec_mode:
            cand_mids: Set[str] = {mid} if mid else set()
            for _lg in (cand.get("legs") or ()):
                if isinstance(_lg, Mapping) and _lg.get("market_id"):
                    cand_mids.add(str(_lg["market_id"]))
            if cand_mids & _open_market_ids(tr):
                return False
            if len(tr["resting_quotes"]) >= 20:
                return False
            qk = f"R0Q_{cid_s}_{mid}_{cand.get('side')}"
            if qk in tr["resting_quotes"]:
                return False
            q_rec = dict(cand)
            q_rec["track_id"] = track_id
            q_rec["opened_ts"] = now_ts
            q_rec["opened_utc"] = _utc_iso(now_ts)
            tr["resting_quotes"][qk] = q_rec
            # PCL-091: Deduplicate `signals_seen` by `(cluster_id, market_id, side)` per UTC day so
            # 15m TTL expirations / 1c hedge-tick renewals do not artificially inflate R0 signal counts.
            day_utc = datetime.fromtimestamp(float(now_ts), tz=timezone.utc).strftime("%Y-%m-%d")
            sig_dedup_k = f"{cid_s}|{mid}|{str(cand.get('side') or '').strip().upper()}"
            if tr.get("seen_signal_day") != day_utc or not isinstance(tr.get("seen_signal_keys"), list):
                tr["seen_signal_day"] = day_utc
                tr["seen_signal_keys"] = []
            seen_keys_day: List[str] = tr["seen_signal_keys"]
            if sig_dedup_k in seen_keys_day:
                tr["ttl_renewals"] = int(tr.get("ttl_renewals", 0)) + 1
            else:
                seen_keys_day.append(sig_dedup_k)
                if len(seen_keys_day) > 256:
                    del seen_keys_day[:-256]
                tr["signals_seen"] = int(tr.get("signals_seen", 0)) + 1
            return True

        pk = f"R0P_{cid_s}_{mid}_{cand.get('side')}"
        opened = self._open_shadow_position(track_id, pk, dict(cand), tok, mid_now, now_ts)
        if opened:
            sig_payload: Dict[str, Any] = {
                "signal_id": f"BB_{track_id[:5]}_{mid}_{cand.get('side')}_{int(now_ts // 45)}",
                "track_id": track_id,
                "market_id": mid,
                "condition_id": str(cand.get("condition_id") or ""),
                "event_id": str(cand.get("event_id") or ""),
                "cluster_id": cid_s,
                "factor_key": str(cand.get("factor_key") or cid_s),
                "question": str(cand.get("question") or "")[:140],
                "side": str(cand.get("side") or "YES").upper(),
                "token_id": tok,
                "neg_risk": bool(cand.get("neg_risk", False)),
                "order_version": int(sf(cand.get("order_version"), 2)),
                "uma_status": str(cand.get("uma_status") or ""),
                "execution_mode": exec_mode,
                "r0_structure": str(cand.get("r0_structure") or "SINGLE_LEG_LOCK"),
                "limit_px": sf(cand.get("limit_px"), sf(cand.get("entry_px"))),
                "p_side_model": 1.0,
                "edge_bps": sf(cand.get("edge_bps")),
                "tte_days": round(sf(cand.get("tte_days")), 3),
                "end_ts": round(sf(cand.get("end_ts")), 3),
                "fee_rate": sf(cand.get("fee_rate"), 0.0),
                "fee_exponent": sf(cand.get("fee_exponent"), 1.0),
                "shares": round(sf(cand.get("shares")), 4),
                "suggested_notional_usd": round(sf(cand.get("notional_usd"), 10.0), 4),
            }
            if isinstance(cand.get("legs"), list) and cand["legs"]:
                sig_payload["legs"] = [dict(lg) for lg in cand["legs"]]
            if sf(cand.get("game_start_ts"), 0.0) > 0.0:
                sig_payload["game_start_ts"] = round(sf(cand.get("game_start_ts")), 3)
            if bool(cand.get("allow_inplay")):
                sig_payload["allow_inplay"] = True
            for _ok in ("asset", "gpu_code", "league", "station"):
                if cand.get(_ok):
                    sig_payload[_ok] = str(cand[_ok]).strip().upper()
            self._emit_live_graduated_signal(track_id, sig_payload, now_ts)
        return opened

    def _eval_r0_tournament_models(
        self,
        *,
        now_ts: float,
        books: Mapping[str, L2BookSnapshot],
        top_events: Sequence[Mapping[str, Any]],
        top_ev_mkts: Sequence[Mapping[str, Any]],
        crypto_markets: Sequence[Mapping[str, Any]],
        crypto_ladder_markets: Sequence[Mapping[str, Any]],
        crypto_barrier_markets: Sequence[Mapping[str, Any]],
        hit_barrier_events: Sequence[Mapping[str, Any]],
        altcoin_markets: Sequence[Mapping[str, Any]],
        equity_markets: Sequence[Mapping[str, Any]],
        equity_ladder_markets: Sequence[Mapping[str, Any]],
        ladder_events: Sequence[Mapping[str, Any]],
        t7d_events: Sequence[Mapping[str, Any]],
        t7e_snap: Mapping[str, Any],
        flb_events: Sequence[Mapping[str, Any]],
        ornn_events: Sequence[Mapping[str, Any]],
        ornn_snap: Mapping[str, Mapping[str, Any]],
        macro_events: Sequence[Mapping[str, Any]],
        earthquake_events: Sequence[Mapping[str, Any]],
        usgs_quakes: Sequence[Tuple[float, float]],
        xtracker_windows: Sequence[Mapping[str, Any]],
        weather_markets: Sequence[Mapping[str, Any]],
        global_weather_markets: Sequence[Mapping[str, Any]],
        metar_weather_markets: Sequence[Mapping[str, Any]],
        metar_obs: Mapping[str, Mapping[str, Mapping[str, Any]]],
        sports_events: Sequence[Mapping[str, Any]],
        sports_tree_snap: Mapping[str, Any],
        soccer_paired_events: Sequence[Mapping[str, Any]],
        esports_events: Sequence[Mapping[str, Any]],
        espn_games: Sequence[Mapping[str, Any]],
        closing_markets: Sequence[Mapping[str, Any]],
        newest_markets: Sequence[Mapping[str, Any]],
        smart_money_markets: Sequence[Mapping[str, Any]],
        deribit_snap: Mapping[str, Mapping[str, Any]],
        altcoin_vol_snap: Mapping[str, Mapping[str, Any]],
        equity_vol_snap: Mapping[str, Mapping[str, Any]],
        prop_markets: Sequence[Mapping[str, Any]] = (),
        box_office_snap: Optional[Mapping[str, Any]] = None,
        steam_counts: Optional[Mapping[str, int]] = None,
        box_office_markets: Sequence[Mapping[str, Any]] = (),
    ) -> None:
        """Evaluates all 36 Pure-R0 Shadow Tournament models (`R0_01`..`R0_36`) on live orderbooks."""
        if not books:
            return

        def _r0_hr(fk: str) -> float:
            return max(0.0, self.nav_usd * 0.12 - self._factor_exposure_usd(fk))

        # Build verified live spot price map so bare `hit $K` questions resolve polarity cleanly (`P0-01`)
        spot_map: Dict[str, float] = {}
        for _ccy, _ds in (deribit_snap or {}).items():
            if isinstance(_ds, Mapping) and sf(_ds.get("spot")) > 0.0:
                spot_map[str(_ccy).upper()] = sf(_ds["spot"])
        for _ac, _as in (altcoin_vol_snap or {}).items():
            if isinstance(_as, Mapping) and sf(_as.get("spot")) > 0.0:
                spot_map[str(_ac).upper()] = sf(_as["spot"])
        _yahoo_to_r0_asset = {
            "^GSPC": "SPX",
            "^NDX": "NDX",
            "^IXIC": "IXIC",
            "GC=F": "XAU_FUT",
            "CL=F": "WTI",
            "SI=F": "XAG",
        }
        for _tk, _es in (equity_vol_snap or {}).items():
            if isinstance(_es, Mapping) and sf(_es.get("spot")) > 0.0:
                _tk_u = str(_tk).upper()
                spot_map[_tk_u] = sf(_es["spot"])
                if _tk_u in _yahoo_to_r0_asset:
                    spot_map[_yahoo_to_r0_asset[_tk_u]] = sf(_es["spot"])

        # 1. Family I + R0_09 Price, Range, Close->Touch & Barrier Monotonicity (`R0_01`..`R0_07`, `R0_09`)
        price_pool: List[Mapping[str, Any]] = []
        seen_pmids: Set[str] = set()
        for _ev_p in list(hit_barrier_events) + list(t7d_events) + list((t7e_snap or {}).get("crypto_partitions") or ()) + list(top_events):
            _eid_p = str(_ev_p.get("id") or "")
            _et_p = str(_ev_p.get("title") or "")
            _esd_p = _ev_p.get("startDate")
            for _mp in (_ev_p.get("markets") or ()):
                if not isinstance(_mp, Mapping):
                    continue
                _pmid = str(_mp.get("id") or "")
                if not _pmid or _pmid in seen_pmids:
                    continue
                seen_pmids.add(_pmid)
                _mc = dict(_mp)
                _mc.setdefault("_event_id", _eid_p)
                _mc.setdefault("_event_title", _et_p)
                if _esd_p and not _mc.get("startDate"):
                    _mc["startDate"] = _esd_p
                price_pool.append(_mc)
        for _mp in (
            list(crypto_barrier_markets)
            + list(crypto_ladder_markets)
            + list(crypto_markets)
            + list(altcoin_markets)
            + list(equity_ladder_markets)
            + list(equity_markets)
        ):
            if not isinstance(_mp, Mapping):
                continue
            _pmid = str(_mp.get("id") or "")
            if _pmid and _pmid not in seen_pmids:
                seen_pmids.add(_pmid)
                price_pool.append(_mp)

        r0_px_map = scan_r0_price_family_models(
            price_pool,
            books,
            now_ts=now_ts,
            nav_usd=self.nav_usd,
            headroom_fn=_r0_hr,
            extract_tokens_fn=extract_yes_no_tokens,
            extract_date_fn=extract_question_date_ymd,
            spot_map=spot_map,
        )
        for _cands in r0_px_map.values():
            for _c in _cands:
                self._route_r0_candidate(_c, books=books, now_ts=now_ts)

        # 2. R0_08 Cumulative Deadline Survival Monotonicity
        seen_d_ev: Set[str] = set()
        for _dev in list(ladder_events) + list(t7d_events) + list(top_events):
            _deid = str(_dev.get("id") or "")
            if not _deid or _deid in seen_d_ev:
                continue
            seen_d_ev.add(_deid)
            _c08 = evaluate_r0_08_deadline_survival_event(
                _dev,
                books,
                now_ts=now_ts,
                nav_usd=self.nav_usd,
                factor_headroom_usd=_r0_hr(f"R0_CAL:{_deid}"),
                extract_tokens_fn=extract_yes_no_tokens,
            )
            if _c08:
                self._route_r0_candidate(_c08, books=books, now_ts=now_ts)

        # 3. R0_10 Earthquake Count Ladder + R0_11 Ornn Strike Monotonicity + R0_12 Macro Rate Thresholds
        seen_q_ev: Set[str] = set()
        for _qev in list(earthquake_events) + [e for e in top_events if "earthquake" in str(e.get("title") or "").lower()]:
            _qeid = str(_qev.get("id") or "")
            if not _qeid or _qeid in seen_q_ev:
                continue
            seen_q_ev.add(_qeid)
            _c10 = evaluate_r0_10_earthquake_ladder_event(
                _qev,
                books,
                now_ts=now_ts,
                parse_quake_fn=parse_earthquake_question,
                nav_usd=self.nav_usd,
                factor_headroom_usd=_r0_hr(f"R0_QUAKE:{_qeid}"),
                extract_tokens_fn=extract_yes_no_tokens,
            )
            if _c10:
                self._route_r0_candidate(_c10, books=books, now_ts=now_ts)

        for _c11 in evaluate_r0_11_ornn_strike_monotonicity(
            ornn_events,
            books,
            now_ts=now_ts,
            parse_ornn_q_fn=parse_ornn_market_question,
            nav_usd=self.nav_usd,
            headroom_fn=_r0_hr,
            extract_tokens_fn=extract_yes_no_tokens,
        ):
            self._route_r0_candidate(_c11, books=books, now_ts=now_ts)

        seen_m_ev: Set[str] = set()
        for _mev in list(macro_events) + list(top_events):
            _meid = str(_mev.get("id") or "")
            if not _meid or _meid in seen_m_ev:
                continue
            seen_m_ev.add(_meid)
            _c12 = evaluate_r0_12_macro_threshold_event(
                _mev,
                books,
                now_ts=now_ts,
                nav_usd=self.nav_usd,
                factor_headroom_usd=_r0_hr(f"R0_MACRO:{_meid}"),
                extract_tokens_fn=extract_yes_no_tokens,
            )
            if _c12:
                self._route_r0_candidate(_c12, books=books, now_ts=now_ts)

        # 4. Family III Closed NegRisk Complete Sets & 2-Leg NO Mutual Exclusion (`R0_13`..`R0_18`)
        nr_events: List[Mapping[str, Any]] = []
        seen_nr_ev: Set[str] = set()
        for _nev in list(top_events) + list(flb_events) + list(macro_events) + list(earthquake_events) + list((t7e_snap or {}).get("crypto_partitions") or ()):
            _neid = str(_nev.get("id") or "")
            if _neid and _neid not in seen_nr_ev and bool(_nev.get("negRisk")):
                seen_nr_ev.add(_neid)
                nr_events.append(_nev)
        for _spev in soccer_paired_events:
            _ml3 = list(_spev.get("ml_markets") or ())
            _speid = str(_spev.get("ml_event_id") or _spev.get("id") or "")
            if len(_ml3) == 3 and _speid and _speid not in seen_nr_ev:
                seen_nr_ev.add(_speid)
                nr_events.append({
                    "id": _speid,
                    "title": str(_spev.get("title") or ""),
                    "negRisk": True,
                    "negRiskAugmented": False,
                    "negRiskMarketID": str(_ml3[0].get("negRiskMarketID") or ""),
                    "_unfiltered_market_count": 3,
                    "markets": _ml3,
                })
        for _nev in nr_events:
            _nr_res = evaluate_r0_negrisk_partition_event(
                _nev,
                books,
                now_ts=now_ts,
                nav_usd=self.nav_usd,
                headroom_fn=_r0_hr,
                extract_tokens_fn=extract_yes_no_tokens,
            )
            for _c_nr in _nr_res.values():
                self._route_r0_candidate(_c_nr, books=books, now_ts=now_ts)

        # 5. Family IV US Sports, Soccer, Esports & UFC Exact Rulebook Dominance (`R0_19`..`R0_26`)
        us_game_evs: List[Mapping[str, Any]] = []
        seen_sp_ev: Set[str] = set()
        for _sev in list((sports_tree_snap or {}).get("alt_trees") or ()) + list(sports_events) + list(top_events):
            _seid = str(_sev.get("id") or "")
            if not _seid or _seid in seen_sp_ev:
                continue
            seen_sp_ev.add(_seid)
            if isinstance(_sev, Mapping) and _sev.get("t7b_submarkets"):
                _merged_sp = dict(_sev)
                _merged_sp["markets"] = list(_sev.get("markets") or ()) + list(_sev.get("t7b_submarkets") or ())
                us_game_evs.append(_merged_sp)
            else:
                us_game_evs.append(_sev)
        for _cands_sp in evaluate_r0_us_sports_and_alt_trees(
            us_game_evs,
            books,
            now_ts=now_ts,
            parse_json_list_fn=_parse_json_list_field,
            extract_tokens_fn=extract_yes_no_tokens,
            nav_usd=self.nav_usd,
            headroom_fn=_r0_hr,
        ).values():
            for _c_sp in _cands_sp:
                self._route_r0_candidate(_c_sp, books=books, now_ts=now_ts)

        for _cands_soc in evaluate_r0_soccer_paired_trees(
            soccer_paired_events,
            books,
            now_ts=now_ts,
            parse_json_list_fn=_parse_json_list_field,
            extract_tokens_fn=extract_yes_no_tokens,
            nav_usd=self.nav_usd,
            headroom_fn=_r0_hr,
        ).values():
            for _c_soc in _cands_soc:
                self._route_r0_candidate(_c_soc, books=books, now_ts=now_ts)

        esp_evs_r0: List[Mapping[str, Any]] = []
        for _eev in esports_events:
            if isinstance(_eev, Mapping) and _eev.get("_resolved_map1_markets"):
                _ec = dict(_eev)
                _ec["markets"] = list(_eev.get("markets") or ()) + list(_eev.get("_resolved_map1_markets") or ())
                esp_evs_r0.append(_ec)
            else:
                esp_evs_r0.append(_eev)
        for _cands_esp in evaluate_r0_esports_boxes(
            esp_evs_r0,
            books,
            now_ts=now_ts,
            parse_json_list_fn=_parse_json_list_field,
            extract_tokens_fn=extract_yes_no_tokens,
            nav_usd=self.nav_usd,
            headroom_fn=_r0_hr,
        ).values():
            for _c_esp in _cands_esp:
                self._route_r0_candidate(_c_esp, books=books, now_ts=now_ts)

        for _c26 in evaluate_r0_26_ufc_combat_trees(
            list((sports_tree_snap or {}).get("ufc") or ()),
            books,
            now_ts=now_ts,
            parse_json_list_fn=_parse_json_list_field,
            extract_tokens_fn=extract_yes_no_tokens,
            nav_usd=self.nav_usd,
            headroom_fn=_r0_hr,
        ):
            self._route_r0_candidate(_c26, books=books, now_ts=now_ts)

        # 6. Family V & VI Deterministic Post-Clinch Locks, Final Scoreboard Bond & Duplicate Parity (`R0_27`..`R0_32`)
        if ornn_events and ornn_snap:
            for _c27 in evaluate_r0_27_ornn_arithmetic_floor_locks(
                ornn_events,
                ornn_snap,
                books,
                now_ts=now_ts,
                parse_ornn_q_fn=parse_ornn_market_question,
                extract_tokens_fn=extract_yes_no_tokens,
                nav_usd=self.nav_usd,
                headroom_fn=_r0_hr,
            ):
                self._route_r0_candidate(_c27, books=books, now_ts=now_ts)

        if earthquake_events and usgs_quakes:
            for _c28 in evaluate_r0_28_usgs_exceeded_count_locks(
                earthquake_events,
                usgs_quakes,
                books,
                now_ts=now_ts,
                parse_quake_fn=parse_earthquake_question,
                extract_tokens_fn=extract_yes_no_tokens,
                nav_usd=self.nav_usd,
                headroom_fn=_r0_hr,
            ):
                self._route_r0_candidate(_c28, books=books, now_ts=now_ts)

        if xtracker_windows:
            for _c29 in evaluate_r0_29_xtracker_exceeded_count_locks(
                top_events,
                xtracker_windows,
                books,
                now_ts=now_ts,
                match_xtracker_fn=match_xtracker_window,
                parse_count_bounds_fn=parse_count_bucket_bounds,
                extract_tokens_fn=extract_yes_no_tokens,
                nav_usd=self.nav_usd,
                headroom_fn=_r0_hr,
            ):
                self._route_r0_candidate(_c29, books=books, now_ts=now_ts)

        if metar_obs:
            wx_r0_pool = list(metar_weather_markets) + list(weather_markets) + list(global_weather_markets) + list(top_ev_mkts)
            for _c30 in evaluate_r0_30_metar_strict_exceeded_locks(
                wx_r0_pool,
                metar_obs,
                GLOBAL_WEATHER_STATIONS,
                books,
                now_ts=now_ts,
                parse_temp_tails_c_fn=parse_temp_bucket_with_tails_c,
                extract_date_fn=extract_question_date_ymd,
                extract_tokens_fn=extract_yes_no_tokens,
                nav_usd=self.nav_usd,
                headroom_fn=_r0_hr,
            ):
                self._route_r0_candidate(_c30, books=books, now_ts=now_ts)

        if espn_games:
            for _c31 in evaluate_r0_31_official_final_scoreboard_bonds(
                espn_games,
                list(sports_events) + list(top_events),
                books,
                now_ts=now_ts,
                match_game_fn=match_game_to_event_title,
                resolve_pol_fn=resolve_sports_outcome0_sharp_prob,
                parse_json_list_fn=_parse_json_list_field,
                extract_tokens_fn=extract_yes_no_tokens,
                nav_usd=self.nav_usd,
                headroom_fn=_r0_hr,
            ):
                self._route_r0_candidate(_c31, books=books, now_ts=now_ts)

        dup_pool = list(top_ev_mkts) + list(closing_markets) + list(newest_markets) + list(smart_money_markets)
        for _c32 in evaluate_r0_32_cross_event_duplicate_parity(
            dup_pool,
            books,
            now_ts=now_ts,
            parse_json_list_fn=_parse_json_list_field,
            extract_tokens_fn=extract_yes_no_tokens,
            nav_usd=self.nav_usd,
            headroom_fn=_r0_hr,
        ):
            self._route_r0_candidate(_c32, books=books, now_ts=now_ts)

        # 7. PCL-091 Wave-7 Pure-R0 Tracks (`R0_33` Tennis, `R0_34` Soccer DC/Clean Sheet, `R0_35` Player-Prop Ladder)
        for _c33 in evaluate_r0_33_tennis_set_dominance_boxes(
            list((sports_tree_snap or {}).get("tennis") or ()),
            books,
            now_ts=now_ts,
            parse_json_list_fn=_parse_json_list_field,
            extract_tokens_fn=extract_yes_no_tokens,
            nav_usd=self.nav_usd,
            headroom_fn=_r0_hr,
        ):
            self._route_r0_candidate(_c33, books=books, now_ts=now_ts)

        for _c34 in evaluate_r0_34_soccer_dc_and_clean_sheet_boxes(
            soccer_paired_events,
            books,
            now_ts=now_ts,
            parse_json_list_fn=_parse_json_list_field,
            extract_tokens_fn=extract_yes_no_tokens,
            nav_usd=self.nav_usd,
            headroom_fn=_r0_hr,
        ):
            self._route_r0_candidate(_c34, books=books, now_ts=now_ts)

        if prop_markets:
            for _c35 in evaluate_r0_35_player_prop_monotonicity_boxes(
                prop_markets,
                books,
                now_ts=now_ts,
                parse_prop_fn=parse_pm_player_prop_question,
                parse_json_list_fn=_parse_json_list_field,
                extract_tokens_fn=extract_yes_no_tokens,
                nav_usd=self.nav_usd,
                headroom_fn=_r0_hr,
            ):
                self._route_r0_candidate(_c35, books=books, now_ts=now_ts)

        # 8. PCL-095 Wave-8 Pure-R0 Post-Clinch Official Actuals (`R0_36` Box Office Mojo + Steam Peak)
        if (box_office_snap and box_office_snap.get("is_actual")) or steam_counts:
            _bo_pool = list(box_office_markets) + list(top_ev_mkts) + list(closing_markets)
            for _c36 in evaluate_r0_36_box_office_and_steam_locks(
                _bo_pool,
                box_office_snap or {},
                steam_counts or {},
                books,
                now_ts=now_ts,
                extract_tokens_fn=extract_yes_no_tokens,
                nav_usd=self.nav_usd,
                headroom_fn=_r0_hr,
            ):
                self._route_r0_candidate(_c36, books=books, now_ts=now_ts)

    def _eval_t3e_metar_market(
        self,
        m: Mapping[str, Any],
        *,
        eid: str,
        books: Mapping[str, L2BookSnapshot],
        metar_obs: Mapping[str, Mapping[str, Mapping[str, Any]]],
        now_ts: float,
    ) -> None:
        """PCL-050: Live airport METAR daily-high physical lock (`KMIA` hard-excluded)."""
        if not metar_obs:
            return
        mid = str(m.get("id") or "")
        q = str(m.get("question") or "")
        ql = q.lower()
        if not mid or mid in FROZEN_KMIA_MARKET_IDS or "miami" in ql or "kmia" in ql:
            return
        if not (("temperature" in ql or "°f" in ql or "°c" in ql) and "lowest" not in ql and "low temperature" not in ql):
            return
        yt, nt = extract_yes_no_tokens(m)
        if not yt or not nt or (nt not in books and yt not in books):
            return
        nb = books.get(nt) or L2BookSnapshot(token_id=nt, bids=[], asks=[], ts=now_ts)
        yb = books.get(yt)
        vol = sf(m.get("volumeNum", m.get("volume")))
        d_ymd = extract_question_date_ymd(q, str(m.get("endDate") or ""), ref_ts=now_ts)
        if not d_ymd:
            return
        # PCL-070: Fail-closed official Gamma `resolutionSource` METAR ICAO verification!
        # Reject non-METAR oracles (e.g., Hong Kong Observatory `hko.gov.hk`) and enforce exact
        # `st_code == res_icao` whenever `aviationweather.gov/api/data/metar?ids=XXXX` is present.
        res_src = str(m.get("resolutionSource") or "").strip()
        res_src_l = res_src.lower()
        if "hko.gov.hk" in res_src_l or "hong kong observatory" in res_src_l:
            self._bump_track_diag("T3E", "non_metar_oracle")
            return
        res_icao = ""
        _m_icao = re.search(r"aviationweather\.gov/api/data/metar\?ids=([A-Z0-9]{4})\b", res_src, re.IGNORECASE)
        if _m_icao:
            res_icao = _m_icao.group(1).upper()
            if res_icao == "KMIA" or res_icao == "HKO":
                self._bump_track_diag("T3E", "blocked_oracle_icao")
                return
            if res_icao not in GLOBAL_WEATHER_STATIONS:
                self._bump_track_diag("T3E", "unverified_oracle_icao")
                return
        matched_st = ""
        if res_icao:
            matched_st = res_icao
        else:
            for cand_st, (_, _, aliases) in GLOBAL_WEATHER_STATIONS.items():
                if cand_st in ("KMIA", "HKO"):
                    continue
                if any(al in ql for al in aliases):
                    matched_st = cand_st
                    break
        if not matched_st:
            return
        for st_code in (matched_st,):
            obs_day = (metar_obs.get(st_code) or {}).get(d_ymd)
            if not isinstance(obs_day, Mapping):
                self._bump_track_diag("T3E", "no_metar_for_date")
                break
            fkey = f"METAR:{st_code}:{d_ymd}"
            headroom = max(0.0, self.nav_usd * 0.15 - self._factor_exposure_usd(fkey))
            _min_lh = obs_day.get("min_local_hour")
            _min_lh_v = sf(_min_lh) if _min_lh is not None else None
            _is_today_v = bool(obs_day.get("is_today", True))
            _has_maint_v = bool(obs_day.get("has_maintenance_flag", False))
            _obs_cnt_v = int(sf(obs_day.get("obs_count"), 0))
            _obs_max_c = sf(obs_day.get("max_c"), -999.0)
            # PCL-069: Record physical METAR fair prob into sidecar ONLY with verified obs_count >= 1 & no `$` maint!
            _parsed_t3e = parse_temp_bucket_with_tails_c(q)
            if _parsed_t3e is not None and (not _has_maint_v) and _obs_cnt_v >= 1 and _obs_max_c > -90.0 and (_is_today_v or _obs_cnt_v >= 4):
                _lo_c, _hi_c, _is_lo_t, _is_hi_t = _parsed_t3e
                if _is_hi_t and _obs_max_c >= (_lo_c + 1.0):
                    self._record_live_fair_prob(mid, 0.994, now_ts, "T3E_LIVE_METAR_WEATHER_LOCK")
                elif (not _is_hi_t) and _obs_max_c >= (_hi_c + 1.0):
                    self._record_live_fair_prob(mid, 0.006, now_ts, "T3E_LIVE_METAR_WEATHER_LOCK")
            c_m = evaluate_t3e_live_metar_weather_lock(
                station=st_code,
                date_tag=d_ymd,
                market_id=mid,
                question=q,
                local_obs_max_c=sf(obs_day.get("max_c")),
                latest_temp_c=sf(obs_day.get("latest_c")),
                local_hour=sf(obs_day.get("local_hour")),
                obs_count=int(sf(obs_day.get("obs_count"), 0)),
                no_book=nb,
                yes_book=yb,
                volume_usd=vol,
                fees_enabled=m.get("feesEnabled"),
                fee_type=m.get("feeType"),
                nav_usd=self.nav_usd,
                factor_headroom_usd=headroom,
                min_local_hour=_min_lh_v,
                is_today=_is_today_v,
                has_maintenance_flag=_has_maint_v,
            )
            if c_m:
                self._bump_track_diag("T3E", "passed")
                side_3e = str(c_m.get("side") or "NO").upper()
                tok_3e = yt if side_3e == "YES" else nt
                bk_3e = books.get(tok_3e)
                if bk_3e is not None:
                    q_key_3e = f"3E_Q_{mid}" if side_3e == "NO" else f"3E_Q_{mid}_YES"
                    p_key_3e = f"3E_{mid}" if side_3e == "NO" else f"3E_{mid}_YES"
                    if str(c_m.get("execution_mode") or "").upper() == "POST_ONLY_MAKER":
                        self._post_maker_shadow_quote("T3E_LIVE_METAR_WEATHER_LOCK", q_key_3e, c_m, tok_3e, now_ts)
                    else:
                        self._open_shadow_position("T3E_LIVE_METAR_WEATHER_LOCK", p_key_3e, c_m, tok_3e, bk_3e.midpoint, now_ts)
            else:
                self._bump_track_diag("T3E", "no_lock_or_edge")
            c_m_live = c_m
            if c_m_live is None and headroom < (self.nav_usd * 0.05):
                c_m_live = evaluate_t3e_live_metar_weather_lock(
                    station=st_code,
                    date_tag=d_ymd,
                    market_id=mid,
                    question=q,
                    local_obs_max_c=sf(obs_day.get("max_c")),
                    latest_temp_c=sf(obs_day.get("latest_c")),
                    local_hour=sf(obs_day.get("local_hour")),
                    obs_count=int(sf(obs_day.get("obs_count"), 0)),
                    no_book=nb,
                    yes_book=yb,
                    volume_usd=vol,
                    fees_enabled=m.get("feesEnabled"),
                    fee_type=m.get("feeType"),
                    nav_usd=self.nav_usd,
                    factor_headroom_usd=None,
                    min_local_hour=_min_lh_v,
                    is_today=_is_today_v,
                    has_maintenance_flag=_has_maint_v,
                )
            if c_m_live:
                side_3el = str(c_m_live.get("side") or "NO").upper()
                tok_3el = yt if side_3el == "YES" else nt
                self._emit_generic_barbell_live_signal(
                    "T3E_LIVE_METAR_WEATHER_LOCK",
                    sig_prefix="BB_T3E",
                    cand=c_m_live,
                    m=m,
                    eid=eid,
                    tok=tok_3el,
                    category="weather",
                    now_ts=now_ts,
                )
            break

    def _eval_t4a_and_t4b_ladders(
        self,
        markets: Sequence[Mapping[str, Any]],
        *,
        books: Mapping[str, L2BookSnapshot],
        now_ts: float,
        deribit_snap: Optional[Mapping[str, Mapping[str, Any]]] = None,
    ) -> None:
        """
        PCL-050: Groups short-dated (`0.5–14d`) cumulative `"above $K"` and `"between $K1 and $K2"`
        markets by `(asset, date_ymd)` and evaluates:
          - `T4A_CRYPTO_RANGE_VS_ABOVE_PARITY`: `P(K1 < S < K2) = P(S > K1) - P(S > K2)`
          - `T4B_STRIKE_LADDER_CONVEXITY_RV`: Vol-free log-strike probit convexity butterfly.
        """
        above_groups: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
        range_groups: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
        seen_mids: Set[str] = set()

        for m in markets:
            mid = str(m.get("id") or "")
            if not mid or mid in seen_mids or mid in FROZEN_KMIA_MARKET_IDS:
                continue
            yt, nt = extract_yes_no_tokens(m)
            if not yt or not nt or yt not in books or nt not in books:
                continue
            end_ts = parse_iso_ts(m.get("endDate"))
            tte_d = (end_ts - now_ts) / 86400.0
            if not (0.5 <= tte_d <= 14.0):
                continue
            q = str(m.get("question") or "")
            d_ymd = extract_question_date_ymd(q, str(m.get("endDate") or ""), ref_ts=now_ts)
            if not d_ymd:
                continue
            vol = sf(m.get("volumeNum", m.get("volume")))
            seen_mids.add(mid)

            # Classify as crypto range, crypto above, altcoin range/above, or equity above
            pr = parse_crypto_range_question(q)
            if pr is not None:
                asset, lo, hi = pr
                range_groups.setdefault((asset, d_ymd), []).append({
                    "m": m, "market_id": mid, "question": q, "asset": asset, "category": "crypto",
                    "lo": lo, "hi": hi, "end_ts": end_ts, "tte_days": tte_d, "volume_usd": vol,
                    "yes_token": yt, "no_token": nt, "yes_book": books[yt], "no_book": books[nt],
                })
                continue
            ps = parse_crypto_strike_question(q)
            if ps is not None:
                asset, k_v, direc, is_exp = ps
                if is_exp and direc == "UP":
                    above_groups.setdefault((asset, d_ymd), []).append({
                        "m": m, "market_id": mid, "question": q, "asset": asset, "category": "crypto",
                        "strike": k_v, "end_ts": end_ts, "tte_days": tte_d, "volume_usd": vol,
                        "fees_enabled": m.get("feesEnabled"), "fee_type": m.get("feeType"),
                        "yes_token": yt, "no_token": nt, "yes_book": books[yt], "no_book": books[nt],
                    })
                continue
            pa = parse_altcoin_question(q)
            if pa is not None:
                asset, k_lo, k_hi, direc, is_exp = pa
                if is_exp and k_hi is not None:
                    range_groups.setdefault((asset, d_ymd), []).append({
                        "m": m, "market_id": mid, "question": q, "asset": asset, "category": "crypto",
                        "lo": k_lo, "hi": k_hi, "end_ts": end_ts, "tte_days": tte_d, "volume_usd": vol,
                        "yes_token": yt, "no_token": nt, "yes_book": books[yt], "no_book": books[nt],
                    })
                elif is_exp and direc == "UP":
                    above_groups.setdefault((asset, d_ymd), []).append({
                        "m": m, "market_id": mid, "question": q, "asset": asset, "category": "crypto",
                        "strike": k_lo, "end_ts": end_ts, "tte_days": tte_d, "volume_usd": vol,
                        "fees_enabled": m.get("feesEnabled"), "fee_type": m.get("feeType"),
                        "yes_token": yt, "no_token": nt, "yes_book": books[yt], "no_book": books[nt],
                    })
                continue
            pe = parse_equity_commodity_question(q)
            if pe is not None:
                ticker, k_lo, k_hi, direc, is_exp = pe
                if is_exp and k_hi is None and direc == "UP":
                    above_groups.setdefault((ticker, d_ymd), []).append({
                        "m": m, "market_id": mid, "question": q, "asset": ticker, "category": "finance",
                        "strike": k_lo, "end_ts": end_ts, "tte_days": tte_d, "volume_usd": vol,
                        "fees_enabled": m.get("feesEnabled"), "fee_type": m.get("feeType"),
                        "yes_token": yt, "no_token": nt, "yes_book": books[yt], "no_book": books[nt],
                    })

        # 1. T4A Crypto Range vs Above Parity
        for (asset, d_ymd), rng_list in range_groups.items():
            abv_list = above_groups.get((asset, d_ymd)) or []
            if len(abv_list) < 2:
                continue
            fkey = f"PARITY:{asset}:{d_ymd}"
            headroom = max(0.0, self.nav_usd * 0.12 - self._factor_exposure_usd(fkey))
            for r in rng_list:
                lo_k, hi_k = r["lo"], r["hi"]
                abv_lo = next(
                    (a for a in abv_list if abs(a["strike"] - lo_k) / max(1e-6, lo_k) <= 0.001 and abs(a["end_ts"] - r["end_ts"]) <= 6.0 * 3600.0),
                    None,
                )
                abv_hi = next(
                    (a for a in abv_list if abs(a["strike"] - hi_k) / max(1e-6, hi_k) <= 0.001 and abs(a["end_ts"] - r["end_ts"]) <= 6.0 * 3600.0),
                    None,
                )
                if abv_lo is None or abv_hi is None:
                    self._bump_track_diag("T4A", "no_matching_above_pair")
                    continue
                c_4a = evaluate_t4a_crypto_range_vs_above_parity(
                    asset=asset,
                    date_tag=d_ymd,
                    market_id=r["market_id"],
                    question=r["question"],
                    strike_lo=lo_k,
                    strike_hi=hi_k,
                    above_lo_book=abv_lo["yes_book"],
                    above_hi_book=abv_hi["yes_book"],
                    range_yes_book=r["yes_book"],
                    range_no_book=r["no_book"],
                    volume_usd=r["volume_usd"],
                    above_min_vol_usd=min(abv_lo["volume_usd"], abv_hi["volume_usd"]),
                    tte_days=r["tte_days"],
                    fees_enabled=r["m"].get("feesEnabled"),
                    fee_type=r["m"].get("feeType"),
                    nav_usd=self.nav_usd,
                    factor_headroom_usd=headroom,
                )
                if c_4a:
                    self._bump_track_diag("T4A", "passed")
                    tok = r["yes_token"] if c_4a["side"] == "YES" else r["no_token"]
                    bk = r["yes_book"] if c_4a["side"] == "YES" else r["no_book"]
                    self._open_shadow_position(
                        "T4A_CRYPTO_RANGE_VS_ABOVE_PARITY", f"4A_{r['market_id']}_{c_4a['side']}", c_4a, tok, bk.midpoint, now_ts
                    )
                    self._emit_generic_barbell_live_signal(
                        "T4A_CRYPTO_RANGE_VS_ABOVE_PARITY",
                        sig_prefix="BB_T4A",
                        cand=c_4a,
                        m=r["m"],
                        eid=str(r["m"].get("_event_id") or r["market_id"]),
                        tok=tok,
                        category="crypto",
                        now_ts=now_ts,
                    )
                else:
                    self._bump_track_diag("T4A", "edge_or_spread")

        # 2. T4B Strike-Ladder Log-Probit Convexity RV
        for (asset, d_ymd), abv_list in above_groups.items():
            # Keep rungs sharing the dominant end_ts (within 6h) so mixed noon/midnight ladders never collide
            if len(abv_list) < 3:
                continue
            ref_end = sorted(a["end_ts"] for a in abv_list)[len(abv_list) // 2]
            aligned = [a for a in abv_list if abs(a["end_ts"] - ref_end) <= 6.0 * 3600.0]
            if len(aligned) < 3:
                continue
            # PCL-069: Deribit asset snapshot for wing-disagreement veto (`BTC`/`ETH`/`SOL`/`XRP`/`HYPE`/`AVAX`)
            _ds_4b = (deribit_snap or {}).get(str(asset).upper()) if isinstance(deribit_snap, Mapping) else None

            def _is_t4b_deribit_wing_vetoed(cand_4b: Mapping[str, Any]) -> bool:
                if not isinstance(_ds_4b, Mapping):
                    return False
                k_c = sf(cand_4b.get("strike"), 0.0)
                tte_c = sf(cand_4b.get("tte_days"), 0.0)
                if k_c <= 0.0 or tte_c <= 0.0:
                    rm_c = next((x for x in aligned if x["market_id"] == cand_4b.get("market_id")), None)
                    if rm_c:
                        k_c = k_c or sf(rm_c.get("strike"), 0.0)
                        tte_c = tte_c or sf(rm_c.get("tte_days"), 0.0)
                p_der_yes = _deribit_bl_digital_above_prob(_ds_4b, k_c, tte_c)
                if p_der_yes is None:
                    return False
                side_c = str(cand_4b.get("side") or "YES").upper()
                p_der_side = p_der_yes if side_c == "YES" else (1.0 - p_der_yes)
                p_side_4b = sf(cand_4b.get("p_model"), 0.0)
                return is_t4b_deribit_wing_vetoed(p_side_4b, p_der_side)

            def _is_t4b_blocked_by_t4c(cand_4b: Mapping[str, Any]) -> bool:
                k_c = sf(cand_4b.get("strike"), 0.0)
                tte_c = sf(cand_4b.get("tte_days"), 0.0)
                if k_c <= 0.0 or tte_c <= 0.0:
                    rm_c = next((x for x in aligned if x["market_id"] == cand_4b.get("market_id")), None)
                    if rm_c:
                        k_c = k_c or sf(rm_c.get("strike"), 0.0)
                        tte_c = tte_c or sf(rm_c.get("tte_days"), 0.0)
                side_c = str(cand_4b.get("side") or "YES").upper()
                entry_c = sf(cand_4b.get("entry_px"), 0.0)
                if self._is_t4b_blocked_by_t4c_view(
                    market_id=str(cand_4b.get("market_id") or ""),
                    side=side_c,
                    asset=str(asset),
                    strike=k_c,
                    date_tag=str(d_ymd),
                    entry_px=entry_c,
                ):
                    return True
                # Fallback direct Deribit check when _eval_t4a_and_t4b_ladders is called standalone
                if isinstance(_ds_4b, Mapping) and k_c > 0.0 and tte_c > 0.0:
                    p_der_yes = _deribit_bl_digital_above_prob(_ds_4b, k_c, tte_c)
                    if p_der_yes is not None:
                        p_der_side = p_der_yes if side_c == "YES" else (1.0 - p_der_yes)
                        if p_der_side < 0.50 and p_der_side <= entry_c + 0.01:
                            return True
                return False

            # PCL-069: Record probit-interpolated fair prob for interior rungs into live sidecar
            # (guarded against probability-scaled / log-odds Deribit wing distortion so distorted tail bids never poison Bellman exits!)
            _al_s = sorted(aligned, key=lambda x: sf(x.get("strike"), 0.0))
            for _ii in range(1, len(_al_s) - 1):
                _r1, _r2, _r3 = _al_s[_ii - 1], _al_s[_ii], _al_s[_ii + 1]
                _k1, _k2, _k3 = sf(_r1.get("strike")), sf(_r2.get("strike")), sf(_r3.get("strike"))
                _yb1, _yb3 = _r1.get("yes_book"), _r3.get("yes_book")
                if (
                    _k1 > 0.0 and _k1 < _k2 < _k3 and (_k3 / _k1) <= 2.5
                    and isinstance(_yb1, L2BookSnapshot) and isinstance(_yb3, L2BookSnapshot)
                    and _yb1.bids and _yb1.asks and _yb3.bids and _yb3.asks
                    and _yb1.spread <= 0.04 and _yb3.spread <= 0.04
                ):
                    _p1, _p3 = _yb1.midpoint, _yb3.midpoint
                    if 0.03 <= _p3 < _p1 <= 0.97:
                        _w_fp = math.log(_k2 / _k1) / max(1e-9, math.log(_k3 / _k1))
                        _p2_fp = max(0.01, min(0.99, norm_cdf((1.0 - _w_fp) * norm_ppf(_p1) + _w_fp * norm_ppf(_p3))))
                        _p_der_fp = _deribit_bl_digital_above_prob(_ds_4b, _k2, sf(_r2.get("tte_days")))
                        if _p_der_fp is None or (
                            not is_t4b_deribit_wing_vetoed(_p2_fp, _p_der_fp)
                            and not is_t4b_deribit_wing_vetoed(1.0 - _p2_fp, 1.0 - _p_der_fp)
                        ):
                            self._record_live_fair_prob(str(_r2.get("market_id") or ""), _p2_fp, now_ts, "T4B_STRIKE_LADDER_CONVEXITY_RV")
            fkey = f"CONVEX:{asset}:{d_ymd}"
            headroom = max(0.0, self.nav_usd * 0.12 - self._factor_exposure_usd(fkey))
            c_4b = evaluate_t4b_strike_ladder_convexity_rv(
                asset=asset,
                date_tag=d_ymd,
                rungs=aligned,
                nav_usd=self.nav_usd,
                factor_headroom_usd=headroom,
            )
            _t4b_wing_vetoed = False
            if c_4b and _is_t4b_deribit_wing_vetoed(c_4b):
                self._bump_track_diag("T4B", "t4b_deribit_wing_veto")
                c_4b = None
                _t4b_wing_vetoed = True
            elif c_4b and _is_t4b_blocked_by_t4c(c_4b):
                self._bump_track_diag("T4B", "t4b_t4c_contradiction_veto")
                c_4b = None
                _t4b_wing_vetoed = True
            if c_4b:
                self._bump_track_diag("T4B", "passed")
                rm = next((x for x in aligned if x["market_id"] == c_4b["market_id"]), None)
                if rm:
                    tok = rm["yes_token"] if c_4b["side"] == "YES" else rm["no_token"]
                    bk = rm["yes_book"] if c_4b["side"] == "YES" else rm["no_book"]
                    self._open_shadow_position(
                        "T4B_STRIKE_LADDER_CONVEXITY_RV", f"4B_{rm['market_id']}_{c_4b['side']}", c_4b, tok, bk.midpoint, now_ts
                    )
            elif not _t4b_wing_vetoed:
                self._bump_track_diag("T4B", "smooth_or_spread")
            # PCL-068: Decouple live T4B signal emission from shadow virtual factor cap!
            c_4b_live = c_4b
            if (not _t4b_wing_vetoed) and c_4b_live is None and headroom < (self.nav_usd * 0.05):
                c_4b_live = evaluate_t4b_strike_ladder_convexity_rv(
                    asset=asset,
                    date_tag=d_ymd,
                    rungs=aligned,
                    nav_usd=self.nav_usd,
                    factor_headroom_usd=None,
                )
                if c_4b_live and _is_t4b_deribit_wing_vetoed(c_4b_live):
                    self._bump_track_diag("T4B", "t4b_deribit_wing_veto")
                    c_4b_live = None
                elif c_4b_live and _is_t4b_blocked_by_t4c(c_4b_live):
                    self._bump_track_diag("T4B", "t4b_t4c_contradiction_veto")
                    c_4b_live = None
            if c_4b_live:
                rm_l = next((x for x in aligned if x["market_id"] == c_4b_live["market_id"]), None)
                if rm_l:
                    tok_l = rm_l["yes_token"] if c_4b_live["side"] == "YES" else rm_l["no_token"]
                    self._emit_generic_barbell_live_signal(
                        "T4B_STRIKE_LADDER_CONVEXITY_RV",
                        sig_prefix="BB_T4B",
                        cand=c_4b_live,
                        m=rm_l["m"],
                        eid=str(rm_l["m"].get("_event_id") or rm_l["market_id"]),
                        tok=tok_l,
                        category=str(rm_l.get("category") or "crypto"),
                        now_ts=now_ts,
                    )

    def _is_t4b_blocked_by_t4c_view(
        self,
        *,
        market_id: str,
        side: str,
        asset: str,
        strike: float,
        date_tag: str,
        entry_px: float,
    ) -> bool:
        """
        Enforces `T4C` Deribit IV priority & cross-track contradiction suppression:
        blocks `T4B` when `T4C` emitted an opposing signal or Deribit IV prices the
        opposite side as higher-value on the same `(market_id / underlying / strike)`.
        """
        views = getattr(self, "_cycle_t4c_views", None)
        if not isinstance(views, Mapping) or not views:
            return False
        side_u = str(side or "YES").upper()
        keys: List[str] = []
        if market_id:
            keys.append(f"MID:{market_id}")
        if asset and strike > 0.0:
            if date_tag:
                keys.append(f"STRIKE:{asset.upper()}:{round(float(strike), 4)}:{date_tag}")
            keys.append(f"ASSET_STRIKE:{asset.upper()}:{round(float(strike), 4)}")
        for vk in keys:
            rec = views.get(vk)
            if not isinstance(rec, Mapping):
                continue
            sig_side = str(rec.get("signal_side") or "").upper()
            if sig_side in ("YES", "NO") and sig_side != side_u:
                return True
            p_yes = rec.get("p_yes")
            if p_yes is not None:
                p_der_side = float(p_yes) if side_u == "YES" else (1.0 - float(p_yes))
                if p_der_side < 0.50 and p_der_side <= float(entry_px) + 0.01:
                    return True
        return False

    def _eval_t4c_midrange_deribit_market(
        self,
        m: Mapping[str, Any],
        *,
        eid: str,
        books: Mapping[str, L2BookSnapshot],
        deribit_snap: Mapping[str, Mapping[str, Any]],
        now_ts: float,
    ) -> None:
        """PCL-050 / PCL-069: Belly (`0.18–0.85`) Deribit Smile-IV Pricing (`YES` & `NO`, BTC/ETH + USDC linear SOL/XRP/HYPE/AVAX)."""
        if not deribit_snap:
            return
        mid = str(m.get("id") or "")
        q = str(m.get("question") or "")
        if not mid or mid in FROZEN_KMIA_MARKET_IDS:
            return
        parsed_dc = _parse_deribit_crypto_market(q)
        if parsed_dc is None or not parsed_dc[4]:  # expiry digitals & ranges ONLY
            return
        asset, strike, strike_hi, direction, _ = parsed_dc
        if asset == "TRX":  # PCL-095: keep TRX_USDC shadow-only inside T9K until graduated
            return
        iv_strike = math.sqrt(strike * strike_hi) if (strike_hi is not None and strike_hi > strike) else strike
        ds = deribit_snap.get(asset)
        if not isinstance(ds, Mapping):
            return
        yt, nt = extract_yes_no_tokens(m)
        end_ts = parse_iso_ts(m.get("endDate"))
        tte_d = (end_ts - now_ts) / 86400.0
        _live_open_mids_4c, _ = self._load_live_open_market_and_token_ids()
        _is_live_open_4c = bool(mid in _live_open_mids_4c)
        _has_books_4c = bool(yt and nt and yt in books and nt in books)
        # PCL-104: Keep recording Deribit Breeden-Litzenberger fair probs inside T-12h (`0.005 <= tte_d < 0.5`,
        # ~7m..12h) strictly for held live open positions (`T4C` & paused legacy `T4B` salvage fallback),
        # without ever emitting sub-12h entry signals or requiring Polymarket L2 books to be present.
        _open_fp_only_4c = bool(_is_live_open_4c and (0.005 <= tte_d <= 14.0) and (tte_d < 0.5 or not _has_books_4c))
        if not _open_fp_only_4c:
            if not _has_books_4c:
                return
            if not (0.5 <= tte_d <= 14.0):
                return
        if strike_hi is not None:
            iv, d_sigma_dk, iv_lo, iv_hi, dk_usd = lookup_deribit_iv_and_skew(ds, strike, tte_d)
            iv_u, d_sigma_dk_u, iv_u_lo, iv_u_hi, dk_usd_u = lookup_deribit_iv_and_skew(ds, strike_hi, tte_d)
            if iv is None or iv_u is None:
                return
        else:
            iv, d_sigma_dk, iv_lo, iv_hi, dk_usd = lookup_deribit_iv_and_skew(ds, iv_strike, tte_d)
            if iv is None:
                return
            iv_u, d_sigma_dk_u, iv_u_lo, iv_u_hi, dk_usd_u = None, None, None, None, None
        # PCL-069 / PCL-080: Always record EXACT Breeden-Litzenberger smile/skew-adjusted Deribit
        # fair prob (`mult=1.0`, identical to `evaluate_t4c_midrange_deribit_iv_skew`) — never flat
        # unadjusted `N(d2)`, which diverges by 400-1,200 bps under ETH/BTC put skew and triggers
        # false `NEG_EV_SALVAGE_MAKER` exits on healthy T4C entries!
        _spot_4c = sf(ds.get("spot"))
        _p_yes_4c_val: Optional[float] = None
        if _spot_4c > 0.0 and iv > 0.05:
            _p_abv_lo = _bl_digital_above_from_smile(
                spot=_spot_4c,
                strike=strike,
                tte_days=tte_d,
                iv_annual=iv,
                d_sigma_dk=d_sigma_dk,
                iv_lo=iv_lo,
                iv_hi=iv_hi,
                dk_usd=dk_usd,
            )
            if _p_abv_lo is not None:
                if strike_hi is not None and strike_hi > strike and iv_u is not None and iv_u > 0.05:
                    _hi_slope_4c = (
                        d_sigma_dk_u
                        if d_sigma_dk_u is not None
                        else (d_sigma_dk if (iv_u_lo is None and iv_u_hi is None) else None)
                    )
                    _p_abv_hi = _bl_digital_above_from_smile(
                        spot=_spot_4c,
                        strike=float(strike_hi),
                        tte_days=tte_d,
                        iv_annual=iv_u,
                        d_sigma_dk=_hi_slope_4c,
                        iv_lo=iv_u_lo,
                        iv_hi=iv_u_hi,
                        dk_usd=dk_usd_u,
                    )
                    _p_yes_4c = max(0.001, min(0.999, _p_abv_lo - (_p_abv_hi if _p_abv_hi is not None else 0.0)))
                elif direction.upper() == "UP":
                    _p_yes_4c = max(0.001, min(0.999, _p_abv_lo))
                else:
                    _p_yes_4c = max(0.001, min(0.999, 1.0 - _p_abv_lo))
                _p_yes_4c_val = _p_yes_4c
                if str(m.get("umaResolutionStatus") or "").strip().lower() != "disputed":
                    self._record_live_fair_prob(mid, _p_yes_4c, now_ts, "T4C_MIDRANGE_DERIBIT_IV_SKEW")
        if _open_fp_only_4c:
            return
        _exp_tag_4c = extract_question_date_ymd(q, str(m.get("endDate") or ""), ref_ts=now_ts)
        fkey = f"DER_SKEW:{asset}"
        headroom = max(0.0, self.nav_usd * 0.15 - self._factor_exposure_usd(fkey))
        c_4c = evaluate_t4c_midrange_deribit_iv_skew(
            market_id=mid,
            asset=asset,
            question=q,
            spot=sf(ds.get("spot")),
            strike=strike,
            iv_annual=iv,
            tte_days=tte_d,
            direction=direction,
            yes_book=books[yt],
            no_book=books[nt],
            volume_usd=sf(m.get("volumeNum", m.get("volume"))),
            fees_enabled=m.get("feesEnabled"),
            fee_type=m.get("feeType"),
            nav_usd=self.nav_usd,
            factor_headroom_usd=headroom,
            strike_hi=strike_hi,
            expiry_date_tag=_exp_tag_4c,
            iv_slope_d_sigma_dK=d_sigma_dk,
            iv_smile_lo=iv_lo,
            iv_smile_hi=iv_hi,
            smile_dk_usd=dk_usd,
            iv_hi_annual=iv_u,
            iv_hi_slope_d_sigma_dK=d_sigma_dk_u,
            iv_hi_smile_lo=iv_u_lo,
            iv_hi_smile_hi=iv_u_hi,
            hi_smile_dk_usd=dk_usd_u,
        )
        if c_4c:
            self._bump_track_diag("T4C", "passed")
            tok = yt if c_4c["side"] == "YES" else nt
            bk = books[tok]
            if str(c_4c.get("execution_mode") or "").upper() == "POST_ONLY_MAKER":
                self._post_maker_shadow_quote(
                    "T4C_MIDRANGE_DERIBIT_IV_SKEW", f"4C_Q_{mid}_{c_4c['side']}", c_4c, tok, now_ts
                )
            else:
                self._open_shadow_position(
                    "T4C_MIDRANGE_DERIBIT_IV_SKEW", f"4C_{mid}_{c_4c['side']}", c_4c, tok, bk.midpoint, now_ts
                )
        else:
            self._bump_track_diag("T4C", "edge_or_band")
        # PCL-068: Decouple live T4C signal emission from shadow virtual DER_SKEW factor cap!
        c_4c_live = c_4c
        if c_4c_live is None and headroom < (self.nav_usd * 0.05):
            c_4c_live = evaluate_t4c_midrange_deribit_iv_skew(
                market_id=mid,
                asset=asset,
                question=q,
                spot=sf(ds.get("spot")),
                strike=strike,
                iv_annual=iv,
                tte_days=tte_d,
                direction=direction,
                yes_book=books[yt],
                no_book=books[nt],
                volume_usd=sf(m.get("volumeNum", m.get("volume"))),
                fees_enabled=m.get("feesEnabled"),
                fee_type=m.get("feeType"),
                nav_usd=self.nav_usd,
                factor_headroom_usd=None,
                strike_hi=strike_hi,
                expiry_date_tag=_exp_tag_4c,
                iv_slope_d_sigma_dK=d_sigma_dk,
                iv_smile_lo=iv_lo,
                iv_smile_hi=iv_hi,
                smile_dk_usd=dk_usd,
                iv_hi_annual=iv_u,
                iv_hi_slope_d_sigma_dK=d_sigma_dk_u,
                iv_hi_smile_lo=iv_u_lo,
                iv_hi_smile_hi=iv_u_hi,
                hi_smile_dk_usd=dk_usd_u,
            )
        _t4c_sig_side = str((c_4c_live or c_4c or {}).get("side") or "").upper() or None
        _views = getattr(self, "_cycle_t4c_views", None)
        if not isinstance(_views, dict):
            _views = {}
            self._cycle_t4c_views = _views
        if _p_yes_4c_val is not None or _t4c_sig_side is not None:
            _vrec = {
                "p_yes": _p_yes_4c_val if direction.upper() == "UP" or strike_hi is not None else (1.0 - _p_yes_4c_val if _p_yes_4c_val is not None else None),
                "signal_side": _t4c_sig_side,
                "ts": float(now_ts),
            }
            _views[f"MID:{mid}"] = _vrec
            if strike_hi is None and direction.upper() == "UP":
                _views[f"STRIKE:{asset.upper()}:{round(float(strike), 4)}:{_exp_tag_4c}"] = _vrec
                _views[f"ASSET_STRIKE:{asset.upper()}:{round(float(strike), 4)}"] = _vrec
        if c_4c_live:
            tok_l = yt if c_4c_live["side"] == "YES" else nt
            self._emit_generic_barbell_live_signal(
                "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                sig_prefix="BB_T4C",
                cand=c_4c_live,
                m=m,
                eid=eid,
                tok=tok_l,
                category="crypto",
                now_ts=now_ts,
            )

    def _eval_t4d_flb_negrisk_event(
        self,
        ev: Mapping[str, Any],
        *,
        books: Mapping[str, L2BookSnapshot],
        now_ts: float,
    ) -> None:
        """
        T4D Favorite-Longshot-Bias NO Harvester:
          1. Closed Multi-Outcome NegRisk Power-Law De-Vig Taker `BUY NO` (original PCL-050 path).
          2. Tier-2 Upgrade: `0%`-Fee `POST_ONLY_MAKER` Retail Tail-NO (`$0.91–$0.97` NO bids)
             across BOTH binary & NegRisk calm `0%`/`1%`-fee Geopolitics, Politics, Economics,
             Culture, Mentions, and Crypto markets (`<= 30d` TTE, `<= 2%` NAV, early `$0.990` recycle).
        """
        if self._is_track_paused("T4D_FAVORITE_LONGSHOT_BIAS_NO"):
            return
        eid = str(ev.get("id") or "")
        title = str(ev.get("title") or "")
        if not eid:
            return
        mkts = [m for m in (ev.get("markets") or []) if isinstance(m, Mapping) and not m.get("closed")]
        if not mkts:
            return
        fkey = f"FLB_NR:{eid}"
        headroom = max(0.0, self.nav_usd * 0.12 - self._factor_exposure_usd(fkey))

        # Path A: Closed non-augmented NegRisk slate taker power-law de-vig
        c_4d: Optional[Dict[str, Any]] = None
        tok_by_mid: Dict[str, Tuple[str, Mapping[str, Any]]] = {}
        if (
            ev.get("negRisk") is True
            and not bool(ev.get("negRiskAugmented"))
            and not any(w in title.lower() for w in _FLB_EXCL_WORDS)
            and (4 <= len(mkts) <= 25)
        ):
            outcomes_data: List[Dict[str, Any]] = []
            complete_slate = True
            for m in mkts:
                mid = str(m.get("id") or "")
                yt, nt = extract_yes_no_tokens(m)
                if not mid or not yt or not nt or yt not in books or nt not in books:
                    complete_slate = False
                    break
                tte_d = (parse_iso_ts(m.get("endDate")) - now_ts) / 86400.0
                outcomes_data.append({
                    "market_id": mid,
                    "question": str(m.get("question") or ""),
                    "yes_book": books[yt],
                    "no_book": books[nt],
                    "volume_usd": sf(m.get("volumeNum", m.get("volume"))),
                    "tte_days": tte_d,
                    "fees_enabled": m.get("feesEnabled"),
                    "fee_type": m.get("feeType"),
                })
                tok_by_mid[mid] = (nt, m)
            if complete_slate and outcomes_data:
                c_4d = evaluate_t4d_favorite_longshot_bias_no(
                    event_id=eid,
                    title=title,
                    neg_risk=True,
                    neg_risk_augmented=False,
                    outcomes_data=outcomes_data,
                    nav_usd=self.nav_usd,
                    factor_headroom_usd=headroom,
                )
        if c_4d:
            self._bump_track_diag("T4D", "passed")
            nt, m_hit = tok_by_mid[c_4d["market_id"]]
            self._open_shadow_position(
                "T4D_FAVORITE_LONGSHOT_BIAS_NO", f"4D_{c_4d['market_id']}", c_4d, nt, books[nt].midpoint, now_ts
            )
            self._emit_generic_barbell_live_signal(
                "T4D_FAVORITE_LONGSHOT_BIAS_NO",
                sig_prefix="BB_T4D",
                cand=c_4d,
                m=m_hit,
                eid=eid,
                tok=nt,
                category="general",
                now_ts=now_ts,
            )
            return

        # Path B: `0%`-Fee `POST_ONLY_MAKER` Retail Tail-NO (`$0.91–$0.97` bids, binary & NegRisk, `<= 1` per event)
        best_mkr: Optional[Tuple[Dict[str, Any], str, Mapping[str, Any]]] = None
        for m in mkts:
            mid = str(m.get("id") or "")
            yt, nt = extract_yes_no_tokens(m)
            if not mid or not yt or not nt or yt not in books or nt not in books:
                continue
            tte_d = (parse_iso_ts(m.get("endDate")) - now_ts) / 86400.0
            dp5 = self._update_price_delta_5m(nt, books[nt].midpoint, now_ts)
            cand_m = evaluate_t4d_maker_tail_no(
                event_id=eid,
                market_id=mid,
                question=str(m.get("question") or title),
                yes_book=books[yt],
                no_book=books[nt],
                volume_usd=sf(m.get("volumeNum", m.get("volume"))),
                tte_days=tte_d,
                fees_enabled=m.get("feesEnabled"),
                fee_type=m.get("feeType"),
                uma_status=str(m.get("umaResolutionStatus") or ""),
                recent_price_delta_5m=dp5,
                nav_usd=self.nav_usd,
                factor_headroom_usd=headroom,
            )
            if cand_m and (best_mkr is None or sf(cand_m.get("edge_bps")) > sf(best_mkr[0].get("edge_bps"))):
                best_mkr = (cand_m, nt, m)
        if best_mkr is not None:
            cm_hit, nt_hit, m_hit = best_mkr
            self._bump_track_diag("T4D", "maker_passed")
            if self._post_maker_shadow_quote(
                "T4D_FAVORITE_LONGSHOT_BIAS_NO",
                f"4D_Q_{cm_hit['market_id']}",
                cm_hit,
                nt_hit,
                now_ts,
            ):
                self._emit_generic_barbell_live_signal(
                    "T4D_FAVORITE_LONGSHOT_BIAS_NO",
                    sig_prefix="BB_T4D_MKR",
                    cand=cm_hit,
                    m=m_hit,
                    eid=eid,
                    tok=nt_hit,
                    category="general",
                    now_ts=now_ts,
                    execution_mode="POST_ONLY_MAKER",
                )
        else:
            self._bump_track_diag("T4D", "overround_or_edge")

    def _eval_t3c_sibling_vacuum_event(
        self,
        ev: Mapping[str, Any],
        *,
        books: Mapping[str, L2BookSnapshot],
        now_ts: float,
    ) -> None:
        """PCL-050: Single-market `>= 8c` crash while `>= 2` event siblings stay `< 1.5c` calm (`HOLD`)."""
        eid = str(ev.get("id") or "")
        mkts = [m for m in (ev.get("markets") or []) if isinstance(m, Mapping) and not m.get("closed")]
        if not eid or len(mkts) < 3:
            return
        if any(str(m.get("sportsMarketType") or "").strip() for m in mkts):
            return
        deltas: List[Tuple[Mapping[str, Any], str, L2BookSnapshot, float, float]] = []
        for m in mkts:
            yt, _ = extract_yes_no_tokens(m)
            if not yt or yt not in books:
                continue
            yb = books[yt]
            if not yb.bids or not yb.asks:
                continue
            res_h = self._update_sibling_mid_history(yt, yb.midpoint, now_ts)
            if res_h is not None:
                prev_m, d_m = res_h
                deltas.append((m, yt, yb, prev_m, d_m))
        if len(deltas) < 3:
            return
        d_utc = datetime.fromtimestamp(now_ts, tz=timezone.utc).strftime("%Y-%m-%d")
        fkey = f"VACUUM:{eid}"
        headroom = max(0.0, self.nav_usd * 0.12 - self._factor_exposure_usd(fkey))
        for idx, (m, yt, yb, prev_m, d_m) in enumerate(deltas):
            if d_m > -0.075:
                continue
            sib_abs = [abs(x[4]) for j, x in enumerate(deltas) if j != idx]
            tte_d = (parse_iso_ts(m.get("endDate")) - now_ts) / 86400.0
            c_3c = evaluate_t3c_sibling_liquidity_vacuum(
                event_id=eid,
                date_tag=d_utc,
                market_id=str(m.get("id") or ""),
                question=str(m.get("question") or ""),
                mid_prev=prev_m,
                yes_book=yb,
                sibling_abs_deltas=sib_abs,
                volume_usd=sf(m.get("volumeNum", m.get("volume"))),
                tte_days=tte_d,
                fees_enabled=m.get("feesEnabled"),
                fee_type=m.get("feeType"),
                nav_usd=self.nav_usd,
                factor_headroom_usd=headroom,
            )
            if c_3c:
                self._bump_track_diag("T3C", "passed")
                self._open_shadow_position(
                    "T3C_SIBLING_LIQUIDITY_VACUUM", f"3C_{c_3c['market_id']}", c_3c, yt, yb.midpoint, now_ts
                )
                self._emit_generic_barbell_live_signal(
                    "T3C_SIBLING_LIQUIDITY_VACUUM",
                    sig_prefix="BB_T3C",
                    cand=c_3c,
                    m=m,
                    eid=eid,
                    tok=yt,
                    category="general",
                    now_ts=now_ts,
                )
            else:
                self._bump_track_diag("T3C", "siblings_moved_or_edge")

    def _eval_t4g_esports_bo3_event(
        self,
        ev: Mapping[str, Any],
        *,
        books: Mapping[str, L2BookSnapshot],
        now_ts: float,
    ) -> None:
        """
        PCL-050 / PCL-070: Pre-match Esports BO3 (asymmetric Map 1+Map 2 or cubic `P = q^2(3-2q)`)
        AND BO5 (`P = q^3(10 - 15q + 6q^2)`) internal math RV with Taker + `0%`-fee Maker fallback.
        """
        eid = str(ev.get("id") or "")
        if bool(ev.get("_is_inplay")):
            self._bump_track_diag("T4G", "inplay_or_no_gst")
            return
        mkts = [m for m in (ev.get("markets") or []) if isinstance(m, Mapping)]
        if not eid or len(mkts) < 2:
            return
        ml_m = next((m for m in mkts if str(m.get("sportsMarketType") or "").lower() == "moneyline"), None)
        if ml_m is None:
            return
        gs_ts = parse_game_start_ts(ml_m.get("gameStartTime"))
        # CRITICAL pre-match guard: exclude in-play matches (live map score breaks pregame math!)
        if gs_ts <= 0.0 or (gs_ts - now_ts) < 120.0:
            self._bump_track_diag("T4G", "inplay_or_no_gst")
            return
        ml_yt, ml_nt = extract_yes_no_tokens(ml_m)
        if not ml_yt or not ml_nt or ml_yt not in books:
            return
        ml_yb = books[ml_yt]
        ml_vol = sf(ml_m.get("volumeNum", ml_m.get("volume")))
        # PCL-069: Lower `ml_vol` floor `$5,000 -> $1,500` when `spread <= 0.04` to unblock pregame BO3/BO5s!
        if not ml_yb.bids or not ml_yb.asks or ml_yb.spread > 0.04 or ml_vol < 1500.0:
            self._bump_track_diag("T4G", "ml_illiquid")
            return
        ml_outs = [str(x).strip().lower() for x in _parse_json_list_field(ml_m.get("outcomes"))]
        if len(ml_outs) != 2:
            return
        p_match_0 = ml_yb.midpoint
        title_l = str(ev.get("title") or "").lower()
        is_bo5 = (str(ev.get("_series_format") or "").lower() == "bo5") or ("bo5" in title_l and "bo3" not in title_l)
        fkey = f"ESPORTS_BO5:{eid}" if is_bo5 else f"ESPORTS_BO3:{eid}"
        headroom = max(0.0, self.nav_usd * 0.12 - self._factor_exposure_usd(fkey))

        # PCL-070: Extract tight pre-match Map 1 & Map 2 midpoints for exact asymmetric BO3 map-pick math!
        bo3_m1_p0: Optional[float] = None
        bo3_m2_p0: Optional[float] = None
        if not is_bo5:
            for cm in mkts:
                csmt = str(cm.get("sportsMarketType") or "").lower()
                if csmt != "child_moneyline":
                    continue
                cql = str(cm.get("question") or "").lower()
                cyt, _ = extract_yes_no_tokens(cm)
                if not cyt or cyt not in books:
                    continue
                cbk = books[cyt]
                if not cbk.bids or not cbk.asks or cbk.spread > 0.04:
                    continue
                couts = [str(x).strip().lower() for x in _parse_json_list_field(cm.get("outcomes"))]
                if len(couts) != 2:
                    continue
                if couts[0] == ml_outs[0] and couts[1] == ml_outs[1]:
                    cp0 = cbk.midpoint
                elif couts[0] == ml_outs[1] and couts[1] == ml_outs[0]:
                    cp0 = 1.0 - cbk.midpoint
                else:
                    continue
                if "game 1" in cql or "map 1" in cql:
                    bo3_m1_p0 = cp0
                elif "game 2" in cql or "map 2" in cql:
                    bo3_m2_p0 = cp0

        for m in mkts:
            smt = str(m.get("sportsMarketType") or "").lower()
            if smt == "moneyline":
                continue
            mid = str(m.get("id") or "")
            q = str(m.get("question") or "")
            ql = q.lower()
            yt, nt = extract_yes_no_tokens(m)
            if not mid or not yt or not nt or yt not in books or nt not in books:
                continue
            outs = [str(x).strip().lower() for x in _parse_json_list_field(m.get("outcomes"))]
            if len(outs) != 2:
                continue
            sub_type = ""
            p_m_eff = p_match_0
            m1_eff = bo3_m1_p0
            m2_eff = bo3_m2_p0
            flipped = False

            def _resolve_hc_halves() -> Optional[Tuple[str, str]]:
                parts = re.split(r"\bvs\.?\b", ql, maxsplit=1)
                if len(parts) != 2:
                    return None
                p0_txt, p1_txt = parts[0], parts[1]
                o0_in_p0 = bool(outs[0] and outs[0] in p0_txt)
                o0_in_p1 = bool(outs[0] and outs[0] in p1_txt)
                o1_in_p0 = bool(outs[1] and outs[1] in p0_txt)
                o1_in_p1 = bool(outs[1] and outs[1] in p1_txt)
                normal_ord = (o0_in_p0 or o1_in_p1) and not (o0_in_p1 or o1_in_p0)
                rev_ord = (o0_in_p1 or o1_in_p0) and not (o0_in_p0 or o1_in_p1)
                if normal_ord:
                    return p0_txt, p1_txt
                if rev_ord:
                    return p1_txt, p0_txt
                return None

            if not is_bo5:
                if smt == "totals" and "2.5" in ql and outs[0] == "over" and outs[1] == "under":
                    sub_type = "TOTAL_OVER_2_5"
                elif smt == "map_handicap" and "1.5" in ql:
                    if outs[0] == ml_outs[1] and outs[1] == ml_outs[0]:
                        p_m_eff = 1.0 - p_match_0
                        flipped = True
                    elif not (outs[0] == ml_outs[0] and outs[1] == ml_outs[1]):
                        continue
                    halves = _resolve_hc_halves()
                    if halves is None:
                        continue
                    o0_half, o1_half = halves
                    if "-1.5" in o0_half and "+1.5" in o1_half:
                        sub_type = "HANDICAP_TEAM0_MINUS_1_5"
                    elif "+1.5" in o0_half and "-1.5" in o1_half:
                        sub_type = "HANDICAP_TEAM1_MINUS_1_5"
                elif smt == "child_moneyline" and any(k in ql for k in ("game 1", "map 1", "game 2", "map 2")):
                    if outs[0] == ml_outs[1] and outs[1] == ml_outs[0]:
                        p_m_eff = 1.0 - p_match_0
                        flipped = True
                    elif not (outs[0] == ml_outs[0] and outs[1] == ml_outs[1]):
                        continue
                    sub_type = "MAP1_WINNER" if ("game 1" in ql or "map 1" in ql) else "MAP2_WINNER"
                if flipped:
                    m1_eff = (1.0 - bo3_m1_p0) if bo3_m1_p0 is not None else None
                    m2_eff = (1.0 - bo3_m2_p0) if bo3_m2_p0 is not None else None
            else:
                if smt == "totals" and outs[0] == "over" and outs[1] == "under":
                    if "3.5" in ql:
                        sub_type = "TOTAL_OVER_3_5"
                    elif "4.5" in ql:
                        sub_type = "TOTAL_OVER_4_5"
                elif smt == "map_handicap" and ("1.5" in ql or "2.5" in ql):
                    if outs[0] == ml_outs[1] and outs[1] == ml_outs[0]:
                        p_m_eff = 1.0 - p_match_0
                    elif not (outs[0] == ml_outs[0] and outs[1] == ml_outs[1]):
                        continue
                    halves = _resolve_hc_halves()
                    if halves is None:
                        continue
                    o0_half, o1_half = halves
                    if "-1.5" in o0_half and "+1.5" in o1_half:
                        sub_type = "HANDICAP_TEAM0_MINUS_1_5"
                    elif "+1.5" in o0_half and "-1.5" in o1_half:
                        sub_type = "HANDICAP_TEAM1_MINUS_1_5"
                    elif "-2.5" in o0_half and "+2.5" in o1_half:
                        sub_type = "HANDICAP_TEAM0_MINUS_2_5"
                    elif "+2.5" in o0_half and "-2.5" in o1_half:
                        sub_type = "HANDICAP_TEAM1_MINUS_2_5"
                elif smt == "child_moneyline" and any(k in ql for k in ("game 1", "map 1", "game 2", "map 2", "game 3", "map 3")):
                    if outs[0] == ml_outs[1] and outs[1] == ml_outs[0]:
                        p_m_eff = 1.0 - p_match_0
                    elif not (outs[0] == ml_outs[0] and outs[1] == ml_outs[1]):
                        continue
                    if "game 1" in ql or "map 1" in ql:
                        sub_type = "MAP1_WINNER"
                    elif "game 2" in ql or "map 2" in ql:
                        sub_type = "MAP2_WINNER"
                    else:
                        sub_type = "MAP3_WINNER"

            if not sub_type:
                continue

            if not is_bo5:
                _q_bo3 = invert_bo3_match_prob(p_m_eff)
                if _q_bo3 is not None:
                    _use_asym_fp = (
                        m1_eff is not None
                        and m2_eff is not None
                        and 0.10 <= m1_eff <= 0.90
                        and 0.10 <= m2_eff <= 0.90
                        and ((m1_eff * m2_eff) - 0.04) <= p_m_eff <= (1.0 - (1.0 - m1_eff) * (1.0 - m2_eff) + 0.04)
                        and sub_type in ("HANDICAP_TEAM0_MINUS_1_5", "HANDICAP_TEAM1_MINUS_1_5", "TOTAL_OVER_2_5")
                    )
                    if _use_asym_fp:
                        _p_fp = (
                            (m1_eff * m2_eff) if sub_type == "HANDICAP_TEAM0_MINUS_1_5"
                            else ((1.0 - (1.0 - m1_eff) * (1.0 - m2_eff)) if sub_type == "HANDICAP_TEAM1_MINUS_1_5"
                            else (m1_eff * (1.0 - m2_eff) + (1.0 - m1_eff) * m2_eff))
                        )
                    else:
                        _p_fp = (
                            (_q_bo3 * _q_bo3) if sub_type == "HANDICAP_TEAM0_MINUS_1_5"
                            else ((1.0 - (1.0 - _q_bo3) ** 2) if sub_type == "HANDICAP_TEAM1_MINUS_1_5"
                            else ((2.0 * _q_bo3 * (1.0 - _q_bo3)) if sub_type == "TOTAL_OVER_2_5" else _q_bo3))
                        )
                    self._record_live_fair_prob(mid, _p_fp, now_ts, "T4G_ESPORTS_BO3_MATH_RV")
                c_4g = evaluate_t4g_esports_bo3_math_rv(
                    event_id=eid,
                    match_p_team0=p_m_eff,
                    sub_market_type=sub_type,
                    market_id=mid,
                    question=q,
                    yes_book=books[yt],
                    no_book=books[nt],
                    volume_usd=sf(m.get("volumeNum", m.get("volume"))),
                    fees_enabled=m.get("feesEnabled"),
                    fee_type=m.get("feeType"),
                    nav_usd=self.nav_usd,
                    factor_headroom_usd=headroom,
                    map1_p_team0=m1_eff,
                    map2_p_team0=m2_eff,
                )
            else:
                _q_bo5 = invert_bo5_match_prob(p_m_eff)
                if _q_bo5 is not None:
                    _q1 = 1.0 - _q_bo5
                    _p_bo5_map = {
                        "TOTAL_OVER_3_5": 3.0 * _q_bo5 * _q1,
                        "TOTAL_OVER_4_5": 6.0 * (_q_bo5 ** 2) * (_q1 ** 2),
                        "HANDICAP_TEAM0_MINUS_1_5": (_q_bo5 ** 3) * (4.0 - 3.0 * _q_bo5),
                        "HANDICAP_TEAM1_MINUS_1_5": 1.0 - (_q1 ** 3) * (1.0 + 3.0 * _q_bo5),
                        "HANDICAP_TEAM0_MINUS_2_5": _q_bo5 ** 3,
                        "HANDICAP_TEAM1_MINUS_2_5": 1.0 - (_q1 ** 3),
                        "MAP1_WINNER": _q_bo5,
                        "MAP2_WINNER": _q_bo5,
                        "MAP3_WINNER": _q_bo5,
                    }
                    if sub_type in _p_bo5_map:
                        self._record_live_fair_prob(mid, _p_bo5_map[sub_type], now_ts, "T4G_ESPORTS_BO3_MATH_RV")
                c_4g = evaluate_t4g_esports_bo5_math_rv(
                    event_id=eid,
                    match_p_team0=p_m_eff,
                    sub_market_type=sub_type,
                    market_id=mid,
                    question=q,
                    yes_book=books[yt],
                    no_book=books[nt],
                    volume_usd=sf(m.get("volumeNum", m.get("volume"))),
                    fees_enabled=m.get("feesEnabled"),
                    fee_type=m.get("feeType"),
                    nav_usd=self.nav_usd,
                    factor_headroom_usd=headroom,
                )

            if c_4g:
                self._bump_track_diag("T4G", "passed")
                tok = yt if c_4g["side"] == "YES" else nt
                bk = books[tok]
                if str(c_4g.get("execution_mode") or "").upper() == "POST_ONLY_MAKER":
                    self._post_maker_shadow_quote(
                        "T4G_ESPORTS_BO3_MATH_RV", f"4G_Q_{mid}_{c_4g['side']}", c_4g, tok, now_ts
                    )
                else:
                    self._open_shadow_position(
                        "T4G_ESPORTS_BO3_MATH_RV", f"4G_{mid}_{c_4g['side']}", c_4g, tok, bk.midpoint, now_ts
                    )
            else:
                self._bump_track_diag("T4G", "edge_or_band")
            c_4g_live = c_4g
            if c_4g_live is None and headroom < (self.nav_usd * 0.05):
                if not is_bo5:
                    c_4g_live = evaluate_t4g_esports_bo3_math_rv(
                        event_id=eid,
                        match_p_team0=p_m_eff,
                        sub_market_type=sub_type,
                        market_id=mid,
                        question=q,
                        yes_book=books[yt],
                        no_book=books[nt],
                        volume_usd=sf(m.get("volumeNum", m.get("volume"))),
                        fees_enabled=m.get("feesEnabled"),
                        fee_type=m.get("feeType"),
                        nav_usd=self.nav_usd,
                        factor_headroom_usd=None,
                        map1_p_team0=m1_eff,
                        map2_p_team0=m2_eff,
                    )
                else:
                    c_4g_live = evaluate_t4g_esports_bo5_math_rv(
                        event_id=eid,
                        match_p_team0=p_m_eff,
                        sub_market_type=sub_type,
                        market_id=mid,
                        question=q,
                        yes_book=books[yt],
                        no_book=books[nt],
                        volume_usd=sf(m.get("volumeNum", m.get("volume"))),
                        fees_enabled=m.get("feesEnabled"),
                        fee_type=m.get("feeType"),
                        nav_usd=self.nav_usd,
                        factor_headroom_usd=None,
                    )
            if c_4g_live:
                tok_4gl = yt if c_4g_live["side"] == "YES" else nt
                self._emit_generic_barbell_live_signal(
                    "T4G_ESPORTS_BO3_MATH_RV",
                    sig_prefix="BB_T4G",
                    cand=c_4g_live,
                    m=m,
                    eid=eid,
                    tok=tok_4gl,
                    category="sports",
                    now_ts=now_ts,
                    execution_mode=str(c_4g_live.get("execution_mode") or "TAKER"),
                    game_start_ts=gs_ts,
                )

    def _eval_t4h_kalshi_oracle(
        self,
        *,
        weather_markets: Sequence[Mapping[str, Any]],
        price_markets: Sequence[Mapping[str, Any]],
        books: Mapping[str, L2BookSnapshot],
        kalshi_snap: Mapping[str, Sequence[Mapping[str, Any]]],
        now_ts: float,
        sports_events: Sequence[Mapping[str, Any]] = (),
        espn_games: Sequence[Mapping[str, Any]] = (),
    ) -> None:
        """
        PCL-050: Read-only Kalshi institutional book oracle -> 100% Polymarket execution (`D-013`).
        Matches:
          (a) exact single-airport weather brackets (`KLAX/KAUS/KDEN/KSEA/KATL/KBOS`), including
              shifted 1°F half-step CDF blend (`0.5*Kalshi[lo-1,lo] + 0.5*Kalshi[hi,hi+1]`)
          (b) exact strike + close-time-aligned (`<= 6h`) BTC/ETH/SPX contracts
          (c) CFTC-regulated Kalshi `KXNBAGAME`/`KXNHLGAME`/`KXNFLGAME` pre-game moneylines!
        """
        if self._is_track_paused("T4H_KALSHI_ORACLE_LAG"):
            return
        k_wx = kalshi_snap.get("weather") or []
        k_px = kalshi_snap.get("price") or []
        k_sp = kalshi_snap.get("sports") or []

        # 1. Exact single-airport US Fahrenheit weather matches (exact + 1°F shifted blend)
        if k_wx:
            wx_index: Dict[Tuple[str, str], List[Mapping[str, Any]]] = {}
            for kr in k_wx:
                wx_index.setdefault((str(kr.get("station") or ""), str(kr.get("date_ymd") or "")), []).append(kr)
            seen_wx: Set[str] = set()
            for m in weather_markets:
                mid = str(m.get("id") or "")
                q = str(m.get("question") or "")
                ql = q.lower()
                if not mid or mid in seen_wx or mid in FROZEN_KMIA_MARKET_IDS or "miami" in ql or "lowest" in ql:
                    continue
                seen_wx.add(mid)
                yt, nt = extract_yes_no_tokens(m)
                if not yt or not nt or yt not in books or nt not in books:
                    continue
                d_ymd = extract_question_date_ymd(q, str(m.get("endDate") or ""), ref_ts=now_ts)
                pf = parse_temp_bucket_f(q)
                if not d_ymd or pf is None:
                    continue
                p_lo, p_hi, p_kind = pf
                matched_st = ""
                for st_code in KALSHI_EXACT_WEATHER_SERIES.values():
                    aliases = GLOBAL_WEATHER_STATIONS.get(st_code, (0.0, 0.0, ()))[2]
                    if any(al in ql for al in aliases):
                        matched_st = st_code
                        break
                if not matched_st:
                    continue
                day_rows = wx_index.get((matched_st, d_ymd), ())
                if not day_rows:
                    continue
                implied = kalshi_weather_bracket_implied_bid_ask(day_rows, p_lo=p_lo, p_hi=p_hi, p_kind=p_kind)
                if implied is None:
                    self._bump_track_diag("T4H", "wx_no_bracket_overlap")
                    continue
                k_bid, k_ask, k_tk = implied
                series_tag = str(day_rows[0].get("series") or matched_st)
                fkey = f"KALSHI:{series_tag}:{d_ymd}"
                headroom = max(0.0, self.nav_usd * 0.12 - self._factor_exposure_usd(fkey))
                c_4h = evaluate_t4h_kalshi_oracle_lag(
                    series_tag=series_tag,
                    date_tag=d_ymd,
                    kalshi_ticker=k_tk,
                    kalshi_yes_bid=k_bid,
                    kalshi_yes_ask=k_ask,
                    market_id=mid,
                    question=q,
                    yes_book=books[yt],
                    no_book=books[nt],
                    volume_usd=sf(m.get("volumeNum", m.get("volume"))),
                    category="weather",
                    fees_enabled=m.get("feesEnabled"),
                    fee_type=m.get("feeType"),
                    nav_usd=self.nav_usd,
                    factor_headroom_usd=headroom,
                )
                if c_4h:
                    self._bump_track_diag("T4H", "passed_wx")
                    tok = yt if c_4h["side"] == "YES" else nt
                    self._open_shadow_position(
                        "T4H_KALSHI_ORACLE_LAG", f"4H_{mid}_{c_4h['side']}", c_4h, tok, books[tok].midpoint, now_ts
                    )
                    self._emit_generic_barbell_live_signal(
                        "T4H_KALSHI_ORACLE_LAG",
                        sig_prefix="BB_T4H",
                        cand=c_4h,
                        m=m,
                        eid=str(m.get("_event_id") or mid),
                        tok=tok,
                        category="weather",
                        now_ts=now_ts,
                    )
                else:
                    self._bump_track_diag("T4H", "wx_edge_or_band")

        # 2. Exact strike + close-time-aligned BTC/ETH/SPX price matches
        if k_px:
            px_index: Dict[str, List[Mapping[str, Any]]] = {}
            for kr in k_px:
                px_index.setdefault(str(kr.get("asset") or ""), []).append(kr)
            seen_px: Set[str] = set()
            for m in price_markets:
                mid = str(m.get("id") or "")
                if not mid or mid in seen_px or mid in FROZEN_KMIA_MARKET_IDS:
                    continue
                seen_px.add(mid)
                yt, nt = extract_yes_no_tokens(m)
                if not yt or not nt or yt not in books or nt not in books:
                    continue
                q = str(m.get("question") or "")
                # PCL-057: Never compare finite range brackets ("between $58k and $60k") against Kalshi "> $58k"!
                if parse_crypto_range_question(q) is not None:
                    self._bump_track_diag("T4H", "px_range_excluded")
                    continue
                end_ts = parse_iso_ts(m.get("endDate"))
                tte_d = (end_ts - now_ts) / 86400.0
                if not (0.05 <= tte_d <= 14.0):
                    continue
                ps = parse_crypto_strike_question(q)
                if ps is None or not ps[3] or ps[2] != "UP":
                    continue
                asset, p_strike, _, _ = ps
                max_dt = 6.0 * 3600.0 if tte_d < 2.0 else 12.0 * 3600.0
                for kr in px_index.get(asset, ()):
                    if str(kr.get("strike_type") or "") != "greater":
                        continue
                    k_strike = sf(kr.get("floor_strike"), 0.0)
                    if k_strike <= 0.0 or abs(k_strike - p_strike) / max(1.0, p_strike) > 0.0025:
                        continue
                    if abs(sf(kr.get("close_ts")) - end_ts) > max_dt:
                        continue
                    d_ymd = str(kr.get("date_ymd") or str(m.get("endDate") or "")[:10])
                    fkey = f"KALSHI:{kr.get('series')}:{d_ymd}"
                    headroom = max(0.0, self.nav_usd * 0.12 - self._factor_exposure_usd(fkey))
                    c_4h = evaluate_t4h_kalshi_oracle_lag(
                        series_tag=str(kr.get("series") or asset),
                        date_tag=d_ymd,
                        kalshi_ticker=str(kr.get("ticker") or ""),
                        kalshi_yes_bid=sf(kr.get("yes_bid")),
                        kalshi_yes_ask=sf(kr.get("yes_ask")),
                        market_id=mid,
                        question=q,
                        yes_book=books[yt],
                        no_book=books[nt],
                        volume_usd=sf(m.get("volumeNum", m.get("volume"))),
                        category="crypto",
                        fees_enabled=m.get("feesEnabled"),
                        fee_type=m.get("feeType"),
                        nav_usd=self.nav_usd,
                        factor_headroom_usd=headroom,
                    )
                    if c_4h:
                        self._bump_track_diag("T4H", "passed_px")
                        tok = yt if c_4h["side"] == "YES" else nt
                        self._open_shadow_position(
                            "T4H_KALSHI_ORACLE_LAG", f"4H_{mid}_{c_4h['side']}", c_4h, tok, books[tok].midpoint, now_ts
                        )
                        self._emit_generic_barbell_live_signal(
                            "T4H_KALSHI_ORACLE_LAG",
                            sig_prefix="BB_T4H",
                            cand=c_4h,
                            m=m,
                            eid=str(m.get("_event_id") or mid),
                            tok=tok,
                            category="crypto",
                            now_ts=now_ts,
                        )
                    else:
                        self._bump_track_diag("T4H", "px_edge_or_band")
                    break

        # 3. CFTC Kalshi NBA/NHL/NFL pre-game moneyline oracle vs Polymarket sports moneylines
        if k_sp and espn_games and sports_events:
            _k_city_map = {
                "los angeles l": "lakers", "los angeles c": "clippers",
                "new york g": "giants", "new york j": "jets",
                "new york r": "rangers", "new york i": "islanders",
                "new york k": "knicks", "new york b": "nets",
            }

            def _k_norm(lbl: str) -> str:
                n = normalize_team_label(lbl)
                return _k_city_map.get(n, n)

            for kr in k_sp:
                lg = str(kr.get("league") or "").upper()
                t0_n = _k_norm(str(kr.get("team0") or ""))
                t1_n = _k_norm(str(kr.get("team1") or ""))
                if not t0_n or not t1_n:
                    continue
                # PCL-051: Parse exact Kalshi game date from event_ticker (`26DEC02` -> 2026-12-02)
                # so back-to-back team rematches NEVER cross-match across different dates!
                k_gdate = str(kr.get("game_date_ymd") or parse_kalshi_event_ticker_date_ymd(str(kr.get("event_ticker") or "")))
                k_day_ts = parse_iso_ts(f"{k_gdate}T12:00:00Z") if len(k_gdate) == 10 else 0.0
                for g in espn_games:
                    if str(g.get("league") or "").upper() != lg or g.get("game_state") != "PREGAME":
                        continue
                    gs_ts = sf(g.get("start_ts"), 0.0)
                    if gs_ts > 0.0 and (gs_ts - now_ts) < 120.0:
                        continue
                    if k_day_ts > 0.0 and gs_ts > 0.0 and abs(k_day_ts - gs_ts) > 36.0 * 3600.0:
                        continue
                    h_al = list(g.get("home_aliases") or [g.get("home_short") or "", g.get("home_name") or ""])
                    a_al = list(g.get("away_aliases") or [g.get("away_short") or "", g.get("away_name") or ""])
                    t0_h = team_label_matches(t0_n, h_al)
                    t0_a = team_label_matches(t0_n, a_al)
                    t1_h = team_label_matches(t1_n, h_al)
                    t1_a = team_label_matches(t1_n, a_al)
                    if t0_h and t1_a and not (t0_a or t1_h):
                        home_bid, home_ask, home_tk = sf(kr["t0_bid"]), sf(kr["t0_ask"]), str(kr["t0_ticker"])
                        away_bid, away_ask, away_tk = sf(kr["t1_bid"]), sf(kr["t1_ask"]), str(kr["t1_ticker"])
                    elif t0_a and t1_h and not (t0_h or t1_a):
                        home_bid, home_ask, home_tk = sf(kr["t1_bid"]), sf(kr["t1_ask"]), str(kr["t1_ticker"])
                        away_bid, away_ask, away_tk = sf(kr["t0_bid"]), sf(kr["t0_ask"]), str(kr["t0_ticker"])
                    else:
                        continue
                    if (home_ask - home_bid) > 0.045 and (away_ask - away_bid) > 0.045:
                        break
                    for ev in sports_events:
                        if not match_game_to_event_title(str(ev.get("title") or ""), g):
                            continue
                        for m in (ev.get("markets") or []):
                            if str(m.get("sportsMarketType") or "") not in ("", "moneyline"):
                                continue
                            # PCL-051: Verify Polymarket market gameStartTime aligns within ±18h of ESPN start_ts
                            pm_gs_4h = parse_game_start_ts(m.get("gameStartTime"))
                            if pm_gs_4h > 0.0 and gs_ts > 0.0 and abs(pm_gs_4h - gs_ts) > 18.0 * 3600.0:
                                continue
                            mid = str(m.get("id") or "")
                            yt, nt = extract_yes_no_tokens(m)
                            if not mid or not yt or not nt or yt not in books or nt not in books:
                                continue
                            pol = resolve_sports_outcome0_sharp_prob(
                                outcomes=_parse_json_list_field(m.get("outcomes")),
                                question=str(m.get("question") or ""),
                                home_short=str(g.get("home_short") or ""),
                                home_name=str(g.get("home_name") or ""),
                                away_short=str(g.get("away_short") or ""),
                                away_name=str(g.get("away_name") or ""),
                                p_home=0.65,
                                p_away=0.35,
                                home_aliases=h_al,
                                away_aliases=a_al,
                                three_way=False,
                            )
                            if pol is None:
                                continue
                            if pol[0] > 0.5:
                                kb_o0, ka_o0, tk_o0 = home_bid, home_ask, home_tk
                            else:
                                kb_o0, ka_o0, tk_o0 = away_bid, away_ask, away_tk
                            fkey = f"KALSHI:{kr.get('series')}:{g['event_id']}"
                            headroom = max(0.0, self.nav_usd * 0.12 - self._factor_exposure_usd(fkey))
                            c_4h = evaluate_t4h_kalshi_oracle_lag(
                                series_tag=str(kr.get("series") or lg),
                                date_tag=str(g["event_id"]),
                                kalshi_ticker=tk_o0,
                                kalshi_yes_bid=kb_o0,
                                kalshi_yes_ask=ka_o0,
                                market_id=mid,
                                question=str(m.get("question") or ""),
                                yes_book=books[yt],
                                no_book=books[nt],
                                volume_usd=sf(m.get("volumeNum", m.get("volume"))),
                                category="sports",
                                fees_enabled=m.get("feesEnabled"),
                                fee_type=m.get("feeType"),
                                nav_usd=self.nav_usd,
                                factor_headroom_usd=headroom,
                                min_edge=0.035,
                            )
                            if c_4h:
                                self._bump_track_diag("T4H", "passed_sports")
                                tok = yt if c_4h["side"] == "YES" else nt
                                self._open_shadow_position(
                                    "T4H_KALSHI_ORACLE_LAG", f"4H_{mid}_{c_4h['side']}", c_4h, tok, books[tok].midpoint, now_ts
                                )
                                self._emit_generic_barbell_live_signal(
                                    "T4H_KALSHI_ORACLE_LAG",
                                    sig_prefix="BB_T4H",
                                    cand=c_4h,
                                    m=m,
                                    eid=str(g["event_id"]),
                                    tok=tok,
                                    category="sports",
                                    now_ts=now_ts,
                                    game_start_ts=gs_ts,
                                )
                            else:
                                self._bump_track_diag("T4H", "sports_edge_or_band")
                        break
                    break

    def _eval_t4i_closing_drift_market(
        self,
        m: Mapping[str, Any],
        *,
        eid: str,
        books: Mapping[str, L2BookSnapshot],
        now_ts: float,
    ) -> None:
        """PCL-050 / PCL-051: Final `1h–72h` standalone binary (`negRisk=False`) informed OBI drift."""
        mid = str(m.get("id") or "")
        q = str(m.get("question") or "")
        ql = q.lower()
        if not mid or mid in FROZEN_KMIA_MARKET_IDS or str(m.get("sportsMarketType") or "").strip():
            return
        if bool(m.get("negRisk")):
            self._bump_track_diag("T4I", "negrisk_excluded")
            return
        if any(w in ql for w in _FLB_EXCL_WORDS) or any(w in ql for w in _T4I_EXTRA_EXCL_WORDS):
            return
        yt, nt = extract_yes_no_tokens(m)
        if not yt or not nt or yt not in books or nt not in books:
            return
        end_ts = parse_iso_ts(m.get("endDate"))
        tte_h = (end_ts - now_ts) / 3600.0
        if not (1.0 <= tte_h <= 72.0):
            return
        yb, nb = books[yt], books[nt]
        if not (yb.bids and yb.asks and nb.bids and nb.asks):
            return
        # PCL-051: Require an actual observed >=180s prior midpoint (never pass cold-start 0.0!)
        dp_y = self._get_price_delta_5m_if_ready(yt, yb.midpoint, now_ts)
        dp_n = self._get_price_delta_5m_if_ready(nt, nb.midpoint, now_ts)
        if dp_y is None or dp_n is None:
            self._bump_track_diag("T4I", "warmup_dp5m")
            return
        fkey = f"DRIFT:{eid}"
        headroom = max(0.0, self.nav_usd * 0.12 - self._factor_exposure_usd(fkey))
        c_4i = evaluate_t4i_closing_hour_drift(
            event_id=eid,
            market_id=mid,
            question=q,
            tte_hours=tte_h,
            uma_status=str(m.get("umaResolutionStatus") or ""),
            yes_book=yb,
            no_book=nb,
            dp5m_yes=dp_y,
            dp5m_no=dp_n,
            volume_usd=sf(m.get("volumeNum", m.get("volume"))),
            fees_enabled=m.get("feesEnabled"),
            fee_type=m.get("feeType"),
            nav_usd=self.nav_usd,
            factor_headroom_usd=headroom,
            neg_risk=bool(m.get("negRisk")),
        )
        if c_4i:
            self._bump_track_diag("T4I", "passed")
            tok = yt if c_4i["side"] == "YES" else nt
            self._open_shadow_position(
                "T4I_CLOSING_HOUR_DRIFT", f"4I_{mid}_{c_4i['side']}", c_4i, tok, books[tok].midpoint, now_ts
            )
            self._emit_generic_barbell_live_signal(
                "T4I_CLOSING_HOUR_DRIFT",
                sig_prefix="BB_T4I",
                cand=c_4i,
                m=m,
                eid=eid,
                tok=tok,
                category="general",
                now_ts=now_ts,
            )
        else:
            self._bump_track_diag("T4I", "obi_or_band")

    # -----------------------------------------------------------------------
    # PCL-056 Wave-3 Evaluators (`T5A` .. `T5J`)
    # -----------------------------------------------------------------------

    def _update_4h_spike_delta(self, token_id: str, mid_now: float, now_ts: float) -> Optional[float]:
        """Maintains a bounded `<= 512`-key rolling 30m–4h baseline midpoint for `T5J` up-spike fade."""
        prev = self._rolling_mid_hist_4h.get(token_id)
        if prev is None:
            if len(self._rolling_mid_hist_4h) >= 512:
                oldest = min(self._rolling_mid_hist_4h.items(), key=lambda kv: kv[1][0])[0]
                self._rolling_mid_hist_4h.pop(oldest, None)
            self._rolling_mid_hist_4h[token_id] = (now_ts, mid_now)
            return None
        age_s = now_ts - prev[0]
        delta = mid_now - prev[1]
        if age_s > 4.0 * 3600.0:
            self._rolling_mid_hist_4h[token_id] = (now_ts, mid_now)
            return None
        if age_s < 1800.0:
            return None
        return delta

    def _eval_t5a_smart_money(
        self,
        *,
        smart_money_cohorts: Mapping[str, Mapping[str, Any]],
        meta_by_mid: Mapping[str, Mapping[str, Any]],
        books: Mapping[str, L2BookSnapshot],
        now_ts: float,
    ) -> None:
        if not smart_money_cohorts or self._is_track_paused("T5A_SMART_MONEY_COHORT_FLOW"):
            return
        by_cid: Dict[str, Mapping[str, Any]] = {}
        for m in meta_by_mid.values():
            cid = str(m.get("conditionId") or "").strip().lower()
            if cid and cid not in by_cid:
                by_cid[cid] = m
        for cid, coh in smart_money_cohorts.items():
            m = by_cid.get(str(cid).strip().lower())
            if m is None:
                self._bump_track_diag("T5A", "not_in_meta")
                continue
            mid = str(m.get("id") or "")
            yt, nt = extract_yes_no_tokens(m)
            if not mid or not yt or not nt or yt not in books or nt not in books:
                self._bump_track_diag("T5A", "no_book")
                continue
            end_ts = parse_iso_ts(m.get("endDate"))
            tte_d = (end_ts - now_ts) / 86400.0 if end_ts > 0.0 else 0.0
            eid = str(m.get("_event_id") or mid)
            fkey = f"SMFLOW:{eid}"
            headroom = max(0.0, self.nav_usd * 0.12 - self._factor_exposure_usd(fkey))
            c_5a = evaluate_t5a_smart_money_cohort_flow(
                event_id=eid,
                market_id=mid,
                condition_id=str(cid),
                question=str(m.get("question") or ""),
                category=str(coh.get("category") or "other"),
                side=str(coh.get("side") or "YES"),
                n_specialists=int(coh.get("n_specialists") or 0),
                cohort_notional_usd=sf(coh.get("cohort_notional_usd")),
                cohort_avg_entry_px=sf(coh.get("cohort_avg_entry_px")),
                cohort_avg_roi=sf(coh.get("cohort_avg_roi")),
                yes_book=books[yt],
                no_book=books[nt],
                volume_usd=sf(m.get("volumeNum", m.get("volume"))),
                tte_days=tte_d,
                fees_enabled=m.get("feesEnabled"),
                fee_type=m.get("feeType"),
                uma_status=str(m.get("umaResolutionStatus") or ""),
                nav_usd=self.nav_usd,
                factor_headroom_usd=headroom,
            )
            if c_5a:
                self._bump_track_diag("T5A", "passed")
                tok = yt if c_5a["side"] == "YES" else nt
                exec_m = str(c_5a.get("execution_mode") or "TAKER")
                if exec_m == "POST_ONLY_MAKER":
                    self._post_maker_shadow_quote("T5A_SMART_MONEY_COHORT_FLOW", f"5A_MK_{mid}_{c_5a['side']}", c_5a, tok, now_ts, max_resting=12)
                else:
                    self._open_shadow_position("T5A_SMART_MONEY_COHORT_FLOW", f"5A_{mid}_{c_5a['side']}", c_5a, tok, books[tok].midpoint, now_ts)
                self._emit_generic_barbell_live_signal(
                    "T5A_SMART_MONEY_COHORT_FLOW", sig_prefix="BB_T5A", cand=c_5a, m=m, eid=eid,
                    tok=tok, category=str(coh.get("category") or "other"), now_ts=now_ts, execution_mode=exec_m,
                )
            else:
                self._bump_track_diag("T5A", "chase_or_edge")

    def _eval_t5b_kalshi_macro_and_maker(
        self,
        *,
        kalshi_macro: Sequence[Mapping[str, Any]],
        kalshi_sports: Sequence[Mapping[str, Any]],
        macro_events: Sequence[Mapping[str, Any]],
        sports_events: Sequence[Mapping[str, Any]],
        espn_games: Sequence[Mapping[str, Any]],
        books: Mapping[str, L2BookSnapshot],
        now_ts: float,
        kalshi_spreads: Sequence[Mapping[str, Any]] = (),
        kalshi_totals: Sequence[Mapping[str, Any]] = (),
        kalshi_weather: Sequence[Mapping[str, Any]] = (),
        weather_markets: Sequence[Mapping[str, Any]] = (),
        kalshi_esports: Sequence[Mapping[str, Any]] = (),
        esports_events: Sequence[Mapping[str, Any]] = (),
        kalshi_props: Sequence[Mapping[str, Any]] = (),
        prop_markets: Sequence[Mapping[str, Any]] = (),
        commodity_markets: Sequence[Mapping[str, Any]] = (),
    ) -> None:
        if self._is_track_paused("T5B_KALSHI_MACRO_AND_MAKER_ORACLE"):
            return
        _live_open_mids, _ = self._load_live_open_market_and_token_ids()
        _mon_codes = (
            ("january", "JAN"), ("february", "FEB"), ("march", "MAR"), ("april", "APR"),
            ("may", "MAY"), ("june", "JUN"), ("july", "JUL"), ("august", "AUG"),
            ("september", "SEP"), ("october", "OCT"), ("november", "NOV"), ("december", "DEC"),
        )

        def _record_t5b_fair_prob(mid_fp: str, kb_fp: float, ka_fp: float) -> None:
            """PCL-069 / PCL-074: Record Kalshi fair prob when two-sided & tight (<= 5c spread), allowing 0.00/0.01 & 0.99/1.00 ONLY when spread <= 1c."""
            kb_v, ka_v = sf(kb_fp, -1.0), sf(ka_fp, -1.0)
            if not (0.0 <= kb_v < ka_v <= 1.0):
                return
            sp_v = ka_v - kb_v
            if (0.01 <= kb_v and ka_v <= 0.99 and sp_v <= 0.05 + 1e-9) or (sp_v <= 0.01 + 1e-9):
                self._record_live_fair_prob(mid_fp, 0.5 * (kb_v + ka_v), now_ts, "T5B_KALSHI_MACRO_AND_MAKER_ORACLE")

        def _dispatch_t5b_result(
            c_sh: Optional[Dict[str, Any]],
            c_lv: Optional[Dict[str, Any]],
            *,
            m: Mapping[str, Any],
            eid: str,
            yt: str,
            nt: str,
            category: str,
            diag_ok: str,
            diag_miss: str,
            diag_buried: str,
            game_start_ts: float = 0.0,
            max_resting: int = 20,
        ) -> None:
            mid_d = str(m.get("id") or "")
            if c_sh:
                _blk_sh = self._candidate_policy_block_reason("T5B_KALSHI_MACRO_AND_MAKER_ORACLE", c_sh, now_ts=now_ts)
                if _blk_sh is not None:
                    self._bump_track_diag("T5B", f"{diag_ok}_policy_blocked")
                else:
                    self._bump_track_diag("T5B", diag_ok)
                    tok_d = yt if c_sh["side"] == "YES" else nt
                    if str(c_sh.get("execution_mode") or "").upper() == "POST_ONLY_MAKER":
                        self._post_maker_shadow_quote(
                            "T5B_KALSHI_MACRO_AND_MAKER_ORACLE", f"5B_MK_{mid_d}_{c_sh['side']}", c_sh, tok_d, now_ts, max_resting=max_resting
                        )
                    else:
                        self._open_shadow_position(
                            "T5B_KALSHI_MACRO_AND_MAKER_ORACLE", f"5B_{mid_d}_{c_sh['side']}", c_sh, tok_d, books[tok_d].midpoint, now_ts
                        )
            else:
                self._bump_track_diag("T5B", diag_miss)
            if c_lv:
                if self._candidate_policy_block_reason("T5B_KALSHI_MACRO_AND_MAKER_ORACLE", c_lv, now_ts=now_ts) is not None:
                    return
                tok_dl = yt if c_lv["side"] == "YES" else nt
                ex_m = str(c_lv.get("execution_mode") or "TAKER").upper()
                if ex_m == "POST_ONLY_MAKER" and sf(c_lv.get("limit_px"), 0.0) < float(books[tok_dl].best_bid) - 1e-9:
                    self._bump_track_diag("T5B", diag_buried)
                    return
                self._emit_generic_barbell_live_signal(
                    "T5B_KALSHI_MACRO_AND_MAKER_ORACLE", sig_prefix="BB_T5B", cand=c_lv, m=m,
                    eid=eid, tok=tok_dl, category=category, now_ts=now_ts,
                    execution_mode=ex_m, game_start_ts=game_start_ts,
                )

        # 1. Kalshi Macro & Commodities (`KXFEDDECISION`, `KXCPI`, `KXCPICORE`, `KXU3`, `KXGDP`, `KXJOBLESSCLAIMS`, `KXWTI`)
        if kalshi_macro and (macro_events or commodity_markets):
            fed_by_ym: Dict[Tuple[str, str], Mapping[str, Any]] = {}
            by_kind: Dict[str, List[Mapping[str, Any]]] = {}
            for km in kalshi_macro:
                kd = str(km.get("kind") or "").upper()
                by_kind.setdefault(kd, []).append(km)
                if kd == "FED" and km.get("fed_bucket"):
                    ev_part = str(km.get("event_ticker") or "").split("-")[-1].upper()
                    if ev_part:
                        fed_by_ym[(ev_part, str(km["fed_bucket"]))] = km
            seen_mac_mids: Set[str] = set()
            for ev in macro_events:
                eid = str(ev.get("id") or "")
                title_l = str(ev.get("title") or "").lower()
                mon_code = next((mc for mn, mc in _mon_codes if re.search(rf"\b{mn}\b", title_l)), "")
                yr2 = str(ev.get("endDate") or "")[2:4] or datetime.fromtimestamp(now_ts, tz=timezone.utc).strftime("%y")
                ev_code = f"{yr2}{mon_code}" if mon_code else ""
                if "fed decision" in title_l and ev_code:
                    for m in (ev.get("markets") or []):
                        mid = str(m.get("id") or "")
                        if not mid or mid in seen_mac_mids:
                            continue
                        yt, nt = extract_yes_no_tokens(m)
                        if not yt or not nt or yt not in books or nt not in books:
                            continue
                        bkt = parse_fed_decision_bucket(str(m.get("groupItemTitle") or "")) or parse_fed_decision_bucket(str(m.get("question") or ""))
                        km = fed_by_ym.get((ev_code, bkt)) if bkt else None
                        if km is None:
                            continue
                        seen_mac_mids.add(mid)
                        kb_m, ka_m = sf(km.get("yes_bid")), sf(km.get("yes_ask"))
                        if self._candidate_policy_block_reason(
                            "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
                            {"market_id": mid, "sub_engine": "KALSHI_MACRO_ORACLE_TAKER"},
                            now_ts=now_ts,
                        ) is None:
                            _record_t5b_fair_prob(mid, kb_m, ka_m)
                        fkey = f"KMKR:KXFEDDECISION:{ev_code}"
                        hr = max(0.0, self.nav_usd * 0.12 - self._factor_exposure_usd(fkey))
                        c_5b = evaluate_t5b_kalshi_macro_and_maker_oracle(
                            domain="MACRO", series_tag="KXFEDDECISION", date_tag=ev_code,
                            kalshi_ticker=str(km.get("ticker") or ""), kalshi_yes_bid=kb_m,
                            kalshi_yes_ask=ka_m, market_id=mid, event_id=eid,
                            question=str(m.get("question") or ""), yes_book=books[yt], no_book=books[nt],
                            volume_usd=sf(m.get("volumeNum", m.get("volume"))), category="economics",
                            fees_enabled=m.get("feesEnabled"), fee_type=m.get("feeType"),
                            nav_usd=self.nav_usd, factor_headroom_usd=hr,
                        )
                        c_5b_ml = c_5b
                        if c_5b_ml is None and hr < (self.nav_usd * 0.05):
                            c_5b_ml = evaluate_t5b_kalshi_macro_and_maker_oracle(
                                domain="MACRO", series_tag="KXFEDDECISION", date_tag=ev_code,
                                kalshi_ticker=str(km.get("ticker") or ""), kalshi_yes_bid=kb_m,
                                kalshi_yes_ask=ka_m, market_id=mid, event_id=eid,
                                question=str(m.get("question") or ""), yes_book=books[yt], no_book=books[nt],
                                volume_usd=sf(m.get("volumeNum", m.get("volume"))), category="economics",
                                fees_enabled=m.get("feesEnabled"), fee_type=m.get("feeType"),
                                nav_usd=self.nav_usd, factor_headroom_usd=None,
                            )
                        _dispatch_t5b_result(
                            c_5b, c_5b_ml, m=m, eid=eid, yt=yt, nt=nt, category="economics",
                            diag_ok="passed_macro", diag_miss="macro_edge", diag_buried="live_macro_buried_filtered",
                        )
                    continue

                # PCL-069: Wire `KXCPI`, `KXCPICORE`, `KXU3`, `KXGDP`, `KXJOBLESSCLAIMS` fail-closed matchers!
                ev_kind = ""
                if "core cpi" in title_l or "core inflation" in title_l:
                    ev_kind = "CPICORE"
                elif re.search(r"\bcpi\b", title_l) or "inflation" in title_l:
                    ev_kind = "CPI"
                elif "jobless claims" in title_l or "unemployment claims" in title_l:
                    ev_kind = "JOBLESS"
                elif "unemployment" in title_l:
                    ev_kind = "U3"
                elif re.search(r"\bgdp\b", title_l):
                    ev_kind = "GDP"
                if not ev_kind or ev_kind not in by_kind:
                    continue
                k_cands_mac = by_kind[ev_kind]
                pm_qtr_m = re.search(r"\bq([1-4])\b", title_l)
                pm_qtr = f"Q{pm_qtr_m.group(1)}" if pm_qtr_m else ""
                pm_is_mom = any(w in title_l for w in ("month-over-month", "month over month", "m/m", "mom"))
                pm_is_yoy = any(w in title_l for w in ("year-over-year", "year over year", "y/y", "yoy"))
                for m in (ev.get("markets") or []):
                    mid = str(m.get("id") or "")
                    if not mid or mid in seen_mac_mids:
                        continue
                    yt, nt = extract_yes_no_tokens(m)
                    if not yt or not nt or yt not in books or nt not in books:
                        continue
                    q_m = str(m.get("question") or "")
                    parsed_th = _parse_macro_threshold_and_dir(q_m)
                    if parsed_th is None:
                        continue
                    th_val, th_dir = parsed_th
                    pm_d_ymd = extract_question_date_ymd(f"{ev.get('title') or ''} {q_m}", str(m.get("endDate") or ""), ref_ts=now_ts)
                    matched_km: Optional[Mapping[str, Any]] = None
                    for km in k_cands_mac:
                        k_st = str(km.get("strike_type") or "").lower()
                        if k_st != th_dir:
                            continue
                        k_strike = km.get("floor_strike") if th_dir == "greater" else km.get("cap_strike")
                        if k_strike is None:
                            continue
                        tol = 500.0 if ev_kind == "JOBLESS" else (0.015 if ev_kind == "GDP" else 0.006)
                        if abs(sf(k_strike) - th_val) > tol:
                            continue
                        k_etk = str(km.get("event_ticker") or "").upper()
                        k_ttl_l = f"{km.get('title') or ''} {km.get('sub_title') or ''}".lower()
                        if ev_kind in ("CPI", "CPICORE"):
                            k_mom = any(w in k_ttl_l for w in ("month-over-month", "month over month", "m/m", "mom"))
                            k_yoy = any(w in k_ttl_l for w in ("year-over-year", "year over year", "y/y", "yoy"))
                            if (pm_is_mom and k_yoy) or (pm_is_yoy and k_mom):
                                continue
                            if not ev_code or ev_code not in k_etk:
                                continue
                        elif ev_kind == "U3":
                            if not ev_code or ev_code not in k_etk:
                                continue
                        elif ev_kind == "GDP":
                            if not pm_qtr or pm_qtr not in k_etk:
                                continue
                            if yr2 and yr2 not in k_etk:
                                continue
                        elif ev_kind == "JOBLESS":
                            k_dy = str(km.get("date_ymd") or "")
                            if pm_d_ymd and k_dy and abs(parse_iso_ts(f"{pm_d_ymd}T12:00:00Z") - parse_iso_ts(f"{k_dy}T12:00:00Z")) > 3.0 * 86400.0:
                                continue
                        matched_km = km
                        break
                    if matched_km is None:
                        continue
                    seen_mac_mids.add(mid)
                    kb_m, ka_m = sf(matched_km.get("yes_bid")), sf(matched_km.get("yes_ask"))
                    if self._candidate_policy_block_reason(
                        "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
                        {"market_id": mid, "sub_engine": "KALSHI_MACRO_ORACLE_TAKER"},
                        now_ts=now_ts,
                    ) is None:
                        _record_t5b_fair_prob(mid, kb_m, ka_m)
                    ser_m = str(matched_km.get("series") or ev_kind)
                    dtag_m = ev_code or pm_qtr or pm_d_ymd or str(matched_km.get("date_ymd") or "")
                    fkey = f"KMKR:{ser_m}:{dtag_m}"
                    hr = max(0.0, self.nav_usd * 0.12 - self._factor_exposure_usd(fkey))
                    c_5b = evaluate_t5b_kalshi_macro_and_maker_oracle(
                        domain="MACRO", series_tag=ser_m, date_tag=dtag_m,
                        kalshi_ticker=str(matched_km.get("ticker") or ""), kalshi_yes_bid=kb_m,
                        kalshi_yes_ask=ka_m, market_id=mid, event_id=eid,
                        question=q_m, yes_book=books[yt], no_book=books[nt],
                        volume_usd=sf(m.get("volumeNum", m.get("volume"))), category="economics",
                        fees_enabled=m.get("feesEnabled"), fee_type=m.get("feeType"),
                        nav_usd=self.nav_usd, factor_headroom_usd=hr, min_volume_usd=800.0,
                    )
                    c_5b_ml = c_5b
                    if c_5b_ml is None and hr < (self.nav_usd * 0.05):
                        c_5b_ml = evaluate_t5b_kalshi_macro_and_maker_oracle(
                            domain="MACRO", series_tag=ser_m, date_tag=dtag_m,
                            kalshi_ticker=str(matched_km.get("ticker") or ""), kalshi_yes_bid=kb_m,
                            kalshi_yes_ask=ka_m, market_id=mid, event_id=eid,
                            question=q_m, yes_book=books[yt], no_book=books[nt],
                            volume_usd=sf(m.get("volumeNum", m.get("volume"))), category="economics",
                            fees_enabled=m.get("feesEnabled"), fee_type=m.get("feeType"),
                            nav_usd=self.nav_usd, factor_headroom_usd=None, min_volume_usd=800.0,
                        )
                    _dispatch_t5b_result(
                        c_5b, c_5b_ml, m=m, eid=eid, yt=yt, nt=nt, category="economics",
                        diag_ok=f"passed_macro_{ev_kind.lower()}", diag_miss=f"macro_{ev_kind.lower()}_edge",
                        diag_buried="live_macro_buried_filtered",
                    )

            # 1b. PCL-069: Kalshi WTI Crude Oil (`KXWTI`) expiry-digital matching
            wti_rows = by_kind.get("WTI") or []
            if wti_rows:
                wti_pool: List[Mapping[str, Any]] = list(commodity_markets)
                for ev in macro_events:
                    for m in (ev.get("markets") or []):
                        if isinstance(m, Mapping):
                            wti_pool.append(m)
                for m in wti_pool:
                    mid = str(m.get("id") or "")
                    if not mid or mid in seen_mac_mids:
                        continue
                    q_m = str(m.get("question") or "")
                    pe = parse_equity_commodity_question(q_m)
                    if pe is None or pe[0] != "CL" or (not pe[4]) or pe[2] is not None:
                        continue
                    _, pm_k, _, pm_dir, _ = pe
                    yt, nt = extract_yes_no_tokens(m)
                    if not yt or not nt or yt not in books or nt not in books:
                        continue
                    end_ts_w = parse_iso_ts(m.get("endDate"))
                    req_st = "greater" if pm_dir == "UP" else "less"
                    for km in wti_rows:
                        if str(km.get("strike_type") or "").lower() != req_st:
                            continue
                        k_st_v = km.get("floor_strike") if req_st == "greater" else km.get("cap_strike")
                        if k_st_v is None or abs(sf(k_st_v) - pm_k) > 0.15:
                            continue
                        if end_ts_w > 0.0 and sf(km.get("close_ts")) > 0.0 and abs(sf(km.get("close_ts")) - end_ts_w) > 18.0 * 3600.0:
                            continue
                        seen_mac_mids.add(mid)
                        kb_w, ka_w = sf(km.get("yes_bid")), sf(km.get("yes_ask"))
                        _record_t5b_fair_prob(mid, kb_w, ka_w)
                        dtag_w = str(km.get("date_ymd") or str(m.get("endDate") or "")[:10])
                        eid_w = str(m.get("_event_id") or mid)
                        fkey = f"KMKR:KXWTI:{dtag_w}"
                        hr = max(0.0, self.nav_usd * 0.12 - self._factor_exposure_usd(fkey))
                        c_5b = evaluate_t5b_kalshi_macro_and_maker_oracle(
                            domain="MACRO", series_tag="KXWTI", date_tag=dtag_w,
                            kalshi_ticker=str(km.get("ticker") or ""), kalshi_yes_bid=kb_w,
                            kalshi_yes_ask=ka_w, market_id=mid, event_id=eid_w,
                            question=q_m, yes_book=books[yt], no_book=books[nt],
                            volume_usd=sf(m.get("volumeNum", m.get("volume"))), category="finance",
                            fees_enabled=m.get("feesEnabled"), fee_type=m.get("feeType"),
                            nav_usd=self.nav_usd, factor_headroom_usd=hr, min_volume_usd=800.0,
                        )
                        c_5b_wl = c_5b
                        if c_5b_wl is None and hr < (self.nav_usd * 0.05):
                            c_5b_wl = evaluate_t5b_kalshi_macro_and_maker_oracle(
                                domain="MACRO", series_tag="KXWTI", date_tag=dtag_w,
                                kalshi_ticker=str(km.get("ticker") or ""), kalshi_yes_bid=kb_w,
                                kalshi_yes_ask=ka_w, market_id=mid, event_id=eid_w,
                                question=q_m, yes_book=books[yt], no_book=books[nt],
                                volume_usd=sf(m.get("volumeNum", m.get("volume"))), category="finance",
                                fees_enabled=m.get("feesEnabled"), fee_type=m.get("feeType"),
                                nav_usd=self.nav_usd, factor_headroom_usd=None, min_volume_usd=800.0,
                            )
                        _dispatch_t5b_result(
                            c_5b, c_5b_wl, m=m, eid=eid_w, yt=yt, nt=nt, category="finance",
                            diag_ok="passed_macro_wti", diag_miss="macro_wti_edge", diag_buried="live_macro_buried_filtered",
                        )
                        break

        # 2. Kalshi Pro/College Sports `0%`-Fee `POST_ONLY_MAKER` Oracle (NBA/NHL/NFL/NCAAB/NCAAW/CFB)
        if kalshi_sports and espn_games and sports_events:
            _k_city_map = {
                "los angeles l": "lakers", "los angeles c": "clippers",
                "new york g": "giants", "new york j": "jets",
                "new york r": "rangers", "new york i": "islanders",
                "new york k": "knicks", "new york b": "nets",
            }
            for kr in kalshi_sports:
                lg = str(kr.get("league") or "").upper()
                t0_n = _k_city_map.get(normalize_team_label(str(kr.get("team0") or "")), normalize_team_label(str(kr.get("team0") or "")))
                t1_n = _k_city_map.get(normalize_team_label(str(kr.get("team1") or "")), normalize_team_label(str(kr.get("team1") or "")))
                if not t0_n or not t1_n:
                    continue
                k_gdate = str(kr.get("game_date_ymd") or parse_kalshi_event_ticker_date_ymd(str(kr.get("event_ticker") or "")))
                k_day_ts = parse_iso_ts(f"{k_gdate}T12:00:00Z") if len(k_gdate) == 10 else 0.0
                for g in espn_games:
                    if str(g.get("league") or "").upper() != lg:
                        continue
                    g_state = str(g.get("game_state") or "").upper()
                    gs_ts = sf(g.get("start_ts"), 0.0)
                    _pregame_ml_ok = bool(g_state == "PREGAME" and gs_ts > 0.0 and (gs_ts - now_ts) >= 180.0)
                    _inplay_ml_fp_ok = bool(
                        (not _pregame_ml_ok)
                        and _live_open_mids
                        and g_state in ("PREGAME", "LIVE")
                        and gs_ts > 0.0
                        and (-12.0 * 3600.0 <= (gs_ts - now_ts) < 180.0)
                    )
                    if not _pregame_ml_ok and not _inplay_ml_fp_ok:
                        continue
                    if k_day_ts > 0.0 and abs(k_day_ts - gs_ts) > 36.0 * 3600.0:
                        continue
                    h_al = list(g.get("home_aliases") or [g.get("home_short") or "", g.get("home_name") or ""])
                    a_al = list(g.get("away_aliases") or [g.get("away_short") or "", g.get("away_name") or ""])
                    t0_h, t0_a = team_label_matches(t0_n, h_al), team_label_matches(t0_n, a_al)
                    t1_h, t1_a = team_label_matches(t1_n, h_al), team_label_matches(t1_n, a_al)
                    if t0_h and t1_a and not (t0_a or t1_h):
                        hb, ha, htk, ab, aa, atk = sf(kr["t0_bid"]), sf(kr["t0_ask"]), str(kr["t0_ticker"]), sf(kr["t1_bid"]), sf(kr["t1_ask"]), str(kr["t1_ticker"])
                    elif t0_a and t1_h and not (t0_h or t1_a):
                        hb, ha, htk, ab, aa, atk = sf(kr["t1_bid"]), sf(kr["t1_ask"]), str(kr["t1_ticker"]), sf(kr["t0_bid"]), sf(kr["t0_ask"]), str(kr["t0_ticker"])
                    else:
                        continue
                    for ev in sports_events:
                        if not match_game_to_event_title(str(ev.get("title") or ""), g):
                            continue
                        eid_ev = str(ev.get("id") or g["event_id"])
                        for m in (ev.get("markets") or []):
                            if str(m.get("sportsMarketType") or "") not in ("", "moneyline"):
                                continue
                            pm_gs = parse_game_start_ts(m.get("gameStartTime"))
                            if pm_gs > 0.0 and abs(pm_gs - gs_ts) > 18.0 * 3600.0:
                                continue
                            mid = str(m.get("id") or "")
                            if not mid:
                                continue
                            _is_pinned_mid = mid in _live_open_mids
                            if (not _pregame_ml_ok) and (not _is_pinned_mid):
                                continue
                            pol = resolve_sports_outcome0_sharp_prob(
                                outcomes=_parse_json_list_field(m.get("outcomes")),
                                question=str(m.get("question") or ""),
                                home_short=str(g.get("home_short") or ""), home_name=str(g.get("home_name") or ""),
                                away_short=str(g.get("away_short") or ""), away_name=str(g.get("away_name") or ""),
                                p_home=0.65, p_away=0.35, home_aliases=h_al, away_aliases=a_al, three_way=False,
                            )
                            if pol is None:
                                continue
                            kb0, ka0, tk0 = (hb, ha, htk) if pol[0] > 0.5 else (ab, aa, atk)
                            if _is_pinned_mid:
                                _record_t5b_fair_prob(mid, kb0, ka0)
                            if not _pregame_ml_ok:
                                continue
                            yt, nt = extract_yes_no_tokens(m)
                            if not yt or not nt or yt not in books or nt not in books:
                                continue
                            _record_t5b_fair_prob(mid, kb0, ka0)
                            fkey = f"KMKR:{kr.get('series')}:{g['event_id']}"
                            hr = max(0.0, self.nav_usd * 0.12 - self._factor_exposure_usd(fkey))
                            c_5b = evaluate_t5b_kalshi_macro_and_maker_oracle(
                                domain="SPORTS_MAKER", series_tag=str(kr.get("series") or lg), date_tag=str(g["event_id"]),
                                kalshi_ticker=tk0, kalshi_yes_bid=kb0, kalshi_yes_ask=ka0,
                                market_id=mid, event_id=eid_ev, question=str(m.get("question") or ""),
                                yes_book=books[yt], no_book=books[nt],
                                volume_usd=sf(m.get("volumeNum", m.get("volume"))), category="sports",
                                fees_enabled=m.get("feesEnabled"), fee_type=m.get("feeType"),
                                nav_usd=self.nav_usd, factor_headroom_usd=hr, min_edge=0.015, game_start_ts=gs_ts,
                                max_l1_queue_usd=1000.0,
                            )
                            c_5b_l = c_5b
                            if c_5b_l is None and hr < (self.nav_usd * 0.05):
                                c_5b_l = evaluate_t5b_kalshi_macro_and_maker_oracle(
                                    domain="SPORTS_MAKER", series_tag=str(kr.get("series") or lg), date_tag=str(g["event_id"]),
                                    kalshi_ticker=tk0, kalshi_yes_bid=kb0, kalshi_yes_ask=ka0,
                                    market_id=mid, event_id=eid_ev, question=str(m.get("question") or ""),
                                    yes_book=books[yt], no_book=books[nt],
                                    volume_usd=sf(m.get("volumeNum", m.get("volume"))), category="sports",
                                    fees_enabled=m.get("feesEnabled"), fee_type=m.get("feeType"),
                                    nav_usd=self.nav_usd, factor_headroom_usd=None, min_edge=0.015, game_start_ts=gs_ts,
                                    max_l1_queue_usd=1000.0,
                                )
                            _dispatch_t5b_result(
                                c_5b, c_5b_l, m=m, eid=eid_ev, yt=yt, nt=nt, category="sports",
                                diag_ok="passed_sports_maker", diag_miss="sports_maker_edge",
                                diag_buried="live_buried_filtered", game_start_ts=gs_ts, max_resting=15,
                            )
                        break
                    break

        # 3. PCL-067 / PCL-069: Kalshi Sports Half-Point Spreads & Totals `0%`-Fee Maker (NBA/NFL/NHL/NCAAB/CFB/EPL)
        if (kalshi_spreads or kalshi_totals) and espn_games and sports_events:
            _k_city_map_st = {
                "los angeles l": "lakers", "los angeles c": "clippers",
                "new york g": "giants", "new york j": "jets",
                "new york r": "rangers", "new york i": "islanders",
                "new york k": "knicks", "new york b": "nets",
            }
            for kind_st, k_rows_st in (("spreads", kalshi_spreads), ("totals", kalshi_totals)):
                for kr in k_rows_st:
                    lg = str(kr.get("league") or "").upper()
                    t0_n = _k_city_map_st.get(normalize_team_label(str(kr.get("team0") or "")), normalize_team_label(str(kr.get("team0") or "")))
                    t1_n = _k_city_map_st.get(normalize_team_label(str(kr.get("team1") or "")), normalize_team_label(str(kr.get("team1") or "")))
                    if not t0_n or not t1_n:
                        continue
                    k_gdate = str(kr.get("game_date_ymd") or parse_kalshi_event_ticker_date_ymd(str(kr.get("event_ticker") or "")))
                    k_day_ts = parse_iso_ts(f"{k_gdate}T12:00:00Z") if len(k_gdate) == 10 else 0.0
                    kb0, ka0 = sf(kr.get("yes_bid"), -1.0), sf(kr.get("yes_ask"), -1.0)
                    _st_entry_px_ok = bool(0.05 <= kb0 < ka0 <= 0.95 and (ka0 - kb0) <= 0.05)
                    _st_fp_px_ok = bool(
                        (0.01 <= kb0 < ka0 <= 0.99 and (ka0 - kb0) <= 0.05 + 1e-9)
                        or (0.0 <= kb0 < ka0 <= 1.0 and (ka0 - kb0) <= 0.01 + 1e-9)
                    )
                    if not _st_entry_px_ok and not (_live_open_mids and _st_fp_px_ok):
                        continue
                    wc_st = (lg == "EPL")
                    for g in espn_games:
                        if str(g.get("league") or "").upper() != lg or (bool(g.get("three_way")) and not wc_st):
                            continue
                        g_state_st = str(g.get("game_state") or "").upper()
                        gs_ts = sf(g.get("start_ts"), 0.0)
                        _pregame_st_ok = bool(_st_entry_px_ok and g_state_st == "PREGAME" and gs_ts > 0.0 and (gs_ts - now_ts) >= 180.0)
                        _inplay_st_fp_ok = bool(
                            (not _pregame_st_ok)
                            and _live_open_mids
                            and _st_fp_px_ok
                            and g_state_st in ("PREGAME", "LIVE")
                            and gs_ts > 0.0
                            and (-12.0 * 3600.0 <= (gs_ts - now_ts) < 180.0 or (not _st_entry_px_ok and (gs_ts - now_ts) >= 180.0))
                        )
                        if not _pregame_st_ok and not _inplay_st_fp_ok:
                            continue
                        if k_day_ts > 0.0 and abs(k_day_ts - gs_ts) > 36.0 * 3600.0:
                            continue
                        h_al = list(g.get("home_aliases") or [g.get("home_short") or "", g.get("home_name") or ""])
                        a_al = list(g.get("away_aliases") or [g.get("away_short") or "", g.get("away_name") or ""])
                        t0_h, t0_a = team_label_matches(t0_n, h_al, allow_word_contains=wc_st), team_label_matches(t0_n, a_al, allow_word_contains=wc_st)
                        t1_h, t1_a = team_label_matches(t1_n, h_al, allow_word_contains=wc_st), team_label_matches(t1_n, a_al, allow_word_contains=wc_st)
                        if not ((t0_h and t1_a and not (t0_a or t1_h)) or (t0_a and t1_h and not (t0_h or t1_a))):
                            continue
                        fav_is_home: Optional[bool] = None
                        if kind_st == "spreads":
                            fav_n = _k_city_map_st.get(normalize_team_label(str(kr.get("fav_team") or "")), normalize_team_label(str(kr.get("fav_team") or "")))
                            fh, fa = team_label_matches(fav_n, h_al, allow_word_contains=wc_st), team_label_matches(fav_n, a_al, allow_word_contains=wc_st)
                            if fh and not fa:
                                fav_is_home = True
                            elif fa and not fh:
                                fav_is_home = False
                            else:
                                continue
                        for ev in sports_events:
                            if not match_game_to_event_title(str(ev.get("title") or ""), g):
                                continue
                            eid_ev = str(ev.get("id") or g["event_id"])
                            for m in (ev.get("markets") or []):
                                smt_m = str(m.get("sportsMarketType") or "").strip().lower()
                                if smt_m != kind_st:
                                    continue
                                q_m = str(m.get("question") or "").strip()
                                if not q_m or _T2B_NON_FULLGAME_RE.search(q_m):
                                    continue
                                pm_gs = parse_game_start_ts(m.get("gameStartTime"))
                                if pm_gs > 0.0 and abs(pm_gs - gs_ts) > 18.0 * 3600.0:
                                    continue
                                outs_m = [str(x).strip() for x in _parse_json_list_field(m.get("outcomes"))]
                                if len(outs_m) != 2:
                                    continue
                                raw_ln = m.get("line")
                                pm_ln_f = _parse_espn_line_float(raw_ln) if raw_ln is not None else None
                                if kind_st == "spreads":
                                    mo_s = _T2B_SPREAD_Q_RE.search(q_m)
                                    if not mo_s:
                                        continue
                                    q_tm, q_ln = mo_s.group(1).strip(), sf(mo_s.group(2), 0.0)
                                    if pm_ln_f is not None and abs(pm_ln_f - q_ln) > 0.02:
                                        continue
                                    if abs(q_ln - sf(kr.get("pm_line"), 999.0)) > 0.05 or not _is_half_point_line(q_ln):
                                        continue
                                    fav_al = h_al if fav_is_home else a_al
                                    opp_al = a_al if fav_is_home else h_al
                                    if not (
                                        team_label_matches(q_tm, fav_al, allow_word_contains=wc_st)
                                        and team_label_matches(outs_m[0], fav_al, allow_word_contains=wc_st)
                                        and team_label_matches(outs_m[1], opp_al, allow_word_contains=wc_st)
                                        and not team_label_matches(outs_m[0], opp_al, allow_word_contains=wc_st)
                                    ):
                                        continue
                                else:
                                    if outs_m[0].lower() != "over" or outs_m[1].lower() != "under":
                                        continue
                                    mo_t = _T2B_TOTAL_Q_RE.search(q_m)
                                    if not mo_t:
                                        continue
                                    q_ou = sf(mo_t.group(1), 0.0)
                                    if pm_ln_f is not None and abs(pm_ln_f - q_ou) > 0.02:
                                        continue
                                    if abs(q_ou - sf(kr.get("ou_line"), -999.0)) > 0.05 or not _is_half_point_line(q_ou):
                                        continue
                                mid = str(m.get("id") or "")
                                if not mid:
                                    continue
                                if mid in _live_open_mids:
                                    _record_t5b_fair_prob(mid, kb0, ka0)
                                if not _pregame_st_ok:
                                    continue
                                yt, nt = extract_yes_no_tokens(m)
                                if not yt or not nt or yt not in books or nt not in books:
                                    continue
                                _record_t5b_fair_prob(mid, kb0, ka0)
                                fkey = f"KMKR:{kr.get('series')}:{g['event_id']}"
                                hr = max(0.0, self.nav_usd * 0.12 - self._factor_exposure_usd(fkey))
                                c_5b = evaluate_t5b_kalshi_macro_and_maker_oracle(
                                    domain="SPORTS_MAKER", series_tag=str(kr.get("series") or lg), date_tag=str(g["event_id"]),
                                    kalshi_ticker=str(kr.get("ticker") or ""), kalshi_yes_bid=kb0, kalshi_yes_ask=ka0,
                                    market_id=mid, event_id=eid_ev, question=q_m,
                                    yes_book=books[yt], no_book=books[nt],
                                    volume_usd=sf(m.get("volumeNum", m.get("volume"))), category="sports",
                                    fees_enabled=m.get("feesEnabled"), fee_type=m.get("feeType"),
                                    nav_usd=self.nav_usd, factor_headroom_usd=hr, min_edge=0.015, game_start_ts=gs_ts,
                                    max_l1_queue_usd=1000.0,
                                )
                                c_5b_stl = c_5b
                                if c_5b_stl is None and hr < (self.nav_usd * 0.05):
                                    c_5b_stl = evaluate_t5b_kalshi_macro_and_maker_oracle(
                                        domain="SPORTS_MAKER", series_tag=str(kr.get("series") or lg), date_tag=str(g["event_id"]),
                                        kalshi_ticker=str(kr.get("ticker") or ""), kalshi_yes_bid=kb0, kalshi_yes_ask=ka0,
                                        market_id=mid, event_id=eid_ev, question=q_m,
                                        yes_book=books[yt], no_book=books[nt],
                                        volume_usd=sf(m.get("volumeNum", m.get("volume"))), category="sports",
                                        fees_enabled=m.get("feesEnabled"), fee_type=m.get("feeType"),
                                        nav_usd=self.nav_usd, factor_headroom_usd=None, min_edge=0.015, game_start_ts=gs_ts,
                                        max_l1_queue_usd=1000.0,
                                    )
                                _dispatch_t5b_result(
                                    c_5b, c_5b_stl, m=m, eid=eid_ev, yt=yt, nt=nt, category="sports",
                                    diag_ok=f"passed_sports_{kind_st}", diag_miss=f"sports_{kind_st}_edge",
                                    diag_buried=f"live_{kind_st}_buried_filtered", game_start_ts=gs_ts, max_resting=20,
                                )
                            break
                        break

        # 4. PCL-069 Tier-2 Feed 2: Re-Wire Exact-Airport Kalshi Weather (`LAX/AUS/DEN/SEA/ATL/BOS/HOU`)
        #    Strictly keeping `DAL`/`NYC`/`CHI`/`MIA` excluded due to airport basis / `D-001`!
        #    PCL-086: Paused in production `main()` (`KALSHI_WEATHER_0FEE_MAKER`/`ORACLE_TAKER`) due to CLI vs METAR basis (`0W/8L -$183.41`).
        if (
            self._is_subengine_paused("KALSHI_WEATHER_0FEE_MAKER")
            or self._is_subengine_paused("KALSHI_WEATHER_ORACLE_MAKER")
            or self._is_subengine_paused("KALSHI_WEATHER_ORACLE_TAKER")
        ):
            if kalshi_weather and weather_markets:
                self._bump_track_diag("T5B", "wx_cli_metar_divergence_disabled")
        elif kalshi_weather and weather_markets:
            _allowed_wx_stations = frozenset(KALSHI_EXACT_WEATHER_SERIES.values()) - frozenset({"KMIA", "KDAL", "KLGA", "KORD"})
            wx_index_5b: Dict[Tuple[str, str], List[Mapping[str, Any]]] = {}
            for kr in kalshi_weather:
                st_k = str(kr.get("station") or "").strip().upper()
                if st_k in _allowed_wx_stations:
                    wx_index_5b.setdefault((st_k, str(kr.get("date_ymd") or "")), []).append(kr)
            seen_wx_5b: Set[str] = set()
            for m in weather_markets:
                mid = str(m.get("id") or "")
                q_w = str(m.get("question") or "")
                ql_w = q_w.lower()
                if not mid or mid in seen_wx_5b or mid in FROZEN_KMIA_MARKET_IDS or "lowest" in ql_w:
                    continue
                if any(bad in ql_w for bad in ("miami", "kmia", "dallas", "love field", "new york", "nyc", "laguardia", "chicago", "o'hare", "ohare")):
                    continue
                seen_wx_5b.add(mid)
                yt, nt = extract_yes_no_tokens(m)
                if not yt or not nt or yt not in books or nt not in books:
                    continue
                d_ymd = extract_question_date_ymd(q_w, str(m.get("endDate") or ""), ref_ts=now_ts)
                pf = parse_temp_bucket_f(q_w)
                if not d_ymd or pf is None:
                    continue
                p_lo, p_hi, p_kind = pf
                matched_st = ""
                for st_code in _allowed_wx_stations:
                    aliases = GLOBAL_WEATHER_STATIONS.get(st_code, (0.0, 0.0, ()))[2]
                    if any(al in ql_w for al in aliases):
                        matched_st = st_code
                        break
                if not matched_st:
                    continue
                day_rows = wx_index_5b.get((matched_st, d_ymd), ())
                if not day_rows:
                    continue
                # PCL-074 (Deterministic Oracle Basis Guard):
                # Polymarket settles on routine hourly `:53` METAR remarks (aviationweather.gov),
                # whereas Kalshi `KXHIGH*` settles on NWS CLI (1-min ASOS intrahour max). Once a
                # station's local calendar day starts (`d_ymd <= local_today_ymd`), intrahour ASOS
                # spikes & overnight cold fronts cause severe deterministic divergence (e.g. KHOU
                # 77.0F hourly vs 78F CLI spike = 99.5% vs 8.5%). Block same-day/past T5B weather
                # (same-day physical locks belong exclusively to `T3E_LIVE_METAR_WEATHER_LOCK`!)
                # and require exact bracket equality (`allow_shifted=False`) to prevent naive 50/50
                # half-step interpolation errors (e.g. KDEN 31-32F 0.83 + 33-34F 0.16 -> fake 0.50).
                _us_iana_tz = {
                    "KBOS": "America/New_York", "KATL": "America/New_York",
                    "KHOU": "America/Chicago", "KAUS": "America/Chicago",
                    "KDEN": "America/Denver",
                    "KLAX": "America/Los_Angeles", "KSEA": "America/Los_Angeles",
                }
                _us_std_tz_sec = {
                    "KBOS": -5 * 3600, "KATL": -5 * 3600,
                    "KHOU": -6 * 3600, "KAUS": -6 * 3600,
                    "KDEN": -7 * 3600,
                    "KLAX": -8 * 3600, "KSEA": -8 * 3600,
                }
                _st_today_ymd = ""
                _tz_name = _us_iana_tz.get(matched_st)
                if _tz_name:
                    try:
                        from zoneinfo import ZoneInfo
                        _st_today_ymd = datetime.fromtimestamp(float(now_ts), tz=ZoneInfo(_tz_name)).strftime("%Y-%m-%d")
                    except Exception:
                        _st_today_ymd = ""
                if not _st_today_ymd:
                    if isinstance(getattr(self, "_station_tz_offsets", None), Mapping) and matched_st in self._station_tz_offsets:
                        _tz_off_s = int(self._station_tz_offsets[matched_st])
                    elif matched_st in _us_std_tz_sec:
                        # Conservative DST-safe fallback (+1h) when ZoneInfo tzdata is unavailable
                        _tz_off_s = int(_us_std_tz_sec[matched_st]) + 3600
                    else:
                        _tz_off_s = int(round(sf(GLOBAL_WEATHER_STATIONS.get(matched_st, (0.0, 0.0, ()))[1]) / 15.0) * 3600)
                    _st_today_ymd = datetime.fromtimestamp(float(now_ts) + _tz_off_s, tz=timezone.utc).strftime("%Y-%m-%d")
                if str(d_ymd) <= _st_today_ymd:
                    self._bump_track_diag("T5B", "wx_same_day_cli_metar_veto")
                    continue
                implied = kalshi_weather_bracket_implied_bid_ask(
                    day_rows, p_lo=p_lo, p_hi=p_hi, p_kind=p_kind, allow_shifted=False
                )
                if implied is None:
                    _shifted_chk = kalshi_weather_bracket_implied_bid_ask(
                        day_rows, p_lo=p_lo, p_hi=p_hi, p_kind=p_kind, allow_shifted=True
                    )
                    self._bump_track_diag("T5B", "wx_shifted_bracket_veto" if _shifted_chk is not None else "wx_no_bracket_overlap")
                    continue
                k_bid, k_ask, k_tk = implied
                # Deterministic CLI-vs-METAR oracle basis guard: do NOT write unshifted D+1+ Kalshi
                # `KXHIGH*` (NWS CLI continuous ASOS peak) prices into `barbell_live_fair_probs.json`
                # (Polymarket settles on routine hourly `:53` METAR, systematically ~1-2F cooler).
                # Same-day physical locks in `T3E_LIVE_METAR_WEATHER_LOCK` remain the sole weather writer.
                self._bump_track_diag("T5B", "wx_unshifted_fair_prob_suppressed")
                series_tag = str(day_rows[0].get("series") or matched_st)
                eid_w = str(m.get("_event_id") or mid)
                fkey = f"KMKR:{series_tag}:{d_ymd}"
                hr = max(0.0, self.nav_usd * 0.12 - self._factor_exposure_usd(fkey))
                c_5b = evaluate_t5b_kalshi_macro_and_maker_oracle(
                    domain="WEATHER", series_tag=series_tag, date_tag=d_ymd,
                    kalshi_ticker=k_tk, kalshi_yes_bid=k_bid, kalshi_yes_ask=k_ask,
                    market_id=mid, event_id=eid_w, question=q_w,
                    yes_book=books[yt], no_book=books[nt],
                    volume_usd=sf(m.get("volumeNum", m.get("volume"))), category="weather",
                    fees_enabled=m.get("feesEnabled"), fee_type=m.get("feeType"),
                    nav_usd=self.nav_usd, factor_headroom_usd=hr, min_edge=0.020,
                    min_volume_usd=500.0, max_l1_queue_usd=1000.0,
                )
                c_5b_wl = c_5b
                if c_5b_wl is None and hr < (self.nav_usd * 0.05):
                    c_5b_wl = evaluate_t5b_kalshi_macro_and_maker_oracle(
                        domain="WEATHER", series_tag=series_tag, date_tag=d_ymd,
                        kalshi_ticker=k_tk, kalshi_yes_bid=k_bid, kalshi_yes_ask=k_ask,
                        market_id=mid, event_id=eid_w, question=q_w,
                        yes_book=books[yt], no_book=books[nt],
                        volume_usd=sf(m.get("volumeNum", m.get("volume"))), category="weather",
                        fees_enabled=m.get("feesEnabled"), fee_type=m.get("feeType"),
                        nav_usd=self.nav_usd, factor_headroom_usd=None, min_edge=0.020,
                        min_volume_usd=500.0, max_l1_queue_usd=1000.0,
                    )
                _dispatch_t5b_result(
                    c_5b, c_5b_wl, m=m, eid=eid_w, yt=yt, nt=nt, category="weather",
                    diag_ok="passed_weather", diag_miss="weather_edge", diag_buried="live_weather_buried_filtered",
                )

        # 5. PCL-069 Tier-2 Feed 3: Kalshi Esports (`KXCS2GAME`, `KXDOTA2GAME`, `KXLOLGAME`) -> `0%`-Fee Maker
        if kalshi_esports and esports_events:
            seen_esp_mids: Set[str] = set()
            for kr in kalshi_esports:
                k_game = str(kr.get("game") or "").upper()
                kt0, kt1 = str(kr.get("team0") or ""), str(kr.get("team1") or "")
                k_gdate = str(kr.get("game_date_ymd") or parse_kalshi_event_ticker_date_ymd(str(kr.get("event_ticker") or "")))
                if not k_game or not kt0 or not kt1 or not k_gdate:
                    continue
                k_day_ts = parse_iso_ts(f"{k_gdate}T12:00:00Z")
                for ev in esports_events:
                    eid_e = str(ev.get("id") or "")
                    etitle_e = str(ev.get("title") or "")
                    ml_m = next((m for m in (ev.get("markets") or []) if str(m.get("sportsMarketType") or "").lower() == "moneyline"), None)
                    if ml_m is None:
                        continue
                    mid_e = str(ml_m.get("id") or "")
                    if not mid_e or mid_e in seen_esp_mids:
                        continue
                    q_e = str(ml_m.get("question") or etitle_e)
                    if not _esports_game_family_matches(k_game, etitle_e, q_e):
                        continue
                    gs_e = parse_game_start_ts(ml_m.get("gameStartTime") or ev.get("startTime"))
                    _is_pinned_fp_only = bool(ev.get("_pinned_fair_prob_only"))
                    _pregame_e_ok = bool(gs_e > 0.0 and (gs_e - now_ts) >= 180.0 and not _is_pinned_fp_only)
                    # PCL-100: Permit `_pinned_fair_prob_only` overflow events even if Gamma rescheduled
                    # `gameStartTime >= now + 180s` (prevents both booleans turning False and blinding T5B).
                    _inplay_e_fp_ok = bool(
                        (not _pregame_e_ok)
                        and (mid_e in _live_open_mids)
                        and gs_e > 0.0
                        and (gs_e - now_ts) >= -12.0 * 3600.0
                        and ((gs_e - now_ts) < 180.0 or _is_pinned_fp_only)
                    )
                    if not _pregame_e_ok and not _inplay_e_fp_ok:
                        continue
                    if k_day_ts > 0.0 and abs(k_day_ts - gs_e) > 36.0 * 3600.0:
                        continue
                    outs_e = [str(x).strip() for x in _parse_json_list_field(ml_m.get("outcomes"))]
                    if len(outs_e) != 2:
                        continue
                    o0_t0, o0_t1 = _esports_team_matches(outs_e[0], kt0), _esports_team_matches(outs_e[0], kt1)
                    o1_t0, o1_t1 = _esports_team_matches(outs_e[1], kt0), _esports_team_matches(outs_e[1], kt1)
                    if o0_t0 and o1_t1 and not (o0_t1 or o1_t0):
                        kb_e, ka_e, tk_e = sf(kr["t0_bid"]), sf(kr["t0_ask"]), str(kr["t0_ticker"])
                    elif o0_t1 and o1_t0 and not (o0_t0 or o1_t1):
                        kb_e, ka_e, tk_e = sf(kr["t1_bid"]), sf(kr["t1_ask"]), str(kr["t1_ticker"])
                    else:
                        continue
                    if mid_e in _live_open_mids:
                        _record_t5b_fair_prob(mid_e, kb_e, ka_e)
                    if not _pregame_e_ok:
                        seen_esp_mids.add(mid_e)
                        break
                    yt, nt = extract_yes_no_tokens(ml_m)
                    if not yt or not nt or yt not in books or nt not in books:
                        continue
                    seen_esp_mids.add(mid_e)
                    _record_t5b_fair_prob(mid_e, kb_e, ka_e)
                    fkey = f"KMKR:{kr.get('series')}:{eid_e}"
                    hr = max(0.0, self.nav_usd * 0.12 - self._factor_exposure_usd(fkey))
                    c_5b = evaluate_t5b_kalshi_macro_and_maker_oracle(
                        domain="ESPORTS_MAKER", series_tag=str(kr.get("series") or k_game), date_tag=eid_e,
                        kalshi_ticker=tk_e, kalshi_yes_bid=kb_e, kalshi_yes_ask=ka_e,
                        market_id=mid_e, event_id=eid_e, question=q_e,
                        yes_book=books[yt], no_book=books[nt],
                        volume_usd=sf(ml_m.get("volumeNum", ml_m.get("volume"))), category="sports",
                        fees_enabled=ml_m.get("feesEnabled"), fee_type=ml_m.get("feeType"),
                        nav_usd=self.nav_usd, factor_headroom_usd=hr, min_edge=0.020,
                        max_kalshi_spread=0.05, max_pm_spread=0.25, max_l1_queue_usd=1000.0,
                        min_volume_usd=500.0, game_start_ts=gs_e,
                    )
                    c_5b_el = c_5b
                    if c_5b_el is None and hr < (self.nav_usd * 0.05):
                        c_5b_el = evaluate_t5b_kalshi_macro_and_maker_oracle(
                            domain="ESPORTS_MAKER", series_tag=str(kr.get("series") or k_game), date_tag=eid_e,
                            kalshi_ticker=tk_e, kalshi_yes_bid=kb_e, kalshi_yes_ask=ka_e,
                            market_id=mid_e, event_id=eid_e, question=q_e,
                            yes_book=books[yt], no_book=books[nt],
                            volume_usd=sf(ml_m.get("volumeNum", ml_m.get("volume"))), category="sports",
                            fees_enabled=ml_m.get("feesEnabled"), fee_type=ml_m.get("feeType"),
                            nav_usd=self.nav_usd, factor_headroom_usd=None, min_edge=0.020,
                            max_kalshi_spread=0.05, max_pm_spread=0.25, max_l1_queue_usd=1000.0,
                            min_volume_usd=500.0, game_start_ts=gs_e,
                        )
                    _dispatch_t5b_result(
                        c_5b, c_5b_el, m=ml_m, eid=eid_e, yt=yt, nt=nt, category="sports",
                        diag_ok="passed_esports_maker", diag_miss="esports_maker_edge",
                        diag_buried="live_esports_buried_filtered", game_start_ts=gs_e, max_resting=15,
                    )
                    break

        # 6. PCL-069 Tier-2 Feed 5: Kalshi NBA/NFL Player Props (`KXNBAPTS`, `KXNFLPASSYDS`, `KXNFLRECYDS`) -> `0%`-Fee Maker
        if kalshi_props and prop_markets:
            prop_index: Dict[Tuple[str, str, float], List[Mapping[str, Any]]] = {}
            for kp in kalshi_props:
                pn = str(kp.get("player_norm") or "")
                st_p = str(kp.get("stat_type") or "").upper()
                ln_p = round(sf(kp.get("ou_line"), 0.0), 2)
                if pn and st_p and ln_p > 0.5:
                    prop_index.setdefault((pn, st_p, ln_p), []).append(kp)
            seen_prop_mids: Set[str] = set()
            for m in prop_markets:
                mid_p = str(m.get("id") or "")
                if not mid_p or mid_p in seen_prop_mids or mid_p in FROZEN_KMIA_MARKET_IDS:
                    continue
                gs_p = parse_game_start_ts(m.get("gameStartTime"))
                _pregame_p_ok = bool(gs_p > 0.0 and (gs_p - now_ts) >= 180.0)
                _inplay_p_fp_ok = bool(
                    (not _pregame_p_ok)
                    and (mid_p in _live_open_mids)
                    and gs_p > 0.0
                    and (-12.0 * 3600.0 <= (gs_p - now_ts) < 180.0)
                )
                if not _pregame_p_ok and not _inplay_p_fp_ok:
                    continue
                q_p = str(m.get("question") or "")
                parsed_pp = parse_pm_player_prop_question(q_p, str(m.get("sportsMarketType") or ""))
                if parsed_pp is None:
                    continue
                p_norm, st_p, ou_ln = parsed_pp
                outs_p = [str(x).strip().lower() for x in _parse_json_list_field(m.get("outcomes"))]
                if len(outs_p) != 2:
                    continue
                if not ((outs_p[0] == "over" and outs_p[1] == "under") or (outs_p[0] == "yes" and outs_p[1] == "no" and "over " in q_p.lower())):
                    continue
                lg_hint = str(m.get("_league_hint") or "").upper()
                k_matches = prop_index.get((p_norm, st_p, round(ou_ln, 2)), ())
                matched_kp: Optional[Mapping[str, Any]] = None
                for kp in k_matches:
                    if lg_hint and str(kp.get("league") or "").upper() != lg_hint:
                        continue
                    if not _kalshi_game_date_matches_ts(kp, gs_p):
                        continue
                    matched_kp = kp
                    break
                if matched_kp is None:
                    continue
                kb_p, ka_p = sf(matched_kp.get("yes_bid")), sf(matched_kp.get("yes_ask"))
                if mid_p in _live_open_mids:
                    _record_t5b_fair_prob(mid_p, kb_p, ka_p)
                if not _pregame_p_ok:
                    seen_prop_mids.add(mid_p)
                    continue
                yt, nt = extract_yes_no_tokens(m)
                if not yt or not nt or yt not in books or nt not in books:
                    continue
                seen_prop_mids.add(mid_p)
                _record_t5b_fair_prob(mid_p, kb_p, ka_p)
                eid_p = str(m.get("_event_id") or mid_p)
                ser_p = str(matched_kp.get("series") or "KXPROP")
                fkey = f"KMKR:{ser_p}:{eid_p}"
                hr = max(0.0, self.nav_usd * 0.12 - self._factor_exposure_usd(fkey))
                c_5b = evaluate_t5b_kalshi_macro_and_maker_oracle(
                    domain="PROPS_MAKER", series_tag=ser_p, date_tag=eid_p,
                    kalshi_ticker=str(matched_kp.get("ticker") or ""), kalshi_yes_bid=kb_p, kalshi_yes_ask=ka_p,
                    market_id=mid_p, event_id=eid_p, question=q_p,
                    yes_book=books[yt], no_book=books[nt],
                    volume_usd=sf(m.get("volumeNum", m.get("volume"))), category="sports",
                    fees_enabled=m.get("feesEnabled"), fee_type=m.get("feeType"),
                    nav_usd=self.nav_usd, factor_headroom_usd=hr, min_edge=0.025,
                    max_kalshi_spread=0.05, max_pm_spread=0.55, max_l1_queue_usd=1000.0,
                    min_volume_usd=300.0, game_start_ts=gs_p,
                )
                c_5b_pl = c_5b
                if c_5b_pl is None and hr < (self.nav_usd * 0.05):
                    c_5b_pl = evaluate_t5b_kalshi_macro_and_maker_oracle(
                        domain="PROPS_MAKER", series_tag=ser_p, date_tag=eid_p,
                        kalshi_ticker=str(matched_kp.get("ticker") or ""), kalshi_yes_bid=kb_p, kalshi_yes_ask=ka_p,
                        market_id=mid_p, event_id=eid_p, question=q_p,
                        yes_book=books[yt], no_book=books[nt],
                        volume_usd=sf(m.get("volumeNum", m.get("volume"))), category="sports",
                        fees_enabled=m.get("feesEnabled"), fee_type=m.get("feeType"),
                        nav_usd=self.nav_usd, factor_headroom_usd=None, min_edge=0.025,
                        max_kalshi_spread=0.05, max_pm_spread=0.55, max_l1_queue_usd=1000.0,
                        min_volume_usd=300.0, game_start_ts=gs_p,
                    )
                _dispatch_t5b_result(
                    c_5b, c_5b_pl, m=m, eid=eid_p, yt=yt, nt=nt, category="sports",
                    diag_ok="passed_props_maker", diag_miss="props_maker_edge",
                    diag_buried="live_props_buried_filtered", game_start_ts=gs_p, max_resting=20,
                )

    def _eval_t5c_sports_alt_lines(
        self,
        *,
        alt_trees: Sequence[Mapping[str, Any]],
        books: Mapping[str, L2BookSnapshot],
        now_ts: float,
    ) -> None:
        if not alt_trees or self._is_track_paused("T5C_SPORTS_ALT_LINE_CURVE_RV"):
            return
        for ev in alt_trees:
            eid = str(ev.get("id") or "")
            lg = str(ev.get("league") or "PRO")
            groups: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
            gs_ev = 0.0
            for m in (ev.get("markets") or []):
                gs_m = parse_game_start_ts(m.get("gameStartTime"))
                if gs_m > 0.0:
                    gs_ev = gs_m
                if gs_m > 0.0 and (gs_m - now_ts) < 180.0:
                    continue
                parsed = parse_sports_alt_line(str(m.get("question") or ""), str(m.get("sportsMarketType") or ""), str(m.get("groupItemTitle") or ""))
                if parsed is None:
                    continue
                ckind, albl, ln = parsed
                yt, nt = extract_yes_no_tokens(m)
                if not yt or not nt or yt not in books or nt not in books:
                    continue
                groups.setdefault((ckind, albl), []).append({
                    "market_id": str(m.get("id") or ""),
                    "question": str(m.get("question") or ""),
                    "line": ln,
                    "yes_book": books[yt],
                    "no_book": books[nt],
                    "volume_usd": sf(m.get("volumeNum", m.get("volume"))),
                    "_m": m, "_yt": yt, "_nt": nt,
                })
            for (ckind, albl), rungs in groups.items():
                if len(rungs) < 3:
                    self._bump_track_diag("T5C", "rungs_lt_3")
                    continue
                fkey = f"SPCURVE:{eid}"
                hr = max(0.0, self.nav_usd * 0.10 - self._factor_exposure_usd(fkey))
                c_5c = evaluate_t5c_sports_alt_line_curve_rv(
                    event_id=eid, league=lg, curve_kind=ckind, anchor_label=albl,
                    rungs=rungs, nav_usd=self.nav_usd, factor_headroom_usd=hr, game_start_ts=gs_ev,
                )
                if c_5c:
                    self._bump_track_diag("T5C", "passed")
                    rm = next((r for r in rungs if r["market_id"] == c_5c["market_id"]), None)
                    if rm:
                        tok = rm["_yt"] if c_5c["side"] == "YES" else rm["_nt"]
                        self._post_maker_shadow_quote("T5C_SPORTS_ALT_LINE_CURVE_RV", f"5C_MK_{c_5c['market_id']}_{c_5c['side']}", c_5c, tok, now_ts, max_resting=15)
                        self._emit_generic_barbell_live_signal(
                            "T5C_SPORTS_ALT_LINE_CURVE_RV", sig_prefix="BB_T5C", cand=c_5c, m=rm["_m"],
                            eid=eid, tok=tok, category="sports", now_ts=now_ts,
                            execution_mode="POST_ONLY_MAKER", game_start_ts=gs_ev,
                        )
                else:
                    self._bump_track_diag("T5C", "no_kink")

    def _eval_t5d_ornn_asian(
        self,
        *,
        ornn_events: Sequence[Mapping[str, Any]],
        ornn_snap: Mapping[str, Mapping[str, Any]],
        books: Mapping[str, L2BookSnapshot],
        now_ts: float,
    ) -> None:
        if not ornn_events or not ornn_snap or self._is_track_paused("T5D_ORNN_ASIAN_AVG_COMPUTE"):
            return
        cur_dt = datetime.fromtimestamp(now_ts, tz=timezone.utc)
        for ev in ornn_events:
            eid = str(ev.get("id") or "")
            etitle = str(ev.get("title") or "")
            for m in (ev.get("markets") or []):
                mid = str(m.get("id") or "")
                q = str(m.get("question") or "")
                parsed = parse_ornn_market_question(q, etitle)
                if parsed is None:
                    continue
                gpu, yr, mon, strike, direction = parsed
                if (yr - cur_dt.year) * 12 + (mon - cur_dt.month) > 1 or (yr < cur_dt.year or (yr == cur_dt.year and mon < cur_dt.month)):
                    continue
                od = ornn_snap.get(gpu)
                if not isinstance(od, Mapping) or sf(od.get("spot")) <= 0.0:
                    continue
                yt, nt = extract_yes_no_tokens(m)
                if not yt or not nt or yt not in books or nt not in books:
                    continue
                ym_pfx = f"{yr:04d}-{mon:02d}-"
                mtd_prices = [sf(px) for d_s, px in (od.get("history") or []) if str(d_s).startswith(ym_pfx) and sf(px) > 0.0]
                fkey = f"ORNN:{gpu}:{yr:04d}-{mon:02d}"
                hr = max(0.0, self.nav_usd * 0.12 - self._factor_exposure_usd(fkey))
                c_5d = evaluate_t5d_ornn_asian_avg_compute(
                    gpu_code=gpu, target_year=yr, target_month=mon, market_id=mid, event_id=eid,
                    question=q, strike_usd=strike, direction=direction, spot_usd=sf(od["spot"]),
                    daily_vol=sf(od.get("daily_vol"), 0.028), month_realized_prices=mtd_prices,
                    yes_book=books[yt], no_book=books[nt], volume_usd=sf(m.get("volumeNum", m.get("volume"))),
                    fees_enabled=m.get("feesEnabled"), fee_type=m.get("feeType"),
                    nav_usd=self.nav_usd, factor_headroom_usd=hr,
                )
                if c_5d:
                    self._bump_track_diag("T5D", "passed")
                    tok = yt if c_5d["side"] == "YES" else nt
                    self._open_shadow_position("T5D_ORNN_ASIAN_AVG_COMPUTE", f"5D_{mid}_{c_5d['side']}", c_5d, tok, books[tok].midpoint, now_ts)
                    self._emit_generic_barbell_live_signal(
                        "T5D_ORNN_ASIAN_AVG_COMPUTE", sig_prefix="BB_T5D", cand=c_5d, m=m,
                        eid=eid, tok=tok, category="zero_fees", now_ts=now_ts,
                    )
                else:
                    self._bump_track_diag("T5D", "vol_or_edge")

    def _eval_t5e_fed_and_sum_conv(
        self,
        *,
        fed_futures: Mapping[str, float],
        macro_events: Sequence[Mapping[str, Any]],
        all_events: Sequence[Mapping[str, Any]],
        books: Mapping[str, L2BookSnapshot],
        now_ts: float,
    ) -> None:
        if self._is_track_paused("T5E_FED_SOFR_AND_SUM_CONVOLUTION"):
            return
        r_dec = sf(fed_futures.get("ZQZ26.CBT"), -1.0)
        r_jan = sf(fed_futures.get("ZQF27.CBT"), -1.0)
        if r_dec > 0.0 and r_jan > 0.0:
            fw_probs = cme_fedwatch_step_probs(r_dec, r_jan)
            for ev in macro_events:
                eid = str(ev.get("id") or "")
                tl = str(ev.get("title") or "").lower()
                if "fed decision in december" not in tl:
                    continue
                for m in (ev.get("markets") or []):
                    mid = str(m.get("id") or "")
                    yt, nt = extract_yes_no_tokens(m)
                    if not mid or not yt or not nt or yt not in books or nt not in books:
                        continue
                    bkt = parse_fed_decision_bucket(str(m.get("groupItemTitle") or "")) or parse_fed_decision_bucket(str(m.get("question") or ""))
                    if not bkt or bkt not in fw_probs:
                        continue
                    fkey = "FEDCONV:FOMC_DEC"
                    hr = max(0.0, self.nav_usd * 0.12 - self._factor_exposure_usd(fkey))
                    c_5e = evaluate_t5e_fed_sofr_and_sum_convolution(
                        sub_engine="CME_FEDWATCH_ZQ", cluster_tag="FOMC_DEC", event_id=eid, market_id=mid,
                        question=str(m.get("question") or ""), p_yes_model=fw_probs[bkt],
                        yes_book=books[yt], no_book=books[nt], volume_usd=sf(m.get("volumeNum", m.get("volume"))),
                        fees_enabled=m.get("feesEnabled"), fee_type=m.get("feeType"), category="economics",
                        nav_usd=self.nav_usd, factor_headroom_usd=hr,
                        diag_meta={"zq_dec_rate": r_dec, "zq_jan_rate": r_jan, "fed_bucket": bkt},
                    )
                    if c_5e:
                        self._bump_track_diag("T5E", "passed_fedwatch")
                        tok = yt if c_5e["side"] == "YES" else nt
                        self._open_shadow_position("T5E_FED_SOFR_AND_SUM_CONVOLUTION", f"5E_{mid}_{c_5e['side']}", c_5e, tok, books[tok].midpoint, now_ts)
                        self._emit_generic_barbell_live_signal(
                            "T5E_FED_SOFR_AND_SUM_CONVOLUTION", sig_prefix="BB_T5E", cand=c_5e, m=m,
                            eid=eid, tok=tok, category="economics", now_ts=now_ts,
                        )
                    else:
                        self._bump_track_diag("T5E", "fedwatch_edge")

        riding_probs: List[float] = []
        for ev in all_events:
            tl = str(ev.get("title") or "").lower()
            if "by-election winner" in tl:
                for m in (ev.get("markets") or []):
                    if "liberal" in str(m.get("question") or "").lower() or "liberal" in str(m.get("groupItemTitle") or "").lower():
                        yt, _ = extract_yes_no_tokens(m)
                        if yt and yt in books and books[yt].bids and books[yt].asks:
                            riding_probs.append(books[yt].midpoint)
                        break
        if len(riding_probs) >= 3:
            pmf = poisson_binomial_pmf(riding_probs)
            for ev in all_events:
                eid = str(ev.get("id") or "")
                tl = str(ev.get("title") or "").lower()
                if "how many of the" in tl and "by-election" in tl and "liberal" in tl:
                    for m in (ev.get("markets") or []):
                        mid = str(m.get("id") or "")
                        yt, nt = extract_yes_no_tokens(m)
                        if not mid or not yt or not nt or yt not in books or nt not in books:
                            continue
                        b = parse_count_bucket_bounds(str(m.get("question") or "") or str(m.get("groupItemTitle") or ""))
                        if b is None:
                            continue
                        lo_i, hi_i = b
                        lo_k = 0 if lo_i is None else max(0, lo_i)
                        hi_k = (len(pmf) - 1) if hi_i is None else min(len(pmf) - 1, hi_i)
                        p_bkt = sum(pmf[k] for k in range(lo_k, hi_k + 1)) if lo_k <= hi_k else 0.005
                        fkey = f"FEDCONV:PB_{eid}"
                        hr = max(0.0, self.nav_usd * 0.12 - self._factor_exposure_usd(fkey))
                        c_5e = evaluate_t5e_fed_sofr_and_sum_convolution(
                            sub_engine="POISSON_BINOMIAL_CONV", cluster_tag=f"PB_{eid}", event_id=eid, market_id=mid,
                            question=str(m.get("question") or ""), p_yes_model=p_bkt,
                            yes_book=books[yt], no_book=books[nt], volume_usd=sf(m.get("volumeNum", m.get("volume"))),
                            fees_enabled=m.get("feesEnabled"), fee_type=m.get("feeType"), category="politics",
                            nav_usd=self.nav_usd, factor_headroom_usd=hr,
                            diag_meta={"n_children": len(riding_probs)},
                        )
                        if c_5e:
                            self._bump_track_diag("T5E", "passed_pb")
                            tok = yt if c_5e["side"] == "YES" else nt
                            self._open_shadow_position("T5E_FED_SOFR_AND_SUM_CONVOLUTION", f"5E_{mid}_{c_5e['side']}", c_5e, tok, books[tok].midpoint, now_ts)
                            self._emit_generic_barbell_live_signal(
                                "T5E_FED_SOFR_AND_SUM_CONVOLUTION", sig_prefix="BB_T5E", cand=c_5e, m=m,
                                eid=eid, tok=tok, category="politics", now_ts=now_ts,
                            )

    def _eval_t5f_accumulators(
        self,
        *,
        usgs_quakes: Sequence[Tuple[float, float]],
        all_events: Sequence[Mapping[str, Any]],
        books: Mapping[str, L2BookSnapshot],
        now_ts: float,
    ) -> None:
        if not usgs_quakes or self._is_track_paused("T5F_MULTI_VERTICAL_ACCUMULATORS"):
            return
        seen_q_eids: Set[str] = set()
        for ev in all_events:
            eid = str(ev.get("id") or "")
            if eid and eid in seen_q_eids:
                continue
            if eid:
                seen_q_eids.add(eid)
            title = str(ev.get("title") or "")
            tl = title.lower()
            if "earthquake" not in tl or "how many" not in tl or "worldwide" not in tl:
                continue
            end_ts = parse_iso_ts(ev.get("endDate"))
            if end_ts <= now_ts + 3600.0 or (end_ts - now_ts) > 14.0 * 86400.0:
                continue
            start_ts = end_ts - 7.0 * 86400.0
            elapsed_h = max(0.0, (now_ts - start_ts) / 3600.0)
            rem_h = max(0.0, (end_ts - now_ts) / 3600.0)
            for m in (ev.get("markets") or []):
                mid = str(m.get("id") or "")
                q = str(m.get("question") or "")
                pq = parse_earthquake_question(f"{title} {q}")
                if pq is None:
                    self._bump_track_diag("T5F", "unparsed_bucket")
                    continue
                min_mag, lo_i, hi_i = pq
                yt, nt = extract_yes_no_tokens(m)
                if not yt or not nt or yt not in books or nt not in books:
                    self._bump_track_diag("T5F", "no_book")
                    continue
                cur_cnt = sum(1 for t_q, mag_q in usgs_quakes if start_ts <= t_q <= now_ts and mag_q >= min_mag - 1e-6)
                prior_r = 0.0524 if min_mag <= 5.6 else (0.0155 if min_mag <= 6.1 else 0.0055)
                fkey = f"ACCUM:USGS_EARTHQUAKE:{eid}"
                hr = max(0.0, self.nav_usd * 0.12 - self._factor_exposure_usd(fkey))
                c_5f = evaluate_t5f_multi_vertical_accumulators(
                    accum_kind="USGS_EARTHQUAKE", event_id=eid, market_id=mid, question=q,
                    current_count=cur_cnt, elapsed_hours=elapsed_h, remaining_hours=rem_h,
                    prior_rate_per_hour=prior_r, yes_book=books[yt], no_book=books[nt],
                    volume_usd=sf(m.get("volumeNum", m.get("volume"))),
                    fees_enabled=m.get("feesEnabled"), fee_type=m.get("feeType"), category="weather",
                    nav_usd=self.nav_usd, factor_headroom_usd=hr,
                    low_inclusive=lo_i, high_inclusive=hi_i,
                )
                if c_5f:
                    self._bump_track_diag("T5F", "passed_quake")
                    tok = yt if c_5f["side"] == "YES" else nt
                    self._open_shadow_position("T5F_MULTI_VERTICAL_ACCUMULATORS", f"5F_{mid}_{c_5f['side']}", c_5f, tok, books[tok].midpoint, now_ts)
                    self._emit_generic_barbell_live_signal(
                        "T5F_MULTI_VERTICAL_ACCUMULATORS", sig_prefix="BB_T5F", cand=c_5f, m=m,
                        eid=eid, tok=tok, category="weather", now_ts=now_ts,
                    )
                else:
                    self._bump_track_diag("T5F", "quake_edge")

    def _eval_t5g_barrier_reflection(
        self,
        *,
        crypto_markets: Sequence[Mapping[str, Any]],
        deribit_snap: Mapping[str, Mapping[str, Any]],
        books: Mapping[str, L2BookSnapshot],
        now_ts: float,
    ) -> None:
        if not deribit_snap or not crypto_markets or self._is_track_paused("T5G_BARRIER_VS_EXPIRY_REFLECTION_RV"):
            return
        # (asset, d_ymd) -> [(strike, yes_mid, tte_expiry_sec)]
        exp_index: Dict[Tuple[str, str], List[Tuple[float, float, float]]] = {}
        # (m, asset, strike, direction, d_ymd, tte_barrier_sec)
        barriers: List[Tuple[Mapping[str, Any], str, float, str, str, float]] = []
        seen_ids: Set[str] = set()
        for m in crypto_markets:
            mid = str(m.get("id") or "")
            if not mid or mid in seen_ids:
                continue
            seen_ids.add(mid)
            q = str(m.get("question") or "")
            parsed_dc = _parse_deribit_crypto_market(q)
            if parsed_dc is None or parsed_dc[2] is not None:
                continue
            asset, strike, _, direction, is_exp = parsed_dc
            if asset == "TRX" or asset not in deribit_snap:  # PCL-095: TRX_USDC shadow-only inside T9K
                continue
            yt, nt = extract_yes_no_tokens(m)
            if not yt or not nt or yt not in books or nt not in books:
                continue
            end_ts = parse_iso_ts(m.get("endDate"))
            tte_sec = end_ts - now_ts
            tte_d = tte_sec / 86400.0
            if not (0.08 <= tte_d <= 14.5):
                continue
            # PCL-069: Match by question calendar date (falling back to US Eastern date, NOT UTC endDate[:10]!)
            d_ymd = _crypto_event_date_ymd(q, m.get("endDate"), end_ts, now_ts)
            if not d_ymd:
                continue
            if is_exp and direction == "UP" and books[yt].bids and books[yt].asks and books[yt].spread <= 0.05:
                exp_index.setdefault((asset, d_ymd), []).append((strike, books[yt].midpoint, max(60.0, tte_sec)))
            elif (not is_exp) and (0.20 <= tte_d <= 14.0):
                barriers.append((m, asset, strike, direction, d_ymd, max(60.0, tte_sec)))

        cur_dt = datetime.fromtimestamp(now_ts, tz=timezone.utc)
        is_wknd = (cur_dt.weekday() == 5) or (cur_dt.weekday() == 6 and cur_dt.hour < 21) or (cur_dt.weekday() == 4 and cur_dt.hour >= 21)
        for m, asset, strike, direction, d_ymd, tte_bar_sec in barriers:
            tte_d = tte_bar_sec / 86400.0
            exp_rows = exp_index.get((asset, d_ymd))
            if not exp_rows:
                self._bump_track_diag("T5G", "no_same_day_expiry")
                continue
            exp_mid: Optional[float] = None
            tte_exp_sec: Optional[float] = None
            for k_e, p_e, t_e_sec in exp_rows:
                if abs(k_e - strike) / max(1e-4, strike) <= 0.015:
                    exp_mid = p_e
                    tte_exp_sec = t_e_sec
                    break
            if exp_mid is None:
                exp_rows_s = sorted(exp_rows, key=lambda x: x[0])
                for i in range(len(exp_rows_s) - 1):
                    k1, p1, t1_sec = exp_rows_s[i]
                    k2, p2, t2_sec = exp_rows_s[i + 1]
                    if k1 < strike < k2 and 0.02 < p1 < 0.98 and 0.02 < p2 < 0.98 and abs(t1_sec - t2_sec) <= 21600.0:
                        w = math.log(strike / k1) / max(1e-9, math.log(k2 / k1))
                        exp_mid = norm_cdf((1.0 - w) * norm_ppf(p1) + w * norm_ppf(p2))
                        tte_exp_sec = 0.5 * (t1_sec + t2_sec)
                        break
            if exp_mid is None or tte_exp_sec is None:
                self._bump_track_diag("T5G", "no_strike_match")
                continue
            ds_asset = deribit_snap.get(asset)
            if not isinstance(ds_asset, Mapping):
                continue
            spot = sf(ds_asset.get("spot"))
            iv = lookup_deribit_iv(ds_asset, strike, tte_d)
            if iv is None or spot <= 0.0:
                continue
            yt, nt = extract_yes_no_tokens(m)
            mid = str(m.get("id") or "")
            eid = str(m.get("_event_id") or mid)
            fkey = f"REFL:{asset}:{d_ymd}"
            hr = max(0.0, self.nav_usd * 0.12 - self._factor_exposure_usd(fkey))
            c_5g = evaluate_t5g_barrier_vs_expiry_reflection_rv(
                asset=asset, date_tag=d_ymd, event_id=eid, barrier_market_id=mid,
                barrier_question=str(m.get("question") or ""), spot=spot, strike=strike,
                direction=direction, iv_annual=iv, tte_days=tte_d, expiry_above_yes_mid=exp_mid,
                barrier_yes_book=books[yt], barrier_no_book=books[nt],
                volume_usd=sf(m.get("volumeNum", m.get("volume"))),
                fees_enabled=m.get("feesEnabled"), fee_type=m.get("feeType"),
                is_weekend_utc=is_wknd, nav_usd=self.nav_usd, factor_headroom_usd=hr,
                tte_barrier_sec=tte_bar_sec, tte_expiry_sec=tte_exp_sec,
            )
            if c_5g:
                self._bump_track_diag("T5G", "passed")
                tok = yt if c_5g["side"] == "YES" else nt
                self._open_shadow_position("T5G_BARRIER_VS_EXPIRY_REFLECTION_RV", f"5G_{mid}_{c_5g['side']}", c_5g, tok, books[tok].midpoint, now_ts)
                _p_ref_5g = sf(c_5g.get("p_refl_pm"), -1.0)
                if 0.0 < _p_ref_5g < 1.0:
                    self._record_live_fair_prob(mid, _p_ref_5g, now_ts, "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV")
            else:
                self._bump_track_diag("T5G", "refl_edge")
                # PCL-069 [P0-3]: Compute EXACT horizon-adjusted reflection fair prob (never a naive 1.85x
                # heuristic!) and require <=12c agreement with Deribit BS one-touch before recording!
                _tte_bar_d = float(tte_bar_sec) / 86400.0
                _tte_exp_d = float(tte_exp_sec) / 86400.0
                _p_exp_dir = exp_mid if direction == "UP" else (1.0 - exp_mid)
                if (
                    0.04 <= _p_exp_dir <= 0.48
                    and 0.20 <= _tte_bar_d <= 14.0
                    and 0.08 <= _tte_exp_d <= 14.5
                    and abs(_tte_bar_d - _tte_exp_d) <= 1.25
                    and ((direction == "UP" and spot < strike * 0.992) or (direction == "DOWN" and spot > strike * 1.008))
                ):
                    _iv_eff_5g = float(iv) * (0.88 if is_wknd else 1.0)
                    _p_exp_bs_5g = lognormal_barrier_hit_prob(
                        spot=spot, strike=strike, iv_annual=_iv_eff_5g, tte_days=_tte_exp_d,
                        direction=direction, is_expiry_digital=True, vol_safety_mult=1.0,
                    )
                    _p_hit_mid_5g = lognormal_barrier_hit_prob(
                        spot=spot, strike=strike, iv_annual=_iv_eff_5g, tte_days=_tte_bar_d,
                        direction=direction, is_expiry_digital=False, vol_safety_mult=1.0,
                    )
                    if _p_exp_bs_5g > 0.01:
                        _raw_r_5g = _p_hit_mid_5g / _p_exp_bs_5g
                        if abs(_tte_bar_d - _tte_exp_d) <= 1e-6:
                            _rr_5g = max(1.45, min(2.02, _raw_r_5g))
                        else:
                            _lo_c5g = 1.10 if _tte_bar_d < _tte_exp_d else 1.45
                            _hi_c5g = 2.02 if _tte_bar_d <= _tte_exp_d else min(4.0, 2.02 * ((_tte_bar_d / max(0.08, _tte_exp_d)) ** 0.75))
                            _rr_5g = max(_lo_c5g, min(_hi_c5g, _raw_r_5g))
                        _p_ref_else = max(_p_exp_dir + 0.015, min(0.96, _p_exp_dir * _rr_5g))
                        if abs(_p_ref_else - _p_hit_mid_5g) <= 0.12:
                            self._record_live_fair_prob(mid, _p_ref_else, now_ts, "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV")
            c_5g_live = c_5g
            if c_5g_live is None and hr < (self.nav_usd * 0.05):
                c_5g_live = evaluate_t5g_barrier_vs_expiry_reflection_rv(
                    asset=asset, date_tag=d_ymd, event_id=eid, barrier_market_id=mid,
                    barrier_question=str(m.get("question") or ""), spot=spot, strike=strike,
                    direction=direction, iv_annual=iv, tte_days=tte_d, expiry_above_yes_mid=exp_mid,
                    barrier_yes_book=books[yt], barrier_no_book=books[nt],
                    volume_usd=sf(m.get("volumeNum", m.get("volume"))),
                    fees_enabled=m.get("feesEnabled"), fee_type=m.get("feeType"),
                    is_weekend_utc=is_wknd, nav_usd=self.nav_usd, factor_headroom_usd=None,
                    tte_barrier_sec=tte_bar_sec, tte_expiry_sec=tte_exp_sec,
                )
            if c_5g_live:
                tok_5gl = yt if c_5g_live["side"] == "YES" else nt
                self._emit_generic_barbell_live_signal(
                    "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV", sig_prefix="BB_T5G", cand=c_5g_live, m=m,
                    eid=eid, tok=tok_5gl, category="crypto", now_ts=now_ts,
                )

    def _eval_t5h_combat_and_esports_trees(
        self,
        *,
        esports_events: Sequence[Mapping[str, Any]],
        ufc_events: Sequence[Mapping[str, Any]],
        tennis_events: Sequence[Mapping[str, Any]],
        books: Mapping[str, L2BookSnapshot],
        now_ts: float,
    ) -> None:
        if self._is_track_paused("T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES"):
            return
        for ev in esports_events:
            if ev.get("_pinned_fair_prob_only"):
                continue
            eid = str(ev.get("id") or "")
            tl_e = str(ev.get("title") or "").lower()
            if str(ev.get("_series_format") or "").lower() == "bo5" or ("bo5" in tl_e and "bo3" not in tl_e):
                continue
            mkts = [m for m in (ev.get("markets") or []) if isinstance(m, Mapping)]
            m1_m = next((m for m in mkts if str(m.get("sportsMarketType") or "").lower() == "child_moneyline" and any(k in str(m.get("question") or "").lower() for k in ("map 1", "game 1"))), None)
            m2_m = next((m for m in mkts if str(m.get("sportsMarketType") or "").lower() == "child_moneyline" and any(k in str(m.get("question") or "").lower() for k in ("map 2", "game 2"))), None)
            if m1_m is None or m2_m is None:
                continue
            m1_yt, _ = extract_yes_no_tokens(m1_m)
            m2_yt, _ = extract_yes_no_tokens(m2_m)
            if not m1_yt or not m2_yt or m1_yt not in books or m2_yt not in books:
                continue
            m1_bk = books[m1_yt]
            m2_bk = books[m2_yt]
            if not m1_bk.bids or not m1_bk.asks or not m2_bk.bids or not m2_bk.asks:
                continue
            m1_mid = m1_bk.midpoint
            if not (m1_mid >= 0.96 or m1_mid <= 0.04):
                continue
            # PCL-070: Exact score-independent Post-Map-1 identity anchored directly on tight liquid Map 2 Winner!
            # Once Map 1 settles (`1-0`), at EVERY second of intermission and Map 2:
            #   `P(Over 2.5) == 1 - P(Map1Winner wins Map 2)`
            #   `P(Map1Winner -1.5) == P(Map1Winner wins Map 2)`
            m2_vol = sf(m2_m.get("volumeNum", m2_m.get("volume")))
            if m2_bk.spread > 0.04 or m2_vol < 1000.0:
                self._bump_track_diag("T5H", "esports_m2_illiquid")
                continue
            m1_outs = [str(x).strip().lower() for x in _parse_json_list_field(m1_m.get("outcomes"))]
            m2_outs = [str(x).strip().lower() for x in _parse_json_list_field(m2_m.get("outcomes"))]
            if len(m1_outs) != 2 or len(m2_outs) != 2 or set(m1_outs) != set(m2_outs):
                continue
            m1_winner_team = m1_outs[0] if m1_mid >= 0.96 else m1_outs[1]
            if m2_outs[0] == m1_winner_team:
                p_m2_winner = m2_bk.midpoint
            elif m2_outs[1] == m1_winner_team:
                p_m2_winner = 1.0 - m2_bk.midpoint
            else:
                continue
            if p_m2_winner >= 0.96 or p_m2_winner <= 0.04:
                continue
            for sm in mkts:
                smt = str(sm.get("sportsMarketType") or "").lower()
                ql = str(sm.get("question") or "").lower()
                sm_outs = [str(x).strip().lower() for x in _parse_json_list_field(sm.get("outcomes"))]
                if len(sm_outs) != 2:
                    continue
                p_fair: Optional[float] = None
                id_rule = ""
                if smt == "totals" and "2.5" in ql and sm_outs[0] == "over" and sm_outs[1] == "under":
                    p_fair = 1.0 - p_m2_winner
                    id_rule = "POST_M1_OVER25_EQ_M2_LOSER"
                elif smt == "map_handicap" and "1.5" in ql and set(sm_outs) == set(m1_outs):
                    parts = re.split(r"\bvs\.?\b", ql, maxsplit=1)
                    if len(parts) != 2:
                        continue
                    p0_txt, p1_txt = parts[0], parts[1]
                    o0_in_p0 = bool(sm_outs[0] and sm_outs[0] in p0_txt)
                    o0_in_p1 = bool(sm_outs[0] and sm_outs[0] in p1_txt)
                    o1_in_p0 = bool(sm_outs[1] and sm_outs[1] in p0_txt)
                    o1_in_p1 = bool(sm_outs[1] and sm_outs[1] in p1_txt)
                    normal_ord = (o0_in_p0 or o1_in_p1) and not (o0_in_p1 or o1_in_p0)
                    rev_ord = (o0_in_p1 or o1_in_p0) and not (o0_in_p0 or o1_in_p1)
                    if normal_ord:
                        o0_half, o1_half = p0_txt, p1_txt
                    elif rev_ord:
                        o0_half, o1_half = p1_txt, p0_txt
                    else:
                        continue
                    if sm_outs[0] == m1_winner_team and "-1.5" in o0_half and "+1.5" in o1_half:
                        p_fair = p_m2_winner
                        id_rule = "POST_M1_HC_W_M15_EQ_M2_WIN"
                    elif sm_outs[1] == m1_winner_team and "+1.5" in o0_half and "-1.5" in o1_half:
                        p_fair = 1.0 - p_m2_winner
                        id_rule = "POST_M1_HC_L_P15_EQ_M2_LOSE"
                if p_fair is None:
                    continue
                syt, snt = extract_yes_no_tokens(sm)
                smid = str(sm.get("id") or "")
                if not smid or not syt or not snt or syt not in books or snt not in books:
                    continue
                self._record_live_fair_prob(smid, p_fair, now_ts, "T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES")
                fkey = f"CTREE:ESPORTS_POST_MAP1:{eid}"
                hr = max(0.0, self.nav_usd * 0.10 - self._factor_exposure_usd(fkey))
                c_5h = evaluate_t5h_esports_postmap1_and_combat_trees(
                    sport_kind="ESPORTS_POST_MAP1", event_id=eid, market_id=smid,
                    question=str(sm.get("question") or ""), p_yes_model=p_fair,
                    yes_book=books[syt], no_book=books[snt], volume_usd=sf(sm.get("volumeNum", sm.get("volume"))),
                    nav_usd=self.nav_usd, factor_headroom_usd=hr,
                    diag_meta={"m1_mid": round(m1_mid, 3), "p_m2_winner": round(p_m2_winner, 4), "id_rule": id_rule},
                )
                if c_5h:
                    self._bump_track_diag("T5H", "passed_esports_m1")
                    tok = syt if c_5h["side"] == "YES" else snt
                    self._post_maker_shadow_quote("T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES", f"5H_MK_{smid}_{c_5h['side']}", c_5h, tok, now_ts, max_resting=12)
                else:
                    self._bump_track_diag("T5H", "esports_m1_edge")
                c_5h_live = c_5h
                if c_5h_live is None and hr < (self.nav_usd * 0.05):
                    c_5h_live = evaluate_t5h_esports_postmap1_and_combat_trees(
                        sport_kind="ESPORTS_POST_MAP1", event_id=eid, market_id=smid,
                        question=str(sm.get("question") or ""), p_yes_model=p_fair,
                        yes_book=books[syt], no_book=books[snt], volume_usd=sf(sm.get("volumeNum", sm.get("volume"))),
                        nav_usd=self.nav_usd, factor_headroom_usd=None,
                        diag_meta={"m1_mid": round(m1_mid, 3), "p_m2_winner": round(p_m2_winner, 4), "id_rule": id_rule},
                    )
                if c_5h_live:
                    tok_l = syt if c_5h_live["side"] == "YES" else snt
                    self._emit_generic_barbell_live_signal(
                        "T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES", sig_prefix="BB_T5H", cand=c_5h_live, m=sm,
                        eid=eid, tok=tok_l, category="sports", now_ts=now_ts,
                        execution_mode="POST_ONLY_MAKER", allow_inplay=True,
                    )

        for ev in ufc_events:
            eid = str(ev.get("id") or "")
            mkts = ev.get("markets") or []
            dist_m = next((m for m in mkts if str(m.get("sportsMarketType") or "").lower() == "ufc_go_the_distance"), None)
            dec_m = next((m for m in mkts if str(m.get("sportsMarketType") or "").lower() == "ufc_method_of_finish" and "decision" in str(m.get("question") or "").lower()), None)
            ko_m = next((m for m in mkts if str(m.get("sportsMarketType") or "").lower() == "ufc_method_of_victory" and "will the fight be won by ko" in str(m.get("question") or "").lower()), None)
            sub_m = next((m for m in mkts if str(m.get("sportsMarketType") or "").lower() == "ufc_method_of_victory" and "will the fight be won by submission" in str(m.get("question") or "").lower()), None)
            pairs_to_check: List[Tuple[Mapping[str, Any], float, str]] = []
            if dist_m and dec_m:
                d_yt, _ = extract_yes_no_tokens(dist_m)
                dc_yt, _ = extract_yes_no_tokens(dec_m)
                if d_yt and dc_yt and d_yt in books and dc_yt in books and books[d_yt].bids and books[d_yt].asks and books[dc_yt].bids and books[dc_yt].asks:
                    if books[d_yt].spread <= 0.08:
                        pairs_to_check.append((dec_m, books[d_yt].midpoint, "DIST_EQ_DEC"))
                    else:
                        self._bump_track_diag("T5H", "ufc_wide_anchor")
                    if books[dc_yt].spread <= 0.08:
                        pairs_to_check.append((dist_m, books[dc_yt].midpoint, "DEC_EQ_DIST"))
                    else:
                        self._bump_track_diag("T5H", "ufc_wide_anchor")
            if dist_m and ko_m and sub_m:
                k_yt, _ = extract_yes_no_tokens(ko_m)
                s_yt, _ = extract_yes_no_tokens(sub_m)
                if k_yt and s_yt and k_yt in books and s_yt in books and books[k_yt].bids and books[k_yt].asks and books[s_yt].bids and books[s_yt].asks:
                    if books[k_yt].spread <= 0.06 and books[s_yt].spread <= 0.06:
                        p_dist_imp = max(0.03, min(0.97, 1.0 - books[k_yt].midpoint - books[s_yt].midpoint))
                        pairs_to_check.append((dist_m, p_dist_imp, "DIST_EQ_1_MINUS_KO_SUB"))
                    else:
                        self._bump_track_diag("T5H", "ufc_wide_anchor")
            for tm, p_fair, rule_lbl in pairs_to_check:
                gs_u = parse_game_start_ts(tm.get("gameStartTime"))
                if gs_u > 0.0 and (gs_u - now_ts) < 180.0:
                    continue
                tyt, tnt = extract_yes_no_tokens(tm)
                tmid = str(tm.get("id") or "")
                if not tmid or not tyt or not tnt or tyt not in books or tnt not in books:
                    continue
                self._record_live_fair_prob(tmid, p_fair, now_ts, "T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES")
                fkey = f"CTREE:UFC_PARTITION:{eid}"
                hr = max(0.0, self.nav_usd * 0.10 - self._factor_exposure_usd(fkey))
                c_5h = evaluate_t5h_esports_postmap1_and_combat_trees(
                    sport_kind="UFC_PARTITION", event_id=eid, market_id=tmid,
                    question=str(tm.get("question") or ""), p_yes_model=p_fair,
                    yes_book=books[tyt], no_book=books[tnt], volume_usd=sf(tm.get("volumeNum", tm.get("volume"))),
                    nav_usd=self.nav_usd, factor_headroom_usd=hr, game_start_ts=gs_u,
                    diag_meta={"ufc_rule": rule_lbl},
                )
                if c_5h:
                    self._bump_track_diag("T5H", "passed_ufc")
                    tok = tyt if c_5h["side"] == "YES" else tnt
                    self._post_maker_shadow_quote("T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES", f"5H_MK_{tmid}_{c_5h['side']}", c_5h, tok, now_ts, max_resting=12)
                else:
                    self._bump_track_diag("T5H", "ufc_edge")
                c_5h_live = c_5h
                if c_5h_live is None and hr < (self.nav_usd * 0.05):
                    c_5h_live = evaluate_t5h_esports_postmap1_and_combat_trees(
                        sport_kind="UFC_PARTITION", event_id=eid, market_id=tmid,
                        question=str(tm.get("question") or ""), p_yes_model=p_fair,
                        yes_book=books[tyt], no_book=books[tnt], volume_usd=sf(tm.get("volumeNum", tm.get("volume"))),
                        nav_usd=self.nav_usd, factor_headroom_usd=None, game_start_ts=gs_u,
                        diag_meta={"ufc_rule": rule_lbl},
                    )
                if c_5h_live:
                    tok_l = tyt if c_5h_live["side"] == "YES" else tnt
                    self._emit_generic_barbell_live_signal(
                        "T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES", sig_prefix="BB_T5H", cand=c_5h_live, m=tm,
                        eid=eid, tok=tok_l, category="sports", now_ts=now_ts, execution_mode="POST_ONLY_MAKER", game_start_ts=gs_u,
                    )

        for ev in tennis_events:
            eid = str(ev.get("id") or "")
            mkts = ev.get("markets") or []
            ml_m = next((m for m in mkts if str(m.get("sportsMarketType") or "").lower() == "moneyline"), None)
            if ml_m is None:
                continue
            gs_t = parse_game_start_ts(ml_m.get("gameStartTime"))
            if gs_t > 0.0 and (gs_t - now_ts) < 180.0:
                continue
            ml_yt, _ = extract_yes_no_tokens(ml_m)
            if not ml_yt or ml_yt not in books or not books[ml_yt].bids or not books[ml_yt].asks or books[ml_yt].spread > 0.05:
                continue
            q_set = invert_bo3_match_prob(books[ml_yt].midpoint)
            if q_set is None:
                continue
            for sm in mkts:
                ql = str(sm.get("question") or "").lower()
                if "set 1" in ql or "1st set" in ql:
                    p_fair = q_set
                elif "total sets" in ql and "2.5" in ql:
                    p_fair = 2.0 * q_set * (1.0 - q_set)
                else:
                    continue
                syt, snt = extract_yes_no_tokens(sm)
                smid = str(sm.get("id") or "")
                if not smid or not syt or not snt or syt not in books or snt not in books:
                    continue
                self._record_live_fair_prob(smid, p_fair, now_ts, "T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES")
                fkey = f"CTREE:TENNIS_BO3:{eid}"
                hr = max(0.0, self.nav_usd * 0.10 - self._factor_exposure_usd(fkey))
                c_5h = evaluate_t5h_esports_postmap1_and_combat_trees(
                    sport_kind="TENNIS_BO3", event_id=eid, market_id=smid,
                    question=str(sm.get("question") or ""), p_yes_model=p_fair,
                    yes_book=books[syt], no_book=books[snt], volume_usd=sf(sm.get("volumeNum", sm.get("volume"))),
                    nav_usd=self.nav_usd, factor_headroom_usd=hr, game_start_ts=gs_t,
                    diag_meta={"q_set": round(q_set, 4)},
                )
                if c_5h:
                    self._bump_track_diag("T5H", "passed_tennis")
                    tok = syt if c_5h["side"] == "YES" else snt
                    self._post_maker_shadow_quote("T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES", f"5H_MK_{smid}_{c_5h['side']}", c_5h, tok, now_ts, max_resting=12)
                else:
                    self._bump_track_diag("T5H", "tennis_edge")
                c_5h_live = c_5h
                if c_5h_live is None and hr < (self.nav_usd * 0.05):
                    c_5h_live = evaluate_t5h_esports_postmap1_and_combat_trees(
                        sport_kind="TENNIS_BO3", event_id=eid, market_id=smid,
                        question=str(sm.get("question") or ""), p_yes_model=p_fair,
                        yes_book=books[syt], no_book=books[snt], volume_usd=sf(sm.get("volumeNum", sm.get("volume"))),
                        nav_usd=self.nav_usd, factor_headroom_usd=None, game_start_ts=gs_t,
                        diag_meta={"q_set": round(q_set, 4)},
                    )
                if c_5h_live:
                    tok_l = syt if c_5h_live["side"] == "YES" else snt
                    self._emit_generic_barbell_live_signal(
                        "T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES", sig_prefix="BB_T5H", cand=c_5h_live, m=sm,
                        eid=eid, tok=tok_l, category="sports", now_ts=now_ts, execution_mode="POST_ONLY_MAKER", game_start_ts=gs_t,
                    )

    def _eval_t5i_negrisk_spillover(
        self,
        ev: Mapping[str, Any],
        *,
        books: Mapping[str, L2BookSnapshot],
        now_ts: float,
    ) -> None:
        if self._is_track_paused("T5I_NEGRISK_ELIMINATION_SPILLOVER"):
            return
        eid = str(ev.get("id") or "")
        if not eid or not bool(ev.get("negRisk")) or bool(ev.get("negRiskAugmented")):
            return
        legs: List[Dict[str, Any]] = []
        tok_by_mid: Dict[str, Tuple[str, Mapping[str, Any]]] = {}
        for m in (ev.get("markets") or []):
            mid = str(m.get("id") or "")
            yt, _ = extract_yes_no_tokens(m)
            if not mid or not yt or yt not in books or not books[yt].bids or not books[yt].asks:
                continue
            prev_rec = self._sibling_mid_hist.get(yt)
            if prev_rec is None:
                continue
            legs.append({
                "market_id": mid,
                "question": str(m.get("question") or ""),
                "mid_prev": prev_rec[1],
                "yes_book": books[yt],
                "volume_usd": sf(m.get("volumeNum", m.get("volume"))),
                "fees_enabled": m.get("feesEnabled"),
                "fee_type": m.get("feeType"),
                "category": "other",
            })
            tok_by_mid[mid] = (yt, m)
        if len(legs) < 3:
            return
        fkey = f"SPILL:{eid}"
        hr = max(0.0, self.nav_usd * 0.10 - self._factor_exposure_usd(fkey))
        c_5i = evaluate_t5i_negrisk_elimination_spillover(
            event_id=eid, title=str(ev.get("title") or ""), neg_risk=True, neg_risk_augmented=False,
            legs=legs, nav_usd=self.nav_usd, factor_headroom_usd=hr,
        )
        if c_5i and c_5i["market_id"] in tok_by_mid:
            self._bump_track_diag("T5I", "passed")
            tok, mm = tok_by_mid[c_5i["market_id"]]
            self._open_shadow_position("T5I_NEGRISK_ELIMINATION_SPILLOVER", f"5I_{c_5i['market_id']}_YES", c_5i, tok, books[tok].midpoint, now_ts)
            self._emit_generic_barbell_live_signal(
                "T5I_NEGRISK_ELIMINATION_SPILLOVER", sig_prefix="BB_T5I", cand=c_5i, m=mm,
                eid=eid, tok=tok, category="other", now_ts=now_ts,
            )
        else:
            self._bump_track_diag("T5I", "no_spillover")

    def _eval_t5j_behavioral_maker(
        self,
        ev: Mapping[str, Any],
        *,
        books: Mapping[str, L2BookSnapshot],
        now_ts: float,
    ) -> None:
        if self._is_track_paused("T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY"):
            return
        _live_open_mids_5j, _ = self._load_live_open_market_and_token_ids()
        eid = str(ev.get("id") or "")
        mkts = ev.get("markets") or []
        if not eid or not mkts:
            return
        is_aug = bool(ev.get("negRiskAugmented"))
        n_mkts = len(mkts)
        yes_sum = 0.0
        for m in mkts:
            yt, _ = extract_yes_no_tokens(m)
            if yt and yt in books and books[yt].bids and books[yt].asks:
                yes_sum += books[yt].midpoint
        _ev_emitted_5j = False
        for m in mkts:
            mid = str(m.get("id") or "")
            yt, nt = extract_yes_no_tokens(m)
            if not mid or not yt or not nt or yt not in books or nt not in books:
                continue
            yb, nb = books[yt], books[nt]
            if not yb.bids or not yb.asks or not nb.bids or not nb.asks:
                continue
            end_ts = parse_iso_ts(m.get("endDate"))
            tte_d = (end_ts - now_ts) / 86400.0 if end_ts > 0.0 else 0.0
            spike_4h = self._update_4h_spike_delta(yt, yb.midpoint, now_ts)
            dp5m_y = self._peek_price_delta_5m(yt, yb.midpoint)
            c_5j = (
                None
                if _ev_emitted_5j
                else evaluate_t5j_zero_fee_upspike_fade_and_polarity(
                    event_id=eid, market_id=mid, question=str(m.get("question") or ""),
                    yes_book=yb, no_book=nb, volume_usd=sf(m.get("volumeNum", m.get("volume"))),
                    tte_days=tte_d, fees_enabled=m.get("feesEnabled"), fee_type=m.get("feeType"),
                    uma_status=str(m.get("umaResolutionStatus") or ""),
                    neg_risk_augmented=is_aug, event_market_count=n_mkts, event_yes_mid_sum=yes_sum,
                    spike_delta_4h=spike_4h, dp5m_yes=dp5m_y, nav_usd=self.nav_usd,
                    max_tte_days=7.5,
                )
            )
            if c_5j:
                _ev_emitted_5j = True
                fkey = str(c_5j.get("factor_key") or f"BEHAV:{eid}")
                self._bump_track_diag("T5J", f"passed_{c_5j['sub_engine'][:7]}")
                tok = yt if c_5j["side"] == "YES" else nt
                _pm_5j = sf(c_5j.get("p_model"), -1.0)
                if 0.0 < _pm_5j < 1.0:
                    self._record_live_fair_prob(
                        mid, _pm_5j if c_5j["side"] == "YES" else (1.0 - _pm_5j), now_ts,
                        "T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY",
                    )
                if self._factor_exposure_usd(fkey) < self.nav_usd * 0.08:
                    self._post_maker_shadow_quote("T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY", f"5J_MK_{mid}_{c_5j['side']}", c_5j, tok, now_ts, max_resting=15)
                # PCL-068/PCL-069: Emit live ONLY when L1/inside-spread (`limit_px >= best_bid - 1e-9`), NEVER buried!
                if sf(c_5j.get("limit_px"), 0.0) >= float(books[tok].best_bid) - 1e-9:
                    self._emit_generic_barbell_live_signal(
                        "T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY", sig_prefix="BB_T5J", cand=c_5j, m=m,
                        eid=eid, tok=tok, category="other", now_ts=now_ts, execution_mode="POST_ONLY_MAKER",
                    )
                else:
                    self._bump_track_diag("T5J", "live_buried_filtered")
            else:
                view_5j = _compute_t5j_behavioral_view(
                    market_id=mid, question=str(m.get("question") or ""),
                    yes_book=yb, no_book=nb, volume_usd=sf(m.get("volumeNum", m.get("volume"))),
                    tte_days=tte_d, fees_enabled=m.get("feesEnabled"), fee_type=m.get("feeType"),
                    uma_status=str(m.get("umaResolutionStatus") or ""),
                    neg_risk_augmented=is_aug, event_market_count=n_mkts, event_yes_mid_sum=yes_sum,
                    spike_delta_4h=spike_4h, dp5m_yes=dp5m_y, max_tte_days=7.5,
                )
                if view_5j is not None:
                    _, _side_v, _pside_v, _ = view_5j
                    self._record_live_fair_prob(
                        mid, _pside_v if _side_v == "YES" else (1.0 - _pside_v), now_ts,
                        "T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY",
                    )
                elif (
                    mid in _live_open_mids_5j
                    and str(m.get("umaResolutionStatus") or "").strip().lower() != "disputed"
                    and yb.spread <= 0.05
                    and nb.spread <= 0.05
                    and 0.005 < yb.midpoint < 0.995
                ):
                    # PCL-105: Once a T5J upspike mean-reverts below +10c (or post-restart 4h history resets),
                    # fair value on a tight non-disputed book has converged to live midpoint `yb.midpoint`.
                    # Strictly unlocks `CONVERGED_PROFIT_TAKE` (bid >= entry + 2c) for held live positions;
                    # mathematically cannot trigger spurious `NEG_EV_SALVAGE` because `net_bid < mid`.
                    self._record_live_fair_prob(
                        mid, yb.midpoint, now_ts,
                        "T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY",
                    )
                if not _ev_emitted_5j:
                    self._bump_track_diag("T5J", "no_signal")

    def _eval_t6a_soccer_trees(
        self,
        *,
        soccer_paired_events: Sequence[Mapping[str, Any]],
        books: Mapping[str, L2BookSnapshot],
        now_ts: float,
    ) -> None:
        if not soccer_paired_events or self._is_track_paused("T6A_SOCCER_DIXON_COLES_3WAY_TREE_RV"):
            return
        for pair in soccer_paired_events:
            eid = str(pair.get("id") or "")
            h_team = str(pair.get("home_team") or "").strip()
            a_team = str(pair.get("away_team") or "").strip()
            gs_ts = sf(pair.get("game_start_ts"), 0.0)
            if not eid or not h_team or not a_team or not pair.get("submarkets"):
                continue
            if gs_ts > 0.0 and (gs_ts - now_ts) < 180.0:
                continue
            ml_home_bk: Optional[L2BookSnapshot] = None
            ml_draw_bk: Optional[L2BookSnapshot] = None
            ml_away_bk: Optional[L2BookSnapshot] = None
            for mm in (pair.get("ml_markets") or []):
                yt_m, _ = extract_yes_no_tokens(mm)
                if not yt_m or yt_m not in books:
                    continue
                q_ml = str(mm.get("question") or "")
                ql_ml = q_ml.lower()
                git_ml = str(mm.get("groupItemTitle") or "").strip()
                if "draw" in ql_ml or git_ml.lower() == "draw":
                    ml_draw_bk = books[yt_m]
                else:
                    m_win = re.search(r"will\s+(.+?)\s+win\b", q_ml, flags=re.IGNORECASE)
                    cand_lbl = git_ml or (m_win.group(1).strip() if m_win else q_ml)
                    is_h = team_label_matches(cand_lbl, [h_team], allow_word_contains=True)
                    is_a = team_label_matches(cand_lbl, [a_team], allow_word_contains=True)
                    if is_h and not is_a:
                        ml_home_bk = books[yt_m]
                    elif is_a and not is_h:
                        ml_away_bk = books[yt_m]
            if ml_home_bk is None or ml_draw_bk is None or ml_away_bk is None:
                self._bump_track_diag("T6A", "missing_3way_books")
                continue

            sub_rows: List[Dict[str, Any]] = []
            for sm in (pair.get("submarkets") or []):
                mid_s = str(sm.get("id") or "")
                smt = str(sm.get("sportsMarketType") or "").strip().lower()
                q_s = str(sm.get("question") or "").strip()
                ql_s = q_s.lower()
                if not mid_s or any(w in ql_s for w in ("1st half", "2nd half", "first half", "second half", "1h ", "2h ")):
                    continue
                outs = [str(x).strip() for x in _parse_json_list_field(sm.get("outcomes"))]
                yt_s, nt_s = extract_yes_no_tokens(sm)
                if len(outs) != 2 or not yt_s or not nt_s or yt_s not in books or nt_s not in books:
                    continue
                kind_s = ""
                line_s = 0.0
                is_home_s = True
                if smt == "spreads":
                    mo = _T2B_SPREAD_Q_RE.search(q_s)
                    if not mo:
                        continue
                    q_team = mo.group(1).strip()
                    line_s = sf(mo.group(2), 0.0)
                    if not _is_half_point_line(line_s):
                        continue
                    # Verify outcomes[0] == q_team and unambiguous Home vs Away mapping
                    if not team_label_matches(q_team, [outs[0]], allow_word_contains=True):
                        continue
                    o0_h = team_label_matches(outs[0], [h_team], allow_word_contains=True)
                    o0_a = team_label_matches(outs[0], [a_team], allow_word_contains=True)
                    if o0_h == o0_a:
                        continue
                    kind_s = "SPREAD"
                    is_home_s = o0_h
                elif smt == "totals":
                    if outs[0].lower() != "over" or outs[1].lower() != "under":
                        continue
                    mt = _T2B_TOTAL_Q_RE.search(q_s)
                    if not mt:
                        continue
                    line_s = sf(mt.group(1), 0.0)
                    if line_s < 0.5 or not _is_half_point_line(line_s):
                        continue
                    kind_s = "TOTAL"
                elif smt == "both_teams_to_score":
                    if outs[0].lower() != "yes" or outs[1].lower() != "no":
                        continue
                    kind_s = "BTTS"
                elif smt == "soccer_team_totals":
                    if outs[0].lower() != "over" or outs[1].lower() != "under":
                        continue
                    m_tt = re.search(r":\s*(.+?)\s+(?:o/u|over/under)\s*([0-9]+(?:\.[0-9]+)?)", q_s, flags=re.IGNORECASE)
                    if not m_tt:
                        continue
                    tt_team = m_tt.group(1).strip()
                    line_s = sf(m_tt.group(2), 0.0)
                    if line_s < 0.5 or not _is_half_point_line(line_s):
                        continue
                    tt_h = team_label_matches(tt_team, [h_team], allow_word_contains=True)
                    tt_a = team_label_matches(tt_team, [a_team], allow_word_contains=True)
                    if tt_h == tt_a:
                        continue
                    kind_s = "TEAM_TOTAL"
                    is_home_s = tt_h
                else:
                    continue
                sub_rows.append({
                    "market_id": mid_s,
                    "event_id": str(sm.get("_event_id") or pair.get("more_event_id") or eid),
                    "question": q_s,
                    "kind": kind_s,
                    "line": line_s,
                    "is_home_team": is_home_s,
                    "yes_book": books[yt_s],
                    "no_book": books[nt_s],
                    "volume_usd": sf(sm.get("volumeNum", sm.get("volume")), 0.0),
                    "fees_enabled": sm.get("feesEnabled"),
                    "fee_type": sm.get("feeType"),
                    "uma_status": str(sm.get("umaResolutionStatus") or ""),
                    "_m": sm, "_yt": yt_s, "_nt": nt_s,
                })

            if not sub_rows:
                self._bump_track_diag("T6A", "no_submarkets")
                continue
            fkey = f"SOCCER_DC:{eid}"
            hr = max(0.0, self.nav_usd * 0.10 - self._factor_exposure_usd(fkey))
            c_6a = evaluate_t6a_soccer_dixon_coles_tree_rv(
                event_id=eid, match_title=str(pair.get("title") or ""),
                home_team=h_team, away_team=a_team,
                ml_home_yes_book=ml_home_bk, ml_draw_yes_book=ml_draw_bk, ml_away_yes_book=ml_away_bk,
                submarkets=sub_rows, game_start_ts=gs_ts, now_ts=now_ts,
                nav_usd=self.nav_usd, factor_headroom_usd=hr,
            )
            if c_6a:
                self._bump_track_diag("T6A", "passed")
                rm = next((r for r in sub_rows if r["market_id"] == c_6a["market_id"]), None)
                if rm:
                    tok = rm["_yt"] if c_6a["side"] == "YES" else rm["_nt"]
                    p_yf = sf(c_6a.get("p_yes_fair"), -1.0)
                    if 0.0 < p_yf < 1.0:
                        self._record_live_fair_prob(c_6a["market_id"], p_yf, now_ts, "T6A_SOCCER_DIXON_COLES_3WAY_TREE_RV")
                    self._post_maker_shadow_quote(
                        "T6A_SOCCER_DIXON_COLES_3WAY_TREE_RV",
                        f"6A_MK_{c_6a['market_id']}_{c_6a['side']}",
                        c_6a, tok, now_ts, max_resting=15,
                    )
                    if sf(c_6a.get("limit_px"), 0.0) >= float(books[tok].best_bid) - 1e-9:
                        self._emit_generic_barbell_live_signal(
                            "T6A_SOCCER_DIXON_COLES_3WAY_TREE_RV", sig_prefix="BB_T6A", cand=c_6a,
                            m=rm["_m"], eid=rm["event_id"], tok=tok, category="sports", now_ts=now_ts,
                            execution_mode="POST_ONLY_MAKER", game_start_ts=gs_ts,
                        )
            else:
                self._bump_track_diag("T6A", "no_dc_edge")

    def _eval_t6b_barrier_surfaces(
        self,
        *,
        barrier_markets: Sequence[Mapping[str, Any]],
        deribit_snap: Mapping[str, Mapping[str, Any]],
        equity_vol_snap: Optional[Mapping[str, Mapping[str, Any]]],
        books: Mapping[str, L2BookSnapshot],
        now_ts: float,
    ) -> None:
        if not barrier_markets or self._is_track_paused("T6B_TOUCH_BARRIER_SURFACE_AND_TERM_RV"):
            return
        groups: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}
        seen_mids: Set[str] = set()
        eq_map = {"XAU_FUT": "XAU", "XAG_FUT": "XAG"}
        for m in barrier_markets:
            mid = str(m.get("id") or "")
            if not mid or mid in seen_mids:
                continue
            seen_mids.add(mid)
            q = str(m.get("question") or "")
            etitle = str(m.get("_event_title") or "")
            parsed = parse_touch_barrier_ladder_question(q, etitle)
            if parsed is None:
                continue
            asset, direction, strike = parsed
            # PCL-074: Re-disambiguate unmarked `hit`/`reach` below known live spot into `DOWN`!
            _sp_est_6b = 0.0
            if asset in deribit_snap and isinstance(deribit_snap.get(asset), Mapping):
                _sp_est_6b = sf(deribit_snap[asset].get("spot"), 0.0)
            elif equity_vol_snap and eq_map.get(asset, asset) in equity_vol_snap and asset not in ("XAU_SPOT", "XAG_SPOT"):
                _es_6b = equity_vol_snap.get(eq_map.get(asset, asset))
                if isinstance(_es_6b, Mapping):
                    _sp_est_6b = sf(_es_6b.get("spot"), 0.0)
            if _sp_est_6b > 0.0:
                _p2 = parse_touch_barrier_ladder_question(q, etitle, spot=_sp_est_6b)
                if _p2 is not None:
                    asset, direction, strike = _p2
            yt, nt = extract_yes_no_tokens(m)
            if not yt or not nt or yt not in books or nt not in books:
                continue
            end_ts = parse_iso_ts(m.get("endDate"))
            tte_d = (end_ts - now_ts) / 86400.0 if end_ts > 0.0 else 0.0
            if not (0.20 <= tte_d <= 32.0):
                continue
            h_key = _crypto_event_date_ymd(q, m.get("endDate"), end_ts, now_ts) or f"E{str(m.get('_event_id') or mid)}"
            iv_row = 0.0
            if asset in deribit_snap and isinstance(deribit_snap.get(asset), Mapping):
                iv_lu = lookup_deribit_iv(deribit_snap[asset], strike, min(14.0, tte_d))
                if iv_lu is not None:
                    iv_row = float(iv_lu)
            groups.setdefault((asset, direction), []).append({
                "market_id": mid,
                "event_id": str(m.get("_event_id") or mid),
                "question": q,
                "strike": strike,
                "tte_days": tte_d,
                "horizon_key": h_key,
                "iv_annual": iv_row,
                "yes_book": books[yt],
                "no_book": books[nt],
                "volume_usd": sf(m.get("volumeNum", m.get("volume")), 0.0),
                "fees_enabled": m.get("feesEnabled"),
                "fee_type": m.get("feeType"),
                "uma_status": str(m.get("umaResolutionStatus") or ""),
                "_m": m, "_yt": yt, "_nt": nt,
            })

        for (asset, direction), rungs in groups.items():
            if len(rungs) < 2:
                continue
            spot_v = 0.0
            iv_v = 0.0
            if asset in deribit_snap and isinstance(deribit_snap.get(asset), Mapping):
                spot_v = sf(deribit_snap[asset].get("spot"), 0.0)
            elif equity_vol_snap and eq_map.get(asset, asset) in equity_vol_snap and asset not in ("XAU_SPOT", "XAG_SPOT"):
                es = equity_vol_snap.get(eq_map.get(asset, asset))
                if isinstance(es, Mapping):
                    spot_v = sf(es.get("spot"), 0.0)
                    iv_v = sf(es.get("vol_annual"), 0.0)
            fkey = f"BAR_SURF:{asset}"
            hr = max(0.0, self.nav_usd * 0.12 - self._factor_exposure_usd(fkey))
            c_6b = evaluate_t6b_touch_barrier_surface_and_term_rv(
                asset=asset, direction=direction, rungs=rungs, spot=spot_v, iv_annual=iv_v,
                nav_usd=self.nav_usd, factor_headroom_usd=hr, max_tte_days=32.0,
            )
            if c_6b:
                self._bump_track_diag("T6B", f"passed_{c_6b['execution_mode'][:5].lower()}")
                rm = next((r for r in rungs if r["market_id"] == c_6b["market_id"]), None)
                if rm:
                    tok = rm["_yt"] if c_6b["side"] == "YES" else rm["_nt"]
                    p_yf = sf(c_6b.get("p_yes_fair"), -1.0)
                    if 0.0 < p_yf < 1.0:
                        self._record_live_fair_prob(c_6b["market_id"], p_yf, now_ts, "T6B_TOUCH_BARRIER_SURFACE_AND_TERM_RV")
                    if c_6b["execution_mode"] == "TAKER":
                        self._open_shadow_position(
                            "T6B_TOUCH_BARRIER_SURFACE_AND_TERM_RV",
                            f"6B_TK_{c_6b['market_id']}_{c_6b['side']}",
                            c_6b, tok, books[tok].midpoint, now_ts,
                        )
                    else:
                        self._post_maker_shadow_quote(
                            "T6B_TOUCH_BARRIER_SURFACE_AND_TERM_RV",
                            f"6B_MK_{c_6b['market_id']}_{c_6b['side']}",
                            c_6b, tok, now_ts, max_resting=15,
                        )
                    _is_crypto_6b = asset in ("BTC", "ETH", "SOL", "XRP", "DOGE", "BNB", "HYPE", "SUI", "AVAX")
                    _live_tte_cap = 7.5 if _is_crypto_6b else 14.0
                    if sf(c_6b.get("tte_days"), 99.0) <= _live_tte_cap:
                        if c_6b["execution_mode"] == "TAKER" or sf(c_6b.get("limit_px"), 0.0) >= float(books[tok].best_bid) - 1e-9:
                            self._emit_generic_barbell_live_signal(
                                "T6B_TOUCH_BARRIER_SURFACE_AND_TERM_RV", sig_prefix="BB_T6B", cand=c_6b,
                                m=rm["_m"], eid=rm["event_id"], tok=tok,
                                category="crypto" if _is_crypto_6b else "finance",
                                now_ts=now_ts, execution_mode=c_6b["execution_mode"],
                            )
            else:
                self._bump_track_diag("T6B", "no_surface_kink")

    def _eval_t6c_ornn_surfaces(
        self,
        *,
        ornn_events: Sequence[Mapping[str, Any]],
        ornn_snap: Mapping[str, Mapping[str, Any]],
        books: Mapping[str, L2BookSnapshot],
        now_ts: float,
    ) -> None:
        if not ornn_events or not ornn_snap or self._is_track_paused("T6C_ORNN_COMPUTE_LADDER_AND_TERM_RV"):
            return
        cur_dt = datetime.fromtimestamp(now_ts, tz=timezone.utc)
        by_slate: Dict[Tuple[str, int, int], List[Dict[str, Any]]] = {}
        eid_by_slate: Dict[Tuple[str, int, int], str] = {}
        for ev in ornn_events:
            eid = str(ev.get("id") or "")
            etitle = str(ev.get("title") or "")
            ev_end_ts = parse_iso_ts(ev.get("endDate"))
            for m in (ev.get("markets") or []):
                mid = str(m.get("id") or "")
                q = str(m.get("question") or "")
                parsed = parse_ornn_market_question(q, etitle)
                if parsed is None:
                    continue
                gpu, yr, mon, strike, direction = parsed
                if (yr - cur_dt.year) * 12 + (mon - cur_dt.month) > 1 or (yr < cur_dt.year or (yr == cur_dt.year and mon < cur_dt.month)):
                    continue
                yt, nt = extract_yes_no_tokens(m)
                if not yt or not nt or yt not in books or nt not in books:
                    continue
                end_ts = parse_iso_ts(m.get("endDate")) or ev_end_ts
                tte_d = (end_ts - now_ts) / 86400.0 if end_ts > 0.0 else 14.0
                sk = (gpu, yr, mon)
                eid_by_slate.setdefault(sk, eid)
                by_slate.setdefault(sk, []).append({
                    "market_id": mid,
                    "event_id": eid,
                    "question": q,
                    "strike_usd": strike,
                    "direction": direction,
                    "tte_days": tte_d,
                    "yes_book": books[yt],
                    "no_book": books[nt],
                    "volume_usd": sf(m.get("volumeNum", m.get("volume")), 0.0),
                    "fees_enabled": m.get("feesEnabled"),
                    "fee_type": m.get("feeType"),
                    "uma_status": str(m.get("umaResolutionStatus") or ""),
                    "_m": m, "_yt": yt, "_nt": nt,
                })

        for (gpu, yr, mon), rungs in by_slate.items():
            if len(rungs) < 3:
                self._bump_track_diag("T6C", "rungs_lt_3")
                continue
            od = ornn_snap.get(gpu)
            if not isinstance(od, Mapping) or sf(od.get("spot"), 0.0) <= 0.0:
                continue
            ym_pfx = f"{yr:04d}-{mon:02d}-"
            mtd_prices = [sf(px) for d_s, px in (od.get("history") or []) if str(d_s).startswith(ym_pfx) and sf(px) > 0.0]
            fkey = f"ORNN:{gpu}:{yr:04d}-{mon:02d}"
            hr = max(0.0, self.nav_usd * 0.12 - self._factor_exposure_usd(fkey))
            c_6c = evaluate_t6c_ornn_compute_ladder_and_term_rv(
                gpu_code=gpu, target_year=yr, target_month=mon, event_id=eid_by_slate[(gpu, yr, mon)],
                spot_usd=sf(od["spot"]), month_realized_prices=mtd_prices, rungs=rungs,
                nav_usd=self.nav_usd, factor_headroom_usd=hr,
            )
            if c_6c:
                self._bump_track_diag("T6C", f"passed_{c_6c['execution_mode'][:5].lower()}")
                rm = next((r for r in rungs if r["market_id"] == c_6c["market_id"]), None)
                if rm:
                    tok = rm["_yt"] if c_6c["side"] == "YES" else rm["_nt"]
                    p_yf = sf(c_6c.get("p_yes_fair"), -1.0)
                    if 0.0 < p_yf < 1.0:
                        self._record_live_fair_prob(c_6c["market_id"], p_yf, now_ts, "T6C_ORNN_COMPUTE_LADDER_AND_TERM_RV")
                    if c_6c["execution_mode"] == "TAKER":
                        self._open_shadow_position(
                            "T6C_ORNN_COMPUTE_LADDER_AND_TERM_RV",
                            f"6C_TK_{c_6c['market_id']}_{c_6c['side']}",
                            c_6c, tok, books[tok].midpoint, now_ts,
                        )
                    else:
                        self._post_maker_shadow_quote(
                            "T6C_ORNN_COMPUTE_LADDER_AND_TERM_RV",
                            f"6C_MK_{c_6c['market_id']}_{c_6c['side']}",
                            c_6c, tok, now_ts, max_resting=15,
                        )
                    if sf(c_6c.get("tte_days"), 99.0) <= 35.0:
                        if c_6c["execution_mode"] == "TAKER" or sf(c_6c.get("limit_px"), 0.0) >= float(books[tok].best_bid) - 1e-9:
                            self._emit_generic_barbell_live_signal(
                                "T6C_ORNN_COMPUTE_LADDER_AND_TERM_RV", sig_prefix="BB_T6C", cand=c_6c,
                                m=rm["_m"], eid=rm["event_id"], tok=tok, category="zero_fees",
                                now_ts=now_ts, execution_mode=c_6c["execution_mode"],
                            )
            else:
                self._bump_track_diag("T6C", "no_krem_kink")

    def _eval_t6d_ml_spread_triangles(
        self,
        *,
        game_events: Sequence[Mapping[str, Any]],
        books: Mapping[str, L2BookSnapshot],
        now_ts: float,
    ) -> None:
        if not game_events or self._is_track_paused("T6D_US_SPORTS_ML_SPREAD_TRIANGLE_RV"):
            return
        seen_eids: Set[str] = set()
        for ev in game_events:
            eid = str(ev.get("id") or "")
            if not eid or eid in seen_eids:
                continue
            seen_eids.add(eid)
            lg = str(ev.get("league") or ev.get("league_hint") or "").strip().upper()
            if lg not in ("NBA", "NCAAB", "NFL", "CFB", "NHL"):
                continue
            mkts = [m for m in (ev.get("markets") or []) if isinstance(m, Mapping)]
            if len(mkts) < 2:
                continue

            ml_m = next(
                (
                    m for m in mkts
                    if str(m.get("sportsMarketType") or "").strip().lower() == "moneyline"
                    and "draw" not in str(m.get("question") or "").lower()
                ),
                None,
            )
            if ml_m is None:
                continue
            gs_ts = parse_game_start_ts(ml_m.get("gameStartTime") or ev.get("startTime") or ev.get("gameStartTime"))
            if gs_ts > 0.0 and (gs_ts - now_ts) < 180.0:
                continue
            ml_outs = [str(x).strip() for x in _parse_json_list_field(ml_m.get("outcomes"))]
            ml_yt, ml_nt = extract_yes_no_tokens(ml_m)
            if len(ml_outs) != 2 or not ml_yt or not ml_nt or ml_yt not in books or ml_nt not in books:
                continue
            ml_yb, ml_nb = books[ml_yt], books[ml_nt]
            if not ml_yb.bids or not ml_yb.asks or not ml_nb.bids or not ml_nb.asks:
                continue

            # For NHL, infer expected total goals from tightest O/U total market when present
            nhl_tot_est: Optional[float] = None
            if lg == "NHL":
                best_t_sp = 99.0
                for tm in mkts:
                    if str(tm.get("sportsMarketType") or "").strip().lower() != "totals":
                        continue
                    t_outs = [str(x).strip().lower() for x in _parse_json_list_field(tm.get("outcomes"))]
                    if len(t_outs) != 2 or t_outs[0] != "over" or t_outs[1] != "under":
                        continue
                    mt = _T2B_TOTAL_Q_RE.search(str(tm.get("question") or ""))
                    if not mt:
                        continue
                    ou_ln = sf(mt.group(1), 0.0)
                    if not (4.5 <= ou_ln <= 7.5) or not _is_half_point_line(ou_ln):
                        continue
                    tyt, _ = extract_yes_no_tokens(tm)
                    if not tyt or tyt not in books or not books[tyt].bids or not books[tyt].asks:
                        continue
                    tbk = books[tyt]
                    if tbk.spread <= 0.05 and 0.15 <= tbk.midpoint <= 0.85 and tbk.spread < best_t_sp:
                        best_t_sp = tbk.spread
                        # Invert Poisson P(G > floor(ou_ln)) == p_over via 28-step bisection
                        p_ov = tbk.midpoint
                        k_thr = int(math.floor(ou_ln))
                        lo_g, hi_g = 3.5, 8.5
                        for _ in range(28):
                            mg = 0.5 * (lo_g + hi_g)
                            cdf_le = 0.0
                            term = math.exp(-mg)
                            for kk in range(k_thr + 1):
                                if kk > 0:
                                    term *= mg / float(kk)
                                cdf_le += term
                            if (1.0 - cdf_le) < p_ov:
                                lo_g = mg
                            else:
                                hi_g = mg
                        nhl_tot_est = 0.5 * (lo_g + hi_g)

            sp_rows: List[Dict[str, Any]] = []
            for sm in mkts:
                if str(sm.get("sportsMarketType") or "").strip().lower() != "spreads":
                    continue
                q_s = str(sm.get("question") or "").strip()
                if not q_s or _T2B_NON_FULLGAME_RE.search(q_s):
                    continue
                mo = _T2B_SPREAD_Q_RE.search(q_s)
                if not mo:
                    continue
                q_team = mo.group(1).strip()
                ln_s = sf(mo.group(2), 0.0)
                if not _is_half_point_line(ln_s):
                    continue
                sp_outs = [str(x).strip() for x in _parse_json_list_field(sm.get("outcomes"))]
                syt, snt = extract_yes_no_tokens(sm)
                if len(sp_outs) != 2 or not syt or not snt or syt not in books or snt not in books:
                    continue
                if not team_label_matches(q_team, [sp_outs[0]]):
                    continue
                m0_0 = team_label_matches(sp_outs[0], [ml_outs[0]]) and team_label_matches(sp_outs[1], [ml_outs[1]])
                m0_1 = team_label_matches(sp_outs[0], [ml_outs[1]]) and team_label_matches(sp_outs[1], [ml_outs[0]])
                if m0_0 == m0_1:
                    continue
                sp_rows.append({
                    "market_id": str(sm.get("id") or ""),
                    "event_id": eid,
                    "question": q_s,
                    "line": ln_s,
                    "team_idx": 0 if m0_0 else 1,
                    "yes_book": books[syt],
                    "no_book": books[snt],
                    "volume_usd": sf(sm.get("volumeNum", sm.get("volume")), 0.0),
                    "uma_status": str(sm.get("umaResolutionStatus") or ""),
                    "_m": sm, "_yt": syt, "_nt": snt,
                })

            if not sp_rows:
                continue
            # PCL-091: Continuously refresh T6D fair probabilities across all valid spread rows even on
            # non-signaling (`no_triangle_edge`) cycles so live `NEG_EV_SALVAGE` & early-TP never go stale.
            if (
                (gs_ts <= 0.0 or (gs_ts - now_ts) >= 180.0)
                and float(ml_yb.spread) <= 0.04
                and sf(ml_m.get("volumeNum", ml_m.get("volume")), 0.0) >= 2000.0
            ):
                _dv_6d = power_devig_probs((ml_yb.midpoint, ml_nb.midpoint))
                if _dv_6d is not None and 0.06 <= _dv_6d[0] <= 0.94:
                    for _sr_fp in sp_rows:
                        _mid_sr = str(_sr_fp.get("market_id") or "")
                        if (
                            not _mid_sr
                            or _mid_sr in FROZEN_KMIA_MARKET_IDS
                            or str(_sr_fp.get("uma_status") or "").strip().lower() == "disputed"
                            or sf(_sr_fp.get("volume_usd"), 0.0) < 600.0
                        ):
                            continue
                        _yb_sr, _nb_sr = _sr_fp.get("yes_book"), _sr_fp.get("no_book")
                        if (
                            not isinstance(_yb_sr, L2BookSnapshot)
                            or not isinstance(_nb_sr, L2BookSnapshot)
                            or not _yb_sr.bids
                            or not _yb_sr.asks
                            or not _nb_sr.bids
                            or not _nb_sr.asks
                            or _yb_sr.spread > 0.06
                            or _nb_sr.spread > 0.06
                        ):
                            continue
                        _p_6d_fp = _compute_t6d_spread_fair_p_yes(
                            league=lg,
                            p0_ml=_dv_6d[0],
                            p1_ml=_dv_6d[1],
                            line=sf(_sr_fp.get("line"), 0.0),
                            team_idx=int(_sr_fp.get("team_idx", -1)),
                            total_goals_est=nhl_tot_est,
                        )
                        if _p_6d_fp is not None and 0.0 < _p_6d_fp < 1.0:
                            self._record_live_fair_prob(_mid_sr, _p_6d_fp, now_ts, "T6D_US_SPORTS_ML_SPREAD_TRIANGLE_RV")
            fkey = f"ML_SPR:{eid}"
            hr = max(0.0, self.nav_usd * 0.10 - self._factor_exposure_usd(fkey))
            c_6d = evaluate_t6d_us_sports_ml_spread_triangle_rv(
                event_id=eid, league=lg, match_title=str(ev.get("title") or ""),
                ml_team0_prob=ml_yb.midpoint, ml_team1_prob=ml_nb.midpoint,
                ml_spread_raw=ml_yb.spread, ml_volume_usd=sf(ml_m.get("volumeNum", ml_m.get("volume")), 0.0),
                spread_rows=sp_rows, total_goals_est=nhl_tot_est,
                game_start_ts=gs_ts, now_ts=now_ts, nav_usd=self.nav_usd, factor_headroom_usd=hr,
            )
            if c_6d:
                self._bump_track_diag("T6D", "passed")
                rm = next((r for r in sp_rows if r["market_id"] == c_6d["market_id"]), None)
                if rm:
                    tok = rm["_yt"] if c_6d["side"] == "YES" else rm["_nt"]
                    p_yf = sf(c_6d.get("p_yes_fair"), -1.0)
                    if 0.0 < p_yf < 1.0:
                        self._record_live_fair_prob(c_6d["market_id"], p_yf, now_ts, "T6D_US_SPORTS_ML_SPREAD_TRIANGLE_RV")
                    self._post_maker_shadow_quote(
                        "T6D_US_SPORTS_ML_SPREAD_TRIANGLE_RV",
                        f"6D_MK_{c_6d['market_id']}_{c_6d['side']}",
                        c_6d, tok, now_ts, max_resting=15,
                    )
                    if sf(c_6d.get("limit_px"), 0.0) >= float(books[tok].best_bid) - 1e-9:
                        self._emit_generic_barbell_live_signal(
                            "T6D_US_SPORTS_ML_SPREAD_TRIANGLE_RV", sig_prefix="BB_T6D", cand=c_6d,
                            m=rm["_m"], eid=eid, tok=tok, category="sports", now_ts=now_ts,
                            execution_mode="POST_ONLY_MAKER", game_start_ts=gs_ts,
                        )
            else:
                self._bump_track_diag("T6D", "no_triangle_edge")

    def _eval_t6e_partition_splines(
        self,
        *,
        candidate_events: Sequence[Mapping[str, Any]],
        books: Mapping[str, L2BookSnapshot],
        now_ts: float,
    ) -> None:
        if not candidate_events or self._is_track_paused("T6E_PARTITION_CDF_PROBIT_SPLINE_RV"):
            return
        seen_eids: Set[str] = set()
        for ev in candidate_events:
            eid = str(ev.get("id") or "")
            if not eid or eid in seen_eids:
                continue
            seen_eids.add(eid)
            if not bool(ev.get("negRisk")) or bool(ev.get("negRiskAugmented")):
                continue
            mkts = [m for m in (ev.get("markets") or []) if isinstance(m, Mapping)]
            if not (5 <= len(mkts) <= 35):
                continue
            etitle = str(ev.get("title") or "")
            tl = etitle.lower()
            if "kmia" in tl or "miami" in tl:
                continue

            end_ts = parse_iso_ts(ev.get("endDate")) or parse_iso_ts(mkts[0].get("endDate"))
            tte_h = (end_ts - now_ts) / 3600.0 if end_ts > 0.0 else 0.0
            is_wx = ("temperature" in tl or "highest temp" in tl)
            dom = ""
            st_key = ""
            brackets: List[Dict[str, Any]] = []
            tok_map: Dict[str, Tuple[Mapping[str, Any], str, str]] = {}

            if is_wx:
                dom = "WEATHER"
                for code, (_lat, _lon, aliases) in GLOBAL_WEATHER_STATIONS.items():
                    if any(al in tl for al in aliases):
                        st_key = code
                        break
                if not st_key or st_key == "KMIA":
                    continue
                # Compute exact hours until local station midnight so we NEVER trade into afternoon peak truncation!
                d_ymd = extract_question_date_ymd(etitle, str(ev.get("endDate") or ""), ref_ts=now_ts)
                if d_ymd and st_key in self._station_tz_offsets:
                    try:
                        tz_off = int(self._station_tz_offsets[st_key])
                        eod_utc_ts = datetime.fromisoformat(f"{d_ymd}T23:59:59+00:00").timestamp() - tz_off
                        tte_h = min(tte_h, (eod_utc_ts - now_ts) / 3600.0) if tte_h > 0.0 else ((eod_utc_ts - now_ts) / 3600.0)
                    except Exception:
                        pass
                if not (12.0 <= tte_h <= 72.0):
                    continue
                ok_all = True
                for m in mkts:
                    mid = str(m.get("id") or "")
                    q = str(m.get("question") or "")
                    pb = parse_temp_bucket_with_tails_c(q)
                    yt, nt = extract_yes_no_tokens(m)
                    if pb is None or not mid or not yt or not nt or yt not in books or nt not in books:
                        ok_all = False
                        break
                    lo_c, hi_c, is_lt, is_ut = pb
                    brackets.append({
                        "market_id": mid,
                        "question": q,
                        "lo": lo_c,
                        "hi": hi_c,
                        "is_lower_tail": is_lt,
                        "is_upper_tail": is_ut,
                        "yes_book": books[yt],
                        "no_book": books[nt],
                        "volume_usd": sf(m.get("volumeNum", m.get("volume")), 0.0),
                        "fees_enabled": m.get("feesEnabled"),
                        "fee_type": m.get("feeType"),
                        "uma_status": str(m.get("umaResolutionStatus") or ""),
                    })
                    tok_map[mid] = (m, yt, nt)
                if not ok_all:
                    continue
            elif any(w in tl for w in ("how many", "tweets", "posts", "earthquakes")):
                dom = "COUNT"
                st_key = "QUAKE" if "earthquake" in tl else ("TWEETS" if "tweet" in tl else "COUNT")
                if not (6.0 <= tte_h <= 360.0):
                    continue
                ok_all = True
                for m in mkts:
                    mid = str(m.get("id") or "")
                    q = str(m.get("question") or "")
                    yt, nt = extract_yes_no_tokens(m)
                    if not mid or not yt or not nt or yt not in books or nt not in books:
                        ok_all = False
                        break
                    if "earthquake" in tl:
                        pq = parse_earthquake_question(f"{etitle} {q}")
                        b_rng = (pq[1], pq[2]) if pq is not None else None
                    else:
                        b_rng = parse_count_bucket_bounds(q or str(m.get("groupItemTitle") or ""))
                    if b_rng is None:
                        ok_all = False
                        break
                    lo_i, hi_i = b_rng
                    is_ut = hi_i is None
                    lo_f = 0.0 if lo_i is None else float(lo_i)
                    hi_f = 1e9 if hi_i is None else float(hi_i)
                    brackets.append({
                        "market_id": mid,
                        "question": q,
                        "lo": lo_f,
                        "hi": hi_f,
                        "is_lower_tail": bool(lo_f <= 0.0 and not is_ut),
                        "is_upper_tail": is_ut,
                        "yes_book": books[yt],
                        "no_book": books[nt],
                        "volume_usd": sf(m.get("volumeNum", m.get("volume")), 0.0),
                        "fees_enabled": m.get("feesEnabled"),
                        "fee_type": m.get("feeType"),
                        "uma_status": str(m.get("umaResolutionStatus") or ""),
                    })
                    tok_map[mid] = (m, yt, nt)
                if not ok_all:
                    continue
            else:
                continue

            fkey = f"WEATHER:{st_key}" if dom == "WEATHER" else f"SPLINE:{dom}:{eid}"
            hr = max(0.0, self.nav_usd * 0.10 - self._factor_exposure_usd(fkey))
            c_6e = evaluate_t6e_partition_cdf_probit_spline_rv(
                event_id=eid, partition_domain=dom, station_or_series=st_key,
                tte_hours=tte_h, neg_risk=True, neg_risk_augmented=False,
                brackets=brackets, nav_usd=self.nav_usd, factor_headroom_usd=hr,
            )
            if c_6e and c_6e["market_id"] in tok_map:
                self._bump_track_diag("T6E", f"passed_{dom.lower()}")
                mm, yt_e, nt_e = tok_map[c_6e["market_id"]]
                tok = yt_e if c_6e["side"] == "YES" else nt_e
                p_yf = sf(c_6e.get("p_yes_fair"), -1.0)
                if 0.0 < p_yf < 1.0:
                    self._record_live_fair_prob(c_6e["market_id"], p_yf, now_ts, "T6E_PARTITION_CDF_PROBIT_SPLINE_RV")
                self._post_maker_shadow_quote(
                    "T6E_PARTITION_CDF_PROBIT_SPLINE_RV",
                    f"6E_MK_{c_6e['market_id']}_{c_6e['side']}",
                    c_6e, tok, now_ts, max_resting=15,
                )
                if sf(c_6e.get("limit_px"), 0.0) >= float(books[tok].best_bid) - 1e-9:
                    self._emit_generic_barbell_live_signal(
                        "T6E_PARTITION_CDF_PROBIT_SPLINE_RV", sig_prefix="BB_T6E", cand=c_6e,
                        m=mm, eid=eid, tok=tok,
                        category="weather" if dom == "WEATHER" else "culture",
                        now_ts=now_ts, execution_mode="POST_ONLY_MAKER",
                    )
            else:
                self._bump_track_diag("T6E", "no_spline_kink")

    def _route_t7_candidate(
        self,
        *,
        track_id: str,
        short_code: str,
        sig_prefix: str,
        cand: Mapping[str, Any],
        m: Mapping[str, Any],
        eid: str,
        yt: str,
        nt: str,
        books: Mapping[str, L2BookSnapshot],
        category: str,
        now_ts: float,
        game_start_ts: float = 0.0,
        allow_inplay: bool = False,
        live_max_tte_days: float = 35.0,
    ) -> None:
        tok = yt if cand["side"] == "YES" else nt
        if tok not in books:
            return
        self._bump_track_diag(short_code, f"passed_{str(cand.get('execution_mode') or 'MAKER')[:5].lower()}")
        p_yf = sf(cand.get("p_yes_fair"), -1.0)
        if 0.0 < p_yf < 1.0:
            self._record_live_fair_prob(str(cand["market_id"]), p_yf, now_ts, track_id)
        if cand.get("execution_mode") == "TAKER":
            self._open_shadow_position(
                track_id,
                f"{short_code[1:]}_TK_{cand['market_id']}_{cand['side']}",
                dict(cand), tok, books[tok].midpoint, now_ts,
            )
        else:
            self._post_maker_shadow_quote(
                track_id,
                f"{short_code[1:]}_MK_{cand['market_id']}_{cand['side']}",
                dict(cand), tok, now_ts, max_resting=15,
            )
        tte_c = sf(cand.get("tte_days"), 1.0)
        if tte_c <= float(live_max_tte_days):
            if cand.get("execution_mode") == "TAKER" or sf(cand.get("limit_px"), 0.0) >= float(books[tok].best_bid) - 1e-9:
                self._emit_generic_barbell_live_signal(
                    track_id,
                    sig_prefix=sig_prefix,
                    cand=dict(cand),
                    m=m,
                    eid=eid,
                    tok=tok,
                    category=category,
                    now_ts=now_ts,
                    execution_mode=str(cand.get("execution_mode") or "POST_ONLY_MAKER"),
                    game_start_ts=game_start_ts,
                    allow_inplay=allow_inplay,
                )

    def _eval_t7a_esports_live_triangles(
        self,
        *,
        esports_events: Sequence[Mapping[str, Any]],
        books: Mapping[str, L2BookSnapshot],
        now_ts: float,
    ) -> None:
        if not esports_events or self._is_track_paused("T7A_ESPORTS_LIVE_MAP1_AND_SERIES_TRIANGLE_RV"):
            return
        for ev in esports_events:
            eid = str(ev.get("id") or "")
            if not eid:
                continue
            mkts = [m for m in (ev.get("markets") or []) if isinstance(m, Mapping)]
            ml_m = next((m for m in mkts if str(m.get("sportsMarketType") or "").lower() == "moneyline"), None)
            if ml_m is None:
                continue
            gs_ts = parse_game_start_ts(ml_m.get("gameStartTime") or ev.get("startTime") or ev.get("gameStartTime"))
            is_inplay = bool(ev.get("_is_inplay")) or (gs_ts > 0.0 and (gs_ts - now_ts) < 120.0)
            if not is_inplay:
                continue
            ml_outs = [str(x).strip().lower() for x in _parse_json_list_field(ml_m.get("outcomes"))]
            if len(ml_outs) != 2:
                continue
            fmt = "bo5" if (str(ev.get("_series_format") or "").lower() == "bo5" or "bo5" in str(ev.get("title") or "").lower()) else "bo3"

            map_probs: Dict[int, Tuple[float, float, float]] = {}
            for cm in mkts:
                if str(cm.get("sportsMarketType") or "").lower() != "child_moneyline":
                    continue
                cql = str(cm.get("question") or "").lower()
                cyt, _ = extract_yes_no_tokens(cm)
                if not cyt or cyt not in books:
                    continue
                cbk = books[cyt]
                if not cbk.bids or not cbk.asks:
                    continue
                couts = [str(x).strip().lower() for x in _parse_json_list_field(cm.get("outcomes"))]
                if len(couts) != 2 or set(couts) != set(ml_outs):
                    continue
                cp0 = cbk.midpoint if couts[0] == ml_outs[0] else (1.0 - cbk.midpoint)
                cvol = sf(cm.get("volumeNum", cm.get("volume")), 0.0)
                for midx in (1, 2, 3, 4):
                    if f"game {midx}" in cql or f"map {midx}" in cql:
                        map_probs[midx] = (cp0, cbk.spread, cvol)
                        break

            if 1 not in map_probs or 2 not in map_probs:
                continue

            targets: List[Dict[str, Any]] = []
            tok_lookup: Dict[str, Tuple[Mapping[str, Any], str, str]] = {}
            for m in mkts:
                mid = str(m.get("id") or "")
                smt = str(m.get("sportsMarketType") or "").lower()
                q = str(m.get("question") or "")
                ql = q.lower()
                yt, nt = extract_yes_no_tokens(m)
                outs = [str(x).strip().lower() for x in _parse_json_list_field(m.get("outcomes"))]
                if not mid or len(outs) != 2 or not yt or not nt or yt not in books or nt not in books:
                    continue
                tkind = ""
                flipped = False
                if smt == "moneyline":
                    if set(outs) != set(ml_outs):
                        continue
                    flipped = outs[0] == ml_outs[1]
                    tkind = "MATCH_WINNER"
                elif smt == "totals" and outs[0] == "over" and outs[1] == "under":
                    if fmt == "bo3" and "2.5" in ql:
                        tkind = "TOTAL_OVER_2_5"
                    elif fmt == "bo5" and "3.5" in ql:
                        tkind = "TOTAL_OVER_3_5"
                    elif fmt == "bo5" and "4.5" in ql:
                        tkind = "TOTAL_OVER_4_5"
                elif smt == "map_handicap" and set(outs) == set(ml_outs):
                    parts = re.split(r"\bvs\.?(?=\s|$)", ql, maxsplit=1)
                    if len(parts) != 2:
                        continue
                    p0_txt, p1_txt = parts[0], parts[1]
                    o0_in_p0 = bool(outs[0] and outs[0] in p0_txt)
                    o0_in_p1 = bool(outs[0] and outs[0] in p1_txt)
                    o1_in_p0 = bool(outs[1] and outs[1] in p0_txt)
                    o1_in_p1 = bool(outs[1] and outs[1] in p1_txt)
                    if (o0_in_p0 or o1_in_p1) and not (o0_in_p1 or o1_in_p0):
                        o0_half, o1_half = p0_txt, p1_txt
                    elif (o0_in_p1 or o1_in_p0) and not (o0_in_p0 or o1_in_p1):
                        o0_half, o1_half = p1_txt, p0_txt
                    else:
                        continue
                    t0_is_o0 = outs[0] == ml_outs[0]
                    if "1.5" in ql:
                        if "-1.5" in o0_half and "+1.5" in o1_half:
                            tkind = "HANDICAP_TEAM0_MINUS_1_5" if t0_is_o0 else ""
                        elif "+1.5" in o0_half and "-1.5" in o1_half:
                            tkind = "HANDICAP_TEAM1_MINUS_1_5" if t0_is_o0 else ""
                    elif fmt == "bo5" and "2.5" in ql:
                        if "-2.5" in o0_half and "+2.5" in o1_half and t0_is_o0:
                            tkind = "HANDICAP_TEAM0_MINUS_2_5"
                        elif "+2.5" in o0_half and "-2.5" in o1_half and t0_is_o0:
                            tkind = "HANDICAP_TEAM1_MINUS_2_5"
                if not tkind:
                    continue
                targets.append({
                    "market_id": mid,
                    "question": q,
                    "target_kind": tkind,
                    "flipped": flipped,
                    "yes_book": books[yt],
                    "no_book": books[nt],
                    "volume_usd": sf(m.get("volumeNum", m.get("volume")), 0.0),
                    "fees_enabled": m.get("feesEnabled"),
                    "fee_type": m.get("feeType"),
                    "uma_status": str(m.get("umaResolutionStatus") or ""),
                })
                tok_lookup[mid] = (m, yt, nt)

            if not targets:
                continue
            bands_7a = _compute_t7a_esports_live_bands(series_format=fmt, map_probs_team0=map_probs)
            if bands_7a:
                for _tgt in targets:
                    if str(_tgt.get("uma_status") or "").strip().lower() == "disputed":
                        continue
                    _tk = str(_tgt.get("target_kind") or "").strip().upper()
                    if _tk not in bands_7a:
                        continue
                    _lo0, _hi0, _ = bands_7a[_tk]
                    if bool(_tgt.get("flipped", False)) and _tk == "MATCH_WINNER":
                        _plo, _phi = 1.0 - _hi0, 1.0 - _lo0
                    else:
                        _plo, _phi = _lo0, _hi0
                    self._record_live_fair_prob(
                        str(_tgt.get("market_id") or ""),
                        0.5 * (_plo + _phi),
                        now_ts,
                        "T7A_ESPORTS_LIVE_MAP1_AND_SERIES_TRIANGLE_RV",
                    )
            if ev.get("_pinned_fair_prob_only"):
                continue
            fkey = f"ESPORT:LIVE:{eid}"
            hr = max(0.0, self.nav_usd * 0.10 - self._factor_exposure_usd(fkey))
            c_7a = evaluate_t7a_esports_live_map1_and_series_triangle_rv(
                event_id=eid, series_format=fmt, match_title=str(ev.get("title") or ""),
                map_probs_team0=map_probs, targets=targets,
                nav_usd=self.nav_usd, factor_headroom_usd=hr,
            )
            if c_7a and c_7a["market_id"] in tok_lookup:
                mm, yt_a, nt_a = tok_lookup[c_7a["market_id"]]
                self._route_t7_candidate(
                    track_id="T7A_ESPORTS_LIVE_MAP1_AND_SERIES_TRIANGLE_RV",
                    short_code="T7A", sig_prefix="BB_T7A", cand=c_7a,
                    m=mm, eid=eid, yt=yt_a, nt=nt_a, books=books,
                    category="sports", now_ts=now_ts, allow_inplay=True, live_max_tte_days=2.0,
                )
            else:
                self._bump_track_diag("T7A", "no_live_triangle_edge")

    def _eval_t7b_halftime_and_team_totals(
        self,
        *,
        alt_trees: Sequence[Mapping[str, Any]],
        soccer_paired_events: Sequence[Mapping[str, Any]],
        books: Mapping[str, L2BookSnapshot],
        now_ts: float,
    ) -> None:
        if self._is_track_paused("T7B_SPORTS_HALFTIME_AND_TEAM_TOTAL_TREE_RV"):
            return

        # 1. US Sports (`NBA`, `NCAAB`, `NFL`, `CFB`) 1st-Half & Team-Total Trees
        _1h_sp_re = re.compile(r"spread\s*:\s*(.+?)\s*\(([+-]?\d+(?:\.\d+)?)\)", re.IGNORECASE)
        for ev in alt_trees:
            eid = str(ev.get("id") or "")
            lg = str(ev.get("league") or "").strip().upper()
            sub_raw = list(ev.get("t7b_submarkets") or [])
            if not eid or lg not in ("NBA", "NCAAB", "NFL", "CFB") or not sub_raw:
                continue
            fg_mkts = [m for m in (ev.get("markets") or []) if isinstance(m, Mapping)]
            ml_m = next((m for m in fg_mkts if str(m.get("sportsMarketType") or "").lower() == "moneyline"), None)
            if ml_m is None:
                continue
            gs_ts = parse_game_start_ts(ml_m.get("gameStartTime") or ev.get("endDate"))
            if gs_ts > 0.0 and (gs_ts - now_ts) < 180.0:
                continue
            ml_outs = [str(x).strip() for x in _parse_json_list_field(ml_m.get("outcomes"))]
            ml_yt, ml_nt = extract_yes_no_tokens(ml_m)
            if len(ml_outs) != 2 or not ml_yt or not ml_nt or ml_yt not in books or ml_nt not in books:
                continue
            ml_yb, ml_nb = books[ml_yt], books[ml_nt]
            if not ml_yb.bids or not ml_yb.asks or not ml_nb.bids or not ml_nb.asks:
                continue

            # Best liquid Full-Game O/U Total anchor
            fg_ou_line: Optional[float] = None
            fg_p_over: Optional[float] = None
            best_ou_dist = 99.0
            for tm in fg_mkts:
                if str(tm.get("sportsMarketType") or "").lower() != "totals":
                    continue
                t_outs = [str(x).strip().lower() for x in _parse_json_list_field(tm.get("outcomes"))]
                tyt, tnt = extract_yes_no_tokens(tm)
                mt = _T2B_TOTAL_Q_RE.search(str(tm.get("question") or ""))
                if len(t_outs) != 2 or t_outs[0] != "over" or not mt or not tyt or tyt not in books:
                    continue
                tbk = books[tyt]
                if not tbk.bids or not tbk.asks or tbk.spread > 0.05:
                    continue
                d_50 = abs(tbk.midpoint - 0.50) + tbk.spread * 2.0
                if d_50 < best_ou_dist:
                    best_ou_dist = d_50
                    fg_ou_line = sf(mt.group(1), 0.0)
                    fg_p_over = tbk.midpoint

            subs_parsed: List[Dict[str, Any]] = []
            tok_map_u: Dict[str, Tuple[Mapping[str, Any], str, str]] = {}
            for sm in sub_raw:
                mid_s = str(sm.get("id") or "")
                smt = str(sm.get("sportsMarketType") or "").strip().lower()
                q_s = str(sm.get("question") or "").strip()
                outs = [str(x).strip() for x in _parse_json_list_field(sm.get("outcomes"))]
                yt_s, nt_s = extract_yes_no_tokens(sm)
                if len(outs) != 2 or not mid_s or not yt_s or not nt_s or yt_s not in books or nt_s not in books:
                    continue
                kind_u = ""
                ln_u = 0.0
                t_idx = 0
                if smt == "first_half_totals" and outs[0].lower() == "over":
                    mt = _T2B_TOTAL_Q_RE.search(q_s)
                    if mt:
                        ln_u = sf(mt.group(1), 0.0)
                        kind_u = "FIRST_HALF_TOTAL"
                elif smt == "first_half_spreads":
                    msp = _1h_sp_re.search(q_s)
                    if msp and team_label_matches(msp.group(1).strip(), [outs[0]], allow_word_contains=True):
                        ln_u = sf(msp.group(2), 0.0)
                        m0 = team_label_matches(outs[0], [ml_outs[0]], allow_word_contains=True)
                        m1 = team_label_matches(outs[0], [ml_outs[1]], allow_word_contains=True)
                        if m0 != m1:
                            kind_u = "FIRST_HALF_SPREAD"
                            t_idx = 0 if m0 else 1
                elif smt == "first_half_moneyline":
                    m0 = team_label_matches(outs[0], [ml_outs[0]], allow_word_contains=True)
                    m1 = team_label_matches(outs[0], [ml_outs[1]], allow_word_contains=True)
                    if m0 != m1:
                        kind_u = "FIRST_HALF_MONEYLINE"
                        t_idx = 0 if m0 else 1
                elif smt in ("team_totals", "first_half_team_totals") and outs[0].lower() == "over":
                    mt = _T2B_TOTAL_Q_RE.search(q_s)
                    if mt:
                        ln_u = sf(mt.group(1), 0.0)
                        q_head = q_s.split("Team Total")[0] if "Team Total" in q_s else q_s.split(":")[0]
                        m0 = team_label_matches(q_head, [ml_outs[0]], allow_word_contains=True)
                        m1 = team_label_matches(q_head, [ml_outs[1]], allow_word_contains=True)
                        if m0 != m1:
                            kind_u = "FIRST_HALF_TEAM_TOTAL" if smt == "first_half_team_totals" else "TEAM_TOTAL"
                            t_idx = 0 if m0 else 1
                if not kind_u:
                    continue
                subs_parsed.append({
                    "market_id": mid_s,
                    "event_id": str(sm.get("_event_id") or eid),
                    "question": q_s,
                    "kind": kind_u,
                    "line": ln_u,
                    "team_idx": t_idx,
                    "yes_book": books[yt_s],
                    "no_book": books[nt_s],
                    "uma_status": str(sm.get("umaResolutionStatus") or ""),
                })
                tok_map_u[mid_s] = (sm, yt_s, nt_s)

            if not subs_parsed:
                continue
            fkey = f"SPORT:{lg}:{eid}"
            hr = max(0.0, self.nav_usd * 0.10 - self._factor_exposure_usd(fkey))
            c_7b = evaluate_t7b_sports_halftime_and_team_total_tree_rv(
                event_id=eid, league=lg, match_title=str(ev.get("title") or ""),
                submarkets=subs_parsed,
                ml_team0_prob=ml_yb.midpoint, ml_team1_prob=ml_nb.midpoint,
                ml_spread_raw=max(ml_yb.spread, ml_nb.spread),
                ml_volume_usd=sf(ml_m.get("volumeNum", ml_m.get("volume")), 0.0),
                fg_total_line=fg_ou_line, fg_p_over=fg_p_over,
                game_start_ts=gs_ts, now_ts=now_ts,
                nav_usd=self.nav_usd, factor_headroom_usd=hr,
            )
            if c_7b and c_7b["market_id"] in tok_map_u:
                mm, yt_b, nt_b = tok_map_u[c_7b["market_id"]]
                self._route_t7_candidate(
                    track_id="T7B_SPORTS_HALFTIME_AND_TEAM_TOTAL_TREE_RV",
                    short_code="T7B", sig_prefix="BB_T7B", cand=c_7b,
                    m=mm, eid=str(c_7b.get("event_id") or eid), yt=yt_b, nt=nt_b, books=books,
                    category="sports", now_ts=now_ts, game_start_ts=gs_ts, live_max_tte_days=5.0,
                )
            else:
                self._bump_track_diag("T7B", "us_no_edge")

        # 2. Soccer 1st-Half & Exact Score Dixon-Coles Trees
        _ex_sc_re = re.compile(r"exact\s+score\s*:\s*.+?\s+(\d+)\s*-\s*(\d+)\s+", re.IGNORECASE)
        for pair in soccer_paired_events:
            eid = str(pair.get("id") or "")
            h_team = str(pair.get("home_team") or "").strip()
            a_team = str(pair.get("away_team") or "").strip()
            gs_ts = sf(pair.get("game_start_ts"), 0.0)
            sub_raw_s = list(pair.get("t7b_submarkets") or [])
            if not eid or not h_team or not a_team or not sub_raw_s:
                continue
            if gs_ts > 0.0 and (gs_ts - now_ts) < 180.0:
                continue
            ml_h_bk: Optional[L2BookSnapshot] = None
            ml_d_bk: Optional[L2BookSnapshot] = None
            ml_a_bk: Optional[L2BookSnapshot] = None
            for mm in (pair.get("ml_markets") or []):
                yt_m, _ = extract_yes_no_tokens(mm)
                if not yt_m or yt_m not in books:
                    continue
                q_ml = str(mm.get("question") or "")
                git_ml = str(mm.get("groupItemTitle") or "").strip()
                if "draw" in q_ml.lower() or git_ml.lower() == "draw":
                    ml_d_bk = books[yt_m]
                else:
                    m_win = re.search(r"will\s+(.+?)\s+win\b", q_ml, flags=re.IGNORECASE)
                    cand_lbl = git_ml or (m_win.group(1).strip() if m_win else q_ml)
                    is_h = team_label_matches(cand_lbl, [h_team], allow_word_contains=True)
                    is_a = team_label_matches(cand_lbl, [a_team], allow_word_contains=True)
                    if is_h and not is_a:
                        ml_h_bk = books[yt_m]
                    elif is_a and not is_h:
                        ml_a_bk = books[yt_m]
            if ml_h_bk is None or ml_d_bk is None or ml_a_bk is None:
                continue
            if max(ml_h_bk.spread, ml_d_bk.spread, ml_a_bk.spread) > 0.05:
                continue

            ou_ln_s: Optional[float] = None
            ou_p_s: Optional[float] = None
            for fg_sm in (pair.get("submarkets") or []):
                if str(fg_sm.get("sportsMarketType") or "").lower() == "totals" and "2.5" in str(fg_sm.get("question") or ""):
                    fyt, _ = extract_yes_no_tokens(fg_sm)
                    if fyt and fyt in books and books[fyt].bids and books[fyt].asks and books[fyt].spread <= 0.045:
                        ou_ln_s = 2.5
                        ou_p_s = books[fyt].midpoint
                        break

            soc_subs: List[Dict[str, Any]] = []
            tok_map_s: Dict[str, Tuple[Mapping[str, Any], str, str]] = {}
            for sm in sub_raw_s:
                mid_s = str(sm.get("id") or "")
                smt = str(sm.get("sportsMarketType") or "").strip().lower()
                q_s = str(sm.get("question") or "").strip()
                outs = [str(x).strip() for x in _parse_json_list_field(sm.get("outcomes"))]
                yt_s, nt_s = extract_yes_no_tokens(sm)
                if len(outs) != 2 or not mid_s or not yt_s or not nt_s or yt_s not in books or nt_s not in books:
                    continue
                row_s: Dict[str, Any] = {
                    "market_id": mid_s,
                    "event_id": str(sm.get("_event_id") or eid),
                    "question": q_s,
                    "yes_book": books[yt_s],
                    "no_book": books[nt_s],
                    "uma_status": str(sm.get("umaResolutionStatus") or ""),
                }
                if smt == "soccer_exact_score" and outs[0].lower() == "yes":
                    mex = _ex_sc_re.search(q_s)
                    if not mex:
                        continue
                    row_s["kind"] = "EXACT_SCORE"
                    row_s["score_home"] = int(mex.group(1))
                    row_s["score_away"] = int(mex.group(2))
                elif smt == "first_half_totals" and outs[0].lower() == "over":
                    mt = _T2B_TOTAL_Q_RE.search(q_s)
                    if not mt:
                        continue
                    row_s["kind"] = "FIRST_HALF_TOTAL"
                    row_s["line"] = sf(mt.group(1), 0.0)
                elif smt == "both_teams_to_score_first_half" and outs[0].lower() == "yes":
                    row_s["kind"] = "FIRST_HALF_BTTS"
                elif smt == "soccer_first_half_team_totals" and outs[0].lower() == "over":
                    mt = _T2B_TOTAL_Q_RE.search(q_s)
                    if not mt:
                        continue
                    row_s["kind"] = "FIRST_HALF_TEAM_TOTAL"
                    row_s["line"] = sf(mt.group(1), 0.0)
                    ih = team_label_matches(q_s.split("1st Half")[0], [h_team], allow_word_contains=True)
                    ia = team_label_matches(q_s.split("1st Half")[0], [a_team], allow_word_contains=True)
                    if ih == ia:
                        continue
                    row_s["is_home_team"] = ih
                elif smt == "soccer_halftime_result" and outs[0].lower() == "yes":
                    if "draw" in q_s.lower():
                        row_s["ht_result"] = "DRAW"
                    else:
                        ih = team_label_matches(q_s.split("leading")[0], [h_team], allow_word_contains=True)
                        ia = team_label_matches(q_s.split("leading")[0], [a_team], allow_word_contains=True)
                        if ih == ia:
                            continue
                        row_s["ht_result"] = "HOME" if ih else "AWAY"
                    row_s["kind"] = "HALFTIME_RESULT"
                else:
                    continue
                soc_subs.append(row_s)
                tok_map_s[mid_s] = (sm, yt_s, nt_s)

            if not soc_subs:
                continue
            fkey = f"SOCCER_DC:{eid}"
            hr = max(0.0, self.nav_usd * 0.10 - self._factor_exposure_usd(fkey))
            c_7bs = evaluate_t7b_sports_halftime_and_team_total_tree_rv(
                event_id=eid, league="SOCCER", match_title=str(pair.get("title") or ""),
                submarkets=soc_subs,
                soccer_p_home=ml_h_bk.midpoint, soccer_p_draw=ml_d_bk.midpoint, soccer_p_away=ml_a_bk.midpoint,
                soccer_ou_line=ou_ln_s, soccer_p_over=ou_p_s,
                game_start_ts=gs_ts, now_ts=now_ts,
                nav_usd=self.nav_usd, factor_headroom_usd=hr,
            )
            if c_7bs and c_7bs["market_id"] in tok_map_s:
                mm, yt_b, nt_b = tok_map_s[c_7bs["market_id"]]
                self._route_t7_candidate(
                    track_id="T7B_SPORTS_HALFTIME_AND_TEAM_TOTAL_TREE_RV",
                    short_code="T7B", sig_prefix="BB_T7B", cand=c_7bs,
                    m=mm, eid=str(c_7bs.get("event_id") or eid), yt=yt_b, nt=nt_b, books=books,
                    category="sports", now_ts=now_ts, game_start_ts=gs_ts, live_max_tte_days=5.0,
                )
            else:
                self._bump_track_diag("T7B", "soccer_no_edge")

    def _eval_t7c_kalshi_extended_oracle(
        self,
        *,
        kalshi_t7c_snap: Mapping[str, Sequence[Mapping[str, Any]]],
        prop_markets: Sequence[Mapping[str, Any]],
        alt_trees: Sequence[Mapping[str, Any]],
        soccer_paired_events: Sequence[Mapping[str, Any]],
        books: Mapping[str, L2BookSnapshot],
        now_ts: float,
        espn_games: Sequence[Mapping[str, Any]] = (),
    ) -> None:
        if not kalshi_t7c_snap or self._is_track_paused("T7C_KALSHI_EXTENDED_PROPS_1H_AND_EU_SOCCER_ORACLE"):
            return

        # 1. NBA Extended Player Props (`REB`, `AST`, `3PT`)
        k_props = list(kalshi_t7c_snap.get("nba_ext_props") or [])
        _t7c_props_matched = 0
        if k_props and prop_markets:
            kp_idx: Dict[Tuple[str, str, float], Mapping[str, Any]] = {}
            for kp in k_props:
                key_p = (str(kp.get("player_norm") or ""), str(kp.get("stat_type") or "").upper(), round(sf(kp.get("ou_line")), 2))
                prev = kp_idx.get(key_p)
                if prev is None or (sf(kp["yes_ask"]) - sf(kp["yes_bid"])) < (sf(prev["yes_ask"]) - sf(prev["yes_bid"])):
                    kp_idx[key_p] = kp
            for m in prop_markets:
                mid = str(m.get("id") or "")
                yt, nt = extract_yes_no_tokens(m)
                if not mid or not yt or not nt or yt not in books or nt not in books:
                    continue
                outs = [str(x).strip().lower() for x in _parse_json_list_field(m.get("outcomes"))]
                if len(outs) != 2 or outs[0] not in ("yes", "over"):
                    continue
                pp = parse_pm_player_prop_question(str(m.get("question") or ""), str(m.get("sportsMarketType") or ""))
                if pp is None or pp[1] not in ("REB", "AST", "3PT"):
                    continue
                kp_m = kp_idx.get((pp[0], pp[1], round(pp[2], 2)))
                if kp_m is None:
                    continue
                gs_ts = parse_game_start_ts(m.get("gameStartTime"))
                if gs_ts <= 0.0 or not _kalshi_game_date_matches_ts(kp_m, gs_ts):
                    continue
                _t7c_props_matched += 1
                _kb_7cp, _ka_7cp = sf(kp_m.get("yes_bid"), -1.0), sf(kp_m.get("yes_ask"), -1.0)
                if (
                    str(m.get("umaResolutionStatus") or "").strip().lower() != "disputed"
                    and (gs_ts - now_ts) >= 180.0
                    and 0.04 <= _kb_7cp < _ka_7cp <= 0.96
                    and (_ka_7cp - _kb_7cp) <= 0.045
                ):
                    self._record_live_fair_prob(
                        mid, 0.5 * (_kb_7cp + _ka_7cp), now_ts, "T7C_KALSHI_EXTENDED_PROPS_1H_AND_EU_SOCCER_ORACLE"
                    )
                eid = str(m.get("_event_id") or mid)
                fkey = f"SPORT:NBA:{eid}"
                hr = max(0.0, self.nav_usd * 0.10 - self._factor_exposure_usd(fkey))
                c_7c = evaluate_t7c_kalshi_extended_oracle_rv(
                    sub_domain="NBA_EXT_PROP", league="NBA", date_tag=str(kp_m.get("game_date_ymd") or ""),
                    event_id=eid, market_id=mid, question=str(m.get("question") or ""),
                    kalshi_ticker=str(kp_m.get("ticker") or ""),
                    kalshi_yes_bid=sf(kp_m.get("yes_bid")), kalshi_yes_ask=sf(kp_m.get("yes_ask")),
                    yes_book=books[yt], no_book=books[nt],
                    volume_usd=sf(m.get("volumeNum", m.get("volume")), 0.0),
                    fees_enabled=m.get("feesEnabled"), fee_type=m.get("feeType"),
                    game_start_ts=gs_ts, now_ts=now_ts,
                    uma_status=str(m.get("umaResolutionStatus") or ""),
                    nav_usd=self.nav_usd, factor_headroom_usd=hr,
                )
                if c_7c:
                    self._route_t7_candidate(
                        track_id="T7C_KALSHI_EXTENDED_PROPS_1H_AND_EU_SOCCER_ORACLE",
                        short_code="T7C", sig_prefix="BB_T7C", cand=c_7c,
                        m=m, eid=eid, yt=yt, nt=nt, books=books,
                        category="sports", now_ts=now_ts, game_start_ts=gs_ts, live_max_tte_days=5.0,
                    )
                else:
                    self._bump_track_diag("T7C", "props_no_edge")
        if k_props and _t7c_props_matched == 0:
            self._bump_track_diag("T7C", "props_unmatched")

        # 2. US Sports (`NBA`/`NFL`) 1st-Half Spreads & Totals
        k_1h = list(kalshi_t7c_snap.get("us_1h_lines") or [])
        _t7c_1h_matched = 0
        _1h_sp_re = re.compile(r"spread\s*:\s*(.+?)\s*\(([+-]?\d+(?:\.\d+)?)\)", re.IGNORECASE)
        if k_1h and alt_trees:
            for ev in alt_trees:
                eid = str(ev.get("id") or "")
                lg = str(ev.get("league") or "").strip().upper()
                if lg not in ("NBA", "NFL"):
                    continue
                sides = split_matchup_title(str(ev.get("title") or ""))
                if sides is None:
                    continue
                for sm in (ev.get("t7b_submarkets") or []):
                    mid = str(sm.get("id") or "")
                    smt = str(sm.get("sportsMarketType") or "").lower()
                    q_s = str(sm.get("question") or "")
                    yt, nt = extract_yes_no_tokens(sm)
                    outs = [str(x).strip() for x in _parse_json_list_field(sm.get("outcomes"))]
                    gs_ts = parse_game_start_ts(sm.get("gameStartTime"))
                    if len(outs) != 2 or not mid or not yt or not nt or yt not in books or nt not in books or gs_ts <= 0.0:
                        continue
                    for kr in k_1h:
                        if str(kr.get("league") or "").upper() != lg or not _kalshi_game_date_matches_ts(kr, gs_ts):
                            continue
                        kt0, kt1 = str(kr.get("team0") or ""), str(kr.get("team1") or "")
                        kt0_aliases = _expand_kalshi_us_team_aliases(kt0, league=lg, espn_games=espn_games)
                        kt1_aliases = _expand_kalshi_us_team_aliases(kt1, league=lg, espn_games=espn_games)
                        g_match = (
                            (team_label_matches(sides[0], kt0_aliases, allow_word_contains=True) and team_label_matches(sides[1], kt1_aliases, allow_word_contains=True))
                            or (team_label_matches(sides[0], kt1_aliases, allow_word_contains=True) and team_label_matches(sides[1], kt0_aliases, allow_word_contains=True))
                        )
                        if not g_match:
                            continue
                        kb_eff = -1.0
                        ka_eff = -1.0
                        if smt == "first_half_totals" and kr.get("kind") == "FIRST_HALF_TOTAL" and outs[0].lower() == "over":
                            mt = _T2B_TOTAL_Q_RE.search(q_s)
                            if mt and abs(sf(mt.group(1)) - sf(kr.get("ou_line"))) <= 0.02:
                                kb_eff, ka_eff = sf(kr["yes_bid"]), sf(kr["yes_ask"])
                        elif smt == "first_half_spreads" and kr.get("kind") == "FIRST_HALF_SPREAD":
                            msp = _1h_sp_re.search(q_s)
                            if msp and team_label_matches(msp.group(1).strip(), [outs[0]], allow_word_contains=True):
                                pm_ln = sf(msp.group(2))
                                fav_k = str(kr.get("fav_team") or "")
                                fav_aliases = _expand_kalshi_us_team_aliases(fav_k, league=lg, espn_games=espn_games)
                                k_ln = sf(kr.get("pm_line"))
                                if abs(pm_ln - k_ln) <= 0.02 and team_label_matches(outs[0], fav_aliases, allow_word_contains=True):
                                    kb_eff, ka_eff = sf(kr["yes_bid"]), sf(kr["yes_ask"])
                        if kb_eff < 0.0:
                            continue
                        _t7c_1h_matched += 1
                        if (
                            str(sm.get("umaResolutionStatus") or "").strip().lower() != "disputed"
                            and (gs_ts - now_ts) >= 180.0
                            and 0.04 <= kb_eff < ka_eff <= 0.96
                            and (ka_eff - kb_eff) <= 0.045
                        ):
                            self._record_live_fair_prob(
                                mid, 0.5 * (kb_eff + ka_eff), now_ts, "T7C_KALSHI_EXTENDED_PROPS_1H_AND_EU_SOCCER_ORACLE"
                            )
                        fkey = f"SPORT:{lg}:{eid}"
                        hr = max(0.0, self.nav_usd * 0.10 - self._factor_exposure_usd(fkey))
                        c_7c1 = evaluate_t7c_kalshi_extended_oracle_rv(
                            sub_domain="US_1H_SPREAD_TOTAL", league=lg, date_tag=str(kr.get("game_date_ymd") or ""),
                            event_id=eid, market_id=mid, question=q_s,
                            kalshi_ticker=str(kr.get("ticker") or ""),
                            kalshi_yes_bid=kb_eff, kalshi_yes_ask=ka_eff,
                            yes_book=books[yt], no_book=books[nt],
                            volume_usd=sf(sm.get("volumeNum", sm.get("volume")), 0.0),
                            fees_enabled=sm.get("feesEnabled"), fee_type=sm.get("feeType"),
                            game_start_ts=gs_ts, now_ts=now_ts,
                            uma_status=str(sm.get("umaResolutionStatus") or ""),
                            nav_usd=self.nav_usd, factor_headroom_usd=hr,
                        )
                        if c_7c1:
                            self._route_t7_candidate(
                                track_id="T7C_KALSHI_EXTENDED_PROPS_1H_AND_EU_SOCCER_ORACLE",
                                short_code="T7C", sig_prefix="BB_T7C", cand=c_7c1,
                                m=sm, eid=eid, yt=yt, nt=nt, books=books,
                                category="sports", now_ts=now_ts, game_start_ts=gs_ts, live_max_tte_days=5.0,
                            )
                        else:
                            self._bump_track_diag("T7C", "us_1h_no_edge")
                        break
        if k_1h and _t7c_1h_matched == 0:
            self._bump_track_diag("T7C", "us_1h_unmatched")

        # 3. European Club Soccer (`La Liga`, `Serie A`, `Bundesliga`, `UCL`) 2-Way Spreads & Totals
        k_eu = list(kalshi_t7c_snap.get("eu_soccer") or [])
        _t7c_eu_matched = 0
        if k_eu and soccer_paired_events:
            for pair in soccer_paired_events:
                eid = str(pair.get("id") or "")
                h_team = str(pair.get("home_team") or "").strip()
                a_team = str(pair.get("away_team") or "").strip()
                gs_ts = sf(pair.get("game_start_ts"), 0.0)
                if not eid or not h_team or not a_team or gs_ts <= 0.0:
                    continue
                day_utc = datetime.fromtimestamp(gs_ts, tz=timezone.utc).strftime("%Y-%m-%d")
                for sm in (pair.get("submarkets") or []):
                    mid = str(sm.get("id") or "")
                    smt = str(sm.get("sportsMarketType") or "").lower()
                    q_s = str(sm.get("question") or "")
                    yt, nt = extract_yes_no_tokens(sm)
                    outs = [str(x).strip() for x in _parse_json_list_field(sm.get("outcomes"))]
                    if len(outs) != 2 or not mid or not yt or not nt or yt not in books or nt not in books:
                        continue
                    for kr in k_eu:
                        # PCL-079: Use timezone-aware `_kalshi_game_date_matches_ts` (parity with NBA props & US 1H)
                        # so late evening EU/UTC rollovers never drop valid Kalshi pairs.
                        if not _kalshi_game_date_matches_ts(kr, gs_ts):
                            continue
                        kt0, kt1 = str(kr.get("team0") or ""), str(kr.get("team1") or "")
                        if kt0 and kt1:
                            gm = (
                                (team_label_matches(h_team, [kt0], allow_word_contains=True) and team_label_matches(a_team, [kt1], allow_word_contains=True))
                                or (team_label_matches(h_team, [kt1], allow_word_contains=True) and team_label_matches(a_team, [kt0], allow_word_contains=True))
                            )
                            if not gm:
                                continue
                        elif kr.get("kind") == "TOTAL":
                            # PCL-079: Fail closed on team-less Kalshi TOTAL rows to prevent cross-game mismatch.
                            continue
                        kb_s, ka_s = -1.0, -1.0
                        if smt == "totals" and kr.get("kind") == "TOTAL" and outs[0].lower() == "over":
                            mt = _T2B_TOTAL_Q_RE.search(q_s)
                            if mt and abs(sf(mt.group(1)) - sf(kr.get("ou_line"))) <= 0.02:
                                kb_s, ka_s = sf(kr["yes_bid"]), sf(kr["yes_ask"])
                        elif smt == "spreads" and kr.get("kind") == "SPREAD":
                            mo = _T2B_SPREAD_Q_RE.search(q_s)
                            fav_k = str(kr.get("fav_team") or "")
                            if (
                                mo
                                and abs(sf(mo.group(2)) - sf(kr.get("pm_line"))) <= 0.02
                                and team_label_matches(mo.group(1).strip(), [outs[0]], allow_word_contains=True)
                                and team_label_matches(outs[0], [fav_k], allow_word_contains=True)
                                and (team_label_matches(fav_k, [h_team], allow_word_contains=True) or team_label_matches(fav_k, [a_team], allow_word_contains=True))
                            ):
                                kb_s, ka_s = sf(kr["yes_bid"]), sf(kr["yes_ask"])
                        if kb_s < 0.0:
                            continue
                        _t7c_eu_matched += 1
                        if (
                            str(sm.get("umaResolutionStatus") or "").strip().lower() != "disputed"
                            and (gs_ts - now_ts) >= 180.0
                            and 0.04 <= kb_s < ka_s <= 0.96
                            and (ka_s - kb_s) <= 0.045
                        ):
                            self._record_live_fair_prob(
                                mid, 0.5 * (kb_s + ka_s), now_ts, "T7C_KALSHI_EXTENDED_PROPS_1H_AND_EU_SOCCER_ORACLE"
                            )
                        lg_eu = str(kr.get("league") or "SOCCER").upper()
                        fkey = f"SPORT:{lg_eu}:{eid}"
                        hr = max(0.0, self.nav_usd * 0.10 - self._factor_exposure_usd(fkey))
                        c_7ce = evaluate_t7c_kalshi_extended_oracle_rv(
                            sub_domain="EU_SOCCER_2WAY", league=lg_eu, date_tag=day_utc,
                            event_id=str(sm.get("_event_id") or eid), market_id=mid, question=q_s,
                            kalshi_ticker=str(kr.get("ticker") or ""),
                            kalshi_yes_bid=kb_s, kalshi_yes_ask=ka_s,
                            yes_book=books[yt], no_book=books[nt],
                            volume_usd=sf(sm.get("volumeNum", sm.get("volume")), 0.0),
                            fees_enabled=sm.get("feesEnabled"), fee_type=sm.get("feeType"),
                            game_start_ts=gs_ts, now_ts=now_ts,
                            uma_status=str(sm.get("umaResolutionStatus") or ""),
                            nav_usd=self.nav_usd, factor_headroom_usd=hr,
                        )
                        if c_7ce:
                            self._route_t7_candidate(
                                track_id="T7C_KALSHI_EXTENDED_PROPS_1H_AND_EU_SOCCER_ORACLE",
                                short_code="T7C", sig_prefix="BB_T7C", cand=c_7ce,
                                m=sm, eid=str(sm.get("_event_id") or eid), yt=yt, nt=nt, books=books,
                                category="sports", now_ts=now_ts, game_start_ts=gs_ts, live_max_tte_days=5.0,
                            )
                        else:
                            self._bump_track_diag("T7C", "eu_soccer_no_edge")
                        break
        if k_eu and _t7c_eu_matched == 0:
            self._bump_track_diag("T7C", "eu_soccer_unmatched")

    def _eval_t7d_survival_and_fdv_surfaces(
        self,
        *,
        candidate_events: Sequence[Mapping[str, Any]],
        books: Mapping[str, L2BookSnapshot],
        now_ts: float,
    ) -> None:
        if not candidate_events or self._is_track_paused("T7D_SURVIVAL_HAZARD_AND_FDV_SURFACE_RV"):
            return
        seen_eids: Set[str] = set()
        for ev in candidate_events:
            eid = str(ev.get("id") or "")
            if not eid or eid in seen_eids or bool(ev.get("negRisk")):
                continue
            seen_eids.add(eid)
            title = str(ev.get("title") or "")
            tl = title.lower()
            mkts = [m for m in (ev.get("markets") or []) if isinstance(m, Mapping)]
            if len(mkts) < 3:
                continue

            mode = str(ev.get("_surface_hint") or "")
            if not mode:
                if any(w in tl for w in ("fdv", "fully diluted", "market cap")):
                    mode = "FDV_STRIKE_PROBIT"
                elif is_decreasing_survival_question("", title):
                    mode = "SURVIVAL_DECREASING"
                elif " by" in tl and not any(w in tl for w in ("hit", "reach", "dip", "bitcoin", "ethereum", "solana")):
                    mode = "CUMULATIVE_QDATE"
                else:
                    continue

            rungs: List[Dict[str, Any]] = []
            tok_map: Dict[str, Tuple[Mapping[str, Any], str, str]] = {}
            cat_ev = str(ev.get("_category") or ("crypto" if mode == "FDV_STRIKE_PROBIT" else "general"))
            for m in mkts:
                mid = str(m.get("id") or "")
                q = str(m.get("question") or "")
                yt, nt = extract_yes_no_tokens(m)
                if not mid or not yt or not nt or yt not in books or nt not in books:
                    continue
                end_ts_m = parse_iso_ts(m.get("endDate") or ev.get("endDate"))
                if mode in ("SURVIVAL_DECREASING", "CUMULATIVE_QDATE"):
                    qd_ymd = extract_question_deadline_ymd(q, fallback_end_date=str(m.get("endDate") or ""), ref_ts=now_ts)
                    if not qd_ymd:
                        continue
                    try:
                        q_end_ts = datetime.fromisoformat(f"{qd_ymd}T23:59:59+00:00").timestamp()
                    except Exception:
                        q_end_ts = end_ts_m
                    tte_d = (q_end_ts - now_ts) / 86400.0
                    k_fdv = 0.0
                else:
                    ks = parse_fdv_mcap_strike_question(q, title)
                    if ks is None:
                        continue
                    k_fdv = ks
                    tte_d = (end_ts_m - now_ts) / 86400.0 if end_ts_m > 0.0 else 14.0
                rungs.append({
                    "market_id": mid,
                    "question": q,
                    "tte_days": tte_d,
                    "strike_usd": k_fdv,
                    "yes_book": books[yt],
                    "no_book": books[nt],
                    "volume_usd": sf(m.get("volumeNum", m.get("volume")), 0.0),
                    "fees_enabled": m.get("feesEnabled"),
                    "fee_type": m.get("feeType"),
                    "category": cat_ev,
                    "uma_status": str(m.get("umaResolutionStatus") or ""),
                })
                tok_map[mid] = (m, yt, nt)

            if len(rungs) < 3:
                continue
            fkey = f"FDV_SURF:{eid}" if mode == "FDV_STRIKE_PROBIT" else f"HAZ_SURF:{eid}"
            hr = max(0.0, self.nav_usd * 0.10 - self._factor_exposure_usd(fkey))
            c_7d = evaluate_t7d_survival_hazard_and_fdv_surface_rv(
                event_id=eid, surface_mode=mode, rungs=rungs,
                nav_usd=self.nav_usd, factor_headroom_usd=hr,
            )
            if c_7d and c_7d["market_id"] in tok_map:
                mm, yt_d, nt_d = tok_map[c_7d["market_id"]]
                self._route_t7_candidate(
                    track_id="T7D_SURVIVAL_HAZARD_AND_FDV_SURFACE_RV",
                    short_code="T7D", sig_prefix="BB_T7D", cand=c_7d,
                    m=mm, eid=eid, yt=yt_d, nt=nt_d, books=books,
                    category=cat_ev, now_ts=now_ts, live_max_tte_days=32.0,
                )
            else:
                self._bump_track_diag("T7D", "no_surface_kink")

    def _eval_t7e_updown_and_partitions(
        self,
        *,
        t7e_snap: Mapping[str, Sequence[Mapping[str, Any]]],
        deribit_snap: Mapping[str, Mapping[str, Any]],
        books: Mapping[str, L2BookSnapshot],
        now_ts: float,
    ) -> None:
        if not t7e_snap or not deribit_snap or self._is_track_paused("T7E_CRYPTO_UPDOWN_INTRADAY_DRIFT_AND_PARTITION_RV"):
            return
        is_wknd = datetime.fromtimestamp(now_ts, tz=timezone.utc).weekday() >= 5

        # 1. In-window 1h / 4h / 24h Crypto Up or Down (`PCL-086`: paused in production `main()` due to lagged REST vs Chainlink oracle `0W/9L -$124.40`)
        _t7e_ud_mkts = list(t7e_snap.get("updown_markets") or [])
        if self._is_subengine_paused("UPDOWN_INTRADAY_BS_DRIFT") and _t7e_ud_mkts:
            self._bump_track_diag("T7E", "updown_lagged_chainlink_paused")
            _t7e_ud_mkts = []
        for m in _t7e_ud_mkts:
            mid = str(m.get("id") or "")
            asset = str(m.get("_asset") or "").upper()
            yt, nt = extract_yes_no_tokens(m)
            if not mid or asset not in deribit_snap or not yt or not nt or yt not in books or nt not in books:
                continue
            ds = deribit_snap[asset]
            spot_v = sf(ds.get("spot"), 0.0)
            iv_v = lookup_deribit_iv(ds, spot_v, 1.0) or sf(ds.get("iv_atm"), 0.0)
            if spot_v <= 0.0 or sf(iv_v) <= 0.05:
                continue
            eid = str(m.get("_event_id") or mid)
            fkey = f"CRYPTO_UPDN:{asset}"
            hr = max(0.0, self.nav_usd * 0.10 - self._factor_exposure_usd(fkey))
            c_7eu = evaluate_t7e_crypto_updown_intraday_drift(
                asset=asset, event_id=eid, market_id=mid,
                question=str(m.get("question") or ""),
                outcomes=[str(x) for x in _parse_json_list_field(m.get("outcomes"))],
                window_start_ts=sf(m.get("_window_start_ts")),
                window_end_ts=sf(m.get("_window_end_ts")),
                now_ts=now_ts,
                open_bar_low=sf(m.get("_open_bar_low")),
                open_bar_high=sf(m.get("_open_bar_high")),
                spot=spot_v, iv_annual=float(iv_v),
                yes_book=books[yt], no_book=books[nt],
                volume_usd=sf(m.get("volumeNum", m.get("volume")), 0.0),
                fees_enabled=m.get("feesEnabled"), fee_type=m.get("feeType"),
                is_weekend_utc=is_wknd,
                uma_status=str(m.get("umaResolutionStatus") or ""),
                nav_usd=self.nav_usd, factor_headroom_usd=hr,
            )
            if c_7eu:
                self._route_t7_candidate(
                    track_id="T7E_CRYPTO_UPDOWN_INTRADAY_DRIFT_AND_PARTITION_RV",
                    short_code="T7E", sig_prefix="BB_T7E", cand=c_7eu,
                    m=m, eid=eid, yt=yt, nt=nt, books=books,
                    category="crypto", now_ts=now_ts, live_max_tte_days=2.0,
                )

        # 2. Closed NegRisk Crypto Price Partitions (`"<Asset> price on <Date>?"`)
        _lt_re = _T7E_LT_RE
        _ut_re = _T7E_UT_RE
        _bw_re = _T7E_BW_RE
        for ev in (t7e_snap.get("crypto_partitions") or []):
            eid = str(ev.get("id") or "")
            asset = str(ev.get("asset") or "").upper()
            if not eid or asset not in deribit_snap:
                continue
            if bool(ev.get("negRiskAugmented")) and not (
                bool(ev.get("_verified_closed_brackets"))
                and is_verified_closed_crypto_price_partition(ev.get("markets") or ())
            ):
                continue
            ds = deribit_snap[asset]
            spot_v = sf(ds.get("spot"), 0.0)
            end_ts = parse_iso_ts(ev.get("endDate"))
            tte_h = (end_ts - now_ts) / 3600.0 if end_ts > 0.0 else 0.0
            iv_v = lookup_deribit_iv(ds, spot_v, max(0.25, tte_h / 24.0)) or sf(ds.get("iv_atm"), 0.0)
            if spot_v <= 0.0 or sf(iv_v) <= 0.05:
                continue
            d_tag = _crypto_event_date_ymd(str(ev.get("title") or ""), ev.get("endDate"), end_ts, now_ts) or eid
            brackets: List[Dict[str, Any]] = []
            tok_map_p: Dict[str, Tuple[Mapping[str, Any], str, str]] = {}
            ok_p = True
            for m in (ev.get("markets") or []):
                mid = str(m.get("id") or "")
                q = str(m.get("question") or "")
                yt, nt = extract_yes_no_tokens(m)
                if not mid or not yt or not nt or yt not in books or nt not in books:
                    ok_p = False
                    break
                mbw = _bw_re.search(q)
                mlt = _lt_re.search(q)
                mut = _ut_re.search(q)
                if mbw:
                    lo_v = sf(mbw.group(1).replace(",", ""))
                    hi_v = sf(mbw.group(2).replace(",", ""))
                    is_lt, is_ut = False, False
                elif mlt:
                    lo_v, hi_v = 0.0, sf(mlt.group(1).replace(",", ""))
                    is_lt, is_ut = True, False
                elif mut:
                    lo_v, hi_v = sf(mut.group(1).replace(",", "")), 0.0
                    is_lt, is_ut = False, True
                else:
                    ok_p = False
                    break
                brackets.append({
                    "market_id": mid, "question": q,
                    "lo": lo_v, "hi": hi_v,
                    "is_lower_tail": is_lt, "is_upper_tail": is_ut,
                    "yes_book": books[yt], "no_book": books[nt],
                    "volume_usd": sf(m.get("volumeNum", m.get("volume")), 0.0),
                    "fees_enabled": m.get("feesEnabled"), "fee_type": m.get("feeType"),
                    "uma_status": str(m.get("umaResolutionStatus") or ""),
                })
                tok_map_p[mid] = (m, yt, nt)
            if not ok_p or len(brackets) < 5:
                continue
            fkey = f"CRYPTO_IV:{asset}"
            hr = max(0.0, self.nav_usd * 0.10 - self._factor_exposure_usd(fkey))
            c_7ep = evaluate_t7e_crypto_price_partition_rv(
                asset=asset, event_id=eid, date_tag=d_tag, tte_hours=tte_h,
                neg_risk=True, neg_risk_augmented=False,
                spot=spot_v, iv_annual=float(iv_v), brackets=brackets,
                is_weekend_utc=is_wknd, nav_usd=self.nav_usd, factor_headroom_usd=hr,
            )
            if c_7ep and c_7ep["market_id"] in tok_map_p:
                mm, yt_p, nt_p = tok_map_p[c_7ep["market_id"]]
                self._route_t7_candidate(
                    track_id="T7E_CRYPTO_UPDOWN_INTRADAY_DRIFT_AND_PARTITION_RV",
                    short_code="T7E", sig_prefix="BB_T7E", cand=c_7ep,
                    m=mm, eid=eid, yt=yt_p, nt=nt_p, books=books,
                    category="crypto", now_ts=now_ts, live_max_tte_days=7.5,
                )

    def _eval_t7f_cross_asset_btc_surface(
        self,
        *,
        crypto_pool: Sequence[Mapping[str, Any]],
        deribit_snap: Mapping[str, Mapping[str, Any]],
        altcoin_vol_snap: Optional[Mapping[str, Mapping[str, Any]]],
        books: Mapping[str, L2BookSnapshot],
        now_ts: float,
    ) -> None:
        if not crypto_pool or "BTC" not in deribit_snap or self._is_track_paused("T7F_CROSS_ASSET_BTC_CALIBRATED_CRYPTO_SURFACE_RV"):
            return
        btc_ds = deribit_snap["BTC"]
        btc_spot = sf(btc_ds.get("spot"), 0.0)
        btc_iv0 = sf(lookup_deribit_iv(btc_ds, btc_spot, 2.0) or btc_ds.get("iv_atm"), 0.0)
        if btc_spot <= 0.0 or btc_iv0 <= 0.08:
            return

        btc_by_date: Dict[str, List[Dict[str, Any]]] = {}
        alt_by_date: Dict[str, List[Dict[str, Any]]] = {}
        seen_mids: Set[str] = set()

        for m in crypto_pool:
            mid = str(m.get("id") or "")
            if not mid or mid in seen_mids:
                continue
            seen_mids.add(mid)
            q = str(m.get("question") or "")
            yt, nt = extract_yes_no_tokens(m)
            if not yt or not nt or yt not in books or nt not in books:
                continue
            end_ts = parse_iso_ts(m.get("endDate"))
            tte_d = (end_ts - now_ts) / 86400.0 if end_ts > 0.0 else 0.0
            if not (0.20 <= tte_d <= 14.0):
                continue
            parsed = _parse_deribit_crypto_market(q)
            if parsed is None:
                pa_f = parse_altcoin_question(q)
                if pa_f is not None:
                    parsed = pa_f
            if parsed is None or parsed[2] is not None:
                continue
            asset, strike, _hi_none, direction, is_exp = parsed
            d_tag = _crypto_event_date_ymd(q, m.get("endDate"), end_ts, now_ts)
            if not d_tag:
                continue
            if asset == "BTC":
                iv_b = sf(lookup_deribit_iv(btc_ds, strike, tte_d) or btc_iv0, btc_iv0)
                btc_by_date.setdefault(d_tag, []).append({
                    "strike": strike, "tte_days": tte_d, "direction": direction,
                    "is_expiry_digital": is_exp, "iv_deribit": iv_b,
                    "yes_book": books[yt], "volume_usd": sf(m.get("volumeNum", m.get("volume")), 0.0),
                })
            else:
                alt_by_date.setdefault(d_tag, []).append({
                    "m": m, "mid": mid, "yt": yt, "nt": nt,
                    "asset": asset, "strike": strike, "direction": direction,
                    "is_expiry_digital": is_exp, "tte_days": tte_d,
                })

        for d_tag, btc_rungs in btc_by_date.items():
            alt_rungs = alt_by_date.get(d_tag) or []
            if len(btc_rungs) < 2 or not alt_rungs:
                continue
            cal = compute_btc_polymarket_vol_ratio(btc_rungs, btc_spot=btc_spot, btc_iv_deribit=btc_iv0)
            if cal is None:
                continue
            btc_ratio, n_anc, _iqr = cal
            best_for_date: Optional[Tuple[Dict[str, Any], Dict[str, Any]]] = None
            for ar in alt_rungs:
                asset = ar["asset"]
                spot_a, iv_a = 0.0, 0.0
                if asset in deribit_snap and isinstance(deribit_snap.get(asset), Mapping):
                    dsa = deribit_snap[asset]
                    spot_a = sf(dsa.get("spot"), 0.0)
                    iv_a = sf(lookup_deribit_iv(dsa, ar["strike"], ar["tte_days"]) or dsa.get("iv_atm"), 0.0)
                elif altcoin_vol_snap and asset in altcoin_vol_snap and isinstance(altcoin_vol_snap.get(asset), Mapping):
                    ava = altcoin_vol_snap[asset]
                    spot_a = sf(ava.get("spot"), 0.0)
                    iv_a = sf(ava.get("rv_annual"), 0.0)
                if spot_a <= 0.0 or iv_a <= 0.08:
                    continue
                fkey = f"CRYPTO_IV:{asset}"
                hr = max(0.0, self.nav_usd * 0.12 - self._factor_exposure_usd(fkey))
                mm = ar["m"]
                c_7f = evaluate_t7f_cross_asset_btc_calibrated_surface_rv(
                    asset=asset, date_tag=d_tag, event_id=str(mm.get("_event_id") or ar["mid"]),
                    market_id=ar["mid"], question=str(mm.get("question") or ""),
                    spot=spot_a, strike=ar["strike"], direction=ar["direction"],
                    is_expiry_digital=ar["is_expiry_digital"], iv_asset_deribit=iv_a,
                    btc_vol_ratio=btc_ratio, n_btc_anchors=n_anc, tte_days=ar["tte_days"],
                    yes_book=books[ar["yt"]], no_book=books[ar["nt"]],
                    volume_usd=sf(mm.get("volumeNum", mm.get("volume")), 0.0),
                    fees_enabled=mm.get("feesEnabled"), fee_type=mm.get("feeType"),
                    uma_status=str(mm.get("umaResolutionStatus") or ""),
                    nav_usd=self.nav_usd, factor_headroom_usd=hr,
                )
                if c_7f and (best_for_date is None or c_7f["edge_bps"] > best_for_date[0]["edge_bps"]):
                    best_for_date = (c_7f, ar)
            if best_for_date is not None:
                c_win, ar_win = best_for_date
                self._route_t7_candidate(
                    track_id="T7F_CROSS_ASSET_BTC_CALIBRATED_CRYPTO_SURFACE_RV",
                    short_code="T7F", sig_prefix="BB_T7F", cand=c_win,
                    m=ar_win["m"], eid=str(c_win.get("event_id") or ar_win["mid"]),
                    yt=ar_win["yt"], nt=ar_win["nt"], books=books,
                    category="crypto", now_ts=now_ts, live_max_tte_days=14.0,
                )
            else:
                self._bump_track_diag("T7F", "no_cross_asset_edge")

    @staticmethod
    def _pick_kalshi_two_way_aligned_ba(
        *,
        direct_bid: float,
        direct_ask: float,
        opp_bid: float,
        opp_ask: float,
        max_spread: float,
        min_px: float = 0.04,
        max_px: float = 0.96,
    ) -> Tuple[float, float]:
        """Returns aligned `(bid, ask)` for outcome 0, allowing complement only when both legs agree within 6c."""
        d_ok = min_px <= direct_bid < direct_ask <= max_px and (direct_ask - direct_bid) <= max_spread + 1e-9
        o_ok = min_px <= opp_bid < opp_ask <= max_px and (opp_ask - opp_bid) <= max_spread + 1e-9
        if d_ok and o_ok:
            if abs((0.5 * (direct_bid + direct_ask) + 0.5 * (opp_bid + opp_ask)) - 1.0) > 0.06:
                return (-1.0, -1.0)
            if (opp_ask - opp_bid) < (direct_ask - direct_bid):
                return (round(1.0 - opp_ask, 4), round(1.0 - opp_bid, 4))
            return (direct_bid, direct_ask)
        if d_ok:
            return (direct_bid, direct_ask)
        if o_ok:
            return (round(1.0 - opp_ask, 4), round(1.0 - opp_bid, 4))
        return (-1.0, -1.0)

    def _eval_t8a_kalshi_extended_esports(
        self,
        *,
        kalshi_wave7_snap: Mapping[str, Sequence[Mapping[str, Any]]],
        esports_events: Sequence[Mapping[str, Any]],
        books: Mapping[str, L2BookSnapshot],
        now_ts: float,
        fair_prob_only: bool = False,
    ) -> None:
        tid_8a = "T8A_KALSHI_EXTENDED_ESPORTS_ORACLE"
        if not kalshi_wave7_snap or not esports_events:
            return
        _t8a_paused = self._is_track_paused(tid_8a) or bool(fair_prob_only)
        _live_open_mids_8a, _ = self._load_live_open_market_and_token_ids()
        if _t8a_paused and not _live_open_mids_8a:
            return
        k_cod = list(kalshi_wave7_snap.get("esports_cod") or [])
        k_maps = list(kalshi_wave7_snap.get("esports_maps") or [])
        k_sps = list(kalshi_wave7_snap.get("esports_spreads") or [])
        if not (k_cod or k_maps or k_sps):
            return
        _mnum_re = re.compile(r"\b(?:map|game)\s*([1-5])\b", re.IGNORECASE)
        _hc_re = re.compile(r"(?:handicap|spread)\s*:\s*(.+?)\s*\(([+-]?\d+(?:\.\d+)?)\)", re.IGNORECASE)
        matched = 0
        for ev in esports_events:
            if not isinstance(ev, Mapping):
                continue
            _ev_inplay_8a = bool(ev.get("_is_inplay", False))
            _ev_pinned_fp_8a = bool(ev.get("_pinned_fair_prob_only", False))
            ev_mkts_8a = [mm for mm in (ev.get("markets") or []) if isinstance(mm, Mapping)]
            _ev_has_live_open_8a = bool(
                _live_open_mids_8a and any(str(mm.get("id") or "").strip() in _live_open_mids_8a for mm in ev_mkts_8a)
            )
            if (_ev_inplay_8a or _ev_pinned_fp_8a or _t8a_paused) and not _ev_has_live_open_8a:
                continue
            eid = str(ev.get("id") or "").strip()
            tl = str(ev.get("title") or "").lower()
            if not eid:
                continue
            ev_gc = (
                "COD" if ("call of duty" in tl or tl.startswith("cod:"))
                else ("CS2" if ("counter-strike" in tl or "cs2" in tl or "cs:" in tl)
                else ("DOTA2" if "dota" in tl
                else ("LOL" if ("league of legends" in tl or "lol:" in tl) else "")))
            )
            for m in ev_mkts_8a:
                mid = str(m.get("id") or "").strip()
                smt = str(m.get("sportsMarketType") or "").strip().lower()
                q = str(m.get("question") or "").strip()
                outs = [str(x).strip() for x in _parse_json_list_field(m.get("outcomes"))]
                yt, nt = extract_yes_no_tokens(m)
                gs_ts = parse_game_start_ts(m.get("gameStartTime") or ev.get("startTime") or ev.get("gameStartTime"))
                if len(outs) != 2 or not mid or gs_ts <= 0.0:
                    continue
                if outs[0].lower() in ("over", "under"):
                    continue
                _pregame_8a_ok = bool(
                    (not _t8a_paused)
                    and (not _ev_inplay_8a)
                    and (not _ev_pinned_fp_8a)
                    and (gs_ts - now_ts) >= 180.0
                )
                # PCL-104: Mirror PCL-099/100 in-play Kalshi fair-prob continuity strictly for held open
                # live positions (`T8A` and fallback salvage for `T4G` map/spread holdings); NEVER emits
                # in-play entry signals!
                _inplay_8a_fp_ok = bool(
                    (not _pregame_8a_ok)
                    and (mid in _live_open_mids_8a)
                    and (gs_ts - now_ts) >= -12.0 * 3600.0
                    and ((gs_ts - now_ts) < 180.0 or _ev_inplay_8a or _ev_pinned_fp_8a or _t8a_paused)
                )
                if not _pregame_8a_ok and not _inplay_8a_fp_ok:
                    continue
                _has_books_8a = bool(yt and nt and yt in books and nt in books)
                if _pregame_8a_ok and not _has_books_8a and (mid not in _live_open_mids_8a):
                    continue
                _k_min_px = 0.01 if (mid in _live_open_mids_8a) else 0.04
                _k_max_px = 0.99 if (mid in _live_open_mids_8a) else 0.96

                # 1. CoD Match Winner (`KXCODGAME`)
                if smt == "moneyline" and k_cod and ev_gc in ("COD", ""):
                    for kr in k_cod:
                        if not _kalshi_game_date_matches_ts(kr, gs_ts):
                            continue
                        t0, t1 = str(kr.get("team0") or ""), str(kr.get("team1") or "")
                        m_fwd = team_label_matches(outs[0], [t0], allow_word_contains=True) and team_label_matches(outs[1], [t1], allow_word_contains=True)
                        m_rev = team_label_matches(outs[0], [t1], allow_word_contains=True) and team_label_matches(outs[1], [t0], allow_word_contains=True)
                        if m_fwd == m_rev:
                            continue
                        kb, ka = self._pick_kalshi_two_way_aligned_ba(
                            direct_bid=sf(kr["t0_bid"] if m_fwd else kr["t1_bid"], -1.0),
                            direct_ask=sf(kr["t0_ask"] if m_fwd else kr["t1_ask"], -1.0),
                            opp_bid=sf(kr["t1_bid"] if m_fwd else kr["t0_bid"], -1.0),
                            opp_ask=sf(kr["t1_ask"] if m_fwd else kr["t0_ask"], -1.0),
                            max_spread=0.060,
                            min_px=_k_min_px,
                            max_px=_k_max_px,
                        )
                        if kb < 0.0:
                            continue
                        matched += 1
                        if str(m.get("umaResolutionStatus") or "").strip().lower() != "disputed":
                            self._record_live_fair_prob(mid, 0.5 * (kb + ka), now_ts, tid_8a)
                        if not _pregame_8a_ok or not _has_books_8a or not (0.04 <= kb < ka <= 0.96):
                            break
                        fkey = f"ESPORT:COD:{eid}"
                        hr = max(0.0, self.nav_usd * 0.10 - self._factor_exposure_usd(fkey))
                        c = evaluate_t8a_kalshi_extended_esports_oracle(
                            sub_domain="COD_ML", game_code="COD",
                            date_tag=str(kr.get("game_date_ymd") or kr.get("date_ymd") or ""),
                            event_id=eid, market_id=mid, question=q,
                            kalshi_ticker=str(kr.get("t0_ticker" if m_fwd else "t1_ticker") or ""),
                            kalshi_yes_bid=kb, kalshi_yes_ask=ka,
                            yes_book=books[yt], no_book=books[nt],
                            volume_usd=sf(m.get("volumeNum", m.get("volume")), 0.0),
                            fees_enabled=m.get("feesEnabled"), fee_type=m.get("feeType"),
                            game_start_ts=gs_ts, now_ts=now_ts,
                            uma_status=str(m.get("umaResolutionStatus") or ""),
                            nav_usd=self.nav_usd, factor_headroom_usd=hr,
                        )
                        if c:
                            self._route_t7_candidate(
                                track_id=tid_8a, short_code="T8A", sig_prefix="BB_T8A", cand=c,
                                m=m, eid=eid, yt=yt, nt=nt, books=books,
                                category="sports", now_ts=now_ts, game_start_ts=gs_ts, live_max_tte_days=5.0,
                            )
                        else:
                            self._bump_track_diag("T8A", "cod_no_edge")
                        break

                # 2. CS2 / Dota2 Map-Level Winners (`KXCS2MAP`, `KXDOTA2MAP`)
                elif smt == "child_moneyline" and k_maps and ev_gc in ("CS2", "DOTA2"):
                    mm = _mnum_re.search(q)
                    if not mm:
                        continue
                    pm_mnum = int(mm.group(1))
                    for kr in k_maps:
                        if str(kr.get("game") or "").upper() != ev_gc or int(kr.get("map_num") or 0) != pm_mnum:
                            continue
                        if not _kalshi_game_date_matches_ts(kr, gs_ts):
                            continue
                        t0, t1 = str(kr.get("team0") or ""), str(kr.get("team1") or "")
                        m_fwd = team_label_matches(outs[0], [t0], allow_word_contains=True) and team_label_matches(outs[1], [t1], allow_word_contains=True)
                        m_rev = team_label_matches(outs[0], [t1], allow_word_contains=True) and team_label_matches(outs[1], [t0], allow_word_contains=True)
                        if m_fwd == m_rev:
                            continue
                        kb, ka = self._pick_kalshi_two_way_aligned_ba(
                            direct_bid=sf(kr["t0_bid"] if m_fwd else kr["t1_bid"], -1.0),
                            direct_ask=sf(kr["t0_ask"] if m_fwd else kr["t1_ask"], -1.0),
                            opp_bid=sf(kr["t1_bid"] if m_fwd else kr["t0_bid"], -1.0),
                            opp_ask=sf(kr["t1_ask"] if m_fwd else kr["t0_ask"], -1.0),
                            max_spread=0.060,
                            min_px=_k_min_px,
                            max_px=_k_max_px,
                        )
                        if kb < 0.0:
                            continue
                        matched += 1
                        if str(m.get("umaResolutionStatus") or "").strip().lower() != "disputed":
                            self._record_live_fair_prob(mid, 0.5 * (kb + ka), now_ts, tid_8a)
                        if not _pregame_8a_ok or not _has_books_8a or not (0.04 <= kb < ka <= 0.96):
                            break
                        fkey = f"ESPORT:{ev_gc}:{eid}"
                        hr = max(0.0, self.nav_usd * 0.10 - self._factor_exposure_usd(fkey))
                        c = evaluate_t8a_kalshi_extended_esports_oracle(
                            sub_domain="ESPORTS_MAP", game_code=ev_gc,
                            date_tag=str(kr.get("game_date_ymd") or kr.get("date_ymd") or ""),
                            event_id=eid, market_id=mid, question=q,
                            kalshi_ticker=str(kr.get("t0_ticker" if m_fwd else "t1_ticker") or ""),
                            kalshi_yes_bid=kb, kalshi_yes_ask=ka,
                            yes_book=books[yt], no_book=books[nt],
                            volume_usd=sf(m.get("volumeNum", m.get("volume")), 0.0),
                            fees_enabled=m.get("feesEnabled"), fee_type=m.get("feeType"),
                            game_start_ts=gs_ts, now_ts=now_ts,
                            uma_status=str(m.get("umaResolutionStatus") or ""),
                            nav_usd=self.nav_usd, factor_headroom_usd=hr,
                        )
                        if c:
                            self._route_t7_candidate(
                                track_id=tid_8a, short_code="T8A", sig_prefix="BB_T8A", cand=c,
                                m=m, eid=eid, yt=yt, nt=nt, books=books,
                                category="sports", now_ts=now_ts, game_start_ts=gs_ts, live_max_tte_days=5.0,
                            )
                        else:
                            self._bump_track_diag("T8A", "map_no_edge")
                        break

                # 3. CS2 Map Handicap (`KXCS2SPREAD`)
                elif smt == "map_handicap" and k_sps and ev_gc == "CS2":
                    mh = _hc_re.search(q)
                    if not mh:
                        continue
                    tm_h, ln_h = mh.group(1).strip(), sf(mh.group(2), 0.0)
                    if abs(ln_h) not in (1.5, 2.5):
                        continue
                    for kr in k_sps:
                        if not _kalshi_game_date_matches_ts(kr, gs_ts):
                            continue
                        t0, t1 = str(kr.get("team0") or ""), str(kr.get("team1") or "")
                        fav_k = str(kr.get("fav_team") or "")
                        pm_ln_k = sf(kr.get("pm_line"), 0.0)
                        gm = (
                            (team_label_matches(outs[0], [t0], allow_word_contains=True) and team_label_matches(outs[1], [t1], allow_word_contains=True))
                            or (team_label_matches(outs[0], [t1], allow_word_contains=True) and team_label_matches(outs[1], [t0], allow_word_contains=True))
                        )
                        if not gm or abs(abs(ln_h) - abs(pm_ln_k)) > 0.02:
                            continue
                        is_o0_fav = team_label_matches(outs[0], [fav_k], allow_word_contains=True)
                        is_o1_fav = team_label_matches(outs[1], [fav_k], allow_word_contains=True)
                        if is_o0_fav == is_o1_fav:
                            continue
                        # Verify question subject line polarity matches favorite `-1.5` vs underdog `+1.5`
                        q_is_o0 = team_label_matches(tm_h, [outs[0]], allow_word_contains=True)
                        q_is_o1 = team_label_matches(tm_h, [outs[1]], allow_word_contains=True)
                        if q_is_o0 == q_is_o1:
                            # PCL-105: Handle abbreviated Polymarket CS2 tags (e.g. `NEM (-1.5) vs Inner Circle Academy (+1.5)`)
                            # via unambiguous opposite-half `vs` match or unique >=3-char token prefix!
                            _vs_parts = re.split(r"\bvs\.?\b", q, maxsplit=1, flags=re.IGNORECASE)
                            if len(_vs_parts) == 2:
                                _opp_h = re.sub(r"\([+-]?\d+(?:\.\d+)?\)", "", _vs_parts[1]).strip()
                                _opp_o0 = bool(_opp_h) and team_label_matches(_opp_h, [outs[0]], allow_word_contains=True)
                                _opp_o1 = bool(_opp_h) and team_label_matches(_opp_h, [outs[1]], allow_word_contains=True)
                                if _opp_o0 != _opp_o1:
                                    q_is_o0, q_is_o1 = (not _opp_o0), (not _opp_o1)
                        if q_is_o0 == q_is_o1:
                            _tag_alnum = re.sub(r"[^a-z0-9]+", "", tm_h.lower())
                            if len(_tag_alnum) >= 3:
                                _w0 = [re.sub(r"[^a-z0-9]+", "", w.lower()) for w in outs[0].split()]
                                _w1 = [re.sub(r"[^a-z0-9]+", "", w.lower()) for w in outs[1].split()]
                                _p0 = any(w.startswith(_tag_alnum) for w in _w0 if len(w) >= len(_tag_alnum))
                                _p1 = any(w.startswith(_tag_alnum) for w in _w1 if len(w) >= len(_tag_alnum))
                                if _p0 != _p1:
                                    q_is_o0, q_is_o1 = _p0, _p1
                        if q_is_o0 == q_is_o1:
                            continue
                        o0_line = ln_h if q_is_o0 else -ln_h
                        if is_o0_fav and abs(o0_line - pm_ln_k) <= 0.02:
                            kb, ka = sf(kr["yes_bid"], -1.0), sf(kr["yes_ask"], -1.0)
                        elif is_o1_fav and abs(o0_line - (-pm_ln_k)) <= 0.02:
                            kb, ka = round(1.0 - sf(kr["yes_ask"], 1.0), 4), round(1.0 - sf(kr["yes_bid"], 0.0), 4)
                        else:
                            continue
                        if not (_k_min_px <= kb < ka <= _k_max_px) or (ka - kb) > 0.060:
                            continue
                        matched += 1
                        if str(m.get("umaResolutionStatus") or "").strip().lower() != "disputed":
                            self._record_live_fair_prob(mid, 0.5 * (kb + ka), now_ts, tid_8a)
                        if not _pregame_8a_ok or not _has_books_8a or not (0.04 <= kb < ka <= 0.96):
                            break
                        fkey = f"ESPORT:CS2:{eid}"
                        hr = max(0.0, self.nav_usd * 0.10 - self._factor_exposure_usd(fkey))
                        c = evaluate_t8a_kalshi_extended_esports_oracle(
                            sub_domain="ESPORTS_SPREAD", game_code="CS2",
                            date_tag=str(kr.get("game_date_ymd") or kr.get("date_ymd") or ""),
                            event_id=eid, market_id=mid, question=q,
                            kalshi_ticker=str(kr.get("ticker") or ""),
                            kalshi_yes_bid=kb, kalshi_yes_ask=ka,
                            yes_book=books[yt], no_book=books[nt],
                            volume_usd=sf(m.get("volumeNum", m.get("volume")), 0.0),
                            fees_enabled=m.get("feesEnabled"), fee_type=m.get("feeType"),
                            game_start_ts=gs_ts, now_ts=now_ts,
                            uma_status=str(m.get("umaResolutionStatus") or ""),
                            nav_usd=self.nav_usd, factor_headroom_usd=hr,
                        )
                        if c:
                            self._route_t7_candidate(
                                track_id=tid_8a, short_code="T8A", sig_prefix="BB_T8A", cand=c,
                                m=m, eid=eid, yt=yt, nt=nt, books=books,
                                category="sports", now_ts=now_ts, game_start_ts=gs_ts, live_max_tte_days=5.0,
                            )
                        else:
                            self._bump_track_diag("T8A", "spread_no_edge")
                        break
        if matched == 0:
            self._bump_track_diag("T8A", "unmatched")

    def _eval_t8b_kalshi_tennis(
        self,
        *,
        kalshi_wave7_snap: Mapping[str, Sequence[Mapping[str, Any]]],
        tennis_events: Sequence[Mapping[str, Any]],
        books: Mapping[str, L2BookSnapshot],
        now_ts: float,
    ) -> None:
        tid_8b = "T8B_KALSHI_TENNIS_SHARP_ORACLE"
        if not kalshi_wave7_snap or not tennis_events or self._is_track_paused(tid_8b):
            return
        k_ml = list(kalshi_wave7_snap.get("tennis_ml") or [])
        k_sets = list(kalshi_wave7_snap.get("tennis_sets") or [])
        if not (k_ml or k_sets):
            return
        matched = 0
        for ev in tennis_events:
            if not isinstance(ev, Mapping) or bool(ev.get("_is_inplay", False)):
                continue
            eid = str(ev.get("id") or "").strip()
            title = str(ev.get("title") or "")
            if not eid or "/" in title or "doubles" in title.lower():
                continue
            for m in (ev.get("markets") or []):
                if not isinstance(m, Mapping):
                    continue
                mid = str(m.get("id") or "").strip()
                smt = str(m.get("sportsMarketType") or "").strip().lower()
                q = str(m.get("question") or "").strip()
                ql = q.lower()
                outs = [str(x).strip() for x in _parse_json_list_field(m.get("outcomes"))]
                yt, nt = extract_yes_no_tokens(m)
                gs_ts = parse_game_start_ts(m.get("gameStartTime") or ev.get("startTime") or ev.get("gameStartTime"))
                if len(outs) != 2 or "/" in outs[0] or "/" in outs[1] or not mid or not yt or not nt:
                    continue
                if yt not in books or nt not in books or gs_ts <= 0.0 or (gs_ts - now_ts) < 180.0:
                    continue
                if outs[0].lower() in ("yes", "no", "over", "under"):
                    continue

                is_ml = smt == "moneyline" and not any(k in ql for k in ("set 1", "1st set", "set 2", "2nd set", "handicap", "spread", "total"))
                set_num = 0
                if not is_ml:
                    if smt == "tennis_first_set_winner" or "set 1 winner" in ql or "1st set winner" in ql or ("first set" in ql and "winner" in ql):
                        set_num = 1
                    elif "set 2 winner" in ql or "2nd set winner" in ql or ("second set" in ql and "winner" in ql):
                        set_num = 2
                pool = k_ml if is_ml else (k_sets if set_num in (1, 2) else [])
                dom = "TENNIS_ML" if is_ml else "TENNIS_SET_WINNER"
                for kr in pool:
                    if not is_ml and int(kr.get("set_num") or 0) != set_num:
                        continue
                    if not _kalshi_game_date_matches_ts(kr, gs_ts):
                        continue
                    p0, p1 = str(kr.get("player0") or ""), str(kr.get("player1") or "")
                    m_fwd = tennis_player_name_matches(outs[0], p0) and tennis_player_name_matches(outs[1], p1)
                    m_rev = tennis_player_name_matches(outs[0], p1) and tennis_player_name_matches(outs[1], p0)
                    if m_fwd == m_rev:
                        continue
                    kb, ka = self._pick_kalshi_two_way_aligned_ba(
                        direct_bid=sf(kr["p0_bid"] if m_fwd else kr["p1_bid"], -1.0),
                        direct_ask=sf(kr["p0_ask"] if m_fwd else kr["p1_ask"], -1.0),
                        opp_bid=sf(kr["p1_bid"] if m_fwd else kr["p0_bid"], -1.0),
                        opp_ask=sf(kr["p1_ask"] if m_fwd else kr["p0_ask"], -1.0),
                        max_spread=0.055,
                    )
                    if kb < 0.0:
                        continue
                    matched += 1
                    if str(m.get("umaResolutionStatus") or "").strip().lower() != "disputed":
                        self._record_live_fair_prob(mid, 0.5 * (kb + ka), now_ts, tid_8b)
                    tour = str(kr.get("tour") or "ATP").upper()
                    fkey = f"TENNIS:{tour}:{eid}"
                    hr = max(0.0, self.nav_usd * 0.10 - self._factor_exposure_usd(fkey))
                    c = evaluate_t8b_kalshi_tennis_sharp_oracle(
                        sub_domain=dom, tour=tour,
                        date_tag=str(kr.get("game_date_ymd") or kr.get("date_ymd") or ""),
                        event_id=eid, market_id=mid, question=q,
                        kalshi_ticker=str(kr.get("p0_ticker" if m_fwd else "p1_ticker") or ""),
                        kalshi_yes_bid=kb, kalshi_yes_ask=ka,
                        yes_book=books[yt], no_book=books[nt],
                        volume_usd=sf(m.get("volumeNum", m.get("volume")), 0.0),
                        fees_enabled=m.get("feesEnabled"), fee_type=m.get("feeType"),
                        game_start_ts=gs_ts, now_ts=now_ts,
                        uma_status=str(m.get("umaResolutionStatus") or ""),
                        nav_usd=self.nav_usd, factor_headroom_usd=hr,
                    )
                    if c:
                        self._route_t7_candidate(
                            track_id=tid_8b, short_code="T8B", sig_prefix="BB_T8B", cand=c,
                            m=m, eid=eid, yt=yt, nt=nt, books=books,
                            category="sports", now_ts=now_ts, game_start_ts=gs_ts, live_max_tte_days=5.0,
                        )
                    else:
                        self._bump_track_diag("T8B", f"{dom.lower()}_no_edge")
                    break
        if matched == 0:
            self._bump_track_diag("T8B", "unmatched")

    def _eval_t8c_kalshi_eu_soccer_ext_and_3way(
        self,
        *,
        kalshi_wave7_snap: Mapping[str, Sequence[Mapping[str, Any]]],
        soccer_paired_events: Sequence[Mapping[str, Any]],
        books: Mapping[str, L2BookSnapshot],
        now_ts: float,
    ) -> None:
        tid_8c = "T8C_KALSHI_EU_SOCCER_EXTENDED_AND_3WAY_ORACLE"
        if not kalshi_wave7_snap or not soccer_paired_events or self._is_track_paused(tid_8c):
            return
        k_3w = list(kalshi_wave7_snap.get("eu_soccer_3way") or [])
        k_ext = list(kalshi_wave7_snap.get("eu_soccer_ext") or [])
        if not (k_3w or k_ext):
            return
        _non90 = ("advance", "qualify", "next round", "lift the trophy", "extra time", "penalties", "penalty")
        matched_3w = 0
        matched_ext = 0
        for pair in soccer_paired_events:
            eid = str(pair.get("id") or "").strip()
            h_team = str(pair.get("home_team") or "").strip()
            a_team = str(pair.get("away_team") or "").strip()
            gs_ts = sf(pair.get("game_start_ts"), 0.0)
            tl = str(pair.get("title") or "").lower()
            if not eid or not h_team or not a_team or gs_ts <= 0.0 or (gs_ts - now_ts) < 180.0:
                continue
            if any(w in tl for w in _non90):
                continue

            # 1. De-Vigged 3-Way EU Soccer ML (`Home` / `Draw` / `Away`)
            for kr in k_3w:
                if not _kalshi_game_date_matches_ts(kr, gs_ts):
                    continue
                kt0, kt1 = str(kr.get("team0") or ""), str(kr.get("team1") or "")
                m_fwd = team_label_matches(h_team, [kt0], allow_word_contains=True) and team_label_matches(a_team, [kt1], allow_word_contains=True)
                m_rev = team_label_matches(h_team, [kt1], allow_word_contains=True) and team_label_matches(a_team, [kt0], allow_word_contains=True)
                if m_fwd == m_rev:
                    continue
                lg_3 = str(kr.get("league") or "SOCCER").upper()
                dt_3 = str(kr.get("game_date_ymd") or kr.get("date_ymd") or "")
                for ml_m in (pair.get("ml_markets") or []):
                    mid = str(ml_m.get("id") or "").strip()
                    q = str(ml_m.get("question") or "").strip()
                    ql = q.lower()
                    outs = [str(x).strip().lower() for x in _parse_json_list_field(ml_m.get("outcomes"))]
                    yt, nt = extract_yes_no_tokens(ml_m)
                    if outs != ["yes", "no"] or not mid or not yt or not nt or yt not in books or nt not in books:
                        continue
                    if any(w in ql for w in _non90):
                        continue
                    if re.search(r"\b(?:draw|tie)\b", ql):
                        pf, hw, k_tk = sf(kr["p_draw"], -1.0), sf(kr["hw_draw"], 0.02), str(kr.get("draw_ticker") or "")
                    else:
                        is_h = team_label_matches(q, [h_team], allow_word_contains=True)
                        is_a = team_label_matches(q, [a_team], allow_word_contains=True)
                        if is_h == is_a:
                            # Disambiguate "Will X win on ...?" by prefix before "win"
                            q_pre = re.split(r"\bwin\b|\bvs\.?\b", q, maxsplit=1, flags=re.IGNORECASE)[0]
                            is_h = team_label_matches(q_pre, [h_team], allow_word_contains=True)
                            is_a = team_label_matches(q_pre, [a_team], allow_word_contains=True)
                        if is_h == is_a:
                            continue
                        if (is_h and m_fwd) or (is_a and m_rev):
                            pf, hw, k_tk = sf(kr["p_t0"], -1.0), sf(kr["hw_t0"], 0.02), str(kr.get("t0_ticker") or "")
                        else:
                            pf, hw, k_tk = sf(kr["p_t1"], -1.0), sf(kr["hw_t1"], 0.02), str(kr.get("t1_ticker") or "")
                    if not (0.03 <= pf <= 0.97):
                        continue
                    matched_3w += 1
                    if str(ml_m.get("umaResolutionStatus") or "").strip().lower() != "disputed":
                        self._record_live_fair_prob(mid, pf, now_ts, tid_8c)
                    fkey = f"SOCCER:{lg_3}:{eid}"
                    hr = max(0.0, self.nav_usd * 0.10 - self._factor_exposure_usd(fkey))
                    c = evaluate_t8c_kalshi_eu_soccer_oracle(
                        sub_domain="EU_SOCCER_3WAY_ML", league=lg_3, date_tag=dt_3,
                        event_id=eid, market_id=mid, question=q, kalshi_ticker=k_tk,
                        p_yes_fair=pf, uncertainty_half_width=hw,
                        yes_book=books[yt], no_book=books[nt],
                        volume_usd=sf(ml_m.get("volumeNum", ml_m.get("volume")), 0.0),
                        fees_enabled=ml_m.get("feesEnabled"), fee_type=ml_m.get("feeType"),
                        game_start_ts=gs_ts, now_ts=now_ts,
                        uma_status=str(ml_m.get("umaResolutionStatus") or ""),
                        nav_usd=self.nav_usd, factor_headroom_usd=hr,
                    )
                    if c:
                        self._route_t7_candidate(
                            track_id=tid_8c, short_code="T8C", sig_prefix="BB_T8C", cand=c,
                            m=ml_m, eid=eid, yt=yt, nt=nt, books=books,
                            category="sports", now_ts=now_ts, game_start_ts=gs_ts, live_max_tte_days=5.0,
                        )
                    else:
                        self._bump_track_diag("T8C", "ml3w_no_edge")
                break

            # 2. Extended 2-Way Spreads & Totals (`Ligue 1` + `Europa League`)
            if k_ext:
                for sm in (pair.get("submarkets") or []):
                    mid = str(sm.get("id") or "").strip()
                    smt = str(sm.get("sportsMarketType") or "").strip().lower()
                    q_s = str(sm.get("question") or "").strip()
                    outs = [str(x).strip() for x in _parse_json_list_field(sm.get("outcomes"))]
                    yt, nt = extract_yes_no_tokens(sm)
                    if len(outs) != 2 or not mid or not yt or not nt or yt not in books or nt not in books:
                        continue
                    for kr in k_ext:
                        if not _kalshi_game_date_matches_ts(kr, gs_ts):
                            continue
                        kt0, kt1 = str(kr.get("team0") or ""), str(kr.get("team1") or "")
                        if kt0 and kt1:
                            gm = (
                                (team_label_matches(h_team, [kt0], allow_word_contains=True) and team_label_matches(a_team, [kt1], allow_word_contains=True))
                                or (team_label_matches(h_team, [kt1], allow_word_contains=True) and team_label_matches(a_team, [kt0], allow_word_contains=True))
                            )
                            if not gm:
                                continue
                        elif kr.get("kind") == "TOTAL":
                            continue
                        kb_s, ka_s = -1.0, -1.0
                        if smt == "totals" and kr.get("kind") == "TOTAL" and outs[0].lower() == "over":
                            mt = _T2B_TOTAL_Q_RE.search(q_s)
                            if mt and abs(sf(mt.group(1)) - sf(kr.get("ou_line"))) <= 0.02:
                                kb_s, ka_s = sf(kr["yes_bid"]), sf(kr["yes_ask"])
                        elif smt == "spreads" and kr.get("kind") == "SPREAD":
                            mo = _T2B_SPREAD_Q_RE.search(q_s)
                            fav_k = str(kr.get("fav_team") or "")
                            if (
                                mo
                                and abs(sf(mo.group(2)) - sf(kr.get("pm_line"))) <= 0.02
                                and team_label_matches(mo.group(1).strip(), [outs[0]], allow_word_contains=True)
                                and team_label_matches(outs[0], [fav_k], allow_word_contains=True)
                                and (team_label_matches(fav_k, [h_team], allow_word_contains=True) or team_label_matches(fav_k, [a_team], allow_word_contains=True))
                            ):
                                kb_s, ka_s = sf(kr["yes_bid"]), sf(kr["yes_ask"])
                        if not (0.04 <= kb_s < ka_s <= 0.96) or (ka_s - kb_s) > 0.055:
                            continue
                        matched_ext += 1
                        pf = 0.5 * (kb_s + ka_s)
                        hw = max(0.005, 0.25 * (ka_s - kb_s))
                        if str(sm.get("umaResolutionStatus") or "").strip().lower() != "disputed":
                            self._record_live_fair_prob(mid, pf, now_ts, tid_8c)
                        lg_e = str(kr.get("league") or "SOCCER").upper()
                        fkey = f"SOCCER:{lg_e}:{eid}"
                        hr = max(0.0, self.nav_usd * 0.10 - self._factor_exposure_usd(fkey))
                        c = evaluate_t8c_kalshi_eu_soccer_oracle(
                            sub_domain="EU_SOCCER_EXT_2WAY", league=lg_e,
                            date_tag=str(kr.get("game_date_ymd") or ""),
                            event_id=eid, market_id=mid, question=q_s,
                            kalshi_ticker=str(kr.get("ticker") or ""),
                            p_yes_fair=pf, uncertainty_half_width=hw,
                            yes_book=books[yt], no_book=books[nt],
                            volume_usd=sf(sm.get("volumeNum", sm.get("volume")), 0.0),
                            fees_enabled=sm.get("feesEnabled"), fee_type=sm.get("feeType"),
                            game_start_ts=gs_ts, now_ts=now_ts,
                            uma_status=str(sm.get("umaResolutionStatus") or ""),
                            nav_usd=self.nav_usd, factor_headroom_usd=hr,
                        )
                        if c:
                            self._route_t7_candidate(
                                track_id=tid_8c, short_code="T8C", sig_prefix="BB_T8C", cand=c,
                                m=sm, eid=str(sm.get("_event_id") or eid), yt=yt, nt=nt, books=books,
                                category="sports", now_ts=now_ts, game_start_ts=gs_ts, live_max_tte_days=5.0,
                            )
                        else:
                            self._bump_track_diag("T8C", "ext2w_no_edge")
                        break
        if k_3w and matched_3w == 0:
            self._bump_track_diag("T8C", "ml3w_unmatched")
        if k_ext and matched_ext == 0:
            self._bump_track_diag("T8C", "ext2w_unmatched")

    def _eval_t8d_tennis_tree_rv(
        self,
        *,
        tennis_events: Sequence[Mapping[str, Any]],
        books: Mapping[str, L2BookSnapshot],
        now_ts: float,
    ) -> None:
        tid_8d = "T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV"
        if not tennis_events or self._is_track_paused(tid_8d):
            return
        _hc_re = re.compile(r"(?:set\s+(?:handicap|spread)|handicap|spread)\s*:\s*(.+?)\s*\(([+-]?\d+(?:\.\d+)?)\)", re.IGNORECASE)
        _gs_re = re.compile(r"\b(?:australian\s+open|french\s+open|roland\s+garros|wimbledon|us\s+open)\b", re.IGNORECASE)
        _bo3_re = re.compile(r"\b(?:bo3|best\s+of\s+3|wta|women'?s?|ladies|challenger)\b", re.IGNORECASE)
        _bo5_re = re.compile(r"\b(?:bo5|best\s+of\s+5)\b", re.IGNORECASE)
        _bad_game_re = re.compile(r"\b(?:games?|aces?|breaks?|double\s+faults?|tiebreak|points?|exact\s+score)\b", re.IGNORECASE)

        for ev in tennis_events:
            if not isinstance(ev, Mapping):
                continue
            eid = str(ev.get("id") or "").strip()
            title = str(ev.get("title") or "")
            if not eid or "/" in title or "doubles" in title.lower():
                continue
            mkts = [m for m in (ev.get("markets") or []) if isinstance(m, Mapping)]
            ml_m = next((m for m in mkts if str(m.get("sportsMarketType") or "").strip().lower() == "moneyline"), None)
            if ml_m is None or len(mkts) < 2:
                continue
            ml_outs = [str(x).strip() for x in _parse_json_list_field(ml_m.get("outcomes"))]
            ml_yt, ml_nt = extract_yes_no_tokens(ml_m)
            if len(ml_outs) != 2 or "/" in ml_outs[0] or "/" in ml_outs[1] or not ml_yt or not ml_nt:
                continue
            if ml_yt not in books or ml_nt not in books:
                continue
            ml_yb, ml_nb = books[ml_yt], books[ml_nt]
            if not ml_yb.bids or not ml_yb.asks or not ml_nb.bids or not ml_nb.asks:
                continue
            ml_sp = max(ml_yb.spread, ml_nb.spread)
            if ml_sp > 0.055:
                continue
            gs_t = parse_game_start_ts(ml_m.get("gameStartTime") or ev.get("startTime") or ev.get("gameStartTime"))

            has_bo5_mkts = any(
                ("2.5" in str(x.get("question") or "") and ("handicap" in str(x.get("question") or "").lower() or "spread" in str(x.get("question") or "").lower()))
                or ("total sets" in str(x.get("question") or "").lower() and ("3.5" in str(x.get("question") or "") or "4.5" in str(x.get("question") or "")))
                for x in mkts
            )
            is_bo5 = bool(_bo5_re.search(title)) or has_bo5_mkts
            is_safe_bo3 = (not is_bo5) and not (bool(_gs_re.search(title)) and not bool(_bo3_re.search(title)))

            # Check authoritative UMA-resolved Set-1 winner (`P0-09`: NEVER closed alone!)
            set1_winner = ""
            for rm in list(ev.get("_resolved_set1_markets") or ()) + mkts:
                if not isinstance(rm, Mapping):
                    continue
                r_ql = str(rm.get("question") or "").lower()
                r_smt = str(rm.get("sportsMarketType") or "").strip().lower()
                if not (r_smt == "tennis_first_set_winner" or "set 1" in r_ql or "1st set" in r_ql):
                    continue
                if str(rm.get("umaResolutionStatus") or "").strip().lower() != "resolved":
                    continue
                r_outs = [str(x).strip() for x in _parse_json_list_field(rm.get("outcomes"))]
                r_pxs = [sf(x, -1.0) for x in _parse_json_list_field(rm.get("outcomePrices"))]
                if len(r_outs) == 2 and len(r_pxs) >= 2:
                    if r_pxs[0] >= 0.99 and r_pxs[1] <= 0.01:
                        set1_winner = r_outs[0]
                    elif r_pxs[1] >= 0.99 and r_pxs[0] <= 0.01:
                        set1_winner = r_outs[1]
                if set1_winner:
                    break

            is_prematch = (not bool(ev.get("_is_inplay", False))) and (gs_t > 0.0 and (gs_t - now_ts) >= 180.0)
            mode = ""
            anchor_p = -1.0
            anchor_idx = 0
            if is_prematch:
                if is_bo5:
                    mode = "PRE_BO5"
                    anchor_p = ml_yb.midpoint
                elif is_safe_bo3:
                    mode = "PRE_BO3"
                    anchor_p = ml_yb.midpoint
            elif set1_winner and is_safe_bo3:
                w0 = tennis_player_name_matches(set1_winner, ml_outs[0]) or team_label_matches(set1_winner, [ml_outs[0]])
                w1 = tennis_player_name_matches(set1_winner, ml_outs[1]) or team_label_matches(set1_winner, [ml_outs[1]])
                if w0 != w1:
                    mode = "POST_SET1_BO3"
                    anchor_idx = 0 if w0 else 1
                    anchor_p = ml_yb.midpoint if w0 else ml_nb.midpoint
            if not mode:
                continue

            anchor_player = ml_outs[anchor_idx]
            opp_player = ml_outs[1 - anchor_idx]
            fkey = f"TENNIS:TREE:{eid}"
            for sm in mkts:
                if sm is ml_m:
                    continue
                smid = str(sm.get("id") or "").strip()
                smt = str(sm.get("sportsMarketType") or "").strip().lower()
                q = str(sm.get("question") or "").strip()
                ql = q.lower()
                if not smid or _bad_game_re.search(q):
                    continue
                outs = [str(x).strip() for x in _parse_json_list_field(sm.get("outcomes"))]
                syt, snt = extract_yes_no_tokens(sm)
                if len(outs) != 2 or not syt or not snt or syt not in books or snt not in books:
                    continue

                mkind = ""
                flip_for_o0 = False
                if (smt == "tennis_set_handicap" or ("set" in ql and ("handicap" in ql or "spread" in ql))):
                    mh = _hc_re.search(q)
                    if mh:
                        tm_h, ln_h = mh.group(1).strip(), sf(mh.group(2), 0.0)
                        if abs(ln_h) in (1.5, 2.5):
                            q_o0 = tennis_player_name_matches(tm_h, outs[0]) or team_label_matches(tm_h, [outs[0]])
                            q_o1 = tennis_player_name_matches(tm_h, outs[1]) or team_label_matches(tm_h, [outs[1]])
                            if q_o0 != q_o1:
                                o0_ln = ln_h if q_o0 else -ln_h
                                o0_is_a = tennis_player_name_matches(outs[0], anchor_player) or team_label_matches(outs[0], [anchor_player])
                                o0_is_b = tennis_player_name_matches(outs[0], opp_player) or team_label_matches(outs[0], [opp_player])
                                if o0_is_a != o0_is_b:
                                    a_ln = o0_ln if o0_is_a else -o0_ln
                                    flip_for_o0 = bool(o0_is_b)
                                    if abs(a_ln - (-1.5)) < 1e-6:
                                        mkind = "HC_A_M15"
                                    elif abs(a_ln - 1.5) < 1e-6:
                                        mkind = "HC_A_P15"
                                    elif abs(a_ln - (-2.5)) < 1e-6 and mode == "PRE_BO5":
                                        mkind = "HC_A_M25"
                                    elif abs(a_ln - 2.5) < 1e-6 and mode == "PRE_BO5":
                                        mkind = "HC_A_P25"
                elif (smt == "tennis_set_totals" or "total sets" in ql) and outs[0].lower() == "over" and outs[1].lower() == "under":
                    if mode == "POST_SET1_BO3" and "2.5" in ql:
                        mkind = "OVER_25"
                    elif mode == "PRE_BO5" and "3.5" in ql:
                        mkind = "OVER_35"
                    elif mode == "PRE_BO5" and "4.5" in ql:
                        mkind = "OVER_45"
                elif mode == "PRE_BO5" and (smt == "tennis_first_set_winner" or "set 1" in ql or "1st set" in ql):
                    o0_is_a = tennis_player_name_matches(outs[0], anchor_player) or team_label_matches(outs[0], [anchor_player])
                    o0_is_b = tennis_player_name_matches(outs[0], opp_player) or team_label_matches(outs[0], [opp_player])
                    if o0_is_a != o0_is_b:
                        mkind = "SET1_A"
                        flip_for_o0 = bool(o0_is_b)
                elif mode == "POST_SET1_BO3" and ("set 2" in ql or "2nd set" in ql) and outs[0].lower() not in ("yes", "no", "over", "under"):
                    o0_is_a = tennis_player_name_matches(outs[0], anchor_player) or team_label_matches(outs[0], [anchor_player])
                    o0_is_b = tennis_player_name_matches(outs[0], opp_player) or team_label_matches(outs[0], [opp_player])
                    if o0_is_a != o0_is_b:
                        mkind = "SET2_W"
                        flip_for_o0 = bool(o0_is_b)

                if not mkind:
                    continue
                p_raw = compute_tennis_tree_fair_prob(mode=mode, market_kind=mkind, p_ml_anchor=anchor_p)
                if p_raw is None or not (0.04 <= p_raw <= 0.96):
                    continue
                # If outcomes[0] is the OPPONENT (e.g., B +1.5 = NOT(A -1.5)), evaluate with swapped book & map back
                p_o0_fair = (1.0 - p_raw) if flip_for_o0 else p_raw
                if str(sm.get("umaResolutionStatus") or "").strip().lower() != "disputed":
                    self._record_live_fair_prob(smid, p_o0_fair, now_ts, tid_8d)
                hr = max(0.0, self.nav_usd * 0.10 - self._factor_exposure_usd(fkey))
                c = evaluate_t8d_tennis_tree_rv(
                    mode=mode, market_kind=mkind, event_id=eid, market_id=smid, question=q,
                    p_ml_anchor=anchor_p, ml_spread=ml_sp,
                    yes_book=books[snt] if flip_for_o0 else books[syt],
                    no_book=books[syt] if flip_for_o0 else books[snt],
                    volume_usd=sf(sm.get("volumeNum", sm.get("volume")), 0.0),
                    fees_enabled=sm.get("feesEnabled"), fee_type=sm.get("feeType"),
                    game_start_ts=0.0 if mode == "POST_SET1_BO3" else gs_t,
                    now_ts=now_ts, uma_status=str(sm.get("umaResolutionStatus") or ""),
                    nav_usd=self.nav_usd, factor_headroom_usd=hr,
                )
                if c:
                    if flip_for_o0:
                        c = dict(c)
                        c["side"] = "NO" if c["side"] == "YES" else "YES"
                        c["p_yes_fair"] = round(p_o0_fair, 5)
                    self._route_t7_candidate(
                        track_id=tid_8d, short_code="T8D", sig_prefix="BB_T8D", cand=c,
                        m=sm, eid=eid, yt=syt, nt=snt, books=books,
                        category="sports", now_ts=now_ts,
                        game_start_ts=0.0 if mode == "POST_SET1_BO3" else gs_t,
                        allow_inplay=(mode == "POST_SET1_BO3"),
                        live_max_tte_days=3.0,
                    )
                else:
                    self._bump_track_diag("T8D", f"{mode.lower()}_no_edge")

    # -----------------------------------------------------------------------
    # PCL-095 Wave-8 High-ROI Uncorrelated Shadow Evaluators (`T9J`, `T9K`, `T9L`, `T9E`)
    # -----------------------------------------------------------------------

    def _eval_t9j_equity_commodity_skew(
        self,
        *,
        equity_pool: Sequence[Mapping[str, Any]],
        equity_vol_snap: Mapping[str, Mapping[str, Any]],
        yahoo_vol_indices: Mapping[str, float],
        books: Mapping[str, L2BookSnapshot],
        now_ts: float,
        fair_prob_only: bool = False,
    ) -> None:
        tid_9j = "T9J_EQUITY_COMMODITY_MIDRANGE_SKEW_RV"
        if not equity_vol_snap and not yahoo_vol_indices:
            return
        _t9j_paused = self._is_track_paused(tid_9j) or bool(fair_prob_only)
        _live_open_mids_9j, _ = self._load_live_open_market_and_token_ids()
        if _t9j_paused and not _live_open_mids_9j:
            return
        vix = sf((yahoo_vol_indices or {}).get("VIX"), 0.0) / 100.0
        vxn = sf((yahoo_vol_indices or {}).get("VXN"), 0.0) / 100.0
        gvz = sf((yahoo_vol_indices or {}).get("GVZ"), 0.0) / 100.0
        ovx = sf((yahoo_vol_indices or {}).get("OVX"), 0.0) / 100.0
        skew_idx = sf((yahoo_vol_indices or {}).get("SKEW"), 100.0)
        eq_g1 = skew_index_to_gamma1(skew_idx)
        seen: Set[str] = set()
        for m in equity_pool or ():
            if not isinstance(m, Mapping):
                continue
            mid = str(m.get("id") or "")
            if not mid or mid in seen or mid in FROZEN_KMIA_MARKET_IDS:
                continue
            seen.add(mid)
            q = str(m.get("question") or "")
            parsed = parse_equity_commodity_question(q)
            if parsed is None:
                continue
            ticker, strike, strike_hi, direction, is_exp = parsed
            if not is_exp:
                self._bump_track_diag("T9J", "not_expiry_digital")
                continue
            es = (equity_vol_snap or {}).get(ticker)
            if not isinstance(es, Mapping):
                self._bump_track_diag("T9J", "no_spot")
                continue
            spot = sf(es.get("spot"), 0.0)
            rv_vol = sf(es.get("vol_annual"), 0.0)
            if spot <= 0.0:
                continue
            tu = str(ticker or "").upper()
            if tu in ("SPY", "SPX", "^GSPC"):
                fb, iv_use, g1_use = "EQUITY_INDEX", (vix if vix >= 0.06 else rv_vol), eq_g1
            elif tu in ("QQQ", "NDX", "^NDX", "^IXIC"):
                fb, iv_use, g1_use = "EQUITY_INDEX", (vxn if vxn >= 0.08 else max(rv_vol, vix)), eq_g1
            elif tu in ("GLD", "GC", "XAU", "GC=F"):
                fb, iv_use, g1_use = "GOLD_COMMODITY", (gvz if gvz >= 0.06 else rv_vol), 0.0
            elif tu in ("SLV", "SI", "XAG", "SI=F"):
                fb, iv_use, g1_use = "SILVER_COMMODITY", max(rv_vol, 1.35 * gvz if gvz > 0.0 else 0.0), 0.0
            elif tu in ("USO", "CL", "WTI", "CL=F", "BZ"):
                fb, iv_use, g1_use = "OIL_COMMODITY", (ovx if ovx >= 0.10 else rv_vol), -0.15
            else:
                fb, iv_use, g1_use = "SINGLE_STOCK", max(rv_vol, vxn if vxn > 0.0 else vix), 0.5 * eq_g1
            if not (0.05 <= iv_use <= 3.0):
                self._bump_track_diag("T9J", "bad_iv")
                continue
            yt, nt = extract_yes_no_tokens(m)
            end_ts = parse_iso_ts(m.get("endDate"))
            tte_d = (end_ts - now_ts) / 86400.0
            _is_live_open_9j = bool(mid in _live_open_mids_9j)
            _has_books_9j = bool(yt and nt and yt in books and nt in books)
            # PCL-105: Mirror PCL-104 T4C continuity — keep recording Cornish-Fisher fair probs for held
            # live open positions even when inside T-12h (`0.005 <= tte_d < 0.5`), missing L2 books, or
            # track paused, while strictly returning before entry evaluation (0 sub-12h/paused entries).
            _open_fp_only_9j = bool(
                _is_live_open_9j
                and (0.005 <= tte_d <= 14.0)
                and (_t9j_paused or tte_d < 0.5 or not _has_books_9j)
            )
            if not _open_fp_only_9j:
                if _t9j_paused:
                    continue
                if not _has_books_9j:
                    self._bump_track_diag("T9J", "missing_book")
                    continue
                if not (0.5 <= tte_d <= 14.0):
                    self._bump_track_diag("T9J", "tte_out")
                    continue
            p_abv = cornish_fisher_digital_above_prob(
                spot=spot, strike=strike, iv_annual=iv_use, tte_days=tte_d,
                skew_gamma1=g1_use, excess_kurt_gamma2=0.25,
            )
            if p_abv is not None and str(m.get("umaResolutionStatus") or "").strip().lower() != "disputed":
                if strike_hi is not None and strike_hi > strike:
                    p_hi = cornish_fisher_digital_above_prob(
                        spot=spot, strike=strike_hi, iv_annual=iv_use, tte_days=tte_d,
                        skew_gamma1=g1_use, excess_kurt_gamma2=0.25,
                    )
                    if p_hi is not None:
                        self._record_live_fair_prob(mid, max(0.001, min(0.999, p_abv - p_hi)), now_ts, tid_9j)
                else:
                    p_rec = max(0.001, min(0.999, (1.0 - p_abv) if str(direction).upper() == "DOWN" else p_abv))
                    self._record_live_fair_prob(mid, p_rec, now_ts, tid_9j)
            if _open_fp_only_9j:
                continue
            eid = str(m.get("_event_id") or mid)
            d_tag = _crypto_event_date_ymd(q, m.get("endDate"), end_ts, now_ts) or eid
            fk = f"MACRO_{fb}:{tu}"
            hr = max(0.0, self.nav_usd * 0.12 - self._factor_exposure_usd(fk))
            c = evaluate_t9j_equity_commodity_midrange_skew_rv(
                asset=tu, factor_bucket=fb, event_id=eid, market_id=mid, question=q,
                expiry_date_tag=d_tag, spot=spot, strike=strike, strike_hi=strike_hi,
                iv_annual=iv_use, tte_days=tte_d, direction=direction,
                yes_book=books[yt], no_book=books[nt],
                volume_usd=sf(m.get("volumeNum", m.get("volume")), 0.0),
                fees_enabled=m.get("feesEnabled"), fee_type=m.get("feeType"),
                skew_gamma1=g1_use, excess_kurt_gamma2=0.25, is_expiry_digital=True,
                now_ts=now_ts, uma_status=str(m.get("umaResolutionStatus") or ""),
                nav_usd=self.nav_usd, factor_headroom_usd=hr,
            )
            if c:
                self._route_t7_candidate(
                    track_id=tid_9j, short_code="T9J", sig_prefix="BB_T9J", cand=c,
                    m=m, eid=eid, yt=yt, nt=nt, books=books, category="finance",
                    now_ts=now_ts, live_max_tte_days=14.0,
                )
            else:
                self._bump_track_diag("T9J", "no_edge_or_band")

    def _eval_t9k_multi_venue_crypto_smile(
        self,
        *,
        crypto_pool: Sequence[Mapping[str, Any]],
        deribit_snap: Mapping[str, Mapping[str, Any]],
        multi_venue_opt_snap: Mapping[str, Mapping[str, Mapping[str, Any]]],
        books: Mapping[str, L2BookSnapshot],
        now_ts: float,
        fair_prob_only: bool = False,
    ) -> None:
        tid_9k = "T9K_MULTI_VENUE_CRYPTO_SMILE_CONSENSUS"
        _t9k_paused = self._is_track_paused(tid_9k) or bool(fair_prob_only)
        _live_open_mids_9k, _ = self._load_live_open_market_and_token_ids()
        if _t9k_paused and not _live_open_mids_9k:
            return
        okx_map = (multi_venue_opt_snap or {}).get("OKX") or {}
        bybit_map = (multi_venue_opt_snap or {}).get("BYBIT") or {}
        if not deribit_snap and not okx_map and not bybit_map:
            return
        seen: Set[str] = set()
        for m in crypto_pool or ():
            if not isinstance(m, Mapping):
                continue
            mid = str(m.get("id") or "")
            if not mid or mid in seen or mid in FROZEN_KMIA_MARKET_IDS:
                continue
            seen.add(mid)
            _is_live_open_9k = bool(mid in _live_open_mids_9k)
            if _t9k_paused and not _is_live_open_9k:
                continue
            q = str(m.get("question") or "")
            parsed = _parse_deribit_crypto_market(q)
            if parsed is None or not parsed[4]:
                continue
            asset, strike, strike_hi, direction, _ = parsed
            yt, nt = extract_yes_no_tokens(m)
            _has_books_9k = bool(yt and nt and yt in books and nt in books)
            end_ts = parse_iso_ts(m.get("endDate"))
            tte_d = (end_ts - now_ts) / 86400.0
            yb = books[yt] if _has_books_9k else None
            _mid_in_band_9k = bool(yb is not None and yb.bids and yb.asks and (0.18 <= yb.midpoint <= 0.85))
            _open_fp_only_9k = bool(
                _is_live_open_9k
                and (0.005 <= tte_d <= 14.0)
                and (_t9k_paused or tte_d < 0.5 or not _has_books_9k or not _mid_in_band_9k)
            )
            if not _open_fp_only_9k:
                if _t9k_paused or not _has_books_9k or not (0.5 <= tte_d <= 14.0) or not _mid_in_band_9k:
                    continue
            venue_probs: Dict[str, float] = {}
            for vname, vsnap in (
                ("DERIBIT", (deribit_snap or {}).get(asset)),
                ("OKX", okx_map.get(asset)),
                ("BYBIT", bybit_map.get(asset)),
            ):
                if not isinstance(vsnap, Mapping):
                    continue
                vspot = sf(vsnap.get("spot"), 0.0)
                if vspot <= 0.0:
                    continue
                if strike_hi is not None and strike_hi > strike:
                    iv1, ds1, lo1, hi1, dk1 = lookup_deribit_iv_and_skew(vsnap, strike, tte_d)
                    iv2, ds2, lo2, hi2, dk2 = lookup_deribit_iv_and_skew(vsnap, strike_hi, tte_d)
                    if iv1 is None or iv2 is None:
                        continue
                    p1 = _bl_digital_above_from_smile(spot=vspot, strike=strike, tte_days=tte_d, iv_annual=iv1, d_sigma_dk=ds1, iv_lo=lo1, iv_hi=hi1, dk_usd=dk1)
                    p2 = _bl_digital_above_from_smile(spot=vspot, strike=strike_hi, tte_days=tte_d, iv_annual=iv2, d_sigma_dk=ds2, iv_lo=lo2, iv_hi=hi2, dk_usd=dk2)
                    if p1 is not None and p2 is not None:
                        venue_probs[vname] = max(0.005, min(0.995, p1 - p2))
                else:
                    iv1, ds1, lo1, hi1, dk1 = lookup_deribit_iv_and_skew(vsnap, strike, tte_d)
                    if iv1 is None:
                        continue
                    p_abv = _bl_digital_above_from_smile(spot=vspot, strike=strike, tte_days=tte_d, iv_annual=iv1, d_sigma_dk=ds1, iv_lo=lo1, iv_hi=hi1, dk_usd=dk1)
                    if p_abv is not None:
                        venue_probs[vname] = (1.0 - p_abv) if str(direction).upper() == "DOWN" else p_abv
            min_v = 2
            if asset == "TRX" and "DERIBIT" in venue_probs:
                d_opts = ((deribit_snap or {}).get("TRX") or {}).get("options") or ()
                n_strad = sum(
                    1 for t_o, k_o, _ in d_opts
                    if (0.5 * strike <= sf(k_o, 0.0) <= 1.5 * strike) and abs(sf(t_o, 0.0) - tte_d) <= max(3.0, 0.5 * tte_d)
                )
                if n_strad >= 3:
                    min_v = 1
            cons = compute_multi_venue_bl_consensus(venue_probs, min_venues=min_v, max_dispersion=0.08)
            if cons is None:
                self._bump_track_diag("T9K", "insufficient_venues_or_disp")
                continue
            if str(m.get("umaResolutionStatus") or "").strip().lower() != "disputed":
                self._record_live_fair_prob(mid, cons["p_median"], now_ts, tid_9k)
            if _open_fp_only_9k:
                continue
            eid = str(m.get("_event_id") or mid)
            d_tag = _crypto_event_date_ymd(q, m.get("endDate"), end_ts, now_ts) or eid
            fk = f"MVSMILE:{asset}"
            hr = max(0.0, self.nav_usd * 0.12 - self._factor_exposure_usd(fk))
            c = evaluate_t9k_multi_venue_crypto_smile_consensus(
                asset=asset, event_id=eid, market_id=mid, question=q,
                expiry_date_tag=d_tag, tte_days=tte_d, probs_by_venue=venue_probs,
                yes_book=yb, no_book=books[nt],
                volume_usd=sf(m.get("volumeNum", m.get("volume")), 0.0),
                fees_enabled=m.get("feesEnabled"), fee_type=m.get("feeType"),
                min_venues=min_v, max_dispersion=0.08,
                uma_status=str(m.get("umaResolutionStatus") or ""),
                nav_usd=self.nav_usd, factor_headroom_usd=hr,
            )
            if c:
                self._route_t7_candidate(
                    track_id=tid_9k, short_code="T9K", sig_prefix="BB_T9K", cand=c,
                    m=m, eid=eid, yt=yt, nt=nt, books=books, category="crypto",
                    now_ts=now_ts, live_max_tte_days=14.0,
                )
            else:
                self._bump_track_diag("T9K", "no_edge")

    def _eval_t9l_sibling_snapback(
        self,
        *,
        events: Sequence[Mapping[str, Any]],
        books: Mapping[str, L2BookSnapshot],
        now_ts: float,
    ) -> None:
        tid_9l = "T9L_SIBLING_VALIDATED_LIQUIDITY_SNAPBACK"
        if self._is_track_paused(tid_9l):
            return
        hist = getattr(self, "_snapback_mid_hist", None)
        if not isinstance(hist, dict):
            hist = {}
            self._snapback_mid_hist = hist
        # Prune stale entries (> 2h) and keep strictly bounded `<= 2,500` entries for swapless RSS safety
        if len(hist) > 2200:
            cutoff = float(now_ts) - 7200.0
            hist = {k: v for k, v in hist.items() if sf(v[0], 0.0) >= cutoff}
            if len(hist) > 2500:
                newest_items = sorted(hist.items(), key=lambda kv: -kv[1][0])[:2500]
                hist = dict(newest_items)
            self._snapback_mid_hist = hist

        hour_tag = datetime.fromtimestamp(float(now_ts), tz=timezone.utc).strftime("%Y%m%dT%H")
        seen_ev: Set[str] = set()
        for ev in events or ():
            if not isinstance(ev, Mapping):
                continue
            eid = str(ev.get("id") or "")
            if not eid or eid in seen_ev:
                continue
            seen_ev.add(eid)
            mkts = ev.get("markets") or []
            if len(mkts) < 3:
                continue
            # Collect current mids + prior valid baselines (`60s <= dt <= 3600s`)
            ev_rows: List[Tuple[Mapping[str, Any], str, str, str, float, float, Optional[Tuple[float, float, float]]]] = []
            for m in mkts:
                if not isinstance(m, Mapping):
                    continue
                mid = str(m.get("id") or "")
                if not mid or mid in FROZEN_KMIA_MARKET_IDS:
                    continue
                yt, nt = extract_yes_no_tokens(m)
                if not yt or not nt or yt not in books or nt not in books:
                    continue
                yb = books[yt]
                if not yb.bids or not yb.asks:
                    continue
                m_now = yb.midpoint
                v_now = sf(m.get("volumeNum", m.get("volume")), 0.0)
                prev = hist.get(mid)
                if prev is None:
                    hist[mid] = (now_ts, m_now, v_now)
                    ev_rows.append((m, mid, yt, nt, m_now, v_now, None))
                else:
                    dt = now_ts - prev[0]
                    if dt > 3600.0 or dt < 0.0:
                        hist[mid] = (now_ts, m_now, v_now)
                        ev_rows.append((m, mid, yt, nt, m_now, v_now, None))
                    elif dt >= 60.0:
                        ev_rows.append((m, mid, yt, nt, m_now, v_now, prev))
                    else:
                        ev_rows.append((m, mid, yt, nt, m_now, v_now, None))

            # Evaluate shocks validated by `>= 2` flat event siblings
            for idx_i, (m, mid, yt, nt, m_now, v_now, prev) in enumerate(ev_rows):
                if prev is None:
                    continue
                dp = m_now - prev[1]
                if abs(dp) >= 0.08:
                    sib_moves: List[float] = []
                    for idx_j, (_mj, _midj, _ytj, _ntj, m_nj, _vnj, prev_j) in enumerate(ev_rows):
                        if idx_j == idx_i or prev_j is None:
                            continue
                        sib_moves.append(abs(m_nj - prev_j[1]))
                    end_ts = parse_iso_ts(m.get("endDate"))
                    tte_h = ((end_ts - now_ts) / 3600.0) if end_ts > 0.0 else 48.0
                    v_delta = max(0.0, v_now - prev[2])
                    v_24h = sf(m.get("volume24hr", m.get("volume24Hr", v_now)), 0.0)
                    fk = f"MICRO_SNAP:{eid}"
                    hr = max(0.0, self.nav_usd * 0.10 - self._factor_exposure_usd(fk))
                    c = evaluate_t9l_sibling_validated_liquidity_snapback(
                        event_id=eid, market_id=mid, question=str(m.get("question") or ""),
                        hour_tag=hour_tag, mid_prev=prev[1], mid_now=m_now,
                        sibling_abs_moves=sib_moves, yes_book=books[yt], no_book=books[nt],
                        volume_delta_usd=v_delta, volume_24h_usd=v_24h, tte_hours=tte_h,
                        fees_enabled=m.get("feesEnabled"), fee_type=m.get("feeType"),
                        uma_status=str(m.get("umaResolutionStatus") or ""),
                        nav_usd=self.nav_usd, factor_headroom_usd=hr,
                    )
                    if c:
                        self._record_live_fair_prob(mid, sf(c.get("p_yes_fair"), m_now), now_ts, tid_9l)
                        self._route_t7_candidate(
                            track_id=tid_9l, short_code="T9L", sig_prefix="BB_T9L", cand=c,
                            m=m, eid=eid, yt=yt, nt=nt, books=books, category="politics",
                            now_ts=now_ts, live_max_tte_days=35.0,
                        )
                    else:
                        self._bump_track_diag("T9L", "shock_vetoed_or_no_edge")
                elif (now_ts - prev[0]) >= 900.0 and abs(dp) < 0.04:
                    # Slide anchor gently during calm tape while holding anchor steady across active shocks
                    hist[mid] = (now_ts, m_now, v_now)

    def _eval_t9e_kalshi_movies_tech_ndx(
        self,
        *,
        kalshi_wave8_snap: Mapping[str, Sequence[Mapping[str, Any]]],
        movie_events: Sequence[Mapping[str, Any]],
        equity_pool: Sequence[Mapping[str, Any]],
        top_ev_mkts: Sequence[Mapping[str, Any]],
        books: Mapping[str, L2BookSnapshot],
        now_ts: float,
    ) -> None:
        tid_9e = "T9E_KALSHI_MOVIES_TECH_NDX_ORACLE"
        if self._is_track_paused(tid_9e) or not kalshi_wave8_snap:
            return
        rt_rows = list(kalshi_wave8_snap.get("rt_score") or ())
        ndx_rows = list(kalshi_wave8_snap.get("ndx_close") or ())
        tsla_rows = list(kalshi_wave8_snap.get("tsla_deliv") or ())
        if not rt_rows and not ndx_rows and not tsla_rows:
            return

        def _norm_t(s: str) -> str:
            t = re.sub(r"[^a-z0-9\s]+", " ", str(s or "").lower())
            return " ".join(w for w in t.split() if w and w not in ("the", "a", "an", "rotten", "tomatoes", "score", "will", "be", "have", "movie", "film"))

        # 1. `KXRT` Rotten Tomatoes Tomatometer
        if rt_rows:
            movie_mkts: List[Mapping[str, Any]] = []
            for ev in movie_events or ():
                _eid = str(ev.get("id") or "")
                for mm in (ev.get("markets") or []):
                    if isinstance(mm, Mapping):
                        mc = dict(mm) if "_event_id" not in mm else mm
                        if isinstance(mc, dict) and _eid:
                            mc["_event_id"] = _eid
                        movie_mkts.append(mc)
            movie_mkts.extend(top_ev_mkts)
            seen_rt: Set[str] = set()
            _rt_pct_re = re.compile(r"\b(?:above|over|more\s+than|at\s+least|below|under|less\s+than)\s+(\d{1,3})(?:\s*%|\b)", re.IGNORECASE)
            for m in movie_mkts:
                mid = str(m.get("id") or "")
                if not mid or mid in seen_rt or mid in FROZEN_KMIA_MARKET_IDS:
                    continue
                q = str(m.get("question") or "")
                ql = q.lower()
                if "rotten tomatoes" not in ql and "tomatometer" not in ql:
                    continue
                if any(w in ql for w in ("audience", "popcornmeter", "top critics", "between")):
                    continue
                seen_rt.add(mid)
                mp = _rt_pct_re.search(q)
                if not mp:
                    continue
                k_pm = float(int(mp.group(1)))
                is_bel = any(w in mp.group(0).lower() for w in ("below", "under", "less than"))
                qn = _norm_t(q)
                yt, nt = extract_yes_no_tokens(m)
                if not yt or not nt or yt not in books or nt not in books:
                    continue
                end_ts = parse_iso_ts(m.get("endDate"))
                tte_d = (end_ts - now_ts) / 86400.0 if end_ts > now_ts else 0.0
                if not (0.05 <= tte_d <= 45.0):
                    continue
                for kr in rt_rows:
                    if abs(sf(kr.get("strike"), -1.0) - k_pm) > 0.01:
                        continue
                    k_stem = _norm_t(str(kr.get("title") or "").split("Rotten Tomatoes")[0])
                    if len(k_stem) < 4 or f" {k_stem} " not in f" {qn} ":
                        continue
                    k_bel = str(kr.get("direction") or "ABOVE").upper() == "BELOW"
                    kb, ka = sf(kr.get("yes_bid"), -1.0), sf(kr.get("yes_ask"), -1.0)
                    if is_bel != k_bel:
                        kb, ka = round(1.0 - ka, 4), round(1.0 - kb, 4)
                    if not (0.04 <= kb < ka <= 0.96):
                        continue
                    self._record_live_fair_prob(mid, 0.5 * (kb + ka), now_ts, tid_9e)
                    eid = str(m.get("_event_id") or mid)
                    hr = max(0.0, self.nav_usd * 0.10 - self._factor_exposure_usd(f"KW8_RT_SCORE:{eid}"))
                    c = evaluate_t9e_kalshi_movies_tech_ndx_oracle(
                        sub_domain="RT_SCORE", date_tag=str(kr.get("date_ymd") or eid),
                        event_id=eid, market_id=mid, question=q,
                        kalshi_ticker=str(kr.get("ticker") or ""),
                        kalshi_yes_bid=kb, kalshi_yes_ask=ka,
                        yes_book=books[yt], no_book=books[nt],
                        volume_usd=sf(m.get("volumeNum", m.get("volume")), 0.0),
                        tte_days=tte_d, fees_enabled=m.get("feesEnabled"), fee_type=m.get("feeType"),
                        uma_status=str(m.get("umaResolutionStatus") or ""),
                        nav_usd=self.nav_usd, factor_headroom_usd=hr,
                    )
                    if c:
                        self._route_t7_candidate(
                            track_id=tid_9e, short_code="T9E", sig_prefix="BB_T9E", cand=c,
                            m=m, eid=eid, yt=yt, nt=nt, books=books, category="culture",
                            now_ts=now_ts, live_max_tte_days=45.0,
                        )
                    else:
                        self._bump_track_diag("T9E", "rt_no_edge")
                    break

        # 2. `KXNASDAQ100` 4pm ET close digitals & `KXTSLA` quarterly deliveries (`TTE <= 45d`)
        eq_all = list(equity_pool or ()) + list(top_ev_mkts or ())
        if ndx_rows:
            seen_n: Set[str] = set()
            for m in eq_all:
                mid = str(m.get("id") or "")
                if not mid or mid in seen_n or mid in FROZEN_KMIA_MARKET_IDS:
                    continue
                q = str(m.get("question") or "")
                ql = q.lower()
                if "nasdaq 100" not in ql and "nasdaq-100" not in ql and "ndx" not in ql:
                    continue
                parsed = parse_equity_commodity_question(q)
                if parsed is None or not parsed[4] or parsed[2] is not None:
                    continue
                seen_n.add(mid)
                _tk, k_pm, _, d_pm, _ = parsed
                yt, nt = extract_yes_no_tokens(m)
                if not yt or not nt or yt not in books or nt not in books:
                    continue
                end_ts = parse_iso_ts(m.get("endDate"))
                tte_d = (end_ts - now_ts) / 86400.0 if end_ts > now_ts else 0.0
                if not (0.05 <= tte_d <= 14.5):
                    continue
                pm_ymd = _crypto_event_date_ymd(q, m.get("endDate"), end_ts, now_ts)
                for kr in ndx_rows:
                    if kr.get("date_ymd") and pm_ymd and kr["date_ymd"] != pm_ymd:
                        continue
                    k_kal = sf(kr.get("strike"), -1.0)
                    if k_kal <= 0.0 or abs(k_kal - k_pm) / max(1.0, k_pm) > 0.0015:
                        continue
                    kb, ka = sf(kr.get("yes_bid"), -1.0), sf(kr.get("yes_ask"), -1.0)
                    k_dn = str(kr.get("direction") or "ABOVE").upper() == "BELOW"
                    p_dn = str(d_pm).upper() == "DOWN"
                    if k_dn != p_dn:
                        kb, ka = round(1.0 - ka, 4), round(1.0 - kb, 4)
                    if not (0.04 <= kb < ka <= 0.96):
                        continue
                    self._record_live_fair_prob(mid, 0.5 * (kb + ka), now_ts, tid_9e)
                    eid = str(m.get("_event_id") or mid)
                    hr = max(0.0, self.nav_usd * 0.10 - self._factor_exposure_usd(f"KW8_NDX_CLOSE:{eid}"))
                    c = evaluate_t9e_kalshi_movies_tech_ndx_oracle(
                        sub_domain="NDX_CLOSE", date_tag=pm_ymd or eid,
                        event_id=eid, market_id=mid, question=q,
                        kalshi_ticker=str(kr.get("ticker") or ""),
                        kalshi_yes_bid=kb, kalshi_yes_ask=ka,
                        yes_book=books[yt], no_book=books[nt],
                        volume_usd=sf(m.get("volumeNum", m.get("volume")), 0.0),
                        tte_days=tte_d, fees_enabled=m.get("feesEnabled"), fee_type=m.get("feeType"),
                        uma_status=str(m.get("umaResolutionStatus") or ""),
                        nav_usd=self.nav_usd, factor_headroom_usd=hr,
                    )
                    if c:
                        self._route_t7_candidate(
                            track_id=tid_9e, short_code="T9E", sig_prefix="BB_T9E", cand=c,
                            m=m, eid=eid, yt=yt, nt=nt, books=books, category="finance",
                            now_ts=now_ts, live_max_tte_days=14.5,
                        )
                    else:
                        self._bump_track_diag("T9E", "ndx_no_edge")
                    break

        if tsla_rows:
            _qtr_re = re.compile(r"\b(q[1-4])\s*(20\d{2})\b", re.IGNORECASE)
            _del_re = re.compile(r"\b(?:above|over|more\s+than|at\s+least|below|under|less\s+than)\s+([0-9][0-9,]*(?:\.[0-9]+)?)\s*(k)?\b", re.IGNORECASE)
            seen_t: Set[str] = set()
            for m in eq_all:
                mid = str(m.get("id") or "")
                if not mid or mid in seen_t or mid in FROZEN_KMIA_MARKET_IDS:
                    continue
                q = str(m.get("question") or "")
                ql = q.lower()
                if "tesla" not in ql or "deliver" not in ql or "between" in ql:
                    continue
                qm = _qtr_re.search(q)
                dm = _del_re.search(q)
                if not qm or not dm:
                    continue
                seen_t.add(mid)
                pm_qtr = (qm.group(1).upper(), qm.group(2))
                k_pm = sf(dm.group(1).replace(",", ""), 0.0) * (1000.0 if dm.group(2) else 1.0)
                if k_pm < 50_000.0:
                    continue
                p_bel = any(w in dm.group(0).lower() for w in ("below", "under", "less than"))
                yt, nt = extract_yes_no_tokens(m)
                if not yt or not nt or yt not in books or nt not in books:
                    continue
                end_ts = parse_iso_ts(m.get("endDate"))
                tte_d = (end_ts - now_ts) / 86400.0 if end_ts > now_ts else 0.0
                if not (0.05 <= tte_d <= 45.0):
                    continue
                for kr in tsla_rows:
                    kqm = _qtr_re.search(str(kr.get("title") or ""))
                    if not kqm or (kqm.group(1).upper(), kqm.group(2)) != pm_qtr:
                        continue
                    k_kal = sf(kr.get("strike"), 0.0)
                    if k_kal <= 0.0 or abs(k_kal - k_pm) / max(1.0, k_pm) > 0.005:
                        continue
                    kb, ka = sf(kr.get("yes_bid"), -1.0), sf(kr.get("yes_ask"), -1.0)
                    k_bel = str(kr.get("direction") or "ABOVE").upper() == "BELOW"
                    if k_bel != p_bel:
                        kb, ka = round(1.0 - ka, 4), round(1.0 - kb, 4)
                    if not (0.04 <= kb < ka <= 0.96):
                        continue
                    self._record_live_fair_prob(mid, 0.5 * (kb + ka), now_ts, tid_9e)
                    eid = str(m.get("_event_id") or mid)
                    hr = max(0.0, self.nav_usd * 0.10 - self._factor_exposure_usd(f"KW8_TSLA_DELIV:{eid}"))
                    c = evaluate_t9e_kalshi_movies_tech_ndx_oracle(
                        sub_domain="TSLA_DELIV", date_tag=f"{pm_qtr[1]}_{pm_qtr[0]}",
                        event_id=eid, market_id=mid, question=q,
                        kalshi_ticker=str(kr.get("ticker") or ""),
                        kalshi_yes_bid=kb, kalshi_yes_ask=ka,
                        yes_book=books[yt], no_book=books[nt],
                        volume_usd=sf(m.get("volumeNum", m.get("volume")), 0.0),
                        tte_days=tte_d, fees_enabled=m.get("feesEnabled"), fee_type=m.get("feeType"),
                        uma_status=str(m.get("umaResolutionStatus") or ""),
                        nav_usd=self.nav_usd, factor_headroom_usd=hr,
                    )
                    if c:
                        self._route_t7_candidate(
                            track_id=tid_9e, short_code="T9E", sig_prefix="BB_T9E", cand=c,
                            m=m, eid=eid, yt=yt, nt=nt, books=books, category="finance",
                            now_ts=now_ts, live_max_tte_days=45.0,
                        )
                    else:
                        self._bump_track_diag("T9E", "tsla_no_edge")
                    break

    def run_cycle_with_data(
        self,
        *,
        now_ts: float,
        top_events: Sequence[Mapping[str, Any]],
        newest_markets: Sequence[Mapping[str, Any]],
        disputed_markets: Sequence[Mapping[str, Any]],
        books: Mapping[str, L2BookSnapshot],
        deribit_snap: Mapping[str, Mapping[str, Any]],
        espn_games: Sequence[Mapping[str, Any]],
        xtracker_windows: Sequence[Mapping[str, Any]],
        hrrr_max_c: Mapping[str, Mapping[str, float]],
        reward_pools: Mapping[str, float],
        clob_delays: Mapping[str, float],
        sports_events: Sequence[Mapping[str, Any]] = (),
        crypto_markets: Sequence[Mapping[str, Any]] = (),
        weather_markets: Sequence[Mapping[str, Any]] = (),
        ladder_events: Sequence[Mapping[str, Any]] = (),
        global_weather_ens: Optional[Mapping[str, Mapping[str, Sequence[float]]]] = None,
        equity_vol_snap: Optional[Mapping[str, Mapping[str, Any]]] = None,
        altcoin_vol_snap: Optional[Mapping[str, Mapping[str, Any]]] = None,
        global_weather_markets: Sequence[Mapping[str, Any]] = (),
        equity_markets: Sequence[Mapping[str, Any]] = (),
        altcoin_markets: Sequence[Mapping[str, Any]] = (),
        metar_obs: Optional[Mapping[str, Mapping[str, Mapping[str, Any]]]] = None,
        kalshi_snap: Optional[Mapping[str, Sequence[Mapping[str, Any]]]] = None,
        esports_events: Sequence[Mapping[str, Any]] = (),
        crypto_ladder_markets: Sequence[Mapping[str, Any]] = (),
        equity_ladder_markets: Sequence[Mapping[str, Any]] = (),
        metar_weather_markets: Sequence[Mapping[str, Any]] = (),
        flb_events: Sequence[Mapping[str, Any]] = (),
        closing_markets: Sequence[Mapping[str, Any]] = (),
        espn_fetched_ts: Optional[float] = None,
        smart_money_cohorts: Optional[Mapping[str, Mapping[str, Any]]] = None,
        kalshi_t5b_snap: Optional[Mapping[str, Sequence[Mapping[str, Any]]]] = None,
        ornn_snap: Optional[Mapping[str, Mapping[str, Any]]] = None,
        fed_futures: Optional[Mapping[str, float]] = None,
        usgs_quakes: Sequence[Tuple[float, float]] = (),
        ornn_events: Sequence[Mapping[str, Any]] = (),
        macro_events: Sequence[Mapping[str, Any]] = (),
        sports_tree_snap: Optional[Mapping[str, Sequence[Mapping[str, Any]]]] = None,
        earthquake_events: Sequence[Mapping[str, Any]] = (),
        smart_money_markets: Sequence[Mapping[str, Any]] = (),
        crypto_barrier_markets: Sequence[Mapping[str, Any]] = (),
        prop_markets: Sequence[Mapping[str, Any]] = (),
        soccer_paired_events: Sequence[Mapping[str, Any]] = (),
        hit_barrier_events: Sequence[Mapping[str, Any]] = (),
        kalshi_t7c_snap: Optional[Mapping[str, Sequence[Mapping[str, Any]]]] = None,
        kalshi_wave7_snap: Optional[Mapping[str, Sequence[Mapping[str, Any]]]] = None,
        t7d_events: Sequence[Mapping[str, Any]] = (),
        t7e_snap: Optional[Mapping[str, Sequence[Mapping[str, Any]]]] = None,
        multi_venue_opt_snap: Optional[Mapping[str, Mapping[str, Mapping[str, Any]]]] = None,
        yahoo_vol_indices: Optional[Mapping[str, float]] = None,
        kalshi_wave8_snap: Optional[Mapping[str, Sequence[Mapping[str, Any]]]] = None,
        box_office_snap: Optional[Mapping[str, Any]] = None,
        steam_counts: Optional[Mapping[str, int]] = None,
        movie_events: Sequence[Mapping[str, Any]] = (),
    ) -> Dict[str, Any]:
        """Pure cycle processor (separated from network I/O so unit tests run 100% deterministically)."""
        meta_by_mid: Dict[str, Mapping[str, Any]] = {}
        for m in (
            list(newest_markets)
            + list(disputed_markets)
            + list(crypto_markets)
            + list(crypto_barrier_markets)
            + list(weather_markets)
            + list(global_weather_markets)
            + list(equity_markets)
            + list(altcoin_markets)
            + list(crypto_ladder_markets)
            + list(equity_ladder_markets)
            + list(metar_weather_markets)
            + list(closing_markets)
            + list(smart_money_markets)
            + list(prop_markets)
        ):
            if isinstance(m, Mapping) and m.get("id"):
                meta_by_mid[str(m["id"])] = m
        _st_alt = list((sports_tree_snap or {}).get("alt_trees") or ())
        _st_ufc = list((sports_tree_snap or {}).get("ufc") or ())
        _st_ten = list((sports_tree_snap or {}).get("tennis") or ())
        for ev in (
            list(top_events) + list(sports_events) + list(ladder_events)
            + list(esports_events) + list(flb_events) + list(ornn_events)
            + list(macro_events) + list(earthquake_events) + list(hit_barrier_events) + list(movie_events) + _st_alt + _st_ufc + _st_ten
        ):
            _ev_id_m = str(ev.get("id") or "")
            _ev_end_m = ev.get("endDate")
            for m in (ev.get("markets") or []):
                if isinstance(m, Mapping) and m.get("id"):
                    if ("_event_id" not in m and _ev_id_m) or ("_event_endDate" not in m and _ev_end_m):
                        mc = dict(m)
                        if "_event_id" not in mc and _ev_id_m:
                            mc["_event_id"] = _ev_id_m
                        if "_event_endDate" not in mc and _ev_end_m:
                            mc["_event_endDate"] = _ev_end_m
                        meta_by_mid[str(m["id"])] = mc
                    else:
                        meta_by_mid[str(m["id"])] = m
        for sp_ev in soccer_paired_events:
            for m in list(sp_ev.get("ml_markets") or []) + list(sp_ev.get("submarkets") or []) + list(sp_ev.get("t7b_submarkets") or []):
                if isinstance(m, Mapping) and m.get("id"):
                    meta_by_mid[str(m["id"])] = m
        for at_ev in _st_alt:
            for m in list(at_ev.get("t7b_submarkets") or []):
                if isinstance(m, Mapping) and m.get("id"):
                    meta_by_mid[str(m["id"])] = m
        for ev7d in t7d_events:
            _eid7d = str(ev7d.get("id") or "")
            for m in (ev7d.get("markets") or []):
                if isinstance(m, Mapping) and m.get("id"):
                    mc7 = dict(m)
                    mc7.setdefault("_event_id", _eid7d)
                    meta_by_mid[str(m["id"])] = mc7
        for m7u in ((t7e_snap or {}).get("updown_markets") or ()):
            if isinstance(m7u, Mapping) and m7u.get("id"):
                meta_by_mid[str(m7u["id"])] = m7u
        for ev7p in ((t7e_snap or {}).get("crypto_partitions") or ()):
            _eid7p = str(ev7p.get("id") or "")
            for m in (ev7p.get("markets") or []):
                if isinstance(m, Mapping) and m.get("id"):
                    mc7p = dict(m)
                    mc7p.setdefault("_event_id", _eid7p)
                    meta_by_mid[str(m["id"])] = mc7p

        self._cycle_meta_by_mid = meta_by_mid
        self._cycle_t4c_views = {}
        self._cycle_track_diag: Dict[str, Dict[str, int]] = {
            "T2B": {}, "T2C": {}, "T2E": {}, "T2G": {},
            "T3C": {}, "T3E": {}, "T4A": {}, "T4B": {}, "T4C": {},
            "T4D": {}, "T4E": {}, "T4F": {}, "T4G": {}, "T4H": {}, "T4I": {},
            "T5A": {}, "T5B": {}, "T5C": {}, "T5D": {}, "T5E": {},
            "T5F": {}, "T5G": {}, "T5H": {}, "T5I": {}, "T5J": {},
            "T6A": {}, "T6B": {}, "T6C": {}, "T6D": {}, "T6E": {},
            "T7A": {}, "T7B": {}, "T7C": {}, "T7D": {}, "T7E": {}, "T7F": {},
            "T8A": {}, "T8B": {}, "T8C": {}, "T8D": {},
            "T9E": {}, "T9J": {}, "T9K": {}, "T9L": {},
        }

        # Pre-build deduplicated sports events and current ESPN fair probabilities so resting T2B
        # maker quotes are checked against updated `p_now` BEFORE any fill check (PCL-052).
        sport_evs: List[Mapping[str, Any]] = []
        _seen_sport_eids: Set[str] = set()
        for ev in list(top_events) + list(sports_events):
            _eid = str(ev.get("id") or "")
            if _eid and _eid in _seen_sport_eids:
                continue
            if _eid:
                _seen_sport_eids.add(_eid)
            sport_evs.append(ev)

        t2b_fair_probs: Dict[str, float] = {}
        for g in espn_games:
            if g.get("game_state") != "PREGAME" or g.get("p_home") is None:
                continue
            h_low = str(g.get("home_short") or "").lower()
            a_low = str(g.get("away_short") or "").lower()
            if len(h_low) < 3 or len(a_low) < 3:
                continue
            for ev in sport_evs:
                if not match_game_to_event_title(str(ev.get("title") or ""), g):
                    continue
                for m in (ev.get("markets") or []):
                    mid_fp = str(m.get("id") or "")
                    q_fp = str(m.get("question") or "")
                    smt_fp = str(m.get("sportsMarketType") or "")
                    if not mid_fp or (smt_fp and smt_fp != "moneyline"):
                        continue
                    _espn_gs_fp = sf(g.get("start_ts"), 0.0)
                    _pm_gs_fp = parse_game_start_ts(m.get("gameStartTime"))
                    if _espn_gs_fp > 0.0 and _pm_gs_fp > 0.0 and abs(_pm_gs_fp - _espn_gs_fp) > 18.0 * 3600.0:
                        continue
                    res_fp = resolve_sports_outcome0_sharp_prob(
                        outcomes=_parse_json_list_field(m.get("outcomes")),
                        question=q_fp,
                        home_short=str(g.get("home_short") or ""),
                        home_name=str(g.get("home_name") or ""),
                        away_short=str(g.get("away_short") or ""),
                        away_name=str(g.get("away_name") or ""),
                        p_home=sf(g["p_home"]),
                        p_away=(sf(g["p_away"]) if g.get("p_away") is not None else None),
                        home_aliases=g.get("home_aliases"),
                        away_aliases=g.get("away_aliases"),
                        three_way=bool(g.get("three_way")),
                    )
                    if res_fp is not None:
                        p0_fp = float(res_fp[0])
                        t2b_fair_probs[f"{mid_fp}:YES"] = p0_fp
                        t2b_fair_probs[f"{mid_fp}:NO"] = 1.0 - p0_fp
                        yt_fp, nt_fp = extract_yes_no_tokens(m)
                        if yt_fp:
                            t2b_fair_probs[yt_fp] = p0_fp
                        if nt_fp:
                            t2b_fair_probs[nt_fp] = 1.0 - p0_fp

        # 1. Process resting quotes & settle closed markets first
        self._process_resting_quotes(
            books,
            now_ts,
            t2b_fair_probs=t2b_fair_probs,
            espn_games=espn_games,
            meta_by_mid=meta_by_mid,
        )
        settled_cnt = self._settle_open_positions(now_ts, meta_by_mid)

        # 2. Track S4A & T3B on disputed markets
        for dm in disputed_markets:
            mid = str(dm.get("id") or "")
            if not mid or mid in FROZEN_KMIA_MARKET_IDS:
                continue
            yt, nt = extract_yes_no_tokens(dm)
            if not yt or not nt or yt not in books or nt not in books:
                continue
            yb, nb = books[yt], books[nt]
            # S4A RETIRED (2026-11-30 coverage audit): Polymarket binary books are mirrored
            # (`NO_ask == 1 - YES_bid`), so YES_ask + NO_ask = 1 + spread can never clear 0.985 on real
            # data. Only internally-inconsistent (non-mirrored, i.e. stale/split-fetch) books could
            # "pass", and those are exactly the false positives we must never emit to live.
            res_s4a = None
            if not S4A_RETIRED_STRUCTURAL:
                res_s4a = evaluate_s4a_disputed_merge(
                market_id=mid,
                question=str(dm.get("question") or ""),
                uma_status=str(dm.get("umaResolutionStatus") or ""),
                yes_book=yb,
                no_book=nb,
                fees_enabled=dm.get("feesEnabled"),
                fee_type=dm.get("feeType"),
                nav_usd=self.nav_usd,
            )
            if res_s4a:
                tr_4a = self.state["tracks"]["S4A_DISPUTED_COMPLETE_SET_MERGE"]
                tr_4a["observations"] = int(tr_4a.get("observations", 0)) + 1
                if res_s4a["mode"] == "TAKER_INSTANT_MERGE":
                    # Instant R0 merge closes immediately (deduped per market per 1h)
                    recent_same = any(
                        c.get("market_id") == mid and (now_ts - sf(c.get("closed_ts"))) < 3600.0
                        for c in tr_4a["closed_trades"][-50:]
                    )
                    if not recent_same:
                        rec = dict(res_s4a, closed_ts=now_ts, closed_utc=_utc_iso(now_ts), exit_reason="INSTANT_CTF_MERGE")
                        tr_4a["closed_trades"].append(rec)
                        tr_4a["signals_seen"] = int(tr_4a.get("signals_seen", 0)) + 1
                        self._record_event({"event": "S4A_MERGE", "ts": round(now_ts, 2), **rec})
                        self._emit_live_graduated_signal(
                            "S4A_DISPUTED_COMPLETE_SET_MERGE",
                            {
                                "signal_id": f"BB_S4A_{mid}_{int(now_ts // 60)}",
                                "market_id": mid,
                                "condition_id": str(dm.get("conditionId") or ""),
                                "event_id": str(dm.get("eventId") or mid),
                                "cluster_id": str(res_s4a.get("cluster_id") or mid),
                                "question": str(dm.get("question") or "")[:140],
                                "side": "YES",
                                "token_id": yt,
                                "yes_token_id": yt,
                                "no_token_id": nt,
                                "neg_risk": bool(dm.get("negRisk", False)),
                                "uma_status": str(dm.get("umaResolutionStatus") or ""),
                                "execution_mode": "TAKER_INSTANT_MERGE",
                                "suggested_notional_usd": sf(res_s4a.get("notional_usd"), 25.0),
                            },
                            now_ts,
                        )

            res_3b = evaluate_t3b_p4_premature_uma_panic(
                market_id=mid,
                question=str(dm.get("question") or ""),
                uma_status=str(dm.get("umaResolutionStatus") or ""),
                end_ts=parse_iso_ts(dm.get("endDate")),
                now_ts=now_ts,
                yes_book=yb,
                no_book=nb,
                volume_usd=sf(dm.get("volumeNum", dm.get("volume"))),
                fees_enabled=dm.get("feesEnabled"),
                fee_type=dm.get("feeType"),
                nav_usd=self.nav_usd,
                factor_headroom_usd=max(0.0, self.nav_usd * 0.10 - self._factor_exposure_usd(f"P4_UMA:{mid}")),
            )
            if res_3b:
                tok = yt if res_3b["side"] == "YES" else nt
                bk = yb if res_3b["side"] == "YES" else nb
                self._open_shadow_position("T3B_P4_PREMATURE_UMA_PANIC", f"3B_{mid}", res_3b, tok, bk.midpoint, now_ts)

        # 3. Track S3 Anchored IPO (`0–6h` standardized non-barrier launches with rewards pool)
        for nm in newest_markets:
            mid = str(nm.get("id") or "")
            cid = str(nm.get("conditionId") or "")
            if not mid or mid in FROZEN_KMIA_MARKET_IDS:
                continue
            yt, nt = extract_yes_no_tokens(nm)
            if not yt or not nt or yt not in books or nt not in books:
                continue
            yb, nb = books[yt], books[nt]
            pool_usd = sf(reward_pools.get(cid))
            # Anchor fair value from live midpoint only when tight external-like consensus exists (or sports match)
            anchor_p = yb.midpoint if (yb.bids and yb.asks and 0.15 <= yb.midpoint <= 0.85) else None
            res_s3 = evaluate_s3_anchored_ipo(
                market_id=mid,
                question=str(nm.get("question") or ""),
                created_ts=parse_iso_ts(nm.get("createdAt")),
                now_ts=now_ts,
                yes_book=yb,
                no_book=nb,
                daily_reward_pool_usd=pool_usd,
                anchor_fair_prob=anchor_p,
                anchor_source="NEW_POOL_MID_ANCHOR",
                nav_usd=self.nav_usd,
            )
            if res_s3:
                self._open_shadow_position("S3_IPO_ANCHORED_FIRST_PRICER", f"S3_{mid}", res_s3, yt, yb.midpoint, now_ts)

        # 4. Track T2B Sharp Sports Anchor + S1 In-Play Delay MM
        # Coverage expansion: ESPN games (NBA/NHL/NFL/NCAAB/CFB/soccer) are matched against BOTH the
        # generic top events and the dedicated per-game moneyline feed, by exact team-side equality.
        for g in espn_games:
            h_low = str(g.get("home_short") or "").lower()
            a_low = str(g.get("away_short") or "").lower()
            if len(h_low) < 3 or len(a_low) < 3:
                continue
            for ev in sport_evs:
                if not match_game_to_event_title(str(ev.get("title") or ""), g):
                    continue
                for m in (ev.get("markets") or []):
                    mid = str(m.get("id") or "")
                    cid = str(m.get("conditionId") or "")
                    q = str(m.get("question") or "")
                    ql = q.lower()
                    # Match FULL-GAME moneyline (all tracks) + full-game exact-line half-point spreads/totals (T2B PREGAME ONLY).
                    smt = str(m.get("sportsMarketType") or "").strip().lower()
                    is_spread_or_total = smt in ("spreads", "totals")
                    if smt and smt not in ("moneyline", "spreads", "totals"):
                        continue
                    if _T2B_NON_FULLGAME_RE.search(ql):
                        continue
                    if not is_spread_or_total and any(w in ql for w in ("o/u", "over/under", "spread")):
                        continue
                    # PCL-051: Guard against back-to-back / home-and-home rematch collision between ESPN & Polymarket
                    _espn_gs_ts = sf(g.get("start_ts"), 0.0)
                    _pm_gs_ts = parse_game_start_ts(m.get("gameStartTime"))
                    if _espn_gs_ts > 0.0 and _pm_gs_ts > 0.0 and abs(_pm_gs_ts - _espn_gs_ts) > 18.0 * 3600.0:
                        continue
                    yt, nt = extract_yes_no_tokens(m)
                    if not yt or not nt or yt not in books or nt not in books:
                        continue
                    yb, nb = books[yt], books[nt]
                    if g.get("game_state") == "LIVE":
                        if is_spread_or_total:
                            continue
                        if cid in clob_delays:
                            dly = sf(clob_delays[cid])
                            d_key = f"{int(round(dly))}s"
                            self.state["s1_delay_histogram"][d_key] = int(self.state["s1_delay_histogram"].get(d_key, 0)) + 1
                            s1_c = evaluate_s1_inplay_delay_quote(
                                market_id=mid,
                                event_id=str(g["event_id"]),
                                question=q,
                                seconds_delay=dly,
                                yes_book=yb,
                            )
                            if s1_c:
                                tr_s1 = self.state["tracks"]["S1_INPLAY_DELAY_MM"]
                                qk = f"S1_{mid}"
                                if qk not in tr_s1["resting_quotes"] and len(tr_s1["resting_quotes"]) < 10:
                                    s1_c["token_id"] = yt
                                    s1_c["opened_ts"] = now_ts
                                    tr_s1["resting_quotes"][qk] = s1_c
                                    tr_s1["signals_seen"] = int(tr_s1.get("signals_seen", 0)) + 1

                        # PCL-050 / PCL-051: T4F Live Scoreboard Win-Probability (exact Stern 1994 drift-adjusted!)
                        if (
                            not self._is_track_paused("T4F_LIVE_SCOREBOARD_WINPROB")
                            and not bool(g.get("three_way"))
                            and str(g.get("league") or "").upper() in STERN_LEAGUE_PARAMS
                            and g.get("home_score") is not None
                            and g.get("away_score") is not None
                            and g.get("period") is not None
                            and g.get("clock_sec") is not None
                        ):
                            _pol = resolve_sports_outcome0_sharp_prob(
                                outcomes=_parse_json_list_field(m.get("outcomes")),
                                question=q,
                                home_short=str(g.get("home_short") or ""),
                                home_name=str(g.get("home_name") or ""),
                                away_short=str(g.get("away_short") or ""),
                                away_name=str(g.get("away_name") or ""),
                                p_home=0.65,
                                p_away=0.35,
                                home_aliases=g.get("home_aliases"),
                                away_aliases=g.get("away_aliases"),
                                three_way=False,
                            )
                            if _pol is not None:
                                out0_is_home = (_pol[0] > 0.5)
                                fkey_4f = f"LIVE_WP:{str(g.get('league') or '').upper()}:{g['event_id']}"
                                hr_4f = max(0.0, self.nav_usd * 0.12 - self._factor_exposure_usd(fkey_4f))
                                c_4f = evaluate_t4f_live_scoreboard_winprob(
                                    league=str(g.get("league") or ""),
                                    market_id=mid,
                                    event_id=str(g["event_id"]),
                                    question=q,
                                    outcome0_is_home=out0_is_home,
                                    home_score=int(g["home_score"]),
                                    away_score=int(g["away_score"]),
                                    period=int(g["period"]),
                                    clock_sec=sf(g["clock_sec"]),
                                    yes_book=yb,
                                    no_book=nb,
                                    volume_usd=sf(m.get("volumeNum", m.get("volume"))),
                                    fees_enabled=m.get("feesEnabled"),
                                    fee_type=m.get("feeType"),
                                    nav_usd=self.nav_usd,
                                    factor_headroom_usd=hr_4f,
                                    pregame_p_home=(sf(g["p_home"]) if g.get("p_home") is not None else None),
                                )
                                if c_4f:
                                    self._bump_track_diag("T4F", "passed")
                                    tok_4f = yt if c_4f["side"] == "YES" else nt
                                    bk_4f = yb if c_4f["side"] == "YES" else nb
                                    self._open_shadow_position(
                                        "T4F_LIVE_SCOREBOARD_WINPROB", f"4F_{mid}_{c_4f['side']}", c_4f, tok_4f, bk_4f.midpoint, now_ts
                                    )
                                    self._emit_generic_barbell_live_signal(
                                        "T4F_LIVE_SCOREBOARD_WINPROB",
                                        sig_prefix="BB_T4F",
                                        cand=c_4f,
                                        m=m,
                                        eid=str(g["event_id"]),
                                        tok=tok_4f,
                                        category="sports",
                                        now_ts=now_ts,
                                    )
                                else:
                                    self._bump_track_diag("T4F", "clock_or_edge")
                    elif g.get("game_state") == "PREGAME" and (is_spread_or_total or g.get("p_home") is not None):
                        # PCL-041 / PCL-051 / PCL-052: Strictly PREGAME only + ESPN freshness <= 90s + >= 120s kickoff buffer.
                        _t2b_eval_ts = float(now_ts)
                        _espn_ts_eff = float(espn_fetched_ts) if espn_fetched_ts is not None else _t2b_eval_ts
                        _espn_age_2b = _t2b_eval_ts - _espn_ts_eff
                        gs_ts_2b = sf(g.get("start_ts"), 0.0)
                        if (espn_fetched_ts is not None and _espn_ts_eff <= 0.0) or _espn_age_2b > 90.0:
                            self._bump_track_diag("T2B", "espn_stale")
                            continue
                        if gs_ts_2b <= 0.0 or (gs_ts_2b - _t2b_eval_ts) < 120.0:
                            self._bump_track_diag("T2B", "kickoff_lt_120s")
                            continue
                        if is_spread_or_total:
                            resolved_sp = resolve_t2b_spread_or_total_sharp_prob(m, g)
                        else:
                            resolved_sp = resolve_sports_outcome0_sharp_prob(
                                outcomes=_parse_json_list_field(m.get("outcomes")),
                                question=q,
                                home_short=str(g.get("home_short") or ""),
                                home_name=str(g.get("home_name") or ""),
                                away_short=str(g.get("away_short") or ""),
                                away_name=str(g.get("away_name") or ""),
                                p_home=sf(g["p_home"]),
                                p_away=(sf(g["p_away"]) if g.get("p_away") is not None else None),
                                home_aliases=g.get("home_aliases"),
                                away_aliases=g.get("away_aliases"),
                                three_way=bool(g.get("three_way")),
                            )
                        if resolved_sp is None:
                            continue
                        p_sharp, team_lbl = resolved_sp
                        # PCL-067 / PCL-069: Dual-Oracle Sharp Consensus (ESPN + Kalshi CFTC orderbook cross-check)
                        # Strictly verifies BOTH teams AND US Eastern `game_date_ymd` on ML/spreads/totals (zero cross-game contamination!).
                        # Blends 55% Kalshi + 45% ESPN when tight & aligned; VETOES stale ESPN lines on >5.5c disagreement!
                        g_eff_2b: Mapping[str, Any] = g
                        if (kalshi_snap or kalshi_t5b_snap) and not bool(g.get("three_way")):
                            _k_city_2b = {
                                "los angeles l": "lakers", "los angeles c": "clippers",
                                "new york g": "giants", "new york j": "jets",
                                "new york r": "rangers", "new york i": "islanders",
                                "new york k": "knicks", "new york b": "nets",
                            }
                            _lg_2b = str(g.get("league") or "").upper()
                            _h_al_2b = list(g.get("home_aliases") or [g.get("home_short") or "", g.get("home_name") or ""])
                            _a_al_2b = list(g.get("away_aliases") or [g.get("away_short") or "", g.get("away_name") or ""])
                            _kb_2b: Optional[float] = None
                            _ka_2b: Optional[float] = None
                            if not is_spread_or_total:
                                _outs_2b = _parse_json_list_field(m.get("outcomes"))
                                _o0_h_2b = bool(_outs_2b and team_label_matches(str(_outs_2b[0]), _h_al_2b))
                                _o0_a_2b = bool(_outs_2b and team_label_matches(str(_outs_2b[0]), _a_al_2b))
                                if _o0_h_2b != _o0_a_2b:
                                    _k_ml_rows_2b = list((kalshi_snap or {}).get("sports") or ()) + list((kalshi_t5b_snap or {}).get("ext_sports") or ())
                                    for _kr in _k_ml_rows_2b:
                                        if str(_kr.get("league") or "").upper() != _lg_2b:
                                            continue
                                        if not _kalshi_game_date_matches_ts(_kr, gs_ts_2b):
                                            continue
                                        _kt0 = _k_city_2b.get(normalize_team_label(str(_kr.get("team0") or "")), normalize_team_label(str(_kr.get("team0") or "")))
                                        _kt1 = _k_city_2b.get(normalize_team_label(str(_kr.get("team1") or "")), normalize_team_label(str(_kr.get("team1") or "")))
                                        if team_label_matches(_kt0, _h_al_2b) and team_label_matches(_kt1, _a_al_2b):
                                            _kb_2b, _ka_2b = (sf(_kr["t0_bid"]), sf(_kr["t0_ask"])) if _o0_h_2b else (sf(_kr["t1_bid"]), sf(_kr["t1_ask"]))
                                            break
                                        if team_label_matches(_kt0, _a_al_2b) and team_label_matches(_kt1, _h_al_2b):
                                            _kb_2b, _ka_2b = (sf(_kr["t1_bid"]), sf(_kr["t1_ask"])) if _o0_h_2b else (sf(_kr["t0_bid"]), sf(_kr["t0_ask"]))
                                            break
                            elif smt == "spreads":
                                _mo_s2b = _T2B_SPREAD_Q_RE.search(q)
                                if _mo_s2b:
                                    _q_tm2b, _q_ln2b = _mo_s2b.group(1).strip(), sf(_mo_s2b.group(2), 0.0)
                                    _k_sp_rows_2b = list((kalshi_snap or {}).get("sports_spreads") or ()) + list((kalshi_t5b_snap or {}).get("ext_spreads") or ())
                                    for _kr in _k_sp_rows_2b:
                                        if str(_kr.get("league") or "").upper() != _lg_2b or abs(sf(_kr.get("pm_line"), 999.0) - _q_ln2b) > 0.05:
                                            continue
                                        if not _kalshi_game_date_matches_ts(_kr, gs_ts_2b):
                                            continue
                                        _kt0 = _k_city_2b.get(normalize_team_label(str(_kr.get("team0") or "")), normalize_team_label(str(_kr.get("team0") or "")))
                                        _kt1 = _k_city_2b.get(normalize_team_label(str(_kr.get("team1") or "")), normalize_team_label(str(_kr.get("team1") or "")))
                                        if not (
                                            (team_label_matches(_kt0, _h_al_2b) and team_label_matches(_kt1, _a_al_2b))
                                            or (team_label_matches(_kt0, _a_al_2b) and team_label_matches(_kt1, _h_al_2b))
                                        ):
                                            continue
                                        _kf2b = _k_city_2b.get(normalize_team_label(str(_kr.get("fav_team") or "")), normalize_team_label(str(_kr.get("fav_team") or "")))
                                        if (team_label_matches(_kf2b, _h_al_2b) and team_label_matches(_q_tm2b, _h_al_2b)) or (team_label_matches(_kf2b, _a_al_2b) and team_label_matches(_q_tm2b, _a_al_2b)):
                                            _kb_2b, _ka_2b = sf(_kr.get("yes_bid"), -1.0), sf(_kr.get("yes_ask"), -1.0)
                                            break
                            elif smt == "totals":
                                _mo_t2b = _T2B_TOTAL_Q_RE.search(q)
                                if _mo_t2b:
                                    _q_ou2b = sf(_mo_t2b.group(1), 0.0)
                                    _k_tot_rows_2b = list((kalshi_snap or {}).get("sports_totals") or ()) + list((kalshi_t5b_snap or {}).get("ext_totals") or ())
                                    for _kr in _k_tot_rows_2b:
                                        if str(_kr.get("league") or "").upper() != _lg_2b or abs(sf(_kr.get("ou_line"), -999.0) - _q_ou2b) > 0.05:
                                            continue
                                        if not _kalshi_game_date_matches_ts(_kr, gs_ts_2b):
                                            continue
                                        _kt0 = _k_city_2b.get(normalize_team_label(str(_kr.get("team0") or "")), normalize_team_label(str(_kr.get("team0") or "")))
                                        _kt1 = _k_city_2b.get(normalize_team_label(str(_kr.get("team1") or "")), normalize_team_label(str(_kr.get("team1") or "")))
                                        if (team_label_matches(_kt0, _h_al_2b) and team_label_matches(_kt1, _a_al_2b)) or (team_label_matches(_kt0, _a_al_2b) and team_label_matches(_kt1, _h_al_2b)):
                                            _kb_2b, _ka_2b = sf(_kr.get("yes_bid"), -1.0), sf(_kr.get("yes_ask"), -1.0)
                                            break
                            if _kb_2b is not None and _ka_2b is not None:
                                _p_cons, _cons_src = blend_espn_kalshi_consensus(p_sharp, _kb_2b, _ka_2b)
                                if _p_cons is None:
                                    self._bump_track_diag("T2B", "kalshi_disagree_veto")
                                    continue
                                p_sharp = _p_cons
                                if _cons_src == "CONSENSUS_KALSHI_ESPN":
                                    _k_ts_2b = float(self._kalshi_cache[0]) if self._kalshi_cache[0] > 0.0 else _t2b_eval_ts
                                    g_eff_2b = {**dict(g), "sharp_provider": "consensus_kalshi_espn", "sharp_quote_ts": _k_ts_2b}
                        # PCL-051: Tightened >12c divergence guard (prevents stale ESPN pre-game lines
                        # from trading into late star-player injury/scratch repricings on Polymarket!)
                        if abs(p_sharp - yb.midpoint) > 0.12:
                            continue
                        # PCL-069 [P0-3]: Record refreshed T2B fair prob AFTER >12c stale-ESPN divergence guard!
                        self._record_live_fair_prob(mid, p_sharp, _t2b_eval_ts, "T2B_SPORTS_SHARP_ANCHOR")
                        fkey = f"SPORT:{g['event_id']}"
                        headroom = max(0.0, self.nav_usd * 0.15 - self._factor_exposure_usd(fkey))
                        c_2b = evaluate_t2b_sports_sharp_anchor(
                            market_id=mid,
                            event_id=str(g["event_id"]),
                            question=q,
                            team_name=team_lbl,
                            p_sharp=p_sharp,
                            game_state=str(g["game_state"]),
                            yes_book=yb,
                            no_book=nb,
                            volume_usd=sf(m.get("volumeNum", m.get("volume"))),
                            fees_enabled=m.get("feesEnabled"),
                            fee_type=m.get("feeType"),
                            nav_usd=self.nav_usd,
                            factor_headroom_usd=headroom,
                        )
                        # PCL-052: Decouple live T2B signal emission from shadow virtual factor cap & one-shot lock
                        c_2b_live = c_2b
                        if c_2b_live is None and headroom < (self.nav_usd * 0.05):
                            c_2b_live = evaluate_t2b_sports_sharp_anchor(
                                market_id=mid,
                                event_id=str(g["event_id"]),
                                question=q,
                                team_name=team_lbl,
                                p_sharp=p_sharp,
                                game_state=str(g["game_state"]),
                                yes_book=yb,
                                no_book=nb,
                                volume_usd=sf(m.get("volumeNum", m.get("volume"))),
                                fees_enabled=m.get("feesEnabled"),
                                fee_type=m.get("feeType"),
                                nav_usd=self.nav_usd,
                                factor_headroom_usd=None,
                            )
                        # PCL-052: Hard-gate PREGAME_HOLD_TAKER against reverse-sharp adverse selection
                        if c_2b is not None:
                            _tok_2b = yt if c_2b["side"] == "YES" else nt
                            _bk_2b = yb if c_2b["side"] == "YES" else nb
                            _ok_tk, _ = self._t2b_taker_allowed(g_eff_2b, c_2b, _tok_2b, _bk_2b, _t2b_eval_ts)
                            if not _ok_tk:
                                self._bump_track_diag("T2B", "adverse_taker_veto")
                                c_2b = None
                        if c_2b_live is not None:
                            _tok_2b_l = yt if c_2b_live["side"] == "YES" else nt
                            _bk_2b_l = yb if c_2b_live["side"] == "YES" else nb
                            _ok_tk_l, _ = self._t2b_taker_allowed(g_eff_2b, c_2b_live, _tok_2b_l, _bk_2b_l, _t2b_eval_ts)
                            if not _ok_tk_l:
                                c_2b_live = None

                        gamma_eid_2b = str(ev.get("id") or g["event_id"])
                        espn_eid_2b = str(g["event_id"])
                        end_ts_2b = parse_iso_ts(m.get("endDate"))
                        if c_2b_live is not None:
                            rate_2b, exp_2b, _, _ = resolve_canonical_fee_params(
                                fees_enabled=m.get("feesEnabled"), fee_type=m.get("feeType"), category="sports"
                            )
                            tok_l = yt if c_2b_live["side"] == "YES" else nt
                            exec_m_l = str(c_2b_live.get("execution_mode") or "TAKER")
                            sig_payload_2b: Dict[str, Any] = {
                                "signal_id": f"BB_T2B_{mid}_{c_2b_live['side']}_{int(_t2b_eval_ts // 45)}",
                                "market_id": mid,
                                "condition_id": cid,
                                "event_id": gamma_eid_2b,
                                "espn_event_id": espn_eid_2b,
                                "cluster_id": str(c_2b_live.get("cluster_id") or fkey),
                                "factor_key": fkey,
                                "question": q[:140],
                                "side": str(c_2b_live["side"]),
                                "token_id": tok_l,
                                "neg_risk": bool(m.get("negRisk", False)),
                                "order_version": _infer_signal_order_version(m),
                                "uma_status": str(m.get("umaResolutionStatus") or ""),
                                "execution_mode": exec_m_l,
                                "limit_px": sf(c_2b_live.get("limit_px"), sf(c_2b_live.get("entry_px"))),
                                "p_side_model": sf(c_2b_live.get("p_model")),
                                "edge_bps": sf(c_2b_live.get("edge_bps")),
                                "fee_rate": rate_2b,
                                "fee_exponent": exp_2b,
                                "end_ts": round(end_ts_2b, 3),
                                "game_start_ts": round(gs_ts_2b, 3),
                                "suggested_notional_usd": sf(c_2b_live.get("notional_usd"), 10.0),
                            }
                            if "MAKER" in exec_m_l.upper():
                                sig_payload_2b["quote_ttl_sec"] = 300.0
                            self._emit_live_graduated_signal("T2B_SPORTS_SHARP_ANCHOR", sig_payload_2b, _t2b_eval_ts)

                        _t2b_opened_tok = ""
                        if c_2b is not None:
                            tok = yt if c_2b["side"] == "YES" else nt
                            bk = yb if c_2b["side"] == "YES" else nb
                            tr_2b = self.state["tracks"]["T2B_SPORTS_SHARP_ANCHOR"]
                            qk_2b_chk = f"2B_Q_{mid}"
                            if not (
                                mid in _open_market_ids(tr_2b)
                                or qk_2b_chk in tr_2b.get("resting_quotes", {})
                                or any(c.get("market_id") == mid for c in tr_2b["closed_trades"][-200:])
                            ):
                                self._bump_track_diag("T2B", "passed")
                                if c_2b["execution_mode"] == "PREGAME_PASSIVE_MAKER":
                                    if qk_2b_chk not in tr_2b["resting_quotes"] and len(tr_2b["resting_quotes"]) < 15:
                                        c_2b["token_id"] = tok
                                        c_2b["opened_ts"] = _t2b_eval_ts
                                        c_2b["game_start_ts"] = gs_ts_2b
                                        c_2b["event_id"] = gamma_eid_2b
                                        c_2b["espn_event_id"] = espn_eid_2b
                                        c_2b["end_ts"] = round(end_ts_2b, 3)
                                        c_2b["outcomes"] = _parse_json_list_field(m.get("outcomes"))
                                        tr_2b["resting_quotes"][qk_2b_chk] = c_2b
                                else:
                                    if self._open_shadow_position(
                                        "T2B_SPORTS_SHARP_ANCHOR", f"2B_{mid}", c_2b, tok, bk.midpoint, _t2b_eval_ts
                                    ):
                                        _t2b_opened_tok = tok
                        if _t2b_opened_tok != yt:
                            self._update_price_delta_5m(yt, yb.midpoint, _t2b_eval_ts)
                        if _t2b_opened_tok != nt:
                            self._update_price_delta_5m(nt, nb.midpoint, _t2b_eval_ts)

                        # PCL-050: T4E 2-Way Heavy-Favorite (`p_sharp >= 0.76`) 0%-Fee Pre-Game Passive Maker (moneylines only)
                        if (
                            not is_spread_or_total
                            and not self._is_track_paused("T4E_SPORTS_HEAVY_FAV_MAKER")
                            and g.get("game_state") == "PREGAME"
                            and not bool(g.get("three_way"))
                        ):
                            fkey_4e = f"HFAV:{g['event_id']}"
                            hr_4e = max(0.0, self.nav_usd * 0.15 - self._factor_exposure_usd(fkey_4e))
                            c_4e = evaluate_t4e_sports_heavy_fav_maker(
                                market_id=mid,
                                event_id=str(g["event_id"]),
                                question=q,
                                team_name=team_lbl,
                                p_sharp=p_sharp,
                                game_state="PREGAME",
                                three_way=False,
                                yes_book=yb,
                                no_book=nb,
                                volume_usd=sf(m.get("volumeNum", m.get("volume"))),
                                fees_enabled=m.get("feesEnabled"),
                                fee_type=m.get("feeType"),
                                nav_usd=self.nav_usd,
                                factor_headroom_usd=hr_4e,
                            )
                            if c_4e:
                                self._bump_track_diag("T4E", "passed")
                                tok_4e = yt if c_4e["side"] == "YES" else nt
                                tr_4e = self.state["tracks"]["T4E_SPORTS_HEAVY_FAV_MAKER"]
                                qk_4e = f"4E_Q_{mid}"
                                if (
                                    mid not in _open_market_ids(tr_4e)
                                    and qk_4e not in tr_4e.get("resting_quotes", {})
                                    and not any(c.get("market_id") == mid for c in tr_4e["closed_trades"][-200:])
                                ):
                                    self._emit_generic_barbell_live_signal(
                                        "T4E_SPORTS_HEAVY_FAV_MAKER",
                                        sig_prefix="BB_T4E",
                                        cand=c_4e,
                                        m=m,
                                        eid=str(g["event_id"]),
                                        tok=tok_4e,
                                        category="sports",
                                        now_ts=now_ts,
                                        execution_mode="PREGAME_PASSIVE_MAKER",
                                        game_start_ts=gs_ts_2b,
                                    )
                                    if len(tr_4e["resting_quotes"]) < 15:
                                        c_4e["token_id"] = tok_4e
                                        c_4e["opened_ts"] = now_ts
                                        c_4e["game_start_ts"] = gs_ts_2b
                                        tr_4e["resting_quotes"][qk_4e] = c_4e
                            elif max(p_sharp, 1.0 - p_sharp) >= 0.76:
                                self._bump_track_diag("T4E", "maker_edge_or_tick")

        # 5. Track S2 Pre-Split NegRisk YES + T2C (Deribit IV & 0%-Fee Ladders) + T2D (XTracker) + T3A (HRRR)
        per_market_done: Set[str] = set()
        gwx_done: Set[str] = set()
        eq_done: Set[str] = set()
        alt_done: Set[str] = set()
        ladder_done: Set[str] = set()
        for ev in top_events:
            eid = str(ev.get("id") or "")
            etitle = str(ev.get("title") or "")
            mkts = ev.get("markets") or []

            # 5a. S2 Pre-Split NegRisk YES on calm closed pre-game slates (PCL-072: block in-play/expired events!)
            _s2_end_ts_pre = round(max((parse_iso_ts(m.get("endDate")) for m in mkts if isinstance(m, Mapping)), default=0.0), 3)
            _s2_gs_ts_pre = round(
                min(
                    (
                        parse_iso_ts(m.get("gameStartTime") or ev.get("startTime") or ev.get("gameStartTime"))
                        for m in mkts
                        if isinstance(m, Mapping)
                        and parse_iso_ts(m.get("gameStartTime") or ev.get("startTime") or ev.get("gameStartTime")) > 0.0
                    ),
                    default=0.0,
                ),
                3,
            )
            _s2_pregame_ok = (
                (_s2_end_ts_pre <= 0.0 or _s2_end_ts_pre > now_ts + 300.0)
                and (_s2_gs_ts_pre <= 0.0 or _s2_gs_ts_pre > now_ts + 300.0)
            )
            if (
                not self._is_track_paused("S2_NEGRISK_PRESPLIT_YES")
                and _s2_pregame_ok
                and ev.get("negRisk") is True
                and not bool(ev.get("negRiskAugmented"))
                and 3 <= len(mkts) <= 8
                and not any(
                    isinstance(m, Mapping)
                    and (bool(m.get("closed")) or str(m.get("umaResolutionStatus") or "").lower() == "disputed")
                    for m in mkts
                )
            ):
                ob_list: List[Tuple[str, L2BookSnapshot]] = []
                tok_map: Dict[str, str] = {}
                mkt_by_id: Dict[str, Tuple[int, Mapping[str, Any], str, str]] = {}
                for m_idx, m in enumerate(mkts):
                    mid = str(m.get("id") or "")
                    yt, nt = extract_yes_no_tokens(m)
                    if mid and yt and yt in books:
                        ob_list.append((mid, books[yt]))
                        tok_map[mid] = yt
                        mkt_by_id[mid] = (m_idx, m, yt, nt or "")
                if len(ob_list) == len(mkts):
                    s2_c = evaluate_s2_negrisk_presplit_yes(
                        event_id=eid,
                        title=etitle,
                        neg_risk=True,
                        neg_risk_augmented=False,
                        outcome_books=ob_list,
                    )
                    if s2_c:
                        tr_s2 = self.state["tracks"]["S2_NEGRISK_PRESPLIT_YES"]
                        qk = f"S2_{eid}"
                        if qk not in tr_s2["resting_quotes"] and len(tr_s2["resting_quotes"]) < 10:
                            for lg in s2_c["legs"]:
                                lg["token_id"] = tok_map.get(lg["market_id"], "")
                            s2_c["opened_ts"] = now_ts
                            tr_s2["resting_quotes"][qk] = s2_c
                            tr_s2["signals_seen"] = int(tr_s2.get("signals_seen", 0)) + 1

                        nrm_id = str(
                            ev.get("negRiskMarketID")
                            or ev.get("neg_risk_market_id")
                            or ev.get("negRiskMarketId")
                            or ""
                        ).strip()
                        if not nrm_id:
                            for m in mkts:
                                nrm_cand = str(
                                    m.get("negRiskMarketID")
                                    or m.get("neg_risk_market_id")
                                    or m.get("negRiskMarketId")
                                    or ""
                                ).strip()
                                if nrm_cand:
                                    nrm_id = nrm_cand
                                    break
                        _s2_ev_cat = (
                            "sports"
                            if (" vs" in etitle.lower() or str(ev.get("category") or "").strip().lower() == "sports")
                            else (str(ev.get("category") or "general").strip().lower() or "general")
                        )
                        rich_legs: List[Dict[str, Any]] = []
                        for lg in s2_c["legs"]:
                            mid_lg = str(lg.get("market_id") or "")
                            m_idx_lg, m_lg, yt_lg, nt_lg = mkt_by_id[mid_lg]
                            yb_lg = books[yt_lg]
                            q_idx_lg = _extract_negrisk_question_index(m_lg, m_idx_lg)
                            rate_lg, exp_lg, _, _ = resolve_canonical_fee_params(
                                fees_enabled=m_lg.get("feesEnabled"),
                                fee_type=m_lg.get("feeType"),
                                category=_s2_ev_cat,
                            )
                            _lbl_lg = str(m_lg.get("groupItemTitle") or m_lg.get("question") or f"YES_{q_idx_lg}").strip()[:120]
                            rich_legs.append({
                                "market_id": mid_lg,
                                "condition_id": str(m_lg.get("conditionId") or m_lg.get("condition_id") or ""),
                                "question_index": int(q_idx_lg),
                                "label": _lbl_lg,
                                "token_id": yt_lg,
                                "yes_token_id": yt_lg,
                                "no_token_id": nt_lg,
                                "best_bid": round(float(yb_lg.best_bid), 4),
                                "best_ask": round(float(yb_lg.best_ask), 4),
                                "target_sell_px": sf(lg.get("target_sell_px")),
                                "initial_bid": sf(lg.get("initial_bid")),
                                "neg_risk": True,
                                "fee_rate": rate_lg,
                                "fee_exponent": exp_lg,
                                "end_ts": round(parse_iso_ts(m_lg.get("endDate")), 3),
                                "uma_status": str(m_lg.get("umaResolutionStatus") or ""),
                            })
                        end_ts_s2 = _s2_end_ts_pre
                        self._emit_live_graduated_signal(
                            "S2_NEGRISK_PRESPLIT_YES",
                            {
                                "signal_id": f"BB_S2_{eid}_{int(now_ts // 120)}",
                                "event_id": eid,
                                "market_id": str(mkts[0].get("id") or eid),
                                "condition_id": str(mkts[0].get("conditionId") or mkts[0].get("condition_id") or ""),
                                "token_id": str(rich_legs[0]["token_id"]) if rich_legs else "",
                                "side": "YES",
                                "cluster_id": str(s2_c.get("cluster_id") or f"S2_NR:{eid}"),
                                "factor_key": f"S2_NR:{eid}",
                                "title": etitle[:140],
                                "question": etitle[:140],
                                "neg_risk": True,
                                "neg_risk_augmented": False,
                                "neg_risk_market_id": nrm_id,
                                "n_outcomes": int(s2_c["n_outcomes"]),
                                "ask_sum": float(s2_c["ask_sum"]),
                                "bid_sum": float(s2_c["bid_sum"]),
                                "gross_overround_bps": float(s2_c.get("gross_overround_bps") or 0.0),
                                "execution_mode": "NR3_SYNTHETIC_ALL_YES_OVERROUND",
                                "ttl_sec": 120.0,
                                "end_ts": end_ts_s2,
                                "game_start_ts": _s2_gs_ts_pre,
                                "suggested_notional_usd": 15.0,
                                "legs": rich_legs,
                            },
                            now_ts,
                        )

            # 5b. T2C 0%-Fee Deadline Ladder RV
            self._eval_t2c_ladder_event(eid=eid, mkts=mkts, books=books, now_ts=now_ts)
            ladder_done.add(eid)

            # 5c. T2D Multi-Handle XTracker Hawkes Count Pacing (Elon Musk X tweets + Donald Trump Truth Social posts!)
            _tl_2d = etitle.lower()
            _is_elon_2d = ("elon musk" in _tl_2d and "tweet" in _tl_2d)
            _is_trump_2d = ("trump" in _tl_2d and ("truth social" in _tl_2d or "post" in _tl_2d))
            if (not self._is_track_paused("T2D_MENTIONS_AND_HAWKES_COUNTS")) and (_is_elon_2d or _is_trump_2d):
                ev_end_ts = parse_iso_ts(ev.get("endDate")) or (parse_iso_ts(mkts[0].get("endDate")) if mkts else 0.0)
                matched_xt = match_xtracker_window(etitle, ev_end_ts, xtracker_windows)
                if matched_xt:
                    _prior_r_2d = 2.2 if _is_elon_2d else 1.1
                    fkey = f"COUNT:{eid}"
                    headroom = max(0.0, self.nav_usd * 0.10 - self._factor_exposure_usd(fkey))
                    for m in mkts:
                        mid = str(m.get("id") or "")
                        yt, nt = extract_yes_no_tokens(m)
                        if not mid or not yt or not nt or yt not in books or nt not in books:
                            continue
                        c_2d = evaluate_t2d_hawkes_count_bucket(
                            event_id=eid,
                            market_id=mid,
                            question=str(m.get("question") or ""),
                            current_count=int(matched_xt["count"]),
                            elapsed_hours=sf(matched_xt["elapsed_h"]),
                            remaining_hours=sf(matched_xt["remaining_h"]),
                            prior_rate_per_hour=_prior_r_2d,
                            yes_book=books[yt],
                            no_book=books[nt],
                            volume_usd=sf(m.get("volumeNum", m.get("volume"))),
                            fees_enabled=m.get("feesEnabled"),
                            fee_type=m.get("feeType"),
                            nav_usd=self.nav_usd,
                            factor_headroom_usd=headroom,
                            window_start_ts=(sf(matched_xt.get("start_ts")) if matched_xt.get("start_ts") else None),
                            now_ts=now_ts,
                            window_end_ts=(sf(matched_xt.get("end_ts")) if matched_xt.get("end_ts") else None),
                        )
                        if c_2d:
                            tok = yt if c_2d["side"] == "YES" else nt
                            bk = books[tok]
                            if self._open_shadow_position(
                                "T2D_MENTIONS_AND_HAWKES_COUNTS", f"2D_{mid}_{c_2d['side']}", c_2d, tok, bk.midpoint, now_ts
                            ):
                                headroom = max(0.0, headroom - sf(c_2d["notional_usd"]))
                                self._emit_generic_barbell_live_signal(
                                    "T2D_MENTIONS_AND_HAWKES_COUNTS",
                                    sig_prefix="BB_T2D",
                                    cand=c_2d,
                                    m=m,
                                    eid=eid,
                                    tok=tok,
                                    category="culture",
                                    now_ts=now_ts,
                                )

            # 5d. Per-market Deribit IV `>= 88c` Crypto NO + 3km HRRR Weather NO + PCL-049 expansions
            for m in mkts:
                if self._eval_t2c_iv_and_t3a_market(
                    m, eid=eid, books=books, deribit_snap=deribit_snap, hrrr_max_c=hrrr_max_c,
                    now_ts=now_ts, metar_obs=metar_obs,
                ):
                    per_market_done.add(str(m.get("id") or ""))
                _m_id_5d = str(m.get("id") or "")
                if global_weather_ens and _m_id_5d and _m_id_5d not in gwx_done:
                    gwx_done.add(_m_id_5d)
                    self._eval_t3a_global_weather_market(
                        m, eid=eid, books=books, global_weather_ens=global_weather_ens,
                        now_ts=now_ts, metar_obs=metar_obs,
                    )
                if equity_vol_snap and _m_id_5d and _m_id_5d not in eq_done:
                    eq_done.add(_m_id_5d)
                    self._eval_t2e_equity_market(
                        m, eid=eid, books=books, equity_vol_snap=equity_vol_snap, now_ts=now_ts
                    )
                if altcoin_vol_snap and _m_id_5d and _m_id_5d not in alt_done:
                    alt_done.add(_m_id_5d)
                    self._eval_t2g_altcoin_market(
                        m, eid=eid, books=books, altcoin_vol_snap=altcoin_vol_snap, deribit_snap=deribit_snap, now_ts=now_ts
                    )

        # 5f. Coverage expansion: politics/geopolitics `0%`-fee "by...?" deadline ladders (same RV gates)
        for lev in ladder_events:
            leid = str(lev.get("id") or "")
            if not leid or leid in ladder_done:
                continue
            ladder_done.add(leid)
            self._eval_t2c_ladder_event(eid=leid, mkts=lev.get("markets") or [], books=books, now_ts=now_ts)

        # 5e. Coverage expansion: dedicated crypto-strike (incl. far-OTM rungs beyond the 24-market
        # slim cap) and US-station weather candidates, evaluated with the IDENTICAL gates.
        for m in list(crypto_markets) + list(weather_markets):
            mid_x = str(m.get("id") or "")
            if not mid_x or mid_x in per_market_done:
                continue
            per_market_done.add(mid_x)
            self._eval_t2c_iv_and_t3a_market(
                m,
                eid=str(m.get("_event_id") or mid_x),
                books=books,
                deribit_snap=deribit_snap,
                hrrr_max_c=hrrr_max_c,
                now_ts=now_ts,
                metar_obs=metar_obs,
            )

        # 5g. PCL-049 expansions: dedicated Global Ensemble Weather (`T3A_GLOBAL`), Equity/Commodity
        # (`T2E`), and Altcoin Conservative Vol (`T2G`) candidate pools.
        if global_weather_ens:
            for m in list(global_weather_markets) + list(weather_markets):
                mid_g = str(m.get("id") or "")
                if not mid_g or mid_g in gwx_done:
                    continue
                gwx_done.add(mid_g)
                self._eval_t3a_global_weather_market(
                    m, eid=str(m.get("_event_id") or mid_g), books=books,
                    global_weather_ens=global_weather_ens, now_ts=now_ts, metar_obs=metar_obs,
                )
        if equity_vol_snap:
            for m in equity_markets:
                mid_e = str(m.get("id") or "")
                if not mid_e or mid_e in eq_done:
                    continue
                eq_done.add(mid_e)
                self._eval_t2e_equity_market(
                    m, eid=str(m.get("_event_id") or mid_e), books=books,
                    equity_vol_snap=equity_vol_snap, now_ts=now_ts,
                )
        if altcoin_vol_snap:
            for m in altcoin_markets:
                mid_a = str(m.get("id") or "")
                if not mid_a or mid_a in alt_done:
                    continue
                alt_done.add(mid_a)
                self._eval_t2g_altcoin_market(
                    m, eid=str(m.get("_event_id") or mid_a), books=books,
                    altcoin_vol_snap=altcoin_vol_snap, deribit_snap=deribit_snap, now_ts=now_ts,
                )

        # 5h. PCL-050 Mega-Expansion evaluations (`T3E`, `T4A`, `T4B`, `T4C`, `T4D`, `T3C`, `T4G`, `T4H`, `T4I`)
        top_ev_mkts: List[Mapping[str, Any]] = []
        for ev in top_events:
            _eid_t = str(ev.get("id") or "")
            for m in (ev.get("markets") or []):
                if isinstance(m, Mapping):
                    if "_event_id" not in m and _eid_t:
                        m_copy = dict(m)
                        m_copy["_event_id"] = _eid_t
                        top_ev_mkts.append(m_copy)
                    else:
                        top_ev_mkts.append(m)

        # T3E Live Airport METAR Physical Daily-High Lock
        if metar_obs:
            metar_done: Set[str] = set()
            for m in list(metar_weather_markets) + list(global_weather_markets) + list(weather_markets) + top_ev_mkts:
                mid_m = str(m.get("id") or "")
                if not mid_m or mid_m in metar_done:
                    continue
                metar_done.add(mid_m)
                self._eval_t3e_metar_market(
                    m, eid=str(m.get("_event_id") or mid_m), books=books, metar_obs=metar_obs, now_ts=now_ts
                )

        # T4C Midrange (`0.18–0.85`) Deribit Smile-IV Pricing runs BEFORE T4B so Deribit IV takes priority
        # and suppresses any opposing T4B convexity signal on the same (market_id / underlying / strike).
        if deribit_snap:
            t4c_done: Set[str] = set()
            for m in list(crypto_ladder_markets) + list(crypto_markets) + list(altcoin_markets) + top_ev_mkts:
                mid_4c = str(m.get("id") or "")
                if not mid_4c or mid_4c in t4c_done:
                    continue
                t4c_done.add(mid_4c)
                self._eval_t4c_midrange_deribit_market(
                    m, eid=str(m.get("_event_id") or mid_4c), books=books, deribit_snap=deribit_snap, now_ts=now_ts
                )

        # T4A Range-vs-Above Parity & T4B Log-Strike Probit Convexity RV
        all_ladder_pool = (
            list(crypto_ladder_markets)
            + list(crypto_markets)
            + list(altcoin_markets)
            + list(equity_ladder_markets)
            + list(equity_markets)
            + top_ev_mkts
        )
        self._eval_t4a_and_t4b_ladders(all_ladder_pool, books=books, now_ts=now_ts, deribit_snap=deribit_snap)

        # T4D Favorite-Longshot-Bias NO (Taker NegRisk + 0%-Fee Maker Tail-NO across binary/NegRisk/geopolitics)
        # & T3C Event-Sibling Liquidity Vacuum
        flb_done: Set[str] = set()
        sib_done: Set[str] = set()
        for ev in list(flb_events) + list(ladder_events) + list(top_events):
            eid_ev = str(ev.get("id") or "")
            if not eid_ev:
                continue
            if eid_ev not in flb_done:
                flb_done.add(eid_ev)
                self._eval_t4d_flb_negrisk_event(ev, books=books, now_ts=now_ts)
            if eid_ev not in sib_done:
                sib_done.add(eid_ev)
                self._eval_t3c_sibling_vacuum_event(ev, books=books, now_ts=now_ts)

        # T4G Pre-Match Esports BO3 Cubic Internal Math RV
        for e_ev in esports_events:
            self._eval_t4g_esports_bo3_event(e_ev, books=books, now_ts=now_ts)

        # T4H Kalshi Institutional Public Oracle Lag -> 100% Polymarket Execution
        if kalshi_snap and (kalshi_snap.get("weather") or kalshi_snap.get("price") or kalshi_snap.get("sports")):
            self._eval_t4h_kalshi_oracle(
                weather_markets=list(metar_weather_markets) + list(weather_markets) + list(global_weather_markets) + top_ev_mkts,
                price_markets=list(crypto_ladder_markets) + list(crypto_markets) + top_ev_mkts,
                books=books,
                kalshi_snap=kalshi_snap,
                now_ts=now_ts,
                sports_events=sport_evs,
                espn_games=espn_games,
            )

        # T4I Final-36h High-Certainty Informed OBI Drift (Non-Sports/Weather/Crypto)
        t4i_done: Set[str] = set()
        for m in list(closing_markets) + top_ev_mkts:
            mid_4i = str(m.get("id") or "")
            if not mid_4i or mid_4i in t4i_done:
                continue
            t4i_done.add(mid_4i)
            self._eval_t4i_closing_drift_market(
                m, eid=str(m.get("_event_id") or mid_4i), books=books, now_ts=now_ts
            )

        # 5i. PCL-056 Wave-3 Profit-Prioritized Net-New Tracks (`T5A` .. `T5J`)
        if smart_money_cohorts:
            self._eval_t5a_smart_money(
                smart_money_cohorts=smart_money_cohorts,
                meta_by_mid=meta_by_mid,
                books=books,
                now_ts=now_ts,
            )

        _k_t5b_macro = list((kalshi_t5b_snap or {}).get("macro") or ())
        _k_t5b_sports = list((kalshi_snap or {}).get("sports") or ()) + list((kalshi_t5b_snap or {}).get("ext_sports") or ())
        _k_t5b_spreads = list((kalshi_snap or {}).get("sports_spreads") or ()) + list((kalshi_t5b_snap or {}).get("ext_spreads") or ())
        _k_t5b_totals = list((kalshi_snap or {}).get("sports_totals") or ()) + list((kalshi_t5b_snap or {}).get("ext_totals") or ())
        _k_t5b_weather = list((kalshi_snap or {}).get("weather") or ())
        _k_t5b_esports = list((kalshi_snap or {}).get("esports") or ())
        _k_t5b_props = list((kalshi_t5b_snap or {}).get("props") or ())
        if _k_t5b_macro or _k_t5b_sports or _k_t5b_spreads or _k_t5b_totals or _k_t5b_weather or _k_t5b_esports or _k_t5b_props:
            self._eval_t5b_kalshi_macro_and_maker(
                kalshi_macro=_k_t5b_macro,
                kalshi_sports=_k_t5b_sports,
                macro_events=list(macro_events) + list(top_events),
                sports_events=sport_evs,
                espn_games=espn_games,
                books=books,
                now_ts=now_ts,
                kalshi_spreads=_k_t5b_spreads,
                kalshi_totals=_k_t5b_totals,
                kalshi_weather=_k_t5b_weather,
                weather_markets=list(metar_weather_markets) + list(weather_markets) + list(global_weather_markets) + top_ev_mkts,
                kalshi_esports=_k_t5b_esports,
                esports_events=esports_events,
                kalshi_props=_k_t5b_props,
                prop_markets=list(prop_markets) + top_ev_mkts,
                commodity_markets=list(equity_markets) + list(equity_ladder_markets),
            )

        if _st_alt:
            self._eval_t5c_sports_alt_lines(alt_trees=_st_alt, books=books, now_ts=now_ts)

        if ornn_events and ornn_snap:
            self._eval_t5d_ornn_asian(ornn_events=ornn_events, ornn_snap=ornn_snap, books=books, now_ts=now_ts)

        self._eval_t5e_fed_and_sum_conv(
            fed_futures=fed_futures or {},
            macro_events=list(macro_events) + list(top_events),
            all_events=list(top_events) + list(macro_events) + list(flb_events),
            books=books,
            now_ts=now_ts,
        )

        if usgs_quakes:
            self._eval_t5f_accumulators(
                usgs_quakes=usgs_quakes,
                all_events=list(earthquake_events) + list(top_events),
                books=books,
                now_ts=now_ts,
            )

        if deribit_snap:
            self._eval_t5g_barrier_reflection(
                crypto_markets=list(crypto_barrier_markets) + list(crypto_ladder_markets) + list(crypto_markets) + list(altcoin_markets) + top_ev_mkts,
                deribit_snap=deribit_snap,
                books=books,
                now_ts=now_ts,
            )

        if esports_events or _st_ufc or _st_ten:
            self._eval_t5h_combat_and_esports_trees(
                esports_events=esports_events,
                ufc_events=_st_ufc,
                tennis_events=_st_ten,
                books=books,
                now_ts=now_ts,
            )

        t5ij_done: Set[str] = set()
        for ev in list(flb_events) + list(ladder_events) + list(macro_events) + list(top_events):
            eid_5 = str(ev.get("id") or "")
            if not eid_5 or eid_5 in t5ij_done:
                continue
            t5ij_done.add(eid_5)
            self._eval_t5i_negrisk_spillover(ev, books=books, now_ts=now_ts)
            self._eval_t5j_behavioral_maker(ev, books=books, now_ts=now_ts)

        # PCL-098: Mid-cycle flush once all promoted live tracks (T2C..T5J) finish evaluating on fresh
        # books so live Bellman exits do not wait behind slow shadow-only T6*..T9*/R0_* tracks (0 extra HTTP).
        self._persist_live_fair_probs(now_ts)

        # 5j. PCL-073 Wave-4 Orthogonal Zero-Parameter Surface & Tree Tracks (`T6A` .. `T6E`)
        if soccer_paired_events:
            self._eval_t6a_soccer_trees(soccer_paired_events=soccer_paired_events, books=books, now_ts=now_ts)

        _hit_bar_mkts: List[Mapping[str, Any]] = []
        for hev in hit_barrier_events:
            _heid = str(hev.get("id") or "")
            _htitle = str(hev.get("title") or "")
            for hm in (hev.get("markets") or []):
                if isinstance(hm, Mapping):
                    hm_c = dict(hm)
                    hm_c.setdefault("_event_id", _heid)
                    hm_c.setdefault("_event_title", _htitle)
                    _hit_bar_mkts.append(hm_c)
        self._eval_t6b_barrier_surfaces(
            barrier_markets=_hit_bar_mkts + list(crypto_barrier_markets) + list(crypto_ladder_markets) + list(crypto_markets) + list(altcoin_markets) + list(equity_ladder_markets) + list(equity_markets) + top_ev_mkts,
            deribit_snap=deribit_snap,
            equity_vol_snap=equity_vol_snap,
            books=books,
            now_ts=now_ts,
        )

        if ornn_events and ornn_snap:
            self._eval_t6c_ornn_surfaces(ornn_events=ornn_events, ornn_snap=ornn_snap, books=books, now_ts=now_ts)

        if _st_alt or sport_evs:
            self._eval_t6d_ml_spread_triangles(game_events=list(_st_alt) + list(sport_evs), books=books, now_ts=now_ts)

        self._eval_t6e_partition_splines(
            candidate_events=list(top_events) + list(flb_events) + list(earthquake_events) + list(macro_events),
            books=books,
            now_ts=now_ts,
        )

        # 5k. PCL-074 Wave-5 Creative High-Velocity Profit-Maximizing Tracks (`T7A` .. `T7F`)
        if esports_events:
            self._eval_t7a_esports_live_triangles(esports_events=esports_events, books=books, now_ts=now_ts)

        if _st_alt or soccer_paired_events:
            self._eval_t7b_halftime_and_team_totals(
                alt_trees=_st_alt,
                soccer_paired_events=soccer_paired_events,
                books=books,
                now_ts=now_ts,
            )

        if kalshi_t7c_snap:
            self._eval_t7c_kalshi_extended_oracle(
                kalshi_t7c_snap=kalshi_t7c_snap,
                prop_markets=list(prop_markets) + top_ev_mkts,
                alt_trees=_st_alt,
                soccer_paired_events=soccer_paired_events,
                books=books,
                now_ts=now_ts,
                espn_games=espn_games,
            )

        self._eval_t7d_survival_and_fdv_surfaces(
            candidate_events=list(t7d_events) + list(ladder_events) + list(top_events),
            books=books,
            now_ts=now_ts,
        )

        if t7e_snap and deribit_snap:
            self._eval_t7e_updown_and_partitions(
                t7e_snap=t7e_snap,
                deribit_snap=deribit_snap,
                books=books,
                now_ts=now_ts,
            )

        if deribit_snap:
            self._eval_t7f_cross_asset_btc_surface(
                crypto_pool=_hit_bar_mkts + list(crypto_barrier_markets) + list(crypto_ladder_markets) + list(crypto_markets) + list(altcoin_markets) + top_ev_mkts,
                deribit_snap=deribit_snap,
                altcoin_vol_snap=altcoin_vol_snap,
                books=books,
                now_ts=now_ts,
            )

        # 5l. PCL-091 Wave-7 Uncorrelated Shadow Tracks (`T8A` .. `T8D`)
        if kalshi_wave7_snap:
            self._eval_t8a_kalshi_extended_esports(
                kalshi_wave7_snap=kalshi_wave7_snap,
                esports_events=esports_events,
                books=books,
                now_ts=now_ts,
            )
            self._eval_t8b_kalshi_tennis(
                kalshi_wave7_snap=kalshi_wave7_snap,
                tennis_events=_st_ten,
                books=books,
                now_ts=now_ts,
            )
            self._eval_t8c_kalshi_eu_soccer_ext_and_3way(
                kalshi_wave7_snap=kalshi_wave7_snap,
                soccer_paired_events=soccer_paired_events,
                books=books,
                now_ts=now_ts,
            )
        if _st_ten:
            self._eval_t8d_tennis_tree_rv(
                tennis_events=_st_ten,
                books=books,
                now_ts=now_ts,
            )

        # 5m. PCL-095 Wave-8 High-ROI Uncorrelated Shadow Tracks (`T9J`, `T9K`, `T9L`, `T9E`)
        if equity_vol_snap or yahoo_vol_indices:
            self._eval_t9j_equity_commodity_skew(
                equity_pool=list(equity_ladder_markets) + list(equity_markets) + top_ev_mkts,
                equity_vol_snap=equity_vol_snap or {},
                yahoo_vol_indices=yahoo_vol_indices or {},
                books=books,
                now_ts=now_ts,
            )
        if deribit_snap or multi_venue_opt_snap:
            self._eval_t9k_multi_venue_crypto_smile(
                crypto_pool=list(crypto_ladder_markets) + list(crypto_markets) + list(altcoin_markets) + top_ev_mkts,
                deribit_snap=deribit_snap or {},
                multi_venue_opt_snap=multi_venue_opt_snap or {},
                books=books,
                now_ts=now_ts,
            )
        self._eval_t9l_sibling_snapback(
            events=list(top_events) + list(flb_events) + list(ladder_events) + list(macro_events) + list(movie_events),
            books=books,
            now_ts=now_ts,
        )
        if kalshi_wave8_snap:
            self._eval_t9e_kalshi_movies_tech_ndx(
                kalshi_wave8_snap=kalshi_wave8_snap,
                movie_events=movie_events,
                equity_pool=list(equity_ladder_markets) + list(equity_markets),
                top_ev_mkts=top_ev_mkts,
                books=books,
                now_ts=now_ts,
            )

        _bo_ev_mkts: List[Mapping[str, Any]] = []
        for _mev in movie_events or ():
            _meid = str(_mev.get("id") or "")
            for _mm in (_mev.get("markets") or []):
                if isinstance(_mm, Mapping):
                    _mc = dict(_mm) if "_event_id" not in _mm else _mm
                    if isinstance(_mc, dict) and _meid:
                        _mc["_event_id"] = _meid
                    _bo_ev_mkts.append(_mc)

        # PCL-077 Wave-6 + PCL-091 Wave-7 + PCL-095 Wave-8 Pure-R0 Shadow Tournament (`R0_01`..`R0_36`)
        self._eval_r0_tournament_models(
            now_ts=now_ts,
            books=books,
            top_events=top_events,
            top_ev_mkts=top_ev_mkts,
            crypto_markets=crypto_markets,
            crypto_ladder_markets=crypto_ladder_markets,
            crypto_barrier_markets=crypto_barrier_markets,
            hit_barrier_events=hit_barrier_events,
            altcoin_markets=altcoin_markets,
            equity_markets=equity_markets,
            equity_ladder_markets=equity_ladder_markets,
            ladder_events=ladder_events,
            t7d_events=t7d_events,
            t7e_snap=t7e_snap or {},
            flb_events=flb_events,
            ornn_events=ornn_events,
            ornn_snap=ornn_snap,
            macro_events=macro_events,
            earthquake_events=earthquake_events,
            usgs_quakes=usgs_quakes,
            xtracker_windows=xtracker_windows,
            weather_markets=weather_markets,
            global_weather_markets=global_weather_markets,
            metar_weather_markets=metar_weather_markets,
            metar_obs=metar_obs,
            sports_events=sports_events,
            sports_tree_snap=sports_tree_snap or {},
            soccer_paired_events=soccer_paired_events,
            esports_events=esports_events,
            espn_games=espn_games,
            closing_markets=closing_markets,
            newest_markets=newest_markets,
            smart_money_markets=smart_money_markets,
            deribit_snap=deribit_snap or {},
            altcoin_vol_snap=altcoin_vol_snap or {},
            equity_vol_snap=equity_vol_snap or {},
            prop_markets=list(prop_markets) + top_ev_mkts,
            box_office_snap=box_office_snap or {},
            steam_counts=steam_counts or {},
            box_office_markets=_bo_ev_mkts,
        )

        if self._cycle_track_diag:
            fh_d = self.state.setdefault("feed_health", {})
            if isinstance(fh_d, dict):
                fh_d["track_reject_diag"] = {k: v for k, v in self._cycle_track_diag.items() if v}

        self.state["cycle_count"] = int(self.state.get("cycle_count", 0)) + 1
        self.state["updated_ts"] = now_ts
        self.state["updated_utc"] = _utc_iso(now_ts)
        self.state["rss_mib"] = measure_rss_mib()
        self._persist_live_fair_probs(now_ts)
        self.persist()
        return {"cycle": self.state["cycle_count"], "settled": settled_cnt, "rss_mib": self.state["rss_mib"]}

    def _match_sports_events(
        self,
        espn_games: Sequence[Mapping[str, Any]],
        events: Sequence[Mapping[str, Any]],
        *,
        states: Tuple[str, ...] = ("PREGAME", "PAUSE", "LIVE"),
    ) -> List[Tuple[Mapping[str, Any], Mapping[str, Any]]]:
        pairs: List[Tuple[Mapping[str, Any], Mapping[str, Any]]] = []
        for g in espn_games:
            if g.get("game_state") not in states:
                continue
            for ev in events:
                if match_game_to_event_title(str(ev.get("title") or ""), g):
                    pairs.append((g, ev))
        return pairs

    def request_stop(self) -> None:
        self._stop_event.set()

    def _is_stop_requested(self, should_stop: Optional[Callable[[], bool]] = None) -> bool:
        return self._stop_event.is_set() or (callable(should_stop) and bool(should_stop()))

    def _check_coop_stop(self, should_stop: Optional[Callable[[], bool]] = None) -> None:
        if self._is_stop_requested(should_stop):
            raise BarbellStopRequested("Cooperative shutdown requested during BarbellShadowArena live cycle")

    def run_live_cycle(
        self,
        *,
        should_stop: Optional[Callable[[], bool]] = None,
        http_timeout_cap_sec: float = 5.0,
    ) -> Dict[str, Any]:
        tok_stop = _COOP_STOP_CHECK_CTX.set(lambda: self._is_stop_requested(should_stop))
        tok_tcap = _HTTP_TIMEOUT_CAP_CTX.set(
            float(http_timeout_cap_sec) if http_timeout_cap_sec and float(http_timeout_cap_sec) > 0.0 else None
        )
        try:
            return self._run_live_cycle_impl(should_stop=should_stop)
        except BarbellStopRequested:
            return {
                "cycle": int(self.state.get("cycle_count", 0)),
                "settled": 0,
                "rss_mib": measure_rss_mib(),
                "stopped": True,
            }
        finally:
            _COOP_STOP_CHECK_CTX.reset(tok_stop)
            _HTTP_TIMEOUT_CAP_CTX.reset(tok_tcap)
            trim_memory()

    def run_live_fast_refresh(
        self,
        *,
        should_stop: Optional[Callable[[], bool]] = None,
        http_timeout_cap_sec: float = 5.0,
        books_override: Optional[Mapping[str, L2BookSnapshot]] = None,
    ) -> Dict[str, Any]:
        """
        PCL-095 / PCL-103 (`#1` Fast-Loop Live Decoupling): Sub-10s lightweight refresh strictly for the
        dynamically promoted live-graduated tracks (`self._active_promoted_live_tracks()`, including Wave-7/8
        canaries `T7A`/`T8A`/`T8B`/`T8D`/`T9J`/`T9K`), executed on `--interval-sec 45` ticks between full cycles.
          - Refreshes fast live oracles (`Deribit >= 35s`, `Kalshi core >= 40s`, `Kalshi T5B >= 75s`) and any
            already-initialized (`cache_ts > 0`) promoted Wave-7/8 oracle caches (`Kalshi Wave7 >= 180s`,
            `Multi-Venue Crypto >= 180s`, `Yahoo Vol Indices >= 180s`, `Equity/Commodity Vol >= 300s`).
          - Fetches ONLY live-track + open/resting position CLOB tokens (`chunk_size=100`, `max_workers=3`).
          - Atomically updates `barbell_live_fair_probs.json` (fresh Bellman exit `p_curr`!) and emits
            any new promoted-track signals into `live_graduated_signals.jsonl` so 120s TTLs never expire.
          - Does NOT evaluate unpromoted shadow-only tracks or rewrite full `barbell_shadow_state.json`.
        """
        ctx = getattr(self, "_last_live_refresh_ctx", None)
        if not isinstance(ctx, Mapping) or not ctx.get("live_tokens"):
            return {
                "fast_refresh": False,
                "skipped": True,
                "reason": "no_ctx",
                "cycle": int(self.state.get("cycle_count", 0)),
                "rss_mib": measure_rss_mib(),
            }
        t0 = time.monotonic()
        tok_stop = _COOP_STOP_CHECK_CTX.set(lambda: self._is_stop_requested(should_stop))
        tok_tcap = _HTTP_TIMEOUT_CAP_CTX.set(
            float(http_timeout_cap_sec) if http_timeout_cap_sec and float(http_timeout_cap_sec) > 0.0 else None
        )
        try:
            self._check_coop_stop(should_stop)
            now_ts = time.time()
            prom_tracks = self._active_promoted_live_tracks()
            if books_override is None:
                if now_ts - self._deribit_cache[0] >= 35.0:
                    self._check_coop_stop(should_stop)
                    try:
                        _d_new = fetch_deribit_iv_snapshot()
                        if _d_new:
                            self._deribit_cache = (now_ts, _d_new)
                    except BarbellStopRequested:
                        raise
                    except Exception:
                        pass
                if now_ts - self._kalshi_cache[0] >= 40.0:
                    self._check_coop_stop(should_stop)
                    try:
                        _k_new = fetch_kalshi_oracle_snapshot(now_ts)
                        if _k_new and any(_k_new.get(k) for k in ("weather", "price", "sports", "esports")):
                            self._kalshi_cache = (now_ts, _k_new)
                    except BarbellStopRequested:
                        raise
                    except Exception:
                        pass
                # PCL-098: Keep live T5B macro / ext_sports / props oracle fresh between full cycles (>=75s polite TTL).
                if now_ts - self._kalshi_t5b_cache[0] >= 75.0:
                    self._check_coop_stop(should_stop)
                    try:
                        _kt5_fast = fetch_kalshi_t5b_macro_and_ext_sports(now_ts)
                        if _kt5_fast and any(
                            _kt5_fast.get(k) for k in ("macro", "ext_sports", "ext_spreads", "ext_totals", "props")
                        ):
                            self._kalshi_t5b_cache = (now_ts, _kt5_fast)
                        elif self._kalshi_t5b_cache[1]:
                            self._kalshi_t5b_cache = (now_ts - 45.0, self._kalshi_t5b_cache[1])
                    except BarbellStopRequested:
                        raise
                    except Exception:
                        if self._kalshi_t5b_cache[1]:
                            self._kalshi_t5b_cache = (now_ts - 45.0, self._kalshi_t5b_cache[1])
                # PCL-103 / PCL-106: Politely refresh Wave-7/8 oracles between slow 88-track cycles
                # (only when already initialized `ts > 0` so unseeded unit tests make zero extra HTTP calls).
                # PCL-106: Even when T8A/T9J/T9K are paused back to shadow-only, keep their initialized
                # oracle caches fresh while live open positions exist so held positions retain salvage/TP feeds.
                _open_pre_mids, _, _ = self._load_live_open_and_quoted_market_and_token_ids()
                _has_live_open_pre = bool(_open_pre_mids)
                if (
                    self._equity_vol_cache[0] > 0.0
                    and (
                        "T2E_EQUITY_COMMODITY_IV_NO" in prom_tracks
                        or "T9J_EQUITY_COMMODITY_MIDRANGE_SKEW_RV" in prom_tracks
                        or _has_live_open_pre
                    )
                    and (now_ts - self._equity_vol_cache[0] >= 300.0)
                ):
                    self._check_coop_stop(should_stop)
                    try:
                        _eq_new = fetch_yahoo_equity_commodity_vol_snapshot()
                        if _eq_new:
                            self._equity_vol_cache = (now_ts, _eq_new)
                        else:
                            self._equity_vol_cache = (now_ts - 180.0, self._equity_vol_cache[1])
                    except BarbellStopRequested:
                        raise
                    except Exception:
                        self._equity_vol_cache = (now_ts - 180.0, self._equity_vol_cache[1])
                if (
                    self._kalshi_wave7_cache[0] > 0.0
                    and (
                        any(
                            t in prom_tracks
                            for t in (
                                "T8A_KALSHI_EXTENDED_ESPORTS_ORACLE",
                                "T8B_KALSHI_TENNIS_SHARP_ORACLE",
                                "T8C_KALSHI_EU_SOCCER_EXTENDED_AND_3WAY_ORACLE",
                            )
                        )
                        or _has_live_open_pre
                    )
                    and (now_ts - self._kalshi_wave7_cache[0] >= 180.0)
                ):
                    self._check_coop_stop(should_stop)
                    try:
                        _kw7_new = fetch_kalshi_wave7_oracle_snapshot(
                            now_ts,
                            prev_snap=self._kalshi_wave7_cache[1],
                        )
                        if any(
                            _kw7_new.get(k)
                            for k in (
                                "esports_cod",
                                "esports_maps",
                                "esports_spreads",
                                "tennis_ml",
                                "tennis_sets",
                                "eu_soccer_ext",
                                "eu_soccer_3way",
                            )
                        ):
                            self._kalshi_wave7_cache = (now_ts, _kw7_new)
                        else:
                            self._kalshi_wave7_cache = (now_ts - 90.0, self._kalshi_wave7_cache[1])
                    except BarbellStopRequested:
                        raise
                    except Exception:
                        self._kalshi_wave7_cache = (now_ts - 90.0, self._kalshi_wave7_cache[1])
                if (
                    self._mv_opt_cache[0] > 0.0
                    and ("T9K_MULTI_VENUE_CRYPTO_SMILE_CONSENSUS" in prom_tracks or _has_live_open_pre)
                    and (now_ts - self._mv_opt_cache[0] >= 180.0)
                ):
                    self._check_coop_stop(should_stop)
                    try:
                        _mv_new = fetch_multi_venue_crypto_options_snapshot(
                            now_ts,
                            prev_snap=self._mv_opt_cache[1],
                        )
                        if _mv_new.get("OKX") or _mv_new.get("BYBIT"):
                            self._mv_opt_cache = (now_ts, _mv_new)
                        else:
                            self._mv_opt_cache = (now_ts - 90.0, self._mv_opt_cache[1])
                    except BarbellStopRequested:
                        raise
                    except Exception:
                        self._mv_opt_cache = (now_ts - 90.0, self._mv_opt_cache[1])
                if (
                    self._yahoo_vol_idx_cache[0] > 0.0
                    and ("T9J_EQUITY_COMMODITY_MIDRANGE_SKEW_RV" in prom_tracks or _has_live_open_pre)
                    and (now_ts - self._yahoo_vol_idx_cache[0] >= 180.0)
                ):
                    self._check_coop_stop(should_stop)
                    try:
                        _yv_new = fetch_yahoo_macro_vol_indices(
                            now_ts,
                            prev_snap=self._yahoo_vol_idx_cache[1],
                        )
                        if _yv_new:
                            self._yahoo_vol_idx_cache = (now_ts, _yv_new)
                        else:
                            self._yahoo_vol_idx_cache = (now_ts - 90.0, self._yahoo_vol_idx_cache[1])
                    except BarbellStopRequested:
                        raise
                    except Exception:
                        self._yahoo_vol_idx_cache = (now_ts - 90.0, self._yahoo_vol_idx_cache[1])
            _open_fast_mids, _quote_fast_mids, _live_open_raw_toks = (
                self._load_live_open_and_quoted_market_and_token_ids()
            )
            _pinned_fast_mids = _open_fast_mids | _quote_fast_mids

            def _merge_pinned_pool(
                base_items: Sequence[Mapping[str, Any]],
                extra_items: Sequence[Mapping[str, Any]],
                cap: int,
                *,
                is_event: bool,
            ) -> List[Mapping[str, Any]]:
                base_list = list(base_items)
                if not _pinned_fast_mids or not extra_items:
                    return base_list
                if is_event:
                    base_eids = {str(x.get("id") or "") for x in base_list if isinstance(x, Mapping)}
                    matched_extra = [
                        ev for ev in extra_items
                        if isinstance(ev, Mapping)
                        and str(ev.get("id") or "") not in base_eids
                        and any(
                            isinstance(m, Mapping) and str(m.get("id") or "") in _pinned_fast_mids
                            for m in (ev.get("markets") or ())
                        )
                    ]
                    if not matched_extra:
                        return base_list
                    eff_cap = max(int(cap), len(base_list))
                    return _pin_events_by_market_ids(matched_extra + base_list, eff_cap, _pinned_fast_mids)
                base_mids = {str(x.get("id") or "") for x in base_list if isinstance(x, Mapping)}
                matched_extra_m = [
                    m for m in extra_items
                    if isinstance(m, Mapping)
                    and str(m.get("id") or "") in _pinned_fast_mids
                    and str(m.get("id") or "") not in base_mids
                ]
                if not matched_extra_m:
                    return base_list
                eff_cap = max(int(cap), len(base_list))
                return _pin_markets_by_ids(matched_extra_m + base_list, eff_cap, _pinned_fast_mids)

            _esp_fast = _merge_pinned_pool(ctx.get("esports_events") or (), self._esports_cache[1], 14, is_event=True)
            _ufc_fast = _merge_pinned_pool(ctx.get("ufc_events") or (), (self._sports_tree_cache[1] or {}).get("ufc") or (), 6, is_event=True)
            _ten_fast = _merge_pinned_pool(ctx.get("tennis_events") or (), (self._sports_tree_cache[1] or {}).get("tennis") or (), 10, is_event=True)
            _mac_fast = _merge_pinned_pool(ctx.get("macro_events") or (), self._macro_ev_cache[1], 10, is_event=True)
            _spt_fast = _merge_pinned_pool(ctx.get("sport_evs") or (), self._sports_cache[1], 18, is_event=True)
            _prp_fast = _merge_pinned_pool(ctx.get("prop_markets") or (), self._prop_mkts_cache[1], 44, is_event=False)
            _t5j_fast = _merge_pinned_pool(ctx.get("t5j_events") or (), self._ladder_cache[1], 20, is_event=True)
            _crp_fast = _merge_pinned_pool(ctx.get("crypto_pool") or (), ctx.get("extra_crypto_mkts") or (), 130, is_event=False)
            _cbar_fast = _merge_pinned_pool(ctx.get("crypto_barrier_markets") or (), ctx.get("extra_crypto_bar_mkts") or (), 40, is_event=False)
            _eq_fast = _merge_pinned_pool(ctx.get("equity_pool") or (), ctx.get("extra_equity_mkts") or (), 70, is_event=False)
            _met_fast = _merge_pinned_pool(ctx.get("metar_pool") or (), ctx.get("extra_metar_mkts") or (), 50, is_event=False)
            _t9k_extra = list(ctx.get("t9k_extra_mkts") or ())
            _t9j_extra = list(ctx.get("t9j_extra_mkts") or ())

            _dyn_pinned_toks: List[str] = (
                _collect_pinned_market_tokens(
                    markets=_crp_fast + _cbar_fast + _eq_fast + _met_fast + _prp_fast + _t9k_extra + _t9j_extra,
                    events=_esp_fast + _spt_fast + _mac_fast + _ufc_fast + _ten_fast + _t5j_fast,
                    pinned_mids=_pinned_fast_mids,
                    max_tokens=200,
                    include_event_siblings=True,
                )
                if _pinned_fast_mids
                else []
            )
            toks_req: List[str] = (
                list(ctx.get("live_open_tokens") or ())
                + list(_live_open_raw_toks)
                + _dyn_pinned_toks
                + list(ctx.get("live_tokens") or ())
            )
            for ptid in prom_tracks:
                ptr = (self.state.get("tracks") or {}).get(ptid) or {}
                for pos in (ptr.get("open_positions") or {}).values():
                    for tk_k in ("token_id", "yes_token", "no_token"):
                        tv = str(pos.get(tk_k) or "")
                        if tv:
                            toks_req.append(tv)
                for rq in (ptr.get("resting_quotes") or {}).values():
                    tv = str(rq.get("token_id") or "")
                    if tv:
                        toks_req.append(tv)
            toks_uniq = list(dict.fromkeys(t for t in toks_req if t))[:650]
            self._check_coop_stop(should_stop)
            eval_ts = time.time()
            fast_books = (
                dict(books_override)
                if books_override is not None
                else fetch_clob_books_batch(toks_uniq, eval_ts, chunk_size=DEFAULT_CLOB_BOOKS_CHUNK_SIZE, max_workers=DEFAULT_CLOB_BOOKS_MAX_WORKERS)
            )
            if not fast_books:
                return {
                    "fast_refresh": True,
                    "skipped": True,
                    "reason": "empty_books",
                    "cycle": int(self.state.get("cycle_count", 0)),
                    "books_requested": len(toks_uniq),
                    "books_fetched": 0,
                    "elapsed_sec": round(time.monotonic() - t0, 2),
                    "rss_mib": measure_rss_mib(),
                }

            der_snap = self._deribit_cache[1]
            eq_snap = self._equity_vol_cache[1]
            met_obs = self._metar_cache[1]
            kal_snap = self._kalshi_cache[1]
            kal_t5b = self._kalshi_t5b_cache[1]
            espn_g = self._espn_cache[1]
            kal_w7 = self._kalshi_wave7_cache[1]
            mv_opt = self._mv_opt_cache[1]
            yv_idx = self._yahoo_vol_idx_cache[1]

            if "T3E_LIVE_METAR_WEATHER_LOCK" in prom_tracks and met_obs:
                for m in _met_fast:
                    mid_m = str(m.get("id") or "")
                    if mid_m:
                        self._eval_t3e_metar_market(m, eid=str(m.get("_event_id") or mid_m), books=fast_books, metar_obs=met_obs, now_ts=eval_ts)
            if "T4C_MIDRANGE_DERIBIT_IV_SKEW" in prom_tracks and der_snap:
                for m in _crp_fast:
                    mid_c = str(m.get("id") or "")
                    if mid_c:
                        self._eval_t4c_midrange_deribit_market(m, eid=str(m.get("_event_id") or mid_c), books=fast_books, deribit_snap=der_snap, now_ts=eval_ts)
            if "T2C_DERIBIT_IV_AND_MACRO_LADDERS" in prom_tracks and der_snap:
                for m in _crp_fast:
                    mid_c = str(m.get("id") or "")
                    if mid_c:
                        self._eval_t2c_iv_and_t3a_market(m, eid=str(m.get("_event_id") or mid_c), books=fast_books, deribit_snap=der_snap, hrrr_max_c={}, now_ts=eval_ts, metar_obs=met_obs)
            if "T2E_EQUITY_COMMODITY_IV_NO" in prom_tracks and eq_snap:
                for m in _eq_fast:
                    mid_e = str(m.get("id") or "")
                    if mid_e:
                        self._eval_t2e_equity_market(m, eid=str(m.get("_event_id") or mid_e), books=fast_books, equity_vol_snap=eq_snap, now_ts=eval_ts)
            if "T4G_ESPORTS_BO3_MATH_RV" in prom_tracks:
                for e_ev in _esp_fast:
                    self._eval_t4g_esports_bo3_event(e_ev, books=fast_books, now_ts=eval_ts)
            if "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV" in prom_tracks and der_snap:
                self._eval_t5g_barrier_reflection(
                    crypto_markets=list(_cbar_fast) + list(_crp_fast),
                    deribit_snap=der_snap, books=fast_books, now_ts=eval_ts,
                )
            if "T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES" in prom_tracks:
                if _esp_fast or _ufc_fast or _ten_fast:
                    self._eval_t5h_combat_and_esports_trees(
                        esports_events=_esp_fast, ufc_events=_ufc_fast, tennis_events=_ten_fast,
                        books=fast_books, now_ts=eval_ts,
                    )
            if "T5B_KALSHI_MACRO_AND_MAKER_ORACLE" in prom_tracks:
                km = list((kal_t5b or {}).get("macro") or ())
                ks = list((kal_snap or {}).get("sports") or ()) + list((kal_t5b or {}).get("ext_sports") or ())
                ksp = list((kal_snap or {}).get("sports_spreads") or ()) + list((kal_t5b or {}).get("ext_spreads") or ())
                kto = list((kal_snap or {}).get("sports_totals") or ()) + list((kal_t5b or {}).get("ext_totals") or ())
                kesp = list((kal_snap or {}).get("esports") or ())
                kpr = list((kal_t5b or {}).get("props") or ())
                if km or ks or ksp or kto or kesp or kpr:
                    self._eval_t5b_kalshi_macro_and_maker(
                        kalshi_macro=km, kalshi_sports=ks,
                        macro_events=_mac_fast,
                        sports_events=_spt_fast,
                        espn_games=espn_g, books=fast_books, now_ts=eval_ts,
                        kalshi_spreads=ksp, kalshi_totals=kto, kalshi_weather=[],
                        weather_markets=[], kalshi_esports=kesp,
                        esports_events=_esp_fast,
                        kalshi_props=kpr, prop_markets=_prp_fast,
                        commodity_markets=_eq_fast,
                    )
            if "T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY" in prom_tracks:
                for ev_j in _t5j_fast:
                    self._eval_t5j_behavioral_maker(ev_j, books=fast_books, now_ts=eval_ts)
            # PCL-103: Refresh all 6 PCL-102 live canary tracks in intermediate 45s fast-refresh ticks
            # so working quotes & fair probs never suffer >120s signal expiry or >300s purge gaps!
            _has_live_open_eval = bool(_open_fast_mids)
            if "T7A_ESPORTS_LIVE_MAP1_AND_SERIES_TRIANGLE_RV" in prom_tracks and _esp_fast:
                self._eval_t7a_esports_live_triangles(
                    esports_events=_esp_fast, books=fast_books, now_ts=eval_ts,
                )
            if ("T8A_KALSHI_EXTENDED_ESPORTS_ORACLE" in prom_tracks or _has_live_open_eval) and kal_w7 and _esp_fast:
                self._eval_t8a_kalshi_extended_esports(
                    kalshi_wave7_snap=kal_w7,
                    esports_events=_esp_fast,
                    books=fast_books,
                    now_ts=eval_ts,
                    fair_prob_only=("T8A_KALSHI_EXTENDED_ESPORTS_ORACLE" not in prom_tracks),
                )
            if "T8B_KALSHI_TENNIS_SHARP_ORACLE" in prom_tracks and kal_w7 and _ten_fast:
                self._eval_t8b_kalshi_tennis(
                    kalshi_wave7_snap=kal_w7, tennis_events=_ten_fast, books=fast_books, now_ts=eval_ts,
                )
            if "T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV" in prom_tracks and _ten_fast:
                self._eval_t8d_tennis_tree_rv(
                    tennis_events=_ten_fast, books=fast_books, now_ts=eval_ts,
                )
            if ("T9J_EQUITY_COMMODITY_MIDRANGE_SKEW_RV" in prom_tracks or _has_live_open_eval) and (eq_snap or yv_idx):
                _t9j_pool_fast = list(_eq_fast) + _t9j_extra
                if _t9j_pool_fast:
                    self._eval_t9j_equity_commodity_skew(
                        equity_pool=_t9j_pool_fast,
                        equity_vol_snap=eq_snap or {},
                        yahoo_vol_indices=yv_idx or {},
                        books=fast_books,
                        now_ts=eval_ts,
                        fair_prob_only=("T9J_EQUITY_COMMODITY_MIDRANGE_SKEW_RV" not in prom_tracks),
                    )
            if ("T9K_MULTI_VENUE_CRYPTO_SMILE_CONSENSUS" in prom_tracks or _has_live_open_eval) and (der_snap or mv_opt):
                _t9k_pool_fast = list(_crp_fast) + _t9k_extra
                if _t9k_pool_fast:
                    self._eval_t9k_multi_venue_crypto_smile(
                        crypto_pool=_t9k_pool_fast,
                        deribit_snap=der_snap or {},
                        multi_venue_opt_snap=mv_opt or {},
                        books=fast_books,
                        now_ts=eval_ts,
                        fair_prob_only=("T9K_MULTI_VENUE_CRYPTO_SMILE_CONSENSUS" not in prom_tracks),
                    )

            self._persist_live_fair_probs(eval_ts)
            self._fast_refresh_count = int(getattr(self, "_fast_refresh_count", 0)) + 1
            self._last_fast_refresh_ts = eval_ts
            return {
                "fast_refresh": True,
                "fast_refresh_count": self._fast_refresh_count,
                "cycle": int(self.state.get("cycle_count", 0)),
                "books_requested": len(toks_uniq),
                "books_fetched": len(fast_books),
                "elapsed_sec": round(time.monotonic() - t0, 2),
                "rss_mib": measure_rss_mib(),
            }
        except BarbellStopRequested:
            return {
                "fast_refresh": True,
                "stopped": True,
                "cycle": int(self.state.get("cycle_count", 0)),
                "rss_mib": measure_rss_mib(),
            }
        finally:
            _COOP_STOP_CHECK_CTX.reset(tok_stop)
            _HTTP_TIMEOUT_CAP_CTX.reset(tok_tcap)
            trim_memory()

    def _maybe_run_midcycle_fast_refresh(
        self,
        *,
        should_stop: Optional[Callable[[], bool]] = None,
        min_age_sec: float = 35.0,
    ) -> Optional[Dict[str, Any]]:
        """
        PCL-101: Keep promoted live maker signals (`live_graduated_signals.jsonl`) and Bellman fair
        probs fresh during slow 140s-200s full 88-track cycles so resting `GTRN_Q_*` quotes NEVER
        miss `_confirming_same_px` (`<= 120s`) and churn Rank #1 FIFO queue priority.
        """
        if getattr(self, "_in_midcycle_fast_refresh", False):
            return None
        if self._is_stop_requested(should_stop):
            return None
        ctx = getattr(self, "_last_live_refresh_ctx", None)
        if not isinstance(ctx, Mapping) or not ctx.get("live_tokens"):
            return None
        last_live_ts = max(
            sf(getattr(self, "_last_fast_refresh_ts", 0.0), 0.0),
            sf(getattr(self, "_last_live_signals_eval_ts", 0.0), 0.0),
        )
        if last_live_ts <= 0.0:
            return None
        if (time.time() - last_live_ts) < max(10.0, float(min_age_sec)):
            return None
        self._in_midcycle_fast_refresh = True
        try:
            res_mc = self.run_live_fast_refresh(should_stop=should_stop)
        finally:
            self._in_midcycle_fast_refresh = False
        if isinstance(res_mc, Mapping) and res_mc.get("stopped"):
            self._check_coop_stop(should_stop)
            raise BarbellStopRequested()
        return res_mc

    def _run_live_cycle_impl(
        self,
        *,
        should_stop: Optional[Callable[[], bool]] = None,
    ) -> Dict[str, Any]:
        self._check_coop_stop(should_stop)
        now_ts = time.time()
        # Refresh cached public feeds gently (Turbo 45s arena cadence)
        if now_ts - self._deribit_cache[0] >= 40.0:
            self._check_coop_stop(should_stop)
            _der_new = fetch_deribit_iv_snapshot()
            if _der_new:
                self._deribit_cache = (now_ts, _der_new)
            elif self._deribit_cache[1]:
                self._deribit_cache = (now_ts - 20.0, self._deribit_cache[1])
        if now_ts - self._sports_cache[0] >= 60.0:
            self._check_coop_stop(should_stop)
            try:
                _sp_ts0 = time.time()
                self._sports_cache = (_sp_ts0, fetch_gamma_sports_moneyline_events(_sp_ts0))
            except Exception:
                pass
        if (
            not (
                self._is_track_paused("T2D_MENTIONS_AND_HAWKES_COUNTS")
                and self._is_track_paused("R0_29_XTRACKER_EXCEEDED_POST_COUNT_FLOOR_LOCK")
            )
            and (now_ts - self._xtracker_cache[0] >= 300.0)
        ):
            self._check_coop_stop(should_stop)
            self._xtracker_cache = (now_ts, fetch_xtracker_elon_trackings(now_ts))
        if (not self._is_track_paused("T3A_HRRR_WEATHER_NO")) and (now_ts - self._hrrr_cache[0] >= 1800.0):
            self._check_coop_stop(should_stop)
            _hrrr_new = fetch_hrrr_station_max_c()
            if _hrrr_new:
                self._hrrr_cache = (now_ts, _hrrr_new)
            else:
                self._hrrr_cache = (now_ts - 1500.0, self._hrrr_cache[1])
        if (not self._is_track_paused("T3A_GLOBAL_ENSEMBLE_WEATHER_NO")) and (now_ts - self._global_wx_ens_cache[0] >= 3600.0):
            self._check_coop_stop(should_stop)
            try:
                _gwx_new = fetch_global_weather_ensemble_max_c(tz_offsets_out=self._station_tz_offsets)
                if _gwx_new:
                    self._global_wx_ens_cache = (now_ts, _gwx_new)
                else:
                    # Preserve last-known-good stations on transient Open-Meteo 429/timeout; retry in 10m
                    self._global_wx_ens_cache = (now_ts - 3000.0, self._global_wx_ens_cache[1])
            except Exception:
                self._global_wx_ens_cache = (now_ts - 3000.0, self._global_wx_ens_cache[1])
        if self._station_tz_offsets and (now_ts - self._metar_cache[0] >= 180.0):
            self._check_coop_stop(should_stop)
            try:
                _met_new = fetch_metar_station_obs(self._station_tz_offsets, now_ts)
                if _met_new:
                    self._metar_cache = (now_ts, _met_new)
                else:
                    self._metar_cache = (now_ts - 90.0, self._metar_cache[1])
            except Exception:
                self._metar_cache = (now_ts - 90.0, self._metar_cache[1])
        if now_ts - self._kalshi_cache[0] >= 55.0:
            self._check_coop_stop(should_stop)
            try:
                _kal_new = fetch_kalshi_oracle_snapshot(now_ts)
                if _kal_new.get("weather") or _kal_new.get("price") or _kal_new.get("sports") or _kal_new.get("esports"):
                    self._kalshi_cache = (now_ts, _kal_new)
                else:
                    self._kalshi_cache = (now_ts - 30.0, self._kalshi_cache[1])
            except Exception:
                self._kalshi_cache = (now_ts - 30.0, self._kalshi_cache[1])
        _live_open_mids_esp, _live_quote_mids_esp, _ = self._load_live_open_and_quoted_market_and_token_ids()
        _live_pinned_mids_esp = _live_open_mids_esp | _live_quote_mids_esp
        if now_ts - self._esports_cache[0] >= 60.0:
            self._check_coop_stop(should_stop)
            try:
                _esp_new = (
                    fetch_gamma_esports_bo3_events(now_ts, max_events=18, include_inplay_max=8, pinned_market_ids=_live_pinned_mids_esp)
                    if _live_pinned_mids_esp
                    else fetch_gamma_esports_bo3_events(now_ts, max_events=18, include_inplay_max=8)
                )
                if _esp_new:
                    self._esports_cache = (now_ts, _esp_new)
                elif not self._esports_cache[1]:
                    self._esports_cache = (now_ts, [])
                else:
                    self._esports_cache = (now_ts - 30.0, self._esports_cache[1])
            except Exception:
                self._esports_cache = (now_ts - 30.0, self._esports_cache[1])
        if now_ts - self._equity_vol_cache[0] >= 300.0:
            self._check_coop_stop(should_stop)
            try:
                _eq_new = fetch_yahoo_equity_commodity_vol_snapshot()
                if _eq_new:
                    self._equity_vol_cache = (now_ts, _eq_new)
                else:
                    self._equity_vol_cache = (now_ts - 180.0, self._equity_vol_cache[1])
            except Exception:
                self._equity_vol_cache = (now_ts - 180.0, self._equity_vol_cache[1])
        if (
            not (
                self._is_track_paused("T2G_ALTCOIN_CONSERVATIVE_VOL_NO")
                and self._is_track_paused("R0_01_CRYPTO_STRICT_STRIKE_LADDER_DOMINANCE")
                and self._is_track_paused("R0_05_TERMINAL_IMPLIES_ONETOUCH_INCLUSION_BOX")
            )
            and (now_ts - self._altcoin_vol_cache[0] >= 180.0)
        ):
            self._check_coop_stop(should_stop)
            try:
                _alt_new = fetch_binance_altcoin_vol_snapshot()
                if _alt_new:
                    self._altcoin_vol_cache = (now_ts, _alt_new)
                else:
                    self._altcoin_vol_cache = (now_ts - 90.0, self._altcoin_vol_cache[1])
            except Exception:
                self._altcoin_vol_cache = (now_ts - 90.0, self._altcoin_vol_cache[1])
        if now_ts - self._rewards_cache[0] >= 600.0:
            self._check_coop_stop(should_stop)
            self._rewards_cache = (now_ts, fetch_sampling_reward_pools())
        if now_ts - self._disputed_cache[0] >= 1800.0:
            self._check_coop_stop(should_stop)
            try:
                self._disputed_cache = (now_ts, fetch_gamma_disputed_markets())
            except Exception:
                pass
        if now_ts - self._ladder_cache[0] >= 600.0:
            self._check_coop_stop(should_stop)
            try:
                self._ladder_cache = (now_ts, fetch_zero_fee_deadline_ladder_events(now_ts))
            except Exception:
                pass
        # PCL-056/PCL-057 Wave-3 cached read-only public feeds (`$0/mo`, swapless RAM-safe)
        if now_ts - self._smart_money_cache[0] >= 900.0:
            self._check_coop_stop(should_stop)
            try:
                _sm_new = fetch_smart_money_cohort_signals(now_ts)
                if _sm_new or not self._smart_money_cache[1]:
                    self._smart_money_cache = (now_ts, _sm_new)
                else:
                    self._smart_money_cache = (now_ts - 600.0, self._smart_money_cache[1])
                _sm_cids = list(self._smart_money_cache[1].keys())[:20]
                if _sm_cids:
                    self._check_coop_stop(should_stop)
                    self._smart_money_meta_cache = (now_ts, fetch_gamma_markets_by_condition_ids(_sm_cids, max_markets=20))
                else:
                    self._smart_money_meta_cache = (now_ts, [])
            except Exception:
                self._smart_money_cache = (now_ts - 600.0, self._smart_money_cache[1])
        if now_ts - self._kalshi_t5b_cache[0] >= 55.0:
            self._check_coop_stop(should_stop)
            try:
                _kt5_new = fetch_kalshi_t5b_macro_and_ext_sports(now_ts)
                if (
                    _kt5_new.get("macro")
                    or _kt5_new.get("ext_sports")
                    or _kt5_new.get("ext_spreads")
                    or _kt5_new.get("ext_totals")
                    or _kt5_new.get("props")
                ):
                    self._kalshi_t5b_cache = (now_ts, _kt5_new)
                else:
                    self._kalshi_t5b_cache = (now_ts - 30.0, self._kalshi_t5b_cache[1])
            except Exception:
                self._kalshi_t5b_cache = (now_ts - 30.0, self._kalshi_t5b_cache[1])
        if now_ts - self._kalshi_t7c_cache[0] >= 60.0:
            self._check_coop_stop(should_stop)
            try:
                _kt7_new = fetch_kalshi_t7c_extended_oracle_snapshot(
                    now_ts,
                    kalshi_sports=list(self._kalshi_cache[1].get("sports") or ()),
                )
                if _kt7_new.get("nba_ext_props") or _kt7_new.get("us_1h_lines") or _kt7_new.get("eu_soccer"):
                    self._kalshi_t7c_cache = (now_ts, _kt7_new)
                else:
                    self._kalshi_t7c_cache = (now_ts - 30.0, self._kalshi_t7c_cache[1])
            except Exception:
                self._kalshi_t7c_cache = (now_ts - 30.0, self._kalshi_t7c_cache[1])
        if now_ts - self._kalshi_wave7_cache[0] >= 180.0:
            self._check_coop_stop(should_stop)
            try:
                _kw7_new = fetch_kalshi_wave7_oracle_snapshot(
                    now_ts,
                    prev_snap=self._kalshi_wave7_cache[1],
                )
                if any(_kw7_new.get(k) for k in ("esports_cod", "esports_maps", "esports_spreads", "tennis_ml", "tennis_sets", "eu_soccer_ext", "eu_soccer_3way")):
                    self._kalshi_wave7_cache = (now_ts, _kw7_new)
                else:
                    self._kalshi_wave7_cache = (now_ts - 90.0, self._kalshi_wave7_cache[1])
            except Exception:
                self._kalshi_wave7_cache = (now_ts - 90.0, self._kalshi_wave7_cache[1])
        # PCL-095 Wave-8 bounded read-only public feeds (`$0/mo`, swapless RAM-safe)
        if now_ts - self._mv_opt_cache[0] >= 180.0:
            self._check_coop_stop(should_stop)
            try:
                _mv_new = fetch_multi_venue_crypto_options_snapshot(now_ts, prev_snap=self._mv_opt_cache[1])
                if _mv_new.get("OKX") or _mv_new.get("BYBIT"):
                    self._mv_opt_cache = (now_ts, _mv_new)
                else:
                    self._mv_opt_cache = (now_ts - 90.0, self._mv_opt_cache[1])
            except BarbellStopRequested:
                raise
            except Exception:
                self._mv_opt_cache = (now_ts - 90.0, self._mv_opt_cache[1])
        if now_ts - self._yahoo_vol_idx_cache[0] >= 180.0:
            self._check_coop_stop(should_stop)
            try:
                _yv_new = fetch_yahoo_macro_vol_indices(now_ts, prev_snap=self._yahoo_vol_idx_cache[1])
                if _yv_new:
                    self._yahoo_vol_idx_cache = (now_ts, _yv_new)
                else:
                    self._yahoo_vol_idx_cache = (now_ts - 90.0, self._yahoo_vol_idx_cache[1])
            except BarbellStopRequested:
                raise
            except Exception:
                self._yahoo_vol_idx_cache = (now_ts - 90.0, self._yahoo_vol_idx_cache[1])
        if now_ts - self._kalshi_wave8_cache[0] >= 240.0:
            self._check_coop_stop(should_stop)
            try:
                _kw8_new = fetch_kalshi_wave8_movies_tech_ndx_snapshot(now_ts, prev_snap=self._kalshi_wave8_cache[1])
                if any(_kw8_new.get(k) for k in ("rt_score", "ndx_close", "tsla_deliv")):
                    self._kalshi_wave8_cache = (now_ts, _kw8_new)
                else:
                    self._kalshi_wave8_cache = (now_ts - 120.0, self._kalshi_wave8_cache[1])
            except BarbellStopRequested:
                raise
            except Exception:
                self._kalshi_wave8_cache = (now_ts - 120.0, self._kalshi_wave8_cache[1])
        if now_ts - self._bom_cache[0] >= 3600.0:
            self._check_coop_stop(should_stop)
            try:
                _bom_new = fetch_box_office_mojo_actuals(now_ts, prev_snap=self._bom_cache[1])
                self._bom_cache = (now_ts, _bom_new)
            except BarbellStopRequested:
                raise
            except Exception:
                self._bom_cache = (now_ts - 1800.0, self._bom_cache[1])
        if now_ts - self._movie_ev_cache[0] >= 600.0:
            self._check_coop_stop(should_stop)
            try:
                self._movie_ev_cache = (now_ts, fetch_gamma_movies_and_box_office_events(now_ts, max_events=12))
            except BarbellStopRequested:
                raise
            except Exception:
                self._movie_ev_cache = (now_ts - 300.0, self._movie_ev_cache[1])
        if now_ts - self._prop_mkts_cache[0] >= 120.0:
            self._check_coop_stop(should_stop)
            try:
                _kp_live = list(self._kalshi_t5b_cache[1].get("props") or ()) + list(self._kalshi_t7c_cache[1].get("nba_ext_props") or ())
                if _kp_live:
                    self._prop_mkts_cache = (now_ts, fetch_gamma_sports_player_prop_markets(now_ts, kalshi_props=_kp_live, max_markets=110))
                else:
                    self._prop_mkts_cache = (now_ts - 60.0, self._prop_mkts_cache[1])
            except Exception:
                self._prop_mkts_cache = (now_ts - 60.0, self._prop_mkts_cache[1])
        if now_ts - self._ornn_cache[0] >= 1800.0:
            self._check_coop_stop(should_stop)
            try:
                _orn_new = fetch_ornn_index_snapshot()
                if _orn_new:
                    self._ornn_cache = (now_ts, _orn_new)
                else:
                    self._ornn_cache = (now_ts - 1200.0, self._ornn_cache[1])
            except Exception:
                self._ornn_cache = (now_ts - 1200.0, self._ornn_cache[1])
        if now_ts - self._fed_futures_cache[0] >= 900.0:
            self._check_coop_stop(should_stop)
            try:
                _ff_new = fetch_yahoo_fed_funds_futures()
                if _ff_new:
                    self._fed_futures_cache = (now_ts, _ff_new)
                else:
                    self._fed_futures_cache = (now_ts - 600.0, self._fed_futures_cache[1])
            except Exception:
                self._fed_futures_cache = (now_ts - 600.0, self._fed_futures_cache[1])
        if now_ts - self._usgs_cache[0] >= 600.0:
            self._check_coop_stop(should_stop)
            try:
                _uq_new = fetch_usgs_earthquakes_snapshot(now_ts)
                if _uq_new:
                    self._usgs_cache = (now_ts, _uq_new)
                else:
                    self._usgs_cache = (now_ts - 300.0, self._usgs_cache[1])
            except Exception:
                self._usgs_cache = (now_ts - 300.0, self._usgs_cache[1])
        if now_ts - self._quake_ev_cache[0] >= 600.0:
            self._check_coop_stop(should_stop)
            try:
                self._quake_ev_cache = (now_ts, fetch_gamma_earthquake_events(now_ts))
            except Exception:
                pass
        if now_ts - self._ornn_ev_cache[0] >= 600.0:
            self._check_coop_stop(should_stop)
            try:
                self._ornn_ev_cache = (now_ts, fetch_gamma_ornn_events(now_ts))
            except Exception:
                pass
        if now_ts - self._macro_ev_cache[0] >= 600.0:
            self._check_coop_stop(should_stop)
            try:
                self._macro_ev_cache = (now_ts, fetch_gamma_macro_fed_events(now_ts))
            except Exception:
                pass
        if now_ts - self._sports_tree_cache[0] >= 180.0:
            self._check_coop_stop(should_stop)
            try:
                self._sports_tree_cache = (now_ts, fetch_gamma_sports_alt_trees_and_combat(now_ts))
            except Exception:
                pass
        if now_ts - self._soccer_paired_cache[0] >= 120.0:
            self._check_coop_stop(should_stop)
            try:
                _soc_new = fetch_gamma_soccer_paired_events(now_ts, max_pairs=16, max_ml_only=14, horizon_days=10.0)
                if _soc_new or not self._soccer_paired_cache[1]:
                    self._soccer_paired_cache = (now_ts, _soc_new)
                else:
                    self._soccer_paired_cache = (now_ts - 60.0, self._soccer_paired_cache[1])
            except Exception:
                pass
        if now_ts - self._hit_barrier_ev_cache[0] >= 180.0:
            self._check_coop_stop(should_stop)
            try:
                _hb_new = fetch_gamma_hit_price_barrier_events(now_ts, max_events=16)
                if _hb_new or not self._hit_barrier_ev_cache[1]:
                    self._hit_barrier_ev_cache = (now_ts, _hb_new)
                else:
                    self._hit_barrier_ev_cache = (now_ts - 90.0, self._hit_barrier_ev_cache[1])
            except Exception:
                pass
        if now_ts - self._t7d_ev_cache[0] >= 300.0:
            self._check_coop_stop(should_stop)
            try:
                _t7d_new = fetch_t7d_survival_and_fdv_events(now_ts, max_events=18)
                if _t7d_new or not self._t7d_ev_cache[1]:
                    self._t7d_ev_cache = (now_ts, _t7d_new)
                else:
                    self._t7d_ev_cache = (now_ts - 180.0, self._t7d_ev_cache[1])
            except Exception:
                pass
        if now_ts - self._t7e_ev_cache[0] >= 60.0:
            self._check_coop_stop(should_stop)
            try:
                _t7e_new = fetch_t7e_updown_and_crypto_partitions(now_ts, self._updown_open_bar_cache)
                if _t7e_new.get("updown_markets") or _t7e_new.get("crypto_partitions") or not self._t7e_ev_cache[1]:
                    self._t7e_ev_cache = (now_ts, _t7e_new)
                else:
                    self._t7e_ev_cache = (now_ts - 30.0, self._t7e_ev_cache[1])
            except Exception:
                pass

        self._maybe_run_midcycle_fast_refresh(should_stop=should_stop, min_age_sec=35.0)

        top_events: List[Dict[str, Any]] = []
        seen_ev_ids: Set[str] = set()
        newest_markets: List[Dict[str, Any]] = []
        disputed_markets: List[Dict[str, Any]] = []
        crypto_markets: List[Dict[str, Any]] = []
        crypto_barrier_markets: List[Dict[str, Any]] = []
        weather_markets: List[Dict[str, Any]] = []
        global_weather_markets: List[Dict[str, Any]] = []
        equity_markets: List[Dict[str, Any]] = []
        altcoin_markets: List[Dict[str, Any]] = []
        crypto_ladder_markets: List[Dict[str, Any]] = []
        equity_ladder_markets: List[Dict[str, Any]] = []
        metar_weather_markets: List[Dict[str, Any]] = []
        flb_events: List[Dict[str, Any]] = []
        closing_markets: List[Dict[str, Any]] = []
        # (url, n_events_kept_in_top_events, role). Extra vertical queries (`keep_n == 0`) feed
        # ONLY the dedicated PCL-049/PCL-050 candidate lists without inflating `top_events`.
        ev_queries: Tuple[Tuple[str, int, str], ...] = (
            ("https://gamma-api.polymarket.com/events?active=true&closed=false&limit=50&order=volume24hr&ascending=false", 32, "general"),
            ("https://gamma-api.polymarket.com/events?active=true&closed=false&tag_slug=weather&limit=50&order=volume24hr&ascending=false", 20, "weather"),
            ("https://gamma-api.polymarket.com/events?active=true&closed=false&tag_slug=crypto&limit=50&order=volume24hr&ascending=false", 12, "crypto"),
            ("https://gamma-api.polymarket.com/events?active=true&closed=false&tag_slug=crypto&limit=50&offset=50&order=volume24hr&ascending=false", 0, "crypto_p2"),
            ("https://gamma-api.polymarket.com/events?active=true&closed=false&tag_slug=stocks&limit=30&order=volume24hr&ascending=false", 0, "stocks"),
            ("https://gamma-api.polymarket.com/events?active=true&closed=false&tag_slug=commodities&limit=25&order=volume24hr&ascending=false", 0, "commodities"),
            ("https://gamma-api.polymarket.com/events?active=true&closed=false&tag_slug=politics&limit=40&order=volume24hr&ascending=false", 12, "flb_pol"),
            ("https://gamma-api.polymarket.com/events?active=true&closed=false&tag_slug=pop-culture&limit=30&order=volume24hr&ascending=false", 10, "flb_pop"),
            ("https://gamma-api.polymarket.com/events?active=true&closed=false&tag_slug=culture&limit=25&order=volume24hr&ascending=false", 10, "flb_cult"),
        )
        # PCL-051: Stream selectors per query and free raw Gamma event payloads IMMEDIATELY
        # (never accumulate 150+ multi-KB raw dicts across queries -> trims steady RSS by ~25-30 MiB!).
        def _merge_slim_mkts(dst: List[Dict[str, Any]], src: Sequence[Dict[str, Any]], cap: int) -> None:
            seen_ids = {str(x.get("id") or "") for x in dst}
            for item in src:
                iid = str(item.get("id") or "")
                if iid and iid not in seen_ids:
                    dst.append(item)
                    seen_ids.add(iid)
            if len(dst) > cap:
                dst.sort(key=lambda x: -sf(x.get("volumeNum", x.get("volume"))))
                del dst[cap:]

        seen_flb_eids: Set[str] = set()
        for ev_url, keep_n, role in ev_queries:
            self._check_coop_stop(should_stop)
            try:
                ev_res = _http_json(ev_url, timeout=12.0)
                if isinstance(ev_res, list):
                    raw_evs = [e for e in ev_res if isinstance(e, dict)]
                    for e in raw_evs[:keep_n]:
                        eid = str(e.get("id") or "")
                        if eid and eid not in seen_ev_ids:
                            top_events.append(_slim_gamma_event(e))
                            seen_ev_ids.add(eid)
                    if role in ("general", "flb_pol", "flb_pop"):
                        for fev in select_flb_negrisk_events(raw_evs, now_ts, max_events=12):
                            feid = str(fev.get("id") or "")
                            if feid and feid not in seen_flb_eids and len(flb_events) < 12:
                                flb_events.append(fev)
                                seen_flb_eids.add(feid)
                        _merge_slim_mkts(closing_markets, select_closing_drift_markets(raw_evs, now_ts), 40)
                    elif role == "crypto":
                        crypto_markets = select_crypto_iv_candidate_markets(raw_evs, now_ts)
                        _merge_slim_mkts(altcoin_markets, select_altcoin_iv_candidate_markets(raw_evs, now_ts), 60)
                        _merge_slim_mkts(crypto_ladder_markets, select_crypto_belly_and_ladder_markets(raw_evs, now_ts), 90)
                        _merge_slim_mkts(crypto_barrier_markets, select_crypto_midrange_barrier_markets(raw_evs, now_ts), 60)
                    elif role == "crypto_p2":
                        _merge_slim_mkts(altcoin_markets, select_altcoin_iv_candidate_markets(raw_evs, now_ts), 60)
                        _merge_slim_mkts(crypto_ladder_markets, select_crypto_belly_and_ladder_markets(raw_evs, now_ts), 90)
                        _merge_slim_mkts(crypto_barrier_markets, select_crypto_midrange_barrier_markets(raw_evs, now_ts), 60)
                    elif role == "weather":
                        weather_markets = select_us_weather_candidate_markets(raw_evs)
                        global_weather_markets = select_global_weather_candidate_markets(raw_evs)
                        metar_weather_markets = select_metar_today_weather_markets(
                            raw_evs, now_ts, max_markets=75, station_tz_offsets=self._station_tz_offsets
                        )
                    elif role in ("stocks", "commodities"):
                        _merge_slim_mkts(equity_markets, select_equity_commodity_candidate_markets(raw_evs, now_ts), 60)
                        _merge_slim_mkts(equity_ladder_markets, select_equity_ladder_markets(raw_evs, now_ts), 45)
                    del raw_evs
                del ev_res
                gc.collect(0)
            except Exception:
                continue
        # PCL-069 (`T4I`): Query standalone binary (`neg_risk=false`) closing markets with pagination
        # so non-sports/weather/crypto closing contracts aren't 100% truncated by NegRisk sports/crypto!
        try:
            t_min_s = datetime.fromtimestamp(now_ts + 3600.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            t_max_s = datetime.fromtimestamp(now_ts + 72.0 * 3600.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            for _cm_off in (0, 100, 200):
                self._check_coop_stop(should_stop)
                if len(closing_markets) >= 30:
                    break
                cm_res = _http_json(
                    f"https://gamma-api.polymarket.com/markets?active=true&closed=false&neg_risk=false"
                    f"&end_date_min={t_min_s}&end_date_max={t_max_s}&limit=100&offset={_cm_off}"
                    f"&order=volume24hr&ascending=false",
                    timeout=10.0,
                )
                if isinstance(cm_res, list) and cm_res:
                    extra_cm = select_closing_drift_markets([{"id": f"closing_72h_{_cm_off}", "title": "", "markets": cm_res}], now_ts)
                    _merge_slim_mkts(closing_markets, extra_cm, 40)
                    if len(cm_res) < 100:
                        del cm_res
                        break
                else:
                    del cm_res
                    break
                del cm_res
        except Exception:
            pass
        self._check_coop_stop(should_stop)
        try:
            nm_res = _http_json(
                "https://gamma-api.polymarket.com/markets?active=true&closed=false&limit=25&order=id&ascending=false",
                timeout=10.0,
            )
            if isinstance(nm_res, list):
                newest_markets = [_slim_gamma_market(m) for m in nm_res if isinstance(m, dict)]
            del nm_res
        except Exception:
            pass
        # Disputed markets: active-event scan + legacy updatedAt scan (UNCHANGED universe). The dedicated
        # `uma_resolution_status=disputed` feed is telemetry-only: on Polymarket's mirrored binary books
        # `NO_ask == 1 - YES_bid`, so S4A's YES_ask + NO_ask = 1 + spread can never clear 0.985, and the
        # wider universe would only inflate the unrelated T3B track with correlated long-dated disputes.
        seen_dm: Set[str] = set()
        for ev in top_events:
            for m in (ev.get("markets") or []):
                if isinstance(m, dict) and str(m.get("umaResolutionStatus") or "").lower() == "disputed":
                    if str(m.get("id")) not in seen_dm:
                        disputed_markets.append(m)
                        seen_dm.add(str(m.get("id")))
        self._check_coop_stop(should_stop)
        try:
            dm_res = _http_json(
                "https://gamma-api.polymarket.com/markets?active=true&closed=false&limit=45&order=updatedAt&ascending=false",
                timeout=10.0,
            )
            if isinstance(dm_res, list):
                for m in dm_res:
                    if isinstance(m, dict) and str(m.get("umaResolutionStatus") or "").lower() == "disputed":
                        if str(m.get("id")) not in seen_dm:
                            disputed_markets.append(_slim_gamma_market(m))
                            seen_dm.add(str(m.get("id")))
            del dm_res
        except Exception:
            pass

        # Collect bounded token set for batch CLOB /books fetch (max 360 tokens -> low RAM & full vertical coverage)
        toks_needed: List[str] = []
        for tr in self.state["tracks"].values():
            for q in (tr.get("resting_quotes") or {}).values():
                if q.get("token_id"):
                    toks_needed.append(str(q["token_id"]))
                for lg in (q.get("legs") or []):
                    if lg.get("token_id"):
                        toks_needed.append(str(lg["token_id"]))
                if isinstance(q.get("hedge_leg"), Mapping) and q["hedge_leg"].get("token_id"):
                    toks_needed.append(str(q["hedge_leg"]["token_id"]))

        _disputed_active = not (
            self._is_track_paused("S4A_DISPUTED_COMPLETE_SET_MERGE")
            and self._is_track_paused("T3B_P4_PREMATURE_UMA_PANIC")
        )
        for m in (disputed_markets[:20] if _disputed_active else []) + newest_markets[:20]:
            yt, nt = extract_yes_no_tokens(m)
            if yt and nt:
                toks_needed.extend([yt, nt])
        # Prioritize targeted verticals (weather, elon tweets, crypto strikes, sports, closed NegRisk) before general events
        prio_events = [
            ev for ev in top_events
            if any(
                w in str(ev.get("title") or "").lower()
                for w in ("temperature", "elon musk", "bitcoin", "ethereum", "vs.", "fed ")
            )
            or (ev.get("negRisk") is True and not bool(ev.get("negRiskAugmented")) and 3 <= len(ev.get("markets") or []) <= 8)
        ]
        other_events = [ev for ev in top_events if ev not in prio_events]
        for ev in prio_events + other_events:
            for m in (ev.get("markets") or [])[:12]:
                if len(toks_needed) >= 360:
                    break
                yt, nt = extract_yes_no_tokens(m)
                if yt and nt:
                    toks_needed.extend([yt, nt])

        # Coverage-expansion token budgets (additive; the legacy 360-token universe is untouched)
        # PCL-052: Fetch ESPN right before CLOB /books so odds stay fresh (<= 90s) at eval_ts instead of
        # aging 120s+ behind unrelated Gamma/Weather/Kalshi HTTP fetches; preserve timestamp on cache hits!
        if time.time() - self._espn_cache[0] >= 40.0:
            self._check_coop_stop(should_stop)
            _espn_snap_new = fetch_espn_sports_snapshot()
            espn_fetched_ts = time.time()
            self._espn_cache = (espn_fetched_ts, _espn_snap_new)
        else:
            espn_fetched_ts = float(self._espn_cache[0])
        sports_events = list(self._sports_cache[1])
        matched_pairs = self._match_sports_events(self._espn_cache[1], list(top_events) + sports_events)
        sports_toks: List[str] = []
        for _g, ev in matched_pairs:
            for m in (ev.get("markets") or [])[:14]:
                smt = str(m.get("sportsMarketType") or "").strip().lower()
                if smt and smt not in ("moneyline", "spreads", "totals"):
                    continue
                yt, nt = extract_yes_no_tokens(m)
                if yt and nt:
                    sports_toks.extend([yt, nt])
        crypto_toks: List[str] = []
        for m in crypto_markets:
            yt, nt = extract_yes_no_tokens(m)
            if yt and nt:
                crypto_toks.extend([yt, nt])
        weather_toks: List[str] = []
        _us_wx_active = not (
            self._is_track_paused("T3A_HRRR_WEATHER_NO")
            and self._is_track_paused("T4H_KALSHI_ORACLE_LAG")
            and self._is_subengine_paused("KALSHI_WEATHER_0FEE_MAKER")
            and self._is_subengine_paused("KALSHI_WEATHER_ORACLE_MAKER")
            and self._is_subengine_paused("KALSHI_WEATHER_ORACLE_TAKER")
        )
        if _us_wx_active:
            for m in weather_markets:
                yt, nt = extract_yes_no_tokens(m)
                if yt and nt:
                    weather_toks.extend([yt, nt])
        ladder_events = list(self._ladder_cache[1])
        ladder_toks: List[str] = []
        for lev in ladder_events:
            for m in (lev.get("markets") or []):
                yt, nt = extract_yes_no_tokens(m)
                if yt and nt:
                    ladder_toks.extend([yt, nt])
        global_wx_toks: List[str] = []
        if not (
            self._is_track_paused("T3A_GLOBAL_ENSEMBLE_WEATHER_NO")
            and self._is_track_paused("R0_16_WEATHER_DISJOINT_BRACKET_NO_PAIR_BOX")
            and self._is_track_paused("R0_30_METAR_STRICT_ROUNDING_PROOF_EXCEEDED_LOCK")
        ):
            for m in global_weather_markets:
                yt, nt = extract_yes_no_tokens(m)
                if yt and nt:
                    global_wx_toks.extend([yt, nt])
        eq_toks: List[str] = []
        for m in equity_markets:
            yt, nt = extract_yes_no_tokens(m)
            if yt and nt:
                eq_toks.extend([yt, nt])
        alt_toks: List[str] = []
        _t2g_active = not (
            self._is_track_paused("T2G_ALTCOIN_CONSERVATIVE_VOL_NO")
            and self._is_track_paused("R0_01_CRYPTO_STRICT_STRIKE_LADDER_DOMINANCE")
        )
        for m in altcoin_markets:
            if not _t2g_active:
                _pa_tok = parse_altcoin_question(str(m.get("question") or ""))
                if _pa_tok is None or _pa_tok[0] not in DERIBIT_USDC_LINEAR_ASSETS:
                    continue
            yt, nt = extract_yes_no_tokens(m)
            if yt and nt:
                alt_toks.extend([yt, nt])
        crypto_bar_toks: List[str] = []
        for m in crypto_barrier_markets:
            yt, nt = extract_yes_no_tokens(m)
            if yt and nt:
                crypto_bar_toks.extend([yt, nt])
        prop_markets = list(self._prop_mkts_cache[1])
        _interleaved_props = _interleave_markets_by_type(prop_markets, now_ts=now_ts)
        prop_toks: List[str] = []
        for m in _interleaved_props[:90]:
            yt, nt = extract_yes_no_tokens(m)
            if yt and nt:
                prop_toks.extend([yt, nt])
        esports_events = list(self._esports_cache[1])
        esports_toks: List[str] = []
        _esp_pre_toks: List[str] = []
        _esp_inp_toks: List[str] = []
        for eev in esports_events:
            _is_inp_ev = bool(eev.get("_is_inplay"))
            _is_pin_only_ev = bool(eev.get("_pinned_fair_prob_only"))
            for m in (eev.get("markets") or []):
                yt, nt = extract_yes_no_tokens(m)
                if yt and nt:
                    esports_toks.extend([yt, nt])
                    if _is_inp_ev:
                        if not _is_pin_only_ev:
                            _esp_inp_toks.extend([yt, nt])
                    else:
                        _esp_pre_toks.extend([yt, nt])
        _fast_esports_toks = list(dict.fromkeys(_esp_pre_toks[:52] + _esp_inp_toks[:24] + esports_toks))[:76]
        crypto_lad_toks: List[str] = []
        for m in crypto_ladder_markets:
            yt, nt = extract_yes_no_tokens(m)
            if yt and nt:
                crypto_lad_toks.extend([yt, nt])
        eq_lad_toks: List[str] = []
        for m in equity_ladder_markets:
            yt, nt = extract_yes_no_tokens(m)
            if yt and nt:
                eq_lad_toks.extend([yt, nt])
        metar_wx_toks: List[str] = []
        for m in metar_weather_markets:
            yt, nt = extract_yes_no_tokens(m)
            if yt and nt:
                metar_wx_toks.extend([yt, nt])
        flb_toks: List[str] = []
        for fev in flb_events:
            for m in (fev.get("markets") or []):
                yt, nt = extract_yes_no_tokens(m)
                if yt and nt:
                    flb_toks.extend([yt, nt])
        closing_toks: List[str] = []
        for m in closing_markets:
            yt, nt = extract_yes_no_tokens(m)
            if yt and nt:
                closing_toks.extend([yt, nt])
        # PCL-056/PCL-057 Wave-3 dedicated per-vertical token budgets so Ornn/Macro NEVER starve T5C/T5H/T5F/T5A!
        ornn_events = list(self._ornn_ev_cache[1])
        macro_events = list(self._macro_ev_cache[1])
        quake_events = list(self._quake_ev_cache[1])
        smart_money_markets = list(self._smart_money_meta_cache[1])
        sports_tree_snap = self._sports_tree_cache[1]
        ornn_toks: List[str] = []
        for ev_o in ornn_events[:8]:
            for m in (ev_o.get("markets") or [])[:8]:
                yt, nt = extract_yes_no_tokens(m)
                if yt and nt:
                    ornn_toks.extend([yt, nt])
        macro_prio = sorted(
            macro_events,
            key=lambda ev_m: (
                0 if any(k in str(ev_m.get("title") or "").lower() for k in ("fed decision", "cpi", "unemployment")) else 1,
                -len(ev_m.get("markets") or []),
            ),
        )
        macro_toks: List[str] = []
        for ev_m in macro_prio[:8]:
            for m in (ev_m.get("markets") or [])[:8]:
                yt, nt = extract_yes_no_tokens(m)
                if yt and nt:
                    macro_toks.extend([yt, nt])
        alt_tree_toks: List[str] = []
        for ev_a in list(sports_tree_snap.get("alt_trees") or [])[:14]:
            for m in list(ev_a.get("markets") or [])[:15] + list(ev_a.get("t7b_submarkets") or [])[:8]:
                yt, nt = extract_yes_no_tokens(m)
                if yt and nt:
                    alt_tree_toks.extend([yt, nt])
        soccer_paired_events = list(self._soccer_paired_cache[1])
        # PCL-094 (`B3`): Breadth-first 3-pass token hydration so ALL 30 paired + `_ml_only` 3-way `ml_markets`
        # (`<= 180` tokens) are hydrated ahead of submarkets (`T6A: missing_3way_books == 0` & full `T8C`/`R0_18` coverage).
        soccer_tree_toks: List[str] = []
        for sp_ev in soccer_paired_events[:30]:
            for m in list(sp_ev.get("ml_markets") or [])[:3]:
                yt, nt = extract_yes_no_tokens(m)
                if yt and nt:
                    soccer_tree_toks.extend([yt, nt])
        for sp_ev in soccer_paired_events[:30]:
            for m in list(sp_ev.get("submarkets") or [])[:7]:
                yt, nt = extract_yes_no_tokens(m)
                if yt and nt:
                    soccer_tree_toks.extend([yt, nt])
        for sp_ev in soccer_paired_events[:30]:
            for m in list(sp_ev.get("t7b_submarkets") or [])[:5]:
                yt, nt = extract_yes_no_tokens(m)
                if yt and nt:
                    soccer_tree_toks.extend([yt, nt])
        hit_barrier_events = list(self._hit_barrier_ev_cache[1])
        hit_bar_toks: List[str] = []
        for hb_ev in hit_barrier_events[:12]:
            for m in (hb_ev.get("markets") or [])[:10]:
                yt, nt = extract_yes_no_tokens(m)
                if yt and nt:
                    hit_bar_toks.extend([yt, nt])
        t7d_events = list(self._t7d_ev_cache[1])
        t7d_toks: List[str] = []
        for ev_7d in t7d_events[:14]:
            for m in (ev_7d.get("markets") or [])[:10]:
                yt, nt = extract_yes_no_tokens(m)
                if yt and nt:
                    t7d_toks.extend([yt, nt])
        t7e_snap = self._t7e_ev_cache[1]
        t7e_toks: List[str] = []
        if not (
            self._is_subengine_paused("UPDOWN_INTRADAY_BS_DRIFT")
            or self._is_track_paused("T7E_CRYPTO_UPDOWN_INTRADAY_DRIFT_AND_PARTITION_RV")
        ):
            for m_u in list(t7e_snap.get("updown_markets") or [])[:12]:
                yt, nt = extract_yes_no_tokens(m_u)
                if yt and nt:
                    t7e_toks.extend([yt, nt])
        if not (
            self._is_track_paused("T7E_CRYPTO_UPDOWN_INTRADAY_DRIFT_AND_PARTITION_RV")
            and self._is_track_paused("R0_13_NEGRISK_EXHAUSTIVE_ALL_YES_COMPLETE_SET")
            and self._is_track_paused("R0_14_NEGRISK_TWO_LEG_NO_MUTUAL_EXCLUSION_BOX")
        ):
            for ev_cp in list(t7e_snap.get("crypto_partitions") or [])[:6]:
                for m in (ev_cp.get("markets") or [])[:14]:
                    yt, nt = extract_yes_no_tokens(m)
                    if yt and nt:
                        t7e_toks.extend([yt, nt])
        partition_toks: List[str] = []
        for p_ev in list(top_events) + list(flb_events) + list(quake_events):
            if len(partition_toks) >= 180:
                break
            if not bool(p_ev.get("negRisk")) or bool(p_ev.get("negRiskAugmented")):
                continue
            p_mkts = p_ev.get("markets") or []
            if not (5 <= len(p_mkts) <= 20):
                continue
            ptl = str(p_ev.get("title") or "").lower()
            if not any(w in ptl for w in ("temperature", "highest temp", "how many", "tweets", "posts", "earthquakes")):
                continue
            for m in p_mkts:
                yt, nt = extract_yes_no_tokens(m)
                if yt and nt:
                    partition_toks.extend([yt, nt])
        ufc_toks: List[str] = []
        for ev_u in list(sports_tree_snap.get("ufc") or [])[:4]:
            for m in (ev_u.get("markets") or [])[:8]:
                yt, nt = extract_yes_no_tokens(m)
                if yt and nt:
                    ufc_toks.extend([yt, nt])
        tennis_toks: List[str] = []
        for ev_t in list(sports_tree_snap.get("tennis") or [])[:16]:
            for m in (ev_t.get("markets") or [])[:8]:
                yt, nt = extract_yes_no_tokens(m)
                if yt and nt:
                    tennis_toks.extend([yt, nt])
        quake_toks: List[str] = []
        for ev_q in quake_events[:4]:
            for m in (ev_q.get("markets") or [])[:12]:
                yt, nt = extract_yes_no_tokens(m)
                if yt and nt:
                    quake_toks.extend([yt, nt])
        sm_toks: List[str] = []
        for m in smart_money_markets[:20]:
            yt, nt = extract_yes_no_tokens(m)
            if yt and nt:
                sm_toks.extend([yt, nt])
        movie_events = list(self._movie_ev_cache[1])
        movie_toks: List[str] = []
        for mev in movie_events[:10]:
            for m in (mev.get("markets") or [])[:6]:
                yt, nt = extract_yes_no_tokens(m)
                if yt and nt:
                    movie_toks.extend([yt, nt])
        if now_ts - self._steam_cache[0] >= 600.0:
            _steam_scan = list(closing_markets)
            for _tev in top_events:
                _steam_scan.extend(_tev.get("markets") or [])
            try:
                self._steam_cache = (now_ts, fetch_steam_concurrent_snapshot(_steam_scan))
            except BarbellStopRequested:
                raise
            except Exception:
                self._steam_cache = (now_ts - 300.0, self._steam_cache[1])
        _live_open_mids_cyc, _live_quote_mids_cyc, _live_open_toks_cyc = (
            self._load_live_open_and_quoted_market_and_token_ids()
        )
        _live_pinned_mids_cyc = _live_open_mids_cyc | _live_quote_mids_cyc
        _hydrated_pinned_mkts: List[Dict[str, Any]] = []
        if _live_pinned_mids_cyc:
            _present_pool_mids: Set[str] = {
                str(m.get("id") or "")
                for m in (
                    list(crypto_ladder_markets) + list(crypto_markets) + list(crypto_barrier_markets)
                    + list(equity_ladder_markets) + list(equity_markets) + list(altcoin_markets)
                    + list(metar_weather_markets) + list(prop_markets) + list(closing_markets)
                )
                if isinstance(m, Mapping) and m.get("id")
            }
            for _ev_chk in (
                list(top_events) + list(esports_events) + list(sports_events) + list(macro_events)
                + list(sports_tree_snap.get("ufc") or ()) + list(sports_tree_snap.get("tennis") or ())
                + list(flb_events) + list(ladder_events) + list(movie_events)
            ):
                if isinstance(_ev_chk, Mapping):
                    for _mc_chk in (_ev_chk.get("markets") or ()):
                        if isinstance(_mc_chk, Mapping) and _mc_chk.get("id"):
                            _present_pool_mids.add(str(_mc_chk["id"]))
            _missing_pinned_mids = sorted(m for m in _live_pinned_mids_cyc if m and m not in _present_pool_mids)
            if _missing_pinned_mids:
                _hydrated_pinned_mkts = fetch_missing_live_pinned_markets(
                    _missing_pinned_mids,
                    cache=self._pinned_gamma_cache,
                    now_ts=now_ts,
                    ttl_sec=120.0,
                    max_fetch=10,
                )
                for _rm in _hydrated_pinned_mkts:
                    _rq = str(_rm.get("question") or "")
                    _ryt, _rnt = extract_yes_no_tokens(_rm)
                    if parse_equity_commodity_question(_rq) is not None:
                        equity_markets.append(_rm)
                        if _ryt and _rnt:
                            eq_toks.extend([_ryt, _rnt])
                    elif _parse_deribit_crypto_market(_rq) is not None:
                        crypto_markets.append(_rm)
                        if _ryt and _rnt:
                            crypto_toks.extend([_ryt, _rnt])
                    elif parse_altcoin_question(_rq) is not None:
                        altcoin_markets.append(_rm)
                        if _ryt and _rnt:
                            alt_toks.extend([_ryt, _rnt])
        _live_pinned_pair_toks = (
            _collect_pinned_market_tokens(
                markets=(
                    list(crypto_ladder_markets) + list(crypto_markets) + list(crypto_barrier_markets)
                    + list(equity_ladder_markets) + list(equity_markets) + list(altcoin_markets)
                    + list(metar_weather_markets) + list(prop_markets)
                ),
                events=(
                    list(esports_events) + list(sports_events) + list(macro_events)
                    + list(sports_tree_snap.get("ufc") or ()) + list(sports_tree_snap.get("tennis") or ())
                    + list(flb_events) + list(ladder_events)
                ),
                pinned_mids=_live_pinned_mids_cyc,
                extra_tokens=_live_open_toks_cyc,
                max_tokens=200,
                include_event_siblings=True,
            )
            if (_live_pinned_mids_cyc or _live_open_toks_cyc)
            else []
        )
        all_toks = list(dict.fromkeys(
            list(_live_open_toks_cyc)
            + _live_pinned_pair_toks
            + toks_needed[:360]
            + sports_toks[:300]
            + crypto_toks[:120]
            + weather_toks[:60]
            + ladder_toks[:100]
            + global_wx_toks[:120]
            + eq_toks[:100]
            + alt_toks[:100]
            + esports_toks[:220]
            + ufc_toks[:64]
            + tennis_toks[:128]
            + movie_toks[:80]
            + crypto_lad_toks[:150]
            + crypto_bar_toks[:80]
            + eq_lad_toks[:70]
            + metar_wx_toks[:150]
            + prop_toks[:180]
            + flb_toks[:120]
            + closing_toks[:70]
            + ornn_toks[:100]
            + macro_toks[:90]
            + alt_tree_toks[:230]
            + soccer_tree_toks[:400]
            + hit_bar_toks[:160]
            + t7d_toks[:160]
            + t7e_toks[:160]
            + partition_toks[:180]
            + quake_toks[:40]
            + sm_toks[:80]
        ))[:2950]

        self._maybe_run_midcycle_fast_refresh(should_stop=should_stop, min_age_sec=35.0)
        self._check_coop_stop(should_stop)
        books_ts = time.time()
        books = fetch_clob_books_batch(all_toks, books_ts)
        self.state["feed_health"] = {
            "events_total": len(top_events),
            "disputed_found": len(disputed_markets),
            "disputed_universe_total": len(self._disputed_cache[1]),
            "books_requested": len(all_toks),
            "books_fetched": len(books),
            "deribit_ccys": sorted(list(self._deribit_cache[1].keys())),
            "espn_games": len(self._espn_cache[1]),
            "espn_games_with_odds": sum(1 for g in self._espn_cache[1] if g.get("p_home") is not None),
            "espn_leagues": sorted({str(g.get("league")) for g in self._espn_cache[1]}),
            "espn_fetched_ts": round(espn_fetched_ts, 3),
            "sports_moneyline_events": len(sports_events),
            "sports_matched_games": len({str(g.get("event_id")) for g, _ in matched_pairs}),
            "crypto_iv_candidates": len(crypto_markets),
            "crypto_ladder_candidates": len(crypto_ladder_markets),
            "crypto_barrier_candidates": len(crypto_barrier_markets),
            "us_weather_candidates": len(weather_markets),
            "global_weather_stations": len(self._global_wx_ens_cache[1]),
            "global_weather_candidates": len(global_weather_markets),
            "metar_stations": len(self._metar_cache[1]),
            "metar_weather_candidates": len(metar_weather_markets),
            "kalshi_wx_quotes": len(self._kalshi_cache[1].get("weather") or []),
            "kalshi_px_quotes": len(self._kalshi_cache[1].get("price") or []),
            "kalshi_sports_games": len(self._kalshi_cache[1].get("sports") or []),
            "kalshi_esports_games": len(self._kalshi_cache[1].get("esports") or []),
            "kalshi_t5b_macro": len(self._kalshi_t5b_cache[1].get("macro") or []),
            "kalshi_t5b_ext_sports": len(self._kalshi_t5b_cache[1].get("ext_sports") or []),
            "kalshi_t5b_ext_spreads": len(self._kalshi_t5b_cache[1].get("ext_spreads") or []),
            "kalshi_t5b_ext_totals": len(self._kalshi_t5b_cache[1].get("ext_totals") or []),
            "kalshi_t5b_props": len(self._kalshi_t5b_cache[1].get("props") or []),
            "prop_markets_matched": len(prop_markets),
            "smart_money_cohorts": len(self._smart_money_cache[1]),
            "smart_money_markets": len(smart_money_markets),
            "ornn_gpu_indices": sorted(list(self._ornn_cache[1].keys())),
            "ornn_events": len(ornn_events),
            "fed_futures_tickers": sorted(list(self._fed_futures_cache[1].keys())),
            "macro_fed_events": len(macro_events),
            "usgs_quakes_14d": len(self._usgs_cache[1]),
            "earthquake_events": len(quake_events),
            "sports_alt_trees": len(sports_tree_snap.get("alt_trees") or []),
            "soccer_paired_trees": len(soccer_paired_events),
            "hit_barrier_events": len(hit_barrier_events),
            "kalshi_t7c_props": len(self._kalshi_t7c_cache[1].get("nba_ext_props") or []),
            "kalshi_t7c_1h": len(self._kalshi_t7c_cache[1].get("us_1h_lines") or []),
            "kalshi_t7c_eu_soccer": len(self._kalshi_t7c_cache[1].get("eu_soccer") or []),
            "kalshi_w7_esports": (
                len(self._kalshi_wave7_cache[1].get("esports_cod") or [])
                + len(self._kalshi_wave7_cache[1].get("esports_maps") or [])
                + len(self._kalshi_wave7_cache[1].get("esports_spreads") or [])
            ),
            "kalshi_w7_tennis": (
                len(self._kalshi_wave7_cache[1].get("tennis_ml") or [])
                + len(self._kalshi_wave7_cache[1].get("tennis_sets") or [])
            ),
            "kalshi_w7_soccer_ext": len(self._kalshi_wave7_cache[1].get("eu_soccer_ext") or []),
            "kalshi_w7_soccer_3way": len(self._kalshi_wave7_cache[1].get("eu_soccer_3way") or []),
            "mv_opt_okx_ccys": sorted(list((self._mv_opt_cache[1].get("OKX") or {}).keys())),
            "mv_opt_bybit_ccys": sorted(list((self._mv_opt_cache[1].get("BYBIT") or {}).keys())),
            "yahoo_vol_indices": dict(self._yahoo_vol_idx_cache[1]),
            "kalshi_w8_rt": len(self._kalshi_wave8_cache[1].get("rt_score") or []),
            "kalshi_w8_ndx": len(self._kalshi_wave8_cache[1].get("ndx_close") or []),
            "kalshi_w8_tsla": len(self._kalshi_wave8_cache[1].get("tsla_deliv") or []),
            "bom_is_actual": bool(self._bom_cache[1].get("is_actual")),
            "bom_rows": len(self._bom_cache[1].get("rows") or []),
            "steam_games": len(self._steam_cache[1]),
            "movie_events": len(movie_events),
            "clob_chunk_size": DEFAULT_CLOB_BOOKS_CHUNK_SIZE,
            "fast_refresh_count": int(getattr(self, "_fast_refresh_count", 0)),
            "last_fast_refresh_ts": round(sf(getattr(self, "_last_fast_refresh_ts", 0.0)), 3),
            "t7d_surface_events": len(t7d_events),
            "t7e_updown_markets": len(t7e_snap.get("updown_markets") or []),
            "t7e_crypto_partitions": len(t7e_snap.get("crypto_partitions") or []),
            "pinned_gamma_hydrated": len(_hydrated_pinned_mkts),
            "ufc_events": len(sports_tree_snap.get("ufc") or []),
            "tennis_events": len(sports_tree_snap.get("tennis") or []),
            "esports_bo3_events": len(esports_events),
            "flb_negrisk_events": len(flb_events),
            "closing_drift_candidates": len(closing_markets),
            "equity_vol_tickers": sorted(list(self._equity_vol_cache[1].keys())),
            "equity_candidates": len(equity_markets),
            "equity_ladder_candidates": len(equity_ladder_markets),
            "altcoin_vol_assets": sorted(list(self._altcoin_vol_cache[1].keys())),
            "altcoin_candidates": len(altcoin_markets),
            "zero_fee_ladder_events": len(ladder_events),
            "xtracker_windows": len(self._xtracker_cache[1]),
            "hrrr_stations": len(self._hrrr_cache[1]),
            "reward_pools": len(self._rewards_cache[1]),
            "paused_tracks": sorted(self.paused_tracks),
            "paused_subengines": sorted(self.paused_subengines),
        }

        # Query CLOB `seconds_delay` for up to 5 live ESPN games (cached 15m per condition_id)
        clob_delays: Dict[str, float] = {}
        live_cids: List[str] = []
        for g, ev in matched_pairs:
            if g.get("game_state") != "LIVE":
                continue
            for m in (ev.get("markets") or [])[:2]:
                cid = str(m.get("conditionId") or "")
                if cid:
                    live_cids.append(cid)
        for cid in list(dict.fromkeys(live_cids))[:5]:
            self._check_coop_stop(should_stop)
            cached = self._delay_cache.get(cid)
            if cached and (books_ts - cached[0]) < 900.0:
                clob_delays[cid] = cached[1]
            else:
                try:
                    cm = _http_json(f"https://clob.polymarket.com/markets/{cid}", timeout=5.0)
                    dly = sf(cm.get("seconds_delay"), 0.0) if isinstance(cm, Mapping) else 0.0
                    self._delay_cache[cid] = (time.time(), dly)
                    clob_delays[cid] = dly
                except Exception:
                    continue

        self._check_coop_stop(should_stop)
        # PCL-052: Stamp fresh `eval_ts = time.time()` right before evaluation & live signal emission
        # so multi-minute HTTP stalls can NEVER leak stale top-of-cycle `now_ts` into T2B or signals!
        eval_ts = time.time()
        self.state["feed_health"]["espn_age_sec"] = round(max(0.0, eval_ts - espn_fetched_ts), 2)
        res = self.run_cycle_with_data(
            now_ts=eval_ts,
            top_events=top_events,
            newest_markets=newest_markets,
            disputed_markets=disputed_markets,
            books=books,
            deribit_snap=self._deribit_cache[1],
            espn_games=self._espn_cache[1],
            xtracker_windows=self._xtracker_cache[1],
            hrrr_max_c=self._hrrr_cache[1],
            reward_pools=self._rewards_cache[1],
            clob_delays=clob_delays,
            sports_events=sports_events,
            crypto_markets=crypto_markets,
            weather_markets=weather_markets,
            ladder_events=ladder_events,
            global_weather_ens=self._global_wx_ens_cache[1],
            equity_vol_snap=self._equity_vol_cache[1],
            altcoin_vol_snap=self._altcoin_vol_cache[1],
            global_weather_markets=global_weather_markets,
            equity_markets=equity_markets,
            altcoin_markets=altcoin_markets,
            metar_obs=self._metar_cache[1],
            kalshi_snap=self._kalshi_cache[1],
            esports_events=esports_events,
            crypto_ladder_markets=crypto_ladder_markets,
            equity_ladder_markets=equity_ladder_markets,
            metar_weather_markets=metar_weather_markets,
            flb_events=flb_events,
            closing_markets=closing_markets,
            espn_fetched_ts=espn_fetched_ts,
            smart_money_cohorts=self._smart_money_cache[1],
            kalshi_t5b_snap=self._kalshi_t5b_cache[1],
            ornn_snap=self._ornn_cache[1],
            fed_futures=self._fed_futures_cache[1],
            usgs_quakes=self._usgs_cache[1],
            ornn_events=ornn_events,
            macro_events=macro_events,
            sports_tree_snap=sports_tree_snap,
            earthquake_events=quake_events,
            smart_money_markets=smart_money_markets,
            crypto_barrier_markets=crypto_barrier_markets,
            prop_markets=prop_markets,
            soccer_paired_events=soccer_paired_events,
            hit_barrier_events=hit_barrier_events,
            kalshi_t7c_snap=self._kalshi_t7c_cache[1],
            kalshi_wave7_snap=self._kalshi_wave7_cache[1],
            t7d_events=t7d_events,
            t7e_snap=t7e_snap,
            multi_venue_opt_snap=self._mv_opt_cache[1],
            yahoo_vol_indices=self._yahoo_vol_idx_cache[1],
            kalshi_wave8_snap=self._kalshi_wave8_cache[1],
            box_office_snap=self._bom_cache[1],
            steam_counts=self._steam_cache[1],
            movie_events=movie_events,
        )
        # PCL-095 / PCL-099: Save compact slim-market context for sub-10s `run_live_fast_refresh()` between full cycles,
        # pinning any active live-harvester open position ahead of pool slices & token caps so `fair_probs` stays <= 50s!
        _fast_alt_pool = [
            m for m in altcoin_markets[:30]
            if (lambda _p: _p is not None and _p[0] in DERIBIT_USDC_LINEAR_ASSETS and _p[0] != "TRX")(
                parse_altcoin_question(str(m.get("question") or ""))
            )
        ]
        self._last_live_signals_eval_ts = float(eval_ts)
        _fast_crypto = (
            _pin_markets_by_ids(crypto_ladder_markets, 50, _live_pinned_mids_cyc)
            + _pin_markets_by_ids(crypto_markets, 50, _live_pinned_mids_cyc)
            + _fast_alt_pool
        )
        _fast_crypto_ids = {str(m.get("id") or "") for m in _fast_crypto}
        _extra_crypto_mkts = [
            m for m in (list(crypto_ladder_markets) + list(crypto_markets))
            if str(m.get("id") or "") and str(m.get("id") or "") not in _fast_crypto_ids
        ][:80]
        _fast_cbar = _pin_markets_by_ids(crypto_barrier_markets, 40, _live_pinned_mids_cyc)
        _fast_cbar_ids = {str(m.get("id") or "") for m in _fast_cbar}
        _extra_cbar_mkts = [
            m for m in crypto_barrier_markets
            if str(m.get("id") or "") and str(m.get("id") or "") not in _fast_cbar_ids
        ][:30]
        _fast_eq = (
            _pin_markets_by_ids(equity_ladder_markets, 30, _live_pinned_mids_cyc)
            + _pin_markets_by_ids(equity_markets, 40, _live_pinned_mids_cyc)
        )
        _fast_eq_ids = {str(m.get("id") or "") for m in _fast_eq}
        _extra_eq_mkts = [
            m for m in (list(equity_ladder_markets) + list(equity_markets))
            if str(m.get("id") or "") and str(m.get("id") or "") not in _fast_eq_ids
        ][:50]
        _fast_metar = _pin_markets_by_ids(metar_weather_markets, 50, _live_pinned_mids_cyc)
        _fast_metar_ids = {str(m.get("id") or "") for m in _fast_metar}
        _extra_metar_mkts = [
            m for m in metar_weather_markets
            if str(m.get("id") or "") and str(m.get("id") or "") not in _fast_metar_ids
        ][:40]
        _fast_matched_sport_evs = [ev for _g, ev in matched_pairs]
        _fast_sport_pool = (
            _pin_events_by_market_ids(
                _fast_matched_sport_evs + list(sports_events), 16, _live_pinned_mids_cyc
            )
            if _live_pinned_mids_cyc
            else (_fast_matched_sport_evs[:16] if _fast_matched_sport_evs else list(sports_events)[:16])
        )
        # PCL-103: Keep TRX + top_events crypto/equity matchable markets isolated for fast-refresh T9K/T9J
        # (never leaking TRX into T2C/T4C/T5G) and retain non-pinned active in-play esports for T7A/T5H.
        _t9k_trx_mkts: List[Mapping[str, Any]] = []
        for _am in altcoin_markets:
            _pa_am = parse_altcoin_question(str(_am.get("question") or ""))
            if _pa_am is not None and _pa_am[0] == "TRX":
                _mid_am = str(_am.get("id") or "")
                if _mid_am and _mid_am not in _fast_crypto_ids:
                    _t9k_trx_mkts.append(_am)
                    if len(_t9k_trx_mkts) >= 15:
                        break
        _t9k_top_mkts: List[Mapping[str, Any]] = []
        _t9j_top_mkts: List[Mapping[str, Any]] = []
        for _tev in top_events:
            _teid = str(_tev.get("id") or "")
            for _tm in (_tev.get("markets") or ()):
                if not isinstance(_tm, Mapping):
                    continue
                _tmid = str(_tm.get("id") or "")
                if not _tmid:
                    continue
                _tq = str(_tm.get("question") or "")
                if (
                    len(_t9k_top_mkts) < 25
                    and _tmid not in _fast_crypto_ids
                    and _parse_deribit_crypto_market(_tq) is not None
                ):
                    _mc = dict(_tm) if ("_event_id" not in _tm and _teid) else _tm
                    if _mc is not _tm:
                        _mc["_event_id"] = _teid
                    _t9k_top_mkts.append(_mc)
                if (
                    len(_t9j_top_mkts) < 25
                    and _tmid not in _fast_eq_ids
                    and parse_equity_commodity_question(_tq) is not None
                ):
                    _mcj = dict(_tm) if ("_event_id" not in _tm and _teid) else _tm
                    if _mcj is not _tm:
                        _mcj["_event_id"] = _teid
                    _t9j_top_mkts.append(_mcj)
        _t9k_extra_mkts = _pin_markets_by_ids(_t9k_trx_mkts + _t9k_top_mkts, 25, _live_pinned_mids_cyc)
        _t9j_extra_mkts = _pin_markets_by_ids(_t9j_top_mkts, 25, _live_pinned_mids_cyc)
        _t9k_trx_toks: List[str] = []
        for _txm in _t9k_extra_mkts:
            _pa_tx = _parse_deribit_crypto_market(str(_txm.get("question") or ""))
            if _pa_tx is not None and _pa_tx[0] == "TRX":
                _yt_tx, _nt_tx = extract_yes_no_tokens(_txm)
                if _yt_tx and _nt_tx:
                    _t9k_trx_toks.extend([_yt_tx, _nt_tx])
        _t9_crypto_slot = list(dict.fromkeys(_t9k_trx_toks[:8] + crypto_toks))[:68]
        _t9_tail_toks: List[str] = []
        for _tm_tok in list(_t9k_extra_mkts) + list(_t9j_extra_mkts):
            _yt_t9, _nt_t9 = extract_yes_no_tokens(_tm_tok)
            if _yt_t9 and _nt_t9:
                _t9_tail_toks.extend([_yt_t9, _nt_t9])
        _esp_pre_evs = [eev for eev in esports_events if not bool(eev.get("_is_inplay"))]
        _esp_inp_evs = [
            eev for eev in esports_events
            if bool(eev.get("_is_inplay")) and not bool(eev.get("_pinned_fair_prob_only"))
        ]
        _esp_seen_ids: Set[str] = set()
        _esp_dedup_evs: List[Mapping[str, Any]] = []
        for _eev in list(_esp_pre_evs[:9]) + list(_esp_inp_evs[:3]) + list(esports_events):
            _eeid = str(_eev.get("id") or "")
            if _eeid and _eeid in _esp_seen_ids:
                continue
            if _eeid:
                _esp_seen_ids.add(_eeid)
            _esp_dedup_evs.append(_eev)
        # Sum of core slices = 88+68(crypto+_t9k_trx<=8)+40+36+44+80+76+40+36+36+32+24 = 600 exact ceiling
        # (zero tail truncation on macro/tennis/ufc!), while slack under 600 also hydrates `top_events` extras.
        _fast_toks = list(dict.fromkeys(
            crypto_lad_toks[:88] + _t9_crypto_slot + crypto_bar_toks[:40]
            + eq_lad_toks[:36] + eq_toks[:44] + metar_wx_toks[:80]
            + _fast_esports_toks + sports_toks[:40] + prop_toks[:36]
            + macro_toks[:36] + tennis_toks[:32] + ufc_toks[:24]
            + _t9_tail_toks
        ))[:600]
        self._last_live_refresh_ctx = {
            "saved_ts": eval_ts,
            "live_open_tokens": _live_pinned_pair_toks,
            "live_tokens": _fast_toks,
            "crypto_pool": _fast_crypto,
            "extra_crypto_mkts": _extra_crypto_mkts,
            "crypto_barrier_markets": _fast_cbar,
            "extra_crypto_bar_mkts": _extra_cbar_mkts,
            "equity_pool": _fast_eq,
            "extra_equity_mkts": _extra_eq_mkts,
            "t9k_extra_mkts": _t9k_extra_mkts,
            "t9j_extra_mkts": _t9j_extra_mkts,
            "metar_pool": _fast_metar,
            "extra_metar_mkts": _extra_metar_mkts,
            "esports_events": _pin_events_by_market_ids(_esp_dedup_evs, 12, _live_pinned_mids_cyc),
            "ufc_events": _pin_events_by_market_ids(sports_tree_snap.get("ufc") or (), 4, _live_pinned_mids_cyc),
            "tennis_events": _pin_events_by_market_ids(sports_tree_snap.get("tennis") or (), 10, _live_pinned_mids_cyc),
            "macro_events": _pin_events_by_market_ids(macro_prio, 8, _live_pinned_mids_cyc),
            "sport_evs": _fast_sport_pool,
            "prop_markets": _pin_markets_by_ids(_interleaved_props, 40, _live_pinned_mids_cyc),
            "t5j_events": (
                _pin_events_by_market_ids(flb_events, 10, _live_pinned_mids_cyc)
                + _pin_events_by_market_ids(ladder_events, 8, _live_pinned_mids_cyc)
            ),
        }
        self._maybe_run_midcycle_fast_refresh(should_stop=should_stop, min_age_sec=50.0)
        if len(self._delay_cache) > 128:
            self._delay_cache = {k: v for k, v in self._delay_cache.items() if (eval_ts - v[0]) < 900.0}
        for tr in self.state["tracks"].values():
            if len(tr.get("closed_trades") or []) > 500:
                tr["closed_trades"] = tr["closed_trades"][-500:]
        del (
            books, top_events, crypto_markets, crypto_barrier_markets, weather_markets, global_weather_markets,
            equity_markets, altcoin_markets, crypto_ladder_markets, equity_ladder_markets,
            metar_weather_markets, flb_events, closing_markets, prop_markets,
        )
        return res

    def render_scoreboard_markdown(self) -> str:
        up_h = max(0.0, (sf(self.state.get("updated_ts")) - sf(self.state.get("started_ts"))) / 3600.0)
        lines: List[str] = [
            "# Dominus Wave B — Barbell Multi-Strategy Read-Only Shadow Arena Scoreboard",
            "",
            f"**Updated:** `{self.state.get('updated_utc')}` | **Uptime:** `{up_h:.2f}h` | "
            f"**Cycles:** `{self.state.get('cycle_count')}` | **Virtual NAV:** `${self.nav_usd:.2f}` | "
            f"**RSS:** `{self.state.get('rss_mib', 0.0):.1f} MiB` | **Prod Impact:** `ZERO (PAA_SIGNING_DISABLED=1)`",
            "",
            "## 1. Per-Track Live Shadow Performance & Graduation Gate Status",
            "",
            "| Track | Open | Resting | Closed (`Clusters/Req`) | W/L (`WR`) | **Realized PnL** | **1.5x Stress** | `CI95_lo` | `BSS` | Flow-Veto Flagged | Verdict |",
            "| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |",
        ]
        for tid in TRACK_IDS:
            tr = self.state["tracks"][tid]
            g = grade_barbell_track(tid, tr.get("closed_trades") or [])
            open_n = len(tr.get("open_positions") or {})
            rest_n = len(tr.get("resting_quotes") or {})
            ci_s = f"`${g['ci95_lo_cluster_usd']:+.3f}`" if g["n_clusters"] >= 2 else "`n<2`"
            lines.append(
                f"| `{tid}` | `{open_n}` | `{rest_n}` | `{g['n_trades']}` (`{g['n_clusters']}/{g['required_sample']}`) | "
                f"`{g['wins']}/{g['losses']}` (`{g['win_rate_pct']:.0f}%`) | **`${g['realized_pnl_usd']:+.2f}`** | "
                f"`${g['stress_15x_pnl_usd']:+.2f}` | {ci_s} | `{g['bss']:+.3f}` | "
                f"`{g['veto_flagged_n']}` (`${g['veto_flagged_pnl_usd']:+.2f}`) | **{g['verdict']}** |"
            )

        hist = self.state.get("s1_delay_histogram") or {}
        fh = self.state.get("feed_health") or {}
        lines.extend([
            "",
            "## 2. Diagnostic Telemetry",
            f"- **Live Free Feed Health (`$0/mo`):** `{json.dumps(fh, sort_keys=True)}`",
            f"- **Observed Live Sports CLOB `seconds_delay` Distribution (`S1` Gate >= 2s):** `{json.dumps(hist, sort_keys=True)}`",
            "- **Graduation Bar (No Auto-Live; Owner Review Required):** `N >= 50` independent clusters (`15` clusters + `0` losses for pure-`R0` `R0_01`..`R0_32` & `S4A`, `100` fills for `S1`), `Realized PnL > 0`, `1.5x Stress PnL > 0`, `Bootstrap CI95_lo > 0`, and `BSS >= +0.05` (for `R2` sleeves).",
        ])
        return "\n".join(lines) + "\n"

    def persist(self) -> None:
        _atomic_write_text(self.state_path, json.dumps(self.state, indent=2) + "\n", self.out_dir)
        _atomic_write_text(self.scoreboard_path, self.render_scoreboard_markdown(), self.out_dir)


def main(argv: Optional[Sequence[str]] = None) -> int:
    strip_sensitive_env_inplace()
    parser = argparse.ArgumentParser(description="Dominus Wave B Barbell Read-Only Shadow Arena")
    parser.add_argument("--out-dir", type=str, default=str(DEFAULT_OUT_DIR))
    parser.add_argument("--nav-usd", type=float, default=DEFAULT_VIRTUAL_NAV_USD)
    parser.add_argument("--interval-sec", type=float, default=45.0)
    parser.add_argument(
        "--full-cycle-interval-sec",
        type=float,
        default=180.0,
        help="Minimum seconds between full 88-track shadow cycles; intermediate --interval-sec ticks run live-only fast refresh",
    )
    parser.add_argument("--max-cycles", type=int, default=0, help="0 = run forever; >0 = run N full cycles and exit")
    parser.add_argument("--enable-all-tracks", action="store_true", help="Run all tracks including paused/losing tracks")
    args = parser.parse_args(argv)

    stop_requested = False
    arena: Optional[BarbellShadowArena] = None

    def _on_sig(signum: int, _frame: Any) -> None:
        nonlocal stop_requested
        stop_requested = True
        if arena is not None:
            arena.request_stop()

    signal.signal(signal.SIGTERM, _on_sig)
    signal.signal(signal.SIGINT, _on_sig)

    arena = BarbellShadowArena(
        out_dir=Path(args.out_dir),
        nav_usd=float(args.nav_usd),
        paused_tracks=() if args.enable_all_tracks else PAUSED_LIVE_SHADOW_TRACKS,
        paused_subengines=() if args.enable_all_tracks else PAUSED_LIVE_SHADOW_SUBENGINES,
        max_t5b_macro_tte_days=14.5,
        min_t5b_sports_maker_edge_bps=0.0 if args.enable_all_tracks else 250.0,
        fail_closed_missing_macro_tte=not args.enable_all_tracks,
    )
    ran = 0
    full_iv = max(float(args.interval_sec), float(args.full_cycle_interval_sec))
    last_full_mono = 0.0
    while not stop_requested:
        t0 = time.monotonic()
        need_full = (ran == 0) or (args.max_cycles > 0) or ((t0 - last_full_mono) >= full_iv)
        if need_full:
            res = arena.run_live_cycle(should_stop=lambda: stop_requested)
            ran += 1
            last_full_mono = time.monotonic()
            if res.get("stopped"):
                print(
                    f"[{_utc_iso()}] [BARBELL-SHADOW] cooperative shutdown during cycle (ran={ran})",
                    flush=True,
                )
                break
            print(
                f"[{_utc_iso()}] [BARBELL-SHADOW] cycle={res['cycle']} settled={res['settled']} rss={res['rss_mib']:.1f}MiB",
                flush=True,
            )
            if args.max_cycles > 0 and ran >= args.max_cycles:
                break
        else:
            _since_fast = time.time() - float(getattr(arena, "_last_fast_refresh_ts", 0.0) or 0.0)
            if 0.0 <= _since_fast < 15.0:
                sleep_s = max(1.0, float(args.interval_sec) - _since_fast)
                end_t = time.monotonic() + sleep_s
                while not stop_requested and time.monotonic() < end_t:
                    time.sleep(min(0.25, max(0.05, end_t - time.monotonic())))
                continue
            fres = arena.run_live_fast_refresh(should_stop=lambda: stop_requested)
            if fres.get("stopped"):
                print(
                    f"[{_utc_iso()}] [BARBELL-SHADOW] cooperative shutdown during fast_refresh (ran={ran})",
                    flush=True,
                )
                break
            print(
                f"[{_utc_iso()}] [BARBELL-SHADOW] fast_refresh=#{fres.get('fast_refresh_count', 0)} "
                f"books={fres.get('books_fetched', 0)}/{fres.get('books_requested', 0)} "
                f"elapsed={fres.get('elapsed_sec', 0.0):.2f}s rss={fres.get('rss_mib', 0.0):.1f}MiB",
                flush=True,
            )
        sleep_s = max(1.0, float(args.interval_sec) - (time.monotonic() - t0))
        end_t = time.monotonic() + sleep_s
        while not stop_requested and time.monotonic() < end_t:
            time.sleep(min(0.25, max(0.05, end_t - time.monotonic())))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
