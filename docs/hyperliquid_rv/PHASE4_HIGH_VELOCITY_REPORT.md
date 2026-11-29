# Hyperliquid Relative-Value — Phase 4 High-Velocity 3-Sleeve Profit Engine Report

**Report Date:** `2026-11-22T19:25:32.594075+00:00`  
**Data Store:** `C:\Users\Anton\source\repos\Dominus\data\hyperliquid_rv\phase4_high_velocity\pit_store.sqlite`  
**Locked Criteria Hash (`PreHoldoutCriteria`):** `3aa9e603555b1345dd8c5a73e2c202df47175b1cb14ae17aafeb1a384ac7f78e` (ZERO relaxation)  

## 1. Executive Summary & Overall Verdict

- **Holdout Passed (`1h`):** `True`
- **Retained Sleeves (`1h`):** `['p4_cascade_liquid_basket']`
- **Portfolio Hansen SPA p-value:** `0.0973` | **Holdout CPCV PBO:** `0.0667`
- **Updated Classification:** **`Validated for extended shadow/testnet operation`**

## 2. Single-Shot Sealed Holdout Tournament (`1h`, 61 Coins, 4,377 Bars, `36.0d` Holdout)

| Sleeve / Baseline ID | Train ($) | Val ($) | Holdout ($) | 1.5x ($) | 90/10 FB ($) | 75/25 FB ($) | Trades | Win% | Sharpe | DSR | Raw p | SPA p | Status |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `p4_cascade_liquid_basket` | +177.38 | +104.37 | +274.54 | +269.84 | +236.36 | +229.14 | 23 | 69.6% | +7.16 | 0.856 | 0.0075 | 0.0465 | RETAINED |
| `p4_premium_flow_momentum` | +93.87 | -34.00 | -46.18 | -64.48 | -175.23 | -193.14 | 92 | 51.1% | -0.53 | 0.072 | 0.6085 | 1.0000 | REJECTED (holdout_net(-46.18) <= 0.00; incremental_vs_baseline(-46.18 <= 34.95)) |
| `p4_prem_aligned_breakout` | -321.12 | -133.53 | -56.42 | -59.93 | -83.25 | -87.89 | 18 | 55.6% | -1.71 | 0.036 | 0.7207 | 1.0000 | REJECTED (holdout_net(-56.42) <= 0.00; incremental_vs_baseline(-56.42 <= 34.95)) |
| `p4_super_velocity_engine` | -49.86 | -63.17 | +171.93 | +145.43 | -22.12 | -51.90 | 133 | 54.9% | +1.59 | 0.205 | 0.2843 | 0.2591 | REJECTED (dsr(0.205) < 0.750; bh_fdr_failed(p=0.2843)) |
| `baseline_gatev_ssd` | -88.13 | -8.20 | +34.95 | +31.99 | +18.76 | +15.72 | 19 | 78.9% | +3.08 | 0.466 | 0.1696 | 1.0000 | REJECTED (baseline_benchmark) |
| `baseline_static_spread` | -105.92 | -0.78 | +26.48 | +23.52 | +10.56 | +7.50 | 19 | 78.9% | +2.30 | 0.370 | 0.2494 | 1.0000 | REJECTED (baseline_benchmark) |
| `baseline_naive_momentum` | -28.32 | -11.80 | -38.04 | -43.80 | -68.55 | -73.13 | 37 | 29.7% | -4.62 | 0.004 | 0.9152 | 1.0000 | REJECTED (baseline_benchmark) |
| `baseline_buy_hold_pair` | -18.94 | -16.47 | +10.44 | +10.31 | +10.15 | +10.07 | 1 | 100.0% | +0.72 | 0.204 | 0.4065 | 1.0000 | REJECTED (baseline_benchmark) |

## 3. Holdout Return Correlation Matrix (4 Phase 4 Sleeves)

| Sleeve | `cascade_liquid` | `prem_aligned_b` | `premium_flow_m` | `super_velocity` |
|---|---:|---:|---:|---:|
| `p4_cascade_liquid_basket` | +1.00 | -0.20 | -0.04 | +0.26 |
| `p4_prem_aligned_breakout` | -0.20 | +1.00 | +0.37 | +0.54 |
| `p4_premium_flow_momentum` | -0.04 | +0.37 | +1.00 | +0.91 |
| `p4_super_velocity_engine` | +0.26 | +0.54 | +0.91 | +1.00 |

## 4. Full 182.3-Day Realistic `75% Alo / 25% Ioc` Compounding (`p4_super_velocity_engine`)

| Slot Size (% Eq) | Avg Gross Lev | Daily ROI | Monthly ROI | Hist Max DD | 90d Med ROI | 90d P10..P90 | MC P95 DD | P(>=50% Ruin) |
|---:|---:|---:|---:|---:|---:|---|---:|---:|
| 25% | 0.88x | -0.192%/d | -5.6%/mo | 34.3% | -16.1% | [-28.3%, -2.6%] | 34.2% | 0.0% |
| 40% | 1.40x | -0.317%/d | -9.1%/mo | 49.7% | -24.5% | [-40.3%, -3.9%] | 48.0% | 1.6% |
| 55% | 1.93x | -0.450%/d | -12.7%/mo | 62.0% | -34.0% | [-52.6%, -7.2%] | 61.1% | 18.6% |
| 75% | 2.62x | -0.640%/d | -17.5%/mo | 74.2% | -44.6% | [-65.1%, -13.8%] | 72.9% | 48.0% |
| 100% | 3.50x | -0.895%/d | -23.6%/mo | 84.6% | -57.0% | [-77.7%, -25.2%] | 83.8% | 72.2% |

## 4. Full 182.3-Day Realistic `90% Alo / 10% Ioc` Compounding (`p4_super_velocity_engine`)

| Slot Size (% Eq) | Avg Gross Lev | Daily ROI | Monthly ROI | Hist Max DD | 90d Med ROI | 90d P10..P90 | MC P95 DD | P(>=50% Ruin) |
|---:|---:|---:|---:|---:|---:|---|---:|---:|
| 25% | 0.88x | -0.167%/d | -4.9%/mo | 31.7% | -14.1% | [-26.7%, -0.4%] | 32.9% | 0.0% |
| 40% | 1.40x | -0.277%/d | -8.0%/mo | 46.5% | -21.6% | [-38.0%, -0.6%] | 46.1% | 0.8% |
| 55% | 1.93x | -0.396%/d | -11.2%/mo | 58.6% | -30.7% | [-50.1%, -2.7%] | 59.2% | 16.0% |
| 75% | 2.62x | -0.565%/d | -15.6%/mo | 71.1% | -40.8% | [-62.6%, -7.9%] | 71.1% | 41.0% |
| 100% | 3.50x | -0.797%/d | -21.3%/mo | 82.1% | -53.0% | [-75.4%, -18.3%] | 82.4% | 65.4% |

## 4. Full 182.3-Day `100% Alo` Maker Compounding (`p4_super_velocity_engine`)

| Slot Size (% Eq) | Avg Gross Lev | Daily ROI | Monthly ROI | Hist Max DD | 90d Med ROI | 90d P10..P90 | MC P95 DD | P(>=50% Ruin) |
|---:|---:|---:|---:|---:|---:|---|---:|---:|
| 25% | 0.88x | -0.150%/d | -4.4%/mo | 29.9% | -12.8% | [-25.5%, +1.0%] | 31.9% | 0.0% |
| 40% | 1.40x | -0.251%/d | -7.3%/mo | 44.3% | -19.7% | [-36.6%, +1.6%] | 44.9% | 0.8% |
| 55% | 1.93x | -0.359%/d | -10.2%/mo | 56.2% | -28.3% | [-48.4%, +0.4%] | 57.9% | 12.8% |
| 75% | 2.62x | -0.516%/d | -14.4%/mo | 68.8% | -38.0% | [-60.8%, -3.8%] | 69.9% | 37.2% |
| 100% | 3.50x | -0.731%/d | -19.8%/mo | 80.2% | -50.2% | [-73.8%, -13.5%] | 81.4% | 61.2% |