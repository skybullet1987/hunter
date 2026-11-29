# Hyperliquid Relative-Value Strategy Tournament Report (`F-08`)

## 1. Executive Summary & Governance Disclosure

- **Operating Mode:** Read-only Mainnet PIT data / Testnet research (`live_trading_enabled: false`).
- **Gemini Reference Link (`https://share.gemini.google/k6BAZeTMLEEu`):** Verified **INACCESSIBLE** (HTTP 301 to auth-walled Google Sign-In shell, `AF_BLOCKS_COUNT=0`, zero contents invented; see `docs/hyperliquid_rv/GEMINI_RESEARCH_AUDIT.md`).
- **Dataset Scope:** Interval `1h`, `35` aligned coins, `4321` bars (`2026-05-23 16:00 UTC` to `2026-11-19 16:00 UTC`, `as_of_ts_ms=1795107600000`), runtime `602.47s`.
- **Coins Evaluated (`35`):** `AAVE, ADA, ASTER, AVAX, BTC, CRV, DOGE, ENA, ETH, FARTCOIN, HYPE, INIT, INJ, JUP, LINK, LIT, LTC, MON, NEAR, PAXG, PUMP, SKY, SOL, STRK, SUI, TRUMP, UNI, VVV, WLD, XMR, XPL, XRP, ZEC, ZRO, kPEPE`.
- **Benchmark Selected:** `baseline_gatev_ssd`.
- **Holdout Verdict:** `holdout_passed = False` | **Retained Sleeves (`0`):** `[]`.
- **Portfolio Hansen SPA p-value vs Best Baseline:** `0.9526` | **CPCV PBO (Holdout):** `0.8667`.

## 2. Locked Pre-Holdout Statistical Acceptance Criteria

- **Locked SHA-256 (`pre_holdout_criteria_hash`):** `3aa9e603555b1345dd8c5a73e2c202df47175b1cb14ae17aafeb1a384ac7f78e`
- **Chronological Purged+Embargoed Split:** Train `[0..2375]` | Purge/Embargo `12` bars | Validation `[2388..3455]` | Purge/Embargo `12` bars | Sealed Holdout `[3468..4320]`.

```json
{
  "max_bh_fdr_alpha": 0.1,
  "max_pbo": 0.5,
  "max_ruin_probability": 0.1,
  "max_spa_pvalue": 0.1,
  "min_cost_stress_1_5x_pnl_usd": 0.0,
  "min_dsr": 0.75,
  "min_holdout_net_pnl_usd": 0.0,
  "min_holdout_sharpe": 0.25,
  "min_holdout_trades": 2,
  "min_incremental_vs_baseline_usd": 0.0,
  "min_oos_bars": 30,
  "min_oos_net_pnl_usd": 0.0,
  "min_oos_sharpe": 0.5,
  "min_param_20pct_profitable_frac": 0.5,
  "require_survives_1_5x_cost": true
}
```

## 3. Cost, Funding, Slippage & Margin Assumptions

- **Order Type & Latency:** `Alo` maker-limit (`1.5 bps` Tier-0 perp maker fee, `4.5 bps` taker fee on stops/liquidations), `delay_bars=1` (`t -> t+1` execution), `$1000` notional per trade on `$10000` reference equity.
- **Funding & Slippage:** Real hourly `PitStore` oracle funding cashflows, L2 bid-ask spread + depth slippage impact, `szDecimals` lot rounding, 5-sig-fig tick rounding, `$10` minimum notional enforcement, and `2/3 MM` backstop liquidation check.

## 4. In-Sample / Validation Walk-Forward & Parameter Stability (Pre-Holdout)

- **Purged WFO Folds Evaluated (`54` folds on `[0..val_end]`):**

| Sleeve ID | Train Net ($) | Val Net ($) | WFO Fold Net PnLs ($) |
|---|---:|---:|---|
| `baseline_buy_hold_pair` | -34.22 | -8.39 | [+11.02, -8.25, +16.41, -0.21, -12.09, -9.55, +0.45, -4.32, -2.39, -9.65, -27.55, -19.86, -8.64, +16.14, +6.40, +11.78, +8.60, +30.92, -6.02, -4.35, +3.63, +6.70, +9.67, -0.48, -1.08, -3.86, +14.79, -25.02, -4.57, +1.19, +4.09, +5.82, +8.48, -2.49, -25.35, -24.68, +9.95, +1.70, -2.68, +6.56, +12.31, +2.29, -2.39, -34.95, +15.65, -11.58, -23.03, +5.60, +4.02, -8.38, +1.24, -2.34, +3.33, +11.48] |
| `baseline_gatev_ssd` | -100.23 | -6.40 | [+13.92, +6.30, +14.41, +5.64, +3.53, +1.40, +9.59, +8.33, -6.67, +0.00, -26.46, -5.59, -12.52, +0.00, +1.57, -4.03, -9.22, -22.01, +2.43, -1.48, +0.04, -5.31, -4.94, -2.70, +0.03, -1.79, -8.18, -13.79, -1.12, +0.00, -2.59, -6.47, -13.24, +3.16, +6.36, -21.44, +13.21, +4.03, +0.00, +2.87, -7.23, +1.38, +1.61, -26.30, +10.43, +2.50, -15.44, +0.79, +2.73, +17.33, +9.20, +4.24, -6.08, -8.14] |
| `baseline_naive_momentum` | -29.47 | -7.17 | [+5.91, +1.61, -11.89, -2.45, -7.29, -7.42, -2.00, -1.98, +11.10, -4.44, +27.45, -10.51, -16.73, -1.96, +0.60, +3.87, +6.72, +11.08, -4.89, +0.93, -1.74, +2.36, +1.13, -2.05, +0.56, -1.78, +6.92, +7.99, -3.22, -1.43, -3.58, -25.90, -5.17, -17.18, -10.42, +20.73, +1.15, -4.17, -2.67, +2.51, -0.09, -1.22, -4.94, +14.76, -11.58, -8.40, +13.37, +4.49, +0.58, -9.47, -0.76, -6.88, -8.06, +2.41] |
| `baseline_static_spread` | -118.03 | -1.11 | [+13.92, +6.30, +14.41, +5.95, -1.00, +1.40, +9.59, +1.42, -6.16, +4.20, -26.46, -5.59, -12.52, -2.33, +4.15, -5.42, -9.22, -23.38, +2.79, -0.95, -2.12, -5.04, -5.91, -2.70, +0.03, -1.79, -8.18, -13.79, -1.12, +0.00, -2.59, -6.47, -13.24, +3.16, +3.83, -19.02, +13.21, +2.88, +5.38, +2.87, -7.23, +1.38, +1.61, -27.84, +10.71, +10.96, -18.13, -2.79, +2.92, +13.03, +9.20, +8.58, -6.08, -8.79] |
| `sleeve_10_market_neutral_mom_rev` | +583.60 | +1257.06 | [+333.84, -107.80, -382.97, -149.21, +114.50, -516.98, -278.37, -71.58, -35.21, +175.38, +172.19, -73.21, -344.04, -406.93, -159.75, +32.68, +100.53, -178.69, +17.81, -266.93, +116.27, -143.01, -377.91, -201.17, -135.14, -178.99, +134.85, -164.28, +12.33, -77.35, -34.87, -124.16, -225.39, -169.10, +4.81, +46.96, +222.11, -141.21, -214.68, -383.42, -151.42, -94.47, +96.53, +449.18, -117.23, -195.05, +374.79, -166.12, +28.33, +104.50, -102.37, -339.45, +193.94, -433.78] |
| `sleeve_11_funding_carry_arb` | -88.08 | +0.00 | [+0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, -119.21, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00] |
| `sleeve_12_basis_carry` | -15.20 | +0.00 | [+0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, -15.20, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00] |
| `sleeve_13_directional_overlay` | -145.03 | -1.88 | [+74.41, -57.60, -3.45, -14.69, -0.74, -3.64, -13.79, -3.34, +0.00, -25.35, -27.99, -5.55, -6.59, -31.26, +0.00, -10.55, -4.07, -1.86, +1.73, -4.52, -6.60, -2.27, -3.60, -6.43, +0.48, -8.21, -1.30, +0.00, -5.06, +0.00, +0.00, -5.21, +98.94, +0.00, -8.70, -1.27, -2.16, +19.53, -24.49, +0.00, -3.35, +0.00, +5.42, +40.27, +0.05, +5.31, -5.99, -8.82, +0.00, -15.99, -4.81, -3.17, -0.11, -6.22] |
| `sleeve_1_cointegration` | +240.48 | +36.67 | [-10.23, -5.02, +0.00, +0.00, -15.24, +2.34, +7.16, +9.27, -15.31, +0.01, +7.75, -12.58, -7.15, +1.88, +25.48, +0.17, +0.44, +1.74, +0.00, +0.00, +5.72, -1.79, +1.74, +2.21, -2.75, +0.00, +0.00, +0.00, +2.19, +0.00, +0.00, -44.85, +4.83, +6.35, +1.00, +3.08, +12.67, -24.48, -0.94, +1.44, +3.16, +0.00, -21.41, +0.00, +0.00, +0.00, +0.00, +0.00, +4.83, -1.49, +17.81, -0.28, -1.85, +0.43] |
| `sleeve_2_kalman_pairs` | -70.50 | -11.18 | [+0.00, +1.17, +0.00, +0.00, +0.00, +5.17, +0.00, +0.00, +0.00, -6.05, +19.04, +1.23, -1.08, +8.13, -4.48, -2.88, +0.00, -5.95, -0.51, -0.33, +11.29, +0.00, -2.40, -13.76, +0.00, -6.21, -5.86, -3.85, -1.94, +2.44, -0.10, -18.31, -19.60, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +0.00, +6.89, +0.99, +2.64, +3.93, -6.46, -0.78, +1.62, +4.19, +2.42, +0.00, -3.63, -4.23, +0.26] |
| `sleeve_3_adaptive_zscore_mr` | -336.79 | +121.05 | [-86.31, -8.99, +4.67, +47.00, -17.34, +17.53, +18.51, +2.28, -2.96, -6.05, -21.30, +8.85, -35.89, +1.56, +30.18, -1.57, -9.18, -17.39, +16.44, +3.49, -10.73, +19.38, -15.45, -1.27, +10.51, -0.39, -20.62, -30.67, +25.29, -2.03, -2.33, -79.61, -313.70, -2.26, -59.33, -6.18, +17.93, +1.81, -18.58, +12.75, +2.42, +1.61, +17.39, -102.69, -3.61, +0.92, -21.99, +10.61, +14.15, +11.18, +22.64, +4.60, -13.59, +14.40] |
| `sleeve_4_pca_factor_residual` | -2381.96 | -2044.06 | [-31.02, -124.39, +145.89, +137.08, +198.90, +459.73, +122.76, +62.64, -90.26, +20.57, -96.01, -16.20, +76.90, +29.12, +159.58, -46.56, -25.56, +29.07, -83.84, +97.06, -14.77, +103.03, -131.04, +172.15, -94.87, -10.72, -117.79, +87.32, -6.80, +73.02, -52.20, -13.93, +542.10, +1.26, -8.12, +37.67, -3.06, +66.43, -171.68, +242.91, +112.16, +135.68, +131.14, -711.26, -75.46, +106.88, -145.85, +273.09, -12.06, -93.18, +69.74, +32.66, -138.86, +212.53] |
| `sleeve_5_ml_pair_selection` | -223.22 | -105.25 | [-13.21, -5.85, -4.14, +11.74, +2.54, +0.23, +11.70, +3.56, +17.71, +6.70, -38.05, -12.28, +9.44, +2.80, +27.63, -2.44, -22.58, +7.47, -9.70, +2.44, -5.12, +3.58, -11.72, +5.70, +6.01, +14.26, -9.59, +8.89, -18.93, +1.40, +1.74, -94.66, -148.00, -4.71, -0.37, +7.09, -6.09, -8.21, -9.66, -1.49, -0.25, -15.39, -8.24, -59.32, +0.00, -11.15, -11.13, +1.20, +7.18, +6.82, +3.42, -15.62, -10.87, +1.02] |
| `sleeve_6_regime_dependent_pairs` | -13.33 | -170.75 | [-59.79, +9.58, +15.40, +10.03, +8.28, +11.19, +7.55, +12.36, +18.26, +1.17, +9.94, -6.00, +2.19, +5.92, +28.15, -11.00, -13.22, -27.00, +4.44, +3.69, +7.46, -14.79, -12.88, -1.64, +15.30, +8.80, -26.05, +6.17, -4.25, -0.23, +0.66, -62.72, -5.45, -5.99, -61.83, +0.66, +4.01, -5.26, -11.69, -0.05, +5.65, -50.99, -27.42, -105.60, +3.41, -25.91, -28.48, +12.22, +23.24, -3.35, +10.63, -9.58, -1.15, -3.81] |
| `sleeve_7_lead_lag_rv` | -199.41 | -178.68 | [-22.26, -4.57, -8.12, -8.01, -3.80, -34.60, -5.05, -4.46, -3.92, -29.40, -2.86, -40.94, -9.17, +0.65, +0.12, -6.04, -9.97, +12.53, -1.99, -26.48, -6.19, -13.09, +2.61, -16.04, -8.06, -3.82, +2.02, -11.98, -21.11, -2.52, -11.43, +3.94, +113.06, -28.78, -14.89, +0.44, +2.60, -25.90, -1.25, -8.83, -18.77, +26.24, +18.23, +21.50, -32.81, -9.26, -28.88, -16.11, -3.40, +10.74, -22.06, -23.45, -32.09, -20.82] |
| `sleeve_8_funding_aware` | -328.82 | -171.03 | [-32.12, -2.51, +6.68, +9.15, +4.14, -11.11, +12.90, +10.26, -20.90, +8.20, -35.40, +2.53, +9.30, -9.28, -13.62, -15.42, -1.49, -14.67, +3.28, -6.92, -0.59, -22.45, +2.74, -9.49, +9.59, -9.29, -12.51, -29.65, -9.31, -4.75, -1.44, -7.34, -131.49, +10.77, -8.48, -23.16, +12.14, -63.33, -11.32, -9.32, +5.98, +14.36, -12.15, -36.98, -6.21, +10.36, -29.56, +6.45, +13.44, +14.47, +8.51, -4.40, -0.72, -8.86] |
| `sleeve_9_multi_asset_basket` | -79.29 | -15.10 | [-8.77, -10.05, -7.18, +7.22, +2.00, -18.83, +0.00, +3.95, -9.17, +6.64, -4.52, +0.00, -4.83, -11.76, -3.55, -10.18, +7.46, -20.92, +28.86, +0.08, +5.83, -4.35, -2.92, +0.33, +6.48, +0.00, -6.38, -5.09, +0.35, -7.38, +0.47, -5.72, -12.13, +0.00, -8.07, -10.63, -0.25, -1.82, -0.02, +1.46, +8.29, +8.81, +7.41, -16.29, +0.00, +0.00, +0.00, +2.30, +5.26, +4.50, +1.28, -14.28, +2.99, +0.97] |

### Pre-Holdout Parameter Perturbation Stability (`±25%` Stride/Warmup)
- `sleeve_10_market_neutral_mom_rev`: base Val PnL `$+884.71`, 20%-neighborhood profitable `100%`, cliff_ratio `-0.18`, spike_overfit=`False`.
- `sleeve_1_cointegration`: base Val PnL `$-4.15`, 20%-neighborhood profitable `0%`, cliff_ratio `-20.58`, spike_overfit=`True`.
- `sleeve_3_adaptive_zscore_mr`: base Val PnL `$+56.41`, 20%-neighborhood profitable `25%`, cliff_ratio `-3.49`, spike_overfit=`True`.

## 5. Single-Shot Out-of-Sample Holdout Results (All 13 Sleeves + 4 Baselines)

| Sleeve ID | Cat | Holdout Net ($) | Gross ($) | Fee ($) | Funding ($) | Slip ($) | Trades | Win % | Sharpe | DSR | Raw p | SPA p | FDR | Holm | Status |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|---|
| `baseline_buy_hold_pair` | baseline | +14.34 | +15.25 | 0.26 | -0.64 | 0.01 | 1 | 100.0% | +1.07 | 0.085 | 0.3466 | 1.0000 | False | False | REJECTED (baseline_benchmark) |
| `baseline_gatev_ssd` | baseline | +31.59 | +38.15 | 5.69 | -0.63 | 0.24 | 19 | 78.9% | +3.17 | 0.240 | 0.1421 | 1.0000 | False | False | REJECTED (baseline_benchmark) |
| `baseline_naive_momentum` | baseline | -25.20 | -13.38 | 11.68 | +0.30 | 0.45 | 39 | 30.8% | -3.45 | 0.003 | 0.8379 | 1.0000 | False | False | REJECTED (baseline_benchmark) |
| `baseline_static_spread` | baseline | +23.03 | +29.62 | 5.68 | -0.67 | 0.24 | 19 | 78.9% | +2.28 | 0.162 | 0.2195 | 1.0000 | False | False | REJECTED (baseline_benchmark) |
| `sleeve_10_market_neutral_mom_rev` | rv | -130.06 | -100.65 | 37.79 | +14.72 | 6.33 | 144 | 53.5% | -0.36 | 0.035 | 0.5362 | 1.0000 | False | False | REJECTED (holdout_net(-130.06) <= 0.00; incremental_vs_baseline(-130.06 <= 31.59)) |
| `sleeve_11_funding_carry_arb` | carry_overlay | +0.00 | +0.00 | 0.00 | +0.00 | 0.00 | 0 | 0.0% | +0.00 | 0.000 | 1.0000 | 1.0000 | False | False | REJECTED (n_trades(0) < 2; holdout_net(0.00) <= 0.00) |
| `sleeve_12_basis_carry` | carry_overlay | +0.00 | +0.00 | 0.00 | +0.00 | 0.00 | 0 | 0.0% | +0.00 | 0.000 | 1.0000 | 1.0000 | False | False | REJECTED (n_trades(0) < 2; holdout_net(0.00) <= 0.00) |
| `sleeve_13_directional_overlay` | directional_overlay | +4.98 | +10.50 | 5.99 | +0.56 | 0.08 | 20 | 35.0% | +0.25 | 0.053 | 0.4838 | 1.0000 | False | False | REJECTED (incremental_vs_baseline(4.98 <= 31.59); sharpe(0.25) < 0.50) |
| `sleeve_1_cointegration` | rv | +15.46 | +25.24 | 9.56 | +0.09 | 0.31 | 32 | 68.8% | +1.64 | 0.117 | 0.3466 | 1.0000 | False | False | REJECTED (incremental_vs_baseline(15.46 <= 31.59); dsr(0.117) < 0.750) |
| `sleeve_2_kalman_pairs` | rv | -104.28 | -95.85 | 6.53 | -1.57 | 0.34 | 22 | 45.5% | -3.99 | 0.002 | 0.9127 | 1.0000 | False | False | REJECTED (holdout_net(-104.28) <= 0.00; incremental_vs_baseline(-104.28 <= 31.59)) |
| `sleeve_3_adaptive_zscore_mr` | rv | +100.22 | +121.82 | 25.50 | +4.73 | 0.83 | 86 | 68.6% | +1.93 | 0.135 | 0.3167 | 0.3289 | False | False | REJECTED (dsr(0.135) < 0.750; bh_fdr_failed(p=0.3167)) |
| `sleeve_4_pca_factor_residual` | rv | -147.91 | -108.40 | 35.54 | -0.38 | 3.58 | 126 | 50.0% | -0.59 | 0.029 | 0.5461 | 1.0000 | False | False | REJECTED (holdout_net(-147.91) <= 0.00; incremental_vs_baseline(-147.91 <= 31.59)) |
| `sleeve_5_ml_pair_selection` | rv | -33.50 | -15.33 | 17.01 | -0.68 | 0.48 | 57 | 61.4% | -1.24 | 0.018 | 0.6459 | 1.0000 | False | False | REJECTED (holdout_net(-33.50) <= 0.00; incremental_vs_baseline(-33.50 <= 31.59)) |
| `sleeve_6_regime_dependent_pairs` | rv | -95.19 | -78.08 | 18.42 | +1.91 | 0.60 | 62 | 64.5% | -2.47 | 0.006 | 0.8180 | 1.0000 | False | False | REJECTED (holdout_net(-95.19) <= 0.00; incremental_vs_baseline(-95.19 <= 31.59)) |
| `sleeve_7_lead_lag_rv` | rv | -141.07 | +5.98 | 142.61 | +0.29 | 4.73 | 476 | 39.1% | -7.20 | 0.000 | 1.0000 | 1.0000 | False | False | REJECTED (holdout_net(-141.07) <= 0.00; incremental_vs_baseline(-141.07 <= 31.59)) |
| `sleeve_8_funding_aware` | rv | -35.96 | +12.90 | 48.78 | +1.71 | 1.78 | 163 | 43.6% | -0.85 | 0.025 | 0.6110 | 1.0000 | False | False | REJECTED (holdout_net(-35.96) <= 0.00; incremental_vs_baseline(-35.96 <= 31.59)) |
| `sleeve_9_multi_asset_basket` | rv | -15.48 | -10.39 | 5.93 | +0.94 | 0.11 | 29 | 41.4% | -1.24 | 0.017 | 0.6509 | 1.0000 | False | False | REJECTED (holdout_net(-15.48) <= 0.00; incremental_vs_baseline(-15.48 <= 31.59)) |

## 6. Cost-Stress Sensitivity (`1.0x / 1.5x / 2.0x / 3.0x`), Bootstrap CIs & Monte Carlo Ruin

| Sleeve ID | 1.0x Net ($) | 1.5x Net ($) | 2.0x Net ($) | 3.0x Net ($) | BE Mult | MC p95 DD (%) | Ruin Prob | Boot Total Ret 95% CI |
|---|---:|---:|---:|---:|---:|---:|---:|---|
| `baseline_buy_hold_pair` | +14.34 | +14.20 | +14.06 | +13.79 | 53.40x | 0.00% | 0.000 | [-0.569%, +1.168%] |
| `baseline_gatev_ssd` | +31.59 | +28.63 | +25.67 | +19.74 | 6.33x | 0.58% | 0.000 | [-0.229%, +0.981%] |
| `baseline_naive_momentum` | -25.20 | -31.27 | -37.33 | -49.46 | -1.08x | 0.62% | 0.000 | [-0.679%, +0.235%] |
| `baseline_static_spread` | +23.03 | +20.07 | +17.11 | +11.19 | 4.89x | 0.68% | 0.000 | [-0.411%, +0.898%] |
| `sleeve_10_market_neutral_mom_rev` | -130.06 | -152.12 | -174.18 | -218.30 | -1.95x | 18.53% | 0.000 | [-22.740%, +19.004%] |
| `sleeve_11_funding_carry_arb` | +0.00 | +0.00 | +0.00 | +0.00 | 0.00x | 0.00% | 0.000 | [+0.000%, +0.000%] |
| `sleeve_12_basis_carry` | +0.00 | +0.00 | +0.00 | +0.00 | 0.00x | 0.00% | 0.000 | [+0.000%, +0.000%] |
| `sleeve_13_directional_overlay` | +4.98 | +1.95 | -1.09 | -7.16 | 1.82x | 0.70% | 0.000 | [-0.887%, +1.189%] |
| `sleeve_1_cointegration` | +15.46 | +10.53 | +5.60 | -4.27 | 2.57x | 0.67% | 0.000 | [-0.474%, +0.716%] |
| `sleeve_2_kalman_pairs` | -104.28 | -107.71 | -111.15 | -118.01 | -14.19x | 2.42% | 0.000 | [-2.578%, +0.458%] |
| `sleeve_3_adaptive_zscore_mr` | +100.22 | +87.06 | +73.89 | +47.56 | 4.81x | 1.57% | 0.000 | [-2.362%, +4.461%] |
| `sleeve_4_pca_factor_residual` | -147.91 | -167.47 | -187.03 | -226.15 | -2.78x | 12.52% | 0.000 | [-18.017%, +14.427%] |
| `sleeve_5_ml_pair_selection` | -33.50 | -42.24 | -50.99 | -68.48 | -0.92x | 1.48% | 0.000 | [-2.017%, +1.237%] |
| `sleeve_6_regime_dependent_pairs` | -95.19 | -104.70 | -114.21 | -133.22 | -4.01x | 3.37% | 0.000 | [-3.277%, +1.077%] |
| `sleeve_7_lead_lag_rv` | -141.07 | -214.73 | -288.40 | -435.74 | 0.04x | 2.36% | 0.000 | [-2.459%, -0.369%] |
| `sleeve_8_funding_aware` | -35.96 | -61.24 | -86.52 | -137.09 | 0.29x | 1.28% | 0.000 | [-2.785%, +2.198%] |
| `sleeve_9_multi_asset_basket` | -15.48 | -18.50 | -21.52 | -27.56 | -1.56x | 0.61% | 0.000 | [-0.894%, +0.555%] |

## 7. Regime-Sliced Holdout Performance & Universe Candidates

- `baseline_buy_hold_pair`: NORMAL_MR: 1tr / $+14.34
- `baseline_gatev_ssd`: CRISIS_JUMP: 4tr / $+21.33, HIGH_VOL: 6tr / $-2.56, LOW_VOL_MR: 1tr / $+4.74, NORMAL_MR: 8tr / $+8.08
- `baseline_naive_momentum`: CRISIS_JUMP: 4tr / $-11.90, HIGH_VOL: 8tr / $-7.34, LOW_VOL_MR: 2tr / $+15.90, NORMAL_MR: 25tr / $-21.86
- `baseline_static_spread`: CRISIS_JUMP: 4tr / $+21.33, HIGH_VOL: 5tr / $+20.80, NORMAL_MR: 10tr / $-19.09
- `sleeve_10_market_neutral_mom_rev`: CORRELATION_BREAKDOWN: 4tr / $+31.00, CRISIS_JUMP: 5tr / $+63.98, HIGH_VOL: 10tr / $-189.47, LOW_VOL_MR: 12tr / $-493.93, NORMAL_MR: 113tr / $+458.35
- `sleeve_13_directional_overlay`: CRISIS_JUMP: 4tr / $+0.79, HIGH_VOL: 1tr / $+0.12, LOW_VOL_MR: 1tr / $-0.88, NORMAL_MR: 14tr / $+4.95
- `sleeve_1_cointegration`: CRISIS_JUMP: 7tr / $+23.61, HIGH_VOL: 3tr / $+2.50, LOW_VOL_MR: 1tr / $+5.32, NORMAL_MR: 21tr / $-15.97
- `sleeve_2_kalman_pairs`: CRISIS_JUMP: 5tr / $-3.21, HIGH_VOL: 6tr / $-9.36, NORMAL_MR: 11tr / $-91.71
- `sleeve_3_adaptive_zscore_mr`: CRISIS_JUMP: 13tr / $+31.80, HIGH_VOL: 10tr / $+17.54, LOW_VOL_MR: 1tr / $-3.57, NORMAL_MR: 62tr / $+54.46
- `sleeve_4_pca_factor_residual`: CRISIS_JUMP: 18tr / $+141.03, HIGH_VOL: 16tr / $-20.50, LOW_VOL_MR: 4tr / $+198.50, NORMAL_MR: 88tr / $-466.93
- `sleeve_5_ml_pair_selection`: CRISIS_JUMP: 8tr / $+12.56, HIGH_VOL: 9tr / $+42.70, NORMAL_MR: 40tr / $-88.75
- `sleeve_6_regime_dependent_pairs`: CRISIS_JUMP: 4tr / $+9.32, HIGH_VOL: 10tr / $+26.78, LOW_VOL_MR: 1tr / $+5.47, NORMAL_MR: 47tr / $-136.76
- `sleeve_7_lead_lag_rv`: CRISIS_JUMP: 17tr / $-10.08, HIGH_VOL: 68tr / $-13.02, LOW_VOL_MR: 22tr / $+5.46, NORMAL_MR: 369tr / $-123.43
- `sleeve_8_funding_aware`: CRISIS_JUMP: 18tr / $+4.97, HIGH_VOL: 29tr / $+1.12, LOW_VOL_MR: 8tr / $+14.71, NORMAL_MR: 108tr / $-56.75
- `sleeve_9_multi_asset_basket`: CRISIS_JUMP: 3tr / $-19.33, HIGH_VOL: 5tr / $-0.67, LOW_VOL_MR: 1tr / $+0.00, NORMAL_MR: 20tr / $+4.52

### Top Universe Discovery Candidates (Causal Snapshot at `as_of_ts_ms`)

| Pair/Basket ID | Score | Coint p | Half-Life (bars) | Min ADV ($) | Funding Carry (bps/hr) | Eligible |
|---|---:|---:|---:|---:|---:|---|
| `XMR-ZEC` | 0.810 | 0.0233 | 88.6 | 29,127,605 | -0.1148 | True |
| `BASKET:BTC-XMR-XRP` | 0.765 | 0.0251 | 107.1 | 29,127,605 | -0.0014 | True |
| `BTC-HYPE` | 0.709 | 0.0342 | 211.6 | 368,228,941 | -0.0107 | True |
| `HYPE-SOL` | 0.612 | 0.0742 | 157.4 | 162,071,393 | -0.0256 | True |
| `HYPE-XRP` | 0.583 | 0.0791 | 178.1 | 72,626,293 | -0.0382 | True |
| `BASKET:BTC-HYPE-ZEC` | 0.576 | 0.0884 | 152.2 | 211,806,418 | +0.0083 | True |
| `BASKET:BTC-HYPE-NEAR` | 0.494 | 0.1124 | 163.6 | 53,817,620 | +0.0100 | True |
| `BASKET:BTC-HYPE-XMR` | 0.366 | 0.2102 | 203.8 | 29,127,605 | +0.0240 | True |
| `BASKET:BTC-ETH-HYPE` | -0.816 | 0.0287 | 323.2 | 368,228,941 | +0.0040 | False |
| `ETH-HYPE` | -0.900 | 0.1702 | 312.8 | 368,228,941 | -0.0001 | False |
| `HYPE-ZEC` | -0.900 | 0.2085 | 159.6 | 211,806,418 | -0.0399 | False |
| `BTC-ETH` | -0.900 | 0.2415 | 281.8 | 633,322,846 | -0.0123 | False |

## 8. Unvarnished Retention / Rejection Summary & M3 Handover

- **Holdout Passed:** `False` (`0` of `13` RV sleeves cleared all locked pre-holdout statistical, multiple-testing, incremental-vs-baseline, cost-stress, and ruin gates).
- **Retained Sleeves:** `NONE (0 retained — honest holdout failure reported without post-hoc threshold relaxation)`.
- **Important Structural Observations:**
  - Historical `pit_store.sqlite` candles prior to the live WS capture window have `mark_px == close_px` (`asset_ctx_snapshots` covers live WS capture only), meaning `sleeve_12_basis_carry` has zero historical mark-oracle divergence outside live WS capture.
  - `sleeves.py` evaluates top `max_coins=8` by trailing 24h notional volume (`BTC..XMR`), where funding differentials are tighter than peripheral alts.
  - All results are disclosed verbatim without hiding zero-trade, negative-P&L, or rejected sleeves (`R7` honesty standard).

*Machine-readable full payload: `data/hyperliquid_rv/tournament_results.json` (criteria hash `3aa9e603555b1345dd8c5a73e2c202df47175b1cb14ae17aafeb1a384ac7f78e`).*
