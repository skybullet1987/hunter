"""
DOMINUS STDLIB NUMPY COMPATIBILITY SHIM (`tests/numpy.py`)
==========================================================
Provides minimal numpy API shims for running tests under stdlib Python.
"""

from __future__ import annotations

import math
from typing import Any

ndarray = list
float64 = float
int64 = int
nan = float("nan")
inf = float("inf")
isnan = math.isnan
isfinite = math.isfinite
sqrt = math.sqrt
exp = math.exp
log = math.log

def array(x: Any, **_kwargs: Any) -> list:
    return list(x) if hasattr(x, "__iter__") else [x]

def zeros(n: Any, **_kwargs: Any) -> list:
    count = n if isinstance(n, int) else (n[0] if hasattr(n, "__getitem__") else int(n))
    return [0.0] * count

def ones(n: Any, **_kwargs: Any) -> list:
    count = n if isinstance(n, int) else (n[0] if hasattr(n, "__getitem__") else int(n))
    return [1.0] * count

def mean(x: Any, **_kwargs: Any) -> float:
    seq = list(x)
    return sum(seq) / max(len(seq), 1)

def std(x: Any, **_kwargs: Any) -> float:
    seq = list(x)
    if len(seq) <= 1:
        return 0.0
    m = sum(seq) / len(seq)
    var = sum((v - m) ** 2 for v in seq) / (len(seq) - 1)
    return math.sqrt(var)
