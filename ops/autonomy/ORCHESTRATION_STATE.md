# DOMINUS — Canonical Persistent Orchestration State (`ORCHESTRATION_STATE.md`)

**Last Updated UTC:** `2026-11-18T04:21:38.385012+00:00`  
**Last Completed Cycle:** `CYCLE-0006` (Git HEAD: `f78a519`)  
**Current Phase:** `IDLE_AWAITING_NEXT_6H_OR_EVENT_TRIGGER`  
**Telemetry Source:** `remote_kraken_finland`  
**24/7 Production Services Active (`kraken-finland`):** `True`

---

## 1. Stateless Session Resume Protocol (Read First on Every Run)

Any fresh scheduled or interactive agent resuming Dominus optimization MUST execute:

```powershell
& "C:\Program Files\LibreOffice\program\python.exe" scripts/paa_cli.py autonomy-status
& "C:\Program Files\LibreOffice\program\python.exe" scripts/paa_cli.py autonomy-cycle --sync-remote
```

1. Read `ops/autonomy/ORCHESTRATION_STATE.md`, `IMPROVEMENT_BACKLOG.md`, and `BLOCKERS_AND_DEPENDENCIES.md`.
2. Select the highest-priority `READY` or `CHECKPOINTED` task in `IMPROVEMENT_BACKLOG.md`.
3. Implement, challenge, and verify locally via `& "C:\Program Files\LibreOffice\program\python.exe" -m unittest`.
4. Verify `PermissionGate.inspect_candidate_diff` == `(True, [])` and run `autonomy-cycle` to persist atomic state.

## 2. Live Runtime & Capital Snapshot

- **Total Reconciled Book Equity:** **`$269.828651`**
- **Liquid Free Cash (`pUSD`):** **`$207.890651`**
- **Deployed R0 Capital:** **`$62.94`** (`23.32%` utilization across `2` open position(s))
- **Risk Halt / Accounting Safeguard:** `risk_halt = False` | `accounting_safeguard_active = False`
- **Active & Ready Backlog Queue:** `OPT-007`, `OPT-008`, `OPT-006`
