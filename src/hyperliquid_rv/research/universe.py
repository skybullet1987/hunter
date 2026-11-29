"""Dynamic causal universe screening, asset taxonomy, pair & multi-leg basket discovery."""

from __future__ import annotations

from contextlib import closing
from dataclasses import dataclass
from itertools import combinations
import json
import math
from pathlib import Path
import sqlite3
import time
from typing import Any, Mapping, Optional, Sequence

from src.hyperliquid_rv.exchange.specs import AssetSpec, ExchangeSpecsRegistry, MIN_NOTIONAL_USD
from src.hyperliquid_rv.research.stats import (
    adf_test,
    align_pit_panel,
    engle_granger_pair_bidirectional,
    johansen_test,
    ou_half_life,
    solve_linear_system,
)


@dataclass(frozen=True, slots=True)
class PairCandidate:
    pair_id: str
    legs: tuple[str, ...]
    weights: tuple[float, ...]
    score: float
    coint_p: float
    half_life_bars: float
    adv_min_usd: float
    funding_carry_bps_hr: float
    eligible: bool
    category: str = "pair"
    relationship_type: str = "cross_asset"
    exclusion_reasons: tuple[str, ...] = ()
    spread_bps: float = 0.0
    oi_min_usd: float = 0.0
    history_bars: int = 0


@dataclass(frozen=True, slots=True)
class AssetTaxonomy:
    coin: str
    sector: str
    ecosystem: str
    cap_tier: str
    leader_role: str
    narrative: str


@dataclass(frozen=True, slots=True)
class ScreenedAsset:
    coin: str
    eligible: bool
    adv_usd: float
    oi_usd: float
    spread_bps: float
    book_depth_usd: float
    history_bars: int
    gap_ratio: float
    funding_rate_mean_bps_hr: float
    has_causal_l2: bool
    has_causal_ctx: bool
    exclusion_reasons: tuple[str, ...]
    spec: Optional[AssetSpec] = None
    taxonomy: Optional[AssetTaxonomy] = None


_STATIC_TAXONOMY: dict[str, tuple[str, str, str, str, str]] = {
    # coin: (sector, ecosystem, cap_tier, leader_role, narrative)
    "BTC": ("l1_major", "bitcoin", "large_cap", "leader", "digital_gold_benchmark"),
    "ETH": ("l1_major", "ethereum", "large_cap", "leader", "smart_contract_benchmark"),
    "SOL": ("l1_major", "solana", "large_cap", "leader", "high_throughput_monolithic_l1"),
    "HYPE": ("perp_infra", "hyperliquid", "large_cap", "leader", "onchain_clob_l1"),
    "XRP": ("payments", "xrp_ledger", "large_cap", "leader", "cross_border_payments"),
    "ADA": ("l1_alt", "cardano", "large_cap", "laggard", "utxo_pos_l1"),
    "AVAX": ("l1_alt", "avalanche", "mid_cap", "laggard", "subnet_evm_l1"),
    "SUI": ("l1_alt", "sui", "mid_cap", "laggard", "move_object_l1"),
    "NEAR": ("l1_alt", "near", "mid_cap", "laggard", "sharded_ai_l1"),
    "LTC": ("payments", "litecoin", "mid_cap", "laggard", "legacy_pow_payments"),
    "MON": ("l1_alt", "monad", "mid_cap", "laggard", "parallel_evm_l1"),
    "INIT": ("l1_alt", "initia", "small_cap", "laggard", "interwoven_rollup_l1"),
    "XPL": ("l1_alt", "plasma", "small_cap", "laggard", "stablecoin_l1"),
    "ARB": ("l2_rollup", "ethereum", "mid_cap", "laggard", "optimistic_rollup_l2"),
    "STRK": ("l2_rollup", "ethereum", "mid_cap", "laggard", "zk_rollup_l2"),
    "MATIC": ("l2_rollup", "ethereum", "mid_cap", "laggard", "evm_sidechain_l2"),
    "AAVE": ("defi", "ethereum", "mid_cap", "leader", "bluechip_lending"),
    "UNI": ("defi", "ethereum", "mid_cap", "leader", "dex_amm"),
    "CRV": ("defi", "ethereum", "small_cap", "laggard", "stableswap_amm"),
    "ENA": ("defi", "ethereum", "mid_cap", "laggard", "synthetic_dollar_basis"),
    "SKY": ("defi", "ethereum", "small_cap", "laggard", "cdp_stablecoin"),
    "JUP": ("defi", "solana", "mid_cap", "leader", "solana_dex_aggregator"),
    "LINK": ("defi", "multi_chain", "large_cap", "leader", "oracle_middleware"),
    "ZRO": ("defi", "multi_chain", "mid_cap", "laggard", "omnichain_messaging"),
    "INJ": ("defi", "cosmos", "mid_cap", "laggard", "orderbook_defi_l1"),
    "ASTER": ("perp_infra", "multi_chain", "mid_cap", "laggard", "perp_dex"),
    "LIT": ("perp_infra", "ethereum", "small_cap", "laggard", "zk_perp_dex"),
    "DOGE": ("meme", "dogecoin", "large_cap", "leader", "og_pow_meme"),
    "kPEPE": ("meme", "ethereum", "large_cap", "laggard", "eth_beta_meme"),
    "PUMP": ("meme", "solana", "mid_cap", "laggard", "meme_launchpad"),
    "FARTCOIN": ("meme", "solana", "mid_cap", "laggard", "solana_ai_meme"),
    "TRUMP": ("meme", "solana", "mid_cap", "laggard", "polifi_meme"),
    "ZEC": ("privacy", "zcash", "mid_cap", "leader", "zk_privacy_pow"),
    "XMR": ("privacy", "monero", "mid_cap", "leader", "ring_sig_privacy"),
    "WLD": ("ai_compute", "ethereum", "mid_cap", "laggard", "proof_of_personhood_ai"),
    "VVV": ("ai_compute", "base", "small_cap", "laggard", "decentralized_inference"),
    "PAXG": ("rwa_commodity", "ethereum", "mid_cap", "leader", "tokenized_gold"),
}


def classify_asset_metadata(
    coins: Sequence[str],
    *,
    adv_by_coin: Optional[Mapping[str, float]] = None,
) -> dict[str, AssetTaxonomy]:
    out: dict[str, AssetTaxonomy] = {}
    for coin in coins:
        key = str(coin)
        sector, ecosystem, cap_tier, leader_role, narrative = _STATIC_TAXONOMY.get(
            key,
            ("other", "standalone", "small_cap", "laggard", "unclassified"),
        )
        if adv_by_coin is not None and key in adv_by_coin:
            adv = float(adv_by_coin[key])
            if math.isfinite(adv) and adv > 0.0:
                if adv >= 100_000_000.0:
                    cap_tier = "large_cap"
                elif adv >= 10_000_000.0:
                    cap_tier = "mid_cap"
                else:
                    cap_tier = "small_cap"
        out[key] = AssetTaxonomy(
            coin=key,
            sector=sector,
            ecosystem=ecosystem,
            cap_tier=cap_tier,
            leader_role=leader_role,
            narrative=narrative,
        )
    return out


def classify_pair_relationship(
    leg_a: str,
    leg_b: str,
    taxonomy: Mapping[str, AssetTaxonomy],
) -> str:
    ta = taxonomy.get(leg_a)
    tb = taxonomy.get(leg_b)
    if ta is None or tb is None:
        return "cross_asset"
    if ta.sector == tb.sector or ta.ecosystem == tb.ecosystem:
        if ta.leader_role != tb.leader_role:
            return "leader_laggard"
        return "same_sector"
    if ta.leader_role != tb.leader_role:
        return "leader_laggard"
    if ta.cap_tier != tb.cap_tier:
        return "large_vs_small"
    return "cross_asset"


def load_specs_from_pit_store(store: Any) -> dict[str, AssetSpec]:
    db_path = getattr(store, "db_path", None)
    if db_path is None:
        return {}
    specs: dict[str, AssetSpec] = {}
    ro_uri = f"{Path(db_path).resolve().as_uri()}?mode=ro"
    with closing(sqlite3.connect(ro_uri, uri=True, timeout=10.0)) as conn:
        conn.row_factory = sqlite3.Row
        tables = {
            r[0]
            for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
        }
        if "asset_specs" not in tables:
            return {}
        for row in conn.execute("SELECT coin, spec_json FROM asset_specs").fetchall():
            raw = json.loads(row["spec_json"])
            specs[str(row["coin"])] = AssetSpec(
                coin=str(raw["coin"]),
                asset_id=int(raw["asset_id"]),
                market_type=raw["market_type"],
                dex=str(raw.get("dex", "")),
                sz_decimals=int(raw["sz_decimals"]),
                max_leverage=int(raw["max_leverage"]),
                only_isolated=bool(raw["only_isolated"]),
                is_delisted=bool(raw["is_delisted"]),
                margin_table_id=int(raw["margin_table_id"]),
                min_notional=float(raw.get("min_notional", MIN_NOTIONAL_USD)),
                margin_mode=str(raw.get("margin_mode", "cross")),
                base_token=str(raw.get("base_token", "")),
                quote_token=str(raw.get("quote_token", "USDC")),
                spot_pair_index=raw.get("spot_pair_index"),
                funding_multiplier=float(raw.get("funding_multiplier", 1.0)),
                funding_interest_rate=raw.get("funding_interest_rate"),
                funding_clamp=raw.get("funding_clamp"),
                deployer_fee_scale=float(raw.get("deployer_fee_scale", 1.0)),
                streaming_oi_cap_usd=raw.get("streaming_oi_cap_usd"),
            )
    return specs


def _resolve_specs_map(
    specs: Optional[Any],
    store: Optional[Any],
) -> tuple[dict[str, AssetSpec], bool]:
    if isinstance(specs, ExchangeSpecsRegistry):
        merged: dict[str, AssetSpec] = {}
        merged.update(specs.spots)
        merged.update(specs.hip3_perps)
        merged.update(specs.perps)
        return merged, True
    if isinstance(specs, Mapping):
        return {str(k): v for k, v in specs.items()}, True
    if store is not None:
        loaded = load_specs_from_pit_store(store)
        if loaded:
            return loaded, True
    return {}, False


def _resolve_store_max_ts_ms(store_obj: Any, interval: str) -> int:
    db_path = getattr(store_obj, "db_path", None)
    if db_path is not None:
        try:
            ro_uri = f"{Path(db_path).resolve().as_uri()}?mode=ro"
            with closing(sqlite3.connect(ro_uri, uri=True, timeout=10.0)) as conn:
                row = conn.execute(
                    "SELECT MAX(CASE WHEN bar_close_ts_ms >= receipt_ts_ms THEN bar_close_ts_ms ELSE receipt_ts_ms END) "
                    "FROM candles WHERE interval = ?",
                    (interval,),
                ).fetchone()
                if row is not None and row[0] is not None:
                    return int(row[0])
                row_any = conn.execute(
                    "SELECT MAX(CASE WHEN bar_close_ts_ms >= receipt_ts_ms THEN bar_close_ts_ms ELSE receipt_ts_ms END) "
                    "FROM candles"
                ).fetchone()
                if row_any is not None and row_any[0] is not None:
                    return int(row_any[0])
        except sqlite3.Error:
            pass
    return int(time.time() * 1000)


def _resolve_store_coins_at(store_obj: Any, interval: str, effective_as_of: int) -> list[str]:
    db_path = getattr(store_obj, "db_path", None)
    if db_path is not None:
        try:
            ro_uri = f"{Path(db_path).resolve().as_uri()}?mode=ro"
            with closing(sqlite3.connect(ro_uri, uri=True, timeout=10.0)) as conn:
                rows = conn.execute(
                    "SELECT DISTINCT coin FROM candles "
                    "WHERE interval = ? AND bar_close_ts_ms <= ? AND receipt_ts_ms <= ? "
                    "ORDER BY coin ASC",
                    (interval, int(effective_as_of), int(effective_as_of)),
                ).fetchall()
                return [str(r[0]) for r in rows]
        except sqlite3.Error:
            pass
    if hasattr(store_obj, "summary_stats"):
        summary = store_obj.summary_stats()
        return list(summary.get("candle_coins", []))
    return []


def _resolve_inputs_with_cutoff(
    store_or_panel: Optional[Any],
    specs: Optional[Any],
    *,
    panel: Optional[Mapping[str, Sequence[Any]]],
    coins: Optional[Sequence[str]],
    interval: str,
    as_of_ts_ms: Optional[int],
    lookback_bars: int,
) -> tuple[dict[str, list[Any]], Optional[Any], dict[str, AssetSpec], bool, Optional[int]]:
    store_obj: Optional[Any] = None
    panel_obj: Optional[Mapping[str, Sequence[Any]]] = panel

    if store_or_panel is not None:
        if isinstance(store_or_panel, Mapping):
            if panel_obj is None:
                panel_obj = store_or_panel
        elif hasattr(store_or_panel, "query_bars"):
            store_obj = store_or_panel
        else:
            raise ValueError(f"Unsupported source object: {type(store_or_panel).__name__}")

    effective_as_of: Optional[int] = int(as_of_ts_ms) if as_of_ts_ms is not None else None
    if effective_as_of is None and store_obj is not None:
        effective_as_of = _resolve_store_max_ts_ms(store_obj, interval)

    if panel_obj is None and store_obj is not None:
        assert effective_as_of is not None
        target_coins = (
            list(coins)
            if coins is not None
            else _resolve_store_coins_at(store_obj, interval, effective_as_of)
        )
        if not target_coins:
            panel_obj = {}
        else:
            if hasattr(store_obj, "get_panel"):
                panel_obj = store_obj.get_panel(target_coins, interval, effective_as_of, lookback_bars)
            else:
                raw_bars = store_obj.query_bars(target_coins, interval, as_of_ts_ms=effective_as_of)
                panel_obj = {c: raw_bars[c][-lookback_bars:] for c in target_coins}

    resolved_panel: dict[str, list[Any]] = {}
    if panel_obj is not None:
        selected_coins = list(coins) if coins is not None else sorted(panel_obj.keys())
        for coin in selected_coins:
            bars = list(panel_obj.get(coin) or [])
            if effective_as_of is not None:
                bars = [
                    b
                    for b in bars
                    if int(getattr(b, "ts_ms", 0)) <= effective_as_of
                    and int(getattr(b, "event_ts_ms", getattr(b, "ts_ms", 0))) <= effective_as_of
                    and int(getattr(b, "receipt_ts_ms", getattr(b, "event_ts_ms", getattr(b, "ts_ms", 0)))) <= effective_as_of
                ]
            bars.sort(key=lambda b: int(getattr(b, "ts_ms", 0)))
            resolved_panel[str(coin)] = bars

    specs_map, has_specs = _resolve_specs_map(specs, store_obj)
    return resolved_panel, store_obj, specs_map, has_specs, effective_as_of


def _resolve_inputs(
    store_or_panel: Optional[Any],
    specs: Optional[Any],
    *,
    panel: Optional[Mapping[str, Sequence[Any]]],
    coins: Optional[Sequence[str]],
    interval: str,
    as_of_ts_ms: Optional[int],
    lookback_bars: int,
) -> tuple[dict[str, list[Any]], Optional[Any], dict[str, AssetSpec], bool]:
    resolved_panel, store_obj, specs_map, has_specs, _ = _resolve_inputs_with_cutoff(
        store_or_panel,
        specs,
        panel=panel,
        coins=coins,
        interval=interval,
        as_of_ts_ms=as_of_ts_ms,
        lookback_bars=lookback_bars,
    )
    return resolved_panel, store_obj, specs_map, has_specs


def _map_asset_ctxs(
    asset_ctxs: Optional[Sequence[Mapping[str, Any]]],
    specs_map: Mapping[str, AssetSpec],
) -> dict[str, Mapping[str, Any]]:
    if not asset_ctxs:
        return {}
    by_coin: dict[str, Mapping[str, Any]] = {}
    for ctx in asset_ctxs:
        if isinstance(ctx, Mapping) and ctx.get("coin"):
            by_coin[str(ctx["coin"])] = ctx
    for coin, spec in specs_map.items():
        if coin not in by_coin and spec.market_type == "perp" and 0 <= spec.asset_id < len(asset_ctxs):
            ctx = asset_ctxs[spec.asset_id]
            if isinstance(ctx, Mapping) and (not ctx.get("coin") or str(ctx.get("coin")) == coin):
                by_coin[coin] = ctx
    return by_coin


def _median_dt_ms(bars: Sequence[Any]) -> float:
    if len(bars) < 2:
        return 3_600_000.0
    dts = [
        int(bars[i].ts_ms) - int(bars[i - 1].ts_ms)
        for i in range(1, len(bars))
        if int(bars[i].ts_ms) > int(bars[i - 1].ts_ms)
    ]
    if not dts:
        return 3_600_000.0
    dts.sort()
    return float(dts[len(dts) // 2])


def evaluate_universe(
    store: Optional[Any] = None,
    specs: Optional[Any] = None,
    *,
    panel: Optional[Mapping[str, Sequence[Any]]] = None,
    asset_ctxs: Optional[Sequence[Mapping[str, Any]]] = None,
    coins: Optional[Sequence[str]] = None,
    interval: str = "1h",
    as_of_ts_ms: Optional[int] = None,
    lookback_bars: int = 300,
    min_adv_usd: float = 100_000.0,
    min_oi_usd: float = 25_000.0,
    max_spread_bps: float = 50.0,
    min_book_depth_usd: float = 1_000.0,
    min_history_bars: int = 60,
    max_gap_ratio: float = 0.05,
    include_isolated: bool = False,
    include_hip3: bool = False,
    include_spot: bool = False,
) -> list[ScreenedAsset]:
    resolved_panel, store_obj, specs_map, has_specs, effective_as_of = _resolve_inputs_with_cutoff(
        store,
        specs,
        panel=panel,
        coins=coins,
        interval=interval,
        as_of_ts_ms=as_of_ts_ms,
        lookback_bars=lookback_bars,
    )
    if not resolved_panel:
        return []

    ctx_by_coin = _map_asset_ctxs(asset_ctxs, specs_map)
    prelim_adv: dict[str, float] = {}
    results: list[ScreenedAsset] = []

    for coin in sorted(resolved_panel.keys()):
        bars = resolved_panel[coin]
        spec = specs_map.get(coin)
        reasons: list[str] = []

        if has_specs:
            if spec is None:
                reasons.append("missing_spec")
            else:
                if spec.is_delisted:
                    reasons.append("delisted")
                if spec.only_isolated and not include_isolated:
                    reasons.append("only_isolated")
                if spec.market_type == "hip3_perp" and not include_hip3:
                    reasons.append("hip3_excluded")
                if spec.market_type == "spot" and not include_spot:
                    reasons.append("spot_excluded")

        n_bars = len(bars)
        if n_bars < min_history_bars:
            reasons.append("insufficient_history")

        median_dt = _median_dt_ms(bars)
        gap_count = 0
        if n_bars >= 2:
            for i in range(1, n_bars):
                dt = int(bars[i].ts_ms) - int(bars[i - 1].ts_ms)
                if dt > 1.5 * median_dt:
                    gap_count += 1
        gap_ratio = gap_count / max(1, n_bars - 1)
        if n_bars >= 2 and gap_ratio > max_gap_ratio:
            reasons.append("excessive_gaps")

        bars_per_day = max(1.0, 86_400_000.0 / max(1.0, median_dt))
        n_24h = min(n_bars, max(1, int(round(bars_per_day))))
        recent_24h = bars[-n_24h:] if n_bars > 0 else []

        recent_valid = n_bars > 0
        vlm_24h = 0.0
        for b in recent_24h:
            c_px = float(b.close)
            v_val = float(b.volume)
            if not math.isfinite(c_px) or c_px <= 0.0 or not math.isfinite(v_val) or v_val < 0.0:
                recent_valid = False
                break
            vlm_24h += c_px * v_val

        if not recent_valid:
            reasons.append("invalid_bar_data")
            panel_adv_usd = 0.0
        elif vlm_24h <= 0.0:
            reasons.append("zero_volume")
            panel_adv_usd = 0.0
        else:
            adv_24h = vlm_24h * (bars_per_day / len(recent_24h))
            n_7d = min(n_bars, max(1, int(round(7.0 * bars_per_day))))
            recent_7d = bars[-n_7d:]
            valid_7d = all(
                math.isfinite(float(b.close)) and float(b.close) > 0.0 and math.isfinite(float(b.volume)) and float(b.volume) >= 0.0
                for b in recent_7d
            )
            if valid_7d and n_bars >= 2 * n_24h:
                vlm_7d = math.fsum(float(b.close) * float(b.volume) for b in recent_7d) * (bars_per_day / len(recent_7d))
                panel_adv_usd = min(adv_24h, vlm_7d)
            else:
                panel_adv_usd = adv_24h

        ctx = ctx_by_coin.get(coin)
        has_causal_ctx = False
        if ctx is not None:
            has_causal_ctx = True
            try:
                ctx_adv = float(ctx.get("dayNtlVlm") or 0.0)
            except (TypeError, ValueError):
                ctx_adv = 0.0
            adv_usd = ctx_adv if math.isfinite(ctx_adv) else 0.0
            if recent_valid and panel_adv_usd < 0.25 * min_adv_usd:
                reasons.append("low_panel_adv")
        else:
            adv_usd = panel_adv_usd

        if not math.isfinite(adv_usd) or adv_usd < min_adv_usd:
            reasons.append("low_adv")

        # Conditional causal L2 & OI checks
        spread_bps = 0.0
        book_depth_usd = 0.0
        has_causal_l2 = False
        oi_usd = 0.0

        if n_bars > 0:
            last_b = bars[-1]
            bid = float(last_b.best_bid)
            ask = float(last_b.best_ask)
            b_dep = float(last_b.bid_depth_usd)
            a_dep = float(last_b.ask_depth_usd)

            if (
                math.isfinite(b_dep)
                and math.isfinite(a_dep)
                and b_dep <= 0.0
                and a_dep <= 0.0
                and store_obj is not None
                and hasattr(store_obj, "get_latest_l2_snapshot")
            ):
                l2_cutoff = (
                    effective_as_of
                    if effective_as_of is not None
                    else _resolve_store_max_ts_ms(store_obj, interval)
                )
                snap = store_obj.get_latest_l2_snapshot(coin, as_of_ts_ms=l2_cutoff)
                if snap is not None:
                    bid = float(snap["best_bid"])
                    ask = float(snap["best_ask"])
                    b_dep = float(snap["bid_depth_usd"])
                    a_dep = float(snap["ask_depth_usd"])

            if not math.isfinite(bid) or not math.isfinite(ask) or bid <= 0.0 or ask <= 0.0:
                reasons.append("invalid_quote")
            elif bid > ask:
                has_causal_l2 = True
                reasons.append("crossed_book")

            if not math.isfinite(b_dep) or not math.isfinite(a_dep) or b_dep < 0.0 or a_dep < 0.0:
                has_causal_l2 = True
                reasons.append("invalid_l2_depth")
            elif (
                math.isfinite(bid)
                and math.isfinite(ask)
                and bid > 0.0
                and ask > 0.0
                and bid <= ask
                and (b_dep > 0.0 or a_dep > 0.0)
            ):
                has_causal_l2 = True
                if bid == ask:
                    reasons.append("crossed_book")
                else:
                    mid = 0.5 * (bid + ask)
                    spread_bps = ((ask - bid) / mid) * 10_000.0 if mid > 0.0 else 0.0
                    book_depth_usd = min(b_dep, a_dep)
                    if spread_bps > max_spread_bps:
                        reasons.append("wide_spread")
                    if book_depth_usd < min_book_depth_usd:
                        reasons.append("thin_book")

            bar_oi = float(getattr(last_b, "open_interest", 0.0))
            raw_mark_px = float(getattr(last_b, "mark_px", last_b.close))
            mark_px = raw_mark_px if (math.isfinite(raw_mark_px) and raw_mark_px > 0.0) else float(last_b.close)
            if not math.isfinite(bar_oi) or bar_oi < 0.0:
                has_causal_ctx = True
                reasons.append("invalid_oi")
            elif bar_oi > 0.0:
                has_causal_ctx = True
                if math.isfinite(mark_px) and mark_px > 0.0:
                    oi_usd = bar_oi * mark_px
                else:
                    reasons.append("invalid_oi")

        if ctx is not None:
            try:
                ctx_oi = float(ctx.get("openInterest") or 0.0)
                ctx_mark = float(ctx.get("markPx") or (bars[-1].close if bars else 1.0))
                if not math.isfinite(ctx_oi) or ctx_oi < 0.0 or not math.isfinite(ctx_mark) or ctx_mark < 0.0:
                    reasons.append("invalid_oi")
                else:
                    oi_usd = max(oi_usd, ctx_oi * ctx_mark) if oi_usd > 0 else ctx_oi * ctx_mark
            except (TypeError, ValueError):
                reasons.append("invalid_oi")

        if has_causal_ctx and oi_usd < min_oi_usd:
            reasons.append("low_oi")

        fr_vals = [
            float(b.funding_rate)
            for b in recent_24h
            if math.isfinite(float(getattr(b, "funding_rate", 0.0)))
        ]
        fr_mean_bps_hr = (math.fsum(fr_vals) / len(fr_vals) * 10_000.0) if fr_vals else 0.0

        prelim_adv[coin] = adv_usd
        results.append(
            ScreenedAsset(
                coin=coin,
                eligible=(len(reasons) == 0),
                adv_usd=adv_usd,
                oi_usd=oi_usd,
                spread_bps=spread_bps,
                book_depth_usd=book_depth_usd,
                history_bars=n_bars,
                gap_ratio=gap_ratio,
                funding_rate_mean_bps_hr=fr_mean_bps_hr,
                has_causal_l2=has_causal_l2,
                has_causal_ctx=has_causal_ctx,
                exclusion_reasons=tuple(dict.fromkeys(reasons)),
                spec=spec,
                taxonomy=None,
            )
        )

    tax_map = classify_asset_metadata(list(prelim_adv.keys()), adv_by_coin=prelim_adv)
    final = [
        ScreenedAsset(
            coin=item.coin,
            eligible=item.eligible,
            adv_usd=item.adv_usd,
            oi_usd=item.oi_usd,
            spread_bps=item.spread_bps,
            book_depth_usd=item.book_depth_usd,
            history_bars=item.history_bars,
            gap_ratio=item.gap_ratio,
            funding_rate_mean_bps_hr=item.funding_rate_mean_bps_hr,
            has_causal_l2=item.has_causal_l2,
            has_causal_ctx=item.has_causal_ctx,
            exclusion_reasons=item.exclusion_reasons,
            spec=item.spec,
            taxonomy=tax_map.get(item.coin),
        )
        for item in results
    ]
    final.sort(key=lambda a: (0 if a.eligible else 1, -float(a.adv_usd), a.coin))
    return final


def screen_universe(
    store: Optional[Any] = None,
    specs: Optional[Any] = None,
    *,
    panel: Optional[Mapping[str, Sequence[Any]]] = None,
    asset_ctxs: Optional[Sequence[Mapping[str, Any]]] = None,
    coins: Optional[Sequence[str]] = None,
    interval: str = "1h",
    as_of_ts_ms: Optional[int] = None,
    lookback_bars: int = 300,
    min_adv_usd: float = 100_000.0,
    min_oi_usd: float = 25_000.0,
    max_spread_bps: float = 50.0,
    min_book_depth_usd: float = 1_000.0,
    min_history_bars: int = 60,
    max_gap_ratio: float = 0.05,
    include_isolated: bool = False,
    include_hip3: bool = False,
    include_spot: bool = False,
    include_ineligible: bool = False,
) -> list[ScreenedAsset]:
    evaluated = evaluate_universe(
        store,
        specs,
        panel=panel,
        asset_ctxs=asset_ctxs,
        coins=coins,
        interval=interval,
        as_of_ts_ms=as_of_ts_ms,
        lookback_bars=lookback_bars,
        min_adv_usd=min_adv_usd,
        min_oi_usd=min_oi_usd,
        max_spread_bps=max_spread_bps,
        min_book_depth_usd=min_book_depth_usd,
        min_history_bars=min_history_bars,
        max_gap_ratio=max_gap_ratio,
        include_isolated=include_isolated,
        include_hip3=include_hip3,
        include_spot=include_spot,
    )
    if include_ineligible:
        return evaluated
    return [a for a in evaluated if a.eligible]


def rank_candidates(candidates: Sequence[PairCandidate]) -> list[PairCandidate]:
    return sorted(
        candidates,
        key=lambda c: (
            0 if c.eligible else 1,
            -float(c.score),
            float(c.coint_p),
            -float(c.adv_min_usd),
            str(c.pair_id),
        ),
    )


def _score_candidate(
    *,
    eligible: bool,
    coint_p: float,
    half_life_bars: float,
    spread_series: Sequence[float],
    adv_min_usd: float,
    spread_bps_sum: float,
    round_trip_fee_bps: float,
    relationship_type: str,
) -> float:
    p_clamped = max(0.0, min(1.0, float(coint_p))) if math.isfinite(coint_p) else 1.0
    s_coint = max(0.0, 1.0 - min(1.0, p_clamped / 0.15))
    if p_clamped < 0.05:
        s_coint = min(1.0, s_coint + 0.08 * (1.0 - p_clamped / 0.05))

    if math.isfinite(half_life_bars) and 0.5 <= half_life_bars <= 240.0:
        log_dist = math.log(max(1.0, half_life_bars) / 16.0) / 1.35
        s_hl = math.exp(-0.5 * log_dist * log_dist)
    else:
        s_hl = 0.0

    if len(spread_series) >= 2:
        mu_s = math.fsum(spread_series) / len(spread_series)
        sd_s = math.sqrt(math.fsum((v - mu_s) ** 2 for v in spread_series) / (len(spread_series) - 1))
        expected_capture_bps = 1.5 * sd_s * 10_000.0
    else:
        expected_capture_bps = 0.0
    cost_floor = round_trip_fee_bps + spread_bps_sum
    s_edge = min(1.0, max(0.0, (expected_capture_bps - cost_floor) / 25.0))

    if math.isfinite(adv_min_usd) and adv_min_usd > 0.0:
        s_liq = min(1.0, max(0.0, math.log10(max(1.0, adv_min_usd) / 100_000.0) / 3.0))
    else:
        s_liq = 0.0

    if eligible:
        rel_bonus = 0.02 if relationship_type in ("same_sector", "leader_laggard") else 0.0
        return 0.40 * s_coint + 0.25 * s_hl + 0.20 * s_edge + 0.15 * s_liq + rel_bonus
    return -1.0 + 0.10 * s_coint + 0.10 * s_liq


def validate_basket_legs(legs: Sequence[str], *, min_legs: int = 3) -> tuple[bool, tuple[str, ...]]:
    reasons: list[str] = []
    if len(legs) < min_legs:
        reasons.append("too_few_legs")
    if len(set(legs)) != len(legs):
        reasons.append("duplicate_legs")
    return (len(reasons) == 0), tuple(reasons)


def build_basket_candidate(
    legs: Sequence[str],
    *,
    panel: Optional[Mapping[str, Sequence[Any]]] = None,
    screened_map: Optional[Mapping[str, ScreenedAsset]] = None,
    specs: Optional[Any] = None,
    asset_ctxs: Optional[Sequence[Mapping[str, Any]]] = None,
    as_of_ts_ms: Optional[int] = None,
    min_history_bars: int = 60,
    max_coint_p: float = 0.15,
    max_half_life_bars: float = 240.0,
    round_trip_fee_bps: float = 6.0,
) -> PairCandidate:
    legs_tup = tuple(str(x) for x in legs)
    ok_legs, leg_reasons = validate_basket_legs(legs_tup, min_legs=3)
    pair_id = "BASKET:" + "-".join(legs_tup)
    if not ok_legs:
        raise ValueError(f"Invalid basket legs {legs_tup!r}: {leg_reasons}")
    if panel is None:
        raise ValueError("panel is required to build a basket candidate")

    if screened_map is None:
        eval_list = evaluate_universe(
            panel=panel,
            specs=specs,
            asset_ctxs=asset_ctxs,
            coins=legs_tup,
            as_of_ts_ms=as_of_ts_ms,
            min_history_bars=min_history_bars,
        )
        screened_map = {a.coin: a for a in eval_list}

    reasons: list[str] = []
    assets = [screened_map.get(c) for c in legs_tup]
    for c, asset in zip(legs_tup, assets):
        if asset is None:
            reasons.append(f"{c}:missing")
        elif not asset.eligible:
            reasons.extend(f"{c}:{r}" for r in asset.exclusion_reasons)

    adv_min = min((a.adv_usd for a in assets if a is not None), default=0.0)
    oi_min = min((a.oi_usd for a in assets if a is not None), default=0.0)
    spread_sum = math.fsum(a.spread_bps for a in assets if a is not None)

    try:
        aligned = align_pit_panel(panel, coins=legs_tup, as_of_ts_ms=as_of_ts_ms, align_mode="inner", min_bars=min_history_bars)
    except Exception:
        return PairCandidate(
            pair_id=pair_id,
            legs=legs_tup,
            weights=tuple(0.0 for _ in legs_tup),
            score=-1.0,
            coint_p=1.0,
            half_life_bars=float("inf"),
            adv_min_usd=adv_min,
            funding_carry_bps_hr=0.0,
            eligible=False,
            category="basket",
            relationship_type="multi_leg_basket",
            exclusion_reasons=tuple(dict.fromkeys(reasons + ["alignment_failed"])),
            spread_bps=spread_sum,
            oi_min_usd=oi_min,
            history_bars=0,
        )

    T = len(aligned.timestamps_ms)
    if T < 12:
        return PairCandidate(
            pair_id=pair_id,
            legs=legs_tup,
            weights=tuple(0.0 for _ in legs_tup),
            score=-1.0,
            coint_p=1.0,
            half_life_bars=float("inf"),
            adv_min_usd=adv_min,
            funding_carry_bps_hr=0.0,
            eligible=False,
            category="basket",
            relationship_type="multi_leg_basket",
            exclusion_reasons=tuple(dict.fromkeys(reasons + ["insufficient_aligned_bars"])),
            spread_bps=spread_sum,
            oi_min_usd=oi_min,
            history_bars=T,
        )
    k = len(legs_tup)
    # Exact dollar-neutral ridge-OLS reparameterization:
    # (log P_1 - log P_k) = alpha + sum_{i=2..k-1} gamma_i * (log P_i - log P_k) + eps
    y_diff = [aligned.log_closes[t][0] - aligned.log_closes[t][k - 1] for t in range(T)]
    X_diff = [
        [1.0] + [aligned.log_closes[t][i] - aligned.log_closes[t][k - 1] for i in range(1, k - 1)]
        for t in range(T)
    ]
    p_dim = k - 1
    xtx = [[0.0] * p_dim for _ in range(p_dim)]
    xty = [0.0] * p_dim
    for t in range(T):
        row = X_diff[t]
        yv = y_diff[t]
        for i in range(p_dim):
            xty[i] += row[i] * yv
            for j in range(i, p_dim):
                xtx[i][j] += row[i] * row[j]
    for i in range(p_dim):
        for j in range(i):
            xtx[i][j] = xtx[j][i]
    # Small ridge on slope cols (indices >= 1)
    for i in range(1, p_dim):
        xtx[i][i] += 1e-4 * T
    params = solve_linear_system(xtx, xty, ridge=1e-8, allow_ridge_fallback=True)
    gammas = params[1:]
    raw_w = [1.0] + [-g for g in gammas] + [-1.0 + math.fsum(gammas)]
    l1_norm = math.fsum(abs(w) for w in raw_w)
    if l1_norm > 1e-12:
        weights = [w / l1_norm for w in raw_w]
    else:
        weights = [0.5] + [-0.5 / (k - 1)] * (k - 1)

    has_pos = any(w > 0.02 for w in weights)
    has_neg = any(w < -0.02 for w in weights)
    if not (has_pos and has_neg) or max(abs(w) for w in weights) > 0.70:
        # Clean equal-notional dollar-neutral fallback: +1/2 on leg 0, -1/(2*(k-1)) on remaining legs
        weights = [0.5] + [-0.5 / (k - 1)] * (k - 1)
    # Enforce exact zero sum on last leg for floating-point hygiene
    weights[-1] = -math.fsum(weights[:-1])
    weights_tup = tuple(weights)

    spread = [math.fsum(weights_tup[j] * aligned.log_closes[t][j] for j in range(k)) for t in range(T)]
    adf = adf_test(spread, regression="c", autolag="AIC", n_coint_vars=k)
    ou = ou_half_life(spread)
    coint_p = adf.p_value if adf.valid else 1.0

    # Johansen confirmation: reinforces stationary ridge-OLS spread OR supplies stationary cointegrating eigenvector weights
    try:
        joh = johansen_test(aligned.log_closes, det_order=0, k_ar_diff=1, series_axis="cols_are_vars")
        if joh.valid and joh.coint_rank_trace_5pct >= 1:
            if adf.valid and adf.p_value <= max_coint_p:
                coint_p = min(coint_p, joh.trace_p_values[0])
            elif joh.trace_p_values[0] <= max_coint_p and len(joh.eigenvectors) == k:
                raw_v = [float(joh.eigenvectors[j][0]) for j in range(k)]
                v_mean = math.fsum(raw_v) / float(k)
                dn_v = [x - v_mean for x in raw_v]
                l1_v = math.fsum(abs(x) for x in dn_v)
                if l1_v > 1e-12:
                    w_joh = [x / l1_v for x in dn_v]
                    w_joh[-1] = -math.fsum(w_joh[:-1])
                    if (
                        any(x > 0.02 for x in w_joh)
                        and any(x < -0.02 for x in w_joh)
                        and max(abs(x) for x in w_joh) <= 0.70
                    ):
                        sp_joh = [math.fsum(w_joh[j] * aligned.log_closes[t][j] for j in range(k)) for t in range(T)]
                        adf_joh = adf_test(sp_joh, regression="c", autolag="AIC", n_coint_vars=k)
                        ou_joh = ou_half_life(sp_joh)
                        if adf_joh.valid and adf_joh.p_value <= max_coint_p:
                            weights_tup = tuple(w_joh)
                            spread = sp_joh
                            adf = adf_joh
                            ou = ou_joh
                            coint_p = min(adf_joh.p_value, joh.trace_p_values[0])
    except Exception:
        pass

    if coint_p > max_coint_p:
        reasons.append("weak_cointegration")
    if (
        not ou.is_mean_reverting
        or ou.regime_status != "MEAN_REVERTING"
        or not math.isfinite(ou.half_life_bars)
        or ou.half_life_bars > max_half_life_bars
    ):
        reasons.append("slow_or_non_mr")

    fr_slice = aligned.funding_rates[-min(24, T) :]
    mean_frs = [math.fsum(fr_slice[t][j] for t in range(len(fr_slice))) / len(fr_slice) for j in range(k)]
    carry_bps_hr = -math.fsum(weights_tup[j] * mean_frs[j] * 10_000.0 for j in range(k))

    eligible = len(reasons) == 0
    score = _score_candidate(
        eligible=eligible,
        coint_p=coint_p,
        half_life_bars=ou.half_life_bars,
        spread_series=spread,
        adv_min_usd=adv_min,
        spread_bps_sum=spread_sum,
        round_trip_fee_bps=round_trip_fee_bps * 1.5,
        relationship_type="multi_leg_basket",
    )
    return PairCandidate(
        pair_id=pair_id,
        legs=legs_tup,
        weights=weights_tup,
        score=score,
        coint_p=coint_p,
        half_life_bars=ou.half_life_bars,
        adv_min_usd=adv_min,
        funding_carry_bps_hr=carry_bps_hr,
        eligible=eligible,
        category="basket",
        relationship_type="multi_leg_basket",
        exclusion_reasons=tuple(dict.fromkeys(reasons)),
        spread_bps=spread_sum,
        oi_min_usd=oi_min,
        history_bars=T,
    )


def discover_pairs(
    store: Optional[Any] = None,
    specs: Optional[Any] = None,
    *,
    panel: Optional[Mapping[str, Sequence[Any]]] = None,
    asset_ctxs: Optional[Sequence[Mapping[str, Any]]] = None,
    coins: Optional[Sequence[str]] = None,
    interval: str = "1h",
    as_of_ts_ms: Optional[int] = None,
    lookback_bars: int = 300,
    min_adv_usd: float = 100_000.0,
    min_oi_usd: float = 25_000.0,
    max_spread_bps: float = 50.0,
    min_book_depth_usd: float = 1_000.0,
    min_history_bars: int = 60,
    max_coint_p: float = 0.15,
    max_half_life_bars: float = 240.0,
    include_isolated: bool = False,
    round_trip_fee_bps: float = 6.0,
) -> list[PairCandidate]:
    resolved_panel, store_obj, specs_map, has_specs, effective_as_of = _resolve_inputs_with_cutoff(
        store,
        specs,
        panel=panel,
        coins=coins,
        interval=interval,
        as_of_ts_ms=as_of_ts_ms,
        lookback_bars=lookback_bars,
    )
    if len(resolved_panel) < 2:
        return []

    evaluated = evaluate_universe(
        store=store_obj,
        specs=specs_map if has_specs else None,
        panel=resolved_panel,
        asset_ctxs=asset_ctxs,
        interval=interval,
        as_of_ts_ms=effective_as_of,
        lookback_bars=lookback_bars,
        min_adv_usd=min_adv_usd,
        min_oi_usd=min_oi_usd,
        max_spread_bps=max_spread_bps,
        min_book_depth_usd=min_book_depth_usd,
        min_history_bars=min_history_bars,
        include_isolated=include_isolated,
    )
    screened_map = {a.coin: a for a in evaluated}
    tax_map = {a.coin: a.taxonomy for a in evaluated if a.taxonomy is not None}

    sorted_coins = sorted(resolved_panel.keys())
    candidates: list[PairCandidate] = []

    for leg_a, leg_b in combinations(sorted_coins, 2):
        asset_a = screened_map[leg_a]
        asset_b = screened_map[leg_b]
        reasons: list[str] = []
        if not asset_a.eligible:
            reasons.extend(f"{leg_a}:{r}" for r in asset_a.exclusion_reasons)
        if not asset_b.eligible:
            reasons.extend(f"{leg_b}:{r}" for r in asset_b.exclusion_reasons)

        adv_min = min(asset_a.adv_usd, asset_b.adv_usd)
        oi_min = min(asset_a.oi_usd, asset_b.oi_usd)
        spread_sum = asset_a.spread_bps + asset_b.spread_bps
        rel = classify_pair_relationship(leg_a, leg_b, tax_map)
        pair_id = f"{leg_a}-{leg_b}"

        try:
            aligned = align_pit_panel(
                resolved_panel,
                coins=(leg_a, leg_b),
                as_of_ts_ms=effective_as_of,
                align_mode="inner",
                min_bars=min(min_history_bars, 12),
            )
        except Exception:
            candidates.append(
                PairCandidate(
                    pair_id=pair_id,
                    legs=(leg_a, leg_b),
                    weights=(0.5, -0.5),
                    score=-1.0,
                    coint_p=1.0,
                    half_life_bars=float("inf"),
                    adv_min_usd=adv_min,
                    funding_carry_bps_hr=0.0,
                    eligible=False,
                    category="pair",
                    relationship_type=rel,
                    exclusion_reasons=tuple(dict.fromkeys(reasons + ["alignment_failed"])),
                    spread_bps=spread_sum,
                    oi_min_usd=oi_min,
                    history_bars=0,
                )
            )
            continue

        T = len(aligned.timestamps_ms)
        if T < min_history_bars:
            reasons.append("insufficient_aligned_bars")
        if T < 12:
            if "insufficient_aligned_bars" not in reasons:
                reasons.append("insufficient_aligned_bars")
            candidates.append(
                PairCandidate(
                    pair_id=pair_id,
                    legs=(leg_a, leg_b),
                    weights=(0.5, -0.5),
                    score=-1.0,
                    coint_p=1.0,
                    half_life_bars=float("inf"),
                    adv_min_usd=adv_min,
                    funding_carry_bps_hr=0.0,
                    eligible=False,
                    category="pair",
                    relationship_type=rel,
                    exclusion_reasons=tuple(dict.fromkeys(reasons)),
                    spread_bps=spread_sum,
                    oi_min_usd=oi_min,
                    history_bars=T,
                )
            )
            continue

        log_a = [aligned.log_closes[t][0] for t in range(T)]
        log_b = [aligned.log_closes[t][1] for t in range(T)]
        # Reconstruct regression in (leg_a, leg_b) orientation cleanly
        eg_ab = engle_granger_pair_bidirectional(log_a, log_b, trend="c", autolag="AIC", require_positive=False)
        # Compute OLS beta in leg_a ~ leg_b orientation for weights
        mean_a = math.fsum(log_a) / T
        mean_b = math.fsum(log_b) / T
        sxx = math.fsum((x - mean_b) ** 2 for x in log_b)
        sxy = math.fsum((x - mean_b) * (y - mean_a) for x, y in zip(log_b, log_a))
        beta = (sxy / sxx) if sxx > 1e-12 else 1.0

        if not math.isfinite(beta) or beta <= 0.0:
            reasons.append("non_positive_beta")
            w_a, w_b = 0.5, -0.5
        else:
            denom = 1.0 + abs(beta)
            w_a = 1.0 / denom
            w_b = -beta / denom

        coint_p = min(1.0, 2.0 * eg_ab.p_value) if eg_ab.valid else 1.0
        spread_series = [log_a[t] - beta * log_b[t] for t in range(T)]
        ou = ou_half_life(spread_series)

        if not eg_ab.valid or coint_p > max_coint_p:
            reasons.append("weak_cointegration")
        if (
            not ou.is_mean_reverting
            or ou.regime_status != "MEAN_REVERTING"
            or not math.isfinite(ou.half_life_bars)
            or ou.half_life_bars > max_half_life_bars
        ):
            reasons.append("slow_or_non_mr")

        fr_slice = aligned.funding_rates[-min(24, T) :]
        fr_a = math.fsum(fr_slice[t][0] for t in range(len(fr_slice))) / len(fr_slice)
        fr_b = math.fsum(fr_slice[t][1] for t in range(len(fr_slice))) / len(fr_slice)
        carry_bps_hr = -(w_a * fr_a + w_b * fr_b) * 10_000.0

        eligible = len(reasons) == 0
        score = _score_candidate(
            eligible=eligible,
            coint_p=coint_p,
            half_life_bars=ou.half_life_bars,
            spread_series=spread_series,
            adv_min_usd=adv_min,
            spread_bps_sum=spread_sum,
            round_trip_fee_bps=round_trip_fee_bps,
            relationship_type=rel,
        )
        candidates.append(
            PairCandidate(
                pair_id=pair_id,
                legs=(leg_a, leg_b),
                weights=(w_a, w_b),
                score=score,
                coint_p=coint_p,
                half_life_bars=ou.half_life_bars,
                adv_min_usd=adv_min,
                funding_carry_bps_hr=carry_bps_hr,
                eligible=eligible,
                category="pair",
                relationship_type=rel,
                exclusion_reasons=tuple(dict.fromkeys(reasons)),
                spread_bps=spread_sum,
                oi_min_usd=oi_min,
                history_bars=T,
            )
        )

    return rank_candidates(candidates)


def discover_baskets(
    store: Optional[Any] = None,
    specs: Optional[Any] = None,
    *,
    panel: Optional[Mapping[str, Sequence[Any]]] = None,
    asset_ctxs: Optional[Sequence[Mapping[str, Any]]] = None,
    coins: Optional[Sequence[str]] = None,
    interval: str = "1h",
    as_of_ts_ms: Optional[int] = None,
    lookback_bars: int = 300,
    min_adv_usd: float = 100_000.0,
    min_oi_usd: float = 25_000.0,
    max_spread_bps: float = 50.0,
    min_book_depth_usd: float = 1_000.0,
    min_history_bars: int = 60,
    max_coint_p: float = 0.25,
    max_half_life_bars: float = 240.0,
    max_basket_legs: int = 4,
    max_baskets: int = 12,
    include_isolated: bool = False,
    round_trip_fee_bps: float = 6.0,
) -> list[PairCandidate]:
    resolved_panel, store_obj, specs_map, has_specs, effective_as_of = _resolve_inputs_with_cutoff(
        store,
        specs,
        panel=panel,
        coins=coins,
        interval=interval,
        as_of_ts_ms=as_of_ts_ms,
        lookback_bars=lookback_bars,
    )
    if len(resolved_panel) < 3:
        return []

    evaluated = evaluate_universe(
        store=store_obj,
        specs=specs_map if has_specs else None,
        panel=resolved_panel,
        asset_ctxs=asset_ctxs,
        interval=interval,
        as_of_ts_ms=effective_as_of,
        lookback_bars=lookback_bars,
        min_adv_usd=min_adv_usd,
        min_oi_usd=min_oi_usd,
        max_spread_bps=max_spread_bps,
        min_book_depth_usd=min_book_depth_usd,
        min_history_bars=min_history_bars,
        include_isolated=include_isolated,
    )
    screened_map = {a.coin: a for a in evaluated}
    eligible_assets = [a for a in evaluated if a.eligible]
    if len(eligible_assets) < 3:
        return []

    # Prioritize top-liquidity anchor combinations + same-sector groups
    top_coins = [a.coin for a in eligible_assets[:8]]
    basket_leg_sets: list[tuple[str, ...]] = []
    seen_sets: set[frozenset[str]] = set()

    by_sector: dict[str, list[str]] = {}
    for a in eligible_assets:
        sec = a.taxonomy.sector if a.taxonomy else "other"
        by_sector.setdefault(sec, []).append(a.coin)

    for sec in sorted(by_sector.keys()):
        sec_coins = sorted(by_sector[sec])
        if len(sec_coins) >= 3:
            for k in range(3, min(max_basket_legs, len(sec_coins)) + 1):
                for combo in combinations(sec_coins[:6], k):
                    fs = frozenset(combo)
                    if fs not in seen_sets:
                        seen_sets.add(fs)
                        basket_leg_sets.append(combo)

    sorted_top = sorted(top_coins)
    for k in range(3, min(max_basket_legs, len(sorted_top)) + 1):
        for combo in combinations(sorted_top, k):
            fs = frozenset(combo)
            if fs not in seen_sets:
                seen_sets.add(fs)
                basket_leg_sets.append(combo)
            if len(basket_leg_sets) >= max_baskets * 2:
                break

    baskets: list[PairCandidate] = []
    for legs_tup in basket_leg_sets[: max_baskets * 2]:
        cand = build_basket_candidate(
            legs_tup,
            panel=resolved_panel,
            screened_map=screened_map,
            as_of_ts_ms=effective_as_of,
            min_history_bars=min_history_bars,
            max_coint_p=max_coint_p,
            max_half_life_bars=max_half_life_bars,
            round_trip_fee_bps=round_trip_fee_bps,
        )
        baskets.append(cand)

    return rank_candidates(baskets)[:max_baskets]


def discover_candidates(
    store: Optional[Any] = None,
    specs: Optional[Any] = None,
    *,
    panel: Optional[Mapping[str, Sequence[Any]]] = None,
    asset_ctxs: Optional[Sequence[Mapping[str, Any]]] = None,
    coins: Optional[Sequence[str]] = None,
    interval: str = "1h",
    as_of_ts_ms: Optional[int] = None,
    lookback_bars: int = 300,
    min_adv_usd: float = 100_000.0,
    min_oi_usd: float = 25_000.0,
    max_spread_bps: float = 50.0,
    min_book_depth_usd: float = 1_000.0,
    min_history_bars: int = 60,
    include_isolated: bool = False,
) -> list[PairCandidate]:
    resolved_panel, store_obj, specs_map, has_specs, effective_as_of = _resolve_inputs_with_cutoff(
        store,
        specs,
        panel=panel,
        coins=coins,
        interval=interval,
        as_of_ts_ms=as_of_ts_ms,
        lookback_bars=lookback_bars,
    )
    if len(resolved_panel) < 2:
        return []
    resolved_specs = specs_map if has_specs else None
    pairs = discover_pairs(
        store_obj,
        resolved_specs,
        panel=resolved_panel,
        asset_ctxs=asset_ctxs,
        coins=coins,
        interval=interval,
        as_of_ts_ms=effective_as_of,
        lookback_bars=lookback_bars,
        min_adv_usd=min_adv_usd,
        min_oi_usd=min_oi_usd,
        max_spread_bps=max_spread_bps,
        min_book_depth_usd=min_book_depth_usd,
        min_history_bars=min_history_bars,
        include_isolated=include_isolated,
    )
    baskets = discover_baskets(
        store_obj,
        resolved_specs,
        panel=resolved_panel,
        asset_ctxs=asset_ctxs,
        coins=coins,
        interval=interval,
        as_of_ts_ms=effective_as_of,
        lookback_bars=lookback_bars,
        min_adv_usd=min_adv_usd,
        min_oi_usd=min_oi_usd,
        max_spread_bps=max_spread_bps,
        min_book_depth_usd=min_book_depth_usd,
        min_history_bars=min_history_bars,
        include_isolated=include_isolated,
    )
    return rank_candidates(list(pairs) + list(baskets))
