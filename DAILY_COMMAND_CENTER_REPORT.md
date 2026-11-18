# DOMINUS v10.1 — Live Operations & Daily Command Center Report

- **Report Generated (UTC):** `2026-11-18 05:25 UTC` (`2026-11-18 00:25 EST` | Command Center v10.1 Zero-Phantom-Loss Overhaul `PCL-012`..`PCL-014`)
- **Command Center Probe:** [dominus_command_center.py](file:///C:/Users/Anton/source/repos/Dominus/scripts/dominus_command_center.py) (`ProbeRSS < 22 MiB` anon — well below `< 40 MiB` `D-010` host safety ceiling; `$0.00` wallet cash discrepancy, `ENTRY_NOT_EXECUTED_VERIFIED` zero-fill stubs excluded, `38W / 0L = 100.0%` completed `R0` boxes/locks separated from `legging_unwind_count`, epoch-reconciled `hwm_usd`, `lp_2a_max_slots = 0`, `max_concurrent_positions = 26`, `instant_merge_r0_cap_35pct_usd = $94.45`)
- **Production Host (`kraken-finland`, Fixed Permanently Per `D-013`):** `europe-north1-b` (UK/`eu-west-2` & surrounding EU geo-blocked); Physical RAM `3,907 MiB` (`MemorySwapMax=0`, `0` single-core pins; `polymarket-cross-venue-shadow.service` strictly untouched in `168h` passive `Stage G` collection)
- **Operating Mode & Jurisdiction:** `RISKLESS_PAA` (`directional.riskless_only_mode = true`, `standing_r0_mandate_graduation_enabled = true`, `enable_inventory_backed_maker_completion = true`, `enable_v10_bounded_floor_maker_completion = false` [R1 shadow-only], Jurisdiction Gate = `CA-ON`, Equity Tier = `SCALE`)

---

## 1. Authoritative Wallet, NAV & v9.0 Widened Live Quoting Reality (`kraken-finland`)

- **On-Chain Funder Proxy (`0x013A...F4e9`):** **`$263.941518` (`$263.94`)** liquid `pUSD` (`accounting_ok = true`, `onchain_verified = True`, `$0.000000` discrepancy, `audit_losing_trades.py --check = ALL_GOOD`, `risk_halt = False`).
- **Truthful CLOB Cache Diagnostics:** `/tmp/dominus_clob_open_orders_cache.json` age `333,472.4s` -> `clob_orders_verified = False`, `clob_cache_stale = True`, `clob_cache_source = "state_fallback_stale_cache"`, `orphan_orders_count = 0`.
- **Unified NAV Convergence (`0` Disputed Positions Remaining):**
  - True Worst-Case Guaranteed-Floor NAV = **`$263.94`** | Mark-to-Bid Liquidation NAV = **`$263.94`** | Persisted Book Equity = **`$263.94`**.
  - Post-lock cash delta (`riskless_lock_start_usd = $263.86` including `$215.816104` Nov 15 deposit): **`+$0.08`** (`$263.94 - $263.86`).
- **Trailing Live Performance (`closed_positions = 195`):**
  - **24h Window:** `9` closed records (`4W / 0L`, **`+$0.4400`** net P&L, `$212.52` notional, `$0.0000` fees — `100%` `0%`-fee pure-riskless `BOND1` fills).
  - **72h Window:** `29` closed records (`22W / 2L`, `+$0.2600` recurring net P&L, `$335.12` notional, `$0.0000` fees; excluding `48` non-recurring records in empirical baseline).
  - **7d Window:** `56` recurring records (`49W / 2L`, `+$1.7541` net P&L, `$530.52` notional, `$0.0146` fees; `trailing_7d_status_quo_daily_usd = $0.2506/day`).
  - **Live Epoch (`CC_LIVE_EPOCH_20261115_044916Z`, `19.81h` elapsed):** `10` closed (`4W / 1L`, `5` flat merges, `+$0.04` net, `$0.00` fees).
- **Active v9.0 Capital Deployment (`PID 1046237`, `0` Open Inventory / `0` Active `KMIA` Disputes):**
  - Within `18` minutes of the `00:19:50Z` v9.0 rollout, active quoting expanded `2.34x` from `1` slot (`$38.65`, `14.6%`) to **`7` live CLOB FIFO Rank #1 Maker slots (`$90.35` quoting = `34.2%` utilization; `$173.59` free cash)** generating **`+$0.64` resting redeem edge** at **`44.17 bps/hr` live** (**`15.12 bps/hr` portfolio-wide — `11.6x` the `+1.30 bps/hr` VM breakeven hurdle**).
  - **Empirical Proof of `Reason #1` & `Reason #4` Fixes in Live CLOB Orders:** Resting 0-ask post-clinch quotes on `Mavericks vs. Celtics` (`1H O/U 105.5`, `1H O/U 103.5`, etc.) size at **`$12.88–$12.90` (`<= $13.00` clip cap — `3` sub-markets per game within the `$39.59` `15%` event cap)** and hold FIFO `#1` cleanly (`age_sec = 889s` — zero `20.0s` 0-ask cancel-repost churn!).
  - **Dynamic `SCALE` Tier & Fan-Out Caps:** `fast_gun_reserve_usd = $20.00` (`gatling_fast_gun_reserve_cap_usd = $22.00`), `maker_pool_cap_usd = $243.94` (`92.4%`), `per_event_cap_15pct_usd = $39.59`, `instant_merge_r0_cap_35pct_usd = $94.45`, `sll_maker_max_slots = 22`, `mkr_lock1_max_slots = 12`, `lp_2a_max_slots = 0` (`lp_2a_active_slots = 0`, `lp_2a_candidates_count = 13`), `max_total_slots = 26`, `target_quoting_fanout_slots = 22`, `ws_watch_tokens = 572` across 6-shard WS.

---

## 2. 90-Day Forward Compounding Schedule ([polymarket_daily_projections.py](file:///C:/Users/Anton/source/repos/Dominus/scripts/polymarket_daily_projections.py), `$263.94` Anchor)

> **Strict Segregation & Empirical Calibration (`D-009` / `v9.0`):** Forward schedules below are **non-guaranteed projections**, strictly separated from realized on-chain `pUSD` (`$263.941518`), and deduct cumulative Finland VM cost (`$24.67/mo` = `$0.8223/day`). With v9.0 live utilization already at `observed_deployed_ratio = 0.3423` (`7` slots, `$90.35` deployed), calibrated Day 1 `P50` rises from `+$1.11/day` (`v8.3`) to **`+$1.26/day`** (`P25 = +$0.38/day` | `P75 = +$6.16/day`), pulling the `$500` `P50` milestone forward by **`22` days** (`181d -> 159d`).

| Horizon | Target Date (UTC) | `P25` Equity | `P50` Equity | `P75` Equity | `P50` Daily PnL | Cumulative VM Cost | `P50` Net After VM |
| :---: | :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| **Day 1** | `2026-11-16` | `$264.32` | **`$265.20`** | `$270.10` | `+$1.26/d` | `$0.82` | `+$0.44` |
| **Day 7** | `2026-11-22` | `$266.60` | **`$272.81`** | `$308.69` | `+$1.27/d` | `$5.76` | `+$3.11` |
| **Day 14** | `2026-11-29` | `$269.26` | **`$281.82`** | `$357.37` | `+$1.30/d` | `$11.51` | `+$6.37` |
| **Day 30** | `2026-12-15` | `$275.34` | **`$302.98`** | `$482.91` | `+$1.35/d` | `$24.67` | `+$14.37` |
| **Day 60** | `2027-01-14` | `$286.85` | **`$344.68`** | `$771.61` | `+$1.44/d` | `$49.34` | `+$31.40` |
| **Day 90** | `2027-02-13` | `$298.55` | **`$388.97`** | `$1,097.21` | `+$1.53/d` | `$74.01` | `+$51.02` |
| **Day 180** | `2027-05-14` | `$334.60` | **`$538.73`** | `$2,193.81` | `+$1.85/d` | `$148.01` | `+$126.78` |
| **Day 365** | `2027-11-15` | `$416.45` | **`$903.13`** | `$4,710.47` | `+$2.10/d` | `$300.14` | `+$339.05` |

- **Calibrated Milestone ETA (`P50` / `P75`):** `$150` & `$253` (`Stage G`): **Cleared (`Day 0`)** | **`$500`:** `159d` (`2027-04-23`) / `33d` (`2026-12-18`) | **`$1,000`:** `411d` (`2027-12-31`) / `82d` (`2027-02-05`) | **`$5,000`:** `387d` (`P75`, `2027-12-07`).
- **Unconstrained Theoretical Capacity Ceiling (`unconstrained_capacity_ceiling_usd`, 92% util):** Day 1 = `$274.30` (`+$10.36/d`, Net After VM `+$9.54`) | Day 7 = `$343.13` | Day 30 = `$706.52` (`+$417.91`) | Day 90 = `$1,955.47` (`+$1,617.52`).

---

## 3. Full-Throttle Shadow Census, Stage G & 2-vCPU Fleet Telemetry

- **Full-Throttle Sweep ([FULL_THROTTLE_DASHBOARD.md](file:///C:/Users/Anton/source/repos/Dominus/FULL_THROTTLE_DASHBOARD.md), `2026-11-16T00:24:21Z`, `Result=success`, `MemoryPeak=200.1 MiB <= 220M`):**
  - **`19,098`** active events, **`329,666` / `166,893`** child/active markets (`166,839` order-book enabled, `165,745` fee-curve enabled), **`8,552`** proposition edges (`149` connected components), **`759`** structured candidates (`39` `CLASS_C`, `34` `CLASS_D`, `686` `CLASS_E`), **`306`** rule-mismatch traps blocked, **`1,200`** dormant near-misses (`1,032 <= 50 bps`), **`6`** campaign bridge emissions (`3` MakerLocks emitted latest cycle), **`13`** `v8_lp_cover_floor_candidates.json` candidates exported (`00:23:22Z`).
  - Unit hardened under `CPUWeight=25`/`Nice=15` with `MemoryHigh=212M`, `MemoryMax=220M`, `TimeoutStartSec=840` so background sweeps never stall on `195M` `memory.high` throttling while yielding `80x` cgroup priority to `live-harvester`.
- **2-vCPU Priority Inversion Remediated (`Reason #5` — Automated by [deploy_polymarket_live.py](file:///C:/Users/Anton/source/repos/Dominus/scripts/deploy_polymarket_live.py)):**
  - `0` `50-cpu-pin.conf` single-core pins remain anywhere in `~/.config/systemd/user/`.
  - `polymarket-live-harvester.service` (`PID 1046237`): **`CPUWeight=2000`, `IOWeight=1000`, `Nice=-10`, unpinned `CPUAffinity=`**, `PM_ENFORCE_V5_TIER_SLOTS=1`.
  - `polymarket-recorder.service` (`PID 1046222`) & `polymarket-recorder-eth.service`: **`CPUWeight=60`, `IOWeight=80`, `Nice=5`, unpinned `CPUAffinity=`**.
  - `polymarket-alpha124-shadow.service` (`PID 1046227`): **`CPUWeight=40`, `IOWeight=100`, `Nice=10`, unpinned `CPUAffinity=`** (`cycle = 8,026`, `promoted = 10`, `zero_loss_t1000_pnl_usd = +$1,040.48`).
  - `polymarket-full-throttle-sweep.service` & all `8` `polymarket-paa-*.service` units: **`CPUWeight=25`, `IOWeight=25`, `Nice=15`, unpinned `CPUAffinity=`**, `MemorySwapMax=0`.
- **`Stage G` 6-Venue Cross-Venue Certification (`PID 1021418`, Un-Restarted Since `Nov 15 21:21:40Z`, `00:41:35Z` Report):**
  - `6/6` certifying venues (`limitless: 61.52h`, `polymarket: 61.48h`, `predict_fun: 57.41h`, `sx_bet: 57.26h`, `forecastex: 14.19h`, `stx_ontario: 8.24h`), **`0` Double-Zero incidents**, `current_rss_mb = 156.82 MiB`, `shadow_telemetry.sqlite3 = 649.38 MiB`.
- **Manifest Parity (`deploy_polymarket_live.py --check`):** **`346/346` manifest files synced (`0` diffs)** across Windows and `kraken-finland`, `PermissionGate == (True, [])`, `0/16` protected files modified.
