# Dominus v11.0 — Glass-Box Colab Idea Cards (`ops/autonomy/colab_ideas/`)

This directory holds human-readable **1-page Glass-Box Idea Cards** distilled from offline Google Colab discovery runs (`colab/01_*.ipynb` .. `colab/04_*.ipynb`).

## Governance Rules (Glass-Box Firewall)
1. **Zero Black-Box Models in Production:** No `.pt`, `.onnx`, `.pkl`, `.joblib`, or ML inference runtime (`torch`, `lightgbm`, `sklearn`, `transformers`) may ever be deployed to `kraken-finland` (`D-010`).
2. **Every Card Must Compile To:**
   - An algebraically verified `R0` structural rule (`UniversalArbVerifier` proof), OR
   - A `<= 4`-clause deterministic guardrail / UMA veto pattern, OR
   - A compact parametric lookup table (`<= 25` interpretable constants), OR
   - A `<= 150`-LOC pure-Python shadow track spec for `scripts/barbell_shadow_arena.py`.
3. **Anti-Overfitting Proof:** Every quantitative claim must include `CPCV(6, 2)` (`PBO <= 0.20`), `n_trials` Deflated Sharpe (`DSR`), `1.5x`-stressed `PF >= 1.35`, `CI95_lo > 0`, `LBO > 0`, and `POL-27` `avg_clv_bps >= +100 bps` (for Bucket 2) or `0` losses (for Pure `R0`).
4. **Honest Experiment Log:** Record every Colab discovery sweep (passes AND rejections) in [colab_experiment_ledger.md](file:///C:/Users/Anton/source/repos/Dominus/ops/autonomy/colab_experiment_ledger.md) so `n_trials` stays honest.
