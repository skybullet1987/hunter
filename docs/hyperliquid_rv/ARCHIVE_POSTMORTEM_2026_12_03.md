# Hyperliquid RV Liquidation-Cascade Strategy — Archival & Post-Mortem Record

- **Archive Date (UTC):** `2026-12-04 04:22 UTC` (`2026-12-03 11:22 PM EST`)
- **Disposition:** **`SHELVED / ARCHIVED — DO NOT DEPLOY TO MAINNET`**
- **Owner Decision:** Shelve Hyperliquid relative-value cascade strategy cleanly and keep 100% live trading focus on bounded-risk Polymarket (`R0`) operations.
- **Real Capital Risked / Lost:** **`$0.00`** (`0` Mainnet orders ever submitted; `live_trading_enabled: false`, `networks.mainnet.read_only: true` remained enforced throughout).

---

## 1. Final Verified Shutdown & Safety State

| Verification Item | Final Archived State |
|---|---|
| **Background Daemons (`Engine 1` & `Engine 2`)** | **STOPPED** (`0` background tasks, `0` Windows `hyperliquid_rv` Python processes) |
| **Mainnet Safety Lock (`config/hyperliquid_rv_config.json`)** | `live_trading_enabled: false`, `networks.mainnet.read_only: true` (`0` `/exchange` calls) |
| **Mainnet Account (`0x9703B716...50A5`)** | Untouched at `$8.80 USDC` (`unifiedAccount`); `HL_MAINNET_*` env vars never configured |
| **Testnet Account** | Verified flat (`$604.88 USDC`, `0` open positions, `0` open orders) |
| **Recorded Live Mainnet Microstructure SQLite** | Preserved intact at `data/hyperliquid_rv/phase5_ws_live/ws_microstructure.sqlite` (`1,865,194` rows across `10.3` continuous days of live Mainnet L2/OI/Funding/1m-Trade tape) |

---

## 2. Final 10-Day Real-Mainnet Shadow Scorecard (`2026-11-23` → `2026-12-04 UTC`)

Gate `G7` (`>= 10` closed live Mainnet cascades prior to funding) worked exactly as designed: after `11` closed live Mainnet cascades (`20` total closed shadow trades including idle-cash carry), live stress exposed an unacceptable short-gamma tail risk and tripped `G6_LIVE_SHADOW_PNL_POSITIVE = HOLD`.

| Engine | Closed Trades (`W/L`) | Live Cascades (`W/L`) | Realized Net PnL | Compounded ROI / Max DD | Execution Fidelity |
|---|---:|---:|---:|---:|---|
| **Engine 1 (`1h` `6.0×` Cascade + Idle-Cash Carry)** | `13` (`8W/5L`) | `4` (`2W/2L`) | **`-$327.44`** | **`-46.76%` / `49.74%` DD** | Shadow `1h` bar close |
| **Engine 2 (WS `4.5×` `120m/480m`, `45s` `Alo` TTL)** | `7` (`4W/3L`) | `7` (`4W/3L`) | **`+$17.87`** | **`+4.15%` / `18.12%` DD** | **`71.4%` Maker** (`10` `Alo` / `4` `Ioc`, `1` clean no-chase skip) |
| **Combined Shadow Total** | **`20` (`12W/8L`)** | **`11` (`6W/5L`)** | **`-$309.57`** | — | `$0.00` real capital risked |

### Notable Live Closed Cascades (Exact Settled Results)
- **Winners:** `BNB-TRUMP` (`+$89.04`, `TRUMP` pre-2h `+24.51%` → post-8h `-20.62%`), `ETH-WLFI` (`+$48.25`, `WLFI` pre-2h `+18.37%` → post-8h `-12.52%`), `BTC-TRUMP` (`+$23.48`), `WLFI-XRP` (`+$21.29`), `LTC-NEAR` (`+$8.44`), `LINK-ZRO` (`+$5.45`).
- **Tail-Event Losers (Dec 3, 2026):**
  - `STRK-XMR` (Engine 1 `6.0×` only): **`-$237.68`** (`-20.8%` spread blowout; `-37.4%` equity hit on a single trade). `STRK` was outside Engine 2's Top-25 blue-chip universe and surged `+30%+` while `XMR` dropped `-9.1%`.
  - `XRP-ZEC` (fired on **both** Engine 1 & Engine 2): **`-$125.16`** (Engine 1) + **`-$125.26`** (Engine 2, `-12.4%` spread). Tick forensics proved `ZEC` had only moved `+3.97%` over the prior 2h before exploding **`+28.00%`** over the next 8h — a low-vol breakout start masquerading as a `>= 2.5σ` dislocation.
  - Smaller losses: `BNB-HYPE` (`-$13.03`), `LIT-ONDO` (`-$10.06`).

---

## 3. Root-Cause Post-Mortem (Permanent Lessons — Do Not Repeat)

1. **Unbounded Short-Gamma Structural Flaw:**
   - Despite passing strict zero-leakage Pre-Holdout + Sealed Holdout gates (`+7.16` Sharpe on `36d` `1h` Holdout, `+4.13` Sharpe on `52d` `15m` Mainnet data, where the worst historical spread was `-5.5%`), live altcoin momentum bursts can rip `+28%` to `+40%+` over 8 hours with zero mean reversion.
   - Shorting single mid-cap altcoins at `4.5×–6.0×` leverage carries an asymmetric, fat-tailed left skew ("picking up dollars in front of a steamroller"). Even Engine 2, which dodged `STRK-XMR` and stayed slightly positive (`+$17.87`), lost **83% of its entire 10-day gain on one single `ZEC` breakout**.
2. **Per-Trade Stop-Losses Do Not Rescue It (Lab A Proof):**
   - Strictly blinded `1h` (`145.8d`) and `15m` (`41.6d`) Lab A audits proved that trailing profit-locks cut the right tail in both splits, and realistic instant `-4%..-5%` catastrophic stops destroyed `-$43` to `-$150` of Train/Val PnL by panicking out at the bottom of V-shaped bounces.
3. **Uncoordinated Multi-Engine Double-Exposure:**
   - Running Engine 1 and Engine 2 independently caused both engines to take `XRP-ZEC` 39 minutes apart (`-$250.42` combined). Any future multi-sleeve Hyperliquid deployment MUST enforce the Phase 7 `UnifiedPortfolioCoordinator` cross-engine coin-conflict lock.
4. **Shadow Gating Worked 100%:**
   - Refusing to touch Mainnet until `G7` (`10+` live cascades) and keeping `live_trading_enabled: false` prevented an immediate `-47%` live loss.

---

## 4. Archived Reusable Assets (Intact on Disk)

All code, tests (`507+` stdlib `unittest` tests), and datasets remain cleanly archived with zero modification to Polymarket/PAA infrastructure:
- **Core Infrastructure:** `src/hyperliquid_rv/` (pure-stdlib Hyperliquid `/info` + WS feed, EIP-712 signer, L2 microstructure optimizer, `UnifiedPortfolioCoordinator`, purged WFO/CPCV/SPA/DSR validation harness).
- **Live Mainnet Microstructure Dataset:** `data/hyperliquid_rv/phase5_ws_live/ws_microstructure.sqlite` (`1,865,194` tick/bar rows).
- **Frozen Final Snapshots:**
  - [MAINNET_SHADOW_DASHBOARD.md](file:///C:/Users/Anton/source/repos/Dominus/docs/hyperliquid_rv/MAINNET_SHADOW_DASHBOARD.md)
  - [MAINNET_PREFLIGHT_CHECKLIST.md](file:///C:/Users/Anton/source/repos/Dominus/docs/hyperliquid_rv/MAINNET_PREFLIGHT_CHECKLIST.md)
  - [PHASE6_PROFIT_MAXIMIZATION_REPORT.md](file:///C:/Users/Anton/source/repos/Dominus/docs/hyperliquid_rv/PHASE6_PROFIT_MAXIMIZATION_REPORT.md)
  - [PHASE7_MICROSTRUCTURE_AUDIT.md](file:///C:/Users/Anton/source/repos/Dominus/docs/hyperliquid_rv/PHASE7_MICROSTRUCTURE_AUDIT.md)

**Future Re-Entry Guidance (Only If Ever Revisited):** Do **not** reactivate leveraged single-altcoin relative-value shorting. Only consider structurally bounded Hyperliquid strategies such as **same-asset Spot + Perp delta-neutral funding carry** (`+1.0 Spot / -1.0 Perp` on `unifiedAccount`), where directional squeeze risk is mathematically zero.
