# Glass-Box Idea Card — `COLAB_B2_T5G_WICK_PHYSICS_V1`: 4-Parameter Jump-Diffusion 1-Minute Wick First-Passage Correction for T5G

**Generated UTC:** `2026-12-13 03:07 UTC`  
**Source Notebook:** `colab/03_svi_wick_physics_and_dn_pairs.ipynb`  
**Regime:** `BUCKET2_POSITIVE_CLV` | **Artifact Type:** `PARAMETRIC_LOOKUP_TABLE`  
**Target Dominus File:** `src/polymarket_research/barrier_onetouch_svi_engine.py`  
**Gate Verdict:** **`PROPOSAL_PENDING_REPLAY`**

## 1. Plain-English Mechanism & Economic Edge
Replaces heuristic flat-vol reflection in barrier_onetouch_svi_engine.py with a 4-parameter closed-form multiplier calibrated via GPU Jump-Diffusion + Brownian-bridge 1-minute wick simulation.

**Why the Edge Exists (Structural / Behavioral Mechanism):**  
Polymarket crypto barrier contracts settle on finalized Binance 1-minute High/Low wicks. In far OTM wings (z >= 1.5 sigma) and short horizons (<= 24h), jump tails cause material deviation from Gaussian reflection.

## 2. Exact Deterministic Rule / Formula (Zero Black Box)
```text
wick_mult = 1.11277 + (-0.23777) * z + (0.07162) * (z ** 2) + (-0.07641) / math.sqrt(max(1.0, tte_h))
p_touch_fair = min(0.995, max(0.005, p_gauss_reflection * wick_mult))
# Zero ML libraries, 4 interpretable floats, pure math stdlib.
```

## 3. UMA Dispute, Atomicity (`POL-29`) & Failure-Mode Audit
Must be validated via CPCV(6,2) on real historical Binance 1m candles + Polymarket barrier settlements and clear POL-27 (avg_clv_bps >= +100 bps, 0%-fee POST_ONLY_MAKER, PBO <= 0.20) before live activation.

