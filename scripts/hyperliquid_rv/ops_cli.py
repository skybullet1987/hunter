"""Operator CLI for Hyperliquid RV status, reconciliation, replay, emergency-halt, and resume (F-14)."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.hyperliquid_rv.config import build_testnet_signer, load_config, read_dotenv_values  # noqa: E402
from src.hyperliquid_rv.exchange.client import LiveTradingDisabledError, SignerProtocol  # noqa: E402
from src.hyperliquid_rv.execution.executor import (  # noqa: E402
    _is_loopback_http,
    _strip_url_suffix,
    _validate_exchange_url_safe,
)
from src.hyperliquid_rv.runtime.engine import (  # noqa: E402
    get_runtime_status,
    perform_emergency_halt,
    perform_reconcile,
    perform_replay,
    perform_resume,
)


def _add_common_flags(p: argparse.ArgumentParser) -> None:
    p.add_argument("--info-url", default=None, help="Hyperliquid /info URL or base URL")
    p.add_argument("--exchange-url", default=None, help="Hyperliquid /exchange URL (testnet/mock only)")
    p.add_argument("--mock-url", default=None, help="MockHyperliquidServer base URL")
    p.add_argument("--state-dir", default=None, help="Directory for runtime state and journal")
    p.add_argument("--journal", default=None, help="Explicit path to SHA-256 JSONL journal")
    p.add_argument("--user", "--account-address", dest="user", default=None, help="Account address")
    p.add_argument("--reason", default="", help="Operator reason for halt/resume")
    p.add_argument("--drift-tol-usd", type=float, default=0.05, help="Reconciliation drift tolerance (USD)")
    p.add_argument("--critical-tol-usd", type=float, default=5.0, help="Reconciliation critical tolerance (USD)")
    p.add_argument("--dry-run", action="store_true", help="Inspect without mutating state or exchange")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="ops_cli.py",
        description="Hyperliquid RV Operator CLI (status, reconcile, emergency-halt, replay, resume)",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    for cmd in ("status", "reconcile", "emergency-halt", "replay", "resume"):
        sp = sub.add_parser(cmd)
        _add_common_flags(sp)
    return parser


def _resolve_urls(args: argparse.Namespace) -> tuple[Optional[str], Optional[str]]:
    info_url = args.info_url
    exchange_url = args.exchange_url
    if args.mock_url:
        base = _strip_url_suffix(args.mock_url, "/info")
        base = _strip_url_suffix(base, "/exchange")
        if not info_url:
            info_url = f"{base}/info"
        if not exchange_url:
            exchange_url = f"{base}/exchange"
    return info_url, exchange_url


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    info_url, exchange_url = _resolve_urls(args)
    signing_disabled = str(os.environ.get("PAA_SIGNING_DISABLED", "")).strip() == "1"

    dotenv_vals: dict[str, str] = {}
    if not signing_disabled:
        dotenv_vals = read_dotenv_values(
            REPO_ROOT / ".env",
            ("HL_TESTNET_ACCOUNT_ADDRESS", "HL_TESTNET_SECRET_KEY"),
        )

    user = str(
        args.user
        if args.user is not None
        else (
            os.environ.get("HL_TESTNET_ACCOUNT_ADDRESS", "").strip()
            or dotenv_vals.get("HL_TESTNET_ACCOUNT_ADDRESS", "")
        )
    ).strip()

    try:
        if args.command == "status":
            res = get_runtime_status(
                state_dir=args.state_dir,
                info_url=info_url,
                journal_path=args.journal,
                account_address=user,
            )
            print(json.dumps(res, sort_keys=True))
            return 0

        if args.command == "reconcile":
            if not info_url:
                print(json.dumps({"error": "reconcile requires --info-url or --mock-url"}), file=sys.stderr)
                return 2
            res = perform_reconcile(
                state_dir=args.state_dir,
                info_url=info_url,
                journal_path=args.journal,
                account_address=user,
                drift_tol_usd=args.drift_tol_usd,
                critical_tol_usd=args.critical_tol_usd,
            )
            print(json.dumps(res, sort_keys=True))
            return 0

        if args.command == "emergency-halt":
            eff_signer: Optional[SignerProtocol] = None
            pre_signer_error: Optional[str] = None
            if exchange_url:
                try:
                    _validate_exchange_url_safe(exchange_url)
                except LiveTradingDisabledError as exc:
                    print(json.dumps({"error": f"LiveTradingDisabledError: {exc}"}), file=sys.stderr)
                    return 2
                if not _is_loopback_http(exchange_url) and not signing_disabled:
                    eff_secret = (
                        os.environ.get("HL_TESTNET_SECRET_KEY", "").strip()
                        or dotenv_vals.get("HL_TESTNET_SECRET_KEY", "")
                    )
                    if eff_secret:
                        try:
                            cfg = load_config(REPO_ROOT / "config" / "hyperliquid_rv_config.json", repo_root=REPO_ROOT)
                            if cfg.live_trading_enabled or not cfg.networks["mainnet"].read_only:
                                raise LiveTradingDisabledError("Mainnet or live trading is strictly disabled")
                            eff_signer = build_testnet_signer(
                                eff_secret,
                                account_address=user or None,
                                allow_mainnet=False,
                            )
                        except LiveTradingDisabledError as exc:
                            print(json.dumps({"error": f"LiveTradingDisabledError: {exc}"}), file=sys.stderr)
                            return 2
                        except Exception as exc:
                            if args.dry_run:
                                print(json.dumps({"error": f"{type(exc).__name__}: {exc}"}), file=sys.stderr)
                                return 2
                            pre_signer_error = f"signer_init_error:{type(exc).__name__}:{exc}"

            res = perform_emergency_halt(
                state_dir=args.state_dir,
                info_url=info_url,
                exchange_url=exchange_url,
                journal_path=args.journal,
                account_address=user,
                reason=args.reason or "operator_emergency_halt",
                dry_run=args.dry_run,
                signer=eff_signer,
            )
            if pre_signer_error:
                errs = list(res.get("cancel_errors") or [])
                errs.insert(0, pre_signer_error)
                res["cancel_errors"] = errs
            if args.dry_run:
                res["signer_ready"] = eff_signer is not None
                res["signer_address"] = getattr(eff_signer, "address", "") if eff_signer is not None else ""
                res["mainnet_blocked"] = True
            print(json.dumps(res, sort_keys=True))
            return 0

        if args.command == "replay":
            res = perform_replay(
                state_dir=args.state_dir,
                journal_path=args.journal,
            )
            print(json.dumps(res, sort_keys=True))
            return 0

        if args.command == "resume":
            res = perform_resume(
                state_dir=args.state_dir,
                info_url=info_url,
                journal_path=args.journal,
                account_address=user,
                reason=args.reason or "operator_resume",
                dry_run=args.dry_run,
            )
            print(json.dumps(res, sort_keys=True))
            return 0

        print(json.dumps({"error": f"Unknown command: {args.command}"}), file=sys.stderr)
        return 2
    except Exception as exc:
        print(json.dumps({"error": f"{type(exc).__name__}: {exc}"}), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
