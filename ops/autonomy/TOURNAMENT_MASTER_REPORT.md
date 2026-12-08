# DOMINUS Daily Tournament Master & Model Fleet Report

**Audit Timestamp:** `2026-12-08 16:16 UTC` (`barbell_shadow_state.json` `cycle=6099` eval at `15:49:35 UTC`, `elapsed=227.17h` / `Day 9.47 of 168h`; latest persisted pre-restart `cycle=6102` at `16:05:29 UTC`; post-`PCL-107` arena restarted `16:15:13 UTC`)  
**Operator Role:** `polymarket-tournament-master` (Daily 7-Stage Tournament Master & Model Fleet Architect)  
**Host:** `kraken-finland` (`europe-north1-b`, 2 vCPU / `3,907 MiB` RAM, swapless trading cgroups `MemorySwapMax=0B`)  
**Policy Ledger Deployed:** `PCL-107` (with synced `PCL-104..106`; `0/16` protected files touched, `0/483` deploy manifest diffs)  
**Graduation Decision:** **`HOLD_SHADOW_ALL`** (0 unpromoted tracks satisfy all 12 canonical gates at `1.5x` slippage stress)  
**New Shadow Candidate Added Today:** **NONE (0 added)** — strictly blocked by 2-vCPU 15m load gate (`2.18 >= 2.0`, peaked `2.48` pre-deploy) and recent Wave-7/8 additions.

---

## 1. Real-Money Account State vs. Virtual Shadow Benchmark

> **Strict Accounting Separation:** Real-money Polygon on-chain balances (`is_real_money=True`) are strictly separated from unrealized mark-to-bid valuations and the `$1,000.00` virtual shadow arena benchmark (`is_real_money=False`).

### 1.1 Real-Money On-Chain Cash & Portfolio Valuation (`is_real_money=True`)
*Wallet Funder Beacon Proxy (`sig_type=3`): `0x013A2474454fBd8738cff6a7f204eF1bc377F4e9` | Source: `authoritative_financial_ledger.json` (`2026-12-08T16:16:18 UTC`) & `audit_losing_trades.py --check` (`16:16:20 UTC`)*

| Metric | Value | Notes |
| :--- | ---: | :--- |
| **Liquid On-Chain `pUSD` (`free_cash_pusd`)** | **`$58.975296`** | `0.0` unwrapped USDC.e; climbed from `$45.68` (`15:49`) -> `$51.88` (`15:57`) -> `$58.98` (`16:16`) as `7671364` & `7537868` closed profitably |
| **Open Positions Count** | **`22`** | `21` `GTRN_*` + `1` `FT_SINGLE_LEG_LOCK_LIVE_*`; `0` disputed (`D-001` untouched) |
| **Open Cost Basis (`open_cost_basis_usd`)** | **`$127.2448`** | `capital_utilization_pct = 68.33%` |
| **Open Mark-to-Bid (`authoritative_financial_ledger.json`)** | **`$91.8760`** | Portfolio MtB NAV = **`$150.8513`** (`portfolio_nav_at_resting_maker_usd = $150.8513`) |
| **Open Mark-to-Bid (`audit_losing_trades.py --check`)** | **`$106.72`** | `open_unrealized_pnl_bid_usd = -$20.52`; includes `3` near-zero MTM positions totaling `-$18.04` (`7505457` legacy `T4B` `-$8.31`, `7666279` `T4G` `-$7.82`, `7668226` `T5B` `-$1.92`) |
| **Book Equity (`portfolio_nav_book_usd`)** | **`$186.2201`** | Cash `$58.98` + open cost `$127.24` |
| **High Water Mark / Drawdown** | `$303.0145` / `-$152.1632` | Equity tier: `HYPER_GROWTH` (`$100 <= NAV < $250`) |
| **Lifetime Realized Trading Net Profit (`784` closed)** | `-$241.2680` | Realized fees paid: `$17.7851`; official LP rewards realized: **`+$39.9617`** |
| **Contributed Capital / Cashflow-Reconciled Net PnL** | `$297.74` / `-$146.8887` | Includes retired directional sleeves & pre-pause losses |

### 1.2 Active Critical Daemon Anomaly (`audit_losing_trades.py --check` -> `ACTION_REQUIRED`)
- **Uninspected Losses:** `0` (`profits_skipped: 559`, `expected_losses_ok: 13`, `param_wfo_queued: 1`)
- **Bus / SHM Alerts:** `0` (all 4 core units `active`; SHM ages `-0.02s..0.85s`)
- **3 Coupled Safeguard Anomalies (Single Root Cause — `PLUMBING_0_PARAM`):**
  - `RISK_HALT_ACTIVE`, `ACCOUNTING_SAFEGUARD_ACTIVE` (`discrepancy_usd: $8.25`, `live_order_management_preserved: true`), and `UNTRACKED_OR_SHORTFALL_ONCHAIN_POSITIONS`: **`GTRN_7666253_1796700079` (`ledger=15.00 vs onchain=0.00`)**.
  - **Root Cause:** At `2026-12-08 15:16:08 UTC` (prior to `PCL-106`), `NEG_EV_SALVAGE_TAKER` (`OID 0x7876f4af3b42642ee2cb25b3061b9d744153a4d17ff46c2c0973f656dd7cf76a`) filled on-chain (`+$3.55` @ `23.7c`) while Polymarket's 1s sports delay returned `status: "delayed"`. `PCL-106` adds `SALVAGE_DELAYED_PENDING` reconciliation + 60s taker backoff, and **`PCL-107` adds the matching 60s backoff on `post_maker_exit_order`**.
  - **Action Needed:** `live-harvester` (`PID 3372906`) is currently on **`ARMED_FLAT_BOOK_WATCHER(active_positions=22)`** (safely avoided force-kill mid-inventory). Once `GTRN_7666253_1796700079` is reconciled on-chain and `live-harvester` swaps onto `PCL-106/107`, `ACCOUNTING_SAFEGUARD_ACTIVE` clears cleanly.

### 1.3 Overlay & Auto-Canary Governance (`auto_grad_config_overlay.json`)
- `manual_graduation_only: true`, `domain_a_frozen: true`
- `allow_r0_tournament_auto_canary: true` (`selective_r0_canary_max_nav_pct: 0.025` / `2.5%` NAV)
- `allow_barbell_auto_canary: true` (`selective_barbell_canary_max_nav_pct: 0.03` / `3.0%` NAV)
- `LP_2A_COVER_FLOOR_COMPLETE_SET`, `Domain B`, and `S2` remain locked `false`.
- `data/shadow_rewards_lab/auto_grad_state.json`: absent (not initialized).

---

## 2. Live-vs-Shadow Calibration Drift & Clip Weight Review

Active graduated tracks under `PCL-106` (`9` core tracks in `config/polymarket_strategy_and_risk.json`; `T7A`/`T8A`/`T8B`/`T8D`/`T9J`/`T9K` paused back to shadow; `barbell_max_open_nav_pct = 0.65`, `barbell_max_open_slots = 18`, `graduated_kelly_mult = 0.45`):

| Track / Sub-Engine | Status & Live Cap (`% NAV`) | Realized Live (`W/L`, Net PnL) | Live Rolling Last 10 | Shadow `1.5x` (`cl`/`tr`, WR, PnL, PF) | Review Verdict |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **`T4C_MIDRANGE_DERIBIT_IV_SKEW`** | **LIVE** (`6.0%` max / `3.5%` min) | `12W/4L` (**`+$5.9778`**) | `8W/2L` (**`+$4.5226`**) | `10`/`20`, `75.0%`, `+$423.46`, `PF 7.85` | **HEALTHY** (top live & shadow earner) |
| **`T5B` — `ESPORTS`** | **LIVE** (`6.0%` max / `3.5%` min; prev `6.8%`) | `52W/4L` (**`+$11.4631`**) | `8W/2L` (`-$0.7828`)* | Track combined `33`/`40`, `-$213.06`** | **MONITOR** (*mild dip from `7666255` `-$1.859` salvage; cumulative `92.9%` WR strong) |
| **`T5B` — `SPORTS/MACRO/PROPS`** | Sports **PAUSED** (`PCL-102`); Macro/Props `3.0%` | `5W/4L` (`+$5.0685`) | `5W/4L` (`+$5.0686`, N=9) | **tainted by pre-`PCL-086` weather | **HOLD** (keep Sports paused, Macro/Props `3.0%`) |
| **`T5B` — `WEATHER` (legacy)** | **PAUSED** (`PCL-074`; `3.5%` cap dormant) | `3W/7L` (`-$23.8528`) | `3W/7L` (`-$23.8528`) | Sub-engine paused (`PCL-086`) | **KEEP PAUSED** (CLI vs :53 METAR basis) |
| **`T4G_ESPORTS_BO3_MATH_RV`** | **LIVE** (`5.0%` max / `3.0%` min; `MAP_WINNER` **PAUSED** `PCL-104`) | `18W/5L` (`+$2.9775`) | **`6W/4L` (`-$5.8598`)** | `9`/`9`, `55.6%`, `+$14.43`, `PF 1.28` (`CI95 lo -$49.17`) | **FLAGGED FOR PURGED WFO / DEMOTION REVIEW** (`>=10` rolling negative EV; NO auto-tweak applied) |
| **`T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY`** | **LIVE** (`4.5%`) | `2W/0L` (`+$2.2150`) | `2W/0L` (`+$2.2150`, N=2) | `7`/`7`, `42.9%`, `+$9.69`, `PF 1.24` | **HOLD** (small N) |
| **`T3E_LIVE_METAR_WEATHER_LOCK`** | **LIVE** (`6.0%` max / `3.5%` min) | `2W/0L` (`+$0.5113`) | `2W/0L` (`+$0.5113`, N=2) | `2`/`3`, `100.0%`, `+$13.72`, `PF 99.00` (`BSS 0.979`) | **HOLD** (small N; deterministic METAR lock) |
| **`T2C_DERIBIT_IV_AND_MACRO_LADDERS`** | **LIVE** (`5.0%`) | `0` closed | — | `6`/`8`, `100.0%`, `+$22.51`, `PF 99.00` (`BSS 0.487`) | **HOLD** |
| **`T2E_EQUITY_COMMODITY_IV_NO`** | **LIVE** (`5.0%`) | `0` closed | — | `4`/`5`, `100.0%`, `+$12.67`, `PF 99.00` (`BSS 0.414`) | **HOLD** |
| **`T5G_BARRIER_VS_EXPIRY_REFLECTION_RV`** | **LIVE** (`4.5%`) | `0` closed | — | `1`/`2`, `100.0%`, `+$38.58`, `PF 99.00` | **HOLD** (`no_same_day_expiry: 69`) |
| **`T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES`** | **LIVE** (`3.0%`) | `0` closed | — | `4`/`4`, `25.0%`, `+$12.74`, `PF 1.26` | **HOLD** |
| `T9J_EQUITY_COMMODITY_MIDRANGE_SKEW_RV` | **SHADOW** (paused `PCL-106`) | `1W/0L` (`+$0.4000`) | N=1 | `0`/`0` (`1` open) | **SHADOW** (`7591011` still open; `PCL-107` restores fair prob) |
| Legacy/Retired (`T4B`, `T2B`, `S2_RTDS`, `S2_NR3`) | **PAUSED / RETIRED** | `T4B` `2W/3L` `-$3.86`; `T2B` `0W/1L` `-$8.55`; `S2_RTDS` `3W/1L` `-$5.95`; `S2_NR3` `0W/1L` `-$2.57` | — | — | **KEEP PAUSED / RETIRED** |

### WFO Queue Recommendation (No Live Parameter Auto-Tweaks — `D-004`)
- **`T4G_ESPORTS_BO3_MATH_RV` (High Priority):** Overall live is `18W/5L (+$2.9775)`, fees `$0.3759`, but rolling last 10 settled trades turned sharply negative (**`6W/4L, -$5.8598`**; including `7644902` handicap `-$3.66`, `7599035` `-$3.64`, `7642130` `-$3.04`). Note `7666279` (`$7.82` cost basis) is also currently open at `best_bid = $0.00`. `PCL-104` already paused `MAP_WINNER` and `PCL-106` cut clip cap to `5.0%`. Queue `T4G` remaining `HANDICAP`/`TOTAL` minimum edge & clip weight to **local Windows Purged WFO** (or operator demotion to `3.0%` canary / shadow-only once current open legs resolve).
- **`T5B.ESPORTS` (Low-Severity Watch):** Rolling last 10 slipped to `8W/2L (-$0.7828)` after `7666255` (`-$1.859` salvage maker exit); cumulative remains `52W/4L (+$11.4631, 92.9% WR)`. Re-check after next 10 settled trades; no change warranted today.

---

## 3. Virtual Shadow Arena Top 15 Leaderboard (`is_real_money=False`, `$1,000` Virtual NAV)

*Source: `evaluate_barbell_graduation.py --remote kraken-finland` (`2026-12-08 15:49:35 UTC`, `cycle=6099`, `elapsed=227.17h`, `RSS=141.66 MiB`, `books=2755/2822 [97.63%]`, `events=67`). `feeds_ok`: `core=true`, `deribit=true`, `espn=true`, `reward_pools=true`, `xtracker=true`, `hrrr=false` (expected while `T3A` is paused).*

| # | Track ID | Clusters / Trades / Open | Win Rate | Net PnL `1.0x` | Net PnL `1.5x` | PF `1.5x` | CI95 Lo `1.5x` | LBO `1.5x` | BSS | Verdict |
| :-: | :--- | :---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- |
| 1 | `T4C_MIDRANGE_DERIBIT_IV_SKEW` | 10 / 20 / 15 | 75.0% | `+$470.41` | `+$423.46` | 7.85 | `+$226.30` | `+$323.13` | `+0.1094` | `PENDING` |
| 2 | `T4B_STRIKE_LADDER_CONVEXITY_RV` *(paused)* | 10 / 10 / 4 | 90.0% | `+$413.02` | `+$386.33` | 27.96 | `+$234.49` | `+$307.07` | `+0.1237` | `PENDING` |
| 3 | `T4H_KALSHI_ORACLE_LAG` *(paused)* | 13 / 20 / 0 | 55.0% | `+$71.78` | `+$55.80` | 1.20 | `-$155.69` | `-$19.21` | `-0.0815` | `PENDING` |
| 4 | `T5G_BARRIER_VS_EXPIRY_REFLECTION_RV` | 1 / 2 / 0 | 100.0% | `+$39.33` | `+$38.58` | 99.00 | `None` | `None` | `+0.1712` | `PENDING` |
| 5 | `T2C_DERIBIT_IV_AND_MACRO_LADDERS` | 6 / 8 / 4 | 100.0% | `+$23.31` | `+$22.51` | 99.00 | `+$15.96` | `+$15.24` | `+0.4865` | `PENDING` |
| 6 | `T4G_ESPORTS_BO3_MATH_RV` | 9 / 9 / 2 | 55.6% | `+$17.27` | `+$14.43` | 1.28 | `-$49.17` | `-$2.79` | `+0.0163` | `PENDING` |
| 7 | `T3E_LIVE_METAR_WEATHER_LOCK` | 2 / 3 / 0 | 100.0% | `+$19.91` | `+$13.72` | 99.00 | `+$3.30` | `+$1.65` | `+0.9790` | `PENDING` |
| 8 | `T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES` | 4 / 4 / 0 | 25.0% | `+$13.91` | `+$12.74` | 1.26 | `-$70.06` | `-$48.41` | `-0.0153` | `PENDING` |
| 9 | `T2E_EQUITY_COMMODITY_IV_NO` | 4 / 5 / 1 | 100.0% | `+$17.90` | `+$12.67` | 99.00 | `+$7.18` | `+$7.13` | `+0.4135` | `PENDING` |
| 10 | `T7A_ESPORTS_LIVE_MAP1_AND_SERIES_TRIANGLE_RV` | 1 / 1 / 1 | 100.0% | `+$11.10` | `+$10.87` | 99.00 | `None` | `None` | `+0.3328` | `PENDING` |
| 11 | `T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY` | 7 / 7 / 1 | 42.9% | `+$10.76` | `+$9.69` | 1.24 | `-$51.99` | `-$23.75` | `+0.0099` | `PENDING` |
| 12 | `T4I_CLOSING_HOUR_DRIFT` | 3 / 3 / 2 | 100.0% | `+$7.31` | `+$6.74` | 99.00 | `+$3.49` | `+$3.79` | `+0.5694` | `PENDING` |
| 13 | `T2D_MENTIONS_AND_HAWKES_COUNTS` *(paused)* | 5 / 17 / 0 | 58.8% | `+$14.21` | `+$4.46` | 1.02 | `-$211.65` | `-$56.16` | `-0.1801` | `PENDING` |
| 14 | `T5A_SMART_MONEY_COHORT_FLOW` | 5 / 5 / 18 | 60.0% | `+$2.07` | `+$1.20` | 1.05 | `-$45.51` | `-$14.13` | `-0.0074` | `PENDING` |
| 15 | `S2_NEGRISK_PRESPLIT_YES` *(paused)* | 20 / 22 / 0 | 60.0% | `+$2.80` | `+$0.85` | 1.30 | `-$3.29` | `-$0.39` | `None` | `PENDING` |

---

## 4. Wave-6/7 Pure-`R0` Funnel (`R0_01..R0_36`, `is_real_money=False`)

- **Totals across all 36 `R0` tracks:** **`0` closed, `0` open fills (`0` losses)**; **`14` tracks** generated **`104` unique `signals_seen`** and **`281` `ttl_renewals`** (`cycle=6099` snapshot).
- **Active `R0` Tracks (`signals_seen` vs `ttl_renewals` per `PCL-091`):**
  - `R0_26_COMBAT_UFC_DISTANCE_VS_DECISION_DOMINANCE`: `52` sig / `265` ren (`4` resting quotes; samples: `R0Q_R0_UFC:1485633_7482926_NO` @ `0.39` `edge15=132.3 bps`, `R0Q_R0_UFC:1485634_7482954_NO` @ `0.58` `edge15=34.4 bps`)
  - `R0_19_US_SPORTS_ML_VS_FAVORITE_SPREAD_CORRIDOR`: `18` sig / `0` ren
  - `R0_16_WEATHER_DISJOINT_BRACKET_NO_PAIR_BOX`: `12` sig / `0` ren
  - `R0_20_SPORTS_ALT_SPREAD_LADDER_CORRIDOR_BOX`: `5` sig / `3` ren
  - `R0_02_EQUITY_COMMODITY_STRIKE_LADDER_DOMINANCE`: `4` sig / `3` ren
  - `R0_05_TERMINAL_IMPLIES_ONETOUCH_INCLUSION_BOX`: `4` sig / `1` ren
  - `R0_21_SPORTS_ALT_TOTAL_OVER_UNDER_CORRIDOR_BOX`: `2` sig / `0` ren
  - `R0_11_ORNN_COMPUTE_STRIKE_MONOTONICITY_BOX`: `1` sig / `7` ren
  - `R0_08_CUMULATIVE_DEADLINE_SURVIVAL_BOX`: `1` sig / `2` ren (`1` resting: `R0Q_R0_CAL:96069_802374_NO` @ `0.94`, `edge15=22.5 bps`)
  - `R0_01`, `R0_03`, `R0_04`, `R0_06`, `R0_22`: `1` sig / `0` ren each (`22` tracks currently at `0` sig)
- **Unfilled Expiry Attribution:** Prior to `PCL-107`, `_process_resting_quotes` deleted expired/canceled `R0` quotes without persisting reason counts (`unfilled_reasons=None`). `PCL-107` adds deterministic counters (`TTL_EXPIRED`, `PREGAME_CUTOFF`, `MID_DROP_CANCEL`, `HEDGE_BOOK_MISSING`, `BOX_COST_EXCEEDED`) so future runs break down exact expiry attrition.
- **Wave-8 `R0_36` Feeds:** `bom_is_actual=true`, `bom_rows=40`, `movie_events=12`, `steam_games=0` (lazy fetcher waiting on active Steam questions).

---

## 5. Feed/Parser Health, Fair-Prob Parity & Fixes Shipped (`PCL-107`)

### 5.1 Deterministic Fixes & Shadow Pruning Deployed (`0/16` Protected Files, `0` Param Tweaks)
1. **Shadow Fleet Pruning (`15 -> 19` in `PAUSED_LIVE_SHADOW_TRACKS`):**
   - `T6B_TOUCH_BARRIER_SURFACE_AND_TERM_RV` (`0W/4L`, `-$44.85` @ 1.5x, `PF 0.00`, `CI95 lo -$75.60`, `LBO -$36.43`, `BSS -0.4895`)
   - `T5C_SPORTS_ALT_LINE_CURVE_RV` (`0W/1L`, `-$35.00` @ 1.5x, `PF 0.00`, `BSS -0.3660`, `1` sig in `227h`)
   - `T5I_NEGRISK_ELIMINATION_SPILLOVER` (`0` signals/trades in `227h`)
   - `T6E_PARTITION_CDF_PROBIT_SPLINE_RV` (`0` signals/trades in `227h`)
   - *(Kept `hit_barrier_events` hydrated because downstream `R0` evaluators consume it at `barbell_shadow_arena.py:9044`; kept `T2B` unpaused as active multi-suite test fixture.)*
2. **Bounded Gamma Held-Market Hydration Fallback (`fetch_missing_live_pinned_markets`):**
   - Fixed `T9J` `GTRN_7591011_1796740433` (`TSLA <$385` Dec 11) fair-prob blindness (`barbell_live_fair_probs.json["markets"]["7591011"] == None`) after `7591011` fell below top-30 `tag_slug=stocks&order=volume24hr`.
   - `120s` TTL cache strictly bounded `<= 64` entries (`D-010`), `max_fetch=10`, `0` HTTP calls when all held/quoted markets are already present or in unit tests.
3. **`T7E` Closed-Bracket Crypto Partition Unblock + Stacked Tail-Regex Whitespace Fix:**
   - Added `is_verified_closed_crypto_price_partition()` (checks all unfiltered raw legs `5 <= N <= 18`, `0` closed/disabled, `0` `negRiskOther`/placeholder/`Other`, exact `1` lower + `1` upper + contiguous interior brackets) + conditional `offset=50` fetch, unlocking 15 live BTC/ETH/SOL/XRP 11-bracket events flagged `negRiskAugmented=True` while preserving raw `negRiskAugmented` so `R0_13` all-YES remains fail-closed.
   - Also discovered and fixed a **pre-existing stacked whitespace bug** in `_lt_re`/`_ut_re` (`(?:less than|below|under|<)\s*\$` and `(?:above|over|more than|greater than|>)\s*\$`) that prevented parsing `"less than $50,000"` / `"greater than $68,000"`.
4. **`R0` Unfilled Expiry Counters (`tr_r0["unfilled_reasons"]`):** Observability only, `0` behavior change.
5. **Maker-Exit 60s Inventory-Shortfall Backoff (`graduated_tournament_live_executor.py`):** Mirrors `PCL-106`'s 60s backoff on `post_maker_exit_order` (`SELL_INVENTORY_RECONCILIATION_REQUIRED` / `INSUFFICIENT_UNRESERVED_BALANCE` / `INSUFFICIENT_CONDITIONAL_BALANCE`).

### 5.2 Remaining Non-Blocking Feed Diagnostics
- **`T8C` `ext2w_unmatched: 1`:** Dec 12–13 Kalshi Ligue 1 (`180` rows) sits outside top-16 paired volume slice occupied by Dec 8–10 UCL/UEL/Championship fixtures; deferred to keep CLOB token hydration tight while 15m load `>= 2.0`.
- **`barbell_live_fair_probs.json` Isolation:** `markets=381..445`, `markets_by_track=107..139` cleanly isolating multi-track strikes (`7537870`, `7537898`). First post-`PCL-107` full cycle (**`#6103`**, persisted **`2026-12-08 16:16:36 UTC`**, `rss=133.99 MiB`) verified live: **`paused_tracks=19`**, **`t7e_crypto_partitions=8`** (`0 -> 8`), **`pinned_gamma_hydrated=1`**, and **`7591011` fair prob restored** (`p_yes=0.86146`, `track_id=T2E_EQUITY_COMMODITY_IV_NO`, `ts=1796746761.779`; `loadavg=2.07 2.24 2.21`).

---

## 6. Host CPU Hygiene & Deferred Candidate Proposal

- **2-vCPU Load Average (`kraken-finland`):** `1.26, 2.15, 2.18` at `16:16 UTC` (down from `2.84, 2.57, 2.48` pre-audit; **15m = `2.18 >= 2.0`**). `Mem available: 2,303 MiB / 3,907 MiB`. `barbell-shadow-arena` cgroup capped at `CPUQuotaPerSecUSec=380ms` (`MemoryMax=450M`), `RSS=145.63 MiB`, full cycles `~5–8 min`.
- **Step 5 Gate Result:** **NO new shadow track added** (`15m load >= 2.0`).
- **1 Deferred Candidate Proposal (for next window when 15m load `< 2.0`):**
  - **`R0_37_CROSS_DATE_CRYPTO_CLOSED_PARTITION_SUBSET_BOX`** (Pure-`R0`, uncorrelated structural): Now that `PCL-107` hydrates verified contiguous 11-bracket BTC/ETH/SOL/XRP daily partitions (`Dec 8..14`), match exact same-date/same-oracle bracket sums against `Above $K` binary markets using maker-anchor + L2 taker hedge (`0` directional risk, `0` new external feeds).

---

## 7. Verification Summary

- **Targeted local suites:** `test_pcl107` (`7/7`), `test_pcl073` (`6/6`), `test_pcl076` (`9/9`) -> `22/22 OK` (`6.364s`), plus initial pass of `test_pcl077`, `test_pcl091*`, `test_pcl106`, `test_dominus_audit_repairs_20261206`, `test_shadow_prod_parity_and_autograd_e2e`, `test_r1_t4c_skew_and_shadow_pruning`, `test_pcl056`, `test_tier1_tier2_nex_t4d_t4b_t2d_t3e_pruning` (`84/84` existing tests).
- **Full Tier-0 Deploy QA Gate:** **`LOCAL_QA_GATE_OK` (`93/93` suites passed in `332.07s`)**.
- **Runtime Contracts:** `PROD_RUNTIME_CONTRACTS_OK: 8 contracts verified` locally (`344.8ms`) and remotely (`250.0ms`, `RSS=35.3 MiB`, `py_clob_client_v2 1.2.0`, `web3 8.0.0`, `coincurve 21.0.0`).
- **Security & Format:** `PermissionGate.inspect_candidate_diff == (True, [])`, `0/16` protected files modified, pure LF (`0` CRLF), byte-identical `POLICY_CHANGE_LEDGER.md` <-> `ops/autonomy/POLICY_CHANGE_LEDGER.md` (`558,517` B).
- **LF Bundles Rebuilt:** `polymarket_full_codebase_v4.{py,txt}` (`23,861,201` B, `0` CRLF) & `polymarket_alpha124_all_in_one.{py,txt}` (`2,101,078` B, `0` CRLF).
- **Remote Parity:** `scripts/deploy_polymarket_live.py --check` -> **`0/483` diffs**; rollback backup at `/home/skybullet1987/quant_pipeline/backups/polymarket_predeploy_20261208_161352.tar.gz`.
