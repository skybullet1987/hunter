"""
DOMINUS STDLIB PYTEST COMPATIBILITY SHIM (`tests/pytest.py`)
============================================================
Allows test files containing `import pytest` to import and execute cleanly
under minimal standard library Python (e.g., LibreOffice Python on Windows)
without requiring external pytest to be installed.
"""

from __future__ import annotations

import contextlib
import math
import os
import sys
import types
import unittest
from pathlib import Path
from typing import Any, Callable, Dict, Generator, List, Optional, Tuple

from tests.unittest_fixture_bridge import MonkeyPatch, CapLog, PytestFixtureTestCase

FixtureRequest = Any


def fixture(*args: Any, **kwargs: Any) -> Any:
    """Decorator marking a function as a fixture."""
    autouse = kwargs.get("autouse", False)

    def decorator(fn: Callable[..., Any]) -> Callable[..., Any]:
        setattr(fn, "_pytestfixturefunction", True)
        setattr(fn, "__is_fixture__", True)
        setattr(fn, "_autouse", autouse)
        return fn

    if len(args) == 1 and callable(args[0]):
        return decorator(args[0])
    return decorator


class _MarkGen:
    def __getattr__(self, name: str) -> Any:
        if name == "parametrize":
            def parametrize_dec(argnames: Any, argvalues: Any) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
                def dec(fn: Callable[..., Any]) -> Callable[..., Any]:
                    setattr(fn, "_parametrize_spec", (argnames, argvalues))
                    return fn
                return dec
            return parametrize_dec

        if name == "skipif":
            def skipif_dec(condition: bool, reason: str = "") -> Callable[[Callable[..., Any]], Callable[..., Any]]:
                def dec(fn: Callable[..., Any]) -> Callable[..., Any]:
                    if condition:
                        setattr(fn, "__unittest_skip__", True)
                        setattr(fn, "__unittest_skip_why__", reason)
                        setattr(fn, "_skip_condition", True)
                        setattr(fn, "_skip_reason", reason)
                    return fn
                return dec
            return skipif_dec

        def generic_dec(*args: Any, **kwargs: Any) -> Any:
            if len(args) == 1 and callable(args[0]):
                return args[0]
            return lambda fn: fn

        return generic_dec


mark = _MarkGen()


@contextlib.contextmanager
def raises(exc_type: Any, match: Optional[str] = None) -> Any:
    info = types.SimpleNamespace(value=None)
    try:
        yield info
    except exc_type as exc:
        info.value = exc
        if match is not None:
            import re
            if not re.search(match, str(exc)):
                raise AssertionError(f"Regex {match!r} did not match {str(exc)!r}") from exc
    else:
        raise AssertionError(f"DID NOT RAISE {exc_type}")


class _Approx:
    def __init__(self, expected: Any, rel: float = 1e-6, abs_tol: float = 1e-12) -> None:
        self.expected = expected
        self.rel = float(rel)
        self.abs_tol = float(abs_tol)

    def __eq__(self, actual: Any) -> bool:
        if isinstance(self.expected, (tuple, list)) and isinstance(actual, (tuple, list)):
            if len(self.expected) != len(actual):
                return False
            return all(_Approx(e, self.rel, self.abs_tol) == a for e, a in zip(self.expected, actual))
        try:
            return math.isclose(float(actual), float(self.expected), rel_tol=self.rel, abs_tol=self.abs_tol)
        except Exception:
            return False

    def __repr__(self) -> str:
        return f"approx({self.expected!r})"


def approx(val: Any, rel: float = 1e-6, abs: float = 1e-12) -> _Approx:
    return _Approx(val, rel=rel, abs_tol=abs)


def skip(msg: str = "", allow_module_level: bool = False, **_kwargs: Any) -> Any:
    raise unittest.SkipTest(msg)


def importorskip(modname: str, minversion: Any = None, reason: Optional[str] = None) -> Any:
    try:
        return __import__(modname, fromlist=["*"])
    except ImportError as exc:
        raise unittest.SkipTest(reason or f"could not import {modname!r}: {exc}") from exc


def fail(msg: str = "") -> Any:
    raise AssertionError(msg)
