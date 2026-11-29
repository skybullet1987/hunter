"""Phase 3 Forward Shadow + Testnet Soak CLI entrypoint (pure Python 3.12 stdlib)."""

from __future__ import annotations

from pathlib import Path
import sys
from typing import Optional, Sequence

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.hyperliquid_rv.run_phase5_max_profit_soak import main as _run_main


def main(argv: Optional[Sequence[str]] = None) -> int:
    return _run_main(argv)


if __name__ == "__main__":
    raise SystemExit(main())
