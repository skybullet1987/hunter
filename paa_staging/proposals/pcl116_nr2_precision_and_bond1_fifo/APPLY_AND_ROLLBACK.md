# Staged Post-Window Live Plumbing Package (`PCL-116` Candidate)

**Status:** STAGED & SANDBOX-VERIFIED (held for single bundled post-window live deploy after `~2026-12-10/11 18:00 UTC` so the `PCL-111`/`PCL-114` live-harvester restart freeze remains 100% intact).  
**Target File:** `src/polymarket_research/riskless_machine_gun_engine.py` (`0/16` protected files; `0` free numeric parameters).

## Root Cause (Live Evidence from `kraken-finland` `live_harvester_state.json`)
`NR2_CONVERT_NO_SUBSET_ARB` (3 lifetime received, last triggered `154.63h` ago at `ts=1796227957.839`) aborted with:
```text
NR_CONVERT_ABORT:invalid amounts, the market buy orders maker amount supports a max accuracy of 
```

## 6 Hunks Included in `apply_or_verify_pcl116_nr2_patch.py`
1. **`_tick_decimals()` exact integer `1e4` scale:** Fixes `0.0025 >= 0.001 -> 3 decimals` truncation (`0.0075 -> 0.008`, `0.9875 -> 0.988`) to `4` decimals so `OrderBuilder` never re-snaps prices off-grid during signing.
2. **Quarter-share exact 2-decimal fallback (`sc % 25 == 0`, `(sc * p_1e4) % 10000 == 0`):** Unlocks fractional lots (`5.25`, `5.50`, `7.50`, etc.) on small-NAV budgets when integer lots fail `max_no_cost_per_share`.
3. **Duplicate `_dec_i` fix inside `execute_negrisk_subset_convert_arb_impl()`:** Same exact `1e4` scale fix for `0.0025` ticks before quantization.
4. **Partial-leg unwind safe price & share quantization:** Replaces hardcoded `round(..., 2)` with `executor.quantize_order_price(..., rounding=ROUND_FLOOR)` + `quantize_negrisk_convert_fok_sell_leg()`.
5. **`yes_sells` dust-skip (removes unquantized raw `paired_sh` fallback):** Stops sending unquantized fractional sell sizes that trigger CLOB 400 `invalid amounts`.
6. **CLOB-400 tick pin protection (`finish_nr2_subset_convert_arb`):** Routes tick updates through `update_ws_tick_size(..., respect_clob_400=True)` instead of overwriting `_tick_size_cache` directly.

## Post-48–72h Window Bundled Checklist (`~2026-12-10/11 18:00 UTC`)
1. Pull read-only snapshot from `kraken-finland` (`live_harvester_state.json`, `barbell_shadow_state.json`, `closed_positions_archive.jsonl`).
2. Run local Windows audits (`D-010` — NEVER run heavy tests/WFO on swapless `kraken-finland`):
   - `audit_losing_trades.py`
   - `scripts/evaluate_barbell_graduation.py --state-path <mirrored_shadow_state>` (also inspects `PCL-115` `shadow_experiments_summary`!)
   - `scripts/weekly_wfo_governance.py`
   - `scripts/honest_purged_wfo_optimizer.py` (evaluate `ep < 0.88` near-par recycling, `T5B|ESPORTS`, `T4G|HANDICAP/TOTAL`)
   - Optional: extend `tot_cap_s` (`7200s -> 14400s`) in `compute_sll_maker_keep_and_renew()` solely for `deterministic_clinch_verified` Rank `#1` `<4h` `BOND1` quotes.
3. Apply this patch:
   ```powershell
   & "C:\Program Files\LibreOffice\program\python.exe" -B paa_staging/proposals/pcl116_nr2_precision_and_bond1_fifo/apply_or_verify_pcl116_nr2_patch.py --apply
   ```
4. Add regression test into `LOCAL_DEPLOYED_MODELS_QA_GATE`, verify `PermissionGate.inspect_candidate_diff() == (True, [])`, and execute **one single atomic deploy** via `scripts/deploy_polymarket_live.py --apply`.
5. Rollback if needed: `--rollback`.
