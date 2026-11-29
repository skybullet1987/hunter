"""Configuration loading, strict safety validation, and secret isolation."""

from __future__ import annotations

import copy
import json
import math
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Mapping, Optional, Sequence


PIPELINE_ROOT: Path = Path(__file__).resolve().parents[2]
ALLOWED_MODES: tuple[str, ...] = ("read_only_mainnet", "testnet_shadow", "testnet_active")


class ConfigValidationError(ValueError):
    """Raised when Hyperliquid RV configuration violates safety or schema gates."""


@dataclass(frozen=True)
class NetworkEndpointConfig:
    rest_url: str
    ws_url: str
    read_only: bool


@dataclass(frozen=True)
class CredentialsEnvConfig:
    testnet_secret_key: str
    testnet_account_address: str
    mainnet_secret_key: str
    mainnet_account_address: str


@dataclass(frozen=True)
class RateLimitConfig:
    rest_weight_budget_per_min: int
    rest_max_concurrent: int
    rest_request_timeout_sec: float
    rest_max_retries: int
    rest_backoff_base_sec: float
    candle_snapshot_max_bars: int
    funding_history_page_limit: int


@dataclass(frozen=True)
class WebSocketConfig:
    open_timeout_sec: float
    ping_interval_sec: float
    ping_timeout_sec: float
    idle_timeout_sec: float
    compression: Optional[str]
    reconnect_min_sec: float
    reconnect_max_sec: float
    max_subscribed_coins: int
    l2_staleness_sec: float
    ctx_staleness_sec: float
    mid_staleness_sec: float


@dataclass(frozen=True)
class DataQualityConfig:
    max_clock_skew_ms: int
    max_receipt_lag_ms: int
    max_l2_staleness_ms: int
    max_ctx_staleness_ms: int
    reject_crossed_books: bool
    min_daily_notional_volume_usd: float
    max_bar_gap_ratio: float


@dataclass(frozen=True)
class ExchangeRulesConfig:
    min_notional_usd: float
    max_sig_figs: int
    perp_max_decimals: int
    spot_max_decimals: int
    tier0_perp_maker_fee_bps: float
    tier0_perp_taker_fee_bps: float
    tier0_spot_maker_fee_bps: float
    tier0_spot_taker_fee_bps: float
    funding_interval_hours: int


@dataclass(frozen=True)
class CollectorConfig:
    default_intervals: tuple[str, ...]
    default_lookback_days: int
    include_spot_meta: bool
    include_perp_dexs: bool


@dataclass(frozen=True)
class HyperliquidRVConfig:
    schema_version: str
    system_name: str
    mode: str
    live_trading_enabled: bool
    require_explicit_mainnet_authorization: bool
    data_dir: str
    lock_dir: str
    networks: dict[str, NetworkEndpointConfig]
    credentials_env: CredentialsEnvConfig
    rate_limits: RateLimitConfig
    websocket: WebSocketConfig
    data_quality: DataQualityConfig
    exchange_rules: ExchangeRulesConfig
    collector: CollectorConfig
    repo_root: Path
    data_dir_path: Path
    lock_dir_path: Path
    config_path: Optional[Path] = None


@dataclass(frozen=True)
class ResolvedCredentials:
    network: str
    account_address: str
    secret_key: str
    account_env_var: str
    secret_env_var: str

    @property
    def has_secret(self) -> bool:
        return bool(self.secret_key)

    @property
    def is_configured(self) -> bool:
        return bool(self.account_address and self.secret_key)

    def __repr__(self) -> str:
        secret_mask = "***REDACTED***" if self.secret_key else ""
        return (
            f"ResolvedCredentials(network={self.network!r}, "
            f"account_address={self.account_address!r}, "
            f"secret_key={secret_mask!r}, "
            f"account_env_var={self.account_env_var!r}, "
            f"secret_env_var={self.secret_env_var!r})"
        )

    def __str__(self) -> str:
        return self.__repr__()


DEFAULT_CONFIG_DICT: dict[str, Any] = {
    "schema_version": "1.0.0",
    "system_name": "hyperliquid_rv",
    "mode": "testnet_shadow",
    "live_trading_enabled": False,
    "require_explicit_mainnet_authorization": True,
    "data_dir": "data/hyperliquid_rv",
    "lock_dir": "data/hyperliquid_rv/locks",
    "networks": {
        "mainnet": {
            "rest_url": "https://api.hyperliquid.xyz",
            "ws_url": "wss://api.hyperliquid.xyz/ws",
            "read_only": True,
        },
        "testnet": {
            "rest_url": "https://api.hyperliquid-testnet.xyz",
            "ws_url": "wss://api.hyperliquid-testnet.xyz/ws",
            "read_only": False,
        },
    },
    "credentials_env": {
        "testnet_secret_key": "HL_TESTNET_SECRET_KEY",
        "testnet_account_address": "HL_TESTNET_ACCOUNT_ADDRESS",
        "mainnet_secret_key": "HL_SECRET_KEY",
        "mainnet_account_address": "HL_ACCOUNT_ADDRESS",
    },
    "rate_limits": {
        "rest_weight_budget_per_min": 1200,
        "rest_max_concurrent": 4,
        "rest_request_timeout_sec": 15.0,
        "rest_max_retries": 4,
        "rest_backoff_base_sec": 0.5,
        "candle_snapshot_max_bars": 5000,
        "funding_history_page_limit": 500,
    },
    "websocket": {
        "open_timeout_sec": 20.0,
        "ping_interval_sec": 20.0,
        "ping_timeout_sec": 10.0,
        "idle_timeout_sec": 55.0,
        "compression": None,
        "reconnect_min_sec": 1.0,
        "reconnect_max_sec": 15.0,
        "max_subscribed_coins": 45,
        "l2_staleness_sec": 15.0,
        "ctx_staleness_sec": 15.0,
        "mid_staleness_sec": 4.0,
    },
    "data_quality": {
        "max_clock_skew_ms": 5000,
        "max_receipt_lag_ms": 5000,
        "max_l2_staleness_ms": 15000,
        "max_ctx_staleness_ms": 15000,
        "reject_crossed_books": True,
        "min_daily_notional_volume_usd": 100000.0,
        "max_bar_gap_ratio": 0.05,
    },
    "exchange_rules": {
        "min_notional_usd": 10.0,
        "max_sig_figs": 5,
        "perp_max_decimals": 6,
        "spot_max_decimals": 8,
        "tier0_perp_maker_fee_bps": 1.5,
        "tier0_perp_taker_fee_bps": 4.5,
        "tier0_spot_maker_fee_bps": 4.0,
        "tier0_spot_taker_fee_bps": 7.0,
        "funding_interval_hours": 1,
    },
    "collector": {
        "default_intervals": ["15m", "1h", "4h", "1d"],
        "default_lookback_days": 210,
        "include_spot_meta": True,
        "include_perp_dexs": True,
    },
}


def _resolve_path(raw_path: str, root: Path) -> Path:
    p = Path(raw_path)
    return p if p.is_absolute() else (root / p)


def _build_config_from_dict(
    raw: Mapping[str, Any],
    *,
    repo_root: Path,
    config_path: Optional[Path],
) -> HyperliquidRVConfig:
    nets_raw = raw.get("networks") or {}
    networks: dict[str, NetworkEndpointConfig] = {}
    for net_name, net_cfg in nets_raw.items():
        networks[str(net_name)] = NetworkEndpointConfig(
            rest_url=str(net_cfg.get("rest_url", "")),
            ws_url=str(net_cfg.get("ws_url", "")),
            read_only=bool(net_cfg.get("read_only", True)),
        )

    cred_raw = raw.get("credentials_env") or {}
    credentials_env = CredentialsEnvConfig(
        testnet_secret_key=str(cred_raw.get("testnet_secret_key", "")),
        testnet_account_address=str(cred_raw.get("testnet_account_address", "")),
        mainnet_secret_key=str(cred_raw.get("mainnet_secret_key", "")),
        mainnet_account_address=str(cred_raw.get("mainnet_account_address", "")),
    )

    rl_raw = raw.get("rate_limits") or {}
    rate_limits = RateLimitConfig(
        rest_weight_budget_per_min=int(rl_raw.get("rest_weight_budget_per_min", 1200)),
        rest_max_concurrent=int(rl_raw.get("rest_max_concurrent", 4)),
        rest_request_timeout_sec=float(rl_raw.get("rest_request_timeout_sec", 15.0)),
        rest_max_retries=int(rl_raw.get("rest_max_retries", 4)),
        rest_backoff_base_sec=float(rl_raw.get("rest_backoff_base_sec", 0.5)),
        candle_snapshot_max_bars=int(rl_raw.get("candle_snapshot_max_bars", 5000)),
        funding_history_page_limit=int(rl_raw.get("funding_history_page_limit", 500)),
    )

    ws_raw = raw.get("websocket") or {}
    websocket = WebSocketConfig(
        open_timeout_sec=float(ws_raw.get("open_timeout_sec", 20.0)),
        ping_interval_sec=float(ws_raw.get("ping_interval_sec", 20.0)),
        ping_timeout_sec=float(ws_raw.get("ping_timeout_sec", 10.0)),
        idle_timeout_sec=float(ws_raw.get("idle_timeout_sec", 55.0)),
        compression=ws_raw.get("compression", None),
        reconnect_min_sec=float(ws_raw.get("reconnect_min_sec", 1.0)),
        reconnect_max_sec=float(ws_raw.get("reconnect_max_sec", 15.0)),
        max_subscribed_coins=int(ws_raw.get("max_subscribed_coins", 45)),
        l2_staleness_sec=float(ws_raw.get("l2_staleness_sec", 15.0)),
        ctx_staleness_sec=float(ws_raw.get("ctx_staleness_sec", 15.0)),
        mid_staleness_sec=float(ws_raw.get("mid_staleness_sec", 4.0)),
    )

    dq_raw = raw.get("data_quality") or {}
    data_quality = DataQualityConfig(
        max_clock_skew_ms=int(dq_raw.get("max_clock_skew_ms", 5000)),
        max_receipt_lag_ms=int(dq_raw.get("max_receipt_lag_ms", 5000)),
        max_l2_staleness_ms=int(dq_raw.get("max_l2_staleness_ms", 15000)),
        max_ctx_staleness_ms=int(dq_raw.get("max_ctx_staleness_ms", 15000)),
        reject_crossed_books=bool(dq_raw.get("reject_crossed_books", True)),
        min_daily_notional_volume_usd=float(dq_raw.get("min_daily_notional_volume_usd", 100000.0)),
        max_bar_gap_ratio=float(dq_raw.get("max_bar_gap_ratio", 0.05)),
    )

    er_raw = raw.get("exchange_rules") or {}
    exchange_rules = ExchangeRulesConfig(
        min_notional_usd=float(er_raw.get("min_notional_usd", 10.0)),
        max_sig_figs=int(er_raw.get("max_sig_figs", 5)),
        perp_max_decimals=int(er_raw.get("perp_max_decimals", 6)),
        spot_max_decimals=int(er_raw.get("spot_max_decimals", 8)),
        tier0_perp_maker_fee_bps=float(er_raw.get("tier0_perp_maker_fee_bps", 1.5)),
        tier0_perp_taker_fee_bps=float(er_raw.get("tier0_perp_taker_fee_bps", 4.5)),
        tier0_spot_maker_fee_bps=float(er_raw.get("tier0_spot_maker_fee_bps", 4.0)),
        tier0_spot_taker_fee_bps=float(er_raw.get("tier0_spot_taker_fee_bps", 7.0)),
        funding_interval_hours=int(er_raw.get("funding_interval_hours", 1)),
    )

    col_raw = raw.get("collector") or {}
    collector = CollectorConfig(
        default_intervals=tuple(str(x) for x in (col_raw.get("default_intervals") or ("15m", "1h", "4h", "1d"))),
        default_lookback_days=int(col_raw.get("default_lookback_days", 210)),
        include_spot_meta=bool(col_raw.get("include_spot_meta", True)),
        include_perp_dexs=bool(col_raw.get("include_perp_dexs", True)),
    )

    data_dir = str(raw.get("data_dir", "data/hyperliquid_rv"))
    lock_dir = str(raw.get("lock_dir", "data/hyperliquid_rv/locks"))

    return HyperliquidRVConfig(
        schema_version=str(raw.get("schema_version", "1.0.0")),
        system_name=str(raw.get("system_name", "hyperliquid_rv")),
        mode=str(raw.get("mode", "testnet_shadow")),
        live_trading_enabled=bool(raw.get("live_trading_enabled", False)),
        require_explicit_mainnet_authorization=bool(
            raw.get("require_explicit_mainnet_authorization", True)
        ),
        data_dir=data_dir,
        lock_dir=lock_dir,
        networks=networks,
        credentials_env=credentials_env,
        rate_limits=rate_limits,
        websocket=websocket,
        data_quality=data_quality,
        exchange_rules=exchange_rules,
        collector=collector,
        repo_root=repo_root,
        data_dir_path=_resolve_path(data_dir, repo_root),
        lock_dir_path=_resolve_path(lock_dir, repo_root),
        config_path=config_path,
    )


def validate_config(cfg: HyperliquidRVConfig) -> None:
    """Validate configuration schema and non-overridable live-trading safety gates."""
    if cfg.live_trading_enabled is not False:
        raise ConfigValidationError(
            "LIVE_TRADING_NOT_AUTHORIZED: live_trading_enabled must be false"
        )
    if cfg.mode not in ALLOWED_MODES:
        raise ConfigValidationError(
            f"INVALID_MODE: mode={cfg.mode!r} not in {ALLOWED_MODES}"
        )
    if not cfg.require_explicit_mainnet_authorization:
        raise ConfigValidationError(
            "LIVE_AUTH_GATE_DISABLED: require_explicit_mainnet_authorization must be true"
        )

    for required_net in ("mainnet", "testnet"):
        if required_net not in cfg.networks:
            raise ConfigValidationError(f"MISSING_NETWORK: {required_net}")
        net = cfg.networks[required_net]
        if not net.rest_url.startswith("https://"):
            raise ConfigValidationError(
                f"INVALID_REST_URL: {required_net}.rest_url must start with https://"
            )
        if not net.ws_url.startswith("wss://"):
            raise ConfigValidationError(
                f"INVALID_WS_URL: {required_net}.ws_url must start with wss://"
            )

    if cfg.networks["mainnet"].read_only is not True:
        raise ConfigValidationError(
            "MAINNET_WRITE_FORBIDDEN: networks.mainnet.read_only must be true"
        )

    ws = cfg.websocket
    for label, fval in (
        ("websocket.open_timeout_sec", ws.open_timeout_sec),
        ("websocket.ping_interval_sec", ws.ping_interval_sec),
        ("websocket.ping_timeout_sec", ws.ping_timeout_sec),
        ("websocket.idle_timeout_sec", ws.idle_timeout_sec),
        ("websocket.reconnect_min_sec", ws.reconnect_min_sec),
        ("websocket.reconnect_max_sec", ws.reconnect_max_sec),
        ("websocket.l2_staleness_sec", ws.l2_staleness_sec),
        ("websocket.ctx_staleness_sec", ws.ctx_staleness_sec),
        ("websocket.mid_staleness_sec", ws.mid_staleness_sec),
    ):
        if not math.isfinite(fval):
            raise ConfigValidationError(f"NON_FINITE_FLOAT: {label}={fval!r}")
    for label, fval in (
        ("websocket.l2_staleness_sec", ws.l2_staleness_sec),
        ("websocket.ctx_staleness_sec", ws.ctx_staleness_sec),
        ("websocket.mid_staleness_sec", ws.mid_staleness_sec),
    ):
        if fval <= 0.0:
            raise ConfigValidationError(f"INVALID_FLOAT: {label}={fval!r} must be > 0.0")
    if ws.open_timeout_sec < 20.0:
        raise ConfigValidationError(
            f"WS_OPEN_TIMEOUT_TOO_LOW: {ws.open_timeout_sec} < 20.0"
        )
    if ws.ping_timeout_sec <= 0.0:
        raise ConfigValidationError(
            f"WS_PING_TIMEOUT_INVALID: {ws.ping_timeout_sec} <= 0.0"
        )
    if not (0.0 < ws.ping_interval_sec < ws.idle_timeout_sec < 60.0):
        raise ConfigValidationError(
            "WS_HEARTBEAT_INVALID: require 0 < ping_interval_sec < idle_timeout_sec < 60.0"
        )
    if ws.reconnect_min_sec <= 0.0 or ws.reconnect_min_sec > ws.reconnect_max_sec:
        raise ConfigValidationError(
            f"WS_RECONNECT_BOUNDS_INVALID: min={ws.reconnect_min_sec} max={ws.reconnect_max_sec}"
        )
    if ws.compression is not None:
        raise ConfigValidationError(
            f"WS_COMPRESSION_FORBIDDEN: compression must be null/None, got {ws.compression!r}"
        )

    rl = cfg.rate_limits
    for label, fval in (
        ("rate_limits.rest_request_timeout_sec", rl.rest_request_timeout_sec),
        ("rate_limits.rest_backoff_base_sec", rl.rest_backoff_base_sec),
    ):
        if not math.isfinite(fval) or fval <= 0.0:
            raise ConfigValidationError(f"INVALID_FLOAT: {label}={fval!r}")
    dq = cfg.data_quality
    for label, fval in (
        ("data_quality.min_daily_notional_volume_usd", dq.min_daily_notional_volume_usd),
        ("data_quality.max_bar_gap_ratio", dq.max_bar_gap_ratio),
    ):
        if not math.isfinite(fval) or fval < 0.0:
            raise ConfigValidationError(f"INVALID_FLOAT: {label}={fval!r}")
    er = cfg.exchange_rules
    for label, fval in (
        ("exchange_rules.min_notional_usd", er.min_notional_usd),
        ("exchange_rules.tier0_perp_maker_fee_bps", er.tier0_perp_maker_fee_bps),
        ("exchange_rules.tier0_perp_taker_fee_bps", er.tier0_perp_taker_fee_bps),
        ("exchange_rules.tier0_spot_maker_fee_bps", er.tier0_spot_maker_fee_bps),
        ("exchange_rules.tier0_spot_taker_fee_bps", er.tier0_spot_taker_fee_bps),
    ):
        if not math.isfinite(fval):
            raise ConfigValidationError(f"NON_FINITE_FLOAT: {label}={fval!r}")
    if er.min_notional_usd <= 0.0:
        raise ConfigValidationError(
            f"INVALID_FLOAT: exchange_rules.min_notional_usd={er.min_notional_usd!r} must be > 0.0"
        )
    if not (0 < rl.rest_weight_budget_per_min <= 1200):
        raise ConfigValidationError(
            f"RATE_LIMIT_BUDGET_INVALID: {rl.rest_weight_budget_per_min} must be in (0, 1200]"
        )
    if not (0 < rl.funding_history_page_limit <= 500):
        raise ConfigValidationError(
            f"FUNDING_PAGE_LIMIT_INVALID: {rl.funding_history_page_limit} must be in (0, 500]"
        )
    if not (0 < rl.candle_snapshot_max_bars <= 5000):
        raise ConfigValidationError(
            f"CANDLE_MAX_BARS_INVALID: {rl.candle_snapshot_max_bars} must be in (0, 5000]"
        )

    for label, ival, min_val in (
        ("data_quality.max_clock_skew_ms", dq.max_clock_skew_ms, 0),
        ("data_quality.max_receipt_lag_ms", dq.max_receipt_lag_ms, 0),
        ("data_quality.max_l2_staleness_ms", dq.max_l2_staleness_ms, 1),
        ("data_quality.max_ctx_staleness_ms", dq.max_ctx_staleness_ms, 1),
        ("rate_limits.rest_max_concurrent", rl.rest_max_concurrent, 1),
        ("rate_limits.rest_max_retries", rl.rest_max_retries, 0),
        ("websocket.max_subscribed_coins", ws.max_subscribed_coins, 1),
        ("exchange_rules.max_sig_figs", er.max_sig_figs, 1),
        ("exchange_rules.perp_max_decimals", er.perp_max_decimals, 0),
        ("exchange_rules.spot_max_decimals", er.spot_max_decimals, 0),
        ("exchange_rules.funding_interval_hours", er.funding_interval_hours, 1),
    ):
        if isinstance(ival, bool) or not isinstance(ival, int) or ival < min_val:
            raise ConfigValidationError(f"INVALID_INT: {label}={ival!r} must be >= {min_val}")

    for label, dir_str in (("data_dir", cfg.data_dir), ("lock_dir", cfg.lock_dir)):
        cleaned = dir_str.strip()
        if not cleaned or cleaned.startswith("/tmp"):
            raise ConfigValidationError(
                f"INVALID_PATH: {label}={dir_str!r} must be a valid non-/tmp path"
            )


def load_config(
    config_path: Optional[Path | str] = None,
    *,
    env: Optional[Mapping[str, str]] = None,
    repo_root: Optional[Path] = None,
) -> HyperliquidRVConfig:
    """Load, apply non-secret environment overrides, and validate Hyperliquid RV config."""
    active_env = os.environ if env is None else env
    root = Path(repo_root) if repo_root is not None else PIPELINE_ROOT

    resolved_cfg_path: Optional[Path] = None
    if config_path is not None:
        resolved_cfg_path = Path(config_path)
        if not resolved_cfg_path.exists():
            raise FileNotFoundError(f"Config file not found: {resolved_cfg_path}")
        raw: dict[str, Any] = json.loads(resolved_cfg_path.read_text(encoding="utf-8"))
    elif active_env.get("HL_RV_CONFIG_PATH"):
        resolved_cfg_path = Path(active_env["HL_RV_CONFIG_PATH"])
        if not resolved_cfg_path.exists():
            raise FileNotFoundError(f"Config file from HL_RV_CONFIG_PATH not found: {resolved_cfg_path}")
        raw = json.loads(resolved_cfg_path.read_text(encoding="utf-8"))
    else:
        default_path = root / "config" / "hyperliquid_rv_config.json"
        if default_path.exists():
            resolved_cfg_path = default_path
            raw = json.loads(default_path.read_text(encoding="utf-8"))
        else:
            raw = copy.deepcopy(DEFAULT_CONFIG_DICT)

    if active_env.get("HL_RV_MODE"):
        raw["mode"] = str(active_env["HL_RV_MODE"]).strip()
    if active_env.get("HL_RV_DATA_DIR"):
        raw["data_dir"] = str(active_env["HL_RV_DATA_DIR"]).strip()
    if active_env.get("HL_RV_LOCK_DIR"):
        raw["lock_dir"] = str(active_env["HL_RV_LOCK_DIR"]).strip()

    cfg = _build_config_from_dict(raw, repo_root=root, config_path=resolved_cfg_path)
    validate_config(cfg)
    return cfg


def resolve_credentials(
    cfg: HyperliquidRVConfig,
    *,
    network: Literal["testnet", "mainnet"] = "testnet",
    env: Optional[Mapping[str, str]] = None,
) -> ResolvedCredentials:
    """Resolve network credentials without exposing mainnet keys when live trading is off."""
    active_env = os.environ if env is None else env
    if network == "testnet":
        acc_var = cfg.credentials_env.testnet_account_address
        sec_var = cfg.credentials_env.testnet_secret_key
        account_address = str(active_env.get(acc_var, "")).strip()
        secret_key = str(active_env.get(sec_var, "")).strip()
    elif network == "mainnet":
        acc_var = cfg.credentials_env.mainnet_account_address
        sec_var = cfg.credentials_env.mainnet_secret_key
        account_address = str(active_env.get(acc_var, "")).strip()
        # Refuse to surface mainnet signing secret while live_trading_enabled is False
        secret_key = (
            str(active_env.get(sec_var, "")).strip()
            if cfg.live_trading_enabled
            else ""
        )
    else:
        raise ValueError(f"Unsupported network: {network!r}")

    return ResolvedCredentials(
        network=network,
        account_address=account_address,
        secret_key=secret_key,
        account_env_var=acc_var,
        secret_env_var=sec_var,
    )


def read_dotenv_values(
    dotenv_path: Path | str,
    keys: Sequence[str],
) -> dict[str, str]:
    """Read requested key=value pairs from a .env file in-memory without mutating os.environ."""
    p = Path(dotenv_path)
    out: dict[str, str] = {}
    if not p.is_file():
        return out
    wanted = {str(k) for k in keys}
    try:
        for raw_line in p.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k_clean = k.strip()
            if k_clean in wanted:
                v_clean = v.strip()
                if len(v_clean) >= 2 and v_clean[0] == v_clean[-1] and v_clean[0] in ('"', "'"):
                    v_clean = v_clean[1:-1].strip()
                if v_clean:
                    out[k_clean] = v_clean
    except OSError:
        return {}
    return out


def build_testnet_signer(
    secret_key: str,
    *,
    account_address: Optional[str] = None,
    allow_mainnet: bool = False,
) -> Any:
    """Validate secret key format and construct a testnet-only HyperliquidEnvSigner."""
    from src.hyperliquid_rv.exchange.signer import HyperliquidEnvSigner

    return HyperliquidEnvSigner(
        secret_key,
        master_account_address=account_address,
        allow_mainnet=allow_mainnet,
    )


def resolve_testnet_signing_state(
    cfg: HyperliquidRVConfig,
    *,
    env: Optional[Mapping[str, str]] = None,
    dotenv_path: Optional[Path | str] = None,
    account_address_override: Optional[str] = None,
    construct_signer: bool = True,
) -> tuple[ResolvedCredentials, Optional[Any], dict[str, Any]]:
    """Resolve testnet credentials (env -> optional .env) with PAA_SIGNING_DISABLED gating.

    Raises ValueError (secret-free) if a provisioned secret key or account address is malformed.
    """
    validate_config(cfg)
    active_env = os.environ if env is None else env
    signing_disabled = str(active_env.get("PAA_SIGNING_DISABLED", "")).strip() == "1"

    acc_var = cfg.credentials_env.testnet_account_address
    sec_var = cfg.credentials_env.testnet_secret_key

    eff_account = str(account_address_override or "").strip() or str(active_env.get(acc_var, "")).strip()
    eff_secret = "" if signing_disabled else str(active_env.get(sec_var, "")).strip()

    eff_dotenv = Path(dotenv_path) if dotenv_path is not None else (cfg.repo_root / ".env")
    if not signing_disabled and (not eff_account or not eff_secret) and eff_dotenv.is_file():
        dotenv_vals = read_dotenv_values(eff_dotenv, (acc_var, sec_var))
        if not eff_account:
            eff_account = dotenv_vals.get(acc_var, "")
        if not eff_secret:
            eff_secret = dotenv_vals.get(sec_var, "")

    has_account = bool(eff_account)
    has_secret = bool(eff_secret)
    partial_warning = ""
    if has_secret and not has_account:
        partial_warning = "missing_testnet_account_address"
    elif has_account and not has_secret:
        partial_warning = "missing_testnet_secret_key"

    creds = ResolvedCredentials(
        network="testnet",
        account_address=eff_account,
        secret_key=eff_secret,
        account_env_var=acc_var,
        secret_env_var=sec_var,
    )

    signer: Optional[Any] = None
    wallet_mode = "unprovisioned"
    if construct_signer and eff_secret and not signing_disabled:
        from src.hyperliquid_rv.exchange.signer import HyperliquidEnvSigner, validate_eth_address

        if eff_account:
            eff_account = validate_eth_address(eff_account, label=acc_var)
            creds = ResolvedCredentials(
                network="testnet",
                account_address=eff_account,
                secret_key=eff_secret,
                account_env_var=acc_var,
                secret_env_var=sec_var,
            )
        signer = HyperliquidEnvSigner(
            eff_secret,
            master_account_address=eff_account or None,
            allow_mainnet=False,
        )
        wallet_mode = signer.wallet_mode if eff_account else "signer_default_master"
    elif eff_account and construct_signer and not signing_disabled:
        from src.hyperliquid_rv.exchange.signer import validate_eth_address

        eff_account = validate_eth_address(eff_account, label=acc_var)
        creds = ResolvedCredentials(
            network="testnet",
            account_address=eff_account,
            secret_key="",
            account_env_var=acc_var,
            secret_env_var=sec_var,
        )

    diagnostics: dict[str, Any] = {
        "signing_disabled": signing_disabled,
        "has_testnet_account": has_account,
        "has_testnet_secret": has_secret,
        "testnet_credentials_provisioned": bool(has_account and has_secret and not signing_disabled),
        "partial_credentials_warning": partial_warning,
        "signer_ready": signer is not None,
        "signer_address": signer.address if signer is not None else "",
        "wallet_mode": wallet_mode,
    }
    return creds, signer, diagnostics


def paa_canary_health_check() -> bool:
    """PAA DeploymentController canary entrypoint verifying safe config state."""
    from src.hyperliquid_rv.config import load_config as _load_cfg
    from src.hyperliquid_rv.config import validate_config as _validate_cfg

    cfg = _load_cfg()
    _validate_cfg(cfg)
    return cfg.live_trading_enabled is False and cfg.networks["mainnet"].read_only is True
