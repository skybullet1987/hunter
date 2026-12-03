# Phase 5 Leveraged Forward Shadow + Testnet Soak Status (`1h` `p3_cascade_liquid_basket`)

- **Started (UTC):** `2026-11-23T21:54:04.382194+00:00` | **Last Cycle (UTC):** `2026-12-03T21:00:46.336223+00:00`
- **Latest Closed `1h` Bar Processed:** `2026-12-03 20:00 UTC`
- **Execution Mode:** `shadow_only` | **Target Max Gross Leverage:** `6.0x` (`3` cascade slots) | **Idle-Cash Carry Overlay:** `True` (`50%` eq) | **Mainnet Lock:** `live_trading_enabled: false` (`0` Mainnet orders)

## Live Forward Scorecard

| Metric | Value |
|---|---:|
| Cycles Completed / `1h` Bars Processed | `216` / `212` |
| Cascade Signals Detected | `5` |
| Shadow Slots Opened / Closed | `14` / `12` |
| Testnet Slots Opened / Closed | `0` / `0` |
| Testnet Skipped (Unlisted / Wide Spread / Missed Alo) | `0` / `0` / `0` |
| `Alo` Placed / Filled / Canceled | `0` / `0` / `0` |
| Anti-Legging `Ioc` Hedge Completions / Exit Sweeps | `0` / `0` |
| Realized Maker Fill Share | `0.0%` |
| Unified Testnet Equity (Start -> Now, Delta) | `$604.88` -> `$604.88` (`$+0.0000`) |
| Max Unified Equity Drawdown | `0.00%` |
| Realized Shadow Net PnL (Fees / Funding) | `$-202.2845` (`$1.8313` / `$+3.6369`) |
| Virtual Compounding Shadow Equity (Start -> Now, Max DD) | `$600.00` -> `$397.72` (`37.41%` DD) |
| Realized Testnet Net PnL (Fees) | `$+0.0000` (`$0.0000`) |
| Currently Open Slots | `2` / `3` |

## Live Mainnet Shadow Compounding Tracks ($100 / $250 / $600 Pilot Sizes)

| Pilot Start ($) | Live Compounded Equity ($) | Net ROI (%) | Max DD (%) |
|---:|---:|---:|---:|
| `$100` | `$66.30` | `-33.70%` | `37.41%` |
| `$250` | `$165.74` | `-33.70%` | `37.41%` |
| `$600` | `$397.77` | `-33.70%` | `37.41%` |

## Currently Open Slots

| Slot ID | Pair | Long / Short | Entry Bar (UTC) | Expire Bar (UTC) | Shadow Ntl ($) | Testnet Live |
|---|---|---|---|---|---:|---|
| `p5c-1796212800000-BTC-ETH-TRUMP-WLFI` | `BTC-ETH-TRUMP-WLFI` | `+TRUMP,WLFI / -BTC,ETH` | `2026-12-02 12:00 UTC` | `2026-12-04 12:00 UTC` | 317.70 | `False` |
| `p3s-1796302800000-XRP-ZEC` | `XRP-ZEC` | `+XRP / -ZEC` | `2026-12-03 13:00 UTC` | `2026-12-03 21:00 UTC` | 1143.71 | `False` |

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
| `p5c-1795971600000-BTC-ETH-XMR` | `BTC-ETH-XMR` | `2026-11-29 17:00 UTC` -> `2026-11-29 23:00 UTC` | -3.0012 | +0.0000 | `shadow_only` |
| `p5c-1796004000000-BTC-ETH-XMR` | `BTC-ETH-XMR` | `2026-11-30 02:00 UTC` -> `2026-11-30 04:00 UTC` | +0.9522 | +0.0000 | `shadow_only` |
| `p3s-1796094000000-LTC-NEAR` | `LTC-NEAR` | `2026-12-01 03:00 UTC` -> `2026-12-01 11:00 UTC` | +8.4362 | +0.0000 | `shadow_only` |
| `p5c-1796040000000-BTC-ETH-TRUMP-WLFI-XMR` | `BTC-ETH-TRUMP-WLFI-XMR` | `2026-11-30 12:00 UTC` -> `2026-12-02 12:00 UTC` | +6.7724 | +0.0000 | `shadow_only` |
| `p3s-1796281200000-XMR-STRK` | `STRK-XMR` | `2026-12-03 07:00 UTC` -> `2026-12-03 15:00 UTC` | -237.6786 | +0.0000 | `shadow_only` |
