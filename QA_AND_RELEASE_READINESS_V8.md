# DOMINUS v8.0 — Full-Repository QA, Security & Release Readiness Report (`QA_AND_RELEASE_READINESS_V8.md`)

> [!NOTE]
> **Historical Snapshot — Superseded by R3 / `D-010` / `D-016` / `D-017` / `PCL-039` (`2026-11-29`):** Preserved for historical Nov 15 `v8.0` release provenance (`<990 KB` bundle table). Under active `PCL-039`, `<1 MB` / `<990 KB` bundle caps are retired (`D-016`), VM costs are excluded (`$0.00`, `D-017`), and `LP_2A`/`S2`/Domain B are paused/retired.

**Campaign:** DOMINUS v8.0 Profit-Maximization Discovery, Adversarial QA & Zero-Trust Live `SCALE` Promotion (`D-011`)  
**Audit Timestamp:** `2026-11-15 11:08 UTC`  
**Operating Mode:** `RISKLESS_PAA` (`directional.riskless_only_mode = true`, `proposal_only_live_promotion = true`, Owner-Authorized `D-011` Live Promotion, Jurisdiction Gate = `CA-ON`)  
**Target Production Host:** `kraken-finland` (`/home/skybullet1987/quant_pipeline`, `2` vCPU / `3,907 MiB` RAM, **`MemorySwapMax=0B`**)  
**Authoring & Verification Separation (`AGENTS.md` §2.1):**
- **Track 1 (`@alpha-lab`):** Live empirical Polymarket scan (`600` events, `5,146` L2 books, `4,000` LP reward pools) + 6 `v8` deterministic profit-maximization engines (`src/polymarket_research/v8_profit_maximization_engines.py`, `PROFIT_IDEAS_V8_REPORT.md`).
- **Track 2A (`@harvester-qa`):** Live Harvester, Executor, Riskless Protocol v2, Stage C, Latency/WS & Capital Allocator QA + Phase 2 (`D-011`) live activation of `SYNTH_SPLIT_ROUTER`, `LP_2A_COVER_FLOOR_COMPLETE_SET`, `LP_2B_POST_CLINCH_TAIL_LOCK`, and `QUEUE_JUMP_HTM_OPTIMIZER`, plus `#47`/`#48` forensic remediation & `D-005` quarantine of non-atomic `V8_FLASH_SPLIT_OVERROUND`.
- **Track 2B (`@pipeline-qa`):** `v7` Marginal Polytope / Fréchet / Recycler / Cross-Venue Models, Full-Throttle Pipeline + Hook C + `<32 KB` `<=25`-item `LP_2A` candidate exporter (`v8_lp_cover_floor_candidates.json`), `Alpha124` Shadow RSS Bounding (`1,072 -> ~558.6 MiB`), and Cross-Venue SQLite Compaction (`1,618.45 -> 577.86 MiB`, `100%` of `54.0h+` Stage G preserved).
- **Track 2C / Track 3 (`@ops-release`):** Full-repository regression sweep (`722` tests across `103` suites), `audit_losing_trades.py` `OVERROUND_PARTIAL_LEG_UNWOUND` forensic classifier, Command Center / Projections QA, `DEPLOY_MANIFEST` parity (`283` items), `<990 KB` LF bundle rebuilds, Zero-Trust `PermissionGate` verification, and Continuity Deliverables.
- **Session C Independent Audit (`@verifier`):** Strictly read-only adversarial math, code, digest, and full-suite reproduction across `#7`, `#13`, `#18`, `#20`, `#24`, `#28`, `#37`, `#43`, and `#48`.

---

## 1. Executive Release Readiness Summary & Non-Overridable Safety Gates

| Gate / Invariant | Requirement | Verified Result | Status |
| :--- | :--- | :--- | :---: |
| **`D-001` (`KMIA` Non-Interference)** | Zero distressed sells, unwinds, merges, or state mutations on Nov 7 `KMIA` (`6707502` / `6707503`) | All `4/4` Nov 7 `KMIA` positions settled naturally via UMA DVM (`closed_positions[176,178,179,180]`) with `0` unwinds/distressed exits; `D-001` guards remain enforced across all `v7` & `v8` engines | **PASS** |
| **`D-002` / `D-003` (`protected_files` & Anti-Self-Approval)** | `0/16` `protected_files` modified vs `kraken-finland`; `0` changes in `data/polymarket/paa/approvals/` | `16/16` protected files match `kraken-finland` SHA-256 (`mismatches=[]`); staged proposals isolated in `paa_staging/proposals/` | **PASS** |
| **Zero-Trust `PermissionGate`** | `PermissionGate.inspect_candidate_diff(...) == (True, [])` and `inspect_config_envelope(...) == (True, [])` | `inspect_candidate_diff -> (True, [])` & `inspect_config_envelope -> (True, [])` across all modified/new files vs `kraken-finland` | **PASS** |
| **`D-005` / `R-02` (Worst-Case Principal Floor & Non-Atomic Quarantine)** | Strict post-fee, post-tick worst-case payoff floor `>= $0.00` (`CLASS_C` mid-book LP & non-atomic un-pre-split `V8_FLASH_SPLIT_OVERROUND` / `CTF_OVERROUND` hard-blocked; `0` `$0.02` market dumps) | Verified across all `v7` & `v8` engines (`#7`, `#13`, `#18`, `#20`, `#37`, `#47`, `#48` adversarial probes locked in `unittest` suites) | **PASS** |
| **`D-007` (Concentration & Legging Limits)** | `<= 15%` reconciled-NAV single-event cap (`$39.55` at `$263.70`), `<$500` `>=3`-leg sequential CLOB quarantine (`LP_2A` explicitly bounded to `1` slot `<= 22%` NAV fully-collateralized CTF complete-set split under `D-011`) | Verified; `N=3` intact 64-hex `NegRisk` conversions use `<= 2` CLOB legs (`100%` `D-007` compliant at `$263.70` NAV) | **PASS** |
| **`D-008` (`CA-ON` P0 Gate 0)** | Zero geolocation spoofing/proxies; `RISKLESS_PAA` (`riskless_only_mode == True`) enforced | Verified in `config/polymarket_strategy_and_risk.json` and `deploy_polymarket_live.py --dry-run` | **PASS** |
| **`D-010` (`3,907 MiB` Swapless Host Safety)** | `0` remote `pytest` runs; all SSH probes `<40 MiB`; `alpha124-shadow` RSS & `cross-venue` SQLite bounded | Verified (`free -m`: `~2,131 MiB` available, `0 B` swap; `alpha124-shadow` `~558.6 MiB`; `shadow_telemetry.sqlite3` compacted `1,618.45 -> 577.86 MiB`) | **PASS** |
| **Bundle Byte Caps & LF Hygiene** | `polymarket_all_in_one.py < 990,000 B`, `polymarket_alpha124_all_in_one.py < 990,000 B`, `0` CRLF (`\r\n`) across all bundles & deliverables | `966,811 B` (`0` CRLF) & `987,576 B` (`0` CRLF) & `7,744,168 B` (`0` CRLF); `0` CRLF across `100%` of repo files | **PASS** |
| **Full Local `unittest` Suite** | `100%` pass (`0` failures, `0` errors) on local Windows LibreOffice Python `3.12` | **`Ran 722 tests — OK (skipped=7, failures=0, errors=0)`** across all `103` `tests/test_*.py` files (`74/74` in `test_v8_*.py`) | **PASS** |

---

## 2. Live `kraken-finland` State & Post-Deploy Telemetry (`2026-11-15 UTC`)

### 2.1 Wallet, Converged NAV Triad & Closed-Ledger Reconciliation (`live_harvester_state.json`)
- **Liquid `pUSD` Cash (`live_bankroll`) & Converged Reconciled Floor NAV:** **`$263.695278` (`$263.70`)** (`SCALE` tier; includes `$215.816104` tracked external deposit in `config/polymarket_external_cashflows.json`, `$0.000000` `PAAAccountant` discrepancy; VM infrastructure hurdle compressed `5.56x` from `+7.23 bps/hr` to **`+1.30 bps/hr`** = `$0.8223/day`).
- **Nov 7 `KMIA` Settlement Confirmation (`D-001`):** All `4/4` Nov 7 `KMIA` positions (`6707502` & `6707503`, `-$50.58` total UMA DVM settlement) closed naturally (`closed_positions[176, 178, 179, 180]`) with **`0` distressed sells, `0` forced unwinds, and `100%` `D-001` compliance**.
- **Closed-Ledger Decomposition (`183` Records):** Raw sum `-$106.319820` + `+$0.601190` (`+$0.560000` `CM_B3` non-cash artifact + `+$0.041190` `V8FLOVR` CLOB price-improvement fill adjustment) = **`-$105.718630` exact wallet-cash P&L (`$0.000000` drift)**: `+$18.5581` pure-riskless wins (`0` losses), `-$0.3582` quarantined `V8FLOVR_UNW_7035912_1794738209` (`-$0.3994` raw est), `-$50.5800` Nov 7 `KMIA` UMA DVM settlements, and `-$73.3385` retired pre-lock directional/lattice sleeves.
- **Active Open Positions:** **`0`** (`pending_entry_intents`: resting FIFO-rank-1 `BOND1` maker bids; safe flat-book reload verified).

### 2.2 Active `systemd --user` Units & Swapless Memory Headroom (`3,907 MiB` Physical RAM, `0 B` Swap)
| Service / Timer | Live State | `NRestarts` | Live RSS vs `MemoryMax` | `v8.0` Release Upgrade Verified |
| :--- | :--- | :---: | :--- | :--- |
| `polymarket-live-harvester.service` | `active (running)` (`PID=918723`) | `0` | `~216.2 MiB` / `950.0 MiB` | Live `D-011` activation of `SYNTH_SPLIT_ROUTER`, `LP_2A` (`1` slot, `<=22%` NAV, break-even unwind clamp), `LP_2B` (`$0.999` post-clinch ask), `QUEUE_JUMP_HTM_OPTIMIZER`, and `#47`/`#48` `D-005` quarantine of `enable_v8_ws_flash_split_overround = false` (`backups/polymarket_predeploy_20261115_111621.tar.gz`, `audit_losing_trades.py --check == ALL_GOOD`) |
| `polymarket-alpha124-shadow.service` | `active (running)` (`PID=918720`) | `0` | **`~647.9 MiB`** / `1,100.0 MiB` | Dropped live RSS from `1,072.0 MiB -> ~558–648 MiB`, lifting host `MemAvailable` from `1,351 MiB -> >2,000 MiB` (`0 B` swap) |
| `polymarket-recorder.service` | `active (running)` (`PID=619067`) | `0` | `~207.2 MiB` / `750.0 MiB` | Unchanged unit config (`0` restarts) |
| `polymarket-cross-venue-shadow.service` | `active (running)` (`PID=910901`) | `1` *(offline VACUUM)* | `~153.9 MiB` / `450.0 MiB` | Offline prune (`1,340,745` expired rows) + `PRAGMA temp_store=FILE; VACUUM` compacted `shadow_telemetry.sqlite3` from **`1,618.45 MiB -> 577.86 MiB` (`1,040.59 MiB` reclaimed)** with **`100%` of `54.45h` Stage G hours preserved** (`0` Double-Zero) |
| `polymarket-full-throttle-sweep.timer` | `active (waiting)` | `0` | `Peak 209.55 MiB` / `220.0 MiB` | Fresh oneshot sweep (`Result=success`, `ExecMainStatus=0`) exported **`20` `CLASS_B` `LP_2A` candidates** (`<32 KB`) to `data/polymarket/v8_lp_cover_floor_candidates.json` |

---

## 3. Comprehensive Defect Discovery & Remediation Ledger (Phase 1, Phase 2, Gate 1 & `#47`/`#48` Forensic Fix)

Every defect identified during authoring, full-repo regression sweeps, post-deploy forensic check (`#46`), and Session C adversarial audits (`#7`..`#48`) was resolved at the root cause with zero statistical parameter tuning (`D-004`) and locked down via deterministic `unittest` regression cases:

### 3.1 Track 1 — `v8` Profit-Maximization Engines (`@alpha-lab` `#11`, `#15`, `35/35` PASS)
1. **6 Deterministic Pure-Riskless Engines (`src/polymarket_research/v8_profit_maximization_engines.py`):** `SYNTH_SPLIT_ROUTER`, `LP_REWARD_ARB` (`LP_2A` & `LP_2B`), `OVERROUND_SPLIT_ARB`, `V8_STRUCTURAL_SCAN`, `QUEUE_JUMP_HTM_OPTIMIZER`, and `NR_CLINCH_CONVERT_RECYCLER` (`7/7` `#13` adversarial math invariants locked).

### 3.2 Track 2A — Live Harvester, Executor, Riskless v2, Stage C & `#47`/`#48` Forensic Remediation (`@harvester-qa` `#9`..`#50`, `26/26` PASS)
1. **Phase 1 & Gate 1 Fixes (`#9`..`#40`):** Fixed `CapitalReservationLedger` leak (`#7.1`), WS velocity reference (`#7.2`), `HTTP 400` coarse-tick override, `orjson` `save_state()`, `Family-L` firewall ordering, `try_recycle_open_carry_for_fast_arb_v2` partial-FAK safety (`#18.1`/`#18.2`), `SYNTH_SPLIT_ROUTER` budget/ambiguous-fill protection (`#18.3`), 4-decimal share quantization (`#18.4`), unified `LP_2A` partial-fill/FAK state machine (`#37.1`), async thread offload (`#37.3`), `reconcile_with_exchange` `tracked_oids` (`#37.4`), `_v8_sync_harvester_collateral` (`#37.5`), and SHM `"legs"` parity (`#38.1`).
2. **Post-Deploy Forensic Remediation for `V8FLOVR_UNW_7035912_1794738209` (`#47` Fix A/B/C & `#48` Sister Sites, `#50`):**
   - **Incident Caught by `audit_losing_trades.py --check` (`#46`):** At `2026-11-15 10:23:34 UTC`, `execute_v8_ws_flash_split_overround` split `8.0` shares (`$8.00`) on `7035912`; during the `3.5s` Polygon confirmation window, one leg's L2 bid evaporated, 1 FOK filled (`$5.97786` net) and 1 FOK killed, and `L23803` unwound the residual `8.0` shares with `min_price=0.02` (`$0.22` limit estimate -> `-$0.39942` estimated ledger PnL / `-$0.35823` actual wallet delta).
   - **Fix A (Post-Split Fresh REST L2 Re-Walk + Torn-Book Guard):** Added `is_torn_binary_complement_book_pair` pre-split check and post-split fresh REST L2 re-walk (`_fetch_books_fast_sync`) after `wait_for_erc1155_delivery` across `execute_v8_ws_flash_split_overround`, `finish_protocol_v2_special_box_sync`, and `execute_binary_ctf_overround_mint_sell` — if walked net proceeds slipped, submits **`0` CLOB sells** and immediately calls `merge_complete_set_positions` (`$0.00` loss).
   - **Fix B & `#48` Sister Sites (Zero-Loss Break-Even Unwind Floor & Exact Fill Cash):** Added `_v8_ceil_breakeven_sell_px` and `_v8_reconcile_exact_sell_net_cash`; removed `min_price=0.02` across all 3 `CTF_OVERROUND` executors (`min_price=be_px, strict_fok=True` or `_register_ctf_overround_residual` supervision), appended `closed_positions` in `finish_protocol_v2_special_box_sync`, and clamped `LP_2A` excess unwind `min_px_fok = max(breakeven_rem_px, unw_rem[2])` with authoritative `get_order_fill_summary` cash reconciliation (`test_26` locked).
   - **Fix C (`D-005` / `R-02` Quarantine):** Set `"enable_v8_ws_flash_split_overround": false` in `config/polymarket_strategy_and_risk.json` and gated un-pre-split `V8_FLASH_SPLIT_OVERROUND` / `CTF_OVERROUND` in `check_strict_pure_riskless_candidate_gate` (`stage_c_zero_loss_velocity.py`) and `finish_protocol_v2_special_box_sync`.

### 3.3 Track 2B — `v7` Arbitrage Models, Full-Throttle Pipeline, Shadow & Cross-Venue (`@pipeline-qa` `#17`..`#39`, `13/13` PASS)
1. Fixed `v7` principal floor, `NEGRISK_CONVERT` worst-state balances, 64-hex `negRiskMarketID` guard, `HarvesterCandidateBridge` single-leg market-ID lock, `BOND1` loser skip, `alpha124-shadow` RSS bounding, `v8_lp_cover_floor_candidates.json` `<32 KB` exporter, and `ShadowTelemetryStore` `>3d`/`>12h` SQLite compaction.

### 3.4 Track 2C — Forensics, Command Center, Projections, Manifest & Bundles (`@ops-release` `#8`..`#51`)
1. **Forensic Classifier (`audit_losing_trades.py`, `test_09` in `test_v50_paa_emergency_and_governance.py`):** Added `"OVERROUND_PARTIAL_LEG_UNWOUND"` -> `PLUMBING_0_PARAM` classification and recorded `V8FLOVR_UNW_7035912_1794738209` (`BUG_FIXED` / `PLUMBING_0_PARAM`).
2. **Command Center, Projections & `283`-File `DEPLOY_MANIFEST`:** Dynamic `enable_v8_ws_flash_split_overround` (`PAUSED` when `false`), `0d` `SCALE` milestone ETAs, `283/283` manifest parity, and `<990 KB` LF bundle rebuilds.

---

## 4. Full-Repository Test Execution & Zero-Trust Verification

- **Full `unittest` Discovery (`"C:\Program Files\LibreOffice\program\python.exe" -m unittest discover -s tests -p "test_*.py"`):**
  - **`Ran 722 tests — OK (skipped=7, failures=0, errors=0)`** across all `103` `tests/test_*.py` files in `tests/`.
  - Dedicated `v8` suites (`-m unittest discover -s tests -p "test_v8_*.py"`): **`Ran 74 tests — OK`** (`35` in `test_v8_profit_maximization_engines.py`, `26` in `test_v8_harvester_and_executor_qa.py`, `13` in `test_v8_pipeline_and_v7_models_qa.py`).
  - Governance & Forensics suite (`tests/test_v50_paa_emergency_and_governance.py`): **`Ran 9 tests — OK`**.
  - Zero-Trust bundle source-parity & AST compilation check (`TestBundleSourceParity.test_v35_bundle_in_sync_with_sources_and_compiles`): **`OK`**.
- **Zero-Trust `PermissionGate` & Protected-File Invariants (`D-003`):**
  - `16/16` `protected_files` match `kraken-finland` (`mismatches=[]`); `inspect_candidate_diff -> (True, [])`; `inspect_config_envelope -> (True, [])`.
  - `deploy_polymarket_live.py --dry-run` -> `OK (283 manifest files validated; riskless_only_mode=True)`.

---

## 5. Authoritative Bundle & v8 Deliverable SHA-256 Manifest (`0` CRLF Verified)

### 5.1 Root Codebase Bundles (`<990,000 B` & `0` CRLF Invariants)
| Bundle Path | Modules | Lines | Exact Bytes | Ceiling Check | CRLF | SHA-256 Digest |
| :--- | ---: | ---: | ---: | :--- | ---: | :--- |
| `polymarket_all_in_one.py` (`.txt`) | `12` | `9,958` | **`966,811 B`** | `< 990,000 B` (`-23,189 B` margin) | `0` | `fe717cdeb56444564d8a9a4ca640a047fa548545b9970886b402e70401a5c541` |
| `polymarket_alpha124_all_in_one.py` (`.txt`) | `18` | `9,627` | **`987,576 B`** | `< 990,000 B` (`-2,424 B` margin) | `0` | `bad959f183dfe9f9151fd8e350238b508493a6397e5c97fc16049f171a96b8f6` |
| `polymarket_full_codebase_v4.py` (`.txt`) | `76` | `153,456` | **`7,744,168 B`** | Full Archive (`AST` compiled) | `0` | `223884df75b9235636adbccb6cf0f9db035cfcff23cf1ce0c8499b3acec3c1d0` |

### 5.2 All Modified & New Campaign Deliverables (`crlf=0` on 100% of Files)
| Track | File Path | Bytes | Lines | CRLF | SHA-256 Digest |
| :--- | :--- | ---: | ---: | ---: | :--- |
| **1 (`@alpha-lab`)** | `src/polymarket_research/v8_profit_maximization_engines.py` | `106,648` | `2,299` | `0` | `3301e32c1dd111311c7330a821300aedeea997af64d3e77e0918dc69e13927aa` |
| **1 (`@alpha-lab`)** | `scripts/scan_v8_live_profit_opportunities.py` | `40,249` | `845` | `0` | `260da8d20dc52bbbfd64d0e28dde31872450cdea947fa93eb3138573d68063ab` |
| **1 (`@alpha-lab`)** | `tests/test_v8_profit_maximization_engines.py` | `62,654` | `1,333` | `0` | `2d7b4bcda8d67e19711ace54372be318bd77acec7cffcd36ec62239bb5759ea8` |
| **1 (`@alpha-lab`)** | `PROFIT_IDEAS_V8_REPORT.md` | `32,826` | `176` | `0` | `667f25f831e8f339f34a672d7e784f2dd0c829088f7318ca99a6b8ba70a5ca55` |
| **2A (`@harvester-qa`)** | `config/polymarket_strategy_and_risk.json` | `10,126` | `267` | `0` | `9106295cf5427e96ec301b0f91df97ff45af21019d7e7f8ccecd6196103fb90c` |
| **2A (`@harvester-qa`)** | `src/polymarket_research/polymarket_live_harvester.py` | `767,677` | `12,875` | `0` | `dd4de93e88d5c8c96b198cc17e67eb8afe3573005acf2cadacf8d51cc6972d4f` |
| **2A (`@harvester-qa`)** | `src/polymarket_research/polymarket_live_executor.py` | `634,013` | `12,304` | `0` | `d0195953eb2099a94f6a9cb37b3c6c5079260a3ecfa41b3cfb52be1a1a127ea9` |
| **2A (`@harvester-qa`)** | `src/polymarket_research/riskless_protocol_v2_expansion.py` | `1,251,995` | `24,241` | `0` | `36728575fcb8bf3ccd46c1e8caa78e34adb2f9412616614570df01c6cc921e66` |
| **2A (`@harvester-qa`)** | `src/polymarket_research/stage_c_zero_loss_velocity.py` | `91,756` | `1,958` | `0` | `10e3abb383ac2a650c3ef35e9a7bbf1c8ae2fe03bcf206952ea3837bbaa07c26` |
| **2A (`@harvester-qa`)** | `src/polymarket_research/v6_restriction_and_capital_allocator.py` | `176,188` | `3,610` | `0` | `1ea99b73694dbaa41a511fc04c4428281453eef85ff2c3e57cf2d6e1b9a5ef49` |
| **2A (`@harvester-qa`)** | `src/polymarket_research/net_alpha_opportunity_engine.py` | `61,473` | `1,450` | `0` | `247a4d7f825e83ecde7a2d5deeb33243e372f6855f8e2145d317c5b8919a7c14` |
| **2A (`@harvester-qa`)** | `src/polymarket_research/polymarket_ws_streams.py` | `107,110` | `2,369` | `0` | `d5687dcc499cf040efb2ac55075458bd576b0f192bd71ccd739af7f49bb32946` |
| **2A (`@harvester-qa`)** | `src/polymarket_research/v7_ms_shedding_engine.py` | `44,705` | `964` | `0` | `ee790447862fd999a990b336747d381d03496a23f3b030a2f9d6e46aff2e68ca` |
| **2A (`@harvester-qa`)** | `tests/test_v8_harvester_and_executor_qa.py` | `149,695` | `2,927` | `0` | `c3226b590e4589e15ff16cac8077048f6d80d7a67f18682cc36147a79872b9da` |
| **2B (`@pipeline-qa`)** | `src/polymarket_research/v7_xv_cross_venue_strategy_engine.py` | `65,249` | `1,486` | `0` | `622262817b9debd814ab53a74c5d02ebd4d00dd7bb7e819c6078ef36301faa27` |
| **2B (`@pipeline-qa`)** | `src/polymarket_research/v7_polytope_marginal_arb.py` | `81,893` | `1,877` | `0` | `98c922630ada33d024ffd0b80ffecde37be30d0854f0e037eedc86becfa23323` |
| **2B (`@pipeline-qa`)** | `src/polymarket_research/v7_models_ctf_capital_recycler.py` | `27,523` | `682` | `0` | `db5dab55f3c371777442c468d48c5e376b46b49c7bad94e74c782f9da26dbce4` |
| **2B (`@pipeline-qa`)** | `src/polymarket_research/v7_models_frechet_and_ladders.py` | `34,178` | `862` | `0` | `a6291825f276c3e935bf3b326fe7e494d75617cc031885fcdd2e2a692aaadaab` |
| **2B (`@pipeline-qa`)** | `src/polymarket_research/v7_models_zero_loss_maker.py` | `21,859` | `502` | `0` | `848e97f23e801071017fce573bfd8bff9fc1dc9852d0f67f4c6b1c1aa2135f29` |
| **2B (`@pipeline-qa`)** | `src/polymarket_research/v7_models_backtest_harness.py` | `32,669` | `632` | `0` | `4f9776af96a81a69f08faea2d838bbd0704be3244c444d27c46935b69f312ef8` |
| **2B (`@pipeline-qa`)** | `src/polymarket_research/full_throttle_pipeline.py` | `515,966` | `10,126` | `0` | `73859d25caf431b35ffcf7cf50f3225a3a3d8d7838767c8e411924798165992f` |
| **2B (`@pipeline-qa`)** | `src/polymarket_research/cross_venue_riskless_shadow.py` | `255,005` | `5,254` | `0` | `621b88cc216da8333a9900dc97ba455bc8db89b52886838b19418829433313f2` |
| **2B (`@pipeline-qa`)** | `src/polymarket_research/cross_venue_telemetry_and_watchdog.py` | `72,894` | `1,525` | `0` | `65b066456a647e2d9a78b16f2271059b1d507620ce33dcfd603b9f6c105ac2c5` |
| **2B (`@pipeline-qa`)** | `src/polymarket_research/alpha_124_shadow_daemon.py` | `892,263` | `16,031` | `0` | `7bffd0ace776311d1a63fe6f34c72b6a21541e91faf70e2829d48846b72965f1` |
| **2B (`@pipeline-qa`)** | `src/polymarket_research/riskless_machine_gun_engine.py` | `158,686` | `3,077` | `0` | `e70e91b3d11f84dcb263448d04305816d013a780c0ea691290c677ec2b464823` |
| **2B (`@pipeline-qa`)** | `tests/test_v8_pipeline_and_v7_models_qa.py` | `107,881` | `2,169` | `0` | `8342d10078659332bfeadbf1894d61c2b538c4664b5cf83eadedff7527804732` |
| **2C (`@ops-release`)** | `audit_losing_trades.py` | `26,412` | `568` | `0` | `7ac898864d72dbb9a9e137a26e774a693839233856ba9c18da27dd98fa7d0ba6` |
| **2C (`@ops-release`)** | `scripts/deploy_polymarket_live.py` | `34,952` | `640` | `0` | `1b651c0e1219dc9a33f472cd338de5f6d14b9192047a42ae1fba9fd1fb5a752b` |
| **2C (`@ops-release`)** | `scripts/dominus_command_center.py` | `396,558` | `7,030` | `0` | `2c306bbdb4e88286dc72452cf957e5e0caf4fcb125dfe66c6082147c5c3304b0` |
| **2C (`@ops-release`)** | `scripts/polymarket_daily_projections.py` | `84,457` | `1,984` | `0` | `067686736200c64376c88a64d8f413a31d001df0a9d71707f8c9ad84c91d971b` |
| **2C (`@ops-release`)** | `scripts/bundle_polymarket_all_in_one.py` | `58,288` | `1,102` | `0` | `fab038974a741c05fe74e0fe2d0e75904418d6a1ad3cdc558a41143d9a225310` |
| **2C (`@ops-release`)** | `scripts/bundle_polymarket_full_codebase.py` | `19,096` | `249` | `0` | `2ae5e8760493939cd9c72e753324661c1f74400ebe7dcd3fd365b4781955fdae` |
| **2C (`@ops-release`)** | `tests/__init__.py` | `9,310` | `208` | `0` | `35120130778dc491f9877a68fc5c3109c02948206fa1b731ddb6bc2178904cdb` |
| **2C (`@ops-release`)** | `tests/test_detectors_microstructure_and_portfolio.py` | `84,148` | `1,728` | `0` | `ba0d1c9b5a4b84a12cb0a0ed52acb2886728a2012be315528ebaddf9da0df953` |
| **2C (`@ops-release`)** | `tests/test_full_universe_discovery.py` | `47,703` | `1,038` | `0` | `0085e5cf82e3569ad3e7f439118348143b0868326f3c9ad89295edcef3936989` |
| **2C (`@ops-release`)** | `tests/test_phase4_latency_optimizations.py` | `15,151` | `350` | `0` | `231c57df9ed6190f38eaf419a362c7a9559b25e0e722374ff0497d1ad2eb8937` |
| **2C (`@ops-release`)** | `tests/test_v50_paa_emergency_and_governance.py` | `24,921` | `515` | `0` | `0597fee8bb6162f445c372595c6405e7915a0eaeae14346884c5ab0214816ce6` |
| **2C (`@ops-release`)** | `tests/test_v6_portfolio_risk_allocator.py` | `20,996` | `482` | `0` | `697a3060a93fe921bdc26799af7413de383af32a40e6d09d36940ec46d915d8a` |
| **2C (`@ops-release`)** | `tests/test_v7_ms_shedding_latency.py` | `35,860` | `814` | `0` | `ec76b82d3eaf88a955447e58c93d37c3cfb6d948b880db531736731ce78c8ba5` |
| **2C (`@ops-release`)** | `PROJECT_STATE.md` | `15,002` | `86` | `0` | `243bbd14369ce7ffc03f07de5964e2c3a33028652e38702f0ae572f079b0d60c` |
| **2C (`@ops-release`)** | `TASK_LEDGER.md` | `30,334` | `48` | `0` | `0f70f7f920e1d98b2bc3e14bd77450540c8e42a01c7dfbe2c2b09528e404269b` |

*(Note: Exact byte size and SHA-256 of `QA_AND_RELEASE_READINESS_V8.md` and refreshed post-deploy reports are stamped in the board sign-offs to avoid self-referential hashing.)*

---

## 6. Swapless Promotion & Instant Rollback Sequence (`D-010` / `D-011`)

1. **Pre-Sync Verification (Read-Only):**
   ```powershell
   & "C:\Program Files\LibreOffice\program\python.exe" scripts/deploy_polymarket_live.py --check
   ```
2. **Atomic Swap-Safe Sync & Flat-Book Reload (`kraken-finland`, `@verifier` Clearance Required):**
   ```powershell
   & "C:\Program Files\LibreOffice\program\python.exe" scripts/deploy_polymarket_live.py --apply --skip-remote-pytest
   ```
3. **Post-Sync Forensic Audit Mark & `0/283` Sync Verification:**
   - Record `V8FLOVR_UNW_7035912_1794738209` (`--verdict BUG_FIXED --classification PLUMBING_0_PARAM`) locally and on `kraken-finland`, verify `audit_losing_trades.py --check == ALL_GOOD`, refresh live snapshots across all 6 `.md` continuity reports, and confirm `0/283` manifest diffs via `deploy_polymarket_live.py --check`.
4. **Instant Rollback (If Needed):**
   - Extract `/home/skybullet1987/quant_pipeline/backups/polymarket_predeploy_<ts>.tar.gz` into `/home/skybullet1987/quant_pipeline` on `kraken-finland` and run `systemctl --user restart polymarket-live-harvester polymarket-alpha124-shadow polymarket-cross-venue-shadow`.
