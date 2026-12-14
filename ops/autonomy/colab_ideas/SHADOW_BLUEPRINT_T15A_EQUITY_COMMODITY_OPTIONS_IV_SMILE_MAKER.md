# Shadow Tournament Blueprint — `T15A_EQUITY_COMMODITY_OPTIONS_IV_SMILE_MAKER`: Equity & Commodity Live Options IV Smile 0%-Fee Maker

**Generated UTC:** `2026-12-13 17:23 UTC` | **Source Notebook:** `colab/06_shadow_model_discovery_engine.ipynb`  
**Regime:** `BUCKET2_POSITIVE_CLV` | **Execution:** `POST_ONLY_MAKER` | **TTE Cap:** `48.0h`  
**Target File:** `src/directional_alpha/barbell_shadow_strategies.py` | **Crypto-Correlated:** `False`  
**Blueprint Verdict:** **`REJECT_BLUEPRINT`** | **Cumulative `DSR` Trials:** `107` (`+4` Colab trials)  
**1-In / 1-Out Prune Slot:** `R0_24_ESPORTS_BO3_BO5_MATCH_VS_HANDICAP_DOMINANCE`

## 1. Mechanism & Counterparty Edge
Prices Polymarket equity/index/commodity digital thresholds (AAPL/MSFT/AMZN/META/TSLA/GOOGL/NVDA/SPX/GOLD/WTI) using live options IV smiles (CBOE IV / moneyness-scaled ETF option chains) instead of the crude historical vol that killed T2E.

**Economic Rationale:**  
Options desks reprice skew & event volatility instantaneously while Polymarket retail equity/gold books lag with wide 0%-fee maker spreads (0% crypto correlation).

## 2. Oracle, Settlement & Void Parity Audit (`D-001` / `D-006` / `POL-29`)
- **Oracle Source:** Live Options IV Smile (yfinance ETF/equity chains + CBOE ^VIX/^VXN/^GVZ/^OVX)
- **Strictly Atomic / Single-Leg:** `True`
- **Void Parity Verified:** `True` — Targets official exchange close/spot settlement contracts; excludes split/dividend adjustment ambiguities, 50-50 voids, and KMIA (D-001).

## 3. Glass-Box Pricing & Day-1 Exit Parity Formulas (`POL-28`)
- **Production Imports (stdlib only):** `['math', 're']` | **Tunable Constants:** `4/25` | **Est. LOC:** `115/150`

**Entry Pricing Rule:**
```text
p_iv = N(d2(S_t, K, iv_smile(K,T), T)); if |p_iv - pm_mid| >= 0.045 and 2h <= tte_h <= 48h: quote 0%-fee POST_ONLY_MAKER +1c inside bestBid
```

**Live Refreshed Exit `fair_prob` Formula (`barbell_live_fair_probs.json` parity):**
```text
fair_prob = clamp(live_iv_smile_prob(S_t, K, iv_smile_t, T_t), 0.01, 0.99) written to barbell_live_fair_probs.json (POL-28 parity <= 48h).
```

## 4. Offline Historical Replay (`CPCV(6,2)` & `POL-27` Pre-Screen)

| Metric | Value | Gate |
| :--- | :---: | :---: |
| Trades / Clusters | `119` / `48` (`62W/57L`) | `>= 15` (R0) / `>= 20` (B2) |
| Avg CLV | `-531.5 bps` | `>= +100.0 bps` |
| `1.5x` PnL / PF | `$-78.68` / `PF=0.86` | `> $0.00` / `>= 1.35` |
| `CI95_lo` / `LBO` | `-7.5406` / `$-151.25` | Both `> $0.00` |
| `CPCV(6,2)` Splits / `PBO` | `5/15` / `0.667` | `<= 0.20` |
| Deflated Sharpe (`n=107`) | `0.002` | Honest `DSR` |

**Blocking Blueprint Failures:** `OFFLINE_GATE_NOT_PASSED:REJECT_GLASSBOX_GATE`, `POL27_CLV_BELOW_100BPS:-531.6<100.0`, `POL27_PF_15X_LOW:0.862<1.35`, `POL27_CI95_LO_NONPOSITIVE:-7.5406`, `POL27_LBO_15X_NONPOSITIVE:-151.2486`, `CPCV_PBO_TOO_HIGH:0.667>0.2`

> **Shadow-Only Deployment Rule:** Passing this offline blueprint ONLY authorizes wiring a read-only shadow track in `barbell_shadow_arena.py`. Live capital still requires `>= 20` real-time shadow clusters and `POL-27` graduation on `kraken-finland`.
