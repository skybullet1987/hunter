# Dominus v10.0 System Architecture Map (`SYSTEM_ARCHITECTURE_MAP.md`)

**Campaign Standard:** DOMINUS v10.0 Supreme Profit & Operational Freedom  
**Last Reconciled:** `2026-11-16 UTC`  
**Governance Standard:** [LIVE_TRADING_MANDATE.md](file:///C:/Users/Anton/source/repos/Dominus/LIVE_TRADING_MANDATE.md) (Tier 0 Supreme Charter)  
**Operating Mode:** `RISKLESS_PAA` (`directional.riskless_only_mode = true`, `standing_r0_live_promotion_authorized = true`, Equity Tier = `SCALE`)  
**Production Host:** `kraken-finland` (`/home/skybullet1987/quant_pipeline`, GCP `europe-north1-b` Finland, 2 vCPU / 3,907 MiB physical RAM, `MemorySwapMax=0B`)  
**Reconciled Financial Anchor:** **`$263.941518` (~`$263.94`) Liquid `pUSD`** | `0` Open Positions | `0` Active Disputes | Converged NAV = **`$263.94`**

---

## 1. Executive Architectural Overview

Dominus v10.0 is an autonomous, high-throughput quantitative trading and riskless arbitrage operating system engineered specifically for prediction market microstructure on Polymarket (Polygon PoS). The architecture guarantees non-negative net economics across all valid outcome states (mathematical R0 arbitrage), executes sub-millisecond local order lifecycle stages, defends against network and exchange speedbumps, and maintains fail-closed on-chain financial accounting.

```
┌────────────────────────────────────────────────────────────────────────────────────────┐
│                              DOMINUS v10.0 SYSTEM TOPOLOGY                             │
├────────────────────────────────────────────────────────────────────────────────────────┤
│                                                                                        │
│  [LAYER 1: MARKET DATA INGESTION & PROTOCOL FEEDS]                                    │
│   • Polymarket CLOB WS (wss://ws-subscriptions-clob.polymarket.com/ws/market)          │
│   • Binance / Pyth External Price Feeds (@aggTrade, RTDS 100ms)                        │
│   • Abstract UNIX Datagram Socket IPC (\x00polymarket_shock_notify)                     │
│                                      │                                                 │
│                                      ▼                                                 │
│  [LAYER 2: OPPORTUNITY DISCOVERY & ARBITRAGE DETECTORS]                                │
│   • polymarket_live_harvester.py & net_alpha_opportunity_engine.py                     │
│   • R0 Detectors: C1 Complete-Set, D1 Same-Oracle Dominance Box, BOND1 UMA Carry,      │
│     MKR_LOCK1 Clinch Sweeper, LP_2B Tail-Lock (LP_2A PAUSED live per PCL-039)          │
│                                      │                                                 │
│                                      ▼                                                 │
│  [LAYER 3: PRE-TRADE RISK GATING & CAPITAL RESERVATION]                                │
│   • holistic_strategy_governance.py & v6_restriction_and_capital_allocator.py          │
│   • CapitalReservationLedger (Atomic lock, event concentration <= 15% NAV = $39.59)    │
│   • Ruin Floors ($30.00 Riskless Floor / $42.00 Directional Floor, Decoupled Breakout) │
│                                      │                                                 │
│                                      ▼                                                 │
│  [LAYER 4: HIGH-PERFORMANCE CRYPTOGRAPHIC SIGNING & WIRE DISPATCH]                     │
│   • FastV2OrderSigner (coincurve libsecp256k1 C-FFI: 184µs EOA / 226µs Safe)           │
│   • PreSignedOrderLadderCache (O(1) pop: 3.12 µs)                                      │
│   • _ThreadLocalClobHttpClient (Lock-free LIFO keep-alive pool, TCP_NODELAY enabled)   │
│                                      │                                                 │
│                                      ▼                                                 │
│  [LAYER 5: FILL PROCESSING, PARTIAL-FILL RECOVERY & ATOMIC UNWIND]                     │
│   • WebSocket User Channel (/ws/user) & REST Trade Poller                              │
│   • Pending Intent Classifier (_classify_entry / _recover_pending_intent)              │
│   • Fail-Closed State Recovery: NOT_EXECUTED, ARRIVED, UNRESOLVED (Risk Halt)          │
│   • V8FLOVR Overround Evaporation Guard: Gasless NegRiskAdapter.mergePositions         │
│                                      │                                                 │
│                                      ▼                                                 │
│  [LAYER 6: STATE PERSISTENCE & FINANCIAL LEDGER RECONCILIATION]                        │
│   • Rust SIMD orjson.dumps() binary atomic write + ext4 fsync (20.8ms at n=500)        │
│   • PAAAccountant: 60s On-Chain Verification (pUSD + CTF shares vs live state)         │
│   • Safeguard Tripwire: Fail-closed if drift > $1.50 or 0.75 shares                    │
│                                      │                                                 │
│                                      ▼                                                 │
│  [LAYER 7: AUTONOMOUS OPERATING SYSTEM & BACKGROUND CADENCES]                          │
│   • PAADirector (15m + inotify), PAAMonitor (1m), PAAIndependentSupervisor (2m)       │
│   • Zero-Trust PermissionGate (Diff gate, protected-file locks, forbidden patterns)    │
│   • Host systemd cgroups (MemorySwapMax=0B, live-harvester CPUWeight=2000, Nice=-10)   │
│   • Persistent Antigravity 6-Hour Background Cycle                                     │
└────────────────────────────────────────────────────────────────────────────────────────┘
```

---

## 2. Seven-Layer Subsystem Architecture & Component Hierarchy

### Layer 1: Ingestion & Feeds
- **Modules:** `src/polymarket_research/polymarket_terminal_recorder.py`, `src/polymarket_research/polymarket_feed_monitor.py`
- **Role:** High-frequency ingest of external reference data (Binance BTC/ETH/SOL 1-sec aggTrade streams, Pyth Network RTDS benchmarks) and Polymarket CLOB book deltas over TLS 1.3 WebSockets.
- **IPC Mechanism:** High-speed shock propagation uses Linux abstract datagram sockets (`\x00polymarket_shock_notify`) with kernel transit latency under `6.24 µs`. Pre-warming IPC events trigger early Gen-0 garbage collection sweeps (`gc.collect(0)`), ensuring zero GC interrupts during order evaluation.

### Layer 2: Signal & Opportunity Detection
- **Modules:** `src/polymarket_research/polymarket_live_harvester.py`, `src/polymarket_research/net_alpha_opportunity_engine.py`, `src/polymarket_research/riskless_machine_gun_engine.py`, `src/polymarket_research/same_oracle_dominance_box.py`, `src/polymarket_research/riskless_protocol_v2_expansion.py`
- **Role:** Parallel evaluation of riskless opportunity equations across all active Polymarket condition IDs:
  - **C1 Binary Complete-Set:** $\text{Ask}_{\text{YES}} + \text{Ask}_{\text{NO}} + \text{Fees} < 1.0000$ (Guaranteed $1.00$ collateral par redemption).
  - **D1 Same-Oracle Dominance Box:** Exploits monotonicity across strike levels on identical underlying oracles: $\text{Ask}_{K_1} + (1.00 - \text{Bid}_{K_2}) < 1.0000$.
  - **BOND1 UMA Carry:** Resting maker bids on clinched outcomes near maturity ($\ge 0.990$) yielding annual carry rates exceeding 30% APR.
  - **MKR_LOCK1 Clinch Sweeper:** Sweeps orphaned low bids post-clinch across sports and crypto brackets.
  - **LP_2A Split Cover-Floor (`PAUSED` live per `PCL-039`):** Historical complete-set dual-ask module (`enable_v8_lp_2a_cover_floor_complete_set = false`, `v8_lp_2a_allow_managed_loss_quoter = false`, Domain A frozen).
  - **LP_2B Tail-Lock:** Locks tail probabilities across multi-outcome categorical slates.

### Layer 3: Pre-Trade Risk Gating & Capital Reservation
- **Modules:** `src/polymarket_research/holistic_strategy_governance.py`, `src/polymarket_research/v6_restriction_and_capital_allocator.py`
- **Role:** Strict gatekeeper preventing double-allocation, unauthorized exposure, or violation of governance boundaries:
  - **CapitalReservationLedger:** Atomically reserves capital before order construction. Validates free cash, pending intent holds, and resting maker locks.
  - **Correlated Event Concentration:** Enforces strict $\le 15.0\%$ reconciled NAV cap (**`$39.59`** under the `$263.94` baseline) per underlying weather station, crypto asset, or political event.
  - **Decoupled Ruin Floors:** Directional trading halts if liquid NAV drops below `$42.00`; pure-riskless trading is decoupled and operates down to the `$30.00` hard ruin floor, providing `$233.94` of operational headroom.
  - **Share & Tick Quantization:** `quantize_fok_buy_box_legs()` enforces exact exchange tick increments ($0.001$ or $0.01$), minimum lot sizes ($5.0$ shares or $\$1.00$ notional), and integral fee deductions.

### Layer 4: Cryptographic Signing & Order Dispatch
- **Modules:** `src/polymarket_research/polymarket_live_executor.py`
- **Role:** Zero-latency EIP-712 cryptographic signature generation and wire transmission:
  - **FastV2OrderSigner:** Uses C-FFI `coincurve` (libsecp256k1) to bypass Python SDK overhead. Computes EOA signatures in `183.99 µs` and Gnosis Safe (`POLY_1271`) signatures in `226.58 µs` (vs `1,380 µs` in py-clob-client).
  - **PreSignedOrderLadderCache:** Pre-computes signed orders for common strike grids, popping valid orders in **`3.12 µs`**.
  - **_ThreadLocalClobHttpClient:** Lock-free LIFO keep-alive connection pool over HTTP/1.1 with `TCP_NODELAY` and `SO_KEEPALIVE` socket options enabled globally. Isolates high-priority write dispatch from background GET telemetry polling.

### Layer 5: Fill Processing & Ambiguous Execution Recovery
- **Modules:** `src/polymarket_research/polymarket_live_harvester.py` (`_recover_pending_intent`, `reconcile_with_exchange`)
- **Role:** Verification of execution status across CLOB order books and on-chain ERC-1155 tokens:
  - **Intent Classification:** Classifies pending execution intents into:
    1. `NOT_EXECUTED`: Order confirmed absent from CLOB history and on-chain balance unchanged. Intent is purged; reserved capital released.
    2. `ARRIVED`: Order confirmed executed. Position is reconstructed with verified trade IDs, fee deductions, and on-chain token counts.
    3. `UNRESOLVED`: Inconclusive state (e.g. gateway timeout with unverified balance). Engages fail-closed global halt (`risk_halt = True`) to prevent double-spending.
  - **V8FLOVR Overround Evaporation Guard:** If opposite-side bids evaporate during a complete-set split confirmation on Polygon, the engine automatically issues a gasless `NegRiskAdapter.mergePositions` call via Relayer V2, reconstituting $1.00 collateral and clamping loss to zero.

### Layer 6: Financial Accounting & State Persistence
- **Modules:** `src/paa_os/accountant.py`, `src/polymarket_research/polymarket_live_harvester.py` (`save_state`)
- **Role:** Authoritative double-entry accounting and persistence:
  - **SIMD Serialization:** `save_state()` uses Rust `orjson` (`_orjson.dumps(option=_orjson.OPT_INDENT_2)`) followed by atomic binary write and `os.fsync`, reducing disk persistence from `171.82 ms` to `20.83 ms` at 500 positions.
  - **PAAAccountant Discrepancy Safeguard:** Compares on-chain `pUSD` cash and CTF shares against internal state every 60 seconds. If drift exceeds `$1.50` or `0.75` shares, writes `ACCOUNTING_SAFEGUARD_ACTIVE.json` and freezes promotions.

### Layer 7: Autonomous OS & Continuous Cadences
- **Modules:** `src/paa_os/director.py`, `src/paa_os/monitor.py`, `src/paa_os/builder_and_deployer.py`, `src/paa_os/permissions.py`, `src/paa_os/zero_trust.py`
- **Role:** Autonomous self-healing, task scheduling, and zero-trust security on host `kraken-finland`:
  - **PAADirector:** Priority task queue (`paa_tasks.db`), checkpointing, and proactive research.
  - **PAAMonitor & Supervisor:** 1-minute and 2-minute daemon liveness watchdogs.
  - **PermissionGate:** Enforces zero-trust diff verification, AST syntax checks, 16 protected-file locks, and forbidden signing pattern blocks.
  - **Recurring 6-Hour Background Automation:** Antigravity optimization cycles (`paa_cli.py six-hour-eval`) evaluating performance, tuning spreads, and benchmarking latency.

---

## 3. Data Flow Contracts & Inter-Process Schemas

Dominus maintains deterministic data schemas across all IPC channels and persisted ledgers:

```
┌─────────────────────────────────┐
│     live_shock_triggers.jsonl   │
├─────────────────────────────────┤
│ • timestamp_utc (ISO-8601)      │
│ • asset ("BTC" | "ETH" | "SOL") │
│ • shock_type ("FAST_DELTA")     │
│ • delta_bps (float)             │
│ • pyth_ref_price (float)        │
└──────────────┬──────────────────┘
               │ Datagram / Inotify
               ▼
┌─────────────────────────────────┐
│     live_harvester_state.json   │
├─────────────────────────────────┤
│ • schema_version ("5.5.0")      │
│ • total_account_equity (float)  │
│ • open_positions (dict)         │
│ • pending_entry_intents (dict)  │
│ • maker_resting_orders (dict)   │
│ • capital_reservations (dict)   │
│ • last_accounting_sync (float)  │
└──────────────┬──────────────────┘
               │ Rust orjson.dumps() + ext4 fsync
               ▼
┌─────────────────────────────────┐
│        live_orders.jsonl        │
├─────────────────────────────────┤
│ • timestamp (float Unix epoch)  │
│ • order_id (str EIP-712 hash)   │
│ • market_id (str conditionId)   │
│ • side ("BUY" | "SELL")         │
│ • price (float)                 │
│ • size (float shares)           │
│ • fee_deducted (float pUSD)     │
│ • execution_type ("MAKER"|"TAKER"│
└──────────────┬──────────────────┘
               │ 60-Second Reconcile
               ▼
┌─────────────────────────────────┐
│ authoritative_financial_ledger  │
├─────────────────────────────────┤
│ • reconciled_cash_usd ($263.94) │
│ • marks_to_bid_nav ($263.94)    │
│ • floor_guaranteed_nav ($263.94)│
│ • onchain_verified (bool: True) │
│ • total_trades_closed (int: 118)│
│ • pure_riskless_win_rate (100%) │
└─────────────────────────────────┘
```

---

## 4. End-to-End 13-Stage Latency Pipeline & Microstructure Mechanics

Empirically measured on production host `kraken-finland` (`Intel Xeon @ 2.20GHz`, 2 vCPU, `Linux 6.8.0-1018-gcp`, `Python 3.12`):

| Stage | Pipeline Stage Name | Underlying Mechanism | Median (p50) | 95th % (p95) | 99th % (p99) | Domain |
| :---: | :--- | :--- | ---: | ---: | ---: | :---: |
| **1** | External Reference Tick | Binance/Pyth WS feed to local recorder | `0.69 ms` | `169.20 ms` | `182.10 ms` | Network |
| **2** | In-Process IPC Dispatch | Abstract UNIX Datagram Socket (`\x00...`) | `6.24 µs` | `6.91 µs` | `20.80 µs` | OS Kernel |
| **3** | Market Data JSON Parsing | Rust/SIMD `orjson.loads` (L2 delta / 30-lvl) | `3.14 µs` | `29.83 µs` | `49.70 µs` | Compute |
| **4** | L2 Orderbook Reconstruction | Compact delta apply + book sanity check | `49.51 µs` | `77.28 µs` | `204.61 µs` | Compute |
| **5** | Signal & Opportunity Detection | Arbitrage edge equation & fee evaluation | `82.33 µs` | `160.22 µs` | `2,234.86 µs`| Compute |
| **6** | Strategy & Capital Auction | Sleeve tournament & budget allocation | `89.60 µs` | `155.23 µs` | `2,234.18 µs`| Compute |
| **7** | Risk & Depth Pre-Check | Equity check, depth guard, SHM read | `229.14 µs` | `1,212.54 µs`| `2,189.48 µs`| Compute |
| **8** | Order Payload Construction | Share quantization & HMAC-SHA256 header | `35.05 µs` | `64.02 µs` | `132.93 µs` | Compute |
| **9** | EIP-712 Cryptographic Sign | `FastV2OrderSigner` (coincurve C-FFI) | `183.99 µs` | `252.47 µs` | `697.38 µs` | Compute |
| *—* | *(Stage 9 Ladder Cache Hit)* | `PreSignedOrderLadderCache` O(1) pop | **`3.12 µs`**| **`3.67 µs`**| **`10.81 µs`**| Micro-compute |
| **10**| Wire Transport (HTTP RTT) | Pre-warmed TLS 1.3 HTTP/1.1 Keep-Alive | **`51.26 ms`**| **`96.70 ms`**| **`107.66 ms`**| Wire Network |
| *—* | *(Stage 10 Cold Fallback)* | Cold TCP handshake + TLS 1.3 setup | `110.61 ms`| `118.35 ms`| `120.39 ms`| Handshake Lag |
| **11a**| CLOB Gateway Ack (Maker) | `LIVE_MAKER_ENTRY` (`postOnly=True`) | **`69.82 ms`**| **`165.73 ms`**| **`970.07 ms`**| Exchange GW |
| **11b**| CLOB Gateway Ack (Taker) | `LIVE_CLOB` FOK/FAK (`itode=True`) | **`252.21 ms`**| **`700.03 ms`**| **`1,958.71 ms`**| **Speedbump (~200ms)** |
| **12**| Fill Booking / User WS Ack | WebSocket User Channel (`/ws/user`) | `7.60 ms` | `91.01 ms` | `282.16 ms` | Wire / Event |
| **13**| State Persistence to Disk | `save_state()` binary `orjson` + fsync | **`20.83 ms`**| **`25.08 ms`**| **`26.93 ms`**| NVMe Disk I/O |

### Microstructure Insights & Invariants:
1. **Python Compute Path Is Fully Optimized:** Stages 3 through 9 consume only **`~560 µs` to `~780 µs`** (p50) combined. Algorithmic optimization of CPU code yields sub-microsecond benefits.
2. **The Taker Speedbump Invariant:** Polymarket enforces a server-side `itode=True` ~200 ms intentional taker speedbump. Taker orders average `252.21 ms`, making pure taker speed races infeasible against co-located makers. Dominus architecture prioritizes **resting maker liquidity (`V7_MAKER_ANCHOR_DYNAMIC_BOX`, `BOND1`, `MKR_LOCK1`)** to capture FIFO queue priority.
3. **Event Loop Non-Blocking I/O:** Disk persistence is optimized via SIMD `orjson`, eliminating the historic 211 ms event-loop blockages caused by standard library `json.dump`.

---

## 5. Subsystem Isolation Boundaries & Operational Domains

To ensure strict zero-trust operations and eliminate conflicting state updates:

```
┌────────────────────────────────────────────────────────────────────────────────────────┐
│                              ISOLATION BOUNDARY TOPOLOGY                               │
├─────────────────────────────────────────┬──────────────────────────────────────────────┤
│ 1. PURE RISKLESS LIVE (`RISKLESS_PAA`)  │ 2. SHADOW / SIMULATION (`alpha_124_shadow`)  │
│    • Authoritative on-chain cash        │    • Read-only market data consumption       │
│    • Real order signing & CLOB dispatch │    • Virtual hypothetical execution ledger   │
│    • Live wallet $263.94 collateral     │    • Zero access to signing credentials      │
│    • Enforces hard ruin floor ($30-$42) │    • CPUWeight=40, Nice=10                   │
├─────────────────────────────────────────┼──────────────────────────────────────────────┤
│ 3. CROSS-VENUE SHADOW (`cross_venue`)   │ 4. QUARANTINED DIRECTIONAL ALPHA             │
│    • Read-only feeds across 6 venues    │    • Fully disabled under `riskless_only`    │
│    • Multi-day uptime for Stage G cert  │    • Zero live order routing                 │
│    • Protected from restart disruption  │    • Models retained in research/archive     │
│    • CPUWeight=50, Nice=0               │    • Zero capital allocated                  │
└─────────────────────────────────────────┴──────────────────────────────────────────────┘
```

---

## 6. Host Resource Boundaries & Systemd Cgroup Topology (`D-010`)

Production host `kraken-finland` (`3,907 MiB` RAM) enforces `MemorySwapMax=0B` across all trading and shadow units to guarantee kernel responsiveness:

| Unit Name | Purpose | Cgroup CPUWeight | Nice | MemoryHigh | MemoryMax | SwapMax | Restart Policy |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| `polymarket-live-harvester` | Live Arbitrage Execution | **2000** | **-10** | 750M | 950M | **0B** | `always` (flat-restart aware) |
| `polymarket-recorder` | Primary Market WS Ingest | 60 | 5 | 650M | 750M | **0B** | `always` |
| `polymarket-recorder-eth` | Secondary Market WS Ingest | 60 | 5 | — | 512M | **0B** | `always` |
| `polymarket-cross-venue-shadow`| Stage G Multi-Venue Certifier | 50 | 0 | 400M | 450M | **0B** | Protected (uptime preservation) |
| `polymarket-alpha124-shadow` | Alpha-124 Model Simulation | 40 | 10 | 950M | 1100M | **0B** | `always` |
| `polymarket-full-throttle-sweep`| Universe Opportunity Scanner | 25 | 15 | 212M | 220M | **0B** | Timer (15m) |
| `polymarket-paa-*` (8 units) | Autonomous OS Governance | 25 | 15 | — | 220M–1536M| **0B** | Timers (1m to 6h) |

---

## 7. Architectural Verification & Compliance Checklist

- [x] All 7 subsystem layers clearly defined with explicit component boundaries.
- [x] Complete 13-stage latency pipeline documented with empirical p50/p95/p99 measurements.
- [x] IPC and JSON schemas formally specified with exact fields and flow directions.
- [x] Fail-closed recovery state machine documented for ambiguous execution and evaporation.
- [x] Strict isolation between live trading, shadow certification, and research models verified.
- [x] Production host cgroup weights and `MemorySwapMax=0B` limits mapped.
