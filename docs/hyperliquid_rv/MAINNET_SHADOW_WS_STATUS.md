# Phase 5 Real-Time WebSocket Intra-Bar Cascade Engine Status

- **Started (UTC):** `2026-11-23T21:54:16.737661+00:00` | **Last Eval (UTC):** `2026-12-04T04:21:48.782434+00:00`
- **Mode:** `mainnet_tape_verified_shadow` | **Target Lev:** `4.5x` (`3` slots) | **Mainnet Lock:** `live_trading_enabled: false` (`0` Mainnet orders)
- **Blue-Chip Tracked Coins (25):** `AAVE, ADA, BNB, BTC, DOGE, ENA, ETH, FARTCOIN, HYPE, LINK, LIT, MON, NEAR, PUMP, SOL, STRK, SUI, TRUMP, UNI, WLFI, XMR, XRP, ZEC, ZRO, kPEPE`

| Metric | Value |
|---|---:|
| WS Frames Processed / Eval Ticks | `26777001` / `52612` |
| Live L2/Ctx/1m-Trade Rows Recorded | `1685006` |
| Intra-Bar Cascade Signals Detected | `8` |
| Shadow Slots Opened / Closed / Pending `Alo` | `7` / `7` / `0` |
| Tape-Verified `Alo` Legs / Anti-Leg `Ioc` Legs / Missed No-Chase Pairs | `10` / `4` / `1` (`71.4%` Maker) |
| Realized Shadow Net PnL (Fees / Live Funding) | `$+17.8654` (`$2.4151` / `$-0.7984`) |
| Virtual Compounding Shadow Equity (Start -> Now, Max DD) | `$600.00` -> `$617.87` (`18.29%` DD) |
| Currently Open Intra-Bar Slots | `0` / `3` |

## Live Mainnet Shadow Compounding Tracks ($100 / $250 / $600 Pilot Sizes)

| Pilot Start ($) | Live Compounded Equity ($) | Net ROI (%) | Max DD (%) |
|---:|---:|---:|---:|
| `$100` | `$104.15` | `+4.15%` | `18.12%` |
| `$250` | `$260.38` | `+4.15%` | `18.12%` |
| `$600` | `$624.91` | `+4.15%` | `18.12%` |

## Recent Closed Intra-Bar Trades (Last 10)

| Slot ID | Pair | Long / Short | Net PnL ($) | Fees ($) | Funding ($) | Fill Mode |
|---|---|---|---:|---:|---:|---|
| `ws5-1795932168815-ONDO-LIT` | `LIT-ONDO` | `+ONDO / -LIT` | -10.0592 | 0.3645 | +0.0670 | `tape_alo_ioc_hedge` |
| `ws5-1796093809023-BTC-TRUMP` | `BTC-TRUMP` | `+BTC / -TRUMP` | +23.4773 | 0.2389 | -0.0484 | `tape_alo_100` |
| `ws5-1796140915287-BNB-TRUMP` | `BNB-TRUMP` | `+BNB / -TRUMP` | +89.0370 | 0.3726 | -0.5544 | `tape_alo_ioc_hedge` |
| `ws5-1796141864495-ETH-WLFI` | `ETH-WLFI` | `+ETH / -WLFI` | +48.2518 | 0.3726 | -0.3347 | `tape_alo_ioc_hedge` |
| `ws5-1796277776686-ZRO-LINK` | `LINK-ZRO` | `+ZRO / -LINK` | +5.4481 | 0.4561 | +0.0399 | `tape_alo_ioc_hedge` |
| `ws5-1796305145915-XRP-ZEC` | `XRP-ZEC` | `+XRP / -ZEC` | -125.2589 | 0.3040 | +0.0580 | `tape_alo_100` |
| `ws5-1796310011612-BNB-HYPE` | `BNB-HYPE` | `+BNB / -HYPE` | -13.0306 | 0.3062 | -0.0257 | `tape_alo_100` |
