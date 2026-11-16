# Dynamic Antigravity workflow (`run_workflow`) for a 6-hour Dominus Profit Optimization Cycle.
# Orchestrates parallel R0 discovery + microstructure diagnosis, synthesis, implementation, and independent adversarial QA.

phase("1. Observe & Parallel Discovery")
discoveries = await parallel(
    [
        (
            "R0 Opportunity & Fee Researcher",
            "Read ops/autonomy/ORCHESTRATION_STATE.md, ops/autonomy/IMPROVEMENT_BACKLOG.md, and PROFITABILITY_AND_OPPORTUNITY_REPORT.md. "
            "Inspect data/polymarket/opportunity_funnel.jsonl and identify the single highest-EV missed R0 locked-in arbitrage or sizing bottleneck "
            "that can be improved within project authority. Return concise JSON findings.",
        ),
        (
            "Execution & Capital Velocity Auditor",
            "Read ops/autonomy/state/latest_supervision_snapshot.json and ORDER_SIZING_AND_CAPITAL_AUDIT.md. "
            "Check for capital lockups (e.g. Relayer V2 quota, stale reservations, maker queue churn) and identify the highest-EV actionable code fix.",
        ),
    ],
    lambda item: agent(
        item[1],
        role=item[0],
        type_name="research",
        model="pro",
        schema={
            "type": "object",
            "properties": {
                "candidate_id": {"type": "string"},
                "title": {"type": "string"},
                "expected_daily_net_ev_usd": {"type": "number"},
                "target_files": {"type": "array", "items": {"type": "string"}},
                "action_plan": {"type": "string"},
            },
            "required": ["candidate_id", "title", "expected_daily_net_ev_usd", "target_files", "action_plan"],
        },
    ),
)
log("Discovery candidates:", discoveries)

phase("2. Prioritize & Implement")
impl_result = await agent(
    f"Based on discoveries {discoveries} and ops/autonomy/IMPROVEMENT_BACKLOG.md, select the highest net-EV R0/INFRA candidate "
    "that does not touch the 16 protected files in config/paa_autonomy_config.json. Implement and unit-test locally using "
    "C:\\Program Files\\LibreOffice\\program\\python.exe -m unittest.",
    role="Dominus Implementation Engineer",
    type_name="self",
    model="pro",
    schema={
        "type": "object",
        "properties": {
            "implemented_id": {"type": "string"},
            "changed_files": {"type": "array", "items": {"type": "string"}},
            "tests_run": {"type": "string"},
            "passed": {"type": "boolean"},
        },
        "required": ["implemented_id", "changed_files", "tests_run", "passed"],
    },
)
log("Implementation result:", impl_result)

phase("3. Independent Adversarial Challenge & Zero-Trust Verification")
challenge_result = await agent(
    f"Independently audit implementation {impl_result}. Verify: (1) PermissionGate.inspect_candidate_diff passes (True, []), "
    "(2) zero R1/R2 directional risk is misclassified as R0, (3) local stdlib unittest passes with 0 failures, and "
    "(4) Unix LF line endings are preserved. Run \"C:\\Program Files\\LibreOffice\\program\\python.exe\" scripts/paa_cli.py autonomy-cycle --note 'Workflow cycle verified'.",
    role="Adversarial Red Team Verifier",
    type_name="self",
    model="flash",
    schema={
        "type": "object",
        "properties": {
            "approved": {"type": "boolean"},
            "permission_gate_clean": {"type": "boolean"},
            "notes": {"type": "string"},
        },
        "required": ["approved", "permission_gate_clean", "notes"],
    },
)
log("Adversarial verification:", challenge_result)
print(challenge_result)
