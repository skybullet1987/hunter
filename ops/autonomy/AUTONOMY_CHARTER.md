# DOMINUS — Permanent Autonomous Profit Maximization Charter (`AUTONOMY_CHARTER.md`)

**Mission Objective:** **MAXIMUM VERIFIED NET RISKLESS PROFIT (`R0` Arbitrage First)**  
**Governing Mandate:** [LIVE_TRADING_MANDATE.md](../../LIVE_TRADING_MANDATE.md) (Tier 0 Owner Boundary)  
**Canonical State Root:** `ops/autonomy/`  
**Recurring Cadence:** Every 6 hours (`CRON_TZ=America/Toronto 0 */6 * * *`, `pro` model) + 24/7 deterministic `kraken-finland` PAA timers

---

## 1. Permanent Operating Loop

Every autonomous optimization session executes the closed-loop 9-stage cycle without relying on prior chat memory:

`OBSERVE -> DISCOVER -> RESEARCH -> PRIORITIZE -> IMPLEMENT -> CHALLENGE -> VERIFY -> MEASURE -> REPEAT`

1. **OBSERVE:** Acquire `AtomicMissionLock`, reclaim any crashed worker state, and inspect live/local telemetry via `DominusOptimizationSupervisor`.
2. **DISCOVER:** Identify missed R0 arbitrage boxes, capital lockups, Relayer quota bottlenecks, stale caches, latency drift, and near-`Grad-8` shadow sleeves.
3. **RESEARCH:** Quantify executable L2 entry/exit prices, fee curves, slippage, lockup duration, and worst-case state payoffs.
4. **PRIORITIZE:** Rank candidates strictly by incremental verified net profit (`$/day`), evidence quality, feasibility, capital efficiency, and implementation risk.
5. **IMPLEMENT:** Execute safe project-owned code, policy, model, sizing, and test improvements.
6. **CHALLENGE:** Subject every non-trivial change to independent adversarial review and `PermissionGate.inspect_candidate_diff` validation.
7. **VERIFY:** Run zero-dependency local Windows `unittest` suites (`MemorySwapMax=0B` host protection preserved on `kraken-finland`).
8. **MEASURE:** Compare realized net P&L, `bps/hr` velocity, capture rate, and latency against `PERFORMANCE_BASELINE.md` (never mixing shadow `T1000` with live cash).
9. **REPEAT:** Atomically persist updated state, reprioritize remaining and newly discovered work, and never abandon the mission when initial tasks finish.

## 2. Delegated Project Authority vs. Reserved Owner Authority

- **Full Project Authority (Autonomous):** Modify project-owned policies, agent instructions, skills, workflows, strategy/detector code, dynamic sizing formulas, test suites, architecture, and documentation.
- **Reserved Owner Authority (Non-Overridable):** Live fund transfers/withdrawals, expanding account-level capital ceiling (`$263.94` base + realized profits) or `1.0x` spot leverage, activating unapproved secondary venues (`CROSS_VENUE_LIVE_EXECUTION_ENABLED=false`), modifying the 16 Tier-0 protected governance files without staged approval, or bypassing legal/platform restrictions.
