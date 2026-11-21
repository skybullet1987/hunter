"""
DOMINUS v7.0 — Fréchet-Hoeffding Conditional/Conjunction Polytopes & M-Bucket Interval Partitions
================================================================================================

Replaces static placeholders (e.g. N2's example-only docstring) and extends 3-leg range pairs
with general, verifier-backed strictly zero-loss arbitrage detectors:

  1. Fréchet-Hoeffding Conjunction (`A & B`), Disjunction (`A | B`), and Bayes-Conditional
     (`A`, `B`, `A&B`, `A&!B` — including `0.5` refund-on-!B rules) Polytopes:
     - Enforces oracle/authority/cutoff compatibility and explicitly models both resolved truth
       states and `50-50` void/cancellation edge states so cross-event asymmetric partial-void
       traps are automatically caught and rejected (`CLASS_D`).
     - Extracts BOTH minimal 2-leg live-eligible dominance projections (`D-007` sub-`$500` clean)
       and full multi-leg L2 polytope LP bundles (`D-007` tagged when `>= 3` CLOB legs).

  2. Arbitrary-M Contiguous Interval-Partition & Multi-Bucket Tail Covers:
     - Connects contiguous bounded range markets `[L_1, U_1), ..., [L_M, U_M)` with standalone
       upper tails `(>= L_r or >= U_M)` and/or lower tails `(< U_r or < L_1)` across any depth `M`.
     - Computes exact sample witness points across all boundary points, midpoints, and strict
       excluded endpoints to reject missing `$99k..$100k` continuous gaps or double-covered points.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from src.polymarket_research.detectors_logical_and_specialized import (
    _CLOSE_AT_EXPIRY_RE,
    _TOUCH_DOWN_RE,
    _TOUCH_UP_RE,
    _TWAP_OBS_RE,
    _normalize_desc_for_parity,
    CanonicalBinaryMarket,
    DetectedOpportunity,
    ParsedStrikeContract,
    extract_exception_clause_signature,
    extract_resolution_authority_signature,
    extract_timezone_signature,
    parse_strike_contract,
)
from src.polymarket_research.universal_arb_verifier import (
    ActionLeg,
    ActionType,
    CandidateStructure,
    FROZEN_DISPUTED_MARKET_IDS,
    InstrumentOrderBook,
    InventoryHolding,
    OpportunityClass,
    StateSpec,
    UniversalArbVerifier,
)
from src.polymarket_research.v7_polytope_marginal_arb import (
    PolytopeCandidateResult,
    PolytopeMarketSpec,
    solve_marginal_polytope_arb,
)


# ---------------------------------------------------------------------------
# 1. Exact State-Space Builders for Conjunction / Disjunction / Conditional
# ---------------------------------------------------------------------------


def build_frechet_conjunction_states(
    *,
    yes_a: str,
    no_a: str,
    yes_b: str,
    no_b: str,
    yes_ab: str,
    no_ab: str,
    include_simultaneous_void_50_50: bool = True,
    include_independent_partial_void: bool = True,
    conditional_void_if_not_b: bool = False,
) -> Tuple[StateSpec, ...]:
    """
    Constructs exact resolution state space for `(A, B, A&B)` (or `(A, B, A|B_void)` when
    `conditional_void_if_not_b=True`, where market `ab` resolves `0.50/0.50` whenever `B=0`).
    """
    states: List[StateSpec] = []
    truth_rows = (
        ("S_00", 0.0, 0.0, 0.5 if conditional_void_if_not_b else 0.0, 0.25),
        ("S_01", 0.0, 1.0, 0.0, 0.25),
        ("S_10", 1.0, 0.0, 0.5 if conditional_void_if_not_b else 0.0, 0.25),
        ("S_11", 1.0, 1.0, 1.0, 0.25),
    )
    for sid, va, vb, vab, prob in truth_rows:
        states.append(
            StateSpec(
                state_id=sid,
                instrument_payouts={
                    yes_a: va,
                    no_a: 1.0 - va,
                    yes_b: vb,
                    no_b: 1.0 - vb,
                    yes_ab: vab,
                    no_ab: 1.0 - vab,
                },
                probability=prob,
            )
        )

    if include_simultaneous_void_50_50:
        states.append(
            StateSpec(
                state_id="S_VOID_ALL_50_50",
                instrument_payouts={
                    yes_a: 0.5,
                    no_a: 0.5,
                    yes_b: 0.5,
                    no_b: 0.5,
                    yes_ab: 0.5,
                    no_ab: 0.5,
                },
                probability=0.0,
                is_edge_or_void_state=True,
                description="All 3 markets cancel symmetrically 50-50",
            )
        )
    if include_independent_partial_void:
        # Critical traps: A, B, or AB cancels 50-50 independently while the remaining legs resolve.
        for tag, va, vb, vab in (
            ("S_VOID_A_ONLY_B1_AB0", 0.5, 1.0, 0.0),
            ("S_VOID_B_ONLY_A1_AB0", 1.0, 0.5, 0.0),
            ("S_VOID_A_ONLY_B0_AB0", 0.5, 0.0, 0.5 if conditional_void_if_not_b else 0.0),
            ("S_VOID_AB_ONLY_A0_B0", 0.0, 0.0, 0.5),
            ("S_VOID_AB_ONLY_A1_B1", 1.0, 1.0, 0.5),
            ("S_VOID_AB_ONLY_A1_B0", 1.0, 0.0, 0.5),
            ("S_VOID_AB_ONLY_A0_B1", 0.0, 1.0, 0.5),
        ):
            states.append(
                StateSpec(
                    state_id=tag,
                    instrument_payouts={
                        yes_a: va,
                        no_a: 1.0 - va,
                        yes_b: vb,
                        no_b: 1.0 - vb,
                        yes_ab: vab,
                        no_ab: 1.0 - vab,
                    },
                    probability=0.0,
                    is_edge_or_void_state=True,
                    description="Asymmetric independent market cancellation edge state",
                )
            )
    return tuple(states)


def build_frechet_disjunction_states(
    *,
    yes_a: str,
    no_a: str,
    yes_b: str,
    no_b: str,
    yes_aorb: str,
    no_aorb: str,
    include_simultaneous_void_50_50: bool = True,
    include_independent_partial_void: bool = True,
) -> Tuple[StateSpec, ...]:
    """Constructs exact resolution state space for `(A, B, A | B)`."""
    states: List[StateSpec] = []
    for sid, va, vb, vor in (
        ("S_00", 0.0, 0.0, 0.0),
        ("S_01", 0.0, 1.0, 1.0),
        ("S_10", 1.0, 0.0, 1.0),
        ("S_11", 1.0, 1.0, 1.0),
    ):
        states.append(
            StateSpec(
                state_id=sid,
                instrument_payouts={
                    yes_a: va,
                    no_a: 1.0 - va,
                    yes_b: vb,
                    no_b: 1.0 - vb,
                    yes_aorb: vor,
                    no_aorb: 1.0 - vor,
                },
                probability=0.25,
            )
        )
    if include_simultaneous_void_50_50:
        states.append(
            StateSpec(
                state_id="S_VOID_ALL_50_50",
                instrument_payouts={
                    yes_a: 0.5,
                    no_a: 0.5,
                    yes_b: 0.5,
                    no_b: 0.5,
                    yes_aorb: 0.5,
                    no_aorb: 0.5,
                },
                probability=0.0,
                is_edge_or_void_state=True,
            )
        )
    if include_independent_partial_void:
        for tag, va, vb, vor in (
            ("S_VOID_A_ONLY_B0_OR1", 0.5, 0.0, 1.0),
            ("S_VOID_B_ONLY_A0_OR1", 0.0, 0.5, 1.0),
            ("S_VOID_OR_ONLY_A0_B0", 0.0, 0.0, 0.5),
            ("S_VOID_OR_ONLY_A1_B1", 1.0, 1.0, 0.5),
            ("S_VOID_OR_ONLY_A1_B0", 1.0, 0.0, 0.5),
            ("S_VOID_OR_ONLY_A0_B1", 0.0, 1.0, 0.5),
        ):
            states.append(
                StateSpec(
                    state_id=tag,
                    instrument_payouts={
                        yes_a: va,
                        no_a: 1.0 - va,
                        yes_b: vb,
                        no_b: 1.0 - vb,
                        yes_aorb: vor,
                        no_aorb: 1.0 - vor,
                    },
                    probability=0.0,
                    is_edge_or_void_state=True,
                )
            )
    return tuple(states)


def build_bayes_conditional_partition_states(
    *,
    yes_a: str,
    no_a: str,
    yes_b: str,
    no_b: str,
    yes_ab: str,
    no_ab: str,
    yes_anotb: str,
    no_anotb: str,
    include_simultaneous_void_50_50: bool = True,
    include_independent_partial_void: bool = True,
) -> Tuple[StateSpec, ...]:
    """
    Constructs exact resolution states for Bayes decomposition `(A, B, A & B, A & !B)`
    satisfying `I(A) = I(A & B) + I(A & !B)`.

    When `include_independent_partial_void=True` (non-atomic cross-market instances where
    one market can void `50-50` while siblings resolve cleanly `0/1`), includes every subset
    `0.5`-void perturbation derived from the 4 valid binary truth outcomes so no partial-void
    exposure slips through.
    """
    truth_rows = (
        ("S_00", 0.0, 0.0, 0.0, 0.0),
        ("S_01", 0.0, 1.0, 0.0, 0.0),
        ("S_10", 1.0, 0.0, 0.0, 1.0),
        ("S_11", 1.0, 1.0, 1.0, 0.0),
    )

    def _mk_payouts(va: float, vb: float, vab: float, vanb: float) -> Dict[str, float]:
        return {
            yes_a: va,
            no_a: 1.0 - va,
            yes_b: vb,
            no_b: 1.0 - vb,
            yes_ab: vab,
            no_ab: 1.0 - vab,
            yes_anotb: vanb,
            no_anotb: 1.0 - vanb,
        }

    states: List[StateSpec] = []
    seen: set[Tuple[float, float, float, float]] = set()
    for sid, va, vb, vab, vanb in truth_rows:
        sig = (va, vb, vab, vanb)
        seen.add(sig)
        states.append(
            StateSpec(
                state_id=sid,
                instrument_payouts=_mk_payouts(va, vb, vab, vanb),
                probability=0.25,
            )
        )
    if include_independent_partial_void:
        p_idx = 0
        for _, va, vb, vab, vanb in truth_rows:
            base = (va, vb, vab, vanb)
            for mask in range(1, 16):
                tup = (
                    0.5 if (mask & 1) else base[0],
                    0.5 if (mask & 2) else base[1],
                    0.5 if (mask & 4) else base[2],
                    0.5 if (mask & 8) else base[3],
                )
                if tup == (0.5, 0.5, 0.5, 0.5) or tup in seen:
                    continue
                seen.add(tup)
                p_idx += 1
                states.append(
                    StateSpec(
                        state_id=f"S_PARTIAL_VOID_{p_idx}",
                        instrument_payouts=_mk_payouts(*tup),
                        probability=0.0,
                        is_edge_or_void_state=True,
                    )
                )
    if include_simultaneous_void_50_50 and (0.5, 0.5, 0.5, 0.5) not in seen:
        states.append(
            StateSpec(
                state_id="S_VOID_ALL_50_50",
                instrument_payouts=_mk_payouts(0.5, 0.5, 0.5, 0.5),
                probability=0.0,
                is_edge_or_void_state=True,
            )
        )
    return tuple(states)


# ---------------------------------------------------------------------------
# 2. Fréchet-Hoeffding Detector Entrypoints
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FrechetTripleSpec:
    """Explicit triple or conditional Bayes system for Fréchet-Hoeffding LP arbitrage."""

    spec_id: str
    relation_kind: str  # "CONJUNCTION" | "DISJUNCTION" | "BAYES_PARTITION"
    market_a: CanonicalBinaryMarket
    market_b: CanonicalBinaryMarket
    market_joint: CanonicalBinaryMarket  # `A&B` or `A|B`
    market_complement_joint: Optional[CanonicalBinaryMarket] = None  # `A&!B` for BAYES_PARTITION
    conditional_void_if_not_b: bool = False
    same_event_atomic_void: bool = False


_BINANCE_FEED_RE = re.compile(
    r"\bbinance\b|binance\.com|\b(?:btc|eth|sol|xrp|doge|bnb)usdt\b|\b1m\s+candle\b|\bup-or-down\b",
    re.IGNORECASE,
)
_CHAINLINK_TWAP_FEED_RE = re.compile(
    r"\bchainlink\b|data\.chain\.link|\brtds\b|\btwap\b|\bupdown-(?:5m|15m|4h)\b",
    re.IGNORECASE,
)
_SUBHOURLY_TWAP_CADENCE_RE = re.compile(
    r"\b(?:5m|15m|4h)\b|\b(?:5|15)\s*-?\s*minute\b|\b4\s*-?\s*hour\b|\bupdown-(?:5m|15m|4h)\b",
    re.IGNORECASE,
)
_HOURLY_CANDLE_CADENCE_RE = re.compile(
    r"\b1h\b|\b1\s*-?\s*hour\s+candle\b|\bhourly\s+candle\b|\bup-or-down\b",
    re.IGNORECASE,
)


def _non_q_ev_title(m: CanonicalBinaryMarket) -> str:
    ev_t = str(getattr(m, "event_title", "") or "").strip()
    q_t = str(getattr(m, "question", "") or "").strip()
    return "" if ev_t == q_t else ev_t


def _frechet_authority_sig(m: CanonicalBinaryMarket) -> str:
    ev_t = _non_q_ev_title(m)
    return extract_resolution_authority_signature(
        SimpleNamespace(
            resolution_source=getattr(m, "resolution_source", "") or "",
            description=f"{getattr(m, 'description', '') or ''} {ev_t}".strip(),
        )
    )


def _extract_crypto_oracle_and_cadence_tags(m: CanonicalBinaryMarket) -> Tuple[Optional[str], Optional[str]]:
    blob = " ".join(
        s for s in (m.question, _non_q_ev_title(m), m.description, m.resolution_source, m.market_slug, m.event_slug) if s
    )
    has_bin = bool(_BINANCE_FEED_RE.search(blob))
    has_cl = bool(_CHAINLINK_TWAP_FEED_RE.search(blob))
    feed_tag: Optional[str] = None
    if has_bin and not has_cl:
        feed_tag = "BINANCE_CANDLE"
    elif has_cl and not has_bin:
        feed_tag = "CHAINLINK_TWAP"
    elif has_bin and has_cl:
        feed_tag = "CONFLICTING_CRYPTO_ORACLE"

    has_sub = bool(_SUBHOURLY_TWAP_CADENCE_RE.search(blob))
    has_1h = bool(_HOURLY_CANDLE_CADENCE_RE.search(blob))
    cad_tag: Optional[str] = None
    if has_sub and not has_1h:
        cad_tag = "TWAP_5M_15M_4H"
    elif has_1h and not has_sub:
        cad_tag = "CANDLE_1H"
    return feed_tag, cad_tag


_FRECHET_DESC_SCOPE_RE = re.compile(
    r"\b(?:only\s+if|provided(?:\s+that)?|subject\s+to|contingent\s+(?:on|upon)|ahead\s+of|due\s+to|because\s+of|owing\s+to|thanks\s+to|"
    r"unless|except(?:\s+(?:if|for|when|where|that))?|without|excluding|excludes|excluded|including|includes|included|"
    r"overtime|extra\s+time|regular\s+season|postseason|post-season|preseason|pre-season|"
    r"perpetual|perps?|futures?|spot|gaap|non[-\s]+gaap|adjusted|eps|daily|weekly|monthly|quarterly|annual(?:ly)?|yearly|hourly|"
    r"(?:first|second|third|fourth|1st|2nd|3rd|4th)\s+(?:half|quarter|period|inning|set|map)|q[1-4]|h[12]|"
    r"yoy|mom|qoq|wow|dod|ytd|mtd|qtd|y/y|m/m|q/q|w/w|d/d|"
    r"(?:year|month|quarter|week|day)[-\s]+over[-\s]+(?:year|month|quarter|week|day)|"
    r"seasonally[-\s]+adjusted|non[-\s]+seasonally[-\s]+adjusted|unadjusted|nominal(?:ly)?|annualized|"
    r"intraday|cumulatively|first|twice|thrice|again|anymore|any\s+more|already|initially|previously|originally|eventually|finally)\b",
    re.IGNORECASE,
)

_FRECHET_NEGATED_METRIC_RE = re.compile(
    r"\b(?:not|excluding|rather\s+than|instead\s+of|vs\.?)\s+"
    r"(?:fdv|fully\s+diluted(?:\s+(?:valuation|market\s+cap))?|market\s+cap(?:italization)?|mcap|tvl|total\s+value\s+locked|"
    r"volume|revenue|sales|users|subscribers|yield|apy|apr|supply|dominance|market\s+share|cpi|gdp|hashrate|fees|transactions|downloads|spot\s+price)\b",
    re.IGNORECASE,
)

_FRECHET_METRIC_PATTERNS: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("FDV", re.compile(r"\b(?:fdv|fully\s+diluted(?:\s+(?:valuation|market\s+cap))?)\b", re.I)),
    ("MARKET_CAP", re.compile(r"\b(?:market\s+cap(?:italization)?|mcap)\b", re.I)),
    ("TVL", re.compile(r"\b(?:tvl|total\s+value\s+locked)\b", re.I)),
    ("SPOT_VOLUME", re.compile(r"\bspot\s+(?:trading\s+)?volume\b", re.I)),
    ("PERP_VOLUME", re.compile(r"\b(?:perp(?:etual)?(?:\s+futures?)?|futures?)\s+(?:trading\s+)?volume\b", re.I)),
    ("DEX_VOLUME", re.compile(r"\bdex\s+(?:trading\s+)?volume\b", re.I)),
    ("CEX_VOLUME", re.compile(r"\bcex\s+(?:trading\s+)?volume\b", re.I)),
    ("VOLUME", re.compile(r"\b(?:(?:trading|24h|daily|weekly|monthly|total|cumulative)?\s*volume|turnover)\b", re.I)),
    ("PERP_FUTURES", re.compile(r"\b(?:perp(?:etual)?(?:\s+futures?)?|futures?(?:\s+contracts?)?|perps?)\b(?!\s+(?:trading\s+)?volume\b)", re.I)),
    ("SPOT_MARKET", re.compile(r"\bspot\b(?!\s+(?:(?:trading\s+)?volume|(?:token\s+|btc\s+|eth\s+|crypto\s+)?price|market\s+cap)\b)", re.I)),
    ("NON_GAAP_EPS", re.compile(r"\bnon[-\s]+gaap(?:\s+eps)?\b", re.I)),
    ("ADJUSTED_EPS", re.compile(r"\badjusted\s+(?:eps|earnings(?:\s+per\s+share)?)\b", re.I)),
    ("GAAP_EPS", re.compile(r"(?<!non[-\s])\bgaap(?:\s+eps)?\b", re.I)),
    ("EPS", re.compile(r"\b(?:eps|earnings\s+per\s+share)\b", re.I)),
    ("REVENUE", re.compile(r"\b(?:revenue|sales|earnings|ebitda|net\s+income|profit|arr|mrr|gmv)\b", re.I)),
    ("FEES", re.compile(r"\b(?:protocol\s+fees|gas\s+fees|tx\s+fees|transaction\s+fees|fee\s+revenue|fees\s+(?:generated|collected|earned|exceed|reach|above|below))\b", re.I)),
    ("USERS", re.compile(r"\b(?:dau|mau|wau|(?:daily|monthly|weekly|active|total|unique)\s+users|users|wallets|addresses|holders)\b", re.I)),
    ("SUBSCRIBERS", re.compile(r"\b(?:subscribers?|followers?|members?|downloads?|installs?|streams?|views?|impressions?)\b", re.I)),
    ("YIELD_APY", re.compile(r"\b(?:apy|apr|(?:staking|dividend|treasury|bond)\s+yield|yield)\b", re.I)),
    ("SUPPLY", re.compile(r"\b(?:(?:circulating|total|max|token)\s+supply|supply)\b", re.I)),
    ("DOMINANCE", re.compile(r"\b(?:btc\.d|eth\.d|(?:market|btc|eth)\s+dominance|dominance|market\s+share)\b", re.I)),
    ("TRANSACTIONS", re.compile(r"\b(?:tps|transactions?|tx\s+count|txs)\b", re.I)),
    ("HASHRATE", re.compile(r"\b(?:hash\s*rate|hashrate|mining\s+difficulty)\b", re.I)),
    ("OPEN_INTEREST", re.compile(r"\bopen\s+interest\b", re.I)),
    ("AUM_RESERVES", re.compile(r"\b(?:aum|assets\s+under\s+management|reserves|liquidity|inflows?|outflows?|netflows?)\b", re.I)),
    ("MACRO_CPI", re.compile(r"\b(?:cpi|pce|inflation(?:\s+rate)?|core\s+cpi|core\s+pce)\b", re.I)),
    ("MACRO_GDP", re.compile(r"\b(?:gdp|gross\s+domestic\s+product)\b", re.I)),
    ("MACRO_JOBS", re.compile(r"\b(?:unemployment(?:\s+rate)?|nonfarm\s+payrolls|nfp|jobless\s+claims)\b", re.I)),
    ("INTEREST_RATE", re.compile(r"\b(?:interest\s+rates?|fed\s+funds\s+rate|policy\s+rate|bps|basis\s+points)\b", re.I)),
    ("SPOT_PRICE", re.compile(r"\b(?:spot\s+(?:token\s+|btc\s+|eth\s+|crypto\s+)?price|token\s+price|share\s+price|stock\s+price|closing\s+price|settlement\s+price|1m\s+candle)\b", re.I)),
)
_FRECHET_UNKNOWN_METRIC_RE = re.compile(
    r"\b([a-z][a-z0-9/]{1,20})\s+(?:metric|valuation|index|ratio|indicator|measure)\b"
    r"|\b(?:metric|valuation|index|ratio|indicator|measure)\s*[:=]\s*([a-z][a-z0-9/]{1,20})\b",
    re.IGNORECASE,
)


def _extract_frechet_obs_mode(text: str, group_label: str = "") -> str:
    txt = str(text or "")
    tl = txt.lower()
    gl = str(group_label or "").lower()
    is_twap = bool(_TWAP_OBS_RE.search(txt))
    is_up = bool(
        _TOUCH_UP_RE.search(txt)
        or "(high)" in tl
        or "(high)" in gl
        or "↑" in txt
        or "↑" in gl
        or re.search(r"\b(?:candle\s+['\"]?high['\"]?|['\"]high['\"]\s+(?:price|bar)|high\s+of\s+any)\b", tl)
    )
    is_dn = bool(
        _TOUCH_DOWN_RE.search(txt)
        or "(low)" in tl
        or "(low)" in gl
        or "↓" in txt
        or "↓" in gl
        or re.search(r"\b(?:candle\s+['\"]?low['\"]?|['\"]low['\"]\s+(?:price|bar)|low\s+of\s+any)\b", tl)
    )
    is_cls = bool(
        _CLOSE_AT_EXPIRY_RE.search(txt)
        or re.search(
            r"\b(?:1\s*(?:m|min|minute)\s+candle\s+close|candle\s+close|closing\s+price|official\s+close|"
            r"settlement\s+price|at\s+expir(?:y|ation)|at\s+maturity|clos(?:e|es|ed|ing)\s+(?:at|on|of|above|below|over|under|at\s+least|at\s+most|\$|€|£|¥|\d))\b",
            tl,
        )
    )
    modes: List[str] = []
    if is_twap:
        modes.append("TWAP")
    if is_up:
        modes.append("TOUCH_UP")
    if is_dn:
        modes.append("TOUCH_DOWN")
    if is_cls:
        modes.append("CLOSE")
    if len(modes) > 1:
        return "AMBIGUOUS"
    return modes[0] if modes else "UNSPECIFIED_OBS"


def _extract_frechet_metric_kind(text: str) -> str:
    s = _FRECHET_NEGATED_METRIC_RE.sub(" ", str(text or "").lower())
    matched = [tag for tag, pat in _FRECHET_METRIC_PATTERNS if pat.search(s)]
    if any(t.endswith("_VOLUME") for t in matched):
        matched = [t for t in matched if t != "VOLUME"]
    if any(t in ("PERP_VOLUME", "SPOT_VOLUME", "SPOT_PRICE") for t in matched):
        matched = [t for t in matched if t not in ("PERP_FUTURES", "SPOT_MARKET")]
    if any(t.endswith("_EPS") for t in matched):
        matched = [t for t in matched if t != "EPS"]
    if len(matched) > 1:
        return "AMBIGUOUS"
    if len(matched) == 1:
        return matched[0]
    unk = {
        (m.group(1) or m.group(2) or "").lower()
        for m in _FRECHET_UNKNOWN_METRIC_RE.finditer(s)
        if (m.group(1) or m.group(2) or "").lower() not in {"official", "reuters", "price", "spot", "settlement", "market"}
    }
    if len(unk) > 1:
        return "AMBIGUOUS"
    if len(unk) == 1:
        return f"OTHER_METRIC:{next(iter(unk)).upper()}"
    return "PRICE"


def _extract_frechet_desc_scope_sig(text: str) -> Tuple[str, ...]:
    return tuple(sorted({re.sub(r"\s+", " ", m.group(0).lower().strip()) for m in _FRECHET_DESC_SCOPE_RE.finditer(str(text or ""))}))


_FR_DESC_MONTH_MAP = {
    "jan": "jan", "january": "jan", "feb": "feb", "february": "feb",
    "mar": "mar", "march": "mar", "apr": "apr", "april": "apr", "may": "may",
    "jun": "jun", "june": "jun", "jul": "jul", "july": "jul", "aug": "aug",
    "august": "aug", "sep": "sep", "sept": "sep", "september": "sep",
    "oct": "oct", "october": "oct", "nov": "nov", "november": "nov",
    "dec": "dec", "december": "dec",
}
_FR_DESC_TEMPORAL_RE = re.compile(
    r"\b(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|"
    r"aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?\s+\d{1,2}(?:st|nd|rd|th)?(?:,?\s*20\d{2})?|"
    r"\b\d{1,2}(?:st|nd|rd|th)?\s+(?:of\s+)?(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|"
    r"aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?(?:,?\s*20\d{2})?|"
    r"\b(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|"
    r"aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b|"
    r"\b20\d{2}-\d{2}-\d{2}\b|\b\d{1,4}/\d{1,2}(?:/\d{2,4})?\b|\b20\d{2}\b|"
    r"\b\d{1,2}[:.]\d{2}(?:[:.]\d{2})?(?:\s*(?:a\.?m\.?|p\.?m\.?))?\b|\b\d{1,2}\s*(?:a\.?m\.?|p\.?m\.?)\b|"
    r"\b(?:between|before|after|by|until|till|til|through|thru|from|to|prior\s+to|as\s+of|within|during|throughout|"
    r"on\s+or\s+before|on\s+or\s+after|q[1-4]|h[12]|eod|eow|eom|eoy|noon|midnight|intraday|"
    r"today|tonight|tomorrow|yesterday|weekend|weekday|daily|weekly|monthly|quarterly|annual(?:ly)?|yearly|hourly|(?:mon|tues|wednes|thurs|fri|satur|sun)day)\b|"
    r"\b\d+\s*(?:hour|day|week|month|year|minute)s?\b",
    re.IGNORECASE,
)
_FR_DESC_RULE_RE = re.compile(
    r"\b(?:not|never|no|none|nothing|neither|nor|without|unless|except(?:ing)?|"
    r"ineligible|disqualif\w*|invalid|exclud\w*|exclusiv\w*|includ\w*|inclusiv\w*|omitted|exempt\w*|void|refund|fail\w*|"
    r"if|or|when|whenever|while|whilst|whereas|otherwise|else|only\s+if|provided(?:\s+that)?|assuming(?:\s+that)?|"
    r"contingent(?:\s+(?:on|upon))?|subject\s+to|in\s+case|in\s+the\s+event|whether|"
    r"exact(?:ly)?|strict(?:ly)?|push(?:es)?|half|tie[sd]?|draw|nothing|forfeit\w*|cents?|50[\s/-]*50|0\.50?|at\s+least|at\s+most|or\s+higher|or\s+lower|or\s+more|or\s+less)\b|¢|[\u00bc-\u00be\u2150-\u215e]|"
    r"\b[a-z]+n['’]t\b|\b(?:non|anti)-|>=|<=|!=|<>|==|[><=!]|"
    r"\$?\s*\d+(?:,\d{3})*(?:\.\d+)?(?:\s*(?:%|bps|bp|k|m|b|t))?",
    re.IGNORECASE,
)


def _canon_frechet_desc_text(text: str) -> str:
    s = str(text or "")
    s = re.sub(r"[\u200b-\u200f\ufeff\u00ad\u2060]+", "", s)
    s = s.translate(str.maketrans({
        "\u2212": "-", "\u2010": "-", "\u2011": "-", "\u2012": "-", "\u2013": "-", "\u2014": "-", "\u2015": "-",
        "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u00a0": " ",
    }))
    s = re.sub(r"(?<![\da-zA-Z])\.(\d+)", r"0.\1", s)
    return re.sub(r"\s+", " ", s).strip().lower()


def _extract_frechet_desc_temporal_sig(desc: str) -> Tuple[str, ...]:
    s = _canon_frechet_desc_text(desc)
    toks: List[str] = []
    for m in _FR_DESC_TEMPORAL_RE.finditer(s):
        t = re.sub(r"\s+", " ", m.group(0).replace(",", "").strip())
        t = re.sub(r"\b(" + "|".join(_FR_DESC_MONTH_MAP) + r")\.?\b", lambda mm: _FR_DESC_MONTH_MAP.get(mm.group(1), mm.group(1)), t)
        toks.append(t)
    return tuple(sorted(toks))


def _extract_frechet_desc_rule_sig(desc: str) -> Tuple[str, ...]:
    s = _canon_frechet_desc_text(desc)
    toks = [re.sub(r"\s+", " ", m.group(0).strip()) for m in _FR_DESC_RULE_RE.finditer(s)]
    toks.extend(_extract_frechet_desc_scope_sig(s))
    return tuple(sorted(toks))


def _strip_lead_modal(s: str) -> str:
    return re.sub(r"^(?:will|does|do|did|is|are|was|were|has|have|can)\s+", "", s).strip()


def _extract_frechet_desc_clause_set(m: CanonicalBinaryMarket) -> Tuple[str, ...]:
    s = _canon_frechet_desc_text(m.description)
    if not s:
        return ()
    q_norm = _strip_lead_modal(re.sub(r"\s+", " ", re.sub(r"[^\w\s%$.:-]", " ", _canon_frechet_desc_text(m.question))).strip())
    parts: List[str] = []
    for p_m in re.finditer(r"\(([^)]+)\)", s):
        pc = re.sub(r"\s+", " ", p_m.group(1)).strip()
        if pc:
            parts.append(pc)
    for raw_c in re.split(r"(?<!\d)\.(?!\d)|[!?;\n()]+", s):
        cl = re.sub(r"\s+", " ", raw_c).strip()
        if not cl:
            continue
        cl_norm = re.sub(r"\s+", " ", re.sub(r"[^\w\s%$.:-]", " ", cl)).strip()
        cl_body = _strip_lead_modal(
            re.sub(r"^(?:this market )?(?:will )?resolv(?:e|es|ed)\s+(?:to\s+)?(?:yes\s+)?if\s+", "", cl_norm).strip()
        )
        if q_norm and cl_body == q_norm:
            continue
        parts.append(cl_norm)
    return tuple(sorted(set(parts)))


_EV_BOILERPLATE_WORDS = frozenset({
    "will", "the", "a", "an", "in", "on", "of", "for", "by", "to", "at", "and", "or", "is", "be", "are", "was", "were",
    "market", "markets", "prediction", "predictions", "event", "events", "question",
})


def _norm_ev_title_tokens(ev_t: str) -> Tuple[str, ...]:
    s = _canon_frechet_desc_text(ev_t)
    if not s:
        return ()
    s = re.sub(r"(?<=\d),(?=\d{3}\b)", "", s)
    s = re.sub(r"\b(" + "|".join(_FR_DESC_MONTH_MAP) + r")\.?\b", lambda mm: _FR_DESC_MONTH_MAP.get(mm.group(1), mm.group(1)), s)
    s = re.sub(r"[^\w\s$%]", " ", s)
    return tuple(t for t in s.split() if t and t not in _EV_BOILERPLATE_WORDS)


_V7_CANON_CANCEL_BOILERPLATE_RE = re.compile(
    r"^(?:note\s*:\s*)?(?:in\s+the\s+event\s+(?:of|that)\s+)?"
    r"(?:(?:if\s+(?:the\s+)?(?:event|market|game|match|contest|race|session|trading|exchange|source|oracle)?\s*"
    r"(?:is\s+)?(?:cancel(?:l?ed)?|postponed|abandoned|suspended|interrupted|halted|delayed|rescheduled|unavailable|not\s+completed|not\s+held|no\s+acceptable\s+data)"
    r"(?:\s+or\s+(?:cancel(?:l?ed)?|postponed|abandoned|suspended|interrupted|halted|delayed|rescheduled|unavailable|not\s+completed|not\s+held))*)"
    r"|(?:cancel(?:l?ed)?|postponed|abandoned|interrupted|halted))\s*,?\s*"
    r"(?:this\s+market\s+)?(?:will\s+)?resolv(?:e|es|ed)\s+(?:(?:to|as|at)\s+)?(?:yes|no|50[\s/-]*50|0\.50)\s*$",
    re.I,
)
_V7_UNSAFE_PAYOUT_MOD_RE = re.compile(
    r"\b(?:push(?:es)?|half|tie[sd]?|draw|nothing|forfeit\w*|disqualif\w*|ineligible|invalid|void\w*|neither|worthless|n/a|unknown|undetermined)\b"
    r"|(?<!°)(?:^|\W)\d+(?:\.\d+)?(?:\s*(?:cents?|¢)|(?-i:c(?=\W|$)))"
    r"|¢|[\u00bc-\u00be\u2150-\u215e]"
    r"|(?<!\d/)\b\d+\s*/\s*\d+(?!/\d)"
    r"|\b\d+(?:\.\d+)?\s*-?\s*(?:for|to)\s*-?\s*\d+(?:\.\d+)?\b"
    r"|\b\d+(?:\.\d+)?\s+(?:in|of|out\s+of|per)\s+\d+(?:\.\d+)?\b"
    r"|(?:\b\d+\s+:\s*\d+|\b\d+\s*:\s+\d+|\b\d+:\d(?!\d)|\b\d+:\d{3,}|\b(?:2[4-9]|[3-9]\d|\d{3,}):\d{2}\b|\b\d+:[6-9]\d\b|\b\d+:\d{2}(?::\d{2})?\b(?!\s*(?:a\.?m\.?|p\.?m\.?|et|est|edt|pt|pst|pdt|ct|cst|cdt|mt|mst|mdt|utc|gmt|cet|cest|eet|bst|jst|hkt|kst|sgt|aet)\b))"
    r"|\b(?:[a-z]+fold|\d+-?fold)\b"
    r"|\d+(?:\.\d+)?\s*(?:bps?|basis\s+points?)\s*/\s*\d+"
    r"|(?:(?:^|\W)x\s*\d+(?:\.\d+)?(?=\W|$)|\b(?:[1-9]\d*(?:\.\d+)?|0\.\d+)\s*x[a-z]*\b|(?<!\b0)(?<=\d)x\s*\d+(?:\.\d+)?(?![a-z])|\u00d7)"
    r"|(?<![\$\d.])\b0\.\d+\b(?!\s*(?:%|percent(?:age)?|bps?|bp|°|[fc]\b))"
    r"|(?:\b(?:pa(?:y|ys|id)(?:\s+out)?|worth|return(?:s|ed)?|redeem(?:s|ed)?|settl(?:e|es|ed)|resolv(?:e|es|ed)|count(?:s|ed)?|payout|payoff|share|shares)\b[^.!?\n]{0,40}|(?:=>|->|(?<![<>!=])=(?!=)|(?<!\d):)\s*)\d+\s*/\s*\d+(?!/\d)"
    r"|(?:\b(?:pa(?:y|ys|id)(?:\s+out)?|worth|return(?:s|ed)?|redeem(?:s|ed)?|settl(?:e|es|ed)|resolv(?:e|es|ed)|count(?:s|ed)?)\b[^.!?\n]{0,40}|(?:=>|->|(?<![<>!=])=(?!=)|(?<!\d):)\s*|\bexact(?:ly)?\s+\$?[0-9][^.!?;\n]{0,40})\d+(?:\.\d+)?\s*(?:%|percent(?:age)?)(?=\W|$)"
    r"|(?:^|\W)\d+(?:\.\d+)?\s*(?:%|percent(?:age)?)\s+(?:payout|payoff|settlement|return|yield|value|share|shares)\b"
    r"|\b50[\s/-]*50\b"
    r"|(?:=>|->|(?<![<>!=])=(?!=)|(?<!\d):)\s*\$?\s*0(?:\.\d+)?\b"
    r"|\b(?:pa(?:y|ys|id)(?:\s+out)?|worth|yield(?:s|ed)?|return(?:s|ed)?|redeem(?:s|ed)?|settl(?:e|es|ed)|resolv(?:e|es|ed)|count(?:s|ed)?)\b[^.!?\n]{0,40}\b(?:zero|false|0(?:\.\d+)?)\b"
    r"|\bexact(?:ly)?\s+\$?[0-9][^.!?;\n]{0,40}(?:(?:0(?:\.\d+)?|void|50|half|neither|push|tie|draw|nothing|forfeit|false|worthless|n/a|1/2|1/3|1/4)\b|%)",
    re.I,
)
_V7_UNIT_PATTERNS: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("EUR", re.compile(r"€|\beur(?:os?)?\b", re.I)),
    ("GBP", re.compile(r"£|\bgbp\b|\bpounds?\b", re.I)),
    ("JPY", re.compile(r"¥|\bjpy\b|\byen\b", re.I)),
    ("CAD", re.compile(r"\bcad\b|c\$", re.I)),
    ("AUD", re.compile(r"\baud\b|a\$", re.I)),
    ("CHF", re.compile(r"\bchf\b", re.I)),
    ("CNY", re.compile(r"\b(?:cny|rmb)\b", re.I)),
    ("PCT", re.compile(r"%|\bpercent(?:age)?\b", re.I)),
    ("BPS", re.compile(r"\bbps\b|\bbasis\s+points?\b", re.I)),
    ("USD", re.compile(r"(?<![ac])\$|\busd(?:t|c)?\b", re.I)),
)


def _extract_scalar_unit_tag(m: CanonicalBinaryMarket) -> str:
    blob = " ".join(s for s in (m.question, m.group_item_title, _non_q_ev_title(m), m.description) if s)
    if not blob:
        return "UNSPECIFIED"
    found = [tag for tag, pat in _V7_UNIT_PATTERNS if pat.search(blob)]
    if len(found) > 1:
        return "AMBIGUOUS_UNIT"
    return found[0] if found else "UNSPECIFIED"


_V7_WHITELIST_ASSET_RE: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("BTC", re.compile(r"\b(?:bitcoin(?!\s+cash\b)|btc)\b", re.I)),
    ("ETH", re.compile(r"\b(?:ethereum|eth|ether)\b", re.I)),
    ("SOL", re.compile(r"\b(?:solana|sol)\b", re.I)),
    ("XRP", re.compile(r"\b(?:ripple|xrp)\b", re.I)),
    ("BNB", re.compile(r"\b(?:bnb|binance\s+coin)\b", re.I)),
    ("DOGE", re.compile(r"\b(?:dogecoin|doge)\b", re.I)),
    ("HYPE", re.compile(r"\b(?:hyperliquid|hype)\b", re.I)),
    ("AVAX", re.compile(r"\b(?:avalanche|avax)\b", re.I)),
    ("LINK", re.compile(r"(?-i:\bLINK\b)|\bchainlink\b", re.I)),
    ("SUI", re.compile(r"\bsui\b", re.I)),
    ("ADA", re.compile(r"\b(?:cardano|ada)\b", re.I)),
    ("TON", re.compile(r"\btoncoin\b|(?-i:\bTON\b)", re.I)),
    ("DOT", re.compile(r"\bpolkadot\b|(?-i:\bDOT\b)", re.I)),
    ("NEAR", re.compile(r"\bnear\s+protocol\b|(?-i:\bNEAR\b)", re.I)),
    ("APT", re.compile(r"\baptos\b|(?-i:\bAPT\b)", re.I)),
    ("ARB", re.compile(r"\barbitrum\b|(?-i:\bARB\b)", re.I)),
    ("OP", re.compile(r"\boptimism\b|(?-i:\bOP\b)", re.I)),
    ("LTC", re.compile(r"\b(?:litecoin|ltc)\b", re.I)),
    ("BCH", re.compile(r"\b(?:bitcoin\s+cash|bch)\b", re.I)),
    ("POL", re.compile(r"\b(?:polygon|matic)\b|(?-i:\bPOL\b)", re.I)),
    ("UNI", re.compile(r"\buniswap\b|(?-i:\bUNI\b)", re.I)),
    ("AAVE", re.compile(r"\baave\b", re.I)),
    ("PEPE", re.compile(r"\bpepe\b", re.I)),
    ("SHIB", re.compile(r"\b(?:shiba\s+inu|shib)\b", re.I)),
    ("WIF", re.compile(r"\bdogwifhat\b|(?-i:\bWIF\b)", re.I)),
    ("TRUMP", re.compile(r"(?-i:\bTRUMP\b)|\b(?:official\s+trump|trump\s+(?:coin|token|memecoin))\b", re.I)),
    ("TRX", re.compile(r"\b(?:tron|trx)\b", re.I)),
    ("XLM", re.compile(r"\b(?:stellar|xlm)\b", re.I)),
    ("NVDA", re.compile(r"\b(?:nvda|nvidia)\b", re.I)),
    ("GOOGL", re.compile(r"\b(?:googl|goog|google|alphabet)\b", re.I)),
    ("PLTR", re.compile(r"\b(?:pltr|palantir)\b", re.I)),
    ("AAPL", re.compile(r"\b(?:aapl|apple)\b", re.I)),
    ("TSLA", re.compile(r"\b(?:tsla|tesla)\b", re.I)),
    ("MSFT", re.compile(r"\b(?:msft|microsoft)\b", re.I)),
    ("AMZN", re.compile(r"\b(?:amzn|amazon)\b", re.I)),
    ("META", re.compile(r"\b(?:meta\s+platforms|meta\s+stock|meta)\b", re.I)),
    ("COIN", re.compile(r"\b(?:coinbase|(?<!binance\s)coin)\b", re.I)),
    ("MSTR", re.compile(r"\b(?:microstrategy|strategy\s+stock|mstr)\b", re.I)),
    ("HOOD", re.compile(r"\b(?:robinhood|hood)\b", re.I)),
    ("NFLX", re.compile(r"\b(?:netflix|nflx)\b", re.I)),
    ("AMD", re.compile(r"\bamd\b", re.I)),
    ("ARM", re.compile(r"\barm\s+(?:holdings|stock)\b|(?-i:\bARM\b)", re.I)),
    ("INTC", re.compile(r"\b(?:intel|intc)\b", re.I)),
    ("ORCL", re.compile(r"\b(?:orcl|oracle\s+(?:corp(?:oration)?|stock|shares))\b", re.I)),
    ("CRM", re.compile(r"\bsalesforce\b|(?-i:\bCRM\b)", re.I)),
    ("GS", re.compile(r"\bgoldman\s+sachs\b|(?-i:\bGS\b)", re.I)),
    ("JPM", re.compile(r"\b(?:jpmorgan(?:\s+chase)?|jp\s+morgan|jpm)\b", re.I)),
    ("BRK", re.compile(r"\b(?:berkshire(?:\s+hathaway)?|brk(?:\.[ab])?)\b", re.I)),
    ("XAU", re.compile(r"\b(?:gold|xau(?:usd|/usd)?)\b", re.I)),
    ("XAG", re.compile(r"\b(?:silver|xag(?:usd|/usd)?)\b", re.I)),
    ("WTI", re.compile(r"\b(?:wti|crude\s+oil|brent(?:\s+crude)?)\b", re.I)),
    ("NG", re.compile(r"\b(?:natural\s+gas|henry\s+hub)\b|(?-i:\bNG\b)", re.I)),
    ("GAS", re.compile(r"\b(?:gasoline|regular\s+gas|aaa\s+gas|us\s+gas(?:oline)?\s+price)\b|(?-i:\bGAS\b)", re.I)),
    ("SPY", re.compile(r"\bspy\b", re.I)),
    ("SPX", re.compile(r"\b(?:spx|sp500|s&p\s*(?:500)?)\b", re.I)),
    ("QQQ", re.compile(r"\bqqq\b", re.I)),
    ("NDX", re.compile(r"\b(?:ndx|nasdaq\s*[-]?\s*100)\b", re.I)),
    ("DJIA", re.compile(r"\b(?:djia|dow\s+jones)\b|(?-i:\bDOW\b)", re.I)),
    ("RUT", re.compile(r"\brussell(?:\s*2000)?\b|(?-i:\bRUT\b)", re.I)),
    ("VIX", re.compile(r"\bvix\b", re.I)),
)
_V7_FR_ORACLE_WHITELIST_WORDS = frozenset({
    "official", "reuters", "ap", "associated", "press", "bloomberg", "wsj", "wall", "street", "journal",
    "ft", "financial", "times", "binance", "coinbase", "coingecko", "pyth", "network", "chainlink",
    "nasdaq", "nyse", "cme", "fred", "bls", "bea", "fed", "federal", "reserve", "fomc", "sec",
    "espn", "nba", "nfl", "nhl", "mlb", "ncaa", "fifa", "uefa", "atp", "wta", "ufc", "polymarket", "uma",
    "settlement", "resolution", "criteria", "confirmation", "confirmed", "announcement", "announced",
    "report", "reported", "data", "feed", "source", "is", "the", "a", "an", "this", "market", "will",
    "resolve", "resolves", "resolved", "settle", "settles", "settled", "via", "per", "using", "based",
    "on", "by", "according", "to", "as", "for", "of", "in", "at", "from",
    "et", "est", "edt", "pt", "pst", "pdt", "ct", "cst", "cdt", "mt", "mst", "mdt",
    "utc", "gmt", "cet", "cest", "eet", "bst", "jst", "hkt", "kst", "sgt", "aet",
    "1m", "1h", "4h", "5m", "15m", "1", "minute", "candle", "high", "low", "close", "closing",
    "open", "opening", "price", "spot", "fully", "diluted", "valuation", "fdv", "market", "cap",
    "capitalization", "mcap", "tvl", "total", "value", "locked", "volume", "eps", "gaap",
    "btcusdt", "ethusdt", "solusdt", "xrpusdt", "dogeusdt", "bnbusdt", "btcusd", "ethusd",
    "btc", "eth", "sol", "xrp", "doge", "bnb", "usd", "usdt", "usdc", "url", "rules", "apply",
})
_V7_STRIKE_ORACLE_WHITELIST_WORDS = _V7_FR_ORACLE_WHITELIST_WORDS | frozenset({
    "kraken", "bybit", "okx", "index", "hour",
    "jan", "january", "feb", "february", "mar", "march", "apr", "april", "may", "jun", "june",
    "jul", "july", "aug", "august", "sep", "sept", "september", "oct", "october", "nov", "november", "dec", "december",
    "pm", "am",
})


def _v7_4field_assets_consistent(m: CanonicalBinaryMarket) -> bool:
    def _extract_assets(raw: str) -> set[str]:
        s = re.sub(r"[\u200b-\u200f\ufeff\u00ad\u2060]+", "", str(raw or "")).strip()
        if not s:
            return set()
        s_clean = re.sub(r"https?://\S+|\bdata\.chain\.link\b", " ", s, flags=re.I)
        s_clean = re.sub(r"\b(btc|eth|sol|xrp|doge|bnb|hype|avax|link|sui|ada|ton|dot|near|apt|arb|op|ltc|bch|pol|matic|uni|aave|pepe|shib|wif|trx|xlm)usd[tc]?\b", r"\1", s_clean, flags=re.I)
        s_clean = re.sub(r"\b(?:per|via|from|on|according\s+to|using|official)\s+(?:coinbase|chainlink)\b|\b(?:coinbase|chainlink)\s+(?:[a-z0-9/]+\s+){0,2}(?:exchange|feed|oracle|data|stream|streams|spot|pro|price|twap|rtds|resolution|settlement)\b|\bgas\s+fees?\b", " ", s_clean, flags=re.I)
        return {sym for sym, pat in _V7_WHITELIST_ASSET_RE if pat.search(s_clean)}

    q_f = _extract_assets(m.question)
    gl_f = _extract_assets(m.group_item_title)
    ev_f = _extract_assets(_non_q_ev_title(m))
    desc_f = _extract_assets(m.description)
    other_f = gl_f | ev_f | desc_f
    if not (q_f or other_f):
        return True
    q_raw = str(m.question or "").strip()
    is_conj = False
    if " and " in q_raw.lower() or " & " in q_raw:
        from src.polymarket_research.r3_pure_r0_models import _split_conjunction_clauses
        is_conj = _split_conjunction_clauses(q_raw) is not None
    if is_conj:
        return not bool(other_f - q_f)
    return len(q_f | other_f) <= 1


_V7_NONCLOCK_COLON_RATIO_RE = (
    r"(?:\b\d+\s+:\s*\d+|\b\d+\s*:\s+\d+|\b\d+:\d(?!\d)|\b\d+:\d{3,}"
    r"|\b(?:2[4-9]|[3-9]\d|\d{3,}):\d{2}\b|\b\d+:[6-9]\d\b"
    r"|\b\d+:\d{2}(?::\d{2})?\b(?!\s*(?:a\.?m\.?|p\.?m\.?|et|est|edt|pt|pst|pdt|ct|cst|cdt|mt|mst|mdt|utc|gmt|cet|cest|eet|bst|jst|hkt|kst|sgt|aet)\b))"
)
_V7_TITLE_BAD_RULE_RE = re.compile(
    r"[%¢\u00bc-\u00be\u2150-\u215e?;()\[\]{}*+~^!=<>|\\\/]|(?<!\d)\.(?!\d)|\bpercent(?:age)?\b"
    r"|(?<!\d/)\b\d+\s*/\s*\d+(?!/\d)"
    r"|\b\d+(?:\.\d+)?\s*-?\s*(?:for|to)\s*-?\s*\d+(?:\.\d+)?\b"
    r"|\b\d+(?:\.\d+)?\s+(?:in|of|out\s+of|per|vs\.?|v\.?)\s+\d+(?:\.\d+)?\b"
    r"|" + _V7_NONCLOCK_COLON_RATIO_RE
    + r"|\d+(?:\.\d+)?\s*(?:bps?|basis\s+points?)\s*(?:\+|/|and|or|,)\s*\d+(?:\.\d+)?(?:\s*(?:bps?|basis\s+points?))?(?=\W|$)"
    r"|\d+(?:\.\d+)?\s*(?:and|or|[-\u2013~])\s*\d+(?:\.\d+)?\s*(?:bps?|basis\s+points?)\b"
    r"|(?:^|\W)[+\-~\u2248]\s*\d+(?:\.\d+)?\s*(?:bps?|basis\s+points?)(?=\W|$)"
    r"|(?:>=|<=|>|<|\u2264|\u2265)\s*\d+(?:\.\d+)?\s*(?:bps?|basis\s+points?)\b"
    r"|(?:(?:^|\W)x\s*\d+(?:\.\d+)?(?=\W|$)|\b(?:[1-9]\d*(?:\.\d+)?|0\.\d+)\s*x[a-z]*\b|(?<!\b0)(?<=\d)x\s*\d+(?:\.\d+)?(?![a-z])|\u00d7)"
    r"|\$\s*\d+\.\d+\b|(?<![\$\d.])\b0\.\d+\b"
    r"|\d+(?:\.\d+)?\s*(?:bps?|basis\s+points?)\s*\+|\d+(?:\.\d+)?\s*\+\s*(?:bps?|basis\s+points?)\b"
    r"|\b(?:applies|apply|waiver|committee|discretion|backup|dividend|spinoff|split|post-split|pre-split|"
    r"pro\s+forma|median|mean|average|avg|offshore|onshore|preliminary|tentative|provisional|pretax|aftertax|"
    r"rounded|unrounded|resolves?|settles?|pays?|payout|payoff|counts?|exclud\w*|includ\w*|measured|"
    r"adjusted|unadjusted|triggers?|except|unless|worthless|refund|void|cancel(?:l?ed)?|halted|holiday|"
    r"advanc(?:es?|ed|ing)|expand(?:s|ed|ing)?|supersiz(?:e[sd]?|ing)?|oversiz(?:e[sd]?|ing)?|outsiz(?:e[sd]?|ing)?|"
    r"jumbo|double[sd]?|doubling|triple[sd]?|tripling|quadruple[sd]?|quadrupling|quintuple[sd]?|quintupling|"
    r"halve[sd]?|halving|leverag(?:e[sd]?|ing)?|multipl(?:ier|y|ies|ied|ying)|boosted|bonus|enhanced|reduced|"
    r"tiered|staged|tranche|prorated|scaled|blended|capped|floored|[a-z]+fold|\d+-?fold|"
    r"approx(?:\.|imately)?|roughly|circa|emergency|intermeeting|unscheduled|surprise|"
    r"if|when|only|consensus|estimated|implied|forecast\w*|projected|not|never|no|none|neither|nor|without)\b",
    re.IGNORECASE,
)
_V7_FR_EV_HYPHEN_WORDS = frozenset({"10-year", "2-year", "5-year", "30-year", "non-farm"})
_V7_FR_EV_ENTITY_LABELS = frozenset({
    "team", "candidate", "party", "group", "seed", "event", "bracket", "round", "match", "game", "nomination", "seat",
})
_V7_FR_EV_TITLE_POSITIVE_WORDS = frozenset({
    "will", "the", "a", "an", "in", "on", "by", "for", "of", "to", "at", "from", "be", "what",
    "above", "below", "over", "under", "near", "price", "prices", "brackets", "close", "closing", "hit", "reach",
    "q1", "q2", "q3", "q4", "h1", "h2", "this", "next", "week", "month", "year", "quarter", "season", "weekend", "day",
    "jan", "january", "feb", "february", "mar", "march", "apr", "april", "may", "jun", "june",
    "jul", "july", "aug", "august", "sep", "sept", "september", "oct", "october", "nov", "november", "dec", "december",
    "usd", "et", "utc", "est", "edt", "crypto", "tokenx",
    "btc", "bitcoin", "eth", "ethereum", "ether", "sol", "solana", "xrp", "ripple", "bnb", "binance",
    "doge", "dogecoin", "hype", "hyperliquid", "avax", "avalanche", "link", "chainlink", "sui",
    "ada", "cardano", "ton", "toncoin", "dot", "polkadot", "near", "apt", "aptos", "arb", "arbitrum",
    "op", "optimism", "ltc", "litecoin", "bch", "cash", "pol", "polygon", "matic", "uni", "uniswap",
    "aave", "pepe", "shib", "shiba", "inu", "wif", "dogwifhat", "trx", "tron", "xlm", "stellar",
    "nvda", "nvidia", "googl", "goog", "google", "alphabet", "pltr", "palantir", "aapl", "apple",
    "tsla", "tesla", "msft", "microsoft", "amzn", "amazon", "meta", "coin", "coinbase", "mstr", "microstrategy",
    "hood", "robinhood", "nflx", "netflix", "amd", "arm", "intc", "intel", "orcl", "oracle",
    "crm", "salesforce", "gs", "goldman", "sachs", "jpm", "jpmorgan", "morgan", "brk", "berkshire", "hathaway",
    "xau", "gold", "xag", "silver", "wti", "crude", "oil", "brent", "ng", "natural", "gas", "gasoline",
    "spy", "spx", "sp500", "qqq", "ndx", "nasdaq", "djia", "dow", "jones", "rut", "russell", "vix",
    "fed", "federal", "reserve", "fomc", "ecb", "boe", "boj", "boc", "rba", "pboc", "central", "bank",
    "cpi", "pce", "gdp", "inflation", "unemployment", "payrolls", "nfp", "nonfarm", "jobless", "claims", "jobs",
    "rate", "rates", "interest", "policy", "funds", "benchmark", "yield", "yields", "treasury",
    "tariff", "tariffs", "recession", "shutdown", "approval", "rating", "turnout", "decision", "meeting",
    "us", "uk", "eu", "eurozone", "united", "states", "china", "chinese", "japan", "japanese", "canada", "canadian",
    "election", "elections", "presidential", "president", "senate", "house", "congress", "bill",
    "trump", "biden", "harris", "vance", "candidate", "party", "nomination", "seat",
    "team", "club", "fc", "squad", "player", "alpha", "beta", "gamma", "event", "events", "market", "markets",
    "game", "match", "series", "championship", "tournament", "cup", "league", "bowl", "finals", "final",
    "round", "bracket", "seed", "group",
})


def _frechet_event_title_ok(m: CanonicalBinaryMarket) -> bool:
    ev_raw = _non_q_ev_title(m)
    if not ev_raw:
        return True
    s = _canon_frechet_desc_text(ev_raw)
    if not s:
        return True
    s = re.sub(r"\?\s*$", "", s).strip()
    if not s:
        return False
    if re.search(r"[%¢\u00bc-\u00be\u2150-\u215e\u00d7\u00b1\u2213\u2264\u2265\u2260\u2248~+*^=<>!;|\(\)\[\]\{\}\"`\\/&#@]", s):
        return False
    s_chk = re.sub(r"\b(jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec)\.(?=\s+\d)", r"\1", s)
    if _V7_TITLE_BAD_RULE_RE.search(s_chk) or _V7_UNSAFE_PAYOUT_MOD_RE.search(s):
        return False
    s_core = re.sub(r"(?<=\d),(?=\d{3}\b)", "", s_chk)
    s_core = re.sub(
        r"(\b(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|"
        r"aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\s+\d{1,2}),(?=\s+\d{4}\b)",
        r"\1",
        s_core,
    )
    s_core = re.sub(r"\$\s*\d+(?:[kmbt])?(?=\W|$)", " TOK_STRIKE ", s_core, flags=re.I)
    s_core = re.sub(r"\s+", " ", s_core).strip()
    if not s_core or not re.fullmatch(r"[A-Za-z0-9\s_'-]+", s_core):
        return False
    words = s_core.split()
    ev_id_l = str(getattr(m, "event_id", "") or "").strip().lower()
    for idx, tok in enumerate(words):
        if tok == "TOK_STRIKE":
            continue
        tok_l = tok.lower()
        prev_l = words[idx - 1].lower() if idx >= 1 else ""
        prev2_l = words[idx - 2].lower() if idx >= 2 else ""
        if tok_l == ev_id_l and ev_id_l and prev_l == "event":
            continue
        if tok.isdigit():
            val = int(tok)
            is_year = 2024 <= val <= 2039 and (
                idx == 0
                or prev_l in _FR_DESC_MONTH_MAP
                or prev_l in {"in", "by", "on", "for", "q1", "q2", "q3", "q4", "h1", "h2", "election", "elections", "decision", "meeting", "finals"}
                or (prev_l.isdigit() and prev2_l in _FR_DESC_MONTH_MAP)
            )
            is_day = 1 <= val <= 31 and prev_l in _FR_DESC_MONTH_MAP
            if not (is_year or is_day):
                return False
            continue
        if "-" in tok_l and tok_l not in _V7_FR_EV_HYPHEN_WORDS:
            return False
        if len(tok_l) == 1 and tok_l.isalpha():
            if tok_l != "a" and prev_l not in _V7_FR_EV_ENTITY_LABELS:
                return False
            continue
        base_l = tok_l[:-2] if tok_l.endswith("'s") else tok_l
        if base_l not in _V7_FR_EV_TITLE_POSITIVE_WORDS:
            return False
    return True


def _frechet_desc_whitelist_ok(m: CanonicalBinaryMarket, *, allow_empty: bool = False) -> bool:
    if not _frechet_event_title_ok(m):
        return False
    git_t = _canon_frechet_desc_text(getattr(m, "group_item_title", "") or "")
    if git_t:
        if re.search(r"[%¢\u00bc-\u00be\u2150-\u215e\u00d7+~^=|]|" + _V7_NONCLOCK_COLON_RATIO_RE + r"|\bpercent(?:age)?\b|(?<!\d/)\b\d+\s*/\s*\d+(?!/\d)|\b\d+(?:\.\d+)?\s*-?\s*(?:for|to)\s*-?\s*\d+(?:\.\d+)?\b|(?:(?:^|\W)x\s*\d+(?:\.\d+)?(?=\W|$)|\b(?:[1-9]\d*(?:\.\d+)?|0\.\d+)\s*x[a-z]*\b|(?<!\b0)(?<=\d)x\s*\d+(?:\.\d+)?(?![a-z])|\u00d7)", git_t, re.I) or _V7_UNSAFE_PAYOUT_MOD_RE.search(git_t):
            return False
        is_small_crypto_strike = False
        if re.search(r"\$\s*\d+\.\d+\b", git_t):
            q_cn = _canon_frechet_desc_text(m.question)
            if not (re.search(r"\$\s*0\.\d+\b", git_t) and re.search(r"\b(?:doge|dogecoin|xrp|ripple|ada|cardano|trx|shib|xlm|pepe|wif)\b", q_cn) and re.search(r"\b(?:hit|reach|touch|exceed|above|below|over|under)\b\s*" + re.escape(git_t.strip()), q_cn)):
                return False
            is_small_crypto_strike = True
        git_chk = re.sub(r"\b(jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec)\.(?=\s+\d)", r"\1", git_t).rstrip("? ")
        if not is_small_crypto_strike and _V7_TITLE_BAD_RULE_RE.search(git_chk):
            return False
        git_core = re.sub(r"(?<=\d),(?=\d{3}\b)", "", git_chk)
        if is_small_crypto_strike:
            git_core = re.sub(r"\$\s*0\.\d+(?=\W|$)", " TOK_STRIKE ", git_core)
        else:
            git_core = re.sub(r"\$\s*\d+(?:[kmbt])?(?=\W|$)", " TOK_STRIKE ", git_core, flags=re.I)
        git_core = re.sub(r"\s+", " ", git_core).strip()
        if not git_core or not re.fullmatch(r"[A-Za-z0-9\s_'-]+", git_core):
            return False
        for gtok in git_core.split():
            if gtok == "TOK_STRIKE":
                continue
            if gtok.lower() not in _V7_FR_EV_TITLE_POSITIVE_WORDS:
                return False
    desc_raw = str(getattr(m, "description", "") or "").strip()
    if not desc_raw:
        return allow_empty
    s = re.sub(r"https?://\S+", " url ", _canon_frechet_desc_text(desc_raw))
    q_norm = _strip_lead_modal(re.sub(r"\s+", " ", re.sub(r"[^\w\s%$.:-]", " ", _canon_frechet_desc_text(m.question))).strip())
    for raw_cl in re.split(r"\.(?!\d)|[!?;\n]+", s):
        cl = re.sub(r"\s+", " ", raw_cl).strip(" ,:")
        if not cl:
            continue
        if _V7_CANON_CANCEL_BOILERPLATE_RE.match(cl):
            continue
        cl_q = _strip_lead_modal(re.sub(r"\s+", " ", re.sub(r"[^\w\s%$.:-]", " ", cl)).strip())
        if q_norm and cl_q == q_norm:
            continue
        cl_u = re.sub(r"\b(btc|eth|sol|xrp|doge|bnb|hype|avax|link|sui|ada|ton|dot|near|apt|arb|op|ltc|bch|pol|matic|uni|aave|pepe|shib|wif|trx|xlm|xau|xag)\s*/\s*(usd[tc]?)\b", r"\2", cl)
        if re.search(r"[%¢$\u00bc-\u00be\u2150-\u215e/]|" + _V7_NONCLOCK_COLON_RATIO_RE + r"|\b\d+(?:\.\d+)?\s*-?\s*(?:for|to)\s*-?\s*\d+(?:\.\d+)?\b|(?<!\d/)\b\d+\s*/\s*\d+(?!/\d)|(?:(?:^|\W)x\s*\d+(?:\.\d+)?(?=\W|$)|\b(?:[1-9]\d*(?:\.\d+)?|0\.\d+)\s*x[a-z]*\b|(?<!\b0)(?<=\d)x\s*\d+(?:\.\d+)?(?![a-z])|\u00d7)", cl_u):
            return False
        toks = re.findall(r"[a-z0-9']+", cl_u)
        if not toks:
            continue
        for tok in toks:
            if tok not in _V7_FR_ORACLE_WHITELIST_WORDS:
                return False
    return True


def _strike_cohort_desc_whitelist_ok(m: CanonicalBinaryMarket, *, unit_tag: str = "UNSPECIFIED") -> bool:
    ev_t_sc = _canon_frechet_desc_text(_non_q_ev_title(m))
    if ev_t_sc:
        ev_chk = re.sub(r"\b(jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec)\.(?=\s+\d)", r"\1", ev_t_sc).rstrip("? ")
        if _V7_TITLE_BAD_RULE_RE.search(ev_chk) and not (unit_tag == "PCT" and not _V7_TITLE_BAD_RULE_RE.search(re.sub(r"%|\bpercent(?:age)?\b", " ", ev_chk))):
            return False
    for title_fld in (_non_q_ev_title(m), getattr(m, "group_item_title", "") or ""):
        tf_s = _canon_frechet_desc_text(title_fld)
        if not tf_s:
            continue
        if re.search(r"[¢\u00bc-\u00be\u2150-\u215e]|(?<!\d/)\b\d+\s*/\s*\d+(?!/\d)|(?:(?:\bx|(?<!\b0)(?<=\d)x|\u00d7)\s*\d+(?:\.\d+)?(?![a-z])|\b\d+(?:\.\d+)?\s*(?:x(?![a-z])|\u00d7))", tf_s):
            return False
        if unit_tag != "PCT" and re.search(r"%|\bpercent(?:age)?\b", tf_s):
            return False
    desc_raw = str(getattr(m, "description", "") or "").strip()
    if not desc_raw:
        return True
    s = _canon_frechet_desc_text(desc_raw)
    if unit_tag != "PCT" and re.search(r"%|\bpercent(?:age)?\b", s):
        return False
    _num_v = r"\$?-?\d[\d,]*(?:\.\d+)?(?:\s*(?:trillion|billion|million|thousand|[kmbt]|%))?"
    _comp_v = (
        rf"(?:at\s+least|>=|>|at\s+most|<=|<|strictly\s+(?:less\s+than|below|under|greater\s+than|above|over|higher\s+than|lower\s+than)|"
        rf"(?:less|lower|greater|higher|more)\s+than(?:\s+or\s+equal\s+to)?|above|below|over|under|between)\s*{_num_v}"
        rf"(?:\s*(?:and|to|-)\s*(?:(?:strictly\s+)?(?:less\s+than|below|under|at\s+most|<=|<)|at\s+least|>=|>)\s*{_num_v})?"
    )
    for raw_cl in re.split(r"\.(?!\d)|[!?;\n]+", s):
        cl = re.sub(r"\s+", " ", raw_cl).strip(" ,:")
        if not cl:
            continue
        if _V7_CANON_CANCEL_BOILERPLATE_RE.match(cl):
            continue
        if re.match(r"^if\s+price\s+falls\s+exactly\s+between\s+two\s+brackets(?:,|\s)+it\s+resolves\s+to\s+the\s+higher(?:\s+range)?\s+bracket$", cl):
            continue
        if re.match(rf"^(?:(?:upper|lower)\s+bound\s+)?{_comp_v}(?:\s*\[[lu,\s]+[\]\)])?$", cl):
            continue
        if re.match(rf"^(?:excluding\s+{_num_v}|inclusive\s+of\s+both\s+endpoints|resolves?\s+no\s+otherwise|(?:below|above)\s+{_num_v}\s+resolves?\s+no)$", cl):
            continue
        if re.match(rf"^(?:(?:this\s+market\s+)?(?:will\s+)?(?:resolv(?:e|es|ed)|settl(?:e|es|ed))\s+(?:to\s+|as\s+)?yes\s+if\s+(?:price\s+is\s+)?{_comp_v})$", cl):
            continue
        cl_u = re.sub(r"https?://\S+", " url ", cl)
        cl_u = re.sub(r"\b(btc|eth|sol|xrp|doge|bnb|hype|avax|link|sui|ada|ton|dot|near|apt|arb|op|ltc|bch|pol|matic|uni|aave|pepe|shib|wif|trx|xlm|xau|xag)\s*/\s*(usd[tc]?)\b", r"\2", cl_u)
        cl_u = re.sub(r"\b(?:on\s+)?(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\s+\d{1,2}(?:st|nd|rd|th)?(?:,?\s*20\d{2})?\b", " ", cl_u)
        cl_u = re.sub(r"\b(?:at\s+)?\d{1,2}:\d{2}(?::\d{2})?(?:\s*[ap]m)?\b", " ", cl_u)
        if re.search(r"[%¢$\u00bc-\u00be\u2150-\u215e/]|(?<!\d/)\b\d+\s*/\s*\d+(?!/\d)|(?:(?:\bx|(?<!\b0)(?<=\d)x|\u00d7)\s*\d+(?:\.\d+)?(?![a-z])|\b\d+(?:\.\d+)?\s*(?:x(?![a-z])|\u00d7))", cl_u):
            return False
        toks = re.findall(r"[a-z0-9']+", cl_u)
        for tok in toks:
            if tok not in _V7_STRIKE_ORACLE_WHITELIST_WORDS:
                return False
    return True


def _has_unsafe_payout_or_half_tie_clause(m: CanonicalBinaryMarket, *, allow_range_tie: bool = False) -> bool:
    for raw in (m.question, m.group_item_title, _non_q_ev_title(m), m.description):
        s = _canon_frechet_desc_text(raw)
        if not s:
            continue
        chunks: List[str] = [p.group(1).strip() for p in re.finditer(r"\(([^)]+)\)", s) if p.group(1).strip()]
        chunks.extend(c.strip() for c in re.split(r"\.(?!\d)|[!?\n;]+", s) if c.strip())
        for cl in chunks:
            if _V7_CANON_CANCEL_BOILERPLATE_RE.match(cl):
                continue
            if allow_range_tie and "if price falls exactly between two brackets" in cl:
                continue
            cl_c = re.sub(r"\b(?:exact(?:ly)?\s+)?\$?\s*0\.50\b(?=\s*(?:or\s+(?:higher|above|more|greater|lower|below|less)|and\b|to\b|[-–—]))", " <k> ", cl)
            if _V7_UNSAFE_PAYOUT_MOD_RE.search(cl_c):
                return True
    return False


def _event_title_parity_issues(markets: Sequence[CanonicalBinaryMarket]) -> Tuple[str, ...]:
    issues: List[str] = []
    if len({_extract_frechet_desc_temporal_sig(_non_q_ev_title(m)) for m in markets}) > 1:
        issues.append("EVENT_TITLE_TEMPORAL_MISMATCH")
    if len({_extract_frechet_desc_rule_sig(_non_q_ev_title(m)) for m in markets}) > 1:
        issues.append("EVENT_TITLE_RULE_MISMATCH")
    ev_titles = [_non_q_ev_title(m) for m in markets]
    non_empty_ev_sigs = {_norm_ev_title_tokens(et) for et in ev_titles if et}
    if len(non_empty_ev_sigs) > 1:
        issues.append("EVENT_TITLE_SCOPE_MISMATCH")
    elif len(non_empty_ev_sigs) == 1 and any(not et for et in ev_titles):
        ev_toks = set(next(iter(non_empty_ev_sigs)))
        for m, et in zip(markets, ev_titles):
            if not et:
                qd_toks = set(_norm_ev_title_tokens(f"{m.question} {m.description}"))
                if ev_toks - qd_toks:
                    issues.append("EVENT_TITLE_SCOPE_MISMATCH")
                    break
    return tuple(issues)


def _frechet_description_parity_issues(markets: Sequence[CanonicalBinaryMarket]) -> Tuple[str, ...]:
    issues: List[str] = []
    if len({_extract_frechet_desc_clause_set(m) for m in markets}) > 1:
        issues.append("DESCRIPTION_CLAUSE_MISMATCH")
    def _non_q_desc(m: CanonicalBinaryMarket) -> str:
        return " . ".join(_extract_frechet_desc_clause_set(m))
    if len({_extract_frechet_desc_temporal_sig(_non_q_desc(m)) for m in markets}) > 1:
        issues.append("DESCRIPTION_TEMPORAL_MISMATCH")
    if len({_extract_frechet_desc_rule_sig(_non_q_desc(m)) for m in markets}) > 1:
        issues.append("DESCRIPTION_RULE_MISMATCH")
    issues.extend(_event_title_parity_issues(markets))
    return tuple(issues)


def _rule_compatibility_issues(markets: Sequence[CanonicalBinaryMarket], *, check_desc_parity: bool = False) -> Tuple[str, ...]:
    issues: List[str] = []
    if any(m.is_d001_disputed_quarantined() for m in markets):
        issues.append("D001_FROZEN_DISPUTED_KMIA")
    if any(m.closed_or_archived or not m.is_standard_yes_no for m in markets):
        issues.append("INACTIVE_OR_NON_BINARY_MARKET")
    if any(
        bool(m.neg_risk_augmented)
        or bool(m.is_other_outcome)
        or bool(m.is_placeholder_outcome)
        or not bool(m.enable_order_book)
        or not bool(m.accepting_orders)
        for m in markets
    ):
        issues.append("AUGMENTED_PLACEHOLDER_OR_DISABLED_ORDERBOOK")
    auths = {_frechet_authority_sig(m) for m in markets}
    if len(auths) > 1:
        issues.append(f"RESOLUTION_AUTHORITY_MISMATCH:{'+'.join(sorted(auths))}")

    crypto_feeds: set[str] = set()
    crypto_cadences: set[str] = set()
    for m in markets:
        f_tag, c_tag = _extract_crypto_oracle_and_cadence_tags(m)
        if f_tag == "CONFLICTING_CRYPTO_ORACLE":
            issues.append("CONFLICTING_CRYPTO_ORACLE_WITHIN_MARKET")
        elif f_tag:
            crypto_feeds.add(f_tag)
        if c_tag:
            crypto_cadences.add(c_tag)
    if len(crypto_feeds) > 1:
        issues.append(f"CRYPTO_ORACLE_MISMATCH:{'+'.join(sorted(crypto_feeds))}")
    if len(crypto_cadences) > 1 and crypto_feeds:
        issues.append(f"CRYPTO_CADENCE_MISMATCH:{'+'.join(sorted(crypto_cadences))}")

    parsed_by_asset: Dict[str, List[ParsedStrikeContract]] = {}
    for m in markets:
        ps = parse_strike_contract(m)
        if ps is not None and ps.asset_key:
            parsed_by_asset.setdefault(ps.asset_key, []).append(ps)
    for asset_k, ps_list in parsed_by_asset.items():
        if len(ps_list) >= 2:
            obs_set = {p.obs_mode for p in ps_list if p.obs_mode != "UNSPECIFIED_OBS"}
            if len(obs_set) > 1:
                issues.append(f"STRIKE_OBS_MODE_MISMATCH:{asset_k}:{'+'.join(sorted(obs_set))}")
            ora_set = {p.oracle_feed for p in ps_list if p.oracle_feed != "UNSPECIFIED_ORACLE"}
            if len(ora_set) > 1:
                issues.append(f"STRIKE_ORACLE_FEED_MISMATCH:{asset_k}:{'+'.join(sorted(ora_set))}")
    qd_obs_set = {_extract_frechet_obs_mode(f"{m.question} {m.description} {_non_q_ev_title(m)}", m.group_item_title) for m in markets}
    desc_obs_set = {_extract_frechet_obs_mode(f"{m.description} {_non_q_ev_title(m)}", m.group_item_title) for m in markets}
    non_unspec_qd_obs = {o for o in qd_obs_set if o != "UNSPECIFIED_OBS"}
    if "AMBIGUOUS" in qd_obs_set or "AMBIGUOUS" in desc_obs_set or len(non_unspec_qd_obs) > 1 or len(desc_obs_set) > 1:
        issues.append(f"OBS_MODE_MISMATCH:{'+'.join(sorted(qd_obs_set | desc_obs_set))}")
    if any(not _v7_4field_assets_consistent(m) for m in markets):
        issues.append("ASSET_4FIELD_CONFLICT")
    metric_set = {
        _extract_frechet_metric_kind(
            f"{m.group_item_title} {m.description} {_non_q_ev_title(m)}"
            if check_desc_parity
            else f"{m.question} {m.group_item_title} {m.description} {_non_q_ev_title(m)}"
        )
        for m in markets
    }
    if "AMBIGUOUS" in metric_set or len(metric_set) > 1:
        issues.append(f"METRIC_KIND_MISMATCH:{'+'.join(sorted(metric_set))}")
    if len({_extract_frechet_desc_scope_sig(f"{m.group_item_title} {m.description} {_non_q_ev_title(m)}") for m in markets}) > 1:
        issues.append("DESCRIPTION_SCOPE_MISMATCH")
    if check_desc_parity:
        issues.extend(_frechet_description_parity_issues(markets))
    else:
        issues.extend(_event_title_parity_issues(markets))
    if len({str(getattr(m, "resolved_by", "") or "").strip() for m in markets}) > 1:
        issues.append("RESOLVED_BY_MISMATCH")

    excs = [set(extract_exception_clause_signature(m)) for m in markets]
    for i in range(len(excs)):
        for j in range(i + 1, len(excs)):
            if ("EXCLUDES_INTERIM_ACTING" in excs[i] and "INCLUDES_INTERIM_ACTING" in excs[j]) or (
                "INCLUDES_INTERIM_ACTING" in excs[i] and "EXCLUDES_INTERIM_ACTING" in excs[j]
            ):
                issues.append("INTERIM_ACTING_OFFICEHOLDER_MISMATCH")
                break
    cancel_tags = {str(m.cancel_rule_tag or "").strip().upper() for m in markets}
    bad_cancel = sorted(t for t in cancel_tags if t in {"VOID_REFUND", "DIVERGENT", "CANCEL_RESOLVES_NEITHER"})
    if bad_cancel:
        issues.append(f"UNSAFE_CANCEL_RULE_TAG:{'+'.join(bad_cancel)}")
    if len(cancel_tags) > 1:
        issues.append(f"ASYMMETRIC_CANCEL_RULE_TAG:{'+'.join(sorted(cancel_tags))}")
    if len({bool(m.neg_risk) for m in markets}) > 1:
        issues.append("ASYMMETRIC_NEGRISK_SLATE")
    fb_vals = {str(getattr(m, "fallback_resolution_type", "") or "").strip().lower() for m in markets}
    fb_non_empty = {v for v in fb_vals if v}
    if len(fb_non_empty) > 1:
        issues.append(f"FALLBACK_RESOLUTION_MISMATCH:{'+'.join(sorted(v.upper() for v in fb_non_empty))}")
    elif fb_non_empty and "" in fb_vals and any(k in fb_non_empty for k in ("none", "equal_split")):
        issues.append(
            f"FALLBACK_RESOLUTION_MISMATCH:{'+'.join(sorted((v or 'UNSPECIFIED').upper() for v in fb_vals))}"
        )
    end_ts_vals = [
        float(m.end_ts)
        for m in markets
        if getattr(m, "end_ts", None) is not None
        and math.isfinite(float(m.end_ts))
        and float(m.end_ts) > 0.0
    ]
    if end_ts_vals:
        if len(end_ts_vals) != len(markets):
            issues.append("END_TS_MISSING_OR_INVALID")
        elif max(end_ts_vals) - min(end_ts_vals) > 60.0:
            issues.append("END_TS_CUTOFF_MISMATCH")
    tzs = {
        extract_timezone_signature(m)[0]
        for m in markets
    }
    if any(t.startswith("CONFLICTING_TZ") for t in tzs) or len(tzs) > 1:
        issues.append(f"TIMEZONE_MISMATCH:{'+'.join(sorted(tzs))}")
    return tuple(dict.fromkeys(issues))


def detect_frechet_hoeffding_polytopes(
    specs: Sequence[FrechetTripleSpec],
    books: Mapping[str, InstrumentOrderBook],
    *,
    verifier: Optional[UniversalArbVerifier] = None,
    holdings: Optional[Mapping[str, InventoryHolding]] = None,
) -> List[PolytopeCandidateResult]:
    """
    Detects and verifies Fréchet-Hoeffding conjunction (`A&B`), disjunction (`A|B`), and
    Bayes-partition (`A, B, A&B, A&!B`) arbitrage opportunities using the Marginal Polytope
    LP + Frank-Wolfe solver + `UniversalArbVerifier` proof engine.

    Rejects rule-mismatched triples (`CLASS_D`) and respects asymmetric partial-void traps.
    """
    ver = verifier or UniversalArbVerifier()
    results: List[PolytopeCandidateResult] = []

    for sp in specs:
        mkts_bin: List[CanonicalBinaryMarket] = [sp.market_a, sp.market_b, sp.market_joint]
        if sp.market_complement_joint is not None:
            mkts_bin.append(sp.market_complement_joint)
        if any((getattr(m, "group_item_title", "") or "").strip() and (getattr(m, "group_item_title", "") or "").strip().lower() not in str(m.question or "").lower() for m in mkts_bin):
            continue
        if any(
            str(m.cancel_rule_tag or "").strip().upper() not in {"50_50", "NEGRISK_NO", "NEGRISK_YES", "CANCEL_RESOLVES_YES", "CANCEL_RESOLVES_NO", "ATOMIC_COHORT"}
            or (not m.neg_risk and str(m.cancel_rule_tag or "").strip().upper() == "50_50" and not str(getattr(m, "event_id", "") or "").strip())
            for m in mkts_bin
        ):
            continue
        if any(_has_unsafe_payout_or_half_tie_clause(m, allow_range_tie=False) or not _frechet_desc_whitelist_ok(m, allow_empty=True) for m in mkts_bin):
            continue
        issues = _rule_compatibility_issues(mkts_bin, check_desc_parity=True)
        if issues:
            continue

        cancel_tags = {str(m.cancel_rule_tag or "").strip().upper() for m in mkts_bin}
        nr_ids = {str(m.neg_risk_market_id or "").strip() for m in mkts_bin}
        true_atomic = (
            bool(sp.same_event_atomic_void)
            and len(cancel_tags) == 1
            and (
                all(not m.neg_risk for m in mkts_bin)
                or (all(m.neg_risk for m in mkts_bin) and len(nr_ids) == 1 and "" not in nr_ids)
            )
        )

        poly_mkts: List[PolytopeMarketSpec] = []
        for m in mkts_bin:
            nr_gid = str(m.neg_risk_market_id or "").strip()
            is_nr_ok = bool(
                true_atomic
                and m.neg_risk
                and nr_gid
                and not m.neg_risk_augmented
                and not m.is_other_outcome
                and not m.is_placeholder_outcome
            )
            poly_mkts.append(
                PolytopeMarketSpec(
                    market_id=m.market_id,
                    yes_token_id=m.yes_token_id,
                    no_token_id=m.no_token_id,
                    is_negrisk=is_nr_ok,
                    negrisk_group_id=(nr_gid if is_nr_ok else ""),
                    cancel_rule_tag=(
                        m.cancel_rule_tag
                        if str(m.cancel_rule_tag).strip().upper() == "DIVERGENT"
                        else ("ATOMIC_COHORT" if true_atomic else m.cancel_rule_tag)
                    ),
                    expected_lockup_hours=max(0.25, m.lockup_hours_estimate[0]),
                    worst_case_lockup_hours=max(0.5, m.lockup_hours_estimate[1]),
                    label=m.group_item_title or m.question[:32],
                    neg_risk_augmented=bool(m.neg_risk_augmented),
                    is_other_outcome=bool(m.is_other_outcome),
                    is_placeholder_outcome=bool(m.is_placeholder_outcome),
                )
            )

        partial_void = not true_atomic
        if sp.relation_kind == "CONJUNCTION":
            states = build_frechet_conjunction_states(
                yes_a=sp.market_a.yes_token_id,
                no_a=sp.market_a.no_token_id,
                yes_b=sp.market_b.yes_token_id,
                no_b=sp.market_b.no_token_id,
                yes_ab=sp.market_joint.yes_token_id,
                no_ab=sp.market_joint.no_token_id,
                include_simultaneous_void_50_50=True,
                include_independent_partial_void=partial_void,
                conditional_void_if_not_b=sp.conditional_void_if_not_b,
            )
        elif sp.relation_kind == "DISJUNCTION":
            states = build_frechet_disjunction_states(
                yes_a=sp.market_a.yes_token_id,
                no_a=sp.market_a.no_token_id,
                yes_b=sp.market_b.yes_token_id,
                no_b=sp.market_b.no_token_id,
                yes_aorb=sp.market_joint.yes_token_id,
                no_aorb=sp.market_joint.no_token_id,
                include_simultaneous_void_50_50=True,
                include_independent_partial_void=partial_void,
            )
        elif sp.relation_kind == "BAYES_PARTITION" and sp.market_complement_joint is not None:
            states = build_bayes_conditional_partition_states(
                yes_a=sp.market_a.yes_token_id,
                no_a=sp.market_a.no_token_id,
                yes_b=sp.market_b.yes_token_id,
                no_b=sp.market_b.no_token_id,
                yes_ab=sp.market_joint.yes_token_id,
                no_ab=sp.market_joint.no_token_id,
                yes_anotb=sp.market_complement_joint.yes_token_id,
                no_anotb=sp.market_complement_joint.no_token_id,
                include_simultaneous_void_50_50=True,
                include_independent_partial_void=partial_void,
            )
        else:
            continue

        solved = solve_marginal_polytope_arb(
            component_id=f"FRECHET_{sp.relation_kind}_{sp.spec_id}",
            markets=poly_mkts,
            books=books,
            states=states,
            verifier=ver,
            holdings=holdings,
            compute_frank_wolfe=True,
            try_minimal_2leg_projection=True,
        )
        results.extend(solved)

    results.sort(
        key=lambda r: (
            0 if not r.proof.d007_sub500_multileg_quarantine else 1,
            -r.proof.capital_efficiency_bps_per_hr,
            -r.proof.four_value_ledger.executable_l2_net_usd,
        )
    )
    return results


# ---------------------------------------------------------------------------
# 3. M-Bucket Contiguous Interval-Partition Covers (`>= 2` ranges + tails)
# ---------------------------------------------------------------------------


def _eval_strike_on_x(ps: ParsedStrikeContract, x: float) -> float:
    """Exact indicator payout `1{x in event}` for `ParsedStrikeContract`."""
    if ps.comparator == "GTE":
        return 1.0 if x >= ps.strike_low - 1e-12 else 0.0
    if ps.comparator == "GT":
        return 1.0 if x > ps.strike_low + 1e-12 else 0.0
    if ps.comparator == "LTE":
        return 1.0 if x <= ps.strike_low + 1e-12 else 0.0
    if ps.comparator == "LT":
        return 1.0 if x < ps.strike_low - 1e-12 else 0.0
    if ps.comparator == "RANGE" and ps.strike_high is not None:
        lo_ok = (x >= ps.strike_low - 1e-12) if ps.lower_inclusive else (x > ps.strike_low + 1e-12)
        hi_ok = (x <= ps.strike_high + 1e-12) if ps.upper_inclusive else (x < ps.strike_high - 1e-12)
        return 1.0 if (lo_ok and hi_ok) else 0.0
    return 0.0


def _sample_points_for_contracts(contracts: Sequence[ParsedStrikeContract], *, is_integer_domain: bool = False) -> List[float]:
    """Generates exhaustive witness domain points covering every boundary, epsilon interior, and tails."""
    pts: set[float] = set()
    vals: List[float] = []
    for c in contracts:
        low_f = float(c.strike_low)
        if math.isfinite(low_f):
            vals.append(low_f)
        if c.strike_high is not None:
            high_f = float(c.strike_high)
            if math.isfinite(high_f):
                vals.append(high_f)
    uniq = sorted(set(vals))
    if not uniq:
        return [0.0]

    step_span = max(1.0, abs(uniq[-1] - uniq[0]))
    eps = 0.001 if is_integer_domain else min(1e-4, step_span * 1e-5)
    pts.add(uniq[0] - max(1.0, abs(uniq[0]) * 0.1 + 1.0))
    pts.add(uniq[-1] + max(1.0, abs(uniq[-1]) * 0.1 + 1.0))
    for v in uniq:
        pts.add(v)
        if is_integer_domain:
            pts.add(round(v - 1.0, 6))
            pts.add(round(v + 1.0, 6))
        else:
            pts.add(v - eps)
            pts.add(v + eps)
    for i in range(len(uniq) - 1):
        mid = 0.5 * (uniq[i] + uniq[i + 1])
        if math.isfinite(mid):
            pts.add(round(mid) if is_integer_domain else mid)
    return sorted(pts)


def verify_contiguous_interval_cover(
    contracts: Sequence[ParsedStrikeContract],
    *,
    is_integer_domain: bool = False,
    include_independent_partial_void: bool = True,
) -> Tuple[bool, str, Tuple[StateSpec, ...]]:
    """
    Verifies whether a collection of same-cohort contracts forms a contiguous exhaustive or
    exact partition-cover system (`sum == 1` everywhere, or disjoint contiguous sub-blocks whose
    LP states include every boundary, interior, gap, and `50-50` cancellation witness point).

    Explicitly catches:
      - Uncovered gaps (e.g., `<= 99,000` vs `[100,000, 105,000]` missing `(99k, 100k)` when continuous!),
      - Double-covered boundaries (`[L, K]` + `[K, U]` on closed endpoints!).
      - Independent single-market `50-50` partial voids when `include_independent_partial_void=True`.
    """
    if len(contracts) < 2:
        return False, "TOO_FEW_CONTRACTS", ()

    sample_x = _sample_points_for_contracts(contracts, is_integer_domain=is_integer_domain)
    states: List[StateSpec] = []
    seen_vectors: set[Tuple[float, ...]] = set()

    for idx, x in enumerate(sample_x):
        vec = tuple(_eval_strike_on_x(c, x) for c in contracts)
        if vec in seen_vectors:
            continue
        seen_vectors.add(vec)
        payouts: Dict[str, float] = {}
        for c, val in zip(contracts, vec):
            payouts[c.market.yes_token_id] = val
            payouts[c.market.no_token_id] = 1.0 - val
        states.append(
            StateSpec(
                state_id=f"DOM_X_{idx}_{x:g}",
                instrument_payouts=payouts,
                description=f"Domain point x={x:g}",
            )
        )

    # Also add mutual simultaneous void state respecting NEGRISK_NO / NEGRISK_YES vs 50-50 rules
    def _contract_void_yes(c: ParsedStrikeContract) -> float:
        tag = str(c.market.cancel_rule_tag or "").strip().upper()
        if tag in {"NEGRISK_YES", "CANCEL_RESOLVES_YES"}:
            return 1.0
        if tag in {"NEGRISK_NO", "CANCEL_RESOLVES_NO", "CANCEL_RESOLVES_NEITHER"} or (
            bool(c.market.neg_risk) and tag in {"", "50_50"}
        ):
            return 1.0 if bool(c.market.is_other_outcome) else 0.0
        return 0.5

    void_vec = tuple(_contract_void_yes(c) for c in contracts)
    all_half_void = all(abs(v - 0.5) <= 1e-9 for v in void_vec)
    seen_vectors.add(void_vec)
    void_p: Dict[str, float] = {}
    for c, vy in zip(contracts, void_vec):
        void_p[c.market.yes_token_id] = vy
        void_p[c.market.no_token_id] = 1.0 - vy
    states.append(
        StateSpec(
            state_id="DOM_VOID_50_50" if all_half_void else "DOM_VOID_NEGRISK",
            instrument_payouts=void_p,
            probability=0.0,
            is_edge_or_void_state=True,
        )
    )

    if include_independent_partial_void:
        dom_only = [st for st in states if not st.is_edge_or_void_state]
        n_c = len(contracts)
        units_map: Dict[str, List[int]] = {}
        for idx_c, c in enumerate(contracts):
            gid_c = str(c.market.neg_risk_market_id or "").strip()
            tag_c = str(c.market.cancel_rule_tag or "").strip().upper()
            if bool(c.market.neg_risk) and gid_c and not bool(c.market.neg_risk_augmented) and tag_c != "DIVERGENT":
                u_key = f"NR:{gid_c}"
            else:
                u_key = f"M:{idx_c}"
            units_map.setdefault(u_key, []).append(idx_c)
        units = list(units_map.values())
        has_divergent_any = any(str(c.market.cancel_rule_tag or "").strip().upper() == "DIVERGENT" for c in contracts)
        pv_idx = 0

        def _emit_pv(p_vec: Tuple[float, ...]) -> None:
            nonlocal pv_idx
            if p_vec in seen_vectors:
                return
            seen_vectors.add(p_vec)
            pv_idx += 1
            pv_p: Dict[str, float] = {}
            for c, val in zip(contracts, p_vec):
                pv_p[c.market.yes_token_id] = val
                pv_p[c.market.no_token_id] = 1.0 - val
            states.append(
                StateSpec(
                    state_id=f"DOM_PARTIAL_VOID_{pv_idx}",
                    instrument_payouts=pv_p,
                    probability=0.0,
                    is_edge_or_void_state=True,
                )
            )

        # Pass 1: Single-unit & single-contract perturbations FIRST
        for st in dom_only:
            base_vec = tuple(float(st.instrument_payouts[c.market.yes_token_id]) for c in contracts)
            if len(units) >= 2:
                for u_members in units:
                    u_set = set(u_members)
                    _emit_pv(tuple(void_vec[j] if j in u_set else base_vec[j] for j in range(n_c)))
            for k in range(n_c):
                _emit_pv(base_vec[:k] + (void_vec[k],) + base_vec[k + 1 :])
                if has_divergent_any:
                    _emit_pv(base_vec[:k] + (0.5,) + base_vec[k + 1 :])

        # Pass 2: Complement-of-unit & n_c <= 6 complement-of-contract perturbations
        for st in dom_only:
            base_vec = tuple(float(st.instrument_payouts[c.market.yes_token_id]) for c in contracts)
            if len(units) >= 2:
                for u_members in units:
                    u_set = set(u_members)
                    _emit_pv(tuple(base_vec[j] if j in u_set else void_vec[j] for j in range(n_c)))
            if n_c <= 6:
                for k in range(n_c):
                    _emit_pv(tuple(base_vec[j] if j == k else void_vec[j] for j in range(n_c)))

        # Pass 3: Multi-unit subset voids for 4 <= len(units) <= 6
        if 4 <= len(units) <= 6:
            for st in dom_only:
                base_vec = tuple(float(st.instrument_payouts[c.market.yes_token_id]) for c in contracts)
                for mask in range(1, (1 << len(units)) - 1):
                    if bin(mask).count("1") in (1, len(units) - 1):
                        continue
                    void_idx_set = {j for ui in range(len(units)) if (mask >> ui) & 1 for j in units[ui]}
                    _emit_pv(tuple(void_vec[j] if j in void_idx_set else base_vec[j] for j in range(n_c)))

    # Check for uncovered interior gaps across the finite strike span
    finite_strikes = [float(c.strike_low) for c in contracts if math.isfinite(float(c.strike_low))] + [
        float(c.strike_high) for c in contracts if c.strike_high is not None and math.isfinite(float(c.strike_high))
    ]
    if len(finite_strikes) >= 2:
        min_k, max_k = min(finite_strikes), max(finite_strikes)
        for x in sample_x:
            if min_k + 1e-9 < x < max_k - 1e-9:
                cov = sum(_eval_strike_on_x(c, x) for c in contracts)
                if cov <= 1e-9:
                    return False, f"UNCOVERED_INTERVAL_GAP_AT_{x:g}", tuple(states)

    # Check if there exists at least one non-trivial identity/implication across witness points
    sums = [sum(st.instrument_payouts[c.market.yes_token_id] for c in contracts) for st in states if not st.is_edge_or_void_state]
    is_exact_partition = bool(sums and all(abs(s - 1.0) <= 1e-9 for s in sums))
    tag = "EXACT_PARTITION" if is_exact_partition else "MULTI_BRACKET_POLYTOPE"
    return True, tag, tuple(states)


def detect_m_bucket_interval_partition_arbs(
    markets: Sequence[CanonicalBinaryMarket],
    books: Mapping[str, InstrumentOrderBook],
    *,
    verifier: Optional[UniversalArbVerifier] = None,
    holdings: Optional[Mapping[str, InventoryHolding]] = None,
    now_ts: Optional[float] = None,
    is_integer_domain: bool = False,
    max_contracts_per_cohort: int = 18,
) -> List[PolytopeCandidateResult]:
    """
    Detects multi-bucket (`M >= 3` markets) arbitrage across strike/bracket cohorts:
      - Range buckets + Upper Tail == Cumulative Upper Tail (`[K1,K2) + [K2,K3) + >=K3 == >=K1`)
      - Lower Tail + Range buckets + Upper Tail == `$1.00` complete set (`<K1 + sum([Ki, Ki+1)) + >=KM == 1`)
      - Overlapping nested ranges (`[K1, K3] = [K1, K2) + [K2, K3]`)

    Rejects oracle/observation-mode (`Touch` vs `Close`), timezone, cutoff, or continuous
    boundary gaps via exact domain sampling inside `verify_contiguous_interval_cover`.
    """
    ver = verifier or UniversalArbVerifier()
    now_f = float(now_ts) if (now_ts is not None and math.isfinite(float(now_ts))) else None
    parsed: List[ParsedStrikeContract] = []
    for m in markets:
        if (
            m.closed_or_archived
            or m.is_d001_disputed_quarantined()
            or not m.is_standard_yes_no
            or not m.enable_order_book
            or not m.accepting_orders
            or m.neg_risk_augmented
            or m.is_other_outcome
            or m.is_placeholder_outcome
            or str(m.cancel_rule_tag or "").strip().upper() not in {
                "50_50", "NEGRISK_NO", "NEGRISK_YES",
                "CANCEL_RESOLVES_NO", "CANCEL_RESOLVES_YES", "ATOMIC_COHORT",
            }
            or (not m.neg_risk and str(m.cancel_rule_tag or "").strip().upper() == "50_50" and not str(getattr(m, "event_id", "") or "").strip())
        ):
            continue
        if now_f is not None and m.end_ts is not None and math.isfinite(float(m.end_ts)) and float(m.end_ts) <= now_f:
            continue
        ps = parse_strike_contract(m)
        if ps is not None:
            if now_f is not None and ps.cutoff_ts_utc > 0.0 and float(ps.cutoff_ts_utc) <= now_f:
                continue
            parsed.append(ps)

    # Strictly group by full oracle compatibility key so Touch/Close or Binance/Coinbase NEVER mix!
    _mbkt_benign_bound_re = re.compile(r"^(?:upper|lower)\s+bound\s+<pred>(?:\s*[\[\(][lu,\s]+[\]\)])?$")
    _mbkt_benign_trail_res_re = re.compile(r"\.\s+(?:resolves\s+yes\s+if\s+<pred>|(?:upper|lower)\s+bound\s+<pred>(?:\s*[\[\(][lu,\s]+[\]\)])?)\s*$")
    _mbkt_benign_sole_res_re = re.compile(r"^\s*resolves\s+yes\s+if\s+<pred>\s*\.?\s*$")

    def _mbkt_desc_parity_sig(m_obj: CanonicalBinaryMarket) -> Tuple[str, ...]:
        out: List[str] = []
        for cl in _normalize_desc_for_parity(m_obj):
            c = _mbkt_benign_trail_res_re.sub(".", cl).strip()
            if not c or _mbkt_benign_bound_re.match(c) or _mbkt_benign_sole_res_re.match(c):
                continue
            out.append(c)
        return tuple(out)

    cohorts: Dict[Tuple[str, int, str, str, str, str, str, Tuple[str, ...]], List[ParsedStrikeContract]] = {}
    for ps in parsed:
        if ps.obs_mode == "UNSPECIFIED_OBS" or ps.oracle_feed == "UNSPECIFIED_ORACLE":
            continue
        unit_tag = _extract_scalar_unit_tag(ps.market)
        if unit_tag == "AMBIGUOUS_UNIT":
            continue
        if _has_unsafe_payout_or_half_tie_clause(ps.market, allow_range_tie=True) or not _strike_cohort_desc_whitelist_ok(ps.market, unit_tag=unit_tag):
            continue
        day_bkt = int(round(ps.cutoff_ts_utc / 60.0))  # exact 1-minute bucket
        key = (
            ps.asset_key,
            day_bkt,
            ps.metric_kind,
            ps.obs_mode,
            ps.oracle_feed,
            ps.tz_tag,
            unit_tag,
            _mbkt_desc_parity_sig(ps.market),
        )
        cohorts.setdefault(key, []).append(ps)

    results: List[PolytopeCandidateResult] = []
    seen_leg_toks: set[Tuple[str, ...]] = set()
    for key, grp in cohorts.items():
        if len(grp) < 2:
            continue
        # Prioritize cohorts containing at least 1 RANGE bracket plus tails/other ranges
        rngs = sorted([c for c in grp if c.comparator == "RANGE"], key=lambda x: (x.strike_low, x.strike_high or 0.0))
        if rngs:
            others = sorted(
                [c for c in grp if c.comparator != "RANGE"],
                key=lambda x: (x.comparator, x.strike_low),
            )
            sub = (rngs + others)[:max_contracts_per_cohort]
            if len({_mbkt_desc_parity_sig(c.market) for c in sub}) == 1 and not _rule_compatibility_issues([c.market for c in sub]):
                # Never fall back to event_id for NegRisk grouping: require explicit shared neg_risk_market_id!
                nr_mkt_ids = {
                    str(c.market.neg_risk_market_id or "").strip()
                    for c in sub
                    if str(c.market.neg_risk_market_id or "").strip()
                }
                has_divergent = any(str(c.market.cancel_rule_tag).strip().upper() == "DIVERGENT" for c in sub)
                all_valid_nr = (
                    all(
                        bool(c.market.neg_risk)
                        and bool(str(c.market.neg_risk_market_id or "").strip())
                        and not bool(c.market.neg_risk_augmented)
                        for c in sub
                    )
                    and len(nr_mkt_ids) == 1
                )
                is_atomic_group = (not has_divergent) and (
                    all_valid_nr
                    or all(str(c.market.cancel_rule_tag).strip().upper() == "ATOMIC_COHORT" for c in sub)
                )
                ok, tag, states = verify_contiguous_interval_cover(
                    sub,
                    is_integer_domain=is_integer_domain,
                    include_independent_partial_void=(not is_atomic_group),
                )
                if ok and len(states) >= 2:
                    poly_mkts: List[PolytopeMarketSpec] = []
                    for c in sub:
                        c_nr_gid = str(c.market.neg_risk_market_id or "").strip()
                        c_nr_ok = bool(
                            c.market.neg_risk
                            and c_nr_gid
                            and not c.market.neg_risk_augmented
                            and not c.market.is_other_outcome
                            and not c.market.is_placeholder_outcome
                        )
                        poly_mkts.append(
                            PolytopeMarketSpec(
                                market_id=c.market.market_id,
                                yes_token_id=c.market.yes_token_id,
                                no_token_id=c.market.no_token_id,
                                is_negrisk=c_nr_ok,
                                negrisk_group_id=(c_nr_gid if c_nr_ok else ""),
                                cancel_rule_tag=c.market.cancel_rule_tag,
                                expected_lockup_hours=max(0.25, c.market.lockup_hours_estimate[0]),
                                worst_case_lockup_hours=max(0.5, c.market.lockup_hours_estimate[1]),
                                label=c.market.group_item_title or c.market.question[:28],
                                neg_risk_augmented=bool(c.market.neg_risk_augmented),
                                is_other_outcome=bool(c.market.is_other_outcome),
                                is_placeholder_outcome=bool(c.market.is_placeholder_outcome),
                            )
                        )
                    comp_id = f"M_BUCKET_{tag}_{key[0]}_{key[1]}"
                    solved = solve_marginal_polytope_arb(
                        component_id=comp_id,
                        markets=poly_mkts,
                        books=books,
                        states=states,
                        verifier=ver,
                        holdings=holdings,
                        compute_frank_wolfe=True,
                        try_minimal_2leg_projection=True,
                    )
                    for r_s in solved:
                        sig_toks = tuple(sorted(lg.instrument_id for lg in r_s.candidate.legs))
                        seen_leg_toks.add(sig_toks)
                        results.append(r_s)

        try:
            from src.polymarket_research.r3_pure_r0_models import extract_crypto_range_above_zero_gap_pairs

            zgap_res = extract_crypto_range_above_zero_gap_pairs(
                grp,
                books,
                ver,
                holdings=holdings,
                rule_issues_fn=_rule_compatibility_issues,
            )
            for r_z in zgap_res:
                sig_toks = tuple(sorted(lg.instrument_id for lg in r_z.candidate.legs))
                if sig_toks not in seen_leg_toks:
                    seen_leg_toks.add(sig_toks)
                    results.append(r_z)
        except ImportError:
            pass

    results.sort(
        key=lambda r: (
            0 if not r.proof.d007_sub500_multileg_quarantine else 1,
            -r.proof.capital_efficiency_bps_per_hr,
            -r.proof.four_value_ledger.executable_l2_net_usd,
        )
    )
    return results
