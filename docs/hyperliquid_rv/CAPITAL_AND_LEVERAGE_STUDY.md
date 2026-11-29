# Hyperliquid Relative-Value Capital, Leverage & Compounding Study (`F-10`)

## 1. Governance, Honesty & Dual-Track Disclosure (`R4`, `R7`, `AC3`)

- **Operating Mode:** Research & Testnet/Shadow Verification (`live_trading_enabled: false`, zero real-money execution).
- **No Promise of Exponential Profits:** Compounding scenarios below are strictly bounded mathematical sensitivity projections conditioned on achieving verified positive net expectancy above Hyperliquid Tier-0 fees, hourly funding, and L2 slippage. **Zero retained sleeves passed M2 holdout gates** (`holdout_passed = False`), so live compounding is **NOT** empirically supported today.
- **Anti-Martingale & Ruin Discipline:** Martingale sizing, uncontrolled averaging down on diverging spreads, and post-loss leverage escalation are strictly prohibited and enforced both in `sizing.py` (`verify_no_martingale = True`) and `risk_manager.py`.

---

## 2. Track A — Unvarnished Empirical M2 Tournament Reality

- **Source:** `C:\Users\Anton\source\repos\Dominus\data\hyperliquid_rv\tournament_results.json` (`35` coins, `4,321` 1h bars, `54` WFO folds, locked pre-holdout hash `3aa9e603555b1345dd8c5a73e2c202df47175b1cb14ae17aafeb1a384ac7f78e`).
- **Global Holdout Verdict:** `holdout_passed = False` | **Retained Sleeves:** `0` (`[]`).
- **Overfitting & Multiple-Testing Diagnostics:** Hansen SPA `p = 0.9526184538653366` | CPCV PBO = `0.8666666666666667`.
- **13-RV-Sleeve Equal-Weight Holdout Pool:** `-$582.77` across `1217` trades (`-4.79 bps/trade` on `$1,000` gross notional).
- **Top Holdout Single Sleeve (`sleeve_3_adaptive_zscore_mr`):** Holdout `$100.22` (`+11.65 bps/trade`), but Train `-$336.79`, WFO Sum `-$573.93`, Full-Sample Net `-$115.52` (`spike_overfit = True`, `DSR = 0.135 < 0.75`).

### Track A Empirical Resampled 90-Day Outcomes Across `$250` to `$5,000`

| Empirical Pool | Start Capital | Median Terminal ($) | P05 Terminal ($) | P95 Max DD | Min-Notional Skip % | Ruin Prob |
|---|---:|---:|---:|---:|---:|---:|
| 13-RV-Sleeve Pool (Holdout `-4.79 bps/tr`) | $250 | $133.26 | $133.05 | 49.15% | 23.19% | 0.00% |
| 13-RV-Sleeve Pool (Holdout `-4.79 bps/tr`) | $1,000 | $471.01 | $429.77 | 57.54% | 0.00% | 84.67% |
| 13-RV-Sleeve Pool (Holdout `-4.79 bps/tr`) | $5,000 | $2,355.03 | $2,148.84 | 57.54% | 0.00% | 84.67% |
| `sleeve_3` Full-Sample (`-2.65 bps/tr`, `spike_overfit=True`) | $250 | $191.69 | $178.13 | 30.47% | 0.00% | 0.00% |
| `sleeve_3` Full-Sample (`-2.65 bps/tr`, `spike_overfit=True`) | $1,000 | $766.77 | $712.50 | 30.47% | 0.00% | 0.00% |
| `sleeve_3` Full-Sample (`-2.65 bps/tr`, `spike_overfit=True`) | $5,000 | $3,833.86 | $3,562.52 | 30.47% | 0.00% | 0.00% |
| `sleeve_3` Holdout-Only (`+11.65 bps/tr`, UNVALIDATED) | $250 | $279.22 | $247.21 | 11.10% | 0.00% | 0.00% |
| `sleeve_3` Holdout-Only (`+11.65 bps/tr`, UNVALIDATED) | $1,000 | $1,116.87 | $988.83 | 11.10% | 0.00% | 0.00% |
| `sleeve_3` Holdout-Only (`+11.65 bps/tr`, UNVALIDATED) | $5,000 | $5,584.33 | $4,944.14 | 11.10% | 0.00% | 0.00% |
| `baseline_gatev_ssd` Holdout (`+16.63 bps/tr`, 19 tr) | $250 | $266.60 | $254.62 | 2.86% | 0.00% | 0.00% |
| `baseline_gatev_ssd` Holdout (`+16.63 bps/tr`, 19 tr) | $1,000 | $1,066.40 | $1,018.50 | 2.86% | 0.00% | 0.00% |
| `baseline_gatev_ssd` Holdout (`+16.63 bps/tr`, 19 tr) | $5,000 | $5,332.00 | $5,092.49 | 2.86% | 0.00% | 0.00% |

**Track A Conclusion:** Deploying capital onto the unretained M2 pool causes monotonic capital erosion (`13-sleeve pool`) or unvalidated variance risk (`sleeve_3` failed train/WFO/DSR). Capital allocation MUST remain gated to testnet/shadow until a refined sleeve clears all locked pre-holdout gates.

---

## 3. Break-Even Edge & Hyperliquid Tier-0 Fee Accounting

Explicit distinction between **per-leg notional** and **gross pair L1 notional** (`2 legs * $500 = $1,000`):

| Execution Mode | Per-Leg RT Fee (bps) | Gross Pair L1 RT Fee (bps) | L2 Slippage (bps) | 12h Funding Drag (bps) | Half-Kelly Var Drag (bps) | Total Break-Even Edge (bps) |
|---|---:|---:|---:|---:|---:|---:|
| `alo_maker_2leg` | 6.00 | 3.00 | 0.20 | 0.00 | 0.15 | **3.35** |
| `mixed_alo_ioc_2leg` | 12.00 | 6.00 | 1.00 | 0.00 | 0.15 | **7.15** |
| `ioc_taker_2leg` | 18.00 | 9.00 | 2.50 | 0.00 | 0.15 | **11.65** |

---

## 4. Minimum Viable Starting Capital Analysis (`$250` to `$5,000`)

- **Exchange Hard Floor (`$10.00` min notional per leg):** A 2-leg pair requires `$20.00` gross notional; a 3-leg basket requires `$30.00`; a 6-leg basket requires `$60.00`. Integer-lot coins (`XRP`, `szDecimals=0`) and coarse ticks add rounding quantization overhead.
- **Theoretical Minimum Viable Capital (`2` legs, `2` concurrent pairs, `2.0x` buffer):** `$40.00` at `2.0x` leverage | `$80.00` at `1.0x` leverage.
- **6-Leg Basket Minimum (`1` pair at `1.0x`, `2.0x` buffer + cushion):** `$150.00` (note: at `$250.00` equity with `20%` pair cap = `$50.00` gross = `$8.33/leg < $10.00`, 6-leg baskets are **rejected** by `sizing.py`).
- **Empirical Bare Minimum (Single 2-Leg Pair):** **`$250.00`** (`$250`), subject to `$10/leg` lockups if drawdown pushes equity below active sizing thresholds.
- **Recommended Practical Minimum (Diversified 2–3 Pairs + Drawdown Cushion):** **`$500.00`** (`$500`–`$1,000`).

---

## 5. Track B — Conditional Sensitivity Scenarios (`Conservative`, `Base`, `Aggressive`)

Seeded Monte Carlo (`horizon = 90 days`, `n_paths = 150`, `seed = 42`) conditioned on achieving net positive edge above Tier-0 `Alo` fees (`3.0 bps` gross pair / `6.0 bps` per-leg), with anti-martingale drawdown throttling, `$10/leg` skips, simultaneous leg-loss jumps, and `2/3 MM` pre-convergence liquidation (`MMF = 2.5%` cross mode):

### Scenario Assumptions

*Note: `Non-Jump Conditional Edge` is the expected per-trade return conditional on non-jump draws; unconditional expected return also deducts tail-jump losses (`Jump Prob * Jump Sigma Mult`).*

| Scenario | Target Leverage | Kelly Fraction | Max Concurrent Pairs | Non-Jump Conditional Edge (bps/tr) | Trade Vol (bps) | Trades / Day | Jump Prob / Trade |
|---|---:|---:|---:|---:|---:|---:|---:|
| **Conservative** | 1.0x | 0.15 | 2 | 8.0 | 40.0 | 1.5 | 2.5% |
| **Base** | 2.0x | 0.25 | 3 | 11.5 | 55.0 | 2.5 | 3.5% |
| **Aggressive** | 4.0x | 0.50 | 4 | 14.0 | 75.0 | 3.5 | 5.5% |

### Numerical Projections & Drawdown / Ruin Distributions (`$250` to `$5,000`)

| Scenario | Start Capital | Median Terminal ($) | P05 Terminal ($) | P95 Terminal ($) | Median Max DD | P95 Max DD | CVaR95 DD | Min-Notional Skip % | Ruin Prob | Liq Rate |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| **Conservative** | $250 | $262.05 | $241.49 | $283.32 | 4.01% | 7.33% | 7.95% | 0.00% | 0.00% | 0.00% |
| **Conservative** | $500 | $524.09 | $482.99 | $566.65 | 4.01% | 7.33% | 7.95% | 0.00% | 0.00% | 0.00% |
| **Conservative** | $1,000 | $1,048.18 | $965.98 | $1,133.30 | 4.01% | 7.33% | 7.95% | 0.00% | 0.00% | 0.00% |
| **Conservative** | $2,000 | $2,096.36 | $1,931.96 | $2,266.59 | 4.01% | 7.33% | 7.95% | 0.00% | 0.00% | 0.00% |
| **Conservative** | $3,500 | $3,668.64 | $3,380.93 | $3,966.54 | 4.01% | 7.33% | 7.95% | 0.00% | 0.00% | 0.00% |
| **Conservative** | $5,000 | $5,240.91 | $4,829.90 | $5,666.48 | 4.01% | 7.33% | 7.95% | 0.00% | 0.00% | 0.00% |
| **Base** | $250 | $277.58 | $214.09 | $368.52 | 15.31% | 23.39% | 25.43% | 0.00% | 0.00% | 0.00% |
| **Base** | $500 | $555.16 | $428.18 | $737.04 | 15.31% | 23.39% | 25.43% | 0.00% | 0.00% | 0.00% |
| **Base** | $1,000 | $1,110.31 | $856.36 | $1,474.08 | 15.31% | 23.39% | 25.43% | 0.00% | 0.00% | 0.00% |
| **Base** | $2,000 | $2,220.62 | $1,712.72 | $2,948.16 | 15.31% | 23.39% | 25.43% | 0.00% | 0.00% | 0.00% |
| **Base** | $3,500 | $3,886.09 | $2,997.27 | $5,159.29 | 15.31% | 23.39% | 25.43% | 0.00% | 0.00% | 0.00% |
| **Base** | $5,000 | $5,551.55 | $4,281.81 | $7,370.41 | 15.31% | 23.39% | 25.43% | 0.00% | 0.00% | 0.00% |
| **Aggressive** | $250 | $173.32 | $141.61 | $240.53 | 38.85% | 48.70% | 49.97% | 0.00% | 0.67% | 0.00% |
| **Aggressive** | $500 | $346.65 | $283.21 | $481.06 | 38.85% | 48.70% | 49.97% | 0.00% | 0.67% | 0.00% |
| **Aggressive** | $1,000 | $693.29 | $566.43 | $962.12 | 38.85% | 48.70% | 49.97% | 0.00% | 0.67% | 0.00% |
| **Aggressive** | $2,000 | $1,386.58 | $1,132.85 | $1,924.23 | 38.85% | 48.70% | 49.97% | 0.00% | 0.67% | 0.00% |
| **Aggressive** | $3,500 | $2,426.52 | $1,982.50 | $3,367.41 | 38.85% | 48.70% | 49.97% | 0.00% | 0.67% | 0.00% |
| **Aggressive** | $5,000 | $3,466.45 | $2,832.14 | $4,810.58 | 38.85% | 48.70% | 49.97% | 0.00% | 0.67% | 0.00% |

---

## 6. Simultaneous Leg-Loss, Spread Divergence (`4x`) & `2/3 MM` Pre-Convergence Liquidation Stress

Under simultaneous leg-loss shocks and `4.0x` spread divergence across leverage grid `(1.0x, 2.0x, 5.0x, 10.0x)` (cross-margin `2/3 MM` backstop seizure):

- **Ruin Probability at Max Leverage (`10.0x`):** **`100.00%`** (high leverage suffers catastrophic pre-convergence cross-collateral seizure).
- **Worst-Case P95 Max Drawdown Across Stress Grid:** **`100.00%`**.
- **Cross vs. Isolated Containment:** High-risk / `onlyIsolated` coins (`XTEN`, `maxLeverage=3`, `MMF=16.67%`) MUST remain isolated (`margin_mode='isolated'`) so a `2/3 MM` liquidation cannot seize cross-margin collateral.

| Stress Leverage | Start Capital | Median Terminal ($) | P95 Max DD | Min-Notional Skip % | Ruin Prob | Liquidation Rate |
|---:|---:|---:|---:|---:|---:|---:|
| 1.0x | $250 | $132.61 | 52.81% | 29.50% | 0.00% | 0.00% |
| 1.0x | $1,000 | $451.43 | 62.69% | 0.00% | 84.67% | 0.00% |
| 1.0x | $5,000 | $2,257.17 | 62.69% | 0.00% | 84.67% | 0.00% |
| 2.0x | $250 | $66.39 | 77.24% | 9.98% | 100.00% | 0.00% |
| 2.0x | $1,000 | $247.88 | 82.99% | 0.00% | 100.00% | 0.00% |
| 2.0x | $5,000 | $1,239.38 | 82.99% | 0.00% | 100.00% | 0.00% |
| 5.0x | $250 | $25.70 | 100.00% | 39.42% | 100.00% | 14.67% |
| 5.0x | $1,000 | $29.21 | 100.00% | 4.07% | 100.00% | 14.67% |
| 5.0x | $5,000 | $146.05 | 100.00% | 0.00% | 100.00% | 14.67% |
| 10.0x | $250 | $0.00 | 100.00% | 55.84% | 100.00% | 54.00% |
| 10.0x | $1,000 | $0.00 | 100.00% | 34.48% | 100.00% | 54.00% |
| 10.0x | $5,000 | $0.00 | 100.00% | 13.50% | 100.00% | 54.00% |

---

## 7. Optimal Operating Envelope & Anti-Martingale Verification

- **Anti-Martingale Invariant Check (`verify_no_martingale` on `$5,000 -> $250` drawdown ladder):** **`True`**.
- **Recommended Small-Account Envelope (`$250`–`$5,000`):**
  - `$250`–`$499`: `<= 1.0x–1.5x` effective leverage, `1–2` concurrent 2-leg pairs max (multi-leg baskets blocked below `$10/leg`).
  - `$500`–`$1,999`: `<= 1.5x–2.0x` leverage (`0.25x` Fractional Kelly), `2–3` concurrent pairs, `<= 50%` per-asset cap, `>= 3.0x MM` buffer.
  - `$2,000`–`$5,000`: `<= 2.0x` leverage (`Base` sensitivity regime), `3–5` concurrent pairs with correlation-adjusted scaling (`correlation_adjusted_scale`) and strict `RiskManager` circuit breakers.
