# Glass-Box Idea Card — `COLAB_NONCRYPTO_EXPANSION_V1`: 0%-Crypto-Correlated Low-Risk Expansion: Per-ICAO Weather Table + Shin Sharp Devigging

**Generated UTC:** `2026-12-13 03:06 UTC`  
**Source Notebook:** `colab/04_uncorrelated_weather_and_ideation.ipynb`  
**Regime:** `BUCKET2_POSITIVE_CLV` | **Artifact Type:** `PARAMETRIC_LOOKUP_TABLE`  
**Target Dominus File:** `src/polymarket_research/weather_metar_engine.py`  
**Gate Verdict:** **`PROPOSAL_PENDING_REPLAY`**

## 1. Plain-English Mechanism & Economic Edge
Identified 160 recurring non-crypto 0%-dispute Polymarket series (top: ['nfl-2026', 'counter-strike', 'league-of-legends', 'soccer-unl', 'atp']), calibrated a per-ICAO weather safety-cushion table (excluding KMIA per D-001), and quantified Shin vs. Multiplicative devigging bias (+50 to +160 bps on heavy favorites).

**Why the Edge Exists (Structural / Behavioral Mechanism):**  
Adding daily-settling, 0%-crypto-correlated edges lifts portfolio geometric compounding E[log(1+r)] without hitting the 16% crypto factor-direction cap or $16 net crypto delta ceiling.

## 2. Exact Deterministic Rule / Formula (Zero Black Box)
```text
1. Load weather_station_calibration_table.json in weather_metar_engine.py for T3E / T11G.
2. Replace multiplicative devigging with closed-form Shin devigging on heavy-favorite T10A/T8B feeds.
3. Require >= 20 shadow clusters + POL-27 (+100 bps CLV, 0%-fee maker) before any live allocation.
```

## 3. UMA Dispute, Atomicity (`POL-29`) & Failure-Mode Audit
Keep D-001 KMIA permanent block, D-006 ASOS $ maintenance veto, and 15% per-station cap (POL-18) active.

