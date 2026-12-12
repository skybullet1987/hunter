# Dominus Daily Tournament Master & Model Fleet Report

**Date:** `2026-12-12 UTC` | **Commit Baseline:** `d65fcb9` (`PCL-149`) -> **`PCL-150` (`R0_35` & `R0_33` Parser Unblocks, Shadow `R0` Unwind Parity, & 2-vCPU Pruning)**  
**Production Host:** `kraken-finland` (`europe-north1-b`, 2 vCPU / `3,907 MiB` RAM, **`MemorySwapMax=0B`**)  
**Overlay State (`data/polymarket/auto_grad_config_overlay.json`):** `manual_graduation_only=true`, `domain_a_frozen=true`, `allow_r0_tournament_auto_canary=true` (`2.5%`), `allow_barbell_auto_canary=true` (`3.0%`); `auto_graduation_state.json`: `domain_b=DEAD_RETIRE_PERMANENT`, `domain_a=FROZEN_BY_POLICY`, `barbell_ready_tracks=[]`.

---

## 1. Real-Money Live State vs. Virtual Shadow Benchmarks (Strict Accounting Separation)

> Real on-chain cash (`is_real_money=True`) is strictly separated from unrealized mark-to-bid marks and `$1,000.00` virtual shadow arena simulations (`is_real_money=False`).

- **Real-Money Wallet & Forensic State (`is_real_money=True`, `audit_losing_trades.py --check` @ `16:13 UTC`):**
  - **Health Verdict:** **`ALL_GOOD`** (`healthy=True`, `risk_halt=False`, `service_status=active`, all 4 core daemons `active`: `live-harvester`, `recorder`, `alpha124-shadow`, `barbell-shadow-arena`; SHM ages `BTC=0.15s`, `ETH=0.13s`, `SOL=0.48s`, `XRP=0.10s`, `HYPE=0.08s`).
  - **Liquid `pUSD` Cash (`live_bankroll_usd`):** **`$106.304784`** (`~$106.30` reported).
  - **Reconciled Book Equity (`total_account_equity_usd`):** **`$122.05`** (`$15.75` open cost basis across `5` open positions).
  - **Open Mark-to-Bid Valuation (`open_mark_to_bid_usd`):** **`$13.05`** (`open_unrealized_pnl_bid_usd = -$2.70`; `open_near_zero_mtm_count = 1`: `GTRN_7748992_1797082602` `T8D` `4.4118sh NO @ $0.32`, `best_bid=$0.00`, `-$1.4118`).
  - **Open Positions Detail (`5` total):**
    - `T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV` (`3`): `7757269` (`8.5714sh NO @ 0.65`, `bid=0.64`), `7757268` (`8.0sh NO @ 0.48`, `bid=0.46`), `7748992` (`4.4118sh NO @ 0.32`, `bid=0.00`).
    - `R0_40_CROSS_MARKET_IMPLICATION_MAKER_BOX` (`2`): `7393476` (`5.0sh NO @ 0.445`, `bid=0.49`), `7404247` (`5.0sh YES @ 0.54`, `bid=0.50`).
  - **Closed Trades & Forensic Counters:** `500` closed live rows (`uninspected_losses_count=0`, `live_riskless_anomalies_count=0`, `bus_and_runtime_alerts_count=0`; `profits_skipped=651`, `expected_losses_ok=20`, `bugs_fixed_and_redeployed=42`, `total_redeployments=77`, `param_wfo_queued=1`).
- **Virtual Shadow Arena (`is_real_money=False`, `$1,000.00` virtual NAV, `evaluate_barbell_graduation.py --remote kraken-finland` @ `16:13:23 UTC`):**
  - **Snapshot:** State updated `2026-12-12 16:07:49 UTC` (`323.63h` / Day `13.48` elapsed, `6,810` cycles, `RSS=165.1 MiB`, `dsr_n_trials=102`), Decision = **`HOLD_SHADOW_ALL`** (`0` unpromoted live-wired tracks pass graduation gates: `PF >= 1.35`, `1.5x` slippage stress, cluster bootstrap 95% CI `> 0`, `LBO > 0`, minimum `N`).

---

## 2. Live-vs-Shadow Calibration Drift & WFO Flags (`0` Auto-Tweaked Numeric Parameters)

| Track | Live Config Status & Override | Realized Live (`Rows / Parents`, `W/L`, `Net PnL`, `Notional`, `Signal-Matched Slip`) | Rolling `L10` / Post-Reset | `1.5x`-Stressed Shadow (`Clusters`, `W/L`, `1x`, `1.5x`, `PF`, `BSS`) | Drift Assessment / Action |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `T4C_MIDRANGE_DERIBIT_IV_SKEW` | **LIVE** (`12%` ov; auto-paused `losses=2`) | `78` / `49`p, `59W/18L/1Z`, **`-$0.7565`** (`$335.91` not., `$0.4411` fee) | `L10`p `5W/5L (-$1.3004)`; post-reset `8W/2L (+$2.2449)` | `18/20` cl (`35` tr, `23/12`, `66%`), `+$531.30` `1x` / **`+$479.65`** `1.5x`, `PF 5.01`, `BSS +0.093` | Post-`PCL-133` profitable (`+$2.24` / `80%`), whole-lifetime `L10` negative (`-$1.30`); **FLAG WFO / clip-weight review (`0` auto-tweaks)** |
| `T5B_KALSHI_MACRO_AND_MAKER_ORACLE` | **DEMOTED** (`PCL-119`) & **PRUNED** (`PCL-130`) | `113` / `76`p, `89W/24L`, **`-$17.5353`** (`$396.41` not.): Esports `92` (`-$0.1311`) + `0FEE_MK` `2` (`+$1.3800`), Sp/Pr `9` (`+$5.0686`), Wx `10` (`-$23.8528`) | `L10`p `-$10.8829` (`5W/5L -$13.41` rows) | `44/20` cl (`51` tr, `18/33`, `35%`), `-$300.86` `1x` / **`-$303.54`** `1.5x`, `PF 0.29`, `FAIL_DRAWDOWN` | Keep pruned / demoted; weather sub-engine drove `-$23.85` live bleed |
| `T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV` | **LIVE** (`5%` ov; auto-paused `losses=2`; `3` open) | `7` / `7`p, `3W/3L/1Z`, **`-$4.3845`** (`$25.06` not.; `158` cancels; `6` sig-matched avg `-366.7 bps` maker slip; `7698810` `$0.00` 50-50 retirement) | `N=7 < 10` (`-$4.3845` + `-$1.41` open zero-bid) | `9/20` cl (`4/5`, `44%`), `-$20.51` `1x` / **`-$22.47`** `1.5x`, `PF 0.83`, `BSS -0.044`, **CLV `-631.8 bps (N=5)`** | **PRUNED IN SHADOW (`PCL-150`, `fair_prob_only=True` for open trades) + FLAGGED LIVE DEMOTION / WFO** — i.i.d. set assumption leaks `-631.8 bps` vs Pinnacle |
| `T4B_STRIKE_LADDER_CONVEXITY_RV` | **LIVE** (`3%` ov, `maker_only`) | `11` / `9`p, `5W/6L`, **`-$12.5589`** (`$47.09` not., `18` cancels) | Post-`PCL-138` `5` rows `3W/2L (-$0.2761)` | `14/20` cl (`11/3`, `79%`), `+$572.33` `1x` / **`+$531.72`** `1.5x`, `PF 11.05`, `BSS +0.135` | Legacy losses pre-`PCL-138`; monitor post-`PCL-138` maker fills |
| `T2C_DERIBIT_IV_AND_MACRO_LADDERS` | **LIVE** (`9%` ov) | `4` / `4`p, `3W/1L`, **`+$1.2121`** (`$23.39` not.) | `N=4 < 10` | `14/20` cl (`16/0`, `100%`), `+$83.44` `1x` / **`+$81.06`** `1.5x`, `PF >=99.0`, `BSS +0.262` | Collect `N >= 10` live settlements |
| `T3E` / `T5G` / `T5J` | **LIVE** (`7.5%` / `6%` / `7.5%` ov) | `T3E` `2/2 +$0.5113`; `T5G` `2/2 +$1.2175`; `T5J` `3/3 +$2.3150` (`+100 bps` slip `n=1`) | `N <= 3 < 10` | `T3E` `3/0 +$13.72 1.5x`; `T5G` `3/1 +$45.55 1.5x`; `T5J` `3/4 +$9.69 1.5x` | Collect `N >= 10` live settlements |
| `R0_39` / `R0_40` / Legacy Quarantined | `R0_39` `35%`; `R0_40` `15%`; `T2E`/`T4G`/`T9J`/`T5H`/`T2B`/`B2` paused | `R0_39` `4` (`2W/2L -$1.2498`, `102` cancels); `R0_40` `2` open (`-300 bps` slip); `T2E` `6` (`-$10.0118`); `T4G` `35` (`-$12.3754`); `T9J` `3` (`-$6.2500`); `T5H` `4` (`-$0.7764`); `B2` `27` (`-$15.0800`) | Pre-`PCL-149` / paused | **`T2E` PRUNED (`PCL-150`)**: `10/20` cl, `PF 1.07`, `BSS -0.022`, **CLV `-833.5 bps (N=17)`** | Keep `T2E` pruned; keep `R0_39`/`R0_40` monitored post-`PCL-149` |

---

## 3. Virtual Shadow Leaderboard Top Contenders (`16:13:23 UTC` @ `$1,000` Virtual NAV)

| # | Track | `Clusters/Req` | `W/L` (`WR`) | `1x` PnL | `1.5x` Stress | `PF` | `CI95_lo` (`1.5x`) | `BSS` | Primary Blocker |
| :-: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| 1 | `T4B_STRIKE_LADDER_CONVEXITY_RV` *(Live)* | `14/20` | `11/3` (`79%`) | `$+572.33` | `$+531.72` | `11.05` | `$+300.57` | `+0.135` | `min_clusters_met` |
| 2 | `T4C_MIDRANGE_DERIBIT_IV_SKEW` *(Live)* | `18/20` | `23/12` (`66%`) | `$+531.30` | `$+479.65` | `5.01` | `$+160.32` | `+0.093` | `min_clusters_met` |
| 3 | `T2C_DERIBIT_IV_AND_MACRO_LADDERS` *(Live)* | `14/20` | `16/0` (`100%`) | `$+83.44` | `$+81.06` | `>=99.0` | `$+48.63` | `+0.262` | `min_clusters_met` |
| 4 | `T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES` | `5/20` | `2/3` (`40%`) | `$+73.51` | `$+71.32` | `2.47` | `$-65.52` | `+0.068` | `min_clusters`, `ci95_lo` |
| 5 | `T10C_KALSHI_LONGTAIL_LOWFEE_ORACLE` | `5/20` | `3/2` (`60%`) | `$+71.74` | `$+69.25` | `2.77` | `$-52.59` | `+0.051` | `min_clusters`, `ci95_lo`, `lbo` |
| 6 | `T9J_EQUITY_COMMODITY_MIDRANGE_SKEW_RV` | `4/20` | `3/1` (`75%`) | `$+61.59` | `$+60.18` | `7.27` | `$+6.30` | `+0.161` | `min_clusters_met` |
| 7 | `T5G_BARRIER_VS_EXPIRY_REFLECTION_RV` *(Live)* | `3/20` | `3/1` (`75%`) | `$+46.64` | `$+45.55` | `5.29` | `$-31.83` | `+0.103` | `min_clusters`, `ci95_lo` |
| 8 | `T12C_META_ENSEMBLE_AND_CONTRADICTION_VETO_TRACK` | `1/20` | `1/0` (`100%`) | `$+20.33` | `$+19.79` | `>=99.0` | `n<2` | `+0.112` | `min_clusters`, `ci95_lo` |
| 9 | `T4I_CLOSING_HOUR_DRIFT` | `7/25` | `7/0` (`100%`) | `$+17.88` | `$+16.58` | `>=99.0` | `$+12.07` | `+0.580` | `min_clusters`, missing `fair_prob` updates |
| 10 | `T8A_KALSHI_EXTENDED_ESPORTS_ORACLE` | `3/20` | `2/1` (`67%`) | `$+16.88` | `$+16.38` | `3.55` | `$-19.29` | `+0.065` | `min_clusters`, `ci95_lo` |

---

## 4. Feed Health, `R0` Funnel & Fair-Prob Parity Audit

- **Feed Health (`16:13 UTC`):** `all_ok=True`, `books=2906/2950 (98.5%)`, `events=72`, `espn_games=236 (71 with_odds)`, `pinnacle_lines=537`, `reward_pools=6000`, `prop_markets_matched=110`, `tennis_events=13`; expected paused flags: `feeds_ok.hrrr=false`, `feeds_ok.xtracker=false`, `pinnacle_soccer_lines=0`.
- **`R0_01..R0_44` Funnel (`PCL-091` Deduplicated):** Across all `44` `R0` tracks (pre-`PCL-150` restart snapshot), telemetry recorded **`176` unique daily `signals_seen` vs `619` `ttl_renewals`** (`3.52x` renewal ratio), dominated by `R0_26` (`sig=80, ren=553, TTL_EXPIRED=316`) and `R0_16` (`sig=32, ren=8, BOX_COST_EXCEEDED=15, TTL_EXPIRED=12`). Total unfilled expiry reasons: `TTL_EXPIRED=388`, `BOX_COST_EXCEEDED=20`; tape diagnostics (`16:13 UTC`): `ZERO_VOL_COOLDOWN_SKIP=1197`, `ZERO_VOL_PREFILTER_SKIP=968`, `TAPE_ZERO_VOL=335`, `TAPE_ABOVE_LIMIT=7`, vs `4` simulated fills (`L2_ASK_CROSS=1`, `TAPE_TRADE_THROUGH=3`), ALL `4` of which closed via `R0_ANCHOR_UNHEDGED_UNWIND` (`R0_16 -$18.24` on `7717630` `$0.91 -> $0.512`, `R0_40 -$0.22`, `R0_44 -$7.50`).
- **Deterministic `0`-Param Parser Fixes Shipped (`PCL-150`):**
  1. **`R0_35` NBA Player Props:** Gamma probe found **`358` live multi-rung NBA `O/U` prop ladders (`3,080` prop markets)** returning `outcomes=["Yes", "No"]` (resolving strictly `> line`, `0` anomalies across `points`/`rebounds`/`assists`/`threes`), which `R0_35` previously dropped (`cur_r035=0`). Admitted under isolated `style="OU_YN"` while rejecting bare `"Under"`.
  2. **`R0_33` Tennis Set Totals:** Gamma probe found all `12+` live `tennis_set_totals` events return `["Over 2.5", "Under 2.5"]` / `["Over 3.5", "Under 3.5"]` / `["Over 4.5", "Under 4.5"]`, blinding `TENNIS_BO3_SWEEP_DISJOINT_O25` / `O35` and Bo5 `3.5`/`4.5` detection. Fixed with `_is_over_under_outcomes()`.
  3. **Shadow `R0` Unwind Depth Precheck:** Added `UNWIND_DEPTH_THIN_SKIP` in `_route_r0_candidate` (mirroring `PCL-148`'s `R0_MAKER_UNWIND_DEPTH_THIN_PRECHECK`) to block empty/thin-bid `R0_16`/`R0_44`-style `R0_MAKER_ANCHOR_BOX` quotes before Leg-1 post.
  4. **Other Diagnostics:** `T4I` zero candidates traced cleanly to Saturday non-sports `<12h` scarcity (`700` NegRisk sports excluded; only `1` low-volume non-sports event). `T11G` verified `0` matches even at `tag_slug=weather&limit=100` (`59` PM US weather markets, `47` Kalshi quotes, `118` CLOB books -> `0` overlaps).
- **Shadow-vs-Live Parity (`barbell_live_fair_probs.json`):** Verified `291` `markets` + `87` `markets_by_track` (`mbt[market_id][track_id]`). `T8D` open positions `7757269` & `7757268` carry fresh `T8D` fair probs (`7748992` at `bid=0.0` awaits settlement); added `fair_prob_only=True` retention in `_eval_t8d_tennis_tree_rv` so pausing `T8D` preserves exit oracle tracking for held live trades with `0` new signals.

---

## 5. Fleet CPU Hygiene, Candidate Cadence Gate & Verification (`PCL-150`)

- **Host CPU & New Candidate Gate:** Pre-deploy `kraken-finland` `15m` load sat at **`1.94`** (`1.04, 1.54, 1.94`, `2` vCPU, `0B` swap used, arena full cycles `~425s–631s`, fast refreshes median `10.62s`). Because `15m` load sits right below `2.0`, **`0` new shadow candidates were added today**, prioritizing `R0_33`/`R0_35` unlocks and pruning.
- **Shadow Pruning (`PAUSED_PCL150_SHADOW_TRACKS`):** Pruned **`T2E_EQUITY_COMMODITY_IV_NO`**, **`T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV`**, and **`T11G_WEATHER_CLI_VS_METAR_BASIS_ARBITRAGE`** (`60 -> 63` paused / `42 -> 39` active of `102`, **`dsr_n_trials=102`** preserved), saving `T11G` Iowa CLI fetches, `~20-40` US weather CLOB tokens/cycle, and `T2E` evaluation compute.
- **Verification & Atomic Deploy (`16:12–16:13 UTC`):**
  - Targeted regression: `test_pcl150` (`5/5 OK`), `test_pcl109 + test_pcl150` (`15/15 OK`), `17`-suite regression (`111/112` before fixing `test_pcl109`), `48`-suite tail QA batch (`279/279 OK` in `50.0s`).
  - Hygiene: `PermissionGate.inspect_candidate_diff == (True, [])`, pure LF (`0` CRLF), byte-identical `POLICY_CHANGE_LEDGER.md` <-> `ops/autonomy/POLICY_CHANGE_LEDGER.md`, `verify_prod_runtime_contracts.py` (`8/8 OK`), rebuilt LF bundles.
  - Deploy (`scripts/deploy_polymarket_live.py --apply --skip-remote-pytest` under lock): **`LOCAL_QA_GATE_OK (136 suites passed in 372.55s)`**, **`SWAPLESS_SAFE_STAGE_GATE_OK (527 files, RSS=35.7 MiB, SwapTotal=0)`**, backup `polymarket_predeploy_20261212_161201.tar.gz`, `harvester_restart_hygiene.ok=True` (`5/5` open positions intact).
  - Post-deploy: `--check == 0/527 diffs`, `audit_losing_trades.py --check == ALL_GOOD`, `evaluate_barbell_graduation.py --remote == HOLD_SHADOW_ALL`, post-restart spike `5.69, 3.91, 2.78` expected to decay back below `2.0`.
