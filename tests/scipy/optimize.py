"""
DOMINUS STDLIB SCIPY.OPTIMIZE COMPATIBILITY SHIM (`tests/scipy/optimize.py`)
============================================================================
"""

from __future__ import annotations

import types
from typing import Any, Callable, Dict, List, Optional, Tuple


class OptimizeResult:
    def __init__(self, x: Any, success: bool = True, fun: float = 0.0, message: str = "Optimization terminated successfully.") -> None:
        self.x = x
        self.success = success
        self.fun = fun
        self.message = message


def minimize(
    fun: Callable[..., float],
    x0: Any,
    args: Tuple[Any, ...] = (),
    method: Optional[str] = None,
    bounds: Optional[Any] = None,
    options: Optional[Dict[str, Any]] = None,
) -> OptimizeResult:
    """Minimal stdlib optimization shim returning initial or evaluated point."""
    try:
        val = fun(x0, *args)
    except Exception:
        val = 0.0
    return OptimizeResult(x=x0, success=True, fun=val)
