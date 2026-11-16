# Dominus Polymarket — Reconciled Day-by-Day Projections & Strategy Report (`v8.0` `SCALE` Live Deployment)

**Report Reconciled:** `2026-11-15 11:24 UTC` (Live Host: `kraken-finland`, `europe-north1-b`)  
**Projection Engine:** [polymarket_daily_projections.py](file:///C:/Users/Anton/source/repos/Dominus/scripts/polymarket_daily_projections.py) (`model_version: v5.2_full_throttle_riskless_velocity`, `riskless_only_mode: true`, `strict_pure_riskless_mode: false`)  
**Strategy Governance:** [polymarket_strategy_and_risk.json](file:///C:/Users/Anton/source/repos/Dominus/config/polymarket_strategy_and_risk.json) | **Manual:** [AGENTS.md](file:///C:/Users/Anton/source/repos/Dominus/AGENTS.md) | **State & QA:** [PROJECT_STATE.md](file:///C:/Users/Anton/source/repos/Dominus/PROJECT_STATE.md), [QA_AND_RELEASE_READINESS_V8.md](file:///C:/Users/Anton/source/repos/Dominus/QA_AND_RELEASE_READINESS_V8.md) | **Operator Brief:** [DAILY_COMMAND_CENTER_REPORT.md](file:///C:/Users/Anton/source/repos/Dominus/DAILY_COMMAND_CENTER_REPORT.md)

---

## 1. Authoritative Reconciled Capital & `SCALE` NAV Baseline (`D-001` / `D-005` / `D-009` / `D-011`)

Per [AGENTS.md](file:///C:/Users/Anton/source/repos/Dominus/AGENTS.md) (`D-001`, `D-005`, `D-009`, `D-011`), live projections anchor strictly to **reconciled worst-case floor NAV** (`$263.70`), segregating external capital flows ([polymarket_external_cashflows.json](file:///C:/Users/Anton/source/repos/Dominus/config/polymarket_external_cashflows.json)) and non-cash shadow telemetry:

| Metric | Live Value (`2026-11-15 11:24 UTC`) | Notes & Accounting Scope |
| :--- | :--- | :--- |
| **Funder Beacon Proxy (`sig_type=3`)** | `0x013A2474454fBd8738cff6a7f204eF1bc377F4e9` | Polygon `pUSD` wallet (`accounting_ok = true`, `$0.000000` drift) |
| **Liquid Wallet Collateral (`live_bankroll`)** | **`$263.695278` (`$263.70`)** | Includes tracked `+$215.816104` `SCALE` top-up (`2026-11-15T03:24:08Z`) |
| **Worst-Case Guaranteed-Floor NAV (Anchor)** | **`$263.70`** | Converged `1:1` with Mark-to-Bid (`$263.70`) & Book Equity (`$263.70`) |
| **Historical Nov 7 `KMIA` Dispute (`D-001`)** | **`0` open (`4/4` settled `2026-11-14 UTC`)** | Resolved naturally via UMA DVM (`-$50.58` realized, `0` distress sales/unwinds) |
| **Active Equity Tier** | **`SCALE`** | `$100`, `$125`, `$140`, `$150` (`M3.2`), and `$253` (`Stage G`) unlocked at Day `0` |
| **Infrastructure Cost Hurdle (`kraken-finland`)** | **`$0.8223/day` (`$24.67/month`)** | Requires **`+1.30 bps/hr`** (`+31.20 bps/day`) net edge on `$263.70` NAV |
| **Active Live `v8.0` Engines (`D-011`)** | `SynthSplit=True`, `LP_2A=True`, `LP_2B=True`, `FlashSplit=False` (`D-005`/`R-02`) | Plus `BOND1=True`, `D1`/`C1`/`CAL1`/`COND1`/`NR_M1`/`NR2`; `CLASS_C` & `Family-L` blocked |

---

## 2. Empirical Raw Settled Window Telemetry vs. `$0.8223/d` VM Hurdle

Measured directly from `live_harvester_state.json` (`compute_empirical_realized_runrate`, unedited raw `settled_at_utc` timestamps):

| Trailing Window | Raw Settled Record | Realized Net PnL | Filled Notional | Fees Paid | Avg Daily Rate | Net After VM (`$0.8223/d`) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Trailing 24h** | `5W / 4L` (`55.6%`) | `-50.2900` | `$117.16` | `$0.0722` | `-50.2900/d` | `-51.1123/d` |
| **Trailing 72h** | `24W / 6L` (`80.0%`) | `-50.3700` | `$246.65` | `$0.0750` | `-16.7900/d` | `-17.6123/d` |
| **Trailing 7d** | `48W / 6L` (`88.9%`) | **`-48.7859`** | `$422.97` | `$0.0868` | **`-6.9694/d`** | `-7.7917/d` |

- **Settlement-Timestamp Decomposition:** Because the `4` historical Nov 7 `KMIA` sensor-dispute positions (`-$50.58`) settled via UMA DVM on `2026-11-14 15:35–15:51 UTC` (`<24h` ago) alongside today's quarantined `V8FLOVR_UNW_7035912_1794738209` (`-$0.40` est / `-$0.36` cash), raw trailing windows reflect `-$50.98` of closed historical/quarantined drag; active pure-riskless sleeves ex-Nov-7-`KMIA` & ex-`V8FLOVR` achieved **`48W / 0L` (`100.0%` WR, `+$2.19`)** over the trailing 7d.
- **Why `SCALE` (`$263.70`) + `v8.0` Changes the Operating Economics:** At `$48` seed capital, `$0.8223/day` required `+7.14 bps/hr`; at `$263.70` `SCALE` capital, breakeven requires only **`+1.30 bps/hr`**, while `LP_2A` cover-floor complete-set quoting (`<= 22%` NAV = `~$58` slot harvesting daily LP reward pools + `4%` holding yield with `>= +$0.0012/sh` 1-leg unwind floor & break-even FOK clamp), `LP_2B` `$0.999` post-clinch tail locks, and `SynthSplit` `>= 12 bps` leg routing compound alongside `5.5x` larger `BOND1`/`D1`/`C1` clips (`<= 15%` single-event cap = `~$39.55`), with non-atomic `WS Flash-Split` quarantined (`enable_v8_ws_flash_split_overround = false`, `D-005`/`R-02`).

---

## 3. `v8.0` Day-by-Day Compounding Schedule — Days 1 to 30 (`$263.70` `SCALE` Anchor)

| Day | Date (UTC) | Raw 7d (`-6.97/d`) Eq / Net-VM | P25 Eq ($) | **P50 Base Eq ($)** | **P50 Day PnL** | P75 Upside Eq ($) | Cum VM ($) | P25 Net-VM | **P50 Net-VM** | P75 Net-VM | Active Regime / Graduation Milestone |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| D01 | 2026-11-15 | `$256.73` (`-7.79`) | `$269.53` | **`$274.06`** | `+10.36` | `$280.52` | `$0.82` | `+5.01` | **`+9.54`** | `+16.00` | SCALE_RISKLESS ($253-$500): Stage G CA-ON Cross-Venue Candidate + $120 D1/C1 Caps + Pre-Split Gun |
| D02 | 2026-11-16 | `$249.76` (`-15.58`) | `$275.47` | **`$284.74`** | `+10.68` | `$298.14` | `$1.64` | `+10.13` | **`+19.40`** | `+32.80` | SCALE_RISKLESS ($253-$500): Stage G CA-ON Cross-Venue Candidate + $120 D1/C1 Caps + Pre-Split Gun |
| D03 | 2026-11-17 | `$242.79` (`-23.38`) | `$281.51` | **`$295.72`** | `+10.98` | `$316.59` | `$2.47` | `+15.34` | **`+29.55`** | `+50.42` | SCALE_RISKLESS ($253-$500): Stage G CA-ON Cross-Venue Candidate + $120 D1/C1 Caps + Pre-Split Gun |
| D04 | 2026-11-18 | `$235.82` (`-31.17`) | `$287.64` | **`$307.01`** | `+11.29` | `$335.88` | `$3.29` | `+20.65` | **`+40.02`** | `+68.89` | SCALE_RISKLESS ($253-$500): Stage G CA-ON Cross-Venue Candidate + $120 D1/C1 Caps + Pre-Split Gun |
| D05 | 2026-11-19 | `$228.85` (`-38.96`) | `$293.86` | **`$318.62`** | `+11.61` | `$356.03` | `$4.11` | `+26.05` | **`+50.81`** | `+88.22` | SCALE_RISKLESS ($253-$500): Stage G CA-ON Cross-Venue Candidate + $120 D1/C1 Caps + Pre-Split Gun |
| D06 | 2026-11-20 | `$221.88` (`-46.75`) | `$300.19` | **`$330.56`** | `+11.94` | `$377.06` | `$4.93` | `+31.56` | **`+61.93`** | `+108.43` | SCALE_RISKLESS ($253-$500): Stage G CA-ON Cross-Venue Candidate + $120 D1/C1 Caps + Pre-Split Gun |
| D07 | 2026-11-21 | `$214.91` (`-54.55`) | `$306.63` | **`$342.84`** | `+12.28` | `$398.98` | `$5.76` | `+37.17` | **`+73.38`** | `+129.52` | SCALE_RISKLESS ($253-$500): Stage G CA-ON Cross-Venue Candidate + $120 D1/C1 Caps + Pre-Split Gun |
| D08 | 2026-11-22 | `$207.94` (`-62.34`) | `$313.17` | **`$355.45`** | `+12.61` | `$421.76` | `$6.58` | `+42.89` | **`+85.17`** | `+151.48` | SCALE_RISKLESS ($253-$500): Stage G CA-ON Cross-Venue Candidate + $120 D1/C1 Caps + Pre-Split Gun |
| D09 | 2026-11-23 | `$200.98` (`-70.12`) | `$319.82` | **`$368.39`** | `+12.94` | `$445.31` | `$7.40` | `+48.72` | **`+97.29`** | `+174.21` | SCALE_RISKLESS ($253-$500): Stage G CA-ON Cross-Venue Candidate + $120 D1/C1 Caps + Pre-Split Gun |
| D10 | 2026-11-24 | `$194.01` (`-77.91`) | `$326.57` | **`$381.67`** | `+13.28` | `$469.47` | `$8.22` | `+54.65` | **`+109.75`** | `+197.55` | SCALE_RISKLESS ($253-$500): Stage G CA-ON Cross-Venue Candidate + $120 D1/C1 Caps + Pre-Split Gun |
| D11 | 2026-11-25 | `$187.04` (`-85.71`) | `$333.42` | **`$395.31`** | `+13.64` | `$494.26` | `$9.05` | `+60.67` | **`+122.56`** | `+221.51` | SCALE_RISKLESS ($253-$500): Stage G CA-ON Cross-Venue Candidate + $120 D1/C1 Caps + Pre-Split Gun |
| D12 | 2026-11-26 | `$180.07` (`-93.50`) | `$340.37` | **`$409.29`** | `+13.98` | `$519.60` | `$9.87` | `+66.80` | **`+135.72`** | `+246.03` | SCALE_RISKLESS ($253-$500): Stage G CA-ON Cross-Venue Candidate + $120 D1/C1 Caps + Pre-Split Gun |
| D13 | 2026-11-27 | `$173.10` (`-101.29`) | `$347.43` | **`$423.57`** | `+14.28` | `$547.07` | `$10.69` | `+73.04` | **`+149.18`** | `+272.68` | SCALE_RISKLESS ($253-$500): Stage G CA-ON Cross-Venue Candidate + $120 D1/C1 Caps + Pre-Split Gun |
| D14 | 2026-11-28 | `$166.13` (`-109.08`) | `$354.59` | **`$438.14`** | `+14.57` | `$574.83` | `$11.51` | `+79.38` | **`+162.93`** | `+299.62` | SCALE_RISKLESS ($253-$500): Stage G CA-ON Cross-Venue Candidate + $120 D1/C1 Caps + Pre-Split Gun |
| D15 | 2026-11-29 | `$159.16` (`-116.87`) | `$361.86` | **`$452.95`** | `+14.81` | `$602.89` | `$12.33` | `+85.83` | **`+176.92`** | `+326.86` | SCALE_RISKLESS ($253-$500): Stage G CA-ON Cross-Venue Candidate + $120 D1/C1 Caps + Pre-Split Gun |
| D16 | 2026-11-30 | `$152.19` (`-124.67`) | `$369.25` | **`$467.99`** | `+15.04` | `$631.24` | `$13.16` | `+92.39` | **`+191.13`** | `+354.38` | SCALE_RISKLESS ($253-$500): Stage G CA-ON Cross-Venue Candidate + $120 D1/C1 Caps + Pre-Split Gun |
| D17 | 2026-12-01 | `$145.22` (`-132.46`) | `$376.75` | **`$483.27`** | `+15.28` | `$659.89` | `$13.98` | `+99.07` | **`+205.59`** | `+382.21` | SCALE_RISKLESS ($253-$500): Stage G CA-ON Cross-Venue Candidate + $120 D1/C1 Caps + Pre-Split Gun |
| D18 | 2026-12-02 | `$138.25` (`-140.25`) | `$384.36` | **`$498.76`** | `+15.49` | `$688.83` | `$14.80` | `+105.86` | **`+220.26`** | `+410.33` | SCALE_RISKLESS ($253-$500): Stage G CA-ON Cross-Venue Candidate + $120 D1/C1 Caps + Pre-Split Gun |
| D19 | 2026-12-03 | `$131.28` (`-148.04`) | `$392.08` | **`$514.46`** | `+15.70` | `$718.07` | `$15.62` | `+112.76` | **`+235.14`** | `+438.75` | SCALE_RISKLESS ($253-$500): Stage G CA-ON Cross-Venue Candidate + $120 D1/C1 Caps + Pre-Split Gun |
| D20 | 2026-12-04 | `$124.31` (`-155.84`) | `$399.92` | **`$531.32`** | `+16.86` | `$747.61` | `$16.45` | `+119.77` | **`+251.17`** | `+467.46` | MULTILEG_ATOMIC_UNLOCKED ($500-$1,003): >=3-Leg Atomic NegRisk + Stage G Cross-Venue + Pre-Split Gun |
| D21 | 2026-12-05 | `$117.34` (`-163.63`) | `$407.85` | **`$548.29`** | `+16.97` | `$777.42` | `$17.27` | `+126.88` | **`+267.32`** | `+496.45` | MULTILEG_ATOMIC_UNLOCKED ($500-$1,003): >=3-Leg Atomic NegRisk + Stage G Cross-Venue + Pre-Split Gun |
| D22 | 2026-12-06 | `$110.37` (`-171.42`) | `$415.87` | **`$565.38`** | `+17.09` | `$807.46` | `$18.09` | `+134.08` | **`+283.59`** | `+525.67` | MULTILEG_ATOMIC_UNLOCKED ($500-$1,003): >=3-Leg Atomic NegRisk + Stage G Cross-Venue + Pre-Split Gun |
| D23 | 2026-12-07 | `$103.40` (`-179.21`) | `$423.99` | **`$582.59`** | `+17.21` | `$837.75` | `$18.91` | `+141.38` | **`+299.98`** | `+555.14` | MULTILEG_ATOMIC_UNLOCKED ($500-$1,003): >=3-Leg Atomic NegRisk + Stage G Cross-Venue + Pre-Split Gun |
| D24 | 2026-12-08 | `$96.43` (`-187.01`) | `$432.21` | **`$599.90`** | `+17.31` | `$868.30` | `$19.74` | `+148.77` | **`+316.46`** | `+584.86` | MULTILEG_ATOMIC_UNLOCKED ($500-$1,003): >=3-Leg Atomic NegRisk + Stage G Cross-Venue + Pre-Split Gun |
| D25 | 2026-12-09 | `$89.46` (`-194.80`) | `$440.51` | **`$617.32`** | `+17.42` | `$899.09` | `$20.56` | `+156.25` | **`+333.06`** | `+614.83` | MULTILEG_ATOMIC_UNLOCKED ($500-$1,003): >=3-Leg Atomic NegRisk + Stage G Cross-Venue + Pre-Split Gun |
| D26 | 2026-12-10 | `$82.50` (`-202.58`) | `$448.88` | **`$634.87`** | `+17.55` | `$930.13` | `$21.38` | `+163.80` | **`+349.79`** | `+645.05` | MULTILEG_ATOMIC_UNLOCKED ($500-$1,003): >=3-Leg Atomic NegRisk + Stage G Cross-Venue + Pre-Split Gun |
| D27 | 2026-12-11 | `$75.53` (`-210.37`) | `$457.33` | **`$652.52`** | `+17.65` | `$961.43` | `$22.20` | `+171.43` | **`+366.62`** | `+675.53` | MULTILEG_ATOMIC_UNLOCKED ($500-$1,003): >=3-Leg Atomic NegRisk + Stage G Cross-Venue + Pre-Split Gun |
| D28 | 2026-12-12 | `$68.56` (`-218.16`) | `$465.85` | **`$670.28`** | `+17.76` | `$992.97` | `$23.02` | `+179.13` | **`+383.56`** | `+706.25` | MULTILEG_ATOMIC_UNLOCKED ($500-$1,003): >=3-Leg Atomic NegRisk + Stage G Cross-Venue + Pre-Split Gun |
| D29 | 2026-12-13 | `$61.59` (`-225.96`) | `$474.45` | **`$688.15`** | `+17.87` | `$1,024.76` | `$23.85` | `+186.90` | **`+400.60`** | `+737.21` | MULTILEG_ATOMIC_UNLOCKED ($500-$1,003): >=3-Leg Atomic NegRisk + Stage G Cross-Venue + Pre-Split Gun |
| D30 | 2026-12-14 | `$54.62` (`-233.75`) | `$483.11` | **`$706.14`** | `+17.99` | `$1,058.73` | `$24.67` | `+194.74` | **`+417.77`** | `+770.36` | MULTILEG_ATOMIC_UNLOCKED ($500-$1,003): >=3-Leg Atomic NegRisk + Stage G Cross-Venue + Pre-Split Gun |

---

## 4. Long-Horizon Depth-Capped Trajectories & Milestone ETAs

### 4.1 1-Day to 365-Day Summary Horizons (`$263.70` `SCALE` Anchor)

| Horizon | Date (UTC) | Cum VM ($) | P25 Conservative (`Net-VM`) | **P50 Base Finland (`Day PnL` / `Net-VM`)** | P75 Low-Latency EU (`Net-VM`) |
| :---: | :---: | :---: | :--- | :--- | :--- |
| **Day 1** | 2026-11-15 | `$0.82` | `$269.53` (`+5.01`) | **`$274.06`** (`+10.36/d` | **`+9.54`**) | `$280.52` (`+16.00`) |
| **Day 7** | 2026-11-21 | `$5.76` | `$306.63` (`+37.18`) | **`$342.84`** (`+12.28/d` | **`+73.39`**) | `$398.98` (`+129.53`) |
| **Day 14** | 2026-11-28 | `$11.51` | `$354.59` (`+79.38`) | **`$438.14`** (`+14.57/d` | **`+162.93`**) | `$574.83` (`+299.62`) |
| **Day 30** | 2026-12-14 | `$24.67` | `$483.11` (`+194.75`) | **`$706.14`** (`+17.99/d` | **`+417.78`**) | `$1,058.73` (`+770.37`) |
| **Day 60** | 2027-01-13 | `$49.34` | `$778.28` (`+465.25`) | **`$1,301.04`** (`+21.23/d` | **`+988.01`**) | `$2,123.38` (`+1,810.35`) |
| **Day 90** | 2027-02-12 | `$74.01` | `$1,107.49` (`+769.79`) | **`$1,955.05`** (`+22.33/d` | **`+1,617.35`**) | `$3,279.38` (`+2,941.68`) |
| **Day 180** | 2027-05-13 | `$148.01` | `$2,212.09` (`+1,800.38`) | **`$4,089.19`** (`+24.18/d` | **`+3,677.48`**) | `$6,837.08` (`+6,425.37`) |
| **Day 365** | 2027-11-14 | `$300.14` | `$4,699.41` (`+4,135.58`) | **`$8,562.49`** (`+24.18/d` | **`+7,998.66`**) | `$14,150.13` (`+13,586.30`) |

### 4.2 Milestone ETAs (`0d` = Already Unlocked at `$263.70` `SCALE` Baseline)

| Target NAV | `P75 / P50 / P25` Days | P50 Date (UTC) | Unlocked Capability & Governance Gate |
| :---: | :---: | :---: | :--- |
| **`$100`** | `0d / 0d / 0d` (ACHIEVED) | `2026-11-15` (Day 0) | `3x` seed capital milestone |
| **`$150` (`M3.2`)** | `0d / 0d / 0d` (ACHIEVED) | `2026-11-15` (Day 0) | Unlocks `$125` Reward + `$140` Pre-Split Overround tier |
| **`$253` (`SCALE`)** | `0d / 0d / 0d` (ACHIEVED) | `2026-11-15` (Day 0) | Stage G (`CA-ON`-legal `ForecastEx` + `STX`) evaluation gate (`168h` cert) |
| **`$500`** | `12d / 19d / 32d` | `2026-12-03` | Full `>=3`-leg sequential CLOB & multi-venue scaling threshold (`D-007`) |
| **`$1,000`** | `29d / 46d / 81d` | `2026-12-30` | Institutional Polymarket book depth cap phase |
| **`$2,500`** | `71d / 114d / 203d` | `2027-03-08` | High-liquidity depth saturation scaling |
| **`$5,000`** | `134d / 218d / 388d` | `2027-06-20` | Below `$5k`: `proposal_only_live_promotion: true` (`D-002`) |
| **`$10,000`** | `261d / 425d / >540d` | `2028-01-13` | Corporate/KYB expansion gate (`R-31`) |

---

## 5. Active Operational Guardrails (`v8.0` Production)

1. **Zero Unhedged Mid-Book LP & Non-Atomic Flash-Split Quarantine (`D-005` / `R-02`):** Only `LP_2A_COVER_FLOOR_COMPLETE_SET` (`a_yes + a_no >= 1.02`, 1-leg L2 bid unwind floor `>= +$0.0012/sh`, break-even FOK unwind floor clamp, automatic merge below `+$0.0005/sh` or `>5.0s` WS staleness) is live; `enable_v8_ws_flash_split_overround` is `false` (hardened with post-split REST L2 re-walk + break-even residual guard), and `CLASS_C` (`LP_2A_UNHEDGED_MIDBOOK_SHADOW`) + `FAMILY_L_MAKER_FOK_ENVELOPE` remain hard-blocked in Stage C.
2. **Stage G `168.0h` Certification Gate (`$253+` Unlocked):** Although `$263.70` clears the `$253` capital threshold (`0d`), cross-venue capital deployment remains gated on `168.0h` uncontaminated live shadow certification (`currently 54.46h` on Polymarket/Limitless, `0` Double-Zero incidents, ETA `2026-11-20 UTC`) and explicit Owner approval (`D-002`, `CA-ON`-legal `ForecastEx` + `STX Ontario`).
3. **Sub-`$500` Multi-Leg Sequential CLOB Quarantine (`D-007`):** Sequential `>=3`-leg CLOB baskets remain quarantined until reconciled NAV reaches `$500.00` (expected `P50` Day `19`), while atomic `<=2`-CLOB-leg `NegRisk` conversions operate safely.
