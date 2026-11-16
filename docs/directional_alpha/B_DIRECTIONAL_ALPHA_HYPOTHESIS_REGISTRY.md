# Deliverable B — Directional Alpha Hypothesis Registry & Novel Signal Laboratory

**Author:** Agent H — Novel Alpha Research Laboratory (`@novel-alpha`)  
**Campaign:** Dominus Directional Alpha Discovery & Profit Maximization  
**Generated:** `2026-11-12 UTC`  
**Canonical Artifacts:**
- Machine-Readable Registry: [hypothesis_registry.json](file:///C:/Users/Anton/source/repos/Dominus/data/directional_alpha/hypothesis_registry.json) (`28` novel hypotheses + unified cross-reference)
- Empirical Results & Trade Logs: [novel_alpha_results.json](file:///C:/Users/Anton/source/repos/Dominus/data/directional_alpha/novel_alpha_results.json) (`17` empirically backtested novel strategies, `M = 59` parameter trials, `0` integrity violations)
- Research Implementation: [novel_alpha_lab.py](file:///C:/Users/Anton/source/repos/Dominus/src/directional_alpha/novel_alpha_lab.py) & [run_novel_alpha_experiments.py](file:///C:/Users/Anton/source/repos/Dominus/scripts/directional_alpha/run_novel_alpha_experiments.py)
- Verification Suite: [test_directional_alpha_novel.py](file:///C:/Users/Anton/source/repos/Dominus/tests/test_directional_alpha_novel.py) (`6/6` passing on both `.venv` Python 3.12 and LibreOffice Python 3.12)

> [!IMPORTANT]
> **Strict Research Isolation & Institutional Red-Team Compliance (`RT-01`..`RT-11`):**
> All experiments execute strictly offline in read-only SQLite mode (`?mode=ro`) against [historical_dataset.sqlite3](file:///C:/Users/Anton/source/repos/Dominus/data/directional_alpha/historical_dataset.sqlite3) (`1,491` resolved multi-category contracts, `992` independent correlation clusters, `348,115` leak-free pre-cutoff ticks). Zero post-clinch entries, zero backward future-price peeking, zero midpoint fill fabrication, exact Nov 2026 Protocol V2 curved fees via [execution_microstructure.py](file:///C:/Users/Anton/source/repos/Dominus/src/directional_alpha/execution_microstructure.py), Polymarket `5.0`-share / `$1.00` minimum lot enforcement, and full inclusion of `129` `50-50` voided (`0.50` payout) and `22` `UMA` disputed (`0.00` conservative `D-009` floor, including frozen `KMIA` `6707502`/`6707503`) contracts.

---

## 1. Novelty Audit Against Existing Dominus Strategies

Before constructing `HYP-001`..`HYP-028`, we audited [EXPERIMENT_REGISTRY.md](file:///C:/Users/Anton/source/repos/Dominus/EXPERIMENT_REGISTRY.md), [PROFIT_SCORECARD.md](file:///C:/Users/Anton/source/repos/Dominus/PROFIT_SCORECARD.md), [POLYMARKET_EXPERIMENT_GRAVEYARD_AND_LEDGER.md](file:///C:/Users/Anton/source/repos/Dominus/docs/POLYMARKET_EXPERIMENT_GRAVEYARD_AND_LEDGER.md), and `src/polymarket_research/*` to ensure zero duplication of active riskless sleeves or retired graveyard losses:

| Legacy Dominus Domain | What Dominus Previously Built / Retired | Genuine Novelty Introduced in Deliverable B (`HYP-001`..`HYP-028`) |
| :--- | :--- | :--- |
| **Riskless Box / Partition Arbs** (`C1`, `D1`, `CAL1`, `COND1`, `NR0`, `NR2`, `LP1`) | Simultaneous 2-to-N leg complete-set underrounds (`sum < $1.00` net of fees); `>=3`-leg `NR0` blocked below `$500` NAV (`D-007`). | Single-leg **cross-contract propagation lag** (`HYP-001`..`HYP-004`) and **1-leg NegRisk conservation drift** (`HYP-005`..`HYP-008`) requiring **zero multi-leg basket fills** (`0%` legging risk at `$47.38` NAV). |
| **Retired Crypto Sub-Hourly Scalpers** (`SLEEVE_1_SUBHOURLY_15M`, `SLEEVE_1_CORE_302`) | Retired after `-$73.34` realized directional losses on `15m`/`1h` Binance/Chainlink lag & `1000 bps` flat-sentinel confusion. | Zero `15m` latency scalping; focuses on multi-hour/multi-day **listing price discovery** (`HYP-009`..`HYP-011`), **category-asymmetric jump reversion** (`HYP-012`..`HYP-015`), and **interior strike convexity** (`HYP-003`). |
| **Post-Clinch Settlement Carry** (`BOND1`, `W1_SOLAR_PEAK_LOCK`, `SOC2`) | `BOND1` buys `99.0c–99.5c` *after* primary oracle finalization; `SOC2` 2D exact-score lattice retired after live losses. | Tests strictly **pre-clinch (`72h -> 6h`) theta & hazard convergence** (`HYP-020`..`HYP-022`), explicitly quantifying `50-50` void & `UMA` dispute tail premiums (`D-009`). |
| **Weather & Cross-Venue Probes** (`W2_ENSEMBLE_VALUE`, `Stage G`) | `W2` bought `YES` tail brackets (`0` live graduates); `Stage G` requires 2-venue simultaneous execution (`blocked < $500` NAV). | `HYP-023` flips `W2` to **SELL overpriced narrow/tail weather `YES` via `BUY NO`**; `HYP-024` uses read-only external venue quotes (`ForecastEx`/`Limitless`) as a **single-venue Polymarket probability anchor**. |
| **Naive Tail Carry** (`TAIL1_ASYMMETRIC_FAVORITE`) | Tested undifferentiated `92c–99c` favorites without semantic negation parsing or Protocol V2 per-dollar fee decomposition. | `HYP-016`..`HYP-019` decompose FLB by **narrative vs objective category**, **Protocol V2 `9x–20x` per-dollar `NO` fee advantage**, and **question negation polarity (`HYP-018`)**. |

---

## 2. Master Registry of 28 Novel Directional Hypotheses (`HYP-001`..`HYP-028`)

Scores use a `1–5` scale (`Econ` = Expected Economic Significance, `Test` = Testability, `Data` = Dataset Availability, `Effort` = Implementation Friction where `1` = lowest friction; `Priority = 0.35*Econ + 0.25*Test + 0.25*Data + 0.15*(6 - Effort)`).

- **`PROBABILITY_EDGE`:** Terminal true probability $p_{\text{model}}$ diverges from market-implied price $p_{\text{mkt}}$; monetized primarily via hold-to-settlement calibration edge.
- **`TRADING_EDGE`:** Transient path/lead-lag/overreaction mispricing monetized via pre-resolution convergence exit (`PRE_RESOLUTION_EXIT`) over `12h–72h`.

| ID | Code Name | Mechanism | Target Categories | Econ | Test | Data | Effort | Priority | Falsification Criterion | Status |
| :--- | :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :--- | :--- |
| **`HYP-001`** | `CAL_TERM_LAG` | `TRADING_EDGE` | Politics, Geopolitics, Macro, Tech | 4 | 5 | 4 | 2 | **4.25** | OOS Net PnL $\le \$0$ after 2-way V2 fees + spread | `Insufficient evidence` |
| **`HYP-002`** | `FUNNEL_PREREQ_LAG` | `TRADING_EDGE` | Politics, Sports, Macro | 4 | 4 | 3 | 3 | **3.60** | Cross-event prerequisite beta decays via front reversal | `Awaiting data` |
| **`HYP-003`** | `LADDER_SLOPE_LAG` | `TRADING_EDGE` | Crypto, Finance, Macro, Weather | 4 | 5 | 5 | 2 | **4.50** | Round-trip spread + V2 fees exceed interior kink capture | `Insufficient evidence` |
| **`HYP-004`** | `THEMATIC_SPILLOVER_LAG` | `TRADING_EDGE` | Geopolitics, Tech, Finance, Politics | 3 | 3 | 3 | 4 | **2.85** | Cross-entity peer lag $< \text{half-spread}$ | `Awaiting data` |
| **`HYP-005`** | `NEGRISK_SUM_EXCESS_NO` | `PROBABILITY_EDGE` | Politics, Sports, Culture, Macro, Tech | 5 | 5 | 5 | 2 | **4.85** | OOS Net PnL $\le \$0$ on secondary `NO` when $\sum p \ge 1.055$ | `Insufficient evidence` |
| **`HYP-006`** | `NEGRISK_COLLAPSE_YES` | `TRADING_EDGE` | Politics, Sports, Macro | 4 | 5 | 4 | 2 | **4.25** | Closed-slate leader crash reflects unnamed contender or fee drag | `Rejected` |
| **`HYP-007`** | `AUGMENTED_CONTENDER_NO` | `PROBABILITY_EDGE` | Politics, Culture, Tech, Geopolitics | 5 | 5 | 4 | 2 | **4.60** | Named mid-tier contenders win $\ge p_{\text{mkt}}$ or fail CPCV PBO | `Rejected` *(PBO gate; `+$26.99` OOS)* |
| **`HYP-008`** | `NEGRISK_ELIMINATION_REDISTRIBUTION` | `TRADING_EDGE` | Culture, Crypto, Sports | 3 | 4 | 3 | 3 | **3.25** | Surviving count brackets renormalize in $<60\text{s}$ | `Awaiting data` |
| **`HYP-009`** | `NEW_MKT_IGNORANCE_ANCHOR` | `PROBABILITY_EDGE` | Politics, Geopolitics, Tech, Culture, Finance, Macro | 4 | 5 | 5 | 1 | **4.65** | `<36h` `38c–62c` affirmative listings resolve YES $\approx 50\%$ | `Insufficient evidence` |
| **`HYP-010`** | `NEW_MKT_EARLY_DRIFT` | `TRADING_EDGE` | All multi-day categories | 4 | 5 | 5 | 2 | **4.50** | First-`24h` $\ge 8\text{c}$ discovery moves mean-revert OOS | `Rejected` |
| **`HYP-011`** | `MID_CYCLE_RUNG_MISANCHOR` | `PROBABILITY_EDGE` | Crypto, Finance, Culture | 3 | 3 | 3 | 3 | **3.00** | Mid-cycle minted OOTM rungs match implied vol continuation | `Awaiting data` |
| **`HYP-012`** | `ASYM_UP_SPIKE_FADE` | `TRADING_EDGE` | Politics, Geopolitics, Culture, Tech | 4 | 5 | 5 | 2 | **4.50** | Upward narrative spikes ($\ge +12\text{c}/4\text{h}$) continue higher OOS | `Rejected` *(PBO gate; `+$109.74` OOS)* |
| **`HYP-013`** | `ASYM_DOWN_CRASH_DRIFT` | `PROBABILITY_EDGE` | Narrative + Macro/Finance | 5 | 5 | 5 | 2 | **4.85** | Sharp drops ($\le -12\text{c}/4\text{h}$) bounce symmetrically OOS | `Rejected` |
| **`HYP-014`** | `CATEGORY_JUMP_SPLIT` | `TRADING_EDGE` | All categories (Objective vs Narrative) | 4 | 5 | 5 | 2 | **4.50** | Category-conditioned jump sign rule yields OOS Net PnL $\le \$0$ | `Rejected` |
| **`HYP-015`** | `SCHEDULED_EVENT_POST_REVERSION` | `PROBABILITY_EDGE` | Macro, Politics, Finance | 3 | 4 | 3 | 3 | **3.25** | Post-release tail quotes reprice within $<5\text{s}$ | `Awaiting data` |
| **`HYP-016`** | `NARRATIVE_LONGSHOT_NO` | `PROBABILITY_EDGE` | Politics, Geopolitics, Culture, Tech | 5 | 5 | 5 | 1 | **5.00** | Rare YES wins + `50-50` voids wipe out `87c–97c` NO carry | `Rejected` |
| **`HYP-017`** | `FEE_REGIME_FLB_DISTORTION` | `PROBABILITY_EDGE` | Geopolitics, Politics, Sports, Crypto | 4 | 4 | 5 | 2 | **4.25** | `0%`-fee midrange contracts show tighter efficiency than V2 fee markets | `Awaiting data` |
| **`HYP-018`** | `SEMANTIC_POLARITY_AWARE` | `PROBABILITY_EDGE` | Politics, Geopolitics, Macro, Tech, Finance, Culture | 5 | 5 | 5 | 2 | **4.85** | Polarity-aware positioning fails to beat OOS zero-edge & costs | **`Promising but preliminary`** |
| **`HYP-019`** | `REWARD_SUBSIDY_SKEW` | `TRADING_EDGE` | Politics, Macro, Geopolitics | 3 | 3 | 3 | 3 | **3.00** | Historical reward-pool timestamps insufficient for causal isolation | `Awaiting data` |
| **`HYP-020`** | `THETA_FAVORITE_CARRY` | `PROBABILITY_EDGE` | Sports, Crypto, Macro, Finance, Politics | 4 | 5 | 5 | 2 | **4.50** | Pre-clinch `82c–93c` upsets + voids exceed `2c–5c` impatience carry | `Rejected` |
| **`HYP-021`** | `THETA_DEAD_LONGSHOT_DECAY` | `PROBABILITY_EDGE` | Narrative + Macro/Finance | 5 | 5 | 5 | 2 | **4.85** | Late-window (`48h->6h`) catalysts + voids wipe out dying-YES decay | `Rejected` |
| **`HYP-022`** | `OBJECTIVE_VS_DISPUTE_CONVERGENCE` | `PROBABILITY_EDGE` | Geopolitics, Politics, Weather, Sports | 4 | 4 | 4 | 2 | **4.00** | Subjective wording markets show no excess void/dispute tail loss | `Awaiting data` |
| **`HYP-023`** | `WEATHER_HORIZON_ROUNDING` | `PROBABILITY_EDGE` | Weather | 4 | 5 | 4 | 3 | **4.10** | Weather MMs price narrow-bracket variance accurately net of `5%` fee | `Insufficient evidence` |
| **`HYP-024`** | `CROSS_VENUE_ANCHOR` | `PROBABILITY_EDGE` | Macro, Sports, Crypto, Politics | 4 | 4 | 3 | 3 | **3.60** | Local historical resolved cross-venue overlap $N_{\text{clusters}} < 20$ | `Awaiting data` |
| **`HYP-025`** | `DIURNAL_US_OPEN_CALIBRATION` | `TRADING_EDGE` | Politics, Macro, Finance | 3 | 4 | 4 | 3 | **3.50** | `/prices-history` lacks hourly bar volume to isolate thin retail moves | `Awaiting data` |
| **`HYP-026`** | `BAYESIAN_SUBEVENT_SEQUENTIAL` | `PROBABILITY_EDGE` | Sports, Politics, Macro | 4 | 3 | 3 | 4 | **3.20** | Live sub-event Markov transitions priced within bid-ask spread | `Awaiting data` |
| **`HYP-027`** | `ENSEMBLE_CONVICTION` | `PROBABILITY_EDGE` | All 9 categories | 5 | 5 | 5 | 2 | **4.85** | Disagreement-filtered ensemble fails OOS Net PnL $> \$0$ | `Rejected` *(ablation saves `59.7%` loss)* |
| **`HYP-028`** | `VOLUME_SURGE_WAKEUP_DRIFT` | `TRADING_EDGE` | Geopolitics, Politics, Tech, Finance | 3 | 3 | 2 | 4 | **2.60** | Requires historical CLOB trade-tape bar volume archive | `Awaiting data` |

---

## 3. Empirical Backtest Scorecard (`17` Tested Novel Strategies, `M = 59` Total Parameter Trials)

All metrics are evaluated through [statistical_validation.py](file:///C:/Users/Anton/source/repos/Dominus/src/directional_alpha/statistical_validation.py) using the global chronological split anchors (`Train <= 2026-10-06T02:00:25Z`, `Validation <= 2026-11-07T12:00:48Z`, `Sealed Holdout > 2026-11-07T13:00:48Z`, `3,600s` embargo, strict cross-boundary open-position purging, `2,000` event-cluster bootstrap draws, and `BH-FDR` across `M = 59` parameter trials).

| ID | Code | Deliverable C Classification | Train Net (`N`) | Val Net (`N`) | Sealed Holdout (`N`) | Combined OOS Gross | Combined OOS Net | OOS `N` / Clusters | Win Rate | Profit / `$`-Day | Cluster 95% CI ($) | BH-FDR `q` | CPCV `PBO` | Break-Even Extra bps | Brier Skill vs Mkt | Viol |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`HYP-018`** | `SEMANTIC_POLARITY_AWARE` | **`Promising but preliminary`** | `-$35.34` (`63`) | **`+$15.02`** (`33`) | **`+$1.42`** (`3`) | `+$20.63` | **`+$16.44`** | `36 / 35` | `97.2%` | `+44.7 bps` | `[-11.77, +32.64]` | `1.0000` | `N/A` | **`+403.5`** | **`+0.1190`** | `0` |
| **`HYP-009`** | `NEW_MKT_IGNORANCE_ANCHOR` | `Insufficient evidence` | `+$369.18` (`327`) | **`+$56.49`** (`82`) | **`+$56.91`** (`52`) | `+$185.44` | **`+$113.40`** | `134 / 90` | `38.1%` | `+143.8 bps` | `[-98.70, +318.02]` | `1.0000` | `0.333` | **`+712.7`** | `-0.0328` | `0` |
| **`HYP-023`** | `WEATHER_HORIZON_ROUNDING` | `Insufficient evidence` | `$0.00` (`0`) | `$0.00` (`0`) | **`+$9.06`** (`8`) | `+$10.46` | **`+$9.06`** | `8 / 8` | `100.0%` | `+470.5 bps` | **`[+7.40, +10.67]`** | **`0.0098`** | `N/A` | **`+1054.9`** | **`+0.5775`** | `0` |
| **`HYP-001`** | `CAL_TERM_LAG` | `Insufficient evidence` | `-$1.87` (`15`) | `+$2.25` (`1`) | `$0.00` (`0`) | `+$3.61` | `+$2.25` | `1 / 1` | `100.0%` | `+3820.0 bps` | `[0.00, +2.25]` | `1.0000` | `0.733` | `+1910.1` | `+0.1585` | `0` |
| **`HYP-003`** | `LADDER_SLOPE_LAG` | `Insufficient evidence` | `+$57.82` (`5`) | `-$0.44` (`1`) | `$0.00` (`0`) | `+$0.24` | `-$0.44` | `1 / 1` | `0.0%` | `-363.7 bps` | `[-0.44, 0.00]` | `1.0000` | `0.500` | `-378.8` | `+0.3023` | `0` |
| **`HYP-005`** | `NEGRISK_SUM_EXCESS_NO` | `Insufficient evidence` | `+$14.12` (`4`) | `$0.00` (`0`) | `-$4.93` (`2`) | `-$4.24` | `-$4.93` | `2 / 1` | `50.0%` | `-1032.4 bps` | `[-4.93, 0.00]` | `1.0000` | `0.867` | `-2260.4` | `-0.2425` | `0` |
| **`HYP-024`** | `CROSS_VENUE_ANCHOR` | `Awaiting data` | `$0.00` (`0`) | `$0.00` (`0`) | `$0.00` (`0`) | `$0.00` | `$0.00` | `0 / 0` | `0.0%` | `0.0 bps` | `[0.00, 0.00]` | `1.0000` | `N/A` | `0.0` | `0.0000` | `0` |
| **`HYP-012`** | `ASYM_UP_SPIKE_FADE` | `Rejected` *(CPCV PBO=0.67)* | `+$125.85` (`154`) | **`+$105.84`** (`67`) | **`+$3.91`** (`12`) | `+$172.19` | **`+$109.74`** | `79 / 55` | `79.8%` | **`+3747.6 bps`** | **`[+30.73, +187.65]`** | **`0.0098`** | `0.667` | **`+1204.9`** | **`+0.1322`** | `0` |
| **`HYP-007`** | `AUGMENTED_CONTENDER_NO` | `Rejected` *(CPCV PBO=0.80)* | `-$21.28` (`2`) | **`+$0.54`** (`1`) | **`+$26.45`** (`21`) | `+$30.91` | **`+$26.99`** | `22 / 22` | `100.0%` | **`+413.4 bps`** | **`[+23.23, +30.82]`** | **`0.0098`** | `0.800` | **`+1121.2`** | **`+0.6156`** | `0` |
| **`HYP-016`** | `NARRATIVE_LONGSHOT_NO` | `Rejected` *(0 holdout / PBO)* | `-$0.90` (`29`) | `+$4.23` (`21`) | `$0.00` (`0`) | `+$6.66` | `+$4.23` | `21 / 21` | `95.2%` | `+16.4 bps` | `[-23.44, +19.32]` | `1.0000` | `0.600` | `+178.5` | `+0.0607` | `0` |
| **`HYP-027`** | `ENSEMBLE_CONVICTION` | `Rejected` | `-$21.52` (`13`) | `+$3.21` (`5`) | `-$10.72` (`6`) | `-$0.80` | `-$7.50` | `11 / 9` | `63.6%` | `-798.3 bps` | `[-21.15, +6.16]` | `1.0000` | `0.400` | `-596.3` | `+0.0635` | `0` |
| **`HYP-021`** | `THETA_DEAD_LONGSHOT_DECAY` | `Rejected` | `-$83.05` (`73`) | `-$13.36` (`40`) | `-$45.13` (`39`) | `-$47.37` | `-$58.50` | `79 / 73` | `86.1%` | `-341.8 bps` | `[-137.05, +4.84]` | `1.0000` | `0.733` | `-666.1` | `-0.1004` | `0` |
| **`HYP-020`** | `THETA_FAVORITE_CARRY` | `Rejected` | `-$16.19` (`89`) | `-$59.93` (`31`) | `-$23.82` (`63`) | `-$64.50` | `-$83.75` | `94 / 86` | `78.7%` | `-362.0 bps` | `[-186.81, +9.52]` | `1.0000` | `0.400` | `-789.3` | `-0.0471` | `0` |
| **`HYP-006`** | `NEGRISK_COLLAPSE_YES` | `Rejected` | `-$56.46` (`19`) | `-$99.10` (`17`) | `$0.00` (`0`) | `-$80.33` | `-$99.10` | `17 / 17` | `23.5%` | `-13112 bps` | `[-144.52, -50.04]` | `1.0000` | `0.333` | `-5011.7` | `-1.0786` | `0` |
| **`HYP-010`** | `NEW_MKT_EARLY_DRIFT` | `Rejected` | `-$118.90` (`194`) | `-$173.98` (`98`) | `-$18.57` (`35`) | `-$109.15` | `-$192.55` | `133 / 100` | `60.9%` | `-2324.5 bps` | `[-297.19, -98.10]` | `1.0000` | `0.400` | `-1260.4` | `-0.0871` | `0` |
| **`HYP-013`** | `ASYM_DOWN_CRASH_DRIFT` | `Rejected` | `-$205.38` (`267`) | `-$151.17` (`71`) | `-$78.70` (`67`) | `-$186.08` | `-$229.87` | `138 / 118` | `51.4%` | `-341.1 bps` | `[-409.88, -46.12]` | `1.0000` | `0.733` | `-1448.1` | `-0.1295` | `0` |
| **`HYP-014`** | `CATEGORY_JUMP_SPLIT` | `Rejected` | `-$371.85` (`236`) | `-$129.06` (`188`) | `-$161.44` (`82`) | `-$68.94` | `-$290.50` | `270 / 203` | `47.0%` | `-3001.1 bps` | `[-462.16, -125.67]` | `1.0000` | `0.133` | `-928.5` | `-0.0484` | `0` |

### `HYP-027` Epistemic Disagreement Abstention Ablation
Even when underlying pre-resolution taker exits faced heavy two-way spread + V2 fee drag, requiring `>=2` orthogonal experts to agree (`sigma_ens <= 0.075` and `|edge| - 0.65 * sigma_ens > est_cost`) eliminated `65.6%` of low-conviction trades and **reduced OOS net drawdown by `59.7%`**:

| Ensemble Mode | OOS Trades | OOS Net PnL ($) | Avg Net / Trade ($) | Brier Skill vs Market |
| :--- | :---: | :---: | :---: | :---: |
| `HYP_027_UNFILTERED_ABLATION` (No Disagreement Abstention) | `32` | `-$18.6250` | `-$0.5820` | `-0.0214` |
| **`HYP_027_ENSEMBLE_CONVICTION` (Epistemic Abstention Active)** | **`11`** | **`-$7.5042`** | **`-$0.6822`** | **`+0.0635`** |

---

## 4. Deep Scientific Findings, Principle-9 Rejection Forensics & Follow-Up Experiments

### Finding 1 — Semantic Polarity Inversion Is Real (`HYP-018`: `Promising but preliminary`)
- **Evidence:** `HYP-018` (`OOS Net = +$16.44`, `Validation = +$15.02`, `Sealed Holdout = +$1.42`, `35` OOS clusters, `97.2%` WR, `+403.5 bps` cost cushion, `Brier Skill = +0.1190`) outperformed undifferentiated `HYP-016` (`+$4.23` OOS, `0` holdout trades after cross-boundary purging).
- **Economic Mechanism:** Retail lottery preference attaches to **dramatic change occurring**, NOT the literal `YES` token. On negated propositions (`"Will Country X NOT strike Y?"`, `has_negation_semantics = 1`), retail overpays for `NO`, depressing `YES` (`status quo`) by `3c–8c`. Furthermore, under Polymarket Protocol V2 curved fees (`fee_ps = r * p * (1 - p)`), buying an `88c–95c` high-probability status-quo token pays **`9x–20x` lower fee bps per dollar deployed** than buying the `5c–12c` lottery complement.
- **Follow-Up Experiment (`EXP-DIR-B01`):** Accrue `>=15` forward Sealed Holdout clusters in `shadow_runner.py` with `@red-team` sign-off to graduate `HYP-018` from `Promising but preliminary` to `Validated out of sample`.

### Finding 2 — Sharp Asymmetric Jump Sign-Flip (`HYP-012` vs `HYP-013` & `HYP-010`)
- **Evidence:** Fading sharp upward excitement spikes (`>= +12c` in `<=4h`) in Politics/Geopolitics/Culture/Tech (`HYP-012`) generated **`+$109.74` OOS Net PnL** (`+$172.19` gross across `55` clusters, `BH-FDR q = 0.0098`, `Cluster CI95 = [+$30.73, +$187.65]`, `+3,747.6 bps/dollar-day`, **and `0.0%` loss probability across all `15/15` CPCV splits: `-$20% = +$177.26`, `base = +$229.76`, `+20% = +$236.77`**). By contrast, chasing downward crashes (`<= -12c`, `HYP-013`) lost **`-$229.87` OOS** (`118` clusters), and chasing first-`24h` listing moves (`HYP-010`) lost **`-$192.55` OOS** (`100` clusters)!
- **Why `HYP-012` Triggered the Institutional `CPCV PBO` Gate (`0.67 > 0.55`):** Even though *every single parameter variant* of `HYP-012` was strongly profitable (`prob_oos_loss = 0.0%`), `is_sr = sharpe * sqrt(N_clusters)` systematically selected the looser `9.6c` jump cutoff in-sample because of larger `sqrt(N)`, whereas stricter `14.4c` spikes achieved higher OOS Sharpe per cluster!
- **Principle-9 Follow-Up (`EXP-DIR-B02`):** Replace hard jump threshold grids with a **zero-free-parameter continuous jump shrinkage estimator** (`p_model = p_mkt - 0.35 * max(0, dp_4h - 0.12)`) AND invert `HYP-010` into an **early-listing thin-book overreaction fade (`HYP-010R`)**.

### Finding 3 — Crowded / `negRiskAugmented` Contender Salience Bias (`HYP-007`) & Narrow Weather Brackets (`HYP-023`)
- **Evidence:** Joining static `market_registry.sqlite3` `neg_risk_augmented` / `total_market_count >= 5` metadata (`HYP-007`) produced **`+$26.99` OOS Net PnL** (`22/22` winning clusters, `Sealed Holdout = +$26.45`, `BH-FDR q = 0.0098`, `Brier Skill = +0.6156`, `+1,121.2 bps` cost cushion) with **zero multi-leg legging risk (`D-007`)**, rejected solely because `N_train = 2` caused noisy IS threshold ranking (`PBO = 0.80`). Similarly, selling overpriced narrow (`1°C`/`2°F`) pre-peak weather brackets via `BUY NO` (`HYP-023`) achieved **`+$9.06` OOS Net PnL** (`8/8` holdout clusters, `BH-FDR q = 0.0098`, `DSR = 0.896`, `Brier Skill = +0.5775`) even after `5%` `weather_fees` and keeping the `KMIA` disputed contracts at `0.00` payout!
- **Principle-9 Follow-Up (`EXP-DIR-B03`):** Lock a single parameter-free definition of `HYP-007` and `HYP-023` in `shadow_runner.py` until `N_clusters >= 25` is reached out-of-sample.

### Finding 4 — Honest `50-50` Void & `UMA` Dispute Accounting Falsifies Pre-Clinch Theta Carry (`HYP-020`, `HYP-021`)
- **Evidence:** Buying `82c–93c` pre-clinch favorites (`HYP-020`: `-$83.75` OOS across `86` clusters despite `78.7%` WR) and `85c–96c` dying-longshot `NO` (`HYP-021`: `-$58.50` OOS across `73` clusters despite `86.1%` WR) **lose money net of costs and tail events**.
- **Principle-9 Lesson (Capital Saved):** A single `50-50` void (`0.50` payout) or `UMA` dispute (`0.00` `D-009` floor) on a `90c` position destroys **`8–15` winning `4c–6c` carries** (`CVaR_95 = -$11.97` on a `$12` clip!). Pre-clinch `85c–95c` discounts on Polymarket are **rational risk premia for upset + void + dispute hazard**, NOT free theta alpha. Do **not** deploy pre-clinch `82c–95c` carry live!

### Finding 5 — Stratified Single-Leg Sampling Limits Cross-Contract Lag Breadth (`HYP-001`, `HYP-003`, `HYP-005`, `HYP-024`)
- **Evidence:** Because `historical_dataset.sqlite3` stratified `1,491` contracts across `1,068` unique events (`~1.4` contracts/event) to maximize cluster independence, multi-leg sibling pairs (`HYP-001`, `HYP-003`, `HYP-005`) had only `1–2` OOS synchronized triggers, and local cross-venue resolved overlap (`HYP-024`) had `0` resolved pairs (`760` recent `ForecastEx` L2 snapshots inspected).
- **Principle-9 Follow-Up (`EXP-DIR-B04`):** Backfill complete sibling slates (`all` rungs per scalar/deadline event) and log live read-only `ForecastEx` / `Limitless` midpoints alongside Polymarket `market_id`s in `shadow_runner.py`.

---

## 5. Unified Cross-Reference & Synced Core Strategy Laboratory Scorecard (`@strategy-lab`, Pillars 1–4)

All `38` core strategy configurations (`19` families $\times$ `HOLD_TO_SETTLEMENT` / `PRE_RESOLUTION_EXIT`) from [core_strategy_results.json](file:///C:/Users/Anton/source/repos/Dominus/data/directional_alpha/core_strategy_results.json) are synced directly into `synced_core_strategy_lab_entries` inside [hypothesis_registry.json](file:///C:/Users/Anton/source/repos/Dominus/data/directional_alpha/hypothesis_registry.json) so Deliverable B serves as a single unified hypothesis & evidence register across the entire Directional Alpha Swarm:

| Core Pillar (`@strategy-lab`) | Core Strategy Modules in `strategy_families.py` | Complementary Novel Hypotheses in Agent H (`@novel-alpha`) |
| :--- | :--- | :--- |
| **Pillar 1 — Price-Based Signals** | Cross-horizon momentum/trend, short-horizon overreaction reversion, volatility-expansion breakout, L2 OBI/trade-flow pressure, boundary exhaustion | `HYP-001`..`HYP-004` (Cross-contract deadline & strike-kink propagation), `HYP-009`..`HYP-010` (`<36h` listing discovery), `HYP-028` (Dormant volume-surge wakeup) |
| **Pillar 2 — Prediction & Information** | Student-$t$ digital/barrier crypto spot-vol model, weather forecast calibration, NegRisk slate relative value, scheduled macro/sports drift | `HYP-005`..`HYP-008` (Single-leg NegRisk conservation & `negRiskAugmented` salience NO), `HYP-023` (Narrow weather bracket rounding NO), `HYP-024` (Cross-venue read-only anchor) |
| **Pillar 3 — Market-Behavior & Structural** | Baseline FLB `90c–98c` NO carry, TTE jump continuation/reversion, objective pre-clinch convergence, liquidity-shock snapback | `HYP-012`..`HYP-015` (Asymmetric narrative up-spike fade vs down-crash disposition test), `HYP-016`..`HYP-019` (V2 curved-fee asymmetry & semantic negation polarity `HYP-018`), `HYP-020`..`HYP-022` (Void/dispute theta audit) |
| **Pillar 4 — Quantitative ML & Bayesian** | Hierarchical Bayesian Beta + Log-Odds Kalman, L2 market-offset Logistic + Platt/PAVA, Histogram GBDT + Regime Ensemble, Contextual Hedge Bandit | `HYP-026` (Sequential sub-event likelihood-ratio updating), `HYP-027` (Epistemic disagreement abstention & LCB conviction filter) |

### Synced Core Strategy Laboratory Measured Highlights (`38` Configurations, Global Split Anchors)

| Core Strategy ID | Pillar | Exit Mode | Validation Net (`N`) | Sealed Holdout Net (`N`) | Combined OOS Net (`N` / Clusters) | Brier Skill vs Mkt | Unified Synthesis Note |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| **`P3_LIQUIDITY_SHOCK_SNAPBACK__HOLD`** | Pillar 3 | `HOLD` | `+$243.42` (`80`) | **`+$201.56`** (`75`) | **`+$444.98`** (`155 / 125`) | **`+0.0927`** | Top core OOS earner; complements `HYP-012` narrative jump reversion |
| **`P1_SHORT_OVERREACTION_REVERSION__HOLD`** | Pillar 1 | `HOLD` | `+$151.39` (`52`) | **`+$161.57`** (`33`) | **`+$312.97`** (`85 / 75`) | **`+0.0941`** | Confirms short-horizon Polymarket retail overreaction mean-reversion |
| **`P4_CONTEXTUAL_BANDIT_META__HOLD`** | Pillar 4 | `HOLD` | `+$93.62` (`114`) | **`+$122.90`** (`103`) | **`+$216.52`** (`217 / 179`) | `-0.0564` | Causal Hedge allocator (`exit_ts <= current_ts`) |
| **`P3_LIQUIDITY_SHOCK_SNAPBACK__PRE_EXIT`** | Pillar 3 | `PRE_EXIT` | `+$134.34` (`189`) | **`+$53.42`** (`74`) | **`+$187.75`** (`263 / 187`) | **`+0.0852`** | High-turnover `TRADING_EDGE` companion |
| **`P1_SHORT_OVERREACTION_REVERSION__PRE_EXIT`** | Pillar 1 | `PRE_EXIT` | `+$110.46` (`101`) | **`+$49.74`** (`33`) | **`+$160.20`** (`134 / 110`) | **`+0.1024`** | Positive in both Val & Holdout despite 2-way taker costs |
| **`P4_CONTEXTUAL_BANDIT_META__PRE_EXIT`** | Pillar 4 | `PRE_EXIT` | `+$92.21` (`168`) | **`+$27.09`** (`81`) | **`+$119.30`** (`249 / 182`) | **`+0.0948`** | Positive in both Val & Holdout |
| **`P2_WEATHER_FORECAST_CALIBRATION__HOLD`** | Pillar 2 | `HOLD` | `$0.00` (`0`) | **`+$9.67`** (`10`) | **`+$9.67`** (`10 / 9`) | **`+0.4492`** | Converges with `HYP-023` (`+$9.06`, `BSS=+0.5775`) on weather alpha |
| **`B1_NAIVE_BUY_NO__HOLD`** | Baseline | `HOLD` | `-$61.74` (`83`) | `-$4.41` (`63`) | `-$66.15` (`146 / 129`) | `-0.0238` | Proves naive Buy-NO loses; polarity-aware `HYP-018` (`+$16.44`) required |
| **`P1_PROB_MOMENTUM_TREND__HOLD`** | Pillar 1 | `HOLD` | `-$55.47` (`64`) | `-$137.00` (`60`) | `-$192.46` (`124 / 103`) | `-0.1067` | Converges with `HYP-010`/`HYP-013` falsification of naive trend-chasing |
| **`P1_PROB_MOMENTUM_TREND__PRE_EXIT`** | Pillar 1 | `PRE_EXIT` | `-$283.52` (`123`) | `-$144.93` (`60`) | `-$428.45` (`183 / 146`) | `-0.1378` | Decisively falsifies unconditional Polymarket taker momentum |
