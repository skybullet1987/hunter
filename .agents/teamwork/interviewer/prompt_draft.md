Use Gemini 4 Carbon as the chief orchestrator and primary complex-reasoning model, supported by specialized parallel agents (FRP Director, Cross-Venue Researcher, MOF Engineer, Latency Architect, Quantitative Optimizer, Reliability Engineer, Policy & Owner-Control Auditor, and Independent Adversarial Auditor). Transform DOMINUS into a highly profitable, capital-efficient, technologically independent, reliable, and continuously improving multi-venue trading ecosystem under the Fastest Riskless Profit (FRP) and Maximum Operational Freedom (MOF) mandates.

Working directory: C:\Users\Anton\source\repos\Dominus
Integrity mode: development

## Requirements

### R1. Current-State Reconciliation and Baseline Audit (Phase 0)
Reconcile and independently verify runtime reality across the local repository (`C:\Users\Anton\source\repos\Dominus`) and remote host (`kraken-finland:/home/skybullet1987/quant_pipeline`), resolving the November 10 review discrepancies regarding code revisions, service status (`polymarket-live-harvester.service`), deployment versions, open orders, open positions, wallet balances, liquid capital, and NAV, while preserving the 4 disputed KMIA positions untouched.

### R2. Policy, Permissions, and Owner-Control Audit (Phase 1)
Audit internal policies and permissions (`permissions.py`, `zero_trust.py`, `paa_autonomy_config.json`, Stage G certification gates, numerical parameter freezes, risk limits), classify all discovered technical and operational restrictions (technical fixable, legacy unnecessary, resource limitation, authentication configuration, provider contractual, jurisdictional, KYC/KYB, essential safety, justified risk limit), verify owner-control and emergency-administration workflows, and produce policy audit and remediation plans (`POLICY_AUDIT.md`, `RESTRICTION_REGISTER.md`, `OWNER_CONTROL_MATRIX.md`, `POLICY_PROFIT_IMPACT.md`, `POLICY_REMEDIATION_PLAN.md`).

### R3. Immediate FRP and Capital Protection (Phase 2)
Enforce mandatory risk invariants (maximum 15% NAV per correlated weather station/day or non-box oracle event, sequential multi-leg bundles disabled under $500 NAV unless atomic or inventory-backed, adverse-selection controls, fail-closed accounting), preserve capital, and investigate priority strategy families: D1 (Same-Oracle Dominance), BOND1 (Verified Post-Event Locks), C1 (Two-Leg Complete Sets), and NR_M1 (Atomic Negative-Risk Conversion), ranking opportunities by verified net profit per capital-time.

### R4. Cross-Venue Expansion, Latency Optimization, and Scaling (Phases 3–6)
Audit exchange capabilities (Polymarket, Hyperliquid, Limitless, Predict.fun, SX Bet, STX, ForecastEx) with double-zero protection and Stage G shadow observation; profile Polymarket execution latency end-to-end (event creation to local journaling); evaluate strategy capacity, order sizing, and capital efficiency; and maintain continuous optimization and long-session continuity records (`PROJECT_STATE.md`, `TASK_LEDGER.md`, `DECISIONS.md`, `PROFIT_SCORECARD.md`, `QA_EVIDENCE.md`).

### R5. Autonomous Scope and Production Approval Boundaries
Proceed autonomously across all phases (Phase 0 through Phase 6) within authorized development, research, QA, simulation, and benchmarking scope. Require explicit owner authorization for restarting live trading services, deploying production code, modifying live trading parameters, changing capital limits, placing real-money orders, or transferring funds. Maintain PAA Builder/Deployer in proposal-only mode under $5,000 NAV.

## Acceptance Criteria

### Baseline Reconciliation & Runtime Verification
- [ ] Runtime reconciliation completed across local workspace and kraken-finland verifying service status, Git revisions, active processes, balances, and NAV.
- [ ] Disputed KMIA positions ($50.51 cost basis) preserved without automated alteration or unwinding.
- [ ] Discrepancies in November 10 QA review deployment status documented with direct evidence.

### Policy, Governance, and Owner Control
- [ ] All discovered restrictions classified in `RESTRICTION_REGISTER.md` and evaluated in `POLICY_AUDIT.md`, `OWNER_CONTROL_MATRIX.md`, `POLICY_PROFIT_IMPACT.md`, and `POLICY_REMEDIATION_PLAN.md`.
- [ ] Owner-control boundaries enforced: zero production redeployment, service restart, parameter changes, live orders, or fund transfers executed without explicit owner authorization.

### Strategy, Risk, and Reliability
- [ ] 15% reconciled NAV concentration limit verified and enforced across correlated events.
- [ ] Sequential multi-leg bundles disabled under $500 NAV unless atomic or inventory-backed.
- [ ] Priority strategy analyses completed for D1, BOND1, C1, and NR_M1 with explicit net profit calculations accounting for fees, slippage, and execution failure risks.
- [ ] All 228+ regression tests across 17 suites (including `tests/test_qa_boost_audit_remediation.py`) pass with zero regressions.
- [ ] End-to-end execution latency profiled and benchmarked across execution stages on Polymarket.
- [ ] Independent adversarial verification completed by Agent H for all major findings and claims.
