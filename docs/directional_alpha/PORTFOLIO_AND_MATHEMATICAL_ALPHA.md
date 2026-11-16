# Mathematical Alpha, Proper Calibration & Multi-Scale Portfolio Allocation (`Agent C + Agent G`)

**Author:** `@prob-alpha` (Agent C — Mathematical Alpha & Payoff Valuation; Agent G — Portfolio Optimization & Account-Scale Allocation)  
**Status:** Reconciled Research Deliverable (`STRICT RESEARCH ONLY` — `0` live orders, `0` production/protected file edits)  
**Canonical Code & Artifacts:**
- Valuation & Proper Scoring Engine: [probability_and_payoff.py](file:///C:/Users/Anton/source/repos/Dominus/src/directional_alpha/probability_and_payoff.py)
- Portfolio, UPK & Scale Simulator: [portfolio_allocation.py](file:///C:/Users/Anton/source/repos/Dominus/src/directional_alpha/portfolio_allocation.py)
- Reproducible Analysis Runner: [run_portfolio_and_payoff_analysis.py](file:///C:/Users/Anton/source/repos/Dominus/scripts/directional_alpha/run_portfolio_and_payoff_analysis.py)
- Structured Empirical Output: [portfolio_allocation_results.json](file:///C:/Users/Anton/source/repos/Dominus/data/directional_alpha/portfolio_allocation_results.json)
- Verification Suite (`14/14` pass on `.venv` & LibreOffice Python): [test_directional_alpha_prob_portfolio.py](file:///C:/Users/Anton/source/repos/Dominus/tests/test_directional_alpha_prob_portfolio.py)

---

## Executive Verdict

1. **Strict Separation of Dual Profit Mechanisms Is Non-Negotiable:**
   - **Probability Edge (`HOLD_TO_SETTLEMENT`)** earns expected gross PnL $\pi_{\text{true}} - c_{\text{ask}}$ via terminal Conditional Token Framework (CTF) redemption (`$0.00` settlement fee), penalized once by entry spread/slippage, Protocol V2 curved entry fee, `50-50` void probability ($8.6\%$ historical rate in `historical_dataset.sqlite3`), conservative `$0.00` UMA dispute floor (`D-009`, $1.5\%$ historical rate), and lockup opportunity cost $r_{\text{opp}} T_{\text{eff}}$.
   - **Trading Edge (`PRE_RESOLUTION_EXIT`)** earns expected secondary-market bid drift $\mathbb{E}[P_{\text{exit,bid}}(\Delta t)] - c_{\text{ask}}$ strictly inside $(0, 1)$, paying **round-trip** half-spreads, **round-trip** depth slippage, and **round-trip** Protocol V2 curved fees (unless passive maker orders clear queue-priority fill and adverse-selection haircuts).
   - **Empirical Consequence Across `338` Live L2 Books:** On all Protocol V2 fee-bearing categories (`crypto` $r=0.07$, `sports`/`weather`/`economics`/`culture` $r=0.05$, `politics`/`finance`/`tech` $r=0.04$), crossing the spread twice on a mid-range (`50c`) contract to harvest a $+2.57\text{c}$ mid move produces **strictly negative net EV (`-0.025c` to `-2.114c/sh`)**, whereas holding the same $+5.0\text{c}$ probability edge to settlement earns **`+2.59c` to `+3.64c/sh` cash EV**. Conversely, on **`zero_fee` markets** (`geopolitics`, `politics_zero_fee`, `macro` rate subsets) **or** on winning positions that rally past `97.5c–98.5c` (where curved V2 exit fee $r p(1-p) < 0.06\text{c/sh}$ vanishes), **dynamic pre-resolution exit achieves `2.2x–15x` higher dollar-day velocity (`PPDD`)** than holding to maturity.
2. **Protocol V2 Curved-Fee `9x` NO-vs-YES Capital-Efficiency Asymmetry vs Negative Skew:**
   - Because Polymarket's V2 taker fee per share $f_{\text{V2}}(p) = r [p(1-p)]^\gamma$ is symmetric around $p = 0.50$, buying a `90c` `NO` share against an overpriced `10c` `YES` longshot pays the exact same cent fee (`0.32c–0.60c/sh`) on `9x` more deployed principal (`36–67 bps` vs `360–630 bps` on `10c` `YES`). However, `90c` `NO` carry exhibits **severe negative skewness (`-4.29`)** and vulnerability to `50-50` void haircutting (`-40c/sh` loss on void), requiring strict `UPK` variance-and-skewness sizing and `<= 15%` correlated-event caps (`D-007`).
3. **Account-Scale Verdict (`$48.81` Actual Dominus Cash vs `$500` vs `$5,000` vs `$25,000`):**
   - **Tier 1 (`$48.81` actual liquid `pUSD`, `$0.8223/day` = `168.48 bps/day` GCP VM hurdle):** Standard moderate-edge (`2.0c–3.5c`) directional portfolios **fail the VM hurdle (`-$0.37/day` post-VM)** under safe Uncertainty-Penalized Quarter-Kelly (`UPK`) because Polymarket's **`5`-share / `$1.00` minimum lot (`$2.20–$4.43` per order = `4.5%–9.1%` of `$48.81` NAV)** blocks **`72.99%`** of candidate trades. Forcing naive `5`-share round-up lifts mean pre-VM PnL to `+$1.01/day` (`+$0.19/day` post-VM) **at the unacceptable cost of a `49x` explosion in `$29.29` floor-breach probability (`0.40% -> 19.60%`)** and `61.4%` P95 MaxDD. At `$48.81`, capital belongs primarily in **`DOMINUS RISKLESS` (`BOND1`/`D1`/`NR_M1`)**, supplemented *only* by sub-`6h`, `0%`-fee catalyst trades with $\ge 5.0\text{c}$ lower-confidence-bound (`LCB`) edge (`+$0.67/day` post-VM at `0.83%` floor-breach risk).
   - **Tier 2 (`$500` account, `16.45 bps/day` VM hurdle):** Minimum-lot skips collapse from `72.99%` to **`11.63%`**, unlocking diversified multi-category **Quarter-Kelly (`0.25x` UPK)** (`+$8.16/day` pre-VM, **`+$7.34/day` post-VM**, `Sharpe = 3.99`, `3.20%` floor-breach risk — strictly dominating Half-Kelly on Sharpe, Sortino, MaxDD, and survival).
   - **Tier 3 (`$5,000` & `$25,000` accounts, `1.64` & `0.33 bps/day` VM hurdles):** Order-book depth concavity (`$5.45` crypto L1 / `$5.59` weather L1 vs `$76.78` politics / `$1,134.39` sports L1) binds at exact marginal-zero clip ceilings $Q_{\text{cap}}^*$ (`$30.96` weather, `$79.61` crypto, `$194.02` politics, `$450.00` sports). Scaling capital `5x` from `$5,000` to `$25,000` lifts post-VM profit by only **`+5.0%` (`+$41.51/day -> +$43.60/day`)** while utilization drops from `45.4%` to **`12.3%`**.
4. **Empirical `51`-Strategy Out-of-Sample Combination (`@strategy-lab` `34` Non-Baseline Configs + `@novel-alpha` `17` Hypotheses):**
   - **Proper Calibration:** **`13` strategies** beat the Polymarket market-implied midpoint on **both** Brier Skill Score (`BSS > 0`) and Log-Loss Skill Score simultaneously in Post-Train OOS (`N >= 8`), led by `HYP_007_AUGMENTED_CONTENDER_NO` (`BSS = +0.616`), `HYP_023_WEATHER_HORIZON_ROUNDING` (`BSS = +0.578`), `HYP_009_NEW_MKT_IGNORANCE_ANCHOR` (`N = 235`, `BSS = +0.144`, `ECE = 0.0078`), `HYP_018_SEMANTIC_POLARITY_AWARE` (`BSS = +0.131`), `HYP_012_ASYM_UP_SPIKE_FADE` (`BSS = +0.125`), `P1_SHORT_OVERREACTION_REVERSION__PRE_EXIT` (`N = 134`, `BSS = +0.102`), and `P3_LIQUIDITY_SHOCK_SNAPBACK__HOLD` (`N = 155`, `BSS = +0.093`).
   - **Diversification Lift & Stacked-ML Warning:** Across the `40`-day Post-Train OOS window (`t > 1791252025.0`), UPK QP (`40% HYP_012 + 40% P4_CALIBRATED_LOGISTIC_RESIDUAL__HOLD + 20% HYP_009`) lifts annualized OOS Sharpe **`4.49x` (`1.38 -> 6.20`)** and cuts MaxDD **`-77.5%` (`29.64% -> 6.68%`)** vs the single Train champion. Crucially, however, **Two-Stage Out-of-Sample Allocation (`50..75%` Validation -> `75..100%` Sealed Holdout)** exposes that Stage-1 ML in-sample optimism on `0..50%` over-weights `P4_CALIBRATED_LOGISTIC_RESIDUAL`; fitting portfolio weights strictly on out-of-sample `Validation` shifts `100%` of capital to structural shock/reversion winners (`40.0% P3_LIQUIDITY_SHOCK_SNAPBACK__HOLD`, `38.9% P1_BOUNDARY_TREND_EXHAUSTION__PRE_EXIT`, `10.9% P3_CROWD_JUMP_REGIME__PRE_EXIT`, `10.2% P1_SHORT_OVERREACTION_REVERSION__PRE_EXIT`), lifting Sealed Holdout `$500` chronological tape-replay PnL from **`-$28.71` (`-$5.89/day` post-VM) to `+$97.30` (`+$16.35/day` post-VM)** and `$5,000` tape-replay PnL to **`+$1,680.58` (`5.77%` MaxDD)** — while **Tier 1 (`$48.81`) still loses `-$0.41/day` to `-$2.41/day` post-VM (`45.7%–46.0%` MaxDD)** across every OOS tape replay!

---

## 1. Agent C — Mathematical Alpha & Dual Profit-Mechanism Engine

### 1.1 Probability Edge (`HOLD_TO_SETTLEMENT`) — 4-State CTF Valuation

Let $p_{\text{true}} \in (0, 1)$ denote the true physical probability that `YES` resolves to `$1.00`, and define the side-adjusted true win probability:

$$\pi_{\text{side}} = \begin{cases} p_{\text{true}}, & \text{side} = \text{YES} \\ 1 - p_{\text{true}}, & \text{side} = \text{NO} \end{cases}$$

Let $p_{\text{ask}}$ be the executable best ask on the chosen side, $\delta_{\text{in}} \ge 0$ the L2 depth/latency entry slippage per share, $c_{\text{exec}} = \min(0.999, p_{\text{ask}} + \delta_{\text{in}})$ the executable entry price, and $f_{\text{in}}$ the Polymarket Protocol V2 entry fee per share (`0` for resting makers or `zero_fee` markets; $r [c_{\text{exec}}(1 - c_{\text{exec}})]^\gamma$ for V2 takers, minus maker rebate if passive). All-in cash committed per share is:

$$c_{\text{all-in}} = c_{\text{exec}} + f_{\text{in}}$$

Terminal CTF redemption charges **zero exit fee**, but empirical Polymarket resolution includes four mutually exclusive states (`RT-04`, `D-009`):
1. **Clean Win** w.p. $(1 - p_{\text{disp}} - p_{\text{void}})\pi_{\text{side}}$: payout `$1.00`/share;
2. **Clean Loss** w.p. $(1 - p_{\text{disp}} - p_{\text{void}})(1 - \pi_{\text{side}})$: payout `$0.00`/share;
3. **`50-50` Void / Cancelled Split** w.p. $p_{\text{void}}$: payout `$0.50`/share;
4. **Disputed / Frozen UMA Resolution** w.p. $p_{\text{disp}}$: conservative guaranteed-floor payout $v_{\text{disp}} = \$0.00$/share (`D-009`) plus extra capital lockup $T_{\text{disp}}$.

Expected settlement payout, cash EV, economic EV, and **Profit Per Dollar-Day Committed (`PPDD`)** are:

$$\mathbb{E}[Y_{\text{settle}}] = (1 - p_{\text{disp}} - p_{\text{void}})\pi_{\text{side}} + 0.50\,p_{\text{void}} + v_{\text{disp}}\,p_{\text{disp}}$$

$$\text{EV}_{\text{cash}}^{\text{hold}} = \mathbb{E}[Y_{\text{settle}}] - c_{\text{all-in}} = \underbrace{(\pi_{\text{side}} - p_{\text{ask}})}_{\text{Gross Probability Edge}} - \delta_{\text{in}} - f_{\text{in}} - \underbrace{\left[\pi_{\text{side}}(p_{\text{disp}} + p_{\text{void}}) - 0.50\,p_{\text{void}} - v_{\text{disp}}\,p_{\text{disp}}\right]}_{\text{Void + UMA Dispute Haircut}}$$

$$\text{EV}_{\text{econ}}^{\text{hold}} = \text{EV}_{\text{cash}}^{\text{hold}} - r_{\text{opp}}\,c_{\text{all-in}}\,T_{\text{eff}}, \qquad \text{PPDD}_{\text{econ}}^{\text{hold}} = \frac{\text{EV}_{\text{econ}}^{\text{hold}}}{c_{\text{all-in}}\,T_{\text{eff}}}, \quad T_{\text{eff}} = T_{\text{days}} + p_{\text{disp}} T_{\text{disp}}$$

Solving $\text{EV}_{\text{econ}}^{\text{hold}} = 0$ yields the exact **all-in breakeven win probability**:

$$\pi_{\text{BE}} = \frac{c_{\text{all-in}}(1 + r_{\text{opp}} T_{\text{eff}}) - 0.50\,p_{\text{void}} - v_{\text{disp}}\,p_{\text{disp}}}{1 - p_{\text{disp}} - p_{\text{void}}}$$

### 1.2 Trading Edge (`PRE_RESOLUTION_EXIT`) — Secondary-Market Exit Distribution

Pre-resolution exits liquidate into secondary-market CLOB bids $P_{\text{exit,bid}}(\tau) \in (0, 1)$ at stopping horizon $\tau < T_{\text{settle}}$. Applying $\{0, 1\}$ binary settlement payoffs to pre-resolution trades is a **severe valuation bug** (`evaluate_pre_resolution_exit` raises `ValueError` if any exit scenario has $p_{\text{exit}} \le 0$ or $p_{\text{exit}} \ge 1$). Over discrete or barrier-stopped exit scenarios $i \in \{1, \dots, M\}$ with probabilities $w_i$, executable exit prices $b_i = \max(0.001, p_{\text{bid},i} - \delta_{\text{out},i})$, exit fees $f_{\text{out},i}$, and holding durations $\tau_i$:

$$\text{Proceeds}_i = \begin{cases} b_i - f_{\text{out}}(b_i), & \text{taker exit or filled passive maker exit} \\ b_{\text{unfilled},i} - f_{\text{taker}}(b_{\text{unfilled},i}), & \text{unfilled passive maker forced to cross fallback bid} \end{cases}$$

$$\text{EV}_{\text{cash}}^{\text{exit}} = \sum_{i=1}^M w_i\,\text{Proceeds}_i - c_{\text{all-in}} = \Delta p_{\text{mid,gross}} - \text{Drag}_{\text{RT,spread+slip}} - \text{Drag}_{\text{RT,fees}}$$

### 1.3 Empirical 12-Category Dual-Mechanism Valuation Matrix (`338` Live L2 Books)

Calibrated directly to `@microstructure`'s `338`-book L2 snapshot sweep (`data/directional_alpha/microstructure_calibration.json`) and live November 2026 Protocol V2 fee schedules ($r_{\text{opp}} = 85\text{ bps/day}$ `DOMINUS RISKLESS` benchmark):

| Category | V2 Fee $r$ | Median Half-Spread | Median L1 Ask (`$`) | Mid-`50c` (`+5c` Edge, `3d`) Hold $\text{EV}_{\text{cash}}$ | Hold $\text{PPDD}_{\text{econ}}$ | Mid-`50c` Pre-Exit (`0.42d`) $\text{EV}_{\text{cash}}$ | Pre-Exit RT Fee Drag | Optimal Mid-`50c` Mechanism | `90c` NO vs `10c` Longshot Fee (`c/sh`) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`geopolitics`** (`zero_fee`) | `0.00` | `0.50c` | `$42.60` | **`+4.19c`** | `+189.2 bps/d` | **`+1.06c`** | `0.00c` | **`PRE_RESOLUTION_EXIT`** (`421.2 bps/d`) | **`0.000c`** |
| **`politics_zero_fee`** | `0.00` | `0.50c` | `$76.80` | **`+4.19c`** | `+189.2 bps/d` | **`+1.06c`** | `0.00c` | **`PRE_RESOLUTION_EXIT`** (`421.2 bps/d`) | **`0.000c`** |
| **`politics`** (V2 fee subset) | `0.04` | `0.05c` | `$76.78` | **`+3.64c`** | `+150.7 bps/d` | `-0.025c` | `1.985c` | **`HOLD_TO_SETTLEMENT`** | `0.354c` |
| **`economics`** | `0.05` | `0.175c` | `$22.02` | **`+3.26c`** | `+124.5 bps/d` | `-0.776c` | `2.481c` | **`HOLD_TO_SETTLEMENT`** | `0.437c` |
| **`sports`** | `0.05` | `0.50c` | `$1,134.39` | **`+2.94c`** | `+102.8 bps/d` | `-1.421c` | `2.481c` | **`HOLD_TO_SETTLEMENT`** | `0.424c` |
| **`weather`** | `0.05` | `0.50c` | `$5.59` | **`+2.94c`** | `+102.8 bps/d` | `-1.421c` | `2.481c` | **`HOLD_TO_SETTLEMENT`** | `0.424c` |
| **`tech`** | `0.04` | `0.775c` | `$34.49` | **`+2.91c`** | `+100.8 bps/d` | `-1.480c` | `1.985c` | **`HOLD_TO_SETTLEMENT`** | `0.330c` |
| **`culture`** | `0.05` | `0.55c` | `$9.45` | **`+2.89c`** | `+99.4 bps/d` | `-1.521c` | `2.481c` | **`HOLD_TO_SETTLEMENT`** | `0.422c` |
| **`finance`** | `0.04` | `0.95c` | `$9.70` | **`+2.74c`** | `+89.4 bps/d` | `-1.825c` | `1.985c` | **`HOLD_TO_SETTLEMENT`** | `0.324c` |
| **`crypto`** | `0.07` | `0.35c` | `$5.45` | **`+2.59c`** | `+79.3 bps/d` | `-2.114c` | `3.474c` | **`HOLD_TO_SETTLEMENT`** | `0.602c` |

### 1.4 Optimal Dynamic Exit Stopping Frontier (`optimal_dynamic_exit_rule`)

Even when `HOLD_TO_SETTLEMENT` is optimal at entry (`50c`), once a contract rallies into the **`96c–99.2c` convergence zone**, curved V2 exit fees collapse ($0.04 \times 0.985 \times 0.015 = 0.059\text{c/sh}$) while remaining upside shrinks to pennies locked for days:

| Current Bid | Remaining `0.25d` (`6h`) | Remaining `1.0d` | Remaining `5.0d` | Remaining `14.0d` |
| :---: | :---: | :---: | :---: | :---: |
| **`$0.940`** | `HOLD` (`+2,071 bps/d`) | `HOLD` (`+539 bps/d`) | `HOLD` (`+109 bps/d`) | **`EXIT NOW`** (`+39 bps/d < r_opp`) |
| **`$0.960`** | `HOLD` (`+1,208 bps/d`) | `HOLD` (`+314 bps/d`) | **`EXIT NOW`** (`+63.6 bps/d < r_opp`) | **`EXIT NOW`** (`+22.8 bps/d`) |
| **`$0.975`** | `HOLD` (`+583 bps/d`) | `HOLD` (`+152 bps/d`) | **`EXIT NOW`** (`+30.7 bps/d < r_opp`) | **`EXIT NOW`** (`+11.0 bps/d`) |
| **`$0.985`** | `HOLD` (`+177 bps/d`) | **`EXIT NOW`** (`+46.2 bps/d < r_opp`) | **`EXIT NOW`** (`+9.3 bps/d`) | **`EXIT NOW`** (`+3.3 bps/d`) |
| **`$0.992`** | **`EXIT NOW`** (`-102 bps/d`, UMA drag > upside) | **`EXIT NOW`** (`-26.5 bps/d`) | **`EXIT NOW`** (`-5.4 bps/d`) | **`EXIT NOW`** (`-1.9 bps/d`) |

### 1.5 Forensic Proof of Dominus's 41 Retired Live Directional Trades vs 77 Riskless Trades

Reconciling `PROJECT_STATE.md` Section 3.2 (`118` real filled wallet trades on `0x013A...74e9`) through `evaluate_barrier_trading_edge`:
- **`77` Pure-Riskless Trades (`D1`/`BOND1`/merges):** `77W / 0L` (`100.0%` WR), **`+$17.9281` net PnL**, `$0.5825` fees on `$867.79` notional (`+206.59 bps` net ROI on turnover).
- **`41` Retired Directional Trades:** `30W / 11L` (`73.17%` WR), **`-$73.3385` net PnL**, `$12.7432` fees on `$873.11` notional.
- **Exact Root Cause of `SLEEVE_1_SUBHOURLY_15M` (`24W / 8L = 75.0% WR`, `-$55.24` Net PnL):** Buying `~80c` sub-hourly crypto contracts with a `+15c` gross target (`95c` bid) and a `-52c` hard bid-drop salvage stop (`28c` bid) under `7%` V2 crypto fees yields `round_trip_fee_drag = 1.72c/sh`, `pnl_skewness = -1.155`, and **breakeven win rate $p_{\text{BE}} = 79.7\%$**. At the realized `75.0%` win rate, true cash EV was **`-5.47c/share`**, magnified into `-$55.24` realized drawdown by `~35%` over-Kelly clips (`$21.13` average notional on `~$60` equity).

---

## 2. Proper Scoring Rules, `1,394`-Contract Market Calibration & Epistemic Shrinkage

### 2.1 Strictly Proper Scoring & Continuous `[0, 1]` Outcome Support (`RT-04`)

`probability_and_payoff.py` implements Brier Score, Brier Skill Score (`BSS` vs causal CLOB midpoint), Cross-Entropy (`Log-Loss` generalized to continuous $y_i \in [0, 1]$ so `50-50` voids $y_i = 0.50$ and `D-009` disputed floors $y_i = 0.00$ are never silently dropped), Information Gain in bits, ECE, and the exact Murphy (1973) decomposition $\text{BS} = \text{REL} - \text{RES} + \text{UNC}$.

Evaluating the strictly causal pre-outcome quote (`is_leak_free_pre_outcome = 1` closest to `25%` of scheduled `[created_ts, end_ts]`) across **`1,394` resolved contracts** in `historical_dataset.sqlite3`:
- **Aggregate Market Baseline:** `Brier = 0.11708`, `LogLoss = 0.42281`, `ECE = 0.02990`.
- **Category Inefficiency Ranking (by Market `ECE` & `Brier`):**
  - `crypto` (`n=130`): `Brier = 0.19788`, `LogLoss = 0.57568`, **`ECE = 0.11408`** (largest calibration error)
  - `sports` (`n=276`): `Brier = 0.12111`, `LogLoss = 0.64646`, **`ECE = 0.07912`**
  - `economics_macro` (`n=147`): `Brier = 0.07817`, `LogLoss = 0.27053`, **`ECE = 0.07230`**
  - `weather` (`n=150`): `Brier = 0.09859`, `LogLoss = 0.32785`, **`ECE = 0.06656`**
  - `tech_ai` (`n=145`): `Brier = 0.12029`, `LogLoss = 0.37956`, `ECE = 0.04972`
  - `geopolitics` (`n=148`): `Brier = 0.11049`, `LogLoss = 0.35235`, `ECE = 0.04692`
  - `finance` (`n=147`): `Brier = 0.15043`, `LogLoss = 0.45086`, `ECE = 0.04431`
  - `culture_science` (`n=143`): `Brier = 0.08087`, `LogLoss = 0.26495`, `ECE = 0.03998`
  - `politics` (`n=108`): `Brier = 0.09542`, `LogLoss = 0.33185`, `ECE = 0.02770` (sharpest baseline)
- **Reliability Curve Anomaly:** Mid-range bins `[0.40, 0.50)` (`n=122`, pred `0.4528` vs actual `0.3852`, gap **`-6.75c`**) and `[0.50, 0.60)` (`n=263`, pred `0.5117` vs actual `0.4506`, gap **`-6.11c`**) exhibit systematic `YES` overpricing (influenced both by retail affirmative bias and `50-50` / disputed resolutions).

### 2.2 Uncertainty-Penalized Kelly (`UPK`) — Exact 7-Point Gauss-Hermite Proof

Standard plug-in Kelly $f_{\text{plug}} = \frac{\hat{\pi} - c}{1 - c}$ treats noisy point estimates $\hat{\pi} \sim \mathcal{N}(\pi, \sigma_p^2)$ as exact truth. Whenever estimation error pushes $f(\hat{\pi}) > 2 f^*(\pi)$, true geometric growth $G(f; \pi)$ turns **strictly negative**. `uncertainty_penalized_kelly_binary` shrinks sizing via both an epistemic lower confidence bound $\pi_{\text{LCB}} = \hat{\pi} - z_\alpha \sigma_p$ and Bayesian precision shrinkage $S_{\text{Bayes}} = \frac{(\hat{\pi} - c)^2}{(\hat{\pi} - c)^2 + \eta \sigma_p^2}$:

| Independent Clusters $N_{\text{eff}}$ | Epistemic $\sigma_p$ | `95%` Logit CI | Plug-In Full Kelly | Bayesian Shrinkage | `UPK` Quarter-Kelly | $\mathbb{E}[G(f_{\text{plug}})]$ (`bps`) | $\mathbb{E}[G(f_{\text{UPK}})]$ (`bps`) | Passes `0.75\sigma` Gate? |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`8`** | `0.1508` | `[0.270, 0.801]` | `7.94%` | `0.000` | **`0.00%`** | **`-283.24 bps`** | **`+6.38 bps`** | `False` |
| **`15`** | `0.1180` | `[0.324, 0.757]` | `7.94%` | `0.000` | **`0.00%`** | **`-146.66 bps`** | **`+6.29 bps`** | `False` |
| **`30`** | `0.0875` | `[0.379, 0.710]` | `7.94%` | `0.000` | **`0.00%`** | **`-62.46 bps`** | **`+5.94 bps`** | `False` |
| **`75`** | `0.0576` | `[0.437, 0.659]` | `7.94%` | `0.314` | **`0.16%`** | **`-12.87 bps`** | **`+5.96 bps`** | `False` |
| **`200`** | `0.0369` | `[0.477, 0.621]` | `7.94%` | `0.527` | **`0.55%`** | `+8.05 bps` | **`+6.75 bps`** | **`True`** |
| **`600`** | `0.0236` | `[0.504, 0.596]` | `7.94%` | `0.733` | **`1.02%`** | `+20.19 bps` | **`+7.84 bps`** | **`True`** |

---

## 3. Agent G — Account-Scale Physics (`$48.81`, `$500`, `$5,000`, `$25,000`) & Capacity

### 3.1 Polymarket `5`-Share / `$1.00` Minimum-Lot Phase Diagram

On Polymarket's CLOB, every limit/marketable order requires $\text{shares} \ge 5.0$ and $\text{notional} \ge \$1.00$, so $Q_{\min}(p_{\text{ask}}) = \max(\$1.00, 5 p_{\text{ask}})$:

| Entry Ask $p_{\text{ask}}$ | Min Legal `5`-Share Order | Share of **`$48.81`** NAV | Min Edge Needed for Safe Quarter-Kelly on **`$48.81`** | Share of **`$500`** NAV |
| :---: | :---: | :---: | :---: | :---: |
| **`$0.15`** | `$1.00` (`6.66 sh`) | `2.05%` | **`+6.97c`** | `0.20%` |
| **`$0.35`** | `$1.75` (`5.00 sh`) | `3.59%` | **`+9.32c`** | `0.35%` |
| **`$0.50`** | `$2.50` (`5.00 sh`) | `5.12%` | **`+10.24c`** | `0.50%` |
| **`$0.70`** | `$3.50` (`5.00 sh`) | `7.17%` | **`+8.60c`** | `0.70%` |
| **`$0.85`** | `$4.25` (`5.00 sh`) | `8.71%` | **`+5.22c`** | `0.85%` |
| **`$0.92`** | `$4.60` (`5.00 sh`) | `9.42%` | **`+3.02c`** | `0.92%` |
| **`$0.96`** | `$4.80` (`5.00 sh`) | `9.83%` | **`+1.57c`** | `0.96%` |

### 3.2 Multi-Scale 60-Day Correlated-Cluster & Continuous-Lockup Simulation

Simulating 4 realistic post-cost multi-category directional archetypes (`1.8c–3.4c` net edge, `32%–38%` passive maker queue fill probability + `1.4c–1.6c` maker adverse selection, empirical `50-50` void & UMA dispute rates, Gaussian-copula intra-cluster & macro correlations, and `$24.67/mo = $0.8223/day` GCP VM hurdle):

| Account Regime | Initial Cash | VM Hurdle (`/day`) | `5`-Sh Lot Skip `%` | Capital Util `%` | Pre-VM `$/day` | **Post-VM `$/day`** | Riskless Bench Pre-VM `$/day` | Floor-Breach (`40%` DD) `%` | P95 MaxDD | Ann. Sharpe |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Tier 1 Safe UPK (`No Round-Up`)** | **`$48.81`** | `168.48 bps` | **`72.99%`** | `26.7%` | `+$0.46` | **`-$0.37`** (`FAIL`) | `+$0.41` (`0%` DD) | `0.40%` | `36.2%` | `3.51` |
| **Tier 1 Naive `5`-Sh Round-Up** | **`$48.81`** | `168.48 bps` | `18.31%` | `60.1%` | `+$1.01` | `+$0.19` | `+$0.41` (`0%` DD) | **`19.60%` (`49x`!)** | **`61.4%`** | `3.32` |
| **Tier 2 Quarter-Kelly (`0.25x`)** | **`$500.00`** | `16.45 bps` | **`11.63%`** | `54.2%` | `+$8.16` | **`+$7.34`** (`PASS`) | `+$4.25` | **`3.20%`** | `47.6%` | **`3.99`** |
| **Tier 2 Half-Kelly (`0.50x`)** | **`$500.00`** | `16.45 bps` | `7.26%` | `73.6%` | `+$11.60` | `+$10.78` | `+$4.25` | **`14.80%` (`4.6x`!)** | `62.1%` | `3.25` |
| **Tier 3 Quarter-Kelly (`0.25x`)** | **`$5,000`** | `1.64 bps` | `3.93%` | `45.4%` | `+$42.33` | **`+$41.51`** (`PASS`) | `+$29.75` | `3.50%` | `42.5%` | `3.21` |
| **Tier 3B Depth-Saturated (`0.25x`)** | **`$25,000`** | `0.33 bps` | `3.92%` | **`12.3%`** | `+$44.42` | **`+$43.60`** (Flat!) | `+$29.75` | `0.00%` | `14.2%` | `2.80` |

### 3.3 Tier 1 (`$48.81`) Survival Frontier — Which Directional Profiles Survive Small Cash?

| Probe Profile (`Ask`, `True Net Edge`, `Hold`) | Min `5`-Sh Lot | `5`-Sh Skip `%` | Pre-VM `$/day` | Post-VM `$/day` | Clears `$0.8223/d` VM? | Beats `DOMINUS RISKLESS`? |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `Ask $0.50`, `+2.5c` edge, `2.00d` hold | `$2.50` | `93.73%` | `$0.00` | `-$0.82` | `False` | `False` |
| `Ask $0.50`, `+4.5c` edge, `0.75d` hold | `$2.50` | `99.96%` | `$0.00` | `-$0.82` | `False` | `False` |
| `Ask $0.30`, `+5.5c` edge, `0.35d` hold | `$1.50` | `99.61%` | `+$0.01` | `-$0.82` | `False` | `False` |
| `Ask $0.25`, `+7.0c` edge, `0.25d` (`6h`) hold | `$1.25` | `65.40%` | `+$0.60` | `-$0.22` | `False` | **`True`** (pre-VM) |
| `Ask $0.90`, `+3.5c` edge, `0.25d` (`6h`) `0%`-fee | `$4.50` | `76.10%` | `+$0.17` | `-$0.65` | `False` | `False` |
| **`Ask $0.92`, `+5.0c` edge, `0.20d` (`4.8h`) `0%`-fee** | **`$4.60`** | **`8.23%`** | **`+$1.49`** | **`+$0.67`** | **`True`** | **`True` (`0.83%` ruin)** |

### 3.4 Concave L2 Order-Book Dollar Capacity Ceilings ($Q_{\text{cap}}^*$)

Solving $\frac{d}{dQ}\left[\frac{Q}{p_{\text{ask}}}(\pi_{\text{LCB}} - p_{\text{ask}} - f_{\text{in}} - s(Q))\right] = 0$ under empirically calibrated category L2 depth curves:

| Strategy Archetype | Category | Entry Mode | Median L1 Ask (`$`) | Optimal Marginal-Zero Clip $Q_{\text{cap}}^*$ | Breakeven Clip $Q_{\text{BE}}$ | Steady-State Capital Capacity | Max Net Profit / Day |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`WEATHER_CALIBRATED_BUCKET_DIVERGENCE`** | `weather` | Passive Maker (`38%` fill) | `$13.97` | **`$30.96`** | `$71.44` | **`$20.71`** | `$0.76/day` |
| **`CRYPTO_DAILY_BARRIER_CALIBRATION`** | `crypto` | Passive Maker (`32%` fill) | `$16.35` | **`$79.61`** | `$175.27` | **`$29.81`** | `$0.87/day` |
| **`GEOPOL_POLITICS_NO_LONGSHOT_CARRY`** | `politics` | Zero-Fee Taker | `$76.78` | **`$194.02`** | `$438.91` | **`$1,086.50`** | `$3.12/day` |
| **`SPORTS_MACRO_JUMP_REVERSION_EXIT`** | `sports` | V2 Taker Pre-Exit | `$450.00` | **`$450.00`** | `$654.62` | **`$315.00`** | `$16.91/day` |
| **Combined 4-Family Directional Book** | Multi-Cat | Hybrid | — | — | — | **`$1,452.02`** active locked (`~$3,200` total NAV at `45%` util) | **`~$21.66–$43.60/day`** |

---

## 4. Multi-Strategy Optimization, Tail Correlation & Empirical OOS Combination

### 4.1 Leak-Free UPK Quadratic Program & Shared-Factor Tail Penalty

`evaluate_oos_multi_strategy_combination` fits simplex weights $w \in [0, w_{\max}]^K$, $\sum_k w_k \le 1$, strictly on **boundary-purged Train returns** (`settlement_ts <= split_anchor_ts` per `data_audit_manifest.json` `RT-11` rule, purging all straddling open trades) by maximizing:

$$\max_{w \ge 0, \sum w_k \le 1} \; w^\top \mu_{\text{LCB,train}} - \frac{\lambda}{2} w^\top \widehat{\Sigma}_{\text{LW,train}} w, \qquad \mu_{\text{LCB},k} = \hat{\mu}_k - z_{\text{amb}} \frac{\hat{\sigma}_k}{\sqrt{T_{\text{train}}}}$$

where $\widehat{\Sigma}_{\text{LW,train}}$ applies Ledoit-Wolf shrinkage (`0.25` toward diagonal variance) **plus an explicit asymmetric downside-crash covariance penalty** whenever conditional joint 15th-percentile crash correlation $\rho_{\text{tail}}(i, j)$ exceeds unconditional correlation $\rho_{\text{all}}(i, j)$. Strategies with $\mu_{\text{LCB},k} \le 0$ receive **exact zero weight** (`w_k = 0.0`), preventing negative-EV strategies from diluting OOS capital.

### 4.2 Empirical OOS Proper Calibration Leaderboard (`@strategy-lab` + `@novel-alpha`)

Evaluating all `51` ingested non-baseline strategy configurations (`34` from [core_strategy_results.json](file:///C:/Users/Anton/source/repos/Dominus/data/directional_alpha/core_strategy_results.json) + `17` from [novel_alpha_results.json](file:///C:/Users/Anton/source/repos/Dominus/data/directional_alpha/novel_alpha_results.json)) on boundary-purged Post-Train OOS trades (`entry_ts > 1791252025.0`, `N >= 8` scored predictions with continuous `[0, 1]` payouts including `0.50` voids and `0.00` `D-009` disputed floors):

| Rank | Strategy / Hypothesis ID | Owner | OOS `N` | Model Brier | Market Brier | **Brier Skill (`BSS`)** | **Log-Loss Skill** | Info Gain (bits) | Model `ECE` | Beats Market on BOTH? |
| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| 1 | `HYP_007_AUGMENTED_CONTENDER_NO` | `@novel-alpha` | `25` | `0.00616` | `0.01602` | **`+0.6156`** | `+0.3973` | `+0.0741` | `0.0746` | **`True`** |
| 2 | `HYP_023_WEATHER_HORIZON_ROUNDING` | `@novel-alpha` | `8` | `0.00541` | `0.01281` | **`+0.5775`** | `+0.3644` | `+0.0614` | `0.0714` | **`True`** |
| 3 | `HYP_009_NEW_MKT_IGNORANCE_ANCHOR` | `@novel-alpha` | `235` | `0.14903` | `0.17420` | **`+0.1445`** | `+0.0756` | `+0.0746` | **`0.0078`** | **`True`** |
| 4 | `HYP_018_SEMANTIC_POLARITY_AWARE` | `@novel-alpha` | `41` | `0.02500` | `0.02876` | **`+0.1310`** | `+0.1438` | `+0.0322` | `0.0128` | **`True`** |
| 5 | `HYP_012_ASYM_UP_SPIKE_FADE` | `@novel-alpha` | `81` | `0.18848` | `0.21537` | **`+0.1249`** | `+0.0901` | `+0.0806` | `0.1425` | **`True`** |
| 6 | `P1_SHORT_OVERREACTION_REVERSION__PRE_EXIT` | `@strategy-lab` | `134` | `0.17769` | `0.19797` | **`+0.1024`** | `+0.0744` | `+0.0699` | `0.0902` | **`True`** |
| 7 | `P4_CONTEXTUAL_BANDIT_META__PRE_EXIT` | `@strategy-lab` | `249` | `0.14062` | `0.15535` | **`+0.0948`** | `+0.0558` | `+0.0462` | `0.0370` | **`True`** |
| 8 | `P1_SHORT_OVERREACTION_REVERSION__HOLD` | `@strategy-lab` | `85` | `0.21131` | `0.23325` | **`+0.0941`** | `+0.0780` | `+0.0806` | `0.1080` | **`True`** |
| 9 | `P3_LIQUIDITY_SHOCK_SNAPBACK__HOLD` | `@strategy-lab` | `155` | `0.18731` | `0.20646` | **`+0.0927`** | `+0.0673` | `+0.0682` | `0.0743` | **`True`** |
| 10 | `P3_LIQUIDITY_SHOCK_SNAPBACK__PRE_EXIT` | `@strategy-lab` | `263` | `0.15840` | `0.17316` | **`+0.0852`** | `+0.0527` | `+0.0471` | `0.0265` | **`True`** |
| 11 | `HYP_027_ENSEMBLE_CONVICTION` | `@novel-alpha` | `11` | `0.17886` | `0.19099` | `+0.0635` | `+0.0351` | `+0.0288` | `0.1653` | **`True`** |
| 12 | `HYP_016_NARRATIVE_LONGSHOT_NO` | `@novel-alpha` | `37` | `0.05296` | `0.05504` | `+0.0376` | `+0.0003` | `+0.0001` | `0.0185` | **`True`** |
| 13 | `P3_CROWD_JUMP_REGIME__PRE_EXIT` | `@strategy-lab` | `202` | `0.16664` | `0.16949` | `+0.0168` | `+0.0091` | `+0.0076` | `0.0488` | **`True`** |

### 4.3 Multi-Strategy Portfolio Combination Across Three Causal Regimes (`$500` Daily Series)

To guard against Stage-1 ML in-sample optimism when combining Pillar-4 ML strategies (`Logistic`, `GBDT`) with structural rules, `run_portfolio_and_payoff_analysis.py` evaluates three strictly causal Train->OOS allocation regimes (deduplicating `__HOLD` vs `__PRE_EXIT` per atomic `base_strategy_id` strictly inside the estimation window, excluding `BASELINE` and `P4_CONTEXTUAL_BANDIT_META` wrappers from atomic QP weights, and selecting `valid_sids` strictly from estimation-window series with zero OOS peeking):

1. **Regime A (`primary_post_train_50pct_oos`):** Fit weights on `0..50%` (`359` days, `t_exit <= 1791252025.0`) -> Test on `50..100%` (`40` OOS days, `4,186` pooled trades). Active UPK weights: `HYP_012_ASYM_UP_SPIKE_FADE (40.0%)`, `P4_CALIBRATED_LOGISTIC_RESIDUAL__HOLD (40.0%)`, `HYP_009_NEW_MKT_IGNORANCE_ANCHOR (20.0%)`.
2. **Regime B (`sealed_holdout_75pct_oos`):** Fit weights on `0..75%` (`391` days, `t_exit <= 1794052848.0`, which still contains Stage-1 ML in-sample `0..50%` trades) -> Test on `75..100%` (`9` exit-days / `5.67` entry-span days, `1,550` pooled trades).
3. **Regime C (`val_selected_to_sealed_holdout_oos` — Gold-Standard Two-Stage Out-of-Sample Allocation):** Stage-1 models fit on `0..50%`; Stage-2 UPK QP fits portfolio weights strictly on **out-of-sample `Validation` (`50..75%`, `32` days)** -> Stage-3 evaluates untouched **`Sealed Holdout` (`75..100%`)**. Eliminating Stage-1 ML in-sample optimism drops `P4_CALIBRATED_LOGISTIC_RESIDUAL` to `0.0%` and allocates strictly to structural shock/reversion families: `P3_LIQUIDITY_SHOCK_SNAPBACK__HOLD (40.00%)`, `P1_BOUNDARY_TREND_EXHAUSTION__PRE_EXIT (38.91%)`, `P3_CROWD_JUMP_REGIME__PRE_EXIT (10.87%)`, and `P1_SHORT_OVERREACTION_REVERSION__PRE_EXIT (10.22%)`.

| Regime & Allocation Scheme (`$500` Ref) | OOS Days | Post-VM `$/day` | Ann. Sharpe | Ann. Sortino | MaxDD (`%`) | `CVaR_95` Daily (`%`) | Calmar | Beats Single Champion? |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Regime A (`50..100%` OOS) — Single Train Champ (`P4_LOGISTIC`)** | `40` | `+$0.99` | `1.38` | `4.03` | `29.64%` | `-10.98%` | `8.50` | Baseline |
| **Regime A (`50..100%` OOS) — UPK Quadratic Program** | `40` | **`+$13.85`** | **`6.20`** | **`37.21`** | **`6.68%`** | **`-4.13%`** | **`117.26`** | **`True` (`4.49x` Sharpe, `-77%` DD)** |
| **Regime A (`50..100%` OOS) — Equal-Weight Positive-Train (`7`)** | `40` | `+$6.66` | **`6.34`** | **`50.24`** | **`2.82%`** | **`-1.73%`** | **`161.02`** | **`True`** |
| **Regime A (`50..100%` OOS) — Inverse-Vol Positive-Train** | `40` | `-$0.71` | `0.91` | `1.19` | `3.36%` | `-1.69%` | `2.66` | `False` (Starves high-edge!) |
| **Regime C (`Val -> Holdout`) — Single Val Champ (`HYP_012`)** | `9` | `+$0.01` | `2.53` | `6.22` | `1.26%` | `-1.26%` | `50.24` | Baseline |
| **Regime C (`Val -> Holdout`) — Two-Stage UPK QP (`4` Families)** | `9` | **`+$15.00`** | **`9.51`** | **`29.95`** | `4.29%` | `-4.29%` | **`253.22`** | **`True` (`3.76x` Sharpe, `+$15/d`)** |
| **Regime C (`Val -> Holdout`) — Two-Stage Equal-Weight** | `9` | `+$3.03` | **`10.62`** | **`56.95`** | **`0.76%`** | **`-0.76%`** | **`362.66`** | **`True`** |

> **Why Inverse-Volatility Fails on Binary Prediction Markets:** In Regime A (`-$0.71/day` post-VM) and Regime B (`-$2.16/day` post-VM), naive `1/sigma` weighting allocates `>24%` weight to sparse or near-`95c` tiny-variance series (`HYP_005_NEGRISK_SUM_EXCESS_NO`) while starving high-information-gain reversion strategies (`3.8%` to `HYP_012`, `0.9%` to `HYP_009`). Uncertainty-Penalized Kelly (`UPK QP`) fixes this by weighting $\mu_{\text{LCB}} / \sigma^2$ rather than $1 / \sigma$.

### 4.4 Hidden Shared-Factor Downside-Tail Correlation & Chronological Cash-Locked Tape Replays

1. **Empirical Proof of Hidden Crash Correlation (`hidden_tail_correlation_warning == True`):**
   - Strategies that appear uncorrelated or negatively correlated unconditionally exhibit **large correlation jumps on joint 15th-percentile downside days** because elections, macro prints, and crypto volatility bursts cluster on shared calendar dates:
     * `P1_BOUNDARY_TREND_EXHAUSTION__PRE_EXIT` vs `P1_SHORT_OVERREACTION_REVERSION__PRE_EXIT` (`40d` OOS): unconditional $\rho = -0.164 \to$ crash-tail $\rho_{\text{tail}} = +0.259$ (**`+0.423` jump**);
     * `HYP_009_NEW_MKT_IGNORANCE_ANCHOR` vs `HYP_007_AUGMENTED_CONTENDER_NO` (`40d` OOS): $\rho = +0.321 \to \rho_{\text{tail}} = +0.603$ (**`+0.282` jump**);
     * During the `5.67`-day Sealed Holdout burst, conditional tail correlations across `P1_SHORT_OVERREACTION`, `P4_CALIBRATED_LOGISTIC`, `P3_LIQUIDITY_SHOCK_SNAPBACK`, and `HYP_012` spike from **`[-0.06, +0.16]` unconditionally to `[+0.71, +0.99]` in joint drawdowns**!
2. **Chronological Cash-Locked, `5`-Share Quantized, `15%`-Event-Capped Tape Replays (`_replay_combined_trade_tape_on_tier`):**
   - Replaying the exact chronological OOS trade timestamps with real cash lockup queues, `5`-share / `$1.00` minimum lots, and `15%` per-event concentration caps reveals the sharp divergence between frictionless daily-return Sharpe and **lockup-constrained small-cash execution**:

| OOS Tape Replay Regime | Account Tier | Executed Trades | Min-Lot Skips | Cash-Lock Skips | Util `%` | Pre-VM PnL | **Post-VM `$/day`** | Clears VM Hurdle? | MaxDD `%` |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Regime A (`37.71d` Post-Train OOS)** | **`$48.81` (Tier 1)** | `106` | `8` | **`488`** | `99.2%` | `+$15.56` | **`-$0.41/day`** | **`False` (`FAIL`)** | **`45.65%`** |
| **Regime A (`37.71d` Post-Train OOS)** | **`$500.00` (Tier 2)** | `145` | `0` | `463` | `82.0%` | `+$74.37` | **`+$1.15/day`** | **`True` (`PASS`)** | `31.69%` |
| **Regime A (`37.71d` Post-Train OOS)** | **`$5,000` (Tier 3)** | `479` | `0` | `131` | `57.6%` | `+$1,050.29` | **`+$27.03/day`** | **`True` (`PASS`)** | `20.41%` |
| **Regime B (`5.67d` Naive `0..75%->Holdout`)** | **`$500.00` (Tier 2)** | `102` | `0` | `203` | `68.8%` | `-$28.71` | **`-$5.89/day`** | `False` (ML bias + lockup) | `19.10%` |
| **Regime C (`5.67d` Two-Stage `Val->Holdout`)** | **`$48.81` (Tier 1)** | `32` | **`24`** | **`112`** | `51.4%` | `-$9.02` | **`-$2.41/day`** | **`False` (`FAIL`)** | **`45.99%`** |
| **Regime C (`5.67d` Two-Stage `Val->Holdout`)** | **`$500.00` (Tier 2)** | `77` | `0` | `97` | `56.8%` | **`+$97.30`** | **`+$16.35/day`** | **`True` (`PASS`)** | `33.86%` |
| **Regime C (`5.67d` Two-Stage `Val->Holdout`)** | **`$5,000` (Tier 3)** | **`175`** | `0` | **`0`** | `30.7%` | **`+$1,680.58`** | **`+$295.80/day`** | **`True` (`PASS`)** | **`5.77%`** |

---

## 5. Actionable Governance & Capital-Scale Roadmap for Dominus

1. **Immediate Rule at Current Seed Cash (`$48.81` Liquid `pUSD`, `D-001` / `D-002`):**
   - **Keep `100%` of live `$48.81` seed cash quarantined in `DOMINUS RISKLESS` (`BOND1`, `D1`, `CAL1`, `COND1`, `NR_M1`).** Both parametric Monte Carlo (`-$0.37/day` post-VM, `72.99%` min-lot skip) and chronological OOS tape replays (`-$0.41/day` to `-$2.41/day` post-VM, `45.7%–46.0%` MaxDD, `82%–90%` arrival starvation from locked cash) prove that `$48.81` cannot absorb `5`-share lot quantization + multi-hour directional lockups while paying `$0.8223/day` VM overhead.
   - **Never round `UPK < 5`-share fractional Kelly clips up to `5` shares** (`allow_min_lot_round_up = False` hard invariant; rounding up inflates `$29.29` floor-breach probability **`49x`** from `0.40%` to `19.60%`).
2. **Forward Shadow & Milestone `$500` Activation Protocol (`Tier 2`):**
   - Accumulate `>= 50` live forward shadow trades in `shadow_research.sqlite3` across the Two-Stage Validated structural core (`P3_LIQUIDITY_SHOCK_SNAPBACK__HOLD`, `P1_SHORT_OVERREACTION_REVERSION__HOLD`/`__PRE_EXIT`, `HYP_012_ASYM_UP_SPIKE_FADE`, `HYP_009_NEW_MKT_IGNORANCE_ANCHOR`, `HYP_007_AUGMENTED_CONTENDER_NO`).
   - Require **Two-Stage Out-of-Sample Allocation (`Train -> Val -> Live Canary`)** so Stage-1 ML models never self-certify portfolio weights on their own training window, cap fractional Kelly at **`0.25x` UPK**, enforce `<= 15%` reconciled-NAV cluster caps (`D-007`), and apply asymmetric downside-tail covariance penalties (`tail_corr_jump` guard).
3. **Scale Ceiling (`$1,500–$5,000` Active Directional Book, `Tier 3`):**
   - Enforce marginal-zero L2 depth clip caps $Q_{\text{cap}}^*$ (`$31` weather, `$80` crypto, `$194` politics, `$450` sports); above `~$3,200–$5,000` total NAV (`$1,452` steady-state locked capacity), route excess capital into `Stage G` regulated `CA-ON`-compliant cross-venue riskless arbitrage rather than walking thin CLOB depth.

### Exact Reproducible Verification Commands

```powershell
# 1. Regenerate full empirical JSON (338 live L2 books + 1,394 SQLite contracts + 51 OOS strategies)
& "C:\Users\Anton\source\repos\Dominus\.venv\Scripts\python.exe" scripts\directional_alpha\run_portfolio_and_payoff_analysis.py

# 2. Run 14-test unit & Zero-Trust PermissionGate verification on BOTH interpreters
& "C:\Users\Anton\source\repos\Dominus\.venv\Scripts\python.exe" -m unittest discover -s tests -p "test_directional_alpha_prob_portfolio.py" -v
& "C:\Program Files\LibreOffice\program\python.exe" -m unittest discover -s tests -p "test_directional_alpha_prob_portfolio.py" -v
```
