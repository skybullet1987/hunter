"""
DOMINUS STDLIB PANDAS COMPATIBILITY SHIM (`tests/pandas.py`)
============================================================
Provides minimal pandas API shims for running tests under stdlib Python.
"""

from __future__ import annotations

import math
from typing import Any, Dict, List, Optional


class Series(list):
    def __init__(self, data: Any = None, **_kwargs: Any) -> None:
        super().__init__(data or [])

    def mean(self) -> float:
        return sum(self) / max(len(self), 1)

    def std(self) -> float:
        if len(self) <= 1:
            return 0.0
        m = self.mean()
        var = sum((v - m) ** 2 for v in self) / (len(self) - 1)
        return math.sqrt(var)

    def to_list(self) -> list:
        return list(self)


class DataFrame(dict):
    def __init__(self, data: Any = None, **_kwargs: Any) -> None:
        super().__init__(data or {})

    def __getitem__(self, key: Any) -> Any:
        try:
            return super().__getitem__(key)
        except KeyError:
            return Series()

    @property
    def empty(self) -> bool:
        return len(self) == 0

    @property
    def iloc(self) -> Any:
        return self


def isna(val: Any) -> bool:
    try:
        return math.isnan(float(val))
    except (TypeError, ValueError):
        return val is None
