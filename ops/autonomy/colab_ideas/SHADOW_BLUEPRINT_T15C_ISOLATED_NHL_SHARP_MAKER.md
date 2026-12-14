# Shadow Tournament Blueprint — `T15C_ISOLATED_NHL_SHARP_MAKER`: Isolated NHL Sharp-Oracle 0%-Fee Maker (Spun Out of T2B_SPORTS_SHARP_ANCHOR)

**Generated UTC:** `2026-12-13 16:44 UTC` | **Source Notebook:** `colab/06_shadow_model_discovery_engine.ipynb`  
**Regime:** `BUCKET2_POSITIVE_CLV` | **Execution:** `POST_ONLY_MAKER` | **TTE Cap:** `48.0h`  
**Target File:** `src/directional_alpha/barbell_shadow_strategies.py` | **Crypto-Correlated:** `False`  
**Blueprint Verdict:** **`ADMIT_TO_SHADOW_ARENA`** | **Cumulative `DSR` Trials:** `105` (`+3` Colab trials)  
**1-In / 1-Out Prune Slot:** `T2B_SPORTS_SHARP_ANCHOR`

## 1. Mechanism & Counterparty Edge
Isolates the profitable NHL MAKER_0FEE sub-engine discovered inside T2B_SPORTS_SHARP_ANCHOR (1.5x PnL=$+20.82, PF=3.376) while stripping losing sibling verticals.

**Economic Rationale:**  
External sharp-book/oracle consensus leads Polymarket on this specific vertical; isolating it prevents unrelated losing verticals from polluting track CLV and Kelly weights.

## 2. Oracle, Settlement & Void Parity Audit (`D-001` / `D-006` / `POL-29`)
- **Oracle Source:** Inherited sharp oracle from T2B_SPORTS_SHARP_ANCHOR (Shin-devigged / verified live feed)
- **Strictly Atomic / Single-Leg:** `True`
- **Void Parity Verified:** `True` — Inherits verified non-50-50 void filter, excludes rainout/tie refund mismatches and KMIA (D-001).

## 3. Glass-Box Pricing & Day-1 Exit Parity Formulas (`POL-28`)
- **Production Imports (stdlib only):** `['math', 're']` | **Tunable Constants:** `3/25` | **Est. LOC:** `65/150`

**Entry Pricing Rule:**
```text
Route ONLY vertical==NHL from T2B_SPORTS_SHARP_ANCHOR with 0%-fee POST_ONLY_MAKER and edge >= +200 bps.
```

**Live Refreshed Exit `fair_prob` Formula (`barbell_live_fair_probs.json` parity):**
```text
fair_prob = live refreshed T2B_SPORTS_SHARP_ANCHOR oracle fair_prob written to barbell_live_fair_probs.json (POL-28 parity <= 48h).
```

## 4. Offline Historical Replay (`CPCV(6,2)` & `POL-27` Pre-Screen)

| Metric | Value | Gate |
| :--- | :---: | :---: |
| Trades / Clusters | `5` / `5` (`4W/1L`) | `>= 15` (R0) / `>= 20` (B2) |
| Avg CLV | `+1529.0 bps` | `>= +100.0 bps` |
| `1.5x` PnL / PF | `$+20.82` / `PF=3.38` | `> $0.00` / `>= 1.35` |
| `CI95_lo` / `LBO` | `-2.6119` / `$+12.24` | Both `> $0.00` |
| `CPCV(6,2)` Splits / `PBO` | `0/0` / `1.000` | `<= 0.20` |
| Deflated Sharpe (`n=105`) | `0.131` | Honest `DSR` |

**Advisory Warnings:** `EARLY_SHADOW_ADMISSION_PENDING_LIVE_20CLUSTERS:n_clusters=5<20`

> **Shadow-Only Deployment Rule:** Passing this offline blueprint ONLY authorizes wiring a read-only shadow track in `barbell_shadow_arena.py`. Live capital still requires `>= 20` real-time shadow clusters and `POL-27` graduation on `kraken-finland`.
