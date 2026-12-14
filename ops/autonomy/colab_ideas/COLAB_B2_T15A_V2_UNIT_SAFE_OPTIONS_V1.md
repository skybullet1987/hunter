# Glass-Box Idea Card — `COLAB_B2_T15A_V2_UNIT_SAFE_OPTIONS_V1`: Unit-Safe Single-Stock & Futures-Basis (CL=F / GC=F / ^GSPC) Option-Chain Digital Maker

**Generated UTC:** `2026-12-14 19:24 UTC`  
**Source Notebook:** `colab/11_unit_safe_equity_and_futures_options_digital_backtest.ipynb`  
**Regime:** `BUCKET2_POSITIVE_CLV` | **Artifact Type:** `PURE_PYTHON_SHADOW_SPEC`  
**Target Dominus File:** `src/directional_alpha/barbell_shadow_strategies.py`  
**Gate Verdict:** **`REJECT_GLASSBOX_GATE`**

## 1. Plain-English Mechanism & Economic Edge
Eliminates ETF-vs-futures unit basis errors via log-moneyness projection K_opt = S_opt * (K_contract / S_futures) and tests 0%-fee POST_ONLY_MAKER digital pricing against Polymarket TradFi threshold markets.

**Why the Edge Exists (Structural / Behavioral Mechanism):**  
Retail prediction markets price round-number equity/commodity strikes with flat intuition rather than RTH variance-clock + put-skew Breeden-Litzenberger digital density.

## 2. Exact Deterministic Rule / Formula (Zero Black Box)
```text
1. Resolve unit-safe underlying (NVDA/TSLA/AAPL/MSFT 1:1; WTI->CL=F spot + USO IV at K_opt = S_USO*(K_WTI/S_CL=F); Gold->GC=F + GLD; SPX->^GSPC + SPY).
2. Fail-closed if K_contract / S_underlying outside [0.60, 1.65] (commodities/index) or [0.45, 2.20] (equities).
3. Admit to shadow ONLY if POL-27 passes (>=20 clusters, CLV >= +100 bps, 1.5x PF >= 1.35, CPCV PBO <= 0.20).
```

## 3. UMA Dispute, Atomicity (`POL-29`) & Failure-Mode Audit
Single-leg 0%-fee POST_ONLY_MAKER (zero multi-leg legging risk per POL-29; official exchange closing print oracle).

## 4. `CPCV(6, 2)` & `POL-27` Statistical Proof

| Metric | Value | Gate Requirement |
| :--- | :---: | :---: |
| Trades / Clusters | `0` / `0` (`0W/0L`) | `>= 15` (R0) / `>= 20` (Bucket 2) |
| Avg CLV | `+0.0 bps` | `>= +100.0 bps` (`POL-27`) |
| `1.5x`-Stressed PnL / PF | `$+0.00` / `PF=0.00` | `> $0.00` / `PF >= 1.35` |
| Cluster `CI95_lo` / `LBO` | `None` / `$+0.00` | Both `> $0.00` |
| `CPCV(6,2)` OOS Splits / `PBO` | `0/0` / `PBO=1.000` | `PBO <= 0.20` |
| Deflated Sharpe (`n_trials=128`) | `DSR=0.000` | Honest trial tracking |
| Glass-Box Firewall | `True` | Zero ML weights / pure stdlib |

**Blocking Gate Items:** `INSUFFICIENT_CLUSTERS:0<20`, `POL27_CLV_BELOW_100BPS:0.0<100.0`, `POL28_NON_MAKER_ENTRY_FORBIDDEN_IN_BUCKET2`, `POL27_PF_15X_LOW:0.000<1.35`, `POL27_CI95_LO_NONPOSITIVE:-inf`, `POL27_LBO_15X_NONPOSITIVE:0.0000`, `CPCV_PBO_TOO_HIGH:1.000>0.2`

