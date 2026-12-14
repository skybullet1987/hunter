# Dominus v11.0 — Glass-Box Colab Research & Optimization Factory (`colab/`)

Offline GPU/High-RAM research, model discovery, and Purged WFO notebooks for **Dominus v11.0 (`PCL-153`..`PCL-173`)**.

## Strict Glass-Box Firewall
- **Zero credentials or signing keys** ever enter the research pack or Colab.
- **Zero black-box model weights** (`.pt`, `.onnx`, `.pkl`, `.joblib`, `torch`, `lightgbm`, `sklearn`, `transformers`) ever deploy to `kraken-finland` (`2` vCPU / `3,907 MiB` RAM / `MemorySwapMax=0B`).
- Every insight discovered in Colab must compile into:
  1. An algebraically verified `R0` structural rule (`UniversalArbVerifier`), OR
  2. A `<= 4`-clause deterministic guardrail / UMA veto pattern, OR
  3. A compact parametric lookup table (`<= 25` constants), OR
  4. A `<= 150`-LOC pure-Python shadow spec + 1-page Idea Card in `ops/autonomy/colab_ideas/`.

## Quick Start (Automated 2-Way Google Drive Workflow)

1. **Push fresh pack + notebooks (`00`–`09`) straight to `/MyDrive/Dominus` (zero manual uploads):**
   ```powershell
   & "C:\Program Files\LibreOffice\program\python.exe" scripts/export_colab_research_pack.py
   & "C:\Program Files\LibreOffice\program\python.exe" scripts/sync_colab_gdrive.py preflight-push
   gdrive mutate update 1HNPdyvetTQbgMAmnLhnTGo8RUNS99Lpa "data/colab_research_pack/dominus_colab_pack_latest.tar.gz"
   gdrive mutate update 1nzn1kMoHAlQlxiI1z8qUx1mIDB9Seoqj "colab/00_master_run_all.ipynb" --mime-type "application/vnd.google.colaboratory"
   ```
   - Because `dominus_colab_pack_latest.tar.gz` bundles `notebooks/00_*.ipynb` .. `09_*.ipynb`, `00_master_run_all.ipynb` automatically SHA-256 syncs all child notebooks inside `/MyDrive/Dominus/notebooks/` on startup while preserving your permanent Colab URL `https://colab.research.google.com/drive/1nzn1kMoHAlQlxiI1z8qUx1mIDB9Seoqj`.
2. **Click `Runtime -> Run all` in `00_master_run_all.ipynb` in Colab:**
   - Default `RUN_PRESET = "WAVE2_BOOST_07_TO_09"` runs `07`, `08`, and `09` in `~1–2 min` and writes live progress to `/MyDrive/Dominus/outputs/DRIVE_RUN_HEARTBEAT.json` plus `dominus_colab_results_latest.tar.gz`.
   - Check remote execution progress anytime via `gdrive readonly ls 1EJslYqteQ7GvQ_4JG0dHH8za2xXJQ8Um --max 50`.
3. **Pull results, Idea Cards, and `DSR` ledger rows back automatically (zero manual downloads):**
   ```powershell
   gdrive readonly ls 1EJslYqteQ7GvQ_4JG0dHH8za2xXJQ8Um --max 50 --json
   # Download dominus_colab_results_latest.tar.gz into data/colab_research_pack/pulled_outputs/, then ingest:
   & "C:\Program Files\LibreOffice\program\python.exe" scripts/sync_colab_gdrive.py ingest-pulled --append-ledger
   ```

## Notebook Catalog (`00`–`11`)
- `00_master_run_all.ipynb` — **1-Click `/boost` Master Runner (v2.1)**: auto-syncs `01`–`11` from the single pack by SHA-256, defaults to `RUN_PRESET = "WAVE3_BOOST_10_TO_11"`, runs isolated kernels, enforces zero binary weights, synthesizes verdicts + `colab_experiment_ledger_append.md`, and builds `dominus_colab_results_latest.tar.gz`.
- `01_r0_semantic_graph_and_milp.ipynb` (**L4/A100 GPU**) — Cross-event `R0` semantic graph + Qwen2.5 rule-trap auditor + HiGHS MILP.
- `02_uma_dispute_and_queue_forensics.ipynb` (**High-RAM CPU**) — Ground-truth UMA `disputed` vs `resolved` forensics + depth-3 guardrail tree.
- `03_svi_wick_physics_and_dn_pairs.ipynb` (**T4/L4 GPU**) — `POL-27` audit + SHAP error microscope + 1m Binance wick jump-diffusion calibration.
- `04_uncorrelated_weather_and_ideation.ipynb` (**High-RAM CPU**) — 0%-crypto-correlated zero-dispute taxonomy + ICAO weather physics + Shin devigging.
- `05_empirical_validation.ipynb` (**High-RAM CPU**) — Real Binance 1m candle holdout validation (`T5G` UP/DOWN wicks) + `NWS CLI - METAR` cushions.
- `06_shadow_model_discovery_engine.ipynb` (**High-RAM CPU or T4/L4 GPU**) — Live Kalshi v2 `series_ticker` + live Gamma refresh, granular sub-niche miner, Bucket-1 forensics, and `ShadowTournamentBlueprint` gate.
- `07_sp2_endgame_physics_and_bucket1_fill_unlock.ipynb` (**High-RAM CPU**) — Solves `SP2` `0.45%` fill conversion / `75.6%` outbid churn via public ESPN NBA Q4 final-`180s` play-by-play holdouts + `7`-row `0`-breach foul-boosted Stern ceiling & 2-tick FIFO hysteresis queue-hold table (`PCL-176`).
- `08_bucket2_exit_surface_and_delta_kelly_wfo.ipynb` (**High-RAM CPU**) — Chronological Purged WFO + `CPCV(6,2)` across 5 `EARLY_TP` exit surfaces, `markets_by_track` fair-prob isolation audit, and 15,000-path correlated BTC/ETH `T4C + T5G` Net-Delta Offset Kelly simulations (`PCL-175`).
- `09_historical_time_machine_sports_and_options_smile.ipynb` (**High-RAM CPU**) — Strike-specific equity option-chain Breeden-Litzenberger + skew digital pricing (`T15A v2`) and Data API `/trades` Time-Machine 3-way Soccer Shin (`T15D`) replay.
- `10_r0_unfilled_funnel_and_atomic_box_time_machine.ipynb` (**High-RAM CPU**) — 4-regime `R0` shadow funnel & ghost-book prune decomposition (`44` `R0_*` tracks) + `POL-29`-compliant `<= 1800s` simultaneous disjoint-`NO` atomic box-cap Time-Machine (`0.985..0.997`).
- `11_unit_safe_equity_and_futures_options_digital_backtest.ipynb` (**High-RAM CPU**) — Unit-safe single-stock (`1:1`) & futures/index log-moneyness (`CL=F -> USO`, `GC=F -> GLD`, `^GSPC -> SPY`) option-chain digital scanner + historical `1h` RTH + `/trades` `POL-27` maker backtest (`T15A v2.1`).
