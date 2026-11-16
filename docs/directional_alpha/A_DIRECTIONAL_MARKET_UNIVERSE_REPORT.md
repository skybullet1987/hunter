# Deliverable A — Universal Polymarket Directional Market Universe & Microstructure Report

**Campaign:** DOMINUS Directional Alpha Research (`DOMINUS_DIRECTIONAL_ALPHA_V1`)  
**Author:** Agent A — Universal Market Discovery (`@universe-map`)  
**Snapshot Timestamp (UTC):** `2026-11-12T15:27:47Z` (`unix = 1794497267.072`)  
**Operating Mode:** `STRICT_PUBLIC_READ_ONLY` (`gamma-api.polymarket.com` & `clob.polymarket.com` only; `0` live orders; `0` touches of production code, `config/*`, or `kraken-finland`)  
**Canonical Artifacts:**
- Engine: [`src/directional_alpha/universe_discovery.py`](file:///C:/Users/Anton/source/repos/Dominus/src/directional_alpha/universe_discovery.py)
- CLI Runner: [`scripts/directional_alpha/run_universe_inventory.py`](file:///C:/Users/Anton/source/repos/Dominus/scripts/directional_alpha/run_universe_inventory.py)
- Full Universe Inventory (`256,424` records): [`data/directional_alpha/universe_inventory.json`](file:///C:/Users/Anton/source/repos/Dominus/data/directional_alpha/universe_inventory.json)
- Empirical Summary & Segment Rankings: [`data/directional_alpha/universe_summary.json`](file:///C:/Users/Anton/source/repos/Dominus/data/directional_alpha/universe_summary.json)
- Verification Suite (`unittest.TestCase`): [`tests/test_directional_alpha_universe.py`](file:///C:/Users/Anton/source/repos/Dominus/tests/test_directional_alpha_universe.py)

---

## 1. Executive Summary & Headline Empirical Findings

1. **100% Unrestricted Active Universe Captured (`224,606` Active Unclosed Markets Across `19,153` Events):**
   - Using cursor-based Gamma keyset pagination (`/events/keyset?active=true&closed=false&limit=200` with `Accept-Encoding: gzip`, `192` pages, `0` offset truncation) reconciled against CLOB `/sampling-markets` (`12` cursor pages, `11,113` active condition overlays) and `48` stratified resolved Gamma pages, the discovery engine cataloged **`224,606` active unclosed contracts** plus **`31,818` retained resolved contracts** across all `10` canonical categories (`256,424` total records in `universe_inventory.json`; an additional `140,671` redundant multi-year closed sports exact-score siblings inside active parent events were counted and bounded so the JSON inventory loads in `<1.5s` while keeping **100.0% of active markets**).
   - **Zero Hardcoded Symbol or Category Caps:** Crypto dynamically classifies **`BTC` (`819`), `ETH` (`744`), `SOL` (`699`), `XRP` (`678`), `HYPE` (`501`), `BNB` (`475`), `DOGE` (`467`), `ZEC` (`407`), `LINK` (`18`), `SUI` (`9`), `AVAX` (`8`)**, `AIRDROP_FDV` (`512`), and **`1,003` dynamic long-tail altcoin tickers** (`CRYPTO_ALT_OTHER`) without any fixed symbol allowlist.

2. **Two-Tier Exclusion Governance (`PERMANENT_EXCLUSION` vs. `COMPUTATIONAL_DEPRIORITIZATION`):**
   - Out of `224,606` unclosed contracts, **`27,648` (`12.31%`)** are clean, two-sided, liquid (`>= $100`), non-expired directional candidates (`2,893` **`INCLUDED_ACTIVE_PRIORITY`** with `score >= 55.0` + `24,755` **`INCLUDED_ACTIVE_STANDARD`**).
   - **`140,880` (`62.72%`)** are placed in **`COMPUTATIONAL_DEPRIORITIZATION`** (`$0` historical volume `120,920`, `< $100` liquidity `94,064`, one-sided/empty quotes `70,067`, spread `> 20c` `54,371`, `99.5c/0.5c` clamped tails `4,911`, mutable NegRisk `"Other"` `1,017`) — explicitly retained in inventory so passive maker or event-catalyst wakes can promote them dynamically when liquidity arrives.
   - **`59,220`** total records (`27,402` unclosed + `31,818` closed/ambiguous check) carry **`PERMANENT_EXCLUSION`** codes (`PERM_PAST_MATURITY_UNRESOLVED = 32,813`, `PERM_INACTIVE_OR_PAUSED = 29,521`, `PERM_AUGMENTED_PLACEHOLDER = 23,907`, `PERM_NOT_ACCEPTING_ORDERS = 17,941`, `PERM_UMA_PROPOSED_POST_EVENT = 1,064`, `PERM_UMA_DISPUTED_FROZEN = 127`, `PERM_ORDERBOOK_DISABLED = 66`, `PERM_MISSING_VALID_TOKENS_OR_CONDITION = 57`, and **`PERM_KMIA_D001_PROTECTED_LOCK = 2`** verifying both disputed `KMIA` markets `6707502` and `6707503` are hard-quarantined at `score = 0.0` per `D-001`).

3. **Protocol V2 Universal Curved Taker Fees & The `9x–22x` NO-vs-YES Capital-Efficiency Asymmetry:**
   - **`220,609 / 224,606` (`98.22%`)** active markets now operate under Polymarket Protocol V2 curved fees (`fee_ps = rate * (p * (1 - p))^exponent`, `takerOnly = true` -> **`0.0 bps` maker fee + `15%–25%` maker fee rebates**), while **`3,997` (`1.78%`: `3,971` `zero_fee` + `26` `zero_fees`)** active markets remain genuinely **`0%` taker-fee** — heavily concentrated in **Politics (`2,165` zero-fee)** and **Geopolitics (`1,454` zero-fee = `41.22%` of all Geopolitics, and `188 / 196 = 95.92%` of `geopolitics_conflict_ceasefire`)**!
   - **Critical V2 Sentinel Trap Caught (`base_fee == 1000`):** Live `GET /fee-rate?token_id=...` checks across all `11` fee-enabled schedules return `{"base_fee": 1000}` (`takerBaseFee: 1000` in Gamma). In Protocol V2, `1000` is a **curved-fee activation sentinel**, **NOT** a `10%` (`1000 bps`) flat fee; furthermore, `26` active markets carry `feeType == "zero_fees"` with `feesEnabled == true`, `takerBaseFee == 1000`, and `feeSchedule.rate == 0.0`. `resolve_v2_fee_parameters()` normalizes both edge cases exactly (`0` drift).
   - **Structural NO-vs-YES Fee Asymmetry (Major Alpha Design Implication):** Because `p * (1 - p)` is symmetric around `0.50`, buying `1` share of `90c` NO (`$0.90` capital outlay) pays the **exact same dollar fee per share** as buying `1` share of `10c` YES (`$0.10` capital outlay) — resulting in **`9x` lower fee drag per dollar deployed on high-probability NO** (`32–50 bps` on NO vs. `360–450 bps` on YES)! Across included multi-outcome slates, empirical median taker fee drag is **`449.0 bps` on YES vs. `20.0 bps` on NO in Weather**, **`367.4 bps` on YES vs. `12.0 bps` on NO in Politics**, and **`420.25 bps` on YES vs. `16.0 bps` on NO in Macro**.

4. **Live CLOB L2 Verification (`1,800` Markets / `3,600` Tokens via `POST /books`):**
   - Across `8` batched `POST /books` calls (`3,600 / 3,600` tokens returned, `1,781` two-sided L2 books verified across all `10` categories), Gamma `spread` vs. live CLOB top-of-book `best_ask - best_bid` showed **`median |diff| = 0.0000` (`p75 = 0.0000`, `p90 = 0.0020`, `mean = 0.00144`)**, confirming Gamma top-of-book quotes track live CLOB spreads to within `< 0.2c` at `p90` while L2 `POST /books` supplies exact top-5 resting depth (`median $6,978` in Crypto, `$2,270` in Sports, `$2,133` in Finance, `$1,374` in Geopolitics, `$827` in Politics, `$265` in Weather buckets).

---

## 2. API Pagination & Ingestion Engineering Discoveries

| Endpoint / Mechanism | Measured Behavior on Live API (`2026-11-12`) | Engineering Resolution in `universe_discovery.py` |
| :--- | :--- | :--- |
| **`GET /events/keyset?active=true&closed=false&limit=200`** | Returns `HTTP 406 {"error": "gzip_required"}` whenever `limit > 50` if `Accept-Encoding: gzip` is omitted. With `gzip`, returns `100` events/page via `next_cursor` (`192` pages = `19,153` events, `0` offset cap). | Mandatory `Accept-Encoding: gzip, deflate` + transparent `gzip`/`zlib` decompression; cursor loop with cycle guard. |
| **Offset `GET /events?closed=true&limit=100&offset=N`** | Offset pagination works cleanly for recent resolved sweeps (`offset <= 2000`), ordered by `closedTime DESC`. | Combined `18` global `closedTime DESC` pages + `30` tag-stratified pages across `12` category slugs (`48` pages = `25,586` standalone resolved markets + `6,232` multi-category closed siblings = `31,818` resolved contracts). |
| **CLOB `GET /sampling-markets`** | Base64 `next_cursor` pagination (`1,000` rows/page, terminates on `LTE=`), yielding `11,113` active condition overlays in `12` pages. | Reconciles `minimum_tick_size`, `minimum_order_size`, `accepting_orders`, `taker_base_fee`, and any CLOB-standalone conditions (`1` added). |
| **CLOB `POST /books`** | Accepts up to `500` `{"token_id": "..."}` entries per POST request (`250` binary markets = `500` YES/NO tokens per batch). | Stratified multi-category sampler queries `1,800` markets (`3,600` tokens) in `8` HTTP requests, computing `l2_bid_depth_top5_usd`, `l2_ask_depth_top5_usd`, and `l2_imbalance_top5`. |

---

## 3. Complete 10-Category Empirical Universe Breakdown

All counts below reconcile directly to [`data/directional_alpha/universe_summary.json`](file:///C:/Users/Anton/source/repos/Dominus/data/directional_alpha/universe_summary.json) (`sum(active_markets) = 224,606`; `sum(priority) = 2,893`; `sum(standard) = 24,755`; `sum(resolved) = 31,818`):

| Category | Active Markets | Included Priority (`>=55`) | Included Standard | Deprioritized (Computational) | Perm. Excluded (Active) | Retained Resolved | `0%`-Fee Active | `<48h` New Active | `>60d` Long Active | 24h Volume (`$`) | Total Liquidity (`$`) | Median Spread (All / Liq) | Sampled L2 Top-5 Depth (`p50`) | Mean Opp. Score (Included) | Median Taker Fee YES / NO (`bps`) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **Weather** | `3,148` | **`742`** | `242` | `1,113` | `1,051` | `4,503` | `19` | `1,776` | `89` | `$1,453,206` | `$7,383,633` | `3.0c` | `$265` | **`60.80`** | `449.0` / **`20.0`** |
| **Geopolitics** | `3,527` | **`256`** | `1,002` | `355` | `1,914` | `2,598` | **`1,454`** | `89` | `1,282` | `$4,047,480` | `$37,252,026` | `2.0c` | `$1,374` | **`46.40`** | **`0.0` / `0.0`** |
| **Finance** | `2,656` | **`265`** | `1,360` | `888` | `143` | `3,792` | `89` | `328` | `292` | `$17,644,604` | `$19,176,200` | `6.0c` | `$2,133` | **`44.97`** | `342.4` / **`16.0`** |
| **Economics & Macro** | `1,484` | **`153`** | `773` | `299` | `259` | `1,092` | `131` | `59` | `504` | `$2,566,308` | `$14,165,882` | `2.5c` | `$739` | **`44.31`** | `420.3` / **`16.0`** |
| **Politics** | `19,578` | **`288`** | `2,368` | `1,099` | `15,823` | `4,519` | **`2,165`** | `451` | `7,522` | `$7,145,198` | `$244,948,121` | `2.5c` | `$827` | **`43.83`** | `367.4` / **`12.0`** |
| **Tech & AI** | `3,281` | **`78`** | `1,166` | `761` | `1,276` | `4,532` | `3` | `124` | `710` | `$1,045,891` | `$10,319,826` | `2.0c` | `$597` | **`42.86`** | `375.1` / **`4.4`** |
| **Culture & Ent.** | `4,592` | **`130`** | `1,299` | `781` | `2,382` | `83` | `30` | `314` | `1,848` | `$857,478` | `$10,629,336` | `2.8c` | `$609` | `39.35` | `446.0` / `20.5` |
| **Crypto** | `6,357` | **`447`** | `4,527` | `1,183` | `200` | `2,406` | `6` | `3,981` | `746` | `$4,954,115` | `$51,879,035` | `2.0c` | `$6,978` | `39.21` | `343.0` / `343.0` |
| **Science** | `181` | **`8`** | `108` | `65` | `0` | `409` | `3` | `1` | `89` | `$76,417` | `$882,822` | `3.2c` | `$673` | `38.96` | `351.0` / `42.0` |
| **Sports** | `179,802` | **`526`** | `11,910` | `134,336` | `33,030` | `7,884` | `97` | `22,327` | `22,391` | `$14,349,084` | `$266,097,898` | `74.2c` (`2.0c` live) | `$2,270` | `34.88` | `400.5` / `50.0` |
| **TOTAL / UNIVERSE** | **`224,606`** | **`2,893`** | **`24,755`** | **`140,880`** | **`56,078`** | **`31,818`** | **`3,997`** | **`29,450`** | **`35,473`** | **`$54,139,781`** | **`$662,734,780`** | `35.0c` (`2.5c` incl.) | `$1,374` | **`39.48`** | — |

*(Note: Total `PERMANENT_EXCLUSION` tier count across the `256,424`-record inventory is `59,220` = `56,078` unclosed restricted/placeholder/past-due markets + `3,142` closed placeholder/ambiguous-price records excluded from `RESOLVED_RESEARCH_UNIVERSE` [`28,676` clean binary/void resolved outcomes].)*

---

## 4. Protocol V2 Fee Schedule Microstructure Table (`224,606` Active Markets)

Every active market on Polymarket maps to one of `15` observed `feeType` schedules under the curve:

$$\text{fee\_per\_share}(p) = r \cdot \big(p(1 - p)\big)^{\gamma}, \qquad \text{bps\_on\_YES}(p) = 10{,}000 \cdot \frac{\text{fee\_per\_share}(p)}{p}, \qquad \text{bps\_on\_NO}(p) = 10{,}000 \cdot \frac{\text{fee\_per\_share}(p)}{1 - p}$$

| `fee_type` | Active Markets | `fees_enabled` | Curve Rate `r` | Exp `γ` | Maker Rebate | Raw `base_fee` Sentinel | Fee/sh @ `50c` (`$`) | Taker Drag @ `50c` (`bps`) | Taker Drag @ `90c` NO (`bps`) | Taker Drag @ `10c` YES (`bps`) |
| :--- | ---: | :---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `sports_fees_v3` | `172,695` | `true` | `0.05` | `1.0` | `15%` | `1000` | `$0.01250` | `250.0 bps` | **`50.0 bps`** | `450.0 bps` |
| `politics_fees` | `18,922` | `true` | `0.04` | `1.0` | `25%` | `1000` | `$0.01000` | `200.0 bps` | **`40.0 bps`** | `360.0 bps` |
| `culture_fees` | `6,624` | `true` | `0.05` | `1.0` | `25%` | `1000` | `$0.01250` | `250.0 bps` | **`50.0 bps`** | `450.0 bps` |
| `crypto_fees_v2` | `6,202` | `true` | `0.07` | `1.0` | `20%` | `1000` | `$0.01750` | `350.0 bps` | **`70.0 bps`** | `630.0 bps` |
| **`zero_fee`** | **`3,971`** | **`false`** | **`0.00`** | `1.0` | `0%` | `0` | **`$0.00000`** | **`0.0 bps`** | **`0.0 bps`** | **`0.0 bps`** |
| `sports_fees_nfl_cfb_oct26` | `3,962` | `true` | `0.03` | `1.0` | `15%` | `1000` | `$0.00750` | `150.0 bps` | **`30.0 bps`** | `270.0 bps` |
| `weather_fees` | `3,080` | `true` | `0.05` | `1.0` | `25%` | `1000` | `$0.01250` | `250.0 bps` | **`50.0 bps`** | `450.0 bps` |
| `tech_fees` | `2,802` | `true` | `0.04` | `1.0` | `25%` | `1000` | `$0.01000` | `200.0 bps` | **`40.0 bps`** | `360.0 bps` |
| `finance_prices_fees` | `2,649` | `true` | `0.04` | `1.0` | `25%` | `1000` | `$0.01000` | `200.0 bps` | **`40.0 bps`** | `360.0 bps` |
| `sports_fees_v2` | `2,484` | `true` | `0.03` | `1.0` | `25%` | `1000` | `$0.00750` | `150.0 bps` | **`30.0 bps`** | `270.0 bps` |
| `economics_fees` | `954` | `true` | `0.05` | `1.0` | `25%` | `1000` | `$0.01250` | `250.0 bps` | **`50.0 bps`** | `450.0 bps` |
| `mentions_fees` | `118` | `true` | `0.04` | `1.0` | `25%` | `1000` | `$0.01000` | `200.0 bps` | **`40.0 bps`** | `360.0 bps` |
| `general_fees` | `116` | `true` | `0.05` | `1.0` | `25%` | `1000` | `$0.01250` | `250.0 bps` | **`50.0 bps`** | `450.0 bps` |
| **`zero_fees`** | **`26`** | **`false`*** | **`0.00`** | `1.0` | `0%` | `1000`->`0` | **`$0.00000`** | **`0.0 bps`** | **`0.0 bps`** | **`0.0 bps`** |
| `crypto_15_min` | `1` | `true` | `0.25` | `2.0` | `20%` | `1000` | `$0.01562` | `312.5 bps` | **`22.5 bps`** | `202.5 bps` |

*\*Normalized by `resolve_v2_fee_parameters`: Gamma emits `feesEnabled=true, takerBaseFee=1000, feeSchedule.rate=0.0` on `zero_fees`; effective fee is strictly `$0.00`.*

---

## 5. Structural, Maturity, Oracle & Semantic Decomposition (`224,606` Active)

### 5.1 Multi-Outcome & Conditional Slate Topology
- **`MULTI_MARKET_INDEPENDENT` (`71,226`):** Multi-prop sports/event slates with independent conditions (`sum(YES) != 1`).
- **`MULTI_OUTCOME_AUGMENTED_NEGRISK` (`50,809`):** Mutually exclusive NegRisk slates containing named outcomes, unnamed `Person A..Z` placeholders (`23,907` quarantined via `PERM_AUGMENTED_PLACEHOLDER`), and mutable `"Other"` catch-alls (`1,017` tagged `DEPRIO_MUTABLE_NEGRISK_OTHER`).
- **`MULTI_OUTCOME_NEGRISK` (`49,802`):** Closed-partition mutually exclusive NegRisk slates (weather temperature buckets, election winner partitions, FOMC rate-decision partitions) where cross-bucket probability conservation ($\sum_i p_i = 1$) creates structural cross-contract lag alpha.
- **`MULTI_MARKET_SPORTS_SLATE` (`40,384`):** Linked moneyline + handicap spread + total O/U bundles on the same fixture.
- **`SINGLE_BINARY` (`7,774`):** Standalone binary YES/NO or Up/Down markets.
- **`MULTI_MARKET_THRESHOLD_LADDER` (`3,350`) & `MULTI_MARKET_TEMPORAL_LADDER` (`1,261`):** Monotone strike ladders ($P(S_T > K_1) \ge P(S_T > K_2)$ for $K_1 < K_2$) and cumulative deadline term structures ($P(\tau \le T_1) \le P(\tau \le T_2)$ for $T_1 < T_2$) — prime structural monotonicity & calendar-drift targets!

### 5.2 Maturity Horizon & Contract Polarity
- **Maturity Buckets:** `ULTRA_SHORT_LT_2H` (`1,264`), `INTRADAY_2H_TO_24H` (`12,357`), `SHORT_1D_TO_7D` (`68,430`), `MEDIUM_7D_TO_30D` (`62,696`), `INTERMEDIATE_30D_TO_60D` (`11,410`), `LONG_GT_60D` (`35,473`), `RESOLVED_OR_PAST_END` (`32,813`), `UNSPECIFIED_MATURITY` (`163`).
- **Contract Polarity (`extract_contract_semantics`):** `ABOVE_OR_OVER_THRESHOLD` (`70,562`), `INTERIOR_BUCKET_OR_EXACT` (`60,207`), `AFFIRMATIVE_EVENT` (`58,902`), `HEAD_TO_HEAD_MATCHUP` (`29,655`), `UP_OR_HIGHER` (`3,888`), `BELOW_OR_UNDER_THRESHOLD` (`816`), and **`NEGATED_EVENT` (`576`; `580` total negated questions)** where `"Will X NOT happen?"` inverts YES/NO directional polarity and retail traders systematically misprice tail risk.
- **Oracle Resolution Mechanisms:** `OFFICIAL_SPORTS_STATS_FEED` (`179,727`), `UMA_OPTIMISTIC_CONSENSUS_TEXT` (`36,086`), `CHAINLINK_OR_CEX_PRICE_FEED` (`4,982`), `WEATHER_ASOS_WUNDERGROUND_NOAA` (`3,143`), `OFFICIAL_GOVT_CENTRAL_BANK_RELEASE` (`396`), `CORPORATE_FILING_OR_EXCHANGE` (`272`).

---

## 6. Directional Opportunity Scoring & Top Inefficient Subcategories

Unlike naive volume rankers (which surface HFT-arbitraged `50c` subhourly crypto candles paying `312.5–350 bps` taker fees plus a `+200 ms` server-side taker speedbump), `score_directional_opportunity` explicitly trades off **Forecasting Inefficiency Potential (`0..100`)** against **Execution & Capital-Lock Friction (`0..80`)**:

$$\text{OpportunityScore} = \text{clip}_{[0,100]}\Big(1.12 \cdot \text{InefficiencyPotential} - 0.85 \cdot \text{ExecutionFrictionPenalty}\Big)$$

- **Inefficiency Drivers (+):** Specialist/ensemble structural calibration domain (Weather buckets, Macro CPI/Fed/NFP, Strike/Term ladders), multi-sibling NegRisk/monotone cross-contract lag (`>= 4` siblings), new-listing price-discovery window (`< 48h` age), 24h probability jump/momentum (`|Δp_24h|`), `6h–14d` compounding velocity sweet spot, and `3c–15c` favorite-longshot / NO-fee-asymmetry zone.
- **Friction Penalties (-):** Half-spread + round-trip V2 taker fee drag (mitigated by passive Maker rebate capture when spread `>= 2` ticks), sub-`$500` thin depth, `>60d` capital-lock drag, HFT subhourly crypto crowding (`+14` penalty on `crypto_subhourly_5m_15m`, leaving **`0` priority markets** in `5m/15m` crypto!), subjective UMA text dispute surface, and `$48.81`-scale `5`-share minimum lot concentration friction.

### Top 15 Subcategories Ranked by Priority Opportunity Count & Mean Inefficiency Score

| Rank | Subcategory | Category | Active | Resolved | Priority (`>=55`) | `0%`-Fee Active | 24h Volume (`$`) | Median Spread | Mean Score (Incl.) | `p90` Score (Incl.) | Primary Alpha Mechanism |
| ---: | :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | :--- |
| 1 | `weather_daily_temperature_bucket` | `weather` | `2,975` | `4,132` | **`728`** | `17` | `$1,421,313` | `3.0c` | **`62.52`** | **`72.81`** | GFS/ECMWF/HRRR + METAR intraday trajectory vs retail bucket priors; `20 bps` NO fee |
| 2 | `crypto_weekly_monthly_range` | `crypto` | `743` | `256` | **`227`** | `0` | `$2,295,268` | `2.0c` | **`52.37`** | **`64.42`** | Deribit/spot-vol barrier & range probability vs static retail strikes (Maker-first) |
| 3 | `geopolitics_diplomacy_sanctions` | `geopolitics` | `3,331` | `2,155` | **`227`** | **`1,266`** | `$2,180,215` | `2.2c` | **`46.33`** | **`57.84`** | **`0%`-fee** temporal deadline ladders + base-rate decay on sensationalized headlines |
| 4 | `politics_us_election` | `politics` | `17,660` | `4,155` | **`218`** | **`2,116`** | `$3,770,111` | `2.7c` | `43.89` | `55.21` | **`0%`-fee** legacy slates + correlated state/margin partition residuals |
| 5 | `crypto_strike_threshold` | `crypto` | `1,286` | `683` | **`189`** | `6` | `$2,094,178` | `3.95c` | `41.38` | **`62.46`** | Monotone strike ladder violations & cross-asset (`BTC`->`SOL`/`HYPE`/`ALT`) lag |
| 6 | `finance_equities_indexes` | `finance` | `2,000` | `3,505` | **`167`** | `87` | `$16,234,571` | `6.25c` | `44.46` | `57.25` | Options-implied RN density vs binary equity/index weekly/monthly strikes |
| 7 | `sports_exact_score_margin` | `sports` | `35,356` | `221` | **`110`** | `0` | `$1,011,765` | `10.0c` | **`51.04`** | **`60.11`** | Poisson/bivariate score-matrix vs moneyline/total implied parameters (liquid top `0.3%` only) |
| 8 | `finance_commodities_fx_realestate` | `finance` | `181` | `92` | **`54`** | `0` | `$244,655` | `4.0c` | **`50.34`** | **`63.06`** | Gold/WTI/FX futures curve & vol surface vs Polymarket barrier ladders |
| 9 | `macro_central_bank_rates` | `economics_macro` | `444` | `445` | **`53`** | **`102`** | `$1,866,908` | `1.8c` | **`45.64`** | **`58.31`** | Fed Funds / SOFR implied meeting probabilities + **`0%`-fee** rate partitions |
| 10 | `politics_appointment_cabinet` | `politics` | `474` | `61` | **`51`** | `0` | `$1,665,962` | `1.0c` | **`47.93`** | **`57.65`** | Tight `1c` NegRisk partitions with `12–40 bps` NO-side fee asymmetry |
| 11 | `tech_ai_models_benchmarks` | `tech_ai` | `1,306` | `2,321` | **`47`** | `3` | `$464,872` | `2.6c` | `42.62` | `53.36` | LMSYS Chatbot Arena leaderboard release cadence & NegRisk rank partitions |
| 12 | `geopolitics_conflict_ceasefire` | `geopolitics` | `196` | `443` | **`29`** | **`188`** | `$1,867,266` | `2.0c` | **`46.92`** | **`58.86`** | **`95.9%` zero-fee!** Cumulative deadline term-structure hazard calibration |
| 13 | `finance_ma_ipo_corporate` | `finance` | `189` | `36` | **`28`** | `2` | `$281,789` | `1.15c` | `45.34` | **`61.53`** | SEC S-1 / merger-arb deal-spread base rates vs retail IPO hype |
| 14 | `macro_inflation_cpi_pce` | `economics_macro` | `178` | `29` | **`24`** | `0` | `$33,934` | `1.7c` | **`46.69`** | **`58.07`** | Cleveland Fed Nowcast / Truflation / energy pass-through vs NegRisk CPI buckets |
| 15 | `macro_labor_nfp_jobs` | `economics_macro` | `30` | `8` | **`8`** | `0` | `$2,429` | `2.0c` | **`48.49`** | **`57.05`** | Claims/ADP/ISM employment composite vs NFP/Unemployment bucket distributions |

*(Contrast: `crypto_subhourly_5m_15m` has `3,340` active markets and `$13.91M` liquidity, yet **`0` priority markets** [`mean score = 36.51`] once `312.5–350 bps` V2 taker fees and HFT speedbump adverse selection are priced in!)*

---

## 7. Exclusion Taxonomy Audit (`PERMANENT` vs. `COMPUTATIONAL`)

| Tier | Reason Code | Record Count | Operational Meaning & Re-Entry Policy |
| :--- | :--- | ---: | :--- |
| **`PERMANENT_EXCLUSION`** | `PERM_KMIA_D001_PROTECTED_LOCK` | **`2`** | Markets `6707502` & `6707503` (disputed Nov 7 Miami `KMIA` contracts): non-overridable `D-001` lock (`score = 0.0`, zero orders/mutations). |
| **`PERMANENT_EXCLUSION`** | `PERM_UMA_DISPUTED_FROZEN` | `127` | Active UMA dispute (`umaResolutionStatus == "disputed"`): frozen oracle capital lock (`settlement_payout_yes = 0.0` conservative floor per `D-009`). |
| **`PERMANENT_EXCLUSION`** | `PERM_UMA_PROPOSED_POST_EVENT` | `1,064` | Post-event outcome already proposed to UMA Optimistic Oracle; directional forecasting phase is over. |
| **`PERMANENT_EXCLUSION`** | `PERM_PAST_MATURITY_UNRESOLVED` | `32,813` | `endDate < now_ts` while `closed == false`: awaiting oracle settlement, toxic late-fill risk. |
| **`PERMANENT_EXCLUSION`** | `PERM_AUGMENTED_PLACEHOLDER` | `23,907` | Unassigned `Person A..Z` / `Candidate X` placeholder slots inside Augmented NegRisk events. |
| **`PERMANENT_EXCLUSION`** | `PERM_INACTIVE_OR_PAUSED` | `29,521` | `active == false` or `deploying == true`. |
| **`PERMANENT_EXCLUSION`** | `PERM_NOT_ACCEPTING_ORDERS` | `17,941` | `acceptingOrders == false` on unclosed contract (CLOB matching halted). |
| **`PERMANENT_EXCLUSION`** | `PERM_ORDERBOOK_DISABLED` | `66` | `enableOrderBook == false` (AMM-only / non-CLOB legacy). |
| **`PERMANENT_EXCLUSION`** | `PERM_MISSING_VALID_TOKENS_OR_CONDITION` | `57` | Missing valid `0x` 32-byte `conditionId` or `< 2` ERC-1155 token IDs. |
| **`COMPUTATIONAL_DEPRIORITIZATION`** | `DEPRIO_ZERO_HISTORICAL_VOLUME` | `120,920` | `$0` cumulative volume after `> 24h` age; wake dynamically if `volume24hr > 0` or news catalyst triggers. |
| **`COMPUTATIONAL_DEPRIORITIZATION`** | `DEPRIO_SUB_100_USD_LIQUIDITY` | `94,064` | Liquidity `< $100`; re-evaluates automatically on next sweep if market-makers seed book. |
| **`COMPUTATIONAL_DEPRIORITIZATION`** | `DEPRIO_NO_TWO_SIDED_QUOTES` | `70,067` | Missing `bestBid` or `bestAsk`; eligible for passive Maker limit-quote discovery only if event catalyst fires. |
| **`COMPUTATIONAL_DEPRIORITIZATION`** | `DEPRIO_EXTREME_SPREAD_GT_20C` | `54,371` | `bestAsk - bestBid > $0.20` (untradable as Taker; passive Maker candidate only). |
| **`COMPUTATIONAL_DEPRIORITIZATION`** | `DEPRIO_CLAMPED_TAIL_995_OR_005` | `4,911` | `mid >= 0.995` or `mid <= 0.005` (directional asymmetry exhausted; belongs to `BOND1` riskless sleeve, not directional). |
| **`COMPUTATIONAL_DEPRIORITIZATION`** | `DEPRIO_MUTABLE_NEGRISK_OTHER` | `1,017` | Augmented NegRisk `"Other"` catch-all leg whose outcome set mutates when Polymarket names a new candidate. |

---

## 8. Prioritized Handoff Recommendations for Downstream Research Agents

1. **For `@prob-alpha` & `@strategy-lab` (Top Structural & Specialist Forecasting Sleeves):**
   - **Priority #1 — `weather_daily_temperature_bucket` (`728` priority active, `4,132` resolved in inventory):** Highest empirical opportunity score in the entire Polymarket universe (`mean 62.52`, `p90 72.81`, `6–28h` settlement velocity). Express overpriced tail/interior bucket fades via **high-probability NO** (`20 bps` median taker fee vs `449 bps` on YES) or **post-only Maker** (`0 bps` fee + `25%` rebate), strictly capping per-station exposure at `<= 15%` reconciled NAV (`D-005`) and keeping `KMIA` (`6707502`, `6707503`) permanently untouched (`D-001`).
   - **Priority #2 — `0%`-Fee Geopolitics & Politics Term Structures (`3,619` combined zero-fee active markets):** `geopolitics_conflict_ceasefire` (`95.9%` zero-fee) and `geopolitics_diplomacy_sanctions` (`1,266` zero-fee) + `macro_central_bank_rates` (`102` zero-fee) allow **Taker or Maker execution with `0.0 bps` protocol fee**, making cumulative deadline hazard models (`MULTI_MARKET_TEMPORAL_LADDER`) and FOMC/SOFR rate-partition models immediately net-positive at modest `150–250 bps` gross edges.
   - **Priority #3 — `crypto_weekly_monthly_range` & `crypto_strike_threshold` (`416` combined priority active, `939` resolved):** Abandon Taker sniping on `crypto_subhourly_5m_15m` (`0` priority markets; `312.5–350 bps` fee + `+200 ms` `itode` speedbump). Focus on multi-strike / multi-expiry barrier ladders (`BTC`, `ETH`, `SOL`, `XRP`, `HYPE`, `DOGE`, `BNB`) using Deribit/spot-vol calibration + **passive Maker (`GTD` post-only)** execution (`0 bps` fee + `20%` rebate).
   - **Priority #4 — `economics_macro` (`CPI`, `NFP`, `GDP`, `FOMC`: `153` priority active, `1,092` resolved) & `finance` (`265` priority active, `3,792` resolved):** High external-data anchorability (`OFFICIAL_GOVT_CENTRAL_BANK_RELEASE` & `CORPORATE_FILING_OR_EXCHANGE` = near-zero UMA dispute risk) and `16 bps` median NO-side fee drag.

2. **For `@novel-alpha` (Unconventional Behavioral & Cross-Contract Mechanisms):**
   - Exploit **`580` `NEGATED_EVENT` active markets** (`"Will X NOT happen?"`) where retail polarity confusion + V2 fee asymmetry align, **`29,450` `< 48h` newly created listings** before automated market-makers tighten cross-sibling partitions, and **`71,053` `CROSS_CONTRACT_LAG_OR_SLATE_RESIDUAL` markets** across `MULTI_OUTCOME_NEGRISK` (`49,802`), `MULTI_MARKET_THRESHOLD_LADDER` (`3,350`), and `MULTI_MARKET_TEMPORAL_LADDER` (`1,261`).

3. **For `@data-eng`, `@stat-validator` & `@red-team`:**
   - Use `settlement_payout_yes` (`1.0`, `0.0`, `0.5` on `SPLIT_50_50` voided contracts, `0.0` conservative floor on `uma_resolution_status == "disputed"`) and `fee_schedule_rate` / `effective_taker_fee_bps_on_yes` / `effective_taker_fee_bps_on_no` directly from `universe_inventory.json` (`0` flat-`1000`-bps misinterpretation).
   - Enforce event-clustered (`event_id` / `neg_risk_market_id`) Purged Walk-Forward & `CPCV(6,2)` splits so sibling buckets of the same weather date, election, or strike ladder never leak across train/test folds.

---

## 9. Verification & Reproducibility Commands

```powershell
# 1. Run unit + live-summary + PermissionGate verification on .venv Python 3.12:
& "C:\Users\Anton\source\repos\Dominus\.venv\Scripts\python.exe" -m unittest tests/test_directional_alpha_universe.py -v

# 2. Run stdlib compatibility verification on LibreOffice Python 3.12:
& "C:\Program Files\LibreOffice\program\python.exe" -m unittest tests/test_directional_alpha_universe.py -v

# 3. Fast live smoke check (2 keyset pages + 40 L2 markets) or full 100% universe refresh:
& "C:\Users\Anton\source\repos\Dominus\.venv\Scripts\python.exe" scripts/directional_alpha/run_universe_inventory.py --max-active-pages 2 --l2-sample-markets 40 --closed-events-pages 1 --closed-tag-pages 0
& "C:\Users\Anton\source\repos\Dominus\.venv\Scripts\python.exe" scripts/directional_alpha/run_universe_inventory.py
```
