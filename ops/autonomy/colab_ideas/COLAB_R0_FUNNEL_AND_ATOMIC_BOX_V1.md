# Glass-Box Idea Card — `COLAB_R0_FUNNEL_AND_ATOMIC_BOX_V1`: Structural R0 Unfilled-Funnel Decomposition & Disjoint-NO Atomic Box-Cap Time-Machine

**Generated UTC:** `2026-12-14 19:24 UTC`  
**Source Notebook:** `colab/10_r0_unfilled_funnel_and_atomic_box_time_machine.ipynb`  
**Regime:** `R0_ATOMIC` | **Artifact Type:** `PARAMETRIC_LOOKUP_TABLE`  
**Target Dominus File:** `src/polymarket_research/r0_shadow_tournament_models.py`  
**Gate Verdict:** **`PRUNE_GHOST_R0_AND_KEEP_0985_CAP`**

## 1. Plain-English Mechanism & Economic Edge
Separates genuinely recoverable R0 near-miss tracks (R0_16/R0_44/R0_39/R0_05 BOX_COST_EXCEEDED & TAPE_ABOVE_LIMIT) from zero-volume ghost-book deadlocks (R0_26/R0_24), and tests POL-29 simultaneous disjoint-NO box caps across 0.985..0.997.

**Why the Edge Exists (Structural / Behavioral Mechanism):**  
Mutually exclusive multi-bracket outcomes satisfy P(A) + P(B) <= 1 => NO_A + NO_B >= $1.00 deterministic floor ($2.00 if neither hits).

## 2. Exact Deterministic Rule / Formula (Zero Black Box)
```text
1. Prune ghost/0-signal shadow R0 tracks: ['R0_24_ESPORTS_BO3_BO5_MATCH_VS_HANDICAP_DOMINANCE', 'R0_25_ESPORTS_INPLAY_POSTMAP1_EXACT_EQUIVALENCE_BOX', 'R0_34_SOCCER_DOUBLE_CHANCE_AND_CLEAN_SHEET_BOX']
2. Require causal <=1800s dual-leg print freshness + Protocol V2 fee + 40bps/leg pad <= box_cost_cap ({"0.985": {"events_with_fills": 0, "n_atomic_fills": 0, "total_10usd_pnl": 0.0, "avg_guaranteed_edge_bps": 0.0}, "0.990": {"events_with_fills": 0, "n_atomic_fills": 0, "total_10usd_pnl": 0.0, "avg_guaranteed_edge_bps": 0.0}, "0.994": {"events_with_fills": 0, "n_atomic_fills": 0, "total_10usd_pnl": 0.0, "avg_guaranteed_edge_bps": 0.0}, "0.997": {"events_with_fills": 0, "n_atomic_fills": 0, "total_10usd_pnl": 0.0, "avg_guaranteed_edge_bps": 0.0}}).
```

## 3. UMA Dispute, Atomicity (`POL-29`) & Failure-Mode Audit
Strictly POL-29 atomic 2-leg simultaneous verification (zero unbacked single-leg resting risk); grace-protects PCL-174 S4A & R0_28..30.

## 4. `CPCV(6, 2)` & `POL-27` Statistical Proof

| Metric | Value | Gate Requirement |
| :--- | :---: | :---: |
| Trades / Clusters | `0` / `0` (`0W/0L`) | `>= 15` (R0) / `>= 20` (Bucket 2) |
| Avg CLV | `+0.0 bps` | `>= +100.0 bps` (`POL-27`) |
| `1.5x`-Stressed PnL / PF | `$+0.00` / `PF=0.00` | `> $0.00` / `PF >= 1.35` |
| Cluster `CI95_lo` / `LBO` | `None` / `$+0.00` | Both `> $0.00` |
| `CPCV(6,2)` OOS Splits / `PBO` | `0/1` / `PBO=1.000` | `PBO <= 0.20` |
| Deflated Sharpe (`n_trials=126`) | `DSR=0.000` | Honest trial tracking |
| Glass-Box Firewall | `True` | Zero ML weights / pure stdlib |

