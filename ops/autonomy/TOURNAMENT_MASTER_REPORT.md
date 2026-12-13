# DOMINUS Daily Tournament Master & Model Fleet Architect Report

**Date / Audit Time:** `2026-12-13 16:20 UTC`  
**Host:** `kraken-finland` (`europe-north1-b`, `2` vCPU, `3,907 MiB` RAM, **`0 B` swap used / `Swap: 4095 0`**)  
**Charter / Operating Mode:** DOMINUS `v11.0` Dual-Bucket Positive-CLV Hybrid (`PCL-153`..`PCL-163`, `directional.riskless_only_mode=true`, `HYPER_GROWTH`, `1.0x` spot collateralized)

---

## 1. Real-Money Ledger vs. Unrealized Marks vs. Virtual Shadow Benchmarks

| Scope | Authoritative Balance / Result | Notes & Verification Source |
| :--- | :--- | :--- |
| **Real-Money Liquid `pUSD` (`sig_type=3`)** | **`$116.47`** (`$116.474754`) | On-chain / `audit_losing_trades.py --check` (`ALL_GOOD`, `risk_halt=false`) |
| **Real-Money Open Cost Basis (`4` positions)** | **`$10.79`** | `2` `R0_40` paired legs (`7393476_7404247_A/B`, `D-001` dispute held) + `2` `T4C` open legs (`7660121`, `7660123`) |
| **Real-Money Open Mark-to-Bid (Unrealized)** | **`$10.67`** (`-$0.12` MtB PnL) | `0` near-zero MTM trap positions (`open_near_zero_mtm_count=0`) |
| **Real-Money Reconciled NAV / Book Equity** | **`$125.66` NAV** / **`$127.26` Book Equity** | `barbell_v11_hwm_usd=$126.2698` (`-0.48%` below peak; inside `-10%` `POL-30` Kelly-halving threshold) |
| **Virtual `$1,000` Shadow Arena Benchmark** | `$1,000.00` virtual pool, Cycle `6985` | `evaluate_barbell_graduation.py --remote kraken-finland` (`Day 14.49`, **`0` real dollars**) |

- **Forensic Health (`audit_losing_trades.py --check`):** `healthy=true`, `500` closed live positions (`0` uninspected losses, `0` live riskless anomalies, `0` bus/runtime alerts, `profits_skipped=657`, `expected_losses_ok=20`, `bugs_fixed_and_redeployed=42`, `total_redeployments=77`, `param_wfo_queued=1`).
- **Daemons & SHM Tick Ages:** `live_harvester`, `recorder`, `alpha124_shadow`, `barbell_shadow_arena`, and `full_throttle_sweep.timer` all `active`; SHM ages `BTC=-0.06s`, `ETH=0.51s`, `SOL=0.08s`, `XRP=0.25s`, `HYPE=0.99s`.

---

## 2. Graduation Scorecard, Overlay & Fleet Roster (`103` Tracks; `dsr_n_trials=103`)

- **Overlay (`auto_grad_config_overlay.json`) & `auto_graduation_state.json`:** `manual_graduation_only=true`, `domain_a_frozen=true`, `allow_r0_tournament_auto_canary=false`, `allow_barbell_auto_canary=false`, selective caps (`2.5%` `R0` / `3.0%` Barbell, `awaiting_owner_tracks=[]`).
- **Silence TTL Summary (`evaluate_barbell_graduation.py`):** `ACTIVE=21`, `OK_QUIET=4`, `PAUSED=45`, `PAUSED_DRAINING=8`, `RETIRED_STRUCTURAL=1`, `SIGNALS_NO_FILLS=17`, `SIGNALS_NO_FILLS_AUDIT=2` (`T2B_SPORTS_SHARP_ANCHOR`, `T4A_CRYPTO_RANGE_VS_ABOVE_PARITY` — repaired `PCL-158`), `SOAKING=5` (`T15C`, `R0_37`, `R0_41`, `R0_42`, `R0_43`), `audit_parser_tracks=[]`, `pause_candidate_tracks=[]`.

### Top Shadow Tracks (`$1,000` Virtual Account — Never Conflate with Live Cash)

| Track | Closed (`W/L`, `WR`) | Clusters / Req | 1x PnL | **1.5x PnL** | PF (`1.5x`) | CI95 (`1.5x`) | BSS | Mirror `1.5x` (`W/L`) | Settled CLV (`N`) | Status / Action |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| `T4B_STRIKE_LADDER_CONVEXITY_RV` | `15` (`11/4`, `73%`) | `15/20` | `$+562.17` | **`$+521.56`** | `9.27` | `[+256.03, +805.56]` | `+0.128` | `$+87.74` (`4/0`) | `+3383.8 bps` (`2`) | Live-quarantined (`D-018`; open CLV `-1432.6 bps` `N=5`) |
| `T4C_MIDRANGE_DERIBIT_IV_SKEW` | `37` (`24/13`, `65%`) | **`20/20`** | `$+534.91` | **`$+482.93`** | `4.62` | `[+144.84, +841.93]` | `+0.090` | `$+71.59` (`12/1`) | `+253.8 bps` (`13`) | **PASS (`13/13`) — Already Live (`9.0%` ov)** |
| `T2C_DERIBIT_IV_AND_MACRO_LADDERS` | `16` (`16/0`, `100%`) | `14/20` | `$+83.44` | **`$+81.06`** | `>=99.0` | `[+48.63, +136.04]` | `+0.262` | `$+40.98` (`7/0`) | `+1135.9 bps` (`5`) | **Live (`7.5%` ov, `3.5d` `PCL-161`)** |
| `T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES` | `5` (`2/3`, `40%`) | `5/20` | `$+73.51` | **`$+71.32`** | `2.47` | `[-65.52, +217.82]` | `+0.068` | `$+0.00` (`0/0`) | `+150.0 bps` (`1`) | Live-quarantined (`D-018`); shadow CI crosses 0 |
| `T10C_KALSHI_LONGTAIL_LOWFEE_ORACLE` | `5` (`3/2`, `60%`) | `5/20` | `$+71.74` | **`$+69.25`** | `2.77` | `[-52.59, +214.66]` | `+0.051` | `$+25.59` (`3/0`) | `+687.5 bps` (`4`) | Soaking / accumulating clusters |
| `T9J_EQUITY_COMMODITY_MIDRANGE_SKEW_RV` | `4` (`3/1`, `75%`) | `4/20` | `$+61.59` | **`$+60.18`** | `7.27` | `[+6.30, +114.07]` | `+0.161` | `$+17.90` (`3/0`) | `+1088.0 bps` (`4`) | Live-quarantined (`D-018`); shadow only |
| `T5G_BARRIER_VS_EXPIRY_REFLECTION_RV` | `4` (`3/1`, `75%`) | `3/20` | `$+46.64` | **`$+45.55`** | `5.29` | `[-31.83, +115.74]` | `+0.103` | `$+9.54` (`2/0`) | `+1947.5 bps` (`2`) | **Live (`6.0%` ov; `PCL-163` isolated)** |
| `T12C_META_ENSEMBLE_AND_CONTRADICTION_VETO_TRACK` | `1` (`1/0`, `100%`) | `1/20` | `$+20.33` | **`$+19.79`** | `>=99.0` | `n<2` | `+0.112` | `$+9.97` (`3/0`) | `+2150.0 bps` (`1`) | Shadow (`6` open, `+52.3 bps` open CLV) |
| `T8A_KALSHI_EXTENDED_ESPORTS_ORACLE` | `3` (`2/1`, `67%`) | `3/20` | `$+16.88` | **`$+16.38`** | `3.55` | `[-19.29, +41.90]` | `+0.065` | `$+8.38` (`2/0`) | `+83.3 bps` (`3`) | Hold shadow |
| `T8B_KALSHI_TENNIS_SHARP_ORACLE` | `2` (`2/0`, `100%`) | `2/20` | `$+16.71` | **`$+16.35`** | `>=99.0` | `[+12.85, +19.84]` | `+0.139` | `$+1.25` (`2/0`) | `+436.4 bps` (`2`) | Hold shadow |
| `T3E_LIVE_METAR_WEATHER_LOCK` | `3` (`3/0`, `100%`) | `2/20` | `$+19.91` | **`$+13.72`** | `>=99.0` | `[+3.30, +24.13]` | `+0.979` | `$+0.00` (`0/0`) | `--` | Hold shadow (`POL-27` wait) |
| `T2D_MENTIONS_AND_HAWKES_COUNTS` | `17` (`10/7`, `59%`) | `5/20` | `$+14.21` | **`$+4.46`** | `1.02` | `[-211.65, +206.32]` | `-0.180` | `--` | `--` | Paused (`PAUSED_DRAINING`) |
| `T2E_EQUITY_COMMODITY_IV_NO` | `22` (`21/1`, `95%`) | `10/20` | `$+20.32` | **`$+3.58`** | `1.07` | `[-114.75, +78.73]` | `-0.022` | `$+0.00` (`0/0`) | `+143.6 bps` (`17`) | Live-quarantined (`D-018`) |
| `T5E_FED_SOFR_AND_SUM_CONVOLUTION` | `1` (`1/0`, `100%`) | `1/20` | `$+1.76` | **`$+1.71`** | `>=99.0` | `n<2` | `+0.944` | `$+1.33` (`1/0`) | `--` | Paused (`PAUSED_DRAINING`) |
| `S2_NEGRISK_PRESPLIT_YES` | `22` (`12/8`, `60%`) | `20/50` | `$+2.80` | **`$+0.85`** | `1.30` | `[-3.29, +5.11]` | `--` | `--` | `--` | Paused / shadow |

---

## 3. Feed Health, Wave-6/7 `R0` Funnel & Fair-Prob Parity Audit

- **Feed Health:** `books=2841/2950` (`96.3%`), `events=74`, `kalshi_px_quotes=93` (`PCL-161` `/events` ATM unlock), `espn_games=339` (`87` with odds), `pinnacle_lines=259`, `pinnacle_soccer_lines=424`, `feeds_ok`: `core=true`, `deribit=true`, `espn=true`, `reward_pools=true`, `hrrr=false` (expected while `T3A` weather is in `PAUSED_LIVE_SHADOW_TRACKS`), `xtracker=false`, `all_ok=true`.
- **Wave-6/7 `R0_01..R0_44` Funnel (`PCL-091` Separation):**
  - Across `21` non-zero `R0` tracks: **`203` unique daily `signals_seen` vs. `653` `ttl_renewals`** (`3.22x` renewal-to-unique ratio; top contributors: `R0_26` `80` unique / `553` renewals, `R0_16` `52` / `24`, `R0_19` `21` / `0`, `R0_05` `9` / `6`, `R0_44` `5` / `2`, `R0_40` `4` / `25`).
  - **Unfilled expiry breakdown:** `TTL_EXPIRED=433`, `BOX_COST_EXCEEDED=39`, `HEDGE_BOOK_MISSING=1`.
  - **Intracycle tape telemetry:** `fill_sources={L2_ASK_CROSS: 1, TAPE_TRADE_THROUGH: 3}`, `tape_diag={ZERO_VOL_COOLDOWN_SKIP: 1357, ZERO_VOL_PREFILTER_SKIP: 992, TAPE_ZERO_VOL: 365, TAPE_ABOVE_LIMIT: 17, UNWIND_DEPTH_THIN_SKIP: 7}`.
- **Fair-Prob Parity (`barbell_live_fair_probs.json`):** `160` active markets across `14` `markets_by_track` buckets (`T4C=97`, `T2C=88`, `T2B=35`, `T9K=34`, `T10A=30`, `T4B=16`, `T10B=15`, `T8B=6`, `T4A=5`, `T4G=3`, `T5H=3`, `T8D=3`, `T4H=1`, `T10C=1`). During the daily `15:05–17:00 UTC` window when `17:00 UTC` expiry digitals fall `< 0.08d`, `T5G` (`no_same_day_expiry=75`) temporarily lacks new anchor pairings, which **`PCL-163`** now handles safely for any held live-open `T5G` position without emitting spurious entries.

---

## 4. Realized Live Calibration Drift & 2-vCPU Fleet Hygiene (`500` Settled Live Positions)

| Live Sleeve | Settled (`W/L`) | Total Cost | Realized Net PnL | Recent / Sub-Engine Detail | Calibration Verdict / Action |
| :--- | :---: | :---: | :---: | :--- | :--- |
| **`BARBELL_T4C_DERIBIT_SKEW`** | `90` (`71W/18L`) | `$367.35` | **`+$6.6635`** | `L10`: `10W/0L +$6.82`; Dec 13 `v11.0`: `12W/0L +$7.42` (`$31.44` cost; `7` Early-TP + `5` TP1) | Outperforming in WR (`100%` L10 vs `65%` shadow); keep live `9.0%` override |
| **`BARBELL_T2C_DERIBIT_IV`** | `4` (`3W/1L`) | `$23.39` | **`+$1.2121`** | `N < 10`; `PCL-160`/`161` maker TTE unlocked to `3.5d` | Accumulate (`N < 10` WFO guard) |
| **`BARBELL_T5G_BARRIER_REFL`** | `2` (`2W/0L`) | `$9.32` | **`+$1.2175`** | `N < 10`; `7729927` oracle-veto fixed in `PCL-163` | Accumulate (`N < 10` WFO guard) |
| **`D1_SAME_ORACLE_DOMINANCE_BOX`** | `10` (`2W/7L`) | `$48.33` | **`-$8.8100`** | Under `POL-29` `1`-loss / `$2.00/d` probation (`rst=1797170000.0`) | **FLAGGED (`N=10 < 0` historical)** — Keep on `1`-loss/`$2/d` probation; escalate to Purged WFO / permanent `R1` quarantine if post-reset loss recurs |
| **`BARBELL_T5B_KALSHI_MACRO_MKR`** | `113` (`89W/24L`) | `$396.41` | **`-$17.5353`** | Esports `94` (`81/13 +$1.2489`), Sports/Macro/Props `9` (`5/4 +$5.0685`), Weather `10` (`3/7 -$23.8528`) | Already demoted/pruned (`D-018`/`PCL-153`) |
| **`BOND1_UMA_RESOLUTION_CARRY`** | `115` (`114W/0L`) | `$1,449.78` | **`+$4.2978`** | Active Bucket-1 anchor | Healthy pure-`R0` carry |
| **`SP2_NBA_ENDGAME_LOCK`** | `16` (`15W/0L`) | `$104.69` | **`+$1.1000`** | Active Bucket-1 endgame lock | Healthy pure-`R0` lock |
| **`MKR_LOCK1_POST_CLINCH_REBATE_SWEEPER`** | `5` (`5W/0L`) | `$43.83` | **`+$0.1170`** | Active Bucket-1 rebate lock | Healthy pure-`R0` carry |
| **Paused Historical Bleeders (`>=10`)** | `10..35` ea. | -- | `LP_2A -$20.12`, `B2 -$15.95`, `T4B -$12.56`, `T4G -$12.38`, `T8D -$6.71` | Permanently paused/quarantined (`T8D` auto-paused at `-$4.38`) | Already neutralized |

- **2-vCPU Load & Cadence Decision:** Post-deploy `1m` load dropped to **`1.61`** (`load average: 1.61, 2.45, 2.54` at `16:20:19 UTC`; arena cycle `6984 -> 6985` `~9m24s`, `fast_refresh` `7.7s–19.5s` across `740` tokens, RSS `165.9 MiB`, `2,204 MiB` RAM free). Because `PCL-162` (`T15C_ISOLATED_NHL_SHARP_MAKER` + `R0_31` prune, `54` paused / `49` active) already used the weekly addition slot and `15m` load (`2.54`) exceeds `< 2.0`, **0 additional shadow tracks were added**.

---

## 5. Shipped Fixes (`PCL-162` / `PCL-163`) & Post-Deploy Verification

- **`PCL-162` (Colab Hygiene Cleanup):** Removed the duplicate AST definition of `evaluate_t15c_isolated_nhl_sharp_maker` in `src/directional_alpha/barbell_shadow_strategies.py` and renumbered the duplicate ledger entry (`PCL-161` -> `PCL-162`) across `POLICY_CHANGE_LEDGER.md` and `ops/autonomy/POLICY_CHANGE_LEDGER.md` while preserving all `T15C` (`103` `TRACK_IDS`) and `R0_31` prune logic.
- **`PCL-163` (`T5G` Own-Track Isolation & Sub-2h Held-Open Continuity, `0` Params Changed):**
  1. Removed `T5G_BARRIER_VS_EXPIRY_REFLECTION_RV` from `_INSTITUTIONAL_SALVAGE_ORACLE_FALLBACKS` in `src/polymarket_research/graduated_tournament_live_executor.py`, preventing uncalibrated raw BS `T2C` (`0.3915`) from blocking `PCL-155` wick-calibrated `T5G` (`0.4317`, `mkt=7729927`) via `ORACLE_DISAGREE_VETO`.
  2. Extracted shared `_compute_t5g_wick_adjusted_touch_prob()` and added held live-open `T5G` continuity inside `scripts/barbell_shadow_arena.py` across `0.005 <= tte_bar_d <= 14.5` (including empty `exp_rows` sub-2h expiry windows) with zero new entries/signals.
- **Verification Matrix:**
  - Targeted `unittest` suites (`7` suites, `40` tests): **`OK`** (`10.690s`).
  - `scripts/verify_prod_runtime_contracts.py`: **`PROD_RUNTIME_CONTRACTS_OK`** (`8` contracts, `305.1ms` local / `306.6ms` remote RSS `35.7 MiB`).
  - `PermissionGate.inspect_candidate_diff`: **`(True, [])`** across all `36` changed files; **`0` CRLF** across all code, ledgers, and rebuilt pure-LF bundles (`polymarket_all_in_one`, `polymarket_full_codebase_v4`, `polymarket_alpha124_all_in_one`).
  - Atomic deploy under `workspace_deploy.lock`: `deploy_polymarket_live.py --apply --skip-remote-pytest` -> **`LOCAL_QA_GATE_OK` (`149/149` suites in `407.56s`)**, `harvester_restart_hygiene.ok=true` (`4 -> 4` open positions, `0` orphaned quotes).
  - Post-deploy sync: `deploy_polymarket_live.py --check` -> **`0/540` diffs**; `audit_losing_trades.py --check` -> **`ALL_GOOD`**.
