# Dominus Daily Tournament Master & Model Fleet Architect Report

**Generated / Reconciled:** `2026-12-15 16:23 UTC` (`cycle=7365`, State Updated `2026-12-15 16:20:47 UTC`, `barbell-shadow-arena` elapsed `395.84h` / `Day 16.49`)  
**Policy Authority:** `LIVE_TRADING_MANDATE.md v11.0.0-PROD` | Latest Ledger: `PCL-186` (`POLICY_CHANGE_LEDGER.md` <-> `ops/autonomy/POLICY_CHANGE_LEDGER.md` byte-identical, pure LF)  
**Zero-Trust & Scope Gate:** `PermissionGate.inspect_candidate_diff` = **`(True, [])`** across all `54` modified/new repo files; `0/16` protected governance files touched; `0` live strategy parameter changes.

---

## 1. Strict Financial Segregation: Real-Money Live Capital vs. Unrealized Marks vs. Simulated Shadow Benchmarks

> [!IMPORTANT]
> Never conflate `$1,000.00` virtual shadow arena equity with realized on-chain wallet cash or live equity. All figures below reflect direct `2026-12-15 16:23 UTC` verification via `audit_losing_trades.py --check`, `evaluate_barbell_graduation.py --remote kraken-finland`, and deduplicated live state/archive inspection.

| Layer / Bucket | Reconciled Metric (`2026-12-15 16:23 UTC`) | Notes & Provenance |
| :--- | :--- | :--- |
| **Real-Money Live Cash & Ledger** | `live_bankroll_usd=$121.01`, `total_account_equity_usd=$125.94`, `reconciled_nav_usd=$124.49` | Safe Funder `0x013A2474454fBd8738cff6a7f204eF1bc377F4e9` (`$114.84` on-chain anchor at `2026-12-13` reconcil.); `closed_positions_count=500` in state (`1,011` merged deduplicated archive records); `audit_losing_trades.py --check = ALL_GOOD` (`risk_halt=False`, `0` uninspected losses, `0` riskless anomalies, `0` bus alerts). |
| **Live Open Positions & Unrealized Marks** | `open_positions_count=2` (`$4.93` cost basis), `open_mark_to_bid_usd=$5.00`, `open_unrealized_pnl_bid_usd=+$0.07` | Paired `R0_40` legs `GTRN_R0MKBX_7393476_7404247_1797082553_A` (disputed `7393476`, untouched per `D-001`) & `_B` (`7404247`); `0` near-zero MTM alerts. |
| **Simulated Shadow Arena Benchmark (`$1,000` Virtual NAV)** | **`$1,000.00` synthetic shadow NAV** (`111` total tracks tracked for `DSR`: `30` active evaluated / `81` paused+draining across arena sets; `Live NAV Ref=$127.23`) | Zero-credential read-only forward simulation (`barbell-shadow-arena`, RSS `176.3 MiB`, `cycle=7365`). Not real capital. |

---

## 2. Host Load, Daemon Hygiene & Auto-Graduation Governance (`kraken-finland`)

- **2-vCPU Host (`kraken-finland`, `MemorySwapMax=0B` / `Swap: 4095 free` on host, cgroup swap=0):** `load average: 1.27, 1.36, 1.24` (`< 2.0`), RAM `1,853 / 3,907 MiB` used (`2,053 MiB` available).
- **Daemons Active (`audit_losing_trades.py --check` & `deploy_polymarket_live.py --check`):** `polymarket-live-harvester.service`, `polymarket-recorder.service`, `polymarket-alpha124-shadow.service`, `polymarket-barbell-shadow-arena.service` (`RSS=176.3 MiB` post-`PCL-186` deploy, `fast_refresh` `8.62s–19.43s` on `737–739` books). SHM fast ticks fresh (`<= 0.93s`).
- **`auto_grad_config_overlay.json` & `auto_grad_state.json`:** `manual_graduation_only=true`, `allow_r0_tournament_auto_canary=false`, `allow_barbell_auto_canary=false`, `domain_a_frozen=true`, selective canary caps reserved (`2.5%` R0 / `3.0%` Barbell) but gated off under `v11.0`; `data/shadow_rewards_lab/auto_grad_state.json` is absent (`auto_grad_state_present=false`).
- **Cadence Gate (Section 5):** No new shadow candidate added in `PCL-186` because `PCL-185` already deployed `4` Wave-17 shadow tracks (`T17A`, `T17C`, `T17E`, `T17F`) today (`max 1–2/week` cadence exhausted).

---

## 3. Graduation Scoreboard & Top-15 Shadow Leaderboard (`1.5x` Slippage Stress)

Default canonical gates enforced: `PF >= 1.35` (`1.5x` slippage stress), Stationary Cluster Bootstrap `95% CI > 0` (`1x` & `1.5x`), Leave-Best-Cluster-Out (`LBO > 0`), `BSS >= 0.05` (scorecard check), `MaxDD <= 15%`, `N >= 20–25` Barbell / `N >= 15` `R0` (`0` losses). Scorecard Decision: **`PROMOTE_SINGLE_CAPPED_CANARY`** (`T4C_MIDRANGE_DERIBIT_IV_SKEW`, already live-authorized in `v11.0`).

| Rank | Shadow Track | Open (`Rest`) | Closed (`W/L`, `WR`) | True / Req | 1x PnL | **1.5x PnL** | PF (1.5x) | **CI95 1.5x** | BSS | Settled CLV (`N`) | Status / Action |
| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| 1 | `T4B_STRIKE_LADDER_CONVEXITY_RV` *(Paused live)* | `11` (`0`) | `18` (`12/6`, `67%`) | `18/20` | `$+553.52` | **`$+512.77`** | `7.47` | `[+185.47, +838.36]` | `+0.120` | `+325.3 bps` (`5`) | **PENDING** (`HOLD_SHADOW`; live quarantined per `v11.0` `11` closed `-$12.56`) |
| 2 | **`T4C_MIDRANGE_DERIBIT_IV_SKEW`** *(Live)* | `13` (`0`) | `42` (`26/16`, `62%`) | `24/20` | `$+544.14` | **`$+491.21`** | `3.85` | `[+115.15, +897.25]` | `+0.084` | `+801.1 bps` (`18`) | **`PASS_GRADUATION_READY`** (`13/13` gates) |
| 3 | **`T5G_BARRIER_VS_EXPIRY_REFLECTION_RV`** *(Live)* | `6` (`0`) | `10` (`8/2`, `80%`) | `7/20` | `$+172.81` | **`$+168.60`** | `9.81` | `[+83.86, +251.63]` | `+0.119` | `+719.4 bps` (`8`) | **PENDING** (`12/1/0`; needs `20` clusters) |
| 4 | **`T2C_DERIBIT_IV_AND_MACRO_LADDERS`** *(Live)* | `8` (`1`) | `20` (`19/1`, `95%`) | `17/20` | `$+76.86` | **`$+73.98`** | `6.28` | `[+12.99, +145.12]` | `+0.206` | `+739.7 bps` (`9`) | **PENDING** (`12/1/0`; needs `20` clusters) |
| 5 | `T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES` *(Paused live)* | `0` (`0`) | `5` (`2/3`, `40%`) | `5/20` | `$+73.51` | **`$+71.32`** | `2.47` | `[-65.52, +217.82]` | `+0.068` | `+150.0 bps` (`1`) | **PENDING** (`11/1/1`; live paused per `v11.0`) |
| 6 | `T10C_KALSHI_LONGTAIL_LOWFEE_ORACLE` | `0` (`0`) | `5` (`3/2`, `60%`) | `5/20` | `$+71.74` | **`$+69.25`** | `2.77` | `[-52.59, +214.66]` | `+0.051` | `+687.5 bps` (`4`) | **PENDING** (`HOLD_SHADOW`) |
| 7 | **`T8A_KALSHI_EXTENDED_ESPORTS_ORACLE`** *(+1W in c7365)* | `1` (`1`) | `7` (`5/2`, `71%`) | `7/20` | `$+64.04` | **`$+62.19`** | `4.22` | `[+7.20, +118.28]` | `+0.081` | `+488.6 bps` (`7`) | **PENDING** (`HOLD_SHADOW`; strong CI95 > 0) |
| 8 | `T9J_EQUITY_COMMODITY_MIDRANGE_SKEW_RV` *(Paused live)* | `1` (`0`) | `4` (`3/1`, `75%`) | `4/20` | `$+61.59` | **`$+60.18`** | `7.27` | `[+6.30, +114.07]` | `+0.161` | `+1088.0 bps` (`4`) | **PENDING** (`12/1/0`; live paused per `v11.0`) |
| 9 | `T15F_ISOLATED_EQUITY_THRESHOLD_IV_MAKER` | `0` (`0`) | `1` (`1/0`, `100%`) | `1/20` | `$+43.12` | **`$+40.98`** | `>=99.0` | `n<2` | `+0.398` | `+2089.7 bps` (`1`) | **PENDING** (`HOLD_SHADOW`) |
| 10 | `T10B_PINNACLE_SOCCER_3WAY_AND_TOTAL_MAKER` | `5` (`3`) | `5` (`4/1`, `80%`) | `5/20` | `$+37.24` | **`$+36.17`** | `4.48` | `[-1.73, +70.39]` | `+0.080` | `-14.1 bps` (`5`) | **PENDING** (`HOLD_SHADOW`; watch settled CLV) |
| 11 | `T6B_TOUCH_BARRIER_SURFACE_AND_TERM_RV` | `3` (`0`) | `3` (`2/1`, `67%`) | `3/20` | `$+33.66` | **`$+32.64`** | `4.27` | `[-29.94, +81.68]` | `+0.085` | `+440.7 bps` (`3`) | **PENDING** (`HOLD_SHADOW`) |
| 12 | `T8B_KALSHI_TENNIS_SHARP_ORACLE` | `0` (`0`) | `3` (`3/0`, `100%`) | `3/20` | `$+23.42` | **`$+22.90`** | `>=99.0` | `[+19.28, +29.76]` | `+0.142` | `+407.6 bps` (`3`) | **PENDING** (`11/2/0`; `HOLD_SHADOW`) |
| 13 | **`T13A_DELTA_NEUTRAL_RANGE_VS_STRIKE_GAMMA_PAIR`** | `1` (`1`) | `5` (`5/0`, `100%`) | `4/15` | `$+24.42` | **`$+18.46`** | `>=99.0` | `[+11.28, +26.15]` | `+0.070` | `+1194.1 bps` (`5`) | **PENDING** (`12/1/0`; `HOLD_SHADOW`) |
| 14 | `T3E_LIVE_METAR_WEATHER_LOCK` | `0` (`0`) | `3` (`3/0`, `100%`) | `2/20` | `$+19.91` | **`$+13.72`** | `>=99.0` | `[+3.30, +24.13]` | `+0.979` | `--` (`0`) | **PENDING** (`11/2/0`; `HOLD_SHADOW`) |
| 15 | `T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY` | `1` (`0`) | `9` (`4/5`, `44%`) | `9/20` | `$+5.85` | **`$+4.59`** | `1.09` | `[-58.39, +79.78]` | `+0.002` | `+4400.0 bps` (`5`) | **PENDING** (`HOLD_SHADOW`) |

*(Note: Structural bleeders `T3C` `$-101.83`, `T5B` `$-303.54`, `T7F` `$-171.15` report `FAIL_DRAWDOWN` / `HOLD_SHADOW`; `T4B`, `T5H`, `T4H`, `T9J` were pruned out of active shadow execution in `PCL-185` while retaining `DSR` `n_trials=111`.)*

---

## 4. Realized Live Track Performance vs. `1.5x`-Stressed Shadow Expectation

Deduplicated across `data/polymarket/live_harvester_state.json` (`500` entries) and `closed_positions_archive.jsonl` (`1,011` unique settled records):

| Live Track (`v11.0` Charter Ceiling) | `v11.0` Settled (`2026-12-13+`) | All-Time Settled | `1.5x` Shadow Reference | Drift & Governance Assessment |
| :--- | :--- | :--- | :--- | :--- |
| **`T4C_MIDRANGE_DERIBIT_IV_SKEW`** (`<=9.0%` NAV) | **`30`** (`23W/7L`, **`76.7%` WR**, **`+$3.7866`**, `$101.55` notl, `+3.73%` ROI) | `108` (`82W/26L`, `75.9%` WR, `+$3.0302`, `$437.46` notl) | `$+491.21` (`42`, `62%` WR, `PF=3.85`, `+801.1 bps` CLV) | **Healthy / Aligned.** Realized `v11.0` WR exceeds shadow; zero negative-EV drift. |
| **`T2C_DERIBIT_IV_AND_MACRO_LADDERS`** (`<=7.5%` NAV) | **`5`** (`5W/0L`, **`100.0%` WR**, **`+$2.0559`**, `$26.74` notl, `+7.69%` ROI) | `9` (`8W/1L`, `88.9%` WR, `+$3.2680`, `$50.13` notl) | `$+73.98` (`20`, `95%` WR, `PF=6.28`, `+739.7 bps` CLV) | **Healthy / Aligned.** Zero losses since `v11.0` reset (`<10` sample). |
| **`T5G_BARRIER_VS_EXPIRY_REFLECTION_RV`** (`<=6.0%` NAV) | **`7`** (`5W/2L`, `71.4%` WR, **`-$0.4327`**, `$29.35` notl) *(6 `BARBELL_T5G` + 1 `T5G_`)* | `9` (`7W/2L`, `77.8%` WR, `+$0.7848`, `$38.67` notl) | `$+168.60` (`10`, `80%` WR, `PF=9.81`, `+719.4 bps` CLV) | **`N=7 < 10` Watch + Root Cause Fixed (`PCL-186`).** Included pre-fix `7787402` `HARD_STOP_LOSS` (`-$1.4527` before `end_ts` propagation) & cross-track `T2C` overwrite on `7829893`/`7829930` fixed in `PCL-186`. Monitor next `>=3` settled trades before any WFO review. |
| **`T4I_CLOSING_HOUR_DRIFT`** (`<=5.0%` NAV) | **`0`** (`0W/0L`, `$+0.00`) | `0` | `$-8.40` (`9`, `89%` WR, `PF=0.72`, `-99.6 bps` CLV) | Deferred in `wave2_deferred_barbell_tracks` (`HOLD`). |
| **`T5B` Quarantined Historical Reference** (`<=3.0%/3.5%` config inactive; `enable_barbell_t5b_* = false`) | **`0`** (Quarantined in `v11.0`) | `113` (`89W/24L`, `-$17.5353`):<br>- `KALSHI_ESPORTS_0FEE_MAKER`: `2` (`2W/0L`, `+$1.38`)<br>- `esports`: `92` (`79W/13L`, `-$0.1311`, `$321.73` notl)<br>- `props_macro_sports`: `9` (`5W/4L`, `+$5.0685`, `$32.89` notl)<br>- `weather`: `10` (`3W/7L`, `-$23.8528`, `$40.79` notl) | `$-303.54` (`51`, `35%` WR, `FAIL_DRAWDOWN`) | Remains permanently quarantined under `v11.0` (`POL-27`); weather sub-vertical accounted for `100%+` of net live losses (`-$23.85`). |

---

## 5. Feed/Parser Health, Wave-6/7 `R0` Funnel & Fair-Prob Parity Audit

1. **Feed Health (`all_ok=True`, `cycle=7365`):** `books=2794/2950` (`94.7%`), `events=66`, `feeds_ok={"core": true, "deribit": true, "espn": true, "hrrr": false, "reward_pools": true, "xtracker": true}` (`hrrr=false` expected while `T3A` weather is in `PAUSED_LIVE_SHADOW_TRACKS`). Wave-17 feeds live: `T17E` Binance EAPI metals/alts (`3` signals / `2` resting), `T17A` Nasdaq OPRA equity smile (`1` signal / `1` resting; `PCL-186` raised socket timeout `5.0s -> 8.5s` with `25.0s` total cap after observing `6.05s` `SPY` response times).
2. **Zero-Signal & Parser Triage (`AUDIT_PARSER` & `SOAKING`):**
   - `T15E_ISOLATED_SOCCER_ML_SHARP_MAKER` (`SOAKING`, `0` signals): verified live ESPN `UCL`/`EPL`/`LALIGA` fixtures were in `STATUS_FULL_TIME` (no parser defect).
   - `R0_28` (USGS reviewed quake lock), `R0_29` (xtracker floor lock), `R0_30` (METAR rounding exceeded lock): `0` signals / `0` renewals; genuinely `0` qualifying mispriced threshold locks in active markets.
   - `S4A_DISPUTED_COMPLETE_SET_MERGE` (`PAUSE_CANDIDATE >= 14d`): `0` active disputed complete-set merge spreads (`disputed=0` outside `7393476`).
3. **Wave-6/7 `R0` Unique `signals_seen` vs. `ttl_renewals` & Unfilled Reasons:**
   - Top active `R0` emitters: `R0_26` (`80` unique signals / `553` `ttl_renewals`, `TTL_EXPIRED=316`), `R0_16` (`76` sig / `33` renewals, `TTL_EXPIRED=50`, `BOX_COST_EXCEEDED=43`, `HEDGE_BOOK_MISSING=1`), `R0_19` (`22` sig / `1` renewal, `TTL_EXPIRED=5`), `R0_05` (`10` sig / `7` renewals, `TTL_EXPIRED=12`), `R0_39` (`8` sig / `2` renewals, `TTL_EXPIRED=8`, `BOX_COST_EXCEEDED=2`), `R0_44` (`8` sig / `6` renewals, `TTL_EXPIRED=7`, `BOX_COST_EXCEEDED=3`), `R0_40` (`4` sig / `25` renewals, `TTL_EXPIRED=23`, `BOX_COST_EXCEEDED=5`), `R0_23` (`1` sig / `0` renewals, `TTL_EXPIRED=1`).
   - All prior shadow losses in `R0_16`, `R0_40`, `R0_44` stemmed from `R0_ANCHOR_UNHEDGED_UNWIND`, already classified `R1_EXECUTION_RISK` and disabled live per `POL-29`.
4. **Shadow-vs-Live Entry/Exit Parity Verification (`PCL-186` Proof on `cycle=7365`):**
   - Before `PCL-186`: open `T5G` markets `7829893` and `7829930` had `markets["7829893"]` overwritten by `T2C` expiry-digital `0.09854` / `0.13716` with `markets_by_track` `T5G=null`, while `_persist_live_fair_probs` evicted single-track live/promoted entries at `360s` before `~480s` full cycles finished.
   - **Verified Live After `PCL-186` (`cycle=7365`, `16:21:36 UTC`):** `markets_by_track["7829893"]` holds **`T5G=0.10971`** vs **`T2C=0.08055`** (`+291.6 bps` touch-vs-expiry separation preserved) and `markets_by_track["7829930"]` holds **`T5G=0.12902`** vs **`T2C=0.10624`** (`+227.8 bps`); `fp_markets_cnt` increased `205 -> 419` across `165` track-isolated markets; `_persist_live_fair_probs` retains `live_open_mids` and `prom_tracks` up to `960.0s` while preserving `360.0s` pruning on unpromoted non-live entries.

---

## 6. Daily Change Summary (`PCL-185` & `PCL-186`)

- **`PCL-185` (Concurrent Boost Deployment, `16:00 UTC`):** Deployed Wave-17 Deribit-equivalent shadow tracks (`T17A` OPRA Breeden-Litzenberger, `T17C` Kalshi CDF/KXFED, `T17E` Binance EAPI metals/alts, `T17F` Sub-12h 4-Venue + Fwd Alts) paired with 4-out pruning (`T4B`, `T5H`, `T4H`, `T9J`) preserving exact `30/111` active shadow track footprint.
- **`PCL-186` (`PLUMBING_0_PARAM` Tournament Master Parity & Host Guard, `16:18 UTC`):**
  1. `scripts/barbell_shadow_arena.py`: Added unconditional open-position (`live | shadow`) touch-barrier fallback in `_eval_t5g_barrier_reflection` so `T5G` always records own-track `markets_by_track` `p_yes`; extended `_persist_live_fair_probs` `960.0s` retention to `live_open_mids` and `prom_tracks`; hardened `fetch_nasdaq_opra_option_chains_snapshot` with `timeout=8.5` and `max_total_sec=25.0`.
  2. Added `tests/test_pcl186_tournament_master_parity_and_nasdaq_guard.py` (`4/4` passing), registered across `DEPLOY_MANIFEST`, `LOCAL_DEPLOYED_MODELS_QA_GATE`, and `bundle_polymarket_full_codebase.py` (`175/175` local QA gate + `8/8` Tier-1 runtime contracts passed; `0/566` remote diffs; `0` live harvester/`alpha124` restarts).
