# Dominus v10.0 Architecture, Governance & Risk Decisions Log (`DECISIONS.md`)

**Last Updated:** `2026-12-13 00:15 UTC`  
**Governance Authority:** [LIVE_TRADING_MANDATE.md](file:///C:/Users/Anton/source/repos/Dominus/LIVE_TRADING_MANDATE.md) (Tier 0 Supreme Charter `v11.0.0-PROD`)  
**Maintainer:** Dominus Autonomous Profit Maximization Orchestrator (`ops/autonomy/`)

---

## Active & Archived Binding Decisions

### `D-001` — Historical Resolution of Nov 7 `KMIA` Positions & Permanent UMA Dispute Protection
- **Status:** `HISTORICALLY_CONCLUDED_SETTLED` (`2026-11-14 15:51:23 UTC`) / **General Principle Active**
- **Historical Outcome:** All 4 historical Nov 7 `KMIA` positions (`$50.51` cost basis across markets `6707502` and `6707503`) remained 100% untouched throughout the 7-day UMA DVM window and settled naturally on-chain on `2026-11-14 15:35:00–15:51:23 UTC` with `0` distressed bid sales and `0` trading halts.
- **Active Codified Principle (`PCL-006`):** Clean future `KMIA` weather markets (`umaResolutionStatus != "disputed"`) are unblocked for normal trading subject to `D-006` ASOS `$` sensor checks and `D-007` `15%` station concentration limits. Any future position entering `umaResolutionStatus == "disputed"` must never be liquidated into distressed bids (`0.2c–0.3c`), must be valued at `$0.00` in worst-case guaranteed-floor NAV, and must not freeze unaffected zero-loss R0 sleeves.
- **Code Enforcement:** [`is_post_expiry_uma_frozen_lock`](file:///C:/Users/Anton/source/repos/Dominus/src/polymarket_research/polymarket_live_harvester.py#L5549) and [`riskless_protocol_v2_expansion.py`](file:///C:/Users/Anton/source/repos/Dominus/src/polymarket_research/riskless_protocol_v2_expansion.py#L15002-L15006).

### `D-002` — Standing R0 Live Promotion Authority & Guarded Structural Gate (`PCL-004`)
- **Status:** `UPDATED IN v10.0` (`2026-11-16 UTC`)
- **Decision:** Per [LIVE_TRADING_MANDATE.md](file:///C:/Users/Anton/source/repos/Dominus/LIVE_TRADING_MANDATE.md) (`R7`, `R10`) and `D-011`, validated R0 arbitrage improvements, plumbing bugfixes (`allow_auto_plumbing_bugfix_deploy = true`), and risk-tightening hot reloads (`allow_auto_risk_tightening_hot_reload = true`) operate under `standing_r0_live_promotion_authorized = true` once all 6 deployment gates pass. Explicit human approval (`data/polymarket/paa/approvals/`) remains strictly required for any R1/R2 live activation, account-level exposure ceiling expansion, secondary-venue live routing, or modification of the 16 protected governance files.
- **Code Enforcement:** [paa_autonomy_config.json](file:///C:/Users/Anton/source/repos/Dominus/config/paa_autonomy_config.json#L90-L116) and [`DeploymentController`](file:///C:/Users/Anton/source/repos/Dominus/src/paa_os/builder_and_deployer.py#L228-L774).

### `D-003` — Non-Overridable Zero-Trust Permission Envelope
- **Status:** `ENFORCED`
- **Decision:** Anti-self-approval on `data/polymarket/paa/approvals/`, subprocess credential stripping, forbidden credential/transfer diff filters in [`PermissionGate.inspect_candidate_diff`](file:///C:/Users/Anton/source/repos/Dominus/src/paa_os/permissions.py#L368-L417), and `inspect_config_envelope()` risk-floor checks fail closed unconditionally.
- **Code Enforcement:** [permissions.py](file:///C:/Users/Anton/source/repos/Dominus/src/paa_os/permissions.py) and [zero_trust.py](file:///C:/Users/Anton/source/repos/Dominus/src/paa_os/zero_trust.py).

### `D-004` — 3-Verdict Forensic Wall Against `N=1` Parameter Overfitting
- **Status:** `ENFORCED`
- **Decision:** Every settled loss must be classified via [audit_losing_trades.py](file:///C:/Users/Anton/source/repos/Dominus/audit_losing_trades.py) as `EXPECTED_LOSS` (`0` code changes), `BUG_FIXED` (`PLUMBING_0_PARAM` deterministic software bug only, `0` tunable parameters), or `PARAM_WFO_REQUIRED` (queued to Purged Walk-Forward Optimization + `CPCV(6,2)` in [honest_purged_wfo_optimizer.py](file:///C:/Users/Anton/source/repos/Dominus/scripts/honest_purged_wfo_optimizer.py); never auto-tweaked live).

### `D-005` — Pure-Riskless Live Firewall (`RISKLESS_PAA`)
- **Status:** `ENFORCED` (`100.0%` pure-riskless live win rate; `CAL1` & `COND1` unblocked via `PCL-001`; `"enable_ungraduated_v3_math_live": false` via `PCL-002`; `LP_2A` & `S2` paused via `PCL-039`)
- **Decision:** Directional R2 crypto/sports sleeves (`SLEEVE_1_SUBHOURLY_15M`, `SLEEVE_1_CORE_302`, `SOC2_EXACT_SCORE_2D_LATTICE`) are hard-locked in shadow mode (`directional.riskless_only_mode = true`). Only validated R0 locked-in arbitrage sleeves (`D1`, `C1`, `CAL1`, `COND1`, `BOND1`, `BOND2`, `MKR_LOCK1`, `CLINCH_DEAD_SPLIT_LOCK`, `NR_M1`, `NR2`, `V8_LP_2B`, pre-game `SP3_SPORTS_CORRIDOR_DOMINANCE_BOX`) execute live within the approved mandate (`d1_max_box_cost_net = 0.985`); `LP_2A` (`Fam L`) and `S2` are paused live and guarded by `PermissionGate` `lock_false_k`.

### `D-006` — ASOS `$` Hardware Maintenance Block & `±0.55°C` Unverified Sensor Cushion
- **Status:** `ENFORCED`
- **Decision:** Any routine/SPECI METAR carrying the FMH-1 trailing `$` maintenance indicator sets `has_maintenance_indicator=True` and blocks intraday `is_solar_lock` and `W_PRUNE1_DEAD_NO_BOND` snipes; stations without verified `T`-group tenth-degree remarks require a conservative `±0.55°C` rounding interval.
- **Code Enforcement:** [weather_metar_engine.py](file:///C:/Users/Anton/source/repos/Dominus/src/polymarket_research/weather_metar_engine.py).

### `D-007` — Correlated-Event Carry Cap (`15%` NAV), Instant-Merge `R0` Decoupling (`35%` NAV) & `< $500` Multi-Leg Quarantine
- **Status:** `UPDATED IN v10.1` (`2026-11-18 UTC`: `<= 15%` = `~$40.48` on carry/held exposure; `<= 35%` = `~$94.45` on zero-oracle-wait instant merges at `$269.85` NAV)
- **Decision:** Canonical event grouping keys weather events by `WXSTATION:{icao}`, crypto by `CRYPTO:{asset}`, and oracle questions by canonical `condition_id`, enforcing a strict **`<= 15.0%` reconciled NAV cap** across all `BOND1`, `BOND2`, `MKR_LOCK1`, weather, and held-to-resolution carry sleeves combined. Zero-oracle-wait instant-merge `0%`-fee `C1` (`mergePositions`) and pure-cash atomic `NegRiskAdapter` conversions (`NR2_PURE_CASH_CONVERT`, `NR2_SUBSET_LIQUID_YES_CONVERT`, `NR_M1_DEAD_SEED_OVERROUND`), which recycle `pUSD` cash immediately on-chain (`<5s`, `$0.00` open UMA carry), scale up to `instant_merge_r0_max_nav_pct = 0.35` (`35%` NAV, subject to `>= 1.50x` L2 depth and `max(4% NAV, $20.00)` free cash reserve). Sequential `>= 3`-leg non-atomic CLOB taker bundles remain quarantined below `$500` NAV unless atomic on-chain (`NegRiskAdapter`) or wallet-inventory-backed.

### `D-008` — Ontario (`CA-ON`) Jurisdiction Gate & Factual Venue Separation
- **Status:** `ENFORCED` (`Stage G` 6-venue read-only shadow certification active)
- **Decision:** Separates data availability, technical connectivity, onboarding eligibility, and live trading authorization. Secondary venues remain strictly in read-only shadow telemetry (`CROSS_VENUE_LIVE_EXECUTION_ENABLED = false`) until verified `CA-ON` account onboarding and explicit Owner live venue authorization.

### `D-009` — Three-Metric Valuation & External Cashflow Segregation Standard
- **Status:** `ENFORCED` (`2026-11-16 09:37 UTC`: `$214.023528` free `pUSD` + `$50.00` complete-set `LP_2A` = `$264.023528` book equity; `$0.00` disputed haircut)
- **Decision:** External deposits/sweeps ([polymarket_external_cashflows.json](file:///C:/Users/Anton/source/repos/Dominus/config/polymarket_external_cashflows.json)) are strictly segregated from realized trading P&L, simulated shadow benchmarks (`is_real_money = false`) are never mixed with live P&L, and Guaranteed-Floor NAV, Mark-to-Bid NAV, and Book Equity are tracked distinctly.

### `D-010` — `kraken-finland` `3,907 MiB` Swapless RAM Envelope & Local Stdlib `unittest` Standard
- **Status:** `ENFORCED`
- **Decision:** `kraken-finland` enforces `MemorySwapMax=0B` (`0` bytes swap). Heavy test suites are never executed on `kraken-finland`; all `117` repository test modules (`1,384+` tests) execute locally on Windows under zero-dependency standard library `unittest` (`tests/unittest_fixture_bridge.py`).

### `D-011` — Owner Sovereignty, Mandate Boundaries & Zero Silent Disabling
- **Status:** `LOCKED GOVERNANCE PRINCIPLE`
- **Decision:** [LIVE_TRADING_MANDATE.md](file:///C:/Users/Anton/source/repos/Dominus/LIVE_TRADING_MANDATE.md) is an Owner-controlled authorization boundary. Agents autonomously optimize policies, models, code, sizing, and R0 execution within the Mandate, never invent missing permissions or silently expand account-level capital/leverage limits, and surface factual external blockers via `ops/autonomy/BLOCKERS_AND_DEPENDENCIES.md`.

### `D-012` — Permanent Autonomous Profit Maximization Orchestrator & Cross-Process Relayer Quota Persistence
- **Status:** `ENFORCED` (`2026-11-16 UTC`)
- **Decision:**
  1. Establishes [`ops/autonomy/`](file:///C:/Users/Anton/source/repos/Dominus/ops/autonomy/AUTONOMY_CHARTER.md) and [`profit_orchestrator.py`](file:///C:/Users/Anton/source/repos/Dominus/src/paa_os/profit_orchestrator.py) as the canonical persistent orchestration and 24/7 supervision state bridge across recurring 6-hour Antigravity `/automation` cycles (`America/Toronto`, `pro` model) and `src/paa_os/` (`PAADirector`, `PAAMonitor`, `PAAIndependentSupervisor`).
  2. Enforces dual mutual exclusion (`AtomicMissionLock` + SQLite `execution_locks`), SHA-256 structured event deduplication, quantitative EV-per-risk backlog ranking, and stateless resume across session boundaries.
  3. Persists Polymarket Relayer V2 Builder daily submission counts and 429 reset timestamps atomically in `data/polymarket/relayer_v2_quota_state.json` with a `45/100` daily entry cap so daemon restarts and multi-process redemptions never erase the daily `55-tx` exit reserve guard.

### `D-013` — Permanent `kraken-finland` (`europe-north1-b`) Geography & `Stage G` Cross-Venue Retirement (`PCL-030`)
- **Status:** `UPDATED IN v10.15` (`2026-11-22 UTC`, Owner Directive)
- **Decision:**
  1. **Fixed Host Geography:** Production execution permanently resides on `kraken-finland` (`europe-north1-b`, Finland) because UK (`eu-west-2`) and surrounding EU jurisdictions are Polymarket geo-blocked. Autonomous agents must NEVER propose migrating to UK/geo-blocked EU regions.
  2. **`Stage G` Cross-Venue / ON-CA Retirement (`PCL-030`):** Per explicit Owner directive (`2026-11-22`, *"I stopped other exchanges + ON/CA - too weak and shallow"*), `polymarket-cross-venue-shadow.service`, `polymarket-cross-venue-shadow-watchdog.service`, and `polymarket-cross-venue-shadow-watchdog.timer` are permanently stopped and disabled to reclaim `~30%` CPU and `~262 MiB` RAM for 100% Polymarket profit maximization. `deploy_polymarket_live.py` and `paa_autonomous_controller.py` must never auto-enable or auto-restart these retired units.

### `D-014` — Polymarket Profit Maximization: Guarded `R1` Bands & `PCL-039` `LP_2A`/`S2` Pause (`PCL-030` / `PCL-039`)
- **Status:** `UPDATED IN v14.0` (`2026-11-29 UTC`, `PCL-039`)
- **Decision:**
  1. **Fam L Rewards/Rebate Quoter (`LP_2A_COVER_FLOOR_COMPLETE_SET` — PAUSED LIVE):** Paused in live production (`enable_v8_lp_2a_cover_floor_complete_set = false`, `v8_lp_2a_allow_managed_loss_quoter = false`, `freeze_domain_a_auto_graduation = true`) after `PCL-039` profitability forensics exposed uncompensated 1-leg scratch bleed and a `45s` stop-gap delay; re-enabling unattended is blocked by `PermissionGate` `lock_false_k`.
  2. **Fillable Guarded `R1` Bands (`SP2`/`B2` Active; `S2` PAUSED LIVE):** `S2` (`S2_EXACT_TWAP_LOCK`, `S2_RTDS_EXACT_TWAP_INTEGRATOR`, `enable_s2_twap_lock_live = false`) is paused live pending positive fee-adjusted EV verification. Guarded `SP2` (`Q4 <= 180s`) and `B2` (`<= 10h` TTE) remain strictly capped at `<= 3.0%` NAV (`$7.50` max clip) and governed by the shared UTC daily loss circuit breaker (`$7.50` net drawdown / `$12.00` gross loss / `3` losses per sleeve/day, fixed against open resting-quote deadlocks -> halts ONLY `R1`+`Fam L` until UTC rollover while pure-`R0` continues uninterrupted).

### `D-015` — Unified Execution Control Plane, Single Sources of Truth & Deploy-Safe Auto-Graduation Overlay (`PCL-035` / `PCL-039`)
- **Status:** `UPDATED IN v14.0` (`2026-11-29 UTC`, `PCL-039`)
- **Decision:**
  1. **Unified Execution Control Plane:** All execution engines (Harvester core, `LP_2A`, `SLL`/`BOND1`, `stage_c`, `PAAAccountant`, `audit_losing_trades`) MUST share canonical [`sleeve_registry.py`](file:///C:/Users/Anton/source/repos/Dominus/src/polymarket_research/sleeve_registry.py), [`market_math_and_ticks.py`](file:///C:/Users/Anton/source/repos/Dominus/src/polymarket_research/market_math_and_ticks.py), and [`execution_control_plane.py`](file:///C:/Users/Anton/source/repos/Dominus/src/polymarket_research/execution_control_plane.py) (`UnifiedExecutionCoordinator`: fail-closed cancel/query, unified tracked OIDs, cross-engine market locks, free-collateral allocator solving the Double-Reserve Deadlock, runtime orphan-order sweeper, and `data/polymarket/execution_control_plane_status.json` oversight telemetry).
  2. **Deploy-Safe Auto-Graduation Overlay:** `scripts/auto_graduate_shadow_winners.py` writes runtime promotions and rollbacks exclusively to `data/polymarket/auto_grad_config_overlay.json` (never mutating tracked `config/polymarket_strategy_and_risk.json`), with Domain A auto-graduation frozen (`freeze_domain_a_auto_graduation = true`) and Domain B retired (`18_B1`, `19_B2`, `24_B3`). `HotReloadConfigManager` merges `base + overlay` across all daemons so rollbacks apply unconditionally (`<2s` hot-reload).
  3. **Domain B Retirement (`PCL-039`):** `DOMAIN_B_REBATE_MAKER` (`18_B1`, `19_B2`, `24_B3`) is retired in `shadow_rewards_arena.py` and disabled live (`enable_domain_b_rebate_maker_live = false`), retaining its isolated `$4.00` net / `$6.00` gross / `3` losses/day failsafe defaults.

### `D-016` — Complete Retirement of `<1 MB` Bundle/File Size Ceilings & Two-Tier `unittest` QA Gate (`PCL-035` / `PCL-039`)
- **Status:** `UPDATED IN v14.0` (`2026-11-29 UTC`, `PCL-039`)
- **Decision:**
  1. **Complete Retirement of Artificial `1 MB` / `990 KB` / `980 KB` Caps:** All artificial byte ceilings and warnings across [`bundle_polymarket_all_in_one.py`](file:///C:/Users/Anton/source/repos/Dominus/scripts/bundle_polymarket_all_in_one.py), [`bundle_polymarket_full_codebase.py`](file:///C:/Users/Anton/source/repos/Dominus/scripts/bundle_polymarket_full_codebase.py), [`build_polymarket_dossier.py`](file:///C:/Users/Anton/source/repos/Dominus/scripts/build_polymarket_dossier.py), [`paa_autonomous_controller.py`](file:///C:/Users/Anton/source/repos/Dominus/scripts/paa_autonomous_controller.py), [`builder_and_deployer.py`](file:///C:/Users/Anton/source/repos/Dominus/src/paa_os/builder_and_deployer.py), [`config/paa_master_mandate.md`](file:///C:/Users/Anton/source/repos/Dominus/config/paa_master_mandate.md), and [`config/policies/PAA_DEPLOYMENT_POLICY.md`](file:///C:/Users/Anton/source/repos/Dominus/config/policies/PAA_DEPLOYMENT_POLICY.md) are permanently retired, while strict LF (`\n`) and `py_compile` canary gates remain enforced.
  2. **Two-Tier Release Gate (`D-010` Swapless Safe):** Every production deploy MUST pass **Tier-0** (local stdlib `unittest` suites in `LOCAL_DEPLOYED_MODELS_QA_GATE`) AND **Tier-1** ([`scripts/verify_prod_runtime_contracts.py`](file:///C:/Users/Anton/source/repos/Dominus/scripts/verify_prod_runtime_contracts.py), `<3s / <50 MiB` RSS on swapless `kraken-finland`).

### `D-017` — Requirement R3 Complete VM Cost Exclusion & M1/M2 Policy Synchronization (`PCL-039`)
- **Status:** `ENFORCED` (`2026-11-29 UTC`, Owner Requirement R3)
- **Decision:**
  1. **Zero VM Cost Deductions or Hurdles:** VM hosting expenses (`$24.67/mo`, `$0.8223/d`, `$0.034264/hr`, stale `$0.0730/hr`) are permanently excluded from all P&L calculations, net economic profit identities, daily projections, and opportunity hurdles (`prorated_vm_hourly_cost_usd = 0.0`, `DEFAULT_VM_HOURLY_COST_USD = 0.0`, `VM_HOURLY_COST_USD = 0.0`, `DAILY_VM_HURDLE_USD = 0.0`), while preserving backwards-compatible zeroed dict keys and optional keyword arguments.
  2. **Unified `d1_max_box_cost_net = 0.985` & Standing R0 Auto-Deploy Unblock:** Aligns `d1_max_box_cost_net = 0.985` across JSON, shadow daemon, `paa_autonomy_config.json`, `PAA_RISK_POLICY.md`, and `LIVE_TRADING_MANDATE.md`; unblocks `STANDING_R0_IMPROVEMENT` and `PLUMBING_0_PARAM`/`ENGINEERING_REPAIR` auto-promotion in `builder_and_deployer.py` while keeping `proposal_only_live_promotion = true` for unscoped proposals.

### `D-018` — Dual-Bucket Positive-CLV Governance & Mandatory 4-Part Graduation Gate (`POL-27` / `PCL-153`)
- **Status:** `ENFORCED` (`2026-12-13 UTC`, Owner-Authorized `DOMINUS v11.0`)
- **Decision:**
  1. **Formal Dual-Bucket Capital Separation:** Replaces binary `RISKLESS_PAA`-only vs. ad-hoc Barbell smuggling with two explicitly governed buckets: **Bucket 1 (Deterministic `R0` Base, `<= 88%` NAV, always-on)** and **Bucket 2 (Positive-CLV Geometric Growth Engine, `<= 45%` NAV, `0.50x` Fractional Kelly)**, maximizing long-run `E[log(1 + r)]` with `5%/day` as a stretch velocity benchmark (never a forced quota).
  2. **Mandatory Positive-CLV Graduation Gate (`POL-27`):** No non-R0 probabilistic track may graduate or hold live capital unless `avg_clv_bps >= +100.0 bps` (`barbell_min_clv_bps_for_graduation = 100.0`), `0%`-fee `POST_ONLY_MAKER` execution (`barbell_enforce_maker_only_bucket2 = true`), shadow-vs-live exit parity, and `1.5x` `PF >= 1.35`, `CI95_lo > 0`, `LBO > 0`, `BSS >= 0.03`. Permanently quarantines negative-CLV tracks (`T4B`, `T8D`, `T2E`, `T9J`, `T4G`, `T5B`, `T5H`, `T2B`); authorizes live Bucket-2 core `T4C`, `T2C`, `T5G`, and `<4h` `T4I`.
  3. **2-Leg Atomicity Reclassification (`POL-29`):** Non-atomic 2-leg maker-anchor / sequential cross-market boxes (`D1` cross-market, `R0_39`, `MODE_4B`, split-sell) are classified `R1_EXECUTION_RISK` rather than zero-loss `R0`; all legging-prone maker-anchor and split-sell flags stay `false`, and `D1` probation is tightened to `1` loss / `$2.00/day`.
- **Code Enforcement:** `tournament_graduation_evaluator.py`, `evaluate_barbell_graduation.py`, `auto_graduate_shadow_winners.py`, `graduated_tournament_live_executor.py`, `permissions.py`.

### `D-019` — Short-TTE (`<= 48h`) Positive-CLV Binary Exit Parity & `0%`-Fee Maker Enforcement (`POL-28` / `PCL-153`)
- **Status:** `ENFORCED` (`2026-12-13 UTC`, Owner-Authorized `DOMINUS v11.0`)
- **Decision:** Eliminates destructive `-25%` fixed-MTM `HARD_STOP_LOSS` bid-dip exits on `<= 48h` short-TTE positive-CLV binary options (`barbell_disable_mtm_stop_loss_short_tte_hours = 48.0`, resolving live `T4C` `-$22.89` stop-out drag vs. `+3.50%/d` shadow edge). Replaces blind MTM stops with ex-ante `0.50x` Fractional Kelly sizing (full-loss-at-expiry survivable), sharp-oracle `NEG_EV_SALVAGE` (only on verified external fair-value edge reversal), and higher-ROI `EARLY_TP` (`graduated_early_tp_min_roi = 0.35`, `graduated_early_tp_min_gain_px = 0.06`, `graduated_early_tp_fair_edge_margin = 0.02`), paired with strict `0%`-fee `POST_ONLY_MAKER` Bucket-2 entries (`barbell_enforce_maker_only_bucket2 = true`).
- **Code Enforcement:** `graduated_tournament_live_executor.py`, `holistic_strategy_governance.py`, `config/polymarket_strategy_and_risk.json`.

### `D-020` — Dynamic `-5%` NAV Bucket-2 Daily Loss Breaker & `10% / 20%` Rolling HWM Drawdown Governor (`POL-30` / `PCL-153`)
- **Status:** `ENFORCED` (`2026-12-13 UTC`, Owner-Authorized `DOMINUS v11.0`)
- **Decision:** Replaces static dollar-anchored Bucket-2 loss limits with live `%`-of-NAV scaling (`graduated_tournament_daily_net_loss_nav_pct = 0.05`, `graduated_tournament_daily_gross_loss_nav_pct = 0.08`, floored at `$3.00`, i.e., `$6.00 / $9.60` at `$120` NAV and scaling proportionally both up and down with NAV; halts ONLY Bucket 2 until `00:00 UTC` while Bucket 1 `R0` continues uninterrupted) plus a post-v11.0 rolling HWM drawdown governor (`barbell_hwm_reset_ts = 1797120000.0`): `-10%` HWM drawdown halves Bucket-2 Kelly (`barbell_hwm_throttle_dd_pct = 0.10`), `-20%` HWM drawdown pauses new Bucket-2 entries (`barbell_hwm_pause_dd_pct = 0.20`). Protected against unattended weakening in `PermissionGate.inspect_config_envelope()`.
- **Code Enforcement:** `stage_c_zero_loss_velocity.py`, `graduated_tournament_live_executor.py`, `holistic_strategy_governance.py`, `src/paa_os/permissions.py`.
