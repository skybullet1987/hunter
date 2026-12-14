# Dominus v11.0 — Colab Research & Live QA/Bottleneck Report (`2026-12-13 19:10 UTC`)

**Scope:** Item 2 (Offline Colab-Based Research & Notebook 06 `v2.3` Upgrades) + Item 3 (Read-Only Live QA & Bottleneck Audit on `kraken-finland`).  
**Live Impact:** **Zero live Harvester restarts, zero live config edits, `0/16` protected files modified.**

---

## 1. Item 2 — Offline Colab Research Results (`Zero Live Risk`)

### 1.1 Unbiased Historical Backtest: `T15A_EQUITY_COMMODITY_OPTIONS_IV_SMILE_MAKER` -> **`REJECT_BLUEPRINT`**
Executed the real Stage 4b empirical replay locally across **120 unbiased resolved European `close above/below` equity contracts** (`489` Gamma pool, `138` symbol-date clusters, `120/120` Polymarket Data API v2 hourly bars + Yahoo Finance 1h spots + CBOE `^VIX`/`^VXN`/`^VXAPL`/`^VXAZN`/`^VXGOG`), after fixing two critical bugs discovered in Notebook 06 `v2.2`:
- **Bug Fixed #1 (Gamma API `HTTP 406`):** Polymarket Gamma `/events` now rejects `limit > 50` with `HTTP 406: Not Acceptable` (`limit=60` returned `0` markets). Upgraded to `limit=50` + `offset=(0, 50)`.
- **Bug Fixed #2 (`2x` Equity Intraday Volatility Understatement):** Dividing RTH hours by `252 * 24` understated remaining intraday vol by `~52%` (falsely pricing ITM contracts near `0.996`). Replaced with `equity_variance_clock_days()` (`72%` daily variance in `6.5h` RTH, `28%` overnight, `0%` weekends) + strict live RTH spot freshness (`<= 90m`) + pre-close CLV cutoff (`<= end_ts - 600s`).

| Cohort (`T15A`, Fixed `6.5h` RTH Variance Clock) | Trades / Clusters | WR | `1.5x` PnL | `PF` | `LBO` | `CI95_lo` | Avg CLV | `CPCV PBO` | Verdict |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Full Two-Sided (`YES + NO`)** | `78` / `37` | `50.0%` | `+$11.02` | `1.03` | `-$38.41` | `-$5.12` | **`-71.7 bps`** | `0.400` | **`REJECT`** |
| `YES` Side Only | `44` / `29` | `34.1%` | `-$221.45` | `0.24` | `-$229.55` | `-$10.50` | `-1,361.8 bps` | `1.000` | `REJECT` |
| `NO` Side Only *(bear-tape confounded)* | `34` / `22` | `70.6%` | `+$232.47` | `3.32` | `+$167.00` | `+$1.58` | `+1,597.9 bps` | `0.000` | `CONFOUNDED` |
| **Non-Crash Symbols Only (`AAPL`/`AMZN`/`META`/`PLTR`/`TSLA`)** | `45` / `22` | `42.2%` | `-$32.62` | `0.87` | — | — | **`-113.7 bps`** | — | **`REJECT`** |

**Conclusion:** Do **not** wire Parkinson/CBOE-proxy `T15A` into shadow or live. The apparent `NO` edge was driven by a sharp 55-day tech selloff (`NVDA -40.4%`, `GOOGL -21.1%`, `MSFT -16.8%`); on flat symbols it lost `-113.7 bps` CLV. Single-stock equity IV edge requires live strike-specific option chains (skew + earnings term structure), not daily vol proxies.

### 1.2 Granular Real-L2 Sports & Non-Crypto Sub-Niche Map (`mine_granular_subniches`)
Slicing real Dominus L2 shadow settlements by `(track, vertical, market_type, exec_bucket)`:
- **Confirmed Positive-CLV `0%`-Maker Sub-Niches (Keep Soaking in Shadow):**
  - `T2B` `NHL` (`T15C`, already admitted in `PCL-162`): `4W/1L`, `+$20.82`, `PF 3.38`, `LBO +$12.24`, `+1,529 bps` CLV.
  - `T2B` `SOCCER MONEYLINE` (clean pre-game ex-`PCL-158` date bug): `3W/1L`, `4` clusters, `+$29.91`, `PF 3.61`, `LBO +$5.61`, `+2,950 bps` CLV.
  - `NBA TOTAL` (`T10A` + `T2B` pooled): `3W/1L`, `4` clusters, `+$13.51`, `PF 2.60`, `LBO +$2.57`, `+350 bps` CLV.
  - `T10A` (`Pinnacle Multi-Sport Sharp Maker`): `7/10` trades had positive CLV (`+100` to `+350 bps`, `+437.3 bps` overall across `11` clusters); negative realized PnL was `1` Cricket `50-50` void (fixed `PCL-158`) + small-sample variance. Closest uncorrelated candidate to `20` clusters.
- **Toxic Negative-CLV Sub-Niches (Do Not Isolate / Monitor for Quarantine):**
  - `NBA MONEYLINE` (`0W/5L`, `-$45.03`, `-278.1 bps` CLV), `TENNIS MONEYLINE` (`9W/9L`, `-$25.94`, `-437.3 bps` CLV), `WEATHER RANGE TKR` (`10W/21L`, `-$223.04`).

### 1.3 Kalshi v2 Non-Weather Supply Fix (Notebook 06 `v2.3` Cell 10)
Generic `/events` pagination hit 2028/2099 markets first (`5` tight markets in 500 events) and Kalshi v2 deprecated `volume`/`volume_24h` in favor of `volume_fp`/`volume_24h_fp`. Targeted short-TTE `series_ticker` queries immediately unlocked **66+ active tight non-crypto markets** (`KXNBAGAME` `18`, `KXNFLGAME` `18`, `KXNHLGAME` `14`, `KXEPLGAME` `10`, `KXINXY` `6`, `KXWTI` `4`, `KXCPI` `2`).

---

## 2. Item 3 — Live QA & Bottleneck Audit (`kraken-finland`, Read-Only)

### 2.1 `D1_SAME_ORACLE_DOMINANCE_BOX` & `PCL-165` Verification
- **Root Cause of `d1_probation_breaker_tripped = False`:** `D1` was blocked `692x` from `00:46` to `14:45:28 UTC` (`losses=1/1, net=-$0.19`), until `PCL-161` deployed at `14:45 UTC` and reset `live_sleeve_reset_entry_ts["D1_SAME_ORACLE_DOMINANCE_BOX"] = 1797170000.0`.
- **Current State:** `D1` is **armed live** (`0` fills / `$0.00` EV over `4.2h` since `14:45 UTC`), causing `alpha124-shadow` to keep streaming `D=8` tokens at `34.9%` CPU (host load is healthy at `0.92`, so no emergency). If `D1` takes a single loss (`POL-29`), `PCL-165` automatically suppresses its WS streams within `<= 30s`.
- **Owner Decision (Post-Soak):** Either keep `D1` on its `1`-loss probation OR explicitly set `enable_graduated_d1_box = false` to permanently reclaim `~25–30%` `alpha124` CPU given `D1`'s `13W/12L (-$17.69)` lifetime record.

### 2.2 Bucket-1 (`1.10%` Fill-Rate) Bottleneck Audit (`Dec 10–13`, `635` Live Attempts)
| Sleeve | Attempts (`4d`) | Fills | Fill Rate | `OUTBID_RELEASED` | `0.999` Wall (`Dec 13`) | `30s` Live Markout (`maker_markouts`) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| `SP2_NBA_ENDGAME_LOCK` | `454` | `1` | **`0.22%`** | `332` (`73.1%`) | `16 / 67` (`51` non-wall) | **`+1.06c`** (`n=24`, `17W/0L`) |
| `SP4_SUBPERIOD_CLINCH` | `60` | `1` | **`1.67%`** | `27` (`45.0%`) | `5 / 10` (`5` non-wall) | **`+0.25c`** (`n=2`, `2W/0L`) |
| `MKR_LOCK1_POST_CLINCH` | `55` | `0`*(+1)* | `0.0–1.8%` | `25` (`45.5%`) | `15 / 15` | **`+0.59c`** (`n=8`, `10W/0L`) |
| `BOND1_UMA_RESOLUTION` | `63` | `5` | `7.94%` | `29` (`46.0%`) | `3 / 3` | `-0.19c` (`n=356`, `298W/0L`) |
| **TOTAL (`4` Days)** | **`635`** | **`7`** | **`1.10%`** | **`414` (`65.2%`)** | **`39 / 95` (`41%`)** | — |

- **Deterministic `PLUMBING_0_PARAM` Bug Found on `SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION`:** Omitted from 4 places in the SLL repeg/hold pipeline:
  1. `prepare_sll_stalk_guard` (`src/polymarket_research/riskless_protocol_v2_expansion.py:16720`) drops `SP4` to **`stalk_repeg_cap = 1`** after a single `< 12s` outbid and applies a **`300s` event-wide cooldown** across sibling NFL/NBA Q1/1H markets (observed live today `18:51–18:53 UTC` on NFL Q1 `7649610`: pegged `$0.95 -> $0.97`, then froze at `$0.97` while the book jumped to `$0.999` and canceled `45s` later).
  2. `polymarket_live_harvester.py:13089` (`_base_max_outbid_rp = 6..8` only covers `B2`/`SP2`).
  3. `polymarket_live_harvester.py:13108` & `eval_sll_live_book_poll:16380` (`_ample_0998_hold_300s` omits `SP4`).
  4. `eval_sll_live_book_poll:16271` (live dynamic `resolve_sll_effective_max_bid_px` refresh omits `SP4`).
- **`SP2` Outbid Churn (`454 -> 1`):** `51/67` Dec 13 releases are `1–2` tick outbids at `$0.960–$0.991` where `ceil_l = p_model - min_maker_edge` blocks repeg, triggering a `10s` cancel + immediate re-entry loop (`+67` `SCENARIO_WALL_FACTOR_DIRECTION_CAP` hits on NBA games).

### 2.3 Bucket-2 (`T4C` / `T2C` / `T5G`) Live Funnel
- `T4C`: `12W / 0L` (`+$7.42`), `100%` `0%`-fee `EARLY_TP` / runner conversion. Healthy.
- `T2C`: Unblocked by `PCL-160`/`PCL-161` -> `4` quotes + **1st live fill (`18:14 UTC`, `7660148` `NO 5sh @ $0.90`)**. Healthy.
- `T5G`: `1` pre-`PCL-163` `T2C` veto (`14:08 UTC`, now fixed); `0` live fills since `14:08 UTC` (waiting on `>= +400 bps` post-rollover edge). Keep monitoring post-fix CLV over the 48–72h soak.
