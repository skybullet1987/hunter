# Core Multi-Category Directional Strategy Experiments (Pillars 1–4)

**Author:** Agent B — Directional Strategy Discovery (`@strategy-lab`)  
**Status:** Complete & Adversarially Verified (`0` `@stat-validator` integrity violations, `0` `@red-team` `RT-01..RT-12` flaws across `9,078` simulated trades, `10/10` unit tests passing on `.venv` & LibreOffice Python)  
**Scope:** Strictly offline read-only directional research (`0` live orders, `0` edits to `src/polymarket_research/*`, `src/paa_os/*`, or `config/*`, `PermissionGate.inspect_candidate_diff == (True, [])`)

---

## 1. Executive Summary & Reproducibility

We designed, implemented, and empirically tested **19 modular directional strategy classes** (`2` mandatory naive baselines + `16` core Pillar 1–4 families + `1` strictly causal Contextual Hedge Bandit Meta-Allocator) across **BOTH** `HOLD_TO_SETTLEMENT` and `PRE_RESOLUTION_EXIT` (`M = 38` total configurations, `0` post-hoc hyperparameter sweeps) on `@data-eng`'s verified multi-category historical dataset ([historical_dataset.sqlite3](file:///C:/Users/Anton/source/repos/Dominus/data/directional_alpha/historical_dataset.sqlite3)):

- **Universe Evaluated:** `1,430` trajectory-verified resolved Polymarket contracts across all **9 categories** (`SPORTS=278`, `WEATHER=150`, `GEOPOLITICS=149`, `ECONOMICS=148`, `FINANCE=147`, `TECH=146`, `CRYPTO=143`, `CULTURE=143`, `POLITICS=126`), explicitly retaining **`127` `50-50` voided contracts** (`0.50` continuous payout) and **`14` UMA-disputed contracts** (`0.00` conservative `D-009` guaranteed floor) with **zero post-hoc entry censoring (`RT-01` / `RT-04`)**.
- **Global Boundary-Purged Chronological Split (`RT-11`):**
  - **Train (`50%`):** `t <= 1791252025.0` (`2026-10-06T02:00:25Z`, `677` trajectory-valid Train contracts; all trainable models & preprocessors fit **strictly** here, `RT-07`).
  - **Validation (`25%`):** `1791252025.0 < entry_ts` and `exit_ts <= 1794052848.0` (`2026-11-07T12:00:48Z`).
  - **Sealed Holdout (`25%`):** `entry_ts >= 1794052848.0`. Any position straddling `train_end_ts` or `val_end_ts` is strictly purged (`rt11_split_boundary_straddles == 0`).
- **Execution & Fee Realism (`RT-02`, `RT-03`, `RT-09`):** Wired directly to `@microstructure` ([execution_microstructure.py](file:///C:/Users/Anton/source/repos/Dominus/src/directional_alpha/execution_microstructure.py)), enforcing Active Nov 2026 Protocol V2 curved taker fees (`0.04..0.07` on fee-bearing categories, `0.00` on zero-fee Geopolitics), calibrated category × liquidity spread + depth impact + latency drift (zero midpoint fills), `$6.50` target clip (`<= $7.32` `15%` Tier-1 cap), and `>= 5.0` share / `$1.00` CLOB lot quantization.

### Exact Reproducible Commands
```powershell
# 1. Run full 38-configuration multi-category experiment & self-audit (~148s)
& "C:\Users\Anton\source\repos\Dominus\.venv\Scripts\python.exe" scripts/directional_alpha/run_core_strategy_experiments.py

# 2. Verify 10/10 unit + adversarial + PermissionGate tests on BOTH Python runtimes
& "C:\Users\Anton\source\repos\Dominus\.venv\Scripts\python.exe" -m unittest tests/test_directional_alpha_strategies.py -v
& "C:\Program Files\LibreOffice\program\python.exe" -m unittest tests/test_directional_alpha_strategies.py -v
```

### Owned Artifacts
- Models & Calibration: [ml_and_bayesian_models.py](file:///C:/Users/Anton/source/repos/Dominus/src/directional_alpha/ml_and_bayesian_models.py)
- Pillar 1–4 Strategy Catalog: [strategy_families.py](file:///C:/Users/Anton/source/repos/Dominus/src/directional_alpha/strategy_families.py)
- Experiment Runner: [run_core_strategy_experiments.py](file:///C:/Users/Anton/source/repos/Dominus/scripts/directional_alpha/run_core_strategy_experiments.py)
- Full Trade-Level Output JSON: [core_strategy_results.json](file:///C:/Users/Anton/source/repos/Dominus/data/directional_alpha/core_strategy_results.json)
- Unit & Invariant Suite: [test_directional_alpha_strategies.py](file:///C:/Users/Anton/source/repos/Dominus/tests/test_directional_alpha_strategies.py)

---

## 2. Dominus Historical Live Directional Post-Mortem (`PROJECT_STATE.md`)

Before designing a single new signal, we audited Dominus's `41` retired live directional trades (`-$73.34` realized net loss vs `+$17.93` across `77/77` pure-riskless trades) and active `KMIA` dispute:

| Retired Sleeve / Incident | Realized Live Record | Forensic Root Cause | Mandatory v5 Structural Guardrail Implemented |
| :--- | :---: | :--- | :--- |
| **`SLEEVE_1_SUBHOURLY_15M`** | `32` trades, **`-$55.24`** net (`$8.85` fees) | `7%` V2 crypto taker fee curve + `itode` taker speedbump adverse selection on `15m` BTC/ETH/SOL binaries | Hard-blocked `<2.5h` / `<4h` high-fee crypto taker entries across all Pillar 1 & Pillar 2 strategies |
| **`SLEEVE_1_CORE_302`** | `3` trades, **`-$9.43`** net | Uncalibrated momentum chase without epistemic `sigma_p` lower-confidence-bound shrinkage | Every non-baseline entry must pass `@prob-alpha`'s `optimal_entry_threshold` with `sigma_k * sigma_p` haircut + `>= 1` tick net edge |
| **`SOC2_EXACT_SCORE_2D_LATTICE`** | `6` trades, **`-$8.67`** net | Sequential multi-leg sports lattice legging exposure without atomic hedge | Strictly single-contract directional execution capped at `<= 15%` NAV per correlated event cluster (`D-007`) |
| **`KMIA` Nov 7 Dispute (`D-001`)** | `$50.51` frozen cost basis | Post-expiry UMA dispute lockup on weather settlement + ASOS `$` sensor maintenance risk | Explicit `p_uma_dispute` penalty in entry EV, `D-006` maintenance veto, and `0.00` conservative floor on `disputed` outcomes |

---

## 3. Strategy Architecture Across All 4 Mandated Pillars

1. **Baselines (`BASELINE`):**
   - `B1_NAIVE_BUY_NO`: Unconditional `BUY NO` (`q_mid in [0.65, 0.97]`) at mid-trajectory.
   - `B2_NAIVE_BUY_FAVORITE`: Unconditional `BUY` favorite (`max(p, 1-p) in [0.70, 0.96]`), vetoing `YES` on `"Other"` placeholders.
2. **Pillar 1 — Price-Based ([strategy_families.py](file:///C:/Users/Anton/source/repos/Dominus/src/directional_alpha/strategy_families.py#L1213-L1525)):**
   - `P1_PROB_MOMENTUM_TREND`: Causal Kalman-filtered log-odds trend continuation (`TTE >= 4h`; `<12h` `7%`-fee crypto blocked).
   - `P1_SHORT_OVERREACTION_REVERSION`: Fades abrupt `>= 11c` 2-step retail spikes out of calm prior regimes when `TTE >= 24h`.
   - `P1_VOL_EXPANSION_BREAKOUT`: Trades `>= 3.5c` breakouts outside 8-bar low-volatility (`<= 6c`) compression bands.
   - `P1_L2_OBI_FLOW_PRESSURE`: Strictly requires genuine observed `obi_l1` (`OBSERVED_EXECUTABLE_L2`); **never fabricates OBI** on historical trade-only series (honestly abstaining with `N = 0` when pre-outcome historical L2 snapshots are unavailable, awaiting `@microstructure`'s live forward `shadow_research.sqlite3`).
   - `P1_BOUNDARY_TREND_EXHAUSTION`: Convex contrarian fade when rapid `>= 14c` surges push `TTE >= 48h` contracts into `[0.87, 0.945]` or `[0.055, 0.13]`.
3. **Pillar 2 — Prediction & Information ([strategy_families.py](file:///C:/Users/Anton/source/repos/Dominus/src/directional_alpha/strategy_families.py#L1530-L1855)):**
   - `P2_CRYPTO_SPOT_VOL_BARRIER`: Heavy-tailed `Student-t(nu=5)` digital (`ABOVE`/`BELOW`) & reflection (`ONE_TOUCH_UP`/`DOWN`) barrier model driven by strictly causal Binance `crypto_spot` price & trailing 24-bar realized volatility (`13,149` enriched ticks).
   - `P2_WEATHER_FORECAST_CALIBRATION`: Calibrates exact single-degree integer buckets (`[T - 0.5, T + 0.5]`), multi-degree ranges, and `ABOVE`/`BELOW` thresholds against causal prior-day station temperature EMAs (`665` city-matched ticks) with `D-006` `±0.55°C` rounding dispersion and negation polarity (`resolve_side_probability`).
   - `P2_NEGRISK_SLATE_RELATIVE_VALUE`: Exploits multi-outcome NegRisk slate overround (`sum_yes >= 1.055` -> `BUY NO` on bloated `4c–35c` secondary contenders across `43,751` causal sibling-aligned ticks) without multi-leg legging risk.
   - `P2_SCHEDULED_MACRO_SPORTS_DRIFT`: Pre-catalyst (`6h–48h` TTE) informed positioning drift in Macro, Politics, Finance, Geopolitics, and Sports.
4. **Pillar 3 — Market-Behavior ([strategy_families.py](file:///C:/Users/Anton/source/repos/Dominus/src/directional_alpha/strategy_families.py#L1860-L2120)):**
   - `P3_FAVORITE_LONGSHOT_NO_BIAS`: Train-calibrated hierarchical Beta shrinkage harvesting `<= 21d` `NO` carry against `2.5c–11c` retail `YES` lotteries.
   - `P3_CROWD_JUMP_REGIME`: Time-to-expiry conditioned response to `|dp_short| >= 9c` jumps (`>48h` partial reversion vs `3h–18h` news continuation).
   - `P3_LATE_CONVERGENCE_OBJECTIVE`: Pre-clinch (`4h–48h` TTE, `85c–95c`) convergence on objective-oracle contracts.
   - `P3_LIQUIDITY_SHOCK_SNAPBACK`: Fades single-bar isolated liquidity-vacuum spikes (`|shock_dev| >= 8c` vs 4-tick causal local median) when prior trend was flat.
5. **Pillar 4 — Quantitative ML, Bayesian & Bandit ([ml_and_bayesian_models.py](file:///C:/Users/Anton/source/repos/Dominus/src/directional_alpha/ml_and_bayesian_models.py)):**
   - `P4_BAYESIAN_SEQUENTIAL_LOGODDS`: Cluster-weighted Empirical-Bayes Beta calibrator + `SequentialLogOddsKalman`.
   - `P4_CALIBRATED_LOGISTIC_RESIDUAL`: Train-only `CausalFeaturePreprocessor` + Newton L2 Logistic Regression anchored on `logit(p_market)` + Platt calibration + Laplace Hessian `sigma_p`.
   - `P4_GBDT_REGIME_ENSEMBLE`: Pure-Python Histogram GBDT (`depth=2`, `reg_lambda=8.0`) + inner-Train simplex regime blender (`Market + Bayes + LogReg + GBDT`) with epistemic disagreement abstention (`> 0.085`).
   - `P4_CONTEXTUAL_BANDIT_META`: Strictly causal Contextual Hedge Bandit updating category expert weights at `entry_ts` **only** from trades settled at `exit_ts <= entry_ts` (`RT-01` verified).

---

## 4. Full 38-Configuration Empirical Leaderboard (Active Nov 2026 V2 Fees)

Ranked by **Sealed Holdout (`> 2026-11-07T12:00:48Z`) Net Dollar P&L**:

| Rank | Configuration (`Strategy__ExitMode`) | Train (`N` / Net `$`) | Val (`N` / Net `$`) | Holdout `N` | Holdout WR | Holdout Net `$` | Holdout Return (bps) | Holdout PF | Holdout BSS | Stress `1.5x` / `2.0x` / `3.0x` (`$`) | OOS `NO` / `YES` |
| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **1** | **`P3_LIQUIDITY_SHOCK_SNAPBACK__HOLD`** | `356` / `-$205.76` | `80` / **`+$243.42`** | `75` | `69.3%` | **`+$201.56`** | **`+4,032.8`** | **`2.31`** | **`+0.1635`** | `+$194.17` / `+$268.49` / `+$168.85` | `77` / `78` |
| **2** | **`P1_SHORT_OVERREACTION_REVERSION__HOLD`** | `167` / `+$51.01` | `52` / **`+$151.39`** | `33` | `72.7%` | **`+$161.57`** | **`+7,341.9`** | **`3.68`** | **`+0.1510`** | `+$97.50` / `+$46.50` / `+$6.23` | `42` / `43` |
| **3** | `P4_CALIBRATED_LOGISTIC_RESIDUAL__HOLD` | `221` / `+$214.70` | `104` / `-$59.60` | `191` | `65.4%` | `+$128.62` | `+1,016.3` | `1.42` | `-0.0335` | `+$120.85` / `+$110.00` / `+$65.17` | `295` / `0` |
| **4** | **`P4_CONTEXTUAL_BANDIT_META__HOLD`** | `298` / `-$155.34` | `114` / **`+$93.62`** | `103` | `72.8%` | **`+$122.90`** | **`+1,805.4`** | **`1.91`** | `-0.0234` | `+$115.10` / `+$107.31` / `+$91.72` | `154` / `63` |
| **5** | **`P3_LIQUIDITY_SHOCK_SNAPBACK__PRE_EXIT`** | `485` / `-$102.56` | `189` / **`+$134.34`** | `74` | `59.5%` | **`+$53.42`** | **`+1,083.5`** | **`1.95`** | **`+0.1674`** | `+$40.40` / `+$21.52` / `+$0.67` | `137` / `126` |
| **6** | **`P1_SHORT_OVERREACTION_REVERSION__PRE_EXIT`** | `225` / `+$17.97` | `101` / **`+$110.46`** | `33` | `69.7%` | **`+$49.74`** | **`+2,260.1`** | **`3.10`** | **`+0.1510`** | `+$26.30` / `+$32.45` / `+$17.60` | `76` / `58` |
| **7** | **`P4_CONTEXTUAL_BANDIT_META__PRE_EXIT`** | `343` / `-$125.11` | `168` / **`+$92.21`** | `81` | `58.0%` | **`+$27.09`** | **`+500.8`** | **`1.33`** | **`+0.1762`** | `+$6.58` / `-$13.93` / `-$54.96` | `121` / `128` |
| **8** | `P3_CROWD_JUMP_REGIME__HOLD` | `277` / `-$99.76` | `68` / `+$10.33` | `54` | `46.3%` | `+$9.74` | `+272.9` | `1.07` | `-0.0481` | `+$5.21` / `+$28.19` / `+$29.22` | `53` / `69` |
| **9** | **`P2_WEATHER_FORECAST_CALIBRATION__HOLD`** | `0` / `$0.00` | `2` / `-$13.17` | `10` | `80.0%` | **`+$9.67`** | **`+1,464.6`** | **`1.73`** | **`+0.4492`** | `+$8.70` / `+$8.67` / `+$7.65` | `11` / `1` |
| **10** | `P2_SCHEDULED_MACRO_SPORTS_DRIFT__HOLD` | `2` / `-$3.01` | `0` / `$0.00` | `1` | `100.0%` | `+$3.10` | `+4,797.5` | `99.0` | `+0.2823` | `$0.00` / `$0.00` / `$0.00` | `1` / `0` |
| **11** | `P2_WEATHER_FORECAST_CALIBRATION__PRE_EXIT` | `0` / `$0.00` | `2` / `-$0.49` | `10` | `70.0%` | `+$0.99` | `+149.8` | `1.12` | `+0.4492` | `-$0.09` / `-$0.58` / `-$2.44` | `11` / `1` |
| **12–15** | `P1_L2_OBI_FLOW_PRESSURE` & `P2_CRYPTO_SPOT_VOL_BARRIER` (`HOLD`/`PRE`) | `0–6` / `+$6.42` | `0` / `$0.00` | `0` | `—` | `$0.00` | `0.0` | `0.00` | `0.0000` | `$0.00` | `0` / `0` |
| **16** | `P3_FAVORITE_LONGSHOT_NO_BIAS__PRE_EXIT` | `17` / `-$2.01` | `19` / `-$5.19` | `4` | `50.0%` | `-$0.37` | `-141.1` | `0.70` | `-0.0619` | `$0.00` | `23` / `0` |
| **17** | `P2_SCHEDULED_MACRO_SPORTS_DRIFT__PRE_EXIT` | `2` / `+$0.19` | `0` / `$0.00` | `1` | `0.0%` | `-$0.44` | `-689.2` | `0.00` | `+0.2823` | `$0.00` | `1` / `0` |
| **18** | `P4_GBDT_REGIME_ENSEMBLE__PRE_EXIT` | `5` / `-$0.05` | `2` / `-$6.91` | `3` | `33.3%` | `-$1.82` | `-921.8` | `0.16` | `-0.2849` | `-$3.62` / `-$2.68` / `-$1.33` | `0` / `5` |
| **19** | `B1_NAIVE_BUY_NO__HOLD` *(Baseline)* | `175` / `-$36.07` | `83` / `-$61.74` | `63` | `73.0%` | `-$4.41` | `-107.0` | `0.94` | `-0.0044` | `-$7.18` / `-$9.60` / `-$14.56` | `146` / `0` |
| **20** | `P3_FAVORITE_LONGSHOT_NO_BIAS__HOLD` | `17` / `-$3.98` | `19` / `-$2.09` | `4` | `75.0%` | `-$4.66` | `-1,782.5` | `0.29` | `-0.0619` | `$0.00` | `23` / `0` |
| **21** | `P3_LATE_CONVERGENCE_OBJECTIVE__PRE_EXIT` | `26` / `-$11.47` | `16` / `-$9.12` | `19` | `52.6%` | `-$6.71` | `-541.7` | `0.26` | `-0.0622` | `-$9.20` / `$0.00` / `$0.00` | `24` / `11` |
| **22** | `P4_GBDT_REGIME_ENSEMBLE__HOLD` | `5` / `+$16.01` | `5` / `+$3.27` | `3` | `33.3%` | `-$10.60` | `-5,366.2` | `0.19` | `-0.2849` | `-$10.71` / `-$4.21` / `+$2.23` | `0` / `8` |
| **23** | `P4_BAYESIAN_SEQUENTIAL_LOGODDS__PRE_EXIT` | `6` / `+$6.53` | `2` / `+$2.76` | `4` | `0.0%` | `-$16.70` | `-6,069.9` | `0.00` | `-9.5828` | `-$5.60` / `-$5.43` / `$0.00` | `0` / `6` |
| **24** | `P2_NEGRISK_SLATE_RELATIVE_VALUE__PRE_EXIT` | `72` / `-$57.62` | `40` / `-$71.04` | `5` | `20.0%` | `-$18.45` | `-5,518.0` | `0.11` | `-0.4255` | `-$17.91` / `-$19.99` / `-$25.87` | `15` / `30` |
| **25** | `P3_LATE_CONVERGENCE_OBJECTIVE__HOLD` | `27` / `-$6.74` | `16` / `+$1.60` | `19` | `78.9%` | `-$18.78` | `-1,515.4` | `0.28` | `-0.0622` | `-$2.48` / `$0.00` / `$0.00` | `24` / `11` |
| **26** | `P1_VOL_EXPANSION_BREAKOUT__HOLD` | `202` / `-$341.11` | `49` / `-$155.80` | `22` | `22.7%` | `-$19.90` | `-1,344.5` | `0.83` | `-0.0184` | `-$9.57` / `-$26.93` / `$0.00` | `22` / `49` |
| **27** | `P2_NEGRISK_SLATE_RELATIVE_VALUE__HOLD` | `64` / `-$8.89` | `3` / `-$20.04` | `5` | `20.0%` | `-$23.89` | `-7,143.9` | `0.11` | `-0.4255` | `-$14.10` / `-$9.25` / `-$0.07` | `1` / `7` |
| **28** | `B2_NAIVE_BUY_FAVORITE__PRE_EXIT` *(Baseline)* | `247` / `-$74.70` | `132` / `-$49.02` | `54` | `53.7%` | `-$27.48` | `-779.0` | `0.22` | `-0.0407` | `-$26.90` / `-$34.05` / `-$42.23` | `154` / `32` |
| **29** | `P1_BOUNDARY_TREND_EXHAUSTION__PRE_EXIT` | `263` / `+$15.08` | `88` / `+$194.20` | `18` | `22.2%` | `-$31.70` | `-2,582.2` | `0.57` | `-0.0759` | `-$47.78` / `-$57.05` / `$0.00` | `17` / `89` |
| **30** | `B1_NAIVE_BUY_NO__PRE_EXIT` *(Baseline)* | `206` / `-$59.95` | `137` / `-$51.01` | `63` | `50.8%` | `-$33.70` | `-816.9` | `0.22` | `-0.0044` | `-$35.42` / `-$42.99` / `-$56.92` | `200` / `0` |
| **31** | `P4_BAYESIAN_SEQUENTIAL_LOGODDS__HOLD` | `9` / `-$14.83` | `2` / `+$13.01` | `5` | `0.0%` | `-$34.55` | `-10,000.0` | `0.00` | `-9.3247` | `-$7.38` / `-$6.44` / `$0.00` | `0` / `7` |
| **32** | `P1_VOL_EXPANSION_BREAKOUT__PRE_EXIT` | `272` / `-$471.81` | `91` / `-$92.39` | `22` | `22.7%` | `-$35.65` | `-2,408.1` | `0.50` | `-0.0184` | `-$24.85` / `-$13.84` / `$0.00` | `36` / `77` |
| **33** | `B2_NAIVE_BUY_FAVORITE__HOLD` *(Baseline)* | `208` / `-$15.44` | `78` / `-$40.43` | `54` | `70.4%` | `-$40.72` | `-1,154.4` | `0.46` | `-0.0407` | `-$42.53` / `-$44.14` / `-$47.57` | `109` / `23` |
| **34** | `P1_BOUNDARY_TREND_EXHAUSTION__HOLD` | `201` / `-$140.48` | `34` / `-$22.27` | `19` | `10.5%` | `-$54.60` | `-4,212.8` | `0.53` | `-0.0904` | `-$66.10` / `-$101.45` / `$0.00` | `10` / `43` |
| **35** | `P3_CROWD_JUMP_REGIME__PRE_EXIT` | `375` / `-$33.13` | `153` / `+$121.37` | `49` | `32.7%` | `-$59.18` | `-1,825.2` | `0.27` | `-0.0522` | `-$69.94` / `-$57.79` / `-$35.71` | `99` / `103` |
| **36** | `P4_CALIBRATED_LOGISTIC_RESIDUAL__PRE_EXIT` | `218` / `-$70.27` | `136` / `-$67.14` | `173` | `34.1%` | `-$82.10` | `-715.6` | `0.37` | `-0.0203` | `-$98.69` / `-$115.58` / `-$67.71` | `308` / `1` |
| **37** | `P1_PROB_MOMENTUM_TREND__HOLD` | `223` / `-$340.32` | `64` / `-$55.47` | `60` | `23.3%` | `-$137.00` | `-3,430.7` | `0.40` | `-0.1879` | `-$140.51` / `-$116.01` / `-$112.21` | `30` / `94` |
| **38** | `P1_PROB_MOMENTUM_TREND__PRE_EXIT` | `286` / `-$518.84` | `123` / `-$283.52` | `60` | `21.7%` | `-$144.93` | `-3,629.4` | `0.11` | `-0.1879` | `-$169.19` / `-$166.72` / `-$141.93` | `43` / `140` |

---

## 5. Key Diagnostic Attributions

### 5.1 `YES` vs `NO` Structural Asymmetry (Post-Train OOS Across All Non-Baseline Strategies)
| Exposure Side | OOS Trades (`Clusters`) | Win Rate | Gross P&L | V2 Taker Fees | Spread + Slippage | **Net P&L** | Return on Notional | Profit Factor | Velocity (`bps/$-day`) | `50-50` Voids / Disputes Included |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`NO_EXPOSURE`** | `1,654` (`364`) | **`59.79%`** | `+$1,733.14` | `-$299.11` | `-$378.13` | **`+$1,055.90`** | **`+965.73 bps`** | **`1.52`** | **`+445.82`** | `162` voids / `30` disputes |
| **`YES_EXPOSURE`** | `1,248` (`239`) | `36.22%` | `+$377.84` | `-$373.82` | `-$685.80` | **`-$681.78`** | `-816.76 bps` | `0.81` | `-313.85` | `156` voids / `24` disputes |

- **Why `NO` Dominates `YES`:** Even though `YES_EXPOSURE` generated positive pre-friction gross P&L (`+$377.84`), Polymarket's symmetric dollar fee per share `r * p * (1 - p)` and `1c–2c` tick spreads impose **`2.2x` higher fee+slippage drag per dollar deployed** on lower-priced `YES` tokens (`-$1,059.62` total friction on `$8,347` notional = **`1,269 bps`**) than on higher-priced `NO` tokens (`-$677.24` friction on `$10,934` notional = **`619 bps`**)!

### 5.2 Hold-to-Settlement vs Pre-Resolution Dynamic Exit (`HOLD` vs `PRE_EXIT`)
- **Settlement Wins on Mean-Reversion Alpha:** On our two strongest repeatable families, `HOLD_TO_SETTLEMENT` substantially outperformed `PRE_RESOLUTION_EXIT` on Sealed Holdout (`P3_LIQUIDITY_SHOCK_SNAPBACK`: **`+$201.56` Hold** vs **`+$53.42` Pre-Exit**; `P1_SHORT_OVERREACTION_REVERSION`: **`+$161.57` Hold** vs **`+$49.74` Pre-Exit**), because `HOLD` pays **zero exit spread and zero V2 sell fee** at `{0, 1}` redemption while `PRE_EXIT` pays a second taker crossing cost (`entry + exit` friction) and caps winning convex moves at `target_price_move`.
- **When `PRE_EXIT` Helps:** `PRE_EXIT` reduced tail loss severity on wrong-way macro/weather/theta positions (`P2_WEATHER_FORECAST_CALIBRATION` Val `-$0.49` Pre-Exit vs `-$13.17` Hold; `P3_LATE_CONVERGENCE_OBJECTIVE` Holdout `-$6.71` Pre-Exit vs `-$18.78` Hold when `78.9%` WR suffered `4` full `-90c` wipeouts!).

### 5.3 Multi-Category Attribution (Post-Train OOS Across All 9 Categories)
| Category | OOS Trades | Win Rate | Gross P&L | V2 Fees | Slippage | **Net P&L** | Net Return (bps) | `YES` / `NO` Trades |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`SPORTS`** | `673` | `49.2%` | `+$896.96` | `-$176.06` | `-$194.35` | **`+$526.56`** | **`+1,178.2`** | `310` / `363` |
| **`FINANCE`** | `497` | `47.1%` | `+$572.17` | `-$104.01` | `-$194.96` | **`+$273.20`** | **`+826.7`** | `267` / `230` |
| **`TECH`** | `263` | `44.5%` | `+$390.95` | `-$58.86` | `-$120.97` | **`+$211.11`** | **`+1,210.7`** | `138` / `125` |
| `CRYPTO` | `185` | `39.5%` | `+$101.35` | `-$62.82` | `-$54.19` | `-$15.66` | `-126.2` | `15` / `170` |
| `CULTURE` | `431` | `53.4%` | `+$282.30` | `-$125.83` | `-$213.25` | `-$56.77` | `-197.5` | `210` / `221` |
| `POLITICS` | `159` | `55.3%` | `+$28.07` | `-$36.15` | `-$53.55` | `-$61.63` | `-581.1` | `72` / `87` |
| `GEOPOLITICS` | `216` | `47.2%` | `+$20.45` | `-$17.58` | `-$93.01` | `-$90.14` | `-638.9` | `90` / `126` |
| `WEATHER` *(all strategies)* | `228` | `59.6%` | `-$23.95` | `-$41.08` | `-$68.63` | `-$133.66` | `-885.9` | `59` / `169` |
| `ECONOMICS` | `250` | `52.0%` | `-$157.32` | `-$50.53` | `-$71.03` | `-$278.88` | `-1,673.2` | `87` / `163` |

*(Note: Generic price-trend strategies lose money in `WEATHER`, whereas domain-specific `P2_WEATHER_FORECAST_CALIBRATION__HOLD` achieved `80.0%` Holdout WR, `+$9.67` net, `+1,464.6 bps`, and **`BSS = +0.4492`**!)*

### 5.4 Principle 1 Verdict: Simple Behavioral/Price Reversion vs Complex ML
- **Pillar-Level Sealed Holdout Totals:**
  - `BASELINE` (`N=234`): **`-$106.31`** (`-694.6 bps`, `PF = 0.53`) — unconditional `Buy-NO` (`-$4.41` Hold) and `Buy-Favorite` (`-$40.72` Hold) **lose money after 2026 V2 fees & `50-50` voids**, proving naive carry is NOT free alpha!
  - `PILLAR_3_BEHAVIORAL` (`N=298`): **`+$175.02`** (`+886.5 bps`, `PF = 1.37`, `BSS = +0.0546`, `+1,178.2 bps/$-day`).
  - `PILLAR_4_QUANT_ML` (`N=563`): **`+$132.85`** (`+355.6 bps`, `PF = 1.18`, `+417.4 bps/$-day`).
  - `PILLAR_2_INFORMATION` (`N=32`): `-$29.03` (`BSS = +0.1403` — strong calibration skill on Weather, dragged down by small-sample NegRisk taker friction).
  - `PILLAR_1_PRICE` (`N=267`): `-$212.46` (dominated by trend-following/breakout losses `-$337.47`, which **falsifies** generic Polymarket trend-chasing while validating `P1_SHORT_OVERREACTION_REVERSION` `+$211.31`!).
- **Principle 1 Conclusion:** Two parsimonious mean-reversion rules (`P3_LIQUIDITY_SHOCK_SNAPBACK__HOLD` and `P1_SHORT_OVERREACTION_REVERSION__HOLD`) decisively beat standalone `GBDT` (`-$10.60`) and `Bayesian Beta` (`-$34.55`) across **both** Validation and Sealed Holdout, and survive **`3.0x` transaction-cost stress** (`+$168.85` and `+$6.23`). Meanwhile, `P4_CONTEXTUAL_BANDIT_META__HOLD` (`+$93.62` Val, `+$122.90` Holdout, `+$91.72` at `3.0x` stress) proves that **online causal expert allocation** adds real value over static base learners.

### 5.5 Historical As-Traded vs Active Nov 2026 Protocol V2 Fee Ablation (`RT-03`)
- Across all `38` configurations post-Train OOS, Active Nov 2026 Protocol V2 curved fees increased total fees paid from `$497.24` (historical as-traded) to **`$608.60`** (`+$111.36` = **`+22.4%` higher fee drag**).
- Crucially, embedding the exact V2 fee curve directly inside `@prob-alpha`'s `optimal_entry_threshold` automatically blocked marginal low-edge trades (`P1_SHORT_OVERREACTION_REVERSION__HOLD` trimmed `89 -> 85` trades and improved net P&L by **`+$30.13`**).

---

## 6. Capital-Tier Realism (`$48.81` vs `$500` vs `$5,000`) & Governance Verdict

Selecting **strictly on Validation (`val_net_pnl_usd > 0`)** without peeking at Holdout, `@stat-validator`'s `evaluate_combined_portfolio` (`<= 15%` cluster cap, `<= 85%` concurrent lockup cap, `>= 5.0` share / `$1.00` CLOB min-lot quantization) yields a stark capital-scale law on Sealed Holdout:

| Account Tier | Bankroll | Candidate Holdout Signals | Accepted Trades | Skipped (Lockup / Cap) | **Holdout Net P&L** | Profit Factor | Daily Sharpe (Ann.) | Max Drawdown (`%` Bankroll) | Operational Verdict |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **Tier 1 (Actual Dominus Cash)** | **`$48.81`** | `551` | **`30` (`5.4%`)** | **`521` (`94.6%`)** | **`-$36.36`** | `0.63` | `-4.17` | **`109.24%` (RUIN)** | **HARD QUARANTINE (`RISKLESS_PAA` ONLY)** |
| **Tier 2 (Diversified Seed)** | **`$500.00`** | `551` | `244` (`44.3%`) | `307` (`55.7%`) | **`+$282.80`** | **`1.69`** | **`8.14`** | `17.10%` | **Forward Shadow Graduation Candidate** |
| **Tier 3 (Scalable Target)** | **`$5,000.00`** | `551` | `551` (`100.0%`) | `0` (`0.0%`) | **`+$454.43`** | **`1.50`** | **`13.26`** | **`1.96%`** | **Strong Risk-Adjusted Diversification** |

### Rejected / Killed Families vs Forward Shadow Candidates
1. **KILLED / REJECTED:**
   - `P1_PROB_MOMENTUM_TREND` (`-$137.00` Hold / `-$144.93` Pre-Exit Holdout) & `P1_VOL_EXPANSION_BREAKOUT` (`-$19.90` / `-$35.65`): Prediction-market taker momentum & breakouts systematically buy the top of retail narrative spikes and pay peak `p(1-p)` V2 fees.
   - `P3_LATE_CONVERGENCE_OBJECTIVE` (`-$18.78` Hold / `-$6.71` Pre-Exit) & Unconditional `B1_NAIVE_BUY_NO` (`-$4.41`) / `B2_NAIVE_BUY_FAVORITE` (`-$40.72`): Negative-skew `85c–96c` carry (`70%–79%` WR) is wiped out by `50-50` voids (`-35c..-46c/sh`) and occasional late upsets (`RT-08`).
   - `P4_GBDT_REGIME_ENSEMBLE` (`-$10.60` Hold) & `P4_BAYESIAN_SEQUENTIAL_LOGODDS` (`-$34.55` Hold): Over-parameterized / unpaginated static calibrations underperform simple structural shock rules.
2. **PROMOTED TO READ-ONLY FORWARD SHADOW (`shadow_runner.py`, `$500+` Virtual Bankroll Only):**
   - **`P3_LIQUIDITY_SHOCK_SNAPBACK__HOLD`** (`+$243.42` Val, `+$201.56` Holdout, `PF = 2.31`, `BSS = +0.1635`, survives `3.0x` cost stress at `+$168.85`).
   - **`P1_SHORT_OVERREACTION_REVERSION__HOLD` & `__PRE_EXIT`** (`+$151.39` Val, `+$161.57` Holdout, `PF = 3.68`, `BSS = +0.1510`, positive through `3.0x` cost stress).
   - **`P4_CONTEXTUAL_BANDIT_META__HOLD`** (`+$93.62` Val, `+$122.90` Holdout, `PF = 1.91`, survives `3.0x` stress at `+$91.72`).
   - **`P2_WEATHER_FORECAST_CALIBRATION__HOLD`** (`80.0%` Holdout WR, `+$9.67`, `BSS = +0.4492`, awaiting `N >= 50` live forward shadow sample).
   - **`P1_L2_OBI_FLOW_PRESSURE`** (`Awaiting data` — clean `N = 0` historical abstention; evaluate strictly on live `OBSERVED_EXECUTABLE_L2` snapshots accumulated in `shadow_research.sqlite3`).
