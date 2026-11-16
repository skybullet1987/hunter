# Dominus Directional Alpha — Historical Data Engineering, Provenance & Leakage Audit (`@data-eng`)

**Deliverable Owner:** Agent E (`@data-eng`)  
**Database Artifact:** [`data/directional_alpha/historical_dataset.sqlite3`](file:///C:/Users/Anton/source/repos/Dominus/data/directional_alpha/historical_dataset.sqlite3)  
**Audit Manifest:** [`data/directional_alpha/data_audit_manifest.json`](file:///C:/Users/Anton/source/repos/Dominus/data/directional_alpha/data_audit_manifest.json)  
**Core Engine & Query API:** [`src/directional_alpha/data_engineering.py`](file:///C:/Users/Anton/source/repos/Dominus/src/directional_alpha/data_engineering.py)  
**Reproducible Builder:** [`scripts/directional_alpha/build_historical_research_dataset.py`](file:///C:/Users/Anton/source/repos/Dominus/scripts/directional_alpha/build_historical_research_dataset.py)  
**Verification Suite:** [`tests/test_directional_alpha_data.py`](file:///C:/Users/Anton/source/repos/Dominus/tests/test_directional_alpha_data.py)

---

## 1. Executive Summary & Audit Scope

Before constructing the multi-category directional research database, we audited all existing Dominus local and production (`kraken-finland`, strictly read-only `<25 MiB` RSS per `D-010`) datasets and collector pipelines. We then built a self-contained, single-file SQLite research database (`data/directional_alpha/historical_dataset.sqlite3`) designed to defend against all Red-Team (`RT-01`..`RT-09`) data-leakage, midpoint-fabrication, fee-misinterpretation, and survivorship-bias traps.

---

## 2. Inventory of Existing Dominus Datasets & Reusable Infrastructure

### 2.1 Local Workspace Datasets (`C:\Users\Anton\source\repos\Dominus\data\`)

| Path | Measured Scale | Schema / Contents | Reusability & Limitations |
| :--- | :--- | :--- | :--- |
| `data/universe/market_registry.sqlite3` | `18,966` events, `374,447` markets (`148,996` closed + `225,451` active), `748,784` instruments | Full Gamma/CLOB universe catalog, `fee_schedule_rate`, `tick_size`, `min_order_size`, `is_augmented_placeholder`, `is_50_50_outcome`, `uma_resolution_status`, `is_kmia_frozen_d001` | **Reused** for V2 fee schedules, `D-001` frozen `KMIA` (`6707502`, `6707503`) flags, and past-expiry `disputed` / `50-50` void audit sampling. **Limitation:** Does not store historical `/prices-history` trajectories or Gamma `closedTime`. |
| `data/cross_venue_shadow_ca_on_live/shadow_telemetry.sqlite3` | `760` `orderbook_snapshots`, `631` `market_catalog` | Local Stage G Top-10 L2 snapshots (`yb`, `ya`, `nb`, `na`) | **Ingested** (`LIVE_VERIFIED` `venue='polymarket'` rows) into `l2_orderbook_snapshots` (`OBSERVED_EXECUTABLE_L2`). |
| `data/ontario_viability/ontario_viability.sqlite3` | `242,260` `rollup_5m` rows, `21,334` `signals` | 5-minute spread and top-of-book depth rollups | Audited as auxiliary liquidity benchmark; lacks Polymarket multi-category outcome trajectories. |

### 2.2 Read-Only Production Host Inventory (`kraken-finland`, `/home/skybullet1987/quant_pipeline/data/`)

Inspected safely via lightweight `<10 MiB` RSS read-only streaming commands (`D-010` swapless RAM compliance; zero running services or `KMIA` positions touched):

| Remote Dataset | Size / Scale | Contents & Value for Directional Research | Ingestion Action |
| :--- | :--- | :--- | :--- |
| `data/cross_venue_shadow/shadow_telemetry.sqlite3` | `1,029.5 MiB` (`3,856` Polymarket catalog markets) | Real observed `LIVE_VERIFIED` Polymarket Top-10 L2 orderbooks (`yb`, `ya`, `nb`, `na`) across categories | Sampled `1,449` genuine `LIVE_VERIFIED` Polymarket L2 snapshots into `l2_orderbook_snapshots` (`OBSERVED_EXECUTABLE_L2`). |
| `data/polymarket/verified_gamma_resolutions.json` | `1.16 MiB` (`3,278` verified markets) | Official Gamma / Chainlink UMA settlement labels (`UP`/`DOWN`), eliminating `60` historical Binance-spot vs oracle boundary mismatches | Loaded `3,278` official resolutions and joined directly onto `dual_feed_l2_ticks`. |
| `data/polymarket/polymarket_{5m,15m,hourly,4h}_telemetry_*.jsonl` & `shock_responses*.jsonl` | `~240 MiB` across `BTC, ETH, SOL, XRP, BNB, DOGE, HYPE, XAU, XAG` | Synchronized microsecond Binance Spot + Binance Futures + Polymarket L2 (`best_bid`, `best_ask`, `obi_l1`, `obi_depth`, `age_ask_ms`, `vwap_$20`, `vwap_$50`) + `100ms–30s` shock impulse responses | Ingested `1,580` synchronized periodic & shock-impulse ticks into `dual_feed_l2_ticks` (`OBSERVED_EXECUTABLE_L2`). |
| `data/polymarket/finalized_market_resolutions.jsonl` | `24.5 MiB` | Historical 1H crypto candle settlement log | Cross-referenced with `verified_gamma_resolutions.json` for settlement verification. |
| `data/alpha124/alpha124_shadow_ledger.jsonl` | `163.2 MiB` | Shadow maker post/fill log (`M1_SVI_MAKER_SCALP`, etc.) | Audited for maker fill/queue telemetry design; kept separate from clean raw market dataset. |

### 2.3 Reusable Dominus Code Modules Audited
1. [`scripts/honest_purged_wfo_optimizer.py`](file:///C:/Users/Anton/source/repos/Dominus/scripts/honest_purged_wfo_optimizer.py) — Chronological `50% / 25% / 25%` Purged Walk-Forward split, `+500ms` Finland RTT execution check, V2 curved taker fee `rate * p * (1 - p)`, and real L2 bid-book walking (`walk_bids_vwap`).
2. [`src/polymarket_research/honest_riskless_backtester.py`](file:///C:/Users/Anton/source/repos/Dominus/src/polymarket_research/honest_riskless_backtester.py) — `LookaheadViolationError`, `SurvivorshipBiasError`, and `MakerQueueTradeThroughTracker`.
3. [`src/polymarket_research/polymarket_terminal_recorder.py`](file:///C:/Users/Anton/source/repos/Dominus/src/polymarket_research/polymarket_terminal_recorder.py) — Tripartite quote-age (`age_book`, `age_bid`, `age_ask`) and `sign(q_micro - q_mid) == sign(OBI_L1)` invariant.
4. [`src/polymarket_research/weather_metar_engine.py`](file:///C:/Users/Anton/source/repos/Dominus/src/polymarket_research/weather_metar_engine.py) — 51-station ICAO airport coordinate/timezone catalog, 8-digit `T`-group tenth-degree parser, and `D-006` FMH-1 `$` maintenance indicator guard.
5. [`src/polymarket_research/full_universe_discovery.py`](file:///C:/Users/Anton/source/repos/Dominus/src/polymarket_research/full_universe_discovery.py) — Batched `POST /books` (`<= 500` tokens) and augmented NegRisk placeholder / `"Other"` detection.

---

## 3. Strict Data Provenance Taxonomy (`data_quality_class`)

Every table in `historical_dataset.sqlite3` enforces a SQLite `CHECK` constraint restricting `data_quality_class` to five explicit provenance labels:

| `data_quality_class` | `is_executable_quote` | Exact Meaning & Permitted Usage |
| :--- | :---: | :--- |
| **`OBSERVED_EXECUTABLE_L2`** | **`1`** | Genuine observed Polymarket resting L2 orderbooks (`l2_orderbook_snapshots` and `dual_feed_l2_ticks`) with actual `best_bid`, `best_ask`, depth levels, and multi-notional VWAPs. **Direct L2 sweep simulation permitted.** |
| **`OBSERVED_TRADE_OR_CLOB_SERIES`** | **`0`** | Official Gamma market/settlement metadata (`resolved_markets`) and CLOB `/prices-history` (`price_history`). Represents historical trade/CLOB indicative prints, **NOT** executable two-sided L2 depth. **Backtests MUST apply calibrated spread + depth + fee execution penalties (`execution_microstructure.estimate_historical_taker_execution`) — zero-cost midpoint fills are strictly forbidden (`RT-02`).** |
| **`EXTERNAL_PUBLIC_OBSERVED`** | N/A | Public external reference series (`external_reference_series`): Binance Vision `1h`/`1d` spot klines (timestamped strictly at bar **close** `k[6]`), Open-Meteo Archive daily `temperature_2m_max`/`min` (anchored at `T23:59:59Z` end-of-day), and scheduled 2026 BLS/FOMC UTC release timestamps. |
| **`ESTIMATED_SPREAD_ADJUSTED`** | `0` | Reserved for explicitly modeled spread-adjusted quotes; never silently substituted for observed L2. |
| **`UNAVAILABLE`** | `0` | Explicitly recorded missing upstream archives (e.g., dead/zero-trade closed contracts in `resolved_markets.trajectory_quality_class` where CLOB `/prices-history` has `0` prints, retained to prevent survivorship bias!). |

---

## 4. Empirical API Limitations, Failure Traps & Engineering Remediations

### 4.1 `LIM-01` — Undocumented CLOB `/prices-history` 30-Day Hot-Cache Truncation Trap
- **Empirical Finding:** Calling `GET https://clob.polymarket.com/prices-history?market=<token_id>&interval=max&fidelity=60` on any Polymarket contract that closed **more than ~30 days ago** (e.g., September or early-October 2026 FOMC/Election contracts) silently returns **`{"history": []}` (`0` points)**! Meanwhile, passing `endTs - startTs > ~15 days` returns **`HTTP 400 Bad Request`**.
- **Impact if Unremediated:** Naive collectors lose 100% of hourly trajectories on older resolved markets, creating severe recency and survivorship distortion.
- **Remediation Implemented:** `fetch_market_price_trajectory()` implements a **two-tier causal window fetcher**:
  1. Lifetimes `<= 48h`: `startTs`/`endTs` at `fidelity=15` (dense 15-minute trajectories).
  2. Lifetimes `48h – 13d`: `startTs`/`endTs` at `fidelity=60` (full-life hourly trajectories).
  3. Lifetimes `> 13d`: merges `interval=max&fidelity=720` (full multi-month 12h history from inception, which bypasses the 30-day truncation!) **plus** `startTs = end_ref - 13d, endTs = end_ref, fidelity=60` (dense hourly final 13 days), deduplicated chronologically.

### 4.2 `LIM-02` — `endDate` vs `closedTime` vs Real-World Clinch Look-Ahead Trap & Zero Backward-Peeking Invariant (`RT-01` & `RT-05`)
- **Empirical Finding:** On sports, esports, weather, and event markets, Gamma `endDate` (`scheduled_end_ts`) is frequently an administrative ceiling **hours or days after** the real-world event concludes (e.g., `market 6984534` had `endDate = 16:10Z`, `closedTime = 13:22Z`, while match outcome absorbed to `0.0005` by `12:00Z` — **4h 10m before `endDate`!**). Furthermore, `closedTime` (`closed_ts`) includes the **~2-hour UMA Optimistic Oracle challenge window**, during which CLOB prints sit at `0.001 / 0.999`.
- **Remediation Implemented (Incorporating `@red-team` Advisory #1):**
  - `compute_leak_free_cutoff()` computes `effective_cutoff_ts = min(scheduled_end_ts, closed_ts)` (capped at `build_now_ts`) and subtracts a strictly causal `2.25h` (`8,100s`) UMA challenge-window buffer whenever `closed_ts < scheduled_end_ts - 300s` (`1,800s` for `automaticallyResolved` fast-oracle markets) — **using ZERO backward future-price inspection** so upset comebacks (`0.005 -> 0.99`) and non-comebacks (`0.005 -> 0.00`) share identical cutoff semantics (`0.0%` outcome-conditioned censoring bias) and `PRE_RESOLUTION_EXIT` simulations retain full visibility of pre-cutoff extreme target/stop moves.
  - `terminal_absorption_ts` is computed strictly forward as the causal first-passage stopping time $\tau_{\text{first}} = \min\{t : p(t) \le 0.015 \text{ or } p(t) \ge 0.985\}$ for diagnostic inspection only and never censors `is_leak_free_pre_outcome`.
  - Every `price_history` row carries `is_leak_free_pre_outcome = 1` **if and only if** `created_ts - 300 <= ts_unix < safe_decision_cutoff_ts` and `is_after_scheduled_end == 0` and `is_after_closed == 0`.
  - In `external_reference_series` (`weather_daily`), `ts_unix` is anchored strictly **after local station 23:59:59** (`T23:59:59Z + west_utc_lag_hours`, e.g., `+8h` for `KLAX`, `+6h` for `KORD`/`KDAL`, `+5h` for `KLGA`/`KMIA`), preventing intraday timezone leakage (`RT-13`).

### 4.3 `LIM-03` — Absence of Historical Full-Universe L2 Archives on Settled Non-Crypto Contracts (`RT-02`)
- **Empirical Finding:** Public Polymarket REST APIs do not retain historical multi-month L2 order-book snapshots for resolved politics/macro/weather/culture contracts; `/prices-history` provides historical trade/indicative series only.
- **Remediation Implemented:** Strictly separated `price_history` (`is_executable_quote = 0`, `OBSERVED_TRADE_OR_CLOB_SERIES`) from `l2_orderbook_snapshots` & `dual_feed_l2_ticks` (`is_executable_quote = 1`, `OBSERVED_EXECUTABLE_L2`), providing `1,800+` genuine multi-category L2 books so historical `/prices-history` backtests calibrate spread, depth slope, and stale-print slippage against real observed books.

### 4.4 `LIM-04` — Protocol V2 Sentinel `1000` vs Curved `fee_rate`, Contract Polarity & Survivorship Controls (`RT-03`, `RT-04`, `RT-05`, `RT-06`)
- **Protocol V2 Fee Sentinel (`RT-03`):** Gamma `makerBaseFee = 1000` / `takerBaseFee = 1000` is a V2 curved-fee sentinel, **not** `10%` flat bps. Every row in `resolved_markets` and `l2_orderbook_snapshots` explicitly extracts `fee_rate` (`0.00`, `0.03`, `0.04`, `0.05`, `0.07`), `fee_exponent` (`1.0`), and `maker_rebate_rate` from Gamma `feeSchedule`.
- **Contract Semantics & Disputed Outcomes (`RT-04`):** Every market parses `is_standard_yes_no`, `has_negation_semantics`, `semantic_type` (`STANDARD_AFFIRMATIVE`, `NEGATED_QUESTION`, `LOWER_TAIL_THRESHOLD`, `UPPER_TAIL_THRESHOLD`, `RANGE_BUCKET`, `UP_DOWN_DIRECTIONAL`, `HEAD_TO_HEAD_MATCHUP`, `OTHER_PLACEHOLDER`), `is_void_or_50_50`, and `is_disputed_or_frozen` (including `D-001` `KMIA` `6707502` & `6707503` with `winning_index = -1`).
- **Survivorship Bias Controls (`RT-05`):** Discovery explicitly sweeps `order=volume&ascending=true` across every month (`2026-06` to `2026-11`), retaining hundreds of `<$500` low-volume, short-lived, voided `50-50`, and zero-print (`trajectory_quality_class = 'UNAVAILABLE'`) contracts.
- **Correlated Cluster Grouping (`RT-06`):** Every market carries `correlation_cluster_id` grouping same-event NegRisk slates, same-day crypto asset strikes (`CRYPTO:btc:YYYY-MM-DD`), and same-day city weather buckets (`WEATHER:nyc:YYYY-MM-DD`).

---

## 5. SQLite Schema & Quick-Start Python API

### Tables in `data/directional_alpha/historical_dataset.sqlite3`
1. `resolved_markets` — Stratified multi-category closed & past-expiry disputed/void contracts (`market_id`, `category`, `subcategory`, `correlation_cluster_id`, `semantic_type`, `has_negation_semantics`, `created_ts`, `scheduled_end_ts`, `closed_ts`, `safe_decision_cutoff_ts`, `fee_rate`, `fees_enabled`, `tick_size`, `winning_index`, `outcome_0_payout`, `outcome_1_payout`, `volume_stratum`, `duration_stratum`, `data_quality_class`).
2. `price_history` — Chronological CLOB trajectories (`market_id`, `ts_unix`, `clob_price`, `seconds_to_safe_cutoff`, `life_fraction`, `is_leak_free_pre_outcome`, `is_post_clinch_or_uma_tail`, `is_executable_quote=0`, `data_quality_class='OBSERVED_TRADE_OR_CLOB_SERIES'`).
3. `l2_orderbook_snapshots` — Genuine observed multi-category Top-10 L2 orderbooks (`yes_best_bid`, `yes_best_ask`, `no_best_bid`, `no_best_ask`, `yes_spread_bps`, `yes_obi_l1`, `yes_microprice`, `top5_yes_ask_usd`, `vwap_yes_ask_10_usd`, `vwap_yes_ask_25_usd`, `vwap_yes_ask_100_usd`, `l2_levels_json`, `data_quality_class='OBSERVED_EXECUTABLE_L2'`).
4. `dual_feed_l2_ticks` — Genuine observed `kraken-finland` synchronized Binance Spot/Futures + Polymarket L2 + `100ms–30s` shock impulse responses joined with `3,278` official Gamma settlements (`OBSERVED_EXECUTABLE_L2`).
5. `external_reference_series` — Binance Vision `1h`/`1d` spot klines (`BTC, ETH, SOL, XRP, DOGE, BNB`), Open-Meteo 10-city historical daily temperatures (`KLGA, KORD, KMIA, KLAX, KDAL, EGLC, RJTT, RKSI, LFPB, SAEZ`), and 2026 BLS/FOMC release timestamps (`EXTERNAL_PUBLIC_OBSERVED`).
6. `data_audit_log` & `dataset_metadata` — Provenance audit log and chronological `50% / 25% / 25%` split anchors.

### Standard Read-Only Usage
```python
from directional_alpha.data_engineering import (
    load_resolved_markets,
    load_leak_free_price_trajectories,
    load_observed_l2_snapshots,
    load_dual_feed_ticks,
    load_external_series,
)

markets = load_resolved_markets(require_leak_free_points=4, exclude_disputed_or_void=True)
trajectories = load_leak_free_price_trajectories(leak_free_only=True)  # Guaranteed RT-01 causal!
l2_books = load_observed_l2_snapshots(two_sided_only=True)
dual_ticks = load_dual_feed_ticks(require_verified_resolution=True)
```
