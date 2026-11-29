# F-04: Gemini Research Audit & Primary Literature Baseline

**Target URL:** `https://share.gemini.google/k6BAZeTMLEEu`  
**Audit Status:** **INACCESSIBLE (Auth-Walled / Unretrieved)**  
**Audit Date (UTC):** `2026-11-19`  
**Integrity Standard:** Zero fabricated contents, zero invented citations, and zero unverified claims attributed to the unretrieved URL.

---

## 1. Executive Disclosure & Operator Export Request

During Milestone M2-A (`F-04`), automated retrieval was attempted for the operator-provided Gemini share link `https://share.gemini.google/k6BAZeTMLEEu`. Both raw HTTP probing and headless browser DOM inspection confirmed that the shared page is **auth-walled behind a Google Sign-In shell** and does not expose any conversation body to unauthenticated clients.

- **Zero Fabricated Content:** No hypotheses, parameters, quotes, or quantitative claims have been invented or extrapolated from `https://share.gemini.google/k6BAZeTMLEEu`.
- **Operator Export Request:** If specific proprietary ideas or parameter notes from that Gemini thread are intended to be audited or benchmarked against the M2 tournament sleeves, please export the conversation as a `.md`, `.txt`, or `.pdf` file (or provide a publicly readable unauthenticated mirror) into the repository documentation or task prompt.

---

## 2. Factual Inaccessibility Audit Log

All probes below were executed directly and independently verified on `2026-11-19 UTC`:

| Probe Method | Command / Tool | Observed Result |
| :--- | :--- | :--- |
| **Direct HTTP (`urllib`)** | `GET https://share.gemini.google/k6BAZeTMLEEu` | `HTTP 301` redirect to `https://gemini.google.com/share/17e3600bf01f?social_preview=true&skid=454ab9f4-3265-43ab-866b-92b945db04dc`; final `HTTP 200` shell (`961,827` bytes, `text/html`), `<title>Gemini - direct access to Google AI</title>`, `AF_BLOCKS_COUNT: 0`, `"Sign in"` (`3` occurrences), `"accounts.google.com"` (`1`), `"unavailable"` (`7`), `"permission"` (`4`). |
| **Headless Browser (`msedge.exe`)** | `msedge.exe --headless --disable-gpu --dump-dom --virtual-time-budget=12000` | `DOM_LEN: 1,267,278` bytes; **`VISIBLE_LINES_COUNT: 4`** (`Gemini - direct access to Google AI`, `Sign in`, `Sign in`, `Google apps`). Zero conversation payload rendered. |
| **Web Search & Repo Scan** | Web query + workspace scan across `650` files in `C:\Users\Anton\source\repos\Dominus` | `0` indexed conversation hits externally; `0` matches inside the local repository. |

---

## 3. Hyperliquid Microstructure & Fee Baseline vs. Frictionless Academic Assumptions

Classic academic pairs-trading papers frequently evaluate zero-fee, frictionless US equity closes (or assume maker rebates and 8-hour/daily settlement cycles). Applying those assumptions naively to Hyperliquid perpetuals systematically overstates net Sharpe and induces destructive fee churn. Every M2–M4 engine in `src/hyperliquid_rv/` is calibrated to verified Hyperliquid Tier 0 rules:

### 3.1 Fee Structure & Minimum Round-Trip Edge Hurdle
- **Perpetual Tier 0 Fees (`ExchangeSpecsRegistry` / `FeeSchedule`):**
  - Maker (`Alo`, post-only): **`1.5 bps` (`0.00015`) fee** (strictly a *cost*, NOT a rebate).
  - Taker (`Ioc` / `Gtc` marketable): **`4.5 bps` (`0.00045`) fee**.
- **Spot Tier 0 Fees:** `4.0 bps` maker / `7.0 bps` taker.
- **2-Leg Perpetual Round-Trip Cost (`round_trip_bps`):**
  - **All-Maker (`4` maker fills — entry + exit):** **`6.0 bps`** in pure exchange fees.
  - **Mixed (`2` maker + `2` taker fills):** **`12.0 bps`** in pure exchange fees.
  - **All-Taker (`4` taker fills — emergency/IOC entry + exit):** **`18.0 bps`** in pure exchange fees.
  - Including L2 top-of-book bid-ask spread and market impact (`~2–10 bps` across liquid majors, up to `16+ bps` BBO spread on thinner alts like `INIT`/`SKY`), any mean-reversion trade with gross expected reversion `< 8–20 bps` has negative expected value.

### 3.2 Hourly (`1h`) Funding Carry Dominance on Multi-Day Holds
- **Hyperliquid Funding Mechanics:** Funding settles **every `1h`** (at `1/8` of the 8-hour formula $F_{8h} = P_{\text{avg}} + \operatorname{clamp}(0.0001 - P_{\text{avg}}, -0.0005, +0.0005)$ against oracle price, `$20k` impact notional on `BTC`/`ETH` and `$6k` on altcoins, capped at `4%/hr`). Baseline neutral interest is `0.00125%/hr` (`0.125 bps/hr`).
- **Carry Dominance Example:** A net funding bleed of `1.0 bps/hr` across a long/short perp pair costs **`24.0 bps/day`** (`168.0 bps/week`), completely swamping a `15–25 bps` price-convergence edge on multi-day holds. Therefore:
  1. Price convergence and funding carry MUST be accounted separately (`gross_pnl_usd`, `fee_usd`, `funding_usd`, `slippage_usd` in `BacktestTradeRecord`).
  2. Funding-aware RV (`sleeve_8_funding_aware`) must isolate carry and avoid entering adverse-funding positions whose expected hold duration exceeds gross price edge.

### 3.3 Precision, Minimum Notional & `2/3 MM` Backstop Liquidation
- **Order Precision & Size Constraints:** Prices are restricted to `<= 5` significant figures and `<= (6 - szDecimals)` decimals (`8 - szDecimals` for spot); sizes truncate to `szDecimals` (`0` decimals on `XRP` -> integer lots).
- **`$10` Minimum Notional:** Non-reducing orders `< $10.00` per leg are rejected by Hyperliquid (`validate_order`), restricting multi-leg basket feasibility on small accounts (`$250` equity cannot deploy a 6-leg basket at `$7.50/leg`; exact-close `reduceOnly` orders are exempt).
- **Margin & `2/3 MM` Liquidation Asymmetry:** Maintenance margin fraction is `MMF = 1 / (2 * maxLeverage_tier)`. Cross-margin backstop liquidation triggers below **`2/3` of Maintenance Margin (`2/3 MM`)** and seizes **all** shared cross-margin equity and positions if a single leg suffers an unhedged blowout, whereas `onlyIsolated` assets (e.g. `XTEN`) ring-fence losses to the isolated margin allocation.

### 3.4 Testnet vs. Mainnet Liquidity & Impact Asymmetry
- Empirical snapshots confirm stark structural divergence between Hyperliquid environments:
  - **Mainnet:** `179` active core perps (`127 >= $100k/day` volume, `57 >= $1M/day`), tight BTC BBO (`~$5`, `0.25 bps`), deep top-5 L2 books (`~$838k–$1.06M` on `BTC`), and `35` active coins archived in `data/hyperliquid_rv/pit_store.sqlite` (`426,104` candles across `15m`/`1h`/`4h`/`1d` and `151,235` hourly funding rows).
  - **Testnet:** Only `4` perps `>= $100k/day` volume, wide/erratic spreads (`~$28` BTC BBO), and shallow books with synthetic order flow.
- **Operational Rule:** Testnet validates API signing, quantization, cloid idempotency, partial-fill recovery, and margin state machines — **never** alpha profitability or slippage calibration. Profitability research MUST run exclusively on zero-lookahead Mainnet Point-In-Time (PIT) data (`PitStore`).

---

## 4. Primary Literature Quantitative Synthesis

### 4.1 Classical Distance & Cointegration Pairs Trading
- **Gatev, Goetzmann & Rouwenhorst (2006)** (*Review of Financial Studies*): Sum-of-Squared-Deviations (SSD) normalized price distance (`baseline_gatev_ssd`). Demonstrates that naive execution at close suffers one-bar lag decay and non-convergence tail risk when structural breaks occur; serves as a required simple benchmark in the M2 tournament.
- **Vidyamurthy (2004)** (*Pairs Trading: Quantitative Methods and Analysis*): Engle-Granger two-step cointegration ($y_t = \alpha + \beta x_t + \varepsilon_t$) and Johansen reduced-rank VECM for multi-asset common stochastic trends.
- **Ornstein-Uhlenbeck (OU) Half-Life & Optimal Thresholds — Bertram (2010) & Leung & Li (2015):**
  - Continuous-time OU spread dynamics:
    $$dX_t = \theta(\mu - X_t)\,dt + \sigma\,dW_t, \qquad \tau_{1/2} = \frac{\ln 2}{\theta}$$
  - Discrete AR(1) mapping $X_t = a + b X_{t-1} + u_t$ yields $\theta = -\ln(b)/\Delta t$ for $0 < b < 1$ (rejecting non-stationary $b \ge 1$ and separating sub-bar oscillatory $b \le 0$).
  - Bertram (2010) and Leung & Li (2015) derive optimal entry/exit/stop-loss boundaries $(z_{\text{entry}}^*, z_{\text{exit}}^*, z_{\text{stop}}^*)$ maximizing expected return per unit time net of transaction costs $c$. On Hyperliquid, $z_{\text{entry}}$ MUST satisfy $(z_{\text{entry}} - z_{\text{exit}})\sigma_{\text{spread, bps}} > 6.0\text{–}18.0\text{ bps} + \text{slippage}$ to prevent sub-fee churn.

### 4.2 Dynamic Hedge Ratios, Kalman State-Space & PCA Eigenportfolios
- **Montana, Triantafyllopoulos & Tsagaris (2009) & Elliott, van der Hoek & Malcolm (2005):** State-space Kalman filtering for time-varying $(\alpha_t, \beta_t)$ (`KalmanHedgeRatioFilter`). Unregularized state-noise covariance $Q$ and observation variance $R$ explode or collapse during volatility spikes; Joseph-form covariance updates $P_{t|t} = (I - K_t H_t) P_{t|t-1} (I - K_t H_t)^T + K_t R_t K_t^T$ with explicit variance floors/caps (`q_min..q_max`, `min_obs_var..max_obs_var`) preserve positive definiteness and causal adaptation.
- **Avellaneda & Lee (2010)** (*Quantitative Finance*): Statistical arbitrage via PCA eigenportfolios. Asset returns are projected causally onto the top $K$ eigenportfolios trained strictly on `<= t` data; cumulative idiosyncratic residuals are modeled as OU processes and scored via standardized $s$-score ($s_j = (X_{T-1,j} - \hat{\mu}_{\text{eq},j}) / \hat{\sigma}_{\text{eq},j}$).

### 4.3 Crypto Cointegration, Regime Shifts & Perpetual Funding Basis
- **Fil & Kristoufek (2020) & Tadi & Kortvelyesi (2021):** Empirical cryptocurrency pairs trading shows cointegration outperforms SSD net of transaction costs at hourly/sub-daily horizons (`tau_1/2` in hours rather than weeks), but suffers severe correlation-breakdown and jump tail risks during BTC-led market crashes. This directly motivates `regimes.py`:
  - **Hamilton (1989)** causal online forward-only 2–3 state Gaussian HMM (`OnlineGaussianHmmFilter`).
  - **Barndorff-Nielsen & Shephard (2004, 2006) & Huang & Tauchen (2005):** Realized Variance ($RV$), Bipower Variation ($BV$), Tripower Quarticity ($TQ$), and standardized jump test $Z_{J,t}$ to separate continuous diffusion from liquidation-cascade jumps.
  - **Correlation Breakdown & Crash Herding:** Causal Fisher-$z$ decoupling check plus systemic herding + volatility-ratio guard.
- **Ackerer, Hugonnier & Jermann (2024/2025) & Perpetual Basis Literature:** Perpetual futures prices diverge from index prices inside a transaction-cost-widened no-arbitrage band; funding payments convert basis differentials into continuous hourly cashflows, requiring explicit separation of directional/carry overlays from pure price-convergence RV (`sleeve_8_funding_aware`).

### 4.4 Zero-Leakage Validation & Multiple-Testing Controls
Evaluating 9+ candidate sleeves on finite historical panels risks severe selection bias (backtest overfitting). M2 (`F-08`) enforces:
- **White (2000) Reality Check & Hansen (2005) Superior Predictive Ability (SPA):** Stationary block bootstrap comparing all tournament sleeves simultaneously against baseline benchmarks (`baseline_gatev_ssd`, `baseline_buy_hold_pair`).
- **Bailey & López de Prado (2014) Deflated Sharpe Ratio (DSR):** Adjusts observed Sharpe ratio for skewness, excess kurtosis, sample length $T$, and number of independent trials $N_{\text{trials}}$.
- **López de Prado (2018) (*Advances in Financial Machine Learning*):** Purged and Embargoed chronological Train/Validation/Holdout splits, Walk-Forward Optimization (WFO), Combinatorially Purged Cross-Validation (CPCV) and Probability of Backtest Overfitting (PBO), plus Benjamini-Hochberg FDR and Holm-Bonferroni FWER corrections.
- **Pre-Holdout Lock:** Acceptance gates are SHA-256 hashed (`pre_holdout_criteria_hash`) before touching the holdout slice once.

### 4.5 Capital Allocation, Fractional Kelly & Anti-Martingale Controls
- **Thorp (2006) & MacLean, Thorp & Ziemba (2010, 2011):** Full Kelly ($f^* = \mu / \sigma^2$) maximizes asymptotic log-wealth growth but exhibits unacceptable short-term drawdown risk under parameter estimation error and fat-tailed spread blowouts. Half-Kelly (`0.5 f*`) retains `75%` of optimal growth with `25%` of the variance; Quarter-Kelly (`0.25 f*`) or drawdown-constrained fractional Kelly provides robust survival under crypto jump regimes.
- **Prohibited Sizing Behaviors:** Martingale doubling, post-loss leverage escalation, and averaging down into an invalidated/diverging spread without regime/cointegration re-verification are strictly prohibited in `portfolio/sizing.py` and `portfolio/risk_manager.py`.

---

## 5. Literature-to-Architecture Mapping (`F-05`..`F-11`)

| Academic / Empirical Anchor | Core Mathematical / Microstructure Principle | Hyperliquid Calibration | Target Module |
| :--- | :--- | :--- | :--- |
| **Universe & Taxonomy** | Liquidity, listing age, & structural role filtering | Exclude `isDelisted`, `onlyIsolated` (`XTEN`), `<$100k` ADV, wide L2 spreads | `src/hyperliquid_rv/research/universe.py` (`F-05`) |
| **Vidyamurthy / Johansen / Bertram / Leung-Li** | EG 2-step, Johansen $k \ge 2$ VECM, OU $\tau_{1/2} = \ln(2)/\theta$ | Entry hurdle $> 6.0\text{–}18.0\text{ bps}$ + L2 spread/slippage | `src/hyperliquid_rv/research/stats.py` (`F-06`) |
| **Montana / Elliott / Avellaneda-Lee** | Joseph-form Kalman $(\alpha_t,\beta_t)$, causal PCA residuals | Bounded $Q,R$ regularization; strictly causal `<= t` eigenbasis | `src/hyperliquid_rv/research/stats.py` (`F-06`) |
| **Hamilton / BNS (2006) / Fisher-$z$** | Forward-only 2–3 state HMM, $BV/TQ$ jump $Z_{J,t}$, $\Delta \rho$ | Halts on correlation breakdown & crash herding; fee-floored $Z_{\text{entry}}$ | `src/hyperliquid_rv/research/regimes.py` (`F-06`) |
| **Gatev SSD / Ackerer et al.** | 9 RV sleeves + baselines; carry isolated from convergence | Hourly (`1h`) funding isolated in `sleeve_8_funding_aware` | `src/hyperliquid_rv/research/sleeves.py` (`F-07`) |
| **HL Exchange & Margin Physics** | `t -> t+1` fills, L2 depth walk, `szDecimals` / sig-fig rounding | `1.5/4.5 bps` fees, `$10` min notional, `2/3 MM` cross-margin liquidation | `src/hyperliquid_rv/research/backtest_sim.py` (`F-09`) |
| **Hansen SPA / DSR / CPCV-PBO / BH-FDR** | Multiple-testing control, purged+embargoed CV, locked gates | `pre_holdout_criteria_hash` locked prior to single Mainnet PIT holdout | `src/hyperliquid_rv/research/validation.py` (`F-08`) |
| **Thorp / MacLean-Thorp-Ziemba** | Quarter/Half-Kelly, vol-target & correlation haircuts | Anti-martingale, no averaging down, `$10`/leg small-account floor | `src/hyperliquid_rv/portfolio/` (`F-10`, `F-11`) |
