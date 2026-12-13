# Dominus v11.0 — Glass-Box Colab Research Factory (`colab/`)

Offline GPU/High-RAM research & discovery notebooks for **Dominus v11.0 (`PCL-153`)**.

## Strict Glass-Box Firewall
- **Zero credentials or signing keys** ever enter the research pack or Colab.
- **Zero black-box model weights** (`.pt`, `.onnx`, `.pkl`, `.joblib`, `torch`, `lightgbm`, `sklearn`, `transformers`) ever deploy to `kraken-finland`.
- Every insight discovered in Colab must compile into:
  1. An algebraically verified `R0` structural rule (`UniversalArbVerifier`), OR
  2. A `<= 4`-clause deterministic guardrail / UMA veto pattern, OR
  3. A compact parametric lookup table (`<= 25` constants), OR
  4. A `<= 150`-LOC pure-Python shadow spec + 1-page Idea Card in `ops/autonomy/colab_ideas/`.

## Quick Start (3 Steps)
1. **Refresh the sanitized research pack from `kraken-finland` + local `market_registry.sqlite3`:**
   ```powershell
   & "C:\Program Files\LibreOffice\program\python.exe" scripts/export_colab_research_pack.py
   ```
   This streams read-only VM telemetry over SSH, combines it with local `market_registry.sqlite3` slices and pure-Python parity modules, runs a zero-secret scan, and writes:
   `data/colab_research_pack/dominus_colab_pack_latest.tar.gz` (`~45 MB`).
   *(Optional `--upload-gcs` uploads via VM `gsutil` once the GCE instance has `storage-rw` OAuth scope; currently `kraken-finland` uses read-only GCS scope.)*
2. **Make the pack available to Colab (pick whichever is easiest):**
   - **Option A (Recommended — persistent across sessions):** Copy `data/colab_research_pack/dominus_colab_pack_latest.tar.gz` once to Google Drive at `/MyDrive/Dominus/dominus_colab_pack_latest.tar.gz`.
   - **Option B (Zero Drive setup):** Open any notebook in Colab and run Cell 1 — if not found in Drive or GCS, it opens Colab's built-in file upload picker automatically.
   - **Option C (GCS):** Upload `dominus_colab_pack_latest.tar.gz` via Cloud Console to `gs://quant-data-lake-kraken/colab_research_packs/dominus_colab_pack_latest.tar.gz`.
3. **Run the notebooks in recommended order:**
   - `01_r0_semantic_graph_and_milp.ipynb` (**L4/A100 GPU**) — Cross-event `R0` semantic graph + Qwen2.5 logic/rule-trap auditor + HiGHS MILP.
   - `02_uma_dispute_and_queue_forensics.ipynb` (**High-RAM CPU**) — 127 ground-truth UMA `disputed` vs. 12k clean `resolved` markets + shallow depth-3 maker queue tree.
   - `03_svi_wick_physics_and_dn_pairs.ipynb` (**T4/L4 GPU**) — `POL-27` audit + SHAP loss microscope (discarded) + GPU 1-minute Binance wick jump-diffusion calibration for `T5G`.
   - `04_uncorrelated_weather_and_ideation.ipynb` (**High-RAM CPU**) — 0%-crypto-correlated zero-dispute series taxonomy + per-ICAO weather table (`D-006`) + Shin devigging math.
4. **Download the Glass-Box outputs** (`/content/dominus_glassbox_outputs/*.md` and `*.json`) back into `ops/autonomy/colab_ideas/` for local QA (`python -m unittest`) and shadow certification.
