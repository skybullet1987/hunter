# Dominus v10.0 Architecture, Governance & Risk Decisions Log (`DECISIONS.md`)

**Last Updated:** `2026-11-16 09:45 UTC`  
**Governance Authority:** [LIVE_TRADING_MANDATE.md](file:///C:/Users/Anton/source/repos/Dominus/LIVE_TRADING_MANDATE.md) (Tier 0 Supreme Charter)  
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
- **Status:** `ENFORCED` (`100.0%` pure-riskless live win rate; `CAL1` & `COND1` unblocked via `PCL-001`; `"enable_ungraduated_v3_math_live": false` via `PCL-002`)
- **Decision:** Directional R2 crypto/sports sleeves (`SLEEVE_1_SUBHOURLY_15M`, `SLEEVE_1_CORE_302`, `SOC2_EXACT_SCORE_2D_LATTICE`) are hard-locked in shadow mode (`directional.riskless_only_mode = true`). Only validated R0 locked-in arbitrage sleeves (`D1`, `C1`, `CAL1`, `COND1`, `BOND1`, `BOND2`, `MKR_LOCK1`, `CLINCH_DEAD_SPLIT_LOCK`, `NR_M1`, `NR2`, `V8_LP_2A`, `V8_LP_2B`) execute live within the approved mandate.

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

### `D-013` — Permanent `kraken-finland` (`europe-north1-b`) Geography & Passive `168h` `Stage G` Non-Interference
- **Status:** `LOCKED OPERATIONAL INVARIANT` (`2026-11-18 UTC`)
- **Decision:**
  1. **Fixed Host Geography:** Production execution permanently resides on `kraken-finland` (`europe-north1-b`, Finland) because UK (`eu-west-2`) and surrounding EU jurisdictions are Polymarket geo-blocked. Autonomous agents and orchestrator cycles must NEVER propose migrating to UK/geo-blocked EU regions (`evaluate_candidate_economics` rejects geo-blocked migration items) and must optimize specifically for `~30ms`-tolerant single-venue Polymarket `R0` edges (FIFO `#1` `0%`-fee Maker locks/rebates, `D1`/`CAL1`/`COND1`/`SP3` dominance boxes, and atomic CTF/NegRisk conversions).
  2. **Passive `Stage G` Data Collection:** `polymarket-cross-venue-shadow.service` (`Stage G` / `ForecastEx` / `STX`) operates strictly in uninterrupted `168h` passive background telemetry collection; deployments and optimization cycles must NEVER touch or restart `polymarket-cross-venue-shadow.service`.
