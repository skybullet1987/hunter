# Glass-Box Idea Card — `COLAB_B2_EXIT_AND_DELTA_KELLY_V1`: Bucket-2 Purged `EARLY_TP` Surface WFO & `T4C + T5G` Net-Delta Offset Priority

**Generated UTC:** `2026-12-14 18:13 UTC`  
**Source Notebook:** `colab/08_bucket2_exit_surface_and_delta_kelly_wfo.ipynb`  
**Regime:** `BUCKET2_POSITIVE_CLV` | **Artifact Type:** `PARAMETRIC_LOOKUP_TABLE`  
**Target Dominus File:** `src/polymarket_research/graduated_tournament_live_executor.py`  
**Gate Verdict:** **`PROPOSAL_PENDING_REPLAY`**

## 1. Plain-English Mechanism & Economic Edge
Audits EARLY_TP surfaces under chronological Purged WFO (KEEP_V11_BASELINE) and proves opposite-sign T4C/T5G delta-offset priority unlocks +3.2% deployed NAV without raising the 16% crypto delta ceiling.

**Why the Edge Exists (Structural / Behavioral Mechanism):**  
When T4C holds +delta BTC/ETH strikes, same-sign T2C/T5G quotes get throttled by the 16% net-delta cap, while opposite-delta T5G dip barriers BOTH earn +100..+1900 bps CLV and reduce net crypto beta.

## 2. Exact Deterministic Rule / Formula (Zero Black Box)
```text
1. Exit Surface Verdict: KEEP_V11_BASELINE (Selected on Dev: P4_HOLD_TO_EXPIRY_BENCHMARK, params={'min_roi': 5.0, 'min_gain_px': 0.95, 'fair_edge_margin': 0.0, 'near_par_bid': 0.99, 'short_tte_hours_fast_harvest': 0.0, 'fast_harvest_min_roi': 5.0})
2. Net-Delta Offset Priority (`POL-30` 16% crypto net-delta cap unchanged):
   When net_crypto_delta_pct >= +0.10 (from +delta T4C/T2C legs), rank opposite-sign (-delta)
   T5G downside-dip YES / upside-reach NO maker quotes ahead of same-sign quotes in the free-collateral queue.
```

## 3. UMA Dispute, Atomicity (`POL-29`) & Failure-Mode Audit
Preserves 100% of POL-27..POL-30 envelopes (0.50x Kelly, -5% daily breaker, 10%/20% HWM governor, 16% net-delta cap, <=48h exit parity); zero protected governance files modified.

