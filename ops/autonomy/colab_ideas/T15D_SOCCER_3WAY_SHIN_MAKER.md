# Shadow Tournament Blueprint — `T15D_SOCCER_3WAY_SHIN_MAKER`: Isolated Soccer 3-Way Shin-Devigged Moneyline Maker

**Generated UTC:** `2026-12-14 18:13 UTC` | **Source Notebook:** `colab/09_historical_time_machine_sports_and_options_smile.ipynb`  
**Regime:** `BUCKET2_POSITIVE_CLV` | **Execution:** `POST_ONLY_MAKER` | **TTE Cap:** `36.0h`  
**Target File:** `src/directional_alpha/barbell_shadow_strategies.py` | **Crypto-Correlated:** `False`  
**Blueprint Verdict:** **`REJECT_BLUEPRINT`** | **Cumulative `DSR` Trials:** `123` (`+2` Colab trials)  
**1-In / 1-Out Prune Slot:** `R0_24_ESPORTS_BO3_BO5_MATCH_VS_HANDICAP_DOMINANCE`

## 1. Mechanism & Counterparty Edge
De-vigs 3-way regulation Soccer match triples (Home/Draw/Away + external sharp book) via exact Shin equilibrium and posts 0%-fee pre-match maker quotes.

**Economic Rationale:**  
Real-L2 granular telemetry showed T2B Soccer ML at +2,950 bps CLV (PF=3.61) once decoupled from toxic NBA/Tennis ML; 3-way Draw accounting eliminates 2-way devig distortion.

## 2. Oracle, Settlement & Void Parity Audit (`D-001` / `D-006` / `POL-29`)
- **Oracle Source:** Kalshi KXEPLGAME/KXUCLGAME + ESPN/Pinnacle 3-way regulation lines + Official League Scoreboard
- **Strictly Atomic / Single-Leg:** `True`
- **Void Parity Verified:** `True` — 90-minute regulation + stoppage time only (Draw is explicit 3rd outcome; postponed >48h void parity guarded; 0% KMIA/geopolitics exposure).

## 3. Glass-Box Pricing & Day-1 Exit Parity Formulas (`POL-28`)
- **Production Imports (stdlib only):** `['math', 're']` | **Tunable Constants:** `4/25` | **Est. LOC:** `95/150`

**Entry Pricing Rule:**
```text
p_shin = shin_devig_probs([p_home_raw, p_draw_raw, p_away_raw]); quote POST_ONLY_MAKER at min(best_bid + tick, p_shin[i] - 0.015) when edge >= +150 bps
```

**Live Refreshed Exit `fair_prob` Formula (`barbell_live_fair_probs.json` parity):**
```text
fair_prob_yes = shin_devig_probs([p_home_live, p_draw_live, p_away_live])[i] refreshed into markets_by_track
```

## 4. Offline Historical Replay (`CPCV(6,2)` & `POL-27` Pre-Screen)

| Metric | Value | Gate |
| :--- | :---: | :---: |
| Trades / Clusters | `0` / `0` (`0W/0L`) | `>= 15` (R0) / `>= 20` (B2) |
| Avg CLV | `+0.0 bps` | `>= +100.0 bps` |
| `1.5x` PnL / PF | `$+0.00` / `PF=0.00` | `> $0.00` / `>= 1.35` |
| `CI95_lo` / `LBO` | `None` / `$+0.00` | Both `> $0.00` |
| `CPCV(6,2)` Splits / `PBO` | `0/0` / `1.000` | `<= 0.20` |
| Deflated Sharpe (`n=123`) | `0.000` | Honest `DSR` |

**Blocking Blueprint Failures:** `OFFLINE_GATE_NOT_PASSED:REJECT_GLASSBOX_GATE`, `INSUFFICIENT_CLUSTERS:0<20`, `POL27_CLV_BELOW_100BPS:0.0<100.0`, `POL28_NON_MAKER_ENTRY_FORBIDDEN_IN_BUCKET2`, `POL27_PF_15X_LOW:0.000<1.35`, `POL27_CI95_LO_NONPOSITIVE:-inf`, `POL27_LBO_15X_NONPOSITIVE:0.0000`, `CPCV_PBO_TOO_HIGH:1.000>0.2`

> **Shadow-Only Deployment Rule:** Passing this offline blueprint ONLY authorizes wiring a read-only shadow track in `barbell_shadow_arena.py`. Live capital still requires `>= 20` real-time shadow clusters and `POL-27` graduation on `kraken-finland`.
