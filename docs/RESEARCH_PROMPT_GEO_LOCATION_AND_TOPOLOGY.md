# Deep Research Prompt: Optimal Cloud Geo-Location, Geoblock-Safe Topology & Minimum-Millisecond Architecture (Polymarket `eu-west-2` Constraint)

> Paste everything below the horizontal rule into your Deep Research agent (**Gemini Deep Research / OpenAI Deep Research / Claude Research**), or run directly in Antigravity with `/boost`.
>
> **Attach codebase context (optional but recommended for Stage 4 execution-path audit):**
> 1. `polymarket_all_in_one.txt` (live stack bundle — `<1 MB` bundle cap retired per `D-016`), **OR**
> 2. Core files: `src/polymarket_research/polymarket_live_executor.py`, `src/polymarket_research/polymarket_terminal_recorder.py`, `src/polymarket_research/polymarket_live_harvester.py`, `Dominus_Finland_Browser.bat`

---

## ROLE
You are a Principal Low-Latency Trading Infrastructure Architect, Cloud Network Engineer (BGP / Subsea Fiber / Cloudflare Anycast / AWS & GCP Backbone), and Prediction-Market Execution Quant. You specialize in designing sub-50ms crypto and Polymarket CLOB execution systems in Europe under strict venue geo-compliance constraints.

## OBJECTIVE
Polymarket's Central Limit Order Book (`https://clob.polymarket.com` and `wss://ws-subscriptions-clob.polymarket.com/ws/market`) runs on **AWS `eu-west-2` (London, UK)** behind **Cloudflare**, **yet UK IP addresses are geoblocked ("close-only" — blocked from opening new positions)**. Several nearby Western European jurisdictions also enforce full or frontend-tier restrictions that evolve over time.

Assuming an eligible, compliant operator who wants **zero ToS-violating proxies/VPNs/IP spoofing**, deliver a **rigorous, quantitative, end-to-end infrastructure & service-topology blueprint** answering:
1. **Best Cloud Region & Provider (`min ms` + `0%` block risk):** Which exact European cloud regions and providers (AWS, GCP, Azure, Hetzner, Vultr/Choopa, Equinix/Latitude.sh, OVH) are **100% unrestricted for Polymarket CLOB `POST /order`** right now while delivering the **minimum physical round-trip time (RTT) to AWS `eu-west-2` (London)** AND fast ingestion from upstream crypto feeds?
2. **Single-VM vs. Split-Service Topology:** Should we keep all services colocated on **one VM** in the closest unblocked region, OR **split services across VMs/regions** (e.g., read-only market-data feeds in one location vs. order signing/execution in an unblocked region, OR separating the Hot Execution Plane from Cold WFO/Analytics/Browser Planes)? Prove mathematically (using fiber propagation + triangle inequality + IPC overhead) which architecture achieves the lowest `signal -> fill` latency and lowest operational risk.
3. **Cloudflare / ASN /Geoblock Failure Prevention:** How do Polymarket's geoblock layers (`GET /api/geoblock`, Web UI vs. CLOB REST `POST /order`, Cloudflare WAF / datacenter ASN scoring, rate limits) actually work in 2026, and how do we architect **proactive regulatory failover** so a country status change or ASN block never traps live positions?
4. **Closing Our Measured `+206 ms` In-Host Latency Gap (`254.4 ms` -> `< 25 ms`):** Why is our live `POST /order` taking `254.4 ms` p50 (`561.9 ms` p90) when warm RTT on our current Finland VM is `48.4 ms`, and what exact socket/TLS/HTTP/kernel fixes + region migration get total trigger-to-ack under **`20–30 ms`**?

---

## VERIFIED PRODUCTION BASELINE (`Dominus` on `kraken-finland`)
Treat these measured production numbers as hard ground truth:

- **Current Host:** `kraken-finland` (Linux VM in Finland, e.g., GCP `europe-north1` / Helsinki-Hamina region, `2 vCPU / 7.9 GB RAM`, ~`3.3 GB` RAM used).
- **Current Workload Topology (11+ `systemd` units on the same 2-vCPU VM):**
  - **Hot Path:**
    - `polymarket-recorder.service` (`BTC`), `polymarket-recorder-eth.service` (`ETH`), `polymarket-recorder-sol.service` (`SOL`) running `polymarket_terminal_recorder.py` -> writes 25ms snapshots to `/dev/shm/pm_fast_tick_{ASSET}.json` + fires abstract Unix domain socket `@polymarket_shock_notify` (`~0.02 ms` IPC).
    - `polymarket-live-harvester.service` running `polymarket_live_harvester.py` + `polymarket_live_executor.py` -> pre-warmed EIP-712 order ladder (`sign_ms` median = **`0.23 ms`**, `qualify_ms` median = **`0.35 ms`**).
  - **Shadow & Cold/Batch Workloads sharing the same VM:**
    - `polymarket-alpha124-shadow.service`, `polymarket-exp316-shadow.service`, `polymarket-trader.service`.
    - Periodic timers: `telemetry-compactor`, `paa-hourly-opt`, `paa-6h-eval`, `paa-director`, `paa-supervisor`, plus Purged WFO runs (`honest_purged_wfo_optimizer.py` scanning `288 MB` JSONL) and an SSH SOCKS5 tunnel (`Dominus_Finland_Browser.bat` on `:1088`) used from Windows for `polymarket.com` Builder/settings UI.
- **External Endpoints on the Critical Path:**
  1. **Polymarket CLOB REST:** `https://clob.polymarket.com` (`POST /order`, `POST /orders`, `DELETE /order`, `GET /time`) — Origin: **AWS `eu-west-2` (London)** behind **Cloudflare**.
  2. **Polymarket CLOB Market & User WebSockets:** `wss://ws-subscriptions-clob.polymarket.com/ws/market` & `/ws/user` — Origin: **AWS `eu-west-2` (London)**.
  3. **Polymarket RTDS / Chainlink Data Streams:** `60s` TWAP & real-time crypto/metals oracle streams (`*-usd-twap-60s-streams`, settlement anchor for `5m`/`15m`/`4h` markets; `0 ms` crypto taker matching speed bump since Feb 2026).
  4. **Binance Unbatched Real-Time Streams:** Spot `wss://stream.binance.com:443/ws/<sym>@trade` (1h settlement oracle) + USD-M Futures `wss://fstream.binance.com:443/ws/<sym>@trade` (`-148 ms` faster lead flow than `@aggTrade`) — Origin: **AWS `ap-northeast-1` (Tokyo)** via AWS Global Accelerator / CloudFront edges.
  5. **Coinbase Spot Feed:** `wss://ws-feed.exchange.coinbase.com` (`BTC-USD`, `ETH-USD`, `SOL-USD` — instantaneous USD proxy calibrated to Chainlink `BTC/USD`) — Origin: **AWS `us-east-1` (N. Virginia)**.
  6. **Deribit Public WS (`deribit_svi_surface.py`):** `wss://www.deribit.com/ws/api/v2` — Origin: **Equinix LD4 (Slough / London, UK)**.
  7. **Gamma / Data API & Polygon Mainnet RPC (`chain_id=137`):** Discovery (`gamma-api.polymarket.com`), redemptions, USDC/CTF approvals, Polymarket Relayer.
- **Measured Hot-Path Latency Breakdown on `kraken-finland` (`n = 36` live CLOB orders):**
  - Local IPC (`@polymarket_shock_notify` + `/dev/shm`): **`0.02 ms`**
  - Strategy qualification (`qualify_ms` median): **`0.35 ms`**
  - EIP-712 signing (`sign_ms` median, pre-warmed): **`0.23 ms`**
  - Baseline `GET https://clob.polymarket.com/time`: `cold = 115.3 ms`, **`warm keep-alive = 48.4 ms`**
  - **Actual live `clob_http_post_ms` (`POST /order`):** **`p50 = 254.4 ms`, `p90 = 561.9 ms`, `min = 228.8 ms`** (`total_trigger_to_ack_ms p50 = 258.4 ms`)!

---

## COMPLIANCE & GUARDRAILS (STRICT)
- **Do NOT propose ToS-violating geoblock circumvention** (no residential proxies, rotating SOCKS proxies, spoofed headers, or VPN obfuscation to mask restricted jurisdictions). Aside from legal/compliance violations, proxy hops inject `30–150 ms` tail jitter, break TLS keep-alive session pinning, and cause catastrophic mid-position disconnects.
- Restrict all recommendations to **legitimate cloud infrastructure placement in Polymarket-permitted jurisdictions**, clean datacenter ASNs, and standard network/OS/HTTP engineering.

---

## DEEP RESEARCH QUESTIONS TO ANSWER

### 1. 2026 Polymarket Geoblock, API-vs-Frontend Tiering & Cloud ASN Audit
1. Document Polymarket's exact multi-layer geo-enforcement architecture as of **late 2026**:
   - What does `GET https://polymarket.com/api/geoblock` check and return?
   - What is the exact operational difference between **Full Block**, **CLOB Close-Only** (blocks opening new positions via `POST /order`, permits closing), and **Frontend-Only / UI Restriction** (blocks `polymarket.com` web UI while `clob.polymarket.com` API behaves differently—or vice versa)?
   - Build an **evidence-backed European Country & Cloud Region Matrix** (citing official Polymarket Geographic Restrictions docs + 2025–2026 developer reports, flagging confidence and date for every row):
     - **UK (`eu-west-2` London)** — confirm Close-Only / blocked status.
     - **Ireland (`eu-west-1` Dublin)** — exact current status on Web UI vs. `POST /order` CLOB API.
     - **Netherlands (`europe-west4` GCP / `eu-west` Amsterdam)** — exact current status on Web UI vs. `POST /order` CLOB API.
     - **Germany (`eu-central-1` Frankfurt)**, **France (`eu-west-3` Paris)**, **Belgium (`europe-west1` St. Ghislain)**, **Switzerland (`eu-central-2` / `europe-west6` Zurich)** — confirm which are restricted/close-only.
     - **Nordics & Rest of Europe:** **Sweden (`eu-north-1` Stockholm)**, **Denmark (Copenhagen)**, **Norway (Oslo)**, **Finland (`europe-north1` Hamina — our current working baseline)**, **Spain (`eu-south-2` Aragon / Madrid)**, **Italy (`eu-south-1` Milan)**, **Poland (`europe-central2` Warsaw)**, **Portugal / Austria / Czechia**.
2. **Datacenter IP / ASN & Cloudflare WAF Behavior:**
   - Does `clob.polymarket.com` (Cloudflare Enterprise WAF) block, rate-limit more aggressively, or inject extra latency/challenges on specific cloud ASNs (e.g., AWS EC2 vs. GCP Compute Engine vs. Hetzner vs. Vultr vs. OVH vs. DigitalOcean)?
   - Are there documented cases where `GET /api/geoblock` returns `blocked: false` on a cloud IP, yet `POST /order` rejects due to ASN classification or regional sub-rules?

### 2. Multi-Source Network Physics & Optimal Region Selection (`min ms`)
For every **unrestricted (`POST /order` permitted)** candidate European region, quantify the **end-to-end network propagation budget**:
1. **RTT & One-Way Latency to Polymarket CLOB (`AWS eu-west-2` London via Cloudflare):**
   - Trace how Cloudflare Anycast handles `clob.polymarket.com` and `ws-subscriptions-clob.polymarket.com`: Does traffic enter the local regional Cloudflare PoP (e.g., DUB, AMS, ARN, MAD, HEL) and ride Cloudflare's private/peered fiber into AWS `eu-west-2` London, or does WS terminate directly on AWS ALB/NLB in `eu-west-2`? Verify via DNS/CNAME/ASN structure!
   - Provide realistic **expected warm RTT (`ms`)** from each candidate cloud region to `eu-west-2` London (e.g., Dublin `~10–12 ms`, Amsterdam `~6–9 ms`, Stockholm `~22–25 ms`, Madrid `~22–26 ms`, Milan `~20–24 ms`, Finland `~44–48 ms`).
2. **Joint Upstream Feed Latency (The Total Reaction Equation):**
   - On directional sleeves (`SLEEVE_1_CORE_302` 1h & `SLEEVE_1_SUBHOURLY_15M`), what matters is **NOT** RTT to London alone, but **relative arrival time vs. competing Polymarket market makers in Europe**:
     $$\Delta t_{\text{fill}} = T_{\text{feed} \to \text{VM}} + T_{\text{compute+sign}} + T_{\text{VM} \to \text{London CLOB}}$$
   - Compare $T_{\text{feed} \to \text{VM}}$ across candidate regions for:
     - **Binance (`ap-northeast-1` Tokyo -> Europe via AWS Global Accelerator / CloudFront):** Do Stockholm/Frankfurt/Amsterdam receive Tokyo packets earlier or later than London/Dublin (via Arctic/Eurasian terrestrial vs. submarine routes)?
     - **Coinbase (`us-east-1` Virginia -> Europe via transatlantic cables):** Transatlantic cables land in Cornwall (UK), Cork/Dublin (IE), Eemshaven/Zandvoort (NL), Esbjerg (DK), Bilbao (ES). Quantify the one-way ms difference to Dublin vs. Amsterdam vs. Stockholm vs. Madrid vs. Finland!
     - **Deribit (`Equinix LD4` Slough/London)** & **Polymarket L2 WS (`eu-west-2` London)** & **Chainlink RTDS**.
   - **AWS vs. GCP vs. Bare-Metal/VPS Backbone:** Since Polymarket CLOB (`eu-west-2`), Binance (`ap-northeast-1`), and Coinbase (`us-east-1`) are **ALL hosted on AWS**, does hosting our VM inside **AWS** (e.g., AWS `eu-west-1` Dublin or AWS `eu-north-1` Stockholm or AWS `eu-south-2` Spain) give a measurable AWS private-backbone / Global Accelerator routing advantage over GCP (`europe-north1` / `europe-west4`) or Hetzner?

### 3. Architecture Decision: Single-VM vs. Split Services Across Regions/Hosts
Evaluate **four concrete architectures** with hard millisecond budgets, failure-mode analysis, and monthly cost:

- **Architecture A — Single Optimized VM in Closest Unblocked Region (Hot + Cold isolated via CPU pinning):**
  - Everything runs on one `4 vCPU` compute-optimized VM in the best unblocked region $U$, using `/dev/shm` + Unix socket (`0.02 ms`).
- **Architecture B — Cross-Region Split Hot Path ("London Antenna + Unblocked Signer/Executor"):**
  - *Hypothesis to test (and prove or disprove!):* Since UK geoblock restricts `POST /order` ("close-only") rather than unauthenticated public WebSockets, what happens if a read-only feed VM in **AWS `eu-west-2` London** ingests Polymarket L2 WS + Deribit + Binance/Coinbase, computes signals, and streams triggers over persistent WireGuard/TCP to an execution VM in **Unblocked Region $U$**, which signs and sends `POST /order` back to London?
  - **Test against the Fiber Triangle Inequality:**
    - For a Polymarket L2 / Deribit event in London ($L$): Compare `L -> Ingest(L) [~0.8ms] -> Exec(U) [d ms] -> CLOB(L) [d ms]` (`= 2d + 0.8 ms`) vs. Single-VM in $U$: `CLOB(L) -> VM(U) [d ms] -> /dev/shm [0.02ms] -> CLOB(L) [d ms]` (`= 2d + 0.02 ms`).
    - For an external Coinbase/Binance shock: Compare `Feed -> Ingest(L) -> Exec(U) -> CLOB(L)` (`T_{ext->L} + 2d`) vs. Single-VM in $U$: `Feed -> VM(U) -> CLOB(L)` (`T_{ext->U} + d`). Is there *any* real-world BGP routing anomaly where $T_{\text{ext}\to L} + d < T_{\text{ext}\to U}$, or is Cross-Region Hot-Path Splitting **mathematically strictly slower (or tied) while adding network jitter and split-brain risk**?
    - What about the reverse split: **Unauthenticated REST/WS Market Discovery or Maker Cancel vs. New-Order Poster**? (In "close-only" regions, are cancels `DELETE /order` also unrestricted or restricted, and would splitting cancels from entries ever make sense—or create dangerous race conditions on `reservation_records` and nonce/inventory tracking in `polymarket_live_executor.py`?)
- **Architecture C — Hot Plane VM (Unblocked Low-ms Region $U$) + Separate Cold/Control/Browser VM (Cheap VM, e.g. Finland or Hetzner):**
  - **VM 1 (Hot Execution Appliance in best AWS/GCP unblocked region):** Runs *only* consolidated single-process market-data recorder (`BTC` + `ETH` + `SOL`) + `polymarket-live-harvester` (`polymarket_live_executor.py`). Zero batch jobs, zero WFO, zero browser proxy traffic (protecting IP reputation, rate-limit budget, and p99 CPU latency).
  - **VM 2 (Cold Research, PAA Supervisor & Browser Tunnel):** Runs `honest_purged_wfo_optimizer.py`, `telemetry-compactor`, `alpha124` research shadows, LLM/audit timers, and `Dominus_Finland_Browser.bat` SOCKS5 browser tunnel (NOTE: must verify the browser region also allows `polymarket.com` Web UI if frontend-only blocks differ from API blocks!).
- **Architecture D — Active-Standby Multi-Region Geo-Resilience:**
  - Primary Hot VM in Region $U_1$ + pre-scripted/warm failover in Region $U_2$ (different European country) in case a national regulator adds $U_1$ to Polymarket's close-only list.

### 4. Diagnosing & Eliminating the `+206 ms` In-Host `POST /order` Gap (`254.4 ms` vs `48.4 ms` RTT)
Moving from Finland (`48.4 ms` RTT) to a `10–22 ms` region saves `26–38 ms`, **but fixing why `POST /order` takes `254.4 ms` p50 (`561.9 ms` p90) saves `~200+ ms`!** Inspect `polymarket_live_executor.py` (or `py-clob-client` / `httpx` / `requests` behavior against Cloudflare + `clob.polymarket.com`) and explain:
1. Why `GET /time` warm keep-alive is `48.4 ms` while live `POST /order` is `254.4 ms` (`~5.2x` warm RTT!):
   - Fresh TCP + TLS 1.3 handshakes (`2–3 RTTs` = `+100–150 ms`) due to per-thread `requests.Session` / `httpx.AsyncClient` pool misses or Cloudflare closing idle connections before our keep-alive warmer fires?
   - Linux `net.ipv4.tcp_slow_start_after_idle = 1` (default) collapsing `cwnd` between sparse trades?
   - Hidden synchronous pre-flight REST lookups (`tick_size`, `neg_risk`, `fee_rate_bps`) or DNS resolution on the order thread?
   - Cloudflare WAF body inspection + AWS `eu-west-2` CLOB database/matching engine internal processing time (`T_engine`)? What is the true physical floor of `POST /order` ack time from inside Europe (`e.g., T_RTT + T_Cloudflare + T_CLOB_engine = ? ms`)?
2. Exact socket, TLS, HTTP/1.1 vs HTTP/2, connection-warmer, and Linux `sysctl` configuration (`TCP_NODELAY`, `tcp_slow_start_after_idle=0`, `SO_KEEPALIVE`, CPU affinity, `uvloop`, single-process recorder consolidation) to hit the physical floor.

### 5. Strategy-Specific Millisecond ROI (Where Geo-Location Pays Off)
Quantify in **expected $/day and fill-quality improvement** how moving from `258 ms` (Finland, unoptimized POST) -> `~55 ms` (Finland, fixed POST) -> `~18–30 ms` (Optimal Unblocked EU Region + fixed POST) impacts our actual Dominus sleeves:
- `SLEEVE_1_CORE_302` (`1h` BTC/ETH directional `< $0.75`) & `SLEEVE_1_SUBHOURLY_15M` (`15m` Chainlink `60s`-TWAP Hybrid Maker/Taker)
- Wrong-side Emergency Exit / Salvage before `T - 45s` `LIQUIDITY_CRISIS` (`DELETE /order` cancel speed + `FAK`/`FOK` salvage fill before MMs pull bids)
- `Phase 3A` `50ms` adverse-selection `postOnly` Maker cancel shield (`compute_smart_maker_bid` + cancel-on-spot-reversal)
- Multi-leg riskless arbitrage boxes (`D1_SAME_ORACLE_DOMINANCE_BOX`, `CM_B3_PYTH_BARRIER_BOX`, `NR0_ZERO_FEE_SLATE_ARB`) where leg-1-to-leg-2 skew risk depends directly on `POST /orders` batch RTT.

---

## REQUIRED DELIVERABLES

1. **Executive Verdict:** The single recommended target cloud provider, region, instance family, and service topology (Architecture A, B, C, or D), with expected warm RTT (`ms`), expected live `POST /order` p50/p90 (`ms`), monthly `$` cost, and compliance status.
2. **2026 European Cloud Region Geoblock & Latency Ranking Table:** Columns: `Rank | Country | Cloud Provider & Region Code | Web UI Status | CLOB POST /order Status | Est. RTT to London CLOB (ms) | Est. One-Way from Coinbase US-East / Binance Tokyo (ms) | Regulatory Stability Risk | Sources & Date`.
3. **Mathematical Proof on Split-Service vs. Single-VM Topology:** Clear latency equations + diagram showing exactly what belongs on the **Hot VM** vs. **Cold/Browser VM** (and why cross-region hot-path splitting helps or hurts).
4. **Ready-to-Run Multi-Region Empirical Probe Script (`benchmark_polymarket_region.py`):** A self-contained, safe Python benchmark script we can run on 3–4 candidate VMs (e.g., AWS Dublin, GCP/AWS Amsterdam, AWS Stockholm, current Finland) that measures:
   - `GET https://polymarket.com/api/geoblock` exact JSON payload
   - DNS resolution & Cloudflare PoP (`cf-ray` header airport code!) for `clob.polymarket.com` and `ws-subscriptions-clob.polymarket.com`
   - Cold vs. Warm HTTP/1.1 & HTTP/2 `GET /time` RTT (`n = 200`, p50/p90/p99)
   - Optional authenticated **safe canary order test** (places 1 tiny `$0.01`-priced `postOnly=True` GTC order far away from touch that can never fill, measures `POST /order` ms, verifies `200 OK` non-blocked status, and immediately measures `DELETE /order` cancel ms!)
   - Simultaneous WebSocket tick-arrival timestamp comparison (`Polymarket WS`, `Binance Futures @trade`, `Coinbase BTC-USD`) synchronized via `chrony`/NTP offset check.
5. **Host Tuning & Failover Runbook:** Exact Linux `/etc/sysctl.d/99-dominus-lowlatency.conf`, `systemd` `CPUAffinity` layout, automated 5-minute `/api/geoblock` canary alert, and zero-downtime migration checklist from `kraken-finland`.
