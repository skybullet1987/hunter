"""Bounded Hyperliquid Testnet & Read-Only Mainnet Shadow Soak Runner (F-16)."""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
from pathlib import Path
from typing import Any, Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.hyperliquid_rv.config import (  # noqa: E402
    load_config,
    resolve_testnet_signing_state,
    validate_config,
)
from src.hyperliquid_rv.exchange.client import MAINNET_API_URL, LiveTradingDisabledError  # noqa: E402
from src.hyperliquid_rv.execution.executor import (  # noqa: E402
    _is_loopback_http,
    _strip_url_suffix,
    _validate_exchange_url_safe,
)
from src.hyperliquid_rv.runtime.engine import _atomic_write_json, run_soak_steps  # noqa: E402

_ALLOWED_NETWORKS = frozenset({"testnet_shadow", "testnet", "mock"})


def _check_dotenv_booleans(dotenv_path: Path, keys: Sequence[str]) -> dict[str, bool]:
    present = {k: False for k in keys}
    if not dotenv_path.is_file():
        return present
    try:
        for raw_line in dotenv_path.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            k_clean = k.strip()
            if k_clean in present and bool(v.strip().strip('"').strip("'")):
                present[k_clean] = True
    except OSError:
        pass
    return present


def _read_dotenv_public_value(dotenv_path: Path, key: str) -> str:
    """Read a non-secret public address/identifier value from .env without caching secrets."""
    if not dotenv_path.is_file() or "SECRET" in key.upper() or "KEY" in key.upper():
        return ""
    try:
        for raw_line in dotenv_path.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            if k.strip() == key:
                return v.strip().strip('"').strip("'")
    except OSError:
        pass
    return ""


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="run_shadow_testnet.py",
        description="Run bounded Hyperliquid testnet & read-only mainnet shadow soak (F-16).",
    )
    parser.add_argument(
        "--network",
        default="testnet_shadow",
        help="Execution mode (testnet_shadow, testnet, mock). Mainnet live execution is forbidden.",
    )
    parser.add_argument("--mainnet-info-url", default=None, help="Read-only Mainnet /info URL")
    parser.add_argument("--testnet-url", default=None, help="Hyperliquid Testnet or mock base URL")
    parser.add_argument("--testnet-info-url", default=None, help="Optional explicit Testnet /info URL")
    parser.add_argument("--exchange-url", default=None, help="Optional Testnet or loopback /exchange URL")
    parser.add_argument("--mock-url", default=None, help="MockHyperliquidServer base URL for both /info and /exchange")
    parser.add_argument("--max-steps", type=int, default=None, help="Maximum soak steps to execute (> 0)")
    parser.add_argument("--max-observations", type=int, default=None, help="Alias/cap for max soak observations (> 0)")
    parser.add_argument("--min-observations", type=int, default=10, help="Minimum healthy observations for COMPLETE (>= 0)")
    parser.add_argument("--min-trades", type=int, default=0, help="Minimum trades required for COMPLETE (>= 0)")
    parser.add_argument("--step-interval-sec", type=float, default=0.0, help="Delay between soak steps in seconds (>= 0)")
    parser.add_argument("--coins", default="ETH,SOL", help="Comma-separated perp coins to monitor")
    parser.add_argument("--notional-usd", type=float, default=25.0, help="Per-leg shadow/testnet notional USD (> 0)")
    parser.add_argument("--state-dir", default="data/hyperliquid_rv/soak_state", help="Runtime state directory")
    parser.add_argument("--journal", default=None, help="Optional explicit path to SHA-256 JSONL journal")
    parser.add_argument("--output-json", default="data/hyperliquid_rv/soak_summary.json", help="Output summary JSON path")
    parser.add_argument("--account-address", "--user", dest="account_address", default=None, help="Testnet account address")
    parser.add_argument("--dry-run", action="store_true", help="Validate config/safety gates without running network steps")
    return parser


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    network_norm = str(args.network or "").strip().lower()
    if network_norm not in _ALLOWED_NETWORKS:
        print(
            json.dumps(
                {
                    "error": f"Unsupported or forbidden --network {args.network!r}; "
                    f"allowed: {sorted(_ALLOWED_NETWORKS)}"
                }
            ),
            file=sys.stderr,
        )
        return 2

    if args.max_steps is not None and int(args.max_steps) <= 0:
        print(json.dumps({"error": f"--max-steps must be > 0, got {args.max_steps}"}), file=sys.stderr)
        return 2
    if args.max_observations is not None and int(args.max_observations) <= 0:
        print(json.dumps({"error": f"--max-observations must be > 0, got {args.max_observations}"}), file=sys.stderr)
        return 2
    if int(args.min_observations) < 0:
        print(json.dumps({"error": f"--min-observations must be >= 0, got {args.min_observations}"}), file=sys.stderr)
        return 2
    if int(args.min_trades) < 0:
        print(json.dumps({"error": f"--min-trades must be >= 0, got {args.min_trades}"}), file=sys.stderr)
        return 2
    if not math.isfinite(float(args.step_interval_sec)) or float(args.step_interval_sec) < 0.0:
        print(json.dumps({"error": f"--step-interval-sec must be finite and >= 0, got {args.step_interval_sec}"}), file=sys.stderr)
        return 2
    if not math.isfinite(float(args.notional_usd)) or float(args.notional_usd) <= 0.0:
        print(json.dumps({"error": f"--notional-usd must be finite and > 0, got {args.notional_usd}"}), file=sys.stderr)
        return 2

    if args.max_steps is not None and args.max_observations is not None:
        eff_steps = min(int(args.max_steps), int(args.max_observations))
    elif args.max_observations is not None:
        eff_steps = int(args.max_observations)
    elif args.max_steps is not None:
        eff_steps = int(args.max_steps)
    else:
        eff_steps = 12

    coins = tuple(c.strip() for c in str(args.coins or "").split(",") if c.strip())
    if not coins:
        print(json.dumps({"error": "--coins must specify at least one valid coin"}), file=sys.stderr)
        return 2

    try:
        cfg = load_config(REPO_ROOT / "config" / "hyperliquid_rv_config.json", repo_root=REPO_ROOT)
        validate_config(cfg)
    except Exception as exc:
        print(json.dumps({"error": f"Config validation failed: {type(exc).__name__}: {exc}"}), file=sys.stderr)
        return 2

    if args.mock_url:
        mock_base = _strip_url_suffix(_strip_url_suffix(args.mock_url, "/info"), "/exchange")
        mainnet_info_url = args.mainnet_info_url or f"{mock_base}/info"
        testnet_url = args.testnet_url or mock_base
        exchange_url = args.exchange_url or f"{mock_base}/exchange"
    else:
        mainnet_base = cfg.networks["mainnet"].rest_url.rstrip("/")
        testnet_base = cfg.networks["testnet"].rest_url.rstrip("/")
        mainnet_info_url = args.mainnet_info_url or f"{mainnet_base}/info"
        testnet_url = args.testnet_url or testnet_base
        exchange_url = args.exchange_url

    mainnet_host = MAINNET_API_URL.rstrip("/").lower()
    if exchange_url and exchange_url.strip().lower().startswith(f"{mainnet_host}/exchange"):
        print(json.dumps({"error": "Mainnet /exchange URL is strictly forbidden"}), file=sys.stderr)
        return 2

    if exchange_url:
        try:
            _validate_exchange_url_safe(exchange_url)
        except LiveTradingDisabledError as exc:
            print(json.dumps({"error": str(exc)}), file=sys.stderr)
            return 2

    is_mock_or_loopback = (
        network_norm == "mock"
        or bool(args.mock_url)
        or bool(exchange_url and _is_loopback_http(exchange_url))
        or _is_loopback_http(testnet_url)
    )
    if network_norm == "mock" and not (
        args.mock_url
        or (exchange_url and _is_loopback_http(exchange_url))
        or _is_loopback_http(testnet_url)
    ):
        print(
            json.dumps(
                {
                    "error": "--network mock requires --mock-url or a loopback --testnet-url/--exchange-url"
                }
            ),
            file=sys.stderr,
        )
        return 2

    cli_account = str(args.account_address or "").strip()
    try:
        creds, signer, diag = resolve_testnet_signing_state(
            cfg,
            dotenv_path=REPO_ROOT / ".env",
            account_address_override=cli_account or None,
            construct_signer=not is_mock_or_loopback,
        )
    except (ValueError, LiveTradingDisabledError) as exc:
        print(json.dumps({"error": f"{type(exc).__name__}: {exc}"}), file=sys.stderr)
        return 2

    eff_account = creds.account_address
    testnet_credentials_provisioned = bool(diag["testnet_credentials_provisioned"])
    partial_warning = str(diag.get("partial_credentials_warning", ""))
    eff_signer = signer if testnet_credentials_provisioned else None

    if is_mock_or_loopback:
        expected_execution_mode = "loopback_mock"
        wallet_mode = "loopback_mock"
    elif testnet_credentials_provisioned and eff_signer is not None:
        expected_execution_mode = "live_testnet"
        wallet_mode = str(diag.get("wallet_mode", "master_wallet"))
    else:
        expected_execution_mode = "read_only_unprovisioned"
        wallet_mode = str(diag.get("wallet_mode", "unprovisioned"))

    out_path = Path(args.output_json)
    if args.dry_run:
        dry_summary: dict[str, Any] = {
            "status": "DRY_RUN",
            "network": network_norm,
            "live_trading_enabled": cfg.live_trading_enabled,
            "require_explicit_mainnet_authorization": cfg.require_explicit_mainnet_authorization,
            "mainnet_read_only": cfg.networks["mainnet"].read_only,
            "mainnet_info_url": mainnet_info_url,
            "testnet_url": testnet_url,
            "mainnet_exchange_calls": 0,
            "max_steps": eff_steps,
            "min_observations": int(args.min_observations),
            "min_trades": int(args.min_trades),
            "coins": list(coins),
            "testnet_credentials_provisioned": testnet_credentials_provisioned,
            "signer_ready": bool(diag.get("signer_ready")),
            "signer_address": str(diag.get("signer_address", "")),
            "wallet_mode": wallet_mode,
            "expected_execution_mode": expected_execution_mode,
            "observations_count": 0,
            "trades_count": 0,
        }
        if partial_warning:
            dry_summary["partial_credentials_warning"] = partial_warning
        print(json.dumps(dry_summary, sort_keys=True, indent=2))
        return 0

    try:
        summary = run_soak_steps(
            steps=eff_steps,
            min_observations=int(args.min_observations),
            min_trades=int(args.min_trades),
            mainnet_info_url=mainnet_info_url,
            testnet_url=testnet_url,
            testnet_info_url=args.testnet_info_url,
            exchange_url=exchange_url,
            state_dir=args.state_dir,
            journal_path=args.journal,
            account_address=eff_account,
            coins=coins,
            notional_usd=float(args.notional_usd),
            step_interval_sec=float(args.step_interval_sec),
            signer=eff_signer,
            credentials_provisioned=testnet_credentials_provisioned,
        )
    except LiveTradingDisabledError as exc:
        print(json.dumps({"error": f"LiveTradingDisabledError: {exc}"}), file=sys.stderr)
        return 2
    except Exception as exc:
        print(json.dumps({"error": f"{type(exc).__name__}: {exc}"}), file=sys.stderr)
        return 1

    summary["network"] = network_norm
    summary["live_trading_enabled"] = cfg.live_trading_enabled
    summary["mainnet_read_only"] = cfg.networks["mainnet"].read_only
    summary["coins"] = list(coins)
    summary["max_steps"] = eff_steps
    summary["output_json"] = str(out_path)
    if summary.get("testnet_execution_mode") == "read_only_unprovisioned":
        summary["testnet_order_submission_status"] = (
            "pending_operator_credential_provisioning (no fabricated testnet fills)"
        )
    else:
        summary["testnet_order_submission_status"] = "executed_via_gated_testnet_or_loopback"

    _atomic_write_json(out_path, summary)
    print(json.dumps(summary, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
