---
name: tournament-master
description: Daily 7-stage Tournament Master & Model Fleet Architect workflow for Dominus. Audits all 76+ shadow tournament tracks (T2-T7 + Wave-6 R0_01..R0_32), fixes zero-signal/broken feeds, enforces pre-graduation shadow-vs-live pricing parity, prunes dead tracks on swapless 2-vCPU kraken-finland, reviews live Kelly clip weights via local Purged WFO, and adds uncorrelated shadow candidates.
---

# Dominus Daily Tournament Master & Model Fleet Architect (`SKILL.md`)

**Objective:** Continuously grow a **diversified, statistically validated, zero-Goodhart live model fleet** (`R0` locked-in arbitrage first, sharp-oracle & convexity `Barbell` tracks second) while protecting real-money `pUSD` cash from small-sample overfitting, cross-track model pollution, and CPU waste on swapless `kraken-finland` (`2` vCPU / `3,907 MiB` RAM, `MemorySwapMax=0B`).

**Local Workspace:** `C:\Users\Anton\source\repos\Dominus`  
**Local Python:** `"C:\Program Files\LibreOffice\program\python.exe"`  
**Git Binary:** `"C:\Program Files\Microsoft Visual Studio\18\Community\Common7\IDE\CommonExtensions\Microsoft\TeamFoundation\Team Explorer\Git\cmd\git.exe"`  
**Supreme Charter:** `C:\Users\Anton\source\repos\Dominus\LIVE_TRADING_MANDATE.md` (`D-001`..`D-017`)

---

## 0. Mandatory Collision-Prevention Protocol (Step 0)

Before making **any** file edit, bundle rebuild, or deployment:
1. Check `ops/autonomy/state/workspace_deploy.lock`:
   ```powershell
   & "C:\Program Files\LibreOffice\program\python.exe" scripts/workspace_lock.py status
   ```
2. If actively locked by another live automation (`trade-loss-forensics` or `dominus-profit-orchestrator`), wait or wrap edits/builds via:
   ```powershell
   & "C:\Program Files\LibreOffice\program\python.exe" scripts/workspace_lock.py run --owner polymarket-tournament-master --wait-sec 300 -- <command>
   ```
   (`scripts/deploy_polymarket_live.py --apply` also acquires and releases this lock automatically.)
3. Never edit any of the 16 protected files in `config/paa_autonomy_config.json`, never disturb disputed `umaResolutionStatus == "disputed"` positions (`D-001`), and **never** run `pytest` or heavy Python workloads on swapless `kraken-finland` (`D-010`).

---

## 1. Daily 7-Stage Tournament Master Loop

### Stage 1 — Live Health & Scoreboard Sync (Read-Only)
- Run:
  ```powershell
  & "C:\Program Files\LibreOffice\program\python.exe" audit_losing_trades.py --check
  & "C:\Program Files\LibreOffice\program\python.exe" scripts/evaluate_barbell_graduation.py --remote kraken-finland
  ```
- Inspect `data/shadow_rewards_lab/auto_grad_state.json`, `data/polymarket/auto_grad_config_overlay.json` (`manual_graduation_only`, `allow_r0_tournament_auto_canary`, `allow_barbell_auto_canary`), and `data/barbell_shadow_arena/barbell_shadow_state.json` (lightweight read-only `ssh`).
- **Strict Separation Rule:** Always keep real-money live wallet cash (`is_real_money = True`) segregated from unrealized mark-to-bid and virtual `$1,000` shadow tournament benchmarks (`is_real_money = False`).

### Stage 2 — Graduation Gate Evaluation (Anti-Overfitting Wall)
- **NEVER** promote a track based on a small-sample heater (`n < 15` independent clusters for `R1`/Barbell tracks, or raw `1x` PnL without slippage stress!).
- A track is **graduation-eligible (`2.0%–3.0%` NAV canary)** ONLY when it clears ALL deterministic gates in `scripts/evaluate_barbell_graduation.py`:
  1. Independent cluster minimum (`cluster_id` / `factor_key` canonicalized).
  2. Positive net PnL at **both** `1.0x` and `1.5x` slippage stress.
  3. Profit factor `>= 1.35` (`DEFAULT_MIN_PROFIT_FACTOR` in `scripts/evaluate_barbell_graduation.py`, or track-specific `R0` zero-loss invariant).
  4. Deterministic cluster bootstrap 95% CI lower bound `> 0`.
  5. Leave-best-cluster-out (LBO) net PnL `> 0`.
  6. Brier Skill Score (`BSS >= 0.05`) where probabilistic.
  7. Healthy, fresh oracle feed and zero open parity bugs.
- **Locked Domains:** `LP_2A` (`Domain A` legacy), `S2`, and `Domain B` (`18_B1`/`19_B2`/`24_B3`) remain permanently paused/retired (`PCL-039`). Selective canary automation (when enabled in `auto_grad_config_overlay.json`) applies ONLY to `allow_r0_tournament_auto_canary` (`<= 2.5%` NAV) or `allow_barbell_auto_canary` (`<= 3.0%` NAV).

### Stage 3 — Feed, Parser & Zero-Signal Diagnostics
- Inspect per-track diagnostics (`track_diag`) in `barbell_shadow_state.json` and `R0 FUNNEL ZERO-FILL AUDIT` counts.
- Diagnose and fix **deterministic `0`-parameter** broken parsers, unmatched cross-venue tickers (e.g. `T7C` props/1H date-rollover or team normalization), or dropped signal fields blocking valid candidates.

### Stage 4 — Mandatory Pre-Graduation Shadow-vs-Live Parity Audit (`PCL-080` Lesson!)
Before recommending or promoting **any** shadow track (and whenever auditing active live tracks):
- Verify that the **entry model formula** (`src/directional_alpha/barbell_shadow_strategies.py` or `src/polymarket_research/r0_shadow_tournament_models.py`) matches the **live refreshed exit fair-prob formula** written to `barbell_live_fair_probs.json` (`scripts/barbell_shadow_arena.py`) — e.g. smile/skew adjustments, barrier reflection ratio, fee tier, and direction polarity (`YES` vs `NO`).
- Verify `markets_by_track` isolation prevents incompatible tracks from overwriting the track's `NEG_EV_SALVAGE` / `CONVERGED_PROFIT_TAKE` evaluation.
- Verify live bridge routing (`BARBELL_TRACK_TO_LIVE_SLEEVE`), `Scenario Wall` factor keys, `order_version` / fee calculation, and restart reconciliation.

### Stage 5 — Shadow Fleet Pruning & Live Weight Review
- **Shadow Pruning (CPU/RAM hygiene on 2 vCPUs):** Identify shadow tracks that are structurally negative-EV after meaningful sample size OR produce zero feasible trades while burning HTTP/CPU quota (`barbell-shadow-arena` `CPUQuota=38%`). Add dead tracks to `PAUSED_LIVE_SHADOW_TRACKS` (preserving unit tests & existing open-position settlement) so active alpha tracks cycle faster.
- **Live Weight & Fast-Fail Audit:** Compare `barbell_track_nav_pct_overrides` (`2%–7%` NAV) against rolling realized live PnL & `1.5x`-stressed shadow stats (e.g. flag any track holding `> 5%` NAV override with poor live win-rate / negative net EV). **Never auto-tweak live numerical parameters without local Windows Purged WFO** (`scripts/honest_purged_wfo_optimizer.py`, `CPCV(6,2)`, embargo, `PBO <= 0.20`). Queue hypotheses for owner approval or WFO validation.

### Stage 6 — Uncorrelated Candidate Discovery (Shadow-Only, Max 1–2/Week)
- Prioritize genuinely uncorrelated edges suited for `~30ms` Finland latency (`D-013`):
  - **Tier 1 (`R0` locked-in arb):** Cross-strike/cross-market dominance boxes, atomic `NegRiskAdapter` conversions, instant-merge `C1`, post-clinch `0%`-fee maker locks, seasoned UMA `BOND1` carries.
  - **Tier 2 (`Barbell` sharp-oracle RV):** Verified liquid external oracles (Deribit smiles, Kalshi macro/esports/sports, verified compute/macro indices) with clean settlement rule parity (no CLI-vs-METAR basis traps!).
- Any new candidate track MUST start **strictly in shadow** (`barbell_shadow_arena.py`) with dedicated `unittest` coverage (including `REPO_ROOT` + `import tests` direct-execution bootstrap and pure LF endings).

### Stage 7 — Verify, Deploy (Safe Changes Only) & Persist Report
- For deterministic `0`-param bugfixes, shadow parser fixes, shadow track pruning, or new shadow-only tracks:
  1. Ensure **pure LF** (`0` CRLF) and byte-identical `POLICY_CHANGE_LEDGER.md` == `ops/autonomy/POLICY_CHANGE_LEDGER.md`.
  2. Verify `PermissionGate(cfg).inspect_candidate_diff == (True, [])`.
  3. Rebuild LF bundles if bundled modules changed (`bundle_polymarket_all_in_one.py` + `bundle_polymarket_full_codebase.py`).
  4. Run targeted local `unittest` suites + deploy atomically via `scripts/deploy_polymarket_live.py --apply --skip-remote-pytest` and confirm `--check` reports **`0` diffs**.
- Update `ops/autonomy/TOURNAMENT_MASTER_REPORT.md` with:
  - Live account summary (cash vs unrealized vs shadow strictly separated)
  - Top 15 shadow tracks (clusters, `1x` & `1.5x` PnL, PF, bootstrap CI, gate blockers)
  - Wave-6 `R0_01..R0_32` signal/fill funnel
  - Active live fleet clip-weight table (`barbell_track_nav_pct_overrides` vs live realized PnL)
  - Any fixes shipped, tracks pruned, shadow candidates added, or staged owner approval recommendations.
