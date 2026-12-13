# Dominus Polymarket — Reconciled Day-by-Day Projections & Dual-Bucket Strategy Report (`v11.0` / `PCL-161`)

> [!IMPORTANT]
> **DOMINUS v11.0 Dual-Bucket Supersession (`2026-12-13 14:04 UTC`, `PCL-153`..`PCL-161`):** The legacy `Post-PCL-141` schedule below (`2026-12-11`, `$138.16` NAV) assumed `$6.30/day` from 22 promoted 2-leg `R0_*` maker-anchor boxes, `R0_44`, and `XM_PASSIVE`, which are **disabled under `POL-29` (`PCL-152`/`PCL-153`)**. Current authoritative projections live in `compute_v11_dual_bucket_projections()` ([polymarket_daily_projections.py](file:///C:/Users/Anton/source/repos/Dominus/scripts/polymarket_daily_projections.py)) anchored to reconciled **`$127.26` Book Equity / `$127.44` Mark-to-Bid NAV (`$116.47` liquid `pUSD`; `15W/0L = +$7.50` realized in first `14.1h` of `v11.0`)**:
> - **Bucket 1 (Deterministic Post-Clinch `R0` + Atomic `C1`/`NR2` + Guarded `D1` `1`-loss/`$2/d`):** `~0.15%–0.65%/day` (`$0.20–$0.85/d` at `$127` NAV).
> - **Bucket 2 (Positive-CLV `0%`-Fee Maker `T4C` `<=1.5d` + `T2C` `<=3.5d` + `T5G` `<=2.0d` w/ Binance 1m wick curve; `16%` NAV crypto net-delta scaling, `-5%` daily breaker, `10%/20%` HWM throttle):** Geometric `E[log(1+r)]` **`P25 ~1.2%/d` | `P50 ~3.3%/d` (`$250` ~21d, `$500` ~43d) | `P75 ~5.9%/d` (`$250` ~12d, `$500` ~23d)** — reaching **`5%–10%/d` on active vol slates (`P75`)** and lifting toward sustainable **`5%–7%+/d` steady-state (`P50`)** once `1–2` uncorrelated `POL-27` tracks (`T10A`, `T10C`, `T13A`, `T4B` maker-only) clear `>= 20` shadow clusters.

**Report Reconciled:** `2026-12-13 14:30 UTC` (Live Host: `kraken-finland`, `europe-north1-b`, `MemorySwapMax=0B`)  
**Projection Engine:** [polymarket_daily_projections.py](file:///C:/Users/Anton/source/repos/Dominus/scripts/polymarket_daily_projections.py) (`dominus_v11_dual_bucket_positive_clv_v1` + archived `post_pcl141_full_fleet_v1`, `0` VM deductions per `R3`)  
**Strategy Governance:** [polymarket_strategy_and_risk.json](file:///C:/Users/Anton/source/repos/Dominus/config/polymarket_strategy_and_risk.json) | **Charter:** [LIVE_TRADING_MANDATE.md](file:///C:/Users/Anton/source/repos/Dominus/LIVE_TRADING_MANDATE.md) | **Manual:** [AGENTS.md](file:///C:/Users/Anton/source/repos/Dominus/AGENTS.md) | **Ledger:** [POLICY_CHANGE_LEDGER.md](file:///C:/Users/Anton/source/repos/Dominus/POLICY_CHANGE_LEDGER.md) (`PCL-137`..`PCL-142`) | **Operator Brief:** [DAILY_COMMAND_CENTER_REPORT.md](file:///C:/Users/Anton/source/repos/Dominus/DAILY_COMMAND_CENTER_REPORT.md)

---

## 1. Authoritative Reconciled Capital Baseline & Intraday Post-Overhaul Validation (`2026-12-11 14:30 UTC`)

Per [LIVE_TRADING_MANDATE.md](file:///C:/Users/Anton/source/repos/Dominus/LIVE_TRADING_MANDATE.md) and [AGENTS.md](file:///C:/Users/Anton/source/repos/Dominus/AGENTS.md) (`D-001`, `D-007`, `D-010`, `D-013`, `R3`), all forward projections anchor strictly to **on-chain verified reconciled NAV** (`$138.16`) and segregate real wallet `pUSD` from non-cash `T1000` shadow benchmarks:

| Metric | Live Value (`2026-12-11 14:30 UTC`) | Notes & Accounting Scope |
| :--- | :--- | :--- |
| **Funder Beacon Proxy (`sig_type=3`)** | `0x013A2474454fBd8738cff6a7f204eF1bc377F4e9` | Polygon `pUSD` Safe (`accounting_ok = true`, `0` active disputes, `risk_halt = false`) |
| **Reconciled Account Equity / Floor NAV** | **`$138.1574` (`$138.16`)** | `$112.1098` wallet `pUSD` (`$63.04` free + `$49.07` backing `5` resting `0%`-fee maker orders) + `$26.0476` MTM across `6` open positions |
| **Active Capital Utilization (`14:30 UTC`)** | **`54.4%` (`$75.12` active)** | `$45.22` across `4` `BARBELL_R0_26_UFC_DIST_DOM` maker anchors + `$3.85` `T8D` + `$26.05` open inventory (up from `$0.00` resting `R0_*` at `05:45 UTC`) |
| **Intraday Post-Overhaul Pace (`05:45 -> 14:30 UTC`)** | **`+$3.4536` in `8.75h` (`+2.56%`)** | `$134.7038` -> `$138.1574` (**`+$9.47/day` / `+7.03%/day`** annualized 24h pace, directly inside the **`5%–10%+/day`** target band) |
| **Active Equity Tier & Pool Allocation** | **`HYPER_GROWTH`** (`$100 <= NAV < $250`) | `88.0%` dedicated Pure-R0 pool (`15% / 25% / 35%` `D-007` concentration ladder); `<= 45.0%` isolated non-R0 Barbell cap (`$7.50/day` UTC loss breaker) |
| **Cost Accounting Standard (`R3` / `D-017`)** | **`$0.00` VM cost excluded** | Hosting/VM expenses excluded permanently from trading P&L and hurdle calculations per Requirement `R3` |
| **Live Deployed Fleet (`PCL-137`..`PCL-141`)** | **`22` Promoted `R0_*` + Cross-Cond `R0_44` + Elastic `B3`/`CM_B3`/`SP3`/`SP1_NBA` + Vetted Barbell** | `LP_2A`, `S2`, Domain B, and negative-EV Barbell bleeders (`T2E`, `T4G`, `T5B`, `T5H`, `T9J`, `T2B`) strictly paused/quarantined |

---

## 2. Bottom-Up Daily Profit Attribution Across Deployed Live Engines (`$138.16` NAV Anchor)

Why legacy `v5.2` projections (`$2.62/day` = `1.90%/day`) severely understated current production capacity: `v5.2` modeled only legacy `BOND1`/`D1`/`C1` taker sweeps prior to `PCL-137`..`PCL-141`, omitting all `22` promoted `R0_01..R0_44` tournament tracks, cross-condition `R0_44` LP rewards, `<5s` `NegRiskAdapter.convertPositions(m=2)` cash recycling, elastic `3.0x`-trimmed `B3`/`CM_B3` passive maker boxes, and `0%`-fee `T4B` / delta-neutral smile rungs.

| Live Engine | Active Mechanisms (`PCL-137`..`PCL-141`) | Day-1 `P25` (`$/d` \| `%/d`) | **Day-1 `P50` Base (`$/d` \| `%/d`)** | Day-1 `P75` Active (`$/d` \| `%/d`) | L1/L2 Depth Cap (`P50`) |
| :--- | :--- | :---: | :---: | :---: | :---: |
| **1. `D1` WS/REST + Elastic `XM_PASSIVE` Boxes** | Sub-`30ms` `D1` + `0%`-fee maker `B3_BARRIER_MONO_BOX`, `CM_B3_PYTH_BARRIER_BOX` (`PCL-141` `floor(avail/3.0)` L2 auto-trim), pre-game `SP3` & `SP1_NBA` (`PCL-140` standing R0 gate) | `+$1.18` (`+0.85%`) | **`+$2.26/d` (`+1.64%/d`)** | `+$3.98` (`+2.88%`) | `$5.92/d` |
| **2. `22` Promoted `R0_01..R0_43` + `<5s` NegRisk Convert** | `R0_26` UFC `300s` in-place TTL renewal, fee-asymmetric midrange `0%`-fee maker leg (+`20%–25%` V2 rebates), `R0_39`/`R0_42` `<5s` `convertPositions(m=2)` + `$0.00`-cost free-tail `YES` asks, `R0_02` & `R0_16` | `+$1.14` (`+0.83%`) | **`+$2.18/d` (`+1.58%/d`)** | `+$3.84` (`+2.78%`) | `$5.71/d` |
| **3. Cross-Condition `R0_44` Hedged LP Reward Shield** | `PCL-141` independent sibling hedging (`NegRisk` `2-NO` convert @ `35%` NAV + cross-condition calendar/strike/range @ `15%–25%` NAV) across `646` active CLOB reward pools (`min_size=50` unlocks at `$143` NAV on Day 2) | `+$0.79` (`+0.57%`) | **`+$1.45/d` (`+1.05%/d`)** | `+$2.56` (`+1.85%`) | `$5.49/d` |
| **4. Post-Clinch `BOND1` / `BOND3` / `MKR_LOCK1`** | Effective game-completion `$0.9990` sub-cent `postOnly` clinches (`<=60m`), 24/7 soccer/NBA/NHL irreversible mid-game locks, `<=20s` `$0.9990` wall fast-eviction | `+$0.56` (`+0.41%`) | **`+$1.07/d` (`+0.77%/d`)** | `+$1.89` (`+1.37%`) | `$3.32/d` |
| **Pure-R0 Subtotal (Engines 1–4, Zero Payoff Loss)** | **100% deterministic / complete-set / post-clinch Pure-R0 (`88%` dedicated pool)** | **`+$3.67/d` (`+2.66%/d`)** | **`+$6.96/d` (`+5.04%/d`)** | **`+$12.27/d` (`+8.88%/d`)** | **`$20.44/d`** |
| **5. Vetted `0%`-Fee Maker & Delta-Neutral Barbell** | `T4B` (`5.0d` TTE + `5-sh` maker floor, `0%`-fee `POST_ONLY_MAKER`), `DN_SMILE` / `T13A` (`\|net_delta\| <= 0.10`), `T2C` index-spot, `T8D`, `T9K`, `T12C`-vetoed `T4C` (`$7.50/d` breaker) | `+$0.66` (`+0.48%`) | **`+$2.13/d` (`+1.54%/d`)** | `+$3.95` (`+2.86%`) | `$5.91/d` |
| **6. `>=$500` NAV Atomic `NR3` Multileg Unlock** | `>=3`-leg atomic on-chain `NegRiskAdapter` conversions (`D-007`, quarantined below `$500` NAV) | `$0.00` (Unlocks D45) | **`$0.00/d` (`+$3.92/d` @ `$500+`)** | `$0.00` (Unlocks D14) | `$3.92/d` |
| **TOTAL DEPLOYED FLEET (`$138.16` Anchor)** | **Full Post-`PCL-141` Production Fleet (`Ex-VM per R3`)** | **`+$4.33/d` (`+3.13%/d`)** | **`+$9.09/d` (`+6.58%/d`)** | **`+$16.22/d` (`+11.74%/d`)** | **`$30.27/d`** |

- **Non-Guaranteed Model & Variance Disclosure:** Forward projections are model estimates anchored to reconciled floor NAV (`$138.16`), distinct from realized on-chain `pUSD`. Pure-R0 Engines 1–4 carry zero state-space payoff loss on completed boxes/merges/conversions (`77W / 0L` historical pure-R0 live record) and alone project **`+5.04%/day` (`P50`) to `+8.88%/day` (`P75`)** at current NAV, subject to maker queue fill rates and slate dispersion. Engine 5 (`0%`-fee Maker / Delta-Neutral Barbell) carries bounded directional/gamma variance strictly isolated by the `$7.50/day` UTC circuit breaker (which halts only non-R0 sleeves until `00:00 UTC` while Pure-R0 continues uninterrupted).

---

## 3. Post-`PCL-141` Day-by-Day Compounding Schedule — Days 1 to 30 (`$138.16` Anchor, Ex-VM per R3)

Generated deterministically by `compute_post_pcl141_full_fleet_projections(138.16)` in [polymarket_daily_projections.py](file:///C:/Users/Anton/source/repos/Dominus/scripts/polymarket_daily_projections.py) with smooth L1/L2 CLOB depth saturation:

| Day | Date (UTC) | P25 Eq (`%/d`) | **P50 Base Eq ($)** | **P50 Day PnL (`%/d`)** | P50 Pure-R0 | P75 Active Eq (`%/d`) | Cum VM (`R3`) | P25 Net | **P50 Net** | P75 Net | Active Regime / Graduation Milestone |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| D01 | 2026-12-11 | `$142.49` (`+3.13%`) | **`$147.25`** | **`+$9.09` (`+6.58%`)** | `+$6.96` | `$154.38` (`+11.74%`) | `$0.00` | `+$4.33` | **`+$9.09`** | `+$16.22` | HYPER_GROWTH_LAUNCH ($100-$143): PCL-141 Cross-Cond R0_44 + Elastic B3/CM_B3 + T4B 5sh Maker |
| D02 | 2026-12-12 | `$146.95` (`+3.13%`) | **`$157.16`** | **`+$9.91` (`+6.73%`)** | `+$7.64` | `$172.87` (`+11.98%`) | `$0.00` | `+$8.79` | **`+$19.00`** | `+$34.71` | HYPER_GROWTH_LP50 ($143-$250): R0_44 min_size=50 LP Pools Unlocked + Pre-Split + 22 R0 Tracks |
| D03 | 2026-12-13 | `$151.67` (`+3.21%`) | **`$167.68`** | **`+$10.52` (`+6.69%`)** | `+$8.11` | `$193.38` (`+11.86%`) | `$0.00` | `+$13.51` | **`+$29.52`** | `+$55.22` | HYPER_GROWTH_LP50 ($143-$250): R0_44 min_size=50 LP Pools Unlocked + Pre-Split + 22 R0 Tracks |
| D04 | 2026-12-14 | `$156.54` (`+3.21%`) | **`$178.85`** | **`+$11.17` (`+6.66%`)** | `+$8.61` | `$216.11` (`+11.75%`) | `$0.00` | `+$18.38` | **`+$40.69`** | `+$77.95` | HYPER_GROWTH_LP50 ($143-$250): R0_44 min_size=50 LP Pools Unlocked + Pre-Split + 22 R0 Tracks |
| D05 | 2026-12-15 | `$161.54` (`+3.19%`) | **`$190.69`** | **`+$11.84` (`+6.62%`)** | `+$9.13` | `$241.23` (`+11.62%`) | `$0.00` | `+$23.38` | **`+$52.53`** | `+$103.07` | HYPER_GROWTH_LP50 ($143-$250): R0_44 min_size=50 LP Pools Unlocked + Pre-Split + 22 R0 Tracks |
| D06 | 2026-12-16 | `$166.69` (`+3.19%`) | **`$203.24`** | **`+$12.55` (`+6.58%`)** | `+$9.68` | `$268.95` (`+11.49%`) | `$0.00` | `+$28.53` | **`+$65.08`** | `+$130.79` | HYPER_GROWTH_LP50 ($143-$250): R0_44 min_size=50 LP Pools Unlocked + Pre-Split + 22 R0 Tracks |
| D07 | 2026-12-17 | `$171.99` (`+3.18%`) | **`$216.54`** | **`+$13.30` (`+6.54%`)** | `+$10.25` | `$299.45` (`+11.34%`) | `$0.00` | `+$33.83` | **`+$78.38`** | `+$161.29` | HYPER_GROWTH_LP50 ($143-$250): R0_44 min_size=50 LP Pools Unlocked + Pre-Split + 22 R0 Tracks |
| D08 | 2026-12-18 | `$177.45` (`+3.17%`) | **`$230.62`** | **`+$14.08` (`+6.50%`)** | `+$10.85` | `$332.95` (`+11.19%`) | `$0.00` | `+$39.29` | **`+$92.46`** | `+$194.79` | HYPER_GROWTH_LP50 ($143-$250): R0_44 min_size=50 LP Pools Unlocked + Pre-Split + 22 R0 Tracks |
| D09 | 2026-12-19 | `$183.08` (`+3.17%`) | **`$245.52`** | **`+$14.90` (`+6.46%`)** | `+$11.48` | `$369.63` (`+11.02%`) | `$0.00` | `+$44.92` | **`+$107.36`** | `+$231.47` | HYPER_GROWTH_LP50 ($143-$250): R0_44 min_size=50 LP Pools Unlocked + Pre-Split + 22 R0 Tracks |
| D10 | 2026-12-20 | `$188.86` (`+3.16%`) | **`$261.28`** | **`+$15.76` (`+6.42%`)** | `+$12.14` | `$409.70` (`+10.84%`) | `$0.00` | `+$50.70` | **`+$123.12`** | `+$271.54` | HYPER_GROWTH_LP50 ($143-$250): R0_44 min_size=50 LP Pools Unlocked + Pre-Split + 22 R0 Tracks |
| D11 | 2026-12-21 | `$194.79` (`+3.14%`) | **`$277.93`** | **`+$16.65` (`+6.37%`)** | `+$12.82` | `$453.34` (`+10.65%`) | `$0.00` | `+$56.63` | **`+$139.77`** | `+$315.18` | SCALE_COMPOUNDING ($250-$500): Full SCALE Clips + 35% R0_39/42/44 Instant Convert/LP Shield |
| D12 | 2026-12-22 | `$200.91` (`+3.14%`) | **`$295.50`** | **`+$17.57` (`+6.32%`)** | `+$13.53` | `$498.93` (`+10.06%`) | `$0.00` | `+$62.75` | **`+$157.34`** | `+$360.77` | SCALE_COMPOUNDING ($250-$500): Full SCALE Clips + 35% R0_39/42/44 Instant Convert/LP Shield |
| D13 | 2026-12-23 | `$207.20` (`+3.13%`) | **`$314.03`** | **`+$18.53` (`+6.27%`)** | `+$14.27` | `$545.58` (`+9.35%`) | `$0.00` | `+$69.04` | **`+$175.87`** | `+$407.42` | SCALE_COMPOUNDING ($250-$500): Full SCALE Clips + 35% R0_39/42/44 Instant Convert/LP Shield |
| D14 | 2026-12-24 | `$213.67` (`+3.12%`) | **`$333.56`** | **`+$19.53` (`+6.22%`)** | `+$15.03` | `$597.29` (`+9.48%`) | `$0.00` | `+$75.51` | **`+$195.40`** | `+$459.13` | SCALE_COMPOUNDING ($250-$500): Full SCALE Clips + 35% R0_39/42/44 Instant Convert/LP Shield |
| D15 | 2026-12-25 | `$220.31` (`+3.11%`) | **`$354.13`** | **`+$20.57` (`+6.17%`)** | `+$15.82` | `$649.34` (`+8.71%`) | `$0.00` | `+$82.15` | **`+$215.97`** | `+$511.18` | SCALE_COMPOUNDING ($250-$500): Full SCALE Clips + 35% R0_39/42/44 Instant Convert/LP Shield |
| D16 | 2026-12-26 | `$227.15` (`+3.10%`) | **`$375.77`** | **`+$21.64` (`+6.11%`)** | `+$16.64` | `$701.72` (`+8.07%`) | `$0.00` | `+$88.99` | **`+$237.61`** | `+$563.56` | SCALE_COMPOUNDING ($250-$500): Full SCALE Clips + 35% R0_39/42/44 Instant Convert/LP Shield |
| D17 | 2026-12-27 | `$234.18` (`+3.09%`) | **`$398.52`** | **`+$22.75` (`+6.05%`)** | `+$17.49` | `$754.42` (`+7.51%`) | `$0.00` | `+$96.02` | **`+$260.36`** | `+$616.26` | SCALE_COMPOUNDING ($250-$500): Full SCALE Clips + 35% R0_39/42/44 Instant Convert/LP Shield |
| D18 | 2026-12-28 | `$241.41` (`+3.09%`) | **`$422.40`** | **`+$23.88` (`+5.99%`)** | `+$18.36` | `$807.42` (`+7.03%`) | `$0.00` | `+$103.25` | **`+$284.24`** | `+$669.26` | SCALE_COMPOUNDING ($250-$500): Full SCALE Clips + 35% R0_39/42/44 Instant Convert/LP Shield |
| D19 | 2026-12-29 | `$248.82` (`+3.07%`) | **`$447.34`** | **`+$24.94` (`+5.90%`)** | `+$19.15` | `$860.72` (`+6.60%`) | `$0.00` | `+$110.66` | **`+$309.18`** | `+$722.56` | SCALE_COMPOUNDING ($250-$500): Full SCALE Clips + 35% R0_39/42/44 Instant Convert/LP Shield |
| D20 | 2026-12-30 | `$256.44` (`+3.06%`) | **`$472.76`** | **`+$25.42` (`+5.68%`)** | `+$19.51` | `$914.31` (`+6.23%`) | `$0.00` | `+$118.28` | **`+$334.60`** | `+$776.15` | SCALE_COMPOUNDING ($250-$500): Full SCALE Clips + 35% R0_39/42/44 Instant Convert/LP Shield |
| D21 | 2026-12-31 | `$264.27` (`+3.05%`) | **`$498.55`** | **`+$25.79` (`+5.46%`)** | `+$19.88` | `$968.17` (`+5.89%`) | `$0.00` | `+$126.11` | **`+$360.39`** | `+$830.01` | SCALE_COMPOUNDING ($250-$500): Full SCALE Clips + 35% R0_39/42/44 Instant Convert/LP Shield |
| D22 | 2027-01-01 | `$272.30` (`+3.04%`) | **`$524.65`** | **`+$26.10` (`+5.24%`)** | `+$20.19` | `$1,022.15` (`+5.58%`) | `$0.00` | `+$134.14` | **`+$386.49`** | `+$883.99` | SCALE_COMPOUNDING ($250-$500): Full SCALE Clips + 35% R0_39/42/44 Instant Convert/LP Shield |
| D23 | 2027-01-02 | `$280.54` (`+3.03%`) | **`$553.52`** | **`+$28.87` (`+5.50%`)** | `+$22.96` | `$1,076.13` (`+5.28%`) | `$0.00` | `+$142.38` | **`+$415.36`** | `+$937.97` | MULTILEG_ATOMIC ($500-$1,000): >=3-Leg Atomic NegRisk NR3 + Full 22-Track R0 + Vetted Barbell |
| D24 | 2027-01-03 | `$288.99` (`+3.01%`) | **`$582.53`** | **`+$29.01` (`+5.24%`)** | `+$23.10` | `$1,130.11` (`+5.02%`) | `$0.00` | `+$150.83` | **`+$444.37`** | `+$991.95` | MULTILEG_ATOMIC ($500-$1,000): >=3-Leg Atomic NegRisk NR3 + Full 22-Track R0 + Vetted Barbell |
| D25 | 2027-01-04 | `$297.68` (`+3.01%`) | **`$611.65`** | **`+$29.12` (`+5.00%`)** | `+$23.21` | `$1,184.09` (`+4.78%`) | `$0.00` | `+$159.52` | **`+$473.49`** | `+$1,045.93` | MULTILEG_ATOMIC ($500-$1,000): >=3-Leg Atomic NegRisk NR3 + Full 22-Track R0 + Vetted Barbell |
| D26 | 2027-01-05 | `$306.59` (`+2.99%`) | **`$640.87`** | **`+$29.22` (`+4.78%`)** | `+$23.32` | `$1,238.07` (`+4.56%`) | `$0.00` | `+$168.43` | **`+$502.71`** | `+$1,099.91` | MULTILEG_ATOMIC ($500-$1,000): >=3-Leg Atomic NegRisk NR3 + Full 22-Track R0 + Vetted Barbell |
| D27 | 2027-01-06 | `$315.73` (`+2.98%`) | **`$670.20`** | **`+$29.33` (`+4.58%`)** | `+$23.42` | `$1,292.05` (`+4.36%`) | `$0.00` | `+$177.57` | **`+$532.04`** | `+$1,153.89` | MULTILEG_ATOMIC ($500-$1,000): >=3-Leg Atomic NegRisk NR3 + Full 22-Track R0 + Vetted Barbell |
| D28 | 2027-01-07 | `$325.10` (`+2.97%`) | **`$699.63`** | **`+$29.43` (`+4.39%`)** | `+$23.52` | `$1,346.03` (`+4.18%`) | `$0.00` | `+$186.94` | **`+$561.47`** | `+$1,207.87` | MULTILEG_ATOMIC ($500-$1,000): >=3-Leg Atomic NegRisk NR3 + Full 22-Track R0 + Vetted Barbell |
| D29 | 2027-01-08 | `$334.70` (`+2.95%`) | **`$729.16`** | **`+$29.53` (`+4.22%`)** | `+$23.62` | `$1,400.01` (`+4.01%`) | `$0.00` | `+$196.54` | **`+$591.00`** | `+$1,261.85` | MULTILEG_ATOMIC ($500-$1,000): >=3-Leg Atomic NegRisk NR3 + Full 22-Track R0 + Vetted Barbell |
| D30 | 2027-01-09 | `$344.54` (`+2.94%`) | **`$758.79`** | **`+$29.63` (`+4.06%`)** | `+$23.72` | `$1,453.99` (`+3.86%`) | `$0.00` | `+$206.38` | **`+$620.63`** | `+$1,315.83` | MULTILEG_ATOMIC ($500-$1,000): >=3-Leg Atomic NegRisk NR3 + Full 22-Track R0 + Vetted Barbell |

---

## 4. Long-Horizon L1/L2 Depth-Tapered Trajectories & Milestone ETAs

### 4.1 1-Day to 365-Day Summary Horizons (`$138.16` Anchor, Ex-VM per R3)

Notice how daily `%` compounding runs at **`+6.42% to +6.73%/day` (`P50`)** and **`+10.84% to +11.98%/day` (`P75`)** through the `$138–$261` `HYPER_GROWTH` phase, holds **`+5.00% to +6.37%/day` (`P50`)** across the `$250–$611` `SCALE` & early `MULTILEG_ATOMIC` tiers, and tapers sub-linearly into a realistic single-venue Polymarket L1/L2 orderbook depth plateau (`+$30.27/day` `P50` / `+$53.98/day` `P75`) above `$1,000` NAV:

| Horizon | Date (UTC) | Cum VM (`R3`) | P25 Conservative (`Net`) | **P50 Base `kraken-finland` (`Day PnL` \| `%/d` \| `Cum Net`)** | P75 Active Dispersion (`Net`) |
| :---: | :---: | :---: | :--- | :--- | :--- |
| **Day 1** | 2026-12-11 | `$0.00` | `$142.49` (`+$4.33`) | **`$147.25`** (`+$9.09/d` \| **`+6.58%/d`** \| **`+$9.09`**) | `$154.38` (`+$16.22` \| `+11.74%/d`) |
| **Day 3** | 2026-12-13 | `$0.00` | `$151.67` (`+$13.51`) | **`$167.68`** (`+$10.52/d` \| **`+6.69%/d`** \| **`+$29.52`**) | `$193.38` (`+$55.22` \| `+11.86%/d`) |
| **Day 7** | 2026-12-17 | `$0.00` | `$171.99` (`+$33.83`) | **`$216.54`** (`+$13.30/d` \| **`+6.54%/d`** \| **`+$78.38`**) | `$299.45` (`+$161.29` \| `+11.34%/d`) |
| **Day 10** | 2026-12-20 | `$0.00` | `$188.86` (`+$50.70`) | **`$261.28`** (`+$15.76/d` \| **`+6.42%/d`** \| **`+$123.12`**) | `$409.70` (`+$271.54` \| `+10.84%/d`) |
| **Day 14** | 2026-12-24 | `$0.00` | `$213.67` (`+$75.51`) | **`$333.56`** (`+$19.53/d` \| **`+6.22%/d`** \| **`+$195.40`**) | `$597.29` (`+$459.13` \| `+9.48%/d`) |
| **Day 21** | 2026-12-31 | `$0.00` | `$264.27` (`+$126.11`) | **`$498.55`** (`+$25.79/d` \| **`+5.46%/d`** \| **`+$360.39`**) | `$968.17` (`+$830.01` \| `+5.89%/d`) |
| **Day 30** | 2027-01-09 | `$0.00` | `$344.54` (`+$206.38`) | **`$758.79`** (`+$29.63/d` \| **`+4.06%/d`** \| **`+$620.63`**) | `$1,453.99` (`+$1,315.83` \| `+3.86%/d`) |
| **Day 60** | 2027-02-08 | `$0.00` | `$731.97` (`+$593.81`) | **`$1,664.99`** (`+$30.27/d` \| `+1.85%/d` \| **`+$1,526.83`**) | `$3,073.39` (`+$2,935.23`) |
| **Day 90** | 2027-03-10 | `$0.00` | `$1,170.41` (`+$1,032.25`) | **`$2,573.09`** (`+$30.27/d` \| `+1.19%/d` \| **`+$2,434.93`**) | `$4,692.79` (`+$4,554.63`) |
| **Day 180** | 2027-06-08 | `$0.00` | `$2,493.41` (`+$2,355.25`) | **`$5,297.39`** (`+$30.27/d` \| `+0.57%/d` \| **`+$5,159.23`**) | `$9,550.99` (`+$9,412.83`) |
| **Day 365** | 2027-12-10 | `$0.00` | `$5,212.91` (`+$5,074.75`) | **`$10,897.34`** (`+$30.27/d` \| `+0.28%/d` \| **`+$10,759.18`**) | `$19,537.29` (`+$19,399.13`) |

### 4.2 Milestone ETAs (`$138.16` Post-`PCL-141` Reconciled Baseline)

| Target NAV | `P75 / P50 / P25` Days | P50 Date (UTC) | Unlocked Capability & Governance Gate |
| :---: | :---: | :---: | :--- |
| **`$140` (`Pre-Split` + `LP45`)** | `1d / 1d / 1d` | `2026-12-11` | Crosses `$140` `Pre-Split` threshold; `$143` unlocks `R0_44` `min_size=50` LP pools (`35%` NAV = `$50+`) |
| **`$150` (`M3.2` Slot-3)** | `1d / 2d / 3d` | `2026-12-12` | Clears sub-`$150` `1-slot/event` concentration guard across all non-exempt sleeves |
| **`$200`** | `4d / 6d / 12d` | `2026-12-16` | Full `22`-track `R0` multi-slot concurrency without `min_size=30..50` lot rounding drag |
| **`$250` / `$253` (`SCALE`)** | **`6d / 10d / 20d`** | **`2026-12-20`** | Reclaims `SCALE` tier (`$87.50` `35%` instant-convert/merge clips, `$62.50` `25%` short-horizon R0 clips) |
| **`$500` (`MULTILEG_ATOMIC`)** | **`13d / 22d / 44d`** | **`2027-01-01`** | Unlocks `>=3`-leg atomic `NegRiskAdapter` bundles (`D-007`) & `min_size=100+` `R0_44` LP pools (`100%` Polymarket Focus) |
| **`$1,000` (`INSTITUTIONAL`)** | **`22d / 39d / 79d`** | **`2027-01-18`** | Enters institutional single-venue L1/L2 depth-tapered regime (`~$30.27/d` `P50`, `~$53.98/d` `P75`) |
| **`$2,500`** | `50d / 88d / 181d` | `2027-03-08` | Multi-slate resting LP reward + NegRisk conversion scale |
| **`$5,000`** | `96d / 171d / 351d` | `2027-05-30` | Full autonomous promotion tier review (`D-002`) |
| **`$10,000`** | `189d / 336d / >365d` | `2027-11-11` | Corporate / offshore KYB venue expansion gate (`R-31`) |

---

## 5. Active Operational Guardrails & Next High-Velocity Accelerators

1. **Decoupled `88%` Pure-R0 Pool & `15% / 25% / 35%` `D-007` Concentration Ladder (`PCL-139`..`PCL-141`):** Pure-R0 (`R0_01..R0_44`, `D1`, `C1`, `NR2`, `BOND1`, `MKR_LOCK1`, `B3`, `CM_B3`, `SP3`, `SP1_NBA`) commands `88%` of NAV (`35%` `<5s` atomic `mergePositions` / `convertPositions` + `R0_44` NegRisk `2-NO`; `25%` `<=12h` non-weather dominance boxes; `15%` weather & multi-day held boxes), with resting non-R0 preemption and zero reverse preemption.
2. **Strict Non-R0 Isolation & Quarantined Bleeders (`PCL-039` / `PCL-138` / `PCL-140`):** `LP_2A`, `S2`, Domain B, `WS Flash-Split`, and negative-EV Barbell tracks (`T2E`, `T4G`, `T5B`, `T5H`, `T9J`, `T2B`) remain hard-paused. Active `0%`-fee maker / delta-neutral Barbell tracks (`T4B`, `DN_SMILE`, `T13A`, `T2C`, `T8D`, `T9K`, `T12C`-vetoed `T4C`) are capped at `<= 45%` combined NAV and guarded by the `$7.50/day` UTC circuit breaker.
3. **Three Polymarket-Native Next-Wave Accelerators to Sustain `7%–10%+/day` Past `$250`–`$500` NAV (`ForecastEx / IBKR Canada` & `STX Ontario` Permanently Retired per Owner Directive):**
   - **[LIVE — `PCL-143`] Sub-Second WS Subscription for Top `30` `R0_39`/`R0_42`/`R0_44` Slates:** Eliminates `45s` REST polling latency on transient whale-sweep `NegRisk` & LP-reward dislocations (`+$1.50 to +$4.20/day` at `$250+` NAV).
   - **[LIVE — `PCL-145`] Fast-Turnover `<4h` `0%`-Fee Maker Hardening & Auto-Graduation Unblock (`T4I_CLOSING_HOUR_DRIFT` & `T9L_SIBLING_VALIDATED_LIQUIDITY_SNAPBACK` Reviving `P3`):** Unblocks `15m–60m` closing-hour `T4I` (`<=4h` live cap, stunt/marathon exclusion, `early_recycle_bid_px`, `5`-share maker floor) and fixes `T9L`'s `180s` pre-fill TTL starvation (`600s` TTL + `45s` fast-refresh shock/fill scan + `<4h` snapback recycle) so both accumulate `20–25` shadow clusters cleanly and recycle `$5–$12` clips `6x–12x/day` upon auto-graduation.
   - **Polymarket `$500+` Atomic Multi-Leg `NegRiskAdapter` (`NR3+`) & `min_size=100..200` `R0_44` LP Pools (`Day 22 P50`):** Scales deeper into multi-outcome Polymarket `convertPositions` slates and higher-tier LP reward pools with `100%` host resources dedicated to Polymarket (`D-013` / `D-014`).
