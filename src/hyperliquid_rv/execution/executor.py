"""Hyperliquid-native execution router, retry/cloid idempotency, and crash recovery (F-13)."""

from __future__ import annotations

import json
import math
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping, Optional, Sequence

from src.hyperliquid_rv.config import HyperliquidRVConfig, validate_config
from src.hyperliquid_rv.exchange.client import (
    MAINNET_API_URL,
    TESTNET_API_URL,
    ExchangeClient,
    HyperliquidApiError,
    InfoClient,
    LiveTradingDisabledError,
    NonceManager,
    SignerProtocol,
    SigningUnavailableError,
    TokenBucketRateLimiter,
    make_cloid,
)
from src.hyperliquid_rv.exchange.specs import (
    ExchangeSpecsRegistry,
    quantize_price,
    quantize_size,
    validate_order,
)
from src.hyperliquid_rv.execution.signals import TradeThesis
from src.hyperliquid_rv.execution.state_machine import (
    PairExecutionState,
    PairExecutionStateMachine,
)
from src.hyperliquid_rv.ledger.accounting import AccountingLedger, LedgerSnapshot
from src.hyperliquid_rv.ledger.journal import EventJournal
from src.hyperliquid_rv.portfolio.risk_manager import _parse_pair_legs

_LOOPBACK_HOSTS: frozenset[str] = frozenset({"127.0.0.1", "localhost", "::1"})
_TRANSIENT_HTTP_CODES: frozenset[int] = frozenset({429, 500, 502, 503, 504})


class _LoopbackMockSigner:
    """Ephemeral zero-secret placeholder signer used exclusively for local HTTP mock loopback."""

    def sign_l1_action(
        self,
        action: Mapping[str, Any],
        nonce_ms: int,
        *,
        is_mainnet: bool,
        vault_address: Optional[str] = None,
        expires_after_ms: Optional[int] = None,
    ) -> dict[str, Any]:
        _ = (action, vault_address, expires_after_ms)
        if is_mainnet:
            raise LiveTradingDisabledError("Loopback mock signer strictly forbids mainnet signing")
        return {
            "r": "0x" + ("00" * 31) + "01",
            "s": "0x" + ("00" * 31) + f"{(int(nonce_ms) % 250) + 1:02x}",
            "v": 27,
        }


def _load_specs_safe(info_client: InfoClient) -> ExchangeSpecsRegistry:
    try:
        perp_meta, _ = info_client.meta_and_asset_ctxs()
    except Exception:
        perp_meta = info_client.meta()
    spot_meta = None
    try:
        spot_meta, _ = info_client.spot_meta_and_asset_ctxs()
    except Exception:
        spot_meta = None
    return ExchangeSpecsRegistry.from_info_payloads(
        perp_meta=perp_meta,
        spot_meta=spot_meta,
    )


def _strip_url_suffix(url: str, suffix: str) -> str:
    cleaned = str(url).strip().rstrip("/")
    if cleaned.endswith(suffix):
        cleaned = cleaned[: -len(suffix)]
    return cleaned


def _is_loopback_http(url: str) -> bool:
    parsed = urllib.parse.urlparse(str(url).strip())
    host = (parsed.hostname or "").lower()
    return parsed.scheme == "http" and host in _LOOPBACK_HOSTS


def _validate_exchange_url_safe(exchange_url: str) -> bool:
    parsed = urllib.parse.urlparse(str(exchange_url).strip())
    host = (parsed.hostname or "").lower()
    mainnet_host = (urllib.parse.urlparse(MAINNET_API_URL).hostname or "").lower()
    testnet_host = (urllib.parse.urlparse(TESTNET_API_URL).hostname or "").lower()
    if host == mainnet_host:
        raise LiveTradingDisabledError(
            f"Mainnet /exchange URL is strictly forbidden: {exchange_url}"
        )
    if _is_loopback_http(exchange_url):
        return True
    if parsed.scheme == "https" and host == testnet_host:
        return False
    raise LiveTradingDisabledError(
        f"Unsupported or unsafe /exchange URL {exchange_url!r}; only testnet HTTPS or loopback mock HTTP allowed"
    )


def _make_loopback_transport(
    target_exchange_url: str,
) -> Callable[[str, dict[str, Any], float], tuple[int, dict[str, str], bytes]]:
    def _transport(_url: str, payload: dict[str, Any], timeout_sec: float) -> tuple[int, dict[str, str], bytes]:
        req = urllib.request.Request(
            target_exchange_url,
            data=json.dumps(payload, separators=(",", ":")).encode("utf-8"),
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
                hdrs = {k.lower(): v for k, v in resp.headers.items()}
                return int(resp.status), hdrs, resp.read()
        except urllib.error.HTTPError as err:
            hdrs = {k.lower(): v for k, v in (err.headers.items() if err.headers else [])}
            body = err.read() if err.fp is not None else str(err).encode("utf-8")
            return int(err.code), hdrs, body

    return _transport


@dataclass
class PairExecutionResult:
    """Result DTO returned by pair entry, round-trip, and recovery helpers."""

    state: PairExecutionState
    transitions: tuple[PairExecutionState, ...]
    state_machine: PairExecutionStateMachine
    leg1_filled_sz: float = 0.0
    leg2_submitted_sz: float = 0.0
    leg2_filled_sz: float = 0.0
    leg1_cloid: Optional[str] = None
    leg2_cloid: Optional[str] = None
    unwind_cloid: Optional[str] = None
    error: str = ""


def sequence_legs_by_funding(
    legs: Sequence[str],
    target_sizes: Sequence[float],
    funding_rates: Mapping[str, float],
) -> tuple[str, ...]:
    """Order execution legs so funding-receiving (positive carry) legs execute first.

    Flipping the sign of all funding rates reverses the returned leg sequence cleanly.
    """
    if len(legs) != len(target_sizes):
        raise ValueError("legs and target_sizes must have equal length")
    scored: list[tuple[float, int, str]] = []
    for idx, (coin, sz) in enumerate(zip(legs, target_sizes)):
        sz_f = float(sz)
        fr = float(funding_rates.get(coin, 0.0))
        sign_sz = 1.0 if sz_f >= 0.0 else -1.0
        carry = -sign_sz * fr
        tie = idx if carry >= 0.0 else -idx
        scored.append((carry, tie, str(coin)))
    scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
    return tuple(item[2] for item in scored)


def _is_active_or_filled_order_status(st: Any) -> bool:
    if not isinstance(st, Mapping) or st.get("status") != "order":
        return False
    order_wrapper = st.get("order")
    if not isinstance(order_wrapper, Mapping):
        return False
    return str(order_wrapper.get("status", "")).strip().lower() in {"open", "filled", "triggered"}


def _extract_first_status(resp: Any) -> dict[str, Any]:
    if not isinstance(resp, Mapping):
        return {}
    if str(resp.get("status", "")).strip().lower() == "err" or isinstance(resp.get("response"), str):
        return {"error": str(resp.get("response") or resp.get("status") or "EXCHANGE_ERROR")}
    inner_resp = resp.get("response")
    if not isinstance(inner_resp, Mapping):
        return {}
    data = inner_resp.get("data")
    if not isinstance(data, Mapping):
        return {}
    statuses = data.get("statuses", [])
    if isinstance(statuses, list) and statuses and isinstance(statuses[0], Mapping):
        return dict(statuses[0])
    return {}


def _is_transient_exc(exc: Exception) -> bool:
    if isinstance(exc, HyperliquidApiError):
        return exc.status_code in _TRANSIENT_HTTP_CODES or exc.status_code == 0
    return isinstance(exc, (urllib.error.URLError, TimeoutError, OSError))


def _call_with_retry(
    fn: Callable[[], dict[str, Any]],
    *,
    max_retries: int = 4,
    backoff_base_sec: float = 0.05,
    info_client: Optional[InfoClient] = None,
    user: Optional[str] = None,
    cloid: Optional[str] = None,
) -> dict[str, Any]:
    last_exc: Optional[Exception] = None
    for attempt in range(max_retries + 1):
        try:
            return fn()
        except Exception as exc:
            last_exc = exc
            if not _is_transient_exc(exc) or attempt >= max_retries:
                raise
            if (
                info_client is not None
                and cloid is not None
                and user is not None
                and (
                    (isinstance(exc, HyperliquidApiError) and (exc.status_code >= 500 or exc.status_code == 0))
                    or isinstance(exc, (urllib.error.URLError, TimeoutError, OSError))
                )
            ):
                try:
                    st = info_client.order_status(user, cloid)
                    if isinstance(st, Mapping) and st.get("status") == "order":
                        order_info = st.get("order") or {}
                        order_status = str(order_info.get("status", "")).lower()
                        if order_status == "filled":
                            inner = order_info.get("order") or {}
                            if not isinstance(inner, Mapping):
                                inner = {}
                            total_sz_str = str(inner.get("origSz", inner.get("sz", "0")))
                            avg_px_str = str(inner.get("avgPx") or inner.get("limitPx") or "0")
                            inner_oid_raw = inner.get("oid")
                            inner_oid_int: Optional[int] = None
                            if inner_oid_raw is not None and not isinstance(inner_oid_raw, bool):
                                try:
                                    inner_oid_int = int(inner_oid_raw)
                                except (TypeError, ValueError):
                                    inner_oid_int = None
                            try:
                                fills = info_client.user_fills_by_time(user, start_time_ms=0)
                            except Exception:
                                fills = []
                            if isinstance(fills, Sequence) and not isinstance(fills, (str, bytes)):
                                matched_sz = 0.0
                                matched_notional = 0.0
                                for f in fills:
                                    if not isinstance(f, Mapping):
                                        continue
                                    f_cloid = str(f.get("cloid") or "")
                                    if f_cloid:
                                        if f_cloid != str(cloid):
                                            continue
                                    else:
                                        f_oid_raw = f.get("oid")
                                        if inner_oid_int is None or f_oid_raw is None or isinstance(f_oid_raw, bool):
                                            continue
                                        try:
                                            if int(f_oid_raw) != inner_oid_int:
                                                continue
                                        except (TypeError, ValueError):
                                            continue
                                    try:
                                        f_sz = float(f.get("sz", 0.0))
                                        f_px = float(f.get("px", 0.0))
                                    except (TypeError, ValueError):
                                        continue
                                    if math.isfinite(f_sz) and f_sz > 0.0 and math.isfinite(f_px) and f_px > 0.0:
                                        matched_sz += f_sz
                                        matched_notional += f_px * f_sz
                                if matched_sz > 0.0:
                                    sz_fmt = f"{round(matched_sz, 10):.10f}".rstrip("0").rstrip(".")
                                    px_fmt = f"{round(matched_notional / matched_sz, 10):.10f}".rstrip("0").rstrip(".")
                                    total_sz_str = sz_fmt or "0"
                                    avg_px_str = px_fmt or "0"
                            return {
                                "status": "ok",
                                "response": {
                                    "type": "order",
                                    "data": {
                                        "statuses": [
                                            {
                                                "filled": {
                                                    "totalSz": total_sz_str,
                                                    "avgPx": avg_px_str,
                                                    "oid": inner.get("oid", 0),
                                                }
                                            }
                                        ]
                                    },
                                },
                            }
                        if order_status == "open":
                            inner = order_info.get("order") or {}
                            return {
                                "status": "ok",
                                "response": {
                                    "type": "order",
                                    "data": {
                                        "statuses": [
                                            {
                                                "resting": {
                                                    "oid": inner.get("oid", 0),
                                                    "cloid": cloid,
                                                }
                                            }
                                        ]
                                    },
                                },
                            }
                except Exception:
                    pass
            delay = min(0.5, float(backoff_base_sec) * (2**attempt))
            time.sleep(delay)
    assert last_exc is not None
    raise last_exc


class HyperliquidExecutor:
    """Testnet/mock-gated Hyperliquid execution router with cloid idempotency & retries."""

    def __init__(
        self,
        specs: Optional[ExchangeSpecsRegistry] = None,
        *,
        exchange_url: Optional[str] = None,
        info_url: Optional[str] = None,
        testnet: bool = True,
        live_trading_enabled: bool = False,
        signer: Optional[SignerProtocol] = None,
        exchange_client: Optional[ExchangeClient] = None,
        info_client: Optional[InfoClient] = None,
        rate_limiter: Optional[TokenBucketRateLimiter] = None,
        nonce_manager: Optional[NonceManager] = None,
        cfg: Optional[HyperliquidRVConfig] = None,
        account_address: Optional[str] = None,
        max_retries: int = 4,
        backoff_base_sec: float = 0.05,
        timeout_sec: float = 15.0,
        risk_manager: Optional[Any] = None,
        portfolio_state: Optional[Mapping[str, Any]] = None,
    ) -> None:
        if live_trading_enabled:
            raise LiveTradingDisabledError("live_trading_enabled=True is strictly forbidden")
        if not testnet:
            raise LiveTradingDisabledError("Mainnet execution is strictly forbidden; testnet=True required")
        if cfg is not None:
            validate_config(cfg)

        self.live_trading_enabled = False
        self.testnet = True
        self.max_retries = max(0, int(max_retries))
        self.backoff_base_sec = max(0.01, float(backoff_base_sec))
        self.timeout_sec = float(timeout_sec)
        self.account_address = account_address
        self.risk_manager = risk_manager
        self.portfolio_state: Optional[dict[str, Any]] = (
            dict(portfolio_state) if portfolio_state is not None else None
        )

        eff_ex_url = exchange_url or (
            f"{exchange_client.base_url}/exchange" if exchange_client is not None else f"{TESTNET_API_URL}/exchange"
        )
        is_loopback = _validate_exchange_url_safe(eff_ex_url)
        self.exchange_url = eff_ex_url
        self._is_loopback = is_loopback

        self.rate_limiter: TokenBucketRateLimiter = rate_limiter or (
            exchange_client.rate_limiter if exchange_client is not None else TokenBucketRateLimiter()
        )
        self.nonce_manager: NonceManager = nonce_manager or (
            exchange_client.nonce_manager if exchange_client is not None else NonceManager()
        )

        if info_client is not None:
            self.info_client = info_client
        else:
            if info_url:
                info_base = _strip_url_suffix(info_url, "/info")
            elif is_loopback:
                info_base = _strip_url_suffix(eff_ex_url, "/exchange")
            else:
                info_base = TESTNET_API_URL
            self.info_client = InfoClient(
                base_url=info_base,
                rate_limiter=self.rate_limiter,
                timeout_sec=self.timeout_sec,
            )

        if specs is None:
            specs = _load_specs_safe(self.info_client)
        self.specs: ExchangeSpecsRegistry = specs

        if exchange_client is not None:
            if (
                exchange_client.live_trading_enabled
                or not exchange_client.testnet
                or exchange_client.base_url != TESTNET_API_URL
                or exchange_client.source != "b"
            ):
                raise LiveTradingDisabledError("Injected ExchangeClient failed testnet safety invariant")
            self.exchange_client = exchange_client
        else:
            eff_signer = signer if signer is not None else (_LoopbackMockSigner() if is_loopback else None)
            eff_transport = _make_loopback_transport(eff_ex_url) if is_loopback else None
            self.exchange_client = ExchangeClient(
                self.specs,
                testnet=True,
                live_trading_enabled=False,
                account_address=account_address,
                signer=eff_signer,
                rate_limiter=self.rate_limiter,
                info_client=self.info_client,
                nonce_manager=self.nonce_manager,
                transport=eff_transport,
                timeout_sec=self.timeout_sec,
            )

    @staticmethod
    def deterministic_cloid(
        thesis_id: str,
        leg: str,
        side: str,
        *,
        role: str = "entry",
    ) -> str:
        return make_cloid(f"{thesis_id}:{leg}:{side}:{role}")

    def _enforce_risk_gate_for_order(
        self,
        *,
        coin: str,
        is_buy: bool,
        px: float,
        sz: float,
        reduce_only: bool,
        user: Optional[str] = None,
    ) -> None:
        _ = is_buy
        if reduce_only or self.risk_manager is None:
            return
        if str(getattr(self.risk_manager, "state", "")).upper() == "HALTED":
            raise RuntimeError("RISK_GATE_REJECTED:HALTED")
        eff_ps: dict[str, Any] = dict(self.portfolio_state or {})
        eff_user = str(
            user
            or self.account_address
            or getattr(self.exchange_client, "account_address", None)
            or getattr(getattr(self.exchange_client, "signer", None), "address", None)
            or ""
        )
        if "equity_usd" not in eff_ps:
            try:
                ch = self.info_client.clearinghouse_state(eff_user)
                eq_val = float((ch.get("marginSummary") or {}).get("accountValue", 0.0))
                if math.isfinite(eq_val) and eq_val > 0.0:
                    eff_ps["equity_usd"] = eq_val
            except Exception:
                pass
        if "equity_usd" not in eff_ps:
            raise RuntimeError("RISK_GATE_REJECTED:MISSING_PORTFOLIO_EQUITY")
        if "specs" not in eff_ps:
            eff_ps["specs"] = self.specs
        if hasattr(self.risk_manager, "evaluate_portfolio"):
            rk = self.risk_manager.evaluate_portfolio(eff_ps)
            if not bool(getattr(rk, "allowed", False)) or str(getattr(rk, "state", "")).upper() == "HALTED":
                breaches = tuple(getattr(rk, "breaches", ()) or ())
                raise RuntimeError(
                    f"RISK_GATE_REJECTED:{','.join(breaches) or getattr(rk, 'state', 'BLOCKED')}"
                )
        sp: Any = None
        try:
            specs_src = eff_ps.get("specs") or self.specs
            if isinstance(specs_src, Mapping):
                sp = specs_src.get(coin)
            elif hasattr(specs_src, "get_spec"):
                sp = specs_src.get_spec(coin)
        except Exception:
            sp = None
        raw_mm = eff_ps.get("margin_mode")
        margin_mode = str(raw_mm if raw_mm not in (None, "") else "cross").strip().lower()
        if margin_mode not in ("cross", "isolated"):
            raise RuntimeError(f"RISK_GATE_REJECTED:INVALID_MARGIN_MODE:{margin_mode}")
        if sp is not None:
            if bool(getattr(sp, "is_delisted", False)):
                raise RuntimeError(f"RISK_GATE_REJECTED:ASSET_DELISTED:{coin}")
            if bool(getattr(sp, "only_isolated", False)) and margin_mode != "isolated":
                raise RuntimeError(f"RISK_GATE_REJECTED:ONLY_ISOLATED_CROSS_FORBIDDEN:{coin}")

        if isinstance(px, bool) or isinstance(sz, bool):
            raise RuntimeError("RISK_GATE_REJECTED:INVALID_ORDER_PARAMS")
        try:
            px_f = float(px)
            sz_f = float(sz)
        except (TypeError, ValueError) as exc:
            raise RuntimeError("RISK_GATE_REJECTED:INVALID_ORDER_PARAMS") from exc
        if not (math.isfinite(px_f) and math.isfinite(sz_f)):
            raise RuntimeError("RISK_GATE_REJECTED:NON_FINITE_ORDER_PARAMS")
        if px_f <= 0.0 or sz_f <= 0.0:
            raise RuntimeError("RISK_GATE_REJECTED:INVALID_ORDER_PARAMS")

        order_ntl = abs(px_f * sz_f)
        raw_eq = eff_ps.get("equity_usd")
        try:
            eq_f = float(raw_eq) if raw_eq is not None and not isinstance(raw_eq, bool) else float("nan")
        except (TypeError, ValueError):
            eq_f = float("nan")
        if not (math.isfinite(eq_f) and eq_f > 0.0):
            raise RuntimeError("RISK_GATE_REJECTED:MISSING_PORTFOLIO_EQUITY")

        cfg = getattr(self.risk_manager, "config", None)
        rm_state = str(getattr(self.risk_manager, "state", "RUNNING")).strip().upper()
        scale = float(getattr(cfg, "degraded_leverage_scale", 0.5)) if (cfg is not None and rm_state == "DEGRADED") else 1.0

        open_pairs = eff_ps.get("open_pairs")
        open_pairs_map = open_pairs if isinstance(open_pairs, Mapping) else {}
        if eff_ps.get("gross_exposure_usd") is not None and not isinstance(eff_ps.get("gross_exposure_usd"), bool):
            try:
                cur_gross = max(0.0, float(eff_ps["gross_exposure_usd"]))
                if not math.isfinite(cur_gross):
                    cur_gross = 0.0
            except (TypeError, ValueError):
                cur_gross = 0.0
        else:
            cur_gross = 0.0
            for pinfo in open_pairs_map.values():
                if not isinstance(pinfo, Mapping):
                    continue
                pg_raw = pinfo.get("gross_notional_usd")
                if pg_raw is not None:
                    if not isinstance(pg_raw, bool):
                        try:
                            pg = float(pg_raw)
                            if math.isfinite(pg):
                                cur_gross += abs(pg)
                        except (TypeError, ValueError):
                            pass
                else:
                    p_ntls = pinfo.get("leg_notionals_usd")
                    if isinstance(p_ntls, Sequence) and not isinstance(p_ntls, (str, bytes)) and len(p_ntls) > 0:
                        parsed_ntls: list[float] = []
                        valid_ntls = True
                        for x in p_ntls:
                            if isinstance(x, bool):
                                valid_ntls = False
                                break
                            try:
                                xf = float(x)
                            except (TypeError, ValueError):
                                valid_ntls = False
                                break
                            if not math.isfinite(xf):
                                valid_ntls = False
                                break
                            parsed_ntls.append(abs(xf))
                        if valid_ntls:
                            cur_gross += math.fsum(parsed_ntls)

        cur_asset_exp = 0.0
        asset_exp_map = eff_ps.get("asset_exposures_usd")
        if isinstance(asset_exp_map, Mapping):
            raw_ae = asset_exp_map.get(coin, 0.0)
            if raw_ae is not None and not isinstance(raw_ae, bool):
                try:
                    ae_f = float(raw_ae)
                    if math.isfinite(ae_f):
                        cur_asset_exp = abs(ae_f)
                except (TypeError, ValueError):
                    pass
        else:
            for pid, pinfo in open_pairs_map.items():
                if not isinstance(pinfo, Mapping):
                    continue
                p_legs_raw = pinfo.get("legs")
                if isinstance(p_legs_raw, Sequence) and not isinstance(p_legs_raw, (str, bytes)) and len(p_legs_raw) > 0:
                    p_legs = tuple(str(x) for x in p_legs_raw)
                else:
                    p_legs = _parse_pair_legs(str(pid))
                p_ntls = pinfo.get("leg_notionals_usd")
                if isinstance(p_ntls, Sequence) and not isinstance(p_ntls, (str, bytes)) and len(p_ntls) == len(p_legs):
                    for pc, pntl in zip(p_legs, p_ntls):
                        if pc == coin and not isinstance(pntl, bool):
                            try:
                                pf = float(pntl)
                                if math.isfinite(pf):
                                    cur_asset_exp += abs(pf)
                            except (TypeError, ValueError):
                                pass
                elif coin in p_legs and len(p_legs) > 0:
                    try:
                        pg = float(pinfo.get("gross_notional_usd", 0.0) or 0.0)
                        if math.isfinite(pg) and abs(pg) > 0.0:
                            cur_asset_exp += abs(pg) / float(len(p_legs))
                    except (TypeError, ValueError):
                        pass

        if cfg is not None:
            max_gross_lev = getattr(cfg, "max_gross_leverage", None)
            if max_gross_lev is not None and ((cur_gross + order_ntl) / eq_f) > float(max_gross_lev) * scale + 1e-9:
                raise RuntimeError("RISK_GATE_REJECTED:GROSS_EXPOSURE_LIMIT")
            max_asset_frac = getattr(cfg, "max_asset_fraction", None)
            if max_asset_frac is not None and ((cur_asset_exp + order_ntl) / eq_f) > float(max_asset_frac) * scale + 1e-9:
                raise RuntimeError(f"RISK_GATE_REJECTED:ASSET_EXPOSURE_LIMIT:{coin}")
            max_pair_frac = getattr(cfg, "max_pair_fraction", None)
            if max_pair_frac is not None and (order_ntl / eq_f) > float(max_pair_frac) * scale + 1e-9:
                raise RuntimeError("RISK_GATE_REJECTED:PAIR_EXPOSURE_LIMIT")

        if sp is not None:
            try:
                sp_max_lev = float(getattr(sp, "max_leverage", 0.0) or 0.0)
            except (TypeError, ValueError):
                sp_max_lev = 0.0
            if sp_max_lev > 0.0 and (order_ntl / eq_f) > sp_max_lev + 1e-9:
                raise RuntimeError(f"RISK_GATE_REJECTED:ASSET_MAX_LEVERAGE:{coin}")

    def submit_order(
        self,
        *,
        coin: str,
        is_buy: bool,
        px: float,
        sz: float,
        tif: str = "Gtc",
        reduce_only: bool = False,
        cloid: Optional[str] = None,
        position_abs_sz: Optional[float] = None,
        grouping: str = "na",
        user: Optional[str] = None,
    ) -> dict[str, Any]:
        self._enforce_risk_gate_for_order(
            coin=coin,
            is_buy=bool(is_buy),
            px=px,
            sz=sz,
            reduce_only=bool(reduce_only),
            user=user,
        )
        if isinstance(px, bool) or isinstance(sz, bool):
            raise ValueError(f"Order validation failed for {coin}: INVALID_INPUT")
        eff_user = (
            user
            or self.account_address
            or getattr(self.exchange_client, "account_address", None)
            or getattr(getattr(self.exchange_client, "signer", None), "address", None)
        )
        return _call_with_retry(
            lambda: self.exchange_client.place_order(
                coin=coin,
                is_buy=bool(is_buy),
                px=float(px),
                sz=float(sz),
                reduce_only=bool(reduce_only),
                tif=str(tif),
                cloid=cloid,
                position_abs_sz=position_abs_sz,
                grouping=grouping,
            ),
            max_retries=self.max_retries,
            backoff_base_sec=self.backoff_base_sec,
            info_client=self.info_client,
            user=eff_user,
            cloid=cloid,
        )

    submit_validated_order = submit_order

    def submit_idempotent_order(
        self,
        *,
        user: str = "",
        coin: str,
        is_buy: bool,
        px: float,
        sz: float,
        tif: str = "Alo",
        reduce_only: bool = False,
        cloid: str,
        position_abs_sz: Optional[float] = None,
    ) -> dict[str, Any]:
        self._enforce_risk_gate_for_order(
            coin=coin,
            is_buy=bool(is_buy),
            px=px,
            sz=sz,
            reduce_only=bool(reduce_only),
            user=user or None,
        )
        if isinstance(px, bool) or isinstance(sz, bool):
            raise ValueError(f"Order validation failed for {coin}: INVALID_INPUT")
        eff_user = str(
            user
            or self.account_address
            or getattr(self.exchange_client, "account_address", None)
            or getattr(getattr(self.exchange_client, "signer", None), "address", None)
            or ""
        )
        open_orders = self.info_client.open_orders(eff_user)
        for oo in open_orders:
            if isinstance(oo, Mapping) and str(oo.get("cloid", "")) == str(cloid):
                return {"status": "ok", "deduplicated": True, "existing_order": dict(oo)}
        st: Any = None
        last_status_exc: Optional[Exception] = None
        for attempt in range(self.max_retries + 1):
            try:
                st = self.info_client.order_status(eff_user, cloid)
                last_status_exc = None
                break
            except Exception as exc:
                last_status_exc = exc
                if not _is_transient_exc(exc) or attempt >= self.max_retries:
                    raise
                time.sleep(min(0.5, float(self.backoff_base_sec) * (2**attempt)))
        if last_status_exc is not None:
            raise last_status_exc
        if _is_active_or_filled_order_status(st):
            return {"status": "ok", "deduplicated": True, "existing_order": dict(st)}
        res = self.submit_order(
            coin=coin,
            is_buy=is_buy,
            px=px,
            sz=sz,
            tif=tif,
            reduce_only=reduce_only,
            cloid=cloid,
            position_abs_sz=position_abs_sz,
            user=eff_user,
        )
        if isinstance(res, dict):
            res.setdefault("deduplicated", False)
        return res

    def cancel_by_oid(self, cancels: Sequence[tuple[str, int]]) -> dict[str, Any]:
        return _call_with_retry(
            lambda: self.exchange_client.cancel_by_oid(cancels),
            max_retries=self.max_retries,
            backoff_base_sec=self.backoff_base_sec,
        )

    def cancel_by_cloid(self, cancels: Sequence[tuple[str, str]]) -> dict[str, Any]:
        return _call_with_retry(
            lambda: self.exchange_client.cancel_by_cloid(cancels),
            max_retries=self.max_retries,
            backoff_base_sec=self.backoff_base_sec,
        )

    def schedule_cancel(self, cancel_time_ms: Optional[int]) -> dict[str, Any]:
        # Avoid blind retries that can burn Hyperliquid's 10/UTC-day scheduleCancel quota.
        return self.exchange_client.schedule_cancel(cancel_time_ms)

    def configure_leverage(
        self,
        coin: str,
        leverage: int,
        *,
        is_cross: bool = True,
    ) -> dict[str, Any]:
        return self.exchange_client.update_leverage(coin, leverage, is_cross=is_cross)

    def recover_after_ws_reconnect(
        self,
        *,
        user: str = "",
        lookback_ms: int = 3_600_000,
    ) -> dict[str, Any]:
        eff_user = str(
            user
            or self.account_address
            or getattr(self.exchange_client, "account_address", None)
            or getattr(getattr(self.exchange_client, "signer", None), "address", None)
            or ""
        )
        now_ms = int(time.time() * 1000)
        start_ms = max(0, now_ms - int(lookback_ms))
        open_orders = self.info_client.open_orders(eff_user)
        recent_fills = self.info_client.user_fills_by_time(eff_user, start_time_ms=start_ms)
        ch_state = self.info_client.clearinghouse_state(eff_user)
        return {
            "open_orders": open_orders,
            "recent_fills": recent_fills,
            "clearinghouse_state": ch_state,
            "recovered_ts_ms": now_ms,
        }


def _executor_from_args(
    exchange_client: Optional[ExchangeClient] = None,
    info_client: Optional[InfoClient] = None,
    *,
    exchange_url: Optional[str] = None,
    info_url: Optional[str] = None,
    specs: Optional[ExchangeSpecsRegistry] = None,
    account_address: Optional[str] = None,
) -> HyperliquidExecutor:
    eff_specs = specs or (exchange_client.specs if exchange_client is not None else None)
    return HyperliquidExecutor(
        specs=eff_specs,
        exchange_url=exchange_url,
        info_url=info_url,
        testnet=True,
        live_trading_enabled=False,
        exchange_client=exchange_client,
        info_client=info_client,
        account_address=account_address or (exchange_client.account_address if exchange_client else None),
    )


def submit_validated_order(
    ex: ExchangeClient,
    *,
    coin: str,
    is_buy: bool,
    px: float,
    sz: float,
    tif: str = "Gtc",
    reduce_only: bool = False,
    cloid: Optional[str] = None,
    position_abs_sz: Optional[float] = None,
) -> dict[str, Any]:
    """Validate precision & $10 min notional before submitting an /exchange order."""
    spec = ex.specs.get_spec(coin)
    ok, reason, q_px, q_sz = validate_order(
        spec,
        float(px),
        float(sz),
        reduce_only=bool(reduce_only),
        position_abs_sz=position_abs_sz,
    )
    if not ok:
        raise ValueError(f"Order validation failed for {coin}: {reason}")
    return _call_with_retry(
        lambda: ex.place_order(
            coin=coin,
            is_buy=bool(is_buy),
            px=float(q_px),
            sz=float(q_sz),
            reduce_only=bool(reduce_only),
            tif=str(tif),
            cloid=cloid,
            position_abs_sz=position_abs_sz,
        ),
        info_client=ex.info_client,
        user=ex.account_address,
        cloid=cloid,
    )


place_quantized_order = submit_validated_order


def configure_leverage(
    ex: ExchangeClient,
    *,
    coin: str,
    leverage: int,
    is_cross: bool = True,
) -> dict[str, Any]:
    """Configure leverage on ExchangeClient enforcing isDelisted and onlyIsolated rules."""
    return ex.update_leverage(coin, int(leverage), is_cross=bool(is_cross))


set_leverage = configure_leverage


def submit_reduce_only_exit(
    coin: str,
    is_buy: bool,
    px: float,
    sz: float,
    *,
    position_abs_sz: Optional[float] = None,
    exchange_url: Optional[str] = None,
    info_url: Optional[str] = None,
    exchange_client: Optional[ExchangeClient] = None,
    info_client: Optional[InfoClient] = None,
    cloid: Optional[str] = None,
) -> dict[str, Any]:
    """Submit a reduce-only exit order (exempt from $10 min notional on exact close) with 429/500 retries."""
    executor = _executor_from_args(
        exchange_client=exchange_client,
        info_client=info_client,
        exchange_url=exchange_url,
        info_url=info_url,
    )
    resp = executor.submit_order(
        coin=coin,
        is_buy=bool(is_buy),
        px=float(px),
        sz=float(sz),
        tif="Ioc",
        reduce_only=True,
        cloid=cloid or make_cloid(f"exit:{coin}:{int(time.time() * 1000)}"),
        position_abs_sz=position_abs_sz if position_abs_sz is not None else abs(float(sz)),
    )
    st = _extract_first_status(resp)
    return {
        **st,
        "status": resp.get("status", "ok"),
        "response": resp.get("response"),
    }


close_position_leg = submit_reduce_only_exit


def check_open_order_wall(
    open_order_count: int,
    limit: int = 1000,
    *,
    exchange_url: Optional[str] = None,
    info_url: Optional[str] = None,
    user: Optional[str] = None,
) -> bool:
    """Enforce Hyperliquid 1,000 open-order wall; cancel/scheduleCancel if >= limit."""
    if int(open_order_count) < int(limit):
        return True
    if exchange_url is not None:
        executor = _executor_from_args(exchange_url=exchange_url, info_url=info_url, account_address=user)
        try:
            open_orders = executor.info_client.open_orders(user or "")
            cancels = [
                (str(o["coin"]), int(o["oid"]))
                for o in open_orders
                if isinstance(o, Mapping) and o.get("coin") and o.get("oid") is not None
            ]
            if cancels:
                executor.cancel_by_oid(cancels)
            else:
                executor.schedule_cancel(int(time.time() * 1000) + 10_000)
        except (LiveTradingDisabledError, SigningUnavailableError):
            raise
        except Exception:
            pass
    return False


guard_open_order_limit = check_open_order_wall


def _infer_book_price(
    info: InfoClient,
    coin: str,
    is_buy: bool,
    *,
    tif: str,
    fallback_px: float = 100.0,
    mids_cache: Optional[Mapping[str, str]] = None,
) -> float:
    try:
        mids = mids_cache if mids_cache is not None else info.all_mids()
        raw_mid = mids.get(coin)
        mid = float(raw_mid) if raw_mid is not None else fallback_px
        if not math.isfinite(mid) or mid <= 0.0:
            mid = fallback_px
        if tif == "Alo":
            return mid * (0.995 if is_buy else 1.005)
        return mid * (1.005 if is_buy else 0.995)
    except Exception:
        return fallback_px


def emergency_flatten_pair(
    ex: ExchangeClient,
    info: InfoClient,
    *,
    account_address: str = "",
    coins: Sequence[str] = (),
    max_attempts: int = 6,
) -> PairExecutionResult:
    """Cancel all open orders and flatten positions via reduce_only orders with Alo-reject fallback."""
    executor = _executor_from_args(exchange_client=ex, info_client=info, account_address=account_address)
    sm = PairExecutionStateMachine(
        thesis_id=f"flatten-{int(time.time() * 1000)}",
        pair_id="-".join(coins) if coins else "PORTFOLIO",
        legs=tuple(coins),
    )

    open_orders = info.open_orders(account_address)
    cancels = [
        (str(o["coin"]), int(o["oid"]))
        for o in open_orders
        if isinstance(o, Mapping)
        and o.get("coin")
        and o.get("oid") is not None
        and (not coins or str(o["coin"]) in set(coins))
    ]
    if cancels:
        executor.cancel_by_oid(cancels)

    ch = info.clearinghouse_state(account_address)
    target_coins = set(coins) if coins else None
    positions: list[tuple[str, float, float]] = []
    for wrapper in ch.get("assetPositions") or []:
        pos = wrapper.get("position", wrapper) if isinstance(wrapper, Mapping) else {}
        if not isinstance(pos, Mapping):
            continue
        coin = str(pos.get("coin", "")).strip()
        if not coin or (target_coins is not None and coin not in target_coins):
            continue
        szi = float(pos.get("szi", 0.0))
        if abs(szi) <= 1e-12:
            continue
        entry_px = float(pos.get("entryPx") or 100.0)
        positions.append((coin, szi, entry_px))

    if positions:
        sm.on_leg1_submitted(cloid=make_cloid(f"flatten-init:{int(time.time() * 1000)}"))
        sm.on_imbalanced("EMERGENCY_FLATTEN")
        sm.on_unwinding()

    for idx, (coin, szi, entry_px) in enumerate(positions):
        is_buy = szi < 0.0
        spec = ex.specs.get_spec(coin)
        sz_round_digits = max(8, int(spec.sz_decimals))
        abs_sz = round(abs(szi), sz_round_digits)
        min_lot = 10.0 ** (-spec.sz_decimals) if spec.sz_decimals > 0 else 1.0
        settled = False
        last_err = ""
        for attempt in range(max_attempts):
            abs_sz = round(abs_sz, sz_round_digits)
            q_rem = float(quantize_size(abs_sz, spec.sz_decimals))
            if q_rem <= 0.0 or abs_sz <= 1e-12:
                settled = True
                break
            tif = "Alo" if attempt == 0 else "Ioc"
            px = _infer_book_price(info, coin, is_buy, tif=tif, fallback_px=entry_px)
            q_px = float(quantize_price(px, spec.sz_decimals, is_spot=(spec.market_type == "spot")))
            cloid = make_cloid(f"{sm.thesis_id}:{coin}:flatten:{idx}:{attempt}")
            try:
                resp = executor.submit_order(
                    coin=coin,
                    is_buy=is_buy,
                    px=q_px,
                    sz=q_rem,
                    tif=tif,
                    reduce_only=True,
                    cloid=cloid,
                    position_abs_sz=q_rem,
                    user=account_address,
                )
            except (LiveTradingDisabledError, SigningUnavailableError):
                raise
            except Exception as exc:
                last_err = str(exc)
                continue
            st = _extract_first_status(resp)
            if "filled" in st:
                filled_sz = float(st["filled"].get("totalSz", 0.0))
                if filled_sz > 0.0:
                    abs_sz = round(max(0.0, abs_sz - filled_sz), sz_round_digits)
                if abs_sz <= 1e-12 or abs_sz < min_lot * 0.5:
                    settled = True
                    break
                last_err = f"partial_fill remaining={abs_sz:.8g}"
                continue
            if "resting" in st:
                oid = st["resting"].get("oid")
                if oid is not None:
                    try:
                        executor.cancel_by_oid([(coin, int(oid))])
                    except Exception:
                        pass
                try:
                    lookback_start = max(0, int(time.time() * 1000) - 3_600_000)
                    resting_fills = [
                        f
                        for f in info.user_fills_by_time(account_address, start_time_ms=lookback_start)
                        if isinstance(f, Mapping)
                        and (
                            (cloid and str(f.get("cloid", "")) == str(cloid))
                            or (oid is not None and f.get("oid") is not None and str(f.get("oid")) == str(oid))
                        )
                    ]
                    if resting_fills:
                        part_filled = sum(float(f.get("sz", 0.0)) for f in resting_fills)
                        if part_filled > 0.0:
                            abs_sz = round(max(0.0, abs_sz - part_filled), sz_round_digits)
                        if abs_sz <= 1e-12 or abs_sz < min_lot * 0.5:
                            settled = True
                            break
                except Exception:
                    pass
                last_err = "resting"
                continue
            err_msg = str(st.get("error", "")).lower()
            last_err = err_msg or last_err
            if "post only" in err_msg or "immediately matched" in err_msg:
                continue
        if not settled:
            detail = f"Failed to flatten {coin} (remaining={abs_sz:.8g})"
            if last_err:
                detail = f"{detail}: {last_err}"
            sm.on_failed(detail)
            return PairExecutionResult(
                state=sm.state,
                transitions=tuple(sm.transitions),
                state_machine=sm,
                error=sm.last_error,
            )

    sm.on_flat()
    return PairExecutionResult(
        state=sm.state,
        transitions=tuple(sm.transitions),
        state_machine=sm,
    )


flatten_positions_reduce_only = emergency_flatten_pair


def _run_pair_execution_core(
    executor: HyperliquidExecutor,
    *,
    thesis_id: str,
    pair_id: str,
    legs: tuple[str, ...],
    sizes: tuple[float, ...],
    tif: str = "Ioc",
    exit_after_hedge: bool = False,
    account_address: str = "",
    state_dir: Optional[Path | str] = None,
    risk_manager: Optional[Any] = None,
    portfolio_state: Optional[Mapping[str, Any]] = None,
    thesis: Optional[TradeThesis] = None,
) -> PairExecutionResult:
    if len(legs) < 2 or len(legs) != len(sizes):
        raise ValueError(
            f"Execution requires >= 2 matching legs and sizes, got legs={legs!r}, sizes={sizes!r}"
        )
    info = executor.info_client
    specs = executor.specs
    sm = PairExecutionStateMachine(
        thesis_id=thesis_id,
        pair_id=pair_id,
        legs=legs,
        target_sizes=sizes,
    )
    state_path = Path(state_dir) / f"{thesis_id}_state.json" if state_dir is not None else None

    def _persist() -> None:
        if state_path is not None:
            sm.save_atomic(state_path)

    eff_rm = risk_manager if risk_manager is not None else executor.risk_manager
    if eff_rm is not None:
        eff_ps: dict[str, Any] = dict(
            portfolio_state if portfolio_state is not None else (executor.portfolio_state or {})
        )
        if "equity_usd" not in eff_ps:
            try:
                ch = info.clearinghouse_state(account_address or executor.account_address or "")
                eq_val = float((ch.get("marginSummary") or {}).get("accountValue", 0.0))
                if math.isfinite(eq_val) and eq_val > 0.0:
                    eff_ps["equity_usd"] = eq_val
            except Exception:
                pass
        if "specs" not in eff_ps:
            eff_ps["specs"] = specs
        if "ref_prices" not in eff_ps:
            try:
                mids = info.all_mids()
                rp = {
                    c: float(mids[c])
                    for c in legs
                    if c in mids and math.isfinite(float(mids[c])) and float(mids[c]) > 0.0
                }
                if len(rp) == len(legs):
                    eff_ps["ref_prices"] = rp
            except Exception:
                pass

        entry_obj: Any = thesis
        if entry_obj is None:
            rp_map = eff_ps.get("ref_prices") if isinstance(eff_ps.get("ref_prices"), Mapping) else {}
            missing_or_bad: list[str] = []
            leg_prices: list[float] = []
            for c in legs:
                raw_p = rp_map.get(c)
                try:
                    pf = float(raw_p) if raw_p is not None and not isinstance(raw_p, bool) else float("nan")
                except (TypeError, ValueError):
                    pf = float("nan")
                if not (math.isfinite(pf) and pf > 0.0):
                    missing_or_bad.append(str(c))
                else:
                    leg_prices.append(pf)
            if missing_or_bad:
                err_msg = f"RISK_GATE_REJECTED:MISSING_REF_PRICE:{','.join(missing_or_bad)}"
                sm.on_failed(err_msg)
                _persist()
                return PairExecutionResult(
                    state=sm.state,
                    transitions=tuple(sm.transitions),
                    state_machine=sm,
                    error=err_msg,
                )
            est_exp = sum(abs(float(sz)) * pf for sz, pf in zip(sizes, leg_prices))
            entry_obj = TradeThesis(
                thesis_id=thesis_id,
                sleeve_id="executor_direct",
                pair_id=pair_id,
                legs=legs,
                target_sizes=tuple(float(s) for s in sizes),
                hedge_ratio=1.0,
                entry_z=-2.0,
                target_z=0.0,
                stop_z=-3.5,
                time_stop_sec=3600,
                max_exposure_usd=max(1.0, est_exp),
                expected_net_edge_bps=10.0,
                created_ts_ms=int(time.time() * 1000),
            )
        rk = eff_rm.approve_entry(entry_obj, eff_ps)
        if not bool(getattr(rk, "allowed", False)) or str(getattr(rk, "state", "")).upper() == "HALTED":
            breaches = tuple(getattr(rk, "breaches", ()) or ())
            err_msg = f"RISK_GATE_REJECTED:{','.join(breaches) or getattr(rk, 'state', 'BLOCKED')}"
            sm.on_failed(err_msg)
            _persist()
            return PairExecutionResult(
                state=sm.state,
                transitions=tuple(sm.transitions),
                state_machine=sm,
                error=err_msg,
            )

    leg1_coin, leg2_coin = legs[0], legs[1]
    sz1, sz2 = float(sizes[0]), float(sizes[1])
    leg1_is_buy = sz1 > 0.0

    spec1 = specs.get_spec(leg1_coin)
    px1 = _infer_book_price(info, leg1_coin, leg1_is_buy, tif=tif, fallback_px=2000.0)
    q_px1 = float(quantize_price(px1, spec1.sz_decimals, is_spot=(spec1.market_type == "spot")))
    q_sz1 = float(quantize_size(abs(sz1), spec1.sz_decimals))
    c1 = executor.deterministic_cloid(thesis_id, leg1_coin, "B" if leg1_is_buy else "A", role="entry")
    sm.on_leg1_submitted(c1, coin=leg1_coin, target_sz=sz1)
    _persist()

    try:
        r1 = executor.submit_order(
            coin=leg1_coin,
            is_buy=leg1_is_buy,
            px=q_px1,
            sz=q_sz1,
            tif=tif,
            reduce_only=False,
            cloid=c1,
            user=account_address,
        )
    except Exception as exc:
        sm.on_failed(f"LEG1_ERROR:{exc}")
        _persist()
        return PairExecutionResult(
            state=sm.state,
            transitions=tuple(sm.transitions),
            state_machine=sm,
            leg1_cloid=c1,
            error=str(exc),
        )

    st1 = _extract_first_status(r1)
    if "error" in st1:
        sm.on_failed(str(st1["error"]))
        _persist()
        return PairExecutionResult(
            state=sm.state,
            transitions=tuple(sm.transitions),
            state_machine=sm,
            leg1_cloid=c1,
            error=str(st1["error"]),
        )
    if "resting" in st1 and "filled" not in st1:
        _persist()
        return PairExecutionResult(
            state=sm.state,
            transitions=tuple(sm.transitions),
            state_machine=sm,
            leg1_cloid=c1,
        )
    if "filled" not in st1:
        sm.on_failed("LEG1_NO_FILL")
        _persist()
        return PairExecutionResult(
            state=sm.state,
            transitions=tuple(sm.transitions),
            state_machine=sm,
            leg1_cloid=c1,
            error="LEG1_NO_FILL",
        )

    f1 = st1["filled"]
    filled1 = float(f1["totalSz"])
    avg_px1 = float(f1.get("avgPx", q_px1))
    sm.on_leg1_filled(filled1, avg_px=avg_px1, oid=f1.get("oid"))
    _persist()

    filled_entries: list[tuple[str, bool, float, Any, float]] = [
        (leg1_coin, leg1_is_buy, filled1, spec1, avg_px1)
    ]
    fill_ratio = min(1.0, max(0.0, round(filled1 / max(1e-12, q_sz1), 10)))

    c2 = ""
    leg2_submitted_signed = 0.0
    filled2 = 0.0
    leg2_avg_px = 0.0
    leg2_oid: Any = None
    hedge_failed_reason = ""

    for leg_idx in range(1, len(legs)):
        h_coin = legs[leg_idx]
        h_sz = float(sizes[leg_idx])
        h_is_buy = h_sz > 0.0
        spec_h = specs.get_spec(h_coin)
        prop_sz_raw = round(abs(h_sz) * fill_ratio, 8)
        q_sz_h = float(quantize_size(prop_sz_raw, spec_h.sz_decimals))
        px_h = _infer_book_price(info, h_coin, h_is_buy, tif=tif, fallback_px=100.0)
        q_px_h = float(quantize_price(px_h, spec_h.sz_decimals, is_spot=(spec_h.market_type == "spot")))
        ok_h, reason_h, _, _ = validate_order(spec_h, q_px_h, q_sz_h, reduce_only=False)
        role_h = "hedge" if leg_idx == 1 else f"hedge_{leg_idx}"
        c_h = executor.deterministic_cloid(thesis_id, h_coin, "B" if h_is_buy else "A", role=role_h)

        if leg_idx == 1:
            c2 = c_h
            leg2_submitted_signed = math.copysign(q_sz_h, h_sz)
            sm.on_hedging_submitted(c_h, coin=h_coin, target_sz=leg2_submitted_signed)
            _persist()

        if not ok_h:
            hedge_failed_reason = f"LEG{leg_idx + 1}_VALIDATION_FAILED:{reason_h}"
            break

        try:
            r_h = executor.submit_order(
                coin=h_coin,
                is_buy=h_is_buy,
                px=q_px_h,
                sz=q_sz_h,
                tif=tif,
                reduce_only=False,
                cloid=c_h,
                user=account_address,
            )
            st_h = _extract_first_status(r_h)
            if "error" in st_h:
                hedge_failed_reason = str(st_h["error"])
                break
            if "filled" in st_h:
                f_h = st_h["filled"]
                filled_h = float(f_h["totalSz"])
                avg_px_h = float(f_h.get("avgPx", q_px_h))
                if filled_h > 0.0:
                    filled_entries.append((h_coin, h_is_buy, filled_h, spec_h, avg_px_h))
                if leg_idx == 1:
                    filled2 = filled_h
                    leg2_avg_px = avg_px_h
                    leg2_oid = f_h.get("oid")
                eps = max(1e-6, q_sz_h * 1e-5)
                if filled_h < q_sz_h - eps:
                    hedge_failed_reason = f"LEG{leg_idx + 1}_PARTIAL_HEDGE({filled_h}<{q_sz_h})"
                    break
            elif "resting" in st_h:
                oid_h = st_h["resting"].get("oid")
                if oid_h is not None:
                    executor.cancel_by_oid([(h_coin, int(oid_h))])
                hedge_failed_reason = f"LEG{leg_idx + 1}_RESTING_UNFILLED"
                break
            else:
                hedge_failed_reason = f"LEG{leg_idx + 1}_NO_FILL"
                break
        except Exception as exc:
            hedge_failed_reason = str(exc)
            break

    if not hedge_failed_reason:
        sm.on_hedged(filled2, avg_px=leg2_avg_px, oid=leg2_oid)
        _persist()

    if hedge_failed_reason:
        sm.on_imbalanced(hedge_failed_reason)
        unwind_cloid = executor.deterministic_cloid(
            thesis_id, leg1_coin, "A" if leg1_is_buy else "B", role="unwind"
        )
        sm.on_unwinding(cloid=unwind_cloid)
        _persist()

        unwind_errors: list[str] = []
        for u_coin, u_entry_is_buy, u_qty, u_spec, u_fpx in reversed(filled_entries):
            u_is_buy = not u_entry_is_buy
            u_cloid = (
                unwind_cloid
                if u_coin == leg1_coin
                else executor.deterministic_cloid(thesis_id, u_coin, "B" if u_is_buy else "A", role="unwind")
            )
            u_px = _infer_book_price(info, u_coin, u_is_buy, tif="Ioc", fallback_px=u_fpx)
            q_u_px = float(quantize_price(u_px, u_spec.sz_decimals, is_spot=(u_spec.market_type == "spot")))
            try:
                u_resp = executor.submit_order(
                    coin=u_coin,
                    is_buy=u_is_buy,
                    px=q_u_px,
                    sz=u_qty,
                    tif="Ioc",
                    reduce_only=True,
                    cloid=u_cloid,
                    position_abs_sz=u_qty,
                    user=account_address,
                )
                u_st = _extract_first_status(u_resp)
                if "error" in u_st or "filled" not in u_st:
                    err_part = str(u_st.get("error") or ("RESTING" if "resting" in u_st else "NO_FILL"))
                    unwind_errors.append(f"{u_coin}:{err_part}")
                else:
                    u_filled = float(u_st["filled"].get("totalSz", 0.0))
                    eps = max(1e-6, u_qty * 1e-5)
                    if u_filled < u_qty - eps:
                        unwind_errors.append(f"{u_coin}:PARTIAL_UNWIND({u_filled}<{u_qty})")
            except Exception as exc:
                unwind_errors.append(f"{u_coin}:{exc}")

        if unwind_errors:
            err_msg = f"{hedge_failed_reason}; UNWIND_FAILED:{','.join(unwind_errors)}"
            sm.on_failed(err_msg)
            _persist()
            return PairExecutionResult(
                state=sm.state,
                transitions=tuple(sm.transitions),
                state_machine=sm,
                leg1_filled_sz=filled1,
                leg2_submitted_sz=leg2_submitted_signed,
                leg2_filled_sz=filled2,
                leg1_cloid=c1,
                leg2_cloid=c2,
                unwind_cloid=unwind_cloid,
                error=err_msg,
            )

        sm.on_flat()
        _persist()
        return PairExecutionResult(
            state=sm.state,
            transitions=tuple(sm.transitions),
            state_machine=sm,
            leg1_filled_sz=filled1,
            leg2_submitted_sz=leg2_submitted_signed,
            leg2_filled_sz=filled2,
            leg1_cloid=c1,
            leg2_cloid=c2,
            unwind_cloid=unwind_cloid,
            error=hedge_failed_reason,
        )

    if exit_after_hedge:
        sm.on_exiting()
        _persist()
        exit_errors: list[str] = []
        for coin, entry_is_buy, qty, spec_c, fpx in filled_entries:
            is_b = not entry_is_buy
            ex_cloid = executor.deterministic_cloid(thesis_id, coin, "B" if is_b else "A", role="exit")
            ex_px = _infer_book_price(info, coin, is_b, tif="Ioc", fallback_px=fpx)
            q_ex_px = float(quantize_price(ex_px, spec_c.sz_decimals, is_spot=(spec_c.market_type == "spot")))
            try:
                ex_resp = executor.submit_order(
                    coin=coin,
                    is_buy=is_b,
                    px=q_ex_px,
                    sz=qty,
                    tif="Ioc",
                    reduce_only=True,
                    cloid=ex_cloid,
                    position_abs_sz=qty,
                    user=account_address,
                )
                ex_st = _extract_first_status(ex_resp)
                if "error" in ex_st or "filled" not in ex_st:
                    err_part = str(ex_st.get("error") or ("RESTING" if "resting" in ex_st else "NO_FILL"))
                    exit_errors.append(f"{coin}:{err_part}")
                else:
                    ex_filled = float(ex_st["filled"].get("totalSz", 0.0))
                    eps = max(1e-6, qty * 1e-5)
                    if ex_filled < qty - eps:
                        exit_errors.append(f"{coin}:PARTIAL_EXIT({ex_filled}<{qty})")
            except Exception as exc:
                exit_errors.append(f"{coin}:{exc}")

        if exit_errors:
            err_msg = f"EXIT_FAILED:{','.join(exit_errors)}"
            sm.on_failed(err_msg)
            _persist()
            return PairExecutionResult(
                state=sm.state,
                transitions=tuple(sm.transitions),
                state_machine=sm,
                leg1_filled_sz=filled1,
                leg2_submitted_sz=leg2_submitted_signed,
                leg2_filled_sz=filled2,
                leg1_cloid=c1,
                leg2_cloid=c2,
                error=err_msg,
            )

        sm.on_flat()
        _persist()

    return PairExecutionResult(
        state=sm.state,
        transitions=tuple(sm.transitions),
        state_machine=sm,
        leg1_filled_sz=filled1,
        leg2_submitted_sz=leg2_submitted_signed,
        leg2_filled_sz=filled2,
        leg1_cloid=c1,
        leg2_cloid=c2,
    )


def execute_pair_entry(
    *,
    pair_id: str = "ETH-SOL",
    legs: Optional[tuple[str, ...]] = None,
    sizes: Optional[tuple[float, ...]] = None,
    exchange_url: Optional[str] = None,
    info_url: Optional[str] = None,
    tif: str = "Alo",
    state_dir: Optional[Path | str] = None,
    specs: Optional[ExchangeSpecsRegistry] = None,
    account_address: str = "",
    risk_manager: Optional[Any] = None,
    portfolio_state: Optional[Mapping[str, Any]] = None,
) -> PairExecutionResult:
    """Execute coordinated 2-leg pair entry with proportional hedging and imbalance unwind."""
    eff_legs = legs or tuple(p for p in pair_id.split("-") if p) or ("ETH", "SOL")
    eff_sizes = sizes or (0.05, -1.0)
    executor = _executor_from_args(
        exchange_url=exchange_url,
        info_url=info_url,
        specs=specs,
        account_address=account_address,
    )
    thesis_id = f"entry-{pair_id}-{int(time.time() * 1000)}"
    return _run_pair_execution_core(
        executor,
        thesis_id=thesis_id,
        pair_id=pair_id,
        legs=eff_legs,
        sizes=eff_sizes,
        tif=tif,
        exit_after_hedge=False,
        account_address=account_address,
        state_dir=state_dir,
        risk_manager=risk_manager,
        portfolio_state=portfolio_state,
    )


run_pair_execution = execute_pair_entry


def execute_thesis_roundtrip(
    ex: ExchangeClient,
    info: InfoClient,
    thesis: TradeThesis,
    *,
    exit_after_hedge: bool = False,
    account_address: str = "",
    risk_manager: Optional[Any] = None,
    portfolio_state: Optional[Mapping[str, Any]] = None,
) -> PairExecutionResult:
    """Execute a TradeThesis entry (and optional reduce_only exit) with legging recovery."""
    executor = _executor_from_args(
        exchange_client=ex,
        info_client=info,
        account_address=account_address or (ex.account_address or ""),
    )
    return _run_pair_execution_core(
        executor,
        thesis_id=thesis.thesis_id,
        pair_id=thesis.pair_id,
        legs=thesis.legs,
        sizes=thesis.target_sizes,
        tif="Ioc",
        exit_after_hedge=exit_after_hedge,
        account_address=account_address or (ex.account_address or ""),
        risk_manager=risk_manager,
        portfolio_state=portfolio_state,
        thesis=thesis,
    )


execute_pair_thesis = execute_thesis_roundtrip


def execute_with_simulated_crash(
    ex: ExchangeClient,
    info: InfoClient,
    thesis: TradeThesis,
    *,
    journal_path: Path | str,
    state_path: Path | str,
    journal_module: Optional[Any] = None,
    account_address: str = "",
) -> PairExecutionStateMachine:
    """Execute Leg 1 (with 429/500 cloid-preserving retries), fail Leg 2, persist UNWINDING state & crash."""
    eff_acct = str(account_address or ex.account_address or "")
    executor = _executor_from_args(exchange_client=ex, info_client=info, account_address=eff_acct)
    j_cls = getattr(journal_module, "EventJournal", EventJournal) if journal_module is not None else EventJournal
    journal = j_cls(journal_path)

    ch = info.clearinghouse_state(eff_acct)
    start_cash = float((ch.get("marginSummary") or {}).get("accountValue", 0.0))
    if not Path(journal_path).exists() or Path(journal_path).stat().st_size == 0:
        journal.append({"type": "DEPOSIT", "amount_usd": start_cash, "ts_ms": thesis.created_ts_ms})

    leg1_coin = thesis.legs[0]
    leg2_coin = thesis.legs[1]
    sz1 = float(thesis.target_sizes[0])
    sz2 = float(thesis.target_sizes[1])
    leg1_is_buy = sz1 > 0.0
    leg2_is_buy = sz2 > 0.0
    spec1 = ex.specs.get_spec(leg1_coin)
    spec2 = ex.specs.get_spec(leg2_coin)

    sm = PairExecutionStateMachine(
        thesis_id=thesis.thesis_id,
        pair_id=thesis.pair_id,
        legs=thesis.legs,
        target_sizes=thesis.target_sizes,
    )

    leg1_cloid = executor.deterministic_cloid(thesis.thesis_id, leg1_coin, "B" if leg1_is_buy else "A", role="entry")
    sm.on_leg1_submitted(leg1_cloid, coin=leg1_coin, target_sz=sz1)
    sm.save_atomic(state_path)
    journal.append(
        {
            "type": "ORDER_SUBMITTED",
            "thesis_id": thesis.thesis_id,
            "coin": leg1_coin,
            "cloid": leg1_cloid,
            "sz": abs(sz1),
        }
    )

    px1 = _infer_book_price(info, leg1_coin, leg1_is_buy, tif="Ioc", fallback_px=2000.0)
    q_px1 = float(quantize_price(px1, spec1.sz_decimals, is_spot=(spec1.market_type == "spot")))
    q_sz1 = float(quantize_size(abs(sz1), spec1.sz_decimals))
    r1 = executor.submit_order(
        coin=leg1_coin,
        is_buy=leg1_is_buy,
        px=q_px1,
        sz=q_sz1,
        tif="Ioc",
        reduce_only=False,
        cloid=leg1_cloid,
        user=eff_acct,
    )
    st1 = _extract_first_status(r1)
    f1 = st1.get("filled") or {}
    filled1 = float(f1.get("totalSz", q_sz1))
    avg_px1 = float(f1.get("avgPx", q_px1))
    fee1 = filled1 * avg_px1 * ex.specs.fee_schedule.effective_rate(is_spot=(spec1.market_type == "spot"), is_maker=False)

    sm.on_leg1_filled(filled1, avg_px=avg_px1, oid=f1.get("oid"))
    sm.save_atomic(state_path)
    journal.append(
        {
            "type": "FILL",
            "thesis_id": thesis.thesis_id,
            "fill_id": f"{leg1_cloid}:fill1",
            "coin": leg1_coin,
            "side": "B" if leg1_is_buy else "A",
            "sz": filled1,
            "px": avg_px1,
            "fee_usd": fee1,
            "realized_pnl_usd": 0.0,
            "cloid": leg1_cloid,
        }
    )

    # Attempt Leg 2 proportionally
    fill_ratio = min(1.0, max(0.0, round(filled1 / max(1e-12, q_sz1), 10)))
    q_sz2 = float(quantize_size(round(abs(sz2) * fill_ratio, 8), spec2.sz_decimals))
    leg2_cloid = executor.deterministic_cloid(thesis.thesis_id, leg2_coin, "B" if leg2_is_buy else "A", role="hedge")
    sm.on_hedging_submitted(leg2_cloid, coin=leg2_coin, target_sz=math.copysign(q_sz2, sz2))
    sm.save_atomic(state_path)

    leg2_err = ""
    try:
        px2 = _infer_book_price(info, leg2_coin, leg2_is_buy, tif="Ioc", fallback_px=100.0)
        q_px2 = float(quantize_price(px2, spec2.sz_decimals, is_spot=(spec2.market_type == "spot")))
        r2 = executor.submit_order(
            coin=leg2_coin,
            is_buy=leg2_is_buy,
            px=q_px2,
            sz=q_sz2,
            tif="Ioc",
            reduce_only=False,
            cloid=leg2_cloid,
            user=eff_acct,
        )
        st2 = _extract_first_status(r2)
        if "error" in st2:
            leg2_err = str(st2["error"])
    except Exception as exc:
        leg2_err = str(exc)

    unwind_cloid = executor.deterministic_cloid(
        thesis.thesis_id, leg1_coin, "A" if leg1_is_buy else "B", role="unwind"
    )
    sm.on_imbalanced(leg2_err or "LEG2_REJECTED")
    sm.on_unwinding(cloid=unwind_cloid)
    sm.save_atomic(state_path)
    journal.append(
        {
            "type": "LEGGING_IMBALANCED",
            "thesis_id": thesis.thesis_id,
            "reason": leg2_err or "LEG2_REJECTED",
        }
    )
    journal.append(
        {
            "type": "UNWIND_STARTED",
            "thesis_id": thesis.thesis_id,
            "coin": leg1_coin,
            "unwind_cloid": unwind_cloid,
            "unhedged_sz": filled1,
        }
    )
    return sm


run_until_unwind_interrupt = execute_with_simulated_crash


def recover_from_crash(
    ex: ExchangeClient,
    info: InfoClient,
    *,
    account_address: str = "",
    journal_path: Path | str,
    state_path: Path | str,
    journal_module: Optional[Any] = None,
) -> PairExecutionStateMachine:
    """Verify journal, reconcile fills/open orders, and complete unwind without duplicate orders."""
    eff_acct = str(account_address or ex.account_address or "")
    executor = _executor_from_args(exchange_client=ex, info_client=info, account_address=eff_acct)
    j_cls = getattr(journal_module, "EventJournal", EventJournal) if journal_module is not None else EventJournal
    journal = j_cls(journal_path)
    journal.verify_chain(raise_on_error=True)

    sm = PairExecutionStateMachine.load_from_file(state_path)
    journal_events = journal.read_events()
    snap = AccountingLedger.replay_from_journal(journal_path)
    def _is_known_coin(coin_name: str) -> bool:
        try:
            ex.specs.get_spec(coin_name)
            return True
        except Exception:
            return False

    pair_coins = [
        c.strip()
        for c in str(sm.pair_id or "").split("-")
        if c.strip() and not c.strip().isdigit() and _is_known_coin(c.strip())
    ]
    journal_thesis_coins: list[str] = []
    thesis_order_coins: list[str] = []
    thesis_submitted_oids: set[int] = set()
    oid_to_cloid: dict[int, str] = {}
    for sm_oid, sm_cloid in ((sm.leg1_oid, sm.leg1_cloid), (sm.leg2_oid, sm.leg2_cloid)):
        if sm_oid is not None and not isinstance(sm_oid, bool):
            try:
                sm_oid_int = int(sm_oid)
                thesis_submitted_oids.add(sm_oid_int)
                if sm_cloid:
                    oid_to_cloid[sm_oid_int] = str(sm_cloid)
            except (TypeError, ValueError):
                pass
    thesis_submitted_cloids: set[str] = {
        str(c) for c in (sm.leg1_cloid, sm.leg2_cloid, sm.unwind_cloid) if c
    }
    other_thesis_oids: set[int] = set()
    other_thesis_cloids: set[str] = set()
    for ev in journal_events:
        ev_type = str(ev.get("type", "")).strip().upper()
        payload = ev.get("payload") or {}
        if not isinstance(payload, Mapping):
            continue
        ev_thesis = ev.get("thesis_id")
        if ev_thesis is None:
            ev_thesis = payload.get("thesis_id")
        ev_thesis_str = str(ev_thesis or "")

        if ev_type in ("ORDER_CANCELED", "ORDER_FILLED"):
            raw_oid = payload.get("oid")
            if raw_oid is not None:
                try:
                    other_thesis_oids.discard(int(raw_oid))
                except (TypeError, ValueError):
                    pass
            raw_cloid = str(payload.get("cloid", "") or "")
            if raw_cloid:
                other_thesis_cloids.discard(raw_cloid)

        if ev_type not in ("ORDER_SUBMITTED", "FILL"):
            continue

        if sm.thesis_id and ev_thesis_str == str(sm.thesis_id):
            c = str(payload.get("coin", "")).strip()
            if c and abs(float(snap.open_positions.get(c, 0.0))) > 1e-12:
                journal_thesis_coins.append(c)
            if ev_type == "ORDER_SUBMITTED":
                if c:
                    thesis_order_coins.append(c)
                raw_oid = payload.get("oid")
                oid_int: Optional[int] = None
                if raw_oid is not None and not isinstance(raw_oid, bool):
                    try:
                        oid_int = int(raw_oid)
                        thesis_submitted_oids.add(oid_int)
                        other_thesis_oids.discard(oid_int)
                    except (TypeError, ValueError):
                        oid_int = None
                raw_cloid = str(payload.get("cloid", "") or "")
                if raw_cloid:
                    thesis_submitted_cloids.add(raw_cloid)
                    other_thesis_cloids.discard(raw_cloid)
                    if oid_int is not None:
                        oid_to_cloid[oid_int] = raw_cloid
        elif ev_type == "ORDER_SUBMITTED" and ev_thesis_str and ev_thesis_str != str(sm.thesis_id or ""):
            raw_oid = payload.get("oid")
            if raw_oid is not None:
                try:
                    other_thesis_oids.add(int(raw_oid))
                except (TypeError, ValueError):
                    pass
            raw_cloid = str(payload.get("cloid", "") or "")
            if raw_cloid:
                other_thesis_cloids.add(raw_cloid)

    leg1_coin = (
        sm.leg1_coin
        or (sm.legs[0] if sm.legs else "")
        or (pair_coins[0] if pair_coins else "")
        or (journal_thesis_coins[0] if journal_thesis_coins else "")
        or (thesis_order_coins[0] if thesis_order_coins else "")
    )
    coins_to_recover = list(
        dict.fromkeys(
            [c for c in reversed(sm.legs) if c]
            + ([sm.leg2_coin] if sm.leg2_coin else [])
            + list(reversed(pair_coins))
            + journal_thesis_coins
            + ([leg1_coin] if leg1_coin else [])
        )
    )
    cancel_coins = set(coins_to_recover) | set(thesis_order_coins)
    open_orders = info.open_orders(eff_acct)
    cancels: list[tuple[str, int]] = []
    for o in open_orders:
        if not isinstance(o, Mapping) or not o.get("coin") or o.get("oid") is None:
            continue
        o_coin = str(o["coin"])
        o_oid = int(o["oid"])
        o_cloid = str(o.get("cloid", "") or "")
        if (
            o_oid in thesis_submitted_oids
            or (o_cloid and o_cloid in thesis_submitted_cloids)
            or (
                o_coin in cancel_coins
                and o_oid not in other_thesis_oids
                and (not o_cloid or o_cloid not in other_thesis_cloids)
            )
        ):
            cancels.append((o_coin, o_oid))
    if cancels:
        executor.cancel_by_oid(cancels)
        for o_coin, o_oid in cancels:
            journal.append(
                {
                    "type": "ORDER_CANCELED",
                    "thesis_id": sm.thesis_id,
                    "coin": o_coin,
                    "oid": int(o_oid),
                    "reason": "CRASH_RECOVERY_CANCEL",
                }
            )
        journal_events = journal.read_events()

    if sm.state == PairExecutionState.FLAT:
        return sm

    def _ev_belongs_to_this_thesis(ev: Mapping[str, Any]) -> bool:
        p_ev = ev.get("payload") or {}
        ev_tid = ev.get("thesis_id")
        if ev_tid is None and isinstance(p_ev, Mapping):
            ev_tid = p_ev.get("thesis_id")
        ev_tid_s = str(ev_tid or "")
        if sm.thesis_id:
            if ev_tid_s == str(sm.thesis_id):
                return True
            if ev_tid_s and ev_tid_s != str(sm.thesis_id):
                return False
        ev_cloid = str(p_ev.get("cloid", "") or "") if isinstance(p_ev, Mapping) else ""
        if ev_cloid and ev_cloid in thesis_submitted_cloids:
            return True
        raw_ev_oid = p_ev.get("oid") if isinstance(p_ev, Mapping) else None
        if raw_ev_oid is not None:
            try:
                if int(raw_ev_oid) in thesis_submitted_oids:
                    return True
            except (TypeError, ValueError):
                pass
        return not ev_tid_s

    # M5-EX-01: Backfill any exchange fills for this thesis's submitted cloids/oids that occurred
    # before crash prior to journal.append("FILL"), avoiding double-counting legacy uncloided fills.
    if thesis_submitted_cloids or thesis_submitted_oids:
        journal_fill_cloids: set[str] = set()
        journal_fill_ids: set[str] = set()
        journal_fill_tids: set[tuple[str, str]] = set()
        journal_cloid_sz: dict[str, float] = {}
        journal_order_status_sz: dict[tuple[str, str, str], float] = {}
        cloided_untid_sz: dict[tuple[str, str, str], float] = {}
        uncloided_sz: dict[tuple[str, str], float] = {}
        for ev in journal_events:
            if str(ev.get("type", "")).strip().upper() != "FILL":
                continue
            p = ev.get("payload") or {}
            if not isinstance(p, Mapping):
                continue
            fc = str(p.get("cloid", "") or "")
            fid = str(p.get("fill_id", "") or "")
            ftid = p.get("tid")
            f_coin = str(p.get("coin", "")).strip()
            f_side = str(p.get("side", "")).strip().upper()
            try:
                f_sz_val = float(p.get("sz", 0.0))
            except (TypeError, ValueError):
                f_sz_val = 0.0
            if fc:
                journal_fill_cloids.add(fc)
                if f_sz_val > 0.0:
                    journal_cloid_sz[fc] = journal_cloid_sz.get(fc, 0.0) + f_sz_val
            if fid:
                journal_fill_ids.add(fid)
            if fc and ftid is not None:
                journal_fill_tids.add((fc, str(ftid)))
            if (
                fc
                and fid.startswith(f"{fc}:fill:order_status:")
                and f_coin
                and f_side in ("B", "A")
                and f_sz_val > 0.0
            ):
                journal_order_status_sz[(fc, f_coin, f_side)] = (
                    journal_order_status_sz.get((fc, f_coin, f_side), 0.0) + f_sz_val
                )
            if fc and ftid is None and not fid.startswith(f"{fc}:fill:") and f_coin and f_side in ("B", "A") and f_sz_val > 0.0:
                cloided_untid_sz[(fc, f_coin, f_side)] = cloided_untid_sz.get((fc, f_coin, f_side), 0.0) + f_sz_val
            if not fc and _ev_belongs_to_this_thesis(ev):
                if f_coin and f_side in ("B", "A") and f_sz_val > 0.0:
                    uncloided_sz[(f_coin, f_side)] = uncloided_sz.get((f_coin, f_side), 0.0) + f_sz_val

        try:
            ex_fills = list(info.user_fills_by_time(eff_acct, start_time_ms=0) or [])
        except Exception:
            ex_fills = []

        matched_ex_fills: list[Mapping[str, Any]] = []
        seen_ex_cloids: set[str] = set()
        ex_cloid_sz: dict[str, float] = {}
        ex_oid_sz: dict[int, float] = {}
        for ef in ex_fills:
            if not isinstance(ef, Mapping):
                continue
            ef_cloid = str(ef.get("cloid", "") or "")
            ef_oid = ef.get("oid")
            ef_oid_int: Optional[int] = None
            oid_match = False
            if ef_oid is not None and not isinstance(ef_oid, bool):
                try:
                    ef_oid_int = int(ef_oid)
                    oid_match = ef_oid_int in thesis_submitted_oids
                except (TypeError, ValueError):
                    ef_oid_int = None
                    oid_match = False
            if (ef_cloid and ef_cloid in thesis_submitted_cloids) or oid_match:
                matched_ex_fills.append(ef)
                mapped_cloid = ef_cloid or (oid_to_cloid.get(ef_oid_int, "") if ef_oid_int is not None else "")
                try:
                    ex_sz_i = float(ef.get("sz", 0.0))
                except (TypeError, ValueError):
                    ex_sz_i = 0.0
                if math.isfinite(ex_sz_i) and ex_sz_i > 0.0:
                    if mapped_cloid:
                        seen_ex_cloids.add(mapped_cloid)
                        ex_cloid_sz[mapped_cloid] = ex_cloid_sz.get(mapped_cloid, 0.0) + ex_sz_i
                    if oid_match and ef_oid_int is not None:
                        ex_oid_sz[ef_oid_int] = ex_oid_sz.get(ef_oid_int, 0.0) + ex_sz_i

        backfilled_any = False
        cloid_ex_idx: dict[str, int] = {}
        for idx_bf, ef in enumerate(matched_ex_fills):
            ef_cloid_raw = str(ef.get("cloid", "") or "")
            ef_oid_raw = ef.get("oid")
            ef_oid_int_bf: Optional[int] = None
            if ef_oid_raw is not None and not isinstance(ef_oid_raw, bool):
                try:
                    ef_oid_int_bf = int(ef_oid_raw)
                except (TypeError, ValueError):
                    ef_oid_int_bf = None
            ef_cloid = ef_cloid_raw or (oid_to_cloid.get(ef_oid_int_bf, "") if ef_oid_int_bf is not None else "")
            ef_coin = str(ef.get("coin", "")).strip()
            ef_side = str(ef.get("side", "")).strip().upper()
            try:
                ef_sz = float(ef.get("sz", 0.0))
                ef_px = float(ef.get("px", 0.0))
                ef_fee = float(ef.get("fee", 0.0) or 0.0)
            except (TypeError, ValueError):
                continue
            if not ef_coin or ef_side not in ("B", "A") or ef_sz <= 0.0 or ef_px <= 0.0:
                continue
            ef_tid = ef.get("tid")
            if ef_cloid and ef_tid is not None:
                cand_fill_id = f"{ef_cloid}:fill:{ef_tid}"
            elif ef_cloid:
                ef_idx = cloid_ex_idx.get(ef_cloid, 0)
                cloid_ex_idx[ef_cloid] = ef_idx + 1
                cand_fill_id = f"{ef_cloid}:fill:idx{ef_idx}"
            else:
                cand_fill_id = f"ex:{ef.get('oid', idx_bf)}:{ef_tid if ef_tid is not None else idx_bf}"
            if cand_fill_id in journal_fill_ids:
                continue
            if ef_cloid and ef_tid is not None and (ef_cloid, str(ef_tid)) in journal_fill_tids:
                continue
            if ef_cloid:
                avail_cloided_untid = cloided_untid_sz.get((ef_cloid, ef_coin, ef_side), 0.0)
                if avail_cloided_untid >= ef_sz - 1e-9:
                    cloided_untid_sz[(ef_cloid, ef_coin, ef_side)] = max(0.0, avail_cloided_untid - ef_sz)
                    continue
                avail_os_fill = journal_order_status_sz.get((ef_cloid, ef_coin, ef_side), 0.0)
                if avail_os_fill >= ef_sz - 1e-9:
                    journal_order_status_sz[(ef_cloid, ef_coin, ef_side)] = max(0.0, avail_os_fill - ef_sz)
                    continue
            avail_uncloided = uncloided_sz.get((ef_coin, ef_side), 0.0)
            if avail_uncloided >= ef_sz - 1e-9:
                uncloided_sz[(ef_coin, ef_side)] = max(0.0, avail_uncloided - ef_sz)
                continue
            if ef_fee <= 0.0 and _is_known_coin(ef_coin):
                sp_bf = ex.specs.get_spec(ef_coin)
                ef_fee = ef_sz * ef_px * ex.specs.fee_schedule.effective_rate(
                    is_spot=(sp_bf.market_type == "spot"), is_maker=False
                )
            bf_event: dict[str, Any] = {
                "type": "FILL",
                "thesis_id": sm.thesis_id,
                "fill_id": cand_fill_id,
                "coin": ef_coin,
                "side": ef_side,
                "sz": ef_sz,
                "px": ef_px,
                "fee_usd": ef_fee,
                "realized_pnl_usd": 0.0,
                "cloid": ef_cloid,
            }
            if ef_tid is not None:
                bf_event["tid"] = ef_tid
            journal.append(bf_event)
            if ef_cloid:
                journal_fill_cloids.add(ef_cloid)
                journal_cloid_sz[ef_cloid] = journal_cloid_sz.get(ef_cloid, 0.0) + ef_sz
                if ef_tid is not None:
                    journal_fill_tids.add((ef_cloid, str(ef_tid)))
            else:
                uncloided_sz[(ef_coin, ef_side)] = uncloided_sz.get((ef_coin, ef_side), 0.0) + ef_sz
            journal_fill_ids.add(cand_fill_id)
            if ef_coin not in coins_to_recover:
                coins_to_recover.append(ef_coin)
            backfilled_any = True

        # B03: Query order_status even when partial fills exist in journal or user_fills_by_time,
        # backfilling any remaining filled delta (filled_sz - accounted_sz) caused by fill-feed lag.
        for cl in sorted(thesis_submitted_cloids):
            try:
                ost = info.order_status(eff_acct, cl)
            except Exception:
                ost = None
            if isinstance(ost, Mapping) and ost.get("status") == "order":
                ow = ost.get("order") or {}
                if isinstance(ow, Mapping) and str(ow.get("status", "")).strip().lower() == "filled":
                    inner = ow.get("order") if isinstance(ow.get("order"), Mapping) else ow
                    if isinstance(inner, Mapping):
                        f_coin = str(inner.get("coin", "")).strip()
                        f_side = str(inner.get("side", "")).strip().upper()
                        try:
                            f_sz = float(inner.get("origSz") or inner.get("sz") or 0.0)
                            f_px = float(inner.get("avgPx") or inner.get("limitPx") or 0.0)
                        except (TypeError, ValueError):
                            f_sz = 0.0
                            f_px = 0.0
                        if not (f_coin and f_side in ("B", "A") and f_sz > 0.0 and f_px > 0.0):
                            continue
                        ost_oid_raw = inner.get("oid")
                        ost_oid_int: Optional[int] = None
                        if ost_oid_raw is not None and not isinstance(ost_oid_raw, bool):
                            try:
                                ost_oid_int = int(ost_oid_raw)
                            except (TypeError, ValueError):
                                ost_oid_int = None
                        tif_s = str(inner.get("tif", "")).strip().lower()
                        if cl == sm.unwind_cloid and str(sm.last_error or "").startswith("RECOVERY_UNWIND_PARTIAL:"):
                            continue
                        if tif_s == "ioc" and (
                            ex_cloid_sz.get(cl, 0.0) > 0.0
                            or journal_cloid_sz.get(cl, 0.0) > 0.0
                            or (ost_oid_int is not None and ex_oid_sz.get(ost_oid_int, 0.0) > 0.0)
                        ):
                            continue
                        accounted_sz = max(
                            journal_cloid_sz.get(cl, 0.0),
                            ex_cloid_sz.get(cl, 0.0),
                            ex_oid_sz.get(ost_oid_int, 0.0) if ost_oid_int is not None else 0.0,
                        )
                        if accounted_sz <= 1e-12:
                            avail_uncloided = uncloided_sz.get((f_coin, f_side), 0.0)
                            if avail_uncloided >= f_sz - 1e-9:
                                uncloided_sz[(f_coin, f_side)] = max(0.0, avail_uncloided - f_sz)
                                continue
                            if avail_uncloided > 1e-12:
                                accounted_sz = avail_uncloided
                                uncloided_sz[(f_coin, f_side)] = 0.0
                        rem_sz = round(f_sz - accounted_sz, 10)
                        if rem_sz > 1e-12:
                            os_fill_id = f"{cl}:fill:order_status:{round(f_sz, 10)}:{rem_sz}"
                            if os_fill_id in journal_fill_ids:
                                continue
                            os_fee = 0.0
                            if _is_known_coin(f_coin):
                                sp_os = ex.specs.get_spec(f_coin)
                                os_fee = rem_sz * f_px * ex.specs.fee_schedule.effective_rate(
                                    is_spot=(sp_os.market_type == "spot"), is_maker=False
                                )
                            journal.append(
                                {
                                    "type": "FILL",
                                    "thesis_id": sm.thesis_id,
                                    "fill_id": os_fill_id,
                                    "coin": f_coin,
                                    "side": f_side,
                                    "sz": rem_sz,
                                    "px": f_px,
                                    "fee_usd": os_fee,
                                    "realized_pnl_usd": 0.0,
                                    "cloid": cl,
                                }
                            )
                            journal_fill_cloids.add(cl)
                            journal_fill_ids.add(os_fill_id)
                            journal_cloid_sz[cl] = journal_cloid_sz.get(cl, 0.0) + rem_sz
                            if f_coin not in coins_to_recover:
                                coins_to_recover.append(f_coin)
                            backfilled_any = True

        if backfilled_any:
            journal_events = journal.read_events()
            snap = AccountingLedger.replay_from_journal(journal_path)

    # M5-EX-03: Compute thesis-attributed net positions per coin when multiple theses tag FILLs
    thesis_fill_pos: dict[str, float] = {}
    other_thesis_fill_pos: dict[tuple[str, str], float] = {}
    other_thesis_fill_coins: set[str] = set()
    for ev in journal_events:
        if str(ev.get("type", "")).strip().upper() != "FILL":
            continue
        p = ev.get("payload") or {}
        if not isinstance(p, Mapping):
            continue
        ev_tid = ev.get("thesis_id") or p.get("thesis_id")
        fc = str(p.get("coin", "")).strip()
        fs = str(p.get("side", "")).strip().upper()
        try:
            fsz = float(p.get("sz", 0.0))
        except (TypeError, ValueError):
            fsz = 0.0
        if not fc or fs not in ("B", "A") or fsz <= 0.0:
            continue
        signed_sz = fsz if fs == "B" else -fsz
        if sm.thesis_id and str(ev_tid or "") == str(sm.thesis_id):
            thesis_fill_pos[fc] = thesis_fill_pos.get(fc, 0.0) + signed_sz
        elif ev_tid and str(ev_tid) != str(sm.thesis_id or ""):
            ev_tid_str = str(ev_tid)
            other_thesis_fill_coins.add(fc)
            other_thesis_fill_pos[(ev_tid_str, fc)] = other_thesis_fill_pos.get((ev_tid_str, fc), 0.0) + signed_sz

    other_thesis_open_coins: set[str] = {
        c_other for (_tid_other, c_other), pos_other in other_thesis_fill_pos.items() if abs(pos_other) > 1e-12
    }

    positions_to_unwind: list[tuple[str, float]] = []
    for coin in coins_to_recover:
        if coin in other_thesis_fill_coins:
            pos_val = float(thesis_fill_pos.get(coin, 0.0))
        else:
            pos_val = float(snap.open_positions.get(coin, 0.0))
        if abs(pos_val) > 1e-12:
            positions_to_unwind.append((coin, pos_val))

    # Cross-check clearinghouse_state per missing coin so an unjournaled live position is never marked FLAT
    unwound_coins_set: set[str] = {c for c, _ in positions_to_unwind}
    used_clearinghouse_fallback = False
    try:
        ch_rec = info.clearinghouse_state(eff_acct)
    except Exception:
        ch_rec = {}
    for wrapper in (ch_rec.get("assetPositions") or []) if isinstance(ch_rec, Mapping) else []:
        pos = wrapper.get("position", wrapper) if isinstance(wrapper, Mapping) else {}
        if not isinstance(pos, Mapping):
            continue
        ch_coin = str(pos.get("coin", "")).strip()
        try:
            ch_szi = float(pos.get("szi", 0.0))
        except (TypeError, ValueError):
            ch_szi = 0.0
        if (
            ch_coin in coins_to_recover
            and ch_coin not in unwound_coins_set
            and abs(ch_szi) > 1e-12
            and ch_coin not in other_thesis_open_coins
            and abs(float(snap.open_positions.get(ch_coin, 0.0))) <= 1e-12
        ):
            positions_to_unwind.append((ch_coin, ch_szi))
            unwound_coins_set.add(ch_coin)
            used_clearinghouse_fallback = True

    used_leg1_fallback = False
    fallback_leg1_coin = leg1_coin or "ETH"
    if fallback_leg1_coin not in unwound_coins_set and (
        not positions_to_unwind
        or sm.leg2_filled_sz <= 0.0
        or sm.leg1_oid is not None
        or fallback_leg1_coin in thesis_order_coins
    ):
        has_leg1_fills = any(
            str(ev.get("type", "")).strip().upper() == "FILL"
            and str((ev.get("payload") or {}).get("coin", "")).strip() == fallback_leg1_coin
            and _ev_belongs_to_this_thesis(ev)
            for ev in journal_events
        )
        if not has_leg1_fills and sm.leg1_filled_sz > 0.0:
            if not leg1_coin:
                leg1_coin = fallback_leg1_coin
            sign1 = 1.0 if sm.leg1_target_sz >= 0.0 else -1.0
            positions_to_unwind.append((leg1_coin, sign1 * abs(sm.leg1_filled_sz)))
            unwound_coins_set.add(leg1_coin)
            used_leg1_fallback = True

    if positions_to_unwind:
        def _resolve_unwind_cloid(coin: str, is_buy_u: bool, abs_sz_u: float) -> str:
            if coin == leg1_coin and sm.unwind_cloid:
                candidate = str(sm.unwind_cloid)
            else:
                candidate = executor.deterministic_cloid(
                    sm.thesis_id, coin, "B" if is_buy_u else "A", role="unwind"
                )
            already_journaled = any(
                str(ev.get("type", "")).strip().upper() == "FILL"
                and (
                    str((ev.get("payload") or {}).get("fill_id", "")) == f"{candidate}:fill"
                    or str((ev.get("payload") or {}).get("cloid", "")) == str(candidate)
                )
                for ev in journal_events
            )
            if already_journaled:
                candidate = make_cloid(
                    f"{sm.thesis_id}:{coin}:unwind:rem:{round(abs_sz_u, 8)}:{len(journal_events)}"
                )
            return candidate

        first_coin, first_net_pos = positions_to_unwind[0]
        primary_cloid = None
        for u_coin, u_net_pos in positions_to_unwind:
            if u_coin == leg1_coin:
                spec_p = ex.specs.get_spec(u_coin)
                primary_cloid = _resolve_unwind_cloid(
                    u_coin,
                    u_net_pos < 0.0,
                    round(abs(u_net_pos), max(8, int(spec_p.sz_decimals))),
                )
                break
        if primary_cloid is None:
            spec_p = ex.specs.get_spec(first_coin)
            primary_cloid = _resolve_unwind_cloid(
                first_coin,
                first_net_pos < 0.0,
                round(abs(first_net_pos), max(8, int(spec_p.sz_decimals))),
            )

        if sm.state != PairExecutionState.UNWINDING:
            if sm.state == PairExecutionState.INIT:
                sm.on_failed("CRASH_RECOVERY_INIT")
            elif sm.state in (
                PairExecutionState.LEG1_SUBMITTED,
                PairExecutionState.LEG1_FILLED,
                PairExecutionState.HEDGING,
            ):
                sm.on_imbalanced("CRASH_RECOVERY_IMBALANCED")
            sm.on_unwinding(cloid=primary_cloid)
            sm.save_atomic(state_path)
        elif sm.unwind_cloid != primary_cloid:
            sm.unwind_cloid = primary_cloid
            sm.save_atomic(state_path)

        for u_coin, u_net_pos in positions_to_unwind:
            is_buy_unwind = u_net_pos < 0.0
            spec_u = ex.specs.get_spec(u_coin)
            abs_unwind_sz = round(abs(u_net_pos), max(8, int(spec_u.sz_decimals)))
            unwind_cloid = _resolve_unwind_cloid(u_coin, is_buy_unwind, abs_unwind_sz)
            coin_fill_px = next(
                (
                    float((ev.get("payload") or {}).get("px", 0.0))
                    for ev in reversed(journal_events)
                    if str(ev.get("type", "")).strip().upper() == "FILL"
                    and str((ev.get("payload") or {}).get("coin", "")).strip() == u_coin
                    and float((ev.get("payload") or {}).get("px", 0.0)) > 0.0
                ),
                0.0,
            )
            if u_coin == leg1_coin and sm.leg1_avg_px > 0.0:
                fallback_px = sm.leg1_avg_px
            elif u_coin == sm.leg2_coin and sm.leg2_avg_px > 0.0:
                fallback_px = sm.leg2_avg_px
            elif coin_fill_px > 0.0:
                fallback_px = coin_fill_px
            else:
                fallback_px = 2000.0 if u_coin == leg1_coin else 100.0
            unwind_px = _infer_book_price(info, u_coin, is_buy_unwind, tif="Ioc", fallback_px=fallback_px)
            q_px = float(quantize_price(unwind_px, spec_u.sz_decimals, is_spot=(spec_u.market_type == "spot")))

            try:
                resp = executor.submit_idempotent_order(
                    user=eff_acct,
                    coin=u_coin,
                    is_buy=is_buy_unwind,
                    px=q_px,
                    sz=abs_unwind_sz,
                    tif="Ioc",
                    reduce_only=True,
                    cloid=unwind_cloid,
                    position_abs_sz=abs_unwind_sz,
                )
            except Exception as exc:
                sm.on_failed(f"RECOVERY_UNWIND_ERROR:{u_coin}:{exc}")
                sm.save_atomic(state_path)
                return sm

            eps = max(1e-6, abs_unwind_sz * 1e-5)
            if resp.get("deduplicated"):
                existing = resp.get("existing_order") or {}
                ex_order_wrapper = existing.get("order") if isinstance(existing, Mapping) else None
                ex_status = (
                    str(ex_order_wrapper.get("status", "")).strip().lower()
                    if isinstance(ex_order_wrapper, Mapping)
                    else ""
                )
                if ex_status != "filled":
                    sm.on_failed(f"RECOVERY_UNWIND_NOT_FILLED:{u_coin}:{ex_status or 'open'}")
                    sm.save_atomic(state_path)
                    return sm

                target_fill_id = f"{unwind_cloid}:fill"
                has_unwind_fill = any(
                    str(ev.get("type", "")).strip().upper() == "FILL"
                    and (
                        str((ev.get("payload") or {}).get("fill_id", "")) == target_fill_id
                        or str((ev.get("payload") or {}).get("cloid", "")) == str(unwind_cloid)
                    )
                    for ev in journal_events
                )
                filled_u = 0.0
                avg_px_u = q_px
                fee_u: Optional[float] = None
                try:
                    recent_fills = info.user_fills_by_time(eff_acct, start_time_ms=0)
                except Exception:
                    recent_fills = []
                inner = ex_order_wrapper.get("order") if isinstance(ex_order_wrapper, Mapping) else {}
                inner = inner if isinstance(inner, Mapping) else {}
                inner_oid = inner.get("oid")
                matched_fills = [
                    f
                    for f in recent_fills
                    if isinstance(f, Mapping)
                    and (
                        str(f.get("cloid", "")) == str(unwind_cloid)
                        or (inner_oid is not None and f.get("oid") == inner_oid)
                    )
                ]
                if matched_fills:
                    filled_u = sum(float(f.get("sz", 0.0)) for f in matched_fills)
                    if filled_u > 0.0:
                        avg_px_u = (
                            sum(float(f.get("sz", 0.0)) * float(f.get("px", q_px)) for f in matched_fills)
                            / filled_u
                        )
                    fee_u = sum(float(f.get("fee", 0.0)) for f in matched_fills)
                else:
                    filled_u = float(inner.get("origSz", inner.get("sz", 0.0)))
                    avg_px_u = float(inner.get("avgPx") or inner.get("limitPx") or q_px)

                if filled_u <= 0.0:
                    sm.on_failed(f"RECOVERY_DEDUP_ZERO_FILL:{u_coin}")
                    sm.save_atomic(state_path)
                    return sm

                if not has_unwind_fill:
                    eff_fee = (
                        fee_u
                        if fee_u is not None
                        else filled_u
                        * avg_px_u
                        * ex.specs.fee_schedule.effective_rate(
                            is_spot=(spec_u.market_type == "spot"), is_maker=False
                        )
                    )
                    journal.append(
                        {
                            "type": "FILL",
                            "thesis_id": sm.thesis_id,
                            "fill_id": target_fill_id,
                            "coin": u_coin,
                            "side": "B" if is_buy_unwind else "A",
                            "sz": filled_u,
                            "px": avg_px_u,
                            "fee_usd": eff_fee,
                            "cloid": unwind_cloid,
                        }
                    )
                    journal_events = journal.read_events()
                if filled_u < abs_unwind_sz - eps:
                    sm.on_failed(f"RECOVERY_UNWIND_PARTIAL:{u_coin}:{filled_u}<{abs_unwind_sz}")
                    sm.save_atomic(state_path)
                    return sm
            else:
                st = _extract_first_status(resp)
                if "error" in st or "filled" not in st:
                    err_detail = str(st.get("error") or ("RESTING" if "resting" in st else "NO_FILL"))
                    sm.on_failed(f"RECOVERY_UNWIND_FAILED:{u_coin}:{err_detail}")
                    sm.save_atomic(state_path)
                    return sm
                f_u = st["filled"]
                filled_u = float(f_u.get("totalSz", 0.0))
                if filled_u <= 0.0:
                    sm.on_failed(f"RECOVERY_UNWIND_ZERO_FILL:{u_coin}")
                    sm.save_atomic(state_path)
                    return sm
                avg_px_u = float(f_u.get("avgPx") or q_px)
                fee_u = filled_u * avg_px_u * ex.specs.fee_schedule.effective_rate(
                    is_spot=(spec_u.market_type == "spot"), is_maker=False
                )
                journal.append(
                    {
                        "type": "FILL",
                        "thesis_id": sm.thesis_id,
                        "fill_id": f"{unwind_cloid}:fill",
                        "coin": u_coin,
                        "side": "B" if is_buy_unwind else "A",
                        "sz": filled_u,
                        "px": avg_px_u,
                        "fee_usd": fee_u,
                        "cloid": unwind_cloid,
                    }
                )
                journal_events = journal.read_events()
                if filled_u < abs_unwind_sz - eps:
                    sm.on_failed(f"RECOVERY_UNWIND_PARTIAL:{u_coin}:{filled_u}<{abs_unwind_sz}")
                    sm.save_atomic(state_path)
                    return sm

        if not used_leg1_fallback and not used_clearinghouse_fallback:
            post_events = journal.read_events()
            post_thesis_pos: dict[str, float] = {}
            for pev in post_events:
                if str(pev.get("type", "")).strip().upper() != "FILL":
                    continue
                pp = pev.get("payload") or {}
                if not isinstance(pp, Mapping):
                    continue
                pev_tid = pev.get("thesis_id") or pp.get("thesis_id")
                if sm.thesis_id and str(pev_tid or "") == str(sm.thesis_id):
                    pfc = str(pp.get("coin", "")).strip()
                    pfs = str(pp.get("side", "")).strip().upper()
                    try:
                        pfsz = float(pp.get("sz", 0.0))
                    except (TypeError, ValueError):
                        pfsz = 0.0
                    if pfc and pfs in ("B", "A") and pfsz > 0.0:
                        post_thesis_pos[pfc] = post_thesis_pos.get(pfc, 0.0) + (pfsz if pfs == "B" else -pfsz)
            post_snap = AccountingLedger.replay_from_journal(journal_path)
            residual_coins: dict[str, float] = {}
            for c in coins_to_recover:
                rem_c = (
                    float(post_thesis_pos.get(c, 0.0))
                    if c in other_thesis_fill_coins
                    else float(post_snap.open_positions.get(c, 0.0))
                )
                if abs(rem_c) > 1e-9:
                    residual_coins[c] = rem_c
            if residual_coins:
                sm.on_failed(f"RECOVERY_RESIDUAL_OPEN:{residual_coins}")
                sm.save_atomic(state_path)
                return sm

    if sm.state in (PairExecutionState.LEG1_FILLED, PairExecutionState.HEDGING, PairExecutionState.HEDGED):
        if sm.state in (PairExecutionState.LEG1_FILLED, PairExecutionState.HEDGING):
            sm.on_imbalanced("RECOVERY_ALREADY_FLAT")
        sm.on_unwinding()
    sm.on_flat()
    sm.save_atomic(state_path)
    journal.append({"type": "UNWIND_COMPLETED", "thesis_id": sm.thesis_id, "state": sm.state.value})
    return sm


resume_persisted_execution = recover_from_crash


def recover_inflight_execution(
    *,
    pair_id: str,
    cloid: str,
    exchange_url: str,
    info_url: str,
    state_dir: Optional[Path | str] = None,
    user: str = "",
) -> dict[str, Any]:
    """Reconcile an in-flight cloid against /info openOrders & orderStatus without duplicate orders."""
    executor = _executor_from_args(exchange_url=exchange_url, info_url=info_url, account_address=user)
    open_orders = executor.info_client.open_orders(user)
    matched_open = [o for o in open_orders if isinstance(o, Mapping) and str(o.get("cloid", "")) == str(cloid)]
    order_st: Any = None
    try:
        order_st = executor.info_client.order_status(user, cloid)
    except Exception:
        order_st = None

    summary = {
        "pair_id": pair_id,
        "cloid": cloid,
        "deduplicated": bool(matched_open or _is_active_or_filled_order_status(order_st)),
        "open_orders": matched_open,
        "order_status": order_st,
    }
    if state_dir is not None:
        sm = PairExecutionStateMachine(thesis_id=f"rec-{cloid[:10]}", pair_id=pair_id)
        sm.on_leg1_submitted(cloid=cloid)
        sm.save_atomic(Path(state_dir) / f"recovered_{pair_id}.json")
    return summary


resume_from_crash = recover_inflight_execution


def run_journaled_execution_cycle(
    ex: ExchangeClient,
    info: InfoClient,
    *,
    account_address: str,
    journal_path: Path | str,
    journal_module: Optional[Any] = None,
    accounting_module: Optional[Any] = None,
) -> LedgerSnapshot:
    """Execute a live-journaled Alo order lifecycle, verify SHA-256 chain, and return LedgerSnapshot."""
    executor = _executor_from_args(exchange_client=ex, info_client=info, account_address=account_address)
    j_cls = getattr(journal_module, "EventJournal", EventJournal) if journal_module is not None else EventJournal
    acct_cls = (
        getattr(accounting_module, "AccountingLedger", AccountingLedger)
        if accounting_module is not None
        else AccountingLedger
    )

    ch = info.clearinghouse_state(account_address)
    ms = ch.get("marginSummary") or {}
    ex_equity = float(ms.get("accountValue", 0.0))
    ex_upnl = 0.0
    pos_seeds: list[tuple[str, float, float]] = []
    mark_prices: dict[str, float] = {}
    for wrapper in ch.get("assetPositions") or []:
        pos = wrapper.get("position", wrapper) if isinstance(wrapper, Mapping) else {}
        if not isinstance(pos, Mapping):
            continue
        coin = str(pos.get("coin", "")).strip()
        szi = float(pos.get("szi", 0.0))
        entry_px = float(pos.get("entryPx") or 0.0)
        upnl = float(pos.get("unrealizedPnl") or 0.0)
        ex_upnl += upnl
        if coin and abs(szi) > 1e-12:
            pos_seeds.append((coin, szi, entry_px))
            mark_prices[coin] = entry_px + (upnl / szi)

    ex_cash = ex_equity - ex_upnl
    journal = j_cls(journal_path)
    journal.append({"type": "DEPOSIT", "amount_usd": ex_cash})
    for coin, szi, entry_px in pos_seeds:
        journal.append({"type": "POSITION_SEED", "coin": coin, "szi": szi, "entry_px": entry_px})

    # Place and immediately cancel a passive resting Alo order so real /exchange activity is journaled
    coin = "ETH"
    cloid = executor.deterministic_cloid("cycle-01", coin, "B", role="alo_probe")
    px = _infer_book_price(info, coin, True, tif="Alo", fallback_px=1990.0) * 0.95
    spec = ex.specs.get_spec(coin)
    q_px = float(quantize_price(px, spec.sz_decimals))
    resp = executor.submit_order(
        coin=coin,
        is_buy=True,
        px=q_px,
        sz=0.01,
        tif="Alo",
        reduce_only=False,
        cloid=cloid,
        user=account_address,
    )
    st = _extract_first_status(resp)
    resting = st.get("resting") or {}
    oid = resting.get("oid")
    journal.append({"type": "ORDER_SUBMITTED", "coin": coin, "cloid": cloid, "oid": oid, "px": q_px, "sz": 0.01})
    if oid is not None:
        executor.cancel_by_oid([(coin, int(oid))])
        journal.append({"type": "ORDER_CANCELED", "coin": coin, "cloid": cloid, "oid": oid})

    return acct_cls.replay_from_journal(journal_path, mark_prices=mark_prices)


execute_with_journal = run_journaled_execution_cycle

__all__ = [
    "HyperliquidExecutor",
    "PairExecutionResult",
    "check_open_order_wall",
    "close_position_leg",
    "configure_leverage",
    "emergency_flatten_pair",
    "execute_pair_entry",
    "execute_pair_thesis",
    "execute_thesis_roundtrip",
    "execute_with_journal",
    "execute_with_simulated_crash",
    "flatten_positions_reduce_only",
    "guard_open_order_limit",
    "place_quantized_order",
    "recover_from_crash",
    "recover_inflight_execution",
    "resume_from_crash",
    "resume_persisted_execution",
    "run_journaled_execution_cycle",
    "run_pair_execution",
    "run_until_unwind_interrupt",
    "sequence_legs_by_funding",
    "set_leverage",
    "submit_reduce_only_exit",
    "submit_validated_order",
]
