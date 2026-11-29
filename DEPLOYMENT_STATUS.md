# Dominus Deployment Status & Runtime Reality Reconciliation

> [!NOTE]
> **Historical Snapshot — Superseded by R3 / `D-010` / `D-016` / `D-017` / `PCL-039` (`2026-11-29`):** Preserved as a historical deployment log (`v5.1`–`v9.0`). Under active `PCL-039`, `<1 MB` / `<990 KB` bundle limits are retired (`D-016`), VM costs are excluded (`$0.00`, `D-017`), `Stage G` cross-venue is retired (`D-013`), and `LP_2A`/`S2`/Domain B are paused/retired.

**Reconciled At:** Initial Baseline `2026-11-11 00:26 UTC` | v5.1 Deploy `07:16 UTC` | Wave 3.1 Deploy `2026-11-12 03:31 UTC` | v6.1.2 Deploy `2026-11-13 03:16 UTC` | v8.0 `SCALE` Deploy `2026-11-15 11:24 UTC` | v8.2 `#73`/`#76` Deploy `18:56:05 UTC` | v8.3 Deploy `21:21:42 UTC` | **v9.0 Pure-Riskless Machine Gun Overhaul Deploy (`2026-11-16 00:19:50 UTC`) & Post-Deploy Sync (`2026-11-16 00:47 UTC`)**  
**Author:** `@infra-release` (v9.0 Phase 2 Step 3 Continuity Update; Prior Baselines by `@live-ops-audit`, `@reliability` & `@ops-release`)  
**Production Host:** `kraken-finland` (`quant-pipeline-finland.europe-north1-b.c.parnasa-498503.internal`, `/home/skybullet1987/quant_pipeline`)  
**Local Workspace:** `C:/Users/Anton/source/repos/Dominus`  
**Post-Deploy Parity (`2026-11-16 00:47 UTC`):** **`346/346` `DEPLOY_MANIFEST` files (`0` diffs)** synced between Windows workspace and `kraken-finland` (including `< 990 KB` LF bundles `polymarket_all_in_one.{py,txt}` = `981,809 B` `87e2e441d088` & `polymarket_alpha124_all_in_one.{py,txt}` = `923,706 B` `8981d70efd0a`, all 4 `tests/test_v9_*.py` suites, and all 5 tracked `systemd/*.service.d/90-v50-tuning.conf` drop-ins); `18` user systemd drop-ins reconciled (`0` `50-cpu-pin.conf` files remaining anywhere under `~/.config/systemd/user/`); **`polymarket-cross-venue-shadow.service` (`PID 1021418`, `21:21:40Z`) 100% un-restarted** (`61.52h` `Stage G` window preserved, `0` Double-Zero incidents).

### 0A-V9.0. Live Post-v9.0 Pure-Riskless Machine Gun & 2-vCPU Priority Fleet (`2026-11-16 00:19–00:47 UTC`)

- **Pre-Deploy Verification & Atomic Rollout (`D-010` / `D-011`):**
  - `@verifier` **`TRACK_VERIFIED` (`#28`):** **`Ran 861 tests in 179.903s — OK (skipped=7)`** across full repository `unittest` discovery (`0` failures, `0` errors).
  - `@verifier` **`PRE_DEPLOY_VERIFIED` (`#36`):** Runtime `exec_module` verified on `< 990 KB` LF bundles (`426` & `655` symbols), `PermissionGate.inspect_candidate_diff == (True, [])` (strict `0`-approval & default), `inspect_config_envelope == (True, [])`, `0/16` protected files touched, `346` manifest files validated.
  - **Live Apply (`00:19:37–00:20:10 UTC`):** `deploy_polymarket_live.py --apply --skip-remote-pytest` backed up to `backups/polymarket_predeploy_20261116_001937.tar.gz` + `backups/systemd_user_dropins_20261116_001937/`, installed `47/346` changed/new manifest files, reconciled `18` user systemd drop-ins (`daemon-reload`), restarted `live-harvester` (`PID 1046237`), `alpha124-shadow` (`PID 1046227`), and `recorder` (`PID 1046222`), and left `cross-venue-shadow` (`PID 1021418`) & `directional-alpha-shadow` (`PID 984031`) **100% untouched**.

| Service / Timer (`systemd --user` on `kraken-finland`) | State / SubState | `MainPID` | Start (`UTC`) | `MemoryCurrent` / `MemoryPeak` | Effective Cgroup Priority & Notes |
| :--- | :--- | ---: | :--- | :--- | :--- |
| `polymarket-live-harvester.service` | `active` / `running` | `1046237` | `00:19:50` | `235,606,016 B` / `268,304,384 B` | **`CPUWeight=2000`, `IOWeight=1000`, `Nice=-10`, `CPUAffinity=` (unpinned)**, `MemoryHigh=750M`, `MemoryMax=950M`, `MemorySwapMax=0`; **`7` FIFO#1 Maker slots (`$90.35`, `34.2%`, `<= $13.00` clips held `889s`)** |
| `polymarket-recorder.service` | `active` / `running` | `1046222` | `00:19:48` | `631,443,456 B` / `631,988,224 B` | **`CPUWeight=60`, `IOWeight=80`, `Nice=5`, `CPUAffinity=` (unpinned)**, `MemoryHigh=650M`, `MemoryMax=750M`, `MemorySwapMax=0` |
| `polymarket-alpha124-shadow.service` | `active` / `running` | `1046227` | `00:19:48` | `815,767,552 B` / `996,409,344 B` | **`CPUWeight=40`, `IOWeight=100`, `Nice=10`, `CPUAffinity=`**, `MemoryMax=1100M`, `MemorySwapMax=0`, `cycle=8026`, `zero_loss_t1000=+$1,040.48` |
| `polymarket-cross-venue-shadow.service` | `active` / `running` | **`1021418`** | `Nov 15 21:21:40` | `133,386,240 B` / `419,950,592 B` | **100% UN-RESTARTED (`NRestarts=0`)**; `MemorySwapMax=0`, `limitless=61.52h`, `polymarket=61.48h`, `0` Double-Zero |
| `polymarket-directional-alpha-shadow.service` | `active` / `running` | **`984031`** | `Nov 15 17:49:48` | `127,082,496 B` / `142,856,192 B` | **100% UN-RESTARTED (`NRestarts=0`)**; `CPUWeight=40`, `Nice=10`, `MemorySwapMax=0` |
| `polymarket-full-throttle-sweep.service` | `inactive` / `dead` (`success`) | `0` | `00:17:15`–`00:24:22` | Peak `209,820,000 B` (`200.1 MiB`) | **`CPUWeight=25`, `IOWeight=25`, `Nice=15`, `CPUAffinity=`**, `MemoryHigh=212M`, `MemoryMax=220M`, `TimeoutStartSec=840`; exported `13` `LP_2A` candidates & [FULL_THROTTLE_DASHBOARD.md](file:///C:/Users/Anton/source/repos/Dominus/FULL_THROTTLE_DASHBOARD.md) |
| `polymarket-recorder-eth.service` & `polymarket-paa-*.service` | `inactive` / `dead` | `0` | `—` | `—` | Reconciled drop-ins live (`recorder-eth` `CPUWeight=60`/`Nice=5`; all `8` `paa-*` units `CPUWeight=25`/`Nice=15`/`MemorySwapMax=0`, `0` `50-cpu-pin.conf` remaining) |

### 0A-V8.3. Historical Post-v8.3 Machine Gun Production Fleet (`2026-11-15 21:21–21:27 UTC`)

- **Pre-Deploy Verification & Atomic Rollout:**
  - `@verifier` **`PRE_DEPLOY_VERIFIED` (`#137`):** `python -m unittest discover -s tests -p "test_v*.py" -v` passed **`833` tests in `211.147s`** (`OK (skipped=7)`), zero `protected_files` (`0/16`) modified (`PermissionGate().inspect_candidate_diff == (True, [])`), `337` manifest files validated, `test_v83_live_ops_audit_fixes` `4/4` passed (`1.176s`).
  - **Live Apply (`#140`, `21:21Z`):** `python scripts/deploy_polymarket_live.py --apply` backed up to `backups/polymarket_predeploy_20261115_212111.tar.gz`, installed **`40/337`** changed manifest files atomically, and verified `deploy_polymarket_live.py --check` -> **`0/337`** drift (`100%` synced after Step B doc sync).
  - **Post-Deploy `polymarket-recorder.service` Restart (`#141`, `21:24:17 UTC`):** Cleanly restarted onto `MainPID=1022305` (`MemoryCurrent=133,705,728 B`, `MemoryPeak=134,033,408 B`, `MemorySwapMax=0`, `CPUAffinity=1`, `CPUWeight=80`, `NRestarts=0`).

| Service / Timer (`systemd --user` on `kraken-finland`) | State / SubState | `MainPID` | Start (`UTC`) | `MemoryCurrent` / `MemoryPeak` | Limits / Notes |
| :--- | :--- | ---: | :--- | :--- | :--- |
| `polymarket-live-harvester.service` | `active` / `running` | `1021426` | `21:21:42` | `231,092,224 B` / `269,770,752 B` | `MemorySwapMax=0`, remote drop-ins (`50-cpu-pin.conf` + `90-v50-tuning.conf`) hold `CPUWeight=400`, `Nice=-5`, `CPUAffinity=0`; `20s` dead-book rotation live (`post=72–83ms`, `sign=0.52–1.15ms`) |
| `polymarket-alpha124-shadow.service` | `active` / `running` | `1021423` | `21:21:40` | `787,824,640 B` / `996,409,344 B` | `MemorySwapMax=0`, `cycle_count=7391`, `closed_total=517`, `promoted=10`, `zero_loss_t1000=$1,033.24` (`253W`) |
| `polymarket-cross-venue-shadow.service` | `active` / `running` | `1021418` | `21:21:40` | `148,086,784 B` / `291,921,920 B` | `MemorySwapMax=0`, `cycles=7312`, `locked_complete_baskets=3842`, `shadow_telemetry.sqlite3` `648.89 MiB`, `0` Double-Zero |
| `polymarket-recorder.service` | `active` / `running` | `1022305` | `21:24:17` | `133,705,728 B` / `134,033,408 B` | `MemorySwapMax=0`, `CPUAffinity=1`, `CPUWeight=80`, restarted cleanly post-deploy (`#141`) |
| `polymarket-directional-alpha-shadow.service` | `active` / `running` | `984031` | `17:49:48` | `62,259,200 B` / `128,577,536 B` | `MemorySwapMax=0`, untouched (`NRestarts=0`) |
| `polymarket-full-throttle-sweep.service` | `inactive` / `dead` (`success`) | `0` | `21:17:18` | Peak `204,718,080 B` (`195.2 MiB`) | Within `220 MiB` cgroup limit; emitted [FULL_THROTTLE_DASHBOARD.md](file:///C:/Users/Anton/source/repos/Dominus/FULL_THROTTLE_DASHBOARD.md) at `21:24:25Z` (`916` candidates, `1200` dormant, `667` rule traps blocked) |
| `polymarket-recorder-eth.service` | `inactive` / `dead` | `0` | `—` | `—` | Repo `systemd/polymarket-recorder-eth.service` hardened (`CPUWeight=250`, `IOWeight=250`, `MemorySwapMax=0`; remote `50-cpu-pin.conf` still overrides inactive `CPUWeight=10000`) |

- **Host RAM, Swap & Clean-Boot Journal Audit (`21:24–21:27 UTC`):**
  - `free -m`: `3,907 MiB` total, `1,748 MiB` used, `1,517 MiB` free, **`2,158 MiB` available** (`Swap: 4,095 MiB total, 0 MiB used`; all trading/shadow/recorder cgroups enforce `MemorySwapMax=0`).
  - `NeedDaemonReload=no`, `NRestarts=0` across all units, **`0` `-p warning..err` journal entries** across `polymarket-live-harvester`, `polymarket-alpha124-shadow`, `polymarket-cross-venue-shadow`, `polymarket-recorder`, and `polymarket-full-throttle-sweep` since `21:21:40 UTC`.
  - [audit_losing_trades.py](file:///C:/Users/Anton/source/repos/Dominus/audit_losing_trades.py) `--check` (`21:25Z`): `status="ALL_GOOD"`, `healthy=True`, `risk_halt=False`, `live_bankroll_usd=$263.94`, `open_positions_count=0`, `closed_positions_count=195`, `uninspected_losses_count=0`, `live_riskless_anomalies_count=0`.

### 0A-V8.2. Live Post-v8.2 `SCALE` & Systemd-Hardened Production Fleet (`systemctl --user show` at `2026-11-15 19:10:20 UTC` — `1,910 MiB` `MemAvailable`, `0 B` Swap Used)

- **Deploy & Pre-Apply Verification:** Prior `18:29:13 UTC` v8.2 rollout (`332/332` manifest items) was followed at `18:56:05 UTC` (`backups/polymarket_predeploy_20261115_185605.tar.gz`) by external deploy of `#73`/`#76` fixes (`_leg_2_never_submitted`, `EMPTY_UNWIND_BID_BOOK`, `ENTRY_OUTCOME_UNKNOWN`, `LP1` `in_play` sports parity); `@verifier` signed `PRE_DEPLOY_VERIFIED` (`#81`: **`800 tests in 164.782s — OK (skipped=7)`**, `PermissionGate.inspect_candidate_diff == (True, [])`, `0/16` protected files touched, `NeedDaemonReload=no`).
- **Drop-In & Root Unit Boundary Notes (Observed Runtime Reality):**
  - `polymarket-cross-venue-shadow.service` runs with effective `MemoryHigh=400M` (`419,430,400`) / `MemoryMax=450M` (`471,859,200`) / `CPUWeight=50` because remote override `~/.config/systemd/user/polymarket-cross-venue-shadow.service.d/90-v50-tuning.conf` takes precedence over the base unit's `512M` stanza; `Stage G` certification window remains intact (`58.56h` `polymarket`, `58.60h` `limitless`, `54.49h` `predict_fun`, `54.34h` `sx_bet`, `14.19h` `forecastex`, `8.24h` `stx_ontario`, **`0` Double-Zero incidents**, `shadow_telemetry.sqlite3 = 636.36 MiB`, `candidate_l2 = 200.51 MiB`, `rss_mb = 201.02 MiB`).
  - All `10` user-scope auxiliary/PAA units (`polymarket-paa-{6h-eval,director,watchdog,weekly-review,daily-report,hourly-opt,monitor,supervisor}.service`, `polymarket-cross-venue-shadow-watchdog.service` w/ `MemoryMax=96M`, and `polymarket-telemetry-compactor.service` w/ `MemoryMax=256M`) report `MemorySwapMax=0`, `NeedDaemonReload=no`, and `NRestarts=0` live via `systemctl --user show` with `Result=success`.
  - Root-scope `/etc/systemd/system/paa-system-supervisor.service` (`root:root`, `MemoryMax=512M`, `MemorySwapMax=infinity`, `ActiveState=inactive`, `Result=success`) requires explicit owner `sudo` `SYS_COPY` of hardened [paa-system-supervisor.service](file:///C:/Users/Anton/source/repos/Dominus/systemd/paa-system-supervisor.service) (cannot be overwritten by non-root user deploy).

| Service / Timer Unit | `ActiveState` / `SubState` | `MainPID` | `NRestarts` | `MemoryCurrent` / `MemoryPeak` | `MemoryHigh` / `MemoryMax` (`MemorySwapMax`) | Notes / Rollback Anchor |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **`polymarket-live-harvester.service`** | `active` (`running`) | **`998146`** | **`0`** | `204.45 MiB` (`228.18 MiB` peak) | `750.0 MiB` / `950.0 MiB` (`0 B`) | Restarted `18:56:18Z`; `0` open pos, `7` CLOB resting orders (`19:11Z`) -> `8` `pending_entry_intents` (`19:12:55Z`) |
| **`polymarket-alpha124-shadow.service`** | `active` (`running`) | **`998140`** | **`0`** | `745.57 MiB` (`950.25 MiB` peak) | `950.0 MiB` / `1,100.0 MiB` (`0 B`) | Restarted `18:56:16Z`; cycle `#6956+` live (`promoted=10`, `zero_loss_pnl=$1,032.56`) |
| **`polymarket-directional-alpha-shadow.service`** | `active` (`running`) | **`984031`** | **`0`** | `102.09 MiB` (`122.62 MiB` peak) | `110.0 MiB` / `140.0 MiB` (`0 B`) | Preserved across deploys (`17:49:48Z`); outside `DEPLOY_MANIFEST` per `#53` |
| **`polymarket-cross-venue-shadow.service`** | `active` (`running`) | **`977921`** | **`0`** | `160.05 MiB` (`400.33 MiB` peak) | `400.0 MiB` / `450.0 MiB` (`0 B`) | Preserved since `17:22:04Z` (`90-v50-tuning.conf`); `0` Double-Zero (`Stage G`) |
| **`polymarket-recorder.service`** | `active` (`running`) | **`619067`** | **`0`** | `186.03 MiB` (`380.75 MiB` peak) | `650.0 MiB` / `750.0 MiB` (`0 B`) | Uptime since `Nov 13 20:25:09Z` |
| **`polymarket-full-throttle-sweep.service`** | `inactive` (`Result=success`) | *(oneshot)* | **`0`** | `197.72 MiB` cgroup peak (`213.56 MiB` Peak RSS) | `195.0 MiB` / `220.0 MiB` (`0 B`) | Post-deploy sweep `19:02:18–19:07:57Z` (`status=0`, `336,873` mkts, `0` false positives) |
| **`polymarket-full-throttle-sweep.timer`** | `active` (`waiting`) | *(timer)* | **`0`** | — | — (`*:02,17,32,47:15`) | [polymarket-full-throttle-sweep.timer](file:///C:/Users/Anton/source/repos/Dominus/systemd/polymarket-full-throttle-sweep.timer) |

### 0A-V8.1. Continuous Live Loss Monitor & Riskless Governance Synchronization (`2026-11-15`)
- **Live Riskless Quarantine Sync:** `enable_s2_twap_lock_live = false` and `enable_wprune1_weather_maker_live = false` enforced across [polymarket_strategy_and_risk.json](file:///C:/Users/Anton/source/repos/Dominus/config/polymarket_strategy_and_risk.json), [holistic_strategy_governance.py](file:///C:/Users/Anton/source/repos/Dominus/src/polymarket_research/holistic_strategy_governance.py) (with all `v8` `riskless_boxes` defaults retained cleanly by `_deep_merge_validated`), and [polymarket_live_harvester.py](file:///C:/Users/Anton/source/repos/Dominus/src/polymarket_research/polymarket_live_harvester.py) (`_maybe_hot_reload_governance` cancels/preempts disabled `S2_RTDS_EXACT_TWAP_INTEGRATOR` and `W_PRUNE1_DEAD_NO_BOND` Maker intents).
- **Pre/Post-Settlement Forensic & Live Invariant Monitor:** [audit_losing_trades.py](file:///C:/Users/Anton/source/repos/Dominus/audit_losing_trades.py) upgraded with `inspect_live_riskless_invariants` and `check_losses` (`RISK_HALT_ACTIVE`, `ACCOUNTING_SAFEGUARD_ACTIVE`, `PAAAccountant`-matched `WALLET_CASH_DISCREPANCY`, `UNTRACKED_OR_SHORTFALL_ONCHAIN_POSITIONS`, `OPEN_POSITION_ANOMALY`, and `QUARANTINED_LIVE_SLEEVE_ACTIVE`, while preserving `D-001` UMA dispute immunity), paired with [SKILL.md](file:///C:/Users/Anton/source/repos/Dominus/.agents/skills/trade-forensics/SKILL.md) and recurring `schedule` monitoring (`D-010` compliant: local Windows `unittest` + `--skip-remote-pytest`).

### 0A-V8. Live Post-v8.0 `SCALE` Pure-Riskless Production Fleet (`systemctl --user show` at `2026-11-15 11:24 UTC` — `1,897 MiB` Available RAM, `0 B` Swap Used)

- **Manifest & Bundle Parity:** **`283/283` `DEPLOY_MANIFEST` files (`0` diffs)** + `<990 KB` LF bundles synced (`backups/polymarket_predeploy_20261115_111621.tar.gz`); `polymarket-live-harvester.service` active in `SCALE` tier (`live_bankroll = $263.695278`, `risk_halt = False`, `audit_losing_trades.py --check == "ALL_GOOD"`, `0` active disputes; `enable_v8_ws_flash_split_overround = false` per `D-005`/`R-02`).
- **Live Oneshot Sweep & Stage G Compaction:** `polymarket-full-throttle-sweep.service` verified (`Result=success`, `ExecMainStatus=0`, `MemoryPeak=207.33 MiB <= 220.0 MiB`, `v8_lp_cover_floor_candidates.json` exported with `20` candidates); offline Stage G SQLite compaction completed (`shadow_telemetry.sqlite3 = 592.36 MiB`, **`100%` of `54.46h` Stage G certification window preserved**).

| Service / Timer Unit | `ActiveState` / `SubState` | `MainPID` | `NRestarts` | `MemoryCurrent` / `MemoryPeak` | `CPUWeight` | `MemoryMax` (`MemorySwapMax`) | Rollback Backup |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **`polymarket-live-harvester.service`** | `active` (`running`) | **`918723`** | **`0`** | `214.12 MiB` (`243.83 MiB` peak) | **`400`** | `950.0 MiB` (`0 B`) | `backups/polymarket_predeploy_20261115_111621.tar.gz` |
| **`polymarket-alpha124-shadow.service`** | `active` (`running`) | **`918720`** | **`0`** | `807.79 MiB` (`895.26 MiB` peak) | **`50`** | **`1100.0 MiB`** (`0 B`) | `backups/polymarket_predeploy_20261115_111621.tar.gz` |
| **`polymarket-recorder.service`** | `active` (`running`) | **`619067`** | **`0`** | `197.79 MiB` (`362.0 MiB` peak) | **`80`** | **`750.0 MiB`** (`0 B`) | `backups/polymarket_predeploy_20261115_111621.tar.gz` |
| **`polymarket-cross-venue-shadow.service`** | `active` (`running`) | **`910901`** | **`1`** | `172.77 MiB` (`400.25 MiB` peak) | **`50`** | **`450.0 MiB`** (`0 B`) | `backups/polymarket_predeploy_20261115_111621.tar.gz` |
| **`polymarket-full-throttle-sweep.service`** | `inactive` (`Result=success`) | *(oneshot)* | **`0`** | `207.33 MiB` cgroup peak | **`40`** | **`220.0 MiB`** (`0 B`) | [polymarket-full-throttle-sweep.service](file:///C:/Users/Anton/source/repos/Dominus/systemd/polymarket-full-throttle-sweep.service) |
| **`polymarket-full-throttle-sweep.timer`** | `active` (`waiting`) | *(timer)* | **`0`** | — | — | — (`*:02,17,32,47:15`) | [polymarket-full-throttle-sweep.timer](file:///C:/Users/Anton/source/repos/Dominus/systemd/polymarket-full-throttle-sweep.timer) |

### 0A-V6.1. Live Post-v6.1 Production Fleet (`systemctl --user show` at `2026-11-13 01:09 UTC` — `2,110.6 MiB` Available RAM, `0 B` Swap Used)

| Service / Timer Unit | `ActiveState` / `Result` | `MainPID` (`01:09Z`) | `NRestarts` | `MemoryCurrent` / `MemoryPeak` | `CPUWeight` | `MemoryMax` (`MemorySwapMax`) | Rollback Backup |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **`polymarket-live-harvester.service`** | `active` (`running`) | **`517031`** | **`0`** | `195.9 MiB` (`230.0 MiB` peak) | **`400`** | `infinity` (`0 B`) | `backups/polymarket_predeploy_20261113_010710.tar.gz` |
| **`polymarket-alpha124-shadow.service`** | `active` (`running`) | **`517024`** | **`0`** | `638.7 MiB` (`950.2 MiB` peak) | **`50`** | **`1,100.0 MiB`** (`0 B`) | `backups/polymarket_predeploy_20261113_010710.tar.gz` |
| **`polymarket-recorder.service`** | `active` (`running`) | **`509852`** | **`5`** | `242.0 MiB` (`327.2 MiB` peak) | **`80`** | **`750.0 MiB`** (`0 B`) | `backups/polymarket_predeploy_20261113_010710.tar.gz` |
| **`polymarket-cross-venue-shadow.service`** | `active` (`running`) | **`517020`** | **`0`** | `142.6 MiB` (`380.6 MiB` peak) | **`50`** | **`450.0 MiB`** (`0 B`) | `backups/polymarket_predeploy_20261113_010710.tar.gz` |
| **`polymarket-full-throttle-sweep.timer`** | `active` (`waiting`) | *(timer)* | **`0`** | — | — | — (`*:02,17,32,47:15`) | [polymarket-full-throttle-sweep.timer](file:///C:/Users/Anton/source/repos/Dominus/systemd/polymarket-full-throttle-sweep.timer) |

### 0A-V6. Historical Post-v6.0 Production Fleet (`systemctl --user show` at `2026-11-12 22:01 UTC` — `1,652.4 MiB` Available RAM, `0 B` Swap Used)

| Service / Timer Unit | `ActiveState` / `Result` | `MainPID` (`22:01Z`) | `NRestarts` | `MemoryCurrent` / `MemoryPeak` | `CPUWeight` | `MemoryMax` (`MemorySwapMax`) | Rollback Backup |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **`polymarket-live-harvester.service`** | `active` (`running`) | **`424220`** | **`0`** | `605.0 MiB` (`605.8 MiB` peak) | **`400`** | `infinity` (`0 B`) | `backups/polymarket_predeploy_20261112_220017.tar.gz` |
| **`polymarket-alpha124-shadow.service`** | `active` (`running`) | **`499383`** | **`0`** | `867.1 MiB` (`867.1 MiB` peak) | **`50`** | **`1,100.0 MiB`** (`0 B`) | `backups/polymarket_predeploy_20261112_220017.tar.gz` |
| **`polymarket-recorder.service`** | `active` (`running`) | **`469477`** | **`4`** | `203.9 MiB` (`312.8 MiB` peak) | **`80`** | **`750.0 MiB`** (`0 B`) | `backups/polymarket_predeploy_20261112_220017.tar.gz` |
| **`polymarket-cross-venue-shadow.service`** | `active` (`running`) | **`499372`** | **`0`** | `95.5 MiB` (`103.6 MiB` peak) | **`50`** | **`450.0 MiB`** (`0 B`) | `backups/polymarket_predeploy_20261112_220017.tar.gz` |
| **`polymarket-full-throttle-sweep.timer`** | `active` (`waiting`) | *(timer)* | **`0`** | — | — | — (`*:02,17,32,47:15`) | [polymarket-full-throttle-sweep.timer](file:///C:/Users/Anton/source/repos/Dominus/systemd/polymarket-full-throttle-sweep.timer) |
| **`polymarket-full-throttle-sweep.service`** | `inactive` (`Result=success`, `status=0`) | *(oneshot)* | **`0`** | `194.2 MiB` cgroup peak | **`40`** (`Nice=12`, `TimeoutStartSec=540`) | **`220.0 MiB`** (`0 B`) | [polymarket-full-throttle-sweep.service](file:///C:/Users/Anton/source/repos/Dominus/systemd/polymarket-full-throttle-sweep.service) |

### 0A-W3. Historical Post-v5.2 Full-Throttle Wave 3.1 Fleet (`systemctl --user show` at `2026-11-12 03:31 UTC` — `1,722.5 MiB` Available RAM, `0 B` Swap Used)

| Service / Timer Unit | `ActiveState` / `Result` | `MainPID` (`03:31Z`) | `NRestarts` | `MemoryCurrent` / `MemoryPeak` | `CPUWeight` | `MemoryMax` (`MemorySwapMax`) | Rollback Backup |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **`polymarket-live-harvester.service`** | `active` (`running`) | **`424220`** | **`0`** | `248.7 MiB` (`253.9 MiB` peak) | **`400`** | `infinity` (`0 B`) | `backups/polymarket_predeploy_20261112_032241.tar.gz` |
| **`polymarket-alpha124-shadow.service`** | `active` (`running`) | **`424065`** | **`0`** | `1,005.1 MiB` (`1,010.5 MiB` peak) | **`50`** | **`1,100.0 MiB`** (`0 B`) | `backups/polymarket_predeploy_20261112_032241.tar.gz` |
| **`polymarket-recorder.service`** | `active` (`running`) | **`422550`** | **`1`** | `215.5 MiB` (`229.6 MiB` peak) | **`80`** | **`750.0 MiB`** (`0 B`) | `backups/polymarket_predeploy_20261112_002215.tar.gz` |
| **`polymarket-cross-venue-shadow.service`** | `active` (`running`) | **`424714`** | **`4`** | `105.2 MiB` (`106.7 MiB` peak) | **`50`** | **`450.0 MiB`** (`0 B`) | `backups/stage_g_shadow_20261111T051929Z.tar.gz` |
| **`polymarket-full-throttle-sweep.timer`** | `active` (`waiting`) | *(timer)* | **`0`** | — | — | — (`*:02,17,32,47:15`) | [polymarket-full-throttle-sweep.timer](file:///C:/Users/Anton/source/repos/Dominus/systemd/polymarket-full-throttle-sweep.timer) |
| **`polymarket-full-throttle-sweep.service`** | `inactive` (`Result=success`, `status=0`) | *(oneshot)* | **`0`** | `191.3–198.3 MiB` cgroup peak | **`40`** (`Nice=12`, `TimeoutStartSec=540`) | **`220.0 MiB`** (`0 B`) | [polymarket-full-throttle-sweep.service](file:///C:/Users/Anton/source/repos/Dominus/systemd/polymarket-full-throttle-sweep.service) |

### 0A. Historical Post-v5.2 Full-Throttle Wave 2 Fleet (`systemctl --user show` at `2026-11-11 22:19 UTC` — `1,377–1,497 MiB` Available RAM, `0 B` Swap Used)

| Service / Timer Unit | `ActiveState` / `Result` | `MainPID` (`22:19Z`) | `NRestarts` | `MemoryCurrent` / `MemoryPeak` | `CPUWeight` | `MemoryMax` (`MemorySwapMax`) | Rollback Backup |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **`polymarket-live-harvester.service`** | `active` (`running`) | **`402046`** | **`0`** | `216.2 MiB` | **`400`** | `infinity` (`0 B`) | `backups/polymarket_predeploy_20261111_220442.tar.gz` |
| **`polymarket-alpha124-shadow.service`** | `active` (`running`) | **`402043`** | **`0`** | `1,073.7 MiB` | **`50`** | **`1,100.0 MiB`** (`0 B`) | `backups/polymarket_predeploy_20261111_214714.tar.gz` |
| **`polymarket-recorder.service`** | `active` (`running`) | **`399830`** | **`0`** | `149.3 MiB` | **`80`** | **`750.0 MiB`** (`0 B`) | `backups/polymarket_predeploy_20261111_213439.tar.gz` |
| **`polymarket-cross-venue-shadow.service`** | `active` (`running`) | **`385723`** | **`1`** | `399.9 MiB` | **`50`** | **`450.0 MiB`** (`0 B`) | `backups/stage_g_shadow_20261111T051929Z.tar.gz` |
| **`polymarket-full-throttle-sweep.timer`** | `active` (`waiting`) | *(timer)* | **`0`** | — | — | — (`*:02,17,32,47:15`) | [polymarket-full-throttle-sweep.timer](file:///C:/Users/Anton/source/repos/Dominus/systemd/polymarket-full-throttle-sweep.timer) |
| **`polymarket-full-throttle-sweep.service`** | `inactive` (`Result=success`, `status=0`) | *(oneshot)* | **`0`** | `96.72 MiB` RSS / **`179.9 MiB` cgroup peak** | **`40`** (`Nice=12`) | **`220.0 MiB`** (`0 B`) | [polymarket-full-throttle-sweep.service](file:///C:/Users/Anton/source/repos/Dominus/systemd/polymarket-full-throttle-sweep.service) |

### 0. Historical Post-v5.1 Production Fleet (`systemctl --user show` at `2026-11-11 07:16 UTC` — `1,686 MiB` Available RAM, `0 B` Swap Used)

| Service Unit | `ActiveState` | `MainPID` (`07:16Z`) | `NRestarts` | `MemoryCurrent` | `CPUWeight` | `MemoryMax` | Rollback Backup |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **`polymarket-live-harvester.service`** | `active` (`running`) | **`330785`** | **`0`** | `230.7 MiB` | **`400`** | `infinity` | `backups/polymarket_predeploy_20261111_071346.tar.gz` |
| **`polymarket-recorder.service`** | `active` (`running`) | **`307221`** | **`0`** | `217.6 MiB` | **`80`** | **`750.0 MiB`** | `data/backups/live_harvester_state_pre_v51.json` |
| **`polymarket-alpha124-shadow.service`** | `active` (`running`) | **`330779`** | **`0`** | `884.0 MiB` | **`50`** | **`1,100.0 MiB`** | `data/polymarket/paa/live_backups/v50_owner_control_package/` |
| **`polymarket-cross-venue-shadow.service`** | `active` (`running`) | **`330775`** | **`0`** | `182.5 MiB` | **`50`** | **`450.0 MiB`** | `backups/stage_g_shadow_20261111T051929Z.tar.gz` (`6/6` intl venues `HEALTHY`) |

---

## 1. Systemd Service Runtime Reality (`kraken-finland`)

> [!IMPORTANT]
> **User-Scope Systemd Architecture:** All Dominus daemons and timers run under **user-scope systemd** (`/home/skybullet1987/.config/systemd/user/`, queried via `XDG_RUNTIME_DIR=/run/user/1001 systemctl --user`). Querying system-scope `systemctl` without `--user` returns `Unit ... could not be found` (`ActiveState=inactive`, `MainPID=0`).

### 1.1 Core Trading, Shadow & Telemetry Services (`systemctl --user show` at `00:51 UTC`)

| Service Unit | `ActiveState` / `SubState` | `MainPID` (`00:51Z`) | `ActiveEnterTimestamp` (UTC) | `NRestarts` (`00:51Z`) | `MemoryCurrent` (`00:51Z`) | `MemoryMax` (`MemorySwapMax`) | Prior `00:26Z` `MainPID` / `NRestarts` | Command / Notes |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **`polymarket-live-harvester.service`** | `active` (`running`) | **`264354`** | **`Tue 2026-11-10 22:54:37 UTC`** | **`0`** | `360.8 MiB` (`344.2 MiB` RSS) | `infinity` (`0 B` swap) | `264354` / `0` *(100% uninterrupted)* | [polymarket_live_harvester.py](file:///C:/Users/Anton/source/repos/Dominus/src/polymarket_research/polymarket_live_harvester.py) (`--dynamic-sizing --no-hold-to-maturity --exit-policy hold_98`) |
| **`polymarket-alpha124-shadow.service`** | `active` (`running`) | **`277745`** | `Wed 2026-11-11 00:31:59 UTC` | **`3`** | `1,069.5 MiB` (`1,048 MiB` RSS, `1,209 MiB` HWM) | `1,550.0 MiB` (`0 B` swap) | `273561` (`00:12:02Z`) / `1` | [alpha_124_shadow_daemon.py](file:///C:/Users/Anton/source/repos/Dominus/src/polymarket_research/alpha_124_shadow_daemon.py) (`--riskless-bridge-only`, `OOMScoreAdjust=500`) |
| **`polymarket-cross-venue-shadow.service`** | `active` (`running`) | **`277659`** | `Wed 2026-11-11 00:31:20 UTC` | **`1`** | `295.4–317.0 MiB` (`450.2 MiB` peak) | `512.0 MiB` (`0 B` swap) | `264689` (`22:55:51Z`) / `0` | [shadow_cross_venue_riskless_probe.py](file:///C:/Users/Anton/source/repos/Dominus/scripts/shadow_cross_venue_riskless_probe.py) (`--interval-sec 15 --clip-usd 25`) |
| **`polymarket-recorder.service`** *(supporting)* | `active` (`running`) | **`277732`** | `Wed 2026-11-11 00:31:52 UTC` | **`1`** | `367.1 MiB` RSS (`20m` post-restart; prior peak **`1,007.1 MiB`**) | `1,150.0 MiB` (`0 B` swap) | `145488` (`Nov 09 23:06:45Z`) / `0` | [polymarket_terminal_recorder.py](file:///C:/Users/Anton/source/repos/Dominus/src/polymarket_research/polymarket_terminal_recorder.py) (`10` assets `--riskless-bus-only`) |

Also active on host:
- **Active User Timers (`10` loaded & `waiting`):** `polymarket-paa-monitor.timer` (`60s`), `polymarket-cross-venue-shadow-watchdog.timer` (`60s`), `polymarket-paa-supervisor.timer` (`120s`), **`polymarket-paa-watchdog.timer` (`300s` at `*:00/5:30`, `MemoryMax=1536M`, spikes `355–457 MiB` RSS per run)**, `polymarket-paa-director.timer` (`900s`), `polymarket-paa-hourly-opt.timer` (`1h`), `polymarket-telemetry-compactor.timer` (`2h`), `polymarket-paa-6h-eval.timer` (`6h`), `polymarket-paa-daily-report.timer` (`00:15 UTC`), and `polymarket-paa-weekly-review.timer` (`Sun 01:00 UTC`).
- **Auxiliary SSH Telemetry Stream (`PID 265402`):** Started `Tue Nov 10 22:59:46 UTC` (`88.5 MiB` RSS) via non-TTY `sshd` session (`PID 265401`) running `REMOTE_PROBE_PY` from [dominus_command_center.py](file:///C:/Users/Anton/source/repos/Dominus/scripts/dominus_command_center.py).

### 1.2 Complete `journalctl` OOM Timeline & `F-01` Root-Cause / Local Fix

> [!WARNING]
> **Host RAM Contention & `00:30:48–00:31:59 UTC` Multi-Service OOM Cascade (`F-01`):**
> - **Pre-existing Autonomous OOM Loop (`65–77 min` cycle):** `polymarket-alpha124-shadow.service` suffered recurring Linux kernel OOM kills (`Result=oom-kill`, `status=9/KILL`) every time `recorder` (`~963–1,007 MiB`) + `alpha124` (`~1,150–1,209 MiB`) coincided with the 5-minute `polymarket-paa-watchdog.service` (`paa_cli.py scan-cycle`, `355–457 MiB` RSS) spike on the `3,907 MiB` `MemorySwapMax=0B` VM (`22:39:38 UTC`, `00:11:51 UTC`).
> - **`00:30:48–00:31:59 UTC` Cascade During Initial Phase 0 Remote `pytest`:** Running the mandated Phase 0 remote `pytest` suite (`~620–676 MiB` RSS) alongside the `00:30:30Z` `paa-watchdog` spike pushed physical RAM to exhaustion, causing kernel OOM kills of `alpha124-shadow` (`00:30:48Z` & `00:31:49Z` -> `MainPID=277745`, `NRestarts=3`), `cross-venue-shadow` (`00:31:05Z` -> `MainPID=277659`, `NRestarts=1`), and `polymarket-recorder` (`00:31:42Z` -> `MainPID=277732`, `NRestarts=1`, dropping recorder RSS from `1,007.1 MiB` back to `367.1 MiB`). **`polymarket-live-harvester.service` (`MainPID=264354`, `NRestarts=0`) survived 100% untouched.**
> - **Binding Infra Safety Rule (`#11`) & Local `F-01` Patch:** Remote `pytest` and heavy >`150 MiB` processes are now strictly banned on `kraken-finland`. Locally, [alpha_124_shadow_daemon.py](file:///C:/Users/Anton/source/repos/Dominus/src/polymarket_research/alpha_124_shadow_daemon.py) and [polymarket_terminal_recorder.py](file:///C:/Users/Anton/source/repos/Dominus/src/polymarket_research/polymarket_terminal_recorder.py) have been patched with raw Gamma event slimming (`>85%` payload reduction), bounded REST/WS L2 depth (`<=25` / `<=50` / `<=40` levels), `riskless_bus_only` suppression of 30-min resolution-polling tasks, bounded `TCPConnector` pools (`24` / `8`), `60s`/`120s` TTL cache eviction, and Linux `libc.malloc_trim(0)` arena reclamation.

---

## 2. Git Revision, Dirty Working Tree & SHA-256 File Parity

### 2.1 Git Repository & Working Tree State

| Environment | Path | Git Metadata / `HEAD` | Dirty / Untracked Status |
| :--- | :--- | :--- | :--- |
| **Local Workspace** | `C:\Users\Anton\source\repos\Dominus` | Root working copy (`166/166` manifest files pass `verify_local_manifest()`; branch workers run in isolated git worktrees) | Baseline matched remote `166/166` (`00:26Z`); **now contains Agent F's `6` local Phase 0 remediation + test files** (`4` modified Python + `2` new files `pytest.ini`, `tests/test_phase0_reliability_fixes.py`) |
| **Remote Production** | `kraken-finland:/home/skybullet1987/quant_pipeline` | `HEAD = 4fdb21985c5f15d26065e5c57f50bbd4771386aa` (`feat(cross-venue,qa): unlock 6-venue live shadow collection...`) | **Dirty (`55` uncommitted entries in `git status --porcelain`):** **`51` modified tracked files (`M`) + `4` untracked files (`??`)** |
| **PAA Staging Pointer** | `kraken-finland:/home/skybullet1987/paa_staging/CURRENT_RELEASE.json` | `REL_BASELINE_4fdb2198` (`commit_sha = 4fdb21985c5f15d26065e5c57f50bbd4771386aa`, activated `2026-11-10T18:13:32Z`) | Points to committed `HEAD`, **prior** to the `55` uncommitted Nov 10 QA working-tree entries (`F-03`) |

**Untracked files (`??`, `4` total) on `kraken-finland`:**
- [src/polymarket_research/honest_riskless_backtester.py](file:///C:/Users/Anton/source/repos/Dominus/src/polymarket_research/honest_riskless_backtester.py)
- [src/polymarket_research/riskless_expansion_v6_engines.py](file:///C:/Users/Anton/source/repos/Dominus/src/polymarket_research/riskless_expansion_v6_engines.py)
- [tests/test_qa_boost_audit_remediation.py](file:///C:/Users/Anton/source/repos/Dominus/tests/test_qa_boost_audit_remediation.py)
- [tests/test_riskless_remediation_and_8_new_engines.py](file:///C:/Users/Anton/source/repos/Dominus/tests/test_riskless_remediation_and_8_new_engines.py)

### 2.2 Key Deployed Files (`100%` Parity) & Locally Staged Phase 0 Remediations

All **7 required key production files** remain **100% byte-for-byte identical** between local Windows and `kraken-finland` (untouched by Agent F per scope boundary):

| Key Deployed File | SHA-256 Digest (Local == Remote `kraken-finland`) | Bytes | Local `mtime` (UTC) | Remote `mtime` (UTC) | Loaded in Active Daemon? |
| :--- | :--- | :--- | :--- | :--- | :--- |
| [src/polymarket_research/polymarket_live_harvester.py](file:///C:/Users/Anton/source/repos/Dominus/src/polymarket_research/polymarket_live_harvester.py) | `d65e0de7fab86aef21c0bf97dbe3a7e38fc1aef95b5bf8fd7355b60e90c93b76` | `686,649` | `2026-11-10T20:09:47Z` | `2026-11-10T20:09:47Z` | **YES** (`mtime < 22:54:37Z` start of `PID 264354`) |
| [src/polymarket_research/riskless_protocol_v2_expansion.py](file:///C:/Users/Anton/source/repos/Dominus/src/polymarket_research/riskless_protocol_v2_expansion.py) | `1785c58f8274c6dcacaeb03f12b8c1662c93bc4304822df5d024b7a378ff1a28` | `914,077` | `2026-11-10T22:45:44Z` | `2026-11-10T22:45:44Z` | **YES** (`mtime < 22:54:37Z` start of `PID 264354`) |
| [src/polymarket_research/cross_venue_connectors.py](file:///C:/Users/Anton/source/repos/Dominus/src/polymarket_research/cross_venue_connectors.py) | `7533f4f5c6116afec9eff5d1d0ba090790da6249aa79f438e873f38f4b72b46d` | `233,958` | `2026-11-10T21:05:56Z` | `2026-11-10T22:55:45Z` | **YES** (`mtime < 00:31:20Z` start of `PID 277659`) |
| [src/paa_os/builder_and_deployer.py](file:///C:/Users/Anton/source/repos/Dominus/src/paa_os/builder_and_deployer.py) | `823d2910ca899013375d08716ffbc8b796f9e91f304126b2c7e6800ac34dce16` | `37,360` | `2026-11-10T21:32:46Z` | `2026-11-10T21:32:46Z` | **YES** (invoked per-timer execution) |
| [config/paa_autonomy_config.json](file:///C:/Users/Anton/source/repos/Dominus/config/paa_autonomy_config.json) | `60077a315810f1975fb4c221d557b2c859e604d71c429b3077ece5e84b680302` | `5,062` | `2026-11-10T21:32:31Z` | `2026-11-10T21:32:31Z` | **YES** (loaded dynamically by PAA jobs) |
| [polymarket_all_in_one.py](file:///C:/Users/Anton/source/repos/Dominus/polymarket_all_in_one.py) | `39d1a9d66661fe3733837a3936b05fe802646d1e58f29aa4029b17c3e2e0d8af` | `910,713` | `2026-11-10T22:46:38Z` | `2026-11-10T22:46:38Z` | `< 1 MB` bundle (`0` CRLF bytes) |
| [polymarket_alpha124_all_in_one.py](file:///C:/Users/Anton/source/repos/Dominus/polymarket_alpha124_all_in_one.py) | `709396d426417f0f8f0e94823243c9534ba782fef7afadfca202cdb0cbf3f764` | `934,928` | `2026-11-10T22:48:56Z` | `2026-11-10T22:48:56Z` | `< 1 MB` bundle (`0` CRLF bytes) |

**Locally Staged Phase 0 Remediation Files (Not Yet Deployed to `kraken-finland` per Read-Only Safety Boundary):**

| Local Remediation File | Issue | Local Patched SHA-256 (`Bytes`) | Deployment State |
| :--- | :--- | :--- | :--- |
| [src/polymarket_research/alpha_124_shadow_daemon.py](file:///C:/Users/Anton/source/repos/Dominus/src/polymarket_research/alpha_124_shadow_daemon.py) | `F-01` | `4a3aedbafc8577aac851e77094c9f6edd2db4fa1a6749c46ed23409dddd31aa9` (`841,051 B`) | Staged locally; remote untouched |
| [src/polymarket_research/polymarket_terminal_recorder.py](file:///C:/Users/Anton/source/repos/Dominus/src/polymarket_research/polymarket_terminal_recorder.py) | `F-01` | `9a97305ab20b57a425106625b6568bb1567790f8c1aaba6adb6e8b31eeac8f78` (`199,667 B`) | Staged locally; remote untouched |
| [scripts/polymarket_daily_projections.py](file:///C:/Users/Anton/source/repos/Dominus/scripts/polymarket_daily_projections.py) | `F-02` | `b53902f77fee9e8f2791405e0dbf205fa2d5afcb1b36717a2c7502d504689440` (`65,555 B`) | Staged locally; remote untouched |
| [scripts/dominus_command_center.py](file:///C:/Users/Anton/source/repos/Dominus/scripts/dominus_command_center.py) | `F-02` | `1d71d73e8a652066645054a4023d7f75172374883a70fd02ca7f79509e309349` (`238,841 B`) | Staged locally; remote untouched |
| [pytest.ini](file:///C:/Users/Anton/source/repos/Dominus/pytest.ini) | `F-06` | `92738c5419ea27d3e42348663e647485396645d733ff81a276873a9f2fc3b8cc` (`217 B`) | New local config |
| [tests/test_phase0_reliability_fixes.py](file:///C:/Users/Anton/source/repos/Dominus/tests/test_phase0_reliability_fixes.py) | `F-01`/`F-02`/`F-06` | `c346609134710fb844b862870244efce2c1ef6741546caa2f71027b94c76827e` (`18,331 B`) | New local regression suite (`10/10` pass) |

---

## 3. Resolution of the Nov 10 Review Deployment Discrepancy

### 3.1 The Apparent Contradiction in `dominus_audit_and_masterplan_review.md`
In the Nov 10 review artifact (`dominus_audit_and_masterplan_review.md`):
- **Lines 8 & 20** stated: ``polymarket-live-harvester.service` (`ActiveEnterTimestamp=Tue 2026-11-10 03:31:45 UTC`, `open_positions_count == 4` on `KMIA` Nov 7 markets) was **never restarted or interrupted** ... The live harvester will pick up the staged Python fixes automatically upon flat-book redeploy (`open_positions_count == 0`).``
- **Line 125 (Section II.5, Action `1A`)** stated: ``✅ COMPLETED (`1A`): Safe Harvester Restart Executed While Preserving Open `KMIA` Case: `polymarket-live-harvester.service` (`MainPID=253443`) was safely restarted onto the patched codebase via `paa_flat_harvester_redeploy_once.py` with **zero** shares sold/unwound across all 4 disputed `KMIA` Nov 7 positions...``

### 3.2 Direct Forensic Timeline Resolving the Discrepancy

Cross-referencing `journalctl --user`, `data/paa_os/flat_redeploy_watcher.log`, `data/backups/`, and `backups/` establishes the exact sequence of events on `2026-11-10`:

1. **`2026-11-10 03:31:45 UTC` — Pre-Review Harvester Start:**  
   `polymarket-live-harvester.service` started after `backups/polymarket_predeploy_20261110_032751.tar.gz` (`03:31:21 UTC`) and ran continuously for `18h 03m 21s` (`987.9 MiB` peak RSS).
2. **`2026-11-10 21:10:44 – 21:16:00 UTC` — Initial QA Review Sync (No Harvester Restart Yet):**  
   `data/backups/pre_boost_qa_sync.tar.gz` (`21:10:44 UTC`) and `data/backups/shadow_telemetry_pre_compact.sqlite3.gz` (`21:12:18 UTC`) were created; shadow daemons were restarted (`21:12:14 UTC` and `21:10:52 UTC`). When Part I of `dominus_audit_and_masterplan_review.md` was stamped at `21:16 UTC`, the live harvester was indeed still on its `03:31:45 UTC` process.
3. **`2026-11-10 21:32:31 – 21:32:46 UTC` — Action `2A` (PAA Proposal-Only Lock Applied):**  
   [config/paa_autonomy_config.json](file:///C:/Users/Anton/source/repos/Dominus/config/paa_autonomy_config.json#L93-L97) (`mtime 21:32:31Z`) and [`DeploymentController._is_live_promotion_blocked_by_proposal_only`](file:///C:/Users/Anton/source/repos/Dominus/src/paa_os/builder_and_deployer.py#L387-L430) (`mtime 21:32:46Z`) were deployed, setting `"proposal_only_live_promotion": true`, `"proposal_only_below_nav_usd": 5000.0`, `"allow_auto_plumbing_bugfix_deploy": false`, and `"allow_auto_risk_tightening_hot_reload": false`.
4. **`2026-11-10 21:34:56 – 21:35:06 UTC` — Action `1A` Safe Harvester Restart (`MainPID=253443`):**  
   Eighteen minutes after drafting Part I, `data/backups/live_harvester_state_pre_1a_restart.json` (`651,811 B`, `mtime 2026-11-10 21:34:56.755 UTC`) was saved, [`_is_restart_safe_frozen_uma_lock`](file:///C:/Users/Anton/source/repos/Dominus/scripts/paa_flat_harvester_redeploy_once.py#L36-L53) was updated, and `paa_flat_harvester_redeploy_once.py` restarted `polymarket-live-harvester.service` onto `MainPID=253443` at `21:35:06 UTC`. Line 125 of the review artifact was appended to record `1A` completion without updating the earlier `03:31:45 UTC` banner on Lines 8 & 20.
5. **`2026-11-10 22:45:44 – 22:55:51 UTC` — Final Post-Review Bundle Sync & Restart (`MainPID=264354`):**  
   Following final edits to [riskless_protocol_v2_expansion.py](file:///C:/Users/Anton/source/repos/Dominus/src/polymarket_research/riskless_protocol_v2_expansion.py) (`22:45:44Z`) and bundle rebuilds (`22:46:38Z` / `22:48:56Z`), `deploy_polymarket_live.py` created `backups/polymarket_predeploy_20261110_224958.tar.gz` (`22:54:11 UTC`) and restarted `polymarket-live-harvester.service` at **`22:54:37 UTC`** (`MainPID=264354`, `NRestarts=0`).

**Bottom-Line Verdict:** All Nov 10 code patches are actively loaded in memory inside `polymarket-live-harvester.service` (`PID 264354`, uninterrupted since `22:54:37 UTC`), and comparing `live_harvester_state_pre_1a_restart.json` (`21:34:56 UTC`) against current `live_harvester_state.json` proves **zero shares, cost basis, or KMIA position fields changed**.
