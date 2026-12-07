# Dominus Archived Fake, Phantom-Edge, Markout-Mirage & Retired Tournament Models (`2026-12-07 UTC`)

- **Snapshot UTC:** `2026-12-07 05:12:39 UTC` (Barbell Cycle `5499`, `192.71h` elapsed)
- **Policy Entry:** `PCL-084`
- **Machine-Readable Backing Snapshot:** `archive/fake_and_retired_tournaments/ARCHIVED_TOURNAMENT_MODELS_2026_12_07.json` *(includes 100% of raw closed shadow trades — zero destructive deletion)*
- **Runtime Action:** All `15` Barbell tracks below are paused inside `PAUSED_LIVE_SHADOW_TRACKS` (`scripts/barbell_shadow_arena.py` & `scripts/evaluate_barbell_graduation.py`), blocking new shadow entries, HTTP/CPU burn, and selective auto-canary promotion while allowing any pre-existing open shadow positions to settle cleanly.

## 1. Barbell Shadow Arena — `15` Archived / Paused Tracks (`4` Newly Archived in `PCL-084`)

| Track | Classification | Stage | Closed (`W/L`) | 1x PnL | 1.5x PnL | PF (1.5x) | BSS | Open | Root Cause / Why Deemed Fake or Dead |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| `S1_INPLAY_DELAY_MM` | `STRUCTURALLY_DEAD_ZERO_SIGNAL` | Pre-existing (PCL-054) | `0` (`0/0`) | `+$0.00` | `+$0.00` | `--` | `--` | `0` | Requires CLOB `seconds_delay >= 2s`; live sports histogram across `7,300+` checks is strictly `0s`/`1s` (`0` markets ever qualified). |
| `S2_NEGRISK_PRESPLIT_YES` | `FAKE_ZERO_FILL_MTM_AND_NON_ATOMIC` | NEWLY ARCHIVED (PCL-084, 2026-12-07) | `22` (`12/8`) | `+$2.80` | `+$0.85` | `1.30` | `--` | `0` | Flagged `S2_ZERO_FILL_MTM_TRADES:4` (4 fake zero-fill MTM closes totaling `-$0.76`), `20/22` closes were `S2_6H_PARTIAL_MTM` (only `2/22` completed), and real 20-35s Polygon mint delay caused an instant live `-$2.565` loss (`Elche CF`, disabled live in `PCL-072`). Also removed from `PROMOTED_LIVE_BARBELL_TRACKS`. |
| `S3_IPO_ANCHORED_FIRST_PRICER` | `ZERO_SIGNAL_DEAD` | Pre-existing (PCL-054) | `0` (`0/0`) | `+$0.00` | `+$0.00` | `--` | `--` | `0` | `0` signals and `0` fills across `192.7h` shadow runtime. |
| `S4A_DISPUTED_COMPLETE_SET_MERGE` | `FAKE_STRUCTURAL_ARB` | Pre-existing (2026-11-30 / PCL-054) | `0` (`0/0`) | `+$0.00` | `+$0.00` | `--` | `--` | `0` | Polymarket binary books are mirrored (`NO_ask == 1 - YES_bid`), so `YES_ask + NO_ask < 0.985` is mathematically impossible on live consistent snapshots; only stale/split-fetch false positives could fire. |
| `T2D_MENTIONS_AND_HAWKES_COUNTS` | `FAKE_HEATER_NEGATIVE_SKILL` | Pre-existing (PCL-064) | `14` (`8/6`) | `+$24.53` | `+$15.15` | `1.08` | `-0.164` | `3` | Headline `+$24.53` (`+$15.15` @ 1.5x) is illusory: `BSS = -0.164`, `PF = 1.08`, `LBO < 0`, `CI95 = [-200.96, +207.95]` — 1 lucky `+$119.68` Elon bracket masked negative skill; early pre-fix parser fired `current_count=104` on `40-64` brackets. |
| `T2G_ALTCOIN_CONSERVATIVE_VOL_NO` | `SHORT_GAMMA_STEAMROLLER` | Pre-existing (PCL-064) | `4` (`3/1`) | `-$41.96` | `-$43.49` | `0.13` | `-0.037` | `2` | `4` closed (`3W/1L`, `3` clusters): `-$41.96` 1x / `-$43.49` 1.5x, `PF 0.13`, `BSS -0.037` (`-$50.00` tail hit vs `+$2.99` max win). |
| `T3A_GLOBAL_ENSEMBLE_WEATHER_NO` | `FORECAST_WEATHER_STEAMROLLER` | Pre-existing (PCL-054) | `6` (`5/1`) | `-$9.05` | `-$11.95` | `0.70` | `-0.057` | `0` | `6` closed (`5W/1L`, `6` clusters): `-$9.05` 1x / `-$11.95` 1.5x, `PF 0.70`, `BSS -0.057` (`-$40.00` tail hit). |
| `T3A_HRRR_WEATHER_NO` | `FORECAST_WEATHER_STEAMROLLER` | Pre-existing (PCL-054) | `7` (`6/1`) | `-$3.26` | `-$8.70` | `0.78` | `-0.126` | `0` | `7` closed (`6W/1L`, `7` clusters): `-$3.26` 1x / `-$8.70` 1.5x, `PF 0.78`, `BSS -0.126` (`-$40.00` tail hit; unwired). |
| `T3B_P4_PREMATURE_UMA_PANIC` | `STALE_PRE_FIX_ZERO_SIGNAL` | NEWLY ARCHIVED (PCL-084, 2026-12-07) | `0` (`0/0`) | `+$0.00` | `+$0.00` | `--` | `--` | `1` | `0` closed trades in `192.7h`, unwired (`N`), hardcoded `p_model=0.85`; sole open trade (*AI solve Riemann Hypothesis in 2026*) was a pre-`PCL-051` anytime-trigger bug (`0` valid signals since fix). |
| `T3C_SIBLING_LIQUIDITY_VACUUM` | `PROVEN_NEGATIVE_EV` | NEWLY ARCHIVED (PCL-084, 2026-12-07) | `15` (`6/9`) | `-$51.99` | `-$61.79` | `0.72` | `-0.023` | `5` | `15` closed (`6W/9L`, `40%` WR, `13` clusters): `-$51.99` 1x / `-$61.79` 1.5x, `PF 0.72`, `BSS -0.023`, `12.0%` MaxDD. |
| `T4B_STRIKE_LADDER_CONVEXITY_RV` | `CONTAMINATED_PRE_FIX_AND_LIVE_BLEEDER` | NEWLY ARCHIVED (PCL-084, 2026-12-07) | `7` (`6/1`) | `+$309.87` | `+$291.09` | `21.31` | `+0.125` | `7` | Headline `+$309.87` (`+$291.09` @ 1.5x, `6W/1L`) is 100% pre-`PCL-069`/`PCL-075` (before Deribit wing veto & `T4C` contradiction suppression): `5/6` wins were one-way crypto-crash `NO` bets during the Dec 2-5 BTC drop (`$58k->$46k`). Live lost `-$0.21` realized (`2W/2L`) + `-$11.36` open near-zero ETH NOs (`-$11.56` total; paused live `PCL-075`). Paused in shadow to block selective auto-canary re-promotion off tainted pre-fix history. |
| `T4D_FAVORITE_LONGSHOT_BIAS_NO` | `STATISTICALLY_NEGATIVE_EV` | Pre-existing (PCL-064) | `16` (`12/4`) | `-$62.74` | `-$64.23` | `0.20` | `-0.039` | `7` | `16` closed (`12W/4L`, `13` clusters): `-$62.74` 1x / `-$64.23` 1.5x, `PF 0.20`, `BSS -0.039`, `CI95 = [-126.60, -20.12]` (entire 95% CI strictly negative). |
| `T4E_SPORTS_HEAVY_FAV_MAKER` | `SHORT_GAMMA_STEAMROLLER` | Pre-existing (PCL-054) | `2` (`1/1`) | `-$34.64` | `-$34.86` | `0.10` | `-0.058` | `0` | `2` closed (`1W/1L`, `2` clusters): `-$34.64` 1x / `-$34.86` 1.5x, `PF 0.10`, `BSS -0.058` (`-$38.94` hit vs `+$4.30` win). |
| `T4F_LIVE_SCOREBOARD_WINPROB` | `PROVEN_NEGATIVE_EV` | Pre-existing (PCL-054) | `12` (`9/3`) | `-$50.08` | `-$53.49` | `0.55` | `-0.118` | `0` | `12` closed (`9W/3L`, `12` clusters): `-$50.08` 1x / `-$53.49` 1.5x, `PF 0.55`, `BSS -0.118`, `12.0%` MaxDD (adverse selection from Finland latency). |
| `T4H_KALSHI_ORACLE_LAG` | `FAKE_HEATER_NEGATIVE_SKILL` | Pre-existing (PCL-064) | `15` (`8/7`) | `+$28.33` | `+$17.59` | `1.09` | `-0.148` | `5` | Headline `+$28.33` (`+$17.59` @ 1.5x) has `BSS = -0.148`, `PF = 1.09`, `LBO < 0`, `CI95 = [-174.25, +257.10]`; paid taker fees across Kalshi CLI-vs-METAR weather basis. Superseded by `0%`-fee maker `T5B`. |

## 2. Active / Unpaused Tracks With Legacy Pre-Fix History Disclosed (NOT Deleted)

| Track | Current Status | Snapshot Closed (`W/L`) | 1.5x Shadow PnL | Contamination / Reset History |
| :--- | :--- | :---: | :---: | :--- |
| `T4C_MIDRANGE_DERIBIT_IV_SKEW` | **LIVE** | `14` (`10/4`) | `+$296.49` | Pre-`PCL-064` shadow (`14/14` closed `+$332.99` & `17/19` open = Dec 2-5 bearish crash, `13/14` short-crypto). Live code fixed (`PCL-064`+`PCL-080` BL skew). |
| `T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES` | **LIVE** | `4` (`1/3`) | `+$12.74` | Pre-`PCL-070` shadow (`4/4` closed `1W/3L`, `+$13.91`, `BSS -0.015` used old broken `1-sqrt(1-p)` formula). Live code fixed (exact Map-2 identity); `0` live closes (`6.2%` clip watch). |
| `T2B_SPORTS_SHARP_ANCHOR` | **SHADOW (paused live)** | `9` (`5/4`) | `-$6.77` | Reset Dec 3 (`PCL-052`, removing fake `+$86.18` cycle-stall artifact). Clean post-reset shadow `5W/4L -$6.77` @ 1.5x; paused live `PCL-070` (`-$8.55`); trimmed from `PROMOTED_LIVE_BARBELL_TRACKS` (`PCL-084`). |
| `T2C_DERIBIT_IV_AND_MACRO_LADDERS` | **LIVE** | `4` (`4/0`) | `+$12.24` | Reset Dec 2 (`PCL-048`, removing fake `rows[0]` quarterly-contango spot bug). Clean post-reset shadow `4W/0L +$12.24` @ 1.5x. |
| `T7E_CRYPTO_UPDOWN_INTRADAY_DRIFT_AND_PARTITION_RV` | **SHADOW (watch)** | `7` (`0/7`) | `-$106.87` | HIGH-ALERT WATCH (`0W/7L`, `0%` WR, `-$106.87`, `BSS -0.863`, `CI95 [-180.16, -55.41]`, `10.7%` MaxDD, `1` open; `$0.00` live risk): surged from `0W/2L` (`-$25.46`) after midnight-ET 1h/4h settles; `7c-24c` longshot entries suggest multi-day Deribit IV overprices overnight/weekend intraday variance. Not yet paused due to `test_pcl076_t7_creative_tournament_expansion.py:L280`. |

## 3. Fake Markout Mirages & Retired Shadow Rewards Arena (`28` Tracks — Stopped `PCL-045`, `2026-12-02`)

- **`15_Q3_EDGE_REBATE_MAKER` (`FAKE_MARKOUT_MIRAGE`):** Printed **`+$33.20/d`** (`PF 3.88`) on naive `+30s` mid-price markout (`460` fills) — not executable round-trip PnL.
- **`19_B2_OBI_POL_SPORTS` (`FAKE_MARKOUT_MIRAGE`):** Printed **`+$17.19/d`** (`PF 3.08`, `+153.9 bps`) on `+30s` markout, while **realized round-trip PnL was `-$18.19/d` (`-$86.28`, `PF 0.45`)** across `265` round-trips.
- **`18_B1_REBATE_POL_SPORTS_L1` (`DEAD_RETIRE_PERMANENT`):** `-$152.96` (`-$32.24/d`, `PF 0.20`, `386` round-trips).
- **`24_B3_NO_TAKER_DUMP_POLITICS` (`DEAD_RETIRE_PERMANENT`):** `-$70.93` (`-$14.95/d`, `PF 0.36`, `273` round-trips).
- **`11_S7_MAKER_REBATES` (Legacy flat-L1):** `-$32.10` (`-$6.76/d`, `PF 0.88`, `1,540` fills).
- **All `23` Domain A `LP_2A` Tracks (`0_CONTROL_V125`..`27_A7_ZERO_BLEED_SHIELD`):** `100%` failed or vacuous (`7_S6_PROACTIVE_LP2B` and `12_Q1_MKR_REWARD_LOCKED` only showed `PASS` via **`0` fills / `$0.00`** vs `-$9.37/d` control). Best active track `27_A7_ZERO_BLEED_SHIELD` lost `-$0.90/d` raw (`-$1.56/d` calibrated `0.60x`, `154.6%` scratch/gross). Live `LP_2A` lost `-$80.96` trading vs `+$39.96` LP rewards = `-$41.00` net.
- **`28_A8_WIDE_5C_CATALYST_PULLER`:** Added in `PCL-063` after unit was retired (`0` runtime data).

## 4. `alpha124` Fake Zero-Latency Atomic / Zero-Queue Shadow Sleeves (`10` Archived Entries)

| Sleeve | Classification | Shadow `T1000` (`W/L`) | Real Live (`W/L`) | Why Shadow Diverged From Reality |
| :--- | :--- | :---: | :---: | :--- |
| `D1_SAME_ORACLE_DOMINANCE_BOX` | `FAKE_ZERO_LATENCY_ATOMIC_SHADOW` | `+$3620.46` (`367W/1L`) | `-$17.50` (`13W/9L`) | Shadow assumes atomic 2-leg FOK (`+$3,620.46`, `367W/1L` on `T1000`); real Finland `POST /orders` evaluates legs independently (`-$17.50` live, `0` complete crypto boxes since Nov 25). |
| `D1_QUIET_BOOK_BOX` | `FAKE_ZERO_LATENCY_ATOMIC_SHADOW` | `+$787.99` (`50W/1L`) | `-$1.14` (`0W/1L`) | Same non-atomic 2-leg FOK assumption (`+$787.99` `50W/1L` shadow vs `-$1.14` live). |
| `D1_4H_DOMINANCE_BOX` | `FAKE_ZERO_LATENCY_ATOMIC_SHADOW` | `+$53.40` (`9W/0L`) | `$0.00` (`0`) | Same non-atomic 2-leg FOK assumption (`+$53.40` `9W/0L` shadow). |
| `D1_MAKER_ANCHOR_BOX` | `LEGACY_PAUSED_NON_ATOMIC` | `+$53.15` (`19W/7L`) | `$0.00` (`0`) | Sequential maker-anchor box (`19W/7L`, `+$53.15` shadow); superseded by `XM_PASSIVE_MAKER_CANARY` / Wave-6 `R0`. |
| `S2_RTDS_EXACT_TWAP_INTEGRATOR` | `FAKE_ZERO_QUEUE_ADVERSE_SELECTION` | `+$75.97` (`45W/0L`) | `-$5.47` (`8W/1L`) | Shadow `45W/0L +$75.97` ignores `$17k` median L1 queue adverse selection; real live lost `-$5.47` (`8W/1L`, `PF 0.10`); Purged WFO `0` passing configs on `10,175` 5m candles. |
| `S2_EXACT_TWAP_LOCK` | `FAKE_ZERO_QUEUE_ADVERSE_SELECTION` | `+$60.74` (`11W/1L`) | `$0.00` (`0`) | Shadow `11W/1L +$60.74`; retired alongside `S2_RTDS_EXACT_TWAP_INTEGRATOR`. |
| `SOC2_EXACT_SCORE_2D_LATTICE` | `RETIRED_NON_ATOMIC_LATTICE` | `+$47.47` (`5W/1L`) | `-$8.67` (`0W/4L`) | Shadow `5W/1L +$47.47` vs real live `0W/4L -$8.67`. |
| `B4_TOUCHED_BARRIER_WICK_LOCK` | `PROVEN_NEGATIVE_EV` | `-$113.07` (`1W/1L`) | `$0.00` (`0`) | Shadow `1W/1L -$113.07` (`T1000`). |
| `GAS1_AAA_GASOLINE_LOCK` | `PROVEN_NEGATIVE_EV` | `-$160.71` (`0W/2L`) | `+$0.05` (`1W/0L`) | Shadow `0W/2L -$160.71` (`T1000`). |
| `W_PRUNE1_NR0_BASKET` | `PROVEN_NEGATIVE_EV_KMIA` | `-$62.52` (`0W/2L`) | `-$16.35` (`0W/1L`) | Shadow `0W/2L -$62.52`; live Nov 7 KMIA dispute settled `-$16.35` (`W_PRUNE1_DEAD_NO_BOND` `-$34.19`). |

## 5. Directional Alpha Shadow Daemon (`6` Archived Sleeves — Service Stopped `2026-12-06 16:55 UTC`)

- `P1_SHORT_OVERREACTION_REVERSION__HOLD`: `4W/8L`, `-$19.77` (`PF 0.49`, `4` open) — paused `PCL-064`.
- `HYP_007R_AUGMENTED_CONTENDER_NO__HOLD`: `1W/1L`, `-$13.44` (`PF 0.25`, `18` open stuck) — paused `PCL-064`.
- `ZERO_FEE_LIVE_L2_OBI_SNAPBACK__PRE_EXIT`: `70W/178L`, `-$8.72` (`PF 0.55`) — paused `PCL-064`.
- `HYP_012R_ZERO_PARAM_UP_SPIKE_FADE__HOLD`: `0/0` — ported to Barbell `T5J`.
- `HYP_018_SEMANTIC_POLARITY_AWARE__HOLD`: `0/0` — ported to Barbell `T5J`.
- `HYP_023_WEATHER_HORIZON_ROUNDING__HOLD`: `0/0` — zero signals.
- *(Note: `P3_LIQUIDITY_SHOCK_SNAPBACK__HOLD` (`9W/10L`, `+$83.31` realized, `-$11.80` unrealized, `PF 3.50`, `CI95_lo = -0.66`) is **NOT** deemed fake; it is dormant while the unit is stopped.)*

## 6. Previously Archived External & Legacy Backtest Tournaments

- **Hyperliquid RV Perps Liquidation-Cascade Tournament:** Archived `2026-12-04 UTC` (`-$309.57` shadow, `$0.00` live capital risked) — see `docs/hyperliquid_rv/ARCHIVE_POSTMORTEM_2026_12_03.md`.
- **Legacy Backtest Tournaments (`RD-ACE`, `Tournaments 2–12`, `B0–B7`):** Archived in `archive/legacy_tournaments/`.
