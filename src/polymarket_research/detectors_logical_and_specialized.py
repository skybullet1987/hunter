"""
Opportunity Families D, E, F, G, H & I — Rule-Verified Logical & Specialized Arbitrage Detectors
(`src/polymarket_research/detectors_logical_and_specialized.py`).

Implements Agents 5 & 6 of DOMINUS — RISKLESS FULL THROTTLE:
  - Step 1 Baseline Audit (`audit_existing_logical_specialized_scanners`):
      Exact coverage & rule-vulnerability audit of existing DOMINUS v5.1 logical, temporal,
      strike, sports, weather, and duplicate-market scanners.
  - Family D (`detect_family_d_logical_arbitrage`):
      Cross-market formal proposition implications (`A => B` -> `1 NO_A + 1 YES_B`),
      mutual exclusions (`A perp B` -> `1 NO_A + 1 NO_B`), and hierarchical subset/containment
      (Candidate->Party with explicit ballot/party verification, Conjunction/Trifecta->Component,
      Pending-Condition Joint->Marginal, Nomination/Championship hierarchies), strictly blocking
      natural-language similarity without proven resolution-rule compatibility.
  - Family E (`detect_family_e_temporal_deadline_arbitrage`):
      Full-universe cross-category temporal & deadline scanner (politics, geopolitics, macro/Fed,
      tech/AI, corporate/IPO/M&A, pop culture, crypto) across intra-event AND cross-event pairs
      (including `negRisk` and standalone binaries). Parses exact cutoffs, timezones, survival vs
      first-passage semantics, and reset-window vs cumulative containment; walks L2 asks via
      `UniversalArbVerifier` only when resolution authority, timezone, and void clauses match.
  - Family F (`detect_family_f_price_strike_ladders`):
      Price-threshold (`>=`, `>`, `<=`, `<`), market-cap/FDV (`$M`/`$B`/`$T`), macro rate (`%`/`bps`),
      and range-partition (`[K1, K2)` + `>= K2` <=> `>= K1`) detector. Enforces identical reference
      exchange/oracle, `TOUCH_ANYTIME` vs `CLOSE_AT_EXPIRY` mode parity, exact settlement timestamp,
      spot-vs-futures separation, and boundary/gap state modeling.
  - Family G (`detect_family_g_sports_structures`):
      Full-universe sports outcome structure scanner (Soccer 3-way `1X2` vs Double-Chance / DNB /
      Qualification, NBA/NFL/NHL/MLB/Esports/Tennis moneylines vs spreads/handicaps, spread ladders,
      totals `Over/Under` corridors, and single-elimination tournament advancement). Explicitly audits
      regulation (`90m + stoppage`) vs overtime/shootout (`incl. OT`), tie push rules, tennis
      retirement/walkover divergence, and `50-50` abandonment vs `NegRisk` void asymmetry.
  - Family H (`detect_family_h_weather_measurable`):
      Full-universe weather & measurable-event structure scanner across temperature, precipitation,
      wind/hurricane, and measurable count brackets. Verifies exact station ICAO / agency, local
      calendar date window, unit (`°F` vs `°C`), `D-001` disputed `KMIA` non-interference, and
      `D-006` ASOS `$` hardware maintenance block + `±0.55°C` unverified sensor rounding cushion.
      External METAR observations are used strictly as verification inputs, never as substitutes for
      contractual state proofs.
  - Family I (`detect_family_i_duplicate_markets`):
      Cross-event proposition + 6-axis rule-signature matcher across the entire active universe.
      Classifies provably state-identical rules as `CLASS_B` (when L2 net profitable) and
      rule-divergent near-duplicates as `CLASS_C` / `CLASS_D` with exact machine-readable divergence notes.

Pure Python 3.12 stdlib + `src.polymarket_research.universal_arb_verifier` (zero third-party runtime deps;
100% MODE 1 / MODE 2 read-only public endpoints; `D-001`, `D-002`, `D-003`, `D-006`, `D-007`, `D-010` compliant).
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass, field
from datetime import date, datetime, timedelta, timezone, tzinfo
from functools import lru_cache
import hashlib
import http.client
import json
import math
from pathlib import Path
import re
import ssl
import threading
import time
from typing import Any, Callable, Dict, FrozenSet, Iterable, List, Mapping, Optional, Sequence, Set, Tuple
import urllib.parse
from zoneinfo import ZoneInfo

from src.polymarket_research.universal_arb_verifier import (
    ActionLeg,
    ActionType,
    ArbitrageProofObject,
    CandidateStructure,
    DEFAULT_LIVE_RECONCILED_NAV_USD,
    DEFAULT_MIN_ORDER_SHARES,
    FROZEN_DISPUTED_MARKET_IDS,
    InstrumentOrderBook,
    InventoryHolding,
    OpportunityClass,
    StateSpaceBuilder,
    StateSpec,
    UniversalArbVerifier,
    VerificationConfig,
    compute_net_buy_cost_per_delivered_share,
    normalize_fee_rate,
)


GAMMA_HOST = "gamma-api.polymarket.com"
CLOB_HOST = "clob.polymarket.com"
DEFAULT_OUTPUT_DIR = Path("data/full_throttle/scans_d_to_i")
DORMANT_NEAR_MISS_MAX_DEFICIT_PER_UNIT: float = 0.035  # 350 bps near-arb retention window


# ---------------------------------------------------------------------------
# 0. Timezone & Pure-Stdlib Normalization Utilities (`tzdata`-free safe)
# ---------------------------------------------------------------------------


class _USFallbackDST(tzinfo):
    """Stdlib-pure North American DST `tzinfo` fallback when Windows Python lacks IANA `tzdata`."""

    def __init__(self, std_hours: int, std_name: str, dst_name: str) -> None:
        self._std_hours = int(std_hours)
        self._std_name = std_name
        self._dst_name = dst_name

    @staticmethod
    def _nth_sunday(year: int, month: int, n: int) -> int:
        wd = datetime(year, month, 1).weekday()
        first_sun = 1 + ((6 - wd) % 7)
        return first_sun + 7 * (n - 1)

    def _is_dst(self, dt: Optional[datetime]) -> bool:
        if dt is None:
            return False
        y = dt.year
        s_day = self._nth_sunday(y, 3, 2)
        e_day = self._nth_sunday(y, 11, 1)
        naive = dt.replace(tzinfo=None)
        return datetime(y, 3, s_day, 2, 0, 0) <= naive < datetime(y, 11, e_day, 2, 0, 0)

    def utcoffset(self, dt: Optional[datetime]) -> timedelta:
        return timedelta(hours=(self._std_hours + 1) if self._is_dst(dt) else self._std_hours)

    def dst(self, dt: Optional[datetime]) -> timedelta:
        return timedelta(hours=1 if self._is_dst(dt) else 0)

    def tzname(self, dt: Optional[datetime]) -> str:
        return self._dst_name if self._is_dst(dt) else self._std_name


_TZ_FALLBACKS: Dict[str, tzinfo] = {
    "UTC": timezone.utc,
    "America/New_York": _USFallbackDST(-5, "EST", "EDT"),
    "America/Chicago": _USFallbackDST(-6, "CST", "CDT"),
    "America/Denver": _USFallbackDST(-7, "MST", "MDT"),
    "America/Phoenix": timezone(timedelta(hours=-7), "MST"),
    "America/Los_Angeles": _USFallbackDST(-8, "PST", "PDT"),
    "America/Toronto": _USFallbackDST(-5, "EST", "EDT"),
    "America/Sao_Paulo": timezone(timedelta(hours=-3), "BRT"),
    "America/Argentina/Buenos_Aires": timezone(timedelta(hours=-3), "ART"),
    "America/Mexico_City": timezone(timedelta(hours=-6), "CST"),
    "America/Panama": timezone(timedelta(hours=-5), "EST"),
    "Europe/London": timezone.utc,
    "Europe/Lisbon": timezone.utc,
    "Australia/Sydney": timezone(timedelta(hours=10), "AEST"),
    "Europe/Paris": timezone(timedelta(hours=1), "CET"),
    "Europe/Berlin": timezone(timedelta(hours=1), "CET"),
    "Europe/Madrid": timezone(timedelta(hours=1), "CET"),
    "Europe/Rome": timezone(timedelta(hours=1), "CET"),
    "Europe/Amsterdam": timezone(timedelta(hours=1), "CET"),
    "Europe/Warsaw": timezone(timedelta(hours=1), "CET"),
    "Europe/Helsinki": timezone(timedelta(hours=2), "EET"),
    "Europe/Istanbul": timezone(timedelta(hours=3), "TRT"),
    "Europe/Moscow": timezone(timedelta(hours=3), "MSK"),
    "Asia/Jerusalem": timezone(timedelta(hours=2), "IST"),
    "Asia/Riyadh": timezone(timedelta(hours=3), "AST"),
    "Asia/Tehran": timezone(timedelta(hours=3, minutes=30), "IRST"),
    "Asia/Dubai": timezone(timedelta(hours=4), "GST"),
    "Asia/Karachi": timezone(timedelta(hours=5), "PKT"),
    "Asia/Kolkata": timezone(timedelta(hours=5, minutes=30), "IST"),
    "Asia/Shanghai": timezone(timedelta(hours=8), "CST"),
    "Asia/Hong_Kong": timezone(timedelta(hours=8), "HKT"),
    "Asia/Taipei": timezone(timedelta(hours=8), "CST"),
    "Asia/Singapore": timezone(timedelta(hours=8), "SGT"),
    "Asia/Manila": timezone(timedelta(hours=8), "PHT"),
    "Asia/Kuala_Lumpur": timezone(timedelta(hours=8), "MYT"),
    "Asia/Tokyo": timezone(timedelta(hours=9), "JST"),
    "Asia/Seoul": timezone(timedelta(hours=9), "KST"),
    "Africa/Johannesburg": timezone(timedelta(hours=2), "SAST"),
    "Pacific/Auckland": timezone(timedelta(hours=12), "NZST"),
}


_UTC_OFFSET_STR_RE = re.compile(r"^(?:UTC|GMT)([+-])(\d{1,2})(?::(\d{2}))?$", re.I)


def resolve_tz(iana_or_abbr: str) -> tzinfo:
    key = str(iana_or_abbr or "UTC").strip()
    if not key or key.upper() in {"UTC", "GMT", "Z", "ETC/UTC"}:
        return timezone.utc
    m_off = _UTC_OFFSET_STR_RE.match(key)
    if m_off:
        sign = -1 if m_off.group(1) == "-" else 1
        hr = int(m_off.group(2))
        mn = int(m_off.group(3) or 0)
        if hr <= 14 and mn < 60:
            return timezone(timedelta(hours=sign * hr, minutes=sign * mn))
    try:
        return ZoneInfo(key)
    except Exception:
        return _TZ_FALLBACKS.get(key, timezone.utc)


from src.polymarket_research.market_math_and_ticks import CANONICAL_FEE_SCHEDULES_BPS as _CANONICAL_FEE_SCHEDULES_BPS

_FEE_TYPE_FALLBACK_BPS: Dict[str, Tuple[float, float]] = {
    "zero_fees": (0.0, 1.0),
    **{k: (float(bps), float(exp)) for k, (bps, exp) in _CANONICAL_FEE_SCHEDULES_BPS.items()},
}


def extract_fee_bps_and_exponent(mkt: Mapping[str, Any]) -> Tuple[float, float]:
    """Extracts `(fee_rate_bps, fee_exponent)` across Gamma & normalized market payloads."""
    if mkt.get("fee_rate_bps") is not None:
        return max(0.0, float(mkt.get("fee_rate_bps") or 0.0)), max(0.5, float(mkt.get("fee_exponent") or 1.0))
    if mkt.get("feeRateBps") is not None:
        return max(0.0, float(mkt.get("feeRateBps") or 0.0)), max(0.5, float(mkt.get("feeExponent") or 1.0))
    fee_type = str(mkt.get("feeType") or mkt.get("fee_type") or "").strip().lower()
    if fee_type == "zero_fees" or mkt.get("feesEnabled") is False or mkt.get("fees_enabled") is False:
        return 0.0, 1.0
    sched = mkt.get("feeSchedule") or mkt.get("fee_schedule")
    if isinstance(sched, str) and sched.strip().startswith("{"):
        try:
            sched = json.loads(sched)
        except Exception:
            sched = {}
    if isinstance(sched, Mapping) and "rate" in sched and sched.get("rate") is not None:
        r = max(0.0, float(sched.get("rate") or 0.0))
        bps = r if r > 1.0 else r * 10_000.0
        return bps, max(0.5, float(sched.get("exponent") or 1.0))
    for k in ("fee_rate", "feeRate"):
        if mkt.get(k) is not None:
            v = float(mkt.get(k) or 0.0)
            if v >= 0.0:
                bps = v if v > 1.0 else v * 10_000.0
                return max(0.0, bps), max(0.5, float(mkt.get("feeExponent") or mkt.get("fee_exponent") or 1.0))
    if fee_type in _FEE_TYPE_FALLBACK_BPS:
        return _FEE_TYPE_FALLBACK_BPS[fee_type]
    tb_raw = mkt.get("takerBaseFee") if mkt.get("takerBaseFee") is not None else mkt.get("taker_base_fee")
    if tb_raw is not None:
        v = float(tb_raw or 0.0)
        if v > 0.0:
            bps = v if v >= 1.0 else v * 10_000.0
            return max(0.0, bps), max(0.5, float(mkt.get("feeExponent") or mkt.get("fee_exponent") or 1.0))
    if mkt.get("feesEnabled") is True:
        return (500.0, 1.0) if fee_type else (400.0, 1.0)
    return 0.0, 1.0


def _parse_json_seq(val: Any) -> List[Any]:
    if isinstance(val, (list, tuple)):
        return list(val)
    if isinstance(val, str):
        s = val.strip()
        if s.startswith("["):
            try:
                parsed = json.loads(s)
                if isinstance(parsed, list):
                    return parsed
            except Exception:
                return []
    return []


def _parse_iso_epoch(raw: Any) -> Optional[float]:
    if raw is None or raw == "":
        return None
    if isinstance(raw, (int, float)):
        f = float(raw)
        return (f / 1000.0 if f > 1e11 else f) if math.isfinite(f) and f > 0 else None
    s = str(raw).strip()
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return float(dt.timestamp())
    except Exception:
        return None


def _sf(val: Any, default: float = 0.0) -> float:
    if val in (None, ""):
        return default
    try:
        f = float(val)
        return f if math.isfinite(f) else default
    except (TypeError, ValueError):
        return default


# ---------------------------------------------------------------------------
# 1. Step 1 Deliverable: Audit of Existing DOMINUS Logical & Specialized Scanners
# ---------------------------------------------------------------------------


def audit_existing_logical_specialized_scanners() -> Dict[str, Any]:
    """
    Returns the exact forensic coverage & rule-vulnerability audit of existing DOMINUS v5.1
    modules (`riskless_protocol_v2_expansion.py`, `riskless_frontier_v3_engine.py`,
    `weather_metar_engine.py`, `tradfi_sports_zero_fee_engine.py`, `same_oracle_dominance_box.py`).
    """
    return {
        "audit_version": "DOMINUS_FULL_THROTTLE_D_TO_I_BASELINE_V1",
        "total_families_audited": 6,
        "inspected_modules": [
            "src/polymarket_research/riskless_protocol_v2_expansion.py",
            "src/polymarket_research/riskless_frontier_v3_engine.py",
            "src/polymarket_research/weather_metar_engine.py",
            "src/polymarket_research/tradfi_sports_zero_fee_engine.py",
            "src/polymarket_research/same_oracle_dominance_box.py",
            "tests/test_v51_catalog_expansion_and_qa.py",
        ],
        "families": {
            "D_cross_market_logical": {
                "existing_sleeves": ["LP2_ELECTION_AND_CONDITIONAL_IMPLICATION_DAG"],
                "missed_opportunities": [
                    "LP2 is hardcoded to 7 US 2026 midterm slugs + 7 Senate tossup state slugs; 0% coverage of other elections, geopolitics, macro, corporate, or award hierarchies.",
                    "No general cross-event formal implication (`A => B` -> `NO_A + YES_B`), conjunction-to-component (`A and B => A`), or cross-event mutual exclusion (`A perp B` -> `NO_A + NO_B`) scanner.",
                ],
                "rule_vulnerabilities_identified": [
                    "Cross-event combinations between `negRisk` slates (where event void resolves non-Other `YES=$0.00, NO=$1.00`) and standalone binaries (`50-50` `$0.50` void) suffer asymmetric void risk (`$0.50 < $1.00`) unless explicitly modeled in `Omega`.",
                    "Candidate-to-Party implication fails if a candidate runs on an independent/third-party ballot line unless party ballot rule is verified.",
                ],
            },
            "E_temporal_deadline": {
                "existing_sleeves": ["CAL1_DEADLINE_SURVIVAL_AND_SCALAR_LADDER_BOX"],
                "missed_opportunities": [
                    "`parse_cal1_monotonic_ladder_event` hard-skips ALL `negRisk == True` events (`if ev.get('negRisk'): return []`) and ALL `_COVERED_CRYPTO_PYTH_SLUG_RE` slugs.",
                    "Only inspects child markets inside a single parent Gamma event — misses 100% of cross-event deadline pairs (e.g. standalone monthly/quarterly event vs annual `'in 2026'` event).",
                    "`detect_cal1_monotonic_boxes` evaluates top-of-book `best_asks` only rather than multi-rung L2 depth walking.",
                ],
                "rule_vulnerabilities_identified": [
                    "`_parse_group_label_date_ts` stamps `23:59:59 UTC` regardless of contractual timezone (`ET`, `PT`, `UTC`, `CET`, `IRST`), risking 4h-8h cutoff inversions across mismatched timezones.",
                ],
            },
            "F_price_threshold_strike_ladders": {
                "existing_sleeves": [
                    "D1_SAME_ORACLE_DOMINANCE_BOX",
                    "EQ1_PYTH_EQUITY_DOMINANCE_BOX",
                    "CM_B3_PYTH_BARRIER_BOX",
                    "CAL1_SCALAR_ABOVE",
                ],
                "missed_opportunities": [
                    "`EQ1` only checks 14 hardcoded Pyth equity symbols during `09:30-16:00 ET`; `D1` only checks 10 RTDS crypto/metal tickers on `5m/15m/1h/4h`.",
                    "`CAL1` `SCALAR_ABOVE` only triggers on 8 title substrings and rejects all downward (`<=`, `<`, `below`, `under`) ladders and `[K1, K2)` + `>= K2` <=> `>= K1` range-plus-tail covers.",
                ],
                "rule_vulnerabilities_identified": [
                    "Range + tail covers (`[K1, K2]` vs `>= K2`) have discrete gaps (e.g., `$90k-$99k` + `$100k+` leaves `($99k, $100k)` uncovered!) or boundary overlaps at `K2` that break short-side parity unless endpoint states are modeled.",
                ],
            },
            "G_sports_outcome_structures": {
                "existing_sleeves": [
                    "DC1_DOUBLE_CHANCE_1X2_PARITY",
                    "LP_COMP1_SPORTS_TRIANGLES",
                    "LP1_NFL_EXACT_MARGIN_AND_ML_SPREAD_BOX",
                    "SP1_NBA_ZERO_FEE_BOX",
                    "SP2_NBA_ENDGAME_LOCK",
                    "SOC2_EXACT_SCORE_2D_LATTICE",
                    "TEN1_TENNIS_RETIREMENT_SAFE_SET_CORRIDOR",
                ],
                "missed_opportunities": [
                    "Narrow league/slug allowlists omit hundreds of active soccer, basketball, hockey, baseball, tennis, MMA/UFC, golf, and esports (`CS2`, `LoL`, `Dota 2`, `Valorant`) events.",
                    "No general tournament advancement hierarchy detector (`Win Title => Win Conference / Reach Final`) or universal multi-sport totals/spreads ladder scanner.",
                ],
                "rule_vulnerabilities_identified": [
                    "`LP_COMP1_SPORTS_TRIANGLES` (`NO_DRAW + YES_BTTS + YES_UNDER_1_5`) did not enforce `neg_risk` / `cancel_rule` parity or `has_us_overtime_inequality` across its 3 legs.",
                    "2-legged aggregate cup ties (UEFA/Copa) allow a team to win a 90m leg yet fail `To Advance`, and double-elimination esports brackets allow losing Upper Final while still winning Grand Final.",
                    "Tennis mid-match retirement void (`50-50`) vs advancing-winner settlement creates `$0.50` worst-case loss if mixed.",
                ],
            },
            "H_weather_measurable": {
                "existing_sleeves": ["W_PRUNE1_DEAD_NO_BOND", "W_PRUNE1_NR0_BASKET", "W_SOLAR1_POST_2351_LOCK"],
                "missed_opportunities": [
                    "`weather_metar_engine.py` only polls ~72 hardcoded airport temperature slugs (`HIGH_VOLUME_WEATHER_SERIES`), omitting new weather cities and non-temperature measurable brackets (precipitation, hurricane wind/category, earthquake count, TSA/measurable ladders).",
                    "Lacks purely contractual cross-bracket / cross-metric (`Daily Low <= Daily High` on identical station/date/unit) dominance detection.",
                ],
                "rule_vulnerabilities_identified": [
                    "Single-leg METAR-pruned `DEAD_NO` locks depend on external sensor telemetry rather than purely contractual multi-leg hedging and can face UMA disputes during ASOS `$` maintenance incidents (`KMIA` Nov 7 `D-001` / `D-006`) — must never be classified `CLASS_A` or `CLASS_B`.",
                ],
            },
            "I_duplicate_near_duplicate_markets": {
                "existing_sleeves": [],
                "missed_opportunities": [
                    "100% unimplemented in existing DOMINUS repository — zero cross-event duplicate or near-duplicate question/rule matcher existed prior to Full Throttle.",
                ],
                "rule_vulnerabilities_identified": [
                    "Near-duplicate questions across separate events frequently differ in `endDate` timezone (`23:59 UTC` vs `23:59 ET`), `negRisk` void settlement, or resolution source URL, trapping naive text-matching bots.",
                ],
            },
        },
    }


# ---------------------------------------------------------------------------
# 2. Normalized Market Adapter & Canonical Rule Signatures
# ---------------------------------------------------------------------------

_PLACEHOLDER_LABEL_RE = re.compile(
    r"(?:\bplaceholder\b|\bunnamed\b|^person\s+[a-z0-9]{1,2}$|^player\s+[a-z0-9]{1,2}$"
    r"|^candidate\s+[a-z0-9]{1,2}$|^option\s+\d+$|^team\s+[a-z0-9]{1,2}$|^tba$|^tbd$)",
    re.IGNORECASE,
)
_OTHER_LABEL_RE = re.compile(
    r"^\s*(?:other|any\s+other(?:\s+\w+)*|all\s+other(?:\s+\w+)*|field|none\s+of\s+the\s+above|someone\s+else)\s*$",
    re.IGNORECASE,
)
_URL_DOMAIN_RE = re.compile(r"https?://(?:www\.)?([a-z0-9.\-]+\.[a-z]{2,})(?:/[^\s)\"']*)?", re.IGNORECASE)
_CANCEL_TRIGGER_NEITHER_RE = re.compile(
    r"(?:cancel(?:l?ed)?|postponed|abandoned|void(?:ed)?|interrupted|suspended|halted|delayed|rescheduled|unavailable|not\s+held|no\s+goal|not\s+completed|no\s+acceptable\s+data)[^\n!?]{0,260}\b(?:resolv|settl)(?:e|es|ed)\s+(?:(?:to|as)\s+)?[\"']?neither\b"
    r"|\b(?:resolv|settl)(?:e|es|ed)\s+(?:(?:to|as)\s+)?[\"']?neither\b",
    re.IGNORECASE,
)
_CANCEL_TRIGGER_UNSAFE_RE = re.compile(
    r"(?:cancel(?:l?ed)?|postponed|abandoned|void(?:ed)?|interrupted|suspended|halted|delayed|rescheduled|unavailable|not\s+held|not\s+completed|no\s+acceptable\s+data)[^\n!?]{0,260}\b(?:(?:resolv|settl)(?:e|es|ed)\s+(?:(?:to|as)\s+)?[\"']?(?:n/a|false|worthless|unknown|undetermined)(?=\W|$)|expir(?:e|es|ed)\s+worthless\b)",
    re.IGNORECASE,
)
_CANCEL_TRIGGER_NO_RE = re.compile(
    r"(?:cancel(?:l?ed)?|postponed|abandoned|void(?:ed)?|interrupted|suspended|halted|delayed|rescheduled|unavailable|not\s+held|not\s+occur|not\s+completed|no\s+acceptable\s+data)[^\n!?]{0,260}\b(?:resolv|settl)(?:e|es|ed)\s+(?:(?:to|as)\s+)?[\"']?no\b",
    re.IGNORECASE,
)
_CANCEL_TRIGGER_YES_RE = re.compile(
    r"(?:cancel(?:l?ed)?|postponed|abandoned|void(?:ed)?|interrupted|suspended|halted|delayed|rescheduled|unavailable|not\s+held|not\s+completed|no\s+acceptable\s+data)[^\n!?]{0,260}\b(?:resolv|settl)(?:e|es|ed)\s+(?:(?:to|as)\s+)?[\"']?yes\b",
    re.IGNORECASE,
)


def _cancel_payoff_pair(tag: str) -> Tuple[float, float]:
    """Returns `(yes_payout, no_payout)` on void/abandonment for a `cancel_rule_tag`."""
    tu = str(tag or "50_50").strip().upper()
    if tu in {"NEGRISK_NO", "RESOLVE_NO", "ZERO_YES", "CANCEL_RESOLVES_NO", "CANCEL_RESOLVES_NEITHER"}:
        return 0.0, 1.0
    if tu in {"NEGRISK_YES", "RESOLVE_YES", "CANCEL_RESOLVES_YES"}:
        return 1.0, 0.0
    return 0.5, 0.5


@dataclass(frozen=True)
class CanonicalBinaryMarket:
    """Lightweight, immutable normalized binary market record for `Families D..I`."""

    market_id: str
    condition_id: str
    event_id: str
    event_slug: str
    event_title: str
    market_slug: str
    question: str
    group_item_title: str
    description: str
    resolution_source: str
    resolved_by: str
    yes_token_id: str
    no_token_id: str
    outcome_0_label: str
    outcome_1_label: str
    is_standard_yes_no: bool
    neg_risk: bool
    neg_risk_augmented: bool
    neg_risk_market_id: str
    is_other_outcome: bool
    is_placeholder_outcome: bool
    enable_order_book: bool
    accepting_orders: bool
    closed_or_archived: bool
    uma_resolution_status: str
    fee_rate_bps: float
    fee_exponent: float
    min_order_size: float
    tick_size: Optional[float]
    start_ts: Optional[float]
    end_ts: Optional[float]
    end_date_iso: str
    sports_market_type: str
    sports_line: Optional[float]
    tags: Tuple[str, ...]
    indicative_yes_price: Optional[float] = None
    indicative_no_price: Optional[float] = None
    best_ask_hint: Optional[float] = None
    liquidity_usd: float = 0.0
    volume_24h_usd: float = 0.0
    fallback_resolution_type: str = ""

    def is_d001_disputed_quarantined(self) -> bool:
        if self.market_id in FROZEN_DISPUTED_MARKET_IDS:
            return True
        return self.uma_resolution_status.lower() == "disputed"

    @property
    def cancel_rule_tag(self) -> str:
        dl = f"{self.question} {self.description}".lower()
        if ("void" in dl and "refund" in dl) or re.search(
            r"\b(?:void(?:ed|ing)?|cancel(?:l?ed|ing|lation)?)\b[^\n.!?]{0,200}\brefund(?:ed|s|ing)?\b|\brefund(?:ed|s|ing)?\b[^\n.!?]{0,200}\b(?:void(?:ed|ing)?|cancel(?:l?ed|ing|lation)?)\b",
            dl,
        ):
            return "VOID_REFUND"
        sentences = [
            s.strip()
            for s in re.split(
                r"(?<!\bvs)(?<!\bmr)(?<!\bms)(?<!\bdr)(?<!\bst)(?<!\bjr)(?<!\bsr)(?<!\betc)(?<!\b[a-z])\.(?=\s|$)|[\n!?]+",
                dl,
            )
            if s.strip()
        ]
        has_yes = any(_CANCEL_TRIGGER_YES_RE.search(s) for s in sentences)
        has_no = any(_CANCEL_TRIGGER_NO_RE.search(s) for s in sentences)
        has_neither = any(_CANCEL_TRIGGER_NEITHER_RE.search(s) for s in sentences)
        has_unsafe_cancel = any(_CANCEL_TRIGGER_UNSAFE_RE.search(s) for s in sentences)
        if has_unsafe_cancel:
            return "DIVERGENT"
        if (has_yes and (has_no or has_neither)) or (has_no and has_neither):
            return "DIVERGENT"
        # Real NegRisk outcomes like `Draw at halftime?` (`6568020`) explicitly resolve `"Yes"` on cancel/no-data!
        if has_yes:
            return "CANCEL_RESOLVES_YES"
        if has_neither:
            return "CANCEL_RESOLVES_NEITHER"
        if self.neg_risk:
            return "NEGRISK_YES" if self.is_other_outcome else "NEGRISK_NO"
        if has_no:
            return "CANCEL_RESOLVES_NO"
        return "50_50"

    @property
    def lockup_hours_estimate(self) -> Tuple[float, float]:
        now_s = time.time()
        if self.end_ts is not None and self.end_ts > now_s:
            rem_h = max(0.25, (self.end_ts - now_s) / 3600.0)
            return round(rem_h + 2.0, 3), round(rem_h + 24.0, 3)
        return 2.5, 24.0


@dataclass(frozen=True)
class DetectedOpportunity:
    """Unified output record wrapping `CandidateStructure` + `ArbitrageProofObject` + family diagnostics."""

    candidate_id: str
    family: str
    sub_type: str
    relationship_type: str
    edge_proof_status: str  # "VERIFIED_MATHEMATICAL" | "OFFICIAL_CONTRACTUAL" | "RULE_MISMATCH_REJECTED" | "NEAR_DUPLICATE_DIVERGENT" | "SENSOR_VERIFICATION_ONLY"
    market_ids: Tuple[str, ...]
    event_ids: Tuple[str, ...]
    instrument_ids: Tuple[str, ...]
    title_summary: str
    rule_compatibility_notes: Tuple[str, ...]
    divergence_or_rejection_reasons: Tuple[str, ...]
    is_dormant_near_miss: bool
    gap_to_breakeven_bps: float
    structure: CandidateStructure
    proof: ArbitrageProofObject
    metadata: Dict[str, Any] = field(default_factory=dict)

    @property
    def opportunity_class(self) -> str:
        return self.proof.opportunity_class

    def to_dict(self) -> Dict[str, Any]:
        return {
            "candidate_id": self.candidate_id,
            "family": self.family,
            "sub_type": self.sub_type,
            "relationship_type": self.relationship_type,
            "edge_proof_status": self.edge_proof_status,
            "opportunity_class": self.proof.opportunity_class,
            "is_mathematically_proven_arb": self.proof.is_mathematically_proven_arb,
            "is_atomic_or_prelocked": self.proof.is_atomic_or_prelocked,
            "d007_sub500_multileg_quarantine": self.proof.d007_sub500_multileg_quarantine,
            "execution_mode_cap": self.proof.execution_mode_cap,
            "is_dormant_near_miss": self.is_dormant_near_miss,
            "gap_to_breakeven_bps": self.gap_to_breakeven_bps,
            "market_ids": list(self.market_ids),
            "event_ids": list(self.event_ids),
            "instrument_ids": list(self.instrument_ids),
            "title_summary": self.title_summary,
            "optimal_executable_quantity": self.proof.optimal_executable_quantity,
            "gross_top_of_book_edge_per_unit": self.proof.gross_top_of_book_edge_per_unit,
            "net_executable_edge_per_unit": self.proof.net_executable_edge_per_unit,
            "min_state_net_payoff_usd": self.proof.min_state_net_payoff_usd,
            "max_state_net_payoff_usd": self.proof.max_state_net_payoff_usd,
            "expected_net_payoff_usd": self.proof.expected_net_payoff_usd,
            "worst_state_id": self.proof.worst_state_id,
            "capital_efficiency_bps_per_hr": self.proof.capital_efficiency_bps_per_hr,
            "four_value_ledger": asdict(self.proof.four_value_ledger),
            "cost_breakdown": asdict(self.proof.cost_breakdown),
            "rule_compatibility_notes": list(self.rule_compatibility_notes),
            "divergence_or_rejection_reasons": list(self.divergence_or_rejection_reasons),
            "counterexample_states": list(self.proof.counterexample_states),
            "disqualifiers": list(self.proof.disqualifiers),
            "residual_risks": list(self.proof.residual_risks),
            "proof_sha256": self.proof.proof_sha256,
            "legs": [asdict(lg) | {"action_type": lg.action_type.value} for lg in self.structure.legs],
            "metadata": dict(self.metadata),
        }


def _obj_get(obj: Any, *keys: str, default: Any = None) -> Any:
    if isinstance(obj, Mapping):
        for k in keys:
            if k in obj and obj[k] is not None:
                return obj[k]
        return default
    for k in keys:
        if hasattr(obj, k):
            val = getattr(obj, k)
            if val is not None:
                return val
    return default


def normalize_universe_to_canonical_markets(
    events_or_markets: Iterable[Any],
    *,
    skip_closed_non_disputed: bool = False,
) -> List[CanonicalBinaryMarket]:
    """
    Converts raw Gamma `events` dicts, `NormalizedEvent` objects, or flat market dicts/objects
    into deduplicated `CanonicalBinaryMarket` records.
    """
    out: List[CanonicalBinaryMarket] = []
    seen_mids: Set[str] = set()

    for item in events_or_markets or ():
        mkts_raw = _obj_get(item, "markets")
        if mkts_raw is not None and isinstance(mkts_raw, Iterable) and not isinstance(mkts_raw, (str, bytes)):
            ev_id = str(_obj_get(item, "event_id", "id", default="") or "").strip()
            ev_slug = str(_obj_get(item, "slug", "event_slug", default="") or "").strip()
            ev_title = str(_obj_get(item, "title", "event_title", default="") or "").strip()
            ev_desc = str(_obj_get(item, "description", default="") or "").strip()
            ev_res_src = str(_obj_get(item, "resolutionSource", "resolution_source", default="") or "").strip()
            ev_nr = bool(_obj_get(item, "negRisk", "enableNegRisk", "neg_risk", default=False))
            ev_aug = bool(_obj_get(item, "negRiskAugmented", "augmentedNegRisk", "neg_risk_augmented", default=False))
            ev_nrmid = str(_obj_get(item, "negRiskMarketID", "neg_risk_market_id", default="") or "").strip()
            ev_end = _obj_get(item, "endDate", "end_date_iso", "end_ts")
            ev_start = _obj_get(item, "startDate", "startTime", "createdAt", "start_ts")
            raw_tags = _obj_get(item, "tags", default=()) or ()
            tag_strs: List[str] = []
            for tg in raw_tags:
                if isinstance(tg, str):
                    tag_strs.append(tg.lower())
                elif isinstance(tg, Mapping):
                    lbl = str(tg.get("slug") or tg.get("label") or "").strip().lower()
                    if lbl:
                        tag_strs.append(lbl)
                elif hasattr(tg, "slug"):
                    tag_strs.append(str(getattr(tg, "slug") or "").lower())
            mkt_iter = list(mkts_raw)
        else:
            ev_id = str(_obj_get(item, "event_id", "eventId", default="") or "").strip()
            ev_slug = str(_obj_get(item, "event_slug", "eventSlug", "_ev_slug", default="") or "").strip()
            ev_title = str(_obj_get(item, "event_title", "eventTitle", default="") or "").strip()
            ev_desc = ""
            ev_res_src = ""
            ev_nr = False
            ev_aug = False
            ev_nrmid = ""
            ev_end = None
            ev_start = None
            tag_strs = [str(t).lower() for t in (_obj_get(item, "tags", default=()) or ()) if isinstance(t, str)]
            mkt_iter = [item]

        for m in mkt_iter:
            mid = str(_obj_get(m, "market_id", "id", default="") or "").strip()
            cid = str(_obj_get(m, "condition_id", "conditionId", default="") or "").strip()
            dedup_k = mid or cid
            if not dedup_k or dedup_k in seen_mids:
                continue
            if skip_closed_non_disputed:
                uma_fast = str(_obj_get(m, "umaResolutionStatus", "uma_resolution_status", default="") or "").strip().lower()
                if mid not in FROZEN_DISPUTED_MARKET_IDS and uma_fast != "disputed":
                    if bool(_obj_get(m, "closed", default=False) or _obj_get(m, "archived", default=False)):
                        continue

            # Extract tokens & outcomes (supporting both Gamma `clobTokenIds` and normalized `instruments`)
            toks = _parse_json_seq(_obj_get(m, "clobTokenIds", "clob_token_ids", "token_ids"))
            outs = [str(o).strip() for o in _parse_json_seq(_obj_get(m, "outcomes", "outcome_labels"))]
            instruments = _obj_get(m, "instruments")
            if (len(toks) < 2 or len(outs) < 2) and isinstance(instruments, Sequence) and len(instruments) >= 2:
                toks = [str(_obj_get(ins, "instrument_id", "token_id", default="") or "") for ins in instruments[:2]]
                outs = [str(_obj_get(ins, "outcome_label", "label", default="") or "") for ins in instruments[:2]]

            # Only binary markets have 2 complementary CTF slots; multi-slot non-binary CTF is Family B
            if len(outs) > 2 or len(toks) > 2:
                continue
            y_tok = str(toks[0]).strip() if len(toks) >= 1 else str(_obj_get(m, "yes_token_id", "yes_token", default="") or "").strip()
            n_tok = str(toks[1]).strip() if len(toks) >= 2 else str(_obj_get(m, "no_token_id", "no_token", default="") or "").strip()
            o0 = outs[0] if len(outs) >= 1 else "Yes"
            o1 = outs[1] if len(outs) >= 2 else "No"

            # Normalize standard Yes/No token ordering in case outcomes are ["No", "Yes"]
            o0_l, o1_l = o0.strip().lower(), o1.strip().lower()
            if o0_l == "no" and o1_l == "yes":
                y_tok, n_tok = n_tok, y_tok
                o0, o1 = "Yes", "No"
                o0_l, o1_l = "yes", "no"
            is_std_yn = o0_l == "yes" and o1_l == "no"

            q = str(_obj_get(m, "question", "title", default="") or "").strip()
            grp = str(_obj_get(m, "groupItemTitle", "group_item_title", default="") or "").strip()
            m_desc = str(_obj_get(m, "description", "rules", "rules_text", default="") or "").strip()
            if m_desc and ev_desc and ev_desc.lower() not in m_desc.lower():
                desc = f"{m_desc} {ev_desc}"
            else:
                desc = m_desc or ev_desc
            res_src = str(_obj_get(m, "resolutionSource", "resolution_source", default=ev_res_src) or ev_res_src).strip()
            res_by = str(_obj_get(m, "resolvedBy", "resolved_by", default="") or "").strip().lower()
            nr = bool(_obj_get(m, "negRisk", "neg_risk", default=ev_nr))
            nr_aug = bool(_obj_get(m, "negRiskAugmented", "neg_risk_augmented", default=ev_aug))
            nr_mid = str(_obj_get(m, "negRiskMarketID", "neg_risk_market_id", default=ev_nrmid) or ev_nrmid).strip()

            lbl_probe = grp or q
            is_other = bool(_obj_get(m, "negRiskOther", "is_other", "isOther", default=False) or _OTHER_LABEL_RE.match(lbl_probe))
            is_ph = bool(
                _obj_get(m, "isPlaceholder", "is_placeholder", "placeholder", default=False)
                or _PLACEHOLDER_LABEL_RE.search(grp)
                or _PLACEHOLDER_LABEL_RE.search(q)
            )

            en_ob = _obj_get(m, "enableOrderBook", "enable_order_book", default=True) is not False
            acc_ord = _obj_get(m, "acceptingOrders", "accepting_orders", default=True) is not False
            closed_arch = bool(
                _obj_get(m, "closed", default=False)
                or _obj_get(m, "archived", default=False)
                or (_obj_get(m, "active", default=True) is False)
            )
            uma_st = str(_obj_get(m, "umaResolutionStatus", "uma_resolution_status", default="") or "").strip()

            m_dict = m if isinstance(m, Mapping) else {
                "fee_rate_bps": _obj_get(m, "fee_rate_bps", "feeRateBps"),
                "fee_exponent": _obj_get(m, "fee_exponent", "feeExponent"),
                "feeType": _obj_get(m, "feeType", "fee_type"),
                "feesEnabled": _obj_get(m, "feesEnabled", "fees_enabled"),
            }
            f_bps, f_exp = extract_fee_bps_and_exponent(m_dict)
            min_sz = max(DEFAULT_MIN_ORDER_SHARES, _sf(_obj_get(m, "orderMinSize", "min_order_size"), DEFAULT_MIN_ORDER_SHARES))
            tk_raw = _obj_get(m, "orderPriceMinTickSize", "tick_size")
            tk_f = _sf(tk_raw, 0.0)
            tick_sz = tk_f if tk_f > 0.0 else None

            end_raw = _obj_get(m, "endDate", "end_date_iso", "end_ts", default=ev_end)
            start_raw = _obj_get(m, "eventStartTime", "gameStartTime", "startDate", "createdAt", "start_ts", default=ev_start)
            end_ts = _parse_iso_epoch(end_raw)
            start_ts = _parse_iso_epoch(start_raw)
            end_iso = str(end_raw or "") if not isinstance(end_raw, (int, float)) else ""

            smt = str(_obj_get(m, "sportsMarketType", "sports_market_type", default="") or "").strip().lower()
            line_raw = _obj_get(m, "line", "sports_line")
            line_f = _sf(line_raw, float("nan"))
            sp_line = line_f if math.isfinite(line_f) else None

            op_seq = _parse_json_seq(_obj_get(m, "outcomePrices", "outcome_prices"))
            ind_y = _sf(op_seq[0], -1.0) if len(op_seq) >= 1 else -1.0
            ind_n = _sf(op_seq[1], -1.0) if len(op_seq) >= 2 else -1.0
            if _obj_get(m, "outcomes") and len(_parse_json_seq(_obj_get(m, "outcomes"))) >= 2:
                raw_o0 = str(_parse_json_seq(_obj_get(m, "outcomes"))[0]).strip().lower()
                if raw_o0 == "no" and ind_y >= 0 and ind_n >= 0:
                    ind_y, ind_n = ind_n, ind_y

            ba_raw = _sf(_obj_get(m, "bestAsk", "best_ask"), -1.0)
            liq_val = max(0.0, _sf(_obj_get(m, "liquidityClob", "liquidityNum", "liquidity", "liquidity_usd"), 0.0))
            vol_24h = max(0.0, _sf(_obj_get(m, "volume24hrClob", "volume24hr", "volume_24h_usd"), 0.0))
            fb_res_type = str(_obj_get(m, "fallbackResolutionType", "fallback_resolution_type", default="") or "").strip().lower()

            seen_mids.add(dedup_k)
            out.append(
                CanonicalBinaryMarket(
                    market_id=mid or cid,
                    condition_id=cid,
                    event_id=ev_id or mid or cid,
                    event_slug=ev_slug,
                    event_title=ev_title,
                    market_slug=str(_obj_get(m, "slug", "market_slug", default="") or "").strip(),
                    question=q,
                    group_item_title=grp,
                    description=desc,
                    resolution_source=res_src,
                    resolved_by=res_by,
                    yes_token_id=y_tok,
                    no_token_id=n_tok,
                    outcome_0_label=o0,
                    outcome_1_label=o1,
                    is_standard_yes_no=is_std_yn,
                    neg_risk=nr,
                    neg_risk_augmented=nr_aug,
                    neg_risk_market_id=nr_mid,
                    is_other_outcome=is_other,
                    is_placeholder_outcome=is_ph,
                    enable_order_book=bool(en_ob),
                    accepting_orders=bool(acc_ord),
                    closed_or_archived=closed_arch,
                    uma_resolution_status=uma_st,
                    fee_rate_bps=f_bps,
                    fee_exponent=f_exp,
                    min_order_size=min_sz,
                    tick_size=tick_sz,
                    start_ts=start_ts,
                    end_ts=end_ts,
                    end_date_iso=end_iso,
                    sports_market_type=smt,
                    sports_line=sp_line,
                    tags=tuple(dict.fromkeys(tag_strs)),
                    indicative_yes_price=ind_y if 0.0 <= ind_y <= 1.0 else None,
                    indicative_no_price=ind_n if 0.0 <= ind_n <= 1.0 else None,
                    best_ask_hint=ba_raw if 0.0 < ba_raw < 1.0 else None,
                    liquidity_usd=liq_val,
                    volume_24h_usd=vol_24h,
                    fallback_resolution_type=fb_res_type,
                )
            )
    return out


def build_instrument_order_books(
    markets: Sequence[CanonicalBinaryMarket],
    raw_books: Optional[Mapping[str, Any]],
    *,
    default_fetch_ts: Optional[float] = None,
) -> Dict[str, InstrumentOrderBook]:
    """
    Normalizes either `Mapping[str, InstrumentOrderBook]` or raw CLOB `/books` `Mapping[str, dict]`
    into `Dict[str, InstrumentOrderBook]`, enriching every instrument with its market's exact
    `fee_rate_bps`, `fee_exponent`, `min_order_size`, `tick_size`, `enable_order_book`, and
    `is_placeholder` / `is_other` metadata.
    """
    src = raw_books or {}
    out: Dict[str, InstrumentOrderBook] = {}
    mkt_by_tok: Dict[str, Tuple[CanonicalBinaryMarket, str]] = {}
    for m in markets:
        if m.yes_token_id:
            mkt_by_tok[m.yes_token_id] = (m, m.outcome_0_label)
        if m.no_token_id:
            mkt_by_tok[m.no_token_id] = (m, m.outcome_1_label)

    for tok_id, bk_val in src.items():
        tid = str(tok_id).strip()
        if not tid:
            continue
        m_meta = mkt_by_tok.get(tid)
        mkt = m_meta[0] if m_meta else None
        lbl = m_meta[1] if m_meta else ""

        if isinstance(bk_val, InstrumentOrderBook):
            out[tid] = bk_val
            continue
        if isinstance(bk_val, Mapping):
            # Prefer explicit caller `timestamp_sec` / `book_timestamp_sec`; if raw CLOB `/books`
            # only carries resting-order `timestamp` and caller passed `default_fetch_ts`, use `default_fetch_ts`
            explicit_ts = bk_val.get("book_timestamp_sec") or bk_val.get("timestamp_sec") or bk_val.get("fetched_at_ts")
            ts_use = explicit_ts if explicit_ts is not None else (
                default_fetch_ts if default_fetch_ts is not None else bk_val.get("timestamp")
            )
            out[tid] = InstrumentOrderBook.from_raw(
                tid,
                bk_val,
                market_id=mkt.market_id if mkt else "",
                condition_id=mkt.condition_id if mkt else "",
                outcome_label=lbl,
                fee_rate_bps=mkt.fee_rate_bps if mkt else None,
                fee_exponent=mkt.fee_exponent if mkt else 1.0,
                tick_size=mkt.tick_size if mkt else None,
                min_order_size=mkt.min_order_size if mkt else None,
                enable_order_book=(mkt.enable_order_book and mkt.accepting_orders and not mkt.closed_or_archived) if mkt else True,
                book_timestamp_sec=_sf(ts_use, 0.0) if ts_use is not None else None,
                is_placeholder=mkt.is_placeholder_outcome if mkt else False,
                is_other=mkt.is_other_outcome if mkt else False,
            )

    # Also register disabled-orderbook markers when a market explicitly disables its orderbook
    for m in markets:
        if not m.enable_order_book:
            for tid, lbl in ((m.yes_token_id, m.outcome_0_label), (m.no_token_id, m.outcome_1_label)):
                if tid and tid not in out:
                    out[tid] = InstrumentOrderBook(
                        instrument_id=tid,
                        market_id=m.market_id,
                        condition_id=m.condition_id,
                        outcome_label=lbl,
                        enable_order_book=False,
                        fee_rate_bps=m.fee_rate_bps,
                        fee_exponent=m.fee_exponent,
                        min_order_size=m.min_order_size,
                        tick_size=m.tick_size,
                        is_placeholder=m.is_placeholder_outcome,
                        is_other=m.is_other_outcome,
                    )
    return out


# ---------------------------------------------------------------------------
# 3. Shared Rule-Signature Extractors (Authority, Timezone, Exceptions, Oracles)
# ---------------------------------------------------------------------------

_CLK_TZ_PRE = r"(?:\b|(?<=\d)|(?<=\d[ap]m)|(?<=\da\.m\.)|(?<=\dp\.m\.))"
_TZ_ABBR_PAT = r"(?:et|est|edt|utc|gmt|pt|pst|pdt|ct|cst|cdt|mt|mst|mdt|bst|cet|cest|eet|eest|jst|kst|hkt|sgt|aest|aedt)"
_TZ_EXPLICIT_PATTERNS: Tuple[Tuple[re.Pattern[str], str, str], ...] = (
    (re.compile(rf"{_CLK_TZ_PRE}(?:ET|EDT|EST|Eastern\s+(?:Daylight|Standard)?\s*Time|New\s+York\s+time)\b", re.I), "ET", "America/New_York"),
    (re.compile(rf"{_CLK_TZ_PRE}(?:PT|PDT|PST|Pacific\s+(?:Daylight|Standard)?\s*Time|Los\s+Angeles\s+time)\b", re.I), "PT", "America/Los_Angeles"),
    (re.compile(rf"{_CLK_TZ_PRE}(?:CT|CDT|Central\s+(?:Daylight|Standard)?\s*Time|Chicago\s+time)\b", re.I), "CT", "America/Chicago"),
    (re.compile(r"\bChina\s+Standard\s+Time\b", re.I), "CST_CN", "Asia/Shanghai"),
    (re.compile(rf"{_CLK_TZ_PRE}(?:MT|MDT|MST|Mountain\s+(?:Daylight|Standard)?\s*Time|Denver\s+time)\b", re.I), "MT", "America/Denver"),
    (re.compile(rf"{_CLK_TZ_PRE}(?:UTC|GMT)(?!\s*[+\-\u2212]\s*\d)|\bCoordinated\s+Universal\s+Time\b", re.I), "UTC", "UTC"),
    (re.compile(rf"{_CLK_TZ_PRE}(?:BST|British\s+Summer\s+Time)\b", re.I), "BST", "Europe/London"),
    (re.compile(rf"{_CLK_TZ_PRE}(?:CET|CEST|Central\s+European\s+(?:Summer\s+)?Time)\b", re.I), "CET", "Europe/Paris"),
    (re.compile(rf"{_CLK_TZ_PRE}(?:EET|EEST|Eastern\s+European\s+(?:Summer\s+)?Time)\b", re.I), "EET", "Europe/Helsinki"),
    (re.compile(r"(?-i:\bWET\b)|\b(?:WEST|Western\s+European\s+(?:Summer\s+)?Time)\b", re.I), "WET", "Europe/Lisbon"),
    (re.compile(r"\b(?:IRST|IRDT|Iran\s+(?:Daylight|Standard)?\s*Time)\b", re.I), "IRST", "Asia/Tehran"),
    (re.compile(rf"{_CLK_TZ_PRE}(?:JST|Japan\s+Standard\s+Time)\b", re.I), "JST", "Asia/Tokyo"),
    (re.compile(rf"{_CLK_TZ_PRE}(?:HKT|Hong\s+Kong\s+Time)\b", re.I), "HKT", "Asia/Hong_Kong"),
    (re.compile(rf"{_CLK_TZ_PRE}(?:KST|Korea\s+Standard\s+Time)\b", re.I), "KST", "Asia/Seoul"),
    (re.compile(rf"{_CLK_TZ_PRE}(?:AEST|AEDT|Australian\s+Eastern\s+(?:Daylight|Standard)?\s*Time)\b", re.I), "AET", "Australia/Sydney"),
    (re.compile(r"\b(?:NZST|NZDT|New\s+Zealand\s+(?:Daylight|Standard)?\s*Time)\b", re.I), "NZT", "Pacific/Auckland"),
    (re.compile(r"(?-i:\bART\b)|\bArgentina\s+(?:Standard\s+)?Time\b", re.I), "ART", "America/Argentina/Buenos_Aires"),
    (re.compile(r"(?-i:\bBRT\b)|\bBras[ií]lia\s+(?:Summer\s+)?Time\b", re.I), "BRT", "America/Sao_Paulo"),
    (re.compile(rf"(?-i:{_CLK_TZ_PRE}SGT\b)|\bSingapore\s+(?:Standard\s+)?Time\b", re.I), "SGT", "Asia/Singapore"),
    (re.compile(r"(?-i:\bTRT\b)|\bTurkey\s+Time\b", re.I), "TRT", "Europe/Istanbul"),
    (re.compile(r"(?-i:\bMSK\b)|\bMoscow\s+(?:Standard\s+)?Time\b", re.I), "MSK", "Europe/Moscow"),
    (re.compile(r"(?-i:\bIDT\b)|\bIsrael\s+(?:Daylight|Standard)?\s*Time\b", re.I), "IST_IL", "Asia/Jerusalem"),
    (re.compile(r"\bIndia\s+Standard\s+Time\b", re.I), "IST_IN", "Asia/Kolkata"),
    (re.compile(r"(?-i:\bGST\b)|\bGulf\s+Standard\s+Time\b", re.I), "GST", "Asia/Dubai"),
    (re.compile(r"(?-i:\bMYT\b)|\bMalaysia\s+(?:Standard\s+)?Time\b", re.I), "MYT", "Asia/Kuala_Lumpur"),
    (re.compile(r"(?-i:\bPHT\b)|\bPhilippine\s+(?:Standard\s+)?Time\b", re.I), "PHT", "Asia/Manila"),
    (re.compile(r"(?-i:\bPKT\b)|\bPakistan\s+Standard\s+Time\b", re.I), "PKT", "Asia/Karachi"),
    (re.compile(r"\bArabia\s+Standard\s+Time\b", re.I), "AST_SA", "Asia/Riyadh"),
    (re.compile(r"\bAtlantic\s+Standard\s+Time\b", re.I), "AST_CA", "America/Halifax"),
)
_CST_BARE_RE = re.compile(r"\bCST\b", re.I)
_CST_CHINA_CTX_RE = re.compile(
    r"\b(?:ZSPD|ZBAA|ZSJN|ZHCC|ZUUU|ZHHH|ZUCK|ZGGG|ZGSZ|ZSQD|RCSS|Shanghai|Beijing|Taipei|China|Jinan|Zhengzhou|Chengdu|Wuhan|Chongqing|Guangzhou|Shenzhen|Qingdao)\b",
    re.I,
)
_IST_BARE_RE = re.compile(r"(?-i:\bIST\b)")
_IST_IL_CTX_RE = re.compile(r"\b(?:LLBG|Tel\s+Aviv|Israel)\b", re.I)
_IST_IN_CTX_RE = re.compile(r"\b(?:VILK|Lucknow|India)\b", re.I)
_AST_BARE_RE = re.compile(r"(?-i:\bAST\b)")
_AST_SA_CTX_RE = re.compile(r"\b(?:OEJN|Jeddah|Saudi|Riyadh)\b", re.I)
_AST_CA_CTX_RE = re.compile(r"\bAtlantic\b", re.I)
_TZ_SIGNED_OFFSET_RE = re.compile(
    r"\b(?:UTC|GMT)\s*(?P<sign>[+\-\u2212])\s*(?P<hr>\d{1,2})(?::(?P<mn>\d{2}))?\b",
    re.I,
)
_TZ_VAGUE_TIME_RE = re.compile(
    r"\b(?:local|solar|apparent|sidereal|wall[-\s]?clock|standard|daylight(?:\s+saving)?|summer|winter|greenwich\s+mean|universal)\s+time\b",
    re.I,
)
_TZ_NON_PLACE_WORDS = frozenset({
    "the", "this", "that", "any", "first", "last", "next", "real", "full", "half",
    "extra", "stoppage", "injury", "over", "part", "prime", "settlement", "closing",
    "cutoff", "market", "start", "end", "run", "lead", "one", "some", "all", "long",
    "short", "every", "each", "same", "good", "high", "hard", "due", "record", "double",
    "night", "day", "resolution", "elapsed", "total", "average", "mean", "exact", "official",
    "no", "time", "question", "advance", "line", "place", "order", "effect",
})
_TZ_CAP_PLACE_TIME_RE = re.compile(r"(?-i:\b([A-Z][a-z]{2,}(?:\s+[A-Z][a-z]{2,}){0,2})\s+time\b)")
_TZ_PREP_TIME_RE = re.compile(r"\b(?:in|per|at)\s+(?:the\s+)?([a-z]{2,})\s+time\b", re.I)
_PAYOUT_VERB_OR_OP_PAT = (
    r"(?:(?:\b(?:resolv(?:e|es|ed)|settl(?:e|es|ed)|count(?:s|ed)?|pa(?:y|ys|id|ying)(?:\s+out)?|"
    r"yield(?:s|ed|ing)?|return(?:s|ed|ing)?|redeem(?:s|ed|ing)?|refund(?:s|ed|ing)?|award(?:s|ed|ing)?|worth|"
    r"forfeit(?:s|ed|ing)?|nullif(?:y|ies|ied)|disqualif(?:y|ies|ied)|void(?:s|ed)?|invalidat(?:e|es|ed)|"
    r"payout(?:\s+is)?|payoff(?:\s+is)?|is|are|was|were|be|will\s+be|remains?)\b\s*)"
    r"|(?:(?<!\bstrike\s)(?<!\bprice\s)(?<!\btarget\s)(?<!\blevel\s)(?!(?<=\d):\d{2}):|=|->|=>)\s*)"
    r"(?:(?:as|to|at|for|an?|the)\s+|(?:resolved|settled|paid(?:\s+out)?|redeemed|refunded)\s+(?:as|to|at|for)\s+)*"
)
_STRICT_PAYOUT_VERB_OR_OP_PAT = (
    r"(?:(?:\b(?:pa(?:y|ys|id|ying)(?:\s+out)?|yield(?:s|ed|ing)?|return(?:s|ed|ing)?|redeem(?:s|ed|ing)?|refund(?:s|ed|ing)?|award(?:s|ed|ing)?|worth|"
    r"forfeit(?:s|ed|ing)?|nullif(?:y|ies|ied)|disqualif(?:y|ies|ied)|void(?:s|ed)?|invalidat(?:e|es|ed)|"
    r"payout(?:\s+is)?|payoff(?:\s+is)?|settl(?:e|es|ed)(?:\s+(?:at|for|as|to))?|resolv(?:e|es|ed)(?:\s+(?:at|for|as|to))?)\b\s*)"
    r"|(?:(?<!\bstrike\s)(?<!\bprice\s)(?<!\btarget\s)(?<!\blevel\s)(?<!\brate\s)(?<!\bcpi\s)(?<!\byield\s)(?!(?<=\d):\d{2}):|=|->|=>)\s*)"
    r"(?:(?:as|to|at|for|an?|the)\s+|(?:resolved|settled|paid(?:\s+out)?|redeemed|refunded)\s+(?:as|to|at|for)\s+)*"
)
_PAYOUT_UNIT_GUARD_PAT = (
    r"(?!\s*(?:°|degrees?\b|[fc]\b|%|percent(?:age)?(?=\W|$)|inches?|inch|in\.|mm|cm|bps|basis\s+points|"
    r"trillion|billion|million|thousand|[kmbt]\b|"
    r"or\s+(?:higher|above|more|greater|lower|below|less)|"
    r"and\s+|inclusive|excluded|exclusive))"
)
_PAYOUT_UNIT_GUARD_NO_PCT_PAT = (
    r"(?!\s*(?:°|degrees?\b|[fc]\b|inches?|inch|in\.|mm|cm|bps|basis\s+points|"
    r"trillion|billion|million|thousand|[kmbt]\b|"
    r"or\s+(?:higher|above|more|greater|lower|below|less)|"
    r"and\s+|inclusive|excluded|exclusive))"
)
_PCT_PAYOUT_VAL_PAT = r"(?:0(?:\.0+)?|(?!100(?:\.0+)?(?:\s*(?:%|percent(?:age)?(?=\W|$))))\d+(?:\.\d+)?)\s*(?:%|percent(?:age)?(?=\W|$))(?!\s*or\s+(?:higher|above|more|greater|lower|below|less))"
_FRAC_PAYOUT_VAL_PAT = r"(?:[1-9]\d*\s*/\s*[1-9]\d*(?=\W|$)|[\u00bc-\u00be\u2150-\u215e])"
_CENTS_VAL_PAT = r"(?<!°)(?<![\d.])\d+(?:\.\d+)?(?:\s*(?:cents?\b|¢)|(?-i:c(?=\W|$)))"
_NONBINARY_PAYOUT_RE = re.compile(
    rf"{_PAYOUT_VERB_OR_OP_PAT}"
    rf"(?:\$?0\.(?!0+\b)\d+(?=\W|$){_PAYOUT_UNIT_GUARD_PAT}"
    rf"|{_CENTS_VAL_PAT})"
    rf"|{_STRICT_PAYOUT_VERB_OR_OP_PAT}(?:{_PCT_PAYOUT_VAL_PAT}|{_FRAC_PAYOUT_VAL_PAT}|\$?0\.(?!0+\b)\d+(?=\W|$){_PAYOUT_UNIT_GUARD_NO_PCT_PAT})"
    rf"|(?<!\$)(?<![\d.])0\.(?!0+\b)\d+(?=\W|$){_PAYOUT_UNIT_GUARD_PAT}"
    rf"|(?<!°)(?:^|\W)\d+(?:\.\d+)?\s*cents?\b|¢|(?<!°)(?-i:(?:^|\W)\d+(?:\.\d+)?c(?=\W|$))"
    rf"|(?:^|\W)(?:{_PCT_PAYOUT_VAL_PAT}\s+(?:payout|payoff|settlement|return|yield|value|shares?|resolution|outcome)\b|{_FRAC_PAYOUT_VAL_PAT})"
    rf"|(?:^|\W)(?:n/a|unknown|undetermined)(?=\W|$)"
    rf"|\b(?:worth\s+nothing|forfeit(?:s|ed|ing)?|nullif(?:y|ies|ied)|disqualif(?:y|ies|ied)|"
    rf"push(?:es|ed|ing)?|tie[sd]?|tying|draws?|drawn|half(?!\s*[-\s]?degrees?\b)|worthless)\b",
    re.I,
)
_ZERO_PAYOFF_CLAUSE_RE = re.compile(
    rf"{_PAYOUT_VERB_OR_OP_PAT}"
    rf"(?:[\"']?(?:false|zero|nothing|nil|none|worthless|n/a|unknown|undetermined|50[\s/-]*50|half(?!\s*[-\s]?degrees?\b)|push(?:es|ed|ing)?|tie[sd]?|tying|draws?|drawn)(?=\W|$)"
    rf"|\$0(?:\.\d+)?(?=\W|$){_PAYOUT_UNIT_GUARD_PAT}"
    rf"|(?<![\d.])0(?:\.\d+)?(?=\W|$){_PAYOUT_UNIT_GUARD_PAT}"
    rf"|{_CENTS_VAL_PAT})"
    rf"|{_STRICT_PAYOUT_VERB_OR_OP_PAT}(?:{_PCT_PAYOUT_VAL_PAT}|{_FRAC_PAYOUT_VAL_PAT}|\$?0(?:\.\d+)?(?=\W|$){_PAYOUT_UNIT_GUARD_NO_PCT_PAT})"
    rf"|(?:^|\W)(?:no|zero|nothing|nil|worthless|\$0(?:\.\d+)?|0(?:\.\d+)?|{_PCT_PAYOUT_VAL_PAT}|{_FRAC_PAYOUT_VAL_PAT})\s+(?:resolution|outcome|pay(?:out|off)|settlement|return|yield|value|shares?)\b"
    rf"|(?:^|\W)(?:{_FRAC_PAYOUT_VAL_PAT}|n/a(?=\W|$))"
    rf"|\b(?:worth\s+nothing|forfeit(?:s|ed|ing)?|nullif(?:y|ies|ied)|disqualif(?:y|ies|ied)|refund(?:s|ed)?|worthless)\b",
    re.I,
)
_DESC_PROMO_NEG_RE = re.compile(
    r"\b(?:not|cannot|never|neither|nor|without|exclud\w*|exclusiv\w*|unless|except\w*|other\s+than|"
    r"non[-\s]?inclusive|false|nothing|nil|none|worthless|unknown|undetermined|void\w*|invalid\w*|ineligibl\w*|disqualif\w*|nullif\w*|forfeit\w*|zeroed|fail(?:s|ed|ing)?\s+to|"
    r"50[\s/-]*50|half(?!\s*[-\s]?degrees?\b)|push(?:es|ed|ing)?|tie[sd]?|tying|draws?|drawn|refund\w*|"
    r"strictly\s*(?:(?:above|over|below|under|greater|higher|more|less|lower|between)\b|[<>]))\b"
    rf"|(?<!\$)(?<![\d.])0\.(?!0+\b)\d+(?=\W|$){_PAYOUT_UNIT_GUARD_PAT}"
    r"|(?<!°)(?:^|\W)\d+(?:\.\d+)?\s*(?:cents?\b|¢(?=\W|$))|(?<!°)(?-i:(?:^|\W)\d+(?:\.\d+)?c(?=\W|$))"
    rf"|(?:^|\W)(?:{_FRAC_PAYOUT_VAL_PAT}|n/a(?=\W|$))"
    r"|n['’]t\b"
    rf"|{_PAYOUT_VERB_OR_OP_PAT}"
    rf"(?:[\"']?(?:no|false|zero|nothing|nil|none|worthless|n/a|unknown|undetermined|50[\s/-]*50|half(?!\s*[-\s]?degrees?\b)|push(?:es|ed|ing)?|tie[sd]?|tying|draws?|drawn)(?=\W|$)"
    rf"|\$0(?:\.\d+)?(?=\W|$){_PAYOUT_UNIT_GUARD_PAT}"
    rf"|(?<![\d.])0(?:\.\d+)?(?=\W|$){_PAYOUT_UNIT_GUARD_PAT}"
    rf"|{_CENTS_VAL_PAT})"
    rf"|{_STRICT_PAYOUT_VERB_OR_OP_PAT}(?:{_PCT_PAYOUT_VAL_PAT}|{_FRAC_PAYOUT_VAL_PAT}|\$?0(?:\.\d+)?(?=\W|$){_PAYOUT_UNIT_GUARD_NO_PCT_PAT})"
    rf"|(?:^|\W)(?:no|zero|nothing|nil|worthless|\$0(?:\.\d+)?|0(?:\.\d+)?|{_PCT_PAYOUT_VAL_PAT}|{_FRAC_PAYOUT_VAL_PAT})\s+(?:resolution|outcome|pay(?:out|off)|settlement|return|yield|value|shares?)\b"
    r"|\bno\s+if\b",
    re.I,
)
_BOUNDARY_WORD_RE = re.compile(
    r"\b(?:exact(?:ly)?|equal(?:s|\s+to)?|tie|boundary|endpoint|same\s+(?:price|value|temp(?:erature)?|level))\b",
    re.I,
)
_LINKING_VERB_OPT_RE = r"(?:\s+(?:is|are|be|was|were|will\s+be|remains?|counts?\s+as))?"
_DESC_CANON_CANCEL_BOILERPLATE_RE = re.compile(
    r"^\s*(?:note\s*:\s*)?(?:in\s+the\s+event\s+(?:of|that)\s+)?"
    r"(?:(?:if\s+(?:the\s+)?(?:event|market|game|match|contest|race|session|trading|exchange|source|oracle)?\s*"
    r"(?:is\s+)?(?:cancel(?:l?ed)?|postponed|abandoned|suspended|interrupted|halted|delayed|rescheduled|unavailable|void(?:ed)?|not\s+completed|not\s+held|no\s+acceptable\s+data)"
    r"(?:\s+or\s+(?:cancel(?:l?ed)?|postponed|abandoned|suspended|interrupted|halted|delayed|rescheduled|unavailable|void(?:ed)?|not\s+completed|not\s+held))*)"
    r"|(?:cancel(?:l?ed)?|postponed|abandoned|interrupted|halted|void(?:ed)?))\s*,?\s*"
    r"(?:this\s+market\s+)?(?:will\s+)?(?:void(?:\s+and\s+refund(?:\s+shares)?)?"
    r"|resolv(?:e|es|ed)\s+(?:to\s+|as\s+)?(?:yes|no|50[\s/-]*50))\s*$",
    re.I,
)
_DESC_NO_SUBSPLIT_RE = re.compile(
    r",\s*(?=(?:(?:and|or)\s+)?(?:\b(?:below|under|above|over|less\s+than|lower\s+than|greater\s+than|higher\s+than|more\s+than|"
    r"at\s+or\s+(?:below|above)|otherwise|else|if|resolv(?:e|es|ed)|settl(?:e|es|ed)|counts?|pays?)\b|<=|>=|<|>))",
    re.I,
)


_DLS_INEQ_TRANS = str.maketrans({
    "\u2a7d": "\u2264", "\u2266": "\u2264",
    "\u2a7e": "\u2265", "\u2267": "\u2265",
})


def _canon_desc_text_for_guards(text: str) -> str:
    s = str(text or "")
    s = re.sub(r"[\u200b-\u200f\ufeff\u00ad\u2060]+", "", s)
    s = s.translate(_DLS_INEQ_TRANS).translate(str.maketrans({
        "\u2212": "-", "\u2010": "-", "\u2011": "-", "\u2012": "-", "\u2013": "-", "\u2014": "-", "\u2015": "-",
        "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u00a0": " ",
    }))
    return re.sub(r"\s+", " ", s).strip()


_DLS_OUT_SUBJ_WORD_PAT = (
    r"(?:(?!(?:if|when|where|whenever|unless|while|whereas|provided|assuming|"
    r"at|for|on|by|below|under|above|over|less|lower|greater|higher|more|"
    r"between|from|to|until|thru|through|exact(?:ly)?|equal(?:s|\s+to)?)\b)[a-z]+(?:'s)?\s+)"
)
_DLS_OUT_VERB_PAT = (
    r"(?:(?:will|shall|does|would|can|may)\s+)?"
    r"(?:resolv(?:e|es|ed)|settl(?:e|es|ed)|count(?:s|ed)?|pa(?:y|ys|id)(?:\s+out)?|"
    r"yield(?:s|ed)?|return(?:s|ed)?|redeem(?:s|ed)?|worth|is|are|be|will\s+be)\s+"
    r"(?:as\s+|to\s+|at\s+|for\s+|an?\s+|the\s+|(?:resolved|settled|paid(?:\s+out)?)\s+(?:as|to|at|for)\s+)*"
)
_DLS_OUT_TOK_PAT = r"(?:yes|true|no|false|zero|(?<![\d.,])\$?[01](?:\.0+)?(?![\d.])(?!\s*/\s*\d))"
_DLS_OUTCOME_OR_VERB_RE = re.compile(
    r"\b(?:yes|true|no|false|zero|resolv\w*|settl\w*|pa(?:y|ys|id)|yield\w*|return\w*|redeem\w*|worth)\b|(?<![\d.,])\$?[01](?:\.0+)?(?![\d.])",
    re.I,
)


_DLS_OUTCOME_HEAD_RE = re.compile(
    rf"^\s*(?:note\s*:\s*)?(?:(?:this|the)\s+)?(?:"
    rf"{_DLS_OUT_SUBJ_WORD_PAT}{{0,3}}{_DLS_OUT_VERB_PAT}{_DLS_OUT_TOK_PAT}"
    rf"|(?:(?:market|contract|question|position|outcome|result|payout|payoff|settlement|return|resolution)\s*[:=]\s*)?"
    rf"(?:yes|true|no|false|zero)(?!\s+(?:shares?|tokens?|contracts?|position|side|holders?|later|earlier|more|less|higher|lower|greater|fewer|other)\b)"
    rf"|(?:market|contract|question|position|outcome|result|payout|payoff|settlement|return|resolution)\s*[:=]\s*\$?[01](?:\.0+)?(?![\d.])(?!\s*/\s*\d)"
    rf")(?:\s+(?:payout|payoff|settlement|return|resolution))?(?=\W|$)",
    re.I,
)
_DLS_ATTR_TZ_PREP_RE = re.compile(
    r"^(?:per|via|by|in|at|as|on|for|with|through|thru|under|using|"
    r"based\s+on|according\s+to|from|during|"
    r"only\s+(?:per|via|by|in|at|as|on|for|with|through|thru|under|using|based\s+on|according\s+to|from|during))\b",
    re.I,
)
_DLS_OUTCOME_COND_OR_THRESH_RE = re.compile(
    r"\b(?:if|when|where|whenever|unless|provided|assuming|except\w*|otherwise|else|satisf(?:y|ies|ied)|"
    r"above|below|over|under|greater|higher|more|less|lower|least|most|exceed\w*|between|"
    r"inclusive|exclusive|excluded|excluding|not\s+includ\w*|non[-\s]?inclusive|exact(?:ly)?|equal(?:s|\s+to)?|"
    r"strictly|bound|endpoint|reach(?:es)?|hit(?:s)?|touch(?:es)?|dip(?:s)?|drop(?:s)?|fall(?:s)?|"
    r"inches|inch|mm|cm)\b|[><≤≥⩾⩽≧≦\u2a00-\u2aff$%°]|\b\d{1,3}(?:,\d{3})+"
    r"|(?:(?:\b(?:at|for|on|with|as|by)\b|,)\s*)(?!20\d{2}(?![\d.]))(?!(?:1|5|15|30)m\b|(?:1|4)h\b)-?\d+(?:\.\d+)?(?![\d.]|[:/\-]\d|\s*(?:a\.?m\.?|p\.?m\.?)\b|\s*(?:st|nd|rd|th)?\s*(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)\b)",
    re.I,
)
_DLS_OBS_SPEC_NOUN_RE = re.compile(
    r"\b(?:candle|snapshot|summary|observation|observations|report|reports|announcement|statement|"
    r"fdv|market\s+cap(?:italization)?|close\s+price|closing\s+(?:price|snapshot)|settlement\s+price|"
    r"spot\s+price|1m|1-minute|5m|15m|1h|4h|tenths?|t-group)\b",
    re.I,
)
_DLS_NON_OUTCOME_FRAG_COMP_RE = re.compile(
    r"\b(?:above|below|over|under|greater|higher|more|less|lower|least|most|exceed\w*|"
    r"strictly|between|range|inclusive|including|exclusive|excluded|excluding|not\s+includ\w*|bound|endpoint|"
    r"reach(?:es)?|hit(?:s)?|touch(?:es)?|dip(?:s)?|drop(?:s)?|fall(?:s)?)\b|[><≤≥\u2a00-\u2aff]",
    re.I,
)


def _is_unconditioned_outcome_fragment_dls(seg: str, *, allow_obs_spec: bool = True) -> bool:
    s = (seg or "").translate(_DLS_INEQ_TRANS).strip()
    if not s:
        return False
    if _STANDALONE_OUTCOME_PREFIX_RE.match(s):
        return True
    m_head = _DLS_OUTCOME_HEAD_RE.match(s)
    if not m_head:
        return False
    tail = s[m_head.end():].strip(" ,:.")
    while tail:
        t_next = tail.lstrip(" -\u2013\u2014\u2212").strip(" ,:")
        if len(t_next) >= 2 and t_next[0] in ("(", "["):
            open_ch = t_next[0]
            close_ch = ")" if open_ch == "(" else "]"
            depth = 0
            match_idx = -1
            for i_ch, ch in enumerate(t_next):
                if ch == open_ch:
                    depth += 1
                elif ch == close_ch:
                    depth -= 1
                    if depth == 0:
                        match_idx = i_ch
                        break
            if match_idx > 0:
                if match_idx == len(t_next) - 1:
                    t_next = t_next[1:-1].strip(" ,:")
                else:
                    inner = t_next[1:match_idx].strip(" ,:")
                    rest = t_next[match_idx + 1:].strip(" ,:")
                    if (
                        inner
                        and _DLS_ATTR_TZ_PREP_RE.match(inner)
                        and not _DLS_OUTCOME_COND_OR_THRESH_RE.search(inner)
                        and (allow_obs_spec or not _DLS_OBS_SPEC_NOUN_RE.search(inner))
                    ):
                        t_next = rest
        if t_next == tail:
            break
        tail = t_next
    if not tail:
        return True
    if not _DLS_ATTR_TZ_PREP_RE.match(tail):
        return False
    if _DLS_OUTCOME_COND_OR_THRESH_RE.search(tail):
        return False
    if (not allow_obs_spec) and _DLS_OBS_SPEC_NOUN_RE.search(tail):
        return False
    return True


def _dls_merge_fragment_list(raw_segs: Sequence[str]) -> List[str]:
    """Merges standalone/unconditioned outcome fragments (`Resolves YES`, `Resolves YES per Binance`, `Payout is $0`, etc.) with adjacent condition fragments in both `[cond, outcome]` and `[outcome, cond]` orders."""
    filtered = [s.strip() for s in raw_segs if s and s.strip()]
    pass1: List[str] = []
    for seg in filtered:
        if (
            pass1
            and not _DESC_CANON_CANCEL_BOILERPLATE_RE.match(seg)
            and _is_unconditioned_outcome_fragment_dls(seg)
            and not _DESC_CANON_CANCEL_BOILERPLATE_RE.match(pass1[-1])
            and not _is_unconditioned_outcome_fragment_dls(pass1[-1])
            and not _DLS_OUTCOME_OR_VERB_RE.search(pass1[-1])
        ):
            pass1[-1] = f"{pass1[-1]}, {seg}"
        else:
            pass1.append(seg)
    pass2: List[str] = []
    idx = 0
    while idx < len(pass1):
        cur = pass1[idx]
        if (
            idx + 1 < len(pass1)
            and not _DESC_CANON_CANCEL_BOILERPLATE_RE.match(cur)
            and _is_unconditioned_outcome_fragment_dls(cur)
            and not _DESC_CANON_CANCEL_BOILERPLATE_RE.match(pass1[idx + 1])
            and not _DLS_OUTCOME_OR_VERB_RE.search(pass1[idx + 1])
            and not re.search(r"\b(?:upper|lower)\s+(?:bound|endpoint)\b", pass1[idx + 1], re.I)
        ):
            pass1[idx + 1] = f"{cur}, {pass1[idx + 1]}"
            idx += 1
            continue
        pass2.append(cur)
        idx += 1
    return pass2


def _iter_desc_clauses_with_parens(desc_txt: str) -> List[str]:
    out: List[str] = []
    for cl in re.split(r"\.(?!\d)|[!?;|\n]", desc_txt):
        cs = cl.strip()
        if cs:
            out.append(cs)
    for pm in re.finditer(r"\(([^)]*)\)", desc_txt):
        ps = pm.group(1).strip()
        if ps:
            out.append(ps)
    return out


def _iter_dls_merged_clauses_with_parens(desc_txt: str) -> List[str]:
    outer = _dls_merge_fragment_list(re.split(r"\.(?!\d)|[!?;\n|~\u2022]", desc_txt))
    parens: List[str] = []
    for pm in re.finditer(r"\(([^)]*)\)", desc_txt):
        ps = pm.group(1).strip()
        if ps:
            parens.extend(_dls_merge_fragment_list(re.split(r"\.(?!\d)|[!?;\n|~\u2022]", ps)))
    return outer + parens


def _has_boundary_excl_or_neg(desc_txt: str, vp_pat: str, direction: str) -> bool:
    desc_txt = (desc_txt or "").translate(_DLS_INEQ_TRANS)
    opp_pre = (
        r"(?:(?<!at\s)(?<!equal\s)(?<!to\s)(?<!or\s)\b(?:below|under|less\s+than|lower\s+than)\s*|(?<![<>!=])<(?!=)\s*)"
        if direction == "UP"
        else r"(?:(?<!at\s)(?<!equal\s)(?<!to\s)(?<!or\s)\b(?:above|over|greater\s+than|higher\s+than|more\s+than)\s*|(?<![-<>!=])>(?!=)\s*)"
    )
    same_strict_re = (
        r"\bstrictly\s*(?:(?:above|over|greater\s+than|higher\s+than|more\s+than)\b|>=?|≥|⩾)"
        if direction == "UP"
        else r"\bstrictly\s*(?:(?:below|under|less\s+than|lower\s+than)\b|<=?|≤|⩽)"
    )
    excl_re = re.compile(
        rf"(?:exclusive\s+of|not\s+inclusive\s+of|excluding|not\s+including|excludes?)\s+(?:exact(?:ly)?\s+)?{vp_pat}"
        rf"|(?:exact(?:ly)?\s+)?{vp_pat}(?:\s*\(\s*|{_LINKING_VERB_OPT_RE}\s+)(?:exclusive|excluded|not\s+inclusive|not\s+included|non[-\s]?inclusive)\b"
        rf"|{vp_pat}\s+(?:will|shall|does)\s+not\s+(?:be\s+included|count)\b",
        re.I,
    )
    vp_re = re.compile(vp_pat, re.I)
    opp_vp_re = re.compile(rf"{opp_pre}{vp_pat}", re.I)
    exact_vp_re = re.compile(
        rf"(?:exact(?:ly)?|equal(?:s|\s+to)?|at\s+or\s+equal\s+to)\s+{vp_pat}|{vp_pat}\s+exact(?:ly)?\b",
        re.I,
    )
    incl_disj_vp_re = re.compile(
        rf"(?:\bor\b|\band\b|,|\(|\binclud(?:e|es|ed|ing)\b|\binclusive\s+of\b)\s*(?:\(\s*)?(?:exact(?:ly)?\s*)?{vp_pat}",
        re.I,
    )
    for cl_raw in _dls_merge_fragment_list(re.split(r"\.(?!\d)|[!?;\n|~\u2022]", desc_txt)):
        cl = cl_raw.strip()
        if not cl or _DESC_CANON_CANCEL_BOILERPLATE_RE.match(cl):
            continue
        sub_clauses = [sc for sc, _ in _dls_split_subclauses(cl) if sc]
        for idx_sc, sub_cl in enumerate(sub_clauses):
            has_neg_sc = bool(_DESC_PROMO_NEG_RE.search(sub_cl))
            if not has_neg_sc:
                if (
                    idx_sc > 0
                    and _DESC_PROMO_NEG_RE.search(sub_clauses[idx_sc - 1])
                    and not re.search(r"\b(?:yes|true|otherwise|else|resolv(?:e|es|ed)|settl(?:e|es|ed)|pa(?:y|ys|id)|counts?|wins?|satisf(?:y|ies|ied)|qualif(?:y|ies|ied))\b|\$?1(?:\.0+)?(?![\d.])", sub_cl, re.I)
                    and not re.search(r"\b(?:yes|true)\b", sub_clauses[idx_sc - 1], re.I)
                ):
                    has_neg_sc = True
                elif (
                    idx_sc + 1 < len(sub_clauses)
                    and _DESC_PROMO_NEG_RE.search(sub_clauses[idx_sc + 1])
                    and not re.search(r"\b(?:yes|true|otherwise|else|resolv(?:e|es|ed)|settl(?:e|es|ed)|pa(?:y|ys|id)|counts?|wins?)\b", sub_cl, re.I)
                    and not re.search(r"\b(?:yes|true)\b", sub_clauses[idx_sc + 1], re.I)
                ):
                    has_neg_sc = True
            is_opp_no_sc = bool(
                has_neg_sc
                and opp_vp_re.search(sub_cl)
                and not re.search(r"\b(?:yes|true)\b", sub_cl, re.I)
            )
            if excl_re.search(sub_cl) and not is_opp_no_sc:
                return True
            if re.search(same_strict_re, sub_cl, re.I) and not re.search(rf"\bnot\s+{same_strict_re}", sub_cl, re.I):
                return True
            if not has_neg_sc:
                continue
            if _BOUNDARY_WORD_RE.search(sub_cl) and (vp_re.search(sub_cl) or not opp_vp_re.search(sub_cl)):
                return True
            if incl_disj_vp_re.search(sub_cl):
                return True
            sub_cl_m = _ZERO_PAYOFF_CLAUSE_RE.sub(" ", sub_cl)
            sub_cl_opp = opp_vp_re.sub(" ", excl_re.sub(" ", sub_cl_m) if is_opp_no_sc else sub_cl_m)
            if vp_re.search(sub_cl_m) and (exact_vp_re.search(sub_cl_m) or vp_re.search(sub_cl_opp)):
                return True
    return False


def _has_unnegated_desc_promo(desc_txt: str, pat_str: str, boundary_pat: Optional[str] = None) -> bool:
    desc_txt = (desc_txt or "").translate(_DLS_INEQ_TRANS)
    desc_no_paren = re.sub(r"\([^)]*\)", " ", desc_txt)
    if not re.search(pat_str, desc_no_paren, re.I):
        return False
    promo_dir = "UP" if re.search(r"higher|above|more|greater|>=|≥|\+", pat_str) else "DN"
    if boundary_pat and _has_boundary_excl_or_neg(desc_txt, boundary_pat, promo_dir):
        return False
    sentences = re.split(r"\.(?!\d)|[!?]", desc_txt)
    matched_idxs = [i for i, c in enumerate(sentences) if re.search(pat_str, re.sub(r"\([^)]*\)", " ", c), re.I)]
    if not matched_idxs:
        return False
    opp_prefix = (
        r"(?:(?<!at\s)(?<!equal\s)(?<!to\s)(?<!or\s)\b(?:below|under|less\s+than|lower\s+than)\s*|(?<![<>!=])<(?!=)\s*)"
        if promo_dir == "UP"
        else r"(?:(?<!at\s)(?<!equal\s)(?<!to\s)(?<!or\s)\b(?:above|over|greater\s+than|higher\s+than|more\s+than)\s*|(?<![-<>!=])>(?!=)\s*)"
    )
    for i in matched_idxs:
        for sub_s in _DESC_NO_SUBSPLIT_RE.split(sentences[i]):
            if re.search(pat_str, re.sub(r"\([^)]*\)", " ", sub_s), re.I) and _DESC_PROMO_NEG_RE.search(sub_s):
                return False
        if i + 1 < len(sentences):
            nxt = sentences[i + 1].strip()
            if re.match(r"^(?:no|not|never|false)\b", nxt, re.I):
                return False
            if _DESC_PROMO_NEG_RE.search(nxt) and (
                _BOUNDARY_WORD_RE.search(nxt)
                or (
                    boundary_pat
                    and re.search(boundary_pat, nxt, re.I)
                    and re.search(boundary_pat, re.sub(rf"{opp_prefix}{boundary_pat}", " ", nxt, flags=re.I), re.I)
                )
            ):
                return False
    for cl in _iter_desc_clauses_with_parens(desc_txt):
        for sub_cl in _DESC_NO_SUBSPLIT_RE.split(cl):
            if _DESC_PROMO_NEG_RE.search(sub_cl):
                if _BOUNDARY_WORD_RE.search(sub_cl):
                    return False
                if boundary_pat and re.search(boundary_pat, sub_cl, re.I) and re.search(pat_str, sub_cl, re.I):
                    return False
    return True


def _has_strict_ineq_in_desc(desc_txt: str, vp_pat: str, direction: str, *, check_same: bool = True) -> bool:
    desc_txt = (desc_txt or "").translate(_DLS_INEQ_TRANS)
    same_strict = (
        rf"(?:(?<![-<>!=])>(?!=)\s*{vp_pat}|(?<!at\s)(?<!equal\s)(?<!to\s)(?<!or\s)\b(?:above|over|exceed(?:s|ing)?|in\s+excess\s+of|greater\s+than|higher\s+than|more\s+than)\s+{vp_pat})(?!\s*(?:or\s+(?:higher|above|more|greater|equal(?:\s+to)?)|>=|≥))"
        if direction == "UP"
        else rf"(?:(?<![<>!=])<(?!=)\s*{vp_pat}|(?<!at\s)(?<!equal\s)(?<!to\s)(?<!or\s)\b(?:below|under|less\s+than|lower\s+than)\s+{vp_pat})(?!\s*(?:or\s+(?:lower|below|less|equal(?:\s+to)?)|<=|≤))"
    )
    opp_strict = (
        rf"(?:(?<![<>!=])<=?(?!=)\s*{vp_pat}|≤\s*{vp_pat}|\b(?:at\s+most|at\s+or\s+(?:below|lower|less)|equal\s+to\s+or\s+(?:below|lower|less)|(?:less|lower)\s+than\s+or\s+equal\s+to|below|under|less\s+than|lower\s+than)\s+{vp_pat}|{vp_pat}\s*,?\s*(?:or|and)\s+(?:lower|below|less|under|down)\b(?!\s+(?:than\b|\$?-?\d)))"
        if direction == "UP"
        else rf"(?:(?<![-<>!=])>=?(?!=)\s*{vp_pat}|≥\s*{vp_pat}|\b(?:at\s+least|at\s+or\s+(?:above|higher|greater|more)|equal\s+to\s+or\s+(?:above|higher|greater|more)|(?:greater|higher|more)\s+than\s+or\s+equal\s+to|above|over|exceed(?:s|ing)?|in\s+excess\s+of|greater\s+than|higher\s+than|more\s+than)\s+{vp_pat}|{vp_pat}\s*(?:\+|,?\s*(?:or|and)\s+(?:higher|above|more|greater|over|up|beyond)\b(?!\s+(?:than\b|\$?-?\d))))"
    )
    for cl in _iter_desc_clauses_with_parens(desc_txt):
        if _DESC_CANON_CANCEL_BOILERPLATE_RE.match(cl):
            continue
        sub_cls = _DESC_NO_SUBSPLIT_RE.split(cl)
        for idx_sc, sub_cl in enumerate(sub_cls):
            if check_same and re.search(same_strict, sub_cl, re.I):
                return True
            if re.search(opp_strict, sub_cl, re.I) and not _DESC_PROMO_NEG_RE.search(sub_cl):
                if (
                    idx_sc + 1 < len(sub_cls)
                    and _DESC_PROMO_NEG_RE.search(sub_cls[idx_sc + 1])
                    and not re.search(r"\b(?:yes|true)\b", sub_cl, re.I)
                    and not re.search(r"\b(?:otherwise|else|if|when|where|below|above|under|over)\b", sub_cls[idx_sc + 1], re.I)
                ):
                    continue
                return True
    return False


_DLS_SUBCLAUSE_SPLIT_RE = re.compile(
    r";\s*"
    r"|(?:,\s*)?\b(?:while|whereas)\b\s+"
    r"|,\s+(?:(?:and|or)\s+(?!(?:higher|above|more|greater|over|up|beyond|lower|below|less|under|down)\b(?!\s+(?:than\b|\$?-?\d))))?(?=(?:\b(?:if|when|where|otherwise|else|exact(?:ly)?|below|under|above|over|less|lower|greater|higher|more)\b|\b(?:yes|no|true|false)\s+(?:if|when|where|at|for|on|below|under|above|over|\$?-?\d)\b|\b(?:no|false)\s+(?:below|under|above|over|at|for|on)\b|\b(?:at|for|on)\s+(?:exact\b|\$?-?\d)|\$?-?\d))"
    r"|(?<!\d),\s*(?=\$)"
    r"|\s+(?:and|or)\s+(?=\b(?:yes|no|true|false)\s+(?:if|when|where|at|for|on|below|under|above|over|\$?-?\d)\b)"
    r"|\s+and\s+(?!(?:above|higher|more|greater|over|up|beyond|below|lower|less|under|down)\b)(?=(?:\b(?:at|for|on)\s+(?:exact\b|\$?-?\d)|\bexact(?:ly)?\b|\$-?\d|-?\d+(?:\.\d+)?\s*(?:°|[fc]\b|degrees?|inches|inch|in\.|mm|cm)|\b(?:below|under|above|over|less|lower|greater|higher|more)\s+\$?-?\d))",
    re.I,
)
_STANDALONE_OUTCOME_PREFIX_RE = re.compile(
    rf"^\s*(?:note\s*:\s*)?(?:(?:this|the)\s+)?(?:"
    rf"{_DLS_OUT_SUBJ_WORD_PAT}{{0,3}}{_DLS_OUT_VERB_PAT}{_DLS_OUT_TOK_PAT}"
    rf"|(?:(?:market|contract|question|position|outcome|result|payout|payoff|settlement|return|resolution)\s*[:=]\s*)?"
    rf"(?:yes|true|no|false|zero)(?!\s+(?:shares?|tokens?|contracts?|position|side|holders?|later|earlier|more|less|higher|lower|greater|fewer|other)\b)"
    rf"|(?:market|contract|question|position|outcome|result|payout|payoff|settlement|return|resolution)\s*[:=]\s*\$?[01](?:\.0+)?(?![\d.])(?!\s*/\s*\d)"
    rf")(?:\s+(?:payout|payoff|settlement|return|resolution))?\s*$",
    re.I,
)


def _dls_split_subclauses(cl: str) -> List[Tuple[str, bool]]:
    """Splits a clause at true sub-clause boundaries while protecting `between X and Y` and merging standalone outcome fragments in both `[cond, outcome]` and `[outcome, cond]` orders."""
    cl_prot = re.sub(
        r"\bbetween\s+\$?-?\d[\d,]*(?:\.\d+)?(?:\s*(?:trillion|billion|million|thousand|[kmbt]|°\s*[fc]|[fc]|inches|inch|in\.|mm|cm|%))?\s+and\s+",
        lambda m_b: m_b.group(0)[:-4] + "_DLS_AND_ ",
        cl,
        flags=re.I,
    )
    out: List[Tuple[str, bool]] = []
    pos = 0
    joined_or = False
    for mm in _DLS_SUBCLAUSE_SPLIT_RE.finditer(cl_prot):
        seg = cl_prot[pos:mm.start()].replace("_DLS_AND_", "and").strip()
        if seg:
            out.append((seg, joined_or))
        sep = mm.group(0)
        joined_or = bool(re.search(r"\bor\b", sep, re.I))
        pos = mm.end()
    tail = cl_prot[pos:].replace("_DLS_AND_", "and").strip()
    if tail:
        out.append((tail, joined_or))
    pass1: List[Tuple[str, bool]] = []
    for seg_m, jor_m in out:
        if (
            pass1
            and not _DESC_CANON_CANCEL_BOILERPLATE_RE.match(seg_m)
            and _is_unconditioned_outcome_fragment_dls(seg_m)
            and not _DESC_CANON_CANCEL_BOILERPLATE_RE.match(pass1[-1][0])
            and not _is_unconditioned_outcome_fragment_dls(pass1[-1][0])
            and not _DLS_OUTCOME_OR_VERB_RE.search(pass1[-1][0])
        ):
            pass1[-1] = (f"{pass1[-1][0]}, {seg_m}", pass1[-1][1])
        else:
            pass1.append((seg_m, jor_m))
    merged: List[Tuple[str, bool]] = []
    idx_m = 0
    while idx_m < len(pass1):
        seg_m, jor_m = pass1[idx_m]
        if (
            idx_m + 1 < len(pass1)
            and not _DESC_CANON_CANCEL_BOILERPLATE_RE.match(seg_m)
            and _is_unconditioned_outcome_fragment_dls(seg_m)
            and not _DESC_CANON_CANCEL_BOILERPLATE_RE.match(pass1[idx_m + 1][0])
            and not _DLS_OUTCOME_OR_VERB_RE.search(pass1[idx_m + 1][0])
            and not re.search(r"\b(?:upper|lower)\s+(?:bound|endpoint)\b", pass1[idx_m + 1][0], re.I)
        ):
            nxt_seg, nxt_jor = pass1[idx_m + 1]
            pass1[idx_m + 1] = (f"{seg_m}{', or ' if nxt_jor else ', '}{nxt_seg}", jor_m)
            idx_m += 1
            continue
        merged.append((seg_m, jor_m))
        idx_m += 1
    return merged


def _mask_dls_non_payout_ones(txt: str) -> str:
    s = re.sub(
        rf"\b{_WX_MO_PAT}\.?\s+\d{{1,2}}(?:st|nd|rd|th)?(?:,?\s*20\d{{2}})?\b"
        rf"|\b\d{{1,2}}(?:st|nd|rd|th)?\s+(?:of\s+)?{_WX_MO_PAT}\.?(?:,?\s*20\d{{2}})?\b"
        rf"|\b20\d{{2}}-\d{{2}}-\d{{2}}\b",
        " ",
        txt,
        flags=re.I,
    )
    s = re.sub(
        rf"(?<![$.\d])\b\d{{1,2}}(?::\d{{2}}(?::\d{{2}})?|\.\d{{2}})?\s*(?:a\.?m\.?|p\.?m\.?)(?=\b|{_TZ_ABBR_PAT}\b)"
        r"|\b\d{1,2}:\d{2}(?::\d{2})?\b",
        " ",
        s,
        flags=re.I,
    )
    s = re.sub(r"\b1\s*(?:-\s*)?(?:minute|min|hour|hr|day|week|month|year|decimal\s+places?)s?\b", " ", s, flags=re.I)
    return s


def _has_boundary_affirm_yes_dls(
    fields: Sequence[str],
    vp_pat: str,
    direction: str,
    *,
    has_boundary_excl: bool = False,
    is_strict: bool = False,
    range_strip_pat: Optional[str] = None,
) -> bool:
    _strict_neg_la = (
        r"(?!\s*(?:or\s+(?:equal|at)|>=|<=|≥|≤|inclusive))"
        if range_strip_pat
        else r"(?!\s*[,;:(\[]?\s*(?:(?:or\s+)?equal(?:s|\s+to)?|or\s+at|>=|<=|≥|≤|inclusiv\w*|includ(?:e|es|ed|ing)))"
    )
    if direction == "UP":
        same_strict_strip = (
            rf"(?:(?<!at\s)(?<!equal\s)(?<!to\s)(?<!or\s)(?<!not\s)(?<!no\s)"
            rf"(?:\bstrictly\s+)?\b(?:above|over|exceed(?:s|ing)?|greater\s+than|higher\s+than|more\s+than)\s*"
            rf"|(?<![-<>!=])>(?!=)\s*){vp_pat}{_strict_neg_la}"
        )
        promo_comp_re = re.compile(
            rf"(?:\b(?:greater\s+than\s+or\s+equal\s+to|equal\s+to\s+or\s+(?:above|higher|greater|more)|"
            rf"at\s+or\s+above|at\s+least)\s+|(?:>=|≥)\s*){vp_pat}|"
            rf"{vp_pat}\s*(?:\+|,?\s*(?:or|and)\s+(?:higher|above|more|greater|over|up|beyond)\b(?!\s+(?:than\b|\$?-?\d)))",
            re.I,
        )
    else:
        same_strict_strip = (
            rf"(?:(?<!at\s)(?<!equal\s)(?<!to\s)(?<!or\s)(?<!not\s)(?<!no\s)"
            rf"(?:\bstrictly\s+)?\b(?:below|under|less\s+than|lower\s+than)\s*"
            rf"|(?<![<>!=])<(?!=)\s*){vp_pat}{_strict_neg_la}"
        )
        promo_comp_re = re.compile(
            rf"(?:\b(?:less\s+than\s+or\s+equal\s+to|equal\s+to\s+or\s+(?:below|lower|less)|"
            rf"at\s+or\s+below|at\s+most)\s+|(?:<=|≤)\s*){vp_pat}|"
            rf"{vp_pat}\s*,?\s*(?:or|and)\s+(?:lower|below|less|under|down)\b(?!\s+(?:than\b|\$?-?\d))",
            re.I,
        )
    bound_cue_re = re.compile(rf"(?:{vp_pat}|\b(?:exact(?:ly)?|boundary|endpoint|tie[sd]?)\b)", re.I)
    prefix_yes_re = re.compile(
        r"^\s*(?:note\s*:\s*)?(?:this\s+market\s+(?:is\s+)?)?(?:yes|true|\$?1(?:\.0+)?(?![\d.]))"
        r"(?:\s*(?:at|for|on|in|if|when|where|[:=]|->|=>|,|\()|(?=\W|$))"
        r"|(?:^|\W)(?:yes|true|\$?1(?:\.0+)?(?![\d.]))\s*(?:at|for|on|[:=]|->|=>)",
        re.I,
    )
    affirm_word_re = re.compile(
        r"(?:\b(?:yes|true|count(?:s|ed)?|satisf(?:y|ies|ied)|qualif(?:y|ies|ied)|wins?|won|applies|apply|holds?|held|triggers?|triggered|passes?|passed)\b"
        r"|\binclusiv\w*\b|\binclud(?:e|es|ed|ing)\b"
        r"|>=|<=|≥|≤|\b(?:or\s+)?equal(?:s|\s+to)?\b|\bat\s+(?:least|most|or\s+(?:above|below))\b)",
        re.I,
    )
    one_tok_re = re.compile(
        r"(?<![\d.])\$?1(?:\.0+)?(?![\d.]|\s*(?:trillion|billion|million|thousand|[kmbt]\b|°|degrees?|%|inches|inch|in\.|mm|cm))",
        re.I,
    )
    exact_point_re = re.compile(
        rf"(?:\b(?:exact(?:ly)?|boundary|endpoint|tie[sd]?)\b|\bat\s+{vp_pat}|"
        rf"{vp_pat}\s*(?:(?:is|are|was|were|will\s+be|remains?|counts?|satisf(?:y|ies|ied)|qualif(?:y|ies|ied)|wins?|pays?|settles?|resolves?)\b|[:=]|->|=>))",
        re.I,
    )
    for fld in fields:
        s_f = _canon_desc_text_for_guards(fld or "")
        if not s_f:
            continue
        s_f = re.sub(r"https?://\S+", " ", s_f)
        _outer_cls = _dls_merge_fragment_list(re.split(r"\.(?!\d)|[!?;|\n~\u2022]", s_f))
        for cl in _outer_cls + [
            pm.group(1).strip()
            for pm in re.finditer(r"\(([^)]*)\)", s_f)
            if pm.group(1).strip() and not re.match(rf"^\s*includ(?:e|es|ed|ing)\s+{vp_pat}\s*$", pm.group(1).strip(), re.I)
        ]:
            if _DESC_CANON_CANCEL_BOILERPLATE_RE.match(cl):
                continue
            cl_work = cl
            if range_strip_pat:
                cl_work = re.sub(range_strip_pat, " ", cl_work, flags=re.I)
                cl_work = re.sub(r"\bif\s+(?:the\s+)?price\s+falls\s+exactly\s+between\s+two\s+brackets\b[^.!?\n]*", " ", cl_work, flags=re.I)
            prior_yes_if = False
            for idx_sub, (sub_raw, joined_or) in enumerate(_dls_split_subclauses(cl_work)):
                sub_c = _mask_dls_non_payout_ones(re.sub(same_strict_strip, " ", sub_raw, flags=re.I)).strip()
                if not sub_c:
                    continue
                if idx_sub == 0 and re.search(r"\b(?:resolv(?:e|es|ed)|settl(?:e|es|ed)|is|are|will\s+be)\s+(?:to\s+|as\s+)?(?:yes|true)\s+if\b", sub_raw, re.I) and not _DESC_PROMO_NEG_RE.search(sub_c):
                    prior_yes_if = True
                if not re.search(vp_pat, sub_c, re.I):
                    sub_c = re.sub(r"\bexact\s+(?:reading|value|temp(?:erature)?|measurement)\b", " ", sub_c, flags=re.I)
                if not bound_cue_re.search(sub_c):
                    continue
                has_py = bool(prefix_yes_re.search(sub_c))
                has_bare_exact = bool(re.search(r"\b(?:exact(?:ly)?|boundary|endpoint|tie[sd]?)\b", sub_c, re.I))
                has_one_pay = bool(one_tok_re.search(re.sub(vp_pat, " ", sub_c, count=1, flags=re.I)))
                has_aff = bool(affirm_word_re.search(sub_c) or has_one_pay or (joined_or and prior_yes_if))
                if not (has_py or has_aff or has_bare_exact):
                    continue
                if _DESC_PROMO_NEG_RE.search(sub_c) and not has_py:
                    continue
                if has_boundary_excl and (not is_strict) and promo_comp_re.search(sub_c) and not exact_point_re.search(sub_c) and not has_py:
                    continue
                return True
    return False


def _has_inverted_outcome_clause_dls(
    fields: Sequence[str],
    vp_pats: Sequence[str],
    comp: str,
    *,
    allow_same_weak_yes_on_strict_excl: bool = False,
    range_strip_pat: Optional[str] = None,
    lo_pat: Optional[str] = None,
    hi_pat: Optional[str] = None,
) -> bool:
    """
    Structural 4-field outcome-comparator polarity validator across all DLS Strike & WX comparators
    (`GT`, `GTE`, `LT`, `LTE`, `RANGE`, `EXACT`).
    Rejects any `YES`/`TRUE` clause whose comparator opposes `comp`, and any `NO`/`FALSE` clause whose
    comparator agrees with `comp` (while preserving valid positive-control boundary exclusions).
    """
    _out_yes_set = {"yes", "true", "1", "$1"}
    _pre_clause_re = re.compile(
        rf"^\s*(?:note\s*:\s*)?(?:(?:this|the)\s+)?(?:"
        rf"{_DLS_OUT_SUBJ_WORD_PAT}{{0,3}}{_DLS_OUT_VERB_PAT}(?P<out>{_DLS_OUT_TOK_PAT})"
        rf"|(?:(?:market|contract|question|position|outcome|result|payout|payoff|settlement|return|resolution)\s*[:=]\s*)?"
        rf"(?P<out2>yes|true|no|false|zero)(?!\s+(?:shares?|tokens?|contracts?|position|side|holders?|later|earlier|more|less|higher|lower|greater|fewer|other)\b)"
        rf"|(?:market|contract|question|position|outcome|result|payout|payoff|settlement|return|resolution)\s*[:=]\s*(?P<out3>\$?[01](?:\.0+)?(?![\d.])(?!\s*/\s*\d))"
        rf")(?:\s+(?:payout|payoff|settlement|return|resolution))?"
        rf"(?:\s*(?P<sep>[:|~\u2022/=;,\-(]|-(?!\d)|\[|->|=>)\s*|\s+)"
        rf"(?:(?P<kw>if|when|where|for|at|on|in|whenever|provided(?:\s+that)?|unless)\b\s*)?"
        rf"(?P<body>.+)$",
        re.I,
    )
    _suf_subj_pat = (
        r"(?:(?:this|the)\s+)?(?:(?:market|contract|question|position|outcome|result|payout|payoff|settlement|return|resolution|shares?|(?:yes|no)\s+shares?)\s+)?"
    )
    _suf_verb_re = re.compile(
        rf"^(?P<body>.+?)\s*(?:,\s*|[:=|~\u2022/;]|->|=>|\s+){_suf_subj_pat}{_DLS_OUT_VERB_PAT}"
        rf"(?P<out>{_DLS_OUT_TOK_PAT})(?:\s+(?:payout|payoff|settlement|return|resolution))?\s*$",
        re.I,
    )
    _suf_punct_re = re.compile(
        rf"^(?P<body>.+?)\s*(?:[:=|~\u2022]|->|=>|\s+/\s+|\s+-\s+)\s*(?P<out>{_DLS_OUT_TOK_PAT})\s*$",
        re.I,
    )
    _suf_bare_re = re.compile(
        rf"^(?P<body>.+?)(?:,\s*(?P<out>{_DLS_OUT_TOK_PAT})|\s+(?P<out2>yes|true|no|false|zero)"
        rf"|\s*[\(\[]\s*(?:(?:{_suf_subj_pat}{_DLS_OUT_VERB_PAT})?(?P<out3>{_DLS_OUT_TOK_PAT}))\s*[\)\]])\s*$",
        re.I,
    )
    _up_strict_re = re.compile(
        r"(?<![-<>!=])>(?!=)|\bstrictly\s+(?:above|over|greater\s+than|higher\s+than|more\s+than)\b"
        r"|(?<!at\s)(?<!equal\s)(?<!to\s)(?<!or\s)\b(?:above|over|exceed(?:s|ing)?|in\s+excess\s+of|greater\s+than|higher\s+than|more\s+than)\b(?!\s*[,;:(\[]?\s*(?:(?:or\s+)?equal(?:s|\s+to)?|or\s+at|>=|<=|≥|≤|inclusiv\w*|includ(?:e|es|ed|ing)))",
        re.I,
    )
    _up_weak_pre_re = re.compile(
        r">=|≥|\b(?:at\s+least|at\s+or\s+above|equal\s+to\s+or\s+(?:above|higher|greater|more)|(?:greater|higher|more)\s+than\s+or\s+equal\s+to)\b",
        re.I,
    )
    _up_weak_post_re = re.compile(
        r"(?:,\s*|\b)(?:or|and)\s+(?:higher|above|more|greater|over|up|beyond)\b(?!\s+(?:than\b|\$?-?\d))"
        r"|\d(?:[\d,.]*\s*(?:trillion|billion|million|thousand|[kmbt]|°\s*(?:[fc]|fahrenheit|celsius)?|degrees?\s*(?:fahrenheit|celsius)|[fc]|inches|inch|in\.|mm|cm|%))?\s*\+",
        re.I,
    )
    _dn_strict_re = re.compile(
        r"(?<![<>!=])<(?!=)|\bstrictly\s+(?:below|under|less\s+than|lower\s+than)\b"
        r"|(?<!at\s)(?<!equal\s)(?<!to\s)(?<!or\s)\b(?:below|under|less\s+than|lower\s+than)\b(?!\s*[,;:(\[]?\s*(?:(?:or\s+)?equal(?:s|\s+to)?|or\s+at|>=|<=|≥|≤|inclusiv\w*|includ(?:e|es|ed|ing)))",
        re.I,
    )
    _dn_weak_pre_re = re.compile(
        r"<=|≤|\b(?:at\s+most|at\s+or\s+below|equal\s+to\s+or\s+(?:below|lower|less)|(?:less|lower)\s+than\s+or\s+equal\s+to)\b",
        re.I,
    )
    _dn_weak_post_re = re.compile(r"(?:,\s*|\b)(?:or|and)\s+(?:lower|below|less|under|down)\b(?!\s+(?:than\b|\$?-?\d))", re.I)
    _rng_bounds_strip_re = re.compile(
        r"(?:\b(?:at\s+least|>=|≥|>|(?:strictly\s+)?(?:above|over|greater\s+than|higher\s+than|more\s+than))\s*\$?-?\d[\d,]*(?:\.\d+)?(?:\s*(?:trillion|billion|million|thousand|[kmbt]|%|°\s*[fc]|[fc]|inches|inch|in\.|mm|cm))?"
        r"\s+and\s+(?:strictly\s+)?(?:less\s+than|below|under|lower\s+than|at\s+most|<=|≤|<)\s*\$?-?\d[\d,]*(?:\.\d+)?(?:\s*(?:trillion|billion|million|thousand|[kmbt]|%|°\s*[fc]|[fc]|inches|inch|in\.|mm|cm))?"
        r"|\b(?:strictly\s+)?(?:less\s+than|below|under|lower\s+than|at\s+most|<=|≤|<)\s*\$?-?\d[\d,]*(?:\.\d+)?(?:\s*(?:trillion|billion|million|thousand|[kmbt]|%|°\s*[fc]|[fc]|inches|inch|in\.|mm|cm))?"
        r"\s+and\s+(?:at\s+least|>=|≥|>|(?:strictly\s+)?(?:above|over|greater\s+than|higher\s+than|more\s+than))\s*\$?-?\d[\d,]*(?:\.\d+)?(?:\s*(?:trillion|billion|million|thousand|[kmbt]|%|°\s*[fc]|[fc]|inches|inch|in\.|mm|cm))?)",
        re.I,
    )

    for fld in fields:
        s_f = re.sub(r"https?://\S+", " ", _canon_desc_text_for_guards(fld or ""))
        if not s_f:
            continue
        for cl in _iter_dls_merged_clauses_with_parens(s_f):
            if _DESC_CANON_CANCEL_BOILERPLATE_RE.match(cl):
                continue
            for sub_raw, _ in _dls_split_subclauses(cl):
                sub_c = sub_raw.strip()
                if sub_c.startswith("(") and sub_c.endswith(")") and "(" not in sub_c[1:-1] and ")" not in sub_c[1:-1]:
                    sub_c = sub_c[1:-1].strip()
                if not sub_c:
                    continue
                if re.match(
                    r"^\s*(?:note\s*:\s*)?(?:this\s+market\s+)?(?:will\s+)?(?:resolv(?:e|es|ed)|settl(?:e|es|ed))\s+(?:as\s+|to\s+)?no\s+otherwise\s*$",
                    sub_c,
                    re.I,
                ):
                    continue
                if (
                    comp in {"GT", "LT"}
                    and re.search(r"\bresolv(?:e|es|ed)\s+(?:as\s+|to\s+)?no\s+if\s+excluded\b", sub_c, re.I)
                    and not re.search(r"\b(?:yes|true)\b", sub_c, re.I)
                ):
                    continue
                m_pre = _pre_clause_re.match(sub_c)
                has_if = False
                out_tok = ""
                cond_body = ""
                if m_pre:
                    out_tok = (m_pre.group("out") or m_pre.group("out2") or m_pre.group("out3") or "").lower()
                    if out_tok in {"$1.0", "$1.00", "1.0", "1.00"}:
                        out_tok = "$1"
                    kw = (m_pre.group("kw") or "").lower()
                    sep = m_pre.group("sep") or ""
                    body_raw = m_pre.group("body").strip()
                    if sep == "(" and body_raw.endswith(")"):
                        body_raw = body_raw[:-1].strip()
                    elif sep == "[" and body_raw.endswith("]"):
                        body_raw = body_raw[:-1].strip()
                    elif body_raw.startswith("(") and body_raw.endswith(")"):
                        body_raw = body_raw[1:-1].strip()
                    has_if = kw in {"", "if", "when", "where", "whenever", "unless"} or kw.startswith("provided")
                    cond_body = body_raw if has_if else f"{kw} {body_raw}"
                else:
                    m_suf = _suf_verb_re.match(sub_c) or _suf_punct_re.match(sub_c) or _suf_bare_re.match(sub_c)
                    if m_suf:
                        out_tok = (m_suf.groupdict().get("out") or m_suf.groupdict().get("out2") or m_suf.groupdict().get("out3") or "").lower()
                        if out_tok in {"$1.0", "$1.00", "1.0", "1.00"}:
                            out_tok = "$1"
                        cond_body = m_suf.group("body")
                if not out_tok or not cond_body:
                    _sub_no_l = re.sub(r"\bno\s+later\s+than\b", " ", sub_c, flags=re.I)
                    _has_no_zero_false = bool(
                        re.search(
                            rf"{_PAYOUT_VERB_OR_OP_PAT}(?:[\"']?(?:no|false|zero|nothing|nil|none|worthless)(?=\W|$)|(?<![\d.,])\$?0(?:\.0+)?(?![\d.])(?=\W|$){_PAYOUT_UNIT_GUARD_PAT})"
                            rf"|\b(?:no|false|zero|worthless|nothing|nil|none)\b|(?<![\d.,])\$0(?:\.0+)?(?![\d.])(?=\W|$)",
                            _sub_no_l,
                            re.I,
                        )
                    )
                    if (
                        _has_no_zero_false
                        and (
                            any(re.search(vp, _sub_no_l, re.I) for vp in vp_pats)
                            or _up_strict_re.search(_sub_no_l)
                            or _up_weak_pre_re.search(_sub_no_l)
                            or _up_weak_post_re.search(_sub_no_l)
                            or _dn_strict_re.search(_sub_no_l)
                            or _dn_weak_pre_re.search(_sub_no_l)
                            or _dn_weak_post_re.search(_sub_no_l)
                        )
                    ):
                        return True
                    continue
                is_yes = (out_tok in _out_yes_set) or out_tok.startswith(("$1.0", "1.0"))
                cond_check = cond_body
                if comp == "RANGE":
                    if is_yes:
                        if range_strip_pat:
                            cond_check = re.sub(range_strip_pat, " ", cond_check, flags=re.I)
                        if lo_pat and hi_pat:
                            _up_op = r"(?:>=|≥|>|\b(?:at\s+least|(?:strictly\s+)?(?:above|over|greater\s+than|higher\s+than|more\s+than)))\s*"
                            _dn_op = r"(?:<=|≤|<|\b(?:at\s+most|(?:strictly\s+)?(?:less\s+than|below|under|lower\s+than)))\s*"
                            cond_check = re.sub(
                                rf"(?:{_up_op}{lo_pat}\s+and\s+{_dn_op}{hi_pat}|{_dn_op}{hi_pat}\s+and\s+{_up_op}{lo_pat})",
                                " ",
                                cond_check,
                                flags=re.I,
                            )
                        else:
                            cond_check = _rng_bounds_strip_re.sub(" ", cond_check)
                    elif range_strip_pat and re.search(range_strip_pat, cond_check, re.I):
                        return True
                _cond_for_strict = _up_weak_post_re.sub(" ", _dn_weak_post_re.sub(" ", cond_check))
                has_up_s = bool(_up_strict_re.search(_cond_for_strict))
                has_up_wp = bool(_up_weak_pre_re.search(cond_check))
                has_up_wpost = bool(_up_weak_post_re.search(cond_check))
                has_dn_s = bool(_dn_strict_re.search(_cond_for_strict))
                has_dn_wp = bool(_dn_weak_pre_re.search(cond_check))
                has_dn_wpost = bool(_dn_weak_post_re.search(cond_check))
                if is_yes:
                    if comp in {"GT", "GTE"}:
                        if has_dn_s or has_dn_wp or has_dn_wpost:
                            return True
                        if comp == "GT" and (not allow_same_weak_yes_on_strict_excl) and (has_up_wp or has_up_wpost) and not has_up_s:
                            return True
                    elif comp in {"LT", "LTE"}:
                        if has_up_s or has_up_wp or has_up_wpost:
                            return True
                        if comp == "LT" and (not allow_same_weak_yes_on_strict_excl) and (has_dn_wp or has_dn_wpost) and not has_dn_s:
                            return True
                    elif comp in {"RANGE", "EXACT"}:
                        if has_up_s or has_up_wp or has_up_wpost or has_dn_s or has_dn_wp or has_dn_wpost:
                            return True
                else:
                    if comp in {"GT", "GTE"}:
                        if has_up_s or has_up_wp or has_up_wpost:
                            return True
                        if comp == "GTE" and (has_dn_wp or has_dn_wpost):
                            return True
                    elif comp in {"LT", "LTE"}:
                        if has_dn_s or has_dn_wp or has_dn_wpost:
                            return True
                        if comp == "LTE" and (has_up_wp or has_up_wpost):
                            return True
                    elif comp == "RANGE":
                        if has_up_s or has_up_wp or has_up_wpost:
                            if not (hi_pat and re.search(hi_pat, cond_check, re.I) and not (lo_pat and re.search(lo_pat, cond_check, re.I))):
                                return True
                        if has_dn_s or has_dn_wp or has_dn_wpost:
                            if not (lo_pat and re.search(lo_pat, cond_check, re.I) and not (hi_pat and re.search(hi_pat, cond_check, re.I))):
                                return True
                    elif comp == "EXACT":
                        if not (has_up_s or has_up_wp or has_dn_s or has_dn_wp) and any(re.search(vp, cond_check, re.I) for vp in vp_pats):
                            return True
    return False

_STRICT_DESC_COND_EXCL_RE = re.compile(
    r"\b(?:only\s+if|unless|provided(?:\s+that)?|contingent(?:\s+(?:on|upon))?|subject\s+to|assuming(?:\s+that)?|"
    r"exclud(?:e|es|ed|ing)|exclusiv\w*|not\s+includ(?:e|es|ed|ing)|non[-\s]?inclusive|except(?:ing)?|"
    r"other\s+than|save\s+for|barring|apart\s+from|aside\s+from|knock[-\s]*(?:in|out)|path[-\s]*dependent|"
    r"disqualif\w*|void\w*|nullif\w*|forfeit\w*|worthless|nothing|nil|none|refund\w*|unknown|undetermined|"
    r"push(?:es|ed|ing)?|tie[sd]?|tying|draws?|drawn|half(?!\s*[-\s]?degrees?\b)|"
    r"as\s+long\s+as|so\s+long\s+as|depend(?:s|ing|ent)?\s+(?:on|upon)|on\s+(?:the\s+)?condition(?:\s+that)?|"
    r"in\s+(?:the\s+)?event\s+(?:that|of)|in\s+case|whether|regardless|despite|neither|nor|without|unable|unlikely|impossible)\b"
    r"|(?:^|\W)(?:n/a(?=[\W$])|[1-9]\d*\s*/\s*[1-9]\d*(?=\W|$)|[\u00bc-\u00be\u2150-\u215e]|¢)",
    re.I,
)


def _has_unsafe_gt_lt_incl_equal_or_opp_excl(
    fields: Sequence[str],
    vp_pat: str,
    comp: str,
    *,
    is_negated_raw: bool = False,
    raw_comp: str = "",
) -> bool:
    """
    Blocks strict `GT`/`LT` (and negated `not ... above/below (inclusive)`) contracts when ANY field contains
    `inclusive` or standalone `equal`/`equals` outside a clean boundary-NO exclusion, OR when `description`
    contains an opposite-direction `NO` subclause with `excluding`/`excluded` (`Below $X (excluding $X) resolves NO`).
    """
    if is_negated_raw:
        for f in fields:
            sf = _canon_desc_text_for_guards(f or "")
            if re.search(r"\binclusiv\w*\b|\bexclusiv\w*\b", sf, re.I):
                return True
            if raw_comp in {"GT", "LT"} and re.search(r"\bequal(?:s|\s+to)?\b", sf, re.I):
                return True
    if comp not in {"GT", "LT"}:
        return False
    same_dir_re = re.compile(
        r"(?<![-<>!=])>(?!=)|(?<!at\s)(?<!equal\s)(?<!to\s)(?<!or\s)(?<!and\s)\b(?:above|over|exceed(?:s|ing)?|in\s+excess\s+of|greater\s+than|higher\s+than|more\s+than)\b"
        if comp == "GT"
        else r"(?<![<>!=])<(?!=)|(?<!at\s)(?<!equal\s)(?<!to\s)(?<!or\s)(?<!and\s)\b(?:below|under|less\s+than|lower\s+than)\b",
        re.I,
    )
    opp_pre = (
        r"(?:(?<!at\s)(?<!equal\s)(?<!to\s)(?<!or\s)\b(?:below|under|less\s+than|lower\s+than)\s*|(?<![<>!=])<(?!=)\s*)"
        if comp == "GT"
        else r"(?:(?<!at\s)(?<!equal\s)(?<!to\s)(?<!or\s)\b(?:above|over|greater\s+than|higher\s+than|more\s+than)\s*|(?<![-<>!=])>(?!=)\s*)"
    )
    opp_vp_re = re.compile(rf"{opp_pre}{vp_pat}", re.I)
    excl_re = re.compile(
        rf"(?:exclusive\s+of|not\s+inclusive\s+of|excluding|not\s+including|excludes?)\s+(?:exact(?:ly)?\s+)?{vp_pat}"
        rf"|(?:exact(?:ly)?\s+)?{vp_pat}(?:\s*\(\s*|{_LINKING_VERB_OPT_RE}\s+)(?:exclusive|excluded|not\s+inclusive|not\s+included|non[-\s]?inclusive)\b"
        rf"|{vp_pat}\s+(?:will|shall|does)\s+not\s+(?:be\s+included|count)\b",
        re.I,
    )
    for f in fields:
        sf = re.sub(r"https?://\S+", " ", _canon_desc_text_for_guards(f or ""))
        if not sf:
            continue
        for cl_raw in re.split(r"\.(?!\d)|[!?;\n]", sf):
            cl = cl_raw.strip()
            if not cl or _DESC_CANON_CANCEL_BOILERPLATE_RE.match(cl):
                continue
            opp_ineq_re = re.compile(
                r"<=|≤|\b(?:below|under|less\s+than|lower\s+than|at\s+most|at\s+or\s+below|equal\s+to\s+or\s+(?:below|lower|less)|(?:less|lower)\s+than\s+or\s+equal\s+to)\b"
                if comp == "GT"
                else r">=|≥|\b(?:above|over|greater\s+than|higher\s+than|more\s+than|at\s+least|at\s+or\s+above|equal\s+to\s+or\s+(?:above|higher|greater|more)|(?:greater|higher|more)\s+than\s+or\s+equal\s+to)\b",
                re.I,
            )
            canon_eq_re = re.compile(
                rf"(?:\bequal(?:s|\s+to)?\s+{vp_pat}|\bexact\s*(?:/|or)\s*equal\b"
                rf"|\b(?:if|when|where)\s+(?:the\s+)?(?:(?:final|closing|settlement|measured)\s+)?(?:price|value|rate|temp(?:erature)?|reading|level)?\s*(?:is\s+)?equal\b"
                rf"|^\s*(?:(?:this\s+market\s+)?(?:will\s+)?(?:resolv(?:e|es|ed)|settl(?:e|es|ed)|is|are)\s+(?:as\s+|to\s+)?no\s+(?:if\s+)?|if\s+)?equal\b"
                rf"|\bequal\s+(?:resolv(?:e|es|ed)|settl(?:e|es|ed)|counts?|pays?)\b)",
                re.I,
            )
            strike_or_equal_re = re.compile(rf"{vp_pat}\s*,?\s*(?:or|and)\s+equal(?:\s+to)?\b", re.I)
            for sub_raw, _ in _dls_split_subclauses(cl):
                has_neg_sc = bool(_DESC_PROMO_NEG_RE.search(sub_raw))
                has_yes_sc = bool(re.search(r"\b(?:yes|true)\b", sub_raw, re.I))
                if re.search(r"\binclusiv\w*\b", sub_raw, re.I):
                    if not (has_neg_sc and (not has_yes_sc) and (not same_dir_re.search(sub_raw))):
                        return True
                if re.search(r"\bequal(?:s|\s+to)?\b", sub_raw, re.I):
                    if not (
                        has_neg_sc
                        and (not has_yes_sc)
                        and (not same_dir_re.search(sub_raw))
                        and (opp_ineq_re.search(sub_raw) or (canon_eq_re.search(sub_raw) and not strike_or_equal_re.search(sub_raw)))
                    ):
                        return True
                if has_neg_sc and (not has_yes_sc) and opp_vp_re.search(sub_raw) and excl_re.search(sub_raw):
                    return True
    return False


def _has_non_cancel_half_payoff(desc_txt: str) -> bool:
    s = _canon_desc_text_for_guards(desc_txt)
    if not s:
        return False
    for cl in _iter_desc_clauses_with_parens(re.sub(r"https?://\S+", " ", s)):
        if _DESC_CANON_CANCEL_BOILERPLATE_RE.match(cl):
            continue
        if re.search(r"\b50[\s/-]*50\b", cl, re.I) or _NONBINARY_PAYOUT_RE.search(cl):
            return True
    return False


def _has_unsafe_desc_conditional_or_excl(
    desc_txt: str,
    *,
    allow_strike_pats: Sequence[str] = (),
    allow_exact_unless: bool = False,
    allow_range_tie_if: bool = False,
    allow_inclusive_word: bool = False,
    expected_comp: str = "",
) -> bool:
    s = _canon_desc_text_for_guards(desc_txt)
    if not s:
        return False
    s_no_url = re.sub(r"https?://\S+", " ", s)
    clauses: List[str] = []
    for raw_cl in re.split(r"\.(?!\d)|[!?;\n]", s_no_url):
        cs = raw_cl.strip()
        if cs:
            clauses.append(cs)
    for pm in re.finditer(r"\(([^)]*)\)", s_no_url):
        ps = pm.group(1).strip()
        if ps:
            clauses.append(ps)
    for cl in clauses:
        if _DESC_CANON_CANCEL_BOILERPLATE_RE.match(cl):
            continue
        cl_c = re.sub(r"\bprovided\s+by\b", " ", cl, flags=re.I)
        if re.search(r"\b(?:otherwise|else)\b", cl_c, re.I):
            if re.match(
                r"^\s*(?:note\s*:\s*)?(?:this\s+market\s+)?(?:will\s+)?(?:resolv(?:e|es|ed)|settl(?:e|es|ed))\s+(?:as\s+|to\s+)?no\s+otherwise\s*$",
                cl_c,
                re.I,
            ):
                continue
            return True
        if allow_range_tie_if:
            cl_c = re.sub(r"\bif\s+(?:the\s+)?price\s+falls\s+exactly\s+between\s+two\s+brackets\b[^.!?\n]*", " ", cl_c, flags=re.I)
            cl_c = re.sub(r"^\s*(?:not\s+(?:inclusive|included)|non[-\s]?inclusive|inclusive|included|exclusive|excluded)\s*$", " ", cl_c, flags=re.I)
            cl_c = re.sub(
                r"\b(?:lower|upper)\s+(?:bound|endpoint)s?(?:\s*[:\-=,;]\s*(?:[\(\[]\s*)?|\s*[\(\[]\s*|\s+(?:is\s+|are\s+)?(?:[\(\[]\s*)?)(?:not\s+inclusive|not\s+included|non[-\s]?inclusive|exclusive|excluded|inclusive|included)\b(?:\s*[\)\]])?"
                r"|\b(?:not\s+inclusive|not\s+included|non[-\s]?inclusive|exclusive|excluded|inclusive|included)\s+(?:of\s+(?:the\s+)?)?(?:lower|upper)\s+(?:bound|endpoint)s?\b",
                " ",
                cl_c,
                flags=re.I,
            )
            cl_c = re.sub(r"[\(\[]\s*(?:not\s+(?:inclusive|included)|non[-\s]?inclusive|inclusive|included|exclusive|excluded)\s*[\)\]]", " ", cl_c, flags=re.I)
        if allow_strike_pats:
            for sp in allow_strike_pats:
                cl_c = re.sub(rf"(?:exclusive\s+of|not\s+inclusive\s+of|excluding|not\s+including)\s+(?:exact(?:ly)?\s+)?{sp}", " ", cl_c, flags=re.I)
                cl_c = re.sub(rf"(?:exact(?:ly)?\s+)?{sp}(?:\s*\(\s*|{_LINKING_VERB_OPT_RE}\s+)(?:exclusive|excluded|not\s+inclusive|not\s+included|non[-\s]?inclusive)(?:\s*\))?", " ", cl_c, flags=re.I)
                if allow_exact_unless:
                    cl_c = re.sub(rf"\bunless\s+exact(?:ly)?(?:\s+{sp})?\b", " ", cl_c, flags=re.I)
                cl_c = re.sub(rf"\bresolv(?:e|es|ed)\s+(?:as\s+|to\s+)?(?:a\s+)?no\s+if\s+(?:excluded|exact(?:ly)?(?:\s+{sp})?)\b", " ", cl_c, flags=re.I)
        if _STRICT_DESC_COND_EXCL_RE.search(cl_c) or _NONBINARY_PAYOUT_RE.search(cl_c):
            return True
        if re.search(r"\b(?:not|never|cannot|fail(?:s|ed|ing)?\s+to)\b|n['’]t\b", cl_c, re.I):
            return True
        cl_no_ok_no = re.sub(
            r"\b(?:resolv(?:e|es|ed)|settl(?:e|es|ed)|counts?|pays?|is|are|will\s+be|remains?)\s+"
            r"(?:as\s+|to\s+|a\s+|(?:resolved|settled)\s+(?:as\s+|to\s+)?)?[\"']?no\b|(?:[:=]|->|=>)\s*[\"']?no\b|\bno\s+later\s+than\b",
            " ",
            cl_c,
            flags=re.I,
        )
        if re.search(r"\bno\b", cl_no_ok_no, re.I):
            return True
        sub_c_list = _DESC_NO_SUBSPLIT_RE.split(cl_c)
        for idx_sc, sub_c in enumerate(sub_c_list):
            sub_s = sub_c.strip(" ,")
            if not sub_s:
                continue
            if (
                idx_sc > 0
                and (_ZERO_PAYOFF_CLAUSE_RE.search(sub_s) or re.search(r"\bno\b", sub_s, re.I))
                and not re.search(r"\$\s*\d|-?\d+(?:\.\d+)?\s*(?:°|[fc]\b|%)", _ZERO_PAYOFF_CLAUSE_RE.sub(" ", sub_s), re.I)
                and not re.search(r"\b(?:otherwise|else)\b", sub_s, re.I)
            ):
                tail_prev_c = re.split(r",(?!\d)", sub_c_list[idx_sc - 1])[-1].strip(" ,")
                if tail_prev_c and not re.search(r"\b(?:yes|true)\b", tail_prev_c, re.I):
                    sub_s = f"{tail_prev_c}, {sub_s}"
            if re.search(r"\bif\b", sub_s, re.I):
                m_if = re.match(
                    r"^\s*(?:note\s*:\s*)?(?:this\s+market\s+)?(?:will\s+)?"
                    r"(?:resolv(?:e|es|ed)|settl(?:e|es|ed))\s+(?:to\s+|as\s+)?(?:yes|no)\s+if\s+(?P<body>.+)$",
                    sub_s,
                    re.I,
                )
                if not m_if:
                    return True
                body = m_if.group("body")
                if re.search(r"\bif\b", body, re.I):
                    return True
                body_masked = re.sub(
                    r"\b(?:greater|higher|more|less|lower)\s+than\s+or\s+equal\s+to|equal\s+to\s+or\s+(?:above|higher|greater|more|below|lower|less)|"
                    r"at\s+or\s+(?:above|below)|between\s+\$?-?\d[\d,]*(?:\.\d+)?\s*(?:[kmbt]|°\s*[fc]|[fc])?\s+and\s+\$?-?\d[\d,]*(?:\.\d+)?\s*(?:[kmbt]|°\s*[fc]|[fc])?|"
                    r"(?:at\s+least|>=|>)\s*\$?-?\d[\d,]*(?:\.\d+)?\s*(?:trillion|billion|million|thousand|[kmbt]|%|°\s*[fc]|[fc])?\s+and\s+(?:strictly\s+)?(?:less\s+than|below|under|at\s+most|<=|<)\s*\$?-?\d[\d,]*(?:\.\d+)?\s*(?:trillion|billion|million|thousand|[kmbt]|%|°\s*[fc]|[fc])?|"
                    r"(?:strictly\s+)?(?:less\s+than|below|under|at\s+most|<=|<)\s*\$?-?\d[\d,]*(?:\.\d+)?\s*(?:trillion|billion|million|thousand|[kmbt]|%|°\s*[fc]|[fc])?\s+and\s+(?:at\s+least|>=|>)\s*\$?-?\d[\d,]*(?:\.\d+)?\s*(?:trillion|billion|million|thousand|[kmbt]|%|°\s*[fc]|[fc])?|"
                    r"\$?-?\d[\d,]*(?:\.\d+)?\s*(?:trillion|billion|million|thousand|[kmbt]|%|°\s*[fc]|degrees?\s*(?:fahrenheit|celsius)|[fc]|inches|inch|mm|cm)?\s+or\s+(?:higher|above|more|greater|lower|below|less|equal(?:\s+to)?)\b",
                    " ",
                    body,
                    flags=re.I,
                )
                if re.search(r"\b(?:and|or)\b|&", body_masked, re.I):
                    return True
                has_strike_ref = any(re.search(sp, body, re.I) for sp in allow_strike_pats)
                if not (has_strike_ref or ((allow_range_tie_if or allow_inclusive_word) and re.search(r"\binclusive\b", body, re.I)) or re.search(r"\b(?:listed\s+value|target\s+price|the\s+strike|exact(?:ly)?|excluded)\b", body, re.I)):
                    return True
            elif (_ZERO_PAYOFF_CLAUSE_RE.search(sub_s) or re.search(r"\bno\b", sub_s, re.I)) and not re.search(r"\bno\s+later\s+than\b", sub_s, re.I):
                has_sref = any(re.search(sp, sub_s, re.I) for sp in allow_strike_pats)
                has_num_ref = bool(re.search(r"\$\s*\d|-?\d+(?:\.\d+)?\s*(?:°|[fc]\b|%)", _ZERO_PAYOFF_CLAUSE_RE.sub(" ", sub_s), re.I))
                if allow_strike_pats and not (has_sref or (not has_num_ref and re.search(r"\b(?:exact(?:ly)?|excluded|listed\s+value|target\s+price)\b", sub_s, re.I))):
                    return True
                if allow_strike_pats and has_sref and expected_comp:
                    _is_safe_no = False
                    if expected_comp in {"GT", "GTE"}:
                        if expected_comp == "GT" and re.search(r"\bresolv(?:e|es|ed)\s+(?:as\s+|to\s+)?no\s+if\s+excluded\b", sub_s, re.I) and not re.search(r"\b(?:yes|true)\b", sub_s, re.I):
                            _is_safe_no = True
                        else:
                            _opp_no = bool(re.search(
                                r"(?<![<>!=])<=?(?!=)|≤|\b(?:below|under|less\s+than|lower\s+than|at\s+most|at\s+or\s+below|equal\s+to\s+or\s+(?:below|lower|less)|(?:less|lower)\s+than\s+or\s+equal\s+to)\b"
                                r"|(?:,\s*|\b)(?:or|and)\s+(?:lower|below|less|under|down)\b(?!\s+(?:than\b|\$?-?\d))",
                                sub_s,
                                re.I,
                            ))
                            _same_no = bool(re.search(
                                r"(?<![-<>!=])>=?(?!=)|≥|\b(?:above|over|exceed(?:s|ing)?|in\s+excess\s+of|greater\s+than|higher\s+than|more\s+than|at\s+least|at\s+or\s+above|equal\s+to\s+or\s+(?:above|higher|greater|more)|(?:greater|higher|more)\s+than\s+or\s+equal\s+to)\b"
                                r"|(?:,\s*|\b)(?:or|and)\s+(?:higher|above|more|greater|over|up|beyond)\b(?!\s+(?:than\b|\$?-?\d))",
                                sub_s,
                                re.I,
                            ))
                            _excl_no = expected_comp == "GT" and any(
                                (
                                    re.search(
                                        rf"(?:\b(?:exact(?:ly)?|excluded|at)\b\s*{sp}|{sp}\s*(?:exact(?:ly)?|excluded)\b|\bequal(?:s|\s+to)?\s+{sp})",
                                        sub_s,
                                        re.I,
                                    )
                                    or re.match(
                                        rf"^\s*(?:note\s*:\s*)?(?:at\s+)?{sp}\s*(?:,\s*)?{_PAYOUT_VERB_OR_OP_PAT}(?:no|false|zero|(?<![\d.,])\$?0(?:\.0+)?(?![\d.]))\s*$",
                                        sub_s,
                                        re.I,
                                    )
                                )
                                for sp in allow_strike_pats
                            ) and not any(re.search(rf"{sp}\s*,?\s*(?:or|and)\s+equal\b", sub_s, re.I) for sp in allow_strike_pats)
                            _is_safe_no = (_opp_no and not _same_no) or (_excl_no and not _same_no)
                    elif expected_comp in {"LT", "LTE"}:
                        if expected_comp == "LT" and re.search(r"\bresolv(?:e|es|ed)\s+(?:as\s+|to\s+)?no\s+if\s+excluded\b", sub_s, re.I) and not re.search(r"\b(?:yes|true)\b", sub_s, re.I):
                            _is_safe_no = True
                        else:
                            _opp_no = bool(re.search(
                                r"(?<![-<>!=])>=?(?!=)|≥|\b(?:above|over|exceed(?:s|ing)?|in\s+excess\s+of|greater\s+than|higher\s+than|more\s+than|at\s+least|at\s+or\s+above|equal\s+to\s+or\s+(?:above|higher|greater|more)|(?:greater|higher|more)\s+than\s+or\s+equal\s+to)\b"
                                r"|(?:,\s*|\b)(?:or|and)\s+(?:higher|above|more|greater|over|up|beyond)\b(?!\s+(?:than\b|\$?-?\d))",
                                sub_s,
                                re.I,
                            ))
                            _same_no = bool(re.search(
                                r"(?<![<>!=])<=?(?!=)|≤|\b(?:below|under|less\s+than|lower\s+than|at\s+most|at\s+or\s+below|equal\s+to\s+or\s+(?:below|lower|less)|(?:less|lower)\s+than\s+or\s+equal\s+to)\b"
                                r"|(?:,\s*|\b)(?:or|and)\s+(?:lower|below|less|under|down)\b(?!\s+(?:than\b|\$?-?\d))",
                                sub_s,
                                re.I,
                            ))
                            _excl_no = expected_comp == "LT" and any(
                                (
                                    re.search(
                                        rf"(?:\b(?:exact(?:ly)?|excluded|at)\b\s*{sp}|{sp}\s*(?:exact(?:ly)?|excluded)\b|\bequal(?:s|\s+to)?\s+{sp})",
                                        sub_s,
                                        re.I,
                                    )
                                    or re.match(
                                        rf"^\s*(?:note\s*:\s*)?(?:at\s+)?{sp}\s*(?:,\s*)?{_PAYOUT_VERB_OR_OP_PAT}(?:no|false|zero|(?<![\d.,])\$?0(?:\.0+)?(?![\d.]))\s*$",
                                        sub_s,
                                        re.I,
                                    )
                                )
                                for sp in allow_strike_pats
                            ) and not any(re.search(rf"{sp}\s*,?\s*(?:or|and)\s+equal\b", sub_s, re.I) for sp in allow_strike_pats)
                            _is_safe_no = (_opp_no and not _same_no) or (_excl_no and not _same_no)
                    elif expected_comp == "RANGE":
                        _is_safe_no = bool(re.search(
                            r">=|<=|≥|≤|>|<|\b(?:above|over|below|under|exceed(?:s|ing)?|greater\s+than|higher\s+than|more\s+than|less\s+than|lower\s+than|at\s+(?:least|most)|at\s+or\s+(?:above|below)|or\s+(?:higher|above|more|greater|lower|below|less)|outside|excluded|exact(?:ly)?|between)\b",
                            sub_s,
                            re.I,
                        ))
                    if not _is_safe_no:
                        return True
    return False


def _normalize_desc_for_parity(m: CanonicalBinaryMarket, *, allow_high_low: bool = False) -> Tuple[str, ...]:
    s = _canon_desc_text_for_guards(m.description).lower()
    if not s:
        return ()
    s = re.sub(r"https?://\S+", " ", s)
    if allow_high_low:
        s = re.sub(r"\b(?:highest|lowest|high|low|max(?:imum)?|min(?:imum)?)\s+temp(?:erature)?\b", "<temp_metric>", s)
    _num_u = r"\$?-?\d[\d,]*(?:\.\d+)?(?:\s*(?:trillion|billion|million|thousand|[kmbt]|%|°\s*[fc]|degrees?\s+(?:fahrenheit|celsius)|[fc]|inches|inch|mm|cm))?"
    s = re.sub(
        rf"\b(?:is\s+)?(?:(?:at\s+least|>=|>)\s*{_num_u}\s+and\s+(?:strictly\s+)?(?:less\s+than|below|under|at\s+most|<=|<)\s*{_num_u}"
        rf"|(?:strictly\s+)?(?:less\s+than|below|under|at\s+most|<=|<)\s*{_num_u}\s+and\s+(?:at\s+least|>=|>)\s*{_num_u}"
        rf"|(?:at\s+least|at\s+most|strictly\s+(?:above|below|over|under|greater\s+than|less\s+than|higher\s+than|lower\s+than)|"
        rf"(?:greater|higher|more|less|lower)\s+than(?:\s+or\s+equal\s+to)?|equal\s+to\s+or\s+(?:above|below|higher|lower|greater|less)|"
        rf"between)\s+{_num_u}(?:\s*(?:and|to|[-–—])\s*{_num_u})?(?:\s*(?:\+|or\s+(?:higher|above|more|greater|lower|below|less)))?)",
        "<pred>",
        s,
    )
    s = re.sub(r"\bsatisfies\s+the\s+strike\b", "<pred>", s)
    s = re.sub(
        r"(?:\$\s*-?\d[\d,]*(?:\.\d+)?(?:\s*(?:trillion|billion|million|thousand|[kmbt]))?"
        r"|-?\d+(?:\.\d+)?\s*(?:°\s*(?:[fc]|fahrenheit|celsius)|degrees?\s+(?:fahrenheit|celsius)|[fc]|%))"
        r"(?:\s*(?:to|[-–—])\s*-?\d+(?:\.\d+)?\s*(?:°\s*[fc]|[fc])?)?"
        r"(?:\s*(?:\+|or\s+(?:higher|above|more|greater|lower|below|less)))?",
        "<val>",
        s,
    )
    out: List[str] = []
    for raw_cl in re.split(r"(?<!\d)\.(?!\d)|[!?;\n]", s):
        cl = re.sub(r"\s+", " ", raw_cl).strip(" ,:")
        if not cl:
            continue
        if re.match(
            r"^(?:note\s*:\s*)?(?:this\s+market\s+)?(?:will\s+)?(?:resolv(?:e|es|ed)|settl(?:e|es|ed))\s+(?:to\s+|as\s+)?yes\s+if\s+<pred>$",
            cl,
        ):
            continue
        if re.match(r"^(?:note\s*:\s*)?(?:resolves?\s+no\s+otherwise|below\s+<val>\s+resolves?\s+no|above\s+<val>\s+resolves?\s+no|exact\s+<val>\s+resolves?\s+no|<val>\s+is\s+excluded|excluding\s+<val>)$", cl):
            continue
        if "if price falls exactly between two brackets" in cl:
            continue
        out.append(cl)
    return tuple(sorted(set(out)))


_AUTHORITY_PHRASE_MAP: Tuple[Tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"binance\.com|\bbinance\b", re.I), "BINANCE"),
    (re.compile(r"coinbase\.com|\bcoinbase\b", re.I), "COINBASE"),
    (re.compile(r"kraken\.com|\bkraken\b", re.I), "KRAKEN"),
    (re.compile(r"coingecko\.com|\bcoingecko\b", re.I), "COINGECKO"),
    (re.compile(r"coinmarketcap\.com|\bcoinmarketcap\b", re.I), "COINMARKETCAP"),
    (re.compile(r"data\.chain\.link|chainlink|\brtds\b|twap-60s-streams", re.I), "CHAINLINK"),
    (re.compile(r"pyth\.network|\bpyth\b", re.I), "PYTH"),
    (re.compile(r"deribit\.com|\bderibit\b", re.I), "DERIBIT"),
    (re.compile(r"hyperliquid", re.I), "HYPERLIQUID"),
    (re.compile(r"federalreserve\.gov|\bfederal\s+reserve\b|\bfomc\b", re.I), "FEDERAL_RESERVE"),
    (re.compile(r"bls\.gov|\bbureau\s+of\s+labor\s+statistics\b", re.I), "BLS_GOV"),
    (re.compile(r"bea\.gov|\bbureau\s+of\s+economic\s+analysis\b", re.I), "BEA_GOV"),
    (re.compile(r"aviationweather\.gov", re.I), "AWC_METAR"),
    (re.compile(r"wunderground\.com|weather\s+underground", re.I), "WUNDERGROUND"),
    (re.compile(r"weather\.gov/wrh/climate|daily\s+climate\s+report|\bnws\s+cli\b", re.I), "NWS_CLI"),
    (re.compile(r"hko\.gov\.hk|hong\s+kong\s+observatory", re.I), "HKO_GOV"),
    (re.compile(r"\bassociated\s+press\b|\bap\s+call\b", re.I), "ASSOCIATED_PRESS"),
    (re.compile(r"\bfox\s+news\b", re.I), "FOX_NEWS"),
    (re.compile(r"\bnbc\s+news\b", re.I), "NBC_NEWS"),
    (re.compile(r"\bdecision\s+desk\s+hq\b|\bddhq\b", re.I), "DDHQ"),
    (re.compile(r"\bofficial\s+certification\b|certified\s+election\s+results|clerk\s+of\s+the\s+house", re.I), "OFFICIAL_CERTIFICATION"),
    (re.compile(r"consensus\s+of\s+credible\s+reporting", re.I), "CREDIBLE_REPORTING_CONSENSUS"),
    (re.compile(r"\bofficial\s+(?:announcement|statement|confirmation|press\s+release)\b", re.I), "OFFICIAL_ANNOUNCEMENT"),
)

_EXCEPTION_CLAUSE_FLAGS: Tuple[Tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\b(?:acting|interim)\b.*?\b(?:will\s+not|does\s+not|do\s+not|excluded)\b", re.I), "EXCLUDES_INTERIM_ACTING"),
    (re.compile(r"\b(?:acting|interim)\b.*?\b(?:will\s+count|counts|included)\b", re.I), "INCLUDES_INTERIM_ACTING"),
    (re.compile(r"\b50[\s/-]*50\b|\b0\.50\b", re.I), "HAS_50_50_CLAUSE"),
    (re.compile(r"\b(?:postponed|abandoned|canceled|cancelled)\b", re.I), "HAS_POSTPONEMENT_CANCEL_CLAUSE"),
    (re.compile(r"\b(?:rumor|unconfirmed|leak)\b.*?\b(?:not\s+count|insufficient)\b", re.I), "EXCLUDES_RUMORS"),
    (re.compile(r"\b(?:split|reverse\s+split|stock\s+split)\b", re.I), "SPLIT_ADJUSTMENT_CLAUSE"),
    (re.compile(r"\b(?:retire(?:s|d|ment)|walkover|disqualif)\b", re.I), "WALKOVER_RETIREMENT_CLAUSE"),
)


@lru_cache(maxsize=4096)
def _scan_explicit_tz_text_cached(txt: str) -> Tuple[Tuple[Tuple[str, str], ...], str]:
    found_items: List[Tuple[str, str]] = []
    sc = txt
    for m_off in _TZ_SIGNED_OFFSET_RE.finditer(txt):
        sign = "-" if m_off.group("sign") in {"-", "\u2212"} else "+"
        hr = int(m_off.group("hr"))
        mn = int(m_off.group("mn") or 0)
        if hr > 14 or mn >= 60:
            found_items.append(("INVALID_OFFSET", "UTC"))
        elif hr == 0 and mn == 0:
            found_items.append(("UTC", "UTC"))
        else:
            tag = f"UTC{sign}{hr}" + (f":{mn:02d}" if mn else "")
            found_items.append((tag, tag))
    sc = _TZ_SIGNED_OFFSET_RE.sub(" ", sc)
    for pat, tag, iana in _TZ_EXPLICIT_PATTERNS:
        if pat.search(txt):
            found_items.append((tag, iana))
            sc = pat.sub(" ", sc)
    return tuple(found_items), sc


@lru_cache(maxsize=4096)
def _extract_timezone_signature_cached(
    q_s: str,
    gl_s: str,
    ev_s: str,
    desc_s: str,
) -> Tuple[str, str]:
    found: Dict[str, str] = {}
    txts = (q_s, gl_s, ev_s, desc_s)
    all_txt = " ".join(t for t in txts if t)
    scrubbed_parts: List[str] = []
    for txt in txts:
        if not txt:
            continue
        items_t, sc = _scan_explicit_tz_text_cached(txt)
        for tag, iana in items_t:
            found.setdefault(tag, iana)
        scrubbed_parts.append(sc)
    scrubbed_all = " ".join(scrubbed_parts)
    if all_txt and _CST_BARE_RE.search(all_txt):
        if "CST_CN" in found and "CT" not in found:
            pass
        elif "CT" in found and "CST_CN" not in found:
            pass
        elif _CST_CHINA_CTX_RE.search(all_txt):
            found.setdefault("CST_CN", "Asia/Shanghai")
        else:
            found.setdefault("CST_AMBIGUOUS", "UTC")
    if all_txt and _IST_BARE_RE.search(all_txt) and "IST_IL" not in found and "IST_IN" not in found:
        if _IST_IL_CTX_RE.search(all_txt):
            found.setdefault("IST_IL", "Asia/Jerusalem")
        elif _IST_IN_CTX_RE.search(all_txt):
            found.setdefault("IST_IN", "Asia/Kolkata")
        else:
            found.setdefault("IST_AMBIGUOUS", "UTC")
    if all_txt and _AST_BARE_RE.search(all_txt) and "AST_SA" not in found and "AST_CA" not in found:
        if _AST_SA_CTX_RE.search(all_txt):
            found.setdefault("AST_SA", "Asia/Riyadh")
        elif _AST_CA_CTX_RE.search(all_txt):
            found.setdefault("AST_CA", "America/Halifax")
        else:
            found.setdefault("AST_AMBIGUOUS", "UTC")
    if scrubbed_all and ("time" in scrubbed_all.lower()):
        if _TZ_VAGUE_TIME_RE.search(scrubbed_all):
            found.setdefault("NONCANONICAL_TZ", "UTC")
        for m_pt in _TZ_CAP_PLACE_TIME_RE.finditer(scrubbed_all):
            toks = [w.lower() for w in m_pt.group(1).split()]
            if any(w not in _TZ_NON_PLACE_WORDS for w in toks):
                found.setdefault("NONCANONICAL_TZ", "UTC")
                break
        for m_pr in _TZ_PREP_TIME_RE.finditer(scrubbed_all):
            if m_pr.group(1).lower() not in _TZ_NON_PLACE_WORDS:
                found.setdefault("NONCANONICAL_TZ", "UTC")
                break
    if any(k in found for k in ("CST_AMBIGUOUS", "IST_AMBIGUOUS", "AST_AMBIGUOUS", "INVALID_OFFSET", "NONCANONICAL_TZ")):
        return "CONFLICTING_TZ_" + "_".join(sorted(found)), "UTC"
    if len(found) > 1:
        return "CONFLICTING_TZ_" + "_".join(sorted(found)), "UTC"
    if len(found) == 1:
        return next(iter(found.items()))
    return "UNSPECIFIED", "UTC"


def extract_timezone_signature(m: CanonicalBinaryMarket) -> Tuple[str, str]:
    """
    Returns `(tz_tag, iana_name)`, `'CONFLICTING_TZ_<TAGS>'` if multiple distinct
    explicit timezones appear across `(question, event_title, description)`, or
    `('UNSPECIFIED', 'UTC')` when no explicit timezone is stated.
    """
    return _extract_timezone_signature_cached(
        str(getattr(m, "question", "") or ""),
        str(getattr(m, "group_item_title", "") or ""),
        str(getattr(m, "event_title", "") or ""),
        str(getattr(m, "description", "") or ""),
    )


@lru_cache(maxsize=4096)
def _extract_resolution_authority_signature_cached(res_src: str, desc: str) -> str:
    tokens: List[str] = []
    src_raw = f"{res_src} {desc}"
    for dom_m in _URL_DOMAIN_RE.finditer(res_src):
        dom = dom_m.group(1).lower()
        if dom and dom != "polymarket.com":
            tokens.append(f"URL:{dom}")
    for pat, code in _AUTHORITY_PHRASE_MAP:
        if pat.search(src_raw):
            tokens.append(code)
    if not tokens:
        for dom_m in _URL_DOMAIN_RE.finditer(desc):
            dom = dom_m.group(1).lower()
            if dom and dom not in {"polymarket.com", "t.me", "discord.gg", "x.com", "twitter.com"}:
                tokens.append(f"DESC_URL:{dom}")
    dedup = sorted(set(tokens))
    return "|".join(dedup) if dedup else "UNSPECIFIED_AUTHORITY"


def extract_resolution_authority_signature(m: CanonicalBinaryMarket) -> str:
    """Canonicalizes resolution authority across explicit `resolutionSource` URL and rule text."""
    return _extract_resolution_authority_signature_cached(
        str(getattr(m, "resolution_source", "") or ""),
        str(getattr(m, "description", "") or ""),
    )


def extract_exception_clause_signature(m: CanonicalBinaryMarket) -> Tuple[str, ...]:
    blob = f"{m.question} {m.group_item_title} {m.event_title} {m.description}"
    blob_l = blob.lower()
    if not any(
        kw in blob_l
        for kw in ("acting", "interim", "50", "0.50", "postpon", "abandon", "cancel", "rumor", "unconfirmed", "leak", "split", "retire", "walkover", "disqualif")
    ):
        return ()
    found: List[str] = []
    for pat, code in _EXCEPTION_CLAUSE_FLAGS:
        if pat.search(blob):
            found.append(code)
    return tuple(sorted(set(found)))


_SOC_INCOMPLETE_1H_5050_RE = re.compile(
    r"(?:incomplete\s+(?:first|1st)\s+half|before\s+(?:the\s+)?(?:first|1st)\s+half\s+(?:is\s+)?(?:complet|finish)|"
    r"if\s+the\s+first\s+half\s+is\s+not\s+completed)[^.]{0,120}(?:50[\s/\-]*50|0\.50)",
    re.IGNORECASE,
)


def _fallback_resolution_mismatch_reason(mkts: Sequence[CanonicalBinaryMarket]) -> Optional[str]:
    vals = {str(getattr(m, "fallback_resolution_type", "") or "").strip().lower() for m in mkts}
    non_empty = {v for v in vals if v}
    if len(non_empty) > 1:
        return f"FALLBACK_RESOLUTION_TYPE_MISMATCH:{sorted(non_empty)}"
    if non_empty and "" in vals and any(k in non_empty for k in ("none", "equal_split")):
        return f"FALLBACK_RESOLUTION_TYPE_MISMATCH:{sorted(vals)}"
    return None


_HALF_1H_ONLY_RE = re.compile(
    r"\b(?:1st\s+half|first\s+half|1h|h1|halftime|first_half)\b",
    re.IGNORECASE,
)


def _has_1h_fg_incomplete_half_veto(mkts: Sequence[CanonicalBinaryMarket]) -> bool:
    """True when one leg has incomplete-1H `50-50` cancellation prose or mixes `1H` vs Full-Game soccer non-corners."""
    texts = [f"{m.question} {m.group_item_title} {m.description}" for m in mkts]
    has_1h_clause = [_SOC_INCOMPLETE_1H_5050_RE.search(t) is not None for t in texts]
    if any(has_1h_clause) and not all(has_1h_clause):
        return True
    has_1h = [bool(_HALF_1H_ONLY_RE.search(f"{m.question} {m.group_item_title} {m.sports_market_type}")) for m in mkts]
    has_corner = ["corner" in t.lower() for t in texts]
    if any(has_1h) and not all(has_1h) and not all(has_corner):
        return True
    return False


def _make_candidate_id(family: str, sub_type: str, parts: Sequence[str]) -> str:
    raw = f"{family}:{sub_type}:" + "|".join(str(p) for p in parts)
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:14]
    return f"FT_{family}_{sub_type}_{digest}"


def _build_leg_with_optional_inventory(
    instrument_id: str,
    market_id: str,
    label: str,
    holdings: Optional[Mapping[str, InventoryHolding]],
    *,
    weight: float = 1.0,
) -> ActionLeg:
    """
    Uses unlocked pre-held inventory (`ActionType.USE_INVENTORY`) ONLY when `holdings` holds
    `>= DEFAULT_MIN_ORDER_SHARES` of `instrument_id` AND the holding is NOT `D-001` protected (`KMIA`/disputed).
    Otherwise builds standard `ActionType.BUY_CLOB`.
    """
    if holdings and instrument_id in holdings:
        inv = holdings[instrument_id]
        if not inv.is_d001_protected() and float(inv.shares) >= DEFAULT_MIN_ORDER_SHARES * max(1.0, weight):
            return ActionLeg(
                action_type=ActionType.USE_INVENTORY,
                instrument_id=instrument_id,
                weight=weight,
                market_id=market_id,
                label=f"INV:{label}",
            )
    return ActionLeg(
        action_type=ActionType.BUY_CLOB,
        instrument_id=instrument_id,
        weight=weight,
        market_id=market_id,
        label=label,
    )


def _finalize_detected_opportunity(
    verifier: UniversalArbVerifier,
    books: Mapping[str, InstrumentOrderBook],
    holdings: Optional[Mapping[str, InventoryHolding]],
    *,
    candidate_id: str,
    family: str,
    sub_type: str,
    relationship_type: str,
    edge_proof_status: str,
    markets: Sequence[CanonicalBinaryMarket],
    legs: Sequence[ActionLeg],
    states: Sequence[StateSpec],
    title_summary: str,
    rule_verified: bool,
    rule_compatibility_notes: Sequence[str] = (),
    divergence_or_rejection_reasons: Sequence[str] = (),
    is_statistical_or_cross_oracle_only: bool = False,
    requires_exhaustive_partition: bool = False,
    is_exhaustive_partition: bool = True,
    is_mutually_exclusive: bool = True,
    metadata: Optional[Mapping[str, Any]] = None,
) -> DetectedOpportunity:
    """Runs `UniversalArbVerifier.verify_and_simulate` and computes exact dormant near-miss metrics."""
    exp_h = max((m.lockup_hours_estimate[0] for m in markets), default=2.5)
    worst_h = max((m.lockup_hours_estimate[1] for m in markets), default=24.0)
    has_ph = any(m.is_placeholder_outcome for m in markets)
    has_mut_other = any(m.neg_risk_augmented and m.is_other_outcome for m in markets)

    disq_list = list(divergence_or_rejection_reasons) if not rule_verified else []

    cand_struct = CandidateStructure(
        candidate_id=candidate_id,
        family=family,
        legs=tuple(legs),
        states=tuple(states),
        rule_verified=bool(rule_verified),
        rule_disqualifiers=tuple(disq_list),
        is_exhaustive_partition=is_exhaustive_partition,
        is_mutually_exclusive=is_mutually_exclusive,
        requires_exhaustive_partition=requires_exhaustive_partition,
        has_augmented_placeholder_risk=has_ph,
        has_mutable_other_exposure=has_mut_other,
        is_statistical_or_cross_oracle_only=is_statistical_or_cross_oracle_only,
        expected_lockup_hours=exp_h,
        worst_case_lockup_hours=worst_h,
        notes=tuple(rule_compatibility_notes),
    )
    proof = verifier.verify_and_simulate(cand_struct, books, holdings=holdings)

    # Determine if this is a mathematically proven contractual structure sitting within 350 bps of breakeven
    tob_edge = float(proof.gross_top_of_book_edge_per_unit)
    all_books_have_asks = all(
        (books.get(lg.instrument_id) is not None and len(books[lg.instrument_id].asks) > 0)
        for lg in legs
        if lg.action_type == ActionType.BUY_CLOB
    )
    is_dormant = bool(
        rule_verified
        and not is_statistical_or_cross_oracle_only
        and not has_ph
        and not has_mut_other
        and proof.opportunity_class == OpportunityClass.CLASS_E.value
        and all_books_have_asks
        and (-DORMANT_NEAR_MISS_MAX_DEFICIT_PER_UNIT <= tob_edge <= 0.005)
    )
    gap_bps = round(max(0.0, -tob_edge) * 10_000.0, 2) if tob_edge <= 0.0 else 0.0

    return DetectedOpportunity(
        candidate_id=candidate_id,
        family=family,
        sub_type=sub_type,
        relationship_type=relationship_type,
        edge_proof_status=edge_proof_status,
        market_ids=tuple(dict.fromkeys(m.market_id for m in markets)),
        event_ids=tuple(dict.fromkeys(m.event_id for m in markets)),
        instrument_ids=tuple(lg.instrument_id for lg in legs if lg.instrument_id),
        title_summary=title_summary,
        rule_compatibility_notes=tuple(rule_compatibility_notes),
        divergence_or_rejection_reasons=tuple(divergence_or_rejection_reasons),
        is_dormant_near_miss=is_dormant,
        gap_to_breakeven_bps=gap_bps,
        structure=cand_struct,
        proof=proof,
        metadata=dict(metadata or {}),
    )


def _quick_l1_buy_cost_sum(
    legs_tokens_and_mkts: Sequence[Tuple[str, CanonicalBinaryMarket]],
    books: Mapping[str, InstrumentOrderBook],
) -> Optional[float]:
    """Fast L1 pre-check returning sum of V2 net unit ask costs across legs, or `None` if any ask book is empty."""
    tot = 0.0
    for tok, m in legs_tokens_and_mkts:
        bk = books.get(tok)
        if bk is not None and bk.asks:
            px = bk.asks[0].price
            c_u, _, _ = compute_net_buy_cost_per_delivered_share(
                px, fee_rate_bps=bk.fee_rate_bps, fee_exponent=bk.fee_exponent
            )
            tot += c_u
        else:
            return None
    return tot


_CLASS_SORT_RANK: Dict[str, int] = {
    OpportunityClass.CLASS_A.value: 0,
    OpportunityClass.CLASS_B.value: 1,
    OpportunityClass.CLASS_C.value: 3,
    OpportunityClass.CLASS_D.value: 4,
    OpportunityClass.CLASS_E.value: 5,
}


def _rank_and_cap_opportunities(
    cands: List[DetectedOpportunity],
    max_candidates: int,
) -> List[DetectedOpportunity]:
    """
    Sorts candidates so `CLASS_A`, `CLASS_B`, `is_dormant_near_miss`, `CLASS_C`, and `CLASS_D`
    rule-mismatch catches ALWAYS rank ahead of deep-OTM `CLASS_E` structures before capping.
    """
    def _sort_key(op: DetectedOpportunity) -> Tuple[int, float, str]:
        cls_val = op.proof.opportunity_class
        rk = 2 if (op.is_dormant_near_miss and cls_val == OpportunityClass.CLASS_E.value) else _CLASS_SORT_RANK.get(cls_val, 9)
        return (rk, -float(op.proof.gross_top_of_book_edge_per_unit), op.candidate_id)

    cands_sorted = sorted(cands, key=_sort_key)
    if max_candidates > 0 and len(cands_sorted) > max_candidates:
        return cands_sorted[:max_candidates]
    return cands_sorted


# ---------------------------------------------------------------------------
# 4. FAMILY D — Cross-Market Logical Arbitrage (`A => B`, `A perp B`, Containment)
# ---------------------------------------------------------------------------

_ELECTION_OFFICE_RE = re.compile(
    r"\b(presidential\s+election|presidency|president\s+of\s+the\s+united\s+states|"
    r"(?:[a-z]+(?:\s+[a-z]+)?)\s+(?:senate|gubernatorial|governor|mayoral|mayor)\s+election|"
    r"house\s+of\s+representatives|win\s+the\s+(?:house|senate|presidency))\b",
    re.IGNORECASE,
)
_PARTY_WIN_RE = re.compile(
    r"\b(republican(?:\s+party)?|democrat(?:ic)?(?:\s+party)?)\b.*?\b(?:win|control)\b",
    re.IGNORECASE,
)
_EXPLICIT_CANDIDATE_PARTY_RE = re.compile(
    r"(?:\(\s*([RD])\s*\)|\bas\s+the\s+(republican|democratic)\s+nominee\b|\b(republican|democratic)\s+candidate\b)",
    re.IGNORECASE,
)
_TRIFECTA_OR_SWEEP_RE = re.compile(
    r"\b(republican|democratic)\s+(?:trifecta|sweep)\b",
    re.IGNORECASE,
)
_NOMINATION_AND_WIN_RE = re.compile(
    r"^will\s+(.+?)\s+win\s+the\s+(20\d{2})\s+(republican|democratic)\s+presidential\s+nomination\s*\??$",
    re.IGNORECASE,
)
_PRES_WIN_CANDIDATE_RE = re.compile(
    r"^will\s+(.+?)\s+win\s+the\s+(20\d{2})\s+(?:us\s+)?presidential\s+election\s*\??$",
    re.IGNORECASE,
)
_POPULAR_AND_EC_WIN_RE = re.compile(
    r"^will\s+(.+?)\s+win\s+(?:both\s+)?the\s+popular\s+vote\s+and\s+(?:the\s+)?(?:presidency|presidential\s+election)(?:\s+in\s+(20\d{2}))?\s*\??$",
    re.IGNORECASE,
)
_SINGLE_WINNER_QUESTION_RE = re.compile(
    r"^will\s+(.+?)\s+(?:win|be\s+elected|be\s+named|be\s+appointed|be\s+the\s+next)\s+(.+?)\s*\??$",
    re.IGNORECASE,
)
_YEAR_RE = re.compile(r"\b(202[5-9]|203\d)\b")
_STOPWORDS = frozenset(
    {
        "will", "the", "be", "a", "an", "in", "on", "at", "to", "of", "for", "by", "or",
        "and", "is", "are", "was", "were", "this", "that", "from", "with", "as", "who", "what",
        "which", "market", "resolve", "yes", "no", "if",
    }
)


def _norm_entity_text(s: str) -> str:
    cleaned = re.sub(r"[^a-z0-9\s]", " ", str(s or "").lower())
    return " ".join(cleaned.split())


def detect_family_d_logical_arbitrage(
    markets: Sequence[CanonicalBinaryMarket],
    books: Mapping[str, InstrumentOrderBook],
    *,
    verifier: Optional[UniversalArbVerifier] = None,
    holdings: Optional[Mapping[str, InventoryHolding]] = None,
    max_candidates: int = 300,
) -> Tuple[List[DetectedOpportunity], Dict[str, int]]:
    """
    Family D — Cross-Market Logical Arbitrage:
      1. Formal Proposition Implications (`A => B` -> `1 NO_A + 1 YES_B` pays `min_w = $1.00`, `$2.00` on `(0,1)`):
         - Conjunction / Joint-to-Marginal (`Popular Vote AND Presidency => Presidency`,
           `Party Trifecta / Sweep => Party Senate & Party House`, `Pending-Cond & Outcome => Outcome`).
         - Party-Verified Candidate Victory (`Candidate X (R/D) wins Election => Party wins Election`,
           strictly rejecting unverified party-ballot candidates to `CLASS_D`!).
      2. Cross-Market & Non-NegRisk Mutual Exclusions (`A perp B` -> `1 NO_A + 1 NO_B` pays `min_w = $1.00`,
         `$2.00` on `(0,0)`, AND `$0.50 + $0.50 = $1.00` on `50-50` standalone cancellation!).
      3. Natural-Language Similarity Trap Guard: high token-overlap cross-event pairs lacking a proven
         logical rule template are explicitly caught and blocked at `CLASS_D` (`NATURAL_LANGUAGE_SIMILARITY_UNPROVEN`).
    """
    ver = verifier or UniversalArbVerifier()
    results: List[DetectedOpportunity] = []
    rejection_counts: Dict[str, int] = {}

    active = [
        m for m in markets
        if not m.closed_or_archived and m.is_standard_yes_no and m.yes_token_id and m.no_token_id
        and not m.is_d001_disputed_quarantined()
    ]

    def _bump(reason: str) -> None:
        rejection_counts[reason] = rejection_counts.get(reason, 0) + 1

    def _eval_implication(
        m_a: CanonicalBinaryMarket,
        m_b: CanonicalBinaryMarket,
        sub_type: str,
        notes: List[str],
        extra_reasons: Optional[List[str]] = None,
    ) -> None:
        if m_a.market_id == m_b.market_id:
            return
        reasons = list(extra_reasons or [])
        auth_a = extract_resolution_authority_signature(m_a)
        auth_b = extract_resolution_authority_signature(m_b)
        if auth_a != "UNSPECIFIED_AUTHORITY" and auth_b != "UNSPECIFIED_AUTHORITY" and auth_a != auth_b:
            reasons.append(f"RESOLUTION_AUTHORITY_MISMATCH:{auth_a}_vs_{auth_b}")

        exc_a = set(extract_exception_clause_signature(m_a))
        exc_b = set(extract_exception_clause_signature(m_b))
        if ("EXCLUDES_INTERIM_ACTING" in exc_a and "INCLUDES_INTERIM_ACTING" in exc_b) or (
            "INCLUDES_INTERIM_ACTING" in exc_a and "EXCLUDES_INTERIM_ACTING" in exc_b
        ):
            reasons.append("INTERIM_ACTING_OFFICEHOLDER_MISMATCH")

        # Asymmetric void check: `NO_A + YES_B` under `(cancel_a='50_50', cancel_b='NEGRISK_NO')` pays `0.5 + 0.0 = $0.50 < $1.00`!
        ca, cb = m_a.cancel_rule_tag, m_b.cancel_rule_tag
        if ca == "50_50" and cb == "NEGRISK_NO":
            reasons.append("ASYMMETRIC_VOID_SETTLEMENT_5050_VS_NEGRISK_NO")
        fb_mis = _fallback_resolution_mismatch_reason([m_a, m_b])
        if fb_mis:
            reasons.append(fb_mis)
        if _has_1h_fg_incomplete_half_veto([m_a, m_b]):
            reasons.append("SOC_1H_TO_FG_INCOMPLETE_1H_50_50_VETO")

        for r in reasons:
            _bump(r.split(":")[0])

        states = StateSpaceBuilder.two_market_logical_states(
            m_a.yes_token_id,
            m_a.no_token_id,
            m_b.yes_token_id,
            m_b.no_token_id,
            relation="A_IMPLIES_B" if not reasons else "UNCONSTRAINED",
            cancel_rule_a=ca,
            cancel_rule_b=cb,
            oracle_mismatch=any(r.startswith("RESOLUTION_AUTHORITY_MISMATCH") for r in reasons),
        )
        legs = [
            _build_leg_with_optional_inventory(m_a.no_token_id, m_a.market_id, f"NO[{m_a.group_item_title or m_a.question[:36]}]", holdings),
            _build_leg_with_optional_inventory(m_b.yes_token_id, m_b.market_id, f"YES[{m_b.group_item_title or m_b.question[:36]}]", holdings),
        ]
        cid = _make_candidate_id("D", sub_type, [m_a.market_id, m_b.market_id])
        rule_ok = len(reasons) == 0
        results.append(
            _finalize_detected_opportunity(
                ver,
                books,
                holdings,
                candidate_id=cid,
                family="FAMILY_D_CROSS_MARKET_LOGICAL",
                sub_type=sub_type,
                relationship_type="A_IMPLIES_B",
                edge_proof_status="VERIFIED_MATHEMATICAL" if rule_ok else "RULE_MISMATCH_REJECTED",
                markets=[m_a, m_b],
                legs=legs,
                states=states,
                title_summary=f"[{sub_type}] ({m_a.question[:48]}) => ({m_b.question[:48]})",
                rule_verified=rule_ok,
                rule_compatibility_notes=notes,
                divergence_or_rejection_reasons=reasons,
            )
        )

    # Index markets by `(year, office/chamber)` for Trifecta / Party / Candidate / Popular+EC links
    house_party_mkts: Dict[Tuple[str, str], CanonicalBinaryMarket] = {}
    senate_party_mkts: Dict[Tuple[str, str], CanonicalBinaryMarket] = {}
    pres_cand_mkts: Dict[Tuple[str, str], CanonicalBinaryMarket] = {}
    pres_party_mkts: Dict[Tuple[str, str], CanonicalBinaryMarket] = {}

    _d_neg_or_margin_re = re.compile(
        r"\b(?:not|never|fail(?:s)?\s+to|won't|will\s+not|cannot|can't|lose\s+the)\b|"
        r"\b(?:by\s+[><=]?\s*\d+|more\s+than\s+\d+\s*seats|at\s+least\s+\d+\s*seats|\d+\+\s*seats)\b",
        re.IGNORECASE,
    )

    for m in active:
        if _d_neg_or_margin_re.search(m.question):
            continue
        q_l = m.question.lower()
        ev_l = f"{m.event_slug} {m.event_title}".lower()
        yr_m = _YEAR_RE.search(f"{m.question} {m.event_title} {m.end_date_iso}")
        yr = yr_m.group(1) if yr_m else "ANY"
        grp_l = m.group_item_title.lower()

        if ("which party will win the house" in ev_l or "win the house" in q_l) and "trifecta" not in ev_l and "sweep" not in ev_l:
            if "republican" in grp_l or "republican" in q_l:
                house_party_mkts.setdefault((yr, "republican"), m)
            elif "democrat" in grp_l or "democrat" in q_l:
                house_party_mkts.setdefault((yr, "democratic"), m)

        if ("which party will win the senate" in ev_l or "win the senate" in q_l) and "pending" not in ev_l and "trifecta" not in ev_l:
            if "republican" in grp_l or "republican" in q_l:
                senate_party_mkts.setdefault((yr, "republican"), m)
            elif "democrat" in grp_l or "democrat" in q_l:
                senate_party_mkts.setdefault((yr, "democratic"), m)

        mp_cand = _PRES_WIN_CANDIDATE_RE.match(m.question.strip())
        if mp_cand:
            cand_norm = _norm_entity_text(mp_cand.group(1))
            c_yr = mp_cand.group(2)
            if "party" in cand_norm and ("republican" in cand_norm or "democrat" in cand_norm):
                pty = "republican" if "republican" in cand_norm else "democratic"
                pres_party_mkts.setdefault((c_yr, pty), m)
            else:
                pres_cand_mkts.setdefault((c_yr, cand_norm), m)
        elif "presidential election winner" in ev_l and ("party" in ev_l or "party" in q_l):
            if "republican" in grp_l or "republican" in q_l:
                pres_party_mkts.setdefault((yr, "republican"), m)
            elif "democrat" in grp_l or "democrat" in q_l:
                pres_party_mkts.setdefault((yr, "democratic"), m)

    # D.1a: Trifecta / Sweep => Chamber Control (`A and B => A`, `A and B => B`)
    for m in active:
        if _d_neg_or_margin_re.search(m.question):
            continue
        blob = f"{m.event_title} {m.question}"
        m_tri = _TRIFECTA_OR_SWEEP_RE.search(blob)
        if m_tri and "no " not in m.group_item_title.lower():
            pty = "republican" if m_tri.group(1).lower().startswith("rep") else "democratic"
            yr_m = _YEAR_RE.search(f"{blob} {m.end_date_iso}")
            yr = yr_m.group(1) if yr_m else "ANY"
            if (yr, pty) in senate_party_mkts:
                _eval_implication(
                    m,
                    senate_party_mkts[(yr, pty)],
                    "TRIFECTA_IMPLIES_SENATE",
                    [f"{pty.title()} Trifecta/Sweep ({yr}) requires winning Senate control"],
                )
            if (yr, pty) in house_party_mkts:
                _eval_implication(
                    m,
                    house_party_mkts[(yr, pty)],
                    "TRIFECTA_IMPLIES_HOUSE",
                    [f"{pty.title()} Trifecta/Sweep ({yr}) requires winning House control"],
                )

        # D.1b: Popular Vote AND Presidency => Presidency
        m_pop = _POPULAR_AND_EC_WIN_RE.match(m.question.strip())
        if m_pop:
            c_norm = _norm_entity_text(m_pop.group(1))
            yr_m = _YEAR_RE.search(f"{m.question} {m.event_title} {m.end_date_iso}")
            c_yr = m_pop.group(2) or (yr_m.group(1) if yr_m else "ANY")
            if (c_yr, c_norm) in pres_cand_mkts:
                _eval_implication(
                    m,
                    pres_cand_mkts[(c_yr, c_norm)],
                    "CONJUNCTION_POPULAR_AND_PRESIDENCY",
                    ["Winning both Popular Vote and Presidency strictly implies winning Presidency"],
                )

        # D.1c: Pending-Condition Joint Outcome (`Cond C; R Senate`) => Marginal (`R Senate`)
        if "who-wins-the-senate-pending-" in m.event_slug.lower():
            grp_l = m.group_item_title.lower()
            yr_m = _YEAR_RE.search(f"{m.event_title} {m.end_date_iso}")
            yr = yr_m.group(1) if yr_m else "2026"
            if not grp_l.startswith("no "):
                if ("r senate" in grp_l or "republican" in grp_l) and (yr, "republican") in senate_party_mkts:
                    _eval_implication(
                        m,
                        senate_party_mkts[(yr, "republican")],
                        "CONDITIONAL_JOINT_IMPLIES_MARGINAL",
                        ["Joint event (Condition C AND R Senate) strictly implies R Senate"],
                    )
                elif ("d senate" in grp_l or "democrat" in grp_l) and (yr, "democratic") in senate_party_mkts:
                    _eval_implication(
                        m,
                        senate_party_mkts[(yr, "democratic")],
                        "CONDITIONAL_JOINT_IMPLIES_MARGINAL",
                        ["Joint event (Condition C AND D Senate) strictly implies D Senate"],
                    )

    # D.1d: Candidate Wins Presidency => Party Wins Presidency (ONLY when candidate ballot party is explicitly verified!)
    for (c_yr, c_norm), m_cand in pres_cand_mkts.items():
        party_match = _EXPLICIT_CANDIDATE_PARTY_RE.search(f"{m_cand.question} {m_cand.group_item_title} {m_cand.description}")
        if party_match:
            raw_p = (party_match.group(1) or party_match.group(2) or party_match.group(3) or "").lower()
            pty = "republican" if raw_p.startswith("r") else "democratic"
            if (c_yr, pty) in pres_party_mkts:
                _eval_implication(
                    m_cand,
                    pres_party_mkts[(c_yr, pty)],
                    "CANDIDATE_IMPLIES_PARTY",
                    [f"Explicit party ballot verification ({pty}) links candidate win to party win"],
                )
        else:
            # Check if there is a Party market for the same year: without explicit ballot-party rule,
            # an independent/third-party switch breaks `Candidate => Party` -> emit explicit CLASS_D guard if mispriced!
            for pty in ("republican", "democratic"):
                if pty in f"{m_cand.description}".lower() and (c_yr, pty) in pres_party_mkts:
                    _eval_implication(
                        m_cand,
                        pres_party_mkts[(c_yr, pty)],
                        "CANDIDATE_IMPLIES_PARTY_UNVERIFIED_BALLOT",
                        ["Candidate description mentions party without binding ballot-ticket clause"],
                        extra_reasons=["UNVERIFIED_PARTY_BALLOT_RULE"],
                    )

    # D.2: Mutual Exclusion (`A perp B` -> `1 NO_A + 1 NO_B`) across non-NegRisk single-winner slates & cross-event opposites
    by_single_winner_prize: Dict[str, List[Tuple[str, CanonicalBinaryMarket]]] = {}
    for m in active:
        # Skip intra-event NegRisk slates here only if already covered by Family C? Wait: cross-event or non-NegRisk
        # single-winner slates are Family D's core mutual-exclusion domain!
        mw = _SINGLE_WINNER_QUESTION_RE.match(m.question.strip()) if (
            m.question[:5].lower() == "will " and (" win " in m.question.lower() or " be " in m.question.lower())
        ) else None
        if mw:
            subj = _norm_entity_text(mw.group(1))
            raw_prize = mw.group(2).strip()
            prize = _norm_entity_text(raw_prize)
            if subj and prize and len(prize) >= 8 and not m.is_placeholder_outcome and not m.is_other_outcome:
                # `BUG-LS-2`: Strip benign 4-digit election/season years (`2026..2039`) and league names (`Formula 1`, `Ligue 1`),
                # then reject ANY remaining count/range digits, `%`, plural count nouns (`seats`, `votes`, `medals`, `games`, `states`, ...),
                # or multi-winner / range quantifiers (`between`, `at least`, `more than`, `top`, `playoffs`, `nominations`)!
                raw_prize_no_yr = re.sub(r"\b(?:19|20)\d{2}\b", "", raw_prize.lower())
                raw_prize_no_yr = re.sub(r"\b(?:formula|ligue|division|tier)\s+\d+\b", "", raw_prize_no_yr)
                is_multi_or_count_predicate = bool(
                    re.search(
                        r"\d|%"
                        r"|\b(?:top|playoffs?|a\s+medal|medals|nominat\w*|a\s+seat|seats|votes|games|matches|states|"
                        r"districts|awards|stages|rounds|sets|maps|points|goals|titles|races|counties|provinces|regions|"
                        r"between|at\s+least|at\s+most|more\s+than|fewer\s+than|less\s+than|over|under|or\s+more|or\s+fewer)\b",
                        raw_prize_no_yr,
                    )
                )
                if not is_multi_or_count_predicate:
                    auth = extract_resolution_authority_signature(m)
                    by_single_winner_prize.setdefault(f"{prize}::{auth}", []).append((subj, m))

    for prize_key, entries in by_single_winner_prize.items():
        if len(entries) < 2:
            continue
        # Focus on cross-event pairs OR non-NegRisk multi-market events
        entries_sorted = sorted(
            entries,
            key=lambda pair: (
                books[pair[1].no_token_id].asks[0].price
                if (pair[1].no_token_id in books and books[pair[1].no_token_id].asks)
                else 1.5
            ),
        )
        checked_pairs = 0
        for i in range(min(len(entries_sorted), 8)):
            subj_a, m_a = entries_sorted[i]
            for j in range(i + 1, min(len(entries_sorted), 10)):
                subj_b, m_b = entries_sorted[j]
                if subj_a == subj_b or m_a.market_id == m_b.market_id:
                    continue
                if bool(m_a.event_id.strip()) and m_a.event_id == m_b.event_id and m_a.neg_risk and m_b.neg_risk:
                    # Intra-event NegRisk NO pairs belong to Family C unless cross-event
                    continue
                if checked_pairs >= 6:
                    break
                l1_sum = _quick_l1_buy_cost_sum([(m_a.no_token_id, m_a), (m_b.no_token_id, m_b)], books)
                if l1_sum is not None and l1_sum > 1.0 + DORMANT_NEAR_MISS_MAX_DEFICIT_PER_UNIT and checked_pairs >= 1:
                    continue
                checked_pairs += 1
                reasons_me: List[str] = []
                is_party_a = bool(re.search(r"\b(?:party|republican|democratic|democrat|labour|conservative|liberal|green|coalition)\b", subj_a))
                is_party_b = bool(re.search(r"\b(?:party|republican|democratic|democrat|labour|conservative|liberal|green|coalition)\b", subj_b))
                if is_party_a != is_party_b:
                    reasons_me.append("PARTY_VS_CANDIDATE_NOT_MUTUALLY_EXCLUSIVE")
                if m_a.end_ts and m_b.end_ts and abs(m_a.end_ts - m_b.end_ts) > 7 * 86400.0:
                    reasons_me.append("DISJOINT_CUTOFF_WINDOW_MISMATCH")
                for r in reasons_me:
                    _bump(r)
                states_me = StateSpaceBuilder.two_market_logical_states(
                    m_a.yes_token_id,
                    m_a.no_token_id,
                    m_b.yes_token_id,
                    m_b.no_token_id,
                    relation="MUTUAL_EXCLUSION" if not reasons_me else "UNCONSTRAINED",
                    cancel_rule_a=m_a.cancel_rule_tag,
                    cancel_rule_b=m_b.cancel_rule_tag,
                )
                legs_me = [
                    _build_leg_with_optional_inventory(m_a.no_token_id, m_a.market_id, f"NO[{subj_a[:28]}]", holdings),
                    _build_leg_with_optional_inventory(m_b.no_token_id, m_b.market_id, f"NO[{subj_b[:28]}]", holdings),
                ]
                cid_me = _make_candidate_id("D", "MUTUAL_EXCLUSION", sorted([m_a.market_id, m_b.market_id]))
                results.append(
                    _finalize_detected_opportunity(
                        ver,
                        books,
                        holdings,
                        candidate_id=cid_me,
                        family="FAMILY_D_CROSS_MARKET_LOGICAL",
                        sub_type="MUTUAL_EXCLUSION_NO_PAIR",
                        relationship_type="MUTUAL_EXCLUSION",
                        edge_proof_status="VERIFIED_MATHEMATICAL" if not reasons_me else "RULE_MISMATCH_REJECTED",
                        markets=[m_a, m_b],
                        legs=legs_me,
                        states=states_me,
                        title_summary=f"[MUTUAL_EXCLUSION] NO({subj_a[:28]}) + NO({subj_b[:28]}) on '{prize_key.split('::')[0][:40]}'",
                        rule_verified=len(reasons_me) == 0,
                        rule_compatibility_notes=["Single-winner office/title guarantees at most one YES (`NO_A + NO_B >= $1.00`)"],
                        divergence_or_rejection_reasons=reasons_me,
                    )
                )

    return _rank_and_cap_opportunities(results, max_candidates), rejection_counts



def evaluate_explicit_logical_pair(
    m_a: CanonicalBinaryMarket,
    m_b: CanonicalBinaryMarket,
    books: Mapping[str, InstrumentOrderBook],
    *,
    claimed_relation: str = "A_IMPLIES_B",
    has_formal_rule_proof: bool = False,
    verifier: Optional[UniversalArbVerifier] = None,
    holdings: Optional[Mapping[str, InventoryHolding]] = None,
) -> DetectedOpportunity:
    """
    Direct pair verifier for Family D (and `@qa-auditor` adversarial probes):
      - Enforces exact implication direction (`A_IMPLIES_B` -> `NO_A + YES_B`, NEVER converse `YES_A + NO_B`!).
      - Blocks natural-language similarity (`has_formal_rule_proof=False`) at `CLASS_D`!
      - Blocks authority / void asymmetry mismatches at `CLASS_D`!
    """
    ver = verifier or UniversalArbVerifier()
    rel = str(claimed_relation or "A_IMPLIES_B").strip().upper()
    reasons: List[str] = []
    if not has_formal_rule_proof:
        reasons.append("NATURAL_LANGUAGE_SIMILARITY_ONLY_NO_RULE_PROOF")

    auth_a = extract_resolution_authority_signature(m_a)
    auth_b = extract_resolution_authority_signature(m_b)
    if auth_a != "UNSPECIFIED_AUTHORITY" and auth_b != "UNSPECIFIED_AUTHORITY" and auth_a != auth_b:
        reasons.append(f"RESOLUTION_AUTHORITY_MISMATCH:{auth_a}_vs_{auth_b}")

    ca, cb = m_a.cancel_rule_tag, m_b.cancel_rule_tag
    fb_mis = _fallback_resolution_mismatch_reason([m_a, m_b])
    if fb_mis:
        reasons.append(fb_mis)
    if _has_1h_fg_incomplete_half_veto([m_a, m_b]):
        reasons.append("SOC_1H_TO_FG_INCOMPLETE_1H_50_50_VETO")
    if rel == "A_IMPLIES_B":
        if ca == "50_50" and cb == "NEGRISK_NO":
            reasons.append("ASYMMETRIC_VOID_SETTLEMENT_5050_VS_NEGRISK_NO")
        legs = [
            _build_leg_with_optional_inventory(m_a.no_token_id, m_a.market_id, f"NO[{m_a.question[:32]}]", holdings),
            _build_leg_with_optional_inventory(m_b.yes_token_id, m_b.market_id, f"YES[{m_b.question[:32]}]", holdings),
        ]
    elif rel == "B_IMPLIES_A":
        if cb == "50_50" and ca == "NEGRISK_NO":
            reasons.append("ASYMMETRIC_VOID_SETTLEMENT_5050_VS_NEGRISK_NO")
        legs = [
            _build_leg_with_optional_inventory(m_b.no_token_id, m_b.market_id, f"NO[{m_b.question[:32]}]", holdings),
            _build_leg_with_optional_inventory(m_a.yes_token_id, m_a.market_id, f"YES[{m_a.question[:32]}]", holdings),
        ]
    elif rel in {"MUTUAL_EXCLUSION", "DISJOINT"}:
        legs = [
            _build_leg_with_optional_inventory(m_a.no_token_id, m_a.market_id, f"NO[{m_a.question[:32]}]", holdings),
            _build_leg_with_optional_inventory(m_b.no_token_id, m_b.market_id, f"NO[{m_b.question[:32]}]", holdings),
        ]
    else:
        reasons.append(f"UNSUPPORTED_LOGICAL_RELATION:{rel}")
        legs = [
            _build_leg_with_optional_inventory(m_a.yes_token_id, m_a.market_id, f"YES[{m_a.question[:32]}]", holdings),
            _build_leg_with_optional_inventory(m_b.no_token_id, m_b.market_id, f"NO[{m_b.question[:32]}]", holdings),
        ]

    states = StateSpaceBuilder.two_market_logical_states(
        m_a.yes_token_id,
        m_a.no_token_id,
        m_b.yes_token_id,
        m_b.no_token_id,
        relation=rel if not reasons else "UNCONSTRAINED",
        cancel_rule_a=ca,
        cancel_rule_b=cb,
        oracle_mismatch=any(r.startswith("RESOLUTION_AUTHORITY_MISMATCH") for r in reasons),
    )
    rule_ok = len(reasons) == 0
    return _finalize_detected_opportunity(
        ver,
        books,
        holdings,
        candidate_id=_make_candidate_id("D", rel, [m_a.market_id, m_b.market_id]),
        family="FAMILY_D_CROSS_MARKET_LOGICAL",
        sub_type=f"EXPLICIT_{rel}",
        relationship_type=rel,
        edge_proof_status="VERIFIED_MATHEMATICAL" if rule_ok else "RULE_MISMATCH_REJECTED",
        markets=[m_a, m_b],
        legs=legs,
        states=states,
        title_summary=f"{m_a.question[:48]} [{rel}] {m_b.question[:48]}",
        rule_verified=rule_ok,
        rule_compatibility_notes=["Formal proposition proof verified"] if rule_ok else [],
        divergence_or_rejection_reasons=reasons,
    )


# ---------------------------------------------------------------------------
# 5. FAMILY E — Temporal & Deadline Arbitrage (`Event by T1 => Event by T2`)
# ---------------------------------------------------------------------------

_MONTH_NUMS: Dict[str, int] = {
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

_DEADLINE_TAIL_RE = re.compile(
    r"\s+(?P<prep>by|before|on\s+or\s+before|through|until|prior\s+to|in)\s+"
    r"(?P<date_expr>"
    r"(?:end\s+of\s+)?(?:q[1-4]\s+20\d{2}|20\d{2})"
    r"|(?:january|february|march|april|may|june|july|august|september|october|november|december"
    r"|jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec)\.?\s+\d{1,2}(?:,?\s*20\d{2})?"
    r"|(?:end\s+of\s+)?(?:january|february|march|april|may|june|july|august|september|october|november|december)(?:\s+20\d{2})?"
    r"|20\d{2}-\d{2}-\d{2}"
    r")(?:\s+(?:ET|EDT|EST|PT|PDT|PST|CT|CDT|CST|MT|UTC|GMT|CET|CEST|EET|IRST|JST|HKT|KST))?\s*\??$",
    re.IGNORECASE,
)
_EXPLICIT_TIME_OF_DAY_RE = re.compile(
    r"\b(\d{1,2}):(\d{2})(?::(\d{2}))?\s*(AM|PM)?\b",
    re.IGNORECASE,
)
_SURVIVAL_STEM_RE = re.compile(
    r"\b(?:remain(?:s)?\s+(?:in\s+office|in\s+effect|above|leader|ceo|president|prime\s+minister)"
    r"|continue(?:s)?\s+through|stay(?:s)?\s+in\s+office|hold(?:s)?\s+through|still\s+be\s+in\s+office)\b",
    re.IGNORECASE,
)
_PERIOD_ISOLATED_PREP_RE = re.compile(
    r"\b(?:during\s+(?:the\s+)?(?:month|quarter|week)|between\s+[a-z]+\s+\d+\s+and\s+[a-z]+\s+\d+)\b",
    re.IGNORECASE,
)


def _last_day_of_month(year: int, month: int) -> int:
    if month == 12:
        return 31
    return (date(year, month + 1, 1) - timedelta(days=1)).day


def _parse_cutoff_epoch_in_tz(
    date_expr: str,
    prep: str,
    tz_iana: str,
    description: str,
    ref_end_ts: Optional[float],
    *,
    override_tod: Optional[Tuple[int, int, int]] = None,
) -> Optional[Tuple[float, bool]]:
    """
    Parses `(cutoff_utc_epoch, is_isolated_period)` in the market's exact contractual timezone `tz_iana`.
    Note: `"before Month DD"` with no explicit `11:59 PM` in rules means `00:00:00` at start of `Month DD`
    UNLESS Polymarket's description explicitly states `"by Month DD, 11:59 PM"`! We inspect `description` first!
    """
    tz_obj = resolve_tz(tz_iana)
    de = " ".join(date_expr.strip().lower().replace(".", "").split())
    pr = " ".join(prep.strip().lower().split())
    desc_l = description.lower()

    # `BUG-LS-4`: Extract explicit time-of-day ONLY when anchored to a resolution/deadline/close clause
    # (never grab unrelated background prose like `"BLS releases reports at 8:30 AM ET"` ahead of `"by Nov 30, 11:59 PM ET"`!).
    hh, mm, ss = 23, 59, 59
    strict_before_midnight = False
    deadline_tod_matches: List[re.Match[str]] = []
    for cand_tod in _EXPLICIT_TIME_OF_DAY_RE.finditer(description):
        ctx_before = description[max(0, cand_tod.start() - 80) : cand_tod.start()].lower()
        ctx_after = description[cand_tod.end() : min(len(description), cand_tod.end() + 45)].lower()
        # Reject background agency release-schedule sentences (`releases/published/opens at 8:30 AM`) unless immediately inside `resolve ... by`
        is_release_prose = bool(re.search(r"\b(?:releases?|released|publishes?|published|scheduled|opens?)\b[^.!?\n]*$", ctx_before))
        has_cutoff_cue = bool(
            re.search(
                r"(?:\b(?:by|before|prior\s+to|until|through|cutoff|deadline|specified\s+date|end\s+of|close(?:\s+price)?\s+at|"
                r"closing(?:\s+snapshot)?\s+at|snapshot\s+at|settlement(?:\s+price)?\s+at|resolves?\s+[^\n.!?]{0,60}\bat)\b"
                r"|\b(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|"
                r"sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\s+\d{1,2}(?:,?\s*20\d{2})?\s*,?\s*$)",
                ctx_before,
            )
            or re.search(r"^\s*(?:et|est|edt|utc|gmt|pt|ct)?\s*(?:on\s+[a-z]+\s+\d{1,2}|cutoff|deadline)", ctx_after)
        )
        if has_cutoff_cue and not is_release_prose:
            deadline_tod_matches.append(cand_tod)

    m_tod = deadline_tod_matches[-1] if deadline_tod_matches else None
    if m_tod:
        raw_h = int(m_tod.group(1))
        raw_m = int(m_tod.group(2))
        raw_s = int(m_tod.group(3) or (59 if raw_m == 59 else 0))
        ampm = (m_tod.group(4) or "").upper()
        if ampm == "PM" and raw_h < 12:
            raw_h += 12
        elif ampm == "AM" and raw_h == 12:
            raw_h = 0
        if 0 <= raw_h <= 23 and 0 <= raw_m <= 59:
            hh, mm, ss = raw_h, raw_m, raw_s
    elif override_tod is not None:
        hh, mm, ss = override_tod
    elif pr in {"before", "prior to"} and "11:59" not in desc_l and "23:59" not in desc_l and "end of" not in de:
        # Pure `"before April 2, 2027"` without `11:59 PM` in rules means strictly before April 2 (`Apr 1 23:59:59`)!
        hh, mm, ss = 0, 0, 0
        strict_before_midnight = True

    def _adj(ts_val: float) -> float:
        return (ts_val - 1.0) if strict_before_midnight else ts_val

    ref_year = datetime.fromtimestamp(ref_end_ts, tz=timezone.utc).year if ref_end_ts else 2026

    # 1. ISO `YYYY-MM-DD`
    m_iso = re.match(r"^(20\d{2})-(\d{2})-(\d{2})$", de)
    if m_iso:
        dt = datetime(int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3)), hh, mm, ss, tzinfo=tz_obj)
        return _adj(float(dt.timestamp())), False

    # 2. Quarter `(end of )?q[1-4] YYYY`
    m_q = re.match(r"^(?:end\s+of\s+)?q([1-4])\s+(20\d{2})$", de)
    if m_q:
        q_idx, yr = int(m_q.group(1)), int(m_q.group(2))
        if pr in {"before", "prior to"} and "end of" not in de:
            start_m = (q_idx - 1) * 3 + 1
            dt = datetime(yr, start_m, 1, 0, 0, 0, tzinfo=tz_obj)
            return float(dt.timestamp()) - 1.0, False
        end_m = q_idx * 3
        ld = _last_day_of_month(yr, end_m)
        dt = datetime(yr, end_m, ld, 23, 59, 59, tzinfo=tz_obj)
        return float(dt.timestamp()), (pr == "in")

    # 3. Year `(end of )?YYYY`
    m_yr = re.match(r"^(?:end\s+of\s+)?(20\d{2})$", de)
    if m_yr:
        yr = int(m_yr.group(1))
        if pr in {"before", "prior to"} and "end of" not in de:
            # `"before 2027"` ALWAYS means Dec 31, 2026 23:59:59 (`Jan 1, 2027 00:00:00 - 1s`), even when rules state `"Dec 31, 2026, 11:59 PM"`!
            dt = datetime(yr, 1, 1, 0, 0, 0, tzinfo=tz_obj)
            return float(dt.timestamp()) - 1.0, False
        dt = datetime(yr, 12, 31, 23, 59, 59, tzinfo=tz_obj)
        return float(dt.timestamp()), False

    # 4. `Month DD(, YYYY)?`
    m_md = re.match(r"^([a-z]+)\s+(\d{1,2})(?:,?\s*(20\d{2}))?$", de)
    if m_md and m_md.group(1) in _MONTH_NUMS:
        mon = _MONTH_NUMS[m_md.group(1)]
        day = int(m_md.group(2))
        if m_md.group(3):
            yr = int(m_md.group(3))
            try:
                return _adj(float(datetime(yr, mon, day, hh, mm, ss, tzinfo=tz_obj).timestamp())), False
            except ValueError:
                return None
        # Yearless `Month DD` (handle `Dec 31` when `endDate` is `Jan 1 04:59Z` or umbrella `endDate`!)
        cands: List[float] = []
        for y_try in (ref_year - 1, ref_year, ref_year + 1):
            try:
                ts_c = _adj(float(datetime(y_try, mon, day, hh, mm, ss, tzinfo=tz_obj).timestamp()))
                cands.append(ts_c)
            except ValueError:
                continue
        if not cands:
            return None
        if ref_end_ts is not None:
            causal = [t for t in cands if t <= ref_end_ts + 2.0 * 86400.0]
            pool = causal if causal else cands
            return min(pool, key=lambda t: abs(t - ref_end_ts)), False
        return cands[1] if len(cands) > 1 else cands[0], False

    # 5. `(end of )?Month( YYYY)?`
    m_mo = re.match(r"^(?:end\s+of\s+)?([a-z]+)(?:\s+(20\d{2}))?$", de)
    if m_mo and m_mo.group(1) in _MONTH_NUMS:
        mon = _MONTH_NUMS[m_mo.group(1)]
        yr = int(m_mo.group(2)) if m_mo.group(2) else ref_year
        if not m_mo.group(2) and ref_end_ts is not None:
            # Pick year closest to `ref_end_ts` without exceeding `ref_end_ts + 5d`
            best_y = yr
            best_gap = 1e18
            for y_try in (ref_year - 1, ref_year, ref_year + 1):
                ld_t = _last_day_of_month(y_try, mon)
                ts_t = float(datetime(y_try, mon, ld_t, 23, 59, 59, tzinfo=tz_obj).timestamp())
                if ts_t <= ref_end_ts + 5.0 * 86400.0 and abs(ts_t - ref_end_ts) < best_gap:
                    best_gap = abs(ts_t - ref_end_ts)
                    best_y = y_try
            yr = best_y
        if pr == "before" and "end of" not in de:
            return float(datetime(yr, mon, 1, 0, 0, 0, tzinfo=tz_obj).timestamp()), False
        ld = _last_day_of_month(yr, mon)
        is_iso = pr == "in" and "end of" not in de
        return float(datetime(yr, mon, ld, 23, 59, 59, tzinfo=tz_obj).timestamp()), is_iso

    return None


@dataclass(frozen=True)
class ParsedTemporalContract:
    market: CanonicalBinaryMarket
    proposition_stem: str
    temporal_mode: str  # "FIRST_PASSAGE" | "SURVIVAL" | "ISOLATED_WINDOW"
    cutoff_ts_utc: float
    window_start_ts_utc: Optional[float]
    tz_tag: str
    tz_iana: str
    authority_sig: str
    exception_sig: Tuple[str, ...]


def parse_temporal_contract(m: CanonicalBinaryMarket) -> Optional[ParsedTemporalContract]:
    """Parses any binary market with an explicit temporal cutoff across ALL Polymarket categories."""
    if not m.is_standard_yes_no or m.closed_or_archived or not m.yes_token_id or not m.no_token_id:
        return None
    if m.sports_market_type or m.is_placeholder_outcome or m.is_other_outcome:
        return None
    if m.is_d001_disputed_quarantined():
        return None

    q_clean = " ".join(m.question.strip().split())
    q_clean_l = q_clean.lower()
    mt = _DEADLINE_TAIL_RE.search(q_clean) if any(
        kw in q_clean_l for kw in (" by ", " before ", " through ", " until ", " prior to ", " in 20", " in q")
    ) else None
    stem_raw = ""
    prep = "by"
    date_expr = ""
    if mt:
        stem_raw = q_clean[: mt.start()].strip()
        prep = mt.group("prep")
        date_expr = mt.group("date_expr")
    elif m.group_item_title and ("by " in m.event_title.lower() or "before " in m.event_title.lower() or "through " in m.event_title.lower()):
        # Multi-market event where `event_title` is `"Event X by...?"` and `groupItemTitle` is `"December 31"`
        ev_clean = re.sub(r"\.\.\.\??$|\s+by\s*\??$|\s+before\s*\??$", "", m.event_title.strip(), flags=re.I)
        stem_raw = ev_clean
        prep = "through" if "through" in m.event_title.lower() else ("before" if "before" in m.event_title.lower() else "by")
        date_expr = m.group_item_title.strip()
    else:
        return None

    tz_tag, tz_iana = extract_timezone_signature(m)
    parsed_cut = _parse_cutoff_epoch_in_tz(date_expr, prep, tz_iana, m.description, m.end_ts)
    if parsed_cut is None:
        return None
    cutoff_ts, is_iso_month = parsed_cut

    blob_l = f"{m.question} {m.description}".lower()
    stem_l = stem_raw.lower()
    # Strip embedded complement clauses like `"agrees not to join"` / `"votes not to"` before testing outer main-verb negation!
    stem_outer_l = re.sub(
        r"\b(?:agrees?|pledges?|votes?|commits?|vows?|decides?|promises?|plans?)\s+not\s+to\b",
        "agrees_to",
        stem_l,
    )
    has_stem_negation = bool(
        re.search(r"\b(?:not|never|fail(?:s)?\s+to|without|no\s+(?!longer\b)[a-z]+)\b|n't\b", stem_outer_l)
    )
    # Reversible status predicates like `"Perim Island no longer under Houthi control by Date"` can flip and revert
    # between T1 and T2 unless explicitly defined as irreversible `"at any point"`, so quarantine as `ISOLATED_WINDOW`.
    has_reversible_status_phrase = bool(
        re.search(r"\bno\s+longer\b", stem_l) and not re.search(r"\bat\s+any\s+(?:point|time)\b", blob_l)
    )
    if _PERIOD_ISOLATED_PREP_RE.search(blob_l) or is_iso_month or has_reversible_status_phrase:
        mode = "ISOLATED_WINDOW"
    elif _SURVIVAL_STEM_RE.search(blob_l) or prep.strip().lower() in {"through", "until"} or has_stem_negation:
        # `"Will X NOT happen by T?"` is mathematically a survival predicate (`tau > T2 => tau > T1`, i.e., `B_IMPLIES_A`!)
        mode = "SURVIVAL"
    else:
        mode = "FIRST_PASSAGE"

    # Normalize proposition stem (preserving `+`, `-`, `<`, `>`, `=`, numbers, negations, and entity tokens)
    stem_norm = re.sub(r"^will\s+", "", stem_raw.lower())
    stem_norm = re.sub(r"[^a-z0-9$%+<>=\-\s]", " ", stem_norm)
    stem_norm = " ".join(stem_norm.split())
    if len(stem_norm) < 8:
        return None

    return ParsedTemporalContract(
        market=m,
        proposition_stem=stem_norm,
        temporal_mode=mode,
        cutoff_ts_utc=cutoff_ts,
        window_start_ts_utc=m.start_ts,
        tz_tag=tz_tag,
        tz_iana=tz_iana,
        authority_sig=extract_resolution_authority_signature(m),
        exception_sig=extract_exception_clause_signature(m),
    )


def detect_family_e_temporal_deadline_arbitrage(
    markets: Sequence[CanonicalBinaryMarket],
    books: Mapping[str, InstrumentOrderBook],
    *,
    verifier: Optional[UniversalArbVerifier] = None,
    holdings: Optional[Mapping[str, InventoryHolding]] = None,
    now_ts: Optional[float] = None,
    max_candidates: int = 350,
) -> Tuple[List[DetectedOpportunity], Dict[str, int]]:
    """
    Family E — Full-Universe Temporal & Deadline Arbitrage (`Event by T1 => Event by T2`):
      - Groups parsed temporal propositions across ALL categories & BOTH intra-event and cross-event markets.
      - Enforces strict parity on:
          (1) `resolution_authority` (`authority_sig`),
          (2) explicit `timezone` (`tz_tag`, rejecting unspecified or mismatched timezones to `CLASS_D`),
          (3) `exception_sig` & void/cancellation rules (`50-50` vs `NEGRISK_NO`),
          (4) `FIRST_PASSAGE` vs `SURVIVAL` vs `ISOLATED_WINDOW` semantics.
    """
    ver = verifier or UniversalArbVerifier()
    now_f = float(time.time() if now_ts is None else now_ts)
    results: List[DetectedOpportunity] = []
    rejection_counts: Dict[str, int] = {}

    def _bump(r: str) -> None:
        rejection_counts[r] = rejection_counts.get(r, 0) + 1

    by_stem: Dict[str, List[ParsedTemporalContract]] = {}
    for m in markets:
        pt = parse_temporal_contract(m)
        if pt is not None and pt.cutoff_ts_utc > now_f - 3600.0:
            by_stem.setdefault(pt.proposition_stem, []).append(pt)

    for stem, group in by_stem.items():
        if len(group) < 2:
            continue
        group.sort(key=lambda x: x.cutoff_ts_utc)
        n_g = len(group)
        # Evaluate adjacent rungs + best-ask cross pairs so O(R) scaling holds even on 20-rung ladders
        pair_indices: List[Tuple[int, int]] = []
        for i in range(n_g - 1):
            pair_indices.append((i, i + 1))
        if n_g <= 12:
            for i in range(n_g):
                for j in range(i + 2, n_g):
                    pair_indices.append((i, j))
        else:
            # Also pair global cheapest early-NO with global cheapest late-YES
            for i in range(min(4, n_g)):
                for j in range(max(i + 2, n_g - 4), n_g):
                    pair_indices.append((i, j))

        for i, j in dict.fromkeys(pair_indices):
            c1, c2 = group[i], group[j]
            if c1.market.market_id == c2.market.market_id:
                continue
            # Skip identical timestamp duplicates (handled by Family I)
            if abs(c2.cutoff_ts_utc - c1.cutoff_ts_utc) < 60.0 and c1.tz_tag == c2.tz_tag:
                continue

            reasons: List[str] = []
            tz_mismatch = False
            oracle_mismatch = False

            # 1. Timezone verification
            if (
                c1.tz_tag == "UNSPECIFIED"
                or c2.tz_tag == "UNSPECIFIED"
                or c1.tz_tag.startswith("CONFLICTING_TZ_")
                or c2.tz_tag.startswith("CONFLICTING_TZ_")
            ):
                reasons.append(f"TIMEZONE_UNSPECIFIED:{c1.tz_tag}_vs_{c2.tz_tag}")
                tz_mismatch = True
            elif c1.tz_tag != c2.tz_tag:
                reasons.append(f"TIMEZONE_MISMATCH:{c1.tz_tag}_vs_{c2.tz_tag}")
                tz_mismatch = True

            # 2. Resolution authority verification
            if c1.authority_sig == "UNSPECIFIED_AUTHORITY" or c2.authority_sig == "UNSPECIFIED_AUTHORITY":
                # Allow intra-event identical non-empty descriptions (>= 60 chars) sharing exact resolvedBy
                if not (
                    bool(c1.market.event_id.strip()) and c1.market.event_id == c2.market.event_id
                    and c1.market.resolved_by
                    and c1.market.resolved_by == c2.market.resolved_by
                    and len(c1.market.description) >= 60
                ):
                    reasons.append("RESOLUTION_AUTHORITY_UNSPECIFIED")
                    oracle_mismatch = True
            elif c1.authority_sig != c2.authority_sig:
                reasons.append(f"RESOLUTION_AUTHORITY_MISMATCH:{c1.authority_sig}_vs_{c2.authority_sig}")
                oracle_mismatch = True

            # 3. Exceptional early-resolution / void clause verification
            if c1.exception_sig != c2.exception_sig:
                reasons.append(f"EXCEPTIONAL_CLAUSE_MISMATCH:{c1.exception_sig}_vs_{c2.exception_sig}")
            if c1.market.resolved_by and c2.market.resolved_by and c1.market.resolved_by != c2.market.resolved_by:
                reasons.append("UMA_ADAPTER_MISMATCH")

            # 4. Temporal mode (`FIRST_PASSAGE` vs `SURVIVAL` vs `ISOLATED_WINDOW`)
            relation = "A_IMPLIES_B"
            m_early, m_late = c1.market, c2.market
            if c1.temporal_mode != c2.temporal_mode:
                reasons.append(f"TEMPORAL_MODE_MISMATCH:{c1.temporal_mode}_vs_{c2.temporal_mode}")
            elif c1.temporal_mode == "ISOLATED_WINDOW":
                reasons.append("RESET_WINDOW_NON_CONTAINMENT")
            elif c1.temporal_mode == "SURVIVAL":
                # Survival through T2 (`c2`) => Survival through T1 (`c1`), i.e., `B_IMPLIES_A` (`NO_T2 + YES_T1`)!
                relation = "B_IMPLIES_A"

            # Check `endDate` monotonicity sanity guard (`m_early` must never expire strictly after `m_late`!)
            if m_early.end_ts is not None and m_late.end_ts is not None and m_early.end_ts > m_late.end_ts + 3600.0:
                reasons.append("CUTOFF_VS_ENDDATE_ORDER_INVERSION")

            # Check start-window inclusion (`start_2 <= start_1` for first-passage so early history cannot make T1=1, T2=0!)
            if (
                relation == "A_IMPLIES_B"
                and c1.window_start_ts_utc is not None
                and c2.window_start_ts_utc is not None
                and c2.window_start_ts_utc > c1.window_start_ts_utc + 3600.0
            ):
                reasons.append("LATE_RUNG_START_DATE_AFTER_EARLY_RUNG_START")

            ca, cb = m_early.cancel_rule_tag, m_late.cancel_rule_tag
            if relation == "A_IMPLIES_B" and ca == "50_50" and cb == "NEGRISK_NO":
                reasons.append("ASYMMETRIC_VOID_SETTLEMENT_5050_VS_NEGRISK_NO")
            elif relation == "B_IMPLIES_A" and cb == "50_50" and ca == "NEGRISK_NO":
                reasons.append("ASYMMETRIC_VOID_SETTLEMENT_5050_VS_NEGRISK_NO")
            fb_e = _fallback_resolution_mismatch_reason([m_early, m_late])
            if fb_e:
                reasons.append(fb_e)

            for r in reasons:
                _bump(r.split(":")[0])

            if relation == "A_IMPLIES_B":
                legs = [
                    _build_leg_with_optional_inventory(
                        m_early.no_token_id, m_early.market_id, f"NO[{m_early.group_item_title or m_early.question[:30]}]", holdings
                    ),
                    _build_leg_with_optional_inventory(
                        m_late.yes_token_id, m_late.market_id, f"YES[{m_late.group_item_title or m_late.question[:30]}]", holdings
                    ),
                ]
            else:
                legs = [
                    _build_leg_with_optional_inventory(
                        m_late.no_token_id, m_late.market_id, f"NO[{m_late.group_item_title or m_late.question[:30]}]", holdings
                    ),
                    _build_leg_with_optional_inventory(
                        m_early.yes_token_id, m_early.market_id, f"YES[{m_early.group_item_title or m_early.question[:30]}]", holdings
                    ),
                ]

            # Prune uninteresting deep out-of-the-money valid pairs on huge ladders while always keeping
            # (a) rule mismatches (for audit visibility), (b) net arbs (`<= 1.00`), and (c) dormant near-misses (`<= 1.035`)!
            if not reasons and (j - i) > 1:
                l1_cost = _quick_l1_buy_cost_sum(
                    [(legs[0].instrument_id, m_early if relation == "A_IMPLIES_B" else m_late),
                     (legs[1].instrument_id, m_late if relation == "A_IMPLIES_B" else m_early)],
                    books,
                )
                if l1_cost is None or l1_cost > 1.0 + DORMANT_NEAR_MISS_MAX_DEFICIT_PER_UNIT:
                    continue

            states = StateSpaceBuilder.two_market_logical_states(
                m_early.yes_token_id,
                m_early.no_token_id,
                m_late.yes_token_id,
                m_late.no_token_id,
                relation=relation if not reasons else "UNCONSTRAINED",
                cancel_rule_a=ca,
                cancel_rule_b=cb,
                timezone_mismatch=tz_mismatch,
                oracle_mismatch=oracle_mismatch,
            )
            rule_ok = len(reasons) == 0
            sub_t = "TEMPORAL_SURVIVAL_BOX" if c1.temporal_mode == "SURVIVAL" else "TEMPORAL_DEADLINE_IMPLICATION"
            results.append(
                _finalize_detected_opportunity(
                    ver,
                    books,
                    holdings,
                    candidate_id=_make_candidate_id("E", sub_t, [m_early.market_id, m_late.market_id]),
                    family="FAMILY_E_TEMPORAL_DEADLINE",
                    sub_type=sub_t,
                    relationship_type=relation,
                    edge_proof_status="VERIFIED_MATHEMATICAL" if rule_ok else "RULE_MISMATCH_REJECTED",
                    markets=[m_early, m_late],
                    legs=legs,
                    states=states,
                    title_summary=f"[{sub_t}] {stem[:42]} ({c1.cutoff_ts_utc:.0f} -> {c2.cutoff_ts_utc:.0f} {c1.tz_tag})",
                    rule_verified=rule_ok,
                    rule_compatibility_notes=[
                        f"tz={c1.tz_tag}",
                        f"authority={c1.authority_sig}",
                        f"mode={c1.temporal_mode}",
                    ],
                    divergence_or_rejection_reasons=reasons,
                    metadata={
                        "proposition_stem": stem,
                        "early_cutoff_ts": c1.cutoff_ts_utc,
                        "late_cutoff_ts": c2.cutoff_ts_utc,
                        "timezone": c1.tz_tag,
                    },
                )
            )

    return _rank_and_cap_opportunities(results, max_candidates), rejection_counts



# ---------------------------------------------------------------------------
# 6. FAMILY F — Price-Threshold & Strike-Ladder Arbitrage
# ---------------------------------------------------------------------------

_ASSET_ALIASES: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("BTC", re.compile(r"\b(?:bitcoin|btc)\b", re.I)),
    ("ETH", re.compile(r"\b(?:ethereum|eth|ether)\b", re.I)),
    ("SOL", re.compile(r"\b(?:solana|sol)\b", re.I)),
    ("XRP", re.compile(r"\b(?:ripple|xrp)\b", re.I)),
    ("DOGE", re.compile(r"\b(?:dogecoin|doge)\b", re.I)),
    ("BNB", re.compile(r"\b(?:bnb|binance\s+coin)\b", re.I)),
    ("HYPE", re.compile(r"\b(?:hyperliquid|hype)\b", re.I)),
    ("SUI", re.compile(r"\bsui\b", re.I)),
    ("ADA", re.compile(r"\b(?:cardano|ada)\b", re.I)),
    ("AVAX", re.compile(r"\b(?:avalanche|avax)\b", re.I)),
    ("LINK", re.compile(r"\bchainlink\b", re.I)),
    ("GOLD", re.compile(r"\b(?:gold|xau(?:/usd)?)\b", re.I)),
    ("SILVER", re.compile(r"\b(?:silver|xag(?:/usd)?)\b", re.I)),
    ("CRUDE_OIL", re.compile(r"\b(?:wti|crude\s+oil|brent\s+crude)\b", re.I)),
    ("SP500", re.compile(r"\b(?:s&p\s*500|spx)\b", re.I)),
    ("NASDAQ100", re.compile(r"\b(?:nasdaq(?:\s*100)?|ndx)\b", re.I)),
    ("DOW_JONES", re.compile(r"\b(?:dow\s+jones|djia)\b", re.I)),
    ("NVDA", re.compile(r"\b(?:nvidia|nvda)\b", re.I)),
    ("AAPL", re.compile(r"\b(?:apple|aapl)\b", re.I)),
    ("TSLA", re.compile(r"\b(?:tesla|tsla)\b", re.I)),
    ("MSFT", re.compile(r"\b(?:microsoft|msft)\b", re.I)),
    ("GOOGL", re.compile(r"\b(?:alphabet|googl|google\s+stock)\b", re.I)),
    ("PLTR", re.compile(r"\b(?:palantir|pltr)\b", re.I)),
    ("AMZN", re.compile(r"\b(?:amazon|amzn)\b", re.I)),
    ("META", re.compile(r"\b(?:meta\s+platforms|meta\s+stock)\b", re.I)),
    ("MSTR", re.compile(r"\b(?:microstrategy|strategy\s+stock|mstr)\b", re.I)),
    ("COIN", re.compile(r"\b(?:coinbase\s+stock|coin\s+stock)\b", re.I)),
    ("GAS", re.compile(r"\b(?:regular\s+gas(?:oline)?|us\s+gas(?:oline)?\s+price|aaa\s+gas(?:oline)?)\b", re.I)),
    ("NG", re.compile(r"\b(?:natural\s+gas|henry\s+hub)\b", re.I)),
    ("FED_RATE", re.compile(r"\b(?:federal\s+funds\s+rate|fed\s+interest\s+rate|upper\s+bound\s+of\s+the\s+federal\s+funds)\b", re.I)),
    ("US_CPI_YOY", re.compile(r"\b(?:annual\s+inflation|cpi\s+inflation|year-over-year\s+cpi|yoy\s+cpi)\b", re.I)),
    ("US_10Y_YIELD", re.compile(r"\b10-year\s+treasury\s+yield\b", re.I)),
)

_FDV_MCAP_ENTITY_RE = re.compile(
    r"\b([a-z0-9][a-z0-9.\-]{1,24})(?:['’]s?)?\s+(?P<mkind>fdv|fully\s+diluted\s+valuation|market\s+cap(?:italization)?)\b",
    re.IGNORECASE,
)
_FDV_MCAP_OF_ENTITY_RE = re.compile(
    r"\b(?P<mkind>fdv|fully\s+diluted\s+valuation|market\s+cap(?:italization)?)\s+(?:of|for)\s+(?:the\s+)?([a-z0-9][a-z0-9.\-]{1,24})(?:['’]s?)?\b",
    re.IGNORECASE,
)
_FDV_ENTITY_GENERIC_WORDS: FrozenSet[str] = frozenset(
    {
        "a", "an", "asset", "assets", "biggest", "by", "coin", "coins", "combined",
        "companies", "company", "crypto", "day", "fdv", "final", "for", "global",
        "have", "highest", "its", "largest", "launch", "lowest", "market", "new",
        "next", "of", "project", "protocol", "same", "stock", "stocks", "that",
        "the", "their", "this", "token", "tokens", "total", "what", "will", "with",
        "binance", "coinbase", "kraken", "chainlink", "pyth", "coingecko", "coinmarketcap",
        "deribit", "hyperliquid", "yahoo", "nasdaq", "nyse", "cme", "comex", "nymex",
        "bloomberg", "reuters", "official", "closing", "daily", "spot", "implied",
        "live", "onchain", "on-chain", "reported", "verified", "adjusted", "unadjusted",
        "pro", "forma",
    }
)

_WEATHER_GUARD_RE = re.compile(
    r"(?:°\s*[fc]\b|\bdegrees\s+(?:fahrenheit|celsius)\b|\bhighest\s+temperature\b|\blowest\s+temperature\b|"
    r"\bwunderground\b|\bprecipitation\b|\bsnowfall\b|\brainfall\b)",
    re.IGNORECASE,
)

# Non-backtracking word-bounded numeric + multiplier parser (`$100k`, `$2.5B`, `4.25%`)
_RANGE_STRIKE_RE = re.compile(
    r"(?:\bbetween\s+|\bfrom\s+|^)"
    r"\$?(?P<lo>\d+(?:,\d{3})*(?:\.\d+)?)(?:\s*(?P<lo_m>trillion|billion|million|thousand|[kmbt]))?\b\s*%?"
    r"\s*(?:and|to|[-–—])\s*"
    r"\$?(?P<hi>\d+(?:,\d{3})*(?:\.\d+)?)(?:\s*(?P<hi_m>trillion|billion|million|thousand|[kmbt]))?\b\s*(?P<pct>%?)",
    re.IGNORECASE,
)

_SINGLE_DOLLAR_OR_PCT_STRIKE_RE = re.compile(
    r"(?P<dir_pre>"
    r"(?:>=|<=|≥|≤|>|<)\s*|"
    r"\b(?:at\s+least|at\s+most|"
    r"greater\s+than\s+or\s+equal\s+to|equal\s+to\s+or\s+(?:above|higher|greater|more)|at\s+or\s+above|"
    r"less\s+than\s+or\s+equal\s+to|equal\s+to\s+or\s+(?:below|lower|less)|at\s+or\s+below|"
    r"strictly\s+(?:above|over|below|under|greater\s+than|higher\s+than|less\s+than|lower\s+than)|"
    r"above|over|more\s+than|greater\s+than|higher\s+than|exceed(?:s)?|"
    r"reach(?:es)?|hit(?:s)?|touch(?:es)?|dip(?:s)?\s+to|drop(?:s)?\s+to|fall(?:s)?\s+(?:to|below)|"
    r"below|under|less\s+than|lower\s+than)\s+"
    r")?"
    r"(?P<has_dollar>\$?)(?P<val>-?\d+(?:,\d{3})*(?:\.\d+)?)"
    r"(?:\s*(?P<mult>trillion|billion|million|thousand|[kmbt])(?![a-z0-9]))?"
    r"(?P<plus>\+?)\s*(?P<pct>%?)"
    r"(?:\s*(?P<dir_post>or\s+(?:above|higher|more|greater|less|lower|below)))?",
    re.IGNORECASE,
)

_MULT_FACTORS: Dict[str, float] = {
    "k": 1e3,
    "thousand": 1e3,
    "m": 1e6,
    "million": 1e6,
    "b": 1e9,
    "billion": 1e9,
    "t": 1e12,
    "trillion": 1e12,
}

_TOUCH_UP_RE = re.compile(
    r"\b(?:reach(?:es)?|hit(?:s)?|touch(?:es)?|at\s+any\s+point|any\s+1-minute\s+candle|any\s+1m\s+candle|"
    r"high\s+of\s+any|any\s+time\s+(?:before|prior|during|in))\b",
    re.IGNORECASE,
)
_TOUCH_DOWN_RE = re.compile(
    r"\b(?:dip(?:s)?\s+(?:to|below)|drop(?:s)?\s+(?:to|below)|fall(?:s)?\s+(?:to|below)|low\s+of\s+any)\b",
    re.IGNORECASE,
)
_CLOSE_AT_EXPIRY_RE = re.compile(
    r"\b(?:close(?:\s+price)?\s+(?:at|on|of|above|below|over|under|at\s+least|at\s+most)|"
    r"clos(?:es|ing)\s+(?:price|value|level|snapshot|above|below|over|under|at)|"
    r"1\s*(?:m|min|minute)\s+candle\s+close|settlement\s+price|"
    r"closing\s+price|official\s+close|end\s+of\s+(?:day|week|month|year)|"
    r"at\s+expir(?:y|ation)|at\s+maturity|final\s+(?:price|value|fdv|market\s+cap)|"
    r"price\s+of\s+[a-z0-9]+\s+be\s+(?:above|below|between|over|under|at\s+least|at\s+most)"
    r"|at\s+\d{1,2}:\d{2}\s*(?:am|pm)?\s*(?:et|est|edt|utc|gmt))\b",
    re.IGNORECASE,
)
_TWAP_OBS_RE = re.compile(r"\b(?:twap|time-weighted\s+average)\b", re.IGNORECASE)


def _scale_strike_value(raw_num: str, mult_str: Optional[str], default_mult: float = 1.0) -> Optional[float]:
    try:
        v = float(raw_num.replace(",", ""))
    except ValueError:
        return None
    if mult_str:
        f = _MULT_FACTORS.get(mult_str.strip().lower())
        if f is None:
            return None
        return v * f
    return v * default_mult


def _collect_oracle_feeds_in_text(blob_l: str, *, allow_bare_title_ambiguity: bool = False) -> Set[str]:
    feeds: Set[str] = set()
    if re.search(r"\bbinance(?:\.com)?\b", blob_l):
        if "usdt" in blob_l:
            feeds.add("BINANCE_SPOT_USDT")
        elif "usdc" in blob_l:
            feeds.add("BINANCE_SPOT_USDC")
        else:
            feeds.add("BINANCE_SPOT")
    if (re.search(r"\bcoinbase(?!\s+stock)\b|coinbase\.com", blob_l) if allow_bare_title_ambiguity else ("coinbase" in blob_l)):
        feeds.add("COINBASE_SPOT")
    if re.search(r"\bkraken(?:\.com)?\b", blob_l):
        feeds.add("KRAKEN_SPOT")
    if ("data.chain.link" in blob_l) or (
        re.search(r"\bchainlink\s+(?:rtds|twap|data|stream|oracle|feed|price)\b", blob_l)
        if allow_bare_title_ambiguity
        else ("chainlink" in blob_l)
    ):
        feeds.add("CHAINLINK_TWAP_60S" if _TWAP_OBS_RE.search(blob_l) else "CHAINLINK_STREAM")
    if "pyth.network" in blob_l or re.search(r"\bpyth\b", blob_l):
        feeds.add("PYTH_ORACLE")
    if "coingecko" in blob_l:
        feeds.add("COINGECKO")
    if "coinmarketcap" in blob_l:
        feeds.add("COINMARKETCAP")
    if any(k in blob_l for k in ("cmegroup", "cme ", "comex", "nymex", "futures contract", "front-month futures")):
        feeds.add("CME_FUTURES")
    if any(k in blob_l for k in ("lbma", "xau/usd", "xag/usd", "spot gold", "spot silver", "oanda", "tradingview")):
        feeds.add("SPOT_METAL_FX")
    if "yahoo finance" in blob_l or "finance.yahoo.com" in blob_l:
        feeds.add("YAHOO_FINANCE")
    if "nasdaq.com" in blob_l or "nasdaq official" in blob_l:
        feeds.add("NASDAQ_OFFICIAL")
    if "nyse" in blob_l:
        feeds.add("NYSE_OFFICIAL")
    if "federalreserve.gov" in blob_l or re.search(r"\bfomc\b", blob_l):
        feeds.add("FEDERAL_RESERVE")
    if "home.treasury.gov" in blob_l or "daily treasury par yield" in blob_l:
        feeds.add("US_TREASURY_PAR_YIELD")
    if "bls.gov" in blob_l or "bureau of labor statistics" in blob_l:
        feeds.add("BLS_OFFICIAL")
    return feeds


def extract_price_oracle_feed(m: CanonicalBinaryMarket) -> str:
    """Extracts exact contractual reference exchange/oracle feed (`BINANCE_USDT`, `COINBASE_USD`, `CME_FUTURES`, etc.)."""
    src_feeds = _collect_oracle_feeds_in_text(f"{m.resolution_source} {m.description}".lower(), allow_bare_title_ambiguity=False)
    title_feeds = _collect_oracle_feeds_in_text(f"{m.question} {m.group_item_title} {m.event_title}".lower(), allow_bare_title_ambiguity=True)
    all_feeds = src_feeds | title_feeds
    if "BINANCE_SPOT" in all_feeds and ("BINANCE_SPOT_USDT" in all_feeds or "BINANCE_SPOT_USDC" in all_feeds):
        all_feeds.discard("BINANCE_SPOT")
    if len(all_feeds) > 1:
        return "CONFLICTING_ORACLE"
    if len(all_feeds) == 1:
        return next(iter(all_feeds))
    return "UNSPECIFIED_ORACLE"


@dataclass(frozen=True)
class ParsedStrikeContract:
    market: CanonicalBinaryMarket
    asset_key: str
    metric_kind: str  # "PRICE" | "FDV" | "MARKET_CAP" | "MACRO_RATE"
    comparator: str   # "GTE" | "GT" | "LTE" | "LT" | "RANGE"
    strike_low: float
    strike_high: Optional[float]
    lower_inclusive: bool
    upper_inclusive: bool
    obs_mode: str     # "CLOSE_AT_EXPIRY" | "TOUCH_ANYTIME" | "TOUCH_DOWN_ANYTIME" | "TWAP_WINDOW" | "UNSPECIFIED_OBS"
    oracle_feed: str
    cutoff_ts_utc: float
    tz_tag: str


_NON_NUMERIC_STRIKE_CLOCK_RE = re.compile(
    r"\b(?:(?:at\s+(?:the\s+)?)?(?:market|trading|nyse|nasdaq|cme|london|ny|tokyo|exchange)\s+(?:close|open)|"
    r"(?:closing|opening)\s+bell|at\s+(?:the\s+)?close(?!\s+(?:price|value|level|above|below|over|under|at|on))|"
    r"after[\s-]hours|pre[\s-]market|london\s+fix|pm\s+fix|am\s+fix|fixing\s+time|end\s+of\s+trading)\b",
    re.I,
)

_STRIKE_DESC_WHITELIST_WORDS: FrozenSet[str] = frozenset(
    {
        # Oracle / venue / feed / asset proper nouns
        "binance", "usdt", "usdc", "usd", "btcusdt", "ethusdt", "solusdt", "dogeusdt", "xrpusdt", "bnbusdt", "adausdt", "avaxusdt", "suiusdt", "linkusdt", "hypeusdt", "btcusdc", "ethusdc", "solusdc", "dogeusdc", "coinbase", "kraken",
        "chainlink", "rtds", "twap", "pyth", "coingecko", "coinmarketcap", "cme", "cmegroup",
        "comex", "nymex", "lbma", "oanda", "tradingview", "yahoo", "finance", "nasdaq", "nyse",
        "federal", "reserve", "fomc", "treasury", "par", "yield", "bls", "bureau", "labor",
        "statistics", "aaa", "national", "regular", "gas", "gasoline", "us", "sp500", "spx",
        "ndx", "djia", "dow", "jones", "bitcoin", "btc", "ethereum", "eth", "ether", "solana",
        "sol", "ripple", "xrp", "dogecoin", "doge", "bnb", "hyperliquid", "hype", "sui",
        "cardano", "ada", "avalanche", "avax", "gold", "xau", "silver", "xag", "wti", "crude",
        "oil", "brent", "nvda", "nvidia", "aapl", "apple", "tsla", "tesla", "msft", "microsoft",
        "googl", "alphabet", "google", "pltr", "palantir", "amzn", "amazon", "meta", "platforms",
        "mstr", "microstrategy", "strategy", "coin", "natural", "henry", "hub", "cpi",
        "inflation", "annual", "year-over-year", "yoy", "10-year", "stock", "group", "daily",
        # Resolution / structure / observation words
        "this", "market", "markets", "will", "shall", "does", "do", "resolve", "resolves",
        "resolved", "resolution", "settle", "settles", "settled", "settlement", "count",
        "counts", "counted", "pay", "pays", "paid", "out", "payout", "payoff", "yields",
        "yielded", "return", "returns", "returned", "redeem", "redeems", "redeemed", "worth",
        "yes", "no", "true", "based", "on", "according", "to", "per", "via",
        "confirmed", "by", "official", "announcement", "statement", "report", "reports",
        "releases", "released", "publishes", "published", "scheduled", "opens", "open",
        "close", "closes", "closed", "closing", "candle", "1m", "1-minute", "5m", "5-minute", "15m", "15-minute", "30m", "1h", "1-hour", "hourly", "4h",
        "minute", "bar", "high", "low", "intraday", "spot", "price", "prices", "value",
        "rate", "level", "snapshot", "fdv", "fully", "diluted", "valuation", "cap",
        "capitalization", "front-month", "futures", "contract", "contracts", "shares",
        "tokens", "stream", "data", "feed", "oracle", "time-weighted", "average", "gallon",
        # Predicates / boundaries / cutoffs / TZ / dates
        "if", "it", "than", "is", "are", "be", "was", "were", "remains", "satisfies", "the", "a", "an",
        "of", "in", "at", "for", "from", "as", "and", "or", "to", "with", "its", "their",
        "any", "point", "time", "anytime", "during", "date", "creation", "before", "prior",
        "after", "until", "through", "thru", "beyond", "between", "l", "u", "least", "most",
        "strictly", "above", "over", "greater", "higher", "more", "exceed", "exceeds",
        "exceeding", "below", "under", "less", "lower", "equal", "equals", "reach", "reaches",
        "hit", "hits", "touch", "touches", "dip", "dips", "drop", "drops", "fall", "falls",
        "rise", "rises", "rises", "target", "listed", "strike", "exact", "exactly", "unless",
        "inclusive", "exclusive", "excluded", "excluding", "not", "including", "included",
        "non-inclusive", "upper", "lower", "bound", "bounds", "endpoint", "endpoints", "both",
        "bracket", "brackets", "two", "range", "separate", "see", "note",
        "however", "recorded", "expiration", "expiry", "maturity", "final", "end", "day",
        "week", "month", "year", "noon", "midnight", "eod", "only", "am", "pm",
        "et", "est", "edt", "utc", "gmt", "pt", "pst", "pdt", "ct", "cst", "cdt", "mt", "mst",
        "mdt", "bst", "cet", "cest", "jst", "kst", "hkt", "sgt",
        "jan", "january", "feb", "february", "mar", "march", "apr", "april", "may", "jun",
        "june", "jul", "july", "aug", "august", "sep", "sept", "september", "oct", "october",
        "nov", "november", "dec", "december",
    }
)


def _dls_strip_expected_comp_pats(
    cl_w: str,
    allow_pats: Sequence[str],
    *,
    expected_comp: str = "",
    lower_inclusive: bool = True,
    upper_inclusive: bool = True,
) -> str:
    def _pref(ctag: str) -> str:
        if ctag == "GTE":
            return r"(?:>=|≥)\s*"
        if ctag == "GT":
            return r"(?<![-<>!=])>(?![<=])\s*"
        if ctag == "LTE":
            return r"(?:<=|≤)\s*"
        if ctag == "LT":
            return r"(?<![<>!=])<(?![>=])\s*"
        return ""

    for idx, pat in enumerate(allow_pats):
        if expected_comp in {"GTE", "GT", "LTE", "LT"}:
            cp = _pref(expected_comp)
            if expected_comp == "GTE":
                cl_w = re.sub(rf"(?:{cp})?{pat}\+", " ", cl_w, flags=re.I)
            if cp:
                cl_w = re.sub(rf"{cp}{pat}", " ", cl_w, flags=re.I)
        elif expected_comp == "RANGE" and len(allow_pats) == 2:
            cp = _pref(("GTE" if lower_inclusive else "GT") if idx == 0 else ("LTE" if upper_inclusive else "LT"))
            if cp:
                cl_w = re.sub(rf"{cp}{pat}", " ", cl_w, flags=re.I)
            if idx == 0:
                suf = r"\s*(?:<=|≤)\s*(?=[a-z_])" if lower_inclusive else r"\s*(?<![<>!=])<(?![>=])\s*(?=[a-z_])"
                cl_w = re.sub(rf"{pat}{suf}", " ", cl_w, flags=re.I)
        cl_w = re.sub(pat, " ", cl_w, flags=re.I)
    return cl_w


def _strike_field_passes_true_positive_whitelist(
    txt_in: str,
    *,
    allow_strike_pats: Sequence[str] = (),
    is_macro_rate: bool = False,
    is_desc: bool = True,
    asset_key: str = "",
    metric_kind: str = "",
    event_id: str = "",
    expected_comp: str = "",
    lower_inclusive: bool = True,
    upper_inclusive: bool = True,
) -> bool:
    """
    Unified 4-Field True Positive Whitelist for Strike contracts (`question`, `group_item_title`, `event_title`, `description`):
      - Strips ONLY exact canonical cancel boilerplate (when `is_desc=True`), synthetic `Event <event_id>` harness tag, and URLs.
      - Every remaining clause MUST contain ONLY whitelisted strike/oracle/boundary/cutoff tokens,
        this market's own strike/asset tokens, recognized date/clock/oracle numbers,
        and ZERO stray `%` (outside MACRO_RATE strike), `¢`, `$`, `/`, Unicode fractions (`[\u00bc-\u00be\u2150-\u215e]`),
        or stray math/comparison operators (`!=`, `<>`, `==`, `≠`, `≈`, `~`, `±`, `∓`, `¬`, `=`, `<`, `>`, `≤`, `≥`, etc.).
    """
    s = _canon_desc_text_for_guards(txt_in or "")
    if not s:
        return True
    s_no_url = re.sub(r"https?://\S+", " ", s)
    s_no_url = re.sub(
        r"\b(?:binance|coinbase|kraken)\.com\b|\bdata\.chain\.link\b|\bpyth\.network\b"
        r"|\bfinance\.yahoo\.com\b|\bnasdaq\.com\b|\bfederalreserve\.gov\b"
        r"|\bhome\.treasury\.gov\b|\bbls\.gov\b",
        " ",
        s_no_url,
        flags=re.I,
    )
    for cl in _iter_desc_clauses_with_parens(s_no_url):
        if is_desc and _DESC_CANON_CANCEL_BOILERPLATE_RE.match(cl):
            continue
        if is_desc and re.match(
            r"^\s*(?:note\s*:\s*)?(?:this\s+market\s+)?(?:will\s+)?(?:resolv(?:e|es|ed)|settl(?:e|es|ed))\s+(?:as\s+|to\s+)?no\s+otherwise\s*$",
            cl,
            re.I,
        ):
            continue
        if is_desc and _is_unconditioned_outcome_fragment_dls(cl, allow_obs_spec=False):
            return False
        if is_desc and allow_strike_pats and any(re.search(sp, cl, re.I) for sp in allow_strike_pats):
            if (
                not _DLS_OUTCOME_OR_VERB_RE.search(cl)
                and not _DLS_NON_OUTCOME_FRAG_COMP_RE.search(cl)
            ):
                return False
        if (not is_desc) and event_id and cl.strip() == f"Event {event_id}":
            continue
        cl_w = cl
        cl_w = re.sub(r"\bs&p\s*500\b", "spx", cl_w, flags=re.I)
        cl_w = re.sub(
            r"\b(?:btc|eth|sol|xrp|doge|bnb|avax|ada|sui|link|hype|xau|xag)\s*/\s*(?:usdt|usdc|usd)\b"
            r"|\blbma\s*/\s*xau/usd\b|\blbma\s*/\s*xau\b",
            " ",
            cl_w,
            flags=re.I,
        )
        if asset_key:
            cl_w = re.sub(rf"\b{re.escape(asset_key)}(?:['’]s?)?\b", " ", cl_w, flags=re.I)
            if asset_key == "FED_RATE":
                cl_w = re.sub(
                    r"\b(?:(?:upper|lower)\s+bound\s+of\s+(?:the\s+)?federal\s+funds(?:\s+rate)?|federal\s+funds\s+rate|fed\s+interest\s+rate)\b",
                    " ",
                    cl_w,
                    flags=re.I,
                )
        if (not is_desc) and metric_kind == "FDV":
            cl_w = re.sub(r"\b(?:one|1)\s+day\s+after\s+launch\b", " ", cl_w, flags=re.I)
        cl_w = _dls_strip_expected_comp_pats(
            cl_w,
            allow_strike_pats,
            expected_comp=expected_comp,
            lower_inclusive=lower_inclusive,
            upper_inclusive=upper_inclusive,
        )
        if is_desc:
            cl_w = re.sub(
                r"\b(?:resolv(?:e|es|ed)|settl(?:e|es|ed)|count(?:s|ed)?|pa(?:y|ys|id)(?:\s+out)?|"
                r"yield(?:s|ed)?|return(?:s|ed)?|redeem(?:s|ed)?|worth|is|are|be|will\s+be|remains?)\s+"
                r"(?:(?:as|to|at|for)\s+)?\$?0(?:\.0+)?(?![\d.])",
                " ",
                cl_w,
                flags=re.I,
            )
            cl_w = re.sub(
                r"\b(?:pa(?:y|ys|id)(?:\s+out)?|yield(?:s|ed)?|return(?:s|ed)?|redeem(?:s|ed)?|"
                r"settl(?:e|es|ed)(?:\s+(?:at|for|as|to))?|resolv(?:e|es|ed)(?:\s+(?:at|for|as|to))?)\s+"
                r"(?:zero|50-50)\b",
                " ",
                cl_w,
                flags=re.I,
            )
            cl_w = re.sub(r"(?:[:=]|->|=>)\s*\$?0(?:\.0+)?(?![\d.])", " ", cl_w, flags=re.I)
            cl_w = re.sub(r"(?:->|=>)\s*(?:yes|no|true|false|zero|\$?[01](?:\.0+)?)(?=\W|$)", " ", cl_w, flags=re.I)
        if re.search(r"[%¢$/+\u00bc-\u00be\u2150-\u215e\u2200-\u22ff\u2a00-\u2aff\u2030-\u2031\u00b2\u00b3\u00b9\u2070-\u209f~±∓¬×÷^*=<>≤≥]|!=|<>|==", cl_w):
            return False
        cl_w = re.sub(rf"(?<![.\d])\b\d{{1,2}}:\d{{2}}(?::\d{{2}})?\s*(?:a\.?m\.?|p\.?m\.?)?(?=\b|{_TZ_ABBR_PAT}\b)", " ", cl_w, flags=re.I)
        cl_w = re.sub(rf"(?<![.\d])\b\d{{1,2}}\.\d{{2}}\s*(?:a\.?m\.?|p\.?m\.?)(?=\b|{_TZ_ABBR_PAT}\b)", " ", cl_w, flags=re.I)
        if not is_desc:
            cl_w = re.sub(
                rf"(?<![.\d])\b(?:[01]?\d|2[0-3])\.[0-5]\d(?=\s*{_TZ_ABBR_PAT}\b)",
                " ",
                cl_w,
                flags=re.I,
            )
        cl_w = re.sub(rf"(?<![.\d])\b\d{{1,2}}\s*(?:a\.?m\.?|p\.?m\.?)(?=\b|{_TZ_ABBR_PAT}\b)", " ", cl_w, flags=re.I)
        cl_w = re.sub(r"\b20\d{2}-\d{2}-\d{2}\b", " ", cl_w)
        cl_w = re.sub(rf"\b{_WX_MO_PAT}\.?\s+\d{{1,2}}(?:st|nd|rd|th)?(?:,?\s*20\d{{2}})?\b", " ", cl_w, flags=re.I)
        cl_w = re.sub(rf"\b\d{{1,2}}(?:st|nd|rd|th)?\s+(?:of\s+)?{_WX_MO_PAT}\.?(?:,?\s*20\d{{2}})?\b", " ", cl_w, flags=re.I)
        cl_w = re.sub(r"\b(?:20\d{2}|1-minute|5-minute|15-minute|1-hour|10-year|1m|5m|15m|30m|1h|4h)\b", " ", cl_w, flags=re.I)
        if asset_key == "SP500":
            cl_w = re.sub(r"\b500\b", " ", cl_w)
        if re.search(r"\d", cl_w):
            return False
        for tok in re.findall(r"[a-zA-Z]+(?:['’\-][a-zA-Z]+)*", cl_w):
            tl = tok.lower().replace("’", "'")
            if tl in _STRIKE_DESC_WHITELIST_WORDS:
                continue
            if tl.endswith("'s") and tl[:-2] in _STRIKE_DESC_WHITELIST_WORDS:
                continue
            return False
    return True


def _strike_desc_passes_true_positive_whitelist(
    desc_txt: str,
    *,
    allow_strike_pats: Sequence[str] = (),
    is_macro_rate: bool = False,
) -> bool:
    return _strike_field_passes_true_positive_whitelist(
        desc_txt,
        allow_strike_pats=allow_strike_pats,
        is_macro_rate=is_macro_rate,
        is_desc=True,
    )


_CH6_RESIDUAL_STEM_RE = re.compile(
    r"\b(?:inclus\w*|exclus\w*|includ\w*|exclud\w*|endpoints?|bounds?)\b",
    re.I,
)


_DLS_PM_STRIKE_ASSET_TOK = (
    r"(?:apple|microsoft(?:\s+corporation)?|amazon(?:\.com,\s*inc\.?)?|alphabet(?:\s+inc\.?)?|"
    r"meta(?:\s+platforms(?:,\s*inc\.?)?)?|tesla(?:,\s*inc\.?)?|nvidia|netflix(?:,\s*inc\.?)?|"
    r"palantir(?:\s+technologies\s+inc\.?)?|coinbase(?:\s+global,\s*inc\.?)?|"
    r"robinhood(?:\s+markets,\s*inc\.?)?|s&p\s*500|bitcoin|ethereum|solana|xrp|dogecoin|bnb)"
    r"(?:\s*\(\s*(?:aapl|msft|amzn|googl|meta|tsla|nvda|nflx|pltr|coin|hood|spy|btc|eth|sol|xrp|doge|bnb)\s*\))?"
)


def _normalize_polymarket_strike_desc(desc_raw: str) -> str:
    """
    Strictly normalizes Polymarket's verbatim official Binance 1m Noon Close and Pyth US
    Equity/ETF daily Close resolution boilerplates into canonical strike clauses while
    preserving 100% fail-closed rejection on ANY extra, modified, or adversarial text.
    """
    if not desc_raw:
        return desc_raw
    s = _canon_desc_text_for_guards(desc_raw)
    s_l = s.lower()
    # 1. Official Polymarket Binance 1m 12:00 ET Noon Close (`btc-multi-strikes-weekly`, etc.)
    if "binance" in s_l and "1 minute candle" in s_l and "closing at 12:00 in the et timezone (noon)" in s_l:
        m_bn = re.search(
            r'this\s+market\s+will\s+resolve\s+to\s+"yes"\s+if\s+the\s+binance\s+1\s+minute\s+candle\s+for\s+'
            r'(?P<pair>[a-z]{2,6}/usdt)\s+closing\s+at\s+12:00\s+in\s+the\s+et\s+timezone\s+\(noon\)\s+'
            r'on\s+the\s+date\s+specified\s+in\s+the\s+title\s+has\s+a\s+final\s+"close"\s+price\s+higher\s+than\s+the\s+price\s+specified\s+in\s+the\s+title\.\s*'
            r'otherwise,\s+this\s+market\s+will\s+resolve\s+to\s+"no"\.',
            s_l,
            re.I,
        )
        if m_bn:
            pair_u = m_bn.group("pair").upper().replace("/", "")
            out = s_l[: m_bn.start()] + f"this market resolves yes if binance 1m candle for {pair_u} at 12:00 pm et closing price is above target price." + s_l[m_bn.end() :]
            for pat_b in (
                rf'the\s+resolution\s+source\s+for\s+this\s+market\s+is\s+binance,\s+specifically\s+the\s+{re.escape(m_bn.group("pair"))}\s+"close"\s+prices\s+currently\s+available\s+at\s+https?://www\.binance\.com/\S+\s+with\s+"1m"\s+and\s+"candles"\s+selected\s+on\s+the\s+top\s+bar\.',
                rf"please\s+note\s+that\s+this\s+market\s+is\s+about\s+the\s+price\s+according\s+to\s+binance\s+{re.escape(m_bn.group('pair'))},\s+not\s+according\s+to\s+other\s+exchanges\s+or\s+trading\s+pairs\.",
                r"price\s+precision\s+is\s+determined\s+by\s+the\s+number\s+of\s+decimal\s+places\s+in\s+the\s+source\.",
            ):
                out = re.sub(pat_b, " ", out, flags=re.I)
            return re.sub(r"\s+", " ", out).strip()
    # 2. Official Polymarket Pyth US Equity/ETF daily Close (`nvda-multi-strikes-weekly`, `spy-daily-close-uo`, etc.)
    if "pyth" in s_l and "equity.us." in s_l and "close price" in s_l:
        m_py = re.search(
            rf'this\s+market\s+will\s+resolve\s+to\s+"yes"\s+if\s+the\s+close\s+price\s+for\s+(?P<asset>{_DLS_PM_STRIKE_ASSET_TOK})\s+on\s+'
            r'(?P<dt>(?:january|february|march|april|may|june|july|august|september|october|november|december)\s+\d{1,2},?\s+20\d{2})\s+'
            r'is\s+higher\s+than\s+the\s+listed\s+price\.\s*otherwise,\s+this\s+market\s+will\s+resolve\s+to\s+"no\.?"\.?',
            s_l,
            re.I,
        )
        if m_py:
            _a_clean = re.sub(r"\bs&p\s*500\s*\(\s*spy\s*\)", "spy", m_py.group("asset"), flags=re.I)
            _a_clean = re.sub(r"\b(?:corporation|technologies|platforms|global|markets)\b|\.?com\b|,\s*inc\.?|\binc\.?", "", _a_clean, flags=re.I)
            _a_clean = re.sub(r"\s+", " ", _a_clean).strip()
            out = re.sub(
                rf'this\s+market\s+will\s+resolve\s+to\s+"yes"\s+if\s+the\s+close\s+price\s+for\s+{_DLS_PM_STRIKE_ASSET_TOK}\s+on\s+'
                r'(?:january|february|march|april|may|june|july|august|september|october|november|december)\s+\d{1,2},?\s+20\d{2}\s+'
                r'is\s+higher\s+than\s+the\s+listed\s+price\.\s*otherwise,\s+this\s+market\s+will\s+resolve\s+to\s+"no\.?"\.?',
                f"this market resolves yes if pyth closing price for {_a_clean} on {m_py.group('dt')} at 4:00 pm et is above the target price.",
                s_l,
                flags=re.I,
            )
            for pat_c in (
                r'if\s+the\s+two\s+specified\s+prices\s+are\s+exactly\s+equal,\s+this\s+market\s+will\s+resolve\s+to\s+"no"\.',
                r"closing\s+prices\s+will\s+be\s+used\s+exactly\s+as\s+published\s+by\s+pyth,\s+without\s+rounding\.",
                rf"if\s+{_DLS_PM_STRIKE_ASSET_TOK}\s+does\s+not\s+trade\s+at\s+all\s+during\s+the\s+regular\s+session,\s+the\s+market\s+will\s+resolve\s+50-50\.",
                r'for\s+a\s+standard\s+full\s+trading\s+session,\s+the\s+closing\s+price\s+refers\s+to\s+the\s+pyth\s+"close"\s+value\s+of\s+the\s+1-minute\s+candle\s+corresponding\s+to\s+the\s+final\s+minute\s+of\s+regular\s+trading\s+hours\s+on\s+the\s+primary\s+exchange\.',
                r"if\s+the\s+specified\s+day\s+has\s+no\s+valid\s+pyth\s+close\s+value\s+for\s+the\s+1-minute\s+candle\s+corresponding\s+to\s+the\s+end\s+of\s+regular\s+trading\s+hours\s+on\s+the\s+primary\s+exchange,\s+the\s+market\s+will\s+use\s+the\s+last\s+valid\s+pyth\s+price\s+achieved\s+during\s+the\s+regular\s+trading\s+hours\s+of\s+the\s+primary\s+exchange\s+as\s+the\s+effective\s+closing\s+price\.\s+if\s+no\s+valid\s+pyth\s+price\s+exists\s+for\s+that\s+trading\s+day\s+due\s+to\s+a\s+system\s+outage,\s+data\s+failure,\s+or\s+other\s+technical\s+disruption,\s+the\s+official\s+closing\s+price\s+published\s+by\s+the\s+primary\s+exchange\s+on\s+which\s+the\s+listed\s+security\s+trades\s+will\s+be\s+used\s+to\s+determine\s+the\s+closing\s+price\s+for\s+that\s+day\.",
                r"if\s+the\s+listed\s+date\s+is\s+not\s+a\s+trading\s+day\s+under\s+the\s+applicable\s+trading-hours\s+schedule\s+as\s+listed\s+on\s+pyth,\s+this\s+market\s+will\s+resolve\s+50-50\.",
                r"in\s+the\s+event\s+of\s+a\s+stock\s+split,\s+reverse\s+stock\s+split,\s+or\s+similar\s+corporate\s+action\s+affecting\s+the\s+listed\s+security\s+during\s+the\s+listed\s+time\s+frame,\s+this\s+market\s+will\s+resolve\s+based\s+on\s+split-adjusted\s+prices\s+as\s+displayed\s+on\s+pyth\.\s+the\s+target\s+price\s+will\s+be\s+adjusted\s+proportionally\s+to\s+reflect\s+any\s+stock\s+splits\.\s+resolution\s+will\s+be\s+based\s+on\s+the\s+historical\s+price\s+data\s+as\s+shown\s+on\s+pyth\s+after\s+any\s+adjustments\s+have\s+been\s+applied\.",
                r'the\s+resolution\s+source\s+for\s+this\s+market\s+will\s+be\s+pyth,\s+specifically\s+the\s+"close"\s+values\s+for\s+the\s+relevant\s+1-minute\s+candle\s+available\s+at\s+https?://pythdata\.app/explore/equity\.us\.\S+\.?',
                rf"{_DLS_PM_STRIKE_ASSET_TOK}\s+closes\s+above\s+_{{2,}}\s+on\s+(?:january|february|march|april|may|june|july|august|september|october|november|december)\s+\d{{1,2}}\??",
            ):
                out = re.sub(pat_c, " ", out, flags=re.I)
            return re.sub(r"\s+", " ", out).strip()
    return desc_raw


def parse_strike_contract(m: CanonicalBinaryMarket) -> Optional[ParsedStrikeContract]:
    """
    Parses a binary price-threshold, market-cap/FDV, macro-rate, or `[L, U)` range contract.
    Never conflates weather temperatures (`°F`/`°C`), sports spreads/totals, or `FDV` vs `Spot Price`.
    Enforces Parent Rules 1-4 (True Positive Whitelist on `description`, symmetric 4-field validation,
    non-ASCII/currency boundary safety, non-binary payout rejection).
    """
    if not m.is_standard_yes_no or m.closed_or_archived or not m.yes_token_id or not m.no_token_id:
        return None
    if m.sports_market_type or m.is_placeholder_outcome or m.is_other_outcome:
        return None
    if m.is_d001_disputed_quarantined():
        return None

    q_s, gl_s, ev_s, desc_s = (x.translate(_DLS_INEQ_TRANS) for x in (m.question, m.group_item_title, m.event_title, _normalize_polymarket_strike_desc(m.description)))
    full_q = f"{ev_s} :: {q_s} :: {gl_s}"
    if _WEATHER_GUARD_RE.search(full_q) or _WEATHER_GUARD_RE.search(desc_s):
        return None

    all_four_fields = (q_s, gl_s, ev_s, desc_s)
    if any(_NON_NUMERIC_STRIKE_CLOCK_RE.search(fld or "") for fld in all_four_fields):
        return None
    for fld in all_four_fields:
        if re.search(r"¢|[\u00bc-\u00be\u2150-\u215e]|\bcent(?:s)?\b|(?<!°)(?-i:(?:^|\W)\d+(?:\.\d+)?c(?=\W|$))", fld or "", re.I):
            return None
    for fld in (q_s, gl_s, ev_s):
        if _NONBINARY_PAYOUT_RE.search(fld or "") or _has_non_cancel_half_payoff(fld or ""):
            return None
    if _NONBINARY_PAYOUT_RE.search(_canon_desc_text_for_guards(desc_s or "")):
        return None

    # 1. Symmetric 4-field identification of `asset_key` and `metric_kind`
    def _extract_fdv_entity(txt: str) -> Tuple[str, str]:
        for mf in _FDV_MCAP_ENTITY_RE.finditer(txt):
            cand = mf.group(1).strip(".").lower()
            if cand not in _STOPWORDS and cand not in _FDV_ENTITY_GENERIC_WORDS and len(cand) >= 2:
                mkr = mf.group("mkind").lower()
                return mf.group(1).strip(".").upper(), ("FDV" if ("fdv" in mkr or "diluted" in mkr) else "MARKET_CAP")
        for mf2 in _FDV_MCAP_OF_ENTITY_RE.finditer(txt):
            cand2 = mf2.group(2).strip(".").lower()
            if cand2 not in _STOPWORDS and cand2 not in _FDV_ENTITY_GENERIC_WORDS and len(cand2) >= 2:
                mkr2 = mf2.group("mkind").lower()
                return mf2.group(2).strip(".").upper(), ("FDV" if ("fdv" in mkr2 or "diluted" in mkr2) else "MARKET_CAP")
        return "", ""

    def _collect_field_assets(txt: str) -> Tuple[Set[str], Set[str]]:
        a_set: Set[str] = set()
        mk_set: Set[str] = set()
        # Prevent Chainlink oracle attributions (`Chainlink RTDS/TWAP/Data/Stream/Oracle/Feed`) from triggering `LINK` asset!
        txt_asset_probe = re.sub(
            r"\bchainlink\s+(?:rtds|twap|data|streams?|oracle|price\s+feeds?|feeds?|price)\b|\bdata\.chain\.link\b"
            r"|\b(?:on|via|per|by|at|from)\s+nasdaq(?:\.com|\s+official)?\b|\bnasdaq\.com\b|\bnasdaq\s+official\b",
            " ",
            re.sub(r"\bs&p\s*500\s*\(\s*spy\s*\)", " spy ", txt, flags=re.I),
            flags=re.I,
        )
        for code, pat in _ASSET_ALIASES:
            if pat.search(txt_asset_probe):
                a_set.add(code)
                if code in {"FED_RATE", "US_CPI_YOY", "US_10Y_YIELD"}:
                    mk_set.add("MACRO_RATE")
        for m_pair in re.finditer(r"\b(btc|eth|sol|xrp|doge|bnb|ada|avax|sui|link|hype)(?:usdt|usdc|usd)\b", txt_asset_probe, re.I):
            a_set.add(m_pair.group(1).upper())
        ent_f, mk_f = _extract_fdv_entity(txt)
        if ent_f:
            a_set.add(ent_f)
            mk_set.add(mk_f)
        txt_l = txt.lower()
        if re.search(r"\b(?:fdv|fully\s+diluted)\b", txt_l):
            mk_set.add("FDV")
        if re.search(r"\bmarket\s+cap(?:italization)?\b", txt_l):
            mk_set.add("MARKET_CAP")
        if re.search(r"\bspot\s+(?:price|gold|silver)\b|\b1\s*(?:m|min|minute)\s+candle\b", txt_l):
            mk_set.add("PRICE")
        return a_set, mk_set

    q_only = q_s.strip()
    ev_only = ev_s.strip()
    gl_only = gl_s.strip()
    desc_only = desc_s.strip()

    all_assets: Set[str] = set()
    all_explicit_mk: Set[str] = set()
    for fld_txt in (q_only, gl_only, ev_only, desc_only):
        if fld_txt:
            fa, fmk = _collect_field_assets(fld_txt)
            all_assets |= fa
            all_explicit_mk |= fmk

    # Preserve exact primary lookup precedence (`question` then `event_title`) while failing closed on ANY multi-asset or metric conflict across all 4 fields!
    if len(all_assets) != 1:
        return None
    asset_key = next(iter(all_assets))
    if len(all_explicit_mk) > 1:
        return None
    if all_explicit_mk:
        metric_kind = next(iter(all_explicit_mk))
    elif asset_key in {"FED_RATE", "US_CPI_YOY", "US_10Y_YIELD"}:
        metric_kind = "MACRO_RATE"
    else:
        metric_kind = "PRICE"
    if metric_kind != "MACRO_RATE":
        for fld in all_four_fields:
            if re.search(r"%|\bpercent(?:age)?\b", re.sub(r"https?://\S+", " ", fld or ""), re.I):
                return None

    # 2. Extract observation mode (`TOUCH_ANYTIME` vs `TOUCH_DOWN_ANYTIME` vs `CLOSE_AT_EXPIRY` vs `TWAP_WINDOW`)
    desc_q = f"{q_s} {gl_s} {ev_s} {desc_s}"
    full_q_l = full_q.lower()
    q_l_probe = f"{q_s} {gl_s} {ev_s}".lower()
    desc_l_probe = desc_s.lower()
    desc_low_barrier = bool(
        re.search(
            r"\b(?:equal\s+to\s+or\s+(?:below|lower\s+than)|reaches?\s+or\s+(?:is\s+)?(?:below|lower\s+than)|"
            r"is\s+(?:below|lower\s+than)|at\s+or\s+below|falls?\s+to\s+or\s+below|listed\s+(?:value|price|rate)\s+or\s+(?:lower|below)|"
            r"candle\s+['\"]?low['\"]?|['\"]low['\"]\s+(?:price|bar)|low\s+of\s+any)\b|<=|≤",
            desc_l_probe,
        )
    )
    desc_high_barrier = bool(
        re.search(
            r"\b(?:equal\s+to\s+or\s+(?:above|higher\s+than)|reaches?\s+or\s+(?:is\s+)?(?:above|higher\s+than)|"
            r"is\s+(?:above|higher\s+than)|at\s+or\s+above|rises?\s+to\s+or\s+above|exceeds?|"
            r"listed\s+(?:value|price|rate)\s+or\s+(?:higher|above)|candle\s+['\"]?high['\"]?|['\"]high['\"]\s+(?:price|bar)|high\s+of\s+any)\b|>=|≥",
            desc_l_probe,
        )
    )
    q_explicit_up_ineq = bool(
        re.search(r">=|≥|>|\b(?:at\s+least|above|over|more\s+than|greater\s+than|higher\s+than|exceed(?:s)?|or\s+(?:above|higher|more|greater))\b", q_l_probe)
    )
    q_explicit_dn_ineq = bool(
        re.search(r"<=|≤|<|\b(?:at\s+most|below|under|less\s+than|lower\s+than|or\s+(?:below|lower|less))\b", q_l_probe)
    )
    has_unsigned_touch_verb = bool(re.search(r"\b(?:reach(?:es)?|hit(?:s)?|touch(?:es)?)\b", q_l_probe))
    explicit_high_touch_marker = bool(
        "(high)" in full_q_l
        or "↑" in gl_s
        or "↑" in q_s
        or "↑" in ev_s
        or re.search(r"\b(?:candle\s+['\"]?high['\"]?|['\"]high['\"]\s+(?:price|bar)|high\s+of\s+any)\b", desc_l_probe)
    )
    explicit_low_touch_marker = bool(
        "(low)" in full_q_l
        or "↓" in gl_s
        or "↓" in q_s
        or "↓" in ev_s
        or re.search(r"\b(?:candle\s+['\"]?low['\"]?|['\"]low['\"]\s+(?:price|bar)|low\s+of\s+any)\b", desc_l_probe)
    )
    has_touch_anytime_phrase = bool(_TOUCH_UP_RE.search(desc_q) or "intraday" in desc_q.lower())
    has_close_phrase = bool(_CLOSE_AT_EXPIRY_RE.search(desc_q))
    if has_close_phrase and (
        has_touch_anytime_phrase
        or explicit_high_touch_marker
        or explicit_low_touch_marker
        or has_unsigned_touch_verb
        or bool(_TOUCH_DOWN_RE.search(desc_q))
    ):
        return None
    if re.search(r"\baverage\b", _TWAP_OBS_RE.sub(" ", desc_q), re.I):
        return None
    is_explicit_low_touch = bool(
        explicit_low_touch_marker
        or _TOUCH_DOWN_RE.search(q_s)
        or _TOUCH_DOWN_RE.search(desc_q)
        or ((has_unsigned_touch_verb or has_touch_anytime_phrase) and (desc_low_barrier or q_explicit_dn_ineq))
    )
    is_explicit_high_touch = bool(
        explicit_high_touch_marker
        or ((has_unsigned_touch_verb or has_touch_anytime_phrase) and (desc_high_barrier or q_explicit_up_ineq))
    )
    if _TWAP_OBS_RE.search(desc_q):
        obs_mode = "TWAP_WINDOW"
    elif is_explicit_low_touch and not is_explicit_high_touch:
        obs_mode = "TOUCH_DOWN_ANYTIME"
    elif is_explicit_high_touch and not is_explicit_low_touch:
        obs_mode = "TOUCH_ANYTIME"
    elif has_unsigned_touch_verb and not (q_explicit_up_ineq or q_explicit_dn_ineq):
        obs_mode = "UNSPECIFIED_OBS"
    elif has_close_phrase:
        obs_mode = "CLOSE_AT_EXPIRY"
    elif _TOUCH_UP_RE.search(desc_s) and (q_explicit_up_ineq or desc_high_barrier):
        obs_mode = "TOUCH_ANYTIME"
    else:
        obs_mode = "UNSPECIFIED_OBS"
    if "intraday" in desc_q.lower() and obs_mode not in {"TOUCH_ANYTIME", "TOUCH_DOWN_ANYTIME"}:
        return None
    _tf_hits = set()
    for _tfm in re.finditer(r"\b(?:(1m|1-minute)|(5m|5-minute)|(15m|15-minute)|(30m)|(1h|1-hour|hourly)|(4h))\b", desc_q, re.I):
        if _tfm.group(1):
            _tf_hits.add("1M")
        elif _tfm.group(2):
            _tf_hits.add("5M")
        elif _tfm.group(3):
            _tf_hits.add("15M")
        elif _tfm.group(4):
            _tf_hits.add("30M")
        elif _tfm.group(5):
            _tf_hits.add("1H")
        elif _tfm.group(6):
            _tf_hits.add("4H")
    if len(_tf_hits) > 1:
        return None

    # 3. Extract timezone & exact settlement/cutoff timestamp across ALL 4 fields
    tz_tag, tz_iana = extract_timezone_signature(m)
    cutoff_ts: Optional[float] = None
    q_clean_ws = " ".join(q_s.strip().split())
    gl_clean_ws = " ".join(gl_s.strip().split())
    ev_clean_ws = " ".join(ev_s.strip().split())
    if gl_clean_ws and re.search(r"\b\d{1,2}/\d{1,2}(?:/\d{2,4})?\b|\bq[1-4]\b", gl_clean_ws, re.I):
        return None
    if ev_clean_ws and re.search(r"\b\d{1,2}/\d{1,2}(?:/\d{2,4})?\b|\bq[1-4]\b", ev_clean_ws, re.I):
        return None
    desc_clean_dt = re.sub(r"https?://\S+", " ", _canon_desc_text_for_guards(desc_s))
    desc_clean_dt = " ".join(cl for cl in re.split(r"(?<!\d)\.(?!\d)|[!?\n;]", desc_clean_dt) if cl.strip() and not _DESC_CANON_CANCEL_BOILERPLATE_RE.match(cl))

    def _extract_strike_clocks(txt_in: str, *, skip_release_prose: bool = False) -> Optional[Set[Tuple[int, int, int]]]:
        if not txt_in:
            return set()
        clks: Set[Tuple[int, int, int]] = set()
        masked = txt_in
        _dot_24h_re = (
            rf"(?<![$.\d])\b(?P<h1>\d{{1,2}})(?::(?P<m1>\d{{2}})(?::(?P<s1>\d{{2}}))?"
            rf"|\.(?P<m2>\d{{2}})(?=\s*(?:(?:a\.?m\.?|p\.?m\.?)(?=\b|{_TZ_ABBR_PAT}\b)|{_TZ_ABBR_PAT}\b)))"
            rf"\s*(?P<ap>a\.?m\.?|p\.?m\.?)?(?=\b|{_TZ_ABBR_PAT}\b)"
            rf"|(?:(?<=\bat\s)|(?<=\bby\s)|(?<=\bbefore\s)|(?<=\buntil\s)|(?<=\bthrough\s))(?P<h2>[01]?\d|2[0-3])\.(?P<m3>[0-5]\d)(?![.\d%°kmbt])(?=\b|{_TZ_ABBR_PAT}\b)"
        )
        for cm in re.finditer(_dot_24h_re, txt_in, re.I):
            if skip_release_prose:
                ctx_b = txt_in[max(0, cm.start() - 80) : cm.start()].lower()
                if re.search(r"\b(?:releases?|released|publishes?|published|scheduled|opens?)\b[^.!?\n]*$", ctx_b):
                    continue
            rh = int(cm.group("h1") if cm.group("h1") is not None else cm.group("h2"))
            rm_v = int(cm.group("m1") if cm.group("m1") is not None else (cm.group("m2") if cm.group("m2") is not None else cm.group("m3")))
            rs_v = int(cm.group("s1") or (59 if rm_v == 59 else 0))
            ap = (cm.group("ap") or "").replace(".", "").upper()
            if ap == "PM" and rh < 12:
                rh += 12
            elif ap == "AM" and rh == 12:
                rh = 0
            if not (0 <= rh <= 23 and 0 <= rm_v <= 59 and 0 <= rs_v <= 59):
                return None
            clks.add((rh, rm_v, rs_v))
            masked = masked[:cm.start()] + (" " * (cm.end() - cm.start())) + masked[cm.end():]
        for cm2 in re.finditer(rf"(?<![.\d])\b(\d{{1,2}})\s*(a\.?m\.?|p\.?m\.?)(?=\b|{_TZ_ABBR_PAT}\b)", masked, re.I):
            if skip_release_prose:
                ctx_b2 = masked[max(0, cm2.start() - 80) : cm2.start()].lower()
                if re.search(r"\b(?:releases?|released|publishes?|published|scheduled|opens?)\b[^.!?\n]*$", ctx_b2):
                    continue
            rh2 = int(cm2.group(1))
            ap2 = cm2.group(2).replace(".", "").upper()
            if not (1 <= rh2 <= 12):
                return None
            if ap2 == "PM" and rh2 < 12:
                rh2 += 12
            elif ap2 == "AM" and rh2 == 12:
                rh2 = 0
            clks.add((rh2, 0, 0))
        for cm3 in re.finditer(r"\b(noon|midnight|end\s+of\s+day|eod)\b", masked, re.I):
            kw3 = " ".join(cm3.group(1).lower().split())
            if kw3 == "noon":
                clks.add((12, 0, 0))
            elif kw3 == "midnight":
                clks.add((0, 0, 0))
            else:
                clks.add((23, 59, 59))
        return clks

    q_clks = _extract_strike_clocks(q_clean_ws, skip_release_prose=False)
    gl_clks = _extract_strike_clocks(gl_clean_ws, skip_release_prose=False)
    ev_clks = _extract_strike_clocks(ev_clean_ws, skip_release_prose=False)
    desc_clks = _extract_strike_clocks(desc_clean_dt, skip_release_prose=True)
    if q_clks is None or gl_clks is None or ev_clks is None or desc_clks is None:
        return None
    if len(q_clks) > 1 or len(gl_clks) > 1 or len(ev_clks) > 1 or len(desc_clks) > 1:
        return None
    all_clks = q_clks | gl_clks | ev_clks | desc_clks
    if len(all_clks) > 1:
        return None
    agreed_tod: Optional[Tuple[int, int, int]] = next(iter(all_clks)) if all_clks else None

    mt_q = _DEADLINE_TAIL_RE.search(q_clean_ws)
    if mt_q:
        pr_q = " ".join(mt_q.group("prep").strip().lower().split())
        # Reject `"before"` / `"prior to"` deadlines combined with non-midnight `override_tod` (e.g. `4:00 PM ET` or `"on Nov 30"`)
        if pr_q in {"before", "prior to"}:
            if agreed_tod is not None:
                return None
            if (
                not re.search(r"\b(?:before|prior\s+to|by|anytime)\b", desc_clean_dt, re.I)
                and re.search(rf"\bon\s+{_WX_MO_PAT}\b|\bon\s+20\d{{2}}-\d{{2}}-\d{{2}}\b", desc_clean_dt, re.I)
            ):
                return None
        pc = _parse_cutoff_epoch_in_tz(
            mt_q.group("date_expr"), mt_q.group("prep"), tz_iana, m.description, m.end_ts, override_tod=agreed_tod
        )
        if pc is not None:
            cutoff_ts = pc[0]
    if agreed_tod is not None and re.search(r"(?<!\bor\s)\b(?:before|prior\s+to)\b", f"{q_clean_ws} {gl_clean_ws} {ev_clean_ws} {desc_clean_dt}", re.I):
        return None

    def _extract_strike_dts(txt_in: str, *, bare_months: bool = False) -> Optional[Tuple[Set[str], Set[str]]]:
        if re.search(
            rf"\b{_WX_MO_PAT}\.?\s+\d{{1,2}}(?:st|nd|rd|th)?\s*(?:to|through|thru|[-–—]|and)\s*(?:{_WX_MO_PAT}\.?\s+)?\d{{1,2}}(?:st|nd|rd|th)?\b"
            rf"|\b\d{{1,2}}(?:st|nd|rd|th)?\s*(?:to|through|thru|[-–—]|and)\s*\d{{1,2}}(?:st|nd|rd|th)?\s+(?:of\s+)?{_WX_MO_PAT}\b"
            rf"|\b(?:between|from)\s+(?:{_WX_MO_PAT}\.?\s+\d{{1,2}}|\d{{1,2}}(?:st|nd|rd|th)?\s+{_WX_MO_PAT}|20\d{{2}}-\d{{2}}-\d{{2}})\s+(?:and|to|through|thru|[-–—])\s+(?:{_WX_MO_PAT}\.?\s+\d{{1,2}}|\d{{1,2}}(?:st|nd|rd|th)?\s+{_WX_MO_PAT}|20\d{{2}}-\d{{2}}-\d{{2}})\b",
            txt_in,
            re.I,
        ):
            return None
        ex_s: Set[str] = set()
        mo_s: Set[str] = set()
        for _dm in re.finditer(rf"\b(?P<iso>20\d{{2}}-\d{{2}}-\d{{2}})\b|\b(?P<m>{_WX_MO_PAT})\.?\s+(?P<d>\d{{1,2}})(?:st|nd|rd|th)?(?:,?\s*(?P<y>20\d{{2}}))?\b|\b(?P<d2>\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?(?P<m2>{_WX_MO_PAT})\.?(?:,?\s*(?P<y2>20\d{{2}}))?\b", txt_in, re.I):
            if _dm.group("iso"):
                ex_s.add(_dm.group("iso"))
            else:
                ms_n = (_dm.group("m") or _dm.group("m2") or "").lower().rstrip(".")
                if ms_n in _MONTH_NUMS:
                    try:
                        yr_d = int(_dm.group("y") or _dm.group("y2") or ref_yr_st)
                        ex_s.add(date(yr_d, _MONTH_NUMS[ms_n], int(_dm.group("d") or _dm.group("d2"))).isoformat())
                    except ValueError:
                        return None
        no_day = re.sub(rf"\b20\d{{2}}-\d{{2}}-\d{{2}}\b|\b(?:{_WX_MO_PAT})\.?\s+\d{{1,2}}(?:st|nd|rd|th)?(?:,?\s*20\d{{2}})?\b|\b\d{{1,2}}(?:st|nd|rd|th)?\s+(?:of\s+)?(?:{_WX_MO_PAT})\.?(?:,?\s*20\d{{2}})?\b", " ", txt_in, flags=re.I)
        mo_pat = (
            rf"\b(?:in\s+)?(?:(?-i:(?P<may>May))|(?P<m>{_WX_MO_PAT}))\.?(?:\s*,?\s*(?P<y>20\d{{2}}))?\b"
            if bare_months
            else rf"\bin\s+(?:(?-i:(?P<may>May))|(?P<m>{_WX_MO_PAT}))\.?(?:\s*,?\s*(?P<y>20\d{{2}}))?\b"
        )
        for _mm in re.finditer(mo_pat, no_day, re.I):
            ms_m = (_mm.group("may") or _mm.group("m") or "").lower().rstrip(".")
            if ms_m == "may" and not _mm.group("may") and not _mm.group("y"):
                continue
            if ms_m in _MONTH_NUMS:
                yr_m = int(_mm.group("y") or ref_yr_st)
                mo_s.add(f"{yr_m:04d}-{_MONTH_NUMS[ms_m]:02d}")
        if len(ex_s) > 1 or len(mo_s) > 1:
            return None
        return ex_s, mo_s

    ref_yr_st = (
        datetime.fromtimestamp(cutoff_ts, tz=resolve_tz(tz_iana)).year
        if cutoff_ts is not None
        else (datetime.fromtimestamp(m.end_ts, tz=resolve_tz(tz_iana)).year if m.end_ts else 2026)
    )
    q_dt_res = _extract_strike_dts(q_clean_ws)
    if q_dt_res is not None:
        if q_dt_res[0]:
            ref_yr_st = int(next(iter(q_dt_res[0]))[:4])
        elif q_dt_res[1]:
            ref_yr_st = int(next(iter(q_dt_res[1]))[:4])
    d_dt_res = _extract_strike_dts(desc_clean_dt)
    gl_dt_res = _extract_strike_dts(gl_clean_ws, bare_months=True) if gl_clean_ws else (set(), set())
    ev_dt_res = _extract_strike_dts(ev_clean_ws) if ev_clean_ws else (set(), set())
    if q_dt_res is None or d_dt_res is None or gl_dt_res is None or ev_dt_res is None:
        return None
    q_exact_dts, q_month_dts = q_dt_res
    desc_exact_dts, desc_month_dts = d_dt_res
    gl_exact_dts, gl_month_dts = gl_dt_res
    ev_exact_dts, ev_month_dts = ev_dt_res
    if (gl_exact_dts or gl_month_dts) and re.search(r"\b(?:before|prior\s+to|after|since|until|thru|through)\b", gl_clean_ws, re.I):
        q_prep = (mt_q.group("prep").strip().lower() if mt_q else "")
        if not q_prep or not re.search(rf"\b{re.escape(q_prep)}\b", gl_clean_ws, re.I):
            return None
    if q_exact_dts and desc_exact_dts and q_exact_dts != desc_exact_dts:
        return None
    if q_month_dts and desc_month_dts and q_month_dts != desc_month_dts:
        return None
    if q_exact_dts and desc_month_dts and next(iter(q_exact_dts))[:7] != next(iter(desc_month_dts)):
        return None
    if desc_exact_dts and q_month_dts and next(iter(desc_exact_dts))[:7] != next(iter(q_month_dts)):
        return None
    for other_ex, other_mo in ((gl_exact_dts, gl_month_dts), (ev_exact_dts, ev_month_dts)):
        if other_ex:
            if q_exact_dts and other_ex != q_exact_dts:
                return None
            if desc_exact_dts and other_ex != desc_exact_dts:
                return None
            if q_month_dts and not q_exact_dts:
                return None
            if desc_month_dts and next(iter(other_ex))[:7] != next(iter(desc_month_dts)):
                return None
        if other_mo:
            if q_month_dts and other_mo != q_month_dts:
                return None
            if desc_month_dts and other_mo != desc_month_dts:
                return None
            if q_exact_dts and next(iter(q_exact_dts))[:7] != next(iter(other_mo)):
                return None
            if desc_exact_dts and next(iter(desc_exact_dts))[:7] != next(iter(other_mo)):
                return None
    if cutoff_ts is not None:
        q_dt_local = datetime.fromtimestamp(cutoff_ts, tz=resolve_tz(tz_iana)).date()
        if desc_exact_dts and next(iter(desc_exact_dts)) != q_dt_local.isoformat():
            return None
        if desc_month_dts and next(iter(desc_month_dts)) != f"{q_dt_local.year:04d}-{q_dt_local.month:02d}":
            return None
    else:
        use_exact = q_exact_dts or desc_exact_dts or ev_exact_dts
        use_month = q_month_dts or desc_month_dts or ev_month_dts
        if use_exact:
            pc_d = _parse_cutoff_epoch_in_tz(next(iter(use_exact)), "on", tz_iana, m.description, m.end_ts, override_tod=agreed_tod)
            if pc_d is not None:
                cutoff_ts = pc_d[0]
        elif use_month:
            ym_s = next(iter(use_month))
            yr_dm, mo_dm = int(ym_s[:4]), int(ym_s[5:7])
            m_name_dm = [k for k, v in _MONTH_NUMS.items() if v == mo_dm and len(k) > 3][0]
            pc_m = _parse_cutoff_epoch_in_tz(f"{m_name_dm} {yr_dm}", "in", tz_iana, m.description, m.end_ts, override_tod=agreed_tod)
            if pc_m is not None:
                cutoff_ts = pc_m[0]
    if cutoff_ts is None and m.end_ts is not None:
        if agreed_tod is not None and not (q_month_dts or desc_month_dts or gl_month_dts or ev_month_dts):
            _tz_o = resolve_tz(tz_iana)
            _ed = datetime.fromtimestamp(float(m.end_ts), tz=_tz_o).date()
            cutoff_ts = float(datetime(_ed.year, _ed.month, _ed.day, agreed_tod[0], agreed_tod[1], agreed_tod[2], tzinfo=_tz_o).timestamp())
        else:
            cutoff_ts = float(m.end_ts)
    if cutoff_ts is None:
        return None
    cut_dt_local = datetime.fromtimestamp(cutoff_ts, tz=resolve_tz(tz_iana)).date()
    for chk_ex, chk_mo in ((gl_exact_dts, gl_month_dts), (ev_exact_dts, ev_month_dts)):
        if chk_ex and next(iter(chk_ex)) != cut_dt_local.isoformat():
            return None
        if chk_mo and next(iter(chk_mo)) != f"{cut_dt_local.year:04d}-{cut_dt_local.month:02d}":
            return None

    oracle_feed = extract_price_oracle_feed(m)
    if oracle_feed == "CONFLICTING_ORACLE":
        return None
    desc_l = desc_s.lower()

    # Symmetric negation & conditional guards across question, group_item_title, and event_title
    q_gl_l = f"{q_s} {gl_s} {ev_s}".lower()
    if re.search(
        r"\b(?:no|none|outside|except\w*|exclud(?:e|es|ed|ing)|exclusiv\w*|not\s+includ(?:e|es|ed|ing)|"
        r"not\s+inclusive|non[-\s]?inclusive|not\s+between|other\s+than|apart\s+from|aside\s+from|save\s+for|barring|without|"
        r"if|unless|provided|assuming|contingent|subject\s+to|when|whenever|while|whilst|once|"
        r"neither|nor|unable|unlikely|impossible|otherwise|else|only|whether|despite|regardless|in\s+case)\b|;",
        q_gl_l,
    ):
        return None
    if obs_mode == "CLOSE_AT_EXPIRY" and re.search(
        r"\b(?:without|never\s+(?:hit(?:s|ting)?|reach(?:es|ing)?|touch(?:es|ing)?|dip(?:s|ped|ping)?|drop(?:s|ped|ping)?|fall(?:s|ing)?|break(?:s|ing)?)|"
        r"(?:does|do)\s+not\s+(?:hit|reach|touch|dip|drop|fall|break)|"
        r"unless\s+[^\n.!?]*\b(?:hit|reach|touch|dip|drop|fall|break|exceed|above|below)|"
        r"knock[\s-]*(?:in|out)|path[\s-]*dependent)\b",
        desc_l,
    ):
        return None
    q_gl_masked = _RANGE_STRIKE_RE.sub(" ", q_gl_l.replace("s&p", "spx"))
    q_gl_masked = re.sub(
        r"\b(?:(?:greater|higher|more|less|lower)\s+than\s+or\s+equal\s+to|"
        r"equal\s+to\s+or\s+(?:above|higher|greater|more|below|lower|less)|"
        r"at\s+or\s+(?:above|below)|on\s+or\s+(?:before|after))\b",
        " ",
        q_gl_masked,
    )
    q_gl_masked = re.sub(
        r"(?:\d(?:\.\d+)?\s*(?:trillion|billion|million|thousand|[kmbt])?\s*%?\s*)"
        r"\bor\s+(?:above|higher|more|greater|less|lower|below|equal(?:\s+to)?)\b(?!\s*(?:than\b|\$?-?\d))",
        " ",
        q_gl_masked,
    )
    if re.search(r"\b(?:or|and)\b|&", q_gl_masked):
        return None

    _neg_re = r"\b(?:not|cannot|never|fail(?:s|ed|ing)?\s+to|without|avoid(?:s|ed|ing)?)\b|n['’]t\b"
    q_neg_hits = re.findall(_neg_re, q_s.lower())
    gl_neg_hits = re.findall(_neg_re, gl_s.lower())
    ev_neg_hits = re.findall(_neg_re, ev_s.lower())
    if (
        len(q_neg_hits) > 1
        or len(gl_neg_hits) > 1
        or (ev_neg_hits and ev_s.strip().lower() != q_s.strip().lower())
        or re.search(r"\([^)]*(?:\b(?:not|never|cannot)\b|n['’]t\b)[^)]*\)", f"{q_s} {gl_s}", re.I)
    ):
        return None
    has_q_negation = bool(q_neg_hits)
    has_gl_negation = bool(gl_neg_hits)
    if has_gl_negation and not has_q_negation:
        return None
    if (has_q_negation or has_gl_negation) and (
        obs_mode not in {"CLOSE_AT_EXPIRY", "TWAP_WINDOW"}
        or re.search(r"\b(?:hit(?:s|ting)?|reach(?:es|ing)?|touch(?:es|ing)?|dip(?:s|ped|ping)?|drop(?:s|ped|ping)?)\b", q_gl_l)
    ):
        return None

    # 4. Parse RANGE vs Single Strike (prefer `group_item_title` when clean, else `question`)
    probe_texts = [t for t in (gl_s.strip(), q_s.strip()) if t]
    for txt in probe_texts:
        if has_q_negation:
            break  # `NOT in [L, U]` is a non-convex two-tail union, not a single range!
        if "$" in txt or "%" in txt or metric_kind == "MACRO_RATE" or "between" in txt.lower():
            mr = _RANGE_STRIKE_RE.search(txt)
            if mr and not re.match(r"^\s*20\d{2}-\d{2}\b", txt) and ("$" in txt or "%" in txt or "between" in q_s.lower()):
                hi_mult = mr.group("hi_m")
                lo_mult = mr.group("lo_m") or hi_mult
                lo_v = _scale_strike_value(mr.group("lo"), lo_mult)
                hi_v = _scale_strike_value(mr.group("hi"), hi_mult)
                if (
                    lo_v is not None
                    and hi_v is not None
                    and hi_v > lo_v
                    and (lo_v > 0 or "%" in txt or metric_kind == "MACRO_RATE")
                ):
                    def _bp_rng(s: str, v: float, mult_s: Optional[str] = None) -> str:
                        a = [rf"{re.escape(s)}(?:\.0+)?\s*{re.escape(mult_s.strip().lower())}"] if mult_s else [rf"{re.escape(s)}(?:\.0+)?"]
                        if abs(v - round(v)) < 1e-9:
                            iv = int(round(v))
                            a.extend([rf"{iv}(?:\.0+)?", rf"{re.escape(f'{iv:,}')}(?:\.0+)?"])
                        else:
                            dec_s = f"{v:.6f}".rstrip("0").rstrip(".")
                            a.append(rf"{re.escape(dec_s)}0*")
                        for suf, div in (("k", 1e3), ("thousand", 1e3), ("m", 1e6), ("million", 1e6), ("b", 1e9), ("billion", 1e9), ("t", 1e12), ("trillion", 1e12)):
                            if v >= div:
                                sv = v / div
                                sv_s = str(int(round(sv))) if abs(sv - round(sv)) < 1e-9 else f"{sv:.6f}".rstrip("0").rstrip(".")
                                if len(sv_s) <= 8:
                                    sv_p = rf"{re.escape(sv_s)}(?:\.0+)?" if "." not in sv_s else rf"{re.escape(sv_s)}0*"
                                    a.append(rf"{sv_p}\s*{suf}")
                        return r"(?:" + "|".join(dict.fromkeys(a)) + r")(?![a-z0-9]|\.\d)"
                    lo_p, hi_p = _bp_rng(mr.group("lo"), lo_v, lo_mult), _bp_rng(mr.group("hi"), hi_v, hi_mult)
                    bt = _canon_desc_text_for_guards(f"{q_s.lower()} ; {gl_s.lower()} ; {ev_s.lower()} ; {desc_l}")
                    if re.search(r"\bstrictly\s+between\b", bt) or _has_non_cancel_half_payoff(desc_s or ""):
                        return None
                    _lv = r"(?:\s+(?:is|are|be|was|were|will\s+be|remains?|counts?\s+as))?"
                    has_any_excl = bool(re.search(r"\b(?:exclusive|excluded|excluding|not\s+inclusive|not\s+including|not\s+included|non[-\s]?inclusive)\b", bt))
                    def _inc(p: str, er: str, ir: str, fb: bool, direction: str) -> bool:
                        _zp_out = (
                            r"(?:(?:as|to|at|for|an?|the)\s+|(?:resolved|settled|paid(?:\s+out)?|redeemed|refunded)\s+(?:as|to|at|for)\s+)*"
                            r"(?:[\"']?(?:no|false|zero|nothing|nil|none|worthless|50[\s/-]*50|half(?!\s*[-\s]?degrees?\b)|push(?:es|ed|ing)?|tie[sd]?|draws?)\b"
                            rf"|\$0(?:\.\d+)?(?:\W|$){_PAYOUT_UNIT_GUARD_PAT}"
                            rf"|(?<![\d.])0(?:\.\d+)?(?:\W|$){_PAYOUT_UNIT_GUARD_PAT}"
                            r"|(?<!°)(?:^|\W)\d{1,2}(?:\s*(?:cents?|¢)|(?-i:c\b)))"
                        )
                        _zp_vb = (
                            r"(?:(?:(?!(?<=\d):\d{2}):|=|->|=>)\s*"
                            r"|(?:resolv(?:e|es|ed)|settl(?:e|es|ed)|count(?:s|ed)?|pa(?:y|ys|id)(?:\s+out)?|"
                            r"yield(?:s|ed)?|return(?:s|ed)?|redeem(?:s|ed)?|refund(?:s|ed)?|worth|is|are|be|will\s+be|remains?)\s+)"
                        )
                        if re.search(
                            rf"(?:exclusive\s+of|not\s+inclusive\s+of|excluding|not\s+including)\s+\$?{p}(?=\W|$)"
                            rf"|\$?{p}(?:\s*\(\s*|{_lv}\s+)(?:exclusive|excluded|not\s+inclusive|not\s+included|non[-\s]?inclusive)\b"
                            rf"|\$?{p}\s+(?:will|shall|does)\s+not\s+(?:be\s+included|count)\b"
                            rf"|{er}",
                            bt,
                        ):
                            return False
                        opp_pre_r = (
                            r"(?:(?<!at\s)(?<!equal\s)(?<!to\s)(?<!or\s)\b(?:below|under|less\s+than|lower\s+than)\s*|(?<![<>!=])<(?!=)\s*)"
                            if direction == "UP"
                            else r"(?:(?<!at\s)(?<!equal\s)(?<!to\s)(?<!or\s)\b(?:above|over|greater\s+than|higher\s+than|more\s+than)\s*|(?<![-<>!=])>(?!=)\s*)"
                        )
                        for cl_r in _iter_desc_clauses_with_parens(bt):
                            if _DESC_CANON_CANCEL_BOILERPLATE_RE.match(cl_r):
                                continue
                            for sc_r in _DESC_NO_SUBSPLIT_RE.split(cl_r):
                                for sp_r in re.split(r",(?!\d)\s*(?=(?:at|for|on|if|when|where|exact)\b)", sc_r, flags=re.I):
                                    sp_clean = re.sub(rf"{opp_pre_r}\$?{p}(?![a-z0-9]|\.\d)", " ", sp_r, flags=re.I)
                                    sp_clean = re.sub(
                                        rf"\b(?:between|from)\s+\$?{lo_p}(?:\s*(?:and|to|[-–—])\s*\$?{hi_p})?",
                                        " ",
                                        sp_clean,
                                        flags=re.I,
                                    )
                                    # Full-clause matching (ZERO 80-char slice caps; allows `YES shares` while blocking `resolves to YES`)
                                    _no_yes_res = r"(?:(?!\$\s*\d|-?\d+(?:\.\d+)?\s*(?:°|[fc]\b|%)|\b(?:resolv(?:e|es|ed)|settl(?:e|es|ed)|counts?|pays?)\s+(?:as\s+|to\s+)?yes\b|\btrue\b)[^.!?;])*?"
                                    _zp_vb_or_bare = rf"(?:{_zp_vb}|(?:,\s*(?:market\s+)?|\s+)(?=(?:false|zero|nil|nothing|worthless|50[\s/-]*50)\b))"
                                    if re.search(
                                        rf"(?:^|[\s.,;:!?(\[])(?:(?:at|for|on|if|when|where|is|equals?|=)\s+)?(?:exact(?:ly)?\s+)?\$?{p}(?![a-z0-9]|\.\d)"
                                        rf"(?:{_no_yes_res}(?:\b(?:payout|payoff|shares?|tokens?|contracts?)\b)?\s*)?{_zp_vb_or_bare}{_zp_out}"
                                        rf"|\b(?:resolv(?:e|es|ed)|settl(?:e|es|ed)|count(?:s|ed)?|pa(?:y|ys|id)(?:\s+out)?|yield(?:s|ed)?|return(?:s|ed)?|redeem(?:s|ed)?|worth)\s+{_zp_out}\s+"
                                        rf"(?:if|when|where|at|for|on)\s+{_no_yes_res}\$?{p}(?![a-z0-9]|\.\d)",
                                        sp_clean,
                                        flags=re.I,
                                    ):
                                        return False
                        if re.search(rf"inclusive\s+of\s+\$?{p}(?=\W|$)|\$?{p}(?:\s*\(\s*|{_lv}\s+)inclusive\b|{ir}", bt):
                            return True
                        return fb
                    _bnd_sep = r"(?:\s*[:\-=,;]\s*(?:[\(\[]\s*)?|\s*[\(\[]\s*|\s+(?:is\s+|are\s+)?(?:[\(\[]\s*)?)"
                    _bnd_end = r"(?:\s*[\)\]])?"
                    _bnd_excl = r"(?:exclusive|excluded|not\s+inclusive|not\s+included|non[-\s]?inclusive)"
                    _bnd_incl = r"(?<!not\s)(?<!non[- ])(?:inclusive|included)"
                    lo_excl_er = (
                        rf"(?:(?:(?<!at\s)(?<!equal\s)(?<!to\s)(?<!or\s)\b(?:greater\s+than|above|over|more\s+than|higher\s+than|exceed(?:s|ing)?)|"
                        rf"strictly\s+(?:greater|above|more|higher)(?:\s+than)?)\s+|(?<![-<>!=])>(?!=)\s*)\$?{lo_p}(?=\W|$)"
                        rf"|\blower\s+(?:bound|endpoint)s?{_bnd_sep}{_bnd_excl}\b{_bnd_end}|\b{_bnd_excl}\s+(?:of\s+(?:the\s+)?)?lower\s+(?:bound|endpoint)s?\b"
                        rf"|\(\s*(?:l|\$?{lo_p})\s*,\s*(?:u|\$?{hi_p})|\$?{lo_p}\s*<\s*[a-z_]+"
                    )
                    lo_inc = _inc(
                        lo_p,
                        lo_excl_er,
                        rf"(?:\b(?:at\s+least|at\s+or\s+(?:above|higher|greater|more|over)|equal\s+to\s+or\s+(?:above|higher|greater|more|over)(?:\s+than)?|(?:greater|higher|more)\s+than\s+or\s+equal\s+to)\s+|(?:>=|≥)\s*)\$?{lo_p}(?=\W|$)|\$?{lo_p}\s*,?\s+(?:or|and)\s+(?:more|higher|greater|above|over)\b(?!\s+(?:than\b|\$?-?\d))|\blower\s+(?:bound|endpoint)s?{_bnd_sep}{_bnd_incl}\b{_bnd_end}|\b{_bnd_incl}\s+(?:of\s+(?:the\s+)?)?lower\s+(?:bound|endpoint)s?\b|\[\s*(?:l|\$?{lo_p})\s*,\s*(?:u|\$?{hi_p})|\bboth\s+(?:endpoints?|bounds?)\s+(?:are\s+)?inclusive\b|\bboth\s+inclusive\b|\binclusive\s+of\s+both\b",
                        True,
                        "UP",
                    )
                    hi_ir_fb = "" if has_any_excl else r"|\binclusive\b"
                    hi_excl_er = rf"(?:(?:(?<!at\s)(?<!equal\s)(?<!to\s)(?<!or\s)\b(?:less\s+than|under|below)|strictly\s+(?:below|under|less\s+than|lower\s+than))\s+|(?<![<>!=])<(?!=)\s*)\$?{hi_p}(?=\W|$)|\bupper\s+(?:bound|endpoint)s?{_bnd_sep}{_bnd_excl}\b{_bnd_end}|\b{_bnd_excl}\s+(?:of\s+(?:the\s+)?)?upper\s+(?:bound|endpoint)s?\b|[\[\(]\s*(?:l|\$?{lo_p})\s*,\s*(?:u|\$?{hi_p})\s*\)|\b(?:higher\s+range\s+bracket|falls\s+exactly\s+between)\b"
                    hi_inc = _inc(
                        hi_p,
                        hi_excl_er,
                        rf"(?:\b(?:at\s+most|at\s+or\s+(?:below|lower|less|under)|equal\s+to\s+or\s+(?:below|lower|less|under)(?:\s+than)?|(?:less|lower)\s+than\s+or\s+equal\s+to)\s+|(?:<=|≤)\s*)\$?{hi_p}(?=\W|$)|\$?{hi_p}\s*,?\s+(?:or|and)\s+(?:less|lower|below|under|fewer)\b(?!\s+(?:than\b|\$?-?\d))|\bupper\s+(?:bound|endpoint)s?{_bnd_sep}{_bnd_incl}\b{_bnd_end}|\b{_bnd_incl}\s+(?:of\s+(?:the\s+)?)?upper\s+(?:bound|endpoint)s?\b|(?:u|\$?{hi_p})\s*\]|\bor\s+less\b|\bat\s+most\b|\bboth\s+(?:endpoints?|bounds?)\s+(?:are\s+)?inclusive\b|\bboth\s+inclusive\b|\binclusive\s+of\s+both\b{hi_ir_fb}",
                        not has_any_excl,
                        "DN",
                    )
                    _lo_explicit_excl = bool(re.search(
                        rf"(?:exclusive\s+of|not\s+inclusive\s+of|excluding|not\s+including)\s+\$?{lo_p}(?=\W|$)"
                        rf"|\$?{lo_p}(?:\s*\(\s*|{_lv}\s+)(?:exclusive|excluded|not\s+inclusive|not\s+included|non[-\s]?inclusive)\b"
                        rf"|\$?{lo_p}\s+(?:will|shall|does)\s+not\s+(?:be\s+included|count)\b|{lo_excl_er}",
                        bt,
                    ))
                    _lo_explicit_incl = bool(re.search(
                        rf"(?:\b(?:at\s+least|at\s+or\s+(?:above|higher|greater|more|over)|equal\s+to\s+or\s+(?:above|higher|greater|more|over)(?:\s+than)?|(?:greater|higher|more)\s+than\s+or\s+equal\s+to)\s+|(?:>=|≥)\s*)\$?{lo_p}(?=\W|$)"
                        rf"|\$?{lo_p}\s*,?\s+(?:or|and)\s+(?:more|higher|greater|above|over)\b(?!\s+(?:than\b|\$?-?\d))"
                        rf"|\$?{lo_p}\s*(?:<=|≤)\s*[a-z_]+"
                        rf"|\blower\s+(?:bound|endpoint)s?{_bnd_sep}{_bnd_incl}\b{_bnd_end}|\b{_bnd_incl}\s+(?:of\s+(?:the\s+)?)?lower\s+(?:bound|endpoint)s?\b"
                        rf"|\[\s*(?:l|\$?{lo_p})\s*,\s*(?:u|\$?{hi_p})"
                        rf"|\bboth\s+(?:endpoints?|bounds?)\s+(?:are\s+)?inclusive\b|\bboth\s+inclusive\b|\binclusive\s+of\s+both\b",
                        bt,
                    ))
                    if _lo_explicit_excl and _lo_explicit_incl:
                        return None
                    _hi_explicit_excl = bool(re.search(
                        rf"(?:exclusive\s+of|not\s+inclusive\s+of|excluding|not\s+including)\s+\$?{hi_p}(?=\W|$)"
                        rf"|\$?{hi_p}(?:\s*\(\s*|{_lv}\s+)(?:exclusive|excluded|not\s+inclusive|not\s+included|non[-\s]?inclusive)\b"
                        rf"|\$?{hi_p}\s+(?:will|shall|does)\s+not\s+(?:be\s+included|count)\b|{hi_excl_er}",
                        bt,
                    ))
                    _hi_explicit_incl = bool(re.search(
                        rf"(?:\b(?:at\s+most|at\s+or\s+(?:below|lower|less|under)|equal\s+to\s+or\s+(?:below|lower|less|under)(?:\s+than)?|(?:less|lower)\s+than\s+or\s+equal\s+to)\s+|(?:<=|≤)\s*)\$?{hi_p}(?=\W|$)"
                        rf"|\$?{hi_p}\s*,?\s+(?:or|and)\s+(?:less|lower|below|under|fewer)\b(?!\s+(?:than\b|\$?-?\d))"
                        rf"|\bupper\s+(?:bound|endpoint)s?{_bnd_sep}{_bnd_incl}\b{_bnd_end}|\b{_bnd_incl}\s+(?:of\s+(?:the\s+)?)?upper\s+(?:bound|endpoint)s?\b"
                        rf"|(?:u|\$?{hi_p})\s*\]"
                        rf"|\bboth\s+(?:endpoints?|bounds?)\s+(?:are\s+)?inclusive\b|\bboth\s+inclusive\b|\binclusive\s+of\s+both\b",
                        bt,
                    ))
                    if _hi_explicit_excl and _hi_explicit_incl:
                        return None
                    # 2-phase Canonical Whitelist + Fail-Closed Residual Stem Rejection across all 4 fields
                    _bsep_c = r"(?:\s*[:\-=,;]\s*(?:[\(\[]\s*)?|\s*[\(\[]\s*|\s+(?:is\s+)?(?:[\(\[]\s*)?)"
                    _bend_c = r"(?:\s*[\)\]])?"
                    _not_neg_c = r"(?<!\bno\s)(?<!\bnot\s)(?<!\bneither\s)(?<!non[- ])"
                    _lo_tok_c = rf"(?<![a-z0-9.])\$?{lo_p}(?:\s*%)?"
                    _hi_tok_c = rf"(?<![a-z0-9.])\$?{hi_p}(?:\s*%)?"
                    _range_canon_rules = (
                        # 1. `pos_t30_i4` explicit strict-upper idiom (must run BEFORE strike-anchored inclusive)
                        (rf"(?:\bless\s+than|\bbelow|\bunder|<)\s*{_hi_tok_c}\s*\(\s*inclusive\s*\)", None, False),
                        # 2. Explicit directional bound clauses with strike (`test_e2e:1369`)
                        (rf"\bupper\s+(?:bound|endpoint)\s+(?:is\s+)?(?:(?:strictly\s+)?(?:less\s+than|below|under)|<)\s*{_hi_tok_c}(?=\W|$)", None, False),
                        (rf"\bupper\s+(?:bound|endpoint)\s+(?:is\s+)?(?:at\s+most|<=|≤)\s*{_hi_tok_c}(?=\W|$)", None, True),
                        (rf"\blower\s+(?:bound|endpoint)\s+(?:is\s+)?(?:(?:strictly\s+)?(?:greater\s+than|above|over|more\s+than|higher\s+than)|>)\s*{_lo_tok_c}(?=\W|$)", False, None),
                        (rf"\blower\s+(?:bound|endpoint)\s+(?:is\s+)?(?:at\s+least|>=|≥)\s*{_lo_tok_c}(?=\W|$)", True, None),
                        # 3. Canonical single-bound inclusive/exclusive clauses
                        (rf"{_not_neg_c}\blower\s+(?:bound|endpoint){_bsep_c}(?:exclusive|excluded|not\s+inclusive|not\s+included|non[-\s]?inclusive)\b{_bend_c}|\b(?:exclusive|excluded|not\s+inclusive|not\s+included|non[-\s]?inclusive)\s+(?:of\s+(?:the\s+)?)?lower\s+(?:bound|endpoint)\b", False, None),
                        (rf"{_not_neg_c}\blower\s+(?:bound|endpoint){_bsep_c}{_not_neg_c}(?:inclusive|included)\b{_bend_c}|\b{_not_neg_c}(?:inclusive|included)\s+(?:of\s+(?:the\s+)?)?lower\s+(?:bound|endpoint)\b", True, None),
                        (rf"{_not_neg_c}\bupper\s+(?:bound|endpoint){_bsep_c}(?:exclusive|excluded|not\s+inclusive|not\s+included|non[-\s]?inclusive)\b{_bend_c}|\b(?:exclusive|excluded|not\s+inclusive|not\s+included|non[-\s]?inclusive)\s+(?:of\s+(?:the\s+)?)?upper\s+(?:bound|endpoint)\b", None, False),
                        (rf"{_not_neg_c}\bupper\s+(?:bound|endpoint){_bsep_c}{_not_neg_c}(?:inclusive|included)\b{_bend_c}|\b{_not_neg_c}(?:inclusive|included)\s+(?:of\s+(?:the\s+)?)?upper\s+(?:bound|endpoint)\b", None, True),
                        # 4. Canonical strike-anchored clauses (`between L and U inclusive` BEFORE `hi_strike_incl`)
                        (rf"\b(?:exclusive\s+of|not\s+inclusive\s+of|excluding|not\s+including)\s+{_lo_tok_c}(?=\W|$)|{_lo_tok_c}\s*(?:\(\s*(?:exclusive|excluded|not\s+inclusive|not\s+included|non[-\s]?inclusive)\s*\)|(?:is\s+)?(?:exclusive|excluded|not\s+inclusive|not\s+included|non[-\s]?inclusive)\b)", False, None),
                        (rf"\b{_not_neg_c}(?:inclusive\s+of|including)\s+{_lo_tok_c}(?=\W|$)|{_lo_tok_c}\s*\(\s*{_not_neg_c}inclusive\s*\)", True, None),
                        (rf"\b(?:exclusive\s+of|not\s+inclusive\s+of|excluding|not\s+including)\s+{_hi_tok_c}(?=\W|$)|{_hi_tok_c}\s*(?:\(\s*(?:exclusive|excluded|not\s+inclusive|not\s+included|non[-\s]?inclusive)\s*\)|(?:is\s+)?(?:exclusive|excluded|not\s+inclusive|not\s+included|non[-\s]?inclusive)\b)", None, False),
                        (rf"\bbetween\s+{_lo_tok_c}\s+and\s+{_hi_tok_c}\s+{_not_neg_c}inclusive\b", True, True),
                        (rf"\b{_not_neg_c}(?:inclusive\s+of|including)\s+{_hi_tok_c}(?=\W|$)|{_hi_tok_c}\s*\(\s*{_not_neg_c}inclusive\s*\)", None, True),
                        # 5. Canonical both-bounds clauses
                        (rf"\b{_not_neg_c}inclusive\s+of\s+both(?:\s+(?:endpoints?|bounds?))?\b|\bboth\s+(?:endpoints?|bounds?)\s+(?:are\s+)?{_not_neg_c}inclusive\b", True, True),
                    )
                    req_lo_c: Set[bool] = set()
                    req_hi_c: Set[bool] = set()
                    for _cf_idx, _cf_raw in enumerate(all_four_fields):
                        s_rem = re.sub(r"https?://\S+", " ", _canon_desc_text_for_guards(_cf_raw or ""))
                        if not s_rem:
                            continue
                        if _cf_idx == 3:
                            s_rem = " . ".join(
                                _cl_c.strip()
                                for _cl_c in re.split(r"\.(?!\d)|[!?;\n]", s_rem)
                                if _cl_c.strip() and not _DESC_CANON_CANCEL_BOILERPLATE_RE.match(_cl_c.strip())
                            )
                        if asset_key == "FED_RATE":
                            s_rem = re.sub(r"\b(?:upper|lower)\s+bound\s+of\s+(?:the\s+)?federal\s+funds\b", " ", s_rem, flags=re.I)
                        for _cpat, _clo, _chi in _range_canon_rules:
                            s_rem, _nhits = re.subn(_cpat, " ", s_rem, flags=re.I)
                            if _nhits:
                                if _clo is not None:
                                    req_lo_c.add(_clo)
                                if _chi is not None:
                                    req_hi_c.add(_chi)
                        # Clause-final bare `is inclusive` (`test_detectors:872`)
                        _kept_cls: List[str] = []
                        for _cl_c in re.split(r"\.(?!\d)|[!?;\n]", s_rem):
                            _cl_s = _cl_c.strip()
                            if not _cl_s:
                                continue
                            if re.search(r"\bis\s+inclusive\s*$", _cl_s, re.I):
                                _cl_no_inc = re.sub(r"\bis\s+inclusive\s*$", " ", _cl_s, flags=re.I)
                                if (
                                    not _CH6_RESIDUAL_STEM_RE.search(_cl_no_inc)
                                    and not re.search(r"\b(?:not|no|neither|nor|never)\b|\bnon[- ]|\b(?:upper|lower|high|higher|low|top|bottom|bracket|brackets)\b", _cl_no_inc, re.I)
                                ):
                                    req_lo_c.add(True)
                                    req_hi_c.add(True)
                                    _cl_s = _cl_no_inc.strip()
                            if _cl_s:
                                _kept_cls.append(_cl_s)
                        s_rem = " . ".join(_kept_cls)
                        if _CH6_RESIDUAL_STEM_RE.search(s_rem):
                            return None
                    if len(req_lo_c) > 1 or len(req_hi_c) > 1:
                        return None
                    if req_lo_c and next(iter(req_lo_c)) != lo_inc:
                        return None
                    if req_hi_c and next(iter(req_hi_c)) != hi_inc:
                        return None
                    for other_raw in (q_s.strip(), gl_s.strip(), ev_s.strip()):
                        if not other_raw or other_raw == txt or (other_raw.lower() == q_s.strip().lower() and txt == q_s.strip()):
                            continue
                        mr_o = _RANGE_STRIKE_RE.search(other_raw) or re.search(
                            r"\$?(?P<lo>\d+(?:,\d{3})*(?:\.\d+)?)(?:\s*(?P<lo_m>trillion|billion|million|thousand|[kmbt]))?\b\s*%?\s*(?:and|to|[-–—])\s*\$?(?P<hi>\d+(?:,\d{3})*(?:\.\d+)?)(?:\s*(?P<hi_m>trillion|billion|million|thousand|[kmbt]))?\b",
                            other_raw,
                            re.I,
                        )
                        if not mr_o:
                            _o_vals = [
                                _om for _om in _SINGLE_DOLLAR_OR_PCT_STRIKE_RE.finditer(other_raw)
                                if (_om.group("has_dollar") or _om.group("pct") or _om.group("dir_pre") or _om.group("dir_post") or _om.group("plus"))
                                and not (metric_kind == "MACRO_RATE" and not _om.group("pct"))
                                and not (metric_kind in {"PRICE", "FDV", "MARKET_CAP"} and not _om.group("has_dollar") and not (_om.group("dir_pre") or _om.group("dir_post") or _om.group("plus")))
                            ]
                            if _o_vals or "↑" in other_raw or "↓" in other_raw or re.search(
                                r"(?:>=|<=|≥|≤|>|<|\+)|\b(?:above|below|over|under|exceed(?:s)?|at\s+least|at\s+most|greater\s+than|higher\s+than|more\s+than|less\s+than|lower\s+than|or\s+(?:above|higher|more|greater|below|lower|less)|reach(?:es)?|hit(?:s)?|touch(?:es)?|dip(?:s)?|drop(?:s)?|fall(?:s)?)\b",
                                other_raw,
                                re.I,
                            ):
                                return None
                        else:
                            o_hm = mr_o.group("hi_m")
                            o_lm = mr_o.group("lo_m") or o_hm
                            o_lv = _scale_strike_value(mr_o.group("lo"), o_lm)
                            o_hv = _scale_strike_value(mr_o.group("hi"), o_hm)
                            if o_lv is None or o_hv is None or abs(o_lv - lo_v) > 1e-9 or abs(o_hv - hi_v) > 1e-9:
                                return None
                    if not lo_inc:
                        if re.search(r"\bbetween\b", f"{q_s} {gl_s} {ev_s}".lower()):
                            return None
                        if not re.search(rf"(?:(?<![-<>!=])>(?!=)\s*|\bstrictly\s+(?:greater|above|more|higher)\s+than\s+)\$?{lo_p}(?=\W|$)", desc_l):
                            return None
                    if re.search(
                        rf"(?<![a-z0-9.])\$?{lo_p}(?=\W|$)(?!(?:[^.!?;,]|\band\b)*\$?{hi_p}(?=\W|$))[^.!?;,]*\b(?:exclusive|excluded|not\s+includ\w*|not\s+inclusive|non[-\s]?inclusive)\b",
                        bt,
                    ):
                        return None
                    if re.search(r"\b(?:excluding|excluded|not\s+including|not\s+included)\b", bt):
                        if re.search(
                            rf"\b(?:excluding|not\s+including)\b[^.!?;]*(?<![a-z0-9.])\$?{lo_p}(?=\W|$)"
                            rf"|\b(?:excluding|not\s+including)\s+\$?(?:{hi_p}|{lo_p})(?=\W|$)\s*(?:,|and|or|&)\s*\$?\d"
                            rf"|(?<![a-z0-9.])\$?(?:{lo_p}|{hi_p})(?=\W|$)[^.!?;()]*\b(?:and|or|&)\s*\$?\d+(?:,\d{{3}})*(?:\.\d+)?(?:\s*(?:trillion|billion|million|thousand|[kmbt]))?\s*(?:\(\s*)?(?:excluded|not\s+included)\b",
                            bt,
                        ):
                            return None
                        hi_targeted_excl = bool(re.search(
                            rf"(?:exclusive\s+of|not\s+inclusive\s+of|excluding|not\s+including)\s+\$?{hi_p}(?=\W|$)|\$?{hi_p}(?:\s*\(\s*|{_lv}\s+)(?:exclusive|excluded|not\s+inclusive|not\s+included|non[-\s]?inclusive)\b|{hi_excl_er}",
                            bt,
                        ))
                        if (not hi_targeted_excl) or hi_inc:
                            return None
                    _rng_strip = rf"\b(?:between|from)\s+\$?{lo_p}(?:\s*%?)(?:\s*(?:and|to|[-–—])\s*\$?{hi_p}(?:\s*%?))?|\$?{lo_p}\s*[-–—]\s*\$?{hi_p}"
                    if (not lo_inc) and _has_boundary_affirm_yes_dls(all_four_fields, rf"\$?{lo_p}(?:\s*%)?", "UP", has_boundary_excl=True, range_strip_pat=_rng_strip):
                        return None
                    if (not hi_inc) and _has_boundary_affirm_yes_dls(all_four_fields, rf"\$?{hi_p}(?:\s*%)?", "DN", has_boundary_excl=True, range_strip_pat=_rng_strip):
                        return None
                    _rng_pats = (rf"\$?{lo_p}(?:\s*%)?", rf"\$?{hi_p}(?:\s*%)?")
                    if _has_inverted_outcome_clause_dls(
                        all_four_fields,
                        _rng_pats,
                        "RANGE",
                        range_strip_pat=_rng_strip,
                        lo_pat=_rng_pats[0],
                        hi_pat=_rng_pats[1],
                    ):
                        return None
                    if _has_unsafe_desc_conditional_or_excl(
                        desc_s,
                        allow_strike_pats=_rng_pats,
                        allow_exact_unless=False,
                        allow_range_tie_if=True,
                        expected_comp="RANGE",
                    ):
                        return None
                    for _fld_idx, _fld_val in enumerate(all_four_fields):
                        if not _strike_field_passes_true_positive_whitelist(
                            _fld_val,
                            allow_strike_pats=_rng_pats,
                            is_macro_rate=(metric_kind == "MACRO_RATE"),
                            is_desc=(_fld_idx == 3),
                            asset_key=asset_key,
                            metric_kind=metric_kind,
                            event_id=m.event_id,
                            expected_comp="RANGE",
                            lower_inclusive=lo_inc,
                            upper_inclusive=hi_inc,
                        ):
                            return None
                    return ParsedStrikeContract(
                        market=m,
                        asset_key=asset_key,
                        metric_kind=metric_kind,
                        comparator="RANGE",
                        strike_low=lo_v,
                        strike_high=hi_v,
                        lower_inclusive=lo_inc,
                        upper_inclusive=hi_inc,
                        obs_mode=obs_mode,
                        oracle_feed=oracle_feed,
                        cutoff_ts_utc=cutoff_ts,
                        tz_tag=tz_tag,
                    )

    # Single-threshold parse (`>=`, `>`, `<=`, `<`, `hit $X`, `dip to $X`, `$100k+`)
    _strike_vals_in_q = [
        _ms for _ms in _SINGLE_DOLLAR_OR_PCT_STRIKE_RE.finditer(q_s)
        if (_ms.group("has_dollar") or _ms.group("pct") or _ms.group("dir_pre") or _ms.group("dir_post") or _ms.group("plus"))
        and not (metric_kind == "MACRO_RATE" and not _ms.group("pct"))
        and not (metric_kind in {"PRICE", "FDV", "MARKET_CAP"} and not _ms.group("has_dollar") and not (asset_key in {"SP500", "NASDAQ100", "DOW_JONES"} and (_ms.group("dir_pre") or _ms.group("dir_post") or _ms.group("plus"))))
    ]
    if len(_strike_vals_in_q) >= 2:
        return None
    for ms in _strike_vals_in_q:
        has_d = bool(ms.group("has_dollar"))
        has_pct = bool(ms.group("pct"))
        mult_s = ms.group("mult")
        dir_pre = " ".join((ms.group("dir_pre") or "").split()).lower()
        dir_post = " ".join((ms.group("dir_post") or "").split()).lower()
        if dir_pre and dir_post:
            return None
        plus_s = (ms.group("plus") or "").strip()

        if metric_kind in {"PRICE", "FDV", "MARKET_CAP"} and not has_d and not (
            asset_key in {"SP500", "NASDAQ100", "DOW_JONES"} and (dir_pre or dir_post or plus_s)
        ):
            continue
        if metric_kind == "MACRO_RATE" and not has_pct:
            continue
        if not (dir_pre or dir_post or plus_s):
            continue

        val_f = _scale_strike_value(ms.group("val"), mult_s)
        if val_f is None or (val_f <= 0 and not (not has_d and (has_pct or metric_kind == "MACRO_RATE"))):
            continue
        if asset_key in {"SP500", "NASDAQ100", "DOW_JONES"} and not has_d and 1990 <= val_f <= 2035 and not dir_pre:
            continue

        comp = ""
        def _bp_s(s: str, v: float, m_s: Optional[str] = None) -> str:
            a = [rf"{re.escape(s)}(?:\.0+)?\s*{re.escape(m_s.strip().lower())}"] if m_s else [rf"{re.escape(s)}(?:\.0+)?"]
            if abs(v - round(v)) < 1e-9:
                iv = int(round(v))
                a.extend([rf"{iv}(?:\.0+)?", rf"{re.escape(f'{iv:,}')}(?:\.0+)?"])
            else:
                dec_s = f"{v:.6f}".rstrip("0").rstrip(".")
                a.append(rf"{re.escape(dec_s)}0*")
            for suf, div in (("k", 1e3), ("thousand", 1e3), ("m", 1e6), ("million", 1e6), ("b", 1e9), ("billion", 1e9), ("t", 1e12), ("trillion", 1e12)):
                if v >= div:
                    sv = v / div
                    sv_s = str(int(round(sv))) if abs(sv - round(sv)) < 1e-9 else f"{sv:.6f}".rstrip("0").rstrip(".")
                    if len(sv_s) <= 8:
                        sv_p = rf"{re.escape(sv_s)}(?:\.0+)?" if "." not in sv_s else rf"{re.escape(sv_s)}0*"
                        a.append(rf"{sv_p}\s*{suf}")
            return r"(?:" + "|".join(dict.fromkeys(a)) + r")"
        _vp = rf"(?<![a-z0-9.])\$?{_bp_s(ms.group('val'), val_f, mult_s)}(?:\.0+)?(?![a-z0-9]|\.\d)(?:\s*%)?"
        q_strict = "strictly" in dir_pre
        desc_strict_up = bool(re.search(r"\bstrictly\s*(?:(?:above|over|greater\s+than|higher\s+than|more\s+than)\b|>=?|≥)", desc_l))
        desc_strict_dn = bool(re.search(r"\bstrictly\s*(?:(?:below|under|less\s+than|lower\s+than)\b|<=?|≤)", desc_l))
        raw_comp = ""
        if has_q_negation:
            if (
                dir_pre in {">=", "≥"}
                or "at least" in dir_pre
                or "greater than or equal to" in dir_pre
                or "equal to or above" in dir_pre
                or "equal to or higher" in dir_pre
                or "equal to or greater" in dir_pre
                or "equal to or more" in dir_pre
                or "at or above" in dir_pre
                or plus_s == "+"
                or any(w in dir_post for w in ("or above", "or higher", "or more", "or greater"))
            ):
                raw_comp = "GTE"
            elif any(w in dir_pre for w in ("reach", "hit", "touch")):
                raw_comp = "LTE" if obs_mode == "TOUCH_DOWN_ANYTIME" else "GTE"
            elif (
                dir_pre in {"<=", "≤"}
                or "at most" in dir_pre
                or "less than or equal to" in dir_pre
                or "equal to or below" in dir_pre
                or "equal to or lower" in dir_pre
                or "equal to or less" in dir_pre
                or "at or below" in dir_pre
                or any(w in dir_post for w in ("or below", "or lower", "or less"))
            ):
                raw_comp = "LTE"
            elif dir_pre in {">"} or any(w in dir_pre for w in ("above", "over", "more than", "greater than", "higher than", "exceed")):
                raw_comp = "GT"
            elif any(w in dir_pre for w in ("dip", "drop", "fall")):
                raw_comp = "LT" if "below" in dir_pre else "LTE"
            elif dir_pre in {"<"} or any(w in dir_pre for w in ("below", "under", "less than", "lower than")):
                raw_comp = "LT"
            if raw_comp:
                if q_strict or desc_strict_up or desc_strict_dn:
                    return None
                inv_map = {"GTE": "LT", "GT": "LTE", "LTE": "GT", "LT": "GTE"}
                comp = inv_map[raw_comp]
                post_dir = "UP" if comp in {"GTE", "GT"} else "DN"
                if (
                    _has_boundary_excl_or_neg(desc_l, _vp, post_dir)
                    or _has_strict_ineq_in_desc(desc_l, _vp, post_dir)
                    or _has_boundary_excl_or_neg(desc_l, _vp, "UP" if post_dir == "DN" else "DN")
                    or _has_strict_ineq_in_desc(desc_l, _vp, "UP" if post_dir == "DN" else "DN")
                ):
                    return None
                if _BOUNDARY_WORD_RE.search(desc_clean_dt) or re.search(
                    rf"(?:>=|<=|≥|≤|\binclusive\b|\bstrictly\b|\b(?:or\s+(?:higher|above|more|greater|lower|below|less)|at\s+least|at\s+most)\b"
                    rf"|{_vp}[^.!?\n]*\b(?:resolv(?:e|es|ed)|settl(?:e|es|ed)|counts?|pays?|yes|no)\b"
                    rf"|\b(?:resolv(?:e|es|ed)|settl(?:e|es|ed)|counts?|pays?)\s+(?:to\s+|as\s+)?(?:yes|no)\s+(?:if|when|where|at|for|on)\b[^.!?\n]*{_vp})",
                    desc_clean_dt,
                    re.I,
                ):
                    return None
        elif (
            dir_pre in {">=", "≥"}
            or "at least" in dir_pre
            or "greater than or equal to" in dir_pre
            or "equal to or above" in dir_pre
            or "equal to or higher" in dir_pre
            or "equal to or greater" in dir_pre
            or "equal to or more" in dir_pre
            or "at or above" in dir_pre
            or plus_s == "+"
            or any(w in dir_post for w in ("or above", "or higher", "or more", "or greater"))
        ):
            if _has_boundary_excl_or_neg(desc_l, _vp, "UP") or _has_strict_ineq_in_desc(desc_l, _vp, "UP"):
                return None
            comp = "GTE"
        elif any(w in dir_pre for w in ("reach", "hit", "touch")):
            comp = "LTE" if obs_mode == "TOUCH_DOWN_ANYTIME" else "GTE"
            _t_dir = "DN" if comp == "LTE" else "UP"
            if _has_boundary_excl_or_neg(desc_l, _vp, _t_dir) or _has_strict_ineq_in_desc(desc_l, _vp, _t_dir):
                return None
        elif (
            dir_pre in {"<=", "≤"}
            or "at most" in dir_pre
            or "less than or equal to" in dir_pre
            or "equal to or below" in dir_pre
            or "equal to or lower" in dir_pre
            or "equal to or less" in dir_pre
            or "at or below" in dir_pre
            or any(w in dir_post for w in ("or below", "or lower", "or less"))
        ):
            if _has_boundary_excl_or_neg(desc_l, _vp, "DN") or _has_strict_ineq_in_desc(desc_l, _vp, "DN"):
                return None
            comp = "LTE"
        elif dir_pre in {">"} or any(w in dir_pre for w in ("above", "over", "more than", "greater than", "higher than", "exceed")):
            if q_strict or desc_strict_up or _has_boundary_excl_or_neg(desc_l, _vp, "UP"):
                comp = "GT"
            elif _has_unnegated_desc_promo(
                desc_l,
                rf"(?:\b(?:greater\s+than\s+or\s+equal\s+to|equal\s+to\s+or\s+(?:above|higher|greater|more)|at\s+or\s+above|at\s+least)\s+|(?:>=|≥)\s*){_vp}|{_vp}\s*(?:\+|,?\s*(?:or|and)\s+(?:higher|above|more|greater|over|up|beyond)\b(?!\s+(?:than\b|\$?-?\d)))",
                boundary_pat=_vp,
            ):
                if _has_strict_ineq_in_desc(desc_l, _vp, "UP"):
                    return None
                comp = "GTE"
            else:
                comp = "GT"
        elif any(w in dir_pre for w in ("dip", "drop", "fall")):
            comp = "LT" if "below" in dir_pre else "LTE"
            if comp == "LTE" and (_has_boundary_excl_or_neg(desc_l, _vp, "DN") or _has_strict_ineq_in_desc(desc_l, _vp, "DN")):
                return None
        elif dir_pre in {"<"} or any(w in dir_pre for w in ("below", "under", "less than", "lower than")):
            if q_strict or desc_strict_dn or _has_boundary_excl_or_neg(desc_l, _vp, "DN"):
                comp = "LT"
            elif _has_unnegated_desc_promo(
                desc_l,
                rf"(?:\b(?:less\s+than\s+or\s+equal\s+to|equal\s+to\s+or\s+(?:below|lower|less)|at\s+or\s+below|at\s+most)\s+|(?:<=|≤)\s*){_vp}|{_vp}\s*,?\s*(?:or|and)\s+(?:lower|below|less|under|down)\b(?!\s+(?:than\b|\$?-?\d))",
                boundary_pat=_vp,
            ):
                if _has_strict_ineq_in_desc(desc_l, _vp, "DN"):
                    return None
                comp = "LTE"
            else:
                comp = "LT"

        if comp:
            if _has_unsafe_gt_lt_incl_equal_or_opp_excl(
                all_four_fields,
                _vp,
                comp,
                is_negated_raw=bool(has_q_negation),
                raw_comp=raw_comp,
            ):
                return None
            if comp == "GT" and (
                _has_strict_ineq_in_desc(desc_l, _vp, "UP", check_same=False)
                or _has_boundary_affirm_yes_dls(
                    all_four_fields,
                    _vp,
                    "UP",
                    has_boundary_excl=_has_boundary_excl_or_neg(desc_l, _vp, "UP"),
                    is_strict=bool(q_strict or desc_strict_up),
                )
            ):
                return None
            if comp == "LT" and (
                _has_strict_ineq_in_desc(desc_l, _vp, "DN", check_same=False)
                or _has_boundary_affirm_yes_dls(
                    all_four_fields,
                    _vp,
                    "DN",
                    has_boundary_excl=_has_boundary_excl_or_neg(desc_l, _vp, "DN"),
                    is_strict=bool(q_strict or desc_strict_dn),
                )
            ):
                return None
            _allow_wk_yes = (
                (comp == "GT" and _has_boundary_excl_or_neg(desc_l, _vp, "UP") and not bool(q_strict or desc_strict_up))
                or (comp == "LT" and _has_boundary_excl_or_neg(desc_l, _vp, "DN") and not bool(q_strict or desc_strict_dn))
            )
            if _has_inverted_outcome_clause_dls(
                all_four_fields,
                (_vp,),
                comp,
                allow_same_weak_yes_on_strict_excl=_allow_wk_yes,
            ):
                return None
            # Check consistency across BOTH `group_item_title` AND `event_title`
            for extra_raw in ([gl_s.strip()] + ([ev_s.strip()] if ev_s.strip().lower() != q_s.strip().lower() else [])):
                if not extra_raw:
                    continue
                if _RANGE_STRIKE_RE.search(extra_raw) and not re.match(r"^\s*20\d{2}-\d{2}\b", extra_raw):
                    return None
                if ("↑" in extra_raw and comp in {"LT", "LTE"}) or ("↓" in extra_raw and comp in {"GT", "GTE"}):
                    return None
                _ex_vals = [
                    _gm for _gm in _SINGLE_DOLLAR_OR_PCT_STRIKE_RE.finditer(extra_raw)
                    if (_gm.group("has_dollar") or _gm.group("pct") or _gm.group("dir_pre") or _gm.group("dir_post") or _gm.group("plus"))
                    and not (metric_kind == "MACRO_RATE" and not _gm.group("pct"))
                    and not (metric_kind in {"PRICE", "FDV", "MARKET_CAP"} and not _gm.group("has_dollar") and not (_gm.group("dir_pre") or _gm.group("dir_post") or _gm.group("plus")))
                ]
                if len(_ex_vals) >= 2:
                    return None
                if len(_ex_vals) == 1:
                    gm0 = _ex_vals[0]
                    gl_val_f = _scale_strike_value(gm0.group("val"), gm0.group("mult"))
                    if gl_val_f is None or abs(gl_val_f - val_f) > max(1e-6, abs(val_f) * 1e-9):
                        return None
                    gd_pre = " ".join((gm0.group("dir_pre") or "").split()).lower()
                    gd_post = " ".join((gm0.group("dir_post") or "").split()).lower()
                    gd_plus = (gm0.group("plus") or "").strip()
                    if gd_pre and gd_post:
                        return None
                    gl_comp = ""
                    if gd_pre in {">=", "≥"} or "at least" in gd_pre or "or equal to" in gd_pre or "equal to or" in gd_pre or "at or above" in gd_pre or gd_plus == "+" or any(w in gd_post for w in ("or above", "or higher", "or more", "or greater")):
                        gl_comp = "LTE" if ("at or below" in gd_pre or "less than or equal" in gd_pre or "equal to or below" in gd_pre or "equal to or lower" in gd_pre or "equal to or less" in gd_pre) else "GTE"
                    elif gd_pre in {"<=", "≤"} or "at most" in gd_pre or "at or below" in gd_pre or any(w in gd_post for w in ("or below", "or lower", "or less")):
                        gl_comp = "LTE"
                    elif gd_pre in {">"} or any(w in gd_pre for w in ("above", "over", "more than", "greater than", "higher than", "exceed")):
                        gl_comp = "GT"
                    elif gd_pre in {"<"} or any(w in gd_pre for w in ("below", "under", "less than", "lower than")):
                        gl_comp = "LT"
                    elif any(w in gd_pre for w in ("reach", "hit", "touch")):
                        gl_comp = "LTE" if "↓" in extra_raw else "GTE"
                    elif any(w in gd_pre for w in ("dip", "drop", "fall")):
                        gl_comp = "LT" if "below" in gd_pre else "LTE"
                    if gl_comp and gl_comp != comp:
                        return None
                elif extra_raw == gl_s.strip():
                    gl_bare = re.match(r"^\s*\$?(?P<v>-?\d+(?:,\d{3})*(?:\.\d+)?)(?:\s*(?P<m>trillion|billion|million|thousand|[kmbt]))?\s*%?\s*$", extra_raw, re.I)
                    if gl_bare:
                        gv_b = _scale_strike_value(gl_bare.group("v"), gl_bare.group("m"))
                        if gv_b is None or abs(gv_b - val_f) > max(1e-6, abs(val_f) * 1e-9):
                            return None
            if _has_unsafe_desc_conditional_or_excl(
                desc_s,
                allow_strike_pats=(_vp,),
                allow_exact_unless=(comp in {"GT", "LT"}),
                allow_range_tie_if=False,
                allow_inclusive_word=(comp in {"GTE", "LTE"}),
                expected_comp=comp,
            ):
                return None
            # Fail-closed residual stem guard for non-RANGE single-strike contracts across all 4 fields
            _sr_same_dir_re = re.compile(
                r"(?<![-<>!=])>(?!=)|(?<!at\s)(?<!equal\s)(?<!to\s)(?<!or\s)(?<!and\s)\b(?:above|over|exceed(?:s|ing)?|in\s+excess\s+of|greater\s+than|higher\s+than|more\s+than)\b"
                if comp in {"GT", "GTE"}
                else r"(?<![<>!=])<(?!=)|(?<!at\s)(?<!equal\s)(?<!to\s)(?<!or\s)(?<!and\s)\b(?:below|under|less\s+than|lower\s+than)\b",
                re.I,
            )
            _sr_opp_ineq_re = re.compile(
                r"<=|≤|\b(?:below|under|less\s+than|lower\s+than|at\s+most|at\s+or\s+below|equal\s+to\s+or\s+(?:below|lower|less)|(?:less|lower)\s+than\s+or\s+equal\s+to)\b"
                if comp in {"GT", "GTE"}
                else r">=|≥|\b(?:above|over|greater\s+than|higher\s+than|more\s+than|at\s+least|at\s+or\s+above|equal\s+to\s+or\s+(?:above|higher|greater|more)|(?:greater|higher|more)\s+than\s+or\s+equal\s+to)\b",
                re.I,
            )
            _sr_incl_vp_re = re.compile(rf"\(\s*including\s+{_vp}\s*\)", re.I)
            for _sf_idx, _sf_raw in enumerate(all_four_fields):
                _sf_rem = re.sub(r"https?://\S+", " ", _canon_desc_text_for_guards(_sf_raw or ""))
                if not _sf_rem:
                    continue
                if asset_key == "FED_RATE":
                    _sf_rem = re.sub(r"\b(?:upper|lower)\s+bound\s+of\s+(?:the\s+)?federal\s+funds\b", " ", _sf_rem, flags=re.I)
                if not _CH6_RESIDUAL_STEM_RE.search(_sf_rem):
                    continue
                for _sf_cl in re.split(r"\.(?!\d)|[!?;\n]", _sf_rem):
                    _sf_cl_s = _sf_cl.strip()
                    if not _sf_cl_s or (_sf_idx == 3 and _DESC_CANON_CANCEL_BOILERPLATE_RE.match(_sf_cl_s)):
                        continue
                    if comp in {"GTE", "LTE"} and re.search(r"\bis\s+inclusive\s*$", _sf_cl_s, re.I):
                        _sf_cl_no_inc = re.sub(r"\bis\s+inclusive\s*$", " ", _sf_cl_s, flags=re.I)
                        if (
                            not _CH6_RESIDUAL_STEM_RE.search(_sf_cl_no_inc)
                            and not re.search(r"\b(?:not|no|neither|nor|never)\b|\bnon[- ]|\b(?:upper|lower|high|higher|low|top|bottom|bracket|brackets)\b", _sf_cl_no_inc, re.I)
                        ):
                            _sf_cl_s = _sf_cl_no_inc.strip()
                            if not _sf_cl_s:
                                continue
                    for _sf_sub, _ in _dls_split_subclauses(_sf_cl_s):
                        _sf_sub_rem = _sf_sub
                        if comp in {"GT", "LT"} and not re.search(r"\b(?:yes|true)\b", _sf_sub_rem, re.I):
                            _sf_sub_rem = re.sub(r"\bresolv(?:e|es|ed)\s+(?:as\s+|to\s+)?no\s+if\s+excluded\b", " ", _sf_sub_rem, flags=re.I)
                        if _sr_incl_vp_re.search(_sf_sub_rem):
                            if comp in {"GTE", "LTE"}:
                                if not _DESC_PROMO_NEG_RE.search(_sf_sub_rem):
                                    _sf_sub_rem = _sr_incl_vp_re.sub(" ", _sf_sub_rem)
                            elif comp in {"GT", "LT"}:
                                _has_neg_sr = bool(_DESC_PROMO_NEG_RE.search(_sf_sub_rem))
                                _has_yes_sr = bool(re.search(r"\b(?:yes|true)\b", _sf_sub_rem, re.I))
                                if _has_neg_sr and (not _has_yes_sr) and _sr_opp_ineq_re.search(_sf_sub_rem) and (not _sr_same_dir_re.search(_sf_sub_rem)):
                                    _sf_sub_rem = _sr_incl_vp_re.sub(" ", _sf_sub_rem)
                        if _CH6_RESIDUAL_STEM_RE.search(_sf_sub_rem):
                            return None
            for _fld_idx, _fld_val in enumerate(all_four_fields):
                if not _strike_field_passes_true_positive_whitelist(
                    _fld_val,
                    allow_strike_pats=(_vp,),
                    is_macro_rate=(metric_kind == "MACRO_RATE"),
                    is_desc=(_fld_idx == 3),
                    asset_key=asset_key,
                    metric_kind=metric_kind,
                    event_id=m.event_id,
                    expected_comp=(raw_comp or comp) if _fld_idx == 0 else comp,
                ):
                    return None
            return ParsedStrikeContract(
                market=m,
                asset_key=asset_key,
                metric_kind=metric_kind,
                comparator=comp,
                strike_low=val_f,
                strike_high=None,
                lower_inclusive=(comp in {"GTE", "LTE"}),
                upper_inclusive=(comp in {"LTE"}),
                obs_mode=obs_mode,
                oracle_feed=oracle_feed,
                cutoff_ts_utc=cutoff_ts,
                tz_tag=tz_tag,
            )

    return None

def _eval_strike_point_truth(sc: ParsedStrikeContract, price_point: float) -> bool:
    """Exact indicator `I(price_point satisfies contract sc)` at single-valued expiry settlement."""
    if sc.comparator == "GTE":
        return price_point >= sc.strike_low
    if sc.comparator == "GT":
        return price_point > sc.strike_low
    if sc.comparator == "LTE":
        return price_point <= sc.strike_low
    if sc.comparator == "LT":
        return price_point < sc.strike_low
    if sc.comparator == "RANGE" and sc.strike_high is not None:
        ok_lo = (price_point >= sc.strike_low) if sc.lower_inclusive else (price_point > sc.strike_low)
        ok_hi = (price_point <= sc.strike_high) if sc.upper_inclusive else (price_point < sc.strike_high)
        return ok_lo and ok_hi
    return False


def _mk_state(
    state_id: str,
    description: str,
    instrument_payouts: Mapping[str, float],
    probability: float,
    *,
    is_edge_or_void_state: bool = False,
) -> StateSpec:
    return StateSpec(
        state_id=state_id,
        instrument_payouts=dict(instrument_payouts),
        probability=float(probability),
        is_edge_or_void_state=bool(is_edge_or_void_state),
        description=description,
    )


def _build_strike_sample_states(contracts: Sequence[ParsedStrikeContract]) -> List[StateSpec]:
    """
    Constructs a complete finite partition of sample points on `R+` covering every critical
    open interval AND exact boundary point across `contracts`, plus `VOID`!
    Any gap (`$99k` vs `$100k`) or boundary overlap (`<= $100k` and `>= $100k`) is caught with 100% precision.
    """
    knots_set: Set[float] = set()
    for c in contracts:
        knots_set.add(float(c.strike_low))
        if c.strike_high is not None:
            knots_set.add(float(c.strike_high))
    knots = sorted(knots_set)
    sample_points: List[Tuple[str, float]] = []
    if knots:
        lo0 = knots[0]
        eps0 = max(abs(lo0) * 1e-4, 1e-6)
        sample_points.append((f"S_LT_{lo0:g}", max(0.0, lo0 - eps0)))
        for idx, k_val in enumerate(knots):
            sample_points.append((f"S_EQ_{k_val:g}", k_val))
            if idx + 1 < len(knots):
                k_next = knots[idx + 1]
                if k_next > k_val:
                    sample_points.append((f"S_MID_{k_val:g}_{k_next:g}", 0.5 * (k_val + k_next)))
        hi_last = knots[-1]
        eps_hi = max(abs(hi_last) * 1e-4, 1e-6)
        sample_points.append((f"S_GT_{hi_last:g}", hi_last + eps_hi))

    states: List[StateSpec] = []
    prob_main = 0.99 / max(1, len(sample_points))
    for sid, s_val in sample_points:
        pay: Dict[str, float] = {}
        for c in contracts:
            is_yes = _eval_strike_point_truth(c, s_val)
            pay[c.market.yes_token_id] = 1.0 if is_yes else 0.0
            pay[c.market.no_token_id] = 0.0 if is_yes else 1.0
        states.append(_mk_state(sid, f"S_T={s_val:g}", pay, prob_main))

    base_states = list(states)
    # Add simultaneous VOID / emergency resolution state using exact cancel-rule payouts
    void_pay: Dict[str, float] = {}
    for c in contracts:
        vp = _wx_void_payouts(c.market)
        vy, vn = vp if vp is not None else (0.0, 0.0)
        void_pay[c.market.yes_token_id] = vy
        void_pay[c.market.no_token_id] = vn
    states.append(_mk_state("VOID_MARKET_HALT", "Exchange halt / void settlement", void_pay, 0.01, is_edge_or_void_state=True))

    # Inject independent per-unit / per-market partial-void states whenever legs do not share a single atomic void unit
    unit_keys = [_wx_atomic_void_unit_key(c.market) for c in contracts]
    uniq_units = list(dict.fromkeys(unit_keys))
    if 1 < len(uniq_units) <= 8 and base_states:
        seen_pv: Set[Tuple[Tuple[str, float], ...]] = set()
        n_u = len(uniq_units)
        pv_idx = 0
        for mask in range(1, (1 << n_u) - 1):
            void_units = {uniq_units[k] for k in range(n_u) if (mask >> k) & 1}
            for bst in base_states:
                pv_pay: Dict[str, float] = {}
                for c, uk in zip(contracts, unit_keys):
                    yt, nt = c.market.yes_token_id, c.market.no_token_id
                    if uk in void_units:
                        vp = _wx_void_payouts(c.market)
                        vy, vn = vp if vp is not None else (0.0, 0.0)
                    else:
                        vy = float(bst.instrument_payouts.get(yt, 0.0))
                        vn = float(bst.instrument_payouts.get(nt, 0.0))
                    pv_pay[yt] = vy
                    pv_pay[nt] = vn
                sig = tuple(sorted(pv_pay.items()))
                if sig not in seen_pv:
                    seen_pv.add(sig)
                    pv_idx += 1
                    states.append(
                        _mk_state(
                            f"STRIKE_PARTIAL_VOID_{pv_idx}",
                            f"Independent unit void subset mask={mask}",
                            pv_pay,
                            0.0,
                            is_edge_or_void_state=True,
                        )
                    )
    return states


def detect_family_f_price_strike_ladders(
    markets: Sequence[CanonicalBinaryMarket],
    books: Mapping[str, InstrumentOrderBook],
    *,
    verifier: Optional[UniversalArbVerifier] = None,
    holdings: Optional[Mapping[str, InventoryHolding]] = None,
    now_ts: Optional[float] = None,
    max_candidates: int = 350,
) -> Tuple[List[DetectedOpportunity], Dict[str, int]]:
    """
    Family F — Price-Threshold & Strike-Ladder Arbitrage:
      1. Upward Strike Dominance (`S >= K_high => S >= K_low` -> `1 NO_high + 1 YES_low`)
      2. Downward Strike Dominance (`S <= K_low => S <= K_high` -> `1 NO_low + 1 YES_high`)
      3. Disjoint Tail Mutual Exclusion (`S >= K_high` perp `S <= K_low` at `CLOSE_AT_EXPIRY`,
         explicitly rejecting `TOUCH_ANYTIME` double-touch traps to `CLASS_D`!)
      4. 3-Leg Range + Tail Interval Covers (`[K1, K2) + >= K2 <=> >= K1` in BOTH long-cover and
         short-cover directions, catching discrete gaps `$99k..$100k` and endpoint overlaps via exact sample points!)
      5. Cross-Mode & Cross-Oracle Trap Guard (`Touch` vs `Close`, `Binance` vs `Coinbase`,
         `Spot XAUUSD` vs `CME GC Futures`, `FDV` vs `Market Cap` -> all downgraded to `CLASS_D`!).
    """
    ver = verifier or UniversalArbVerifier()
    now_f = float(time.time() if now_ts is None else now_ts)
    results: List[DetectedOpportunity] = []
    rejection_counts: Dict[str, int] = {}

    def _bump(r: str) -> None:
        rejection_counts[r] = rejection_counts.get(r, 0) + 1

    parsed_all: List[ParsedStrikeContract] = []
    for m in markets:
        ps = parse_strike_contract(m)
        if ps is not None and ps.cutoff_ts_utc > now_f - 3600.0:
            parsed_all.append(ps)

    # Group by `(asset_key, day_bucket)` so we BOTH evaluate valid ladders AND catch same-day
    # `Touch` vs `Close`, `Binance` vs `Coinbase`, `Spot` vs `Futures`, and `FDV` vs `MCAP` mismatches!
    by_asset_day: Dict[Tuple[str, int], List[ParsedStrikeContract]] = {}
    for ps in parsed_all:
        day_bkt = int(ps.cutoff_ts_utc // 86400.0)
        by_asset_day.setdefault((ps.asset_key, day_bkt), []).append(ps)

    def _pair_rule_reasons(a: ParsedStrikeContract, b: ParsedStrikeContract) -> Tuple[List[str], bool, bool]:
        reasons: List[str] = []
        touch_close_mis = False
        oracle_mis = False

        if a.metric_kind != b.metric_kind:
            reasons.append(f"METRIC_KIND_MISMATCH:{a.metric_kind}_vs_{b.metric_kind}")
            oracle_mis = True

        if a.obs_mode == "UNSPECIFIED_OBS" or b.obs_mode == "UNSPECIFIED_OBS":
            reasons.append(f"OBSERVATION_MODE_UNSPECIFIED:{a.obs_mode}_vs_{b.obs_mode}")
            touch_close_mis = True
        elif a.obs_mode != b.obs_mode:
            reasons.append(f"TOUCH_VS_CLOSE_OBSERVATION_MISMATCH:{a.obs_mode}_vs_{b.obs_mode}")
            touch_close_mis = True

        if a.oracle_feed == "CONFLICTING_ORACLE" or b.oracle_feed == "CONFLICTING_ORACLE":
            reasons.append(f"CONFLICTING_ORACLE_FEED:{a.oracle_feed}_vs_{b.oracle_feed}")
            oracle_mis = True
        elif a.oracle_feed == "UNSPECIFIED_ORACLE" or b.oracle_feed == "UNSPECIFIED_ORACLE":
            if not (
                bool(a.market.event_id.strip()) and a.market.event_id == b.market.event_id
                and a.market.resolved_by
                and a.market.resolved_by == b.market.resolved_by
                and a.market.resolution_source == b.market.resolution_source
                and len(a.market.description) >= 60
            ):
                reasons.append("REFERENCE_ORACLE_UNSPECIFIED")
                oracle_mis = True
        elif a.oracle_feed != b.oracle_feed:
            if {a.oracle_feed, b.oracle_feed} == {"CME_FUTURES", "SPOT_METAL_FX"}:
                reasons.append("SPOT_VS_FUTURES_BASIS_MISMATCH")
            else:
                reasons.append(f"REFERENCE_ORACLE_MISMATCH:{a.oracle_feed}_vs_{b.oracle_feed}")
            oracle_mis = True

        if abs(a.cutoff_ts_utc - b.cutoff_ts_utc) > 60.0:
            reasons.append(f"EXPIRY_TIMESTAMP_MISMATCH:{abs(a.cutoff_ts_utc - b.cutoff_ts_utc):.0f}s")
        if a.tz_tag.startswith("CONFLICTING_TZ") or b.tz_tag.startswith("CONFLICTING_TZ"):
            reasons.append(f"TIMEZONE_CONFLICT:{a.tz_tag}_vs_{b.tz_tag}")
        elif a.tz_tag != b.tz_tag:
            reasons.append(f"TIMEZONE_MISMATCH:{a.tz_tag}_vs_{b.tz_tag}")
        elif a.tz_tag == "UNSPECIFIED" and (
            not a.market.description.strip()
            or a.market.description.strip() != b.market.description.strip()
        ):
            reasons.append("TIMEZONE_UNSPECIFIED")
        fb_f = _fallback_resolution_mismatch_reason([a.market, b.market])
        if fb_f:
            reasons.append(fb_f)
        if _has_non_cancel_half_payoff(a.market.description) or _has_non_cancel_half_payoff(b.market.description):
            reasons.append("NONBINARY_BOUNDARY_PAYOUT")
        if _normalize_desc_for_parity(a.market) != _normalize_desc_for_parity(b.market):
            reasons.append("DESCRIPTION_RULE_MISMATCH")
        def _strike_scope_sig(mk: CanonicalBinaryMarket) -> Tuple[str, ...]:
            blob_sc = re.sub(r"https?://\S+", " ", f"{mk.question} {mk.group_item_title} {mk.event_title} {mk.description}").lower()
            sc_toks: Set[str] = set()
            for sc_pat, sc_tag in (
                (r"\b(?:1m|1-minute)\b", "TF_1M"),
                (r"\b(?:5m|5-minute)\b", "TF_5M"),
                (r"\b(?:15m|15-minute)\b", "TF_15M"),
                (r"\b30m\b", "TF_30M"),
                (r"\b(?:1h|1-hour|hourly)\b", "TF_1H"),
                (r"\b4h\b", "TF_4H"),
                (r"\bdaily\b", "SCOPE_DAILY"),
                (r"\bweekly\b", "SCOPE_WEEKLY"),
                (r"\bmonthly\b", "SCOPE_MONTHLY"),
                (r"\bspot\b", "SCOPE_SPOT"),
                (r"\b(?:futures|front-month)\b", "SCOPE_FUTURES"),
                (r"\bintraday\b", "SCOPE_INTRADAY"),
                (r"\b(?:one|1)\s+day\s+after\s+launch\b", "SCOPE_1D_AFTER_LAUNCH"),
            ):
                if re.search(sc_pat, blob_sc, re.I):
                    sc_toks.add(sc_tag)
            return tuple(sorted(sc_toks))
        if _strike_scope_sig(a.market) != _strike_scope_sig(b.market):
            reasons.append("STRIKE_TIMEFRAME_OR_SCOPE_MISMATCH")
        if not touch_close_mis and a.obs_mode in {"TOUCH_ANYTIME", "TOUCH_DOWN_ANYTIME"}:
            # For `a => b` (`implier => implied`), require `[s_a, e_a] <= [s_b, e_b]` (`s_b <= s_a`, `e_b >= e_a`)
            if a.market.start_ts is None or b.market.start_ts is None or float(b.market.start_ts) > float(a.market.start_ts) + 1e-6:
                reasons.append("TOUCH_START_WINDOW_VIOLATION")
            if (a.market.end_ts is None) != (b.market.end_ts is None) or (
                a.market.end_ts is not None
                and b.market.end_ts is not None
                and float(b.market.end_ts) < float(a.market.end_ts) - 1e-6
            ):
                reasons.append("TOUCH_END_WINDOW_VIOLATION")

        return reasons, touch_close_mis, oracle_mis

    for (asset_key, _day_bkt), group in by_asset_day.items():
        if len(group) < 2:
            continue

        up_list = sorted([c for c in group if c.comparator in {"GTE", "GT"}], key=lambda x: (x.strike_low, 0 if x.comparator == "GTE" else 1))
        dn_list = sorted([c for c in group if c.comparator in {"LTE", "LT"}], key=lambda x: (x.strike_low, 0 if x.comparator == "LT" else 1))
        rg_list = sorted([c for c in group if c.comparator == "RANGE" and c.strike_high is not None], key=lambda x: x.strike_low)

        # F.1: Upward Strike Dominance (`c_hi => c_lo` -> `NO(c_hi) + YES(c_lo)`)
        n_up = len(up_list)
        up_pairs: List[Tuple[int, int]] = [(i, i + 1) for i in range(n_up - 1)]
        if n_up <= 14:
            for i in range(n_up):
                for j in range(i + 2, n_up):
                    up_pairs.append((i, j))
        for i, j in dict.fromkeys(up_pairs):
            c_lo, c_hi = up_list[i], up_list[j]
            if c_lo.market.market_id == c_hi.market.market_id:
                continue
            # Check strict dominance: `K_hi > K_lo` OR (`K_hi == K_lo` and `c_hi=GT` and `c_lo=GTE`)
            if c_hi.strike_low == c_lo.strike_low and not (c_hi.comparator == "GT" and c_lo.comparator == "GTE"):
                continue
            reasons, tc_mis, or_mis = _pair_rule_reasons(c_hi, c_lo)
            vp_hi_f = _wx_void_payouts(c_hi.market)
            vp_lo_f = _wx_void_payouts(c_lo.market)
            if vp_hi_f is None or vp_lo_f is None:
                reasons.append("STRIKE_VOID_RULE_UNSAFE")
            else:
                if vp_hi_f[1] + vp_lo_f[0] < 1.0 - 1e-9:
                    if c_hi.market.cancel_rule_tag == "50_50" and c_lo.market.cancel_rule_tag == "NEGRISK_NO":
                        reasons.append("ASYMMETRIC_VOID_SETTLEMENT_5050_VS_NEGRISK_NO")
                    else:
                        reasons.append("VOID_SETTLEMENT_SUM_BELOW_ONE")
                if not _wx_all_same_atomic_void_group([c_hi.market, c_lo.market]) and (
                    vp_hi_f[1] < 1.0 - 1e-9 or vp_lo_f[0] < 1.0 - 1e-9
                ):
                    reasons.append("INDEPENDENT_VOID_SETTLEMENT_BELOW_ONE")
            for r in reasons:
                _bump(r.split(":")[0])

            legs = [
                _build_leg_with_optional_inventory(c_hi.market.no_token_id, c_hi.market.market_id, f"NO[{asset_key} {c_hi.comparator} {c_hi.strike_low:g}]", holdings),
                _build_leg_with_optional_inventory(c_lo.market.yes_token_id, c_lo.market.market_id, f"YES[{asset_key} {c_lo.comparator} {c_lo.strike_low:g}]", holdings),
            ]
            if not reasons and (j - i) > 1:
                l1 = _quick_l1_buy_cost_sum([(legs[0].instrument_id, c_hi.market), (legs[1].instrument_id, c_lo.market)], books)
                if l1 is None or l1 > 1.0 + DORMANT_NEAR_MISS_MAX_DEFICIT_PER_UNIT:
                    continue

            states = StateSpaceBuilder.two_market_logical_states(
                c_hi.market.yes_token_id,
                c_hi.market.no_token_id,
                c_lo.market.yes_token_id,
                c_lo.market.no_token_id,
                relation="A_IMPLIES_B" if not reasons else "UNCONSTRAINED",
                cancel_rule_a=c_hi.market.cancel_rule_tag,
                cancel_rule_b=c_lo.market.cancel_rule_tag,
                touch_vs_close_mismatch=tc_mis,
                oracle_mismatch=or_mis,
            )
            rule_ok = len(reasons) == 0
            results.append(
                _finalize_detected_opportunity(
                    ver,
                    books,
                    holdings,
                    candidate_id=_make_candidate_id("F", "STRIKE_UP_DOM", [c_hi.market.market_id, c_lo.market.market_id]),
                    family="FAMILY_F_PRICE_STRIKE_LADDER",
                    sub_type="UPWARD_STRIKE_DOMINANCE",
                    relationship_type="A_IMPLIES_B",
                    edge_proof_status="VERIFIED_MATHEMATICAL" if rule_ok else "RULE_MISMATCH_REJECTED",
                    markets=[c_hi.market, c_lo.market],
                    legs=legs,
                    states=states,
                    title_summary=f"[STRIKE_UP] {asset_key} {c_hi.comparator} {c_hi.strike_low:g} => {c_lo.comparator} {c_lo.strike_low:g}",
                    rule_verified=rule_ok,
                    rule_compatibility_notes=[f"oracle={c_hi.oracle_feed}", f"obs={c_hi.obs_mode}", f"metric={c_hi.metric_kind}"],
                    divergence_or_rejection_reasons=reasons,
                )
            )

        # F.2: Downward Strike Dominance (`c_lo <= K_lo => c_hi <= K_hi` -> `NO(c_lo) + YES(c_hi)`)
        n_dn = len(dn_list)
        for i in range(n_dn - 1):
            c_lo, c_hi = dn_list[i], dn_list[i + 1]
            if c_lo.market.market_id == c_hi.market.market_id:
                continue
            if c_lo.strike_low == c_hi.strike_low and not (c_lo.comparator == "LT" and c_hi.comparator == "LTE"):
                continue
            reasons, tc_mis, or_mis = _pair_rule_reasons(c_lo, c_hi)
            vp_lo_f2 = _wx_void_payouts(c_lo.market)
            vp_hi_f2 = _wx_void_payouts(c_hi.market)
            if vp_lo_f2 is None or vp_hi_f2 is None:
                reasons.append("STRIKE_VOID_RULE_UNSAFE")
            else:
                if vp_lo_f2[1] + vp_hi_f2[0] < 1.0 - 1e-9:
                    if c_lo.market.cancel_rule_tag == "50_50" and c_hi.market.cancel_rule_tag == "NEGRISK_NO":
                        reasons.append("ASYMMETRIC_VOID_SETTLEMENT_5050_VS_NEGRISK_NO")
                    else:
                        reasons.append("VOID_SETTLEMENT_SUM_BELOW_ONE")
                if not _wx_all_same_atomic_void_group([c_lo.market, c_hi.market]) and (
                    vp_lo_f2[1] < 1.0 - 1e-9 or vp_hi_f2[0] < 1.0 - 1e-9
                ):
                    reasons.append("INDEPENDENT_VOID_SETTLEMENT_BELOW_ONE")
            for r in reasons:
                _bump(r.split(":")[0])
            legs = [
                _build_leg_with_optional_inventory(c_lo.market.no_token_id, c_lo.market.market_id, f"NO[{asset_key} {c_lo.comparator} {c_lo.strike_low:g}]", holdings),
                _build_leg_with_optional_inventory(c_hi.market.yes_token_id, c_hi.market.market_id, f"YES[{asset_key} {c_hi.comparator} {c_hi.strike_low:g}]", holdings),
            ]
            states = StateSpaceBuilder.two_market_logical_states(
                c_lo.market.yes_token_id,
                c_lo.market.no_token_id,
                c_hi.market.yes_token_id,
                c_hi.market.no_token_id,
                relation="A_IMPLIES_B" if not reasons else "UNCONSTRAINED",
                cancel_rule_a=c_lo.market.cancel_rule_tag,
                cancel_rule_b=c_hi.market.cancel_rule_tag,
                touch_vs_close_mismatch=tc_mis,
                oracle_mismatch=or_mis,
            )
            rule_ok = len(reasons) == 0
            results.append(
                _finalize_detected_opportunity(
                    ver,
                    books,
                    holdings,
                    candidate_id=_make_candidate_id("F", "STRIKE_DN_DOM", [c_lo.market.market_id, c_hi.market.market_id]),
                    family="FAMILY_F_PRICE_STRIKE_LADDER",
                    sub_type="DOWNWARD_STRIKE_DOMINANCE",
                    relationship_type="A_IMPLIES_B",
                    edge_proof_status="VERIFIED_MATHEMATICAL" if rule_ok else "RULE_MISMATCH_REJECTED",
                    markets=[c_lo.market, c_hi.market],
                    legs=legs,
                    states=states,
                    title_summary=f"[STRIKE_DN] {asset_key} {c_lo.comparator} {c_lo.strike_low:g} => {c_hi.comparator} {c_hi.strike_low:g}",
                    rule_verified=rule_ok,
                    rule_compatibility_notes=[f"oracle={c_lo.oracle_feed}", f"obs={c_lo.obs_mode}"],
                    divergence_or_rejection_reasons=reasons,
                )
            )

        # F.3: Disjoint Tails (`>= K_hi` perp `<= K_lo` -> `NO_hi + NO_lo`, strictly blocking `TOUCH` double-hit traps!)
        for c_up in up_list[:6]:
            for c_dn in dn_list[:6]:
                if c_up.market.market_id == c_dn.market.market_id:
                    continue
                if c_up.strike_low < c_dn.strike_low:
                    continue
                if c_up.strike_low == c_dn.strike_low and c_up.comparator == "GTE" and c_dn.comparator == "LTE":
                    continue
                reasons, tc_mis, or_mis = _pair_rule_reasons(c_up, c_dn)
                vp_up_f3 = _wx_void_payouts(c_up.market)
                vp_dn_f3 = _wx_void_payouts(c_dn.market)
                if vp_up_f3 is None or vp_dn_f3 is None:
                    reasons.append("STRIKE_VOID_RULE_UNSAFE")
                else:
                    if vp_up_f3[1] + vp_dn_f3[1] < 1.0 - 1e-9:
                        reasons.append("VOID_SETTLEMENT_SUM_BELOW_ONE")
                    if not _wx_all_same_atomic_void_group([c_up.market, c_dn.market]) and (
                        vp_up_f3[1] < 1.0 - 1e-9 or vp_dn_f3[1] < 1.0 - 1e-9
                    ):
                        reasons.append("INDEPENDENT_VOID_SETTLEMENT_BELOW_ONE")
                if "TOUCH" in c_up.obs_mode or "TOUCH" in c_dn.obs_mode:
                    reasons.append("TOUCH_ANYTIME_BOTH_TAILS_POSSIBLE")
                    tc_mis = True
                for r in reasons:
                    _bump(r.split(":")[0])
                legs = [
                    _build_leg_with_optional_inventory(c_up.market.no_token_id, c_up.market.market_id, f"NO[{asset_key}>={c_up.strike_low:g}]", holdings),
                    _build_leg_with_optional_inventory(c_dn.market.no_token_id, c_dn.market.market_id, f"NO[{asset_key}<={c_dn.strike_low:g}]", holdings),
                ]
                states = StateSpaceBuilder.two_market_logical_states(
                    c_up.market.yes_token_id,
                    c_up.market.no_token_id,
                    c_dn.market.yes_token_id,
                    c_dn.market.no_token_id,
                    relation="MUTUAL_EXCLUSION" if not reasons else "UNCONSTRAINED",
                    cancel_rule_a=c_up.market.cancel_rule_tag,
                    cancel_rule_b=c_dn.market.cancel_rule_tag,
                    touch_vs_close_mismatch=tc_mis,
                    oracle_mismatch=or_mis,
                )
                rule_ok = len(reasons) == 0
                results.append(
                    _finalize_detected_opportunity(
                        ver,
                        books,
                        holdings,
                        candidate_id=_make_candidate_id("F", "DISJOINT_TAILS", [c_up.market.market_id, c_dn.market.market_id]),
                        family="FAMILY_F_PRICE_STRIKE_LADDER",
                        sub_type="DISJOINT_STRIKE_TAILS",
                        relationship_type="MUTUAL_EXCLUSION",
                        edge_proof_status="VERIFIED_MATHEMATICAL" if rule_ok else "RULE_MISMATCH_REJECTED",
                        markets=[c_up.market, c_dn.market],
                        legs=legs,
                        states=states,
                        title_summary=f"[DISJOINT_TAILS] NO({asset_key}>={c_up.strike_low:g}) + NO({asset_key}<={c_dn.strike_low:g})",
                        rule_verified=rule_ok,
                        rule_compatibility_notes=[f"oracle={c_up.oracle_feed}", f"obs={c_up.obs_mode}"],
                        divergence_or_rejection_reasons=reasons,
                    )
                )

        # F.4: 3-Leg Interval Cover (`[K1, K2)` + `>= K2` <=> `>= K1`)
        if rg_list and len(up_list) >= 2:
            up_by_strike: Dict[float, ParsedStrikeContract] = {u.strike_low: u for u in up_list}
            for c_rg in rg_list:
                assert c_rg.strike_high is not None
                c_base = up_by_strike.get(c_rg.strike_low)
                # Find tail contract matching `strike_high` OR closest upward strike `>= strike_high` (to catch `$99k` vs `$100k` gaps!)
                c_tail = up_by_strike.get(c_rg.strike_high)
                if c_tail is None:
                    higher_tails = [u for u in up_list if c_rg.strike_high < u.strike_low <= c_rg.strike_high * 1.05]
                    if higher_tails:
                        c_tail = higher_tails[0]
                if c_base is None or c_tail is None:
                    continue
                if len({c_rg.market.market_id, c_base.market.market_id, c_tail.market.market_id}) < 3:
                    continue

                r12, _, _ = _pair_rule_reasons(c_rg, c_base)
                r13, _, _ = _pair_rule_reasons(c_rg, c_tail)
                base_reasons = list(dict.fromkeys(r12 + r13))
                if any(_wx_void_payouts(c.market) is None for c in (c_rg, c_base, c_tail)):
                    base_reasons.append("STRIKE_VOID_RULE_UNSAFE")
                if any("TOUCH" in c.obs_mode for c in (c_rg, c_base, c_tail)):
                    base_reasons.append("TOUCH_MODE_BREAKS_INTERVAL_PARTITION")

                # Exact sample-point state space over `R+`
                cover_states = _build_strike_sample_states([c_rg, c_tail, c_base])

                # Direction A (Long Cover): `YES([K1, K2)) + YES(>= K2) + NO(>= K1)` (target min payout = $1.00)
                reasons_long = list(base_reasons)
                if c_tail.strike_low > c_rg.strike_high:
                    reasons_long.append(f"INTERVAL_GAP_BETWEEN_RANGE_AND_TAIL:{c_rg.strike_high:g}_to_{c_tail.strike_low:g}")
                elif c_tail.strike_low == c_rg.strike_high and (not c_rg.upper_inclusive) and c_tail.comparator == "GT":
                    reasons_long.append(f"BOUNDARY_POINT_MISSING_AT_K2:{c_rg.strike_high:g}")
                if (not c_rg.lower_inclusive) and c_base.comparator == "GTE":
                    reasons_long.append(f"LOWER_BOUNDARY_MISSING_AT_K1:{c_rg.strike_low:g}")

                for r in reasons_long:
                    _bump(r.split(":")[0])

                legs_long = [
                    _build_leg_with_optional_inventory(c_rg.market.yes_token_id, c_rg.market.market_id, f"YES[{c_rg.strike_low:g}-{c_rg.strike_high:g}]", holdings),
                    _build_leg_with_optional_inventory(c_tail.market.yes_token_id, c_tail.market.market_id, f"YES[>={c_tail.strike_low:g}]", holdings),
                    _build_leg_with_optional_inventory(c_base.market.no_token_id, c_base.market.market_id, f"NO[>={c_base.strike_low:g}]", holdings),
                ]
                results.append(
                    _finalize_detected_opportunity(
                        ver,
                        books,
                        holdings,
                        candidate_id=_make_candidate_id("F", "INTERVAL_COVER_LONG", [c_rg.market.market_id, c_tail.market.market_id, c_base.market.market_id]),
                        family="FAMILY_F_PRICE_STRIKE_LADDER",
                        sub_type="INTERVAL_COVER_LONG",
                        relationship_type="PARTITION_EQUIVALENCE",
                        edge_proof_status="VERIFIED_MATHEMATICAL" if not reasons_long else "RULE_MISMATCH_REJECTED",
                        markets=[c_rg.market, c_tail.market, c_base.market],
                        legs=legs_long,
                        states=cover_states,
                        title_summary=f"[INTERVAL_COVER_LONG] {asset_key} [{c_rg.strike_low:g},{c_rg.strike_high:g}) + >={c_tail.strike_low:g} vs >={c_base.strike_low:g}",
                        rule_verified=len(reasons_long) == 0,
                        rule_compatibility_notes=[f"oracle={c_rg.oracle_feed}", f"obs={c_rg.obs_mode}"],
                        divergence_or_rejection_reasons=reasons_long,
                    )
                )

                # Direction B (Short Cover): `NO([K1, K2)) + NO(>= K2) + YES(>= K1)` (target min payout = $2.00 when disjoint!)
                reasons_short = list(base_reasons)
                if c_tail.strike_low == c_rg.strike_high and c_rg.upper_inclusive and c_tail.comparator == "GTE":
                    reasons_short.append(f"ENDPOINT_OVERLAP_DOUBLE_YES_AT_K2:{c_rg.strike_high:g}")
                for r in reasons_short:
                    _bump(r.split(":")[0])

                legs_short = [
                    _build_leg_with_optional_inventory(c_rg.market.no_token_id, c_rg.market.market_id, f"NO[{c_rg.strike_low:g}-{c_rg.strike_high:g}]", holdings),
                    _build_leg_with_optional_inventory(c_tail.market.no_token_id, c_tail.market.market_id, f"NO[>={c_tail.strike_low:g}]", holdings),
                    _build_leg_with_optional_inventory(c_base.market.yes_token_id, c_base.market.market_id, f"YES[>={c_base.strike_low:g}]", holdings),
                ]
                results.append(
                    _finalize_detected_opportunity(
                        ver,
                        books,
                        holdings,
                        candidate_id=_make_candidate_id("F", "INTERVAL_COVER_SHORT", [c_rg.market.market_id, c_tail.market.market_id, c_base.market.market_id]),
                        family="FAMILY_F_PRICE_STRIKE_LADDER",
                        sub_type="INTERVAL_COVER_SHORT",
                        relationship_type="PARTITION_EQUIVALENCE",
                        edge_proof_status="VERIFIED_MATHEMATICAL" if not reasons_short else "RULE_MISMATCH_REJECTED",
                        markets=[c_rg.market, c_tail.market, c_base.market],
                        legs=legs_short,
                        states=cover_states,
                        title_summary=f"[INTERVAL_COVER_SHORT] {asset_key} NO([{c_rg.strike_low:g},{c_rg.strike_high:g})) + NO(>={c_tail.strike_low:g}) + YES(>={c_base.strike_low:g})",
                        rule_verified=len(reasons_short) == 0,
                        rule_compatibility_notes=[f"oracle={c_rg.oracle_feed}", f"obs={c_rg.obs_mode}"],
                        divergence_or_rejection_reasons=reasons_short,
                    )
                )

    return _rank_and_cap_opportunities(results, max_candidates), rejection_counts



# ---------------------------------------------------------------------------
# 7. FAMILY G — Sports Outcome Structure (`1X2`, `DC`, `DNB`, Spreads, Totals, Advancement)
# ---------------------------------------------------------------------------

_SOCCER_HINTS_RE = re.compile(
    r"\b(?:soccer|premier\s+league|epl|la\s*liga|bundesliga|serie\s+a|ligue\s+1|champions\s+league|ucl|"
    r"europa\s+league|conference\s+league|eredivisie|liga\s+mx|primeira\s+liga|libertadores|"
    r"mls|copa|world\s+cup|fa\s+cup|efl\s+cup|carabao\s+cup|90\s+minutes|stoppage\s+time|injury\s+time|"
    r"end\s+in\s+a\s+draw|draw\s+no\s+bet|double\s+chance|fc\b|cf\b|afc\b|sc\b|united\b)\b",
    re.IGNORECASE,
)
_SPORT_LEAGUE_RES: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("NBA_BASKETBALL", re.compile(r"\b(?:nba|wnba|ncaab|basketball|euroleague)\b", re.I)),
    ("NFL_FOOTBALL", re.compile(r"\b(?:nfl|cfb|college\s+football|super\s+bowl|afc\s+championship|nfc\s+championship)\b", re.I)),
    ("NHL_HOCKEY", re.compile(r"\b(?:nhl|stanley\s+cup|ice\s+hockey)\b", re.I)),
    ("MLB_BASEBALL", re.compile(r"\b(?:mlb|world\s+series|baseball)\b", re.I)),
    ("TENNIS", re.compile(r"\b(?:atp|wta|wimbledon|us\s+open\s+tennis|roland\s+garros|australian\s+open|tennis)\b", re.I)),
    ("COMBAT", re.compile(r"\b(?:ufc|mma|bellator|boxing)\b", re.I)),
    ("ESPORTS", re.compile(r"\b(?:cs2|counter-strike|valorant|league\s+of\s+legends|dota\s*2|esports)\b", re.I)),
    ("SOCCER", _SOCCER_HINTS_RE),
)

_VS_FIXTURE_RE = re.compile(
    r"^(?:will\s+)?(?P<t1>[A-Za-z0-9.\-'\s]{2,40}?)\s+(?:vs\.?|v\.?|@)\s+(?P<t2>[A-Za-z0-9.\-'\s]{2,40}?)(?:\s*[:\-–?]|$|\s+end\s+in|\s+on\s+20\d{2})",
    re.IGNORECASE,
)
_TEAM_WIN_MATCH_RE = re.compile(
    r"^will\s+(?P<team>[A-Za-z0-9.\-'\s]{2,40}?)\s+(?:win|beat|defeat)(?:\s+on\s+20\d{2}-\d{2}-\d{2})?\s*\??$",
    re.IGNORECASE,
)
_DRAW_MATCH_RE = re.compile(
    r"(?:\bend\s+in\s+a\s+draw\b|^draw\b|\bdraw\s*\(|"
    r"\bdraw\s+at\s+(?:half(?:time)?|ht|90|full\s*time|regulation)\b|"
    r"\b(?:half(?:time)?|1st\s+half|first\s+half|ht|full\s*time|regulation)\s+draw\b|"
    r"[:\-–]\s*draw\s*\??$)",
    re.IGNORECASE,
)
_DOUBLE_CHANCE_RE = re.compile(
    r"(?:(?P<t1>[A-Za-z0-9.\-'\s]{2,35}?)\s+or\s+draw\b|draw\s+or\s+(?P<t2>[A-Za-z0-9.\-'\s]{2,35}?)\b|"
    r"(?P<ta>[A-Za-z0-9.\-'\s]{2,30}?)\s+or\s+(?P<tb>[A-Za-z0-9.\-'\s]{2,30}?)\s+to\s+win\b|\bdouble\s+chance\b)",
    re.IGNORECASE,
)
_ADVANCE_QUALIFY_RE = re.compile(
    r"\b(?:advance\s+to|qualify\s+for|to\s+advance|to\s+qualify|lift\s+the\s+trophy)\b",
    re.IGNORECASE,
)
_SPREAD_PARSE_RE = re.compile(
    r"(?:spread\s*:\s*)?(?P<team>[A-Za-z0-9.\-'\s]{2,36}?)\s*\(?(?P<sign>[+\-])(?P<pts>\d+(?:\.\d+)?)\)?",
    re.IGNORECASE,
)
_TOTAL_OU_RE = re.compile(
    r"(?:\bo/u\b|\bover/under\b|\btotal\s+(?:points|goals|runs|games|maps)\b)\s*:?\s*(?P<line>\d+(?:\.\d+)?)",
    re.IGNORECASE,
)
_SUBPERIOD_SPORTS_RE = re.compile(
    r"(?:\b1st\s+half\b|\bfirst\s+half\b|\b2nd\s+half\b|\bsecond\s+half\b|(?:^|[\s_])(?:1h|2h|h1|h2)(?:$|[\s_:])|"
    r"\b(?:1st|2nd|3rd|4th|first|second|third|fourth)\s+quarter\b|(?:^|[\s_])(?:[1-4]q|q[1-4])(?:$|[\s_:])|"
    r"\b(?:1st|2nd|3rd)\s+period\b|(?:^|[\s_])p[1-3](?:$|[\s_:])|"
    r"\b1st\s+five\s+innings\b|\bfirst\s+5\s+innings\b|(?:^|[\s_])f5(?:$|[\s_:])|"
    r"\b(?:map|set|game|inning|round)\s+[1-9]\b|\b1st\s+set\b)",
    re.IGNORECASE,
)
_PLAYER_OR_TEAM_PROP_TYPES = frozenset(
    {
        "points", "rebounds", "assists", "threes", "three_pointers", "blocks", "steals", "turnovers",
        "pra", "pts_rebs_asts", "pts_rebs", "pts_asts", "rebs_asts", "double_double", "triple_double",
        "passing_yards", "rushing_yards", "receiving_yards", "pass_tds", "anytime_td", "touchdowns",
        "completions", "interceptions", "receptions", "sacks", "kicking_points",
        "strikeouts", "hits", "home_runs", "rbis", "total_bases", "earned_runs", "outs",
        "shots_on_goal", "saves", "goals", "player_points", "aces", "double_faults", "kills", "headshots",
        "team_totals", "home_totals", "away_totals",
    }
)
_REGULATION_90M_RE = re.compile(
    r"\b(?:90\s+minutes|regulation\s+time|regular\s+time\s+only|excludes?\s+extra\s+time|"
    r"extra\s+time\s+and\s+penalt(?:y|ies)\s+do\s+not\s+count)\b",
    re.IGNORECASE,
)
_INCL_OT_RE = re.compile(
    r"\b(?:including\s+overtime|includes?\s+overtime|incl\.?\s+ot|extra\s+time\s+and\s+penalt|"
    r"shootout\s+included|overtime\s+counts)\b",
    re.IGNORECASE,
)
_TENNIS_RETIREMENT_ADV_RE = re.compile(
    r"\b(?:player\s+who\s+advances|advances\s+to\s+the\s+next\s+round\s+resolves\s+to\s+yes|"
    r"walkover.*resolves\s+50-50.*retirement.*advances)\b",
    re.IGNORECASE,
)
_TENNIS_RETIREMENT_VOID_RE = re.compile(
    r"\b(?:if\s+a\s+player\s+retires.*50-50|retirement.*void|must\s+complete\s+all\s+sets)\b",
    re.IGNORECASE,
)
_TWO_LEGGED_AGG_RE = re.compile(r"\b(?:aggregate\s+score|two-legged|1st\s+leg|2nd\s+leg)\b", re.IGNORECASE)
_DOUBLE_ELIM_RE = re.compile(r"\b(?:upper\s+bracket|lower\s+bracket|grand\s+final\s+reset|double\s+elimination)\b", re.IGNORECASE)

_TOURNAMENT_CHAMP_RE = re.compile(
    r"^will\s+(?:the\s+)?(?P<team>[A-Za-z0-9.\-'\s]{2,36}?)\s+win\s+(?:the\s+)?(?P<yr>20\d{2}(?:[-–]\d{2,4})?\s+)?(?P<comp>nba\s+finals|nba\s+championship|super\s+bowl|stanley\s+cup|world\s+series|uefa\s+champions\s+league|fifa\s+world\s+cup)\s*\??$",
    re.IGNORECASE,
)
_TOURNAMENT_SEMI_CONF_RE = re.compile(
    r"^will\s+(?:the\s+)?(?P<team>[A-Za-z0-9.\-'\s]{2,36}?)\s+(?:win\s+the\s+(?P<yr1>20\d{2}(?:[-–]\d{2,4})?\s+)?(?P<conf>(?:eastern|western|afc|nfc|american\s+league|national\s+league)\s+(?:conference|pennant))|reach\s+the\s+(?P<yr2>20\d{2}(?:[-–]\d{2,4})?\s+)?(?P<final_comp>nba\s+finals|super\s+bowl|stanley\s+cup\s+final|world\s+series|uefa\s+champions\s+league\s+final|fifa\s+world\s+cup\s+final))\s*\??$",
    re.IGNORECASE,
)


def _norm_team(raw: str) -> str:
    s = str(raw or "").lower()
    s = re.sub(
        r"\s+(?:double\s+chance|draw\s+no\s+bet|cup\s+tie|more\s+markets|spreads?|totals?|moneyline|over\s*under|o/u.*|1st\s+half|2nd\s+half)\s*$",
        "",
        s,
    )
    s = re.sub(r"\b(?:the|fc|cf|afc|sc)\b", " ", s)
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    return " ".join(s.split())


@dataclass(frozen=True)
class ParsedSportsContract:
    market: CanonicalBinaryMarket
    sport_league: str
    fixture_key: str
    teams: Tuple[str, ...]
    market_kind: str
    # Token & outcome semantics:
    primary_team: str
    secondary_team: str
    line_value: Optional[float]
    period_scope: str  # "REGULATION_90M" | "FULL_MATCH_INCL_OT" | "SUBPERIOD" | "TOURNAMENT" | "UNSPECIFIED_PERIOD"
    void_policy: str   # "50_50" | "NEGRISK_NO" | "DNB_DRAW_50_50" | "TENNIS_RET_ADVANCE" | "TENNIS_RET_VOID"
    has_two_legged_or_double_elim_risk: bool
    tournament_key: str = ""
    tournament_stage: str = ""  # "CHAMPION" | "CONF_OR_REACH_FINAL"


def parse_sports_contract(m: CanonicalBinaryMarket) -> Optional[ParsedSportsContract]:
    """Parses binary and 2-way (`[TeamA, TeamB]`, `[Over, Under]`) sports contracts across all leagues."""
    if m.closed_or_archived or not m.yes_token_id or not m.no_token_id:
        return None
    if m.is_placeholder_outcome or m.is_other_outcome or m.is_d001_disputed_quarantined():
        return None

    tag_blob = " ".join(m.tags)
    full_blob = f"{tag_blob} {m.event_slug} {m.event_title} {m.question}"
    sport_league = ""
    for lg, pat in _SPORT_LEAGUE_RES:
        if pat.search(full_blob):
            sport_league = lg
            break
    if not sport_league and m.sports_market_type:
        sport_league = "OTHER_SPORTS"
    if not sport_league:
        return None

    desc_q = f"{m.question} {m.description}"
    q_early_l = m.question.lower()
    grp_early_l = m.group_item_title.lower()
    q_grp_early_l = f"{q_early_l} {grp_early_l}"

    # Determine period_scope (preserving exact subperiod tag so Map 2 vs Map 3 AND 1H vs Full-Game are caught!)
    m_subp = _SUBPERIOD_SPORTS_RE.search(f"{m.question} {m.group_item_title} {m.sports_market_type}")
    if m_subp:
        sub_tok = re.sub(r"\s+", "_", m_subp.group(0).strip().upper())
        period_scope = f"SUBPERIOD:{sub_tok}"
    elif _ADVANCE_QUALIFY_RE.search(m.question):
        period_scope = "FULL_MATCH_INCL_OT"
    elif _REGULATION_90M_RE.search(desc_q):
        period_scope = "REGULATION_90M"
    elif _INCL_OT_RE.search(desc_q):
        period_scope = "FULL_MATCH_INCL_OT"
    elif sport_league == "SOCCER" and (
        "draw" in full_blob.lower()
        or "draw" in desc_q.lower()
        or "double chance" in q_grp_early_l
        or "three-way" in full_blob.lower()
        or "3-way" in full_blob.lower()
        or m.sports_market_type in {"both_teams_to_score", "double_chance", "soccer_3way"}
        or m.neg_risk
    ):
        period_scope = "REGULATION_90M"
    elif sport_league in {"NBA_BASKETBALL", "MLB_BASEBALL", "TENNIS"} and m.sports_market_type in {"moneyline", "spreads", "totals"}:
        period_scope = "FULL_MATCH_INCL_OT"
    else:
        period_scope = "UNSPECIFIED_PERIOD"

    # Determine void / retirement policy
    if "draw no bet" in q_early_l or "dnb" in grp_early_l:
        void_policy = "DNB_DRAW_50_50"
    elif sport_league == "TENNIS" and ("retire" in desc_q.lower() or "walkover" in desc_q.lower() or "advances" in desc_q.lower() or "sets" in desc_q.lower()):
        if _TENNIS_RETIREMENT_VOID_RE.search(desc_q):
            void_policy = "TENNIS_RET_VOID"
        elif _TENNIS_RETIREMENT_ADV_RE.search(desc_q):
            void_policy = "TENNIS_RET_ADVANCE"
        else:
            void_policy = m.cancel_rule_tag
    else:
        void_policy = m.cancel_rule_tag

    two_leg_or_de = bool(_TWO_LEGGED_AGG_RE.search(desc_q) or _DOUBLE_ELIM_RE.search(desc_q))

    # Check Tournament Championship vs Reach-Final / Win-Conference
    if m.is_standard_yes_no and q_early_l.startswith("will ") and ("win " in q_early_l or "reach " in q_early_l):
        mc = _TOURNAMENT_CHAMP_RE.match(m.question.strip())
        if mc:
            tm = _norm_team(mc.group("team"))
            yr_m = _YEAR_RE.search(f"{m.question} {m.event_title} {m.end_date_iso}")
            yr = yr_m.group(1) if yr_m else "2026"
            comp_raw = mc.group("comp").lower()
            t_key = "NBA" if "nba" in comp_raw else ("NFL" if "super bowl" in comp_raw else ("NHL" if "stanley" in comp_raw else ("MLB" if "world series" in comp_raw else ("UCL" if "champions league" in comp_raw else "WC"))))
            return ParsedSportsContract(
                market=m,
                sport_league=sport_league,
                fixture_key=f"TOURN::{t_key}::{yr}",
                teams=(tm,),
                market_kind="TOURNAMENT_ADVANCEMENT",
                primary_team=tm,
                secondary_team="",
                line_value=None,
                period_scope="TOURNAMENT",
                void_policy=void_policy,
                has_two_legged_or_double_elim_risk=two_leg_or_de,
                tournament_key=f"{t_key}::{yr}",
                tournament_stage="CHAMPION",
            )

        msf = _TOURNAMENT_SEMI_CONF_RE.match(m.question.strip())
        if msf:
            tm = _norm_team(msf.group("team"))
            yr_m = _YEAR_RE.search(f"{m.question} {m.event_title} {m.end_date_iso}")
            yr = yr_m.group(1) if yr_m else "2026"
            c_blob = f"{sport_league} {msf.group('conf') or ''} {msf.group('final_comp') or ''} {m.event_title}".lower()
            t_key = "NBA" if "nba" in c_blob else ("NFL" if ("nfl" in c_blob or "afc" in c_blob or "nfc" in c_blob or "super bowl" in c_blob) else ("NHL" if ("nhl" in c_blob or "stanley" in c_blob) else ("MLB" if ("mlb" in c_blob or "league pennant" in c_blob or "world series" in c_blob) else ("UCL" if "champions league" in c_blob else "WC"))))
            return ParsedSportsContract(
                market=m,
                sport_league=sport_league,
                fixture_key=f"TOURN::{t_key}::{yr}",
                teams=(tm,),
                market_kind="TOURNAMENT_ADVANCEMENT",
                primary_team=tm,
                secondary_team="",
                line_value=None,
                period_scope="TOURNAMENT",
                void_policy=void_policy,
                has_two_legged_or_double_elim_risk=two_leg_or_de,
                tournament_key=f"{t_key}::{yr}",
                tournament_stage="CONF_OR_REACH_FINAL",
            )

    # Extract fixture teams `(t1, t2)` from `event_title` or `question`
    t1_norm, t2_norm = "", ""
    for src_txt in (m.event_title, m.question):
        parsed_pair = _extract_vs_team_pair(src_txt)
        if parsed_pair is not None:
            t1_norm, t2_norm = parsed_pair
            break
    if (not t1_norm or not t2_norm) and not m.is_standard_yes_no:
        o0_n, o1_n = _norm_team(m.outcome_0_label), _norm_team(m.outcome_1_label)
        if o0_n not in {"over", "under", "yes", "no"} and o1_n not in {"over", "under", "yes", "no"}:
            t1_norm, t2_norm = o0_n, o1_n

    if not t1_norm or not t2_norm or t1_norm == t2_norm:
        return None

    day_ref = int((m.start_ts or m.end_ts or 0.0) // 86400.0)
    pair_sorted = tuple(sorted((t1_norm, t2_norm)))
    fixture_key = f"{sport_league}::{pair_sorted[0]}__VS__{pair_sorted[1]}::{day_ref}"

    q_l = q_early_l
    grp_l = grp_early_l
    smt = m.sports_market_type

    # Reject individual player props / team totals so `"Jayson Tatum: Points O/U 39.5"` never mixes with match totals!
    if smt in _PLAYER_OR_TEAM_PROP_TYPES or any(
        smt.endswith(sfx) for sfx in ("_points", "_rebounds", "_assists", "_yards", "_tds", "_threes", "_kills", "team_totals")
    ):
        return None
    if ":" in m.question:
        q_prefix = m.question.split(":", 1)[0].strip().lower()
        if " vs" not in q_prefix and " v." not in q_prefix and " @ " not in q_prefix and q_prefix not in {"spread", "totals", "total", "over/under", "moneyline"}:
            # Prefix like `"Jayson Tatum: ..."` or `"Celtics Team Total: ..."` is a player/team prop, not full match!
            return None

    # 1. Match Totals (`Over / Under` — full-match or same-subperiod match total only, never player props!)
    o0_low = m.outcome_0_label.strip().lower()
    o1_low = m.outcome_1_label.strip().lower()
    has_ou_outcomes = (
        (o0_low.startswith("over") and o1_low.startswith("under"))
        or (o0_low.startswith("under") and o1_low.startswith("over"))
    )
    is_total_smt = (smt in {"totals", "total", ""} or smt.endswith("_totals")) and "team" not in smt
    mt_ou = _TOTAL_OU_RE.search(f"{m.question} {m.group_item_title}") if (
        is_total_smt and (smt in {"totals", "total"} or smt.endswith("_totals") or has_ou_outcomes or "o/u" in q_grp_early_l or "over/under" in q_grp_early_l or "total " in q_grp_early_l)
    ) else None
    if is_total_smt and (smt in {"totals", "total"} or smt.endswith("_totals") or mt_ou or has_ou_outcomes):
        ln = m.sports_line if m.sports_line is not None else (_sf(mt_ou.group("line"), float("nan")) if mt_ou else float("nan"))
        if math.isfinite(ln) and ln > 0:
            is_under_q_yes = bool(
                m.is_standard_yes_no
                and re.search(r"\bunder\s+\d+(?:\.\d+)?\b", f"{m.question} {m.group_item_title}", re.IGNORECASE)
                and not re.search(r"\b(?:o/u|over)\b", f"{m.question} {m.group_item_title}", re.IGNORECASE)
            )
            under_first = o0_low.startswith("under") or is_under_q_yes
            return ParsedSportsContract(
                market=m,
                sport_league=sport_league,
                fixture_key=fixture_key,
                teams=pair_sorted,
                market_kind="TOTAL_OU",
                primary_team="UNDER" if under_first else "OVER",
                secondary_team="OVER" if under_first else "UNDER",
                line_value=float(ln),
                period_scope=period_scope,
                void_policy=void_policy,
                has_two_legged_or_double_elim_risk=two_leg_or_de,
            )

    # 2. Spreads / Handicaps (`Team (+/-X.5)`)
    if smt in {"spreads", "spread", "handicap"} or "spread" in q_grp_early_l:
        msp = _SPREAD_PARSE_RE.search(f"{m.group_item_title} {m.question}")
        raw_tm = _norm_team(msp.group("team")) if msp else _norm_team(m.outcome_0_label)
        h_val = float("nan")
        if msp:
            sgn = -1.0 if msp.group("sign") == "-" else 1.0
            h_val = sgn * float(msp.group("pts"))
        elif m.sports_line is not None:
            h_val = float(m.sports_line)
        matched_tm = pair_sorted[0] if (raw_tm and (raw_tm in pair_sorted[0] or pair_sorted[0] in raw_tm)) else (
            pair_sorted[1] if (raw_tm and (raw_tm in pair_sorted[1] or pair_sorted[1] in raw_tm)) else ""
        )
        other_tm = pair_sorted[1] if matched_tm == pair_sorted[0] else pair_sorted[0]
        if matched_tm and math.isfinite(h_val):
            return ParsedSportsContract(
                market=m,
                sport_league=sport_league,
                fixture_key=fixture_key,
                teams=pair_sorted,
                market_kind="SPREAD",
                primary_team=matched_tm,
                secondary_team=other_tm,
                line_value=h_val,
                period_scope=period_scope,
                void_policy=void_policy,
                has_two_legged_or_double_elim_risk=two_leg_or_de,
            )

    # 3. Soccer Draw
    if m.is_standard_yes_no and "draw" in q_grp_early_l and _DRAW_MATCH_RE.search(f"{m.group_item_title} {m.question}") and "or draw" not in q_l and "draw or" not in q_l and "draw no bet" not in q_l:
        return ParsedSportsContract(
            market=m,
            sport_league=sport_league,
            fixture_key=fixture_key,
            teams=pair_sorted,
            market_kind="SOCCER_DRAW",
            primary_team="DRAW",
            secondary_team="",
            line_value=None,
            period_scope=period_scope,
            void_policy=void_policy,
            has_two_legged_or_double_elim_risk=two_leg_or_de,
        )

    # 4. Double Chance (`Team A or Draw`, `Team B or Draw`, `Team A or Team B`)
    mdc = _DOUBLE_CHANCE_RE.search(f"{m.group_item_title} {m.question}") if (
        m.is_standard_yes_no and ("draw" in q_grp_early_l or "double chance" in q_grp_early_l or "to win" in q_grp_early_l)
    ) else None
    if m.is_standard_yes_no and mdc:
        dc_raw = _norm_team(mdc.group("t1") or mdc.group("t2") or "")
        if dc_raw:
            matched_tm = pair_sorted[0] if (dc_raw in pair_sorted[0] or pair_sorted[0] in dc_raw) else (
                pair_sorted[1] if (dc_raw in pair_sorted[1] or pair_sorted[1] in dc_raw) else ""
            )
            if matched_tm:
                return ParsedSportsContract(
                    market=m,
                    sport_league=sport_league,
                    fixture_key=fixture_key,
                    teams=pair_sorted,
                    market_kind="DOUBLE_CHANCE_TEAM_DRAW",
                    primary_team=matched_tm,
                    secondary_team="DRAW",
                    line_value=None,
                    period_scope=period_scope,
                    void_policy=void_policy,
                    has_two_legged_or_double_elim_risk=two_leg_or_de,
                )
        elif mdc.group("ta") and mdc.group("tb"):
            return ParsedSportsContract(
                market=m,
                sport_league=sport_league,
                fixture_key=fixture_key,
                teams=pair_sorted,
                market_kind="DOUBLE_CHANCE_EITHER_TEAM",
                primary_team=pair_sorted[0],
                secondary_team=pair_sorted[1],
                line_value=None,
                period_scope=period_scope,
                void_policy=void_policy,
                has_two_legged_or_double_elim_risk=two_leg_or_de,
            )

    # 5. Qualification / To Advance (`incl. extra time & penalties`)
    if m.is_standard_yes_no and _ADVANCE_QUALIFY_RE.search(m.question):
        for tm_cand in pair_sorted:
            if tm_cand in _norm_team(m.question):
                return ParsedSportsContract(
                    market=m,
                    sport_league=sport_league,
                    fixture_key=fixture_key,
                    teams=pair_sorted,
                    market_kind="TO_ADVANCE",
                    primary_team=tm_cand,
                    secondary_team=pair_sorted[1] if tm_cand == pair_sorted[0] else pair_sorted[0],
                    line_value=None,
                    period_scope="FULL_MATCH_INCL_OT",
                    void_policy=void_policy,
                    has_two_legged_or_double_elim_risk=two_leg_or_de,
                )

    # 6. Moneyline (`[Team0, Team1]` 2-way OR `Will Team X win?` Yes/No leg)
    if not m.is_standard_yes_no:
        o0_n, o1_n = _norm_team(m.outcome_0_label), _norm_team(m.outcome_1_label)
        t0 = pair_sorted[0] if (o0_n in pair_sorted[0] or pair_sorted[0] in o0_n) else (pair_sorted[1] if (o0_n in pair_sorted[1] or pair_sorted[1] in o0_n) else "")
        t1 = pair_sorted[1] if t0 == pair_sorted[0] else (pair_sorted[0] if t0 == pair_sorted[1] else "")
        if t0 and t1:
            return ParsedSportsContract(
                market=m,
                sport_league=sport_league,
                fixture_key=fixture_key,
                teams=pair_sorted,
                market_kind="TWO_WAY_MONEYLINE",
                primary_team=t0,
                secondary_team=t1,
                line_value=None,
                period_scope=period_scope,
                void_policy=void_policy,
                has_two_legged_or_double_elim_risk=two_leg_or_de,
            )
    else:
        mw = _TEAM_WIN_MATCH_RE.match(m.question.strip())
        probe_tm = _norm_team(mw.group("team")) if mw else _norm_team(grp_l)
        if probe_tm:
            matched_tm = pair_sorted[0] if (probe_tm in pair_sorted[0] or pair_sorted[0] in probe_tm) else (
                pair_sorted[1] if (probe_tm in pair_sorted[1] or pair_sorted[1] in probe_tm) else ""
            )
            if matched_tm:
                mk = "DRAW_NO_BET" if void_policy == "DNB_DRAW_50_50" else "THREE_WAY_TEAM_WIN"
                return ParsedSportsContract(
                    market=m,
                    sport_league=sport_league,
                    fixture_key=fixture_key,
                    teams=pair_sorted,
                    market_kind=mk,
                    primary_team=matched_tm,
                    secondary_team=pair_sorted[1] if matched_tm == pair_sorted[0] else pair_sorted[0],
                    line_value=None,
                    period_scope=period_scope,
                    void_policy=void_policy,
                    has_two_legged_or_double_elim_risk=two_leg_or_de,
                )

    return None


def _sports_team_token(sc: ParsedSportsContract, team: str) -> Optional[str]:
    if sc.market_kind == "TWO_WAY_MONEYLINE":
        if sc.primary_team == team:
            return sc.market.yes_token_id
        if sc.secondary_team == team:
            return sc.market.no_token_id
        return None
    if sc.primary_team == team:
        return sc.market.yes_token_id
    return None


def _sports_spread_tokens_for_team(sc: ParsedSportsContract, team: str) -> Optional[Tuple[str, float]]:
    """Returns `(token_id_for_team_spread, signed_handicap_for_team)`."""
    if sc.market_kind != "SPREAD" or sc.line_value is None:
        return None
    if sc.market.is_standard_yes_no:
        if sc.primary_team == team:
            return sc.market.yes_token_id, float(sc.line_value)
        if sc.secondary_team == team:
            return sc.market.no_token_id, -float(sc.line_value)
    else:
        if sc.primary_team == team:
            return sc.market.yes_token_id, float(sc.line_value)
        if sc.secondary_team == team:
            return sc.market.no_token_id, -float(sc.line_value)
    return None


def _sports_total_tokens(sc: ParsedSportsContract) -> Optional[Tuple[str, str, float]]:
    """Returns `(over_token_id, under_token_id, line)`."""
    if sc.market_kind != "TOTAL_OU" or sc.line_value is None:
        return None
    if sc.primary_team == "OVER":
        return sc.market.yes_token_id, sc.market.no_token_id, float(sc.line_value)
    return sc.market.no_token_id, sc.market.yes_token_id, float(sc.line_value)


def detect_family_g_sports_structures(
    markets: Sequence[CanonicalBinaryMarket],
    books: Mapping[str, InstrumentOrderBook],
    *,
    verifier: Optional[UniversalArbVerifier] = None,
    holdings: Optional[Mapping[str, InventoryHolding]] = None,
    max_candidates: int = 350,
) -> Tuple[List[DetectedOpportunity], Dict[str, int]]:
    """
    Family G — Full-Universe Sports Outcome Structure Scanner:
      1. Soccer 3-Way (`TeamA / Draw / TeamB`) vs Double-Chance (`1X + TeamB`, `X2 + TeamA`, `12 + Draw`),
         Draw-No-Bet, Qualification (`90m` vs `incl. OT` trap explicitly downgraded to `CLASS_D`!),
         and Standalone 3-Way `NO` Void Trap (`50-50` cancellation turns `3 NO` cost `>$1.50` into a loss!).
      2. Moneyline (`Team A`) vs Opposite Spread (`Team B + k`, `k > 0` "Polish Middle") across NBA/NFL/NHL/MLB/Esports/Tennis,
         explicitly modeling Regulation Tie (`NFL`/`Soccer`), Integer Push (`k in Z`), `50-50` Postponement/Void,
         `Regulation` vs `OT` mismatch, and Tennis Retirement rule divergence (`CLASS_D`!).
      3. Totals Corridors (`Over K_low + Under K_high` for `K_low < K_high`).
      4. Single-Elimination Tournament Advancement (`Win Championship => Win Conference / Reach Final`),
         blocking Two-Legged Aggregate and Double-Elimination bracket resets (`CLASS_D`!).
    """
    ver = verifier or UniversalArbVerifier()
    results: List[DetectedOpportunity] = []
    rejection_counts: Dict[str, int] = {}

    def _bump(r: str) -> None:
        rejection_counts[r] = rejection_counts.get(r, 0) + 1

    by_fixture: Dict[str, List[ParsedSportsContract]] = {}
    tourn_groups: Dict[Tuple[str, str], List[ParsedSportsContract]] = {}

    for m in markets:
        ps = parse_sports_contract(m)
        if ps is None:
            continue
        if ps.market_kind == "TOURNAMENT_ADVANCEMENT":
            tourn_groups.setdefault((ps.tournament_key, ps.primary_team), []).append(ps)
        else:
            by_fixture.setdefault(ps.fixture_key, []).append(ps)

    def _check_sports_rule_compat(contracts: Sequence[ParsedSportsContract]) -> List[str]:
        reasons: List[str] = []
        scopes = {c.period_scope for c in contracts}
        sub_scopes = {s for s in scopes if s.startswith("SUBPERIOD")}
        non_sub_scopes = scopes - sub_scopes
        if sub_scopes and non_sub_scopes:
            reasons.append("SUBPERIOD_VS_FULL_GAME_MISMATCH")
        elif len(sub_scopes) > 1:
            reasons.append(f"SUBPERIOD_MISMATCH:{sorted(sub_scopes)}")
        elif "UNSPECIFIED_PERIOD" in scopes:
            reasons.append(f"PERIOD_SCOPE_UNSPECIFIED:{sorted(scopes)}")
        elif len(scopes) > 1:
            reasons.append(f"REGULATION_VS_OVERTIME_MISMATCH:{sorted(scopes)}")

        voids = {c.void_policy for c in contracts}
        if {"TENNIS_RET_ADVANCE", "TENNIS_RET_VOID"}.issubset(voids):
            reasons.append("TENNIS_RETIREMENT_RULE_MISMATCH")
        if any(c.has_two_legged_or_double_elim_risk for c in contracts):
            reasons.append("TWO_LEGGED_OR_DOUBLE_ELIMINATION_RULE_TRAP")
        ts_c = [float(c.market.start_ts or c.market.end_ts or 0.0) for c in contracts if (c.market.start_ts or c.market.end_ts)]
        if len(ts_c) >= 2 and (max(ts_c) - min(ts_c)) > 64_800.0:
            reasons.append("FIXTURE_TIME_GAP_GT_18H")
        fb_g = _fallback_resolution_mismatch_reason([c.market for c in contracts])
        if fb_g:
            reasons.append(fb_g)
        if _has_1h_fg_incomplete_half_veto([c.market for c in contracts]):
            reasons.append("SOC_1H_TO_FG_INCOMPLETE_1H_50_50_VETO")
        return reasons

    for fix_key, grp in by_fixture.items():
        if len(grp) < 2:
            continue
        team_a, team_b = grp[0].teams[0], grp[0].teams[1]

        three_way_a = [c for c in grp if c.market_kind == "THREE_WAY_TEAM_WIN" and c.primary_team == team_a]
        three_way_b = [c for c in grp if c.market_kind == "THREE_WAY_TEAM_WIN" and c.primary_team == team_b]
        draws = [c for c in grp if c.market_kind == "SOCCER_DRAW"]
        two_way_mls = [c for c in grp if c.market_kind == "TWO_WAY_MONEYLINE"]
        dc_team_draw = [c for c in grp if c.market_kind == "DOUBLE_CHANCE_TEAM_DRAW"]
        dc_either = [c for c in grp if c.market_kind == "DOUBLE_CHANCE_EITHER_TEAM"]
        to_adv = [c for c in grp if c.market_kind == "TO_ADVANCE"]
        dnbs = [c for c in grp if c.market_kind == "DRAW_NO_BET"]
        spreads = [c for c in grp if c.market_kind == "SPREAD"]
        totals = [c for c in grp if c.market_kind == "TOTAL_OU"]

        # G.1a: Soccer 3-Way Standalone Complete Set (`YES_A + YES_Draw + YES_B` AND `NO_A + NO_Draw + NO_B`)
        if three_way_a and three_way_b and draws:
            ca, cd, cb = three_way_a[0], draws[0], three_way_b[0]
            # Skip intra-event NegRisk 3-way (owned by Family C) UNLESS standalone `neg_risk == False` or cross-event!
            if not (ca.market.event_id == cd.market.event_id == cb.market.event_id and ca.market.neg_risk and cd.market.neg_risk and cb.market.neg_risk):
                reasons = _check_sports_rule_compat([ca, cd, cb])
                # Build exact 4-state `HOME_WIN`, `DRAW`, `AWAY_WIN`, `VOID_POSTPONED`!
                v_pay_y, v_pay_n = _cancel_payoff_pair(ca.void_policy)
                v_cd_y, v_cd_n = _cancel_payoff_pair(cd.void_policy)
                v_cb_y, v_cb_n = _cancel_payoff_pair(cb.void_policy)
                states_1x2 = [
                    _mk_state("HOME_REG_WIN", f"{team_a} wins", {
                        ca.market.yes_token_id: 1.0, ca.market.no_token_id: 0.0,
                        cd.market.yes_token_id: 0.0, cd.market.no_token_id: 1.0,
                        cb.market.yes_token_id: 0.0, cb.market.no_token_id: 1.0,
                    }, 0.40),
                    _mk_state("REG_DRAW", "Regulation draw", {
                        ca.market.yes_token_id: 0.0, ca.market.no_token_id: 1.0,
                        cd.market.yes_token_id: 1.0, cd.market.no_token_id: 0.0,
                        cb.market.yes_token_id: 0.0, cb.market.no_token_id: 1.0,
                    }, 0.25),
                    _mk_state("AWAY_REG_WIN", f"{team_b} wins", {
                        ca.market.yes_token_id: 0.0, ca.market.no_token_id: 1.0,
                        cd.market.yes_token_id: 0.0, cd.market.no_token_id: 1.0,
                        cb.market.yes_token_id: 1.0, cb.market.no_token_id: 0.0,
                    }, 0.34),
                    _mk_state("VOID_ABANDONED_50_50", "Match abandoned/voided outside window", {
                        ca.market.yes_token_id: v_pay_y, ca.market.no_token_id: v_pay_n,
                        cd.market.yes_token_id: v_cd_y,
                        cd.market.no_token_id: v_cd_n,
                        cb.market.yes_token_id: v_cb_y,
                        cb.market.no_token_id: v_cb_n,
                    }, 0.01, is_edge_or_void_state=True),
                ]
                if any(c.void_policy == "50_50" for c in (ca, cd, cb)):
                    # Note: for `YES_A + YES_D + YES_B`, `0.5 + 0.5 + 0.5 = $1.50 >= $1.00` (safe!),
                    # whereas for `NO_A + NO_D + NO_B`, `0.5 + 0.5 + 0.5 = $1.50 < $2.00` (VOID TRAP if cost > $1.50!)
                    pass
                for r in reasons:
                    _bump(r.split(":")[0])
                legs_yes3 = [
                    _build_leg_with_optional_inventory(ca.market.yes_token_id, ca.market.market_id, f"YES[{team_a}]", holdings),
                    _build_leg_with_optional_inventory(cd.market.yes_token_id, cd.market.market_id, "YES[Draw]", holdings),
                    _build_leg_with_optional_inventory(cb.market.yes_token_id, cb.market.market_id, f"YES[{team_b}]", holdings),
                ]
                results.append(
                    _finalize_detected_opportunity(
                        ver, books, holdings,
                        candidate_id=_make_candidate_id("G", "SOCCER_3WAY_YES", [ca.market.market_id, cd.market.market_id, cb.market.market_id]),
                        family="FAMILY_G_SPORTS_STRUCTURE",
                        sub_type="SOCCER_3WAY_COMPLETE_YES",
                        relationship_type="THREE_WAY_PARTITION",
                        edge_proof_status="VERIFIED_MATHEMATICAL" if not reasons else "RULE_MISMATCH_REJECTED",
                        markets=[ca.market, cd.market, cb.market],
                        legs=legs_yes3,
                        states=states_1x2,
                        title_summary=f"[SOCCER_1X2_YES] {team_a} / Draw / {team_b}",
                        rule_verified=len(reasons) == 0,
                        rule_compatibility_notes=[f"period={ca.period_scope}", f"void={ca.void_policy}"],
                        divergence_or_rejection_reasons=reasons,
                    )
                )
                # Also evaluate 3-way `NO` bundle so `VOID_ABANDONED_50_50` (`$1.50` vs `$2.00`) is explicitly audited!
                reasons_no3 = list(reasons)
                if any(c.void_policy == "50_50" for c in (ca, cd, cb)):
                    reasons_no3.append("STANDALONE_50_50_VOID_CAPS_3NO_PAYOUT_AT_1_50")
                    _bump("STANDALONE_50_50_VOID_CAPS_3NO_PAYOUT_AT_1_50")
                legs_no3 = [
                    _build_leg_with_optional_inventory(ca.market.no_token_id, ca.market.market_id, f"NO[{team_a}]", holdings),
                    _build_leg_with_optional_inventory(cd.market.no_token_id, cd.market.market_id, "NO[Draw]", holdings),
                    _build_leg_with_optional_inventory(cb.market.no_token_id, cb.market.market_id, f"NO[{team_b}]", holdings),
                ]
                results.append(
                    _finalize_detected_opportunity(
                        ver, books, holdings,
                        candidate_id=_make_candidate_id("G", "SOCCER_3WAY_NO", [ca.market.market_id, cd.market.market_id, cb.market.market_id]),
                        family="FAMILY_G_SPORTS_STRUCTURE",
                        sub_type="SOCCER_3WAY_NO_BUNDLE",
                        relationship_type="THREE_WAY_NO_COVER",
                        edge_proof_status="VERIFIED_MATHEMATICAL" if not reasons_no3 else "RULE_MISMATCH_REJECTED",
                        markets=[ca.market, cd.market, cb.market],
                        legs=legs_no3,
                        states=states_1x2,
                        title_summary=f"[SOCCER_1X2_NO] NO({team_a}) + NO(Draw) + NO({team_b})",
                        rule_verified=len(reasons_no3) == 0,
                        rule_compatibility_notes=[f"period={ca.period_scope}", f"void={ca.void_policy}"],
                        divergence_or_rejection_reasons=reasons_no3,
                    )
                )

        # G.1b: Double-Chance (`TeamA or Draw`) + `YES(TeamB)` (`1X + 2` complete cover)
        for cdc in dc_team_draw:
            opp_wins = three_way_b if cdc.primary_team == team_a else three_way_a
            opp_tm = team_b if cdc.primary_team == team_a else team_a
            for copp in opp_wins:
                reasons = _check_sports_rule_compat([cdc, copp])
                if cdc.void_policy != copp.void_policy and "NEGRISK_NO" in {cdc.void_policy, copp.void_policy}:
                    reasons.append("ASYMMETRIC_VOID_SETTLEMENT_5050_VS_NEGRISK_NO")
                for r in reasons:
                    _bump(r.split(":")[0])
                v_dc, _ = _cancel_payoff_pair(cdc.void_policy)
                v_op, _ = _cancel_payoff_pair(copp.void_policy)
                states_dc = [
                    _mk_state("DC_TEAM_OR_DRAW", f"{cdc.primary_team} or Draw", {
                        cdc.market.yes_token_id: 1.0, cdc.market.no_token_id: 0.0,
                        copp.market.yes_token_id: 0.0, copp.market.no_token_id: 1.0,
                    }, 0.65),
                    _mk_state("OPP_REG_WIN", f"{opp_tm} wins", {
                        cdc.market.yes_token_id: 0.0, cdc.market.no_token_id: 1.0,
                        copp.market.yes_token_id: 1.0, copp.market.no_token_id: 0.0,
                    }, 0.34),
                    _mk_state("VOID_MATCH", "Match voided", {
                        cdc.market.yes_token_id: v_dc, cdc.market.no_token_id: 1.0 - v_dc,
                        copp.market.yes_token_id: v_op, copp.market.no_token_id: 1.0 - v_op,
                    }, 0.01, is_edge_or_void_state=True),
                ]
                legs_dc = [
                    _build_leg_with_optional_inventory(cdc.market.yes_token_id, cdc.market.market_id, f"YES[{cdc.primary_team}/Draw]", holdings),
                    _build_leg_with_optional_inventory(copp.market.yes_token_id, copp.market.market_id, f"YES[{opp_tm}]", holdings),
                ]
                results.append(
                    _finalize_detected_opportunity(
                        ver, books, holdings,
                        candidate_id=_make_candidate_id("G", "SOCCER_DC_COVER", [cdc.market.market_id, copp.market.market_id]),
                        family="FAMILY_G_SPORTS_STRUCTURE",
                        sub_type="SOCCER_DOUBLE_CHANCE_COVER",
                        relationship_type="COMPLEMENTARY_COVER",
                        edge_proof_status="VERIFIED_MATHEMATICAL" if not reasons else "RULE_MISMATCH_REJECTED",
                        markets=[cdc.market, copp.market],
                        legs=legs_dc,
                        states=states_dc,
                        title_summary=f"[DOUBLE_CHANCE] ({cdc.primary_team} or Draw) + ({opp_tm})",
                        rule_verified=len(reasons) == 0,
                        rule_compatibility_notes=[f"period={cdc.period_scope}"],
                        divergence_or_rejection_reasons=reasons,
                    )
                )

        # G.1c: `12` Double-Chance (`Either Team Wins`) + `Draw`
        for ce in dc_either:
            for cd in draws:
                reasons = _check_sports_rule_compat([ce, cd])
                if ce.void_policy != cd.void_policy and "NEGRISK_NO" in {ce.void_policy, cd.void_policy}:
                    reasons.append("ASYMMETRIC_VOID_SETTLEMENT_5050_VS_NEGRISK_NO")
                for r in reasons:
                    _bump(r.split(":")[0])
                states_12 = [
                    _mk_state("TEAM_WINS", "Either team wins in regulation", {
                        ce.market.yes_token_id: 1.0, ce.market.no_token_id: 0.0,
                        cd.market.yes_token_id: 0.0, cd.market.no_token_id: 1.0,
                    }, 0.74),
                    _mk_state("DRAW", "Regulation draw", {
                        ce.market.yes_token_id: 0.0, ce.market.no_token_id: 1.0,
                        cd.market.yes_token_id: 1.0, cd.market.no_token_id: 0.0,
                    }, 0.25),
                    _mk_state("VOID", "Match voided", {
                        ce.market.yes_token_id: _cancel_payoff_pair(ce.void_policy)[0],
                        cd.market.yes_token_id: _cancel_payoff_pair(cd.void_policy)[0],
                    }, 0.01, is_edge_or_void_state=True),
                ]
                legs_12 = [
                    _build_leg_with_optional_inventory(ce.market.yes_token_id, ce.market.market_id, "YES[12]", holdings),
                    _build_leg_with_optional_inventory(cd.market.yes_token_id, cd.market.market_id, "YES[Draw]", holdings),
                ]
                results.append(
                    _finalize_detected_opportunity(
                        ver, books, holdings,
                        candidate_id=_make_candidate_id("G", "SOCCER_12_DRAW", [ce.market.market_id, cd.market.market_id]),
                        family="FAMILY_G_SPORTS_STRUCTURE",
                        sub_type="SOCCER_12_PLUS_DRAW",
                        relationship_type="COMPLEMENTARY_COVER",
                        edge_proof_status="VERIFIED_MATHEMATICAL" if not reasons else "RULE_MISMATCH_REJECTED",
                        markets=[ce.market, cd.market],
                        legs=legs_12,
                        states=states_12,
                        title_summary=f"[SOCCER_12_DRAW] ({team_a} or {team_b}) + Draw",
                        rule_verified=len(reasons) == 0,
                        rule_compatibility_notes=[f"period={ce.period_scope}"],
                        divergence_or_rejection_reasons=reasons,
                    )
                )

        # G.1d: Regulation 3-Way vs `To Advance / Qualify` OR `Draw-No-Bet` Trap Check!
        # In single-match knockout soccer: `Team A wins in 90m => Team A advances` (`NO_90m_A + YES_Advance_A` is valid ONLY if single-legged!),
        # whereas `NO_Advance_A + YES_90m_A` or `YES_90m_B + YES_Advance_A` FAILS on Extra-Time / Penalties (`REGULATION_VS_OVERTIME_MISMATCH`)!
        for c_adv in to_adv:
            opp_3w = three_way_b if c_adv.primary_team == team_a else three_way_a
            same_3w = three_way_a if c_adv.primary_team == team_a else three_way_b
            # Trap check: `YES(Team A Advances) + YES(Team B 90m)` leaves `90m Draw -> Team B wins Penalties` uncovered (`$0.00`)!
            for cb_reg in opp_3w:
                reasons_trap = _check_sports_rule_compat([c_adv, cb_reg])
                if "REGULATION_VS_OVERTIME_MISMATCH" not in " ".join(reasons_trap):
                    reasons_trap.append("REGULATION_90M_VS_QUALIFICATION_DRAW_GAP")
                for r in reasons_trap:
                    _bump(r.split(":")[0])
                states_trap = [
                    _mk_state("A_WINS_90M", f"{c_adv.primary_team} wins 90m", {c_adv.market.yes_token_id: 1.0, cb_reg.market.yes_token_id: 0.0}, 0.40),
                    _mk_state("DRAW_90M_OPP_ADVANCES_OT", f"90m Draw then {cb_reg.primary_team} wins OT/PK", {c_adv.market.yes_token_id: 0.0, cb_reg.market.yes_token_id: 0.0}, 0.15, is_edge_or_void_state=True),
                    _mk_state("DRAW_90M_A_ADVANCES_OT", f"90m Draw then {c_adv.primary_team} wins OT/PK", {c_adv.market.yes_token_id: 1.0, cb_reg.market.yes_token_id: 0.0}, 0.15),
                    _mk_state("B_WINS_90M", f"{cb_reg.primary_team} wins 90m", {c_adv.market.yes_token_id: 0.0, cb_reg.market.yes_token_id: 1.0}, 0.30),
                ]
                results.append(
                    _finalize_detected_opportunity(
                        ver, books, holdings,
                        candidate_id=_make_candidate_id("G", "REG_VS_ADV_TRAP", [c_adv.market.market_id, cb_reg.market.market_id]),
                        family="FAMILY_G_SPORTS_STRUCTURE",
                        sub_type="REGULATION_VS_ADVANCE_MISMATCH",
                        relationship_type="INVALID_CROSS_PERIOD_COVER",
                        edge_proof_status="RULE_MISMATCH_REJECTED",
                        markets=[c_adv.market, cb_reg.market],
                        legs=[
                            _build_leg_with_optional_inventory(c_adv.market.yes_token_id, c_adv.market.market_id, f"YES[{c_adv.primary_team} Adv]", holdings),
                            _build_leg_with_optional_inventory(cb_reg.market.yes_token_id, cb_reg.market.market_id, f"YES[{cb_reg.primary_team} 90m]", holdings),
                        ],
                        states=states_trap,
                        title_summary=f"[REG_VS_OT_TRAP] {c_adv.primary_team} Advance + {cb_reg.primary_team} 90m",
                        rule_verified=False,
                        divergence_or_rejection_reasons=reasons_trap,
                    )
                )
            # Valid implication ONLY if single-match knockout (`!has_two_legged_or_double_elim_risk`): `Win 90m => Advance` (`NO_90m + YES_Advance`)
            for ca_reg in same_3w:
                reasons_imp: List[str] = []
                if c_adv.has_two_legged_or_double_elim_risk or ca_reg.has_two_legged_or_double_elim_risk:
                    reasons_imp.append("TWO_LEGGED_AGGREGATE_WIN_90M_DOES_NOT_IMPLY_ADVANCE")
                if ca_reg.void_policy == "50_50" and c_adv.void_policy == "NEGRISK_NO":
                    reasons_imp.append("ASYMMETRIC_VOID_SETTLEMENT_5050_VS_NEGRISK_NO")
                for r in reasons_imp:
                    _bump(r.split(":")[0])
                states_imp = StateSpaceBuilder.two_market_logical_states(
                    ca_reg.market.yes_token_id, ca_reg.market.no_token_id,
                    c_adv.market.yes_token_id, c_adv.market.no_token_id,
                    relation="A_IMPLIES_B" if not reasons_imp else "UNCONSTRAINED",
                    cancel_rule_a=ca_reg.void_policy, cancel_rule_b=c_adv.void_policy,
                )
                results.append(
                    _finalize_detected_opportunity(
                        ver, books, holdings,
                        candidate_id=_make_candidate_id("G", "WIN90_IMPLIES_ADV", [ca_reg.market.market_id, c_adv.market.market_id]),
                        family="FAMILY_G_SPORTS_STRUCTURE",
                        sub_type="SINGLE_KNOCKOUT_90M_IMPLIES_ADVANCE",
                        relationship_type="A_IMPLIES_B",
                        edge_proof_status="VERIFIED_MATHEMATICAL" if not reasons_imp else "RULE_MISMATCH_REJECTED",
                        markets=[ca_reg.market, c_adv.market],
                        legs=[
                            _build_leg_with_optional_inventory(ca_reg.market.no_token_id, ca_reg.market.market_id, f"NO[{ca_reg.primary_team} 90m]", holdings),
                            _build_leg_with_optional_inventory(c_adv.market.yes_token_id, c_adv.market.market_id, f"YES[{c_adv.primary_team} Adv]", holdings),
                        ],
                        states=states_imp,
                        title_summary=f"[90M_IMPLIES_ADV] {ca_reg.primary_team} 90m => Advance",
                        rule_verified=len(reasons_imp) == 0,
                        rule_compatibility_notes=["Single-match knockout: 90m win implies advancement"],
                        divergence_or_rejection_reasons=reasons_imp,
                    )
                )

        # G.1e: Draw-No-Bet (`DNB`) vs 3-Way (`DNB` resolves `$0.50` on Draw, so `DNB_A + 90m_B` only pays `$0.50` on Draw!)
        for cdnb in dnbs:
            opp_3w = three_way_b if cdnb.primary_team == team_a else three_way_a
            for cb_reg in opp_3w:
                _bump("DRAW_NO_BET_PAYS_0_50_ON_DRAW")
                states_dnb = [
                    _mk_state("A_WIN", f"{cdnb.primary_team} wins", {cdnb.market.yes_token_id: 1.0, cb_reg.market.yes_token_id: 0.0}, 0.40),
                    _mk_state("DRAW_50_50", "Draw resolves DNB at 0.50", {cdnb.market.yes_token_id: 0.5, cb_reg.market.yes_token_id: 0.0}, 0.25, is_edge_or_void_state=True),
                    _mk_state("B_WIN", f"{cb_reg.primary_team} wins", {cdnb.market.yes_token_id: 0.0, cb_reg.market.yes_token_id: 1.0}, 0.35),
                ]
                results.append(
                    _finalize_detected_opportunity(
                        ver, books, holdings,
                        candidate_id=_make_candidate_id("G", "DNB_VS_3WAY_TRAP", [cdnb.market.market_id, cb_reg.market.market_id]),
                        family="FAMILY_G_SPORTS_STRUCTURE",
                        sub_type="DNB_VS_3WAY_DRAW_HAIR_CUT",
                        relationship_type="FRACTIONAL_DRAW_MISMATCH",
                        edge_proof_status="RULE_MISMATCH_REJECTED",
                        markets=[cdnb.market, cb_reg.market],
                        legs=[
                            _build_leg_with_optional_inventory(cdnb.market.yes_token_id, cdnb.market.market_id, f"DNB[{cdnb.primary_team}]", holdings),
                            _build_leg_with_optional_inventory(cb_reg.market.yes_token_id, cb_reg.market.market_id, f"3W[{cb_reg.primary_team}]", holdings),
                        ],
                        states=states_dnb,
                        title_summary=f"[DNB_TRAP] DNB({cdnb.primary_team}) + 3W({cb_reg.primary_team}) pays $0.50 on Draw",
                        rule_verified=False,
                        divergence_or_rejection_reasons=["DRAW_NO_BET_PAYS_0_50_ON_DRAW"],
                    )
                )

        # G.2: Moneyline vs Opposite Positive Handicap ("Polish Middle": `ML(Team X) + Spread(Team Y + k)`, `k >= 0.5`)
        ml_candidates = two_way_mls + three_way_a + three_way_b
        for c_ml in ml_candidates:
            for c_sp in spreads:
                if c_ml.market.market_id == c_sp.market.market_id:
                    continue
                for fav_tm, dog_tm in ((team_a, team_b), (team_b, team_a)):
                    tok_ml = _sports_team_token(c_ml, fav_tm)
                    sp_dog = _sports_spread_tokens_for_team(c_sp, dog_tm)
                    if not tok_ml or sp_dog is None:
                        continue
                    tok_sp_dog, dog_hcap = sp_dog
                    if dog_hcap < 0.5:
                        continue  # Only `dog_hcap >= +0.5` covers `margin <= 0`!

                    reasons_pm = _check_sports_rule_compat([c_ml, c_sp])
                    is_int_push = abs(dog_hcap - round(dog_hcap)) < 1e-6
                    # Can game end in a tie? (`SOCCER`, `NFL_FOOTBALL` regular season, `ESPORTS` Bo2, `THREE_WAY_TEAM_WIN`)
                    can_tie = (
                        c_ml.market_kind == "THREE_WAY_TEAM_WIN"
                        or c_ml.sport_league in {"SOCCER", "NFL_FOOTBALL", "ESPORTS"}
                    )
                    # Note: On a Tie (`margin == 0`):
                    #   - `THREE_WAY_TEAM_WIN(fav)` pays `0.00`, while `Spread(dog + k)` (`k >= 0.5`) pays `1.00` -> `0 + 1 = $1.00`!
                    #   - `TWO_WAY_MONEYLINE(fav)` on Tie resolves `0.50`, while `Spread(dog + k)` pays `1.00` -> `0.50 + 1.00 = $1.50`!
                    # What about Integer Handicap Push (`fav` wins by exact `k`, e.g., `dog +3.0` and `fav` wins by `3`)?
                    #   - `ML(fav)` pays `1.00` AND `Spread(dog +3.0)` resolves `0.50` -> `1.00 + 0.50 = $1.50 >= $1.00`!
                    # What about Match Void / Postponement (`50-50` vs `NEGRISK_NO`)?
                    v_ml = 0.0 if c_ml.void_policy == "NEGRISK_NO" else 0.5
                    v_sp = 0.0 if c_sp.void_policy == "NEGRISK_NO" else 0.5
                    if v_ml + v_sp < 1.0 - 1e-9:
                        reasons_pm.append("VOID_SETTLEMENT_SUM_BELOW_ONE")

                    for r in reasons_pm:
                        _bump(r.split(":")[0])

                    if not reasons_pm and len(by_fixture) > 25:
                        l1_pm = _quick_l1_buy_cost_sum([(tok_ml, c_ml.market), (tok_sp_dog, c_sp.market)], books)
                        if l1_pm is None or l1_pm > 1.0 + DORMANT_NEAR_MISS_MAX_DEFICIT_PER_UNIT:
                            continue
                    elif reasons_pm and len(results) > max_candidates * 2:
                        continue

                    pm_states: List[StateSpec] = [
                        _mk_state("FAV_WINS_BIG", f"{fav_tm} wins by > {dog_hcap:g}", {tok_ml: 1.0, tok_sp_dog: 0.0}, 0.38),
                        _mk_state("DOG_WINS", f"{dog_tm} wins outright", {tok_ml: 0.0, tok_sp_dog: 1.0}, 0.35),
                        _mk_state("VOID_POSTPONED", "Match postponed/abandoned", {tok_ml: v_ml, tok_sp_dog: v_sp}, 0.01, is_edge_or_void_state=True),
                    ]
                    if dog_hcap > 1.0 or (dog_hcap >= 1.5):
                        pm_states.append(
                            _mk_state("POLISH_MIDDLE_JACKPOT", f"{fav_tm} wins by 1..{dog_hcap:g} (BOTH legs pay!)", {tok_ml: 1.0, tok_sp_dog: 1.0}, 0.16)
                        )
                    if is_int_push:
                        pm_states.append(
                            _mk_state("EXACT_SPREAD_PUSH", f"{fav_tm} wins by exact {dog_hcap:g}", {tok_ml: 1.0, tok_sp_dog: 0.5}, 0.05, is_edge_or_void_state=True)
                        )
                    if can_tie:
                        ml_tie_pay = 0.0 if c_ml.market_kind == "THREE_WAY_TEAM_WIN" else 0.5
                        pm_states.append(
                            _mk_state("MATCH_TIE_SCORE", "Score tied at end of period", {tok_ml: ml_tie_pay, tok_sp_dog: 1.0}, 0.05, is_edge_or_void_state=True)
                        )
                    if any("REGULATION_VS_OVERTIME" in r or "SUBPERIOD" in r or "TENNIS_RETIREMENT" in r for r in reasons_pm):
                        # Explicit rule-break counterexample state (e.g. Fav loses in regulation/1H or opponent retires -> 0 + 0 = $0.00!)
                        pm_states.append(
                            _mk_state("PERIOD_OR_RETIREMENT_COUNTEREXAMPLE", "Rule mismatch state where both legs lose", {tok_ml: 0.0, tok_sp_dog: 0.0}, 0.05, is_edge_or_void_state=True)
                        )

                    legs_pm = [
                        _build_leg_with_optional_inventory(tok_ml, c_ml.market.market_id, f"ML[{fav_tm}]", holdings),
                        _build_leg_with_optional_inventory(tok_sp_dog, c_sp.market.market_id, f"SPREAD[{dog_tm} +{dog_hcap:g}]", holdings),
                    ]
                    results.append(
                        _finalize_detected_opportunity(
                            ver, books, holdings,
                            candidate_id=_make_candidate_id("G", "ML_SPREAD_MIDDLE", [c_ml.market.market_id, c_sp.market.market_id, fav_tm]),
                            family="FAMILY_G_SPORTS_STRUCTURE",
                            sub_type="MONEYLINE_VS_SPREAD_POLISH_MIDDLE",
                            relationship_type="SUPERSET_COVER",
                            edge_proof_status="VERIFIED_MATHEMATICAL" if not reasons_pm else "RULE_MISMATCH_REJECTED",
                            markets=[c_ml.market, c_sp.market],
                            legs=legs_pm,
                            states=pm_states,
                            title_summary=f"[ML_SPREAD] ML({fav_tm}) + Spread({dog_tm} +{dog_hcap:g})",
                            rule_verified=len(reasons_pm) == 0,
                            rule_compatibility_notes=[f"sport={c_ml.sport_league}", f"period={c_ml.period_scope}"],
                            divergence_or_rejection_reasons=reasons_pm,
                        )
                    )

        # G.3: Spread Ladder Monotonicity (`Team X + h_low => Team X + h_high` for `h_high > h_low` -> `Opposite(h_low) + TeamX(h_high)`)
        if len(spreads) >= 2:
            for tm in (team_a, team_b):
                tm_sp_items: List[Tuple[float, str, ParsedSportsContract]] = []
                for csp in spreads:
                    res_sp = _sports_spread_tokens_for_team(csp, tm)
                    if res_sp is not None:
                        tm_sp_items.append((res_sp[1], res_sp[0], csp))
                tm_sp_items.sort(key=lambda x: x[0])
                opp_tm = team_b if tm == team_a else team_a
                for idx in range(len(tm_sp_items) - 1):
                    h_tight, _tok_tight, c_tight = tm_sp_items[idx]
                    h_generous, tok_gen, c_gen = tm_sp_items[idx + 1]
                    if c_tight.market.market_id == c_gen.market.market_id or abs(h_generous - h_tight) < 0.25:
                        continue
                    opp_tight = _sports_spread_tokens_for_team(c_tight, opp_tm)
                    if opp_tight is None:
                        continue
                    tok_opp_tight = opp_tight[0]
                    reasons_sl = _check_sports_rule_compat([c_tight, c_gen])
                    for r in reasons_sl:
                        _bump(r.split(":")[0])
                    if not reasons_sl and len(by_fixture) > 25:
                        l1_sl = _quick_l1_buy_cost_sum([(tok_opp_tight, c_tight.market), (tok_gen, c_gen.market)], books)
                        if l1_sl is None or l1_sl > 1.0 + DORMANT_NEAR_MISS_MAX_DEFICIT_PER_UNIT:
                            continue
                    elif reasons_sl and len(results) > max_candidates * 2:
                        continue
                    v_1 = 0.0 if c_tight.void_policy == "NEGRISK_NO" else 0.5
                    v_2 = 0.0 if c_gen.void_policy == "NEGRISK_NO" else 0.5
                    sl_states = [
                        _mk_state("COVERS_TIGHT", f"{tm} covers {h_tight:+g} (and {h_generous:+g})", {tok_opp_tight: 0.0, tok_gen: 1.0}, 0.42),
                        _mk_state("MIDDLE_CORRIDOR", f"Margin lands strictly between {h_tight:+g} and {h_generous:+g}", {tok_opp_tight: 1.0, tok_gen: 1.0}, 0.15),
                        _mk_state("MISSES_BOTH", f"{opp_tm} covers {-h_generous:+g}", {tok_opp_tight: 1.0, tok_gen: 0.0}, 0.42),
                        _mk_state("VOID_GAME", "Match voided", {tok_opp_tight: v_1, tok_gen: v_2}, 0.01, is_edge_or_void_state=True),
                    ]
                    if any(reasons_sl):
                        sl_states.append(_mk_state("RULE_MISMATCH_LOSS", "Subperiod/OT mismatch counterexample", {tok_opp_tight: 0.0, tok_gen: 0.0}, 0.05, is_edge_or_void_state=True))
                    results.append(
                        _finalize_detected_opportunity(
                            ver, books, holdings,
                            candidate_id=_make_candidate_id("G", "SPREAD_LADDER", [c_tight.market.market_id, c_gen.market.market_id, tm]),
                            family="FAMILY_G_SPORTS_STRUCTURE",
                            sub_type="SPREAD_HANDICAP_CORRIDOR",
                            relationship_type="SPREAD_MONOTONICITY",
                            edge_proof_status="VERIFIED_MATHEMATICAL" if not reasons_sl else "RULE_MISMATCH_REJECTED",
                            markets=[c_tight.market, c_gen.market],
                            legs=[
                                _build_leg_with_optional_inventory(tok_opp_tight, c_tight.market.market_id, f"SPREAD[{opp_tm} {-h_tight:+g}]", holdings),
                                _build_leg_with_optional_inventory(tok_gen, c_gen.market.market_id, f"SPREAD[{tm} {h_generous:+g}]", holdings),
                            ],
                            states=sl_states,
                            title_summary=f"[SPREAD_CORRIDOR] {opp_tm} ({-h_tight:+g}) + {tm} ({h_generous:+g})",
                            rule_verified=len(reasons_sl) == 0,
                            rule_compatibility_notes=[f"period={c_tight.period_scope}"],
                            divergence_or_rejection_reasons=reasons_sl,
                        )
                    )

        # G.4: Totals Corridor (`Over K_low + Under K_high` for `K_low < K_high`)
        if len(totals) >= 2:
            tot_items: List[Tuple[float, str, str, ParsedSportsContract]] = []
            for ct in totals:
                tt = _sports_total_tokens(ct)
                if tt is not None:
                    tot_items.append((tt[2], tt[0], tt[1], ct))
            tot_items.sort(key=lambda x: x[0])
            for idx in range(len(tot_items) - 1):
                k_lo, tok_over_lo, _tok_under_lo, c_lo = tot_items[idx]
                k_hi, _tok_over_hi, tok_under_hi, c_hi = tot_items[idx + 1]
                if c_lo.market.market_id == c_hi.market.market_id or (k_hi - k_lo) < 0.25:
                    continue
                reasons_tot = _check_sports_rule_compat([c_lo, c_hi])
                for r in reasons_tot:
                    _bump(r.split(":")[0])
                if not reasons_tot and len(by_fixture) > 25:
                    l1_tot = _quick_l1_buy_cost_sum([(tok_over_lo, c_lo.market), (tok_under_hi, c_hi.market)], books)
                    if l1_tot is None or l1_tot > 1.0 + DORMANT_NEAR_MISS_MAX_DEFICIT_PER_UNIT:
                        continue
                elif reasons_tot and len(results) > max_candidates * 2:
                    continue
                v_lo = 0.0 if c_lo.void_policy == "NEGRISK_NO" else 0.5
                v_hi = 0.0 if c_hi.void_policy == "NEGRISK_NO" else 0.5
                tot_states = [
                    _mk_state("SCORE_LOW", f"Total < {k_lo:g}", {tok_over_lo: 0.0, tok_under_hi: 1.0}, 0.42),
                    _mk_state("SCORE_CORRIDOR", f"Total in ({k_lo:g}, {k_hi:g}) (BOTH legs pay!)", {tok_over_lo: 1.0, tok_under_hi: 1.0}, 0.15),
                    _mk_state("SCORE_HIGH", f"Total > {k_hi:g}", {tok_over_lo: 1.0, tok_under_hi: 0.0}, 0.42),
                    _mk_state("VOID_GAME", "Match voided", {tok_over_lo: v_lo, tok_under_hi: v_hi}, 0.01, is_edge_or_void_state=True),
                ]
                if any(reasons_tot):
                    tot_states.append(_mk_state("PERIOD_MISMATCH_ZERO", "Subperiod/OT mismatch state (e.g. 1H Over misses & Full-Game Under misses)", {tok_over_lo: 0.0, tok_under_hi: 0.0}, 0.05, is_edge_or_void_state=True))
                results.append(
                    _finalize_detected_opportunity(
                        ver, books, holdings,
                        candidate_id=_make_candidate_id("G", "TOTALS_CORRIDOR", [c_lo.market.market_id, c_hi.market.market_id]),
                        family="FAMILY_G_SPORTS_STRUCTURE",
                        sub_type="TOTALS_OVER_UNDER_CORRIDOR",
                        relationship_type="TOTALS_MONOTONICITY",
                        edge_proof_status="VERIFIED_MATHEMATICAL" if not reasons_tot else "RULE_MISMATCH_REJECTED",
                        markets=[c_lo.market, c_hi.market],
                        legs=[
                            _build_leg_with_optional_inventory(tok_over_lo, c_lo.market.market_id, f"OVER[{k_lo:g}]", holdings),
                            _build_leg_with_optional_inventory(tok_under_hi, c_hi.market.market_id, f"UNDER[{k_hi:g}]", holdings),
                        ],
                        states=tot_states,
                        title_summary=f"[TOTALS_CORRIDOR] Over {k_lo:g} + Under {k_hi:g} ({c_lo.teams[0]} vs {c_lo.teams[1]})",
                        rule_verified=len(reasons_tot) == 0,
                        rule_compatibility_notes=[f"period={c_lo.period_scope}"],
                        divergence_or_rejection_reasons=reasons_tot,
                    )
                )

    # G.5: Single-Elimination Tournament Advancement (`Win Championship => Win Conference / Reach Final`)
    for (t_key, tm), t_items in tourn_groups.items():
        champs = [x for x in t_items if x.tournament_stage == "CHAMPION"]
        semis = [x for x in t_items if x.tournament_stage == "CONF_OR_REACH_FINAL"]
        for c_ch in champs:
            for c_sf in semis:
                if c_ch.market.market_id == c_sf.market.market_id:
                    continue
                reasons_tr: List[str] = []
                if c_ch.has_two_legged_or_double_elim_risk or c_sf.has_two_legged_or_double_elim_risk:
                    reasons_tr.append("DOUBLE_ELIMINATION_LOWER_BRACKET_PATH_BREAKS_IMPLICATION")
                if c_ch.void_policy == "50_50" and c_sf.void_policy == "NEGRISK_NO":
                    reasons_tr.append("ASYMMETRIC_VOID_SETTLEMENT_5050_VS_NEGRISK_NO")
                for r in reasons_tr:
                    _bump(r.split(":")[0])
                states_tr = StateSpaceBuilder.two_market_logical_states(
                    c_ch.market.yes_token_id, c_ch.market.no_token_id,
                    c_sf.market.yes_token_id, c_sf.market.no_token_id,
                    relation="A_IMPLIES_B" if not reasons_tr else "UNCONSTRAINED",
                    cancel_rule_a=c_ch.void_policy, cancel_rule_b=c_sf.void_policy,
                )
                results.append(
                    _finalize_detected_opportunity(
                        ver, books, holdings,
                        candidate_id=_make_candidate_id("G", "TOURN_ADVANCE", [c_ch.market.market_id, c_sf.market.market_id]),
                        family="FAMILY_G_SPORTS_STRUCTURE",
                        sub_type="TOURNAMENT_CHAMPION_IMPLIES_CONF_FINAL",
                        relationship_type="A_IMPLIES_B",
                        edge_proof_status="VERIFIED_MATHEMATICAL" if not reasons_tr else "RULE_MISMATCH_REJECTED",
                        markets=[c_ch.market, c_sf.market],
                        legs=[
                            _build_leg_with_optional_inventory(c_ch.market.no_token_id, c_ch.market.market_id, f"NO[{tm} Champ]", holdings),
                            _build_leg_with_optional_inventory(c_sf.market.yes_token_id, c_sf.market.market_id, f"YES[{tm} Conf/Final]", holdings),
                        ],
                        states=states_tr,
                        title_summary=f"[TOURN_ADV] {tm} Win {t_key} => Reach Final / Win Conf",
                        rule_verified=len(reasons_tr) == 0,
                        rule_compatibility_notes=[f"tournament={t_key}"],
                        divergence_or_rejection_reasons=reasons_tr,
                    )
                )

    results.extend(detect_all_novel_polymarket_2leg_polytopes(markets, books, verifier=ver, holdings=holdings))
    return _rank_and_cap_opportunities(results, max_candidates), rejection_counts


# ---------------------------------------------------------------------------
# 7B. Novel 2-Leg Verified Polytopes (`UFC_POLYTOPE`, `ESP_BO5_POLYTOPE`, `CANCEL_ASYM_BOX`, `SOC_CORNERS`)
# ---------------------------------------------------------------------------

_UFC_FIGHT_EVENT_RE = re.compile(r"\b(?:ufc|mma|bellator|pfl)\b", re.IGNORECASE)
_UFC_DECISION_RE = re.compile(r"\b(?:by\s+decision|points\s+decision|via\s+decision)\b", re.IGNORECASE)
_UFC_KO_SUB_RE = re.compile(r"\b(?:by\s+(?:ko/?tko|tko|ko|submission|sub)|ko/?tko|via\s+submission)\b", re.IGNORECASE)
_UFC_FGD_RE = re.compile(r"\b(?:fight\s+goes\s+the\s+distance|goes\s+the\s+distance|go\s+the\s+distance)\b", re.IGNORECASE)
_UFC_ROUND_N_RE = re.compile(r"\b(?:ends?\s+in|wins?\s+in|victory\s+in)?\s*round\s+(?P<rnd>[1-5])\b", re.IGNORECASE)
_UFC_5ROUND_RE = re.compile(r"\b(?:5[\s\-]*rounds?|five[\s\-]*rounds?|main\s+event|championship|title\s+(?:bout|fight))\b", re.IGNORECASE)
_BO5_RE = re.compile(r"\b(?:bo5|best[\s\-]*of[\s\-]*5)\b", re.IGNORECASE)
_NON_BO5_RE = re.compile(r"\b(?:bo[123467]|best[\s\-]*of[\s\-]*[123467])\b", re.IGNORECASE)
_CORNER_K_RE = re.compile(r"(?:corners?[^0-9]{0,24}(?:o/u|over/under|over|under|total)?\s*:?\s*|(?P<ou>o/u|over/under)\s*)(?P<line>\d+(?:\.\d+)?)\s*(?:corners?)?", re.IGNORECASE)
_CORNER_1H_RE = re.compile(r"\b(?:1st\s+half|first\s+half|1h|h1|halftime)\b", re.IGNORECASE)
_CORNER_2H_RE = re.compile(r"\b(?:2nd\s+half|second\s+half|2h|h2)\b", re.IGNORECASE)
_SOC_EXTRA_TIME_VETO_RE = re.compile(r"\b(?:advance|qualify|lift\s+the\s+trophy|including\s+extra\s+time|penalties)\b", re.IGNORECASE)


def _over_under_tokens(m: CanonicalBinaryMarket) -> Tuple[str, str]:
    """Returns `(over_yes_token, under_no_token)` accounting for `[Over, Under]` vs `[Under, Over]`."""
    o0_l, o1_l = m.outcome_0_label.lower(), m.outcome_1_label.lower()
    if "under" in o0_l and "over" in o1_l:
        return m.no_token_id, m.yes_token_id
    if "over" in o0_l and "under" in o1_l:
        return m.yes_token_id, m.no_token_id
    if m.is_standard_yes_no and "under " in m.question.lower() and "over " not in m.question.lower():
        return m.no_token_id, m.yes_token_id
    return m.yes_token_id, m.no_token_id


def _extract_vs_team_pair(raw_text: str) -> Optional[Tuple[str, str]]:
    """Extracts normalized `(t1, t2)` from fixture strings including `<League>: Team A vs. Team B (BO5)`."""
    cleaned = re.sub(r"\s*\([^)]*\)", " ", str(raw_text or "")).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    if ":" in cleaned:
        prefix, rest = cleaned.split(":", 1)
        pl, rl = f" {prefix.lower()} ", f" {rest.lower()} "
        has_vs_p = any(tok in pl for tok in (" vs", " v.", " v ", " @ "))
        has_vs_r = any(tok in rl for tok in (" vs", " v.", " v ", " @ "))
        if not has_vs_p and has_vs_r:
            cleaned = rest.strip()
    cl = cleaned.lower()
    if " vs" not in cl and " v." not in cl and " v " not in cl and " @ " not in cl:
        return None
    mv = _VS_FIXTURE_RE.search(cleaned)
    if not mv:
        return None
    t1, t2 = _norm_team(mv.group("t1")), _norm_team(mv.group("t2"))
    if not t1 or not t2 or t1 == t2:
        return None
    return t1, t2


def _sports_fixture_bucket_key(m: CanonicalBinaryMarket) -> Optional[Tuple[str, Tuple[str, str]]]:
    for src in (m.event_title, m.question):
        parsed_pair = _extract_vs_team_pair(src)
        if parsed_pair is not None:
            pair = tuple(sorted(parsed_pair))
            day_b = int((m.start_ts or m.end_ts or 0.0) // (2 * 86400.0))
            return f"{pair[0]}__VS__{pair[1]}::{day_b}", pair  # type: ignore[return-value]
    return None


_GENERIC_BODY_TOKENS = frozenset({"draw", "neither", "other", "yes", "no", "over", "under", "tie"})
_CANCEL_ASYM_PROP_EXCLUDE_RE = re.compile(
    r"\b(?:corner|corners|card|cards|booking|bookings|yellow|red|shot|shots|offside|offsides|foul|fouls|"
    r"save|saves|tackle|tackles|throw|throws|penalty|penalties|clean\s+sheet|to\s+nil|both\s+teams|btts|"
    r"both\s+halves|ht/ft|halftime/fulltime|double\s+chance|draw\s+no\s+bet|scorer|goalscorer|"
    r"exact\s+score|correct\s+score|odd|even|method|minute|spread|handicap|team\s+total|solely\s+on)\b",
    re.IGNORECASE,
)
_HT_LEAD_WIN_RE = re.compile(r"\b(?:leading|leads?|ahead|win|winning|winner|wins)\b", re.IGNORECASE)
_O05_SMT_DISALLOWED_TOKENS = (
    "team", "spread", "moneyline", "halftime_result", "corner", "card",
    "booking", "btts", "double_chance", "scorer", "player",
)
_O05_SMT_1H_ALLOWED = frozenset({"", "first_half_totals", "soccer_first_half_totals", "totals", "total"})
_O05_SMT_FG_ALLOWED = frozenset({"", "totals", "total", "soccer_totals"})

_INLINE_VS_SEP_RE = re.compile(r"\b(?:vs\.?|versus|against)\b", re.IGNORECASE)
_INLINE_VS_SUBJECT_PREDICATE_RE = re.compile(
    r"\b(?:win|wins|winning|defeat|defeats|beat|beats|knockout|ko|tko|sub|submission|decision|"
    r"lead|leading|ahead|advance|qualify|score|scores)\b",
    re.IGNORECASE,
)
_INLINE_VS_NEGATION_RE = re.compile(r"\b(?:not|never|fail|fails|lose|loses|loser)\b", re.IGNORECASE)
_INLINE_VS_RIGHT_EVENT_PRED_RE = re.compile(
    r"\b(?:go\s+the\s+distance|goes\s+the\s+distance|end\s+by|ends\s+by|win|wins|winning|lead|leading|"
    r"ko|tko|sub|submission|decision|round|draw|tie|tied|over|under|o/u|over/under|total|both\s+teams)\b",
    re.IGNORECASE,
)


def _strip_fixture_header(question: str, pair: Tuple[str, str]) -> str:
    """Strips leading `<League>: <Team A> vs. <Team B>: ` header so body team matching ignores fixture prefixes."""
    cur = str(question or "").strip()
    for _ in range(3):
        m_sep = re.match(r"^(?P<head>.{2,110}?)\s*(?::|[\-\u2013])\s+(?P<tail>.+)$", cur)
        if not m_sep:
            break
        head, tail = m_sep.group("head").strip(), m_sep.group("tail").strip()
        head_l = head.lower()
        if any(tok in head_l for tok in (" vs", " v.", " v ", " @ ")):
            cur = tail
            continue
        head_norm = _norm_team(head)
        head_has_team = any(re.search(rf"\b{re.escape(tm)}\b", head_norm) for tm in pair if tm)
        tail_l = tail.lower()
        if (not head_has_team) and any(tok in tail_l for tok in (" vs", " v.", " v ", " @ ")):
            cur = tail
            continue
        break
    return cur


def _extract_fixture_body_and_unique_team(
    m: CanonicalBinaryMarket,
    pair: Tuple[str, str],
) -> Tuple[str, str]:
    """
    Returns `(question_body_lower, unique_team_or_empty)`.
    Requires the team name to appear uniquely in `groupItemTitle` or post-fixture question body,
    preventing `Team A vs. Team B: Draw at halftime?` from falsely matching `pair[0]`, while
    supporting unambiguous inline `<Subject> win/lead/... vs <Opponent>` propositions.
    """
    body = _strip_fixture_header(m.question, pair)
    body_l = body.lower()
    norm_body = _norm_team(body)
    grp_raw = str(m.group_item_title or "").strip()
    norm_grp = "" if grp_raw.lower() in _GENERIC_BODY_TOKENS else _norm_team(grp_raw)

    body_hits = [tm for tm in pair if tm and re.search(rf"\b{re.escape(tm)}\b", norm_body)]
    grp_hits = [tm for tm in pair if tm and re.search(rf"\b{re.escape(tm)}\b", norm_grp)]

    if len(grp_hits) > 1:
        return body_l, ""
    if body_hits and grp_hits and body_hits[0] != grp_hits[0]:
        return body_l, ""
    if grp_hits:
        return body_l, grp_hits[0]
    if len(body_hits) > 1:
        vs_parts = _INLINE_VS_SEP_RE.split(body_l, maxsplit=1)
        if len(vs_parts) == 2:
            left_l, right_l = vs_parts[0].strip(), vs_parts[1].strip()
            if not _INLINE_VS_SEP_RE.search(right_l):
                left_hits = [tm for tm in pair if tm and re.search(rf"\b{re.escape(tm)}\b", _norm_team(left_l))]
                right_hits = [tm for tm in pair if tm and re.search(rf"\b{re.escape(tm)}\b", _norm_team(right_l))]
                if len(left_hits) == 1 and len(right_hits) == 1 and left_hits[0] != right_hits[0]:
                    left_pred_probe = re.sub(rf"\b{re.escape(left_hits[0])}\b", " ", left_l)
                    right_pred_probe = re.sub(rf"\b{re.escape(right_hits[0])}\b", " ", right_l)
                    if (
                        _INLINE_VS_SUBJECT_PREDICATE_RE.search(left_pred_probe)
                        and not _INLINE_VS_NEGATION_RE.search(left_pred_probe)
                        and not _INLINE_VS_RIGHT_EVENT_PRED_RE.search(right_pred_probe)
                    ):
                        return body_l, left_hits[0]
        return body_l, ""
    if any(tok in body_l for tok in (" vs", " v.", " v ", " @ ")):
        return body_l, ""
    if len(body_hits) == 1:
        return body_l, body_hits[0]
    return body_l, ""


def _is_match_goals_o05_market(
    m: CanonicalBinaryMarket,
    q_body_l: str,
    pair: Tuple[str, str],
    *,
    expect_1h: bool,
) -> bool:
    """Strictly allows match-wide combined goals Over/Under 0.5 (never team totals or spreads)."""
    smt = str(m.sports_market_type or "").strip().lower()
    if any(bad in smt for bad in _O05_SMT_DISALLOWED_TOKENS):
        return False
    if smt:
        if expect_1h and smt not in _O05_SMT_1H_ALLOWED:
            return False
        if (not expect_1h) and smt not in _O05_SMT_FG_ALLOWED:
            return False
    o_set = {m.outcome_0_label.strip().lower(), m.outcome_1_label.strip().lower()}
    has_ou_text = bool(re.search(r"\b(?:over/under|o/u)\s*0\.5\b", q_body_l))
    if o_set != {"over", "under"} and not has_ou_text:
        return False
    if m.sports_line is not None and abs(m.sports_line - 0.5) >= 1e-6:
        return False
    m_ou = _TOTAL_OU_RE.search(f"{q_body_l} {m.group_item_title}")
    if m_ou and abs(float(m_ou.group("line")) - 0.5) >= 1e-6:
        return False
    if m.sports_line is None and not has_ou_text:
        return False
    norm_body_grp = _norm_team(f"{q_body_l} {m.group_item_title}")
    if any(tm and re.search(rf"\b{re.escape(tm)}\b", norm_body_grp) for tm in pair):
        return False
    dl_low = m.description.lower()
    if "solely on" in dl_low or "both teams to score" in dl_low:
        return False
    return True


def _build_verified_2leg_opp(
    ver: UniversalArbVerifier,
    books: Mapping[str, InstrumentOrderBook],
    holdings: Optional[Mapping[str, InventoryHolding]],
    *,
    sub_type: str,
    relationship_type: str,
    m_a: CanonicalBinaryMarket,
    m_b: CanonicalBinaryMarket,
    yes_a: str,
    no_a: str,
    yes_b: str,
    no_b: str,
    buy_a: str,
    buy_b: str,
    label_a: str,
    label_b: str,
    title_summary: str,
    reasons: List[str],
    notes: List[str],
) -> DetectedOpportunity:
    ca, cb = m_a.cancel_rule_tag, m_b.cancel_rule_tag
    fb_mis = _fallback_resolution_mismatch_reason([m_a, m_b])
    if fb_mis and fb_mis not in reasons:
        reasons.append(fb_mis)
    if _has_1h_fg_incomplete_half_veto([m_a, m_b]) and "SOC_1H_TO_FG_INCOMPLETE_HALF_5050_VETO" not in reasons:
        reasons.append("SOC_1H_TO_FG_INCOMPLETE_HALF_5050_VETO")
    states = StateSpaceBuilder.two_market_logical_states(
        yes_a, no_a, yes_b, no_b,
        relation=relationship_type if not reasons else "UNCONSTRAINED",
        cancel_rule_a=ca,
        cancel_rule_b=cb,
    )
    rule_ok = len(reasons) == 0
    return _finalize_detected_opportunity(
        ver, books, holdings,
        candidate_id=_make_candidate_id("G", sub_type, [m_a.market_id, m_b.market_id, buy_a, buy_b]),
        family="FAMILY_G_SPORTS_STRUCTURE",
        sub_type=sub_type,
        relationship_type=relationship_type,
        edge_proof_status="VERIFIED_MATHEMATICAL" if rule_ok else "RULE_MISMATCH_REJECTED",
        markets=[m_a, m_b],
        legs=[
            _build_leg_with_optional_inventory(buy_a, m_a.market_id, label_a, holdings),
            _build_leg_with_optional_inventory(buy_b, m_b.market_id, label_b, holdings),
        ],
        states=states,
        title_summary=title_summary,
        rule_verified=rule_ok,
        rule_compatibility_notes=notes,
        divergence_or_rejection_reasons=reasons,
    )


def detect_ufc_polytopes_for_markets(
    markets: Sequence[CanonicalBinaryMarket],
    books: Mapping[str, InstrumentOrderBook],
    *,
    verifier: Optional[UniversalArbVerifier] = None,
    holdings: Optional[Mapping[str, InventoryHolding]] = None,
) -> List[DetectedOpportunity]:
    """
    `UFC_POLYTOPE`: Emits the 4 verified 2-leg zero-double-zero MMA/UFC tautologies:
      1. `UFC_METHOD_IMPLIES_FIGHTER_WIN`: `NO(Fighter X KO/TKO/Sub/Dec) + YES(Fighter X Wins)`
      2. `UFC_KO_SUB_DISJOINT_FGD`: `NO(Fighter X KO/TKO/Sub) + NO(Fight Goes the Distance)`
      3. `UFC_FGD_IMPLIES_OVER_ROUNDS`: `NO(Fight Goes the Distance) + YES(Total Rounds Over K.5)`
      4. `UFC_ROUND_IMPLIES_UNDER_TOTAL`: `NO(Ends in Round R) + YES(Total Rounds Under K.5)` (`R <= floor(K.5)`)
    """
    ver = verifier or UniversalArbVerifier()
    by_fix: Dict[str, Tuple[Tuple[str, str], List[CanonicalBinaryMarket]]] = {}
    for m in markets:
        if m.closed_or_archived or not m.yes_token_id or not m.no_token_id or m.is_d001_disputed_quarantined():
            continue
        blob = f"{' '.join(m.tags)} {m.event_slug} {m.event_title} {m.question} {m.description}"
        if not _UFC_FIGHT_EVENT_RE.search(blob):
            continue
        bk = _sports_fixture_bucket_key(m)
        if bk is None:
            continue
        fkey, pair = bk
        by_fix.setdefault(fkey, (pair, []))[1].append(m)

    out: List[DetectedOpportunity] = []
    for fkey, (pair, grp) in by_fix.items():
        if len(grp) < 2:
            continue
        winners: Dict[str, List[Tuple[CanonicalBinaryMarket, str, str]]] = {pair[0]: [], pair[1]: []}
        methods: List[Tuple[CanonicalBinaryMarket, str, str]] = []  # (m, fighter, method_kind: KO_SUB | DEC)
        fgds: List[CanonicalBinaryMarket] = []
        round_tot: List[Tuple[CanonicalBinaryMarket, float, str, str]] = []  # (m, line, over_tok, under_tok)
        round_exact: List[Tuple[CanonicalBinaryMarket, int]] = []

        sched_rounds = 5 if any(_UFC_5ROUND_RE.search(f"{m.event_title} {m.question} {m.description}") for m in grp) else 3
        for m in grp:
            ql = m.question.lower()
            gl = m.group_item_title.lower()
            qg = f"{ql} {gl}"
            _q_body_l, matched_tm = _extract_fixture_body_and_unique_team(m, pair)

            if _UFC_FGD_RE.search(qg) and m.is_standard_yes_no:
                fgds.append(m)
                continue
            if ("total rounds" in qg or "round" in qg) and (
                m.sports_market_type in {"totals", "total"} or {m.outcome_0_label.lower(), m.outcome_1_label.lower()} == {"over", "under"} or _TOTAL_OU_RE.search(qg)
            ):
                ln = m.sports_line
                if ln is None:
                    mm = re.search(r"(\d+\.5)", qg)
                    ln = float(mm.group(1)) if mm else None
                if ln is not None and abs((ln * 2.0) - round(ln * 2.0)) < 1e-6:
                    ov_t, un_t = _over_under_tokens(m)
                    round_tot.append((m, float(ln), ov_t, un_t))
                    if ln > 2.5:
                        sched_rounds = 5
                    continue
            if matched_tm and (_UFC_KO_SUB_RE.search(qg) or _UFC_DECISION_RE.search(qg)) and m.is_standard_yes_no:
                mk = "DEC" if _UFC_DECISION_RE.search(qg) else "KO_SUB"
                methods.append((m, matched_tm, mk))
                continue
            mr = _UFC_ROUND_N_RE.search(qg)
            if mr and m.is_standard_yes_no and "under" not in qg and "over" not in qg and "goes" not in qg:
                round_exact.append((m, int(mr.group("rnd"))))
                continue
            if not m.is_standard_yes_no:
                o0_n, o1_n = _norm_team(m.outcome_0_label), _norm_team(m.outcome_1_label)
                if o0_n in pair and o1_n in pair and o0_n != o1_n:
                    winners[o0_n].append((m, m.yes_token_id, m.no_token_id))
                    winners[o1_n].append((m, m.no_token_id, m.yes_token_id))
            elif matched_tm and "win" in ql and "round" not in qg and "distance" not in qg and not _UFC_KO_SUB_RE.search(qg) and not _UFC_DECISION_RE.search(qg):
                winners[matched_tm].append((m, m.yes_token_id, m.no_token_id))

        # 1. Method -> Fighter Win
        for m_m, fighter, mkind in methods:
            for m_w, w_yes, w_no in winners.get(fighter, []):
                if m_w.market_id == m_m.market_id:
                    continue
                reasons: List[str] = []
                if m_m.cancel_rule_tag == "50_50" and m_w.cancel_rule_tag == "NEGRISK_NO":
                    reasons.append("ASYMMETRIC_VOID_SETTLEMENT_5050_VS_NEGRISK_NO")
                out.append(
                    _build_verified_2leg_opp(
                        ver, books, holdings,
                        sub_type="UFC_METHOD_IMPLIES_FIGHTER_WIN",
                        relationship_type="A_IMPLIES_B",
                        m_a=m_m, m_b=m_w,
                        yes_a=m_m.yes_token_id, no_a=m_m.no_token_id,
                        yes_b=w_yes, no_b=w_no,
                        buy_a=m_m.no_token_id, buy_b=w_yes,
                        label_a=f"NO[{fighter} {mkind}]", label_b=f"YES[{fighter} Win]",
                        title_summary=f"[UFC_METHOD_WIN] NO({fighter} {mkind}) + YES({fighter} Win)",
                        reasons=reasons, notes=["UFC method strictly implies fighter victory"],
                    )
                )

        # 2. KO/TKO/Sub DISJOINT Goes Distance (NO_Method + NO_FGD)
        for m_m, fighter, mkind in methods:
            if mkind != "KO_SUB":
                continue
            for m_fgd in fgds:
                if m_fgd.market_id == m_m.market_id:
                    continue
                reasons = []
                out.append(
                    _build_verified_2leg_opp(
                        ver, books, holdings,
                        sub_type="UFC_KO_SUB_DISJOINT_FGD",
                        relationship_type="MUTUAL_EXCLUSION",
                        m_a=m_m, m_b=m_fgd,
                        yes_a=m_m.yes_token_id, no_a=m_m.no_token_id,
                        yes_b=m_fgd.yes_token_id, no_b=m_fgd.no_token_id,
                        buy_a=m_m.no_token_id, buy_b=m_fgd.no_token_id,
                        label_a=f"NO[{fighter} KO/Sub]", label_b="NO[Goes Distance]",
                        title_summary=f"[UFC_KO_FGD] NO({fighter} KO/Sub) + NO(Goes Distance)",
                        reasons=reasons, notes=["KO/TKO/Sub mutually exclusive with Going the Distance"],
                    )
                )

        # 3. Fight Goes the Distance => Over K.5 Rounds (NO_FGD + Over K.5 for K.5 < sched_rounds)
        for m_fgd in fgds:
            for m_tot, ln, ov_tok, un_tok in round_tot:
                if m_tot.market_id == m_fgd.market_id or ln >= float(sched_rounds):
                    continue
                reasons = []
                if m_fgd.cancel_rule_tag == "50_50" and m_tot.cancel_rule_tag == "NEGRISK_NO":
                    reasons.append("ASYMMETRIC_VOID_SETTLEMENT_5050_VS_NEGRISK_NO")
                out.append(
                    _build_verified_2leg_opp(
                        ver, books, holdings,
                        sub_type="UFC_FGD_IMPLIES_OVER_ROUNDS",
                        relationship_type="A_IMPLIES_B",
                        m_a=m_fgd, m_b=m_tot,
                        yes_a=m_fgd.yes_token_id, no_a=m_fgd.no_token_id,
                        yes_b=ov_tok, no_b=un_tok,
                        buy_a=m_fgd.no_token_id, buy_b=ov_tok,
                        label_a="NO[Goes Distance]", label_b=f"OVER[{ln:g} Rds]",
                        title_summary=f"[UFC_FGD_OVER] NO(Goes Distance) + Over {ln:g} Rounds",
                        reasons=reasons, notes=[f"scheduled_rounds={sched_rounds}"],
                    )
                )

        # 4. Exact Round Finish => Total Under K.5 Rounds (`rnd <= floor(K.5)`)
        for m_rnd, rnd in round_exact:
            for m_tot, ln, ov_tok, un_tok in round_tot:
                if m_tot.market_id == m_rnd.market_id or rnd > int(math.floor(ln)):
                    continue
                reasons = []
                if m_rnd.cancel_rule_tag == "50_50" and m_tot.cancel_rule_tag == "NEGRISK_NO":
                    reasons.append("ASYMMETRIC_VOID_SETTLEMENT_5050_VS_NEGRISK_NO")
                out.append(
                    _build_verified_2leg_opp(
                        ver, books, holdings,
                        sub_type="UFC_ROUND_IMPLIES_UNDER_TOTAL",
                        relationship_type="A_IMPLIES_B",
                        m_a=m_rnd, m_b=m_tot,
                        yes_a=m_rnd.yes_token_id, no_a=m_rnd.no_token_id,
                        yes_b=un_tok, no_b=ov_tok,
                        buy_a=m_rnd.no_token_id, buy_b=un_tok,
                        label_a=f"NO[Ends R{rnd}]", label_b=f"UNDER[{ln:g} Rds]",
                        title_summary=f"[UFC_RND_UNDER] NO(Ends Round {rnd}) + Under {ln:g} Rounds",
                        reasons=reasons, notes=[f"round_{rnd}_lt_{ln:g}"],
                    )
                )
    return out


def detect_esports_bo5_polytopes_for_markets(
    markets: Sequence[CanonicalBinaryMarket],
    books: Mapping[str, InstrumentOrderBook],
    *,
    verifier: Optional[UniversalArbVerifier] = None,
    holdings: Optional[Mapping[str, InventoryHolding]] = None,
) -> List[DetectedOpportunity]:
    """
    `ESP_BO5_POLYTOPE`: Strictly **2-leg ONLY** BO5 dominance (`NO(Team X -2.5) + YES(Under 3.5 Maps/Games)`).
    Strictly requires explicit Best-of-5 (`BO5`) scope and never emits 3-leg BO5 baskets.
    """
    ver = verifier or UniversalArbVerifier()
    by_fix: Dict[str, Tuple[Tuple[str, str], List[CanonicalBinaryMarket]]] = {}
    for m in markets:
        if m.closed_or_archived or not m.yes_token_id or not m.no_token_id or m.is_d001_disputed_quarantined():
            continue
        blob = f"{' '.join(m.tags)} {m.event_slug} {m.event_title} {m.question} {m.description}"
        if _NON_BO5_RE.search(blob) or not _BO5_RE.search(blob):
            continue
        bk = _sports_fixture_bucket_key(m)
        if bk is None:
            continue
        by_fix.setdefault(bk[0], (bk[1], []))[1].append(m)

    out: List[DetectedOpportunity] = []
    for _fkey, (pair, grp) in by_fix.items():
        if len(grp) < 2:
            continue
        under35: List[Tuple[CanonicalBinaryMarket, str, str]] = []
        sweeps: List[Tuple[CanonicalBinaryMarket, str, str, str]] = []  # (m, team, yes_sweep_tok, no_sweep_tok)
        for m in grp:
            ps = parse_sports_contract(m)
            if ps is None:
                continue
            if ps.market_kind == "TOTAL_OU" and ps.line_value is not None and abs(ps.line_value - 3.5) < 1e-6:
                ov_tok, un_tok = _over_under_tokens(m)
                under35.append((m, un_tok, ov_tok))
            elif ps.market_kind == "SPREAD" and ps.line_value is not None and abs(abs(ps.line_value) - 2.5) < 1e-6:
                for tm in pair:
                    st = _sports_spread_tokens_for_team(ps, tm)
                    if st is not None and abs(st[1] - (-2.5)) < 1e-6:
                        opp_st = _sports_spread_tokens_for_team(ps, pair[1] if tm == pair[0] else pair[0])
                        no_tok = opp_st[0] if opp_st is not None else (m.no_token_id if st[0] == m.yes_token_id else m.yes_token_id)
                        sweeps.append((m, tm, st[0], no_tok))

        for m_sw, tm, sw_yes, sw_no in sweeps:
            for m_u35, un_tok, ov_tok in under35:
                if m_sw.market_id == m_u35.market_id:
                    continue
                reasons: List[str] = []
                if m_sw.cancel_rule_tag == "50_50" and m_u35.cancel_rule_tag == "NEGRISK_NO":
                    reasons.append("ASYMMETRIC_VOID_SETTLEMENT_5050_VS_NEGRISK_NO")
                out.append(
                    _build_verified_2leg_opp(
                        ver, books, holdings,
                        sub_type="ESP_BO5_POLYTOPE",
                        relationship_type="A_IMPLIES_B",
                        m_a=m_sw, m_b=m_u35,
                        yes_a=sw_yes, no_a=sw_no,
                        yes_b=un_tok, no_b=ov_tok,
                        buy_a=sw_no, buy_b=un_tok,
                        label_a=f"NO[{tm} -2.5]", label_b="UNDER[3.5 Maps]",
                        title_summary=f"[ESP_BO5_2L] NO({tm} -2.5) + Under 3.5",
                        reasons=reasons, notes=["BO5 2-leg only: 3-0 sweep implies total <= 3"],
                    )
                )
    return out


def _evaluate_cancel_asym_void_reasons(
    m_leg_a: CanonicalBinaryMarket,
    m_leg_b: CanonicalBinaryMarket,
) -> List[str]:
    reasons: List[str] = []
    tag_a, tag_b = m_leg_a.cancel_rule_tag, m_leg_b.cancel_rule_tag
    safe_no_cancel = {"CANCEL_RESOLVES_NO", "CANCEL_RESOLVES_NEITHER", "NEGRISK_NO"}
    if tag_a in {"CANCEL_RESOLVES_YES", "NEGRISK_YES", "VOID_REFUND"}:
        reasons.append(f"CANCEL_ASYM_LEG_A_VOID_ZERO_PAYOUT:{tag_a}")
    if tag_b == "VOID_REFUND":
        reasons.append("CANCEL_ASYM_LEG_B_VOID_REFUND")
    elif tag_a not in safe_no_cancel and tag_b in {"NEGRISK_NO", "CANCEL_RESOLVES_NO", "CANCEL_RESOLVES_NEITHER"}:
        reasons.append("ASYMMETRIC_VOID_SETTLEMENT_5050_VS_NEGRISK_NO")
    return reasons


def detect_cancel_asym_boxes_for_markets(
    markets: Sequence[CanonicalBinaryMarket],
    books: Mapping[str, InstrumentOrderBook],
    *,
    verifier: Optional[UniversalArbVerifier] = None,
    holdings: Optional[Mapping[str, InventoryHolding]] = None,
) -> List[DetectedOpportunity]:
    """
    `CANCEL_ASYM_BOX`: Asymmetric cancel-rule 2-leg boxes (`CANCEL_RESOLVES_NO` / `CANCEL_RESOLVES_NEITHER`):
      1. `HT_RESULT_NO_IMPLIES_1H_O05`: `NO(HT Team X) + YES(1H Over 0.5)` (`HT` cancels to `No`, `1H O0.5` cancels `50-50` -> `$1.50`!)
      2. `F2S_NO_IMPLIES_FG_O05`: `NO(First to Score Team X) + YES(FG Over 0.5)` (`F2S` cancels to `Neither/No`, `FG O0.5` cancels `50-50` -> `$1.50`!)
    Strictly disqualifies Draw markets (`6568020`), team totals (`6596499`/`6596503`), spreads, and `CANCEL_RESOLVES_YES`!
    """
    ver = verifier or UniversalArbVerifier()
    by_fix: Dict[str, Tuple[Tuple[str, str], List[CanonicalBinaryMarket]]] = {}
    for m in markets:
        if (
            m.closed_or_archived
            or not m.yes_token_id
            or not m.no_token_id
            or m.is_other_outcome
            or m.is_placeholder_outcome
            or m.is_d001_disputed_quarantined()
        ):
            continue
        bk = _sports_fixture_bucket_key(m)
        if bk is None:
            continue
        by_fix.setdefault(bk[0], (bk[1], []))[1].append(m)

    out: List[DetectedOpportunity] = []
    for _fkey, (pair, grp) in by_fix.items():
        ht_teams: List[Tuple[CanonicalBinaryMarket, str]] = []
        f2s_teams: List[Tuple[CanonicalBinaryMarket, str]] = []
        o05_1h: List[Tuple[CanonicalBinaryMarket, str, str]] = []
        o05_fg: List[Tuple[CanonicalBinaryMarket, str, str]] = []

        for m in grp:
            if _SOC_EXTRA_TIME_VETO_RE.search(f"{m.question} {m.description}"):
                continue
            q_body_l, unique_tm = _extract_fixture_body_and_unique_team(m, pair)
            grp_l = m.group_item_title.strip().lower()
            smt = str(m.sports_market_type or "").strip().lower()
            body_grp = f"{q_body_l} {grp_l}".strip()
            is_1h = bool(_CORNER_1H_RE.search(f"{body_grp} {smt}"))
            is_2h = bool(_CORNER_2H_RE.search(f"{body_grp} {smt}"))
            if is_2h or _CANCEL_ASYM_PROP_EXCLUDE_RE.search(f"{body_grp} {smt}"):
                continue

            if (
                not is_1h
                and m.is_standard_yes_no
                and ("first to score" in q_body_l or "first goal" in q_body_l)
                and "neither" not in body_grp
                and "no goal" not in body_grp
                and "draw" not in body_grp
                and not (smt and any(b in smt for b in ("total", "spread", "half", "halftime", "corner", "card", "scorer", "player", "btts", "double_chance")))
                and unique_tm
            ):
                f2s_teams.append((m, unique_tm))
                continue

            if is_1h and _is_match_goals_o05_market(m, q_body_l, pair, expect_1h=True):
                ov_tok, un_tok = _over_under_tokens(m)
                o05_1h.append((m, ov_tok, un_tok))
                continue

            if (not is_1h) and _is_match_goals_o05_market(m, q_body_l, pair, expect_1h=False):
                ov_tok, un_tok = _over_under_tokens(m)
                o05_fg.append((m, ov_tok, un_tok))
                continue

            if (
                is_1h
                and m.is_standard_yes_no
                and unique_tm
                and "draw" not in body_grp
                and "neither" not in body_grp
                and " or " not in grp_l
                and "over" not in body_grp
                and "under" not in body_grp
                and "o/u" not in body_grp
                and not _DRAW_MATCH_RE.search(f"{q_body_l} {grp_l}")
                and not _DOUBLE_CHANCE_RE.search(f"{q_body_l} {grp_l}")
                and smt in {"", "first_half_moneyline", "soccer_halftime_result"}
                and _HT_LEAD_WIN_RE.search(f"{q_body_l} {m.description.lower()}")
            ):
                ht_teams.append((m, unique_tm))

        for m_ht, tm in ht_teams:
            for m_1h, ov_tok, un_tok in o05_1h:
                if m_ht.market_id == m_1h.market_id:
                    continue
                out.append(
                    _build_verified_2leg_opp(
                        ver, books, holdings,
                        sub_type="CANCEL_ASYM_HT_NO_1H_O05",
                        relationship_type="A_IMPLIES_B",
                        m_a=m_ht, m_b=m_1h,
                        yes_a=m_ht.yes_token_id, no_a=m_ht.no_token_id,
                        yes_b=ov_tok, no_b=un_tok,
                        buy_a=m_ht.no_token_id, buy_b=ov_tok,
                        label_a=f"NO[HT {tm}]", label_b="YES[1H O0.5]",
                        title_summary=f"[CANCEL_ASYM] NO(HT {tm}) + YES(1H Over 0.5)",
                        reasons=_evaluate_cancel_asym_void_reasons(m_ht, m_1h),
                        notes=[f"ht_cancel={m_ht.cancel_rule_tag}", f"1h_cancel={m_1h.cancel_rule_tag}"],
                    )
                )

        for m_f2s, tm in f2s_teams:
            for m_fg, ov_tok, un_tok in o05_fg:
                if m_f2s.market_id == m_fg.market_id:
                    continue
                out.append(
                    _build_verified_2leg_opp(
                        ver, books, holdings,
                        sub_type="CANCEL_ASYM_F2S_NO_FG_O05",
                        relationship_type="A_IMPLIES_B",
                        m_a=m_f2s, m_b=m_fg,
                        yes_a=m_f2s.yes_token_id, no_a=m_f2s.no_token_id,
                        yes_b=ov_tok, no_b=un_tok,
                        buy_a=m_f2s.no_token_id, buy_b=ov_tok,
                        label_a=f"NO[F2S {tm}]", label_b="YES[FG O0.5]",
                        title_summary=f"[CANCEL_ASYM] NO(F2S {tm}) + YES(FG Over 0.5)",
                        reasons=_evaluate_cancel_asym_void_reasons(m_f2s, m_fg),
                        notes=[f"f2s_cancel={m_f2s.cancel_rule_tag}", f"fg_cancel={m_fg.cancel_rule_tag}"],
                    )
                )
    return out


def detect_soccer_corner_polytopes_for_markets(
    markets: Sequence[CanonicalBinaryMarket],
    books: Mapping[str, InstrumentOrderBook],
    *,
    verifier: Optional[UniversalArbVerifier] = None,
    holdings: Optional[Mapping[str, InventoryHolding]] = None,
) -> List[DetectedOpportunity]:
    """
    `SOC_CORNERS`: `1H / 2H / Team Corners <= Full-Game Corners` (`NO(Sub Corners > k_sub) + YES(FG Corners > k_fg)`
    when `k_sub >= k_fg`). Explicitly enforces symmetric `90m+stoppage` & `50_50` cancel parity while keeping goals vetoed.
    """
    ver = verifier or UniversalArbVerifier()
    by_fix: Dict[str, Tuple[Tuple[str, str], List[CanonicalBinaryMarket]]] = {}
    for m in markets:
        if m.closed_or_archived or not m.yes_token_id or not m.no_token_id or m.is_d001_disputed_quarantined():
            continue
        qdg = f"{m.question} {m.group_item_title} {m.sports_market_type}".lower()
        if "corner" not in qdg:
            continue
        bk = _sports_fixture_bucket_key(m)
        if bk is None:
            continue
        by_fix.setdefault(bk[0], (bk[1], []))[1].append(m)

    out: List[DetectedOpportunity] = []
    for _fkey, (pair, grp) in by_fix.items():
        sub_corners: List[Tuple[CanonicalBinaryMarket, str, float, str, str]] = []
        fg_corners: List[Tuple[CanonicalBinaryMarket, float, str, str]] = []
        for m in grp:
            if m.neg_risk or _SOC_EXTRA_TIME_VETO_RE.search(f"{m.question} {m.description}"):
                continue
            qg = f"{m.question} {m.group_item_title}".lower()
            ln = m.sports_line
            if ln is None:
                mc = _CORNER_K_RE.search(qg)
                ln = _sf(mc.group("line"), float("nan")) if mc else float("nan")
            if ln is None or not math.isfinite(ln) or ln <= 0.0:
                continue
            ov_tok, un_tok = _over_under_tokens(m)
            is_1h = bool(_CORNER_1H_RE.search(f"{qg} {m.sports_market_type}"))
            is_2h = bool(_CORNER_2H_RE.search(f"{qg} {m.sports_market_type}"))
            norm_qg = _norm_team(re.sub(r"\b(?:vs\.?|v\.?|@)\b", " ", qg))
            team_hit = next((tm for tm in pair if f"{tm} corner" in norm_qg or f"{tm} total corner" in norm_qg), "")
            if is_1h:
                sub_corners.append((m, "1H", float(ln), ov_tok, un_tok))
            elif is_2h:
                sub_corners.append((m, "2H", float(ln), ov_tok, un_tok))
            elif team_hit or "team corner" in qg:
                sub_corners.append((m, f"TEAM:{team_hit or 'SIDE'}", float(ln), ov_tok, un_tok))
            else:
                fg_corners.append((m, float(ln), ov_tok, un_tok))

        for m_sub, sub_tag, k_sub, sub_ov, sub_un in sub_corners:
            for m_fg, k_fg, fg_ov, fg_un in fg_corners:
                if m_sub.market_id == m_fg.market_id or k_sub < k_fg - 1e-9:
                    continue
                reasons: List[str] = []
                if m_sub.cancel_rule_tag != "50_50" or m_fg.cancel_rule_tag != "50_50":
                    reasons.append(f"CORNER_CANCEL_RULE_MISMATCH:{m_sub.cancel_rule_tag}_vs_{m_fg.cancel_rule_tag}")
                incomp_s = bool(_SOC_INCOMPLETE_1H_5050_RE.search(m_sub.description))
                incomp_f = bool(_SOC_INCOMPLETE_1H_5050_RE.search(m_fg.description))
                if incomp_s != incomp_f:
                    reasons.append("SOC_1H_TO_FG_INCOMPLETE_1H_50_50_VETO")
                out.append(
                    _build_verified_2leg_opp(
                        ver, books, holdings,
                        sub_type="SOC_CORNERS_SUB_LE_FG",
                        relationship_type="A_IMPLIES_B",
                        m_a=m_sub, m_b=m_fg,
                        yes_a=sub_ov, no_a=sub_un,
                        yes_b=fg_ov, no_b=fg_un,
                        buy_a=sub_un, buy_b=fg_ov,
                        label_a=f"UNDER[{sub_tag} {k_sub:g} Corners]", label_b=f"OVER[FG {k_fg:g} Corners]",
                        title_summary=f"[SOC_CORNERS] {sub_tag} Under {k_sub:g} + FG Over {k_fg:g}",
                        reasons=reasons, notes=[f"corner_subset={sub_tag}<=FG", "90m_50_50_symmetric"],
                    )
                )
    return out


def detect_all_novel_polymarket_2leg_polytopes(
    markets: Sequence[CanonicalBinaryMarket],
    books: Mapping[str, InstrumentOrderBook],
    *,
    verifier: Optional[UniversalArbVerifier] = None,
    holdings: Optional[Mapping[str, InventoryHolding]] = None,
) -> List[DetectedOpportunity]:
    ver = verifier or UniversalArbVerifier()
    res: List[DetectedOpportunity] = []
    res.extend(detect_ufc_polytopes_for_markets(markets, books, verifier=ver, holdings=holdings))
    res.extend(detect_esports_bo5_polytopes_for_markets(markets, books, verifier=ver, holdings=holdings))
    res.extend(detect_cancel_asym_boxes_for_markets(markets, books, verifier=ver, holdings=holdings))
    res.extend(detect_soccer_corner_polytopes_for_markets(markets, books, verifier=ver, holdings=holdings))
    return res


# ---------------------------------------------------------------------------
# 8. FAMILY H — Weather & Measurable-Event Structures (`D-001` & `D-006`)
# ---------------------------------------------------------------------------

# Official station / city -> ICAO resolver (strictly separating same-city stations like KLGA vs KJFK vs KNYC!)
_KNOWN_WEATHER_ICAO_ALT = (
    "CYYZ|EDDB|EDDM|EFHK|EGLC|EGLL|EHAM|EPWA|FACT|KATL|KAUS|KBOS|KDAL|KDEN|KDFW|KEWR|KHOU|KJFK|KLAS|KLAX|"
    "KLGA|KMDW|KMIA|KNYC|KORD|KPHX|KSEA|KSFO|LEMD|LFPB|LFPG|LIMC|LLBG|LTAC|LTFM|MMMX|MPMG|NZWN|OEJN|OMDB|"
    "OPKC|RCSS|RJTT|RKPK|RKSI|RPLL|SAEZ|SBGR|UUWW|VHHH|VILK|WMKK|WSSS|YSSY|ZBAA|ZGGG|ZGSZ|ZHCC|ZHHH|ZSJN|"
    "ZSPD|ZSQD|ZUCK|ZUUU"
)
_ICAO_DIRECT_RE = re.compile(
    rf"(?:wunderground\.com/history/daily/[a-z/\-]+/(?P<wu_icao>[A-Z]{{4}})\b"
    rf"|aviationweather\.gov/[^\s]*?\bids?=(?P<awc_icao>[A-Z0-9]{{4}})\b"
    rf"|weather\.gov/wrh/timeseries\?site=(?P<noaa_icao>[A-Z0-9]{{4}})\b"
    rf"|\bstation\s+(?-i:(?P<st_icao>{_KNOWN_WEATHER_ICAO_ALT})\b)"
    rf"|(?-i:\(\s*(?P<paren_icao>{_KNOWN_WEATHER_ICAO_ALT})\s*\)))",
    re.IGNORECASE,
)
_KNOWN_UPPER_ICAO_RE = re.compile(
    rf"\b(?P<up_icao>{_KNOWN_WEATHER_ICAO_ALT})\b",
    re.ASCII,
)
# `BUG-LS-5`: Separate explicit airport/weather-station facilities (`station_explicit = True`) from bare city names
# (`station_explicit = False`), preventing bare `"Chicago"` (`KMDW` vs `KORD`) or `"Dallas"` (`KDAL` vs `KDFW`) from merging into `CLASS_B`!
_EXPLICIT_FACILITY_STATION_MAP: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("KLGA", re.compile(r"\bla\s*guardia\b", re.I)),
    ("KJFK", re.compile(r"\b(?:jfk\s+airport|kennedy\s+(?:international\s+)?airport)\b", re.I)),
    ("KEWR", re.compile(r"\bnewark\s+(?:liberty\s+)?airport\b", re.I)),
    ("KNYC", re.compile(r"\bcentral\s+park\b", re.I)),
    ("KORD", re.compile(r"\bo['’]?hare\b", re.I)),
    ("KMDW", re.compile(r"\b(?:midway\s+(?:international\s+)?airport|chicago\s+midway)\b", re.I)),
    ("KDAL", re.compile(r"\b(?:dallas\s+love|love\s+field)\b", re.I)),
    ("KDFW", re.compile(r"\b(?:dfw\s+airport|dallas[/\-\s]+fort\s+worth\s+(?:international\s+)?airport)\b", re.I)),
    ("KMIA", re.compile(r"\bmiami\s+international\s+airport\b", re.I)),
    ("KLAX", re.compile(r"\blax\s+airport\b|\blos\s+angeles\s+international\s+airport\b", re.I)),
    ("KSEA", re.compile(r"\b(?:sea-tac|seatac|seattle-tacoma\s+(?:international\s+)?airport)\b", re.I)),
    ("KATL", re.compile(r"\bhartsfield(?:-jackson)?\b", re.I)),
    ("KBOS", re.compile(r"\blogan\s+(?:international\s+)?airport\b", re.I)),
    ("EGLC", re.compile(r"\blondon\s+city\s+airport\b", re.I)),
    ("EGLL", re.compile(r"\bheathrow\b", re.I)),
    ("ZSJN", re.compile(r"\byaoqiang\s+(?:international\s+)?airport\b", re.I)),
    ("ZHCC", re.compile(r"\bxinzheng\s+(?:international\s+)?airport\b", re.I)),
)
_BARE_CITY_FALLBACK_MAP: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("NYC_UNSPECIFIED_STATION", re.compile(r"\b(?:nyc|new\s+york\s+city)\b", re.I)),
    ("MIAMI_UNSPECIFIED_STATION", re.compile(r"\bmiami\b", re.I)),
    ("CHICAGO_UNSPECIFIED_STATION", re.compile(r"\bchicago\b", re.I)),
    ("LAX_UNSPECIFIED_STATION", re.compile(r"\blos\s+angeles\b", re.I)),
    ("SEATTLE_UNSPECIFIED_STATION", re.compile(r"\bseattle\b", re.I)),
    ("ATLANTA_UNSPECIFIED_STATION", re.compile(r"\batlanta\b", re.I)),
    ("DALLAS_UNSPECIFIED_STATION", re.compile(r"\b(?:dallas|dfw)\b", re.I)),
    ("BOSTON_UNSPECIFIED_STATION", re.compile(r"\bboston\b", re.I)),
    ("DENVER_UNSPECIFIED_STATION", re.compile(r"\bdenver\b", re.I)),
    ("PHOENIX_UNSPECIFIED_STATION", re.compile(r"\bphoenix\b", re.I)),
    ("LAS_VEGAS_UNSPECIFIED_STATION", re.compile(r"\blas\s+vegas\b", re.I)),
    ("SFO_UNSPECIFIED_STATION", re.compile(r"\bsan\s+francisco\b", re.I)),
    ("HOUSTON_UNSPECIFIED_STATION", re.compile(r"\bhouston\b", re.I)),
    ("LONDON_UNSPECIFIED_STATION", re.compile(r"\blondon\b", re.I)),
    ("PARIS_UNSPECIFIED_STATION", re.compile(r"\bparis\b", re.I)),
    ("TOKYO_UNSPECIFIED_STATION", re.compile(r"\btokyo\b", re.I)),
    ("SEOUL_UNSPECIFIED_STATION", re.compile(r"\bseoul\b", re.I)),
    ("HK_UNSPECIFIED_STATION", re.compile(r"\bhong\s+kong\b", re.I)),
    ("TORONTO_UNSPECIFIED_STATION", re.compile(r"\btoronto\b", re.I)),
    ("BUENOS_AIRES_UNSPECIFIED_STATION", re.compile(r"\bbuenos\s+aires\b", re.I)),
    ("JINAN_UNSPECIFIED_STATION", re.compile(r"\bjinan\b", re.I)),
    ("ZHENGZHOU_UNSPECIFIED_STATION", re.compile(r"\bzhengzhou\b", re.I)),
    ("SHANGHAI_UNSPECIFIED_STATION", re.compile(r"\bshanghai\b", re.I)),
    ("BEIJING_UNSPECIFIED_STATION", re.compile(r"\bbeijing\b", re.I)),
)

_IATA_OR_FACILITY_CONFLICT_MAP: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("KJFK", re.compile(r"\b(?:jfk|john\s+f\.?\s+kennedy)\b", re.I)),
    ("KLGA", re.compile(r"\b(?:lga|laguardia)\b", re.I)),
    ("KEWR", re.compile(r"\b(?:ewr|newark(?:\s+liberty)?)\b", re.I)),
    ("KNYC", re.compile(r"\bcentral\s+park\b", re.I)),
    ("KORD", re.compile(r"\b(?:ord|o['’]?hare)\b", re.I)),
    ("KMDW", re.compile(r"\b(?:mdw|midway)\b", re.I)),
    ("KDAL", re.compile(r"\b(?:dal|love\s+field)\b", re.I)),
    ("KDFW", re.compile(r"\bdfw\b", re.I)),
    ("KMIA", re.compile(r"\bmiami\s+int(?:ernational|\.)?(?:\s+airport)?\b|\bmia\b", re.I)),
    ("KLAX", re.compile(r"\blax\b", re.I)),
    ("KSEA", re.compile(r"(?-i:\bSEA\b)|\b(?:sea[\s-]*tac|seattle[\s-]+tacoma)\b", re.I)),
    ("KATL", re.compile(r"\b(?:atl|hartsfield(?:-jackson)?)\b", re.I)),
    ("KBOS", re.compile(r"\b(?:bos|logan(?:\s+(?:int(?:ernational|\.)?\s+)?airport)?)\b", re.I)),
    ("KDEN", re.compile(r"\bden\b", re.I)),
    ("KPHX", re.compile(r"\bphx\b", re.I)),
    ("KLAS", re.compile(r"(?-i:\bLAS\b)")),
    ("KSFO", re.compile(r"\bsfo\b", re.I)),
    ("KHOU", re.compile(r"\bhou\b", re.I)),
    ("KAUS", re.compile(r"(?-i:\bAUS\b)")),
    ("EGLC", re.compile(r"\b(?:lcy|london\s+city)\b", re.I)),
    ("EGLL", re.compile(r"\b(?:lhr|heathrow)\b", re.I)),
    ("LFPG", re.compile(r"\b(?:cdg|charles\s+de\s+gaulle)\b", re.I)),
    ("LFPB", re.compile(r"\b(?:lbg|le\s+bourget)\b", re.I)),
    ("RJTT", re.compile(r"\b(?:hnd|haneda)\b", re.I)),
    ("RKSI", re.compile(r"\b(?:icn|incheon)\b", re.I)),
    ("RKPK", re.compile(r"\b(?:pus|gimhae)\b", re.I)),
    ("CYYZ", re.compile(r"\b(?:yyz|pearson)\b", re.I)),
    ("ZSPD", re.compile(r"\b(?:pvg|pudong)\b", re.I)),
    ("ZBAA", re.compile(r"\b(?:pek|beijing\s+capital)\b", re.I)),
    ("RCSS", re.compile(r"\b(?:tsa|songshan)\b", re.I)),
    ("WSSS", re.compile(r"(?-i:\bSIN\b)|\bchangi\b", re.I)),
    ("VHHH", re.compile(r"\b(?:hkg|chek\s+lap\s+kok)\b", re.I)),
    ("HKO", re.compile(r"\bhong\s+kong\s+observatory\b", re.I)),
    ("OMDB", re.compile(r"\bdxb\b", re.I)),
    ("YSSY", re.compile(r"\bsyd\b", re.I)),
    ("EFHK", re.compile(r"(?-i:\bHEL\b)|\bvantaa\b", re.I)),
    ("EHAM", re.compile(r"\b(?:ams|schiphol)\b", re.I)),
    ("LEMD", re.compile(r"(?-i:\bMAD\b)|\bbarajas\b", re.I)),
    ("EDDM", re.compile(r"\bmuc\b", re.I)),
    ("LIMC", re.compile(r"\b(?:mxp|malpensa)\b", re.I)),
    ("EPWA", re.compile(r"\b(?:waw|chopin)\b", re.I)),
    ("LTFM", re.compile(r"(?-i:\bIST\b)")),
    ("LTAC", re.compile(r"\b(?:esb|esenboga)\b", re.I)),
    ("LLBG", re.compile(r"\b(?:tlv|ben\s+gurion)\b", re.I)),
    ("FACT", re.compile(r"\bcpt\b", re.I)),
    ("SAEZ", re.compile(r"\b(?:eze|ezeiza)\b", re.I)),
    ("SBGR", re.compile(r"\b(?:gru|guarulhos)\b", re.I)),
    ("NZWN", re.compile(r"\bwlg\b", re.I)),
    ("RPLL", re.compile(r"\b(?:mnl|ninoy\s+aquino)\b", re.I)),
    ("MMMX", re.compile(r"(?-i:\bMEX\b)|\bbenito\s+juarez\b", re.I)),
    ("UUWW", re.compile(r"\b(?:vko|vnukovo)\b", re.I)),
    ("WMKK", re.compile(r"\bkul\b", re.I)),
    ("OPKC", re.compile(r"\b(?:khi|jinnah)\b", re.I)),
    ("OEJN", re.compile(r"\b(?:jed|king\s+abdulaziz)\b", re.I)),
    ("VILK", re.compile(r"\blko\b", re.I)),
    ("ZSJN", re.compile(r"\byaoqiang\b", re.I)),
    ("ZHCC", re.compile(r"\bxinzheng\b", re.I)),
    ("EGKK", re.compile(r"\b(?:lgw|gatwick)\b", re.I)),
    ("EGSS", re.compile(r"\b(?:stn|stansted)\b", re.I)),
    ("EGGW", re.compile(r"\b(?:ltn|luton)\b", re.I)),
    ("LFPO", re.compile(r"\b(?:ory|orly)\b", re.I)),
)
_BARE_CITY_ALLOWED_STATIONS: Dict[str, FrozenSet[str]] = {
    "NYC_UNSPECIFIED_STATION": frozenset({"KLGA", "KJFK", "KEWR", "KNYC"}),
    "MIAMI_UNSPECIFIED_STATION": frozenset({"KMIA"}),
    "CHICAGO_UNSPECIFIED_STATION": frozenset({"KORD", "KMDW"}),
    "LAX_UNSPECIFIED_STATION": frozenset({"KLAX"}),
    "SEATTLE_UNSPECIFIED_STATION": frozenset({"KSEA"}),
    "ATLANTA_UNSPECIFIED_STATION": frozenset({"KATL"}),
    "DALLAS_UNSPECIFIED_STATION": frozenset({"KDAL", "KDFW"}),
    "BOSTON_UNSPECIFIED_STATION": frozenset({"KBOS"}),
    "DENVER_UNSPECIFIED_STATION": frozenset({"KDEN"}),
    "PHOENIX_UNSPECIFIED_STATION": frozenset({"KPHX"}),
    "LAS_VEGAS_UNSPECIFIED_STATION": frozenset({"KLAS"}),
    "SFO_UNSPECIFIED_STATION": frozenset({"KSFO"}),
    "HOUSTON_UNSPECIFIED_STATION": frozenset({"KHOU"}),
    "LONDON_UNSPECIFIED_STATION": frozenset({"EGLC", "EGLL"}),
    "PARIS_UNSPECIFIED_STATION": frozenset({"LFPB", "LFPG"}),
    "TOKYO_UNSPECIFIED_STATION": frozenset({"RJTT"}),
    "SEOUL_UNSPECIFIED_STATION": frozenset({"RKSI"}),
    "HK_UNSPECIFIED_STATION": frozenset({"HKO", "VHHH"}),
    "TORONTO_UNSPECIFIED_STATION": frozenset({"CYYZ"}),
    "BUENOS_AIRES_UNSPECIFIED_STATION": frozenset({"SAEZ"}),
    "JINAN_UNSPECIFIED_STATION": frozenset({"ZSJN"}),
    "ZHENGZHOU_UNSPECIFIED_STATION": frozenset({"ZHCC"}),
    "SHANGHAI_UNSPECIFIED_STATION": frozenset({"ZSPD"}),
    "BEIJING_UNSPECIFIED_STATION": frozenset({"ZBAA"}),
}
_EXTRA_CITY_ALLOWED_STATIONS: Tuple[Tuple[re.Pattern[str], FrozenSet[str]], ...] = (
    (re.compile(r"\bnew\s+york\b", re.I), frozenset({"KLGA", "KJFK", "KEWR", "KNYC"})),
    (re.compile(r"\baustin\b", re.I), frozenset({"KAUS"})),
    (re.compile(r"\bmunich\b", re.I), frozenset({"EDDM"})),
    (re.compile(r"\bberlin\b", re.I), frozenset({"EDDB"})),
    (re.compile(r"\bhelsinki\b", re.I), frozenset({"EFHK"})),
    (re.compile(r"\bamsterdam\b", re.I), frozenset({"EHAM"})),
    (re.compile(r"\bwarsaw\b", re.I), frozenset({"EPWA"})),
    (re.compile(r"\bmadrid\b", re.I), frozenset({"LEMD"})),
    (re.compile(r"\bmilan\b", re.I), frozenset({"LIMC"})),
    (re.compile(r"\bistanbul\b", re.I), frozenset({"LTFM"})),
    (re.compile(r"\bankara\b", re.I), frozenset({"LTAC"})),
    (re.compile(r"\btel\s+aviv\b", re.I), frozenset({"LLBG"})),
    (re.compile(r"\bcape\s+town\b", re.I), frozenset({"FACT"})),
    (re.compile(r"\bwellington\b", re.I), frozenset({"NZWN"})),
    (re.compile(r"\bsingapore\b", re.I), frozenset({"WSSS"})),
    (re.compile(r"\btaipei\b", re.I), frozenset({"RCSS"})),
    (re.compile(r"\bmanila\b", re.I), frozenset({"RPLL"})),
    (re.compile(r"\bbusan\b", re.I), frozenset({"RKPK"})),
    (re.compile(r"\bmexico\s+city\b", re.I), frozenset({"MMMX"})),
    (re.compile(r"\bpanama\s+city\b", re.I), frozenset({"MPMG"})),
    (re.compile(r"\bs[aã]o\s+paulo\b", re.I), frozenset({"SBGR"})),
    (re.compile(r"\bmoscow\b", re.I), frozenset({"UUWW"})),
    (re.compile(r"\blucknow\b", re.I), frozenset({"VILK"})),
    (re.compile(r"\bkarachi\b", re.I), frozenset({"OPKC"})),
    (re.compile(r"\bjeddah\b", re.I), frozenset({"OEJN"})),
    (re.compile(r"\bkuala\s+lumpur\b", re.I), frozenset({"WMKK"})),
    (re.compile(r"\bchengdu\b", re.I), frozenset({"ZUUU"})),
    (re.compile(r"\bwuhan\b", re.I), frozenset({"ZHHH"})),
    (re.compile(r"\bchongqing\b", re.I), frozenset({"ZUCK"})),
    (re.compile(r"\bguangzhou\b", re.I), frozenset({"ZGGG"})),
    (re.compile(r"\bshenzhen\b", re.I), frozenset({"ZGSZ"})),
    (re.compile(r"\bqingdao\b", re.I), frozenset({"ZSQD"})),
    (re.compile(r"\bdubai\b", re.I), frozenset({"OMDB"})),
    (re.compile(r"\bsydney\b", re.I), frozenset({"YSSY"})),
    (re.compile(r"\bfort\s+worth\b", re.I), frozenset({"KDFW"})),
    (re.compile(r"\bgatwick\b", re.I), frozenset({"EGKK"})),
    (re.compile(r"\bstansted\b", re.I), frozenset({"EGSS"})),
    (re.compile(r"\brome\b", re.I), frozenset({"LIRF", "LIRA"})),
    (re.compile(r"\bbarcelona\b", re.I), frozenset({"LEBL"})),
    (re.compile(r"\blisbon\b", re.I), frozenset({"LPPT"})),
    (re.compile(r"\bvienna\b", re.I), frozenset({"LOWW"})),
    (re.compile(r"\bz[uü]rich\b", re.I), frozenset({"LSZH"})),
    (re.compile(r"\boslo\b", re.I), frozenset({"ENGM"})),
    (re.compile(r"\bstockholm\b", re.I), frozenset({"ESSA", "ESSB"})),
    (re.compile(r"\bcopenhagen\b", re.I), frozenset({"EKCH"})),
    (re.compile(r"\bbrussels\b", re.I), frozenset({"EBBR"})),
    (re.compile(r"\bdublin\b", re.I), frozenset({"EIDW"})),
    (re.compile(r"\bprague\b", re.I), frozenset({"LKPR"})),
    (re.compile(r"\bbudapest\b", re.I), frozenset({"LHBP"})),
    (re.compile(r"\bathens\b", re.I), frozenset({"LGAV"})),
    (re.compile(r"\bfrankfurt\b", re.I), frozenset({"EDDF"})),
    (re.compile(r"\bhamburg\b", re.I), frozenset({"EDDH"})),
    (re.compile(r"\bmelbourne\b", re.I), frozenset({"YMML"})),
    (re.compile(r"\bbrisbane\b", re.I), frozenset({"YBBN"})),
    (re.compile(r"\bperth\b", re.I), frozenset({"YPPH"})),
    (re.compile(r"\bauckland\b", re.I), frozenset({"NZAA"})),
    (re.compile(r"\bmontreal\b", re.I), frozenset({"CYUL"})),
    (re.compile(r"\bvancouver\b", re.I), frozenset({"CYVR"})),
    (re.compile(r"\bottawa\b", re.I), frozenset({"CYOW"})),
    (re.compile(r"\bcalgary\b", re.I), frozenset({"CYYC"})),
    (re.compile(r"\bbangkok\b", re.I), frozenset({"VTBS", "VTBD"})),
    (re.compile(r"\bnew\s+delhi\b|\bdelhi\b", re.I), frozenset({"VIDP"})),
    (re.compile(r"\bmumbai\b", re.I), frozenset({"VABB"})),
    (re.compile(r"\briyadh\b", re.I), frozenset({"OERK"})),
    (re.compile(r"\bdoha\b", re.I), frozenset({"OTHH"})),
    (re.compile(r"\bcairo\b", re.I), frozenset({"HECA"})),
    (re.compile(r"\bwashington\b", re.I), frozenset({"KDCA", "KIAD"})),
    (re.compile(r"\bphiladelphia\b", re.I), frozenset({"KPHL"})),
    (re.compile(r"\bsan\s+diego\b", re.I), frozenset({"KSAN"})),
    (re.compile(r"\bcharlotte\b", re.I), frozenset({"KCLT"})),
    (re.compile(r"\bdetroit\b", re.I), frozenset({"KDTW"})),
    (re.compile(r"\bminneapolis\b", re.I), frozenset({"KMSP"})),
    (re.compile(r"\bportland\b", re.I), frozenset({"KPDX"})),
    (re.compile(r"\borlando\b", re.I), frozenset({"KMCO"})),
    (re.compile(r"\btampa\b", re.I), frozenset({"KTPA"})),
    (re.compile(r"\bnashville\b", re.I), frozenset({"KBNA"})),
    (re.compile(r"\bnew\s+orleans\b", re.I), frozenset({"KMSY"})),
    (re.compile(r"\bsalt\s+lake\s+city\b", re.I), frozenset({"KSLC"})),
    (re.compile(r"\bhonolulu\b", re.I), frozenset({"PHNL"})),
    (re.compile(r"\banchorage\b", re.I), frozenset({"PANC"})),
)
_WX_LOC_SLOT_RE = re.compile(
    r"(?:\b(?:in|at)\s+(?-i:(?P<loc1>[A-Z][a-zA-Z.'-]*(?:\s+[A-Z][a-zA-Z.'-]*){0,2}))"
    r"|\bWill\s+(?:the\s+)?(?-i:(?P<loc2>[A-Z][a-zA-Z.'-]*(?:\s+[A-Z][a-zA-Z.'-]*){0,2}))(?:'s)?\s+(?:highest|lowest|high|low|max(?:imum)?|min(?:imum)?|daily|temperature|precipitation|rainfall|snowfall))",
    re.I,
)
_WX_LOC_IGNORE_RE = re.compile(
    r"^(?:the|a|an|city|town|metro|area|region|place|location|site|airport|station|daily|official|weather|wunderground|nws|metar|usgs|tsa|noaa|highest|lowest|high|low|max|maximum|min|minimum|temperature|temp|precipitation|rainfall|snowfall|inches|degrees|fahrenheit|celsius|whole|local|time|et|edt|est|utc|gmt|bst|ct|cdt|cst|pt|pdt|pst|mt|mdt|mst|cet|cest|eet|eest|jst|kst|hkt|aest|aedt|nzst|nzdt|art|brt|sgt|trt|msk|ist|idt|gst|myt|pht|pkt|ast|jan|january|feb|february|mar|march|apr|april|may|jun|june|jul|july|aug|august|sep|sept|september|oct|october|nov|november|dec|december|monday|tuesday|wednesday|thursday|friday|saturday|sunday|today|tomorrow)$",
    re.I,
)

_MEASURABLE_AGENCY_MAP: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("USGS_EARTHQUAKE", re.compile(r"\b(?:usgs|earthquake\s+of\s+magnitude|magnitude\s+\d+(?:\.\d+)?\s+or\s+higher\s+earthquake)\b", re.I)),
    ("TSA_PASSENGERS", re.compile(r"\b(?:tsa\s+checkpoint|tsa\s+passengers|tsa\s+travel\s+numbers)\b", re.I)),
    ("NOAA_HURRICANE", re.compile(r"\b(?:named\s+storms?|category\s+[1-5]\s+hurricane|national\s+hurricane\s+center)\b", re.I)),
)

_TEMP_RANGE_RE = re.compile(
    r"(?P<lo>-?\d+(?:\.\d+)?)\s*(?:°\s*[fc]|degrees?\s+(?:fahrenheit|celsius))?\s*(?:to|[-–—]|and)\s*(?P<hi>-?\d+(?:\.\d+)?)\s*(?:°\s*|degrees?\s+)?(?P<unit>fahrenheit|celsius|[fc])(?=\W|$)",
    re.IGNORECASE,
)
_WX_PRE_WORDS = (
    r"greater\s+than\s+or\s+equal\s+to|equal\s+to\s+or\s+(?:above|higher|greater|more)|at\s+or\s+above|"
    r"less\s+than\s+or\s+equal\s+to|equal\s+to\s+or\s+(?:below|lower|less)|at\s+or\s+below|"
    r"strictly\s+(?:above|over|greater\s+than|higher\s+than|more\s+than|below|under|less\s+than|lower\s+than)|"
    r"at\s+least|at\s+most|above|over|higher\s+than|greater\s+than|more\s+than|exceed(?:s)?|"
    r"below|under|less\s+than|lower\s+than"
)
_WX_ANY_INEQ_KW_RE = re.compile(
    r">=|<=|≥|≤|>|<|\+|"
    r"\b(?:or\s+(?:higher|above|more|greater|lower|below|less|over|under|up|down|beyond)|"
    r"and\s+(?:up|down|higher|lower|above|below|over|under|more|less|greater)|"
    r"(?:up|down)wards?\s+of|at\s+or\s+(?:above|below|higher|lower|over|under)|"
    r"at\s+(?:least|most)|no\s+(?:less|more|higher|lower|fewer|greater)|"
    r"minimum|maximum|above|over|below|under|higher|greater|more|less|lower|fewer|beyond|strictly|"
    r"warmer|hotter|cooler|colder|chillier|topp(?:ed|ing)|surpass(?:es|ed|ing)?|"
    r"exceed(?:s|ed|ing)?|reach(?:es|ed|ing)?|hit(?:s|ting)?|touch(?:es|ed|ing)?|"
    r"dip(?:s|ped|ping)?|drop(?:s|ped|ping)?|ris(?:e|es|ing)|rose|fall(?:s|ing)?|fell|"
    r"equal\s+to|exclud(?:e|es|ed|ing)|exclusiv\w*|not\s+includ(?:e|es|ed|ing)|not\s+inclusive|non[-\s]?inclusive)\b",
    re.IGNORECASE,
)


def _wx_strip_for_ineq_check(txt_in: str) -> str:
    s = re.sub(r"https?://\S+", " ", _canon_desc_text_for_guards(txt_in or ""))
    s = _TZ_SIGNED_OFFSET_RE.sub(" ", s)
    s = re.sub(r"\b(?:highest|lowest|high|low|max(?:imum)?|min(?:imum)?)\s+temp(?:erature)?\b", " ", s, flags=re.I)
    return s


def _wx_desc_has_ineq_or_threshold(desc_txt: str) -> bool:
    s = re.sub(r"https?://\S+", " ", _canon_desc_text_for_guards(desc_txt or ""))
    s = " ".join(
        cl for cl in re.split(r"(?<!\d)\.(?!\d)|[!?;\n]", s)
        if cl.strip() and not _DESC_CANON_CANCEL_BOILERPLATE_RE.match(cl)
    )
    s = _wx_strip_for_ineq_check(s)
    return bool(
        _WX_ANY_INEQ_KW_RE.search(s)
        or _TEMP_RANGE_RE.search(s)
        or _PRECIP_THRESHOLD_RE.search(s)
        or re.search(r"-?\d+(?:\.\d+)?\s*(?:°\s*[fc]|[fc])?\s+(?:or|to|[-–—])\s+-?\d+", s, re.I)
    )
_WX_DESC_WHITELIST_WORDS: FrozenSet[str] = frozenset(
    {
        # Agencies / oracles / airports / cities / stations
        "noaa", "weather", "underground", "wunderground", "nws", "national", "service", "metar",
        "t-group", "t", "group", "awc", "aviation", "center", "usgs", "tsa", "hurricane",
        "official", "daily", "summary", "observation", "observations", "report", "reports", "data", "station", "airport", "fact", "sheet", "sensor",
        "city",
        # Precision / units / measurements
        "measured", "tenths", "tenth", "hundredths", "hundredth", "of", "a", "an", "the",
        "degree", "degrees", "celsius", "fahrenheit", "centigrade", "f", "c", "whole",
        "nearest", "integer", "rounded", "rounding", "one", "two", "decimal", "place", "places",
        "precision", "half", "half-degree", "half-degrees", "inches", "inch", "in", "mm", "cm",
        "reading", "value", "temp", "temperature", "high", "highest", "low", "lowest",
        "max", "maximum", "min", "minimum", "precipitation", "rainfall", "snowfall",
        # Resolution / predicates / cutoffs / TZ / dates
        "via", "per", "based", "on", "according", "to", "as", "for", "at", "by", "from", "with",
        "time", "local", "settlement", "resolves", "resolve", "resolved", "settles", "settle",
        "settled", "counts", "count", "counted", "pays", "pay", "paid", "out", "yields",
        "yield", "yielded", "returns", "return", "returned", "redeems", "redeem", "redeemed",
        "worth", "yes", "no", "true", "this", "market", "markets", "will",
        "shall", "does", "do", "if", "is", "are", "be", "was", "were", "remains", "between",
        "and", "or", "least", "most", "above", "over", "higher", "greater", "more", "below",
        "under", "lower", "less", "than", "exceed", "exceeds", "equal", "equals", "strictly", "exact", "exactly", "unless",
        "inclusive", "exclusive", "excluded", "excluding", "not", "including", "included",
        "non-inclusive", "recorded", "any", "point", "before", "midnight", "noon",
        "note", "however", "am", "pm",
        "et", "est", "edt", "utc", "gmt", "bst", "ct", "cst", "cdt", "pt", "pst", "pdt",
        "mt", "mst", "mdt", "cet", "cest", "eet", "eest", "jst", "kst", "hkt", "sgt", "aest", "aedt",
        "jan", "january", "feb", "february", "mar", "march", "apr", "april", "may", "jun",
        "june", "jul", "july", "aug", "august", "sep", "sept", "september", "oct", "october",
        "nov", "november", "dec", "december",
    }
)


def _wx_strip_self_bracket_desc(desc_txt: str, *, lo_v: float, hi_v: float, unit: str) -> str:
    """
    `reviewer_3` #5: Strip ONLY exact clean self-bracket restatement clauses for THIS `WX RANGE` market
    (e.g. `"72-73°F resolves YES."`, `"Resolves YES if temperature is between 72°F and 73°F."`),
    never stripping clauses with exclusions, inequalities, wrong bounds, or mixed units.
    """
    s = _canon_desc_text_for_guards(desc_txt or "")
    if not s:
        return ""
    _lo_s = str(int(round(lo_v))) if abs(lo_v - round(lo_v)) < 1e-9 else f"{lo_v:.6f}".rstrip("0").rstrip(".")
    _hi_s = str(int(round(hi_v))) if abs(hi_v - round(hi_v)) < 1e-9 else f"{hi_v:.6f}".rstrip("0").rstrip(".")
    _lo_p = rf"{re.escape(_lo_s)}(?:\.0+)?" if "." not in _lo_s else rf"{re.escape(_lo_s)}0*"
    _hi_p = rf"{re.escape(_hi_s)}(?:\.0+)?" if "." not in _hi_s else rf"{re.escape(_hi_s)}0*"
    _u_pat = (
        r"(?:°\s*(?:f|fahrenheit)|degrees?\s+fahrenheit|f)"
        if unit == "F"
        else r"(?:°\s*(?:c|celsius|centigrade)|degrees?\s+(?:celsius|centigrade)|c)"
    )
    _rng_self_re = re.compile(
        rf"^(?:(?:note\s*:\s*)?(?:this\s+market\s+)?(?:will\s+)?(?:resolv(?:e|es|ed)|settl(?:e|es|ed))\s+(?:as\s+|to\s+)?yes\s+if\s+"
        rf"(?:the\s+)?(?:(?:highest|lowest|high|low|max(?:imum)?|min(?:imum)?)\s+)?temp(?:erature)?\s+(?:is|are|will\s+be)\s+"
        rf"(?:between\s+)?{_lo_p}(?:\s*{_u_pat})?\s*(?:and|to|[-–—])\s*{_hi_p}\s*{_u_pat}(?=\W|$)"
        rf"|(?:note\s*:\s*)?(?:this\s+market\s+)?(?:will\s+)?(?:resolv(?:e|es|ed)|settl(?:e|es|ed))\s+(?:as\s+|to\s+)?yes\s+if\s+"
        rf"(?:between\s+)?{_lo_p}(?:\s*{_u_pat})?\s*(?:and|to|[-–—])\s*{_hi_p}\s*{_u_pat}(?=\W|$)"
        rf"|{_lo_p}(?:\s*{_u_pat})?\s*(?:and|to|[-–—])\s*{_hi_p}\s*{_u_pat}(?:\s+(?:will\s+)?(?:resolv(?:e|es|ed)|settl(?:e|es|ed))\s+(?:as\s+|to\s+)?yes)?)$",
        re.I,
    )
    kept: List[str] = []
    for raw_cl in re.split(r"(?<!\d)\.(?!\d)|[!?\n;]", s):
        cs = raw_cl.strip(" ,")
        if not cs:
            continue
        if _rng_self_re.match(cs):
            continue
        kept.append(cs)
    return ". ".join(kept)


def _wx_field_passes_true_positive_whitelist(
    txt_in: str,
    *,
    allow_val_pats: Sequence[str] = (),
    station_code: str = "",
    station_explicit: bool = True,
    is_desc: bool = True,
    expected_comp: str = "",
) -> bool:
    """
    Unified 4-Field True Positive Whitelist for Weather contracts (`question`, `group_item_title`, `event_title`, `description`):
      - Strips ONLY exact canonical cancel boilerplate (when `is_desc=True`) and URLs.
      - Every remaining clause MUST contain ONLY whitelisted WX oracle/precision/boundary/cutoff tokens,
        this market's own station/city identifiers, this market's own threshold/bracket numbers,
        and ZERO `%`, `¢`, stray `$`, stray `/`, Unicode fractions (`[\u00bc-\u00be\u2150-\u215e]`),
        or stray math/comparison operators (`!=`, `<>`, `==`, `≠`, `≈`, `~`, `±`, `∓`, `¬`, `=`, `<`, `>`, `≤`, `≥`, etc.).
    """
    s = _canon_desc_text_for_guards(txt_in or "")
    if not s:
        return True
    s_no_url = re.sub(r"https?://\S+", " ", s)
    for cl in _iter_desc_clauses_with_parens(s_no_url):
        if is_desc and _DESC_CANON_CANCEL_BOILERPLATE_RE.match(cl):
            continue
        if is_desc and re.match(
            r"^\s*(?:note\s*:\s*)?(?:this\s+market\s+)?(?:will\s+)?(?:resolv(?:e|es|ed)|settl(?:e|es|ed))\s+(?:as\s+|to\s+)?no\s+otherwise\s*$",
            cl,
            re.I,
        ):
            continue
        if is_desc and _is_unconditioned_outcome_fragment_dls(cl, allow_obs_spec=False):
            return False
        if is_desc and allow_val_pats and any(re.search(vp, cl, re.I) for vp in allow_val_pats):
            if (
                not _DLS_OUTCOME_OR_VERB_RE.search(cl)
                and not _DLS_NON_OUTCOME_FRAG_COMP_RE.search(cl)
            ):
                return False
        cl_w = cl
        cl_w = re.sub(r"\bnoaa\s*/\s*wunderground\b", " ", cl_w, flags=re.I)
        if station_code:
            cl_w = re.sub(rf"\b{re.escape(station_code)}\b", " ", cl_w, flags=re.I)
            for _iata_c, _iata_p in _IATA_OR_FACILITY_CONFLICT_MAP:
                if _iata_c == station_code:
                    cl_w = _iata_p.sub(" ", cl_w)
            for _ag_c, _ag_p in _MEASURABLE_AGENCY_MAP:
                if _ag_c == station_code:
                    cl_w = _ag_p.sub(" ", cl_w)
            for _sc, _spat in _EXPLICIT_FACILITY_STATION_MAP:
                if _sc == station_code:
                    cl_w = _spat.sub(" ", cl_w)
            for _ct, _cpat in _BARE_CITY_FALLBACK_MAP:
                if station_code == _ct or station_code in _BARE_CITY_ALLOWED_STATIONS.get(_ct, frozenset()):
                    cl_w = _cpat.sub(" ", cl_w)
            for _ecpat, _allowed_icaos in _EXTRA_CITY_ALLOWED_STATIONS:
                if station_code in _allowed_icaos:
                    cl_w = _ecpat.sub(" ", cl_w)
        if (not is_desc) and (not station_explicit):
            if cl.strip() in {"ZONE", "ZERO", "KING", "REAL", "REST", "EDGE"}:
                continue
            cl_w = re.sub(r"\(\s*(?-i:ZONE|ZERO|KING|REAL|REST|EDGE)\s*\)", " ", cl_w)
        if re.search(r"\bbefore\s+(?!midnight\b)", cl_w, re.I):
            return False
        cl_w = _dls_strip_expected_comp_pats(
            cl_w,
            allow_val_pats,
            expected_comp=expected_comp,
            lower_inclusive=True,
            upper_inclusive=True,
        )
        if is_desc:
            cl_w = re.sub(
                r"\b(?:resolv(?:e|es|ed)|settl(?:e|es|ed)|count(?:s|ed)?|pa(?:y|ys|id)(?:\s+out)?|"
                r"yield(?:s|ed)?|return(?:s|ed)?|redeem(?:s|ed)?|worth|is|are|be|will\s+be|remains?)\s+"
                r"(?:(?:as|to|at|for)\s+)?\$?0(?:\.0+)?(?![\d.])",
                " ",
                cl_w,
                flags=re.I,
            )
            cl_w = re.sub(
                r"\b(?:pa(?:y|ys|id)(?:\s+out)?|yield(?:s|ed)?|return(?:s|ed)?|redeem(?:s|ed)?|"
                r"settl(?:e|es|ed)(?:\s+(?:at|for|as|to))?|resolv(?:e|es|ed)(?:\s+(?:at|for|as|to))?)\s+"
                r"(?:zero|50-50)\b",
                " ",
                cl_w,
                flags=re.I,
            )
            cl_w = re.sub(r"(?:[:=]|->|=>)\s*\$?0(?:\.0+)?(?![\d.])", " ", cl_w, flags=re.I)
            cl_w = re.sub(r"(?:->|=>)\s*(?:yes|no|true|false|zero|\$?[01](?:\.0+)?)(?=\W|$)", " ", cl_w, flags=re.I)
        if re.search(r"[%¢$/+\u00bc-\u00be\u2150-\u215e\u2200-\u22ff\u2a00-\u2aff\u2030-\u2031\u00b2\u00b3\u00b9\u2070-\u209f~±∓¬×÷^*=<>≤≥]|!=|<>|==", cl_w) or re.search(r"\bpercent(?:age)?\b", cl_w, re.I):
            return False
        cl_w = re.sub(r"\b0\.\d+\s*(?:°\s*(?:[fc]|fahrenheit|celsius)?|degrees?\s*(?:fahrenheit|celsius)?|[fc](?=\W|$))", " ", cl_w, flags=re.I)
        cl_w = re.sub(r"\b[12]\s+decimal\s+places?\b", " ", cl_w, flags=re.I)
        cl_w = re.sub(rf"(?<![.\d])\b\d{{1,2}}:\d{{2}}(?::\d{{2}})?\s*(?:a\.?m\.?|p\.?m\.?)?(?=\b|{_TZ_ABBR_PAT}\b)", " ", cl_w, flags=re.I)
        cl_w = re.sub(rf"(?<![.\d])\b\d{{1,2}}\.\d{{2}}\s*(?:a\.?m\.?|p\.?m\.?)(?=\b|{_TZ_ABBR_PAT}\b)", " ", cl_w, flags=re.I)
        if not is_desc:
            cl_w = re.sub(
                rf"(?<![.\d])\b(?:[01]?\d|2[0-3])\.[0-5]\d(?=\s*{_TZ_ABBR_PAT}\b)",
                " ",
                cl_w,
                flags=re.I,
            )
        cl_w = re.sub(rf"(?<![.\d])\b\d{{1,2}}\s*(?:a\.?m\.?|p\.?m\.?)(?=\b|{_TZ_ABBR_PAT}\b)", " ", cl_w, flags=re.I)
        cl_w = re.sub(r"\b20\d{2}-\d{2}-\d{2}\b", " ", cl_w)
        cl_w = re.sub(rf"\b{_WX_MO_PAT}\.?\s+\d{{1,2}}(?:st|nd|rd|th)?(?:,?\s*20\d{{2}})?\b", " ", cl_w, flags=re.I)
        cl_w = re.sub(rf"\b\d{{1,2}}(?:st|nd|rd|th)?\s+(?:of\s+)?{_WX_MO_PAT}\.?(?:,?\s*20\d{{2}})?\b", " ", cl_w, flags=re.I)
        cl_w = re.sub(r"\b20\d{2}\b", " ", cl_w)
        if re.search(r"\d", cl_w):
            return False
        for tok in re.findall(r"[a-zA-Z]+(?:['’\-][a-zA-Z]+)*", cl_w):
            tl = tok.lower().replace("’", "'")
            if tl in _WX_DESC_WHITELIST_WORDS:
                continue
            return False
    return True


def _wx_desc_passes_true_positive_whitelist(
    desc_txt: str,
    *,
    allow_val_pats: Sequence[str] = (),
    station_code: str = "",
) -> bool:
    return _wx_field_passes_true_positive_whitelist(
        desc_txt,
        allow_val_pats=allow_val_pats,
        station_code=station_code,
        is_desc=True,
    )


_WX_MO_PAT = r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
_WX_NON_ON_DEADLINE_CUE_RE = re.compile(
    rf"\b(?:by|before|prior\s+to|until|thru|through|within|during|throughout|between|from|as\s+of|starting|beginning|ending)\s+"
    rf"(?:the\s+)?(?:{_WX_MO_PAT}|20\d{{2}}|\d{{1,2}}[/-]\d{{1,2}}|tomorrow|today|the\s+end\s+of|end\s+of|week|month|weekend|\d+\s+(?:days?|hours?|weeks?|months?)|"
    rf"(?:mon|tues|wednes|thurs|fri|satur|sun)day|\d{{1,2}}:\d{{2}}|\d{{1,2}}\s*(?:a\.?m\.?|p\.?m\.?)|this|next|last)"
    rf"|\b(?:(?:this|next|last)\s+(?:week|month|weekend)|week\s+of)\b"
    rf"|\b{_WX_MO_PAT}\s+\d{{1,2}}(?:st|nd|rd|th)?\s*(?:to|through|thru|[-–—])\s*(?:{_WX_MO_PAT}\s+)?\d{{1,2}}(?:st|nd|rd|th)?\b"
    rf"|\b\d{{1,2}}(?:st|nd|rd|th)?\s*(?:to|through|thru|[-–—])\s*\d{{1,2}}(?:st|nd|rd|th)?\s+{_WX_MO_PAT}\b",
    re.IGNORECASE,
)
_TEMP_THRESHOLD_RE = re.compile(
    r"(?:(?P<pre>>=|<=|≥|≤|>|<|\b(?:" + _WX_PRE_WORDS + r"))\s*)?"
    r"(?P<val>-?\d+(?:\.\d+)?)\s*(?:°\s*|degrees?\s+)(?P<unit>fahrenheit|celsius|[fc])(?=\W|$)"
    r"(?:\s*(?P<post>\+|or\s+(?:higher|above|more|greater|lower|below|less)))?",
    re.IGNORECASE,
)
_TEMP_NO_DEGREE_THRESH_RE = re.compile(
    r"(?:(?P<pre>(?:>=|<=|≥|≤|>|<)\s*|\b(?:" + _WX_PRE_WORDS + r")\s+))?"
    r"(?P<val>-?\d+(?:\.\d+)?)\s*(?P<unit>[fc])(?=\b|\+)"
    r"(?:\s*(?P<post>\+|or\s+(?:higher|above|more|greater|lower|below|less)))?",
    re.IGNORECASE,
)
_PRECIP_THRESHOLD_RE = re.compile(
    r"(?:(?P<pre>>=|<=|≥|≤|>|<|\b(?:" + _WX_PRE_WORDS + r"))\s*)?"
    r"(?P<val>\d+(?:\.\d+)?)\s*(?P<unit>inches|inch|in\.|mm|cm)(?=\W|$)"
    r"(?:\s*(?P<post>\+|or\s+(?:higher|above|more|greater|lower|below|less)))?",
    re.IGNORECASE,
)
_ON_DATE_RE = re.compile(
    r"\bon\s+(?P<m>[a-z]+)\s+(?P<d>\d{1,2})(?:,?\s*(?P<y>20\d{2}))?\b|\bon\s+(?P<iso>20\d{2}-\d{2}-\d{2})\b",
    re.IGNORECASE,
)
_MONTH_ONLY_WEATHER_RE = re.compile(
    r"\bin\s+(?P<m>jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?(?:\s*,?\s*(?P<y>20\d{2}))?\b",
    re.IGNORECASE,
)
_WX_BARE_DATE_RE = re.compile(
    rf"\b{_WX_MO_PAT}\.?\s+\d{{1,2}}(?:st|nd|rd|th)?\b"
    rf"|\b\d{{1,2}}(?:st|nd|rd|th)?\s+(?:of\s+)?{_WX_MO_PAT}\b"
    rf"|\b20\d{{2}}-\d{{2}}-\d{{2}}\b"
    rf"|\b\d{{1,2}}/\d{{1,2}}(?:/\d{{2,4}})?\b",
    re.IGNORECASE,
)

# `D-006`: Unverified integer-METAR rounding cushion (`±0.55°C` == `±0.99°F`)
D006_UNVERIFIED_SENSOR_CUSHION_C: float = 0.55
D006_UNVERIFIED_SENSOR_CUSHION_F: float = 0.99


@dataclass(frozen=True)
class MetarObservationSnapshot:
    """
    External station observation input (strictly verification-only per Section 6 Family H & `D-006`):
      - `has_dollar_maintenance_flag`: True when raw METAR ends with or contains `$` (ASOS hardware maintenance needed).
      - `has_exact_tenths_t_group`: True ONLY when verified `RMK T0...` tenths group is present (`±0.05°C` precision);
        otherwise `±0.55°C` (`±0.99°F`) rounding cushion is mandatory!
      - `is_speci_or_corrected`: True on unverified `SPECI` / `COR` transient reports (blocked by `D-006`).
    """
    station_icao: str
    local_date_iso: str
    observed_high: Optional[float] = None
    observed_low: Optional[float] = None
    unit: str = "F"  # "F" | "C"
    raw_metar: str = ""
    has_dollar_maintenance_flag: bool = False
    has_exact_tenths_t_group: bool = False
    is_speci_or_corrected: bool = False
    day_window_closed: bool = False


@dataclass(frozen=True)
class ParsedWeatherContract:
    market: CanonicalBinaryMarket
    station_or_agency: str
    station_explicit: bool
    local_date_iso: str
    metric_kind: str   # "TEMP_HIGH" | "TEMP_LOW" | "PRECIPITATION" | "RAINFALL" | "SNOWFALL" | "MEASURABLE"
    unit: str          # "F" | "C" | "IN" | "MM" | "CM"
    comparator: str    # "RANGE" | "GTE" | "GT" | "LTE" | "LT" | "EXACT"
    low_val: float
    high_val: Optional[float]
    is_integer_unit_oracle: bool
    clock_sig: Optional[str] = None


def _parse_local_weather_date(m: CanonicalBinaryMarket) -> Optional[str]:
    all_wx_dt_txt = f"{m.question or ''} {m.event_title or ''} {m.group_item_title or ''}"
    if _WX_NON_ON_DEADLINE_CUE_RE.search(all_wx_dt_txt):
        return None
    desc_dt_clean = re.sub(r"https?://\S+", " ", _canon_desc_text_for_guards(_normalize_polymarket_metar_weather_desc(m.description or "")))
    desc_dt_clean = " ".join(
        cl for cl in re.split(r"(?<!\d)\.(?!\d)|[!?;\n]", desc_dt_clean)
        if cl.strip() and not _DESC_CANON_CANCEL_BOILERPLATE_RE.match(cl)
    )
    if desc_dt_clean and re.search(
        rf"\b(?:by|before|prior\s+to|until|thru|through|within|during|throughout|between|from|as\s+of|starting|beginning|ending)\s+"
        rf"(?:the\s+)?(?:{_WX_MO_PAT}|20\d{{2}}|\d{{1,2}}[/-]\d{{1,2}}|tomorrow|today|the\s+end\s+of|end\s+of|week|month|weekend|\d+\s+(?:days?|weeks?|months?)|this|next|last)"
        rf"|\b(?:(?:this|next|last)\s+(?:week|month|weekend)|week\s+of)\b"
        rf"|\b{_WX_MO_PAT}\.?\s+\d{{1,2}}(?:st|nd|rd|th)?\s*(?:to|through|thru|[-–—]|and)\s*(?:{_WX_MO_PAT}\.?\s+)?\d{{1,2}}(?:st|nd|rd|th)?\b"
        rf"|\b\d{{1,2}}(?:st|nd|rd|th)?\s*(?:to|through|thru|[-–—]|and)\s*\d{{1,2}}(?:st|nd|rd|th)?\s+{_WX_MO_PAT}\b",
        desc_dt_clean,
        re.I,
    ):
        return None
    exact_dts: Set[str] = set()
    month_dts: Set[str] = set()
    for blob in (m.question, m.group_item_title, m.event_title):
        if not blob:
            continue
        for md in _ON_DATE_RE.finditer(blob):
            if md.group("iso"):
                exact_dts.add(md.group("iso"))
                continue
            mon_s = (md.group("m") or "").lower().rstrip(".")
            if mon_s in _MONTH_NUMS:
                mon = _MONTH_NUMS[mon_s]
                day = int(md.group("d"))
                yr = int(md.group("y")) if md.group("y") else (
                    datetime.fromtimestamp(m.end_ts, tz=timezone.utc).year if m.end_ts else 2026
                )
                try:
                    exact_dts.add(date(yr, mon, day).isoformat())
                except ValueError:
                    return None
        for mm in _MONTH_ONLY_WEATHER_RE.finditer(blob):
            mon_s = (mm.group("m") or "").lower().rstrip(".")
            if mon_s in _MONTH_NUMS:
                mon = _MONTH_NUMS[mon_s]
                yr = int(mm.group("y")) if mm.group("y") else (
                    datetime.fromtimestamp(m.end_ts, tz=timezone.utc).year if m.end_ts else 2026
                )
                month_dts.add(f"{yr:04d}-{mon:02d}-MONTH")
    if desc_dt_clean:
        ref_yr_wx = datetime.fromtimestamp(m.end_ts, tz=timezone.utc).year if m.end_ts else 2026
        for _wdm in re.finditer(rf"\b(?P<iso>20\d{{2}}-\d{{2}}-\d{{2}})\b|\b(?P<m>{_WX_MO_PAT})\.?\s+(?P<d>\d{{1,2}})(?:st|nd|rd|th)?(?:,?\s*(?P<y>20\d{{2}}))?\b|\b(?P<d2>\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?(?P<m2>{_WX_MO_PAT})\.?(?:,?\s*(?P<y2>20\d{{2}}))?\b", desc_dt_clean, re.I):
            if _wdm.group("iso"):
                exact_dts.add(_wdm.group("iso"))
            else:
                ms_w = (_wdm.group("m") or _wdm.group("m2") or "").lower().rstrip(".")
                if ms_w in _MONTH_NUMS:
                    try:
                        yr_w = int(_wdm.group("y") or _wdm.group("y2") or ref_yr_wx)
                        exact_dts.add(date(yr_w, _MONTH_NUMS[ms_w], int(_wdm.group("d") or _wdm.group("d2"))).isoformat())
                    except ValueError:
                        return None
        desc_no_day_wx = re.sub(rf"\b(?:{_WX_MO_PAT})\.?\s+\d{{1,2}}(?:st|nd|rd|th)?(?:,?\s*20\d{{2}})?\b|\b\d{{1,2}}(?:st|nd|rd|th)?\s+(?:of\s+)?(?:{_WX_MO_PAT})\.?(?:,?\s*20\d{{2}})?\b", " ", desc_dt_clean, flags=re.I)
        for _wmm in re.finditer(rf"\bin\s+(?:(?-i:(?P<may>May))|(?P<m>{_WX_MO_PAT}))\.?(?:\s*,?\s*(?P<y>20\d{{2}}))?\b", desc_no_day_wx, re.I):
            ms_wm = (_wmm.group("may") or _wmm.group("m") or "").lower().rstrip(".")
            if ms_wm == "may" and not _wmm.group("may") and not _wmm.group("y"):
                continue
            if ms_wm in _MONTH_NUMS:
                yr_wm = int(_wmm.group("y") or ref_yr_wx)
                month_dts.add(f"{yr_wm:04d}-{_MONTH_NUMS[ms_wm]:02d}-MONTH")
        if re.search(r"\b\d{1,2}/\d{1,2}(?:/\d{2,4})?\b", desc_dt_clean):
            return None
    if len(exact_dts) > 1 or len(month_dts) > 1:
        return None
    if _WX_BARE_DATE_RE.search(_ON_DATE_RE.sub(" ", all_wx_dt_txt)):
        return None
    if exact_dts and month_dts:
        return None
    if exact_dts:
        return next(iter(exact_dts))
    if month_dts:
        return next(iter(month_dts))
    if m.end_ts:
        _, tz_iana = extract_timezone_signature(m)
        return datetime.fromtimestamp(m.end_ts, tz=resolve_tz(tz_iana)).date().isoformat()
    return None


def _normalize_polymarket_metar_weather_desc(desc_raw: str) -> str:
    """
    Strictly normalizes Polymarket's verbatim official AviationWeather METAR daily temperature
    boilerplate (both °F and °C cities, highest & lowest temperature) so `9/5`, `18/12`, and
    `rounded up ... half` in the Celsius-to-Fahrenheit conversion prose never falsely trip
    non-binary payout guards, while preserving 100% fail-closed rejection on ANY extra,
    modified, or adversarial clause!
    """
    if not desc_raw:
        return desc_raw
    s = _canon_desc_text_for_guards(desc_raw)
    s_l = s.lower()
    if "aviationweather.gov" not in s_l or "hourly temperature remark of any routine (metar) observation" not in s_l:
        return desc_raw
    m_lead = re.search(
        r"this\s+market\s+will\s+resolve\s+to\s+the\s+temperature\s+range\s+that\s+contains\s+the\s+"
        r"(?P<ext>highest|lowest)\s+temperature\s+reported\s+at\s+(?P<stn>[^.\n]{3,90}\((?P<icao>[a-z0-9]{4})\))\s+on\s+"
        r"(?P<dy>\d{1,2})\s+(?P<mo>[a-z]{3,9})\s+'?(?P<yr>\d{2,4})\.",
        s,
        re.I,
    )
    if not m_lead:
        return desc_raw
    ext_w = m_lead.group("ext").lower()
    stn_s = m_lead.group("stn").strip()
    icao_u = m_lead.group("icao").upper()
    _mo_map_wx = {
        "jan": "January", "feb": "February", "mar": "March", "apr": "April", "may": "May", "jun": "June",
        "jul": "July", "aug": "August", "sep": "September", "oct": "October", "nov": "November", "dec": "December",
    }
    mo_full = _mo_map_wx.get(m_lead.group("mo").strip().lower()[:3], m_lead.group("mo").strip())
    yr_raw = m_lead.group("yr").strip()
    yr_full = f"20{yr_raw}" if len(yr_raw) == 2 else yr_raw
    dt_s = f"{mo_full} {int(m_lead.group('dy'))}, {yr_full}"
    out = s[: m_lead.start()] + f"This market resolves to the {ext_w} temperature in whole degrees at {icao_u} on {dt_s}." + s[m_lead.end() :]
    metar_pats = (
        rf"the\s+qualifying\s+value\s+is\s+the\s+{ext_w}\s+temperature\s+reported\s+in\s+the\s+hourly\s+temperature\s+remark\s+of\s+any\s+routine\s+\(metar\)\s+observation\s+for\s+{re.escape(stn_s)}\s+on\s+that\s+date,\s+in\s+tenths\s+of\s+a\s+degree\s+celsius\s+as\s+reported\.\s+a\s+report\s+whose\s+line\s+begins\s+with\s+speci\s+is\s+a\s+special\s+observation\s+and\s+does\s+not\s+count\.\s+every\s+other\s+report\s+is\s+routine,\s+including\s+one\s+issued\s+off\s+the\s+nominal\s+hour\s+and\s+one\s+that\s+carries\s+no\s+metar\s+or\s+speci\s+label\.",
        r"for\s+how\s+to\s+read\s+the\s+metar\s+report,\s+see:\s+https?://\S+",
        r"the\s+hourly\s+temperature\s+remark\s+is\s+the\s+group\s+beginning\s+with\s+the\s+letter\s+t\s+followed\s+by\s+exactly\s+eight\s+digits\.\s+after\s+the\s+t,\s+one\s+digit\s+for\s+sign\s+\(0\s+positive,\s+1\s+negative\)\s+and\s+three\s+for\s+tenths\s+of\s+a\s+degree\s+celsius\s+give\s+the\s+temperature;\s+the\s+following\s+four\s+are\s+the\s+dew\s+point\s+and\s+are\s+not\s+used\.\s+t01390133\s+is\s+13\.9°c;\s+t10171022\s+is\s+-1\.7°c\.",
        r"if\s+a\s+routine\s+observation\s+does\s+not\s+carry\s+the\s+hourly\s+temperature\s+remark,\s+the\s+temperature\s+group\s+in\s+the\s+body\s+of\s+that\s+observation\s+governs\s+for\s+that\s+observation,\s+in\s+whole\s+degrees\s+celsius\s+as\s+reported\.\s+it\s+appears\s+as\s+temperature\s+and\s+dew\s+point\s+separated\s+by\s+a\s+slash,\s+with\s+m\s+marking\s+a\s+negative\s+value:\s+18/12\s+is\s+18°c;\s+m11/m17\s+is\s+-11°c\.\s+an\s+observation\s+that\s+reports\s+no\s+temperature\s+in\s+either\s+place\s+is\s+disregarded\.",
        r"each\s+market\s+in\s+this\s+event\s+states\s+its\s+range\s+in\s+whole\s+degrees\s+fahrenheit\.\s+the\s+qualifying\s+value\s+is\s+converted\s+using\s+°f\s*=\s*°c\s*[×x*]\s*9/5\s*\+\s*32\s+and\s+rounded\s+to\s+the\s+nearest\s+whole\s+degree,\s+with\s+a\s+value\s+ending\s+in\s+exactly\s+half\s+rounded\s+up\s+to\s+the\s+next\s+higher\s+whole\s+degree,\s+and\s+that\s+whole\s+fahrenheit\s+value\s+determines\s+which\s+range\s+contains\s+it\.\s+for\s+example,\s+18\.3°c\s+is\s+64\.94°f\s+and\s+counts\s+as\s+65°f;\s+17\.8°c\s+is\s+64\.04°f\s+and\s+counts\s+as\s+64°f;\s+19°c\s+is\s+66\.2°f\s+and\s+counts\s+as\s+66°f;\s+-22\.5°c\s+is\s+exactly\s+-8\.5°f\s+and\s+counts\s+as\s+-8°f\.",
        r"each\s+market\s+in\s+this\s+event\s+states\s+its\s+range\s+in\s+whole\s+degrees\s+celsius\.\s+the\s+qualifying\s+value\s+is\s+rounded\s+to\s+the\s+nearest\s+whole\s+degree,\s+with\s+a\s+value\s+ending\s+in\s+exactly\s+half\s+rounded\s+up\s+to\s+the\s+next\s+higher\s+whole\s+degree,\s+and\s+that\s+whole\s+celsius\s+value\s+determines\s+which\s+range\s+contains\s+it\.\s+for\s+example,\s+13\.9°c\s+counts\s+as\s+14°c;\s+17\.4°c\s+counts\s+as\s+17°c;\s+16\.5°c\s+counts\s+as\s+17°c;\s+-1\.7°c\s+counts\s+as\s+-2°c;\s+-8\.5°c\s+counts\s+as\s+-8°c\.",
        r"an\s+observation\s+counts\s+if\s+its\s+time\s+stamp,\s+converted\s+to\s+the\s+station's\s+local\s+time\s+\(including\s+any\s+daylight-saving\s+shift\s+in\s+effect\),\s+falls\s+on\s+the\s+observation\s+date\.",
        r"this\s+market\s+will\s+resolve\s+at\s+the\s+issuance\s+of\s+the\s+first\s+metar\s+observation\s+for\s+the\s+station\s+on\s+the\s+day\s+following\s+the\s+observation\s+date\s+or\s+by\s+11:59\s+pm\s+et\s+on\s+the\s+day\s+following\s+the\s+observation\s+date,\s+whichever\s+comes\s+first\.\s+resolution\s+is\s+determined\s+from\s+the\s+observations\s+the\s+resolution\s+source\s+shows\s+for\s+the\s+observation\s+date\.",
        r"in\s+the\s+event\s+that\s+the\s+aviation\s+weather\s+center\s+has\s+published\s+no\s+routine\s+observation\s+reporting\s+a\s+temperature\s+for\s+the\s+observation\s+date\s+by\s+11:59\s+pm\s+et\s+on\s+the\s+day\s+following\s+the\s+observation\s+date,\s+the\s+weather\s+underground\s+daily\s+observations\s+table\s+will\s+be\s+used\s+as\s+the\s+resolution\s+source\.\s+in\s+the\s+event\s+that\s+neither\s+source\s+has\s+published\s+data\s+sufficient\s+to\s+determine\s+a\s+temperature\s+for\s+the\s+observation\s+date\s+by\s+11:59\s+pm\s+et\s+on\s+the\s+day\s+following\s+the\s+observation\s+date,\s+this\s+market\s+will\s+resolve\s+to\s+the\s+lowest\s+bracket\.",
        r"the\s+report\s+the\s+resolution\s+source\s+shows\s+for\s+a\s+given\s+observation\s+time\s+is\s+the\s+one\s+that\s+counts,\s+whether\s+or\s+not\s+it\s+is\s+marked\s+as\s+a\s+correction\s+\(cor\)\.\s+changes\s+to\s+observations\s+within\s+this\s+market's\s+timeframe\s+will\s+be\s+considered\s+until\s+the\s+first\s+datapoint\s+for\s+the\s+following\s+date\s+has\s+been\s+published,\s+after\s+which\s+any\s+alterations\s+will\s+not\s+be\s+considered\.\s+where\s+the\s+first\s+routine\s+observation\s+for\s+the\s+following\s+date\s+is\s+published\s+before\s+that\s+deadline,\s+resolution\s+is\s+determined\s+from\s+a\s+read\s+taken\s+after\s+it\.\s+where\s+it\s+is\s+not,\s+resolution\s+is\s+determined\s+from\s+a\s+read\s+taken\s+at\s+that\s+deadline\.",
        r"in\s+the\s+case\s+that\s+the\s+resolution\s+source\s+publishes\s+data,\s+sufficient\s+to\s+settle\s+a\s+market,\s+that\s+is\s+clearly\s+erroneous\s+and\s+the\s+result\s+of\s+technical\s+or\s+operational\s+error,\s+or\s+of\s+unauthorized\s+interference\s+with\s+the\s+resolution\s+source\s+or\s+its\s+data,\s+the\s+market\s+may\s+remain\s+open\s+for\s+a\s+period\s+of\s+up\s+to\s+seven\s+\(7\)\s+calendar\s+days\s+\(et\)\s+from\s+the\s+time\s+of\s+the\s+original\s+release,\s+in\s+anticipation\s+of\s+a\s+correction\s+by\s+the\s+resolution\s+source\.\s+if\s+the\s+resolution\s+source\s+publishes\s+a\s+corrected\s+value\s+within\s+that\s+period,\s+that\s+value\s+will\s+be\s+eligible\s+for\s+resolution\.\s+if\s+no\s+corrected\s+value\s+is\s+published\s+within\s+that\s+period,\s+polymarket\s+will\s+issue\s+a\s+clarification\s+to\s+determine\s+whether\s+the\s+originally\s+published\s+value\s+may\s+be\s+eligible\s+for\s+resolution,\s+or\s+whether\s+other\s+action\s+is\s+required\s+to\s+preserve\s+the\s+orderly\s+functioning\s+of\s+the\s+market\.",
        rf"the\s+resolution\s+source\s+for\s+this\s+market\s+will\s+be\s+the\s+routine\s+observations\s+for\s+{re.escape(stn_s)}\s+published\s+here:\s+https?://aviationweather\.gov/\S+",
    )
    for mp in metar_pats:
        out = re.sub(mp, " ", out, flags=re.I)
    return re.sub(r"\s+", " ", out).strip()


def parse_weather_measurable_contract(m: CanonicalBinaryMarket) -> Optional[ParsedWeatherContract]:
    """
    Parses weather (temperature high/low, precipitation/snowfall) and official measurable brackets,
    strictly rejecting `D-001` disputed `KMIA` positions (`6707503`, `6707502`).
    Enforces Parent Rules 1-4 (True Positive Whitelist on `description`, clean `WX RANGE` self-bracket recall,
    symmetric 4-field checks, non-ASCII/degree boundary safety, non-binary payout rejection).
    """
    if (
        not m.is_standard_yes_no
        or m.closed_or_archived
        or not m.yes_token_id
        or not m.no_token_id
        or not m.enable_order_book
        or not m.accepting_orders
        or m.neg_risk_augmented
    ):
        return None
    if m.is_placeholder_outcome or m.is_other_outcome or m.is_d001_disputed_quarantined():
        return None

    q_s, gl_s, ev_s, desc_s = (x.translate(_DLS_INEQ_TRANS) for x in (m.question, m.group_item_title, m.event_title, _normalize_polymarket_metar_weather_desc(m.description)))
    wx_four_fields = (q_s, gl_s, ev_s, desc_s)
    for fld in wx_four_fields:
        if (
            re.search(r"%|¢|[\u00bc-\u00be\u2150-\u215e]|\b(?:percent(?:age)?|cents?)\b|(?<!°)(?-i:(?:^|\W)\d+(?:\.\d+)?c(?=\W|$))", fld or "", re.I)
            or _NONBINARY_PAYOUT_RE.search(fld or "")
            or _has_non_cancel_half_payoff(fld or "")
        ):
            return None

    q_ev = f"{ev_s} {q_s} {gl_s}"
    q_ev_l = q_ev.lower()
    wx_txt_all = f"{q_s} {gl_s} {ev_s}"
    if re.search(
        r"\b(?:no|not|never|none|fail(?:s)?\s+to|cannot|unable|unlikely|impossible|neither|nor|outside|without|"
        r"while|whilst|when|whenever|once|after|before|if|only\s+if|unless|provided(?:\s+that)?|subject\s+to|contingent(?:\s+on)?|"
        r"conditional(?:\s+on)?|regardless|in\s+case|apart\s+from|aside\s+from|"
        r"exclud(?:e|es|ed|ing)|exclusiv\w*|not\s+includ(?:e|es|ed|ing)|not\s+inclusive|non[-\s]?inclusive|"
        r"assuming|except\w*|other\s+than|save\s+for|barring|otherwise|else|only|whether|despite)\b|\b[a-z]+n['’]t\b|;",
        wx_txt_all,
        re.IGNORECASE,
    ):
        return None
    q_gl_wx = f"{q_s} {gl_s}"
    if _TEMP_RANGE_RE.search(q_gl_wx) and _WX_ANY_INEQ_KW_RE.search(_TEMP_RANGE_RE.sub(" ", q_gl_wx)):
        return None
    wx_txt_masked = _TEMP_RANGE_RE.sub(" ", wx_txt_all)
    wx_txt_masked = re.sub(
        r"\b(?:(?:greater|higher|more|less|lower)\s+than\s+or\s+equal\s+to|"
        r"equal\s+to\s+or\s+(?:above|higher|greater|more|below|lower|less)|"
        r"at\s+or\s+(?:above|below))\b",
        " ",
        wx_txt_masked,
        flags=re.IGNORECASE,
    )
    wx_txt_masked = re.sub(
        r"(?:\d\s*(?:°\s*(?:[fc]|fahrenheit|celsius)?|degrees?\s*(?:fahrenheit|celsius)|[fc]|inches|inch|in\.|mm|cm)?\s*)"
        r"\bor\s+(?:higher|above|more|greater|lower|below|less)\b(?!\s*(?:than\b|-?\d))",
        " ",
        wx_txt_masked,
        flags=re.IGNORECASE,
    )
    if re.search(r"\b(?:or|and)\b|&", wx_txt_masked, re.IGNORECASE):
        return None
    src_desc = f"{m.resolution_source} {desc_s}"

    # Check explicit clock consistency across ALL 4 fields in weather contracts
    wx_clks: Set[str] = set()
    _wx_clk_re = (
        rf"(?<![$.\d])\b(?P<h1>\d{{1,2}})(?::(?P<m1>\d{{2}})(?::\d{{2}})?"
        rf"|\.(?P<m2>\d{{2}})(?=\s*(?:a\.?m\.?|p\.?m\.?|{_TZ_ABBR_PAT})\b))"
        rf"\s*(?P<ap>a\.?m\.?|p\.?m\.?)?(?=\b|{_TZ_ABBR_PAT}\b)"
        rf"|(?<![.\d])\b(?P<h3>\d{{1,2}})\s*(?P<ap3>a\.?m\.?|p\.?m\.?)(?=\b|{_TZ_ABBR_PAT}\b)"
        r"|\b(?P<bm>before\s+midnight)\b"
        r"|\b(?P<kw>noon|midnight)\b"
    )
    for clk_fld in wx_four_fields:
        for cm_w in re.finditer(_wx_clk_re, clk_fld or "", re.I):
            if cm_w.group("bm"):
                wx_clks.add("BEFORE_MIDNIGHT")
                continue
            if cm_w.group("kw"):
                wx_clks.add("12:00" if cm_w.group("kw").lower() == "noon" else "00:00")
                continue
            if cm_w.group("h3") is not None:
                rh_w = int(cm_w.group("h3"))
                rm_w = 0
                ap_w = (cm_w.group("ap3") or "").replace(".", "").upper()
            else:
                rh_w = int(cm_w.group("h1"))
                rm_w = int(cm_w.group("m1") if cm_w.group("m1") is not None else cm_w.group("m2"))
                ap_w = (cm_w.group("ap") or "").replace(".", "").upper()
            if ap_w == "PM" and rh_w < 12:
                rh_w += 12
            elif ap_w == "AM" and rh_w == 12:
                rh_w = 0
            if not (0 <= rh_w <= 23 and 0 <= rm_w <= 59):
                return None
            wx_clks.add(f"{rh_w:02d}:{rm_w:02d}")
    if len(wx_clks) > 1:
        return None
    wx_clock_sig: Optional[str] = next(iter(wx_clks)) if wx_clks else None

    # Identify station ICAO or measurable agency (collect ALL distinct matches across ALL 4 fields + resolution_source)
    station = ""
    station_explicit = False
    all_wx_st_txt = f"{src_desc} {q_ev}"
    explicit_stations: Set[str] = set()
    for m_icao in _ICAO_DIRECT_RE.finditer(all_wx_st_txt):
        c_icao = (
            m_icao.group("wu_icao")
            or m_icao.group("awc_icao")
            or m_icao.group("noaa_icao")
            or m_icao.group("st_icao")
            or m_icao.group("paren_icao")
            or ""
        ).upper()
        if c_icao:
            explicit_stations.add(c_icao)
    for m_up in _KNOWN_UPPER_ICAO_RE.finditer(all_wx_st_txt):
        explicit_stations.add(m_up.group("up_icao").upper())
    for st_code, pat in _EXPLICIT_FACILITY_STATION_MAP:
        if pat.search(all_wx_st_txt):
            explicit_stations.add(st_code)
    if len(explicit_stations) > 1:
        return None
    if len(explicit_stations) == 1:
        station = next(iter(explicit_stations))
        station_explicit = True
        for iata_icao, iata_pat in _IATA_OR_FACILITY_CONFLICT_MAP:
            if iata_pat.search(all_wx_st_txt) and iata_icao != station:
                return None
        _wx_city_probe = f"{q_ev} {re.sub(r'https?://\\S+', ' ', desc_s or '')}"
        for city_tag, city_pat in _BARE_CITY_FALLBACK_MAP:
            if city_pat.search(_wx_city_probe) and station not in _BARE_CITY_ALLOWED_STATIONS.get(city_tag, frozenset()):
                return None
        for city_pat, allowed_icaos in _EXTRA_CITY_ALLOWED_STATIONS:
            if city_pat.search(_wx_city_probe) and station not in allowed_icaos:
                return None
        def _wx_loc_matches_station(loc_s: str) -> bool:
            if re.search(rf"\b{re.escape(station)}\b", loc_s, re.I):
                return True
            for st_code, pat in _EXPLICIT_FACILITY_STATION_MAP:
                if st_code == station and pat.search(loc_s):
                    return True
            for iata_icao, iata_pat in _IATA_OR_FACILITY_CONFLICT_MAP:
                if iata_icao == station and iata_pat.search(loc_s):
                    return True
            for city_tag, city_pat in _BARE_CITY_FALLBACK_MAP:
                if station in _BARE_CITY_ALLOWED_STATIONS.get(city_tag, frozenset()) and city_pat.search(loc_s):
                    return True
            for city_pat, allowed_icaos in _EXTRA_CITY_ALLOWED_STATIONS:
                if station in allowed_icaos and city_pat.search(loc_s):
                    return True
            return False

        for q_src in (q_s, gl_s, ev_s):
            if not q_src:
                continue
            for m_loc in _WX_LOC_SLOT_RE.finditer(q_src):
                loc_raw = (m_loc.group("loc1") or m_loc.group("loc2") or "").strip(" .,:;?")
                if not loc_raw or _wx_loc_matches_station(loc_raw):
                    continue
                loc_toks = [t for t in loc_raw.split() if not _WX_LOC_IGNORE_RE.match(t.rstrip("."))]
                loc_clean = " ".join(loc_toks).strip()
                if loc_clean and not _wx_loc_matches_station(loc_clean):
                    return None
    if not station:
        bare_cities = [st_code for st_code, pat in _BARE_CITY_FALLBACK_MAP if pat.search(f"{q_ev} {src_desc[:240]}")]
        if len(bare_cities) > 1:
            return None
        if len(bare_cities) == 1:
            station = bare_cities[0]
            station_explicit = False
    if not station:
        agencies = [ag_code for ag_code, pat in _MEASURABLE_AGENCY_MAP if pat.search(q_ev)]
        if len(agencies) > 1:
            return None
        if len(agencies) == 1:
            station = agencies[0]
            station_explicit = True
    if not station:
        return None

    # Symmetric 4-field Metric kind (`question`, `group_item_title`, `event_title`, `description`)
    _wx_hi_mk_re = re.compile(
        r"\b(?:(?:high(?:er|est)?|max(?:imum)?|daily\s*(?:high(?:est)?|max(?:imum)?))\s*temp(?:erature)?s?"
        r"|temp(?:erature)?\s*(?:high(?:est)?|max(?:imum)?)"
        r"|daily\s*(?:high(?:est)?s?|max(?:imum)?)"
        r"|highs?|highest|max|maximum"
        r"|(?:(?:high(?:est)?|max(?:imum)?|hi|daily(?:high(?:est)?|max(?:imum)?))temp(?:erature)?s?|temphigh(?:est)?|tempmax(?:imum)?|tmax|daily(?:high(?:est)?s?|max(?:imum)?)|high(?:est)?|max(?:imum)?)[fc]?"
        r"|hi\s*temp)\b"
    )
    _wx_lo_mk_re = re.compile(
        r"\b(?:(?:low(?:er|est)?|min(?:imum)?|daily\s*(?:low(?:est)?|min(?:imum)?))\s*temp(?:erature)?s?"
        r"|temp(?:erature)?\s*(?:low(?:est)?|min(?:imum)?)"
        r"|daily\s*(?:low(?:est)?s?|min(?:imum)?)"
        r"|lows?|lowest|min|minimum"
        r"|(?:(?:low(?:est)?|min(?:imum)?|lo|daily(?:low(?:est)?|min(?:imum)?))temp(?:erature)?s?|templow(?:est)?|tempmin(?:imum)?|tmin|daily(?:low(?:est)?s?|min(?:imum)?)|low(?:est)?|min(?:imum)?)[fc]?"
        r"|lo\s*temp)\b"
    )
    def _infer_wx_metric(txt_l: str) -> str:
        t_clean = re.sub(
            r"\b(?:or\s+(?:higher|lower|above|below|more|less|greater)|(?:higher|lower|greater|less)\s+than|(?:lower|upper)\s+(?:bound|endpoint)s?)\b",
            " ",
            txt_l,
        )
        if re.search(r"\b(?:highlow|lowhigh|minmax|maxmin|highsandlows)\b", t_clean):
            return "AMBIGUOUS"
        has_hi = bool(_wx_hi_mk_re.search(t_clean))
        has_lo = bool(_wx_lo_mk_re.search(t_clean))
        has_rain = bool(re.search(
            r"\b(?:rain(?:fall|ing|amount|amt|total|tot|rate|depth|gauge|inch(?:es)?|mm|cm|day|prob|chance|vol(?:ume)?|qty|sum|data|level|metric|s)?|"
            r"(?:daily|total|hourly|accumulated|cumul(?:ative)?)\s*rain|"
            r"(?:inches|mm|cm)\s+of\s+rain)\b",
            t_clean,
        ))
        has_snow = bool(re.search(
            r"\b(?:snow(?:fall|ing|amount|amt|total|tot|rate|depth|inch(?:es)?|mm|cm|day|prob|chance|vol(?:ume)?|qty|sum|data|level|metric|s)?|"
            r"(?:daily|total|hourly|accumulated|cumul(?:ative)?)\s*snow|"
            r"(?:inches|mm|cm)\s+of\s+snow)\b",
            t_clean,
        ))
        has_precip = bool(re.search(
            r"\b(?:precip(?:itation)?(?:\s*(?:amount|amt|total|tot|rate|depth|inch(?:es)?|mm|cm|day|prob|chance|vol(?:ume)?|qty|sum|data|level|metric|s))?|"
            r"(?:daily|total|hourly|accumulated|cumul(?:ative)?)\s*precip(?:itation)?)\b",
            t_clean,
        ))
        matched = [
            mk for flg, mk in (
                (has_hi, "TEMP_HIGH"),
                (has_lo, "TEMP_LOW"),
                (has_rain, "RAINFALL"),
                (has_snow, "SNOWFALL"),
                (has_precip, "PRECIPITATION"),
            ) if flg
        ]
        if len(matched) > 1:
            return "AMBIGUOUS"
        return matched[0] if matched else ""

    def _norm_nonurl_wx_mk(raw_s: str) -> str:
        s_nu = re.sub(r"https?://\S+", " ", raw_s or "")
        s_cc = re.sub(r"([a-z])([A-Z])", r"\1 \2", s_nu).lower()
        return re.sub(r"[^a-z0-9]+", " ", s_cc).strip()

    q_gl_l_mk = _norm_nonurl_wx_mk(f"{q_s} {gl_s}")
    ev_l_mk = _norm_nonurl_wx_mk(ev_s)
    desc_l_mk = _norm_nonurl_wx_mk(desc_s)
    def _norm_url_wx_mk(raw_u: str) -> str:
        return re.sub(r"[^a-z]+", " ", re.sub(r"\b\d+\s*min\b", " ", re.sub(r"([a-z])([A-Z])", r"\1 \2", raw_u).lower()))

    src_l_mk = _norm_url_wx_mk(f"{m.resolution_source or ''} {m.market_slug or ''} {m.event_slug or ''}")
    desc_urls_mk = " ".join(_norm_url_wx_mk(u) for _fld_u in (q_s, gl_s, ev_s, desc_s) for u in re.findall(r"https?://\S+", _fld_u or ""))
    metric_kind = _infer_wx_metric(q_gl_l_mk)
    if metric_kind == "AMBIGUOUS":
        return None
    ev_metric = _infer_wx_metric(ev_l_mk)
    if ev_metric == "AMBIGUOUS":
        return None
    if metric_kind and ev_metric and ev_metric != metric_kind:
        return None
    if not metric_kind:
        metric_kind = ev_metric
    desc_metric = _infer_wx_metric(desc_l_mk)
    if desc_metric == "AMBIGUOUS" or (metric_kind and desc_metric and desc_metric != metric_kind):
        return None
    src_metric = _infer_wx_metric(f"{src_l_mk} {desc_urls_mk}".strip())
    if src_metric == "AMBIGUOUS" or (metric_kind and src_metric and src_metric != metric_kind):
        return None
    if not metric_kind:
        if desc_metric:
            metric_kind = desc_metric
        elif src_metric:
            metric_kind = src_metric
        elif station in {"USGS_EARTHQUAKE", "TSA_PASSENGERS", "NOAA_HURRICANE"}:
            metric_kind = "MEASURABLE"
        else:
            return None

    local_dt = _parse_local_weather_date(m)
    if not local_dt:
        return None

    desc_l = src_desc.lower()
    has_tenths_oracle = bool(
        re.search(
            r"\b(?:tenths?|hundredths?|decimals?|half[-\s]?degrees?|fractional|unrounded|"
            r"exact\s+(?:reading|value|temp(?:erature)?|measurement)|metar\s+t-group|t-group|"
            r"(?:one|two|1|2)\s+decimal\s+places?)\b"
            r"|0\.\d+\s*(?:°|degrees?(?=\W|$)|[fc](?=\W|$))"
            r"|(?:nearest|round(?:ed|ing)?\s+(?:to(?:\s+the\s+nearest)?)|increment(?:s)?\s+of|precision\s+of)\s+(?:\d*\.\d+|tenth|half)",
            desc_l,
        )
    )
    has_frac_val = bool(re.search(r"\d+\.\d+\s*(?:°|degrees?(?=\W|$)|[fc](?=\W|$))", q_gl_wx.lower()))
    is_int_oracle = bool(
        "wunderground" in desc_l
        or "weather underground" in desc_l
        or "whole degree" in desc_l
        or "nearest integer" in desc_l
    ) and (not has_tenths_oracle) and (not has_frac_val)

    def _has_extra_wx_threshold(probe_txt: str, s_idx: int, e_idx: int) -> bool:
        rem = f"{probe_txt[:s_idx]} {probe_txt[e_idx:]}"
        if (
            _TEMP_RANGE_RE.search(rem)
            or _TEMP_THRESHOLD_RE.search(rem)
            or _TEMP_NO_DEGREE_THRESH_RE.search(rem)
            or _PRECIP_THRESHOLD_RE.search(rem)
            or re.search(
                r"-?\d+(?:\.\d+)?\s*(?:°|degrees?(?=\W|$)|inches\b|inch\b|in\.(?=\W|$)|mm\b|cm\b|\+|or\s+(?:higher|above|more|greater|lower|below|less)\b)"
                r"|(?:>=|<=|≥|≤|>|<)\s*-?\d+",
                rem,
                re.IGNORECASE,
            )
        ):
            return True
        rem_no_dt = _MONTH_ONLY_WEATHER_RE.sub(" ", _ON_DATE_RE.sub(" ", rem))
        if re.search(r"(?<![a-z0-9])(?!20\d{2}\b)-?\d+(?:\.\d+)?(?=\W|$)", rem_no_dt, re.IGNORECASE):
            return True
        return False

    def _classify_wx_thresh(probe_s: str, mt_m: re.Match, unit_s: str, int_flag: bool, unit_pat_s: str, *, allow_bare: bool):
        if _has_extra_wx_threshold(probe_s, mt_m.start(), mt_m.end()):
            return "CONFLICT"
        v = float(mt_m.group("val"))
        pre = " ".join((mt_m.group("pre") or "").split()).lower()
        post = " ".join((mt_m.group("post") or "").split()).lower()
        if pre and post:
            return "CONFLICT"
        if not pre and not post and "+" in f"{probe_s[:mt_m.start()]} {probe_s[mt_m.end():]}":
            return "CONFLICT"
        if not pre and not post:
            if _WX_ANY_INEQ_KW_RE.search(_wx_strip_for_ineq_check(probe_s)):
                return "CONFLICT"
            return ("BARE_EXACT", unit_s, v, v, int_flag) if allow_bare else None
        wx_strict = "strictly" in pre
        _vs = str(int(round(v))) if abs(v - round(v)) < 1e-9 else f"{v:.6f}".rstrip("0").rstrip(".")
        _vs_p_w = rf"{re.escape(_vs)}(?:\.0+)?" if "." not in _vs else rf"{re.escape(_vs)}0*"
        _vp = rf"(?<![0-9.$]){_vs_p_w}(?![0-9]|\.\d)(?:\s*{unit_pat_s}(?=\W|$))?"
        if (
            "+" in post
            or "or higher" in post
            or "or above" in post
            or "or more" in post
            or "or greater" in post
            or pre in {"at least", ">=", "≥", "greater than or equal to", "equal to or above", "equal to or higher", "equal to or greater", "equal to or more", "at or above"}
        ):
            if _has_boundary_excl_or_neg(desc_l, _vp, "UP") or _has_strict_ineq_in_desc(desc_l, _vp, "UP"):
                return "CONFLICT"
            comp = "GTE"
        elif pre in {
            "above", "over", ">", "higher than", "greater than", "more than", "exceed", "exceeds",
            "strictly above", "strictly over", "strictly greater than", "strictly higher than", "strictly more than",
        }:
            if wx_strict or re.search(r"\bstrictly\s*(?:(?:above|over|greater\s+than|higher\s+than|more\s+than)\b|>=?|≥)", desc_l) or _has_boundary_excl_or_neg(desc_l, _vp, "UP"):
                comp = "GT"
            elif _has_unnegated_desc_promo(
                desc_l,
                rf"\b(?:greater\s+than\s+or\s+equal\s+to|equal\s+to\s+or\s+(?:above|higher|greater|more)|at\s+or\s+above|at\s+least)\s+{_vp}|(?:>=|≥)\s*{_vp}|{_vp}\s*(?:\+|,?\s*(?:or|and)\s+(?:higher|above|more|greater|over|up|beyond)\b(?!\s+(?:than\b|\$?-?\d)))",
                boundary_pat=_vp,
            ):
                if _has_strict_ineq_in_desc(desc_l, _vp, "UP"):
                    return "CONFLICT"
                comp = "GTE"
            else:
                comp = "GT"
            if comp == "GT" and (
                _has_unsafe_gt_lt_incl_equal_or_opp_excl(wx_four_fields, _vp, "GT")
                or _has_strict_ineq_in_desc(desc_l, _vp, "UP", check_same=False)
                or _has_boundary_affirm_yes_dls(
                    wx_four_fields,
                    _vp,
                    "UP",
                    has_boundary_excl=_has_boundary_excl_or_neg(desc_l, _vp, "UP"),
                    is_strict=bool(wx_strict or re.search(r"\bstrictly\s*(?:(?:above|over|greater\s+than|higher\s+than|more\s+than)\b|>=?|≥)", desc_l)),
                )
            ):
                return "CONFLICT"
        elif (
            "or lower" in post
            or "or below" in post
            or "or less" in post
            or pre in {"at most", "<=", "≤", "less than or equal to", "equal to or below", "equal to or lower", "equal to or less", "at or below"}
        ):
            if _has_boundary_excl_or_neg(desc_l, _vp, "DN") or _has_strict_ineq_in_desc(desc_l, _vp, "DN"):
                return "CONFLICT"
            comp = "LTE"
        elif pre in {
            "below", "under", "<", "less than", "lower than",
            "strictly below", "strictly under", "strictly less than", "strictly lower than",
        }:
            if wx_strict or re.search(r"\bstrictly\s*(?:(?:below|under|less\s+than|lower\s+than)\b|<=?|≤)", desc_l) or _has_boundary_excl_or_neg(desc_l, _vp, "DN"):
                comp = "LT"
            elif _has_unnegated_desc_promo(
                desc_l,
                rf"\b(?:less\s+than\s+or\s+equal\s+to|equal\s+to\s+or\s+(?:below|lower|less)|at\s+or\s+below|at\s+most)\s+{_vp}|(?:<=|≤)\s*{_vp}|{_vp}\s*,?\s*(?:or|and)\s+(?:lower|below|less|under|down)\b(?!\s+(?:than\b|\$?-?\d))",
                boundary_pat=_vp,
            ):
                if _has_strict_ineq_in_desc(desc_l, _vp, "DN"):
                    return "CONFLICT"
                comp = "LTE"
            else:
                comp = "LT"
            if comp == "LT" and (
                _has_unsafe_gt_lt_incl_equal_or_opp_excl(wx_four_fields, _vp, "LT")
                or _has_strict_ineq_in_desc(desc_l, _vp, "DN", check_same=False)
                or _has_boundary_affirm_yes_dls(
                    wx_four_fields,
                    _vp,
                    "DN",
                    has_boundary_excl=_has_boundary_excl_or_neg(desc_l, _vp, "DN"),
                    is_strict=bool(wx_strict or re.search(r"\bstrictly\s*(?:(?:below|under|less\s+than|lower\s+than)\b|<=?|≤)", desc_l)),
                )
            ):
                return "CONFLICT"
        else:
            return "CONFLICT"
        return (comp, unit_s, v, None, int_flag)

    def _parse_wx_probe(probe: str):
        if not probe:
            return None
        if metric_kind in {"TEMP_HIGH", "TEMP_LOW"}:
            mr = _TEMP_RANGE_RE.search(probe)
            if mr:
                lo_v, hi_v = float(mr.group("lo")), float(mr.group("hi"))
                u_raw = mr.group("unit").strip().upper()
                unit = "F" if u_raw.startswith("F") else "C"
                _lo_s = str(int(round(lo_v))) if abs(lo_v - round(lo_v)) < 1e-9 else f"{lo_v:.6f}".rstrip("0").rstrip(".")
                _hi_s = str(int(round(hi_v))) if abs(hi_v - round(hi_v)) < 1e-9 else f"{hi_v:.6f}".rstrip("0").rstrip(".")
                _lo_p_w = rf"{re.escape(_lo_s)}(?:\.0+)?" if "." not in _lo_s else rf"{re.escape(_lo_s)}0*"
                _hi_p_w = rf"{re.escape(_hi_s)}(?:\.0+)?" if "." not in _hi_s else rf"{re.escape(_hi_s)}0*"
                _vp_lo = rf"(?<![0-9.$]){_lo_p_w}(?![0-9]|\.\d)(?:\s*(?:°\s*(?:[fc]|fahrenheit|celsius)?|degrees?\s*(?:fahrenheit|celsius)|[fc])(?=\W|$))?"
                _vp_hi = rf"(?<![0-9.$]){_hi_p_w}(?![0-9]|\.\d)(?:\s*(?:°\s*(?:[fc]|fahrenheit|celsius)?|degrees?\s*(?:fahrenheit|celsius)|[fc])(?=\W|$))?"
                desc_for_ineq_rng = _wx_strip_self_bracket_desc(desc_s, lo_v=lo_v, hi_v=hi_v, unit=unit)
                if (
                    hi_v < lo_v
                    or _has_extra_wx_threshold(probe, mr.start(), mr.end())
                    or "+" in _TEMP_RANGE_RE.sub(" ", probe)
                    or re.search(
                        r"\b(?:exclusive|not\s+inclusive|non[-\s]?inclusive|strictly\s+between|"
                        r"exclud(?:e|es|ing|ed)|not\s+includ(?:e|es|ing|ed))\b"
                        r"|\bstrictly\s*(?:(?:below|under|above|over|less\s+than|lower\s+than|greater\s+than|higher\s+than)\b|<=?|>=?)"
                        r"|[\[\(]\s*(?:l|-?\d+(?:\.\d+)?)\s*,\s*(?:u|-?\d+(?:\.\d+)?)\s*[\)\]]",
                        desc_l,
                    )
                    or re.search(
                        rf"(?:(?<!at\s)(?<!equal\s)(?<!to\s)(?<!or\s)\b(?:below|under|less\s+than|lower\s+than)\s+|(?<![<>!=])<(?!=)\s*){_vp_hi}",
                        desc_l,
                    )
                    or re.search(
                        rf"(?:(?<!at\s)(?<!equal\s)(?<!to\s)(?<!or\s)\b(?:above|over|greater\s+than|higher\s+than|more\s+than)\s+|(?<![-<>!=])>(?!=)\s*){_vp_lo}",
                        desc_l,
                    )
                    or _has_boundary_excl_or_neg(desc_l, _vp_lo, "UP")
                    or _has_boundary_excl_or_neg(desc_l, _vp_hi, "DN")
                    or _wx_desc_has_ineq_or_threshold(desc_for_ineq_rng)
                ):
                    return "CONFLICT"
                return ("RANGE", unit, lo_v, hi_v, is_int_oracle)
            mt = _TEMP_THRESHOLD_RE.search(probe) or _TEMP_NO_DEGREE_THRESH_RE.search(probe)
            if mt:
                u_raw = mt.group("unit").strip().upper()
                unit = "F" if u_raw.startswith("F") else "C"
                return _classify_wx_thresh(probe, mt, unit, is_int_oracle, r"(?:°\s*(?:[fc]|fahrenheit|celsius)?|degrees?\s*(?:fahrenheit|celsius)|[fc])", allow_bare=True)
        mp = _PRECIP_THRESHOLD_RE.search(probe)
        if mp and metric_kind in {"PRECIPITATION", "RAINFALL", "SNOWFALL"}:
            u_raw = mp.group("unit").lower().rstrip(".")
            unit = "IN" if u_raw.startswith("in") else u_raw.upper()
            return _classify_wx_thresh(probe, mp, unit, False, r"(?:inches|inch|in\.|mm|cm)", allow_bare=False)
        return None

    gl_res = _parse_wx_probe(gl_s.strip())
    q_res = _parse_wx_probe(q_s.strip())
    ev_res = _parse_wx_probe(ev_s.strip())
    if gl_res == "CONFLICT" or q_res == "CONFLICT" or ev_res == "CONFLICT":
        return None
    used_bare_exact = False
    if gl_res and q_res:
        if gl_res[0] == "BARE_EXACT":
            if gl_res[1] != q_res[1] or gl_res[2] != q_res[2]:
                return None
            if q_res[0] == "RANGE" and q_res[3] != q_res[2]:
                return None
            if q_res[0] == "BARE_EXACT":
                if _WX_ANY_INEQ_KW_RE.search(_wx_strip_for_ineq_check(q_s)):
                    return None
                used_bare_exact = True
            chosen_wx = ("RANGE", q_res[1], q_res[2], q_res[2], q_res[4]) if q_res[0] == "BARE_EXACT" else q_res
        elif q_res[0] == "BARE_EXACT":
            if gl_res[1] != q_res[1] or gl_res[2] != q_res[2]:
                return None
            if gl_res[0] == "RANGE" and gl_res[3] != gl_res[2]:
                return None
            if _WX_ANY_INEQ_KW_RE.search(_wx_strip_for_ineq_check(q_s)):
                return None
            used_bare_exact = True
            chosen_wx = gl_res
        elif gl_res[:4] != q_res[:4]:
            return None
        else:
            chosen_wx = gl_res
    elif gl_res:
        if gl_res[0] == "BARE_EXACT":
            if _WX_ANY_INEQ_KW_RE.search(_wx_strip_for_ineq_check(q_s)):
                return None
            used_bare_exact = True
        chosen_wx = ("RANGE", gl_res[1], gl_res[2], gl_res[2], gl_res[4]) if gl_res[0] == "BARE_EXACT" else gl_res
    elif q_res:
        if q_res[0] == "BARE_EXACT":
            if _WX_ANY_INEQ_KW_RE.search(_wx_strip_for_ineq_check(q_s)):
                return None
            used_bare_exact = True
        chosen_wx = ("RANGE", q_res[1], q_res[2], q_res[2], q_res[4]) if q_res[0] == "BARE_EXACT" else q_res
    else:
        return None
    if ev_res is not None:
        if ev_res[0] == "BARE_EXACT":
            if ev_res[1] != chosen_wx[1] or ev_res[2] != chosen_wx[2]:
                return None
        elif ev_res[:4] != chosen_wx[:4]:
            return None
    if used_bare_exact:
        if _wx_desc_has_ineq_or_threshold(desc_s):
            return None
        if (
            _WX_ANY_INEQ_KW_RE.search(_wx_strip_for_ineq_check(q_s))
            or _WX_ANY_INEQ_KW_RE.search(_wx_strip_for_ineq_check(gl_s))
            or _WX_ANY_INEQ_KW_RE.search(_wx_strip_for_ineq_check(ev_s))
        ):
            return None
    if metric_kind in {"TEMP_HIGH", "TEMP_LOW"}:
        unit_txt = re.sub(r"https?://\S+", " ", f"{q_s} {gl_s} {ev_s} {desc_s}")
        unit_txt = re.sub(r"\b(?:tenths?|hundredths?)\s+of\s+a\s+degree\s+(?:celsius|fahrenheit)\b|\bmetar\s+t-group\b", " ", unit_txt, flags=re.I)
        has_f_unit = bool(re.search(r"°\s*f(?=\W|$)|\bdegrees?\s+fahrenheit\b|\bfahrenheit\b|(?<![a-z0-9])-?\d+(?:\.\d+)?\s*°?\s*f(?=\W|$)", unit_txt, re.I))
        has_c_unit = bool(re.search(r"°\s*c(?=\W|$)|\bdegrees?\s+celsius\b|\bcelsius\b|\bcentigrade\b|(?<![a-z0-9])-?\d+(?:\.\d+)?\s*°?\s*c(?=\W|$)", unit_txt, re.I))
        if (has_f_unit and has_c_unit) or (chosen_wx[1] == "F" and has_c_unit) or (chosen_wx[1] == "C" and has_f_unit):
            return None
    elif metric_kind in {"PRECIPITATION", "RAINFALL", "SNOWFALL"}:
        p_unit_txt = re.sub(r"https?://\S+", " ", f"{q_s} {gl_s} {ev_s} {desc_s}")
        has_in_u = bool(re.search(r"\b(?:inches|inch)\b|\bin\.(?=\W|$)", p_unit_txt, re.I))
        has_mm_u = bool(re.search(r"\bmm\b|\bmillimeters?\b", p_unit_txt, re.I))
        has_cm_u = bool(re.search(r"\bcm\b|\bcentimeters?\b", p_unit_txt, re.I))
        if (has_in_u + has_mm_u + has_cm_u) > 1 or (chosen_wx[1] == "IN" and (has_mm_u or has_cm_u)) or (chosen_wx[1] == "MM" and (has_in_u or has_cm_u)) or (chosen_wx[1] == "CM" and (has_in_u or has_mm_u)):
            return None
    wx_allow_pats: Tuple[str, ...] = ()
    if chosen_wx[0] == "RANGE" and chosen_wx[3] is not None:
        _wlo, _whi = chosen_wx[2], chosen_wx[3]
        _wlo_s = str(int(round(_wlo))) if abs(_wlo - round(_wlo)) < 1e-9 else f"{_wlo:.6f}".rstrip("0").rstrip(".")
        _whi_s = str(int(round(_whi))) if abs(_whi - round(_whi)) < 1e-9 else f"{_whi:.6f}".rstrip("0").rstrip(".")
        _wlo_p = rf"{re.escape(_wlo_s)}(?:\.0+)?" if "." not in _wlo_s else rf"{re.escape(_wlo_s)}0*"
        _whi_p = rf"{re.escape(_whi_s)}(?:\.0+)?" if "." not in _whi_s else rf"{re.escape(_whi_s)}0*"
        wx_allow_pats = (
            rf"(?<![0-9.$]){_wlo_p}(?![0-9]|\.\d)(?:\s*(?:°\s*(?:[fc]|fahrenheit|celsius)?|degrees?\s*(?:fahrenheit|celsius)|[fc])(?=\W|$))?",
            rf"(?<![0-9.$]){_whi_p}(?![0-9]|\.\d)(?:\s*(?:°\s*(?:[fc]|fahrenheit|celsius)?|degrees?\s*(?:fahrenheit|celsius)|[fc])(?=\W|$))?",
        )
    else:
        _wv = chosen_wx[2]
        _wvs = str(int(round(_wv))) if abs(_wv - round(_wv)) < 1e-9 else f"{_wv:.6f}".rstrip("0").rstrip(".")
        _wvs_p = rf"{re.escape(_wvs)}(?:\.0+)?" if "." not in _wvs else rf"{re.escape(_wvs)}0*"
        wx_allow_pats = (rf"(?<![0-9.$]){_wvs_p}(?![0-9]|\.\d)(?:\s*(?:°\s*(?:[fc]|fahrenheit|celsius)?|degrees?\s*(?:fahrenheit|celsius)|[fc]|inches|inch|in\.|mm|cm)(?=\W|$))?",)
    if _has_unsafe_desc_conditional_or_excl(
        desc_s,
        allow_strike_pats=wx_allow_pats,
        allow_exact_unless=(chosen_wx[0] in {"GT", "LT"}),
        allow_range_tie_if=False,
        expected_comp=chosen_wx[0],
    ):
        return None
    _wx_strict_q = bool(re.search(r"\bstrictly\b", f"{q_s} {gl_s} {ev_s} {desc_l}", re.I))
    _wx_allow_wk_yes = (
        (chosen_wx[0] == "GT" and _has_boundary_excl_or_neg(desc_l, wx_allow_pats[0], "UP") and not _wx_strict_q)
        or (chosen_wx[0] == "LT" and _has_boundary_excl_or_neg(desc_l, wx_allow_pats[0], "DN") and not _wx_strict_q)
    )
    _wx_rng_strip = None
    if chosen_wx[0] == "RANGE" and chosen_wx[3] is not None:
        _wx_rng_strip = rf"(?:\b(?:between|from)\s+{wx_allow_pats[0]}\s*(?:and|to|[-–—])\s*{wx_allow_pats[1]}|{wx_allow_pats[0]}\s*[-–—]\s*{wx_allow_pats[1]})"
    if _has_inverted_outcome_clause_dls(
        wx_four_fields,
        wx_allow_pats,
        chosen_wx[0],
        allow_same_weak_yes_on_strict_excl=_wx_allow_wk_yes,
        range_strip_pat=_wx_rng_strip,
        lo_pat=wx_allow_pats[0] if len(wx_allow_pats) == 2 else None,
        hi_pat=wx_allow_pats[1] if len(wx_allow_pats) == 2 else None,
    ):
        return None
    for _wf_idx, _wf_val in enumerate(wx_four_fields):
        if not _wx_field_passes_true_positive_whitelist(
            _wf_val,
            allow_val_pats=wx_allow_pats,
            station_code=station,
            station_explicit=station_explicit,
            is_desc=(_wf_idx == 3),
            expected_comp=chosen_wx[0],
        ):
            return None
    return ParsedWeatherContract(
        market=m,
        station_or_agency=station,
        station_explicit=station_explicit,
        local_date_iso=local_dt,
        metric_kind=metric_kind,
        unit=chosen_wx[1],
        comparator=chosen_wx[0],
        low_val=chosen_wx[2],
        high_val=chosen_wx[3],
        is_integer_unit_oracle=chosen_wx[4],
        clock_sig=wx_clock_sig,
    )

def _eval_weather_truth(wc: ParsedWeatherContract, x: float) -> bool:
    if wc.comparator == "GTE":
        return x >= wc.low_val
    if wc.comparator == "GT":
        return x > wc.low_val
    if wc.comparator == "LTE":
        return x <= wc.low_val
    if wc.comparator == "LT":
        return x < wc.low_val
    if wc.comparator == "RANGE" and wc.high_val is not None:
        return wc.low_val <= x <= wc.high_val
    return False


def _wx_void_payouts(m: CanonicalBinaryMarket) -> Optional[Tuple[float, float]]:
    """
    Returns `(yes_payout, no_payout)` on cancellation/outage void, or `None` for unsafe/unbounded tags
    (`VOID_REFUND`, `DIVERGENT`, or unknown).
    """
    tag = str(getattr(m, "cancel_rule_tag", "") or "").strip().upper()
    if tag in {"VOID_REFUND", "DIVERGENT"}:
        return None
    if tag in {"NEGRISK_YES", "CANCEL_RESOLVES_YES", "RESOLVE_YES"}:
        return 1.0, 0.0
    if tag in {"NEGRISK_NO", "CANCEL_RESOLVES_NO", "RESOLVE_NO", "ZERO_YES"}:
        return 0.0, 1.0
    if bool(getattr(m, "neg_risk", False)) and bool(getattr(m, "is_other_outcome", False)):
        return 1.0, 0.0
    if tag in {"", "50_50"}:
        if tag == "" and bool(getattr(m, "neg_risk", False)):
            return 0.0, 1.0
        return 0.5, 0.5
    return None


def _wx_atomic_void_unit_key(m: CanonicalBinaryMarket) -> Tuple[str, ...]:
    """
    Identifies the atomic simultaneous-void cohort for `m`:
      - Non-augmented `neg_risk=True` with non-empty `neg_risk_market_id` shares `("NR", gid)`.
      - `neg_risk=False` with non-empty `event_id` AND identical `cancel_rule_tag` shares `("EV", ev_id, tag)`.
      - Otherwise each market is its own independent void unit `("MKT", market_id)`.
    """
    tag = str(getattr(m, "cancel_rule_tag", "") or "50_50").strip().upper()
    if bool(getattr(m, "neg_risk", False)):
        gid = str(getattr(m, "neg_risk_market_id", "") or "").strip()
        if gid and not bool(getattr(m, "neg_risk_augmented", False)):
            return ("NR", gid)
        return ("MKT", str(getattr(m, "market_id", "") or ""))
    ev_id = str(getattr(m, "event_id", "") or "").strip()
    if ev_id:
        return ("EV", ev_id, tag)
    return ("MKT", str(getattr(m, "market_id", "") or ""))


def _wx_all_same_atomic_void_group(mkts: Sequence[CanonicalBinaryMarket]) -> bool:
    if len(mkts) <= 1:
        return True
    return len({_wx_atomic_void_unit_key(m) for m in mkts}) == 1


def _build_weather_sample_states(contracts: Sequence[ParsedWeatherContract]) -> List[StateSpec]:
    """
    Constructs exact sample points across all `contracts` (respecting integer-degree Wunderground grids
    vs continuous precipitation grids so `75-76°F` + `77°F+` has zero false `76.5°F` phantom state on integer oracles,
    while `75-76°F` + `78°F+` catches the `77°F` missing-integer gap!).
    """
    all_int = all(c.is_integer_unit_oracle for c in contracts)
    knots = sorted(
        {float(c.low_val) for c in contracts}
        | {float(c.high_val) for c in contracts if c.high_val is not None}
    )
    pts: List[float] = []
    if knots:
        if all_int and (knots[-1] - knots[0]) <= 60.0:
            lo_i = int(math.floor(knots[0])) - 1
            hi_i = int(math.ceil(knots[-1])) + 1
            pts = [float(v) for v in range(lo_i, hi_i + 1)]
        else:
            pts.append(knots[0] - 1.0)
            for idx, kv in enumerate(knots):
                pts.append(kv)
                if idx + 1 < len(knots) and knots[idx + 1] > kv:
                    pts.append(0.5 * (kv + knots[idx + 1]))
            pts.append(knots[-1] + 1.0)

    states: List[StateSpec] = []
    p_each = 0.99 / max(1, len(pts))
    for v in pts:
        pay: Dict[str, float] = {}
        for c in contracts:
            ok = _eval_weather_truth(c, v)
            pay[c.market.yes_token_id] = 1.0 if ok else 0.0
            pay[c.market.no_token_id] = 0.0 if ok else 1.0
        states.append(_mk_state(f"WX_{v:g}", f"Official={v:g}{contracts[0].unit}", pay, p_each))

    base_states = list(states)
    v_pay: Dict[str, float] = {}
    for c in contracts:
        vp = _wx_void_payouts(c.market)
        vy, vn = vp if vp is not None else (0.0, 0.0)
        v_pay[c.market.yes_token_id] = vy
        v_pay[c.market.no_token_id] = vn
    states.append(_mk_state("WX_STATION_OUTAGE_VOID", "Official station outage / void", v_pay, 0.01, is_edge_or_void_state=True))

    unit_keys = [_wx_atomic_void_unit_key(c.market) for c in contracts]
    uniq_units = list(dict.fromkeys(unit_keys))
    if 1 < len(uniq_units) <= 8 and base_states:
        seen_pv: Set[Tuple[Tuple[str, float], ...]] = set()
        n_u = len(uniq_units)
        pv_idx = 0
        for mask in range(1, (1 << n_u) - 1):
            void_units = {uniq_units[k] for k in range(n_u) if (mask >> k) & 1}
            for bst in base_states:
                pv_pay: Dict[str, float] = {}
                for c, uk in zip(contracts, unit_keys):
                    yt, nt = c.market.yes_token_id, c.market.no_token_id
                    if uk in void_units:
                        vp = _wx_void_payouts(c.market)
                        vy, vn = vp if vp is not None else (0.0, 0.0)
                    else:
                        vy = float(bst.instrument_payouts.get(yt, 0.0))
                        vn = float(bst.instrument_payouts.get(nt, 0.0))
                    pv_pay[yt] = vy
                    pv_pay[nt] = vn
                sig = tuple(sorted(pv_pay.items()))
                if sig not in seen_pv:
                    seen_pv.add(sig)
                    pv_idx += 1
                    states.append(
                        _mk_state(
                            f"WX_PARTIAL_VOID_{pv_idx}",
                            f"Independent unit void subset mask={mask}",
                            pv_pay,
                            0.0,
                            is_edge_or_void_state=True,
                        )
                    )
    return states


def detect_family_h_weather_measurable(
    markets: Sequence[CanonicalBinaryMarket],
    books: Mapping[str, InstrumentOrderBook],
    *,
    verifier: Optional[UniversalArbVerifier] = None,
    holdings: Optional[Mapping[str, InventoryHolding]] = None,
    observations: Optional[Sequence[MetarObservationSnapshot]] = None,
    max_candidates: int = 350,
) -> Tuple[List[DetectedOpportunity], Dict[str, int]]:
    """
    Family H — Weather & Measurable-Event Structures:
      - Strictly enforces `D-001` (`6707503`, `6707502`, and `umaResolutionStatus=='disputed'` never touched!).
      - Verifies exact station ICAO, local calendar date, unit (`°F` vs `°C`), and authority (`Wunderground` vs `NWS`).
      - Detects contractual multi-leg structures (`CLASS_B`):
          * Threshold dominance (`>= T_hi => >= T_lo`, `<= T_lo => <= T_hi`),
          * Range + Tail covers (`[T1, T2]` + `>= T2+1` <=> `>= T1` on integer Wunderground grids),
          * Non-NegRisk / cross-event disjoint bracket `NO_i + NO_j` mutual exclusions,
          * Same-station/date/unit physical `Daily Low <= Daily High` dominance (`YES(High >= K1) + YES(Low <= K2)` for `K1 <= K2`).
      - Evaluates external `MetarObservationSnapshot` strictly under `D-006`:
          * ASOS `$` maintenance indicator -> `CLASS_D` hard block (`D006_ASOS_DOLLAR_MAINTENANCE_BLOCK`),
          * `SPECI` / `COR` -> `CLASS_D` hard block,
          * Missing `T`-group tenths -> mandatory `±0.55°C` (`±0.99°F`) rounding cushion,
          * Valid sensor pruning NEVER exceeds `CLASS_C` (`is_statistical_or_cross_oracle_only=True`) because external
            METAR is not a contractual substitute for official Wunderground post-window settlement!
    """
    ver = verifier or UniversalArbVerifier()
    results: List[DetectedOpportunity] = []
    rejection_counts: Dict[str, int] = {}

    def _bump(r: str) -> None:
        rejection_counts[r] = rejection_counts.get(r, 0) + 1

    for m in markets:
        if m.is_d001_disputed_quarantined():
            _bump("D001_DISPUTED_KMIA_QUARANTINED")

    parsed_wx: List[ParsedWeatherContract] = []
    for m in markets:
        pw = parse_weather_measurable_contract(m)
        if pw is not None:
            parsed_wx.append(pw)

    # Group by `(local_date_iso)` + city/station family so cross-station (`KLGA` vs `KJFK`) & unit (`°F` vs `°C`) mismatches are ALSO caught!
    by_station_date_metric: Dict[Tuple[str, str, str], List[ParsedWeatherContract]] = {}
    by_station_date_all: Dict[Tuple[str, str], List[ParsedWeatherContract]] = {}
    by_date_city_probe: Dict[str, List[ParsedWeatherContract]] = {}

    _CITY_FAMILY_GROUPS: Tuple[Tuple[str, FrozenSet[str]], ...] = (
        ("NYC", frozenset({"KLGA", "KJFK", "KEWR", "KNYC", "NYC_UNSPECIFIED_STATION"})),
        ("LONDON", frozenset({"EGLC", "EGLL", "LONDON_UNSPECIFIED_STATION"})),
        ("CHICAGO", frozenset({"KORD", "KMDW", "CHICAGO_UNSPECIFIED_STATION"})),
        ("DALLAS", frozenset({"KDAL", "KDFW", "DALLAS_UNSPECIFIED_STATION"})),
        ("MIAMI", frozenset({"KMIA", "MIAMI_UNSPECIFIED_STATION"})),
        ("LAX", frozenset({"KLAX", "LAX_UNSPECIFIED_STATION"})),
        ("SEATTLE", frozenset({"KSEA", "SEATTLE_UNSPECIFIED_STATION"})),
    )
    for pw in parsed_wx:
        by_station_date_metric.setdefault((pw.station_or_agency, pw.local_date_iso, pw.metric_kind), []).append(pw)
        by_station_date_all.setdefault((pw.station_or_agency, pw.local_date_iso), []).append(pw)
        city_family = pw.station_or_agency
        for cf_name, cf_set in _CITY_FAMILY_GROUPS:
            if pw.station_or_agency in cf_set:
                city_family = cf_name
                break
        by_date_city_probe.setdefault(f"{city_family}::{pw.local_date_iso}::{pw.metric_kind}", []).append(pw)

    def _wx_pair_reasons(a: ParsedWeatherContract, b: ParsedWeatherContract, allow_high_low: bool = False) -> List[str]:
        rs: List[str] = []
        if not a.station_explicit or not b.station_explicit:
            rs.append(f"WEATHER_STATION_ICAO_UNSPECIFIED:{a.station_or_agency}_vs_{b.station_or_agency}")
        elif a.station_or_agency != b.station_or_agency:
            rs.append(f"WEATHER_STATION_ICAO_MISMATCH:{a.station_or_agency}_vs_{b.station_or_agency}")
        if a.local_date_iso != b.local_date_iso:
            rs.append(f"WEATHER_LOCAL_DATE_MISMATCH:{a.local_date_iso}_vs_{b.local_date_iso}")
        if (a.clock_sig or "") != (b.clock_sig or ""):
            rs.append(f"WEATHER_CLOCK_MISMATCH:{a.clock_sig or 'NONE'}_vs_{b.clock_sig or 'NONE'}")
        if a.unit != b.unit:
            rs.append(f"WEATHER_UNIT_MISMATCH:{a.unit}_vs_{b.unit}")
        if not allow_high_low and a.metric_kind != b.metric_kind:
            rs.append(f"WEATHER_METRIC_MISMATCH:{a.metric_kind}_vs_{b.metric_kind}")
        auth_a = extract_resolution_authority_signature(a.market)
        auth_b = extract_resolution_authority_signature(b.market)
        if auth_a == "UNSPECIFIED_AUTHORITY" or auth_b == "UNSPECIFIED_AUTHORITY":
            rs.append(f"WEATHER_AUTHORITY_UNSPECIFIED:{auth_a}_vs_{auth_b}")
        elif auth_a != auth_b:
            rs.append(f"WEATHER_AUTHORITY_MISMATCH:{auth_a}_vs_{auth_b}")
        fb_w = _fallback_resolution_mismatch_reason([a.market, b.market])
        if fb_w:
            rs.append(fb_w)
        if _has_non_cancel_half_payoff(a.market.description) or _has_non_cancel_half_payoff(b.market.description):
            rs.append("WEATHER_NONBINARY_BOUNDARY_PAYOUT")
        if a.is_integer_unit_oracle != b.is_integer_unit_oracle:
            rs.append("WEATHER_ORACLE_PRECISION_MISMATCH")
        tz_a, _ = extract_timezone_signature(a.market)
        tz_b, _ = extract_timezone_signature(b.market)
        if tz_a.startswith("CONFLICTING_TZ") or tz_b.startswith("CONFLICTING_TZ"):
            rs.append(f"WEATHER_TIMEZONE_CONFLICT:{tz_a}_vs_{tz_b}")
        elif tz_a != tz_b:
            rs.append(f"WEATHER_TIMEZONE_MISMATCH:{tz_a}_vs_{tz_b}")
        elif tz_a == "UNSPECIFIED" and (
            not a.market.description.strip()
            or a.market.description.strip() != b.market.description.strip()
            or a.market.resolution_source.strip() != b.market.resolution_source.strip()
            or a.market.end_ts is None
            or b.market.end_ts is None
            or abs(a.market.end_ts - b.market.end_ts) > 60.0
        ):
            rs.append("WEATHER_TIMEZONE_UNSPECIFIED")
        elif re.search(r"\blocal\s+time\b", f"{a.market.question} {a.market.event_title} {a.market.description} {b.market.question} {b.market.event_title} {b.market.description}", re.I):
            rs.append("WEATHER_TIMEZONE_LOCAL_TIME_AMBIGUOUS")
        exc_a = extract_exception_clause_signature(a.market)
        exc_b = extract_exception_clause_signature(b.market)
        if exc_a != exc_b:
            rs.append(f"WEATHER_EXCEPTION_CLAUSE_MISMATCH:{exc_a}_vs_{exc_b}")
        if _normalize_desc_for_parity(a.market, allow_high_low=allow_high_low) != _normalize_desc_for_parity(b.market, allow_high_low=allow_high_low):
            rs.append("WEATHER_DESCRIPTION_RULE_MISMATCH")
        if _wx_void_payouts(a.market) is None or _wx_void_payouts(b.market) is None:
            rs.append("WEATHER_VOID_RULE_UNSAFE")
        return rs

    # H.1: Catch Cross-Station (`KLGA` vs `KJFK`) or Unit (`°F` vs `°C`) Mismatch Traps on Same City/Date!
    for _ckey, cgrp in by_date_city_probe.items():
        stations_seen = {x.station_or_agency for x in cgrp}
        units_seen = {x.unit for x in cgrp}
        if len(stations_seen) > 1 or len(units_seen) > 1:
            # Emit explicit `CLASS_D` proof for mismatched pairs sharing overlapping numeric strikes
            for i in range(min(len(cgrp), 6)):
                for j in range(i + 1, min(len(cgrp), 8)):
                    a, b = cgrp[i], cgrp[j]
                    if a.station_or_agency == b.station_or_agency and a.unit == b.unit:
                        continue
                    rs = _wx_pair_reasons(a, b)
                    for r in rs:
                        _bump(r.split(":")[0])
                    states_bad = StateSpaceBuilder.two_market_logical_states(
                        a.market.yes_token_id, a.market.no_token_id,
                        b.market.yes_token_id, b.market.no_token_id,
                        relation="UNCONSTRAINED",
                        oracle_mismatch=True,
                    )
                    results.append(
                        _finalize_detected_opportunity(
                            ver, books, holdings,
                            candidate_id=_make_candidate_id("H", "WX_RULE_MISMATCH", [a.market.market_id, b.market.market_id]),
                            family="FAMILY_H_WEATHER_MEASURABLE",
                            sub_type="STATION_OR_UNIT_MISMATCH_TRAP",
                            relationship_type="INVALID_CROSS_STATION_OR_UNIT",
                            edge_proof_status="RULE_MISMATCH_REJECTED",
                            markets=[a.market, b.market],
                            legs=[
                                _build_leg_with_optional_inventory(a.market.no_token_id, a.market.market_id, f"NO[{a.station_or_agency} {a.low_val:g}{a.unit}]", holdings),
                                _build_leg_with_optional_inventory(b.market.yes_token_id, b.market.market_id, f"YES[{b.station_or_agency} {b.low_val:g}{b.unit}]", holdings),
                            ],
                            states=states_bad,
                            title_summary=f"[WX_MISMATCH] {a.station_or_agency} ({a.unit}) vs {b.station_or_agency} ({b.unit}) on {a.local_date_iso}",
                            rule_verified=False,
                            divergence_or_rejection_reasons=rs,
                        )
                    )

    # H.2: Same-Station / Same-Date / Same-Metric Contractual Structures
    for (st, dt_iso, mkind), grp in by_station_date_metric.items():
        if len(grp) < 2:
            continue
        up_wx = sorted([c for c in grp if c.comparator in {"GTE", "GT"}], key=lambda x: (x.low_val, 1 if x.comparator == "GT" else 0))
        dn_wx = sorted([c for c in grp if c.comparator in {"LTE", "LT"}], key=lambda x: (x.low_val, 0 if x.comparator == "LT" else 1))
        rg_wx = sorted([c for c in grp if c.comparator == "RANGE" and c.high_val is not None], key=lambda x: x.low_val)

        # H.2a: Upward threshold dominance (`>= T_hi => >= T_lo` -> `NO_hi + YES_lo`) across all non-equal pairs
        for i in range(min(len(up_wx), 10)):
            for j in range(i + 1, min(len(up_wx), 10)):
                c_lo, c_hi = up_wx[i], up_wx[j]
                if c_lo.market.market_id == c_hi.market.market_id or c_lo.unit != c_hi.unit:
                    continue
                if c_hi.low_val == c_lo.low_val and not (c_hi.comparator == "GT" and c_lo.comparator == "GTE"):
                    continue
                rs = _wx_pair_reasons(c_hi, c_lo)
                vp_hi = _wx_void_payouts(c_hi.market)
                vp_lo = _wx_void_payouts(c_lo.market)
                if vp_hi is not None and vp_lo is not None:
                    v_no_hi, v_yes_lo = vp_hi[1], vp_lo[0]
                    if v_no_hi + v_yes_lo < 1.0 - 1e-9:
                        if c_hi.market.cancel_rule_tag == "50_50" and c_lo.market.cancel_rule_tag == "NEGRISK_NO":
                            rs.append("ASYMMETRIC_VOID_SETTLEMENT_5050_VS_NEGRISK_NO")
                        else:
                            rs.append("VOID_SETTLEMENT_SUM_BELOW_ONE")
                    if not _wx_all_same_atomic_void_group([c_hi.market, c_lo.market]) and (
                        v_no_hi < 1.0 - 1e-9 or v_yes_lo < 1.0 - 1e-9
                    ):
                        rs.append("INDEPENDENT_VOID_SETTLEMENT_BELOW_ONE")
                for r in rs:
                    _bump(r.split(":")[0])
                states = _build_weather_sample_states([c_hi, c_lo]) if not rs else StateSpaceBuilder.two_market_logical_states(
                    c_hi.market.yes_token_id, c_hi.market.no_token_id,
                    c_lo.market.yes_token_id, c_lo.market.no_token_id,
                    relation="UNCONSTRAINED", oracle_mismatch=True,
                )
                results.append(
                    _finalize_detected_opportunity(
                        ver, books, holdings,
                        candidate_id=_make_candidate_id("H", "WX_UP_DOM", [c_hi.market.market_id, c_lo.market.market_id]),
                        family="FAMILY_H_WEATHER_MEASURABLE",
                        sub_type="WEATHER_THRESHOLD_DOMINANCE",
                        relationship_type="A_IMPLIES_B",
                        edge_proof_status="VERIFIED_MATHEMATICAL" if not rs else "RULE_MISMATCH_REJECTED",
                        markets=[c_hi.market, c_lo.market],
                        legs=[
                            _build_leg_with_optional_inventory(c_hi.market.no_token_id, c_hi.market.market_id, f"NO[{st}>={c_hi.low_val:g}{c_hi.unit}]", holdings),
                            _build_leg_with_optional_inventory(c_lo.market.yes_token_id, c_lo.market.market_id, f"YES[{st}>={c_lo.low_val:g}{c_lo.unit}]", holdings),
                        ],
                        states=states,
                        title_summary=f"[WX_DOM] {st} {dt_iso}: >={c_hi.low_val:g}{c_hi.unit} => >={c_lo.low_val:g}{c_lo.unit}",
                        rule_verified=len(rs) == 0,
                        rule_compatibility_notes=[f"station={st}", f"date={dt_iso}", f"unit={c_hi.unit}"],
                        divergence_or_rejection_reasons=rs,
                    )
                )

        # H.2a_dn: Downward threshold dominance (`<= T_lo => <= T_hi` -> `NO_lo + YES_hi`) across all ordered pairs
        for i in range(min(len(dn_wx), 10)):
            for j in range(i + 1, min(len(dn_wx), 10)):
                c_lo, c_hi = dn_wx[i], dn_wx[j]
                if c_lo.market.market_id == c_hi.market.market_id or c_lo.unit != c_hi.unit:
                    continue
                if c_hi.low_val == c_lo.low_val and not (c_lo.comparator == "LT" and c_hi.comparator == "LTE"):
                    continue
                rs = _wx_pair_reasons(c_lo, c_hi)
                vp_lo = _wx_void_payouts(c_lo.market)
                vp_hi = _wx_void_payouts(c_hi.market)
                if vp_lo is not None and vp_hi is not None:
                    v_no_lo, v_yes_hi = vp_lo[1], vp_hi[0]
                    if v_no_lo + v_yes_hi < 1.0 - 1e-9:
                        if c_lo.market.cancel_rule_tag == "50_50" and c_hi.market.cancel_rule_tag == "NEGRISK_NO":
                            rs.append("ASYMMETRIC_VOID_SETTLEMENT_5050_VS_NEGRISK_NO")
                        else:
                            rs.append("VOID_SETTLEMENT_SUM_BELOW_ONE")
                    if not _wx_all_same_atomic_void_group([c_lo.market, c_hi.market]) and (
                        v_no_lo < 1.0 - 1e-9 or v_yes_hi < 1.0 - 1e-9
                    ):
                        rs.append("INDEPENDENT_VOID_SETTLEMENT_BELOW_ONE")
                for r in rs:
                    _bump(r.split(":")[0])
                states = _build_weather_sample_states([c_lo, c_hi]) if not rs else StateSpaceBuilder.two_market_logical_states(
                    c_lo.market.yes_token_id, c_lo.market.no_token_id,
                    c_hi.market.yes_token_id, c_hi.market.no_token_id,
                    relation="UNCONSTRAINED", oracle_mismatch=True,
                )
                results.append(
                    _finalize_detected_opportunity(
                        ver, books, holdings,
                        candidate_id=_make_candidate_id("H", "WX_DN_DOM", [c_lo.market.market_id, c_hi.market.market_id]),
                        family="FAMILY_H_WEATHER_MEASURABLE",
                        sub_type="WEATHER_THRESHOLD_DOMINANCE",
                        relationship_type="A_IMPLIES_B",
                        edge_proof_status="VERIFIED_MATHEMATICAL" if not rs else "RULE_MISMATCH_REJECTED",
                        markets=[c_lo.market, c_hi.market],
                        legs=[
                            _build_leg_with_optional_inventory(c_lo.market.no_token_id, c_lo.market.market_id, f"NO[{st}<={c_lo.low_val:g}{c_lo.unit}]", holdings),
                            _build_leg_with_optional_inventory(c_hi.market.yes_token_id, c_hi.market.market_id, f"YES[{st}<={c_hi.low_val:g}{c_hi.unit}]", holdings),
                        ],
                        states=states,
                        title_summary=f"[WX_DN_DOM] {st} {dt_iso}: <={c_lo.low_val:g}{c_lo.unit} => <={c_hi.low_val:g}{c_hi.unit}",
                        rule_verified=len(rs) == 0,
                        rule_compatibility_notes=[f"station={st}", f"date={dt_iso}", f"unit={c_lo.unit}"],
                        divergence_or_rejection_reasons=rs,
                    )
                )

        # H.2b: Non-NegRisk / Cross-Event Disjoint Bracket `NO_i + NO_j` Pairs
        for i in range(min(len(rg_wx), 8)):
            for j in range(i + 1, min(len(rg_wx), 8)):
                ca, cb = rg_wx[i], rg_wx[j]
                assert ca.high_val is not None and cb.high_val is not None
                if ca.market.market_id == cb.market.market_id or ca.unit != cb.unit:
                    continue
                if bool(ca.market.event_id.strip()) and ca.market.event_id == cb.market.event_id and ca.market.neg_risk and cb.market.neg_risk:
                    continue  # Intra-event NegRisk bracket slate owned by Family C
                if ca.high_val >= cb.low_val:
                    continue  # Overlapping brackets are NOT mutually exclusive!
                rs = _wx_pair_reasons(ca, cb)
                vp_a = _wx_void_payouts(ca.market)
                vp_b = _wx_void_payouts(cb.market)
                if vp_a is not None and vp_b is not None:
                    v_no_a, v_no_b = vp_a[1], vp_b[1]
                    if v_no_a + v_no_b < 1.0 - 1e-9:
                        rs.append("VOID_SETTLEMENT_SUM_BELOW_ONE")
                    if not _wx_all_same_atomic_void_group([ca.market, cb.market]) and (
                        v_no_a < 1.0 - 1e-9 or v_no_b < 1.0 - 1e-9
                    ):
                        rs.append("INDEPENDENT_VOID_SETTLEMENT_BELOW_ONE")
                for r in rs:
                    _bump(r.split(":")[0])
                states = _build_weather_sample_states([ca, cb]) if not rs else StateSpaceBuilder.two_market_logical_states(
                    ca.market.yes_token_id, ca.market.no_token_id,
                    cb.market.yes_token_id, cb.market.no_token_id,
                    relation="UNCONSTRAINED", oracle_mismatch=True,
                )
                results.append(
                    _finalize_detected_opportunity(
                        ver, books, holdings,
                        candidate_id=_make_candidate_id("H", "WX_DISJOINT_BRACKETS", [ca.market.market_id, cb.market.market_id]),
                        family="FAMILY_H_WEATHER_MEASURABLE",
                        sub_type="WEATHER_DISJOINT_BRACKET_NO_PAIR",
                        relationship_type="MUTUAL_EXCLUSION",
                        edge_proof_status="VERIFIED_MATHEMATICAL" if not rs else "RULE_MISMATCH_REJECTED",
                        markets=[ca.market, cb.market],
                        legs=[
                            _build_leg_with_optional_inventory(ca.market.no_token_id, ca.market.market_id, f"NO[{ca.low_val:g}-{ca.high_val:g}{ca.unit}]", holdings),
                            _build_leg_with_optional_inventory(cb.market.no_token_id, cb.market.market_id, f"NO[{cb.low_val:g}-{cb.high_val:g}{cb.unit}]", holdings),
                        ],
                        states=states,
                        title_summary=f"[WX_DISJOINT] {st} {dt_iso}: NO({ca.low_val:g}-{ca.high_val:g}{ca.unit}) + NO({cb.low_val:g}-{cb.high_val:g}{cb.unit})",
                        rule_verified=len(rs) == 0,
                        rule_compatibility_notes=[f"station={st}", f"date={dt_iso}", f"unit={ca.unit}"],
                        divergence_or_rejection_reasons=rs,
                    )
                )

        # H.2c: Range `[T1, T2]` + Tail `>= T2+1` (or `>= T2`) vs Base `>= T1`
        if rg_wx and len(up_wx) >= 2:
            up_map = {u.low_val: u for u in up_wx}
            for crg in rg_wx:
                assert crg.high_val is not None
                cbase = up_map.get(crg.low_val)
                next_k = (crg.high_val + 1.0) if crg.is_integer_unit_oracle else crg.high_val
                ctail = up_map.get(next_k) or up_map.get(crg.high_val)
                if cbase is None or ctail is None or len({crg.market.market_id, cbase.market.market_id, ctail.market.market_id}) < 3:
                    continue
                rs = list(dict.fromkeys(_wx_pair_reasons(crg, cbase) + _wx_pair_reasons(crg, ctail)))
                states_cov = _build_weather_sample_states([crg, ctail, cbase])
                cov_tokens = (crg.market.yes_token_id, ctail.market.yes_token_id, cbase.market.no_token_id)
                for st_spec in states_cov:
                    if sum(st_spec.instrument_payouts.get(tid, 0.0) for tid in cov_tokens) < 1.0 - 1e-9:
                        rs.append(
                            f"WEATHER_VOID_STATE_GAP:{st_spec.state_id}"
                            if st_spec.is_edge_or_void_state
                            else f"WEATHER_COVER_STATE_GAP:{st_spec.state_id}"
                        )
                        break
                for r in rs:
                    _bump(r.split(":")[0])
                results.append(
                    _finalize_detected_opportunity(
                        ver, books, holdings,
                        candidate_id=_make_candidate_id("H", "WX_RANGE_COVER", [crg.market.market_id, ctail.market.market_id, cbase.market.market_id]),
                        family="FAMILY_H_WEATHER_MEASURABLE",
                        sub_type="WEATHER_RANGE_TAIL_COVER",
                        relationship_type="PARTITION_EQUIVALENCE",
                        edge_proof_status="VERIFIED_MATHEMATICAL" if not rs else "RULE_MISMATCH_REJECTED",
                        markets=[crg.market, ctail.market, cbase.market],
                        legs=[
                            _build_leg_with_optional_inventory(crg.market.yes_token_id, crg.market.market_id, f"YES[{crg.low_val:g}-{crg.high_val:g}]", holdings),
                            _build_leg_with_optional_inventory(ctail.market.yes_token_id, ctail.market.market_id, f"YES[>={ctail.low_val:g}]", holdings),
                            _build_leg_with_optional_inventory(cbase.market.no_token_id, cbase.market.market_id, f"NO[>={cbase.low_val:g}]", holdings),
                        ],
                        states=states_cov,
                        title_summary=f"[WX_COVER] {st} {dt_iso}: [{crg.low_val:g}-{crg.high_val:g}] + >={ctail.low_val:g} vs >={cbase.low_val:g}",
                        rule_verified=len(rs) == 0,
                        rule_compatibility_notes=[f"station={st}", f"date={dt_iso}", f"integer_grid={crg.is_integer_unit_oracle}"],
                        divergence_or_rejection_reasons=rs,
                    )
                )

        # H.2d: Downward Range + Tail Cover (`[T1, T2]` + `<= T1-1` (or `<= T1`) vs `<= T2` -> `YES_rg + YES_tail_dn + NO_base_dn`)
        if rg_wx and len(dn_wx) >= 2:
            dn_map = {d.low_val: d for d in dn_wx if d.comparator == "LTE"}
            for crg in rg_wx:
                assert crg.high_val is not None
                cbase_dn = dn_map.get(crg.high_val)
                prev_k = (crg.low_val - 1.0) if crg.is_integer_unit_oracle else crg.low_val
                ctail_dn = dn_map.get(prev_k) or dn_map.get(crg.low_val)
                if cbase_dn is None or ctail_dn is None or len({crg.market.market_id, cbase_dn.market.market_id, ctail_dn.market.market_id}) < 3:
                    continue
                rs = list(dict.fromkeys(_wx_pair_reasons(crg, cbase_dn) + _wx_pair_reasons(crg, ctail_dn)))
                states_cov_dn = _build_weather_sample_states([crg, ctail_dn, cbase_dn])
                cov_tokens_dn = (crg.market.yes_token_id, ctail_dn.market.yes_token_id, cbase_dn.market.no_token_id)
                for st_spec in states_cov_dn:
                    if sum(st_spec.instrument_payouts.get(tid, 0.0) for tid in cov_tokens_dn) < 1.0 - 1e-9:
                        rs.append(
                            f"WEATHER_VOID_STATE_GAP:{st_spec.state_id}"
                            if st_spec.is_edge_or_void_state
                            else f"WEATHER_COVER_STATE_GAP:{st_spec.state_id}"
                        )
                        break
                for r in rs:
                    _bump(r.split(":")[0])
                results.append(
                    _finalize_detected_opportunity(
                        ver, books, holdings,
                        candidate_id=_make_candidate_id("H", "WX_DN_RANGE_COVER", [crg.market.market_id, ctail_dn.market.market_id, cbase_dn.market.market_id]),
                        family="FAMILY_H_WEATHER_MEASURABLE",
                        sub_type="WEATHER_RANGE_TAIL_COVER",
                        relationship_type="PARTITION_EQUIVALENCE",
                        edge_proof_status="VERIFIED_MATHEMATICAL" if not rs else "RULE_MISMATCH_REJECTED",
                        markets=[crg.market, ctail_dn.market, cbase_dn.market],
                        legs=[
                            _build_leg_with_optional_inventory(crg.market.yes_token_id, crg.market.market_id, f"YES[{crg.low_val:g}-{crg.high_val:g}]", holdings),
                            _build_leg_with_optional_inventory(ctail_dn.market.yes_token_id, ctail_dn.market.market_id, f"YES[<={ctail_dn.low_val:g}]", holdings),
                            _build_leg_with_optional_inventory(cbase_dn.market.no_token_id, cbase_dn.market.market_id, f"NO[<={cbase_dn.low_val:g}]", holdings),
                        ],
                        states=states_cov_dn,
                        title_summary=f"[WX_DN_COVER] {st} {dt_iso}: [{crg.low_val:g}-{crg.high_val:g}] + <={ctail_dn.low_val:g} vs <={cbase_dn.low_val:g}",
                        rule_verified=len(rs) == 0,
                        rule_compatibility_notes=[f"station={st}", f"integer_grid={crg.is_integer_unit_oracle}"],
                        divergence_or_rejection_reasons=rs,
                    )
                )

    # H.3: Physical `Daily Low <= Daily High` Dominance on Same `(station, local_date, unit)`:
    #   Since `T_low <= T_high` identically on the same official daily summary:
    #     - `YES(High >= K1) + YES(Low <= K2)` covers EVERY physical state `(T_low <= T_high)` whenever `K1 <= K2`!
    for (st, dt_iso), all_st_grp in by_station_date_all.items():
        highs_gte = [c for c in all_st_grp if c.metric_kind == "TEMP_HIGH" and c.comparator == "GTE"]
        lows_lte = [c for c in all_st_grp if c.metric_kind == "TEMP_LOW" and c.comparator == "LTE"]
        for ch in highs_gte:
            for cl in lows_lte:
                if ch.unit != cl.unit or ch.low_val > cl.low_val:
                    continue
                rs = _wx_pair_reasons(ch, cl, allow_high_low=True)
                vp_h = _wx_void_payouts(ch.market)
                vp_l = _wx_void_payouts(cl.market)
                v_h = vp_h[0] if vp_h is not None else 0.0
                v_l = vp_l[0] if vp_l is not None else 0.0
                same_atomic_hl = _wx_all_same_atomic_void_group([ch.market, cl.market])
                if vp_h is not None and vp_l is not None:
                    if v_h + v_l < 1.0 - 1e-9:
                        rs.append("VOID_SETTLEMENT_SUM_BELOW_ONE")
                    if not same_atomic_hl and (v_h < 1.0 - 1e-9 or v_l < 1.0 - 1e-9):
                        rs.append("INDEPENDENT_VOID_SETTLEMENT_BELOW_ONE")
                for r in rs:
                    _bump(r.split(":")[0])
                if not rs:
                    hl_states = [
                        _mk_state("COLD_DAY", f"High < {ch.low_val:g} => Low <= High < {ch.low_val:g} <= {cl.low_val:g}", {ch.market.yes_token_id: 0.0, cl.market.yes_token_id: 1.0}, 0.33),
                        _mk_state("DIURNAL_SPREAD_JACKPOT", f"Low <= {cl.low_val:g} AND High >= {ch.low_val:g} (BOTH pay!)", {ch.market.yes_token_id: 1.0, cl.market.yes_token_id: 1.0}, 0.33),
                        _mk_state("WARM_NIGHT", f"Low > {cl.low_val:g} => High >= Low > {cl.low_val:g} >= {ch.low_val:g}", {ch.market.yes_token_id: 1.0, cl.market.yes_token_id: 0.0}, 0.33),
                        _mk_state("VOID_OUTAGE", "Station outage void", {ch.market.yes_token_id: v_h, cl.market.yes_token_id: v_l}, 0.01, is_edge_or_void_state=True),
                    ]
                    if not same_atomic_hl:
                        hl_states.extend(
                            [
                                _mk_state("VOID_CH_ONLY_CL_NO", "High voids while Low settles NO", {ch.market.yes_token_id: v_h, cl.market.yes_token_id: 0.0}, 0.0, is_edge_or_void_state=True),
                                _mk_state("VOID_CH_ONLY_CL_YES", "High voids while Low settles YES", {ch.market.yes_token_id: v_h, cl.market.yes_token_id: 1.0}, 0.0, is_edge_or_void_state=True),
                                _mk_state("VOID_CL_ONLY_CH_NO", "Low voids while High settles NO", {ch.market.yes_token_id: 0.0, cl.market.yes_token_id: v_l}, 0.0, is_edge_or_void_state=True),
                                _mk_state("VOID_CL_ONLY_CH_YES", "Low voids while High settles YES", {ch.market.yes_token_id: 1.0, cl.market.yes_token_id: v_l}, 0.0, is_edge_or_void_state=True),
                            ]
                        )
                else:
                    hl_states = StateSpaceBuilder.two_market_logical_states(
                        ch.market.yes_token_id, ch.market.no_token_id,
                        cl.market.yes_token_id, cl.market.no_token_id,
                        relation="UNCONSTRAINED",
                        cancel_rule_a=ch.market.cancel_rule_tag,
                        cancel_rule_b=cl.market.cancel_rule_tag,
                        oracle_mismatch=True,
                    )
                results.append(
                    _finalize_detected_opportunity(
                        ver, books, holdings,
                        candidate_id=_make_candidate_id("H", "WX_HIGH_GTE_LOW_BOX", [ch.market.market_id, cl.market.market_id]),
                        family="FAMILY_H_WEATHER_MEASURABLE",
                        sub_type="DAILY_HIGH_GTE_DAILY_LOW_PHYSICAL_COVER",
                        relationship_type="PHYSICAL_SUPERSET_COVER",
                        edge_proof_status="VERIFIED_MATHEMATICAL" if not rs else "RULE_MISMATCH_REJECTED",
                        markets=[ch.market, cl.market],
                        legs=[
                            _build_leg_with_optional_inventory(ch.market.yes_token_id, ch.market.market_id, f"YES[High>={ch.low_val:g}{ch.unit}]", holdings),
                            _build_leg_with_optional_inventory(cl.market.yes_token_id, cl.market.market_id, f"YES[Low<={cl.low_val:g}{cl.unit}]", holdings),
                        ],
                        states=hl_states,
                        title_summary=f"[WX_HIGH_LOW] {st} {dt_iso}: High>={ch.low_val:g}{ch.unit} + Low<={cl.low_val:g}{cl.unit}",
                        rule_verified=len(rs) == 0,
                        rule_compatibility_notes=[f"station={st}", f"date={dt_iso}", "T_low <= T_high physical invariant"],
                        divergence_or_rejection_reasons=rs,
                    )
                )

        # H.3b: NegRisk & Threshold High-vs-Low Mutual Exclusion (`NO(B_L) + NO(B_H)` whenever `min(B_L) > max(B_H)`)
        def _wx_bounds(c: ParsedWeatherContract) -> Optional[Tuple[float, bool, float, bool]]:
            if c.comparator == "RANGE" and c.high_val is not None:
                return float(c.low_val), True, float(c.high_val), True
            if c.comparator == "GTE":
                return float(c.low_val), True, float("inf"), False
            if c.comparator == "GT":
                return float(c.low_val), False, float("inf"), False
            if c.comparator == "LTE":
                return float("-inf"), False, float(c.low_val), True
            if c.comparator == "LT":
                return float("-inf"), False, float(c.low_val), False
            return None

        highs_all = [c for c in all_st_grp if c.metric_kind == "TEMP_HIGH"]
        lows_all = [c for c in all_st_grp if c.metric_kind == "TEMP_LOW"]
        seen_hl_pairs: Set[Tuple[str, str]] = set()
        for ch in highs_all:
            bh = _wx_bounds(ch)
            if bh is None:
                continue
            lo_h, lo_h_inc, hi_h, hi_h_inc = bh
            for cl in lows_all:
                if ch.market.market_id == cl.market.market_id or ch.unit != cl.unit:
                    continue
                bl = _wx_bounds(cl)
                if bl is None:
                    continue
                lo_l, lo_l_inc, hi_l, hi_l_inc = bl
                same_nr_grp = _wx_all_same_atomic_void_group([ch.market, cl.market])
                is_disjoint_hl = (
                    math.isfinite(lo_l)
                    and math.isfinite(hi_h)
                    and (lo_l > hi_h or (lo_l == hi_h and not (lo_l_inc and hi_h_inc)))
                )
                if is_disjoint_hl:
                    pair_k = (cl.market.no_token_id, ch.market.no_token_id)
                    if pair_k not in seen_hl_pairs:
                        seen_hl_pairs.add(pair_k)
                        rs = _wx_pair_reasons(ch, cl, allow_high_low=True)
                        vp_h = _wx_void_payouts(ch.market)
                        vp_l = _wx_void_payouts(cl.market)
                        v_no_h = vp_h[1] if vp_h is not None else 0.0
                        v_no_l = vp_l[1] if vp_l is not None else 0.0
                        if vp_h is not None and vp_l is not None:
                            if v_no_l + v_no_h < 1.0 - 1e-9:
                                rs.append("VOID_SETTLEMENT_SUM_BELOW_ONE")
                            if not same_nr_grp and (v_no_l < 1.0 - 1e-9 or v_no_h < 1.0 - 1e-9):
                                rs.append("INDEPENDENT_VOID_SETTLEMENT_BELOW_ONE")
                        if not rs:
                            l1_hl = _quick_l1_buy_cost_sum(
                                [(cl.market.no_token_id, cl.market), (ch.market.no_token_id, ch.market)],
                                books,
                            )
                            if l1_hl is None or l1_hl > 1.0 + DORMANT_NEAR_MISS_MAX_DEFICIT_PER_UNIT:
                                continue
                        for r in rs:
                            _bump(r.split(":")[0])
                        if not rs:
                            hl_me_states = [
                                _mk_state("HL_IN_LOW", "T_low in B_L, T_high not in B_H", {cl.market.no_token_id: 0.0, ch.market.no_token_id: 1.0}, 0.33),
                                _mk_state("HL_IN_HIGH", "T_high in B_H, T_low not in B_L", {cl.market.no_token_id: 1.0, ch.market.no_token_id: 0.0}, 0.33),
                                _mk_state("HL_NEITHER", "T_low not in B_L and T_high not in B_H", {cl.market.no_token_id: 1.0, ch.market.no_token_id: 1.0}, 0.33),
                                _mk_state("VOID_OUTAGE", "Station outage void", {cl.market.no_token_id: v_no_l, ch.market.no_token_id: v_no_h}, 0.01, is_edge_or_void_state=True),
                            ]
                            if not same_nr_grp:
                                hl_me_states.extend(
                                    [
                                        _mk_state("VOID_CL_ONLY_CH_YES", "Low voids while High settles YES", {cl.market.no_token_id: v_no_l, ch.market.no_token_id: 0.0}, 0.0, is_edge_or_void_state=True),
                                        _mk_state("VOID_CL_ONLY_CH_NO", "Low voids while High settles NO", {cl.market.no_token_id: v_no_l, ch.market.no_token_id: 1.0}, 0.0, is_edge_or_void_state=True),
                                        _mk_state("VOID_CH_ONLY_CL_YES", "High voids while Low settles YES", {cl.market.no_token_id: 0.0, ch.market.no_token_id: v_no_h}, 0.0, is_edge_or_void_state=True),
                                        _mk_state("VOID_CH_ONLY_CL_NO", "High voids while Low settles NO", {cl.market.no_token_id: 1.0, ch.market.no_token_id: v_no_h}, 0.0, is_edge_or_void_state=True),
                                    ]
                                )
                        else:
                            hl_me_states = StateSpaceBuilder.two_market_logical_states(
                                cl.market.yes_token_id, cl.market.no_token_id,
                                ch.market.yes_token_id, ch.market.no_token_id,
                                relation="UNCONSTRAINED",
                                cancel_rule_a=cl.market.cancel_rule_tag,
                                cancel_rule_b=ch.market.cancel_rule_tag,
                                oracle_mismatch=True,
                            )
                        results.append(
                            _finalize_detected_opportunity(
                                ver, books, holdings,
                                candidate_id=_make_candidate_id("H", "WX_HL_NR_CORR", [cl.market.market_id, ch.market.market_id]),
                                family="FAMILY_H_WEATHER_MEASURABLE",
                                sub_type="WX_HIGH_LOW_NEGRISK_CORRIDOR",
                                relationship_type="MUTUAL_EXCLUSION",
                                edge_proof_status="VERIFIED_MATHEMATICAL" if not rs else "RULE_MISMATCH_REJECTED",
                                markets=[cl.market, ch.market],
                                legs=[
                                    _build_leg_with_optional_inventory(cl.market.no_token_id, cl.market.market_id, f"NO[Low:{cl.low_val:g}]", holdings),
                                    _build_leg_with_optional_inventory(ch.market.no_token_id, ch.market.market_id, f"NO[High:{ch.low_val:g}]", holdings),
                                ],
                                states=hl_me_states,
                                title_summary=f"[WX_HL_NR_CORR] {st} {dt_iso}: NO(Low {cl.low_val:g}) + NO(High {ch.low_val:g}{ch.unit})",
                                rule_verified=len(rs) == 0,
                                rule_compatibility_notes=[f"station={st}", f"date={dt_iso}", "T_low <= T_high mutual exclusion"],
                                divergence_or_rejection_reasons=rs,
                                is_statistical_or_cross_oracle_only=False,
                            )
                        )

                # H.3c: Thresholds vs NegRisk Bucket Implication (`High in B_H => Low <= K_L` and `Low in B_L => High >= K_H`)
                if cl.comparator in {"LTE", "LT"} and math.isfinite(hi_h) and (
                    hi_h < cl.low_val or (hi_h == cl.low_val and (cl.comparator == "LTE" or not hi_h_inc))
                ):
                    pair_k = (ch.market.no_token_id, cl.market.yes_token_id)
                    if pair_k not in seen_hl_pairs:
                        seen_hl_pairs.add(pair_k)
                        rs = _wx_pair_reasons(ch, cl, allow_high_low=True)
                        vp_h = _wx_void_payouts(ch.market)
                        vp_l = _wx_void_payouts(cl.market)
                        v_no_h = vp_h[1] if vp_h is not None else 0.0
                        v_yes_l = vp_l[0] if vp_l is not None else 0.0
                        if vp_h is not None and vp_l is not None:
                            if v_no_h + v_yes_l < 1.0 - 1e-9:
                                rs.append("VOID_SETTLEMENT_SUM_BELOW_ONE")
                            if not same_nr_grp and (v_no_h < 1.0 - 1e-9 or v_yes_l < 1.0 - 1e-9):
                                rs.append("INDEPENDENT_VOID_SETTLEMENT_BELOW_ONE")
                        if not rs:
                            l1_imp = _quick_l1_buy_cost_sum(
                                [(ch.market.no_token_id, ch.market), (cl.market.yes_token_id, cl.market)],
                                books,
                            )
                            if l1_imp is None or l1_imp > 1.0 + DORMANT_NEAR_MISS_MAX_DEFICIT_PER_UNIT:
                                continue
                        for r in rs:
                            _bump(r.split(":")[0])
                        if not rs:
                            imp_states = [
                                _mk_state("IN_HIGH", f"High in B_H => Low <= {cl.low_val:g}", {ch.market.no_token_id: 0.0, cl.market.yes_token_id: 1.0}, 0.33),
                                _mk_state("OUT_HIGH_LOW_OK", f"High not in B_H and Low <= {cl.low_val:g}", {ch.market.no_token_id: 1.0, cl.market.yes_token_id: 1.0}, 0.33),
                                _mk_state("OUT_HIGH_LOW_NO", f"High not in B_H and Low > {cl.low_val:g}", {ch.market.no_token_id: 1.0, cl.market.yes_token_id: 0.0}, 0.33),
                                _mk_state("VOID_OUTAGE", "Station outage void", {ch.market.no_token_id: v_no_h, cl.market.yes_token_id: v_yes_l}, 0.01, is_edge_or_void_state=True),
                            ]
                            if not same_nr_grp:
                                imp_states.extend(
                                    [
                                        _mk_state("VOID_CH_ONLY_CL_NO", "High voids while Low settles NO", {ch.market.no_token_id: v_no_h, cl.market.yes_token_id: 0.0}, 0.0, is_edge_or_void_state=True),
                                        _mk_state("VOID_CH_ONLY_CL_YES", "High voids while Low settles YES", {ch.market.no_token_id: v_no_h, cl.market.yes_token_id: 1.0}, 0.0, is_edge_or_void_state=True),
                                        _mk_state("VOID_CL_ONLY_CH_YES", "Low voids while High settles YES", {ch.market.no_token_id: 0.0, cl.market.yes_token_id: v_yes_l}, 0.0, is_edge_or_void_state=True),
                                        _mk_state("VOID_CL_ONLY_CH_NO", "Low voids while High settles NO", {ch.market.no_token_id: 1.0, cl.market.yes_token_id: v_yes_l}, 0.0, is_edge_or_void_state=True),
                                    ]
                                )
                        else:
                            imp_states = StateSpaceBuilder.two_market_logical_states(
                                ch.market.yes_token_id, ch.market.no_token_id,
                                cl.market.yes_token_id, cl.market.no_token_id,
                                relation="UNCONSTRAINED",
                                cancel_rule_a=ch.market.cancel_rule_tag,
                                cancel_rule_b=cl.market.cancel_rule_tag,
                                oracle_mismatch=True,
                            )
                        results.append(
                            _finalize_detected_opportunity(
                                ver, books, holdings,
                                candidate_id=_make_candidate_id("H", "WX_HL_IMP_LOW", [ch.market.market_id, cl.market.market_id]),
                                family="FAMILY_H_WEATHER_MEASURABLE",
                                sub_type="WX_HIGH_LOW_NEGRISK_CORRIDOR",
                                relationship_type="A_IMPLIES_B",
                                edge_proof_status="VERIFIED_MATHEMATICAL" if not rs else "RULE_MISMATCH_REJECTED",
                                markets=[ch.market, cl.market],
                                legs=[
                                    _build_leg_with_optional_inventory(ch.market.no_token_id, ch.market.market_id, f"NO[High:{ch.low_val:g}]", holdings),
                                    _build_leg_with_optional_inventory(cl.market.yes_token_id, cl.market.market_id, f"YES[Low<={cl.low_val:g}]", holdings),
                                ],
                                states=imp_states,
                                title_summary=f"[WX_HL_IMP] {st} {dt_iso}: NO(High {ch.low_val:g}) + YES(Low<={cl.low_val:g}{cl.unit})",
                                rule_verified=len(rs) == 0,
                                rule_compatibility_notes=[f"station={st}", f"date={dt_iso}", "T_low <= T_high implication"],
                                divergence_or_rejection_reasons=rs,
                                is_statistical_or_cross_oracle_only=False,
                            )
                        )

                if ch.comparator in {"GTE", "GT"} and math.isfinite(lo_l) and (
                    lo_l > ch.low_val or (lo_l == ch.low_val and (ch.comparator == "GTE" or not lo_l_inc))
                ):
                    pair_k = (cl.market.no_token_id, ch.market.yes_token_id)
                    if pair_k not in seen_hl_pairs:
                        seen_hl_pairs.add(pair_k)
                        rs = _wx_pair_reasons(cl, ch, allow_high_low=True)
                        vp_l = _wx_void_payouts(cl.market)
                        vp_h = _wx_void_payouts(ch.market)
                        v_no_l = vp_l[1] if vp_l is not None else 0.0
                        v_yes_h = vp_h[0] if vp_h is not None else 0.0
                        if vp_l is not None and vp_h is not None:
                            if v_no_l + v_yes_h < 1.0 - 1e-9:
                                rs.append("VOID_SETTLEMENT_SUM_BELOW_ONE")
                            if not same_nr_grp and (v_no_l < 1.0 - 1e-9 or v_yes_h < 1.0 - 1e-9):
                                rs.append("INDEPENDENT_VOID_SETTLEMENT_BELOW_ONE")
                        if not rs:
                            l1_imp = _quick_l1_buy_cost_sum(
                                [(cl.market.no_token_id, cl.market), (ch.market.yes_token_id, ch.market)],
                                books,
                            )
                            if l1_imp is None or l1_imp > 1.0 + DORMANT_NEAR_MISS_MAX_DEFICIT_PER_UNIT:
                                continue
                        for r in rs:
                            _bump(r.split(":")[0])
                        if not rs:
                            imp_states = [
                                _mk_state("IN_LOW", f"Low in B_L => High >= {ch.low_val:g}", {cl.market.no_token_id: 0.0, ch.market.yes_token_id: 1.0}, 0.33),
                                _mk_state("OUT_LOW_HIGH_OK", f"Low not in B_L and High >= {ch.low_val:g}", {cl.market.no_token_id: 1.0, ch.market.yes_token_id: 1.0}, 0.33),
                                _mk_state("OUT_LOW_HIGH_NO", f"Low not in B_L and High < {ch.low_val:g}", {cl.market.no_token_id: 1.0, ch.market.yes_token_id: 0.0}, 0.33),
                                _mk_state("VOID_OUTAGE", "Station outage void", {cl.market.no_token_id: v_no_l, ch.market.yes_token_id: v_yes_h}, 0.01, is_edge_or_void_state=True),
                            ]
                            if not same_nr_grp:
                                imp_states.extend(
                                    [
                                        _mk_state("VOID_CL_ONLY_CH_NO", "Low voids while High settles NO", {cl.market.no_token_id: v_no_l, ch.market.yes_token_id: 0.0}, 0.0, is_edge_or_void_state=True),
                                        _mk_state("VOID_CL_ONLY_CH_YES", "Low voids while High settles YES", {cl.market.no_token_id: v_no_l, ch.market.yes_token_id: 1.0}, 0.0, is_edge_or_void_state=True),
                                        _mk_state("VOID_CH_ONLY_CL_YES", "High voids while Low settles YES", {cl.market.no_token_id: 0.0, ch.market.yes_token_id: v_yes_h}, 0.0, is_edge_or_void_state=True),
                                        _mk_state("VOID_CH_ONLY_CL_NO", "High voids while Low settles NO", {cl.market.no_token_id: 1.0, ch.market.yes_token_id: v_yes_h}, 0.0, is_edge_or_void_state=True),
                                    ]
                                )
                        else:
                            imp_states = StateSpaceBuilder.two_market_logical_states(
                                cl.market.yes_token_id, cl.market.no_token_id,
                                ch.market.yes_token_id, ch.market.no_token_id,
                                relation="UNCONSTRAINED",
                                cancel_rule_a=cl.market.cancel_rule_tag,
                                cancel_rule_b=ch.market.cancel_rule_tag,
                                oracle_mismatch=True,
                            )
                        results.append(
                            _finalize_detected_opportunity(
                                ver, books, holdings,
                                candidate_id=_make_candidate_id("H", "WX_HL_IMP_HIGH", [cl.market.market_id, ch.market.market_id]),
                                family="FAMILY_H_WEATHER_MEASURABLE",
                                sub_type="WX_HIGH_LOW_NEGRISK_CORRIDOR",
                                relationship_type="A_IMPLIES_B",
                                edge_proof_status="VERIFIED_MATHEMATICAL" if not rs else "RULE_MISMATCH_REJECTED",
                                markets=[cl.market, ch.market],
                                legs=[
                                    _build_leg_with_optional_inventory(cl.market.no_token_id, cl.market.market_id, f"NO[Low:{cl.low_val:g}]", holdings),
                                    _build_leg_with_optional_inventory(ch.market.yes_token_id, ch.market.market_id, f"YES[High>={ch.low_val:g}]", holdings),
                                ],
                                states=imp_states,
                                title_summary=f"[WX_HL_IMP] {st} {dt_iso}: NO(Low {cl.low_val:g}) + YES(High>={ch.low_val:g}{ch.unit})",
                                rule_verified=len(rs) == 0,
                                rule_compatibility_notes=[f"station={st}", f"date={dt_iso}", "T_low <= T_high implication"],
                                divergence_or_rejection_reasons=rs,
                                is_statistical_or_cross_oracle_only=False,
                            )
                        )

    # H.4: Optional `D-006` External METAR Verification Pruning (strictly capped at `CLASS_C`, NEVER `CLASS_A/B`!)
    if observations:
        obs_by_st_dt: Dict[Tuple[str, str], MetarObservationSnapshot] = {
            (ob.station_icao.upper(), ob.local_date_iso): ob for ob in observations
        }
        for pw in parsed_wx:
            ob = obs_by_st_dt.get((pw.station_or_agency.upper(), pw.local_date_iso))
            if ob is None or ob.unit.upper() != pw.unit.upper() or pw.metric_kind != "TEMP_HIGH" or ob.observed_high is None:
                continue

            d006_reasons: List[str] = []
            has_raw_dollar = "$" in str(ob.raw_metar or "").split() or str(ob.raw_metar or "").strip().endswith("$")
            if ob.has_dollar_maintenance_flag or has_raw_dollar:
                d006_reasons.append("D006_ASOS_DOLLAR_MAINTENANCE_BLOCK")
            if ob.is_speci_or_corrected:
                d006_reasons.append("D006_SPECI_OR_CORRECTED_REPORT_EXCLUDED")
            if not pw.station_explicit:
                d006_reasons.append("WEATHER_STATION_ICAO_UNSPECIFIED")

            cushion = (
                (0.05 if pw.unit == "C" else 0.09)
                if ob.has_exact_tenths_t_group
                else (D006_UNVERIFIED_SENSOR_CUSHION_C if pw.unit == "C" else D006_UNVERIFIED_SENSOR_CUSHION_F)
            )
            # Conservative lower bound on already-reached daily high = `observed_high - cushion`
            conservative_min_high = float(ob.observed_high) - cushion

            # Check if an upper bound (`LTE`, `LT`, or `RANGE` with `high_val`) is already exceeded by `conservative_min_high`!
            upper_cap = pw.high_val if pw.comparator == "RANGE" else (pw.low_val if pw.comparator in {"LTE", "LT"} else None)
            if upper_cap is None:
                continue
            # Under Wunderground integer rounding, e.g., `76°F` bracket caps out at `76.49°F` before rounding to `77°F`
            effective_cap = (upper_cap + 0.499) if pw.is_integer_unit_oracle else upper_cap

            if conservative_min_high <= effective_cap and not d006_reasons:
                # Check if raw `observed_high` WITHOUT cushion would have falsely triggered -> record `D006` cushion block!
                if float(ob.observed_high) > effective_cap:
                    d006_reasons.append(f"D006_ROUNDING_CUSHION_BLOCK:obs={ob.observed_high:g}_cushion={cushion:g}_cap={effective_cap:g}")
                else:
                    continue

            for r in d006_reasons:
                _bump(r.split(":")[0])

            # Even when `D-006` passes cleanly, external METAR != contractual Wunderground post-day table:
            # include `0.015` probability post-audit revision state so `min_w < 0` and set `is_statistical_or_cross_oracle_only=True` (`CLASS_C` max)!
            states_metar = [
                _mk_state("METAR_CONFIRMED_NO", f"Official high >= {conservative_min_high:.2f}{pw.unit} > {upper_cap:g}{pw.unit}", {pw.market.no_token_id: 1.0, pw.market.yes_token_id: 0.0}, 0.985),
                _mk_state("WUNDERGROUND_CLIMO_REVISION_RISK", "Official Wunderground daily summary revises sensor spike", {pw.market.no_token_id: 0.0, pw.market.yes_token_id: 1.0}, 0.015, is_edge_or_void_state=True),
            ]
            rule_ok = len(d006_reasons) == 0
            results.append(
                _finalize_detected_opportunity(
                    ver, books, holdings,
                    candidate_id=_make_candidate_id("H", "WX_METAR_PRUNE", [pw.market.market_id]),
                    family="FAMILY_H_WEATHER_MEASURABLE",
                    sub_type="D006_METAR_SENSOR_PRUNING",
                    relationship_type="EXTERNAL_OBSERVATION_VERIFICATION",
                    edge_proof_status="EXTERNAL_SENSOR_CLASS_C" if rule_ok else "RULE_MISMATCH_REJECTED",
                    markets=[pw.market],
                    legs=[_build_leg_with_optional_inventory(pw.market.no_token_id, pw.market.market_id, f"NO[{pw.station_or_agency}<={upper_cap:g}{pw.unit}]", holdings)],
                    states=states_metar,
                    title_summary=f"[D006_METAR] {pw.station_or_agency} {pw.local_date_iso}: obs={ob.observed_high:g}{pw.unit} (cush={cushion:g}) vs <={upper_cap:g}{pw.unit}",
                    rule_verified=rule_ok,
                    rule_compatibility_notes=[
                        f"station={pw.station_or_agency}",
                        f"t_group={ob.has_exact_tenths_t_group}",
                        f"cushion={cushion:g}{pw.unit}",
                        "External METAR strictly capped at CLASS_C (never contractual CLASS_A/B)",
                    ],
                    divergence_or_rejection_reasons=d006_reasons,
                    is_statistical_or_cross_oracle_only=True,
                )
            )

    return _rank_and_cap_opportunities(results, max_candidates), rejection_counts



# ---------------------------------------------------------------------------
# 9. FAMILY I — Duplicated & Near-Duplicated Markets (`CLASS_B` vs `CLASS_C`/`CLASS_D`)
# ---------------------------------------------------------------------------

_DUP_NUM_TOKEN_RE = re.compile(r"(?<![a-z0-9])[+\-]?\s*\$?\d+(?:,\d{3})*(?:\.\d+)?%?[kmbt]?", re.IGNORECASE)
_NEGATION_TOKENS = frozenset({"not", "no", "never", "without", "fail", "fails", "lose", "under", "below", "less", "fewer"})
_DIRECTION_OPPOSITE_GROUPS: Tuple[FrozenSet[str], ...] = (
    frozenset({"above", "over", "higher", "more", "exceed", "reach", "hit"}),
    frozenset({"below", "under", "lower", "less", "dip", "drop", "fall"}),
)


_SUBEVENT_CONTEXT_DEP_RE = re.compile(
    r"\b(?:game|map|set|inning|quarter|half|period|round)\s+[1-9]\b|"
    r"\b(?:barracks|first\s+blood|tower|dragon|roshan|baron|inhibitor|kills|corners|"
    r"clean\s+sheet|both\s+teams\s+to\s+score|double\s+chance|draw\s+no\s+bet|"
    r"handicap|moneyline|spread|o/u|over/under|winning\s+party|turnout)\b",
    re.IGNORECASE,
)


def _event_fixture_tokens(m: CanonicalBinaryMarket, raw_q_l: str) -> Tuple[str, ...]:
    """Extracts event/fixture tokens when `m.question` is a generic sub-event prop tied to `m.event_title`."""
    ev_t = str(m.event_title or "").strip()
    if not ev_t:
        return ()
    ev_l = re.sub(r"[^a-z0-9.\-'\s]", " ", ev_t.lower())
    ev_toks = [t for t in re.findall(r"[a-z0-9]{2,}", ev_l) if t not in _STOPWORDS]
    has_vs = bool(re.search(r"\b(?:vs\.?|v\.?)\b|\s@\s", ev_t, re.I))
    has_sub = bool(m.sports_market_type) or bool(_SUBEVENT_CONTEXT_DEP_RE.search(raw_q_l))
    missing_vs_tok = False
    if has_vs:
        vs_parts = re.split(r"\s+(?:vs\.?|v\.?|@)\s+", ev_t, maxsplit=1, flags=re.I)
        for part in vs_parts:
            p_toks = [t for t in re.findall(r"[a-z0-9]{2,}", part.lower()) if t not in _STOPWORDS and len(t) >= 2]
            if p_toks and not all(pt in raw_q_l for pt in p_toks[:2]):
                missing_vs_tok = True
                break
    if not (has_sub or missing_vs_tok):
        return ()
    return tuple(ev_toks)


def _proposition_signature_for_dup(m: CanonicalBinaryMarket) -> Tuple[str, FrozenSet[str], Tuple[str, ...], FrozenSet[str]]:
    """
    Returns `(canonical_stem, content_tokens, ordered_numeric_tokens, polarity_markers)` for fast O(N)
    duplicate & near-duplicate indexing without confusing distinct strike/date rungs (`$90k` vs `$95k`),
    opposite signed handicaps/temperatures (`-3.5` vs `+3.5`, `-5°F` vs `5°F`), or identical generic
    sub-event props (`Game 2 Barracks`, `Map 1 Winner`) belonging to different event matchups!
    """
    raw_q = m.question.strip()
    if m.group_item_title and m.group_item_title.lower() not in raw_q.lower():
        # Include `group_item_title` if `question` omits it so generic sub-questions don't false-collide
        raw_q = f"{raw_q} {m.group_item_title.strip()}"
    q_l_pre = raw_q.lower()
    ev_fix_toks = _event_fixture_tokens(m, q_l_pre)
    if ev_fix_toks:
        raw_q = f"{raw_q} {' '.join(ev_fix_toks)}"
    q_l = raw_q.lower()
    nums = tuple(re.sub(r"[\s,]", "", n).lower() for n in _DUP_NUM_TOKEN_RE.findall(q_l))
    words_all = re.findall(r"(?<![a-z0-9])[+\-]\d+(?:\.\d+)?|[a-z0-9$%.]+", q_l)
    content = frozenset(w for w in words_all if w not in _STOPWORDS and len(w) >= 2)
    pol = frozenset(w for w in words_all if w in _NEGATION_TOKENS)
    stem = " ".join(w for w in words_all if w not in _STOPWORDS)
    return stem, content, nums, pol


def _description_clause_jaccard(desc_a: str, desc_b: str) -> float:
    ta = {w for w in re.findall(r"[a-z0-9]{3,}", str(desc_a or "").lower()) if w not in _STOPWORDS}
    tb = {w for w in re.findall(r"[a-z0-9]{3,}", str(desc_b or "").lower()) if w not in _STOPWORDS}
    if not ta and not tb:
        return 0.0
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / float(len(ta | tb))


def detect_family_i_duplicate_markets(
    markets: Sequence[CanonicalBinaryMarket],
    books: Mapping[str, InstrumentOrderBook],
    *,
    verifier: Optional[UniversalArbVerifier] = None,
    holdings: Optional[Mapping[str, InventoryHolding]] = None,
    max_candidates: int = 350,
) -> Tuple[List[DetectedOpportunity], Dict[str, int]]:
    """
    Family I — Cross-Event Duplicated & Near-Duplicated Market Matcher:
      - Indexes all active binary markets across the full universe via exact stem + sorted token/number buckets.
      - Audits 6 formal rule-equivalence axes:
          (1) `proposition_equivalence` (zero numeric/polarity/comparator conflict, token Jaccard `>= 0.90`),
          (2) `resolution_authority` parity (explicit & identical),
          (3) `cutoff_timestamp` parity (`|end_1 - end_2| <= 60s`),
          (4) `timezone` parity (`tz_1 == tz_2 != UNSPECIFIED`),
          (5) `void_and_adapter` parity (`cancel_rule` & `resolved_by` match),
          (6) `description_clause_parity` (`exception_sig` match & rule-text Jaccard `>= 0.85`).
      - Classification:
          * All 6 axes pass (`PROVEN_STATE_IDENTICAL`) -> `StateSpaceBuilder(..., relation='EQUIVALENT')` ->
            `CLASS_B` when L2 net `min_w > 0` (`CLASS_A` only if 1 leg is unlocked inventory; `CLASS_E` + dormant if near-miss).
          * Near-duplicate with rule divergence (`RULE_DIVERGENT_NEAR_DUPLICATE`):
              - Minor cross-oracle / wording divergence (`cutoff <= 3600s`, same polarity/numbers, positive main-state EV)
                -> `CLASS_C` (`is_statistical_or_cross_oracle_only=True`, explicit `(1,0)/(0,1)` basis-risk states) with exact `divergence_notes`.
              - Structural / cutoff / void / unspecified-rule divergence -> `CLASS_D` (`rule_verified=False`) with exact `divergence_notes`.
    """
    ver = verifier or UniversalArbVerifier()
    results: List[DetectedOpportunity] = []
    rejection_counts: Dict[str, int] = {}

    def _bump(r: str) -> None:
        rejection_counts[r] = rejection_counts.get(r, 0) + 1

    active = [
        m for m in markets
        if not m.closed_or_archived and m.is_standard_yes_no and m.yes_token_id and m.no_token_id
        and not m.is_placeholder_outcome and not m.is_other_outcome and not m.is_d001_disputed_quarantined()
    ]

    sigs: List[Tuple[CanonicalBinaryMarket, str, FrozenSet[str], Tuple[str, ...], FrozenSet[str]]] = []
    by_exact_stem: Dict[str, List[int]] = {}
    by_anchor_bucket: Dict[Tuple[Tuple[str, ...], Tuple[str, ...]], List[int]] = {}

    # Compute document frequency of content tokens so anchor buckets pick the RAREST informative tokens!
    doc_freq: Dict[str, int] = {}
    for m in active:
        stem, ctoks, nums, pol = _proposition_signature_for_dup(m)
        if len(ctoks) < 3:
            continue
        idx = len(sigs)
        sigs.append((m, stem, ctoks, nums, pol))
        for tok in ctoks:
            doc_freq[tok] = doc_freq.get(tok, 0) + 1
        by_exact_stem.setdefault(stem, []).append(idx)

    for idx, (m, stem, ctoks, nums, _pol) in enumerate(sigs):
        # Pick 3 rarest non-numeric words + `nums` tuple to catch reworded near-duplicates in O(N)!
        non_num_words = sorted([w for w in ctoks if not any(ch.isdigit() for ch in w)], key=lambda w: (doc_freq.get(w, 0), w))
        if len(non_num_words) >= 3:
            anchor = (tuple(non_num_words[:3]), nums)
            by_anchor_bucket.setdefault(anchor, []).append(idx)
        if len(non_num_words) >= 4:
            anchor2 = (tuple(non_num_words[1:4]), nums)
            by_anchor_bucket.setdefault(anchor2, []).append(idx)

    candidate_idx_pairs: Set[Tuple[int, int]] = set()
    for bucket in list(by_exact_stem.values()) + list(by_anchor_bucket.values()):
        if len(bucket) < 2 or len(bucket) > 25:
            continue
        for a_pos in range(len(bucket)):
            for b_pos in range(a_pos + 1, len(bucket)):
                i1, i2 = (bucket[a_pos], bucket[b_pos]) if bucket[a_pos] < bucket[b_pos] else (bucket[b_pos], bucket[a_pos])
                candidate_idx_pairs.add((i1, i2))

    for i1, i2 in sorted(candidate_idx_pairs):
        m1, stem1, ctoks1, nums1, pol1 = sigs[i1]
        m2, stem2, ctoks2, nums2, pol2 = sigs[i2]

        if m1.market_id == m2.market_id:
            continue
        if m1.condition_id and m1.condition_id == m2.condition_id:
            continue
        # Require same numeric anchor tuple so distinct strike/date rungs are never misclassified as duplicates
        if nums1 != nums2:
            continue

        union_len = len(ctoks1 | ctoks2)
        if union_len == 0:
            continue
        prop_jacc = len(ctoks1 & ctoks2) / float(union_len)
        if prop_jacc < 0.72:
            continue

        # Reject opposite-direction comparators (`above $100k` vs `below $100k`)
        up_g, dn_g = _DIRECTION_OPPOSITE_GROUPS[0], _DIRECTION_OPPOSITE_GROUPS[1]
        if (bool(ctoks1 & up_g) and bool(ctoks2 & dn_g)) or (bool(ctoks1 & dn_g) and bool(ctoks2 & up_g)):
            continue
        # Reject intra-event NegRisk mutually exclusive siblings that happen to share rare words
        if m1.event_id == m2.event_id and m1.neg_risk and m2.neg_risk and m1.group_item_title != m2.group_item_title:
            continue

        # Audit all 6 formal rule-equivalence axes
        divergence_notes: List[str] = []
        severe_structural_break = False

        # Axis 1: Proposition parity (including strict vs inclusive & `before` vs `by` boundary parity)
        q1_l, q2_l = m1.question.lower(), m2.question.lower()
        has_before_1 = bool(re.search(r"\b(?:before|prior\s+to)\b", q1_l)) and not bool(re.search(r"\bon\s+or\s+before\b", q1_l))
        has_before_2 = bool(re.search(r"\b(?:before|prior\s+to)\b", q2_l)) and not bool(re.search(r"\bon\s+or\s+before\b", q2_l))
        incl_1 = bool(re.search(r"\b(?:at\s+least|at\s+most|or\s+higher|or\s+above|or\s+more|or\s+lower|or\s+below|or\s+less)\b|>=|<=", q1_l))
        incl_2 = bool(re.search(r"\b(?:at\s+least|at\s+most|or\s+higher|or\s+above|or\s+more|or\s+lower|or\s+below|or\s+less)\b|>=|<=", q2_l))
        if pol1 != pol2:
            divergence_notes.append(f"POLARITY_NEGATION_DIVERGENCE:{sorted(pol1)}_vs_{sorted(pol2)}")
            severe_structural_break = True
        elif has_before_1 != has_before_2:
            divergence_notes.append("DEADLINE_STRICT_BEFORE_VS_INCLUSIVE_BY_DIVERGENCE")
            severe_structural_break = True
        elif nums1 and incl_1 != incl_2 and stem1 != stem2:
            divergence_notes.append("THRESHOLD_STRICT_VS_INCLUSIVE_DIVERGENCE")
            severe_structural_break = True
        elif ctoks1 != ctoks2:
            # Any asymmetric content token (`most` vs `second-most`, `Actress` vs `Supporting Actress`) is a different proposition!
            sym_diff = sorted(ctoks1 ^ ctoks2)
            divergence_notes.append(f"ASYMMETRIC_PROPOSITION_TOKENS:{sym_diff}")
            severe_structural_break = True
        elif stem1 != stem2:
            # `BUG-LS-3`: Subject-object reversal (`"OpenAI acquire Anthropic"` vs `"Anthropic acquire OpenAI"`,
            # `"Celtics beat Lakers"` vs `"Lakers beat Celtics"`) shares identical unordered `ctoks` but opposite meaning!
            divergence_notes.append("WORD_ORDER_SUBJECT_OBJECT_INVERSION")
            severe_structural_break = True

        # Axis 2: Resolution authority
        auth1 = extract_resolution_authority_signature(m1)
        auth2 = extract_resolution_authority_signature(m2)
        if auth1 == "UNSPECIFIED_AUTHORITY" or auth2 == "UNSPECIFIED_AUTHORITY":
            divergence_notes.append(f"AUTHORITY_UNSPECIFIED:{auth1}_vs_{auth2}")
            severe_structural_break = True
        elif auth1 != auth2:
            divergence_notes.append(f"AUTHORITY_DIVERGENCE:{auth1}_vs_{auth2}")

        # Axis 3: Cutoff timestamp
        if m1.end_ts is None or m2.end_ts is None:
            divergence_notes.append("CUTOFF_TIMESTAMP_MISSING")
            severe_structural_break = True
        else:
            dt_diff = abs(m1.end_ts - m2.end_ts)
            if dt_diff > 60.0:
                divergence_notes.append(f"CUTOFF_TIMESTAMP_DIVERGENCE:{dt_diff:.0f}s")
                if dt_diff > 3600.0:
                    severe_structural_break = True

        # Axis 4: Timezone
        tz1, _ = extract_timezone_signature(m1)
        tz2, _ = extract_timezone_signature(m2)
        if tz1 == "UNSPECIFIED" or tz2 == "UNSPECIFIED" or tz1.startswith("CONFLICTING_TZ_") or tz2.startswith("CONFLICTING_TZ_"):
            divergence_notes.append(f"TIMEZONE_UNSPECIFIED_OR_CONFLICT:{tz1}_vs_{tz2}")
            severe_structural_break = True
        elif tz1 != tz2:
            divergence_notes.append(f"TIMEZONE_DIVERGENCE:{tz1}_vs_{tz2}")
            severe_structural_break = True

        # Axis 5: Void / cancellation & UMA adapter
        if m1.cancel_rule_tag != m2.cancel_rule_tag:
            divergence_notes.append(f"VOID_RULE_DIVERGENCE:{m1.cancel_rule_tag}_vs_{m2.cancel_rule_tag}")
            severe_structural_break = True
        fb_i = _fallback_resolution_mismatch_reason([m1, m2])
        if fb_i:
            divergence_notes.append(fb_i)
            severe_structural_break = True
        if m1.resolved_by and m2.resolved_by and m1.resolved_by != m2.resolved_by:
            divergence_notes.append(f"UMA_ADAPTER_DIVERGENCE:{m1.resolved_by}_vs_{m2.resolved_by}")

        # Axis 6: Exception clauses & description rule-text overlap
        exc1 = extract_exception_clause_signature(m1)
        exc2 = extract_exception_clause_signature(m2)
        if exc1 != exc2:
            divergence_notes.append(f"EXCEPTION_CLAUSE_DIVERGENCE:{exc1}_vs_{exc2}")
            severe_structural_break = True
        desc_jacc = _description_clause_jaccard(m1.description, m2.description)
        if desc_jacc < 0.85:
            divergence_notes.append(f"DESCRIPTION_CLAUSE_DIVERGENCE:jaccard={desc_jacc:.2f}")
            if desc_jacc < 0.45:
                severe_structural_break = True

        for dn in divergence_notes:
            _bump(dn.split(":")[0])

        # Choose cheaper hedge direction between `(YES_1 + NO_2)` and `(NO_1 + YES_2)`
        c_dir1 = _quick_l1_buy_cost_sum([(m1.yes_token_id, m1), (m2.no_token_id, m2)], books)
        c_dir2 = _quick_l1_buy_cost_sum([(m1.no_token_id, m1), (m2.yes_token_id, m2)], books)
        use_dir2 = (c_dir2 is not None) and (c_dir1 is None or c_dir2 < c_dir1)

        if not use_dir2:
            legs_dup = [
                _build_leg_with_optional_inventory(m1.yes_token_id, m1.market_id, f"YES[{m1.question[:30]}]", holdings),
                _build_leg_with_optional_inventory(m2.no_token_id, m2.market_id, f"NO[{m2.question[:30]}]", holdings),
            ]
            dir_tag = "YES1_NO2"
        else:
            legs_dup = [
                _build_leg_with_optional_inventory(m1.no_token_id, m1.market_id, f"NO[{m1.question[:30]}]", holdings),
                _build_leg_with_optional_inventory(m2.yes_token_id, m2.market_id, f"YES[{m2.question[:30]}]", holdings),
            ]
            dir_tag = "NO1_YES2"

        best_l1 = c_dir2 if use_dir2 else c_dir1

        if len(divergence_notes) == 0:
            # Provably state-identical rules -> `EQUIVALENT` (`CLASS_B` if L2 net arb > 0, `CLASS_A` if 1 leg held!)
            states_dup = StateSpaceBuilder.two_market_logical_states(
                m1.yes_token_id, m1.no_token_id,
                m2.yes_token_id, m2.no_token_id,
                relation="EQUIVALENT",
                cancel_rule_a=m1.cancel_rule_tag,
                cancel_rule_b=m2.cancel_rule_tag,
            )
            results.append(
                _finalize_detected_opportunity(
                    ver, books, holdings,
                    candidate_id=_make_candidate_id("I", f"DUP_EXACT_{dir_tag}", [m1.market_id, m2.market_id]),
                    family="FAMILY_I_DUPLICATE_MARKETS",
                    sub_type="PROVEN_STATE_IDENTICAL_DUPLICATE",
                    relationship_type="EQUIVALENT",
                    edge_proof_status="VERIFIED_MATHEMATICAL",
                    markets=[m1, m2],
                    legs=legs_dup,
                    states=states_dup,
                    title_summary=f"[EXACT_DUP] ({m1.question[:44]}) == ({m2.question[:44]})",
                    rule_verified=True,
                    rule_compatibility_notes=[
                        f"prop_jaccard={prop_jacc:.2f}",
                        f"desc_jaccard={desc_jacc:.2f}",
                        f"authority={auth1}",
                        f"tz={tz1}",
                    ],
                    divergence_or_rejection_reasons=[],
                    metadata={"proposition_jaccard": round(prop_jacc, 4), "description_jaccard": round(desc_jacc, 4)},
                )
            )
        else:
            # Rule-divergent near-duplicate:
            #   - If NOT `severe_structural_break` AND apparent L1 cost `< $1.00` -> model `96%` correlated main states
            #     + `4%` `(1,0)/(0,1)` basis-divergence states with `is_statistical_or_cross_oracle_only=True` -> `CLASS_C`!
            #   - Otherwise -> `rule_verified=False` -> `CLASS_D`!
            is_soft_near_dup_with_ev = (not severe_structural_break) and (best_l1 is not None and best_l1 < 0.995)
            states_div = [
                _mk_state("BOTH_YES_MAIN", "Correlated YES resolution", {
                    m1.yes_token_id: 1.0, m1.no_token_id: 0.0, m2.yes_token_id: 1.0, m2.no_token_id: 0.0
                }, 0.48),
                _mk_state("BOTH_NO_MAIN", "Correlated NO resolution", {
                    m1.yes_token_id: 0.0, m1.no_token_id: 1.0, m2.yes_token_id: 0.0, m2.no_token_id: 1.0
                }, 0.48),
                _mk_state("RULE_DIVERGENCE_YES1_NO2", "Divergent rules resolve M1=YES, M2=NO", {
                    m1.yes_token_id: 1.0, m1.no_token_id: 0.0, m2.yes_token_id: 0.0, m2.no_token_id: 1.0
                }, 0.02, is_edge_or_void_state=True),
                _mk_state("RULE_DIVERGENCE_NO1_YES2", "Divergent rules resolve M1=NO, M2=YES", {
                    m1.yes_token_id: 0.0, m1.no_token_id: 1.0, m2.yes_token_id: 1.0, m2.no_token_id: 0.0
                }, 0.02, is_edge_or_void_state=True),
            ]
            results.append(
                _finalize_detected_opportunity(
                    ver, books, holdings,
                    candidate_id=_make_candidate_id("I", f"NEAR_DUP_{dir_tag}", [m1.market_id, m2.market_id]),
                    family="FAMILY_I_DUPLICATE_MARKETS",
                    sub_type="NEAR_DUPLICATE_CROSS_ORACLE_BASIS" if is_soft_near_dup_with_ev else "NEAR_DUPLICATE_RULE_MISMATCH",
                    relationship_type="NEAR_EQUIVALENT_DIVERGENT_RULES",
                    edge_proof_status="NEAR_DUPLICATE_CLASS_C" if is_soft_near_dup_with_ev else "RULE_MISMATCH_REJECTED",
                    markets=[m1, m2],
                    legs=legs_dup,
                    states=states_div,
                    title_summary=f"[NEAR_DUP] ({m1.question[:42]}) ~ ({m2.question[:42]})",
                    rule_verified=bool(is_soft_near_dup_with_ev),
                    rule_compatibility_notes=[f"prop_jaccard={prop_jacc:.2f}", f"desc_jaccard={desc_jacc:.2f}"],
                    divergence_or_rejection_reasons=divergence_notes,
                    is_statistical_or_cross_oracle_only=bool(is_soft_near_dup_with_ev),
                    metadata={
                        "proposition_jaccard": round(prop_jacc, 4),
                        "description_jaccard": round(desc_jacc, 4),
                        "divergence_notes": list(divergence_notes),
                    },
                )
            )

    return _rank_and_cap_opportunities(results, max_candidates), rejection_counts



# ---------------------------------------------------------------------------
# 10. Unified Orchestrator, Candidate Token Pre-Selector & Full-Universe Live Scan
# ---------------------------------------------------------------------------

def collect_candidate_token_ids_d_to_i(
    markets: Sequence[CanonicalBinaryMarket],
    *,
    now_ts: Optional[float] = None,
    max_tokens_per_family: int = 8_000,
) -> Dict[str, List[str]]:
    """
    Fast `O(N)` structural pre-pass across all `199k+` active markets identifying every tradable
    `yes_token_id` and `no_token_id` participating in a `>=2`-market Family D..I group so live
    CLOB `/books` batching fetches exact L2 depth for 100% of structurally linked pairs!
    """
    now_f = float(time.time() if now_ts is None else now_ts)
    tradable = [
        m for m in markets
        if not m.closed_or_archived and m.enable_order_book and m.accepting_orders
        and m.yes_token_id and m.no_token_id and not m.is_d001_disputed_quarantined()
    ]

    fam_tokens: Dict[str, Set[str]] = {k: set() for k in ("D", "E", "F", "G", "H", "I")}

    def _add_mkt(fam: str, m: CanonicalBinaryMarket) -> None:
        if len(fam_tokens[fam]) < max_tokens_per_family:
            fam_tokens[fam].add(m.yes_token_id)
            fam_tokens[fam].add(m.no_token_id)

    # Family D structural participants
    by_prize: Dict[str, List[CanonicalBinaryMarket]] = {}
    for m in tradable:
        if not m.is_standard_yes_no:
            continue
        blob_l = f"{m.event_slug} {m.event_title} {m.question}".lower()
        if any(
            kw in blob_l
            for kw in (
                "trifecta",
                "sweep",
                "win the senate",
                "win the house",
                "presidential election",
                "popular vote",
                "nomination",
                "nominee",
                "win both",
                "without losing",
                "by at least",
                "by more than",
            )
        ):
            _add_mkt("D", m)
        mw = _SINGLE_WINNER_QUESTION_RE.match(m.question.strip()) if (
            m.question[:5].lower() == "will " and (" win " in m.question.lower() or " be " in m.question.lower())
        ) else None
        if mw and not m.is_placeholder_outcome and not m.is_other_outcome:
            prize = _norm_entity_text(mw.group(2))
            if len(prize) >= 8 and not re.search(r"\b(?:top\s+\d+|playoffs?|a\s+medal|nominat|a\s+seat|at\s+least)\b", prize):
                by_prize.setdefault(f"{prize}::{extract_resolution_authority_signature(m)}", []).append(m)
    for plist in by_prize.values():
        if len(plist) >= 2:
            ev_ids = {x.event_id for x in plist}
            if len(ev_ids) > 1 or any(not x.neg_risk for x in plist):
                for x in plist[:12]:
                    _add_mkt("D", x)

    # Family E temporal groups (`>= 2` cutoffs on same stem)
    by_t_stem: Dict[str, List[CanonicalBinaryMarket]] = {}
    for m in tradable:
        pt = parse_temporal_contract(m)
        if pt is not None and pt.cutoff_ts_utc > now_f - 3600.0:
            by_t_stem.setdefault(pt.proposition_stem, []).append(m)
    for grp in by_t_stem.values():
        if len(grp) >= 2:
            for x in grp:
                _add_mkt("E", x)

    # Family F strike groups (`>= 2` strikes on same asset+day) plus gas/diesel/NG cross-horizon groups
    by_s_key: Dict[Tuple[str, int], List[CanonicalBinaryMarket]] = {}
    by_gas_fam: Dict[str, List[CanonicalBinaryMarket]] = {}
    for m in tradable:
        ps = parse_strike_contract(m)
        if ps is not None and ps.cutoff_ts_utc > now_f - 3600.0:
            by_s_key.setdefault((ps.asset_key, int(ps.cutoff_ts_utc // 86400.0)), []).append(m)
        ql_g = f"{m.event_title} {m.question}".lower()
        if "diesel" in ql_g:
            by_gas_fam.setdefault("GAS_DIESEL", []).append(m)
        elif "natural gas" in ql_g or "henry hub" in ql_g:
            by_gas_fam.setdefault("GAS_NG", []).append(m)
        elif ("gas" in ql_g or "gasoline" in ql_g) and ("aaa" in ql_g or "regular" in ql_g or "gasprices.aaa.com" in m.resolution_source.lower()):
            by_gas_fam.setdefault("GAS_AAA", []).append(m)
    for grp in by_s_key.values():
        if len(grp) >= 2:
            for x in grp:
                _add_mkt("F", x)
    for grp in by_gas_fam.values():
        if len(grp) >= 2:
            for x in grp:
                _add_mkt("F", x)

    # Family G sports fixture & tournament groups (`>= 2` markets on same fixture or team tournament, sorted by liquidity!)
    by_sp_fix: Dict[str, List[CanonicalBinaryMarket]] = {}
    for m in tradable:
        pg = parse_sports_contract(m)
        if pg is not None:
            gk = f"T::{pg.tournament_key}::{pg.primary_team}" if pg.market_kind == "TOURNAMENT_ADVANCEMENT" else pg.fixture_key
            by_sp_fix.setdefault(gk, []).append(m)
    scored_sp_groups: List[Tuple[float, List[CanonicalBinaryMarket]]] = []
    for grp in by_sp_fix.values():
        if len(grp) >= 2:
            # Skip pure intra-event NegRisk 3-way with no auxiliary markets unless standalone/mixed
            if len(grp) == 3 and len({x.event_id for x in grp}) == 1 and all(x.neg_risk and x.is_standard_yes_no for x in grp):
                continue
            liq_sum = sum(x.liquidity_usd + x.volume_24h_usd for x in grp)
            scored_sp_groups.append((liq_sum, grp))
    scored_sp_groups.sort(key=lambda item: -item[0])
    for _liq, grp in scored_sp_groups:
        for x in grp:
            _add_mkt("G", x)

    # Family H weather & measurable groups
    by_wx_city: Dict[str, List[CanonicalBinaryMarket]] = {}
    for m in tradable:
        pw = parse_weather_measurable_contract(m)
        if pw is not None:
            cfam = "NYC" if pw.station_or_agency in {"KLGA", "KJFK", "KNYC", "NYC_UNSPECIFIED_STATION"} else (
                "LONDON" if pw.station_or_agency in {"EGLC", "EGLL", "LONDON_UNSPECIFIED_STATION"} else pw.station_or_agency
            )
            by_wx_city.setdefault(f"{cfam}::{pw.local_date_iso}", []).append(m)
    for grp in by_wx_city.values():
        if len(grp) >= 2:
            for x in grp:
                _add_mkt("H", x)

    # Family I duplicate / near-duplicate buckets
    std_tradable = [m for m in tradable if m.is_standard_yes_no and not m.is_placeholder_outcome and not m.is_other_outcome]
    df: Dict[str, int] = {}
    tmp_sigs: List[Tuple[CanonicalBinaryMarket, str, FrozenSet[str], Tuple[str, ...]]] = []
    stem_bkt: Dict[str, List[CanonicalBinaryMarket]] = {}
    for m in std_tradable:
        st, ct, nm, _ = _proposition_signature_for_dup(m)
        if len(ct) < 3:
            continue
        tmp_sigs.append((m, st, ct, nm))
        stem_bkt.setdefault(st, []).append(m)
        for w in ct:
            df[w] = df.get(w, 0) + 1
    anch_bkt: Dict[Tuple[Tuple[str, ...], Tuple[str, ...]], List[CanonicalBinaryMarket]] = {}
    for m, _st, ct, nm in tmp_sigs:
        nn = sorted([w for w in ct if not any(c.isdigit() for c in w)], key=lambda w: (df.get(w, 0), w))
        if len(nn) >= 3:
            anch_bkt.setdefault((tuple(nn[:3]), nm), []).append(m)
    for bkt in list(stem_bkt.values()) + list(anch_bkt.values()):
        if 2 <= len(bkt) <= 20:
            for x in bkt:
                _add_mkt("I", x)

    return {fam: sorted(toks) for fam, toks in fam_tokens.items()}


@dataclass
class LogicalSpecializedScanReport:
    generated_at_utc: str
    scan_elapsed_sec: float
    total_events_ingested: int
    total_canonical_markets: int
    total_books_loaded: int
    d001_disputed_quarantined_count: int
    per_family_counts: Dict[str, Dict[str, int]]
    class_distribution: Dict[str, int]
    rule_mismatch_rejections_by_reason: Dict[str, int]
    total_rule_mismatch_rejections_prevented: int
    executable_class_a_b_opportunities: List[Dict[str, Any]]
    class_c_conditional_opportunities: List[Dict[str, Any]]
    dormant_near_miss_pairs: List[Dict[str, Any]]
    sample_rule_mismatch_catches: List[Dict[str, Any]]
    existing_scanner_audit: Dict[str, Any]
    all_opportunities: List[DetectedOpportunity] = field(default_factory=list, repr=False)

    def to_summary_dict(self) -> Dict[str, Any]:
        return {
            "generated_at_utc": self.generated_at_utc,
            "scan_elapsed_sec": round(self.scan_elapsed_sec, 3),
            "universe_metrics": {
                "total_events_ingested": self.total_events_ingested,
                "total_canonical_markets": self.total_canonical_markets,
                "total_books_loaded": self.total_books_loaded,
                "d001_disputed_quarantined_count": self.d001_disputed_quarantined_count,
            },
            "per_family_counts": self.per_family_counts,
            "class_distribution": self.class_distribution,
            "total_rule_mismatch_rejections_prevented": self.total_rule_mismatch_rejections_prevented,
            "rule_mismatch_rejections_by_reason": self.rule_mismatch_rejections_by_reason,
            "executable_class_a_b_count": len(self.executable_class_a_b_opportunities),
            "executable_class_a_b_opportunities": self.executable_class_a_b_opportunities,
            "class_c_conditional_count": len(self.class_c_conditional_opportunities),
            "class_c_conditional_opportunities": self.class_c_conditional_opportunities[:25],
            "dormant_near_miss_count": len(self.dormant_near_miss_pairs),
            "dormant_near_miss_pairs": self.dormant_near_miss_pairs[:40],
            "sample_rule_mismatch_catches": self.sample_rule_mismatch_catches[:40],
            "existing_scanner_audit": self.existing_scanner_audit,
        }


class LogicalSpecializedScanner:
    """
    Unified orchestrator for Opportunity Families D, E, F, G, H & I (`detectors_logical_and_specialized.py`).
    Accepts either raw Gamma `events` dicts, `@discovery` normalized events/markets, or `CanonicalBinaryMarket`s,
    plus either `Mapping[str, InstrumentOrderBook]` or raw CLOB `/books` `Mapping[str, dict]`.
    """

    def __init__(
        self,
        *,
        verifier: Optional[UniversalArbVerifier] = None,
        reconciled_nav_usd: float = DEFAULT_LIVE_RECONCILED_NAV_USD,
        max_budget_usd: Optional[float] = None,
        now_ts: Optional[float] = None,
    ) -> None:
        if verifier is not None:
            self.verifier = verifier
        else:
            cfg = VerificationConfig(
                reconciled_nav_usd=reconciled_nav_usd,
                max_budget_usd=100.0 if max_budget_usd is None else float(max_budget_usd),
                now_ts=now_ts,
            )
            self.verifier = UniversalArbVerifier(config=cfg)

    def scan_all_families(
        self,
        events_or_markets: Sequence[Any],
        raw_or_typed_books: Optional[Mapping[str, Any]] = None,
        *,
        holdings: Optional[Mapping[str, InventoryHolding]] = None,
        weather_observations: Optional[Sequence[MetarObservationSnapshot]] = None,
        default_book_fetch_ts: Optional[float] = None,
        max_candidates_per_family: int = 400,
        total_events_hint: Optional[int] = None,
    ) -> LogicalSpecializedScanReport:
        t0 = time.perf_counter()
        if events_or_markets and isinstance(events_or_markets[0], CanonicalBinaryMarket):
            canon_mkts = list(events_or_markets)
        else:
            canon_mkts = normalize_universe_to_canonical_markets(events_or_markets)

        books = build_instrument_order_books(
            canon_mkts,
            raw_or_typed_books,
            default_fetch_ts=default_book_fetch_ts,
        )
        now_eval = self.verifier.config.now_ts

        opps_d, rej_d = detect_family_d_logical_arbitrage(
            canon_mkts, books, verifier=self.verifier, holdings=holdings, max_candidates=max_candidates_per_family
        )
        opps_e, rej_e = detect_family_e_temporal_deadline_arbitrage(
            canon_mkts, books, verifier=self.verifier, holdings=holdings, now_ts=now_eval, max_candidates=max_candidates_per_family
        )
        opps_f, rej_f = detect_family_f_price_strike_ladders(
            canon_mkts, books, verifier=self.verifier, holdings=holdings, now_ts=now_eval, max_candidates=max_candidates_per_family
        )
        opps_g, rej_g = detect_family_g_sports_structures(
            canon_mkts, books, verifier=self.verifier, holdings=holdings, max_candidates=max_candidates_per_family
        )
        opps_h, rej_h = detect_family_h_weather_measurable(
            canon_mkts, books, verifier=self.verifier, holdings=holdings, observations=weather_observations, max_candidates=max_candidates_per_family
        )
        opps_i, rej_i = detect_family_i_duplicate_markets(
            canon_mkts, books, verifier=self.verifier, holdings=holdings, max_candidates=max_candidates_per_family
        )

        fam_map = {
            "FAMILY_D_CROSS_MARKET_LOGICAL": (opps_d, rej_d),
            "FAMILY_E_TEMPORAL_DEADLINE": (opps_e, rej_e),
            "FAMILY_F_PRICE_STRIKE_LADDER": (opps_f, rej_f),
            "FAMILY_G_SPORTS_STRUCTURE": (opps_g, rej_g),
            "FAMILY_H_WEATHER_MEASURABLE": (opps_h, rej_h),
            "FAMILY_I_DUPLICATE_MARKETS": (opps_i, rej_i),
        }

        per_family_counts: Dict[str, Dict[str, int]] = {}
        merged_rej: Dict[str, int] = {}
        all_opps: List[DetectedOpportunity] = []

        for fam_name, (op_list, r_dict) in fam_map.items():
            all_opps.extend(op_list)
            for rk, rv in r_dict.items():
                merged_rej[rk] = merged_rej.get(rk, 0) + int(rv)
            per_family_counts[fam_name] = {
                "candidates_evaluated": len(op_list),
                "CLASS_A": sum(1 for x in op_list if x.proof.opportunity_class == OpportunityClass.CLASS_A.value),
                "CLASS_B": sum(1 for x in op_list if x.proof.opportunity_class == OpportunityClass.CLASS_B.value),
                "CLASS_C": sum(1 for x in op_list if x.proof.opportunity_class == OpportunityClass.CLASS_C.value),
                "CLASS_D_rejected": sum(1 for x in op_list if x.proof.opportunity_class == OpportunityClass.CLASS_D.value),
                "CLASS_E_no_arb": sum(1 for x in op_list if x.proof.opportunity_class == OpportunityClass.CLASS_E.value),
                "dormant_near_misses": sum(1 for x in op_list if x.is_dormant_near_miss),
                "rule_mismatch_flags": sum(int(v) for v in r_dict.values()),
            }

        class_dist: Dict[str, int] = {c.value: 0 for c in OpportunityClass}
        for op in all_opps:
            class_dist[op.proof.opportunity_class] = class_dist.get(op.proof.opportunity_class, 0) + 1

        exec_ab = [
            op.to_dict()
            for op in sorted(
                [x for x in all_opps if x.proof.opportunity_class in {OpportunityClass.CLASS_A.value, OpportunityClass.CLASS_B.value}],
                key=lambda x: -float(x.proof.min_state_net_payoff_usd),
            )
        ]
        cond_c = [
            op.to_dict()
            for op in sorted(
                [x for x in all_opps if x.proof.opportunity_class == OpportunityClass.CLASS_C.value],
                key=lambda x: -float(x.proof.expected_net_payoff_usd),
            )
        ]
        dormant = [
            op.to_dict()
            for op in sorted(
                [x for x in all_opps if x.is_dormant_near_miss],
                key=lambda x: float(x.gap_to_breakeven_bps),
            )
        ]
        mismatch_samples = [
            op.to_dict()
            for op in all_opps
            if op.proof.opportunity_class == OpportunityClass.CLASS_D.value and op.divergence_or_rejection_reasons
        ]

        d001_cnt = sum(1 for m in canon_mkts if m.is_d001_disputed_quarantined())
        ev_cnt = total_events_hint if total_events_hint is not None else len({m.event_id for m in canon_mkts})

        return LogicalSpecializedScanReport(
            generated_at_utc=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            scan_elapsed_sec=time.perf_counter() - t0,
            total_events_ingested=ev_cnt,
            total_canonical_markets=len(canon_mkts),
            total_books_loaded=len(books),
            d001_disputed_quarantined_count=d001_cnt,
            per_family_counts=per_family_counts,
            class_distribution=class_dist,
            rule_mismatch_rejections_by_reason=dict(sorted(merged_rej.items(), key=lambda kv: (-kv[1], kv[0]))),
            total_rule_mismatch_rejections_prevented=sum(merged_rej.values()),
            executable_class_a_b_opportunities=exec_ab,
            class_c_conditional_opportunities=cond_c,
            dormant_near_miss_pairs=dormant,
            sample_rule_mismatch_catches=mismatch_samples,
            existing_scanner_audit=audit_existing_logical_specialized_scanners(),
            all_opportunities=all_opps,
        )


# ---------------------------------------------------------------------------
# 11. Pure-Stdlib Public Gamma `/events/keyset` + CLOB `/books` Sweep Runner
# ---------------------------------------------------------------------------

def _read_http_json_response(resp: http.client.HTTPResponse) -> Any:
    import gzip

    raw = resp.read()
    enc = (resp.getheader("Content-Encoding") or "").lower()
    if "gzip" in enc and raw:
        raw = gzip.decompress(raw)
    if not raw:
        return None
    return json.loads(raw.decode("utf-8", errors="replace"))


def fetch_all_active_gamma_events_keyset(
    *,
    limit: int = 200,
    max_pages: int = 250,
    timeout_sec: float = 25.0,
    progress_callback: Optional[Callable[[int, int], None]] = None,
) -> List[Dict[str, Any]]:
    """
    Paginates 100% of active unclosed events from public Gamma `/events/keyset?active=true&closed=false`
    using `after_cursor=<next_cursor>` over a persistent TLS keep-alive socket with `gzip` compression.
    Never uses `/events?offset=...` (which truncates at HTTP 422 around `offset=2100`).
    """
    ctx = ssl.create_default_context()
    conn = http.client.HTTPSConnection("gamma-api.polymarket.com", timeout=timeout_sec, context=ctx)
    headers = {
        "Accept": "application/json",
        "Accept-Encoding": "gzip",
        "Connection": "keep-alive",
        "User-Agent": "DominusRisklessScanner/5.1 (MODE1-PublicReadOnly)",
    }

    events_out: List[Dict[str, Any]] = []
    seen_event_ids: Set[str] = set()
    cursor: Optional[str] = None

    try:
        for page_idx in range(max_pages):
            qs: Dict[str, Any] = {"active": "true", "closed": "false", "limit": str(int(limit))}
            if cursor:
                qs["after_cursor"] = cursor
            path = f"/events/keyset?{urllib.parse.urlencode(qs)}"

            payload = None
            for attempt in range(3):
                try:
                    conn.request("GET", path, headers=headers)
                    resp = conn.getresponse()
                    status = resp.status
                    if status == 200:
                        payload = _read_http_json_response(resp)
                        break
                    _ = resp.read()
                    if status in {429, 500, 502, 503, 504}:
                        time.sleep(0.4 * (attempt + 1))
                        conn.close()
                        conn = http.client.HTTPSConnection("gamma-api.polymarket.com", timeout=timeout_sec, context=ctx)
                        continue
                    break
                except Exception:
                    time.sleep(0.35 * (attempt + 1))
                    conn.close()
                    conn = http.client.HTTPSConnection("gamma-api.polymarket.com", timeout=timeout_sec, context=ctx)

            if not isinstance(payload, Mapping):
                break
            batch = payload.get("events")
            if not isinstance(batch, list) or not batch:
                break
            for ev in batch:
                if isinstance(ev, dict):
                    eid = str(ev.get("id") or "").strip()
                    if eid and eid not in seen_event_ids:
                        seen_event_ids.add(eid)
                        events_out.append(ev)
            if progress_callback is not None:
                progress_callback(page_idx + 1, len(events_out))
            nxt = payload.get("next_cursor")
            if not nxt or str(nxt) == str(cursor):
                break
            cursor = str(nxt)
    finally:
        try:
            conn.close()
        except Exception:
            pass

    return events_out


def fetch_clob_books_batch_stdlib(
    token_ids: Sequence[str],
    *,
    chunk_size: int = 150,
    max_workers: int = 8,
    timeout_sec: float = 18.0,
) -> Tuple[Dict[str, Dict[str, Any]], float]:
    """
    Fetches live L2 order books via `POST https://clob.polymarket.com/books` using thread-local
    persistent TLS connections (`stdlib` only; zero private credentials).
    Returns `(books_by_asset_id, fetch_timestamp_sec)`.
    """
    unique_toks = [t for t in dict.fromkeys(str(x).strip() for x in token_ids) if t]
    if not unique_toks:
        return {}, time.time()

    chunks = [unique_toks[i : i + chunk_size] for i in range(0, len(unique_toks), chunk_size)]
    tls_local = threading.local()
    ctx = ssl.create_default_context()
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "Accept-Encoding": "gzip",
        "Connection": "keep-alive",
        "User-Agent": "DominusRisklessScanner/5.1 (MODE1-PublicReadOnly)",
    }

    def _get_conn() -> http.client.HTTPSConnection:
        c = getattr(tls_local, "conn", None)
        if c is None:
            c = http.client.HTTPSConnection("clob.polymarket.com", timeout=timeout_sec, context=ctx)
            tls_local.conn = c
        return c

    def _fetch_chunk(tok_chunk: List[str]) -> Dict[str, Dict[str, Any]]:
        body_bytes = json.dumps([{"token_id": t} for t in tok_chunk]).encode("utf-8")
        out_c: Dict[str, Dict[str, Any]] = {}
        for attempt in range(3):
            conn = _get_conn()
            try:
                conn.request("POST", "/books", body=body_bytes, headers=headers)
                resp = conn.getresponse()
                if resp.status == 200:
                    arr = _read_http_json_response(resp)
                    if isinstance(arr, list):
                        for row in arr:
                            if isinstance(row, dict):
                                aid = str(row.get("asset_id") or row.get("token_id") or "").strip()
                                if aid:
                                    out_c[aid] = row
                    return out_c
                _ = resp.read()
                if resp.status in {429, 500, 502, 503, 504}:
                    time.sleep(0.35 * (attempt + 1))
                conn.close()
                tls_local.conn = None
            except Exception:
                try:
                    conn.close()
                except Exception:
                    pass
                tls_local.conn = None
                time.sleep(0.25 * (attempt + 1))
        return out_c

    merged_books: Dict[str, Dict[str, Any]] = {}
    with ThreadPoolExecutor(max_workers=max(1, min(max_workers, len(chunks)))) as pool:
        futs = [pool.submit(_fetch_chunk, ch) for ch in chunks]
        for fut in as_completed(futs):
            merged_books.update(fut.result())

    fetch_ts = time.time()
    return merged_books, fetch_ts


def run_live_d_to_i_empirical_scan(
    *,
    output_path: Optional[str | Path] = "data/full_throttle/scans_d_to_i/scan_summary.json",
    max_gamma_pages: int = 260,
    max_tokens_per_family: int = 3_000,
    max_candidates_per_family: int = 500,
    reconciled_nav_usd: float = DEFAULT_LIVE_RECONCILED_NAV_USD,
) -> Dict[str, Any]:
    """
    Executes the full-universe empirical scan across Families D, E, F, G, H & I against live
    public Gamma `/events/keyset` + batched CLOB `/books`, saving `scan_summary.json`.
    """
    import sys

    t_start = time.perf_counter()
    events = fetch_all_active_gamma_events_keyset(
        limit=200,
        max_pages=max_gamma_pages,
        progress_callback=lambda p, n: sys.stderr.write(f"[Gamma] page={p} events={n}\n") if p % 40 == 0 else None,
    )
    sys.stderr.write(f"[Gamma] fetched {len(events)} active events in {time.perf_counter() - t_start:.1f}s\n")
    t1 = time.perf_counter()
    canon_mkts = normalize_universe_to_canonical_markets(events, skip_closed_non_disputed=True)
    sys.stderr.write(f"[Normalize] {len(canon_mkts)} active canonical markets in {time.perf_counter() - t1:.1f}s\n")
    t2 = time.perf_counter()
    fam_tok_map = collect_candidate_token_ids_d_to_i(
        canon_mkts, max_tokens_per_family=max_tokens_per_family
    )
    union_tokens: List[str] = sorted({tok for tlist in fam_tok_map.values() for tok in tlist})
    sys.stderr.write(f"[Preselect] {len(union_tokens)} unique tokens in {time.perf_counter() - t2:.1f}s ({ {k: len(v) for k, v in fam_tok_map.items()} })\n")
    t3 = time.perf_counter()
    raw_books, fetch_ts = fetch_clob_books_batch_stdlib(union_tokens, chunk_size=200, max_workers=8)
    sys.stderr.write(f"[CLOB /books] fetched {len(raw_books)}/{len(union_tokens)} books in {time.perf_counter() - t3:.1f}s\n")

    t4 = time.perf_counter()
    scanner = LogicalSpecializedScanner(reconciled_nav_usd=reconciled_nav_usd, now_ts=fetch_ts)
    report = scanner.scan_all_families(
        canon_mkts,
        raw_books,
        default_book_fetch_ts=fetch_ts,
        max_candidates_per_family=max_candidates_per_family,
        total_events_hint=len(events),
    )
    sys.stderr.write(f"[Detectors D..I] completed in {time.perf_counter() - t4:.1f}s\n")

    summary = report.to_summary_dict()
    summary["live_fetch_telemetry"] = {
        "total_wall_clock_sec": round(time.perf_counter() - t_start, 3),
        "gamma_events_fetched": len(events),
        "candidate_tokens_by_family": {k: len(v) for k, v in fam_tok_map.items()},
        "unique_candidate_tokens_queried": len(union_tokens),
        "clob_books_returned": len(raw_books),
    }

    if output_path is not None:
        out_p = Path(output_path)
        out_p.parent.mkdir(parents=True, exist_ok=True)
        out_p.write_text(json.dumps(summary, indent=2, sort_keys=False), encoding="utf-8", newline="\n")

    return summary


def detect_v7_m_bucket_interval_partitions(
    markets: Sequence[CanonicalBinaryMarket],
    books: Mapping[str, InstrumentOrderBook],
    *,
    verifier: Optional[UniversalArbVerifier] = None,
    holdings: Optional[Mapping[str, InventoryHolding]] = None,
    is_integer_domain: bool = False,
) -> List[Any]:
    """
    Delegates arbitrary-`M >= 3` contiguous interval-partition & tail-cover cohorts to
    `v7_models_frechet_and_ladders.detect_m_bucket_interval_partition_arbs` with full
    `UniversalArbVerifier` proofing.
    """
    from src.polymarket_research.v7_models_frechet_and_ladders import detect_m_bucket_interval_partition_arbs

    return detect_m_bucket_interval_partition_arbs(
        markets,
        books,
        verifier=verifier,
        holdings=holdings,
        is_integer_domain=is_integer_domain,
    )


__all__ = [
    "D006_UNVERIFIED_SENSOR_CUSHION_C",
    "D006_UNVERIFIED_SENSOR_CUSHION_F",
    "DORMANT_NEAR_MISS_MAX_DEFICIT_PER_UNIT",
    "CanonicalBinaryMarket",
    "DetectedOpportunity",
    "ExistingScannerGapAudit",
    "LogicalSpecializedScanReport",
    "LogicalSpecializedScanner",
    "MetarObservationSnapshot",
    "ParsedSportsContract",
    "ParsedStrikeContract",
    "ParsedTemporalContract",
    "ParsedWeatherContract",
    "audit_existing_logical_specialized_scanners",
    "build_instrument_order_books",
    "collect_candidate_token_ids_d_to_i",
    "detect_all_novel_polymarket_2leg_polytopes",
    "detect_cancel_asym_boxes_for_markets",
    "detect_esports_bo5_polytopes_for_markets",
    "detect_family_d_logical_arbitrage",
    "detect_family_e_temporal_deadline_arbitrage",
    "detect_family_f_price_strike_ladders",
    "detect_family_g_sports_structures",
    "detect_family_h_weather_measurable",
    "detect_family_i_duplicate_markets",
    "detect_soccer_corner_polytopes_for_markets",
    "detect_ufc_polytopes_for_markets",
    "detect_v7_m_bucket_interval_partitions",
    "evaluate_explicit_logical_pair",
    "extract_exception_clause_signature",
    "extract_fee_bps_and_exponent",
    "extract_price_oracle_feed",
    "extract_resolution_authority_signature",
    "extract_timezone_signature",
    "fetch_all_active_gamma_events_keyset",
    "fetch_clob_books_batch_stdlib",
    "normalize_universe_to_canonical_markets",
    "parse_sports_contract",
    "parse_strike_contract",
    "parse_temporal_contract",
    "parse_weather_measurable_contract",
    "resolve_tz",
    "run_live_d_to_i_empirical_scan",
]


if __name__ == "__main__":
    res = run_live_d_to_i_empirical_scan()
    print(
        json.dumps(
            {
                "universe_metrics": res["universe_metrics"],
                "live_fetch_telemetry": res["live_fetch_telemetry"],
                "class_distribution": res["class_distribution"],
                "executable_class_a_b_count": res["executable_class_a_b_count"],
                "dormant_near_miss_count": res["dormant_near_miss_count"],
                "total_rule_mismatch_rejections_prevented": res["total_rule_mismatch_rejections_prevented"],
            },
            indent=2,
        )
    )
