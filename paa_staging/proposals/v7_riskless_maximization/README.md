# DOMINUS v7.0 Staged Protected & Config Proposal (`v7_riskless_maximization`)

This directory stages **human-owner-reviewable** configuration upgrades that sit outside `@models-arb` autonomous write permissions (`D-002` / `D-003` — `config/polymarket_strategy_and_risk.json` and the 16 `protected_files` in `config/paa_autonomy_config.json` were NOT edited directly).

## Recommended Config Toggles (for Human Owner Review)

1. **Family-L Maker+FOK Zero-Loss Envelope (`Model 4A / 4B / 4C`) — Strictly Shadow-Only (`D-002` / `D-003`):**
   - `v7_models_zero_loss_maker.py` and `HedgedMakerShadowQuoter` run strictly in **shadow simulation** with principal-only worst-case floors (`maker_rebate_per_share` tracked as telemetry only, `0.0` uncertain rebate assumed in worst-case cash settlement).
   - **No live harvester bridge (`FAMILY_L_MAKER_FOK_ENVELOPE` removed from `HarvesterCandidateBridge` and hard-blocked in `Stage C` firewall):** `polymarket_live_harvester.py` does not yet implement a dedicated stateful two-leg passive-maker-fill-then-FOK-hedge state machine. Any future live canary requires explicit human-owner approval plus implementation of that stateful orchestrator (`enable_two_leg_maker_anchor_boxes` stays `false`).

2. **Ruin Floor Resilience Above Disputed `KMIA` (`POL-13` / `R-01`):**
   - Keep `riskless_hard_ruin_floor_usd` in `30.0..38.0` (`$30.00` conservative floor) so worst-case `KMIA` UMA DVM settlement cannot freeze `C1`/`D1`/`SP1`/`SP3`/`V7` arbitrage.

3. **Multi-Leg Sequential Execution Above `$500` Reconciled NAV (`D-007`):**
   - Keep `certified_multileg_3plus_live_enabled: false` and `multileg_3plus_min_reconciled_nav_usd: 500.0` until undisputed reconciled NAV crosses `$500` and atomic CTF/NegRisk batching (`NegRiskAdapter.convertPositions` / `splitPosition`) or verified inventory-backed multi-leg tests are explicitly signed off by the owner.

## Rollback Plan
Revert `"enable_two_leg_maker_anchor_boxes": false` in `config/polymarket_strategy_and_risk.json` and set `emit_family_l_maker_fok_candidates=False` — `Stage C` firewall immediately restores strict taker-only + inventory-backed maker blocking (`PURE_RISKLESS_TWO_LEG_MAKER_BLOCKED`).
