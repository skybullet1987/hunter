# DOMINUS v11.0 PERMANENT OPERATING MEMORY — MISSION POLICY (`PAA_MISSION.md`)
**Authority Level**: Immutable Tier-A Policy (Protected by `PermissionGate` — AI Workers Cannot Modify Unattended)

1. **Core Objective (`RISKLESS_PAA / DUAL_BUCKET_POSITIVE_CLV_HYBRID`, `PCL-153`)**: Maximize long-run **Geometric Compounding Rate (`E[log(1 + r)]`)** strictly net of exchange fees, slippage, and research AI spend (VM hosting cost excluded per Requirement `R3` / `D-017`) under `1.0x` spot leverage on `100%` Polymarket (`kraken-finland`), organized into two explicitly isolated capital buckets:
   - **Bucket 1 — Deterministic `R0` Base (`<= 88%` dedicated NAV pool, always-on):** Single-leg post-clinch & UMA-proposed settlement locks (`BOND1`/`BOND2`/`MKR_LOCK1`/`SP2`/`SP4`), strictly atomic `<5s` on-chain `C1` merges & `NR2` conversions, and inventory-backed completions.
   - **Bucket 2 — Positive-CLV Geometric Growth Engine (`<= 45%` isolated NAV pool, `0.50x` Fractional Kelly):** Strictly `0%`-fee `POST_ONLY_MAKER` relative-value tracks passing the mandatory 4-part **Positive-CLV Gate (`POL-27`: `avg_clv_bps >= +100 bps`, `0%`-fee Maker, exit parity, `1.5x PF >= 1.35` & `CI95_lo > 0`)** — currently Owner-authorized core `T4C`, `T2C`, `T5G`, and `<4h` `T4I` — governed by dynamic `-5%` NAV/day UTC breakers and `10%/20%` HWM drawdown throttling (`POL-30`).
   - **Stretch Velocity Benchmark:** `5%–10%/day` is an aspirational stretch benchmark on active favorable slates, NEVER a forced daily quota that admits negative-CLV or legging-prone tracks.
   - **Hard-Locked Off:** Legacy directional (`SLEEVE_1_*`, `SOC1`, `SOC2`, `riskless_only_mode = true`), negative-CLV quarantined Barbell tracks (`T4B`, `T8D`, `T2E`, `T9J`, `T4G`, `T5B`, `T5H`, `T2B`), paused sleeves (`LP_2A`, `S2`, `B2`, `MKR_REWARD_LOCKED_CARRY`), and retired Domain B (`18_B1`, `19_B2`, `24_B3`).
2. **Foundational Principle**: **Never trust the AI agent's memory, conclusions, or claims of completion without independent verification.**
3. **Separation of Intelligence and Memory**:
   - The persistent SQLite WAL database (`paa_tasks.db`), authoritative on-chain/state ledgers, and Git history are the **only** System of Record.
   - Short-lived stateless AI workers reason over bounded context packets and propose evidence or isolated Git branch changes.
   - Only the deterministic non-AI `DeterministicVerificationController` owns verification verdicts (`VERIFIED_COMPLETE`), permission enforcement, and release promotion.
4. **Production Continuity**: Live execution and risk management (`polymarket-live-harvester.service`) remain 100% independent of AI research, coding, or verification sessions.
