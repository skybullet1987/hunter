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
import ctypes
from datetime import datetime, timezone
import gc
import gzip
import json
import math
import os
from pathlib import Path
import re
import signal
import sys
import time
from typing import Any, Dict, List, Mapping, Optional, Sequence, Set, Tuple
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
    evaluate_t5j_zero_fee_upspike_fade_and_polarity,
    extract_question_date_ymd,
    grade_barbell_track,
    has_negation_polarity,
    invert_bo3_match_prob,
    kalshi_weather_bracket_implied_bid_ask,
    parse_altcoin_question,
    parse_clob_book_payload,
    parse_count_bucket_bounds,
    parse_earthquake_question,
    parse_equity_commodity_question,
    parse_fed_decision_bucket,
    parse_iso_ts,
    parse_kalshi_event_ticker_date_ymd,
    parse_ornn_markdown_history,
    parse_ornn_market_question,
    parse_sports_alt_line,
    parse_temp_bucket_f,
    parse_temp_bucket_with_tails_c,
    poisson_binomial_pmf,
    resolve_canonical_fee_params,
    sf,
)
from src.polymarket_research.sleeve_registry import BARBELL_TRACK_TO_LIVE_SLEEVE  # noqa: E402

DEFAULT_OUT_DIR = REPO_ROOT / "data" / "barbell_shadow_arena"

# S4A is structurally impossible on Polymarket's mirrored binary books (see run_cycle_with_data §2).
S4A_RETIRED_STRUCTURAL: bool = True

# Tier 2 live-arena pruning: pause structurally negative-EV or 0-signal shadow tracks in production
# `main()` runtime to eliminate Open-Meteo/live-sports HTTP waste while preserving all unit tests
# and continuing to settle any pre-existing open positions cleanly.
PAUSED_LIVE_SHADOW_TRACKS: FrozenSet[str] = frozenset({
    "S1_INPLAY_DELAY_MM",
    "S3_IPO_ANCHORED_FIRST_PRICER",
    "S4A_DISPUTED_COMPLETE_SET_MERGE",
    "T3A_HRRR_WEATHER_NO",
    "T3A_GLOBAL_ENSEMBLE_WEATHER_NO",
    "T4E_SPORTS_HEAVY_FAV_MAKER",
    "T4F_LIVE_SCOREBOARD_WINPROB",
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
    req = urllib.request.Request(url, data=data_bytes, headers=headers, method=method.upper())
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
        if str(resp.headers.get("Content-Encoding") or "").lower() == "gzip":
            raw = gzip.decompress(raw)
        return json.loads(raw.decode("utf-8"))


def _http_text(url: str, *, timeout: float = 8.0) -> str:
    assert_public_readonly_url("GET", url)
    headers = {"User-Agent": "DominusBarbellShadow/1.0", "Accept-Encoding": "gzip"}
    req = urllib.request.Request(url, headers=headers, method="GET")
    with urllib.request.urlopen(req, timeout=timeout) as resp:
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


def fetch_clob_books_batch(token_ids: Sequence[str], now_ts: float) -> Dict[str, L2BookSnapshot]:
    out: Dict[str, L2BookSnapshot] = {}
    uniq = list(dict.fromkeys(str(t) for t in token_ids if t))
    for i in range(0, len(uniq), 40):
        chunk = uniq[i : i + 40]
        try:
            payload = [{"token_id": tid} for tid in chunk]
            resp = _http_json("https://clob.polymarket.com/books", method="POST", body=payload, timeout=10.0)
            if isinstance(resp, list):
                for item in resp:
                    if isinstance(item, Mapping):
                        tid = str(item.get("asset_id") or item.get("token_id") or "")
                        if tid:
                            out[tid] = parse_clob_book_payload(tid, item, ts=now_ts)
        except Exception:
            continue
    return out


def fetch_deribit_iv_snapshot() -> Dict[str, Dict[str, Any]]:
    """Fetches public BTC & ETH index spot + option book summaries from Deribit (`$0/mo`)."""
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
            spot = idx_spot
            nearest_tte = 1e18
            nearest_upx = 0.0
            opts: List[Tuple[float, float, float]] = []  # (tte_days, strike, iv_dec)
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
                if 0.25 <= tte_d <= 35.0:
                    opts.append((tte_d, k_s, iv))
            spot_source = "deribit_index" if idx_spot > 0.0 else "nearest_option_underlying"
            if spot <= 0.0 and nearest_upx > 0.0:
                spot = nearest_upx
            if spot > 0.0 and opts:
                result[ccy] = {"spot": spot, "spot_source": spot_source, "options": opts, "ts": now_ts}
        except Exception:
            continue
    return result


def lookup_deribit_iv(snap: Mapping[str, Any], strike: float, tte_days: float) -> Optional[float]:
    opts = snap.get("options") or []
    if not opts:
        return None
    best_iv: Optional[float] = None
    best_dist = 1e18
    for o_tte, o_k, o_iv in opts:
        d_t = abs(o_tte - tte_days) / max(1.0, tte_days)
        d_k = abs(math.log(max(1.0, o_k) / max(1.0, strike)))
        dist = d_t * 0.6 + d_k * 2.0
        if dist < best_dist:
            best_dist = dist
            best_iv = o_iv
    return best_iv if best_dist <= 1.25 else None


def lookup_deribit_atm_iv(snap: Optional[Mapping[str, Any]], tte_days: float) -> Optional[float]:
    """Returns ATM implied volatility from a Deribit snapshot (`ETH` used as altcoin vol floor)."""
    if not isinstance(snap, Mapping):
        return None
    spot = sf(snap.get("spot"))
    if spot <= 0.0:
        return None
    return lookup_deribit_iv(snap, spot, tte_days)


_ESPN_BASE = "https://site.api.espn.com/apis/site/v2/sports"
# (league_tag, scoreboard_url, is_three_way_1x2). NCAAB uses `groups=50` (all Division I) because the
# default scoreboard only lists a handful of featured games; CFB default group is FBS.
ESPN_SCOREBOARD_ENDPOINTS: Tuple[Tuple[str, str, bool], ...] = (
    ("NBA", f"{_ESPN_BASE}/basketball/nba/scoreboard", False),
    ("NHL", f"{_ESPN_BASE}/hockey/nhl/scoreboard", False),
    ("NFL", f"{_ESPN_BASE}/football/nfl/scoreboard", False),
    ("NCAAB", f"{_ESPN_BASE}/basketball/mens-college-basketball/scoreboard?groups=50&limit=200", False),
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


def _espn_team_aliases(team: Mapping[str, Any]) -> List[str]:
    out: List[str] = []
    for k in ("shortDisplayName", "displayName", "location", "name"):
        v = str(team.get(k) or "").strip()
        if v and v not in out:
            out.append(v)
    return out


def fetch_espn_sports_snapshot(
    endpoints: Sequence[Tuple[str, str, bool]] = ESPN_SCOREBOARD_ENDPOINTS,
) -> List[Dict[str, Any]]:
    """Fetches NBA/NHL/NFL/NCAAB/CFB + major soccer scoreboards with de-vigged moneylines (`$0/mo`)."""
    games: List[Dict[str, Any]] = []
    for league, url, three_way in endpoints:
        try:
            doc = _http_json(url, timeout=7.0)
            for ev in (doc.get("events") or []):
                comp = (ev.get("competitions") or [{}])[0]
                st_name = str(((comp.get("status") or {}).get("type") or {}).get("name") or "")
                if st_name == "STATUS_SCHEDULED":
                    gstate = "PREGAME"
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
                odds_list = comp.get("odds") or []
                if odds_list and isinstance(odds_list[0], Mapping):
                    p_home, p_away, p_draw = parse_espn_devigged_moneyline(odds_list[0], three_way=three_way)
                st_obj = comp.get("status") if isinstance(comp.get("status"), Mapping) else {}
                h_score_raw = home.get("score")
                a_score_raw = away.get("score")
                h_score = int(sf(h_score_raw, -1)) if h_score_raw not in (None, "") else None
                a_score = int(sf(a_score_raw, -1)) if a_score_raw not in (None, "") else None
                period_v = int(sf(st_obj.get("period"), 0))
                clock_v = sf(st_obj.get("clock"), -1.0)
                games.append({
                    "league": league,
                    "event_id": f"{league}_{ev.get('id')}",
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
    t = re.split(r"\s+-\s+more markets", t, flags=re.IGNORECASE)[0]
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
        rep_ts = parse_iso_ts(row.get("reportTime"))
        if rep_ts <= 0.0 or (now_ts - rep_ts) > 26.0 * 3600.0 or (rep_ts - now_ts) > 600.0:
            continue
        tz_off = int(station_tz_offsets[icao])
        loc_dt = datetime.fromtimestamp(rep_ts + tz_off, tz=timezone.utc)
        d_key = loc_dt.strftime("%Y-%m-%d")
        loc_h = loc_dt.hour + (loc_dt.minute / 60.0)
        raw_ob = str(row.get("rawOb") or "")
        has_maint = bool(raw_ob.rstrip().endswith("$") or " $" in raw_ob)
        st_bucket = out.setdefault(icao, {})
        cur = st_bucket.get(d_key)
        if cur is None:
            st_bucket[d_key] = {
                "max_c": temp_c,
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
            if temp_c > cur["max_c"]:
                cur["max_c"] = temp_c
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
    return {"weather": weather_rows, "price": price_rows, "sports": sports_rows}


_ESPORTS_KEEP_SMTS = frozenset({"moneyline", "child_moneyline", "totals", "map_handicap"})


def fetch_gamma_esports_bo3_events(now_ts: float, *, max_events: int = 15) -> List[Dict[str, Any]]:
    """
    PCL-050: Fetches active high-volume Polymarket Esports BO3 events (`tag_slug=esports`, `limit=15`),
    retaining ONLY `moneyline`, `child_moneyline` (Game/Map 1 Winner), `totals` (O/U 2.5), and
    `map_handicap` (-1.5/+1.5) so RAM and token usage stay tiny (`<= 6` markets/event).
    """
    out: List[Dict[str, Any]] = []
    try:
        res = _http_json(
            f"https://gamma-api.polymarket.com/events?active=true&closed=false&tag_slug=esports&limit={max(5, int(max_events))}&order=volume24hr&ascending=false",
            timeout=10.0,
        )
    except Exception:
        return out
    if not isinstance(res, list):
        return out
    for ev in res:
        if not isinstance(ev, Mapping):
            continue
        eid = str(ev.get("id") or "")
        title = str(ev.get("title") or "")
        if not eid or "bo3" not in title.lower():
            continue
        kept: List[Dict[str, Any]] = []
        for m in (ev.get("markets") or []):
            if not isinstance(m, Mapping) or m.get("closed") or m.get("acceptingOrders") is False:
                continue
            smt = str(m.get("sportsMarketType") or "").strip().lower()
            if smt not in _ESPORTS_KEEP_SMTS:
                continue
            q = str(m.get("question") or "")
            ql = q.lower()
            if smt == "child_moneyline" and not any(k in ql for k in ("game 1", "map 1", "game 2", "map 2")):
                continue
            if smt == "totals" and "2.5" not in ql:
                continue
            if smt == "map_handicap" and "1.5" not in ql:
                continue
            kept.append(_slim_gamma_market(m))
            if len(kept) >= 8:
                break
        if any(str(x.get("sportsMarketType") or "").lower() == "moneyline" for x in kept) and len(kept) >= 2:
            out.append({
                "id": eid,
                "title": title[:140],
                "endDate": ev.get("endDate"),
                "negRisk": bool(ev.get("negRisk")),
                "negRiskAugmented": bool(ev.get("negRiskAugmented")),
                "markets": kept,
            })
    return out


# ---------------------------------------------------------------------------
# PCL-056 Wave-3 Public Read-Only Feed Fetchers (`$0/mo`, Swapless RAM-Safe)
# ---------------------------------------------------------------------------

def fetch_smart_money_cohort_signals(now_ts: float, *, max_wallets: int = 12) -> Dict[str, Dict[str, Any]]:
    """
    PCL-056 (`T5A`): Read-only Polymarket Data API v2 category-specialist consensus tracker.
    1. Queries `/v2/leaderboard` across `POLITICS`, `ECONOMICS`, `CRYPTO`, `TECH`, `CULTURE` (`MONTH`, `PNL`).
    2. Isolates true directional specialists (`pnl >= $5k`, `$20k <= vol <= $50M`, `roi >= 10%`),
       excluding two-sided MMs and tiny-volume lucky bets.
    3. Polls recent `TRADE` activity (`<= 12h`) per specialist and returns ONLY `(condition_id)` entries
       where `>= 2` independent specialists bought the SAME side (`>= $400` total cohort notional).
    """
    specialists: Dict[str, Tuple[str, float]] = {}  # wallet -> (category, roi)
    for cat in ("POLITICS", "ECONOMICS", "CRYPTO", "TECH", "CULTURE"):
        try:
            doc = _http_json(
                f"https://data-api.polymarket.com/v2/leaderboard?category={cat}&time_period=MONTH&sort_by=PNL&limit=10",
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
            if not w or pnl < 5000.0 or not (20000.0 <= vol <= 50_000_000.0):
                continue
            roi = pnl / vol
            if roi < 0.10:
                continue
            if w not in specialists or roi > specialists[w][1]:
                specialists[w] = (cat.lower(), round(roi, 4))

    ranked = sorted(specialists.items(), key=lambda kv: -kv[1][1])[:max(4, int(max_wallets))]
    # (condition_id, side_outcome) -> {wallets: set, notional, sum_px_notional, sum_roi, cat}
    buckets: Dict[Tuple[str, str], Dict[str, Any]] = {}
    cutoff_ts = float(now_ts) - 12.0 * 3600.0
    for wallet, (cat, roi) in ranked:
        try:
            doc = _http_json(
                f"https://data-api.polymarket.com/v2/activity?user={wallet}&type=TRADE&limit=25",
                timeout=6.0,
            )
        except Exception:
            continue
        rows = doc.get("data") if isinstance(doc, Mapping) else (doc if isinstance(doc, list) else [])
        for tr in rows or []:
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
            if not cid or usdc < 150.0 or not (0.06 <= px <= 0.94):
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
            bk = buckets.setdefault(
                (cid, side_out),
                {"wallets": set(), "notional": 0.0, "px_notional": 0.0, "roi_sum": 0.0, "category": cat},
            )
            if wallet not in bk["wallets"]:
                bk["wallets"].add(wallet)
                bk["roi_sum"] += roi
            bk["notional"] += usdc
            bk["px_notional"] += px * usdc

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


def fetch_kalshi_t5b_macro_and_ext_sports(now_ts: float) -> Dict[str, List[Dict[str, Any]]]:
    """
    PCL-056 (`T5B`): Read-only Kalshi institutional quotes for Macro (`KXFEDDECISION`, `KXCPI`, `KXU3`)
    and extended Pro Sports (`KXNCAAMBGAME`, `KXUFCFIGHT`) for `0%`-fee Maker sports execution.
    """
    macro_rows: List[Dict[str, Any]] = []
    for series, mkind in (("KXFEDDECISION", "FED"), ("KXCPI", "CPI"), ("KXU3", "U3")):
        try:
            doc = _http_json(
                f"https://api.elections.kalshi.com/trade-api/v2/markets?series_ticker={series}&status=open&limit=40",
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
            if close_ts <= now_ts or (close_ts - now_ts) > 90.0 * 86400.0:
                continue
            tk = str(m.get("ticker") or "")
            sub = str(m.get("yes_sub_title") or "")
            bucket_k = parse_fed_decision_bucket(tk) or parse_fed_decision_bucket(sub) if mkind == "FED" else None
            fl = sf(m.get("floor_strike"), -999.0)
            macro_rows.append({
                "series": series,
                "kind": mkind,
                "event_ticker": str(m.get("event_ticker") or ""),
                "ticker": tk,
                "title": str(m.get("title") or "")[:100],
                "sub_title": sub[:60],
                "fed_bucket": bucket_k,
                "strike_type": str(m.get("strike_type") or "").strip().lower(),
                "floor_strike": fl if fl > -900.0 else None,
                "close_ts": close_ts,
                "date_ymd": str(m.get("close_time") or "")[:10],
                "yes_bid": round(yb, 4),
                "yes_ask": round(ya, 4),
            })

    ext_sports: List[Dict[str, Any]] = []
    for series, league in (("KXNCAAMBGAME", "NCAAB"), ("KXUFCFIGHT", "UFC")):
        try:
            doc = _http_json(
                f"https://api.elections.kalshi.com/trade-api/v2/markets?series_ticker={series}&status=open&limit=40",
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
    return {"macro": macro_rows, "ext_sports": ext_sports}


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
        mkts = [_slim_gamma_market(m) for m in (ev.get("markets") or []) if isinstance(m, Mapping) and not m.get("closed") and m.get("acceptingOrders") is not False][:16]
        if mkts:
            out.append({
                "id": str(ev["id"]),
                "title": str(ev.get("title") or "")[:140],
                "endDate": ev.get("endDate"),
                "negRisk": bool(ev.get("negRisk")),
                "negRiskAugmented": bool(ev.get("negRiskAugmented")),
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
            mkts = [_slim_gamma_market(m) for m in (ev.get("markets") or []) if isinstance(m, Mapping) and not m.get("closed") and m.get("acceptingOrders") is not False][:16]
            if mkts:
                out.append({
                    "id": eid,
                    "title": str(ev.get("title") or "")[:140],
                    "endDate": ev.get("endDate"),
                    "negRisk": bool(ev.get("negRisk")),
                    "negRiskAugmented": bool(ev.get("negRiskAugmented")),
                    "markets": mkts,
                })
    return out


def fetch_gamma_sports_alt_trees_and_combat(now_ts: float) -> Dict[str, List[Dict[str, Any]]]:
    """
    PCL-056 (`T5C` + `T5H`): Fetches bounded tight-book alt-spread/total sports game trees
    (NBA/NFL/NHL/NCAAB, `<= 16` tight full-game lines/event) plus UFC (`tag_slug=ufc`) and
    Tennis (`tag_slug=tennis`) internal probability trees (`< 120` total markets).
    """
    alt_trees: List[Dict[str, Any]] = []
    ufc_evs: List[Dict[str, Any]] = []
    tennis_evs: List[Dict[str, Any]] = []

    # 1. High-volume pro sports game trees (filter strictly to full-game spreads/totals/moneyline with tight Gamma quotes)
    try:
        res = _http_json(
            "https://gamma-api.polymarket.com/events?active=true&closed=false&tag_slug=games&limit=24&order=volume24hr&ascending=false",
            timeout=10.0,
        )
        for ev in res if isinstance(res, list) else []:
            if not isinstance(ev, Mapping) or len(alt_trees) >= 8:
                continue
            eid = str(ev.get("id") or "")
            title = str(ev.get("title") or "")
            if not eid or (" vs. " not in title.lower() and " vs " not in title.lower()):
                continue
            raw_mkts = ev.get("markets") or []
            if len(raw_mkts) < 6:
                continue
            tags_l = {str(t.get("slug") or "").lower() for t in (ev.get("tags") or []) if isinstance(t, Mapping)}
            if any(x in tags_l for x in ("esports", "dota-2", "counter-strike-2", "valorant", "soccer", "tennis", "ufc")):
                continue
            league = "NBA" if "nba" in tags_l else ("NFL" if "nfl" in tags_l else ("NHL" if "nhl" in tags_l else ("NCAAB" if ("ncaab" in tags_l or "ncaa" in tags_l or "cbb" in tags_l) else "PRO")))
            kept: List[Dict[str, Any]] = []
            for m in raw_mkts:
                if not isinstance(m, Mapping) or m.get("closed") or m.get("acceptingOrders") is False:
                    continue
                smt = str(m.get("sportsMarketType") or "").strip().lower()
                if smt not in ("spreads", "totals", "moneyline"):
                    continue
                if smt != "moneyline" and parse_sports_alt_line(str(m.get("question") or ""), smt, str(m.get("groupItemTitle") or "")) is None:
                    continue
                bb, ba = sf(m.get("bestBid"), 0.0), sf(m.get("bestAsk"), 0.0)
                if bb > 0.0 and ba > bb and (ba - bb) > 0.08:
                    continue
                kept.append(_slim_gamma_market(m))
                if len(kept) >= 16:
                    break
            if len(kept) >= 4:
                alt_trees.append({
                    "id": eid,
                    "title": title[:140],
                    "league": league,
                    "endDate": ev.get("endDate"),
                    "negRisk": bool(ev.get("negRisk")),
                    "markets": kept,
                })
    except Exception:
        pass

    # 2. UFC fight partition trees (`moneyline`, `ufc_go_the_distance`, `ufc_method_of_victory`, `ufc_method_of_finish`)
    _ufc_smts = frozenset({"moneyline", "ufc_go_the_distance", "ufc_method_of_victory", "ufc_method_of_finish", "totals"})
    try:
        res = _http_json(
            "https://gamma-api.polymarket.com/events?active=true&closed=false&tag_slug=ufc&limit=8&order=volume24hr&ascending=false",
            timeout=9.0,
        )
        for ev in res if isinstance(res, list) else []:
            if not isinstance(ev, Mapping) or not ev.get("id"):
                continue
            kept = [
                _slim_gamma_market(m)
                for m in (ev.get("markets") or [])
                if isinstance(m, Mapping) and not m.get("closed") and m.get("acceptingOrders") is not False
                and str(m.get("sportsMarketType") or "").strip().lower() in _ufc_smts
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

    # 3. Tennis BO3 match trees (`moneyline`, `totals`, `spreads` / set handicap)
    try:
        res = _http_json(
            "https://gamma-api.polymarket.com/events?active=true&closed=false&tag_slug=tennis&limit=10&order=volume24hr&ascending=false",
            timeout=9.0,
        )
        for ev in res if isinstance(res, list) else []:
            if not isinstance(ev, Mapping) or not ev.get("id"):
                continue
            kept = [
                _slim_gamma_market(m)
                for m in (ev.get("markets") or [])
                if isinstance(m, Mapping) and not m.get("closed") and m.get("acceptingOrders") is not False
            ][:8]
            if len(kept) >= 2:
                tennis_evs.append({
                    "id": str(ev["id"]),
                    "title": str(ev.get("title") or "")[:140],
                    "endDate": ev.get("endDate"),
                    "negRisk": bool(ev.get("negRisk")),
                    "markets": kept,
                })
    except Exception:
        pass

    return {"alt_trees": alt_trees, "ufc": ufc_evs, "tennis": tennis_evs}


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
    max_markets: int = 360,
    lookback_h: float = 6.0,
    lookahead_h: float = 168.0,
) -> List[Dict[str, Any]]:
    """
    Builds slim per-game synthetic events (`{"id","title","markets":[moneylines]}`) for T2B/S1
    matching from Gamma `/markets?sports_market_types=moneyline` (full-game moneylines only).
    """
    by_ev: Dict[str, Dict[str, Any]] = {}
    n_total = 0
    for league_hint, tag_id, pages in tags:
        for pg in range(max(1, int(pages))):
            if n_total >= max_markets:
                break
            url = (
                "https://gamma-api.polymarket.com/markets?active=true&closed=false"
                f"&sports_market_types=moneyline&tag_id={int(tag_id)}&limit=50&offset={pg * 50}"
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
                if str(m.get("sportsMarketType") or "") != "moneyline":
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
                if len(slot["markets"]) < 4 and not any(str(x.get("id")) == str(m.get("id")) for x in slot["markets"]):
                    slot["markets"].append(_slim_gamma_market(m))
                    n_total += 1
            del res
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
) -> List[Dict[str, Any]]:
    """
    PCL-050: Selects today/near-term (`TTE <= 2.5d`) global highest-temperature markets (INCLUDING
    lower/upper open-ended tails & wider price bands) for `T3E_LIVE_METAR_WEATHER_LOCK` and
    `T4H_KALSHI_ORACLE_LAG` exact-airport weather matching (`KMIA` hard-excluded).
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
            end_ts = parse_iso_ts(m.get("endDate"))
            if end_ts > 0.0 and ((end_ts - now_ts) < -4.0 * 3600.0 or (end_ts - now_ts) > 2.5 * 86400.0):
                continue
            p_yes = _outcome0_price(m)
            if p_yes is not None and not (0.02 <= p_yes <= 0.85):
                continue
            seen.add(mid)
            sm = _slim_gamma_market(m)
            sm["_event_id"] = str(ev.get("id") or "")
            by_city.setdefault(matched_st, []).append(sm)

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
            "endDate": ev.get("endDate"),
            "negRisk": True,
            "negRiskAugmented": False,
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
    "volumeNum", "volume", "feesEnabled", "feeType",
    "umaResolutionStatus", "endDate", "createdAt", "closed", "outcomePrices",
    # Coverage audit 2026-11-30: `negRisk` MUST survive slimming so emitted live signals sign
    # against the correct exchange (soccer 1X2 + crypto bucket events are negRisk=True), and
    # `sportsMarketType` / `gameStartTime` let T2B restrict to full-game moneylines only.
    "negRisk", "sportsMarketType", "gameStartTime", "groupItemTitle",
)
_PROP_DROP_WORDS = ("points", "rebounds", "assists", "yards", "touchdown", "receptions", "completions", "rushing", "passing", "saves", "shots on goal", "strikeouts")


def _slim_gamma_market(m: Mapping[str, Any]) -> Dict[str, Any]:
    out = {k: m[k] for k in _SLIM_MARKET_KEYS if k in m}
    if "question" in out and isinstance(out["question"], str):
        out["question"] = out["question"][:180]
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
    return {
        "id": ev.get("id"),
        "title": str(ev.get("title") or "")[:140],
        "endDate": ev.get("endDate"),
        "negRisk": bool(ev.get("negRisk")),
        "negRiskAugmented": bool(ev.get("negRiskAugmented")),
        "markets": slim_mkts,
    }


def _open_market_ids(tr: Mapping[str, Any]) -> Set[str]:
    return {str(p.get("market_id") or "") for p in (tr.get("open_positions") or {}).values() if p.get("market_id")}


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


# ---------------------------------------------------------------------------
# Stateful Wave B Barbell Shadow Arena Engine
# ---------------------------------------------------------------------------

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
    ) -> None:
        self.out_dir = Path(out_dir)
        self.nav_usd = float(nav_usd)
        self.paused_tracks: FrozenSet[str] = frozenset(str(x) for x in (paused_tracks or ()))
        self.state_path = self.out_dir / "barbell_shadow_state.json"
        self.events_path = self.out_dir / "barbell_shadow_events.jsonl"
        self.scoreboard_path = self.out_dir / "BARBELL_SHADOW_SCOREBOARD.md"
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
        # PCL-056 Wave-3 bounded caches
        self._smart_money_cache: Tuple[float, Dict[str, Dict[str, Any]]] = (0.0, {})
        self._kalshi_t5b_cache: Tuple[float, Dict[str, List[Dict[str, Any]]]] = (0.0, {"macro": [], "ext_sports": []})
        self._ornn_cache: Tuple[float, Dict[str, Dict[str, Any]]] = (0.0, {})
        self._fed_futures_cache: Tuple[float, Dict[str, float]] = (0.0, {})
        self._usgs_cache: Tuple[float, List[Tuple[float, float]]] = (0.0, [])
        self._ornn_ev_cache: Tuple[float, List[Dict[str, Any]]] = (0.0, [])
        self._macro_ev_cache: Tuple[float, List[Dict[str, Any]]] = (0.0, [])
        self._sports_tree_cache: Tuple[float, Dict[str, List[Dict[str, Any]]]] = (0.0, {"alt_trees": [], "ufc": [], "tennis": []})
        self._rolling_mid_hist_4h: Dict[str, Tuple[float, float]] = {}  # token_id -> (ts_base, mid_base)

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

    def _emit_live_graduated_signal(self, track_id: str, payload: Mapping[str, Any], now_ts: float) -> None:
        """Writes a read-only candidate signal into `data/barbell_shadow_arena/live_graduated_signals.jsonl`."""
        if self._is_track_paused(track_id) or track_id not in BARBELL_TRACK_TO_LIVE_SLEEVE:
            return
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
                for tail_line in existing[-60:]:
                    if f'"signal_id": "{sig_id}"' in tail_line or f'"signal_id":"{sig_id}"' in tail_line:
                        return
            existing.append(json.dumps(rec, sort_keys=True))
            trimmed = existing[-400:]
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
        if self._is_track_paused(track_id):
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
        if self._is_track_paused(track_id):
            return False
        tr = self.state["tracks"][track_id]
        if pos_key in tr["open_positions"]:
            return False
        if str(cand.get("market_id") or "") in _open_market_ids(tr):
            return False
        # PCL-044/049/050: Cap per-cluster concentration so 25 open slots diversify across independent clusters!
        _cid_op = str(cand.get("cluster_id") or "")
        _single_cluster_prefixes = (
            "LADDER:", "PARITY:", "CONVEX:", "FLB_NR:", "VACUUM:",
            "HFAV:", "LIVE_WP:", "ESPORTS_BO3:", "DRIFT:",
            "SMFLOW:", "SPCURVE:", "CTREE:", "SPILL:", "BEHAV:",
        )
        _pair_cluster_prefixes = ("WX_ENS:", "METAR:", "DER_SKEW:", "KALSHI:", "KMKR:", "ORNN:", "FEDCONV:", "REFL:")
        if _cid_op.startswith(_single_cluster_prefixes) and any(
            str(op.get("cluster_id") or "") == _cid_op for op in tr["open_positions"].values()
        ):
            return False
        if _cid_op.startswith(_pair_cluster_prefixes) and sum(
            1 for op in tr["open_positions"].values() if str(op.get("cluster_id") or "") == _cid_op
        ) >= 2:
            return False
        # PCL-051: For mutually exclusive count buckets (`COUNT:` / `ACCUM:`), allow AT MOST 1 open YES
        # position per event cluster (stacking 3 mutually exclusive YES brackets guarantees 2 losses!)
        # while still permitting up to 2 non-overlapping NO tail locks per cluster.
        if _cid_op.startswith(("COUNT:", "ACCUM:")):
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
        if any(c.get("market_id") == cand.get("market_id") for c in tr["closed_trades"][-200:]):
            return False

        dp5m = self._update_price_delta_5m(token_id, mid_now, now_ts)
        veto_flag, veto_rsn = evaluate_flow_toxicity_veto_flag(
            side=str(cand.get("side") or "YES"),
            obi=sf(cand.get("obi")),
            recent_price_delta_5m=dp5m,
        )
        pos = dict(cand)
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
        # Collect unique market IDs across open positions
        open_mids: Set[str] = set()
        for tid in TRACK_IDS:
            for pos in self.state["tracks"][tid]["open_positions"].values():
                mid = str(pos.get("market_id") or "")
                if mid:
                    open_mids.add(mid)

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

        # 1b. Polymarket-Native 0%-Fee `POST_ONLY_MAKER` FIFO + Cancel-on-Adverse-Move (`T4D`, `T4B`, `T3E`, `T5*`)
        for mk_tid, mk_pfx in (
            ("T4D_FAVORITE_LONGSHOT_BIAS_NO", "4D_MK"),
            ("T4B_STRIKE_LADDER_CONVEXITY_RV", "4B_MK"),
            ("T3E_LIVE_METAR_WEATHER_LOCK", "3E_MK"),
            ("T5A_SMART_MONEY_COHORT_FLOW", "5A_MK"),
            ("T5B_KALSHI_MACRO_AND_MAKER_ORACLE", "5B_MK"),
            ("T5C_SPORTS_ALT_LINE_CURVE_RV", "5C_MK"),
            ("T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES", "5H_MK"),
            ("T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY", "5J_MK"),
        ):
            tr_m2 = self.state["tracks"].get(mk_tid)
            if not isinstance(tr_m2, dict):
                continue
            for qk in list(tr_m2["resting_quotes"].keys()):
                q = tr_m2["resting_quotes"][qk]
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
                                "uma_status": str(m.get("umaResolutionStatus") or ""),
                                "execution_mode": "TAKER",
                                "limit_px": sf(c_iv_live.get("entry_px")),
                                "p_side_model": sf(c_iv_live.get("p_model")),
                                "edge_bps": sf(c_iv_live.get("edge_bps")),
                                "tte_days": round(tte_d, 2),
                                "end_ts": round(_iv_end_ts, 3),
                                "fee_rate": 0.072 if m.get("feesEnabled") else 0.0,
                                "fee_exponent": 1.0,
                                "suggested_notional_usd": sf(c_iv_live.get("notional_usd"), 10.0),
                            },
                            now_ts,
                        )

        # HRRR 3km weather narrow-bracket BUY NO (daily MAX only: `lowest temperature` markets excluded)
        ql = q.lower()
        if ("temperature" in ql or "°f" in ql or "°c" in ql) and "lowest" not in ql and "low temperature" not in ql:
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
        if not global_weather_ens:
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
        if not altcoin_vol_snap:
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
        execution_mode: str = "TAKER",
        game_start_ts: float = 0.0,
    ) -> None:
        rate, exp, _, _ = resolve_canonical_fee_params(
            fees_enabled=m.get("feesEnabled"), fee_type=m.get("feeType"), category=category
        )
        end_ts = parse_iso_ts(m.get("endDate"))
        tte_d = max(0.0, (end_ts - now_ts) / 86400.0) if end_ts > 0.0 else sf(cand.get("tte_days"), 0.0)
        mid = str(m.get("id") or cand.get("market_id") or "")
        side = str(cand.get("side") or "YES").upper()
        payload: Dict[str, Any] = {
            "signal_id": f"{sig_prefix}_{mid}_{side}_{int(now_ts // 120)}",
            "market_id": mid,
            "condition_id": str(m.get("conditionId") or ""),
            "event_id": eid,
            "cluster_id": str(cand.get("cluster_id") or eid),
            "factor_key": str(cand.get("factor_key") or eid),
            "question": str(m.get("question") or cand.get("question") or "")[:140],
            "side": side,
            "token_id": tok,
            "neg_risk": bool(m.get("negRisk", False)),
            "uma_status": str(m.get("umaResolutionStatus") or ""),
            "execution_mode": execution_mode,
            "limit_px": sf(cand.get("limit_px"), sf(cand.get("entry_px"))),
            "p_side_model": sf(cand.get("p_model")),
            "edge_bps": sf(cand.get("edge_bps")),
            "tte_days": round(tte_d, 2),
            "end_ts": round(end_ts, 3),
            "fee_rate": rate,
            "fee_exponent": exp,
            "suggested_notional_usd": sf(cand.get("notional_usd"), 10.0),
        }
        if game_start_ts > 0.0:
            payload["game_start_ts"] = round(game_start_ts, 3)
        self._emit_live_graduated_signal(track_id, payload, now_ts)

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
        if not yt or not nt or nt not in books:
            return
        nb = books[nt]
        vol = sf(m.get("volumeNum", m.get("volume")))
        d_ymd = extract_question_date_ymd(q, str(m.get("endDate") or ""), ref_ts=now_ts)
        if not d_ymd:
            return
        for st_code, (_, _, aliases) in GLOBAL_WEATHER_STATIONS.items():
            if st_code == "KMIA" or not any(al in ql for al in aliases):
                continue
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
                if str(c_m.get("execution_mode") or "").upper() == "POST_ONLY_MAKER":
                    self._post_maker_shadow_quote("T3E_LIVE_METAR_WEATHER_LOCK", f"3E_Q_{mid}", c_m, nt, now_ts)
                else:
                    self._open_shadow_position("T3E_LIVE_METAR_WEATHER_LOCK", f"3E_{mid}", c_m, nt, nb.midpoint, now_ts)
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
                self._emit_generic_barbell_live_signal(
                    "T3E_LIVE_METAR_WEATHER_LOCK",
                    sig_prefix="BB_T3E",
                    cand=c_m_live,
                    m=m,
                    eid=eid,
                    tok=nt,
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
            fkey = f"CONVEX:{asset}:{d_ymd}"
            headroom = max(0.0, self.nav_usd * 0.12 - self._factor_exposure_usd(fkey))
            c_4b = evaluate_t4b_strike_ladder_convexity_rv(
                asset=asset,
                date_tag=d_ymd,
                rungs=aligned,
                nav_usd=self.nav_usd,
                factor_headroom_usd=headroom,
            )
            if c_4b:
                self._bump_track_diag("T4B", "passed")
                rm = next((x for x in aligned if x["market_id"] == c_4b["market_id"]), None)
                if rm:
                    tok = rm["yes_token"] if c_4b["side"] == "YES" else rm["no_token"]
                    bk = rm["yes_book"] if c_4b["side"] == "YES" else rm["no_book"]
                    self._open_shadow_position(
                        "T4B_STRIKE_LADDER_CONVEXITY_RV", f"4B_{rm['market_id']}_{c_4b['side']}", c_4b, tok, bk.midpoint, now_ts
                    )
                    self._emit_generic_barbell_live_signal(
                        "T4B_STRIKE_LADDER_CONVEXITY_RV",
                        sig_prefix="BB_T4B",
                        cand=c_4b,
                        m=rm["m"],
                        eid=str(rm["m"].get("_event_id") or rm["market_id"]),
                        tok=tok,
                        category=str(rm.get("category") or "crypto"),
                        now_ts=now_ts,
                    )
            else:
                self._bump_track_diag("T4B", "smooth_or_spread")

    def _eval_t4c_midrange_deribit_market(
        self,
        m: Mapping[str, Any],
        *,
        eid: str,
        books: Mapping[str, L2BookSnapshot],
        deribit_snap: Mapping[str, Mapping[str, Any]],
        now_ts: float,
    ) -> None:
        """PCL-050: Belly (`0.18–0.85`) Deribit Smile-IV Pricing (`YES` & `NO`, expiry digitals/ranges only)."""
        if not deribit_snap:
            return
        mid = str(m.get("id") or "")
        q = str(m.get("question") or "")
        if not mid or mid in FROZEN_KMIA_MARKET_IDS:
            return
        pr = parse_crypto_range_question(q)
        ps = parse_crypto_strike_question(q) if pr is None else None
        if pr is not None:
            asset, strike, strike_hi = pr
            direction = "UP"
            iv_strike = math.sqrt(strike * strike_hi)
        elif ps is not None and ps[3]:  # expiry digital ONLY
            asset, strike, direction, _ = ps
            strike_hi = None
            iv_strike = strike
        else:
            return
        ds = deribit_snap.get(asset)
        if not isinstance(ds, Mapping):
            return
        yt, nt = extract_yes_no_tokens(m)
        if not yt or not nt or yt not in books or nt not in books:
            return
        end_ts = parse_iso_ts(m.get("endDate"))
        tte_d = (end_ts - now_ts) / 86400.0
        if not (0.5 <= tte_d <= 14.0):
            return
        iv = lookup_deribit_iv(ds, iv_strike, tte_d)
        if iv is None:
            return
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
            expiry_date_tag=extract_question_date_ymd(q, str(m.get("endDate") or ""), ref_ts=now_ts),
        )
        if c_4c:
            self._bump_track_diag("T4C", "passed")
            tok = yt if c_4c["side"] == "YES" else nt
            bk = books[tok]
            self._open_shadow_position(
                "T4C_MIDRANGE_DERIBIT_IV_SKEW", f"4C_{mid}_{c_4c['side']}", c_4c, tok, bk.midpoint, now_ts
            )
            self._emit_generic_barbell_live_signal(
                "T4C_MIDRANGE_DERIBIT_IV_SKEW",
                sig_prefix="BB_T4C",
                cand=c_4c,
                m=m,
                eid=eid,
                tok=tok,
                category="crypto",
                now_ts=now_ts,
            )
        else:
            self._bump_track_diag("T4C", "edge_or_band")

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
        """PCL-050: Pre-match Esports BO3 cubic `P = q^2(3 - 2q)` internal math RV."""
        eid = str(ev.get("id") or "")
        mkts = [m for m in (ev.get("markets") or []) if isinstance(m, Mapping)]
        if not eid or len(mkts) < 2:
            return
        ml_m = next((m for m in mkts if str(m.get("sportsMarketType") or "").lower() == "moneyline"), None)
        if ml_m is None:
            return
        gs_ts = parse_game_start_ts(ml_m.get("gameStartTime"))
        # CRITICAL pre-match guard: exclude in-play BO3 matches (1-0 state breaks P = q^2(3-2q)!)
        if gs_ts <= 0.0 or (gs_ts - now_ts) < 120.0:
            self._bump_track_diag("T4G", "inplay_or_no_gst")
            return
        ml_yt, ml_nt = extract_yes_no_tokens(ml_m)
        if not ml_yt or not ml_nt or ml_yt not in books:
            return
        ml_yb = books[ml_yt]
        ml_vol = sf(ml_m.get("volumeNum", ml_m.get("volume")))
        if not ml_yb.bids or not ml_yb.asks or ml_yb.spread > 0.04 or ml_vol < 5000.0:
            self._bump_track_diag("T4G", "ml_illiquid")
            return
        ml_outs = [str(x).strip().lower() for x in _parse_json_list_field(ml_m.get("outcomes"))]
        if len(ml_outs) != 2:
            return
        p_match_0 = ml_yb.midpoint
        fkey = f"ESPORTS_BO3:{eid}"
        headroom = max(0.0, self.nav_usd * 0.12 - self._factor_exposure_usd(fkey))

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
            if smt == "totals" and "2.5" in ql and outs[0] == "over" and outs[1] == "under":
                sub_type = "TOTAL_OVER_2_5"
            elif smt == "map_handicap" and "1.5" in ql:
                if outs[0] == ml_outs[1] and outs[1] == ml_outs[0]:
                    p_m_eff = 1.0 - p_match_0
                elif not (outs[0] == ml_outs[0] and outs[1] == ml_outs[1]):
                    continue
                parts = re.split(r"\bvs\.?\b", ql, maxsplit=1)
                if len(parts) == 2:
                    # PCL-051: Verify which half of "TeamA (-1.5) vs TeamB (+1.5)" belongs to outs[0]
                    # so reversed outcomes arrays can NEVER invert -1.5 vs +1.5 polarity!
                    p0_txt, p1_txt = parts[0], parts[1]
                    o0_in_p0 = bool(outs[0] and outs[0] in p0_txt)
                    o0_in_p1 = bool(outs[0] and outs[0] in p1_txt)
                    o1_in_p0 = bool(outs[1] and outs[1] in p0_txt)
                    o1_in_p1 = bool(outs[1] and outs[1] in p1_txt)
                    normal_ord = (o0_in_p0 or o1_in_p1) and not (o0_in_p1 or o1_in_p0)
                    rev_ord = (o0_in_p1 or o1_in_p0) and not (o0_in_p0 or o1_in_p1)
                    if normal_ord:
                        o0_half, o1_half = p0_txt, p1_txt
                    elif rev_ord:
                        o0_half, o1_half = p1_txt, p0_txt
                    else:
                        continue
                    if "-1.5" in o0_half and "+1.5" in o1_half:
                        sub_type = "HANDICAP_TEAM0_MINUS_1_5"
                    elif "+1.5" in o0_half and "-1.5" in o1_half:
                        sub_type = "HANDICAP_TEAM1_MINUS_1_5"
            elif smt == "child_moneyline" and ("game 1" in ql or "map 1" in ql):
                if outs[0] == ml_outs[1] and outs[1] == ml_outs[0]:
                    p_m_eff = 1.0 - p_match_0
                elif not (outs[0] == ml_outs[0] and outs[1] == ml_outs[1]):
                    continue
                sub_type = "MAP1_WINNER"
            if not sub_type:
                continue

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
            )
            if c_4g:
                self._bump_track_diag("T4G", "passed")
                tok = yt if c_4g["side"] == "YES" else nt
                bk = books[tok]
                self._open_shadow_position(
                    "T4G_ESPORTS_BO3_MATH_RV", f"4G_{mid}_{c_4g['side']}", c_4g, tok, bk.midpoint, now_ts
                )
                self._emit_generic_barbell_live_signal(
                    "T4G_ESPORTS_BO3_MATH_RV",
                    sig_prefix="BB_T4G",
                    cand=c_4g,
                    m=m,
                    eid=eid,
                    tok=tok,
                    category="sports",
                    now_ts=now_ts,
                    game_start_ts=gs_ts,
                )
            else:
                self._bump_track_diag("T4G", "edge_or_band")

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
                continue
            mid = str(m.get("id") or "")
            yt, nt = extract_yes_no_tokens(m)
            if not mid or not yt or not nt or yt not in books or nt not in books:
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
    ) -> None:
        if self._is_track_paused("T5B_KALSHI_MACRO_AND_MAKER_ORACLE"):
            return
        _mon_codes = (
            ("january", "JAN"), ("february", "FEB"), ("march", "MAR"), ("april", "APR"),
            ("may", "MAY"), ("june", "JUN"), ("july", "JUL"), ("august", "AUG"),
            ("september", "SEP"), ("october", "OCT"), ("november", "NOV"), ("december", "DEC"),
        )
        # 1. Kalshi Macro (`KXFEDDECISION`) -> Polymarket `1%`-fee Economics books
        if kalshi_macro and macro_events:
            fed_by_ym: Dict[Tuple[str, str], Mapping[str, Any]] = {}
            for km in kalshi_macro:
                if km.get("kind") == "FED" and km.get("fed_bucket"):
                    ev_part = str(km.get("event_ticker") or "").split("-")[-1].upper()
                    if ev_part:
                        fed_by_ym[(ev_part, str(km["fed_bucket"]))] = km
            for ev in macro_events:
                eid = str(ev.get("id") or "")
                title_l = str(ev.get("title") or "").lower()
                if "fed decision" not in title_l:
                    continue
                mon_code = next((mc for mn, mc in _mon_codes if re.search(rf"\b{mn}\b", title_l)), "")
                if not mon_code:
                    continue
                yr2 = str(ev.get("endDate") or "")[2:4] or "26"
                ev_code = f"{yr2}{mon_code}"
                for m in (ev.get("markets") or []):
                    mid = str(m.get("id") or "")
                    yt, nt = extract_yes_no_tokens(m)
                    if not mid or not yt or not nt or yt not in books or nt not in books:
                        continue
                    bkt = parse_fed_decision_bucket(str(m.get("groupItemTitle") or "")) or parse_fed_decision_bucket(str(m.get("question") or ""))
                    km = fed_by_ym.get((ev_code, bkt)) if bkt else None
                    if km is None:
                        continue
                    fkey = f"KMKR:KXFEDDECISION:{ev_code}"
                    hr = max(0.0, self.nav_usd * 0.12 - self._factor_exposure_usd(fkey))
                    c_5b = evaluate_t5b_kalshi_macro_and_maker_oracle(
                        domain="MACRO", series_tag="KXFEDDECISION", date_tag=ev_code,
                        kalshi_ticker=str(km.get("ticker") or ""), kalshi_yes_bid=sf(km.get("yes_bid")),
                        kalshi_yes_ask=sf(km.get("yes_ask")), market_id=mid, event_id=eid,
                        question=str(m.get("question") or ""), yes_book=books[yt], no_book=books[nt],
                        volume_usd=sf(m.get("volumeNum", m.get("volume"))), category="economics",
                        fees_enabled=m.get("feesEnabled"), fee_type=m.get("feeType"),
                        nav_usd=self.nav_usd, factor_headroom_usd=hr,
                    )
                    if c_5b:
                        self._bump_track_diag("T5B", "passed_macro")
                        tok = yt if c_5b["side"] == "YES" else nt
                        self._open_shadow_position("T5B_KALSHI_MACRO_AND_MAKER_ORACLE", f"5B_{mid}_{c_5b['side']}", c_5b, tok, books[tok].midpoint, now_ts)
                        self._emit_generic_barbell_live_signal(
                            "T5B_KALSHI_MACRO_AND_MAKER_ORACLE", sig_prefix="BB_T5B", cand=c_5b, m=m,
                            eid=eid, tok=tok, category="economics", now_ts=now_ts,
                        )
                    else:
                        self._bump_track_diag("T5B", "macro_edge")

        # 2. Kalshi Pro Sports `0%`-Fee `POST_ONLY_MAKER` Oracle (NBA/NHL/NFL/NCAAB)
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
                    if str(g.get("league") or "").upper() != lg or g.get("game_state") != "PREGAME":
                        continue
                    gs_ts = sf(g.get("start_ts"), 0.0)
                    if gs_ts <= 0.0 or (gs_ts - now_ts) < 180.0:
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
                            yt, nt = extract_yes_no_tokens(m)
                            if not mid or not yt or not nt or yt not in books or nt not in books:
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
                            fkey = f"KMKR:{kr.get('series')}:{g['event_id']}"
                            hr = max(0.0, self.nav_usd * 0.12 - self._factor_exposure_usd(fkey))
                            c_5b = evaluate_t5b_kalshi_macro_and_maker_oracle(
                                domain="SPORTS_MAKER", series_tag=str(kr.get("series") or lg), date_tag=str(g["event_id"]),
                                kalshi_ticker=tk0, kalshi_yes_bid=kb0, kalshi_yes_ask=ka0,
                                market_id=mid, event_id=eid_ev, question=str(m.get("question") or ""),
                                yes_book=books[yt], no_book=books[nt],
                                volume_usd=sf(m.get("volumeNum", m.get("volume"))), category="sports",
                                fees_enabled=m.get("feesEnabled"), fee_type=m.get("feeType"),
                                nav_usd=self.nav_usd, factor_headroom_usd=hr, game_start_ts=gs_ts,
                            )
                            if c_5b:
                                self._bump_track_diag("T5B", "passed_sports_maker")
                                tok = yt if c_5b["side"] == "YES" else nt
                                self._post_maker_shadow_quote("T5B_KALSHI_MACRO_AND_MAKER_ORACLE", f"5B_MK_{mid}_{c_5b['side']}", c_5b, tok, now_ts, max_resting=15)
                                self._emit_generic_barbell_live_signal(
                                    "T5B_KALSHI_MACRO_AND_MAKER_ORACLE", sig_prefix="BB_T5B", cand=c_5b, m=m,
                                    eid=eid_ev, tok=tok, category="sports", now_ts=now_ts,
                                    execution_mode="POST_ONLY_MAKER", game_start_ts=gs_ts,
                                )
                            else:
                                self._bump_track_diag("T5B", "sports_maker_edge")
                        break
                    break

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
        for ev in all_events:
            eid = str(ev.get("id") or "")
            title = str(ev.get("title") or "")
            if "earthquake" not in title.lower():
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
                    continue
                min_mag, lo_i, hi_i = pq
                yt, nt = extract_yes_no_tokens(m)
                if not yt or not nt or yt not in books or nt not in books:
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
        exp_index: Dict[Tuple[str, str], List[Tuple[float, float]]] = {}
        barriers: List[Tuple[Mapping[str, Any], str, float, str, str, float]] = []
        seen_ids: Set[str] = set()
        for m in crypto_markets:
            mid = str(m.get("id") or "")
            if not mid or mid in seen_ids:
                continue
            seen_ids.add(mid)
            q = str(m.get("question") or "")
            ps = parse_crypto_strike_question(q)
            if ps is None:
                continue
            asset, strike, direction, is_exp = ps
            if asset not in deribit_snap:
                continue
            yt, nt = extract_yes_no_tokens(m)
            if not yt or not nt or yt not in books or nt not in books:
                continue
            end_ts = parse_iso_ts(m.get("endDate"))
            tte_d = (end_ts - now_ts) / 86400.0
            if not (0.20 <= tte_d <= 14.0):
                continue
            d_ymd = str(m.get("endDate") or "")[:10]
            if is_exp and direction == "UP" and books[yt].bids and books[yt].asks and books[yt].spread <= 0.05:
                exp_index.setdefault((asset, d_ymd), []).append((strike, books[yt].midpoint))
            elif not is_exp:
                barriers.append((m, asset, strike, direction, d_ymd, tte_d))

        cur_dt = datetime.fromtimestamp(now_ts, tz=timezone.utc)
        is_wknd = (cur_dt.weekday() == 5) or (cur_dt.weekday() == 6 and cur_dt.hour < 21) or (cur_dt.weekday() == 4 and cur_dt.hour >= 21)
        for m, asset, strike, direction, d_ymd, tte_d in barriers:
            exp_rows = exp_index.get((asset, d_ymd))
            if not exp_rows:
                continue
            exp_mid: Optional[float] = None
            for k_e, p_e in exp_rows:
                if abs(k_e - strike) / max(1.0, strike) <= 0.015:
                    exp_mid = p_e
                    break
            if exp_mid is None:
                exp_rows_s = sorted(exp_rows, key=lambda x: x[0])
                for i in range(len(exp_rows_s) - 1):
                    k1, p1 = exp_rows_s[i]
                    k2, p2 = exp_rows_s[i + 1]
                    if k1 < strike < k2 and 0.02 < p1 < 0.98 and 0.02 < p2 < 0.98:
                        w = math.log(strike / k1) / max(1e-9, math.log(k2 / k1))
                        exp_mid = norm_cdf((1.0 - w) * norm_ppf(p1) + w * norm_ppf(p2))
                        break
            if exp_mid is None:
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
            )
            if c_5g:
                self._bump_track_diag("T5G", "passed")
                tok = yt if c_5g["side"] == "YES" else nt
                self._open_shadow_position("T5G_BARRIER_VS_EXPIRY_REFLECTION_RV", f"5G_{mid}_{c_5g['side']}", c_5g, tok, books[tok].midpoint, now_ts)
                self._emit_generic_barbell_live_signal(
                    "T5G_BARRIER_VS_EXPIRY_REFLECTION_RV", sig_prefix="BB_T5G", cand=c_5g, m=m,
                    eid=eid, tok=tok, category="crypto", now_ts=now_ts,
                )
            else:
                self._bump_track_diag("T5G", "refl_edge")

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
            eid = str(ev.get("id") or "")
            mkts = ev.get("markets") or []
            ml_m = next((m for m in mkts if str(m.get("sportsMarketType") or "").lower() == "moneyline"), None)
            m1_m = next((m for m in mkts if str(m.get("sportsMarketType") or "").lower() == "child_moneyline" and any(k in str(m.get("question") or "").lower() for k in ("map 1", "game 1"))), None)
            if ml_m is None or m1_m is None:
                continue
            ml_yt, _ = extract_yes_no_tokens(ml_m)
            m1_yt, _ = extract_yes_no_tokens(m1_m)
            if not ml_yt or not m1_yt or ml_yt not in books or m1_yt not in books:
                continue
            if not books[ml_yt].bids or not books[ml_yt].asks or not books[m1_yt].bids or not books[m1_yt].asks:
                continue
            m1_mid = books[m1_yt].midpoint
            if not (m1_mid >= 0.96 or m1_mid <= 0.04):
                continue
            p_ml_0 = books[ml_yt].midpoint
            p_match_w = p_ml_0 if m1_mid >= 0.96 else (1.0 - p_ml_0)
            if not (0.25 <= p_match_w <= 0.97):
                continue
            q_w = max(0.05, min(0.95, 1.0 - math.sqrt(max(0.0, 1.0 - p_match_w))))
            p_map2_team0 = q_w if m1_mid >= 0.96 else (1.0 - q_w)
            p_over25 = 1.0 - q_w
            for sm in mkts:
                smt = str(sm.get("sportsMarketType") or "").lower()
                ql = str(sm.get("question") or "").lower()
                if smt == "child_moneyline" and any(k in ql for k in ("map 2", "game 2")):
                    p_fair = p_map2_team0
                elif smt == "totals" and "2.5" in ql:
                    p_fair = p_over25
                else:
                    continue
                syt, snt = extract_yes_no_tokens(sm)
                smid = str(sm.get("id") or "")
                if not smid or not syt or not snt or syt not in books or snt not in books:
                    continue
                fkey = f"CTREE:ESPORTS_POST_MAP1:{eid}"
                hr = max(0.0, self.nav_usd * 0.10 - self._factor_exposure_usd(fkey))
                c_5h = evaluate_t5h_esports_postmap1_and_combat_trees(
                    sport_kind="ESPORTS_POST_MAP1", event_id=eid, market_id=smid,
                    question=str(sm.get("question") or ""), p_yes_model=p_fair,
                    yes_book=books[syt], no_book=books[snt], volume_usd=sf(sm.get("volumeNum", sm.get("volume"))),
                    nav_usd=self.nav_usd, factor_headroom_usd=hr,
                    diag_meta={"m1_mid": round(m1_mid, 3), "q_w": round(q_w, 4)},
                )
                if c_5h:
                    self._bump_track_diag("T5H", "passed_esports_m1")
                    tok = syt if c_5h["side"] == "YES" else snt
                    self._post_maker_shadow_quote("T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES", f"5H_MK_{smid}_{c_5h['side']}", c_5h, tok, now_ts, max_resting=12)
                    self._emit_generic_barbell_live_signal(
                        "T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES", sig_prefix="BB_T5H", cand=c_5h, m=sm,
                        eid=eid, tok=tok, category="sports", now_ts=now_ts, execution_mode="POST_ONLY_MAKER",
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
                    pairs_to_check.append((dec_m, books[d_yt].midpoint, "DIST_EQ_DEC"))
                    pairs_to_check.append((dist_m, books[dc_yt].midpoint, "DEC_EQ_DIST"))
            if dist_m and ko_m and sub_m:
                k_yt, _ = extract_yes_no_tokens(ko_m)
                s_yt, _ = extract_yes_no_tokens(sub_m)
                if k_yt and s_yt and k_yt in books and s_yt in books and books[k_yt].bids and books[k_yt].asks and books[s_yt].bids and books[s_yt].asks:
                    p_dist_imp = max(0.03, min(0.97, 1.0 - books[k_yt].midpoint - books[s_yt].midpoint))
                    pairs_to_check.append((dist_m, p_dist_imp, "DIST_EQ_1_MINUS_KO_SUB"))
            for tm, p_fair, rule_lbl in pairs_to_check:
                gs_u = parse_game_start_ts(tm.get("gameStartTime"))
                if gs_u > 0.0 and (gs_u - now_ts) < 180.0:
                    continue
                tyt, tnt = extract_yes_no_tokens(tm)
                tmid = str(tm.get("id") or "")
                if not tmid or not tyt or not tnt or tyt not in books or tnt not in books:
                    continue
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
                    self._emit_generic_barbell_live_signal(
                        "T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES", sig_prefix="BB_T5H", cand=c_5h, m=tm,
                        eid=eid, tok=tok, category="sports", now_ts=now_ts, execution_mode="POST_ONLY_MAKER", game_start_ts=gs_u,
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
                    self._emit_generic_barbell_live_signal(
                        "T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES", sig_prefix="BB_T5H", cand=c_5h, m=sm,
                        eid=eid, tok=tok, category="sports", now_ts=now_ts, execution_mode="POST_ONLY_MAKER", game_start_ts=gs_t,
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

    def _eval_t5j_behavioral_maker(
        self,
        ev: Mapping[str, Any],
        *,
        books: Mapping[str, L2BookSnapshot],
        now_ts: float,
    ) -> None:
        if self._is_track_paused("T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY"):
            return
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
            c_5j = evaluate_t5j_zero_fee_upspike_fade_and_polarity(
                event_id=eid, market_id=mid, question=str(m.get("question") or ""),
                yes_book=yb, no_book=nb, volume_usd=sf(m.get("volumeNum", m.get("volume"))),
                tte_days=tte_d, fees_enabled=m.get("feesEnabled"), fee_type=m.get("feeType"),
                uma_status=str(m.get("umaResolutionStatus") or ""),
                neg_risk_augmented=is_aug, event_market_count=n_mkts, event_yes_mid_sum=yes_sum,
                spike_delta_4h=spike_4h, dp5m_yes=dp5m_y, nav_usd=self.nav_usd,
            )
            if c_5j:
                fkey = str(c_5j.get("factor_key") or f"BEHAV:{eid}")
                if self._factor_exposure_usd(fkey) >= self.nav_usd * 0.08:
                    continue
                self._bump_track_diag("T5J", f"passed_{c_5j['sub_engine'][:7]}")
                tok = yt if c_5j["side"] == "YES" else nt
                self._post_maker_shadow_quote("T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY", f"5J_MK_{mid}_{c_5j['side']}", c_5j, tok, now_ts, max_resting=15)
                self._emit_generic_barbell_live_signal(
                    "T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY", sig_prefix="BB_T5J", cand=c_5j, m=m,
                    eid=eid, tok=tok, category="other", now_ts=now_ts, execution_mode="POST_ONLY_MAKER",
                )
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
    ) -> Dict[str, Any]:
        """Pure cycle processor (separated from network I/O so unit tests run 100% deterministically)."""
        meta_by_mid: Dict[str, Mapping[str, Any]] = {}
        for m in (
            list(newest_markets)
            + list(disputed_markets)
            + list(crypto_markets)
            + list(weather_markets)
            + list(global_weather_markets)
            + list(equity_markets)
            + list(altcoin_markets)
            + list(crypto_ladder_markets)
            + list(equity_ladder_markets)
            + list(metar_weather_markets)
            + list(closing_markets)
        ):
            if isinstance(m, Mapping) and m.get("id"):
                meta_by_mid[str(m["id"])] = m
        _st_alt = list((sports_tree_snap or {}).get("alt_trees") or ())
        _st_ufc = list((sports_tree_snap or {}).get("ufc") or ())
        _st_ten = list((sports_tree_snap or {}).get("tennis") or ())
        for ev in (
            list(top_events) + list(sports_events) + list(ladder_events)
            + list(esports_events) + list(flb_events) + list(ornn_events)
            + list(macro_events) + _st_alt + _st_ufc + _st_ten
        ):
            _ev_id_m = str(ev.get("id") or "")
            for m in (ev.get("markets") or []):
                if isinstance(m, Mapping) and m.get("id"):
                    if "_event_id" not in m and _ev_id_m:
                        mc = dict(m)
                        mc["_event_id"] = _ev_id_m
                        meta_by_mid[str(m["id"])] = mc
                    else:
                        meta_by_mid[str(m["id"])] = m

        self._cycle_track_diag: Dict[str, Dict[str, int]] = {
            "T2B": {}, "T2C": {}, "T2E": {}, "T2G": {},
            "T3C": {}, "T3E": {}, "T4A": {}, "T4B": {}, "T4C": {},
            "T4D": {}, "T4E": {}, "T4F": {}, "T4G": {}, "T4H": {}, "T4I": {},
            "T5A": {}, "T5B": {}, "T5C": {}, "T5D": {}, "T5E": {},
            "T5F": {}, "T5G": {}, "T5H": {}, "T5I": {}, "T5J": {},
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
                    # Match FULL-GAME moneyline only: Gamma `sportsMarketType` when present (blocks
                    # `2H Moneyline` / `child_moneyline` / exact-margin markets), word filter otherwise.
                    smt = str(m.get("sportsMarketType") or "")
                    if smt and smt != "moneyline":
                        continue
                    if any(w in ql for w in ("points", "rebounds", "assists", "yards", "touchdown", "o/u", "over/under", "spread")):
                        continue
                    if re.search(r"\b(1h|2h|1st half|2nd half|first half|second half|1st quarter|1st period|exact margin)\b", ql):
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
                            not bool(g.get("three_way"))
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
                    elif g.get("p_home") is not None and g.get("game_state") == "PREGAME":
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
                        # PCL-051: Tightened >12c divergence guard (prevents stale ESPN pre-game lines
                        # from trading into late star-player injury/scratch repricings on Polymarket!)
                        if abs(p_sharp - yb.midpoint) > 0.12:
                            continue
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
                            _ok_tk, _ = self._t2b_taker_allowed(g, c_2b, _tok_2b, _bk_2b, _t2b_eval_ts)
                            if not _ok_tk:
                                self._bump_track_diag("T2B", "adverse_taker_veto")
                                c_2b = None
                        if c_2b_live is not None:
                            _tok_2b_l = yt if c_2b_live["side"] == "YES" else nt
                            _bk_2b_l = yb if c_2b_live["side"] == "YES" else nb
                            _ok_tk_l, _ = self._t2b_taker_allowed(g, c_2b_live, _tok_2b_l, _bk_2b_l, _t2b_eval_ts)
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
                                "signal_id": f"BB_T2B_{mid}_{c_2b_live['side']}_{int(_t2b_eval_ts // 120)}",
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

                        # PCL-050: T4E 2-Way Heavy-Favorite (`p_sharp >= 0.76`) 0%-Fee Pre-Game Passive Maker
                        if (not self._is_track_paused("T4E_SPORTS_HEAVY_FAV_MAKER")) and g.get("game_state") == "PREGAME" and not bool(g.get("three_way")):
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

            # 5a. S2 Pre-Split NegRisk YES on calm closed slates
            if ev.get("negRisk") is True and not bool(ev.get("negRiskAugmented")) and 3 <= len(mkts) <= 8:
                ob_list: List[Tuple[str, L2BookSnapshot]] = []
                tok_map: Dict[str, str] = {}
                for m in mkts:
                    mid = str(m.get("id") or "")
                    yt, _ = extract_yes_no_tokens(m)
                    if mid and yt and yt in books:
                        ob_list.append((mid, books[yt]))
                        tok_map[mid] = yt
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

            # 5b. T2C 0%-Fee Deadline Ladder RV
            self._eval_t2c_ladder_event(eid=eid, mkts=mkts, books=books, now_ts=now_ts)
            ladder_done.add(eid)

            # 5c. T2D Multi-Handle XTracker Hawkes Count Pacing (Elon Musk X tweets + Donald Trump Truth Social posts!)
            _tl_2d = etitle.lower()
            _is_elon_2d = ("elon musk" in _tl_2d and "tweet" in _tl_2d)
            _is_trump_2d = ("trump" in _tl_2d and ("truth social" in _tl_2d or "post" in _tl_2d))
            if _is_elon_2d or _is_trump_2d:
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

        # T4A Range-vs-Above Parity & T4B Log-Strike Probit Convexity RV
        all_ladder_pool = (
            list(crypto_ladder_markets)
            + list(crypto_markets)
            + list(altcoin_markets)
            + list(equity_ladder_markets)
            + list(equity_markets)
            + top_ev_mkts
        )
        self._eval_t4a_and_t4b_ladders(all_ladder_pool, books=books, now_ts=now_ts)

        # T4C Midrange (`0.18–0.85`) Deribit Smile-IV Pricing (YES & NO)
        if deribit_snap:
            t4c_done: Set[str] = set()
            for m in list(crypto_ladder_markets) + list(crypto_markets) + top_ev_mkts:
                mid_4c = str(m.get("id") or "")
                if not mid_4c or mid_4c in t4c_done:
                    continue
                t4c_done.add(mid_4c)
                self._eval_t4c_midrange_deribit_market(
                    m, eid=str(m.get("_event_id") or mid_4c), books=books, deribit_snap=deribit_snap, now_ts=now_ts
                )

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
        if _k_t5b_macro or _k_t5b_sports:
            self._eval_t5b_kalshi_macro_and_maker(
                kalshi_macro=_k_t5b_macro,
                kalshi_sports=_k_t5b_sports,
                macro_events=list(macro_events) + list(top_events),
                sports_events=sport_evs,
                espn_games=espn_games,
                books=books,
                now_ts=now_ts,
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
                all_events=list(top_events),
                books=books,
                now_ts=now_ts,
            )

        if deribit_snap:
            self._eval_t5g_barrier_reflection(
                crypto_markets=list(crypto_ladder_markets) + list(crypto_markets) + top_ev_mkts,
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

        if self._cycle_track_diag:
            fh_d = self.state.setdefault("feed_health", {})
            if isinstance(fh_d, dict):
                fh_d["track_reject_diag"] = {k: v for k, v in self._cycle_track_diag.items() if v}

        self.state["cycle_count"] = int(self.state.get("cycle_count", 0)) + 1
        self.state["updated_ts"] = now_ts
        self.state["updated_utc"] = _utc_iso(now_ts)
        self.state["rss_mib"] = measure_rss_mib()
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

    def run_live_cycle(self) -> Dict[str, Any]:
        now_ts = time.time()
        # Refresh cached public feeds gently
        if now_ts - self._deribit_cache[0] >= 60.0:
            _der_new = fetch_deribit_iv_snapshot()
            if _der_new:
                self._deribit_cache = (now_ts, _der_new)
            elif self._deribit_cache[1]:
                self._deribit_cache = (now_ts - 30.0, self._deribit_cache[1])
        if now_ts - self._sports_cache[0] >= 120.0:
            try:
                _sp_ts0 = time.time()
                self._sports_cache = (_sp_ts0, fetch_gamma_sports_moneyline_events(_sp_ts0))
            except Exception:
                pass
        if now_ts - self._xtracker_cache[0] >= 300.0:
            self._xtracker_cache = (now_ts, fetch_xtracker_elon_trackings(now_ts))
        if (not self._is_track_paused("T3A_HRRR_WEATHER_NO")) and (now_ts - self._hrrr_cache[0] >= 1800.0):
            _hrrr_new = fetch_hrrr_station_max_c()
            if _hrrr_new:
                self._hrrr_cache = (now_ts, _hrrr_new)
            else:
                self._hrrr_cache = (now_ts - 1500.0, self._hrrr_cache[1])
        if (not self._is_track_paused("T3A_GLOBAL_ENSEMBLE_WEATHER_NO")) and (now_ts - self._global_wx_ens_cache[0] >= 3600.0):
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
            try:
                _met_new = fetch_metar_station_obs(self._station_tz_offsets, now_ts)
                if _met_new:
                    self._metar_cache = (now_ts, _met_new)
                else:
                    self._metar_cache = (now_ts - 90.0, self._metar_cache[1])
            except Exception:
                self._metar_cache = (now_ts - 90.0, self._metar_cache[1])
        if now_ts - self._kalshi_cache[0] >= 180.0:
            try:
                _kal_new = fetch_kalshi_oracle_snapshot(now_ts)
                if _kal_new.get("weather") or _kal_new.get("price") or _kal_new.get("sports"):
                    self._kalshi_cache = (now_ts, _kal_new)
                else:
                    self._kalshi_cache = (now_ts - 90.0, self._kalshi_cache[1])
            except Exception:
                self._kalshi_cache = (now_ts - 90.0, self._kalshi_cache[1])
        if now_ts - self._esports_cache[0] >= 120.0:
            try:
                _esp_new = fetch_gamma_esports_bo3_events(now_ts)
                if _esp_new:
                    self._esports_cache = (now_ts, _esp_new)
                elif not self._esports_cache[1]:
                    self._esports_cache = (now_ts, [])
                else:
                    self._esports_cache = (now_ts - 60.0, self._esports_cache[1])
            except Exception:
                self._esports_cache = (now_ts - 60.0, self._esports_cache[1])
        if now_ts - self._equity_vol_cache[0] >= 300.0:
            try:
                _eq_new = fetch_yahoo_equity_commodity_vol_snapshot()
                if _eq_new:
                    self._equity_vol_cache = (now_ts, _eq_new)
                else:
                    self._equity_vol_cache = (now_ts - 180.0, self._equity_vol_cache[1])
            except Exception:
                self._equity_vol_cache = (now_ts - 180.0, self._equity_vol_cache[1])
        if now_ts - self._altcoin_vol_cache[0] >= 180.0:
            try:
                _alt_new = fetch_binance_altcoin_vol_snapshot()
                if _alt_new:
                    self._altcoin_vol_cache = (now_ts, _alt_new)
                else:
                    self._altcoin_vol_cache = (now_ts - 90.0, self._altcoin_vol_cache[1])
            except Exception:
                self._altcoin_vol_cache = (now_ts - 90.0, self._altcoin_vol_cache[1])
        if now_ts - self._rewards_cache[0] >= 600.0:
            self._rewards_cache = (now_ts, fetch_sampling_reward_pools())
        if now_ts - self._disputed_cache[0] >= 1800.0:
            try:
                self._disputed_cache = (now_ts, fetch_gamma_disputed_markets())
            except Exception:
                pass
        if now_ts - self._ladder_cache[0] >= 600.0:
            try:
                self._ladder_cache = (now_ts, fetch_zero_fee_deadline_ladder_events(now_ts))
            except Exception:
                pass
        # PCL-056 Wave-3 cached read-only public feeds (`$0/mo`, swapless RAM-safe)
        if now_ts - self._smart_money_cache[0] >= 900.0:
            try:
                _sm_new = fetch_smart_money_cohort_signals(now_ts)
                if _sm_new or not self._smart_money_cache[1]:
                    self._smart_money_cache = (now_ts, _sm_new)
                else:
                    self._smart_money_cache = (now_ts - 600.0, self._smart_money_cache[1])
            except Exception:
                self._smart_money_cache = (now_ts - 600.0, self._smart_money_cache[1])
        if now_ts - self._kalshi_t5b_cache[0] >= 180.0:
            try:
                _kt5_new = fetch_kalshi_t5b_macro_and_ext_sports(now_ts)
                if _kt5_new.get("macro") or _kt5_new.get("ext_sports"):
                    self._kalshi_t5b_cache = (now_ts, _kt5_new)
                else:
                    self._kalshi_t5b_cache = (now_ts - 90.0, self._kalshi_t5b_cache[1])
            except Exception:
                self._kalshi_t5b_cache = (now_ts - 90.0, self._kalshi_t5b_cache[1])
        if now_ts - self._ornn_cache[0] >= 1800.0:
            try:
                _orn_new = fetch_ornn_index_snapshot()
                if _orn_new:
                    self._ornn_cache = (now_ts, _orn_new)
                else:
                    self._ornn_cache = (now_ts - 1200.0, self._ornn_cache[1])
            except Exception:
                self._ornn_cache = (now_ts - 1200.0, self._ornn_cache[1])
        if now_ts - self._fed_futures_cache[0] >= 900.0:
            try:
                _ff_new = fetch_yahoo_fed_funds_futures()
                if _ff_new:
                    self._fed_futures_cache = (now_ts, _ff_new)
                else:
                    self._fed_futures_cache = (now_ts - 600.0, self._fed_futures_cache[1])
            except Exception:
                self._fed_futures_cache = (now_ts - 600.0, self._fed_futures_cache[1])
        if now_ts - self._usgs_cache[0] >= 600.0:
            try:
                _uq_new = fetch_usgs_earthquakes_snapshot(now_ts)
                if _uq_new:
                    self._usgs_cache = (now_ts, _uq_new)
                else:
                    self._usgs_cache = (now_ts - 300.0, self._usgs_cache[1])
            except Exception:
                self._usgs_cache = (now_ts - 300.0, self._usgs_cache[1])
        if now_ts - self._ornn_ev_cache[0] >= 600.0:
            try:
                self._ornn_ev_cache = (now_ts, fetch_gamma_ornn_events(now_ts))
            except Exception:
                pass
        if now_ts - self._macro_ev_cache[0] >= 600.0:
            try:
                self._macro_ev_cache = (now_ts, fetch_gamma_macro_fed_events(now_ts))
            except Exception:
                pass
        if now_ts - self._sports_tree_cache[0] >= 180.0:
            try:
                self._sports_tree_cache = (now_ts, fetch_gamma_sports_alt_trees_and_combat(now_ts))
            except Exception:
                pass

        top_events: List[Dict[str, Any]] = []
        seen_ev_ids: Set[str] = set()
        newest_markets: List[Dict[str, Any]] = []
        disputed_markets: List[Dict[str, Any]] = []
        crypto_markets: List[Dict[str, Any]] = []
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
                    elif role == "crypto_p2":
                        _merge_slim_mkts(altcoin_markets, select_altcoin_iv_candidate_markets(raw_evs, now_ts), 60)
                        _merge_slim_mkts(crypto_ladder_markets, select_crypto_belly_and_ladder_markets(raw_evs, now_ts), 90)
                    elif role == "weather":
                        weather_markets = select_us_weather_candidate_markets(raw_evs)
                        global_weather_markets = select_global_weather_candidate_markets(raw_evs)
                        metar_weather_markets = select_metar_today_weather_markets(raw_evs, now_ts)
                    elif role in ("stocks", "commodities"):
                        _merge_slim_mkts(equity_markets, select_equity_commodity_candidate_markets(raw_evs, now_ts), 60)
                        _merge_slim_mkts(equity_ladder_markets, select_equity_ladder_markets(raw_evs, now_ts), 45)
                    del raw_evs
                del ev_res
                gc.collect(0)
            except Exception:
                continue
        try:
            t_min_s = datetime.fromtimestamp(now_ts + 3600.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            t_max_s = datetime.fromtimestamp(now_ts + 72.0 * 3600.0, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            cm_res = _http_json(
                f"https://gamma-api.polymarket.com/markets?active=true&closed=false&end_date_min={t_min_s}&end_date_max={t_max_s}&limit=50&order=volume24hr&ascending=false",
                timeout=10.0,
            )
            if isinstance(cm_res, list):
                extra_cm = select_closing_drift_markets([{"id": "closing_72h", "title": "", "markets": cm_res}], now_ts)
                _merge_slim_mkts(closing_markets, extra_cm, 40)
            del cm_res
        except Exception:
            pass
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

        for m in disputed_markets[:20] + newest_markets[:20]:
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
        if time.time() - self._espn_cache[0] >= 60.0:
            _espn_snap_new = fetch_espn_sports_snapshot()
            espn_fetched_ts = time.time()
            self._espn_cache = (espn_fetched_ts, _espn_snap_new)
        else:
            espn_fetched_ts = float(self._espn_cache[0])
        sports_events = list(self._sports_cache[1])
        matched_pairs = self._match_sports_events(self._espn_cache[1], list(top_events) + sports_events)
        sports_toks: List[str] = []
        for _g, ev in matched_pairs:
            for m in (ev.get("markets") or [])[:4]:
                smt = str(m.get("sportsMarketType") or "")
                if smt and smt != "moneyline":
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
        for m in altcoin_markets:
            yt, nt = extract_yes_no_tokens(m)
            if yt and nt:
                alt_toks.extend([yt, nt])
        esports_events = list(self._esports_cache[1])
        esports_toks: List[str] = []
        for eev in esports_events:
            for m in (eev.get("markets") or []):
                yt, nt = extract_yes_no_tokens(m)
                if yt and nt:
                    esports_toks.extend([yt, nt])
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
        # PCL-056 Wave-3 bounded token pools (`Ornn`, `Macro/Fed`, `Sports alt-lines`, `UFC/Tennis`)
        ornn_events = list(self._ornn_ev_cache[1])
        macro_events = list(self._macro_ev_cache[1])
        sports_tree_snap = self._sports_tree_cache[1]
        t5_toks: List[str] = []
        for ev_t5 in (
            ornn_events[:8]
            + macro_events[:10]
            + list(sports_tree_snap.get("alt_trees") or [])[:6]
            + list(sports_tree_snap.get("ufc") or [])[:4]
            + list(sports_tree_snap.get("tennis") or [])[:6]
        ):
            for m in (ev_t5.get("markets") or [])[:12]:
                yt, nt = extract_yes_no_tokens(m)
                if yt and nt:
                    t5_toks.extend([yt, nt])
        all_toks = list(dict.fromkeys(
            toks_needed[:360]
            + sports_toks[:160]
            + crypto_toks[:120]
            + weather_toks[:60]
            + ladder_toks[:100]
            + global_wx_toks[:120]
            + eq_toks[:100]
            + alt_toks[:100]
            + esports_toks[:110]
            + crypto_lad_toks[:150]
            + eq_lad_toks[:70]
            + metar_wx_toks[:110]
            + flb_toks[:120]
            + closing_toks[:70]
            + t5_toks[:320]
        ))[:1650]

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
            "us_weather_candidates": len(weather_markets),
            "global_weather_stations": len(self._global_wx_ens_cache[1]),
            "global_weather_candidates": len(global_weather_markets),
            "metar_stations": len(self._metar_cache[1]),
            "metar_weather_candidates": len(metar_weather_markets),
            "kalshi_wx_quotes": len(self._kalshi_cache[1].get("weather") or []),
            "kalshi_px_quotes": len(self._kalshi_cache[1].get("price") or []),
            "kalshi_sports_games": len(self._kalshi_cache[1].get("sports") or []),
            "kalshi_t5b_macro": len(self._kalshi_t5b_cache[1].get("macro") or []),
            "kalshi_t5b_ext_sports": len(self._kalshi_t5b_cache[1].get("ext_sports") or []),
            "smart_money_cohorts": len(self._smart_money_cache[1]),
            "ornn_gpu_indices": sorted(list(self._ornn_cache[1].keys())),
            "ornn_events": len(ornn_events),
            "fed_futures_tickers": sorted(list(self._fed_futures_cache[1].keys())),
            "macro_fed_events": len(macro_events),
            "usgs_quakes_14d": len(self._usgs_cache[1]),
            "sports_alt_trees": len(sports_tree_snap.get("alt_trees") or []),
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
        )
        if len(self._delay_cache) > 128:
            self._delay_cache = {k: v for k, v in self._delay_cache.items() if (eval_ts - v[0]) < 900.0}
        for tr in self.state["tracks"].values():
            if len(tr.get("closed_trades") or []) > 500:
                tr["closed_trades"] = tr["closed_trades"][-500:]
        del (
            books, top_events, crypto_markets, weather_markets, global_weather_markets,
            equity_markets, altcoin_markets, crypto_ladder_markets, equity_ladder_markets,
            metar_weather_markets, flb_events, closing_markets,
        )
        trim_memory()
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
            "- **Graduation Bar (No Auto-Live; Owner Review Required):** `N >= 50` independent clusters (`15` for pure-`R0` `S4A`, `100` fills for `S1`), `Realized PnL > 0`, `1.5x Stress PnL > 0`, `Bootstrap CI95_lo > 0`, and `BSS >= +0.05` (for `R2` sleeves).",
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
    parser.add_argument("--interval-sec", type=float, default=120.0)
    parser.add_argument("--max-cycles", type=int, default=0, help="0 = run forever; >0 = run N cycles and exit")
    parser.add_argument("--enable-all-tracks", action="store_true", help="Run all tracks including paused/losing tracks")
    args = parser.parse_args(argv)

    stop_requested = False

    def _on_sig(signum: int, _frame: Any) -> None:
        nonlocal stop_requested
        stop_requested = True

    signal.signal(signal.SIGTERM, _on_sig)
    signal.signal(signal.SIGINT, _on_sig)

    arena = BarbellShadowArena(
        out_dir=Path(args.out_dir),
        nav_usd=float(args.nav_usd),
        paused_tracks=() if args.enable_all_tracks else PAUSED_LIVE_SHADOW_TRACKS,
    )
    ran = 0
    while not stop_requested:
        t0 = time.monotonic()
        res = arena.run_live_cycle()
        ran += 1
        print(
            f"[{_utc_iso()}] [BARBELL-SHADOW] cycle={res['cycle']} settled={res['settled']} rss={res['rss_mib']:.1f}MiB",
            flush=True,
        )
        if args.max_cycles > 0 and ran >= args.max_cycles:
            break
        sleep_s = max(1.0, float(args.interval_sec) - (time.monotonic() - t0))
        end_t = time.monotonic() + sleep_s
        while not stop_requested and time.monotonic() < end_t:
            time.sleep(min(1.0, max(0.05, end_t - time.monotonic())))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
