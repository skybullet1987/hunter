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
    DEFAULT_VIRTUAL_NAV_USD,
    FROZEN_KMIA_MARKET_IDS,
    HRRR_US_STATIONS,
    L2BookSnapshot,
    TRACK_IDS,
    american_odds_to_implied_prob,
    devig_two_way_power,
    evaluate_flow_toxicity_veto_flag,
    evaluate_s1_inplay_delay_quote,
    evaluate_s2_negrisk_presplit_yes,
    evaluate_s3_anchored_ipo,
    evaluate_s4a_disputed_merge,
    evaluate_t2b_sports_sharp_anchor,
    evaluate_t2c_deribit_iv_crypto_no,
    evaluate_t2c_zero_fee_deadline_ladder_rv,
    evaluate_t2d_hawkes_count_bucket,
    evaluate_t3a_hrrr_weather_no,
    evaluate_t3b_p4_premature_uma_panic,
    grade_barbell_track,
    parse_clob_book_payload,
    parse_iso_ts,
    sf,
)

DEFAULT_OUT_DIR = REPO_ROOT / "data" / "barbell_shadow_arena"

ALLOWED_PUBLIC_HOSTS = frozenset({
    "gamma-api.polymarket.com",
    "clob.polymarket.com",
    "www.deribit.com",
    "site.api.espn.com",
    "api.open-meteo.com",
    "xtracker.polymarket.com",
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
    headers = {"User-Agent": "DominusBarbellShadow/1.0", "Accept": "application/json"}
    data_bytes: Optional[bytes] = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data_bytes = json.dumps(body).encode("utf-8")
    req = urllib.request.Request(url, data=data_bytes, headers=headers, method=method.upper())
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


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
    """Fetches public BTC & ETH option book summaries from Deribit (`$0/mo`)."""
    result: Dict[str, Dict[str, Any]] = {}
    month_map = {
        "JAN": 1, "FEB": 2, "MAR": 3, "APR": 4, "MAY": 5, "JUN": 6,
        "JUL": 7, "AUG": 8, "SEP": 9, "OCT": 10, "NOV": 11, "DEC": 12,
    }
    now_ts = time.time()
    for ccy in ("BTC", "ETH"):
        try:
            doc = _http_json(
                f"https://www.deribit.com/api/v2/public/get_book_summary_by_currency?currency={ccy}&kind=option",
                timeout=8.0,
            )
            rows = doc.get("result") if isinstance(doc, Mapping) else []
            spot = 0.0
            opts: List[Tuple[float, float, float]] = []  # (tte_days, strike, iv_dec)
            for r in rows or []:
                if not isinstance(r, Mapping):
                    continue
                upx = sf(r.get("underlying_price"))
                iv = sf(r.get("mark_iv")) / 100.0
                iname = str(r.get("instrument_name") or "")
                if upx > 0.0 and spot <= 0.0:
                    spot = upx
                m = re.match(rf"^{ccy}-(\d{{1,2}})([A-Z]{{3}})(\d{{2}})-(\d+)-(C|P)$", iname)
                if not m or iv <= 0.05 or iv > 3.5:
                    continue
                day, mon_s, yr2, k_s = int(m.group(1)), m.group(2), int(m.group(3)), float(m.group(4))
                mon = month_map.get(mon_s)
                if not mon:
                    continue
                exp_ts = datetime(2000 + yr2, mon, day, 8, 0, 0, tzinfo=timezone.utc).timestamp()
                tte_d = (exp_ts - now_ts) / 86400.0
                if 0.25 <= tte_d <= 35.0:
                    opts.append((tte_d, k_s, iv))
            if spot > 0.0 and opts:
                result[ccy] = {"spot": spot, "options": opts, "ts": now_ts}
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


def fetch_espn_sports_snapshot() -> List[Dict[str, Any]]:
    """Fetches NBA/NHL/NFL/MLB scoreboards + de-vigged moneyline probabilities (`$0/mo`)."""
    endpoints = (
        ("NBA", "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard"),
        ("NHL", "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/scoreboard"),
        ("NFL", "https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard"),
    )
    games: List[Dict[str, Any]] = []
    for league, url in endpoints:
        try:
            doc = _http_json(url, timeout=7.0)
            for ev in (doc.get("events") or []):
                comp = (ev.get("competitions") or [{}])[0]
                st_name = str(((comp.get("status") or {}).get("type") or {}).get("name") or "")
                if st_name == "STATUS_SCHEDULED":
                    gstate = "PREGAME"
                elif st_name in ("STATUS_HALFTIME", "STATUS_END_PERIOD"):
                    gstate = "PAUSE"
                elif st_name == "STATUS_IN_PROGRESS":
                    gstate = "LIVE"
                else:
                    continue
                comps = comp.get("competitors") or []
                if len(comps) < 2:
                    continue
                home = next((c for c in comps if c.get("homeAway") == "home"), comps[0])
                away = next((c for c in comps if c.get("homeAway") == "away"), comps[1])
                h_name = str((home.get("team") or {}).get("displayName") or "")
                h_short = str((home.get("team") or {}).get("shortDisplayName") or h_name)
                a_name = str((away.get("team") or {}).get("displayName") or "")
                a_short = str((away.get("team") or {}).get("shortDisplayName") or a_name)

                p_home: Optional[float] = None
                odds_list = comp.get("odds") or []
                if odds_list and isinstance(odds_list[0], Mapping):
                    o0 = odds_list[0]
                    ml_h = sf((o0.get("homeTeamOdds") or {}).get("moneyLine"), 0.0)
                    ml_a = sf((o0.get("awayTeamOdds") or {}).get("moneyLine"), 0.0)
                    if ml_h == 0.0 or ml_a == 0.0:
                        ml_obj = o0.get("moneyline") or {}
                        ml_h = sf(((ml_obj.get("home") or {}).get("close") or {}).get("odds"), ml_h)
                        ml_a = sf(((ml_obj.get("away") or {}).get("close") or {}).get("odds"), ml_a)
                    ph_raw = american_odds_to_implied_prob(ml_h)
                    pa_raw = american_odds_to_implied_prob(ml_a)
                    if ph_raw is not None and pa_raw is not None:
                        dv = devig_two_way_power(ph_raw, pa_raw)
                        if dv is not None:
                            p_home = dv[0]
                games.append({
                    "league": league,
                    "event_id": f"{league}_{ev.get('id')}",
                    "game_state": gstate,
                    "home_name": h_name,
                    "home_short": h_short,
                    "away_name": a_name,
                    "away_short": a_short,
                    "p_home": p_home,
                })
        except Exception:
            continue
    return games


def fetch_xtracker_elon_trackings(now_ts: float) -> List[Dict[str, Any]]:
    """Fetches active Elon Musk XTracker windows and cumulative tweet counts (`$0/mo`)."""
    out: List[Dict[str, Any]] = []
    try:
        doc = _http_json("https://xtracker.polymarket.com/api/users/elonmusk/trackings", timeout=8.0)
        rows = doc.get("data") if isinstance(doc, Mapping) else []
        for tr in (rows or [])[:16]:
            if not isinstance(tr, Mapping):
                continue
            tid = str(tr.get("id") or "")
            s_ts = parse_iso_ts(tr.get("startDate"))
            e_ts = parse_iso_ts(tr.get("endDate"))
            if not tid or s_ts <= 0.0 or e_ts <= now_ts or s_ts > now_ts:
                continue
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
                    "title": str(tr.get("title") or ""),
                    "start_ts": s_ts,
                    "end_ts": e_ts,
                    "count": cnt,
                    "elapsed_h": (now_ts - s_ts) / 3600.0,
                    "remaining_h": (e_ts - now_ts) / 3600.0,
                })
    except Exception:
        pass
    return out


def fetch_hrrr_station_max_c() -> Dict[str, Dict[str, float]]:
    """Fetches 3km `ncep_hrrr_conus` daily max Celsius across US weather stations (`$0/mo`)."""
    out: Dict[str, Dict[str, float]] = {}
    for icao, (lat, lon, _) in HRRR_US_STATIONS.items():
        try:
            url = (
                f"https://api.open-meteo.com/v1/forecast?latitude={lat:.4f}&longitude={lon:.4f}"
                f"&hourly=temperature_2m&models=ncep_hrrr_conus&forecast_days=2&timezone=UTC"
            )
            doc = _http_json(url, timeout=6.0)
            hourly = doc.get("hourly") if isinstance(doc, Mapping) else {}
            times = hourly.get("time") or []
            temps = hourly.get("temperature_2m") or []
            by_date: Dict[str, float] = {}
            for t_str, val in zip(times, temps):
                if val is None:
                    continue
                d_key = str(t_str)[:10]
                v_f = sf(val, -999.0)
                if v_f > -90.0:
                    if d_key not in by_date or v_f > by_date[d_key]:
                        by_date[d_key] = v_f
            if by_date:
                out[icao] = by_date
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
) -> Optional[Tuple[float, str]]:
    """
    Safely resolves the sharp probability corresponding to `clobTokenIds[0]` (`outcomes[0]`):
      - Two-team markets (e.g. `["Raiders", "Browns"]`): strictly requires 1-to-1 match of
        `outcomes[0]` and `outcomes[1]` against home vs away so polarity can NEVER invert.
      - Binary `["Yes", "No"]` markets: strictly requires exactly ONE team in `question`.
    Returns `(p_outcome0, team_label)` or `None` if ambiguous.
    """
    outs = [str(x).strip().lower() for x in outcomes if str(x).strip()]
    if len(outs) != 2:
        return None
    h_low, h_full = home_short.strip().lower(), home_name.strip().lower()
    a_low, a_full = away_short.strip().lower(), away_name.strip().lower()
    if len(h_low) < 3 or len(a_low) < 3:
        return None

    if set(outs) == {"yes", "no"}:
        ql = question.lower()
        has_h = h_low in ql
        has_a = a_low in ql
        if has_h == has_a:
            return None  # Reject "Team A vs. Team B" Yes/No ambiguity
        return (p_home, home_short) if has_h else (1.0 - p_home, away_short)

    o0, o1 = outs[0], outs[1]
    o0_h = (h_low in o0) or (len(o0) >= 3 and o0 in h_full)
    o0_a = (a_low in o0) or (len(o0) >= 3 and o0 in a_full)
    o1_h = (h_low in o1) or (len(o1) >= 3 and o1 in h_full)
    o1_a = (a_low in o1) or (len(o1) >= 3 and o1 in a_full)
    if o0_h and o1_a and not (o0_a or o1_h):
        return p_home, home_short
    if o0_a and o1_h and not (o0_h or o1_a):
        return 1.0 - p_home, away_short
    return None


def _extract_month_day_tokens(text: str) -> List[Tuple[str, int]]:
    matches = re.findall(
        r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})\b",
        str(text or "").lower(),
    )
    return [(m, int(d)) for m, d in matches]


def match_xtracker_window(
    event_title: str,
    event_end_ts: float,
    xtracker_windows: Sequence[Mapping[str, Any]],
) -> Optional[Mapping[str, Any]]:
    """
    Matches a Polymarket Elon tweet event strictly to the exact XTracker window by
    date-range tokens (`(month, day)` list equality) AND end-timestamp proximity (`<= 24h`),
    preventing cross-window contamination (e.g. Nov 27-Dec 4 vs Nov 28-Nov 30).
    """
    ev_dates = _extract_month_day_tokens(event_title)
    if not ev_dates:
        return None
    for x in xtracker_windows:
        x_dates = _extract_month_day_tokens(str(x.get("title") or ""))
        if x_dates != ev_dates:
            continue
        x_end = sf(x.get("end_ts"))
        if event_end_ts > 0.0 and x_end > 0.0 and abs(event_end_ts - x_end) > 24.0 * 3600.0:
            continue
        return x
    return None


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
    if any(w in q for w in ("dip", "drop", "fall", "below", "under", "low")):
        direction = "DOWN"
    else:
        direction = "UP"
    is_expiry = any(w in q for w in ("above", "below", "between", "close", "end of")) and not any(
        w in q for w in ("hit", "reach", "touch", "dip")
    )
    return asset, val, direction, is_expiry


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
    ) -> None:
        self.out_dir = Path(out_dir)
        self.nav_usd = float(nav_usd)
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
        self._rewards_cache: Tuple[float, Dict[str, float]] = (0.0, {})
        self._delay_cache: Dict[str, Tuple[float, float]] = {}  # cid -> (ts, seconds_delay)
        self._price_hist: Dict[str, Tuple[float, float]] = {}  # token_id -> (ts_5m, mid_5m)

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

    def _open_shadow_position(
        self,
        track_id: str,
        pos_key: str,
        cand: Dict[str, Any],
        token_id: str,
        mid_now: float,
        now_ts: float,
    ) -> bool:
        tr = self.state["tracks"][track_id]
        if pos_key in tr["open_positions"]:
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
        for mid in list(open_mids)[:20]:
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

    def _process_resting_quotes(self, books: Mapping[str, L2BookSnapshot], now_ts: float) -> None:
        """
        Updates FIFO resting maker quotes for:
          - `T2B_SPORTS_SHARP_ANCHOR` (`PREGAME_PASSIVE_MAKER`): converts to open position only if price trades through!
          - `S1_INPLAY_DELAY_MM`: tracks `+120s` real markout on simulated fills (`N>=100` gate).
          - `S2_NEGRISK_PRESPLIT_YES`: tracks leg completion vs 1-leg adverse fill skew over `6h` window.
        """
        # 1. T2B Pre-Game Passive Maker FIFO check
        tr_2b = self.state["tracks"]["T2B_SPORTS_SHARP_ANCHOR"]
        for qk in list(tr_2b["resting_quotes"].keys()):
            q = tr_2b["resting_quotes"][qk]
            tid = str(q.get("token_id") or "")
            bk = books.get(tid)
            age_s = now_ts - sf(q.get("opened_ts"), now_ts)
            if age_s > 6.0 * 3600.0:
                del tr_2b["resting_quotes"][qk]
                continue
            if bk is None or not bk.asks:
                continue
            lim_px = sf(q.get("limit_px"))
            # Conservative FIFO fill: fills only when live ask trades <= our resting limit bid
            if bk.best_ask <= lim_px + 1e-9:
                pos = dict(q)
                pos["entry_px"] = lim_px
                pos["entry_px_15x"] = round(min(0.99, lim_px + 0.005), 5)
                self._open_shadow_position("T2B_SPORTS_SHARP_ANCHOR", f"2B_MK_{q['market_id']}_{q['side']}", pos, tid, bk.midpoint, now_ts)
                del tr_2b["resting_quotes"][qk]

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
                # If partial -> mark unsold legs conservatively to live `best_bid` (capturing true 1-leg adverse skew!)
                proceeds = 0.0
                for lg in legs:
                    if lg.get("filled"):
                        proceeds += sf(lg.get("fill_px"))
                    else:
                        bk = books.get(str(lg.get("token_id") or ""))
                        proceeds += bk.best_bid if (bk and bk.bids) else sf(lg.get("initial_bid"))
                pnl = round(sh * (proceeds - 1.0), 4)
                pnl_15x = round(sh * (proceeds - 1.0 - 0.005 * (len(legs) - filled_n)), 4)
                rec = dict(q)
                rec["closed_ts"] = now_ts
                rec["closed_utc"] = _utc_iso(now_ts)
                rec["filled_legs"] = filled_n
                rec["completion_pct"] = round(100.0 * filled_n / max(1, len(legs)), 1)
                rec["realized_pnl_usd"] = pnl
                rec["realized_pnl_15x_usd"] = pnl_15x
                rec["exit_reason"] = "S2_FULL_COMPLETE" if filled_n == len(legs) else "S2_6H_PARTIAL_MTM"
                tr_s2["closed_trades"].append(rec)
                del tr_s2["resting_quotes"][qk]
                self._record_event({"event": "S2_CLOSE", "ts": round(now_ts, 2), **rec})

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
    ) -> Dict[str, Any]:
        """Pure cycle processor (separated from network I/O so unit tests run 100% deterministically)."""
        meta_by_mid: Dict[str, Mapping[str, Any]] = {}
        for m in list(newest_markets) + list(disputed_markets):
            if isinstance(m, Mapping) and m.get("id"):
                meta_by_mid[str(m["id"])] = m
        for ev in top_events:
            for m in (ev.get("markets") or []):
                if isinstance(m, Mapping) and m.get("id"):
                    meta_by_mid[str(m["id"])] = m

        # 1. Process resting quotes & settle closed markets first
        self._process_resting_quotes(books, now_ts)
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
        for g in espn_games:
            h_low = str(g.get("home_short") or "").lower()
            a_low = str(g.get("away_short") or "").lower()
            if len(h_low) < 3 or len(a_low) < 3:
                continue
            for ev in top_events:
                etitle = str(ev.get("title") or "").lower()
                if h_low not in etitle or a_low not in etitle:
                    continue
                for m in (ev.get("markets") or []):
                    mid = str(m.get("id") or "")
                    cid = str(m.get("conditionId") or "")
                    q = str(m.get("question") or "")
                    ql = q.lower()
                    # Match main moneyline / winner market only (exclude player props!)
                    if any(w in ql for w in ("points", "rebounds", "assists", "yards", "touchdown", "o/u", "over/under", "spread")):
                        continue
                    yt, nt = extract_yes_no_tokens(m)
                    if not yt or not nt or yt not in books or nt not in books:
                        continue
                    yb, nb = books[yt], books[nt]
                    if g.get("game_state") == "LIVE" and cid in clob_delays:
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
                    elif g.get("p_home") is not None and g.get("game_state") in ("PREGAME", "PAUSE"):
                        resolved_sp = resolve_sports_outcome0_sharp_prob(
                            outcomes=_parse_json_list_field(m.get("outcomes")),
                            question=q,
                            home_short=str(g.get("home_short") or ""),
                            home_name=str(g.get("home_name") or ""),
                            away_short=str(g.get("away_short") or ""),
                            away_name=str(g.get("away_name") or ""),
                            p_home=sf(g["p_home"]),
                        )
                        if resolved_sp is None:
                            continue
                        p_sharp, team_lbl = resolved_sp
                        # Reject extreme >25c divergence (stale ESPN line or mismatched sub-market guard)
                        if abs(p_sharp - yb.midpoint) > 0.25:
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
                        if c_2b:
                            tok = yt if c_2b["side"] == "YES" else nt
                            bk = yb if c_2b["side"] == "YES" else nb
                            if c_2b["execution_mode"] == "PREGAME_PASSIVE_MAKER":
                                tr_2b = self.state["tracks"]["T2B_SPORTS_SHARP_ANCHOR"]
                                qk = f"2B_Q_{mid}_{c_2b['side']}"
                                if qk not in tr_2b["resting_quotes"] and len(tr_2b["resting_quotes"]) < 15:
                                    c_2b["token_id"] = tok
                                    c_2b["opened_ts"] = now_ts
                                    tr_2b["resting_quotes"][qk] = c_2b
                            else:
                                self._open_shadow_position(
                                    "T2B_SPORTS_SHARP_ANCHOR", f"2B_{mid}_{c_2b['side']}", c_2b, tok, bk.midpoint, now_ts
                                )

        # 5. Track S2 Pre-Split NegRisk YES + T2C (Deribit IV & 0%-Fee Ladders) + T2D (XTracker) + T3A (HRRR)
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
            if len(zero_fee_rungs) >= 3:
                fkey = f"LADDER:{eid}"
                headroom = max(0.0, self.nav_usd * 0.15 - self._factor_exposure_usd(fkey))
                c_lad = evaluate_t2c_zero_fee_deadline_ladder_rv(
                    ladder_key=eid, rungs=zero_fee_rungs, nav_usd=self.nav_usd, factor_headroom_usd=headroom
                )
                if c_lad:
                    rm = next((r for r in zero_fee_rungs if r["market_id"] == c_lad["market_id"]), None)
                    if rm:
                        tok = rm["yes_token"] if c_lad["side"] == "YES" else rm["no_token"]
                        bk = rm["yes_book"] if c_lad["side"] == "YES" else rm["no_book"]
                        self._open_shadow_position(
                            "T2C_DERIBIT_IV_AND_MACRO_LADDERS", f"2C_LAD_{c_lad['market_id']}", c_lad, tok, bk.midpoint, now_ts
                        )

            # 5c. T2D Elon XTracker Hawkes Count Pacing (strict date-window match!)
            if "elon musk" in etitle.lower() and "tweet" in etitle.lower():
                ev_end_ts = parse_iso_ts(ev.get("endDate")) or (parse_iso_ts(mkts[0].get("endDate")) if mkts else 0.0)
                matched_xt = match_xtracker_window(etitle, ev_end_ts, xtracker_windows)
                if matched_xt:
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
                            prior_rate_per_hour=2.2,
                            yes_book=books[yt],
                            no_book=books[nt],
                            volume_usd=sf(m.get("volumeNum", m.get("volume"))),
                            fees_enabled=m.get("feesEnabled"),
                            fee_type=m.get("feeType"),
                            nav_usd=self.nav_usd,
                            factor_headroom_usd=headroom,
                        )
                        if c_2d:
                            tok = yt if c_2d["side"] == "YES" else nt
                            bk = books[tok]
                            if self._open_shadow_position(
                                "T2D_MENTIONS_AND_HAWKES_COUNTS", f"2D_{mid}_{c_2d['side']}", c_2d, tok, bk.midpoint, now_ts
                            ):
                                headroom = max(0.0, headroom - sf(c_2d["notional_usd"]))

            # 5d. Per-market Deribit IV `>= 88c` Crypto NO + 3km HRRR Weather NO
            for m in mkts:
                mid = str(m.get("id") or "")
                q = str(m.get("question") or "")
                if not mid or mid in FROZEN_KMIA_MARKET_IDS:
                    continue
                yt, nt = extract_yes_no_tokens(m)
                if not yt or not nt or nt not in books:
                    continue
                nb = books[nt]
                vol = sf(m.get("volumeNum", m.get("volume")))

                # Deribit IV crypto barrier/strike check
                parsed_c = parse_crypto_strike_question(q)
                if parsed_c is not None:
                    asset, strike, direction, is_exp = parsed_c
                    ds = deribit_snap.get(asset)
                    tte_d = (parse_iso_ts(m.get("endDate")) - now_ts) / 86400.0
                    if ds and 0.5 <= tte_d <= 14.0:
                        iv = lookup_deribit_iv(ds, strike, tte_d)
                        if iv is not None:
                            fkey = f"CRYPTO:{asset}"
                            headroom = max(0.0, self.nav_usd * 0.15 - self._factor_exposure_usd(fkey))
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
                            )
                            if c_iv:
                                self._open_shadow_position(
                                    "T2C_DERIBIT_IV_AND_MACRO_LADDERS", f"2C_IV_{mid}", c_iv, nt, nb.midpoint, now_ts
                                )

                # HRRR 3km weather narrow-bracket BUY NO
                ql = q.lower()
                if "temperature" in ql or "°f" in ql or "°c" in ql:
                    for icao, (_, _, aliases) in HRRR_US_STATIONS.items():
                        if any(al in ql for al in aliases):
                            d_map = hrrr_max_c.get(icao) or {}
                            end_date_s = str(m.get("endDate") or "")[:10]
                            hrrr_v = d_map.get(end_date_s)
                            if hrrr_v is not None:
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
                                )
                                if c_wx:
                                    self._open_shadow_position(
                                        "T3A_HRRR_WEATHER_NO", f"3A_{mid}", c_wx, nt, nb.midpoint, now_ts
                                    )
                            break

        self.state["cycle_count"] = int(self.state.get("cycle_count", 0)) + 1
        self.state["updated_ts"] = now_ts
        self.state["updated_utc"] = _utc_iso(now_ts)
        self.state["rss_mib"] = measure_rss_mib()
        self.persist()
        return {"cycle": self.state["cycle_count"], "settled": settled_cnt, "rss_mib": self.state["rss_mib"]}

    def run_live_cycle(self) -> Dict[str, Any]:
        now_ts = time.time()
        # Refresh cached public feeds gently
        if now_ts - self._deribit_cache[0] >= 300.0:
            self._deribit_cache = (now_ts, fetch_deribit_iv_snapshot())
        if now_ts - self._espn_cache[0] >= 120.0:
            self._espn_cache = (now_ts, fetch_espn_sports_snapshot())
        if now_ts - self._xtracker_cache[0] >= 300.0:
            self._xtracker_cache = (now_ts, fetch_xtracker_elon_trackings(now_ts))
        if now_ts - self._hrrr_cache[0] >= 1800.0:
            self._hrrr_cache = (now_ts, fetch_hrrr_station_max_c())
        if now_ts - self._rewards_cache[0] >= 600.0:
            self._rewards_cache = (now_ts, fetch_sampling_reward_pools())

        top_events: List[Dict[str, Any]] = []
        seen_ev_ids: Set[str] = set()
        newest_markets: List[Dict[str, Any]] = []
        disputed_markets: List[Dict[str, Any]] = []
        ev_queries = (
            "https://gamma-api.polymarket.com/events?active=true&closed=false&limit=45&order=volume24hr&ascending=false",
            "https://gamma-api.polymarket.com/events?active=true&closed=false&tag_slug=weather&limit=24&order=volume24hr&ascending=false",
            "https://gamma-api.polymarket.com/events?active=true&closed=false&tag_slug=crypto&limit=15&order=volume24hr&ascending=false",
        )
        for ev_url in ev_queries:
            try:
                ev_res = _http_json(ev_url, timeout=10.0)
                if isinstance(ev_res, list):
                    for e in ev_res:
                        if isinstance(e, dict):
                            eid = str(e.get("id") or "")
                            if eid and eid not in seen_ev_ids:
                                top_events.append(e)
                                seen_ev_ids.add(eid)
            except Exception:
                continue
        try:
            nm_res = _http_json(
                "https://gamma-api.polymarket.com/markets?active=true&closed=false&limit=30&order=id&ascending=false",
                timeout=10.0,
            )
            if isinstance(nm_res, list):
                newest_markets = [m for m in nm_res if isinstance(m, dict)]
        except Exception:
            pass
        # Filter disputed markets across active events + high-volume markets
        for ev in top_events:
            for m in (ev.get("markets") or []):
                if isinstance(m, dict) and str(m.get("umaResolutionStatus") or "").lower() == "disputed":
                    disputed_markets.append(m)
        try:
            dm_res = _http_json(
                "https://gamma-api.polymarket.com/markets?active=true&closed=false&limit=60&order=updatedAt&ascending=false",
                timeout=10.0,
            )
            if isinstance(dm_res, list):
                seen_dm = {str(x.get("id")) for x in disputed_markets}
                for m in dm_res:
                    if isinstance(m, dict) and str(m.get("umaResolutionStatus") or "").lower() == "disputed":
                        if str(m.get("id")) not in seen_dm:
                            disputed_markets.append(m)
                            seen_dm.add(str(m.get("id")))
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

        books = fetch_clob_books_batch(toks_needed[:360], now_ts)
        self.state["feed_health"] = {
            "events_total": len(top_events),
            "disputed_found": len(disputed_markets),
            "books_fetched": len(books),
            "deribit_ccys": sorted(list(self._deribit_cache[1].keys())),
            "espn_games": len(self._espn_cache[1]),
            "xtracker_windows": len(self._xtracker_cache[1]),
            "hrrr_stations": len(self._hrrr_cache[1]),
            "reward_pools": len(self._rewards_cache[1]),
        }

        # Query CLOB `seconds_delay` for up to 5 live ESPN games (cached 15m per condition_id)
        clob_delays: Dict[str, float] = {}
        live_cids: List[str] = []
        for g in self._espn_cache[1]:
            if g.get("game_state") != "LIVE":
                continue
            h_low = str(g.get("home_short") or "").lower()
            a_low = str(g.get("away_short") or "").lower()
            for ev in top_events:
                et = str(ev.get("title") or "").lower()
                if h_low in et and a_low in et:
                    for m in (ev.get("markets") or [])[:2]:
                        cid = str(m.get("conditionId") or "")
                        if cid:
                            live_cids.append(cid)
        for cid in list(dict.fromkeys(live_cids))[:5]:
            cached = self._delay_cache.get(cid)
            if cached and (now_ts - cached[0]) < 900.0:
                clob_delays[cid] = cached[1]
            else:
                try:
                    cm = _http_json(f"https://clob.polymarket.com/markets/{cid}", timeout=5.0)
                    dly = sf(cm.get("seconds_delay"), 0.0) if isinstance(cm, Mapping) else 0.0
                    self._delay_cache[cid] = (now_ts, dly)
                    clob_delays[cid] = dly
                except Exception:
                    continue

        res = self.run_cycle_with_data(
            now_ts=now_ts,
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
        )
        if len(self._delay_cache) > 128:
            self._delay_cache = {k: v for k, v in self._delay_cache.items() if (now_ts - v[0]) < 900.0}
        for tr in self.state["tracks"].values():
            if len(tr.get("closed_trades") or []) > 500:
                tr["closed_trades"] = tr["closed_trades"][-500:]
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
    args = parser.parse_args(argv)

    stop_requested = False

    def _on_sig(signum: int, _frame: Any) -> None:
        nonlocal stop_requested
        stop_requested = True

    signal.signal(signal.SIGTERM, _on_sig)
    signal.signal(signal.SIGINT, _on_sig)

    arena = BarbellShadowArena(out_dir=Path(args.out_dir), nav_usd=float(args.nav_usd))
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
