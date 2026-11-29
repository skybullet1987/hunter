# Hyperliquid RV — Live Real-Mainnet Shadow Trading Dashboard

- **Updated:** `2026-11-29 22:40:52 UTC` | **Mainnet Write Lock:** `live_trading_enabled: false` (`0` real orders)
- **Combined Shadow Realized PnL:** `$+12.1752` | **Open MTM:** `$-3.7590` | **Combined Total:** **`$+8.4162`**
- **Recorded Mainnet Microstructure SQLite:** `1,176,206` rows (`L2=479,997`, `Ctx=479,997`, `1mTrades=216,212`)

## Engine Breakdown

| Engine | Status / Last Update | Closed Trades | Open Slots | Realized Net ($) | Open MTM ($) | Fees / Funding ($) | Virtual Eq ($600 start) |
|---|---|---:|---:|---:|---:|---|---:|
| **Engine 1: `1h` `6.0×` Cascade + Idle-Cash Carry** | `2026-11-29T22:00:46` | `7` | `1` | `$+22.2345` | `$-3.7590` | `$0.8741` / `$+2.3776` | `$622.23` |
| **Engine 2: Live WS Tape-Verified `4.5×` `120m/480m` Intra-Bar Cascade** | `2026-11-29T22:40:45` | `1` (`50.0%` Maker) | `0` (+`0` pend) | `$-10.0592` | `$+0.0000` | `$0.3645` / `$+0.0670` | `$589.94` |

## Live Pilot Compounding Tracks (`$100` / `$250` / `$600` Starting Capital)

| Pilot Tier | Engine 1 Equity (`ROI%`, `MaxDD%`) | Engine 2 Equity (`ROI%`, `MaxDD%`) |
|---:|---|---|
| `$100` | `$103.71` (`+3.71%`, DD `0.49%`) | `$98.32` (`-1.68%`, DD `1.68%`) |
| `$250` | `$259.26` (`+3.71%`, DD `0.49%`) | `$245.81` (`-1.68%`, DD `1.68%`) |
| `$600` | `$622.23` (`+3.71%`, DD `0.49%`) | `$589.94` (`-1.68%`, DD `1.68%`) |

## Currently Open Mainnet Shadow Positions

| Slot ID | Pair | Type / Fill Mode | Gross Ntl ($) | Live MTM PnL |
|---|---|---|---:|---:|
| `p5c-1795971600000-BTC-ETH-XMR` | `BTC-ETH-XMR` | `carry_overlay` | $311.12 | `$-3.7590` (`-120.8 bps`) |
