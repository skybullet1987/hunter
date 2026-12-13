# Glass-Box Idea Card — `COLAB_R0_CROSS_EVENT_GRAPH_V1`: Cross-Event Logical Implication & Standalone-vs-NegRisk Parity Templates

**Generated UTC:** `2026-12-13 03:19 UTC`  
**Source Notebook:** `colab/01_r0_semantic_graph_and_milp.ipynb`  
**Regime:** `R0_ATOMIC` | **Artifact Type:** `R0_STRUCTURAL_PROOF`  
**Target Dominus File:** `src/polymarket_research/market_proposition_graph.py`  
**Gate Verdict:** **`PROPOSAL_PENDING_REPLAY`**

## 1. Plain-English Mechanism & Economic Edge
Semantic embedding + LLM symbolic audit over 967 liquid markets discovered 2,264 cross-event candidates and 32 LP-verified logical relations (top recurring families: {'box_office_range': 10, 'price_threshold_at_specific_time': 7, 'price_threshold_candle_close': 4, 'touch_anytime_vs_close_at_cutoff': 2, 'opening_weekend_box_office_range': 2, 'regime_change_before_date': 1, 'touch_anytime_high_price': 1, 'touch-anytime-low-price': 1}).

**Why the Edge Exists (Structural / Behavioral Mechanism):**  
Polymarket fragments liquidity across separate event slugs (e.g., standalone binaries vs. NegRisk slates and cumulative deadline ladders). Deterministic cross-event edges verified by UniversalArbVerifier capture pure R0 mispricings without directional risk.

## 2. Exact Deterministic Rule / Formula (Zero Black Box)
```text
1. Add deterministic regex/AST matchers for top verified families in market_proposition_graph.py.
2. Verify identical oracle, cutoff timezone, and void rules (reject any RULE_TRAP_DIVERGENCE).
3. Execute ONLY strictly atomic (C1/NR2/inventory-backed) or POL-29 compliant legs with net_cost <= 0.985.
```

## 3. UMA Dispute, Atomicity (`POL-29`) & Failure-Mode Audit
Strictly exclude D-001 KMIA, disputed markets, unnamed NegRisk placeholders, TOUCH-vs-CLOSE mismatches, and non-atomic sequential 2-leg legging (POL-29).

