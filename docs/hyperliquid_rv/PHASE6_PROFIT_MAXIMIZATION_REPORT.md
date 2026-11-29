# Hyperliquid Relative-Value — Phase 6 Dual-Alpha Profit-Maximization Tournament Report

**Report Date:** `2026-11-25T00:58:37.565573+00:00`  
**Data Store:** `C:\Users\Anton\source\repos\Dominus\data\hyperliquid_rv\phase3_deep\pit_store.sqlite`  
**Locked Criteria Hash (`PreHoldoutCriteria`):** `3aa9e603555b1345dd8c5a73e2c202df47175b1cb14ae17aafeb1a384ac7f78e` (ZERO relaxation)  

## 1H Sealed Holdout Tournament (61 Coins, 4377 Bars, `36.0d` Sealed Holdout)

- **Holdout Passed:** `True` | **Retained Sleeves:** `['p6_cascade_core']`
- **Hansen SPA p-value:** `0.1072` | **Holdout CPCV PBO:** `0.1333`

| Sleeve / Baseline ID | Train ($) | Val ($) | Holdout ($) | 1.5x ($) | 100% Alo ($) | 90/10 ($) | 75/25 ($) | Trades | Win% | Sharpe | DSR | Raw p | SPA p | Status |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `p6_cascade_core` | +177.38 | +104.37 | +274.54 | +269.84 | +274.54 | +266.39 | +254.16 | 23 | 69.6% | +7.16 | 0.777 | 0.0075 | 0.0465 | RETAINED |
| `p6_short_squeeze_beta_carry` | +299.63 | +181.90 | -50.20 | -58.70 | -50.20 | -58.73 | -71.52 | 48 | 47.9% | -0.87 | 0.033 | 0.6434 | 1.0000 | REJECTED (holdout_net(-50.20) <= 0.00; incremental_vs_baseline(-50.20 <= 34.95)) |
| `p6_short_squeeze_fast` | +327.99 | +402.56 | -278.57 | -290.26 | -278.57 | -291.33 | -310.47 | 63 | 33.3% | -3.64 | 0.004 | 0.9077 | 1.0000 | REJECTED (holdout_net(-278.57) <= 0.00; incremental_vs_baseline(-278.57 <= 34.95)) |
| `p6_dual_alpha_engine` | +477.01 | +286.27 | +224.34 | +211.15 | +224.34 | +207.66 | +182.64 | 71 | 54.9% | +3.39 | 0.304 | 0.1496 | 0.1927 | REJECTED (dsr(0.304) < 0.750; bh_fdr_failed(p=0.1496)) |
| `baseline_gatev_ssd` | -88.13 | -8.20 | +34.95 | +31.99 | +34.95 | +31.51 | +26.35 | 19 | 78.9% | +3.08 | 0.466 | 0.1696 | 1.0000 | REJECTED (baseline_benchmark) |
| `baseline_static_spread` | -105.92 | -0.78 | +26.48 | +23.52 | +26.48 | +23.05 | +17.91 | 19 | 78.9% | +2.30 | 0.370 | 0.2494 | 1.0000 | REJECTED (baseline_benchmark) |
| `baseline_naive_momentum` | -28.32 | -11.80 | -38.04 | -43.80 | -38.04 | -43.84 | -52.54 | 37 | 29.7% | -4.62 | 0.004 | 0.9152 | 1.0000 | REJECTED (baseline_benchmark) |
| `baseline_buy_hold_pair` | -18.94 | -16.47 | +10.44 | +10.31 | +10.44 | +10.35 | +10.23 | 1 | 100.0% | +0.72 | 0.204 | 0.4065 | 1.0000 | REJECTED (baseline_benchmark) |

### 1H Holdout Return Correlation Matrix

| Sleeve | `p6_cascade_core` | `p6_dual_alpha_engine` | `p6_short_squeeze_beta_carry` | `p6_short_squeeze_fast` |
|---|---:|---:|---:|---:|
| `p6_cascade_core` | +1.00 | +0.50 | -0.09 | -0.09 |
| `p6_dual_alpha_engine` | +0.50 | +1.00 | +0.82 | +0.55 |
| `p6_short_squeeze_beta_carry` | -0.09 | +0.82 | +1.00 | +0.70 |
| `p6_short_squeeze_fast` | -0.09 | +0.55 | +0.70 | +1.00 |

### 1H Full-Sample (`182.3d`) `90/10 Alo/Ioc` Compounding — `p6_dual_alpha_engine` (`n=345`, `1.89/d`, `avg_slots=2.46`, `SR=+2.56`, `Fund=$+50.41`)

| Slot Size (% Eq) | Max / Avg Gross Lev | Daily ROI | Monthly ROI | Hist Max DD | 90d Med ROI | 90d P10..P90 | MC P95 DD | P(>=50% Ruin) |
|---:|---|---:|---:|---:|---:|---|---:|---:|
| 50% | 3.0x / 1.23x | +0.241%/d | +7.5%/mo | 20.4% | +25.5% | [-1.4%, +56.7%] | 20.2% | 0.0% |
| 75% | 4.5x / 1.85x | +0.348%/d | +11.0%/mo | 29.5% | +35.7% | [-0.8%, +94.5%] | 30.1% | 0.0% |
| 100% | 6.0x / 2.46x | +0.445%/d | +14.3%/mo | 37.9% | +52.2% | [+3.8%, +137.0%] | 37.2% | 0.0% |
| 125% | 7.5x / 3.08x | +0.534%/d | +17.3%/mo | 45.6% | +61.5% | [-6.9%, +189.6%] | 48.1% | 0.4% |
| 150% | 9.0x / 3.69x | +0.613%/d | +20.1%/mo | 52.5% | +79.1% | [-11.0%, +244.5%] | 54.2% | 2.8% |
| 200% | 12.0x / 4.92x | +0.743%/d | +24.9%/mo | 64.5% | +92.2% | [-12.3%, +367.6%] | 63.0% | 7.2% |

### 1H Full-Sample (`182.3d`) `90/10 Alo/Ioc` Compounding — `p6_short_squeeze_beta_carry` (`n=202`, `1.11/d`, `avg_slots=2.2`, `SR=+1.52`, `Fund=$+40.67`)

| Slot Size (% Eq) | Max / Avg Gross Lev | Daily ROI | Monthly ROI | Hist Max DD | 90d Med ROI | 90d P10..P90 | MC P95 DD | P(>=50% Ruin) |
|---:|---|---:|---:|---:|---:|---|---:|---:|
| 50% | 1.5x / 1.10x | +0.111%/d | +3.4%/mo | 17.5% | +10.7% | [-8.0%, +34.0%] | 20.7% | 0.0% |
| 75% | 2.2x / 1.65x | +0.158%/d | +4.8%/mo | 25.4% | +16.3% | [-11.8%, +52.9%] | 29.7% | 0.0% |
| 100% | 3.0x / 2.20x | +0.199%/d | +6.2%/mo | 32.7% | +22.9% | [-12.0%, +72.0%] | 36.6% | 0.0% |
| 125% | 3.8x / 2.75x | +0.234%/d | +7.3%/mo | 39.5% | +23.6% | [-20.3%, +97.0%] | 44.0% | 1.2% |
| 150% | 4.5x / 3.30x | +0.263%/d | +8.2%/mo | 45.8% | +28.0% | [-25.1%, +112.9%] | 50.3% | 2.0% |
| 200% | 6.0x / 4.40x | +0.303%/d | +9.5%/mo | 56.9% | +27.9% | [-32.5%, +165.4%] | 61.1% | 8.8% |

### 1H Full-Sample (`182.3d`) `90/10 Alo/Ioc` Compounding — `p6_cascade_core` (`n=143`, `0.78/d`, `avg_slots=0.26`, `SR=+2.19`, `Fund=$+9.74`)

| Slot Size (% Eq) | Max / Avg Gross Lev | Daily ROI | Monthly ROI | Hist Max DD | 90d Med ROI | 90d P10..P90 | MC P95 DD | P(>=50% Ruin) |
|---:|---|---:|---:|---:|---:|---|---:|---:|
| 50% | 1.5x / 0.13x | +0.129%/d | +4.0%/mo | 7.7% | +12.0% | [+0.5%, +27.4%] | 12.0% | 0.0% |
| 75% | 2.2x / 0.20x | +0.189%/d | +5.8%/mo | 11.5% | +18.3% | [-2.6%, +44.8%] | 19.2% | 0.0% |
| 100% | 3.0x / 0.26x | +0.244%/d | +7.6%/mo | 15.2% | +26.2% | [+0.7%, +58.9%] | 23.2% | 0.0% |
| 125% | 3.8x / 0.33x | +0.297%/d | +9.3%/mo | 18.9% | +29.3% | [-2.9%, +82.0%] | 28.9% | 0.0% |
| 150% | 4.5x / 0.39x | +0.346%/d | +10.9%/mo | 22.5% | +39.6% | [-3.2%, +98.6%] | 34.1% | 0.0% |
| 200% | 6.0x / 0.52x | +0.433%/d | +13.8%/mo | 29.6% | +50.1% | [-5.1%, +150.3%] | 41.7% | 0.2% |

## 4H Sealed Holdout Tournament (31 Coins, 4301 Bars, `141.3d` Sealed Holdout)

- **Holdout Passed:** `False` | **Retained Sleeves:** `[]`
- **Hansen SPA p-value:** `0.7307` | **Holdout CPCV PBO:** `0.8000`

| Sleeve / Baseline ID | Train ($) | Val ($) | Holdout ($) | 1.5x ($) | 100% Alo ($) | 90/10 ($) | 75/25 ($) | Trades | Win% | Sharpe | DSR | Raw p | SPA p | Status |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `p6_cascade_core` | -308.25 | -48.60 | -90.38 | -94.35 | -90.38 | -99.69 | -113.66 | 21 | 47.6% | -0.81 | 0.057 | 0.7406 | 1.0000 | REJECTED (holdout_net(-90.38) <= 0.00; incremental_vs_baseline(-90.38 <= 44.65)) |
| `p6_short_squeeze_beta_carry` | +535.43 | +78.89 | -40.39 | -59.21 | -40.39 | -66.89 | -106.64 | 106 | 39.6% | -0.27 | 0.111 | 0.6010 | 1.0000 | REJECTED (holdout_net(-40.39) <= 0.00; incremental_vs_baseline(-40.39 <= 44.65)) |
| `p6_short_squeeze_fast` | +302.58 | +80.95 | +54.29 | +29.90 | +54.29 | +17.32 | -38.13 | 135 | 48.9% | +0.33 | 0.199 | 0.4264 | 0.4551 | REJECTED (dsr(0.199) < 0.750; bh_fdr_failed(p=0.4264)) |
| `p6_dual_alpha_engine` | +227.18 | +30.29 | -130.77 | -153.56 | -130.77 | -166.58 | -220.31 | 127 | 40.9% | -0.73 | 0.066 | 0.6883 | 1.0000 | REJECTED (holdout_net(-130.77) <= 0.00; incremental_vs_baseline(-130.77 <= 44.65)) |
| `baseline_gatev_ssd` | -305.71 | -60.82 | -31.01 | -33.02 | -31.01 | -34.28 | -39.17 | 13 | 61.5% | -0.69 | 0.069 | 0.6658 | 1.0000 | REJECTED (baseline_benchmark) |
| `baseline_static_spread` | -301.68 | -62.27 | -68.66 | -70.82 | -68.66 | -71.94 | -76.87 | 14 | 42.9% | -1.46 | 0.024 | 0.8229 | 1.0000 | REJECTED (baseline_benchmark) |
| `baseline_naive_momentum` | -17.10 | -17.13 | +16.08 | +9.25 | +16.08 | +5.70 | -9.86 | 44 | 47.7% | +0.45 | 0.219 | 0.3940 | 1.0000 | REJECTED (baseline_benchmark) |
| `baseline_buy_hold_pair` | +94.42 | -41.70 | +44.65 | +44.50 | +44.65 | +44.51 | +44.30 | 1 | 100.0% | +0.78 | 0.286 | 0.3317 | 1.0000 | REJECTED (baseline_benchmark) |

### 4H Holdout Return Correlation Matrix

| Sleeve | `p6_cascade_core` | `p6_dual_alpha_engine` | `p6_short_squeeze_beta_carry` | `p6_short_squeeze_fast` |
|---|---:|---:|---:|---:|
| `p6_cascade_core` | +1.00 | +0.56 | -0.07 | -0.06 |
| `p6_dual_alpha_engine` | +0.56 | +1.00 | +0.79 | +0.55 |
| `p6_short_squeeze_beta_carry` | -0.07 | +0.79 | +1.00 | +0.71 |
| `p6_short_squeeze_fast` | -0.06 | +0.55 | +0.71 | +1.00 |

### 4H Full-Sample (`716.7d`) `90/10 Alo/Ioc` Compounding — `p6_dual_alpha_engine` (`n=727`, `1.01/d`, `avg_slots=1.88`, `SR=-0.04`, `Fund=$+263.79`)

| Slot Size (% Eq) | Max / Avg Gross Lev | Daily ROI | Monthly ROI | Hist Max DD | 90d Med ROI | 90d P10..P90 | MC P95 DD | P(>=50% Ruin) |
|---:|---|---:|---:|---:|---:|---|---:|---:|
| 50% | 3.0x / 0.94x | -0.013%/d | -0.4%/mo | 31.3% | -1.7% | [-16.7%, +15.7%] | 25.3% | 0.0% |
| 75% | 4.5x / 1.41x | -0.027%/d | -0.8%/mo | 45.2% | -3.0% | [-23.1%, +24.8%] | 34.7% | 0.0% |
| 100% | 6.0x / 1.88x | -0.046%/d | -1.4%/mo | 57.4% | -4.0% | [-31.4%, +31.3%] | 46.3% | 0.8% |
| 125% | 7.5x / 2.35x | -0.070%/d | -2.1%/mo | 67.7% | -7.5% | [-37.6%, +39.2%] | 50.9% | 3.0% |
| 150% | 9.0x / 2.82x | -0.099%/d | -2.9%/mo | 76.1% | -9.8% | [-44.5%, +41.9%] | 61.5% | 11.6% |
| 200% | 12.0x / 3.77x | -0.173%/d | -5.1%/mo | 88.0% | -16.5% | [-55.8%, +64.7%] | 70.7% | 27.0% |

### 4H Full-Sample (`716.7d`) `90/10 Alo/Ioc` Compounding — `p6_short_squeeze_beta_carry` (`n=624`, `0.87/d`, `avg_slots=1.74`, `SR=+0.49`, `Fund=$+244.23`)

| Slot Size (% Eq) | Max / Avg Gross Lev | Daily ROI | Monthly ROI | Hist Max DD | 90d Med ROI | 90d P10..P90 | MC P95 DD | P(>=50% Ruin) |
|---:|---|---:|---:|---:|---:|---|---:|---:|
| 50% | 1.5x / 0.87x | +0.024%/d | +0.7%/mo | 24.5% | +2.0% | [-12.4%, +19.2%] | 21.0% | 0.0% |
| 75% | 2.2x / 1.30x | +0.031%/d | +0.9%/mo | 34.8% | +3.5% | [-17.5%, +27.4%] | 29.7% | 0.0% |
| 100% | 3.0x / 1.74x | +0.034%/d | +1.0%/mo | 44.0% | +4.4% | [-22.8%, +37.5%] | 36.6% | 0.0% |
| 125% | 3.8x / 2.17x | +0.033%/d | +1.0%/mo | 52.1% | +3.2% | [-30.3%, +50.2%] | 45.2% | 0.0% |
| 150% | 4.5x / 2.61x | +0.028%/d | +0.8%/mo | 59.3% | +3.1% | [-34.2%, +54.7%] | 52.4% | 4.2% |
| 200% | 6.0x / 3.48x | +0.008%/d | +0.2%/mo | 70.9% | +0.4% | [-43.1%, +85.2%] | 62.5% | 10.8% |

### 4H Full-Sample (`716.7d`) `90/10 Alo/Ioc` Compounding — `p6_cascade_core` (`n=103`, `0.14/d`, `avg_slots=0.14`, `SR=-0.82`, `Fund=$+19.56`)

| Slot Size (% Eq) | Max / Avg Gross Lev | Daily ROI | Monthly ROI | Hist Max DD | 90d Med ROI | 90d P10..P90 | MC P95 DD | P(>=50% Ruin) |
|---:|---|---:|---:|---:|---:|---|---:|---:|
| 50% | 1.5x / 0.07x | -0.038%/d | -1.1%/mo | 30.3% | -2.7% | [-12.3%, +4.9%] | 18.6% | 0.0% |
| 75% | 2.2x / 0.11x | -0.060%/d | -1.8%/mo | 42.8% | -4.4% | [-18.3%, +7.4%] | 27.4% | 0.0% |
| 100% | 3.0x / 0.14x | -0.083%/d | -2.5%/mo | 53.5% | -6.2% | [-24.9%, +10.1%] | 35.0% | 0.8% |
| 125% | 3.8x / 0.18x | -0.108%/d | -3.2%/mo | 62.7% | -8.5% | [-29.8%, +12.2%] | 41.0% | 0.8% |
| 150% | 4.5x / 0.22x | -0.135%/d | -4.0%/mo | 70.4% | -10.5% | [-36.6%, +15.3%] | 47.7% | 2.8% |
| 200% | 6.0x / 0.29x | -0.195%/d | -5.7%/mo | 82.1% | -14.2% | [-48.2%, +19.0%] | 62.8% | 10.8% |
