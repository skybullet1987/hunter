# DOMINUS — RISKLESS FULL THROTTLE: Live Universe, Shadow & Economic Dashboard

- **Generated At (UTC):** `2026-11-18T03:22:49Z`
- **Active Operating Mode:** `MODE_2_SHADOW` (`Jurisdiction Gate = CA-ON`, `MODE_3_LIVE Hard-Locked = True`, `0` private keys read, `0` live orders placed)
- **Campaign Execution Telemetry:** `10` cycles (`DISCOVERY_CYCLE, FAST_CYCLE, DISCOVERY_CYCLE, FAST_CYCLE, DISCOVERY_CYCLE, FAST_CYCLE, DISCOVERY_CYCLE, FAST_CYCLE, DISCOVERY_CYCLE, FAST_CYCLE`), Campaign Wall Time `330.80s`, Full-Universe Gamma `/events/keyset` Sweep `244.40s`, Avg `FAST_CYCLE` `43.71s`, In-Memory Listing-to-Eval Latency `25996.5 ms`
- **Swapless Host Safety (`D-010`):** Peak RSS **`216.89 MiB`** (`<= 180.0 MiB` budget OK: `False`)
- **Integrated Peer Tracks:** `discovery=True`, `math_verifier=True`, `proposition_graph=True`, `complete_negrisk=True`, `logical_specialized=True`, `micro_portfolio=True`

## 1. Universe, Order-Book & Relationship Graph Coverage (`Section 12.1`)

| Coverage Dimension | Live Empirical Value | Notes / Protocol Detail |
| :--- | ---: | :--- |
| **Total Observable Active Events** | **`18,561`** | Untruncated Gamma `/events/keyset?active=true&closed=false&after_cursor=...` |
| **Total Child Markets in Active Events / Active Unclosed** | **`322,569` / `164,639`** | 100% retained in discovery census (`CLOSED_OR_ARCHIVED` sibling slots accounted explicitly) |
| **Order-Book Enabled Markets (`enableOrderBook=true`)** | **`164,585`** | `54` markets skipped with explicit `ORDERBOOK_DISABLED` code |
| **Tradable CLOB Outcome Token IDs** | **`329,082`** | Distinct ERC-1155 CTF `YES` / `NO` token IDs |
| **Standard `negRisk` vs `negRiskAugmented` Events** | **`5,315` / `1,775`** | Augmented placeholder/`Other` slates strictly guarded against false partition proofs |
| **Fee-Curve Enabled Markets (`feesEnabled=true`)** | **`163,530`** | Priced via exact Protocol V2 `p*(1-p)` share-haircut schedule (`feeSchedule.{rate,exponent}`) |
| **Proposition Graph Edges (`Total` / `Cross-Market`)** | **`6,696` / `4,094`** | `OFFICIAL_CONTRACTUAL=2,816`, `VERIFIED_MATHEMATICAL=454`, `SUSPECTED=3,216`, `STATISTICAL=210` |
| **Verified Multi-Market Connected Components** | **`118`** | Pruned `O(m log m)` components preventing blind `O(N^2)` combinatorial scans |
| **Fresh L2 Order-Book Markets / Tokens (Latest Cycle)** | **`400` / `797`** | Total batched `/books` token polls across campaign: `14,006` |
| **Portfolio Holdings (`Recyclable` / `D-001 Frozen KMIA`)** | **`3` / `0`** | 0 disputed positions remaining (`$0.00` frozen) |

### Explicit Machine-Readable Eligibility & Skip Accounting

| Skip / Quarantine Code | Market Count | Handling Rule |
| :--- | ---: | :--- |
| `COLD_LAYER_AWAITING_ROTATION` | `164,185` | Retained in discovery registry; excluded from `CLASS_A/B` live promotion |
| `CLOSED_OR_ARCHIVED` | `157,930` | Retained in discovery registry; excluded from `CLASS_A/B` live promotion |
| `AUGMENTED_PLACEHOLDER_OUTCOME` | `944` | Retained in discovery registry; excluded from `CLASS_A/B` live promotion |
| `UMA_DISPUTED_QUARANTINED` | `121` | Retained in discovery registry; excluded from `CLASS_A/B` live promotion |
| `ORDERBOOK_DISABLED` | `54` | Retained in discovery registry; excluded from `CLASS_A/B` live promotion |
| `MISSING_TOKEN_IDS` | `44` | Retained in discovery registry; excluded from `CLASS_A/B` live promotion |
| `ZERO_RESTING_DEPTH` | `0` | Retained in discovery registry; excluded from `CLASS_A/B` live promotion |

## 2. Opportunity Families `A..N` Coverage & 5-Tier Proof Breakdown (`Section 12.2`)

- **Total Candidates Structured & Verified (Latest Cycle):** `806` (`Mathematically Proven CLASS A + B = 0`, `CLASS_A = 0`, `CLASS_B = 0`, `CLASS_C = 29`, `CLASS_D Rule-Rejected = 50`, `CLASS_E No-Arb/Shallow = 727`)
- **Rule-Mismatch Traps Prevented (`90m vs OT`, `Timezone`, `Touch vs Close`, `Converse`):** **`497`**
- **`D-007` `< $500` NAV Sequential `>= 3`-Leg Quarantined Bundles:** **`11`**

| Family | Opportunity Family Description | Structures / Markets Inspected | Emitted | `CLASS_A` | `CLASS_B` | `CLASS_C` | `CLASS_D` | `CLASS_E` | Dormant Near-Miss |
| :---: | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **`A`** | Binary YES/NO Complete-Set Arbitrage (Buy-Merge & Split-Sell) | `503` | `300` | `0` | `0` | `0` | `0` | `300` | `300` |
| **`B`** | Multi-Outcome Exhaustive Set Arbitrage | `30` | `11` | `0` | `0` | `0` | `11` | `0` | `0` |
| **`C`** | Negative-Risk Adapter Conversion & Slate Arbitrage | `13` | `5` | `0` | `0` | `0` | `5` | `0` | `0` |
| **`D`** | Cross-Market Logical Implication & Subset Arbitrage | `109` | `6` | `0` | `0` | `0` | `0` | `6` | `0` |
| **`E`** | Temporal & Deadline Monotonicity Arbitrage | `82` | `82` | `0` | `0` | `0` | `7` | `75` | `2` |
| **`F`** | Price-Threshold & Strike-Ladder Dominance Arbitrage | `0` | `0` | `0` | `0` | `0` | `0` | `0` | `0` |
| **`G`** | Sports Outcome Structure & Advancement Arbitrage | `188` | `188` | `0` | `0` | `0` | `20` | `168` | `0` |
| **`H`** | Weather & Measurable-Event Bracket Arbitrage | `0` | `0` | `0` | `0` | `0` | `0` | `0` | `0` |
| **`I`** | Duplicated & Near-Duplicated Cross-Event Market Arbitrage | `67` | `67` | `0` | `0` | `0` | `6` | `61` | `0` |
| **`J`** | Portfolio Inventory Completion & Split/Merge Recycling | `7` | `0` | `0` | `0` | `0` | `0` | `0` | `0` |
| **`K`** | Near-Resolution & UMA Optimistic Oracle Carry | `400` | `30` | `0` | `0` | `5` | `0` | `25` | `25` |
| **`L`** | Maker/Taker Fee Asymmetry & Passive Box Completion | `400` | `29` | `0` | `0` | `24` | `0` | `5` | `0` |
| **`M`** | Multi-Leg Constrained Component & Portfolio Arbitrage | `220` | `1` | `0` | `0` | `0` | `1` | `0` | `0` |
| **`N`** | Newly Discovered Structures & Protocol Edge Scanner | `2,268` | `87` | `0` | `0` | `0` | `0` | `87` | `87` |

## 3. Multi-Cycle Persistence, Forward `t -> t+1` Validation & Dormant Store

- **Persistence Across Cycles:** `835` unique candidates tracked, `0` unique proven `CLASS_A/B` arbs, `0` persisted `>= 2` cycles (avg observed lifetime `0.00s`).
- **Non-Hindsight Forward Snapshot Validation (`Cycle t -> Cycle t+1`):** `0` tickets re-evaluated on next live `/books` poll, `0` survived (`N/A (awaiting multi-cycle)`), post-delay validated net PnL **`$0.0000`**.
- **`DormantOpportunityStore` (`dormant_opportunities.json`):** **`1200`** active near-miss / shallow-depth structures retained (`<= 50 bps`: `1200`, `<= 150 bps`: `1200`, book-shift rescans triggered: `15736`, promoted to executable: `11`).
- **`HedgedMakerShadowQuoter` (`Family L` `0 bps` `postOnly` + `15%–25%` Rebate Shadow, Strictly Segregated from Locked Cash):** `0` active resting quotes (`7` posted, `0` hedged fills, `0` adverse-jump unwinds, ex-rebate net shadow PnL `$0.0000`, est. maker rebate `$0.0000`).
- **`HarvesterCandidateBridge` (`d1_live_box_candidates.jsonl` Single-Authority Bridge + JIT `/books` Re-Verify):** `Enabled=True`, `EmittedThisCycle=0` (`TakerBoxes=0`, `MakerLocks=0`), `JITReverified=10`, `JITDecayedBlocked=0`, `CampaignTotalEmitted=10`, `DedupeSuppressed=0`.

### Top Monitored Dormant Near-Arbitrage Structures (Awaiting Book Shift)

| Candidate ID | Fam | Summary | Gap to Breakeven | Reason | Obs / Shift Rescans |
| :--- | :---: | :--- | ---: | :--- | ---: |
| `FT_F_STRIKE_UP_DOM_5d3fe4105a14ac` | `F` | [F] Kraken IPO closing market cap above $26B? <- | `5.6 bps` | `NEAR_ARB_WITHIN_THRESHOLD` | `16 / 0` |
| `FAM_C_SYNTH_YES_510690_2324606` | `C` | Oura IPO Closing Market Cap | `5.8 bps` | `NEAR_ARB_WITHIN_THRESHOLD` | `2 / 220` |
| `FAM_A_BUY_MERGE_1029715` | `A` | Will Trump recognize Somaliland before 2027? | `10.0 bps` | `NEAR_ARB_WITHIN_THRESHOLD` | `16 / 0` |
| `FAM_A_BUY_MERGE_1090000` | `A` | New Coronavirus Pandemic in 2026? | `10.0 bps` | `NEAR_ARB_WITHIN_THRESHOLD` | `15 / 0` |
| `FAM_A_BUY_MERGE_1098291` | `A` | Will Nicolás Maduro be sentenced to between 40 a | `10.0 bps` | `NEAR_ARB_WITHIN_THRESHOLD` | `8 / 6` |
| `FAM_A_BUY_MERGE_1107381` | `A` | US strike on Mexico by December 31? | `10.0 bps` | `NEAR_ARB_WITHIN_THRESHOLD` | `16 / 0` |
| `FAM_A_BUY_MERGE_1170144` | `A` | Will the US officially declare war on Iran by De | `10.0 bps` | `NEAR_ARB_WITHIN_THRESHOLD` | `16 / 0` |
| `FAM_A_BUY_MERGE_1709755` | `A` | Will Mohammed bin Salman cease to be the de fact | `10.0 bps` | `NEAR_ARB_WITHIN_THRESHOLD` | `16 / 0` |
| `FAM_A_BUY_MERGE_2374271` | `A` | Will Ukraine recapture Crimean territory by Dece | `10.0 bps` | `NEAR_ARB_WITHIN_THRESHOLD` | `16 / 0` |
| `FAM_A_BUY_MERGE_2412359` | `A` | Will North Korea recognize Israel by December 31 | `10.0 bps` | `NEAR_ARB_WITHIN_THRESHOLD` | `16 / 0` |

## 4. Strictly Segregated Economic Accounting & `$24.67/mo` VM Hurdle (`Section 12.3 & 19`)

> **Non-Conflation Invariant:** Simulated paper top-of-book numbers and forward shadow estimates are **strictly segregated** from realized on-chain `pUSD` wallet cash on `kraken-finland`.

| Metric | Column 1: Paper Theoretical (Unallocated L1) | Column 2: Realistic Forward Shadow (Depth-Walked, Post-Fee, Post-Latency) | Column 3: Verified Live Wallet Reality (`kraken-finland`) |
| :--- | ---: | ---: | ---: |
| **Liquid `pUSD` Wallet Cash** | `N/A (Paper)` | `$157.89` (Shadow Ref Budget) | **`$157.890651` (`$157.89`)** |
| **True Worst-Case Floor / Mark-to-Bid NAV** | `N/A` | `$157.89` | **`$269.83` / `$269.83`** |
| **Book Equity (incl. Frozen Disputed `KMIA`)** | `N/A` | `Forbidden for sizing (D-007)` | **`$269.83` (`$0.00` frozen `KMIA`)** |
| **Proven `CLASS A + B` Value (Unallocated Sum)** | `$0.0000` | `$0.0000` L2 / `$0.0000` Post-Latency | `N/A` |
| **Constrained Portfolio Net Value (`$157.89` Cap)** | `Unconstrained` | **`$0.0000` L2 / `$0.0000` Risk-Adj** | `0` new orders in Shadow Mode |
| **Verified Realized Pure-Riskless Cash P&L** | `$0.00` | `$0.00` (`Shadow != Cash`) | **`+$11.0406` (`147W / 5L`, `96.7%` WR)** |
| **Modeled Taker Fees / L2 Slippage / Unwind Bleed** | `$0.00` (Ignored in L1) | `$0.0000` / `$0.0000` / `$0.0000` | `$1.3304` historical realized fees |
| **Capital Efficiency (Non-Guaranteed Estimate)** | `N/A` | `0.00 bps/hr` (Est. `$0.0000/day`) | Hurdle: **`+2.17 bps/hr` (`$0.8223/day`)** |

### Infrastructure Breakeven Hurdle (`$24.67/month` = `$0.8223/day` = `$0.0343/hr`)

- At **`$157.89`** liquid `pUSD`, covering the `$24.67/month` Finland VM requires **`+2.17 bps/hr`** (`+52.08 bps/day`) continuously deployed; at **`$500.00`** NAV, the hurdle drops `3.2x` to **`+0.69 bps/hr`**.
- Current snapshot constrained shadow portfolio velocity estimate: **`0.00 bps/hr`** (`Covers VM hurdle on this snapshot = False`, daily delta vs `$0.8223/day` hurdle: `$-0.8223/day`).

## 5. Top Verified Executable Opportunities (`CLASS_A` & `CLASS_B`)

- **`0` strictly positive post-fee L2 `CLASS_A/B` opportunities** at the exact polled millisecond snapshot (all tight spreads after Polymarket's V2 `p*(1-p)` dynamic taker fee curve were negative net or below `$1.00` marketable floor and were captured in `DormantOpportunityStore` rather than falsely promoted).

## 6. Multi-Cycle Operating Telemetry (`DISCOVERY_CYCLE` / `FAST_CYCLE` / `RESEARCH_CYCLE`)

| Cycle | Operating Cycle | UTC Timestamp | Wall (`s`) | RSS (`MiB`) | Fresh Books | Candidates | `A` | `B` | `C` | `D` | Active Dormant |
| ---: | :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `1172` | `DISCOVERY_CYCLE` | `2026-11-18T02:17:17Z` | `343.86s` | `129.2` | `1,461` | `1,114` | `0` | `0` | `129` | `100` | `1200` |
| `1173` | `FAST_CYCLE` | `2026-11-18T02:23:03Z` | `51.69s` | `130.7` | `898` | `780` | `0` | `0` | `54` | `46` | `1200` |
| `1174` | `DISCOVERY_CYCLE` | `2026-11-18T02:32:21Z` | `355.63s` | `129.7` | `1,544` | `1,091` | `0` | `0` | `144` | `109` | `1200` |
| `1175` | `FAST_CYCLE` | `2026-11-18T02:38:19Z` | `46.89s` | `129.7` | `850` | `622` | `0` | `0` | `42` | `46` | `1200` |
| `1176` | `DISCOVERY_CYCLE` | `2026-11-18T02:47:21Z` | `365.47s` | `127.9` | `1,439` | `1,073` | `0` | `0` | `85` | `126` | `1200` |
| `1177` | `FAST_CYCLE` | `2026-11-18T02:53:28Z` | `43.21s` | `129.1` | `803` | `712` | `0` | `0` | `48` | `79` | `1200` |
| `1178` | `DISCOVERY_CYCLE` | `2026-11-18T03:02:22Z` | `346.05s` | `126.8` | `1,452` | `933` | `0` | `0` | `70` | `124` | `1200` |
| `1179` | `FAST_CYCLE` | `2026-11-18T03:08:09Z` | `48.98s` | `128.3` | `876` | `687` | `0` | `0` | `33` | `36` | `1200` |
| `1180` | `DISCOVERY_CYCLE` | `2026-11-18T03:17:18Z` | `301.00s` | `127.9` | `1,480` | `1,153` | `0` | `0` | `66` | `137` | `1200` |
| `1181` | `FAST_CYCLE` | `2026-11-18T03:22:21Z` | `27.81s` | `127.9` | `797` | `806` | `0` | `0` | `29` | `50` | `1200` |

