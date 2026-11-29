"""
Opaque-Box E2E Test Suite (`tests/e2e_dominus_suite/`).

Covers Requirement Areas EA1-EA8 across Tiers 1-4 (96 requirement-driven tests)
with zero outbound network calls and strict temporary workspace isolation.
"""

from __future__ import annotations

from pathlib import Path
import sys

REPO_ROOT = Path(__file__).resolve().parents[2]
TESTS_DIR = REPO_ROOT / "tests"
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

import tests  # noqa: F401,E402  # Bootstrap LibreOffice Python 3.12 stdlib shims
