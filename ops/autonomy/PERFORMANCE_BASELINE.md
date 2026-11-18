# DOMINUS — Authoritative Performance Baseline & Live-vs-Shadow Ledger (`PERFORMANCE_BASELINE.md`)

**Baseline Established UTC:** `2026-11-16T11:13:13.991170+00:00` (Git `419d152`)  
**Latest Measurement UTC:** `2026-11-18T20:58:22.268688+00:00` (`remote_kraken_finland`)

> [!IMPORTANT]
> Simulated and shadow benchmarks (`is_real_money = False`) are strictly segregated from realized on-chain `pUSD` performance and may NEVER be reported as realized profit.

---

## 1. Verified Real-Money On-Chain Performance (`0x013A2474454fBd8738cff6a7f204eF1bc377F4e9`)

| Metric | Baseline Value | Latest Measured Value | Delta |
| :--- | :---: | :---: | :---: |
| **Total Reconciled Book Equity (`USD`)** | `$264.023528` | `$272.371997` | `$+8.348469` |
| **Liquid Free Collateral (`pUSD`)** | `$214.023528` | `$248.541997` | `$+34.518469` |
| **Deployed R0 Complete-Set / Box Capital (`USD`)** | `$50.00` | `$24.83` | `$-25.17` |
| **Mark-to-Bid Liquidation NAV (`USD`)** | `$260.5235` | `$272.0840` | `$+11.5605` |
| **Pure-Riskless Live Track Record** | `78W / 0L (100.0%)` | `251 total closed` | `0 losses post-lock` |
| **Cumulative All-Time Realized P&L (`USD`)** | `$-105.4398` | `$-97.0913` | `$+8.3485` |
| **Infrastructure Hurdle Rate (`$24.67/mo` VM)** | `1.30 bps/hr` | `1.26 bps/hr` | `11.6x covered by 15.12 bps/hr quoting` |
| **Hot-Loop Latency (`p50` / `p95`)** | `0.56ms / 1.85ms` | `0.15ms / 35.65ms` | `Sub-ms vs 200ms speedbump` |

---

## 2. Segregated Non-Cash Shadow Benchmarks (`is_real_money = False`)

| Shadow Suite | Baseline Simulated Metric | Latest Simulated Metric | Live Promotion Status |
| :--- | :---: | :---: | :--- |
| **`alpha124` Zero-Loss `T1000` Shadow** | `$1529.88` (`282W`) | `$1741.57` (`315W`) | `Grad-8` (`8/8`, `0L`) feeder only |
| **Paper OOS Validation Benchmark** | `$2057.23` | `$2057.23` | Non-cash research benchmark |
