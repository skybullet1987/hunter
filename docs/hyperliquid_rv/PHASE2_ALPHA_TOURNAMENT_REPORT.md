# Hyperliquid Relative-Value — Phase 2 Maker-First Alpha Tournament Report

**Report Date:** `2026-11-22T03:23:00.937731+00:00`  
**Data Store:** `C:\Users\Anton\source\repos\Dominus\data\hyperliquid_rv\phase2_alpha\pit_store.sqlite` (isolated from certified M1-M6 baseline)  
**Locked Criteria Hash (`PreHoldoutCriteria`):** `3aa9e603555b1345dd8c5a73e2c202df47175b1cb14ae17aafeb1a384ac7f78e` (identical to M2, ZERO relaxation)  
**Execution Cost Model:** Tier-0 Hyperliquid `Alo` (`1.5 bps`/leg = `3.0 bps` gross pair RT), `delay_bars=1`, real hourly oracle funding, L2/bar slippage, `szDecimals` + 5-sig-fig quantization, `$10` min notional, `2/3 MM` liquidation + independent **75% `Alo` / 25% `Ioc` taker-fallback stress**.

---

## 1. Executive Summary & Overall Verdict

- **Timeframes Evaluated (Single-Shot Sealed Holdout):** `15m, 1h, 4h`
- **Any Sleeve Passed All Locked Pre-Holdout Gates:** `False`
- **Retained Sleeves By Timeframe:** `{"15m": [], "1h": [], "4h": []}`
- **Updated Viability Classification:** **`Promising but insufficiently validated`**

---

## 2.1 Timeframe `15m` Tournament (65 Aligned Coins, 4999 Bars)

- **Range:** `2026-10-01 00:00 UTC` to `2026-11-22 01:30 UTC` | **Holdout Window:** `2026-11-11 18:45 UTC` to `2026-11-22 01:30 UTC` (`10.3` days)
- **Best Simple Baseline on Holdout:** `baseline_buy_hold_pair` (`$-10.00`)
- **Holdout Passed:** `False` | **Retained Sleeves:** `[]`
- **Portfolio Hansen SPA p-value:** `0.8479` | **Holdout CPCV PBO:** `0.8000`

| Sleeve / Baseline ID | Train ($) | Val ($) | Holdout ($) | 1.5x ($) | 75/25 FB ($) | Trades | Win% | Sharpe | FB SR | DSR | Raw p | SPA p | Status |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `p2_cascade_dislocation_pair` | -219.82 | +173.06 | -32.44 | -43.62 | -111.09 | 34 | 55.9% | -1.62 | -5.56 | 0.048 | 0.5636 | 1.0000 | REJECTED (holdout_net(-32.44) <= 0.00; incremental_vs_baseline(-32.44 <= 0.00)) |
| `p2_cascade_dislocation_basket` | -164.52 | +33.66 | -40.93 | -51.93 | -117.18 | 34 | 52.9% | -2.21 | -6.32 | 0.039 | 0.5835 | 1.0000 | REJECTED (holdout_net(-40.93) <= 0.00; incremental_vs_baseline(-40.93 <= 0.00)) |
| `p2_xs_rel_strength_mom` | -40.87 | -52.48 | -3.49 | -5.98 | -18.26 | 11 | 45.5% | -0.40 | -2.11 | 0.073 | 0.5212 | 0.4485 | REJECTED (holdout_net(-3.49) <= 0.00; incremental_vs_baseline(-3.49 <= 0.00)) |
| `p2_mom_funding_carry` | +60.01 | -7.84 | +2.84 | +0.39 | -11.79 | 11 | 54.5% | +0.31 | -1.28 | 0.091 | 0.4938 | 0.4286 | REJECTED (dsr(0.091) < 0.750; bh_fdr_failed(p=0.4938)) |
| `p2_asymmetric_neg_funding_carry` | +58.29 | -12.16 | +0.39 | -0.38 | -3.47 | 4 | 75.0% | +0.05 | -0.45 | 0.084 | 0.4863 | 0.4518 | REJECTED (sharpe(0.05) < 0.25; dsr(0.084) < 0.750) |
| `p2_pullback_in_trend_rv` | -153.72 | -18.19 | -116.09 | -129.45 | -196.67 | 62 | 38.7% | -11.42 | -19.25 | 0.000 | 0.9825 | 1.0000 | REJECTED (holdout_net(-116.09) <= 0.00; incremental_vs_baseline(-116.09 <= 0.00)) |
| `p2_structural_coint_pairs` | +20.74 | -28.90 | -87.88 | -90.00 | -99.48 | 11 | 27.3% | -8.42 | -9.57 | 0.002 | 0.9102 | 1.0000 | REJECTED (holdout_net(-87.88) <= 0.00; incremental_vs_baseline(-87.88 <= 0.00)) |
| `baseline_gatev_ssd` | +17.76 | -6.39 | -18.99 | -21.65 | -31.76 | 17 | 70.6% | -4.51 | -7.47 | 0.016 | 0.7905 | 1.0000 | REJECTED (baseline_benchmark) |
| `baseline_static_spread` | +29.03 | -12.33 | -11.73 | -15.33 | -29.64 | 23 | 73.9% | -2.70 | -6.75 | 0.033 | 0.7032 | 1.0000 | REJECTED (baseline_benchmark) |
| `baseline_naive_momentum` | -67.26 | -32.65 | -21.83 | -30.97 | -64.65 | 58 | 25.9% | -6.49 | -18.02 | 0.006 | 0.8304 | 1.0000 | REJECTED (baseline_benchmark) |
| `baseline_buy_hold_pair` | +4.87 | +22.76 | -10.00 | -10.14 | -10.42 | 1 | 0.0% | -1.89 | -1.97 | 0.044 | 0.6259 | 1.0000 | REJECTED (baseline_benchmark) |

### `15m` Holdout Return Correlation Matrix (7 Phase 2 Sleeves)

| Sleeve | `asymmetric_n` | `cascade_disl` | `cascade_disl` | `mom_funding_` | `pullback_in_` | `structural_c` | `xs_rel_stren` |
|---|---:|---:|---:|---:|---:|---:|---:|
| `p2_asymmetric_neg_funding_carry` | +1.00 | +0.00 | +0.01 | +0.13 | +0.09 | -0.03 | -0.04 |
| `p2_cascade_dislocation_basket` | +0.00 | +1.00 | +0.92 | -0.10 | +0.09 | +0.08 | -0.09 |
| `p2_cascade_dislocation_pair` | +0.01 | +0.92 | +1.00 | -0.12 | +0.04 | +0.07 | -0.13 |
| `p2_mom_funding_carry` | +0.13 | -0.10 | -0.12 | +1.00 | +0.40 | +0.10 | +0.88 |
| `p2_pullback_in_trend_rv` | +0.09 | +0.09 | +0.04 | +0.40 | +1.00 | +0.20 | +0.38 |
| `p2_structural_coint_pairs` | -0.03 | +0.08 | +0.07 | +0.10 | +0.20 | +1.00 | +0.10 |
| `p2_xs_rel_strength_mom` | -0.04 | -0.09 | -0.13 | +0.88 | +0.38 | +0.10 | +1.00 |

---

## 2.2 Timeframe `1h` Tournament (61 Aligned Coins, 4377 Bars)

- **Range:** `2026-05-23 16:00 UTC` to `2026-11-22 00:00 UTC` | **Holdout Window:** `2026-10-17 01:00 UTC` to `2026-11-22 00:00 UTC` (`36.0` days)
- **Best Simple Baseline on Holdout:** `baseline_gatev_ssd` (`$+34.95`)
- **Holdout Passed:** `False` | **Retained Sleeves:** `[]`
- **Portfolio Hansen SPA p-value:** `0.8429` | **Holdout CPCV PBO:** `0.7333`

| Sleeve / Baseline ID | Train ($) | Val ($) | Holdout ($) | 1.5x ($) | 75/25 FB ($) | Trades | Win% | Sharpe | FB SR | DSR | Raw p | SPA p | Status |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `p2_cascade_dislocation_pair` | +438.46 | -165.75 | +130.36 | +122.90 | +60.30 | 28 | 50.0% | +1.89 | +0.87 | 0.203 | 0.2718 | 0.2924 | REJECTED (dsr(0.203) < 0.750; bh_fdr_failed(p=0.2718)) |
| `p2_cascade_dislocation_basket` | +380.05 | -155.79 | +92.85 | +85.39 | +22.62 | 28 | 46.4% | +1.39 | +0.33 | 0.161 | 0.3292 | 0.3688 | REJECTED (dsr(0.161) < 0.750; bh_fdr_failed(p=0.3292)) |
| `p2_xs_rel_strength_mom` | -142.55 | +109.27 | -129.96 | -137.20 | -190.57 | 35 | 37.1% | -4.29 | -6.28 | 0.003 | 0.9102 | 1.0000 | REJECTED (holdout_net(-129.96) <= 0.00; incremental_vs_baseline(-129.96 <= 34.95)) |
| `p2_mom_funding_carry` | -182.89 | -53.51 | -106.56 | -110.26 | -140.25 | 18 | 44.4% | -3.33 | -4.40 | 0.008 | 0.8678 | 1.0000 | REJECTED (holdout_net(-106.56) <= 0.00; incremental_vs_baseline(-106.56 <= 34.95)) |
| `p2_asymmetric_neg_funding_carry` | -76.17 | -26.50 | -1.30 | -6.13 | -36.82 | 24 | 54.2% | -0.04 | -1.02 | 0.081 | 0.5287 | 1.0000 | REJECTED (holdout_net(-1.30) <= 0.00; incremental_vs_baseline(-1.30 <= 34.95)) |
| `p2_pullback_in_trend_rv` | -83.09 | -159.28 | -7.91 | -14.68 | -62.79 | 36 | 38.9% | -0.27 | -2.15 | 0.070 | 0.4938 | 1.0000 | REJECTED (holdout_net(-7.91) <= 0.00; incremental_vs_baseline(-7.91 <= 34.95)) |
| `p2_structural_coint_pairs` | +76.30 | +56.82 | +25.23 | +24.09 | +15.49 | 6 | 66.7% | +1.37 | +0.84 | 0.171 | 0.3042 | 1.0000 | REJECTED (incremental_vs_baseline(25.23 <= 34.95); dsr(0.171) < 0.750) |
| `baseline_gatev_ssd` | -88.13 | -8.20 | +34.95 | +31.99 | +15.72 | 19 | 78.9% | +3.08 | +1.39 | 0.336 | 0.2145 | 1.0000 | REJECTED (baseline_benchmark) |
| `baseline_static_spread` | -105.92 | -0.78 | +26.48 | +23.52 | +7.50 | 19 | 78.9% | +2.30 | +0.65 | 0.252 | 0.2369 | 1.0000 | REJECTED (baseline_benchmark) |
| `baseline_naive_momentum` | -28.32 | -11.80 | -38.04 | -43.80 | -73.13 | 37 | 29.7% | -4.62 | -8.39 | 0.001 | 0.9227 | 1.0000 | REJECTED (baseline_benchmark) |
| `baseline_buy_hold_pair` | -18.94 | -16.47 | +10.44 | +10.31 | +10.07 | 1 | 100.0% | +0.72 | +0.69 | 0.123 | 0.3915 | 1.0000 | REJECTED (baseline_benchmark) |

### `1h` Holdout Return Correlation Matrix (7 Phase 2 Sleeves)

| Sleeve | `asymmetric_n` | `cascade_disl` | `cascade_disl` | `mom_funding_` | `pullback_in_` | `structural_c` | `xs_rel_stren` |
|---|---:|---:|---:|---:|---:|---:|---:|
| `p2_asymmetric_neg_funding_carry` | +1.00 | -0.14 | -0.14 | +0.01 | +0.33 | +0.18 | +0.12 |
| `p2_cascade_dislocation_basket` | -0.14 | +1.00 | +0.98 | +0.07 | +0.02 | +0.03 | -0.11 |
| `p2_cascade_dislocation_pair` | -0.14 | +0.98 | +1.00 | +0.06 | +0.05 | +0.03 | -0.10 |
| `p2_mom_funding_carry` | +0.01 | +0.07 | +0.06 | +1.00 | +0.21 | -0.21 | +0.47 |
| `p2_pullback_in_trend_rv` | +0.33 | +0.02 | +0.05 | +0.21 | +1.00 | +0.20 | +0.39 |
| `p2_structural_coint_pairs` | +0.18 | +0.03 | +0.03 | -0.21 | +0.20 | +1.00 | -0.08 |
| `p2_xs_rel_strength_mom` | +0.12 | -0.11 | -0.10 | +0.47 | +0.39 | -0.08 | +1.00 |

### `1h` Empirical 90-Day Small-Capital Compounding (Bootstrapped From Actual Holdout 75/25 Fallback Trades)

**Sleeve `p2_cascade_dislocation_pair`** *(based on actual holdout 75% Alo / 25% Ioc trade returns; NOT guaranteed future returns)*:

| Lev | Start ($) | 90d Trades | Median End ($) | P10 End ($) | P90 End ($) | Med 90d ROI | Med Max DD | P95 Max DD | P(>=50% Ruin) |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1.0x | $250 | 70 | $262.44 | $195.85 | $413.80 | +5.0% | 23.2% | 39.0% | 0.0% |
| 1.0x | $500 | 70 | $564.34 | $386.43 | $814.01 | +12.9% | 21.7% | 42.0% | 1.0% |
| 1.0x | $1,000 | 70 | $1,091.84 | $763.51 | $1,608.10 | +9.2% | 22.4% | 40.0% | 0.7% |
| 1.0x | $2,500 | 70 | $2,863.52 | $1,939.57 | $4,012.93 | +14.5% | 22.2% | 40.9% | 0.0% |
| 1.0x | $5,000 | 70 | $5,615.93 | $3,722.26 | $8,066.78 | +12.3% | 22.7% | 43.7% | 1.7% |
| 1.5x | $250 | 70 | $279.01 | $169.79 | $452.02 | +11.6% | 32.8% | 55.4% | 5.3% |
| 1.5x | $500 | 70 | $577.48 | $355.76 | $1,000.09 | +15.5% | 32.0% | 54.2% | 5.0% |
| 1.5x | $1,000 | 70 | $1,112.43 | $653.34 | $2,116.01 | +11.2% | 34.0% | 55.9% | 4.7% |
| 1.5x | $2,500 | 70 | $2,870.95 | $1,666.50 | $5,294.65 | +14.8% | 31.3% | 56.9% | 5.7% |
| 1.5x | $5,000 | 70 | $5,573.17 | $3,356.71 | $9,128.22 | +11.5% | 32.6% | 56.8% | 6.3% |
| 2.0x | $250 | 70 | $270.34 | $134.15 | $564.74 | +8.1% | 42.1% | 70.4% | 16.0% |
| 2.0x | $500 | 70 | $526.36 | $264.48 | $1,123.46 | +5.3% | 42.6% | 66.9% | 17.7% |
| 2.0x | $1,000 | 70 | $1,148.84 | $530.04 | $2,468.39 | +14.9% | 42.3% | 66.9% | 15.3% |
| 2.0x | $2,500 | 70 | $2,760.09 | $1,421.42 | $6,101.47 | +10.4% | 41.2% | 66.4% | 15.0% |
| 2.0x | $5,000 | 70 | $5,373.01 | $2,593.97 | $10,727.36 | +7.5% | 41.6% | 67.8% | 17.0% |

**Sleeve `p2_structural_coint_pairs`** *(based on actual holdout 75% Alo / 25% Ioc trade returns; NOT guaranteed future returns)*:

| Lev | Start ($) | 90d Trades | Median End ($) | P10 End ($) | P90 End ($) | Med 90d ROI | Med Max DD | P95 Max DD | P(>=50% Ruin) |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1.0x | $250 | 15 | $261.77 | $231.03 | $292.00 | +4.7% | 7.2% | 15.7% | 0.0% |
| 1.0x | $500 | 15 | $518.27 | $457.40 | $583.77 | +3.6% | 7.4% | 16.0% | 0.0% |
| 1.0x | $1,000 | 15 | $1,030.66 | $918.96 | $1,167.81 | +3.1% | 7.7% | 16.3% | 0.0% |
| 1.0x | $2,500 | 15 | $2,612.70 | $2,310.15 | $2,931.21 | +4.5% | 6.7% | 16.0% | 0.0% |
| 1.0x | $5,000 | 15 | $5,181.00 | $4,472.96 | $5,858.91 | +3.6% | 7.5% | 17.5% | 0.0% |
| 1.5x | $250 | 15 | $267.68 | $217.87 | $325.07 | +7.1% | 10.8% | 23.8% | 0.0% |
| 1.5x | $500 | 15 | $527.02 | $442.30 | $643.64 | +5.4% | 10.8% | 22.9% | 0.0% |
| 1.5x | $1,000 | 15 | $1,058.39 | $861.20 | $1,269.05 | +5.8% | 10.8% | 23.5% | 0.0% |
| 1.5x | $2,500 | 15 | $2,628.36 | $2,125.67 | $3,125.07 | +5.1% | 11.3% | 26.1% | 0.0% |
| 1.5x | $5,000 | 15 | $5,104.54 | $4,225.57 | $6,232.44 | +2.1% | 12.9% | 25.0% | 0.0% |
| 2.0x | $250 | 15 | $260.68 | $202.76 | $335.43 | +4.3% | 15.3% | 31.7% | 0.0% |
| 2.0x | $500 | 15 | $545.11 | $419.91 | $686.46 | +9.0% | 13.3% | 30.4% | 0.0% |
| 2.0x | $1,000 | 15 | $1,039.48 | $807.46 | $1,353.43 | +4.0% | 16.2% | 33.2% | 0.0% |
| 2.0x | $2,500 | 15 | $2,652.31 | $2,018.66 | $3,298.86 | +6.1% | 14.0% | 31.3% | 0.0% |
| 2.0x | $5,000 | 15 | $5,213.23 | $4,208.89 | $6,703.23 | +4.3% | 16.2% | 29.6% | 0.0% |

---

## 2.3 Timeframe `4h` Tournament (60 Aligned Coins, 2007 Bars)

- **Range:** `2025-12-22 12:00 UTC` to `2026-11-21 20:00 UTC` | **Holdout Window:** `2026-09-18 00:00 UTC` to `2026-11-21 20:00 UTC` (`64.8` days)
- **Best Simple Baseline on Holdout:** `baseline_naive_momentum` (`$+8.01`)
- **Holdout Passed:** `False` | **Retained Sleeves:** `[]`
- **Portfolio Hansen SPA p-value:** `0.5212` | **Holdout CPCV PBO:** `0.8667`

| Sleeve / Baseline ID | Train ($) | Val ($) | Holdout ($) | 1.5x ($) | 75/25 FB ($) | Trades | Win% | Sharpe | FB SR | DSR | Raw p | SPA p | Status |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `p2_cascade_dislocation_pair` | +215.95 | -109.01 | +238.92 | +232.99 | +163.27 | 26 | 53.8% | +3.11 | +2.12 | 0.470 | 0.1546 | 0.1528 | REJECTED (dsr(0.470) < 0.750; bh_fdr_failed(p=0.1546)) |
| `p2_cascade_dislocation_basket` | +239.59 | -12.74 | +215.20 | +209.41 | +138.98 | 26 | 53.8% | +2.81 | +1.80 | 0.418 | 0.1521 | 0.1561 | REJECTED (dsr(0.418) < 0.750; bh_fdr_failed(p=0.1521)) |
| `p2_xs_rel_strength_mom` | +139.09 | -83.98 | -131.06 | -142.71 | -281.64 | 62 | 38.7% | -2.28 | -4.88 | 0.010 | 0.8603 | 1.0000 | REJECTED (holdout_net(-131.06) <= 0.00; incremental_vs_baseline(-131.06 <= 8.01)) |
| `p2_mom_funding_carry` | +20.67 | -298.92 | -7.95 | -14.35 | -86.83 | 33 | 45.5% | -0.13 | -1.41 | 0.075 | 0.5212 | 1.0000 | REJECTED (holdout_net(-7.95) <= 0.00; incremental_vs_baseline(-7.95 <= 8.01)) |
| `p2_asymmetric_neg_funding_carry` | +65.78 | -105.65 | +36.99 | +28.07 | -42.10 | 48 | 47.9% | +0.75 | -0.86 | 0.141 | 0.3716 | 0.4053 | REJECTED (dsr(0.141) < 0.750; bh_fdr_failed(p=0.3716)) |
| `p2_pullback_in_trend_rv` | +36.45 | -129.38 | +9.96 | -2.17 | -134.50 | 65 | 53.8% | +0.15 | -2.02 | 0.093 | 0.4863 | 0.4850 | REJECTED (sharpe(0.15) < 0.25; dsr(0.093) < 0.750) |
| `p2_structural_coint_pairs` | -14.68 | +0.00 | -10.07 | -10.92 | -18.33 | 5 | 40.0% | -0.22 | -0.41 | 0.070 | 0.5561 | 1.0000 | REJECTED (holdout_net(-10.07) <= 0.00; incremental_vs_baseline(-10.07 <= 8.01)) |
| `baseline_gatev_ssd` | -21.05 | -27.87 | -15.79 | -16.71 | -26.22 | 6 | 50.0% | -0.77 | -1.30 | 0.043 | 0.6484 | 1.0000 | REJECTED (baseline_benchmark) |
| `baseline_static_spread` | -27.87 | -61.59 | -18.47 | -19.54 | -29.17 | 7 | 42.9% | -0.83 | -1.32 | 0.041 | 0.6883 | 1.0000 | REJECTED (baseline_benchmark) |
| `baseline_naive_momentum` | -46.07 | +5.86 | +8.01 | +5.99 | -9.98 | 13 | 53.8% | +0.49 | -0.60 | 0.117 | 0.4115 | 1.0000 | REJECTED (baseline_benchmark) |
| `baseline_buy_hold_pair` | -0.43 | +83.08 | +5.33 | +5.21 | +4.85 | 1 | 100.0% | +0.21 | +0.19 | 0.097 | 0.4763 | 1.0000 | REJECTED (baseline_benchmark) |

### `4h` Holdout Return Correlation Matrix (7 Phase 2 Sleeves)

| Sleeve | `asymmetric_n` | `cascade_disl` | `cascade_disl` | `mom_funding_` | `pullback_in_` | `structural_c` | `xs_rel_stren` |
|---|---:|---:|---:|---:|---:|---:|---:|
| `p2_asymmetric_neg_funding_carry` | +1.00 | +0.03 | +0.01 | +0.13 | +0.10 | -0.02 | +0.07 |
| `p2_cascade_dislocation_basket` | +0.03 | +1.00 | +0.92 | +0.08 | +0.08 | +0.01 | -0.03 |
| `p2_cascade_dislocation_pair` | +0.01 | +0.92 | +1.00 | +0.05 | +0.03 | +0.01 | -0.04 |
| `p2_mom_funding_carry` | +0.13 | +0.08 | +0.05 | +1.00 | +0.20 | +0.03 | +0.50 |
| `p2_pullback_in_trend_rv` | +0.10 | +0.08 | +0.03 | +0.20 | +1.00 | -0.01 | +0.45 |
| `p2_structural_coint_pairs` | -0.02 | +0.01 | +0.01 | +0.03 | -0.01 | +1.00 | -0.02 |
| `p2_xs_rel_strength_mom` | +0.07 | -0.03 | -0.04 | +0.50 | +0.45 | -0.02 | +1.00 |

### `4h` Empirical 90-Day Small-Capital Compounding (Bootstrapped From Actual Holdout 75/25 Fallback Trades)

**Sleeve `p2_cascade_dislocation_pair`** *(based on actual holdout 75% Alo / 25% Ioc trade returns; NOT guaranteed future returns)*:

| Lev | Start ($) | 90d Trades | Median End ($) | P10 End ($) | P90 End ($) | Med 90d ROI | Med Max DD | P95 Max DD | P(>=50% Ruin) |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1.0x | $250 | 36 | $297.13 | $221.98 | $409.62 | +18.9% | 14.1% | 26.7% | 0.0% |
| 1.0x | $500 | 36 | $593.78 | $458.58 | $826.16 | +18.8% | 13.2% | 25.2% | 0.0% |
| 1.0x | $1,000 | 36 | $1,200.59 | $935.22 | $1,649.80 | +20.1% | 13.5% | 25.7% | 0.0% |
| 1.0x | $2,500 | 36 | $3,002.56 | $2,241.68 | $4,203.74 | +20.1% | 13.4% | 26.3% | 0.0% |
| 1.0x | $5,000 | 36 | $5,736.79 | $4,367.43 | $8,151.99 | +14.7% | 14.3% | 28.0% | 0.0% |
| 1.5x | $250 | 36 | $334.58 | $209.09 | $499.88 | +33.8% | 19.5% | 34.2% | 0.0% |
| 1.5x | $500 | 36 | $611.11 | $408.92 | $997.46 | +22.2% | 19.8% | 38.4% | 0.7% |
| 1.5x | $1,000 | 36 | $1,267.91 | $856.25 | $1,995.36 | +26.8% | 18.6% | 36.1% | 0.0% |
| 1.5x | $2,500 | 36 | $3,064.72 | $2,056.40 | $5,117.51 | +22.6% | 20.8% | 39.3% | 0.7% |
| 1.5x | $5,000 | 36 | $6,436.67 | $4,155.02 | $10,928.53 | +28.7% | 19.8% | 36.4% | 0.0% |
| 2.0x | $250 | 36 | $348.74 | $206.30 | $633.16 | +39.5% | 25.9% | 44.8% | 0.3% |
| 2.0x | $500 | 36 | $676.46 | $406.95 | $1,252.61 | +35.3% | 26.4% | 46.6% | 1.7% |
| 2.0x | $1,000 | 36 | $1,357.24 | $757.87 | $2,694.86 | +35.7% | 26.9% | 48.3% | 2.3% |
| 2.0x | $2,500 | 36 | $3,586.43 | $2,037.16 | $6,519.92 | +43.5% | 24.1% | 46.0% | 0.3% |
| 2.0x | $5,000 | 36 | $6,769.26 | $4,013.31 | $13,523.14 | +35.4% | 26.6% | 45.6% | 1.7% |

**Sleeve `p2_cascade_dislocation_basket`** *(based on actual holdout 75% Alo / 25% Ioc trade returns; NOT guaranteed future returns)*:

| Lev | Start ($) | 90d Trades | Median End ($) | P10 End ($) | P90 End ($) | Med 90d ROI | Med Max DD | P95 Max DD | P(>=50% Ruin) |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 1.0x | $250 | 36 | $297.85 | $218.98 | $407.45 | +19.1% | 13.6% | 27.2% | 0.0% |
| 1.0x | $500 | 36 | $574.08 | $433.21 | $837.73 | +14.8% | 14.8% | 30.4% | 0.0% |
| 1.0x | $1,000 | 36 | $1,145.55 | $877.21 | $1,613.49 | +14.6% | 14.3% | 29.0% | 0.0% |
| 1.0x | $2,500 | 36 | $2,921.37 | $2,197.52 | $3,981.59 | +16.9% | 14.3% | 27.0% | 0.0% |
| 1.0x | $5,000 | 36 | $5,747.14 | $4,252.66 | $7,733.62 | +14.9% | 14.3% | 29.4% | 0.0% |
| 1.5x | $250 | 36 | $291.12 | $188.01 | $493.32 | +16.4% | 21.2% | 41.0% | 0.3% |
| 1.5x | $500 | 36 | $624.92 | $408.46 | $1,010.60 | +25.0% | 21.1% | 38.6% | 1.3% |
| 1.5x | $1,000 | 36 | $1,187.85 | $811.70 | $1,839.28 | +18.8% | 22.1% | 39.0% | 0.3% |
| 1.5x | $2,500 | 36 | $3,134.16 | $2,086.31 | $4,692.11 | +25.4% | 20.4% | 38.5% | 0.0% |
| 1.5x | $5,000 | 36 | $6,054.38 | $4,082.22 | $9,620.79 | +21.1% | 21.8% | 39.3% | 0.0% |
| 2.0x | $250 | 36 | $316.23 | $181.71 | $640.32 | +26.5% | 27.2% | 49.7% | 2.3% |
| 2.0x | $500 | 36 | $645.37 | $369.02 | $1,247.65 | +29.1% | 28.3% | 51.4% | 4.0% |
| 2.0x | $1,000 | 36 | $1,322.12 | $775.76 | $2,222.59 | +32.2% | 28.3% | 47.6% | 1.3% |
| 2.0x | $2,500 | 36 | $3,096.00 | $1,830.18 | $5,821.90 | +23.8% | 27.0% | 49.9% | 2.3% |
| 2.0x | $5,000 | 36 | $6,289.26 | $3,900.03 | $12,851.17 | +25.8% | 27.3% | 46.4% | 1.3% |

---

## 3. Governance, Safety Locks & Honest Disclosures

- **Zero Protected-File Modifications:** Certified M1-M6 baseline (`data/hyperliquid_rv/pit_store.sqlite`, `tournament_results.json`, `FINAL_17_POINT_REPORT.md`, and all 16 PAA protected files) remain 100% untouched.
- **Live Mainnet Trading Remains Gated Off:** `live_trading_enabled: false`, `networks.mainnet.read_only: true`, `require_explicit_mainnet_authorization: true`.
- **Single-Shot Holdout Integrity:** Locked `PreHoldoutCriteria` hash was verified before holdout evaluation; no post-hoc parameter tuning or threshold relaxation was performed on any holdout result.
