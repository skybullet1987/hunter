"""
Strict Offline Isolation & Domain Fixture Harness for `tests/e2e_dominus_suite/`.

Provides:
  - Bootstrap of `REPO_ROOT`, `TESTS_DIR`, `SCRIPTS_DIR`, and `import tests` shims.
  - `no_outbound_network()` + `E2ENetworkIsolatedTestCase`: blocks all non-loopback
    `socket`, `urllib`, `http.client` outbound connections and `ssh`/`scp`/`sftp`
    subprocesses, cleanly restoring originals on exit so sibling suites are unaffected.
  - `mock_websockets_context(ws_obj, target_modules)`: safely patches both
    `sys.modules["websockets"]` and target modules' `.websockets` references.
  - `isolated_dominus_workspace()`: temp workspace redirecting env vars AND
    patching module-level `Path` globals (`audit_losing_trades`,
    `polymarket_live_harvester`, `alpha_124_shadow_daemon`,
    `polymarket_daily_projections`, etc.) so zero live repo state is mutated.
  - Credential-sanitized `build_sanitized_env()` and `run_cli()`.
  - Deterministic factories: `make_mock_executor()`, `make_mock_harvester()`,
    `make_v8_book()`, `make_2leg_cand_dict()`, `write_temp_config()`,
    `init_temp_git_repo()`.
"""

from __future__ import annotations

import contextlib
import copy
import http.client
import importlib
import ipaddress
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
from typing import Any, Dict, Iterator, List, Mapping, Optional, Sequence, Tuple
import unittest
from unittest.mock import patch
import urllib.parse
import urllib.request

REPO_ROOT = Path(__file__).resolve().parents[2]
TESTS_DIR = REPO_ROOT / "tests"
SCRIPTS_DIR = REPO_ROOT / "scripts"

for _p in (str(REPO_ROOT), str(TESTS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.append(str(SCRIPTS_DIR))

import tests  # noqa: F401,E402  # Ensure LibreOffice stdlib shims load


_SENSITIVE_SUBSTRINGS = ("PRIVATE_KEY", "SECRET", "PASSPHRASE", "MNEMONIC")
_EXPLICIT_STRIPPED_KEYS = frozenset({
    "POLY_BUILDER_API_KEY",
    "BUILDER_API_KEY",
    "POLYMARKET_API_KEY",
    "POLYGON_FUNDER_ADDRESS",
    "POLYGON_PROXY_ADDRESS",
    "EXECUTION_LIVE_CONFIRMED",
    "CLOB_API_KEY",
    "CLOB_SECRET",
    "CLOB_PASSPHRASE",
})

_LOOPBACK_HOSTS = frozenset({"127.0.0.1", "::1", "localhost", ""})
_SSH_BINARIES = frozenset({"ssh", "ssh.exe", "scp", "scp.exe", "sftp", "sftp.exe"})


_CACHED_GIT_EXE: Optional[str] = None


def find_git_executable() -> str:
    """Locate git.exe across PATH, standard Windows Git, and Visual Studio Team Explorer (cached)."""
    global _CACHED_GIT_EXE
    if _CACHED_GIT_EXE is not None:
        return _CACHED_GIT_EXE
    w = shutil.which("git")
    if w:
        _CACHED_GIT_EXE = w
        return w
    candidates = [
        Path(r"C:\Program Files\Git\cmd\git.exe"),
        Path(r"C:\Program Files\Git\bin\git.exe"),
        Path(r"C:\Program Files (x86)\Git\cmd\git.exe"),
        Path(r"C:\Users\Anton\AppData\Local\Programs\Git\cmd\git.exe"),
    ]
    for vs_root in (Path(r"C:\Program Files\Microsoft Visual Studio"), Path(r"C:\Program Files (x86)\Microsoft Visual Studio")):
        if vs_root.exists():
            candidates.extend(
                sorted(vs_root.glob("*/*/Common7/IDE/CommonExtensions/Microsoft/TeamFoundation/Team Explorer/Git/cmd/git.exe"))
            )
    for c in candidates:
        if c.is_file():
            _CACHED_GIT_EXE = str(c)
            return _CACHED_GIT_EXE
    _CACHED_GIT_EXE = "git"
    return _CACHED_GIT_EXE


def resolve_python_executable() -> str:
    """Resolve an executable Python binary path (handling LibreOffice directory sys.executable)."""
    candidates: List[Path] = []
    exe = Path(sys.executable)
    if exe.is_file():
        candidates.append(exe)
    elif exe.is_dir():
        candidates.extend([exe / "python.exe", exe.parent / "python.exe", exe / "python"])
    for prefix in (getattr(sys, "prefix", ""), getattr(sys, "base_prefix", "")):
        if prefix:
            p = Path(prefix)
            candidates.extend([p / "python.exe", p / "Scripts" / "python.exe", p / "bin" / "python3", p / "bin" / "python"])
    for cand in candidates:
        if cand.is_file():
            return str(cand)
    lo_py = Path(r"C:\Program Files\LibreOffice\program\python.exe")
    if lo_py.is_file():
        return str(lo_py)
    raise FileNotFoundError(f"Unable to resolve Python executable from sys.executable={sys.executable!r}")


def is_loopback_host(host: Any) -> bool:
    """Return True if host refers strictly to local loopback."""
    if host is None:
        return True
    h = str(host).strip().lower()
    if h.startswith("[") and h.endswith("]"):
        h = h[1:-1]
    if h in _LOOPBACK_HOSTS:
        return True
    try:
        return ipaddress.ip_address(h).is_loopback
    except ValueError:
        return False


def _assert_loopback_address(address: Any, context: str) -> None:
    host = address[0] if isinstance(address, tuple) and len(address) >= 1 else address
    if not is_loopback_host(host):
        raise RuntimeError(f"E2E_NETWORK_BLOCKED: outbound {context} to {address!r} blocked by E2E harness")


def _assert_ssh_command_blocked(cmd: Any) -> None:
    if isinstance(cmd, (list, tuple)) and cmd:
        prog = Path(str(cmd[0])).name.lower()
        if prog in _SSH_BINARIES:
            raise RuntimeError(f"E2E_SSH_BLOCKED: remote command {cmd[0]!r} blocked by E2E harness")
    elif isinstance(cmd, str):
        first = cmd.strip().split(None, 1)[0].lower() if cmd.strip() else ""
        if Path(first).name in _SSH_BINARIES:
            raise RuntimeError(f"E2E_SSH_BLOCKED: remote shell command {first!r} blocked by E2E harness")


@contextlib.contextmanager
def no_outbound_network() -> Iterator[None]:
    """
    Block all non-loopback network connections (socket, urllib, http.client) and
    SSH/SCP/SFTP subprocess launches, restoring originals cleanly on exit.
    """
    orig_connect = socket.socket.connect
    orig_connect_ex = socket.socket.connect_ex
    orig_create_conn = socket.create_connection
    orig_urlopen = urllib.request.urlopen
    orig_http_connect = http.client.HTTPConnection.connect
    orig_https_connect = http.client.HTTPSConnection.connect
    orig_subproc_run = subprocess.run
    orig_subproc_popen = subprocess.Popen

    def guarded_connect(self: socket.socket, address: Any) -> Any:
        if getattr(self, "family", None) in (socket.AF_INET, socket.AF_INET6):
            _assert_loopback_address(address, "socket.connect")
        return orig_connect(self, address)

    def guarded_connect_ex(self: socket.socket, address: Any) -> Any:
        if getattr(self, "family", None) in (socket.AF_INET, socket.AF_INET6):
            _assert_loopback_address(address, "socket.connect_ex")
        return orig_connect_ex(self, address)

    def guarded_create_connection(address: Any, *args: Any, **kwargs: Any) -> Any:
        _assert_loopback_address(address, "socket.create_connection")
        return orig_create_conn(address, *args, **kwargs)

    def guarded_urlopen(url: Any, *args: Any, **kwargs: Any) -> Any:
        raw_url = url.full_url if hasattr(url, "full_url") else str(url)
        parsed = urllib.parse.urlparse(raw_url)
        if parsed.scheme in ("http", "https", "ws", "wss") and not is_loopback_host(parsed.hostname):
            raise RuntimeError(f"E2E_NETWORK_BLOCKED: urllib.request.urlopen({raw_url!r}) blocked by E2E harness")
        return orig_urlopen(url, *args, **kwargs)

    def guarded_http_connect(self: http.client.HTTPConnection) -> Any:
        _assert_loopback_address(getattr(self, "host", ""), "http.client.HTTPConnection.connect")
        return orig_http_connect(self)

    def guarded_https_connect(self: http.client.HTTPSConnection) -> Any:
        _assert_loopback_address(getattr(self, "host", ""), "http.client.HTTPSConnection.connect")
        return orig_https_connect(self)

    def guarded_subproc_run(args: Any, *pargs: Any, **kwargs: Any) -> Any:
        _assert_ssh_command_blocked(args)
        return orig_subproc_run(args, *pargs, **kwargs)

    class GuardedPopen(orig_subproc_popen):  # type: ignore[misc,valid-type]
        def __init__(self, args: Any, *pargs: Any, **kwargs: Any) -> None:
            _assert_ssh_command_blocked(args)
            super().__init__(args, *pargs, **kwargs)

    socket.socket.connect = guarded_connect  # type: ignore[method-assign]
    socket.socket.connect_ex = guarded_connect_ex  # type: ignore[method-assign]
    socket.create_connection = guarded_create_connection  # type: ignore[assignment]
    urllib.request.urlopen = guarded_urlopen  # type: ignore[assignment]
    http.client.HTTPConnection.connect = guarded_http_connect  # type: ignore[method-assign]
    http.client.HTTPSConnection.connect = guarded_https_connect  # type: ignore[method-assign]
    subprocess.run = guarded_subproc_run  # type: ignore[assignment]
    subprocess.Popen = GuardedPopen  # type: ignore[misc,assignment]
    try:
        yield
    finally:
        socket.socket.connect = orig_connect  # type: ignore[method-assign]
        socket.socket.connect_ex = orig_connect_ex  # type: ignore[method-assign]
        socket.create_connection = orig_create_conn  # type: ignore[assignment]
        urllib.request.urlopen = orig_urlopen  # type: ignore[assignment]
        http.client.HTTPConnection.connect = orig_http_connect  # type: ignore[method-assign]
        http.client.HTTPSConnection.connect = orig_https_connect  # type: ignore[method-assign]
        subprocess.run = orig_subproc_run  # type: ignore[assignment]
        subprocess.Popen = orig_subproc_popen  # type: ignore[misc,assignment]


@contextlib.contextmanager
def mock_websockets_context(ws_obj: Any, target_modules: Sequence[Any] = ()) -> Iterator[Any]:
    """Safely patch `sys.modules['websockets']` and target modules, restoring cleanly on exit."""
    had_sys = "websockets" in sys.modules
    prev_sys = sys.modules.get("websockets")
    prev_mods: List[Tuple[Any, bool, Any]] = []
    sys.modules["websockets"] = ws_obj
    for mod in target_modules:
        if mod is None:
            continue
        had_attr = hasattr(mod, "websockets")
        prev_val = getattr(mod, "websockets", None)
        prev_mods.append((mod, had_attr, prev_val))
        setattr(mod, "websockets", ws_obj)
    try:
        yield ws_obj
    finally:
        for mod, had_attr, prev_val in reversed(prev_mods):
            if had_attr:
                setattr(mod, "websockets", prev_val)
            elif hasattr(mod, "websockets"):
                delattr(mod, "websockets")
        if had_sys:
            sys.modules["websockets"] = prev_sys
        else:
            sys.modules.pop("websockets", None)


class E2ENetworkIsolatedTestCase(unittest.TestCase):
    """Base TestCase enforcing `no_outbound_network()` per test with guaranteed teardown."""

    def setUp(self) -> None:
        super().setUp()
        ctx = no_outbound_network()
        ctx.__enter__()
        self.addCleanup(lambda: ctx.__exit__(None, None, None))


def build_sanitized_env(
    env_overrides: Optional[Mapping[str, str]] = None,
    base_env: Optional[Mapping[str, str]] = None,
) -> Dict[str, str]:
    """Build credential-stripped environment for offline CLI subprocess execution."""
    sensitive_keys = set(_EXPLICIT_STRIPPED_KEYS)
    try:
        from src.paa_os.permissions import SENSITIVE_SIGNING_ENV_KEYS
        sensitive_keys.update(str(k).upper() for k in SENSITIVE_SIGNING_ENV_KEYS)
    except Exception:
        pass

    raw = dict(base_env if base_env is not None else os.environ)
    clean: Dict[str, str] = {}
    for k, v in raw.items():
        ku = k.upper()
        if ku in sensitive_keys or any(sub in ku for sub in _SENSITIVE_SUBSTRINGS):
            continue
        clean[k] = v

    clean["PYTHONDONTWRITEBYTECODE"] = "1"
    clean["PYTHONUNBUFFERED"] = "1"
    clean["PAA_SIGNING_DISABLED"] = "1"
    clean["POLYMARKET_ALERTS_SUPPRESS_HTTP"] = "1"
    clean["PM_ENABLE_TLS_KEEPALIVE"] = "0"
    clean["PM_ENABLE_USER_WS"] = "0"
    clean["PYTHONPATH"] = os.pathsep.join([str(REPO_ROOT), str(TESTS_DIR)])
    git_exe = find_git_executable()
    if Path(git_exe).is_file():
        git_dir = str(Path(git_exe).parent)
        cur_path = clean.get("PATH", "")
        if git_dir.lower() not in cur_path.lower():
            clean["PATH"] = f"{git_dir}{os.pathsep}{cur_path}" if cur_path else git_dir
    if env_overrides:
        for k, v in env_overrides.items():
            clean[str(k)] = str(v)
    return clean


def run_cli(
    script_or_args: Sequence[str],
    *,
    cwd: Optional[Path] = None,
    env_overrides: Optional[Mapping[str, str]] = None,
    timeout: float = 20.0,
) -> subprocess.CompletedProcess[str]:
    """Run a local Python CLI script in a sanitized environment (never invokes SSH)."""
    py_exe = resolve_python_executable()
    cmd = [py_exe, *[str(a) for a in script_or_args]]
    env = build_sanitized_env(env_overrides=env_overrides)
    return subprocess.run(
        cmd,
        cwd=str(cwd or REPO_ROOT),
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def load_repo_json(relpath: str) -> Dict[str, Any]:
    return json.loads((REPO_ROOT / relpath).read_text(encoding="utf-8"))


def write_temp_config(
    ws_dir: Path,
    relpath: str = "config/polymarket_strategy_and_risk.json",
    overrides: Optional[Mapping[str, Any]] = None,
) -> Path:
    """Copy a repo JSON config into `ws_dir / relpath` with deep dict overrides."""
    cfg = load_repo_json(relpath)
    if overrides:
        for k, v in overrides.items():
            if isinstance(v, Mapping) and isinstance(cfg.get(k), dict):
                cfg[k].update(v)
            else:
                cfg[k] = copy.deepcopy(v)
    dst = ws_dir / relpath
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    return dst


def import_mod(dotted: str) -> Any:
    return importlib.import_module(dotted)


@contextlib.contextmanager
def isolated_dominus_workspace(
    prefix: str = "dominus_e2e_",
    *,
    patch_modules: Sequence[str] = (
        "audit_losing_trades",
        "src.polymarket_research.polymarket_live_harvester",
        "src.polymarket_research.alpha_124_shadow_daemon",
    ),
) -> Iterator[Path]:
    """
    Create an isolated temp directory and redirect env vars + module-level `Path` globals
    so zero live `data/`, `ops/autonomy/state/`, or `config/` files are mutated.
    """
    with tempfile.TemporaryDirectory(prefix=prefix) as td:
        ws = Path(td)
        pm_dir = ws / "data" / "polymarket"
        for sub in (
            "data/polymarket/paa/approvals",
            "data/shadow_rewards_lab",
            "ops/autonomy/state",
            "config",
            "fast_ticks",
            "telemetry",
            "tmp",
        ):
            (ws / sub).mkdir(parents=True, exist_ok=True)

        env_patch = {
            "HOME": str(ws),
            "USERPROFILE": str(ws),
            "TMP": str(ws / "tmp"),
            "TEMP": str(ws / "tmp"),
            "DOMINUS_REPO_DIR": str(ws),
            "POLYMARKET_LEDGER_PATH": str(pm_dir / "live_order_ledger.jsonl"),
            "POLYMARKET_RESERVATIONS_PATH": str(pm_dir / "capital_reservations.json"),
            "POLYMARKET_ALERTS_FILE": str(pm_dir / "alerts.jsonl"),
            "POLYMARKET_ALERTS_SUPPRESS_HTTP": "1",
            "PM_FAST_TICK_DIR": str(ws / "fast_ticks"),
            "PM_TELEMETRY_DIR": str(ws / "telemetry"),
            "PM_SHADOW_TRACKER_FILE": str(pm_dir / "shadow_tracker.json"),
            "POLYMARKET_IPC_SOCKET_NAME": str(ws / "tmp" / "pm_ipc.sock"),
            "POLYMARKET_D1_IPC_SOCKET_NAME": str(ws / "tmp" / "pm_d1_ipc.sock"),
            "PAA_SIGNING_DISABLED": "1",
        }
        git_exe = find_git_executable()
        if Path(git_exe).is_file():
            git_dir = str(Path(git_exe).parent)
            cur_path = os.environ.get("PATH", "")
            if git_dir.lower() not in cur_path.lower():
                env_patch["PATH"] = f"{git_dir}{os.pathsep}{cur_path}" if cur_path else git_dir

        with contextlib.ExitStack() as stack:
            stack.enter_context(patch.dict(os.environ, env_patch, clear=False))
            for mod_name in patch_modules:
                try:
                    mod = importlib.import_module(mod_name)
                except Exception:
                    continue
                if mod_name == "audit_losing_trades":
                    for attr, target in (
                        ("DATA_DIR", pm_dir),
                        ("AUDIT_STATE_FILE", pm_dir / "forensic_audit_state.json"),
                        ("AUDIT_LOCK_FILE", pm_dir / "forensic_audit_state.lock"),
                        ("AUDIT_LEDGER_FILE", pm_dir / "forensic_audit_ledger.jsonl"),
                        ("WFO_HYPOTHESIS_QUEUE_FILE", pm_dir / "wfo_hypothesis_queue.jsonl"),
                    ):
                        if hasattr(mod, attr):
                            stack.enter_context(patch.object(mod, attr, target))
                elif mod_name == "src.polymarket_research.polymarket_live_harvester":
                    for attr, target in (
                        ("PIPELINE_ROOT", ws),
                        ("DATA_DIR", pm_dir),
                        ("STATE_FILE", pm_dir / "live_harvester_state.json"),
                        ("PID_FILE", pm_dir / "harvester.pid"),
                        ("TRIGGER_FILE", pm_dir / "live_shock_triggers.jsonl"),
                        ("SHOCK_FILE", pm_dir / "shock_responses.jsonl"),
                        ("D1_LIVE_CANDIDATES_FILE", pm_dir / "d1_live_box_candidates.jsonl"),
                        ("SHADOW_PHASE3_4_FILE", pm_dir / "shadow_phase3_4_tracker.jsonl"),
                        ("RESOLUTIONS_FILE", pm_dir / "finalized_market_resolutions.jsonl"),
                        ("COUNTERFACTUAL_CANDIDATES_FILE", pm_dir / "counterfactual_candidates.jsonl"),
                        ("_ensure_file_logging", lambda *a, **kw: None),
                    ):
                        if hasattr(mod, attr):
                            stack.enter_context(patch.object(mod, attr, target))
                elif mod_name == "src.polymarket_research.alpha_124_shadow_daemon":
                    for attr, target in (
                        ("DATA_DIR", pm_dir),
                        ("STATE_FILE", pm_dir / "alpha124_shadow_state.json"),
                        ("LOG_FILE", pm_dir / "alpha124_shadow.log"),
                        ("OPPS_FILE", pm_dir / "alpha124_shadow_opps.jsonl"),
                        ("LIVE_ALPHA124_STATE_MIRROR_FILE", pm_dir / "alpha124_shadow_state_mirror.json"),
                        ("D1_LIVE_CANDIDATES_FILE", pm_dir / "d1_live_box_candidates.jsonl"),
                    ):
                        if hasattr(mod, attr):
                            stack.enter_context(patch.object(mod, attr, target))
                elif mod_name == "scripts.polymarket_daily_projections":
                    for attr, target in (
                        ("LIVE_STATE_FILE", pm_dir / "live_harvester_state.json"),
                        ("ALPHA124_STATE_FILE", pm_dir / "alpha124_shadow_state.json"),
                        ("EXP316_STATE_FILE", pm_dir / "exp316_shadow_state.json"),
                        ("SOL_SHADOW_FILE", pm_dir / "sol_shadow.json"),
                        ("XRP_SHADOW_FILE", pm_dir / "xrp_shadow.json"),
                        ("PHASE34_TRACKER_FILE", pm_dir / "phase34_tracker.json"),
                    ):
                        if hasattr(mod, attr):
                            stack.enter_context(patch.object(mod, attr, target))
            yield ws


def make_v8_book(
    token_id: str,
    *,
    asks: Sequence[Tuple[float, float]] = (),
    bids: Sequence[Tuple[float, float]] = (),
    tick_size: float = 0.01,
    min_order_size: float = 5.0,
) -> Any:
    v8 = import_mod("src.polymarket_research.v8_profit_maximization_engines")
    asks_t = tuple(sorted(((float(p), float(s)) for p, s in asks), key=lambda x: x[0]))
    bids_t = tuple(sorted(((float(p), float(s)) for p, s in bids), key=lambda x: x[0], reverse=True))
    return v8.V8NormalizedBook(
        token_id=str(token_id),
        bids=bids_t,
        asks=asks_t,
        tick_size=tick_size,
        min_order_size=min_order_size,
    )


def make_mock_executor(
    ws_dir: Path,
    *,
    dry_run: bool = True,
    client: Any = None,
    open_orders: Optional[List[Dict[str, Any]]] = None,
) -> Any:
    ex_mod = import_mod("src.polymarket_research.polymarket_live_executor")
    orders_fixture = list(open_orders) if open_orders is not None else []

    class _OfflineClobExecutor(ex_mod.PolymarketLiveExecutor):
        def get_open_orders(self, *, strict: bool = False):  # noqa: ARG002
            if open_orders is None and getattr(self, "_return_none_orders", False):
                return None
            return list(self._fixture_orders)

        def get_token_tick_size(self, token_id: str, price_hint: Optional[float] = None):  # noqa: ARG002
            return float(self._tick_size_cache.get(str(token_id), 0.01))

        def get_collateral_balance(self) -> float:
            return float(getattr(self, "_mock_collateral_usd", 205.53))

        def invalidate_collateral_cache(self) -> None:
            return None

    ex = _OfflineClobExecutor.__new__(_OfflineClobExecutor)
    ex.dry_run = dry_run
    ex.is_authenticated = not dry_run
    ex.auth_mode = "DRY_RUN" if dry_run else "AUTHENTICATED_L2"
    ex.signature_type = 3
    ex.funder_address = "0x013A2474454fBd8738cff6a7f204eF1bc377F4e9"
    ex._strategy_config_path = ws_dir / "config" / "polymarket_strategy_and_risk.json"
    ex._relayer_quota_state_path = ws_dir / "data" / "polymarket" / "relayer_v2_quota_state.json"
    ex._purged_ghost_orders_file = ws_dir / "data" / "polymarket" / "purged_clob_ghost_orders.json"
    ex.ledger_path = ws_dir / "data" / "polymarket" / "live_order_ledger.jsonl"
    ex.ledger_path.parent.mkdir(parents=True, exist_ok=True)
    ex._fixture_orders = orders_fixture
    ex._return_none_orders = False
    ex._mock_collateral_usd = 205.53
    ex._tick_size_cache = {}
    ex._neg_risk_cache = {}
    ex._fee_cache = {}
    ex._clob_400_tick_until = {}
    ex._enforced_tick_override_until = {}
    ex._boundary_tick_recheck_ts = {}
    ex._authoritative_clob_tick_ts = {}
    ex._presigned_maker_repeg_cache = {}
    ex._presigned_maker_repeg_inflight = set()
    ex._presigned_maker_repeg_lock = threading.Lock()
    ex._async_client = None
    ex._async_client_loop = None
    ex._hot_order_async_client = None
    ex._hot_order_async_client_loop = None
    ex.last_heartbeat_id = ""
    ex.heartbeat_failures = 0
    ex.reservation_records = {}
    ex.unwind_calls: List[Dict[str, Any]] = []
    ex.cancelled_orders: List[str] = []

    def _record_unwind(token_id: str, size: float, side: str = "SELL", min_price: float = 0.01, **kw: Any) -> Dict[str, Any]:
        ex.unwind_calls.append({"token_id": token_id, "size": size, "side": side, "min_price": min_price, **kw})
        return {"success": True, "matched_size": float(size), "taking_amount": float(size) * float(min_price), "fee_usd": 0.0}

    def _record_cancel(order_id: str) -> Dict[str, Any]:
        ex.cancelled_orders.append(str(order_id))
        return {"canceled": [str(order_id)], "is_canceled": True, "matched": 0.0}

    ex.execute_unwind_order = _record_unwind
    ex.cancel_order = _record_cancel
    ex.cancel_all_orders = lambda: {"canceled": []}
    ex.merge_complete_set_positions = lambda *a, **kw: {"success": True, "merged": True}
    ex.get_order_status = lambda *a, **kw: {"status": "LIVE", "size_matched": 0.0}
    ex.get_order_fill_summary = lambda *a, **kw: (0.0, 0.0, 0.0, "LIVE")
    ex.ping_clob_keepalive = lambda: True

    if client is not None:
        ex.client = client
    else:
        ex.client = SimpleNamespace(
            host="https://clob.polymarket.com",
            _ClobClient__tick_sizes={},
            _ClobClient__neg_risk={},
            _ClobClient__fee_rates={},
            _ClobClient__fee_infos={},
            _ClobClient__cached_version=None,
            _ClobClient__token_condition_map={},
            _fast_v2_signer=object(),
            get_balance_allowance=lambda *a, **kw: {"balance": "0"},
        )
    return ex


def make_mock_harvester(
    ws_dir: Path,
    *,
    nav_usd: float = 205.53,
    dry_run: bool = False,
    open_orders: Optional[List[Dict[str, Any]]] = None,
    active_positions: Optional[Dict[str, Dict[str, Any]]] = None,
    closed_positions: Optional[List[Dict[str, Any]]] = None,
    pending_entry_intents: Optional[Dict[str, Dict[str, Any]]] = None,
    rb_cfg: Optional[Mapping[str, Any]] = None,
    enforce_standing_r0_mandate: bool = True,
) -> Any:
    hv_mod = import_mod("src.polymarket_research.polymarket_live_harvester")
    ws_mod = import_mod("src.polymarket_research.polymarket_ws_streams")
    ex = make_mock_executor(ws_dir, dry_run=dry_run, open_orders=open_orders)
    ex._mock_collateral_usd = nav_usd

    pm_dir = ws_dir / "data" / "polymarket"
    pm_dir.mkdir(parents=True, exist_ok=True)
    rb_default = {
        "strict_pure_riskless_mode": True,
        "enable_pre_split_overround_gun": False,
        "enable_auto_wrap_legacy_usdce_to_pusd": False,
        "enable_v8_lp_2a_cover_floor_complete_set": False,
        "v8_lp_2a_allow_managed_loss_quoter": False,
        "enable_s2_twap_lock_live": False,
        "enable_mode_4b_maker_fok_canary": False,
    }
    if rb_cfg:
        rb_default.update(dict(rb_cfg))

    h = hv_mod.PolymarketLiveHarvester.__new__(hv_mod.PolymarketLiveHarvester)
    h.dry_run = dry_run
    h.running = False
    h.enforce_standing_r0_mandate = enforce_standing_r0_mandate
    h._riskless_boxes_cfg = dict(rb_default)
    h.governance_snapshot = {
        "directional": {"riskless_only_mode": True},
        "riskless_boxes": dict(rb_default),
    }
    h.state_path = pm_dir / "live_harvester_state.json"
    h._clob_open_orders_cache_path = pm_dir / "dominus_clob_open_orders_cache.json"
    h._last_clob_open_orders_cache_write_ts = 0.0
    h._last_usdce_wrap_check_ts = time.time()
    h._last_redemption_poll = time.time()
    h._v8_lp_2a_candidates_path = pm_dir / "v8_lp_cover_floor_candidates.json"
    h._lp2a_ws_candidates_path = pm_dir / "v8_lp_cover_floor_candidates.json"
    h.lp_2a_candidates_path = pm_dir / "v8_lp_cover_floor_candidates.json"
    h.dormant_fast_rescan_path = pm_dir / "dormant_fast_rescan_tokens.json"
    h.alpha124_ws_watch_path = pm_dir / "alpha124_ws_watch_tokens.json"
    h._v8_clob_rewards_index_path = pm_dir / "clob_rewards_market_index.json"
    h._strategy_config_path = ws_dir / "config" / "polymarket_strategy_and_risk.json"
    h._d1_live_candidates_path = pm_dir / "d1_live_box_candidates.jsonl"
    h._d1_live_candidates_offset = 0
    h.ticket_notional = 5.0
    h.max_concurrent_positions = 4
    h._is_riskless_only_mode = lambda: True
    h._shutdown_requested = False
    h.load_state = lambda *a, **kw: None
    h.reconcile_with_exchange = lambda *a, **kw: None
    h.monitor_recorder_staleness = lambda *a, **kw: None
    h._scan_shm_c1_pairs = lambda *a, **kw: 0
    h._launch_v8_ws_flash_overround_bg = lambda *a, **kw: None
    h._preempt_resting_maker_anchors = lambda *a, **kw: None
    h._recover_pending_intent = lambda *a, **kw: None
    h.executor = ex
    h._pos_market_ws = ws_mod.PolymarketShardedClobMarketWsTracker(num_shards=6)
    h.active_positions = dict(active_positions or {})
    h.closed_positions = list(closed_positions or [])
    h.last_res_file_pos = 0
    h.pending_entry_intents = dict(pending_entry_intents or {})
    h._active_maker_orders = {}
    h._inflight_maker_box_keys = set()
    h._inflight_maker_box_types = set()
    h._inflight_s2_maker_tasks = {}
    h._inflight_d1_box_keys = set()
    h._inflight_d1_markets = set()
    h._d1_slot_lock = threading.RLock()
    h._prepost_sll_reserved_usd = {}
    h._prepost_sll_markets = {}
    h._prepost_sll_events = {}
    h._prepost_r1_reserved_usd = {}
    h._clinched_ws_watchlist = {}
    h._c1_ws_pairs_by_token = {}
    h._recent_candidate_ws_tokens = {}
    h._seen_d1_emit_ids = {}
    h._seen_d1_emit_ids_fifo = None
    h._seen_d1_box_keys = set()
    h._d1_retry_cooldown_until = {}
    h._seen_shock_order = {}
    h.closed_trades_history = []
    h._ft_live_funnel = {
        "candidates_received": 0,
        "ft_bridge_received": 0,
        "clinch_watchlist_registered": 0,
        "taker_evaluated": 0,
        "taker_executed": 0,
        "maker_spawned": 0,
        "maker_posted": 0,
        "maker_filled": 0,
        "rejected_total": 0,
        "by_sleeve": {},
        "reject_reasons": {},
        "recent_candidates": [],
    }
    h._last_ft_funnel_save_ts = time.time()
    h._last_known_collateral = nav_usd
    h.live_bankroll = nav_usd
    h.total_account_equity = nav_usd
    h.reconciled_nav_usd = nav_usd
    h.max_exposure = round(nav_usd * 0.96, 2)
    h.hard_ruin_floor = 42.0
    h.riskless_hard_ruin_floor = 30.0
    h.equity_tier = "HYPER_GROWTH" if nav_usd < 250.0 else "SCALE"
    h.current_equity_tier = h.equity_tier
    h._is_v5_unleashed_active = lambda *a, **kw: True
    h._startup_reconciled = True
    h.risk_halt = False
    h.reconciliation_required = False
    h.global_halt_reasons = []
    h.risk_config = dict(hv_mod.RISK_CONFIG)
    h._triggers_scanned_count = 0
    h.pre_split_inventory_state = {}
    h.risk_controller = SimpleNamespace(
        is_riskless_box_halted=lambda: False,
        is_halted=lambda: False,
        halted=False,
        halt_reason="",
        daily_realized_loss=0.0,
        get_state=lambda: {"halted": False, "daily_realized_loss": 0.0},
        check_global_risk_limits=lambda: (True, ""),
    )
    h._global_halt_reasons = lambda: []
    h._refresh_global_halt = lambda *a, **kw: None
    h._reconciling_market_ids = lambda: set()
    h._live_sleeve_graduation_stats = lambda sl: (0, 0, 0, 0.0)
    h.poll_onchain_redemptions = lambda *a, **kw: 0
    h.save_state = lambda *a, **kw: None
    h._desired_market_ws_tokens = lambda *a, **kw: []
    h._load_v8_lp2a_ws_candidate_tokens = lambda *a, **kw: []
    h._drain_and_handle_lifecycle_events = lambda *a, **kw: False
    h._rebuild_active_recycle_tok_map = lambda *a, **kw: None
    h._prewarm_active_market_tokens = lambda *a, **kw: None

    async def _noop_async(*a: Any, **kw: Any) -> None:
        return None

    h._apply_governance_hot_reload = _noop_async
    h._maybe_run_periodic_memory_maintenance = _noop_async
    h._async_refresh_collateral = _noop_async
    h._maybe_merge_live_complete_sets = _noop_async
    h._try_atomic_box_overround_unwind = _noop_async
    h._step_v8_lp_2b_and_2a_supervision = lambda *a, **kw: None
    h._pre_split_gun = SimpleNamespace(tick=_noop_async)
    return h


async def run_harvester_bounded(
    hv: Any,
    *,
    duration_sec: float = 0.95,
    hb_interval_sec: float = 0.20,
) -> None:
    """Run real `hv.run()` bounded by `_shutdown_requested = True` after `duration_sec`."""
    import asyncio as _asyncio

    hv.executor.client._mock_children = True
    hv._shutdown_requested = False
    hv._last_pre_halt_gov_chk = time.time()
    hv._last_clob_keepalive = time.time()
    hv._last_collat_poll = time.time()
    hv._last_stale_check = time.time()
    hv._last_shm_c1_scan = time.time()

    async def _bounded_consumer(*a: Any, **kw: Any) -> None:
        while not hv._shutdown_requested:
            await _asyncio.sleep(0.05)

    hv._fast_trigger_consumer_loop = _bounded_consumer
    hv._fast_d1_consumer_loop = _bounded_consumer

    orig_start_hb = hv.executor.start_async_clob_heartbeat_task

    def _scaled_start_hb(interval_sec: float = 3.0, **kw: Any) -> Any:  # noqa: ARG001
        return orig_start_hb(hb_interval_sec, **kw)

    async def _stop_after_delay() -> None:
        await _asyncio.sleep(duration_sec)
        hv._shutdown_requested = True

    with patch.object(hv.executor, "start_async_clob_heartbeat_task", side_effect=_scaled_start_hb):
        await _asyncio.wait_for(
            _asyncio.gather(hv.run(), _stop_after_delay()),
            timeout=max(3.5, duration_sec + 2.5),
        )


def make_2leg_cand_dict(
    *,
    sleeve_source: str,
    box_type: str = "DOMINANCE",
    box_cost_net: float = 0.96,
    leg_count: int = 2,
    market_id_a: str = "810001",
    market_id_b: str = "810002",
    condition_id_a: str = "0xca_810001",
    condition_id_b: str = "0xcb_810002",
    token_a: str = "1" * 24,
    token_b: str = "2" * 24,
    rule_verified: bool = True,
    min_state_net_payoff_usd: float = 0.25,
    opportunity_class: str = "CLASS_B",
    p_model: float = 1.0,
    fee_rate_a: float = 0.0,
    fee_rate_b: float = 0.0,
    expiry_ts: Optional[float] = None,
    extra: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    now_s = time.time()
    cand: Dict[str, Any] = {
        "trade_id": f"e2e_{sleeve_source.lower()}_{market_id_a}",
        "sleeve_source": sleeve_source,
        "sleeve": sleeve_source,
        "box_type": box_type,
        "asset": "BTC",
        "opportunity_class": opportunity_class,
        "rule_verified": rule_verified,
        "min_state_net_payoff_usd": min_state_net_payoff_usd,
        "box_cost_net": box_cost_net,
        "box_cost_gross": round(box_cost_net - 0.01, 4),
        "net_edge_per_share": round(1.0 - box_cost_net, 4),
        "leg_count": leg_count,
        "num_legs": leg_count,
        "market_id": market_id_a,
        "leg_a_market_id": market_id_a,
        "leg_b_market_id": market_id_b,
        "leg_a_condition_id": condition_id_a,
        "leg_b_condition_id": condition_id_b,
        "leg_a_token_id": token_a,
        "leg_b_token_id": token_b,
        "token_id": token_a,
        "opp_token_id": token_b,
        "leg_a_tick_size": 0.01,
        "leg_b_tick_size": 0.01,
        "leg_a_fee_rate": fee_rate_a,
        "leg_b_fee_rate": fee_rate_b,
        "leg_a_limit_price": round(box_cost_net * 0.5, 3),
        "leg_b_limit_price": round(box_cost_net * 0.5, 3),
        "p_model": p_model,
        "ts_unix": now_s,
        "expiry_ts": expiry_ts if expiry_ts is not None else now_s + 1800.0,
        "legs": [
            {"market_id": market_id_a, "token_id": token_a, "side": "BUY", "price": round(box_cost_net * 0.5, 3)},
            {"market_id": market_id_b, "token_id": token_b, "side": "BUY", "price": round(box_cost_net * 0.5, 3)},
        ][: max(1, leg_count)],
    }
    if leg_count >= 3:
        for idx in range(2, leg_count):
            cand["legs"].append(
                {"market_id": f"81009{idx}", "token_id": f"{idx+3}" * 24, "side": "BUY", "price": 0.25}
            )
    if extra:
        cand.update(extra)
    return cand


def init_temp_git_repo(repo_dir: Path, initial_files: Optional[Mapping[str, str]] = None) -> Path:
    """Initialize a fast, self-contained local git repo inside `repo_dir` for PAA worktree/deployer tests."""
    repo_dir.mkdir(parents=True, exist_ok=True)
    (repo_dir / "src").mkdir(parents=True, exist_ok=True)
    (repo_dir / "src" / "__init__.py").write_text("", encoding="utf-8", newline="\n")
    (repo_dir / "config").mkdir(parents=True, exist_ok=True)
    (repo_dir / "data" / "polymarket" / "paa" / "approvals").mkdir(parents=True, exist_ok=True)
    (repo_dir / "config" / "polymarket_strategy_and_risk.json").write_text(
        (REPO_ROOT / "config" / "polymarket_strategy_and_risk.json").read_text(encoding="utf-8"),
        encoding="utf-8",
        newline="\n",
    )
    (repo_dir / "config" / "polymarket_risk_config.json").write_text(
        (REPO_ROOT / "config" / "polymarket_risk_config.json").read_text(encoding="utf-8"),
        encoding="utf-8",
        newline="\n",
    )
    (repo_dir / "config" / "paa_autonomy_config.json").write_text(
        (REPO_ROOT / "config" / "paa_autonomy_config.json").read_text(encoding="utf-8"),
        encoding="utf-8",
        newline="\n",
    )
    if initial_files:
        for rel, content in initial_files.items():
            fp = repo_dir / rel
            fp.parent.mkdir(parents=True, exist_ok=True)
            fp.write_text(content, encoding="utf-8", newline="\n")
    git_exe = find_git_executable()
    env = build_sanitized_env()
    subprocess.run([git_exe, "init"], cwd=str(repo_dir), env=env, check=True, capture_output=True, text=True)
    subprocess.run([git_exe, "add", "-A"], cwd=str(repo_dir), env=env, check=True, capture_output=True, text=True)
    subprocess.run(
        [git_exe, "-c", "user.name=E2E", "-c", "user.email=e2e@dominus.local", "commit", "-m", "initial"],
        cwd=str(repo_dir),
        env=env,
        check=True,
        capture_output=True,
        text=True,
    )
    return repo_dir
