# DOMINUS — Daily Tournament Master & Model Fleet Report

**Generated UTC:** `2026-12-07 16:07 UTC` *(Post-`PCL-088` Deploy Verification Cycle `5881`)*  
**Workspace Lock:** `FREE` (`ops/autonomy/state/workspace_deploy.lock` verified pre-deploy & released cleanly)  
**Forensic & Integrity Gate:** **`ALL_GOOD`** (`0` uninspected losses, `0` live riskless anomalies, `0` bus/runtime alerts, `0/464` deploy diffs)  
**Host & Service Footprint (`kraken-finland`, `3,907 MiB` RAM, `MemorySwapMax=0B`, load `2.28` / `1,772 MiB` free RAM):**  
`polymarket-live-harvester.service` (`228.1 MiB`), `polymarket-barbell-shadow-arena.service` (`113.7 MiB` / `117.5 MiB` cycle RSS), `polymarket-recorder.service` (`205.1 MiB`), `polymarket-alpha124-shadow.service` (`374.3 MiB`)  
**Arena State:** Cycle **`5881`** (`2026-12-07 16:02:22 UTC`) | Elapsed **`203.53h`** (`Day 8.48 / 168h`) | Books **`2,565 / 2,663` (`96.3%`)** | `76` total Barbell tracks (`9` LIVE, `52` active shadow incl. `32` Wave-6 `R0`, **`15` paused/archived**; `T5B` weather + `T7E` Up/Down sub-engines also paused via `PAUSED_LIVE_SHADOW_SUBENGINES`)  
**Auto-Grad Overlay Mode:** `manual_graduation_only = true`, `domain_a_frozen = true`, **`allow_r0_tournament_auto_canary = true` (`<= 2.5%` NAV)**, **`allow_barbell_auto_canary = true` (`<= 3.0%` NAV)** *(no tracks promoted this cycle: `promoted_this_cycle = []`, `awaiting_owner_tracks = []`)*  
**Overall Graduation Decision:** **`HOLD_SHADOW_ALL`** *(0 ungraduated tracks meet full cluster/edge gates)*

---

## 1. Real-Money Live Account & Fleet Accounting (`is_real_money = True` — Strictly Segregated)

> **Strict Separation:** Virtual `$1,000` shadow P&L in Section 3 is NEVER mixed into real-money equity or cash below.

| Accounting Bucket | Verified Amount (USD) | Details & Forensic Breakdown |
| :--- | :---: | :--- |
| **Liquid Wallet Cash (`pUSD`)** | **`$142.50`** (`$142.504478`) | `risk_halt = False`, `maker_intents = 0` |
| **Open Cost Basis (`14` positions)** | **`$48.29`** | `T5B` (`6`, `$20.19`), `T4B` legacy (`2`, `$12.08`), `T4C` (`4`, `$12.03`), `T4G` (`2`, `$3.98`) |
| **Open Mark-to-Bid Value (`MtB`)** | **`$31.36`** | Net Open Unrealized Bid PnL = **`-$16.93`** (`4` near-zero MTM totaling `$15.10`: legacy `T4B` `$11.12` + active `T4G` `$3.98`) |
| **Reconciled NAV / Book Equity** | **`$190.79`** | Matches `audit_losing_trades.py --check` |
| **Closed Barbell Realized (`BARBELL_*`)** | **`+$0.5312`** | `T4G` `15W/1L +$12.2045`, `T4C` `9W/4L +$5.1758`, `T5J` `1W/0L +$1.9150`, `T3E` `2W/0L +$0.5113`, legacy `T4B` `2W/2L -$0.2071`, legacy `T2B` `0W/1L -$8.5463`, `T5B` `25W/9L -$10.5220` *(ex-weather active `T5B` = `22W/2L +$13.3307`: esports `18W/0L +$7.2612`, sports `3W/2L +$3.7669`, other `1W/0L +$2.3027`; pre-`PCL-074` weather = `3W/7L -$23.8528`)* |
| **Closed Retired `S2_*` (`GTRN`)** | **`-$8.5050`** | `S2_RTDS_EXACT_TWAP_INTEGRATOR` (`4W/1L -$5.9400`) + `S2_NEGRISK_PRESPLIT_YES` (`0W/1L -$2.5650`); combined `BARBELL + S2` realized = **`-$7.9738`** |

---

## 2. `PCL-088` Improvements Deployed & Verified Live in Cycle `5881` (`0/16` Protected Files Touched)

1. **`T7C_KALSHI_EXTENDED_PROPS_1H_AND_EU_SOCCER_ORACLE` Feed/Matching Unblock ([`barbell_shadow_arena.py`](file:///C:/Users/Anton/source/repos/Dominus/scripts/barbell_shadow_arena.py)):**
   - **US 1H City-vs-Nickname Fix:** Added `_KALSHI_US_CITY_ALIASES_BY_LEAGUE` (`30` NBA + `32` NFL teams with strict `LA`/`NY` disambiguation and `espn_games` alias merge) into `_eval_t7c_kalshi_extended_oracle()`, resolving `Nets vs. Bulls` against `Chicago`/`Brooklyn`. `us_1h_unmatched` dropped from `1` (`100%` blind) -> **`0`** (`us_1h_no_edge: 15`, **`passed_post_: 2`** in Cycle `5881`).
   - **Balanced NBA Prop CLOB Hydration:** Replaced flat `prop_markets[:50]` / `prop_toks[:140]` (`100%` `points`) with `_interleave_markets_by_type(prop_markets)[:90]` (`prop_toks[:180]` inside the `2,950` token cap). `props_unmatched` dropped from `1` -> **`0`** (`props_no_edge: 47` in Cycle `5881`).
   - **EU Soccer `TOTAL` Sibling Backfill (Fail-Closed):** Backfilled `(team0, team1)` onto team-less `KXLALIGATOTAL`/`KXUCLTOTAL` rows only when sibling `SPREAD` rows in the identical `(league, event_suffix)` group supply **exact `len(teams) == 2`** names (`PCL-079` fail-closed guard preserved). `eu_soccer_no_edge` rose `4 -> 14` (`+10` markets matched).
2. **`T2C` & `T2E` Continuous `barbell_live_fair_probs.json` Parity:**
   - Extracted shared `_compute_lognormal_fair_p_yes()` (`vol_safety_mult=None` -> canonical `1.08` default for `T2C`; `1.10` for `T2E`) and imported `lognormal_range_expiry_prob`, calling `self._record_live_fair_prob()` on every evaluable cycle even when `best_ask > 0.965`.
   - Verified post-deploy (`Cycle 5881`): **`T2C`** jumped `0 -> 50` primary / `36` `markets_by_track`; **`T2E`** jumped `0 -> 46` primary / `3` `markets_by_track`.

---

## 3. Top Active Non-Archived Shadow Tracks (`is_real_money = False`, Virtual `$1,000` NAV)

| Rank | Track | Live? | Closed (`W/L`) | Clusters / Req | 1x PnL | **1.5x PnL** | PF (`1.5x`) | BSS | Open (`Rest`) | Note |
| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| 1 | `T4C_MIDRANGE_DERIBIT_IV_SKEW` | `LIVE` | `14` (`10/4`) | `7/20` | `+$332.99` | **`+$296.49`** | `6.85` | `+0.108` | `20` (`5`) | Pre-PCL-064 shadow |
| 2 | `T5G_BARRIER_VS_EXPIRY_REFLECTION_RV` | `LIVE` | `2` (`2/0`) | `1/20` | `+$39.33` | **`+$38.58`** | `>=99.0` | `+0.171` | `0` (`0`) | Collecting |
| 3 | `T4G_ESPORTS_BO3_MATH_RV` | `LIVE` | `6` (`4/2`) | `6/20` | `+$36.88` | **`+$34.51`** | `2.77` | `+0.067` | `3` (`15`) | Live `#1` earner |
| 4 | `T3E_LIVE_METAR_WEATHER_LOCK` | `LIVE` | `3` (`3/0`) | `2/20` | `+$19.91` | **`+$13.72`** | `>=99.0` | `+0.979` | `0` (`0`) | `2W/0L` live |
| 5 | `T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES` | `LIVE` | `4` (`1/3`) | `4/20` | `+$13.91` | **`+$12.74`** | `1.26` | `-0.015` | `0` (`0`) | Pre-PCL-070; 0 live |
| 6 | `T2E_EQUITY_COMMODITY_IV_NO` | `LIVE` | `5` (`5/0`) | `4/20` | `+$17.90` | **`+$12.67`** | `>=99.0` | `+0.413` | `0` (`0`) | Fair-prob fixed |
| 7 | `T2C_DERIBIT_IV_AND_MACRO_LADDERS` | `LIVE` | `4` (`4/0`) | `4/20` | `+$12.63` | **`+$12.24`** | `>=99.0` | `+0.527` | `7` (`0`) | Fair-prob fixed |
| 8 | `T6D_US_SPORTS_ML_SPREAD_TRIANGLE_RV` | `shadow` | `4` (`3/1`) | `4/20` | `+$12.15` | **`+$11.59`** | `2.05` | `+0.036` | `0` (`0`) | Leading ungrad |
| 9 | `T7A_ESPORTS_LIVE_MAP1_AND_SERIES_TRIANGLE_RV` | `shadow` | `1` (`1/0`) | `1/20` | `+$11.10` | **`+$10.87`** | `>=99.0` | `+0.333` | `0` (`0`) | Collecting |
| 10 | `T5J_ZERO_FEE_UPSPIKE_FADE_AND_POLARITY` | `LIVE` | `7` (`3/4`) | `7/20` | `+$10.76` | **`+$9.69`** | `1.24` | `+0.010` | `1` (`0`) | `+$1.92` live |
| 11 | `T6A_SOCCER_DIXON_COLES_3WAY_TREE_RV` | `shadow` | `1` (`1/0`) | `1/20` | `+$9.20` | **`+$9.06`** | `>=99.0` | `+0.100` | `0` (`1`) | Collecting |
| 12 | `T4I_CLOSING_HOUR_DRIFT` | `shadow` | `2` (`2/0`) | `2/25` | `+$5.85` | **`+$5.57`** | `>=99.0` | `+0.542` | `3` (`0`) | Collecting |
| 13 | `T5D_ORNN_ASIAN_AVG_COMPUTE` | `shadow` | `0` (`0/0`) | `0/20` | `$+0.00` | **`$+0.00`** | `--` | `--` | `16` (`0`) | Collecting |
| 14 | `T7D_SURVIVAL_HAZARD_AND_FDV_SURFACE_RV` | `shadow` | `0` (`0/0`) | `0/20` | `$+0.00` | **`$+0.00`** | `--` | `--` | `11` (`0`) | Collecting |
| 15 | `T7F_CROSS_ASSET_BTC_CALIBRATED_CRYPTO_SURFACE_RV` | `shadow` | `0` (`0/0`) | `0/20` | `$+0.00` | **`$+0.00`** | `--` | `--` | `13` (`0`) | Collecting |

- **Wave-6 Pure-`R0_01..R0_32` (`32` tracks, req `15` clusters, `0` losses):** Scanning cleanly at `~117.5 MiB` RSS; `R0_16_WEATHER_DISJOINT_BRACKET_NO_PAIR_BOX` (`9` signals seen) and `R0_19_US_SPORTS_ML_VS_FAVORITE_SPREAD_CORRIDOR` (`3` signals seen) emitted passive maker boxes that expired unfilled without loss; other `30` `R0` tracks show `0` open / `0` closed with healthy feed parity.
- **CPU Hygiene Note:** `15` tracks remain in `PAUSED_LIVE_SHADOW_TRACKS` plus `T5B` weather and `T7E` Up/Down (`UPDOWN_INTRADAY_BS_DRIFT`) sub-engines paused in `PAUSED_LIVE_SHADOW_SUBENGINES` (`T7E` remains un-paused at track level so `CRYPTO_PRICE_PARTITION_RV` keeps scanning cleanly per `test_pcl076:L280`). No extra shadow pruning warranted today.

---

## 4. Live Clip Weights (`barbell_track_nav_pct_overrides`) & WFO Review Queue

*Base ceiling `barbell_canary_max_nav_pct = 0.052` (`5.2%`), portfolio cap `0.65`, daily breaker `$18.00` net / `$28.00` gross / `4` losses (`config/polymarket_strategy_and_risk.json` untouched — zero auto-tweaks applied on small N):*

- **`T4G_ESPORTS_BO3_MATH_RV` (`0.068` / `6.8%`):** **Justified** — Live `#1` (`15W/1L +$12.2045`), shadow `+$34.51` @ 1.5x (`PF 2.77`, `BSS +0.067`).
- **`T4C_MIDRANGE_DERIBIT_IV_SKEW` (`0.065` / `6.5%`):** **Justified** — Live `9W/4L +$5.1758`, exact BL `p_yes` parity (`94` primary / `50` `mbt` live fair probs).
- **`T5B_KALSHI_MACRO_AND_MAKER_ORACLE` (`0.068` Esports / `0.030` Sports, Macro & Props — RESOLVED via `PCL-090`):** Local Purged `CPCV(6,2)` & Cluster-Bootstrap Kelly verified `Esports` (`24W/0L +$9.7212` across `21` clusters, `LBO +$8.9512`, `95%` bootstrap lower bound `+9.37%`, shadow `1.5x` `PF 1.68`) at `6.8%` NAV while capping `Sports` (`barbell_t5b_sports_max_nav_pct = 0.030`), `Macro` (`0.030`), and `Props` (`0.030`) at `3.0%` NAV (`Weather` remains disabled).
- **`T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES` (`0.030` / `3.0%` — RESOLVED via `PCL-090`):** Owner-authorized tightening from `6.2%` -> `3.0%` NAV canary baseline (`-51.6%` risk reduction) pending post-`PCL-070` live/shadow cluster accumulation.

---

## 5. Deferred New Candidate Proposal (Respecting `max 1-2/week` Cadence)

Because `PCL-076` (`6` `T7` tracks) and `PCL-077` (`32` `R0` tracks) added `38` shadow tracks within the past `24h`, no new track was added today (`2-vCPU` load `2.28`). Next week's single clean candidate slot:

- **`R0_33_TENNIS_BO3_MATCH_VS_HANDICAP_DOMINANCE` (Shadow-Only Proposal):** Pure `R0` deterministic box exploiting already-fetched `tennis_events` (`8` events currently hydrated by `fetch_gamma_sports_tree_snapshot` with zero extra HTTP cost): in best-of-3 tennis, winning `-1.5` sets (`2-0` straight sets) strictly implies winning match moneyline (`P(Match) >= P(-1.5 sets)`), and losing `+1.5` sets (`0-2`) is strictly dominated by match loss. Uncorrelated with crypto/equities/NBA/esports (`0` overlap with `T4G` or `R0_24`).

---

## 6. Verification & Deployment Record

- **Targeted Local `unittest` (`PCL-088` + `T7` + `R0` + `T4C` + `PCL-086` + Arena + Scorecard):** `62/62 OK` (`8.298s`)
- **Full Tier-0 `LOCAL_DEPLOYED_MODELS_QA_GATE`:** `74/74` suites passed (`264.93s`) + `PROD_RUNTIME_CONTRACTS_OK` (`8` contracts, `287.7ms`, `34.9 MiB` RSS) + `SWAPLESS_SAFE_STAGE_GATE_OK` (`464` files, `SwapTotal=0`)
- **Governance & Hygiene Checks:** `PermissionGate.inspect_candidate_diff == (True, [])`, pure LF (`0` CRLF across all modified files + rebuilt `polymarket_full_codebase_v4.{py,txt}` & `polymarket_alpha124_all_in_one.{py,txt}`), `POLICY_CHANGE_LEDGER.md == ops/autonomy/POLICY_CHANGE_LEDGER.md` byte-identical, `scripts/deploy_polymarket_live.py --check` == **`0/464` diffs**, and `audit_losing_trades.py --check` == **`ALL_GOOD`**.
