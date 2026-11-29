"""Hyperliquid exchange specifications, sparse metadata parsing, and Decimal precision engine."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from decimal import Decimal, ROUND_CEILING, ROUND_DOWN, ROUND_FLOOR, ROUND_HALF_UP
from typing import Any, Literal, Mapping, Optional, Sequence


PERP_MAX_DECIMALS: int = 6
SPOT_MAX_DECIMALS: int = 8
MAX_PRICE_SIG_FIGS: int = 5
MIN_NOTIONAL_USD: float = 10.0
DEFAULT_PERP_TAKER_BPS: float = 4.5
DEFAULT_PERP_MAKER_BPS: float = 1.5
DEFAULT_SPOT_TAKER_BPS: float = 7.0
DEFAULT_SPOT_MAKER_BPS: float = 4.0


def _strip_decimal_str(val: Decimal) -> str:
    if val == 0:
        return "0"
    s = format(val, "f")
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s if s else "0"


def quantize_price(
    px: float,
    sz_decimals: int,
    is_spot: bool = False,
    rounding: Literal["nearest", "floor", "ceil"] = "nearest",
) -> str:
    """Quantize price to Hyperliquid <=5 sig-fig and (MAX_DECIMALS - sz_decimals) tick rules.

    Prices >= 100,000 preserve integer $1 ticks (sig_fig_decimals clamped at 0).
    Returns trailing-zero-stripped decimal string.
    """
    if not math.isfinite(px) or px <= 0.0:
        raise ValueError(f"Price must be finite and > 0, got {px!r}")
    if sz_decimals < 0:
        raise ValueError(f"sz_decimals must be >= 0, got {sz_decimals!r}")

    max_decimals = max(0, (SPOT_MAX_DECIMALS if is_spot else PERP_MAX_DECIMALS) - int(sz_decimals))
    d_px = Decimal(str(px))
    mag = int(d_px.adjusted())
    sig_fig_decimals = max(0, MAX_PRICE_SIG_FIGS - mag - 1)
    target_decimals = min(max_decimals, sig_fig_decimals)

    rounding_map = {
        "nearest": ROUND_HALF_UP,
        "floor": ROUND_FLOOR,
        "ceil": ROUND_CEILING,
    }
    if rounding not in rounding_map:
        raise ValueError(f"Unsupported rounding mode: {rounding!r}")

    quantum = Decimal(1).scaleb(-target_decimals)
    q = d_px.quantize(quantum, rounding=rounding_map[rounding])
    return _strip_decimal_str(q)


def quantize_size(sz: float, sz_decimals: int) -> str:
    """Truncate order size down to sz_decimals using exact Decimal arithmetic."""
    if not math.isfinite(sz) or sz < 0.0:
        raise ValueError(f"Size must be finite and >= 0, got {sz!r}")
    if sz_decimals < 0:
        raise ValueError(f"sz_decimals must be >= 0, got {sz_decimals!r}")

    d_sz = Decimal(str(sz))
    quantum = Decimal(1).scaleb(-int(sz_decimals))
    q = d_sz.quantize(quantum, rounding=ROUND_DOWN)
    return _strip_decimal_str(q)


def get_tick_size(px: float, sz_decimals: int, is_spot: bool = False) -> float:
    """Return effective Hyperliquid tick size at price level px."""
    if not math.isfinite(px) or px <= 0.0:
        raise ValueError(f"Price must be finite and > 0, got {px!r}")
    if sz_decimals < 0:
        raise ValueError(f"sz_decimals must be >= 0, got {sz_decimals!r}")

    max_decimals = max(0, (SPOT_MAX_DECIMALS if is_spot else PERP_MAX_DECIMALS) - int(sz_decimals))
    d_px = Decimal(str(px))
    mag = int(d_px.adjusted())
    sig_fig_decimals = max(0, MAX_PRICE_SIG_FIGS - mag - 1)
    target_decimals = min(max_decimals, sig_fig_decimals)
    return float(Decimal(1).scaleb(-target_decimals))


@dataclass(frozen=True)
class AssetSpec:
    coin: str
    asset_id: int
    market_type: Literal["perp", "spot", "hip3_perp"]
    dex: str
    sz_decimals: int
    max_leverage: int
    only_isolated: bool
    is_delisted: bool
    margin_table_id: int
    min_notional: float = MIN_NOTIONAL_USD
    margin_mode: str = "cross"
    base_token: str = ""
    quote_token: str = "USDC"
    spot_pair_index: Optional[int] = None
    funding_multiplier: float = 1.0
    funding_interest_rate: Optional[float] = None
    funding_clamp: Optional[float] = None
    deployer_fee_scale: float = 1.0
    streaming_oi_cap_usd: Optional[float] = None


def validate_order(
    spec: AssetSpec,
    px: float,
    sz: float,
    reduce_only: bool = False,
    position_abs_sz: Optional[float] = None,
) -> tuple[bool, str, str, str]:
    """Validate and quantize an order against Hyperliquid rules ($10 min notional + reduce-only exemption)."""
    if spec.is_delisted:
        return False, "ASSET_DELISTED", "0", "0"
    if isinstance(px, bool) or isinstance(sz, bool):
        return False, "INVALID_INPUT", "0", "0"
    if not math.isfinite(px) or px <= 0.0 or not math.isfinite(sz) or sz <= 0.0:
        return False, "INVALID_INPUT", "0", "0"

    is_spot = spec.market_type == "spot"
    q_px_str = quantize_price(px, spec.sz_decimals, is_spot=is_spot)
    q_sz_str = quantize_size(sz, spec.sz_decimals)

    d_px = Decimal(q_px_str)
    d_sz = Decimal(q_sz_str)
    if d_px <= 0:
        return False, "INVALID_QUANTIZED_PRICE", q_px_str, q_sz_str
    if d_sz <= 0:
        return False, "INVALID_QUANTIZED_SIZE", q_px_str, q_sz_str

    notional = float(d_px * d_sz)
    if notional < spec.min_notional:
        if reduce_only:
            if position_abs_sz is None:
                return True, "OK_REDUCE_ONLY_EXEMPT", q_px_str, q_sz_str
            pos_q = Decimal(quantize_size(abs(position_abs_sz), spec.sz_decimals))
            if pos_q > 0 and d_sz == pos_q:
                return True, "OK_REDUCE_ONLY_EXACT_CLOSE", q_px_str, q_sz_str
        return False, "BELOW_MIN_NOTIONAL", q_px_str, q_sz_str

    return True, "OK", q_px_str, q_sz_str


@dataclass(frozen=True)
class MarginTier:
    lower_bound_usd: float
    max_leverage: int

    @property
    def imf_min(self) -> float:
        return 1.0 / float(self.max_leverage)

    @property
    def mmf(self) -> float:
        return 1.0 / (2.0 * float(self.max_leverage))


@dataclass(frozen=True)
class MarginTable:
    table_id: int
    description: str
    tiers: tuple[MarginTier, ...]

    def __post_init__(self) -> None:
        if not self.tiers:
            raise ValueError("MarginTable requires at least one MarginTier")
        sorted_tiers = tuple(sorted(self.tiers, key=lambda t: t.lower_bound_usd))
        object.__setattr__(self, "tiers", sorted_tiers)

    def _tier_index_for_notional(self, notional_usd: float) -> int:
        abs_ntl = abs(float(notional_usd))
        idx = 0
        for i, tier in enumerate(self.tiers):
            if abs_ntl >= tier.lower_bound_usd:
                idx = i
            else:
                break
        return idx

    def tier_for_notional(self, notional_usd: float) -> MarginTier:
        return self.tiers[self._tier_index_for_notional(notional_usd)]

    def max_leverage_for_notional(self, notional_usd: float) -> int:
        return self.tier_for_notional(notional_usd).max_leverage

    def mmf_for_notional(self, notional_usd: float) -> float:
        return self.tier_for_notional(notional_usd).mmf

    def maintenance_deduction(self, tier_idx: int) -> float:
        if tier_idx < 0 or tier_idx >= len(self.tiers):
            raise IndexError(f"tier_idx={tier_idx} out of range for {len(self.tiers)} tiers")
        ded = 0.0
        for k in range(1, tier_idx + 1):
            ded += self.tiers[k].lower_bound_usd * (self.tiers[k].mmf - self.tiers[k - 1].mmf)
        return ded

    def maintenance_margin(self, notional_usd: float) -> float:
        abs_ntl = abs(float(notional_usd))
        idx = self._tier_index_for_notional(abs_ntl)
        return max(0.0, abs_ntl * self.tiers[idx].mmf - self.maintenance_deduction(idx))

    def backstop_liquidation_margin(self, notional_usd: float) -> float:
        """Hyperliquid 2/3 MM backstop liquidation threshold."""
        return (2.0 / 3.0) * self.maintenance_margin(notional_usd)


@dataclass(frozen=True)
class FeeSchedule:
    perp_taker_rate: float = DEFAULT_PERP_TAKER_BPS / 10_000.0
    perp_maker_rate: float = DEFAULT_PERP_MAKER_BPS / 10_000.0
    spot_taker_rate: float = DEFAULT_SPOT_TAKER_BPS / 10_000.0
    spot_maker_rate: float = DEFAULT_SPOT_MAKER_BPS / 10_000.0
    referral_discount: float = 0.0
    staking_discount: float = 0.0

    def effective_rate(
        self,
        *,
        is_spot: bool = False,
        is_maker: bool = False,
        deployer_fee_scale: float = 1.0,
    ) -> float:
        if is_spot:
            base = self.spot_maker_rate if is_maker else self.spot_taker_rate
        else:
            base = self.perp_maker_rate if is_maker else self.perp_taker_rate
        if base <= 0.0:
            return base * deployer_fee_scale
        discount_mult = max(0.0, 1.0 - self.referral_discount) * max(0.0, 1.0 - self.staking_discount)
        return base * discount_mult * deployer_fee_scale

    def round_trip_bps(
        self,
        maker_legs: int,
        taker_legs: int,
        is_spot: bool = False,
        deployer_fee_scale: float = 1.0,
    ) -> float:
        maker_bps = self.effective_rate(
            is_spot=is_spot, is_maker=True, deployer_fee_scale=deployer_fee_scale
        ) * 10_000.0
        taker_bps = self.effective_rate(
            is_spot=is_spot, is_maker=False, deployer_fee_scale=deployer_fee_scale
        ) * 10_000.0
        return maker_legs * maker_bps + taker_legs * taker_bps

    @classmethod
    def from_user_fees(cls, payload: Optional[Mapping[str, Any]]) -> FeeSchedule:
        if not payload:
            return cls()

        def _parse_rate(val: Any, default: float = 0.0) -> float:
            if val is None or val == "":
                return default
            if isinstance(val, Mapping):
                return _parse_rate(val.get("discount"), default)
            return float(val)

        sched = payload.get("feeSchedule") or {}
        perp_cross = _parse_rate(
            payload.get("userCrossRate"),
            _parse_rate(sched.get("cross"), DEFAULT_PERP_TAKER_BPS / 10_000.0),
        )
        perp_add = _parse_rate(
            payload.get("userAddRate"),
            _parse_rate(sched.get("add"), DEFAULT_PERP_MAKER_BPS / 10_000.0),
        )
        spot_cross = _parse_rate(
            payload.get("userSpotCrossRate"),
            _parse_rate(sched.get("spotCross"), DEFAULT_SPOT_TAKER_BPS / 10_000.0),
        )
        spot_add = _parse_rate(
            payload.get("userSpotAddRate"),
            _parse_rate(sched.get("spotAdd"), DEFAULT_SPOT_MAKER_BPS / 10_000.0),
        )
        ref_disc = _parse_rate(payload.get("activeReferralDiscount"), 0.0)
        stk_disc = _parse_rate(payload.get("activeStakingDiscount"), 0.0)
        return cls(
            perp_taker_rate=perp_cross,
            perp_maker_rate=perp_add,
            spot_taker_rate=spot_cross,
            spot_maker_rate=spot_add,
            referral_discount=ref_disc,
            staking_discount=stk_disc,
        )


def _parse_margin_tables(meta_payload: Mapping[str, Any]) -> dict[int, MarginTable]:
    tables: dict[int, MarginTable] = {}
    for entry in meta_payload.get("marginTables") or []:
        if not isinstance(entry, (list, tuple)) or len(entry) != 2:
            continue
        table_id = int(entry[0])
        body = entry[1] or {}
        tiers_raw = body.get("marginTiers") or []
        tiers = tuple(
            MarginTier(
                lower_bound_usd=float(t.get("lowerBound", 0.0)),
                max_leverage=int(t.get("maxLeverage", 1)),
            )
            for t in tiers_raw
        )
        if tiers:
            tables[table_id] = MarginTable(
                table_id=table_id,
                description=str(body.get("description", "")),
                tiers=tiers,
            )
    return tables


def _kv_pairs_to_float_map(raw_pairs: Any) -> dict[str, float]:
    out: dict[str, float] = {}
    if isinstance(raw_pairs, Mapping):
        for k, v in raw_pairs.items():
            try:
                out[str(k)] = float(v)
            except (TypeError, ValueError):
                continue
    elif isinstance(raw_pairs, Sequence):
        for item in raw_pairs:
            if isinstance(item, (list, tuple)) and len(item) >= 2:
                try:
                    out[str(item[0])] = float(item[1])
                except (TypeError, ValueError):
                    continue
    return out


def pair_spot_ctxs(
    spot_meta: Mapping[str, Any],
    spot_ctxs: Sequence[Mapping[str, Any]],
) -> dict[str, dict[str, Any]]:
    """Map spot universe pair name -> spotCtx dict cleanly despite sparse universe indices."""
    by_coin: dict[str, dict[str, Any]] = {}
    for ctx in spot_ctxs:
        coin_key = str(ctx.get("coin", ""))
        if coin_key:
            by_coin[coin_key] = dict(ctx)

    paired: dict[str, dict[str, Any]] = {}
    for u in spot_meta.get("universe") or []:
        name = str(u.get("name", ""))
        idx = int(u.get("index", -1))
        if 0 <= idx < len(spot_ctxs):
            candidate = dict(spot_ctxs[idx])
            if candidate.get("coin") == name or not name:
                paired[name] = candidate
                continue
        if name in by_coin:
            paired[name] = by_coin[name]
    return paired


@dataclass
class ExchangeSpecsRegistry:
    perps: dict[str, AssetSpec]
    spots: dict[str, AssetSpec]
    hip3_perps: dict[str, AssetSpec]
    margin_tables: dict[int, MarginTable]
    fee_schedule: FeeSchedule
    perp_dex_names: tuple[str, ...]
    margin_tables_by_dex: dict[str, dict[int, MarginTable]] = field(default_factory=dict)

    def get_spec(self, coin: str) -> AssetSpec:
        if coin in self.perps:
            return self.perps[coin]
        if coin in self.hip3_perps:
            return self.hip3_perps[coin]
        if coin in self.spots:
            return self.spots[coin]
        raise KeyError(f"Unknown Hyperliquid asset: {coin!r}")

    def eligible_perps(
        self,
        *,
        include_isolated: bool = False,
        include_hip3: bool = False,
    ) -> list[AssetSpec]:
        out: list[AssetSpec] = []
        pools = [self.perps]
        if include_hip3:
            pools.append(self.hip3_perps)
        for pool in pools:
            for spec in pool.values():
                if spec.is_delisted:
                    continue
                if not include_isolated and spec.only_isolated:
                    continue
                out.append(spec)
        return out

    def margin_table_for(self, coin: str) -> MarginTable:
        spec = self.get_spec(coin)
        dex_tables = self.margin_tables_by_dex.get(spec.dex)
        if dex_tables is not None and spec.margin_table_id in dex_tables:
            return dex_tables[spec.margin_table_id]
        if spec.dex == "" and spec.margin_table_id in self.margin_tables:
            return self.margin_tables[spec.margin_table_id]
        # Synthesize implicit single-tier flat margin table when marginTableId == maxLeverage
        return MarginTable(
            table_id=spec.margin_table_id,
            description=f"implicit_flat_{spec.max_leverage}x",
            tiers=(MarginTier(lower_bound_usd=0.0, max_leverage=max(1, spec.max_leverage)),),
        )

    @classmethod
    def from_info_payloads(
        cls,
        perp_meta: Mapping[str, Any],
        spot_meta: Optional[Mapping[str, Any]] = None,
        perp_dexs: Optional[Sequence[Optional[Mapping[str, Any]]]] = None,
        hip3_metas: Optional[Mapping[str, Mapping[str, Any]]] = None,
        user_fees: Optional[Mapping[str, Any]] = None,
    ) -> ExchangeSpecsRegistry:
        margin_tables = _parse_margin_tables(perp_meta)
        margin_tables_by_dex: dict[str, dict[int, MarginTable]] = {"": dict(margin_tables)}
        perps: dict[str, AssetSpec] = {}
        for idx, u in enumerate(perp_meta.get("universe") or []):
            name = str(u["name"])
            only_iso = bool(u.get("onlyIsolated", False))
            margin_mode = str(u.get("marginMode") or ("strictIsolated" if only_iso else "cross"))
            max_lev = int(u.get("maxLeverage", 1))
            m_table_id = int(u.get("marginTableId", max_lev))
            perps[name] = AssetSpec(
                coin=name,
                asset_id=idx,
                market_type="perp",
                dex="",
                sz_decimals=int(u["szDecimals"]),
                max_leverage=max_lev,
                only_isolated=only_iso,
                is_delisted=bool(u.get("isDelisted", False)),
                margin_table_id=m_table_id,
                min_notional=MIN_NOTIONAL_USD,
                margin_mode=margin_mode,
                base_token=name,
                quote_token="USDC",
            )

        spots: dict[str, AssetSpec] = {}
        if spot_meta:
            token_by_idx: dict[int, Mapping[str, Any]] = {
                int(t["index"]): t for t in (spot_meta.get("tokens") or []) if "index" in t
            }
            for u in spot_meta.get("universe") or []:
                pair_name = str(u["name"])
                pair_idx = int(u["index"])
                tok_ids = u.get("tokens") or []
                base_tok = token_by_idx.get(int(tok_ids[0])) if len(tok_ids) >= 1 else None
                quote_tok = token_by_idx.get(int(tok_ids[1])) if len(tok_ids) >= 2 else None
                sz_dec = int(base_tok["szDecimals"]) if base_tok is not None else 0
                base_name = str(base_tok["name"]) if base_tok is not None else pair_name
                quote_name = str(quote_tok["name"]) if quote_tok is not None else "USDC"
                spots[pair_name] = AssetSpec(
                    coin=pair_name,
                    asset_id=10_000 + pair_idx,
                    market_type="spot",
                    dex="",
                    sz_decimals=sz_dec,
                    max_leverage=1,
                    only_isolated=False,
                    is_delisted=False,
                    margin_table_id=1,
                    min_notional=MIN_NOTIONAL_USD,
                    margin_mode="spot",
                    base_token=base_name,
                    quote_token=quote_name,
                    spot_pair_index=pair_idx,
                )

        hip3_perps: dict[str, AssetSpec] = {}
        dex_names: list[str] = []
        if perp_dexs and hip3_metas:
            for perp_dex_index, dex_info in enumerate(perp_dexs):
                if dex_info is None or perp_dex_index == 0:
                    continue
                dex_name = str(dex_info.get("name", ""))
                if not dex_name:
                    continue
                dex_names.append(dex_name)
                dex_meta = hip3_metas.get(dex_name)
                if not dex_meta:
                    continue
                margin_tables_by_dex[dex_name] = _parse_margin_tables(dex_meta)
                funding_mults = _kv_pairs_to_float_map(dex_info.get("assetToFundingMultiplier"))
                funding_rates = _kv_pairs_to_float_map(dex_info.get("assetToFundingInterestRate"))
                funding_clamps = _kv_pairs_to_float_map(dex_info.get("assetToFundingClamp"))
                oi_caps = _kv_pairs_to_float_map(dex_info.get("assetToStreamingOiCap"))

                for idx_in_meta, u in enumerate(dex_meta.get("universe") or []):
                    name = str(u["name"])
                    only_iso = bool(u.get("onlyIsolated", False))
                    margin_mode = str(u.get("marginMode") or ("strictIsolated" if only_iso else "cross"))
                    max_lev = int(u.get("maxLeverage", 1))
                    m_table_id = int(u.get("marginTableId", max_lev))
                    asset_id = 100_000 + perp_dex_index * 10_000 + idx_in_meta
                    hip3_perps[name] = AssetSpec(
                        coin=name,
                        asset_id=asset_id,
                        market_type="hip3_perp",
                        dex=dex_name,
                        sz_decimals=int(u["szDecimals"]),
                        max_leverage=max_lev,
                        only_isolated=only_iso,
                        is_delisted=bool(u.get("isDelisted", False)),
                        margin_table_id=m_table_id,
                        min_notional=MIN_NOTIONAL_USD,
                        margin_mode=margin_mode,
                        base_token=name.split(":", 1)[-1],
                        quote_token="USDC",
                        funding_multiplier=float(funding_mults.get(name, 1.0)),
                        funding_interest_rate=funding_rates.get(name),
                        funding_clamp=funding_clamps.get(name),
                        deployer_fee_scale=(
                            float(u["deployerFeeScale"])
                            if u.get("deployerFeeScale") not in (None, "")
                            else 1.0
                        ),
                        streaming_oi_cap_usd=oi_caps.get(name),
                    )

        fee_schedule = FeeSchedule.from_user_fees(user_fees)
        return cls(
            perps=perps,
            spots=spots,
            hip3_perps=hip3_perps,
            margin_tables=margin_tables,
            fee_schedule=fee_schedule,
            perp_dex_names=tuple(dex_names),
            margin_tables_by_dex=margin_tables_by_dex,
        )
