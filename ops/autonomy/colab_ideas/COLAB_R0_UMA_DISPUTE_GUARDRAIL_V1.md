# Glass-Box Idea Card — `COLAB_R0_UMA_DISPUTE_GUARDRAIL_V1`: Deterministic UMA Dispute Red-Flag Veto & Safe Post-Clinch Expansion Rules

**Generated UTC:** `2026-12-13 03:06 UTC`  
**Source Notebook:** `colab/02_uma_dispute_and_queue_forensics.ipynb`  
**Regime:** `R0_POST_CLINCH` | **Artifact Type:** `GUARDRAIL_VETO_RULE`  
**Target Dominus File:** `src/polymarket_research/polymarket_live_harvester.py`  
**Gate Verdict:** **`PROPOSAL_PENDING_REPLAY`**

## 1. Plain-English Mechanism & Economic Edge
Forensic comparison of 127 real UMA disputed markets against 12,000 cleanly resolved markets isolates specific phrasing/source hazards so BOND1/BOND2/MKR_LOCK1/T4I avoid dispute traps while expanding safely into 0%-dispute official-clock markets.

**Why the Edge Exists (Structural / Behavioral Mechanism):**  
A single UMA dispute lockup (-$50.58 KMIA) erases hundreds of 0.3%-1.5% post-clinch bond wins. Filtering ambiguous wording deterministically preserves Bucket-1 99.4% WR while unlocking higher turnover.

## 2. Exact Deterministic Rule / Formula (Zero Black Box)
```text
1. Review top_red_flag_phrases in uma_dispute_veto_rules.json and promote verified ambiguous-wording regexes to BOND1/T4I pre-entry veto.
2. Require explicit official URL or deterministic numeric oracle for any >5% NAV post-clinch lock.
3. Keep D-001 KMIA and D-006 ASOS $ sensor rules unchanged.
```

## 3. UMA Dispute, Atomicity (`POL-29`) & Failure-Mode Audit
Static phrase vetoes have zero black-box drift; verify false-positive rate on clean BOND1 winners using backtest_r0_r1_offline_replay.py before enabling.

