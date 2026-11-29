"""
Pure-stdlib E2E test harness and MockHyperliquidServer for `tests/hyperliquid_rv/e2e/`.

Provides:
- Portable Python executable resolution (including LibreOffice Python on Windows).
- Milestone-gated `require_contract`, `require_cli`, and `require_artifact` helpers.
- Credential-sanitized `run_cli` subprocess runner and `isolated_workspace` context manager.
- Deterministic JSON fixture loader (`load_fixture`).
- Stateful local `MockHyperliquidServer` with 10 programmatic fault-injection modes.
"""

from __future__ import annotations

import contextlib
import copy
from datetime import datetime, timezone
import http.server
import importlib
import importlib.util
import json
import math
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from typing import Any, Iterator

REPO_ROOT = Path(__file__).resolve().parents[3]
E2E_DIR = Path(__file__).resolve().parent
FIXTURES_DIR = E2E_DIR / "fixtures"
SCRIPTS_HL_DIR = REPO_ROOT / "scripts" / "hyperliquid_rv"

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

_HL_SUBMODULES = frozenset({
    "config",
    "exchange",
    "data",
    "research",
    "portfolio",
    "execution",
    "ledger",
    "runtime",
})

_EXPLICIT_STRIPPED_KEYS = frozenset({
    "POLY_BUILDER_API_KEY",
    "EXECUTION_LIVE_CONFIRMED",
    "HL_ACCOUNT_ADDRESS",
    "HL_TESTNET_ACCOUNT_ADDRESS",
    "HYPERLIQUID_ACCOUNT_ADDRESS",
    "HYPERLIQUID_MASTER_ADDRESS",
    "HYPERLIQUID_API_KEY",
    "POLYGON_FUNDER_ADDRESS",
    "POLYGON_PROXY_ADDRESS",
    "GCP_PROJECT_ID",
    "GOOGLE_APPLICATION_CREDENTIALS",
    "APEX_ADMIN_RESET_TOKEN",
})

_STRIPPED_SUBSTRINGS = ("PRIVATE_KEY", "SECRET", "PASSPHRASE", "MNEMONIC")


def resolve_python_executable() -> str:
    """Resolve an executable Python binary path across LibreOffice Python and .venv."""
    candidates: list[Path] = []
    exe = Path(sys.executable)
    if exe.is_file():
        candidates.append(exe)
    elif exe.is_dir():
        candidates.extend([exe.parent / "python.exe", exe / "python.exe", exe.parent / "python"])
    for prefix in (getattr(sys, "prefix", ""), getattr(sys, "base_prefix", "")):
        if prefix:
            p = Path(prefix)
            candidates.extend([p / "python.exe", p / "Scripts" / "python.exe", p / "bin" / "python3", p / "bin" / "python"])

    for cand in candidates:
        if cand.is_file():
            return str(cand)
    raise FileNotFoundError(f"Unable to resolve Python executable from sys.executable={sys.executable!r}")


def is_strict_mode() -> bool:
    """Return True when HL_RV_E2E_STRICT enables unconditional failure on missing targets."""
    return os.environ.get("HL_RV_E2E_STRICT", "").strip().lower() in {"1", "true", "yes", "on"}


def _normalize_module_path(module_path: str) -> str:
    if module_path == "src.hyperliquid_rv" or module_path.startswith("src.hyperliquid_rv."):
        return module_path
    if module_path == "hyperliquid_rv" or module_path.startswith("hyperliquid_rv."):
        return f"src.{module_path}"
    top_pkg = module_path.split(".", 1)[0]
    if top_pkg not in _HL_SUBMODULES:
        try:
            if importlib.util.find_spec(top_pkg) is not None:
                return module_path
        except (ModuleNotFoundError, ValueError):
            pass
    return f"src.hyperliquid_rv.{module_path}"


def _missing_target_error(milestone: str, detail: str) -> Exception:
    if is_strict_mode():
        return AssertionError(f"[STRICT_E2E_FAIL {milestone}] {detail}")
    return unittest.SkipTest(f"[PENDING_MILESTONE {milestone}] {detail}")


def require_contract(module_path: str, symbol: str | None = None, milestone: str = "M1") -> Any:
    """
    Import a `src.hyperliquid_rv.*` contract module (and optional symbol).

    Missing modules/symbols skip under non-strict mode and fail under `HL_RV_E2E_STRICT=1`.
    Existing modules with `SyntaxError` or broken internal imports always fail loudly.
    """
    full_mod = _normalize_module_path(module_path)
    try:
        spec = importlib.util.find_spec(full_mod)
    except ModuleNotFoundError as exc:
        if exc.name == full_mod or (exc.name and full_mod.startswith(f"{exc.name}.")):
            spec = None
        else:
            raise

    if spec is None:
        raise _missing_target_error(milestone, f"Missing module: {full_mod}")

    mod = importlib.import_module(full_mod)
    if symbol is None:
        return mod
    if not hasattr(mod, symbol):
        raise _missing_target_error(milestone, f"Missing symbol: {full_mod}.{symbol}")
    return getattr(mod, symbol)


def require_cli(script_relpath: str, milestone: str = "M1") -> Path:
    """Locate a CLI script under `scripts/hyperliquid_rv/`, gated by `HL_RV_E2E_STRICT`."""
    normalized = script_relpath.replace("\\", "/")
    if normalized.startswith("/"):
        raise ValueError(f"CLI path must be relative, not absolute: {script_relpath!r}")
    rel = normalized.removeprefix("./")
    if rel.startswith("scripts/hyperliquid_rv/"):
        rel = rel[len("scripts/hyperliquid_rv/"):]
    cli_root = SCRIPTS_HL_DIR.resolve()
    target = (cli_root / rel).resolve()
    if not target.is_relative_to(cli_root):
        raise ValueError(f"CLI path escapes scripts/hyperliquid_rv/: {script_relpath!r}")
    if not target.is_file():
        raise _missing_target_error(milestone, f"Missing CLI script: scripts/hyperliquid_rv/{rel}")
    return target


def require_artifact(repo_relpath: str, milestone: str = "M2") -> Path:
    """Locate a config or documentation artifact inside `REPO_ROOT`, gated by `HL_RV_E2E_STRICT`."""
    normalized = repo_relpath.replace("\\", "/")
    if normalized.startswith("/"):
        raise ValueError(f"Artifact path must be relative, not absolute: {repo_relpath!r}")
    rel = normalized.removeprefix("./")
    root_resolved = REPO_ROOT.resolve()
    target = (root_resolved / rel).resolve()
    if not target.is_relative_to(root_resolved):
        raise ValueError(f"Artifact path escapes repository root: {repo_relpath!r}")
    if not target.exists():
        raise _missing_target_error(milestone, f"Missing artifact: {rel}")
    return target


def build_sanitized_cli_env(
    env_overrides: dict[str, str] | None = None,
    base_env: dict[str, str] | None = None,
) -> dict[str, str]:
    """Construct a credential-stripped subprocess environment for E2E CLI runs."""
    sensitive_keys = set(_EXPLICIT_STRIPPED_KEYS)
    try:
        from src.paa_os.permissions import SENSITIVE_SIGNING_ENV_KEYS
        sensitive_keys.update(str(k).upper() for k in SENSITIVE_SIGNING_ENV_KEYS)
    except Exception:
        pass

    raw = dict(base_env if base_env is not None else os.environ)
    clean: dict[str, str] = {}
    for k, v in raw.items():
        ku = k.upper()
        if ku in sensitive_keys or any(sub in ku for sub in _STRIPPED_SUBSTRINGS):
            continue
        clean[k] = v

    clean["PAA_SIGNING_DISABLED"] = "1"
    clean["PYTHONUNBUFFERED"] = "1"
    clean["APEX_ENABLE_WS_CACHE"] = "0"
    clean["PYTHONPATH"] = str(REPO_ROOT)

    if env_overrides:
        for k, v in env_overrides.items():
            clean[str(k)] = str(v)
    return clean


@contextlib.contextmanager
def isolated_workspace(prefix: str = "hl_rv_e2e_") -> Iterator[Path]:
    """Create an isolated temp workspace and redirect HOME/TMP/HL_RV_* env vars."""
    env_keys = (
        "HOME",
        "USERPROFILE",
        "TMP",
        "TEMP",
        "HL_RV_DATA_DIR",
        "HL_RV_STATE_DIR",
        "HL_RV_CONFIG_DIR",
    )
    prev_env = {k: os.environ.get(k) for k in env_keys}
    with tempfile.TemporaryDirectory(prefix=prefix) as td:
        root = Path(td)
        for sub in ("data", "state", "logs", "config", "tmp"):
            (root / sub).mkdir(parents=True, exist_ok=True)
        os.environ["HOME"] = str(root)
        os.environ["USERPROFILE"] = str(root)
        os.environ["TMP"] = str(root / "tmp")
        os.environ["TEMP"] = str(root / "tmp")
        os.environ["HL_RV_DATA_DIR"] = str(root / "data")
        os.environ["HL_RV_STATE_DIR"] = str(root / "state")
        os.environ["HL_RV_CONFIG_DIR"] = str(root / "config")
        try:
            yield root
        finally:
            for k, old_v in prev_env.items():
                if old_v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = old_v


def run_cli(
    script_path: Path,
    args: list[str],
    env_overrides: dict[str, str] | None = None,
    cwd: Path | None = None,
    timeout: float = 30.0,
) -> subprocess.CompletedProcess[str]:
    """Run a Python CLI script in a credential-sanitized, workspace-isolated subprocess."""
    py_exe = resolve_python_executable()
    script_resolved = Path(script_path).resolve()
    if cwd is not None:
        env = build_sanitized_cli_env(env_overrides=env_overrides)
        return subprocess.run(
            [py_exe, str(script_resolved), *args],
            cwd=str(cwd),
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
    with isolated_workspace() as ws:
        env = build_sanitized_cli_env(env_overrides=env_overrides)
        return subprocess.run(
            [py_exe, str(script_resolved), *args],
            cwd=str(ws),
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )


def load_fixture(name: str) -> Any:
    """Load a deterministic JSON fixture from `tests/hyperliquid_rv/e2e/fixtures/`."""
    base = FIXTURES_DIR.resolve()
    target = (base / name).resolve()
    if not target.is_relative_to(base):
        raise ValueError(f"Fixture path escapes fixtures directory: {name!r}")
    if not target.is_file():
        raise FileNotFoundError(f"Missing fixture file: {target}")
    return json.loads(target.read_text(encoding="utf-8"))


class MockHyperliquidServer:
    """
    Deterministic local HTTP mock for Hyperliquid `/info` and `/exchange` endpoints.

    Supports multi-profile account state, 3-regime market history, 500-row funding
    pagination, stateful order/cancel/modify handling, and 10 fault-injection modes.
    """

    def __init__(
        self,
        fixtures_dir: Path | None = None,
        default_account: str = "acct_1000",
    ) -> None:
        self._fixtures_dir = Path(fixtures_dir) if fixtures_dir is not None else FIXTURES_DIR
        self._default_account = default_account
        self._lock = threading.Lock()
        self._server: http.server.ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self._port: int = 0
        self._base_fixtures: dict[str, Any] = {}
        self._load_base_fixtures()
        self.reset()

    def _read_fixture(self, filename: str) -> Any:
        return json.loads((self._fixtures_dir / filename).read_text(encoding="utf-8"))

    def _load_base_fixtures(self) -> None:
        self._base_fixtures = {
            "meta": self._read_fixture("hl_meta_universe.json"),
            "spot": self._read_fixture("hl_spot_meta.json"),
            "perp_dexs": self._read_fixture("hl_perp_dexs.json"),
            "user_fees": self._read_fixture("hl_user_fees.json"),
            "regimes": self._read_fixture("hl_market_regimes.json"),
            "accounts": self._read_fixture("hl_accounts.json"),
        }

    def reset(self) -> None:
        with self._lock:
            self._requests: list[dict[str, Any]] = []
            self._faults: list[dict[str, Any]] = []
            self._funding_page_limit: int = 500
            self._regime_cursor: int | None = None
            self._next_oid: int = 900000001
            self._next_tid: int = 900001
            self._schedule_cancel_counts: dict[str, int] = {}
            self._accounts = copy.deepcopy(self._base_fixtures["accounts"])
            if self._default_account not in self._accounts:
                raise KeyError(f"Unknown default account profile: {self._default_account}")
            self._active_profile = self._default_account
            self._user_address_map = {
                v["user"].lower(): k for k, v in self._accounts.items() if "user" in v
            }
            self._order_history: dict[int, dict[str, Any]] = {}
            for prof in self._accounts.values():
                for o in prof.get("frontendOpenOrders", []):
                    self._order_history[int(o["oid"])] = {
                        "order": copy.deepcopy(o),
                        "status": "open",
                        "statusTimestamp": int(o.get("timestamp", 0)),
                    }
            self._asset_id_to_coin: dict[int, str] = {}
            for idx, entry in enumerate(self._base_fixtures["meta"][0]["universe"]):
                self._asset_id_to_coin[idx] = entry["name"]
            for entry in self._base_fixtures["spot"][0]["universe"]:
                self._asset_id_to_coin[10000 + int(entry["index"])] = entry["name"]
            xyz_meta = self._base_fixtures["perp_dexs"]["dexMetaAndAssetCtxs"]["xyz"][0]
            for idx, entry in enumerate(xyz_meta["universe"]):
                self._asset_id_to_coin[110000 + idx] = entry["name"]

    def __enter__(self) -> MockHyperliquidServer:
        parent = self

        class _Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

            def do_POST(self) -> None:  # noqa: N802
                length = int(self.headers.get("Content-Length", "0") or "0")
                raw = self.rfile.read(length) if length > 0 else b""
                try:
                    body = json.loads(raw.decode("utf-8")) if raw else {}
                except Exception:
                    parent._record_request(self.path, "POST", raw.decode("utf-8", errors="replace"), 422)
                    self._send_text(422, "Failed to deserialize the JSON body into the target type")
                    return

                status, headers, content_type, payload = parent._dispatch_post(self.path, body)
                parent._record_request(self.path, "POST", body, status)
                if content_type == "text/plain":
                    self._send_text(status, str(payload), headers=headers)
                else:
                    self._send_json(status, payload, headers=headers)

            def _send_json(self, status: int, data: Any, headers: dict[str, str] | None = None) -> None:
                raw_bytes = json.dumps(data).encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw_bytes)))
                for hk, hv in (headers or {}).items():
                    self.send_header(hk, hv)
                self.end_headers()
                self.wfile.write(raw_bytes)

            def _send_text(self, status: int, text: str, headers: dict[str, str] | None = None) -> None:
                raw_bytes = text.encode("utf-8")
                self.send_response(status)
                self.send_header("Content-Type", "text/plain; charset=utf-8")
                self.send_header("Content-Length", str(len(raw_bytes)))
                for hk, hv in (headers or {}).items():
                    self.send_header(hk, hv)
                self.end_headers()
                self.wfile.write(raw_bytes)

        self._server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self._port = int(self._server.server_address[1])
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self._thread is not None:
            self._thread.join(timeout=5.0)
            self._thread = None

    @property
    def base_url(self) -> str:
        if self._port <= 0:
            raise RuntimeError("MockHyperliquidServer is not running")
        return f"http://127.0.0.1:{self._port}"

    @property
    def info_url(self) -> str:
        return f"{self.base_url}/info"

    @property
    def exchange_url(self) -> str:
        return f"{self.base_url}/exchange"

    @property
    def requests(self) -> list[dict[str, Any]]:
        with self._lock:
            return copy.deepcopy(self._requests)

    def set_account_profile(self, profile_name: str, user_address: str | None = None) -> None:
        with self._lock:
            if profile_name not in self._accounts:
                raise KeyError(f"Unknown account profile: {profile_name}")
            self._active_profile = profile_name
            if user_address:
                self._user_address_map[user_address.lower()] = profile_name

    def set_regime_cursor(self, bar_index: int | None) -> None:
        with self._lock:
            if bar_index is None:
                self._regime_cursor = None
            else:
                max_idx = int(self._base_fixtures["regimes"]["bar_count"]) - 1
                self._regime_cursor = max(0, min(int(bar_index), max_idx))

    def inject_fault(self, mode: str, **kwargs: Any) -> None:
        with self._lock:
            if mode == "funding_page_limit":
                self._funding_page_limit = max(1, int(kwargs.get("limit", 500)))
                return
            match_type = kwargs.get("match_type")
            match_coin = kwargs.get("match_coin")
            allowed_types: frozenset[str] | None = None
            if mode == "crossed_book":
                if match_type is None:
                    match_type = "l2Book"
                if match_coin is None and kwargs.get("coin") is not None:
                    match_coin = kwargs.get("coin")
            elif mode == "stale_timestamp":
                if match_type is None:
                    allowed_types = frozenset({"l2Book", "candleSnapshot"})
                if match_coin is None and kwargs.get("coin") is not None:
                    match_coin = kwargs.get("coin")
            elif mode == "clock_skew":
                if match_coin is None and kwargs.get("coin") is not None:
                    match_coin = kwargs.get("coin")
            rule = {
                "mode": mode,
                "match_type": match_type,
                "match_coin": match_coin,
                "remaining_calls": kwargs.get("remaining_calls"),
                "_allowed_types": allowed_types,
                "params": dict(kwargs),
            }
            self._faults.append(rule)

    def clear_faults(self) -> None:
        with self._lock:
            self._faults.clear()
            self._funding_page_limit = 500

    def _record_request(self, path: str, method: str, body: Any, status_code: int) -> None:
        with self._lock:
            self._requests.append({
                "path": path,
                "method": method,
                "body": copy.deepcopy(body),
                "status_code": status_code,
                "ts_ms": int(time.time() * 1000),
            })

    def _pop_matching_faults(self, req_type: str | None, coin: str | set[str] | None) -> list[dict[str, Any]]:
        if coin is None:
            coins: set[str] = set()
        elif isinstance(coin, str):
            coins = {coin}
        else:
            coins = set(coin)
        matched: list[dict[str, Any]] = []
        kept: list[dict[str, Any]] = []
        for rule in self._faults:
            mt = rule.get("match_type")
            mc = rule.get("match_coin")
            allowed_types = rule.get("_allowed_types")
            type_ok = (mt == req_type) if mt is not None else (allowed_types is None or req_type in allowed_types)
            coin_ok = (mc is None) or (mc in coins)
            is_match = type_ok and coin_ok
            if is_match:
                matched.append(rule)
                rem = rule.get("remaining_calls")
                if rem is None:
                    kept.append(rule)
                elif int(rem) > 1:
                    rule["remaining_calls"] = int(rem) - 1
                    kept.append(rule)
            else:
                kept.append(rule)
        self._faults = kept
        return matched

    def _resolve_profile(self, user_addr: str | None) -> dict[str, Any]:
        if user_addr:
            prof_name = self._user_address_map.get(str(user_addr).lower(), self._active_profile)
        else:
            prof_name = self._active_profile
        return self._accounts[prof_name]

    def _dispatch_post(self, path: str, body: Any) -> tuple[int, dict[str, str], str, Any]:
        with self._lock:
            if not isinstance(body, dict):
                return 422, {}, "text/plain", "Failed to deserialize the JSON body into the target type"

            if path.rstrip("/") == "/info":
                return self._handle_info(body)
            if path.rstrip("/") == "/exchange":
                return self._handle_exchange(body)
            return 404, {}, "application/json", {"error": f"Unknown path: {path}"}

    def _apply_http_faults(
        self,
        matched: list[dict[str, Any]],
        headers: dict[str, str],
    ) -> tuple[int, dict[str, str], str, Any] | None:
        for rule in matched:
            mode = rule["mode"]
            params = rule["params"]
            if mode == "http_429":
                h = dict(headers)
                h["Retry-After"] = str(params.get("retry_after", "1"))
                return 429, h, "application/json", {"error": "Too many requests"}
            if mode == "http_500":
                return 500, dict(headers), "application/json", {"error": str(params.get("message", "Internal Server Error"))}
            if mode == "http_422":
                return 422, dict(headers), "text/plain", str(params.get("message", "Failed to deserialize the JSON body into the target type"))
        return None

    @staticmethod
    def _parse_optional_int(val: Any) -> tuple[bool, int | None]:
        if val is None:
            return True, None
        if isinstance(val, bool):
            return False, None
        try:
            return True, int(val)
        except (ValueError, TypeError):
            return False, None

    def _coin_for_asset_id(self, raw_asset: Any) -> str | None:
        if isinstance(raw_asset, bool):
            return None
        try:
            asset_id = int(raw_asset)
        except (ValueError, TypeError):
            return None
        return self._asset_id_to_coin.get(asset_id, f"ASSET_{asset_id}")

    @staticmethod
    def _find_open_order(prof: dict[str, Any], raw_oid: Any) -> dict[str, Any] | None:
        if raw_oid is None or isinstance(raw_oid, bool):
            return None
        if isinstance(raw_oid, int):
            for oo in prof["openOrders"]:
                if int(oo["oid"]) == raw_oid:
                    return oo
            return None
        if isinstance(raw_oid, str):
            for oo in prof["openOrders"]:
                if oo.get("cloid") == raw_oid:
                    return oo
            if raw_oid.isdigit():
                oid_int = int(raw_oid)
                for oo in prof["openOrders"]:
                    if int(oo["oid"]) == oid_int:
                        return oo
        return None

    def _extract_exchange_coins(self, action: dict[str, Any], prof: dict[str, Any]) -> set[str]:
        action_type = action.get("type")
        coins: set[str] = set()
        if action_type == "order":
            orders = action.get("orders")
            if isinstance(orders, list):
                for o in orders:
                    if isinstance(o, dict):
                        c = self._coin_for_asset_id(o.get("a", 0))
                        if c:
                            coins.add(c)
        elif action_type in {"cancel", "cancelByCloid"}:
            cancels = action.get("cancels")
            if isinstance(cancels, list):
                for c_item in cancels:
                    if isinstance(c_item, dict):
                        if "a" in c_item and c_item["a"] is not None:
                            c = self._coin_for_asset_id(c_item["a"])
                            if c:
                                coins.add(c)
                        else:
                            target_oid = c_item.get("o")
                            target_cloid = c_item.get("cloid")
                            for oo in prof.get("openOrders", []):
                                if (
                                    target_oid is not None
                                    and not isinstance(target_oid, bool)
                                    and str(oo.get("oid")) == str(target_oid)
                                ) or (target_cloid is not None and oo.get("cloid") == target_cloid):
                                    coins.add(str(oo["coin"]))
        elif action_type == "batchModify":
            modifies = action.get("modifies")
            if isinstance(modifies, list):
                for m in modifies:
                    if isinstance(m, dict):
                        m_ord = m.get("order")
                        if isinstance(m_ord, dict) and "a" in m_ord and m_ord["a"] is not None:
                            c = self._coin_for_asset_id(m_ord["a"])
                            if c:
                                coins.add(c)
                        else:
                            found = self._find_open_order(prof, m.get("oid"))
                            if found is not None:
                                coins.add(str(found["coin"]))
        elif action_type == "updateLeverage":
            c = self._coin_for_asset_id(action.get("asset", 0))
            if c:
                coins.add(c)
        return coins

    def _handle_info(self, body: dict[str, Any]) -> tuple[int, dict[str, str], str, Any]:
        req_type = body.get("type")
        req_obj = body.get("req")
        raw_coin = body.get("coin")
        coin: str | None = None
        if isinstance(raw_coin, str):
            coin = raw_coin
        elif isinstance(req_obj, dict) and isinstance(req_obj.get("coin"), str):
            coin = req_obj["coin"]
        matched = self._pop_matching_faults(req_type, coin)
        headers: dict[str, str] = {}

        skew_ms = 0
        stale_ms = 0
        crossed_rule: dict[str, Any] | None = None
        for rule in matched:
            if rule["mode"] == "clock_skew":
                skew_ms = int(rule["params"].get("skew_ms", 20000))
                headers["X-Server-Time-Ms"] = str(int(time.time() * 1000) + skew_ms)
            elif rule["mode"] == "stale_timestamp":
                stale_ms = int(rule["params"].get("stale_ms", 180000))
            elif rule["mode"] == "crossed_book":
                crossed_rule = rule["params"]

        http_err = self._apply_http_faults(matched, headers)
        if http_err is not None:
            return http_err

        if req_type == "metaAndAssetCtxs":
            dex = body.get("dex")
            if dex:
                if not isinstance(dex, str):
                    return 422, headers, "text/plain", "Failed to deserialize the JSON body into the target type"
                dex_map = self._base_fixtures["perp_dexs"].get("dexMetaAndAssetCtxs", {})
                if dex not in dex_map:
                    return 422, headers, "text/plain", "Failed to deserialize the JSON body into the target type"
                return 200, headers, "application/json", copy.deepcopy(dex_map[dex])
            return 200, headers, "application/json", copy.deepcopy(self._base_fixtures["meta"])

        if req_type == "spotMetaAndAssetCtxs":
            return 200, headers, "application/json", copy.deepcopy(self._base_fixtures["spot"])

        if req_type == "perpDexs":
            return 200, headers, "application/json", copy.deepcopy(self._base_fixtures["perp_dexs"]["perpDexs"])

        if req_type == "userFees":
            return 200, headers, "application/json", copy.deepcopy(self._base_fixtures["user_fees"])

        if req_type == "candleSnapshot":
            if not isinstance(req_obj, dict):
                return 422, headers, "text/plain", "Failed to deserialize the JSON body into the target type"
            target_coin = req_obj.get("coin", "ETH")
            if not isinstance(target_coin, str):
                return 422, headers, "text/plain", "Failed to deserialize the JSON body into the target type"
            ok_s, start_t = self._parse_optional_int(req_obj.get("startTime"))
            ok_e, end_t = self._parse_optional_int(req_obj.get("endTime"))
            if not ok_s or not ok_e:
                return 422, headers, "text/plain", "Failed to deserialize the JSON body into the target type"
            all_candles = self._base_fixtures["regimes"]["candles"].get(target_coin, [])
            if self._regime_cursor is not None:
                all_candles = all_candles[: self._regime_cursor + 1]
            out = []
            for c in all_candles:
                ct = int(c["t"])
                if start_t is not None and ct < start_t:
                    continue
                if end_t is not None and ct > end_t:
                    continue
                out.append(copy.deepcopy(c))
            if out and stale_ms:
                out[-1]["t"] = int(out[-1]["t"]) - stale_ms
                out[-1]["T"] = int(out[-1]["T"]) - stale_ms
            if out and skew_ms:
                out[-1]["t"] = int(out[-1]["t"]) + skew_ms
            return 200, headers, "application/json", out

        if req_type == "fundingHistory":
            target_coin = body.get("coin", "ETH")
            if not isinstance(target_coin, str):
                return 422, headers, "text/plain", "Failed to deserialize the JSON body into the target type"
            ok_s, start_t = self._parse_optional_int(body.get("startTime"))
            ok_e, end_t = self._parse_optional_int(body.get("endTime"))
            if not ok_s or not ok_e:
                return 422, headers, "text/plain", "Failed to deserialize the JSON body into the target type"
            items = self._base_fixtures["regimes"]["funding_history"].get(target_coin, [])
            if self._regime_cursor is not None:
                items = items[: self._regime_cursor + 1]
            filtered = [
                copy.deepcopy(it)
                for it in items
                if (start_t is None or int(it["time"]) >= start_t)
                and (end_t is None or int(it["time"]) <= end_t)
            ]
            filtered.sort(key=lambda x: int(x["time"]))
            return 200, headers, "application/json", filtered[: self._funding_page_limit]

        if req_type == "l2Book":
            target_coin = body.get("coin", "ETH")
            if not isinstance(target_coin, str):
                return 422, headers, "text/plain", "Failed to deserialize the JSON body into the target type"
            books = self._base_fixtures["regimes"]["l2_books"]["normal"]
            book = copy.deepcopy(books.get(target_coin) or books["ETH"])
            book["coin"] = target_coin
            if self._regime_cursor is not None:
                c_list = self._base_fixtures["regimes"]["candles"].get(target_coin)
                if c_list:
                    bar = c_list[self._regime_cursor]
                    mid = float(bar["c"])
                    book["time"] = int(bar["T"])
                    half = mid * 0.0001
                    for lvl_i in range(len(book["levels"][0])):
                        book["levels"][0][lvl_i]["px"] = f"{mid - half * (lvl_i + 1):.4f}".rstrip("0").rstrip(".")
                        book["levels"][1][lvl_i]["px"] = f"{mid + half * (lvl_i + 1):.4f}".rstrip("0").rstrip(".")
            if stale_ms:
                book["time"] = int(book["time"]) - stale_ms
            if skew_ms:
                book["time"] = int(book["time"]) + skew_ms
            if crossed_rule is not None and crossed_rule.get("coin", target_coin) == target_coin:
                book["levels"][0][0]["px"] = str(crossed_rule.get("bid_px", "2001.0"))
                book["levels"][1][0]["px"] = str(crossed_rule.get("ask_px", "2000.5"))
            return 200, headers, "application/json", book

        if req_type == "clearinghouseState":
            prof = self._resolve_profile(body.get("user"))
            state = copy.deepcopy(prof["clearinghouseState"])
            if skew_ms:
                state["time"] = int(state["time"]) + skew_ms
            return 200, headers, "application/json", state

        if req_type == "spotClearinghouseState":
            prof = self._resolve_profile(body.get("user"))
            return 200, headers, "application/json", copy.deepcopy(prof["spotClearinghouseState"])

        if req_type == "openOrders":
            prof = self._resolve_profile(body.get("user"))
            return 200, headers, "application/json", copy.deepcopy(prof["openOrders"])

        if req_type == "frontendOpenOrders":
            prof = self._resolve_profile(body.get("user"))
            return 200, headers, "application/json", copy.deepcopy(prof["frontendOpenOrders"])

        if req_type == "userFills":
            prof = self._resolve_profile(body.get("user"))
            return 200, headers, "application/json", copy.deepcopy(prof["userFills"][:2000])

        if req_type == "userFillsByTime":
            prof = self._resolve_profile(body.get("user"))
            ok_s, start_t = self._parse_optional_int(body.get("startTime"))
            ok_e, end_t = self._parse_optional_int(body.get("endTime"))
            if not ok_s or not ok_e:
                return 422, headers, "text/plain", "Failed to deserialize the JSON body into the target type"
            fills = [
                copy.deepcopy(f)
                for f in prof["userFills"]
                if (start_t is None or int(f["time"]) >= start_t)
                and (end_t is None or int(f["time"]) <= end_t)
            ]
            return 200, headers, "application/json", fills[:2000]

        if req_type == "userFunding":
            prof = self._resolve_profile(body.get("user"))
            ok_s, start_t = self._parse_optional_int(body.get("startTime"))
            ok_e, end_t = self._parse_optional_int(body.get("endTime"))
            if not ok_s or not ok_e:
                return 422, headers, "text/plain", "Failed to deserialize the JSON body into the target type"
            items = [
                copy.deepcopy(f)
                for f in prof["userFunding"]
                if (start_t is None or int(f["time"]) >= start_t)
                and (end_t is None or int(f["time"]) <= end_t)
            ]
            return 200, headers, "application/json", items[: self._funding_page_limit]

        if req_type == "orderStatus":
            oid = body.get("oid")
            if isinstance(oid, int) and not isinstance(oid, bool) and oid in self._order_history:
                return 200, headers, "application/json", {"status": "order", "order": copy.deepcopy(self._order_history[oid])}
            if isinstance(oid, str):
                for rec in self._order_history.values():
                    if rec["order"].get("cloid") == oid:
                        return 200, headers, "application/json", {"status": "order", "order": copy.deepcopy(rec)}
            return 200, headers, "application/json", {"status": "unknownOid"}

        return 422, headers, "text/plain", "Failed to deserialize the JSON body into the target type"

    def _bbo_for_coin(self, coin: str) -> tuple[float, float]:
        books = self._base_fixtures["regimes"]["l2_books"]["normal"]
        book = books.get(coin)
        if book:
            return float(book["levels"][0][0]["px"]), float(book["levels"][1][0]["px"])
        return 100.0, 100.02

    def _record_fill(
        self,
        prof: dict[str, Any],
        coin: str,
        side: str,
        px_str: str,
        sz_str: str,
        oid: int,
        crossed: bool,
        cloid: str | None,
        is_spot: bool = False,
    ) -> None:
        tid = self._next_tid
        self._next_tid += 1
        if is_spot:
            fee_rate = 0.0007 if crossed else 0.0004
        else:
            fee_rate = 0.00045 if crossed else 0.00015
        fee = float(px_str) * float(sz_str) * fee_rate
        fill = {
            "coin": coin,
            "px": px_str,
            "sz": sz_str,
            "side": side,
            "time": int(time.time() * 1000),
            "startPosition": "0.0",
            "dir": "Open Long" if side == "B" else "Open Short",
            "closedPnl": "0.0",
            "hash": f"0x{tid:064x}",
            "oid": oid,
            "crossed": crossed,
            "fee": f"{fee:.6f}",
            "tid": tid,
            "feeToken": "USDC",
            "twapId": None,
        }
        if cloid is not None:
            fill["cloid"] = cloid
        prof["userFills"].append(fill)

    def _handle_exchange(self, body: dict[str, Any]) -> tuple[int, dict[str, str], str, Any]:
        action = body.get("action")
        if not isinstance(action, dict):
            return 422, {}, "text/plain", "Failed to deserialize the JSON body into the target type"
        action_type = action.get("type")
        prof = self._accounts[self._active_profile]
        coins = self._extract_exchange_coins(action, prof)
        matched = self._pop_matching_faults(action_type, coins)
        headers: dict[str, str] = {}

        http_err = self._apply_http_faults(matched, headers)
        if http_err is not None:
            return http_err

        for rule in matched:
            if rule["mode"] == "reject_order" and rule["params"].get("top_level"):
                return 200, headers, "application/json", {
                    "status": "err",
                    "response": str(rule["params"].get("error_msg", "Order rejected.")),
                }

        if action_type == "order":
            orders = action.get("orders")
            if orders is None:
                orders = []
            if not isinstance(orders, list) or any(not isinstance(o, dict) for o in orders):
                return 422, headers, "text/plain", "Failed to deserialize the JSON body into the target type"
            statuses: list[Any] = []
            for idx, order in enumerate(orders):
                ok_asset, asset_id = self._parse_optional_int(order.get("a", 0))
                if not ok_asset or asset_id is None:
                    return 422, headers, "text/plain", "Failed to deserialize the JSON body into the target type"
                coin = self._asset_id_to_coin.get(asset_id, f"ASSET_{asset_id}")
                is_spot = 10000 <= asset_id < 100000

                # Check injected order-level faults
                injected_err = None
                partial_rule = None
                for rule in matched:
                    rule_mc = rule.get("match_coin")
                    if rule_mc is not None and rule_mc != coin:
                        continue
                    p = rule["params"]
                    idx_match = (int(p["order_idx"]) == idx) if "order_idx" in p and p["order_idx"] is not None else (rule_mc is not None or idx == 0)
                    if rule["mode"] == "reject_order" and not p.get("top_level") and idx_match:
                        injected_err = str(p.get("error_msg", "Order rejected."))
                    elif rule["mode"] == "alo_reject" and idx_match:
                        injected_err = "Post only order would have immediately matched, bbo was 1999.9@2000.1."
                    elif rule["mode"] == "partial_fill" and (p.get("order_idx") is None or int(p.get("order_idx")) == idx):
                        partial_rule = p

                if injected_err is not None:
                    statuses.append({"error": injected_err})
                    continue

                is_buy = bool(order.get("b", True))
                side = "B" if is_buy else "A"
                px_str = str(order.get("p", "0"))
                sz_str = str(order.get("s", "0"))
                reduce_only = bool(order.get("r", False))
                t_obj = order.get("t")
                limit_obj = t_obj.get("limit") if isinstance(t_obj, dict) else None
                tif = str(limit_obj.get("tif", "Gtc")) if isinstance(limit_obj, dict) else "Gtc"
                cloid = order.get("c")

                try:
                    px = float(px_str)
                    sz = float(sz_str)
                except (ValueError, TypeError):
                    statuses.append({"error": "Order has invalid price."})
                    continue
                if not math.isfinite(px) or px <= 0:
                    statuses.append({"error": "Order has invalid price."})
                    continue
                if not math.isfinite(sz) or sz <= 0:
                    statuses.append({"error": "Order has invalid size."})
                    continue
                if px * sz < 10.0 and not reduce_only:
                    statuses.append({"error": "Order must have minimum value of $10."})
                    continue

                best_bid, best_ask = self._bbo_for_coin(coin)
                if tif == "Alo" and ((is_buy and px >= best_ask) or (not is_buy and px <= best_bid)):
                    statuses.append({"error": f"Post only order would have immediately matched, bbo was {best_bid}@{best_ask}."})
                    continue

                oid = self._next_oid
                self._next_oid += 1
                now_ms = int(time.time() * 1000)

                if partial_rule is not None:
                    ratio = max(0.01, min(0.99, float(partial_rule.get("fill_ratio", 0.4))))
                    filled_sz = round(sz * ratio, 8)
                    rem_sz = round(sz - filled_sz, 8)
                    self._record_fill(prof, coin, side, px_str, f"{filled_sz:g}", oid, tif == "Ioc", cloid, is_spot=is_spot)
                    if tif == "Ioc":
                        ioc_order_rec: dict[str, Any] = {
                            "coin": coin,
                            "side": side,
                            "limitPx": px_str,
                            "sz": "0.0",
                            "oid": oid,
                            "timestamp": now_ms,
                            "origSz": sz_str,
                            "reduceOnly": reduce_only,
                            "orderType": "Limit",
                            "tif": tif,
                        }
                        if cloid is not None:
                            ioc_order_rec["cloid"] = cloid
                        self._order_history[oid] = {
                            "order": ioc_order_rec,
                            "status": "filled",
                            "statusTimestamp": now_ms,
                        }
                        statuses.append({"filled": {"totalSz": f"{filled_sz:g}", "avgPx": px_str, "oid": oid}})
                    else:
                        open_entry = {
                            "coin": coin, "side": side, "limitPx": px_str, "sz": f"{rem_sz:g}",
                            "oid": oid, "timestamp": now_ms, "origSz": sz_str,
                        }
                        if cloid is not None:
                            open_entry["cloid"] = cloid
                        prof["openOrders"].append(open_entry)
                        fe_entry = {
                            **open_entry, "triggerCondition": "N/A", "isTrigger": False,
                            "triggerPx": "0.0", "children": [], "isPositionTpsl": False,
                            "reduceOnly": reduce_only, "orderType": "Limit", "tif": tif,
                        }
                        prof["frontendOpenOrders"].append(fe_entry)
                        self._order_history[oid] = {"order": copy.deepcopy(fe_entry), "status": "open", "statusTimestamp": now_ms}
                        resting_payload: dict[str, Any] = {"oid": oid}
                        if cloid is not None:
                            resting_payload["cloid"] = cloid
                        statuses.append({"resting": resting_payload})
                    continue

                if tif == "Ioc":
                    self._record_fill(prof, coin, side, px_str, sz_str, oid, True, cloid, is_spot=is_spot)
                    ioc_full_rec: dict[str, Any] = {
                        "coin": coin,
                        "side": side,
                        "limitPx": px_str,
                        "sz": "0.0",
                        "oid": oid,
                        "timestamp": now_ms,
                        "origSz": sz_str,
                        "reduceOnly": reduce_only,
                        "orderType": "Limit",
                        "tif": tif,
                    }
                    if cloid is not None:
                        ioc_full_rec["cloid"] = cloid
                    self._order_history[oid] = {
                        "order": ioc_full_rec,
                        "status": "filled",
                        "statusTimestamp": now_ms,
                    }
                    statuses.append({"filled": {"totalSz": sz_str, "avgPx": px_str, "oid": oid}})
                else:
                    open_entry = {
                        "coin": coin, "side": side, "limitPx": px_str, "sz": sz_str,
                        "oid": oid, "timestamp": now_ms, "origSz": sz_str,
                    }
                    if cloid is not None:
                        open_entry["cloid"] = cloid
                    prof["openOrders"].append(open_entry)
                    fe_entry = {
                        **open_entry, "triggerCondition": "N/A", "isTrigger": False,
                        "triggerPx": "0.0", "children": [], "isPositionTpsl": False,
                        "reduceOnly": reduce_only, "orderType": "Limit", "tif": tif,
                    }
                    prof["frontendOpenOrders"].append(fe_entry)
                    self._order_history[oid] = {"order": copy.deepcopy(fe_entry), "status": "open", "statusTimestamp": now_ms}
                    resting_payload = {"oid": oid}
                    if cloid is not None:
                        resting_payload["cloid"] = cloid
                    statuses.append({"resting": resting_payload})

            return 200, headers, "application/json", {
                "status": "ok",
                "response": {"type": "order", "data": {"statuses": statuses}},
            }

        if action_type in {"cancel", "cancelByCloid"}:
            cancels = action.get("cancels")
            if cancels is None:
                cancels = []
            if not isinstance(cancels, list) or any(not isinstance(c, dict) for c in cancels):
                return 422, headers, "text/plain", "Failed to deserialize the JSON body into the target type"
            statuses = []
            for c in cancels:
                if "a" in c and c["a"] is not None:
                    ok_a, _ = self._parse_optional_int(c["a"])
                    if not ok_a:
                        return 422, headers, "text/plain", "Failed to deserialize the JSON body into the target type"
                ok_oid, target_oid = self._parse_optional_int(c.get("o"))
                if not ok_oid:
                    return 422, headers, "text/plain", "Failed to deserialize the JSON body into the target type"
                target_cloid = c.get("cloid")
                idx_found = None
                for i, oo in enumerate(prof["openOrders"]):
                    if (target_oid is not None and int(oo["oid"]) == target_oid) or (
                        target_cloid is not None and oo.get("cloid") == target_cloid
                    ):
                        idx_found = i
                        break
                if idx_found is None:
                    statuses.append({"error": "Order was never placed, already canceled, or filled."})
                else:
                    removed = prof["openOrders"].pop(idx_found)
                    prof["frontendOpenOrders"] = [x for x in prof["frontendOpenOrders"] if int(x["oid"]) != int(removed["oid"])]
                    if int(removed["oid"]) in self._order_history:
                        self._order_history[int(removed["oid"])]["status"] = "canceled"
                    statuses.append("success")
            return 200, headers, "application/json", {
                "status": "ok",
                "response": {"type": action_type, "data": {"statuses": statuses}},
            }

        if action_type == "batchModify":
            modifies = action.get("modifies")
            if modifies is None:
                modifies = []
            if not isinstance(modifies, list) or any(not isinstance(m, dict) for m in modifies):
                return 422, headers, "text/plain", "Failed to deserialize the JSON body into the target type"
            statuses = []
            for m in modifies:
                raw_oid = m.get("oid")
                order = m.get("order")
                if order is None:
                    order = {}
                if not isinstance(order, dict):
                    return 422, headers, "text/plain", "Failed to deserialize the JSON body into the target type"
                found = self._find_open_order(prof, raw_oid)
                if found is None:
                    statuses.append({"error": "Cannot modify order: not found."})
                    continue

                matched_oid = int(found["oid"])
                new_px_str = str(order["p"]) if "p" in order else str(found["limitPx"])
                new_sz_str = str(order["s"]) if "s" in order else str(found["sz"])
                try:
                    new_px = float(new_px_str)
                    new_sz = float(new_sz_str)
                except (ValueError, TypeError):
                    statuses.append({"error": "Order has invalid price."})
                    continue
                if not math.isfinite(new_px) or new_px <= 0:
                    statuses.append({"error": "Order has invalid price."})
                    continue
                if not math.isfinite(new_sz) or new_sz <= 0:
                    statuses.append({"error": "Order has invalid size."})
                    continue

                fe_match = next((fe for fe in prof["frontendOpenOrders"] if int(fe["oid"]) == matched_oid), None)
                hist_entry = self._order_history.get(matched_oid)
                if "r" in order:
                    reduce_only = bool(order["r"])
                elif fe_match is not None:
                    reduce_only = bool(fe_match.get("reduceOnly", False))
                elif hist_entry is not None:
                    reduce_only = bool(hist_entry["order"].get("reduceOnly", False))
                else:
                    reduce_only = False

                if new_px * new_sz < 10.0 and not reduce_only:
                    statuses.append({"error": "Order must have minimum value of $10."})
                    continue

                found["limitPx"] = new_px_str
                found["sz"] = new_sz_str
                for fe in prof["frontendOpenOrders"]:
                    if int(fe["oid"]) == matched_oid:
                        fe["limitPx"] = new_px_str
                        fe["sz"] = new_sz_str
                        if "r" in order:
                            fe["reduceOnly"] = reduce_only
                if hist_entry is not None:
                    hist_ord = hist_entry["order"]
                    hist_ord["limitPx"] = new_px_str
                    hist_ord["sz"] = new_sz_str
                    if "r" in order:
                        hist_ord["reduceOnly"] = reduce_only

                resting_payload = {"oid": matched_oid}
                if found.get("cloid") is not None:
                    resting_payload["cloid"] = found["cloid"]
                statuses.append({"resting": resting_payload})
            return 200, headers, "application/json", {
                "status": "ok",
                "response": {"type": "batchModify", "data": {"statuses": statuses}},
            }

        if action_type == "scheduleCancel":
            ok_ct, cancel_time_int = self._parse_optional_int(action.get("time"))
            if not ok_ct:
                return 422, headers, "text/plain", "Failed to deserialize the JSON body into the target type"
            now_ms = int(time.time() * 1000)
            if cancel_time_int is not None and cancel_time_int < now_ms + 5000:
                return 200, headers, "application/json", {
                    "status": "err",
                    "response": "Scheduled cancel time must be at least 5 seconds in the future.",
                }
            ref_ms = cancel_time_int if cancel_time_int is not None else now_ms
            utc_day = datetime.fromtimestamp(ref_ms / 1000.0, tz=timezone.utc).strftime("%Y-%m-%d")
            count = self._schedule_cancel_counts.get(utc_day, 0)
            if count >= 10:
                return 200, headers, "application/json", {
                    "status": "err",
                    "response": "Exceeded max scheduled cancel triggers per day.",
                }
            self._schedule_cancel_counts[utc_day] = count + 1
            return 200, headers, "application/json", {"status": "ok", "response": {"type": "default"}}

        if action_type == "updateLeverage":
            ok_asset, asset_id = self._parse_optional_int(action.get("asset", 0))
            if not ok_asset or asset_id is None:
                return 422, headers, "text/plain", "Failed to deserialize the JSON body into the target type"
            ok_lev, _ = self._parse_optional_int(action.get("leverage"))
            if not ok_lev:
                return 422, headers, "text/plain", "Failed to deserialize the JSON body into the target type"
            coin = self._asset_id_to_coin.get(asset_id, "")
            is_cross = bool(action.get("isCross", True))
            if coin == "XTEN" and is_cross:
                return 200, headers, "application/json", {
                    "status": "err",
                    "response": "Asset only supports isolated margin.",
                }
            return 200, headers, "application/json", {"status": "ok", "response": {"type": "default"}}

        return 422, headers, "text/plain", "Failed to deserialize the JSON body into the target type"
