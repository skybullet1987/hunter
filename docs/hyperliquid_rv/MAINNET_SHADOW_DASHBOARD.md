# Hyperliquid RV — Live Real-Mainnet Shadow Trading Dashboard

- **Updated:** `2026-12-03 12:14:54 UTC` | **Mainnet Write Lock:** `live_trading_enabled: false` (`0` real orders)
- **Combined Shadow Realized PnL:** `$+186.1009` | **Open MTM:** `$-143.4614` | **Combined Total:** **`$+42.6396`**
- **Recorded Mainnet Microstructure SQLite:** `1,735,921` rows (`L2=708,097`, `Ctx=708,097`, `1mTrades=319,727`)

## Engine Breakdown

| Engine | Status / Last Update | Closed Trades | Open Slots | Realized Net ($) | Open MTM ($) | Fees / Funding ($) | Virtual Eq ($600 start) |
|---|---|---:|---:|---:|---:|---|---:|
| **Engine 1: `1h` `6.0×` Cascade + Idle-Cash Carry** | `2026-12-03T12:00:42` | `11` | `2` | `$+35.3941` | `$-141.1488` | `$1.4882` / `$+3.7969` | `$635.39` |
| **Engine 2: Live WS Tape-Verified `4.5×` `120m/480m` Intra-Bar Cascade** | `2026-12-03T12:14:50` | `4` (`60.0%` Maker) | `1` (+`0` pend) | `$+150.7068` | `$-2.3125` | `$1.3487` / `$-0.8705` | `$750.71` |

## Live Pilot Compounding Tracks (`$100` / `$250` / `$600` Starting Capital)

| Pilot Tier | Engine 1 Equity (`ROI%`, `MaxDD%`) | Engine 2 Equity (`ROI%`, `MaxDD%`) |
|---:|---|---|
| `$100` | `$105.91` (`+5.91%`, DD `0.97%`) | `$126.29` (`+26.29%`, DD `1.68%`) |
| `$250` | `$264.79` (`+5.91%`, DD `0.97%`) | `$315.71` (`+26.29%`, DD `1.68%`) |
| `$600` | `$635.49` (`+5.91%`, DD `0.97%`) | `$757.71` (`+26.29%`, DD `1.68%`) |

## Currently Open Mainnet Shadow Positions

| Slot ID | Pair | Type / Fill Mode | Gross Ntl ($) | Live MTM PnL |
|---|---|---|---:|---:|
| `p5c-1796212800000-BTC-ETH-TRUMP-WLFI` | `BTC-ETH-TRUMP-WLFI` | `carry_overlay` | $317.70 | `$+3.9637` (`+124.8 bps`) |
| `p3s-1796281200000-XMR-STRK` | `STRK-XMR` | `cascade` | $1143.71 | `$-145.1125` (`-1268.8 bps`) |
| `ws5-1796277776686-ZRO-LINK` | `LINK-ZRO` | `tape_alo_ioc_hedge` | $1013.45 | `$-2.3125` (`-22.8 bps`) |
