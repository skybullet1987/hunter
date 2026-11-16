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
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from src.polymarket_research.detectors_logical_and_specialized import (
    CanonicalBinaryMarket,
    DetectedOpportunity,
    ParsedStrikeContract,
    extract_exception_clause_signature,
    extract_resolution_authority_signature,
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


def _extract_crypto_oracle_and_cadence_tags(m: CanonicalBinaryMarket) -> Tuple[Optional[str], Optional[str]]:
    blob = " ".join(
        s for s in (m.question, m.description, m.resolution_source, m.market_slug, m.event_slug) if s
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


def _rule_compatibility_issues(markets: Sequence[CanonicalBinaryMarket]) -> Tuple[str, ...]:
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
    auths = {
        extract_resolution_authority_signature(m)
        for m in markets
        if extract_resolution_authority_signature(m) != "UNSPECIFIED_AUTHORITY"
    }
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

    excs = [set(extract_exception_clause_signature(m)) for m in markets]
    for i in range(len(excs)):
        for j in range(i + 1, len(excs)):
            if ("EXCLUDES_INTERIM_ACTING" in excs[i] and "INCLUDES_INTERIM_ACTING" in excs[j]) or (
                "INCLUDES_INTERIM_ACTING" in excs[i] and "EXCLUDES_INTERIM_ACTING" in excs[j]
            ):
                issues.append("INTERIM_ACTING_OFFICEHOLDER_MISMATCH")
                break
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
        issues = _rule_compatibility_issues(mkts_bin)
        if issues:
            continue

        poly_mkts: List[PolytopeMarketSpec] = []
        for m in mkts_bin:
            nr_gid = str(m.neg_risk_market_id or "").strip()
            is_nr_ok = bool(
                sp.same_event_atomic_void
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
                        else ("ATOMIC_COHORT" if sp.same_event_atomic_void else m.cancel_rule_tag)
                    ),
                    expected_lockup_hours=max(0.25, m.lockup_hours_estimate[0]),
                    worst_case_lockup_hours=max(0.5, m.lockup_hours_estimate[1]),
                    label=m.group_item_title or m.question[:32],
                    neg_risk_augmented=bool(m.neg_risk_augmented),
                    is_other_outcome=bool(m.is_other_outcome),
                    is_placeholder_outcome=bool(m.is_placeholder_outcome),
                )
            )

        partial_void = not sp.same_event_atomic_void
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

    # Also add mutual 50-50 void state
    void_vec = tuple(0.5 for _ in contracts)
    seen_vectors.add(void_vec)
    void_p: Dict[str, float] = {}
    for c in contracts:
        void_p[c.market.yes_token_id] = 0.5
        void_p[c.market.no_token_id] = 0.5
    states.append(
        StateSpec(
            state_id="DOM_VOID_50_50",
            instrument_payouts=void_p,
            probability=0.0,
            is_edge_or_void_state=True,
        )
    )

    if include_independent_partial_void:
        dom_only = [st for st in states if not st.is_edge_or_void_state]
        pv_idx = 0
        for st in dom_only:
            base_vec = tuple(float(st.instrument_payouts[c.market.yes_token_id]) for c in contracts)
            n_c = len(contracts)
            for k in range(n_c):
                cand_vecs = [base_vec[:k] + (0.5,) + base_vec[k + 1 :]]
                if n_c <= 6:
                    cand_vecs.append(tuple(base_vec[j] if j == k else 0.5 for j in range(n_c)))
                for p_vec in cand_vecs:
                    if p_vec in seen_vectors:
                        continue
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
    cohorts: Dict[Tuple[str, int, str, str, str, str], List[ParsedStrikeContract]] = {}
    for ps in parsed:
        if ps.obs_mode == "UNSPECIFIED_OBS" or ps.oracle_feed == "UNSPECIFIED_ORACLE":
            continue
        day_bkt = int(round(ps.cutoff_ts_utc / 60.0))  # exact 1-minute bucket
        key = (
            ps.asset_key,
            day_bkt,
            ps.metric_kind,
            ps.obs_mode,
            ps.oracle_feed,
            ps.tz_tag,
        )
        cohorts.setdefault(key, []).append(ps)

    results: List[PolytopeCandidateResult] = []
    for key, grp in cohorts.items():
        if len(grp) < 3:
            continue
        # Prioritize cohorts containing at least 1 RANGE bracket plus tails/other ranges
        rngs = sorted([c for c in grp if c.comparator == "RANGE"], key=lambda x: (x.strike_low, x.strike_high or 0.0))
        if not rngs:
            continue
        others = sorted(
            [c for c in grp if c.comparator != "RANGE"],
            key=lambda x: (x.comparator, x.strike_low),
        )
        sub = (rngs + others)[:max_contracts_per_cohort]
        if _rule_compatibility_issues([c.market for c in sub]):
            continue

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
        if not ok or len(states) < 2:
            continue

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
        results.extend(solved)

    results.sort(
        key=lambda r: (
            0 if not r.proof.d007_sub500_multileg_quarantine else 1,
            -r.proof.capital_efficiency_bps_per_hr,
            -r.proof.four_value_ledger.executable_l2_net_usd,
        )
    )
    return results
