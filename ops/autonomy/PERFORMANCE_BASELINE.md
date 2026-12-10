# DOMINUS — Authoritative Performance Baseline & Live-vs-Shadow Ledger (`PERFORMANCE_BASELINE.md`)

**Baseline Established UTC:** `2026-11-16T11:13:13.991170+00:00` (Git `419d152`)  
**Latest Measurement UTC:** `2026-12-10T14:10:42.560609+00:00` (`remote_kraken_finland`)

> [!IMPORTANT]
> Simulated and shadow benchmarks (`is_real_money = False`) are strictly segregated from realized on-chain `pUSD` performance and may NEVER be reported as realized profit.

---

## 1. Verified Real-Money On-Chain Performance (`0x013A2474454fBd8738cff6a7f204eF1bc377F4e9`)

| Metric | Baseline Value | Latest Measured Value | Delta |
| :--- | :---: | :---: | :---: |
| **Total Reconciled Book Equity (`USD`)** | `$264.023528` | `$160.250259` | `$-103.773269` |
| **Liquid Free Collateral (`pUSD`)** | `$214.023528` | `$37.593359` | `$-176.430169` |
| **Deployed R0 Complete-Set / Box Capital (`USD`)** | `$50.00` | `$122.36` | `$+72.36` |
| **Mark-to-Bid Liquidation NAV (`USD`)** | `$260.5235` | `$143.9019` | `$-116.6216` (`unrl=$-16.35`) |
| **Closed Trade Count & Realized Status** | `78W / 0L (100.0%)` | `500 total closed` | `See authoritative ledger & forensics` |
| **Cumulative All-Time Realized P&L (`USD`)** | `$-105.4398` | `$-209.2131` | `$-103.7733` |
| **Hot-Loop Latency (`p50` / `p95`)** | `0.56ms / 1.85ms` | `2.03ms / 14.13ms` | `Sub-ms vs 200ms speedbump` |

---

## 2. Segregated Non-Cash Shadow Benchmarks (`is_real_money = False`)

| Shadow Suite | Baseline Simulated Metric | Latest Simulated Metric | Live Promotion Status |
| :--- | :---: | :---: | :--- |
| **`alpha124` Zero-Loss `T1000` Shadow** | `$1529.88` (`282W`) | `$334.17` (`170W`) | `Grad-8` (`8/8`, `0L`) feeder only |
| **Paper OOS Validation Benchmark** | `$2057.23` | `$2057.23` | Non-cash research benchmark |
