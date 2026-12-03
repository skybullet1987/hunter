# Hyperliquid RV — Mainnet Pre-Flight Readiness & Capital Feasibility Checklist

- **Generated (UTC):** `2026-12-02T15:51:55.296660+00:00` | **Mainnet `/exchange` Calls:** `0` (strictly read-only)
- **Target Account:** `0x9703B71686219D34869e8FB89a93263f9e0d50A5` | **Live Mainnet Balance:** `$8.80 USDC` | **Testnet Balance:** `$604.88 USDC`
- **Overall Pre-Flight Verdict:** **`HOLD_SHADOW_AND_FUNDING`**

## 1. 10-Gate Production Readiness Audit

| Gate ID | Check | Status | Live Evidence |
|---|---|---|---|
| `G1_MAINNET_SAFETY_LOCK` | Config Mainnet Read-Only Safety Lock Active | **`PASS`** | live_trading_enabled=False, mainnet.read_only=True |
| `G2_MAINNET_EXCHANGE_SPECS` | Live Mainnet Perp Specs & API Connectivity | **`PASS`** | Loaded 235 live Mainnet perp specs cleanly (read-only /info) |
| `G3_TESTNET_ACCOUNT_FLAT` | Testnet Account Verified Clean & Flat | **`PASS`** | Testnet equity=$604.88, open_pos=0, open_orders=0 |
| `G4_SHADOW_DAEMON_ZERO_ERRORS` | Live Mainnet Shadow Engines Zero Runtime Errors | **`PASS`** | Engine 1 bars=182, Engine 2 frames=21,464,937, combined_errors=0 |
| `G5_MICROSTRUCTURE_TELEMETRY` | Live Mainnet Microstructure SQLite Depth (>= 1M rows) | **`PASS`** | Recorded 1,572,987 live Mainnet L2/Ctx/1mTrade rows (optimal Alo TTL=60s) |
| `G6_LIVE_SHADOW_PNL_POSITIVE` | Live Mainnet Shadow Realized PnL Positive | **`PASS`** | Combined realized=$+186.1009 across 15 closed trades (WS maker share=62.5%) |
| `G7_LIVE_CASCADE_SAMPLE_SIZE` | Live Mainnet Cascade Sample Size (>= 10 live cascades recommended) | **`HOLD_BUILDING_SAMPLE`** | 6/10 closed live Mainnet cascades (Engine 1: 2, Engine 2: 4) |
| `G8_MAINNET_WALLET_CAPITAL` | Mainnet Account Funded >= $100 Min Pilot Capital | **`BLOCKED_NEEDS_FUNDING`** | Account 0x9703B716...50A5 holds $8.80 USDC (unifiedAccount; min $100-$300 required) |
| `G9_MAINNET_API_KEY_ENV` | Withdrawal-Disabled Mainnet API Wallet Env Configured | **`BLOCKED_NOT_CONFIGURED`** | HL_MAINNET_ACCOUNT_ADDRESS=False, HL_MAINNET_SECRET_KEY=False (never stored in repo) |
| `G10_UNIFIED_COORDINATOR_READY` | Single-Account Engine 1+2 Coordinator & Kill-Switch Module Ready | **`PASS`** | Process-locked margin budget, coin-conflict guard, exchange reconciler, and auto-halt kill-switch verified |

## 2. Live Mainnet Capital Feasibility Matrix (`$10` Exchange Min-Notional, `15%` Cash Reserve)

| Starting Capital | `4.5x` Cascade Slot / Leg (`0.0%` Ruin) | `6.0x` Cascade Slot / Leg (`0.2%` Ruin) | `50%` Carry Slot (`3-leg` / `5-leg` OK?) | Recommended Live Profile |
|---:|---|---|---|---|
| `$100` | `$127.50` / `$63.75` (`OK`) | `$170.00` / `$85.00` (`OK`) | `$50.00` (`YES` / `NO`) | Cascade + 3-leg Carry (4.5x-6.0x) |
| `$150` | `$191.25` / `$95.62` (`OK`) | `$255.00` / `$127.50` (`OK`) | `$75.00` (`YES` / `YES`) | Full Stack (Engine 1 6.0x + Engine 2 4.5x + 5-leg Carry) |
| `$250` | `$318.75` / `$159.38` (`OK`) | `$425.00` / `$212.50` (`OK`) | `$125.00` (`YES` / `YES`) | Full Stack (Engine 1 6.0x + Engine 2 4.5x + 5-leg Carry) |
| `$300` | `$382.50` / `$191.25` (`OK`) | `$510.00` / `$255.00` (`OK`) | `$150.00` (`YES` / `YES`) | Full Stack (Engine 1 6.0x + Engine 2 4.5x + 5-leg Carry) |
| `$600` | `$765.00` / `$382.50` (`OK`) | `$1020.00` / `$510.00` (`OK`) | `$300.00` (`YES` / `YES`) | Full Stack (Engine 1 6.0x + Engine 2 4.5x + 5-leg Carry) |