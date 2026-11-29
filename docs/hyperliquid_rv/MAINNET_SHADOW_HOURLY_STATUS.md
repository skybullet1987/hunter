# Phase 5 Leveraged Forward Shadow + Testnet Soak Status (`1h` `p3_cascade_liquid_basket`)

- **Started (UTC):** `2026-11-23T21:54:04.382194+00:00` | **Last Cycle (UTC):** `2026-11-29T22:00:46.658361+00:00`
- **Latest Closed `1h` Bar Processed:** `2026-11-29 21:00 UTC`
- **Execution Mode:** `shadow_only` | **Target Max Gross Leverage:** `6.0x` (`3` cascade slots) | **Idle-Cash Carry Overlay:** `True` (`50%` eq) | **Mainnet Lock:** `live_trading_enabled: false` (`0` Mainnet orders)

## Live Forward Scorecard

| Metric | Value |
|---|---:|
| Cycles Completed / `1h` Bars Processed | `133` / `130` |
| Cascade Signals Detected | `1` |
| Shadow Slots Opened / Closed | `8` / `7` |
| Testnet Slots Opened / Closed | `0` / `0` |
| Testnet Skipped (Unlisted / Wide Spread / Missed Alo) | `0` / `0` / `0` |
| `Alo` Placed / Filled / Canceled | `0` / `0` / `0` |
| Anti-Legging `Ioc` Hedge Completions / Exit Sweeps | `0` / `0` |
| Realized Maker Fill Share | `0.0%` |
| Unified Testnet Equity (Start -> Now, Delta) | `$604.88` -> `$604.88` (`$+0.0000`) |
| Max Unified Equity Drawdown | `0.00%` |
| Realized Shadow Net PnL (Fees / Funding) | `$+22.2345` (`$0.8741` / `$+2.3776`) |
| Virtual Compounding Shadow Equity (Start -> Now, Max DD) | `$600.00` -> `$622.23` (`0.49%` DD) |
| Realized Testnet Net PnL (Fees) | `$+0.0000` (`$0.0000`) |
| Currently Open Slots | `1` / `3` |

## Live Mainnet Shadow Compounding Tracks ($100 / $250 / $600 Pilot Sizes)

| Pilot Start ($) | Live Compounded Equity ($) | Net ROI (%) | Max DD (%) |
|---:|---:|---:|---:|
| `$100` | `$103.71` | `+3.71%` | `0.49%` |
| `$250` | `$259.26` | `+3.71%` | `0.49%` |
| `$600` | `$622.23` | `+3.71%` | `0.49%` |

## Currently Open Slots

| Slot ID | Pair | Long / Short | Entry Bar (UTC) | Expire Bar (UTC) | Shadow Ntl ($) | Testnet Live |
|---|---|---|---|---|---:|---|
| `p5c-1795971600000-BTC-ETH-XMR` | `BTC-ETH-XMR` | `+XMR / -BTC,ETH` | `2026-11-29 17:00 UTC` | `2026-12-01 17:00 UTC` | 311.12 | `False` |

## Recent Closed Forward Trades (Last 15)

| Slot ID | Pair | Entry -> Exit (UTC) | Shadow Net ($) | Testnet Net ($) | Mode |
|---|---|---|---:|---:|---|
| `p5c-1795564800000-BTC-ETH-JUP` | `BTC-ETH-JUP` | `2026-11-25 00:00 UTC` -> `2026-11-25 11:00 UTC` | -0.8820 | +0.0000 | `shadow_only` |
| `p5c-1795629600000-BTC-ETH-JUP-TRUMP` | `BTC-ETH-JUP-TRUMP` | `2026-11-25 18:00 UTC` -> `2026-11-25 21:00 UTC` | +2.5218 | +0.0000 | `shadow_only` |
| `p5c-1795644000000-BTC-ETH-JUP-TRUMP` | `BTC-ETH-JUP-TRUMP` | `2026-11-25 22:00 UTC` -> `2026-11-26 05:00 UTC` | +1.5823 | +0.0000 | `shadow_only` |
| `p5c-1795726800000-BTC-ETH-TRUMP` | `BTC-ETH-TRUMP` | `2026-11-26 21:00 UTC` -> `2026-11-27 18:00 UTC` | +0.3832 | +0.0000 | `shadow_only` |
| `p3s-1795842000000-WLFI-XRP` | `WLFI-XRP` | `2026-11-28 05:00 UTC` -> `2026-11-28 13:00 UTC` | +21.2899 | +0.0000 | `shadow_only` |
| `p5c-1795928400000-BTC-ETH-XMR` | `BTC-ETH-XMR` | `2026-11-29 05:00 UTC` -> `2026-11-29 09:00 UTC` | +0.3929 | +0.0000 | `shadow_only` |
| `p5c-1795953600000-BTC-ETH-XMR` | `BTC-ETH-XMR` | `2026-11-29 12:00 UTC` -> `2026-11-29 15:00 UTC` | -3.0536 | +0.0000 | `shadow_only` |
