# Dominus v7 Cross-Platform & On-Chain Arbitrage Capability and ROI Benchmark Report

**Generated Against Observed Benchmark Output (`v7.0_cross_venue_roi_benchmark`)**  
**R3 Policy Note (Active):** VM infrastructure cost is **excluded (`0.0 bps/hr`)** from all active profitability, accounting, and opportunity hurdle calculations. Historical VM hurdle figures below (`$24.67/mo` / `$0.8223/day` / `$0.034264/hr`) are **SUPERSEDED by R3** and retained solely as historical pre-R3 benchmark telemetry.  
**Capital-Tier Thresholds:** `$49.12` (Historical Seed), `$150.00` (M3.2 Milestone), **`$263.86` (Current Live SCALE Tier — `0` KMIA locks per `#7`)**, `$525.00+` (Multi-Leg Unlock)

---

## 1. Capital-Tier Economics Summary (`D-007` 15% Concentration Cap Enforced)

| Capital Tier (NAV) | D-007 15% Max Cluster Clip | Infra Hurdle (`bps/hr`) | Viable Mechanisms | Primary Binding Bottleneck |
| :--- | :--- | :--- | :--- | :--- |
| **`$49.12` (Historical Seed)** | `$7.37` | `6.9756 bps/hr` | `9 / 12` | Relayer V2 single-venue velocity dominates; Derive `$1.05` gas (`-1,279.57 bps`), Limitless taker-taker (`-1.78 bps`), and `<$500` sequential `>=3`-leg NegRisk quarantine (`D-007`). |
| **`$150.00` (M3.2 Milestone)** | `$22.50` | `2.2843 bps/hr` | `10 / 12` | `STX Ontario` (`3.97 bps/hr`) crosses above `2.28 bps/hr` hurdle; Limitless flips marginally net-positive (`+2.78 bps`); Derive remains negative (`-321.55 bps`). |
| **`$263.86` (Current Live SCALE)** | `$39.58` | `1.2986 bps/hr` | `10 / 12` | **`CA-ON` Track A threshold (`>$253`) cleared:** BOTH `ForecastEx` (`1.62 bps/hr`) and `STX Ontario` (`3.97 bps/hr`) clear the `1.2986 bps/hr` VM hurdle; Derive (`-120.17 bps`) and sequential `>=3`-leg NegRisk remain gated until `$500+`. |
| **`$525.00` (Multi-Venue Scale)** | `$78.75` | `0.6526 bps/hr` | `12 / 12` | `D-007` admits 4-leg `NegRiskAdapter.convertPositions` (`+143.00 bps`, `28,600 bps/hr`); Derive flips positive (`+11.79 bps`); ForecastEx (`1.62 bps/hr`) clears infra hurdle by `2.48x`. |

---

## 2. Mechanism Ranking Across Venues (`RODC bps/hr` & Executable Net `bps`)

All metrics include venue taker fees, FX ask-vs-settle floor drag (`CAD` `0.725 -> 0.710`), on-chain/Relayer gas, and Double-Zero `takerDelayMs` / in-play legging bleed:

| Mechanism ID | Venues | Tier `$49.12` Net (`bps`) | Tier `$525` Net (`bps`) | Effective Lockup | RODC (`bps/hr`) | CA-ON Legal Mode |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| `POLY_NEGRISK_CONVERT_4LEG` | `polymarket_onchain_negrisk` | `D-007 BLOCKED` (`+143.00` edge) | **`+143.00 bps`** | `0.005h` (`~18s`) | **`28,600.00`** | `POLY_EXISTING_WALLET_PROPOSAL` (`>= $500` NAV unless atomic/inventory) |
| `POLY_CTF_SPLIT_OVERROUND` | `polymarket_onchain` | **`+135.00 bps`** | **`+135.00 bps`** | `0.005h` (`~18s`) | **`27,000.00`** | `POLY_EXISTING_WALLET_PROPOSAL` (`splitPosition $1 pUSD` gasless Relayer) |
| `POLY_CTF_MERGE_BOX_C1_D1` | `polymarket_onchain` | **`+117.00 bps`** | **`+117.00 bps`** | `0.005h` (`~18s`) | **`23,400.00`** | `POLY_EXISTING_WALLET_PROPOSAL` (`mergePositions -> $1 pUSD`) |
| `POLY_MAKER_LEAD_LAG_SHADED_PAIR` | `polymarket + kalshi/betfair/limitless(oracle)` | **`+104.00 bps`** | **`+104.00 bps`** | `0.005h` (`~18s`) | **`20,800.00`** | `POLY_EXISTING_WALLET_PROPOSAL` (`0%` postOnly + toxic-pull shade) |
| `XV_POLY_VS_SX_BET_SPORTS` | `polymarket<->sx_bet` | `+147.29 bps` | `+149.69 bps` | `3.500h` | `42.08 – 42.77` | `FI_PUBLIC_DATA_TRADING_RESTRICTED` (Stage G Shadow; `VOID != 50_50`, `ONE_SET`) |
| `XV_POLY_VS_BETFAIR_SPORTS_COMM5` | `polymarket<->betfair` | `+91.00 bps` | `+91.00 bps` | `3.000h` | `30.33` | `TRACK_B_CORP_5K` (`5%` net-win comm; sharp devigged lead-lag reference now) |
| `XV_POLY_VS_KALSHI_BRTI_MACRO` | `polymarket<->kalshi` | `+51.72 bps` | `+51.72 bps` | `2.000h` | `25.86` | `PUBLIC_ORACLE_ONLY` (CFTC US-only; `>= 50 bps` BRTI-vs-Chainlink Gate 2) |
| `XV_POLY_VS_PREDICT_FUN_SHADOW` | `polymarket<->predict_fun` | `+58.60 bps` | `+81.74 bps` | `4.000h` | `14.65 – 20.43` | `FI_PUBLIC_DATA_TRADING_RESTRICTED` (Terms CA-ON bar; `TESTNET_SANDBOX` clean) |
| `XV_POLY_VS_STX_ONTARIO_SPORTS` | `polymarket<->stx_ontario` | `+15.88 bps` | `+15.88 bps` | `4.000h` | `3.97` *(or `55.72` CAD-native)* | `CA_ON_LEGAL_TRACK_A` (AGCO/iGO legal; `207 bps` FX drag if converted to USD) |
| `XV_POLY_VS_LIMITLESS_SHADOW` | `polymarket<->limitless` | **`-1.78 bps`** | `+4.00 bps` | `1.500h` | `-1.19 – 2.67` | `FI_PUBLIC_DATA_TRADING_RESTRICTED` (`takerDelayMs` up to `3000ms`; maker-only viable) |
| `XV_POLY_VS_FORECASTEX_IBKR_MACRO` | `polymarket<->forecastex` | `+77.93 bps` | `+77.93 bps` | `48.000h` | `1.62` | `CA_ON_LEGAL_TRACK_A` (`CIRO`; `$0.01` fee cap + `+3.38% APY` coupon) |
| `XV_POLY_VS_DERIVE_OPTIONS_GAS_TEST` | `polymarket<->derive_xyz` | **`-1,279.57 bps`** | `+11.79 bps` | `24.000h` | `-53.32 – 0.49` | `FI_PUBLIC_DATA_TRADING_RESTRICTED` (`$1.05` fixed gas unviable `< $150` clip) |

---

## 3. Double-Zero, Oracle & Adapter Hardening Summary

1. **Resolution Parity Guards (`verify_sports_cross_venue_rule_parity` + `CrossVenueRuleVerifier`):**
   - **Kalshi Crypto Basis:** `cf_brti_60s` requires `>= 0.50%` (`50 bps`) strike dominance corridor against Chainlink/Binance feeds before Gate 2 admission.
   - **Betfair / TradFi Sports:** Vetoes Soccer `90m+stoppage` (`THREE_WAY_90M`) vs `Advance`/`TWO_WAY`, NBA/NHL `OT` vs `60m Regulation`, Tennis `ONE_BALL` vs `ONE_SET` vs `FULL_MATCH`, MLB `ACTION` vs `LISTED_PITCHER`, and `50_50` vs `VOID` cancel clauses.
2. **Exact Net-Win Exchange Commission Pricing:**
   - Betfair / Smarkets / Matchbook charge commission `c` on **net winning profit** (`q_eff = 1 / (1 + (O - 1)*(1 - c)) = p / (1 - c*(1 - p))`, NOT `p*(1+c)`).
3. **v7 Bug Fixes & Stage G `#7` Forensics Remediations (`cross_venue_connectors.py`, `cross_venue_riskless_shadow.py`, `cross_venue_l2_and_baskets.py`):**
   - Fixed `LiveCrossVenueShadowCollector` passive maker limit conversion to divide `leg_b_entry_cost_usd` by `shares_leg_b * fx_b_mkr` (preventing broken `CAD` maker limits) and passed live `obs_tt_sh` instead of hardcoded `0.0`.
   - Fixed `Level2ExecutionSimulator.evaluate_basket` `basis_haircut` currency conversion (`sim.gross_cost_usd * f_a * frac`), added opt-in `supports_instant_merge` `0.005h` lockup support, added **elastic L2 taker-clip downsizing** (`elastic_l2_sizing=True`) to eliminate `$25` oversizing unwinds into thin `predict_fun`/`limitless` books (`17,197` `#7` rejections), and separated `REJECTED_PASSIVE_NO_TRADE_THROUGH` from true `REJECTED_INSUFFICIENT_L2_DEPTH`.
   - Capped WS freshness TTLs (`PredictFunConnector` `90s -> 30s`, `LimitlessConnector` `60s -> 30s`, `PolymarketConnector` `45s -> 30s`) strictly below `max_quote_age_ms = 45_000` (eliminating `818` `REJECTED_STALE_QUOTE` drops in `#7`), increased Polymarket targeted slug hints (`28 -> 60`), and ranked external markets with live L2 books ahead of empty books in `hydrate_slice`.
   - Quarantined **all** `limitless` taker-taker entries under `GATE_LIMITLESS_TAKER_DELAY_MAKER_ONLY` (eliminating `-$8,639.06` post-delay / `36.24%` unwind bleed from `#7`) while supporting bidirectional `0ms` speedbump `XV_PASSIVE_MAKER_ANCHOR` (external maker on Polymarket FOK OR wide Polymarket maker on non-Limitless anchors).
   - Handled `ProbableMarketsConnector` keyless Cloudflare/WAF HTTP `403` via clean `900s` `WAF_BLOCKED` cooldown instead of bogus `AUTH_FAILED_PERMANENT`.
4. **Actionable Recommendation by Bankroll:**
   - **`$49` – `$150` Historical / Seed:** Zero paid infra, consolidate Polygon `pUSD`, deploy free read-only `Kalshi`/`Betfair`/`Limitless`/`Derive` lead-lag fair-value shading on `0%` Polymarket maker pairs, and cycle `splitPosition` / `mergePositions` via Relayer V2 (`$0.00` POL gas, `~18s` finality, honoring `CTF_ADAPTER_V2` collateral parity).
   - **`$263.86` Current Live SCALE Tier (`>$253`, `$236.14` to `$500`):** Infra hurdle is now `1.30 bps/hr` (`+31.17 bps/day`). Activate `CA-ON` **Track A** (`IBKR Canada / ForecastEx` `READ_ONLY` Gateway + CAD-settled `STX Ontario` `0%` maker) alongside Stage G `168h`/evidence-certified cross-venue boxes and Polymarket atomic loops, while keeping sequential `>=3`-leg NegRisk baskets gated below `$500` (`D-007`).
   - **`$500+` Multi-Leg Unlock:** Unlock `D-007`-admitted `>=3`-leg `NegRiskAdapter.convertPositions` (`is_closed_convert_safe` only) and `>= $150` clip Derive options dominance (`$1.05` gas `< 50 bps`).
5. **`#7` Stage G SQLite `1,575.8 MiB` Storage Diagnosis & Offline Compaction Protocol:**
   - **Root Cause Verified (`cross_venue_telemetry_and_watchdog.py`):** `prune_expired_telemetry()` deletes rows older than `15d` and clears `l2_json = '{}'` after `48h`, which frees SQLite B-tree pages onto the internal freelist **without shrinking `shadow_telemetry.sqlite3` on disk**.
   - **Safe Remediation (`D-010` Compliant):** `compact_database_offline(min_freelist_mb=128.0)` already implements offline `PRAGMA temp_store=FILE; VACUUM;` outside the live loop (`kraken-finland` `MemorySwapMax=0B` prohibits in-daemon `VACUUM`). Run `compact_database_offline()` during a controlled maintenance pause when freelist bloat reaches `>= 128 MiB`, and consider tightening `l2_json_retention_sec` from `48h` (`172_800s`) to `12h–24h` in `cross_venue_telemetry_and_watchdog.py` via its file owner.
