# Dominus v7 Cross-Venue Protected-File Proposal Package (`APPLY_AND_ROLLBACK.md`)

**Status:** STAGED ONLY (0 direct edits to `protected_files`; `PermissionGate.inspect_candidate_diff` compliant)  
**Target Jurisdiction Mode:** `CA-ON` (`D-002`, `D-008`, `D-011`)  
**Non-Protected Core Already Landed in Candidate Tree:**
- `src/polymarket_research/v7_xv_cross_venue_strategy_engine.py`
- `src/polymarket_research/cross_venue_connectors.py`
- `src/polymarket_research/cross_venue_riskless_shadow.py`
- `src/polymarket_research/cross_venue_l2_and_baskets.py`
- `src/polymarket_research/tradfi_sports_zero_fee_engine.py`
- `src/polymarket_research/v6_restriction_and_capital_allocator.py`
- `tests/test_v7_cross_venue_arb.py`

---

## 1. Staged Protected-File Changes Included

| Patch Manifest | Target Protected File | Summary of Staged Change |
| :--- | :--- | :--- |
| `patches/cross_venue_shadow_deployment_gates_v7.patch.json` | `src/polymarket_research/cross_venue_shadow_deployment_gates.py` | Adds strictly read-only config keys (`KALSHI_PUBLIC_ORACLE_ENABLED`, `BETFAIR_REFERENCE_FEED_URL`, `BETFAIR_COMMISSION_RATE`) to `ALLOWED_SHADOW_ENV_KEYS` and exports `ALL_REFERENCE_ONLY_VENUES` (`kalshi`, `betfair`, `tradfi_sportsbooks`, `derive_xyz`) while keeping every `TRADING` & `CA-ON` execution block 100% enforced. |
| `patches/cross_venue_unblock_and_certification_v7.patch.json` | `src/polymarket_research/cross_venue_unblock_and_certification.py` | Adds non-breaking `REFERENCE_ORACLE_ENDPOINT_MATRIX` documenting keyless read-only oracle endpoints for `kalshi` and `betfair` without changing `VENUE_ENDPOINT_AUTH_MATRIX` keys. |

---

## 2. Dry-Run Verification (Safe for Autonomous & CI Checks)

```powershell
& "C:\Program Files\LibreOffice\program\python.exe" paa_staging\proposals\v7_riskless_maximization\apply_or_rollback_v7_package.py --verify-dry-run
```

Expected result: copies targets to an ephemeral temp directory, applies both patches, AST-parses updated Python code, reverses both patches, and verifies exact SHA-256 round-trip equality (`"dry_run_passed": true`, zero edits to repository files).

---

## 3. Explicit Human-Owner Apply & Rollback Commands

1. **Apply (only if Owner approves adding read-only reference config flags to protected gates):**
   ```powershell
   & "C:\Program Files\LibreOffice\program\python.exe" paa_staging\proposals\v7_riskless_maximization\apply_or_rollback_v7_package.py --apply
   ```
2. **Rollback (reverts exact hunks cleanly back to baseline SHA-256):**
   ```powershell
   & "C:\Program Files\LibreOffice\program\python.exe" paa_staging\proposals\v7_riskless_maximization\apply_or_rollback_v7_package.py --rollback
   ```
