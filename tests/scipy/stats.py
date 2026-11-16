"""
DOMINUS STDLIB SCIPY.STATS COMPATIBILITY SHIM (`tests/scipy/stats.py`)
======================================================================
"""

from __future__ import annotations

import math
from typing import Any


class _Norm:
    @staticmethod
    def cdf(x: Any) -> float:
        try:
            val = float(x)
            return 0.5 * (1.0 + math.erf(val / math.sqrt(2.0)))
        except Exception:
            return 0.5

    @staticmethod
    def pdf(x: Any) -> float:
        try:
            val = float(x)
            return (1.0 / math.sqrt(2.0 * math.pi)) * math.exp(-0.5 * val * val)
        except Exception:
            return 0.0

    @staticmethod
    def ppf(q: Any) -> float:
        """Approximation of the probit function (standard normal inverse CDF)."""
        val = float(q)
        if val <= 0.0:
            return -10.0
        if val >= 1.0:
            return 10.0
        # Rational approximation (Abramowitz and Stegun 26.2.23)
        if val < 0.5:
            t = math.sqrt(-2.0 * math.log(val))
            c0, c1, c2 = 2.515517, 0.802853, 0.010328
            d1, d2, d3 = 1.432788, 0.189269, 0.001308
            return -(t - ((c2 * t + c1) * t + c0) / (((d3 * t + d2) * t + d1) * t + 1.0))
        else:
            t = math.sqrt(-2.0 * math.log(1.0 - val))
            c0, c1, c2 = 2.515517, 0.802853, 0.010328
            d1, d2, d3 = 1.432788, 0.189269, 0.001308
            return t - ((c2 * t + c1) * t + c0) / (((d3 * t + d2) * t + d1) * t + 1.0)


norm = _Norm()
