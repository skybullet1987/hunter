# Hyperliquid Pairs-Trading & Relative-Value System (`hyperliquid_rv`) — Operational Readiness Runbook

**System:** `hyperliquid_rv` (Pure Python 3.12 stdlib core incl. `secp256k1` `SignerProtocol` + optional `.venv` WS adapters)  
**Default Operating Mode:** `testnet_shadow` (`live_trading_enabled: false`, `networks.mainnet.read_only: true`)  
**Execution Host:** Local Windows workspace `C:\Users\Anton\source\repos\Dominus` ONLY (never run tests or backtests on `kraken-finland`)

---

## 1. System Architecture & Module Map

The `hyperliquid_rv` package is strictly isolated under `src/hyperliquid_rv/`, `scripts/hyperliquid_rv/`, `config/hyperliquid_rv_config.json`, `docs/hyperliquid_rv/`, and gitignored `data/hyperliquid_rv/`:

- **Exchange & Point-In-Time (PIT) Data (`exchange/`, `data/`):** `specs.py` (5 sig-fig & `MAX_DECIMALS - szDecimals` precision, `$10` min notional, Tier 0 `1.5/4.5 bps` perp fees, `marginTables`, `2/3 MM` backstop liquidation), `client.py` (REST rate limiter `1,200` wt/min, `InfoClient`, `ExchangeClient` strictly testnet-gated), `signer.py` (pure-Python Jacobian `secp256k1` + RFC 6979 + EIP-2 low-`s` + `ecrecover` + EIP-712 `PhantomAgent` `Secp256k1Signer` / `HyperliquidEnvSigner`, paired with `config.py` `.env`/env credential-to-signer resolution), `ws_feed.py`, `collector.py`, `quality.py`, `pit_store.py`.
- **Research, Tournament & Risk (`research/`, `portfolio/`):** `universe.py`, `stats.py`, `regimes.py`, `sleeves.py`, `backtest_sim.py`, `validation.py`, `tournament.py`, `sizing.py`, `compounding.py`, `risk_manager.py`.
- **Execution, Ledger & Runtime (`execution/`, `ledger/`, `runtime/`):** `signals.py`, `state_machine.py`, `executor.py` (`HyperliquidExecutor`), `journal.py` (`EventJournal` SHA-256 hash chain), `accounting.py`, `reconciler.py`, `engine.py`, `monitor.py`.
- **Operator CLIs (`scripts/hyperliquid_rv/`):** `collect_data.py`, `run_tournament.py`, `run_compounding_study.py`, `run_shadow_testnet.py`, `ops_cli.py`.

---

## 2. Pre-Flight & Configuration Safety Verification

Before every startup or soak window, verify that live mainnet execution remains locked off and governance invariants pass:

1. **Inspect `config/hyperliquid_rv_config.json`:**
   - `"mode": "testnet_shadow"`
   - `"live_trading_enabled": false`
   - `"require_explicit_mainnet_authorization": true`
   - `"networks": { "mainnet": { "read_only": true }, "testnet": { "read_only": false } }`
2. **Validate via Config Loader:**
   ```powershell
   & "C:\Program Files\LibreOffice\program\python.exe" -c "from src.hyperliquid_rv.config import load_config; c = load_config(); assert not c.live_trading_enabled and c.networks['mainnet'].read_only"
   ```
   `validate_config()` raises `ConfigValidationError` if `live_trading_enabled` is `True`, `require_explicit_mainnet_authorization` is `False`, or `mainnet.read_only` is `False`.
3. **Governance Gate (`PermissionGate`):** Never edit the 16 protected Polymarket/PAA files in `config/paa_autonomy_config.json`, never introduce any forbidden credential/transfer diff patterns, and keep runtime artifacts inside gitignored `data/hyperliquid_rv/`.

---

## 3. Startup Procedures

### 3.1 Refresh PIT Market Data (Read-Only Mainnet `/info` & `wss://`)
```powershell
& "C:\Program Files\LibreOffice\program\python.exe" scripts\hyperliquid_rv\collect_data.py --mode all --funding-days 210
```

### 3.2 Bounded Testnet & Read-Only Mainnet Shadow Soak Startup
Start the bounded dual-network soak via `scripts/hyperliquid_rv/run_shadow_testnet.py`:
```powershell
& "C:\Program Files\LibreOffice\program\python.exe" scripts\hyperliquid_rv\run_shadow_testnet.py `
  --network testnet_shadow `
  --max-steps 15 `
  --min-observations 10 `
  --step-interval-sec 1.0 `
  --coins ETH,SOL `
  --output-json data\hyperliquid_rv\soak_results.json
```
- **Execution Modes (`testnet_execution_mode`):**
  1. `loopback_mock`: Local `MockHyperliquidServer` (`--mock-url` or loopback `--testnet-url`) using `_LoopbackMockSigner` for stateful E2E order/partial-fill testing (`--network mock` requires `--mock-url` or a loopback URL, else exits `2`).
  2. `live_testnet`: Real `https://api.hyperliquid-testnet.xyz` when both `HL_TESTNET_ACCOUNT_ADDRESS` and `HL_TESTNET_SECRET_KEY` are provisioned (via `os.environ` or `.env`, unless `PAA_SIGNING_DISABLED=1`). `run_shadow_testnet.py` and `run_soak_steps` automatically validate and wire `HyperliquidEnvSigner` (`Secp256k1Signer`), supporting both Master EOA (`signer.address == HL_TESTNET_ACCOUNT_ADDRESS`) and API/Agent wallet (`signer.address != HL_TESTNET_ACCOUNT_ADDRESS`) modes.
  3. `read_only_unprovisioned`: Real Mainnet `/info` + real Testnet `/info` polling when either Testnet credential is absent (or `PAA_SIGNING_DISABLED=1`); sets `trades_executed = 0` and never fabricates testnet fills.
- Stopping before `--min-observations` cleanly writes `"status": "INCOMPLETE"` with exit code `0`. Invalid arguments (`--max-steps <= 0`, `--min-observations < 0`, `--network mainnet`, malformed keys/addresses) fail explicitly with exit code `2` without leaking secret material.

---

## 4. Monitoring, Telemetry & Health Alerts

### 4.1 Runtime Status & Account Telemetry
```powershell
& "C:\Program Files\LibreOffice\program\python.exe" scripts\hyperliquid_rv\ops_cli.py status --state-dir data\hyperliquid_rv\soak_state --info-url https://api.hyperliquid-testnet.xyz/info
```
Checks `RUNNING` vs `HALTED` latch (`halt_state.json`), `live_trading_enabled: false`, `journal_valid`, `journal_head_hash`, and remote `clearinghouseState` / `openOrders`.

### 4.2 Three-Way Discrepancy Telemetry (`runtime/monitor.py`)
`build_three_way_soak_summary` and `compute_discrepancy_telemetry` track:
- `theoretical`: zero-fee, zero-slippage mid-price shadow pair mark-to-market (`avg_mainnet_rest_latency_ms`, `avg_mainnet_bbo_spread_bps`).
- `simulated`: realistic L2 BBO + depth-impact + Tier 0 `FeeSchedule` (`4.5 bps` taker / `1.5 bps` maker) shadow model.
- `testnet`: actual testnet execution PnL, slippage, fees, and Mainnet-vs-Testnet BBO/liquidity divergence (`avg_abs_mid_divergence_bps`, `avg_testnet_to_mainnet_depth_ratio`).
- Negative PnLs and adverse slippage gaps are preserved verbatim (`simulated_vs_theoretical_usd`, `testnet_vs_simulated_usd`, `slippage_gap_bps`).

### 4.3 Data Quality & Feed Health Alerts
`run_soak_steps` logs `HEALTH_ALERT` events to the SHA-256 journal and increments `health_alerts` without crashing on:
- HTTP `429` / `500` / network timeouts (`max_retries=0` on `/info` health probes),
- Crossed L2 books (`best_bid >= best_ask`),
- Timestamp regressions or stale live L2 timestamps (`age > 120s`).

---

## 5. SHA-256 Hash-Chained Journal & Exchange Reconciliation

1. **Deterministic Journal Replay & Tamper Check:**
   ```powershell
   & "C:\Program Files\LibreOffice\program\python.exe" scripts\hyperliquid_rv\ops_cli.py replay --state-dir data\hyperliquid_rv\soak_state
   ```
   Verifies every line's `prev_hash -> hash` SHA-256 link from `GENESIS_HASH` and reconstructs `LedgerSnapshot`. Any tampered or truncated line fails non-zero immediately.
2. **Exchange State Reconciliation:**
   ```powershell
   & "C:\Program Files\LibreOffice\program\python.exe" scripts\hyperliquid_rv\ops_cli.py reconcile --state-dir data\hyperliquid_rv\soak_state --info-url https://api.hyperliquid-testnet.xyz/info
   ```
   Compares local replayed cash, positions, and open order IDs against `/info` (`clearinghouseState`, `spotClearinghouseState`, `openOrders`). Classifies discrepancies as `MATCH`, `DRIFT`, or `CRITICAL_MISMATCH`.

---

## 6. Circuit Breakers, Emergency Halt, Rollback & Incident Recovery

### 6.1 Automated Risk Circuit Breakers (`portfolio/risk_manager.py`)
`RiskManager` enforces `RUNNING -> DEGRADED -> HALTED` transitions on gross leverage, net beta, per-pair/per-asset concentration, funding bleed, margin utilization, liquidation proximity (`2/3 MM`), liquidity collapse, spread divergence, regime shift, and feed outage.

### 6.2 Emergency Halt Procedure
To halt trading immediately, cancel open testnet orders, arm `scheduleCancel`, and persist `halt_state.json`:
```powershell
& "C:\Program Files\LibreOffice\program\python.exe" scripts\hyperliquid_rv\ops_cli.py emergency-halt `
  --state-dir data\hyperliquid_rv\soak_state `
  --info-url https://api.hyperliquid-testnet.xyz/info `
  --exchange-url https://api.hyperliquid-testnet.xyz/exchange `
  --reason operator_emergency_halt
```
`emergency-halt` is idempotent across repeated invocations, automatically wires `HyperliquidEnvSigner` (`HL_TESTNET_SECRET_KEY` + `HL_TESTNET_ACCOUNT_ADDRESS` from env or `.env`, unless `PAA_SIGNING_DISABLED=1`) for non-loopback Testnet `cancel_by_oid` + `scheduleCancel` calls (or records `cancel_errors` while still latching `halt_state.json` fail-safely if unprovisioned or if a key is malformed during a live halt), and appends `ORDER_CANCELED` + `EMERGENCY_HALT` events to `journal.jsonl`. Mainnet `--exchange-url` or malformed keys under `--dry-run` fail closed with exit code `2`.

### 6.3 Rollback Procedure
1. **Halt active execution** using `ops_cli.py emergency-halt`.
2. **Verify configuration lock:** restore `config/hyperliquid_rv_config.json` from clean Git HEAD (`git checkout -- config/hyperliquid_rv_config.json`) and confirm `live_trading_enabled: false` and `networks.mainnet.read_only: true`.
3. **Code rollback:** revert unapproved local changes in `src/hyperliquid_rv/` or `scripts/hyperliquid_rv/` and run local unit + strict E2E tests (`HL_RV_E2E_STRICT=1`) before restarting shadow/testnet monitoring.

### 6.4 Incident & Crash Recovery Procedure
1. **Verify journal integrity:** run `ops_cli.py replay --state-dir <dir>`. If the tail line is corrupted from a mid-write crash, restore from the last verified backup or inspect the exact offending line index before proceeding.
2. **Reconcile against exchange:** run `ops_cli.py reconcile --state-dir <dir> --info-url <url>`. `ops_cli.py resume` **refuses to clear the halt latch** if reconciliation reports `CRITICAL_MISMATCH`.
3. **Resume soak or runtime safely:**
   ```powershell
   & "C:\Program Files\LibreOffice\program\python.exe" scripts\hyperliquid_rv\ops_cli.py resume --state-dir data\hyperliquid_rv\soak_state --info-url https://api.hyperliquid-testnet.xyz/info --reason verified_recovery
   ```
   `resume_soak_from_journal` reloads existing SHA-256 journal history and continues appending `SOAK_OBSERVATION` records without duplicate `DEPOSIT` seeding.

---

## 7. Key Management & Secret Hygiene

- Credential lookup uses `HL_TESTNET_ACCOUNT_ADDRESS`, `HL_TESTNET_SECRET_KEY`, `HL_ACCOUNT_ADDRESS`, and `HL_SECRET_KEY` (all booleans-only in telemetry).
- **Pure-Python `secp256k1` Signer Handling:** `HL_TESTNET_SECRET_KEY` is validated strictly in-memory (`validate_private_key_format`) without echoing any key characters in exceptions, consumed solely for RFC 6979 + EIP-2 low-`s` EIP-712 `PhantomAgent` signing (`Secp256k1Signer` / `HyperliquidEnvSigner`), never logged/printed/serialized (`__repr__` redacts private state), and disabled whenever `PAA_SIGNING_DISABLED=1`.
- `resolve_credentials(cfg, network="mainnet")` forces `secret_key = ""` whenever `live_trading_enabled` is `False`, and `ResolvedCredentials.__repr__` redacts secrets as `***REDACTED***`.
- Subprocess test harnesses (`tests/hyperliquid_rv/e2e/harness.py`) strip all sensitive environment variables and enforce `PAA_SIGNING_DISABLED=1`.
- Never log, print, commit, or store raw private keys in `.json`, `.jsonl`, logs, or Markdown reports.

---

## 8. Objective Regulatory, Account & Host Disclosures

1. **Live Mainnet Trading Disabled:** `config/hyperliquid_rv_config.json` enforces `live_trading_enabled: false`, `require_explicit_mainnet_authorization: true`, and `networks.mainnet.read_only: true`. Live mainnet orders, transfers, and live risk modifications remain gated off pending explicit operator authorization.
2. **Jurisdiction Gate (`CA-ON`) & Anti-Spoofing (`D-008`):** Operations respect `CA-ON` (`ontario_restriction_enforced: true`, `jurisdiction_compliance_gate: "RESTRICTED_NEW_LIVE_ACTIVATION_REQUIRES_ELIGIBLE_OPERATOR_APPROVAL"`). Per `LIVE_TRADING_MANDATE.md`, VPNs, residential proxies, or geolocation spoofing are strictly prohibited. Public read-only market data access is distinct from onboarding eligibility and live execution authorization; no unauthorized trading blocks are independently imposed beyond factual status reporting.
3. **Tier 0 Approved Accounts:** `LIVE_TRADING_MANDATE.md` authorizes live trading exclusively on Polymarket (Polygon PoS) via `0x013A2474454fBd8738cff6a7f204eF1bc377F4e9`; Hyperliquid is not currently an authorized live venue in the Tier 0 Mandate.
4. **Host & Non-Interference Constraints (`D-010`, `D-013`):** `kraken-finland` (`europe-north1-b`, `3,907 MiB` RAM, `MemorySwapMax=0B`) is dedicated exclusively to Polymarket services (`polymarket-cross-venue-shadow.service` passive `168h` `Stage G` must never be touched or restarted). Never execute `pytest` or heavy `hyperliquid_rv` scripts on `kraken-finland`; run all development, backtesting, soak runs, and `unittest` suites locally on Windows.
