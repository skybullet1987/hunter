# Dominus Daily Tournament Master & Model Fleet Architect Report (`2026-12-14`)

**Run Timestamp:** `2026-12-14 16:31 UTC` | **Commit Anchor:** `PCL-173` (Shadow-Only `0`-Param Feed/Parity Repairs & Negative-EV Pruning)  
**Production Host:** `kraken-finland` (`europe-north1-b`, `2` vCPU / `3,907 MiB` RAM, systemd `MemorySwapMax=0B`)  
**Workspace Lock:** Acquired & verified via `scripts/workspace_lock.py run --owner polymarket-tournament-master`  
**Operating Charter:** DOMINUS `v11.0` Dual-Bucket Positive-CLV Hybrid (`0/16` protected governance files touched; zero live parameter auto-tweaks; disputed `R0_40` position undisturbed per `D-001`)

---

## 1. Real-Money Live Anchor vs. Virtual Shadow Separation (Strict Accounting Boundary)

> [!IMPORTANT]
> Real-money wallet cash, live open positions, and reconciled NAV (`~$114–$129`) are strictly segregated from the `$1,000.00` virtual shadow arena benchmark (`GRADUATION_REPORT` / `SHADOW_SCOREBOARD`).

| Account Metric (`2026-12-14 16:30 UTC`) | Amount / Status | Source / Notes |
| :--- | :---: | :--- |
| **Real Liquid Bankroll (`pUSD`)** | **`$114.09`** (`$114.088974`) | `live_harvester_state.json` (`live_bankroll`) & `audit_losing_trades.py --check` |
| **Live Open Positions (`5` legs)** | **`$14.95` cost / `$12.87` MtB** (`-$2.07` MtB) | `R0_40` `7393476` (`$2.225`, `uma=disputed`, **untouched** per `D-001`) + `7404247` (`$2.70`); `T4C` `7681506` (`5sh @ $0.82 = $4.10`); `T5G` `7807928` (`13sh @ $0.22 = $2.86`) & `7807925` (`6sh @ $0.51 = $3.06`) |
| **Account Equity / Reconciled NAV** | **`$129.03` Eq / `$125.54` NAV** | `audit_losing_trades.py --check` = **`ALL_GOOD`** (`$125.484` harvester state; `$126.88` grad-eval CLOB bid ref) |
| **Operating Tier / Risk Halt / HWM** | **`HYPER_GROWTH`** / **`risk_halt=False`** | HWM `$303.01`; `0` uninspected losses; `0` live riskless anomalies; `0` bus alerts |
| **Virtual Shadow Arena Benchmark** | **`$1,000.00` Virtual NAV** | Cycle `7181`, `372.00h` (`Day 15.50`), `barbell-shadow-arena` RSS **`155.1 MiB`** (`fast_refresh #1` **`151.8 MiB`**, `8.59s`) |

---

## 2. Live-vs-Shadow Calibration Drift, Fill-Rate, Slippage & Parity Audit

### 2.1 Settled Live Sleeves (`v11.0` Window `closed_at_ts >= 1797120000`, `2026-12-13..14`) vs. `1.5x`-Stressed Shadow
| Live Sleeve / Track (`v11.0` Clip) | Live Post-`v11` (`W/L`, Net PnL, Fee) | Live Cum (`W/L`, Net PnL) | Mapped Entry Conv. & Maker Slippage (`Dec 13-14`) | `1.5x` Shadow Expectation (`W/L`, PnL, PF, CLV) | Review Verdict |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **`BARBELL_T4C_DERIBIT_SKEW`** (`9.0%`) | **`17W/2L +$8.5063`** (`not=$57.37`, `fee=$0.0137`) | `76W/20L/1F +$7.7499` (`not=$393.28`) | `15/25 = 60.0%` (`0` entry slip / `$0.0000` entry fee) | `24W/16L (60%)`, **`+$443.55`**, `PF 3.57`, `LBO +$343.22`, `BSS +0.079`, `CLV +771.4 bps (16)` | Healthy; strong positive EV live & shadow |
| **`BARBELL_T2C_DERIBIT_IV`** (`7.5%`) | **`2W/0L +$0.7130`** (`not=$13.19`, `fee=$0.0000`) | `5W/1L +$1.9251` (`not=$36.58`) | `2/16 = 12.5%` (`0` entry slip / `$0.0000` entry fee) | `18W/0L (100%)`, **`+$85.63`**, `PF >=99.0`, `LBO +$53.88`, `BSS +0.268`, `CLV +915.6 bps (7)` | Healthy; selective maker fill rate |
| **`BARBELL_T5G_BARRIER_REFL`** (`6.0%`) | **`1W/1L -$0.1727`** (`not=$6.01`, `fee=$0.0127`) | `3W/1L +$1.0448` (`not=$15.33`) | `4/18 = 22.2%` (`1` pre-`PCL-169` stop-out `-$1.4527`, `1` post-fix `EARLY_TP +$1.28`) | `3W/1L (75%)`, **`+$45.55`**, `PF 5.29`, `LBO +$6.97`, `BSS +0.103`, `CLV +1947.5 bps (2)` | Healthy post-`PCL-169`; monitor sample growth (`2` open) |
| **Bucket 1 `R0` Core** (`BOND1`, `MKR_LOCK1`, `SP2`, `SP4`) | **`9W/0L +$0.2300`** (`not=$84.74`, `fee=$0.0054`) | Core `340W/2L` baseline | Post-clinch / UMA lock execution | Deterministic `0`-loss floor | Intact; unaffected by Bucket 2 |
| **Paused Bleeders (`T5B`, `T4G`, `T4B`, `T8D`, `T2E`, `D1`, `B2`, `LP_2A`, `S2`)** | Paused live (`0` new `v11.0` entries) | `T5B` `89W/24L -$17.5353` (`Esports 79W/13L -$0.13`, `Sports/Macro/Props 5W/4L +$5.07`, `Weather 3W/7L -$23.85`) | Permanently quarantined per `PCL-153` / `D-018` | Excluded unless fresh `+100 bps` OOS + Owner approval | **No active live track has rolling neg EV over `>= 10` trades** |

### 2.2 `auto_graduation_state.json` & Fair-Prob Parity Audit
- **`auto_graduation_state.json` (`2026-12-14 16:05:10 UTC`):** `barbell_status = READY_FOR_CANARY_GRADUATION`, `barbell_ready_tracks = ["T4C_MIDRANGE_DERIBIT_IV_SKEW"]` (`GRADUATED_CANARY` since `2026-12-12 18:35:09 UTC`), `manual_graduation_only = True` (`OVERLAY_MANUAL_GRADUATION_ONLY`), `selective_auto_canary.allow_barbell_auto_canary = False`, `config/auto_grad_config_overlay.json` absent (`portfolio_decision = PROMOTE_SINGLE_CAPPED_CANARY`).
- **`barbell_live_fair_probs.json` & `markets_by_track` Isolation (`cycle=7181`):** `308` primary markets / `118` isolated `markets_by_track` entries. Verified on all `3` live Bucket-2 open positions via `_resolve_live_fair_prob_for_track`:
  - `7681506` (`BARBELL_T4C_DERIBIT_SKEW`): `primary = T2C 0.24827` vs `by_track["T4C_MIDRANGE_DERIBIT_IV_SKEW"] = 0.19403` (isolated, zero cross-track bleed).
  - `7807925` (`BARBELL_T5G_BARRIER_REFL`): `by_track["T5G_BARRIER_VS_EXPIRY_REFLECTION_RV"] = 0.34963` vs `T2C = 0.42444`.
  - `7807928` (`BARBELL_T5G_BARRIER_REFL`): `by_track["T5G_BARRIER_VS_EXPIRY_REFLECTION_RV"] = 0.14640` vs `T2C = 0.13347`.

---

## 3. Shadow Tournament Health, Leading Candidates & `R0` Funnel (`cycle=7181`)

### 3.1 Top Shadow Performers (`$1,000` Virtual Benchmark, Canonical `PF >= 1.35`, `1.5x` Slippage, `CI95 > 0`, `LBO > 0`)
- **`T4C_MIDRANGE_DERIBIT_IV_SKEW`**: **`PASS_GRADUATION_READY`** (`13/0/0`), `24W/16L`, `22/20` clusters, `+$443.55` (`1.5x`), `PF 3.57`, `CI95_15x [+77.01, +863.50]`, `LBO +$343.22`, `BSS +0.079`, `CLV +771.4 bps (16)`.
- **`T2C_DERIBIT_IV_AND_MACRO_LADDERS`**: `12/1/0`, `18W/0L`, `15/20` clusters, `+$85.63` (`1.5x`), `PF >=99.0`, `CI95_15x [+53.48, +140.38]`, `LBO +$53.88`, `BSS +0.268`, `CLV +915.6 bps (7)` (already authorized live in `v11.0`; `5` more clusters to formal `20`).
- **Standby Positive-CLV Cohort:** `T4B` (`16/20`, `+$513.57` `1.5x`, `PF 8.23`, paused live due to `-1213.2 bps` open CLV warning), `T5G` (`3/20`, `+$45.55`, `CLV +1947.5 bps`), `T5H` (`5/20`, `+$71.32`), `T9J` (`4/20`, `+$60.18`, `CLV +1088.0 bps`), `T10C` (`5/20`, `+$69.25`, `LBO -$6.07`), `T10B` (`4/20`, `+$29.05`, `PF 3.80`), `T3E` (`2/20`, `+$13.72`, `BSS +0.979`).
- **Multiple Testing (`dsr_n_trials = 104`):** `dsr_pass_95_tracks = []`, `bh_fdr_pass_tracks = []` (`empirical_sr_var = 0.332571`).

### 3.2 `R0` Funnel (`signals_seen` vs `ttl_renewals`, Unfilled Expiry Reasons & Feed Audits)
- **Silence TTL Breakdown (`104` tracks):** `ACTIVE=20`, `AUDIT_PARSER=2` (`R0_24`, `R0_25`), `OK_QUIET=5`, `PAUSED=62`, `PAUSED_DRAINING=9` (incl. `T6B`), `RETIRED_STRUCTURAL=1` (`S4A`), `SIGNALS_NO_FILLS=3`, `SIGNALS_NO_FILLS_AUDIT=1` (`R0_23`), `SOAKING=1` (`T15C`) -> **`72` Paused / `32` Active**.
- **`R0` Intracycle Tape Funnel:** `fill_sources = {"L2_ASK_CROSS": 2, "TAPE_TRADE_THROUGH": 3}` | `r0_tape_diag_total = {"TAPE_ABOVE_LIMIT": 22, "TAPE_ZERO_VOL": 382, "UNWIND_DEPTH_THIN_SKIP": 7, "ZERO_VOL_COOLDOWN_SKIP": 1377, "ZERO_VOL_PREFILTER_SKIP": 1130}`.
- **Active `R0` Unique `signals_seen` vs `ttl_renewals` & Unfilled Reasons:**
  - `R0_26` (`sig=80`, `ttl_ren=553`, `TTL_EXPIRED=316`) — UFC distance vs decision dominance.
  - `R0_16` (`sig=65`, `ttl_ren=28`, `open=1`, `cl=1`, `TTL_EXPIRED=42`, `BOX_COST_EXCEEDED=36`, `HEDGE_BOOK_MISSING=1`).
  - `R0_19` (`sig=22`, `ttl_ren=1`, `TTL_EXPIRED=5`), `R0_05` (`sig=10`, `ttl_ren=7`, `TTL_EXPIRED=12`), `R0_39` (`sig=7`, `ttl_ren=2`, `TTL_EXPIRED=7`, `BOX_COST_EXCEEDED=2`).
  - `R0_44` (`sig=5`, `ttl_ren=2`, `cl=2`, `BOX_COST_EXCEEDED=3`, `TTL_EXPIRED=2`), `R0_40` (`sig=4`, `ttl_ren=25`, `cl=1`, `TTL_EXPIRED=23`, `BOX_COST_EXCEEDED=5`), `R0_04` (`sig=5`, `ttl_ren=3`, `TTL_EXPIRED=7`).
- **Feed/Parser Triage (`R0_24` / `R0_23` / `R0_34`):** Live probe verified `R0_24` `ZERO_VOL_PREFILTER_SKIP` reflects true `$0` `volume24hr` on esports `totals`/`handicap` child markets (valid capital filter); `R0_34` (`dc=0`, `cs=0` across `12` live soccer pairs); `R0_23` (`btts=11`, spread `>= $1.00` blocking safe box fills). Note `feeds_ok.hrrr = false` & `xtracker = false` are expected while `T3A`/`R0_29`/`T2D` are paused.

---

## 4. `PCL-173` Fixes Shipped, CPU/RAM Hygiene & Deployment Proof

- **`0`-Parameter Feed, Parity & CPU Fixes Shipped (`PCL-173`, `harvester_code_changed=false`):**
  1. **`fetch_espn_sports_snapshot` US Eastern `today_ymd` Fix (`include_today_daily=None`):** Fixed midday-ET blindspot when bare ESPN endpoints linger on yesterday's `STATUS_FINAL` games; immediately lifted `T15C` `seen_nhl_pregame` from `0 -> 9` (`espn_games = 210`, `espn_games_with_odds = 70`).
  2. **`fetch_gamma_macro_fed_events` Macro/Politics Tag Expansion:** Added `cpi`, `gdp`, `unemployment`, and `french-election` (`[:20]` active slice), raising `macro_fed_events` to `52` and immediately lighting up `T16A` (`matched_cpi_mom: 0 -> 6`, `matched_cpi_yoy: 12`, `passed_cpi_yoy: 1`, `sig: 1 -> 2`, `16A_MK_7726287_NO` resting).
  3. **Paused `T4I` CPU Skip:** Guarded `_eval_t4i_closing_drift_market` + cycle caller loop via `_is_track_paused("T4I_CLOSING_HOUR_DRIFT")`, eliminating `~900` wasted market scans/cycle (`T4I` dropped cleanly from `track_reject_diag`).
  4. **`T2B_SPORTS_SHARP_ANCHOR` Tape-Fill Parity:** Routed `PREGAME_PASSIVE_MAKER` quotes through `_post_maker_shadow_quote(..., book=bk, condition_id=...)` so `condition_id`, `queue_ahead_shares`, `signals_seen`, and `/v2/trades` zero-lookahead tape fills match live parity.
  5. **Shadow Fleet Pruning (`T10A` + `T6B` -> `72` Paused / `32` Active):** Paused `T10A` (`1W/6L`, `-$60.06` `1.5x`, `PF 0.15`, `LBO -$70.81`, `BSS -0.0755`, `pinnacle_lines=0`) and `T6B` (`0W/1L`, `-$9.98`, `BSS -0.5867`, all closes/open negative CLV, redundant with `T5G`). No new Step 5 shadow track added (`T16A` already added today in `PCL-171`; fixing `T15C`/`T16A`/`T2B` unlocks 3 feeds at `-2` net active tracks).
- **2-vCPU Host Health:** `load average: 1.63, 1.40, 1.35` (`< 2.0`), `free -m`: `2086 MiB used / 1820 MiB available` (`SwapTotal=0` enforced), `barbell-shadow-arena` RSS `168.6 -> 155.1 MiB` (`151.8 MiB` post-fast-refresh).
- **End-to-End Verification:**
  - `159/159` `LOCAL_DEPLOYED_MODELS_QA_GATE` passed (`484.32s`), plus targeted `194/194` & `34/34` (`test_pcl109`, `test_apex_v51`, `test_zero_trust`) + `PROD_RUNTIME_CONTRACTS_OK` (`8/8`).
  - Pure LF (`0` CRLF across all modified files and rebuilt bundles), byte-identical ledger mirror (`POLICY_CHANGE_LEDGER.md` == `ops/autonomy/POLICY_CHANGE_LEDGER.md`), `PermissionGate.inspect_candidate_diff == (True, [])`.
  - Remote Stage Gate (`PROD_RUNTIME_CONTRACTS_OK` `231.3ms`, `36.0 MiB` RSS), `harvester_code_changed=false`, `alpha124_code_changed=false` (zero live harvester restart), `deploy_polymarket_live.py --check` == **`0/550` diffs**, and `audit_losing_trades.py --check` == **`ALL_GOOD`**.
