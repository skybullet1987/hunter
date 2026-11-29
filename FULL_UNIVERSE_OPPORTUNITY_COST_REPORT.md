# DOMINUS v6.0 — Full-Universe Coverage & Opportunity-Cost Report (`FULL_UNIVERSE_OPPORTUNITY_COST_REPORT.md`)

> [!NOTE]
> **Historical Snapshot — Superseded by R3 / `D-010` / `D-016` / `D-017` / `PCL-039` (`2026-11-29`):** Preserved for historical Nov 11 audit provenance. Under active `PCL-039` / R3 policy, VM infrastructure costs are excluded (`$0.00`) from net P&L and hurdles, `<1 MB` bundle caps are retired (`D-016`), and local stdlib `unittest` (`D-010`) governs QA.

**Campaign:** DOMINUS Restriction Register v6.0 Reassessment  
**Timestamp:** `2026-11-11 UTC`  
**Empirical Telemetry Sources:** [dashboard_latest.json](file:///C:/Users/Anton/source/repos/Dominus/data/full_throttle/pipeline/dashboard_latest.json), [scans_ab_c_j/scan_summary.json](file:///C:/Users/Anton/source/repos/Dominus/data/full_throttle/scans_ab_c_j/scan_summary.json), [scans_d_to_i/scan_summary.json](file:///C:/Users/Anton/source/repos/Dominus/data/full_throttle/scans_d_to_i/scan_summary.json), [PROJECT_STATE.md](file:///C:/Users/Anton/source/repos/Dominus/PROJECT_STATE.md), and [run_v6_counterfactual_opportunity_audit.py](file:///C:/Users/Anton/source/repos/Dominus/scripts/run_v6_counterfactual_opportunity_audit.py)

---

## 1. Strict Separation of Realized, Observed Shadow & Simulated Counterfactual Results

Per Prompt §1, §3, and §8, DOMINUS v6.0 enforces an ironclad boundary between **Measured Realized On-Chain Results**, **Observed Live Orderbook Telemetry**, and **Counterfactual Simulated Opportunity Estimates**:

| Evidence Tier | Exact Scope | Authoritative Numbers (`2026-11-11 UTC`) |
| :--- | :--- | :--- |
| **Tier 1 — Measured Realized On-Chain Ledger (`LIVE`)** | Actual filled CLOB & CTF transactions on Funder `0x013A...F4e9` (`136` closed records + `4` frozen `KMIA`) | • **`79` Pure-Riskless Filled Trades:** **`79W / 0L` (`100.0%` WR), `+$18.246110` net P&L** (`$0.5825` fees; `+$6.7334` net after `14d` `$11.5127` fixed VM burn).<br>• **`41` Retired Pre-Lock Directional/Lattice Trades:** `30W / 11L`, **`-$73.3385` net P&L** (hard-disabled under `R-39`).<br>• **`4` Disputed `KMIA` Nov 7 Positions:** **`$50.51` cost basis frozen** (`$0.1390` bid; `$48.695132` free `pUSD` cash). |
| **Tier 2 — Observed Full-Universe Live Orderbook Scans (`RESEARCH` / `SHADOW`)** | Unfiltered Gamma + CLOB L2 snapshots across `100%` of Polymarket (`data/full_throttle/`) | • **`19,187` observable events / `375,355` observable markets** (`174,343` closed/archived; **`201,012` active unclosed markets**; `200,958` orderbook-enabled; **`401,828` outcome tokens**).<br>• **Fee Split:** **`199,841` dynamic-fee markets (`99.42%`)** vs **`1,144`–`1,171` zero-fee markets (`0.58%`)**.<br>• **NegRisk Split:** `6,274` NegRisk events (`4,448` closed-slate vs `1,826` `negRiskAugmented` `Other`-placeholder events).<br>• **UMA Status:** `200,074` `none`, `761` `proposed` (`BOND1` universe), `123` `disputed` (quarantined).<br>• **Observed Spreads:** `73` gross-positive top-of-book binary/NegRisk structures, **`3` live L2-executable `CLASS_B` cross-market/duplicate arbs** (`scans_d_to_i`), **`756` `CLASS_C` structured carries**, **`1,474` dormant near-arbs within `0–50 bps`** (`3,733` within `50–250 bps`), and **`78,696` rule-mismatch false-arb traps prevented**! |
| **Tier 3 — Counterfactual Simulated Opportunity Cost (`MODEL`)** | Deterministic before/after runs of `simulate_legacy_v5_cliff_allocator` vs `DynamicMarginalCapitalAllocator` (`run_v6_counterfactual_opportunity_audit.py`) | • **`$48.70` Cash Batch:** Legacy v5 `$0.1635` -> v6.0 **`$0.5392` (`+$0.3757` / `+229.8%` uplift)**.<br>• **`$99.21` Post-`KMIA` Par Batch:** Legacy v5 `$0.1848` -> v6.0 **`$0.9401` (`+$0.7553` / `+408.8%` uplift)**.<br>• **`$253.00` Stage G Batch:** Legacy v5 `$0.2496` -> v6.0 **`$0.9401` (`+$0.6905` / `+276.7%` uplift)**.<br>• **`$500.00` Multi-Leg Batch:** Legacy v5 `$0.2690` -> v6.0 **`$1.1761` (`+$0.9071` / `+337.2%` uplift)**. |

---

## 2. Full-Universe Coverage Expansion: Before v6.0 vs. After v6.0

| Universe Segment | Active Markets | Legacy v5 Coverage | v6.0 `RESEARCH` Coverage | v6.0 `SHADOW` Coverage | v6.0 `LIVE` Eligibility |
| :--- | :---: | :--- | :---: | :---: | :--- |
| **Zero-Fee Binary & Closed NegRisk (`feesEnabled=False`)** | `1,171` (`0.6%`) | Covered (unless `>24h` cliff or `alpha124` cold-boot!) | **`100%`** | **`100%`** | **Admitted** (`CLASS_A` / `<=2`-leg `CLASS_B`, `MRNV > 0`). |
| **Dynamic-Fee Markets (`13` V2 Schedules, `feesEnabled=True`)** | **`199,841` (`99.4%`)** | **Mostly Excluded** (`CAL1`/`COND1` `fee_rate > 0` banned; binary scanners filtered `feesEnabled=False`) | **`100%`** | **`100%`** (exact 13-schedule share-haircut `R-23`) | **Admitted** whenever V2 fee-adjusted `min_state_net_payoff_usd > 0` (`R-02` / `R-23`). |
| **Cross-Market Implication, Calendar & Duplicate Pairs (`Families D–I`)** | `2,053` paired structures (`80,749` raw pairs) | Excluded unless hardcoded `D1` sleeve name (`R-02`) | **`100%`** (`78,696` tagged `CLASS_D` rule-mismatch) | **`100%`** (`3` `CLASS_B` + `756` `CLASS_C` simulated) | **Admitted** for `CLASS_A/B` `<=2`-leg proven pairs (`R-02`). |
| **Maturities `> 24.0h` (When Cash Is Idle)** | `~165,000+` | **Rejected** (`R-09`/`R-43` `24h` cliff), *except* `DOMINANCE` `720h` bug! | **`100%`** | **`100%`** | **Dynamically Priced** (`MRNV > 0` vs $\lambda_{\text{cap}}(u, r_{\text{disp}})$). |
| **Sequential `>= 3`-Leg Multi-Outcome Slates** | `4,448` closed NegRisk events | **Suppressed** below `$500` (`R-40`) | **`100%`** | **`100%`** (with partial-fill EV haircut `R-24`) | Quarantined `< $500` unless atomic on-chain / inventory-covered (`D-007`). |
| **`negRiskAugmented` Placeholder Outcomes** | `2,118` tokens (`1,826` events) | Mixed / ad-hoc | **`100%` Inspected** (`CLASS_D`) | **Quarantined** (`CLASS_D`) | **Hard-Blocked** (`R-02` / `R-36` — genuine mutable-slate risk). |
| **UMA-Disputed Markets (Incl. 4 `KMIA` Positions)** | `123` markets | `KMIA` frozen (`D-001`) | **Read-Only** | **Quarantined** (`0` orders) | **Hard-Blocked** (`D-001` / `R-44`). |

---

## 3. Per-Restriction Opportunity-Cost Decomposition (`Measured` vs. `Counterfactual`)

| Restriction Group | Measured Historical / Realized Wallet Impact | Counterfactual Simulated Opportunity Cost / Value Protected | v6.0 Disposition |
| :--- | :--- | :--- | :--- |
| **`R-01` (Static `$62`/`$30` Ruin Floor)** | `$0.00` realized blackout yet (masked by `$50.51` `KMIA` book value). | Prevents `100%` post-`KMIA` blackout (`-$1.30..-$3.80/day` simulated) AND stops real execution bugs `12x` faster (`$0.75`/`$1.50` vs `$18.70` drop). | **Replaced** by `LossCauseAwareCapitalController`. |
| **`R-02` & `R-23` (Sleeve Allowlists & Fee Ban)** | `0` live `CAL1`/`COND1`/`FT_I` fills on `99.4%` dynamic-fee universe; `$0.5825` realized fees on `79` trades. | **`+$0.1872/batch` simulated RNV** at `$48.70` (`+$0.3900/batch` at `$99.21+`) from fee-bearing proven `CAL1` + `FT_I` pairs; unlocks `199,841` markets in `RESEARCH`/`SHADOW`. | **Replaced** by mathematical state-space proof + 13-schedule V2 fee/lot engine. |
| **`R-03` (`alpha124` Cold-Boot LKG Wipeout)** | Verified `cycles == 0` `84`-key zeroed state in `data/polymarket/alpha124_shadow_state.json`. | Prevents `$0.50–$3.50` missed arb EV per shadow-daemon restart recovery window (`2–12h`). | **Repaired** (`stage_c_zero_loss_velocity.py:754-795` + decoupled fresh state check). |
| **`R-04` & `R-41` (Concentration Cap)** | Pre-cap `KMIA` cluster froze **`$50.51` (`50.9%` of equity)** in 1 weather event! | `CWCE` caps future single-cluster freeze at **`$7.33` (`15%`)** while unlocking **`+$0.0954/clip` (`+200.4%`)** more mergeable `C1` profit than a crude notional cap. | **Replaced** by multi-cluster `CWCE`. |
| **`R-09` & `R-43` (Velocity Cliffs & `DOMINANCE` Trap)** | **`107` live `INSUFFICIENT_BOX_COLLATERAL_HEADROOM` skips** recorded in `PROFIT_SCORECARD.md`. | Eliminates `720h` `0.04 bps/hr` `DOMINANCE` starvation trap + unlocks `25.5h` idle-cash `COND1` (`+$0.2088/batch` at `$48.70`), driving **`+229.8%` to `+408.8%` batch RNV uplift**! | **Replaced** by `DynamicMarginalCapitalAllocator`. |
| **`R-10` (Infra Double Counting & UTC Jump)** | **`$11.3670` double-counted VM drag** across `79` clips + `$11.2636` 14d horizon distortion. | Restores true marginal trading EV (`+$18.2461` marginal; `+$6.7334` full-cost net after `$11.5127` 14d VM). | **Repaired** (`reconcile_infrastructure_expenses` + staged `accountant.py` patch). |
| **`R-11` & `R-12` (v5.0 Misdiagnoses)** | `$0.00` loss. | Avoided **`-$6` to `-$18/mo`** self-inflicted `CAL1`/`W_PRUNE1` live bridge outage that v5.0's `R-11` flip would have caused! | **Retained intentionally** (`v5.0` error overturned). |
| **`R-21` (Split/Merge Wallet Capabilities)** | `8` realized `$0.00` flat merges on `sig_type=3 + CTF_V1_PUSD`. | `18s` (`0.005h`) gasless Relayer V2 merge delivers **`6,000x–24,000x` faster cash turnover** than holding `C1` to expiry; quarantines `LEGACY_USDCE` / `PositionManager V2` ABI gaps fail-closed. | **Implemented** (`validate_wallet_split_merge_capabilities`). |
| **`R-26`..`R-32` (External Legal & KYB)** | `$0.00` violation (`100%` compliant). | Saves **`$1,500–$5,000/yr`** negative-EV premature offshore entity burn below `$10,000` NAV while keeping `100%` authorized `RESEARCH`/`SHADOW` data live. | **Strictly Retained in `LIVE` / Decoupled from `RESEARCH` & `SHADOW`**. |
| **`R-33`..`R-38` (Zero-Trust & Double-Zero Safety)** | `$0.00` security/accounting loss; **`78,696` rule-mismatched false arbs blocked**! | Prevents **`-100%` principal loss** from Double-Zero rule mismatches, key exfiltration, or unmonitored emergency-stop orders (`R-08`). | **Retained at `100%` strength** (`0` weakening). |
| **`R-39` & `R-40` (`$150` Directional / `$500` Multi-Leg)** | Pre-lock `41` directional trades lost **`-$73.3385`**; `1` `KMIA` `>=3`-leg `UNWRESID` froze **`$16.83`**. | Unlocks **`+756` `CLASS_C` carries** & **`+67` `>=3`-leg slates** in `RESEARCH`/`SHADOW` today, while protecting `$48.70` `LIVE` cash until `$150`/`$500` + WFO/execution proof. | **Mode-Split** (`OPEN` in `RESEARCH`/`SHADOW`; `RETAINED` in `LIVE`). |
| **`R-42` (`168h` Clock vs. 5-Pillar Evidence)** | `$0.00` impact at `$48.70` cash. | Cuts validated venue canary wait by `~96–120h` (`48–72h` high-evidence proof vs `168h` arbitrary timer) while blocking `200h` `0`-trade false positives. | **Replaced** by 5-pillar `evaluate_evidence_based_venue_readiness`. |
| **`R-44` (`KMIA` `$50.51` Dispute)** | **`$50.51` cost basis frozen** (`$0.1390` bid). | Holding untouched (`D-001`) beats distressed sale whenever $P(\text{win}) > 0.344\%$ (**`+$18.0212` EV advantage** at `35%` DVM win prob). | **Quantified & Enforced (`HOLD_TOUCH_NOTHING_D001`)**. |
