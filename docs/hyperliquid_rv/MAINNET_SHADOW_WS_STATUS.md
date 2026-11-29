# Phase 5 Real-Time WebSocket Intra-Bar Cascade Engine Status

- **Started (UTC):** `2026-11-23T21:54:16.737661+00:00` | **Last Eval (UTC):** `2026-11-29T22:53:36.981754+00:00`
- **Mode:** `mainnet_tape_verified_shadow` | **Target Lev:** `4.5x` (`3` slots) | **Mainnet Lock:** `live_trading_enabled: false` (`0` Mainnet orders)
- **Blue-Chip Tracked Coins (25):** `AAVE, ADA, BNB, BTC, DOGE, ENA, ETH, FARTCOIN, HYPE, LINK, LIT, NEAR, PUMP, SOL, SUI, TAO, TRUMP, UNI, WLD, WLFI, XMR, XRP, ZEC, ZRO, kPEPE`

| Metric | Value |
|---|---:|
| WS Frames Processed / Eval Ticks | `15251869` / `31270` |
| Live L2/Ctx/1m-Trade Rows Recorded | `997648` |
| Intra-Bar Cascade Signals Detected | `1` |
| Shadow Slots Opened / Closed / Pending `Alo` | `1` / `1` / `0` |
| Tape-Verified `Alo` Legs / Anti-Leg `Ioc` Legs / Missed No-Chase Pairs | `1` / `1` / `0` (`50.0%` Maker) |
| Realized Shadow Net PnL (Fees / Live Funding) | `$-10.0592` (`$0.3645` / `$+0.0670`) |
| Virtual Compounding Shadow Equity (Start -> Now, Max DD) | `$600.00` -> `$589.94` (`1.68%` DD) |
| Currently Open Intra-Bar Slots | `0` / `3` |

## Live Mainnet Shadow Compounding Tracks ($100 / $250 / $600 Pilot Sizes)

| Pilot Start ($) | Live Compounded Equity ($) | Net ROI (%) | Max DD (%) |
|---:|---:|---:|---:|
| `$100` | `$98.32` | `-1.68%` | `1.68%` |
| `$250` | `$245.81` | `-1.68%` | `1.68%` |
| `$600` | `$589.94` | `-1.68%` | `1.68%` |

## Recent Closed Intra-Bar Trades (Last 10)

| Slot ID | Pair | Long / Short | Net PnL ($) | Fees ($) | Funding ($) | Fill Mode |
|---|---|---|---:|---:|---:|---|
| `ws5-1795932168815-ONDO-LIT` | `LIT-ONDO` | `+ONDO / -LIT` | -10.0592 | 0.3645 | +0.0670 | `tape_alo_ioc_hedge` |
