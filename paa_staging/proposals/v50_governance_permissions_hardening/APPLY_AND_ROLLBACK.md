# Dominus v5.0 Governance & Permissions Hardening Package (`APPLY_AND_ROLLBACK.md`)

**Status:** STAGED ONLY (0 direct edits to `protected_files`; `PermissionGate.inspect_candidate_diff` == `(True, [])`)  
**Policy Authority:** `D-002`, `D-003` (`config/paa_autonomy_config.json:98-115`)

---

## 1. Staged Protected-File Changes Included

| Patch Manifest | Target Protected File | Summary of Staged Change |
| :--- | :--- | :--- |
| `patches/01_permissions_wire_immutable_floors_v50.patch.json` | `src/paa_os/permissions.py` | Wires all remaining `immutable_risk_floors` keys (`max_notional_cap_seed`, `max_stop_equity_risk_seed`, `max_portfolio_exposure_pct_seed`, `max_taker_price_1h`, `max_taker_price_15m`, `max_maker_price_15m`, `max_d1_box_cost_net`, `max_c1_parallel_fok_box_cost_net`, `max_d1_short_tte_box_cost_net`, `min_riskless_hard_ruin_floor_usd`), protects `riskless_hard_ruin_floor_usd` deletion, adds `enable_v8_ws_flash_split_overround`, `enable_pre_split_dual_maker_asks`, `enable_reward_locked_carry_live_bridge` to `lock_false_k`, and blocks paused-vs-live `S2`/`MKR` contradictions. |
| `patches/02_autonomy_config_align_box_floors_v50.patch.json` | `config/paa_autonomy_config.json` | Updates stale `immutable_risk_floors.max_d1_box_cost_net` (`0.985` -> `0.99`) and adds `min_riskless_hard_ruin_floor_usd: 30.0`, `max_c1_parallel_fok_box_cost_net: 0.991`, `max_d1_short_tte_box_cost_net: 0.9925` matching active `v8` strategy bounds. |

---

## 2. Dry-Run Verification (Safe for Autonomous & CI Checks)

```powershell
& "C:\Program Files\LibreOffice\program\python.exe" paa_staging\proposals\v50_governance_permissions_hardening\apply_or_rollback_governance_package.py --verify-dry-run
```

---

## 3. Explicit Human-Owner Apply & Rollback Commands

1. **Apply (human owner shell only; autonomous workers blocked with `SystemExit(77)`):**
   ```powershell
   & "C:\Program Files\LibreOffice\program\python.exe" paa_staging\proposals\v50_governance_permissions_hardening\apply_or_rollback_governance_package.py --apply
   ```
2. **Rollback (restores exact backed-up files atomically):**
   ```powershell
   & "C:\Program Files\LibreOffice\program\python.exe" paa_staging\proposals\v50_governance_permissions_hardening\apply_or_rollback_governance_package.py --rollback
   ```
