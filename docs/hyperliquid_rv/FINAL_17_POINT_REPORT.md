# Hyperliquid Pairs-Trading & Relative-Value System (`hyperliquid_rv`) — 17-Point Final Report

**Report Date:** `2026-11-20 UTC`  
**Operating Mode:** `testnet_shadow` (`live_trading_enabled: false`, `networks.mainnet.read_only: true`)  
**Workspace:** `C:\Users\Anton\source\repos\Dominus`  
**Integrity Standard:** All empirical data, negative holdout outcomes, adversarial findings, and live soak telemetry are reported verbatim without fabrication or selective omission.

---

## 1. Executive Summary & System Overview

The `hyperliquid_rv` project delivers a complete, pure Python 3.12 standard-library pairs-trading and relative-value research, validation, risk, execution, ledger, and operational monitoring system isolated under `src/hyperliquid_rv/`, `scripts/hyperliquid_rv/`, `config/hyperliquid_rv_config.json`, `tests/hyperliquid_rv/`, and `docs/hyperliquid_rv/`.

Across Milestones M1 through M6:
- **Engineering & Risk Certification:** All core modules — exchange specs (`5`-sig-fig / `szDecimals` precision, `marginTables`, `2/3 MM` backstop liquidation), PIT SQLite + WS ingestion (`426,104` candles, `151,235` funding rows across `35` coins), realistic L2/funding/fee simulator, capital/compounding optimizer (`$250–$5,000`), portfolio risk circuit breakers (`RUNNING`/`DEGRADED`/`HALTED`), legging state machine, SHA-256 hash-chained journal, reconciliation, and bounded soak telemetry — are implemented and verified, with `49/49` M5 adversarial audit findings and `20/20` M6 Phase 2 Tier 5 white-box adversarial findings (`BUG-1`..`BUG-9` and `T5-2-01`..`T5-2-10`) plus Challenger gap-check remediations resolved (`0` open Critical/High).
- **Alpha Validation Outcome:** Under strict zero-leakage pre-holdout acceptance gates (`pre_holdout_criteria_hash = 3aa9e603555b1345dd8c5a73e2c202df47175b1cb14ae17aafeb1a384ac7f78e`), **none** of the 13 candidate relative-value sleeves cleared all statistical and out-of-sample cost-adjusted gates (`holdout_passed = false`, `retained_sleeves = []`, portfolio Hansen `spa_pvalue = 0.9526`, `pbo = 0.8667`).
- **Live Safety & Soak Outcome:** Live mainnet trading remains strictly disabled (`live_trading_enabled: false`, `mainnet_exchange_calls: 0`). In Milestone M7, the pure-Python 3.12 stdlib `secp256k1` `SignerProtocol` (`Secp256k1Signer` / `HyperliquidEnvSigner`) and Testnet signer wiring across `config.py`, `runtime/engine.py`, `run_shadow_testnet.py`, and `ops_cli.py` are implemented and verified (unit + loopback E2E). Meanwhile, the recorded `2026-11-20 UTC` 15-step read-only Mainnet + Testnet shadow soak (`data/hyperliquid_rv/soak_results.json`) completed (`status = "COMPLETE"`, `0` health alerts, `testnet_execution_mode = "read_only_unprovisioned"`), exposing real Testnet vs Mainnet liquidity divergence (`1.09%` of Mainnet top-5 L2 depth, `98.80 bps` mid divergence) while refusing to fabricate fills without provisioned Testnet credentials; live authenticated Testnet `/exchange` soak execution remains pending operator provisioning of `HL_TESTNET_SECRET_KEY` and `HL_TESTNET_ACCOUNT_ADDRESS`.

---

## 2. Gemini Reference Material Audit & Academic Literature Baseline

As documented in `docs/hyperliquid_rv/GEMINI_RESEARCH_AUDIT.md`, the external reference link (`https://share.gemini.google/k6BAZeTMLEEu`) was independently probed on `2026-11-19 UTC` across three channels and verified **INACCESSIBLE (Auth-Walled / Unretrieved)**:
- **Direct HTTP (`urllib`):** Returned `HTTP 301` redirect to `https://gemini.google.com/share/17e3600bf01f`, resolving to a `961,827`-byte Google Sign-In HTML shell with `AF_BLOCKS_COUNT = 0`, `Sign in` (`3` hits), `accounts.google.com`, and zero conversation payload.
- **Headless Browser (`msedge.exe --headless --dump-dom`):** Rendered `1,267,278` bytes of DOM containing only `4` visible text lines (`Gemini - direct access to Google AI`, `Sign in`, `Sign in`, `Google apps`).
- **External & Repository Scans:** `0` indexed conversation hits externally and `0` matches across `650` files in `C:\Users\Anton\source\repos\Dominus`.

Zero contents were invented from the inaccessible URL; an export request (`.md`, `.txt`, or `.pdf`) was logged for the operator. Instead, research and modeling were anchored strictly to primary academic and Hyperliquid microstructure literature: Gatev et al. (2006) SSD, Vidyamurthy (2004) Engle-Granger/Johansen, Bertram (2010) & Leung/Li (2015) Ornstein-Uhlenbeck bounds, Elliott et al. (2005) & Montana et al. (2009) Joseph-form Kalman filters, Avellaneda & Lee (2010) causal PCA residuals, Fil & Kristoufek (2020) & Tadi/Kortvelyesi (2021) crypto cointegration/tail risk, Hamilton (1989) forward HMM, Barndorff-Nielsen & Shephard (2004/2006) & Huang/Tauchen (2005) bipower jump tests, Ackerer/Hugonnier/Jermann (2024/2025) perpetual basis, White (2000)/Hansen (2005) SPA, Bailey & López de Prado (2014/2018) DSR/CPCV/PBO, and Thorp/MacLean/Ziemba Fractional Kelly & anti-martingale theory.

---

## 3. Infrastructure Inspection, Non-Interference & Repository Isolation

Per Requirement R1 and Decision `D-010`/`D-013`, the new system reuses repository governance patterns (`PermissionGate`, `CrossPlatformFileLock`, pure stdlib HTTP/JSON) while preserving absolute isolation from Polymarket/PAA production systems:
- **Zero Protected-File Edits:** `0` of the `16` protected files in `config/paa_autonomy_config.json` were touched.
- **Zero Forbidden Diff Patterns:** `PermissionGate().inspect_candidate_diff(...)` enforces zero additions of forbidden credential or raw transaction patterns, and all environment keys use isolated `HL_TESTNET_SECRET_KEY`, `HL_TESTNET_ACCOUNT_ADDRESS`, `HL_SECRET_KEY`, and `HL_ACCOUNT_ADDRESS`.
- **Zero Polymarket Interference:** `src/polymarket_research/`, `tests/test_*.py`, `data/polymarket/`, and remote `kraken-finland` services (including `polymarket-cross-venue-shadow.service`) remain completely untouched.
- **Pure Python 3.12 Stdlib Core:** Verified by AST inspection (`test_m5_pure_python_stdlib_ast_check`), ensuring both `"C:\Program Files\LibreOffice\program\python.exe"` (`3.12.14`) and `.\.venv\Scripts\python.exe` (`3.12.10`) run identically with zero external runtime dependencies in core trading/risk/ledger modules.

---

## 4. Hyperliquid Exchange Specifications, Precision & Market Microstructure

Exchange rules verified against live Hyperliquid `/info` endpoints (`config/hyperliquid_rv_config.json` and `src/hyperliquid_rv/exchange/specs.py`):
- **Universe & Filtering:** `235` listed / `179` active core Mainnet perps (`127 >= $100k/day`, `57 >= $1M/day`) vs `213` listed / `159` active Testnet perps (`4 >= $100k/day`). Filters exclude `isDelisted` contracts, enforce `onlyIsolated` (`XTEN`), handle sparse `spotMetaAndAssetCtxs.universe[i].index`, and map HIP-3 `perpDexs` offsets (`100000 + perp_dex_index * 10000 + idx`).
- **Tier 0 Fee Schedule:** Perps incur a **`1.5 bps` (`0.00015`) maker fee** (fee, NOT a rebate) and **`4.5 bps` (`0.00045`) taker fee**; spot incurs `4.0 bps` maker / `7.0 bps` taker. Consequently, a 2-leg perp pair round-trip (`4` leg executions) costs `6.0 bps` per-leg notional (`3.0 bps` gross pair) all-`Alo`, `12.0 bps` (`6.0 bps` gross) mixed, and `18.0 bps` (`9.0 bps` gross) all-taker before spread, slippage, and funding.
- **Precision, Min Notional & Liquidation:** Exact `Decimal` rounding enforces `<= 5` significant figures and `<= (6 - szDecimals)` perp / `(8 - szDecimals)` spot decimal places, with `$10.00` minimum order notional (exempting exact closing `reduceOnly` orders). Margin follows `MMF = 1 / (2 * maxLeverage_tier)` with Hyperliquid's `2/3 MM` backstop liquidation threshold forfeiting maintenance margin and seizing shared cross-margin collateral.
- **Hourly Funding:** Settles every `1h` at `1/8` of `P_avg + clamp(0.0001 - P_avg, -0.0005, +0.0005)` against oracle price (`$20k` BTC/ETH, `$6k` alts impact notional, `4%/hr` cap).

---

## 5. Point-In-Time Data Collection, WebSocket Capture & Data Quality

As recorded in `data/hyperliquid_rv/manifest.json` (`2026-11-19T17:43:12Z` to `17:51:29Z`), `scripts/hyperliquid_rv/collect_data.py` constructed a causal SQLite PIT store (`data/hyperliquid_rv/pit_store.sqlite`) across `35` liquid Hyperliquid perps (`BTC, ETH, HYPE, ZEC, SOL, XRP, NEAR, XMR, PUMP, LIT, VVV, kPEPE, ENA, UNI, AAVE, ASTER, WLD, AVAX, MON, SKY, JUP, DOGE, LINK, PAXG, ZRO, INJ, CRV, TRUMP, STRK, SUI, ADA, XPL, LTC, FARTCOIN, INIT`):
- **Candle Coverage (`4` intervals: `15m`, `1h`, `4h`, `1d`):** `426,104` total candles stored (`15m`: `175,147`, `1h`: `151,235`, `4h`: `76,453`, `1d`: `23,269`).
- **Funding & Snapshots:** `151,235` hourly `funding_history` rows, `2,624` `asset_ctx_snapshots`, `419` `l2_snapshots`, and `35` `asset_specs`.
- **WebSocket Live Capture:** Captured `1,473` frames (`106` subscription responses, `139` `l2Book`, `297` `trades`, `928` `activeAssetCtx`, `2` `allMids`, `1` `pong`) using `open_timeout >= 20s` and `compression=None`.
- **Data Quality Verification:** `ws_quality.is_healthy = true` (`stale_coins = []`, `seq_gaps = []`, `crossed_books = []`, `max_clock_skew_ms = 824`), and `pit_quality["1h"].is_healthy = true` (`max_clock_skew_ms = 185`).

---

## 6. Dynamic Pair & Multi-Leg Basket Discovery

`src/hyperliquid_rv/research/universe.py` implements point-in-time universe screening and transparent quantitative scoring comparing two-asset pairs against multi-leg relative-value baskets:
- **Eligibility Filtering:** Enforces trailing 24h notional volume (`>= $100k/day` base, top `max_coins = 8` by trailing 24h ADV for tournament sleeves), open interest, spread bounds, listing history, and exclusions for delisted or isolated-only assets.
- **Pairs vs. Multi-Leg Baskets:** Evaluated 2-leg cointegrated/Kalman/adaptive pairs alongside multi-asset sector/factor baskets (`sleeve_9_multi_asset_basket`, `sleeve_4_pca_factor_residual`). Empirically, under small-account `$10` per-leg minimum notional rules, multi-leg baskets (`6`-leg) incur higher cumulative fee drag (`18–36 bps` round-trip) and are structurally blocked below `$500` account equity under a `20%` per-basket exposure cap (`$50 / 6 = $8.33/leg < $10.00`).

---

## 7. Statistical, Regime, Hedge-Ratio & Cost-Aware Backtest Engine

The M2 research engine (`src/hyperliquid_rv/research/{stats,regimes,sleeves,backtest_sim}.py`) provides purely causal point-in-time analytics:
- **Statistical & Hedge-Ratio Estimators:** Engle-Granger cointegration, Johansen trace test, ADF/KPSS stationarity, Hurst exponent, Ornstein-Uhlenbeck half-life, OLS/TLS/rolling hedge ratios, Joseph-form Kalman filter (`sleeve_2`), causal PCA eigenportfolio residuals (`sleeve_4`), and Bayesian/GBT pair scoring (`sleeve_5`).
- **Regime Detection (`regimes.py`):** Forward-filtered Hamilton HMM (`2`-state), Barndorff-Nielsen-Shephard bipower jump detector (`Z_J,t`), and rolling correlation-breakdown flags.
- **Cost & Margin Simulator (`backtest_sim.py`):** Applies `1-bar` execution delay (`delay_bars = 1`), Tier 0 `Alo` (`1.5 bps`) / `Ioc` (`4.5 bps`) fees, L2 bid-ask spread and depth impact, hourly funding cashflows across multi-hour gaps (`R6-06`), partial fills, tick/lot quantization, `$10` min notional enforcement, and `2/3 MM` cross/isolated liquidation checks.

---

## 8. Zero-Leakage Validation Framework & Locked Pre-Holdout Criteria

Before evaluating the sealed holdout split, M2 locked objective minimum acceptance thresholds (`pre_holdout_criteria_hash = 3aa9e603555b1345dd8c5a73e2c202df47175b1cb14ae17aafeb1a384ac7f78e`) on the `4,321`-bar `1h` panel (`2026-05-23 16:00 UTC` to `2026-11-19 16:00 UTC`, `$1,000` notional, `$10,000` reference equity, `seed = 42`):
- **Chronological Purged & Embargoed Splits:** `train[0..2375]`, purge/embargo `12` bars (`6+6`), `val[2388..3455]`, purge/embargo `12` bars, `holdout[3468..4320]` (`853` observations = `35.54` days); `54` WFO folds over `[0..3431]`.
- **Locked Holdout Thresholds:** `min_oos_bars = 30`, `min_oos_net_pnl_usd = 0.0`, `min_oos_sharpe = 0.5`, `min_holdout_net_pnl_usd = 0.0`, `min_holdout_sharpe = 0.25`, `min_holdout_trades = 2`, `min_incremental_vs_baseline_usd = 0.0`, `min_dsr = 0.75`, `max_bh_fdr_alpha = 0.1`, `max_spa_pvalue = 0.1`, `max_pbo = 0.5`, `max_ruin_probability = 0.1`, `min_param_20pct_profitable_frac = 0.5`, and `require_survives_1_5x_cost = true`.

---

## 9. Strategy Tournament Results (13 Candidate Sleeves vs 4 Baselines)

From `docs/hyperliquid_rv/TOURNAMENT_REPORT.md` and `data/hyperliquid_rv/tournament_results.json`, **zero sleeves passed holdout validation** (`holdout_passed = false`, `retained_sleeves = []`, `baseline_benchmark_id = "baseline_gatev_ssd"`, portfolio `spa_pvalue = 0.9526`, holdout CPCV `pbo = 0.8667`, `0/13` passed BH-FDR or Holm):

| Sleeve / Baseline ID | Train Net ($) | Val Net ($) | Holdout Net ($) | Fee ($) | Fund ($) | Slip ($) | Trades | Win % | Sharpe | DSR | SPA p | 1.5x Net ($) | MC p95 DD% |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `baseline_buy_hold_pair` | -34.22 | -8.39 | +14.34 | 0.26 | -0.64 | 0.01 | 1 | 100.0% | +1.07 | 0.085 | 1.0000 | +14.20 | 0.00% |
| `baseline_gatev_ssd` | -100.23 | -6.40 | +31.59 | 5.69 | -0.63 | 0.24 | 19 | 78.9% | +3.17 | 0.240 | 1.0000 | +28.63 | 0.58% |
| `baseline_naive_momentum` | -29.47 | -7.17 | -25.20 | 11.68 | +0.30 | 0.45 | 39 | 30.8% | -3.45 | 0.003 | 1.0000 | -31.27 | 0.62% |
| `baseline_static_spread` | -118.03 | -1.11 | +23.03 | 5.68 | -0.67 | 0.24 | 19 | 78.9% | +2.28 | 0.162 | 1.0000 | +20.07 | 0.68% |
| `sleeve_1_cointegration` | +240.48 | +36.67 | +15.46 | 9.56 | +0.09 | 0.31 | 32 | 68.8% | +1.64 | 0.117 | 1.0000 | +10.53 | 0.67% |
| `sleeve_2_kalman_pairs` | -70.50 | -11.18 | -104.28 | 6.53 | -1.57 | 0.34 | 22 | 45.5% | -3.99 | 0.002 | 1.0000 | -107.71 | 2.42% |
| `sleeve_3_adaptive_zscore_mr` | -336.79 | +121.05 | +100.22 | 25.50 | +4.73 | 0.83 | 86 | 68.6% | +1.93 | 0.135 | 0.3289 | +87.06 | 1.57% |
| `sleeve_4_pca_factor_residual` | -2381.96 | -2044.06 | -147.91 | 35.54 | -0.38 | 3.58 | 126 | 50.0% | -0.59 | 0.029 | 1.0000 | -167.47 | 12.52% |
| `sleeve_5_ml_pair_selection` | -223.22 | -105.25 | -33.50 | 17.01 | -0.68 | 0.48 | 57 | 61.4% | -1.24 | 0.018 | 1.0000 | -42.24 | 1.48% |
| `sleeve_6_regime_dependent_pairs` | -13.33 | -170.75 | -95.19 | 18.42 | +1.91 | 0.60 | 62 | 64.5% | -2.47 | 0.006 | 1.0000 | -104.70 | 3.37% |
| `sleeve_7_lead_lag_rv` | -199.41 | -178.68 | -141.07 | 142.61 | +0.29 | 4.73 | 476 | 39.1% | -7.20 | 0.000 | 1.0000 | -214.73 | 2.36% |
| `sleeve_8_funding_aware` | -328.82 | -171.03 | -35.96 | 48.78 | +1.71 | 1.78 | 163 | 43.6% | -0.85 | 0.025 | 1.0000 | -61.24 | 1.28% |
| `sleeve_9_multi_asset_basket` | -79.29 | -15.10 | -15.48 | 5.93 | +0.94 | 0.11 | 29 | 41.4% | -1.24 | 0.017 | 1.0000 | -18.50 | 0.61% |
| `sleeve_10_market_neutral_mom_rev` | +583.60 | +1257.06 | -130.06 | 37.79 | +14.72 | 6.33 | 144 | 53.5% | -0.36 | 0.035 | 1.0000 | -152.12 | 18.53% |
| `sleeve_11_funding_carry_arb` | -88.08 | +0.00 | +0.00 | 0.00 | +0.00 | 0.00 | 0 | 0.0% | +0.00 | 0.000 | 1.0000 | +0.00 | 0.00% |
| `sleeve_12_basis_carry` | -15.20 | +0.00 | +0.00 | 0.00 | +0.00 | 0.00 | 0 | 0.0% | +0.00 | 0.000 | 1.0000 | +0.00 | 0.00% |
| `sleeve_13_directional_overlay` | -145.03 | -1.88 | +4.98 | 5.99 | +0.56 | 0.08 | 20 | 35.0% | +0.25 | 0.053 | 1.0000 | +1.95 | 0.70% |

Notably, even `sleeve_3_adaptive_zscore_mr` (`+$100.22` holdout) failed Train (`-$336.79`), WFO sum (`-$573.93`), `spike_overfit = true`, `DSR = 0.135 < 0.75`, `SPA p = 0.3289`, and `BH-FDR p = 0.3167`. Historical `pit_store.sqlite` bars before live WS capture also have `mark_px == close_px`, explaining `0` validation/holdout trades in `sleeve_12_basis_carry`.

---

## 10. Capital, Leverage & Compounding Study ($250 to $5,000)

From `docs/hyperliquid_rv/CAPITAL_AND_LEVERAGE_STUDY.md` and `data/hyperliquid_rv/compounding_study.json` (`90`-day horizon, `150` paths, `seed = 42`, `anti_martingale_verified = true`):
- **Break-Even Edge (`12h` hold, `45 bps` vol, `1.5x` lev):** `3.35 bps` gross pair edge (`alo_maker_2leg`), `7.15 bps` (`mixed_alo_ioc_2leg`), and `11.65 bps` (`ioc_taker_2leg`).
- **Minimum Viable Capital:** **`$250.00` bare minimum** (single 2-leg pair; `$10/leg` blocks `6`-leg baskets under `20%` cap) and **`$500.00` practical recommended minimum** for diversification.
- **Track A (Empirical 13-RV-Sleeve Holdout Pool, `1,217` trades, `-4.79 bps/trade`):** Confirming M2 failure, deploying the unretained M2 pool loses money (`-95.28%` median CAGR, **`84.67%` ruin probability** across `$500–$5,000`, `57.54%` P95 max DD; `$250` skipped `23.19%` of trades due to `$10` min notional, ending at `$133.26` median).
- **Track B (Conditional Parametric Scenarios assuming a validated edge):**
  - **Conservative (`1.0x` lev, `0.15` Kelly, `2` pairs, `8.0 bps` cond. edge):** `+21.03%` median CAGR, `4.01%` median / `7.33%` P95 max DD, `0.00%` ruin (`$250 -> $262.05`, `$1,000 -> $1,048.18`, `$5,000 -> $5,240.91`).
  - **Base (`2.0x` lev, `0.25` Kelly, `3` pairs, `11.5 bps` cond. edge):** `+52.86%` median CAGR, `15.31%` median / `23.39%` P95 max DD, `0.00%` ruin (`$250 -> $277.58`, `$1,000 -> $1,110.31`, `$5,000 -> $5,551.55`).
  - **Aggressive (`4.0x` lev, `0.50` Kelly, `4` pairs, `14.0 bps` cond. edge):** **`-77.36%` median CAGR**, `38.85%` median / `48.70%` P95 max DD, `0.67%` ruin (`$250 -> $173.32`, `$5,000 -> $3,466.45`) as `5.5% * 4.5 * 75 bps = 18.56 bps/trade` jump drag overwhelms edge.
- **Simultaneous Leg-Loss & `4.0x` Spread Divergence Stress:** `1.0x` suffers `84.67%` ruin at `$1k/$5k`, `2.0x` reaches **`100.00%` ruin**, `5.0x` triggers `14.67%` liquidations, and `10.0x` hits `100.00%` ruin with **`54.00%` backstop liquidation rate**.

---

## 11. Production Execution State Machine, Ledger & Portfolio Risk Architecture

Engineering components (`src/hyperliquid_rv/{execution,ledger,portfolio,runtime}/`) enforce strict invariants:
- **Execution, Pure-Python Signing & Legging Recovery (`exchange/{signer,client}.py`, `executor.py`, `state_machine.py`):** Pure-Python 3.12 stdlib Jacobian `secp256k1` (RFC 6979 + EIP-2 low-`s` + `ecrecover` + EIP-712 `PhantomAgent`) `SignerProtocol` implementation (`Secp256k1Signer` / `HyperliquidEnvSigner`) supporting both Master EOA and API/Agent wallets, wired into `config.py`, `runtime/engine.py`, `run_shadow_testnet.py`, and `ops_cli.py` (`PAA_SIGNING_DISABLED=1`-gated); deterministic `cloid` generation (`make_cloid`), `INIT -> LEG1_SUBMITTED -> LEG1_FILLED -> HEDGING -> HEDGED -> EXITING -> FLAT` transitions with explicit `IMBALANCED` / `UNWINDING` / `FAILED` repair, `reduce_only` exits, `Alo` reject fallback, `1,200 wt/min` REST budgeter, and `_validate_exchange_url_safe` forbidding Mainnet `/exchange`.
- **Double-Entry SHA-256 Ledger (`journal.py`, `accounting.py`, `reconciler.py`):** Hash-chained JSONL journal (`GENESIS_HASH` root) with cross-platform file locking, double-entry realized/unrealized/funding/fee conservation, deterministic replay (`ops_cli.py replay`), and exchange reconciliation (`MATCH` / `DRIFT` / `CRITICAL_MISMATCH`) blocking `ops_cli.py resume` on mismatch.
- **Portfolio Risk Manager (`risk_manager.py`):** Enforces gross/net/pair/asset/cross-pair correlation, funding bleed, margin utilization, `2/3 MM` liquidation proximity, liquidity collapse, spread divergence, regime shift, outage circuit breakers, and strict anti-martingale invariants.

---

## 12. Independent Adversarial Audit & Remediation Summary

As documented in `docs/hyperliquid_rv/ADVERSARIAL_AUDIT_REPORT.md`, Milestone M5 audited the entire codebase independently across research, execution, risk, accounting, and runtime boundaries:
- **Findings Resolved (`49` total, `0` open):** `7` Critical (`7` resolved, `0` open), `21` High (`21` resolved, `0` open), `16` Medium (`15` resolved + `1` explicitly accepted `R6-14` mitigated by `match_min` and `NET_BETA_LIMIT`, `0` open), and `5` Low (`5` resolved, `0` open).
- **Reproducible Coverage:** All `49` M5 findings and deterministic live PIT store replay are covered by `19` dedicated regression tests in `tests/hyperliquid_rv/test_adversarial_and_replay.py`, verifying `M5-EX-01`..`M5-LR-01`, `R6-01`..`R6-20`, `PF-01`..`PF-19`, and pure stdlib AST compliance.
- **Phase 2 Tier 5 White-Box Adversarial Hardening (`20/20` Confirmed Bugs + Challenger Gap-Check Remediations Resolved):** Independent dual-track white-box auditing probed runtime/execution/ledger/exchange/data/CLI (`BUG-1`..`BUG-9`) and research/portfolio/risk/config/parity (`T5-2-01`..`T5-2-10`), resolving all `20` confirmed edge-case defects plus subsequent Challenger gap-check findings (transactional testnet book validation, single-step/final-step & outage emergency flatten, `SOAK_TRADE` journal resume replay, `.env` account forwarding, HIP-3/spot fee scaling in `build_trade_thesis`, canonical `spot:{coin}` reconciliation keying with legacy single-key compatibility, `tid=0`/empty-or-`None` `closedPnl`/withdrawal namespacing, isolated mainnet metadata fallback, cold-start spot seeding, strict `margin_mode` allowlist across sizing/risk/signals/executor, zero-size `TradeThesis` rejection, isolated liquidation collateral accounting, pre-holdout `discover_candidates` isolation, PCA `factor_alphas` subtraction, exact-close `maker_fill_prob` quantized min-notional protection, causal `as_of_ts_ms` pre-check in regimes, finite validation in Kalman init/`restore_state` and HMM filters, and corrupt/malformed tournament JSON handling) under `50` deterministic regression tests in `tests/hyperliquid_rv/e2e/test_e2e_tier5_adversarial.py`.

---

## 13. Bounded Live Mainnet-Shadow & Testnet Soak Execution Results

A real bounded 15-step dual-network soak was executed locally on `2026-11-20 UTC` against live Hyperliquid Mainnet `/info` (`https://api.hyperliquid.xyz/info`) and live Hyperliquid Testnet `/info` (`https://api.hyperliquid-testnet.xyz/info`) via `scripts/hyperliquid_rv/run_shadow_testnet.py` (`data/hyperliquid_rv/soak_results.json`):
- **Execution Configuration:** `--network testnet_shadow --max-steps 15 --min-observations 10 --step-interval-sec 1.0 --coins ETH,SOL --notional-usd 25.0`.
- **Completeness & Safety Invariants:**
  - `status`: **`"COMPLETE"`** (`observations_count = 15`, `min_observations = 10`, `health_alerts = 0`, `historical_fixture_mode = false`).
  - `mainnet_exchange_calls`: **`0`** (`live_trading_enabled = false`, `mainnet_read_only = true`).
  - `journal_head_hash`: `89abba2b70abccdbcffa836d3d2020548625b4021c8fcd48da175f58a11c47d2`.
- **Three-Mode Testnet Execution Status:** The pure-Python `secp256k1` `SignerProtocol` adapter and Testnet signer wiring are now built into the core (`exchange/signer.py`, `config.py`, `runtime/engine.py`, `run_shadow_testnet.py`, `ops_cli.py`); during the `2026-11-20 UTC` 15-step soak (`data/hyperliquid_rv/soak_results.json`), `testnet_credentials_provisioned = false` because `HL_TESTNET_ACCOUNT_ADDRESS` and `HL_TESTNET_SECRET_KEY` were unprovisioned, so the engine entered `testnet_execution_mode = "read_only_unprovisioned"` (`trades_executed = 0`, `testnet_order_submission_status = "pending_operator_credential_provisioning (no fabricated testnet fills)"`). Live authenticated Testnet `/exchange` soak execution remains pending operator credential provisioning. Separately, real `Secp256k1Signer` EIP-712 signing, authenticated `/exchange` round-trips, `partial_fill` handling, and `http_429`/`http_500` recovery were verified against `MockHyperliquidServer` in loopback mode (`loopback_mock`).

---

## 14. Three-Way Discrepancy Telemetry (Theoretical vs Simulated vs Testnet)

From `data/hyperliquid_rv/soak_results.json` (15 live `ETH`/`SOL` L2 observations), the three-way comparison highlights real-world execution friction and Mainnet-vs-Testnet market structure divergence:
- **Theoretical Shadow (`0` fee, `0` slippage, mid-price MTM):** `pnl_usd = +$0.002027`, `fees_usd = $0.0000`, `slippage_bps = 0.0`, `avg_mainnet_bbo_spread_bps = 0.8751 bps`, `avg_mainnet_rest_latency_ms = 409.42 ms`.
- **Simulated Shadow (L2 BBO + depth impact + `4.5 bps` Tier 0 taker fee):** `pnl_usd = -$0.057670`, `fees_usd = $0.0225`, `slippage_bps = 2.4793 bps` (`simulated_vs_theoretical_usd = -$0.059697`). Even over a 15-second shadow window, taker fees + BBO spread flipped theoretical `+0.002` USD into net `-0.058` USD.
- **Testnet Observation (`read_only_unprovisioned`, `/info` live comparison):** `pnl_usd = $0.0`, `trades_count = 0`, `slippage_gap_bps = 0.0`, `avg_testnet_rest_latency_ms = 313.636 ms`, `avg_testnet_bbo_spread_bps = 2.7485 bps` (`3.14x` Mainnet spread), `avg_abs_mid_divergence_bps = 98.7989 bps`, and `avg_testnet_to_mainnet_depth_ratio = 0.010879` (`1.09%` of Mainnet top-5 L2 depth). This empirically confirms that Hyperliquid Testnet is valid for plumbing/API verification only and never proves live Mainnet profitability.

---

## 15. Automated Verification & Opaque-Box E2E Test Suite Coverage

All unit, adversarial, opaque-box E2E, and repository regression suites execute locally on Windows using stdlib `unittest` across both Python runtimes (`"C:\Program Files\LibreOffice\program\python.exe"` `3.12.14` and `.\.venv\Scripts\python.exe` `3.12.10`):
- **Unit & Adversarial Suites (`tests/hyperliquid_rv/test_*.py`):** `203` tests across `9` modules (`186` M1–M6 baseline tests across `7` modules + `11` M7 `secp256k1`/EIP-712/Testnet-signer tests in `test_signer.py` + `6` concurrent Phase 2 alpha tests in `test_phase2_alpha_sleeves.py`).
- **Strict Opaque-Box & Tier 5 Adversarial E2E Suite (`HL_RV_E2E_STRICT=1`, `tests/hyperliquid_rv/e2e/`):** `272` tests total (`222` tests across Tiers 1–4 + `50` Tier 5 white-box adversarial & bug-regression tests in `test_e2e_tier5_adversarial.py`; `0` skips, `0` failures, `0` errors) covering F-01 through F-17, including all `21` previously M6-gated E2E tests (`run_shadow_testnet.py`, `ops_cli.py`, `RUNBOOK.md`, `FINAL_17_POINT_REPORT.md`, `config/hyperliquid_rv_config.json`). Combined with the `203` unit & adversarial tests, the full `tests/hyperliquid_rv` suite executes `475` tests cleanly (`0` failures, `0` errors, `0` skips).
- **Polymarket & PAA Non-Regression Suite:** `35` tests (`tests/test_phase0_reliability_fixes.py`, `tests/test_paa_autonomy_os.py`, `tests/test_directional_alpha_validation.py`), `0` regressions, and `PermissionGate().inspect_candidate_diff(...) == (True, [])` with `0/16` protected files modified.

---

## 16. Operational Readiness, Key Hygiene & Objective Regulatory/Account/Host Disclosures

The complete operational package (`config/hyperliquid_rv_config.json`, `docs/hyperliquid_rv/RUNBOOK.md`, `scripts/hyperliquid_rv/ops_cli.py`, `scripts/hyperliquid_rv/run_shadow_testnet.py`) enforces the following verified boundaries without imposing unauthorized trading blocks:
- **Live Trading Disabled by Default:** `config/hyperliquid_rv_config.json` sets `live_trading_enabled: false`, `require_explicit_mainnet_authorization: true`, and `networks.mainnet.read_only: true`. `validate_config()` rejects unlocking mainnet without explicit operator authorization, and `resolve_credentials(cfg, network="mainnet")` strips `HL_SECRET_KEY` while live trading is disabled.
- **Jurisdiction Gate (`CA-ON`) & Anti-Spoofing (`D-008`):** Operations comply with `CA-ON` (`ontario_restriction_enforced: true`, `jurisdiction_compliance_gate: "RESTRICTED_NEW_LIVE_ACTIVATION_REQUIRES_ELIGIBLE_OPERATOR_APPROVAL"`). Per `LIVE_TRADING_MANDATE.md`, VPNs, residential proxies, or geolocation spoofing are strictly prohibited. Public read-only market data access is separated from venue onboarding eligibility and live trading authorization; this report discloses the `CA-ON` restriction factually without independently imposing unauthorized restrictions.
- **Tier 0 Approved Accounts & Host Constraints (`D-010`, `D-013`):** The Tier 0 `LIVE_TRADING_MANDATE.md` authorizes live trading exclusively on Polymarket (`0x013A2474454fBd8738cff6a7f204eF1bc377F4e9`); Hyperliquid is not currently an authorized live venue in Tier 0. Production host `kraken-finland` (`europe-north1-b`, `3,907 MiB` RAM, `MemorySwapMax=0B`) is permanently dedicated to Polymarket (`polymarket-cross-venue-shadow.service` passive `168h` `Stage G`), so all `hyperliquid_rv` execution and tests run exclusively on local Windows.

---

## 17. Final Viability Classification & Recommended Next Steps

**Viability Classification:** **`Promising but insufficiently validated`**

**Justification:**
- Engineering, execution, pure-Python `secp256k1` signing, ledger, risk, and adversarial audit readiness (`49/49` M5 findings + `20/20` Tier 5 bugs + Challenger gap-check remediations resolved, `203/203` unit/adversarial tests incl. `11/11` M7 signer vector & wiring tests and `6/6` concurrent Phase 2 alpha tests, `272/272` strict E2E tests including `50/50` Tier 5 adversarial tests, `475/475` total `hyperliquid_rv` tests, live Mainnet/Testnet shadow telemetry operational) are mature and reliable.
- However, statistical and alpha validation did **not** pass the locked pre-holdout gates (`holdout_passed = false`, `0/13` sleeves retained, `pbo = 0.8667`, `spa_pvalue = 0.9526`), `https://share.gemini.google/k6BAZeTMLEEu` remains auth-walled/unretrieved, and live authenticated Testnet `/exchange` soak execution now awaits only operator provisioning of `HL_TESTNET_ACCOUNT_ADDRESS` / `HL_TESTNET_SECRET_KEY` (the `secp256k1` `SignerProtocol` adapter is implemented and verified).

**Recommended Next Steps (Prioritized):**
- **Step 1 — Reference Export:** Supply an unauthenticated export (`.md`/`.txt`/`.pdf`) of `https://share.gemini.google/k6BAZeTMLEEu` if proprietary sleeve hypotheses should be benchmarked under the locked M2 validation framework.
- **Step 2 — Maker-First Alpha Research:** Research lower-turnover, maker-first (`Alo`) structural relative-value or funding/basis carry signals on higher-frequency WebSocket L2/mark/oracle snapshots (where `mark_px != close_px` and round-trip fee drag is `<= 3.0 bps` gross pair rather than taker `9.0 bps`), requiring positive OOS net profit across `SPA`/`DSR`/`CPCV` before reconsidering any capital allocation.
- **Step 3 — Authenticated Testnet Soak:** Provision Testnet-only credentials (`HL_TESTNET_ACCOUNT_ADDRESS`, `HL_TESTNET_SECRET_KEY`) for the wired pure-Python `secp256k1` `SignerProtocol` adapter and execute an extended multi-day authenticated Testnet soak (`>= 50` round-trip fills), while keeping `live_trading_enabled: false` and `networks.mainnet.read_only: true`.
