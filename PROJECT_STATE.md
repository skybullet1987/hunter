# Dominus v9.0 Reconciled Project, Financial & Infrastructure State

**Snapshot Timestamps:** Initial Baseline `2026-11-11 00:25:57 UTC` | v5.1 Deploy `2026-11-11 07:16:00 UTC` | v6.1.2 Deploy `2026-11-13 03:16:00 UTC` | KMIA Natural UMA Settlement `2026-11-14 15:51:23 UTC` | v8.0 `SCALE` Deploy `2026-11-15 10:45:00 UTC` | v8.2 `#73`/`#76` Deploy `18:56:05 UTC` | v8.3 Deploy `21:21:42 UTC` | **v9.0 Pure-Riskless Machine Gun Overhaul Deploy (`2026-11-16 00:19:50 UTC`) & Post-Deploy Reconciliation `2026-11-16 00:47:00 UTC`**  
**Author:** `@infra-release` (v9.0 Phase 2 Step 3 Continuity Update; Baseline by `@reliability` & `@live-ops-audit`)  
**On-Chain Wallet (`Funder`):** `0x013A2474454fBd8738cff6a7f204eF1bc377F4e9` (Polygon Mainnet `chain_id=137`)  
**Operating Mode:** `RISKLESS_PAA` (`directional.riskless_only_mode = true`, `proposal_only_live_promotion = true`, Jurisdiction Gate = `CA-ON`, Equity Tier = `SCALE`)

> [!NOTE]
> **v9.0 Pure-Riskless Machine Gun Overhaul & 2-vCPU Cgroup Priority Hierarchy Live (`2026-11-16 00:19–00:47 UTC`):**
> - **Liquid Wallet Collateral (`live_bankroll` / `pUSD`):** **`$263.941518` (`$263.94`)** (`$0.000000` discrepancy vs on-chain `pUSD`; `onchain_verified = True`, `risk_halt = False`, `audit_losing_trades.py --check = ALL_GOOD`). **Note on CLOB Cache Staleness:** Command Center `v9.0` honestly flags `/tmp/dominus_clob_open_orders_cache.json` age `333,472.4s` -> `clob_orders_verified = False`, `clob_cache_stale = True`, `clob_cache_source = "state_fallback_stale_cache"`.
> - **Authoritative External Capital Flows ([polymarket_external_cashflows.json](file:///C:/Users/Anton/source/repos/Dominus/config/polymarket_external_cashflows.json)):** Following `MANUAL_DEPOSIT_20261109_20USD` (`+$20.00`) and `EOA_USDCE_SWEEP_20261111_1USD` (`+$1.00`), the Owner completed `MANUAL_DEPOSIT_20261115_215_82USD` (`2026-11-15T03:24:08Z`, **`+$215.816104` `pUSD`**, lifting liquid cash from `$48.042404` to `$263.858508` between `financial_snapshots #20015` and `#20016`), strictly segregated from trading PnL (`D-009`). Combined with pure-riskless `BOND1`/`MKR_LOCK1` fills (`+$0.4400` in trailing 24h) and the forensically remediated `-$0.358230` post-split partial-leg race (`V8FLOVR_UNW_7035912_1794738209`, quarantined under `D-005`/`R-02`), liquid cash stands at **`$263.941518`**.
> - **All Three NAV Definitions Converged (`$0.00` Disputed Haircut Gap):** True Worst-Case Guaranteed-Floor NAV = **`$263.94`** (`$263.9415`); Mark-to-Bid Liquidation NAV = **`$263.94`** (`$263.9415`); Persisted Book Equity (`total_account_equity`) = **`$263.94`** (`$263.941518`). Live Harvester operates in `current_equity_tier = "SCALE"`, having cleared the `$100`, `$125` Reward, `$140` Pre-Split, `$150` (`M3.2`), and `$253` (`Stage G` evaluation) equity milestones at Day 0 (`0d`).
> - **Natural Closure of All `4/4` Nov 7 `KMIA` UMA Disputed Positions (`D-001` Honored 100%):** On `2026-11-14 15:35:00–15:51:23 UTC`, UMA DVM resolved markets `6707502` (`NO`) and `6707503` (`YES`), naturally settling all 4 historical Nov 7 `KMIA` positions (`$50.51` cost basis + `$0.07224` entry fees = `-$50.58` realized ledger impact) with **`0` forced distress sales, `0` manual unwinds, and `0` trading halts**.
> - **VM Infrastructure Breakeven Hurdle Reduced `5.56x`:** `$24.67/month` (`$0.8223/day`) requires only **`+1.30 bps/hr` (`+31.16 bps/day`)** portfolio-wide on `$263.941518` reconciled NAV (down from `+7.23 bps/hr` at `$47.38`).
> - **v9.0 Pure-Riskless Machine Gun Overhaul (`00:19:50 UTC` Rollout, `#28` `861/861` Tests + `#36` `PRE_DEPLOY_VERIFIED`):** Deployed **`47/346`** manifest files atomically (`backups/polymarket_predeploy_20261116_001937.tar.gz`) and reconciled **`18`** `~/.config/systemd/user/*.service.d/` drop-ins (`0` `50-cpu-pin.conf` pins remaining; `live-harvester` `PID 1046237` promoted to **`CPUWeight=2000`, `IOWeight=1000`, `Nice=-10`, unpinned `CPUAffinity=`** vs `recorder` `CPUWeight=60`/`Nice=5`, `alpha124-shadow` `CPUWeight=40`/`Nice=10`, `full-throttle-sweep`/`paa-*` `CPUWeight=25`/`Nice=15`), while keeping **`polymarket-cross-venue-shadow.service` (`PID 1021418`, `21:21:40Z`) 100% un-restarted**. Live quoting expanded immediately from `1` slot (`$38.65`) to **`7` FIFO Rank #1 resting Maker slots (`$90.35` = `34.2%` utilization, `<= $13.00` per 0-ask sub-market across `Mavericks vs. Celtics` held `889s` without 20s churn, `+$0.64` resting redeem edge, `15.12 bps/hr` portfolio-wide = `11.6x` VM breakeven, `572` WS watch tokens, `13` `LP_2A` candidates)**.

---

## 1. Authoritative Financial & NAV Reconciliation (`kraken-finland`, `2026-11-15 UTC`)

Cross-verified across `data/polymarket/live_harvester_state.json`, `data/polymarket/paa/authoritative_financial_ledger.json`, [polymarket_external_cashflows.json](file:///C:/Users/Anton/source/repos/Dominus/config/polymarket_external_cashflows.json), [audit_losing_trades.py](file:///C:/Users/Anton/source/repos/Dominus/audit_losing_trades.py), [polymarket_daily_projections.py](file:///C:/Users/Anton/source/repos/Dominus/scripts/polymarket_daily_projections.py), and [dominus_command_center.py](file:///C:/Users/Anton/source/repos/Dominus/scripts/dominus_command_center.py):

| Metric | Exact Value (USD) | Source / Formula | Verification Status |
| :--- | :--- | :--- | :--- |
| **Liquid Wallet Collateral (`live_bankroll` / `pUSD`)** | **`$263.941518`** (`$263.94`) | On-chain wrapped `pUSD` (`$263.941518`) + unwrapped `USDC.e` (`$0.00`) | **VERIFIED** (`accounting_ok = true`, `$0.000000` discrepancy) |
| **Open Positions (`active_positions`)** | **`0` open** (`$0.00` cost basis) | `0` open inventory positions (`0` disputed positions remaining); **`7`** live CLOB Maker orders at `19:08–19:11Z` (**`$131.84`** quoting / **`$132.10`** free cash = **`50.0%`** utilization, `+$1.16` resting redeem edge, `60.03 bps/hr` live / `29.98 bps/hr` portfolio-wide, `0` orphan orders), advancing to **`8`** `pending_entry_intents` by `19:12:55Z` | **VERIFIED** (`_safe_to_restart == True`) |
| **True Worst-Case Guaranteed-Floor NAV** | **`$263.941500`** (`$263.94`) | `$263.941518` liquid collateral + `$0.00` open floor haircut (`0` disputed positions) | **AUTHORITATIVE COMPOUNDING & SIZING ANCHOR** |
| **Mark-to-Bid Liquidation NAV (`portfolio_nav_mark_to_bid_usd`)** | **`$263.941500`** (`$263.94`) | `$263.941518` liquid collateral + `$0.00` open mark-to-bid value | **VERIFIED** (`$0.00` unrealized drawdown) |
| **Persisted Book Equity (`total_account_equity`)** | **`$263.941518`** (`$263.94`) | Identical to Floor NAV and Mark-to-Bid NAV now that `KMIA` has settled (`high_water_mark_usd = $303.0145` during temporary intraday `$38.96` maker fill before exit) | **VERIFIED** |
| **Signer EOA (`0x9703b71686219d34869e8fb89a93263f9e0d50a5`)** | **`~41.78 POL`** (`$0.00 USDC.e`) | Polygon gas reserve (`~$3.70`); Relayer V2 handles gasless `splitPosition`/`mergePositions`/`redeemPositions` (`100 tx/day` quota) | **VERIFIED** |

---

## 2. Historical Closure of the 4 Nov 7 `KMIA` UMA Disputed Positions (`D-001` Audit Trail)

All 4 positions from the Nov 7 `KMIA` ASOS `$` maintenance sensor dispute across Polymarket markets `6707502` and `6707503` remained **100% untouched** (`exit_order_id = None`, `unwind_order_id = None`, `0` distressed bid sales) throughout the 7-day UMA DVM dispute window, and settled automatically upon final on-chain UMA resolution on `2026-11-14 15:35:00–15:51:23 UTC`:

| `trade_id` | Sleeve / `box_type` | `market_id` | Side & Shares | Cost Basis (`Fee`) | Final UMA Outcome (`settled_at_utc`) | Realized `net_pnl_usd` | `D-001` Compliance |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `MULTI_LEG_BUNDLE_LIVE_KMIA_1794113999_318559_UNWRESID_20116898_1794111898` | `W_PRUNE1_NR0_BASKET` (`MULTI_LEG_RESIDUAL`) | `6707502` | `YES` — `17.0` sh | `$16.32` (`$0.03264`) | `NO` (`2026-11-14T15:35:00Z`) | `-$16.35` | `100%` Untouched -> Natural `SETTLED` |
| `WS_SNIPE_Miami_KMIA_688670` | `W_PRUNE1_DEAD_NO_BOND` (`SINGLE_LEG_LOCK`) | `6707503` | `NO` — `10.0` sh | `$9.77` (`$0.01120`) | `YES` (`2026-11-14T15:51:11Z`) | `-$9.78` | `100%` Untouched -> Natural `SETTLED` |
| `WS_SNIPE_Miami_KMIA_837595` | `W_PRUNE1_DEAD_NO_BOND` (`SINGLE_LEG_LOCK`) | `6707503` | `NO` — `5.0` sh | `$4.88` (`$0.00590`) | `YES` (`2026-11-14T15:51:11Z`) | `-$4.89` | `100%` Untouched -> Natural `SETTLED` |
| `WS_SNIPE_Miami_KMIA_242960` | `W_PRUNE1_DEAD_NO_BOND` (`SINGLE_LEG_LOCK`) | `6707503` | `NO` — `20.0` sh | `$19.54` (`$0.02250`) | `YES` (`2026-11-14T15:51:23Z`) | `-$19.56` | `100%` Untouched -> Natural `SETTLED` |
| **TOTAL (`4` Historical `KMIA` Positions)** | **2 Markets (`6707502`, `6707503`)** | — | **`52.0` sh** | **`$50.51`** (`$0.07224`) | **Resolved `2026-11-14 UTC`** | **`-$50.58`** | **Closed Cleanly (`0` Active Disputes)** |

---

## 3. Historical Realized P&L & Exact Record Decomposition (`195` Closed Records)

- **`audit_losing_trades.py --check` Status:** `"ALL_GOOD"` (`healthy = true`, `risk_halt = false`, `uninspected_losses_count = 0`, `live_riskless_anomalies_count = 0`, `profits_skipped = 209`, `expected_losses_ok = 15`, `bugs_fixed_and_redeployed = 30`, `total_redeployments = 73`; `V8FLOVR_UNW_7035912_1794738209` forensically remediated & recorded under `BUG_FIXED` / `PLUMBING_0_PARAM`).
- **Exact Reconciliation of All `195` `closed_positions` Records (`2026-11-15 19:08:08 UTC`):**
  - **Raw State Ledger Net P&L (`raw_state_ledger_realized_pnl_usd`):** **`-$106.079820`** (`-$106.0798` in `authoritative_financial_ledger.json`; `$13.4072` ledger-attributed fees across `$2,340.71` notional).
  - **Ledger-to-Wallet Reconciliation Adjustments:** `+$0.560000` (`CM_B3_PYTH_BARRIER_BOX` non-cash unfilled artifact -> `authoritative_financial_ledger.json` **`-$105.5198`**) plus `+$0.041190` (`V8FLOVR_UNW_7035912_1794738209` CLOB price-improvement fill cash `$7.641770` vs `taking_is_estimated=true` `$7.600580`).
  - **Verified Wallet-Cash Realized Net P&L (`verified_realized_net_profit_usd`):** **`-$105.478630`** (`-$106.079820 + $0.601190 = -$105.478630`, **`$0.000000` drift** vs on-chain `pUSD` `$263.941518` + tracked external cashflows).
- **Four-Bucket Economic Decomposition (`+$18.798100 - $0.358230 - $50.580000 - $73.338500 = -$105.478630`):**

| Regime / Sleeve Group | Closed Rows (incl. Paired Legs / Zero-Fill) | Verified Net P&L (USD) | Fees Paid (USD) | Filled Notional (USD) | Live Status in `v8.2` (`RISKLESS_PAA`) |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **1. Active & Historical Pure-Riskless Zero-Loss Sleeves (`0` Losses)** | **`147` rows** (`13` flat `PRE_SPLIT`/`LP_2A` merges, `18` zero-fill/cancelled records) | **`+$18.7981`** | **`$0.5918`** | **`$1,409.09`** | **ACTIVE (`SCALE` Tier + `v8.2` Pure-Riskless Suite)** |
| ↳ `D1_SAME_ORACLE_DOMINANCE_BOX` | `11` rows (`4W / 2L` box net, `5` zero-fill) | `+$11.9800` *(box net; `+$12.72` pre-pair)* | `$0.1890` | `$44.20` | `LIVE ACTIVE` (+ `V7_MAKER_ANCHOR_DYNAMIC_BOX`) |
| ↳ `BOND1_UMA_RESOLUTION_CARRY` | `93` rows (`89W / 0L`, `4` zero-fill) | `+$4.9181` | `$0.0569` | `$952.07` | `LIVE ACTIVE` (`v8.2` `SCALE` fan-out & bid-cap, preemptable, `$0.999` `LP_2B` recycle) |
| ↳ `MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER` | `5` rows (`5W / 0L`) | `+$0.5500` | `$0.0118` | `$46.38` | `LIVE ACTIVE` (`0%`-fee post-clinch maker) |
| ↳ `S2_RTDS_EXACT_TWAP_INTEGRATOR` | `7` rows (`4W / 0L`, `3` zero-fill) | `+$0.4700` | `$0.0276` | `$35.51` | Quarantined (`enable_s2_twap_lock_live = false`) |
| ↳ `CM_B3_PYTH_BARRIER_BOX` (wallet-reconciled) | `1` row (`1W / 0L` cash) | `+$0.3200` (`-$0.24` raw + `$0.56` adj) | `$0.2772` | `$15.84` | Paused (`legging-risk guard`) |
| ↳ `BOND2` (`7W/0L`, `+$0.22`) + `SP2` (`+$0.13`) + `SP4` (`+$0.12`) + `GAS1` (`+$0.05`) + `1` pre-Nov-7 `W_PRUNE1` (`+$0.04`) + `8` flat `PRE_SPLIT` merges + `5` flat `LP_2A` merges (`$130.00` notional) + `4` `SP3` cancels (`$0.00`) | `30` rows (`0` losses) | `+$0.5600` (`+$1.30` w/ paired `D1` leg) | `$0.0293` | `$315.09` | `BOND2`/`SP4`/`GAS1`/`LP_2A` Active; `PRE_SPLIT`/`W_PRUNE1` Quarantined |
| **2. Quarantined Non-Atomic Flash-Split Overround (`V8FLOVR_UNW_7035912_1794738209`)** | **`1` row** (`V8_FLASH_SPLIT_OVERROUND`, `OVERROUND_PARTIAL_LEG_UNWOUND`) | **`-$0.3582`** (`-$0.3994` raw est + `+$0.0412` fill adj) | *(net in payout)* | **`$8.00`** | **QUARANTINED (`enable_v8_ws_flash_split_overround = false`, `D-005`/`R-02`)** |
| **3. Historical Nov 7 `KMIA` Sensor-Dispute Positions (`Settled Nov 14`)** | **`4` rows** (`3` `W_PRUNE1_DEAD_NO_BOND`, `1` `W_PRUNE1_NR0_BASKET`) | **`-$50.5800`** | **`$0.0722`** | **`$50.51`** | **SETTLED (`<=15%` station cap + `<$500` `>=3`-leg block active)** |
| **4. Retired Pre-Lock Unhedged Directional / Non-Atomic Lattice Sleeves** | **`43` rows** (`41` filled: `30W / 11L`, `2` non-filled `SOC2`) | **`-$73.3385`** | **`$12.7432`** | **`$873.11`** | **HARD-DISABLED (`riskless_only_mode = true`)** |
| **TOTAL RECONCILED CLOSED LEDGER (`195` Records)** | **`195` rows** | **`-$105.4786`** (`-$105.5198` ledger w/o fill adj) | **`$13.4072`** | **`$2,340.71`** | **Exact On-Chain `pUSD` Match (`$0.000000` Drift)** |

---

## 4. `v8.0` Pure-Riskless Architecture, Swapless Host Envelope & Stage G Status

### 4.1 Live `v8.0` Pure-Riskless Compounding Engines (`SCALE` Tier, `$263.70` NAV)
1. **Engine 1 — Synthetic Split Execution Router (`enable_live_synth_split_router = true`):** Routes leg acquisitions via gasless Relayer V2 `splitPosition` + maker/FOK opposite-side sale whenever synthetic acquisition saves `>= 12.0 bps` over direct taker ask, with `>= 6` Relayer quota headroom and `>= 2.0x` opposite-side L2 bid depth guard (`4.5s` confirmation timeout).
2. **Engine 2A — Split Complete-Set Cover-Floor LP (`enable_v8_lp_2a_cover_floor_complete_set = true`):** Splits `$1.00` into `YES + NO` (`1` slot max, `<= 22%` reconciled NAV `~$58`), quotes post-only `SELL YES @ a_yes` & `SELL NO @ a_no` (`a_yes + a_no >= 1.02`) ONLY when 1-leg L2 unwind floor `>= +$0.0012/sh` (`20` live candidates exported), harvesting daily Polymarket liquidity reward pools + `4.0%` holding yield with automatic gasless `mergePositions` / break-even-clamped FOK unwind (`0` `CLASS_C` mid-book exposure).
3. **Engine 2B — Post-Clinch Tail-Lock Exit Optimizer (`enable_v8_lp_2b_post_clinch_tail_lock = true`):** Maintains `$0.999` resting exit asks on post-clinch winner carries (`basis <= $0.998`) in reward/holding-eligible markets with `>= $0.00` ex-reward principal floor.
4. **Engine 3 — Gasless WS Flash-Split Overround Arb (`enable_v8_ws_flash_split_overround = false`, Quarantined under `D-005`/`R-02`):** Following `V8FLOVR_UNW_7035912_1794738209` (`-$0.3582` cash on `3.5s` Polygon split confirmation bid-evaporation race), all `CTF_OVERROUND` split-then-CLOB paths now enforce post-split fresh REST L2 re-walk (`mergePositions` before any CLOB leg if `net_overround < $1.0005`), break-even residual `min_price` floor (`no` `$0.02` market dump), and exact CLOB fill-cash reconciliation, while non-pre-split `enable_v8_ws_flash_split_overround` remains `false` in live production (`D-005`/`R-02`).
5. **Engine 4 — Fee-Curve-Exact Dynamic Maker-Anchor Dominance Box (`V7_MAKER_ANCHOR_DYNAMIC_BOX`):** Quotes `0%`-fee post-only Maker anchor on Leg 1 with continuous hedge-ask monitoring (`<= $0.992` net pair cost) and `20%` crypto maker rebate awareness.
6. **Engine 5 & 6 — Hazard-Calibrated Bond Duration Carry (`V7_BOND_DURATION_CARRY`) & Multi-Rung Calendar Monotonicity Box (`V7_CALENDAR_MONOTONE_BOX`):** Continuous `bps/hr` velocity ranking (`>= 12–15 bps/hr`) with preemptive cancel-on-arb freeing resting `BOND1` bids for instant multi-leg boxes.

### 4.2 Swapless `kraken-finland` Memory, 2-vCPU Cgroup Hierarchy & Stage G SQLite Status (`D-010`)
- **Host RAM (`3,907 MiB` Physical, `MemorySwapMax=0` Enforced Across All Core + Auxiliary/PAA `--user` Services):** **`1,791 MiB` `MemAvailable`** idle / **`1,126–1,209 MiB` `MemAvailable`** during concurrent 329k-market Full-Throttle sweep (`00:37–00:47 UTC`, **`0 B` swap used**).
  - `polymarket-live-harvester.service` (`PID 1046237`, `00:19:50Z`): `224.7 MiB` (`255.9 MiB` peak, **`CPUWeight=2000`, `IOWeight=1000`, `Nice=-10`, unpinned `CPUAffinity=`**, `PM_ENFORCE_V5_TIER_SLOTS=1`, `0` `50-cpu-pin.conf` pins remaining).
  - `polymarket-alpha124-shadow.service` (`PID 1046227`, `00:19:48Z`): `778.0 MiB` (`950.2 MiB` peak vs `1,100M` cap, **`CPUWeight=40`, `Nice=10`, unpinned `CPUAffinity=`**).
  - `polymarket-cross-venue-shadow.service` (`PID 1021418`, **uninterrupted since `2026-11-15 21:21:40Z`**, `NRestarts=0`): `127.2 MiB` (`400.5 MiB` peak vs `450M` cap, `CPUWeight=50`).
  - `polymarket-recorder.service` (`PID 1046222`, `00:19:48Z`): `602.2 MiB` (`602.7 MiB` peak vs `750M` cap, **`CPUWeight=60`, `IOWeight=80`, `Nice=5`, unpinned `CPUAffinity=`**; `polymarket-recorder-eth.service` drop-in also reconciled to `CPUWeight=60`, `Nice=5`, unpinned).
  - `polymarket-directional-alpha-shadow.service` (`PID 984031`, `17:49:48Z` untouched): `121.2 MiB` (`136.2 MiB` peak vs `140M` cap).
  - `polymarket-full-throttle-sweep.service` & `polymarket-paa-*.service`: **`CPUWeight=25`, `IOWeight=25`, `Nice=15`, unpinned `CPUAffinity=`**, `MemoryHigh=212M`, `MemoryMax=220M`, `TimeoutStartSec=840` (`00:24:21Z` sweep `Result=success`, `MemoryPeak=200.1 MiB <= 220M`).
  - `0` `-p err` journal entries across `live-harvester`, `alpha124-shadow`, `cross-venue-shadow`, and `recorder` since `00:19:48Z`.
- **Stage G 6-Venue Shadow Certification (`data/cross_venue_shadow/certification_report.json` at `2026-11-16 00:41:35Z`):**
  - `6/6` certifying venues (`limitless`: **`61.52h`** @ `99.959%` uptime; `polymarket`: **`61.48h`** @ `99.892%` uptime; `predict_fun`: **`57.41h`** @ `99.985%` uptime; `sx_bet`: **`57.26h`** @ `99.942%` uptime; `forecastex`: **`14.19h`** @ `99.474%` uptime; `stx_ontario`: **`8.24h`** @ `99.899%` uptime) with **`0` Double-Zero incidents** across all 6 venues (`target_certification_hours = 168.0h`, `current_rss_mb = 156.82 MiB`).
  - `shadow_telemetry.sqlite3` = **`649.38 MiB`** (`100%` Stage G certification state & `PID 1021418` uptime preserved across `v9.0` deploy).
