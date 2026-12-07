# Hyperliquid RV — Live Real-Mainnet Shadow Trading Dashboard

- **Updated:** `2026-12-04 04:22:10 UTC` | **Mainnet Write Lock:** `live_trading_enabled: false` (`0` real orders)
- **Combined Shadow Realized PnL:** `$-309.5746` | **Open MTM:** `$+1.8671` | **Combined Total:** **`$-307.7075`**
- **Recorded Mainnet Microstructure SQLite:** `1,865,194` rows (`L2=760,747`, `Ctx=760,747`, `1mTrades=343,700`)

## Engine Breakdown

| Engine | Status / Last Update | Closed Trades | Open Slots | Realized Net ($) | Open MTM ($) | Fees / Funding ($) | Virtual Eq ($600 start) |
|---|---|---:|---:|---:|---:|---|---:|
| **Engine 1: `1h` `6.0×` Cascade + Idle-Cash Carry** | `2026-12-04T04:00:43` | `13` | `1` | `$-327.4400` | `$+1.8671` | `$2.1744` / `$+3.6372` | `$272.56` |
| **Engine 2: Live WS Tape-Verified `4.5×` `120m/480m` Intra-Bar Cascade** | `2026-12-04T04:21:48` | `7` (`71.4%` Maker) | `0` (+`0` pend) | `$+17.8654` | `$+0.0000` | `$2.4151` / `$-0.7984` | `$617.87` |

## Live Pilot Compounding Tracks (`$100` / `$250` / `$600` Starting Capital)

| Pilot Tier | Engine 1 Equity (`ROI%`, `MaxDD%`) | Engine 2 Equity (`ROI%`, `MaxDD%`) |
|---:|---|---|
| `$100` | `$53.24` (`-46.76%`, DD `49.74%`) | `$104.15` (`+4.15%`, DD `18.12%`) |
| `$250` | `$133.09` (`-46.76%`, DD `49.74%`) | `$260.38` (`+4.15%`, DD `18.12%`) |
| `$600` | `$319.42` (`-46.76%`, DD `49.74%`) | `$624.91` (`+4.15%`, DD `18.12%`) |

## Currently Open Mainnet Shadow Positions

| Slot ID | Pair | Type / Fill Mode | Gross Ntl ($) | Live MTM PnL |
|---|---|---|---:|---:|
| `p5c-1796212800000-BTC-ETH-TRUMP-WLFI` | `BTC-ETH-TRUMP-WLFI` | `carry_overlay` | $317.70 | `$+1.8671` (`+58.8 bps`) |
