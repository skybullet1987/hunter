# Shadow Tournament Blueprint — `T15B_INTRA_EVENT_SIBLING_CURVE_MAKER`: Intra-Event Sibling Ladder Curve Interpolation 0%-Fee Maker

**Generated UTC:** `2026-12-13 17:23 UTC` | **Source Notebook:** `colab/06_shadow_model_discovery_engine.ipynb`  
**Regime:** `BUCKET2_POSITIVE_CLV` | **Execution:** `POST_ONLY_MAKER` | **TTE Cap:** `48.0h`  
**Target File:** `src/directional_alpha/barbell_shadow_strategies.py` | **Crypto-Correlated:** `False`  
**Blueprint Verdict:** **`REJECT_BLUEPRINT`** | **Cumulative `DSR` Trials:** `107` (`+4` Colab trials)  
**1-In / 1-Out Prune Slot:** `R0_24_ESPORTS_BO3_BO5_MATCH_VS_HANDICAP_DOMINANCE`

## 1. Mechanism & Counterparty Edge
Uses liquid neighboring rungs inside the same Polymarket event as an internal sharp oracle to quote 0%-fee maker orders on lagging middle rungs (>= 450 bps off curve).

**Economic Rationale:**  
Main lines reprice instantly on news while adjacent alt-lines/deadlines lag; neighbor interpolation anchors fair value without paid external feeds.

## 2. Oracle, Settlement & Void Parity Audit (`D-001` / `D-006` / `POL-29`)
- **Oracle Source:** Polymarket Intra-Event Liquid Neighbor Rungs (strictly same event_id & rule_hash)
- **Strictly Atomic / Single-Leg:** `True`
- **Void Parity Verified:** `True` — Same-event identical settlement rules, excludes geopolitics, 50-50 voids, and KMIA (D-001).

## 3. Glass-Box Pricing & Day-1 Exit Parity Formulas (`POL-28`)
- **Production Imports (stdlib only):** `['math', 're']` | **Tunable Constants:** `4/25` | **Est. LOC:** `95/150`

**Entry Pricing Rule:**
```text
p_curve = p_lo + w * (p_hi - p_lo); if abs(p_curve - p_mid) >= 0.045 and 2h <= tte_h <= 48h: quote POST_ONLY_MAKER 0.5c inside touch
```

**Live Refreshed Exit `fair_prob` Formula (`barbell_live_fair_probs.json` parity):**
```text
fair_prob = clamp(p_lo_live + w * (p_hi_live - p_lo_live), 0.01, 0.99) written to barbell_live_fair_probs.json (POL-28 parity).
```

## 4. Offline Historical Replay (`CPCV(6,2)` & `POL-27` Pre-Screen)

| Metric | Value | Gate |
| :--- | :---: | :---: |
| Trades / Clusters | `77` / `21` (`27W/50L`) | `>= 15` (R0) / `>= 20` (B2) |
| Avg CLV | `-123.9 bps` | `>= +100.0 bps` |
| `1.5x` PnL / PF | `$+68.91` / `PF=1.14` | `> $0.00` / `>= 1.35` |
| `CI95_lo` / `LBO` | `-12.363` / `$-9.33` | Both `> $0.00` |
| `CPCV(6,2)` Splits / `PBO` | `10/15` / `0.333` | `<= 0.20` |
| Deflated Sharpe (`n=107`) | `0.013` | Honest `DSR` |

**Blocking Blueprint Failures:** `OFFLINE_GATE_NOT_PASSED:REJECT_GLASSBOX_GATE`, `POL27_CLV_BELOW_100BPS:-123.9<100.0`, `POL27_PF_15X_LOW:1.138<1.35`, `POL27_CI95_LO_NONPOSITIVE:-12.3630`, `POL27_LBO_15X_NONPOSITIVE:-9.3266`, `CPCV_PBO_TOO_HIGH:0.333>0.2`

> **Shadow-Only Deployment Rule:** Passing this offline blueprint ONLY authorizes wiring a read-only shadow track in `barbell_shadow_arena.py`. Live capital still requires `>= 20` real-time shadow clusters and `POL-27` graduation on `kraken-finland`.
