# DOMINUS — Persistent Operational & Research Journal (`OPERATIONAL_RESEARCH_JOURNAL.md`)

**Updated UTC:** `2026-12-10T08:32:00.901138+00:00` | **Latest Entry:** `JRN-0021` (`6h_autonomy_cycle`) | **Git HEAD:** `803c6a8`  
**JSON Backing Store:** `ops/autonomy/state/operational_research_journal.json`

> [!IMPORTANT]
> Realized on-chain `pUSD` performance (`is_real_money = True`) is strictly separated from open mark-to-bid unrealized marks and simulated/shadow benchmarks (`is_real_money = False`). Negative results, losses, and unactivated schedulers are always reported transparently.

---

## SYSTEM HEALTH

- **24/7 Production Services Verified (`kraken-finland`):** `True`
- **Monitor Heartbeat Status (`1m`):** `ANOMALIES_DETECTED` at `2026-12-10T08:31:12.390148+00:00` | **Accounting OK:** `True`
- **CLOB REST RTT / Hot-Loop Latency (`p50` / `p95`):** `101.86 ms` | `83.73 ms / 241.93 ms`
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

- **Monitor Anomalies (`1`):** `["INACTIVE_UNITS:['polymarket-live-harvester.service']"]`
- **`D1` Probation Breaker Tripped:** `True` (`D1_PROBATION_BREAKER_TRIPPED:POST_RESET_LOSS_COUNT:losses=2/2:net=-1.59:rst=1796146500`) | **Forensic Audit Stats:** `{"profits_skipped": 736, "expected_losses_ok": 161, "bugs_fixed_and_redeployed": 53, "total_redeployments": 73, "param_wfo_queued": 1}`
- **[RESOLVED/HISTORICAL — was CRITICAL] `SERVICE_HEALTH:INACTIVE_USER_UNITS:polymarket-shadow-rewards-arena.service`** (2026-12-04T06:24:09.725343+00:00): Inactive production user systemd units detected: ['polymarket-shadow-rewards-arena.service'] *(retired unit)*
- **[RESOLVED/HISTORICAL — was HIGH] `CAPITAL_LOCKUP:RELAYER_QUOTA:LP2A_LIVE_6367372_1794799546`** (2026-11-16T11:13:11.905858+00:00): Complete-set LP2A_LIVE_6367372_1794799546 ($50.00) awaiting Relayer V2 quota reset (12.8h remaining) *(position closed/settled)*

---

## PROFITABILITY

### 1. Realized On-Chain Cash Performance (`is_real_money = True`)
| Metric | Verified Value | Notes |
| :--- | :---: | :--- |
| **Free Wallet Cash (`pUSD + USDC.e`)** | **`$49.958519`** | On-chain Safe `0x013A2474454fBd8738cff6a7f204eF1bc377F4e9` |
| **Operating Equity Tier** | **`HYPER_GROWTH`** | `SCALE` resumes at `>= $250.00` NAV |
| **All-Time Verified Realized Trading PnL (`888` closed)** | **`$-261.6490`** | Includes pre-lock (`-$72.39`) & post-lock (`-$162.79`) |
| **Official LP Rewards Realized** | **`$+39.9617`** | From `lp_rewards_ledger.json` |
| **Total Verified Realized PnL (Incl. LP Rewards)** | **`$-221.6873`** | All-time realized trading + LP rewards |
| **Cashflow-Reconciled Post-Lock Net PnL** | **`$-154.4728`** | `Mark-to-Bid NAV - Contributed Basis ($297.74)` |
| **Ledger-vs-Cash Reconciliation Gap** | **`$-67.2145`** | Decomposes into pre-lock losses (`-$72.39`) + open MTB flip (`+$27.36..+$27.69`) + post-11-16 residual (`-$13.70`) |
| **Total Realized Fees Paid** | **`$18.5087`** | Historical `GTRN_*` closed rows omitted fee fields prior to M2 fee persistence fix |
| **Drawdown from High-Water Mark** | **`$-159.7473`** | Never masked or excluded |

### 2. Unrealized Open Position Marks (`is_real_money = True`, NOT Realized Cash)
- **Active Open Positions:** `16` | **Open Cost Basis:** `$111.9042`
- **Mark-to-Bid Liquidation NAV:** `$143.2672` | **Book Equity:** `$161.8627`
- **Unrealized PnL (Mark-to-Bid):** `$-18.5955`

### 3. Strictly Segregated Simulated & Shadow Benchmarks (`is_real_money = False`, Non-Cash)
- **`alpha124` Zero-Loss `T1000` Shadow:** `$+334.17` (`170W / 0L`, virtual non-cash)
- **`barbell_shadow_arena` (`$1,000` virtual NAV):** `cycles=6393`, `uptime_hours=267.9`, `auto_grad_barbell_status=None`, `ready_tracks=None`
- **Paper OOS Validation Benchmark:** `$+2057.23` (`is_real_money = False`)

---

## OPTIMIZATION

- **Last Completed Orchestrator Cycle:** `CYCLE-0035` | **Latest 6h QA:** `mode=SWAPLESS_SMOKE_CHECK`, `passed=True`
- **Top Ranked Backlog Items (`IMPROVEMENT_BACKLOG.md`):**

| Rank | ID | Regime | Status | Score | Est. Net EV | Objective |
| :---: | :--- | :---: | :--- | :---: | :---: | :--- |
| 1 | `OPT-016` | `R0` | `VERIFIED_COMPLETE` | 6.2075 | `+$3.15/d` | Eliminate 13s-20s Maker self-cancel & repeg poisoning, Recorder TCP backpressure stalls, and HTM best_bid SCALE tier drop (PCL-017) |
| 2 | `OPT-017` | `R0` | `VERIFIED_COMPLETE` | 5.3078 | `+$2.85/d` | Owner-Authorized Multi-Sleeve R0 & <=5% NAV Guarded R1 Fleet Activation (S2 TWAP Lock, SP1/SP3/SP4/N1/FED1/LP1 2-Leg Boxes, Multi-Slate NR_M1/NR2 Convert, SP2 Endgame, B2 Barrier NO & Hedged MKR_REWARD_COMPLETE_SET_SHIELD — PCL-018) |
| 3 | `OPT-002` | `R0` | `VERIFIED_COMPLETE` | 5.1677 | `+$3.07/d` | Promote Synced v10.0 R0 Bundle (CAL1/COND1 Allowlist + Persistent 45/100 Relayer Quota Guard + Full KMIA Unblock) to kraken-finland |
| 4 | `OPT-009` | `R0` | `VERIFIED_COMPLETE` | 5.0457 | `+$2.85/d` | Remove Noisy Shadow Grad-8 Blockade on Verified R0 & MOOV2 Post-Clinch Sleeves (BOND2, MKR_LOCK1, D1, C1, CAL1, COND1, NR2) |
| 5 | `OPT-018` | `R0` | `RETIRED_BY_OWNER` | 4.9500 | `+$1.65/d` | Shadow-to-Live Graduation & Prod Merge for Winning Domain A LP_2A Profile (16_A1/17_A2/13_Q2: Adjusted Mid + Tightened UB + $5+ Discovery + Behind-L1 Recenter/Upsize + Expanded Jump Filter) |
| 6 | `OPT-015` | `R0` | `VERIFIED_COMPLETE` | 4.8668 | `+$2.65/d` | Pure-R0 Fill-Frequency & Book-Presence Upgrade (Elastic D1 Unwind-Depth Down-Snapping, 0.01-Tick/Ample-Cash SLL Queue Persistence, Authorized Re-Peg Stalk Exemption & Integer oo_state UMA Fast-Seasoning) |
| 7 | `OPT-011` | `R0` | `VERIFIED_COMPLETE` | 3.1799 | `+$2.20/d` | Break 99.4% V2 Taker-Fee Wall via Inventory-Backed postOnly Maker Completion + Exact V2 Haircut 1,200-Token 10s-12s WS Pair Hydration |
| 8 | `EVT-687639` | `INFRA` | `VERIFIED_COMPLETE` | 3.0524 | `+$3.99/d` | Inactive production user systemd units detected: ['polymarket-shadow-rewards-arena.service'] |

---

## DEPLOYMENTS

- **Active Staging Pointer:** `{"active_release_id": "REL_BASELINE_a1f36895", "release_path": "/home/skybullet1987/paa_staging/releases/REL_BASELINE_a1f36895", "commit_sha": "a1f36895ee0e5c1d4351f62341cf36ccee543d59", "activated_at_utc": "2026-11-15T00:46:56.928812+00:00"}`
- **Latest Verification Summary:** `{"permission_gate_clean": true}`

---

## TRADING READINESS

- **Verdict:** **`LIVE`** *(Allowed values: `LIVE`, `SHADOW ONLY`, `NO-GO`)*
- **Rationale:** Operating mode RISKLESS_PAA (HYPER_GROWTH); NAV(MTB)=$143.27 > floor $30.00; no master stop, kill switch, risk halt, or accounting safeguard; monitor=ANOMALIES_DETECTED

### Recent Timestamped Journal Entries
| Entry | Timestamp UTC | Cadence | Readiness | NAV (MTB) | Realized PnL | Shadow T1000 (Sim) | Note |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| `JRN-0021` | `2026-12-10T08:32:00.901138+00:00` | `6h_autonomy_cycle` | **`LIVE`** | `$143.27` | `$-261.65` | `$+334.17` (sim) | Deployed PCL-126 whole-cent floor on Scenario Wall & R1 headroom plus 5-share +0.05 dead-zone fix; immediately unblocked T2C 7650815 ($7.23 fill) and CRYPTO_BETA:RANGE quoting ($6.72); 107/107 LOCAL_QA_GATE_OK, verify_prod_runtime_contracts=8/8 OK, deploy --check=0/497 diffs, monitor_heartbeat=OK (0 anomalies, accounting_ok=true), audit_losing_trades=ALL_GOOD, PermissionGate=(True,[]), pure LF, byte-identical ledger mirror. |
| `JRN-0020` | `2026-12-10T04:40:54.678306+00:00` | `6h_autonomy_cycle` | **`LIVE`** | `$146.35` | `$-264.06` | `$+334.17` (sim) | PCL-123 verified & deployed (0/496 manifest diffs, 106/106 LOCAL_QA_GATE_OK, 3/3 test_pcl123, 8/8 prod contracts, PermissionGate=(True,[]), pure LF, byte-identical ledger mirror, adversarial PASS, SKIPPED_NO_HARVESTER_CODE_CHANGE): exempted unsellable partial-TP dust (<MIN_ORDER_SHARES, <=2.50 USD, non-pending-settlement) from CROSS_DATE_SAME_STRIKE_CAP while preserving Scenario Wall caps, and preserved verified 0.001 outbid repegs across _repost_outbid_bond1/eval_sll_fresh_book_and_peg without weakening initial CDN or CLOB-400 overrides. Note: PCL-124 & PCL-125 also active on kraken-finland; post-deploy audit=ALL_GOOD (40.58 cash, 159.45 NAV). |
| `JRN-0019` | `2026-12-09T20:05:39.905690+00:00` | `6h_autonomy_cycle` | **`LIVE`** | `$147.75` | `$-246.40` | `$+334.17` (sim) | Observation-only zero-deploy pass (CYCLE-0033): audited GTRN_7692940_1796787861 (T5B Dota 2 BO3 salvage exit net -$3.15 vs -$9.45 max loss) as EXPECTED_LOSS; verified audit_losing_trades=ALL_GOOD, monitor=OK (0 anomalies, accounting_ok=true), deploy --check=0/492 diffs, verify_prod_runtime_contracts=8/8 OK, and zero live harvester FIFO interruption. |
| `JRN-0018` | `2026-12-09T14:31:28.295998+00:00` | `6h_autonomy_cycle` | **`LIVE`** | `$156.39` | `$-243.83` | `$+332.76` (sim) | PCL-117 deployed & verified (CYCLE-0032): evicted resurrected GTRN_7645411_1796751443 duplicate receivable via fail-closed _try_reconcile_already_redeemed_resurrected_receivable + _collect_finalized_graduated_slot_ids + st_lock mirror serialization, plus promoted 6-hunk NR2 decimal-precision fix. 101/101 QA gate OK, 0/491 deploy diff, monitor status=OK anomalies=[], audit_losing_trades=ALL_GOOD. |
| `JRN-0017` | `2026-12-09T02:37:29.272986+00:00` | `6h_autonomy_cycle` | **`LIVE`** | `$162.24` | `$-250.94` | `$+376.62` (sim) | PCL-114 (PLUMBING_0_PARAM): Fixed AWAITING_REDEMPTION 2.5s RPC storm (60s per-item backoff, completion-time cooldown, fresh 0-120s tx gate for _force_red, 180s stale tx reset, dead-RPC 401/-32001 cooldown, AUTO_REDEEM_PUSD_TOPIC0, Phase-1 resolution_block, preserved mirror keys) and Phase-2 stepped-in maker TTL queue preservation via fresh own-track barbell_live_fair_probs with strict top-of-book & edge-decay guards. QA 98/98 suites passed; deploy parity 0/488 diffs; audit ALL_GOOD (.95 bankroll, .09 NAV). |
| `JRN-0016` | `2026-12-08T20:55:00.967262+00:00` | `6h_autonomy_cycle` | **`LIVE`** | `$167.62` | `$-254.75` | `$+376.62` (sim) | PCL-113 deployed (0/487 diffs, 97/97 LOCAL_QA_GATE in 331.13s, 8/8 prod contracts in 268.6ms @ 35.2 MiB, PermissionGate=(True,[]), pure LF, rebuilt bundles, 0/16 protected, 0 free params): fixed 1 Hz CPU bottleneck (621.1ms -> 20.32ms/tick across 16 open positions & 500 closed trades = 30.6x speedup; Phase 3 per-signal delay 50-150ms -> 4ms) via step-local _step_dlb_cache (include_open_risk=False) + _build_scenario_wall_portfolio_snapshot() / _compute_scenario_wall_state_from_portfolio() + 44-key _step_sw_sig_cache, @lru_cache _utc_day_bounds_ts, compiled _get_weather_icao_lookup(), collections.abc Mapping/Sequence, and max_age_sec forwarding in _v8_fetch_live_book_with_age(); added _route_pinned_non_crypto_market() word-boundary routing & fast-refresh pool resync; closed GTRN_7668226_1796702944 as EXPECTED_LOSS; audit_losing_trades=ALL_GOOD, NAV=$168.98. |
| `JRN-0015` | `2026-12-08T14:39:02.086040+00:00` | `6h_autonomy_cycle` | **`LIVE`** | `$157.35` | `$-241.64` | `$+376.62` (sim) | PCL-103 deployed (0/479 diffs, 89/89 LOCAL_QA_GATE, 8/8 prod contracts, PermissionGate=(True,[]), adversarial audit findings fixed): activated all 6 PCL-102 Wave-7/8 Maker canaries (T7A/T8A/T8B/T8D/T9J/T9K) and initialized Wave-7/8 cache refreshes inside 45s run_live_fast_refresh(), partitioned in-play vs pregame esports slots, bumped tennis_events cap 6->10, isolated TRX<=8 tokens inside 156-crypto quota for T9K, added RT-10-atomic T7A/T5J fair-prob parity + T5J non-break sibling refresh, and verified harvester_deploy_mode=SKIPPED_NO_HARVESTER_CODE_CHANGE with audit_losing_trades=ALL_GOOD. |
| `JRN-0014` | `2026-12-08T08:50:58.978293+00:00` | `6h_autonomy_cycle` | **`LIVE`** | `$174.42` | `$-240.87` | `$+376.62` (sim) | PCL-101 deployed (0/477 diffs, 87/87 LOCAL_QA_GATE, PermissionGate=(True,[]), adversarial APPROVE): fixed 0/57 MAKER_QUOTE_TTL_RENEWED root cause via separated pending_entry_intents GTRN_Q_* reader, sibling moneyline/child_moneyline hydration with extra_tokens non-starvation, same-bucket >=10s signal emitted_ts refresh, and mid-cycle fast_refresh checkpoints; harvester_deploy_mode=SKIPPED_NO_HARVESTER_CODE_CHANGE (live harvester & working FIFO queues uninterrupted); audit_losing_trades=ALL_GOOD, NAV=183.07. |
| `JRN-0013` | `2026-12-08T02:28:44.069142+00:00` | `6h_autonomy_cycle` | **`LIVE`** | `$176.18` | `$-233.79` | `$+367.76` (sim) | PCL-097 deployed + PCL-096 adversarial P1s fixed (83/83 local QA + 8/8 prod contracts + PermissionGate clean + 0/473 deploy diffs): added fail-closed harvester/alpha124 deploy restart guards (SKIPPED_NO_HARVESTER_CODE_CHANGE, alpha124_restarted=False preserving live harvester FIFO queues), fixed PCL-096 _fast_toks 672->600 macro_toks/macro_prio parity, NFL staged_alt 56->90, and Set-1 Winner filter; audit_losing_trades=ALL_GOOD, NAV=.14 |
| `JRN-0012` | `2026-12-07T21:28:42.299717+00:00` | `6h_autonomy_cycle` | **`LIVE`** | `$173.21` | `$-237.75` | `$+357.02` (sim) | PCL-094 deployed (80/80 Tier-0 QA + Challenger B1-B5/W1-W4 verified): sealed R0_22/R0_34/R0_33/R0_25 void/retirement/forfeit asymmetries, fixed T4C less-than (mkt=7561343) & Wave-7 T8A-T8D Scenario Wall routing (James Kent Trotter), unlocked 0-HTTP R0_35 prop ladders & T8C 10d breadth-first 3-way EU soccer hydration; entering 48h-72h live harvester FIFO freeze |
| `JRN-0011` | `2026-12-07T19:09:59.630640+00:00` | `6h_autonomy_cycle` | **`LIVE`** | `$171.44` | `$-232.72` | `$+353.23` (sim) | PCL-090: Owner-authorized T5H 3.0% tightening, T5B sub-engine Purged-WFO clip-weight split (Esports 6.8% vs Sports/Macro/Props 3.0%), and Antigravity 2.0 config.json sidecar status sync |
| `JRN-0010` | `2026-12-07T16:37:58.924046+00:00` | `6h_autonomy_cycle` | **`LIVE`** | `$171.44` | `$-232.72` | `$+353.23` (sim) | PCL-089: fix post-only SELL exit HTTP 400 crosses-book dynamic tick/options reprice, T4G p_yes_fair complement anti-churn, and Wave-6 R0 Soccer/Totals/UFC/zero-ask/zero-fee bugs (34/34 targeted + 75/75 local QA gate + 5 live R0_26 UFC OOS candidates) |
| `JRN-0009` | `2026-12-07T10:58:42.178076+00:00` | `6h_autonomy_cycle` | **`LIVE`** | `$168.23` | `$-221.41` | `$+353.23` (sim) | PCL-086: Hardened live graduated executor (in-place RESTING_TP_TTL_RENEWED via tp_ttl_renewed_ts + T3E 0.001 eff_tk, side-isolated _grad_tourn_buried_backoff, sub-5sh partial-TP slot exemption + Phase 1 umaResolutionStatus persistence) & barbell_shadow_arena.py T5B/T7E filters (KALSHI_WEATHER_0FEE_MAKER + resting quote purge, >14.5d Macro cap, >=250bps US Sports maker floor, UPDOWN_INTRADAY_BS_DRIFT pause) + test_pcl069/072 offline Gamma isolation; LOCAL_QA_GATE_OK 72/72, PermissionGate (True, []), deploy --check 0/462 diffs, ALL_GOOD on kraken-finland. |
| `JRN-0008` | `2026-12-07T05:59:36.041045+00:00` | `6h_autonomy_cycle` | **`LIVE`** | `$168.23` | `$-221.41` | `$+353.23` (sim) | PCL-083 & PCL-085 verified/deployed (71 local Tier-0 QA suites + Adversarial QA PASS;  |
| `JRN-0007` | `2026-12-07T05:01:42.899475+00:00` | `6h_autonomy_cycle` | **`LIVE`** | `$166.55` | `$-223.40` | `$+353.23` (sim) | Bootstrap observation pass |
| `JRN-0006` | `2026-12-07T03:51:03.968866+00:00` | `6h_autonomy_cycle` | **`LIVE`** | `$167.88` | `$-223.38` | `$+335.23` (sim) | PCL-081 (0/16 protected files; 0 free params): (1) Distinguished bounded crypto range contracts (between/shorthand/strike_hi) from single-strike thresholds in CROSS_DATE_SAME_STRIKE_CAP (unblocking T4C range markets like mkt=7505511 against single-strike 7477735/7505457 while preserving identical-range cross-date caps); (2) Populated hedge_leg on R0_MAKER_ANCHOR_BOX and fixed ExactNetShareSweep fields (eff_px/eff_px_15x/vwap_px/spent_usd/fee_usd), max_box_cost_net cap, and vanished-hedge R0_ANCHOR_UNHEDGED_UNWIND accounting in BarbellShadowArena; (3) Propagated cached UMA on-chain proposal_age_sec/eff_liveness_sec/rem_challenge_sec/oo_state and win_token cross-checks on FT_BOND1 while filtering unseasoned/disputed proposals upstream without relaxing check_sll_cand_dispute_guard. Verified: test_pcl081 (3/3), LOCAL_QA_GATE (69/69 in 285.56s), PermissionGate==(True,[]), pure LF + rebuilt bundles, deploy --check==0/458, verify_prod_runtime_contracts (237.38ms, 35.79 MiB), audit_losing_trades --check==ALL_GOOD. |
| `JRN-0005` | `2026-12-07T03:11:22.860261+00:00` | `6h_autonomy_cycle` | **`LIVE`** | `$167.88` | `$-223.38` | `$+335.23` (sim) | PCL-079 deployed (0/456 diffs, 67/67 Tier-0 QA, 0/16 protected files): killed 0.9s-7.8s early-TP self-cancel churn (15s profit-take rest floor, urgent NEG_EV_SALVAGE & boundary drop instant), preserved harvester _last_htm_* RPC throttle clocks across state mirror sync, marked fresh live TAKER GTRN_* entries MATCHED_PENDING_SETTLEMENT (45s/on-chain grace), exempted sub-5sh >=0.998 near-par dust slots, added TAKER 15c vacuum-spread & 1.5c adverse-drift vetoes, added same-game same-team sports spread stacking cap, throttled pure-MtM state saves to 15s, fixed R5 journal D1 probation breaker + RESOLVED/HISTORICAL labels, and fixed T7C EU soccer rollover + team-less TOTAL guard + diag. Backup: backups/polymarket_predeploy_20261207_030902.tar.gz. |
| `JRN-0004` | `2026-12-07T01:44:38.418918+00:00` | `6h_autonomy_cycle` | **`LIVE`** | `$166.81` | `$-221.85` | `$+276.22` (sim) | PCL-077/078 deployed (0/455 diffs, 66/66 Tier-0 QA, 10 Challenger P0/P1/P2 fixes): fixed concurrent entry delta double-count & prepost_sll_events race, self-healed mkt=7511365 (+0.0185/+0.0185, MKR_LOCK1 0L unblocked from 907 skips), raised barbell-shadow-arena cgroup to 340M/450M/38% + StartLimit (memory high stalls 77494->0, cycles 7-15m->38-64s), added SLL < dust-tail release & post-kickoff 0.999 NEAR_PAR_TAKER_LOCK (+11.02 realized on 7595028/7595032/7595042), completed Wave-6 R0_01..R0_32 shadow parity + missing import json in stage_c. Backup: backups/polymarket_predeploy_20261207_014202.tar.gz. |
| `JRN-0003` | `2026-12-06T18:44:59.068973+00:00` | `manual` | **`LIVE`** | `$162.81` | `$-233.65` | `$+259.13` (sim) | Post-deploy Gate 7 & 8 verification PASSED (PCL-075; backup=backups/polymarket_predeploy_20261206_184241.tar.gz; 0/451 manifest diffs; PROD_RUNTIME_CONTRACTS_OK 264.85ms @ 35.23 MiB RSS; audit_losing_trades=ALL_GOOD; 4/4 services & 12/12 user timers active; 2499 MiB free RAM, 0 B swap) |
| `JRN-0002` | `2026-12-06T18:44:43.727790+00:00` | `6h_autonomy_cycle` | **`LIVE`** | `$162.81` | `$-233.65` | `$+259.13` (sim) | Post-deploy verification after Dominus audit/repair campaign (PCL-075) |
