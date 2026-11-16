# Deliverable E — Market Microstructure, Execution Economics & Forward Shadow Research Architecture

**Author:** Agent D (`@microstructure`)  
**Date:** `2026-11-12 UTC`  
**Operating Boundary:** `STRICT_READ_ONLY_RESEARCH` (`0` live orders, `0` credentials loaded, `0` production files touched, `D-001`..`D-011` & `RT-01`..`RT-14` compliant)  
**Owned Implementation Modules:**
- Execution & Cost Engine: [execution_microstructure.py](file:///C:/Users/Anton/source/repos/Dominus/src/directional_alpha/execution_microstructure.py)
- Forward Shadow Research Runner (`DirectionalShadowRunner`): [shadow_runner.py](file:///C:/Users/Anton/source/repos/Dominus/src/directional_alpha/shadow_runner.py)
- Live 7-Sleeve Continuous Shadow Daemon: [run_directional_shadow_daemon.py](file:///C:/Users/Anton/source/repos/Dominus/scripts/directional_alpha/run_directional_shadow_daemon.py)
- Isolated `kraken-finland` Deployer & Verifier: [deploy_directional_shadow_finland.py](file:///C:/Users/Anton/source/repos/Dominus/scripts/directional_alpha/deploy_directional_shadow_finland.py)
- Swapless Systemd User Service (`0` CRLF bytes): [polymarket-directional-alpha-shadow.service](file:///C:/Users/Anton/source/repos/Dominus/systemd/polymarket-directional-alpha-shadow.service)
- Live/Offline Verification CLI: [run_shadow_simulation_check.py](file:///C:/Users/Anton/source/repos/Dominus/scripts/directional_alpha/run_shadow_simulation_check.py)
- Empirical L2 Calibration Artifact (`n = 338` two-sided books): [microstructure_calibration.json](file:///C:/Users/Anton/source/repos/Dominus/data/directional_alpha/microstructure_calibration.json)
- Forward Shadow SQLite Journal: [shadow_research.sqlite3](file:///C:/Users/Anton/source/repos/Dominus/data/directional_alpha/shadow_research.sqlite3)
- Adversarial Unit Suite (`14/14` + `11/11` = `25/25` pass on `.venv` + LibreOffice Python): [test_directional_alpha_microstructure.py](file:///C:/Users/Anton/source/repos/Dominus/tests/test_directional_alpha_microstructure.py)

---

## 1. Executive Summary & Critical Microstructure Findings

Empirical inspection of `435` active Polymarket CLOB markets (`338` valid two-sided L2 order books + `95` empty/one-sided books), `15/15` Protocol V2 fee-schedule cross-endpoint parity checks, and fresh live HTTP keep-alive RTT probes from `kraken-finland` (`europe-north1-b`) and North America (`CA-ON` read-only) establishes five binding economic constraints that govern every directional strategy in this campaign:

1. **Universal Protocol V2 Dynamic Curved Fees (`89.05%` of Active Markets) & The `base_fee = 1000` Trap (`RT-03`):**
   - Polymarket is **no longer** a `0%`-fee exchange outside sub-hourly Crypto. Across `338` live two-sided L2 books sampled on `2026-11-12`, **`89.05%` carry `feesEnabled = True`** under Protocol V2 probability-curved schedules (`crypto_fees_v2` `r=0.07`, `sports_fees_v3` `r=0.05`, `economics_fees` `r=0.05`, `weather_fees` `r=0.05`, `culture_fees` `r=0.05`, `politics_fees` `r=0.04`, `finance_prices_fees` `r=0.04`, `tech_fees` `r=0.04`, `mentions_fees` `r=0.04`, `sports_fees_v2` `r=0.03`). Only **`10.95%`** of active books (concentrated in legacy Geopolitics at `88.9%` zero-fee and legacy Politics at `13.6%` zero-fee) remain `0%`-fee.
   - Crucially, `GET https://clob.polymarket.com/fee-rate?token_id=<id>` returns `{"base_fee": 1000}` for **every** V2 fee-enabled token regardless of whether its true curve rate is `0.03`, `0.04`, `0.05`, or `0.07` (`{"base_fee": 0}` only when `feesEnabled == False`). Naively dividing `base_fee / 10000` fabricates a flat `10%` fee, whereas assuming `0%` outside Crypto fabricates illusory directional alpha. Authoritative fee parameters come from `/clob-markets/<condition_id>["fd"]` and Gamma `feeSchedule`.
2. **Sub-Hourly `200 ms` Server-Side Taker Speedbump (`itode = true`) & Finland Latency Boundary:**
   - Fresh warm keep-alive probes from `kraken-finland` (`cf_colo=ARN` Stockholm $\to$ AWS `eu-west-2` London) measure **`56.48 ms` `p50`** (`76.24 ms` `p95`, `111.15 ms` `p99`) on `GET /time` and **`48.48 ms` `p50`** (`59.80 ms` `p95`) on `GET /book` (`2.1x–2.4x` faster than North America `YUL` at `118.79 ms` `/time`).
   - However, `/clob-markets/<condition_id>` exposes `"itode": true` (*intentional taker order delay*) on `5m`, `15m`, and `1h` crypto markets — adding a mandatory **`200 ms` exchange-side speedbump** to all marketable Taker orders (`252.21 ms` production Taker ACK `p50` vs `69.82 ms` Maker ACK `p50` in [LATENCY_BASELINE.md](file:///C:/Users/Anton/source/repos/Dominus/LATENCY_BASELINE.md)). Consequently, **Taker CEX-lead sniping from Finland is structurally dead (`-47 bps` to `-140 bps` net)**, whereas horizons `>= 60s` retain **`> 99.93%`** of gross edge (`LATENCY_INVARIANT`).
3. **Bimodal L2 Liquidity & Strict Prohibition of Midpoint Fill Fabrication (`RT-02`):**
   - `21.9%` (`95 / 433`) of active CLOB markets lack a valid two-sided book. Even among valid two-sided books (`n = 338`), median `L1` top-of-book ask depth is only **`$29.25`** (`$8.13` in `LOW <$5k` liquidity tier; `$5.45` in Crypto; `$5.59` in Weather) while `5c` cumulative depth medians **`$1,040.38`**.
   - At `p = 0.50` on a `politics_fees` (`r=0.04`) market, a `$25` Taker trade pays **`0.50c` half-spread + `1.00c` V2 fee + `~0.09c` stale/latency drift = `1.59c` (`318 bps` of outlay)** one way (`> 630 bps` if exited pre-resolution via Taker!). Any strategy with `< 2.0c` (`< 400 bps` at `p=0.50`) gross probability edge is negative EV for Takers.
4. **Passive Maker `0%`-Fee Trade-Off: Queue Priority & Glosten-Milgrom Adverse Selection:**
   - Passive `postOnly=True` Maker orders pay **`0.00%` fee**, turning negative-EV Taker signals into potentially viable entries — **but only after penalizing queue non-fills and toxic-flow adverse selection**. Resting bids fill disproportionately when informed order flow sweeps *through* the quote (`adverse_selection_prob_haircut` of `0.6c–3.5c` depending on horizon volatility, category toxicity, and queue depth). Maker fee rebates (`15%–25%` pool share) are conservatively defaulted to **`$0.00`** (`rebate_realization_haircut = 1.0`).
5. **Account-Scale Quantization & Infrastructure Hurdle (`$48.81` vs `$500` vs `$5,000+`):**
   - Polymarket enforces **`5.0` minimum shares** AND **`$1.00` minimum marketable notional**, while Dominus governance (`D-007` / `D-009`) enforces a **`<= 15%` reconciled-NAV single-event concentration cap**.
   - On Dominus's actual **`$48.81`** liquid `pUSD` cash (`$47.38–$48.81` reconciled floor while the `4` Nov 7 `KMIA` positions remain frozen under `D-001`), the `15%` event cap is **`$7.32`**, while `5.0` shares at `p = 0.85..0.95` costs **`$4.25..$4.75`**, leaving zero room for continuous Kelly granularity and requiring **`+168.4 bps/day`** portfolio-wide just to cover the `$0.822/day` VM burn.

---

## 2. Empirical Polymarket Microstructure & Protocol V2 Fee Calibration

All statistics below were measured directly from live Polymarket public endpoints (`GET /events`, `POST /books`, `GET /clob-markets/<cid>`, `GET /fee-rate`) on `2026-11-12T15:07:09Z` and persisted in [microstructure_calibration.json](file:///C:/Users/Anton/source/repos/Dominus/data/directional_alpha/microstructure_calibration.json).

### 2.1 Protocol V2 Dynamic Curved Fee Schedules (`15/15` Cross-Endpoint Parity)

For every V2 fee-enabled market (`exponent = 1.0`, `takerOnly = True`), the exact per-share Taker fee at execution price $p \in (0, 1)$ is:

$$\text{fee}_{\text{per\_share}}(p) = r \cdot \bigl(p(1 - p)\bigr)^{e}, \qquad \text{fee}_{\text{BUY, USD}}(\text{notional}, p) = \frac{\text{notional}}{p} \cdot r \cdot \bigl(p(1 - p)\bigr)^{e} \stackrel{e=1}{=} \text{notional} \cdot r \cdot (1 - p)$$

$$\text{fee}_{\text{SELL, USD}}(S, p) = S \cdot r \cdot \bigl(p(1 - p)\bigr)^{e}, \qquad \text{fee}_{\text{Maker, postOnly}} = 0.0$$

| V2 `feeType` Schedule | Curve Rate $r$ | Exp $e$ | Maker Fee | Pool Rebate Rate | Fee / Share @ $p=0.50$ | BUY Fee (`bps` of Outlay) @ $p=0.10 / 0.50 / 0.90$ | Extra Guardrails |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| `crypto_fees_v2` / `crypto_fees` | `0.07` | `1.0` | `0.00` | `20%` (`$0` assumed) | **`1.75c`** | `630 bps` / `350 bps` / `70 bps` | `itode=true` (`+200 ms` Taker delay on `5m/15m/1h`) |
| `sports_fees_v3` | `0.05` | `1.0` | `0.00` | `15%` (`$0` assumed) | **`1.25c`** | `450 bps` / `250 bps` / `50 bps` | Standard CLOB matching |
| `economics_fees` / `weather_fees` / `culture_fees` / `general_fees` | `0.05` | `1.0` | `0.00` | `25%` (`$0` assumed) | **`1.25c`** | `450 bps` / `250 bps` / `50 bps` | Standard CLOB matching |
| `politics_fees` / `finance_prices_fees` / `tech_fees` / `mentions_fees` | `0.04` | `1.0` | `0.00` | `25%` (`$0` assumed) | **`1.00c`** | `360 bps` / `200 bps` / `40 bps` | Standard CLOB matching |
| `sports_fees_v2` / `sports_fees_nfl_cfb_oct26` | `0.03` | `1.0` | `0.00` | `15%–25%` | **`0.75c`** | `270 bps` / `150 bps` / `30 bps` | Legacy sports contracts |
| `zero_fee` / `zero_fees` (`feesEnabled=false`) | `0.00` | `1.0` | `0.00` | `0%` | **`0.00c`** | `0 bps` / `0 bps` / `0 bps` | `88.9%` of Geopolitics, `13.6%` of Politics |

> [!IMPORTANT]
> **Asymmetry in Return-on-Outlay Fee Basis Points:** While $\text{fee}_{\text{per\_share}}(p) = r p(1-p)$ is symmetric in cents per share around $p = 0.50$ (`0.36c/sh` at both $p=0.10$ and $p=0.90$ for $r=0.04$), as a fraction of **cash outlay** ($\text{fee} / (S \cdot p) = r(1 - p)$), buying a `10c` longshot YES ticket pays **`9x` higher percentage fee (`360–630 bps` of capital)** than buying the complementary `90c` favorite NO ticket (`40–70 bps` of capital)! This heavily reinforces Structural Favorite / `NO`-side carry over longshot `YES` Taker buying.

### 2.2 Empirical L2 Spread, Depth & All-In Taker Cost by Category (`n = 338`)

*Note: "Med All-In Cost Over Mid (`c/sh`)" measures exact L2 VWAP sweep over midpoint **plus** market-specific Protocol V2 curved Taker fee per share.*

| Category | Two-Sided Books ($n$) | `feesEnabled` Share | `negRisk` Share | `0.001` Tick Share | Med Spread (`p50` / `p90`) | Med `L1` Ask USD | Med `5c` Ask Depth USD | Med All-In Cost Over Mid (`$10` / `$100` / `$500` / `$5,000`) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Sports** | `55` | `100.0%` | `36.4%` | `20.0%` | `1.00c` / `2.60c` | `$1,134.39` | `$24,670.66` | `1.49c` / `1.53c` / `1.67c` / `2.58c` |
| **Crypto** | `48` | `100.0%` | `6.3%` | `81.3%` | `0.70c` / `1.86c` | `$5.45` | `$498.62` | `0.64c` / `1.00c` / `2.06c` / `11.55c` |
| **Politics** | `44` | `86.4%` | `81.8%` | `79.6%` | `0.10c` / `1.21c` | `$76.78` | `$4,920.84` | `0.49c` / `0.60c` / `1.05c` / `1.89c` |
| **Economics / Macro** | `42` | `100.0%` | `92.9%` | `81.0%` | `0.35c` / `6.92c` | `$22.02` | `$239.31` | `1.18c` / `2.92c` / `7.09c` / `30.26c` |
| **Culture** | `39` | `100.0%` | `69.2%` | `74.4%` | `1.10c` / `3.92c` | `$9.45` | `$139.55` | `1.28c` / `2.41c` / `7.77c` / `38.34c` (`28%` unfillable) |
| **Finance** | `38` | `100.0%` | `34.2%` | `68.4%` | `1.90c` / `5.51c` | `$9.70` | `$517.62` | `1.58c` / `2.22c` / `6.55c` / `20.34c` |
| **Tech / AI** | `32` | `100.0%` | `28.1%` | `50.0%` | `1.55c` / `4.54c` | `$34.49` | `$554.29` | `1.13c` / `1.43c` / `3.24c` / `14.66c` (`41%` unfillable) |
| **Geopolitics** | `27` | **`11.1%`** | `18.5%` | `51.9%` | `1.00c` / `2.00c` | `$42.60` | `$2,955.11` | **`0.50c` / `0.50c` / `1.28c` / `4.41c`** |
| **Weather** | `9` | `66.7%` | `44.4%` | `44.4%` | `1.00c` / `2.02c` | `$5.59` | `$263.48` | `1.44c` / `1.49c` / `7.61c` / `14.74c` |
| **ALL BOOKS** | **`338`** | **`89.05%`** | **`46.75%`** | **`62.13%`** | **`1.00c` / `3.43c`** | **`$29.25`** | **`$1,040.38`** | **`1.05c` / `1.46c` / `2.06c` / `9.04c`** |

### 2.3 Empirical Liquidity-Tier & Price-Zone Slippage Curves

| Stratification Bucket | Books ($n$) | Med Spread (`p50` / `p75` / `p90`) | Med `L1` Ask USD | Med `5c` Depth USD | Fillable @ `$500` / `$5,000` | Med All-In Cost Over Mid (`$10` / `$50` / `$500` / `$5,000`) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **`LOW` (`< $5k` Gamma Liq)** | `65` | `2.00c` / `4.00c` / `9.00c` | `$8.13` | `$127.28` | `92.3%` / `58.5%` | `2.24c` / `3.94c` / `16.76c` / `55.93c` |
| **`MEDIUM` (`$5k–$50k`)** | `134` | `1.00c` / `2.00c` / `3.00c` | `$13.22` | `$474.38` | `99.3%` / `94.8%` | `1.10c` / `1.40c` / `3.76c` / `23.15c` |
| **`HIGH` (`$50k–$250k`)** | `91` | `0.30c` / `1.00c` / `1.40c` | `$88.49` | `$2,926.57` | `98.9%` / `98.9%` | `0.44c` / `0.51c` / `1.33c` / `3.29c` |
| **`ULTRA` (`>= $250k`)** | `48` | `0.25c` / `1.00c` / `1.00c` | `$1,159.97` | `$36,450.36` | `100.0%` / `100.0%` | `0.54c` / `0.55c` / `0.63c` / `1.25c` |
| **Zone `TAIL_LOW` (`p < 0.15`)** | `185` | `0.40c` / `1.00c` / `2.12c` | `$8.13` | `$393.18` | `100.0%` / `94.1%` | `0.57c` / `0.96c` / `2.78c` / `16.45c` |
| **Zone `MID` (`0.15 <= p <= 0.85`)** | `117` | `1.00c` / `3.00c` / `7.40c` | `$131.75` | `$2,567.14` | `100.0%` / `90.6%` | `1.73c` / `1.74c` / `2.22c` / `5.82c` |
| **Zone `TAIL_HIGH` (`p > 0.85`)** | `36` | `1.00c` / `1.93c` / `2.45c` | `$162.44` | `$12,686.06` | `80.6%` / `63.9%` | `0.67c` / `0.69c` / `0.81c` / `1.14c` |

---

## 3. Live Latency Profile (`kraken-finland` vs North America) & Materiality Matrix

### 3.1 Fresh `2026-11-12` Live Keep-Alive RTT Probes vs Production Order ACKs

A single lightweight (`21.63 MiB` peak RSS) read-only TLSv1.3 HTTP keep-alive probe (`n = 25` warm requests per endpoint after cold handshake) was executed on `kraken-finland` (`europe-north1-b` Finland) and compared against `windows-local` (`CA-ON` read-only) and the `9,571` live production order ACKs recorded in [LATENCY_BASELINE.md](file:///C:/Users/Anton/source/repos/Dominus/LATENCY_BASELINE.md):

| Vantage Point & Endpoint | Cloudflare Edge | Cold TLS+HTTP (`ms`) | Warm `min` (`ms`) | Warm `p50` (`ms`) | Warm `p95` (`ms`) | Warm `p99` (`ms`) | Operational Role & Notes |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **`kraken-finland` $\to$ `clob.polymarket.com/time`** | `ARN` (Stockholm) | `84.33` | `50.45` | **`56.48`** | `76.24` | `111.15` | Pure wire + CF + `eu-west-2` CLOB RTT |
| **`kraken-finland` $\to$ `clob.polymarket.com/book`** | `ARN` (Stockholm) | `70.73` | `42.97` | **`48.48`** | `59.80` | `78.02` | Full `2.9 KB` L2 JSON snapshot fetch |
| **`kraken-finland` $\to$ `gamma-api.polymarket.com`** | `ARN` (Stockholm) | `138.07` | `47.32` | **`48.20`** | `49.90` | `49.99` | Metadata / resolution status polling |
| **`kraken-finland` Prod `POST /order` Maker ACK (`n=9,292`)** | `ARN` $\to$ `LHR` | — | — | **`69.82`** | `165.73` | `970.07` | `postOnly=True` EIP-712 (`0.42 ms` sign) + match |
| **`kraken-finland` Prod `POST /order` Taker ACK (`n=279`)** | `ARN` $\to$ `LHR` | — | — | **`252.21`** | `700.03` | `1958.71` | Includes mandatory **`200 ms` `itode` speedbump** |
| **`windows-local` (`CA-ON`) $\to$ `clob.polymarket.com/time`** | `YUL` (Montreal) | `165.71` | `111.84` | **`118.79`** | `159.65` | `261.39` | Transatlantic hop to `eu-west-2`; **read-only (`CA-ON`)** |
| **`windows-local` (`CA-ON`) $\to$ `clob.polymarket.com/book`** | `YUL` (Montreal) | `160.20` | `106.94` | **`117.46`** | `160.27` | `334.20` | `2.42x` slower than `kraken-finland` |
| **`windows-local` (`CA-ON`) $\to$ `gamma-api.polymarket.com`** | `YUL` (Montreal) | `67.72` | `16.05` | **`18.60`** | `40.75` | `46.06` | Edge-cached CDN metadata |

### 3.2 Quantitative Latency Decay Matrix (`quantify_latency_edge_decay`)

Modeling exponential alpha decay $E_{\text{rem}}(\tau) = E_0 \cdot 2^{-\tau / T_{1/2}} - C_{\text{exec}}$ across signal half-lives $T_{1/2}$ proves exactly where `kraken-finland`'s `56.48 ms` RTT (and `256.48 ms` with `itode`) matters vs where it is completely irrelevant:

| Signal Archetype | Signal Half-Life $T_{1/2}$ | Gross Edge $E_0$ | Friction $C_{\text{exec}}$ | `itode` `200ms`? | London `12ms` Net (`bps`) | Finland `p50` Edge Retained (`%`) | Finland `p50` Net (`bps`) | Materiality Classification |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **Sub-Second CEX-Lead Taker Snipe (`BTC 5m/15m`)** | `0.15 s` (`150 ms`) | `220 bps` | `135 bps` | **Yes (`256ms`)** | `-42.1 bps` | **`30.56%`** | **`-67.8 bps`** | **`CRITICAL_LATENCY_SENSITIVE` (DEAD)** |
| **Fast Intraday Headline / Score Taker Snipe** | `1.00 s` | `250 bps` | `150 bps` | No (`56.5ms`) | `+97.9 bps` | `96.16%` | `+90.4 bps` (`p99`: `+81.2`) | **`MODERATE_INTRADAY` (`-7.5 bps` vs LHR)** |
| **Short-Horizon L2 OBI Passive Maker Quote** | `30.0 s` | `180 bps` | `75 bps` (AS) | No (`56.5ms`) | `+104.9 bps` | **`99.87%`** | **`+104.8 bps`** | **`LATENCY_INVARIANT` (`-0.18 bps` decay)** |
| **NWS / METAR / Macro Release Repricing (`15m`–`2h`)** | `900 s` (`15m`) | `320 bps` | `140 bps` | No (`56.5ms`) | `+180.0 bps` | **`99.996%`** | **`+180.0 bps`** | **`LATENCY_INVARIANT` (`0.00 bps` decay)** |
| **Multi-Day Calibration / Favorite-NO Carry / Structural** | `86,400 s` (`24h`) | `380 bps` | `65 bps` | No (`56.5ms`) | `+315.0 bps` | **`99.9999%`** | **`+315.0 bps`** | **`LATENCY_INVARIANT` (`0.00 bps` decay)** |

---

## 4. Execution Simulation Equations & Account-Scale Economics

### 4.1 Deterministic Simulation Models in [execution_microstructure.py](file:///C:/Users/Anton/source/repos/Dominus/src/directional_alpha/execution_microstructure.py)

1. **Exact Observed L2 Sweep (`simulate_taker_fill`):**
   - Validates monotonic two-sided levels (`0 < p < 1`, non-crossed `best_ask > best_bid`), enforces `5.0`-share and `$1.00` CLOB minimums, walks level-by-level to compute `vwap_px` and `worst_px`, adds latency/speedbump quote-fade slippage (`latency_ms + 200ms * itode`), and charges exact per-leg curved V2 fees.
   - Companion helper `derive_complement_l2_book(yes_book)` maps single-collateral binary `YES` L2 levels to exact `NO` L2 levels (`ask_NO = 1 - bid_YES`, `bid_NO = 1 - ask_YES`).
2. **Historical `/prices-history` Estimator (`estimate_historical_taker_execution` — Zero Midpoint Fabrication):**
   - Enforces `stress_cost_multiplier >= 0.25` (default `1.0x`, stress-tested at `2.0x` and `3.0x`) so midpoint fills are **mathematically impossible**:
     $$p_{\text{exec, BUY}} = p_{\text{mid}} + m_{\text{stress}}\Bigl(\underbrace{\max\bigl(0.5\,\Delta_{\text{tick}},\,\tfrac{1}{2}\widehat{S}_{c,\ell}(p)\bigr)}_{\text{Half-Spread}} + \underbrace{0.026\,\phi_{5c} + 0.018\,\phi_{5c}^{1.35}}_{\text{Concave 5c Depth Impact}} + \underbrace{\delta_{\text{stale+lat}}(\ell, \tau)}_{\text{Print Bias + Latency}}\Bigr)$$
     where $\phi_{5c} = \max(0, \text{notional} - \widehat{D}_{\text{L1}}) / \widehat{D}_{5c}$ uses the geometric mean of category and liquidity-tier empirical depths, and clips exceeding $3.5 \times \widehat{D}_{5c}$ fail closed with `EXCEEDS_CALIBRATED_BOOK_CAPACITY`.
3. **Passive Maker Queue & Toxic-Flow Adverse Selection (`simulate_maker_order`):**
   - Rejects crossing orders (`crosses_book_rejected = True` when `BUY limit_price >= best_ask` or `SELL limit_price <= best_bid`).
   - Assigns `queue_ahead_shares = 0` only when strictly improving inside a `>= 2`-tick spread; joining the touch sits behind full observed/calibrated `L1` queue depth.
   - On historical trajectories (`future_price_path`), requires price to trade **strictly through** `limit_price` by `>= 1` tick for full queue clearance (touch-only receives at most partial pro-rata fill), and applies Glosten-Milgrom conditional adverse selection:
     $$\Delta p_{\text{AS}} = \max\!\Bigl(\tfrac{1}{2}\beta_{\text{tox}}\sigma_h\bigl(1 + 0.18\ln(1 + Q_{\text{ahead}}/Q_{\text{order}})\bigr),\;\max(0,\,p_{\text{limit}} - p_{\text{terminal}})\Bigr)$$
4. **Continuous Settlement & Pre-Resolution Exit (`simulate_round_trip_trade`):**
   - Supports `SETTLEMENT` with continuous `settlement_payout_per_share` (`1.00` win, `0.00` loss, `0.50` `50-50` voided markets per `RT-14`, `0.00` unresolved UMA `disputed` per `RT-04`, `$0.00` gas via Relayer V2) as well as `TAKER_EXIT` and `MAKER_EXIT`.

### 4.2 Account-Scale Execution Economics (`$48.81` vs `$500` vs `$5,000+`)

| Account Tier | Reconciled Liquid NAV | `15%` Single-Event Cap (`D-007`) | Min CLOB Lot (`p=0.50` / `p=0.90`) | Max Diversified Slots | `$0.822/day` VM Burn Hurdle | Key Microstructure & Sizing Bottleneck |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| **Tier 1 — Dominus Actual Liquid Cash** | **`$48.81`** (`$47.38` Nov 11 baseline) | **`$7.32`** | `$2.50` / **`$4.50`** | `6–10` | **`+168.4 bps/day`** (`+61.5%` APR!) | Severe `5`-share quantization distortion (`$4.50` min lot = `61.5%` of event cap at `p=0.90`); directional lockup competes directly against high-velocity `DOMINUS RISKLESS` arbitrage (`D-008`). |
| **Tier 2 — Seed Target** | **`$500.00`** | **`$75.00`** | `$2.50` / `$4.50` | `15–25` | **`+16.4 bps/day`** (`+6.0%` APR) | Sweet spot forPolymarket CLOB: `$15–$50` clips sit near `L1`/`5c` sweet spot (`< 0.25c` depth impact on `HIGH`/`ULTRA` tiers) with negligible lot distortion (`< 2%`). |
| **Tier 3 — Scalable Capital** | **`$5,000.00+`** | **`$750.00`** | `$2.50` / `$4.50` | `20–40` | **`+1.64 bps/day`** (`+0.6%` APR) | **L2 Depth Ceiling:** `$500–$1,000` Taker clips suffer `6.5c–16.8c` slippage in `LOW`/`Culture`/`Economics`/`Weather` books; MUST restrict to `HIGH`/`ULTRA` tiers (`Politics`, `Sports`, `Geopolitics`) or slice via passive `MAKER_POST_ONLY` TWAP. |

---

## 5. Forward Shadow Research Architecture (`shadow_runner.py`)

### 5.1 System Architecture & Hard Isolation Boundaries

[shadow_runner.py](file:///C:/Users/Anton/source/repos/Dominus/src/directional_alpha/shadow_runner.py) implements a deterministic, zero-credential forward paper-evaluation engine completely decoupled from `DOMINUS RISKLESS` (`polymarket-harvester.service`) and PAA OS:

```mermaid
flowchart LR
    subgraph PublicReadOnly["Public Read-Only Ingestion (Zero Auth)"]
        G["gamma-api.polymarket.com\nGET /events (slimmed <220B/mkt)"]
        C["clob.polymarket.com\nPOST /books (40-tok batch, top-12 levels)"]
    end

    subgraph Firewall["Hard Isolation Firewall"]
        FW["assert_public_readonly_request()\nBlocks /order, /cancel, /auth, non-HTTPS\nExcludes Frozen KMIA 6707503 & 6707502"]
    end

    subgraph Engine["ForwardShadowRunner (<60 MiB Swapless-Safe)"]
        S1["1. L2 Snapshot & 1-Cycle Markout Tracker"]
        S2["2. Maker FIFO Queue (35% Shrink Credit) & Cross Fill"]
        S3["3. Executable-Bid Marking, 50-50 Void & UMA $0 Floor"]
        S4["4. Strategy Signal Routing (5-sh Lot + 15% Undisputed NAV Cap)"]
    end

    subgraph Journal["Isolated SQLite WAL Journal"]
        DB[("data/directional_alpha/\nshadow_research.sqlite3\n(6 Normalized Tables)")]
    end

    G --> FW
    C --> FW
    FW --> S1 --> S2 --> S3 --> S4 --> DB
```

**Five Non-Overridable Safety Invariants Verified in Code & Unit Tests:**
1. **Network & Endpoint Firewall (`assert_public_readonly_request`):** Allows *only* `HTTPS` `GET` requests to `gamma-api.polymarket.com` and `clob.polymarket.com` plus read-only batch `POST https://clob.polymarket.com/books`. Any attempt to call `/order`, `/orders`, `/cancel`, `/auth/`, `/balance-allowance`, `/submit`, or non-Polymarket hosts immediately raises `ShadowIsolationViolationError`.
2. **Zero Credential Inheritance (`_is_sensitive_env_key` & `trust_env=False`):** Never loads `.env`, ignores proxy/auth env vars (`trust_env=False`), and passes `PermissionGate.inspect_candidate_diff == (True, [])` (`RT-10` verified).
3. **Filesystem & `KMIA` Non-Interference (`assert_safe_shadow_db_path`, `D-001`):** Rejects any database path inside `data/polymarket/`, `data/cross_venue_shadow/`, or `data/alpha124/`, and hard-excludes disputed `KMIA` market IDs `6707503` and `6707502` (`FROZEN_KMIA_MARKET_IDS`).
4. **Swapless Host Memory Protection (`D-010`, `< 60 MiB` RSS Budget):** Caps tracked markets (`<= 120`), trims L2 books to top `12` levels per side, strips multi-KB Gamma `description` blobs on ingest (preventing the `F-01` `2.65 GiB` bloat failure mode), bounds `aiohttp.TCPConnector(limit=10)`, and invokes `gc.collect()` + `libc.malloc_trim(0)` every cycle.
5. **Reconciled NAV & Executable-Bid Accounting (`D-009`, `RT-04`, `RT-08`, `RT-14`):**
   - `mark_to_bid_nav_usd`: Values open positions by sweeping `shares` into live L2 bids via `simulate_taker_fill(..., side="SELL")` **net of V2 exit taker fees** (never midpoint!).
   - `guaranteed_floor_nav_usd`: Assigns **`$0.00`** floor value to all unhedged directional positions and UMA `disputed` locks (`guaranteed_floor_nav_usd == virtual_cash_usd + locked_resting_maker_cash`).
   - `15%` single-event concentration sizing (`nav_ref`) values `DISPUTED_HAIRCUITED` positions at **`$0.00`** while still counting their frozen cost basis against that event's exposure cap (`D-009`).
   - Closed `50-50` voided contracts (`outcomePrices == [0.5, 0.5]`) settle automatically at **`$0.50`/share** (`SETTLED_VOID_50_50`).

### 5.2 Normalized SQLite WAL Journal Schema (`shadow_research.sqlite3`)

| SQLite Table | Primary Key | Purpose & Key Audited Columns |
| :--- | :--- | :--- |
| `shadow_runs` | `run_id` | Run lifecycle metadata, `starting_virtual_bankroll_usd`, `peak_rss_mib`, `isolation_verified`, `config_json`. |
| `shadow_book_observations` | `obs_id` | Cycle-by-cycle live L2 metrics (`best_bid`, `best_ask`, `mid_px`, `spread_px`, `l1_bid_usd`, `l1_ask_usd`, `bid_5c_usd`, `ask_5c_usd`, `obi_5c`, `fee_rate`, `tick_size`, `http_rtt_ms`). |
| `shadow_orders` | `shadow_order_id` | Every candidate Taker & `MAKER_POST_ONLY` order, `queue_ahead_shares_initial`, `queue_ahead_shares_remaining`, `adverse_selection_haircut_prob`, `model_p_yes_true`, `status` (`FILLED`, `RESTING`, `PARTIALLY_FILLED`, `EXPIRED_CANCELLED`, `REJECTED`). |
| `shadow_fills` | `fill_id` | Exact execution fills decomposing `fee_usd`, `half_spread_cost_usd`, `depth_impact_cost_usd`, `latency_drift_cost_usd`, `mid_px_at_fill`, `post_fill_markout_1cycle_px`, and `fill_mechanism` (`TAKER_L2_SWEEP`, `MAKER_CROSSED_BY_ASK`, `MAKER_QUEUE_DEPLETED`). |
| `shadow_positions` | `position_id` | Position lifecycle tracking `entry_vwap_px`, `entry_cost_with_fees_usd`, `latest_executable_bid_px`, `unrealized_mtb_pnl_usd`, `uma_resolution_status`, `status` (`OPEN`, `DISPUTED_HAIRCUITED`, `CLOSED_EXIT`, `SETTLED_WIN`, `SETTLED_LOSS`, `SETTLED_VOID_50_50`), and `realized_net_pnl_usd`. |
| `shadow_cycle_metrics` | `(run_id, cycle_idx)` | Portfolio NAV time series (`virtual_cash_usd`, `mark_to_bid_nav_usd`, `guaranteed_floor_nav_usd`, `realized_net_pnl_usd`, `unrealized_mtb_pnl_usd`, `rss_mib`, `cycle_wall_ms`). |

### 5.3 Live End-to-End Dry-Run Verification (`SHDW_20261112_152419_140b7dbc`)

Executed via [run_shadow_simulation_check.py](file:///C:/Users/Anton/source/repos/Dominus/scripts/directional_alpha/run_shadow_simulation_check.py) against live Polymarket Gamma + CLOB L2 endpoints (`4` cycles, `48` active markets across Politics, Economics, Sports, Crypto, Geopolitics, and Weather, `$500.00` virtual bankroll):

- **SQLite Integrity & Row Counts:** `PRAGMA integrity_check == "ok"`, `156` two-sided L2 book observations (`39` valid two-sided books/cycle out of `48` active markets = `81.25%`, matching our `338/433 = 78.1%` calibration), `10` shadow orders (`2 FILLED` Taker sweeps, `4 EXPIRED_CANCELLED` Maker orders after 2-cycle TTL with `$60.00` virtual cash cleanly refunded, `4 RESTING` Maker orders), `2` fills, `2` open positions.
- **Exact Portfolio Reconciliation:**
  - Free virtual cash `$416.1087` + locked resting Maker cash `$59.9896` = **`$476.0983` `guaranteed_floor_nav_usd`** (`$0.00` floor assigned to the `2` unhedged directional positions costing `$23.9017`).
  - `mark_to_bid_nav_usd` = **`$499.7074`** (`-$0.29247` immediate unrealized mark-to-executable-bid PnL reflecting real bid-ask spread + exit-fee mark on entry).
- **Memory & CPU Footprint:** Peak RSS **`54.18 MiB`** on `.venv` (`35.32 MiB` on stdlib LibreOffice Python `--offline`), strictly within `< 60.0 MiB` swapless RAM budget, with **`9.54–12.50 ms`** SQLite/simulation wall time per cycle.

---

## 6. Mandatory Shadow-to-Canary Promotion Criteria & Governance (`D-002`, `D-005`, `D-011`)

No directional strategy evaluated in this campaign may be promoted from read-only shadow (`shadow_runner.py`) to a live micro-canary unless **all 10 gates below** pass simultaneously and receive explicit human-owner authorization:

| Gate # | Gate Domain | Mandatory Quantitative / Operational Threshold | Governing Rule |
| :---: | :--- | :--- | :--- |
| **G-01** | **Historical OOS Statistical Survival** | Positive net PnL on untouched `25%` chronological holdout (`t > 2026-11-07T12:00:48Z`), `CPCV(6,2)` `PBO <= 0.20`, `PF >= 1.45`, `CI95_lo > 0`, `DSR` surviving full swarm trial count `M`, and surviving `2.0x` cost stress. | `D-005`, `RT-11` |
| **G-02** | **Uncontaminated Forward Shadow Horizon** | `>= 14` continuous calendar days (`>= 336.0 hours`) of zero-intervention forward read-only shadow execution in `shadow_research.sqlite3` with `0` retrospective code/threshold edits (`N=1` tuning strictly prohibited). | `D-004`, `D-005` |
| **G-03** | **Minimum Independent Sample Size** | `N >= 50` completed shadow trades spanning `>= 30` distinct `event_id` correlation clusters (with no single cluster contributing `> 25%` of cumulative net PnL). | `D-005`, `RT-07` |
| **G-04** | **Post-Friction Shadow Profitability** | Cumulative `realized_net_pnl_usd + unrealized_mtb_pnl_usd > $0.00` after exact Protocol V2 curved fees, `$0.00` Maker rebate credit, `35%`-shrinkage queue priority, and executable-bid marking, **and** net profit per dollar-day exceeds `DOMINUS RISKLESS` opportunity cost (`>= +35 bps/day`). | `D-008`, `D-009` |
| **G-05** | **Out-of-Sample Probabilistic Skill** | Strictly positive Brier Skill Score (`BSS > 0.015`) and Log-Loss improvement (`Delta LogLoss > 0`) relative to contemporary executable CLOB midpoint, with Expected Calibration Error `ECE <= 0.05` (including `0.50` void & `0.00` disputed outcomes). | `RT-04`, `RT-14` |
| **G-06** | **Adverse-Selection & Tail-Risk Bounds** | For Maker strategies: mean 1-cycle post-fill markout `> -0.8c/share` and realized fill rate within `[15%, 85%]`. Portfolio shadow Max Drawdown `<= 8.0%` of virtual bankroll and `95%` CVaR within fractional-Kelly budget (`<= 0.25x` empirical Kelly). | `RT-02`, `D-007` |
| **G-07** | **Account Capital Milestone Floor** | Reconciled **undisputed** Dominus wallet NAV **`>= $150.00`** (`M3.2` milestone in `AGENTS.md` §6; never activate unhedged directional orders at `$48.81` seed cash where `5`-share lots consume `>60%` of the `$7.32` event cap). | `AGENTS.md` §6 |
| **G-08** | **Swapless Host & Runtime Isolation** | Peak shadow RSS `< 60.0 MiB` (`MemorySwapMax=0B` safe), `0` `ShadowIsolationViolationError` incidents, `0` touches of `KMIA` (`6707503`, `6707502`), and `PermissionGate.inspect_candidate_diff == (True, [])`. | `D-001`, `D-010`, `RT-10` |
| **G-09** | **Independent Adversarial Red-Team Sign-Off** | Separate read-only `@red-team` / `@adv-auditor` reproduction of shadow SQLite journal, math, and WFO artifacts returning `VERIFIED` (`Session C` separation of duties). | `AGENTS.md` §2.1 |
| **G-10** | **Jurisdiction & Explicit Human Owner Approval** | Compliant non-restricted execution routing (`CA-ON` / `US` / `UK` geoblock strictly respected; zero VPN/proxy spoofing) **plus** explicit human-owner signed JSON approval (`scope: "NEW_LIVE_TRADING_ACTIVATION"`) in `data/polymarket/paa/approvals/` while `proposal_only_live_promotion = true` (`NAV < $5,000`). | `D-002`, `D-006` |

---

## 7. Live `kraken-finland` Continuous Shadow Service Deployment (`Phase 2`)

On `2026-11-12T18:29:59Z`, the continuous 7-sleeve forward shadow daemon (`DAEMON_FINLAND_DIRECTIONAL_V1`) was deployed to `kraken-finland` (`/home/skybullet1987/quant_pipeline`) via [deploy_directional_shadow_finland.py](file:///C:/Users/Anton/source/repos/Dominus/scripts/directional_alpha/deploy_directional_shadow_finland.py) (`0` overlap with the `226` production `DEPLOY_MANIFEST` files and `16` `protected_files`, `0` CRLF bytes) and activated under user-scope systemd (`~/.config/systemd/user/polymarket-directional-alpha-shadow.service`).

### 7.1 Swapless Cgroup Fence & Kernel Filesystem Isolation (`D-010`)

Configured in [polymarket-directional-alpha-shadow.service](file:///C:/Users/Anton/source/repos/Dominus/systemd/polymarket-directional-alpha-shadow.service) so live `DOMINUS RISKLESS` (`polymarket-live-harvester.service`) suffers `0.00 ms` CPU/RAM contention and zero OOM risk on the swapless `3,907 MiB` VM:

| Hardening Control | Configured Directive | Live Verified `systemctl --user show` Value | Safety Guarantee |
| :--- | :--- | :--- | :--- |
| **Swapless RAM Ceiling** | `MemoryHigh=110M` / `MemoryMax=140M` / `MemorySwapMax=0` | **`MemoryCurrent=40.84 MiB`** (`MemoryPeak=72.03 MiB`, `Swap=0 B`) | Hard cgroup throttle at `110 MiB`, hard cap at `140 MiB`, `0` swap usage. |
| **OOM & CPU Priority** | `OOMScoreAdjust=600`, `Nice=10`, `CPUWeight=40`, `MALLOC_ARENA_MAX=2` | `ActiveState=active (running)`, `MainPID=479346`, `NRestarts=0` | Kernel sacrifices shadow daemon long before production harvester (`MainPID=424220`). |
| **Zero Credentials** | `Environment=PAA_SIGNING_DISABLED=1` (`0` `EnvironmentFile` entries) | `signing_disabled_env="1"`, `trust_env=False` | Zero `.env` loading; zero wallet/API credentials in process environment. |
| **Kernel FS Sandbox** | `ProtectSystem=strict`, `ProtectHome=read-only`, `PrivateTmp=true`, `NoNewPrivileges=true` | `ReadWritePaths=/home/skybullet1987/quant_pipeline/data/directional_alpha` | Read-only mount across all production code, `.env`, and `data/polymarket/*`. |
| **Production Non-Interference** | `0 / 226` `DEPLOY_MANIFEST` files touched | `polymarket-live-harvester.service`: `MainPID=424220` before & after (`NRestarts=0`) | `4/4` disputed `KMIA` (`6707502`, `6707503`) & live harvester `100%` untouched (`998.08 MiB` host RAM free). |

### 7.2 Locked 7-Sleeve Live Telemetry (`DAEMON_FINLAND_DIRECTIONAL_V1`, Cycles `0..2`)

Executed via [run_directional_shadow_daemon.py](file:///C:/Users/Anton/source/repos/Dominus/scripts/directional_alpha/run_directional_shadow_daemon.py) (`--bankroll-usd 500 --interval-sec 60 --max-markets 96`) integrating [live_shadow_signals.py](file:///C:/Users/Anton/source/repos/Dominus/src/directional_alpha/live_shadow_signals.py):
- **Cold-Start `/prices-history` Bootstrap:** Seeded **`85 / 96`** active markets (`5,110` historical observations) in **`1,389.56 ms`** (`estimated_suite_buffer_kib = 600.23 KiB`, `5,163` total buffered observations across `28` tracked events at Cycle `2`), enabling immediate `4h` shock/spike evaluation on Cycle `0` without waiting `4` hours.
- **Live L2 Polling & Wall-Clock Footprint:** `75 / 96` (`78.1%`) valid two-sided L2 order books per cycle (`3` batch `POST /books` chunks of `<=40` tokens in `113.53–120.29 ms` per chunk; `68.52 ms` SQLite + 7-sleeve evaluation wall time; `58.78 MiB` Python RSS / `40.84 MiB` post-trim cgroup `MemoryCurrent`).
- **Live Three-NAV `D-009` Reconciliation (`Cycle 2`, `2026-11-12T18:32:01Z`):**
  1. `1_guaranteed_floor_nav_usd`: **`$366.6630`** (`$358.7630` free virtual cash + `$7.9000` locked Maker cash + `$0.00` worst-case floor on `10` unhedged directional positions).
  2. `2_mark_to_bid_liquidation_nav_usd`: **`$498.1687`** (`-$1.83126` immediate unrealized PnL marking all `10` open positions to executable L2 bids net of V2 exit taker fees).
  3. `3_book_cost_equity_nav_usd`: **`$500.0000`** (`$366.6630` cash + `$133.3370` entry cost basis).

| Priority | Locked Roadmap Sleeve ID (`M_internal = 1`) | Mkts Eval (`3` Cyc) | Signals | Orders (`Filled` / `Resting`) | Entry Fees Paid | Outlay (`USD`) | Immediate Executable-Bid MTB PnL | Live Microstructure Observation |
| :---: | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| `1` | `P3_LIQUIDITY_SHOCK_SNAPBACK__HOLD` | `225` | `0` | `0` | `$0.00000` | `$0.00` | `$0.00000` | Armed via `85`-market `/prices-history` ring buffer; awaiting live shock dislocation. |
| `2` | `P1_SHORT_OVERREACTION_REVERSION__HOLD` | `225` | `0` | `0` | `$0.00000` | `$0.00` | `$0.00000` | Armed (`66` thin/wide books vetoed by `$5k` volume + two-sided L2 depth guard). |
| `3` | `HYP_012R_ZERO_PARAM_UP_SPIKE_FADE__HOLD` | `225` | `0` | `0` | `$0.00000` | `$0.00` | `$0.00000` | Armed (`dp_4h > +0.12` continuous shrinkage standing by). |
| `4` | `HYP_007R_AUGMENTED_CONTENDER_NO__HOLD` | `225` | **`8`** | **`8` (`8` / `0`)** | **`$0.72132`** | **`$126.73`** | **`-$1.77422`** | Active on `>=5`-leg `negRiskAugmented` slates (`0` `"Other"` legs); exact V2 curved fees charged. |
| `5` | `HYP_023_WEATHER_HORIZON_ROUNDING__HOLD` | `225` | `0` | `0` | `$0.00000` | `$0.00` | `$0.00000` | `KMIA` (`6707502`, `6707503`) locked (`D-001`); note top-vol Gamma `weather` tag returned macro climate markets (`weather_stations_forecast_cached=0`, daily airport slug query queued for Stage-1 follow-up). |
| `6` | `HYP_018_SEMANTIC_POLARITY_AWARE__HOLD` | `225` | `0` | `0` | `$0.00000` | `$0.00` | `$0.00000` | Armed for negated status-quo `BUY YES` in `[0.88, 0.95]`. |
| `7` | `ZERO_FEE_LIVE_L2_OBI_SNAPBACK__PRE_EXIT` | `225` | **`6`** | **`5` (`2` / `3`)** | **`$0.00000`** | **`$6.60`** | **`-$0.05704`** | Strictly `0%`-fee Geopolitics/Politics/Macro (`175` fee-bearing/other books rejected); `3` `MAKER_POST_ONLY` orders resting (`queue_ahead=143.0` sh joining touch on `4338135` vs `0.0` sh improving inside spread on `4906129` & `6831497`). |

### 7.3 Operator CLI Reference (`kraken-finland`)

```powershell
# 1. Read-only remote status, Three-NAV D-009 metrics, per-sleeve counters & harvester health check:
& "C:\Users\Anton\source\repos\Dominus\.venv\Scripts\python.exe" scripts/directional_alpha/deploy_directional_shadow_finland.py --status

# 2. Local isolation, 0-CRLF, 226-manifest non-overlap & PermissionGate pre-flight check:
& "C:\Users\Anton\source\repos\Dominus\.venv\Scripts\python.exe" scripts/directional_alpha/deploy_directional_shadow_finland.py --check

# 3. Idempotent deploy + 2-cycle live verification (human operator invocation):
& "C:\Users\Anton\source\repos\Dominus\.venv\Scripts\python.exe" scripts/directional_alpha/deploy_directional_shadow_finland.py --deploy --wait-cycles 2
```

