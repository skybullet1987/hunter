# Shadow Tournament Blueprint — `T14C_NONCRYPTO_PRECLOSE_CONVERGENCE_MAKER`: Non-Crypto Official-Clock Pre-Close Convergence Maker (T4I Generalization)

**Generated UTC:** `2026-12-13 14:38 UTC` | **Source Notebook:** `colab/06_shadow_model_discovery_engine.ipynb`  
**Regime:** `BUCKET2_POSITIVE_CLV` | **Execution:** `POST_ONLY_MAKER` | **TTE Cap:** `12.0h`  
**Target File:** `src/directional_alpha/barbell_shadow_strategies.py` | **Crypto-Correlated:** `False`  
**Blueprint Verdict:** **`REJECT_BLUEPRINT`** | **Cumulative `DSR` Trials:** `105` (`+3` Colab trials)  
**1-In / 1-Out Prune Slot:** `R0_24_ESPORTS_BO3_BO5_MATCH_VS_HANDICAP_DOMINANCE`

## 1. Mechanism & Counterparty Edge
Generalizes T4I closing-hour certainty drift into zero-dispute non-crypto official-clock markets 2h-12h before expiry.

**Economic Rationale:**  
Stale retail offers lag public convergence in final pre-close hours; 0%-fee maker execution preserves full carry.

## 2. Oracle, Settlement & Void Parity Audit (`D-001` / `D-006` / `POL-29`)
- **Oracle Source:** Polymarket CLOB L2 + Verified Official Resolution URL Clock
- **Strictly Atomic / Single-Leg:** `True`
- **Void Parity Verified:** `True` — Requires explicit https:// official URL, non-geopolitics, zero historical series disputes, and excludes 50-50 outcome markets.

## 3. Glass-Box Pricing & Day-1 Exit Parity Formulas (`POL-28`)
- **Production Imports (stdlib only):** `['math', 're']` | **Tunable Constants:** `4/25` | **Est. LOC:** `80/150`

**Entry Pricing Rule:**
```text
if has_official_url and 1.0 <= tte_h <= 12.0 and 0.82 <= fav_px <= 0.96 and not is_crypto: quote POST_ONLY_MAKER at fav_px - 0.01
```

**Live Refreshed Exit `fair_prob` Formula (`barbell_live_fair_probs.json` parity):**
```text
fair_prob = clamp(fav_px + 0.015 * (1.0 - tte_h / 12.0), 0.02, 0.99); hold to natural resolution under POL-28 unless sharp reversal > 500 bps.
```

## 4. Offline Historical Replay (`CPCV(6,2)` & `POL-27` Pre-Screen)

| Metric | Value | Gate |
| :--- | :---: | :---: |
| Trades / Clusters | `1` / `1` (`1W/0L`) | `>= 15` (R0) / `>= 20` (B2) |
| Avg CLV | `-500.0 bps` | `>= +100.0 bps` |
| `1.5x` PnL / PF | `$+2.08` / `PF=99.00` | `> $0.00` / `>= 1.35` |
| `CI95_lo` / `LBO` | `None` / `$+0.00` | Both `> $0.00` |
| `CPCV(6,2)` Splits / `PBO` | `0/0` / `1.000` | `<= 0.20` |
| Deflated Sharpe (`n=105`) | `0.000` | Honest `DSR` |

**Blocking Blueprint Failures:** `OFFLINE_GATE_NOT_PASSED:REJECT_GLASSBOX_GATE`, `INSUFFICIENT_CLUSTERS:1<20`, `POL27_CLV_BELOW_100BPS:-500.0<100.0`, `POL27_CI95_LO_NONPOSITIVE:-inf`, `POL27_LBO_15X_NONPOSITIVE:0.0000`, `CPCV_PBO_TOO_HIGH:1.000>0.2`

> **Shadow-Only Deployment Rule:** Passing this offline blueprint ONLY authorizes wiring a read-only shadow track in `barbell_shadow_arena.py`. Live capital still requires `>= 20` real-time shadow clusters and `POL-27` graduation on `kraken-finland`.
