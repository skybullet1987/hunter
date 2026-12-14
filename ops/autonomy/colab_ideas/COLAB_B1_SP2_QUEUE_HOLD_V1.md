# Glass-Box Idea Card — `COLAB_B1_SP2_QUEUE_HOLD_V1`: SP2 Foul-Boosted NBA Endgame Ceiling & 2-Tick FIFO Hysteresis Queue-Hold

**Generated UTC:** `2026-12-14 18:13 UTC`  
**Source Notebook:** `colab/07_sp2_endgame_physics_and_bucket1_fill_unlock.ipynb`  
**Regime:** `R0_POST_CLINCH` | **Artifact Type:** `PARAMETRIC_LOOKUP_TABLE`  
**Target Dominus File:** `src/polymarket_research/riskless_protocol_v2_expansion.py`  
**Gate Verdict:** **`PROPOSAL_PENDING_REPLAY`**

## 1. Plain-English Mechanism & Economic Edge
Eliminates 10s cancel/re-entry FIFO queue loss on SP2 (226 non-wall 1-2 tick outbid releases) while enforcing a foul-regime-boosted (1.45x) Q4 <= 180s win-probability floor.

**Why the Edge Exists (Structural / Behavioral Mechanism):**  
SP2 has 18W/0L (100% WR) and +1.06c 30s markout, but loses 73.1% of quotes to 1-2 tick outbid churn at $0.960-$0.991. Holding resting bids instead of canceling/reposting preserves FIFO priority when 1-tick jumpers pull or get swept.

## 2. Exact Deterministic Rule / Formula (Zero Black Box)
```text
# Pure-stdlib SP2 Hysteresis Queue-Hold Rule (<= 9 constants):
1. Compute p_win = stern_nba_endgame_win_prob(lead_pts, sec_left, foul_variance_boost=1.45)
2. Require p_win >= 0.994 (0 holdout breaches). Initial postOnly bid <= min(0.997, p_win - 0.004).
3. HYSTERESIS QUEUE HOLD: If outbid by 1-2 ticks ($0.001-$0.002) while best_bid <= p_win - 0.002
   and book is NOT CONGESTED_0999_WALL, KEEP resting bid alive (do NOT cancel every 10s; retain FIFO rank #1 behind transient scalper).
```

## 3. UMA Dispute, Atomicity (`POL-29`) & Failure-Mode Audit
Official NBA box-score resolution (0% UMA dispute rate in NB04 taxonomy). Strictly capped at <= 3% NAV ($12 clip) under shared R1 daily breaker; D-001 & Scenario Wall caps remain untouched.

