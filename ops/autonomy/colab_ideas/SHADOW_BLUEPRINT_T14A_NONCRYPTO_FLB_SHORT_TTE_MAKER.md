# Shadow Tournament Blueprint — `T14A_NONCRYPTO_FLB_SHORT_TTE_MAKER`: Non-Crypto Short-TTE Favorite-Longshot Bias 0%-Fee Maker

**Generated UTC:** `2026-12-13 14:38 UTC` | **Source Notebook:** `colab/06_shadow_model_discovery_engine.ipynb`  
**Regime:** `BUCKET2_POSITIVE_CLV` | **Execution:** `POST_ONLY_MAKER` | **TTE Cap:** `48.0h`  
**Target File:** `src/directional_alpha/barbell_shadow_strategies.py` | **Crypto-Correlated:** `False`  
**Blueprint Verdict:** **`REJECT_BLUEPRINT`** | **Cumulative `DSR` Trials:** `105` (`+3` Colab trials)  
**1-In / 1-Out Prune Slot:** `R0_24_ESPORTS_BO3_BO5_MATCH_VS_HANDICAP_DOMINANCE`

## 1. Mechanism & Counterparty Edge
Retail participants systematically overpay for sub-25c longshots on non-crypto events inside 48h of expiry.

**Economic Rationale:**  
Quoting 0%-fee POST_ONLY_MAKER 1c better than touch on 78c-93c favorites harvests structural FLB without paying taker fees or adding crypto correlation.

## 2. Oracle, Settlement & Void Parity Audit (`D-001` / `D-006` / `POL-29`)
- **Oracle Source:** Polymarket CLOB L2 + Official Event Clock (Verified URL Only)
- **Strictly Atomic / Single-Leg:** `True`
- **Void Parity Verified:** `True` — Excludes 50-50 outcome markets, rainout-prone cricket/baseball voids, geopolitics, KMIA (D-001), and niche dispute domains.

## 3. Glass-Box Pricing & Day-1 Exit Parity Formulas (`POL-28`)
- **Production Imports (stdlib only):** `['math', 're']` | **Tunable Constants:** `4/25` | **Est. LOC:** `85/150`

**Entry Pricing Rule:**
```text
if 2.0 <= tte_h <= 48.0 and 0.72 <= fav_px <= 0.93 and has_official_url and not is_crypto: quote POST_ONLY_MAKER at fav_px - 0.01
```

**Live Refreshed Exit `fair_prob` Formula (`barbell_live_fair_probs.json` parity):**
```text
fair_prob = clamp(clob_mid_fav + flb_bias_adj(fav_px), 0.01, 0.99); POL-28 disables -25% MTM stops <= 48h; salvage only on oracle/mid reversal >= 400 bps.
```

## 4. Offline Historical Replay (`CPCV(6,2)` & `POL-27` Pre-Screen)

| Metric | Value | Gate |
| :--- | :---: | :---: |
| Trades / Clusters | `13` / `12` (`9W/4L`) | `>= 15` (R0) / `>= 20` (B2) |
| Avg CLV | `-1334.6 bps` | `>= +100.0 bps` |
| `1.5x` PnL / PF | `$-22.98` / `PF=0.43` | `> $0.00` / `>= 1.35` |
| `CI95_lo` / `LBO` | `-5.0582` / `$-26.36` | Both `> $0.00` |
| `CPCV(6,2)` Splits / `PBO` | `3/15` / `0.800` | `<= 0.20` |
| Deflated Sharpe (`n=105`) | `0.000` | Honest `DSR` |

**Blocking Blueprint Failures:** `OFFLINE_GATE_NOT_PASSED:REJECT_GLASSBOX_GATE`, `INSUFFICIENT_CLUSTERS:12<20`, `POL27_CLV_BELOW_100BPS:-1334.6<100.0`, `POL27_PF_15X_LOW:0.426<1.35`, `POL27_CI95_LO_NONPOSITIVE:-5.0582`, `POL27_LBO_15X_NONPOSITIVE:-26.3564`, `CPCV_PBO_TOO_HIGH:0.800>0.2`

> **Shadow-Only Deployment Rule:** Passing this offline blueprint ONLY authorizes wiring a read-only shadow track in `barbell_shadow_arena.py`. Live capital still requires `>= 20` real-time shadow clusters and `POL-27` graduation on `kraken-finland`.
