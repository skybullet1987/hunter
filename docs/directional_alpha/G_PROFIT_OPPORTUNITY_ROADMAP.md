# Deliverable G — Dominus Directional Alpha Profit Opportunity Roadmap

**Author:** `@prob-alpha` (Agent C — Mathematical Alpha & Payoff Valuation; Agent G — Portfolio Optimization & Capital-Scale Allocation)  
**Operating Mandate:** **`STRICT RESEARCH ONLY — ZERO LIVE ORDERS, ZERO PRODUCTION OR PROTECTED FILE EDITS`**  
**Generated UTC:** `2026-11-12 UTC`  
**Machine-Readable Companion:** [profit_opportunity_roadmap.json](file:///C:/Users/Anton/source/repos/Dominus/data/directional_alpha/profit_opportunity_roadmap.json)

**Anchored Swarm Evidence Base (`0.0000` Metric Drift):**
- **Universe Inventory (`#19`, `@universe-map`):** [universe_summary.json](file:///C:/Users/Anton/source/repos/Dominus/data/directional_alpha/universe_summary.json) & [A_MARKET_UNIVERSE_AND_INEFFICIENCY_MAP.md](file:///C:/Users/Anton/source/repos/Dominus/docs/directional_alpha/A_MARKET_UNIVERSE_AND_INEFFICIENCY_MAP.md) (`256,424` total records = `224,606` active unclosed + `31,818` resolved; `2,893` active priority; `3,997` `0%`-fee active; `580` negated-polarity active; `KMIA` `6707502`/`6707503` locked under `PERM_KMIA_D001_PROTECTED_LOCK`).
- **Microstructure & Forward Shadow Architecture (`#18`, `@microstructure`):** [microstructure_calibration.json](file:///C:/Users/Anton/source/repos/Dominus/data/directional_alpha/microstructure_calibration.json), [shadow_runner.py](file:///C:/Users/Anton/source/repos/Dominus/src/directional_alpha/shadow_runner.py), & [E_SHADOW_RESEARCH_ARCHITECTURE.md](file:///C:/Users/Anton/source/repos/Dominus/docs/directional_alpha/E_SHADOW_RESEARCH_ARCHITECTURE.md) (`338` two-sided L2 books, `89.05%` Protocol V2 curved fees with `1000` sentinel decoded, `kraken-finland` warm RTT `48.48 ms` `/book` & `56.48 ms` `/time`, verified `peak_rss = 54.18 MiB < 60.0 MiB` swapless ceiling).
- **Novel Alpha Registry (`#20` & `#25`, `@novel-alpha`):** [hypothesis_registry.json](file:///C:/Users/Anton/source/repos/Dominus/data/directional_alpha/hypothesis_registry.json) & [B_DIRECTIONAL_ALPHA_HYPOTHESIS_REGISTRY.md](file:///C:/Users/Anton/source/repos/Dominus/docs/directional_alpha/B_DIRECTIONAL_ALPHA_HYPOTHESIS_REGISTRY.md) (`28` novel hypotheses + `38` synced core entries; `17` empirically backtested across `M = 58` novel + `38` core = `96` empirical trials).
- **Core Multi-Category Strategy Lab (`#22`, `@strategy-lab`):** [core_strategy_results.json](file:///C:/Users/Anton/source/repos/Dominus/data/directional_alpha/core_strategy_results.json) (`38` configurations across `1,430` contracts & `9,078` simulated trades).
- **Mathematical Alpha & UPK Portfolio Engine (`#23`, `@prob-alpha`):** [portfolio_allocation_results.json](file:///C:/Users/Anton/source/repos/Dominus/data/directional_alpha/portfolio_allocation_results.json) & [PORTFOLIO_AND_MATHEMATICAL_ALPHA.md](file:///C:/Users/Anton/source/repos/Dominus/docs/directional_alpha/PORTFOLIO_AND_MATHEMATICAL_ALPHA.md) (`51` strategies combined across three causal Train->OOS regimes, `UPK` sizing, and L2 capacity concavity $Q_{\text{cap}}^*$).
- **Statistical Validation Leaderboard & Adversarial Audit (`#28` & `#29`, `@stat-validator` & `@red-team`):** [validated_leaderboard.json](file:///C:/Users/Anton/source/repos/Dominus/data/directional_alpha/validated_leaderboard.json), [C_STRATEGY_PERFORMANCE_LEADERBOARD.md](file:///C:/Users/Anton/source/repos/Dominus/docs/directional_alpha/C_STRATEGY_PERFORMANCE_LEADERBOARD.md), & [red_team_audit_findings.json](file:///C:/Users/Anton/source/repos/Dominus/data/directional_alpha/red_team_audit_findings.json) (`66` entries penalized across `M = 96` empirical trials; `FIND-RT02-002` 1-bar V-bounce & `FIND-RT14-001` `DSR` `z`-standardization remediated; `226` production manifest files SHA256 zero-diff).

---

## Executive Synthesis

1. **Repeatable Directional Alpha Exists on Polymarket — Concentrated in Hold-to-Settlement (`__HOLD`) Liquidity-Shock & Overreaction Mean-Reversion, NOT Pre-Exit Midpoint Scalping, Trend-Chasing, or Unconditional Carry:**
   - Across `66` audited strategy configurations (`M = 96` total empirical trials under strict `RT-11` cross-boundary open-position purging, continuous `0.50` `50-50` void & `$0.00` `D-009` disputed floors, Nov 2026 Protocol V2 curved fees, and `@red-team`'s `FIND-RT02-002` 1-bar V-bounce quote-cancellation purge), **`2` `HOLD_TO_SETTLEMENT` strategies achieved `Validated out of sample` (`@red-team == CLEARED`, `BH-FDR q = 0.0080`, V-bounce-purged & thin-book-adjusted Cluster `95% CI_lo > $0`, surviving `1.5x` cost stress)**:
     1) **`P3_LIQUIDITY_SHOCK_SNAPBACK__HOLD`:** `+$444.98` Combined OOS (`+$11.83/day` on `$500` ref), `+$201.56` Sealed Holdout, raw Cluster `95% CI = [+$177.11, +$724.56]`, **`+$311.63` V-bounce-purged (`CI95 = [+$76.43, +$562.04] > $0`)**, `+$185.68` thin-book-adjusted, `+$184.15` on `Vol >= $5k` (`CI95 = [+$16.71, +$362.97] > $0`, Holdout `+$123.30`), **`DSR = 0.8059`**, `+865.6 bps/$-day`, `+4,425.7 bps` break-even cushion, `BSS = +0.0927`.
     2) **`P1_SHORT_OVERREACTION_REVERSION__HOLD`:** `+$279.15` Combined OOS (`+$6.87/day`), `+$127.76` Sealed Holdout, raw Cluster `95% CI = [+$97.64, +$464.28]`, **`+$158.96` V-bounce-purged (`CI95 = [+$12.81, +$311.41] > $0`)**, `+$112.84` thin-book-adjusted, **`DSR = 0.6678`**, `+746.6 bps/$-day`, `+5,115.0 bps` cushion, `BSS = +0.0919`.
   - **Independent Microstructure Confirmation of Agent C's Dual-Mechanism Theorem (`FIND-RT02-002`, `#28`):** Both `__PRE_EXIT` counterparts (`P3_LIQUIDITY_SHOCK_SNAPBACK__PRE_EXIT` raw `+$187.75` / `+4,702.2 bps/$-day`; `P1_SHORT_OVERREACTION_REVERSION__PRE_EXIT` raw `+$154.63` / `+5,433.9 bps/$-day`) are **strictly demoted to Tier 2 (`Promising but preliminary`, `@red-team == AUDITED_PRELIMINARY`)** pending live two-sided L2 shadow order-book verification. On settled thin books (`liquidity_final_usd == 0` defaulting to `$350` depth), 1-bar `/prices-history` midpoint quote pulls generated `114.7%` (`+$215.43` across `60` V-bounces vs **`-$27.67`** across `203` sustained trades; thin-book **`-$210.61`**; 1-bar delay `+$6.89`) of `P3__PRE_EXIT` PnL and `73.1%` (`+$113.03` across `33` V-bounces; sustained `CI95 = [-$17.21, +$103.00] <= $0`; thin-book **`-$27.30`**) of `P1__PRE_EXIT` PnL — whereas **both `__HOLD` counterparts survive 100% V-bounce removal with strictly positive 95% cluster CIs**!
   - Conversely, generic momentum/breakout (`P1_PROB_MOMENTUM_TREND` `-$428.45`, `HYP_010` `-$192.55`, `HYP_013` `-$229.87`) and pre-clinch favorite/dead-longshot theta carry (`HYP_020` `-$83.75`, `HYP_021` `-$58.50`, `B1_NAIVE_BUY_NO` `-$66.15`, `B2_NAIVE_BUY_FAVORITE` `-$81.15`) are **decisively falsified** once `50-50` voids, `UMA` disputes, and V2 curved fees are honestly priced.
2. **Stage 0 Capital Law (`$48.81` Current Dominus Seed Cash vs `$0.8223/day = 168.48 bps/day` VM Hurdle):**
   - **Keep `100%` of live `$48.81` cash quarantined in `DOMINUS RISKLESS` (`BOND1`, `D1`, `CAL1`, `COND1`, `NR_M1` — `77W/0L`, `+$17.93` realized) and run directional candidates strictly in zero-capital forward shadow (`shadow_runner.py`).** Four independent swarm engines (`#22`, `#23`, `#24`/`#29`, `#18`) prove that `$48.81` cannot clear Polymarket's `5`-share minimum lot (`$4.25` at `85c` `NO` = `58%` of the `$7.32` `15%` cluster cap!) plus multi-hour cash lockups without either starving `73%–94%` of signals (`-$0.37/day` to `-$2.41/day` post-VM) or triggering a **`49x` surge in `40%`-DD floor-breach probability (`0.40% -> 19.60%`)** upon naive `5`-share round-up.
3. **Scale Unlock (`$300–$500` Micro-Canary -> `$5,000` Multi-Strategy `UPK QP` Book):**
   - At **`$500` (`Tier 2`)**, `5`-share lot skips plunge from `72.99%` to **`11.63%`** (`0%` in chronological OOS tape replay), unlocking Quarter-Kelly (`0.25x` UPK) compounding at **`+$7.34/day` post-VM (MC)** and **`+$16.35/day` post-VM** under Two-Stage `Validation -> Sealed Holdout` tape replay (`+$888.04` OOS net, Cluster `95% CI = [+$362.63, +$1,474.30]` across the `7`-strategy validated/promising pool, anchored by the `2` V-bounce-proof `__HOLD` survivors).
   - At **`$5,000–$25,000` (`Tier 3`)**, order-book depth concavity caps optimal clip sizes at $Q_{\text{cap}}^*$ (`$30.96` weather, `$79.61` crypto, `$194.02` politics/geopolitics, `$450.00` sports; **`$1,452` combined steady-state locked capacity**), flattening `5x` capital scaling from **`+$41.51/day` (`45.4%` util) at `$5,000` to `+$43.60/day` (`12.3%` util) at `$25,000`**.

---

## 1. Prioritized Directional Strategy & Research Recommendations (`37` Non-Rejected + `5` Principle-9 Remediation Candidates)

Every non-rejected entry (`2` `Validated out of sample`, `5` `Promising but preliminary`, `16` `Insufficient evidence`, `14` `Awaiting data` = `37` entries from [validated_leaderboard.json](file:///C:/Users/Anton/source/repos/Dominus/data/directional_alpha/validated_leaderboard.json)) has **`$0.00/month`** incremental infrastructure/data cost (`100%` free public Polymarket Gamma/CLOB + NOAA/METAR + CEX spot endpoints).

### 1.1 Tier 1 (`Validated Out of Sample` — `2` `__HOLD` Survivors) & Tier 2 (`Promising But Preliminary` — `5` Strategies)

| Prio | Strategy ID | Classification (`@red-team`) | Mechanism | Holdout Net | OOS Net (`$/day` @ `$500`) | V-Bounce-Purged OOS (`95% CI`) | Velocity (`bps/$-d`) | OOS `N` (`Clusters`) | Raw Cluster 95% CI (`$`) | `BH q` (`DSR`) | `BSS` vs Mkt | `1.5x` Cost (`BE bps`) | Clip Cap $Q_{\text{cap}}^*$ |
| :---: | :--- | :--- | :---: | ---: | ---: | :---: | ---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **1** | **`P3_LIQUIDITY_SHOCK_SNAPBACK__HOLD`** | **Validated** (`CLEARED`) | `HOLD` | **`+$201.56`** | **`+$444.98`** (`+$11.83/d`) | **`+$311.63` (`[+76.4, +562.0]`)** | `+865.6` | `155` (`125`) | **`[+177.11, +724.56]`** | `0.0080` (**`0.81`**) | **`+0.0927`** | `+$426.3` (`+4426`) | `$194.02` |
| **2** | **`P1_SHORT_OVERREACTION_REVERSION__HOLD`** | **Validated** (`CLEARED`) | `HOLD` | **`+$127.76`** | **`+$279.15`** (`+$6.87/d`) | **`+$158.96` (`[+12.8, +311.4]`)** | `+746.6` | `84` (`74`) | **`[+97.64, +464.28]`** | `0.0080` (**`0.67`**) | **`+0.0919`** | `+$269.9` (`+5115`) | `$194.02` |
| **3** | **`P4_CONTEXTUAL_BANDIT_META__HOLD`** | **Promising** (`AUDITED_PRELIM`) | `HOLD` | `+$89.08` | `+$182.70` (`+$4.85/d`) | `+$74.76` (`CI_lo=-$80.0`) | `+264.5` | `216` (`179`) | `[-14.22, +375.90]` | `0.3742` (`0.20`) | `-0.0613` | `+$166.1` (`+1304`) | `$194.02` |
| **4** | **`P3_LIQUIDITY_SHOCK_SNAPBACK__PRE_EXIT`** | **Promising** (`AUDITED_PRELIM` — `RT02` Demoted) | `PRE_EXIT` | `+$53.42` | `+$187.75` (`+$5.10/d`) | **`-$27.67` (`[-105.1, +51.4]`)** | `+4,702.2`* | `263` (`187`) | `[+78.39, +286.62]` | `0.0080` (`0.86`) | `+0.0852` | `+$124.9` (`+1102`) | `$194.02` |
| **5** | **`P1_SHORT_OVERREACTION_REVERSION__PRE_EXIT`** | **Promising** (`AUDITED_PRELIM` — `RT02` Demoted) | `PRE_EXIT` | `+$44.18` | `+$154.63` (`+$4.30/d`) | **`+$41.60` (`[-17.2, +103.0]`)** | `+5,433.9`* | `133` (`110`) | `[+81.97, +225.59]` | `0.0080` (`0.95`) | `+0.1011` | `+$126.5` (`+1791`) | `$194.02` |
| **6** | **`P4_CONTEXTUAL_BANDIT_META__PRE_EXIT`** | **Promising** (`AUDITED_PRELIM` — `RT02` Flagged) | `PRE_EXIT` | `+$33.59` | `+$125.80` (`+$3.42/d`) | `-$79.20` (`CI_lo=-$164.4`) | `+2,751.0`* | `248` (`181`) | `[+13.12, +240.72]` | `0.1799` (`0.34`) | **`+0.0951`** | `+$60.1` (`+782`) | `$194.02` |
| **7** | **`HYP_018_SEMANTIC_POLARITY_AWARE`** | **Promising** (`AUDITED_PRELIM`) | `PROB_EDGE` | `+$1.42` | `+$16.44` (`+$0.50/d`) | `+$16.44` (`35` clusters) | `+44.7` | `36` (`35`) | `[-13.11, +32.33]` | `0.7634` (`0.21`) | **`+0.1190`** | `+$14.6` (`+404`) | `$125.00` |

*\*Microstructure Warning (`FIND-RT02-002`): Raw `+2,751` to `+5,434 bps/$-day` `PRE_EXIT` velocities in historical `/prices-history` backtests are inflated by 1-bar midpoint quote cancellations on settled thin books (`$215–$503` volume). All `__PRE_EXIT` strategies are quarantined in Tier 2 until verified on observed live two-sided L2 depth (`shadow_book_observations` in `shadow_runner.py`, `volume >= $5,000`).*

### 1.2 Tier 3 (`Insufficient Evidence` — All `16` Strategies Ranked by Empirical Signal & Power Gap)

| Prio | Strategy ID | Holdout Net | OOS Net (`$/day`) | Velocity (`bps/$-d`) | OOS `N` (`Clusters`) | Cluster 95% CI (`$`) | `BH q` (`DSR`) | `BSS` | Clip Cap $Q_{\text{cap}}^*$ | Exact Bottleneck & Next Action |
| :---: | :--- | ---: | ---: | ---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **8** | `P4_CALIBRATED_LOGISTIC_RESIDUAL__HOLD` | `+$128.62` | `+$69.03` (`+$1.83/d`) | `+120.6` | `295` (`255`) | `[-90.44, +220.62]` | `1.00` (`0.05`) | `-0.1326` | `$194.02` | Val drawdown (`-$59.6`); require Two-Stage `Val` gating (`EXP-DIR-07`) |
| **9** | `HYP_009_NEW_MKT_IGNORANCE_ANCHOR` | `+$56.91` | `+$113.40` (`+$3.17/d`) | `+143.8` | `134` (`90`) | `[-104.46, +325.47]` | `1.00` (`0.07`) | `-0.0328` | `$125.00` | High payoff variance (`38.1%` WR); filter to objective `0%`-fee listings |
| **10** | `P3_CROWD_JUMP_REGIME__HOLD` | `+$9.74` | `+$20.07` (`+$0.53/d`) | `+55.8` | `122` (`107`) | `[-170.15, +234.37]` | `1.00` (`0.01`) | `-0.0247` | `$194.02` | Superseded by higher-precision `P3_LIQUIDITY_SHOCK_SNAPBACK__HOLD` |
| **11** | **`HYP_023_WEATHER_HORIZON_ROUNDING`** | **`+$9.06`** | **`+$9.06`** (`+$3.80/d`) | **`+470.5`** | `8` (`8`) | **`[+7.58, +10.67]`** | **`0.0080` (`1.00`)** | **`+0.5775`** | **`$30.96`** | **`100%` WR (`8/8`), `@red-team CLEARED`; needs `N_clusters >= 50` (`EXP-DIR-03`)** |
| **12** | `P2_SCHEDULED_MACRO_SPORTS_DRIFT__HOLD` | `+$3.10` | `+$3.10` (`+$1.57/d`) | `+2,430.1` | `1` (`1`) | `[+0.00, +3.10]` | `1.00` (`0.00`) | `+0.2823` | `$450.00` | `N_clusters = 1`; log scheduled FOMC/CPI/NFP calendar events in shadow |
| **13** | `P2_WEATHER_FORECAST_CALIBRATION__PRE_EXIT` | `+$0.99` | `+$0.49` (`+$0.09/d`) | `+265.5` | `12` (`12`) | `[-17.35, +13.69]` | `1.00` (`0.01`) | `-0.0726` | `$30.96` | `5%` weather round-trip fee eats `PRE_EXIT`; route weather to `HOLD` (`BUY NO`) |
| **14** | `HYP_001_CAL_TERM_LAG` | `$0.00` | `+$2.25` (`+$2.25/d`) | `+3,820.0` | `1` (`1`) | `[+0.00, +2.25]` | `1.00` (`0.00`) | **`+0.1585`** | `$125.00` | Stratified DB had `1.4` legs/event; backfill full deadline slates (`EXP-DIR-04`) |
| **15** | `P2_CRYPTO_SPOT_VOL_BARRIER__HOLD` | `$0.00` | `$0.00` | `0.0` | `0` (`0`) | `[0.00, 0.00]` | `1.00` (`0.00`) | `-0.0519` | `$79.61` | Strict LCB gate abstained OOS; run on `227` weekly/monthly range slates |
| **16** | `P2_CRYPTO_SPOT_VOL_BARRIER__PRE_EXIT` | `$0.00` | `$0.00` | `0.0` | `0` (`0`) | `[0.00, 0.00]` | `1.00` (`0.00`) | `-0.0519` | `$79.61` | Same as `#15`; restrict to passive maker entry (`32%` queue fill) |
| **17** | `HYP_003_LADDER_SLOPE_LAG` | `$0.00` | `-$0.44` | `-363.7` | `1` (`1`) | `[-0.44, 0.00]` | `1.00` (`0.00`) | **`+0.3023`** | `$79.61` | Strong `BSS` (`+0.3023`), `N=1`; backfill full scalar strike ladders (`EXP-DIR-04`) |
| **18** | `P2_SCHEDULED_MACRO_SPORTS_DRIFT__PRE_EXIT` | `-$0.44` | `-$0.44` | `-1,503.8` | `1` (`1`) | `[-0.44, 0.00]` | `1.00` (`0.00`) | `+0.2823` | `$450.00` | `N=1`; restrict to `0%`-fee macro rate slates (`85` priority active) |
| **19** | `P4_GBDT_REGIME_ENSEMBLE__PRE_EXIT` | `-$1.82` | `-$8.73` | `-21,810.7` | `5` (`5`) | `[-15.54, -2.49]` | `1.00` (`0.00`) | `-0.1958` | `$194.02` | Deprioritize standalone GBDT (`Principle 1`: simple shock rules dominate) |
| **20** | `HYP_005_NEGRISK_SUM_EXCESS_NO` | `-$4.93` | `-$4.93` | `-1,032.4` | `2` (`1`) | `[-4.93, 0.00]` | `1.00` (`0.00`) | `-0.2425` | `$125.00` | `N_clusters = 1`; requires full-slate NegRisk capture (`100,629` active) |
| **21** | `P4_BAYESIAN_SEQUENTIAL_LOGODDS__PRE_EXIT` | `-$16.70` | `-$13.94` | `-15,705.6` | `6` (`6`) | `[-25.23, +3.41]` | `1.00` (`0.00`) | `-0.0593` | `$194.02` | Deprioritize `PRE_EXIT` (`2x` V2 fee drag); keep Kalman filter as feature only |
| **22** | `P2_NEGRISK_SLATE_RELATIVE_VALUE__HOLD` | `-$23.89` | `-$43.93` | `-2,558.1` | `8` (`4`) | `[-67.14, -20.71]` | `1.00` (`0.00`) | `-0.5158` | `$194.02` | `4` clusters; replace with single-leg `HYP-007R` `negRiskAugmented` `NO` |
| **23** | `P4_BAYESIAN_SEQUENTIAL_LOGODDS__HOLD` | `-$34.55` | `-$21.53` | `-5,043.4` | `7` (`7`) | `[-48.46, +5.70]` | `1.00` (`0.00`) | **`+0.3164`** | `$194.02` | Positive `BSS` (`+0.3164`) on `N=7`, hurt by single tail loss; shadow-only |

### 1.3 Tier 4 (`Awaiting Data` — All `14` Catalogued Strategies Ranked by Expected Payoff & Shadow Readiness)

| Prio | Strategy / Hypothesis ID | Mechanism | Target Categories | Est. Clip $Q_{\text{cap}}^*$ | Exact Missing Data & Zero-Cost Shadow Ingestion Path (`shadow_runner.py`) |
| :---: | :--- | :---: | :--- | :---: | :--- |
| **24** | **`P1_L2_OBI_FLOW_PRESSURE__HOLD`** | `HOLD` | Multi-Category (`0%`-Fee Priority) | `$194.02` | Top-5 L2 book imbalance (`shadow_book_observations` in `shadow_research.sqlite3`; `EXP-DIR-08`) |
| **25** | **`P1_L2_OBI_FLOW_PRESSURE__PRE_EXIT`** | `PRE_EXIT` | `3,997` `0%`-Fee Active Books | `$194.02` | Synchronized L2 OBI + passive maker queue-fill tracking (`< 60 MiB` RSS) |
| **26** | **`HYP-017` (`FEE_REGIME_FLB_DISTORTION`)** | `PROB_EDGE` | Geopolitics, Politics, Sports, Crypto | `$194.02` | Matched cross-sectional comparison of `0%`-fee (`3,997`) vs V2 fee-enabled (`220,609`) books (`Priority 4.25`) |
| **27** | **`HYP-022` (`OBJECTIVE_VS_DISPUTE_CONVERGENCE`)** | `PROB_EDGE` | Geopolitics, Politics, Weather, Sports | `$125.00` | Forward resolution-source wording vs realized void/dispute archive (`Priority 4.00`) |
| **28** | **`HYP_024_CROSS_VENUE_ANCHOR`** | `PROB_EDGE` | Macro, Sports, Crypto, Politics | `$194.02` | Read-only `ForecastEx` / `Limitless` midpoint joins (`760` snapshots already logged; `EXP-DIR-04`, `Priority 3.60`) |
| **29** | **`HYP-002` (`FUNNEL_PREREQ_LAG`)** | `TRADING_EDGE` | Politics, Sports, Macro | `$194.02` | Directed prerequisite DAG mapping across multi-event funnels (`Priority 3.60`) |
| **30** | **`HYP-025` (`DIURNAL_US_OPEN_CALIBRATION`)** | `TRADING_EDGE` | Politics, Macro, Finance | `$125.00` | `15m/60m` CLOB bar-volume capture across `07:00–10:30 ET` US retail open (`Priority 3.50`) |
| **31** | **`HYP-008` (`NEGRISK_ELIMINATION_REDISTRIBUTION`)** | `TRADING_EDGE` | Culture, Crypto, Sports | `$125.00` | Sub-minute sibling L2 tracking around sub-bracket elimination timestamps (`Priority 3.25`) |
| **32** | **`HYP-015` (`SCHEDULED_EVENT_POST_REVERSION`)** | `PROB_EDGE` | Macro, Politics, Finance | `$194.02` | `1s–5s` post-release L2 snapshots around scheduled BLS/FOMC prints (`Priority 3.25`) |
| **33** | **`HYP-026` (`BAYESIAN_SUBEVENT_SEQUENTIAL`)** | `PROB_EDGE` | Sports, Politics, Macro | `$450.00` | Live sub-event state feed (series game/state results) vs series winner odds (`Priority 3.20`) |
| **34** | **`HYP-011` (`MID_CYCLE_RUNG_MISANCHOR`)** | `PROB_EDGE` | Crypto, Finance, Culture | `$79.61` | Gamma `createdAt` timestamp capture for mid-cycle newly minted strike rungs (`Priority 3.00`) |
| **35** | **`HYP-019` (`REWARD_SUBSIDY_SKEW`)** | `TRADING_EDGE` | Politics, Macro, Geopolitics | `$125.00` | Daily Polymarket liquidity-reward pool snapshot logger (`Priority 3.00`) |
| **36** | **`HYP-004` (`THEMATIC_SPILLOVER_LAG`)** | `TRADING_EDGE` | Geopolitics, Tech, Finance, Politics | `$125.00` | Cross-event entity co-movement graph + real-time L2 spread tracker (`Priority 2.85`) |
| **37** | **`HYP-028` (`VOLUME_SURGE_WAKEUP_DRIFT`)** | `TRADING_EDGE` | Geopolitics, Politics, Tech, Finance | `$125.00` | Multi-week CLOB trade-tape bar volume archive on `140,880` deprioritized markets (`Priority 2.60`) |

### 1.4 Principle-9 Positive-OOS Remediation Candidates (Flagged by `CPCV PBO` or Train Sample Sparsity)

Per Principle 9 ("extract reusable Alpha lessons from rejections"), three strategies earned strong positive Sealed Holdout / Combined OOS net profit and positive Brier Skill but were strictly quarantined by `validated_leaderboard.json`'s `CPCV PBO` or sparse-cluster gates — making them prime **zero-free-parameter** Stage-1 shadow candidates (`EXP-DIR-02`, `EXP-DIR-03`):
- **`HYP_012_ASYM_UP_SPIKE_FADE`:** `+$109.74` OOS net (`55` clusters, `BH q = 0.0098` internal / `0.062` global, `15/15` CPCV splits positive, `BSS = +0.1322`, `+1,204.9 bps` cushion), gated solely by `PBO = 0.67` because `sharpe*sqrt(N)` preferred `9.6c` IS vs `14.4c` OOS -> remediate via zero-parameter shrinkage (`EXP-DIR-02`).
- **`HYP_007_AUGMENTED_CONTENDER_NO`:** `+$26.99` OOS net (`+$26.45` Holdout, `22/22` winning clusters, `BH q = 0.0080`, `DSR = 1.00`, **`BSS = +0.6156`**, `0` legging risk, `@red-team CLEARED`), gated by `PBO = 0.80` on `N_train = 2` -> remediate via locked parameter-free `negRiskAugmented` rule (`EXP-DIR-03`).
- **`P2_WEATHER_FORECAST_CALIBRATION__HOLD`:** `+$9.67` Sealed Holdout (`80%` WR, `BSS = +0.4492` on Holdout), `-$3.50` combined OOS across `12` sparse clusters -> pair with `HYP_023` (`+$9.06`, `BSS = +0.5775`) in Stage-1 weather shadow (`N_clusters >= 50`).

---

## 2. Account-Scale Execution Roadmap (`STRICT RESEARCH ONLY — NO LIVE TRADING`)

### 2.1 Stage 0 — `$48.81` Current Dominus Seed Cash (`100%` `DOMINUS RISKLESS` + Zero-Capital Shadow)

At Dominus's reconciled liquid cash (`$48.81` `pUSD`; `$47.38` guaranteed floor + recent `RISKLESS` compounding) against the **`$24.67/month` (`$0.8223/day = +168.48 bps/day`)** `kraken-finland` VM hurdle, **deploying live directional capital is mathematically inferior to `DOMINUS RISKLESS` across every test in the campaign**:

1. **Lot-Quantization vs Cluster-Cap Squeeze (`RT-09`, `D-007`):**
   - `15%` correlated-event concentration cap on `$48.81` = **`$7.32` maximum exposure per event cluster**.
   - Polymarket's protocol-enforced `5.0`-share minimum lot at `85c–92c` `NO` (`NO` carries `9x` lower V2 fee bps/$ than `YES` longshots) costs **`$4.25–$4.60` per ticket** — consuming **`58%–63%` of the entire event cap** (`8.7%–9.4%` of total account cash) in a single indivisible lot!
2. **Four-Way Independent Swarm Proof (`#22`, `#23`, `#24`/`#29`, `#18`):**
   - **Parametric UPK Monte Carlo (`#23`):** Safe Quarter-Kelly (`allow_min_lot_round_up = False`) rejects **`72.99%`** of moderate-edge (`1.8c–3.4c`) signals below `5` shares, earning `+$0.46/day` pre-VM (**`-$0.37/day` post-VM**, failing the VM hurdle). Forcing naive `5`-share round-up inflates `$29.29` (`40%`-DD) floor-breach probability **`49x` (`0.40% -> 19.60%`, `61.4%` P95 MaxDD)**.
   - **Chronological OOS Tape Replays (`#23`):** Replaying actual OOS trade timestamps on `$48.81` yields **`-$0.41/day` post-VM (`45.65%` MaxDD, `488` cash-lockup skips)** on `37.7d` Post-Train OOS and **`-$2.41/day` post-VM (`45.99%` MaxDD)** on Two-Stage `Val -> Sealed Holdout`.
   - **Core Strategy Lab Holdout (`#22`):** Val-selected combined portfolio on `$48.81` accepted only `30/551` trades (`94.6%` lockup-skipped) for **`-$36.36` net (`109.2%` DD)**.
   - **Statistical Validator 7-Strategy Pool (`#29`):** Accepted only `71/1,135` trades (`93.7%` blocked), with Cluster **`95% CI = [-$2.95, +$184.70]` (includes `$0`)** and `32.1%` MaxDD — vs `DOMINUS RISKLESS` (`77W / 0L`, `0.0%` realized loss rate).
   - **Stage 0 Action:** Keep `100%` of live `$48.81` cash in `DOMINUS RISKLESS` (`BOND1`, `D1`, `CAL1`, `COND1`, `NR_M1`); run the 7 Stage-1 directional candidate tracks in [shadow_runner.py](file:///C:/Users/Anton/source/repos/Dominus/src/directional_alpha/shadow_runner.py) (`peak_rss = 54.18 MiB < 60.0 MiB` swapless ceiling on `kraken-finland`).

### 2.2 Stage 1 — `168h–30d` Zero-Capital Forward Shadow Promotion Gates (`shadow_runner.py`)

Before any candidate can be proposed for Stage 2 Owner review, its **locked single-specification (`M_internal = 1`)** forward shadow stream in `data/directional_alpha/shadow_research.sqlite3` must clear all four institutional gates simultaneously:

| Candidate Strategy | Window | Min Forward Sample | Live L2 Fill & Adverse-Selection Gate | Statistical & Stress Promotion Gate |
| :--- | :---: | :---: | :--- | :--- |
| **`P3_LIQUIDITY_SHOCK_SNAPBACK__HOLD`** (`Tier 1`) | `168h–14d` | `N_clusters >= 50` | Observed two-sided live L2 book, `volume >= $5k`, slippage `<= 1.25x` calibrated, `0` post-clinch | Cluster `95% CI_lo > $0`, `DSR >= 0.95`, `BSS > +0.05`, `1.5x` cost `> $0` |
| **`P1_SHORT_OVERREACTION_REVERSION__HOLD`** (`Tier 1`) | `168h–21d` | `N_clusters >= 50` | Observed two-sided live L2 depth, `volume >= $5k`, fill at `t_signal + 100ms`, void drag `<= 15%` | Cluster `95% CI_lo > $0`, `DSR >= 0.95`, `BSS > +0.05`, `1.5x` cost `> $0` |
| **`P3` / `P1__PRE_EXIT`** (`Tier 2` — `RT02` Demoted) | `21d–30d` | `N_clusters >= 50` | Mandatory observed live two-sided L2 bid/ask (`volume >= $5k`) + `0%`-fee OR maker exit fill `>= 35%` | Live-L2 Cluster `95% CI_lo > $0` (0 quote-pull illusions), `2.0x` cost `> $0` |
| **`HYP_018_SEMANTIC_POLARITY_AWARE`** (`Tier 2`) | `21d–30d` | `N_clusters >= 50` | Verified `has_negation_semantics == 1`, `0` `Other` legs, explicit void/dispute LCB | `BH-FDR q <= 0.05`, Cluster `95% CI_lo > $0`, `@red-team == CLEARED` |
| **`HYP_023_WEATHER_HORIZON_ROUNDING`** (`Tier 3`) | `14d–21d` | `N_clusters >= 50` | `D-001` (`KMIA` untouched) + `D-006` (`$` maintenance block & `±0.55°C` cushion) | `>= 50` station-day clusters, Cluster `95% CI_lo > $0`, `BSS >= +0.20`, `PBO <= 0.20` |
| **`P2_WEATHER_FORECAST_CALIBRATION__HOLD`** | `21d–30d` | `N_clusters >= 50` | Passive maker or `BUY NO` (`$30.96` clip ceiling); `D-006` cushions active | Positive net PnL at `1.5x` cost across `>= 50` station-days, `BSS >= +0.15` |
| **`P1_L2_OBI_FLOW_PRESSURE` (`HOLD`/`PRE_EXIT`)** | `30d` | `N_clusters >= 50` | Top-5 L2 book depth + `48.48 ms` `/book` RTT latency decay `> 0` net EV | `CPCV(6,2) PBO <= 0.20`, `BH-FDR q <= 0.05`, Cluster `95% CI_lo > $0` |

### 2.3 Stage 2 (`$300–$500` Micro-Canary) & Stage 3 (`$5,000–$25,000` Scalable Multi-Strategy `UPK` Tier)

| Dimension | Stage 2: `$300–$500` Diversified Micro-Canary | Stage 3: `$5,000–$25,000` Depth-Capped Multi-Strategy Book |
| :--- | :--- | :--- |
| **Advisory NAV Threshold (`D-011`)** | `$300–$500` undisputed reconciled NAV (`16.45 bps/day` VM hurdle at `$500`) | `$5,000–$25,000` undisputed NAV (`1.64` to `0.33 bps/day` VM hurdle) |
| **Sizing & Optimizer Law** | `0.25x` Uncertainty-Penalized Kelly (`allow_min_lot_round_up = False`), `<= 15%` cluster cap (`$45–$75`) | **Two-Stage Out-of-Sample `UPK QP`** (`Train -> Val -> Live`) + asymmetric crash-tail covariance penalty |
| **Empirical Expected Yield** | **`+$7.34/day` post-VM** (MC, `Sharpe=3.99`); **`+$16.35/day` post-VM** (`Val->Holdout` tape); `+$888.04` `7`-strat OOS | **`+$41.51/day` post-VM at `$5,000`** (`45.4%` util) -> **`+$43.60/day` at `$25,000`** (`12.3%` util; `$1,452` locked cap) |
| **Priority Category Focus (`#19`)** | 1) **`0%`-Fee Geopolitics (`1,454`) & Zero-Fee Politics (`2,116`)**<br>2) **Daily Weather `BUY NO` (`728` priority, `9x` V2 fee efficiency)**<br>3) **Weekly/Monthly Crypto Range (`227` priority; `0` `5m/15m` HFT)** | Add high-depth **Sports (`$1,134` med L1, $Q_{\text{cap}}^* = \$450$)** & **Scheduled Macro (`85` priority)**; route excess `> $5,000` to `Stage G` regulated cross-venue riskless arbs |
| **`HOLD` vs `PRE_EXIT` Routing (`#23`, `#28`)** | **`HOLD_TO_SETTLEMENT` (`__HOLD`) as primary engine** (`$0` settlement fee, V-bounce immune); **`PRE_RESOLUTION_EXIT`** *only* on live-L2-verified `zero_fee` markets (`volume >= $5k`), passive maker exits, or converged `>= 97.5c` winners (curved V2 fee `< 0.06c/sh`) | Automated via deterministic `optimal_dynamic_exit_rule` whenever live L2 bid depth >= clip and remaining net edge/day `< r_opp` (`30 bps/day`) |

### 2.4 Governance, Accounting & Jurisdictional Separation (`D-001`..`D-011`)

1. **Strict `DOMINUS RISKLESS` vs `DOMINUS DIRECTIONAL` Firewall (`D-002`, `D-005`, `D-009`):**
   - `DOMINUS RISKLESS` (`directional.riskless_only_mode = true`) and `< $5,000` `proposal_only_live_promotion = true` remain untouched in production. Any future directional sleeve MUST run on an isolated sub-ledger budget with independent drawdown circuit breakers so directional variance can **never** freeze zero-loss `BOND1`/`D1` harvesting.
   - Under **Three-NAV Accounting (`D-009`)**, open unhedged directional positions carry **`$0.00` value in `Guaranteed-Floor NAV`**, executable L2 bid minus V2 sell fee in `Mark-to-Bid Liquidation NAV`, and immediate `$0.00` floor haircut upon `umaResolutionStatus == "disputed"`.
   - **`D-001` Lock:** Markets `6707502` & `6707503` (`$50.51` `KMIA` disputed cost basis) remain `PERM_KMIA_D001_PROTECTED_LOCK` (`0` touches across all research/shadow modules).
2. **Owner Sovereignty & Verified External vs Advisory Controls (`D-008`, `D-011`):**
   - Per `D-011`, this roadmap strictly separates **verified external/protocol constraints** — (i) `CA-ON` / `US` / `UK` statutory & platform trading geofences (never spoof geolocation or use proxies/VPNs; keep `PUBLIC_REST` research cleanly separated from `TRADING`), (ii) Polymarket CLOB `5.0`-share / `$1.00` minimum order size and Protocol V2 curved fees, and (iii) `kraken-finland`'s `3,907 MiB` `MemorySwapMax=0B` physical RAM limit (`D-010`) — from **non-binding AI economic defaults** (`$300–$500` and `$5,000` NAV tiers, `0.25x` UPK fraction, `15%` cluster cap), which serve as transparent advisory defaults subject to exclusive Human Owner decision authority.

---

## 3. Next-Wave Research Backlog (`EXP-DIR-01`..`EXP-DIR-08`)

| ID | Origin (`#20`/`#22`/`#23`/`#28`/`#29`) | Experiment & Structural Mechanism | Zero-Overfitting Design Safeguard | Hard Falsification Criterion |
| :--- | :--- | :--- | :--- | :--- |
| **`EXP-DIR-01`** | `HYP-018` (`EXP-DIR-B01`) | **Semantic Negation Polarity Shadow Expansion:** Accrue `>= 50` forward clusters across `580` active negated contracts (`BUY YES` status-quo at `88c–95c`, `9x–20x` lower V2 fee bps/$). | `0` tunable parameters; explicit `50-50` void & `D-009` `$0.00` dispute LCB haircut. | `50`-cluster `CI95_lo <= $0` or void/dispute loss `> 35%` of gross carry. |
| **`EXP-DIR-02`** | `HYP-012` (`EXP-DIR-B02`) | **Zero-Parameter Continuous Shrinkage Up-Spike Fade (`HYP-012R`):** Replace `PBO=0.67` jump grid (`+$109.74` OOS across `15/15` CPCV splits) with `p_hat = p_mkt - 0.35 * max(0, dp_4h - 0.12)`. | Single locked functional form (`M_internal = 1`) in `shadow_runner.py`. | Forward `50`-cluster `CI95_lo <= $0` or `1.5x` cost PnL `<= $0`. |
| **`EXP-DIR-03`** | `HYP-007` & `HYP-023` (`EXP-DIR-B03`) | **Parameter-Free `negRiskAugmented` Contender `NO` & Narrow Weather Rounding `NO`:** Single-leg `BUY NO` (`BSS = +0.6156` & `+0.5775`, `0` legging risk). | Lock `M_internal = 1`; enforce `D-001` (`KMIA` lock) + `D-006` (`±0.55°C` & `$` sensor block). | Forward `50`-cluster `BH-FDR q > 0.05` or `BSS <= 0`. |
| **`EXP-DIR-04`** | `HYP-001/003/005/024` (`EXP-DIR-B04`) | **Complete Sibling-Slate Archive Backfill & Read-Only `ForecastEx` Anchor:** Ingest `100%` of scalar/deadline rungs per event + read-only external midpoints (`760` snapshots already logged). | `PUBLIC_REST` read-only only; `3,600s` embargo + `RT-11` boundary purging. | Full-slate OOS `N_clusters >= 30` fails `1.5x` cost stress. |
| **`EXP-DIR-05`** | `HYP-010` & `P1_MOMENTUM` | **Early-Listing Thin-Book Overreaction Maker Fade (`HYP-010R`):** Invert falsified `<24h` drift (`-$192.55` OOS) via passive maker resting quotes on `29,450` `<48h` new markets. | Enforce `<= 35%` queue-fill probability & `1.5c` unfilled adverse selection (`portfolio_allocation.py`). | Post-adverse-selection maker `PPDD < 50 bps/$-day`. |
| **`EXP-DIR-06`** | Agent C (`#23`) & `FIND-RT02-002` (`#28`) | **Live-L2-Verified Hybrid Fee-Regime Exit Router:** Route observed live-L2 `0%`-fee books (`3,997` active, `vol >= $5k`) and `>= 97.5c` converged winners to `PRE_EXIT` while holding V2 fee-bearing trades to CTF settlement (`+$311.63` V-bounce-purged). | Deterministic `optimal_dynamic_exit_rule` (`0` fitted parameters) + mandatory live two-sided L2 depth (`0` midpoint quote-pull fills). | Fails to beat pure `HOLD` on both forward shadow `$500` `$/day` and `Calmar`. |
| **`EXP-DIR-07`** | Agent G Two-Stage `UPK` (`#23`) | **Two-Stage Out-of-Sample `UPK QP` + `HYP-027` Disagreement Filter:** Combine `Train -> Val -> Holdout` weight fitting (`+$16.35/day` post-VM) with `HYP-027` abstention (`59.7%` loss cut). | Strict 3-split causal separation + asymmetric crash-tail covariance penalty (`max_tail_corr_jump`). | Fails to beat Equal-Weight on post-VM `$/day` or exceeds `15%` `$500` MaxDD. |
| **`EXP-DIR-08`** | `P1_L2_OBI` & `HYP-015/017/025/028` | **30-Day Live L2 Book & Bar-Volume Shadow Ingestion:** Populate `shadow_book_observations` in `shadow_research.sqlite3` (`< 60 MiB` RSS) to test microstructure & diurnal hypotheses. | Bounded ring-buffers + periodic `malloc_trim(0)` (`D-010` swapless host safety). | Net EV `<= $0` after `kraken-finland`'s `48.48 ms` `/book` RTT latency decay. |

---

## 4. Reproducible Verification Commands

```powershell
# 1. Deterministically regenerate Deliverable G machine-readable roadmap JSON (< 2s)
& "C:\Users\Anton\source\repos\Dominus\.venv\Scripts\python.exe" scripts\directional_alpha\run_portfolio_and_payoff_analysis.py --roadmap-only

# 2. Run full unit + Zero-Trust PermissionGate verification across all @prob-alpha owned files (incl. Deliverable G)
& "C:\Users\Anton\source\repos\Dominus\.venv\Scripts\python.exe" -m unittest discover -s tests -p "test_directional_alpha_prob_portfolio.py" -v
& "C:\Program Files\LibreOffice\program\python.exe" -m unittest discover -s tests -p "test_directional_alpha_prob_portfolio.py" -v
```
