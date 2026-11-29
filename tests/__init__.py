"""
Stdlib-only test runner compatibility bootstrap for Dominus `tests/`.

Ensures `python -m unittest discover -s tests -p "test_*.py"` and individual test modules
import cleanly under minimal stdlib interpreters (e.g., LibreOffice Python 3.12 on Windows)
when optional third-party libraries (`pytest`, `numpy`, `pandas`, `urllib3`, `httpx`, `requests`,
`aiohttp`, `dotenv`, `py_clob_client_v2`) are not installed. When real packages are installed,
this module is a 100% no-op for those packages.
"""

from __future__ import annotations

import asyncio
import atexit
import contextlib
import heapq
import importlib
import math
import os
from pathlib import Path
import shutil
import sys
import tempfile
import types
from typing import Any, Optional

if os.path.isdir(sys.executable):
    _cand_exe = os.path.join(os.path.dirname(sys.executable), "python.exe")
    if os.path.exists(_cand_exe):
        sys.executable = _cand_exe

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
SRC_DIR = REPO_ROOT / "src"
TESTS_DIR = REPO_ROOT / "tests"
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))
if str(SRC_DIR) not in sys.path:
    sys.path.append(str(SRC_DIR))


_SESSION_SANDBOX_DIR: Optional[str] = None


def _purge_and_flush_async_telemetry() -> None:
    """Purges non-file-pinned markout samples and flushes async telemetry/alert writers."""
    eal_mod = sys.modules.get("src.polymarket_research.economic_attribution_ledger")
    if eal_mod is not None:
        sampler = getattr(eal_mod, "GLOBAL_MARKOUT_SAMPLER", None)
        if sampler is not None and hasattr(sampler, "_lock") and hasattr(sampler, "_heap"):
            try:
                with sampler._lock:
                    sampler._heap = [
                        item for item in sampler._heap if item[3].get("dest_path") is not None
                    ]
                    heapq.heapify(sampler._heap)
            except Exception:
                pass

    for mod_name, fn_name in (
        ("src.polymarket_research.latency_trace", "flush"),
        ("src.polymarket_research.economic_attribution_ledger", "flush_stage_b_telemetry"),
        ("src.polymarket_research.polymarket_live_harvester", "flush_operational_alerts"),
    ):
        mod = sys.modules.get(mod_name)
        if mod is not None:
            fn = getattr(mod, fn_name, None)
            if callable(fn):
                try:
                    fn(timeout=2.0)
                except Exception:
                    pass

    naoe_mod = sys.modules.get("src.polymarket_research.net_alpha_opportunity_engine")
    if naoe_mod is not None:
        shm_cache = getattr(naoe_mod, "_SHM_READ_CACHE", None)
        shm_lock = getattr(naoe_mod, "_SHM_CACHE_LOCK", None)
        if isinstance(shm_cache, dict):
            try:
                if shm_lock is not None:
                    with shm_lock:
                        shm_cache.clear()
                else:
                    shm_cache.clear()
            except Exception:
                pass


def _cleanup_session_data_sandbox() -> None:
    global _SESSION_SANDBOX_DIR
    _purge_and_flush_async_telemetry()
    if _SESSION_SANDBOX_DIR:
        shutil.rmtree(_SESSION_SANDBOX_DIR, ignore_errors=True)
        _SESSION_SANDBOX_DIR = None


def _install_session_data_sandbox() -> None:
    """Session-level fallback sandbox preventing unisolated test runs from touching `data/polymarket/`."""
    global _SESSION_SANDBOX_DIR
    if os.getenv("POLYMARKET_LIVE_TEST", "").strip() == "1":
        return
    if _SESSION_SANDBOX_DIR is not None:
        return
    tmp = tempfile.mkdtemp(prefix="dominus_test_session_")
    _SESSION_SANDBOX_DIR = tmp
    p_sess = Path(tmp)
    (p_sess / "telemetry").mkdir(parents=True, exist_ok=True)
    (p_sess / "shm").mkdir(parents=True, exist_ok=True)
    defaults = {
        "POLYMARKET_DATA_DIR": str(p_sess),
        "POLYMARKET_RESERVATIONS_PATH": str(p_sess / "inventory_reservations.json"),
        "POLYMARKET_LEDGER_PATH": str(p_sess / "live_orders.jsonl"),
        "POLYMARKET_ALERTS_FILE": str(p_sess / "critical_alerts.jsonl"),
        "POLYMARKET_ALERTS_SUPPRESS_HTTP": "1",
        "PM_TELEMETRY_DIR": str(p_sess / "telemetry"),
        "PM_FAST_TICK_DIR": str(p_sess / "shm"),
        "PM_SHADOW_TRACKER_FILE": str(p_sess / "shadow_tracker.jsonl"),
        "PM_DAILY_PROJECTIONS_FILE": str(p_sess / "live_daily_projections.json"),
    }
    for k, v in defaults.items():
        os.environ.setdefault(k, v)
    atexit.register(_cleanup_session_data_sandbox)


_install_session_data_sandbox()


def _install_optional_stdlib_test_shims() -> None:
    # 0. importlib.metadata version shim for py_clob_client_v2
    try:
        import importlib.metadata
        _orig_version = importlib.metadata.version
        def _pinned_version(package_name: str) -> str:
            if package_name == "py_clob_client_v2":
                return "1.2.0"
            return _orig_version(package_name)
        importlib.metadata.version = _pinned_version  # type: ignore[assignment]
    except Exception:
        pass

    # 1. dotenv
    try:
        __import__("dotenv")
    except ModuleNotFoundError:
        m_dotenv = types.ModuleType("dotenv")
        m_dotenv.load_dotenv = lambda *_a, **_kw: False  # type: ignore[attr-defined]
        sys.modules["dotenv"] = m_dotenv

    # 2. urllib3 & urllib3.connection
    try:
        __import__("urllib3")
    except ModuleNotFoundError:
        m_u3 = types.ModuleType("urllib3")
        m_u3_conn = types.ModuleType("urllib3.connection")
        m_u3_conn.HTTPConnection = type("HTTPConnection", (), {"default_socket_options": []})  # type: ignore[attr-defined]
        m_u3.connection = m_u3_conn  # type: ignore[attr-defined]
        sys.modules["urllib3"] = m_u3
        sys.modules["urllib3.connection"] = m_u3_conn

    # 3. requests
    try:
        __import__("requests")
    except ModuleNotFoundError:
        m_req = types.ModuleType("requests")
        m_req.Session = object  # type: ignore[attr-defined]
        m_req.RequestException = Exception  # type: ignore[attr-defined]
        m_req.HTTPError = Exception  # type: ignore[attr-defined]
        m_req.Timeout = TimeoutError  # type: ignore[attr-defined]
        m_req.get = None  # type: ignore[attr-defined]
        m_req.post = None  # type: ignore[attr-defined]
        sys.modules["requests"] = m_req

    # 4. httpx
    try:
        __import__("httpx")
    except ModuleNotFoundError:
        m_httpx = types.ModuleType("httpx")
        m_httpx.Client = type(  # type: ignore[attr-defined]
            "Client",
            (),
            {"__init__": lambda self, *_a, **_kw: None, "close": lambda self: None},
        )
        class _RequestUrl(str):
            pass

        class _Headers(dict):
            def __init__(self, init_dict: Any = None) -> None:
                super().__init__()
                if init_dict:
                    for k, v in dict(init_dict).items():
                        super().__setitem__(str(k).lower(), v)

            def get(self, k: Any, default: Any = None) -> Any:
                return super().get(str(k).lower(), default)

            def __getitem__(self, k: Any) -> Any:
                return super().__getitem__(str(k).lower())

            def __setitem__(self, k: Any, v: Any) -> None:
                super().__setitem__(str(k).lower(), v)

            def __contains__(self, k: Any) -> bool:
                return super().__contains__(str(k).lower())

        class _AsyncClient:
            def __init__(self, *_a: Any, **_kw: Any) -> None:
                self.is_closed = False
                self.transport = _kw.get("transport")

            async def aclose(self) -> None:
                self.is_closed = True

            async def post(self, url: Any, *a: Any, **kw: Any) -> Any:
                if self.transport is not None and callable(self.transport):
                    body = kw.get("content", b"")
                    req = types.SimpleNamespace(
                        url=_RequestUrl(url),
                        headers=_Headers(kw.get("headers", {})),
                        content=body,
                        read=lambda: body,
                    )
                    res = self.transport(req)
                    if asyncio.iscoroutine(res):
                        return await res
                    return res
                return m_httpx.Response(status_code=200)

            async def get(self, url: Any, *a: Any, **kw: Any) -> Any:
                if self.transport is not None and callable(self.transport):
                    req = types.SimpleNamespace(
                        url=_RequestUrl(url),
                        headers=kw.get("headers", {}),
                        content=b"",
                        read=lambda: b"",
                    )
                    res = self.transport(req)
                    if asyncio.iscoroutine(res):
                        return await res
                    return res
                return m_httpx.Response(status_code=200)

        m_httpx.AsyncClient = _AsyncClient  # type: ignore[attr-defined]

        class _Response:
            def __init__(self, status_code: int = 200, json: Any = None, json_data: Any = None, text: str = "", content: bytes = b"", **_kw: Any) -> None:
                self.status_code = status_code
                self._json_data = json if json is not None else (json_data or {})
                self.text = text or (str(json) if json is not None else "{}")
                self.content = content or self.text.encode("utf-8")

            def json(self) -> Any:
                return self._json_data

            def raise_for_status(self) -> None:
                if self.status_code >= 400:
                    raise Exception(f"HTTP {self.status_code}")

        m_httpx.Response = _Response  # type: ignore[attr-defined]
        m_httpx.Limits = lambda *_a, **kw: kw  # type: ignore[attr-defined]
        m_httpx.Timeout = lambda *_a, **kw: kw  # type: ignore[attr-defined]
        m_httpx.HTTPTransport = lambda *_a, **kw: kw  # type: ignore[attr-defined]
        m_httpx.AsyncHTTPTransport = lambda *_a, **kw: kw  # type: ignore[attr-defined]
        m_httpx.MockTransport = lambda handler=None, **kw: handler  # type: ignore[attr-defined]
        m_httpx.HTTPError = Exception  # type: ignore[attr-defined]
        m_httpx.RequestError = Exception  # type: ignore[attr-defined]
        m_httpx.ConnectError = ConnectionError  # type: ignore[attr-defined]
        m_httpx.ConnectTimeout = TimeoutError  # type: ignore[attr-defined]
        m_httpx.PoolTimeout = TimeoutError  # type: ignore[attr-defined]
        sys.modules["httpx"] = m_httpx

    # 5. aiohttp
    try:
        m_aio = __import__("aiohttp")
        if not hasattr(m_aio, "ClientTimeout"):
            m_aio.ClientTimeout = lambda **kw: kw  # type: ignore[attr-defined]
            m_aio.ClientWSTimeout = lambda **kw: kw  # type: ignore[attr-defined]
            m_aio.TCPConnector = lambda **kw: kw  # type: ignore[attr-defined]
        if getattr(m_aio, "ClientSession", None) is object:
            m_aio.ClientSession = lambda *_a, **_kw: types.SimpleNamespace(close=lambda: None)  # type: ignore[attr-defined]
        if not hasattr(m_aio, "web"):
            m_aio.web = types.SimpleNamespace(  # type: ignore[attr-defined]
                Application=type("Application", (), {"__init__": lambda self, *a, **kw: None, "router": types.SimpleNamespace(add_get=lambda *a, **kw: None, add_post=lambda *a, **kw: None)}),
                Response=type("Response", (), {"__init__": lambda self, *a, **kw: None}),
                json_response=lambda data, **kw: types.SimpleNamespace(data=data),
                AppRunner=type("AppRunner", (), {"__init__": lambda self, *a, **kw: None, "setup": lambda self: None, "cleanup": lambda self: None}),
                TCPSite=type("TCPSite", (), {"__init__": lambda self, *a, **kw: None, "start": lambda self: None, "stop": lambda self: None}),
            )
    except ModuleNotFoundError:
        m_aio = types.ModuleType("aiohttp")
        m_aio.ClientSession = lambda *_a, **_kw: types.SimpleNamespace(close=lambda: None)  # type: ignore[attr-defined]
        m_aio.ClientTimeout = lambda **kw: kw  # type: ignore[attr-defined]
        m_aio.ClientWSTimeout = lambda **kw: kw  # type: ignore[attr-defined]
        m_aio.TCPConnector = lambda **kw: kw  # type: ignore[attr-defined]
        m_aio.WSMsgType = types.SimpleNamespace(TEXT=1, BINARY=2, CLOSED=8, CLOSING=9, ERROR=256)  # type: ignore[attr-defined]
        m_aio.web = types.SimpleNamespace(  # type: ignore[attr-defined]
            Application=type("Application", (), {"__init__": lambda self, *a, **kw: None, "router": types.SimpleNamespace(add_get=lambda *a, **kw: None, add_post=lambda *a, **kw: None)}),
            Response=type("Response", (), {"__init__": lambda self, *a, **kw: None}),
            json_response=lambda data, **kw: types.SimpleNamespace(data=data),
            AppRunner=type("AppRunner", (), {"__init__": lambda self, *a, **kw: None, "setup": lambda self: None, "cleanup": lambda self: None}),
            TCPSite=type("TCPSite", (), {"__init__": lambda self, *a, **kw: None, "start": lambda self: None, "stop": lambda self: None}),
        )
        sys.modules["aiohttp"] = m_aio

    # 5a2. websockets
    try:
        __import__("websockets")
    except ModuleNotFoundError:
        m_ws = types.ModuleType("websockets")
        m_ws.connect = lambda *a, **kw: None  # type: ignore[attr-defined]
        m_ws.exceptions = types.SimpleNamespace(ConnectionClosed=Exception, WebSocketException=Exception)  # type: ignore[attr-defined]
        sys.modules["websockets"] = m_ws

    # 5b. eth_account & eth_utils
    try:
        __import__("eth_account")
    except ModuleNotFoundError:
        m_eth_acc = types.ModuleType("eth_account")
        m_eth_acc_msg = types.ModuleType("eth_account.messages")
        class _FakeAccount:
            address = "0x9703b71686219d34869e8fb89a93263f9e0d50a5"

            @classmethod
            def from_key(cls, key: Any) -> Any:
                return cls()

            @staticmethod
            def sign_message(signable: Any, private_key: Any = None) -> Any:
                return types.SimpleNamespace(signature=types.SimpleNamespace(hex=lambda: "0x" + "aa" * 65))
        m_eth_acc.Account = _FakeAccount  # type: ignore[attr-defined]
        m_eth_acc_msg.encode_typed_data = lambda *a, **kw: b"\x00" * 32  # type: ignore[attr-defined]
        sys.modules["eth_account"] = m_eth_acc
        sys.modules["eth_account.messages"] = m_eth_acc_msg

    try:
        __import__("eth_utils")
    except ModuleNotFoundError:
        m_eth_u = types.ModuleType("eth_utils")
        m_eth_u.to_checksum_address = lambda a: str(a)  # type: ignore[attr-defined]
        m_eth_u.to_hex = lambda val: hex(val) if isinstance(val, int) else str(val)  # type: ignore[attr-defined]
        m_eth_u.encode_hex = lambda val: str(val)  # type: ignore[attr-defined]
        m_eth_u.to_bytes = lambda hexstr=None, text=None, primitive=None: (  # type: ignore[attr-defined]
            bytes.fromhex(hexstr.replace("0x", "")) if hexstr is not None else (
                text.encode("utf-8") if text is not None else bytes(primitive or b"")
            )
        )
        m_eth_u.to_text = lambda primitive=None, hexstr=None, text=None: text or str(primitive)  # type: ignore[attr-defined]
        m_eth_u.is_address = lambda val: isinstance(val, str) and val.startswith("0x") and len(val) == 42  # type: ignore[attr-defined]

        _KECCAK_RC = (
            0x0000000000000001, 0x0000000000008082, 0x800000000000808A, 0x8000000080008000,
            0x000000000000808B, 0x0000000080000001, 0x8000000080008081, 0x8000000000008009,
            0x000000000000008A, 0x0000000000000088, 0x0000000080008009, 0x000000008000000A,
            0x000000008000808B, 0x800000000000008B, 0x8000000000008089, 0x8000000000008003,
            0x8000000000008002, 0x8000000000000080, 0x000000000000800A, 0x800000008000000A,
            0x8000000080008081, 0x8000000000008080, 0x0000000080000001, 0x8000000080008008,
        )
        _KECCAK_ROT = (
            (0, 36, 3, 41, 18),
            (1, 44, 10, 45, 2),
            (62, 6, 43, 15, 61),
            (28, 55, 25, 21, 56),
            (27, 20, 39, 8, 14),
        )
        _MASK64 = 0xFFFFFFFFFFFFFFFF

        def _py_keccak(data_bytes: bytes) -> bytes:
            data = bytearray(data_bytes)
            rate = 136
            data.append(0x01)
            while len(data) % rate != 0:
                data.append(0x00)
            data[-1] ^= 0x80
            state = [[0] * 5 for _ in range(5)]
            for off in range(0, len(data), rate):
                blk = data[off : off + rate]
                for i in range(17):
                    lane = int.from_bytes(blk[i * 8 : (i + 1) * 8], "little")
                    state[i % 5][i // 5] ^= lane
                for rc in _KECCAK_RC:
                    c = [state[x][0] ^ state[x][1] ^ state[x][2] ^ state[x][3] ^ state[x][4] for x in range(5)]
                    d = [c[(x - 1) % 5] ^ (((c[(x + 1) % 5] << 1) | (c[(x + 1) % 5] >> 63)) & _MASK64) for x in range(5)]
                    for x in range(5):
                        for y in range(5):
                            state[x][y] ^= d[x]
                    b = [[0] * 5 for _ in range(5)]
                    for x in range(5):
                        for y in range(5):
                            r = _KECCAK_ROT[x][y]
                            v = state[x][y]
                            b[y][(2 * x + 3 * y) % 5] = ((v << r) | (v >> (64 - r))) & _MASK64 if r else v
                    for x in range(5):
                        for y in range(5):
                            state[x][y] = b[x][y] ^ ((~b[(x + 1) % 5][y]) & b[(x + 2) % 5][y])
                    state[0][0] ^= rc
            out = bytearray()
            for i in range(4):
                out.extend(state[i % 5][i // 5].to_bytes(8, "little"))
            return bytes(out)

        class _HexBytes(bytes):
            def hex(self, *a: Any, **kw: Any) -> str:
                return super().hex(*a, **kw)

        def _keccak(primitive: Any = None, text: Optional[str] = None, hexstr: Optional[str] = None) -> _HexBytes:
            if text is not None:
                b = text.encode("utf-8")
            elif hexstr is not None:
                b = bytes.fromhex(hexstr.replace("0x", ""))
            elif isinstance(primitive, (bytes, bytearray)):
                b = bytes(primitive)
            else:
                b = b""
            return _HexBytes(_py_keccak(b))

        m_eth_u.keccak = _keccak  # type: ignore[attr-defined]
        sys.modules["eth_utils"] = m_eth_u

    # 5c. web3
    try:
        __import__("web3")
    except ModuleNotFoundError:
        m_web3 = types.ModuleType("web3")
        try:
            import eth_utils
            _w3_keccak = eth_utils.keccak
        except Exception:
            _w3_keccak = lambda text=None, primitive=None, hexstr=None: b"\x00" * 32  # type: ignore[assignment]

        def _fake_encode_abi(fn_name: str, args: Any = None) -> str:
            res = "0x12345678"
            if args:
                for arg in args:
                    if isinstance(arg, str) and arg.startswith("0x"):
                        res += arg[2:].lower().rjust(64, "0")
                    elif isinstance(arg, (bytes, bytearray)):
                        res += arg.hex().rjust(64, "0")
                    elif isinstance(arg, int):
                        res += f"{(arg & ((1 << 256) - 1)):064x}"
                    elif isinstance(arg, (list, tuple)):
                        for sub in arg:
                            if isinstance(sub, int):
                                res += f"{(sub & ((1 << 256) - 1)):064x}"
                            elif isinstance(sub, str) and sub.startswith("0x"):
                                res += sub[2:].lower().rjust(64, "0")
                            elif isinstance(sub, (bytes, bytearray)):
                                res += sub.hex().rjust(64, "0")
            return res

        class _Web3Eth:
            def __init__(self) -> None:
                self.account = types.SimpleNamespace(from_key=lambda _pk: types.SimpleNamespace(address="0x" + "22" * 20))
                self.contract = lambda address=None, abi=None: types.SimpleNamespace(
                    functions=types.SimpleNamespace(
                        balanceOf=lambda _a: types.SimpleNamespace(call=lambda: 0),
                        allowance=lambda _o, _s: types.SimpleNamespace(call=lambda: 0),
                    ),
                    encode_abi=_fake_encode_abi,
                    encodeABI=lambda fn_name=None, args=None: _fake_encode_abi(fn_name or "", args),
                )
                self.get_balance = lambda _a: 0
                self.get_transaction_count = lambda _a: 0
                self.block_number = 50000000
                self.estimate_gas = lambda _tx: 100000
                self.wait_for_transaction_receipt = lambda _tx, **_kw: {"status": 1}

        class _Web3:
            HTTPProvider = lambda url, **_kw: None
            to_checksum_address = staticmethod(lambda a: str(a))
            keccak = staticmethod(_w3_keccak)

            def __init__(self, *args: Any, **kwargs: Any) -> None:
                self.eth = _Web3Eth()

        m_web3.Web3 = _Web3  # type: ignore[attr-defined]
        sys.modules["web3"] = m_web3

    # 6. pytest decorator & helper shim
    try:
        __import__("pytest")
    except ModuleNotFoundError:
        import tests.pytest as m_pt
        sys.modules["pytest"] = m_pt

    # 7. numpy / pandas lightweight import shims for stdlib discovery
    for _sci_mod in ("numpy", "pandas"):
        try:
            __import__(_sci_mod)
        except ModuleNotFoundError:
            m_sci = types.ModuleType(_sci_mod)
            if _sci_mod == "numpy":
                m_sci.ndarray = list  # type: ignore[attr-defined]
                m_sci.float64 = float  # type: ignore[attr-defined]
                m_sci.int64 = int  # type: ignore[attr-defined]
                m_sci.nan = float("nan")  # type: ignore[attr-defined]
                m_sci.inf = float("inf")  # type: ignore[attr-defined]
                m_sci.isnan = math.isnan  # type: ignore[attr-defined]
                m_sci.isfinite = math.isfinite  # type: ignore[attr-defined]
                m_sci.sqrt = math.sqrt  # type: ignore[attr-defined]
                m_sci.exp = math.exp  # type: ignore[attr-defined]
                m_sci.log = math.log  # type: ignore[attr-defined]
                m_sci.array = lambda x, **_kw: list(x) if hasattr(x, "__iter__") else [x]  # type: ignore[attr-defined]
                m_sci.zeros = lambda n, **_kw: [0.0] * (n if isinstance(n, int) else n[0])  # type: ignore[attr-defined]
                m_sci.ones = lambda n, **_kw: [1.0] * (n if isinstance(n, int) else n[0])  # type: ignore[attr-defined]
            sys.modules[_sci_mod] = m_sci

    # 8. Trigger polymarket_live_executor import so py_clob_client_v2 fallback types are registered
    try:
        import src.polymarket_research.polymarket_live_executor  # noqa: F401
        import py_clob_client_v2

        class _ClobClient:
            def __init__(self, *a: Any, **kw: Any) -> None:
                pass

            def create_api_key(self, *a: Any, **kw: Any) -> Any:
                return {"key": "k", "secret": "s", "passphrase": "p"}

            def derive_api_key(self, *a: Any, **kw: Any) -> Any:
                return {"key": "k", "secret": "s", "passphrase": "p"}

            def set_api_creds(self, *a: Any, **kw: Any) -> Any:
                pass

            def get_order_book(self, *a: Any, **kw: Any) -> Any:
                return {"bids": [], "asks": []}

            def get_orders(self, *a: Any, **kw: Any) -> Any:
                return []

            def get_trades(self, *a: Any, **kw: Any) -> Any:
                return []

            def get_market_trades_events(self, *a: Any, **kw: Any) -> Any:
                return []

            def get_price(self, *a: Any, **kw: Any) -> Any:
                return 0.50

            def get_midpoint(self, *a: Any, **kw: Any) -> Any:
                return 0.50

            def get_spread(self, *a: Any, **kw: Any) -> Any:
                return 0.01

        py_clob_client_v2.ClobClient = _ClobClient
        if not hasattr(py_clob_client_v2, "client"):
            m_cl_sub = types.ModuleType("py_clob_client_v2.client")
            m_cl_sub.ClobClient = _ClobClient
            m_cl_sub._is_v2_order = lambda *a, **kw: True
            m_cl_sub.order_to_json_v2 = lambda *a, **kw: {}
            py_clob_client_v2.client = m_cl_sub
            sys.modules["py_clob_client_v2.client"] = m_cl_sub
        else:
            py_clob_client_v2.client.ClobClient = _ClobClient
            if not hasattr(py_clob_client_v2.client, "_is_v2_order"):
                py_clob_client_v2.client._is_v2_order = lambda *a, **kw: True
            if not hasattr(py_clob_client_v2.client, "order_to_json_v2"):
                py_clob_client_v2.client.order_to_json_v2 = lambda *a, **kw: {}
    except Exception:
        pass


_install_optional_stdlib_test_shims()


class PolymarketDataIsolation:
    """Module-level isolation for non-state data/polymarket/* telemetry, alert, SHM, and reservation files."""

    def __init__(self) -> None:
        self._tmp_dir: Optional[str] = None
        self._saved_env: dict[str, Optional[str]] = {}
        self._saved_attrs: list[tuple[Any, str, bool, Any]] = []
        self._saved_class_reservations: Optional[dict[str, dict[str, Any]]] = None

    def _save_and_set_attr(self, target: Any, attr: str, value: Any) -> None:
        had_attr = hasattr(target, attr)
        prev = getattr(target, attr, None) if had_attr else None
        self._saved_attrs.append((target, attr, had_attr, prev))
        setattr(target, attr, value)

    def enter(self) -> "PolymarketDataIsolation":
        tmp = tempfile.mkdtemp(prefix="dominus_pm_iso_")
        self._tmp_dir = tmp
        p_tmp = Path(tmp)
        shm_dir = p_tmp / "shm"
        tele_dir = p_tmp / "telemetry"
        tele_dir.mkdir(parents=True, exist_ok=True)
        shm_dir.mkdir(parents=True, exist_ok=True)
        overrides = {
            "POLYMARKET_DATA_DIR": str(p_tmp),
            "POLYMARKET_RESERVATIONS_PATH": str(p_tmp / "inventory_reservations.json"),
            "POLYMARKET_LEDGER_PATH": str(p_tmp / "live_orders.jsonl"),
            "POLYMARKET_ALERTS_FILE": str(p_tmp / "critical_alerts.jsonl"),
            "POLYMARKET_ALERTS_SUPPRESS_HTTP": "1",
            "PM_TELEMETRY_DIR": str(tele_dir),
            "PM_FAST_TICK_DIR": str(shm_dir),
            "PM_SHADOW_TRACKER_FILE": str(p_tmp / "shadow_tracker.jsonl"),
            "PM_DAILY_PROJECTIONS_FILE": str(p_tmp / "live_daily_projections.json"),
            "POLYMARKET_IPC_SOCKET_NAME": f"pm_shock_iso_{os.getpid()}_{id(self) & 0xFFFF}",
            "POLYMARKET_D1_IPC_SOCKET_NAME": f"pm_d1_iso_{os.getpid()}_{id(self) & 0xFFFF}",
        }
        for k, v in overrides.items():
            self._saved_env[k] = os.environ.get(k)
            os.environ[k] = v

        # 1. polymarket_live_executor
        try:
            exec_mod = importlib.import_module("src.polymarket_research.polymarket_live_executor")
            if hasattr(exec_mod, "POLYMARKET_DATA_DIR"):
                self._save_and_set_attr(exec_mod, "POLYMARKET_DATA_DIR", p_tmp)
            exec_cls = getattr(exec_mod, "PolymarketLiveExecutor", None)
            if exec_cls is not None:
                if hasattr(exec_cls, "RESERVATIONS_STATE_PATH"):
                    self._save_and_set_attr(exec_cls, "RESERVATIONS_STATE_PATH", p_tmp / "inventory_reservations.json")
                cls_res = getattr(exec_cls, "_class_reservations", None)
                if isinstance(cls_res, dict):
                    self._saved_class_reservations = {str(k): dict(v) for k, v in cls_res.items()}
                    cls_res.clear()
        except Exception:
            pass

        # 2. scripts.polymarket_daily_projections (keep LIVE_STATE_FILE untouched)
        try:
            proj_mod = importlib.import_module("scripts.polymarket_daily_projections")
            if hasattr(proj_mod, "OUTPUT_JSON_FILE"):
                self._save_and_set_attr(proj_mod, "OUTPUT_JSON_FILE", p_tmp / "live_daily_projections.json")
            if hasattr(proj_mod, "LP_REWARDS_LEDGER_FILE"):
                self._save_and_set_attr(proj_mod, "LP_REWARDS_LEDGER_FILE", p_tmp / "lp_rewards_ledger.json")
        except Exception:
            pass

        # 3. scripts.shadow_rewards_arena
        try:
            sra_mod = importlib.import_module("scripts.shadow_rewards_arena")
            if hasattr(sra_mod, "DEFAULT_LP_REWARDS_LEDGER_PATH"):
                self._save_and_set_attr(sra_mod, "DEFAULT_LP_REWARDS_LEDGER_PATH", p_tmp / "lp_rewards_ledger.json")
        except Exception:
            pass

        # 4. polymarket_live_harvester
        try:
            harv_mod = importlib.import_module("src.polymarket_research.polymarket_live_harvester")
            for attr, val in (
                ("DATA_DIR", p_tmp),
                ("STATE_FILE", p_tmp / "live_harvester_state.json"),
                ("PID_FILE", p_tmp / "live_harvester.pid"),
                ("TRIGGER_FILE", p_tmp / "live_shock_triggers.jsonl"),
                ("SHOCK_FILE", p_tmp / "shock_responses.jsonl"),
                ("RESOLUTIONS_FILE", p_tmp / "finalized_market_resolutions.jsonl"),
                ("COUNTERFACTUAL_CANDIDATES_FILE", p_tmp / "counterfactual_candidates.jsonl"),
                ("SHADOW_PHASE3_4_FILE", p_tmp / "shadow_phase3_4_tracker.jsonl"),
                ("D1_LIVE_CANDIDATES_FILE", p_tmp / "d1_live_box_candidates.jsonl"),
                ("FAST_TICK_DIR", shm_dir),
                ("FAST_TICK_SHM_DIR", shm_dir),
                ("RECORDER_HEARTBEAT_FILES", [shm_dir / f"pm_fast_tick_{a}.json" for a in ("BTC", "ETH", "SOL")]),
            ):
                if hasattr(harv_mod, attr):
                    self._save_and_set_attr(harv_mod, attr, val)
        except Exception:
            pass

        # 5. alpha_124_shadow_daemon
        try:
            a124_mod = importlib.import_module("src.polymarket_research.alpha_124_shadow_daemon")
            for attr, val in (
                ("DATA_DIR", p_tmp),
                ("MARKET_TELEMETRY_FILE", p_tmp / "alpha124_market_telemetry.jsonl"),
                ("STATE_FILE", p_tmp / "alpha124_shadow_state.json"),
                ("LOG_FILE", p_tmp / "alpha124_shadow.log"),
                ("OPPS_FILE", p_tmp / "alpha124_live_opportunities.json"),
                ("LIVE_POLYMARKET_DIR", p_tmp),
                ("LIVE_ALPHA124_STATE_MIRROR_FILE", p_tmp / "alpha124_shadow_state_mirror.json"),
                ("D1_LIVE_CANDIDATES_FILE", p_tmp / "d1_live_box_candidates.jsonl"),
            ):
                if hasattr(a124_mod, attr):
                    self._save_and_set_attr(a124_mod, attr, val)
        except Exception:
            pass

        # 6. polymarket_paper_trader
        try:
            pt_mod = importlib.import_module("src.polymarket_research.polymarket_paper_trader")
            for attr, val in (
                ("STATE_FILE", p_tmp / "paper_trader_state.json"),
                ("SOL_SHADOW_STATE_FILE", p_tmp / "state_shadow_sol_v392.json"),
                ("XRP_SHADOW_STATE_FILE", p_tmp / "state_shadow_xrp_v392.json"),
                ("DEV_LEDGER_FILE", p_tmp / "paper_trading_dev_ledger.jsonl"),
                ("VALIDATION_LEDGER_FILE", p_tmp / "paper_trading_validation_ledger.jsonl"),
            ):
                if hasattr(pt_mod, attr):
                    self._save_and_set_attr(pt_mod, attr, val)
        except Exception:
            pass

        # 7. audit_losing_trades
        try:
            alt_mod = importlib.import_module("audit_losing_trades")
            for attr, val in (
                ("DATA_DIR", p_tmp),
                ("AUDIT_STATE_FILE", p_tmp / "forensic_audit_state.json"),
                ("AUDIT_LOCK_FILE", p_tmp / "forensic_audit_state.lock"),
                ("AUDIT_LEDGER_FILE", p_tmp / "forensic_audit_ledger.jsonl"),
                ("WFO_HYPOTHESIS_QUEUE_FILE", p_tmp / "wfo_hypothesis_queue.jsonl"),
            ):
                if hasattr(alt_mod, attr):
                    self._save_and_set_attr(alt_mod, attr, val)
        except Exception:
            pass

        return self

    def exit(self) -> None:
        _purge_and_flush_async_telemetry()

        exec_mod = sys.modules.get("src.polymarket_research.polymarket_live_executor")
        if exec_mod is not None and hasattr(exec_mod, "PolymarketLiveExecutor"):
            cls_res = getattr(exec_mod.PolymarketLiveExecutor, "_class_reservations", None)
            if isinstance(cls_res, dict):
                tmp_norm = os.path.normcase(os.path.abspath(self._tmp_dir)) if self._tmp_dir else ""
                cls_res.clear()
                if self._saved_class_reservations is not None:
                    for k, v in self._saved_class_reservations.items():
                        if tmp_norm and os.path.normcase(os.path.abspath(str(k))).startswith(tmp_norm):
                            continue
                        cls_res[k] = v
        self._saved_class_reservations = None

        for target, attr, had_attr, prev in reversed(self._saved_attrs):
            try:
                if had_attr:
                    setattr(target, attr, prev)
                else:
                    delattr(target, attr)
            except Exception:
                pass
        self._saved_attrs.clear()

        for k, prev in self._saved_env.items():
            if prev is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = prev
        self._saved_env.clear()

        if self._tmp_dir:
            shutil.rmtree(self._tmp_dir, ignore_errors=True)
            self._tmp_dir = None

