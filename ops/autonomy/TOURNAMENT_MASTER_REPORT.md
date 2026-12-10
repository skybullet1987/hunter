# Dominus Daily Tournament Master & Model Fleet Report

**Date:** `2026-12-10 UTC` | **Commit Checkpoints:** `PCL-129` (`afd1b89`) + `PCL-130` (deployed `16:16:58 UTC`)  
**Production Host:** `kraken-finland` (`europe-north1-b`, 2 vCPU / `3,907 MiB` RAM, **`MemorySwapMax=0B`**)  
**Overlay State (`data/polymarket/auto_grad_config_overlay.json`):** `manual_graduation_only=true`, `domain_a_frozen=true`, `allow_r0_tournament_auto_canary=true` (`2.5%`), `allow_barbell_auto_canary=true` (`3.0%`), `LP_2A` & `Domain B` locked `false` (`data/shadow_rewards_lab/auto_graduation_state.json`: `safety_halt_reasons=[]`, `barbell_status="COLLECTING"`, `barbell_ready_tracks=[]`, `awaiting_owner_tracks=[]`)

---

## 1. Real-Money Live State vs. Virtual Shadow Benchmarks (Strict Accounting Separation)

> Real on-chain balances and settled cashflows (`is_real_money=True`) are strictly isolated from unrealized MTM marks and `$1,000` virtual shadow arena simulations (`is_real_money=False`).

- **Real-Money Wallet & Ledger (`is_real_money=True`, `audit_losing_trades.py --check` @ `16:17 UTC` / `authoritative_financial_ledger.json`):**
  - **Equity Tier:** `HYPER_GROWTH` | **Risk Halt:** `False` | **Health Verdict:** `ALL_GOOD`
  - **Liquid `pUSD` Cash (`free_cash_pusd`):** **`$48.760689`** (`~$48.76`; `free_collateral_r0_usd = $38.7607`, `free_collateral_lp_usd = $28.7607`)
  - **Open Positions (`15` `GRADUATED_TOURNAMENT`, `$0.00` disputed):** `$112.11` (`$112.1079`) cost basis (`8` `T4C`, `6` `T2E`, `1` `T9J`) -> **Book Equity / Reconciled NAV = `$160.87`** (`$160.868589`)
  - **Open Mark-to-Bid Valuation (`16:17 UTC`):** `$89.79` (`unrealized_pnl_bid_usd = -$22.31`, `open_near_zero_mtm_count = 0`; ledger snapshot `15:50 UTC`: `$90.7208` MTM -> **Mark-to-Bid NAV = `$139.48`**)
  - **Cumulative Ledger:** `verified_realized_net_profit_usd = -$262.6432` | `official_lp_rewards_realized_usd = +$39.9617` | `high_water_mark_usd = $303.0145` | `drawdown_from_hwm_usd = -$163.5330`
  - **Forensic & Daemon Telemetry:** `uninspected_losses_count=0`, `live_riskless_anomalies_count=0`, `bus_and_runtime_alerts_count=0`, `profits_skipped=637`, `expected_losses_ok=19`, `bugs_fixed_and_redeployed=42`, `total_redeployments=77`, `param_wfo_queued=1`; all 4 core units `active` (`live-harvester`, `recorder`, `alpha124-shadow`, `barbell-shadow-arena`); SHM bus ages `BTC=0.22s, ETH=0.11s, SOL=0.81s, XRP=-0.03s, HYPE=0.07s`. Note `d1_probation_breaker_tripped=true` (`POST_RESET_LOSS_COUNT: losses=2/2:net=-1.59`).
- **Virtual Shadow Arena (`is_real_money=False`, `$1,000.00` virtual NAV, `PAA_SIGNING_DISABLED=1`):**
  - **`evaluate_barbell_graduation.py --remote kraken-finland` (`2026-12-10 16:17:30 UTC`, state `16:12:49 UTC`, `275.71h` / Day `11.49`, `cycles=6,450`, `RSS=166.6 MiB`):** Decision = **`HOLD_SHADOW_ALL`** (`0` unpromoted live-wired tracks pass all 12 gates). `barbell_shadow.log` shows `0` Tracebacks since `2026-12-08 17:32 UTC`, full-cycle interval `[484s..639s]` (last 8), fast-refresh `[6.60s..30.74s]` (`median 11.13s`).

---

## 2. Live-vs-Shadow Calibration Drift & Clip Weight Audit (WFO Flags Only; `0` Auto-Tweaks)

| Track | Live Status & Clip Override | Realized Live (`Closed / Parents`, `W/L`, `Net PnL`, `Fee`, `Post-Reset Fills`, `Entry Slip`) | Rolling Last-10 Settled Live (`Parents` / `Rows`) | `1.5x`-Stressed Shadow (`Clusters`, `W/L`, `1x`, `1.5x`, `PF`) | Drift / Action |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `T4C_MIDRANGE_DERIBIT_IV_SKEW` | **LIVE** (`5.0%–12.0%` NAV, `8` open) | `57` / `31` parents, `48W/8L` (`84.2%`), **`+$14.8655`** (`$214.26` not., `1.6 bps` fee, `65/88` post-reset fills, `0.0 bps` slip `n=8`, `258.2 bps` edge) | **`7W/3L, -$1.2437`** parent (`+$0.3212` rows) | `14/20` cl (`27` tr), `19W/8L`, `+$506.55` `1x` / **`+$457.08`** `1.5x`, `PF 5.84–6.37` | **FLAG FOR LOCAL PURGED WFO (`CPCV(6,2)`)** — negative rolling-10 parent EV & large live compression (`69 bps`/notional) at `12%` clip ceiling |
| `T4G_ESPORTS_BO3_MATH_RV` | **DEMOTED** (`PCL-119` `wave2_deferred`, `0` open) | `35` / `24` parents, `24W/11L`, **`-$12.3755`** (`$133.74` not., `69.7 bps` fee, `0.0 bps` slip `n=1`, `306.0 bps` edge) | **`3W/7L, -$16.9371`** parent (`-$6.7830` rows) | `16/20` cl (`16` tr), `9W/7L`, `+$4.61` `1x` / **`-$0.50`** `1.5x`, `PF 1.04` (ex-paused `MAP_WINNER`: `+$37.55` `1x` / `+$34.09` `1.5x`) | Keep demoted live; **keep soaking in shadow** (active handicaps/totals/maker `7W/3L` remain positive) |
| `T5B_KALSHI_MACRO_AND_MAKER_ORACLE` | **DEMOTED** (`PCL-119`, `0` open) -> **PRUNED (`PCL-130`)** | `113` / `72` parents, `89W/24L`, **`-$17.5354`** (`$396.44` not., `4.0 bps` fee, `0.0 bps` slip `n=3`) [Esp `+$1.25`, Sp/Pr `+$5.07`, Wx `-$23.85`] | **`6W/4L, -$11.2609`** parent (`-$7.9009` rows) | `40/20` cl (`47` tr), `17W/30L`, `-$270.74` `1x` / **`-$273.32`** `1.5x`, `PF 0.31`, **`FAIL_KEEP_SHADOW`** | **PRUNED (`PCL-130`)** — all 3 sub-engines negative (`ESPORTS -$26.48`, `SPORTS -$1.46`, `WX -$245.38` 1.5x) |
| `T2C_DERIBIT_IV_AND_MACRO_LADDERS` | **LIVE** (`9.0%` NAV, `0` open) | `3` / `3`, `2W/1L`, `+$1.0292` (`$18.60` not., `10.7 bps` fee, `3/11 = 27.3%`) | `n=3 < 10` (`2W/1L, +$1.03`) | `9/20` cl (`11` tr), `11W/0L`, `+$36.47` `1x` / `+$35.13` `1.5x`, `PF >=99.0` | Monitor (`<10` settled; slow `7650815` unwound `PCL-129`) |
| `T2E_EQUITY_COMMODITY_IV_NO` | **CANARY/LIVE** (`6` open @ `$55.95`) | `0` closed; `6` open (`6/8 = 75.0%`, `0.0 bps` slip `n=6`, `46.8 bps` fee, `437.0 bps` edge) | `n=0` | `4/20` cl (`5` tr), `5W/0L`, `+$17.90` `1x` / `+$12.67` `1.5x`, `PF >=99.0` | Collect settlements |
| `T3E_LIVE_METAR_WEATHER_LOCK` | **LIVE** (`7.5%` NAV, `0` open) | `2` / `1` parent, `2W/0L`, `+$0.5113` (`$19.19` not., `0.0 bps` fee, `2/2`) | `n=2 < 10` | `2/20` cl (`3` tr), `3W/0L`, `+$19.91` `1x` / `+$13.72` `1.5x`, `PF >=99.0` | Monitor (`<10` settled) |
| `T5G_BARRIER_VS_EXPIRY_REFLECTION_RV` | **LIVE** (`6.0%` NAV, `0` open) | `2` / `1` parent, `2W/0L`, `+$1.2175` (`$9.32` not., `56.2 bps` fee) | `n=2 < 10` | `1/20` cl (`2` tr), `2W/0L`, `+$39.33` `1x` / `+$38.58` `1.5x`, `PF >=99.0` | Monitor (`<10` settled) |
| `T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY` | **LIVE** (`7.5%` NAV, `0` open) | `3` / `2` parents, `3W/0L`, `+$2.3150` (`$13.18` not., `0.0 bps` fee, `0.0 bps` slip `n=1`, `3/14`) | `n=3 < 10` | `7/20` cl (`7` tr), `3W/4L`, `+$10.76` `1x` / `+$9.69` `1.5x`, `PF 1.27` | Monitor (`<10` settled) |
| `T9J_EQUITY_COMMODITY_MIDRANGE_SKEW_RV` | **CANARY** (`1` open @ `$7.28`) | `2` / `2`, `2W/0L`, `+$1.0300` (`$11.53` not., `0.0 bps` fee, `0.0 bps` slip `n=1`, `831.9 bps` edge) | `n=2 < 10` | `1/20` cl (`1` tr), `1W/0L`, `+$13.01` `1x` / `+$12.75` `1.5x`, `PF >=99.0` | Monitor (`<10` settled) |
| `T5H` / `T9K` / Legacy `T4B` & `T2B` | `T5H` deferred; `T9K` canary; `T4B`/`T2B` paused | `T5H`: `4` (`-$0.7765`); `T9K`: `1` (`+$1.2000`); `T4B`: `6` (`-$12.2828`); `T2B`: `1` (`-$8.5463`) | `n <= 6` | `T5H`: `5/20cl +$71.32 1.5x`; `T9K`: `0/20cl` (`6` open) | Wait on `T5H`/`T9K`; `T4B`/`T2B` remain paused |

---

## 3. Top 15 Virtual Shadow Leaderboard (`GRADUATION_REPORT.json`, Ranked by `1.5x` Stress PnL)

| # | Track | `Clusters/Req` (`n`) | `W/L` (`WR`) | `1x` PnL | `1.5x` Stress | `PF` | `CI95_lo` | `LBO` | `BSS` | Blockers |
| :-: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| 1 | `T4B_STRIKE_LADDER_CONVEXITY_RV` *(Paused)* | `13/20` (`13`) | `11/2` (`84.6%`) | `$+578.16` | `$+537.55` | `13.28` | `$+24.81` | `$+410.40` | `+0.138` | `min_clusters_met` |
| 2 | `T4C_MIDRANGE_DERIBIT_IV_SKEW` *(Live)* | `14/20` (`27`) | `19/8` (`70.4%`) | `$+506.55` | `$+457.08` | `6.37` | `$+18.86` | `$+398.65` | `+0.104` | `min_clusters_met` |
| 3 | `T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES` | `5/20` (`5`) | `2/3` (`40.0%`) | `$+73.51` | `$+71.32` | `2.52` | `$-15.03` | `$+11.18` | `+0.068` | `min_clusters_met`, `ci95_lo_positive` |
| 4 | `T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV` | `4/20` (`4`) | `3/1` (`75.0%`) | `$+67.07` | `$+65.68` | `4.68` | `$-0.48` | `$+28.58` | `+0.196` | `min_clusters_met`, `ci95_lo_positive` |
| 5 | `T4H_KALSHI_ORACLE_LAG` *(Paused)* | `13/20` (`20`) | `11/9` (`55.0%`) | `$+71.78` | `$+55.80` | `1.26` | `$-9.85` | `$-6.96` | `-0.082` | `min_clusters`, `pf`, `ci95`, `bss`, `lbo` |
| 6 | `T5G_BARRIER_VS_EXPIRY_REFLECTION_RV` *(Live)* | `1/20` (`2`) | `2/0` (`100.0%`) | `$+39.33` | `$+38.58` | `99.00` | `$-999.00` | `$+0.00` | `+0.171` | `min_clusters`, `ci95`, `lbo` |
| 7 | `T2C_DERIBIT_IV_AND_MACRO_LADDERS` *(Live)* | `9/20` (`11`) | `11/0` (`100.0%`) | `$+36.47` | `$+35.13` | `99.00` | `$+3.23` | `$+28.87` | `+0.455` | `min_clusters_met` |
| 8 | `T8A_KALSHI_EXTENDED_ESPORTS_ORACLE` | `3/20` (`3`) | `2/1` (`66.7%`) | `$+16.88` | `$+16.38` | `3.62` | `$-1.27` | `$+2.62` | `+0.065` | `min_clusters_met`, `ci95_lo_positive` |
| 9 | `T3E_LIVE_METAR_WEATHER_LOCK` *(Live)* | `2/20` (`3`) | `3/0` (`100.0%`) | `$+19.91` | `$+13.72` | `99.00` | `$+6.16` | `$+6.16` | `+0.979` | `min_clusters_met` |
| 10 | `T9J_EQUITY_COMMODITY_MIDRANGE_SKEW_RV` | `1/20` (`1`) | `1/0` (`100.0%`) | `$+13.01` | `$+12.75` | `99.00` | `$-999.00` | `$+0.00` | `+0.128` | `min_clusters`, `ci95`, `lbo` |
| 11 | `T2E_EQUITY_COMMODITY_IV_NO` | `4/20` (`5`) | `5/0` (`100.0%`) | `$+17.90` | `$+12.67` | `99.00` | `$+1.99` | `$+8.01` | `+0.413` | `min_clusters_met` (`15` open) |
| 12 | `T8B_KALSHI_TENNIS_SHARP_ORACLE` | `1/20` (`1`) | `1/0` (`100.0%`) | `$+10.14` | `$+9.92` | `99.00` | `$-999.00` | `$+0.00` | `+0.171` | `min_clusters`, `ci95`, `lbo` |
| 13 | `T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY` *(Live)* | `7/20` (`7`) | `3/4` (`42.9%`) | `$+10.76` | `$+9.69` | `1.27` | `$-7.93` | `$-23.42` | `+0.010` | `min_clusters`, `pf`, `ci95`, `bss`, `lbo` |
| 14 | `T10A_PINNACLE_MULTI_SPORT_SHARP_MAKER` | `3/20` (`3`) | `2/1` (`66.7%`) | `$+9.22` | `$+8.86` | `2.10` | `$-2.88` | `$-0.31` | `+0.054` | `min_clusters`, `ci95`, `lbo` |
| 15 | `T4I_CLOSING_HOUR_DRIFT` | `4/25` (`4`) | `4/0` (`100.0%`) | `$+8.84` | `$+8.19` | `99.00` | `$+1.51` | `$+5.78` | `+0.596` | `min_clusters_met` |

---

## 4. Feed Health, `R0_01..R0_36` Signal Funnel & Fair-Prob Parity Audit

- **Wave-6/7/8 `R0` Funnel:** **`128` unique `signals_seen` vs `503` `ttl_renewals`**, **`0` simulated fills** (`barbell_shadow_state.json`). Unfilled expiry reasons: `TTL_EXPIRED=245`, `BOX_COST_EXCEEDED=3`. Tape / book diagnostics (`evaluate_barbell_graduation.py --remote` @ `16:17:30 UTC`): `ZERO_VOL_COOLDOWN_SKIP=518`, `ZERO_VOL_PREFILTER_SKIP=468`, `TAPE_ZERO_VOL=192`, `TAPE_ABOVE_LIMIT=2`. Note `R0_31` had `TTL_EXPIRED=2, TAPE_ZERO_VOL=2` from `PCL-115` `shadow_experiment_only` with zero `signals_seen` inflation.
- **Feed & Parser Probes:** `books=2773/2861 (96.9%)`, `events=68`, `espn_games=197 (60 with_odds)`, `pinnacle_lines=484`, `pinnacle_soccer_lines=738`, `metar_stations=34`, `iowa_cli_stations=7`. Expected paused-feed flags: `feeds_ok.hrrr=false`, `reward_pools=0`, `xtracker=0`. Direct Gamma/API probes confirmed Polymarket weather `resolutionSource` = `aviationweather.gov/api/data/metar?ids=XXXX` (`R0_30` clean), `movie_events=12` Box Office brackets only (`KXRT` Rotten Tomatoes `T9E` benignly 0 matches), and `gaming_events=0` (`steam_games=0` for `R0_36`).
- **Shadow-vs-Live Fair-Prob Parity (`barbell_live_fair_probs.json`):** `500` `markets` + `87` `markets_by_track`. All `15` live open positions (`8` `T4C`, `6` `T2E`, `1` `T9J`) carry fresh own-track fair probs (`T4C` isolated from `T2C` inside `markets_by_track`; `T2E`/`T9J` single-track matched directly in `markets`, preserving `vol_safety_mult=1.10` and Cornish-Fisher parity). `T2C`, `T2E`, `T3E`, `T5G`, `T5J`, `T8D`, `T8A`, `T10A` parity verified; `T4I_CLOSING_HOUR_DRIFT` (`4/25` clusters) lacks continuous non-signal `fair_prob` updates and remains flagged as a pre-graduation blocker.

---

## 5. Host CPU Hygiene, Shadow Pruning (`PCL-130`), Candidate Cadence Gate & Verification

- **2-vCPU Load & New Candidate Gate:** `kraken-finland` load average sat above threshold (`15m load = 2.53–2.74 >= 2.0`, post-deploy `3.64 3.70 3.17`). Per strict cadence & CPU rules (`< 2.0` required), **`0` new shadow candidates added today**.
- **Shadow Pruning (`PCL-130`):** Paused **`T5B_KALSHI_MACRO_AND_MAKER_ORACLE`** in `PAUSED_LIVE_SHADOW_TRACKS` (`53 -> 54` paused / `40 -> 39` active; retained in `TRACK_IDS` for honest `DSR n_trials=93`, settling existing `T5B` open positions), mirrored into `scripts/evaluate_barbell_graduation.py`, extracted `_needs_kalshi_t5b_feed()` in `scripts/barbell_shadow_arena.py` to skip `fetch_kalshi_t5b_macro_and_ext_sports()` (`16+` Kalshi endpoints / `610` rows/cycle) in both `run_live_fast_refresh()` and `run_live_cycle()` while `T5B` and `T2B` are paused, and registered `tests/test_pcl130_t5b_shadow_pruning_and_feed_gate.py`.
- **Verification Results:**
  - `PermissionGate.inspect_candidate_diff`: `(True, [])` (`0/16` protected files touched, pure LF `0` CRLF, `POLICY_CHANGE_LEDGER.md` <-> `ops/autonomy/POLICY_CHANGE_LEDGER.md` byte-identical).
  - Targeted unit tests: `test_pcl069` + `test_pcl130` (`17/17 OK` in `27.71s`), 10-suite regression batch (`65/65 OK` in `42.72s`), `verify_prod_runtime_contracts.py` (`8` contracts OK in `313.7ms`, 3 Linux-only checks skipped on Windows dev).
  - Atomic deploy under workspace lock: `LOCAL_QA_GATE_OK (111 suites passed in 384.39s)`, remote swapless stage gate `SWAPLESS_SAFE_STAGE_GATE_OK (501 files, RSS=35.1 MiB, SwapTotal=0)`, backup `/home/skybullet1987/quant_pipeline/backups/polymarket_predeploy_20261210_161620.tar.gz`, `harvester_deploy_mode=SKIPPED_NO_HARVESTER_CODE_CHANGE`, `polymarket-barbell-shadow-arena.service` active (`16:16:58 UTC`).
  - Post-deploy verification: `scripts/deploy_polymarket_live.py --check` (`0/501` diffs), `audit_losing_trades.py --check` (`ALL_GOOD`), `scripts/evaluate_barbell_graduation.py --remote kraken-finland` (`HOLD_SHADOW_ALL`, `dsr_n_trials=93`).
