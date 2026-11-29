"""Pure-Python 3.12 stdlib statistical, cointegration, hedge-ratio & causal PCA engine."""

from __future__ import annotations

from dataclasses import dataclass
import math
import statistics
from typing import Any, Literal, Mapping, Optional, Sequence


EPS_ZERO: float = 1e-12
EPS_VAR: float = 1e-15
DEFAULT_RIDGE: float = 1e-10
MAX_Z: float = 38.0
_STD_NORMAL = statistics.NormalDist(0.0, 1.0)


class StatsError(ValueError):
    """Domain error for invalid statistical inputs or insufficient history."""


class LinAlgError(StatsError):
    """Numerical linear algebra failure (singular or non-SPD matrix)."""


# ---------------------------------------------------------------------------
# Scalar / Float-Compatible Wrapper Helpers
# ---------------------------------------------------------------------------


class ScalarEstimate(float):
    """Float subclass carrying structured diagnostic attributes from its parent result."""

    _result: Any

    def __new__(cls, value: float, result: Any) -> ScalarEstimate:
        obj = super().__new__(cls, float(value))
        obj._result = result
        return obj

    def __getattr__(self, name: str) -> Any:
        return getattr(self._result, name)

    @property
    def result(self) -> Any:
        return self._result


# ---------------------------------------------------------------------------
# Numerical & Validation Primitives
# ---------------------------------------------------------------------------


def _norm_cdf(z: float) -> float:
    zc = max(-MAX_Z, min(MAX_Z, float(z)))
    return _STD_NORMAL.cdf(zc)


def _norm_two_sided_p(z: float) -> float:
    if not math.isfinite(z):
        return 1.0
    return max(0.0, min(1.0, math.erfc(abs(float(z)) / math.sqrt(2.0))))


def is_finite_seq(xs: Sequence[float]) -> bool:
    try:
        return all(math.isfinite(float(x)) for x in xs)
    except (TypeError, ValueError):
        return False


def sanitize_series(
    xs: Sequence[float],
    *,
    drop_non_finite: bool = False,
    require_positive: bool = False,
    name: str = "series",
) -> list[float]:
    out: list[float] = []
    for idx, raw in enumerate(xs):
        try:
            val = float(raw)
        except (TypeError, ValueError) as exc:
            if drop_non_finite:
                continue
            raise StatsError(f"{name}[{idx}] is not convertible to float: {raw!r}") from exc
        if not math.isfinite(val):
            if drop_non_finite:
                continue
            raise StatsError(f"{name}[{idx}] must be finite, got {val!r}")
        if require_positive and val <= 0.0:
            raise StatsError(f"{name}[{idx}] must be > 0, got {val!r}")
        out.append(val)
    return out


def _normalize_design_x(
    x: Sequence[float] | Sequence[Sequence[float]],
    n_expected: int,
    *,
    require_positive: bool = False,
) -> tuple[list[list[float]], int, bool]:
    """Normalize 1D sequence or T x k matrix into list[list[float]] of shape (n_expected, k)."""
    if len(x) == 0:
        raise StatsError("Predictor sequence x cannot be empty")
    first = x[0]
    if isinstance(first, (list, tuple)):
        if len(x) != n_expected:
            raise StatsError(f"Length mismatch: len(y)={n_expected}, len(x)={len(x)}")
        k = len(first)
        if k == 0:
            raise StatsError("Predictor matrix x must have at least 1 column")
        mat: list[list[float]] = []
        for r_idx, row in enumerate(x):
            if not isinstance(row, (list, tuple)) or len(row) != k:
                raise StatsError(f"Inconsistent predictor row width at index {r_idx}")
            mat.append(sanitize_series(row, require_positive=require_positive, name=f"x[{r_idx}]"))
        return mat, k, False
    if len(x) != n_expected:
        raise StatsError(f"Length mismatch: len(y)={n_expected}, len(x)={len(x)}")
    vec = sanitize_series(x, require_positive=require_positive, name="x")  # type: ignore[arg-type]
    return [[v] for v in vec], 1, True


def vec_dot(a: Sequence[float], b: Sequence[float]) -> float:
    if len(a) != len(b):
        raise StatsError(f"Vector length mismatch: {len(a)} != {len(b)}")
    return math.fsum(float(x) * float(y) for x, y in zip(a, b))


def vec_norm(a: Sequence[float]) -> float:
    if not a:
        return 0.0
    vals = [float(x) for x in a]
    scale = max(abs(v) for v in vals)
    if scale == 0.0:
        return 0.0
    return scale * math.sqrt(math.fsum((v / scale) ** 2 for v in vals))


def mat_transpose(A: Sequence[Sequence[float]]) -> list[list[float]]:
    if not A:
        return []
    cols = len(A[0])
    for r in A:
        if len(r) != cols:
            raise StatsError("Irregular matrix row widths in mat_transpose")
    return [[float(A[r][c]) for r in range(len(A))] for c in range(cols)]


def mat_vec(A: Sequence[Sequence[float]], x: Sequence[float]) -> list[float]:
    if not A:
        return []
    cols = len(A[0])
    if len(x) != cols:
        raise StatsError(f"mat_vec dimension mismatch: {cols} != {len(x)}")
    return [math.fsum(float(a) * float(b) for a, b in zip(row, x)) for row in A]


def mat_mul(A: Sequence[Sequence[float]], B: Sequence[Sequence[float]]) -> list[list[float]]:
    if not A or not B:
        return []
    m = len(A)
    k = len(A[0])
    if len(B) != k:
        raise StatsError(f"mat_mul dimension mismatch: cols(A)={k} != rows(B)={len(B)}")
    n = len(B[0])
    bt = mat_transpose(B)
    out: list[list[float]] = []
    for i in range(m):
        row_a = A[i]
        out.append([math.fsum(float(a) * float(b) for a, b in zip(row_a, bt[j])) for j in range(n)])
    return out


def mat_eye(n: int, scale: float = 1.0) -> list[list[float]]:
    return [[scale if i == j else 0.0 for j in range(n)] for i in range(n)]


def mat_symmetrize(A: Sequence[Sequence[float]]) -> list[list[float]]:
    n = len(A)
    out = [[0.0] * n for _ in range(n)]
    for i in range(n):
        for j in range(i, n):
            v = 0.5 * (float(A[i][j]) + float(A[j][i]))
            out[i][j] = v
            out[j][i] = v
    return out


def solve_linear_system(
    A: Sequence[Sequence[float]],
    b: Sequence[float],
    *,
    ridge: float = 0.0,
    allow_ridge_fallback: bool = True,
) -> list[float]:
    n = len(A)
    if n == 0 or len(b) != n:
        raise LinAlgError(f"Invalid linear system dimensions: n={n}, len(b)={len(b)}")
    for row in A:
        if len(row) != n:
            raise LinAlgError("Matrix A must be square")

    trace_scale = max(1.0, math.fsum(abs(float(A[i][i])) for i in range(n)) / n)
    schedules = (ridge,)
    if allow_ridge_fallback:
        schedules = (ridge, max(ridge, 1e-12 * trace_scale), max(ridge, 1e-10 * trace_scale), max(ridge, 1e-8 * trace_scale), max(ridge, 1e-6 * trace_scale))

    last_err: Optional[str] = None
    for reg in schedules:
        M = [[float(A[i][j]) + (reg if i == j else 0.0) for j in range(n)] for i in range(n)]
        rhs = [float(b[i]) for i in range(n)]
        row_scales = [max((abs(v) for v in M[i]), default=0.0) for i in range(n)]
        if any(s == 0.0 for s in row_scales):
            last_err = "Zero row encountered"
            continue

        ok = True
        for k in range(n):
            piv_row = k
            best_ratio = -1.0
            for r in range(k, n):
                ratio = abs(M[r][k]) / max(EPS_VAR, row_scales[r])
                if ratio > best_ratio:
                    best_ratio = ratio
                    piv_row = r
            if abs(M[piv_row][k]) <= 1e-13 * max(1.0, row_scales[piv_row]):
                ok = False
                last_err = f"Near-singular pivot at col {k}"
                break
            if piv_row != k:
                M[k], M[piv_row] = M[piv_row], M[k]
                rhs[k], rhs[piv_row] = rhs[piv_row], rhs[k]
                row_scales[k], row_scales[piv_row] = row_scales[piv_row], row_scales[k]

            piv = M[k][k]
            for r in range(k + 1, n):
                factor = M[r][k] / piv
                if factor == 0.0:
                    continue
                M[r][k] = 0.0
                for c in range(k + 1, n):
                    M[r][c] -= factor * M[k][c]
                rhs[r] -= factor * rhs[k]

        if not ok:
            continue

        x = [0.0] * n
        for i in range(n - 1, -1, -1):
            s = rhs[i] - math.fsum(M[i][j] * x[j] for j in range(i + 1, n))
            x[i] = s / M[i][i]
        return x

    raise LinAlgError(last_err or "Linear system solve failed")


def mat_inv(
    A: Sequence[Sequence[float]],
    *,
    ridge: float = 0.0,
    allow_ridge_fallback: bool = True,
) -> list[list[float]]:
    n = len(A)
    if n == 0:
        return []
    cols: list[list[float]] = []
    for j in range(n):
        ej = [1.0 if i == j else 0.0 for i in range(n)]
        cols.append(solve_linear_system(A, ej, ridge=ridge, allow_ridge_fallback=allow_ridge_fallback))
    return [[cols[j][i] for j in range(n)] for i in range(n)]


def cholesky_spd(
    A: Sequence[Sequence[float]],
    *,
    jitter_schedule: tuple[float, ...] = (0.0, 1e-12, 1e-10, 1e-8, 1e-6),
) -> tuple[list[list[float]], float]:
    n = len(A)
    if n == 0:
        raise LinAlgError("Empty matrix for Cholesky")
    S = mat_symmetrize(A)
    max_diag = max(1.0, max(abs(S[i][i]) for i in range(n)))
    for jit in jitter_schedule:
        reg = jit * max_diag
        L = [[0.0] * n for _ in range(n)]
        ok = True
        for i in range(n):
            for j in range(i + 1):
                s = math.fsum(L[i][k] * L[j][k] for k in range(j))
                val = S[i][j] + (reg if i == j else 0.0) - s
                if i == j:
                    if val <= 1e-15 * max_diag:
                        ok = False
                        break
                    L[i][j] = math.sqrt(val)
                else:
                    L[i][j] = val / L[j][j]
            if not ok:
                break
        if ok:
            return L, reg
    raise LinAlgError("Matrix is not positive definite after jitter schedule")


def solve_cholesky(L: Sequence[Sequence[float]], b: Sequence[float]) -> list[float]:
    n = len(L)
    if len(b) != n:
        raise LinAlgError("Dimension mismatch in solve_cholesky")
    y = [0.0] * n
    for i in range(n):
        s = float(b[i]) - math.fsum(L[i][k] * y[k] for k in range(i))
        y[i] = s / L[i][i]
    x = [0.0] * n
    for i in range(n - 1, -1, -1):
        s = y[i] - math.fsum(L[k][i] * x[k] for k in range(i + 1, n))
        x[i] = s / L[i][i]
    return x


def ldlt_symmetric(
    A: Sequence[Sequence[float]],
    *,
    tol: float = 1e-14,
) -> tuple[list[list[float]], list[float]]:
    n = len(A)
    if n == 0:
        raise LinAlgError("Empty matrix for LDLT")
    S = mat_symmetrize(A)
    L = mat_eye(n, 1.0)
    D = [0.0] * n
    for j in range(n):
        s_diag = math.fsum(L[j][k] * L[j][k] * D[k] for k in range(j))
        d_val = S[j][j] - s_diag
        D[j] = d_val if abs(d_val) > tol else 0.0
        for i in range(j + 1, n):
            if abs(D[j]) <= tol:
                L[i][j] = 0.0
            else:
                s_off = math.fsum(L[i][k] * L[j][k] * D[k] for k in range(j))
                L[i][j] = (S[i][j] - s_off) / D[j]
    return L, D


def symmetric_jacobi_eigen(
    A: Sequence[Sequence[float]],
    *,
    max_sweeps: int = 60,
    tol: float = 1e-13,
) -> tuple[list[float], list[list[float]]]:
    """Threshold cyclic Jacobi eigensolver on symmetric n x n matrix A.

    Returns (eigenvalues_descending, eigenvectors_columns) where eigenvectors_columns[r][c]
    is row r of eigenvector c, with deterministic canonical eigenvector signs.
    """
    n = len(A)
    if n == 0:
        return [], []
    M = mat_symmetrize(A)
    V = mat_eye(n, 1.0)
    if n == 1:
        return [M[0][0]], [[1.0]]

    diag_scale = max(1.0, max(abs(M[i][i]) for i in range(n)))
    stop_tol = tol * diag_scale

    for sweep in range(max_sweeps):
        off_sq = 0.0
        for p in range(n - 1):
            for q in range(p + 1, n):
                off_sq += M[p][q] * M[p][q]
        if math.sqrt(2.0 * off_sq) <= stop_tol:
            break
        thresh = 0.2 * math.sqrt(2.0 * off_sq) / (n * n) if sweep < 4 else 0.0
        for p in range(n - 1):
            for q in range(p + 1, n):
                apq = M[p][q]
                if abs(apq) <= thresh or abs(apq) <= stop_tol * 0.01:
                    continue
                app = M[p][p]
                aqq = M[q][q]
                tau = (aqq - app) / (2.0 * apq)
                if tau >= 0.0:
                    t = 1.0 / (tau + math.sqrt(1.0 + tau * tau))
                else:
                    t = -1.0 / (-tau + math.sqrt(1.0 + tau * tau))
                c = 1.0 / math.sqrt(1.0 + t * t)
                s = t * c

                M[p][p] = app - t * apq
                M[q][q] = aqq + t * apq
                M[p][q] = 0.0
                M[q][p] = 0.0

                for r in range(n):
                    if r == p or r == q:
                        continue
                    mrp = M[r][p]
                    mrq = M[r][q]
                    new_rp = c * mrp - s * mrq
                    new_rq = s * mrp + c * mrq
                    M[r][p] = M[p][r] = new_rp
                    M[r][q] = M[q][r] = new_rq

                for r in range(n):
                    vrp = V[r][p]
                    vrq = V[r][q]
                    V[r][p] = c * vrp - s * vrq
                    V[r][q] = s * vrp + c * vrq

    pairs = []
    for c_idx in range(n):
        vec = [V[r][c_idx] for r in range(n)]
        max_r = max(range(n), key=lambda r: abs(vec[r]))
        if vec[max_r] < 0.0:
            vec = [-x for x in vec]
        pairs.append((M[c_idx][c_idx], c_idx, vec))
    pairs.sort(key=lambda item: (-item[0], item[1]))

    evals = [p[0] for p in pairs]
    evecs = [[pairs[c][2][r] for c in range(n)] for r in range(n)]
    return evals, evecs


def qr_householder(A: Sequence[Sequence[float]]) -> tuple[list[list[float]], list[list[float]]]:
    """Thin Householder QR for m x n (m >= n): returns (Q (m x n), R (n x n))."""
    m = len(A)
    if m == 0:
        raise LinAlgError("Empty matrix for qr_householder")
    n = len(A[0])
    if m < n:
        raise LinAlgError(f"qr_householder requires m >= n, got {m} x {n}")
    R = [[float(A[i][j]) for j in range(n)] for i in range(m)]
    Q = mat_eye(m, 1.0)

    for k in range(n):
        col = [R[i][k] for i in range(k, m)]
        norm_x = vec_norm(col)
        if norm_x <= EPS_VAR:
            continue
        sign = 1.0 if col[0] >= 0.0 else -1.0
        u0 = col[0] + sign * norm_x
        v = [1.0] + [col[i] / u0 for i in range(1, len(col))]
        v_sq = vec_dot(v, v)
        if v_sq <= EPS_VAR:
            continue
        beta = 2.0 / v_sq

        for j in range(k, n):
            dot_vj = math.fsum(v[i] * R[k + i][j] for i in range(len(v)))
            scale = beta * dot_vj
            for i in range(len(v)):
                R[k + i][j] -= scale * v[i]

        for i in range(m):
            dot_qv = math.fsum(Q[i][k + r] * v[r] for r in range(len(v)))
            scale = beta * dot_qv
            for r in range(len(v)):
                Q[i][k + r] -= scale * v[r]

    Q_thin = [[Q[i][j] for j in range(n)] for i in range(m)]
    R_thin = [[R[i][j] if j >= i else 0.0 for j in range(n)] for i in range(n)]
    return Q_thin, R_thin


def svd_thin(
    A: Sequence[Sequence[float]],
    *,
    max_sweeps: int = 50,
    tol: float = 1e-12,
) -> tuple[list[list[float]], list[float], list[list[float]]]:
    """Thin SVD (U, singular_values, Vt) via Householder QR + One-Sided Hestenes Jacobi."""
    m = len(A)
    if m == 0:
        raise LinAlgError("Empty matrix for svd_thin")
    n = len(A[0])
    if m < n:
        u_t, sig, vt_t = svd_thin(mat_transpose(A), max_sweeps=max_sweeps, tol=tol)
        return mat_transpose(vt_t), sig, mat_transpose(u_t)

    if m > 2 * n:
        Q_pre, R_pre = qr_householder(A)
        U_r, sig, Vt_r = svd_thin(R_pre, max_sweeps=max_sweeps, tol=tol)
        U = mat_mul(Q_pre, U_r)
        return U, sig, Vt_r

    B = [[float(A[i][j]) for j in range(n)] for i in range(m)]
    V = mat_eye(n, 1.0)
    col_norms = [vec_norm([B[r][c] for r in range(m)]) for c in range(n)]
    scale = max(1.0, max(col_norms, default=0.0))

    for _ in range(max_sweeps):
        converged = True
        for p in range(n - 1):
            for q in range(p + 1, n):
                alpha = math.fsum(B[r][p] * B[r][p] for r in range(m))
                beta = math.fsum(B[r][q] * B[r][q] for r in range(m))
                gamma = math.fsum(B[r][p] * B[r][q] for r in range(m))
                if abs(gamma) <= tol * math.sqrt(max(EPS_VAR, alpha * beta) + scale * EPS_VAR):
                    continue
                converged = False
                zeta = (beta - alpha) / (2.0 * gamma)
                t = (1.0 / (abs(zeta) + math.sqrt(1.0 + zeta * zeta))) * (1.0 if zeta >= 0.0 else -1.0)
                c = 1.0 / math.sqrt(1.0 + t * t)
                s = t * c
                for r in range(m):
                    bp = B[r][p]
                    bq = B[r][q]
                    B[r][p] = c * bp - s * bq
                    B[r][q] = s * bp + c * bq
                for r in range(n):
                    vp = V[r][p]
                    vq = V[r][q]
                    V[r][p] = c * vp - s * vq
                    V[r][q] = s * vp + c * vq
        if converged:
            break

    triples = []
    for c_idx in range(n):
        col = [B[r][c_idx] for r in range(m)]
        s_val = vec_norm(col)
        if s_val > EPS_VAR:
            u_vec = [x / s_val for x in col]
        else:
            u_vec = [1.0 if r == c_idx else 0.0 for r in range(m)]
        v_vec = [V[r][c_idx] for r in range(n)]
        max_r = max(range(n), key=lambda r: abs(v_vec[r]))
        if v_vec[max_r] < 0.0:
            v_vec = [-x for x in v_vec]
            u_vec = [-x for x in u_vec]
        triples.append((s_val, c_idx, u_vec, v_vec))
    triples.sort(key=lambda item: (-item[0], item[1]))

    sigmas = [t[0] for t in triples]
    U_out = [[triples[c][2][r] for c in range(n)] for r in range(m)]
    Vt_out = [triples[c][3] for c in range(n)]
    return U_out, sigmas, Vt_out


def smallest_right_singular_vector(A: Sequence[Sequence[float]]) -> tuple[list[float], float]:
    _, sigmas, Vt = svd_thin(A)
    return list(Vt[-1]), float(sigmas[-1])


def generalized_eigen_symmetric(
    A: Sequence[Sequence[float]],
    B: Sequence[Sequence[float]],
    *,
    eig_floor_ratio: float = 1e-10,
) -> tuple[list[float], list[list[float]]]:
    """Solve A v = lambda B v for symmetric A and SPD/PSD B."""
    n = len(A)
    if n == 0 or len(B) != n:
        raise LinAlgError("Invalid dimensions in generalized_eigen_symmetric")
    A_sym = mat_symmetrize(A)
    B_sym = mat_symmetrize(B)

    try:
        L, _ = cholesky_spd(B_sym, jitter_schedule=(0.0,))
        # Compute L^{-1} directly by forward substitution on identity columns
        Linv = [[0.0] * n for _ in range(n)]
        for j in range(n):
            for i in range(j, n):
                rhs = 1.0 if i == j else 0.0
                s = rhs - math.fsum(L[i][k] * Linv[k][j] for k in range(j, i))
                Linv[i][j] = s / L[i][i]
        LinvT = mat_transpose(Linv)
        C = mat_symmetrize(mat_mul(mat_mul(Linv, A_sym), LinvT))
        evals, W = symmetric_jacobi_eigen(C)
        V = mat_mul(LinvT, W)
        # Canonicalize column signs
        for c in range(n):
            max_r = max(range(n), key=lambda r: abs(V[r][c]))
            if V[max_r][c] < 0.0:
                for r in range(n):
                    V[r][c] = -V[r][c]
        return evals, V
    except LinAlgError:
        b_evals, U = symmetric_jacobi_eigen(B_sym)
        b_max = max(b_evals[0], EPS_VAR)
        keep = [i for i, ev in enumerate(b_evals) if ev > eig_floor_ratio * b_max]
        if not keep:
            return [0.0] * n, mat_eye(n, 1.0)
        # Whitening matrix B^{-1/2} = U_r D_r^{-1/2} U_r^T (n x r) -> whitened subspace r x r
        Ur_inv_half = [[U[i][k] / math.sqrt(b_evals[k]) for k in keep] for i in range(n)]
        C_sub = mat_symmetrize(mat_mul(mat_mul(mat_transpose(Ur_inv_half), A_sym), Ur_inv_half))
        sub_evals, W_sub = symmetric_jacobi_eigen(C_sub)
        V_sub = mat_mul(Ur_inv_half, W_sub)
        evals_full = list(sub_evals) + [0.0] * (n - len(keep))
        V_full = [[0.0] * n for _ in range(n)]
        for r in range(n):
            for c in range(len(keep)):
                V_full[r][c] = V_sub[r][c]
            for c in range(len(keep), n):
                V_full[r][c] = U[r][c]
        for c in range(n):
            max_r = max(range(n), key=lambda r: abs(V_full[r][c]))
            if V_full[max_r][c] < 0.0:
                for r in range(n):
                    V_full[r][c] = -V_full[r][c]
        return evals_full, V_full


# ---------------------------------------------------------------------------
# Causal PIT Panel Alignment
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class AlignedPitPanel:
    timestamps_ms: tuple[int, ...]
    coins: tuple[str, ...]
    closes: tuple[tuple[float, ...], ...]
    log_closes: tuple[tuple[float, ...], ...]
    returns: tuple[tuple[float, ...], ...]
    funding_rates: tuple[tuple[float, ...], ...]
    volumes: tuple[tuple[float, ...], ...]
    valid_mask: tuple[tuple[bool, ...], ...]


def align_pit_panel(
    panel: Mapping[str, Sequence[Any]],
    *,
    coins: Optional[Sequence[str]] = None,
    as_of_ts_ms: Optional[int] = None,
    align_mode: Literal["inner", "causal_ffill"] = "inner",
    min_bars: int = 2,
    use_log_prices: bool = True,
) -> AlignedPitPanel:
    if align_mode not in ("inner", "causal_ffill"):
        raise StatsError(f"Unsupported align_mode: {align_mode!r}")
    target_coins = tuple(coins) if coins is not None else tuple(sorted(panel.keys()))
    if not target_coins:
        raise StatsError("Cannot align an empty coin list")

    by_coin: dict[str, dict[int, tuple[float, float, float]]] = {}
    ts_sets: list[set[int]] = []
    all_ts: set[int] = set()

    for coin in target_coins:
        raw_bars = panel.get(coin)
        if raw_bars is None:
            raise StatsError(f"Missing coin {coin!r} in panel")
        coin_map: dict[int, tuple[float, float, float]] = {}
        for bar in raw_bars:
            if isinstance(bar, Mapping):
                ts = int(bar["ts_ms"])
                ev_ts = int(bar.get("event_ts_ms", ts))
                rc_ts = int(bar.get("receipt_ts_ms", ev_ts))
                px = float(bar["close"])
                fr = float(bar.get("funding_rate", 0.0))
                vlm = float(bar.get("volume", 0.0))
            else:
                ts = int(bar.ts_ms)
                ev_ts = int(getattr(bar, "event_ts_ms", ts))
                rc_ts = int(getattr(bar, "receipt_ts_ms", ev_ts))
                px = float(bar.close)
                fr = float(getattr(bar, "funding_rate", 0.0))
                vlm = float(getattr(bar, "volume", 0.0))
            if as_of_ts_ms is not None and (ts > as_of_ts_ms or ev_ts > as_of_ts_ms or rc_ts > as_of_ts_ms):
                continue
            if not math.isfinite(px) or px <= 0.0:
                continue
            fr_clean = fr if math.isfinite(fr) else 0.0
            vlm_clean = vlm if (math.isfinite(vlm) and vlm >= 0.0) else 0.0
            coin_map[ts] = (px, fr_clean, vlm_clean)
        by_coin[coin] = coin_map
        ts_set = set(coin_map.keys())
        ts_sets.append(ts_set)
        all_ts.update(ts_set)

    if align_mode == "inner":
        common_ts = sorted(set.intersection(*ts_sets)) if ts_sets else []
        if len(common_ts) < min_bars:
            raise StatsError(f"Insufficient aligned bars ({len(common_ts)} < {min_bars})")
        closes_rows: list[tuple[float, ...]] = []
        log_rows: list[tuple[float, ...]] = []
        fr_rows: list[tuple[float, ...]] = []
        vlm_rows: list[tuple[float, ...]] = []
        mask_rows: list[tuple[bool, ...]] = []
        for ts in common_ts:
            row_c = tuple(by_coin[c][ts][0] for c in target_coins)
            closes_rows.append(row_c)
            log_rows.append(tuple(math.log(p) for p in row_c))
            fr_rows.append(tuple(by_coin[c][ts][1] for c in target_coins))
            vlm_rows.append(tuple(by_coin[c][ts][2] for c in target_coins))
            mask_rows.append((True,) * len(target_coins))
        timestamps = tuple(common_ts)
    else:
        sorted_ts = sorted(all_ts)
        last_seen: dict[str, tuple[float, float, float]] = {}
        timestamps_list: list[int] = []
        closes_rows = []
        log_rows = []
        fr_rows = []
        vlm_rows = []
        mask_rows = []
        for ts in sorted_ts:
            row_mask: list[bool] = []
            for coin in target_coins:
                if ts in by_coin[coin]:
                    last_seen[coin] = by_coin[coin][ts]
                    row_mask.append(True)
                else:
                    row_mask.append(False)
            if len(last_seen) < len(target_coins):
                continue
            timestamps_list.append(ts)
            row_c = tuple(last_seen[c][0] for c in target_coins)
            closes_rows.append(row_c)
            log_rows.append(tuple(math.log(p) for p in row_c))
            fr_rows.append(tuple(last_seen[c][1] for c in target_coins))
            vlm_rows.append(tuple(last_seen[c][2] for c in target_coins))
            mask_rows.append(tuple(row_mask))
        if len(timestamps_list) < min_bars:
            raise StatsError(f"Insufficient causal_ffill aligned bars ({len(timestamps_list)} < {min_bars})")
        timestamps = tuple(timestamps_list)

    ret_rows: list[tuple[float, ...]] = []
    n_c = len(target_coins)
    for t in range(1, len(timestamps)):
        if use_log_prices:
            ret_rows.append(tuple(log_rows[t][j] - log_rows[t - 1][j] for j in range(n_c)))
        else:
            ret_rows.append(tuple((closes_rows[t][j] / closes_rows[t - 1][j]) - 1.0 for j in range(n_c)))

    return AlignedPitPanel(
        timestamps_ms=timestamps,
        coins=target_coins,
        closes=tuple(closes_rows),
        log_closes=tuple(log_rows),
        returns=tuple(ret_rows),
        funding_rates=tuple(fr_rows),
        volumes=tuple(vlm_rows),
        valid_mask=tuple(mask_rows),
    )


# ---------------------------------------------------------------------------
# Internal OLS Helper
# ---------------------------------------------------------------------------


def _ols_fit_raw(
    y: Sequence[float],
    X: Sequence[Sequence[float]],
    *,
    ridge: float = DEFAULT_RIDGE,
) -> tuple[list[float], list[float], float, float, float, list[float]]:
    """Return (params, residuals, rss, r_squared, sigma2, param_ses)."""
    n = len(y)
    p = len(X[0])
    xtx = [[0.0] * p for _ in range(p)]
    xty = [0.0] * p
    for t in range(n):
        row = X[t]
        yt = y[t]
        for i in range(p):
            xty[i] += row[i] * yt
            ri = row[i]
            for j in range(i, p):
                xtx[i][j] += ri * row[j]
    for i in range(p):
        for j in range(i):
            xtx[i][j] = xtx[j][i]

    params = solve_linear_system(xtx, xty, ridge=ridge, allow_ridge_fallback=True)
    residuals = [y[t] - math.fsum(X[t][j] * params[j] for j in range(p)) for t in range(n)]
    rss = math.fsum(e * e for e in residuals)
    y_mean = math.fsum(y) / n
    tss = math.fsum((yt - y_mean) ** 2 for yt in y)
    r2 = max(0.0, min(1.0, 1.0 - rss / tss)) if tss > EPS_VAR else 0.0
    dof = max(1, n - p)
    sigma2 = rss / dof

    xtx_reg = [[xtx[i][j] + (ridge if i == j else 0.0) for j in range(p)] for i in range(p)]
    try:
        inv_xtx = mat_inv(xtx_reg, ridge=0.0, allow_ridge_fallback=True)
        ses = [math.sqrt(max(0.0, sigma2 * inv_xtx[j][j])) for j in range(p)]
    except LinAlgError:
        ses = [0.0] * p
    return params, residuals, rss, r2, sigma2, ses


# ---------------------------------------------------------------------------
# MacKinnon (1994/2010) & Osterwald-Lenum (1992) Critical Value Tables
# ---------------------------------------------------------------------------

# Format: (n_coint_vars, regression) -> {pct: (beta_inf, beta_1, beta_2)}
_MACKINNON_SURFACE: dict[tuple[int, str], dict[str, tuple[float, float, float]]] = {
    (1, "n"): {
        "1%": (-2.56574, -2.2358, -3.627),
        "5%": (-1.94100, -0.2686, -3.365),
        "10%": (-1.61682, 0.2656, -2.714),
    },
    (1, "c"): {
        "1%": (-3.43035, -6.5393, -16.786),
        "5%": (-2.86154, -2.8903, -4.234),
        "10%": (-2.56677, -1.5384, -2.809),
    },
    (1, "ct"): {
        "1%": (-3.95877, -9.0531, -28.428),
        "5%": (-3.41049, -4.3904, -9.036),
        "10%": (-3.12705, -2.5856, -3.925),
    },
    (2, "n"): {
        "1%": (-3.2290, -3.79, -9.0),
        "5%": (-2.7410, -1.78, -5.0),
        "10%": (-2.4440, -0.97, -3.5),
    },
    (2, "c"): {
        "1%": (-3.89644, -10.9519, -22.527),
        "5%": (-3.33613, -6.1101, -6.823),
        "10%": (-3.04445, -4.2412, -2.720),
    },
    (2, "ct"): {
        "1%": (-4.3240, -13.69, -31.8),
        "5%": (-3.7800, -8.39, -12.2),
        "10%": (-3.4950, -5.97, -5.8),
    },
    (3, "n"): {
        "1%": (-3.690, -6.50, -14.0),
        "5%": (-3.220, -3.60, -7.5),
        "10%": (-2.940, -2.30, -4.5),
    },
    (3, "c"): {
        "1%": (-4.29374, -14.4354, -33.195),
        "5%": (-3.74290, -8.3522, -13.412),
        "10%": (-3.45183, -6.2415, -5.374),
    },
    (3, "ct"): {
        "1%": (-4.661, -17.50, -41.0),
        "5%": (-4.119, -11.30, -18.0),
        "10%": (-3.834, -8.40, -8.5),
    },
    (4, "n"): {
        "1%": (-4.090, -9.20, -19.0),
        "5%": (-3.630, -5.40, -10.5),
        "10%": (-3.360, -3.70, -6.0),
    },
    (4, "c"): {
        "1%": (-4.649, -17.18, -42.0),
        "5%": (-4.100, -10.74, -19.5),
        "10%": (-3.811, -8.31, -8.9),
    },
    (4, "ct"): {
        "1%": (-4.970, -20.50, -50.0),
        "5%": (-4.434, -13.80, -24.0),
        "10%": (-4.152, -10.60, -12.0),
    },
    (5, "n"): {
        "1%": (-4.450, -11.90, -24.0),
        "5%": (-3.990, -7.20, -13.5),
        "10%": (-3.720, -5.10, -7.5),
    },
    (5, "c"): {
        "1%": (-4.970, -19.80, -51.0),
        "5%": (-4.418, -13.10, -25.0),
        "10%": (-4.133, -10.40, -12.0),
    },
    (5, "ct"): {
        "1%": (-5.260, -23.50, -59.0),
        "5%": (-4.725, -16.20, -30.0),
        "10%": (-4.444, -12.80, -15.0),
    },
    (6, "n"): {
        "1%": (-4.780, -14.60, -29.0),
        "5%": (-4.320, -9.00, -16.5),
        "10%": (-4.050, -6.50, -9.0),
    },
    (6, "c"): {
        "1%": (-5.266, -22.50, -60.0),
        "5%": (-4.715, -15.40, -31.0),
        "10%": (-4.431, -12.50, -15.0),
    },
    (6, "ct"): {
        "1%": (-5.534, -26.50, -68.0),
        "5%": (-4.999, -18.60, -36.0),
        "10%": (-4.718, -14.90, -18.0),
    },
}


def _mackinnon_crit(n_obs: int, regression: str, n_coint_vars: int) -> dict[str, float]:
    n_v = max(1, min(6, int(n_coint_vars)))
    t_eff = max(20.0, float(n_obs))
    table = _MACKINNON_SURFACE[(n_v, regression)]
    extra = max(0, int(n_coint_vars) - 6) * 0.28
    out: dict[str, float] = {}
    for k, (b_inf, b1, b2) in table.items():
        out[k] = b_inf + b1 / t_eff + b2 / (t_eff * t_eff) - extra
    return out


def _mackinnon_pvalue(tau: float, crit: Mapping[str, float]) -> float:
    if not math.isfinite(tau):
        return 1.0
    c01 = crit["1%"]
    c05 = crit["5%"]
    c10 = crit["10%"]
    z01 = -2.326347874
    z05 = -1.644853627
    z10 = -1.281551566

    # Fit smooth monotone probit interpolation through (c01, z01), (c05, z05), (c10, z10)
    if tau <= c01:
        slope = (z05 - z01) / max(1e-6, c05 - c01)
        z = z01 + slope * (tau - c01)
    elif tau <= c05:
        frac = (tau - c01) / max(1e-6, c05 - c01)
        z = z01 + frac * (z05 - z01)
    elif tau <= c10:
        frac = (tau - c05) / max(1e-6, c10 - c05)
        z = z05 + frac * (z10 - z05)
    else:
        slope = (z10 - z05) / max(1e-6, c10 - c05)
        z = z10 + slope * (tau - c10)
    return max(1e-8, min(0.9999, _norm_cdf(z)))


# ---------------------------------------------------------------------------
# 4.4 Stationarity & Mean-Reversion Tests
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class AdfResult:
    statistic: float
    p_value: float
    used_lag: int
    n_obs: int
    regression: Literal["n", "c", "ct"]
    n_coint_vars: int
    critical_values: dict[str, float]
    is_stationary_5pct: bool
    valid: bool
    reason: str = "OK"

    @property
    def pvalue(self) -> float:
        return self.p_value


def adf_test(
    series: Sequence[float],
    *,
    max_lags: Optional[int] = None,
    regression: Literal["n", "c", "ct"] = "c",
    autolag: Optional[Literal["AIC", "BIC"]] = "AIC",
    n_coint_vars: int = 1,
) -> AdfResult:
    if regression not in ("n", "c", "ct"):
        raise StatsError(f"Unsupported ADF regression mode: {regression!r}")
    if n_coint_vars < 1:
        raise StatsError(f"n_coint_vars must be >= 1, got {n_coint_vars}")
    ys = sanitize_series(series, name="series")
    n = len(ys)
    if n < 12:
        raise StatsError(f"ADF test requires at least 12 observations, got {n}")

    dy = [ys[i] - ys[i - 1] for i in range(1, n)]
    dy_var = math.fsum((d - math.fsum(dy) / len(dy)) ** 2 for d in dy) / len(dy)
    crit_default = _mackinnon_crit(n - 1, regression, n_coint_vars)
    if dy_var <= EPS_VAR:
        return AdfResult(
            statistic=0.0,
            p_value=1.0,
            used_lag=0,
            n_obs=n - 1,
            regression=regression,
            n_coint_vars=n_coint_vars,
            critical_values=crit_default,
            is_stationary_5pct=False,
            valid=False,
            reason="ZERO_VARIANCE",
        )

    if max_lags is None:
        schwert = int(12.0 * ((n / 100.0) ** 0.25))
        p_max = min(schwert, max(0, (n - 5) // 3))
    else:
        p_max = max(0, min(int(max_lags), max(0, (n - 5) // 3)))

    def _build_adf_design(start_idx: int, lag: int) -> tuple[list[float], list[list[float]]]:
        dep: list[float] = []
        rows: list[list[float]] = []
        # t indexes ys[t] for t = start_idx .. n - 1; dy[t - 1] = ys[t] - ys[t - 1]
        for t in range(start_idx, n):
            dep.append(dy[t - 1])
            row = [ys[t - 1]]
            if regression in ("c", "ct"):
                row.append(1.0)
            if regression == "ct":
                row.append(float(t - start_idx + 1))
            for k in range(1, lag + 1):
                row.append(dy[t - 1 - k])
            rows.append(row)
        return dep, rows

    if autolag is None:
        used_lag = p_max
    else:
        best_ic = float("inf")
        used_lag = 0
        start_common = p_max + 1
        n_eff = max(1, n - start_common)
        for p in range(0, p_max + 1):
            dep_p, X_p = _build_adf_design(start_common, p)
            if len(dep_p) <= len(X_p[0]) + 1:
                continue
            try:
                _, _, rss_p, _, _, _ = _ols_fit_raw(dep_p, X_p, ridge=1e-12)
            except LinAlgError:
                continue
            k_p = len(X_p[0])
            ll_term = n_eff * math.log(max(1e-30, rss_p / n_eff))
            penalty = 2.0 * k_p if autolag == "AIC" else math.log(max(2, n_eff)) * k_p
            ic = ll_term + penalty
            if ic < best_ic - 1e-12:
                best_ic = ic
                used_lag = p

    start_final = used_lag + 1
    dep_f, X_f = _build_adf_design(start_final, used_lag)
    n_obs_f = len(dep_f)
    crit = _mackinnon_crit(n_obs_f, regression, n_coint_vars)
    try:
        params, _, _, _, _, ses = _ols_fit_raw(dep_f, X_f, ridge=1e-12)
    except LinAlgError:
        return AdfResult(
            statistic=0.0,
            p_value=1.0,
            used_lag=used_lag,
            n_obs=n_obs_f,
            regression=regression,
            n_coint_vars=n_coint_vars,
            critical_values=crit,
            is_stationary_5pct=False,
            valid=False,
            reason="SINGULAR_DESIGN",
        )

    se_gamma = ses[0]
    if se_gamma <= EPS_VAR or not math.isfinite(se_gamma):
        return AdfResult(
            statistic=0.0,
            p_value=1.0,
            used_lag=used_lag,
            n_obs=n_obs_f,
            regression=regression,
            n_coint_vars=n_coint_vars,
            critical_values=crit,
            is_stationary_5pct=False,
            valid=False,
            reason="ZERO_SE_GAMMA",
        )
    tau = params[0] / se_gamma
    pval = _mackinnon_pvalue(tau, crit)
    return AdfResult(
        statistic=tau,
        p_value=pval,
        used_lag=used_lag,
        n_obs=n_obs_f,
        regression=regression,
        n_coint_vars=n_coint_vars,
        critical_values=crit,
        is_stationary_5pct=(tau < crit["5%"]),
        valid=True,
        reason="OK",
    )


@dataclass(frozen=True, slots=True)
class EngleGrangerResult:
    statistic: float
    p_value: float
    critical_values: dict[str, float]
    alpha: float
    betas: tuple[float, ...]
    residuals: tuple[float, ...]
    r_squared: float
    used_lag: int
    n_obs: int
    trend: Literal["n", "c", "ct"]
    is_cointegrated_5pct: bool
    valid: bool
    reason: str = "OK"

    @property
    def pvalue(self) -> float:
        return self.p_value

    @property
    def coint_p(self) -> float:
        return self.p_value

    @property
    def hedge_ratio(self) -> float:
        return self.betas[0] if self.betas else 0.0


def engle_granger_test(
    y: Sequence[float],
    x: Sequence[float] | Sequence[Sequence[float]],
    *,
    trend: Literal["n", "c", "ct"] = "c",
    max_lags: Optional[int] = None,
    autolag: Optional[Literal["AIC", "BIC"]] = "AIC",
    require_positive: bool = True,
) -> EngleGrangerResult:
    if trend not in ("n", "c", "ct"):
        raise StatsError(f"Unsupported Engle-Granger trend: {trend!r}")
    ys = sanitize_series(y, require_positive=require_positive, name="y")
    n = len(ys)
    if n < 12:
        raise StatsError(f"Engle-Granger test requires at least 12 observations, got {n}")
    X_raw, k, _ = _normalize_design_x(x, n, require_positive=require_positive)

    X_step1: list[list[float]] = []
    for t in range(n):
        row: list[float] = []
        if trend in ("c", "ct"):
            row.append(1.0)
        if trend == "ct":
            row.append(float(t + 1))
        row.extend(X_raw[t])
        X_step1.append(row)

    offset = 0 if trend == "n" else (1 if trend == "c" else 2)
    params, residuals, _, r2, _, _ = _ols_fit_raw(ys, X_step1, ridge=DEFAULT_RIDGE)
    alpha = params[0] if trend in ("c", "ct") else 0.0
    betas = tuple(params[offset : offset + k])

    res_var = math.fsum(e * e for e in residuals) / max(1, n)
    if res_var <= EPS_VAR:
        crit = _mackinnon_crit(n - 1, trend, 1 + k)
        return EngleGrangerResult(
            statistic=0.0,
            p_value=1.0,
            critical_values=crit,
            alpha=alpha,
            betas=betas,
            residuals=tuple(residuals),
            r_squared=r2,
            used_lag=0,
            n_obs=n,
            trend=trend,
            is_cointegrated_5pct=False,
            valid=False,
            reason="ZERO_RESIDUAL_VARIANCE",
        )

    adf_step2 = adf_test(
        residuals,
        max_lags=max_lags,
        regression="n",
        autolag=autolag,
        n_coint_vars=1 + k,
    )
    crit_eg = _mackinnon_crit(adf_step2.n_obs, trend, 1 + k)
    if not adf_step2.valid:
        return EngleGrangerResult(
            statistic=0.0,
            p_value=1.0,
            critical_values=crit_eg,
            alpha=alpha,
            betas=betas,
            residuals=tuple(residuals),
            r_squared=r2,
            used_lag=adf_step2.used_lag,
            n_obs=adf_step2.n_obs,
            trend=trend,
            is_cointegrated_5pct=False,
            valid=False,
            reason=adf_step2.reason,
        )
    pval_eg = _mackinnon_pvalue(adf_step2.statistic, crit_eg)
    return EngleGrangerResult(
        statistic=adf_step2.statistic,
        p_value=pval_eg,
        critical_values=crit_eg,
        alpha=alpha,
        betas=betas,
        residuals=tuple(residuals),
        r_squared=r2,
        used_lag=adf_step2.used_lag,
        n_obs=adf_step2.n_obs,
        trend=trend,
        is_cointegrated_5pct=(adf_step2.statistic < crit_eg["5%"]),
        valid=True,
        reason="OK",
    )


def engle_granger_pair_bidirectional(
    y: Sequence[float],
    x: Sequence[float],
    *,
    trend: Literal["n", "c", "ct"] = "c",
    max_lags: Optional[int] = None,
    autolag: Optional[Literal["AIC", "BIC"]] = "AIC",
    require_positive: bool = True,
) -> EngleGrangerResult:
    res_yx = engle_granger_test(
        y, x, trend=trend, max_lags=max_lags, autolag=autolag, require_positive=require_positive
    )
    res_xy = engle_granger_test(
        x, y, trend=trend, max_lags=max_lags, autolag=autolag, require_positive=require_positive
    )
    if not res_yx.valid and res_xy.valid:
        return res_xy
    if res_yx.valid and not res_xy.valid:
        return res_yx
    # Prefer direction with lower p-value (more negative t-statistic), retaining y~x if tied
    return res_xy if res_xy.p_value < res_yx.p_value - 1e-12 else res_yx


# ---------------------------------------------------------------------------
# Johansen Cointegration Test (Osterwald-Lenum 1992 / MacKinnon-Haug-Michelis)
# ---------------------------------------------------------------------------

# Key: (det_order, m = k - r) -> (90%, 95%, 99%)
_JOHANSEN_TRACE_CRIT: dict[tuple[int, int], tuple[float, float, float]] = {
    (-1, 1): (2.9762, 4.1296, 6.9406),
    (-1, 2): (10.4741, 12.3212, 16.3640),
    (-1, 3): (21.7781, 24.2761, 29.5147),
    (-1, 4): (37.0339, 40.1749, 46.5716),
    (-1, 5): (56.2839, 60.0627, 67.6367),
    (-1, 6): (79.5329, 83.9383, 92.7136),
    (0, 1): (2.7055, 3.8415, 6.6349),
    (0, 2): (13.4294, 15.4943, 19.9349),
    (0, 3): (27.0669, 29.7961, 35.4628),
    (0, 4): (44.4929, 47.8545, 54.6815),
    (0, 5): (65.8202, 69.8189, 77.8202),
    (0, 6): (91.1090, 95.7542, 104.9637),
    (1, 1): (2.7055, 3.8415, 6.6349),
    (1, 2): (16.1619, 18.3985, 23.1485),
    (1, 3): (32.0645, 35.0116, 41.0815),
    (1, 4): (51.6492, 55.2459, 62.5202),
    (1, 5): (75.1027, 79.3422, 87.7748),
    (1, 6): (102.4674, 107.3429, 116.9829),
}

_JOHANSEN_MAXEIG_CRIT: dict[tuple[int, int], tuple[float, float, float]] = {
    (-1, 1): (2.9762, 4.1296, 6.9406),
    (-1, 2): (9.4748, 11.2246, 15.0923),
    (-1, 3): (15.7175, 17.7961, 22.2519),
    (-1, 4): (21.8370, 24.1592, 29.0609),
    (-1, 5): (27.9160, 30.4428, 35.7359),
    (-1, 6): (33.9271, 36.6301, 42.2333),
    (0, 1): (2.7055, 3.8415, 6.6349),
    (0, 2): (12.2971, 14.2639, 18.5200),
    (0, 3): (18.8928, 21.1314, 25.8650),
    (0, 4): (25.1236, 27.5858, 32.7172),
    (0, 5): (31.2379, 33.8777, 39.3693),
    (0, 6): (37.2786, 40.0763, 45.8662),
    (1, 1): (2.7055, 3.8415, 6.6349),
    (1, 2): (15.0006, 17.1481, 21.7465),
    (1, 3): (21.8731, 24.2522, 29.2631),
    (1, 4): (28.2398, 30.8151, 36.1930),
    (1, 5): (34.4202, 37.1646, 42.8612),
    (1, 6): (40.5244, 43.4183, 49.4095),
}


def _johansen_crit(table: Mapping[tuple[int, int], tuple[float, float, float]], det_order: int, m: int) -> tuple[float, float, float]:
    if m <= 6:
        return table[(det_order, m)]
    c90, c95, c99 = table[(det_order, 6)]
    prev90, prev95, prev99 = table[(det_order, 5)]
    step90, step95, step99 = c90 - prev90, c95 - prev95, c99 - prev99
    extra = m - 6
    return (c90 + extra * step90, c95 + extra * step95, c99 + extra * step99)


def _johansen_pvalue(stat: float, c90: float, c95: float, c99: float) -> float:
    if not math.isfinite(stat) or stat <= 0.0:
        return 0.9999
    if stat >= c99:
        ratio = (stat - c99) / max(1e-6, c99 - c95)
        return max(1e-6, 0.01 * math.exp(-0.8 * ratio))
    if stat >= c95:
        frac = (stat - c95) / max(1e-6, c99 - c95)
        return 0.05 + frac * (0.01 - 0.05)
    if stat >= c90:
        frac = (stat - c90) / max(1e-6, c95 - c90)
        return 0.10 + frac * (0.05 - 0.10)
    frac = stat / max(1e-6, c90)
    return min(0.9999, 0.10 + (1.0 - frac) * 0.85)


@dataclass(frozen=True, slots=True)
class JohansenResult:
    n_vars: int
    n_obs: int
    k_ar_diff: int
    det_order: Literal[-1, 0, 1]
    eigenvalues: tuple[float, ...]
    trace_stats: tuple[float, ...]
    max_eig_stats: tuple[float, ...]
    trace_crit_90: tuple[float, ...]
    trace_crit_95: tuple[float, ...]
    trace_crit_99: tuple[float, ...]
    max_eig_crit_90: tuple[float, ...]
    max_eig_crit_95: tuple[float, ...]
    max_eig_crit_99: tuple[float, ...]
    trace_p_values: tuple[float, ...]
    max_eig_p_values: tuple[float, ...]
    coint_rank_trace_5pct: int
    coint_rank_max_eig_5pct: int
    eigenvectors: tuple[tuple[float, ...], ...]
    normalized_vectors: tuple[tuple[float, ...], ...]
    loadings: tuple[tuple[float, ...], ...]
    valid: bool
    reason: str = "OK"

    @property
    def cointegration_rank(self) -> int:
        return self.coint_rank_trace_5pct


def _orient_series_matrix(
    series_matrix: Sequence[Sequence[float]],
    series_axis: Literal["auto", "rows_are_vars", "cols_are_vars"] = "auto",
) -> list[list[float]]:
    """Return Y of shape (T, k) where T is bars and k is variables."""
    if not series_matrix:
        raise StatsError("series_matrix cannot be empty")
    n_rows = len(series_matrix)
    n_cols = len(series_matrix[0])
    if n_rows == 0 or n_cols == 0:
        raise StatsError("series_matrix dimensions must be non-empty")
    for idx, row in enumerate(series_matrix):
        if len(row) != n_cols:
            raise StatsError(f"Inconsistent row length at index {idx}")

    if series_axis == "rows_are_vars":
        raw_t_by_k = mat_transpose(series_matrix)
    elif series_axis == "cols_are_vars":
        raw_t_by_k = [[float(v) for v in row] for row in series_matrix]
    else:
        # Auto-detect: if n_rows < n_cols (e.g. [eth, sol] is 2 x 300), rows are variables!
        raw_t_by_k = mat_transpose(series_matrix) if n_rows < n_cols else [[float(v) for v in row] for row in series_matrix]

    clean_rows: list[list[float]] = []
    for t, row in enumerate(raw_t_by_k):
        clean_rows.append(sanitize_series(row, name=f"series_matrix[{t}]"))
    return clean_rows


def johansen_test(
    series_matrix: Sequence[Sequence[float]],
    *,
    det_order: Literal[-1, 0, 1] = 0,
    k_ar_diff: int = 1,
    series_axis: Literal["auto", "rows_are_vars", "cols_are_vars"] = "auto",
) -> JohansenResult:
    if det_order not in (-1, 0, 1):
        raise StatsError(f"det_order must be -1, 0, or 1, got {det_order!r}")
    if k_ar_diff < 0:
        raise StatsError(f"k_ar_diff must be >= 0, got {k_ar_diff}")

    Y = _orient_series_matrix(series_matrix, series_axis=series_axis)
    T = len(Y)
    k = len(Y[0])
    if k < 2:
        raise StatsError(f"Johansen test requires k >= 2 variables, got {k}")
    min_t = max(20, (k + 1) * (k_ar_diff + 2))
    if T < min_t:
        raise StatsError(f"Johansen test requires at least {min_t} bars for k={k}, got {T}")

    dY = [[Y[t][j] - Y[t - 1][j] for j in range(k)] for t in range(1, T)]  # length T - 1; dY[t-1] = Y[t] - Y[t-1]

    # R6-07: Fail closed on constant / zero-variance columns (prevents spurious rank-1 cointegration)
    for j in range(k):
        col_j = [Y[t][j] for t in range(T)]
        dy_j = [dY[t][j] for t in range(T - 1)]
        if statistics.stdev(col_j) <= 1e-12 or statistics.stdev(dy_j) <= 1e-12:
            tc90_0, tc95_0, tc99_0 = [], [], []
            mc90_0, mc95_0, mc99_0 = [], [], []
            for r in range(k):
                m = k - r
                tc = _johansen_crit(_JOHANSEN_TRACE_CRIT, det_order, m)
                mc = _johansen_crit(_JOHANSEN_MAXEIG_CRIT, det_order, m)
                tc90_0.append(tc[0]); tc95_0.append(tc[1]); tc99_0.append(tc[2])
                mc90_0.append(mc[0]); mc95_0.append(mc[1]); mc99_0.append(mc[2])
            zero_vec = tuple([0.0] * k)
            ones_p = tuple([1.0] * k)
            zero_mat = tuple(tuple(0.0 for _ in range(k)) for _ in range(k))
            return JohansenResult(
                n_vars=k,
                n_obs=max(0, T - k_ar_diff - 1),
                k_ar_diff=k_ar_diff,
                det_order=det_order,
                eigenvalues=zero_vec,
                trace_stats=zero_vec,
                max_eig_stats=zero_vec,
                trace_crit_90=tuple(tc90_0),
                trace_crit_95=tuple(tc95_0),
                trace_crit_99=tuple(tc99_0),
                max_eig_crit_90=tuple(mc90_0),
                max_eig_crit_95=tuple(mc95_0),
                max_eig_crit_99=tuple(mc99_0),
                trace_p_values=ones_p,
                max_eig_p_values=ones_p,
                coint_rank_trace_5pct=0,
                coint_rank_max_eig_5pct=0,
                eigenvectors=zero_mat,
                normalized_vectors=zero_mat,
                loadings=zero_mat,
                valid=False,
                reason=f"ZERO_VARIANCE_COLUMN:{j}",
            )

    start_t = k_ar_diff + 1
    T_eff = T - start_t
    dY_eff: list[list[float]] = []
    Y_lag_eff: list[list[float]] = []
    Z2: list[list[float]] = []

    for t in range(start_t, T):
        dY_eff.append(list(dY[t - 1]))
        Y_lag_eff.append(list(Y[t - 1]))
        z_row: list[float] = []
        for lag in range(1, k_ar_diff + 1):
            z_row.extend(dY[t - 1 - lag])
        if det_order == 0:
            z_row.append(1.0)
        elif det_order == 1:
            z_row.extend([1.0, float(t - start_t + 1)])
        Z2.append(z_row)

    if Z2 and len(Z2[0]) > 0:
        p_z = len(Z2[0])
        ztz = [[0.0] * p_z for _ in range(p_z)]
        for row in Z2:
            for i in range(p_z):
                ri = row[i]
                for j in range(i, p_z):
                    ztz[i][j] += ri * row[j]
        for i in range(p_z):
            for j in range(i):
                ztz[i][j] = ztz[j][i]
        ztz_inv = mat_inv(ztz, ridge=1e-12, allow_ridge_fallback=True)
        zt_dy = mat_mul(mat_transpose(Z2), dY_eff)
        zt_y1 = mat_mul(mat_transpose(Z2), Y_lag_eff)
        b_dy = mat_mul(ztz_inv, zt_dy)
        b_y1 = mat_mul(ztz_inv, zt_y1)
        pred_dy = mat_mul(Z2, b_dy)
        pred_y1 = mat_mul(Z2, b_y1)
        R0 = [[dY_eff[t][j] - pred_dy[t][j] for j in range(k)] for t in range(T_eff)]
        R1 = [[Y_lag_eff[t][j] - pred_y1[t][j] for j in range(k)] for t in range(T_eff)]
    else:
        R0 = dY_eff
        R1 = Y_lag_eff

    inv_t = 1.0 / T_eff
    S00 = [[math.fsum(R0[t][i] * R0[t][j] for t in range(T_eff)) * inv_t for j in range(k)] for i in range(k)]
    S01 = [[math.fsum(R0[t][i] * R1[t][j] for t in range(T_eff)) * inv_t for j in range(k)] for i in range(k)]
    S10 = mat_transpose(S01)
    S11 = [[math.fsum(R1[t][i] * R1[t][j] for t in range(T_eff)) * inv_t for j in range(k)] for i in range(k)]

    # Regularize lightly against near-collinearity
    s00_scale = max(1e-12, max(abs(S00[i][i]) for i in range(k)))
    s11_scale = max(1e-12, max(abs(S11[i][i]) for i in range(k)))
    S00_reg = [[S00[i][j] + (1e-12 * s00_scale if i == j else 0.0) for j in range(k)] for i in range(k)]
    S11_reg = [[S11[i][j] + (1e-12 * s11_scale if i == j else 0.0) for j in range(k)] for i in range(k)]

    S00_inv = mat_inv(S00_reg, ridge=1e-12 * s00_scale, allow_ridge_fallback=True)
    A = mat_symmetrize(mat_mul(mat_mul(S10, S00_inv), S01))
    raw_evals, V = generalized_eigen_symmetric(A, S11_reg)
    evals = tuple(max(0.0, min(1.0 - 1e-15, ev)) for ev in raw_evals)

    trace_stats = tuple(-T_eff * math.fsum(math.log(max(1e-15, 1.0 - evals[i])) for i in range(r, k)) for r in range(k))
    max_eig_stats = tuple(-T_eff * math.log(max(1e-15, 1.0 - evals[r])) for r in range(k))

    tc90, tc95, tc99 = [], [], []
    mc90, mc95, mc99 = [], [], []
    tpvals, mpvals = [], []
    for r in range(k):
        m = k - r
        t_c = _johansen_crit(_JOHANSEN_TRACE_CRIT, det_order, m)
        m_c = _johansen_crit(_JOHANSEN_MAXEIG_CRIT, det_order, m)
        tc90.append(t_c[0])
        tc95.append(t_c[1])
        tc99.append(t_c[2])
        mc90.append(m_c[0])
        mc95.append(m_c[1])
        mc99.append(m_c[2])
        tpvals.append(_johansen_pvalue(trace_stats[r], *t_c))
        mpvals.append(_johansen_pvalue(max_eig_stats[r], *m_c))

    rank_trace = 0
    for r in range(k):
        if trace_stats[r] > tc95[r]:
            rank_trace += 1
        else:
            break
    rank_max = 0
    for r in range(k):
        if max_eig_stats[r] > mc95[r]:
            rank_max += 1
        else:
            break

    # Normalized vectors: normalize each column c so col[0] == 1.0 if |col[0]| > 1e-12
    norm_cols: list[list[float]] = []
    for c in range(k):
        col = [V[r][c] for r in range(k)]
        denom = col[0] if abs(col[0]) > 1e-12 else max(col, key=lambda x: abs(x))
        if abs(denom) > 1e-12:
            norm_cols.append([x / denom for x in col])
        else:
            norm_cols.append(col)
    norm_mat = tuple(tuple(norm_cols[c][r] for c in range(k)) for r in range(k))
    loadings_mat = mat_mul(S01, V)

    return JohansenResult(
        n_vars=k,
        n_obs=T_eff,
        k_ar_diff=k_ar_diff,
        det_order=det_order,
        eigenvalues=evals,
        trace_stats=trace_stats,
        max_eig_stats=max_eig_stats,
        trace_crit_90=tuple(tc90),
        trace_crit_95=tuple(tc95),
        trace_crit_99=tuple(tc99),
        max_eig_crit_90=tuple(mc90),
        max_eig_crit_95=tuple(mc95),
        max_eig_crit_99=tuple(mc99),
        trace_p_values=tuple(tpvals),
        max_eig_p_values=tuple(mpvals),
        coint_rank_trace_5pct=rank_trace,
        coint_rank_max_eig_5pct=rank_max,
        eigenvectors=tuple(tuple(V[r][c] for c in range(k)) for r in range(k)),
        normalized_vectors=norm_mat,
        loadings=tuple(tuple(loadings_mat[r][c] for c in range(k)) for r in range(k)),
        valid=True,
        reason="OK",
    )


# ---------------------------------------------------------------------------
# KPSS Stationarity Test
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class KpssResult:
    statistic: float
    p_value: float
    nlags: int
    n_obs: int
    regression: Literal["c", "ct"]
    critical_values: dict[str, float]
    is_stationary_5pct: bool
    valid: bool
    reason: str = "OK"

    @property
    def is_stationary(self) -> bool:
        return self.is_stationary_5pct

    @property
    def pvalue(self) -> float:
        return self.p_value


def kpss_test(
    series: Sequence[float],
    *,
    regression: Literal["c", "ct"] = "c",
    nlags: Optional[int | Literal["auto", "legacy"]] = "auto",
) -> KpssResult:
    if regression not in ("c", "ct"):
        raise StatsError(f"Unsupported KPSS regression: {regression!r}")
    ys = sanitize_series(series, name="series")
    T = len(ys)
    if T < 12:
        raise StatsError(f"KPSS test requires at least 12 observations, got {T}")

    crit = (
        {"10%": 0.347, "5%": 0.463, "2.5%": 0.574, "1%": 0.739}
        if regression == "c"
        else {"10%": 0.119, "5%": 0.146, "2.5%": 0.176, "1%": 0.216}
    )

    if regression == "c":
        mean_y = math.fsum(ys) / T
        resids = [y - mean_y for y in ys]
    else:
        X = [[1.0, float(t + 1)] for t in range(T)]
        _, resids, _, _, _, _ = _ols_fit_raw(ys, X, ridge=1e-12)

    tot_var = math.fsum(e * e for e in resids) / T
    if tot_var <= EPS_VAR:
        return KpssResult(
            statistic=0.0,
            p_value=0.10,
            nlags=0,
            n_obs=T,
            regression=regression,
            critical_values=crit,
            is_stationary_5pct=True,
            valid=True,
            reason="CONSTANT_SERIES",
        )

    if nlags == "legacy":
        used_lags = int(4.0 * ((T / 100.0) ** 0.25))
    elif nlags == "auto" or nlags is None:
        # Hobijn-Franses-Ooms (2004) / Newey-West Bartlett automatic bandwidth
        n_init = min(T - 2, int(4.0 * ((T / 100.0) ** 0.25)))
        gammas_init = [
            math.fsum(resids[t] * resids[t - j] for t in range(j, T)) / T
            for j in range(0, n_init + 1)
        ]
        s0 = gammas_init[0] + 2.0 * math.fsum(gammas_init[1:])
        s1 = 2.0 * math.fsum(j * gammas_init[j] for j in range(1, n_init + 1))
        if abs(s0) <= EPS_VAR:
            used_lags = n_init
        else:
            c_gam = 1.1447 * ((s1 / s0) ** 2) ** (1.0 / 3.0)
            used_lags = int(math.floor(c_gam * (T ** (1.0 / 3.0))))
    else:
        used_lags = int(nlags)
    used_lags = max(0, min(T - 2, used_lags))

    # Partial sums S_t
    s_sum = 0.0
    eta_sum = 0.0
    for e in resids:
        s_sum += e
        eta_sum += s_sum * s_sum

    gamma0 = math.fsum(e * e for e in resids) / T
    lrv = gamma0
    for j in range(1, used_lags + 1):
        w = 1.0 - (j / (used_lags + 1.0))
        gamma_j = math.fsum(resids[t] * resids[t - j] for t in range(j, T)) / T
        lrv += 2.0 * w * gamma_j
    lrv = max(EPS_VAR, lrv)

    stat = eta_sum / (T * T * lrv)
    # Piecewise linear interpolation across (0.10, 0.05, 0.025, 0.01)
    pts = [(crit["10%"], 0.10), (crit["5%"], 0.05), (crit["2.5%"], 0.025), (crit["1%"], 0.01)]
    if stat <= pts[0][0]:
        pval = min(0.99, 0.10 + (pts[0][0] - stat) / max(1e-6, pts[0][0]) * 0.40)
    elif stat >= pts[-1][0]:
        pval = max(0.001, 0.01 * math.exp(-(stat - pts[-1][0]) / max(1e-6, pts[-1][0])))
    else:
        pval = 0.05
        for idx in range(len(pts) - 1):
            c_lo, p_lo = pts[idx]
            c_hi, p_hi = pts[idx + 1]
            if c_lo <= stat <= c_hi:
                frac = (stat - c_lo) / max(1e-9, c_hi - c_lo)
                pval = p_lo + frac * (p_hi - p_lo)
                break

    return KpssResult(
        statistic=stat,
        p_value=pval,
        nlags=used_lags,
        n_obs=T,
        regression=regression,
        critical_values=crit,
        is_stationary_5pct=(stat <= crit["5%"]),
        valid=True,
        reason="OK",
    )


# ---------------------------------------------------------------------------
# Hurst Exponent (Anis-Lloyd R/S, Raw R/S, Aggregated Variance, DFA)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class HurstResult:
    hurst: float
    method: Literal["rs_anis_lloyd", "rs_raw", "agg_var", "dfa"]
    input_kind: Literal["levels", "returns"]
    r_squared: float
    n_obs: int
    n_scales: int
    valid: bool
    reason: str = "OK"


def _anis_lloyd_expected_rs(m: int) -> float:
    if m <= 1:
        return 1.0
    s = math.fsum(math.sqrt((m - i) / i) for i in range(1, m))
    if m <= 340:
        pref = math.gamma((m - 1) * 0.5) / (math.sqrt(math.pi) * math.gamma(m * 0.5))
    else:
        pref = 1.0 / math.sqrt(0.5 * math.pi * m)
    return ((m - 0.5) / m) * pref * s


def _simple_line_fit(xs: Sequence[float], ys: Sequence[float]) -> tuple[float, float, float]:
    n = len(xs)
    mx = math.fsum(xs) / n
    my = math.fsum(ys) / n
    sxx = math.fsum((x - mx) ** 2 for x in xs)
    sxy = math.fsum((x - mx) * (y - my) for x, y in zip(xs, ys))
    syy = math.fsum((y - my) ** 2 for y in ys)
    if sxx <= EPS_VAR:
        return 0.0, my, 0.0
    slope = sxy / sxx
    intercept = my - slope * mx
    r2 = (sxy * sxy) / (sxx * syy) if syy > EPS_VAR else 0.0
    return slope, intercept, max(0.0, min(1.0, r2))


def estimate_hurst_exponent(
    series: Sequence[float],
    *,
    input_kind: Literal["levels", "returns"] = "levels",
    method: Literal["rs_anis_lloyd", "rs_raw", "agg_var", "dfa"] = "rs_anis_lloyd",
    min_window: int = 8,
    min_obs: int = 32,
) -> HurstResult:
    if input_kind not in ("levels", "returns"):
        raise StatsError(f"Unsupported input_kind: {input_kind!r}")
    if method not in ("rs_anis_lloyd", "rs_raw", "agg_var", "dfa"):
        raise StatsError(f"Unsupported Hurst method: {method!r}")

    vals = sanitize_series(series, name="series")
    n = len(vals)
    if n < min_obs:
        raise StatsError(f"Hurst exponent requires at least {min_obs} observations, got {n}")

    if input_kind == "levels":
        levels = vals
        inc = [vals[i] - vals[i - 1] for i in range(1, n)]
    else:
        inc = vals
        levels = []
        acc = 0.0
        for r in vals:
            acc += r
            levels.append(acc)

    inc_var = math.fsum((d - math.fsum(inc) / len(inc)) ** 2 for d in inc) / len(inc)
    if inc_var <= EPS_VAR:
        return HurstResult(
            hurst=0.5,
            method=method,
            input_kind=input_kind,
            r_squared=0.0,
            n_obs=len(inc),
            n_scales=0,
            valid=False,
            reason="ZERO_VARIANCE",
        )

    if method == "agg_var":
        max_lag = max(4, min(len(levels) // 4, 32))
        log_lags: list[float] = []
        log_stds: list[float] = []
        for tau in range(1, max_lag + 1):
            diffs = [levels[t] - levels[t - tau] for t in range(tau, len(levels))]
            v = math.fsum(d * d for d in diffs) / len(diffs)
            if v > EPS_VAR:
                log_lags.append(math.log(tau))
                log_stds.append(0.5 * math.log(v))
        if len(log_lags) < 2:
            return HurstResult(0.5, method, input_kind, 0.0, len(levels), len(log_lags), False, "INSUFFICIENT_SCALES")
        slope, _, r2 = _simple_line_fit(log_lags, log_stds)
        return HurstResult(
            hurst=max(0.0, min(1.0, slope)),
            method=method,
            input_kind=input_kind,
            r_squared=r2,
            n_obs=len(levels),
            n_scales=len(log_lags),
            valid=True,
        )

    # Multi-scale windows for R/S or DFA
    n_inc = len(inc)
    max_w = max(min_window + 1, n_inc // 2)
    scales_set: set[int] = set()
    cur = float(max(4, min_window))
    while int(round(cur)) <= max_w:
        m = int(round(cur))
        if n_inc // m >= 2:
            scales_set.add(m)
        nxt = cur * 1.25
        if int(round(nxt)) <= m:
            cur += 1.0
        else:
            cur = nxt
    scales = sorted(scales_set)
    if len(scales) < 2:
        return HurstResult(0.5, method, input_kind, 0.0, n_inc, len(scales), False, "INSUFFICIENT_SCALES")

    if method == "dfa":
        mean_inc = math.fsum(inc) / n_inc
        profile = []
        acc = 0.0
        for d in inc:
            acc += d - mean_inc
            profile.append(acc)
        log_m: list[float] = []
        log_f: list[float] = []
        for m in scales:
            n_blk = n_inc // m
            if n_blk < 2:
                continue
            xs_blk = [float(i) for i in range(m)]
            mx = 0.5 * (m - 1)
            sxx = math.fsum((x - mx) ** 2 for x in xs_blk)
            blk_mses: list[float] = []
            for b in range(n_blk):
                seg = profile[b * m : (b + 1) * m]
                my = math.fsum(seg) / m
                sxy = math.fsum((xs_blk[i] - mx) * (seg[i] - my) for i in range(m))
                slope_b = sxy / sxx if sxx > EPS_VAR else 0.0
                int_b = my - slope_b * mx
                mse = math.fsum((seg[i] - (int_b + slope_b * xs_blk[i])) ** 2 for i in range(m)) / m
                blk_mses.append(mse)
            rms = math.sqrt(max(EPS_VAR, math.fsum(blk_mses) / len(blk_mses)))
            log_m.append(math.log(m))
            log_f.append(math.log(rms))
        if len(log_m) < 2:
            return HurstResult(0.5, method, input_kind, 0.0, n_inc, len(log_m), False, "INSUFFICIENT_SCALES")
        h_est, _, r2 = _simple_line_fit(log_m, log_f)
        return HurstResult(max(0.0, min(1.0, h_est)), method, input_kind, r2, n_inc, len(log_m), True)

    # R/S (Anis-Lloyd or Raw)
    log_m = []
    log_y = []
    for m in scales:
        n_blk = n_inc // m
        if n_blk < 2:
            continue
        rs_vals: list[float] = []
        for b in range(n_blk):
            seg = inc[b * m : (b + 1) * m]
            mu_b = math.fsum(seg) / m
            sd_b = math.sqrt(math.fsum((x - mu_b) ** 2 for x in seg) / m)
            if sd_b <= EPS_VAR:
                continue
            cum = 0.0
            c_min = 0.0
            c_max = 0.0
            for x in seg:
                cum += x - mu_b
                if cum < c_min:
                    c_min = cum
                if cum > c_max:
                    c_max = cum
            rs_vals.append((c_max - c_min) / sd_b)
        if not rs_vals:
            continue
        mean_rs = math.fsum(rs_vals) / len(rs_vals)
        if mean_rs <= EPS_VAR:
            continue
        log_m.append(math.log(m))
        if method == "rs_anis_lloyd":
            e_rs = _anis_lloyd_expected_rs(m)
            log_y.append(math.log(mean_rs) - math.log(max(EPS_VAR, e_rs)))
        else:
            log_y.append(math.log(mean_rs))

    if len(log_m) < 2:
        return HurstResult(0.5, method, input_kind, 0.0, n_inc, len(log_m), False, "INSUFFICIENT_SCALES")
    slope, _, r2 = _simple_line_fit(log_m, log_y)
    h_val = (0.5 + slope) if method == "rs_anis_lloyd" else slope
    return HurstResult(max(0.0, min(1.0, h_val)), method, input_kind, r2, n_inc, len(log_m), True)


def hurst_exponent(
    series: Sequence[float],
    *,
    input_kind: Literal["levels", "returns"] = "levels",
    method: Literal["rs_anis_lloyd", "rs_raw", "agg_var", "dfa"] = "rs_anis_lloyd",
    min_window: int = 8,
    min_obs: int = 32,
) -> ScalarEstimate:
    """Return float-compatible ScalarEstimate of the Hurst exponent (0..1) with full HurstResult attrs."""
    res = estimate_hurst_exponent(
        series,
        input_kind=input_kind,
        method=method,
        min_window=min_window,
        min_obs=min_obs,
    )
    return ScalarEstimate(res.hurst, res)


# ---------------------------------------------------------------------------
# Lo-MacKinlay Variance Ratio Test
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class VarianceRatioResult:
    vr: float
    z_homoscedastic: float
    p_value_homoscedastic: float
    z_heteroscedastic: float
    p_value_heteroscedastic: float
    q: int
    n_obs: int
    valid: bool
    reason: str = "OK"


def variance_ratio_test(
    series: Sequence[float],
    *,
    q: int = 4,
    input_kind: Literal["levels", "returns"] = "levels",
) -> VarianceRatioResult:
    if q < 2:
        raise StatsError(f"Variance ratio lag q must be >= 2, got {q}")
    if input_kind not in ("levels", "returns"):
        raise StatsError(f"Unsupported input_kind: {input_kind!r}")

    vals = sanitize_series(series, name="series")
    r = [vals[i] - vals[i - 1] for i in range(1, len(vals))] if input_kind == "levels" else vals
    T = len(r)
    if T < max(16, 2 * q):
        raise StatsError(f"Variance ratio test requires at least {max(16, 2 * q)} increments, got {T}")

    mu = math.fsum(r) / T
    dev = [x - mu for x in r]
    ss1 = math.fsum(d * d for d in dev)
    sigma_a2 = ss1 / (T - 1)
    if sigma_a2 <= EPS_VAR:
        return VarianceRatioResult(1.0, 0.0, 1.0, 0.0, 1.0, q, T, False, "ZERO_VARIANCE")

    m = q * (T - q + 1) * (1.0 - q / T)
    q_sums: list[float] = []
    running = math.fsum(r[:q])
    q_sums.append(running)
    for t in range(q, T):
        running += r[t] - r[t - q]
        q_sums.append(running)
    q_mu = q * mu
    sigma_c2 = math.fsum((s - q_mu) ** 2 for s in q_sums) / max(1e-12, m)
    vr = sigma_c2 / sigma_a2

    phi1 = (2.0 * (2 * q - 1) * (q - 1)) / (3.0 * q * T)
    z1 = (vr - 1.0) / math.sqrt(max(EPS_VAR, phi1))

    denom_delta = max(EPS_VAR, ss1 * ss1)
    phi_star = 0.0
    for j in range(1, q):
        num_j = math.fsum((dev[t] * dev[t]) * (dev[t - j] * dev[t - j]) for t in range(j, T))
        delta_j = num_j / denom_delta
        w_j = (2.0 * (q - j)) / q
        phi_star += (w_j * w_j) * delta_j
    z2 = (vr - 1.0) / math.sqrt(max(EPS_VAR, phi_star))

    return VarianceRatioResult(
        vr=vr,
        z_homoscedastic=z1,
        p_value_homoscedastic=_norm_two_sided_p(z1),
        z_heteroscedastic=z2,
        p_value_heteroscedastic=_norm_two_sided_p(z2),
        q=q,
        n_obs=T,
        valid=True,
        reason="OK",
    )


def variance_ratio(
    series: Sequence[float],
    lag: int = 4,
    *,
    q: Optional[int] = None,
    input_kind: Literal["levels", "returns"] = "levels",
) -> ScalarEstimate:
    """E2E alias returning float-compatible Variance Ratio value with full test attributes."""
    use_q = q if q is not None else lag
    res = variance_ratio_test(series, q=use_q, input_kind=input_kind)
    return ScalarEstimate(res.vr, res)


# ---------------------------------------------------------------------------
# OU Half-Life Estimation
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class OuHalfLifeResult:
    half_life_bars: float
    theta: float
    ar1_intercept: float
    ar1_slope: float
    eq_mean: float
    eq_std: float
    residual_std: float
    r_squared: float
    n_obs: int
    is_mean_reverting: bool
    regime_status: Literal["MEAN_REVERTING", "OSCILLATORY_FAST_MR", "NON_STATIONARY", "DEGENERATE"]
    valid: bool
    reason: str = "OK"

    @property
    def mu(self) -> float:
        return self.eq_mean

    @property
    def sigma(self) -> float:
        return self.residual_std


def ou_half_life(
    spread: Sequence[float],
    *,
    dt: float = 1.0,
    include_intercept: bool = True,
    cap_half_life: Optional[float] = None,
) -> OuHalfLifeResult:
    if dt <= 0.0 or not math.isfinite(dt):
        raise StatsError(f"dt must be finite and > 0, got {dt!r}")
    xs = sanitize_series(spread, name="spread")
    n = len(xs)
    if n < 6:
        raise StatsError(f"OU half-life requires at least 6 observations, got {n}")

    y = xs[1:]
    x_lag = xs[:-1]
    mean_x = math.fsum(xs) / n
    var_x = math.fsum((v - mean_x) ** 2 for v in xs) / n
    if var_x <= EPS_VAR:
        hl_cap = cap_half_life if cap_half_life is not None else float("inf")
        return OuHalfLifeResult(
            half_life_bars=hl_cap,
            theta=0.0,
            ar1_intercept=mean_x if include_intercept else 0.0,
            ar1_slope=1.0,
            eq_mean=mean_x,
            eq_std=0.0,
            residual_std=0.0,
            r_squared=0.0,
            n_obs=n - 1,
            is_mean_reverting=False,
            regime_status="DEGENERATE",
            valid=False,
            reason="ZERO_VARIANCE",
        )

    if include_intercept:
        X = [[1.0, v] for v in x_lag]
        params, resids, _, r2, sigma2, _ = _ols_fit_raw(y, X, ridge=1e-12)
        a, b = params[0], params[1]
    else:
        X = [[v] for v in x_lag]
        params, resids, _, r2, sigma2, _ = _ols_fit_raw(y, X, ridge=1e-12)
        a, b = 0.0, params[0]

    resid_std = math.sqrt(max(0.0, sigma2))
    eq_mean = (a / (1.0 - b)) if abs(1.0 - b) > 1e-12 else mean_x

    if 0.0 < b < 1.0:
        theta = -math.log(b) / dt
        hl = math.log(2.0) / max(EPS_VAR, theta)
        if cap_half_life is not None:
            hl = min(float(cap_half_life), hl)
        eq_std = resid_std / math.sqrt(max(EPS_VAR, 1.0 - b * b))
        return OuHalfLifeResult(
            half_life_bars=hl,
            theta=theta,
            ar1_intercept=a,
            ar1_slope=b,
            eq_mean=eq_mean,
            eq_std=eq_std,
            residual_std=resid_std,
            r_squared=r2,
            n_obs=n - 1,
            is_mean_reverting=True,
            regime_status="MEAN_REVERTING",
            valid=True,
            reason="OK",
        )
    if -1.0 < b <= 0.0:
        theta = (-math.log(max(1e-6, abs(b))) / dt) if b < 0.0 else float("inf")
        hl = 0.5 * dt
        eq_std = resid_std / math.sqrt(max(EPS_VAR, 1.0 - b * b))
        return OuHalfLifeResult(
            half_life_bars=hl,
            theta=theta,
            ar1_intercept=a,
            ar1_slope=b,
            eq_mean=eq_mean,
            eq_std=eq_std,
            residual_std=resid_std,
            r_squared=r2,
            n_obs=n - 1,
            is_mean_reverting=True,
            regime_status="OSCILLATORY_FAST_MR",
            valid=True,
            reason="OSCILLATORY_FAST_MR",
        )
    hl_non = float(cap_half_life) if cap_half_life is not None else float("inf")
    return OuHalfLifeResult(
        half_life_bars=hl_non,
        theta=0.0,
        ar1_intercept=a,
        ar1_slope=b,
        eq_mean=eq_mean,
        eq_std=float("inf"),
        residual_std=resid_std,
        r_squared=r2,
        n_obs=n - 1,
        is_mean_reverting=False,
        regime_status="NON_STATIONARY",
        valid=True,
        reason="NON_STATIONARY",
    )


estimate_ou_parameters = ou_half_life


# ---------------------------------------------------------------------------
# Dynamic Hedge Ratios: OLS, Rolling OLS, TLS, Kalman, Bayesian NIG
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class OlsResult:
    alpha: float
    betas: tuple[float, ...]
    residuals: tuple[float, ...]
    r_squared: float
    adj_r_squared: float
    residual_std: float
    alpha_se: float
    beta_ses: tuple[float, ...]
    n_obs: int
    valid: bool
    reason: str = "OK"

    @property
    def hedge_ratio(self) -> float:
        return self.betas[0] if self.betas else 0.0


def estimate_ols_hedge_ratio(
    y: Sequence[float],
    x: Sequence[float] | Sequence[Sequence[float]],
    *,
    include_intercept: bool = True,
    ridge: float = DEFAULT_RIDGE,
) -> OlsResult:
    ys = sanitize_series(y, name="y")
    n = len(ys)
    if n < 3:
        raise StatsError(f"OLS hedge ratio requires at least 3 observations, got {n}")
    X_raw, k, _ = _normalize_design_x(x, n)
    if include_intercept:
        X = [[1.0] + row for row in X_raw]
    else:
        X = X_raw

    params, resids, _, r2, sigma2, ses = _ols_fit_raw(ys, X, ridge=ridge)
    p = len(params)
    dof = max(1, n - p)
    adj_r2 = 1.0 - (1.0 - r2) * ((n - 1) / dof) if n > p else r2
    alpha = params[0] if include_intercept else 0.0
    betas = tuple(params[1:] if include_intercept else params)
    alpha_se = ses[0] if include_intercept else 0.0
    beta_ses = tuple(ses[1:] if include_intercept else ses)
    return OlsResult(
        alpha=alpha,
        betas=betas,
        residuals=tuple(resids),
        r_squared=r2,
        adj_r_squared=adj_r2,
        residual_std=math.sqrt(max(0.0, sigma2)),
        alpha_se=alpha_se,
        beta_ses=beta_ses,
        n_obs=n,
        valid=True,
        reason="OK",
    )


def ols_hedge_ratio(
    y: Sequence[float],
    x: Sequence[float] | Sequence[Sequence[float]],
    *,
    include_intercept: bool = True,
    ridge: float = DEFAULT_RIDGE,
    return_result: bool = False,
) -> ScalarEstimate | OlsResult:
    res = estimate_ols_hedge_ratio(y, x, include_intercept=include_intercept, ridge=ridge)
    if return_result or len(res.betas) != 1:
        return res
    return ScalarEstimate(res.betas[0], res)


@dataclass(frozen=True, slots=True)
class RollingOlsTrajectory:
    alphas: tuple[float, ...]
    betas: tuple[tuple[float, ...], ...]
    spreads: tuple[float, ...]
    zscores: tuple[float, ...]
    r_squareds: tuple[float, ...]
    valid_mask: tuple[bool, ...]


def rolling_ols_hedge_ratios(
    y: Sequence[float],
    x: Sequence[float] | Sequence[Sequence[float]],
    *,
    window: int = 120,
    min_periods: int = 30,
    include_intercept: bool = True,
    ridge: float = DEFAULT_RIDGE,
    use_lagged_beta_for_signal: bool = False,
) -> RollingOlsTrajectory:
    if window < 2 or min_periods < 3:
        raise StatsError("window must be >= 2 and min_periods >= 3")
    ys = sanitize_series(y, name="y")
    n = len(ys)
    X_raw, k, _ = _normalize_design_x(x, n)

    alphas: list[float] = []
    betas_list: list[tuple[float, ...]] = []
    spreads: list[float] = []
    zscores: list[float] = []
    r2s: list[float] = []
    valid_mask: list[bool] = []

    prev_alpha = 0.0
    prev_betas: tuple[float, ...] = (0.0,) * k
    prev_valid = False

    for t in range(n):
        start = max(0, t - window + 1)
        win_len = t - start + 1
        if win_len < min_periods:
            alphas.append(0.0)
            betas_list.append((0.0,) * k)
            spreads.append(0.0)
            zscores.append(0.0)
            r2s.append(0.0)
            valid_mask.append(False)
            continue

        res = estimate_ols_hedge_ratio(
            ys[start : t + 1],
            X_raw[start : t + 1],
            include_intercept=include_intercept,
            ridge=ridge,
        )
        alphas.append(res.alpha)
        betas_list.append(res.betas)
        r2s.append(res.r_squared)
        valid_mask.append(True)

        if use_lagged_beta_for_signal and prev_valid:
            sp_t = ys[t] - prev_alpha - math.fsum(prev_betas[j] * X_raw[t][j] for j in range(k))
            # Compute causal window residuals using prev_alpha, prev_betas
            win_sp = [
                ys[u] - prev_alpha - math.fsum(prev_betas[j] * X_raw[u][j] for j in range(k))
                for u in range(start, t + 1)
            ]
        else:
            sp_t = res.residuals[-1]
            win_sp = list(res.residuals)

        mean_sp = math.fsum(win_sp) / len(win_sp)
        sd_sp = math.sqrt(math.fsum((v - mean_sp) ** 2 for v in win_sp) / max(1, len(win_sp) - 1))
        z_t = (sp_t - mean_sp) / max(EPS_ZERO, sd_sp)
        spreads.append(sp_t)
        zscores.append(z_t)

        prev_alpha = res.alpha
        prev_betas = res.betas
        prev_valid = True

    return RollingOlsTrajectory(
        alphas=tuple(alphas),
        betas=tuple(betas_list),
        spreads=tuple(spreads),
        zscores=tuple(zscores),
        r_squareds=tuple(r2s),
        valid_mask=tuple(valid_mask),
    )


@dataclass(frozen=True, slots=True)
class TlsResult:
    alpha: float
    betas: tuple[float, ...]
    residuals: tuple[float, ...]
    orthogonal_loss: float
    smallest_singular_value: float
    n_obs: int
    valid: bool
    reason: str = "OK"

    @property
    def hedge_ratio(self) -> float:
        return self.betas[0] if self.betas else 0.0


def estimate_tls_hedge_ratio(
    y: Sequence[float],
    x: Sequence[float] | Sequence[Sequence[float]],
    *,
    include_intercept: bool = True,
) -> TlsResult:
    ys = sanitize_series(y, name="y")
    n = len(ys)
    if n < 3:
        raise StatsError(f"TLS hedge ratio requires at least 3 observations, got {n}")
    X_raw, k, _ = _normalize_design_x(x, n)

    if include_intercept:
        y_mean = math.fsum(ys) / n
        x_means = [math.fsum(X_raw[t][j] for t in range(n)) / n for j in range(k)]
        Z = [[X_raw[t][j] - x_means[j] for j in range(k)] + [ys[t] - y_mean] for t in range(n)]
    else:
        y_mean = 0.0
        x_means = [0.0] * k
        Z = [list(X_raw[t]) + [ys[t]] for t in range(n)]

    v_min, sigma_min = smallest_right_singular_vector(Z)
    if abs(v_min[-1]) <= 1e-12:
        ols_fb = estimate_ols_hedge_ratio(ys, X_raw, include_intercept=include_intercept)
        return TlsResult(
            alpha=ols_fb.alpha,
            betas=ols_fb.betas,
            residuals=ols_fb.residuals,
            orthogonal_loss=sigma_min * sigma_min,
            smallest_singular_value=sigma_min,
            n_obs=n,
            valid=True,
            reason="TLS_VERTICAL_FALLBACK_OLS",
        )

    betas = tuple(-v_min[j] / v_min[-1] for j in range(k))
    alpha = (y_mean - math.fsum(x_means[j] * betas[j] for j in range(k))) if include_intercept else 0.0
    residuals = tuple(ys[t] - alpha - math.fsum(betas[j] * X_raw[t][j] for j in range(k)) for t in range(n))
    return TlsResult(
        alpha=alpha,
        betas=betas,
        residuals=residuals,
        orthogonal_loss=sigma_min * sigma_min,
        smallest_singular_value=sigma_min,
        n_obs=n,
        valid=True,
        reason="OK",
    )


def tls_hedge_ratio(
    y: Sequence[float],
    x: Sequence[float] | Sequence[Sequence[float]],
    *,
    include_intercept: bool = True,
    return_result: bool = False,
) -> ScalarEstimate | TlsResult:
    res = estimate_tls_hedge_ratio(y, x, include_intercept=include_intercept)
    if return_result or len(res.betas) != 1:
        return res
    return ScalarEstimate(res.betas[0], res)


@dataclass(frozen=True, slots=True)
class KalmanStepResult:
    alpha: float
    betas: tuple[float, ...]
    innovation: float
    innovation_var: float
    zscore: float
    obs_var: float
    state_cov_diag: tuple[float, ...]
    kalman_gain: tuple[float, ...]
    valid: bool


class KalmanHedgeRatioFilter:
    """Joseph-form stabilized state-space Kalman filter for dynamic hedge ratios."""

    def __init__(
        self,
        n_predictors: int = 1,
        *,
        include_intercept: bool = True,
        delta: float = 1e-4,
        obs_var_init: float = 1e-3,
        q_diag: Optional[Sequence[float]] = None,
        init_theta: Optional[Sequence[float]] = None,
        init_cov_scale: float = 1.0,
        min_cov_floor: float = 1e-8,
        max_cov_cap: float = 1e4,
        min_obs_var: float = 1e-8,
        max_obs_var: float = 1e2,
        adaptive_qr: bool = False,
        ewma_r_alpha: float = 0.03,
        ewma_q_alpha: float = 0.01,
        q_min: float = 1e-9,
        q_max: float = 1e-1,
    ) -> None:
        if n_predictors < 1:
            raise StatsError(f"n_predictors must be >= 1, got {n_predictors}")
        for name, val in (
            ("delta", delta),
            ("obs_var_init", obs_var_init),
            ("init_cov_scale", init_cov_scale),
            ("min_cov_floor", min_cov_floor),
            ("max_cov_cap", max_cov_cap),
            ("min_obs_var", min_obs_var),
            ("max_obs_var", max_obs_var),
            ("ewma_r_alpha", ewma_r_alpha),
            ("ewma_q_alpha", ewma_q_alpha),
            ("q_min", q_min),
            ("q_max", q_max),
        ):
            fval = float(val)
            if not math.isfinite(fval):
                raise StatsError(f"{name} must be finite, got {val!r}")
        if not (0.0 < float(delta) < 1.0):
            raise StatsError(f"delta must lie in (0, 1), got {delta}")
        if float(min_cov_floor) <= 0.0 or float(max_cov_cap) < float(min_cov_floor):
            raise StatsError("Invalid covariance floor/cap bounds")
        if float(min_obs_var) <= 0.0 or float(max_obs_var) < float(min_obs_var):
            raise StatsError("Invalid observation variance floor/cap bounds")
        if float(init_cov_scale) <= 0.0 or float(obs_var_init) <= 0.0:
            raise StatsError("init_cov_scale and obs_var_init must be > 0")
        if float(q_min) < 0.0 or float(q_max) < float(q_min):
            raise StatsError("Invalid q_min/q_max bounds")
        if not (0.0 <= float(ewma_r_alpha) <= 1.0) or not (0.0 <= float(ewma_q_alpha) <= 1.0):
            raise StatsError("ewma_r_alpha and ewma_q_alpha must lie in [0, 1]")
        self.n_predictors = int(n_predictors)
        self.include_intercept = bool(include_intercept)
        self.dim = self.n_predictors + (1 if self.include_intercept else 0)
        self.min_cov_floor = float(min_cov_floor)
        self.max_cov_cap = float(max_cov_cap)
        self.min_obs_var = float(min_obs_var)
        self.max_obs_var = float(max_obs_var)
        self.adaptive_qr = bool(adaptive_qr)
        self.ewma_r_alpha = float(ewma_r_alpha)
        self.ewma_q_alpha = float(ewma_q_alpha)
        self.q_min = float(q_min)
        self.q_max = float(q_max)

        if init_theta is not None:
            if len(init_theta) != self.dim:
                raise StatsError(f"init_theta length {len(init_theta)} != state dim {self.dim}")
            theta_vals = [float(v) for v in init_theta]
            if not all(math.isfinite(v) for v in theta_vals):
                raise StatsError(f"init_theta entries must all be finite, got {init_theta!r}")
            self.theta = theta_vals
        else:
            self.theta = ([0.0] if self.include_intercept else []) + [1.0] * self.n_predictors

        self.P = mat_eye(self.dim, max(self.min_cov_floor, min(self.max_cov_cap, float(init_cov_scale))))
        if q_diag is not None:
            if len(q_diag) != self.dim:
                raise StatsError(f"q_diag length {len(q_diag)} != state dim {self.dim}")
            q_vals = [float(v) for v in q_diag]
            if not all(math.isfinite(v) and v >= 0.0 for v in q_vals):
                raise StatsError(f"q_diag entries must all be finite and >= 0, got {q_diag!r}")
            self.q_diag = [max(self.q_min, min(self.q_max, v)) for v in q_vals]
        else:
            q_val = max(self.q_min, min(self.q_max, delta / (1.0 - delta)))
            self.q_diag = [q_val] * self.dim
        self.R = max(self.min_obs_var, min(self.max_obs_var, float(obs_var_init)))

    def warm_start_ols(
        self,
        y: Sequence[float],
        x: Sequence[float] | Sequence[Sequence[float]],
    ) -> None:
        res = estimate_ols_hedge_ratio(y, x, include_intercept=self.include_intercept)
        if len(res.betas) != self.n_predictors:
            raise StatsError("Predictor count mismatch in warm_start_ols")
        self.theta = ([res.alpha] if self.include_intercept else []) + list(res.betas)
        self.R = max(self.min_obs_var, min(self.max_obs_var, res.residual_std * res.residual_std))

    def step(self, y_t: float, x_t: float | Sequence[float]) -> KalmanStepResult:
        # 1. Predict
        theta_pred = list(self.theta)
        P_pred = [[self.P[i][j] + (self.q_diag[i] if i == j else 0.0) for j in range(self.dim)] for i in range(self.dim)]
        P_pred = mat_symmetrize(P_pred)
        for i in range(self.dim):
            P_pred[i][i] = max(self.min_cov_floor, min(self.max_cov_cap, P_pred[i][i]))

        # Validate observation
        x_vec = [float(v) for v in x_t] if isinstance(x_t, (list, tuple)) else [float(x_t)]
        y_val = float(y_t)
        if len(x_vec) != self.n_predictors or not math.isfinite(y_val) or not is_finite_seq(x_vec):
            self.theta = theta_pred
            self.P = P_pred
            alpha_cur = self.theta[0] if self.include_intercept else 0.0
            betas_cur = tuple(self.theta[1:] if self.include_intercept else self.theta)
            return KalmanStepResult(
                alpha=alpha_cur,
                betas=betas_cur,
                innovation=0.0,
                innovation_var=self.R,
                zscore=0.0,
                obs_var=self.R,
                state_cov_diag=tuple(self.P[i][i] for i in range(self.dim)),
                kalman_gain=(0.0,) * self.dim,
                valid=False,
            )

        H = ([1.0] if self.include_intercept else []) + x_vec
        e_t = y_val - vec_dot(H, theta_pred)
        PHt = [math.fsum(P_pred[i][j] * H[j] for j in range(self.dim)) for i in range(self.dim)]
        hpht = max(0.0, vec_dot(H, PHt))
        S_t = max(self.min_obs_var, hpht + self.R)
        K_t = [PHt[i] / S_t for i in range(self.dim)]
        z_t = e_t / math.sqrt(S_t)

        theta_upd = [theta_pred[i] + K_t[i] * e_t for i in range(self.dim)]

        # Joseph form covariance update: A P_pred A^T + R K K^T where A = I - K H
        A = [[(1.0 if i == j else 0.0) - K_t[i] * H[j] for j in range(self.dim)] for i in range(self.dim)]
        AP = mat_mul(A, P_pred)
        APAt = mat_mul(AP, mat_transpose(A))
        P_upd = [
            [APAt[i][j] + self.R * K_t[i] * K_t[j] for j in range(self.dim)]
            for i in range(self.dim)
        ]
        P_upd = mat_symmetrize(P_upd)
        for i in range(self.dim):
            P_upd[i][i] = max(self.min_cov_floor, min(self.max_cov_cap, P_upd[i][i]))

        if self.adaptive_qr:
            raw_r = e_t * e_t - hpht
            target_r = raw_r if raw_r > 0.0 else e_t * e_t
            new_r = (1.0 - self.ewma_r_alpha) * self.R + self.ewma_r_alpha * target_r
            self.R = max(self.min_obs_var, min(self.max_obs_var, new_r))
            for i in range(self.dim):
                delta_i = K_t[i] * e_t
                new_q = (1.0 - self.ewma_q_alpha) * self.q_diag[i] + self.ewma_q_alpha * (delta_i * delta_i)
                self.q_diag[i] = max(self.q_min, min(self.q_max, new_q))

        self.theta = theta_upd
        self.P = P_upd
        alpha_cur = self.theta[0] if self.include_intercept else 0.0
        betas_cur = tuple(self.theta[1:] if self.include_intercept else self.theta)
        return KalmanStepResult(
            alpha=alpha_cur,
            betas=betas_cur,
            innovation=e_t,
            innovation_var=S_t,
            zscore=z_t,
            obs_var=self.R,
            state_cov_diag=tuple(self.P[i][i] for i in range(self.dim)),
            kalman_gain=tuple(K_t),
            valid=True,
        )

    def snapshot_state(self) -> dict[str, Any]:
        return {
            "n_predictors": self.n_predictors,
            "include_intercept": self.include_intercept,
            "theta": list(self.theta),
            "P": [list(r) for r in self.P],
            "q_diag": list(self.q_diag),
            "R": self.R,
        }

    def restore_state(self, state: Mapping[str, Any]) -> None:
        theta = [float(v) for v in state["theta"]]
        P = [[float(v) for v in r] for r in state["P"]]
        q_diag = [float(v) for v in state["q_diag"]]
        R = float(state["R"])
        if len(theta) != self.dim or not all(math.isfinite(v) for v in theta):
            raise StatsError("Invalid or non-finite theta in Kalman restore_state")
        if len(P) != self.dim or any(len(r) != self.dim or not all(math.isfinite(v) for v in r) for r in P):
            raise StatsError("Invalid or non-finite covariance matrix P in Kalman restore_state")
        if any(P[i][i] <= 0.0 for i in range(self.dim)):
            raise StatsError("Covariance diagonal in Kalman restore_state must be > 0")
        if len(q_diag) != self.dim or not all(math.isfinite(v) and v >= 0.0 for v in q_diag):
            raise StatsError("Invalid or non-finite q_diag in Kalman restore_state")
        if not math.isfinite(R) or R <= 0.0:
            raise StatsError("Invalid or non-finite R in Kalman restore_state")
        self.theta = theta
        self.P = P
        self.q_diag = [max(self.q_min, min(self.q_max, v)) for v in q_diag]
        self.R = max(self.min_obs_var, min(self.max_obs_var, R))


def run_kalman_hedge_ratio(
    y: Sequence[float],
    x: Sequence[float] | Sequence[Sequence[float]],
    *,
    warmup_bars: int = 0,
    **kalman_kwargs: Any,
) -> list[KalmanStepResult]:
    ys = sanitize_series(y, name="y")
    n = len(ys)
    if n == 0:
        raise StatsError("Empty series in run_kalman_hedge_ratio")
    X_raw, k, _ = _normalize_design_x(x, n)

    if warmup_bars <= 0:
        kf = KalmanHedgeRatioFilter(n_predictors=k, **kalman_kwargs)
        return [kf.step(ys[t], X_raw[t]) for t in range(n)]

    w = min(n, int(warmup_bars))
    # Strictly causal pre-warmup: step an independent filter on [0..w-1] using only data <= t,
    # then warm-start the primary filter on ys[:w], X_raw[:w] ONLY at t == w for t = w..n-1.
    pre_kf = KalmanHedgeRatioFilter(n_predictors=k, **kalman_kwargs)
    steps: list[KalmanStepResult] = [pre_kf.step(ys[t], X_raw[t]) for t in range(w)]
    if w >= 3 and w < n:
        kf = KalmanHedgeRatioFilter(n_predictors=k, **kalman_kwargs)
        kf.warm_start_ols(ys[:w], X_raw[:w])
        for t in range(w, n):
            steps.append(kf.step(ys[t], X_raw[t]))
    elif w < n:
        for t in range(w, n):
            steps.append(pre_kf.step(ys[t], X_raw[t]))
    return steps


def kalman_hedge_ratio_series(
    y: Sequence[float],
    x: Sequence[float] | Sequence[Sequence[float]],
    *,
    warmup_bars: int = 0,
    **kalman_kwargs: Any,
) -> list[float]:
    """E2E helper returning causal per-bar beta[0] trajectory of length len(y)."""
    if "init_cov_scale" not in kalman_kwargs:
        kalman_kwargs["init_cov_scale"] = 10.0
    if "delta" not in kalman_kwargs:
        kalman_kwargs["delta"] = 1e-3
    if "adaptive_qr" not in kalman_kwargs:
        kalman_kwargs["adaptive_qr"] = True
    steps = run_kalman_hedge_ratio(y, x, warmup_bars=warmup_bars, **kalman_kwargs)
    return [s.betas[0] for s in steps]


@dataclass(frozen=True, slots=True)
class BayesianHedgeResult:
    alpha: float
    betas: tuple[float, ...]
    beta_posterior_stds: tuple[float, ...]
    posterior_cov: tuple[tuple[float, ...], ...]
    posterior_noise_var: float
    shrinkage_weights: tuple[float, ...]
    residuals: tuple[float, ...]
    n_obs: int
    valid: bool
    reason: str = "OK"

    @property
    def hedge_ratio(self) -> float:
        return self.betas[0] if self.betas else 0.0


def bayesian_shrinkage_hedge_ratio(
    y: Sequence[float],
    x: Sequence[float] | Sequence[Sequence[float]],
    *,
    prior_betas: Optional[Sequence[float]] = None,
    prior_precision: float = 5.0,
    nig_a0: float = 2.0,
    nig_b0: float = 1e-4,
    include_intercept: bool = True,
) -> BayesianHedgeResult:
    ys = sanitize_series(y, name="y")
    n = len(ys)
    if n < 2:
        raise StatsError(f"Bayesian hedge ratio requires at least 2 observations, got {n}")
    if prior_precision < 0.0:
        raise StatsError(f"prior_precision must be >= 0, got {prior_precision}")
    X_raw, k, _ = _normalize_design_x(x, n)

    if prior_betas is None:
        beta0 = [1.0] * k if k == 1 else [1.0 / k] * k
    else:
        if len(prior_betas) != k:
            raise StatsError(f"prior_betas length {len(prior_betas)} != {k}")
        beta0 = [float(b) for b in prior_betas]

    if include_intercept:
        y_mean = math.fsum(ys) / n
        x_means = [math.fsum(X_raw[t][j] for t in range(n)) / n for j in range(k)]
        yc = [ys[t] - y_mean for t in range(n)]
        Xc = [[X_raw[t][j] - x_means[j] for j in range(k)] for t in range(n)]
    else:
        y_mean = 0.0
        x_means = [0.0] * k
        yc = list(ys)
        Xc = [list(r) for r in X_raw]

    XtX = [[math.fsum(Xc[t][i] * Xc[t][j] for t in range(n)) for j in range(k)] for i in range(k)]
    Xty = [math.fsum(Xc[t][i] * yc[t] for t in range(n)) for i in range(k)]

    lam_n = [[XtX[i][j] + (prior_precision if i == j else 0.0) for j in range(k)] for i in range(k)]
    rhs = [prior_precision * beta0[i] + Xty[i] for i in range(k)]
    mu_n = solve_linear_system(lam_n, rhs, ridge=1e-12, allow_ridge_fallback=True)

    y_ss = math.fsum(v * v for v in yc)
    prior_quad = prior_precision * math.fsum(b * b for b in beta0)
    post_quad = math.fsum(mu_n[i] * math.fsum(lam_n[i][j] * mu_n[j] for j in range(k)) for i in range(k))

    a_n = nig_a0 + 0.5 * n
    b_n = max(1e-15, nig_b0 + 0.5 * (y_ss + prior_quad - post_quad))
    noise_var = b_n / max(1.0, a_n - 1.0)

    lam_n_inv = mat_inv(lam_n, ridge=1e-12, allow_ridge_fallback=True)
    post_cov = tuple(tuple(noise_var * lam_n_inv[i][j] for j in range(k)) for i in range(k))
    post_stds = tuple(math.sqrt(max(0.0, post_cov[j][j])) for j in range(k))
    shrinkage = tuple(
        XtX[j][j] / max(EPS_VAR, XtX[j][j] + prior_precision)
        for j in range(k)
    )

    alpha = (y_mean - math.fsum(x_means[j] * mu_n[j] for j in range(k))) if include_intercept else 0.0
    residuals = tuple(ys[t] - alpha - math.fsum(mu_n[j] * X_raw[t][j] for j in range(k)) for t in range(n))

    return BayesianHedgeResult(
        alpha=alpha,
        betas=tuple(mu_n),
        beta_posterior_stds=post_stds,
        posterior_cov=post_cov,
        posterior_noise_var=noise_var,
        shrinkage_weights=shrinkage,
        residuals=residuals,
        n_obs=n,
        valid=True,
        reason="OK",
    )


bayesian_shrinkage_beta = bayesian_shrinkage_hedge_ratio


# ---------------------------------------------------------------------------
# 4.6 Multi-Asset Factor Models (Causal PCA & Factor Residuals)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class CausalPcaModel:
    coins: tuple[str, ...]
    active_mask: tuple[bool, ...]
    means: tuple[float, ...]
    stds: tuple[float, ...]
    eigenvalues: tuple[float, ...]
    explained_variance_ratios: tuple[float, ...]
    n_factors: int
    loadings: tuple[tuple[float, ...], ...]
    eigenportfolio_weights: tuple[tuple[float, ...], ...]
    factor_betas: tuple[tuple[float, ...], ...]
    factor_alphas: tuple[float, ...]
    train_end_idx: int


@dataclass(frozen=True, slots=True)
class PcaResidualScore:
    coin: str
    active: bool
    cum_residual: float
    ou_half_life_bars: float
    ou_theta: float
    adf_stat: float
    adf_p_value: float
    s_score: float
    eq_std: float
    is_mean_reverting: bool


@dataclass(frozen=True, slots=True)
class PcaFactorResult:
    eigenvalues: list[float]
    explained_variance_ratio: list[float]
    residuals: list[list[float]]
    loadings: list[list[float]]
    n_components: int
    model: CausalPcaModel


def fit_causal_pca_model(
    returns_matrix: Sequence[Sequence[float]],
    coins: Sequence[str],
    *,
    n_factors: Optional[int] = None,
    variance_explained_target: float = 0.70,
    max_factors: int = 5,
    cov_shrinkage: float = 0.05,
    clip_z: float = 6.0,
    min_valid_bars: int = 20,
) -> CausalPcaModel:
    T = len(returns_matrix)
    N = len(coins)
    if N == 0 or T < min_valid_bars:
        raise StatsError(f"Causal PCA requires N >= 1 and T >= {min_valid_bars}, got N={N}, T={T}")
    for t, row in enumerate(returns_matrix):
        if len(row) != N:
            raise StatsError(f"Row {t} width {len(row)} != {N}")

    means: list[float] = []
    stds: list[float] = []
    active_mask: list[bool] = []

    for j in range(N):
        col = sanitize_series([returns_matrix[t][j] for t in range(T)], name=f"returns[:, {j}]")
        mu = math.fsum(col) / T
        var = math.fsum((v - mu) ** 2 for v in col) / max(1, T - 1)
        sd = math.sqrt(max(0.0, var))
        means.append(mu)
        if sd > 1e-10:
            stds.append(sd)
            active_mask.append(True)
        else:
            stds.append(1.0)
            active_mask.append(False)

    active_idx = [j for j, act in enumerate(active_mask) if act]
    if not active_idx:
        # Degenerate zero-variance matrix
        return CausalPcaModel(
            coins=tuple(coins),
            active_mask=tuple(active_mask),
            means=tuple(means),
            stds=tuple(stds),
            eigenvalues=(0.0,),
            explained_variance_ratios=(0.0,),
            n_factors=0,
            loadings=tuple((0.0,) for _ in range(N)),
            eigenportfolio_weights=(),
            factor_betas=tuple(() for _ in range(N)),
            factor_alphas=(0.0,) * N,
            train_end_idx=T - 1,
        )

    m_act = len(active_idx)
    Z_act: list[list[float]] = []
    for t in range(T):
        z_row: list[float] = []
        for j in active_idx:
            z = (float(returns_matrix[t][j]) - means[j]) / stds[j]
            z = max(-clip_z, min(clip_z, z))
            z_row.append(z)
        Z_act.append(z_row)

    # Empirical correlation matrix with Ledoit-Wolf style diagonal shrinkage toward I
    eta = max(0.0, min(1.0, float(cov_shrinkage)))
    inv_tm1 = 1.0 / max(1, T - 1)
    C = [[0.0] * m_act for _ in range(m_act)]
    for i in range(m_act):
        for j in range(i, m_act):
            s = math.fsum(Z_act[t][i] * Z_act[t][j] for t in range(T)) * inv_tm1
            val = (1.0 - eta) * s + (eta if i == j else 0.0)
            C[i][j] = val
            C[j][i] = val

    raw_evals, V_act = symmetric_jacobi_eigen(C)
    evals = [max(0.0, ev) for ev in raw_evals]
    tot_ev = max(EPS_VAR, math.fsum(evals))
    ev_ratios = [ev / tot_ev for ev in evals]

    if n_factors is not None:
        K = max(1, min(m_act, int(n_factors)))
    else:
        K = 1
        cum = ev_ratios[0]
        limit = min(m_act, max(1, int(max_factors)))
        while K < limit and cum < variance_explained_target:
            cum += ev_ratios[K]
            K += 1

    # Loadings N x K
    loadings_full = [[0.0] * K for _ in range(N)]
    for act_r, orig_j in enumerate(active_idx):
        for k_idx in range(K):
            loadings_full[orig_j][k_idx] = V_act[act_r][k_idx]

    # Eigenportfolio weights K x N (Avellaneda-Lee Q_{j,k} / sigma_j normalized by L1 norm)
    ep_weights: list[list[float]] = []
    for k_idx in range(K):
        w_raw = [0.0] * N
        for orig_j in active_idx:
            w_raw[orig_j] = loadings_full[orig_j][k_idx] / stds[orig_j]
        l1 = math.fsum(abs(w) for w in w_raw)
        if l1 > EPS_ZERO:
            w_raw = [w / l1 for w in w_raw]
        ep_weights.append(w_raw)

    # Factor returns F (T x K)
    F = [
        [math.fsum(ep_weights[k_idx][j] * float(returns_matrix[t][j]) for j in range(N)) for k_idx in range(K)]
        for t in range(T)
    ]

    factor_betas: list[tuple[float, ...]] = []
    factor_alphas: list[float] = []
    for j in range(N):
        if not active_mask[j]:
            factor_alphas.append(0.0)
            factor_betas.append((0.0,) * K)
            continue
        y_j = [float(returns_matrix[t][j]) for t in range(T)]
        ols_j = estimate_ols_hedge_ratio(y_j, F, include_intercept=True, ridge=1e-10)
        factor_alphas.append(ols_j.alpha)
        factor_betas.append(ols_j.betas)

    return CausalPcaModel(
        coins=tuple(coins),
        active_mask=tuple(active_mask),
        means=tuple(means),
        stds=tuple(stds),
        eigenvalues=tuple(evals),
        explained_variance_ratios=tuple(ev_ratios),
        n_factors=K,
        loadings=tuple(tuple(r) for r in loadings_full),
        eigenportfolio_weights=tuple(tuple(r) for r in ep_weights),
        factor_betas=tuple(factor_betas),
        factor_alphas=tuple(factor_alphas),
        train_end_idx=T - 1,
    )


def extract_pca_residuals(
    model: CausalPcaModel,
    returns_matrix: Sequence[Sequence[float]],
    *,
    residual_mode: Literal["regression", "projection"] = "regression",
) -> list[list[float]]:
    if residual_mode not in ("regression", "projection"):
        raise StatsError(f"Unsupported residual_mode: {residual_mode!r}")
    N = len(model.coins)
    K = model.n_factors
    if not returns_matrix:
        return []
    out: list[list[float]] = []

    if K == 0:
        for row in returns_matrix:
            out.append([0.0 for _ in range(N)])
        return out

    for row in returns_matrix:
        if len(row) != N:
            raise StatsError(f"Row width {len(row)} != model N={N}")
        vals = [float(v) for v in row]
        if residual_mode == "regression":
            f_t = [
                math.fsum(model.eigenportfolio_weights[k_idx][j] * vals[j] for j in range(N))
                for k_idx in range(K)
            ]
            eps = [
                (vals[j] - model.factor_alphas[j] - math.fsum(model.factor_betas[j][k_idx] * f_t[k_idx] for k_idx in range(K)))
                if model.active_mask[j]
                else 0.0
                for j in range(N)
            ]
            out.append(eps)
        else:
            z = [((vals[j] - model.means[j]) / model.stds[j]) if model.active_mask[j] else 0.0 for j in range(N)]
            scores = [math.fsum(model.loadings[j][k_idx] * z[j] for j in range(N)) for k_idx in range(K)]
            z_hat = [math.fsum(model.loadings[j][k_idx] * scores[k_idx] for k_idx in range(K)) for j in range(N)]
            eps = [((z[j] - z_hat[j]) * model.stds[j]) if model.active_mask[j] else 0.0 for j in range(N)]
            out.append(eps)
    return out


def score_pca_residuals(
    model: CausalPcaModel,
    residuals_matrix: Sequence[Sequence[float]],
    *,
    demean_cum_residual: bool = True,
) -> list[PcaResidualScore]:
    T = len(residuals_matrix)
    N = len(model.coins)
    scores: list[PcaResidualScore] = []
    for j in range(N):
        coin = model.coins[j]
        if not model.active_mask[j] or T < 12:
            scores.append(PcaResidualScore(coin, model.active_mask[j], 0.0, float("inf"), 0.0, 0.0, 1.0, 0.0, 0.0, False))
            continue
        cum_series: list[float] = []
        acc = 0.0
        for t in range(T):
            acc += float(residuals_matrix[t][j])
            cum_series.append(acc)
        if demean_cum_residual:
            mu_c = math.fsum(cum_series) / T
            proc = [v - mu_c for v in cum_series]
        else:
            proc = cum_series

        ou = ou_half_life(proc)
        adf = adf_test(proc, regression="c", autolag="AIC")
        eq_sd = ou.eq_std if (math.isfinite(ou.eq_std) and ou.eq_std > EPS_ZERO) else max(
            EPS_ZERO,
            math.sqrt(math.fsum((v - math.fsum(proc) / T) ** 2 for v in proc) / max(1, T - 1)),
        )
        s_score = (proc[-1] - ou.eq_mean) / max(EPS_ZERO, eq_sd)
        scores.append(
            PcaResidualScore(
                coin=coin,
                active=True,
                cum_residual=proc[-1],
                ou_half_life_bars=ou.half_life_bars,
                ou_theta=ou.theta,
                adf_stat=adf.statistic,
                adf_p_value=adf.p_value,
                s_score=s_score,
                eq_std=eq_sd,
                is_mean_reverting=ou.is_mean_reverting and adf.is_stationary_5pct,
            )
        )
    return scores


def pca_factor_residuals(
    returns_matrix: Sequence[Sequence[float]],
    *,
    n_components: Optional[int] = None,
    coins: Optional[Sequence[str]] = None,
    series_axis: Literal["auto", "rows_are_vars", "cols_are_vars"] = "auto",
    cov_shrinkage: float = 0.01,
    min_valid_bars: int = 12,
) -> PcaFactorResult:
    """E2E-compatible PCA factor residual extractor (accepts N x T or T x N return matrices)."""
    if not returns_matrix:
        raise StatsError("returns_matrix cannot be empty")
    n_rows = len(returns_matrix)
    n_cols = len(returns_matrix[0])
    rows_are_vars = (series_axis == "rows_are_vars") or (series_axis == "auto" and n_rows < n_cols)
    t_by_n = mat_transpose(returns_matrix) if rows_are_vars else [[float(v) for v in r] for r in returns_matrix]
    n_assets = len(t_by_n[0])
    coin_names = tuple(coins) if coins is not None else tuple(f"A{i}" for i in range(n_assets))

    model = fit_causal_pca_model(
        t_by_n,
        coin_names,
        n_factors=n_components,
        cov_shrinkage=cov_shrinkage,
        min_valid_bars=min_valid_bars,
    )
    res_t_by_n = extract_pca_residuals(model, t_by_n, residual_mode="regression")
    residuals_out = [list(r) for r in mat_transpose(res_t_by_n)] if rows_are_vars else [list(r) for r in res_t_by_n]
    k_used = model.n_factors if n_components is None else min(len(model.explained_variance_ratios), max(1, int(n_components)))
    ev_ratios_k = list(model.explained_variance_ratios[:k_used])
    return PcaFactorResult(
        eigenvalues=list(model.eigenvalues),
        explained_variance_ratio=ev_ratios_k,
        residuals=residuals_out,
        loadings=[list(r) for r in model.loadings],
        n_components=model.n_factors,
        model=model,
    )


# ---------------------------------------------------------------------------
# Candidate Pair / Basket Summary Bridge (`test_t3_04` & M2-B)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class PairStatsSummary:
    pair_id: str
    legs: tuple[str, ...]
    coint_p: float
    adf_stat: float
    half_life_bars: float
    hedge_ratio: float
    zscore: float
    r_squared: float
    n_obs: int
    valid: bool


def analyze_candidate(
    candidate: Any,
    panel: Mapping[str, Sequence[Any]],
    *,
    as_of_ts_ms: Optional[int] = None,
) -> PairStatsSummary:
    """Compute causal cointegration, OU half-life, hedge ratio & zscore for a PairCandidate."""
    legs = tuple(candidate.legs) if hasattr(candidate, "legs") else tuple(candidate["legs"])
    pair_id = str(getattr(candidate, "pair_id", "-".join(legs)))
    aligned = align_pit_panel(panel, coins=legs, as_of_ts_ms=as_of_ts_ms, align_mode="inner", min_bars=12)
    T = len(aligned.timestamps_ms)

    if len(legs) == 2:
        y = [aligned.closes[t][0] for t in range(T)]
        x = [aligned.closes[t][1] for t in range(T)]
        eg = engle_granger_test(y, x, trend="c", autolag="AIC")
        spread = list(eg.residuals)
        ou = ou_half_life(spread)
        mean_sp = math.fsum(spread) / len(spread)
        sd_sp = math.sqrt(math.fsum((v - mean_sp) ** 2 for v in spread) / max(1, len(spread) - 1))
        z_cur = (spread[-1] - mean_sp) / max(EPS_ZERO, sd_sp)
        return PairStatsSummary(
            pair_id=pair_id,
            legs=legs,
            coint_p=eg.p_value,
            adf_stat=eg.statistic,
            half_life_bars=ou.half_life_bars,
            hedge_ratio=eg.hedge_ratio,
            zscore=z_cur,
            r_squared=eg.r_squared,
            n_obs=T,
            valid=eg.valid,
        )

    # 3+ leg basket
    mat_t_by_k = [[aligned.closes[t][j] for j in range(len(legs))] for t in range(T)]
    joh = johansen_test(mat_t_by_k, det_order=0, k_ar_diff=1, series_axis="cols_are_vars")
    weights = tuple(getattr(candidate, "weights", ()))
    if len(weights) != len(legs):
        weights = tuple(joh.normalized_vectors[r][0] for r in range(len(legs)))
    spread = [math.fsum(weights[j] * aligned.closes[t][j] for j in range(len(legs))) for t in range(T)]
    adf = adf_test(spread, regression="c", autolag="AIC", n_coint_vars=len(legs))
    ou = ou_half_life(spread)
    mean_sp = math.fsum(spread) / len(spread)
    sd_sp = math.sqrt(math.fsum((v - mean_sp) ** 2 for v in spread) / max(1, len(spread) - 1))
    z_cur = (spread[-1] - mean_sp) / max(EPS_ZERO, sd_sp)
    hr = (weights[1] / weights[0]) if abs(weights[0]) > EPS_ZERO else 0.0
    return PairStatsSummary(
        pair_id=pair_id,
        legs=legs,
        coint_p=min(joh.trace_p_values[0], adf.p_value),
        adf_stat=adf.statistic,
        half_life_bars=ou.half_life_bars,
        hedge_ratio=hr,
        zscore=z_cur,
        r_squared=ou.r_squared,
        n_obs=T,
        valid=joh.valid and adf.valid,
    )
