# DOMINUS v11.0 — Autonomous & Multi-Agent Continuity Manual (`AGENTS.md`)

**Campaign Standard:** DOMINUS v11.0 Dual-Bucket Positive-CLV Geometric Compounding (`PCL-153` Owner-Authorized Overhaul)  
**Last Reconciled:** `2026-12-15 20:48 UTC`  
**Governance Standard:** [LIVE_TRADING_MANDATE.md](file:///C:/Users/Anton/source/repos/Dominus/LIVE_TRADING_MANDATE.md) (Tier 0 Supreme Charter `v11.0.0-PROD`)  
**Operating Mode:** `RISKLESS_PAA / DUAL_BUCKET_POSITIVE_CLV_HYBRID` (`directional.riskless_only_mode = true`, `single_leg_post_clinch_only_mode = false`, `standing_r0_live_promotion_authorized = true`, Equity Tier = `HYPER_GROWTH` dynamic `%`-of-NAV, Jurisdiction Gate = `CA-ON`)  
**Local Workspace:** `C:\Users\Anton\source\repos\Dominus` (Local Python: `"C:\Program Files\LibreOffice\program\python.exe"`)  
**Production Host:** `ssh kraken-finland` (`/home/skybullet1987/quant_pipeline`, GCP `europe-north1-b` Finland, `2` vCPU / `3,907 MiB` physical RAM, **`MemorySwapMax=0B`**)  
**Reconciled Financial Anchor (`2026-12-15 20:00 UTC`, on-chain verified):** **`$121.01` (`$121.014487`) Liquid `pUSD`** + `2` paired `R0_40` legs (`$4.93` cost / `$5.97` MtB; `7393476` pre-expiry UMA dispute protected under `D-001`) | Book Equity = **`$125.94`**, Mark-to-Bid NAV = **`$126.98`**.

---

## 1. Purpose & Immediate Session Bootstrap Protocol

Any future human-paired coding agent, swarm worker, forensic auditor, or PAA OS session MUST reconstruct ground truth in `<60` seconds before touching code or issuing execution commands:

1. **Read Reconciled State & Supreme Charter First (Zero Guessing):**
   - [LIVE_TRADING_MANDATE.md](file:///C:/Users/Anton/source/repos/Dominus/LIVE_TRADING_MANDATE.md) — Tier 0 Supreme Charter (`v11.0.0-PROD`): Dual-Bucket Positive-CLV Hybrid architecture, `1.0x` spot leverage, dynamic `%`-of-NAV scaling, `POL-27`..`POL-30`.
   - [PROJECT_STATE.md](file:///C:/Users/Anton/source/repos/Dominus/PROJECT_STATE.md) & [PERFORMANCE_BASELINE.md](file:///C:/Users/Anton/source/repos/Dominus/ops/autonomy/PERFORMANCE_BASELINE.md) — Real-money on-chain wallet cash, open positions, and closed ledger records.
   - [DECISIONS.md](file:///C:/Users/Anton/source/repos/Dominus/DECISIONS.md) — Active binding architectural & governance decisions (`D-001`..`D-020`).
   - [POLICY_AND_PERFORMANCE_AUDIT.md](file:///C:/Users/Anton/source/repos/Dominus/POLICY_AND_PERFORMANCE_AUDIT.md) — Audit of all 30 policies (`POL-01`..`POL-30`) and 44 operating restrictions.
   - [POLICY_CHANGE_LEDGER.md](file:///C:/Users/Anton/source/repos/Dominus/POLICY_CHANGE_LEDGER.md) — Permanent append-only change ledger (`PCL-001`..`PCL-189`, byte-identical mirror in `ops/autonomy/POLICY_CHANGE_LEDGER.md`).
2. **Verify Zero-Trust Diff & Config Gate Before Any Commit or Promotion:**
   - Every candidate change MUST pass [`PermissionGate.inspect_candidate_diff`](file:///C:/Users/Anton/source/repos/Dominus/src/paa_os/permissions.py#L386-L435) == `(True, [])` unless accompanied by explicit Owner authorization.

---

## 2. Dual-Bucket Positive-CLV Operating Architecture (`v11.0` / `PCL-153`)

### 2.1 Honest Geometric Compounding Objective
- **Objective:** Maximize long-run **Geometric Compounding Rate (`E[log(1 + r)]`)** net of exchange fees, slippage, and research AI spend (`$0.00` VM cost excluded per Requirement `R3` / `D-017`). `5%–10%/day` is an **aspirational velocity stretch benchmark** on active slates — never a forced quota that admits negative-CLV or legging-prone trades.
- **Bucket 1 — Deterministic `R0` Base (`<= 88%` Dedicated Pool, Always-On):**
  - Single-leg post-clinch & UMA-proposed locks (`BOND1`/`BOND2`/`MKR_LOCK1`/`SP2`/`SP4`, `<= 15%` NAV per correlated event/station; `340W/2L` historical `99.4%` WR) + strictly atomic `<5s` on-chain `C1` merges & `NR2` conversions (`<= 35%` NAV) + inventory-backed completions.
  - Non-atomic 2-leg maker-anchor / sequential cross-market paths (`D1` cross-market, `R0_39` unbacked maker-anchor, `MODE_4B`, split-sell) are classified **`R1_EXECUTION_RISK`** (`POL-29`): `enable_c1_passive_maker_first = false`, `enable_xm_passive_maker_canary = false`, `enable_two_leg_maker_anchor_boxes = false`, `enable_live_synth_split_router = false`, `enable_zerofee1_mergeable_sweeper = false`, `enable_nr_m1_dead_seed_fanout = false`, `enable_clinched_dead_leg_split_sell = false`, and `D1` probation tightened to `1` loss / `$2.00/day`.
- **Bucket 2 — Positive-CLV Geometric Growth Engine (`<= 45%` Isolated Pool, `0.50x` Fractional Kelly):**
  - **4-Part Positive-CLV Policy Gate (`POL-27` / `D-018`):** Mandatory `avg_clv_bps >= +100.0 bps`, strict `0%`-fee `POST_ONLY_MAKER` execution (`barbell_enforce_maker_only_bucket2 = true`), shadow-vs-live exit parity (`POL-28`), and `1.5x` `PF >= 1.35`, `CI95_lo > 0`, `LBO > 0`, `BSS >= 0.03`.
  - **Active Owner-Authorized Roster (`3` Active Live + `1` Deferred):** `T4C_MIDRANGE_DERIBIT_IV_SKEW` (`3.5%–9.0%` NAV, `TTE <= 2.0d`), `T2C_DERIBIT_IV_AND_MACRO_LADDERS` (`3.0%–7.5%` NAV, `TTE <= 3.5d`), `T5G_BARRIER_VS_EXPIRY_REFLECTION_RV` (`2.5%–6.0%` NAV, `TTE <= 2.0d`); `T4I_CLOSING_HOUR_DRIFT` (`2.5%–5.0%` NAV, `TTE <= 4.0h`, currently deferred in `wave2_deferred_barbell_tracks` pending 20-cluster positive-CLV OOS validation).
  - **Exit Parity (`POL-28` / `D-019`):** `barbell_disable_mtm_stop_loss_short_tte_hours = 48.0` disables destructive `-25%` MTM bid-dip stop-outs on `<= 48h` binary options; positions are sized ex-ante via `0.50x` Fractional Kelly and managed via sharp-oracle `NEG_EV_SALVAGE` + higher-ROI `EARLY_TP` (`min_roi = 0.35`, `min_gain_px = 0.06`, `fair_edge_margin = 0.02`).
  - **Dynamic Risk & HWM Drawdown Governor (`POL-30` / `D-020`):** Bucket-2 daily breaker scales automatically at **`5.0%` NAV net / `8.0%` NAV gross** (`$6.00 / $9.60` at `$120` NAV, `3` losses/sleeve/day -> halts ONLY Bucket 2 until `00:00 UTC`). Rolling HWM drawdown `>= 10%` halves Kelly (`0.50x -> 0.25x`); `>= 20%` pauses Bucket 2 entries while Bucket 1 (`R0`) continues uninterrupted.
  - **Permanently Quarantined Bleeders:** `T4B`, `T8D`, `T2E`, `T9J`, `T4G`, `T5B`, `T5H`, `T2B`, `B2`, `S2`, `LP_2A` (`Fam L`), `Domain B` (`18_B1`/`19_B2`/`24_B3`), `SP3_NFL_EXACT_MARGIN_AND_KEY_NUMBER_MIDDLE`, `SOC1`, `SOC2`, `SLEEVE_1_*`.

### 2.2 Runtime PAA Autonomous Operating System (`src/paa_os/`)
- [`PAADirector`](file:///C:/Users/Anton/source/repos/Dominus/src/paa_os/director.py) (`15m`), [`PAAMonitor`](file:///C:/Users/Anton/source/repos/Dominus/src/paa_os/monitor.py) (`1m`), [`PAAIndependentSupervisor`](file:///C:/Users/Anton/source/repos/Dominus/src/paa_os/monitor.py#L548-L660) (`2m`), [`PAAAccountant`](file:///C:/Users/Anton/source/repos/Dominus/src/paa_os/accountant.py) (`$1.50` / `0.75`-share fail-closed reconciliation), [`PermissionGate`](file:///C:/Users/Anton/source/repos/Dominus/src/paa_os/permissions.py) & [`DeploymentController`](file:///C:/Users/Anton/source/repos/Dominus/src/paa_os/builder_and_deployer.py).

---

## 3. Authoritative Financial & Wallet Baseline (`2026-12-13 00:00 UTC`)

Real on-chain state strictly governs all accounting; never conflate `$1,000` simulated shadow benchmarks with realized wallet cash:

- **Funder Beacon Proxy (`sig_type=3`, Safe / `POLY_1271`):** `0x013A2474454fBd8738cff6a7f204eF1bc377F4e9` — **`$114.835244` liquid `pUSD`**.
- **Signer EOA (`sig_type=0`):** `0x9703b71686219d34869e8fb89a93263f9e0d50a5` — native `POL` gas reserve; Relayer V2 handles gasless meta-transactions.
- **Open Positions:** `2` paired `R0_40` legs (`$4.93` cost / `$6.01` MtB / `+$1.08` unrealized) | `0` active UMA disputes.
- **Reconciled Book Equity:** **`$119.76`** | **Mark-to-Bid NAV:** **`$120.85`** | **Operating Tier:** **`HYPER_GROWTH`** (`$100 <= NAV < $250`; `SCALE` resumes at `$250`).
- **Cost Accounting Standard (`R3` / `D-017`):** Hosting/VM expenses are excluded permanently (`$0.00`) from profitability and hurdle math.

---

## 4. Mandatory Non-Overridable Safety & Operational Rules

### Rule 1 — UMA Dispute Protection (`D-001`)
- If any live position enters `umaResolutionStatus == "disputed"`, never liquidate into distressed bids (`0.2c–0.3c`); value at `$0.00` in worst-case guaranteed-floor NAV and hold to natural on-chain settlement without freezing unaffected `R0` sleeves.

### Rule 2 — `3,907 MiB` Swapless `kraken-finland` Host Protection (`D-010`)
- `kraken-finland` enforces `MemorySwapMax=0B` (`0` bytes swap). **NEVER run `pytest`, heavy backtests, or multi-hundred-MB Python scripts on `kraken-finland`.**
- Run all unit and integration tests locally on Windows using standard library `unittest`:
  ```powershell
  & "C:\Program Files\LibreOffice\program\python.exe" -m unittest discover -s tests -p "test_*.py" -v
  ```

### Rule 3 — Zero-Trust Security & Protected Control-Plane Files (`D-002`, `D-003`, `D-011`)
- Anti-self-approval on `data/polymarket/paa/approvals/`, subprocess credential stripping (`SENSITIVE_SIGNING_ENV_KEYS`), and `forbidden_diff_patterns` are unconditionally non-overridable.
- Autonomous workers must never modify the 16 protected governance/security files ([paa_autonomy_config.json](file:///C:/Users/Anton/source/repos/Dominus/config/paa_autonomy_config.json#L99-L116)) or weaken `POL-27`/`POL-30` config envelopes unattended without explicit Owner authorization.

### Rule 4 — Forensics, Concentration, Permanent Geography & 100% Polymarket Focus (`D-004`..`D-020`)
- **3-Verdict Forensic Wall (`D-004`):** Classify every settled loss via `audit_losing_trades.py` as `EXPECTED_LOSS`, `BUG_FIXED` (`PLUMBING_0_PARAM`), or `PARAM_WFO_REQUIRED` (Purged `CPCV(6,2)` WFO only; never `N=1` live auto-tweaks).
- **Leverage Invariant:** Strictly `1.0x` spot collateralized; zero borrowing or debt.
- **Permanent Host Geography & 100% Polymarket Focus (`D-013`):** Host geography is permanently fixed on `kraken-finland` (`europe-north1-b`); secondary venues (`Stage G`) are permanently retired.
- **Strict Positive-CLV Quarantine (`D-018`):** Never re-enable negative-CLV or paused bleeders (`T4B`, `T8D`, `T2E`, `T9J`, `T4G`, `T5B`, `T5H`, `T2B`, `B2`, `S2`, `LP_2A`, Domain B) without fresh positive-CLV (`>= +100 bps`) OOS verification and explicit Owner authorization.

---

## 5. Canonical Repository Module & Command Map

| Subsystem | Key Files | Standard Verification / Operator Command |
| :--- | :--- | :--- |
| **Supreme Charter & Policies** | [LIVE_TRADING_MANDATE.md](file:///C:/Users/Anton/source/repos/Dominus/LIVE_TRADING_MANDATE.md), [POLICY_AND_PERFORMANCE_AUDIT.md](file:///C:/Users/Anton/source/repos/Dominus/POLICY_AND_PERFORMANCE_AUDIT.md), [POLICY_CHANGE_LEDGER.md](file:///C:/Users/Anton/source/repos/Dominus/POLICY_CHANGE_LEDGER.md) | Verifies `v11.0` Dual-Bucket charter, `POL-01`..`POL-30`, and ledger parity (`PCL-001`..`PCL-153`) |
| **Unified Control Plane (`D-015`)** | `execution_control_plane.py`, `sleeve_registry.py`, `market_math_and_ticks.py` | `python scripts/verify_prod_runtime_contracts.py` (`<3s/<50 MiB` Tier-1 check) |
| **Bucket 1 & Bucket 2 Execution** | `polymarket_live_harvester.py`, `graduated_tournament_live_executor.py`, `stage_c_zero_loss_velocity.py`, `holistic_strategy_governance.py` | `python scripts/deploy_polymarket_live.py --dry-run` (Tier-0 local `unittest` QA gate + manifest parity) |
| **Shadow Tournament & Graduation** | `barbell_shadow_arena.py`, `tournament_graduation_evaluator.py`, `evaluate_barbell_graduation.py`, `auto_graduate_shadow_winners.py` | `python scripts/evaluate_barbell_graduation.py --remote kraken-finland` |
| **PAA OS, Forensics & Emergency** | `paa_cli.py`, `audit_losing_trades.py`, `profit_orchestrator.py` | Halt autonomy: `python scripts/paa_cli.py emergency-stop --reason "..."`<br>Full halt + cancel: `python scripts/paa_cli.py emergency-stop --include-trading --reason "..."` |

---

## 6. Compounding Roadmap & Continuous 6-Hour Autonomy (`D-012`)

1. **`HYPER_GROWTH` (`$100–$250` NAV):** Compound Bucket 1 (`R0` Base) + Bucket 2 (`T4C`/`T2C`/`T5G`/`T4I`, `0.50x` Kelly, `-5%`/day breaker, `<=48h` exit parity) while accumulating `>= 20` positive-CLV shadow clusters on candidate additions (`T10A` Pinnacle sharp maker, `T9L` snapback, `T13A` delta-neutral range-vs-strike).
2. **`SCALE` (`$250–$500` NAV) & `MULTILEG_ATOMIC` (`$500+` NAV):** All Bucket-1 and Bucket-2 clips, caps, and daily breakers scale proportionally with NAV (`POL-30`); atomic `>= 3`-leg `NegRiskAdapter` bundles unlock above `$500` NAV.
3. **Persistent Orchestration (`ops/autonomy/`):** Managed by [`profit_orchestrator.py`](file:///C:/Users/Anton/source/repos/Dominus/src/paa_os/profit_orchestrator.py) and scheduled 6-hour cycles (`CRON_TZ=America/Toronto 0 */6 * * *`) + 24/7 `kraken-finland` PAA timers.
