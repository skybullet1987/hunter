# DOMINUS — RISKLESS FULL THROTTLE: Live Universe, Shadow & Economic Dashboard

- **Generated At (UTC):** `2026-11-16T00:55:45Z`
- **Active Operating Mode:** `MODE_2_SHADOW` (`Jurisdiction Gate = CA-ON`, `MODE_3_LIVE Hard-Locked = True`, `0` private keys read, `0` live orders placed)
- **Campaign Execution Telemetry:** `10` cycles (`DISCOVERY_CYCLE, FAST_CYCLE, DISCOVERY_CYCLE, FAST_CYCLE, DISCOVERY_CYCLE, FAST_CYCLE, DISCOVERY_CYCLE, FAST_CYCLE, DISCOVERY_CYCLE, FAST_CYCLE`), Campaign Wall Time `507.16s`, Full-Universe Gamma `/events/keyset` Sweep `328.40s`, Avg `FAST_CYCLE` `53.73s`, In-Memory Listing-to-Eval Latency `57879.3 ms`
- **Swapless Host Safety (`D-010`):** Peak RSS **`235.14 MiB`** (`<= 180.0 MiB` budget OK: `False`)
- **Integrated Peer Tracks:** `discovery=True`, `math_verifier=True`, `proposition_graph=True`, `complete_negrisk=True`, `logical_specialized=True`, `micro_portfolio=True`

## 1. Universe, Order-Book & Relationship Graph Coverage (`Section 12.1`)

| Coverage Dimension | Live Empirical Value | Notes / Protocol Detail |
| :--- | ---: | :--- |
| **Total Observable Active Events** | **`19,075`** | Untruncated Gamma `/events/keyset?active=true&closed=false&after_cursor=...` |
| **Total Child Markets in Active Events / Active Unclosed** | **`328,233` / `166,027`** | 100% retained in discovery census (`CLOSED_OR_ARCHIVED` sibling slots accounted explicitly) |
| **Order-Book Enabled Markets (`enableOrderBook=true`)** | **`165,973`** | `54` markets skipped with explicit `ORDERBOOK_DISABLED` code |
| **Tradable CLOB Outcome Token IDs** | **`331,858`** | Distinct ERC-1155 CTF `YES` / `NO` token IDs |
| **Standard `negRisk` vs `negRiskAugmented` Events** | **`5,508` / `1,831`** | Augmented placeholder/`Other` slates strictly guarded against false partition proofs |
| **Fee-Curve Enabled Markets (`feesEnabled=true`)** | **`164,879`** | Priced via exact Protocol V2 `p*(1-p)` share-haircut schedule (`feeSchedule.{rate,exponent}`) |
| **Proposition Graph Edges (`Total` / `Cross-Market`)** | **`6,734` / `4,080`** | `OFFICIAL_CONTRACTUAL=2,921`, `VERIFIED_MATHEMATICAL=405`, `SUSPECTED=3,348`, `STATISTICAL=60` |
| **Verified Multi-Market Connected Components** | **`85`** | Pruned `O(m log m)` components preventing blind `O(N^2)` combinatorial scans |
| **Fresh L2 Order-Book Markets / Tokens (Latest Cycle)** | **`438` / `873`** | Total batched `/books` token polls across campaign: `14,092` |
| **Portfolio Holdings (`Recyclable` / `D-001 Frozen KMIA`)** | **`0` / `0`** | 0 disputed positions remaining (`$0.00` frozen) |

### Explicit Machine-Readable Eligibility & Skip Accounting

| Skip / Quarantine Code | Market Count | Handling Rule |
| :--- | ---: | :--- |
| `COLD_LAYER_AWAITING_ROTATION` | `165,535` | Retained in discovery registry; excluded from `CLASS_A/B` live promotion |
| `CLOSED_OR_ARCHIVED` | `162,206` | Retained in discovery registry; excluded from `CLASS_A/B` live promotion |
| `AUGMENTED_PLACEHOLDER_OUTCOME` | `861` | Retained in discovery registry; excluded from `CLASS_A/B` live promotion |
| `UMA_DISPUTED_QUARANTINED` | `127` | Retained in discovery registry; excluded from `CLASS_A/B` live promotion |
| `ORDERBOOK_DISABLED` | `54` | Retained in discovery registry; excluded from `CLASS_A/B` live promotion |
| `MISSING_TOKEN_IDS` | `44` | Retained in discovery registry; excluded from `CLASS_A/B` live promotion |
| `ZERO_RESTING_DEPTH` | `0` | Retained in discovery registry; excluded from `CLASS_A/B` live promotion |

## 2. Opportunity Families `A..N` Coverage & 5-Tier Proof Breakdown (`Section 12.2`)

- **Total Candidates Structured & Verified (Latest Cycle):** `892` (`Mathematically Proven CLASS A + B = 0`, `CLASS_A = 0`, `CLASS_B = 0`, `CLASS_C = 50`, `CLASS_D Rule-Rejected = 91`, `CLASS_E No-Arb/Shallow = 751`)
- **Rule-Mismatch Traps Prevented (`90m vs OT`, `Timezone`, `Touch vs Close`, `Converse`):** **`428`**
- **`D-007` `< $500` NAV Sequential `>= 3`-Leg Quarantined Bundles:** **`17`**

| Family | Opportunity Family Description | Structures / Markets Inspected | Emitted | `CLASS_A` | `CLASS_B` | `CLASS_C` | `CLASS_D` | `CLASS_E` | Dormant Near-Miss |
| :---: | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **`A`** | Binary YES/NO Complete-Set Arbitrage (Buy-Merge & Split-Sell) | `600` | `292` | `0` | `0` | `0` | `0` | `292` | `292` |
| **`B`** | Multi-Outcome Exhaustive Set Arbitrage | `33` | `11` | `0` | `0` | `0` | `11` | `0` | `0` |
| **`C`** | Negative-Risk Adapter Conversion & Slate Arbitrage | `28` | `28` | `0` | `0` | `0` | `28` | `0` | `0` |
| **`D`** | Cross-Market Logical Implication & Subset Arbitrage | `164` | `1` | `0` | `0` | `0` | `0` | `1` | `0` |
| **`E`** | Temporal & Deadline Monotonicity Arbitrage | `54` | `54` | `0` | `0` | `0` | `9` | `45` | `12` |
| **`F`** | Price-Threshold & Strike-Ladder Dominance Arbitrage | `10` | `10` | `0` | `0` | `0` | `10` | `0` | `0` |
| **`G`** | Sports Outcome Structure & Advancement Arbitrage | `241` | `241` | `0` | `0` | `0` | `6` | `235` | `5` |
| **`H`** | Weather & Measurable-Event Bracket Arbitrage | `0` | `0` | `0` | `0` | `0` | `0` | `0` | `0` |
| **`I`** | Duplicated & Near-Duplicated Cross-Event Market Arbitrage | `57` | `57` | `0` | `0` | `0` | `25` | `32` | `0` |
| **`J`** | Portfolio Inventory Completion & Split/Merge Recycling | `4` | `0` | `0` | `0` | `0` | `0` | `0` | `0` |
| **`K`** | Near-Resolution & UMA Optimistic Oracle Carry | `438` | `38` | `0` | `0` | `8` | `0` | `30` | `30` |
| **`L`** | Maker/Taker Fee Asymmetry & Passive Box Completion | `438` | `50` | `0` | `0` | `42` | `0` | `8` | `0` |
| **`M`** | Multi-Leg Constrained Component & Portfolio Arbitrage | `220` | `6` | `0` | `0` | `0` | `2` | `4` | `4` |
| **`N`** | Newly Discovered Structures & Protocol Edge Scanner | `2,406` | `104` | `0` | `0` | `0` | `0` | `104` | `104` |

## 3. Multi-Cycle Persistence, Forward `t -> t+1` Validation & Dormant Store

- **Persistence Across Cycles:** `858` unique candidates tracked, `0` unique proven `CLASS_A/B` arbs, `0` persisted `>= 2` cycles (avg observed lifetime `0.00s`).
- **Non-Hindsight Forward Snapshot Validation (`Cycle t -> Cycle t+1`):** `0` tickets re-evaluated on next live `/books` poll, `0` survived (`N/A (awaiting multi-cycle)`), post-delay validated net PnL **`$0.0000`**.
- **`DormantOpportunityStore` (`dormant_opportunities.json`):** **`1200`** active near-miss / shallow-depth structures retained (`<= 50 bps`: `1037`, `<= 150 bps`: `1200`, book-shift rescans triggered: `10238`, promoted to executable: `9`).
- **`HedgedMakerShadowQuoter` (`Family L` `0 bps` `postOnly` + `15%–25%` Rebate Shadow, Strictly Segregated from Locked Cash):** `0` active resting quotes (`3` posted, `0` hedged fills, `0` adverse-jump unwinds, ex-rebate net shadow PnL `$0.0000`, est. maker rebate `$0.0000`).
- **`HarvesterCandidateBridge` (`d1_live_box_candidates.jsonl` Single-Authority Bridge + JIT `/books` Re-Verify):** `Enabled=True`, `EmittedThisCycle=3` (`TakerBoxes=0`, `MakerLocks=3`), `JITReverified=8`, `JITDecayedBlocked=0`, `CampaignTotalEmitted=8`, `DedupeSuppressed=0`.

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
| **Liquid `pUSD` Wallet Cash** | `N/A (Paper)` | `$263.94` (Shadow Ref Budget) | **`$263.941518` (`$263.94`)** |
| **True Worst-Case Floor / Mark-to-Bid NAV** | `N/A` | `$263.94` | **`$263.94` / `$263.94`** |
| **Book Equity (incl. Frozen Disputed `KMIA`)** | `N/A` | `Forbidden for sizing (D-007)` | **`$263.94` (`$0.00` frozen `KMIA`)** |
| **Proven `CLASS A + B` Value (Unallocated Sum)** | `$0.0000` | `$0.0000` L2 / `$0.0000` Post-Latency | `N/A` |
| **Constrained Portfolio Net Value (`$263.94` Cap)** | `Unconstrained` | **`$0.0000` L2 / `$0.0000` Risk-Adj** | `0` new orders in Shadow Mode |
| **Verified Realized Pure-Riskless Cash P&L** | `$0.00` | `$0.00` (`Shadow != Cash`) | **`+$18.2381` (`113W / 3L`, `97.4%` WR)** |
| **Modeled Taker Fees / L2 Slippage / Unwind Bleed** | `$0.00` (Ignored in L1) | `$0.0000` / `$0.0000` / `$0.0000` | `$0.5844` historical realized fees |
| **Capital Efficiency (Non-Guaranteed Estimate)** | `N/A` | `0.00 bps/hr` (Est. `$0.0000/day`) | Hurdle: **`+1.30 bps/hr` (`$0.8223/day`)** |

### Infrastructure Breakeven Hurdle (`$24.67/month` = `$0.8223/day` = `$0.0343/hr`)

- At **`$263.94`** liquid `pUSD`, covering the `$24.67/month` Finland VM requires **`+1.30 bps/hr`** (`+31.16 bps/day`) continuously deployed; at **`$500.00`** NAV, the hurdle drops `1.9x` to **`+0.69 bps/hr`**.
- Current snapshot constrained shadow portfolio velocity estimate: **`0.00 bps/hr`** (`Covers VM hurdle on this snapshot = False`, daily delta vs `$0.8223/day` hurdle: `$-0.8223/day`).

## 5. Top Verified Executable Opportunities (`CLASS_A` & `CLASS_B`)

- **`0` strictly positive post-fee L2 `CLASS_A/B` opportunities** at the exact polled millisecond snapshot (all tight spreads after Polymarket's V2 `p*(1-p)` dynamic taker fee curve were negative net or below `$1.00` marketable floor and were captured in `DormantOpportunityStore` rather than falsely promoted).

## 6. Multi-Cycle Operating Telemetry (`DISCOVERY_CYCLE` / `FAST_CYCLE` / `RESEARCH_CYCLE`)

| Cycle | Operating Cycle | UTC Timestamp | Wall (`s`) | RSS (`MiB`) | Fresh Books | Candidates | `A` | `B` | `C` | `D` | Active Dormant |
| ---: | :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `770` | `DISCOVERY_CYCLE` | `2026-11-15T23:32:18Z` | `327.07s` | `130.3` | `1,476` | `1,015` | `0` | `0` | `73` | `120` | `1200` |
| `771` | `FAST_CYCLE` | `2026-11-15T23:37:47Z` | `50.78s` | `134.7` | `881` | `846` | `0` | `0` | `59` | `34` | `1200` |
| `772` | `DISCOVERY_CYCLE` | `2026-11-15T23:47:17Z` | `406.09s` | `132.6` | `1,522` | `1,076` | `0` | `0` | `96` | `98` | `1200` |
| `773` | `FAST_CYCLE` | `2026-11-15T23:54:04Z` | `48.99s` | `134.0` | `852` | `799` | `0` | `0` | `49` | `33` | `1200` |
| `774` | `DISCOVERY_CYCLE` | `2026-11-16T00:02:19Z` | `367.23s` | `128.6` | `1,468` | `1,008` | `0` | `0` | `90` | `88` | `1200` |
| `775` | `FAST_CYCLE` | `2026-11-16T00:08:28Z` | `47.98s` | `130.6` | `843` | `628` | `0` | `0` | `40` | `49` | `1200` |
| `776` | `DISCOVERY_CYCLE` | `2026-11-16T00:17:17Z` | `362.32s` | `129.1` | `1,447` | `1,263` | `0` | `0` | `81` | `76` | `1200` |
| `777` | `FAST_CYCLE` | `2026-11-16T00:23:21Z` | `59.71s` | `130.2` | `843` | `759` | `0` | `0` | `39` | `34` | `1200` |
| `778` | `DISCOVERY_CYCLE` | `2026-11-16T00:47:18Z` | `443.29s` | `127.6` | `1,466` | `1,194` | `0` | `0` | `84` | `90` | `1200` |
| `779` | `FAST_CYCLE` | `2026-11-16T00:54:43Z` | `61.17s` | `128.6` | `873` | `892` | `0` | `0` | `50` | `91` | `1200` |

