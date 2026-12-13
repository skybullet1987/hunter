# Glass-Box Idea Card — `COLAB_EMPIRICAL_T5G_AND_CLI_V1`: Empirical Holdout Proof: Real Binance 1m Barrier Wicks & Per-ICAO NWS CLI vs. METAR Cushions

**Generated UTC:** `2026-12-13 04:04 UTC`  
**Source Notebook:** `colab/05_empirical_validation.ipynb`  
**Regime:** `BUCKET2_POSITIVE_CLV` | **Artifact Type:** `PARAMETRIC_LOOKUP_TABLE`  
**Target Dominus File:** `src/polymarket_research/barrier_onetouch_svi_engine.py & weather_metar_engine.py`  
**Gate Verdict:** **`PROPOSAL_PENDING_REPLAY`**

## 1. Plain-English Mechanism & Economic Edge
Validates the 4-parameter T5G wick-touch correction directly on real finalized Binance 1-minute BTCUSDT/ETHUSDT candles (50% Train / 50% Sealed Holdout) and measures empirical 2025 NWS CLI minus routine hourly METAR maxima across 8 active US Polymarket weather stations (KMIA excluded per D-001).

**Why the Edge Exists (Structural / Behavioral Mechanism):**  
Prevents synthetic-parameter overfitting (D-004) on T5G while quantifying exact inter-minute/intra-hour CLI vs. METAR temperature spikes so T3E/T11G post-clinch weather locks never lose on rounding basis.

## 2. Exact Deterministic Rule / Formula (Zero Black Box)
```text
1. Promote empirical_train_coeffs into barrier_onetouch_svi_engine.py ONLY if Holdout RMSE strictly beats baseline_gaussian_2N across both UP and DOWN barriers.
2. Load weather_cli_vs_metar_empirical_cushions.json p99 cushions per ICAO in weather_metar_engine.py.
```

## 3. UMA Dispute, Atomicity (`POL-29`) & Failure-Mode Audit
Zero black boxes (4 pure-math floats + 8-station JSON table). Strictly honors D-001 KMIA block and D-006 ASOS $ maintenance veto.

