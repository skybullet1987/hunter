# Dominus Pure-Riskless Multi-Platform Expansion: Ground-Truth Baseline & Master Deep Research Brief

**Generated:** 2026-11-08 UTC  
**Repository:** `Dominus` (`polymarket_live_harvester.py` + `polymarket_live_executor.py` + `alpha_124_shadow_daemon.py` + `stage_c_zero_loss_velocity.py`)  
**Mandate:** **100% Pure-Riskless / State-Super-Replicating Arbitrage ONLY** ($\min_{\omega \in \Omega} V_T(\omega) \ge \$1.00$ net of all fees, gas, commissions, and bridge costs — **ZERO** directional betting, **ZERO** unhedged market-making, **ZERO** cross-oracle basis gambles).

---

## How to Use This Document

1. **Attach this Markdown file** (`docs/CROSS_EXCHANGE_RISKLESS_PLATFORMS_DEEP_RESEARCH.md`) to **Gemini Deep Research**, **OpenAI Deep Research**, or **Claude Research** (or run inside Antigravity with `/boost`).
2. **Copy and paste Part II (Master Deep Research Prompt)** into the prompt box.
3. Because **Part I** gives the research agent our exact live Nov 8, 2026 system architecture, latency profile, 5 active pure-riskless engines, bankroll projections, and quarantined failure post-mortems, it will skip textbook fluff and deliver an institutional-grade **Global Venue Ranking, HFT Competition Audit, Trap Matrix, and Bankroll-Tiered Profit Roadmap**.

---

# PART I — Ground-Truth Summary: What We Have Right Now (`Nov 8, 2026`)

## 1. Live Production Infrastructure, Capital & Latency Baseline
* **Live Reconciled Equity:** **`$76.81` USD** (`$77.25` locked box payout floor) in `pUSD` / `USDC.e` on Polygon, operating in **`strict_pure_riskless_mode = true`** (`riskless_only_mode = true`, schema `v5.5.0`, projection model `v5.7.1_pure_riskless_5_engine_velocity`).
* **Unhedged Directional Quarantine:** All directional crypto taker/maker trades and unclinched 2-leg pre-splits (`strict_zero_legging_pre_split_lock = true`) are **hard-locked OFF**.
* **Compute Host (`quant-pipeline-finland`):** GCP `europe-north1-b` (Hamina, Finland), resized on Nov 7, 2026 to **`e2-custom-2-4096`** (`2` full `100%` sustained vCPUs + `4 GB` RAM, `~3.1–3.3 GB` RAM currently used across `11` systemd units).
* **Fixed Cloud Burn:** **`~CA$72/mo` (`~US$51/mo` $\approx$ `US$1.70/day`)** after Stage A1–A3 GCP billing cleanup.
* **Measured Execution Hot Path:**
  * Internal Python hot path: **`~0.58 ms` total** (`0.02 ms` `/dev/shm` + Unix socket IPC, `0.35 ms` qualification, `0.23 ms` pre-warmed EIP-712 `FastV2OrderSigner` + `PreSignedOrderLadderCache`).
  * Network RTT from Finland to Polymarket CLOB (`AWS eu-west-2` London behind Cloudflare): **`~48.4 ms` warm keep-alive**.
  * Live `POST /order` round-trip (`http_p50_ms`): **`72.39 ms`** (optimized down from `254.4 ms` via persistent session keep-alive + `1-RTT` fast cancel).
  * On-chain Polygon settlement reality: CLOB matches in `<15 ms`, but ERC-1155 batch mint/transfer takes **`2–8 seconds`** on Polygon before shares can be sold or merged; Relayer V2 provides gasless `mergePositions`, `splitPosition`, `convertPositions`, and post-resolution redemptions.

## 2. Our 5 Live Pure-Riskless Engines on Polymarket
1. **Engine 1 — Multi-Leg Dominance & Partition Boxes (`D1`, `COND1`, `CM_B3`, `SP1`, `ESPORTS1`, `RT_MONO1`):**
   * State-super-replicating baskets ($\min_{\omega} V_T(\omega) = \$1.00$ floor + `$2.00` middle corridor jackpots): `D1_SAME_ORACLE_DOMINANCE_BOX` (`35W / 0L`, `100%` WR), `D1_QUIET_BOOK_BOX` (`15W / 0L`, `100%` WR), `COND1_MACRO_PARTITION_BOX` (cumulative date deadlines), `CM_B3_PYTH_BARRIER_BOX` (`0%`-fee Pyth equity/commodity barriers), `ESPORTS1` BO3 intermission boxes, and scalar monotonicity ladders.
   * Protected by `hybrid_auto` **fragile-leg-first `FOK` routing**, an explicit **15-Leg Non-Atomic Basket State Machine** (`$0.50` unwind-bleed circuit breaker), and **SHA-256 Ancillary-Rules Drift Auto-Cancel (`<1s`)**.
2. **Engine 2 — Deterministic UMA / MOOV2 Resolution Carry + Zero-Loss Velocity Recycler (`BOND1` / `BOND2`):**
   * Buys `$0.95–$0.995` `0%`-fee shares after real-world outcomes have deterministically occurred (awaiting `2h` UMA Optimistic Oracle liveness finality).
   * Paired with **Stage C Zero-Loss Open-Carry Velocity Recycler**: when free cash `< $16.50` and a `>= 200 bps` box arrives with `>= 4.0x` higher `bps/hr`, liquidates slow carries strictly at tick-aligned `min_sell_px >= unit_breakeven + $0.001` (`net_pnl > $0.00` guaranteed on every recycled share).
3. **Engine 3 — WS Clinch Sniper & Zero-Loss Clinched Dead-Leg Split-to-Sell (`S2` / `W_PRUNE1` / `MKR_LOCK1`):**
   * Streams `450` tokens via 4-shard CLOB WS + airport METAR `T`-remarks + official sports scoreboards + Chainlink RTDS `60s`-TWAP.
   * When a `0%`-fee binary market is `100%` mathematically clinched (`p >= 0.9999`) and the dead (`$0.00`) leg still has bids `>= $0.008`, splits `$1.00 * Q -> Q WINNER + Q DEAD`, hits the dead-leg bid immediately, and locks `WINNER` at `<= $0.992` effective cost (or merges back to `$1.00 * Q` cash if raced — `$0.00` principal risk).
4. **Engine 4 — Complete-Set Merge Sweeper & Synthetic State-Space Maker (`V3` / `C1` / `ZEROFEE1`):**
   * Sweeps `0%`-fee mergeable complete sets (`>= 45 bps` net) into gasless Relayer V2 `mergePositions`, closed-partition (`aug=False`) `NegRiskAdapter` conversions, and **Continuous State-Space Implied Synthetic Maker Quotes** (`0%`-fee + `20%` crypto rebate `post_only=True` bids backed by `>= 4.0x` deep parent hedge asks + `< 350 ms` WS drift cancel shield).
5. **Engine 5 — Equity-Gated Dynamic Unlocks & Funnel Telemetry:**
   * Unlocks `MKR_REWARD_LOCKED_CARRY` at `$125` equity (`~Day 15`) and clinched/live-overround `PreSplitOverroundGun` at `$140` equity (`~Day 19`).
   * Logs 6-stage `opportunity_funnel.jsonl` + `competitor_decay_ms` (`<5 ms`, `5–15 ms`, `15–40 ms`, `>40 ms`) + reconciled wallet-to-wallet `Net Economic PnL`.

## 3. Our Current Polymarket-Only Growth & Capacity Ceiling (`live_daily_projections.json`)
* **Day 1 (`Nov 8`):** `$76.81` $\to$ `$79.44` `P50` (`+$2.63/d` gross | `+$0.93/d` net of GCP)
* **Day 15 (`Nov 22`):** `$125.48` `P50` (`+$3.96/d` gross — unlocks Tier 1)
* **Day 30 (`Dec 7`):** `$208.44` `P50` (`+$6.91/d` gross | `P75` `$390.49`)
* **Day 60:** `$497.10` `P50` (`+$11.25/d` gross)
* **Day 90 / 180 / 365:** `$847.66` (`+$12.07/d`) $\to$ `$2,074.96` (`+$14.43/d`) $\to$ **`$4,896.49` (`+$15.42/d` ceiling!)**
* **Core Bottleneck Motivating Multi-Platform Research:** From `48 ms` Finland on Polymarket alone, pure-riskless `P50` capture **plateaus around `~$12–$16/day`** once equity passes `$500–$1,000` because uncontested `>40 ms` boxes saturate in volume. Furthermore, compliance Gate 0 requires strict adherence to operator/entity jurisdiction rules across all venues.

## 4. Proven Failure Modes (Hard-Banned Across All Platforms)
1. **Cross-Oracle Basis Assumptions (`Binance BTCUSDT != Chainlink BTC/USD != Kalshi BRTI`):** Even `5–15 bps` USDT/USD or TWAP-window differences near a strike cause **Double-Zero Wipeouts** (both `YES` on Venue A and `NO` on Venue B settle to `$0.00`).
2. **Unanchored Passive Maker Legs (`ZERO_FEE_MAKER_ANCHOR`):** Resting Leg 1 passively on thin books without `>= 4x` live hedge depth + `<350 ms` drift cancel leads to 1-leg adverse pickoffs when breaking news sweeps both venues simultaneously.
3. **Augmented `NegRisk` `"Other"` / Placeholder Dilution & Rule Mismatches:** Sports Overtime vs. 90-min regulation, Tennis player retirement void vs. loss rules, and unnamed candidate additions turn "paper arbs" into `-100%` directional losses.

---

# PART II — Copy-Paste Master Deep Research Prompt

Copy everything inside the block below and run it in **Gemini Deep Research / OpenAI Deep Research / Claude Research** (attach this file if uploading externally):

```markdown
You are a Principal Quantitative Arbitrage Researcher, Prediction-Market & Betting-Exchange Microstructure Architect, and Cross-Venue Execution Lead.

I have provided our current production baseline (`Dominus`, as of November 2026):
- Live pure-riskless Python/asyncio execution stack running on GCP Finland (`48.4 ms` RTT to Polymarket London `eu-west-2`, `72.4 ms` `POST /order` p50, `0.23 ms` EIP-712 signing, `/dev/shm` IPC, gasless Polygon Relayer V2 `mergePositions` / `splitPosition` / `convertPositions`).
- Current seed bankroll: **`$76.81`** compounding strictly in **100% Pure-Riskless Mode** (`+$2.63/day` today -> `$208` at Day 30 -> `$497` at Day 60), where single-venue Finland pure-riskless Polymarket capture **plateaus around `~$12–$16/day`** once capital exceeds `$500–$1,000`.

### STRICT MANDATE — 100% PURE RISKLESS ONLY
I am **ONLY** interested in **mathematically riskless or state-by-state super-replicating mechanisms** where worst-case terminal (or instant-merge) payout across EVERY possible state of the world $\omega \in \Omega$ satisfies:
$$\min_{\omega \in \Omega} V_T(\omega) > \text{Total Cost} + \text{All Taker/Maker Fees} + \text{Winning-Leg Commissions} + \text{Gas} + \text{Amortized Bridge/FX Drag}$$
- **ZERO** directional trading, **ZERO** statistical/ML forecasting, **ZERO** unhedged market-making, and **ZERO** cross-oracle basis gambles (e.g., never treat `Binance BTCUSDT` and `Kalshi CF Benchmarks BRTI` as identical at the same strike!).

---

### YOUR DEEP RESEARCH MISSION

Conduct an exhaustive, evidence-backed late-2026 global investigation across **every programmatic prediction market, DeFi conditional-token CLOB, CFTC/regulated event-contract exchange, P2P sports/politics betting exchange, Asian sharp exchange aggregator, and synthetic crypto option/perp hedge venue** to determine **where and how to scale pure-riskless arbitrage from `$77 -> $1,000 -> $10,000 -> $100,000+`**.

Investigate at least the following universe — **plus any high-volume 2025–2026 platforms we missed** (e.g., Hyperliquid HIP-3 / event contracts, Monad/MegaETH/Solana/Base CLOBs, Robinhood/MIAX/CDNA rails):
1. **Web3 / Crypto CLOB & CTF Platforms:** Polymarket (Global & US/QCX), **Predict.fun** (BNB Chain + Binance Wallet + Venus collateral yield), **Limitless Exchange** (Base L2, `"isPolyArbitrage": true`, `takerDelayMs`), **Opinion (`opinion.trade`)** (BNB Chain), **SX Bet** (SX Rollup / Arbitrum Orbit), **Drift BET** (Solana DLOB + perp cross-margin), Myriad, Overtime/Thales, Azuro.
2. **Regulated Event Exchanges:** **Kalshi** (`AWS us-east-2` Ohio), **ForecastEx / Interactive Brokers** (interest-bearing Forecast Contracts), Crypto.com Derivatives North America (CDNA), Nadex, Railbird / DraftKings Predictions, FanDuel Predicts (CME).
3. **Global P2P Betting Exchanges & Broker Aggregators:** **Betfair Exchange** (`eu-west-1` Dublin), **Smarkets** (`eu-west-2` London), **Matchbook**, **Betdaq**, **Novig & ProphetX** (US `0%`-vig P2P order books), and **Sharp Exchange Aggregators** (Sportmarket / Mollybet / Vodds / Asianconnect API access).
4. **Synthetic Derivative Bounding Legs:** **Deribit** (`Equinix LD4` London), Binance/OKX/Bybit Options (using tight vertical call/put bull/bear spreads `[K - ΔK, K]` + perpetuals to construct super-replicating dominance boxes against mispriced prediction-market binary strikes).

---

### 6 SPECIFIC QUESTIONS YOU MUST ANSWER WITH HARD NUMBERS & CITATIONS

#### 1. Exhaustive Platform Microstructure & Verified Metrics Matrix (Late 2026)
Build a master comparison table covering the **Top 12–15 viable venues** with verified late-2025/2026 data (citing DeFiLlama, official API docs, fee schedules, and developer benchmarks — explicitly flag any uncertain number):
- **Real 24h & 30d Volume (`$`) + TVL + Typical L1/L2 Book Depth (`$`)** (distinguish wash/points-farmed volume from actionable resting liquidity!).
- **Exact Fee & Commission Equations:** Maker fee/rebate %, Taker fee curve (e.g., quadratic `p*(1-p)` vs flat vs price-scaled like Predict.fun `FeeModuleV2`), P2P **winning-leg net commission** (`2%–5%` + Betfair Premium Charge tiers), gas/relayer sponsorship, and **yield on locked collateral** (Predict.fun Venus APY, ForecastEx Fed-Funds coupon, Polymarket `4%` Holding / `Q_min` rewards, Drift lending yield).
- **Hidden Execution Speed Bumps & Lot Constraints:** Exact `takerDelayMs` (e.g., Limitless `250–1500 ms`), live in-play bet delays (Betfair `1–8s`, SX Bet, Novig), minimum order sizes (`shares` & `$`), batch settlement delays (`2–8s` Polygon vs Base `2s` vs BSC `0.75–3s` vs centralized instant net-margining).
- **Exact Origin Server Location / Cloud Region** (`AWS us-east-2`, `eu-west-2`, `eu-west-1`, `ap-northeast-1`, GCP, Cloudflare/CloudFront PoP behavior) + API protocol (`REST`, `WS`, `FIX`, `EIP-712`, `SDK`).
- **KYC, Entity & Geo-Compliance Gate:** Exact personal vs corporate KYB eligibility (US, Canada / Ontario `CA-ON`, EU, UK, offshore corporate entities like BVI/Cayman/Panama/UAE) — zero ToS-violating VPN/proxy workarounds.

#### 2. Catalog of 100% Pure-Riskless Mechanisms Per Platform (Intra-Venue vs. Cross-Venue)
Map exactly which pure-riskless mechanisms work on each venue and pair of venues:
- **A. Intra-Venue Instant-Recycle Arbitrage (`0` Cross-Exchange Lockup):** Complete-set `Split`/`Merge`, `NegRisk` `convertPositions`, multi-outcome Dutching (`sum(1/Odds_i) < 1`), Overbroke Lay books, and Betfair/Smarkets automated green-up.
- **B. Intra-Venue & Cross-Venue Dominance / Corridor Boxes (`$1.00` Floor + `$2.00` Middle Jackpot):** Same-oracle strike dominance (`K_1 < K_2`), calendar deadline dominance (`T_1 < T_2`), sports corridor boxes (`Favorite -X.5` + `Dog +Y.5` or `Over X.5` + `Under Y.5`), and Deribit vertical call-spread `[K_1, K_2]` vs Polymarket/Kalshi digital binary `> K_2` super-replication (write the exact option strike & fee math!).
- **C. Cross-Venue Passive `0%`-Maker -> Instant Taker Hedge (`Maker-Taker Arbitrage`):** Resting `0%`-fee + rebate limit orders on high-spread retail venues (Predict.fun, Limitless, Novig, Smarkets) anchored dynamically to deep reference books (Polymarket, Betfair, Kalshi, Deribit), firing an instant Taker hedge on fill.
- **D. Yield-Stacked Deterministic Resolution Carry (`BOND1` Cross-Venue):** Stacking Predict.fun Venus APY or ForecastEx ~4% coupon on top of near-clinched `$0.985 -> $1.00` contracts, plus on-demand clinched dead-leg split-to-sell.

#### 3. HFT & Bot Competition Forensics (Who You Fight & Millisecond Decay)
For each top venue, analyze the **actual adversarial landscape**:
- Who are the dominant market makers and arbitrageurs? (e.g., Susquehanna/SIG via PrivateLink on Kalshi & flagship Predict.fun; Starlizard/Tony Bloom/syndicates on Betfair; Hanson/Flow internal MM on Smarkets; points-farming Python bots on Limitless/Opinion).
- Estimate **typical arb lifespan (`competitor_decay_ms`)** across: (i) Intra-book Taker-Taker complete sets, (ii) Multi-leg corridor/dominance boxes, (iii) Cross-venue Maker->Taker spreads, and (iv) Post-clinch / oracle-finality locks.
- Explicitly identify the **"Softest High-Capacity Niches"** where a boutique 1-operator Python/`asyncio` system wins cleanly **without** `$10,000/mo` institutional PrivateLink or sub-millisecond FPGA/Rust colocation.

#### 4. The Cross-Venue "Fake Arbitrage" Trap & Rule-Mismatch Bible
Build a concrete **Resolution-Rule & Oracle Hazard Matrix** for the highest-volume cross-venue pairs (`Polymarket <-> Kalshi`, `Polymarket <-> Predict.fun`, `Polymarket <-> Limitless`, `Polymarket <-> Betfair/Smarkets/SX Bet`, `Polymarket <-> Deribit`):
- Sports traps: NBA/NFL Overtime included vs Regulation-only; Soccer 90m + injury time vs Extra Time/Penalties; Baseball listed pitchers / rain-shortened games; **Tennis player retirement rules** (First-set completed vs 1-ball played vs full match — famous #1 cause of Betfair cross-arb blowups!).
- Crypto & Macro traps: Exact settlement indices (`Binance BTCUSDT` 1m close vs `Chainlink BTC/USD 60s-TWAP` vs `CF Benchmarks BRTI` vs `Deribit BTC Index` `30m` delivery TWAP), time-zone cutoffs, government shutdown / CPI revision rules, and UMA governance dispute edge cases.
- How to enforce **100% programmatic rule-equivalence verification** (`rulesHash`, shared Chainlink stream IDs, or non-overlapping strike buffers `ΔK > max_basis_shock`) so double-zero risk is mathematically `0.00%`.

#### 5. Realistic Net Profit Projections (`P25 / P50 / P75` `$/day`) Across Bankroll Tiers
Model realistic **reconciled Net Profit (`$/day` and `%/month` AFTER all exchange fees, commissions, 1-leg unwind bleed, and cross-chain bridge costs; VM costs excluded per Requirement R3, and noting `D-013` now enforces 100% Polymarket focus in production)** across **6 capital stages**:
- **`$100` | `$500` | `$1,000` | `$5,000` | `$25,000` | `$100,000`**
- Compare **(1) Polymarket-Only** vs **(2) Polymarket + Best DeFi Pair (e.g., Predict.fun + Limitless/Opinion)** vs **(3) Polymarket + Kalshi / ForecastEx** vs **(4) Polymarket + Betfair/Smarkets/Deribit**.
- Show the **exact bankroll inflection point (`$X`)** where splitting capital onto a 2nd and 3rd exchange outperforms keeping 100% undivided on Polymarket (accounting for capital lockup until expiry when you cannot call cross-venue `mergePositions`!).

#### 6. Minimum-Cost Cloud Topology & Sequenced Engineering Roadmap
Given our current `quant-pipeline-finland` (`GCP europe-north1`, `48 ms` to London, `~115 ms` to US-East, `~240 ms` to Tokyo `ap-northeast-1`, `US$51/mo`):
- Design the **exact stage-by-stage VM & network topology** (when Finland alone is sufficient, when a `$7/mo` Tokyo `ap-northeast-1` execution/cancel relay is mandatory for Predict.fun, when a single `AWS eu-west-2` London / `<12 ms` EU box covers Polymarket + Smarkets + Betfair + Deribit simultaneously, and when `us-east-2` Ohio is needed for Kalshi).
- Deliver a **ranked 90-Day Build & Shadow-Validation Sequence** (`Rank #1 Venue` -> `Rank #2 Venue` -> `Rank #3 Venue`), specifying lines of code, required working capital per chain, automated EVM bridge rebalancing (`Relay.link` / `Across`), and exact **7-Day Shadow Graduation Gates** before risking `$1` of live capital.
```
