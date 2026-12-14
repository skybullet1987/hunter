# Shadow Tournament Blueprint — `T14B_NONCRYPTO_OVERREACTION_SNAPBACK_MAKER`: Non-Crypto Intraday Liquidity-Shock Snapback Maker

**Generated UTC:** `2026-12-13 14:38 UTC` | **Source Notebook:** `colab/06_shadow_model_discovery_engine.ipynb`  
**Regime:** `BUCKET2_POSITIVE_CLV` | **Execution:** `POST_ONLY_MAKER` | **TTE Cap:** `48.0h`  
**Target File:** `src/directional_alpha/barbell_shadow_strategies.py` | **Crypto-Correlated:** `False`  
**Blueprint Verdict:** **`REJECT_BLUEPRINT`** | **Cumulative `DSR` Trials:** `105` (`+3` Colab trials)  
**1-In / 1-Out Prune Slot:** `R0_24_ESPORTS_BO3_BO5_MATCH_VS_HANDICAP_DOMINANCE`

## 1. Mechanism & Counterparty Edge
Thin non-crypto binary orderbooks overshoot by >=9c on impatient sweeps without fundamental resolution changes.

**Economic Rationale:**  
Providing 0%-fee passive counter-flow 1.5c inside the shock captures mean reversion while avoiding crypto factor caps.

## 2. Oracle, Settlement & Void Parity Audit (`D-001` / `D-006` / `POL-29`)
- **Oracle Source:** Polymarket CLOB Rolling 4h Mid + Official Event Clock
- **Strictly Atomic / Single-Leg:** `True`
- **Void Parity Verified:** `True` — Strictly blocks terminal/clinched moves (mid outside [0.18, 0.82]), 50-50 void markets, geopolitics, and KMIA (D-001).

## 3. Glass-Box Pricing & Day-1 Exit Parity Formulas (`POL-28`)
- **Production Imports (stdlib only):** `['math', 're']` | **Tunable Constants:** `5/25` | **Est. LOC:** `95/150`

**Entry Pricing Rule:**
```text
if 2.0 <= tte_h <= 48.0 and 0.15 <= yes_px <= 0.85 and abs(ret_4h) >= 0.07: quote POST_ONLY_MAKER counter-side at side_px - 0.015
```

**Live Refreshed Exit `fair_prob` Formula (`barbell_live_fair_probs.json` parity):**
```text
fair_prob = clamp(pre_shock_ema_4h, 0.05, 0.95); take early TP on >= +35% ROI or 6c reversion; salvage if 4h momentum continues >= 10c against.
```

## 4. Offline Historical Replay (`CPCV(6,2)` & `POL-27` Pre-Screen)

| Metric | Value | Gate |
| :--- | :---: | :---: |
| Trades / Clusters | `10` / `8` (`2W/8L`) | `>= 15` (R0) / `>= 20` (B2) |
| Avg CLV | `-1287.5 bps` | `>= +100.0 bps` |
| `1.5x` PnL / PF | `$-47.63` / `PF=0.40` | `> $0.00` / `>= 1.35` |
| `CI95_lo` / `LBO` | `-10.0` / `$-54.84` | Both `> $0.00` |
| `CPCV(6,2)` Splits / `PBO` | `1/15` / `0.933` | `<= 0.20` |
| Deflated Sharpe (`n=105`) | `0.001` | Honest `DSR` |

**Blocking Blueprint Failures:** `OFFLINE_GATE_NOT_PASSED:REJECT_GLASSBOX_GATE`, `INSUFFICIENT_CLUSTERS:8<20`, `POL27_CLV_BELOW_100BPS:-1287.5<100.0`, `POL27_PF_15X_LOW:0.405<1.35`, `POL27_CI95_LO_NONPOSITIVE:-10.0000`, `POL27_LBO_15X_NONPOSITIVE:-54.8428`, `CPCV_PBO_TOO_HIGH:0.933>0.2`

> **Shadow-Only Deployment Rule:** Passing this offline blueprint ONLY authorizes wiring a read-only shadow track in `barbell_shadow_arena.py`. Live capital still requires `>= 20` real-time shadow clusters and `POL-27` graduation on `kraken-finland`.
