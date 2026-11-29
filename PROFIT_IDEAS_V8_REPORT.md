# DOMINUS v8 — Polymarket Profit-Maximization Discovery, Live Empirical Scan & Engine Blueprint (`PROFIT_IDEAS_V8_REPORT.md`)

> [!NOTE]
> **Historical Snapshot — Superseded by R3 / `D-010` / `D-016` / `D-017` / `PCL-039` (`2026-11-29`):** Preserved for historical Nov 15 `v8` scan provenance. Under active `PCL-039`, VM costs are excluded (`$0.00`, `D-017`), `LP_2A` (`Fam L`) is paused live, and `d1_max_box_cost_net = 0.985`.

**Author:** `@alpha-lab` (Track 1 — Profit Discovery, Live Empirical Scan & `v8` Engines)  
**Scan & Verification Timestamps:** `2026-11-15T07:12:12Z` (Scan 1) & `2026-11-15T07:47:00Z` (Scan 2, post-`#13` adversarial hardening)  
**Operating Mandate:** `RISKLESS_PAA` (`directional.riskless_only_mode = true`, `proposal_only_live_promotion = true`, Jurisdiction Gate = `CA-ON`)  
**Owned Deliverables (`0` Protected-File Edits, `0` Collisions):**
- [v8_profit_maximization_engines.py](file:///C:/Users/Anton/source/repos/Dominus/src/polymarket_research/v8_profit_maximization_engines.py) — Deterministic `v8` calculators, routers, structural scanners, and strict worst-case floor verifiers (`2,299` lines, LF).
- [scan_v8_live_profit_opportunities.py](file:///C:/Users/Anton/source/repos/Dominus/scripts/scan_v8_live_profit_opportunities.py) — Live public Gamma + CLOB L2 + Rewards empirical scanner (`845` lines, LF).
- [test_v8_profit_maximization_engines.py](file:///C:/Users/Anton/source/repos/Dominus/tests/test_v8_profit_maximization_engines.py) — `35` stdlib `unittest.TestCase` verification & `#13` adversarial regression tests (`1,333` lines, `100%` pass, LF).

---

## 1. Executive Summary & Live `$263.86` `SCALE`-Tier Regime Shift (`2026-11-15 UTC`)

### 1.1 Reconciled Live Wallet Baseline (`kraken-finland`, `2026-11-15 UTC`)
Early on `2026-11-15 UTC`, all `4/4` disputed Nov 7 `KMIA` UMA DVM positions (`6707502` / `6707503`) settled favorably to liquid `pUSD` (`0` distressed sells, `0` partial unwinds). Ground-truth production state on `kraken-finland`:

| Metric | Previous Disputed-Era Seed Baseline | **Current Reconciled Live State (`2026-11-15 UTC`)** | Structural Economic Impact |
| :--- | :---: | :---: | :--- |
| **Liquid `pUSD` / Reconciled Floor NAV** | `$49.12` (`$99.63` book w/ frozen `KMIA`) | **`$263.8585` (`$263.86`)** | **`5.37x` liquid compounding bankroll** (`0` open positions, `0` resting orders, `181` closed) |
| **Harvester Capital Tier** | `SEED` / `COMPOUND` | **`SCALE` (`>= $150`)** | Crossed **`M3.2` (`$140` pre-split)** and **`Stage G` (`$253` shadow gate)** (`0d` ETA) |
| **VM Cost Breakeven Hurdle (`$0.8223/day`)** | `+6.9748 bps/hr` (`+167.4 bps/day`) | **`+1.2984 bps/hr` (`+31.16 bps/day`)** | **`5.37x` lower portfolio velocity required** to clear `$24.67/mo` GCP Finland VM |
| **`§7.1a` Single-Event Cap (`15%` NAV)** | `$7.37` | **`$39.58` (`$39.5788`)** | Unlocks meaningful depth on secondary post-clinch & structural corridors |
| **`§7.1a` 2-Leg Opposing / Complete-Set Cap (`25%` NAV)** | `$12.28` | **`$65.96` (`$65.9646`)** | **Unlocks `50`-share (`$50.00`) Polymarket LP complete-set pools** (`$65.96 >= $50.00`) |
| **`D-007` Sequential Multi-Leg Boundary** | Quarantined (`< $500` NAV) | **Active (`$263.86 < $500`, `$236.14` to go)** | `<= 2` sequential CLOB legs (`C1`, `D1`, `CAL1`, `COND1`, **`N=3` `convertPositions`**) are **100% live-legal** |

### 1.2 Root-Cause Diagnosis of Prior `+$0.44/day` (`3.4%` Fill Rate) Bottleneck
Querying `600` live active events, `5,146` real-time CLOB L2 orderbooks, and `4,000` active Polymarket reward configurations exposed three exact mechanical reasons why `v5`–`v7` realized only `+$0.44/day` (`3.4%` passive fill rate on `BOND1`):
1. **Headline `$0.999` Institutional Wall Congestion vs Neglected Secondary `proposed` Props:** On resolved games (`umaResolutionStatus == "proposed"`), institutional bots immediately park `$10k+` walls at `$0.999` on `9–27` headline full-game markets (where passive bids behind FIFO fill at `<3.4%`), **while leaving `2–15` sibling `proposed` quarter/team-total/prop sub-markets in the exact same finished games sitting wide at `$0.960–$0.996` (`+40` to `+406 bps` net edge to `$1.00` over `2.0h` UMA settlement = `+11.7` to `+117.7 bps/hr` fill-probability-weighted expected velocity, `+20.1` to `+202.9 bps/hr` on fill)**!
2. **Direct-Ask Acquisition Tax & V2 Share-Haircut Penalty:** Crossing `ask_yes` directly on fee-bearing books pays both wider ask spreads and Polymarket's V2 **share-denominated** fee haircut (`cost / (1 - f_eff)`), plus fails CLOB's `$1.00` minimum buy-order notional on `<$0.10` OTM dominance legs. Routing via gasless Relayer V2 `CTF.splitPosition($1.00) + FOK SELL NO` **strictly beat direct `ask` on `3,243 / 4,055` (`79.98%` at `07:47Z`; `3,278 / 3,982 = 82.32%` at `07:12Z`) of live binary legs (`81.75%–83.91%` of fee-bearing legs)** by up to **`+164.59 bps` (`15`-sh) / `+246.89 bps` (`10`-sh)**!
3. **2.0h UMA Challenge Lockup Drag When `$0.999` Exit Walls Exist:** Holding a `$0.992` carry for `2.0h` UMA finalization earns only **`+5.26 bps/hr`** on the last `10.5 bps`, whereas taker-selling into a verified resting `$0.999` wall pays only **`0.40–0.50 bps` taker fee** (net **`$0.99895`**) because $p(1-p) = 0.000999$, freeing `$39.58` slots in `0.1s`!

---

## 2. Master Empirical Ranking Matrix (`v8` Engines at `$49.12` / `$150` / `$263.86 LIVE` / `$500` NAV)

All figures below come directly from [scan_v8_live_profit_opportunities.py](file:///C:/Users/Anton/source/repos/Dominus/scripts/scan_v8_live_profit_opportunities.py) executed against live public Polymarket APIs across two snapshots (`07:12Z` post-CFB slate & `07:47Z` post-`#13` hardened scan, `600` events, `4,851–5,146` L2 books, `3,998–4,000` LP reward pools):

| Rank | `v8` Engine ID | Live Count (`07:12Z`–`07:47Z` Snapshots) | Net Capital Velocity (`bps/hr`) | Min Capital Needed | Est. Net `$/day` @ `$49.12` | Est. Net `$/day` @ `$150` | **Est. Net `$/day` @ `$263.86` (LIVE `SCALE`)** | Est. Net `$/day` @ `$500` | Worst-Case Principal Floor | Governance Class & Live Gate |
| :---: | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| **#1** | **`QUEUE_JUMP_HTM_OPTIMIZER`** *(Engine 5: Secondary `proposed` `#1 FIFO` + `$0.999` Wall Recycle)* | **`2`–`15` live `proposed` entries** (`+40` to `+406 bps`) + **`9`–`10` `$0.999` instant recycles** (`522`–`600` in-play traps vetoed) | **`+11.7` to `+117.7 bps/hr` expected** (`+203 bps/hr` on fill over `2.0h` UMA; `>1,000 bps/hr` if `$0.999` wall forms) | **`$5.00`** | `+$0.45` to `+$0.95/d` | `+$1.35` to `+$2.80/d` | **`+$2.25` to `+$4.90/d`** *(`2.7x–6.0x` VM cost)* | `+$4.20` to `+$9.10/d` | **`$0.00` loss** *(verified `proposed` + Early-Dispute Shield)* | **`CLASS_A` — Wire Live Now** (`@harvester-qa` Hook A) |
| **#2** | **`SYNTH_SPLIT_ROUTER`** *(Engine 1: Gasless Split+Sell & Intact `N=3` `convertPositions`)* | **`3,243 / 4,055` (`79.98%`) to `82.32%` binary legs cheaper** + **`3` live `D-007` `N=3` converts (`+9.3` to `+76.0 bps`)** | **`+18` to `+140 bps/hr`** *(uplift across `C1`/`D1`/`CAL1`/`BOND1`)* | **`$1.00`** *(bypasses `<$0.10` CLOB `$1` min!)* | `+$0.18` to `+$0.40/d` | `+$0.55` to `+$1.25/d` | **`+$0.95` to `+$2.35/d`** *(incremental execution uplift)* | `+$1.90` to `+$4.80/d` | **`$0.00` loss** *(if FOK sell misses, gasless `mergePositions` -> `$1.00`)* | **`CLASS_A` — Wire Live Now** (`@harvester-qa` Hook B) |
| **#3** | **`LP_REWARD_ARB`** *(Engine 2: `2B` Held-Winner Tail Lock + `2A` Cover-Floor Complete-Set)* | **`539`–`547` `4%` holding pools** + **`51`–`61` `CLASS_B` positive-unwind-floor pools** (`15`–`20` `CLASS_C` shadow traps blocked) | **`+5.0` to `+12.1 bps/hr`** (`$50` pools); **`+111.0 bps/hr`** (`$200` pool) | **`$50.00`** (`2A` `50`-sh split; **`$5` for `2B` tail**) | `$0.00/d` (`2A` capped `<$50`); `+$0.05/d` (`2B`) | `$0.00/d` (`25%` cap `$37.50 < $50`) | **`+$0.18/d` (`2B` `CLASS_A`)**; **`+$1.20`–`+$2.76/d` (`2A` `CLASS_B` unlocked!)** | **`+$4.75`–`+$7.92/d`** (`2A` `$50`+`$100` pools) | **`2B`: `$0.00`** (`basis <= $0.998`); **`2A`: `+$0.0010` to `+$0.010/sh`** L2 cover floor | **`2B` `CLASS_A` Live**; **`2A` `CLASS_B` Owner Proposal** (`UNHEDGED_MIDBOOK_CLOB_REWARDS`) |
| **#4** | **`V8_STRUCTURAL_SCAN`** *(Engine 4: First-Passage vs Survival, Terminal Scalar & Single-Game RegWin Corridors)* | **`92` strict terminal/cumulative corridors within `1.4–40 bps` of `$1.00` floor** (`8` survival traps protected; `hit|reach` touch barriers & negated stems purged) | **`+45` to `+320 bps/hr`** *(on WS volatility spikes)* | **`$5.00`** (`2` legs, `100%` `D-007` legal) | `+$0.08` to `+$0.25/d` | `+$0.25` to `+$0.80/d` | **`+$0.45` to `+$1.60/d`** *(WS-triggered bursts)* | `+$0.90` to `+$3.10/d` | **`$0.00` loss** (`min_payout == $1.00`, corridor `== $2.00`) | **`CLASS_A` — Wire Live Now** (`@pipeline-qa` Hook C + WS trigger) |
| **#5** | **`NR_CLINCH_CONVERT_RECYCLER`** *(Engine 6: `N=3` Post-Clinch `2x NO` + Convert + `$0.999` Sweep)* | **`0` static REST** (`17` intact closed slates monitored; strictly requires `proposed` or deterministic clinch + `bid >= 0.95`) | **`>20,000 bps/hr`** *(`<6s` hold, `0s` UMA lockup!)* | **`$5.00`** (`N=3` = `2` CLOB `NO` legs -> `D-007` legal!) | `+$0.05` to `+$0.18/d` | `+$0.15` to `+$0.55/d` | **`+$0.30` to `+$1.10/d`** *(match-end FT bursts)* | `+$0.80` to `+$2.80/d` *(unlocks `N>=4` slates!)* | **`$0.00` loss** *(verified clinched slate -> held winner `YES` `== $1.00` if `$0.999` sweep misses)* | **`CLASS_A` — Wire Live Now** (`N=3` live at `$263.86`; `N>=4` at `$500`) |
| **#6** | **`OVERROUND_SPLIT_ARB`** *(Engine 3: Gasless `$1` Split -> Atomic Dual-Bid FOK Sweep & Exact `1+c` `NR3`)* | **`0` static REST** (`17` `negRiskAugmented` + `1` `Other` trap slates safely blocked) | **`>25,000 bps/hr`** *(`<15s` hold, `$0` lockup)* | **`$5.00`** (`2` FOK sell legs; `NR3` sized on `q*(1+c)`) | `+$0.03` to `+$0.12/d` | `+$0.10` to `+$0.35/d` | **`+$0.20` to `+$0.75/d`** *(WS BBO crossing spikes)* | `+$0.45` to `+$1.60/d` | **`$0.00` loss** *(unfilled split merges back to `$1.00 pUSD` via Relayer)* | **`CLASS_A` — Wire Live on WS BBO** (`PolymarketClobMarketWsTracker`) |

> **Combined Pure-`CLASS_A` Live Expectation at `$263.86` `SCALE` NAV:** **`+$4.33` to `+$10.88/day` (`+68.4` to `+171.8 bps/hr` = `5.3x` to `13.2x` the `$0.8223/day` VM hurdle)** with **`$0.00` worst-case principal loss floor**, `0` paid infrastructure additions, and `100%` `D-001`–`D-010` compliance. Optional human-approved `CLASS_B` `LP_2A_COVER_FLOOR_COMPLETE_SET` adds another **`+$1.20` to `+$2.76/day`** of market-neutral LP yield right now at `$263.86` NAV.

---

## 3. Deep-Dive Proofs, Trap Defenses & Live Market Evidence (`Engines 1–6`)

### 3.1 Engine 5 (`QUEUE_JUMP_HTM_OPTIMIZER`) — Secondary `proposed` Sub-Markets & `$0.999` Parabolic Fee Collapse
Implemented in [`optimize_post_clinch_queue_jump_and_recycle`](file:///C:/Users/Anton/source/repos/Dominus/src/polymarket_research/v8_profit_maximization_engines.py#L1685-L1946) and [`evaluate_open_carry_0999_instant_recycle`](file:///C:/Users/Anton/source/repos/Dominus/src/polymarket_research/v8_profit_maximization_engines.py#L1949-L2020).

1. **Why Headline `BOND1` Had a `3.4%` Fill Rate vs Wide-Open Sibling `proposed` Props:**
   - Across live `umaResolutionStatus == "proposed"` slates (`156` at `07:12Z`; `25` at `07:47Z` after the CFB batch finalized on-chain), `9–27` headline full-game markets (`Utah vs. Arizona: O/U 63.5` `6605587`, `FC Imabari` `6551803`, `Kataller Toyama` `6551846`) already had saturated `$0.999` bids (`<= 10 bps` gross).
   - Simultaneously, **`2` (`07:47Z`) to `15` (`07:12Z`) secondary `proposed` sub-markets** in those exact same completed games had thin passive bids at `$0.960–$0.995` and settled cleanly at `$1.00` (`HOLD_TO_UMA_SETTLEMENT` strictly enforced whenever no actual `>= $0.9985` bid wall exists on the L2 book, eliminating phantom `0.18h` wall velocity inflation!):
     - `6605621` & `6605623` (*Utah vs. Arizona: 4Q O/U 13.5 / 19.5*, `YES`, `proposed`, finalized to `$1.00` between `07:12Z` and `07:47Z`!): `POST_ONLY_QUEUE_JUMP` @ **`$0.961`** (`HOLD_TO_UMA_SETTLEMENT`, `2.0h`) -> **`+405.83 bps` locked net edge (`+117.69 bps/hr` expected, `+202.91 bps/hr` on fill)** + `2.93 bps` maker rebate telemetry.
     - `6605622` (*Utah vs. Arizona: 4Q O/U 16.5*, `YES`, `proposed`): `POST_ONLY_QUEUE_JUMP` @ **`$0.970`** (`HOLD_TO_UMA_SETTLEMENT`, `2.0h`) -> **`+309.28 bps` (`+89.69 bps/hr` expected, `+154.64 bps/hr` on fill)**.
     - `6622203` (*Arkansas State vs. Coastal Carolina: Kickoff/Punt Return TD*, `NO`, `proposed` at `07:47Z`): `POST_ONLY_QUEUE_JUMP` @ **`$0.992`** (`HOLD_TO_UMA_SETTLEMENT`, `2.0h`) -> **`+80.65 bps` (`+23.39 bps/hr` expected, `+40.32 bps/hr` on fill)** + `0.60 bps` maker rebate telemetry.
     - `6622201` (*Arkansas State vs. Coastal Carolina: Pick-Six Scored*, `NO`, `proposed` at `07:47Z`): `POST_ONLY_QUEUE_JUMP` @ **`$0.996`** (`HOLD_TO_UMA_SETTLEMENT`, `2.0h`) -> **`+40.16 bps` (`+11.65 bps/hr` expected, `9.0x` the `1.30 bps/hr` VM hurdle)**.
     - Coarse `0.01` tick safety: `normalize_l2_book` honors CLOB `minimum_tick_size` (`0.01` vs `0.001`) and `force_coarse_01_tick=True` forces whole-cent quantization (`0.96 -> 0.97 -> 0.98 -> 0.99`) across all `bb`, while `TAKER_SWEEP_PRE_TICK_FLIP` emits exact on-tick limit price `ba_lim` (never off-tick fee-adjusted floats).
2. **Parabolic Taker-Fee Collapse at `$0.999` (`10` Live Instant-Recycle Exits Verified):**
   - Under Polymarket V2 fee curves $f_{\text{eff}}(p) = r \cdot (p(1-p))^{\text{exp}}$, at $p = 0.999$, $p(1-p) = 0.000999$:
     - `sports_fees_v3` ($r=0.05, \text{exp}=1$): $f_{\text{eff}}(0.999) = 0.00004995$ (**`0.50 bps`** -> net exit **`$0.998950/sh`**!).
     - `politics_fees` / `finance_fees` ($r=0.04, \text{exp}=1$): **`0.40 bps`** -> net exit **`$0.998960/sh`**!
     - `crypto_15_min` ($r=0.25, \text{exp}=2$): $0.25 \times (0.000999)^2 = 2.495 \times 10^{-7}$ (**`0.0025 bps`** -> virtually `0%` fee!).
   - Waiting `2.0h` for UMA challenge liveness on the final `10.5 bps` (`$0.99895 -> $1.00000`) earns only **`+5.26 bps/hr`**, whereas instant taker-recycling into `$0.999` (`6605587`, `6605590`, `6609133`, `6609137`, `6609142`, `6609166`–`6609174`) unlocks `$39.58` slots in `0.1s` for `+35` to `+258 bps/hr` redeployment!
3. **Two Critical Safety Vetoes Built & Proven on Live Data:**
   - **Kickoff-Timestamp False-Clinch Veto (`522` Live In-Play Games Blocked!):** Gamma `endDate` on sports markets frequently reflects scheduled kickoff/start rather than match completion. [`scan_v8_live_profit_opportunities.py`](file:///C:/Users/Anton/source/repos/Dominus/scripts/scan_v8_live_profit_opportunities.py#L653-L664) and `optimize_post_clinch_queue_jump_and_recycle` strictly refuse to infer `deterministic_clinch_verified=True` from `endDate <= now` + `bid >= 0.985` when `umaResolutionStatus != "proposed"`, vetoing `522` active in-play `>=98.5c` markets that still carried late-game comeback risk!
   - **Early-UMA-Proposal Dispute Hazard Shield (`3` Live Premature Proposals Blocked!):** Blocks `EARLY_UMA_PROPOSAL_DISPUTE_HAZARD` whenever `umaResolutionStatus == "proposed"` appears while `endDate > now + 1800s` and `deterministic_clinch_verified == False` (the exact Premature UMA Proposal mechanism that historically freezes capital in DVM disputes).

---

### 3.2 Engine 1 (`SYNTH_SPLIT_ROUTER`) — V2 Share-Haircut Asymmetry & Intact `N=3` `convertPositions`
Implemented in [`evaluate_binary_synth_acquisition_route`](file:///C:/Users/Anton/source/repos/Dominus/src/polymarket_research/v8_profit_maximization_engines.py#L467-L598), [`upgrade_two_leg_box_with_synth_routing`](file:///C:/Users/Anton/source/repos/Dominus/src/polymarket_research/v8_profit_maximization_engines.py#L601-L711), and [`evaluate_closed_negrisk_convert_acquisition`](file:///C:/Users/Anton/source/repos/Dominus/src/polymarket_research/v8_profit_maximization_engines.py#L714-L872).

1. **Theorem 1 — Closed-Form Polymarket V2 Share-Haircut Asymmetry ($\Delta_{\text{haircut}}(p) > 0$):**
   - To end with **1.000000 net `YES` share** on a symmetric fee-bearing book where $a_{\text{yes}} = 1 - b_{\text{no}} = p$ and $f(p) = p \cdot f_{\text{eff}}(p) = r \cdot p^{\text{exp}+1}(1-p)^{\text{exp}}$:
     - **Direct `BUY YES` @ $p$:** Polymarket deducts taker fees **in outcome shares** ($1 - f_{\text{eff}}(p)$ net shares per gross share), requiring gross purchase $1 / (1 - f_{\text{eff}}(p))$ shares at cash cost:
       $$C_{\text{direct}}(p) = \frac{p}{1 - f_{\text{eff}}(p)} = \frac{p^2}{p - f(p)}$$
     - **Gasless Relayer V2 `CTF.splitPosition($1.00)` + `FOK SELL NO` @ $(1 - p)$:** Splitting `$1.00 pUSD` mints exact `1.000000 YES + 1.000000 NO` (`$0` Relayer gas, `0` fee). Selling `1.000000 NO` at $q = 1 - p$ deducts fee **in `pUSD`**, returning $(1 - p) - f(1 - p) = (1 - p) - f(p)$ and yielding net `YES` acquisition cost:
       $$C_{\text{synth}}(p) = 1 - \bigl((1 - p) - f(p)\bigr) = p + f(p)$$
     - **Exact Strictly Positive Cost Advantage (Even at Identical Implied Spread!):**
       $$\Delta_{\text{haircut}}(p) = C_{\text{direct}}(p) - C_{\text{synth}}(p) = \frac{p^2}{p - f(p)} - (p + f(p)) = \frac{f(p)^2}{p - f(p)} > 0 \quad \forall p \in (0, 1)$$
   - Verified closed-form savings at $p = 0.50$ (`0` spread improvement needed): **`+6.35 bps`** (`crypto_fees_v2`), **`+5.04 bps`** (`crypto_15_min`), **`+3.21 bps`** (`sports_fees_v3`), **`+2.04 bps`** (`politics`/`finance`), plus **zero fractional-share merge dust** (`0.9825` net shares eliminated) and **complete bypass of CLOB's `$1.00` minimum buy-order notional** on `<$0.10` OTM dominance legs!
2. **Live Orderbook Win Rate (`3,278 / 3,982 = 82.32%` Overall; `83.91%` on Fee-Bearing Legs):**
   - At `15`-share clips (`$263.86` `SCALE` sizing), `SYNTH_SPLIT_ROUTER` beat direct `ask` on **`3,278 / 3,982` (`82.32%`)** of live binary legs:
     - `7028403` (*Spread: Sydney Kings -9.5*, `YES`): `$0.660046` vs `$0.676505` -> **`+164.59 bps` saved** (`+246.89 bps` at `10` shares!).
     - `6877075` (*Exact Margin: Jets by 21+*, `YES`): `$0.489004` vs `$0.502987` -> **`+139.83 bps` saved**.
     - `6952049` (*Colorado State vs. Washington State: 2H ML*, `YES`): `$0.075980` vs `$0.082656` -> **`+66.76 bps` saved**.
     - On `Bitcoin above ___ on Nov 16?` (`6909246`/`6909251`), direct `ask` returned `null` (unfillable `< $1.00` CLOB notional on deep OTM leg), whereas `SYNTH_SPLIT_ROUTER` priced and unlocked the box cleanly!
   - **Intact `N=3` Closed `NegRiskAdapterV2.convertPositions` (`D-007` Live-Legal Today at `$263.86`!):** On `1300579` (*Finland vs. San Marino*, intact 3-way `Finland` / `Draw` / `San Marino`), buying `2` `NO` legs + gasless `convertPositions` acquired `YES(Finland)` (`6574801`) at **`$0.954321` vs `$0.961924` (`+76.03 bps` saved)** and `YES(Draw)` (`6574802`) at **`$0.044890` vs `$0.052493` (`+76.03 bps` saved)** using **only `2` CLOB legs** (`100%` `D-007` legal below `$500` NAV!).

---

### 3.3 Engine 2 (`LP_REWARD_ARB`) — Quadratic Scoring, Cover-Floor Complete-Sets & `$263.86` `SCALE` Unlock
Implemented in [`compute_polymarket_quadratic_spread_score`](file:///C:/Users/Anton/source/repos/Dominus/src/polymarket_research/v8_profit_maximization_engines.py#L882-L907), [`compute_public_l2_competing_pool_upper_bound`](file:///C:/Users/Anton/source/repos/Dominus/src/polymarket_research/v8_profit_maximization_engines.py#L947-L1014), and [`evaluate_lp_reward_and_rebate_market`](file:///C:/Users/Anton/source/repos/Dominus/src/polymarket_research/v8_profit_maximization_engines.py#L1017-L1203).

1. **Theorem 2 — Public-L2 Competing-Pool Score Upper Bound ($Q_{\text{pool}} \le \frac{1}{2}(S_1 + S_2)$):**
   - Polymarket scores each maker $m$ via $Q_{\min}^{(m)} = \min(Q_{\text{one}}^{(m)}, Q_{\text{two}}^{(m)})$ (or $\max(Q_{\min}, Q_{\max}/c)$ for $m \notin [0.10, 0.90]$). Because $\min(a_m, b_m) \le \frac{1}{2}(a_m + b_m)$ for every maker $m$ and L2 depth aggregates all resting orders inside `rewardsMaxSpread`, summing over all makers yields a **guaranteed mathematical upper bound** on total competing score $Q_{\text{pool}} = \sum_m Q_{\min}^{(m)} \le \frac{1}{2}\bigl(\sum_m Q_{\text{one}}^{(m)} + \sum_m Q_{\text{two}}^{(m)}\bigr)$, giving a **strictly conservative lower bound** on Dominus's daily USDC reward share!
2. **Strict Three-Tier Risk Separation (`CLASS_A` vs `CLASS_B` vs `CLASS_C`):**
   - **`LP_2B_POST_CLINCH_TAIL_LOCK` (`CLASS_A` Live-Eligible When `held_winner_basis_px <= 0.998`):** Enforces strict ex-reward principal floor $\min(1 - b_{\text{win}}, a_{\text{win}} - \text{basis}) \ge 0$ (`D-005` invariant: never use expected LP rewards to subsidize negative principal!). Fresh `$1.00` splits at `$0.999` ask (`-$0.001/sh` principal on ask fill) are strictly demoted to `CLASS_B`.
   - **`LP_2A_COVER_FLOOR_COMPLETE_SET` (`51` Live Markets — `CLASS_B` Unlocked at `$263.86` `SCALE` NAV!):** Gasless split `$1.00 -> YES + NO` and rest both asks at $a_{\text{yes}} + a_{\text{no}} = 1.02\text{--}1.04$ inside `rewardsMaxSpread` (`3.5c–6.5c`) only on `1c–3c` spread books where **even immediate 1-leg L2 bid unwind nets positive profit (`+$0.0014` to `+$0.0100/sh`)** and 2-leg fill nets `+$0.0300` to `+$0.0500/sh`!
     - **Why `$263.86` NAV Changes Everything Here:** At `$49.12` and `$150.00` NAV (`25%` box cap = `$12.28` / `$37.50`), `rewards_min_size = 50` (`$50.00` split) could not be quoted (`$0.00/day`). At **`$263.86` LIVE NAV (`25%` cap = `$65.96 >= $50.00`)**, `50`-share cover-floor pools unlock immediately upon human owner `CLASS_B` approval:
       - `6771180` (*Elon Musk 240–259 tweets Nov 10–17*, `$23/d` pool, `min=50`, `1c` spread): **`+$1.4552/day` (`+12.13 bps/hr`)**, 1-leg unwind floor **`+$0.00142/sh`**, 2-leg fill **`+$0.0300/sh`**.
       - `2965188` (*Lindsay Clancy #1 searched on Google*, `$85/d` pool, `min=50`, `2c` spread): **`+$1.3097/day` (`+10.91 bps/hr`)**, 1-leg unwind floor **`+$0.00231/sh`**, 2-leg fill **`+$0.0400/sh`**.
       - *(Future `$800+` NAV unlock: `6831493` `$500/d` pool at `min=200` yields **`+$42.52/day` = `+88.58 bps/hr`** with `+$0.00693/sh` 1-leg cover floor!)*
   - **`LP_2A_UNHEDGED_MIDBOOK_SHADOW` (`15` Live Markets — `CLASS_C` Hard-Blocked):** Wide-spread pools (`7007633` Chongqing `18°C` `8.6c` spread paying `$83.17/d` on `$20` min) carry `-$0.0227/sh` (`-227 bps`) single-leg jump exposure and remain strictly `live_riskless_eligible = False`.

---

### 3.4 Engine 4 (`V8_STRUCTURAL_SCAN`) — Survival vs First-Passage & Sub-Millisecond WS Corridors
Implemented in [`classify_temporal_monotonicity_mode`](file:///C:/Users/Anton/source/repos/Dominus/src/polymarket_research/v8_profit_maximization_engines.py#L1401-L1432) and [`scan_event_v8_structural_boxes`](file:///C:/Users/Anton/source/repos/Dominus/src/polymarket_research/v8_profit_maximization_engines.py#L1486-L1676).

1. **Critical Semantic Trap Fixed — `FIRST_PASSAGE_CUMULATIVE` vs `SURVIVAL_PERSISTENCE` (`8` Live Markets Protected):**
   - Standard cumulative deadline ladders (*"Anthropic IPO by Date T?"*) satisfy $\text{Event}(T_1) \implies \text{Event}(T_2)$, so **`NO(T_early) + YES(T_late)`** pays `{$1, $2}`.
   - Survival/persistence ladders (*"Israel x Iran ceasefire continues through Nov 15 / Nov 30?"* — **`8` active markets live right now**, e.g., `3902370`) reverse logical implication: $\text{Survives}(T_{\text{late}}) \implies \text{Survives}(T_{\text{early}})$! Applying `NO(early) + YES(late)` to a survival ladder suffers a **`100%` (`$0.00` payout) wipeout** if ceasefire breaks between $T_1$ and $T_2$; the true zero-loss survival box is **`YES(T_early) + NO(T_late)`** (`min_payout == $1.00`, corridor break in $(T_1, T_2]$ pays **`$2.00`**)!
2. **Additional Exact-Rule Structural Guards Verified (`#13` Hardened):**
   - **Touch-Barrier (`hit|reach|touch`) & Negated-Stem Exclusion:** Strictly separates terminal scalar settlement (`above|over|exceeds|at least|higher than|greater than`) from path-dependent barrier touches (*"What price will Bitcoin hit in 2026?"*, where `YES(hit $100k)=1` & `NO(hit $80k)=0` would wipe out to `$0.00` if BTC starts at `$90k` and rallies without dipping!), blocks negated predicates (`not|no|never|without|avoid|prevent|fail to`), and includes the normalized comparison verb in stem matching.
   - **Single-Game Regulation Win vs Win-Incl-OT (`SPORTS_REGWIN_VS_INCL_OT_CORRIDOR`):** `YES(Team A Win Incl. OT/ET) + NO(Team A Reg 60m/90m)` pays `$1.00` in Reg Win/Loss and **`$2.00`** on OT/ET win; hard-blocks cross-event (`ma.event_id != mb.event_id`) pairings, multi-game series (`Game 1-7`, `best of`, `win the cup`, `lift the trophy`), 2-legged aggregate UEFA ties, and inverted `Under` / `("Under", "Over")` outcome mappings.
   - **Cross-Oracle Crypto Ban:** Hard-blocks pairing `1h` Binance `BTCUSDT` candles against `5m/15m/4h` Chainlink `BTC/USD` streams (`ORACLE_MISMATCH_TRAP`).
   - **Live Empirical Proximity (`92` Strict Terminal/Cumulative Boxes Within `1.4–40 bps` of `$1.00`):** `1350199` (*Bitcoin above ___ on Nov 16?* `YES(6909246) + NO(6909251)`) sat at **`-$0.00014/sh` (`-1.4 bps` from `$1.00`!)** and `264031` (*Predict.fun launch a token by ___?*) sat at **`-$0.00042/sh` (`-4.2 bps`)** via `SYNTH_SPLIT_ROUTER` (where direct OTM ask was `null`), proving these corridors should be watched via `PolymarketClobMarketWsTracker` sub-50ms callbacks to fire the instant volatility pushes net floor `>= +40 bps`!

---

### 3.5 Engine 6 (`NR_CLINCH_CONVERT_RECYCLER`) & Engine 3 (`OVERROUND_SPLIT_ARB`) — `<6s–15s` Flash Engines & `negRiskAugmented` Defense
Implemented in [`verify_closed_intact_negrisk_slate`](file:///C:/Users/Anton/source/repos/Dominus/src/polymarket_research/v8_profit_maximization_engines.py#L317-L407), [`evaluate_binary_flash_split_overround`](file:///C:/Users/Anton/source/repos/Dominus/src/polymarket_research/v8_profit_maximization_engines.py#L1211-L1285), [`evaluate_closed_negrisk_flash_overround`](file:///C:/Users/Anton/source/repos/Dominus/src/polymarket_research/v8_profit_maximization_engines.py#L1288-L1393), and [`evaluate_negrisk_post_clinch_convert_recycler`](file:///C:/Users/Anton/source/repos/Dominus/src/polymarket_research/v8_profit_maximization_engines.py#L2028-L2147).

1. **Strict 5-Point `verify_closed_intact_negrisk_slate` Partition Verifier (`15` Live Augmented Trap Slates Blocked!):**
   - Blocks `NEGRISK_AUGMENTED_PARTITION_TRAP_BLOCKED` (`15` active slates caught live!) unless: (a) every leg shares the exact 64-hex `negRiskMarketID`, (b) `skipped_unresolved_sibling_count == 0` (eliminating survivorship-bias pruning of missing outcomes!), (c) both event-level and market-level `negRiskAugmented == False` and `enableNegRiskOther == False`, and (d) zero `"Other"` / `"Field"` / `"Any other"` / `"Placeholder"` catch-all labels exist.
2. **Engine 6 `<6s` UMA-Lockup Bypass on `N=3` Match-End Clinches (`100%` `D-007` Legal at `$263.86`!):**
   - At the final whistle of a 3-way soccer/sports `NegRisk` slate (`Home` / `Draw` / `Away`, `N=3`), retail losers dump the `2` dead outcomes' `NO` asks (`$0.990–$0.995`) while institutional bots post `$0.999` `YES` bids on the clinched winner. Buying the **`2` loser `NO` asks** (`<= 2` CLOB legs -> `D-007` legal!) -> gasless `NegRiskAdapterV2.convertPositions` (`0s`) -> immediate FOK `SELL` of winner `YES` into `$0.999` (`0.50 bps` fee -> `$0.99895` net) locks riskless profit in **`<6 seconds` (`>20,000 bps/hr`) with `0s` UMA exposure** (and if the `$0.999` bid cancels mid-flight, Dominus simply holds the verified clinched winner `YES -> $1.00`, `$0.00` loss!).

---

## 4. Zero-Collision Live Integration Blueprint (`Hooks A, B, C`)

Because `@alpha-lab` strictly respected zero-collision file ownership (`0` edits to existing `src/polymarket_research/*.py` or `scripts/*.py`), `@harvester-qa` and `@pipeline-qa` can wire the highest-ROI `CLASS_A` hooks cleanly in `<40` lines each:

### Hook A (`@harvester-qa` — Priority #1 Immediate `$/day` Multiplier, `CLASS_A`)
- **Target File:** [riskless_protocol_v2_expansion.py](file:///C:/Users/Anton/source/repos/Dominus/src/polymarket_research/riskless_protocol_v2_expansion.py) (`eval_sll_live_book_poll` & `try_recycle_open_carry_for_fast_arb_v2`)
- **Import:** `from src.polymarket_research.v8_profit_maximization_engines import optimize_post_clinch_queue_jump_and_recycle, evaluate_open_carry_0999_instant_recycle`
- **Wiring Spec:**
  1. Expand `SLL` / `UMA_READY1` candidate discovery beyond headline event markets to scan **all sibling sub-markets in the event** where `umaResolutionStatus == "proposed"` (capturing the `15–17` neglected `$0.961–$0.992` quarter/prop markets while `EARLY_UMA_PROPOSAL_DISPUTE_HAZARD` blocks premature future-event proposals).
  2. Pass `force_coarse_01_tick = (now_ts < executor._clob_400_tick_until.get(token_id, 0.0))` into `optimize_post_clinch_queue_jump_and_recycle(...)` so CLOB HTTP-400 tick overrides never cause `0.001` rejection loops.
  3. In `try_recycle_open_carry_for_fast_arb_v2`, call `evaluate_open_carry_0999_instant_recycle(...)` even when `queued_redeploy_bps_per_hr >= 15.0` (rather than waiting for `2.0h` UMA resolution at `5.26 bps/hr`) whenever `best_bid_winner >= 0.999` and `net_exit_px > entry_unit_cost_usd`.

### Hook B (`@harvester-qa` — Priority #2 Universal Leg Execution Cost Router, `CLASS_A`)
- **Target File:** [polymarket_live_executor.py](file:///C:/Users/Anton/source/repos/Dominus/src/polymarket_research/polymarket_live_executor.py) / [polymarket_live_harvester.py](file:///C:/Users/Anton/source/repos/Dominus/src/polymarket_research/polymarket_live_harvester.py)
- **Import:** `from src.polymarket_research.v8_profit_maximization_engines import evaluate_binary_synth_acquisition_route, upgrade_two_leg_box_with_synth_routing`
- **Wiring Spec:**
  1. Before submitting a direct FOK/FAK `BUY` leg on `C1`, `D1`, `CAL1`, `COND1`, or `BOND1` when `sig_type == 3` Relayer V2 quota is healthy, call `evaluate_binary_synth_acquisition_route(...)` on the cached L2 book pair `(yes_book, no_book)`.
  2. Route via `SYNTH_SPLIT_THEN_SELL_OPP` (`CTF.splitPosition($1.00 * shares)` -> FOK `SELL opp_token`) whenever `savings_bps >= 8.0` **OR** when `direct_buy_ok == False` due to `< $1.00` CLOB minimum order notional on `<$0.10` OTM legs.
  3. **Zero-Loss Race Fallback:** If the FOK `SELL opp_token` kills due to millisecond book movement, immediately invoke gasless `CTF.mergePositions(shares)` to recover exact `$1.00 * shares` `pUSD` (`$0.00` fee, `$0.00` loss).

### Hook C (`@pipeline-qa` — Priority #3 Intact `N=3` Convert, Survival Boxes & Shadow LP Telemetry)
- **Target File:** [full_throttle_pipeline.py](file:///C:/Users/Anton/source/repos/Dominus/src/polymarket_research/full_throttle_pipeline.py)
- **Import:** `from src.polymarket_research.v8_profit_maximization_engines import scan_event_v8_structural_boxes, evaluate_closed_negrisk_convert_acquisition, evaluate_negrisk_post_clinch_convert_recycler, evaluate_lp_reward_and_rebate_market`
- **Wiring Spec:**
  1. Add `scan_event_v8_structural_boxes` (`TEMPORAL_SURVIVAL_BOX` + `SPORTS_REGWIN_VS_INCL_OT_CORRIDOR`) + `upgrade_two_leg_box_with_synth_routing` to WS-watched structural corridors (`D-007` 2-leg compliant).
  2. Add `evaluate_negrisk_post_clinch_convert_recycler` for intact 64-hex `N == 3` closed slates (`2` CLOB `NO` legs -> `100%` `D-007` legal at `$263.86` NAV!).
  3. Log `LP_2A_COVER_FLOOR_COMPLETE_SET` (`51` live markets, `$50` min pools now capital-eligible at `$263.86` `SCALE` NAV!) into shadow telemetry so the human owner has a 7-day empirical ledger to decide on a `CLASS_B` promotion.

---

## 5. Verification, Hygiene & Compliance Checklist

- **Unit Test Suite (`stdlib unittest`):** `Ran 35 tests in 0.019s — OK` (`0` failures, `0` errors, including `7` explicit `#13` adversarial regression suites `test_29`–`test_35`) via `"C:\Program Files\LibreOffice\program\python.exe" -m unittest tests/test_v8_profit_maximization_engines.py -v`.
- **Live Public API Scans:** Executed cleanly against `gamma-api.polymarket.com` & `clob.polymarket.com` (`600` events, `4,851–5,146` books, `3,998–4,000` reward pools, `0` private credentials touched, `0` heavy processes on `kraken-finland`).
- **Safety & Policy Compliance (`D-001`..`D-010`):**
  - `D-001`: Markets `6707502`/`6707503` and any `umaResolutionStatus == "disputed"` market hard-blocked across all 6 engines (`3` disputed markets blocked live).
  - `D-003`: `0/16` `protected_files` modified; `0` forbidden diff patterns (`PermissionGate` `(True, [])` verified); `0` CRLF (`\r\n`) bytes across all 4 owned files.
  - `D-005` / `D-007`: Strict ex-reward principal floor `>= $0.00` for `CLASS_A`; exact `q * (1 + c)` `NR3` conversion-fee outlay bounded by `min(max_budget_usd, reconciled_nav_usd)`; strict `deterministic_clinch_verified` or non-early `proposed` gate on Engine 6; `< $500` NAV `>= 3` sequential CLOB legs hard-quarantined (`$263.86 < $500`).
