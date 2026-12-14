# Shadow Tournament Blueprint — `R0_45_CALENDAR_LADDER_MONOTONICITY_ARB`: Non-Crypto Multi-Rung Deadline & Spread Ladder Monotonicity Parity

**Generated UTC:** `2026-12-13 17:23 UTC` | **Source Notebook:** `colab/06_shadow_model_discovery_engine.ipynb`  
**Regime:** `R0_ATOMIC` | **Execution:** `POST_ONLY_MAKER` | **TTE Cap:** `48.0h`  
**Target File:** `src/directional_alpha/barbell_shadow_strategies.py` | **Crypto-Correlated:** `False`  
**Blueprint Verdict:** **`REJECT_BLUEPRINT`** | **Cumulative `DSR` Trials:** `107` (`+4` Colab trials)  
**1-In / 1-Out Prune Slot:** `R0_24_ESPORTS_BO3_BO5_MATCH_VS_HANDICAP_DOMINANCE`

## 1. Mechanism & Counterparty Edge
Captures strict dominance breaches where an earlier deadline or harder rung prices above a later/easier identical-subject sibling by >= 3c.

**Economic Rationale:**  
Fragmented Polymarket ladders temporarily violate monotone CDF axioms; quoting 0%-fee maker or atomic conversion locks structural surplus.

## 2. Oracle, Settlement & Void Parity Audit (`D-001` / `D-006` / `POL-29`)
- **Oracle Source:** Polymarket Intra-Event Sibling Ladder (UniversalArbVerifier exact rule parity)
- **Strictly Atomic / Single-Leg:** `True`
- **Void Parity Verified:** `True` — Requires identical event_id, identical resolution_source, zero 50-50 voids, and strictly single-leg/atomic execution (POL-29).

## 3. Glass-Box Pricing & Day-1 Exit Parity Formulas (`POL-28`)
- **Production Imports (stdlib only):** `['math', 're']` | **Tunable Constants:** `2/25` | **Est. LOC:** `90/150`

**Entry Pricing Rule:**
```text
if same_event_verified and p(earlier_rung) > p(later_rung) + 0.03: post 0%-fee maker on dominated cheaper rung
```

**Live Refreshed Exit `fair_prob` Formula (`barbell_live_fair_probs.json` parity):**
```text
fair_prob = clamp(neighbor_rung_bound, 0.01, 0.99); exit on monotonicity convergence or hold to resolution.
```

## 4. Offline Historical Replay (`CPCV(6,2)` & `POL-27` Pre-Screen)

| Metric | Value | Gate |
| :--- | :---: | :---: |
| Trades / Clusters | `41` / `12` (`19W/22L`) | `>= 15` (R0) / `>= 20` (B2) |
| Avg CLV | `-159.8 bps` | `>= +100.0 bps` |
| `1.5x` PnL / PF | `$+32.83` / `PF=1.15` | `> $0.00` / `>= 1.35` |
| `CI95_lo` / `LBO` | `-18.1606` / `$-40.54` | Both `> $0.00` |
| `CPCV(6,2)` Splits / `PBO` | `7/15` / `0.533` | `<= 0.20` |
| Deflated Sharpe (`n=107`) | `0.012` | Honest `DSR` |

**Blocking Blueprint Failures:** `OFFLINE_GATE_NOT_PASSED:REJECT_GLASSBOX_GATE`, `INSUFFICIENT_R0_CLUSTERS:12<15`, `R0_NONZERO_LOSSES:22`

> **Shadow-Only Deployment Rule:** Passing this offline blueprint ONLY authorizes wiring a read-only shadow track in `barbell_shadow_arena.py`. Live capital still requires `>= 20` real-time shadow clusters and `POL-27` graduation on `kraken-finland`.
