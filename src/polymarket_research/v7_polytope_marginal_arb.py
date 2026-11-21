"""
DOMINUS v7.0 — Marginal Polytope Arbitrage, Frank-Wolfe Projection & Bounded Simplex LP
======================================================================================

Pure Python 3.12 stdlib implementation (zero NumPy/SciPy/CVXPY dependencies, D-010 safe
for 3,907 MiB swapless hosts) filling Polymarket structural arbitrage gaps beyond 2-leg
pairwise scanners:

  1. Exact Two-Phase Upper-Bounded Primal Simplex LP (`solve_bounded_lp`):
     - Keeps basis dimension strictly at `m_rows` (`O(|Omega|)`) while handling `0 <= x <= u`
       L2 orderbook rung capacity bounds without slack-row blowup.
     - Combines Dantzig steepest-reduced-cost pivoting with deterministic Bland's rule
       fallback on degenerate plateaus so cycling cannot occur.

  2. Frank-Wolfe Marginal Polytope Divergence & Vertex Oracle (`frank_wolfe_polytope_projection`):
     - Models `M = conv({z(omega) : omega in Omega})` for any system of correlated binary
       and NegRisk markets subject to logical, counting, inequality, or partition axioms.
     - Computes Bregman-KL divergence `D_KL(mu* || p_mid)` and sparse vertex mixtures via
       Away-Step / Vanilla Frank-Wolfe over exact atomic truth-table states `Omega`.

  3. Piecewise-Linear L2 Polymarket Arb + Exact Multi-Batch NegRisk Convert Decomposer:
     - Models every L2 ask & bid rung with Polymarket's exact V2 parabolic fee share haircut
       (buy) and proceeds curve (sell), CTF `splitPosition`/`mergePositions`, and the exact
       `O(N)` nested-step `(z, u_1..u_N)` linear relaxation of `NegRiskAdapter.convertPositions`.
     - Separates `D-007`-eligible minimal-leg / atomic structures (`<= 2` CLOB legs or atomic
       CTF/NegRisk) from `>= 3`-leg CLOB portfolios and verifies every winning candidate with
       `UniversalArbVerifier.verify_and_simulate(...)` across all `omega in Omega` (including
       `50-50` void & cancellation edge states).
"""

from __future__ import annotations

import heapq
import math
from dataclasses import dataclass, field, replace
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from src.polymarket_research.universal_arb_verifier import (
    ActionLeg,
    ActionType,
    ArbitrageProofObject,
    BookLevel,
    CandidateStructure,
    FROZEN_DISPUTED_MARKET_IDS,
    InstrumentOrderBook,
    InventoryHolding,
    OpportunityClass,
    StateSpec,
    UniversalArbVerifier,
    VerificationConfig,
    compute_net_buy_cost_per_delivered_share,
    compute_net_sell_proceeds_per_share,
    compute_v2_buy_share_haircut_frac,
    quantize_clob_fok_order,
    quantize_polymarket_price,
)


_EPS = 1e-9
_INF = 1e30


@dataclass(frozen=True)
class LinearConstraint:
    """Linear row `sum(coeffs[j] * x[j]) (<= | >= | =) rhs`."""

    coeffs: Dict[int, float]
    sense: str  # "<=", ">=", "="
    rhs: float
    name: str = ""


@dataclass(frozen=True)
class LPSolution:
    status: str  # "OPTIMAL" | "INFEASIBLE" | "UNBOUNDED" | "ITERATION_LIMIT"
    objective: float
    x: Tuple[float, ...]
    iterations: int
    max_violation: float
    notes: Tuple[str, ...] = ()


def _pivot_tableau(tableau: List[List[float]], p_row: int, p_col: int) -> None:
    """Standard Gauss-Jordan pivot in place on augmented tableau matrix."""
    piv = tableau[p_row][p_col]
    inv_piv = 1.0 / piv
    row_p = tableau[p_row]
    n_cols = len(row_p)
    for j in range(n_cols):
        row_p[j] *= inv_piv
    row_p[p_col] = 1.0

    for r_idx, row in enumerate(tableau):
        if r_idx == p_row:
            continue
        factor = row[p_col]
        if abs(factor) <= 1e-15:
            row[p_col] = 0.0
            continue
        for j in range(n_cols):
            row[j] -= factor * row_p[j]
        row[p_col] = 0.0


def solve_bounded_lp(
    *,
    num_vars: int,
    obj_maximize: Sequence[float],
    constraints: Sequence[LinearConstraint],
    upper_bounds: Optional[Sequence[Optional[float]]] = None,
    max_iterations: int = 8000,
) -> LPSolution:
    """
    Solves:
        max   sum_j obj_maximize[j] * x_j
        s.t.  A x (<=, >=, =) b
              0 <= x_j <= u_j   (u_j is None or >= 0.0)

    Uses a Two-Phase Upper-Bounded Primal Simplex solver on the `m_rows` constraint matrix
    directly (avoiding `O(n)` extra capacity rows), with Dantzig steepest reduced cost +
    Bland's rule tie/degeneracy guard.
    """
    n_orig = int(num_vars)
    if n_orig <= 0:
        return LPSolution("INFEASIBLE", 0.0, (), 0, 0.0, ("ZERO_VARS",))
    if len(obj_maximize) != n_orig:
        raise ValueError("obj_maximize length must equal num_vars")

    ubs: List[Optional[float]] = []
    for j in range(n_orig):
        u_val = None if upper_bounds is None else upper_bounds[j]
        if u_val is not None:
            uf = float(u_val)
            if uf < -_EPS:
                return LPSolution("INFEASIBLE", 0.0, tuple(0.0 for _ in range(n_orig)), 0, abs(uf), ("NEGATIVE_UPPER_BOUND",))
            ubs.append(max(0.0, uf))
        else:
            ubs.append(None)

    m = len(constraints)
    if m == 0:
        x_out: List[float] = []
        tot_obj = 0.0
        for j in range(n_orig):
            cj = float(obj_maximize[j])
            if cj > _EPS:
                if ubs[j] is None:
                    return LPSolution("UNBOUNDED", float("inf"), tuple(0.0 for _ in range(n_orig)), 0, 0.0)
                x_out.append(ubs[j])  # type: ignore[arg-type]
                tot_obj += cj * float(ubs[j])  # type: ignore[arg-type]
            else:
                x_out.append(0.0)
        return LPSolution("OPTIMAL", tot_obj, tuple(x_out), 0, 0.0)

    # Canonicalize every row so rhs >= 0 before adding slacks/surpluses/artificials
    rows_dense: List[List[float]] = []
    senses: List[str] = []
    rhs_list: List[float] = []
    for con in constraints:
        row = [0.0] * n_orig
        for j, val in con.coeffs.items():
            if 0 <= j < n_orig:
                row[j] += float(val)
        rhs_f = float(con.rhs)
        sns = con.sense.strip()
        if sns not in ("<=", ">=", "="):
            raise ValueError(f"Unsupported constraint sense: {sns!r}")
        if rhs_f < -_EPS:
            row = [-v for v in row]
            rhs_f = -rhs_f
            if sns == "<=":
                sns = ">="
            elif sns == ">=":
                sns = "<="
        elif abs(rhs_f) <= _EPS:
            rhs_f = 0.0
        rows_dense.append(row)
        senses.append(sns)
        rhs_list.append(rhs_f)

    # Column pool: original vars [0..n_orig-1], then slacks/surpluses, then artificials
    slack_indices: List[Tuple[int, float]] = []  # (row_idx, +1 or -1)
    art_rows: List[int] = []
    for i, sns in enumerate(senses):
        if sns == "<=":
            slack_indices.append((i, 1.0))
        elif sns == ">=":
            slack_indices.append((i, -1.0))
            art_rows.append(i)
        else:
            art_rows.append(i)

    n_slacks = len(slack_indices)
    n_arts = len(art_rows)
    n_total = n_orig + n_slacks + n_arts

    col_ub: List[Optional[float]] = list(ubs) + [None] * (n_slacks + n_arts)
    # State of each non-basic column: 0 -> at lower bound 0.0, 1 -> at upper bound col_ub[j]
    at_upper: List[int] = [0] * n_total
    basis: List[int] = [-1] * m

    # Build sparse-to-dense coefficient matrix B^{-1}A initially = A (since basis is identity over slacks/artificials)
    mat: List[List[float]] = [list(rows_dense[i]) + [0.0] * (n_slacks + n_arts + 1) for i in range(m)]
    for s_idx, (r_idx, sign) in enumerate(slack_indices):
        c_col = n_orig + s_idx
        mat[r_idx][c_col] = sign
        if sign > 0.0:
            basis[r_idx] = c_col
    for a_idx, r_idx in enumerate(art_rows):
        c_col = n_orig + n_slacks + a_idx
        mat[r_idx][c_col] = 1.0
        basis[r_idx] = c_col
    for i in range(m):
        mat[i][n_total] = rhs_list[i]

    def _run_bounded_simplex(
        c_obj: List[float],
        active_cols_end: int,
        iter_budget: int,
    ) -> Tuple[str, int]:
        """Maximizes sum c_obj[j]*x_j over columns [0..active_cols_end-1] with current basis."""
        # Dual multipliers & reduced costs are computed cleanly from mat on each step:
        # Since `mat[i]` already equals row i of B^{-1} * [A | b_eff], reduced cost of non-basic col j is:
        #   rc_j = c_obj[j] - sum_i c_obj[basis[i]] * mat[i][j]
        iters = 0
        degenerate_streak = 0

        while iters < iter_budget:
            iters += 1
            use_bland = degenerate_streak >= 16

            # Compute reduced costs
            cb = [c_obj[basis[i]] for i in range(m)]
            best_col = -1
            best_score = 0.0
            best_dir = 0  # +1: increase from 0, -1: decrease from u_j

            basic_set = set(basis)
            for j in range(active_cols_end):
                if j in basic_set:
                    continue
                dot = 0.0
                for i in range(m):
                    aij = mat[i][j]
                    if aij != 0.0:
                        dot += cb[i] * aij
                rc = c_obj[j] - dot
                if at_upper[j] == 0:
                    if rc > 1e-8:
                        if use_bland:
                            best_col, best_score, best_dir = j, rc, 1
                            break
                        if rc > best_score:
                            best_col, best_score, best_dir = j, rc, 1
                else:
                    if rc < -1e-8:
                        if use_bland:
                            best_col, best_score, best_dir = j, -rc, -1
                            break
                        if -rc > best_score:
                            best_col, best_score, best_dir = j, -rc, -1

            if best_col < 0:
                return "OPTIMAL", iters - 1

            # Determine maximum step theta along direction `d_j = best_dir`:
            # Basis update: x_B(theta) = b_bar - best_dir * theta * col_e
            e_col = [mat[i][best_col] for i in range(m)]
            theta_max = float("inf")
            leaving_row = -1
            leave_to_upper = False

            u_enter = col_ub[best_col]
            if u_enter is not None:
                theta_max = u_enter
                leaving_row = -2  # flag: entering variable flips bound directly

            for i in range(m):
                a_ie = best_dir * e_col[i]
                b_i = mat[i][n_total]
                b_var = basis[i]
                if a_ie > 1e-11:
                    step = b_i / a_ie
                    if step < theta_max - 1e-11 or (
                        use_bland
                        and abs(step - theta_max) <= 1e-11
                        and leaving_row >= 0
                        and b_var < basis[leaving_row]
                    ):
                        theta_max = step
                        leaving_row = i
                        leave_to_upper = False
                elif a_ie < -1e-11:
                    u_b = col_ub[b_var]
                    if u_b is not None:
                        step = (u_b - b_i) / (-a_ie)
                        if step < theta_max - 1e-11 or (
                            use_bland
                            and abs(step - theta_max) <= 1e-11
                            and leaving_row >= 0
                            and b_var < basis[leaving_row]
                        ):
                            theta_max = step
                            leaving_row = i
                            leave_to_upper = True

            if not math.isfinite(theta_max):
                return "UNBOUNDED", iters

            theta = max(0.0, theta_max)
            if theta <= 1e-10:
                degenerate_streak += 1
            else:
                degenerate_streak = 0

            if leaving_row == -2:
                # Bound flip: best_col moves from 0 -> u or u -> 0, basis stays identical!
                # Update RHS: b_bar <- b_bar - best_dir * u_enter * e_col
                delta = best_dir * theta
                for i in range(m):
                    if e_col[i] != 0.0:
                        mat[i][n_total] -= delta * e_col[i]
                at_upper[best_col] = 1 - at_upper[best_col]
                continue

            if leaving_row < 0:
                return "UNBOUNDED", iters

            # Standard pivot: before pivoting, remember RHS update for non-basic shift!
            # Wait: in upper-bounded simplex, `mat[i][n_total]` stores current values `x_{B_i}`
            # ONLY if we adjust RHS whenever `best_col` starts at upper OR `leaving` exits to upper!
            # Let's maintain the exact invariant:
            #   B x_B + sum_{j not in B} a_j x_j = b_original,
            #   so `mat[i][n_total]` ALWAYS equals `x_{B_i} = (B^{-1} (b - sum_{j in U} a_j u_j))_i`.
            # When `best_col` enters from upper (`at_upper[best_col] == 1`):
            #   new `x_{best_col} = u_enter - theta`, while after pivot `mat[p][n_total]` must equal `u_enter - theta`!
            # Notice: shifting `best_col` temporarily to lower `x'_{e} = u_e - x_e` before pivot, OR explicitly
            # restoring `x` identity via `b_bar` adjustment! Let's apply exact identity step-by-step:
            old_leave_var = basis[leaving_row]
            old_b_val = mat[leaving_row][n_total]
            # First step all current basics to new values before changing basis:
            delta_enter = best_dir * theta
            for i in range(m):
                mat[i][n_total] -= delta_enter * e_col[i]
            new_enter_val = (float(col_ub[best_col]) if at_upper[best_col] else 0.0) + delta_enter

            # Perform Gauss-Jordan pivot on `(leaving_row, best_col)` ONLY for columns `0..n_total-1`
            piv = mat[leaving_row][best_col]
            if abs(piv) <= 1e-13:
                return "ITERATION_LIMIT", iters
            inv_piv = 1.0 / piv
            row_p = mat[leaving_row]
            for j in range(n_total):
                row_p[j] *= inv_piv
            row_p[best_col] = 1.0
            for i in range(m):
                if i == leaving_row:
                    continue
                fac = mat[i][best_col]
                if abs(fac) <= 1e-15:
                    mat[i][best_col] = 0.0
                    continue
                for j in range(n_total):
                    mat[i][j] -= fac * row_p[j]
                mat[i][best_col] = 0.0

            # Now set new basic variable & maintain exact RHS invariant:
            # Since row_p[old_leave_var] now expresses old basis update, `mat[i][n_total]`
            # ALREADY holds new `x_{B_i}` for `i != leaving_row`, and `mat[leaving_row][n_total]` = `new_enter_val`!
            # Wait: verify that! Previously:
            #   sum_k mat[i][k] * (x_k - l_k) + x_{B_i} = b_bar_i
            #Wait — let's double check! After replacing `B[:, leaving_row]` with `a_{best_col}`, the ONLY thing
            # that preserves `B_new x_{B_new} + N_new x_{N_new} = b` is updating `b_bar_i` by `- delta_enter * e_col[i]`
            # EXCEPT wait: `mat[leaving_row][n_total]` would need to equal `new_enter_val` AND `mat[i][n_total]`
            # is ALREADY the exact `x_{B_i}` at the new vertex!! Let's check:
            # At the new vertex, all OTHER nonbasics didn't change, `old_leave_var` sits at `new_leave_val`
            # (0 if `not leave_to_upper` else `u_leave`), `best_col` equals `new_enter_val`, and every other basic
            # `B_i` equals `(old b_bar_i - delta_enter * e_col[i])`! Since ANY solution `(x_B_new, x_N_new)` has
            # `x_B_new = B_new^{-1} (b - sum_{j in N_new} a_j x_j)`, `mat[:, n_total]` IS literally the current value
            # of `x_{B_new}`!Wait — is `mat[i][n_total] = old_val_i - delta_enter * e_col[i]` STILL equal to
            # `(B_new^{-1} (b - sum_{j in N_new} a_j x_j))_i` after replacing the leaving column?
            # YES! Because at the EXACT pivot vertex BOTH `(x_B_old, x_N_old)` and `(x_B_new, x_N_new)` describe
            # the SAME point `x` in `R^n`!! Only at the leaving row does `basis[leaving_row]` change from
            # `old_leave_var` (now at 0 or `u_leave`) to `best_col` (at `new_enter_val`)!
            mat[leaving_row][n_total] = new_enter_val
            basis[leaving_row] = best_col
            at_upper[best_col] = 0
            at_upper[old_leave_var] = 1 if leave_to_upper else 0

        return "ITERATION_LIMIT", iter_budget

    # Phase I if any artificial variable exists
    total_iters = 0
    if n_arts > 0:
        c_phase1 = [0.0] * (n_orig + n_slacks) + [-1.0] * n_arts
        st1, it1 = _run_bounded_simplex(c_phase1, n_total, max_iterations)
        total_iters += it1
        if st1 != "OPTIMAL":
            return LPSolution(st1, 0.0, tuple(0.0 for _ in range(n_orig)), total_iters, _INF, ("PHASE1_FAILED",))
        # Check artificial sum
        art_sum = 0.0
        for i in range(m):
            if basis[i] >= n_orig + n_slacks:
                art_sum += abs(mat[i][n_total])
        if art_sum > 1e-6:
            return LPSolution("INFEASIBLE", 0.0, tuple(0.0 for _ in range(n_orig)), total_iters, art_sum, ("INFEASIBLE_PHASE1",))

        # Drive any zero-valued artificials out of basis using non-artificial columns with nonzero pivot
        for i in range(m):
            if basis[i] >= n_orig + n_slacks:
                piv_j = -1
                for j in range(n_orig + n_slacks):
                    if j not in basis and abs(mat[i][j]) > 1e-9:
                        piv_j = j
                        break
                if piv_j >= 0:
                    # Pivot replacing redundant artificial with real/slack column (still at 0 or u? Wait: keep x invariant!)
                    # To keep x invariant when pivoting row i with mat[i][n_total]==0, if piv_j is at_upper,
                    # its current value is col_ub[piv_j], otherwise 0.
                    old_j = basis[i]
                    cur_piv_val = float(col_ub[piv_j]) if at_upper[piv_j] else 0.0
                    piv_val = mat[i][piv_j]
                    row_p = mat[i]
                    for k in range(n_total):
                        row_p[k] /= piv_val
                    row_p[piv_j] = 1.0
                    for r2 in range(m):
                        if r2 == i:
                            continue
                        fac = mat[r2][piv_j]
                        if abs(fac) > 1e-15:
                            for k in range(n_total):
                                mat[r2][k] -= fac * row_p[k]
                            mat[r2][piv_j] = 0.0
                    mat[i][n_total] = cur_piv_val
                    basis[i] = piv_j
                    at_upper[piv_j] = 0
                    at_upper[old_j] = 0

    # Phase II: optimize true objective over original + slack variables (plus any lingering zeroed redundant artificials stay fixed at 0)
    c_phase2 = [float(v) for v in obj_maximize] + [0.0] * (n_slacks + n_arts)
    # Safeguard: clamp any numeric drift on basic vars inside [0, u]
    for i in range(m):
        if -1e-9 < mat[i][n_total] < 0.0:
            mat[i][n_total] = 0.0
        ub_b = col_ub[basis[i]]
        if ub_b is not None and ub_b < mat[i][n_total] < ub_b + 1e-9:
            mat[i][n_total] = ub_b

    st2, it2 = _run_bounded_simplex(c_phase2, n_orig + n_slacks, max(50, max_iterations - total_iters))
    total_iters += it2

    x_sol = [0.0] * n_orig
    for j in range(n_orig):
        if at_upper[j] == 1 and col_ub[j] is not None:
            x_sol[j] = float(col_ub[j])
    for i in range(m):
        b_var = basis[i]
        if 0 <= b_var < n_orig:
            x_sol[b_var] = max(0.0, float(mat[i][n_total]))
            if col_ub[b_var] is not None:
                x_sol[b_var] = min(float(col_ub[b_var]), x_sol[b_var])

    # Verify original constraint violations directly against A x = b!
    max_viol = 0.0
    for con in constraints:
        lhs = sum(float(val) * x_sol[j] for j, val in con.coeffs.items() if 0 <= j < n_orig)
        if con.sense == "<=":
            v = max(0.0, lhs - float(con.rhs))
        elif con.sense == ">=":
            v = max(0.0, float(con.rhs) - lhs)
        else:
            v = abs(lhs - float(con.rhs))
        if v > max_viol:
            max_viol = v
    for j in range(n_orig):
        if ubs[j] is not None:
            max_viol = max(max_viol, max(0.0, x_sol[j] - float(ubs[j])))

    obj_val = sum(float(obj_maximize[j]) * x_sol[j] for j in range(n_orig))
    if st2 == "OPTIMAL" and max_viol > 1e-5:
        return LPSolution("INFEASIBLE", obj_val, tuple(x_sol), total_iters, max_viol, ("NUMERICAL_CONSTRAINT_DRIFT",))

    return LPSolution(st2, obj_val, tuple(round(v, 10) for v in x_sol), total_iters, max_viol)


# ---------------------------------------------------------------------------
# 2. Frank-Wolfe Marginal Polytope Bregman-KL Divergence & Vertex Oracle
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FrankWolfeResult:
    """Bregman-KL projection `mu* in conv(Omega)` nearest to observed `p_mid`."""

    mu_star: Tuple[float, ...]
    bregman_kl_divergence: float
    l_inf_mispricing: float
    active_vertex_weights: Tuple[Tuple[int, float], ...]
    iterations: int
    converged: bool


def frank_wolfe_polytope_projection(
    p_mid: Sequence[float],
    vertices: Sequence[Sequence[float]],
    *,
    max_iterations: int = 120,
    tol: float = 1e-6,
    eps_clip: float = 1e-4,
) -> FrankWolfeResult:
    """
    Finds the minimum-KL-divergence probability/marginal vector `mu* in M = conv(vertices)`
    approximating market mid vector `p_mid in (0, 1)^d`, via Away-Step Frank-Wolfe
    with closed-form exact line search on `KL(mu || p_mid) = sum_i mu_i * log(mu_i / p_i)`
    (plus complement `1 - mu_i` term for binary symmetric KL marginal projection):

        F(mu) = sum_i [ mu_i * log(mu_i / p_i) + (1 - mu_i) * log((1 - mu_i) / (1 - p_i)) ]

    Gradient: `grad_i(mu) = log(mu_i / (1 - mu_i)) - log(p_i / (1 - p_i))`.
    When `p_mid` already lies inside `M`, `F(mu*) ~ 0` and `l_inf_mispricing ~ 0`.
    When `p_mid` violates marginal polytope bounds (even non-pairwise `>= 3`-market
    axioms), `F(mu*) > 0` quantifies guaranteed arbitrage potential and `mu*` gives
    exact arbitrage direction `sign(mu* - p_mid)`.
    """
    d = len(p_mid)
    if d == 0 or not vertices:
        return FrankWolfeResult((), 0.0, 0.0, (), 0, False)

    eps_eff = min(0.25, max(1e-12, float(eps_clip))) if math.isfinite(float(eps_clip)) else 1e-4
    p: List[float] = []
    for x in p_mid:
        xf = float(x)
        if not math.isfinite(xf):
            return FrankWolfeResult((), 0.0, 0.0, (), 0, False)
        p.append(min(1.0 - eps_eff, max(eps_eff, xf)))

    verts: List[List[float]] = []
    for v in vertices:
        if len(v) < d:
            return FrankWolfeResult((), 0.0, 0.0, (), 0, False)
        row_v: List[float] = []
        for i in range(d):
            vf = float(v[i])
            if not math.isfinite(vf):
                return FrankWolfeResult((), 0.0, 0.0, (), 0, False)
            row_v.append(min(1.0, max(0.0, vf)))
        verts.append(row_v)
    m_v = len(verts)

    # Initialize at uniform centroid over distinct vertices so mu stays strictly interior when possible
    w: Dict[int, float] = {k: 1.0 / m_v for k in range(m_v)}
    mu = [sum(verts[k][i] * wk for k, wk in w.items()) for i in range(d)]

    def _obj_and_grad(u: Sequence[float]) -> Tuple[float, List[float]]:
        val = 0.0
        grad = [0.0] * d
        for i in range(d):
            ui = min(1.0 - eps_eff, max(eps_eff, float(u[i])))
            pi = min(1.0 - eps_eff, max(eps_eff, float(p[i])))
            t1 = ui * math.log(ui / pi) if ui > 1e-15 else 0.0
            t2 = (1.0 - ui) * math.log((1.0 - ui) / (1.0 - pi)) if (1.0 - ui) > 1e-15 else 0.0
            val += t1 + t2
            grad[i] = math.log(ui / (1.0 - ui)) - math.log(pi / (1.0 - pi))
        return val, grad

    f_val, grad = _obj_and_grad(mu)
    converged = False
    iters_done = 0

    for it in range(1, max_iterations + 1):
        iters_done = it
        f_val, grad = _obj_and_grad(mu)

        # Forward LMO: s = argmin_{v in V} <grad, v>
        s_idx = min(range(m_v), key=lambda k: sum(grad[i] * verts[k][i] for i in range(d)))
        s_v = verts[s_idx]
        d_fw = [s_v[i] - mu[i] for i in range(d)]
        gap_fw = -sum(grad[i] * d_fw[i] for i in range(d))

        if gap_fw <= tol:
            converged = True
            break

        # Away LMO over non-trivial active set S = {k: w[k] > 1e-7}
        active_keys = [k for k, wk in w.items() if wk > 1e-7]
        if active_keys:
            a_idx = max(active_keys, key=lambda k: sum(grad[i] * verts[k][i] for i in range(d)))
            a_v = verts[a_idx]
            d_aw = [mu[i] - a_v[i] for i in range(d)]
            gap_aw = -sum(grad[i] * d_aw[i] for i in range(d))
        else:
            a_idx = -1
            d_aw = d_fw
            gap_aw = -1.0

        if gap_fw >= gap_aw or a_idx < 0 or w.get(a_idx, 0.0) <= 1e-7:
            direction = d_fw
            step_max = 1.0
            is_away = False
        else:
            direction = d_aw
            step_max = w[a_idx] / max(1e-12, 1.0 - w[a_idx])
            is_away = True

        # Exact 1D convex line search via Golden-Section on [0, step_max]
        lo, hi = 0.0, step_max
        phi = (math.sqrt(5.0) - 1.0) / 2.0
        for _ in range(24):
            if hi - lo <= 1e-6:
                break
            x1 = hi - phi * (hi - lo)
            x2 = lo + phi * (hi - lo)
            f1 = _obj_and_grad([mu[i] + x1 * direction[i] for i in range(d)])[0]
            f2 = _obj_and_grad([mu[i] + x2 * direction[i] for i in range(d)])[0]
            if f1 < f2:
                hi = x2
            else:
                lo = x1
        gamma = 0.5 * (lo + hi)
        if gamma <= 1e-9:
            break

        mu = [mu[i] + gamma * direction[i] for i in range(d)]
        if not is_away:
            new_w = {k: wk * (1.0 - gamma) for k, wk in w.items() if wk * (1.0 - gamma) > 1e-12}
            new_w[s_idx] = new_w.get(s_idx, 0.0) + gamma
            w = new_w
        else:
            new_w = {}
            for k, wk in w.items():
                nw = (wk * (1.0 + gamma) - gamma) if k == a_idx else (wk * (1.0 + gamma))
                if nw > 1e-12:
                    new_w[k] = nw
            w = new_w

    f_final, _ = _obj_and_grad(mu)
    l_inf = max(abs(mu[i] - p[i]) for i in range(d))
    active_sorted = tuple(sorted(((k, round(wk, 6)) for k, wk in w.items() if wk > 1e-5), key=lambda t: -t[1]))
    return FrankWolfeResult(
        mu_star=tuple(round(v, 6) for v in mu),
        bregman_kl_divergence=round(max(0.0, f_final), 8),
        l_inf_mispricing=round(l_inf, 6),
        active_vertex_weights=active_sorted,
        iterations=iters_done,
        converged=converged,
    )


# ---------------------------------------------------------------------------
# 3. NegRisk Multi-Batch Nested `convertPositions` Step Decomposer
# ---------------------------------------------------------------------------


def decompose_negrisk_u_vector_to_batches(
    u_shares: Sequence[float],
    z_total: float,
    no_instrument_ids: Sequence[str],
    yes_instrument_ids: Sequence[str],
    *,
    negrisk_fee_bips: int = 0,
    min_batch_shares: float = 1e-4,
) -> Tuple[Tuple[float, Tuple[str, ...], Tuple[str, ...]], ...]:
    """
    Exact theorem-backed decomposition of any continuous LP relaxation `(z, u_1..u_N)` with
    `0 <= u_i <= z` into a nested sequence of valid `NegRiskAdapter.convertPositions` batches:

        [(batch_shares, burned_no_ids_tuple, minted_yes_ids_tuple), ...]

    Every batch `r` satisfies:
      - Total `NO_i` burned across batches equals `u_i` (up to `min_batch_shares`).
      - Total `YES_k` minted across batches equals `(1 - c) * (z - u_k)` when `z = max(u)`
        (if `z > max(u)`, surplus `z - max(u)` contributes `(1 - c)*(z - max(u))` YES on all outcomes).
    """
    n = len(no_instrument_ids)
    if n != len(yes_instrument_ids) or n == 0 or z_total <= min_batch_shares:
        return ()

    # Clamp numerical noise cleanly and validate feasibility (0 <= u_i <= z <= sum u_i)
    u_rem = [min(float(z_total), max(0.0, float(v))) for v in u_shares]
    z_rem = min(float(z_total), sum(u_rem))
    if z_rem <= min_batch_shares:
        return ()

    batches: List[Tuple[float, Tuple[str, ...], Tuple[str, ...]]] = []
    # Phase A: If z_rem > max(u_rem) (with z_rem <= sum u_rem), peel singleton batches of size
    # delta = min(m1, z_rem - m2) > 0 until z_rem <= max(u_rem) (terminates in <= n steps).
    for _ in range(n + 2):
        m1 = max(u_rem) if u_rem else 0.0
        if z_rem <= m1 + 1e-6 or m1 <= min_batch_shares:
            break
        i_star = u_rem.index(m1)
        others = [u_rem[j] for j in range(n) if j != i_star]
        m2 = max(others) if others else 0.0
        delta = round(min(m1, z_rem - m2), 6)
        if delta <= min_batch_shares:
            break
        u_rem[i_star] = max(0.0, u_rem[i_star] - delta)
        z_rem = max(0.0, z_rem - delta)
        burned = (no_instrument_ids[i_star],)
        minted = tuple(yes_instrument_ids[j] for j in range(n) if j != i_star)
        batches.append((delta, burned, minted))

    # Phase B: Remaining satisfies 0 <= u_rem_i <= z_rem (with z_rem <= max(u_rem) up to noise):
    # exact nested level-set decomposition from largest u down to 0.
    z_cap = max(u_rem) if u_rem else 0.0
    if z_cap > min_batch_shares:
        u_clamped = [min(z_cap, max(0.0, v)) for v in u_rem]
        levels = sorted({round(v, 6) for v in u_clamped if v > min_batch_shares}, reverse=True)
        levels_ext = levels + [0.0]
        for r_idx in range(len(levels)):
            hi_v = levels_ext[r_idx]
            lo_v = levels_ext[r_idx + 1]
            batch_q = round(hi_v - lo_v, 6)
            if batch_q <= min_batch_shares:
                continue
            burned = tuple(no_instrument_ids[i] for i in range(n) if u_clamped[i] >= hi_v - 1e-6)
            minted = tuple(yes_instrument_ids[i] for i in range(n) if u_clamped[i] < hi_v - 1e-6)
            if burned:
                batches.append((batch_q, burned, minted))

    return tuple(batches)


# ---------------------------------------------------------------------------
# 4. General L2 Marginal Polytope Polymarket Arbitrage Solver & Verifier Bridge
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class PolytopeMarketSpec:
    """A single market inside a correlated component mapped onto `states`."""

    market_id: str
    yes_token_id: str
    no_token_id: str
    is_negrisk: bool = False
    negrisk_group_id: str = ""
    cancel_rule_tag: str = "50_50"
    fee_rate_bps: float = 0.0
    fee_exponent: float = 1.0
    expected_lockup_hours: float = 2.0
    worst_case_lockup_hours: float = 2.0
    label: str = ""
    negrisk_fee_bips: int = 0
    neg_risk_augmented: bool = False
    is_exhaustive_negrisk: bool = True
    is_other_outcome: bool = False
    is_placeholder_outcome: bool = False


@dataclass(frozen=True)
class PolytopeCandidateResult:
    candidate: CandidateStructure
    proof: ArbitrageProofObject
    lp_objective_usd: float
    frank_wolfe: Optional[FrankWolfeResult]
    num_clob_legs: int
    is_atomic_ctf_or_negrisk: bool
    used_cutting_plane_iterations: int = 0


def _solve_l2_polytope_lp_internal(
    *,
    markets: Sequence[PolytopeMarketSpec],
    books: Mapping[str, InstrumentOrderBook],
    states: Sequence[StateSpec],
    holdings: Optional[Mapping[str, InventoryHolding]],
    max_budget_usd: float,
    max_rungs_per_side: int = 3,
    allow_ctf_split_merge: bool = True,
    allow_negrisk_convert: bool = True,
    negrisk_fee_bips: int = 0,
    restrict_to_clob_tokens: Optional[Sequence[str]] = None,
    prefer_sparse_l1_penalty: float = 1e-4,
    fee_deduction_mode: str = "V2_SHARE_HAIRCUT",
    gas_cost_per_split_merge: float = 0.0,
) -> Tuple[LPSolution, List[Dict[str, Any]], float]:
    """
    Constructs and solves the exact piecewise-linear L2 Super-Replication LP over `states`:

      Maximize:   W - prefer_sparse_l1_penalty * sum(clob_shares)
      Subject to:
        For every omega in states:
           W <= net_cash_flow + sum_tokens final_token_qty[t] * payout[omega, t] - extra_cost[omega]
        Gross cash outlay <= max_budget_usd
        Inventory usage <= available non-D001 holdings
        Every NegRisk group has `0 <= u_i <= z` (plus exact `max(u_i) == z` enforced via `u` step)
        Per L2 ask rung: `0 <= x_buy_r <= rung_net_cap`
        Per L2 bid rung: `0 <= x_sell_r <= rung_cap` (covered by splits, inventory, converts, or buys!)
    """
    inv_map = holdings or {}
    allowed_set = set(restrict_to_clob_tokens) if restrict_to_clob_tokens is not None else None

    var_meta: List[Dict[str, Any]] = []
    obj: List[float] = []
    ubs: List[Optional[float]] = []

    # Variable 0: guaranteed worst-case net profit `W >= 0` (USD)
    w_var = 0
    var_meta.append({"kind": "WORST_PROFIT_W"})
    obj.append(1.0)
    ubs.append(None)

    token_to_market: Dict[str, str] = {}
    for m in markets:
        if m.market_id in FROZEN_DISPUTED_MARKET_IDS:
            return LPSolution("INFEASIBLE", 0.0, (), 0, 0.0, ("D001_KMIA_BLOCKED",)), [], 0.0
        token_to_market[m.yes_token_id] = m.market_id
        token_to_market[m.no_token_id] = m.market_id

    # Track coefficients per token balance `final_qty[t]` and immediate cash flow `cash_in - cash_out`
    # cash_inflow_terms: signed linear combination (positive = cash generated, negative = cash spent)
    cash_flow_coeffs: Dict[int, float] = {}
    outlay_coeffs: Dict[int, float] = {}
    token_qty_coeffs: Dict[str, Dict[int, float]] = {}

    def _add_term(target: Dict[int, float], var_idx: int, coef: float) -> None:
        if abs(coef) <= 1e-12:
            return
        target[var_idx] = target.get(var_idx, 0.0) + coef

    # 1. CLOB L2 Ask & Bid Variables
    seen_tokens: List[str] = []
    for m in markets:
        for tid in (m.yes_token_id, m.no_token_id):
            if tid and tid not in token_qty_coeffs:
                token_qty_coeffs[tid] = {}
                seen_tokens.append(tid)

    for tid in seen_tokens:
        if allowed_set is not None and tid not in allowed_set:
            continue
        bk = books.get(tid)
        if bk is None or not bk.enable_order_book or bk.has_crossed_or_invalid_book():
            continue
        mid = token_to_market[tid]

        # Ask rungs -> BUY_CLOB
        for r_idx, lv in enumerate(bk.asks[:max_rungs_per_side]):
            q_px, _ = quantize_polymarket_price(lv.price, "BUY", explicit_tick_size=bk.tick_size)
            tot_ps, _, _ = compute_net_buy_cost_per_delivered_share(
                q_px,
                fee_rate_bps=bk.fee_rate_bps,
                fee_exponent=bk.fee_exponent,
                is_maker=False,
                fee_deduction_mode=fee_deduction_mode,
            )
            if str(fee_deduction_mode).upper() == "USDC_ADDITIVE":
                max_net = lv.size
            else:
                h = compute_v2_buy_share_haircut_frac(
                    q_px, fee_rate_bps=bk.fee_rate_bps, fee_exponent=bk.fee_exponent
                )
                max_net = lv.size * max(0.50, 1.0 - h)
            if max_net <= 1e-6:
                continue
            v_id = len(var_meta)
            var_meta.append({
                "kind": "BUY_CLOB",
                "token_id": tid,
                "market_id": mid,
                "rung": r_idx,
                "limit_price": q_px,
                "net_cost_ps": tot_ps,
            })
            obj.append(-prefer_sparse_l1_penalty)
            ubs.append(max_net)
            _add_term(cash_flow_coeffs, v_id, -tot_ps)
            _add_term(outlay_coeffs, v_id, tot_ps)
            _add_term(token_qty_coeffs[tid], v_id, 1.0)

        # Bid rungs -> SELL_CLOB (net proceeds per share)
        for r_idx, lv in enumerate(bk.bids[:max_rungs_per_side]):
            q_px, _ = quantize_polymarket_price(lv.price, "SELL", explicit_tick_size=bk.tick_size)
            net_sell_ps, _, _ = compute_net_sell_proceeds_per_share(
                q_px,
                fee_rate_bps=bk.fee_rate_bps,
                fee_exponent=bk.fee_exponent,
                is_maker=False,
            )
            if net_sell_ps <= 1e-6 or lv.size <= 1e-6:
                continue
            v_id = len(var_meta)
            var_meta.append({
                "kind": "SELL_CLOB",
                "token_id": tid,
                "market_id": mid,
                "rung": r_idx,
                "limit_price": q_px,
                "net_proceeds_ps": net_sell_ps,
            })
            obj.append(-prefer_sparse_l1_penalty)
            ubs.append(lv.size)
            _add_term(cash_flow_coeffs, v_id, +net_sell_ps)
            _add_term(token_qty_coeffs[tid], v_id, -1.0)

    # 2. Pre-held Inventory Usage Variables (zero cash outlay, honors D-001 KMIA)
    for tid in seen_tokens:
        inv = inv_map.get(tid)
        if inv is None or inv.shares <= 1e-6 or inv.is_d001_protected():
            continue
        v_id = len(var_meta)
        var_meta.append({
            "kind": "USE_INVENTORY",
            "token_id": tid,
            "market_id": token_to_market[tid],
            "cost_basis_ps": float(inv.cost_basis_per_share),
        })
        obj.append(-prefer_sparse_l1_penalty * 0.25)
        ubs.append(float(inv.shares))
        # Opportunity cost uses cost_basis_per_share (zero new pUSD cash outlay)
        _add_term(cash_flow_coeffs, v_id, -float(inv.cost_basis_per_share))
        _add_term(token_qty_coeffs[tid], v_id, 1.0)

    # 3. CTF Split / Merge Variables (per binary condition)
    if allow_ctf_split_merge:
        for m in markets:
            if not m.yes_token_id or not m.no_token_id:
                continue
            # Split: -$1.00 -> +1 YES +1 NO
            vs = len(var_meta)
            var_meta.append({
                "kind": "CTF_SPLIT",
                "market_id": m.market_id,
                "yes_token_id": m.yes_token_id,
                "no_token_id": m.no_token_id,
            })
            obj.append(-prefer_sparse_l1_penalty * 0.5)
            ubs.append(max_budget_usd)
            _add_term(cash_flow_coeffs, vs, -(1.0 + gas_cost_per_split_merge))
            _add_term(outlay_coeffs, vs, 1.0 + gas_cost_per_split_merge)
            _add_term(token_qty_coeffs[m.yes_token_id], vs, 1.0)
            _add_term(token_qty_coeffs[m.no_token_id], vs, 1.0)

            # Merge: -1 YES -1 NO -> +$1.00
            vm = len(var_meta)
            var_meta.append({
                "kind": "CTF_MERGE",
                "market_id": m.market_id,
                "yes_token_id": m.yes_token_id,
                "no_token_id": m.no_token_id,
            })
            obj.append(-prefer_sparse_l1_penalty * 0.5)
            ubs.append(None)
            _add_term(cash_flow_coeffs, vm, 1.0 - gas_cost_per_split_merge)
            _add_term(token_qty_coeffs[m.yes_token_id], vm, -1.0)
            _add_term(token_qty_coeffs[m.no_token_id], vm, -1.0)

    # 4. Linearized NegRisk Convert Variables `(z_g, u_{g,1..N})` per NegRisk group!
    extra_constraints: List[LinearConstraint] = []
    if allow_negrisk_convert:
        nr_groups: Dict[str, List[PolytopeMarketSpec]] = {}
        for m in markets:
            gk = str(m.negrisk_group_id or "").strip()
            if m.is_negrisk and gk:
                nr_groups.setdefault(gk, []).append(m)
        for gk, grp_mkts in nr_groups.items():
            if len(grp_mkts) < 2:
                continue
            # Never allow NegRiskAdapter.convertPositions on augmented, non-exhaustive, placeholder, or 'Other' slates!
            if any(
                bool(m.neg_risk_augmented)
                or not bool(m.is_exhaustive_negrisk)
                or bool(m.is_other_outcome)
                or bool(m.is_placeholder_outcome)
                for m in grp_mkts
            ):
                continue
            grp_fee_bips = max(
                max(0, int(negrisk_fee_bips)),
                max((max(0, int(m.negrisk_fee_bips)) for m in grp_mkts), default=0),
            )
            one_minus_c = 1.0 - min(0.5, grp_fee_bips / 10_000.0)
            grp_yes_ids = tuple(m.yes_token_id for m in grp_mkts)
            vz = len(var_meta)
            var_meta.append({
                "kind": "NEGRISK_Z",
                "group": gk,
                "yes_token_ids": grp_yes_ids,
                "negrisk_fee_bips": grp_fee_bips,
                "one_minus_c": one_minus_c,
            })
            obj.append(-prefer_sparse_l1_penalty * 0.1)
            ubs.append(max_budget_usd * 2.0)

            u_vars: List[int] = []
            for m in grp_mkts:
                vu = len(var_meta)
                var_meta.append({
                    "kind": "NEGRISK_U",
                    "group": gk,
                    "market_id": m.market_id,
                    "no_token_id": m.no_token_id,
                    "yes_token_id": m.yes_token_id,
                    "negrisk_fee_bips": grp_fee_bips,
                    "one_minus_c": one_minus_c,
                })
                obj.append(-prefer_sparse_l1_penalty * 0.1)
                ubs.append(max_budget_usd * 2.0)
                u_vars.append(vu)

                # Linear balance: burning u_i NO_i, minting (1-c)*(z - u_i) YES_i, cash +(1-c)*(sum u_i - z)
                _add_term(token_qty_coeffs[m.no_token_id], vu, -1.0)
                _add_term(token_qty_coeffs[m.yes_token_id], vz, +one_minus_c)
                _add_term(token_qty_coeffs[m.yes_token_id], vu, -one_minus_c)
                _add_term(cash_flow_coeffs, vu, +one_minus_c)
                extra_constraints.append(
                    LinearConstraint({vu: 1.0, vz: -1.0}, "<=", 0.0, f"NR_{gk}_{m.market_id}_U_LE_Z")
                )

            _add_term(cash_flow_coeffs, vz, -one_minus_c)
            # Enforce at least one batch has |S| >= 1 (sum u_i >= z): necessary & sufficient so z = max(u) at min z!
            sum_u = {vu: 1.0 for vu in u_vars}
            sum_u[vz] = -1.0
            extra_constraints.append(LinearConstraint(sum_u, ">=", 0.0, f"NR_{gk}_SUM_U_GE_Z"))

    # 5. Token Non-Negativity Constraint at Settlement (cannot end short any CTF token! `final_qty[t] >= 0`)
    constraints: List[LinearConstraint] = list(extra_constraints)
    for tid, q_dict in token_qty_coeffs.items():
        if q_dict:
            constraints.append(LinearConstraint(dict(q_dict), ">=", 0.0, f"NO_SHORT_{tid[:12]}"))

    # 6. Budget Constraint (`outlay <= max_budget_usd`)
    if outlay_coeffs:
        constraints.append(LinearConstraint(dict(outlay_coeffs), "<=", float(max_budget_usd), "BUDGET_CAP"))

    # 7. State Super-Replication Constraints (`W <= cash_flow + sum_t qty[t] * payout(omega, t)`)
    for st in states:
        row_c: Dict[int, float] = {w_var: -1.0}
        for v_id, cf in cash_flow_coeffs.items():
            row_c[v_id] = row_c.get(v_id, 0.0) + cf
        for tid, q_dict in token_qty_coeffs.items():
            pay = float(st.instrument_payouts.get(tid, 0.0))
            if abs(pay) <= 1e-12:
                continue
            for v_id, q_coef in q_dict.items():
                row_c[v_id] = row_c.get(v_id, 0.0) + pay * q_coef
        constraints.append(
            LinearConstraint(row_c, ">=", float(st.extra_settlement_cost_usd), f"STATE_{st.state_id}")
        )

    sol = solve_bounded_lp(
        num_vars=len(var_meta),
        obj_maximize=obj,
        constraints=constraints,
        upper_bounds=ubs,
    )
    worst_profit = float(sol.x[0]) if sol.x else 0.0
    return sol, var_meta, worst_profit


def _lp_solution_to_candidate(
    *,
    candidate_id: str,
    family: str,
    sol: LPSolution,
    var_meta: Sequence[Mapping[str, Any]],
    markets: Sequence[PolytopeMarketSpec],
    states: Sequence[StateSpec],
    negrisk_fee_bips: int = 0,
    min_share_threshold: float = 0.25,
) -> Optional[Tuple[CandidateStructure, int, bool]]:
    """
    Aggregates LP rung solution variables `x*` into normalized unit `ActionLeg` weights with scale `q = 1.0`
    (or exact scale via normalized unit weights) ready for `UniversalArbVerifier.verify_and_simulate`.
    """
    if sol.status != "OPTIMAL" or not sol.x:
        return None

    buy_qty: Dict[str, float] = {}
    buy_mkt: Dict[str, str] = {}
    sell_qty: Dict[str, float] = {}
    sell_mkt: Dict[str, str] = {}
    inv_qty: Dict[str, float] = {}
    inv_mkt: Dict[str, str] = {}
    split_qty: Dict[str, float] = {}
    merge_qty: Dict[str, float] = {}
    nr_z: Dict[str, float] = {}
    nr_u: Dict[str, Dict[int, float]] = {}
    nr_mkts: Dict[str, List[Mapping[str, Any]]] = {}

    for v_id, meta in enumerate(var_meta):
        val = float(sol.x[v_id])
        if val <= min_share_threshold:
            continue
        k = meta["kind"]
        if k == "BUY_CLOB":
            tid = meta["token_id"]
            buy_qty[tid] = buy_qty.get(tid, 0.0) + val
            buy_mkt[tid] = meta["market_id"]
        elif k == "SELL_CLOB":
            tid = meta["token_id"]
            sell_qty[tid] = sell_qty.get(tid, 0.0) + val
            sell_mkt[tid] = meta["market_id"]
        elif k == "USE_INVENTORY":
            tid = meta["token_id"]
            inv_qty[tid] = inv_qty.get(tid, 0.0) + val
            inv_mkt[tid] = meta["market_id"]
        elif k == "CTF_SPLIT":
            mid = meta["market_id"]
            split_qty[mid] = split_qty.get(mid, 0.0) + val
        elif k == "CTF_MERGE":
            mid = meta["market_id"]
            merge_qty[mid] = merge_qty.get(mid, 0.0) + val
        elif k == "NEGRISK_Z":
            nr_z[meta["group"]] = val
        elif k == "NEGRISK_U":
            gk = meta["group"]
            nr_mkts.setdefault(gk, []).append((meta, val))

    # Build unit scale reference `q_scale`: take minimum positive action leg weight or smallest split/CLOB quantity >= 1.0
    pos_weights = (
        list(buy_qty.values()) + list(sell_qty.values()) + list(inv_qty.values())
        + list(split_qty.values()) + list(merge_qty.values())
    )
    if not pos_weights and not nr_mkts:
        return None
    base_scale = max(1.0, min(pos_weights) if pos_weights else 1.0)

    mkt_by_id = {m.market_id: m for m in markets}
    legs: List[ActionLeg] = []

    for tid, qty in buy_qty.items():
        legs.append(
            ActionLeg(
                action_type=ActionType.BUY_CLOB,
                instrument_id=tid,
                weight=round(qty / base_scale, 6),
                market_id=buy_mkt[tid],
                label=f"BUY:{tid[:10]}",
            )
        )
    for tid, qty in inv_qty.items():
        legs.append(
            ActionLeg(
                action_type=ActionType.USE_INVENTORY,
                instrument_id=tid,
                weight=round(qty / base_scale, 6),
                market_id=inv_mkt[tid],
                label=f"INV:{tid[:10]}",
            )
        )
    for mid, qty in split_qty.items():
        m = mkt_by_id[mid]
        legs.append(
            ActionLeg(
                action_type=ActionType.CTF_SPLIT,
                weight=round(qty / base_scale, 6),
                related_instrument_ids=(m.yes_token_id, m.no_token_id),
                market_id=mid,
                label=f"SPLIT:{mid}",
            )
        )
    for gk, u_pairs in nr_mkts.items():
        all_nr_m = [m for m in markets if m.is_negrisk and str(m.negrisk_group_id or "").strip() == gk]
        if not all_nr_m:
            continue
        grp_fee_bips = max(
            max(0, int(negrisk_fee_bips)),
            max((max(0, int(m.negrisk_fee_bips)) for m in all_nr_m), default=0),
        )
        u_map = {meta["market_id"]: qv for meta, qv in u_pairs}
        u_vec = [u_map.get(m.market_id, 0.0) for m in all_nr_m]
        z_eff = max(max(u_vec) if u_vec else 0.0, nr_z.get(gk, 0.0))
        batches = decompose_negrisk_u_vector_to_batches(
            u_vec,
            z_eff,
            [m.no_token_id for m in all_nr_m],
            [m.yes_token_id for m in all_nr_m],
            negrisk_fee_bips=grp_fee_bips,
        )
        for b_idx, (bq, burned, minted) in enumerate(batches):
            legs.append(
                ActionLeg(
                    action_type=ActionType.NEGRISK_CONVERT,
                    weight=round(bq / base_scale, 6),
                    burned_no_instrument_ids=burned,
                    minted_yes_instrument_ids=minted,
                    negrisk_fee_bips=grp_fee_bips,
                    market_id=all_nr_m[0].market_id,
                    label=f"CONVERT_{gk}_{b_idx}",
                )
            )
    for tid, qty in sell_qty.items():
        legs.append(
            ActionLeg(
                action_type=ActionType.SELL_CLOB,
                instrument_id=tid,
                weight=round(qty / base_scale, 6),
                market_id=sell_mkt[tid],
                label=f"SELL:{tid[:10]}",
            )
        )
    for mid, qty in merge_qty.items():
        m = mkt_by_id[mid]
        legs.append(
            ActionLeg(
                action_type=ActionType.CTF_MERGE,
                weight=round(qty / base_scale, 6),
                related_instrument_ids=(m.yes_token_id, m.no_token_id),
                market_id=mid,
                label=f"MERGE:{mid}",
            )
        )

    if not legs:
        return None

    n_clob = sum(1 for lg in legs if lg.action_type in (ActionType.BUY_CLOB, ActionType.SELL_CLOB))
    has_onchain = any(lg.action_type in (ActionType.CTF_SPLIT, ActionType.CTF_MERGE, ActionType.NEGRISK_CONVERT) for lg in legs)
    # Atomic iff zero CLOB legs, 1 CLOB leg, or pure on-chain merge/split/convert with <=1 CLOB leg
    is_atomic = n_clob <= 1 and (has_onchain or len(inv_qty) > 0)

    # Check if net token exposure at settlement is identically zero (instant cash-locked arbitrage!)
    net_tok_exp: Dict[str, float] = {}
    for lg in legs:
        if lg.action_type in (ActionType.BUY_CLOB, ActionType.USE_INVENTORY):
            net_tok_exp[lg.instrument_id] = net_tok_exp.get(lg.instrument_id, 0.0) + lg.weight
        elif lg.action_type == ActionType.SELL_CLOB:
            net_tok_exp[lg.instrument_id] = net_tok_exp.get(lg.instrument_id, 0.0) - lg.weight
        elif lg.action_type == ActionType.CTF_SPLIT:
            for tid_s in lg.related_instrument_ids:
                net_tok_exp[tid_s] = net_tok_exp.get(tid_s, 0.0) + lg.weight
        elif lg.action_type == ActionType.CTF_MERGE:
            for tid_m in lg.related_instrument_ids:
                net_tok_exp[tid_m] = net_tok_exp.get(tid_m, 0.0) - lg.weight
        elif lg.action_type == ActionType.NEGRISK_CONVERT:
            c_nr = max(0, int(lg.negrisk_fee_bips)) / 10_000.0
            for tid_b in lg.burned_no_instrument_ids:
                net_tok_exp[tid_b] = net_tok_exp.get(tid_b, 0.0) - lg.weight
            for tid_y in lg.minted_yes_instrument_ids:
                net_tok_exp[tid_y] = net_tok_exp.get(tid_y, 0.0) + lg.weight * (1.0 - c_nr)

    is_instant_cash = all(abs(v) <= 1e-4 for v in net_tok_exp.values())
    max_lock_e = 0.02 if is_instant_cash else max((m.expected_lockup_hours for m in markets), default=2.0)
    max_lock_w = 0.05 if is_instant_cash else max((m.worst_case_lockup_hours for m in markets), default=2.0)
    has_aug_risk = any(bool(m.neg_risk_augmented or m.is_placeholder_outcome) for m in markets)
    has_other_exp = any(bool(m.is_other_outcome) for m in markets)
    is_exh_part = all(bool(m.is_exhaustive_negrisk) and not bool(m.neg_risk_augmented) for m in markets)

    cand = CandidateStructure(
        candidate_id=candidate_id,
        family=family,
        legs=tuple(legs),
        states=tuple(states),
        rule_verified=True,
        is_exhaustive_partition=is_exh_part,
        is_mutually_exclusive=True,
        requires_exhaustive_partition=False,
        has_augmented_placeholder_risk=has_aug_risk,
        has_mutable_other_exposure=has_other_exp,
        expected_lockup_hours=max_lock_e,
        worst_case_lockup_hours=max_lock_w,
        notes=(f"LP_WORST_NET_USD:{sol.x[0]:.4f}", f"CLOB_LEGS:{n_clob}"),
    )
    return cand, n_clob, is_atomic


def _poly_void_yes(m: PolytopeMarketSpec) -> float:
    tag_m = str(m.cancel_rule_tag or "").strip().upper()
    if tag_m in {"NEGRISK_YES", "CANCEL_RESOLVES_YES"} or bool(m.is_other_outcome):
        return 1.0
    if tag_m in {"NEGRISK_NO", "CANCEL_RESOLVES_NO", "CANCEL_RESOLVES_NEITHER"} or (
        bool(m.is_negrisk) and tag_m in {"", "50_50"}
    ):
        return 0.0
    return 0.5


def _analyze_cancellation_units(
    m_list: Sequence[PolytopeMarketSpec],
) -> Tuple[bool, List[List[int]], List[float]]:
    nr_groups = {str(m.negrisk_group_id).strip() for m in m_list if str(m.negrisk_group_id).strip()}
    has_divergent = any(str(m.cancel_rule_tag).strip().upper() == "DIVERGENT" for m in m_list)
    all_atomic_tag = all(str(m.cancel_rule_tag).strip().upper() == "ATOMIC_COHORT" for m in m_list)
    all_shared_negrisk = (
        all(bool(m.is_negrisk) and bool(str(m.negrisk_group_id).strip()) for m in m_list)
        and len(nr_groups) == 1
    )
    is_atomic_cohort = (len(m_list) <= 1) or (not has_divergent and (all_shared_negrisk or all_atomic_tag))
    units_map: Dict[str, List[int]] = {}
    for idx_m, m in enumerate(m_list):
        gid_m = str(m.negrisk_group_id or "").strip()
        tag_m = str(m.cancel_rule_tag or "").strip().upper()
        if bool(m.is_negrisk) and gid_m and not bool(m.neg_risk_augmented) and tag_m != "DIVERGENT":
            u_key = f"NR:{gid_m}"
        else:
            u_key = f"M:{idx_m}"
        units_map.setdefault(u_key, []).append(idx_m)
    units = list(units_map.values())
    void_yes_vec = [_poly_void_yes(m) for m in m_list]
    return is_atomic_cohort, units, void_yes_vec


def _ensure_polytope_void_states(
    markets: Sequence[PolytopeMarketSpec],
    states: Sequence[StateSpec],
) -> List[StateSpec]:
    """
    Guarantees `VOID_ALL_50_50` (`0.5` payout across every market token) is always present,
    injects `UNLISTED_AUGMENTED_OTHER_ALL_NO` (`0.0` YES / `1.0` NO across listed legs) whenever
    any market is `neg_risk_augmented` or `not is_exhaustive_negrisk`, and when `markets` is NOT
    an atomic single-NegRisk cohort (`is_negrisk` with a single shared non-empty `negrisk_group_id`,
    or `cancel_rule_tag == 'ATOMIC_COHORT'`, and no `DIVERGENT` tag), injects deduplicated
    independent partial void perturbations (single-unit & single-contract first, then complements,
    then multi-unit subsets).
    """
    m_list = list(markets)
    if not m_list:
        return list(states)

    is_atomic_cohort, units, void_yes_vec = _analyze_cancellation_units(m_list)
    needs_unlisted_outside_state = any(
        bool(m.neg_risk_augmented) or not bool(m.is_exhaustive_negrisk) for m in m_list
    )

    tok_pairs = [(m.yes_token_id, m.no_token_id) for m in m_list]
    ordered_toks = [t for pair in tok_pairs for t in pair]

    def _sig(payouts: Mapping[str, float]) -> Tuple[float, ...]:
        return tuple(round(float(payouts.get(t, 0.0)), 6) for t in ordered_toks)

    out: List[StateSpec] = []
    seen: set[Tuple[float, ...]] = set()
    for st in states:
        sg = _sig(st.instrument_payouts)
        if sg not in seen:
            seen.add(sg)
            out.append(st)

    if needs_unlisted_outside_state:
        all_no_map: Dict[str, float] = {}
        for yt, nt in tok_pairs:
            all_no_map[yt] = 0.0
            all_no_map[nt] = 1.0
        all_no_sig = _sig(all_no_map)
        if all_no_sig not in seen:
            seen.add(all_no_sig)
            out.append(
                StateSpec(
                    state_id="UNLISTED_AUGMENTED_OTHER_ALL_NO",
                    instrument_payouts=all_no_map,
                    probability=0.0,
                    is_edge_or_void_state=False,
                    description="Outcome outside listed open slate (augmented placeholder / closed or unlisted sibling)",
                )
            )

    has_negrisk_cancel = any(
        bool(m.is_negrisk)
        or str(m.cancel_rule_tag).strip().upper()
        in {"NEGRISK_NO", "NEGRISK_YES", "CANCEL_RESOLVES_NO", "CANCEL_RESOLVES_YES", "CANCEL_RESOLVES_NEITHER"}
        for m in m_list
    )
    if has_negrisk_cancel:
        void_nr_map: Dict[str, float] = {}
        for m, vy_m in zip(m_list, void_yes_vec):
            void_nr_map[m.yes_token_id] = vy_m
            void_nr_map[m.no_token_id] = 1.0 - vy_m
        void_nr_sig = _sig(void_nr_map)
        if void_nr_sig not in seen:
            seen.add(void_nr_sig)
            out.append(
                StateSpec(
                    state_id="VOID_NEGRISK_EVENT_CANCEL",
                    instrument_payouts=void_nr_map,
                    probability=0.0,
                    is_edge_or_void_state=True,
                    description="Simultaneous NegRisk event cancellation (YES=0.0/NO=1.0, Other YES=1.0)",
                )
            )

    void_all_map: Dict[str, float] = {}
    for yt, nt in tok_pairs:
        void_all_map[yt] = 0.5
        void_all_map[nt] = 0.5
    void_all_sig = _sig(void_all_map)
    if void_all_sig not in seen:
        seen.add(void_all_sig)
        out.append(
            StateSpec(
                state_id="VOID_ALL_50_50",
                instrument_payouts=void_all_map,
                probability=0.0,
                is_edge_or_void_state=True,
                description="Simultaneous 50-50 void/cancellation edge state",
            )
        )

    if not is_atomic_cohort:
        base_states = [st for st in out if not st.is_edge_or_void_state]
        n_m = len(tok_pairs)
        has_divergent_any = any(str(m.cancel_rule_tag or "").strip().upper() == "DIVERGENT" for m in m_list)
        pv_count = 0
        max_pv = 600

        def _append_pv(pmap: Dict[str, float], desc: str) -> bool:
            nonlocal pv_count
            if pv_count >= max_pv:
                return False
            sg = _sig(pmap)
            if sg in seen:
                return True
            seen.add(sg)
            pv_count += 1
            out.append(
                StateSpec(
                    state_id=f"PARTIAL_VOID_{pv_count}",
                    instrument_payouts=pmap,
                    probability=0.0,
                    is_edge_or_void_state=True,
                    description=desc,
                )
            )
            return pv_count < max_pv

        # Pass 1: Single-unit & single-contract perturbations FIRST (never starved by complements at max_pv)
        for st in base_states:
            if pv_count >= max_pv:
                break
            if len(units) >= 2:
                for u_members in units:
                    pmap_u = dict(st.instrument_payouts)
                    for j_idx in u_members:
                        yj, nj = tok_pairs[j_idx]
                        pmap_u[yj] = void_yes_vec[j_idx]
                        pmap_u[nj] = 1.0 - void_yes_vec[j_idx]
                    if not _append_pv(pmap_u, "Independent unit-level void perturbation"):
                        break
            if pv_count >= max_pv:
                break
            for k_idx in range(n_m):
                pmap_single = dict(st.instrument_payouts)
                yk, nk = tok_pairs[k_idx]
                pmap_single[yk] = void_yes_vec[k_idx]
                pmap_single[nk] = 1.0 - void_yes_vec[k_idx]
                if not _append_pv(pmap_single, "Independent single-market cancel void perturbation"):
                    break
                if has_divergent_any:
                    pmap_div = dict(st.instrument_payouts)
                    pmap_div[yk] = 0.5
                    pmap_div[nk] = 0.5
                    if not _append_pv(pmap_div, "Independent single-market divergent 50-50 void perturbation"):
                        break

        # Pass 2: Complement-of-unit & n_m <= 6 complement-of-contract perturbations
        for st in base_states:
            if pv_count >= max_pv:
                break
            if len(units) >= 2:
                for u_members in units:
                    u_set = set(u_members)
                    pmap_uc = dict(st.instrument_payouts)
                    for j_idx, (yj, nj) in enumerate(tok_pairs):
                        if j_idx not in u_set:
                            pmap_uc[yj] = void_yes_vec[j_idx]
                            pmap_uc[nj] = 1.0 - void_yes_vec[j_idx]
                    if not _append_pv(pmap_uc, "Independent complement-of-unit void perturbation"):
                        break
            if pv_count >= max_pv:
                break
            if n_m <= 6:
                for k_idx in range(n_m):
                    pmap_comp = dict(st.instrument_payouts)
                    for j_idx, (yj, nj) in enumerate(tok_pairs):
                        if j_idx != k_idx:
                            pmap_comp[yj] = void_yes_vec[j_idx]
                            pmap_comp[nj] = 1.0 - void_yes_vec[j_idx]
                    if not _append_pv(pmap_comp, "Independent multi-market cancel void perturbation"):
                        break

        # Pass 3: Multi-unit subset voids for 4 <= len(units) <= 6
        if 4 <= len(units) <= 6 and pv_count < max_pv:
            for st in base_states:
                if pv_count >= max_pv:
                    break
                for mask in range(1, (1 << len(units)) - 1):
                    if bin(mask).count("1") in (1, len(units) - 1):
                        continue
                    pmap_sub = dict(st.instrument_payouts)
                    for ui in range(len(units)):
                        if (mask >> ui) & 1:
                            for j_idx in units[ui]:
                                yj, nj = tok_pairs[j_idx]
                                pmap_sub[yj] = void_yes_vec[j_idx]
                                pmap_sub[nj] = 1.0 - void_yes_vec[j_idx]
                    if not _append_pv(pmap_sub, "Independent multi-unit subset void perturbation"):
                        break
    return out


def _cap_book_asks_to_net_shares(
    bk: InstrumentOrderBook,
    max_net_shares: float,
    fee_deduction_mode: str,
) -> InstrumentOrderBook:
    rem_net = max(0.0, float(max_net_shares))
    new_asks: List[BookLevel] = []
    for lv in bk.asks:
        if rem_net <= 1e-9:
            break
        if str(fee_deduction_mode or "V2_SHARE_HAIRCUT").upper() == "USDC_ADDITIVE":
            take_gross = min(lv.size, rem_net)
            rem_net -= take_gross
        else:
            q_px, _ = quantize_polymarket_price(lv.price, "BUY", explicit_tick_size=bk.tick_size, is_maker=False)
            h = compute_v2_buy_share_haircut_frac(q_px, fee_rate_bps=bk.fee_rate_bps, fee_exponent=bk.fee_exponent)
            one_minus_h = max(0.50, 1.0 - h)
            max_net_rung = lv.size * one_minus_h
            take_net = min(rem_net, max_net_rung)
            take_gross = take_net / one_minus_h
            rem_net -= take_net
        if take_gross > 1e-7:
            new_asks.append(BookLevel(lv.price, round(take_gross, 6)))
    return replace(bk, asks=tuple(new_asks))


def _cap_book_bids_to_shares(bk: InstrumentOrderBook, max_sell_shares: float) -> InstrumentOrderBook:
    rem = max(0.0, float(max_sell_shares))
    new_bids: List[BookLevel] = []
    for lv in bk.bids:
        if rem <= 1e-9:
            break
        take = min(rem, lv.size)
        rem -= take
        if take > 1e-7:
            new_bids.append(BookLevel(lv.price, round(take, 6)))
    return replace(bk, bids=tuple(new_bids))


def _check_quantized_fok_vertex_floor(
    candidate: CandidateStructure,
    proof: ArbitrageProofObject,
    books: Mapping[str, InstrumentOrderBook],
    holdings: Optional[Mapping[str, InventoryHolding]],
    ver: UniversalArbVerifier,
) -> Tuple[bool, float]:
    """
    Verifies that after Polymarket tick & 2-decimal cent/lot FOK quantization
    (`quantize_clob_fok_order`) and V2 taker fees, post-action token balances stay
    non-negative (`>= 0`) and worst-case net payoff across EVERY `omega in states`
    remains strictly `> 0.0`.
    """
    q_opt = float(proof.optimal_executable_quantity)
    if not proof.is_mathematically_proven_arb or q_opt <= 0.0 or not candidate.states:
        return False, -1.0

    inv_map = holdings or {}
    le_by_idx = {le.leg_index: le for le in proof.leg_executions}
    tok_delta: Dict[str, float] = {}
    cash_inflow = 0.0
    cash_outlay = 0.0
    fixed_gas = 0.0

    for idx, leg in enumerate(candidate.legs):
        req_sh = q_opt * float(leg.weight)
        at = leg.action_type
        if at == ActionType.BUY_CLOB:
            bk = books.get(leg.instrument_id)
            if bk is None or not bk.enable_order_book:
                return False, -1.0
            if leg.is_maker:
                raw_mp = leg.maker_price if leg.maker_price is not None else (bk.bids[0].price if bk.bids else 0.0)
                if raw_mp <= 0.0:
                    return False, -1.0
                q_mp, _ = quantize_polymarket_price(raw_mp, "BUY", explicit_tick_size=bk.tick_size, is_maker=True)
                cand_sh = math.floor((req_sh + 1e-9) * 100.0) / 100.0
                if cand_sh < bk.min_order_size - 1e-9:
                    return False, -1.0
                cash_outlay += math.ceil((cand_sh * q_mp - 1e-9) * 100.0) / 100.0
                tok_delta[leg.instrument_id] = tok_delta.get(leg.instrument_id, 0.0) + cand_sh
                fixed_gas += max(0.0, float(leg.gas_cost_usd))
            else:
                le = le_by_idx.get(idx)
                limit_px = (
                    le.worst_limit_price
                    if le is not None and le.worst_limit_price > 0.0
                    else (bk.asks[0].price if bk.asks else 0.0)
                )
                q_ord = quantize_clob_fok_order(
                    req_sh,
                    limit_px,
                    side="BUY",
                    fee_rate_bps=bk.fee_rate_bps,
                    fee_exponent=bk.fee_exponent,
                    explicit_tick_size=bk.tick_size,
                    min_order_size=bk.min_order_size,
                    min_marketable_buy_usd=(
                        ver.config.min_marketable_buy_usd if ver.config.enforce_min_marketable_notional else 0.0
                    ),
                )
                if not q_ord["valid"]:
                    return False, -1.0
                walked = ver._walk_ask_ladder_exact(
                    bk,
                    float(q_ord["delivered_net_shares"]),
                    fee_deduction_mode=ver.config.fee_deduction_mode,
                    max_price=float(q_ord["quantized_price"]) + 1e-9,
                )
                if walked is None:
                    return False, -1.0
                _, leg_acq_w, leg_fee_w, _, _, _ = walked
                cash_outlay += math.ceil((leg_acq_w + leg_fee_w - 1e-9) * 100.0) / 100.0
                tok_delta[leg.instrument_id] = tok_delta.get(leg.instrument_id, 0.0) + float(q_ord["delivered_net_shares"])
                fixed_gas += max(0.0, float(leg.gas_cost_usd))
        elif at == ActionType.SELL_CLOB:
            bk = books.get(leg.instrument_id)
            if bk is None or not bk.enable_order_book:
                return False, -1.0
            if leg.is_maker:
                raw_mp = leg.maker_price if leg.maker_price is not None else (bk.asks[0].price if bk.asks else 0.0)
                if raw_mp <= 0.0:
                    return False, -1.0
                q_mp, _ = quantize_polymarket_price(raw_mp, "SELL", explicit_tick_size=bk.tick_size, is_maker=True)
                cand_sh = math.floor((req_sh + 1e-9) * 100.0) / 100.0
                if cand_sh < bk.min_order_size - 1e-9:
                    return False, -1.0
                cash_inflow += math.floor((cand_sh * q_mp + 1e-9) * 100.0) / 100.0
                tok_delta[leg.instrument_id] = tok_delta.get(leg.instrument_id, 0.0) - cand_sh
                fixed_gas += max(0.0, float(leg.gas_cost_usd))
            else:
                le = le_by_idx.get(idx)
                limit_px = (
                    le.worst_limit_price
                    if le is not None and le.worst_limit_price > 0.0
                    else (bk.bids[0].price if bk.bids else 0.0)
                )
                q_ord = quantize_clob_fok_order(
                    req_sh,
                    limit_px,
                    side="SELL",
                    fee_rate_bps=bk.fee_rate_bps,
                    fee_exponent=bk.fee_exponent,
                    explicit_tick_size=bk.tick_size,
                    min_order_size=bk.min_order_size,
                )
                if not q_ord["valid"]:
                    return False, -1.0
                walked_b = ver._walk_bid_ladder_exact(
                    bk,
                    float(q_ord["delivered_net_shares"]),
                    min_price=max(0.0, float(q_ord["quantized_price"]) - 1e-9),
                )
                if walked_b is None:
                    return False, -1.0
                gross_rev_w, fee_w, _, _, _ = walked_b
                cash_inflow += math.floor((max(0.0, gross_rev_w - fee_w) + 1e-9) * 100.0) / 100.0
                tok_delta[leg.instrument_id] = tok_delta.get(leg.instrument_id, 0.0) - float(q_ord["delivered_net_shares"])
                fixed_gas += max(0.0, float(leg.gas_cost_usd))
        elif at == ActionType.USE_INVENTORY:
            inv = inv_map.get(leg.instrument_id)
            if inv is None or inv.is_d001_protected() or req_sh > float(inv.shares) + 1e-7:
                return False, -1.0
            q_inv = math.floor((req_sh + 1e-9) * 1_000_000.0) / 1_000_000.0
            bk = books.get(leg.instrument_id)
            if inv.mark_bid_per_share is not None and inv.mark_bid_per_share >= 0.0:
                opp_px = float(inv.mark_bid_per_share)
            elif bk is not None and bk.bids:
                opp_px, _, _ = compute_net_sell_proceeds_per_share(
                    bk.bids[0].price, fee_rate_bps=bk.fee_rate_bps, fee_exponent=bk.fee_exponent
                )
            else:
                opp_px = max(0.0, float(inv.cost_basis_per_share))
            cash_outlay += q_inv * opp_px
            tok_delta[leg.instrument_id] = tok_delta.get(leg.instrument_id, 0.0) + q_inv
        elif at == ActionType.CTF_SPLIT:
            q_ch = math.floor((req_sh + 1e-9) * 1_000_000.0) / 1_000_000.0
            cash_outlay += q_ch
            for tid in leg.related_instrument_ids:
                tok_delta[tid] = tok_delta.get(tid, 0.0) + q_ch
            fixed_gas += float(leg.gas_cost_usd) if leg.gas_cost_usd > 0.0 else ver.config.default_relayer_gas_usd
        elif at == ActionType.CTF_MERGE:
            q_ch = math.floor((req_sh + 1e-9) * 1_000_000.0) / 1_000_000.0
            cash_inflow += q_ch
            for tid in leg.related_instrument_ids:
                tok_delta[tid] = tok_delta.get(tid, 0.0) - q_ch
            fixed_gas += float(leg.gas_cost_usd) if leg.gas_cost_usd > 0.0 else ver.config.default_relayer_gas_usd
        elif at == ActionType.NEGRISK_CONVERT:
            q_ch = math.floor((req_sh + 1e-9) * 1_000_000.0) / 1_000_000.0
            m_b = len(leg.burned_no_instrument_ids)
            c_nr = min(0.25, max(0.0, float(leg.negrisk_fee_bips) / 10_000.0))
            one_minus_c = 1.0 - c_nr
            for no_id in leg.burned_no_instrument_ids:
                tok_delta[no_id] = tok_delta.get(no_id, 0.0) - q_ch
            for yes_id in leg.minted_yes_instrument_ids:
                tok_delta[yes_id] = tok_delta.get(yes_id, 0.0) + q_ch * one_minus_c
            if m_b >= 2:
                cash_inflow += float(m_b - 1) * q_ch * one_minus_c
            fixed_gas += float(leg.gas_cost_usd) if leg.gas_cost_usd > 0.0 else ver.config.default_relayer_gas_usd

    if any(v < -1e-5 for v in tok_delta.values()):
        return False, -1.0

    min_state_net = float("inf")
    base_net = cash_inflow - cash_outlay - fixed_gas - float(ver.config.settlement_gas_usd)
    for st in candidate.states:
        st_pay = sum(qty * float(st.instrument_payouts.get(tid, 0.0)) for tid, qty in tok_delta.items())
        st_net = base_net - float(st.extra_settlement_cost_usd) + st_pay
        if st_net < min_state_net:
            min_state_net = st_net

    return (min_state_net > 1e-9, min_state_net)


def _verify_and_simulate_fok_lot_safe(
    candidate: CandidateStructure,
    books: Mapping[str, InstrumentOrderBook],
    holdings: Optional[Mapping[str, InventoryHolding]],
    ver: UniversalArbVerifier,
) -> Optional[ArbitrageProofObject]:
    """
    Runs `ver.verify_and_simulate(...)` and enforces exact post-tick/cent FOK lot
    quantization safety (`_check_quantized_fok_vertex_floor`). If fractional book
    depth produces asymmetric FOK lot rounding, attempts integer-lot (`floor(q)`)
    and 10-share-lot (`floor(q / 10) * 10`) alignment; returns `None` if no lot-aligned
    clip preserves strictly positive worst-case vertex payoff.
    """
    proof = ver.verify_and_simulate(candidate, books, holdings=holdings)
    if not proof.is_mathematically_proven_arb or proof.min_state_net_payoff_usd <= 0.0:
        return proof

    ok_q, _ = _check_quantized_fok_vertex_floor(candidate, proof, books, holdings, ver)
    if ok_q:
        return proof

    q_opt = float(proof.optimal_executable_quantity)
    anchor_leg = next(
        (lg for lg in candidate.legs if lg.action_type in (ActionType.BUY_CLOB, ActionType.SELL_CLOB) and not lg.is_maker and lg.instrument_id in books),
        None,
    )
    if anchor_leg is None:
        return None

    trial_qs: List[float] = []
    q_int1 = float(int(math.floor(q_opt + 1e-9)))
    if q_int1 >= 1.0 and q_int1 < q_opt - 1e-6:
        trial_qs.append(q_int1)
    q_int10 = float((int(math.floor(q_opt + 1e-9)) // 10) * 10)
    if q_int10 >= 10.0 and q_int10 not in trial_qs and q_int10 < q_opt - 1e-6:
        trial_qs.append(q_int10)

    for q_try in trial_qs:
        capped_books = dict(books)
        bk_a = capped_books[anchor_leg.instrument_id]
        cap_sh = q_try * float(anchor_leg.weight)
        if anchor_leg.action_type == ActionType.BUY_CLOB:
            capped_books[anchor_leg.instrument_id] = _cap_book_asks_to_net_shares(
                bk_a, cap_sh, ver.config.fee_deduction_mode
            )
        else:
            capped_books[anchor_leg.instrument_id] = _cap_book_bids_to_shares(bk_a, cap_sh)
        pr_try = ver.verify_and_simulate(candidate, capped_books, holdings=holdings)
        if pr_try.is_mathematically_proven_arb and pr_try.min_state_net_payoff_usd > 0.0:
            ok_try, _ = _check_quantized_fok_vertex_floor(candidate, pr_try, books, holdings, ver)
            if ok_try:
                return pr_try
    return None


def _find_adversarial_unit_subset_void_state(
    markets: Sequence[PolytopeMarketSpec],
    states: Sequence[StateSpec],
    net_tok: Mapping[str, float],
    cash_flow_usd: float,
    claimed_min_net_usd: float,
    per_state_cash_base: Optional[Mapping[str, float]] = None,
) -> Optional[StateSpec]:
    m_list = list(markets)
    if len(m_list) <= 1:
        return None
    is_atomic_cohort, units, void_yes_vec = _analyze_cancellation_units(m_list)
    if is_atomic_cohort or len(units) < 2:
        return None
    base_states = [st for st in states if not st.is_edge_or_void_state]
    if not base_states:
        return None

    tok_pairs = [(m.yes_token_id, m.no_token_id) for m in m_list]
    ordered_toks = [t for pair in tok_pairs for t in pair]

    def _sig(payouts: Mapping[str, float]) -> Tuple[float, ...]:
        return tuple(round(float(payouts.get(t, 0.0)), 6) for t in ordered_toks)

    existing_sigs = {_sig(st.instrument_payouts) for st in states}
    existing_ids = {st.state_id for st in states}

    unit_void_pay: List[float] = []
    for u_members in units:
        pv = 0.0
        for j_idx in u_members:
            yj, nj = tok_pairs[j_idx]
            vy = void_yes_vec[j_idx]
            pv += float(net_tok.get(yj, 0.0)) * vy + float(net_tok.get(nj, 0.0)) * (1.0 - vy)
        unit_void_pay.append(pv)

    best_net = float("inf")
    best_st: Optional[StateSpec] = None
    best_mask = 0
    full_mask = (1 << len(units)) - 1
    for st in base_states:
        cash_base = float(
            per_state_cash_base.get(st.state_id, cash_flow_usd - float(st.extra_settlement_cost_usd))
            if per_state_cash_base is not None
            else (cash_flow_usd - float(st.extra_settlement_cost_usd))
        )
        tot = cash_base
        u_mask = 0
        for ui, u_members in enumerate(units):
            p_st = 0.0
            for j_idx in u_members:
                yj, nj = tok_pairs[j_idx]
                p_st += (
                    float(net_tok.get(yj, 0.0)) * float(st.instrument_payouts.get(yj, 0.0))
                    + float(net_tok.get(nj, 0.0)) * float(st.instrument_payouts.get(nj, 0.0))
                )
            p_vd = unit_void_pay[ui]
            if p_vd < p_st - 1e-9:
                tot += p_vd
                u_mask |= (1 << ui)
            else:
                tot += p_st
        if u_mask == 0 or u_mask == full_mask:
            continue
        if tot < best_net:
            best_net = tot
            best_st = st
            best_mask = u_mask

    if best_st is None:
        return None
    if not (best_net < float(claimed_min_net_usd) - 1e-5 or (best_net <= 1e-6 and float(claimed_min_net_usd) > 0.0)):
        return None

    pmap = dict(best_st.instrument_payouts)
    for ui, u_members in enumerate(units):
        if (best_mask >> ui) & 1:
            for j_idx in u_members:
                yj, nj = tok_pairs[j_idx]
                pmap[yj] = void_yes_vec[j_idx]
                pmap[nj] = 1.0 - void_yes_vec[j_idx]
    if _sig(pmap) in existing_sigs:
        return None
    sid = f"ADV_UNIT_VOID_{best_st.state_id}_M{best_mask:x}"
    if sid in existing_ids:
        sid = f"{sid}_{len(existing_ids)}"
    return StateSpec(
        state_id=sid,
        instrument_payouts=pmap,
        probability=0.0,
        is_edge_or_void_state=True,
        description=f"Adversarial O(U) unit-subset void from {best_st.state_id} mask=0x{best_mask:x}",
    )


def _cand_net_tokens_at_q(cand: CandidateStructure, q_opt: float) -> Dict[str, float]:
    tok_net: Dict[str, float] = {}
    for lg in cand.legs:
        q_leg = q_opt * float(lg.weight)
        if lg.action_type in (ActionType.BUY_CLOB, ActionType.USE_INVENTORY):
            tok_net[lg.instrument_id] = tok_net.get(lg.instrument_id, 0.0) + q_leg
        elif lg.action_type == ActionType.SELL_CLOB:
            tok_net[lg.instrument_id] = tok_net.get(lg.instrument_id, 0.0) - q_leg
        elif lg.action_type == ActionType.CTF_SPLIT:
            for tid in lg.related_instrument_ids:
                tok_net[tid] = tok_net.get(tid, 0.0) + q_leg
        elif lg.action_type == ActionType.CTF_MERGE:
            for tid in lg.related_instrument_ids:
                tok_net[tid] = tok_net.get(tid, 0.0) - q_leg
        elif lg.action_type == ActionType.NEGRISK_CONVERT:
            omc = 1.0 - min(0.25, max(0.0, float(lg.negrisk_fee_bips) / 10_000.0))
            for tid in lg.burned_no_instrument_ids:
                tok_net[tid] = tok_net.get(tid, 0.0) - q_leg
            for tid in lg.minted_yes_instrument_ids:
                tok_net[tid] = tok_net.get(tid, 0.0) + q_leg * omc
    return tok_net


def _proof_cash_bases(proof: ArbitrageProofObject) -> Tuple[Dict[str, float], float]:
    per_state_cash = {
        sb.state_id: (
            float(sb.certain_cash_flows_usd)
            - float(sb.acquisition_costs_usd)
            - float(sb.fees_usd)
            - float(sb.conversion_costs_usd)
            - float(sb.settlement_costs_usd)
        )
        for sb in proof.state_payoffs
    }
    cb = proof.cost_breakdown
    default_cash = (
        float(cb.certain_cash_flows_usd)
        - float(cb.acquisition_costs_usd)
        - float(cb.taker_fees_usd)
        - float(cb.conversion_costs_usd)
        - float(cb.gas_costs_usd)
        - float(cb.lockup_capital_cost_usd)
        - float(cb.settlement_costs_usd)
    )
    return per_state_cash, default_cash


def _verify_polytope_cand_with_unit_subset_voids(
    cand: CandidateStructure,
    books: Mapping[str, InstrumentOrderBook],
    holdings: Optional[Mapping[str, InventoryHolding]],
    ver: UniversalArbVerifier,
    markets: Sequence[PolytopeMarketSpec],
    active_states: List[StateSpec],
) -> Tuple[CandidateStructure, Optional[ArbitrageProofObject]]:
    cur_cand = cand
    cur_proof = _verify_and_simulate_fok_lot_safe(cur_cand, books, holdings, ver)
    for _ in range(32):
        if (
            cur_proof is None
            or not cur_proof.is_mathematically_proven_arb
            or cur_proof.min_state_net_payoff_usd <= 0.0
        ):
            return cur_cand, cur_proof
        tok_net = _cand_net_tokens_at_q(cur_cand, float(cur_proof.optimal_executable_quantity))
        per_state_cash, default_cash = _proof_cash_bases(cur_proof)
        bad_void = _find_adversarial_unit_subset_void_state(
            markets,
            cur_cand.states,
            tok_net,
            default_cash,
            float(cur_proof.min_state_net_payoff_usd),
            per_state_cash_base=per_state_cash,
        )
        if bad_void is None:
            return cur_cand, cur_proof
        if all(s.state_id != bad_void.state_id for s in active_states):
            active_states.append(bad_void)
        cur_cand = replace(cur_cand, states=tuple(cur_cand.states) + (bad_void,))
        cur_proof = _verify_and_simulate_fok_lot_safe(cur_cand, books, holdings, ver)

    if (
        cur_proof is not None
        and cur_proof.is_mathematically_proven_arb
        and cur_proof.min_state_net_payoff_usd > 0.0
    ):
        tok_net = _cand_net_tokens_at_q(cur_cand, float(cur_proof.optimal_executable_quantity))
        per_state_cash, default_cash = _proof_cash_bases(cur_proof)
        if (
            _find_adversarial_unit_subset_void_state(
                markets,
                cur_cand.states,
                tok_net,
                default_cash,
                float(cur_proof.min_state_net_payoff_usd),
                per_state_cash_base=per_state_cash,
            )
            is not None
        ):
            return cur_cand, None
    return cur_cand, cur_proof


def solve_marginal_polytope_arb(
    *,
    component_id: str,
    markets: Sequence[PolytopeMarketSpec],
    books: Mapping[str, InstrumentOrderBook],
    states: Sequence[StateSpec],
    verifier: Optional[UniversalArbVerifier] = None,
    holdings: Optional[Mapping[str, InventoryHolding]] = None,
    negrisk_fee_bips: int = 0,
    compute_frank_wolfe: bool = True,
    try_minimal_2leg_projection: bool = True,
    cutting_plane_worst_state_oracle: Optional[Callable[[Mapping[str, float]], Optional[StateSpec]]] = None,
    max_cutting_planes: int = 16,
) -> List[PolytopeCandidateResult]:
    """
    End-to-end Marginal Polytope Arbitrage Solver on a correlated component `(markets, states)`:
      1. Optionally computes Bregman-KL Frank-Wolfe projection `D_KL(mu* || p_mid)` against valid `states`.
      2. Solves the exact piecewise-linear L2 Super-Replication LP (with optional Lazy Cutting-Plane
         state generation if `cutting_plane_worst_state_oracle` discovers missing exponential states, plus
         exact `O(U)` adversarial unit-subset void separation).
      3. Extracts both the unrestricted optimal portfolio AND (if `>= 3` CLOB legs) searches minimal
         2-token projections to produce `D-007` sub-`$500` live-eligible structures when possible.
      4. Verifies every portfolio through `UniversalArbVerifier.verify_and_simulate(...)` across all states.
    """
    ver = verifier or UniversalArbVerifier()
    if not markets or not states:
        return []
    if any(
        str(m.cancel_rule_tag or "").strip().upper() not in {
            "", "50_50", "NEGRISK_NO", "NEGRISK_YES",
            "CANCEL_RESOLVES_NO", "CANCEL_RESOLVES_YES", "CANCEL_RESOLVES_NEITHER", "ATOMIC_COHORT",
        }
        for m in markets
    ):
        return []

    active_states: List[StateSpec] = _ensure_polytope_void_states(markets, states)
    # 1. Frank-Wolfe Bregman-KL projection over market midpoints (YES tokens)
    fw_res: Optional[FrankWolfeResult] = None
    if compute_frank_wolfe:
        p_mids: List[float] = []
        yes_ids: List[str] = []
        for m in markets:
            bk = books.get(m.yes_token_id)
            if bk and bk.bids and bk.asks:
                mid = 0.5 * (bk.bids[0].price + bk.asks[0].price)
            elif bk and bk.asks:
                mid = bk.asks[0].price
            elif bk and bk.bids:
                mid = bk.bids[0].price
            else:
                mid = 0.5
            p_mids.append(mid)
            yes_ids.append(m.yes_token_id)
        vertices = [[float(st.instrument_payouts.get(yid, 0.0)) for yid in yes_ids] for st in active_states]
        fw_res = frank_wolfe_polytope_projection(p_mids, vertices)

    # 2. Full-component LP with exact O(U) unit-subset void cuts + optional external Cutting-Plane oracle
    cut_iters = 0
    ext_cut_iters = 0
    max_unit_void_cuts = max(max_cutting_planes, 64)
    sol: Optional[LPSolution] = None
    var_meta: List[Dict[str, Any]] = []
    worst_profit = 0.0

    for _cp in range(max_cutting_planes + max_unit_void_cuts + 1):
        sol, var_meta, worst_profit = _solve_l2_polytope_lp_internal(
            markets=markets,
            books=books,
            states=active_states,
            holdings=holdings,
            max_budget_usd=ver.config.max_budget_usd,
            negrisk_fee_bips=negrisk_fee_bips,
            fee_deduction_mode=ver.config.fee_deduction_mode,
        )
        if sol.status != "OPTIMAL" or worst_profit <= 1e-4:
            break
        # Compute net token holdings per instrument and immediate cash flow from LP solution
        net_tok: Dict[str, float] = {}
        cash_flow = 0.0
        for v_id, meta in enumerate(var_meta):
            q = float(sol.x[v_id])
            if q <= 1e-6:
                continue
            k = meta["kind"]
            if k == "BUY_CLOB":
                net_tok[meta["token_id"]] = net_tok.get(meta["token_id"], 0.0) + q
                cash_flow -= q * float(meta.get("net_cost_ps", 0.0))
            elif k == "USE_INVENTORY":
                net_tok[meta["token_id"]] = net_tok.get(meta["token_id"], 0.0) + q
                cash_flow -= q * float(meta.get("cost_basis_ps", 0.0))
            elif k == "SELL_CLOB":
                net_tok[meta["token_id"]] = net_tok.get(meta["token_id"], 0.0) - q
                cash_flow += q * float(meta.get("net_proceeds_ps", 0.0))
            elif k == "CTF_SPLIT":
                net_tok[meta["yes_token_id"]] = net_tok.get(meta["yes_token_id"], 0.0) + q
                net_tok[meta["no_token_id"]] = net_tok.get(meta["no_token_id"], 0.0) + q
                cash_flow -= q
            elif k == "CTF_MERGE":
                net_tok[meta["yes_token_id"]] = net_tok.get(meta["yes_token_id"], 0.0) - q
                net_tok[meta["no_token_id"]] = net_tok.get(meta["no_token_id"], 0.0) - q
                cash_flow += q
            elif k == "NEGRISK_Z":
                omc = float(meta.get("one_minus_c", 1.0 - min(0.5, max(0, int(negrisk_fee_bips)) / 10_000.0)))
                for ytid in meta.get("yes_token_ids", ()):
                    net_tok[ytid] = net_tok.get(ytid, 0.0) + q * omc
                cash_flow -= q * omc
            elif k == "NEGRISK_U":
                omc = float(meta.get("one_minus_c", 1.0 - min(0.5, max(0, int(negrisk_fee_bips)) / 10_000.0)))
                net_tok[meta["no_token_id"]] = net_tok.get(meta["no_token_id"], 0.0) - q
                net_tok[meta["yes_token_id"]] = net_tok.get(meta["yes_token_id"], 0.0) - q * omc
                cash_flow += q * omc

        if cut_iters < max_unit_void_cuts:
            bad_void = _find_adversarial_unit_subset_void_state(
                markets,
                active_states,
                net_tok,
                cash_flow,
                worst_profit,
            )
            if bad_void is not None:
                active_states = active_states + [bad_void]
                cut_iters += 1
                continue

        if cutting_plane_worst_state_oracle is None or ext_cut_iters >= max_cutting_planes:
            break
        bad_state = cutting_plane_worst_state_oracle(net_tok)
        if bad_state is None:
            break
        if any(s.state_id == bad_state.state_id for s in active_states):
            break
        active_states = _ensure_polytope_void_states(markets, active_states + [bad_state])
        ext_cut_iters += 1
        cut_iters += 1

    out: List[PolytopeCandidateResult] = []
    # Evaluate BOTH full (CLOB+CTF+NegRisk) AND pure-CLOB-no-split if full fails `INSUFFICIENT_L2_DEPTH_OR_MIN_NOTIONAL`
    # or has sub-5-share fringe split legs violating min_order_size!
    candidate_passes: List[Tuple[LPSolution, List[Dict[str, Any]], float, str, float]] = []
    if sol is not None and sol.status == "OPTIMAL" and worst_profit > 1e-4:
        candidate_passes.append((sol, var_meta, worst_profit, "FULL", 0.25))
        candidate_passes.append((sol, var_meta, worst_profit, "FULL_PRUNED5", 4.999))
        sol_nosplit, vm_nosplit, wp_nosplit = _solve_l2_polytope_lp_internal(
            markets=markets,
            books=books,
            states=active_states,
            holdings=holdings,
            max_budget_usd=ver.config.max_budget_usd,
            allow_ctf_split_merge=False,
            negrisk_fee_bips=negrisk_fee_bips,
            fee_deduction_mode=ver.config.fee_deduction_mode,
        )
        if sol_nosplit.status == "OPTIMAL" and wp_nosplit > 1e-4:
            candidate_passes.append((sol_nosplit, vm_nosplit, wp_nosplit, "CLOB_NOSPLIT", 0.25))

    best_full_res: Optional[PolytopeCandidateResult] = None
    for s_pass, vm_pass, wp_pass, _tag, thresh in candidate_passes:
        conv = _lp_solution_to_candidate(
            candidate_id=f"V7_POLYTOPE_{component_id}_FULL",
            family="V7_POLYTOPE_MARGINAL_ARB",
            sol=s_pass,
            var_meta=vm_pass,
            markets=markets,
            states=active_states,
            negrisk_fee_bips=negrisk_fee_bips,
            min_share_threshold=thresh,
        )
        if conv is None:
            continue
        cand_p, n_clob_p, is_atom_p = conv
        cand_p, proof_p = _verify_polytope_cand_with_unit_subset_voids(
            cand_p, books, holdings, ver, markets, active_states
        )
        if proof_p is None:
            continue
        res_p = PolytopeCandidateResult(
            candidate=cand_p,
            proof=proof_p,
            lp_objective_usd=round(wp_pass, 6),
            frank_wolfe=fw_res,
            num_clob_legs=n_clob_p,
            is_atomic_ctf_or_negrisk=is_atom_p,
            used_cutting_plane_iterations=cut_iters,
        )
        if best_full_res is None:
            best_full_res = res_p
        else:
            p_old = best_full_res.proof
            if (proof_p.is_mathematically_proven_arb and not p_old.is_mathematically_proven_arb) or (
                proof_p.is_mathematically_proven_arb == p_old.is_mathematically_proven_arb
                and proof_p.four_value_ledger.executable_l2_net_usd > p_old.four_value_ledger.executable_l2_net_usd
            ):
                best_full_res = res_p

    if best_full_res is not None:
        if best_full_res.proof.is_mathematically_proven_arb and best_full_res.proof.min_state_net_payoff_usd > 0.0:
            out.append(best_full_res)
        cand = best_full_res.candidate
        n_clob = best_full_res.num_clob_legs
        if True:
            # 3. If best portfolio uses >= 3 CLOB legs, search restricted <= 2-token projections
            #    so sub-$500 NAV accounts get D-007 live-eligible candidates when one exists!
            if try_minimal_2leg_projection and n_clob >= 3:
                active_tokens = sorted(
                    {
                        lg.instrument_id
                        for lg in cand.legs
                        if lg.action_type in (ActionType.BUY_CLOB, ActionType.SELL_CLOB) and lg.instrument_id
                    }
                )
                best_2_res: Optional[PolytopeCandidateResult] = None
                for i in range(len(active_tokens)):
                    for j in range(i + 1, len(active_tokens)):
                        pair = (active_tokens[i], active_tokens[j])
                        s2, vm2, wp2 = _solve_l2_polytope_lp_internal(
                            markets=markets,
                            books=books,
                            states=active_states,
                            holdings=holdings,
                            max_budget_usd=ver.config.max_budget_usd,
                            negrisk_fee_bips=negrisk_fee_bips,
                            restrict_to_clob_tokens=pair,
                            fee_deduction_mode=ver.config.fee_deduction_mode,
                        )
                        if s2.status == "OPTIMAL" and wp2 > 1e-4:
                            c2_t = _lp_solution_to_candidate(
                                candidate_id=f"V7_POLYTOPE_{component_id}_2LEG_{i}_{j}",
                                family="V7_POLYTOPE_MARGINAL_ARB_2LEG",
                                sol=s2,
                                var_meta=vm2,
                                markets=markets,
                                states=active_states,
                                negrisk_fee_bips=negrisk_fee_bips,
                            )
                            if c2_t is None:
                                continue
                            cand2, nc2, isa2 = c2_t
                            cand2, pr2 = _verify_polytope_cand_with_unit_subset_voids(
                                cand2, books, holdings, ver, markets, active_states
                            )
                            if pr2 is not None and pr2.is_mathematically_proven_arb and pr2.four_value_ledger.executable_l2_net_usd > 0.0:
                                if best_2_res is None or pr2.four_value_ledger.executable_l2_net_usd > best_2_res.proof.four_value_ledger.executable_l2_net_usd:
                                    best_2_res = PolytopeCandidateResult(
                                        candidate=cand2,
                                        proof=pr2,
                                        lp_objective_usd=round(wp2, 6),
                                        frank_wolfe=fw_res,
                                        num_clob_legs=nc2,
                                        is_atomic_ctf_or_negrisk=isa2,
                                        used_cutting_plane_iterations=cut_iters,
                                    )
                if best_2_res is not None:
                    out.append(best_2_res)

    out.sort(
        key=lambda r: (
            0 if not r.proof.d007_sub500_multileg_quarantine else 1,
            -r.proof.capital_efficiency_bps_per_hr,
            -r.proof.four_value_ledger.executable_l2_net_usd,
        )
    )
    return out
