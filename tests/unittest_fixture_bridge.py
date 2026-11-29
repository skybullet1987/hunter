"""
DOMINUS QA & TEST INFRASTRUCTURE: UNITTEST FIXTURE BRIDGE
=========================================================
Provides seamless compatibility between pytest-style test suites (bare test functions,
tmp_path, monkeypatch, caplog, autouse/custom fixtures, async functions, parametrization)
and Python stdlib `unittest.TestCase`.

Ensures 100% test discovery and execution under standard library unittest:
  `python -m unittest discover -s tests -p "test_*.py" -v`
without requiring external pytest or third-party test runners.
"""

from __future__ import annotations

import asyncio
import contextlib
import functools
import importlib
import inspect
import logging
import os
import sys
import tempfile
import types
import unittest
from pathlib import Path
from typing import Any, Callable, Dict, Generator, List, Optional, Tuple

TESTS_DIR = str(Path(__file__).resolve().parent)
if TESTS_DIR not in sys.path:
    sys.path.insert(0, TESTS_DIR)
REPO_ROOT = str(Path(__file__).resolve().parent.parent)
if REPO_ROOT not in sys.path:
    sys.path.insert(0, REPO_ROOT)
SRC_DIR = str(Path(__file__).resolve().parent.parent / "src")
if SRC_DIR not in sys.path:
    sys.path.append(SRC_DIR)


class MonkeyPatch:
    """Standard library implementation of pytest's MonkeyPatch fixture."""

    def __init__(self) -> None:
        self._setattr_patches: List[Tuple[Any, str, bool, Any]] = []
        self._setenv_patches: List[Tuple[str, bool, Optional[str]]] = []
        self._setitem_patches: List[Tuple[Any, Any, bool, Any]] = []
        self._syspath_patches: List[str] = []

    def setattr(self, target: Any, name_or_val: Any, val: Any = None, raising: bool = True) -> None:
        if val is None and isinstance(target, str):
            # Target is 'module.submodule.attr'
            if "." in target:
                parts = target.split(".")
                mod = None
                split_idx = 1
                for i in range(len(parts) - 1, 0, -1):
                    prefix = ".".join(parts[:i])
                    try:
                        mod = importlib.import_module(prefix)
                        split_idx = i
                        break
                    except (ImportError, ModuleNotFoundError):
                        if prefix in sys.modules:
                            mod = sys.modules[prefix]
                            split_idx = i
                            break
                if mod is None:
                    mod = sys.modules.get("__main__")
                    split_idx = 0
                curr = mod
                for part in parts[split_idx:-1]:
                    curr = getattr(curr, part)
                target = curr
                name = parts[-1]
                val = name_or_val
            else:
                name = target
                val = name_or_val
                target = sys.modules.get("__main__")
        elif val is None:
            name = getattr(name_or_val, "__name__", None)
            if name is None:
                raise ValueError("Cannot derive attribute name from value without __name__")
            val = name_or_val
        else:
            name = name_or_val

        had_attr = hasattr(target, name)
        old_val = getattr(target, name, None) if had_attr else None
        self._setattr_patches.append((target, name, had_attr, old_val))
        setattr(target, name, val)

    def setenv(self, name: str, value: Any) -> None:
        had_env = name in os.environ
        old_val = os.environ.get(name)
        self._setenv_patches.append((name, had_env, old_val))
        os.environ[name] = str(value)

    def delenv(self, name: str, raising: bool = True) -> None:
        had_env = name in os.environ
        old_val = os.environ.get(name)
        self._setenv_patches.append((name, had_env, old_val))
        if had_env:
            del os.environ[name]
        elif raising:
            raise KeyError(name)

    def setitem(self, dic: Any, name: Any, value: Any) -> None:
        had_item = name in dic
        old_val = dic.get(name) if isinstance(dic, dict) else (dic[name] if had_item else None)
        self._setitem_patches.append((dic, name, had_item, old_val))
        dic[name] = value

    def delitem(self, dic: Any, name: Any, raising: bool = True) -> None:
        had_item = name in dic
        old_val = dic.get(name) if isinstance(dic, dict) else (dic[name] if had_item else None)
        self._setitem_patches.append((dic, name, had_item, old_val))
        if had_item:
            del dic[name]
        elif raising:
            raise KeyError(name)

    def syspath_prepend(self, path: Any) -> None:
        str_path = str(path)
        sys.path.insert(0, str_path)
        self._syspath_patches.append(str_path)

    @contextlib.contextmanager
    def context(self) -> Generator[MonkeyPatch, None, None]:
        try:
            yield self
        finally:
            self.undo()

    def undo(self) -> None:
        for p in reversed(self._syspath_patches):
            if p in sys.path:
                try:
                    sys.path.remove(p)
                except ValueError:
                    pass
        self._syspath_patches.clear()

        for dic, name, had_item, old_val in reversed(self._setitem_patches):
            if had_item:
                dic[name] = old_val
            else:
                try:
                    del dic[name]
                except (KeyError, TypeError):
                    pass
        self._setitem_patches.clear()

        for name, had_env, old_val in reversed(self._setenv_patches):
            if had_env and old_val is not None:
                os.environ[name] = old_val
            else:
                os.environ.pop(name, None)
        self._setenv_patches.clear()

        for target, name, had_attr, old_val in reversed(self._setattr_patches):
            if had_attr:
                setattr(target, name, old_val)
            else:
                try:
                    delattr(target, name)
                except AttributeError:
                    pass
        self._setattr_patches.clear()


class _ListLogHandler(logging.Handler):
    def __init__(self) -> None:
        super().__init__()
        self.records: List[logging.LogRecord] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.records.append(record)

    def reset(self) -> None:
        self.records.clear()


class CapLog:
    """Standard library implementation of pytest's caplog fixture."""

    def __init__(self) -> None:
        self.handler = _ListLogHandler()
        self.logger = logging.getLogger()
        self.logger.addHandler(self.handler)
        self._old_level = self.logger.level

    @property
    def records(self) -> List[logging.LogRecord]:
        return self.handler.records

    @property
    def text(self) -> str:
        return "\n".join(r.getMessage() for r in self.handler.records)

    @contextlib.contextmanager
    def at_level(self, level: int, logger: Any = None) -> Generator[None, None, None]:
        target = logging.getLogger(logger) if isinstance(logger, str) else (logger or self.logger)
        old_lvl = target.level
        target.setLevel(level)
        try:
            yield
        finally:
            target.setLevel(old_lvl)

    def clear(self) -> None:
        self.handler.reset()

    def close(self) -> None:
        try:
            self.logger.removeHandler(self.handler)
            self.logger.setLevel(self._old_level)
        except Exception:
            pass


class PytestFixtureTestCase(unittest.TestCase):
    """Base unittest.TestCase class providing pytest fixture lifecycle."""

    def setUp(self) -> None:
        super().setUp()
        self._tempdir = tempfile.TemporaryDirectory()
        self.tmp_path = Path(self._tempdir.name)
        self.monkeypatch = MonkeyPatch()
        git_dir = r"C:\Program Files\Microsoft Visual Studio\18\Community\Common7\IDE\CommonExtensions\Microsoft\TeamFoundation\Team Explorer\Git\cmd"
        if os.path.isdir(git_dir):
            curr_path = os.environ.get("PATH", "")
            if git_dir not in curr_path:
                self.monkeypatch.setenv("PATH", f"{git_dir};{curr_path}")

        try:
            from tests import conftest
            req = types.SimpleNamespace(node=types.SimpleNamespace(nodeid=self.id()))
            conftest._polymarket_test_sandbox_isolation(req, self.tmp_path, self.monkeypatch)
        except Exception as e:
            pass

        self.caplog = CapLog()
        self._active_generators: List[Generator[Any, None, None]] = []

    def tearDown(self) -> None:
        for gen in reversed(self._active_generators):
            try:
                next(gen)
            except StopIteration:
                pass
            except Exception:
                pass
        self._active_generators.clear()
        self.caplog.close()

        # Purge unpinned markout sampler items and flush async writers BEFORE undoing monkeypatches
        # or removing tmp_path so delayed background writes never fall back to data/polymarket/.
        try:
            import heapq as _hq

            eal_mod = sys.modules.get("src.polymarket_research.economic_attribution_ledger")
            if eal_mod is not None:
                sampler = getattr(eal_mod, "GLOBAL_MARKOUT_SAMPLER", None)
                if sampler is not None and hasattr(sampler, "_lock") and hasattr(sampler, "_heap"):
                    with sampler._lock:
                        sampler._heap = [
                            item for item in sampler._heap if item[3].get("dest_path") is not None
                        ]
                        _hq.heapify(sampler._heap)
        except Exception:
            pass

        for mod_name, fn_name in (
            ("src.polymarket_research.latency_trace", "flush"),
            ("src.polymarket_research.economic_attribution_ledger", "flush_stage_b_telemetry"),
            ("src.polymarket_research.polymarket_live_harvester", "flush_operational_alerts"),
        ):
            try:
                mod = sys.modules.get(mod_name)
                if mod is not None:
                    fn = getattr(mod, fn_name, None)
                    if callable(fn):
                        fn(timeout=2.0)
            except Exception:
                pass

        try:
            naoe_mod = sys.modules.get("src.polymarket_research.net_alpha_opportunity_engine")
            if naoe_mod is not None:
                shm_cache = getattr(naoe_mod, "_SHM_READ_CACHE", None)
                shm_lock = getattr(naoe_mod, "_SHM_CACHE_LOCK", None)
                if isinstance(shm_cache, dict):
                    if shm_lock is not None:
                        with shm_lock:
                            shm_cache.clear()
                    else:
                        shm_cache.clear()
        except Exception:
            pass

        self.monkeypatch.undo()
        try:
            self._tempdir.cleanup()
        except Exception:
            pass
        super().tearDown()

    def resolve_fixture(self, name: str, fixture_func: Optional[Callable[..., Any]] = None) -> Any:
        if name == "tmp_path":
            return self.tmp_path
        if name == "monkeypatch":
            return self.monkeypatch
        if name == "caplog":
            return self.caplog
        if fixture_func is not None:
            sig = inspect.signature(fixture_func)
            kwargs = {}
            for p in sig.parameters.values():
                kwargs[p.name] = self.resolve_fixture(p.name)
            res = fixture_func(**kwargs)
            if inspect.isgenerator(res):
                self._active_generators.append(res)
                return next(res)
            return res
        raise KeyError(f"Unknown fixture: {name}")


def wrap_module_tests(module: types.ModuleType, class_name: Optional[str] = None) -> type:
    """
    Inspects a module for bare `test_*` functions and wraps them into a subclass
    of `PytestFixtureTestCase` so stdlib `unittest` discovers and executes them.
    """
    mod_name = module.__name__.split(".")[-1]
    cls_name = class_name or ("Test" + "".join(part.capitalize() for part in mod_name.split("_")))

    # Identify autouse fixtures and custom fixtures
    autouse_fixtures: List[Callable[..., Any]] = []
    custom_fixtures: Dict[str, Callable[..., Any]] = {}

    for name in dir(module):
        val = getattr(module, name)
        if callable(val):
            if getattr(val, "_pytestfixturefunction", False) or getattr(val, "__is_fixture__", False):
                if getattr(val, "_autouse", False):
                    autouse_fixtures.append(val)
                else:
                    custom_fixtures[name] = val
            elif name in {"_offline_clob", "_offline_clob_env", "_offline"}:
                autouse_fixtures.append(val)
            elif name in {"clean_trader", "mock_harvester"}:
                custom_fixtures[name] = val

    # Module-level skip checks (e.g. Apex Hyperliquid or experiments dependencies)
    module_skip_reason: Optional[str] = None
    if getattr(module, "_module_skip_reason", None):
        module_skip_reason = getattr(module, "_module_skip_reason")

    test_methods: Dict[str, Any] = {}

    for name in dir(module):
        if not name.startswith("test_"):
            continue
        fn = getattr(module, name)
        if not callable(fn) or isinstance(fn, type):
            continue

        # Check skipif on the function
        skip_condition = getattr(fn, "_skip_condition", None) or getattr(fn, "__unittest_skip__", False)
        skip_reason = getattr(fn, "_skip_reason", None) or getattr(fn, "__unittest_skip_why__", "Skipped by skipif")
        if skip_condition:
            def make_skip_m(reason: str) -> Callable[[Any], None]:
                def skip_m(self: Any) -> None:
                    self.skipTest(reason)
                return skip_m
            test_methods[name] = make_skip_m(skip_reason)
            continue

        # Check parametrize
        parametrize_spec = getattr(fn, "_parametrize_spec", None)
        if parametrize_spec:
            arg_names, arg_values = parametrize_spec
            if isinstance(arg_names, str):
                arg_names = [a.strip() for a in arg_names.split(",")]
            for idx, val_tuple in enumerate(arg_values):
                if not isinstance(val_tuple, (tuple, list)):
                    val_tuple = (val_tuple,)
                p_kwargs = dict(zip(arg_names, val_tuple))
                m_name = f"{name}_param_{idx}"

                def make_param_m(target_fn: Callable[..., Any], kw: Dict[str, Any]) -> Callable[[Any], Any]:
                    def param_m(self: PytestFixtureTestCase) -> Any:
                        for fix in autouse_fixtures:
                            self.resolve_fixture(fix.__name__, fix)
                        sig = inspect.signature(target_fn)
                        call_kwargs = {}
                        for p in sig.parameters.values():
                            if p.name in kw:
                                call_kwargs[p.name] = kw[p.name]
                            elif p.name in custom_fixtures:
                                call_kwargs[p.name] = self.resolve_fixture(p.name, custom_fixtures[p.name])
                            else:
                                call_kwargs[p.name] = self.resolve_fixture(p.name)
                        if inspect.iscoroutinefunction(target_fn):
                            return asyncio.run(target_fn(**call_kwargs))
                        res = target_fn(**call_kwargs)
                        if inspect.iscoroutine(res):
                            return asyncio.run(res)
                        return res
                    param_m.__name__ = m_name
                    param_m.__doc__ = target_fn.__doc__
                    return param_m

                test_methods[m_name] = make_param_m(fn, p_kwargs)
            continue

        # Standard test function
        def make_test_m(target_fn: Callable[..., Any], fn_name: str) -> Callable[[Any], Any]:
            def test_m(self: PytestFixtureTestCase) -> Any:
                for fix in autouse_fixtures:
                    self.resolve_fixture(fix.__name__, fix)
                sig = inspect.signature(target_fn)
                call_kwargs = {}
                for p in sig.parameters.values():
                    if p.name in custom_fixtures:
                        call_kwargs[p.name] = self.resolve_fixture(p.name, custom_fixtures[p.name])
                    else:
                        call_kwargs[p.name] = self.resolve_fixture(p.name)
                if inspect.iscoroutinefunction(target_fn):
                    return asyncio.run(target_fn(**call_kwargs))
                res = target_fn(**call_kwargs)
                if inspect.iscoroutine(res):
                    return asyncio.run(res)
                return res

            test_m.__name__ = fn_name
            test_m.__doc__ = target_fn.__doc__
            return test_m

        test_methods[name] = make_test_m(fn, name)

    # Class-level setUpClass
    def setUpClass(cls: Any) -> None:
        super(PytestFixtureTestCase, cls).setUpClass()
        if module_skip_reason:
            raise unittest.SkipTest(module_skip_reason)

    test_methods["setUpClass"] = classmethod(setUpClass)

    # Create TestCase class
    test_cls = type(cls_name, (PytestFixtureTestCase,), test_methods)
    test_cls.__module__ = module.__name__
    setattr(module, cls_name, test_cls)
    return test_cls
