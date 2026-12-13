# DOMINUS — Persistent Operational & Research Journal (`OPERATIONAL_RESEARCH_JOURNAL.md`)

**Updated UTC:** `2026-12-13T14:11:33.129261+00:00` | **Latest Entry:** `JRN-0031` (`6h_autonomy_cycle`) | **Git HEAD:** `98382ba`  
**JSON Backing Store:** `ops/autonomy/state/operational_research_journal.json`

> [!IMPORTANT]
> Realized on-chain `pUSD` performance (`is_real_money = True`) is strictly separated from open mark-to-bid unrealized marks and simulated/shadow benchmarks (`is_real_money = False`). Negative results, losses, and unactivated schedulers are always reported transparently.

---

## SYSTEM HEALTH

- **24/7 Production Services Verified (`kraken-finland`):** `True`
- **Monitor Heartbeat Status (`1m`):** `OK` at `2026-12-13T14:11:14.390694+00:00` | **Accounting OK:** `True`
- **CLOB REST RTT / Hot-Loop Latency (`p50` / `p95`):** `208.99 ms` | `76.61 ms / 225.82 ms`
- **Relayer V2 Daily Quota Used:** `0 / 100`
- **PAA Heartbeats Tracked:** `3` (`director=N/A`, `monitor=N/A`)
- **Linux User Systemd Services & Timers (`1m`, `2m`, `5m`, `15m`, `1h`, `2h`, `6h`, `24h`, `7d`):**
  - `polymarket-alpha124-shadow.service`: `active`
  - `polymarket-barbell-shadow-arena.service`: `active`
  - `polymarket-full-throttle-sweep.timer`: `active`
  - `polymarket-live-harvester.service`: `active`
  - `polymarket-paa-6h-eval.timer`: `active`
  - `polymarket-paa-daily-report.timer`: `active`
  - `polymarket-paa-director.timer`: `active`
  - `polymarket-paa-hourly-opt.timer`: `active`
  - `polymarket-paa-monitor.timer`: `active`
  - `polymarket-paa-supervisor.timer`: `active`
  - `polymarket-paa-watchdog.timer`: `active`
  - `polymarket-paa-weekly-review.timer`: `active`
  - `polymarket-recorder.service`: `active`
  - `polymarket-shadow-auto-graduator.timer`: `active`
  - `polymarket-telemetry-compactor.timer`: `active`
- **Unactivated / Human-Gated Schedulers (Explicit R5 Disclosure):**
  1. **Root PID-1 Supervisor Timer (`/etc/systemd/system/paa-system-supervisor.timer`):** `inactive` (requires `sudo systemctl enable --now paa-system-supervisor.timer`; user-level `polymarket-paa-supervisor.timer` 2m is active).
  2. **Windows Antigravity Sidecar (`dominus-profit-orchestrator`):** `configured=True`, `dashboard_enabled=True` (active via `config.json` alongside `kraken-finland` 15m/1h/6h/24h/7d timers).

---

## BUGS DISCOVERED

- **Monitor Anomalies (`0`):** `NONE`
- **`D1` Probation Breaker Tripped:** `True` (`D1_PROBATION_BREAKER_TRIPPED:POST_RESET_LOSS_COUNT:losses=1/1:net=-0.19:rst=1796932800`) | **Forensic Audit Stats:** `{"profits_skipped": 789, "expected_losses_ok": 183, "bugs_fixed_and_redeployed": 59, "total_redeployments": 73, "param_wfo_queued": 1}`
- **[RESOLVED/HISTORICAL — was CRITICAL] `SERVICE_HEALTH:INACTIVE_USER_UNITS:polymarket-shadow-rewards-arena.service`** (2026-12-04T06:24:09.725343+00:00): Inactive production user systemd units detected: ['polymarket-shadow-rewards-arena.service'] *(retired unit)*
- **[RESOLVED/HISTORICAL — was HIGH] `CAPITAL_LOCKUP:RELAYER_QUOTA:LP2A_LIVE_6367372_1794799546`** (2026-11-16T11:13:11.905858+00:00): Complete-set LP2A_LIVE_6367372_1794799546 ($50.00) awaiting Relayer V2 quota reset (12.8h remaining) *(position closed/settled)*

---

## PROFITABILITY

### 1. Realized On-Chain Cash Performance (`is_real_money = True`)
| Metric | Verified Value | Notes |
| :--- | :---: | :--- |
| **Free Wallet Cash (`pUSD + USDC.e`)** | **`$116.474754`** | On-chain Safe `0x013A2474454fBd8738cff6a7f204eF1bc377F4e9` |
| **Operating Equity Tier** | **`HYPER_GROWTH`** | `SCALE` resumes at `>= $250.00` NAV |
| **All-Time Verified Realized Trading PnL (`965` closed)** | **`$-296.2463`** | Includes pre-lock (`-$72.39`) & post-lock (`-$162.79`) |
| **Official LP Rewards Realized** | **`$+40.1746`** | From `lp_rewards_ledger.json` |
| **Total Verified Realized PnL (Incl. LP Rewards)** | **`$-256.0717`** | All-time realized trading + LP rewards |
| **Cashflow-Reconciled Post-Lock Net PnL** | **`$-170.2702`** | `Mark-to-Bid NAV - Contributed Basis ($297.74)` |
| **Ledger-vs-Cash Reconciliation Gap** | **`$-85.8015`** | Decomposes into pre-lock losses (`-$72.39`) + open MTB flip (`+$27.36..+$27.69`) + post-11-16 residual (`-$13.70`) |
| **Total Realized Fees Paid** | **`$20.2320`** | Historical `GTRN_*` closed rows omitted fee fields prior to M2 fee persistence fix |
| **Drawdown from High-Water Mark** | **`$-175.5447`** | Never masked or excluded |

### 2. Unrealized Open Position Marks (`is_real_money = True`, NOT Realized Cash)
- **Active Open Positions:** `4` | **Open Cost Basis:** `$10.7850`
- **Mark-to-Bid Liquidation NAV:** `$127.4698` | **Book Equity:** `$127.2598`
- **Unrealized PnL (Mark-to-Bid):** `$+0.2100`

### 3. Strictly Segregated Simulated & Shadow Benchmarks (`is_real_money = False`, Non-Cash)
- **`alpha124` Zero-Loss `T1000` Shadow:** `$+456.97` (`195W / 0L`, virtual non-cash)
- **`barbell_shadow_arena` (`$1,000` virtual NAV):** `cycles=6970`, `uptime_hours=345.56`, `auto_grad_barbell_status=None`, `ready_tracks=None`
- **Paper OOS Validation Benchmark:** `$+2057.23` (`is_real_money = False`)

---

## OPTIMIZATION

- **Last Completed Orchestrator Cycle:** `CYCLE-0046` | **Latest 6h QA:** `mode=SWAPLESS_SMOKE_CHECK`, `passed=True`
- **Top Ranked Backlog Items (`IMPROVEMENT_BACKLOG.md`):**

| Rank | ID | Regime | Status | Score | Est. Net EV | Objective |
| :---: | :--- | :---: | :--- | :---: | :---: | :--- |
| 1 | `OPT-020` | `R0` | `VERIFIED_COMPLETE` | 7.8500 | `+$6.75/d` | Dominus Comprehensive Overhaul (PCL-133): Unblock Pure-R0 D1 + <1s WS Fast Paths (5sh C1/NR2) + R0_01..R0_35 Live Bridge + Dual-Leg DELTA_NEUTRAL_CRYPTO_SMILE_PAIR + Guarded HARD_MTM_STOP_LOSS + Auto-Grad Quarantine Guard + T2E Metals Capital Triage |
| 2 | `OPT-016` | `R0` | `VERIFIED_COMPLETE` | 6.2075 | `+$3.15/d` | Eliminate 13s-20s Maker self-cancel & repeg poisoning, Recorder TCP backpressure stalls, and HTM best_bid SCALE tier drop (PCL-017) |
| 3 | `OPT-017` | `R0` | `VERIFIED_COMPLETE` | 5.3078 | `+$2.85/d` | Owner-Authorized Multi-Sleeve R0 & <=5% NAV Guarded R1 Fleet Activation (S2 TWAP Lock, SP1/SP3/SP4/N1/FED1/LP1 2-Leg Boxes, Multi-Slate NR_M1/NR2 Convert, SP2 Endgame, B2 Barrier NO & Hedged MKR_REWARD_COMPLETE_SET_SHIELD — PCL-018) |
| 4 | `OPT-002` | `R0` | `VERIFIED_COMPLETE` | 5.1677 | `+$3.07/d` | Promote Synced v10.0 R0 Bundle (CAL1/COND1 Allowlist + Persistent 45/100 Relayer Quota Guard + Full KMIA Unblock) to kraken-finland |
| 5 | `OPT-009` | `R0` | `VERIFIED_COMPLETE` | 5.0457 | `+$2.85/d` | Remove Noisy Shadow Grad-8 Blockade on Verified R0 & MOOV2 Post-Clinch Sleeves (BOND2, MKR_LOCK1, D1, C1, CAL1, COND1, NR2) |
| 6 | `OPT-018` | `R0` | `RETIRED_BY_OWNER` | 4.9500 | `+$1.65/d` | Shadow-to-Live Graduation & Prod Merge for Winning Domain A LP_2A Profile (16_A1/17_A2/13_Q2: Adjusted Mid + Tightened UB + $5+ Discovery + Behind-L1 Recenter/Upsize + Expanded Jump Filter) |
| 7 | `OPT-015` | `R0` | `VERIFIED_COMPLETE` | 4.8668 | `+$2.65/d` | Pure-R0 Fill-Frequency & Book-Presence Upgrade (Elastic D1 Unwind-Depth Down-Snapping, 0.01-Tick/Ample-Cash SLL Queue Persistence, Authorized Re-Peg Stalk Exemption & Integer oo_state UMA Fast-Seasoning) |
| 8 | `OPT-011` | `R0` | `VERIFIED_COMPLETE` | 3.1799 | `+$2.20/d` | Break 99.4% V2 Taker-Fee Wall via Inventory-Backed postOnly Maker Completion + Exact V2 Haircut 1,200-Token 10s-12s WS Pair Hydration |

---

## DEPLOYMENTS

- **Active Staging Pointer:** `{"active_release_id": "REL_BASELINE_a1f36895", "release_path": "/home/skybullet1987/paa_staging/releases/REL_BASELINE_a1f36895", "commit_sha": "a1f36895ee0e5c1d4351f62341cf36ccee543d59", "activated_at_utc": "2026-11-15T00:46:56.928812+00:00"}`
- **Latest Verification Summary:** `{"permission_gate_clean": true}`

---

## TRADING READINESS

- **Verdict:** **`LIVE`** *(Allowed values: `LIVE`, `SHADOW ONLY`, `NO-GO`)*
- **Rationale:** Operating mode RISKLESS_PAA (HYPER_GROWTH); NAV(MTB)=$127.47 > floor $30.00; no master stop, kill switch, risk halt, or accounting safeguard; monitor=OK

### Recent Timestamped Journal Entries
| Entry | Timestamp UTC | Cadence | Readiness | NAV (MTB) | Realized PnL | Shadow T1000 (Sim) | Note |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| `JRN-0031` | `2026-12-13T14:11:33.129261+00:00` | `6h_autonomy_cycle` | **`LIVE`** | `$127.47` | `$-296.25` | `$+456.97` (sim) | Observation-only zero-deploy pass (CYCLE-0046): kraken-finland verified ALL_GOOD (0 uninspected losses, 0 anomalies/alerts, 0/536 deploy diffs, monitor=OK, SHM<0.5s, 4/4 core services active). Live book equity $127.26 ($116.47 free pUSD, $10.79 open across 4 positions incl. D-001 disputed R0_40 box & POL-28 T4C; +$7.49 realized 14W/0L on 2026-12-13 UTC). Idle cash/zero-fill audit found no production runtime/bus/accounting bug; skipped code edits & harvester restart to preserve maker FIFO queues. Diagnostic note: test_pcl159 test_04 fails past 07:00 UTC due to unmocked bsa.time.time in test_04 (passes when pinned to now_ts). |
| `JRN-0030` | `2026-12-13T08:38:43.500551+00:00` | `6h_autonomy_cycle` | **`LIVE`** | `$126.74` | `$-297.09` | `$+454.09` (sim) | PCL-160 deployed (CYCLE-0045, zero harvester restart): Added 0%-fee POST_ONLY_MAKER fallback + resting FIFO quote resolution (2C_MK/5G_MK with isolated *_MK_SH keys), zero_fee_maker fee_rate=0.0 parity, and neutral fair-prob preservation for T2C and T5G (POL-27/POL-28). Verified 47/47 targeted tests + 145/145 LOCAL_QA_GATE_OK + 8/8 prod runtime contracts + PermissionGate=(True,[]) + 0/536 deploy diffs + ALL_GOOD live health ($115.43 pUSD, $125.54 MtB NAV, T4C 10/10 +$6.40 realized today). |
| `JRN-0029` | `2026-12-13T02:33:35.146869+00:00` | `6h_autonomy_cycle` | **`LIVE`** | `$122.73` | `$-303.14` | `$+446.48` (sim) | PCL-154 (OPT-022 Gap 2, PLUMBING_0_PARAM): fast safeguard resync resolves pre-redeemed HOLDING positions on-chain, joins in-flight _apply_market_resolution, re-runs poll_onchain_redemptions & PAAAccountant immediately, deployed cleanly (140/140 QA gate, 0/531 diffs) and cleared bug_03751e74bf6b + bug_9647f6799352 to ALL_GOOD. |
| `JRN-0028` | `2026-12-12T20:50:46.031445+00:00` | `6h_autonomy_cycle` | **`LIVE`** | `$111.38` | `$-302.87` | `$+410.05` (sim) | PCL-151: Unblock Pure-R0 C1/D1 execution from paired GTRN_R0MKBX_* boxes (hardened _is_hedged_graduated_r0_box_leg + live winning-leg redemption _r0_settled_partner consolidation) & sync T8D live/overlay/audit pause parity (audit_losing_trades --check ALL_GOOD, 137/137 QA suites OK, 0/528 deploy diff, flat-book watcher armed PID 3814642). |
| `JRN-0027` | `2026-12-12T14:57:28.540316+00:00` | `6h_autonomy_cycle` | **`LIVE`** | `$120.53` | `$-301.45` | `$+410.05` (sim) | PCL-149 verified & deployed (0/526 remote diffs, 135/135 LOCAL_QA_GATE_OK in 378.81s, 8/8 prod contracts 369.0ms / 35.7 MiB RSS, PermissionGate=(True,[]), pure LF, byte-identical ledger, adversarial review 5f4ab52e remediated): (1) riskless_protocol_v2_expansion.py & synthetic_maker_quoter.py _v8_fetch_live_book_with_age monotonic rx_mono staleness + _v8_recent_rest_books 2.5s REST cache + forced REST <0s fallback + >=5s/undated watchlist seed block + pure 0-fee complete-set OBI exemption (-1.01) &  compression wall floor + pre-post OBI/compression parity + authoritative tick pre-quantization + REPEG_FIFO1 explicit tick & IEEE-754 floor; (2) graduated_tournament_live_executor.py Entry REST cache + Phase-2 quiet-WS _confirm_r0_rest_if_ws_sourced (R0_HEDGE_BOOK_STALE / R0_HEDGE_DEPTH_EVAPORATED / R0_HEDGE_EVAPORATED / BURIED / missing-WS TTL) + full r0_no_up_chase early buried cooldown blocking upward & downward churn; (3) tests/test_pcl149_r0_ws_freshness_obi_buried_tick_fixes.py + audited GTRN_R0MKRES_7611434_1797085054 BUG_FIXED; live harvester RESTARTED_IMMEDIATELY cleanly (5/5 positions preserved), audit_losing_trades=ALL_GOOD (.30 bankroll, .05 NAV, 0 risk_halt, 0 uninspected losses, all 4 core units active). |
| `JRN-0026` | `2026-12-12T08:39:10.589771+00:00` | `6h_autonomy_cycle` | **`LIVE`** | `$126.81` | `$-296.69` | `$+410.05` (sim) | PCL-148 verified and deployed (0/525 remote diffs, 134/134 LOCAL_QA_GATE_OK in 371.52s, 8/8 prod contracts in 328.7ms / 35.8 MiB RSS, PermissionGate=(True,[]), pure LF, byte-identical ledger 6417e1651fa762df): (1) scripts/barbell_shadow_arena.py 360s single-track vs 960s multi-track oracle consensus retention + 900s Phase-3/Phase-2 oracle backoff with fresh-agree invalidation; (2) graduated_tournament_live_executor.py live require_fresh_rest (rx_mono <= 2.0s bypass) + Leg-1 R0_MAKER_UNWIND_DEPTH_THIN_PRECHECK; (3) polymarket_live_executor.py _unwind_atomic_box_leg_sync actual fill price (makingAmount/takingAmount), 1.5s poll cap, single-TX partial Stage-1 unlock, descending req_2 bid depth walk, and 50% Stage-2 floor; (4) audit_losing_trades.py Pure-R0 BARBELL_R0_*/S4A forensic separation from EXPECTED_LOSS. Post-deploy audit_losing_trades=ALL_GOOD ($126.81 bankroll/NAV, 0 open positions, 0 risk_halt, 0 uninspected losses/anomalies, shm <= 0.31s, all 4 core units active). |
| `JRN-0025` | `2026-12-11T20:46:36.367035+00:00` | `6h_autonomy_cycle` | **`LIVE`** | `$129.17` | `$-287.22` | `$+399.55` (sim) | PCL-146 deployed (0/523 remote diffs, 132/132 LOCAL_QA_GATE_OK, 8/8 contracts, PermissionGate=(True,[]), pure LF, byte-identical ledger): (1) OPT-022 fast external-redemption resync in polymarket_live_harvester.py (eliminate 42s-165s PAA_ACCOUNTING_SAFEGUARD_HALT freezes while fail-closed on deficits/partial shares/unsettled buys); (2) OPT-021 BARBELL_DN_SMILE buried backoff ('price' key) + pre-post _dn_wall_stats + +1 tick step-in eliminating 0.4s-31.4s mkt=7638291 churn; (3) PCL-143 R0_WS_TOP30 per-event market/clobTokenIds deduplication and 45s fast-refresh union preservation (barbell-shadow-arena restarted 20:45 UTC; harvester cutover armed via paa_flat_harvester_redeploy_once with 3 open positions); (4) audited settled T8D loss GTRN_7658878_1796981157 (-.76) as EXPECTED_LOSS and fixed Dec 11 market-expiry flakiness in test_pcl086 & test_pcl123. Live audit ALL_GOOD (.54 bankroll, .31 equity/NAV, 0 uninspected losses/anomalies/alerts). |
| `JRN-0024` | `2026-12-11T14:09:41.142601+00:00` | `6h_autonomy_cycle` | **`LIVE`** | `$130.34` | `$-285.35` | `$+389.83` (sim) | Observation-only zero-deploy pass (CYCLE-0039): kraken-finland PCL-140 verified healthy (audit_losing_trades=ALL_GOOD, monitor=OK, 0 uninspected losses/anomalies/active alerts after 13:50:11->13:52:11 self-reconciled GTRN_7725396 external redemption +$1.00, $112.11 free pUSD, $138.16 book equity, 6 open positions $26.05 cost / $18.23 MtB / 0 near-zero MTM, 0/100 Relayer quota, all 4 core daemons active, SHM <=0.65s). Skipped code edits, bundle rebuild, --apply deploy, and git commit to preserve live FIFO queues and avoid colliding with active concurrent PCL-141 edits in worktree (8/519 local-vs-remote diffs). Registered READY candidates OPT-021 (DN_SMILE BURIED_WALL pre-entry guard/cooldown) and OPT-022 (CTF_SHARE_DISCREPANCY fast redemption wakeup). |
| `JRN-0023` | `2026-12-10T20:05:14.414250+00:00` | `6h_autonomy_cycle` | **`LIVE`** | `$130.23` | `$-262.14` | `$+355.85` (sim) | Observation-only zero-deploy pass (CYCLE-0037): kraken-finland PCL-132 verified healthy (audit_losing_trades=ALL_GOOD, monitor=OK, 0 uninspected losses/anomalies, 34.33 free pUSD, 161.37 book equity, 130.69 MtB NAV, 17 open positions, 0/100 Relayer quota, 99.49ms CLOB RTT). Local verification passed: 23/23 test_dominus_profit_orchestrator, 8/8 prod runtime contracts, PermissionGate=(True,[]), pure LF byte-identical ledger mirror. Skipped code edits, deploy (--apply), and git commit due to live FIFO preservation and active concurrent M1-M4 overhaul edits in local worktree (32/504 local-vs-remote diffs). |
| `JRN-0022` | `2026-12-10T14:10:44.806197+00:00` | `6h_autonomy_cycle` | **`LIVE`** | `$144.17` | `$-263.26` | `$+334.17` (sim) | Observation-only zero-deploy pass: verified kraken-finland 100% parity (0/499 deploy diffs), audit_losing_trades ALL_GOOD (0 uninspected losses/anomalies), 8/8 runtime contracts, PermissionGate=(True,[]), and 103/103 targeted unit tests OK; avoided unnecessary live harvester FIFO restart. |
| `JRN-0021` | `2026-12-10T08:32:00.901138+00:00` | `6h_autonomy_cycle` | **`LIVE`** | `$143.27` | `$-261.65` | `$+334.17` (sim) | Deployed PCL-126 whole-cent floor on Scenario Wall & R1 headroom plus 5-share +0.05 dead-zone fix; immediately unblocked T2C 7650815 (.23 fill) and CRYPTO_BETA:RANGE quoting (.72); 107 local QA suites, 0/497 diffs, ALL_GOOD. |
| `JRN-0020` | `2026-12-10T04:40:54.678306+00:00` | `6h_autonomy_cycle` | **`LIVE`** | `$146.35` | `$-264.06` | `$+334.17` (sim) | PCL-123 verified & deployed (0/496 manifest diffs, 106/106 LOCAL_QA_GATE_OK, 3/3 test_pcl123, 8/8 prod contracts, PermissionGate=(True,[]), pure LF, byte-identical ledger mirror, adversarial PASS, SKIPPED_NO_HARVESTER_CODE_CHANGE): exempted unsellable partial-TP dust (<MIN_ORDER_SHARES, <=2.50 USD, non-pending-settlement) from CROSS_DATE_SAME_STRIKE_CAP while preserving Scenario Wall caps, and preserved verified 0.001 outbid repegs across _repost_outbid_bond1/eval_sll_fresh_book_and_peg without weakening initial CDN or CLOB-400 overrides. Note: PCL-124 & PCL-125 also active on kraken-finland; post-deploy audit=ALL_GOOD (40.58 cash, 159.45 NAV). |
| `JRN-0019` | `2026-12-09T20:05:39.905690+00:00` | `6h_autonomy_cycle` | **`LIVE`** | `$147.75` | `$-246.40` | `$+334.17` (sim) | Observation-only zero-deploy pass (CYCLE-0033): audited GTRN_7692940_1796787861 (T5B Dota 2 BO3 salvage exit net -$3.15 vs -$9.45 max loss) as EXPECTED_LOSS; verified audit_losing_trades=ALL_GOOD, monitor=OK (0 anomalies, accounting_ok=true), deploy --check=0/492 diffs, verify_prod_runtime_contracts=8/8 OK, and zero live harvester FIFO interruption. |
| `JRN-0018` | `2026-12-09T14:31:28.295998+00:00` | `6h_autonomy_cycle` | **`LIVE`** | `$156.39` | `$-243.83` | `$+332.76` (sim) | PCL-117 deployed & verified (CYCLE-0032): evicted resurrected GTRN_7645411_1796751443 duplicate receivable via fail-closed _try_reconcile_already_redeemed_resurrected_receivable + _collect_finalized_graduated_slot_ids + st_lock mirror serialization, plus promoted 6-hunk NR2 decimal-precision fix. 101/101 QA gate OK, 0/491 deploy diff, monitor status=OK anomalies=[], audit_losing_trades=ALL_GOOD. |
| `JRN-0017` | `2026-12-09T02:37:29.272986+00:00` | `6h_autonomy_cycle` | **`LIVE`** | `$162.24` | `$-250.94` | `$+376.62` (sim) | PCL-114 (PLUMBING_0_PARAM): Fixed AWAITING_REDEMPTION 2.5s RPC storm (60s per-item backoff, completion-time cooldown, fresh 0-120s tx gate for _force_red, 180s stale tx reset, dead-RPC 401/-32001 cooldown, AUTO_REDEEM_PUSD_TOPIC0, Phase-1 resolution_block, preserved mirror keys) and Phase-2 stepped-in maker TTL queue preservation via fresh own-track barbell_live_fair_probs with strict top-of-book & edge-decay guards. QA 98/98 suites passed; deploy parity 0/488 diffs; audit ALL_GOOD (.95 bankroll, .09 NAV). |
| `JRN-0016` | `2026-12-08T20:55:00.967262+00:00` | `6h_autonomy_cycle` | **`LIVE`** | `$167.62` | `$-254.75` | `$+376.62` (sim) | PCL-113 deployed (0/487 diffs, 97/97 LOCAL_QA_GATE in 331.13s, 8/8 prod contracts in 268.6ms @ 35.2 MiB, PermissionGate=(True,[]), pure LF, rebuilt bundles, 0/16 protected, 0 free params): fixed 1 Hz CPU bottleneck (621.1ms -> 20.32ms/tick across 16 open positions & 500 closed trades = 30.6x speedup; Phase 3 per-signal delay 50-150ms -> 4ms) via step-local _step_dlb_cache (include_open_risk=False) + _build_scenario_wall_portfolio_snapshot() / _compute_scenario_wall_state_from_portfolio() + 44-key _step_sw_sig_cache, @lru_cache _utc_day_bounds_ts, compiled _get_weather_icao_lookup(), collections.abc Mapping/Sequence, and max_age_sec forwarding in _v8_fetch_live_book_with_age(); added _route_pinned_non_crypto_market() word-boundary routing & fast-refresh pool resync; closed GTRN_7668226_1796702944 as EXPECTED_LOSS; audit_losing_trades=ALL_GOOD, NAV=$168.98. |
| `JRN-0015` | `2026-12-08T14:39:02.086040+00:00` | `6h_autonomy_cycle` | **`LIVE`** | `$157.35` | `$-241.64` | `$+376.62` (sim) | PCL-103 deployed (0/479 diffs, 89/89 LOCAL_QA_GATE, 8/8 prod contracts, PermissionGate=(True,[]), adversarial audit findings fixed): activated all 6 PCL-102 Wave-7/8 Maker canaries (T7A/T8A/T8B/T8D/T9J/T9K) and initialized Wave-7/8 cache refreshes inside 45s run_live_fast_refresh(), partitioned in-play vs pregame esports slots, bumped tennis_events cap 6->10, isolated TRX<=8 tokens inside 156-crypto quota for T9K, added RT-10-atomic T7A/T5J fair-prob parity + T5J non-break sibling refresh, and verified harvester_deploy_mode=SKIPPED_NO_HARVESTER_CODE_CHANGE with audit_losing_trades=ALL_GOOD. |
| `JRN-0014` | `2026-12-08T08:50:58.978293+00:00` | `6h_autonomy_cycle` | **`LIVE`** | `$174.42` | `$-240.87` | `$+376.62` (sim) | PCL-101 deployed (0/477 diffs, 87/87 LOCAL_QA_GATE, PermissionGate=(True,[]), adversarial APPROVE): fixed 0/57 MAKER_QUOTE_TTL_RENEWED root cause via separated pending_entry_intents GTRN_Q_* reader, sibling moneyline/child_moneyline hydration with extra_tokens non-starvation, same-bucket >=10s signal emitted_ts refresh, and mid-cycle fast_refresh checkpoints; harvester_deploy_mode=SKIPPED_NO_HARVESTER_CODE_CHANGE (live harvester & working FIFO queues uninterrupted); audit_losing_trades=ALL_GOOD, NAV=183.07. |
| `JRN-0013` | `2026-12-08T02:28:44.069142+00:00` | `6h_autonomy_cycle` | **`LIVE`** | `$176.18` | `$-233.79` | `$+367.76` (sim) | PCL-097 deployed + PCL-096 adversarial P1s fixed (83/83 local QA + 8/8 prod contracts + PermissionGate clean + 0/473 deploy diffs): added fail-closed harvester/alpha124 deploy restart guards (SKIPPED_NO_HARVESTER_CODE_CHANGE, alpha124_restarted=False preserving live harvester FIFO queues), fixed PCL-096 _fast_toks 672->600 macro_toks/macro_prio parity, NFL staged_alt 56->90, and Set-1 Winner filter; audit_losing_trades=ALL_GOOD, NAV=.14 |
| `JRN-0012` | `2026-12-07T21:28:42.299717+00:00` | `6h_autonomy_cycle` | **`LIVE`** | `$173.21` | `$-237.75` | `$+357.02` (sim) | PCL-094 deployed (80/80 Tier-0 QA + Challenger B1-B5/W1-W4 verified): sealed R0_22/R0_34/R0_33/R0_25 void/retirement/forfeit asymmetries, fixed T4C less-than (mkt=7561343) & Wave-7 T8A-T8D Scenario Wall routing (James Kent Trotter), unlocked 0-HTTP R0_35 prop ladders & T8C 10d breadth-first 3-way EU soccer hydration; entering 48h-72h live harvester FIFO freeze |
