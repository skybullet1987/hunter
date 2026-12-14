# Shadow Tournament Blueprint — `T15C_ISOLATED_CRYPTO_SHARP_MAKER`: Isolated CRYPTO Sharp-Oracle 0%-Fee Maker (Spun Out of T4C_MIDRANGE_DERIBIT_IV_SKEW)

**Generated UTC:** `2026-12-13 17:23 UTC` | **Source Notebook:** `colab/06_shadow_model_discovery_engine.ipynb`  
**Regime:** `BUCKET2_POSITIVE_CLV` | **Execution:** `POST_ONLY_MAKER` | **TTE Cap:** `48.0h`  
**Target File:** `src/directional_alpha/barbell_shadow_strategies.py` | **Crypto-Correlated:** `True`  
**Blueprint Verdict:** **`REJECT_BLUEPRINT`** | **Cumulative `DSR` Trials:** `107` (`+4` Colab trials)  
**1-In / 1-Out Prune Slot:** `R0_24_ESPORTS_BO3_BO5_MATCH_VS_HANDICAP_DOMINANCE`

## 1. Mechanism & Counterparty Edge
Isolates the profitable CRYPTO TAKER_OR_UNSPEC sub-engine discovered inside T4C_MIDRANGE_DERIBIT_IV_SKEW (1.5x PnL=$+482.93, PF=4.623) while stripping losing sibling verticals.

**Economic Rationale:**  
External sharp-book/oracle consensus leads Polymarket on this specific vertical; isolating it prevents unrelated losing verticals from polluting track CLV and Kelly weights.

## 2. Oracle, Settlement & Void Parity Audit (`D-001` / `D-006` / `POL-29`)
- **Oracle Source:** Inherited sharp oracle from T4C_MIDRANGE_DERIBIT_IV_SKEW (Shin-devigged / verified live feed)
- **Strictly Atomic / Single-Leg:** `True`
- **Void Parity Verified:** `True` — Inherits verified non-50-50 void filter, excludes rainout/tie refund mismatches and KMIA (D-001).

## 3. Glass-Box Pricing & Day-1 Exit Parity Formulas (`POL-28`)
- **Production Imports (stdlib only):** `['math', 're']` | **Tunable Constants:** `3/25` | **Est. LOC:** `65/150`

**Entry Pricing Rule:**
```text
Route ONLY vertical==CRYPTO from T4C_MIDRANGE_DERIBIT_IV_SKEW with 0%-fee POST_ONLY_MAKER and edge >= +200 bps.
```

**Live Refreshed Exit `fair_prob` Formula (`barbell_live_fair_probs.json` parity):**
```text
fair_prob = live refreshed T4C_MIDRANGE_DERIBIT_IV_SKEW oracle fair_prob written to barbell_live_fair_probs.json (POL-28 parity <= 48h).
```

## 4. Offline Historical Replay (`CPCV(6,2)` & `POL-27` Pre-Screen)

| Metric | Value | Gate |
| :--- | :---: | :---: |
| Trades / Clusters | `37` / `20` (`24W/13L`) | `>= 15` (R0) / `>= 20` (B2) |
| Avg CLV | `+276.7 bps` | `>= +100.0 bps` |
| `1.5x` PnL / PF | `$+482.93` / `PF=4.62` | `> $0.00` / `>= 1.35` |
| `CI95_lo` / `LBO` | `9.4736` / `$+382.60` | Both `> $0.00` |
| `CPCV(6,2)` Splits / `PBO` | `14/15` / `0.067` | `<= 0.20` |
| Deflated Sharpe (`n=107`) | `0.876` | Honest `DSR` |

**Blocking Blueprint Failures:** `OFFLINE_GATE_NOT_PASSED:REJECT_GLASSBOX_GATE`, `POL28_NON_MAKER_ENTRY_FORBIDDEN_IN_BUCKET2`

**Advisory Warnings:** `CRYPTO_CORRELATED_LOW_DIVERSIFICATION_PRIORITY`

> **Shadow-Only Deployment Rule:** Passing this offline blueprint ONLY authorizes wiring a read-only shadow track in `barbell_shadow_arena.py`. Live capital still requires `>= 20` real-time shadow clusters and `POL-27` graduation on `kraken-finland`.
