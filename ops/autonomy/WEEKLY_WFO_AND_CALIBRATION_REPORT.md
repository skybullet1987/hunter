# DOMINUS — Weekly Purged WFO & Calibration Review (`PROPOSAL-ONLY`)

**Generated UTC:** `2026-12-07 20:21 UTC` *(Baseline test run verifying `dominus-weekly-purged-wfo-calibration` automation permissions)*  
**Telemetry Snapshot UTC:** `2026-12-07 20:11:21 UTC` (`barbell_shadow_state.json` cycle `5928`, `207.55h` / `Day 8.65`, `135.2 MiB` RSS)  
**Latest Ledger Entry:** `PCL-093` (`86` entries, `0` duplicate headings, ledger byte-parity=`True`)  
**Mode:** **STRICTLY PROPOSAL-ONLY** — zero live numerical parameters edited, zero live deploys executed.

---

## 1. Executive Summary & Real-Money Account Snapshot (`is_real_money = True`)

> **Strict Separation:** Real-money wallet cash (`pUSD`) and settled live trades are segregated below from unrealized mark-to-bid marks and virtual `$1,000` shadow tournament benchmarks (`is_real_money = False`).

| Metric | Verified Value | Notes |
| :--- | :---: | :--- |
| **Forensic Pre-Check (`audit_losing_trades --check`)** | **`ALL_GOOD`** | `0` uninspected losses, `0` riskless anomalies, `0` bus/runtime alerts, `risk_halt = False` |
| **Liquid Wallet Cash (`pUSD`)** | **`$141.18`** (`$141.184778`) | Verified live harvester bankroll |
| **Open Positions / Cost Basis** | **`12`** / **`$47.83`** | `0` disputed UMA (`D-001`) |
| **Open Mark-to-Bid (`MtB`) / Unrealized** | **`$33.51`** / **`-$14.32`** | `2` near-zero MtM totaling `$10.59` (legacy `T4B` `$7.55` + active `T4G` `$3.04`) |
| **Reconciled Book Equity / NAV** | **`$189.02`** (`$189.019078`) | `-$60.98` below `$250` `SCALE` tier; `-$310.98` below `$500` milestone |
| **Archived Pre-Window Rollup (`213` trades)** | **`-$114.0873`** | `$1.0326` fees, `$1,683.40` notional (historical legacy losses) |
| **Shadow Arena Graduation Decision** | **`HOLD_SHADOW_ALL`** | `0` ungraduated tracks meet full cluster + `1.5x` stress gates (`PF >= 1.35`) |

---

## 2. `wfo_hypothesis_queue.jsonl` Verdict Table

*Local queue (`1,090 B`, `1` entry) and remote `kraken-finland` queue (`1,905 B`, `4` entries) inspected:*

| # | Queued UTC | Trade ID | Classification | Live Outcome | Verdict | Rationale |
| :-: | :--- | :--- | :--- | :---: | :--- | :--- |
| 1 | `2026-10-29` | `LIVE_6328767_1793237012_DOWN` | `PARAM_WFO_REQUIRED` | Legacy ETH 15m | **`APPROVED_DEPLOYED`** | `spot_only_9bps_18s` passed all 3 purged splits & deployed `2026-10-30`. |
| 2 | `2026-11-16` | `D1_LIVE_XAG_1794830400_64128_LEG_RESID` | `SEQUENCE_TELEMETRY_REQUIRED` | Rolled to archive | **`ARCHIVED_SLEEVE_PAUSED`** | Empty `wfo_grid`; `D1` leg-out unwinds banned & paused since `PCL-049`. |
| 3 | `2026-11-18` | `D1_LIVE_XAG_1795024800_22671` | `SEQUENCE_TELEMETRY_REQUIRED` | `+$0.53` (`won=True`) | **`ARCHIVED_SLEEVE_PAUSED`** | Consolidated box redeemed profitably (`$15.29` notional, `$0.0975` fee). |
| 4 | `2026-11-27` | `D1_LIVE_BTC_1795793400_71581_LEG_RESID` | `SEQUENCE_TELEMETRY_REQUIRED` | `-$6.99` (`won=False`) | **`ARCHIVED_SLEEVE_PAUSED`** | `D1_LEGGED_OUT_RESIDUAL_UNWIND` (`$22.67` notional); requires tick-sequence replay before any future `D1` re-enable. |

---

## 3. Live-vs-Shadow Calibration & Cluster Bootstrap Audit (`closed_positions[500]`)

*Deterministic `2,000`-resample cluster bootstrap (`seed=42`) on live realized `net_pnl_usd` (`is_real_money = True`) compared alongside virtual `$1,000` shadow `1.5x`-stressed results (`is_real_money = False`):*

| Sleeve / Track | Live Status | Live All (`W/L`, `Cl`) | Live Net PnL | Live 7d (`W/L`, PnL) | Live `CI95` (Cluster) | Live `LBO` | Shadow `1.5x` (`W/L`, `Cl/Req`, PnL, `PF`, `BSS`) | Flag |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- | :--- |
| `BARBELL_T4G_ESPORTS_BO3` | **LIVE** | `15W/2L` (`10`) | **`+$11.26`** | `14W/2L` (`+$9.27`) | `[+$6.12, +$16.62]` | `+$8.52` | `4W/3L`, `7/20`, `+$20.85`, `PF 1.63`, `BSS +0.031` | OK |
| `BOND1_UMA_RESOLUTION_CARRY` | **LIVE** | `174W/2L` (`132`) | **`+$8.07`** | `27W/0L` (`+$2.00`) | `[+$6.53, +$9.88]` | `+$7.53` | Core `R0` carry (n/a) | OK |
| `BARBELL_T4C_DERIBIT_SKEW` | **LIVE** | `9W/5L` (`7`) | **`+$5.54`** | `9W/5L` (`+$5.54`) | `[+$1.59, +$10.02]` | `+$3.54` | `15W/5L`, `10/20`, `+$423.46`, `PF 7.85`, `BSS +0.109` | OK (`7d` solid) |
| `BARBELL_T5J_BEHAV_MAKER` | **LIVE** | `1W/0L` (`1`) | `+$1.92` | `1W/0L` (`+$1.92`) | `n<2` | `--` | `3W/4L`, `7/20`, `+$9.69`, `PF 1.24`, `BSS +0.010` | Small `N` |
| `SP2_NBA_ENDGAME_LOCK` | **LIVE** | `15W/1L` (`15`) | `+$1.11` | `6W/1L` (`+$0.36`) | `[+$0.72, +$1.63]` | `+$0.84` | Core guarded `R1` (n/a) | OK |
| `BARBELL_T3E_METAR_LOCK` | **LIVE** | `2W/0L` (`1`) | `+$0.51` | `2W/0L` (`+$0.51`) | `n<2` | `--` | `3W/0L`, `2/20`, `+$13.72`, `PF >=99`, `BSS +0.979` | Small `N` |
| `MKR_LOCK1_POST_CLINCH` | **LIVE** | `3W/0L` (`3`) | `+$0.05` | `2W/0L` (`+$0.04`) | `[+$0.03, +$0.06]` | `+$0.03` | Core `R0` maker (n/a) | OK |
| `BARBELL_T5B_KALSHI_MACRO_MKR` | **LIVE** | `31W/9L` (`29`) | **`-$8.06`** | `30W/9L` (`-$8.12`) | `[-$47.74, +$26.77]` | `-$19.08` | `6W/15L`, `17/20`, `-$174.94`, `PF 0.19` (`FAIL_DD`) | **See split below** |
| `B2_BARRIER_NO_LOCK` | PAUSED (`paused_riskless_sleeves`) | `35W/3L` (`38`) | **`-$12.90`** | `9W/3L` (`-$17.35`) | `[-$37.97, +$6.94]` | `-$13.24` | Core guarded `R1` (n/a) | Keep paused (`N=38`, neg EV) |
| `BARBELL_T4B_CONVEXITY_RV` | PAUSED | `2W/3L` (`3`) | `-$3.86` | `2W/3L` (`-$3.86`) | `[-$6.88, -$1.80]` | `-$3.26` | `9W/1L`, `10/20`, `+$386.33`, `PF 27.96` | Keep paused (huge live-vs-shadow gap) |
| `BARBELL_T2B_SPORTS_SHARP` | PAUSED | `0W/1L` (`1`) | `-$8.55` | `0W/1L` (`-$8.55`) | `n<2` | `--` | `5W/4L`, `9/25`, `-$6.77`, `PF 0.89` | Keep paused |
| `D1_SAME_ORACLE_DOMINANCE_BOX` | PAUSED | `4W/8L` (`9`) | `-$34.65` | `0W/3L` (`-$3.46`) | `[-$73.81, -$2.30]` | `-$36.48` | Core `D1` (paused `PCL-049`) | Keep paused |
| `LP_2A_COVER_FLOOR_COMPLETE_SET` | PAUSED | `55W/98L` (`75`) | `-$80.96` | `0W/0L` (`$0.00`) | `[-$116.05, -$51.29]` | `-$80.96` | Retired `PCL-039` | Keep paused |

### `T5B` Sub-Engine Breakdown (`is_real_money = True`)
- **`Esports` (`6.8%` cap per `PCL-090`):** **`24W/0L`** (`21` clusters), **`+$9.7212`** on `$84.27` cost, `CI95 [+$8.10, +$11.37]`, `LBO +$8.82` — strong positive edge.
- **`Sports` (`3.0%` cap per `PCL-090`):** `4W/2L` (`2` clusters), `+$6.0696` on `$21.90` cost, `CI95 [-$9.89, +$22.03]`, `LBO -$4.95` — keep capped at `3.0%` pending `>= 15` clusters.
- **`Weather` (paused `PCL-074`):** `3W/7L` (`6` clusters), **`-$23.8528`** on `$40.79` cost, `CI95 [-$49.70, -$6.41]` — sole driver of headline negative `T5B` PnL; keep permanently disabled.

---

## 4. Wave-6 `R0` Funnel & Cross-Event Spot-Check (`cycle 5928`)

`6` of `32` Wave-6 `R0` tracks showed non-zero activity (`0` closed fills yet; `PCL-092` subsequently adds Wave-7 tracks `R0_33..R0_35` & `T8A..T8D` for `83` total):
- `R0_26_COMBAT_UFC_DISTANCE_VS_DECISION_DOMINANCE`: `46` `signals_seen`, `4` `ttl_renewals`, `0` open/closed
- `R0_19_US_SPORTS_ML_VS_FAVORITE_SPREAD_CORRIDOR`: `18` `signals_seen`, `0` `ttl_renewals`, `0` open/closed
- `R0_16_WEATHER_DISJOINT_BRACKET_NO_PAIR_BOX`: `9` `signals_seen`, `0` `ttl_renewals`, `0` open/closed
- `R0_20_SPORTS_ALT_SPREAD_LADDER_CORRIDOR_BOX`: `4` `signals_seen`, `0` `ttl_renewals`, `0` open/closed
- `R0_21_SPORTS_ALT_TOTAL_OVER_UNDER_CORRIDOR_BOX`: `2` `signals_seen`, `0` `ttl_renewals`, `0` open/closed
- **`R0_22_SOCCER_1X2_VS_ASIAN_05_HANDICAP_PARITY`**: `1` `signals_seen`, **`1` OPEN taker box** (`R0P_R0_SOCAH:1499890_7555705_YES`, `$44.91` virtual notional, `entry_px = $0.80222` [`+1,977.8 bps` @ 1x / `+761.1 bps` @ 1.5x]):
  - Leg 1 (`event_id 1499890`, mkt `7555705`): `YES` *"Will FK Dynamo Kyiv win on 2026-12-12?"* `@ $0.08994`
  - Leg 2 (`event_id 1504855`, mkt `7571957`): `NO` *"Spread: FK Dynamo Kyiv (-4.5)"* `@ $0.71228`
  - **Parity Spot-Check Flag:** Because legs span two different Gamma `event_id`s (`1499890` vs `1504855`), manually verify before any live promotion that both contracts reference the **exact same `2026-12-12` senior fixture** and identical 90-minute regulation settlement rules (note the wide `+1,977 bps` implied arb on a `-4.5` goal spread warrants inspecting opponent/competition parity).

---

## 5. Repo, Ledger & Doc Hygiene Audit

- **Ledger Integrity:** `86` headings through `PCL-093`, duplicate headings = `0`, root vs `ops/autonomy/` byte parity = **`True`**.
- **Line Endings:** **`0` CRLF** files across tracked/dirty text files.
- **Duplicate `tests/test_pcl*.py` Prefixes (historical multi-file waves):** `PCL049` (2 files), `PCL056` (2 files), `PCL069` (3 files), `PCL091` (2 files: `test_pcl091_auto_canary_wave1_allowlist_and_promoted_sync.py` & `test_pcl091_r0_maker_anchor_hygiene_and_signal_dedup.py`). Headings in `POLICY_CHANGE_LEDGER.md` are clean (`PCL-091`, `PCL-092`, `PCL-093`).
- **Retired Backlog Items:** `OPT-018`, `OPT-019`, and `OPT-006` retired to `RETIRED_BY_OWNER` in `ops/autonomy/state/backlog.json` & `IMPROVEMENT_BACKLOG.md`.
- **Stale Financial Anchor Docs (Pending Owner Cleanup):** `AGENTS.md` still references historical `$263.94` / `$210.26` anchors in Section 3/6; `ops/autonomy/BLOCKERS_AND_DEPENDENCIES.md` still lists Stage G ETA `2026-11-21` (`142.13h/168h`).
- **Stray Non-Dominus Untracked Directories:** `META-INF/` and `com/` (`com.mathmastery.math` Kotlin/Java `.class` files) present at repo root — excluded from git commits; safe to delete once owner confirms they belong to another project.

---

## 6. Owner-Approval Proposal Checklist (`0` Live Changes Applied)

1. **`B2_BARRIER_NO_LOCK` Negative Rolling EV Verification (`35W/3L`, `-$12.90` cumulative / `-$17.35` 7d, `CI95 [-$37.97, +$6.94]`):** Verified already hard-paused in `config/polymarket_strategy_and_risk.json` (`paused_riskless_sleeves`); keep paused pending local Purged WFO on jump-touch risk.
2. **`R0_22` / `R0_34` / `R0_33` / `R0_25` Settlement-Rule Asymmetry Guard (`1499890` vs `1504855` — RESOLVED via `PCL-094`):** Gamma audit confirmed `7555705` (3-way NegRisk ML: `Cancel -> Draw=$1, Team=$0`) vs `7571957` (2-way binary spread: `Cancel -> 50-50 = $0.50`) pays `$0.50 < $1.00` on postponed games; sealed in `PCL-094` across `R0_22`, `R0_34`, `R0_33`, and `R0_25`.
3. **Optional `wfo_hypothesis_queue.jsonl` Status Hygiene:** Mark the 3 `D1` Nov-2026 rows `ARCHIVED_SLEEVE_PAUSED` on `kraken-finland` so future weekly scans start clean.
4. **Update Stale Header Anchors:** Refresh `AGENTS.md` (currently shows `$263.94` / `$210.26`) and `ops/autonomy/BLOCKERS_AND_DEPENDENCIES.md` (Stage G retired per `D-014`).
5. **Confirm Stray Dirs:** Confirm whether `META-INF/` and `com/` at repo root can be removed.
