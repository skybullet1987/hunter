# DOMINUS v10.1 — Live Operations & Daily Command Center Report

- **Report Generated (UTC):** `2026-11-18 12:57:53 UTC` (`2026-11-18 07:57:53 EST` | Command Center v6.3 / Dominus v10.1.1 Zero-Phantom-Loss Overhaul `PCL-012`..`PCL-014`)
- **Command Center Probe:** [dominus_command_center.py](scripts/dominus_command_center.py) (`ProbeRSS = 15.47 MiB` anon / `24.79 MiB` VmRSS total — well below `< 40 MiB` `D-010` host safety ceiling; `$0.00` wallet cash discrepancy, `ENTRY_NOT_EXECUTED_VERIFIED` zero-fill stubs excluded, `42W / 0L = 100.0%` Pure Riskless Live [`+2` flat merges, `+$8.79` wallet cash] separated from `legging_unwind_count = 1` [`-$0.92`] and `quarantined_unwind_count = 1` [`-$0.40`], epoch-reconciled `hwm_usd = $271.33`, `lp_2a_max_slots = 0`, `max_concurrent_positions = 26`, `instant_merge_r0_cap_35pct_usd = $94.94`)
- **Production Host (`kraken-finland`, Fixed Permanently Per `D-013`):** `europe-north1-b` (UK/`eu-west-2` & surrounding EU geo-blocked); Physical RAM `3,907 MiB` (`1,228 MiB` available, `2,679 MiB` used, `SwapTotal = 4,095 MiB`, `MemorySwapMax=0` enforced across trading/PAA cgroups, `0` single-core pins; `polymarket-cross-venue-shadow.service` strictly untouched in `168h` passive `Stage G` collection)
- **Operating Mode & Jurisdiction:** `RISKLESS_PAA` (`directional.riskless_only_mode = true`, `standing_r0_mandate_graduation_enabled = true`, `enable_inventory_backed_maker_completion = true`, `enable_v10_bounded_floor_maker_completion = false` [R1 shadow-only], Jurisdiction Gate = `CA-ON`, Equity Tier = `SCALE`)

---

## 1. Authoritative Wallet, NAV & Live Quoting Reality (`kraken-finland`)

- **On-Chain Funder Proxy (`0x013A...F4e9`):** **`$259.33`** (`$259.330861`) liquid `pUSD` (`onchain_verified = True`, `$0.00` discrepancy vs `state_bankroll_usd = $259.33`, `audit_losing_trades.py --check = ALL_GOOD`, `risk_halt = False`, `accounting_safeguard_active = False`, Relayer V2 quota `5 / 100` used).
- **Truthful CLOB Cache Diagnostics:** `clob_cache_age_sec = 5.3s` -> `clob_orders_verified = True`, `clob_cache_stale = False`, `clob_cache_source = "clob_cache_fresh"`, `orphan_orders_count = 0`, `empty_ask_book_orders_count = 0`.
- **Unified NAV Convergence (`0` Disputed Positions Remaining):**
  - True Worst-Case Guaranteed-Floor NAV = **`$271.27`** (`sizing_nav_basis = reconciled_floor_nav_usd`) | Mark-to-Bid Liquidation NAV = **`$271.22`** (`mtm_bid_equity_usd`) | Persisted Book Equity = **`$271.27`**.
  - `kmia_disputed_count = 0`, `kmia_untouched_ok = True`, `kmia_exit_or_unwind_orders = 0`. Post-lock delta (`riskless_lock_start_usd = $263.86`, `net_deposits_post_lock_usd = $0.00`): **`+$7.41`** (`+2.8%`).
- **Trailing Live Performance (`closed_positions = 248` per `audit_losing_trades.py --check`):**
  - **24h Window:** `16` closed records (`11W / 0L`, **`+$1.8714`** net P&L, `$333.56` notional, `$0.2070` fees, `2.87 bps/hr`, net after VM **`+$1.0491/d`** — clears `$0.8223/d` VM hurdle).
  - **72h Window:** `61` closed records (`43W / 1L`, **`+$7.4525`** net P&L, `$1,128.75` notional, `$0.9530` fees, `+$2.4842/d`, `3.82 bps/hr`, net after VM `+$1.6619/d`).
  - **7d Window:** `90` recurring records (`70W / 3L`, **`+$7.7525`** net P&L, `$1,345.76` notional, `$0.9558` fees, `trailing_7d_status_quo_daily_usd = $1.1075/day`, `1.70 bps/hr`, net after VM `+$0.2852/d`; excluding `48` non-recurring records in empirical baseline).
  - **Live Epoch (`CC_LIVE_EPOCH_20261115_044916Z`, `80.14h` elapsed):** `63` closed (`42W / 2L`, `+$7.47` net [`+$7.25` raw], `$0.95` fees; `167` pre-reset trades archived; `today = 5W / 0L, +$1.42`).
- **Active Capital Deployment (`PID 1354676`, `1` Open Position / `1` `CLOB_VERIFIED` Resting Order):**
  - Open Position: `MKR_LOCK1_LIVE_SPORTS_TOTALS_1794938440_80316` (`BOND1_UMA_RESOLUTION_CARRY`, `Deportivo Madryn vs. CD Maipu: O/U 2.5` `YES` x `12.0` sh @ `$0.995` = `$11.94` notional, MTM bid `$11.89`, `HOLD_TO_MATURITY_LOCK`).
  - Active CLOB Quoting (`clob_cache_fresh`): **`1` live FIFO Rank #1 Maker order (`$11.89` quoting = `4.6%` cash utilization; `$247.44` [`95.4%`] idle free cash)** — `BUY Over` x `12.00` @ `$0.9910` (`age_sec = 12s`, `rem_min = 14.7`, `ask_depth_usd = $1,234.71`, `empty_ask_book = False`) generating **`+$0.11` resting redeem edge** at **`432.0 bps/hr` live** (**`18.93 bps/hr` portfolio-wide — `15.0x` the `1.26 bps/hr` [`30.2 bps/day`] VM breakeven hurdle**).
  - Live Harvester Funnel (`_ft_live_funnel` at `12:58:11 UTC`): `candidates_received = 64,334`, `ft_bridge_received = 2,643`, `taker_evaluated = 341` -> `taker_executed = 7` (`D1 = 6`, `GAS1 = 1`), `maker_spawned = 20,461` -> `maker_posted = 5,800` -> `maker_filled = 62` (`BOND1 = 58`, `BOND2 = 3`, `MKR_LOCK1 = 1`), `dormant_fast_rescan_tokens = 1,200` tokens (`130` `pair_specs`, age `264.9s`).
- **Dynamic `SCALE` Tier & Fan-Out Caps:** `fast_gun_reserve_usd = $20.00`, `maker_pool_cap_usd = $251.27` (`92.6%`), `per_event_cap_15pct_usd = $40.69`, `instant_merge_r0_cap_35pct_usd = $94.94`, `max_exposure_usd = $248.96`, `riskless_ruin_floor_usd = $30.00`, `sll_maker_max_slots = 22`, `mkr_lock1_max_slots = 12`, `lp_2a_max_slots = 0` (`lp_2a_active_slots = 0`, `lp_2a_candidates_count = 16`, `lp_2a_scan_age_sec = 238.6s`), `max_total_slots = 26`, `max_concurrent_positions = 26`, `target_quoting_fanout_slots = 22`, `ws_watch_tokens = 1,500` (`6`-shard WS, `1,400` pinned).

---

## 2. 90-Day Forward Compounding Schedule ([polymarket_daily_projections.py](scripts/polymarket_daily_projections.py), `$271.33` Floor Anchor)

> **Strict Segregation & Empirical Calibration (`D-009` / `v8.1`):** Forward schedules below (`generated_at_utc = 2026-11-18T12:57:42Z`, `model = v8.1_full_throttle_riskless_velocity`, `mode = empirical_funnel_and_config_gated`) are **non-guaranteed projections**, strictly separated from realized on-chain `pUSD` (`$259.330861`), and deduct cumulative Finland VM cost (`$24.67/mo` = `$0.8223/day`). Calibrated Day 1 rates stand at `P25 = +$0.31/day` | **`P50 = +$1.01/day`** | `P75 = +$5.63/day` (vs. empirical trailing 7d `+$1.11/day` and 24h `+$1.87/day`).

| Horizon | Target Date (UTC) | `P25` Equity | `P50` Equity | `P75` Equity | `P50` Daily PnL | Cumulative VM Cost | `P50` Net After VM |
| :---: | :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| **Day 1** | `2026-11-18` | `$271.58` | **`$272.28`** | `$276.90` | `+$1.01/d` | `$0.82` | `+$0.19` |
| **Day 7** | `2026-11-24` | `$273.44` | **`$278.38`** | `$312.07` | `+$1.03/d` | `$5.76` | `+$1.36` |
| **Day 14** | `2026-12-01` | `$275.61` | **`$285.60`** | `$356.20` | `+$1.04/d` | `$11.51` | `+$2.82` |
| **Day 30** | `2026-12-17` | `$280.57` | **`$302.41`** | `$469.36` | `+$1.07/d` | `$24.67` | `+$6.47` |
| **Day 60** | `2027-01-16` | `$289.87` | **`$335.21`** | `$729.92` | `+$1.12/d` | `$49.34` | `+$14.60` |
| **Day 90** | `2027-02-15` | `$299.46` | **`$369.98`** | `$1,022.03` | `+$1.18/d` | `$74.01` | `+$24.70` |
| **Day 180** | `2027-05-16` | `$329.07` | **`$484.13`** | `$2,021.84` | `+$1.35/d` | `$148.01` | `+$64.85` |
| **Day 365** | `2027-11-17` | `$393.61` | **`$771.64`** | `$4,324.64` | `+$1.64/d` | `$300.14` | `+$200.23` |

- **Calibrated Milestone ETA (`P50` / `P75`):** `$150` & `$253` (`Stage G`): **Cleared (`Day 0`)** | **`$500`:** `192d` (`2027-05-28`) / `35d` (`2026-12-22`) | **`$5,000`:** `419d` (`P75`, `2028-01-10`).
- **Unconstrained Theoretical Capacity Ceiling (`unconstrained_capacity_ceiling_usd`, `92%` util):** Day 1 = `$281.87` (`+$10.60/d`, Net After VM `+$9.78`) | Day 7 = `$352.06` (`+$75.03` Net) | Day 30 = `$719.68` (`+$423.74` Net) | Day 90 = `$1,970.81` (`+$1,625.53` Net).

---

## 3. Full-Throttle Shadow Census, Stage G & 2-vCPU Fleet Telemetry

- **Full-Throttle Sweep ([FULL_THROTTLE_DASHBOARD.md](FULL_THROTTLE_DASHBOARD.md), `2026-11-18T12:54:40Z`, `Result=success`, `MemoryPeak=195.6 MiB / 220 MiB`):**
  - **`18,479`** active events, **`321,362` / `164,576`** total/active markets (`164,522` order-book enabled, `163,472` fee-curve enabled, `328,956` tradable tokens, `5,351` NegRisk + `1,770` augmented), **`3,251`** proposition edges (`34` verified multi-market components), **`786`** evaluated candidates (`0` `CLASS_A/B`, `43` `CLASS_C`, `42` `CLASS_D`, `701` `CLASS_E`), **`239`** rule-mismatch traps blocked, **`1,200`** dormant near-misses (`1,200 <= 50 bps`), **`2`** campaign bridge emissions (`0` latest cycle).
  - Unit hardened under `CPUWeight=25`/`Nice=15` with `MemoryHigh=212M`, `MemoryMax=220M`, `MemorySwapMax=0`, `TimeoutStartSec=840` so background sweeps yield `80x` cgroup priority to `live-harvester`.
- **2-vCPU Priority Cgroups, Memory & PID Telemetry (`0` `50-cpu-pin.conf` pins; automated by [deploy_polymarket_live.py](scripts/deploy_polymarket_live.py)):**
  - `polymarket-live-harvester.service` (`PID 1354676`, `active/running` since `2026-11-18 06:55:23 UTC`): **`CPUWeight=2000`, `IOWeight=1000`, `Nice=-10`, unpinned `CPUAffinity=`**, `MemoryCurrent = 239.9 MiB` (`MemoryPeak = 251.8 MiB`, `MemorySwapMax=0`).
  - `polymarket-recorder.service` (`PID 1373685`, `active/running` since `2026-11-18 12:35:50 UTC`): **`CPUWeight=60`, `IOWeight=80`, `Nice=5`, unpinned `CPUAffinity=`**, `MemoryCurrent = 725.4 MiB` (`MemoryPeak = 725.4 MiB`; `L2Recorder = 733,911 frames`, `50.05 MB` across `12` archive files / `12.0 MB` daily cap).
  - `polymarket-alpha124-shadow.service` (`PID 1372857`, `active/running` since `2026-11-18 12:18:46 UTC`): **`CPUWeight=40`, `IOWeight=100`, `Nice=10`, unpinned `CPUAffinity=`**, `MemoryCurrent = 784.9 MiB` (`MemoryPeak = 950.2 MiB`; `cycle = 30,670`, `promoted = 10`, `zero_loss_t1000_pnl_usd = +$754.65` [`214W/0L`]).
  - `polymarket-directional-alpha-shadow.service` (`PID 1256625`, `active/running` since `2026-11-17 05:12:49 UTC`): **`CPUWeight=40`, `IOWeight=50`, `Nice=10`, unpinned `CPUAffinity=`**, `MemoryCurrent = 86.4 MiB` (`MemoryPeak = 133.7 MiB`).
  - `polymarket-full-throttle-sweep.service` (`PID 0`, `inactive/dead` between 15m timer runs) & `polymarket-paa-*.service` units: **`CPUWeight=25`, `IOWeight=25`, `Nice=15`, unpinned `CPUAffinity=`**, `MemorySwapMax=0`; all **`12`** user timers active (`9` PAA + `3` operational) + `polymarket-paa-director-event.path`; root `paa-system-supervisor.timer = inactive`.
- **`Stage G` 6-Venue Cross-Venue Certification (`polymarket-cross-venue-shadow.service`, `PID 1021418`, Untouched Since `Sun 2026-11-15 21:21:40 UTC`, `12:58:49Z` Report):**
  - `CPUWeight=50`, `IOWeight=100`, `Nice=19`, `MemoryCurrent = 208.4 MiB` (`MemoryPeak = 400.5 MiB`, `current_rss_mb = 237.37 MiB`), `shadow_telemetry.sqlite3 = 649.38 MiB`.
  - `6/6` certifying venues (`limitless: 96.28h [99.974%]`, `polymarket: 96.24h [99.931%]`, `predict_fun: 92.16h [99.991%]`, `sx_bet: 92.00h [99.946%]`, `forecastex: 19.73h [99.579%]`, `stx_ontario: 13.51h [97.887%]`), `cycles_completed = 11,703`, `matched_pairs_seen = 41`, `locked_complete_baskets = 3,893`, **`0` Double-Zero incidents**, `CROSS_VENUE_LIVE_EXECUTION_ENABLED = false`.
- **Manifest Parity ([deploy_polymarket_live.py](scripts/deploy_polymarket_live.py) `--dry-run`):** **`353/353` local files validated**, **`350/353` synced with `kraken-finland`** (`3` local-only diffs: `FULL_THROTTLE_DASHBOARD.md`, `scripts/dominus_command_center.py`, `tests/test_live_ops_command_center_and_projections.py`; `0` trading/config diffs), `PermissionGate == (True, [])`, `0/16` protected files modified.
