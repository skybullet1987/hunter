#!/usr/bin/env python3
"""
Option #1: Automated Multi-City Daily Weather Engine (METAR Oracle + NWP Ensemble)
==================================================================================
Implements exact bit-for-bit Polymarket Airport Weather Oracle parsing and two
orthogonal systematic weather alpha sleeves:

  1. W1_SOLAR_PEAK_LOCK (Target 88%-95% Win Rate):
     - Monitors routine ICAO METAR observations (strictly excluding SPECI per spec,
       preferring 8-digit T-group remarks in tenths of °C over whole-°C body groups).
     - After local diurnal peak (or post-sunrise trough for Lowest-Temp markets),
       verifies physical cooling cushion + multi-model NWP remaining-day trajectory
       (ECMWF + GFS + ICON) before locking underpriced winning brackets into settlement.

  2. W2_ENSEMBLE_VALUE (Calibrated 71-Member Multi-Model Ensemble + MOS Bias Correction):
     - Combines Open-Meteo multi-model ensembles (ICON 40m + GFS 31m + ECMWF IFS)
       with real-time METAR runway persistence bias correction:
         bias(t + dt) = (T_metar_now - T_model_now) * exp(-dt / tau_hours)
     - Truncates impossible lower/upper brackets already ruled out by intraday METARs.
     - Captures mispriced brackets (0% fee on Polymarket `zero_fees` weather markets).
"""

from __future__ import annotations

from collections import OrderedDict
import json
import logging
import math
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable, Dict, FrozenSet, List, Mapping, Optional, Sequence, Tuple
from src.polymarket_research.riskless_protocol_v2_expansion import safe_zoneinfo as ZoneInfo

logger = logging.getLogger("WeatherMetarEngine")

GAMMA_API_URL = "https://gamma-api.polymarket.com"
CLOB_API_URL = "https://clob.polymarket.com"
NOAA_TGFTP_METAR_URL_TEMPLATE = "https://tgftp.nws.noaa.gov/data/observations/metar/stations/{icao}.TXT"
AWC_METAR_URL = "https://aviationweather.gov/api/data/metar"
AWC_STATION_URL = "https://aviationweather.gov/api/data/stationinfo"
IEM_ASOS_URL = "https://mesonet.agron.iastate.edu/cgi-bin/request/asos.py"
OPEN_METEO_ENSEMBLE_URL = "https://ensemble-api.open-meteo.com/v1/ensemble"
OPEN_METEO_FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
OPEN_METEO_HIST_FORECAST_URL = "https://historical-forecast-api.open-meteo.com/v1/forecast"

FROZEN_DISPUTED_WEATHER_MARKET_IDS: FrozenSet[str] = frozenset({"6707502", "6707503"})
UNVERIFIED_T_GROUP_ROUNDING_CUSHION_C: float = 0.55
MAX_NOAA_TGFTP_CACHE_STATIONS: int = 128
MAX_NOAA_TGFTP_PAYLOAD_BYTES: int = 4096
_TGFTP_HEADER_TS_RE = re.compile(r"^(\d{4})/(\d{2})/(\d{2})\s+(\d{2}):(\d{2})(?::(\d{2}))?$")
_NOAA_TGFTP_CACHE_LOCK = threading.Lock()
_NOAA_TGFTP_CONDITIONAL_CACHE: "OrderedDict[str, Dict[str, Any]]" = OrderedDict()

# Verified station metadata cache (ICAO -> (lat, lon, iana_tz, city_label))
STATION_CATALOG: Dict[str, Tuple[float, float, str, str]] = {
    "RJTT": (35.5523, 139.7798, "Asia/Tokyo", "Tokyo"),
    "EGLC": (51.5053, 0.0553, "Europe/London", "London"),
    "ZSPD": (31.1434, 121.8052, "Asia/Shanghai", "Shanghai"),
    "ZSQD": (36.3667, 120.0944, "Asia/Shanghai", "Qingdao"),
    "WMKK": (2.7456, 101.7099, "Asia/Kuala_Lumpur", "Kuala Lumpur"),
    "RCSS": (25.0694, 121.5525, "Asia/Taipei", "Taipei"),
    "EDDM": (48.3538, 11.7861, "Europe/Berlin", "Munich"),
    "LFPB": (48.9694, 2.4414, "Europe/Paris", "Paris"),
    "ZUUU": (30.5785, 103.9471, "Asia/Shanghai", "Chengdu"),
    "SBGR": (-23.4356, -46.4731, "America/Sao_Paulo", "Sao Paulo"),
    "LEMD": (40.4719, -3.5626, "Europe/Madrid", "Madrid"),
    "ZHHH": (30.7838, 114.2081, "Asia/Shanghai", "Wuhan"),
    "EHAM": (52.3086, 4.7639, "Europe/Amsterdam", "Amsterdam"),
    "EPWA": (52.1657, 20.9671, "Europe/Warsaw", "Warsaw"),
    "WSSS": (1.3502, 103.9940, "Asia/Singapore", "Singapore"),
    "ZBAA": (40.0801, 116.5846, "Asia/Shanghai", "Beijing"),
    "ZUCK": (29.7192, 106.6417, "Asia/Shanghai", "Chongqing"),
    "LTFM": (41.2753, 28.7519, "Europe/Istanbul", "Istanbul"),
    "KMIA": (25.7959, -80.2870, "America/New_York", "Miami"),
    "OPKC": (24.9065, 67.1608, "Asia/Karachi", "Karachi"),
    "KLGA": (40.7769, -73.8740, "America/New_York", "NYC"),
    "RKSI": (37.4602, 126.4407, "Asia/Seoul", "Seoul"),
    "LLBG": (32.0114, 34.8867, "Asia/Jerusalem", "Tel Aviv"),
    "ZGGG": (23.3924, 113.2988, "Asia/Shanghai", "Guangzhou"),
    "OEJN": (21.6796, 39.1565, "Asia/Riyadh", "Jeddah"),
    "VILK": (26.7606, 80.8893, "Asia/Kolkata", "Lucknow"),
    "ZGSZ": (22.6393, 113.8107, "Asia/Shanghai", "Shenzhen"),
    "LIMC": (45.6306, 8.7281, "Europe/Rome", "Milan"),
    "RKPK": (35.1795, 128.9382, "Asia/Seoul", "Busan"),
    "LTAC": (40.1281, 32.9951, "Europe/Istanbul", "Ankara"),
    "SAEZ": (-34.8222, -58.5358, "America/Argentina/Buenos_Aires", "Buenos Aires"),
    "KSEA": (47.4502, -122.3088, "America/Los_Angeles", "Seattle"),
    "KDAL": (32.8471, -96.8518, "America/Chicago", "Dallas"),
    "NZWN": (-41.3272, 174.8053, "Pacific/Auckland", "Wellington"),
    "KSFO": (37.6213, -122.3790, "America/Los_Angeles", "San Francisco"),
    "KORD": (41.9742, -87.9073, "America/Chicago", "Chicago"),
    "MMMX": (19.4363, -99.0721, "America/Mexico_City", "Mexico City"),
    "CYYZ": (43.6777, -79.6248, "America/Toronto", "Toronto"),
    "RPLL": (14.5086, 121.0194, "Asia/Manila", "Manila"),
    "EFHK": (60.3172, 24.9633, "Europe/Helsinki", "Helsinki"),
    "KATL": (33.6407, -84.4277, "America/New_York", "Atlanta"),
    "KHOU": (29.6454, -95.2789, "America/Chicago", "Houston"),
    "KDEN": (39.8561, -104.6737, "America/Denver", "Denver"),
    "UUWW": (55.5915, 37.2615, "Europe/Moscow", "Moscow"),
    "MPMG": (8.9733, -79.5556, "America/Panama", "Panama City"),
    "KAUS": (30.1945, -97.6699, "America/Chicago", "Austin"),
    "KLAX": (33.9425, -118.4081, "America/Los_Angeles", "Los Angeles"),
    "FACT": (-33.9648, 18.6017, "Africa/Johannesburg", "Cape Town"),
    "HKO": (22.3019, 114.1742, "Asia/Hong_Kong", "Hong Kong"),
    "ZSJN": (36.8572, 117.2160, "Asia/Shanghai", "Jinan"),
    "ZHCC": (34.5197, 113.8408, "Asia/Shanghai", "Zhengzhou"),
}

HKO_1MIN_CSV_URL = "https://data.weather.gov.hk/weatherAPI/hko_data/regional-weather/latest_1min_temperature.csv"
HKO_MAXMIN_CSV_URL = "https://data.weather.gov.hk/weatherAPI/hko_data/regional-weather/latest_since_midnight_maxmin.csv"
HKO_RHRREAD_URL = "https://data.weather.gov.hk/weatherAPI/opendata/weather.php?dataType=rhrread&lang=en"

_T_REMARK_RE = re.compile(r"(?:^|\s)T([01])(\d{3})(?:\d{4}|////)(?=\s|$)")
_BODY_TEMP_RE = re.compile(r"(?:^|\s)(M?\d{2})/(?:M?\d{2}|//)(?=\s|$)")
_METAR_TS_RE = re.compile(r"\b(\d{2})(\d{2})(\d{2})Z\b")
_SYNOPTIC_6H_MAX_RE = re.compile(r"(?:^|\s)1([01])(\d{3})(?=\s|$)")
_SYNOPTIC_6H_MIN_RE = re.compile(r"(?:^|\s)2([01])(\d{3})(?=\s|$)")
_SYNOPTIC_24H_EXT_RE = re.compile(r"(?:^|\s)4([01])(\d{3})([01])(\d{3})(?=\s|$)")
_ASOS_AO_RE = re.compile(r"\bAO[12]\b")


def _build_us_asos_valid_tenths_int() -> frozenset[int]:
    """Exact integer tenths-of-°C lattice reachable by FMH-1 Table 12-2 whole-°F -> 0.1°C ASOS conversion."""
    out: set[int] = set()
    for f_int in range(-130, 165):
        raw_t = ((f_int - 32) * 50.0) / 9.0
        t_int = int(math.floor(raw_t + 0.5 + 1e-12)) if raw_t >= 0.0 else -int(math.floor(-raw_t + 0.5 + 1e-12))
        out.add(t_int)
    return frozenset(out)


US_ASOS_VALID_TENTHS_INT: frozenset[int] = _build_us_asos_valid_tenths_int()
_CONVECTIVE_WX_RE = re.compile(
    r"(?:^|\s)(?:[-+]|VC)?(?:TS|SH|RA|DZ|SN|SG|PL|GR|GS)(?:TS|SH|RA|DZ|SN|SG|PL|GR|GS)*\b"
    r"|(?:FEW|SCT|BKN|OVC)\d{3}(?:CB|TCU)\b"
    r"|\b(?:CB|TCU|RAB\d{2,4}|TSB\d{2,4}|P\d{4})\b"
)
_AWC_ICAO_RE = re.compile(r"aviationweather\.gov/api/data/metar\?ids=([A-Z0-9]{4})", re.IGNORECASE)
_NOAA_ICAO_RE = re.compile(r"weather\.gov/wrh/timeseries\?site=([A-Z0-9]{4})", re.IGNORECASE)
_PAREN_ICAO_RE = re.compile(r"\(([A-Z]{4})\)")
_SERIES_TO_ICAO: Dict[str, str] = {
    "tokyo-daily-weather": "RJTT",
    "tokyo-daily-lowest-temperature": "RJTT",
    "london-daily-weather": "EGLC",
    "london-daily-lowest-temperature": "EGLC",
    "shanghai-daily-weather": "ZSPD",
    "shanghai-daily-lowest-temperature": "ZSPD",
    "chengdu-daily-weather": "ZUUU",
    "chengdu-daily-lowest-temperature": "ZUUU",
    "beijing-daily-weather": "ZBAA",
    "beijing-daily-lowest-temperature": "ZBAA",
    "wuhan-daily-weather": "ZHHH",
    "wuhan-daily-lowest-temperature": "ZHHH",
    "chongqing-daily-weather": "ZUCK",
    "chongqing-daily-lowest-temperature": "ZUCK",
    "guangzhou-daily-weather": "ZGGG",
    "guangzhou-daily-lowest-temperature": "ZGGG",
    "shenzhen-daily-weather": "ZGSZ",
    "shenzhen-daily-lowest-temperature": "ZGSZ",
    "qingdao-daily-weather": "ZSQD",
    "qingdao-daily-lowest-temperature": "ZSQD",
    "paris-daily-weather": "LFPB",
    "paris-daily-lowest-temperature": "LFPB",
    "munich-daily-weather": "EDDM",
    "munich-daily-lowest-temperature": "EDDM",
    "miami-daily-weather": "KMIA",
    "miami-daily-lowest-temperature": "KMIA",
    "nyc-daily-weather": "KLGA",
    "nyc-daily-lowest-temperature": "KLGA",
    "houston-daily-weather": "KHOU",
    "houston-daily-lowest-temperature": "KHOU",
    "austin-daily-weather": "KAUS",
    "austin-daily-lowest-temperature": "KAUS",
    "los-angeles-daily-weather": "KLAX",
    "los-angeles-daily-lowest-temperature": "KLAX",
    "seoul-daily-weather": "RKSI",
    "seoul-daily-lowest-temperature": "RKSI",
    "busan-daily-weather": "RKPK",
    "busan-daily-lowest-temperature": "RKPK",
    "chicago-daily-weather": "KORD",
    "chicago-daily-lowest-temperature": "KORD",
    "seattle-daily-weather": "KSEA",
    "seattle-daily-lowest-temperature": "KSEA",
    "dallas-daily-weather": "KDAL",
    "dallas-daily-lowest-temperature": "KDAL",
    "madrid-daily-weather": "LEMD",
    "madrid-daily-lowest-temperature": "LEMD",
    "amsterdam-daily-weather": "EHAM",
    "amsterdam-daily-lowest-temperature": "EHAM",
    "taipei-daily-weather": "RCSS",
    "taipei-daily-lowest-temperature": "RCSS",
    "singapore-daily-weather": "WSSS",
    "singapore-daily-lowest-temperature": "WSSS",
    "hong-kong-daily-weather": "HKO",
    "hong-kong-daily-lowest-temperature": "HKO",
    "wellington-daily-weather": "NZWN",
    "wellington-daily-lowest-temperature": "NZWN",
    "warsaw-daily-weather": "EPWA",
    "warsaw-daily-lowest-temperature": "EPWA",
    "buenos-aires-daily-weather": "SAEZ",
    "buenos-aires-daily-lowest-temperature": "SAEZ",
    "helsinki-daily-weather": "EFHK",
    "helsinki-daily-lowest-temperature": "EFHK",
    "denver-daily-weather": "KDEN",
    "denver-daily-lowest-temperature": "KDEN",
    "toronto-daily-weather": "CYYZ",
    "toronto-daily-lowest-temperature": "CYYZ",
    "mexico-city-daily-weather": "MMMX",
    "mexico-city-daily-lowest-temperature": "MMMX",
    "tel-aviv-daily-weather": "LLBG",
    "tel-aviv-daily-lowest-temperature": "LLBG",
    "istanbul-daily-weather": "LTFM",
    "istanbul-daily-lowest-temperature": "LTFM",
    "sao-paulo-daily-weather": "SBGR",
    "sao-paulo-daily-lowest-temperature": "SBGR",
    "manila-daily-weather": "RPLL",
    "manila-daily-lowest-temperature": "RPLL",
    "atlanta-daily-weather": "KATL",
    "atlanta-daily-lowest-temperature": "KATL",
    "san-francisco-daily-weather": "KSFO",
    "san-francisco-daily-lowest-temperature": "KSFO",
    "panama-daily-weather": "MPMG",
    "panama-daily-lowest-temperature": "MPMG",
    "milan-daily-weather": "LIMC",
    "milan-daily-lowest-temperature": "LIMC",
    "lucknow-daily-weather": "VILK",
    "lucknow-daily-lowest-temperature": "VILK",
    "karachi-daily-weather": "OPKC",
    "karachi-daily-lowest-temperature": "OPKC",
    "jeddah-daily-weather": "OEJN",
    "jeddah-daily-lowest-temperature": "OEJN",
    "ankara-daily-weather": "LTAC",
    "ankara-daily-lowest-temperature": "LTAC",
    "kuala-lumpur-daily-weather": "WMKK",
    "kuala-lumpur-daily-lowest-temperature": "WMKK",
    "moscow-daily-weather": "UUWW",
    "moscow-daily-lowest-temperature": "UUWW",
    "cape-town-daily-weather": "FACT",
    "cape-town-daily-lowest-temperature": "FACT",
    "jinan-daily-weather": "ZSJN",
    "jinan-daily-lowest-temperature": "ZSJN",
    "zhengzhou-daily-weather": "ZHCC",
    "zhengzhou-daily-lowest-temperature": "ZHCC",
}

HIGH_VOLUME_WEATHER_SERIES: Tuple[str, ...] = (
    "hong-kong-daily-weather",
    "hong-kong-daily-lowest-temperature",
    "atlanta-daily-weather",
    "atlanta-daily-lowest-temperature",
    "san-francisco-daily-weather",
    "san-francisco-daily-lowest-temperature",
    "seattle-daily-weather",
    "seattle-daily-lowest-temperature",
    "amsterdam-daily-weather",
    "amsterdam-daily-lowest-temperature",
    "panama-daily-weather",
    "manila-daily-weather",
    "mexico-city-daily-weather",
    "munich-daily-weather",
    "milan-daily-weather",
    "istanbul-daily-weather",
    "lucknow-daily-weather",
    "tel-aviv-daily-weather",
    "karachi-daily-weather",
    "sao-paulo-daily-weather",
    "jeddah-daily-weather",
    "ankara-daily-weather",
    "busan-daily-weather",
    "cape-town-daily-weather",
    "cape-town-daily-lowest-temperature",
    "qingdao-daily-weather",
    "kuala-lumpur-daily-weather",
    "moscow-daily-weather",
    "chengdu-daily-weather",
    "beijing-daily-weather",
    "seoul-daily-weather",
    "seoul-daily-lowest-temperature",
    "shanghai-daily-weather",
    "shanghai-daily-lowest-temperature",
    "tokyo-daily-weather",
    "tokyo-daily-lowest-temperature",
    "wuhan-daily-weather",
    "chongqing-daily-weather",
    "guangzhou-daily-weather",
    "shenzhen-daily-weather",
    "taipei-daily-weather",
    "singapore-daily-weather",
    "nyc-daily-weather",
    "nyc-daily-lowest-temperature",
    "chicago-daily-weather",
    "chicago-daily-lowest-temperature",
    "london-daily-weather",
    "london-daily-lowest-temperature",
    "miami-daily-weather",
    "miami-daily-lowest-temperature",
    "austin-daily-weather",
    "austin-daily-lowest-temperature",
    "los-angeles-daily-weather",
    "los-angeles-daily-lowest-temperature",
    "houston-daily-weather",
    "houston-daily-lowest-temperature",
    "dallas-daily-weather",
    "dallas-daily-lowest-temperature",
    "wellington-daily-weather",
    "wellington-daily-lowest-temperature",
    "warsaw-daily-weather",
    "warsaw-daily-lowest-temperature",
    "buenos-aires-daily-weather",
    "helsinki-daily-weather",
    "denver-daily-weather",
    "denver-daily-lowest-temperature",
    "toronto-daily-weather",
    "toronto-daily-lowest-temperature",
    "paris-daily-weather",
    "paris-daily-lowest-temperature",
    "madrid-daily-weather",
)
_MONTH_MAP = {
    "january": 1, "jan": 1,
    "february": 2, "feb": 2,
    "march": 3, "mar": 3,
    "april": 4, "apr": 4,
    "may": 5,
    "june": 6, "jun": 6,
    "july": 7, "jul": 7,
    "august": 8, "aug": 8,
    "september": 9, "sep": 9, "sept": 9,
    "october": 10, "oct": 10,
    "november": 11, "nov": 11,
    "december": 12, "dec": 12,
}


@dataclass
class WeatherBucket:
    market_id: str
    condition_id: str
    label: str
    question: str
    yes_token: str
    no_token: str
    unit: str  # "C" or "F"
    low_bound: float  # -inf for "X or below"
    high_bound: float  # +inf for "X or higher"
    outcome_yes_resolved: Optional[int] = None  # 1 or 0 for closed markets
    fee_rate: float = 0.0
    fee_exponent: float = 1.0
    neg_risk: Optional[bool] = None  # Gamma `negRisk`; None = unknown (blocks LIVE C1 emits)
    rewards_min_size: float = 0.0
    rewards_max_spread: float = 0.0
    question_index: Optional[int] = None
    uma_resolution_status: str = ""
    is_disputed: bool = False

    def is_d001_excluded(self) -> bool:
        return bool(
            str(self.market_id or "").strip() in FROZEN_DISPUTED_WEATHER_MARKET_IDS
            or self.is_disputed
            or str(self.uma_resolution_status or "").strip().lower() == "disputed"
        )

    def contains_rounded(self, rounded_int: int) -> bool:
        return self.low_bound <= rounded_int <= self.high_bound


@dataclass
class WeatherEventSpec:
    event_id: str
    slug: str
    series_slug: str
    title: str
    icao: str
    city: str
    lat: float
    lon: float
    tz_name: str
    obs_date: date
    metric: str  # "HIGH" or "LOW"
    unit: str  # "C" or "F"
    fee_type: str
    end_date_iso: str
    buckets: List[WeatherBucket] = field(default_factory=list)


@dataclass
class MetarObservation:
    icao: str
    utc_dt: datetime
    local_dt: datetime
    temp_c: float
    has_t_remark: bool
    raw_line: str
    has_convective_precip: bool = False
    is_corrected: bool = False
    is_anomalous: bool = False
    has_maintenance_indicator: bool = False
    rmk_6h_max_c: Optional[float] = None
    rmk_6h_min_c: Optional[float] = None
    rmk_24h_max_c: Optional[float] = None
    rmk_24h_min_c: Optional[float] = None


def round_half_up_polymarket(val: float) -> int:
    """
    Exact Polymarket Weather rounding rule verified against spec examples:
      13.9 -> 14, 17.4 -> 17, 16.5 -> 17, -1.7 -> -2, -8.5 -> -8.
    Mathematically identical to floor(val + 0.5) with float epsilon guard.
    """
    return int(math.floor(val + 0.5 + 1e-12))


def celsius_to_market_int(temp_c: float, unit: str) -> int:
    if unit.upper() == "F":
        val_f = temp_c * 9.0 / 5.0 + 32.0
        return round_half_up_polymarket(val_f)
    return round_half_up_polymarket(temp_c)


def parse_bucket_bounds(label: str) -> Optional[Tuple[str, float, float]]:
    """
    Parses Polymarket weather bucket titles such as:
      '16°C or below', '17°C', '26°C or higher',
      '71°F or below', '72-73°F', '90°F or higher',
      '-2°C or below', '-1°C', '-4--3°F'
    Returns (unit, low_bound, high_bound).
    """
    s = label.strip().replace("−", "-").replace("–", "-")
    unit_m = re.search(r"°\s*([CF])", s, re.IGNORECASE)
    if not unit_m:
        return None
    unit = unit_m.group(1).upper()
    low_s = s.lower()

    if "or below" in low_s or "or lower" in low_s or "or less" in low_s or "under" in low_s:
        m = re.search(r"(-?\d+)\s*°", s)
        if not m:
            return None
        return unit, float("-inf"), float(int(m.group(1)))

    if "or higher" in low_s or "or above" in low_s or "or more" in low_s:
        m = re.search(r"(-?\d+)\s*°", s)
        if not m:
            return None
        return unit, float(int(m.group(1))), float("inf")

    m_range = re.search(r"(-?\d+)\s*(?:°[CF])?\s*(?:-|to)\s*(-?\d+)\s*°", s, re.IGNORECASE)
    if m_range:
        lo, hi = int(m_range.group(1)), int(m_range.group(2))
        return unit, float(min(lo, hi)), float(max(lo, hi))

    m_single = re.search(r"(-?\d+)\s*°", s)
    if m_single:
        v = float(int(m_single.group(1)))
        return unit, v, v
    return None


def parse_metar_line(
    raw_line: str,
    icao: str,
    ref_utc: datetime,
    tz_name: str,
    explicit_utc_dt: Optional[datetime] = None,
) -> Optional[MetarObservation]:
    """
    Parses a single raw METAR line strictly per Polymarket Weather contract rules:
      1. Any line whose report begins with SPECI is excluded.
      2. Extracts 8-digit hourly temperature remark T[01]xxx.... (0.1°C) if present.
      3. Otherwise falls back to body temperature group M?dd/M?dd (1.0°C).
    """
    line = raw_line.strip()
    if not line:
        return None
    line_clean = line.rstrip("=").strip()
    if not line_clean:
        return None
    # Strip optional leading timestamp prefix if present
    upper = line_clean.upper()
    tokens = upper.split()
    if not tokens:
        return None
    if "SPECI" in tokens[:3]:
        return None
    if icao.upper() not in tokens[:4]:
        return None
    is_cor = "COR" in tokens[:5]

    utc_dt = explicit_utc_dt
    if utc_dt is None:
        m_ts = _METAR_TS_RE.search(upper)
        if not m_ts:
            return None
        day_i, hr_i, min_i = int(m_ts.group(1)), int(m_ts.group(2)), int(m_ts.group(3))
        # Resolve year/month near ref_utc cleanly across month boundaries
        candidates: List[datetime] = []
        for d_off in (-32, 0, 32):
            anchor = ref_utc + timedelta(days=d_off)
            try:
                cand = datetime(anchor.year, anchor.month, day_i, hr_i, min_i, tzinfo=timezone.utc)
                candidates.append(cand)
            except ValueError:
                continue
        if not candidates:
            return None
        utc_dt = min(candidates, key=lambda c: abs((c - ref_utc).total_seconds()))

    # 1. Parse body integer °C (before RMK) + 8-digit T-remark (in RMK section if RMK is present)
    has_rmk = "RMK" in upper
    body_part, rmk_part = upper.split("RMK", 1) if has_rmk else (upper, upper)
    m_body = _BODY_TEMP_RE.search(body_part)
    body_temp_c: Optional[float] = None
    if m_body:
        grp = m_body.group(1)
        body_temp_c = -float(int(grp[1:])) if grp.startswith("M") else float(int(grp))

    icao_u = icao.upper()
    is_anomalous = False
    m_rem = _T_REMARK_RE.search(rmk_part)
    if m_rem:
        tenths_signed = (-1 if m_rem.group(1) == "1" else 1) * int(m_rem.group(2))
        temp_c = tenths_signed / 10.0
        has_t = True
        if len(icao_u) == 4 and icao_u.startswith("K") and tenths_signed not in US_ASOS_VALID_TENTHS_INT:
            is_anomalous = True
        if body_temp_c is not None and abs(temp_c - body_temp_c) > 0.65:
            is_anomalous = True
    else:
        if body_temp_c is None:
            return None
        temp_c = body_temp_c
        has_t = False

    rmk_6h_max_c: Optional[float] = None
    rmk_6h_min_c: Optional[float] = None
    rmk_24h_max_c: Optional[float] = None
    rmk_24h_min_c: Optional[float] = None
    if has_rmk:
        if utc_dt.hour in (23, 0, 5, 6, 11, 12, 17, 18):
            m_6x = _SYNOPTIC_6H_MAX_RE.search(rmk_part)
            if m_6x:
                s6x = (-1 if m_6x.group(1) == "1" else 1) * int(m_6x.group(2))
                rmk_6h_max_c = s6x / 10.0
                if len(icao_u) == 4 and icao_u.startswith("K") and s6x not in US_ASOS_VALID_TENTHS_INT:
                    is_anomalous = True
            m_6n = _SYNOPTIC_6H_MIN_RE.search(rmk_part)
            if m_6n:
                s6n = (-1 if m_6n.group(1) == "1" else 1) * int(m_6n.group(2))
                rmk_6h_min_c = s6n / 10.0
                if len(icao_u) == 4 and icao_u.startswith("K") and s6n not in US_ASOS_VALID_TENTHS_INT:
                    is_anomalous = True
        m_24 = _SYNOPTIC_24H_EXT_RE.search(rmk_part)
        if m_24:
            rmk_24h_max_c = (-1.0 if m_24.group(1) == "1" else 1.0) * (int(m_24.group(2)) / 10.0)
            rmk_24h_min_c = (-1.0 if m_24.group(3) == "1" else 1.0) * (int(m_24.group(4)) / 10.0)

    local_dt = utc_dt.astimezone(ZoneInfo(tz_name))
    has_precip = bool(_CONVECTIVE_WX_RE.search(upper))
    has_maint = bool(
        "$" in tokens
        or upper.rstrip().endswith("$")
        or (has_rmk and ("$" in rmk_part.split() or rmk_part.rstrip().endswith("$")))
    )
    return MetarObservation(
        icao=icao_u,
        utc_dt=utc_dt,
        local_dt=local_dt,
        temp_c=temp_c,
        has_t_remark=has_t,
        raw_line=line,
        has_convective_precip=has_precip,
        is_corrected=is_cor,
        is_anomalous=is_anomalous,
        has_maintenance_indicator=has_maint,
        rmk_6h_max_c=rmk_6h_max_c,
        rmk_6h_min_c=rmk_6h_min_c,
        rmk_24h_max_c=rmk_24h_max_c,
        rmk_24h_min_c=rmk_24h_min_c,
    )


def has_metar_oracle_contradiction(obs_seq: List[MetarObservation]) -> bool:
    """
    Detects physically invalid US ASOS T-remarks (e.g. KMIA T02240211 = 22.4°C not in FMH-1 °F->0.1°C table),
    body-vs-T-group mismatches (>0.65°C), or synoptic 6h (`1sTTT`/`2sTTT`) / 24h (`4sTTTsTTT`) summary remarks
    that contradict an intraday hourly METAR inside the covered window (e.g. `20233` = 23.3°C > `T0224` = 22.4°C).
    """
    if not obs_seq:
        return False
    for o in obs_seq:
        if bool(getattr(o, "is_anomalous", False)) or bool(getattr(o, "has_maintenance_indicator", False)):
            return True
    for o_syn in obs_seq:
        t_syn = getattr(o_syn, "utc_dt", None)
        if t_syn is None:
            continue
        c6_max = getattr(o_syn, "rmk_6h_max_c", None)
        c6_min = getattr(o_syn, "rmk_6h_min_c", None)
        c24_max = getattr(o_syn, "rmk_24h_max_c", None)
        c24_min = getattr(o_syn, "rmk_24h_min_c", None)
        if c6_max is None and c6_min is None and c24_max is None and c24_min is None:
            continue
        for o_prev in obs_seq:
            t_prev = getattr(o_prev, "utc_dt", None)
            tc_prev = getattr(o_prev, "temp_c", None)
            if t_prev is None or tc_prev is None:
                continue
            dt_s = (t_syn - t_prev).total_seconds()
            if 0.0 <= dt_s <= 21300.0:
                if c6_max is not None and float(tc_prev) > float(c6_max) + 0.15:
                    return True
                if c6_min is not None and float(tc_prev) < float(c6_min) - 0.15:
                    return True
            if 0.0 <= dt_s <= 85800.0:
                if c24_max is not None and float(tc_prev) > float(c24_max) + 0.15:
                    return True
                if c24_min is not None and float(tc_prev) < float(c24_min) - 0.15:
                    return True
    return False


# PCL-155 (Colab NB05): Empirical 2025 NWS CLI minus max(Routine Hourly METAR) p99 upper-ceiling
# basis guard when 6-hour synoptic `1xxxx` / 24-hour `4xxxx` T-max remarks are absent:
#   - KNYC (362 matched days): mean=+0.64°F, p95=+2.0°F, p99=+3.0°F, max=+4.0°F
#   - KATL (361 matched days): mean=+0.82°F, p95=+2.0°F, p99=+3.0°F, max=+4.0°F
# Strictly preserves exceeded-floor dead-bracket locks (which are mathematically immune to
# intra-hour spikes because NWS_CLI_max >= max(routine_METAR)).
DEFAULT_ROUTINE_METAR_UPPER_CEILING_CUSHION_F: float = 3.0
EMPIRICAL_CLI_VS_METAR_UPPER_CUSHION_F_BY_ICAO: Dict[str, float] = {
    "KNYC": 3.0,
    "KATL": 3.0,
    "KLGA": 3.0,
    "KORD": 3.0,
    "KLAX": 3.0,
    "KDFW": 3.0,
    "KSEA": 3.0,
    "KDEN": 3.0,
    "KBOS": 3.0,
}


def evaluate_routine_metar_upper_ceiling_guard(
    spec: WeatherEventSpec,
    valid_obs: Sequence[MetarObservation],
    running_ext_c: Optional[float],
    locked_bucket_idx: Optional[int],
    *,
    cooling_cushion_c: float = 0.0,
    eval_past_obs_date: bool = False,
) -> Dict[str, Any]:
    """
    Pure-Python `PCL-155` upper-ceiling safety guard for US `°F` daily `HIGH` locks:
      - Returns `veto=False` (untouched) for non-`HIGH` markets, `°C` routine-METAR stations,
        and open-ended upper-tail exceeded-floor locks (`high_bound == +inf`).
      - When a post-peak 6-hour `1xxxx` (`rmk_6h_max_c`) or 24-hour `4xxxx` (`rmk_24h_max_c`)
        synoptic T-max remark covers the daily peak timestamp:
          * Vetoes ONLY if the synoptic T-max itself exceeds `locked_bucket.high_bound`.
          * Otherwise clears (`cushion_f = 0.0`, `veto = False`).
      - When NO post-peak `1xxxx`/`4xxxx` synoptic T-max group is present, enforces the
        empirically calibrated `+3.0°F` (`+1.67°C`, `p99`) upper-ceiling basis cushion:
          * Vetoes if `celsius_to_market_int(running_ext_c + cushion_c, "F") > high_bound`
            or if intraday cooling is below `cushion_c`.
    """
    out: Dict[str, Any] = {
        "veto": False,
        "reason": "NOT_US_F_HIGH_UPPER_CEILING",
        "has_synoptic_tmax_remark": False,
        "synoptic_tmax_c": None,
        "upper_ceiling_cushion_f": 0.0,
    }
    if (
        str(spec.metric or "").upper() != "HIGH"
        or str(spec.unit or "").upper() != "F"
        or not valid_obs
        or running_ext_c is None
        or locked_bucket_idx is None
        or not (0 <= int(locked_bucket_idx) < len(spec.buckets))
    ):
        return out

    locked_bucket = spec.buckets[int(locked_bucket_idx)]
    # Exceeded-floor open upper-tail bucket ("X°F or higher"): intra-hour spikes stay strictly inside!
    if not math.isfinite(float(locked_bucket.high_bound)):
        out["reason"] = "EXCEEDED_FLOOR_OPEN_UPPER_TAIL_SAFE"
        return out

    peak_obs_list = [o for o in valid_obs if float(o.temp_c) >= float(running_ext_c) - 1e-6]
    peak_utc = max((o.utc_dt for o in peak_obs_list), default=valid_obs[-1].utc_dt)

    syn_max_vals: List[float] = []
    for o_syn in valid_obs:
        t_syn = getattr(o_syn, "utc_dt", None)
        if t_syn is None:
            continue
        dt_s = (t_syn - peak_utc).total_seconds()
        c6_max = getattr(o_syn, "rmk_6h_max_c", None)
        if c6_max is not None and 0.0 <= dt_s <= 21600.0:
            syn_max_vals.append(float(c6_max))
        c24_max = getattr(o_syn, "rmk_24h_max_c", None)
        if c24_max is not None and 0.0 <= dt_s <= 86400.0:
            syn_max_vals.append(float(c24_max))

    if syn_max_vals:
        syn_peak_c = max(syn_max_vals)
        out["has_synoptic_tmax_remark"] = True
        out["synoptic_tmax_c"] = round(syn_peak_c, 2)
        if celsius_to_market_int(syn_peak_c, "F") > float(locked_bucket.high_bound):
            out["veto"] = True
            out["reason"] = "SYNOPTIC_TMAX_EXCEEDED_LOCKED_BUCKET"
        else:
            out["reason"] = "SYNOPTIC_1XXXX_TMAX_CONFIRMED"
        return out

    cushion_f = float(
        EMPIRICAL_CLI_VS_METAR_UPPER_CUSHION_F_BY_ICAO.get(
            str(spec.icao or "").strip().upper(),
            DEFAULT_ROUTINE_METAR_UPPER_CEILING_CUSHION_F,
        )
    )
    cushion_c = cushion_f * 5.0 / 9.0
    out["upper_ceiling_cushion_f"] = round(cushion_f, 2)
    guarded_peak_int = celsius_to_market_int(float(running_ext_c) + cushion_c, "F")
    if guarded_peak_int > float(locked_bucket.high_bound):
        out["veto"] = True
        out["reason"] = "ROUTINE_METAR_NO_1XXXX_UPPER_CEILING_GUARD"
        return out
    if (not eval_past_obs_date) and float(cooling_cushion_c) < cushion_c:
        out["veto"] = True
        out["reason"] = "ROUTINE_METAR_INSUFFICIENT_COOLING_CUSHION"
        return out
    out["reason"] = "ROUTINE_METAR_UPPER_CEILING_CUSHION_CLEARED"
    return out


def parse_obs_date_from_event(title: str, desc: str, end_date_iso: str) -> Optional[date]:
    """Extracts the target local observation date from event description or title."""
    # Description pattern: "on 26 Oct '26" or "on 25 Oct '26"
    m_desc = re.search(r"\bon\s+(\d{1,2})\s+([A-Za-z]+)\s+'?(\d{2,4})\b", desc)
    if m_desc:
        day_v = int(m_desc.group(1))
        mon_v = _MONTH_MAP.get(m_desc.group(2).lower())
        yr_v = int(m_desc.group(3))
        if yr_v < 100:
            yr_v += 2000
        if mon_v:
            try:
                return date(yr_v, mon_v, day_v)
            except ValueError:
                pass

    # Title pattern: "on October 26?" or "on October 25, 2026?"
    ref_year = 2026
    if end_date_iso:
        try:
            ref_year = datetime.fromisoformat(end_date_iso.replace("Z", "+00:00")).year
        except Exception:
            pass
    m_title = re.search(r"\bon\s+([A-Za-z]+)\s+(\d{1,2})(?:,?\s*(\d{4}))?", title)
    if m_title:
        mon_v = _MONTH_MAP.get(m_title.group(1).lower())
        day_v = int(m_title.group(2))
        yr_v = int(m_title.group(3)) if m_title.group(3) else ref_year
        if mon_v:
            try:
                return date(yr_v, mon_v, day_v)
            except ValueError:
                pass
    return None


def parse_weather_event(
    ev: Dict[str, Any],
    allow_historical_same_station: bool = False,
    series_slug_hint: str = "",
) -> Optional[WeatherEventSpec]:
    """
    Converts a Polymarket Gamma event dict into a validated WeatherEventSpec.
    Live mode (`allow_historical_same_station=False`) strictly requires an explicit
    aviationweather.gov ICAO METAR oracle URL + SPECI rule in description.
    Backtest mode (`allow_historical_same_station=True`) also accepts pre-Oct-23
    markets at the exact same airport station (NOAA/Wunderground airport METAR feed).
    """
    title = str(ev.get("title") or "")
    tl = title.lower()
    if "highest temperature in" in tl:
        metric = "HIGH"
    elif "lowest temperature in" in tl:
        metric = "LOW"
    else:
        return None

    mkts = ev.get("markets") or []
    if len(mkts) < 4:
        return None

    series_arr = ev.get("series") or []
    s_slug = str(series_arr[0].get("slug") if series_arr else (ev.get("seriesSlug") or series_slug_hint or ""))
    desc = str(mkts[0].get("description") or ev.get("description") or "")

    icao: Optional[str] = None
    m_icao = _AWC_ICAO_RE.search(desc)
    if m_icao and "SPECI" in desc:
        icao = m_icao.group(1).upper()
    elif "weather.gov.hk" in desc.lower() and "hong kong observatory" in desc.lower():
        icao = "HKO"
    elif "routine (metar)" in desc.lower() or "speci" in desc.lower():
        m_par_live = _PAREN_ICAO_RE.search(desc)
        if m_par_live and m_par_live.group(1).upper() in STATION_CATALOG:
            icao = m_par_live.group(1).upper()
    elif allow_historical_same_station:
        m_noaa = _NOAA_ICAO_RE.search(desc)
        m_par = _PAREN_ICAO_RE.search(desc)
        if m_noaa and m_noaa.group(1).upper() in STATION_CATALOG:
            icao = m_noaa.group(1).upper()
        elif m_par and m_par.group(1).upper() in STATION_CATALOG:
            icao = m_par.group(1).upper()
        elif s_slug in _SERIES_TO_ICAO:
            icao = _SERIES_TO_ICAO[s_slug]

    if not icao or icao not in STATION_CATALOG:
        return None

    lat, lon, tz_name, city = STATION_CATALOG[icao]
    end_iso = str(ev.get("endDate") or mkts[0].get("endDate") or "")
    obs_date = parse_obs_date_from_event(title, desc, end_iso)
    if obs_date is None:
        return None

    if str(ev.get("umaResolutionStatus") or ev.get("uma_status") or "").strip().lower() == "disputed":
        return None
    fee_type = str(mkts[0].get("feeType") or "zero_fees")

    buckets: List[WeatherBucket] = []
    for m in mkts:
        mid_s = str(m.get("id") or "").strip()
        m_uma_st = str(m.get("umaResolutionStatus") or m.get("uma_status") or "").strip()
        if mid_s in FROZEN_DISPUTED_WEATHER_MARKET_IDS or m_uma_st.lower() == "disputed":
            continue
        lbl = str(m.get("groupItemTitle") or m.get("question") or "")
        parsed = parse_bucket_bounds(lbl)
        if not parsed:
            continue
        unit, lo, hi = parsed
        toks = m.get("clobTokenIds")
        if isinstance(toks, str):
            try:
                toks = json.loads(toks)
            except Exception:
                toks = []
        if not toks or len(toks) < 2:
            continue

        resolved_yes: Optional[int] = None
        if m.get("closed"):
            op = m.get("outcomePrices")
            if isinstance(op, str):
                try:
                    op = json.loads(op)
                except Exception:
                    op = None
            if isinstance(op, list) and len(op) >= 2:
                try:
                    if float(op[0]) >= 0.99:
                        resolved_yes = 1
                    elif float(op[1]) >= 0.99:
                        resolved_yes = 0
                except Exception:
                    pass

        m_fee_sched = m.get("feeSchedule") if isinstance(m.get("feeSchedule"), dict) else {}
        fees_enabled = bool(m.get("feesEnabled", False))
        raw_rate = float(m_fee_sched.get("rate") or 0.0)
        b_fee_rate = raw_rate if (fees_enabled and raw_rate > 0.0) else 0.0
        b_fee_exp = float(m_fee_sched.get("exponent") or 1.0)
        raw_nr = m.get("negRisk") if m.get("negRisk") is not None else ev.get("negRisk")
        b_neg_risk = bool(raw_nr) if raw_nr is not None else None
        qid_raw = str(m.get("questionID") or "").strip()
        b_q_idx: Optional[int] = None
        if qid_raw.startswith("0x") and len(qid_raw) == 66:
            try:
                b_q_idx = int(qid_raw[-2:], 16)
            except ValueError:
                b_q_idx = None

        buckets.append(
            WeatherBucket(
                market_id=str(m.get("id") or ""),
                condition_id=str(m.get("conditionId") or ""),
                label=lbl,
                question=str(m.get("question") or lbl),
                yes_token=str(toks[0]),
                no_token=str(toks[1]),
                unit=unit,
                low_bound=lo,
                high_bound=hi,
                outcome_yes_resolved=resolved_yes,
                fee_rate=b_fee_rate,
                fee_exponent=b_fee_exp,
                neg_risk=b_neg_risk,
                rewards_min_size=float(m.get("rewardsMinSize") or 0.0),
                rewards_max_spread=float(m.get("rewardsMaxSpread") or 0.0),
                question_index=b_q_idx,
                uma_resolution_status=m_uma_st,
                is_disputed=(m_uma_st.lower() == "disputed" or mid_s in FROZEN_DISPUTED_WEATHER_MARKET_IDS),
            )
        )

    if len(buckets) < 4:
        return None
    buckets.sort(key=lambda b: (b.low_bound, b.high_bound))
    if any(b.fee_rate > 0.0 for b in buckets):
        fee_type = "fees_enabled"
    return WeatherEventSpec(
        event_id=str(ev.get("id") or ""),
        slug=str(ev.get("slug") or ""),
        series_slug=s_slug,
        title=title,
        icao=icao,
        city=city,
        lat=lat,
        lon=lon,
        tz_name=tz_name,
        obs_date=obs_date,
        metric=metric,
        unit=buckets[0].unit,
        fee_type=fee_type,
        end_date_iso=end_iso,
        buckets=buckets,
    )


def parse_hko_csv_observations(
    raw_1min_csv: str,
    raw_maxmin_csv: str,
    obs_date: date,
    tz_name: str = "Asia/Hong_Kong",
) -> List[MetarObservation]:
    """
    Parses Hong Kong Observatory (`HKO`) official 1-minute tenths-of-°C live air temperature
    and midnight-to-now Absolute Daily Max/Min CSV feeds (`HK Observatory` station, NOT Chek Lap Kok airport).
    """
    tz = ZoneInfo(tz_name)
    local_start = datetime(obs_date.year, obs_date.month, obs_date.day, 0, 0, tzinfo=tz)
    cur_c: Optional[float] = None
    cur_dt_loc: Optional[datetime] = None
    max_c: Optional[float] = None
    min_c: Optional[float] = None

    for ln in (raw_1min_csv or "").splitlines():
        parts = [p.strip() for p in ln.split(",")]
        if len(parts) >= 3 and parts[1] in ("HK Observatory", "Hong Kong Observatory") and len(parts[0]) >= 12 and parts[0][:12].isdigit():
            try:
                dt_l = datetime.strptime(parts[0][:12], "%Y%m%d%H%M").replace(tzinfo=tz)
                if dt_l.date() == obs_date:
                    cur_c = float(parts[2])
                    cur_dt_loc = dt_l
            except ValueError:
                pass

    for ln in (raw_maxmin_csv or "").splitlines():
        parts = [p.strip() for p in ln.split(",")]
        if len(parts) >= 4 and parts[1] in ("HK Observatory", "Hong Kong Observatory") and len(parts[0]) >= 12 and parts[0][:12].isdigit():
            try:
                dt_l = datetime.strptime(parts[0][:12], "%Y%m%d%H%M").replace(tzinfo=tz)
                if dt_l.date() == obs_date:
                    if parts[2] and parts[2].upper() != "N/A":
                        max_c = float(parts[2])
                    if parts[3] and parts[3].upper() != "N/A":
                        min_c = float(parts[3])
                    if cur_dt_loc is None:
                        cur_dt_loc = dt_l
            except ValueError:
                pass

    if cur_dt_loc is None:
        return []
    out: List[MetarObservation] = []
    # Stamp midnight-since-start min/max near start of local day so they anchor exact `running_ext_c`
    # without distorting the recent 3.5h real-time NWP bias window!
    if min_c is not None:
        dt_min = min(cur_dt_loc, local_start + timedelta(minutes=1))
        out.append(MetarObservation("HKO", dt_min.astimezone(timezone.utc), dt_min, min_c, True, f"HKO_MIN {min_c:.1f}C"))
    if max_c is not None:
        dt_max = min(cur_dt_loc, local_start + timedelta(minutes=2))
        out.append(MetarObservation("HKO", dt_max.astimezone(timezone.utc), dt_max, max_c, True, f"HKO_MAX {max_c:.1f}C"))
    eff_cur = cur_c if cur_c is not None else (max_c if max_c is not None else min_c)
    if eff_cur is not None:
        out.append(MetarObservation("HKO", cur_dt_loc.astimezone(timezone.utc), cur_dt_loc, eff_cur, True, f"HKO_1M {eff_cur:.1f}C"))
    out.sort(key=lambda o: o.utc_dt)
    return out


def fetch_hko_observations_sync(
    obs_date: date,
    tz_name: str = "Asia/Hong_Kong",
    timeout: float = 7.0,
) -> List[MetarObservation]:
    """Fetches official Hong Kong Observatory (`HKO`) 1-min and midnight max/min observations."""
    raw_1m = ""
    raw_mm = ""
    hdrs = {"User-Agent": "DominusWeatherEngine/1.0"}
    try:
        raw_1m = urllib.request.urlopen(urllib.request.Request(HKO_1MIN_CSV_URL, headers=hdrs), timeout=timeout).read().decode("utf-8-sig", errors="ignore")
    except Exception as exc:
        logger.debug(f"HKO 1min CSV notice: {exc}")
    try:
        raw_mm = urllib.request.urlopen(urllib.request.Request(HKO_MAXMIN_CSV_URL, headers=hdrs), timeout=timeout).read().decode("utf-8-sig", errors="ignore")
    except Exception as exc:
        logger.debug(f"HKO maxmin CSV notice: {exc}")
    parsed = parse_hko_csv_observations(raw_1m, raw_mm, obs_date, tz_name)
    if parsed:
        return parsed
    try:
        data = json.loads(urllib.request.urlopen(urllib.request.Request(HKO_RHRREAD_URL, headers=hdrs), timeout=timeout).read().decode("utf-8"))
        t_blk = data.get("temperature") or {}
        rec_iso = str(t_blk.get("recordTime") or "")
        dt_l = datetime.fromisoformat(rec_iso).astimezone(ZoneInfo(tz_name)) if rec_iso else datetime.now(ZoneInfo(tz_name))
        if dt_l.date() == obs_date:
            for item in t_blk.get("data") or []:
                if "Observatory" in str(item.get("place") or ""):
                    v = float(item["value"])
                    return [MetarObservation("HKO", dt_l.astimezone(timezone.utc), dt_l, v, False, f"HKO_RHR {v:.1f}C")]
    except Exception:
        pass
    return []


def fetch_metar_observations_sync(
    icao: str,
    obs_date: date,
    tz_name: str,
    timeout: float = 8.0,
) -> List[MetarObservation]:
    """
    Fetches routine METAR observations for (icao, obs_date) in station local time.
    Uses exact Polymarket AWC endpoint for recent dates (<= 13 days) and falls back
    seamlessly to Iowa Environmental Mesonet (IEM ASOS) raw METAR archive for older dates.
    """
    if icao.upper() == "HKO":
        return fetch_hko_observations_sync(obs_date, tz_name, timeout=timeout)
    tz = ZoneInfo(tz_name)
    local_start = datetime(obs_date.year, obs_date.month, obs_date.day, 0, 0, tzinfo=tz)
    local_end = local_start + timedelta(days=1)
    utc_end_query = local_end.astimezone(timezone.utc) + timedelta(hours=3)
    now_utc = datetime.now(timezone.utc)
    query_anchor = min(now_utc, utc_end_query)

    age_days = (now_utc - local_start.astimezone(timezone.utc)).total_seconds() / 86400.0
    obs_by_ts: Dict[int, MetarObservation] = {}

    def _merge_metar(parsed_obs: MetarObservation) -> None:
        ts_k = int(parsed_obs.utc_dt.timestamp())
        prev = obs_by_ts.get(ts_k)
        if (
            prev is None
            or parsed_obs.is_corrected
            or (not prev.is_corrected and (parsed_obs.has_t_remark or not prev.has_t_remark))
        ):
            obs_by_ts[ts_k] = parsed_obs

    if age_days <= 13.5:
        iso_q = query_anchor.strftime("%Y-%m-%dT%H:%M:%SZ")
        url = f"{AWC_METAR_URL}?ids={icao.upper()}&format=raw&date={iso_q}&hours=36"
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "DominusWeatherEngine/1.0"})
            raw_text = urllib.request.urlopen(req, timeout=timeout).read().decode("utf-8", errors="ignore")
            # AWC emits newest lines first; iterate oldest -> newest so COR amendments supersede originals (`M-02`)
            for line in reversed(raw_text.splitlines()):
                parsed = parse_metar_line(line, icao, query_anchor, tz_name)
                if parsed and parsed.local_dt.date() == obs_date:
                    _merge_metar(parsed)
        except Exception as exc:
            logger.debug(f"AWC METAR fetch fallback for {icao} {obs_date}: {exc}")

    if not obs_by_ts:
        # Fallback to IEM ASOS historical raw METAR archive
        u_start = local_start.astimezone(timezone.utc) - timedelta(hours=2)
        u_end = local_end.astimezone(timezone.utc) + timedelta(hours=2)
        st_param = icao.upper()[1:] if (len(icao) == 4 and icao.upper().startswith("K")) else icao.upper()
        params = urllib.parse.urlencode({
            "station": st_param,
            "data": "metar",
            "year1": u_start.year, "month1": u_start.month, "day1": u_start.day,
            "year2": u_end.year, "month2": u_end.month, "day2": u_end.day,
            "tz": "Etc/UTC",
            "format": "onlycomma",
            "latlon": "no", "elev": "no",
            "missing": "M", "trace": "T", "direct": "no",
            "report_type": ["3", "4"],
        }, doseq=True)
        try:
            req = urllib.request.Request(f"{IEM_ASOS_URL}?{params}", headers={"User-Agent": "DominusWeatherEngine/1.0"})
            csv_txt = urllib.request.urlopen(req, timeout=timeout + 4.0).read().decode("utf-8", errors="ignore")
            for row in csv_txt.splitlines()[1:]:
                parts = row.split(",", 2)
                if len(parts) < 3:
                    continue
                try:
                    dt_utc = datetime.strptime(parts[1].strip(), "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
                except ValueError:
                    continue
                parsed = parse_metar_line(parts[2], icao, dt_utc, tz_name, explicit_utc_dt=dt_utc)
                if parsed and parsed.local_dt.date() == obs_date:
                    _merge_metar(parsed)
        except Exception as exc:
            logger.debug(f"IEM METAR archive fetch error for {icao} {obs_date}: {exc}")

    return sorted(obs_by_ts.values(), key=lambda o: o.utc_dt)


def compute_weather_probabilities(
    spec: WeatherEventSpec,
    eval_utc: datetime,
    metars_so_far: List[MetarObservation],
    ensemble_hourly_c: Dict[int, List[float]],
    forecast_sigma_base_c: float = 1.15,
    bias_decay_tau_hr: float = 6.0,
    taf_extreme_c: Optional[float] = None,
) -> Dict[str, Any]:
    """
    Computes strictly causal (as-of `eval_utc`) bucket probabilities and physical solar-lock signals:
      - `metars_so_far`: strictly filtered to `o.utc_dt <= eval_utc` on `spec.obs_date`.
      - `ensemble_hourly_c`: mapping of `unix_hour_ts -> [member_1_temp_c, ..., member_M_temp_c]`
        covering `spec.obs_date` in the station's local timezone.
    Returns dict with per-bucket probabilities, lock metrics, and model diagnostics.
    """
    tz = ZoneInfo(spec.tz_name)
    eval_local = eval_utc.astimezone(tz)
    local_day_start = datetime(spec.obs_date.year, spec.obs_date.month, spec.obs_date.day, 0, 0, tzinfo=tz)
    local_day_end = local_day_start + timedelta(days=1)

    valid_obs = [o for o in metars_so_far if o.utc_dt <= eval_utc and o.local_dt.date() == spec.obs_date]
    has_obs = len(valid_obs) > 0
    latest_obs = valid_obs[-1] if has_obs else None
    has_corrected_obs = any(bool(getattr(o, "is_corrected", False)) for o in valid_obs)
    has_maintenance_obs = any(bool(getattr(o, "has_maintenance_indicator", False)) for o in valid_obs)
    has_oracle_contradiction = has_metar_oracle_contradiction(valid_obs)

    synoptic_6h_max_c: Optional[float] = None
    synoptic_6h_min_c: Optional[float] = None
    if has_obs:
        running_ext_c = (
            max(float(o.temp_c) for o in valid_obs)
            if spec.metric == "HIGH"
            else min(float(o.temp_c) for o in valid_obs)
        )
        running_ext_has_t_remark = any(
            bool(o.has_t_remark)
            for o in valid_obs
            if abs(float(o.temp_c) - float(running_ext_c)) <= 1e-9
        )
        for o_ext in valid_obs:
            syn_win_start_local = (o_ext.utc_dt - timedelta(hours=6)).astimezone(tz)
            if syn_win_start_local.date() == spec.obs_date and o_ext.local_dt.date() == spec.obs_date:
                if o_ext.rmk_6h_max_c is not None:
                    synoptic_6h_max_c = (
                        float(o_ext.rmk_6h_max_c)
                        if synoptic_6h_max_c is None
                        else max(synoptic_6h_max_c, float(o_ext.rmk_6h_max_c))
                    )
                if o_ext.rmk_6h_min_c is not None:
                    synoptic_6h_min_c = (
                        float(o_ext.rmk_6h_min_c)
                        if synoptic_6h_min_c is None
                        else min(synoptic_6h_min_c, float(o_ext.rmk_6h_min_c))
                    )
        running_ext_int = celsius_to_market_int(running_ext_c, spec.unit)
        rounding_cushion_c = 0.0 if running_ext_has_t_remark else UNVERIFIED_T_GROUP_ROUNDING_CUSHION_C
    else:
        running_ext_c = None
        running_ext_int = None
        running_ext_has_t_remark = False
        rounding_cushion_c = UNVERIFIED_T_GROUP_ROUNDING_CUSHION_C

    # Compute real-time MOS / station runway persistence bias from recent METARs vs ensemble mean
    # Guard against transient convective rain-shower cold pools (e.g. KMIA midday RA/CB cooling runway by -2.3°C)
    bias_c = 0.0
    eff_bias_tau_hr = bias_decay_tau_hr
    recent_convective = False
    convective_cold_pool = False
    if latest_obs is not None:
        recent_window = [o for o in valid_obs if (eval_utc - o.utc_dt).total_seconds() <= 12600.0][-3:]
        recent_convective = any(
            o.has_convective_precip for o in valid_obs if (eval_utc - o.utc_dt).total_seconds() <= 7200.0
        )
        local_hr_now = eval_local.hour + eval_local.minute / 60.0
        sudden_daytime_drop = (
            spec.metric == "HIGH"
            and 9.0 <= local_hr_now <= 16.25
            and running_ext_c is not None
            and (running_ext_c - latest_obs.temp_c) >= 1.2
        )
        if ensemble_hourly_c and recent_window:
            obs_biases: List[float] = []
            for o_rec in recent_window:
                nearest_hr = int(round(o_rec.utc_dt.timestamp() / 3600.0) * 3600)
                ref_members = ensemble_hourly_c.get(nearest_hr)
                if ref_members:
                    ens_mean_hr = sum(ref_members) / len(ref_members)
                    obs_biases.append(o_rec.temp_c - ens_mean_hr)
            if obs_biases:
                obs_biases.sort()
                if len(obs_biases) == 3:
                    raw_bias = obs_biases[1]  # Median / trimmed mean of last 3 routine METARs
                else:
                    raw_bias = sum(obs_biases) / len(obs_biases)
                # Clear-sky systematic NWP airport bias rarely exceeds +/-1.5°C; larger swings are mesoscale
                bias_c = max(-1.5, min(1.5, raw_bias))
                if spec.metric == "HIGH" and raw_bias < -0.35 and (recent_convective or sudden_daytime_drop):
                    convective_cold_pool = True
                    # Do NOT extrapolate transient rain-cooled runway air across the rest of the sunny afternoon!
                    bias_c = max(-0.45, raw_bias * 0.20)
                    eff_bias_tau_hr = min(bias_decay_tau_hr, 1.2)
        elif recent_convective or sudden_daytime_drop:
            convective_cold_pool = spec.metric == "HIGH"

    # Build remaining hourly timestamps on `obs_date` strictly after `eval_utc`
    rem_hour_ts: List[int] = []
    cur_dt = max(local_day_start, eval_local.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1))
    while cur_dt < local_day_end:
        rem_hour_ts.append(int(cur_dt.astimezone(timezone.utc).timestamp()))
        cur_dt += timedelta(hours=1)
    if eval_local < local_day_end and not rem_hour_ts:
        # Between 23:00:00 and 23:59:59 local time: routine 23:53-23:59 METAR can still print (`H-02`)!
        rem_hour_ts.append(int(local_day_end.astimezone(timezone.utc).timestamp()))

    # Determine number of ensemble trajectories (or synthesize Gaussian trajectories around mean if 1-3 deterministic models)
    sample_counts = [len(ensemble_hourly_c[t]) for t in rem_hour_ts if t in ensemble_hourly_c and ensemble_hourly_c[t]]
    if not sample_counts and ensemble_hourly_c:
        sample_counts = [len(v) for v in ensemble_hourly_c.values() if v]
    n_raw = min(sample_counts) if sample_counts else 0

    # Construct N=13-quadrature x M-member calibrated Ensemble trajectories over remaining hours
    z_grid = [-2.1, -1.5, -1.1, -0.75, -0.45, -0.2, 0.0, 0.2, 0.45, 0.75, 1.1, 1.5, 2.1]
    bucket_weights = [0.0 for _ in spec.buckets]
    total_weight = 0.0
    member_extremes: List[float] = []

    rem_hours_count = len(rem_hour_ts)
    if eval_local >= local_day_end and running_ext_int is not None:
        # Observation day has physically ended in local station time!
        for idx, b in enumerate(spec.buckets):
            bucket_weights[idx] = 1.0 if b.contains_rounded(running_ext_int) else 0.0
        total_weight = 1.0
    elif n_raw > 0 and rem_hours_count > 0:
        # Residual sub-grid / urban runway representation uncertainty (shrinks when few hours remain)
        sigma_resid = forecast_sigma_base_c * min(1.0, math.sqrt(max(1.0, rem_hours_count) / 10.0))
        if n_raw >= 15:
            # Multi-member ensemble already captures synoptic spread; add modest runway microclimate kernel
            sigma_kernel = max(0.45, 0.55 * sigma_resid)
        else:
            # 1-3 deterministic models (e.g., historical archive or partial fallback): use full forecast error kernel
            sigma_kernel = max(0.75, sigma_resid)
        if convective_cold_pool:
            # Post-shower solar recovery vs lingering outflow cloud cover increases afternoon peak spread
            sigma_kernel *= 1.45

        for m_idx in range(n_raw):
            # Future extreme for member m_idx with bias decay
            base_future_vals: List[float] = []
            for h_ts in rem_hour_ts:
                vals = ensemble_hourly_c.get(h_ts)
                if not vals:
                    continue
                v = vals[min(m_idx, len(vals) - 1)]
                dt_hr = max(0.0, (h_ts - eval_utc.timestamp()) / 3600.0)
                decayed_bias = bias_c * math.exp(-dt_hr / max(0.5, eff_bias_tau_hr))
                base_future_vals.append(v + decayed_bias)

            if not base_future_vals:
                continue
            fut_ext_base = max(base_future_vals) if spec.metric == "HIGH" else min(base_future_vals)
            if taf_extreme_c is not None and math.isfinite(float(taf_extreme_c)):
                # Blend official human-forecaster Airport TAF TX/TN group as a 15% physical runway prior (`Gemini #11`)
                fut_ext_base = 0.85 * fut_ext_base + 0.15 * float(taf_extreme_c)
            member_extremes.append(fut_ext_base)

            for z in z_grid:
                w = math.exp(-0.5 * z * z)
                sim_fut_c = fut_ext_base + z * sigma_kernel
                if running_ext_c is not None:
                    final_c = max(running_ext_c, sim_fut_c) if spec.metric == "HIGH" else min(running_ext_c, sim_fut_c)
                else:
                    final_c = sim_fut_c
                final_int = celsius_to_market_int(final_c, spec.unit)
                for b_idx, b in enumerate(spec.buckets):
                    if b.contains_rounded(final_int):
                        bucket_weights[b_idx] += w
                        break
                total_weight += w

    peak_iqr_c = 0.0
    if len(member_extremes) >= 4:
        s_ext = sorted(member_extremes)
        q25 = s_ext[int(0.25 * (len(s_ext) - 1))]
        q75 = s_ext[int(0.75 * (len(s_ext) - 1))]
        peak_iqr_c = max(0.0, q75 - q25)

    if total_weight <= 0.0:
        probs = [1.0 / len(spec.buckets) for _ in spec.buckets]
    else:
        probs = [max(0.001, min(0.998, w / total_weight)) for w in bucket_weights]
        s_p = sum(probs)
        probs = [p / s_p for p in probs]

    # Check W1_SOLAR_PEAK_LOCK qualification
    is_solar_lock_window = False
    cooling_cushion_c = 0.0
    locked_bucket_idx: Optional[int] = None
    p_locked_bucket = 0.0
    upper_ceiling_guard: Dict[str, Any] = {
        "veto": False,
        "reason": "NO_OBS",
        "has_synoptic_tmax_remark": False,
        "synoptic_tmax_c": None,
        "upper_ceiling_cushion_f": 0.0,
    }

    if has_obs and latest_obs is not None and running_ext_c is not None and running_ext_int is not None:
        local_hr_float = eval_local.hour + eval_local.minute / 60.0
        for idx, b in enumerate(spec.buckets):
            if b.contains_rounded(running_ext_int):
                locked_bucket_idx = idx
                p_locked_bucket = probs[idx]
                break

        if spec.metric == "HIGH":
            cooling_cushion_c = running_ext_c - latest_obs.temp_c
            # Post-afternoon solar peak: local time >= 15:45 on clear days, or >= 17:30 if convective rain cooled runway!
            min_lock_hr = 17.50 if (recent_convective or convective_cold_pool) else 15.75
            past_peak = (eval_local.date() > spec.obs_date) or (
                eval_local.date() == spec.obs_date and local_hr_float >= min_lock_hr
            )
            if past_peak and (eval_local.date() > spec.obs_date or cooling_cushion_c >= 0.8) and p_locked_bucket >= 0.88:
                is_solar_lock_window = True
            # PCL-155 (Colab NB05): Enforce +3.0°F routine-METAR upper-ceiling guard when
            # 6-hour 1xxxx / 24-hour 4xxxx synoptic T-max group is absent (open upper-tail
            # exceeded-floor locks remain untouched).
            upper_ceiling_guard = evaluate_routine_metar_upper_ceiling_guard(
                spec,
                valid_obs,
                running_ext_c,
                locked_bucket_idx,
                cooling_cushion_c=cooling_cushion_c,
                eval_past_obs_date=(eval_local.date() > spec.obs_date),
            )
            if upper_ceiling_guard.get("veto"):
                is_solar_lock_window = False
        else:
            # LOW temperature market:
            #   (a) Late-night lock (`>= 22:30` local) with `>= 1.0°C` warming cushion (`p_locked >= 0.90`), OR
            #   (b) Post-sunrise morning trough lock (`09:30 <= local_hr < 22:30`) with `>= 2.5°C` warming cushion,
            #       `p_locked >= 0.93`, AND strict NWP evening cold-front veto (`min(member_extremes) >= running_ext_c + 2.0°C`).
            warming_cushion_c = latest_obs.temp_c - running_ext_c
            cooling_cushion_c = warming_cushion_c
            past_trough_late = (eval_local.date() > spec.obs_date) or (
                eval_local.date() == spec.obs_date and local_hr_float >= 22.5
            )
            morning_trough_safe = (
                eval_local.date() == spec.obs_date
                and 9.50 <= local_hr_float < 22.5
                and warming_cushion_c >= 2.5
                and n_raw >= 15
                and bool(member_extremes)
                and min(member_extremes) >= (running_ext_c + 2.0)
                and p_locked_bucket >= 0.93
            )
            if (
                (
                    past_trough_late
                    and p_locked_bucket >= 0.90
                    and (eval_local.date() > spec.obs_date or warming_cushion_c >= 1.0)
                )
                or morning_trough_safe
            ):
                is_solar_lock_window = True
        if not running_ext_has_t_remark and locked_bucket_idx is not None:
            # D-006 Strict: When 8-digit tenth-degree T-group remark is absent, require both ends
            # of the conservative ±0.55°C rounding interval to resolve inside the locked bucket.
            b_chk = spec.buckets[locked_bucket_idx]
            lo_int = celsius_to_market_int(float(running_ext_c) - UNVERIFIED_T_GROUP_ROUNDING_CUSHION_C, spec.unit)
            hi_int = celsius_to_market_int(float(running_ext_c) + UNVERIFIED_T_GROUP_ROUNDING_CUSHION_C, spec.unit)
            if not (b_chk.contains_rounded(lo_int) and b_chk.contains_rounded(hi_int)):
                is_solar_lock_window = False
        if (
            locked_bucket_idx is not None
            and 0 <= locked_bucket_idx < len(spec.buckets)
            and spec.buckets[locked_bucket_idx].is_d001_excluded()
        ):
            is_solar_lock_window = False
        if has_corrected_obs or has_oracle_contradiction or has_maintenance_obs:
            is_solar_lock_window = False

    return {
        "probs": probs,
        "has_obs": has_obs,
        "obs_count": len(valid_obs),
        "has_corrected_obs": has_corrected_obs,
        "has_maintenance_obs": has_maintenance_obs,
        "has_oracle_contradiction": has_oracle_contradiction,
        "latest_temp_c": latest_obs.temp_c if latest_obs else None,
        "running_ext_c": running_ext_c,
        "running_ext_int": running_ext_int,
        "running_ext_has_t_remark": running_ext_has_t_remark,
        "rounding_cushion_c": rounding_cushion_c,
        "synoptic_6h_max_c": round(synoptic_6h_max_c, 2) if synoptic_6h_max_c is not None else None,
        "synoptic_6h_min_c": round(synoptic_6h_min_c, 2) if synoptic_6h_min_c is not None else None,
        "bias_c": round(bias_c, 3),
        "convective_cold_pool": convective_cold_pool,
        "ensemble_member_count": n_raw,
        "peak_iqr_c": round(peak_iqr_c, 3),
        "rem_hours_count": rem_hours_count,
        "is_solar_lock": is_solar_lock_window,
        "cooling_cushion_c": round(cooling_cushion_c, 2),
        "locked_bucket_idx": locked_bucket_idx,
        "p_locked_bucket": round(p_locked_bucket, 4),
        "has_synoptic_tmax_remark": bool(upper_ceiling_guard.get("has_synoptic_tmax_remark", False)),
        "upper_ceiling_cushion_f": float(upper_ceiling_guard.get("upper_ceiling_cushion_f", 0.0)),
        "upper_ceiling_guard_veto": bool(upper_ceiling_guard.get("veto", False)),
        "upper_ceiling_guard_reason": str(upper_ceiling_guard.get("reason", "")),
    }


def fetch_live_ensemble_hourly_sync(lat: float, lon: float, timeout: float = 8.0) -> Dict[int, List[float]]:
    """
    Fetches live 71-member NWP ensemble hourly temperatures (ICON 40m + GFS 31m)
    plus deterministic ECMWF IFS 0.25° from Open-Meteo in UTC unix seconds.
    """
    hourly_members: Dict[int, List[float]] = {}
    ens_url = (
        f"{OPEN_METEO_ENSEMBLE_URL}?latitude={lat:.4f}&longitude={lon:.4f}"
        f"&hourly=temperature_2m&models=icon_seamless,gfs_seamless&past_days=1&forecast_days=3&timeformat=unixtime"
    )
    for attempt in range(2):
        try:
            req = urllib.request.Request(ens_url, headers={"User-Agent": "DominusWeatherEngine/1.0"})
            data = json.loads(urllib.request.urlopen(req, timeout=timeout).read().decode("utf-8"))
            hourly = data.get("hourly") or {}
            times = hourly.get("time") or []
            raw_keys = sorted(k for k in hourly.keys() if k.startswith("temperature_2m"))
            # Keep deterministic member alignment across all hours (`M-02`: never shift member indices on single-hour None)
            aligned_series: List[List[float]] = []
            for k in raw_keys:
                arr = hourly.get(k) or []
                if len(arr) < len(times):
                    continue
                filled: List[float] = []
                last_v: Optional[float] = None
                missing_n = 0
                for raw_v in arr[: len(times)]:
                    if raw_v is not None:
                        last_v = float(raw_v)
                        filled.append(last_v)
                    elif last_v is not None:
                        missing_n += 1
                        filled.append(last_v)
                    else:
                        missing_n = len(times)
                        break
                if len(filled) == len(times) and missing_n <= max(2, len(times) // 10):
                    aligned_series.append(filled)
            for idx, ts in enumerate(times):
                vals = [series[idx] for series in aligned_series]
                if vals:
                    hourly_members[int(ts)] = vals
            if hourly_members:
                break
        except Exception as exc:
            if attempt == 0:
                time.sleep(0.45)
            else:
                logger.debug(f"Open-Meteo ensemble fetch notice ({lat},{lon}): {exc}")

    # Augment with deterministic ECMWF IFS 0.25° (upweighted x5 for skill superiority)
    ec_url = (
        f"{OPEN_METEO_FORECAST_URL}?latitude={lat:.4f}&longitude={lon:.4f}"
        f"&hourly=temperature_2m&models=ecmwf_ifs025&past_days=1&forecast_days=3&timeformat=unixtime"
    )
    try:
        req = urllib.request.Request(ec_url, headers={"User-Agent": "DominusWeatherEngine/1.0"})
        ec_data = json.loads(urllib.request.urlopen(req, timeout=timeout).read().decode("utf-8"))
        ec_h = ec_data.get("hourly") or {}
        ec_times = ec_h.get("time") or []
        ec_vals = ec_h.get("temperature_2m") or ec_h.get("temperature_2m_ecmwf_ifs025") or []
        for idx, ts in enumerate(ec_times):
            if idx < len(ec_vals) and ec_vals[idx] is not None:
                v = float(ec_vals[idx])
                hourly_members.setdefault(int(ts), []).extend([v] * 8)
    except Exception:
        pass

    return hourly_members


def fetch_historical_nwp_hourly_sync(
    lat: float,
    lon: float,
    start_date: date,
    end_date: date,
    timeout: float = 10.0,
) -> Dict[int, List[float]]:
    """
    Fetches archived historical point-in-time NWP forecasts (ECMWF IFS 0.25°, GFS, ICON)
    from Open-Meteo Historical Forecast Archive for leak-free backtesting.
    """
    url = (
        f"{OPEN_METEO_HIST_FORECAST_URL}?latitude={lat:.4f}&longitude={lon:.4f}"
        f"&start_date={start_date.isoformat()}&end_date={end_date.isoformat()}"
        f"&hourly=temperature_2m&models=ecmwf_ifs025,gfs_seamless,icon_seamless&timeformat=unixtime"
    )
    req = urllib.request.Request(url, headers={"User-Agent": "DominusWeatherEngine/1.0"})
    data = json.loads(urllib.request.urlopen(req, timeout=timeout).read().decode("utf-8"))
    hourly = data.get("hourly") or {}
    times = hourly.get("time") or []
    m_keys = sorted(k for k in hourly.keys() if k.startswith("temperature_2m"))
    out: Dict[int, List[float]] = {}
    for idx, ts in enumerate(times):
        vals: List[float] = []
        for k in m_keys:
            arr = hourly[k]
            if idx < len(arr) and arr[idx] is not None:
                v = float(arr[idx])
                # Weight ECMWF 2x relative to GFS and ICON
                if "ecmwf" in k:
                    vals.extend([v, v])
                else:
                    vals.append(v)
        if vals:
            out[int(ts)] = vals
    return out


_TAF_TEMP_RE = re.compile(r"\bT([XN])(M?\d{2})/(\d{2})(\d{2})Z\b")
AWC_TAF_URL = "https://aviationweather.gov/api/data/taf"

# Empirical ICAO routine hourly METAR release minute past the hour (US ASOS :51-:54, ICAO Europe/Asia :00/:20/:50)
STATION_ROUTINE_RELEASE_MIN: Dict[str, Tuple[int, ...]] = {
    "KLGA": (51,), "KORD": (51,), "KATL": (52,), "KDAL": (53,), "KHOU": (53,),
    "KMIA": (53,), "KSEA": (53,), "KSFO": (56,), "KDEN": (53,), "KAUS": (53,), "KLAX": (53,), "CYYZ": (0,),
    "EGLC": (20, 50), "LFPB": (0, 30), "EDDM": (20, 50), "LIMC": (20, 50), "EFHK": (20, 50),
    "RJTT": (0, 30), "RKSI": (0, 30), "RKPK": (0,), "ZSPD": (0,), "ZGSZ": (0,),
    "RPLL": (0,), "LTAC": (20, 50), "SAEZ": (0,), "NZWN": (0, 30), "MMMX": (45,),
    "FACT": (0, 30), "EHAM": (25, 55), "MPMG": (0,), "LTFM": (20, 50), "SBGR": (0,),
    "OPKC": (0, 30), "VILK": (0, 30), "OEJN": (0,), "LLBG": (20, 50),
}


def compute_adaptive_metar_poll_ttl(
    icao: str,
    metars_so_far: Optional[List[MetarObservation]] = None,
    now_utc: Optional[datetime] = None,
) -> float:
    """
    Station-release-minute synchronized METAR polling cadence (`Gemini #11`):
    Returns `10.0s` inside `[release_min - 1, release_min + 4]` (capturing new hourly METARs within
    seconds of AWC publication!) and `300.0s` during quiet mid-hour windows.
    """
    if icao.upper() == "HKO":
        return 45.0
    dt = now_utc or datetime.now(timezone.utc)
    cur_min = dt.minute + dt.second / 60.0
    release_mins: List[int] = list(STATION_ROUTINE_RELEASE_MIN.get(icao.upper(), ()))
    if metars_so_far:
        recent_mins = sorted({o.utc_dt.minute for o in metars_so_far[-4:]})
        for rm in recent_mins:
            if rm not in release_mins:
                release_mins.append(rm)
    if not release_mins:
        release_mins = [0, 51, 53]
    for r_min in release_mins:
        # Circular 60-minute distance from `r_min`: check `delta in [-1.0, +4.5]`
        delta = (cur_min - float(r_min) + 30.0) % 60.0 - 30.0
        if -1.0 <= delta <= 4.5:
            return 10.0
    return 300.0


def is_in_noaa_tgftp_release_or_synoptic_window(
    icao: str = "",
    metars_so_far: Optional[Sequence[MetarObservation]] = None,
    now_utc: Optional[datetime] = None,
) -> bool:
    """
    Returns True during:
      1. Direct NOAA TGFTP exact-minute routine ASOS/METAR push window (`:50..:57` past the hour),
      2. `00Z/06Z/12Z/18Z` 6-hour synoptic `T`-group max/min (`1snTTT`/`2snTTT`) release windows
         (`:50..:59` of `23Z/05Z/11Z/17Z` and `:00..:08` of `00Z/06Z/12Z/18Z`), OR
      3. Station-specific empirical `[release_min - 1.0, release_min + 4.5]` window.
    """
    dt = now_utc or datetime.now(timezone.utc)
    if 50 <= dt.minute <= 57:
        return True
    if (dt.hour in (23, 5, 11, 17) and dt.minute >= 50) or (dt.hour in (0, 6, 12, 18) and dt.minute <= 8):
        return True
    cur_min = dt.minute + dt.second / 60.0
    icao_u = str(icao or "").strip().upper()
    release_mins: List[int] = list(STATION_ROUTINE_RELEASE_MIN.get(icao_u, ()))
    if metars_so_far:
        for rm in sorted({o.utc_dt.minute for o in list(metars_so_far)[-4:]}):
            if rm not in release_mins:
                release_mins.append(rm)
    for r_min in release_mins:
        delta = (cur_min - float(r_min) + 30.0) % 60.0 - 30.0
        if -1.0 <= delta <= 4.5:
            return True
    return False


def compute_adaptive_noaa_tgftp_poll_ttl(
    icao: str,
    metars_so_far: Optional[Sequence[MetarObservation]] = None,
    now_utc: Optional[datetime] = None,
) -> float:
    """
    Adaptive polling cadence for lightweight (`< 1 KB`/station) direct NOAA TGFTP `.TXT` conditional GETs:
      - `10.0s` inside `:50..:57` past the hour, `00Z/06Z/12Z/18Z` `6h` synoptic `T`-group windows,
        or station-specific release windows.
      - `120.0s` TTL off-window (`45.0s` for `HKO`).
    """
    if str(icao or "").strip().upper() == "HKO":
        return 45.0
    if is_in_noaa_tgftp_release_or_synoptic_window(icao, metars_so_far, now_utc):
        return 10.0
    return 120.0


def parse_noaa_tgftp_metar_txt(
    raw_txt: str,
    icao: str,
    tz_name: str = "UTC",
    ref_utc: Optional[datetime] = None,
) -> Dict[str, Any]:
    """
    Parses two-line NOAA TGFTP raw station `.TXT` format (`YYYY/MM/DD HH:MM\\nKORD 141551Z ...`)
    enforcing 100% `D-006` sensor safety:
      - Blocks ANY report (including `SPECI`) carrying trailing FMH-1 `$` maintenance indicator.
      - Excludes `SPECI` reports from setting contract extremes while preserving `$` maintenance vetoes.
      - Extracts exact tenth-degree `T`-group remarks (`TsnTTTsnTTT`, `1snTTT` 6h max, `2snTTT` 6h min)
        when present (`rounding_cushion_c = 0.0`), and requires conservative `±0.55°C` rounding cushion
        (`rounding_cushion_c = 0.55`) whenever `T`-group is absent.
    """
    icao_u = str(icao or "").strip().upper()
    anchor_utc = ref_utc or datetime.now(timezone.utc)
    lines = [ln.strip() for ln in str(raw_txt or "").splitlines() if ln.strip()]
    base_res: Dict[str, Any] = {
        "ok": False,
        "icao": icao_u,
        "obs": None,
        "header_utc_dt": None,
        "is_speci": False,
        "has_maintenance_indicator": False,
        "has_t_remark": False,
        "temp_c": None,
        "rmk_6h_max_c": None,
        "rmk_6h_min_c": None,
        "rounding_cushion_c": UNVERIFIED_T_GROUP_ROUNDING_CUSHION_C,
        "d006_safe": False,
        "block_reason": "EMPTY_TGFTP_PAYLOAD",
    }
    if not lines or not icao_u:
        return base_res

    header_dt: Optional[datetime] = None
    body_lines = lines
    m_hdr = _TGFTP_HEADER_TS_RE.match(lines[0])
    if m_hdr:
        try:
            sec_i = int(m_hdr.group(6)) if m_hdr.group(6) is not None else 0
            header_dt = datetime(
                int(m_hdr.group(1)),
                int(m_hdr.group(2)),
                int(m_hdr.group(3)),
                int(m_hdr.group(4)),
                int(m_hdr.group(5)),
                sec_i,
                tzinfo=timezone.utc,
            )
            body_lines = lines[1:]
        except ValueError:
            header_dt = None
    base_res["header_utc_dt"] = header_dt
    if not body_lines:
        base_res["block_reason"] = "MISSING_METAR_LINE"
        return base_res

    metar_line = " ".join(body_lines).strip()
    clean_upper = metar_line.rstrip("=").strip().upper()
    toks = clean_upper.split()
    has_maint = bool("$" in toks or clean_upper.endswith("$"))
    is_speci = "SPECI" in toks[:3]
    base_res["is_speci"] = is_speci
    base_res["has_maintenance_indicator"] = has_maint
    if has_maint:
        # Still parse observation fields when routine METAR so diagnostics record exact line + flag,
        # while marking `d006_safe = False` and `block_reason = "D006_FMH1_MAINTENANCE_INDICATOR"`.
        eff_ref = header_dt or anchor_utc
        obs_m = None if is_speci else parse_metar_line(metar_line, icao_u, eff_ref, tz_name)
        if obs_m is not None:
            obs_m.has_maintenance_indicator = True
            base_res["obs"] = obs_m
            base_res["has_t_remark"] = bool(obs_m.has_t_remark)
            base_res["temp_c"] = obs_m.temp_c
            base_res["rmk_6h_max_c"] = obs_m.rmk_6h_max_c
            base_res["rmk_6h_min_c"] = obs_m.rmk_6h_min_c
            base_res["rounding_cushion_c"] = 0.0 if obs_m.has_t_remark else UNVERIFIED_T_GROUP_ROUNDING_CUSHION_C
        base_res["d006_safe"] = False
        base_res["block_reason"] = "D006_FMH1_MAINTENANCE_INDICATOR"
        return base_res

    if is_speci:
        base_res["d006_safe"] = False
        base_res["block_reason"] = "SPECI_EXCLUDED_BY_CONTRACT"
        return base_res

    eff_ref = header_dt or anchor_utc
    explicit_dt: Optional[datetime] = None
    if header_dt is not None and not _METAR_TS_RE.search(clean_upper):
        explicit_dt = header_dt
    obs = parse_metar_line(metar_line, icao_u, eff_ref, tz_name, explicit_utc_dt=explicit_dt)
    if obs is None:
        base_res["block_reason"] = "UNPARSEABLE_METAR_LINE"
        return base_res

    cushion_c = 0.0 if obs.has_t_remark else UNVERIFIED_T_GROUP_ROUNDING_CUSHION_C
    d006_ok = not (obs.has_maintenance_indicator or obs.is_anomalous or obs.is_corrected)
    blk_rsn = (
        "OK"
        if d006_ok
        else (
            "D006_FMH1_MAINTENANCE_INDICATOR"
            if obs.has_maintenance_indicator
            else ("D006_ANOMALOUS_T_GROUP" if obs.is_anomalous else "D006_CORRECTED_METAR_HOLD")
        )
    )
    base_res.update(
        {
            "ok": True,
            "obs": obs,
            "has_maintenance_indicator": bool(obs.has_maintenance_indicator),
            "has_t_remark": bool(obs.has_t_remark),
            "temp_c": obs.temp_c,
            "rmk_6h_max_c": obs.rmk_6h_max_c,
            "rmk_6h_min_c": obs.rmk_6h_min_c,
            "rounding_cushion_c": cushion_c,
            "d006_safe": d006_ok,
            "block_reason": blk_rsn,
        }
    )
    return base_res


def _trim_tgftp_cache_unlocked(
    cache: "OrderedDict[str, Dict[str, Any]]",
    max_entries: int = MAX_NOAA_TGFTP_CACHE_STATIONS,
) -> None:
    cap = max(8, min(int(max_entries), 512))
    while len(cache) > cap:
        cache.popitem(last=False)


def fetch_noaa_tgftp_metar_push_sync(
    icao: str,
    tz_name: str = "UTC",
    *,
    timeout: float = 1.5,
    cache: Optional["OrderedDict[str, Dict[str, Any]]"] = None,
    max_cache_entries: int = MAX_NOAA_TGFTP_CACHE_STATIONS,
    now_ts: Optional[float] = None,
    opener: Optional[Callable[..., Any]] = None,
) -> Dict[str, Any]:
    """
    Lightweight (`< 1 KB`/station, `< 2 MiB` bounded cache) direct-origin NOAA TGFTP `.TXT` push fetcher
    (`https://tgftp.nws.noaa.gov/data/observations/metar/stations/{ICAO}.TXT`) using `If-None-Match` (`ETag`)
    and `If-Modified-Since` conditional GETs with strict `1.5s` timeout.
    """
    icao_u = str(icao or "").strip().upper()
    eval_ts = float(time.time() if now_ts is None else now_ts)
    if not icao_u or len(icao_u) != 4 or icao_u == "HKO":
        return {
            "ok": False,
            "icao": icao_u,
            "http_status": 0,
            "not_modified": False,
            "fallback_required": True,
            "has_maintenance_indicator": False,
            "d006_safe": False,
            "block_reason": "UNSUPPORTED_TGFTP_ICAO",
            "obs": None,
        }

    target_cache = cache if cache is not None else _NOAA_TGFTP_CONDITIONAL_CACHE
    use_global_lock = cache is None
    if use_global_lock:
        with _NOAA_TGFTP_CACHE_LOCK:
            prev_ent = dict(target_cache.get(icao_u) or {})
    else:
        prev_ent = dict(target_cache.get(icao_u) or {})

    headers: Dict[str, str] = {
        "User-Agent": "DominusWeatherEngine/1.0",
        "Accept": "text/plain",
    }
    if prev_ent.get("etag"):
        headers["If-None-Match"] = str(prev_ent["etag"])
    if prev_ent.get("last_modified"):
        headers["If-Modified-Since"] = str(prev_ent["last_modified"])

    url = NOAA_TGFTP_METAR_URL_TEMPLATE.format(icao=icao_u)
    req = urllib.request.Request(url, headers=headers, method="GET")
    open_fn = opener if opener is not None else urllib.request.urlopen
    eff_timeout = max(0.3, min(float(timeout), 3.0))

    try:
        resp = open_fn(req, timeout=eff_timeout)
        try:
            raw_bytes = resp.read(MAX_NOAA_TGFTP_PAYLOAD_BYTES)
            resp_hdrs = getattr(resp, "headers", None) or {}
            status_code = int(getattr(resp, "status", None) or getattr(resp, "code", None) or 200)
        finally:
            close_fn = getattr(resp, "close", None)
            if callable(close_fn):
                close_fn()
    except urllib.error.HTTPError as http_exc:
        try:
            code_i = int(getattr(http_exc, "code", 0) or 0)
        finally:
            close_err = getattr(http_exc, "close", None)
            if callable(close_err):
                try:
                    close_err()
                except Exception:
                    pass
        if code_i == 304 and prev_ent.get("parsed_result"):
            cached_parsed = dict(prev_ent["parsed_result"])
            prev_obs = cached_parsed.get("obs")
            if prev_obs is not None and str(tz_name or "UTC") != str(prev_ent.get("tz_name") or "UTC"):
                cached_parsed = parse_noaa_tgftp_metar_txt(
                    str(prev_ent.get("raw_text") or ""),
                    icao_u,
                    tz_name=tz_name,
                    ref_utc=datetime.fromtimestamp(eval_ts, tz=timezone.utc),
                )
            new_ent_304 = {
                **prev_ent,
                "fetched_ts": eval_ts,
                "tz_name": tz_name,
                "parsed_result": cached_parsed,
            }
            if use_global_lock:
                with _NOAA_TGFTP_CACHE_LOCK:
                    target_cache.pop(icao_u, None)
                    target_cache[icao_u] = new_ent_304
                    _trim_tgftp_cache_unlocked(target_cache, max_cache_entries)
            else:
                target_cache.pop(icao_u, None)
                target_cache[icao_u] = new_ent_304
                _trim_tgftp_cache_unlocked(target_cache, max_cache_entries)
            return {
                **cached_parsed,
                "http_status": 304,
                "not_modified": True,
                "fallback_required": False,
                "source": "NOAA_TGFTP_304_CACHE",
            }
        return {
            "ok": False,
            "icao": icao_u,
            "http_status": code_i,
            "not_modified": False,
            "fallback_required": True,
            "has_maintenance_indicator": False,
            "d006_safe": False,
            "block_reason": f"TGFTP_HTTP_{code_i}",
            "obs": None,
        }
    except Exception as exc:
        logger.debug(f"NOAA TGFTP push fallback for {icao_u}: {exc}")
        return {
            "ok": False,
            "icao": icao_u,
            "http_status": 0,
            "not_modified": False,
            "fallback_required": True,
            "has_maintenance_indicator": False,
            "d006_safe": False,
            "block_reason": f"TGFTP_NET_ERR:{type(exc).__name__}",
            "obs": None,
        }

    raw_text = (raw_bytes or b"").decode("utf-8", errors="ignore")[:2048]
    etag_val = ""
    lastmod_val = ""
    if hasattr(resp_hdrs, "get"):
        etag_val = str(resp_hdrs.get("ETag") or resp_hdrs.get("etag") or "").strip()
        lastmod_val = str(resp_hdrs.get("Last-Modified") or resp_hdrs.get("last-modified") or "").strip()
    parsed = parse_noaa_tgftp_metar_txt(
        raw_text,
        icao_u,
        tz_name=tz_name,
        ref_utc=datetime.fromtimestamp(eval_ts, tz=timezone.utc),
    )
    cache_entry = {
        "etag": etag_val,
        "last_modified": lastmod_val,
        "fetched_ts": eval_ts,
        "tz_name": tz_name,
        "raw_text": raw_text,
        "parsed_result": parsed,
    }
    if use_global_lock:
        with _NOAA_TGFTP_CACHE_LOCK:
            target_cache.pop(icao_u, None)
            target_cache[icao_u] = cache_entry
            _trim_tgftp_cache_unlocked(target_cache, max_cache_entries)
    else:
        target_cache.pop(icao_u, None)
        target_cache[icao_u] = cache_entry
        _trim_tgftp_cache_unlocked(target_cache, max_cache_entries)

    return {
        **parsed,
        "http_status": status_code,
        "not_modified": False,
        "fallback_required": not bool(parsed.get("ok")) and not bool(parsed.get("has_maintenance_indicator")),
        "source": "NOAA_TGFTP_DIRECT",
    }


def evaluate_d006_direct_metar_exceeded_lock(
    bucket: WeatherBucket,
    parsed_or_obs: Any,
    *,
    metric: str = "HIGH",
    obs_date: Optional[date] = None,
    tz_name: str = "UTC",
    uma_resolution_status: str = "",
) -> Dict[str, Any]:
    """
    Pure-Python `D-006` + `D-001` deterministic exceeded-bracket `NO = $1.00` lock verifier for
    direct NOAA TGFTP / routine METAR observations:
      1. Permanently excludes `6707502`/`6707503` and `umaResolutionStatus == "disputed"` (`D-001`).
      2. Blocks any report carrying FMH-1 trailing `$` maintenance indicator, `SPECI`, `COR`, or anomalous T-group (`D-006`).
      3. Uses exact tenth-degree `T`-group (`TsnTTTsnTTT`, plus local-day `1snTTT` 6h max / `2snTTT` 6h min)
         when present, and enforces conservative `±0.55°C` rounding cushion whenever `T`-group is absent.
    """
    mid_s = str(getattr(bucket, "market_id", "") or "").strip()
    uma_st = str(uma_resolution_status or getattr(bucket, "uma_resolution_status", "") or "").strip().lower()
    if bucket.is_d001_excluded() or mid_s in FROZEN_DISPUTED_WEATHER_MARKET_IDS or uma_st == "disputed":
        return {"locked_no": False, "d006_safe": False, "reason": "D001_DISPUTED_OR_FROZEN_EXCLUDED"}

    if isinstance(parsed_or_obs, Mapping):
        if bool(parsed_or_obs.get("has_maintenance_indicator")):
            return {"locked_no": False, "d006_safe": False, "reason": "D006_FMH1_MAINTENANCE_INDICATOR"}
        if bool(parsed_or_obs.get("is_speci")):
            return {"locked_no": False, "d006_safe": False, "reason": "SPECI_EXCLUDED_BY_CONTRACT"}
        obs = parsed_or_obs.get("obs")
    else:
        obs = parsed_or_obs

    if not isinstance(obs, MetarObservation):
        return {"locked_no": False, "d006_safe": False, "reason": "NO_VALID_METAR_OBSERVATION"}
    if obs.has_maintenance_indicator:
        return {"locked_no": False, "d006_safe": False, "reason": "D006_FMH1_MAINTENANCE_INDICATOR"}
    if obs.is_anomalous:
        return {"locked_no": False, "d006_safe": False, "reason": "D006_ANOMALOUS_T_GROUP"}
    if obs.is_corrected:
        return {"locked_no": False, "d006_safe": False, "reason": "D006_CORRECTED_METAR_HOLD"}
    if obs_date is not None and obs.local_dt.date() != obs_date:
        return {"locked_no": False, "d006_safe": False, "reason": "OBS_DATE_MISMATCH"}

    tz = ZoneInfo(tz_name)
    metric_u = str(metric or "HIGH").strip().upper()
    ext_c = float(obs.temp_c)
    has_t = bool(obs.has_t_remark)
    if obs_date is not None:
        syn_start_loc = (obs.utc_dt - timedelta(hours=6)).astimezone(tz)
        if syn_start_loc.date() == obs_date and obs.local_dt.date() == obs_date:
            if metric_u == "HIGH" and obs.rmk_6h_max_c is not None and float(obs.rmk_6h_max_c) >= ext_c - 1e-9:
                ext_c = max(ext_c, float(obs.rmk_6h_max_c))
                has_t = True
            elif metric_u == "LOW" and obs.rmk_6h_min_c is not None and float(obs.rmk_6h_min_c) <= ext_c + 1e-9:
                ext_c = min(ext_c, float(obs.rmk_6h_min_c))
                has_t = True

    cushion_c = 0.0 if has_t else UNVERIFIED_T_GROUP_ROUNDING_CUSHION_C
    if metric_u == "HIGH":
        if not math.isfinite(float(bucket.high_bound)):
            return {
                "locked_no": False,
                "d006_safe": True,
                "has_t_remark": has_t,
                "rounding_cushion_c": cushion_c,
                "reason": "OPEN_UPPER_TAIL_CANNOT_BE_EXCEEDED",
            }
        guaranteed_min_int = celsius_to_market_int(ext_c - cushion_c, bucket.unit)
        locked_no = float(guaranteed_min_int) > float(bucket.high_bound)
        return {
            "locked_no": locked_no,
            "d006_safe": True,
            "has_t_remark": has_t,
            "rounding_cushion_c": cushion_c,
            "effective_extreme_c": round(ext_c, 2),
            "guaranteed_bound_int": guaranteed_min_int,
            "reason": "D006_STRICT_EXCEEDED_UPPER_BOUND" if locked_no else "WITHIN_OR_BELOW_BRACKET_BOUND",
        }

    if not math.isfinite(float(bucket.low_bound)):
        return {
            "locked_no": False,
            "d006_safe": True,
            "has_t_remark": has_t,
            "rounding_cushion_c": cushion_c,
            "reason": "OPEN_LOWER_TAIL_CANNOT_BE_UNDERCUT",
        }
    guaranteed_max_int = celsius_to_market_int(ext_c + cushion_c, bucket.unit)
    locked_no = float(guaranteed_max_int) < float(bucket.low_bound)
    return {
        "locked_no": locked_no,
        "d006_safe": True,
        "has_t_remark": has_t,
        "rounding_cushion_c": cushion_c,
        "effective_extreme_c": round(ext_c, 2),
        "guaranteed_bound_int": guaranteed_max_int,
        "reason": "D006_STRICT_BELOW_LOWER_BOUND" if locked_no else "WITHIN_OR_ABOVE_BRACKET_BOUND",
    }


def parse_taf_temperature_extremes(
    raw_taf: str,
    icao: str,
    ref_utc: datetime,
    tz_name: str,
) -> Dict[date, Dict[str, float]]:
    """
    Parses official NWS/ICAO Terminal Aerodrome Forecast (`TAF`) `TXdd/ddhhZ` and `TNdd/ddhhZ`
    temperature extreme groups into `{local_obs_date: {"HIGH": temp_c, "LOW": temp_c}}`.
    """
    if not raw_taf or icao.upper() not in raw_taf.upper():
        return {}
    tz = ZoneInfo(tz_name)
    out: Dict[date, Dict[str, float]] = {}
    for m in _TAF_TEMP_RE.finditer(raw_taf.upper()):
        kind = "HIGH" if m.group(1) == "X" else "LOW"
        raw_t = m.group(2)
        temp_c = -float(int(raw_t[1:])) if raw_t.startswith("M") else float(int(raw_t))
        day_i, hr_i = int(m.group(3)), min(23, int(m.group(4)))
        cands: List[datetime] = []
        for d_off in (-16, 0, 16):
            anc = ref_utc + timedelta(days=d_off)
            try:
                cands.append(datetime(anc.year, anc.month, day_i, hr_i, 0, tzinfo=timezone.utc))
            except ValueError:
                continue
        if not cands:
            continue
        valid_utc = min(cands, key=lambda c: abs((c - ref_utc).total_seconds()))
        loc_date = valid_utc.astimezone(tz).date()
        rec = out.setdefault(loc_date, {})
        if kind == "HIGH":
            rec["HIGH"] = max(rec.get("HIGH", -999.0), temp_c)
        else:
            rec["LOW"] = min(rec.get("LOW", 999.0), temp_c)
    return out


def fetch_taf_extremes_sync(
    icao: str,
    obs_date: date,
    tz_name: str,
    timeout: float = 5.0,
) -> Dict[str, float]:
    """Fetches official `aviationweather.gov/api/data/taf` `TX`/`TN` runway extremes for `(icao, obs_date)`."""
    if icao.upper() == "HKO":
        return {}
    url = f"{AWC_TAF_URL}?ids={icao.upper()}&format=raw"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "DominusWeatherEngine/1.0"})
        raw_txt = urllib.request.urlopen(req, timeout=timeout).read().decode("utf-8", errors="ignore")
        by_date = parse_taf_temperature_extremes(raw_txt, icao, datetime.now(timezone.utc), tz_name)
        return dict(by_date.get(obs_date) or {})
    except Exception:
        return {}


def verify_weather_slate_partition(spec: WeatherEventSpec) -> bool:
    """
    Verifies that `spec.buckets` forms an exact, gap-free, non-overlapping integer partition
    over `[-60, 140]` so exactly ONE bucket resolves `YES = $1.00` (`ChatGPT #5`).
    """
    if len(spec.buckets) < 3:
        return False
    for k in range(-60, 141):
        hits = sum(1 for b in spec.buckets if b.contains_rounded(k))
        if hits != 1:
            return False
    return True


def evaluate_weather_event_slate(
    spec: WeatherEventSpec,
    probs: List[float],
    bucket_books: Dict[str, Dict[str, Any]],
    target_budget_usd: float = 10.0,
    max_underround_sum: float = 0.985,
) -> Dict[str, Any]:
    """
    Event-Level Weather Slate Arbitrage & Constrained Subset Optimizer (`Gemini #10` + `ChatGPT #5`):
      1. `FULL_SLATE_DUTCH_ARB`: When `verify_weather_slate_partition(spec)` is True and
         `sum_i ask_yes(i) <= max_underround_sum` (`0%` weather fees!), equal shares across all
         buckets lock a deterministic riskless `$1.00 - sum_asks` payout!
      2. `CONSTRAINED_SUBSET_BASKET`: Multi-bucket positive-EV adjacent subset (`2..3` buckets)
         maximizing `EV_net` subject to total basket cost `<= $0.88/share` and combined win prob `>= 0.72`.
    """
    partition_ok = verify_weather_slate_partition(spec)
    rows: List[Dict[str, Any]] = []
    no_rows: List[Dict[str, Any]] = []
    for idx, b in enumerate(spec.buckets):
        bk = bucket_books.get(b.market_id) or {}
        ask_y = bk.get("ask_yes")
        ask_sz = float(bk.get("ask_yes_shares") or 0.0)
        ask_n = bk.get("ask_no")
        ask_n_sz = float(bk.get("ask_no_shares") or 0.0)
        p_b = float(probs[idx]) if idx < len(probs) else 0.0
        fr_b = max(0.0, float(getattr(b, "fee_rate", 0.0) or 0.0))
        fe_b = max(1.0, float(getattr(b, "fee_exponent", 1.0) or 1.0))
        if ask_y is not None and 0.005 <= float(ask_y) <= 0.99 and ask_sz >= 5.0:
            ask_yf = float(ask_y)
            fee_yf = fr_b * ((ask_yf * (1.0 - ask_yf)) ** fe_b) if fr_b > 0.0 else 0.0
            eff_yf = ask_yf + fee_yf
            rows.append({
                "idx": idx,
                "market_id": b.market_id,
                "label": b.label,
                "yes_token": b.yes_token,
                "ask_yes": ask_yf,
                "eff_ask_yes": round(eff_yf, 6),
                "fee_per_share": round(fee_yf, 6),
                "fee_rate": fr_b,
                "fee_exponent": fe_b,
                "ask_yes_shares": ask_sz,
                "prob": p_b,
                "edge": p_b - eff_yf,
            })
        if ask_n is not None and 0.005 <= float(ask_n) <= 0.995 and ask_n_sz >= 5.0:
            ask_nf = float(ask_n)
            fee_nf = fr_b * ((ask_nf * (1.0 - ask_nf)) ** fe_b) if fr_b > 0.0 else 0.0
            eff_nf = ask_nf + fee_nf
            no_rows.append({
                "idx": idx,
                "market_id": b.market_id,
                "label": b.label,
                "yes_token": b.no_token,
                "no_token": b.no_token,
                "side": "NO",
                "ask_yes": ask_nf,
                "eff_ask_yes": round(eff_nf, 6),
                "fee_per_share": round(fee_nf, 6),
                "fee_rate": fr_b,
                "fee_exponent": fe_b,
                "ask_yes_shares": ask_n_sz,
            })

    full_slate: Optional[Dict[str, Any]] = None
    if partition_ok and len(rows) == len(spec.buckets):
        sum_asks = sum(r["eff_ask_yes"] for r in rows)
        sum_raw_asks = sum(r["ask_yes"] for r in rows)
        min_sh = min(r["ask_yes_shares"] for r in rows)
        if sum_asks <= max_underround_sum and min_sh >= 5.0:
            equal_sh = max(5.0, min(min_sh, math.floor(float(target_budget_usd) / max(0.10, sum_asks))))
            if equal_sh * sum_asks <= float(target_budget_usd) * 1.25:
                full_slate = {
                    "mode": "FULL_SLATE_DUTCH_ARB",
                    "side": "ALL_BUCKETS_YES",
                    "guaranteed_payout_per_set": 1.0,
                    "sum_asks": round(sum_asks, 5),
                    "sum_raw_asks": round(sum_raw_asks, 5),
                    "guaranteed_edge_per_set": round(1.0 - sum_asks, 5),
                    "equal_shares": float(equal_sh),
                    "total_cost_usd": round(equal_sh * sum_asks, 4),
                    "guaranteed_profit_usd": round(equal_sh * (1.0 - sum_asks), 4),
                    "legs": rows,
                }
    if full_slate is None and partition_ok and len(no_rows) == len(spec.buckets) and len(spec.buckets) >= 3:
        n_b = float(len(spec.buckets))
        guar_pay = n_b - 1.0
        sum_asks_no = sum(r["eff_ask_yes"] for r in no_rows)
        min_sh_no = min(r["ask_yes_shares"] for r in no_rows)
        if sum_asks_no <= guar_pay - (1.0 - max_underround_sum) and min_sh_no >= 5.0:
            equal_sh_no = max(5.0, min(min_sh_no, math.floor(float(target_budget_usd) / max(0.50, sum_asks_no))))
            if equal_sh_no * sum_asks_no <= float(target_budget_usd) * 1.25:
                full_slate = {
                    "mode": "FULL_SLATE_NO_COMPLEMENT_ARB",
                    "side": "ALL_BUCKETS_NO",
                    "guaranteed_payout_per_set": round(guar_pay, 4),
                    "sum_asks": round(sum_asks_no, 5),
                    "guaranteed_edge_per_set": round(guar_pay - sum_asks_no, 5),
                    "equal_shares": float(equal_sh_no),
                    "total_cost_usd": round(equal_sh_no * sum_asks_no, 4),
                    "guaranteed_profit_usd": round(equal_sh_no * (guar_pay - sum_asks_no), 4),
                    "legs": no_rows,
                }

    # Constrained positive-EV subset (2-3 buckets with individual edge >= +0.04, combined prob >= 0.72, sum_asks <= 0.88)
    pos_rows = sorted([r for r in rows if r["edge"] >= 0.04], key=lambda x: x["edge"], reverse=True)
    best_subset: Optional[Dict[str, Any]] = None
    if len(pos_rows) >= 2:
        cand_legs = pos_rows[:3]
        sum_sub_asks = sum(r["eff_ask_yes"] for r in cand_legs)
        sum_sub_prob = min(0.999, sum(r["prob"] for r in cand_legs))
        min_sub_sh = min(r["ask_yes_shares"] for r in cand_legs)
        net_edge_set = sum_sub_prob - sum_sub_asks
        if sum_sub_asks <= 0.88 and sum_sub_prob >= 0.72 and net_edge_set >= 0.09 and min_sub_sh >= 5.0:
            eq_sh = max(5.0, min(min_sub_sh, math.floor(float(target_budget_usd) / max(0.10, sum_sub_asks))))
            best_subset = {
                "mode": "CONSTRAINED_SUBSET_BASKET",
                "sum_asks": round(sum_sub_asks, 5),
                "combined_prob": round(sum_sub_prob, 5),
                "expected_edge_per_set": round(net_edge_set, 5),
                "equal_shares": float(eq_sh),
                "total_cost_usd": round(eq_sh * sum_sub_asks, 4),
                "max_loss_usd": round(eq_sh * sum_sub_asks, 4),
                "legs": cand_legs,
            }

    return {
        "partition_verified": partition_ok,
        "quoted_buckets": len(rows),
        "total_buckets": len(spec.buckets),
        "full_slate_arb": full_slate,
        "subset_basket": best_subset,
    }


# ---------------------------------------------------------------------------
# v6.2 Weather Feed Upgrades: NWS `api.weather.gov` 5m, `DSM`/`CLI`, Spatial QC
# ---------------------------------------------------------------------------

NWS_API_LATEST_OBS_TMPL = "https://api.weather.gov/stations/{icao}/observations/latest"
NWS_API_CLI_LIST_TMPL = "https://api.weather.gov/products/types/CLI/locations/{wfo}"
NWS_API_USER_AGENT = "DominusWeatherEngine/1.0 (contact@dominus-research.local)"

WEATHER_NEIGHBOR_STATIONS: Dict[str, Tuple[str, ...]] = {
    "KLGA": ("KJFK", "KEWR", "KTEB"),
    "KJFK": ("KLGA", "KEWR"),
    "KORD": ("KMDW", "KPWK"),
    "KMDW": ("KORD",),
    "KMIA": ("KOPF", "KFLL"),
    "KSEA": ("KBFI", "KPAE"),
    "KDFW": ("KDAL", "KAFW"),
    "KDAL": ("KDFW",),
    "KLAX": ("KSMO", "KBUR"),
    "EGLC": ("EGLL", "EGKB"),
    "EGLL": ("EGLC",),
}

_NWS_CLI_MAX_RE = re.compile(r"TEMPERATURE\s*\(F\).*?MAXIMUM\s+(-?\d+)\s+", re.IGNORECASE | re.DOTALL)
_NWS_CLI_MIN_RE = re.compile(r"TEMPERATURE\s*\(F\).*?MINIMUM\s+(-?\d+)\s+", re.IGNORECASE | re.DOTALL)
_NWS_DSM_MAX_RE = re.compile(r"\bMS\s+\d+\s+\d{4}/\d{2}/\d{2}\b.*?\b(-?\d{1,3})/(-?\d{1,3})\b")


def fetch_nws_latest_observation_sync(
    icao: str,
    tz_name: str = "America/New_York",
    *,
    timeout: float = 3.0,
) -> Optional[MetarObservation]:
    """
    Fetches 5-min ASOS latest observation from `api.weather.gov/stations/{icao}/observations/latest` (`$0/mo`).
    Strictly preserves `D-006` (`$` maintenance flag, missing `T`-group `±0.55°C` safety cushion, `SPECI` ignored).
    """
    st = str(icao or "").strip().upper()
    if len(st) != 4:
        return None
    url = NWS_API_LATEST_OBS_TMPL.format(icao=st)
    try:
        req = urllib.request.Request(
            url,
            headers={"User-Agent": NWS_API_USER_AGENT, "Accept": "application/geo+json"},
        )
        raw_json = json.loads(urllib.request.urlopen(req, timeout=timeout).read().decode("utf-8", errors="ignore"))
        props = raw_json.get("properties") if isinstance(raw_json, dict) else None
        if not isinstance(props, dict):
            return None
        raw_metar = str(props.get("rawMessage") or "").strip()
        ts_str = str(props.get("timestamp") or "").strip()
        dt_utc = datetime.fromisoformat(ts_str.replace("Z", "+00:00")) if ts_str else datetime.now(timezone.utc)
        if raw_metar:
            parsed = parse_metar_line(raw_metar, st, dt_utc, tz_name, explicit_utc_dt=dt_utc)
            if parsed is not None:
                return parsed
        # Fallback if rawMessage absent or SPECI: never override `D-006` cushion when raw T-group is missing
        if raw_metar.upper().startswith("SPECI ") or " SPECI " in raw_metar.upper() or "$" in raw_metar:
            return None
        temp_obj = props.get("temperature") if isinstance(props.get("temperature"), dict) else {}
        t_val = temp_obj.get("value")
        if t_val is None:
            return None
        t_c = float(t_val)
        local_dt = dt_utc.astimezone(ZoneInfo(tz_name))
        return MetarObservation(
            icao=st,
            utc_dt=dt_utc,
            local_dt=local_dt,
            temp_c=t_c,
            has_t_remark=False,
            raw_line=raw_metar or f"NWS_JSON {st} {t_c:.1f}C",
            is_corrected=False,
            has_maintenance_indicator=False,
        )
    except Exception as exc:
        logger.debug(f"NWS latest obs notice ({st}): {exc}")
        return None


def parse_nws_dsm_or_cli_text(text: str, *, product_type: str = "CLI") -> Optional[Dict[str, Any]]:
    """Parses NWS Daily Climate Report (`CLI`) or Daily Summary Message (`DSM`) daily extreme temperatures."""
    txt = str(text or "")
    if not txt.strip():
        return None
    pt = str(product_type or "CLI").upper()
    m_hi = _NWS_CLI_MAX_RE.search(txt)
    m_lo = _NWS_CLI_MIN_RE.search(txt)
    if m_hi:
        return {
            "product_type": pt,
            "max_temp_f": float(m_hi.group(1)),
            "min_temp_f": float(m_lo.group(1)) if m_lo else None,
            "is_final_cli": pt == "CLI",
        }
    m_dsm = _NWS_DSM_MAX_RE.search(txt)
    if m_dsm:
        return {
            "product_type": "DSM",
            "max_temp_f": float(m_dsm.group(1)),
            "min_temp_f": float(m_dsm.group(2)),
            "is_final_cli": False,
        }
    return None


def check_neighbor_station_temp_anomaly(
    primary_obs: MetarObservation,
    neighbor_observations: Sequence[MetarObservation],
    *,
    max_delta_c: float = 6.0,
) -> Tuple[bool, str]:
    """
    Spatial consistency cross-check against nearby airport stations (`D-006` trap defense).
    Returns `(is_anomalous, reason)`; flags stuck/errant sensors when primary deviates > `max_delta_c`
    from all >= 2 contemporaneous (`<= 90m`) neighbor observations.
    """
    if primary_obs.has_maintenance_indicator:
        return True, "D006_ASOS_DOLLAR_MAINTENANCE_FLAG"
    peers = [
        o
        for o in neighbor_observations
        if o.icao != primary_obs.icao
        and not o.has_maintenance_indicator
        and abs((o.utc_dt - primary_obs.utc_dt).total_seconds()) <= 5400.0
    ]
    if len(peers) < 2:
        return False, "INSUFFICIENT_NEIGHBORS"
    deltas = [abs(float(primary_obs.temp_c) - float(p.temp_c)) for p in peers]
    if min(deltas) > float(max_delta_c):
        return True, f"SPATIAL_SENSOR_ANOMALY_DELTA_{min(deltas):.2f}C"
    return False, "OK"
