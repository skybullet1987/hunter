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
| **Cost Accounting Standard (`R3` / `D-017`)** | **`$0.00` VM cost excluded** | VM expenses excluded from P&L and hurdles per Requirement R3 |
| **Active Live `v8.0` / `PCL-039` Engines (`D-011`)** | `SynthSplit=True`, `LP_2A=False` (`PAUSED` in `PCL-039`), `LP_2B=True`, `FlashSplit=False` (`D-005`/`R-02`) | Plus `BOND1=True`, `D1`/`C1`/`CAL1`/`COND1`/`NR_M1`/`NR2`; `CLASS_C`, `S2`, & Domain B paused/retired |

---

## 2. Empirical Raw Settled Window Telemetry (VM Cost Excluded per `R3` / `D-017`)

Measured directly from `live_harvester_state.json` (`compute_empirical_realized_runrate`, unedited raw `settled_at_utc` timestamps):

| Trailing Window | Raw Settled Record | Realized Net PnL | Filled Notional | Fees Paid | Avg Daily Rate | VM Deduction (`R3`) |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Trailing 24h** | `5W / 4L` (`55.6%`) | `-50.2900` | `$117.16` | `$0.0722` | `-50.2900/d` | `$0.00` (Excluded) |
| **Trailing 72h** | `24W / 6L` (`80.0%`) | `-50.3700` | `$246.65` | `$0.0750` | `-16.7900/d` | `$0.00` (Excluded) |
| **Trailing 7d** | `48W / 6L` (`88.9%`) | **`-48.7859`** | `$422.97` | `$0.0868` | **`-6.9694/d`** | `$0.00` (Excluded) |

- **Settlement-Timestamp Decomposition:** Because the `4` historical Nov 7 `KMIA` sensor-dispute positions (`-$50.58`) settled via UMA DVM on `2026-11-14 15:35–15:51 UTC` (`<24h` ago) alongside today's quarantined `V8FLOVR_UNW_7035912_1794738209` (`-$0.40` est / `-$0.36` cash), raw trailing windows reflect `-$50.98` of closed historical/quarantined drag; active pure-riskless sleeves ex-Nov-7-`KMIA` & ex-`V8FLOVR` achieved **`48W / 0L` (`100.0%` WR, `+$2.19`)** over the trailing 7d.
- **Why `SCALE` (`$263.70`) + `PCL-039` Changes Operating Economics:** Under Requirement R3 (`D-017`), VM infrastructure costs are excluded (`0.00 bps/hr` hurdle), while pausing `LP_2A` (`enable_v8_lp_2a_cover_floor_complete_set = false`, `freeze_domain_a_auto_graduation = true`) and `S2` eliminates 1-leg scratch bleed and reserves `5.5x` larger `BOND1`/`D1`/`C1` clips (`<= 15%` single-event cap = `~$39.55`, `d1_max_box_cost_net = 0.985`), with non-atomic `WS Flash-Split` quarantined (`enable_v8_ws_flash_split_overround = false`, `D-005`/`R-02`).

---

## 3. `v8.0` Day-by-Day Compounding Schedule — Days 1 to 30 (`$263.70` `SCALE` Anchor, Ex-VM per R3)

| Day | Date (UTC) | Raw 7d (`-6.97/d`) Eq | P25 Eq ($) | **P50 Base Eq ($)** | **P50 Day PnL** | P75 Upside Eq ($) | Cum VM (`R3`) | P25 Net | **P50 Net** | P75 Net | Active Regime / Graduation Milestone |
| :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| D01 | 2026-11-15 | `$256.73` | `$269.53` | **`$274.06`** | `+10.36` | `$280.52` | `$0.00` | `+5.83` | **`+10.36`** | `+16.82` | SCALE_RISKLESS ($253-$500): $120 D1/C1 Caps + Pre-Split Gun |
| D02 | 2026-11-16 | `$249.76` | `$275.47` | **`$284.74`** | `+10.68` | `$298.14` | `$0.00` | `+11.77` | **`+21.04`** | `+34.44` | SCALE_RISKLESS ($253-$500): $120 D1/C1 Caps + Pre-Split Gun |
| D03 | 2026-11-17 | `$242.79` | `$281.51` | **`$295.72`** | `+10.98` | `$316.59` | `$0.00` | `+17.81` | **`+32.02`** | `+52.89` | SCALE_RISKLESS ($253-$500): $120 D1/C1 Caps + Pre-Split Gun |
| D04 | 2026-11-18 | `$235.82` | `$287.64` | **`$307.01`** | `+11.29` | `$335.88` | `$0.00` | `+23.94` | **`+43.31`** | `+72.18` | SCALE_RISKLESS ($253-$500): $120 D1/C1 Caps + Pre-Split Gun |
| D05 | 2026-11-19 | `$228.85` | `$293.86` | **`$318.62`** | `+11.61` | `$356.03` | `$0.00` | `+30.16` | **`+54.92`** | `+92.33` | SCALE_RISKLESS ($253-$500): $120 D1/C1 Caps + Pre-Split Gun |
| D06 | 2026-11-20 | `$221.88` | `$300.19` | **`$330.56`** | `+11.94` | `$377.06` | `$0.00` | `+36.49` | **`+66.86`** | `+113.36` | SCALE_RISKLESS ($253-$500): $120 D1/C1 Caps + Pre-Split Gun |
| D07 | 2026-11-21 | `$214.91` | `$306.63` | **`$342.84`** | `+12.28` | `$398.98` | `$0.00` | `+42.93` | **`+79.14`** | `+135.28` | SCALE_RISKLESS ($253-$500): $120 D1/C1 Caps + Pre-Split Gun |
| D08 | 2026-11-22 | `$207.94` | `$313.17` | **`$355.45`** | `+12.61` | `$421.76` | `$0.00` | `+49.47` | **`+91.75`** | `+158.06` | SCALE_RISKLESS ($253-$500): $120 D1/C1 Caps + Pre-Split Gun |
| D09 | 2026-11-23 | `$200.98` | `$319.82` | **`$368.39`** | `+12.94` | `$445.31` | `$0.00` | `+56.12` | **`+104.69`** | `+181.61` | SCALE_RISKLESS ($253-$500): $120 D1/C1 Caps + Pre-Split Gun |
| D10 | 2026-11-24 | `$194.01` | `$326.57` | **`$381.67`** | `+13.28` | `$469.47` | `$0.00` | `+62.87` | **`+117.97`** | `+205.77` | SCALE_RISKLESS ($253-$500): $120 D1/C1 Caps + Pre-Split Gun |
| D11 | 2026-11-25 | `$187.04` | `$333.42` | **`$395.31`** | `+13.64` | `$494.26` | `$0.00` | `+69.72` | **`+131.61`** | `+230.56` | SCALE_RISKLESS ($253-$500): $120 D1/C1 Caps + Pre-Split Gun |
| D12 | 2026-11-26 | `$180.07` | `$340.37` | **`$409.29`** | `+13.98` | `$519.60` | `$0.00` | `+76.67` | **`+145.59`** | `+255.90` | SCALE_RISKLESS ($253-$500): $120 D1/C1 Caps + Pre-Split Gun |
| D13 | 2026-11-27 | `$173.10` | `$347.43` | **`$423.57`** | `+14.28` | `$547.07` | `$0.00` | `+83.73` | **`+159.87`** | `+283.37` | SCALE_RISKLESS ($253-$500): $120 D1/C1 Caps + Pre-Split Gun |
| D14 | 2026-11-28 | `$166.13` | `$354.59` | **`$438.14`** | `+14.57` | `$574.83` | `$0.00` | `+90.89` | **`+174.44`** | `+311.13` | SCALE_RISKLESS ($253-$500): $120 D1/C1 Caps + Pre-Split Gun |
| D15 | 2026-11-29 | `$159.16` | `$361.86` | **`$452.95`** | `+14.81` | `$602.89` | `$0.00` | `+98.16` | **`+189.25`** | `+339.19` | SCALE_RISKLESS ($253-$500): $120 D1/C1 Caps + Pre-Split Gun |
| D16 | 2026-11-30 | `$152.19` | `$369.25` | **`$467.99`** | `+15.04` | `$631.24` | `$0.00` | `+105.55` | **`+204.29`** | `+367.54` | SCALE_RISKLESS ($253-$500): $120 D1/C1 Caps + Pre-Split Gun |
| D17 | 2026-12-01 | `$145.22` | `$376.75` | **`$483.27`** | `+15.28` | `$659.89` | `$0.00` | `+113.05` | **`+219.57`** | `+396.19` | SCALE_RISKLESS ($253-$500): $120 D1/C1 Caps + Pre-Split Gun |
| D18 | 2026-12-02 | `$138.25` | `$384.36` | **`$498.76`** | `+15.49` | `$688.83` | `$0.00` | `+120.66` | **`+235.06`** | `+425.13` | SCALE_RISKLESS ($253-$500): $120 D1/C1 Caps + Pre-Split Gun |
| D19 | 2026-12-03 | `$131.28` | `$392.08` | **`$514.46`** | `+15.70` | `$718.07` | `$0.00` | `+128.38` | **`+250.76`** | `+454.37` | SCALE_RISKLESS ($253-$500): $120 D1/C1 Caps + Pre-Split Gun |
| D20 | 2026-12-04 | `$124.31` | `$399.92` | **`$531.32`** | `+16.86` | `$747.61` | `$0.00` | `+136.22` | **`+267.62`** | `+483.91` | MULTILEG_ATOMIC_UNLOCKED ($500-$1,003): >=3-Leg Atomic NegRisk + Pre-Split Gun |
| D21 | 2026-12-05 | `$117.34` | `$407.85` | **`$548.29`** | `+16.97` | `$777.42` | `$0.00` | `+144.15` | **`+284.59`** | `+513.72` | MULTILEG_ATOMIC_UNLOCKED ($500-$1,003): >=3-Leg Atomic NegRisk + Pre-Split Gun |
| D22 | 2026-12-06 | `$110.37` | `$415.87` | **`$565.38`** | `+17.09` | `$807.46` | `$0.00` | `+152.17` | **`+301.68`** | `+543.76` | MULTILEG_ATOMIC_UNLOCKED ($500-$1,003): >=3-Leg Atomic NegRisk + Pre-Split Gun |
| D23 | 2026-12-07 | `$103.40` | `$423.99` | **`$582.59`** | `+17.21` | `$837.75` | `$0.00` | `+160.29` | **`+318.89`** | `+574.05` | MULTILEG_ATOMIC_UNLOCKED ($500-$1,003): >=3-Leg Atomic NegRisk + Pre-Split Gun |
| D24 | 2026-12-08 | `$96.43` | `$432.21` | **`$599.90`** | `+17.31` | `$868.30` | `$0.00` | `+168.51` | **`+336.20`** | `+604.60` | MULTILEG_ATOMIC_UNLOCKED ($500-$1,003): >=3-Leg Atomic NegRisk + Pre-Split Gun |
| D25 | 2026-12-09 | `$89.46` | `$440.51` | **`$617.32`** | `+17.42` | `$899.09` | `$0.00` | `+176.81` | **`+353.62`** | `+635.39` | MULTILEG_ATOMIC_UNLOCKED ($500-$1,003): >=3-Leg Atomic NegRisk + Pre-Split Gun |
| D26 | 2026-12-10 | `$82.50` | `$448.88` | **`$634.87`** | `+17.55` | `$930.13` | `$0.00` | `+185.18` | **`+371.17`** | `+666.43` | MULTILEG_ATOMIC_UNLOCKED ($500-$1,003): >=3-Leg Atomic NegRisk + Pre-Split Gun |
| D27 | 2026-12-11 | `$75.53` | `$457.33` | **`$652.52`** | `+17.65` | `$961.43` | `$0.00` | `+193.63` | **`+388.82`** | `+697.73` | MULTILEG_ATOMIC_UNLOCKED ($500-$1,003): >=3-Leg Atomic NegRisk + Pre-Split Gun |
| D28 | 2026-12-12 | `$68.56` | `$465.85` | **`$670.28`** | `+17.76` | `$992.97` | `$0.00` | `+202.15` | **`+406.58`** | `+729.27` | MULTILEG_ATOMIC_UNLOCKED ($500-$1,003): >=3-Leg Atomic NegRisk + Pre-Split Gun |
| D29 | 2026-12-13 | `$61.59` | `$474.45` | **`$688.15`** | `+17.87` | `$1,024.76` | `$0.00` | `+210.75` | **`+424.45`** | `+761.06` | MULTILEG_ATOMIC_UNLOCKED ($500-$1,003): >=3-Leg Atomic NegRisk + Pre-Split Gun |
| D30 | 2026-12-14 | `$54.62` | `$483.11` | **`$706.14`** | `+17.99` | `$1,058.73` | `$0.00` | `+219.41` | **`+442.44`** | `+795.03` | MULTILEG_ATOMIC_UNLOCKED ($500-$1,003): >=3-Leg Atomic NegRisk + Pre-Split Gun |

---

## 4. Long-Horizon Depth-Capped Trajectories & Milestone ETAs

### 4.1 1-Day to 365-Day Summary Horizons (`$263.70` `SCALE` Anchor, Ex-VM per R3)

| Horizon | Date (UTC) | Cum VM (`R3`) | P25 Conservative (`Net`) | **P50 Base Finland (`Day PnL` / `Net`)** | P75 Low-Latency EU (`Net`) |
| :---: | :---: | :---: | :--- | :--- | :--- |
| **Day 1** | 2026-11-15 | `$0.00` | `$269.53` (`+5.83`) | **`$274.06`** (`+10.36/d` | **`+10.36`**) | `$280.52` (`+16.82`) |
| **Day 7** | 2026-11-21 | `$0.00` | `$306.63` (`+42.93`) | **`$342.84`** (`+12.28/d` | **`+79.14`**) | `$398.98` (`+135.28`) |
| **Day 14** | 2026-11-28 | `$0.00` | `$354.59` (`+90.89`) | **`$438.14`** (`+14.57/d` | **`+174.44`**) | `$574.83` (`+311.13`) |
| **Day 30** | 2026-12-14 | `$0.00` | `$483.11` (`+219.41`) | **`$706.14`** (`+17.99/d` | **`+442.44`**) | `$1,058.73` (`+795.03`) |
| **Day 60** | 2027-01-13 | `$0.00` | `$778.28` (`+514.58`) | **`$1,301.04`** (`+21.23/d` | **`+1,037.34`**) | `$2,123.38` (`+1,859.68`) |
| **Day 90** | 2027-02-12 | `$0.00` | `$1,107.49` (`+843.79`) | **`$1,955.05`** (`+22.33/d` | **`+1,691.35`**) | `$3,279.38` (`+3,015.68`) |
| **Day 180** | 2027-05-13 | `$0.00` | `$2,212.09` (`+1,948.39`) | **`$4,089.19`** (`+24.18/d` | **`+3,825.49`**) | `$6,837.08` (`+6,573.38`) |
| **Day 365** | 2027-11-14 | `$0.00` | `$4,699.41` (`+4,435.71`) | **`$8,562.49`** (`+24.18/d` | **`+8,298.79`**) | `$14,150.13` (`+13,886.43`) |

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

1. **Zero Unhedged Mid-Book LP & Non-Atomic Flash-Split Quarantine (`D-005` / `R-02` / `PCL-039`):** Under `PCL-039`, `LP_2A_COVER_FLOOR_COMPLETE_SET` (`enable_v8_lp_2a_cover_floor_complete_set = false`, `freeze_domain_a_auto_graduation = true`) and `S2` are paused live; `enable_v8_ws_flash_split_overround` remains `false`, and `CLASS_C` (`LP_2A_UNHEDGED_MIDBOOK_SHADOW`) + `FAMILY_L_MAKER_FOK_ENVELOPE` remain hard-blocked in Stage C.
2. **Stage G `168.0h` Certification Gate (`$253+` Unlocked):** Although `$263.70` clears the `$253` capital threshold (`0d`), cross-venue capital deployment remains gated on `168.0h` uncontaminated live shadow certification (`currently 54.46h` on Polymarket/Limitless, `0` Double-Zero incidents, ETA `2026-11-20 UTC`) and explicit Owner approval (`D-002`, `CA-ON`-legal `ForecastEx` + `STX Ontario`).
3. **Sub-`$500` Multi-Leg Sequential CLOB Quarantine (`D-007`):** Sequential `>=3`-leg CLOB baskets remain quarantined until reconciled NAV reaches `$500.00` (expected `P50` Day `19`), while atomic `<=2`-CLOB-leg `NegRisk` conversions operate safely.
