"""
DOMINUS R3 Pure-R0 Market Models Helper (`src/polymarket_research/r3_pure_r0_models.py`).

Companion module to live bundles (`polymarket_all_in_one.py` & `polymarket_alpha124_all_in_one.py`),
housing:
  1. Dynamic `hit-price`-tag event discovery & extended non-crypto Hit-Price series (`B3_BARRIER_MONO_BOX`).
  2. Explicit 4 strict zero-gap 2-leg `Range-vs-Above` projections (`V7_MBKT_INTERVAL_PARTITION` / `CRYPTO_RANGE_ABOVE_ZERO_GAP_R0`).
  3. Live 2-leg `Fréchet` conjunction/combo extractor (`V7_FRECHET_POLYTOPE_ARB`).
"""

from __future__ import annotations

import calendar
from datetime import datetime
from functools import lru_cache
import json
import math
import re
from types import SimpleNamespace
import unicodedata
from typing import TYPE_CHECKING, Any, Callable, Dict, FrozenSet, Iterable, List, Mapping, Optional, Sequence, Set, Tuple

if TYPE_CHECKING:
    from src.polymarket_research.barrier_onetouch_svi_engine import BarrierRungSpec
from src.polymarket_research.detectors_logical_and_specialized import (
    CanonicalBinaryMarket,
    ParsedStrikeContract,
    _normalize_desc_for_parity,
    extract_resolution_authority_signature,
    extract_timezone_signature,
    parse_strike_contract,
)
from src.polymarket_research.universal_arb_verifier import (
    ActionLeg,
    ActionType,
    CandidateStructure,
    FROZEN_DISPUTED_MARKET_IDS,
    InstrumentOrderBook,
    InventoryHolding,
    OpportunityClass,
    StateSpec,
    UniversalArbVerifier,
)
from src.polymarket_research.v7_polytope_marginal_arb import (
    FrankWolfeResult,
    PolytopeCandidateResult,
)


EXTENDED_NON_CRYPTO_HIT_SERIES: Tuple[Tuple[str, str, str], ...] = (
    ("GOOGL", "MONTHLY", "googl-hit-price-monthly"),
    ("GOOGL", "WEEKLY", "google-hit-price-weekly"),
    ("PLTR", "MONTHLY", "pltr-hit-price-monthly"),
    ("PLTR", "WEEKLY", "palantir-hit-price-weekly"),
    ("NVDA", "MONTHLY", "nvidia-hit-price-monthly"),
    ("NVDA", "WEEKLY", "nvidia-hit-price-weekly"),
    ("WTI", "MONTHLY", "crude-oil-cl-hit"),
    ("WTI", "WEEKLY", "wti-crude-oil-hit-price-weekly"),
    ("XAU", "WEEKLY", "gold-hit-price-weekly"),
    ("XAU", "MONTHLY", "xauusd-hit-month"),
    ("XAG", "WEEKLY", "silver-hit-price-weekly"),
    ("XAG", "MONTHLY", "xagusd-hit-month"),
    ("SPX", "MONTHLY", "spx-hit-price-monthly"),
    ("NG", "WEEKLY", "natural-gas-hit-price-weekly"),
    ("GAS", "MONTHLY", "us-gas-price-hit-monthly"),
)

_HIT_ASSET_HINTS: Tuple[Tuple[str, re.Pattern[str]], ...] = (
    ("GOOGL", re.compile(r"\b(?:googl|alphabet|google)\b", re.I)),
    ("PLTR", re.compile(r"\b(?:pltr|palantir)\b", re.I)),
    ("NVDA", re.compile(r"\b(?:nvda|nvidia)\b", re.I)),
    ("AAPL", re.compile(r"\b(?:aapl|apple)\b", re.I)),
    ("TSLA", re.compile(r"\b(?:tsla|tesla)\b", re.I)),
    ("MSFT", re.compile(r"\b(?:msft|microsoft)\b", re.I)),
    ("AMZN", re.compile(r"\b(?:amzn|amazon)\b", re.I)),
    ("META", re.compile(r"\b(?:meta\s+platforms|meta\s+stock)\b|\(\s*meta\s*\)", re.I)),
    ("NFLX", re.compile(r"\b(?:nflx|netflix)\b", re.I)),
    ("COIN", re.compile(r"\b(?:coinbase|coin)\b", re.I)),
    ("HOOD", re.compile(r"\b(?:robinhood|hood)\b", re.I)),
    ("OPEN", re.compile(r"\b(?:opendoor)\b|\(\s*open\s*\)", re.I)),
    ("RKLB", re.compile(r"\b(?:rocket\s+lab|rklb)\b", re.I)),
    ("ABNB", re.compile(r"\b(?:airbnb|abnb)\b", re.I)),
    ("MU", re.compile(r"\b(?:micron)\b|\(\s*mu\s*\)", re.I)),
    ("MSTR", re.compile(r"\b(?:microstrategy|mstr)\b", re.I)),
    ("EWY", re.compile(r"\b(?:south\s+korea\s+etf|ewy)\b", re.I)),
    ("SPY", re.compile(r"\bspy\b", re.I)),
    ("WTI", re.compile(r"\b(?:wti|crude\s+oil|cl\b|brent)\b", re.I)),
    ("XAU", re.compile(r"\b(?:gold|xau(?:usd)?)\b", re.I)),
    ("XAG", re.compile(r"\b(?:silver|xag(?:usd)?)\b", re.I)),
    ("SPX", re.compile(r"\b(?:spx|s&p\s*500)\b", re.I)),
    ("NDX", re.compile(r"\b(?:ndx|nasdaq(?:\s*100)?)\b", re.I)),
    ("NG", re.compile(r"\b(?:natural\s+gas|henry\s+hub)\b", re.I)),
    ("GAS", re.compile(r"\b(?:gasoline|regular\s+gas|gas\s+price)\b", re.I)),
    ("BTC", re.compile(r"\b(?:bitcoin|btc)\b", re.I)),
    ("ETH", re.compile(r"\b(?:ethereum|eth)\b", re.I)),
    ("SOL", re.compile(r"\b(?:solana|sol)\b", re.I)),
    ("XRP", re.compile(r"\b(?:ripple|xrp)\b", re.I)),
    ("BNB", re.compile(r"\b(?:bnb|binance\s+coin)\b", re.I)),
    ("DOGE", re.compile(r"\b(?:dogecoin|doge)\b", re.I)),
    ("HYPE", re.compile(r"\b(?:hyperliquid|hype)\b", re.I)),
    ("LINK", re.compile(r"\b(?:chainlink|link)\b", re.I)),
    ("ENA", re.compile(r"\b(?:ethena|ena)\b", re.I)),
)


_HIT_DAILY_ON_DATE_RE = re.compile(
    r"\bon\s+(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|"
    r"aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?\s+\d{1,2}\b"
    r"|\bon\s+\d{4}-\d{2}-\d{2}\b",
    re.IGNORECASE,
)


def _infer_hit_asset_and_horizon(ev: Mapping[str, Any]) -> Tuple[str, str, str]:
    slug = str(ev.get("slug") or ev.get("seriesSlug") or "").strip()
    title = str(ev.get("title") or "").strip()
    blob = f"{slug} {title}"
    asset = ""
    for sym, pat in _HIT_ASSET_HINTS:
        if pat.search(blob):
            asset = sym
            break
    if not asset:
        from src.polymarket_research.barrier_onetouch_svi_engine import HIT_SERIES
        for s_sym, _hg, s_slug in (*HIT_SERIES, *EXTENDED_NON_CRYPTO_HIT_SERIES):
            if s_slug and s_slug in slug.lower():
                asset = s_sym
                break
    blob_l = blob.lower()
    if "daily" in blob_l or "today" in blob_l or _HIT_DAILY_ON_DATE_RE.search(blob_l):
        horizon = "DAILY"
    elif "weekly" in blob_l or "this week" in blob_l or "week of" in blob_l:
        horizon = "WEEKLY"
    else:
        horizon = "MONTHLY"
    return asset, horizon, slug


def discover_hit_price_events_by_tag(
    events: Sequence[Mapping[str, Any]],
    *,
    existing_market_ids: Optional[Set[str]] = None,
) -> List[BarrierRungSpec]:
    """
    Dynamically discovers Hit-Price barrier events from Gamma event payloads
    carrying the `hit-price` tag/slug (covering equities, commodities, metals,
    indices, gas, and crypto) and parses all rungs with per-market V2 fees.
    """
    seen_mids: Set[str] = set(existing_market_ids or ())
    out: List[BarrierRungSpec] = []
    for ev in events:
        if not isinstance(ev, Mapping):
            continue
        if (
            ev.get("closed") is True
            or ev.get("active") is False
            or ev.get("enableOrderBook") is False
            or ev.get("negRiskAugmented") is True
            or ev.get("acceptingOrders") is False
            or ev.get("accepting_orders") is False
        ):
            continue
        slug_l = str(ev.get("slug") or ev.get("seriesSlug") or "").lower()
        tags_raw = ev.get("tags") or ()
        tag_slugs: Set[str] = set()
        for t in tags_raw:
            if isinstance(t, Mapping):
                ts = str(t.get("slug") or t.get("label") or "").strip().lower()
                if ts:
                    tag_slugs.add(ts)
            elif t:
                tag_slugs.add(str(t).strip().lower())
        is_hit = (
            "hit-price" in tag_slugs
            or "hit-price" in slug_l
            or "-hit-" in slug_l
            or slug_l.endswith("-hit")
            or "what price will " in str(ev.get("title") or "").lower()
        )
        if not is_hit:
            continue
        asset, horizon, slug = _infer_hit_asset_and_horizon(ev)
        if not asset:
            continue
        from src.polymarket_research.barrier_onetouch_svi_engine import parse_hit_event
        rungs = parse_hit_event(dict(ev), asset, horizon, slug or f"{asset.lower()}-hit-price")
        for r in rungs:
            if r.resolved_yes is not None or r.market_id in seen_mids:
                continue
            if r.market_id in FROZEN_DISPUTED_MARKET_IDS:
                continue
            if (
                r.neg_risk_augmented
                or r.is_other_outcome
                or r.is_placeholder_outcome
                or str(r.uma_resolution_status or "").strip().lower() == "disputed"
            ):
                continue
            seen_mids.add(r.market_id)
            out.append(r)
    return out


def discover_pyth_hit_events_by_tag(
    events: Sequence[Mapping[str, Any]],
    *,
    existing_market_ids: Optional[Set[str]] = None,
) -> List[Any]:
    """
    Dynamically discovers Pyth 1-minute Hit-Price barrier events (Equities, ETFs, Metals,
    Energy) from already-fetched `tag_slug=hit-price` Gamma payloads into `PythBarrierRungSpec`s.
    Strictly preserves all `b3_enrich_pyth_rungs` and `D-001` fail-closed guards.
    """
    from src.polymarket_research.tradfi_sports_zero_fee_engine import parse_pyth_hit_event

    seen_mids: Set[str] = set(existing_market_ids or ())
    out: List[Any] = []
    for ev in events:
        if not isinstance(ev, Mapping):
            continue
        if (
            ev.get("closed") is True
            or ev.get("active") is False
            or ev.get("enableOrderBook") is False
            or ev.get("negRiskAugmented") is True
            or ev.get("acceptingOrders") is False
            or ev.get("accepting_orders") is False
        ):
            continue
        mkts_ev = ev.get("markets") or ()
        d0 = str((mkts_ev[0].get("description") if (mkts_ev and isinstance(mkts_ev[0], Mapping)) else "") or ev.get("description") or "").lower()
        if "pyth" not in d0:
            continue
        asset, horizon, slug = _infer_hit_asset_and_horizon(ev)
        if not asset:
            continue
        h_pyth = "WEEK" if horizon == "WEEKLY" else ("DAY" if horizon == "DAILY" else "MONTH")
        rungs = parse_pyth_hit_event(dict(ev), asset, h_pyth, slug or f"{asset.lower()}-hit-price")
        for r in rungs:
            mid = str(getattr(r, "market_id", "") or "").strip()
            if not mid or mid in seen_mids or mid in FROZEN_DISPUTED_MARKET_IDS:
                continue
            if (
                getattr(r, "neg_risk_augmented", False)
                or getattr(r, "is_other_outcome", False)
                or getattr(r, "is_placeholder_outcome", False)
                or str(getattr(r, "uma_resolution_status", "") or "").strip().lower() == "disputed"
            ):
                continue
            seen_mids.add(mid)
            out.append(r)
    return out


_ALL_SC_CHARS: Tuple[str, ...] = tuple(
    chr(cp) for cp in range(0x110000) if unicodedata.category(chr(cp)) == "Sc"
)
_NON_USD_SC_CHARS: Tuple[str, ...] = tuple(c for c in _ALL_SC_CHARS if c != "$")
_ALL_SC_ESC: str = "".join(re.escape(c) for c in _ALL_SC_CHARS)
_NON_USD_SC_ESC: str = "".join(re.escape(c) for c in _NON_USD_SC_CHARS)
_DASH_TRANS = str.maketrans({
    "\u2212": "-", "\u2010": "-", "\u2011": "-", "\u2012": "-",
    "\u2013": "-", "\u2014": "-", "\u2015": "-", "\u2043": "-",
    "\u2018": "'", "\u2019": "'", "\u201a": "'", "\u201b": "'",
    "\u201c": '"', "\u201d": '"', "\u201e": '"', "\u201f": '"',
    "\u2044": "/", "\u2215": "/", "\u223c": "~",
})
_ZERO_WIDTH_RE = re.compile(r"[\u200b\u200c\u200d\ufeff\u00ad\u2060\u200e\u200f\u034f\u061c]+")


_B3_M = r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?"
_B3_END = r"(?:ends|ended|ending|(?<!\bthe\s)end(?!\s+of\b)|at\s+the\s+end\s+of)"
_B3_CLK_COLON = r"\b\d{1,2}(?::\d{2}(?::\d{2})?\s*(?:a\.?m\.?|p\.?m\.?)?|\s*(?:a\.?m\.?|p\.?m\.?))(?!\w)"
_B3_CLK_DOT_TZ = (
    r"(?<![\$\d.])\b(?:[01]?\d|2[0-3])\.[0-5]\d(?:\.[0-5]\d)?"
    r"(?=\s*(?:a\.?m\.?|p\.?m\.?|et|est|edt|pt|pst|pdt|ct|cst|cdt|mt|mst|mdt|utc|gmt|bst|cet|cest|eet|jst|hkt|kst|sgt|aet|hrs?|hours?|o['’]?clock)\b)(?!\w)"
)
_B3_CLK_DOT_PREP = (
    r"\b(?:at|by|before|until|till|til|through|thru|after|since|from)\s+(?![\$\d.])"
    r"(?:[01]?\d|2[0-3])\.[0-5]\d(?:\.[0-5]\d)?(?!\s*%)(?!\w)"
)
_B3_CLK = rf"(?:{_B3_CLK_COLON}|{_B3_CLK_DOT_TZ}|{_B3_CLK_DOT_PREP})"
_B3_CLK_FIND_RE = re.compile(
    rf"(?:(?:\b(?:at|by|before|until|till|til|through|thru|after|since|from)\s+)?(?P<t>(?<![\$\d.])\b(?:[01]?\d|2[0-3])\.[0-5]\d(?:\.[0-5]\d)?)(?=\s*(?:a\.?m\.?|p\.?m\.?|et|est|edt|pt|pst|pdt|ct|cst|cdt|mt|mst|mdt|utc|gmt|bst|cet|cest|eet|jst|hkt|kst|sgt|aet|hrs?|hours?|o['’]?clock)\b)|"
    rf"\b(?:at|by|before|until|till|til|through|thru|after|since|from)\s+(?P<t2>(?<![\$\d.])(?:[01]?\d|2[0-3])\.[0-5]\d(?:\.[0-5]\d)?)(?!\s*%)(?!\w)|"
    rf"(?P<t3>{_B3_CLK_COLON}))",
    re.IGNORECASE,
)
_B3_EOD_ONLY_RE = re.compile(r"^(?:0?0[:.]00|11[:.]59(?:[:.]59)?\s*p\.?m\.?|23[:.]59(?:[:.]59)?)$", re.I)
_B3_CLOSE_CLK_OK_RE = re.compile(r"^(?:4[:.]00(?::00)?\s*p\.?m\.?|16[:.]00(?::00)?)$", re.I)
_B3_H_RE = re.compile(
    r"\b(?:between|prior\s+to|starting|since|ending|as\s+of|q[1-4]|h[12]|today|tonight|tomorrow|yesterday|weekend|weekday|eod|eow|eom|eoy|noon|midnight|"
    r"(?:mon|tues|wednes|thurs|fri|satur|sun)day|(?:memorial|labor|independence|presidents'?|veterans'?|mlk|election|boxing)\s+day|"
    r"(?:[1-4](?:st|nd|rd|th)|first|second|third|fourth)\s+(?:half|quarter)|market\s+(?:open(?:ing)?|clos(?:e|ing))|"
    r"(?:by|before|prior\s+to|until|till?|through|thru|on|from|after|since|to|starting|ending)\s+(?:the\s+)?\d{1,2}(?:st|nd|rd|th)|"
    r"(?:this|next|last|coming|current|past)\s+(?:week|month|year|quarter|season|holiday)|"
    r"(?:within|in(?:\s+the)?|over(?:\s+the)?|for(?:\s+the)?)\s+(?:next\s+|past\s+|last\s+)?(?:\d+|a|an)\s+(?:hour|day|week|month|year)s?|"
    r"end\s+of\s+(?:the\s+)?(?:day|week|month|year|quarter)|(?:in|for|by|before|after|until|till|til|during|throughout)\s+20\d{2}|"
    r"thanksgiving|christmas|easter|new\s+year(?:'s)?|halloween|hanukkah|diwali|black\s+friday|cyber\s+monday|valentine(?:'s)?|juneteenth)\b|"
    r"\b\d{1,4}/\d{1,2}(?:/\d{2,4})?\b"
)
_B3_D_RE = re.compile(
    rf"\b(?:(on\s+or\s+before|by|before|after|until|till|til|through|thru|from|on|to|in|during|throughout|for)\s+(?:the\s+(?:month\s+of\s+)?)?)?"
    rf"(?:({_B3_M})\s+(\d{{1,2}})(?:st|nd|rd|th)?(?:,?\s*(20\d{{2}}))?|"
    rf"(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?({_B3_M})(?:,?\s*(20\d{{2}}))?|"
    rf"(20\d{{2}})-(\d{{2}})-(\d{{2}})|({_B3_M})(?:,?\s*(20\d{{2}}))?)(?!\w)"
)
_CRYPTO_MONTH_RE = re.compile(
    r"\bin\s+(january|february|march|april|may|june|july|august|september|october|november|december)(?:\s+(\d{4}))?(?:\?|\b)",
    re.IGNORECASE,
)
_CRYPTO_MONTHS = {
    "january": 1, "february": 2, "march": 3, "april": 4, "may": 5, "june": 6,
    "july": 7, "august": 8, "september": 9, "october": 10, "november": 11, "december": 12,
}
_B3_UTC_OFFSET_RE = re.compile(r"\b(?:UTC|GMT)\s*([+-])\s*(\d{1,2})(?::(\d{2}))?(?!\w)", re.IGNORECASE)


def b3_extract_tz_tag(*texts: str) -> str:
    offsets: Set[str] = set()
    stripped_parts: List[str] = []
    for raw in texts:
        s = str(raw or "")
        if not s:
            continue
        def _rep_off(m: re.Match[str]) -> str:
            sgn = m.group(1)
            hh = int(m.group(2))
            mm = int(m.group(3) or 0)
            if hh > 14 or mm >= 60:
                offsets.add(f"CONFLICTING_TZ_BAD_OFFSET_{m.group(0).strip()}")
            elif hh == 0 and mm == 0:
                offsets.add("UTC")
            else:
                offsets.add(f"UTC{sgn}{hh:02d}:{mm:02d}")
            return " "
        stripped_parts.append(_B3_UTC_OFFSET_RE.sub(_rep_off, s))
    joined = " ".join(stripped_parts)
    if any(o.startswith("CONFLICTING_TZ") for o in offsets):
        return sorted(offsets)[0]
    sig_tag, _ = extract_timezone_signature(SimpleNamespace(question=joined, event_title="", description=""))
    if sig_tag.startswith("CONFLICTING_TZ"):
        return sig_tag
    if sig_tag != "UNSPECIFIED":
        offsets.add(sig_tag)
    if len(offsets) > 1:
        return "CONFLICTING_TZ_" + "_".join(sorted(offsets))
    if len(offsets) == 1:
        return next(iter(offsets))
    return "UNSPECIFIED"


def _b3_ymd(dm: re.Match[str]) -> Tuple[int, int, int]:
    ms = (dm.group(2) or dm.group(6) or dm.group(11) or "")[:3]
    mo = int(dm.group(9)) if dm.group(9) else next((v for k, v in _CRYPTO_MONTHS.items() if k.startswith(ms)), 0)
    dy = int(dm.group(10) or dm.group(3) or dm.group(5) or 0)
    yr = int(dm.group(8) or dm.group(4) or dm.group(7) or dm.group(12) or 0)
    return mo, dy, yr


def _b3_mask_desc(d: str, y0: int, md0: Tuple[int, int], y1: int, md1: Tuple[int, int], has_cr_txt: bool = False) -> str:
    if "before the end of " in d:
        last_day_m1 = calendar.monthrange(y1, md1[0])[1] if 1 <= md1[0] <= 12 else 31
        d = re.sub(
            rf"\bbefore\s+the\s+end\s+of\s+({_B3_M})(?:,?\s*(20\d{{2}}))?(?!\w)",
            lambda m: " " if (
                next((v for k, v in _CRYPTO_MONTHS.items() if k.startswith(m.group(1)[:3])), 0) == md1[0]
                and int(m.group(2) or 0) in (0, y1)
                and md1[1] >= last_day_m1
                and (md0[1] == 1 or has_cr_txt)
            ) else m.group(0),
            d,
        )
    if "between " in d:
        o: List[str] = []
        p = 0
        tz = r"(?:\s*(?:et|est|edt|pt|pst|pdt|ct|cst|cdt|mt|mst|mdt|utc|gmt|bst|cet|cest))?"
        for mb in re.finditer(r"\bbetween\s+(?:the\s+)?", d):
            if mb.start() < p:
                continue
            d1 = _B3_D_RE.match(d, mb.end())
            ma = re.match(rf"(?:\s*,?\s*0?0[:.]00{tz})?\s+and\s+(?:the\s+)?", d[d1.end():]) if d1 else None
            d2 = _B3_D_RE.match(d, d1.end() + ma.end()) if (d1 and ma) else None
            if d1 and d2 and not d1.group(1) and not d2.group(1):
                m1, dd1, y1d = _b3_ymd(d1)
                m2, dd2, y2d = _b3_ymd(d2)
                if (m1, dd1) == md0 and y1d in (0, y0) and (m2, dd2) == md1 and y2d in (0, y1):
                    me = re.match(rf"(?:\s*,?\s*(?:11[:.]59(?:[:.]59)?\s*p\.?m\.?|23[:.]59(?:[:.]59)?){tz})?", d[d2.end():])
                    o.append(d[p:mb.start()] + " ")
                    p = d2.end() + (me.end() if me else 0)
        d = "".join(o) + d[p:]
    return d


_B3_VULGAR_FRAC_RE = r"[\u00bc-\u00be\u2150-\u215e]"
_B3_ASCII_FRAC_RE = r"(?<!\d/)\b\d+\s*/\s*\d+(?!/\d)"
_B3_MULT_RE = r"\b\d+(?:\.\d+)?\s*(?:x\b|\u00d7)"
_B3_BARE_DEC_LT1_RE = r"(?<![\$\d.])\b0\.\d+\b(?!\s*(?:%|percent(?:age)?|bps?|bp|°|[fc]\b))"
_B3_BAD_QUAL_RE = (
    r"\b(?:payout|payoff|median|pro\s+forma|post[-\s]?split|pre[-\s]?split|vice\s+versa|"
    r"on[-\s]?chain|off[-\s]?chain|backup|consensus|estimated|estimate|implied|forecast\w*|projected|"
    r"preliminar\w*|tentative\w*|provisional\w*|rounded|unrounded|adjusted|unadjusted|diluted|"
    r"after[-\s]?tax|pre[-\s]?tax|ex[-\s]?(?:ante|post)|worldwide|nationwide|statewide|globally|"
    r"offshore|onshore|discretion|waiver|committee|holiday|dividend|spinoff)\b"
)


_B3_FRAC_CENT_FAST_RE = re.compile(r"[\u00bc-\u00be\u2150-\u215e¢]")
_B3_ARROW_DEC_NORM_RE = re.compile(r"^([↑↓])\s*(0\.\d+)$")
_B3_BARRIER_DIR_VETO_RE = re.compile(
    r"\b(?:not|never|no|none|unable|unlikely|impossible|neither|nor|if|unless|except|instead|provided|assuming|"
    r"contingent|subject\s+to|when|whenever|while|whilst|once|fail(?:s|ed|ing)?|without|avoid(?:s|ed|ing)?|"
    r"stay(?:s|ed|ing)?|remain(?:s|ed|ing)?|hold(?:s|ing)?|held|keep(?:s|ing)?|kept|maintain(?:s|ed|ing)?|consecutive(?:ly)?|"
    r"close|closing|closed|settlement(?:\s+price)?|settled?|twap|time-weighted\s+average|average|mean|"
    rf"between|finish(?:es|ed|ing)?|{_B3_END}|final\s+price|ending\s+price|last\s+price|"
    r"after[-\s]*hours|pre[-\s]*market|extended[-\s]*hours|overnight|post[-\s]*market|"
    r"ignored|excluded|omitted|disregarded|half|push(?:es)?|tie[sd]?|draw|nothing|forfeit\w*|cents?|50[\s/-]*50|"
    r"worthless|n/a|unknown|undetermined|invalid|ineligible|disqualif\w*|percent(?:age)?|"
    r"times|twice|thrice|occurrences|instances|duration|sustained|continuously|multiple|"
    r"pay(?:s|ing|ed)?|worth|yield(?:s|ed)?|return(?:s|ed)?|redeem(?:s|ed)?|"
    r"(?:is|are|be|was|were)\s+(?:at\s+or\s+)?(?:above|below|over|under|at))\b"
    rf"|{_B3_ASCII_FRAC_RE}|{_B3_MULT_RE}|{_B3_BARE_DEC_LT1_RE}|{_B3_BAD_QUAL_RE}|¢|{_B3_VULGAR_FRAC_RE}|%|<=|>=|[{_NON_USD_SC_ESC}\u2264\u2265\u2260\u2248\u226e-\u2271]|(?<!°)(?:^|\W)\d+(?:\.\d+)?(?-i:c(?=\W|$))|{_B3_CLK}|[a-z]+n['’]t\b"
)
_B3_FALL_DATE_STRIP_RE = re.compile(
    r"\b(?:this|next|last|in(?:\s+the)?|during(?:\s+the)?|for(?:\s+the)?|by(?:\s+the)?)\s+fall\b|\bfall\s+(?:of\s+)?20\d{2}\b"
)
_B3_Q_COMPOUND_STRIP_RE = re.compile(
    r"(?<=\d),(?=\d{3}\b)|"
    rf"\b{_B3_M}\s+\d{{1,2}}\s*,(?=\s*20\d{{2}}\b)|"
    r"\b[a-z]{2,6}/(?:usd[tc]?|eur|gbp|jpy|cad|chf)\b|"
    r"\bon\s+or\s+(?:before|after)\b|"
    r"(?:\d(?:\.\d+)?\s*[kmbt]?\s*)\bor\s+(?:higher|above|more|greater|lower|below|less)\b(?!\s*(?:than\b|\$?-?\d))"
)
_B3_COMPOUND_SEP_RE = re.compile(r"\b(?:or|and)\b|[,/;&?]")
_B3_DIR_TOUCH_RE = re.compile(r"\b(?:reach(?:es|ed|ing)?|hit(?:s|ting)?|touch(?:es|ed|ing)?|dip(?:s|ped|ping)?|drop(?:s|ped|ping)?)\b")
_B3_DIR_DN_KW_RE = re.compile(r"\b(?:dip(?:s|ped|ping)?|drop(?:s|ped|ping)?|below|under|lower\s+than|less\s+than|fall(?:s)?)\b")
_B3_DIR_UP_KW_RE = re.compile(r"\b(?:above|over|higher\s+than|greater\s+than|more\s+than)\b")
_B3_DIR_STRICT_TOUCH_RE = re.compile(r"\b(?:reach(?:es|ed|ing)?|hit(?:s|ting)?|touch(?:es|ed|ing)?)\b")


@lru_cache(maxsize=4096)
def _b3_parse_barrier_direction_cached(q_raw: str, g_raw: str) -> Optional[str]:
    if _B3_FRAC_CENT_FAST_RE.search(q_raw + " " + g_raw):
        return None
    q = unicodedata.normalize("NFKC", _ZERO_WIDTH_RE.sub("", q_raw)).translate(_DASH_TRANS)
    g = unicodedata.normalize("NFKC", _ZERO_WIDTH_RE.sub("", g_raw)).translate(_DASH_TRANS)
    q_l = q.lower()
    g_l = g.lower()
    g_l_chk = _B3_ARROW_DEC_NORM_RE.sub(r"\1 $\2", g_l.strip())
    qg_l = f"{q_l} {g_l_chk}"
    if _B3_BARRIER_DIR_VETO_RE.search(_B3_UTC_OFFSET_RE.sub("utc", qg_l)):
        return None
    q_clean = _B3_FALL_DATE_STRIP_RE.sub(" ", _b3_canon_official_corp_names(q_l))
    qg_chk = _B3_Q_COMPOUND_STRIP_RE.sub(" ", f"{q_clean.strip().rstrip('?')} {g_l}".replace("s&p", "spx"))
    if _B3_COMPOUND_SEP_RE.search(qg_chk):
        return None
    has_down_marker = "(low)" in qg_l or "↓" in q or "↓" in g or "<" in qg_l or "\u2264" in qg_l
    has_up_marker = "(high)" in qg_l or "↑" in q or "↑" in g or ">" in qg_l or "\u2265" in qg_l
    combined_qgl = f"{q_clean} {g_l}"
    has_touch = bool(_B3_DIR_TOUCH_RE.search(combined_qgl))
    if not (has_touch or has_down_marker or has_up_marker):
        return None
    has_down_kw = bool(_B3_DIR_DN_KW_RE.search(combined_qgl))
    has_up_kw = bool(_B3_DIR_UP_KW_RE.search(combined_qgl))
    exp_dn = has_down_marker or has_down_kw
    exp_up = has_up_marker or has_up_kw
    if exp_dn and exp_up:
        return None
    if exp_dn:
        res_dir = "DOWN"
    elif exp_up:
        res_dir = "UP"
    elif _B3_DIR_STRICT_TOUCH_RE.search(combined_qgl):
        res_dir = "UP"
    else:
        return None
    if not _b3_4field_asset_ok("", q_raw, g_raw):
        return None
    if not _b3_field_tpw_ok(q_raw, field_kind="q", is_close=False, direction=res_dir):
        return None
    if g_raw and not _b3_field_tpw_ok(g_raw, field_kind="gl", is_close=False, direction=res_dir):
        return None
    return res_dir


def b3_parse_barrier_direction(question: str, group_label: str = "") -> Optional[str]:
    return _b3_parse_barrier_direction_cached(str(question or ""), str(group_label or "").strip())


_B3_OFFICIAL_CORP_CANON_SUBS: Tuple[Tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bmicrosoft\s+corporation\b", re.I), "microsoft"),
    (re.compile(r"\bamazon\.com,\s*inc\.?(?=\s|\(|$)", re.I), "amazon"),
    (re.compile(r"\balphabet\s+inc\.?(?=\s|\(|$)", re.I), "alphabet"),
    (re.compile(r"\bmeta\s+platforms,\s*inc\.?(?=\s|\(|$)", re.I), "meta platforms"),
    (re.compile(r"\btesla,\s*inc\.?(?=\s|\(|$)", re.I), "tesla"),
    (re.compile(r"\bnetflix,\s*inc\.?(?=\s|\(|$)", re.I), "netflix"),
    (re.compile(r"\bpalantir\s+technologies\s+inc\.?(?=\s|\(|$)", re.I), "palantir"),
    (re.compile(r"\bopendoor\s+technologies\s+inc\.?(?=\s|\(|$)", re.I), "opendoor"),
    (re.compile(r"\brocket\s+lab\s+usa,\s*inc\.?(?=\s|\(|$)", re.I), "rocket lab"),
    (re.compile(r"\bairbnb,\s*inc\.?(?=\s|\(|$)", re.I), "airbnb"),
    (re.compile(r"\bcoinbase\s+global,\s*inc\.?(?=\s|\(|$)", re.I), "coinbase"),
    (re.compile(r"\brobinhood\s+markets,\s*inc\.?(?=\s|\(|$)", re.I), "robinhood"),
    (re.compile(r"\bmicron\s+technology,\s*inc\.?(?=\s|\(|$)", re.I), "micron"),
)


def _b3_canon_official_corp_names(text: str) -> str:
    s = str(text or "")
    for pat, repl in _B3_OFFICIAL_CORP_CANON_SUBS:
        if pat.search(s):
            s = pat.sub(repl, s)
    return s


_B3_ROW_ASSET_RE = tuple(
    (k, re.compile(rf"\b{p}\b", re.I)) for k, p in (
        ("BTC", "(?:bitcoin|btc)"), ("ETH", "(?:ethereum|eth)"), ("SOL", "(?:solana|sol)"),
        ("XRP", "(?:ripple|xrp)"), ("BNB", r"(?:bnb|binance\s+coin)"), ("DOGE", "(?:dogecoin|doge)"),
        ("HYPE", "(?:hyperliquid|hype)"), ("LINK", "(?:chainlink|link)"), ("ENA", "(?:ethena|ena)"),
        ("GOOGL", "(?:googl|google|alphabet)"),
        ("PLTR", "(?:pltr|palantir)"), ("NVDA", "(?:nvda|nvidia)"), ("AAPL", "(?:aapl|apple)"),
        ("TSLA", "(?:tsla|tesla)"), ("MSFT", "(?:msft|microsoft)"), ("AMZN", "(?:amzn|amazon)"),
        ("META", r"(?:meta\s+platforms|meta\s+stock|meta)"), ("COIN", r"(?:coinbase|(?<!binance\s)coin)"),
        ("HOOD", "(?:robinhood|hood)"), ("NFLX", "(?:netflix|nflx)"), ("QQQ", "qqq"), ("NDX", r"(?:ndx|nasdaq\s*[-]?\s*100)"),
        ("OPEN", r"(?:opendoor|(?<=\()open(?=\)))"), ("RKLB", r"(?:rocket\s+lab|rklb)"),
        ("ABNB", "(?:airbnb|abnb)"), ("MU", r"(?:micron|(?<=\()mu(?=\)))"),
        ("MSTR", "(?:microstrategy|mstr)"), ("EWY", r"(?:south\s+korea\s+etf|ewy)"),
        ("WTI", r"(?:wti|crude\s+oil|brent)"), ("XAU", "(?:gold|xau(?:usd)?)"),
        ("XAG", "(?:silver|xag(?:usd)?)"), ("SPX", r"(?:spx|s&p\s*500)"),
        ("SPY", "spy"), ("NG", r"(?:natural\s+gas|henry\s+hub|(?<=\()ng(?=\)))"),
        ("GAS", r"(?:gasoline|regular\s+gas|gas\s+price)"),
    )
)
_B3_ASSET_CANON_MAP = {
    "XAUUSD": "XAU", "GC": "XAU", "XAGUSD": "XAG", "SI": "XAG",
    "GOOGLE": "GOOGL", "GOOG": "GOOGL",
}
_B3_CANCEL_TRIG_RE = r"(?:cancel(?:l?ed|ing|lation)?|postponed|abandoned|void(?:ed)?|refund(?:ed)?)"
_B3_STRIKE_TAIL_ONLY_RE = r"([0-9]{1,3}(?:,[0-9]{3})+|[0-9]+(?:\.[0-9]+)?)(?:\s*(million|billion|trillion|[kmbt]n?))?(?!,\d|\.\d|\d|[a-zA-Z%])"
_B3_DOLLAR_STRIKE_ALL_RE = re.compile(rf"\$\s*{_B3_STRIKE_TAIL_ONLY_RE}", re.I)
_B3_ANCHOR_STRIKE_ALL_RE = re.compile(rf"(?:↑|↓|>=|<=|>|<|\b(?:reach|hit|touch|dip(?:\s+to)?|drop(?:\s+to)?|above|below|over|under)\b)\s*\$?\s*{_B3_STRIKE_TAIL_ONLY_RE}", re.I)


def _b3_canon_asset(asset: str) -> str:
    a = str(asset or "").strip().upper()
    return _B3_ASSET_CANON_MAP.get(a, a)


_B3_TA_URL_RE = re.compile(r"https?://\S+")
_B3_TA_SP500_SPY_RE = re.compile(r"\bs&p\s*500\s*\(\s*spy\s*\)", re.I)
_B3_TA_CRYPTO_USD_RE = re.compile(r"\b(btc|eth|sol|xrp|doge|bnb|hype)usd[tc]?\b", re.I)
_B3_TA_COINBASE_FEED_RE = re.compile(r"\b(?:per|via|from|on|according\s+to|using)\s+coinbase\b|\bcoinbase\s+(?:exchange|feed|spot|pro|price)\b", re.I)
_B3_TF_UNIT_RE = re.compile(r"\b(?:1m|5m|15m|1h|4h)\b", re.I)
_B3_GL_BAD_MATH_RE = re.compile(r"[\u2260\u2248\u226e-\u2271]")
_B3_GL_CLOSE_ACT_RE = re.compile(r"↑|↓|\(high\)|\(low\)|\b(?:reach|hit|touch|dip|drop|fall|high|low)\b")
_B3_GL_UP_RE = re.compile(r"↑|\(high\)|>=|\u2265|>(?!=)|\b(?:above|over|higher|greater|more|reach|hit|high)\b")
_B3_GL_DN_RE = re.compile(r"↓|\(low\)|<=|\u2264|<(?!=)|\b(?:below|under|lower|less|dip|drop|fall|low)\b")


@lru_cache(maxsize=4096)
def _b3_text_assets_cached(text: str) -> FrozenSet[str]:
    s = _B3_TA_URL_RE.sub(" ", text)
    s = _B3_TA_SP500_SPY_RE.sub(" spy ", s)
    s = _B3_TA_CRYPTO_USD_RE.sub(r"\1", s)
    s = _B3_TA_COINBASE_FEED_RE.sub(" ", s)
    return frozenset(_b3_canon_asset(sym) for sym, pat in _B3_ROW_ASSET_RE if pat.search(s))


def _b3_text_assets(text: str) -> Set[str]:
    return set(_b3_text_assets_cached(str(text or "")))


def _b3_4field_asset_ok(expected_asset: str, *fields: str) -> bool:
    exp = _b3_canon_asset(expected_asset)
    found_all: Set[str] = set()
    for fld in fields:
        if not fld:
            continue
        f_a = _b3_text_assets_cached(str(fld))
        if exp and any(a != exp for a in f_a):
            return False
        found_all.update(f_a)
    if not exp and len(found_all) > 1:
        return False
    return True


def _b3_extract_all_strikes(text: str, *, include_bare: bool = False) -> List[float]:
    s = str(text or "")
    vals: List[float] = []
    for pat in (_B3_DOLLAR_STRIKE_ALL_RE, _B3_ANCHOR_STRIKE_ALL_RE):
        for m in pat.finditer(s):
            try:
                v = float(m.group(1).replace(",", ""))
                if m.group(2):
                    v *= _B3_STRIKE_MULTS.get(m.group(2).lower(), 1.0)
                if math.isfinite(v) and v > 0.0:
                    vals.append(v)
            except Exception:
                pass
    if include_bare:
        s_b = _B3_CLK_FIND_RE.sub(" ", _B3_D_RE.sub(" ", s))
        s_b = _B3_TF_UNIT_RE.sub(" ", s_b)
        for m in _B3_SIG_NUM_RE.finditer(s_b):
            try:
                v = float(m.group(1).replace(",", ""))
                if m.group(2):
                    v *= _B3_STRIKE_MULTS.get(m.group(2).lower(), 1.0)
                if math.isfinite(v) and v > 0.0:
                    vals.append(v)
            except Exception:
                pass
    return vals


def _b3_q_gl_strike_dir_ok(q_str: str, gl_str: str, r_k: float, r_dir: str, *, is_close: bool = False) -> bool:
    if not (math.isfinite(r_k) and r_k > 0.0):
        return False
    tol = max(1e-6, r_k * 1e-6)
    if q_str:
        q_ks = _b3_extract_all_strikes(q_str, include_bare=False)
        if not q_ks or any(abs(kv - r_k) > tol for kv in q_ks):
            return False
    gl_clean = str(gl_str or "").strip()
    if gl_clean:
        gl_ks = _b3_extract_all_strikes(gl_clean, include_bare=True)
        if gl_ks and any(abs(kv - r_k) > tol for kv in gl_ks):
            return False
        gl_l = unicodedata.normalize("NFKC", _ZERO_WIDTH_RE.sub("", gl_clean)).translate(_DASH_TRANS).lower()
        if _B3_GL_BAD_MATH_RE.search(gl_l):
            return False
        if is_close and _B3_GL_CLOSE_ACT_RE.search(gl_l):
            return False
        gl_up = bool(_B3_GL_UP_RE.search(gl_l))
        gl_dn = bool(_B3_GL_DN_RE.search(gl_l))
        if gl_up and gl_dn:
            return False
        if gl_up and r_dir != "UP":
            return False
        if gl_dn and r_dir != "DOWN":
            return False
    return True


def _b3_infer_row_asset(q: Mapping[str, Any]) -> str:
    txt = f"{q.get('question') or ''} {q.get('series_slug') or ''}".strip()
    if not txt:
        return ""
    return next((_b3_canon_asset(sym) for sym, pat in _B3_ROW_ASSET_RE if pat.search(txt)), "")


_B3_CANON_SUBJ_RE = r"(?:(?:(?:this|the)\s+)?(?:market|event|game|match)\s+(?:is\s+)?)"
_B3_RES_VB_RE = r"(?:resolv(?:e|es|ed)|settl(?:e|es|ed)|count(?:s|ed)?)\s+(?:(?:to|as|at)\s+)?"
_B3_CANON_OUT_RE = r"(?:50[\s/-]*50|0\.50|['\"]?(?:yes|no)['\"]?)"


_B3_CANON_CANCEL_OUT_RE = r"(?:50[\s/-]*50|0\.50|['\"]?(?:yes|no)['\"]?)"
_B3_ASSET_WHITELIST_WORDS = frozenset({
    "btc", "bitcoin", "eth", "ethereum", "sol", "solana", "xrp", "ripple", "bnb", "doge", "dogecoin",
    "hype", "hyperliquid", "link", "chainlink", "ena", "ethena", "googl", "google", "alphabet", "pltr", "palantir", "nvda", "nvidia",
    "aapl", "apple", "tsla", "tesla", "msft", "microsoft", "amzn", "amazon", "meta", "platforms", "stock",
    "coin", "coinbase", "hood", "robinhood", "nflx", "netflix", "qqq", "ndx", "nasdaq",
    "open", "opendoor", "rklb", "rocket", "lab", "abnb", "airbnb", "mu", "micron", "mstr", "microstrategy",
    "ewy", "south", "korea", "etf",
    "wti", "crude", "oil", "brent", "xau", "xauusd", "gold", "xag", "xagusd", "silver", "spx", "spy",
    "ng", "natural", "gas", "henry", "hub", "gasoline",
})
_B3_WHITELIST_BASE_WORDS = _B3_ASSET_WHITELIST_WORDS | frozenset({
    "the", "this", "market", "resolves", "resolved", "resolve", "will", "to", "as", "yes", "if", "any",
    "official", "pyth", "network", "binance", "nyse", "cme", "reuters", "bloomberg",
    "btcusdt", "ethusdt", "solusdt", "xrpusdt", "dogeusdt", "bnbusdt", "hypeusdt", "linkusdt", "enausdt",
    "regular", "trading", "hours", "session", "feed", "spot", "1m", "candle",
    "high", "low", "intraday", "reaches", "hits", "touches", "dips", "drops", "target", "price", "prices",
    "from", "creation", "of", "on", "in", "at", "via", "per", "using", "based", "according",
    "resolution", "source", "is", "it", "a", "an", "for", "during", "through", "thru", "by", "until",
    "url", "k",
    "et", "est", "edt", "pt", "pst", "pdt", "ct", "cst", "cdt", "mt", "mst", "mdt",
    "utc", "gmt", "cet", "cest", "eet", "bst", "jst", "hkt", "kst", "sgt", "aet",
})
_B3_WHITELIST_CLOSE_EXTRA = frozenset({
    "close", "closes", "closing", "above", "below", "over", "under", "greater", "higher", "more", "less", "lower", "than",
})
_B3_Q_TOUCH_WORDS = frozenset({"what", "reach", "hit", "touch", "dip", "drop", "fall"})
_B3_Q_UP_COMP_WORDS = frozenset({"above", "over", "greater", "higher", "more", "than"})
_B3_Q_DN_COMP_WORDS = frozenset({"below", "under", "less", "lower", "than"})
_B3_TITLE_WHITELIST_WORDS = _B3_WHITELIST_BASE_WORDS | _B3_WHITELIST_CLOSE_EXTRA | _B3_Q_TOUCH_WORDS | frozenset({
    "weekly", "monthly", "daily", "multi", "strikes", "strike",
})


_B3_TPW_SP500_SPY_RE = re.compile(r"\bs&p\s*500\s*\(\s*spy\s*\)")
_B3_TPW_SP500_SPX_RE = re.compile(r"\bs&p\s*500\b|\bs&p\b")
_B3_TPW_NASDAQ_RE = re.compile(r"\bnasdaq\s*[-]?\s*100\b")
_B3_TPW_UNDERSCORE_RE = re.compile(r"\s*_{2,}\s*")
_B3_TPW_WEEK_OF_RE = re.compile(rf"\bweek\s+of\s+{_B3_M}\s+\d{{1,2}}(?:,?\s*20\d{{2}})?\b")
_B3_TPW_BAD_SYM_RE = re.compile(
    rf"[{_NON_USD_SC_ESC}%\u2260\u2248\u226e-\u2271]|(?<!°)(?:^|\W)\d+(?:\.\d+)?(?-i:c(?=\W|$))|{_B3_ASCII_FRAC_RE}|{_B3_MULT_RE}|[a-z]+n['’]t\b"
)
_B3_TPW_Q_FALL1_RE = re.compile(r"(\b(?:this|next|last|in(?:\s+the)?|during(?:\s+the)?|for(?:\s+the)?|by(?:\s+the)?))\s+fall\b")
_B3_TPW_Q_FALL2_RE = re.compile(r"\bfall\s+(?:of\s+)?(?=20\d{2}\b)")
_B3_TPW_PAREN_INNER_RE = re.compile(r"\(([^()]*)\)")
_B3_TPW_HAS_DIGIT_RE = re.compile(r"\d")
_B3_TPW_WORD_TOK_RE = re.compile(r"[a-z0-9']+")
_B3_TPW_PAREN_STRIPS_RE = re.compile(r"\([^()]*\)")
_B3_TPW_ANY_PAREN_RE = re.compile(r"[()]")
_B3_TPW_CLOSE_ACT_RE = re.compile(r"↑|↓|\(high\)|\(low\)|\b(?:hit(?:s|ting)?|reach(?:es|ed|ing)?|touch(?:es|ed|ing)?|dip(?:s|ped|ping)?|drop(?:s|ped|ping)?|fall(?:s|ing)?|high|low)\b")
_B3_TPW_LT_BAD_RE = re.compile(r"<=|\u2264|<(?!=)|\b(?:below|under|lower|less)\b")
_B3_TPW_GT_BAD_RE = re.compile(r">=|\u2265|>(?!=)|\b(?:above|over|higher|greater|more)\b")
_B3_TPW_CMP_EQ_RE = re.compile(r"<=|>=|\u2264|\u2265")
_B3_TPW_EV_DESC_CLOSE_WORDS_RE = re.compile(r"\b(?:above|below|over|under|higher|greater|more|lower|less|clos(?:e|es|ed|ing)|settled?|settlement)\b|[><=\u2264\u2265]")
_B3_TPW_HIT_UP_BAD_RE = re.compile(r"↓|\(low\)|<=|\u2264|<(?!=)|\b(?:dip(?:s|ped|ping)?|drop(?:s|ped|ping)?|fall(?:s|ing)?|low|below|under|lower|less)\b")
_B3_TPW_HIT_DN_BAD_RE = re.compile(r"↑|\(high\)|>=|\u2265|>(?!=)|\b(?:high|above|over|higher|greater|more)\b")
_B3_TPW_REACH_RE = re.compile(r"\breach(?:es|ed|ing)?\b")
_B3_TPW_SESS_OF_RE = re.compile(r"\b(?:during\s+(?:a\s+)?)?trading\s+session\s+of\b")
_B3_TPW_BEFORE_END_RE = re.compile(rf"\bbefore\s+the\s+end\s+of\s+{_B3_M}(?:,?\s*20\d{{2}})?(?!\w)")
_B3_TPW_BETWEEN_DATES_RE = re.compile(
    rf"\bbetween\s+(?:the\s+)?{_B3_M}\s+\d{{1,2}}(?:st|nd|rd|th)?(?:,?\s*20\d{{2}})?(?:\s*,?\s*\d{{1,2}}[:.]\d{{2}}(?:\s*[ap]\.?m\.?)?)?\s+and\s+(?:the\s+)?{_B3_M}\s+\d{{1,2}}(?:st|nd|rd|th)?(?:,?\s*20\d{{2}})?(?:\s*,?\s*\d{{1,2}}[:.]\d{{2}}(?:\s*[ap]\.?m\.?)?)?"
)
_B3_TPW_IN_YEAR_RE = re.compile(r"\b(?:in|for|by|of|during|throughout)\s+20\d{2}\b")
_B3_TPW_NON_MAY_MONTHS_RE = re.compile(r"\b(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|jun(?:e)?|jul(?:y)?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?\b")
_B3_TPW_OF_MAY_RE = re.compile(r"(?<=\bof\s)may\b")
_B3_TPW_TRAILING_CAP_MAY_RE = re.compile(r"(?<!^)(?-i:\bMay\b)\s*$")
_B3_TPW_TRAILING_MAY_RE = re.compile(r"\bmay\b\s*$")
_B3_TPW_ON_OR_RE = re.compile(r"\bon\s+or\s+(?:before|after)\b")
_B3_TPW_COMMA_FX_STRIP_RE = re.compile(r"(?<=\d),(?=\d{3}\b)|\b[a-z]{2,6}/(?:usd[tc]?|eur|gbp|jpy|cad|chf)\b")
_B3_TPW_EV_BAD_CHAR_RE = re.compile(r"[↑↓><=!\u2264\u2265]|\.(?!\d)|(?<!\d)\.")
_B3_TPW_EV_BAD_DEC_RE = re.compile(r"\$|(?<![\$\d.])\b0\.\d+\b")
_B3_TPW_PAREN_HL_RE = re.compile(r"\((?:high|low)\)")
_B3_TPW_GL_BODY_RE = re.compile(
    r"^(?:(↑|↓)|(?:>=|\u2265|<=|\u2264|>|<))?\s*(\$?)\s*([0-9]{1,3}(?:,[0-9]{3})+|[0-9]+(?:\.[0-9]+)?)(?:\s*(million|billion|trillion|[kmbt]n?))?$"
)
_B3_TPW_Q_STRIKE_RE = re.compile(
    r"(\b(?:reach(?:es|ed|ing)?|hit(?:s|ting)?|touch(?:es|ed|ing)?|dip(?:s|ped|ping)?(?:\s+to)?|drop(?:s|ped|ping)?(?:\s+to)?|above|below|over|under|greater\s+than|higher\s+than|more\s+than|less\s+than|lower\s+than)\b\s*|↑|↓|>=|\u2265|<=|\u2264|>|<)?(\$?)\s*([0-9]{1,3}(?:,[0-9]{3})+|[0-9]+(?:\.[0-9]+)?)(?:\s*(million|billion|trillion|[kmbt]n?))?(?![\w.])"
)
_B3_TPW_SENT_SPLIT_RE = re.compile(r"\.(?!\d)|[;\n!?]+")
_B3_TPW_VOID_REFUND_RE = re.compile(
    rf"^(?:(?:if|when|in\s+the\s+event\s+(?:that|of))\s+)?{_B3_CANON_SUBJ_RE}?{_B3_CANCEL_TRIG_RE}(?:\s+(?:and|or)\s+{_B3_CANCEL_TRIG_RE})?\s*,?\s*"
    r"(?:(?:this|the)\s+market\s+)?(?:will\s+)?(?:void\s+and\s+refund(?:\s+all\s+shares)?|all\s+shares\s+(?:will\s+)?(?:be\s+refunded|return\s+cost))\b"
)
_B3_TPW_SPACE_COMMA_RE = re.compile(r"[\s,]+")
_B3_TPW_CANCEL_OUT_1_RE = re.compile(
    rf"^(?:(?:if|when|in\s+the\s+event\s+(?:that|of))\s+)?{_B3_CANON_SUBJ_RE}?{_B3_CANCEL_TRIG_RE}(?:\s+markets?)?(?:\s+(?:and|or)\s+{_B3_CANCEL_TRIG_RE})?\s*,?\s*"
    rf"(?:(?:this|the)\s+(?:market|event)\s+)?(?:will\s+)?{_B3_RES_VB_RE}{_B3_CANON_CANCEL_OUT_RE}\b"
)
_B3_TPW_CANCEL_OUT_2_RE = re.compile(
    rf"^(?:(?:this|the)\s+(?:market|event)\s+)?(?:will\s+)?{_B3_RES_VB_RE}{_B3_CANON_CANCEL_OUT_RE}\s+(?:if|when)\s+{_B3_CANON_SUBJ_RE}?{_B3_CANCEL_TRIG_RE}(?:\s+or\s+{_B3_CANCEL_TRIG_RE})?\b"
)
_B3_TPW_DESC_K_CLOSE_RE = re.compile(
    r"\b(reaches|hits|touches|dips\s+to|drops\s+to|above|below|over|under|greater\s+than|higher\s+than|more\s+than|less\s+than|lower\s+than)\s+(\$?)\s*([0-9]{1,3}(?:,[0-9]{3})+|[0-9]+(?:\.[0-9]+)?)(?:\s*(million|billion|trillion|[kmbt]n?))?\b"
)
_B3_TPW_DESC_K_HIT_RE = re.compile(
    r"\b(reaches|hits|touches|dips\s+to|drops\s+to)\s+(\$?)\s*([0-9]{1,3}(?:,[0-9]{3})+|[0-9]+(?:\.[0-9]+)?)(?:\s*(million|billion|trillion|[kmbt]n?))?\b"
)
_B3_TPW_1MIN_RE = re.compile(r"\b1[\s-]+minute\s+(?=(?:candle|bar|close|high|low)\b)")
_B3_TPW_PAIR_RE = re.compile(r"\b[a-z]{2,6}/(?:usd[tc]?|eur|gbp|jpy|cad|chf)\b")
_B3_TPW_DESC_BAD_CHAR_RE = re.compile(r"[%¢$\u00bc-\u00be\u2150-\u215e/<>=!&|~±\u2264\u2265\u2260\u2248]")
_B3_TPW_WORK_BAD_CHAR_RE = re.compile(r"[%¢$\u00bc-\u00be\u2150-\u215e/<>=!&|~±↑↓\u2264\u2265\u2260\u2248]")


@lru_cache(maxsize=4096)
def _b3_field_tpw_ok_cached(
    raw_s: str,
    field_kind: str,
    is_close: bool,
    dir_u: str,
    expected_strike: Optional[float],
    y0: int,
    md0: Tuple[int, int],
    y1: int,
    md1: Tuple[int, int],
    has_cr_txt: bool,
) -> bool:
    if not raw_s:
        return True
    if _B3_FRAC_CENT_FAST_RE.search(raw_s):
        return False
    s_norm = unicodedata.normalize("NFKC", _ZERO_WIDTH_RE.sub("", raw_s)).translate(_DASH_TRANS)
    s_l = _b3_canon_official_corp_names(s_norm.lower())
    s_no_url = _B3_TA_URL_RE.sub(" url ", s_l)
    s_no_url = _B3_TPW_SP500_SPY_RE.sub(" spy ", s_no_url)
    s_no_url = _B3_TPW_SP500_SPX_RE.sub(" spx ", s_no_url)
    s_no_url = _B3_TPW_NASDAQ_RE.sub(" ndx ", s_no_url)
    if field_kind == "ev" and is_close:
        s_no_url = _B3_TPW_UNDERSCORE_RE.sub(" ", s_no_url)
    if field_kind in ("q", "ev") and not is_close:
        s_no_url = _B3_TPW_WEEK_OF_RE.sub(" ", s_no_url)
    if _B3_TPW_BAD_SYM_RE.search(s_no_url):
        return False
    if field_kind == "q" and not is_close:
        s_no_url = _B3_TPW_Q_FALL1_RE.sub(r"\1", s_no_url)
        s_no_url = _B3_TPW_Q_FALL2_RE.sub(" ", s_no_url)
    if "(" in s_no_url or ")" in s_no_url:
        for pm in _B3_TPW_PAREN_INNER_RE.finditer(s_no_url):
            pin = pm.group(1).strip()
            if pin == "high" and field_kind in ("q", "gl") and not is_close and dir_u != "DOWN":
                continue
            if pin == "low" and field_kind in ("q", "gl") and not is_close and dir_u != "UP":
                continue
            if field_kind in ("q", "ev") and pin and not _B3_TPW_HAS_DIGIT_RE.search(pin) and (_b3_text_assets_cached(pin) or pin in {"ng", "open", "mu"}):
                ptoks = _B3_TPW_WORD_TOK_RE.findall(pin)
                if ptoks and all(t in _B3_ASSET_WHITELIST_WORDS for t in ptoks):
                    continue
            return False
        if _B3_TPW_ANY_PAREN_RE.search(_B3_TPW_PAREN_STRIPS_RE.sub(" ", s_no_url)):
            return False
    if is_close:
        if _B3_TPW_CLOSE_ACT_RE.search(s_no_url):
            return False
        if dir_u == "UP" and _B3_TPW_LT_BAD_RE.search(s_no_url):
            return False
        if dir_u == "DOWN" and _B3_TPW_GT_BAD_RE.search(s_no_url):
            return False
    else:
        if _B3_TPW_CMP_EQ_RE.search(s_no_url):
            return False
        if field_kind in ("ev", "desc") and _B3_TPW_EV_DESC_CLOSE_WORDS_RE.search(s_no_url):
            return False
        if dir_u == "UP" and _B3_TPW_HIT_UP_BAD_RE.search(s_no_url):
            return False
        if dir_u == "DOWN" and _B3_TPW_HIT_DN_BAD_RE.search(s_no_url):
            return False
        if dir_u == "DOWN" and field_kind == "ev" and _B3_TPW_REACH_RE.search(s_no_url):
            return False
    work = _B3_UTC_OFFSET_RE.sub("utc", s_no_url)
    for mc in _B3_CLK_FIND_RE.finditer(work):
        t_s = (mc.group("t") or mc.group("t2") or mc.group("t3") or "").strip()
        if not t_s:
            continue
        if is_close:
            if not _B3_CLOSE_CLK_OK_RE.match(t_s):
                return False
        elif not _B3_EOD_ONLY_RE.match(t_s):
            return False
    work = _B3_TPW_SESS_OF_RE.sub("in", work)
    if field_kind == "q" and not is_close:
        work = _B3_TPW_BEFORE_END_RE.sub(" ", work)
    if field_kind == "desc":
        if y1 and md1[0]:
            work = _b3_mask_desc(work, y0, md0, y1, md1, has_cr_txt=has_cr_txt)
        else:
            work = _B3_TPW_BEFORE_END_RE.sub(" ", work)
            work = _B3_TPW_BETWEEN_DATES_RE.sub(" ", work)
    work = _B3_EOD_TAIL_RE.sub(" ", work)
    work = _B3_CLK_FIND_RE.sub(" ", work)
    work = _B3_D_RE.sub(lambda dm: " " if (dm.group(1) or dm.group(8) or dm.group(9) or dm.group(12) or dm.group(11) != "may") else dm.group(0), work)
    work = _B3_TPW_IN_YEAR_RE.sub(" ", work)
    work = _B3_TPW_NON_MAY_MONTHS_RE.sub(" ", work)
    work = _B3_TPW_OF_MAY_RE.sub(" ", work)
    if field_kind == "ev" and _B3_TPW_TRAILING_CAP_MAY_RE.search(s_norm):
        work = _B3_TPW_TRAILING_MAY_RE.sub(" ", work)
    work = _B3_TPW_ON_OR_RE.sub(" ", work)

    def _check_strike_val(num_s: str, mult_s: str) -> bool:
        try:
            v = float(num_s.replace(",", ""))
            if mult_s:
                v *= _B3_STRIKE_MULTS.get(mult_s.lower(), 1.0)
            if not (math.isfinite(v) and v > 0.0):
                return False
            if expected_strike is not None and math.isfinite(expected_strike) and expected_strike > 0.0:
                tol = max(1e-6, expected_strike * 1e-4)
                return abs(v - expected_strike) <= tol
            return True
        except Exception:
            return False

    if field_kind in ("q", "ev"):
        t_raw_chk = work.strip().rstrip("?")
        t_chk = _B3_TPW_COMMA_FX_STRIP_RE.sub(" ", t_raw_chk)
        if _B3_COMPOUND_SEP_RE.search(t_chk):
            return False
    if field_kind == "ev":
        if _B3_TPW_EV_BAD_CHAR_RE.search(work.strip().rstrip("?")):
            return False
        if _B3_TPW_EV_BAD_DEC_RE.search(work):
            return False
    elif field_kind == "gl":
        gl_body = _B3_TPW_PAREN_HL_RE.sub(" ", work).strip()
        if gl_body:
            m_gl = _B3_TPW_GL_BODY_RE.match(gl_body)
            if m_gl:
                if not _check_strike_val(m_gl.group(3), m_gl.group(4) or ""):
                    return False
                if float(m_gl.group(3).replace(",", "")) < 1.0 and not (m_gl.group(2) or m_gl.group(1)):
                    return False
                work = " "
    elif field_kind == "q":
        q_strikes_seen: List[float] = []
        def _rep_q_strike(m: re.Match[str]) -> str:
            prefix = m.group(1) or ""
            has_dlr = bool(m.group(2))
            num_s = m.group(3)
            mult_s = m.group(4) or ""
            try:
                v_raw = float(num_s.replace(",", ""))
            except Exception:
                return m.group(0)
            if v_raw < 1.0 and not has_dlr:
                return m.group(0)
            if not _check_strike_val(num_s, mult_s):
                return m.group(0)
            v_eff = v_raw * (_B3_STRIKE_MULTS.get(mult_s.lower(), 1.0) if mult_s else 1.0)
            q_strikes_seen.append(v_eff)
            return f"{prefix} k "
        work = _B3_TPW_Q_STRIKE_RE.sub(
            lambda mm: _rep_q_strike(mm) if (mm.group(1) or mm.group(2)) else mm.group(0),
            work,
        )
        if len(q_strikes_seen) > 1 and any(abs(s0 - q_strikes_seen[0]) > max(1e-6, q_strikes_seen[0] * 1e-4) for s0 in q_strikes_seen):
            return False
    elif field_kind == "desc":
        allowed_desc = _B3_WHITELIST_BASE_WORDS | (_B3_WHITELIST_CLOSE_EXTRA if is_close else frozenset())
        desc_k_pat = _B3_TPW_DESC_K_CLOSE_RE if is_close else _B3_TPW_DESC_K_HIT_RE
        for sent in _B3_TPW_SENT_SPLIT_RE.split(work):
            s = sent.strip()
            if not s:
                continue
            s_vr = _B3_TPW_VOID_REFUND_RE.sub(" ", s)
            if s_vr != s:
                if not _B3_TPW_SPACE_COMMA_RE.sub("", s_vr):
                    continue
                return False
            s_cx = _B3_TPW_CANCEL_OUT_1_RE.sub(" ", s)
            s_cx = _B3_TPW_CANCEL_OUT_2_RE.sub(" ", s_cx)
            if s_cx != s:
                if not _B3_TPW_SPACE_COMMA_RE.sub("", s_cx):
                    continue
                return False
            def _rep_desc_k(mm: re.Match[str]) -> str:
                if not _check_strike_val(mm.group(3), mm.group(4) or ""):
                    return mm.group(0)
                if float(mm.group(3).replace(",", "")) < 1.0 and not mm.group(2):
                    return mm.group(0)
                return f"{mm.group(1)} k "
            s_chk = desc_k_pat.sub(_rep_desc_k, s)
            s_chk = _B3_TPW_1MIN_RE.sub(" 1m ", s_chk)
            s_chk = _B3_TPW_PAIR_RE.sub(" ", s_chk)
            if _B3_TPW_DESC_BAD_CHAR_RE.search(s_chk):
                return False
            for tok in _B3_TPW_WORD_TOK_RE.findall(s_chk):
                if tok not in allowed_desc:
                    return False
        return True

    work = _B3_TPW_PAIR_RE.sub(" ", work)
    work = _B3_TPW_PAREN_HL_RE.sub(" ", work)
    work = _B3_TPW_PAREN_STRIPS_RE.sub(lambda mm: " " + mm.group(0)[1:-1] + " ", work)
    if _B3_TPW_WORK_BAD_CHAR_RE.search(work):
        return False
    if field_kind == "q":
        allowed_q = _B3_WHITELIST_BASE_WORDS | _B3_Q_TOUCH_WORDS | (_B3_WHITELIST_CLOSE_EXTRA if is_close else (_B3_Q_UP_COMP_WORDS if dir_u == "UP" else (_B3_Q_DN_COMP_WORDS if dir_u == "DOWN" else frozenset())))
    else:
        allowed_q = _B3_TITLE_WHITELIST_WORDS
    for tok in _B3_TPW_WORD_TOK_RE.findall(work):
        if tok not in allowed_q:
            return False
    return True


def _b3_field_tpw_ok(
    raw_text: str,
    *,
    field_kind: str,
    is_close: bool = False,
    direction: str = "",
    expected_strike: Optional[float] = None,
    y0: int = 0,
    md0: Tuple[int, int] = (0, 0),
    y1: int = 0,
    md1: Tuple[int, int] = (0, 0),
    has_cr_txt: bool = False,
) -> bool:
    return _b3_field_tpw_ok_cached(
        str(raw_text or "").strip(),
        field_kind,
        bool(is_close),
        str(direction or "").upper(),
        expected_strike,
        int(y0),
        (int(md0[0]), int(md0[1])),
        int(y1),
        (int(md1[0]), int(md1[1])),
        bool(has_cr_txt),
    )


_B3_PM_BINANCE_ASSET_TOK = r"(?:bitcoin|btc|ethereum|eth|solana|sol|ripple|xrp|bnb|binance\s+coin|dogecoin|doge|hyperliquid|hype|chainlink|link|ethena|ena)"
_B3_PM_BINANCE_PAIR_TOK = r"(?:btc|eth|sol|xrp|bnb|doge|hype|link|ena)/?usdt"


_B3_SPACE_COLLAPSE_RE = re.compile(r"\s+")
_B3_1M_CANDLE_TEST_RE = re.compile(r"\b1[\s-]+minute\s+candle\b")
_B3_BINANCE_ASSET_PAIR_PAT = rf"(?:{_B3_PM_BINANCE_ASSET_TOK}\s*\({_B3_PM_BINANCE_PAIR_TOK}\)|{_B3_PM_BINANCE_PAIR_TOK})"
_B3_BINANCE_WIN_PAT = (
    r"(?:"
    r"(?:between|from)\s+the\s+creation\s+of\s+this\s+market\s+(?:through|and|to)\s+"
    r"11:59\s*pm\s+et\s+on\s+the\s+last\s+day\s+of\s+the\s+(?:year|month|week)\s+specified\s+in\s+the\s+title"
    r"|during\s+the\s+month\s+specified\s+in\s+the\s+title\s*\(\s*from\s+(?:00:00|12:00)\s*am\s+et\s+on\s+the\s+first\s+day\s+to\s+11:59\s*pm\s+et\s+on\s+the\s+last(?:\s+day)?\s*\),?"
    r"|on\s+the\s+date\s+specified\s+in\s+the\s+title,?\s+between\s+(?:00:00|12:00)\s*am\s+et\s+and\s+11:59\s*pm\s+et"
    r")"
)


def _build_b3_binance_norm_spec(dir_u: str) -> Dict[str, Any]:
    hl_word = "high" if dir_u == "UP" else "low"
    cmp_phrase = (
        r"equal\s+to\s+or\s+(?:greater|higher)\s+than"
        if dir_u == "UP"
        else r"equal\s+to\s+or\s+(?:less|lower)\s+than"
    )
    s1_single = re.compile(
        rf'this\s+market\s+will\s+(?:immediately\s+)?resolve\s+to\s+"?yes"?\s+if\s+any\s+binance\s+1[\s-]+minute\s+candle\s+for\s+{_B3_BINANCE_ASSET_PAIR_PAT}\s+'
        rf'{_B3_BINANCE_WIN_PAT}\s+has\s+a\s+final\s+"?{hl_word}"?\s+price\s+{cmp_phrase}\s+the\s+price\s+specified\s+in\s+the\s+title\.',
        re.IGNORECASE,
    )
    s1_dual = re.compile(
        rf'this\s+market\s+will\s+(?:immediately\s+)?resolve\s+to\s+"?yes"?\s+if\s+any\s+binance\s+1[\s-]+minute\s+candle\s+for\s+{_B3_BINANCE_ASSET_PAIR_PAT}\s+'
        rf'{_B3_BINANCE_WIN_PAT}\s+has\s+a\s+final\s+"?high"?\s+or\s+"?low"?\s+price\s+equal\s+to\s+or\s+beyond\s*\(\s*above\s+for\s+↑\s+high\s+prices,\s+below\s+for\s+↓\s+low\s+prices\s*\)\s+the\s+listed\s+price\.',
        re.IGNORECASE,
    )
    def _body_pats(res_hl_pat: str) -> Tuple[re.Pattern[str], ...]:
        return tuple(
            re.compile(p, re.IGNORECASE)
            for p in (
                r'otherwise,\s+(?:this|the)\s+market\s+will\s+resolve\s+to\s+"?no\.?"?\.?',
                r"price\s+action\s+before\s+this\s+market's\s+creation\s+will\s+not\s+be\s+considered\.",
                rf'the\s+resolution\s+source\s+for\s+this\s+market\s+is\s+binance,\s+specifically\s+the\s+{_B3_PM_BINANCE_PAIR_TOK}\s+{res_hl_pat}\s+prices\s+available\s+at:?\s+https?://www\.binance\.com/\S+\s*,?\s+with\s+the\s+chart\s+settings\s+on\s+"?1m"?\s+(?:for\s+one\s*-\s*minute\s+candles|\(\s*one\s*-\s*minute\s+candles\s*\)|candles)\s+selected\s+on\s+the\s+top\s+bar\.',
                rf"please\s+note\s+that\s+the\s+outcome\s+of\s+this\s+market\s+depends\s+solely\s+on\s+the\s+price\s+data\s+from\s+the\s+binance\s+{_B3_PM_BINANCE_PAIR_TOK}\s+trading\s+pair\.",
                r"prices\s+from\s+other\s+exchanges,\s+different\s+trading\s+pairs,\s+or\s+spot\s+markets\s+will\s+not\s+be\s+considered\s+for\s+the\s+resolution\s+of\s+this\s+market\.",
            )
        )
    return {
        "hl_word": hl_word,
        "s1_single": s1_single,
        "s1_dual": s1_dual,
        "pats_single": _body_pats(rf'"?{hl_word}"?'),
        "pats_dual": _body_pats(r'"?high"?\s+and\s+"?low"?'),
    }


_B3_BINANCE_NORM_SPECS = {
    "UP": _build_b3_binance_norm_spec("UP"),
    "DOWN": _build_b3_binance_norm_spec("DOWN"),
}
_B3_BINANCE_ECHO_RE = re.compile(
    rf"what\s+price\s+will\s+{_B3_PM_BINANCE_ASSET_TOK}\s+hit\s+(on|in)\s+({_B3_M})(?:\s+(\d{{1,2}}))?(?:,?\s*(20\d{{2}}))?\??",
    re.IGNORECASE,
)


def _b3_normalize_polymarket_binance_hit_desc(
    desc_raw: str,
    *,
    direction: str,
    is_close: bool = False,
    y1: int = 0,
    md1: Tuple[int, int] = (0, 0),
) -> str:
    """
    Strictly normalizes Polymarket's verbatim official 3-paragraph Binance 1-minute Hit-Price
    resolution boilerplate (Daily `on <Date>`, Monthly `in <Month>`, Yearly `in <YYYY>`) into
    canonical tokens so `_b3_window_dates_valid` and `_b3_has_bad_desc_or_title_clause` admit
    genuine live Hit-Price markets while preserving 100% fail-closed rejection on ANY extra,
    modified, direction-mismatched, date-mismatched, or adversarial clause.
    """
    if is_close or not desc_raw:
        return desc_raw
    dir_u = str(direction or "").upper()
    if dir_u not in _B3_BINANCE_NORM_SPECS:
        return desc_raw
    s = unicodedata.normalize("NFKC", _ZERO_WIDTH_RE.sub("", str(desc_raw))).translate(_DASH_TRANS)
    s = s.replace("\u201c", '"').replace("\u201d", '"').replace("\u2018", "'").replace("\u2019", "'")
    s_l = _B3_SPACE_COLLAPSE_RE.sub(" ", s.lower()).strip()
    if "binance" not in s_l or not _B3_1M_CANDLE_TEST_RE.search(s_l):
        return desc_raw
    spec = _B3_BINANCE_NORM_SPECS[dir_u]
    hl_word = spec["hl_word"]
    matched_dual = False
    if spec["s1_single"].search(s_l):
        out = spec["s1_single"].sub(f"this market resolves yes if any binance 1m candle {hl_word} reaches target price in et.", s_l, count=1)
    elif spec["s1_dual"].search(s_l):
        matched_dual = True
        out = spec["s1_dual"].sub(f"this market resolves yes if any binance 1m candle {hl_word} reaches target price in et.", s_l, count=1)
    else:
        return desc_raw
    for pat_b in (spec["pats_dual"] if matched_dual else spec["pats_single"]):
        out = pat_b.sub(" ", out)
    if y1 > 0 and md1[0] > 0:
        if md1 == (12, 31):
            out = re.sub(
                rf"what\s+price\s+will\s+{_B3_PM_BINANCE_ASSET_TOK}\s+hit\s+(?:in\s+{y1}|before\s+{y1 + 1})\??",
                " ",
                out,
                flags=re.IGNORECASE,
            )
        m_last = calendar.monthrange(y1, md1[0])[1] if 1 <= md1[0] <= 12 else 31

        def _strip_ev_echo(mm: re.Match[str]) -> str:
            prep_e = (mm.group(1) or "").strip().lower()
            mo_s = (mm.group(2) or "")[:3].lower()
            dy_s = mm.group(3)
            yr_s = mm.group(4)
            mo_n = next((v for k, v in _CRYPTO_MONTHS.items() if k.startswith(mo_s)), 0)
            if mo_n != md1[0]:
                return mm.group(0)
            if yr_s and int(yr_s) != y1:
                return mm.group(0)
            if prep_e == "on":
                return " " if (dy_s and int(dy_s) == md1[1]) else mm.group(0)
            if prep_e == "in":
                return " " if (not dy_s and md1[1] >= m_last) else mm.group(0)
            return mm.group(0)

        out = _B3_BINANCE_ECHO_RE.sub(_strip_ev_echo, out)
    return _B3_SPACE_COLLAPSE_RE.sub(" ", out).strip()


_B3_PM_PYTH_ASSET_TOK = (
    r"(?:apple|microsoft(?:\s+corporation)?|amazon(?:\.com,\s*inc\.?)?|alphabet(?:\s+inc\.?)?|"
    r"meta(?:\s+platforms(?:,\s*inc\.?)?)?|tesla(?:,\s*inc\.?)?|nvidia|netflix(?:,\s*inc\.?)?|"
    r"palantir(?:\s+technologies\s+inc\.?)?|opendoor(?:\s+technologies\s+inc\.?)?|"
    r"rocket\s+lab(?:\s+usa,\s*inc\.?)?|airbnb(?:,\s*inc\.?)?|coinbase(?:\s+global,\s*inc\.?)?|"
    r"robinhood(?:\s+markets,\s*inc\.?)?|micron(?:\s+technology,\s*inc\.?)?|microstrategy|"
    r"s&p\s*500|south\s+korea\s+etf|gold|silver|wti\s+crude\s+oil|natural\s+gas)"
    r"(?:\s*\(\s*(?:aapl|msft|amzn|googl|meta|tsla|nvda|nflx|pltr|open|rklb|abnb|coin|hood|mu|mstr|spy|ewy|xauusd|xagusd|wti|ng)\s*\))?"
)


def _b3_pyth_window_matches_end(
    is_week: bool,
    mo_s: str,
    dy_s: Optional[str],
    yr_s: Optional[str],
    y1: int,
    md1: Tuple[int, int],
) -> bool:
    if not (y1 > 0 and md1[0] > 0 and md1[1] > 0):
        return False
    mo_n = next((v for k, v in _CRYPTO_MONTHS.items() if k.startswith((mo_s or "")[:3].lower())), 0)
    if mo_n <= 0:
        return False
    yr_n = int(yr_s) if yr_s else y1
    try:
        end_d = datetime(y1, md1[0], md1[1]).date()
    except ValueError:
        return False
    if is_week:
        if not dy_s:
            return False
        try:
            wk_d = datetime(yr_n, mo_n, int(dy_s)).date()
        except ValueError:
            return False
        delta = (end_d - wk_d).days
        return 0 <= delta <= 6
    if dy_s:
        return False
    last_d = calendar.monthrange(yr_n, mo_n)[1]
    return yr_n == y1 and mo_n == md1[0] and md1[1] >= last_d


_B3_PYTH_HIT_LEAD_RE = re.compile(
    r'this\s+market\s+will\s+resolve\s+to\s+"yes"\s+if,\s+at\s+any\s+point\s+after\s+market\s+creation\s+and\s+during\s+'
    r'(?:(?:a\s+(?:pyth\s+market|applicable)\s+|a\s+)?trading\s+session\s+of\s+|a\s+pyth\s+market\s+session\s+of\s+)?'
    rf'(?P<wk>the\s+week\s+of\s+)?(?P<mo>{_B3_M})(?:\s+(?P<dy>\d{{1,2}}))?(?:,?\s*(?P<yr>20\d{{2}}))?,\s+'
    r'any\s+(?:pyth\s+)?1-minute\s+candle\s+for\s+'
    rf'(?P<subj>{_B3_PM_PYTH_ASSET_TOK}|the\s+active\s+month\s+of\s+ice\s+futures\s+(?:u\.s\.\s+henry\s+ld1\s+fixed\s+price\s+future\s*\(denoted\s+by\s+pyth\s+as\s+"hn"\)|europe\s+wti\s+crude\s+futures\s*\(denoted\s+by\s+pyth\s+as\s+"cll"\)))\s+'
    r'has\s+a\s+final\s+"high"\s+or\s+"low"\s+price\s+equal\s+to\s+or\s+beyond\s*\(\s*above\s+for\s+↑\s+high\s+prices,\s+below\s+for\s+↓\s+low\s+prices\s*\)\s+the\s+listed\s+price\.\s*'
    r'otherwise,\s+this\s+market\s+will\s+resolve\s+to\s+"no"\.',
    re.IGNORECASE,
)
_B3_PYTH_HIT_COMMON_PATS = tuple(
    re.compile(p, re.IGNORECASE)
    for p in (
        r"prices\s+will\s+be\s+used\s+exactly\s+as\s+published\s+by\s+pyth,\s+without\s+rounding\.",
        r'historical\s+1-minute\s+candles\s+may\s+be\s+accessed\s+by\s+appending\s+a\s+unix\s+timestamp\s+\(seconds\)\s+to\s+the\s+pyth\s+chart\s+url\s+using\s+the\s+"t="\s+parameter\.(?:\s+any\s+timestamp\s+within\s+the\s+listed\s+market\s+time\s+frame\s+may\s+be\s+used\s+to\s+view\s+the\s+relevant\s+candle\s+data\s+\(e\.g\.,\s+https?://\S+\))?',
    )
)
_B3_PYTH_HIT_CAT_PATS = {
    "eq": tuple(
        re.compile(p, re.IGNORECASE)
        for p in (
            r"only\s+prices\s+achieved\s+during\s+the\s+regular\s+trading\s+hours\s+of\s+the\s+primary\s+exchange\s+on\s+which\s+the\s+listed\s+security\s+trades\s+\(typically\s+9:30\s+am\s*-\s*4:00\s+pm\s+et\)\s+will\s+be\s+considered\.\s+prices\s+occurring\s+during\s+pre-market\s+or\s+after-hours\s+trading\s+will\s+not\s+qualify\.",
            r"in\s+the\s+event\s+of\s+a\s+stock\s+split,\s+reverse\s+stock\s+split,\s+or\s+similar\s+corporate\s+action\s+affecting\s+the\s+listed\s+(?:company|security)\s+during\s+the\s+listed\s+time\s+frame,\s+this\s+market\s+will\s+resolve\s+based\s+on\s+split-adjusted\s+prices\s+as\s+displayed\s+on\s+pyth\.",
            r"the\s+target\s+price\s+will\s+be\s+adjusted\s+proportionally\s+to\s+reflect\s+any\s+stock\s+splits\.\s+resolution\s+will\s+be\s+based\s+on\s+the\s+historical\s+price\s+data\s+as\s+shown\s+on\s+pyth\s+after\s+any\s+adjustments\s+have\s+been\s+applied\.",
            rf'the\s+resolution\s+source\s+for\s+this\s+market\s+is\s+pyth\s*-\s*specifically,\s+the\s+{_B3_PM_PYTH_ASSET_TOK}\s+"high"\s+and\s+"low"\s+prices\s+available\s+at\s+https?://pythdata\.app/explore/equity\.us\.\S+,?\s+with\s+the\s+chart\s+settings\s+configured\s+for\s+1-minute\s+candles\.',
            r"if\s+the\s+relevant\s+pyth\s+data\s+is\s+unavailable\s+due\s+to\s+a\s+system\s+outage,\s+data\s+failure,\s+or\s+other\s+technical\s+disruption\s+that\s+prevents\s+verification\s+of\s+the\s+required\s+1-minute\s+candle\s+data,\s+the\s+official\s+daily\s+high/low\s+price\s+published\s+by\s+the\s+primary\s+exchange\s+on\s+which\s+the\s+listed\s+security\s+trades\s+will\s+be\s+used\s+to\s+determine\s+whether\s+the\s+listed\s+price\s+was\s+reached\s+during\s+the\s+applicable\s+trading\s+session\.",
        )
    ),
    "met": tuple(
        re.compile(p, re.IGNORECASE)
        for p in (
            r"only\s+prices\s+achieved\s+during\s+an\s+applicable\s+trading\s+session\s+of\s+the\s+specified\s+timeframe's\s+business\s+days\s+will\s+be\s+considered\.\s+the\s+trading\s+session\s+for\s+a\s+given\s+business\s+day\s+typically\s+begins\s+at\s+6:00\s+pm\s+et\s+on\s+the\s+prior\s+calendar\s+date\.\s+under\s+the\s+standard\s+schedule,\s+trading\s+is\s+open\s+from\s+6:00:00\s+pm\s+et\s+sunday\s+through\s+5:00:00\s+pm\s+et\s+friday,\s+with\s+a\s+daily\s+break\s+from\s+5:00:00\s+pm\s+et\s+to\s+6:00:00\s+pm\s+et,\s+except\s+where\s+modified\s+by\s+holiday\s+or\s+special-session\s+hours\.",
            rf'if\s+{_B3_PM_PYTH_ASSET_TOK}\s+does\s+not\s+trade\s+at\s+all\s+during\s+the\s+listed\s+time\s+frame,\s+this\s+market\s+will\s+resolve\s+to\s+"no"\.',
            r"in\s+the\s+event\s+of\s+a\s+contract\s+specification\s+change,\s+feed\s+change,\s+or\s+similar\s+structural\s+modification\s+affecting\s+the\s+(?:underlying\s+)?market\s+during\s+the\s+listed\s+time\s+frame,\s+this\s+market\s+will\s+resolve\s+based\s+on\s+adjusted\s+prices\s+as\s+displayed\s+on\s+pyth\.",
            rf'the\s+resolution\s+source\s+for\s+this\s+market\s+is\s+pyth\s*-\s*specifically,\s+the\s+{_B3_PM_PYTH_ASSET_TOK}\s+"high"\s+and\s+"low"\s+prices\s+available\s+at\s+https?://pythdata\.app/explore/metal\.\S+,?\s+with\s+the\s+chart\s+settings\s+configured\s+for\s+1-minute\s+candles\.',
            r"if\s+the\s+relevant\s+pyth\s+data\s+is\s+unavailable\s+due\s+to\s+a\s+system\s+outage,\s+data\s+failure,\s+or\s+other\s+technical\s+disruption\s+that\s+prevents\s+verification\s+of\s+the\s+required\s+1-minute\s+candle\s+data,\s+the\s+official\s+daily\s+high/low\s+price\s+published\s+for\s+the\s+relevant\s+cme\s+comex\s+futures\s+contract\s+for\s+the\s+underlying\s+metal-comex\s+(?:gold\s+futures\s+\(gc\)|silver\s+futures\s+\(si\))-may\s+be\s+used\s+to\s+determine\s+whether\s+the\s+listed\s+price\s+was\s+reached\s+during\s+the\s+applicable\s+trading\s+session\.",
        )
    ),
    "wti": tuple(
        re.compile(p, re.IGNORECASE)
        for p in (
            r'only\s+prices\s+achieved\s+during\s+the\s+pyth\s+market\s+session\s+on\s+the\s+specified\s+timeframe\'s\s+business\s+days\s+will\s+be\s+considered\.\s+the\s+pyth\s+market\s+session\s+for\s+a\s+given\s+business\s+day\s+can\s+be\s+seen\s+under\s+"schedule"\s+in\s+the\s+"data\s+coverage"\s+section\s+of\s+the\s+respective\s+cll\s+price\s+feed\s+on\s+pyth\s+\(see:\s+https?://app\.pyth\.com/explore\?search=cll\),\s+and\s+may\s+be\s+modified\s+for\s+holiday\s+or\s+other\s+special\s+hours\.',
            r"the\s+active\s+month\s+is\s+the\s+nearest\s+listed\s+contract,\s+except\s+during\s+that\s+contract's\s+final\s+three\s+trading\s+sessions\.\s+at\s+the\s+open\s+of\s+the\s+third-to-last\s+trading\s+session,\s+the\s+next\s+listed\s+contract\s+becomes\s+the\s+active\s+month\.",
            r"each\s+contract's\s+last\s+trading\s+day\s+will\s+be\s+determined\s+by\s+ice\s+futures\s+europe\s+per\s+the\s+wti\s+crude\s+futures\s+contract\s+specification\s+\(generally\s+the\s+4th\s+us\s+business\s+day\s+prior\s+to\s+the\s+25th\s+calendar\s+day\s+of\s+the\s+month\s+preceding\s+the\s+contract\s+month,\s+or\s+five\s+us\s+business\s+days\s+prior\s+if\s+the\s+25th\s+calendar\s+day\s+is\s+not\s+a\s+us\s+business\s+day\)\.\s+the\s+last\s+trading\s+day\s+for\s+each\s+contract\s+is\s+posted\s+at\s+https?://www\.ice\.com/products/213/wti-crude-futures/expiry\.",
            r"for\s+example,\s+if\s+the\s+last\s+trading\s+session\s+for\s+the\s+nearest\s+listed\s+contract\s+is\s+the\s+session\s+for\s+monday\s+the\s+20th,\s+the\s+next\s+listed\s+contract\s+would\s+become\s+the\s+active\s+month\s+at\s+the\s+start\s+of\s+the\s+trading\s+session\s+for\s+thursday\s+the\s+16th\s+\(8:00\s+pm\s+et\s+on\s+wednesday\),\s+assuming\s+a\s+standard\s+trading\s+calendar\.",
            r'if\s+pyth\s+data\s+is\s+unavailable\s+during\s+the\s+pyth\s+market\s+session\s+due\s+to\s+a\s+system\s+outage,\s+data\s+failure,\s+or\s+other\s+disruption\s+that\s+prevents\s+verification\s+of\s+the\s+required\s+1-minute\s+candle\s+data,\s+the\s+official\s+daily\s+high/low\s+price\s+published\s+for\s+the\s+active\s+month\s+wti\s+crude\s+oil\s+futures\s+contract\s+by\s+ice\s+futures\s+europe\s+may\s+be\s+used\s+to\s+determine\s+whether\s+the\s+listed\s+price\s+was\s+reached\s+during\s+the\s+pyth\s+market\s+session\s+\(see:\s+https?://www\.ice\.com/report/10\s+with\s+"t-west\s+texas\s+intermediate\s+light\s+sweet\s+crude\s+future"\s+selected\)\.\s+the\s+scheduled\s+close\s+of\s+the\s+pyth\s+market\s+session\s+does\s+not\s+constitute\s+a\s+system\s+outage,\s+data\s+failure,\s+or\s+other\s+disruption,\s+and\s+the\s+ice\s+futures\s+europe\s+daily\s+high/low\s+will\s+not\s+be\s+used\s+to\s+account\s+for\s+prices\s+after\s+this\s+close\.',
            r"in\s+the\s+event\s+of\s+a\s+contract\s+specification\s+change,\s+feed\s+change,\s+or\s+similar\s+structural\s+modification\s+affecting\s+the\s+underlying\s+market\s+during\s+the\s+listed\s+time\s+frame,\s+this\s+market\s+will\s+resolve\s+based\s+on\s+adjusted\s+prices\s+as\s+displayed\s+on\s+pyth\.",
            r'if\s+the\s+active\s+month\s+contract\s+does\s+not\s+trade\s+at\s+all\s+during\s+the\s+listed\s+time\s+frame,\s+this\s+market\s+will\s+resolve\s+to\s+"no"\.',
            r'the\s+resolution\s+source\s+for\s+this\s+market\s+is\s+pyth\s*-\s*specifically,\s+the\s+ice\s+futures\s+europe\s+wti\s+crude\s+futures\s+active\s+month\s+"high"\s+and\s+"low"\s+prices\s+available\s+at\s+https?://app\.pyth\.com/explore\?search=cll,\s+with\s+the\s+chart\s+settings\s+configured\s+for\s+1-minute\s+candles\.',
        )
    ),
    "ng": tuple(
        re.compile(p, re.IGNORECASE)
        for p in (
            r'only\s+prices\s+achieved\s+during\s+an\s+applicable\s+trading\s+session\s+of\s+the\s+specified\s+timeframe\'s\s+business\s+days\s+will\s+be\s+considered\s+\(see:\s+"trading\s+hours"\s+at\s+https?://www\.ice\.com/products/6590258/henry-ld1-fixed-price-future\)\.\s+the\s+trading\s+session\s+for\s+a\s+given\s+business\s+day\s+typically\s+begins\s+at\s+7:50\s+pm\s+et\s+on\s+the\s+prior\s+calendar\s+date,\s+except\s+for\s+the\s+session\s+dated\s+monday,\s+which\s+begins\s+at\s+5:50\s+pm\s+et\s+on\s+the\s+preceding\s+sunday,\s+and\s+where\s+modified\s+by\s+holiday\s+or\s+other\s+special\s+hours\s+\(see:\s+https?://www\.ice\.com/holiday-hours\)\.',
            r"the\s+active\s+month\s+is\s+the\s+nearest\s+listed\s+contract,\s+except\s+during\s+that\s+contract's\s+final\s+three\s+trading\s+sessions\.\s+at\s+the\s+open\s+of\s+the\s+third-to-last\s+trading\s+session,\s+the\s+next\s+listed\s+contract\s+becomes\s+the\s+active\s+month\.",
            r"each\s+contract's\s+last\s+trading\s+day\s+will\s+be\s+determined\s+by\s+ice\s+futures\s+u\.s\.\s+per\s+the\s+henry\s+ld1\s+fixed\s+price\s+future\s+contract\s+specification\s+\(generally\s+the\s+third\s+last\s+business\s+day\s+of\s+the\s+month\s+preceding\s+the\s+contract\s+month\)\.\s+the\s+last\s+trading\s+day\s+for\s+each\s+contract\s+is\s+posted\s+at\s+https?://www\.ice\.com/products/6590258/henry-ld1-fixed-price-future/expiry\.",
            r"for\s+example,\s+if\s+the\s+last\s+trading\s+session\s+for\s+the\s+nearest\s+listed\s+contract\s+is\s+a\s+tuesday,\s+the\s+next\s+listed\s+contract\s+becomes\s+the\s+active\s+month\s+at\s+the\s+start\s+of\s+the\s+trading\s+session\s+for\s+the\s+friday\s+of\s+the\s+previous\s+week\s+\(7:50\s+pm\s+et\s+on\s+thursday\),\s+assuming\s+a\s+standard\s+trading\s+calendar\.",
            r'if\s+the\s+relevant\s+pyth\s+data\s+is\s+unavailable\s+due\s+to\s+a\s+system\s+outage,\s+data\s+failure,\s+or\s+other\s+disruption\s+that\s+prevents\s+verification\s+of\s+the\s+required\s+1-minute\s+candle\s+data,\s+the\s+official\s+daily\s+high/low\s+price\s+published\s+for\s+the\s+active\s+month\s+henry\s+ld1\s+fixed\s+price\s+future\s+may\s+be\s+used\s+to\s+determine\s+whether\s+the\s+listed\s+price\s+was\s+reached\s+during\s+the\s+applicable\s+trading\s+session\s+\(see:\s+https?://www\.ice\.com/report/142\s+with\s+"h-henry\s+ld1\s+fixed\s+price\s+future"\s+selected\)\.',
            r"in\s+the\s+event\s+of\s+a\s+contract\s+specification\s+change,\s+feed\s+change,\s+or\s+similar\s+structural\s+modification\s+affecting\s+the\s+underlying\s+market\s+during\s+the\s+listed\s+time\s+frame,\s+this\s+market\s+will\s+resolve\s+based\s+on\s+adjusted\s+prices\s+as\s+displayed\s+on\s+pyth\.",
            r'if\s+the\s+active\s+month\s+contract\s+does\s+not\s+trade\s+at\s+all\s+during\s+the\s+listed\s+time\s+frame,\s+this\s+market\s+will\s+resolve\s+to\s+"no"\.',
            r'the\s+resolution\s+source\s+for\s+this\s+market\s+is\s+pyth\s*-\s*specifically,\s+the\s+ice\s+futures\s+u\.s\.\s+henry\s+ld1\s+fixed\s+price\s+future\s+active\s+month\s+"high"\s+and\s+"low"\s+prices\s+available\s+at\s+https?://app\.pyth\.com/explore\?search=commodities\.hn,\s+with\s+the\s+chart\s+settings\s+configured\s+for\s+1-minute\s+candles\.',
        )
    ),
}
_B3_PYTH_HIT_ECHO_RE = re.compile(
    rf"what\s+(?:price\s+)?will\s+{_B3_PM_PYTH_ASSET_TOK}\s+hit\s+"
    rf"(?:in\s+(?P<mo_m>{_B3_M})(?:\s+(?P<yr_m>20\d{{2}}))?|"
    rf"(?P<wk>week\s+of\s+)(?P<mo_w>{_B3_M})\s+(?P<dy_w>\d{{1,2}})\b(?:,?\s*(?P<yr_w>20\d{{2}}))?)\??",
    re.IGNORECASE,
)
_B3_PYTH_CLOSE_LEAD_RE = re.compile(
    rf'this\s+market\s+will\s+resolve\s+to\s+"yes"\s+if\s+the\s+close\s+price\s+for\s+{_B3_PM_PYTH_ASSET_TOK}\s+on\s+'
    rf'(?P<mo>{_B3_M})\s+(?P<dy>\d{{1,2}}),?\s+(?P<yr>20\d{{2}})\s+is\s+higher\s+than\s+the\s+listed\s+price\.\s*'
    r'otherwise,\s+this\s+market\s+will\s+resolve\s+to\s+"no\.?"\.?',
    re.IGNORECASE,
)
_B3_PYTH_CLOSE_BODY_PATS = tuple(
    re.compile(p, re.IGNORECASE)
    for p in (
        r'if\s+the\s+two\s+specified\s+prices\s+are\s+exactly\s+equal,\s+this\s+market\s+will\s+resolve\s+to\s+"no"\.',
        r"closing\s+prices\s+will\s+be\s+used\s+exactly\s+as\s+published\s+by\s+pyth,\s+without\s+rounding\.",
        rf"if\s+{_B3_PM_PYTH_ASSET_TOK}\s+does\s+not\s+trade\s+at\s+all\s+during\s+the\s+regular\s+session,\s+the\s+market\s+will\s+resolve\s+50-50\.",
        r'for\s+a\s+standard\s+full\s+trading\s+session,\s+the\s+closing\s+price\s+refers\s+to\s+the\s+pyth\s+"close"\s+value\s+of\s+the\s+1-minute\s+candle\s+corresponding\s+to\s+the\s+final\s+minute\s+of\s+regular\s+trading\s+hours\s+on\s+the\s+primary\s+exchange\.',
        r"if\s+the\s+specified\s+day\s+has\s+no\s+valid\s+pyth\s+close\s+value\s+for\s+the\s+1-minute\s+candle\s+corresponding\s+to\s+the\s+end\s+of\s+regular\s+trading\s+hours\s+on\s+the\s+primary\s+exchange,\s+the\s+market\s+will\s+use\s+the\s+last\s+valid\s+pyth\s+price\s+achieved\s+during\s+the\s+regular\s+trading\s+hours\s+of\s+the\s+primary\s+exchange\s+as\s+the\s+effective\s+closing\s+price\.\s+if\s+no\s+valid\s+pyth\s+price\s+exists\s+for\s+that\s+trading\s+day\s+due\s+to\s+a\s+system\s+outage,\s+data\s+failure,\s+or\s+other\s+technical\s+disruption,\s+the\s+official\s+closing\s+price\s+published\s+by\s+the\s+primary\s+exchange\s+on\s+which\s+the\s+listed\s+security\s+trades\s+will\s+be\s+used\s+to\s+determine\s+the\s+closing\s+price\s+for\s+that\s+day\.",
        r"if\s+the\s+listed\s+date\s+is\s+not\s+a\s+trading\s+day\s+under\s+the\s+applicable\s+trading-hours\s+schedule\s+as\s+listed\s+on\s+pyth,\s+this\s+market\s+will\s+resolve\s+50-50\.",
        r"in\s+the\s+event\s+of\s+a\s+stock\s+split,\s+reverse\s+stock\s+split,\s+or\s+similar\s+corporate\s+action\s+affecting\s+the\s+listed\s+security\s+during\s+the\s+listed\s+time\s+frame,\s+this\s+market\s+will\s+resolve\s+based\s+on\s+split-adjusted\s+prices\s+as\s+displayed\s+on\s+pyth\.\s+the\s+target\s+price\s+will\s+be\s+adjusted\s+proportionally\s+to\s+reflect\s+any\s+stock\s+splits\.\s+resolution\s+will\s+be\s+based\s+on\s+the\s+historical\s+price\s+data\s+as\s+shown\s+on\s+pyth\s+after\s+any\s+adjustments\s+have\s+been\s+applied\.",
        r'the\s+resolution\s+source\s+for\s+this\s+market\s+will\s+be\s+pyth,\s+specifically\s+the\s+"close"\s+values\s+for\s+the\s+relevant\s+1-minute\s+candle\s+available\s+at\s+https?://pythdata\.app/explore/equity\.us\.\S+\.?',
    )
)


def _b3_normalize_polymarket_pyth_hit_desc(
    desc_raw: str,
    *,
    direction: str,
    is_close: bool = False,
    y1: int = 0,
    md1: Tuple[int, int] = (0, 0),
) -> str:
    """
    Strictly normalizes Polymarket's verbatim official Pyth 1-minute Hit-Price resolution
    boilerplate (US Equities/ETFs, Metals XAU/XAG, WTI Crude CLL, Natural Gas HN; Monthly
    & `Week of <Month> <Day> <YYYY>`) into canonical tokens while preserving 100% fail-closed
    rejection on ANY extra, modified, date-mismatched, or adversarial clause.
    """
    if is_close or not desc_raw:
        return desc_raw
    dir_u = str(direction or "").upper()
    if dir_u not in ("UP", "DOWN"):
        return desc_raw
    s = unicodedata.normalize("NFKC", _ZERO_WIDTH_RE.sub("", str(desc_raw))).translate(_DASH_TRANS)
    s = s.replace("\u201c", '"').replace("\u201d", '"').replace("\u2018", "'").replace("\u2019", "'")
    s_l = _B3_SPACE_COLLAPSE_RE.sub(" ", s.lower()).strip()
    if "pyth" not in s_l or not _B3_1M_CANDLE_TEST_RE.search(s_l):
        return desc_raw
    m_lead = _B3_PYTH_HIT_LEAD_RE.search(s_l)
    if not m_lead:
        return desc_raw
    if y1 > 0 and md1[0] > 0:
        if not _b3_pyth_window_matches_end(bool(m_lead.group("wk")), m_lead.group("mo"), m_lead.group("dy"), m_lead.group("yr"), y1, md1):
            return desc_raw
    hl_word = "high" if dir_u == "UP" else "low"
    is_eq = "equity.us." in s_l
    is_met = "metal." in s_l
    is_wti = "search=cll" in s_l or 'as "cll"' in s_l
    is_ng = "commodities.hn" in s_l or 'as "hn"' in s_l
    cat_key = "eq" if is_eq else ("met" if is_met else ("wti" if is_wti else ("ng" if is_ng else "")))
    if not cat_key:
        return desc_raw
    sess_tok = "regular trading hours" if is_eq else "session"
    out = _B3_PYTH_HIT_LEAD_RE.sub(
        f"this market resolves yes if any pyth {sess_tok} 1m candle {hl_word} reaches target price in et.",
        s_l,
        count=1,
    )
    for pat_p in (*_B3_PYTH_HIT_COMMON_PATS, *_B3_PYTH_HIT_CAT_PATS[cat_key]):
        out = pat_p.sub(" ", out)
    if y1 > 0 and md1[0] > 0:
        def _strip_pyth_echo(mm: re.Match[str]) -> str:
            is_wk_e = bool(mm.group("wk"))
            mo_e = mm.group("mo_w") if is_wk_e else mm.group("mo_m")
            dy_e = mm.group("dy_w") if is_wk_e else None
            yr_e = mm.group("yr_w") if is_wk_e else mm.group("yr_m")
            return " " if _b3_pyth_window_matches_end(is_wk_e, mo_e, dy_e, yr_e, y1, md1) else mm.group(0)

        out = _B3_PYTH_HIT_ECHO_RE.sub(_strip_pyth_echo, out)
    return _B3_SPACE_COLLAPSE_RE.sub(" ", out).strip()


def _b3_normalize_polymarket_pyth_close_desc(
    desc_raw: str,
    *,
    is_close: bool = True,
    y1: int = 0,
    md1: Tuple[int, int] = (0, 0),
) -> str:
    """
    Strictly normalizes Polymarket's verbatim official US Equity/ETF Pyth daily Close
    boilerplate (`Equity.US.*`) into canonical tokens while preserving 100% fail-closed
    rejection on ANY extra, modified, date-mismatched, or adversarial clause.
    """
    if not is_close or not desc_raw:
        return desc_raw
    s = unicodedata.normalize("NFKC", _ZERO_WIDTH_RE.sub("", str(desc_raw))).translate(_DASH_TRANS)
    s = s.replace("\u201c", '"').replace("\u201d", '"').replace("\u2018", "'").replace("\u2019", "'")
    s_l = _B3_SPACE_COLLAPSE_RE.sub(" ", s.lower()).strip()
    if "pyth" not in s_l or "equity.us." not in s_l or "close price" not in s_l:
        return desc_raw
    m_lead = _B3_PYTH_CLOSE_LEAD_RE.search(s_l)
    if not m_lead:
        return desc_raw
    if y1 > 0 and md1[0] > 0:
        mo_n = next((v for k, v in _CRYPTO_MONTHS.items() if k.startswith((m_lead.group("mo") or "")[:3].lower())), 0)
        if mo_n != md1[0] or int(m_lead.group("dy")) != md1[1] or int(m_lead.group("yr")) != y1:
            return desc_raw
    out = _B3_PYTH_CLOSE_LEAD_RE.sub(
        "this market resolves yes if pyth regular trading hours closing price is above target price at 4:00 pm et.",
        s_l,
    )
    for pat_c in _B3_PYTH_CLOSE_BODY_PATS:
        out = pat_c.sub(" ", out)
    return _B3_SPACE_COLLAPSE_RE.sub(" ", out).strip()


@lru_cache(maxsize=2048)
def _b3_normalize_official_pm_desc(
    desc_raw: str,
    *,
    direction: str,
    is_close: bool = False,
    y1: int = 0,
    md1: Tuple[int, int] = (0, 0),
) -> str:
    if is_close:
        return _b3_normalize_polymarket_pyth_close_desc(desc_raw, is_close=True, y1=y1, md1=md1)
    out = _b3_normalize_polymarket_binance_hit_desc(desc_raw, direction=direction, is_close=False, y1=y1, md1=md1)
    if out != desc_raw:
        return out
    return _b3_normalize_polymarket_pyth_hit_desc(desc_raw, direction=direction, is_close=False, y1=y1, md1=md1)


def _b3_normalize_polymarket_hit_desc(
    desc_raw: str,
    *,
    direction: str,
    is_close: bool = False,
    y1: int = 0,
    md1: Tuple[int, int] = (0, 0),
) -> str:
    return _b3_normalize_official_pm_desc(
        desc_raw, direction=direction, is_close=is_close, y1=y1, md1=md1
    )


_B3_BAD_CLAUSE_COMMON_BODY = (
    r"never|cannot|fail(?:s|ed|ing)?\s+to|"
    r"stay(?:s|ed|ing)?|remain(?:s|ed|ing)?|hold(?:s|ing)?|held|keep(?:s|ing)?|kept|maintain(?:s|ed|ing)?|consecutive(?:ly)?|"
    r"only\s+if|provided(?:\s+(?:that|the))?|assuming(?:\s+that)?|contingent(?:\s+(?:on|upon))?|subject\s+to|"
    r"as\s+long\s+as|so\s+long\s+as|depend(?:s|ing|ent)?\s+(?:on|upon)|on\s+(?:the\s+)?condition(?:\s+that)?|"
    r"excluding|excludes?|excluded|exclusive|other\s+than|apart\s+from|aside\s+from|save\s+for|barring|"
    r"after[-\s]*hours|pre[-\s]*market|extended[-\s]*hours|overnight|post[-\s]*market|"
    r"ignored|omitted|disregarded|not\s+count(?:ed)?|does\s+not\s+count|do\s+not\s+count|not\s+includ\w*|non[-\s]?inclusive|"
    r"push(?:es)?|half|tie[sd]?|draw|neither|nothing|forfeit\w*|nullif\w*|cents?|"
    r"worthless|n/a|unknown|undetermined|false|percent(?:age)?|"
    r"strictly|twice|thrice|times|occurrences|instances|duration|sustained|continuously|multiple|"
    r"bid|ask|15m|hourly|daily\s+candle|knock[-\s]*(?:in|out)|invalid|ineligible|disqualif\w*|void\s+if|"
    r"whether|whenever|while|whilst|without|unless|except(?:ing)?)\b"
)
_B3_BAD_CLAUSE_TAIL_PAT = (
    rf"|{_B3_ASCII_FRAC_RE}|{_B3_BAD_QUAL_RE}|[a-z]+n['’]t\b|\b(?:for|over|during|at\s+least)\s+(?:\d+|one|two|three|four|five|ten|several|multiple)\s+(?:consecutive\s+)?(?:seconds?|secs?|minutes?|mins?|hours?|hrs?|days?|weeks?|candles?|bars?|ticks?)\b|¢|{_B3_VULGAR_FRAC_RE}|%|(?<!°)(?:^|\W)\d+(?:\.\d+)?(?-i:c(?=\W|$))"
)
_B3_BAD_CLAUSE_CLOSE_RE = re.compile(
    r"\b(?:twap|time-weighted\s+average|(?:daily|weekly|monthly|hourly|moving|simple)?\s*average\s*(?:price|value|level)?|mean|"
    + _B3_BAD_CLAUSE_COMMON_BODY
    + _B3_BAD_CLAUSE_TAIL_PAT
)
_B3_BAD_CLAUSE_HIT_RE = re.compile(
    r"\b(?:twap|time-weighted\s+average|(?:daily|weekly|monthly|hourly|moving|simple)?\s*average\s*(?:price|value|level)?|mean|"
    r"(?:final|ending|last)\s+(?:price|value|level)|"
    r"clos(?:es?|ing|ed)|finish(?:es|ed|ing)?|settl(?:e|es|ed|ement)|"
    rf"{_B3_END}|"
    + _B3_BAD_CLAUSE_COMMON_BODY
    + r"|\b(?:is|are|be|was|were)\s+(?:at\s+or\s+)?(?:above|below|over|under|at\s+\$?\d|>=|<=|>|<)"
    r"|\b(?:is|are|be|was|were)\b[^.!?\n]{0,60}\b(?:above|below|over|under)\b"
    + _B3_BAD_CLAUSE_TAIL_PAT
)


@lru_cache(maxsize=2048)
def _b3_has_bad_desc_or_title_clause_cached(
    desc_l_hit: str,
    gl_l: str,
    ev_title_l: str,
    q_l: str,
    is_close: bool,
    direction: str,
    expected_strike: Optional[float],
    check_desc_strike: bool,
    y0: int,
    md0: Tuple[int, int],
    y1: int,
    md1: Tuple[int, int],
    has_cr_txt: bool,
) -> bool:
    desc_eff = _b3_normalize_polymarket_hit_desc(
        desc_l_hit, direction=direction, is_close=is_close, y1=y1, md1=md1
    )
    q_s = _ZERO_WIDTH_RE.sub("", q_l).translate(_DASH_TRANS).lower()
    desc_s = _ZERO_WIDTH_RE.sub("", str(desc_eff or "")).translate(_DASH_TRANS).lower()
    gl_s = _ZERO_WIDTH_RE.sub("", gl_l).translate(_DASH_TRANS).lower()
    ev_s = _ZERO_WIDTH_RE.sub("", ev_title_l).translate(_DASH_TRANS).lower()
    blob_no_url = _B3_TA_URL_RE.sub(" url ", f"{q_s} {desc_s} {gl_s} {ev_s}")
    bad_re = _B3_BAD_CLAUSE_CLOSE_RE if is_close else _B3_BAD_CLAUSE_HIT_RE
    if bad_re.search(blob_no_url):
        return True
    for fk, ft in (("q", q_l), ("gl", gl_l), ("ev", ev_title_l), ("desc", desc_eff)):
        if ft and not _b3_field_tpw_ok(
            ft,
            field_kind=fk,
            is_close=is_close,
            direction=direction,
            expected_strike=(None if (fk == "desc" and not check_desc_strike) else expected_strike),
            y0=y0,
            md0=md0,
            y1=y1,
            md1=md1,
            has_cr_txt=has_cr_txt,
        ):
            return True
    return False


def _b3_has_bad_desc_or_title_clause(
    desc_l_hit: str,
    gl_l: str,
    ev_title_l: str,
    *,
    q_l: str = "",
    is_close: bool = False,
    direction: str = "",
    expected_strike: Optional[float] = None,
    check_desc_strike: bool = True,
    y0: int = 0,
    md0: Tuple[int, int] = (0, 0),
    y1: int = 0,
    md1: Tuple[int, int] = (0, 0),
    has_cr_txt: bool = False,
) -> bool:
    return _b3_has_bad_desc_or_title_clause_cached(
        str(desc_l_hit or ""),
        str(gl_l or ""),
        str(ev_title_l or ""),
        str(q_l or ""),
        bool(is_close),
        str(direction or ""),
        expected_strike,
        bool(check_desc_strike),
        int(y0),
        (int(md0[0]), int(md0[1])),
        int(y1),
        (int(md1[0]), int(md1[1])),
        bool(has_cr_txt),
    )

_B3_STRIKE_MULTS = {"k": 1e3, "m": 1e6, "mn": 1e6, "million": 1e6, "b": 1e9, "bn": 1e9, "billion": 1e9, "t": 1e12, "tn": 1e12, "trillion": 1e12}
_B3_SIG_NUM_RE = re.compile(
    r"\$?\s*([0-9]{1,3}(?:,[0-9]{3})+|[0-9]+(?:\.[0-9]+)?)(?:\s*(million|billion|trillion|[kmbt]n?))?(?!,\d|\.\d|\d|[a-zA-Z%])",
    re.I,
)
_B3_EOD_TAIL_RE = re.compile(
    r"\b(?:(?:on\s+or\s+before|by|before|after|until|till|til|through|thru|from|on|to|in|during|throughout|for)\s+(?:the\s+(?:month\s+of\s+)?)?)?"
    r"(?:(?:23[:.]59(?:[:.]59)?|11[:.]59(?:[:.]59)?\s*p\.?m\.?|0?0[:.]00)(?:\s*(?:et|est|edt|pt|pst|pdt|ct|cst|cdt|mt|mst|mdt|utc|gmt))?"
    r"|from\s+the\s+creation\s+of\s+this\s+market"
    r"|(?:in|at)\s+(?:et|est|edt|pt|pst|pdt|ct|cst|cdt|mt|mst|mdt|utc|gmt))\b",
    re.I,
)


def _b3_compute_desc_rule_sig(
    desc_l_hit: str,
    *,
    strike: Optional[float] = None,
    y0: int = 0,
    md0: Tuple[int, int] = (0, 0),
    y1: int = 0,
    md1: Tuple[int, int] = (0, 0),
    has_cr_txt: bool = False,
    strip_valid_dates: bool = False,
) -> str:
    s = str(desc_l_hit or "").strip().lower()
    if not s:
        return ""
    if y1 and md1[0]:
        s = _b3_mask_desc(s, y0, md0, y1, md1, has_cr_txt=has_cr_txt)
    if strip_valid_dates:
        s = _B3_D_RE.sub(lambda dm: " " if not (not dm.group(1) and dm.group(11) == "may" and not dm.group(12)) else dm.group(0), s)
    s = _B3_EOD_TAIL_RE.sub(" ", s)
    if strike is not None and strike > 0:
        def _rep_k(m: re.Match[str]) -> str:
            try:
                v = float(m.group(1).replace(",", ""))
                if m.group(2):
                    v *= _B3_STRIKE_MULTS.get(m.group(2).lower(), 1.0)
                if abs(v - strike) <= max(1e-6, strike * 1e-4):
                    return "<k>"
            except Exception:
                pass
            return m.group(0)
        s = _B3_SIG_NUM_RE.sub(_rep_k, s)
    return re.sub(r"[\s,.;:]+", " ", s).strip()


def b3_rows_rule_compatible(leg_yes_q: Mapping[str, Any], leg_no_q: Mapping[str, Any], require_identity: bool = False, *, is_close_no: bool = False) -> bool:
    ev_yes = str(leg_yes_q.get("event_id") or "").strip()
    asset_yes = _b3_canon_asset(str(leg_yes_q.get("asset") or "").strip().upper())
    asset_no = _b3_canon_asset(str(leg_no_q.get("asset") or "").strip().upper())
    if asset_yes and asset_no and asset_yes != asset_no:
        return False
    if not asset_yes and not asset_no:
        inf_yes = _b3_infer_row_asset(leg_yes_q)
        inf_no = _b3_infer_row_asset(leg_no_q)
        if inf_yes and inf_no and inf_yes != inf_no:
            return False
        if not ev_yes and (bool(inf_yes) != bool(inf_no)):
            return False
    raw_tag_yes = str(leg_yes_q.get("cancel_rule_tag") or "").strip().upper()
    raw_tag_no = str(leg_no_q.get("cancel_rule_tag") or "").strip().upper()
    is_rich = require_identity or any(
        qd.get(k) for qd in (leg_yes_q, leg_no_q)
        for k in ("question", "description", "event_title", "bk_yes", "bk_no", "oracle_feed", "desc_rule_sig")
    )
    if is_rich and (not raw_tag_yes or not raw_tag_no):
        return False
    if raw_tag_yes in {"CANCEL_RESOLVES_NEITHER", "VOID_REFUND", "DIVERGENT"} or raw_tag_no in {"CANCEL_RESOLVES_NEITHER", "VOID_REFUND", "DIVERGENT"}:
        return False
    if (is_rich or raw_tag_yes or raw_tag_no or ("event_id" in leg_yes_q) or ("event_id" in leg_no_q)):
        if not bool(leg_yes_q.get("neg_risk", False)) and raw_tag_yes != "ATOMIC_COHORT":
            ev_no = str(leg_no_q.get("event_id") or "").strip()
            if not ev_yes or ev_yes != ev_no:
                return False
    if is_close_no and (is_rich or leg_no_q.get("tz_tag")):
        tz_c = str(leg_no_q.get("tz_tag") or "").strip().upper()
        if not tz_c:
            tz_c = b3_extract_tz_tag(leg_no_q.get("question") or "", leg_no_q.get("group_label") or "", leg_no_q.get("event_title") or "", leg_no_q.get("description") or "")
        if tz_c != "ET":
            return False
    for qd in (leg_yes_q, leg_no_q):
        ds_raw = str(qd.get("description") or "").strip()
        gl_raw = str(qd.get("group_label") or qd.get("groupItemTitle") or "").strip()
        ev_t_raw = str(qd.get("event_title") or "").strip()
        q_raw = str(qd.get("question") or "").strip()
        ds_l, gl_l, ev_t_l, q_l = ds_raw.lower(), gl_raw.lower(), ev_t_raw.lower(), q_raw.lower()
        qd_is_close = bool(is_close_no and qd is leg_no_q)
        qd_asset = _b3_canon_asset(str(qd.get("asset") or "").strip().upper()) or _b3_infer_row_asset(qd)
        if (q_raw or gl_raw or ev_t_raw or ds_raw) and not _b3_4field_asset_ok(qd_asset, q_raw, gl_raw, ev_t_raw, ds_raw):
            return False
        if q_raw:
            qd_dir_exp = ("DOWN" if qd.get("is_downward") else "UP") if (qd_is_close or "is_downward" in qd) else str(qd.get("direction") or "").upper()
            if qd_is_close:
                qd_dir_chk = b3_parse_pyth_close_direction(q_raw, gl_raw)
                if qd_dir_chk is None and re.search(r"\b(?:hit|reach|touch)\b", q_l) and not re.search(r"\b(?:close|closing|above|below|over|under)\b", q_l):
                    qd_dir_chk = b3_parse_barrier_direction(q_raw, gl_raw)
            else:
                qd_dir_chk = b3_parse_barrier_direction(q_raw, gl_raw)
            if qd_dir_chk is None:
                return False
            if qd_dir_exp in ("UP", "DOWN") and qd_dir_chk != qd_dir_exp:
                if qd_is_close or gl_raw or re.search(r"↑|↓|<|>|\((?:high|low)\)|\b(?:above|over|below|under|dip|drop|fall)\b", q_l):
                    return False
            try:
                qd_k = float(qd.get("strike") or 0.0)
            except (TypeError, ValueError):
                qd_k = 0.0
            if qd_k > 0.0 and not _b3_q_gl_strike_dir_ok(q_raw, gl_raw, qd_k, qd_dir_exp if qd_dir_exp in ("UP", "DOWN") else qd_dir_chk, is_close=qd_is_close):
                return False
        if ds_l or ev_t_l or gl_l or q_l:
            try:
                qd_st = float(qd.get("start_ts") or 0.0)
                qd_en = float(qd.get("end_ts") or 0.0)
            except (TypeError, ValueError):
                return False
            _qd_dir_u = ("DOWN" if qd.get("is_downward") else "UP") if (qd_is_close or "is_downward" in qd) else str(qd.get("direction") or "").upper()
            _has_cr_qd = ("creation of this market" in ds_l) or ("after market creation" in ds_l)
            if qd_en > 0.0 and not _b3_window_dates_valid(q_l, gl_l, ds_l, ev_t_l, qd_st, qd_en, has_cr_txt=_has_cr_qd, is_close=qd_is_close, direction=_qd_dir_u):
                return False
            y0_q, md0_q, y1_q, md1_q = 0, (0, 0), 0, (0, 0)
            if qd_en > 0.0:
                from src.polymarket_research.riskless_protocol_v2_expansion import get_us_eastern_tz as _get_ny
                _ny = _get_ny()
                _dte = datetime.fromtimestamp(qd_en - 21600.0, tz=_ny)
                y1_q, md1_q = _dte.year, (_dte.month, _dte.day)
                if qd_st > 0.0:
                    _dts = datetime.fromtimestamp(qd_st + 21600.0, tz=_ny)
                    y0_q, md0_q = _dts.year, (_dts.month, _dts.day)
            _qd_is_close_eff = bool(
                qd_is_close
                and not (
                    q_l
                    and re.search(r"\b(?:hit|reach|touch)\b", q_l)
                    and not re.search(r"\b(?:close|closing|above|below|over|under)\b", q_l)
                )
            )
            try:
                _qd_k_v = float(qd.get("strike") or 0.0)
            except (TypeError, ValueError):
                _qd_k_v = 0.0
            if _b3_has_bad_desc_or_title_clause(
                ds_l, gl_l, ev_t_l, q_l=q_raw, is_close=_qd_is_close_eff, direction=_qd_dir_u,
                expected_strike=(_qd_k_v if _qd_k_v > 0.0 else None),
                check_desc_strike=(_qd_k_v > 0.0),
                y0=y0_q, md0=md0_q, y1=y1_q, md1=md1_q, has_cr_txt=_has_cr_qd,
            ):
                return False
    def _row_of(qd: Mapping[str, Any]) -> str:
        of = str(qd.get("oracle_feed") or "").strip().upper()
        if of:
            return of
        rs = str(qd.get("resolution_source") or qd.get("resolutionSource") or "").strip()
        ds = str(qd.get("description") or "").strip()
        if rs or ds:
            return extract_resolution_authority_signature(SimpleNamespace(resolution_source=rs, description=ds)).upper()
        return ""
    of_y, of_n = _row_of(leg_yes_q), _row_of(leg_no_q)
    if (of_y or of_n) and of_y != of_n:
        return False
    def _row_dsig(qd: Mapping[str, Any]) -> str:
        sg = str(qd.get("desc_rule_sig") or "").strip()
        if sg:
            if is_close_no:
                sg = re.sub(r"\b(?:regular trading hours\s+)?(?:(?:1m|1-minute)\s+)?(?:candle high|closing price)\b", "<obs>", sg)
                sg = re.sub(r"(?<!\w)(?:any\s+)?(pyth\s+)?<obs>\s+(?:reaches|is\s+(?:at\s+or\s+)?above|closes\s+above)\s+<k>(?!\w)", lambda m: f"{m.group(1) or ''}<obs> <up_pred> <k>", sg)
            return sg
        ds = str(qd.get("description") or "").strip().lower()
        if ds:
            if is_close_no:
                ds = re.sub(r"\b(?:regular trading hours\s+)?(?:(?:1m|1-minute)\s+)?(?:candle high|closing price)\b", "<obs>", ds)
            try:
                sk = float(qd.get("strike") or 0.0)
            except (TypeError, ValueError):
                sk = 0.0
            return _b3_compute_desc_rule_sig(ds, strike=(sk if sk > 0 else None), strip_valid_dates=True)
        return ""
    sg_y, sg_n = _row_dsig(leg_yes_q), _row_dsig(leg_no_q)
    if is_close_no and sg_y and sg_n:
        _cn = lambda s: re.sub(r"(?<!\w)(?:any\s+)?(pyth\s+)?<obs>\s+(?:reaches|is\s+(?:at\s+or\s+)?above|closes\s+above)\s+<k>(?!\w)", lambda m: f"{m.group(1) or ''}<obs> <up_pred> <k>", s)
        sg_y, sg_n = _cn(sg_y), _cn(sg_n)
    if (sg_y or sg_n) and sg_y != sg_n:
        return False
    return True


def _b3_classify_cancel_tag(dl: str, is_nr: bool) -> str:
    if ("void" in dl and "refund" in dl) or re.search(
        r"\b(?:void(?:ed|ing)?|cancel(?:l?ed|ing|lation)?)\b[^\n.!?]{0,200}\brefund(?:ed|s|ing)?\b|\brefund(?:ed|s|ing)?\b[^\n.!?]{0,200}\b(?:void(?:ed|ing)?|cancel(?:l?ed|ing|lation)?)\b",
        dl,
    ):
        return "VOID_REFUND"
    sents = [
        s.strip()
        for s in re.split(
            r"(?<!\bvs)(?<!\bmr)(?<!\bms)(?<!\bdr)(?<!\bst)(?<!\bjr)(?<!\bsr)(?<!\betc)(?<!\b[a-z])\.(?=\s|$)|[\n!?]+",
            dl,
        )
        if s.strip()
    ]
    _cp = r"(?:cancel(?:l?ed)?|postponed|abandoned|not\s+completed|no\s+acceptable\s+data"
    _rv = r"(?:resolv(?:e|es|ed)|settl(?:e|es|ed)|count(?:s|ed)?|expir(?:e|es|ed))\s+(?:(?:to|as|at)\s+)?['\"]?"
    _cs = rf")[^\n!?]{{0,260}}\b{_rv}"
    _nr_out = r"(?:neither|n/a|false|worthless|unknown|undetermined|0|zero)\b"
    has_cy = any(re.search(rf"{_cp}{_cs}yes\b|\b{_rv}yes\b[^\n!?]{{0,120}}\b(?:if|when)\b[^\n!?]{{0,120}}{_cp})", s) for s in sents)
    has_cn = any(re.search(rf"{_cp}|not\s+occur{_cs}no\b|\b{_rv}no\b[^\n!?]{{0,120}}\b(?:if|when)\b[^\n!?]{{0,120}}{_cp}|not\s+occur)", s) for s in sents)
    has_cnr = any(re.search(rf"{_cp}|no\s+goal{_cs}{_nr_out}|\b{_rv}{_nr_out}[^\n!?]{{0,120}}\b(?:if|when)\b[^\n!?]{{0,120}}{_cp}|no\s+goal)|{_cp})[^\n!?]{{0,120}}\b(?:expire(?:s|d)?|become(?:s)?)\s+worthless\b", s) for s in sents)
    if (has_cy and (has_cn or has_cnr)) or (has_cn and has_cnr):
        return "DIVERGENT"
    if has_cy:
        return "CANCEL_RESOLVES_YES"
    if has_cnr:
        return "CANCEL_RESOLVES_NEITHER"
    if is_nr:
        return "NEGRISK_NO"
    if has_cn:
        return "CANCEL_RESOLVES_NO"
    return "50_50"


_B3_PYTH_CLOSE_DIR_VETO_RE = re.compile(
    r"\b(?:not|never|no|none|unable|unlikely|impossible|neither|nor|if|unless|except|instead|provided|assuming|"
    r"contingent|subject\s+to|when|whenever|while|whilst|once|fail(?:s|ed|ing)?|without|avoid(?:s|ed|ing)?|"
    r"stay(?:s|ed|ing)?|remain(?:s|ed|ing)?|hold(?:s|ing)?|held|keep(?:s|ing)?|kept|maintain(?:s|ed|ing)?|consecutive(?:ly)?|"
    r"after[-\s]*hours|pre[-\s]*market|extended[-\s]*hours|overnight|post[-\s]*market|ignored|excluded|omitted|disregarded|"
    r"half|push(?:es)?|tie[sd]?|draw|nothing|forfeit\w*|cents?|50[\s/-]*50|pay(?:s|ing|ed)?|worth|yield(?:s|ed)?|return(?:s|ed)?|"
    r"worthless|n/a|unknown|undetermined|false|invalid|ineligible|disqualif\w*|percent(?:age)?|"
    r"times|twice|thrice|occurrences|instances|duration|sustained|continuously|multiple|"
    rf"twap|time-weighted\s+average|average|mean|between)\b|{_B3_ASCII_FRAC_RE}|{_B3_MULT_RE}|{_B3_BARE_DEC_LT1_RE}|{_B3_BAD_QUAL_RE}|¢|{_B3_VULGAR_FRAC_RE}|%|[{_NON_USD_SC_ESC}\u2260\u2248\u226e-\u2271]|(?<!°)(?:^|\W)\d+(?:\.\d+)?(?-i:c(?=\W|$))|[a-z]+n['’]t\b"
)
_B3_CLOSE_COMPOUND_STRIP_RE = re.compile(
    r"(?<=\d),(?=\d{3}\b)|"
    rf"\b{_B3_M}\s+\d{{1,2}}\s*,(?=\s*20\d{{2}}\b)|"
    r"\bon\s+or\s+(?:before|after)\b|"
    r"(?:\d(?:\.\d+)?\s*[kmbt]?\s*)\bor\s+(?:higher|above|more|greater|lower|below|less)\b(?!\s*(?:than\b|\$?-?\d))"
)
_B3_CLOSE_DN_RE = re.compile(r"↓|<=|\u2264|<(?!=)|\(low\)|\b(?:below|under|lower\s+than|less\s+than)\b")
_B3_CLOSE_UP_RE = re.compile(r"↑|>=|\u2265|>(?!=)|\(high\)|\b(?:above|over|higher\s+than|greater\s+than|more\s+than)\b")


@lru_cache(maxsize=2048)
def _b3_parse_pyth_close_direction_cached(q_raw: str, g_raw: str) -> Optional[str]:
    if _B3_FRAC_CENT_FAST_RE.search(q_raw + " " + g_raw):
        return None
    q = unicodedata.normalize("NFKC", _ZERO_WIDTH_RE.sub("", q_raw)).translate(_DASH_TRANS)
    g = unicodedata.normalize("NFKC", _ZERO_WIDTH_RE.sub("", g_raw)).translate(_DASH_TRANS)
    q_l = q.lower()
    g_l = g.lower()
    g_l_chk = _B3_ARROW_DEC_NORM_RE.sub(r"\1 $\2", g_l.strip())
    qg_l = f"{q_l} {g_l_chk}"
    qg_utc = _B3_UTC_OFFSET_RE.sub("utc", qg_l)
    if _B3_PYTH_CLOSE_DIR_VETO_RE.search(qg_utc):
        return None
    tz_q = b3_extract_tz_tag(q, g_l)
    if tz_q not in ("ET", "UNSPECIFIED"):
        return None
    for mc in _B3_CLK_FIND_RE.finditer(qg_utc):
        t_s = (mc.group("t") or mc.group("t2") or mc.group("t3") or "").strip()
        if t_s and not _B3_CLOSE_CLK_OK_RE.match(t_s):
            return None
    qg_chk = _B3_CLOSE_COMPOUND_STRIP_RE.sub(
        " ",
        f"{_b3_canon_official_corp_names(q_l).strip().rstrip('?')} {g_l}".replace("s&p", "spx"),
    )
    if _B3_COMPOUND_SEP_RE.search(qg_chk):
        return None
    is_dn = bool(_B3_CLOSE_DN_RE.search(qg_l))
    is_up = bool(_B3_CLOSE_UP_RE.search(qg_l))
    if is_dn == is_up:
        return None
    res_dir = "DOWN" if is_dn else "UP"
    if not _b3_4field_asset_ok("", q_raw, g_raw):
        return None
    if not _b3_field_tpw_ok(q_raw, field_kind="q", is_close=True, direction=res_dir):
        return None
    if g_raw and not _b3_field_tpw_ok(g_raw, field_kind="gl", is_close=True, direction=res_dir):
        return None
    return res_dir


def b3_parse_pyth_close_direction(question: str, group_label: str = "") -> Optional[str]:
    q_raw = str(question or "")
    g_raw = str(group_label or "").strip()
    return _b3_parse_pyth_close_direction_cached(q_raw, g_raw)


_B3_WD_WK_RE = re.compile(rf"\bweek\s+of\s+({_B3_M})\s+(\d{{1,2}})(?:,?\s*(20\d{{2}}))?\b", re.I)
_B3_WD_DASH_FOLLOW_RE = re.compile(r"\s*[-\u2013]\s*\d")


@lru_cache(maxsize=2048)
def _b3_window_dates_valid_core(
    q_l: str,
    gl_l: str,
    desc_l_hit: str,
    ev_title_l: str,
    _y0: int,
    _md0: Tuple[int, int],
    _y1: int,
    _md1: Tuple[int, int],
    has_cr_txt: bool,
    is_close: bool,
    direction: str,
) -> bool:
    desc_in = _b3_normalize_official_pm_desc(
        desc_l_hit,
        direction=(direction if not is_close else ""),
        is_close=is_close,
        y1=_y1,
        md1=_md1,
    )
    d_norm = _B3_TPW_SESS_OF_RE.sub("in", desc_in)
    if not is_close:
        d_norm = _b3_mask_desc(d_norm, _y0, _md0, _y1, _md1, has_cr_txt=has_cr_txt)
    ev_norm = ev_title_l
    qgl_norm = f"{q_l} {gl_l}"
    if not is_close:
        def _mask_week_of(mm: re.Match[str]) -> str:
            return " " if _b3_pyth_window_matches_end(True, mm.group(1), mm.group(2), mm.group(3), _y1, _md1) else mm.group(0)
        qgl_norm = _B3_WD_WK_RE.sub(_mask_week_of, qgl_norm)
        ev_norm = _B3_WD_WK_RE.sub(_mask_week_of, ev_norm)
    if not is_close and _md1 == (12, 31) and (has_cr_txt or (_y0 == _y1 and _md0 == (1, 1))):
        ev_norm = re.sub(rf"\bin\s+{_y1}\b", " ", ev_norm)
    for idx_src, _chk_s in enumerate((qgl_norm, d_norm, ev_norm)):
        is_ev_title = (idx_src == 2)
        if _B3_H_RE.search(_chk_s):
            return False
        for _q_dt in _B3_D_RE.finditer(_chk_s):
            _prep = _B3_SPACE_COLLAPSE_RE.sub(" ", _q_dt.group(1) or "")
            if not _prep and _q_dt.group(11) == "may" and not _q_dt.group(12):
                continue
            if _B3_WD_DASH_FOLLOW_RE.match(_chk_s, _q_dt.end()):
                return False
            _qm, _qd, _qy = _b3_ymd(_q_dt)
            if is_close:
                if _prep in ("on", "at", "for"):
                    if not _qd or (_qm, _qd) != _md1 or _qy not in (0, _y1):
                        return False
                elif is_ev_title and not _prep and not _qd and _qm:
                    if _qm != _md1[0] or _qy not in (0, _y1):
                        return False
                else:
                    return False
            else:
                if _prep in ("in", "during", "throughout", "for") or (is_ev_title and not _prep and not _qd and _qm):
                    last_d = calendar.monthrange(_y1, _qm)[1] if 1 <= _qm <= 12 else 31
                    if (
                        bool(_qd)
                        or _qm != _md0[0]
                        or _qm != _md1[0]
                        or _qy not in (0, _y0)
                        or _qy not in (0, _y1)
                        or _md1[1] < last_d
                        or (_md0[1] != 1 and not has_cr_txt)
                    ):
                        return False
                elif _prep in ("from", "on", "on or before", "by", "until", "till", "til", "through", "thru", "to"):
                    if not _qd or (_prep in ("from", "on") and ((_qm, _qd) != _md0 or _qy not in (0, _y0))) or (_prep != "from" and ((_qm, _qd) != _md1 or _qy not in (0, _y1))):
                        return False
                else:
                    return False
    return True


def _b3_window_dates_valid(
    q_l: str,
    gl_l: str,
    desc_l_hit: str,
    ev_title_l: str,
    m_start_ts: float,
    m_end_ts: float,
    *,
    has_cr_txt: bool = False,
    is_close: bool = False,
    direction: str = "",
) -> bool:
    if not (math.isfinite(m_end_ts) and m_end_ts > 0.0):
        return False
    from src.polymarket_research.riskless_protocol_v2_expansion import get_us_eastern_tz as _get_ny
    _ny = _get_ny()
    _dt_en = datetime.fromtimestamp(m_end_ts - 21600.0, tz=_ny)
    _y1 = _dt_en.year
    _md1 = (_dt_en.month, _dt_en.day)
    if is_close:
        _y0 = _y1
        _md0 = _md1
    else:
        if not (math.isfinite(m_start_ts) and 0.0 < m_start_ts < m_end_ts):
            return False
        _dt_st = datetime.fromtimestamp(m_start_ts + 21600.0, tz=_ny)
        _y0 = _dt_st.year
        _md0 = (_dt_st.month, _dt_st.day)
    return _b3_window_dates_valid_core(
        str(q_l or ""),
        str(gl_l or ""),
        str(desc_l_hit or ""),
        str(ev_title_l or ""),
        _y0,
        _md0,
        _y1,
        _md1,
        bool(has_cr_txt),
        bool(is_close),
        str(direction or ""),
    )


def b3_enrich_pyth_rungs(ev: Mapping[str, Any], rungs: Sequence[Any], *, is_close: bool = False) -> List[Any]:
    if not rungs:
        return list(rungs)
    from src.polymarket_research.barrier_onetouch_svi_engine import parse_strike_from_text
    by_mid = {str(m.get("id") or "").strip(): m for m in (ev.get("markets") or []) if isinstance(m, Mapping)}
    ev_nrm_id = str(ev.get("negRiskMarketID") or ev.get("negRiskMarketId") or ev.get("neg_risk_market_id") or "").strip()
    ev_title = str(ev.get("title") or "")
    ev_desc = str(ev.get("description") or "")
    ev_rs = str(ev.get("resolutionSource") or ev.get("resolution_source") or "").strip()
    ev_nr = bool(ev.get("negRisk", False))
    ev_aug = bool(ev.get("negRiskAugmented") or ev.get("neg_risk_augmented"))
    out: List[Any] = []
    for r in rungs:
        m = by_mid.get(str(getattr(r, "market_id", "") or "").strip()) or {}
        m_desc = str(m.get("description") or "")
        desc_l = (m_desc if (m_desc.strip() and m_desc.strip() == ev_desc.strip()) else f"{m_desc} {ev_desc}").strip().lower()
        q_str = str(getattr(r, "question", "") or m.get("question") or "")
        gl_str = str(m.get("groupItemTitle") or "")
        k_chk = parse_strike_from_text(q_str, gl_str)
        r_k = float(getattr(r, "strike", 0.0) or 0.0)
        if k_chk is None or r_k <= 0.0 or abs(r_k - k_chk) > max(1e-6, k_chk * 1e-6):
            continue
        if is_close:
            d_chk = b3_parse_pyth_close_direction(q_str, gl_str)
            r_dir = "DOWN" if getattr(r, "is_downward", False) else "UP"
        else:
            d_chk = b3_parse_barrier_direction(q_str, gl_str)
            r_dir = str(getattr(r, "direction", "") or "").upper()
        if d_chk != r_dir:
            continue
        if not _b3_4field_asset_ok(str(getattr(r, "asset", "") or ""), q_str, gl_str, ev_title, m_desc, ev_desc):
            continue
        if not _b3_q_gl_strike_dir_ok(q_str, gl_str, r_k, r_dir, is_close=is_close):
            continue
        if not is_close and re.search(rf"\b(?:candle\s+['\"]?{'low' if r_dir=='UP' else 'high'}['\"]?|{'low' if r_dir=='UP' else 'high'}\s+of\s+any)\b", desc_l):
            continue
        r_st = float(getattr(r, "start_ts", 0.0) or 0.0)
        r_en = float(getattr(r, "end_ts", 0.0) or 0.0)
        from src.polymarket_research.riskless_protocol_v2_expansion import get_us_eastern_tz as _get_ny_e
        _ny_e = _get_ny_e()
        _dte_e = datetime.fromtimestamp(r_en - 21600.0, tz=_ny_e) if r_en > 0.0 else None
        _y1_e, _md1_e = (_dte_e.year, (_dte_e.month, _dte_e.day)) if _dte_e is not None else (0, (0, 0))
        if is_close or r_st <= 0.0:
            _y0_e, _md0_e = _y1_e, _md1_e
        else:
            _dts_e = datetime.fromtimestamp(r_st + 21600.0, tz=_ny_e)
            _y0_e, _md0_e = _dts_e.year, (_dts_e.month, _dts_e.day)
        desc_sig_e = _b3_normalize_official_pm_desc(desc_l, direction=r_dir, is_close=is_close, y1=_y1_e, md1=_md1_e)
        tz_tag = b3_extract_tz_tag(q_str, gl_str, ev_title, m_desc, ev_desc)
        if is_close and tz_tag == "UNSPECIFIED" and desc_sig_e != desc_l:
            tz_tag = b3_extract_tz_tag(q_str, gl_str, ev_title, desc_sig_e)
        if tz_tag.startswith("CONFLICTING_TZ") or (is_close and tz_tag != "ET"):
            continue
        has_cr_txt = ("creation of this market" in desc_l) or ("after market creation" in desc_l)
        if not _b3_window_dates_valid(q_str.lower(), gl_str.lower(), desc_l, ev_title.lower(), r_st, r_en, has_cr_txt=has_cr_txt, is_close=is_close, direction=r_dir):
            continue
        if _b3_has_bad_desc_or_title_clause(desc_l, gl_str.lower(), ev_title.lower(), q_l=q_str, is_close=is_close, direction=r_dir, expected_strike=r_k, y0=_y0_e, md0=_md0_e, y1=_y1_e, md1=_md1_e, has_cr_txt=has_cr_txt):
            continue
        is_nr = bool(m.get("negRisk") if m.get("negRisk") is not None else ev_nr)
        nrm_id = str(m.get("negRiskMarketID") or m.get("negRiskMarketId") or m.get("neg_risk_market_id") or ev_nrm_id).strip()
        uma_s = str(m.get("umaResolutionStatus") or m.get("uma_resolution_status") or "").strip()
        is_aug = bool(m.get("negRiskAugmented") or m.get("neg_risk_augmented") or ev_aug)
        is_oth = bool(m.get("negRiskOther") or m.get("is_other_outcome") or gl_str.strip().lower() == "other")
        is_ph = bool(m.get("isPlaceholder") or m.get("is_placeholder_outcome"))
        c_tag = str(m.get("cancel_rule_tag") or "").strip().upper()
        if not c_tag:
            c_tag = _b3_classify_cancel_tag(f"{q_str.lower()} {desc_l}", is_nr)
        rs = str(m.get("resolutionSource") or m.get("resolution_source") or ev_rs).strip()
        of = extract_resolution_authority_signature(SimpleNamespace(resolution_source=rs, description=desc_l)).upper()
        dsig = _b3_compute_desc_rule_sig(desc_sig_e, strike=r_k, y0=_y0_e, md0=_md0_e, y1=_y1_e, md1=_md1_e, has_cr_txt=has_cr_txt, strip_valid_dates=True)
        for attr, val in (
            ("neg_risk", is_nr),
            ("neg_risk_market_id", nrm_id),
            ("uma_resolution_status", uma_s),
            ("neg_risk_augmented", is_aug),
            ("is_other_outcome", is_oth),
            ("is_placeholder_outcome", is_ph),
            ("cancel_rule_tag", c_tag),
            ("tz_tag", tz_tag),
            ("description", m_desc or ev_desc),
            ("event_title", ev_title),
            ("oracle_feed", of),
            ("desc_rule_sig", dsig),
        ):
            setattr(r, attr, val)
        out.append(r)
    return out


def _b3_iso_ts(v: Any) -> float:
    return datetime.fromisoformat(str(v).replace("Z", "+00:00")).timestamp()


def _b3_jlist(v: Any) -> Any:
    if isinstance(v, str):
        try:
            return json.loads(v)
        except Exception:
            return []
    return v


def b3_parse_hit_event_impl(
    ev: Dict[str, Any],
    asset: str,
    horizon_group: str,
    series_slug: str,
    rung_cls: Any,
) -> List[Any]:
    if any(ev.get(k) is True for k in ("closed", "negRiskAugmented", "neg_risk_augmented")) or any(
        ev.get(k) is False for k in ("active", "enableOrderBook", "acceptingOrders", "accepting_orders")
    ):
        return []
    end_str = str(ev.get("endDate") or "")
    start_str = str(ev.get("startDate") or ev.get("creationDate") or "")
    if not end_str:
        return []
    try:
        end_ts = _b3_iso_ts(end_str)
    except Exception:
        return []

    default_dur = {"DAILY": 86400.0, "WEEKLY": 7 * 86400.0, "MONTHLY": 30 * 86400.0}.get(horizon_group, 86400.0)
    start_ts = end_ts - default_dur
    ev_st_ts = None
    if start_str:
        try:
            ev_st_ts = _b3_iso_ts(start_str)
            if end_ts - 35 * 86400.0 <= ev_st_ts < end_ts:
                start_ts = max(start_ts, ev_st_ts)
        except Exception:
            pass
    ev_title_raw = str(ev.get("title") or "")
    ev_title_l = ev_title_raw.lower()
    m_cm = _CRYPTO_MONTH_RE.search(ev_title_raw)
    if m_cm:
        try:
            from src.polymarket_research.riskless_protocol_v2_expansion import get_us_eastern_tz as _get_ny
            ny = _get_ny()
            mo_c = _CRYPTO_MONTHS[m_cm.group(1).lower()]
            yr_c = int(m_cm.group(2)) if m_cm.group(2) else datetime.fromtimestamp(end_ts - 5 * 86400.0, tz=ny).year
            start_ts = max(start_ts, datetime(yr_c, mo_c, 1, 0, 0, tzinfo=ny).timestamp())
        except Exception:
            pass

    rungs: List[Any] = []
    ev_nrm_id = str(ev.get("negRiskMarketID") or ev.get("negRiskMarketId") or ev.get("neg_risk_market_id") or "").strip()
    from src.polymarket_research.barrier_onetouch_svi_engine import parse_strike_from_text
    for m in ev.get("markets") or []:
        if any(
            m.get(k) is True
            for k in ("closed", "negRiskAugmented", "negRiskOther", "isPlaceholder", "is_other_outcome", "is_placeholder_outcome", "neg_risk_augmented")
        ) or any(m.get(k) is False for k in ("active", "enableOrderBook", "acceptingOrders", "accepting_orders")):
            continue
        mid_s = str(m.get("id") or "").strip()
        uma_s = str(m.get("umaResolutionStatus") or m.get("uma_resolution_status") or "").strip()
        if mid_s in {"6707502", "6707503"} or uma_s.lower() == "disputed":
            continue
        q = str(m.get("question") or "")
        gl = str(m.get("groupItemTitle") or "")
        q_l = q.lower()
        gl_l = gl.lower()
        desc_l_hit = f"{m.get('description') or ''} {ev.get('description') or ''}".lower()
        direction = b3_parse_barrier_direction(q, gl)
        if direction and re.search(rf"\b(?:candle\s+['\"]?{'low' if direction=='UP' else 'high'}['\"]?|{'low' if direction=='UP' else 'high'}\s+of\s+any)\b", desc_l_hit):
            continue
        strike = parse_strike_from_text(q, gl)
        if not direction or not strike or strike <= 0:
            continue
        if not _b3_4field_asset_ok(asset, q, gl, ev_title_raw, str(m.get("description") or ""), str(ev.get("description") or "")):
            continue
        if not _b3_q_gl_strike_dir_ok(q, gl, strike, direction, is_close=False):
            continue
        tz_tag = b3_extract_tz_tag(q, gl, ev_title_raw, str(m.get("description") or ""), str(ev.get("description") or ""))
        if tz_tag.startswith("CONFLICTING_TZ"):
            continue
        toks = _b3_jlist(m.get("clobTokenIds"))
        if not toks or len(toks) != 2:
            continue
        outs_raw = _b3_jlist(m.get("outcomes") or m.get("outcome_labels"))
        outs = [str(o).strip() for o in outs_raw] if isinstance(outs_raw, (list, tuple)) else []
        y_tok, n_tok = str(toks[0]), str(toks[1])
        y_idx, n_idx = 0, 1
        if outs:
            if len(outs) != 2:
                continue
            o0_l, o1_l = outs[0].lower(), outs[1].lower()
            if o0_l == "no" and o1_l == "yes":
                y_tok, n_tok = n_tok, y_tok
                y_idx, n_idx = 1, 0
            elif not (o0_l == "yes" and o1_l == "no"):
                continue

        resolved_yes: Optional[int] = None
        if m.get("closed"):
            op = _b3_jlist(m.get("outcomePrices")) if m.get("outcomePrices") is not None else None
            if isinstance(op, list) and len(op) >= 2:
                try:
                    if float(op[y_idx]) >= 0.99:
                        resolved_yes = 1
                    elif float(op[n_idx]) >= 0.99:
                        resolved_yes = 0
                except Exception:
                    pass

        m_end_ts = end_ts
        m_end_raw = m.get("endDate") or m.get("end_date_iso")
        if m_end_raw:
            try:
                m_end_cand = _b3_iso_ts(m_end_raw)
                if not math.isfinite(m_end_cand) or m_end_cand <= 0.0:
                    continue
                m_end_ts = m_end_cand
            except Exception:
                continue

        m_start_ts = min(start_ts, m_end_ts - default_dur) if m_end_ts < end_ts else start_ts
        if not start_str and m_end_ts < end_ts:
            m_start_ts = m_end_ts - default_dur
        elif m_end_ts != end_ts and ev_st_ts is not None and m_end_ts - 35 * 86400.0 <= ev_st_ts < m_end_ts:
            m_start_ts = max(m_end_ts - default_dur, ev_st_ts)
        has_m_start_date = bool(m.get("startDate"))
        has_cr_txt = ("creation of this market" in str(m.get("description") or "").lower()) or ("after market creation" in str(m.get("description") or "").lower())
        for is_created_at, m_st_raw in ((False, m.get("startDate")), (True, m.get("createdAt"))):
            if m_st_raw:
                try:
                    m_st = _b3_iso_ts(m_st_raw)
                    if 0.0 < m_st < m_end_ts:
                        if m_st < m_start_ts:
                            if ((not is_created_at) or (not has_m_start_date) or has_cr_txt) and (
                                has_cr_txt or (m_start_ts - m_st) > 300.0
                            ):
                                m_start_ts = min(m_start_ts, m_st)
                        elif m_st > m_start_ts + 300.0 or has_cr_txt:
                            m_start_ts = max(m_start_ts, min(m_end_ts - 60.0, m_st + 60.0))
                except Exception:
                    pass
        if m_start_ts >= m_end_ts:
            continue
        if not _b3_window_dates_valid(q_l, gl_l, desc_l_hit, ev_title_l, m_start_ts, m_end_ts, has_cr_txt=has_cr_txt, is_close=False, direction=direction):
            continue
        from src.polymarket_research.riskless_protocol_v2_expansion import get_us_eastern_tz as _get_ny
        _ny = _get_ny()
        _dt_st = datetime.fromtimestamp(m_start_ts + 21600.0, tz=_ny)
        _dt_en = datetime.fromtimestamp(m_end_ts - 21600.0, tz=_ny)
        _y0, _y1 = _dt_st.year, _dt_en.year
        _md0, _md1 = (_dt_st.month, _dt_st.day), (_dt_en.month, _dt_en.day)
        if _b3_has_bad_desc_or_title_clause(desc_l_hit, gl_l, ev_title_l, q_l=q, direction=direction, expected_strike=strike, y0=_y0, md0=_md0, y1=_y1, md1=_md1, has_cr_txt=has_cr_txt):
            continue

        fr_m = 0.07
        fe_m = 1.0
        try:
            from src.polymarket_research.tradfi_sports_zero_fee_engine import _extract_market_fee_rate
            if any(k in m for k in ("feeSchedule", "feeType", "feesEnabled", "takerBaseFee")):
                fr_m, fe_m = _extract_market_fee_rate(m)
        except Exception:
            pass

        is_nr = bool(m.get("negRisk") if m.get("negRisk") is not None else ev.get("negRisk", False))
        m_nrm_id = str(m.get("negRiskMarketID") or m.get("negRiskMarketId") or m.get("neg_risk_market_id") or ev_nrm_id).strip()
        is_oth = bool(m.get("negRiskOther") or m.get("is_other_outcome") or gl.strip().lower() == "other")
        if is_oth:
            continue
        is_ph = bool(m.get("isPlaceholder") or m.get("is_placeholder_outcome"))
        is_aug = bool(m.get("negRiskAugmented") or m.get("neg_risk_augmented") or ev.get("negRiskAugmented") or ev.get("neg_risk_augmented"))
        c_tag = str(m.get("cancel_rule_tag") or "").strip().upper()
        if not c_tag:
            c_tag = _b3_classify_cancel_tag(f"{q_l} {desc_l_hit}", is_nr)
        m_rs = str(m.get("resolutionSource") or m.get("resolution_source") or ev.get("resolutionSource") or ev.get("resolution_source") or "").strip()
        oracle_feed = extract_resolution_authority_signature(SimpleNamespace(resolution_source=m_rs, description=desc_l_hit)).upper()
        desc_sig_in = _b3_normalize_polymarket_hit_desc(desc_l_hit, direction=direction, is_close=False, y1=_y1, md1=_md1)
        desc_rule_sig = _b3_compute_desc_rule_sig(desc_sig_in, strike=strike, y0=_y0, md0=_md0, y1=_y1, md1=_md1, has_cr_txt=has_cr_txt, strip_valid_dates=True)
        _rung_extra: Dict[str, Any] = {}
        _rc_fields = getattr(rung_cls, "__dataclass_fields__", None)
        _full_desc_raw = f"{m.get('description') or ''} {ev.get('description') or ''}".strip()
        if not isinstance(_rc_fields, Mapping) or "description" in _rc_fields:
            _rung_extra["description"] = _full_desc_raw
        if not isinstance(_rc_fields, Mapping) or "event_title" in _rc_fields:
            _rung_extra["event_title"] = ev_title_raw
        _has_vol24_b3 = m.get("volume24hr") not in (None, "")
        _has_voltot_b3 = (m.get("volumeNum") not in (None, "")) or (m.get("volume") not in (None, ""))
        _has_gamma_vol_schema_b3 = any(
            k in m for k in ("volume24hr", "volumeNum", "volume", "liquidityNum", "liquidityClob")
        )
        try:
            _v24_b3 = max(0.0, float(m.get("volume24hr") or 0.0)) if _has_vol24_b3 else 0.0
        except (TypeError, ValueError):
            _v24_b3 = 0.0
            _has_vol24_b3 = False
        try:
            _vtot_raw_b3 = m.get("volumeNum") if m.get("volumeNum") not in (None, "") else m.get("volume")
            _vtot_b3 = max(_v24_b3, float(_vtot_raw_b3 or 0.0)) if _has_voltot_b3 else _v24_b3
        except (TypeError, ValueError):
            _vtot_b3 = _v24_b3
            _has_voltot_b3 = False
        _vol_known_b3 = bool(_has_vol24_b3 or _has_voltot_b3 or _has_gamma_vol_schema_b3)
        if not isinstance(_rc_fields, Mapping) or "volume_24hr" in _rc_fields:
            _rung_extra["volume_24hr"] = round(_v24_b3, 2)
        if not isinstance(_rc_fields, Mapping) or "volume_total" in _rc_fields:
            _rung_extra["volume_total"] = round(_vtot_b3, 2)
        if not isinstance(_rc_fields, Mapping) or "volume_known" in _rc_fields:
            _rung_extra["volume_known"] = _vol_known_b3
        if not isinstance(_rc_fields, Mapping) or "order_version" in _rc_fields:
            _ov_b3: Optional[int] = None
            try:
                from src.polymarket_research.polymarket_live_executor import infer_market_order_version as _infer_ov_b3
                _ov_b3 = _infer_ov_b3(m)
            except Exception:
                _ov_b3 = None
            _rung_extra["order_version"] = _ov_b3
        rungs.append(
            rung_cls(
                event_id=str(ev.get("id") or ""),
                series_slug=series_slug,
                horizon_group=horizon_group,
                asset=asset.upper(),
                market_id=mid_s,
                condition_id=str(m.get("conditionId") or ""),
                question=q,
                group_label=gl,
                strike=strike,
                direction=direction,
                start_ts=m_start_ts,
                end_ts=m_end_ts,
                yes_token=y_tok,
                no_token=n_tok,
                fee_rate=fr_m,
                resolved_yes=resolved_yes,
                fee_exponent=fe_m,
                neg_risk=is_nr,
                uma_resolution_status=uma_s,
                neg_risk_augmented=is_aug,
                is_other_outcome=is_oth,
                is_placeholder_outcome=is_ph,
                neg_risk_market_id=m_nrm_id,
                cancel_rule_tag=c_tag,
                tz_tag=tz_tag,
                oracle_feed=oracle_feed,
                desc_rule_sig=desc_rule_sig,
                **_rung_extra,
            )
        )
    return rungs


# ---------------------------------------------------------------------------
# 2. Explicit 4 Strict Zero-Gap 2-Leg Crypto Range-vs-Above Projections (`V7_MBKT`)
# ---------------------------------------------------------------------------

def _eval_contract_x(c: ParsedStrikeContract, x: float) -> float:
    if c.comparator == "LT":
        return 1.0 if x < c.strike_low else 0.0
    if c.comparator == "LTE":
        return 1.0 if x <= c.strike_low else 0.0
    if c.comparator == "GT":
        return 1.0 if x > c.strike_low else 0.0
    if c.comparator == "GTE":
        return 1.0 if x >= c.strike_low else 0.0
    if c.comparator == "RANGE" and c.strike_high is not None:
        ok_lo = (x >= c.strike_low) if c.lower_inclusive else (x > c.strike_low)
        ok_hi = (x <= c.strike_high) if c.upper_inclusive else (x < c.strike_high)
        return 1.0 if (ok_lo and ok_hi) else 0.0
    return 0.0


def _build_2leg_strike_states(
    ca: ParsedStrikeContract,
    cb: ParsedStrikeContract,
    *,
    is_atomic: bool,
) -> Tuple[StateSpec, ...]:
    knots_set: Set[float] = {float(ca.strike_low), float(cb.strike_low)}
    if ca.strike_high is not None:
        knots_set.add(float(ca.strike_high))
    if cb.strike_high is not None:
        knots_set.add(float(cb.strike_high))
    knots = sorted(k for k in knots_set if math.isfinite(k))
    pts: List[float] = []
    if knots:
        lo0 = knots[0]
        eps0 = max(abs(lo0) * 1e-4, 1e-4)
        pts.append(max(0.0, lo0 - eps0))
        for idx, kv in enumerate(knots):
            pts.append(kv)
            if idx + 1 < len(knots):
                kn = knots[idx + 1]
                if kn > kv:
                    pts.append(0.5 * (kv + kn))
        hi0 = knots[-1]
        eps_hi = max(abs(hi0) * 1e-4, 1e-4)
        pts.append(hi0 + eps_hi)

    states: List[StateSpec] = []
    seen_vecs: Set[Tuple[float, float]] = set()
    for idx, x in enumerate(pts):
        va = _eval_contract_x(ca, x)
        vb = _eval_contract_x(cb, x)
        if (va, vb) in seen_vecs:
            continue
        seen_vecs.add((va, vb))
        states.append(
            StateSpec(
                state_id=f"DOM_X_{idx}_{x:g}",
                instrument_payouts={
                    ca.market.yes_token_id: va,
                    ca.market.no_token_id: 1.0 - va,
                    cb.market.yes_token_id: vb,
                    cb.market.no_token_id: 1.0 - vb,
                },
                description=f"Point x={x:g}",
            )
        )

    def _cancel_yes(m: CanonicalBinaryMarket) -> float:
        tag = str(m.cancel_rule_tag or "").strip().upper()
        if tag in {"NEGRISK_YES", "CANCEL_RESOLVES_YES"}:
            return 1.0
        if tag in {"NEGRISK_NO", "CANCEL_RESOLVES_NO", "CANCEL_RESOLVES_NEITHER"} or (
            bool(m.neg_risk) and tag in {"", "50_50"}
        ):
            return 1.0 if bool(m.is_other_outcome) else 0.0
        return 0.5

    cya = _cancel_yes(ca.market)
    cyb = _cancel_yes(cb.market)
    states.append(
        StateSpec(
            state_id="DOM_VOID_SIMULTANEOUS",
            instrument_payouts={
                ca.market.yes_token_id: cya,
                ca.market.no_token_id: 1.0 - cya,
                cb.market.yes_token_id: cyb,
                cb.market.no_token_id: 1.0 - cyb,
            },
            probability=0.0,
            is_edge_or_void_state=True,
        )
    )
    if not is_atomic:
        base_vecs = list(seen_vecs)
        pv_idx = 0
        for va, vb in base_vecs:
            for pva, pvb in ((cya, vb), (va, cyb)):
                if (pva, pvb) in seen_vecs:
                    continue
                seen_vecs.add((pva, pvb))
                pv_idx += 1
                states.append(
                    StateSpec(
                        state_id=f"DOM_PARTIAL_VOID_{pv_idx}",
                        instrument_payouts={
                            ca.market.yes_token_id: pva,
                            ca.market.no_token_id: 1.0 - pva,
                            cb.market.yes_token_id: pvb,
                            cb.market.no_token_id: 1.0 - pvb,
                        },
                        probability=0.0,
                        is_edge_or_void_state=True,
                    )
                )
    return tuple(states)


def extract_crypto_range_above_zero_gap_pairs(
    cohort: Sequence[ParsedStrikeContract],
    books: Mapping[str, InstrumentOrderBook],
    verifier: Optional[UniversalArbVerifier] = None,
    *,
    holdings: Optional[Mapping[str, InventoryHolding]] = None,
    rule_issues_fn: Optional[Callable[[Sequence[CanonicalBinaryMarket]], Tuple[str, ...]]] = None,
) -> List[PolytopeCandidateResult]:
    """
    Evaluates the 4 strict zero-gap 2-leg Range-vs-Above boundary identities on a cohort:
      1. `NO(< K0) + NO(> K0)` (`LT K0` + `GT K0`)
      2. `YES(>= Km) + NO(> Km)` (`GTE Km` + `GT Km`)
      3. `NO([K1, K2)) + NO(> K2)` (or `NO(>= K2)`) with strict `upper_inclusive == False`
      4. `NO([K1, K2)) + YES(> K0)` strictly for `K0 < K1` (rejects `K0 >= K1`)

    Enforces `CLOSE_AT_EXPIRY` parity, zero rule-compatibility issues, cancel-rule parity,
    atomic NegRisk vs non-atomic `50_50` partial-void safety, V2 taker fees, and `D-007` `<= 2` legs.
    """
    if len(cohort) < 2:
        return []
    ver = verifier or UniversalArbVerifier()

    def _pair_ok(ca: ParsedStrikeContract, cb: ParsedStrikeContract) -> bool:
        if ca.market.market_id == cb.market.market_id:
            return False
        for m in (ca.market, cb.market):
            if (
                m.closed_or_archived
                or m.is_d001_disputed_quarantined()
                or not m.is_standard_yes_no
                or m.neg_risk_augmented
                or m.is_other_outcome
                or m.is_placeholder_outcome
                or not m.enable_order_book
                or not m.accepting_orders
            ):
                return False
        if ca.asset_key != cb.asset_key or ca.metric_kind != cb.metric_kind:
            return False
        if ca.obs_mode != "CLOSE_AT_EXPIRY" or cb.obs_mode != "CLOSE_AT_EXPIRY":
            return False
        if ca.oracle_feed == "UNSPECIFIED_ORACLE" or ca.oracle_feed != cb.oracle_feed:
            return False
        if abs(float(ca.cutoff_ts_utc) - float(cb.cutoff_ts_utc)) > 60.0:
            return False
        if (
            ca.tz_tag.startswith("CONFLICTING_TZ")
            or cb.tz_tag.startswith("CONFLICTING_TZ")
            or ca.tz_tag != cb.tz_tag
        ):
            return False
        tag_a = str(ca.market.cancel_rule_tag or "").strip().upper()
        tag_b = str(cb.market.cancel_rule_tag or "").strip().upper()
        if tag_a not in _KNOWN_FRECHET_CANCEL_TAGS or tag_b not in _KNOWN_FRECHET_CANCEL_TAGS:
            return False
        if tag_a != tag_b:
            return False
        if (not ca.market.neg_risk and tag_a == "50_50" and not str(getattr(ca.market, "event_id", "") or "").strip()) or (
            not cb.market.neg_risk and tag_b == "50_50" and not str(getattr(cb.market, "event_id", "") or "").strip()
        ):
            return False
        if bool(ca.market.neg_risk) != bool(cb.market.neg_risk):
            return False
        def _zgap_desc_sig(m_obj: CanonicalBinaryMarket) -> Tuple[str, ...]:
            out_z: List[str] = []
            for cl in _normalize_desc_for_parity(m_obj):
                c_z = re.sub(r"\.\s+(?:resolves\s+yes\s+if\s+<pred>|(?:upper|lower)\s+bound\s+<pred>(?:\s*[\[\(][lu,\s]+[\]\)])?)\s*$", ".", cl).strip()
                if not c_z or re.match(r"^(?:upper|lower)\s+bound\s+<pred>(?:\s*[\[\(][lu,\s]+[\]\)])?$", c_z) or re.match(r"^\s*resolves\s+yes\s+if\s+<pred>\s*\.?\s*$", c_z):
                    continue
                out_z.append(c_z)
            return tuple(out_z)
        if _zgap_desc_sig(ca.market) != _zgap_desc_sig(cb.market):
            return False
        from src.polymarket_research.v7_models_frechet_and_ladders import (
            _event_title_parity_issues,
            _extract_scalar_unit_tag,
            _has_unsafe_payout_or_half_tie_clause,
            _strike_cohort_desc_whitelist_ok,
            _v7_4field_assets_consistent,
        )
        ua, ub = _extract_scalar_unit_tag(ca.market), _extract_scalar_unit_tag(cb.market)
        if ua == "AMBIGUOUS_UNIT" or ub == "AMBIGUOUS_UNIT" or ua != ub:
            return False
        if not _end_ts_parity_ok([ca.market, cb.market]):
            return False
        if _event_title_parity_issues([ca.market, cb.market]):
            return False
        if (
            not _v7_4field_assets_consistent(ca.market)
            or not _v7_4field_assets_consistent(cb.market)
            or not _strike_cohort_desc_whitelist_ok(ca.market, unit_tag=ua)
            or not _strike_cohort_desc_whitelist_ok(cb.market, unit_tag=ub)
            or _has_unsafe_payout_or_half_tie_clause(ca.market, allow_range_tie=True)
            or _has_unsafe_payout_or_half_tie_clause(cb.market, allow_range_tie=True)
        ):
            return False
        if rule_issues_fn is not None and rule_issues_fn([ca.market, cb.market]):
            return False
        return True

    def _is_atomic_pair(ca: ParsedStrikeContract, cb: ParsedStrikeContract) -> bool:
        pair = (ca, cb)
        if any(str(c.market.cancel_rule_tag).strip().upper() == "DIVERGENT" for c in pair):
            return False
        nr_gids = {str(c.market.neg_risk_market_id or "").strip() for c in pair}
        all_valid_nr = (
            all(
                bool(c.market.neg_risk)
                and bool(str(c.market.neg_risk_market_id or "").strip())
                and not bool(c.market.neg_risk_augmented)
                for c in pair
            )
            and len(nr_gids) == 1
        )
        return all_valid_nr or all(
            str(c.market.cancel_rule_tag).strip().upper() == "ATOMIC_COHORT" for c in pair
        )

    pairs_to_test: List[Tuple[str, ParsedStrikeContract, str, ParsedStrikeContract, str]] = []
    seen_keys: Set[Tuple[str, str]] = set()
    n = len(cohort)
    for i in range(n):
        for j in range(n):
            if i == j:
                continue
            ca, cb = cohort[i], cohort[j]
            if not _pair_ok(ca, cb):
                continue
            # Identity 1: NO(< K0) + NO(> K0)
            if ca.comparator == "LT" and cb.comparator == "GT" and abs(ca.strike_low - cb.strike_low) <= 1e-9:
                k_pair = tuple(sorted((ca.market.no_token_id, cb.market.no_token_id)))
                if k_pair not in seen_keys:
                    seen_keys.add(k_pair)
                    pairs_to_test.append(("NO_LT_NO_GT", ca, ca.market.no_token_id, cb, cb.market.no_token_id))
            # Identity 2: YES(>= Km) + NO(> Km)
            if ca.comparator == "GTE" and cb.comparator == "GT" and abs(ca.strike_low - cb.strike_low) <= 1e-9:
                k_pair = (ca.market.yes_token_id, cb.market.no_token_id)
                if k_pair not in seen_keys:
                    seen_keys.add(k_pair)
                    pairs_to_test.append(("YES_GTE_NO_GT", ca, ca.market.yes_token_id, cb, cb.market.no_token_id))
            # Identity 3: NO([K1, K2)) + NO(> K2) or NO(>= K2)
            if (
                ca.comparator == "RANGE"
                and not ca.upper_inclusive
                and ca.strike_high is not None
                and cb.comparator in {"GT", "GTE"}
                and abs(float(ca.strike_high) - cb.strike_low) <= 1e-9
            ):
                k_pair = (ca.market.no_token_id, cb.market.no_token_id)
                if k_pair not in seen_keys:
                    seen_keys.add(k_pair)
                    pairs_to_test.append(("NO_RNG_NO_GT_K2", ca, ca.market.no_token_id, cb, cb.market.no_token_id))
            # Identity 4: NO([K1, K2)) + YES(> K0) strictly for K0 < K1
            if (
                ca.comparator == "RANGE"
                and cb.comparator in {"GT", "GTE"}
                and cb.strike_low < ca.strike_low - 1e-9
            ):
                k_pair = (ca.market.no_token_id, cb.market.yes_token_id)
                if k_pair not in seen_keys:
                    seen_keys.add(k_pair)
                    pairs_to_test.append(("NO_RNG_YES_GT_K0", ca, ca.market.no_token_id, cb, cb.market.yes_token_id))

    out: List[PolytopeCandidateResult] = []
    for ident_tag, ca, tok_a, cb, tok_b in pairs_to_test:
        if tok_a not in books or tok_b not in books:
            continue
        is_atom = _is_atomic_pair(ca, cb)
        states = _build_2leg_strike_states(ca, cb, is_atomic=is_atom)
        cand = CandidateStructure(
            candidate_id=f"V7_MBKT_2L_{ident_tag}_{ca.market.market_id}_{cb.market.market_id}",
            family="V7_MBKT_INTERVAL_PARTITION",
            legs=(
                ActionLeg(ActionType.BUY_CLOB, tok_a, market_id=ca.market.market_id, label=ca.market.group_item_title or ca.market.question[:28]),
                ActionLeg(ActionType.BUY_CLOB, tok_b, market_id=cb.market.market_id, label=cb.market.group_item_title or cb.market.question[:28]),
            ),
            states=states,
            rule_verified=True,
        )
        proof = ver.verify_and_simulate(cand, books, holdings=holdings)
        if (
            proof.is_mathematically_proven_arb
            and proof.opportunity_class in (OpportunityClass.CLASS_A, OpportunityClass.CLASS_B)
            and proof.min_state_net_payoff_usd > 0.0
        ):
            out.append(
                PolytopeCandidateResult(
                    candidate=cand,
                    proof=proof,
                    lp_objective_usd=round(float(proof.four_value_ledger.executable_l2_net_usd), 6),
                    frank_wolfe=FrankWolfeResult(mu_star=(), bregman_kl_divergence=0.0, l_inf_mispricing=0.0, active_vertex_weights=(), iterations=0, converged=True),
                    num_clob_legs=2,
                    is_atomic_ctf_or_negrisk=is_atom,
                    used_cutting_plane_iterations=0,
                )
            )
    return out


# ---------------------------------------------------------------------------
# 3. Live 2-Leg Fréchet Conjunction Extractor (`V7_FRECHET_POLYTOPE_ARB`)
# ---------------------------------------------------------------------------

_ISO_CUR_RE_PART = (
    r"(?:usd|eur|gbp|jpy|cad|aud|nzd|chf|cny|rmb|hkd|sgd|inr|krw|rub|try|ils|php|uah|vnd|ngn|thb|"
    r"mxn|brl|zar|sek|nok|dkk|pln|czk|huf|btc|eth|sol|usdt|usdc)"
)
_GEN_SIGN_CUR_PREFIX_RE = rf"(?:[a-z]{{1,10}}\$?\s*(?:[{_ALL_SC_ESC}]\s*)?|[{_ALL_SC_ESC}]\s*)"
_CUR_OR_DIGIT_RE = rf"(?:{_GEN_SIGN_CUR_PREFIX_RE})?\d"
_NUM_CUR_PREFIX_RE = rf"(?:[{_ALL_SC_ESC}]|[a-z]{{1,6}}\$|{_ISO_CUR_RE_PART}(?=\s*\d))"

_UNICODE_WS_RE = re.compile(r"[\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]+")

_NAMED_CURRENCY_TOKENS: Dict[str, str] = {
    "\u00a2": "cent", "\u20ac": "eur", "\u00a3": "gbp", "\u00a5": "jpy",
    "\u20b9": "inr", "\u20a9": "krw", "\u20bf": "btc", "\u20bd": "rub",
    "\u20ba": "try", "\u20aa": "ils", "\u20b1": "php", "\u20b4": "uah",
    "\u20ab": "vnd", "\u20a6": "ngn", "\u0e3f": "thb", "\u20ae": "mnt",
    "\u20a1": "crc", "\u20a3": "frf", "\u20a4": "lira", "\u20a7": "pts",
    "\u20a8": "rs", "\u20ad": "lak", "\u20b2": "pyg", "\u20b5": "ghs",
    "\u20b8": "kzt", "\u20bc": "azn", "\u20be": "gel", "\u09f3": "bdt",
    "\ufdfc": "irr",
}

_CONJ_SPLIT_RE = re.compile(r",?\s+(?:AND|&)\s+", re.IGNORECASE)
_FRECHET_NEGATION_RE = re.compile(
    r"\b(?:not|never|no|none|nothing|nowhere|nobody|no-one|no\s+one|"
    r"won't|can't|cannot|doesn't|isn't|wasn't|aren't|hasn't|haven't|didn't|"
    r"shouldn't|wouldn't|couldn't|weren't|hadn't|mustn't|needn't|shan't|ain't|"
    r"without|unless|neither|nor|hardly|scarcely|barely|seldom|rarely|"
    r"unable|unlikely|impossible|fail(?:s|ed|ing|ure)?|refuse(?:s|d|ing)?|"
    r"miss(?:es|ed|ing)?|reject(?:s|ed|ing)?|avoid(?:s|ed|ing)?|"
    r"lack(?:s|ed|ing)?|prevent(?:s|ed|ing)?|prohibit(?:s|ed|ing)?|"
    r"forbid(?:s|den)?|veto(?:es|ed|ing)?|except(?:ing)?)\b"
    r"|\bnon-|\banti-|[a-z]+n['’]t\b",
    re.IGNORECASE,
)
_FRECHET_CONDITIONAL_RE = re.compile(
    r"\b(?:if|otherwise|else|combined|in\s+total|altogether|collectively|together|"
    r"totaling|totalling|aggregate(?:d|ly)?|in\s+aggregate|cumulative(?:ly)?|"
    r"in\s+combination|as\s+a\s+whole|overall|jointly|mutually|"
    r"simultaneously|concurrently|respectively|in\s+sum|net\s+of|on\s+average|on\s+balance|"
    r"regardless(?:\s+of)?|irrespective(?:\s+of)?|instead(?:\s+of)?|rather\s+than|"
    r"even\s+if|only\s+if|except\s+(?:if|for|when|where|that|under)|"
    r"provided(?:\s+that)?|providing(?:\s+that)?|assuming(?:\s+that)?|"
    r"supposing(?:\s+that)?|presuming(?:\s+that)?|given|"
    r"subject\s+to|contingent\s+(?:on|upon)|depend(?:ing|ent|s)?\s+(?:on|upon)|"
    r"condition(?:ed|al|ally)?|on\s+(?:the\s+)?condition(?:\s+that)?|"
    r"as\s+long\s+as|so\s+long\s+as|as\s+soon\s+as|in\s+case|"
    r"in\s+the\s+event(?:\s+that|\s+of)?|once|whenever|wherever|when|"
    r"while|whilst|whereas|until|till|til|barring|despite|in\s+spite\s+of|"
    r"notwithstanding|as\s+opposed\s+to|in\s+lieu\s+of|in\s+place\s+of|albeit|"
    r"though|although|however|nevertheless|nonetheless|"
    r"whether(?:\s+or\s+not)?|including|includes|included|inclusive(?:\s+of)?|"
    r"excluding|excludes|excluded|exclusive(?:\s+of)?|save\s+for|other\s+than|push(?:es)?|half|tie[sd]?|draw|nothing|forfeit\w*|cents?|"
    r"worthless|n/a|unknown|undetermined|disqualif\w*|ineligible|invalid|pro\s+forma|vice\s+versa|ex\s+(?:ante|post)|worldwide|nationwide|statewide|globally|on[-\s]?chain|off[-\s]?chain|post[-\s]?split|pre[-\s]?split|"
    r"apart\s+from|aside\s+from|either|"
    r"unofficially|officially|reportedly|allegedly|tentatively|preliminarily|supposedly|"
    r"rumored|theoretically|potentially|hypothetically|provisionally|ostensibly|"
    r"apparently|presumably|arguably|conceivably|nominally|strictly\s+speaking|off\s+the\s+record|"
    r"halftime|half-time|(?:first|second|third|fourth|1st|2nd|3rd|4th)\s+(?:half|quarter|period|inning|set|map)|"
    r"preseason|pre-season|postseason|post-season|exhibition|friendl(?:y|ies)|"
    r"overtime|extra\s+time|playoffs?|scrimmage|knockout|shootout|on\s+aggregate|"
    r"under\s+(?:[a-z]+\s+){0,3}rules?|according\s+to|"
    r"solely|exclusively|purely|merely|individually|separately|independently|"
    r"sequentially|consecutively|alternatively|conversely|both|each|every|sum|"
    r"penalt(?:y|ies)|sudden\s+death|\d*ot|total(?:s|ed|ing|ling)?|"
    r"he|she|they|him|her|them|his|hers|their|theirs|himself|herself|themselves|"
    r"it|its|itself|this(?!\s+(?:week|month|year|season|quarter|weekend|half|period|game|match|round|series|inning|set|map)\b)|"
    r"that|these|those|such|intraday|the\s+(?:former|latter)|"
    r"thereafter|subsequently|beforehand|meanwhile|meantime|afterwards?|previously|formerly|hereafter|heretofore|thenceforth|thereupon|"
    r"yoy|mom|qoq|wow|dod|ytd|mtd|qtd|y/y|m/m|q/q|w/w|d/d|"
    r"(?:year|month|quarter|week|day)[-\s]+over[-\s]+(?:year|month|quarter|week|day)|"
    r"(?:year|month|quarter|week)[-\s]+to[-\s]+date|annualized|seasonally[-\s]+adjusted|non[-\s]+seasonally[-\s]+adjusted|unadjusted|"
    r"again|anymore|any\s+more|already|initially|originally|eventually|finally|ultimately|still|yet|back[-\s]+to[-\s]+back|in\s+a\s+row|as\s+well|too|"
    r"real\s+(?:gdp|cpi|pce|rates?|yields?|returns?|income|growth|terms|value|dollars?)|"
    r"[a-z]+(?:ically|ually|ially|nally|ively|ently|ously|ately|rily)|"
    r"(?!(?:july|italy|family|supply|rally|assembly|ally|valley|belly|bully|folly|jelly|lily|monopoly|anomaly|homily|tally|alley|galley|medley|pulley|trolley|volley|parley|fly|reply)\b)[a-z]{3,}ly|"
    r"[a-z]+-[a-z]+(?:-[a-z]+)*|"
    r"only|pro\s+forma|vice\s+versa|ex\s+(?:ante|post)|per\s+se|ad\s+hoc|de\s+(?:facto|jure)|pari\s+passu|bona\s+fide|pro\s+rata|"
    r"worldwide|nationwide|statewide|citywide|global|domestic|international|regional|local|adjusted|unadjusted|diluted|undiluted|consolidated|standalone|"
    r"ahead\s+of|due\s+to|because\s+of|owing\s+to|thanks\s+to|first|twice|thrice)\b"
    r"|\b(?:offshore|onshore|overseas|abroad|preliminar\w*|tentative\w*|provisional\w*|revised|finalized|"
    r"estimated|estimate|consensus|implied|forecast(?:ed)?|projected|projection|median|mean|average|avg|"
    r"vwap|twap|ema|sma|midpoint|rounded|unrounded|truncated|pretax|pre[-\s]?tax|aftertax|after[-\s]?tax|"
    r"ifrs|audited|unaudited|restated|normalized|after[-\s]?hours|pre[-\s]?market|extended[-\s]?hours|"
    r"overnight|post[-\s]?market|smoothed|weighted|payout|payoff|backup|discretion|waiver|committee|"
    r"holiday|dividend|spinoff|circuit\s+breaker|override|arbiter|panel|judge|ruling|determination|"
    r"adjustment|settlement)\b"
    r"|(?<!\w)'til\b|\b(?:incl|excl)\.(?=\s|$)|(?<!\w)w/o(?!\w)|(?-i:\breal\b)(?=\s*[?.!]*$)"
    r"|(?<!\d/)\b\d+\s*/\s*\d+(?!/\d)"
    r"|\b\d+(?:\.\d+)?\s*-?\s*(?:for|to)\s*-?\s*\d+(?:\.\d+)?\b"
    r"|\b\d+(?:\.\d+)?\s+(?:in|of|out\s+of|per|vs\.?|v\.?)\s+\d+(?:\.\d+)?\b"
    r"|(?:\b\d+\s+:\s*\d+|\b\d+\s*:\s+\d+|\b\d+:\d(?!\d)|\b\d+:\d{3,}|\b(?:2[4-9]|[3-9]\d|\d{3,}):\d{2}\b|\b\d+:[6-9]\d\b|\b\d+:\d{2}(?::\d{2})?\b(?!\s*(?:a\.?m\.?|p\.?m\.?|et|est|edt|pt|pst|pdt|ct|cst|cdt|mt|mst|mdt|utc|gmt|cet|cest|eet|bst|jst|hkt|kst|sgt|aet)\b))"
    r"|\d+(?:\.\d+)?\s*(?:bps?|basis\s+points?)\s*(?:\+|/|and|or|,)\s*\d+(?:\.\d+)?(?:\s*(?:bps?|basis\s+points?))?(?=\W|$)"
    r"|\d+(?:\.\d+)?\s*(?:and|or|[-\u2013~])\s*\d+(?:\.\d+)?\s*(?:bps?|basis\s+points?)\b"
    r"|(?:^|\W)[+\-~\u2248]\s*\d+(?:\.\d+)?\s*(?:bps?|basis\s+points?)(?=\W|$)"
    r"|(?:>=|<=|>|<|\u2264|\u2265)\s*\d+(?:\.\d+)?\s*(?:bps?|basis\s+points?)\b"
    r"|\b(?:approx(?:\.|imately)?|roughly|circa|advances|advancing|advanced|expand(?:s|ed|ing)?|supersiz(?:e[sd]?|ing)?|oversiz(?:e[sd]?|ing)?|outsiz(?:e[sd]?|ing)?|quadrupl(?:e[sd]?|ing)?|quintupl(?:e[sd]?|ing)?|tripl(?:e[sd]?|ing)?|doubl(?:e[sd]?|ing)?|halv(?:e[sd]?|ing)?|leverag(?:e[sd]?|ing)?|multipl(?:ier|y|ies|ied|ying)|jumbo|boosted|bonus|enhanced|reduced|tiered|staged|tranche|prorated|scaled|blended|capped|floored|[a-z]+fold|\d+-?fold)\b"
    r"|(?:(?:^|\W)x\s*\d+(?:\.\d+)?(?=\W|$)|\b(?:[1-9]\d*(?:\.\d+)?|0\.\d+)\s*x[a-z]*\b|(?<!\b0)(?<=\d)x\s*\d+(?:\.\d+)?(?![a-z])|\u00d7)"
    r"|(?<![\$\d.])\b0\.\d+\b(?!\s*(?:%|percent(?:age)?|bps?|bp|°|[fc]\b))"
    r"|¢|[\u00bc-\u00be\u2150-\u215e]|(?<!°)(?:^|\W)\d+(?:\.\d+)?(?-i:c(?=\W|$))",
    re.IGNORECASE,
)
_HEAD_FRAMING_PREP_RE = re.compile(
    r"^(?:during|in|on|at|by|for|under|within|throughout|amid|amidst|among|"
    r"following|before|after|until|till|'til|til|since|from|through|thru|"
    r"per|via|over|across|around|upon|between|beyond|against|without|with|"
    r"despite|given|assuming|supposing|presuming|provided|providing|unless|"
    r"if|when|whenever|where|wherever|while|whilst|whereas|once|whether|"
    r"only|suppose|say|hypothetically|overall|generally|strictly|officially|unofficially|"
    r"reportedly|allegedly|tentatively|preliminarily|supposedly|theoretically|potentially|"
    r"conditionally|provisionally|jointly|collectively|combined|together|"
    r"(?:this|next|last)\s+(?:week|month|year|season|quarter|weekend|half|period|game|match|round|series|inning|set|map)|"
    r"(?:game|match|round|week|quarter|period|inning|set|map)\s+\d+)\b(?!-)",
    re.IGNORECASE,
)
_SAFE_LEAD_AUX_MODAL_RE = re.compile(
    r"^(?:will|does|do|did|is|are|was|has|have|can|could|would)\b",
    re.IGNORECASE,
)
_LEAD_AUX_MODAL_RE = _SAFE_LEAD_AUX_MODAL_RE
_BAD_LEAD_COND_MODAL_RE = re.compile(
    r"^(?:were|had|should|shall|may|might|must)\b",
    re.IGNORECASE,
)
_MID_AUX_MODAL_RE = re.compile(
    r"\b(?:will|shall|would|could|should|can|may|might|must|do|does|did|is|are|was|were|has|have|had)\b|(?:'ll|'d)\b",
    re.IGNORECASE,
)
_SCOPE_MARKER_RE = re.compile(
    r"\b(?:"
    r"q[1-4](?:\s+\d{4})?|h[12](?:\s+\d{4})?|\d*ot|"
    r"yoy|mom|qoq|wow|dod|ytd|mtd|qtd|y/y|m/m|q/q|w/w|d/d|"
    r"(?:year|month|quarter|week|day)[-\s]+over[-\s]+(?:year|month|quarter|week|day)|"
    r"(?:year|month|quarter|week)[-\s]+to[-\s]+date|annualized|seasonally[-\s]+adjusted|non[-\s]+seasonally[-\s]+adjusted|unadjusted|"
    r"nominal|core|headline|sa|nsa|ttm|ltm|ntm|again|anymore|any\s+more|already|initially|previously|originally|eventually|finally|ultimately|still|yet|as\s+well|too|"
    r"[a-z]+(?:ically|ually|ially|nally|ively|ently|ously|ately|rily)|"
    r"(?:first|second|third|fourth|fifth|1st|2nd|3rd|4th|5th)\s+(?:half|quarter|period|inning|set|map|game|round|leg|frame|over)|"
    r"halftime|half-time|regulation|regular\s+season|postseason|preseason|playoffs?|finals?|semifinals?|quarterfinals?|"
    r"(?:this|next|last)\s+(?:week|month|year|season|quarter|weekend|half|period|game|match|round|series|inning|set|map)|"
    r"(?:game|match|round|week|quarter|period|inning|set|map|leg|stage|heat|race|day|night)\s+\d+|"
    r"today|tonight|tomorrow|yesterday|(?:mon|tues|wednes|thurs|fri|satur|sun)day|"
    r"(?:in|during|for|at|by|before|after|until|till|'til|til|through|thru|within|over|since|from|on|as\s+of|prior\s+to|following|upon|amid(?:st)?|ahead\s+of|due\s+to|because\s+of|owing\s+to|thanks\s+to)\s+"
    r"(?:the\s+)?(?:\d{4}|(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|"
    r"aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b"
    r"(?:\s+\d{1,2}(?:st|nd|rd|th)?(?:,?\s+\d{4})?|\s+\d{4})?|"
    r"\d+\s+(?:days?|weeks?|months?|years?|hours?|minutes?|quarters?))|"
    r"(?:on|during|at|before|after|until|till|'til|til|through|thru|prior\s+to|following|upon|amid(?:st)?|by|in|for)\s+"
    r"(?:(?:the|this|next|last|that|a|an)\s+)?(?:[a-z0-9'\-]+\s+){0,2}"
    r"(?:day|night|morning|afternoon|evening|noon|midnight|weekend|week|month|year|quarter|season|half|period|inning|set|map|game|match|round|series|"
    r"finals?|semifinals?|quarterfinals?|playoffs?|overtime|ot|halftime|half-time|election|inauguration|primary|caucus|debate|summit|meeting|conference|"
    r"hearing|trial|verdict|vote|referendum|deadline|launch|release|draft|kickoff|tipoff|buzzer|open|close|opening|closing|settlement|expir(?:ation|y)|"
    r"shutdown|recession|holiday|christmas|thanksgiving|easter|eve)|"
    r"(?:on|during|at|before|after|prior\s+to|following|until|till|'til|til|through|thru|amid(?:st)?|"
    r"in|for|by|under|with|within|since|from|upon|via|against|versus|vs\.?|over|between|across|ahead\s+of|due\s+to|because\s+of|owing\s+to|thanks\s+to|"
    r"among|amongst|around|beyond|past|throughout|per|pending|as\s+of)\s+"
    r"(?!least\b|most\b|best\b|worst\b|par\b|all\b)"
    r"(?:(?:the|this|next|last|that|a|an)\s+)?"
    r"(?:[<>~]=?\s*)?[^\s?.!,;]+(?:\.[^\s?.!,;]+)*"
    r"(?:\s+[^\s?!]+){0,7}(?=[?.!\s]*$)"
    r")(?!\w)",
    re.IGNORECASE,
)
_MONTH_ABBR_DOT_RE = re.compile(
    r"\b(jan|feb|mar|apr|jun|jul|aug|sep|sept|oct|nov|dec)\.(?=\s+\d{1,2}\b)",
    re.IGNORECASE,
)
_SIGN_POS_RE = re.compile(rf"(?<!\w)\+\s*(?={_CUR_OR_DIGIT_RE})", re.IGNORECASE)
_SIGN_NEG_RE = re.compile(rf"(?<!\w)-\s*(?={_CUR_OR_DIGIT_RE})", re.IGNORECASE)
_SIGN_PM_RE = re.compile(rf"\u00b1\s*(?={_CUR_OR_DIGIT_RE})", re.IGNORECASE)
_SIGN_MP_RE = re.compile(rf"\u2213\s*(?={_CUR_OR_DIGIT_RE})", re.IGNORECASE)
_FRECHET_NUM_UNIT_RE = re.compile(
    rf"(?:(?<![\w+\-\u00b1\u2213~])[+\-\u00b1\u2213~]+\s*(?:{_GEN_SIGN_CUR_PREFIX_RE})?|(?:{_NUM_CUR_PREFIX_RE}\s*)?)"
    rf"(?:\d+(?:,\d{{3}})*(?:\.\d+)?|\.\d+)"
    rf"(?:\s*(?:%|(?:basis\s+points?|bps?|k|m|b|t|°[fc]|deg\s*[fc]|[cf])(?![a-z])|[{_NON_USD_SC_ESC}\u2030\u2031]))?"
    rf"(?:\+(?!\s*(?:[{_ALL_SC_ESC}]|\d)))?",
    re.IGNORECASE,
)
_THOUSANDS_COMMA_RE = re.compile(r"(?<=\d),(?=\d{3}\b)")
_MONTH_DAY_COMMA_RE = re.compile(
    r"(\b(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|"
    r"aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\.?\s+\d{1,2}),(?=\s+\d{4}\b)",
    re.IGNORECASE,
)
_SIBLING_CLOCK_TIME_RE = re.compile(
    r"\b(?:[01]?\d|2[0-3]):[0-5]\d(?::[0-5]\d)?\s*(?:a\.?m\.?|p\.?m\.?|et|est|edt|pt|pst|pdt|ct|cst|cdt|mt|mst|mdt|utc|gmt|cet|cest|eet|bst|jst|hkt|kst|sgt|aet)\b",
    re.IGNORECASE,
)
_SIBLING_QUALIFIER_PUNCT_RE = re.compile(
    r"[,;\(\)\[\]\{\}\*\u2014\u2015\"`]|--|:|(?<![a-z])'|'(?![a-z])|\?|(?<!\d)\.(?!\d)"
)
_ASCII_OP_TOKEN_MAP: Tuple[Tuple[str, str], ...] = (
    ("!=", " neq "),
    ("<>", " neq "),
    (">=", " gte "),
    ("<=", " lte "),
    ("==", " eq "),
    ("=~", " approx_eq "),
    ("~=", " approx_eq "),
    ("->", " arrow "),
    ("=>", " fatarrow "),
    ("&&", " andand "),
    ("||", " oror "),
    ("**", " pow "),
    ("//", " dblslash "),
    ("<<", " ll "),
    (">>", " gg "),
    (">", " gt "),
    ("<", " lt "),
    ("=", " eq "),
    ("%", " pct "),
    ("~", " approx "),
    ("+", " plus "),
    ("!", " bang "),
    ("^", " caret "),
    ("/", " slash "),
    ("@", " at_sym "),
    ("#", " hash_sym "),
    ("*", " star "),
    ("&", " amp "),
    ("|", " pipe "),
    ("(", " lparen "),
    (")", " rparen "),
    ("[", " lbrack "),
    ("]", " rbrack "),
    ("{", " lbrace "),
    ("}", " rbrace "),
    (",", " comma "),
    (";", " semi "),
    (":", " colon "),
    ("\\", " bslash "),
    ("_", " under "),
    ("`", " backtick "),
    ('"', " quote "),
    ("'", " squote "),
    ("-", " dash "),
    ("$", " usd_sym "),
    (".", " dot "),
)
_KNOWN_FRECHET_CANCEL_TAGS = frozenset({
    "50_50",
    "NEGRISK_NO",
    "NEGRISK_YES",
    "CANCEL_RESOLVES_YES",
    "CANCEL_RESOLVES_NO",
    "ATOMIC_COHORT",
})


def _canonicalize_frechet_surface(text: str) -> str:
    s = str(text or "")
    s = _ZERO_WIDTH_RE.sub("", s)
    if any(ord(ch) > 127 for ch in s):
        s = "".join(ch for ch in s if unicodedata.category(ch) != "Cf")
    s = _UNICODE_WS_RE.sub(" ", s)
    if any(ord(ch) > 127 for ch in s):
        s = "".join(
            f" {ch} " if (ord(ch) > 127 and unicodedata.category(ch) == "No") else ch
            for ch in s
        )
    s = unicodedata.normalize("NFKC", s)
    s = s.translate(_DASH_TRANS)
    s = re.sub(r"(?<!\w)\+\s*/\s*-", " \u00b1 ", s)
    s = re.sub(r"(?<!\w)-\s*/\s*\+", " \u2213 ", s)
    s = re.sub(r"(?<!\d)\.(\d+)", r"0.\1", s)
    return s


def _has_disqualifying_frechet_syntax(text: str) -> bool:
    raw_s = str(text or "")
    if re.search(r"[\u00bc-\u00be\u2150-\u215e¢]", raw_s):
        return True
    s = _canonicalize_frechet_surface(raw_s)
    return bool(
        _FRECHET_NEGATION_RE.search(s)
        or _FRECHET_CONDITIONAL_RE.search(s)
        or re.search(r"\bor\b", s, re.I)
        or re.search(r"[~\u00ac]|--+|!(?!=)", s)
    )


def _has_sibling_qualifier_punct(clause: str) -> bool:
    s = str(clause or "")
    if "\u2014" in s or "\u2015" in s:
        return True
    s = _canonicalize_frechet_surface(s).strip()
    s = re.sub(r"\?\s*$", "", s)
    s = _MONTH_ABBR_DOT_RE.sub(r"\1", s)
    s = _THOUSANDS_COMMA_RE.sub("", s)
    s = _MONTH_DAY_COMMA_RE.sub(r"\1", s)
    s = _SIBLING_CLOCK_TIME_RE.sub(" ", s)
    return bool(_SIBLING_QUALIFIER_PUNCT_RE.search(s))


def _has_head_framing_in_clause(cl_a: str) -> bool:
    s = _canonicalize_frechet_surface(cl_a).strip()
    if not s:
        return True
    if _HEAD_FRAMING_PREP_RE.match(s):
        return True
    m_lead = _SAFE_LEAD_AUX_MODAL_RE.match(s)
    if not m_lead:
        return True
    rest = s[m_lead.end():].strip()
    if not rest:
        return True
    if _HEAD_FRAMING_PREP_RE.match(rest):
        return True
    if _MID_AUX_MODAL_RE.search(rest):
        return True
    return False


def _has_disqualifying_clause_b_modal(cl_b: str) -> bool:
    s = _canonicalize_frechet_surface(cl_b).strip()
    if not s:
        return True
    if _BAD_LEAD_COND_MODAL_RE.match(s) or _HEAD_FRAMING_PREP_RE.match(s):
        return True
    m_lead = _SAFE_LEAD_AUX_MODAL_RE.match(s)
    rest = s[m_lead.end():].strip() if m_lead else s
    if not rest:
        return True
    if _HEAD_FRAMING_PREP_RE.match(rest) or _MID_AUX_MODAL_RE.search(rest):
        return True
    return False


_FRECHET_BENIGN_TRAIL_METRIC_WORDS = frozenset({
    "bps", "bp", "basis", "point", "points", "pt", "pts",
    "percent", "pct", "usd", "usdt", "usdc", "eur", "gbp", "jpy", "cad", "aud", "chf",
    "dollars", "euros", "pounds", "yen", "degrees", "deg", "f", "c",
})
_FRECHET_QUALIFIER_WORDS = frozenset({
    "spot", "perp", "perps", "perpetual", "futures", "forward", "forwards", "dex", "cex",
    "fdv", "fully", "diluted", "valuation", "mcap", "tvl", "eps", "gaap", "ifrs",
    "ebitda", "ebit", "close", "closing", "closed", "settlement", "settled", "open", "opening",
    "mark", "index", "core", "headline", "nominal", "real", "offshore", "onshore",
    "preliminary", "tentative", "provisional", "revised", "finalized", "estimated", "estimate",
    "consensus", "implied", "forecast", "forecasted", "projected", "projection",
    "median", "mean", "average", "avg", "vwap", "twap", "ema", "sma", "midpoint",
    "rounded", "unrounded", "truncated", "pretax", "aftertax", "audited", "unaudited",
    "restated", "normalized", "adjusted", "unadjusted", "consolidated", "standalone",
    "intraday", "afterhours", "premarket", "overnight", "postmarket", "smoothed", "weighted",
    "backup", "payout", "payoff", "waiver", "committee", "discretion",
    "flash", "initial", "unrevised", "unofficial", "official", "final",
    "peak", "trough", "highest", "lowest", "max", "maximum", "min", "minimum",
    "gross", "actual", "expected", "anticipated", "trimmed", "harmonized", "chained",
    "ath", "atl", "whisper", "1m", "5m", "15m", "1h", "4h",
    "high", "low", "partial", "partially", "capped", "floored", "interim", "banded", "collared",
    "prorated", "scaled", "blended", "composite", "unscheduled", "emergency", "intermeeting",
    "surprise", "unanimous", "split", "indicative", "guided", "effective", "net", "cumulative",
    "conditional", "conditionally", "24h", "7d", "30d", "weekly", "monthly", "daily", "quarterly",
    "annual", "yearly", "hourly",
    "advanced", "jumbo", "double", "triple", "quadruple", "quintuple", "single", "half",
    "mini", "micro", "mega", "supersized", "oversized", "outsize", "outsized", "extra",
    "additional", "further", "consecutive", "successive", "aggregate", "combined", "total",
    "sweep", "series", "exact", "precise", "unexpected", "shock", "snap", "special",
    "step", "tiered", "staged", "tranche", "multi", "multiple", "bonus", "boosted",
    "enhanced", "reduced", "halved", "doubled", "tripled",
})
_FRECHET_MACRO_PCT_SUBJ_RE = re.compile(
    r"\b(?:cpi|pce|gdp|inflation|unemployment|yields?|apr|apy|dominance|market\s+share|tariff|tax|interest\s+rates?|policy\s+rate|fed\s+funds\s+rate|approval(?:\s+rating)?)\b",
    re.I,
)
_FRECHET_MACRO_PCT_COMP_RE = re.compile(
    r"(?:\b(?:above|below|over|under|between|exceed|at\s+least|at\s+most|more\s+than|less\s+than|higher\s+than|lower\s+than|grow|rise|fall|drop|cut|hike|print)\b|>=|<=|>|<|\u2264|\u2265)",
    re.I,
)
_FRECHET_PAYOUT_PCT_RE = re.compile(r"\b(?:payout|payoff|pays?|settl\w*|resolv\w*|worth|return\w*|redeem\w*|pro\s+rata)\b", re.I)


_FRECHET_PCT_NUMBER_RE = re.compile(r"(?:[+\-\u00b1]?\s*\d+(?:\.\d+)?\s*(?:%|percent(?:age)?)(?=\W|$))", re.I)
_FRECHET_VALID_PCT_PHRASE_RE = re.compile(
    r"(?:\b(?:above|below|over|under|between|exceed(?:s)?|at\s+least|at\s+most|(?:more|less|higher|lower)\s+than|"
    r"grow(?:s)?|rise(?:s)?|fall(?:s)?|drop(?:s)?|cut(?:s)?|hike(?:s)?|print(?:s)?|by)\b|>=|<=|>|<|\u2264|\u2265)"
    r"\s*[+\-\u00b1]?\s*\d+(?:\.\d+)?\s*(?:%|percent(?:age)?)"
    r"(?:\s+and\s+[+\-\u00b1]?\s*\d+(?:\.\d+)?\s*(?:%|percent(?:age)?))?(?=\W|$)",
    re.I,
)
_FR_MACRO_NOUN_RE = re.compile(
    r"\b(?:cpi|pce|gdp|inflation|unemployment|payrolls|nfp|jobless\s+claims|rates?|yields?|apr|apy|dominance|tariff|margin|profit|revenue|eps|ebitda|volume|supply|tvl|fdv|mcap)\b",
    re.I,
)
_FR_ALLOWED_PRE_MACRO_WORDS = frozenset({
    "will", "does", "do", "did", "is", "are", "was", "has", "have", "can", "could", "would",
    "the", "a", "an", "and", "in", "on", "by", "for", "of", "to", "at", "from", "under", "above", "below", "over",
    "stay", "remain", "exceed", "exceeds", "reach", "reaches", "hit", "hits", "rise", "rises", "fall", "falls",
    "drop", "drops", "grow", "grows", "print", "prints", "cut", "cuts", "hike", "hikes",
    "us", "uk", "eu", "eurozone", "united", "states", "china", "chinese", "japan", "japanese", "canada", "canadian",
    "fed", "federal", "reserve", "fomc", "policy", "interest", "funds", "treasury", "annual", "benchmark",
    "10-year", "2-year", "5-year", "30-year", "10", "2", "5", "30", "year",
})
_FR_PRICE_STRIKE_VERBS = (
    r"(?:\b(?:hit(?:s)?|reach(?:es)?|touch(?:es)?|exceed(?:s)?|surpass(?:es)?|"
    r"above|below|over|under|at\s+least|at\s+most|more\s+than|less\s+than|higher\s+than|lower\s+than)\b"
    r"|>=|<=|>|<|\u2264|\u2265)"
)


def _frechet_pct_clause_ok(clause: str, *, require_macro_subj: bool = True) -> bool:
    s = _canonicalize_frechet_surface(clause)
    if not re.search(r"%|\bpercent(?:age)?\b", s, re.I):
        return True
    if _FRECHET_PAYOUT_PCT_RE.search(s):
        return False
    if re.search(rf"[{_ALL_SC_ESC}]|\b(?:usd|eur|gbp|jpy|cad|aud|chf)\b", s, re.I):
        return False
    pct_hits = list(_FRECHET_PCT_NUMBER_RE.finditer(s))
    if not pct_hits:
        return False
    valid_spans = [(m.start(), m.end()) for m in _FRECHET_VALID_PCT_PHRASE_RE.finditer(s)]
    for pm in pct_hits:
        if not any(vs <= pm.start() and pm.end() <= ve for vs, ve in valid_spans):
            return False
    if require_macro_subj and not _FRECHET_MACRO_PCT_SUBJ_RE.search(s):
        return False
    return bool(_FRECHET_MACRO_PCT_COMP_RE.search(s))


_FR_UNMATCHED_BAD_MOD_RE = re.compile(
    rf"(?:(?:\bx|(?<!\b0)(?<=\d)x|\u00d7)\s*\d+(?:\.\d+)?(?![a-z])|\b\d+(?:\.\d+)?\s*(?:x(?![a-z])|\u00d7))"
    rf"|(?<!\d/)\b\d+\s*/\s*\d+(?!/\d)|\b(?:[a-z]+fold|\d+-?fold)\b"
    rf"|\b\d+(?:\.\d+)?\s*-?\s*(?:for|to)\s*-?\s*\d+(?:\.\d+)?\b"
    rf"|\b\d+(?:\.\d+)?\s+(?:in|of|out\s+of|per|vs\.?|v\.?)\s+\d+(?:\.\d+)?\b"
    rf"|(?:\b\d+\s+:\s*\d+|\b\d+\s*:\s+\d+|\b\d+:\d(?!\d)|\b\d+:\d{{3,}}|(?:2[4-9]|[3-9]\d|\d{{3,}}):\d{{2}}\b|\b\d+:[6-9]\d\b|\b\d+:\d{{2}}(?::\d{{2}})?\b(?!\s*(?:a\.?m\.?|p\.?m\.?|et|est|edt|pt|pst|pdt|ct|cst|cdt|mt|mst|mdt|utc|gmt|cet|cest|eet|bst|jst|hkt|kst|sgt|aet)\b))"
    rf"|\d+(?:\.\d+)?\s*(?:bps?|basis\s+points?)\s*(?:\+|/|and|or|,)\s*\d+(?:\.\d+)?(?:\s*(?:bps?|basis\s+points?))?(?=\W|$)"
    rf"|(?<![\$\d.])\b\d[\d,]*\.\d+\b(?!\s*(?:%|percent(?:age)?|bps?|bp|°|[fc]\b))"
    rf"|[{_ALL_SC_ESC}]\s*\d[\d,]*\.\d+"
    rf"|\b{_ISO_CUR_RE_PART}\s*\d[\d,]*\.\d+|\b\d[\d,]*\.\d+\s*{_ISO_CUR_RE_PART}\b",
    re.IGNORECASE,
)
_FR_SPORTS_ADV_CTX_RE = re.compile(
    r"\b(?:team(?:\s+[a-z0-9]+)?|club|fc|united|city|rovers|wanderers|athletic|squad|player|seed|bracket|"
    r"playoffs?|finals?|semifinals?|quarterfinals?|round(?:\s+\d+|\s+of\s+\d+)?|group\s+[a-z0-9]+|"
    r"wild\s*card|championship|tournament|cup|league|bowl|series|match|game|nba|nfl|nhl|mlb|ncaa|mls|epl|uefa|fifa|atp|wta|ufc|pga)\b",
    re.IGNORECASE,
)
_FR_BPS_MENTION_RE = re.compile(r"(?<![a-z])(?:bps?|basis\s+points?)\b", re.I)
_FR_CANON_BPS_TOK_RE = re.compile(r"(?:^|\s)(\d+(?:\.\d+)?)\s*(bps?|basis\s+points?)(?=$|\s)", re.I)
_FR_ALLOWED_PRE_BPS_VERBS = frozenset({
    "cut", "cuts", "hike", "hikes", "raise", "raises",
    "lower", "lowers", "reduce", "reduces", "increase", "increases",
})
_FR_ALLOWED_PRE_BPS_BRIDGE = frozenset({"by", "rates", "rate"})
_FR_CL_UNMATCHED_LEAD_MODALS = frozenset({
    "will", "does", "do", "did", "is", "are", "was", "has", "have", "can", "could", "would",
})
_FR_CL_UNMATCHED_CANON_VERBS = frozenset({
    "cut", "cuts", "hike", "hikes", "raise", "raises", "lower", "lowers",
    "reduce", "reduces", "increase", "increases", "hold", "holds", "pause", "pauses",
    "stay", "stays", "remain", "remains", "exceed", "exceeds", "reach", "reaches",
    "hit", "hits", "touch", "touches", "surpass", "surpasses", "rise", "rises",
    "fall", "falls", "drop", "drops", "grow", "grows", "print", "prints",
    "win", "wins", "beat", "beats", "defeat", "defeats", "score", "scores",
    "qualify", "qualifies", "occur", "occurs", "happen", "happens",
})
_FR_CL_UNMATCHED_ENTITY_LABELS = frozenset({
    "team", "candidate", "party", "group", "seed", "event", "bracket", "round", "match", "game", "nomination", "seat",
})
_FR_CL_UNMATCHED_HYPHEN_WORDS = frozenset({"10-year", "2-year", "5-year", "30-year", "non-farm"})
_FR_CL_UNMATCHED_POSITIVE_WORDS = frozenset({
    "the", "a", "an", "in", "on", "by", "for", "of", "to", "at", "from", "be", "against",
    "above", "below", "over", "under", "least", "most", "between",
    "q1", "q2", "q3", "q4", "h1", "h2", "week", "month", "year", "quarter", "season", "weekend", "this",
    "election", "day",
    "bps", "bp", "basis", "point", "points", "percent", "percentage", "usd", "eur", "gbp", "jpy",
    "fed", "federal", "reserve", "fomc", "ecb", "boe", "boj", "boc", "rba", "pboc", "central", "bank",
    "cpi", "pce", "gdp", "inflation", "unemployment", "payrolls", "nfp", "non-farm", "nonfarm",
    "jobless", "claims", "jobs", "rates", "rate", "interest", "policy", "funds", "benchmark",
    "yield", "yields", "treasury", "10-year", "2-year", "5-year", "30-year",
    "tariff", "tariffs", "recession", "shutdown", "approval", "turnout",
    "us", "uk", "eu", "eurozone", "united", "states", "china", "chinese", "japan", "japanese", "canada", "canadian",
    "nomination", "seat", "senate", "house", "congress", "bill", "president", "presidential",
    "trump", "biden", "harris", "vance", "candidate", "party",
    "team", "club", "fc", "squad", "player", "alpha", "beta", "gamma", "event", "game", "match",
    "series", "championship", "tournament", "cup", "league", "bowl", "playoffs", "finals",
    "semifinals", "quarterfinals", "round", "bracket", "seed", "group",
    "btc", "bitcoin", "eth", "ethereum", "ether", "sol", "solana", "xrp", "ripple", "bnb", "binance",
    "doge", "dogecoin", "hype", "hyperliquid", "avax", "avalanche", "link", "chainlink", "sui",
    "ada", "cardano", "ton", "toncoin", "dot", "polkadot", "near", "apt", "aptos", "arb", "arbitrum",
    "op", "optimism", "ltc", "litecoin", "bch", "cash", "pol", "polygon", "matic", "uni", "uniswap",
    "aave", "pepe", "shib", "shiba", "inu", "wif", "dogwifhat", "trx", "tron", "xlm", "stellar",
    "nvda", "nvidia", "googl", "goog", "google", "alphabet", "pltr", "palantir", "aapl", "apple",
    "tsla", "tesla", "msft", "microsoft", "amzn", "amazon", "meta", "coin", "coinbase", "mstr", "microstrategy",
    "hood", "robinhood", "nflx", "netflix", "amd", "arm", "intc", "intel", "orcl", "oracle",
    "crm", "salesforce", "gs", "goldman", "sachs", "jpm", "jpmorgan", "morgan", "brk", "berkshire", "hathaway",
    "xau", "gold", "xag", "silver", "wti", "crude", "oil", "brent", "ng", "natural", "gas", "gasoline",
    "spy", "spx", "sp500", "qqq", "ndx", "nasdaq", "djia", "dow", "jones", "rut", "russell", "vix",
    "tokenx", "price", "dominance", "share",
    "jan", "january", "feb", "february", "mar", "march", "apr", "april", "may", "jun", "june",
    "jul", "july", "aug", "august", "sep", "sept", "september", "oct", "october", "nov", "november", "dec", "december",
}) | _FR_CL_UNMATCHED_LEAD_MODALS | _FR_CL_UNMATCHED_CANON_VERBS


def _frechet_unmatched_clause_ok(cl_unmatched: str) -> bool:
    s = _canonicalize_frechet_surface(cl_unmatched).strip()
    if not s:
        return False
    if _FR_UNMATCHED_BAD_MOD_RE.search(s):
        return False
    all_toks = set(re.findall(r"[a-z0-9'-]+", s.lower()))
    if all_toks & _FRECHET_QUALIFIER_WORDS:
        return False
    if "advance" in all_toks:
        from src.polymarket_research.v7_models_frechet_and_ladders import _V7_WHITELIST_ASSET_RE
        if (
            not re.search(r"\badvance\s*\??$", s, re.I)
            or re.search(r"\badvance\s+\w", s, re.I)
            or not _FR_SPORTS_ADV_CTX_RE.search(s)
            or re.search(rf"[{_ALL_SC_ESC}%]|\bbps?\b|\b(?:fed|fomc|ecb|boe|boj|cut|hike)\b", s, re.I)
            or _FR_MACRO_NOUN_RE.search(s)
            or any(pat.search(s) for _, pat in _V7_WHITELIST_ASSET_RE)
        ):
            return False
    for mm in _FR_MACRO_NOUN_RE.finditer(s):
        pre_toks = re.findall(r"[a-z0-9'-]+", s[:mm.start()].lower())
        if pre_toks and pre_toks[-1] not in _FR_ALLOWED_PRE_MACRO_WORDS:
            return False
        post_toks = set(re.findall(r"[a-z0-9'-]+", s[mm.end():].lower()))
        if post_toks & (_FRECHET_QUALIFIER_WORDS | {"advance"}):
            return False
    for sm in re.finditer(rf"(?:[{_ALL_SC_ESC}])\s*\d", s):
        pre_s = s[:sm.start()].rstrip()
        if not re.search(rf"{_FR_PRICE_STRIKE_VERBS}$", pre_s, re.I):
            return False
        post_toks = set(re.findall(r"[a-z0-9'-]+", s[sm.end():].lower()))
        if post_toks & (_FRECHET_QUALIFIER_WORDS | {"advance", "high", "low", "close", "open"}):
            return False

    # Positive canonical structural grammar on cl_unmatched
    s_core = re.sub(r"\?\s*$", "", s).strip()
    if not s_core:
        return False
    s_core = _MONTH_ABBR_DOT_RE.sub(r"\1", s_core)
    s_core = _THOUSANDS_COMMA_RE.sub("", s_core)
    s_core = _MONTH_DAY_COMMA_RE.sub(r"\1", s_core)

    s_chk = s_core
    if _FR_BPS_MENTION_RE.search(s_core):
        bps_mentions = _FR_BPS_MENTION_RE.findall(s_core)
        bps_toks = list(_FR_CANON_BPS_TOK_RE.finditer(s_core))
        if len(bps_mentions) != 1 or len(bps_toks) != 1:
            return False
        if re.search(r"[+\-/~><=\u2264\u2265\u2266\u2267\u2260\u00b1\u2213\u00d7%$!@#$%^&*(){}\[\]\\|;:'\",`]", s_core):
            return False
        bm = bps_toks[0]
        pre_bps = s_core[:bm.start()].strip()
        post_bps = s_core[bm.end():].strip()
        pre_words = [w.lower() for w in pre_bps.split() if w]
        if not pre_words:
            return False
        if pre_words[-1] in _FR_ALLOWED_PRE_BPS_VERBS:
            pass
        elif pre_words[-1] in _FR_ALLOWED_PRE_BPS_BRIDGE and len(pre_words) >= 2 and (
            pre_words[-2] in _FR_ALLOWED_PRE_BPS_VERBS
            or (pre_words[-1] == "by" and pre_words[-2] in {"rates", "rate"} and len(pre_words) >= 3 and pre_words[-3] in _FR_ALLOWED_PRE_BPS_VERBS)
        ):
            pass
        else:
            return False
        rem_no_bps = f"{pre_bps} {post_bps}".strip()
        rem_no_year = re.sub(r"\b(?:in|by|on)\s+(?:[a-z]+\s+)?20[2-9]\d\b", " ", rem_no_bps, flags=re.I)
        if re.search(r"\d", rem_no_year):
            return False
        s_chk = f"{pre_bps} TOK_BPS {post_bps}".strip()

    if re.search(r"%|\bpercent(?:age)?\b", s_chk, re.I):
        if not _frechet_pct_clause_ok(s_chk, require_macro_subj=True):
            return False
        s_chk = re.sub(
            r"\bbetween\s+([+\-\u00b1]?\s*\d+(?:\.\d+)?\s*(?:%|percent(?:age)?))\s+and\s+([+\-\u00b1]?\s*\d+(?:\.\d+)?\s*(?:%|percent(?:age)?))(?=\W|$)",
            "between TOK_PCT TOK_AND TOK_PCT",
            s_chk,
            flags=re.I,
        )
        s_chk = re.sub(
            r"(>=|<=|>|<|\u2264|\u2265)\s*[+\-\u00b1]?\s*\d+(?:\.\d+)?\s*(?:%|percent(?:age)?)(?=\W|$)",
            " TOK_COMP TOK_PCT ",
            s_chk,
            flags=re.I,
        )
        s_chk = _FRECHET_PCT_NUMBER_RE.sub(" TOK_PCT ", s_chk)

    s_chk = re.sub(r"(?:[$\u20ac\u00a3\u00a5]\s*\d+(?:[kmbt])?)(?=\W|$)", " TOK_STRIKE ", s_chk, flags=re.I)
    s_chk = re.sub(r"\s+", " ", s_chk).strip()
    if not s_chk or not re.fullmatch(r"[A-Za-z0-9\s_'-]+", s_chk):
        return False

    words = s_chk.split()
    has_pred = False
    for idx, tok in enumerate(words):
        if tok in {"TOK_BPS", "TOK_PCT", "TOK_COMP", "TOK_STRIKE", "TOK_AND"}:
            if tok == "TOK_COMP":
                has_pred = True
            continue
        tok_l = tok.lower()
        prev_l = words[idx - 1].lower() if idx >= 1 else ""
        prev2_l = words[idx - 2].lower() if idx >= 2 else ""
        if tok.isdigit():
            val = int(tok)
            is_year = 2024 <= val <= 2039 and (
                prev_l in {"in", "by", "on"}
                or prev_l in _MONTH_CANON_MAP
                or (prev_l.isdigit() and prev2_l in _MONTH_CANON_MAP)
            )
            is_day = 1 <= val <= 31 and prev_l in _MONTH_CANON_MAP
            is_score = prev_l in {"least", "most", "over", "under", "above", "below", "score", "scores", "round", "game", "match"}
            if not (is_year or is_day or is_score):
                return False
            continue
        if "-" in tok_l and tok_l not in _FR_CL_UNMATCHED_HYPHEN_WORDS:
            return False
        if tok_l == "advance":
            has_pred = True
            continue
        if len(tok_l) == 1 and tok_l.isalpha():
            if tok_l != "a" and prev_l not in _FR_CL_UNMATCHED_ENTITY_LABELS:
                return False
            continue
        base_l = tok_l[:-2] if tok_l.endswith("'s") else tok_l
        if base_l not in _FR_CL_UNMATCHED_POSITIVE_WORDS:
            return False
        if base_l in _FR_CL_UNMATCHED_CANON_VERBS or base_l in {"above", "below", "over", "under"}:
            has_pred = True
    return has_pred


def _has_unmatched_cl_qualifier(cl_src: str, cl_other: str) -> bool:
    sa = _canonicalize_frechet_surface(cl_src).lower()
    sb = _canonicalize_frechet_surface(cl_other).lower()
    ta = set(re.findall(r"[a-z0-9'-]+", sa))
    tb = set(re.findall(r"[a-z0-9'-]+", sb))
    return bool((tb & _FRECHET_QUALIFIER_WORDS) - ta)


def _unmatched_trailing_tokens_after_num(clause_norm: str) -> set[str]:
    ms = list(_FRECHET_NUM_UNIT_RE.finditer(clause_norm))
    if not ms:
        return set()
    tail = clause_norm[ms[-1].end():].strip().rstrip("?.! ")
    if not tail:
        return set()
    tail_clean = _SCOPE_MARKER_RE.sub(" ", tail)
    toks = [t.lower() for t in re.findall(r"[a-z0-9'-]+", tail_clean)]
    return {t for t in toks if t not in _FRECHET_BENIGN_TRAIL_METRIC_WORDS}


def _has_tail_scope_mismatch(cl_a: str, cl_b: str) -> bool:
    sa = _canonicalize_frechet_surface(cl_a).strip()
    sb = _canonicalize_frechet_surface(cl_b).strip()
    if not sb:
        return True
    sa_norm = _MONTH_DAY_COMMA_RE.sub(r"\1", _MONTH_ABBR_DOT_RE.sub(r"\1", sa))
    sb_norm = _MONTH_DAY_COMMA_RE.sub(r"\1", _MONTH_ABBR_DOT_RE.sub(r"\1", sb))
    a_scopes = {re.sub(r"\s+", " ", m.group(0).lower().strip()) for m in _SCOPE_MARKER_RE.finditer(sa_norm)}
    b_scopes = {re.sub(r"\s+", " ", m.group(0).lower().strip()) for m in _SCOPE_MARKER_RE.finditer(sb_norm)}
    if b_scopes - a_scopes:
        return True
    a_trail = _unmatched_trailing_tokens_after_num(sa_norm)
    b_trail = _unmatched_trailing_tokens_after_num(sb_norm)
    return bool(b_trail - a_trail)


def _split_conjunction_clauses(q_raw: str) -> Optional[Tuple[str, str]]:
    for m in _CONJ_SPLIT_RE.finditer(q_raw):
        left = q_raw[:m.start()].strip()
        right = q_raw[m.end():].strip()
        l_low = left.lower()
        bet_matches = list(re.finditer(r"\bbetween\b", l_low))
        if bet_matches:
            tail_after_bet = l_low[bet_matches[-1].end():]
            if not re.search(r"\band\b", tail_after_bet):
                continue
        if len(left) >= 5 and len(right) >= 5:
            return left, right
    return None


_FRECHET_MONTH_RE = re.compile(
    r"\b(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|"
    r"aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b",
    re.IGNORECASE,
)
_MONTH_CANON_MAP = {
    "jan": "jan", "january": "jan", "feb": "feb", "february": "feb",
    "mar": "mar", "march": "mar", "apr": "apr", "april": "apr", "may": "may",
    "jun": "jun", "june": "jun", "jul": "jul", "july": "jul", "aug": "aug",
    "august": "aug", "sep": "sep", "sept": "sep", "september": "sep",
    "oct": "oct", "october": "oct", "nov": "nov", "november": "nov",
    "dec": "dec", "december": "dec",
}


def _numeric_unit_multiset(text: str) -> List[str]:
    s = _canonicalize_frechet_surface(text)
    return sorted(
        re.sub(r"[\s,]+", "", raw.lower())
        for raw in _FRECHET_NUM_UNIT_RE.findall(s)
    )


def _month_multiset(text: str) -> List[str]:
    return sorted(
        _MONTH_CANON_MAP.get(m.lower(), m.lower())
        for m in _FRECHET_MONTH_RE.findall(_canonicalize_frechet_surface(text))
    )


def _end_ts_parity_ok(mkts: Sequence[CanonicalBinaryMarket]) -> bool:
    if not mkts:
        return False
    vals: List[float] = []
    for m in mkts:
        et = getattr(m, "end_ts", None)
        if et is None:
            vals.append(-1.0)
        else:
            try:
                ef = float(et)
                if not math.isfinite(ef) or ef <= 0.0:
                    return False
                vals.append(ef)
            except (TypeError, ValueError):
                return False
    has_missing = any(v < 0.0 for v in vals)
    if has_missing:
        return all(v < 0.0 for v in vals)
    return (max(vals) - min(vals)) <= 60.0


def _start_ts_ok(m_ab: CanonicalBinaryMarket, m_marg: CanonicalBinaryMarket) -> bool:
    if (m_ab.start_ts is None) != (m_marg.start_ts is None):
        return False
    if m_ab.start_ts is not None and m_marg.start_ts is not None:
        try:
            st_ab = float(m_ab.start_ts)
            st_mg = float(m_marg.start_ts)
            if not (math.isfinite(st_ab) and math.isfinite(st_mg)) or st_ab < st_mg - 60.0:
                return False
        except (TypeError, ValueError):
            return False
    return True


def _norm_clause_tokens(text: str) -> Tuple[str, Tuple[str, ...]]:
    s = _canonicalize_frechet_surface(text).strip().lower()
    s = re.sub(r"^(?:will|does|is|are)\s+", "", s)
    s = re.sub(r"^(?:the|an)\s+", "", s)
    s = _THOUSANDS_COMMA_RE.sub("", s)
    s = _MONTH_DAY_COMMA_RE.sub(r"\1", s)
    s = re.sub(r"\.{2,}", " ellipsis ", s)
    s = re.sub(r"[?\s]+$", "", s)
    s = re.sub(r"\.\s*$", "", s)
    s = re.sub(r"[?\s]+$", "", s)
    s = re.sub(r"(?<!\w)-{2,}", " dblneg ", s)
    s = _SIGN_POS_RE.sub(" pos ", s)
    s = _SIGN_NEG_RE.sub(" neg ", s)
    s = _SIGN_PM_RE.sub(" pm ", s)
    s = _SIGN_MP_RE.sub(" mp ", s)
    s = _MONTH_ABBR_DOT_RE.sub(r"\1", s)
    s = re.sub(r"(?<=[a-z0-9])-(?=[a-z])|(?<=[a-z])-(?=[a-z0-9])", " ", s)
    s = re.sub(r"(?<=\d)\.(?=\d)", " ", s)
    for sym, rep in (
        ("\u00b1", " pm "),
        ("\u2213", " mp "),
        ("\u2264", " lte "),
        ("\u2266", " lte "),
        ("\u2265", " gte "),
        ("\u2267", " gte "),
        ("\u2260", " neq "),
        ("\u2248", " approx "),
        ("\u2243", " approx "),
        ("\u2245", " approx "),
        ("\u226e", " nlt "),
        ("\u226f", " ngt "),
        ("\u2270", " nlte "),
        ("\u2271", " ngte "),
        ("\u226a", " ll "),
        ("\u226b", " gg "),
        ("\u2030", " permille "),
        ("\u2031", " permyriad "),
        ("\u00b0", " deg "),
    ):
        s = s.replace(sym, rep)
    for sym, rep in _ASCII_OP_TOKEN_MAP:
        s = s.replace(sym, rep)
    if any((ord(ch) > 127 or (not ch.isalnum() and not ch.isspace())) for ch in s):
        out_chars: List[str] = []
        for ch in s:
            o = ord(ch)
            if o > 127:
                if ch in _NAMED_CURRENCY_TOKENS:
                    out_chars.append(f" {_NAMED_CURRENCY_TOKENS[ch]} ")
                elif unicodedata.category(ch) == "Sc":
                    out_chars.append(f" cur_{o:04x} ")
                else:
                    out_chars.append(f" u{o:04x} ")
            elif not ch.isalnum() and not ch.isspace():
                out_chars.append(f" sym_{o:02x} ")
            else:
                out_chars.append(ch)
        s = "".join(out_chars)
    toks = tuple(t for t in s.split() if t)
    return " ".join(toks), toks


def _clauses_match(clause: str, m_question: str) -> bool:
    c_s, m_s = str(clause or ""), str(m_question or "")
    if _has_disqualifying_frechet_syntax(c_s) or _has_disqualifying_frechet_syntax(m_s):
        return False
    if _numeric_unit_multiset(c_s) != _numeric_unit_multiset(m_s):
        return False
    if _month_multiset(c_s) != _month_multiset(m_s):
        return False
    s_c, w_c = _norm_clause_tokens(c_s)
    s_m, w_m = _norm_clause_tokens(m_s)
    if len(w_c) < 2 or len(w_m) < 2:
        return False
    return w_c == w_m and s_c == s_m


def extract_frechet_conjunction_candidates(
    canon_mkts: Sequence[CanonicalBinaryMarket],
    books: Mapping[str, InstrumentOrderBook],
    verifier: Optional[UniversalArbVerifier] = None,
    *,
    holdings: Optional[Mapping[str, InventoryHolding]] = None,
    now_ts: Optional[float] = None,
) -> List[PolytopeCandidateResult]:
    """
    Discovers live conjunction (`A AND B` / `A & B`) markets paired with marginal markets
    (`M_A`, `M_B`) under strict oracle/cutoff/exception/cancel-rule parity and runs
    `detect_frechet_hoeffding_polytopes` (when full triple exists) or direct 2-leg
    `NO(A&B) + YES(A)` verification (`D-007` `leg_count <= 2`).
    """
    if len(canon_mkts) < 2:
        return []
    from src.polymarket_research.v7_models_frechet_and_ladders import (
        FrechetTripleSpec,
        _extract_frechet_desc_scope_sig,
        _extract_frechet_metric_kind,
        _extract_frechet_obs_mode,
        _frechet_authority_sig,
        _frechet_desc_whitelist_ok,
        _has_unsafe_payout_or_half_tie_clause,
        _non_q_ev_title,
        _v7_4field_assets_consistent,
        _rule_compatibility_issues,
        detect_frechet_hoeffding_polytopes,
    )

    ver = verifier or UniversalArbVerifier()
    now_f = float(now_ts) if (now_ts is not None and math.isfinite(float(now_ts))) else None
    active: List[CanonicalBinaryMarket] = []
    for m in canon_mkts:
        tag_u = str(m.cancel_rule_tag or "").strip().upper()
        git_s = str(getattr(m, "group_item_title", "") or "").strip()
        desc_s = str(getattr(m, "description", "") or "").strip()
        auth_m = extract_resolution_authority_signature(m)
        tz_m = extract_timezone_signature(m)[0]
        if (
            m.closed_or_archived
            or m.is_d001_disputed_quarantined()
            or not m.is_standard_yes_no
            or not m.enable_order_book
            or not m.accepting_orders
            or m.neg_risk_augmented
            or m.is_other_outcome
            or m.is_placeholder_outcome
            or tag_u not in _KNOWN_FRECHET_CANCEL_TAGS
            or not desc_s
            or (tz_m == "UNSPECIFIED" and not desc_s)
            or (auth_m == "UNSPECIFIED_AUTHORITY" and (not str(getattr(m, "resolution_source", "") or "").strip() or len(desc_s) < 25 or not str(getattr(m, "resolved_by", "") or "").strip() or not str(getattr(m, "event_id", "") or "").strip()))
            or (not m.neg_risk and not str(getattr(m, "event_id", "") or "").strip())
            or (git_s and git_s.lower() not in str(m.question or "").lower())
            or not _v7_4field_assets_consistent(m)
            or not _frechet_desc_whitelist_ok(m, allow_empty=False)
            or _has_unsafe_payout_or_half_tie_clause(m, allow_range_tie=False)
        ):
            continue
        if now_f is not None and m.end_ts is not None and float(m.end_ts) <= now_f:
            continue
        if m.yes_token_id in books or m.no_token_id in books:
            active.append(m)

    if len(active) < 2:
        return []

    triples: List[FrechetTripleSpec] = []
    out: List[PolytopeCandidateResult] = []
    seen_2l: Set[Tuple[str, str]] = set()

    for m_ab in active:
        q_raw = str(m_ab.question or "").strip()
        if " and " not in q_raw.lower() and " & " not in q_raw:
            continue
        if _has_disqualifying_frechet_syntax(q_raw):
            continue
        split_res = _split_conjunction_clauses(q_raw)
        if split_res is None:
            continue
        cl_a, cl_b = split_res

        cand_a = [
            m
            for m in active
            if m.market_id != m_ab.market_id
            and not _has_disqualifying_frechet_syntax(m.question)
            and _clauses_match(cl_a, m.question)
        ]
        cand_b = [
            m
            for m in active
            if m.market_id != m_ab.market_id
            and not _has_disqualifying_frechet_syntax(m.question)
            and _clauses_match(cl_b, m.question)
        ]
        a_punct_bad = _has_sibling_qualifier_punct(cl_a)
        b_punct_bad = _has_sibling_qualifier_punct(cl_b)
        a_head_framed = _has_head_framing_in_clause(cl_a)
        b_head_framed = _has_disqualifying_clause_b_modal(cl_b)
        b_tail_scoped = _has_tail_scope_mismatch(cl_a, cl_b)
        a_tail_scoped = _has_tail_scope_mismatch(cl_b, cl_a)

        if cand_a and cand_b and not a_punct_bad and not b_punct_bad and not a_head_framed and not b_head_framed and not b_tail_scoped and not a_tail_scoped:
            ma = cand_a[0]
            mb = next((x for x in cand_b if x.market_id != ma.market_id), None)
            ev_t_ab0 = _non_q_ev_title(m_ab)
            ev_t_ma0 = _non_q_ev_title(ma) if mb is not None else ""
            ev_t_mb0 = _non_q_ev_title(mb) if mb is not None else ""
            if (
                mb is not None
                and len({str(getattr(x, "resolved_by", "") or "").strip() for x in (ma, mb, m_ab)}) == 1
                and _end_ts_parity_ok([ma, mb, m_ab])
                and _start_ts_ok(m_ab, ma)
                and _start_ts_ok(m_ab, mb)
                and len({_frechet_authority_sig(x) for x in (ma, mb, m_ab)}) == 1
                and _frechet_pct_clause_ok(cl_a, require_macro_subj=True)
                and _frechet_pct_clause_ok(cl_b, require_macro_subj=True)
                and not _rule_compatibility_issues([ma, mb, m_ab], check_desc_parity=True)
                and _extract_frechet_obs_mode(f"{cl_a} {m_ab.description} {ev_t_ab0}", m_ab.group_item_title) not in ("AMBIGUOUS",)
                and _extract_frechet_obs_mode(f"{cl_a} {m_ab.description} {ev_t_ab0}", m_ab.group_item_title) == _extract_frechet_obs_mode(f"{ma.question} {ma.description} {ev_t_ma0}", ma.group_item_title)
                and _extract_frechet_obs_mode(f"{cl_b} {m_ab.description} {ev_t_ab0}", m_ab.group_item_title) not in ("AMBIGUOUS",)
                and _extract_frechet_obs_mode(f"{cl_b} {m_ab.description} {ev_t_ab0}", m_ab.group_item_title) == _extract_frechet_obs_mode(f"{mb.question} {mb.description} {ev_t_mb0}", mb.group_item_title)
                and _extract_frechet_metric_kind(f"{cl_a} {m_ab.description} {ev_t_ab0}") not in ("AMBIGUOUS",)
                and _extract_frechet_metric_kind(f"{cl_a} {m_ab.description} {ev_t_ab0}") == _extract_frechet_metric_kind(f"{ma.question} {ma.description} {ev_t_ma0}")
                and _extract_frechet_metric_kind(f"{cl_b} {m_ab.description} {ev_t_ab0}") not in ("AMBIGUOUS",)
                and _extract_frechet_metric_kind(f"{cl_b} {m_ab.description} {ev_t_ab0}") == _extract_frechet_metric_kind(f"{mb.question} {mb.description} {ev_t_mb0}")
            ):
                nr_ids = {str(x.neg_risk_market_id or "").strip() for x in (ma, mb, m_ab)}
                ev_ids = {str(x.event_id or "").strip() for x in (ma, mb, m_ab)}
                is_atom = (
                    len({str(x.cancel_rule_tag or "").strip().upper() for x in (ma, mb, m_ab)}) == 1
                    and (
                        (all(x.neg_risk for x in (ma, mb, m_ab)) and len(nr_ids) == 1 and "" not in nr_ids)
                        or (all(not x.neg_risk for x in (ma, mb, m_ab)) and len(ev_ids) == 1 and "" not in ev_ids)
                    )
                )
                triples.append(
                    FrechetTripleSpec(
                        spec_id=f"LIVE_{m_ab.market_id}",
                        relation_kind="CONJUNCTION",
                        market_a=ma,
                        market_b=mb,
                        market_joint=m_ab,
                        same_event_atomic_void=is_atom,
                    )
                )
                continue

        marg_cands: List[Tuple[str, CanonicalBinaryMarket]] = []
        if not b_punct_bad and not b_head_framed and not b_tail_scoped:
            marg_cands.extend((cl_a, m) for m in cand_a)
        if not a_punct_bad and not a_head_framed and not a_tail_scoped:
            marg_cands.extend((cl_b, m) for m in cand_b)

        _matched_benign_quals = {"spot", "close", "fdv", "high", "low", "open"}
        _disallowed_matched_quals = _FRECHET_QUALIFIER_WORDS - _matched_benign_quals
        for cl_matched, m_marg in marg_cands:
            cl_unmatched = cl_b if cl_matched == cl_a else cl_a
            _m_toks = set(re.findall(r"[a-z0-9'-]+", _canonicalize_frechet_surface(cl_matched).lower()))
            if _m_toks & _disallowed_matched_quals:
                continue
            if _has_disqualifying_frechet_syntax(m_marg.question):
                continue
            if not (_frechet_pct_clause_ok(cl_matched, require_macro_subj=True) and _frechet_pct_clause_ok(cl_unmatched, require_macro_subj=True) and _frechet_pct_clause_ok(m_marg.question, require_macro_subj=True)):
                continue
            if _has_unmatched_cl_qualifier(cl_matched, cl_unmatched) or not _frechet_unmatched_clause_ok(cl_unmatched):
                continue
            if _frechet_authority_sig(m_marg) != _frechet_authority_sig(m_ab):
                continue
            if str(getattr(m_marg, "resolved_by", "") or "").strip() != str(getattr(m_ab, "resolved_by", "") or "").strip():
                continue
            if not _end_ts_parity_ok([m_marg, m_ab]) or _rule_compatibility_issues([m_marg, m_ab], check_desc_parity=True):
                continue
            if not _start_ts_ok(m_ab, m_marg):
                continue
            ev_t_ab = _non_q_ev_title(m_ab)
            ev_t_mg = _non_q_ev_title(m_marg)
            obs_cl = _extract_frechet_obs_mode(f"{cl_matched} {m_ab.description} {ev_t_ab}", m_ab.group_item_title)
            obs_mg = _extract_frechet_obs_mode(f"{m_marg.question} {m_marg.description} {ev_t_mg}", m_marg.group_item_title)
            obs_un_q = _extract_frechet_obs_mode(cl_unmatched, m_ab.group_item_title)
            obs_un = _extract_frechet_obs_mode(f"{cl_unmatched} {m_ab.description} {ev_t_ab}", m_ab.group_item_title)
            if obs_cl == "AMBIGUOUS" or obs_mg == "AMBIGUOUS" or obs_un == "AMBIGUOUS" or obs_cl != obs_mg:
                continue
            if obs_un_q == "CLOSE" and _extract_frechet_obs_mode(m_marg.question, m_marg.group_item_title) != "CLOSE":
                continue
            if obs_un != "UNSPECIFIED_OBS" and obs_cl != "UNSPECIFIED_OBS" and obs_un != obs_cl:
                continue
            mk_cl = _extract_frechet_metric_kind(f"{cl_matched} {m_ab.description} {ev_t_ab}")
            mk_mg = _extract_frechet_metric_kind(f"{m_marg.question} {m_marg.description} {ev_t_mg}")
            mk_un_q = _extract_frechet_metric_kind(cl_unmatched)
            mk_un = _extract_frechet_metric_kind(f"{cl_unmatched} {m_ab.description} {ev_t_ab}")
            if mk_cl == "AMBIGUOUS" or mk_mg == "AMBIGUOUS" or mk_un == "AMBIGUOUS" or mk_un_q == "AMBIGUOUS" or mk_cl != mk_mg:
                continue
            if mk_un_q != "PRICE" and mk_un_q != _extract_frechet_metric_kind(cl_matched) and mk_un_q not in {"INTEREST_RATE", "MACRO_CPI", "MACRO_GDP", "MACRO_JOBS"}:
                continue
            if _extract_frechet_desc_scope_sig(f"{m_ab.description} {ev_t_ab}") != _extract_frechet_desc_scope_sig(f"{m_marg.description} {ev_t_mg}"):
                continue
            key_2l = (m_ab.no_token_id, m_marg.yes_token_id)
            if key_2l in seen_2l or m_ab.no_token_id not in books or m_marg.yes_token_id not in books:
                continue
            seen_2l.add(key_2l)
            nr_ids = {str(x.neg_risk_market_id or "").strip() for x in (m_marg, m_ab)}
            ev_ab = str(m_ab.event_id or "").strip()
            ev_mg = str(m_marg.event_id or "").strip()
            is_atom = (
                str(m_marg.cancel_rule_tag or "").strip().upper() == str(m_ab.cancel_rule_tag or "").strip().upper()
                and (
                    (m_marg.neg_risk and m_ab.neg_risk and len(nr_ids) == 1 and "" not in nr_ids)
                    or (not m_marg.neg_risk and not m_ab.neg_risk and bool(ev_ab) and ev_ab == ev_mg)
                )
            )
            def _f_void_yes(m: CanonicalBinaryMarket) -> float:
                tag = str(m.cancel_rule_tag or "").strip().upper()
                if tag in {"NEGRISK_YES", "CANCEL_RESOLVES_YES"}:
                    return 1.0
                if tag in {"NEGRISK_NO", "CANCEL_RESOLVES_NO", "CANCEL_RESOLVES_NEITHER"} or (
                    bool(m.neg_risk) and tag in {"", "50_50"}
                ):
                    return 1.0 if bool(m.is_other_outcome) else 0.0
                return 0.5
            c_y_ab = _f_void_yes(m_ab)
            c_y_mg = _f_void_yes(m_marg)
            states_2l: List[StateSpec] = [
                StateSpec("S_00", {m_ab.no_token_id: 1.0, m_marg.yes_token_id: 0.0}, 0.33),
                StateSpec("S_10", {m_ab.no_token_id: 1.0, m_marg.yes_token_id: 1.0}, 0.33),
                StateSpec("S_11", {m_ab.no_token_id: 0.0, m_marg.yes_token_id: 1.0}, 0.33),
                StateSpec(
                    "S_VOID_BOTH",
                    {m_ab.no_token_id: 1.0 - c_y_ab, m_marg.yes_token_id: c_y_mg},
                    0.01,
                    is_edge_or_void_state=True,
                ),
            ]
            if not is_atom:
                states_2l.extend(
                    [
                        StateSpec("S_VOID_AB_ONLY_MG0", {m_ab.no_token_id: 1.0 - c_y_ab, m_marg.yes_token_id: 0.0}, 0.0, is_edge_or_void_state=True),
                        StateSpec("S_VOID_MG_ONLY_AB1", {m_ab.no_token_id: 0.0, m_marg.yes_token_id: c_y_mg}, 0.0, is_edge_or_void_state=True),
                    ]
                )
            cand = CandidateStructure(
                candidate_id=f"V7_FRECHET_CONJ_2L_{m_ab.market_id}_{m_marg.market_id}",
                family="V7_FRECHET_POLYTOPE_ARB",
                legs=(
                    ActionLeg(ActionType.BUY_CLOB, m_ab.no_token_id, market_id=m_ab.market_id, label="NO[A&B]"),
                    ActionLeg(ActionType.BUY_CLOB, m_marg.yes_token_id, market_id=m_marg.market_id, label="YES[A]"),
                ),
                states=tuple(states_2l),
                rule_verified=True,
            )
            proof = ver.verify_and_simulate(cand, books, holdings=holdings)
            if (
                proof.is_mathematically_proven_arb
                and proof.opportunity_class in (OpportunityClass.CLASS_A, OpportunityClass.CLASS_B)
                and proof.min_state_net_payoff_usd > 0.0
            ):
                out.append(
                    PolytopeCandidateResult(
                        candidate=cand,
                        proof=proof,
                        lp_objective_usd=round(float(proof.four_value_ledger.executable_l2_net_usd), 6),
                        frank_wolfe=FrankWolfeResult(mu_star=(), bregman_kl_divergence=0.0, l_inf_mispricing=0.0, active_vertex_weights=(), iterations=0, converged=True),
                        num_clob_legs=2,
                        is_atomic_ctf_or_negrisk=is_atom,
                        used_cutting_plane_iterations=0,
                    )
                )

    if triples:
        triple_res = detect_frechet_hoeffding_polytopes(triples, books, verifier=ver, holdings=holdings)
        for r in triple_res:
            if (
                len(r.candidate.legs) <= 2
                and r.proof.is_mathematically_proven_arb
                and r.proof.opportunity_class in (OpportunityClass.CLASS_A, OpportunityClass.CLASS_B)
                and r.proof.min_state_net_payoff_usd > 0.0
            ):
                out.append(r)

    return out
# ==============================================================================
# 4. `GAS_CROSS_HORIZON_AND_LADDER_R0`: Pure-R0 Gas/Energy Helpers (`gas_r0_*`)
# ==============================================================================
import time as _gas_time
from dataclasses import dataclass as _gas_dataclass
from datetime import datetime as _gas_datetime, timedelta as _gas_timedelta, timezone as _gas_timezone
from types import SimpleNamespace as _gas_SimpleNamespace
from zoneinfo import ZoneInfo as _gas_ZoneInfo

try:
    from src.polymarket_research.riskless_protocol_v2_expansion import get_us_eastern_tz as _gas_get_us_eastern_tz
    _GAS_NY_TZ_DEFAULT = _gas_get_us_eastern_tz()
except Exception:
    try:
        _GAS_NY_TZ_DEFAULT = _gas_ZoneInfo("America/New_York")
    except Exception:
        _GAS_NY_TZ_DEFAULT = _gas_timezone(_gas_timedelta(hours=-4))

_GAS_MONTH_NUMS: Dict[str, int] = {
    "jan": 1, "january": 1, "feb": 2, "february": 2, "mar": 3, "march": 3,
    "apr": 4, "april": 4, "may": 5, "jun": 6, "june": 6, "jul": 7, "july": 7,
    "aug": 8, "august": 8, "sep": 9, "sept": 9, "september": 9,
    "oct": 10, "october": 10, "nov": 11, "november": 11, "dec": 12, "december": 12,
}
_GAS_MON_ALT = (
    r"jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|jul(?:y)?|"
    r"aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?"
)


def _gas_date_pat(pfx: str) -> str:
    return (
        rf"(?:(?P<{pfx}m1>{_GAS_MON_ALT})\.?\s+(?P<{pfx}d1>\d{{1,2}})(?:st|nd|rd|th)?(?:,?\s*(?P<{pfx}y1>20\d{{2}}))?"
        rf"|(?P<{pfx}d2>\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?(?P<{pfx}m2>{_GAS_MON_ALT})\.?(?:,?\s*(?P<{pfx}y2>20\d{{2}}))?"
        rf"|(?P<{pfx}iy>20\d{{2}})-(?P<{pfx}im>\d{{2}})-(?P<{pfx}id>\d{{2}}))"
    )


_GAS_RANGE_RE = re.compile(
    rf"(?:\bfrom\s+{_gas_date_pat('r1')}\s+(?:to|through|thru|until|'?til|till|-)\s+{_gas_date_pat('r2')}(?!\w)"
    rf"|\bbetween\s+{_gas_date_pat('r3')}\s+and\s+{_gas_date_pat('r4')}(?!\w)"
    rf"|\b{_gas_date_pat('r5')}\s*(?:to|through|thru|-)\s*{_gas_date_pat('r6')}(?!\w)"
    rf"|\b(?P<sm_kw>(?:from|between|in|during|for)\s+)?(?P<sm_m>{_GAS_MON_ALT})\.?\s+"
    rf"(?P<sm_d1>\d{{1,2}})(?:st|nd|rd|th)?\s*(?P<sm_sep>-|to|through|thru|and)\s*"
    rf"(?P<sm_d2>\d{{1,2}})(?:st|nd|rd|th)?(?:,?\s*(?P<sm_y>20\d{{2}}))?(?!\w))",
    re.I,
)
_GAS_WEEK_RE = re.compile(
    rf"\b(?:(?:for|during|in|on)\s+)?(?:the\s+)?week\s+of\s+{_gas_date_pat('w')}(?!\w)",
    re.I,
)
_GAS_SINGLE_DATE_RE = re.compile(
    rf"(?:(?<!\w)(?P<prep_til>'til)\b|\b(?P<prep>on\s+or\s+before|by\s+or\s+before|no\s+later\s+than|"
    rf"up\s+to|through|thru|until|til|till|by|on|for))\s+{_gas_date_pat('s')}(?!\w)",
    re.I,
)
_GAS_BARE_DATE_RE = re.compile(rf"\b{_gas_date_pat('b')}(?!\w)", re.I)
_GAS_MON_ONLY_RE = re.compile(
    rf"\b(?P<kw>(?:by\s+(?:the\s+)?)?end\s+of|(?:(?:in|during|throughout|for|over|across|within)\s+)?(?:the\s+)?month\s+of|"
    rf"in|during|throughout|for|over|across|within)\s+"
    rf"(?P<m>{_GAS_MON_ALT})\.?(?!\s+\d{{1,2}}(?:st|nd|rd|th)?\b)(?:,?\s*(?P<y>20\d{{2}}))?(?!\w)"
    rf"|\b(?P<bm>{_GAS_MON_ALT})\.?\s+(?P<by>20\d{{2}})(?!\w)",
    re.I,
)
_GAS_BAD_BASE_PFX = r"after|since|as\s+of|starting|beginning|ending|around|circa|not|except|excluding|other\s+than|save\s+for|barring"
_GAS_BAD_LIMIT_PFX = r"before|prior\s+to|by|until|til|till|through|thru|up\s+to"
_GAS_BAD_RANGE_PREFIX_RE = re.compile(rf"(?:(?<!\w)'til|\b(?:{_GAS_BAD_LIMIT_PFX}|{_GAS_BAD_BASE_PFX}))\s*$", re.I)
_GAS_BAD_WEEK_PREFIX_RE = _GAS_BAD_RANGE_PREFIX_RE
_GAS_BAD_DATE_PREFIX_RE = re.compile(rf"\b(?:not|before|prior\s+to|week\s+ending|{_GAS_BAD_BASE_PFX})\s*$", re.I)
_GAS_BAD_MON_PREFIX_RE = re.compile(
    rf"(?:(?<!\w)'til|\b(?:{_GAS_BAD_LIMIT_PFX}|{_GAS_BAD_BASE_PFX}|on|at|to|from|for|in|during|throughout|over|across|within))(?:\s+the)?\s*$",
    re.I,
)
_GAS_BAD_SUFFIX_RE = re.compile(
    r"^\s*(?:or\s+later|onwards?|and\s+after|or\s+after|or\s+earlier|or\s+before)\b",
    re.I,
)
_GAS_UNCONSUMED_PREP_RE = re.compile(
    r"(?<!\w)'til\b|\b(?:until|till|til|through|thru|up\s+to|since|from)\b",
    re.I,
)
_GAS_NON_MAY_MON_RE = re.compile(
    r"\b(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|jun(?:e)?|jul(?:y)?|"
    r"aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b",
    re.I,
)
_GAS_CAP_MAY_RE = re.compile(r"\bMay\b")
_GAS_LOWER_MAY_CUE_RE = re.compile(
    r"(?:(?:\b(?:in|on|by|for|through|thru|until|til|till|before|prior\s+to|up\s+to|"
    r"during|throughout|over|across|within|after|since|from|between|of|around|circa)\s+"
    r"(?:(?:the\s+)?(?:month|end)\s+of\s+)?)|(?<!\w)'til\s+)may\b"
    r"|\bmay\s+(?:\d{1,2}(?:st|nd|rd|th)?\b|20\d{2}\b)"
    r"|\b\d{1,2}(?:st|nd|rd|th)?\s+(?:of\s+)?may\b",
    re.I,
)
_GAS_RELATIVE_HORIZON_RE = re.compile(
    r"\b(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday)s?\b"
    r"|(?:(?<!\w)'til|\b(?:on|by|before|prior\s+to|until|til|till|through|thru|up\s+to|"
    r"this|next|last|after|since|every))\s+(?:mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun)\.?(?!\w)"
    r"|\b(?:weekdays?|weekends?|today|tomorrow|yesterday|tonight|now|soon|eod|eow|eom|eoq|eoy|cob|"
    r"end\s+of\s+day|close\s+of\s+business|week\s+ending|(?:day|week|month|quarter|year)-end|"
    r"q[1-4]|h[12]\s+20\d{2}|(?:in|for|during)\s+h[12]|(?:first|second|third|fourth|1st|2nd|3rd|4th)\s+(?:quarter|half))\b"
    r"|\b(?:this|next|last|coming|upcoming|past|following|previous|prior|current)\s+"
    r"(?:minute|min|hour|hr|day|week|wk|weekend|fortnight|month|mo|quarter|qtr|year|yr|decade)s?\b"
    r"|\b(?:end|start|beginning|close|first|last|middle|mid)\s+of\s+"
    r"(?:(?:the|this|next|last|current)\s+)?(?:hour|day|week|weekend|month|quarter|year|decade|q[1-4]|h[12])\b"
    r"|\b(?:within|in|over|during|for|next|past|last|first|final)\s+(?:the\s+)?"
    r"(?:(?:next|past|last|coming|following)\s+)?(?:\d+|a|an|one|two|three|four|five|six|seven|eight|nine|ten|twelve|twenty|thirty)\s+"
    r"(?:minutes?|mins?|hours?|hrs?|days?|weeks?|wks?|months?|mos?|quarters?|years?|yrs?)\b"
    r"|\b\d+\s+(?:minutes?|hours?|days?|weeks?|months?|years?)\s+(?:from\s+now|ago|later)\b",
    re.I,
)
_GAS_OTHER_TEMPORAL_CUE_RE = re.compile(
    r"\b20\d{2}-\d{2}-\d{2}\b"
    r"|\b\d{1,2}/\d{1,2}(?:/\d{2,4})?\b"
    r"|\bweek\s+of\b"
    r"|\b(?:in|by|for|during|throughout|through|thru|until|til|till|before|prior\s+to|up\s+to|"
    r"after|since|from|over|within|of|to)\s+(?:the\s+year\s+)?20\d{2}\b"
    r"|(?<!\w)'til\s+(?:the\s+year\s+)?20\d{2}\b"
    + "|"
    + _GAS_RELATIVE_HORIZON_RE.pattern,
    re.I,
)
_GAS_NUM_PAT = r"(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
_GAS_CLOCK_TIME_RE = re.compile(
    r"(?<!\d)(?<![+-])\b(\d{1,2}):(\d{2})(?::(\d{2}))?(?:\s*(a\.?\s*m\.?|p\.?\s*m\.?))?(?!\w)",
    re.I,
)
_GAS_CLOCK_DOT_TZ_RE = re.compile(
    r"(?<![\$\d.,])\b([01]?\d|2[0-3])\.([0-5]\d)(?:\.([0-5]\d))?(?:\s*(a\.?\s*m\.?|p\.?\s*m\.?))?"
    r"(?=\s*(?:a\.?\s*m\.?|p\.?\s*m\.?|ET|EDT|EST|UTC|GMT|PT|PDT|PST|CT|CDT|CST|MT|MDT|MST|"
    r"CET|CEST|EET|EEST|BST|JST|HKT|KST|SGT|hrs?|hours?|o['’]?clock)\b)(?!\w)",
    re.I,
)
_GAS_CLOCK_DOT_PREP_RE = re.compile(
    r"\b(?:at|by|before|prior\s+to|until|till|til|through|thru|after|since|from)\s+"
    r"(?![\$\d.,])\b([01]?\d|2[0-3])\.([0-5]\d)(?:\.([0-5]\d))?(?:\s*(a\.?\s*m\.?|p\.?\s*m\.?))?"
    r"(?!(?:\s*(?:%|bps|usd|eur|gbp|cents?|pence|dollars?|euros?|per\b|gal(?:lon)?s?|lit(?:er|re)s?|"
    r"mt\b|tons?|tonnes?|mmbtu|mwh|kwh|or\b|and\b|to\b)|[kmb]\b))(?!\w)",
    re.I,
)
_GAS_HOUR_AMPM_RE = re.compile(
    r"(?<!:)\b\d{1,2}\s*(?:a\.?\s*m\.?|p\.?\s*m\.?)(?!\w)|\b(?:noon|midnight)\b|\b\d{1,2}\s*o'?clock\b",
    re.I,
)
_GAS_TZ_SUFFIX_PAT = (
    r"(?:\s*(?:ET|EDT|EST|UTC(?:\s*[+-]\s*\d{1,2}(?::\d{2})?)?|GMT(?:\s*[+-]\s*\d{1,2}(?::\d{2})?)?|"
    r"PT|PDT|PST|CT|CDT|CST|MT|MDT|MST|CET|CEST|EET|EEST|BST))?"
)
_GAS_1159_RE = re.compile(
    rf"(?:(?<!\w)(?P<cp_til>'til)\b|\b(?P<cp>by\s+or\s+before|on\s+or\s+before|no\s+later\s+than|"
    rf"up\s+to|through|thru|until|til|till|by))\s+"
    rf"(?:11[:.]59(?:[:.]59)?\s*p\.?\s*m\.?|23[:.]59(?:[:.]59)?){_GAS_TZ_SUFFIX_PAT}\s+on\b",
    re.I,
)
_GAS_1159_TRAIL_RE = re.compile(
    rf"(?:,?\s*\(?\s*(?:(?:at|by)\s+)?(?:11[:.]59(?:[:.]59)?\s*p\.?\s*m\.?|23[:.]59(?:[:.]59)?){_GAS_TZ_SUFFIX_PAT}\s*\)?)(?!\w)",
    re.I,
)
_GAS_BAD_1159_PREFIX_RE = re.compile(
    r"\b(?:before|prior\s+to|after|since|from|starting|beginning)\s+(?:11[:.]59(?:[:.]59)?\s*p\.?\s*m\.?|23[:.]59(?:[:.]59)?)\b",
    re.I,
)
_GAS_DESC_SETTLE_CLOCK_RE = re.compile(
    rf"(?:,?\s*\(?\s*(?:(?:at|by)\s+)?(?P<clk>(?:11[:.]59(?:[:.]59)?\s*p\.?\s*m\.?|23[:.]59(?:[:.]59)?|"
    rf"\d{{1,2}}:\d{{2}}(?::\d{{2}})?\s*(?:a\.?\s*m\.?|p\.?\s*m\.?)|"
    rf"(?<![\$\d.,])(?:[01]?\d|2[0-3])\.[0-5]\d(?:\.[0-5]\d)?\s*(?:a\.?\s*m\.?|p\.?\s*m\.?)))(?:{_GAS_TZ_SUFFIX_PAT})\s*\)?)(?!\w)",
    re.I,
)


def _iter_gas_clock_matches(text: str) -> List[Tuple[int, int, int, int, Optional[str], str]]:
    hits: List[Tuple[int, int, int, int, Optional[str], str]] = []
    seen_spans: set[Tuple[int, int]] = set()
    for pat in (_GAS_CLOCK_TIME_RE, _GAS_CLOCK_DOT_TZ_RE, _GAS_CLOCK_DOT_PREP_RE):
        for cm in pat.finditer(text):
            sp = (cm.start(1), cm.end(2))
            if sp in seen_spans:
                continue
            seen_spans.add(sp)
            hh, mm, ss = int(cm.group(1)), int(cm.group(2)), cm.group(3)
            ap = re.sub(r"[\s.]+", "", (cm.group(4) or "")).lower()
            hits.append((cm.start(), cm.end(), hh, mm, ss, ap))
    hits.sort(key=lambda x: x[0])
    return hits


def _has_gas_temporal_cue(text: str) -> bool:
    s = str(text or "")
    return bool(s.strip()) and bool(
        _GAS_NON_MAY_MON_RE.search(s)
        or _GAS_CAP_MAY_RE.search(s)
        or _GAS_LOWER_MAY_CUE_RE.search(s)
        or _GAS_OTHER_TEMPORAL_CUE_RE.search(s)
    )


def _extract_gas_mdy(m: re.Match[str], pfx: str) -> Optional[Tuple[int, int, Optional[int]]]:
    m1 = m.group(f"{pfx}m1")
    if m1:
        mon = _GAS_MONTH_NUMS.get(m1.lower().rstrip("."), 0)
        dy = int(m.group(f"{pfx}d1"))
        yr = int(m.group(f"{pfx}y1")) if m.group(f"{pfx}y1") else None
        return (mon, dy, yr) if (1 <= mon <= 12 and 1 <= dy <= 31) else None
    m2 = m.group(f"{pfx}m2")
    if m2:
        mon = _GAS_MONTH_NUMS.get(m2.lower().rstrip("."), 0)
        dy = int(m.group(f"{pfx}d2"))
        yr = int(m.group(f"{pfx}y2")) if m.group(f"{pfx}y2") else None
        return (mon, dy, yr) if (1 <= mon <= 12 and 1 <= dy <= 31) else None
    iy = m.group(f"{pfx}iy")
    if iy:
        yr = int(iy)
        mon = int(m.group(f"{pfx}im"))
        dy = int(m.group(f"{pfx}id"))
        return (mon, dy, yr) if (1 <= mon <= 12 and 1 <= dy <= 31) else None
    return None


_GAS_BETWEEN_RE = re.compile(
    rf"\bbetween\s+\$?\s*(?P<lo>{_GAS_NUM_PAT})\s+and\s+\$?\s*(?P<hi>{_GAS_NUM_PAT})\b",
    re.I,
)
_GAS_THRESH_RE = re.compile(
    r"(?:(?P<pre>equal\s+to\s+or\s+(?:above|higher|below|lower)|"
    r"(?:greater|higher|more|less|lower)\s+than(?:\s+or\s+equal(?:\s+to)?)?|"
    r"at\s+least|at\s+most|above|over|below|under|"
    r"reach|hit|touch|exceeds?|dip(?:\s+to)?|drop(?:\s+to)?|fall(?:\s+to)?|be|>=|<=|≥|≤|>|<)\s*)"
    rf"\$?\s*(?P<val>{_GAS_NUM_PAT})(?:\s*(?P<post>or\s+(?:higher|above|more|greater|lower|below|less)|\+))?",
    re.I,
)
_GAS_VALID_DATE_DEADLINE_RE = re.compile(
    rf"\b(?:(?:on|by)\s+or\s+before|no\s+later\s+than)\s+(?=(?:{_GAS_MON_ALT})\.?\s+\d|20\d{{2}}-|\d{{1,2}}(?:st|nd|rd|th)?\s+(?:of\s+)?(?:{_GAS_MON_ALT}))",
    re.I,
)
def _gas_canon_text(text: str) -> str:
    s = str(text or "")
    s = re.sub(r"[\u200b-\u200f\ufeff\u00ad\u2060]+", "", s)
    s = s.translate(str.maketrans({
        "\u2212": "-", "\u2010": "-", "\u2011": "-", "\u2012": "-", "\u2013": "-", "\u2014": "-", "\u2015": "-",
        "\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"', "\u00a0": " ",
    }))
    return re.sub(r"\s+", " ", s).strip()


_GAS_ALLOWED_CANCEL_TAGS: frozenset[str] = frozenset({
    "",
    "50_50",
    "NEGRISK_YES",
    "CANCEL_RESOLVES_YES",
    "RESOLVE_YES",
    "NEGRISK_NO",
    "CANCEL_RESOLVES_NO",
    "RESOLVE_NO",
    "ZERO_YES",
})
_GAS_NO_SUBSPLIT_RE = re.compile(
    r",\s*(?=(?:(?:and|or)\s+)?(?:below|under|above|over|less\s+than|lower\s+than|greater\s+than|higher\s+than|more\s+than|"
    r"at\s+or\s+(?:below|above)|<=|>=|<|>|\b(?:otherwise|else|if|resolv(?:e|es|ed)|settl(?:e|es|ed)|counts?|pays?)\b))",
    re.I,
)


def _iter_gas_desc_clauses_with_parens(desc_txt: str) -> List[str]:
    out: List[str] = []
    for cl in re.split(r"(?<!\d)\.(?!\d)|\.(?=\s|$)|[!?;\n]", desc_txt):
        cs = cl.strip()
        if cs:
            out.append(cs)
    for pm in re.finditer(r"\(([^)]*)\)", desc_txt):
        ps = pm.group(1).strip()
        if ps:
            out.append(ps)
    return out


_GAS_NEG_COND_RE = re.compile(
    r"\b(?:not|never|neither|nor|without|exclud\w*|exclusiv\w*|unless|except\w*|other\s+than|save\s+for|barring|if|provided|subject\s+to|contingent|assuming|"
    r"otherwise|whether|prior\s+to|before|after|while|whilst|when|whenever|once|pending|following|"
    r"apart\s+from|aside\s+from|in\s+case|conditional|exclusive|minus|plus|total|cumulative(?:ly)?|"
    r"(?:post|pre|after|before)[-\s]?tax|posttax|pretax|(?:ex|non)[-\s]+[a-z]+|"
    r"as\s+soon\s+as|despite|regardless|instead|rather\s+than|combined|"
    r"false|worthless|nothing|nil|none|half|push(?:es|ed)?|tie[sd]?|draw|split|disqualif\w*|forfeit\w*|nullif\w*|void\w*|refund\w*|unknown|undetermined)\b|"
    r"[a-z]+n['’]t\b|(?:^|\W)(?:n\s*/\s*a|50[\s/-]*50)(?=\W|$)",
    re.I,
)
_GAS_NON_FULL_PAYOUT_VAL_PAT = (
    r"(?:[\"']?(?:zero|nothing|nil|none|worthless|false|neither|half|push(?:es|ed)?|tie[sd]?|draw|split|unknown|undetermined|invalid|void(?:ed)?|cancel(?:l?ed)?)\b|"
    r"(?:^|\W)n\s*/\s*a(?=\W|$)|"
    r"[\"']?\$?\s*0(?:\.\d+)?(?!\d)(?!\s*(?:or\s+(?:higher|above|more|greater|lower|below|less)|\+|"
    r"per\s+(?:gal(?:lon)?s?|lit(?:er|re)s?|mt\b|(?:metric\s+)?tons?|tonnes?|bbls?|barrels?|mmbtus?|mwh|kwh|therms?|m3|mcf|bcf)|/))|"
    r"(?:^|\W)50[\s/-]*50(?=\W|$)|"
    r"(?:^|\W)\d+(?:\.\d+)?\s*(?:cents?(?=\W|$)|(?-i:c)(?=\W|$))(?=\W|$)(?!\s*(?:per\b|/|or\s+(?:higher|above|more|greater|lower|below|less)|to\b|\+))|"
    r"(?:^|\W)(?:\d+(?:\.\d+)?\s*¢|¢\s*\d+(?:\.\d+)?)(?=\W|$)|"
    r"(?:^|\W)\d+(?:\.\d+)?\s*(?:%|percent(?=\W|$))(?=\W|$)|"
    r"(?:^|\W)(?:[1-9]\d*/[1-9]\d*|50/50)(?=\W|$)|[½⅓¼⅔¾])"
)
_GAS_DESC_STRICT_COND_RE = re.compile(
    rf"\b(?:unless|only\s+if|provided(?:\s+that)?|subject\s+to|contingent|assuming|in\s+case|"
    rf"other\s+than|save\s+for|barring|apart\s+from|aside\s+from|otherwise|as\s+soon\s+as|"
    rf"despite|regardless|instead\s+of|rather\s+than|conditional|without|except(?:ing)?|"
    rf"exclud\w*|exclusiv\w*|non[-\s]?inclusive|ineligible|invalid|inapplicable|disqualif\w*|forfeit\w*|nullif\w*|knock[\s-]*(?:in|out)|"
    rf"resolv(?:e|es|ed)\s+no\s+(?:if|when|where|unless|at|for|on)|void\w*|"
    rf"false|unknown|undetermined|nothing|nil|none|worthless|neither|half|push(?:es|ed)?|tie[sd]?|draw|split|"
    rf"after[-\s]?hours|pre[-\s]?market|extended[-\s]?hours|overnight|weekends?|holidays?|"
    rf"ignor\w*|disregard\w*|omit\w*|provisional|preliminary|unverified|unofficial|revis\w*|restat\w*|adjust\w*|"
    rf"consecutive\w*|successive\w*|remain\w*|stay\w*|hold\w*|maintain\w*|rebate|bonus|cap(?:ped)?|floor(?:ed)?|"
    rf"as\s+long\s+as|so\s+long\s+as|depend(?:s|ing|ent)?\s+(?:on|upon)|on\s+(?:the\s+)?condition|"
    rf"refund(?:ed|s|ing)?|pending|prior\s+to|while|whilst|whenever|whether)\b"
    rf"|(?:\b(?:pa(?:y|ys|id|ying)(?:\s+out)?|yield(?:s|ed|ing)?|return(?:s|ed|ing)?|settl(?:e|es|ed|ing)|"
    rf"resolv(?:e|es|ed|ing)|count(?:s|ed|ing)?|redeem(?:s|ed|ing)?|worth|payout(?:\s+is)?|payoff(?:\s+is)?|value[sd]?(?:\s+at)?|is|are|will\s+be)\s+"
    rf"(?:(?:as|to|at|for)\s+)?(?:a\s+)?{_GAS_NON_FULL_PAYOUT_VAL_PAT})"
    rf"|(?:[:=]|->|=>)\s*{_GAS_NON_FULL_PAYOUT_VAL_PAT}"
    rf"|{_GAS_NON_FULL_PAYOUT_VAL_PAT}\s+(?:payout|payoff|settlement|return|yield|value|shares?)\b"
    rf"|(?:^|\W)50[\s/-]*50(?=\W|$)|(?:^|\W)n\s*/\s*a(?=\W|$)"
    rf"|(?:^|\W)\d+(?:\.\d+)?\s*(?:cents?(?=\W|$)|(?-i:c)(?=\W|$))(?!\s*(?:per\b|/|or\s+(?:higher|above|more|greater|lower|below|less)|to\b|\+))(?=\W|$)"
    rf"|(?:^|\W)(?:\d+(?:\.\d+)?\s*¢|¢\s*\d+(?:\.\d+)?)(?=\W|$)"
    rf"|(?:^|\W)\d+(?:\.\d+)?\s*(?:%|percent(?=\W|$))(?=\W|$)|(?:^|\W)(?:[1-9]\d*/[1-9]\d*|50/50)(?=\W|$)|[½⅓¼⅔¾]",
    re.I,
)
_GAS_CANON_CANCEL_COND = (
    r"(?:cancel(?:l?ed|l?ation)?|postponed|postponement|abandoned|suspended|interrupted|halted|"
    r"delayed|rescheduled|unavailable|void(?:ed|ing)?|not\s+completed|not\s+held|no\s+acceptable\s+data)"
)
_GAS_DESC_CANCEL_BOILERPLATE_RE = re.compile(
    rf"(?:^|(?<=[.;!?\n]))\s*(?:note\s*:\s*)?(?:in\s+the\s+event\s+(?:of|that)\s+)?"
    rf"(?:(?:if\s+(?:the\s+)?(?:(?:event|market|game|match|contest|race|session|trading|exchange|source|oracle)\s+)?"
    rf"(?:is\s+)?{_GAS_CANON_CANCEL_COND}(?:\s+or\s+{_GAS_CANON_CANCEL_COND})*)"
    rf"|{_GAS_CANON_CANCEL_COND})\s*,?\s*"
    rf"(?:(?:(?:this|the)\s+)?market\s+)?(?:will\s+)?resolv(?:e|es|ed)\s+(?:(?:to|as)\s+)?(?:yes|no|50[\s/-]*50)\s*(?=[.;!?\n]|$)",
    re.I,
)
_GAS_NO_MAP_PAREN_PAT = (
    rf"(?:(?:resolv(?:e|es|ed)|settl(?:e|es|ed)|count(?:s|ed)|pa(?:y|ys|id)|is|are|will\s+be)\s+(?:(?:as|to)\s+)?(?:a\s+)?no\s+if\s+exact(?:ly)?(?:\s+\$?\s*{_GAS_NUM_PAT})?"
    rf"|exact(?:ly)?(?:\s+\$?\s*{_GAS_NUM_PAT})?(?:\s+(?:is|are|will\s+be)\s+(?:strictly\s+)?excluded|\s*(?:(?:resolv(?:e|es|ed)|settl(?:e|es|ed)|count(?:s|ed)|pa(?:y|ys|id)|is|are|will\s+be)\s+(?:(?:as|to)\s+)?(?:a\s+)?no|(?:[:=]|->|=>)\s*no))?"
    rf"|\$?\s*{_GAS_NUM_PAT}(?:\s+exact(?:ly)?)?\s+(?:(?:is|are|will\s+be)\s+(?:strictly\s+)?excluded|(?:resolv(?:e|es|ed)|settl(?:e|es|ed)|count(?:s|ed)|pa(?:y|ys|id)|is|are|will\s+be)\s+(?:(?:as|to)\s+)?(?:a\s+)?no|(?:[:=]|->|=>)\s*no)"
    rf"|(?:exclud(?:e|es|ing)|not\s+includ(?:e|es|ed|ing))\s+(?:exact(?:ly)?\s+)?\$?\s*{_GAS_NUM_PAT})"
)
_GAS_DESC_CANON_IF_CLAUSE_RE = re.compile(
    r"^\s*(?:note\s*:\s*)?(?:this\s+market\s+)?"
    r"(?:(?:resolv(?:e|es|ed)|settl(?:e|es|ed))\s+(?:as\s+)?yes\s+if\s+"
    r"(?:the\s+(?:price|average|value)\s+(?:is\s+)?)?"
    r"(?:(?:(?:strictly\s+|equal\s+to\s+or\s+)?"
    r"(?:above|below|over|under|at\s+least|at\s+most|"
    r"(?:greater|higher|more|less|lower)\s+than(?:\s+or\s+equal(?:\s+to)?)?|>=|<=|>|<)\s*"
    rf"\$?\s*{_GAS_NUM_PAT}(?:\s*(?:or\s+(?:higher|above|more|greater|lower|below|less)|\+))?)"
    rf"|\$?\s*{_GAS_NUM_PAT}\s*(?:or\s+(?:higher|above|more|greater|lower|below|less)|\+))"
    rf"(?:\s*\(\s*{_GAS_NO_MAP_PAREN_PAT}\s*\))?"
    r"|(?:resolv(?:e|es|ed)|settl(?:e|es|ed))\s+(?:as\s+)?no\s+if\s+"
    rf"(?:exact(?:ly)?(?:\s+\$?\s*{_GAS_NUM_PAT})?"
    r"|(?:the\s+(?:price|average|value)\s+(?:is\s+)?)?(?:strictly\s+|equal\s+to\s+or\s+)?"
    r"(?:above|below|over|under|at\s+least|at\s+most|"
    r"(?:greater|higher|more|less|lower)\s+than(?:\s+or\s+equal(?:\s+to)?)?|>=|<=|>|<)?\s*"
    rf"\$?\s*{_GAS_NUM_PAT}(?:\s*(?:or\s+(?:higher|above|more|greater|lower|below|less)|\+))?)"
    rf"|(?:(?:exact(?:ly)?(?:\s+\$?\s*{_GAS_NUM_PAT})?|\$?\s*{_GAS_NUM_PAT}(?:\s+exact(?:ly)?)?|the\s+price|it|this\s+market)\s+)?"
    rf"(?:resolv(?:e|es|ed)|settl(?:e|es|ed)|count(?:s|ed)?|pa(?:y|ys|id)|is|are|will\s+be)\s+(?:(?:as|to)\s+)?(?:a\s+)?no\s+if\s+exact(?:ly)?(?:\s+\$?\s*{_GAS_NUM_PAT})?)"
    r"\s*$",
    re.I,
)
_GAS_DESC_EXACT_BOUNDARY_EXCL_RE = re.compile(
    rf"^\s*(?:note\s*:\s*)?(?:(?:exact(?:ly)?\s+)?\$?\s*{_GAS_NUM_PAT}(?:\s*\(\s*exact(?:ly)?\s*\))?\s+"
    rf"(?:is|are|will\s+be)\s+(?:strictly\s+)?excluded"
    rf"|(?:exclud(?:e|es|ing)|not\s+includ(?:e|es|ed|ing))\s+(?:exact(?:ly)?\s+)?\$?\s*{_GAS_NUM_PAT})\s*$",
    re.I,
)
_GAS_DESC_CANON_BOUNDARY_NO_RE = re.compile(
    rf"^\s*(?:note\s*:\s*)?(?:"
    rf"(?:at|for|on)\s+(?:exact(?:ly)?\s+)?\$?\s*{_GAS_NUM_PAT}(?:\s*\(\s*exact(?:ly)?\s*\))?\s*,?\s*"
    rf"(?:(?:this|the)\s+(?:market|contract|position|price)\s+|market\s+|contract\s+|it\s+|shares?\s+)?"
    rf"(?:resolv(?:e|es|ed)|settl(?:e|es|ed)|count(?:s|ed)?|is|are|will\s+be)\s+(?:(?:as|to)\s+)?(?:a\s+)?no"
    rf"|(?:exact(?:ly)?\s+\$?\s*{_GAS_NUM_PAT}|\$?\s*{_GAS_NUM_PAT}\s+exact(?:ly)?)\s*"
    rf"(?:(?:[:=]|->|=>)\s*no|(?:will\s+be\s+)?(?:settled|resolved|counted)\s+(?:as|to)\s+(?:a\s+)?no|"
    rf"(?:(?:this|the)\s+market\s+|it\s+)?(?:resolv(?:e|es|ed)|settl(?:e|es|ed)|is|are|will\s+be)\s+(?:(?:as|to)\s+)?(?:a\s+)?no)"
    rf"|(?:(?:strictly\s+)?(?:below|under|less\s+than|lower\s+than|above|over|exceed(?:s|ing)?|greater\s+than|higher\s+than|more\s+than)\s+\$?\s*{_GAS_NUM_PAT})\s*"
    rf"(?:(?:this|the)\s+market\s+|it\s+)?(?:resolv(?:e|es|ed)|settl(?:e|es|ed)|count(?:s|ed)?|is|are|will\s+be)\s+(?:(?:as|to)\s+)?(?:a\s+)?no"
    rf")\s*$",
    re.I,
)
_GAS_DESC_STRICT_BOUND_PAT = (
    rf"(?:\bstrictly\s+(?:below|under|less\s+than|lower\s+than|above|over|greater\s+than|higher\s+than|more\s+than)\s+"
    rf"(?:(?:the\s+)?(?:upper|lower)\b(?:\s+bound)?|\$?\s*{_GAS_NUM_PAT})"
    rf"|\bupper\s+bound\s+strictly\s+(?:less\s+than|below)\s+\$?\s*{_GAS_NUM_PAT}(?:\s*\[l,\s*u\))?"
    rf"|\[l,\s*u\))"
)
_GAS_DESC_STRICT_BOUND_RE = re.compile(rf"^\s*(?:note\s*:\s*)?{_GAS_DESC_STRICT_BOUND_PAT}\s*$", re.I)
_GAS_DESC_BOILERPLATE_WORDS: frozenset[str] = frozenset(
    "aaa eia cme nymex ice platts eurostat insights global ara "
    "us u s usa united states american national europe european eu "
    "new york mercantile exchange henry hub ttf regular unleaded gas gasoline diesel natural futures retail pump "
    "price prices average averages avg mean touch settlement settle settles settled resolve resolves resolved resolution "
    "based on using via per from official daily summary report in at on by for of to the a an is are "
    "rounded tenths this market contract "
    "usd dollars dollar eur euros euro gbp pounds pound cents cent pence gallon gallons gal liter liters litre litres l "
    "metric ton tons tonne tonnes mt cubic meter meters metre metres m3 mmbtu mwh kwh btu therm therms gj mcf bcf ccf "
    "barrel barrels bbl kg lb lbs stocks stock inventory inventories storage "
    "time et est edt pt pst pdt ct cst cdt mt mst mdt utc gmt cet cest eet eest bst".split()
)
_GAS_DESC_OBS_PHRASE_RE = re.compile(
    r"^(?:based\s+on\s+)?(?:"
    r"(?:simple|ema|twap|vwap|settlement\s+close)\s*(?:average|price)?|"
    r"(?:daily|weekly|monthly)\s+(?:average|price)|"
    r"\d+[-\s]*day\s+rolling\s+average|"
    r"\d+\s+(?:business|trading|calendar)\s+days?\s+average"
    r")$",
    re.I,
)
_GAS_DESC_UNIT_SLASH_RE = re.compile(
    r"(?:(?<!\d)[\$€£]|\b(?:usd|eur|gbp|pln|sek|cents?|pence))\s*/\s*"
    r"(?:gal(?:lon)?s?|lit(?:er|re)s?|mt|metric\s+tons?|tonnes?|tons?|mmbtu|mwh|kwh|bbls?|barrels?|m3|kg|lb)\b",
    re.I,
)
_GAS_VALID_OR_IDIOM_RE = re.compile(
    r"\b(?:equal\s+to\s+or\s+(?:above|higher|below|lower)|"
    r"(?:greater|more|higher|less|lower|fewer)\s+than\s+or\s+equal\s+to|"
    r"(?:on|by)\s+or\s+before)\b|"
    rf"\$?\s*{_GAS_NUM_PAT}\s+or\s+(?:higher|above|more|greater|lower|below|less)(?!\s+(?:than\b|\$?\s*\d))\b",
    re.I,
)
_GAS_VALID_AND_IDIOM_RE = re.compile(
    rf"\bbetween\s+\$?\s*{_GAS_NUM_PAT}\s+and\s+\$?\s*{_GAS_NUM_PAT}\b"
    rf"|\bbetween\s+{_gas_date_pat('ca1')}\s+and\s+{_gas_date_pat('ca2')}(?!\w)"
    rf"|\bbetween\s+(?:{_GAS_MON_ALT})\.?\s+\d{{1,2}}(?:st|nd|rd|th)?\s+and\s+\d{{1,2}}(?:st|nd|rd|th)?(?:,?\s*20\d{{2}})?(?!\w)",
    re.I,
)
_GAS_Q_ALLOWED_WORDS: frozenset[str] = frozenset(
    "will does is are the a an of in for on at per national nationwide us u s usa united states american "
    "aaa eia cme nymex platts eurostat insights global ara eu europe european ttf gas gasoline regular unleaded "
    "summer blend pump retail gallon gal price prices average avg mean daily weekly monthly period natural "
    "henry hub diesel fuel stocks stock inventory inventories strictly anytime any point hit reach touch "
    "exceed exceeds dip drop fall be close closing settle settled settlement to by dollars usd".split()
)
_GAS_EV_ALLOWED_WORDS: frozenset[str] = _GAS_Q_ALLOWED_WORDS | frozenset(
    "what hits reaches benchmark benchmarks contract contracts market markets tracker ladder series index".split()
)


@_gas_dataclass(frozen=True)
class GasR0ParsedContract:
    market: Any
    commodity: str
    kind: str
    comp: str
    lo: float
    hi: Optional[float]
    lo_inc: bool
    hi_inc: bool
    win_start_ts: Optional[float]
    win_end_ts: float
    is_point_date: bool
    obs_mode: str
    authority_sig: str
    tz_tag: str
    exception_sig: Tuple[str, ...]
    unit_sig: Tuple[str, str] = ("", "")
    desc_clock_sig: str = ""
    non_boilerplate_desc_sig: Tuple[str, ...] = ()


_GAS_US_SUBNATIONAL_GEO_RE = re.compile((
    r"\b(?:alabama|alaska|arizona|arkansas|california|colorado|connecticut|delaware|florida|georgia|"
    r"hawaii|idaho|illinois|indiana|iowa|kansas|kentucky|louisiana|maine|maryland|massachusetts|"
    r"michigan|minnesota|mississippi|missouri|montana|nebraska|nevada|new\s+hampshire|new\s+jersey|"
    r"new\s+mexico|new\s+york(?:\s+city)?|north\s+carolina|north\s+dakota|ohio|oklahoma|oregon|"
    r"pennsylvania|rhode\s+island|south\s+carolina|south\s+dakota|tennessee|texas|utah|vermont|"
    r"virginia|washington(?:\s+d\.?c\.?)?|west\s+virginia|wisconsin|wyoming|"
    r"district\s+of\s+columbia|puerto\s+rico|guam|virgin\s+islands|"
    r"midwest|gulf\s+coast|west\s+coast|east\s+coast|rocky\s+mountain|new\s+england|"
    r"lower\s+atlantic|central\s+atlantic|pacific\s+northwest|padd(?:\s*[1-5])?|"
    r"los\s+angeles|san\s+francisco|san\s+diego|sacramento|bay\s+area|seattle|portland|phoenix|"
    r"las\s+vegas|denver|dallas|houston|austin|san\s+antonio|chicago|detroit|minneapolis|"
    r"st\.?\s*louis|atlanta|miami|orlando|tampa|boston|philadelphia|pittsburgh|baltimore|"
    r"cleveland|columbus|cincinnati|charlotte|nashville|new\s+orleans|nyc|honolulu|anchorage|socal|norcal)\b|"
    r"\b(?:calif|mass|penn|wash|fla|tex|mich|minn|conn|ariz|colo|okla|tenn|nebr?|wisc?|kans?|oreg?|mont)\.?(?!\w)|"
    r"\b(?:ill|ind|ark|ala|miss|nev|ida|del|pa|va|vt|md|ky|la|ga|mo|ia|n\.y|n\.j|n\.c|s\.c|n\.d|s\.d|w\.?va|n\.m|n\.h|r\.i)\.(?!\w)"
), re.I)
_GAS_NON_US_COUNTRY_RE = re.compile((
    r"\b(?:canada|canadian|ontario|toronto|quebec|montreal|vancouver|alberta|british\s+columbia|calgary|ottawa|"
    r"u\.?k\.?|united\s+kingdom|britain|british|england|scotland|wales|london|manchester|"
    r"australia|sydney|melbourne|mexico|japan|tokyo|china|india|brazil|asia|asian)\b"
), re.I)
_GAS_EU_GEO_RE = re.compile((
    r"\b(?:europe|european|eu|eurozone|germany|german|berlin|france|french|paris|italy|spain|"
    r"netherlands|dutch|belgium|poland|sweden|norway|ara|amsterdam|rotterdam|antwerp)\b"
), re.I)
_GAS_DC_RE = re.compile(r"(?<!\w)d\.?\s*c\.?(?!\w)", re.I)
_GAS_US_STATE_CODES = (
    r"AL|AK|AZ|AR|CA|CO|CT|DE|DC|FL|GA|GU|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|MI|MN|MS|MO|MT|"
    r"NE|NV|NH|NJ|NM|NY|NC|ND|OH|OK|OR|PA|PR|RI|SC|SD|TN|TX|UT|VT|VA|VI|WA|WV|WI|WY"
)
_GAS_USPS_RE = re.compile(
    r"\b(?:in|for|of|across|from|throughout|at)\s+(?-i:(?!US\b|ET\b|PT\b|EU\b|UK\b|Q[1-4]\b)[A-Z]{2})\b"
    rf"|\b(?-i:{_GAS_US_STATE_CODES})"
    r"(?:['’]s\b|(?=/(?-i:[A-Z]{2})\b)|(?=\s+(?:regular|premium|mid[-\s]?grade|midgrade|high[-\s]?grade|gas|gasoline|diesel|natural\s+gas|average|avg|state|retail|price|prices|hit|reach|exceed|dip|drop|fall|be|above|below)\b))"
)
_GAS_TZ_DESC_SANITIZE_RE = re.compile(
    r"\b(?:new\s+york\s+time|los\s+angeles\s+time|chicago\s+time|denver\s+time|london\s+time|"
    r"(?:eastern|pacific|central|mountain)\s+(?:daylight|standard)?\s*time|"
    r"coordinated\s+universal\s+time|british\s+summer\s+time|(?:central|eastern)\s+european\s+(?:summer\s+)?time)\b",
    re.I,
)
_GAS_NG_REGIONAL_HUB_RE = re.compile(
    r"\b(?:waha|socal|algonquin|transco|tetco|dominion(?:\s+south)?|permian|marcellus|sumas|malin|citygate|dawn|aeco|nbp|jkm)\b",
    re.I,
)
_GAS_US_NATIONAL_REF_RE = re.compile(r"\b(?:u\.?s\.?|usa|united\s+states|american|eia|aaa)\b", re.I)
_GAS_EU_SINGLE_COUNTRY_RE = re.compile(
    r"\b(?:germany|german|berlin|france|french|paris|italy|spain|poland|sweden|norway)\b",
    re.I,
)
_GAS_NON_REGULAR_GRADE_RE = re.compile(
    r"\b(?:premium|mid[-\s]?grade|midgrade|high[-\s]?grade|plus\s+(?:gas|gasoline|grade|unleaded)|"
    r"unleaded\s+(?:plus|super|89|91|93)|super(?:\s+(?:gas|gasoline|unleaded|grade))?|supreme|v[-\s]?power|"
    r"all[-\s]?grades?|average\s+all|(?:87|89|91|93)[-\s]*octane|octane\s*(?:87|89|91|93)|"
    r"e[-\s]?85|e[-\s]?15|e[-\s]?10|b[-\s]?20|biodiesel|ethanol|diesel|kerosene|heating\s+oil|jet\s+fuel|"
    r"propane|lpg|cng|lng|rbob|crude|wti|brent|natural\s+gas|henry\s+hub|per\s+lit(?:re|er)|"
    r"wholesale|futures?|rack|spot|(?:pre|post|after)[-\s]?tax|pretax|posttax|ex[-\s]?tax|ex[-\s]?refinery|reformulated|rfg)\b"
    r"|(?<!\.)(?<!\$)\b(?:89|91|93)\b(?!\s*(?:%|bps))",
    re.I,
)
_GAS_DIESEL_CONFLICT_RE = re.compile(_GAS_NON_REGULAR_GRADE_RE.pattern.replace("diesel|", "regular|gasoline|unleaded|"), re.I)
_GAS_DESC_NEG_GRADE_EXEMPT_RE = re.compile(
    r"\b(?:not|exclud(?:e|es|ing)|other\s+than)\s+"
    r"(?:(?:premium|mid[-\s]?grade|midgrade|plus|super|supreme|diesel|all[-\s]?grades?|e[-\s]?(?:10|15|85)|ethanol|biodiesel)(?:\s*,?\s*(?:or|and)\s+)?)+",
    re.I,
)
_GAS_DESC_NEG_DIESEL_EXEMPT_RE = re.compile(
    _GAS_DESC_NEG_GRADE_EXEMPT_RE.pattern.replace("diesel|", "regular(?:\\s+gas(?:oline)?)?|gasoline|unleaded|"),
    re.I,
)
_GAS_DESC_STATE_ATTR_RE = re.compile(r"\b(?:aaa\s+state|state\s+gas\s+price\s+averages?)\b", re.I)
_GAS_STOCKS_RE = re.compile(r"\b(?:stocks?|inventor(?:y|ies)|storage)\b", re.I)
_GAS_TZ_OFFSET_RE = re.compile(r"\b(?:UTC|GMT)\s*([+-])\s*(\d{1,2})(?::(\d{2}))?\b", re.I)
_GAS_TZ_CHECK_PATTERNS: Tuple[Tuple[re.Pattern[str], str, str], ...] = tuple((re.compile(p), t, z) for p, t, z in (
    (r"\b(?:ET|EDT|EST)\b|\b(?:Eastern\s+(?:Daylight|Standard)?\s*Time|New\s+York\s+time)\b", "ET", "America/New_York"),
    (r"\b(?:PT|PDT|PST)\b|\b(?:Pacific\s+(?:Daylight|Standard)?\s*Time|Los\s+Angeles\s+time)\b", "PT", "America/Los_Angeles"),
    (r"\b(?:CT|CDT|CST)\b|\b(?:Central\s+(?:Daylight|Standard)?\s*Time|Chicago\s+time)\b", "CT", "America/Chicago"),
    (r"\b(?:MT|MDT|MST)\b|\b(?:Mountain\s+(?:Daylight|Standard)?\s*Time|Denver\s+time)\b", "MT", "America/Denver"),
    (r"\b(?:UTC|GMT)(?!\s*[+-]\s*\d)\b|\bCoordinated\s+Universal\s+Time\b", "UTC", "UTC"),
    (r"\b(?:CET|CEST)\b|\bCentral\s+European\s+(?:Summer\s+)?Time\b", "CET", "Europe/Paris"),
    (r"\b(?:EET|EEST)\b|\bEastern\s+European\s+(?:Summer\s+)?Time\b", "EET", "Europe/Helsinki"),
    (r"\bBST\b|\bBritish\s+Summer\s+Time\b", "BST", "Europe/London"),
))
_GAS_TZ_EXPLICIT_OTHER_RE = re.compile(
    r"\b(?:JST|HKT|KST|IRST|IST|SGT|AEST|AEDT|ACST|AWST|NZST|NZDT|BRT|ART|MSK|TRT|CAT|WAT|EAT|"
    r"AKST|AKDT|HST|AST|ADT|NST|NDT|WET|WEST|PKT|ICT|WIB|PHT|IDT)\b"
)
_GAS_TZ_UNMAPPED_PHRASE_RE = re.compile(
    r"\b(?:local\s+time|standard\s+time|daylight\s+(?:saving\s+)?time|summer\s+time|"
    r"(?:beijing|shanghai|tokyo|singapore|hong\s+kong|seoul|london|sydney|melbourne|moscow|toronto|paris|berlin|mumbai|delhi|dubai)\s+time)\b",
    re.I,
)
_GAS_CUR_RE = re.compile(
    r"(?P<USD>(?:(?<![a-z])|us)\$|\b(?:usd|dollars?)\b)|"
    r"(?P<CTS>¢|\bcents\b|(?<!of a )\bcent(?=\s*(?:per\b|/))|\busc\b|(?<![a-z])c\s*/\s*(?:gal|l|bbl|mt|kg|lb)\b)|"
    r"(?P<EUR>€|\beuros?\b|\beur\b)|"
    r"(?P<GBP>£|\b(?:gbp|(?<!per\s)(?<!/)pounds?(?!\s+mass))\b)|"
    r"(?P<PNC>\b(?:pence|gbx)\b|(?<![a-z])p\s*/\s*(?:gal|l|kg|lb)\b)|"
    r"(?P<OTH>\b[a-z]{1,3}\$|¥|z[łl]|\b(?:cad|aud|nzd|hkd|sgd|mxn|jpy|chf|cny|rmb|pln|sek|nok|dkk|czk|huf|brl|inr|krw|zar|rub)\b)",
    re.I,
)
_GAS_NC3 = frozenset(
    "AAA EIA CME ICE ARA USA NYC UTC GMT BST CET EET EST EDT CST CDT MST MDT PST PDT JST HKT KST TTF NBP JKM "
    "GAL BBL MWH KWH BTU MCF BCF CCF NOT AND THE FOR AVG MAX MIN LOW GAS OIL WTI".split()
)
_GAS_QTY_RE = re.compile(
    r"(?P<GAL>\b(?:gallons?|gal)\b)|"
    r"(?P<MT>\b(?:metric\s+tons?|tonnes?|per\s+(?:metric\s+)?tons?|per\s+mt)\b|/\s*(?:mt|tons?)\b|[\$€£¢¥₹₩₺₽]\s*/\s*t\b)|"
    r"(?P<ST>\bshort\s+tons?\b)|(?P<BBL>\b(?:barrels?|bbls?)\b)|"
    r"(?P<L>\blit(?:er|re)s?\b|\bper\s+l\b|(?:[\$€£¢¥₹₩₺₽]|\b(?:usd|eur|gbp|pln|sek|cents?|pence|price))\s*/\s*l\b)|"
    r"(?P<KG>\b(?:kilograms?|kgs?)\b)|(?P<LB>\blbs?\b|(?:\bper|[\$€£¢¥₹₩₺/])\s*pounds?\b)|"
    r"(?P<M3>\b(?:cubic\s+met(?:er|re)s?|cbm|m3|m\^3|m\u00b3)\b)|"
    r"(?P<EN>\b(?:mwh|kwh|mmbtus?|btus?|therms?|gj|mcf|bcf|ccf)\b)",
    re.I,
)
_GAS_BU_RE = re.compile(
    r"(?<!as\s)(?<!resolves\s)(?<!settles\s)(?<!settled\s)\bper[-\s]+(?!(?:the|an?|aaa|eia|cme|ice|platts|reuters|eurostat|insights)\b)[a-z0-9][a-z0-9^³-]*(?=\W|$)|"
    r"(?:[\$€£¢¥₹₩₺₽]|\b(?:usd|eur|gbp|pln|sek|cad|aud|nzd|hkd|sgd|mxn|jpy|chf|cny|rmb|nok|dkk|czk|huf|brl|inr|krw|zar|rub|cents?|pence|price))\s*/\s*[a-z0-9][a-z0-9^³-]*(?=\W|$)|"
    r"\d\s*/\s*(?:\d[\d,.]*\s*(?:__Q__|[a-z]+)|[a-z][a-z0-9^³-]*)(?=\W|$)|"
    r"\b\d[\d,.]*\s*(?:[kmb]\s*)?__Q__\b",
    re.I,
)
_GAS_DESC_NEG_RE = re.compile(
    rf"\b(?:not|never|neither|nor|without|exclud\w*|exclusiv\w*|unless|except\w*|other\s+than|non[-\s]?inclusive|"
    rf"false|unknown|undetermined|void\w*|ineligible|disqualif\w*|invalid|inapplicable|forfeit\w*|nullif\w*|"
    rf"nothing|nil|none|worthless|half|push(?:es|ed)?|tie[sd]?|draw|split|"
    rf"(?:pa(?:y|ys|id|ying)(?:\s+out)?|yield(?:s|ed|ing)?|return(?:s|ed|ing)?|settl(?:e|es|ed|ing)|"
    rf"resolv(?:e|es|ed|ing)|count(?:s|ed|ing)?|redeem(?:s|ed|ing)?|worth|payout(?:\s+is)?|payoff(?:\s+is)?|value[sd]?(?:\s+at)?|is|are|will\s+be)\s+"
    rf"(?:(?:as|to|at|for)\s+)?(?:a\s+)?(?:[\"']?no\b|{_GAS_NON_FULL_PAYOUT_VAL_PAT})|"
    rf"no\b(?!\s+later\s+than)(?!\s+acceptable\s+data))\b|"
    rf"(?:[:=]|->|=>)\s*(?:[\"']?no\b|{_GAS_NON_FULL_PAYOUT_VAL_PAT})|n['’]t\b|"
    rf"(?:^|\W)(?:50[\s/-]*50|n\s*/\s*a)(?=\W|$)|"
    rf"(?:^|\W)\d+(?:\.\d+)?\s*(?:%|percent(?=\W|$))(?=\W|$)|"
    rf"(?:^|\W)(?:\d+(?:\.\d+)?\s*¢|¢\s*\d+(?:\.\d+)?)(?=\W|$)|"
    rf"(?:^|\W)(?:[1-9]\d*/[1-9]\d*|50/50)(?=\W|$)|[½⅓¼⅔¾]",
    re.I,
)


def _classify_gas_commodity(q_blob: str, src_blob: str, desc_blob: str = "") -> Optional[str]:
    ql = q_blob.lower()
    sl = src_blob.lower()
    desc_clean = _GAS_TZ_DESC_SANITIZE_RE.sub(" ", desc_blob or "")

    def _has_bad_geo(a_txt: str, b_txt: str) -> bool:
        return bool(
            _GAS_US_SUBNATIONAL_GEO_RE.search(a_txt) or _GAS_NON_US_COUNTRY_RE.search(a_txt)
            or _GAS_DC_RE.search(a_txt) or _GAS_USPS_RE.search(a_txt)
            or (b_txt and (_GAS_US_SUBNATIONAL_GEO_RE.search(b_txt) or _GAS_NON_US_COUNTRY_RE.search(b_txt)
                           or _GAS_DC_RE.search(b_txt) or _GAS_USPS_RE.search(b_txt)))
        )

    if "natural gas" in ql or "henry hub" in ql or re.search(r"\b(?:ttf|nbp|jkm|aeco)\b", ql):
        desc_ng = re.sub(r"\bnew\s+york\s+mercantile\s+exchange\b", " ", desc_clean, flags=re.I)
        if _has_bad_geo(q_blob, desc_ng) or _GAS_STOCKS_RE.search(f"{ql} {desc_clean.lower()} {sl}"):
            return None
        ng_chk = re.sub(r"\b(?:futures?|natural\s+gas|henry\s+hub)\b", " ", f"{ql} {desc_ng}", flags=re.I)
        if _GAS_DIESEL_CONFLICT_RE.search(ng_chk) or re.search(r"\b(?:retail|residential|commercial|industrial|gallon|gal|pump)\b", ng_chk, re.I) or re.search(r"\bnot\s+(?:natural\s+gas|henry\s+hub|ttf)\b", desc_ng, re.I):
            return None
        if re.search(r"\bttf\b", ql) or re.search(r"\b(?:europe|european|dutch)\b", ql):
            if "henry hub" in f"{ql} {desc_ng.lower()} {sl}" or _GAS_NG_REGIONAL_HUB_RE.search(f"{ql} {desc_ng}") or _GAS_US_NATIONAL_REF_RE.search(f"{q_blob} {desc_ng} {sl}"):
                return None
            return "EU_TTF_NATURAL_GAS"
        if _GAS_NG_REGIONAL_HUB_RE.search(f"{ql} {desc_ng} {sl}") or _GAS_EU_GEO_RE.search(f"{ql} {desc_ng}") or re.search(r"\bttf\b", f"{desc_ng} {sl}", re.I):
            return None
        return "NATURAL_GAS"

    has_sub_or_non_us = _has_bad_geo(q_blob, desc_clean)
    if "diesel" in ql:
        if has_sub_or_non_us or re.search(r"[?&](?:state|region|city|metro)=|/state[-_]?gas|/states?/", sl):
            return None
        desc_d = _GAS_DESC_NEG_DIESEL_EXEMPT_RE.sub(" ", desc_clean) if desc_clean else ""
        if _GAS_DIESEL_CONFLICT_RE.search(f"{ql} {desc_d}") or (desc_clean and re.search(r"\bnot\s+diesel\b", desc_clean, re.I)):
            return None
        has_stk = bool(_GAS_STOCKS_RE.search(f"{ql} {desc_clean.lower()} {sl}"))
        if has_stk and ("$" in q_blob or re.search(r"\b(?:retail|pump|gallon|gal|dollars?|usd)\b", f"{ql} {desc_clean}", re.I)):
            return None
        if re.search(r"\b(?:eu|europe|european|ara|amsterdam|rotterdam|antwerp|eurostat|insights\s+global)\b", f"{ql} {sl} {desc_clean.lower()}"):
            if _GAS_US_NATIONAL_REF_RE.search(f"{q_blob} {desc_clean}") or _GAS_EU_SINGLE_COUNTRY_RE.search(f"{q_blob} {desc_clean}"):
                return None
            return "EU_DIESEL_STOCKS" if has_stk else "EU_DIESEL"
        if _GAS_EU_GEO_RE.search(f"{q_blob} {desc_clean}") or (desc_d and re.search(r"\bgas\b", desc_d, re.I)):
            return None
        return "US_DIESEL_STOCKS" if has_stk else "US_DIESEL"

    desc_aaa = _GAS_DESC_NEG_GRADE_EXEMPT_RE.sub(" ", desc_clean) if desc_clean else ""
    if (
        _GAS_NON_REGULAR_GRADE_RE.search(ql) or (desc_aaa and _GAS_NON_REGULAR_GRADE_RE.search(desc_aaa))
        or _GAS_STOCKS_RE.search(f"{ql} {desc_clean.lower()} {sl}")
        or (desc_clean and re.search(r"\bnot\s+(?:regular|aaa)\b", desc_clean, re.I))
        or has_sub_or_non_us or _GAS_EU_GEO_RE.search(q_blob) or (desc_clean and _GAS_EU_GEO_RE.search(desc_clean))
        or _GAS_DESC_STATE_ATTR_RE.search(f"{q_blob} {desc_blob}")
        or re.search(r"[?&](?:state|region|city|metro)=|/state[-_]?gas|/states?/", f"{sl} {desc_blob}")
    ):
        return None
    if ("gas" in ql or "gasoline" in ql) and (
        "gasprices.aaa.com" in sl or "aaa" in ql or "us gas" in ql or "u.s. gas" in ql
        or ("regular" in ql and ("us" in ql or "u.s." in ql or "national" in ql or "aaa" in desc_clean.lower()))
    ):
        return "AAA_REGULAR_GAS"
    return None


def _extract_gas_desc_clock_and_clean(desc_raw: str) -> Tuple[Optional[str], str]:
    s = re.sub(r"https?://\S+", " ", str(desc_raw or "")).replace("\u2019", "'").replace("\u2018", "'").replace("\u2013", "-").replace("\u2014", "-")
    if not s.strip():
        return "", ""
    s_nots = _GAS_TZ_OFFSET_RE.sub(" ", s)
    if re.search(r"\b(?:before|prior\s+to|after|since|from|starting|beginning|between)\s+\d{1,2}\s*(?:a\.?\s*m\.?|p\.?\s*m\.?)", s_nots, re.I):
        return None, s
    clks: set[str] = set()
    for st_c, _, hh, mm, _, ap in _iter_gas_clock_matches(s_nots):
        if re.search(r"\b(?:before|prior\s+to|after|since|from|starting|beginning|between)\s*$", s_nots[:st_c], re.I):
            return None, s
        if ap == "pm" and hh < 12:
            hh += 12
        elif ap == "am" and hh == 12:
            hh = 0
        if hh == 23 and mm == 59:
            continue
        clks.add(f"{hh:02d}:{mm:02d}")
    if len(clks) > 1:
        return None, s

    def _strip_settle_clk(m_sc: re.Match[str]) -> str:
        tail = s[m_sc.end():]
        if re.match(r"^\s*(?:on|by|before|prior\s+to|until|through|thru)\b", tail, re.I):
            return m_sc.group(0)
        return " "

    s_clean = _GAS_DESC_SETTLE_CLOCK_RE.sub(_strip_settle_clk, s)
    return (next(iter(clks), "")), s_clean


def gas_r0_parse_window_detail(
    m: Any, *, tz_info: Any = _GAS_NY_TZ_DEFAULT,
) -> Optional[Tuple[Tuple[Optional[float], float, bool], str, str, str]]:
    q_txt = _gas_canon_text(getattr(m, "question", "") or "")
    ev_txt = _gas_canon_text(getattr(m, "event_title", "") or "")
    gl_txt = _gas_canon_text(getattr(m, "group_item_title", "") or "")
    desc_txt = _gas_canon_text(getattr(m, "description", "") or "")
    end_ts_raw = getattr(m, "end_ts", None)
    start_ts_raw = getattr(m, "start_ts", None)
    ref_year = _gas_datetime.fromtimestamp(float(end_ts_raw), tz=tz_info).year if end_ts_raw else _gas_datetime.now(tz=tz_info).year
    REJ = ("REJECT", None, "")

    def _valid_start(we_val: float) -> Optional[float]:
        if start_ts_raw is None:
            return None
        try:
            st_f = float(start_ts_raw)
            if math.isfinite(st_f) and st_f < we_val:
                return st_f
        except (TypeError, ValueError):
            pass
        return None

    def _resolve_yr(yr_opt: Optional[int], mon: int, dy: int, *, is_month_end: bool = False) -> int:
        if yr_opt is not None:
            return yr_opt
        yr = ref_year
        if end_ts_raw is not None:
            try:
                er = float(end_ts_raw)
                if math.isfinite(er) and er > 0.0:
                    if is_month_end:
                        dn = _gas_datetime(yr + 1, 1, 1, 0, 0, 0, tzinfo=tz_info) if mon == 12 else _gas_datetime(yr, mon + 1, 1, 0, 0, 0, tzinfo=tz_info)
                        ts_probe = (dn - _gas_timedelta(seconds=1)).timestamp()
                    else:
                        ts_probe = _gas_datetime(yr, mon, dy, 23, 59, 59, tzinfo=tz_info).timestamp()
                    if (ts_probe - er) > 180.0 * 86400.0:
                        yr -= 1
                    elif (er - ts_probe) > 180.0 * 86400.0:
                        yr += 1
            except (TypeError, ValueError, OverflowError):
                pass
        return yr

    def _match_window_text(raw_blob: str) -> Tuple[str, Optional[Tuple[Optional[float], float, bool]], str]:
        blob = str(raw_blob or "").replace("\u2019", "'").replace("\u2018", "'").replace("\u2013", "-").replace("\u2014", "-")
        if not blob.strip():
            return "NO_CUE", None, blob
        if re.search(r"\b\d{1,2}/\d{1,2}(?:/\d{2,4})?\b", blob):
            return REJ
        for _, _, hh, mm, ss, ap in _iter_gas_clock_matches(blob):
            if not ((ss is None or int(ss) == 59) and ((hh == 11 and mm == 59 and ap == "pm") or (hh == 23 and mm == 59 and not ap))):
                return REJ
        if _GAS_HOUR_AMPM_RE.search(blob) or _GAS_BAD_1159_PREFIX_RE.search(blob) or _GAS_RELATIVE_HORIZON_RE.search(blob):
            return REJ
        norm_blob = _GAS_1159_RE.sub(lambda m_cp: m_cp.group("cp_til") or m_cp.group("cp"), blob)
        if norm_blob == blob and re.search(r"\b(?:11[:.]59|23[:.]59)\b", blob) and re.search(r"\bon\s+" + _gas_date_pat("chk"), blob, re.I):
            return REJ
        norm_blob = _GAS_1159_TRAIL_RE.sub("", norm_blob)

        def _finish(m_sp: re.Match[str], ws_base: Optional[float], we: float, is_pt: bool, need_st: bool) -> Tuple[str, Optional[Tuple[Optional[float], float, bool]], str]:
            rem_s = norm_blob[:m_sp.start()] + " " + norm_blob[m_sp.end():]
            if _has_gas_temporal_cue(rem_s) or _GAS_UNCONSUMED_PREP_RE.search(rem_s):
                return REJ
            st_valid = _valid_start(we)
            if need_st and start_ts_raw is not None and st_valid is None:
                return REJ
            if ws_base is None:
                return "MATCH", (st_valid, we, is_pt), rem_s
            ws_v = max(ws_base, st_valid) if st_valid is not None else ws_base
            return "MATCH", (ws_v, we, is_pt), rem_s

        mr = _GAS_RANGE_RE.search(norm_blob)
        if mr:
            if _GAS_BAD_RANGE_PREFIX_RE.search(norm_blob[:mr.start()]) or _GAS_BAD_SUFFIX_RE.search(norm_blob[mr.end():]):
                return REJ
            d1_tup = d2_tup = None
            if mr.group("sm_m"):
                if (mr.group("sm_sep") or "").lower() == "and" and "between" not in (mr.group("sm_kw") or "").lower():
                    return REJ
                mon_s = _GAS_MONTH_NUMS.get(mr.group("sm_m").lower().rstrip("."), 0)
                dy1, dy2 = int(mr.group("sm_d1")), int(mr.group("sm_d2"))
                yr_s = int(mr.group("sm_y")) if mr.group("sm_y") else None
                if not (1 <= mon_s <= 12 and 1 <= dy1 <= dy2 <= 31):
                    return REJ
                d1_tup, d2_tup = (mon_s, dy1, yr_s), (mon_s, dy2, yr_s)
            else:
                for pa, pb in (("r1", "r2"), ("r3", "r4"), ("r5", "r6")):
                    t1, t2 = _extract_gas_mdy(mr, pa), _extract_gas_mdy(mr, pb)
                    if t1 is not None and t2 is not None:
                        d1_tup, d2_tup = t1, t2
                        break
            if d1_tup is None or d2_tup is None:
                return REJ
            m1, d1_v, y1 = d1_tup
            m2, d2_v, y2 = d2_tup
            if y1 is None and y2 is not None:
                y1 = y2
            elif y2 is None and y1 is not None:
                y2 = y1
            elif y1 is None and y2 is None:
                y1 = y2 = _resolve_yr(None, m2, d2_v)
            try:
                dt1 = _gas_datetime(int(y1), m1, d1_v, 0, 0, 0, tzinfo=tz_info)
                dt2_end = _gas_datetime(int(y2), m2, d2_v, 23, 59, 59, tzinfo=tz_info)
            except ValueError:
                return REJ
            if dt1 > dt2_end:
                return REJ
            return _finish(mr, dt1.timestamp(), dt2_end.timestamp(), False, True)

        mw = _GAS_WEEK_RE.search(norm_blob)
        if mw:
            if _GAS_BAD_WEEK_PREFIX_RE.search(norm_blob[:mw.start()]) or _GAS_BAD_SUFFIX_RE.search(norm_blob[mw.end():]):
                return REJ
            wt = _extract_gas_mdy(mw, "w")
            if wt is None:
                return REJ
            mon, dy, yr_opt = wt
            try:
                d0 = _gas_datetime(_resolve_yr(yr_opt, mon, dy), mon, dy, 0, 0, 0, tzinfo=tz_info)
                d_end = d0 + _gas_timedelta(days=7) - _gas_timedelta(seconds=1)
            except ValueError:
                return REJ
            return _finish(mw, d0.timestamp(), d_end.timestamp(), False, True)

        md = _GAS_SINGLE_DATE_RE.search(norm_blob)
        if md:
            if _GAS_BAD_DATE_PREFIX_RE.search(norm_blob[:md.start()]) or _GAS_BAD_SUFFIX_RE.search(norm_blob[md.end():]):
                return REJ
            st_tup = _extract_gas_mdy(md, "s")
            if st_tup is None:
                return REJ
            mon, dy, yr_opt = st_tup
            yr = _resolve_yr(yr_opt, mon, dy)
            try:
                d0 = _gas_datetime(yr, mon, dy, 0, 0, 0, tzinfo=tz_info)
                d1 = _gas_datetime(yr, mon, dy, 23, 59, 59, tzinfo=tz_info)
            except ValueError:
                return REJ
            prep_l = (md.group("prep") or md.group("prep_til") or "").strip().lower()
            is_on_for = prep_l in {"on", "for"}
            return _finish(md, d0.timestamp() if is_on_for else None, d1.timestamp(), prep_l == "on", is_on_for)

        if _GAS_BARE_DATE_RE.search(norm_blob):
            return REJ

        me = _GAS_MON_ONLY_RE.search(norm_blob)
        if me:
            if _GAS_BAD_MON_PREFIX_RE.search(norm_blob[:me.start()]) or _GAS_BAD_SUFFIX_RE.search(norm_blob[me.end():]):
                return REJ
            m_str = me.group("m") or me.group("bm") or ""
            if me.group("bm") and m_str.lower() == "may" and not m_str[:1].isupper():
                return REJ
            mon = _GAS_MONTH_NUMS.get(m_str.lower().rstrip("."), 0)
            if not (1 <= mon <= 12):
                return REJ
            yr_str = me.group("y") or me.group("by")
            yr = _resolve_yr(int(yr_str) if yr_str else None, mon, 1, is_month_end=True)
            try:
                d0 = _gas_datetime(yr, mon, 1, 0, 0, 0, tzinfo=tz_info)
                d_next = _gas_datetime(yr + 1, 1, 1, 0, 0, 0, tzinfo=tz_info) if mon == 12 else _gas_datetime(yr, mon + 1, 1, 0, 0, 0, tzinfo=tz_info)
            except ValueError:
                return REJ
            is_end = "end" in (me.group("kw") or "").lower()
            return _finish(me, None if is_end else d0.timestamp(), (d_next - _gas_timedelta(seconds=1)).timestamp(), False, not is_end)

        if _has_gas_temporal_cue(norm_blob) or _GAS_UNCONSUMED_PREP_RE.search(norm_blob):
            return REJ
        return "NO_CUE", None, norm_blob

    q_status, q_matched, q_rem = _match_window_text(q_txt)
    gl_status, gl_matched, gl_rem = _match_window_text(gl_txt)
    ev_status, ev_matched, ev_rem = _match_window_text(ev_txt)
    if "REJECT" in (q_status, gl_status, ev_status):
        return None
    if q_matched is not None and gl_matched is not None:
        if (
            abs(q_matched[1] - gl_matched[1]) > 60.0 or q_matched[2] != gl_matched[2]
            or (q_matched[0] is None) != (gl_matched[0] is None)
            or (q_matched[0] is not None and gl_matched[0] is not None and abs(q_matched[0] - gl_matched[0]) > 60.0)
        ):
            return None
    child_matched = q_matched if q_matched is not None else gl_matched
    chosen_win: Optional[Tuple[Optional[float], float, bool]] = None
    if child_matched is not None:
        if ev_matched is not None:
            c_ws, c_we, c_pt = child_matched
            e_ws, e_we, e_pt = ev_matched
            if e_pt:
                if (
                    not c_pt or abs(c_we - e_we) > 60.0 or (c_ws is None) != (e_ws is None)
                    or (c_ws is not None and e_ws is not None and abs(c_ws - e_ws) > 60.0)
                ):
                    return None
            elif c_we > e_we + 60.0 or (e_ws is not None and (c_ws is None or c_ws < e_ws - 60.0)):
                return None
        chosen_win = child_matched
    elif ev_matched is not None:
        chosen_win = ev_matched

    clk_sig, desc_for_win = _extract_gas_desc_clock_and_clean(desc_txt)
    if clk_sig is None:
        return None
    desc_status, desc_matched, _ = _match_window_text(desc_for_win)
    if desc_status == "REJECT":
        return None
    if desc_matched is not None:
        if chosen_win is not None:
            d_ws, d_we, d_pt = desc_matched
            c_ws, c_we, c_pt = chosen_win
            if (
                d_pt != c_pt
                or abs(d_we - c_we) > 120.0
                or (d_ws is None) != (c_ws is None)
                or (d_ws is not None and c_ws is not None and abs(d_ws - c_ws) > 120.0)
            ):
                return None
        else:
            chosen_win = desc_matched

    if chosen_win is not None:
        return chosen_win, q_rem, gl_rem, ev_rem
    if end_ts_raw is not None and math.isfinite(float(end_ts_raw)) and float(end_ts_raw) > 0.0:
        we = float(end_ts_raw)
        return (_valid_start(we), we, False), q_rem, gl_rem, ev_rem
    return None


def gas_r0_parse_window(m: Any, *, tz_info: Any = _GAS_NY_TZ_DEFAULT) -> Optional[Tuple[Optional[float], float, bool]]:
    det = gas_r0_parse_window_detail(m, tz_info=tz_info)
    return det[0] if det is not None else None


def gas_r0_parse_energy_contract(
    m: Any,
    *,
    extract_auth_fn: Any,
    extract_tz_fn: Any,
    extract_exc_fn: Any,
    ny_tz: Any = _GAS_NY_TZ_DEFAULT,
    parse_daily_bracket_fn: Any = None,
) -> Optional[GasR0ParsedContract]:
    if (
        getattr(m, "closed_or_archived", False) or not getattr(m, "is_standard_yes_no", True)
        or str(getattr(m, "cancel_rule_tag", "") or "").strip().upper() not in _GAS_ALLOWED_CANCEL_TAGS
        or (callable(getattr(m, "is_d001_disputed_quarantined", None)) and m.is_d001_disputed_quarantined())
        or getattr(m, "is_other_outcome", False) or getattr(m, "is_placeholder_outcome", False) or getattr(m, "neg_risk_augmented", False)
        or not getattr(m, "enable_order_book", True) or not getattr(m, "accepting_orders", True)
    ):
        return None

    q = _gas_canon_text(getattr(m, "question", "") or "")
    gl = _gas_canon_text(getattr(m, "group_item_title", "") or "")
    desc = _gas_canon_text(getattr(m, "description", "") or "")
    ev_t = _gas_canon_text(getattr(m, "event_title", "") or "")
    src = str(getattr(m, "resolution_source", "") or "")

    ev_q_gl = f"{q} {gl} {ev_t}"
    if ";" in ev_q_gl or q.count("?") > 1 or ev_t.count("?") > 1 or "?" in gl or "?" in desc:
        return None
    if _GAS_NEG_COND_RE.search(_GAS_VALID_DATE_DEADLINE_RE.sub(" ", ev_q_gl)):
        return None
    if re.search(r"\bor\b", _GAS_VALID_OR_IDIOM_RE.sub(" ", ev_q_gl), re.I):
        return None
    if re.search(r"\band\b|&", _GAS_VALID_AND_IDIOM_RE.sub(" ", ev_q_gl), re.I):
        return None

    commodity = _classify_gas_commodity(f"{ev_t} {q} {gl}", src, desc)
    if not commodity:
        return None

    desc_norm_c = desc
    desc_cond = re.sub(r"https?://\S+", " ", desc_norm_c)
    desc_cond = _GAS_DESC_CANCEL_BOILERPLATE_RE.sub(" ", desc_cond)
    if "diesel" in commodity.lower():
        desc_cond = _GAS_DESC_NEG_DIESEL_EXEMPT_RE.sub(" ", desc_cond)
    else:
        desc_cond = _GAS_DESC_NEG_GRADE_EXEMPT_RE.sub(" ", desc_cond)
    desc_cond = _GAS_TZ_OFFSET_RE.sub(" ", desc_cond)
    desc_cond = _GAS_TZ_DESC_SANITIZE_RE.sub(" ", desc_cond)
    for _pat_tz_c, _, _ in _GAS_TZ_CHECK_PATTERNS:
        desc_cond = _pat_tz_c.sub(" ", desc_cond)
    desc_cond = _GAS_DESC_SETTLE_CLOCK_RE.sub(" ", desc_cond)
    desc_cond = _GAS_1159_TRAIL_RE.sub(" ", desc_cond)
    canon_rule_clauses: List[str] = []
    for cl_c in _iter_gas_desc_clauses_with_parens(desc_cond):
        cl_c_s = cl_c.strip()
        if not cl_c_s:
            continue
        if (
            _GAS_DESC_CANON_IF_CLAUSE_RE.match(cl_c_s)
            or _GAS_DESC_EXACT_BOUNDARY_EXCL_RE.match(cl_c_s)
            or _GAS_DESC_CANON_BOUNDARY_NO_RE.match(cl_c_s)
            or _GAS_DESC_STRICT_BOUND_RE.match(cl_c_s)
        ):
            canon_rule_clauses.append(cl_c_s)
            continue
        if _GAS_DESC_STRICT_COND_RE.search(cl_c_s) or re.search(r"\bif\b", cl_c_s, re.I):
            return None
        for _ms_b in re.finditer(_GAS_DESC_STRICT_BOUND_PAT, cl_c_s, re.I):
            canon_rule_clauses.append(_ms_b.group(0))
        cl_c_no_note = re.sub(_GAS_DESC_STRICT_BOUND_PAT, " ", cl_c_s, flags=re.I)
        cl_c_no_note = re.sub(r"^\s*(?:note|brackets?|markets?|series|source|oracle)\s*:", " ", cl_c_no_note, flags=re.I)
        cl_c_no_note = re.sub(r"\b\d{1,2}:\d{2}(?::\d{2})?\b", " ", cl_c_no_note)
        if re.search(r"=|->|=>", cl_c_no_note) or re.search(
            r"\b(?:no|yes|exact(?:ly)?|strictly|includ\w*|inclusiv\w*|exclud\w*|exclusiv\w*|bound\w*|pay\w*|payout\w*|payoff\w*)\b",
            cl_c_no_note,
            re.I,
        ):
            return None

    u_nu = re.sub(r"https?://\S+", " ", f"{q} {gl} {ev_t} {desc}")
    u_all = f"{u_nu} {re.sub(r'https?://[^/]+', ' ', src)}"
    cur_h = (
        {(mc.group(0).upper() if mc.lastgroup == "OTH" else mc.lastgroup) for mc in _GAS_CUR_RE.finditer(u_all)}
        | {f"S{ord(c):x}" for c in u_nu if c not in "$¢€£¥" and unicodedata.category(c) == "Sc"}
        | {
            mi.group(1) or mi.group(2) or mi.group(3)
            for mi in re.finditer(r"(?:\bin|\bprice\s+in)\s+(?-i:([A-Z]{3}))\b|(?:^|[\s(\d])(?-i:([A-Z]{3}))(?=\s*(?:per\b|/))|\d\s*(?-i:([A-Z]{3}))\b", u_nu)
            if (mi.group(1) or mi.group(2) or mi.group(3)) not in _GAS_NC3
        }
    )
    qty_h = {(mq.group(0).upper().rstrip("S") if mq.lastgroup == "EN" else mq.lastgroup) for mq in _GAS_QTY_RE.finditer(u_all)}
    u_sub = _GAS_QTY_RE.sub(" __Q__ ", u_nu)
    if len(cur_h) > 1 or len(qty_h) > 1 or _GAS_BU_RE.search(u_sub):
        return None
    if re.search(r"(?:\bper[-\s]+|/\s*)(?:\d[\d,.]*|\b(?:hundred|thousand|million|billion|dozen|k|m)\b)\s*(?:__Q__|\b[a-z]+\b)", u_sub, re.I):
        return None
    cur_u, qty_u = next(iter(cur_h), ""), next(iter(qty_h), "")
    if (
        ("_STOCKS" not in commodity and not cur_u)
        or ("NATURAL_GAS" in commodity and qty_u in {"GAL", "L", "BBL"})
        or ("NATURAL_GAS" not in commodity and qty_u in {"MWH", "KWH", "MMBTU", "BTU", "THERM", "GJ", "MCF", "BCF", "CCF"})
        or (commodity == "AAA_REGULAR_GAS" and (cur_u != "USD" or (qty_u and qty_u != "GAL")))
    ):
        return None

    _mt_fix = lambda s_x: re.sub(r"(\bper\s+|/\s*)mt\b", r"\1metric ton", s_x, flags=re.I)
    m_for_tz = m
    if re.search(r"(?:\bper\s+|/\s*)mt\b", f"{q} {gl} {ev_t} {desc}", re.I):
        m_for_tz = _gas_SimpleNamespace(
            question=_mt_fix(q),
            group_item_title=_mt_fix(gl),
            event_title=_mt_fix(ev_t),
            description=_mt_fix(desc),
            resolution_source=src,
        )
    tz_tag, tz_iana = extract_tz_fn(m_for_tz)
    tz_tag_s = str(tz_tag or "UNSPECIFIED")
    tz_hits: Dict[str, Any] = {}
    has_signed_offset = False
    for blob_tz in (q, gl, ev_t, desc):
        if not blob_tz:
            continue
        blob_tz_clean = _mt_fix(blob_tz)
        for om in _GAS_TZ_OFFSET_RE.finditer(blob_tz_clean):
            sign = om.group(1)
            hh = int(om.group(2))
            mm = int(om.group(3) or 0)
            if hh > 14 or mm not in (0, 15, 30, 45):
                return None
            if hh == 0 and mm == 0:
                otag, o_tz = "UTC", _gas_timezone.utc
            else:
                otag = f"UTC{sign}{hh:02d}:{mm:02d}"
                delta = _gas_timedelta(hours=hh, minutes=mm)
                o_tz = _gas_timezone(delta if sign == "+" else -delta)
                has_signed_offset = True
            tz_hits[otag] = o_tz
        for pat_tz, tag_tz, iana_tz in _GAS_TZ_CHECK_PATTERNS:
            if pat_tz.search(blob_tz_clean):
                tz_hits[tag_tz] = iana_tz
        for oem in _GAS_TZ_EXPLICIT_OTHER_RE.finditer(blob_tz_clean):
            tz_hits[oem.group(0).upper()] = "UTC"
        blob_no_std_tz = _GAS_TZ_DESC_SANITIZE_RE.sub(" ", blob_tz_clean)
        if _GAS_TZ_UNMAPPED_PHRASE_RE.search(blob_no_std_tz):
            return None

    if len(tz_hits) > 1 or tz_tag_s.startswith("CONFLICTING_TZ"):
        return None
    tz_obj: Any = ny_tz
    if len(tz_hits) == 1:
        hit_tag, hit_val = next(iter(tz_hits.items()))
        _m_tzs = _GAS_TZ_OFFSET_RE.fullmatch(tz_tag_s)
        _norm_tzs = (
            ("UTC" if (int(_m_tzs.group(2)) == 0 and int(_m_tzs.group(3) or 0) == 0) else f"UTC{_m_tzs.group(1)}{int(_m_tzs.group(2)):02d}:{int(_m_tzs.group(3) or 0):02d}")
            if _m_tzs else tz_tag_s
        )
        if has_signed_offset and (_norm_tzs in ("UTC", "UNSPECIFIED") or _norm_tzs == hit_tag):
            tz_tag_s = hit_tag
            tz_obj = hit_val
        elif tz_tag_s == "UNSPECIFIED":
            tz_tag_s = hit_tag
            if isinstance(hit_val, _gas_timezone):
                tz_obj = hit_val
            else:
                tz_iana = str(hit_val)
        elif _norm_tzs != hit_tag:
            return None

    if not isinstance(tz_obj, _gas_timezone):
        if tz_tag_s == "UTC":
            tz_obj = _gas_timezone.utc
        elif tz_tag_s not in {"UNSPECIFIED", "ET"} and tz_iana:
            try:
                tz_obj = _gas_ZoneInfo(str(tz_iana))
            except Exception:
                from src.polymarket_research.detectors_logical_and_specialized import resolve_tz
                tz_obj = resolve_tz(str(tz_iana))

    win_det = gas_r0_parse_window_detail(m, tz_info=tz_obj)
    if win_det is None:
        return None
    (win_start_ts, win_end_ts, is_pt), q_rem_w, gl_rem_w, ev_rem_w = win_det
    clk_sig, _ = _extract_gas_desc_clock_and_clean(desc)
    if clk_sig is None:
        return None

    desc_l = desc_norm_c.lower()
    if "diesel" in commodity.lower():
        desc_rule = _GAS_DESC_NEG_DIESEL_EXEMPT_RE.sub(" ", desc_l)
    else:
        desc_rule = _GAS_DESC_NEG_GRADE_EXEMPT_RE.sub(" ", desc_l)
    desc_rule = re.sub(r"\(\s*(?:low|high)\s*\)", " ", desc_rule, flags=re.I)

    qgl_ev_l = f"{q} {gl} {ev_t}".lower()
    all4_l = f"{qgl_ev_l} {desc_l}"
    has_low_mark = bool("↓" in q or "↓" in gl or "↓" in ev_t or "↓" in desc or re.search(r"\(\s*low\s*\)", all4_l))
    has_high_mark = bool("↑" in q or "↑" in gl or "↑" in ev_t or "↑" in desc or re.search(r"\(\s*high\s*\)", all4_l))
    if has_low_mark and has_high_mark:
        return None

    desc_rule_clean = _GAS_DESC_CANCEL_BOILERPLATE_RE.sub(" ", desc_rule)
    d_cls = _iter_gas_desc_clauses_with_parens(desc_rule_clean)
    paren_override = any(
        _GAS_DESC_NEG_RE.search(pc) or re.search(r"\b(?:strictly|exact(?:ly)?|if|unless)\b", pc, re.I)
        for pc in re.findall(r"\(([^)]*)\)", desc_rule_clean)
    )

    def _hup(p: str) -> bool:
        ms = [c for c in d_cls if re.search(p, c)]
        return bool(ms) and not any(_GAS_DESC_NEG_RE.search(c) for c in ms)

    def _vp_p(v: float) -> str:
        sg = f"{v:.10f}".rstrip("0").rstrip(".") if math.isfinite(v) else f"{v:g}"
        if "." in sg:
            ip, fp = sg.split(".", 1)
            ip_c = f"{int(ip):,}"
            base = rf"(?:{re.escape(ip)}|{re.escape(ip_c)})\.{re.escape(fp)}0*" if ip_c != ip else rf"{re.escape(sg)}0*"
        else:
            ip_c = f"{int(sg):,}"
            base = rf"(?:{re.escape(sg)}|{re.escape(ip_c)})(?:\.0+)?" if ip_c != sg else rf"{re.escape(sg)}(?:\.0+)?"
        return rf"(?:(?<![\d.,])(?:\$\s*)?){base}"

    _non_yes_out_re = re.compile(
        rf"(?:\b(?:pa(?:y|ys|id|ying)(?:\s+out)?|yield(?:s|ed|ing)?|return(?:s|ed|ing)?|settl(?:e|es|ed|ing)|"
        rf"resolv(?:e|es|ed|ing)|count(?:s|ed|ing)?|redeem(?:s|ed|ing)?|worth|payout(?:\s+is)?|payoff(?:\s+is)?|value[sd]?(?:\s+at)?|is|are|will\s+be)\s+"
        rf"(?:(?:as|to|at|for)\s+)?(?:a\s+)?(?:[\"']?no\b|{_GAS_NON_FULL_PAYOUT_VAL_PAT}))"
        rf"|(?:[:=]|->|=>)\s*(?:[\"']?no\b|{_GAS_NON_FULL_PAYOUT_VAL_PAT})"
        rf"|{_GAS_NON_FULL_PAYOUT_VAL_PAT}\s+(?:payout|payoff|settlement|return|yield|value|shares?)\b"
        rf"|\b(?:forfeit\w*|nullif\w*|disqualif\w*|void\w*|ineligible|invalid|inapplicable|refund\w*|"
        rf"false|unknown|undetermined|worthless|nothing|nil|none|neither|half|push(?:es|ed)?|tie[sd]?|draw|split)\b"
        rf"|(?:^|\W)50[\s/-]*50(?=\W|$)|(?:^|\W)n\s*/\s*a(?=\W|$)"
        rf"|(?:^|\W)\d+(?:\.\d+)?\s*(?:cents?(?=\W|$)|(?-i:c)(?=\W|$))(?!\s*(?:per\b|/|or\s+(?:higher|above|more|greater|lower|below|less)|to\b|\+))(?=\W|$)"
        rf"|(?:^|\W)(?:\d+(?:\.\d+)?\s*¢|¢\s*\d+(?:\.\d+)?)(?=\W|$)"
        rf"|(?:^|\W)\d+(?:\.\d+)?\s*(?:%|percent(?=\W|$))(?=\W|$)|(?:^|\W)(?:[1-9]\d*/[1-9]\d*|50/50)(?=\W|$)|[½⅓¼⅔¾]"
        rf"|(?<!not\s)(?<!no\s)\b(?:excluded|exclusive\s+of|not\s+included)\b|\bexclud(?:e|es|ing)\b",
        re.I,
    )
    if _non_yes_out_re.search(ev_q_gl):
        return None

    def _has_boundary_contra(v: float, *, dir_up: Optional[bool], skip_strict: bool = False) -> bool:
        vp = _vp_p(v)
        if not skip_strict:
            strict_p = (
                rf"(?:\bstrictly\s+(?:>|above|greater|higher|more|over)\b(?:\s*(?:(?:the\s+)?lower\b|{vp}(?!\d)))?)"
                if dir_up is True else
                (rf"(?:\bstrictly\s+(?:<|below|under|less|lower)\b(?:\s*(?:(?:the\s+)?upper\b|{vp}(?!\d)))?)" if dir_up is False else None)
            )
            if strict_p:
                for cl in d_cls:
                    if re.search(strict_p, cl) and not re.search(r"\b(?:not\s+strictly|resolves?\s+no\s+if\s+strictly)\b", cl):
                        return True
        excl_p = (
            rf"(?<!not\s)\bexclusive\s+of\s+{vp}(?!\d)|"
            rf"(?<!not\s){vp}(?!\d)\s*(?:\(\s*exact\s*\)\s*)?(?:is|are|will\s+be)\s+(?:strictly\s+)?excluded\b|"
            rf"\bnot\s+includ(?:e|ed|ing)\s+{vp}(?!\d)|{vp}(?!\d)\s+(?:is|are|will\s+be)\s+not\s+included\b|"
            rf"\bexclud(?:e|es|ing)\s+(?:exact(?:ly)?\s+)?{vp}(?!\d)"
        )
        if re.search(excl_p, desc_rule_clean):
            return True
        for cl_n in d_cls:
            if dir_up is True:
                cl_chk = re.sub(
                    rf"(?:\b(?:resolv(?:e|es|ed)|settl(?:e|es|ed)|count(?:s|ed)?|pa(?:y|ys|id)|is|are|will\s+be)\s+(?:(?:as|to)\s+)?(?:a\s+)?no\s+(?:if|when|where)\s+)?"
                    rf"(?:(?<!at\s)(?<!equal\s)(?<!to\s)(?<!or\s)(?<!not\s)(?<!no\s)(?:\bstrictly\s+)?\b(?:below|under|less\s+than|lower\s+than)\s*|(?<![<>!=])<(?!=)\s*){vp}(?!\d)(?!\s*(?:or\s+(?:equal|at|{vp})|\(?\s*includ|,?\s*{vp}))",
                    " ",
                    cl_n,
                )
            elif dir_up is False:
                cl_chk = re.sub(
                    rf"(?:\b(?:resolv(?:e|es|ed)|settl(?:e|es|ed)|count(?:s|ed)?|pa(?:y|ys|id)|is|are|will\s+be)\s+(?:(?:as|to)\s+)?(?:a\s+)?no\s+(?:if|when|where)\s+)?"
                    rf"(?:(?<!at\s)(?<!equal\s)(?<!to\s)(?<!or\s)(?<!not\s)(?<!no\s)(?:\bstrictly\s+)?\b(?:above|over|exceed(?:s|ing)?|greater\s+than|higher\s+than|more\s+than)\s*|(?<![<>!=])>(?!=)\s*){vp}(?!\d)(?!\s*(?:or\s+(?:equal|at|{vp})|\(?\s*includ|,?\s*{vp}))",
                    " ",
                    cl_n,
                )
            else:
                cl_chk = cl_n
            has_b_cue = bool(re.search(rf"{vp}(?!\d)|\b(?:exact(?:ly)?|tie[sd]?|push(?:es|ed)?)\b", cl_chk))
            if has_b_cue and _non_yes_out_re.search(cl_chk):
                return True
        return False

    def _has_boundary_affirm_yes(v: float, *, dir_up: Optional[bool] = None, bound_word: str = "") -> bool:
        vp = _vp_p(v)
        bw_p = rf"|\b{bound_word}(?:\s+bound)?\b" if bound_word else ""
        for cl_y in d_cls:
            cl_yc = _GAS_BETWEEN_RE.sub(" ", cl_y)
            if dir_up is True:
                cl_yc = re.sub(
                    rf"(?:(?<!at\s)(?<!equal\s)(?<!to\s)(?<!or\s)(?<!not\s)(?<!no\s)(?:\bstrictly\s+)?\b(?:above|over|exceed(?:s|ing)?|greater\s+than|higher\s+than|more\s+than)\s*|(?<![<>!=])>(?!=)\s*){vp}(?!\d)(?!\s*(?:or\s+(?:equal|at|{vp})|\(?\s*includ|,?\s*{vp}))",
                    " ",
                    cl_yc,
                )
            elif dir_up is False:
                cl_yc = re.sub(
                    rf"(?:(?<!at\s)(?<!equal\s)(?<!to\s)(?<!or\s)(?<!not\s)(?<!no\s)(?:\bstrictly\s+)?\b(?:below|under|less\s+than|lower\s+than)\s*|(?<![<>!=])<(?!=)\s*){vp}(?!\d)(?!\s*(?:or\s+(?:equal|at|{vp})|\(?\s*includ|,?\s*{vp}))",
                    " ",
                    cl_yc,
                )
            if bound_word == "upper":
                cl_yc = re.sub(rf"\bstrictly\s+below(?:\s+(?:the\s+)?upper\b|\s*{vp}(?!\d))", " ", cl_yc)
            elif bound_word == "lower":
                cl_yc = re.sub(rf"\bstrictly\s+above(?:\s+(?:the\s+)?lower\b|\s*{vp}(?!\d))", " ", cl_yc)
            if _GAS_DESC_NEG_RE.search(cl_yc):
                continue
            if re.search(rf"(?:{vp}(?!\d){bw_p}|\bexact(?:ly)?\b)", cl_yc) and re.search(
                r"(?:\b(?:resolv(?:e|es|ed)|settl(?:e|es|ed)|count(?:s|ed)?|pa(?:y|ys|id)|is|are|will\s+be)\s+(?:(?:as|to)\s+)?(?:a\s+)?yes\b|"
                r"(?:[:=]|->|=>)\s*yes\b|\binclusiv\w*\b|\binclud(?:e|es|ed|ing)\b|"
                r"(?:>=|<=|≥|≤|\bor\s+equal(?:\s+to)?\b|\bat\s+(?:least|most|or\s+(?:above|below))\b))",
                cl_yc,
            ):
                return True
        return False

    def _has_strict_ineq_in_desc(v: float, *, dir_up: bool) -> bool:
        vp = _vp_p(v)
        if dir_up:
            same_strict = rf"(?:(?<![<>!=])>(?!=)\s*{vp}|(?<!at\s)(?<!equal\s)(?<!to\s)(?<!or\s)(?<!not\s)(?<!no\s)\b(?:strictly\s+)?(?:above|over|exceed(?:s|ing)?|in\s+excess\s+of|greater\s+than|higher\s+than|more\s+than)\s+{vp})(?!\d)(?!\s*(?:or\s+(?:higher|above|more|greater|equal(?:\s+to)?)|>=|≥))"
            opp_strict = rf"(?:(?<![<>!=])<(?!=)\s*{vp}|(?<!at\s)(?<!equal\s)(?<!to\s)(?<!or\s)(?<!not\s)(?<!no\s)\b(?:strictly\s+)?(?:below|under|less\s+than|lower\s+than)\s+{vp})(?!\d)(?!\s*(?:or\s+(?:lower|below|less|equal(?:\s+to)?)|<=|≤))"
        else:
            same_strict = rf"(?:(?<![<>!=])<(?!=)\s*{vp}|(?<!at\s)(?<!equal\s)(?<!to\s)(?<!or\s)(?<!not\s)(?<!no\s)\b(?:strictly\s+)?(?:below|under|less\s+than|lower\s+than)\s+{vp})(?!\d)(?!\s*(?:or\s+(?:lower|below|less|equal(?:\s+to)?)|<=|≤))"
            opp_strict = rf"(?:(?<![<>!=])>(?!=)\s*{vp}|(?<!at\s)(?<!equal\s)(?<!to\s)(?<!or\s)(?<!not\s)(?<!no\s)\b(?:strictly\s+)?(?:above|over|exceed(?:s|ing)?|in\s+excess\s+of|greater\s+than|higher\s+than|more\s+than)\s+{vp})(?!\d)(?!\s*(?:or\s+(?:higher|above|more|greater|equal(?:\s+to)?)|>=|≥))"
        for cl_si in d_cls:
            for sub_si in _GAS_NO_SUBSPLIT_RE.split(cl_si):
                if re.search(same_strict, sub_si, re.I):
                    return True
                if re.search(opp_strict, sub_si, re.I) and not _GAS_DESC_NEG_RE.search(sub_si):
                    return True
        return False

    is_low_desc = _hup(r"\bequal\s+to\s+or\s+below\b") and not _hup(r"\bequal\s+to\s+or\s+above\b|\bor\s+(?:above|higher)\b")

    def _parse_single_strike_text(probe: str, *, allow_daily_bracket: bool = False) -> Tuple[str, Optional[Tuple[str, str, float, Optional[float], bool, bool]], str]:
        REJ_S = ("REJECT", None, "")
        if not probe.strip():
            return "NONE", None, probe
        mb = _GAS_BETWEEN_RE.search(probe)
        if mb:
            if re.search(r"\bstrictly\b", probe, re.I):
                return REJ_S
            rem_p = probe[:mb.start()] + " " + probe[mb.end():]
            if _GAS_BETWEEN_RE.search(rem_p) or re.search(r"\bor\s+(?:higher|above|more|greater|lower|below|less)\b|\+", rem_p, re.I):
                return REJ_S
            if any(not (float(x.group("val").replace(",", "")) <= 0.0 or 1990 <= float(x.group("val").replace(",", "")) <= 2040) for x in _GAS_THRESH_RE.finditer(rem_p) if ((x.group("pre") or "").strip().lower() != "be" or x.group("post"))):
                return REJ_S
            a_v, b_v = float(mb.group("lo").replace(",", "")), float(mb.group("hi").replace(",", ""))
            if not (b_v > a_v > 0.0):
                return REJ_S
            if _has_boundary_contra(a_v, dir_up=True) or _has_strict_ineq_in_desc(a_v, dir_up=True) or re.search(r"\(\s*l\s*,\s*u\s*[\)\]]", desc_rule_clean, re.I):
                return REJ_S
            hi_excl = (not paren_override) and _hup(rf"\bstrictly\s+below(?:\s+(?:(?:the\s+)?upper\b|{_vp_p(b_v)}\b)|\b(?!\s*\$?\s*\d))|\[l,\s*u\)")
            if (not hi_excl and (_has_boundary_contra(b_v, dir_up=False) or _has_strict_ineq_in_desc(b_v, dir_up=False))) or (hi_excl and (_has_boundary_contra(b_v, dir_up=False, skip_strict=True) or _has_boundary_affirm_yes(b_v, dir_up=False, bound_word="upper"))):
                return REJ_S
            return "OK", ("RANGE", "RANGE", a_v, b_v, True, not hi_excl), rem_p
        if allow_daily_bracket and not _has_gas_temporal_cue(probe) and callable(parse_daily_bracket_fn):
            gb = parse_daily_bracket_fn(probe)
            if gb is not None:
                rem_gb = re.sub(r"<\s*\$?\s*\d+(?:\.\d+)?|\$?\s*\d+(?:\.\d+)?\s*\+|\$?\s*\d+(?:\.\d+)?\s*(?:[-–—]|\bto\b)\s*\$?\s*\d+(?:\.\d+)?", " ", probe, count=1, flags=re.I)
                if gb[0] == 0.0 and math.isfinite(gb[1]):
                    v_lt = round(gb[1] + 1e-6, 4)
                    if _has_boundary_affirm_yes(v_lt, dir_up=False):
                        return REJ_S
                    return "OK", ("DOWN", "LT", v_lt, None, True, False), rem_gb
                if not math.isfinite(gb[1]):
                    if re.search(r"\bstrictly\b", probe, re.I) or _has_boundary_contra(gb[0], dir_up=True) or _has_strict_ineq_in_desc(gb[0], dir_up=True):
                        return REJ_S
                    return "OK", ("UP", "GTE", gb[0], None, True, True), rem_gb
                if gb[1] > gb[0] > 0.0:
                    if re.search(r"\bstrictly\b", probe, re.I) or _has_boundary_contra(gb[0], dir_up=True) or _has_strict_ineq_in_desc(gb[0], dir_up=True) or re.search(r"\(\s*l\s*,\s*u\s*[\)\]]", desc_rule_clean, re.I):
                        return REJ_S
                    hi_excl_gb = (not paren_override) and _hup(rf"\bstrictly\s+below(?:\s+(?:(?:the\s+)?upper\b|{_vp_p(gb[1])}\b)|\b(?!\s*\$?\s*\d))|\[l,\s*u\)")
                    if (not hi_excl_gb and (_has_boundary_contra(gb[1], dir_up=False) or _has_strict_ineq_in_desc(gb[1], dir_up=False))) or (hi_excl_gb and (_has_boundary_contra(gb[1], dir_up=False, skip_strict=True) or _has_boundary_affirm_yes(gb[1], dir_up=False, bound_word="upper"))):
                        return REJ_S
                    return "OK", ("RANGE", "RANGE", gb[0], gb[1], True, not hi_excl_gb), rem_gb
                return REJ_S
        mts = [
            x for x in _GAS_THRESH_RE.finditer(probe)
            if not (float(x.group("val").replace(",", "")) <= 0.0 or 1990 <= float(x.group("val").replace(",", "")) <= 2040)
            and not ((x.group("pre") or "").strip().lower() == "be" and not x.group("post"))
        ]
        if len(mts) > 1:
            return REJ_S
        if not mts:
            return "NONE", None, probe
        mt = mts[0]
        rem_t = probe[:mt.start()] + " " + probe[mt.end():]
        val = float(mt.group("val").replace(",", ""))
        pre = (mt.group("pre") or "").strip().lower()
        post = (mt.group("post") or "").strip().lower()
        if post and pre not in {"", "be"}:
            return REJ_S
        is_strict = bool(re.search(r"\bstrictly\b", probe, re.I))
        if pre in {">=", "≥"} or "at least" in pre or "equal to or above" in pre or "equal to or higher" in pre or ("or equal" in pre and any(w in pre for w in ("greater", "higher", "more"))) or post in {"+", "or higher", "or above", "or more", "or greater"}:
            if has_low_mark or is_low_desc or is_strict or _has_boundary_contra(val, dir_up=True) or _has_strict_ineq_in_desc(val, dir_up=True):
                return REJ_S
            return "OK", ("UP", "GTE", val, None, True, True), rem_t
        if pre in {"<=", "≤"} or "at most" in pre or "equal to or below" in pre or "equal to or lower" in pre or ("or equal" in pre and any(w in pre for w in ("less", "lower"))) or post in {"or lower", "or below", "or less"}:
            if has_high_mark or is_strict or _has_boundary_contra(val, dir_up=False) or _has_strict_ineq_in_desc(val, dir_up=False):
                return REJ_S
            return "OK", ("DOWN", "LTE", val, None, True, True), rem_t
        if any(w in pre for w in ("dip", "drop", "fall")):
            if has_high_mark or is_strict:
                return REJ_S
            c_dn = "LT" if "below" in pre else "LTE"
            if c_dn == "LTE" and (_has_boundary_contra(val, dir_up=False) or _has_strict_ineq_in_desc(val, dir_up=False)):
                return REJ_S
            if c_dn == "LT" and _has_boundary_affirm_yes(val, dir_up=False):
                return REJ_S
            return "OK", ("DOWN", c_dn, val, None, True, True), rem_t
        if any(w in pre for w in ("reach", "hit", "touch")):
            if is_strict:
                return REJ_S
            is_dn = has_low_mark or is_low_desc
            if _has_boundary_contra(val, dir_up=not is_dn) or _has_strict_ineq_in_desc(val, dir_up=not is_dn):
                return REJ_S
            return "OK", ("DOWN" if is_dn else "UP", "LTE" if is_dn else "GTE", val, None, True, True), rem_t
        vp = _vp_p(val)
        if pre in {">"} or any(w in pre for w in ("above", "over", "exceed", "greater", "higher", "more")):
            if has_low_mark or is_low_desc:
                return REJ_S
            inc_u = (not paren_override) and (not _has_boundary_contra(val, dir_up=True)) and _hup(
                rf"(?:>=|≥|equal\s+to\s+or\s+(?:above|higher|more|greater)|greater\s+than\s+or\s+equal\s+to|at\s+(?:or\s+above|least))\s*{vp}\b|{vp}\b\s*(?:\+|or\s+(?:higher|above|more|greater)\b)"
            )
            if inc_u and _has_strict_ineq_in_desc(val, dir_up=True):
                return REJ_S
            return REJ_S if (is_strict and inc_u) else ("OK", ("UP", "GTE" if (not is_strict and inc_u) else "GT", val, None, True, True), rem_t)
        if pre in {"<"} or any(w in pre for w in ("below", "under", "less", "lower")):
            if has_high_mark:
                return REJ_S
            inc_d = (not paren_override) and (not _has_boundary_contra(val, dir_up=False)) and _hup(
                rf"(?:<=|≤|equal\s+to\s+or\s+(?:below|lower|less)|less\s+than\s+or\s+equal\s+to|at\s+(?:or\s+below|most))\s*{vp}\b|{vp}\b\s*or\s+(?:lower|below|less)\b"
            )
            if inc_d and _has_strict_ineq_in_desc(val, dir_up=False):
                return REJ_S
            return REJ_S if (is_strict and inc_d) else ("OK", ("DOWN", "LTE" if (not is_strict and inc_d) else "LT", val, None, True, True), rem_t)
        return "NONE", None, probe

    st_q, res_q, q_rem_ws = _parse_single_strike_text(q_rem_w, allow_daily_bracket=False)
    st_gl, res_gl, gl_rem_ws = _parse_single_strike_text(gl_rem_w, allow_daily_bracket=True)
    st_ev, res_ev, ev_rem_ws = _parse_single_strike_text(ev_rem_w, allow_daily_bracket=True)
    if "REJECT" in (st_q, st_gl, st_ev):
        return None
    _sk = lambda r: (r[0], r[1], round(r[2], 4), None if r[3] is None else round(r[3], 4))
    if res_q and res_gl and _sk(res_q) != _sk(res_gl):
        return None
    chosen = res_q or res_gl
    if not chosen or (res_ev and _sk(res_ev) != _sk(chosen)):
        return None
    if res_gl is None:
        m_bg = re.match(rf"^\s*(?:[↑↓]\s*)?\$?\s*({_GAS_NUM_PAT})(?:\s*\(\s*(?:low|high)\s*\))?\s*$", gl_rem_ws, flags=re.I)
        if m_bg:
            if chosen[0] == "RANGE" or abs(float(m_bg.group(1).replace(",", "")) - chosen[2]) > 1e-4:
                return None
            gl_rem_ws = " "
    for rem_cand, allow_w in ((q_rem_ws, _GAS_Q_ALLOWED_WORDS), (gl_rem_ws, _GAS_Q_ALLOWED_WORDS), (ev_rem_ws, _GAS_EV_ALLOWED_WORDS)):
        rem_clean = re.sub(r"[?.,()\s↓↑-]+", " ", re.sub(r"\(\s*(?:low|high)\s*\)", " ", rem_cand, flags=re.I)).strip()
        if rem_clean and (re.search(r"[^a-zA-Z\s]", rem_clean) or not (set(rem_clean.lower().split()) <= allow_w)):
            return None

    kind, comp, lo, hi, lo_inc, hi_inc = chosen
    if (
        (kind == "RANGE" and (has_low_mark or has_high_mark))
        or (kind == "UP" and (has_low_mark or re.search(r"\b(?:dip|drop|fall)\b", f"{q_rem_ws} {gl_rem_ws}", re.I)))
        or (kind == "DOWN" and (has_high_mark or re.search(r"\bexceeds?\b", f"{q_rem_ws} {gl_rem_ws}", re.I)))
        or (comp == "GT" and _has_boundary_affirm_yes(lo, dir_up=True))
        or (comp == "LT" and _has_boundary_affirm_yes(lo, dir_up=False))
        or (comp == "GTE" and (_has_boundary_contra(lo, dir_up=True) or _has_strict_ineq_in_desc(lo, dir_up=True)))
        or (comp == "LTE" and (_has_boundary_contra(lo, dir_up=False) or _has_strict_ineq_in_desc(lo, dir_up=False)))
    ):
        return None
    for cl_rc in canon_rule_clauses:
        rc_nums = [float(nx.replace(",", "")) for nx in re.findall(_GAS_NUM_PAT, cl_rc)]
        if rc_nums and not all(any(abs(nv - tv) <= 1e-4 for tv in (lo, hi) if tv is not None) for nv in rc_nums):
            return None

    qd_l = f"{qgl_ev_l} {desc_rule}"
    _dur_umap = {
        "minute": "min", "min": "min", "hour": "hr", "hr": "hr", "day": "d",
        "week": "wk", "wk": "wk", "month": "mo", "mo": "mo", "quarter": "qtr", "qtr": "qtr", "year": "yr", "yr": "yr",
    }

    def _norm_dur(num_s: str, unit_s: str, dt_s: str = "") -> str:
        u = _dur_umap.get(unit_s.lower().rstrip("s"), unit_s.lower())
        dt_p = dt_s.lower().strip()[:3] if dt_s else ""
        return f"{num_s}{dt_p}{u}"

    _kw_hmap = {
        "monthly": "m", "weekly": "w", "daily": "d", "biweekly": "2wk", "fortnightly": "2wk",
        "quarterly": "qtr", "annual": "yr", "annually": "yr", "yearly": "yr",
        "ytd": "ytd", "mtd": "mtd", "qtd": "qtd", "period": "p", "rolling": "p", "moving": "p",
    }
    _dt_opt = r"(?:(?P<dt>business|calendar|trading|market|working)[-\s]+)?"
    _tdt_opt = r"(?:(?P<tdt>business|calendar|trading|market|working)[-\s]+)?"
    _u_dur = r"minutes?|mins?|hours?|hrs?|days?|weeks?|wks?|months?|mos?|quarters?|qtrs?|years?|yrs?"
    avg_hz: set[str] = set()
    _avg_pat = re.compile(
        rf"\b(?:"
        rf"(?:(?P<num>\d+(?:\.\d+)?)[-\s]*{_dt_opt}(?P<nu>{_u_dur})"
        rf"|(?P<kw>monthly|weekly|daily|biweekly|fortnightly|quarterly|annual(?:ly)?|yearly|ytd|mtd|qtd|period|rolling|moving|{_GAS_MON_ALT}))"
        rf"(?:\s+(?:rolling|moving|simple|weighted|exponential(?:ly)?|geometric|harmonic|median|trimmed|sma|ema|ewma|wma|trailing|preceding|national|regular|gasoline|gas|diesel|price)){{0,4}}\s+(?:average|avg|mean|twap|vwap|median)"
        rf"|(?:average|avg|mean|twap|vwap|median)(?:\s+price)?\s+(?:over|for|during|across)\s+(?:the\s+(?:last|past|trailing|preceding)\s+)?"
        rf"(?P<tnum>\d+(?:\.\d+)?)[-\s]*{_tdt_opt}(?P<tnu>{_u_dur})"
        rf"|(?:simple|exponential(?:ly)?|weighted|geometric|harmonic|trimmed)\s+(?:(?:rolling|moving)\s+)?(?:average|avg|mean)"
        rf"|twap|vwap|sma|ema|ewma|wma|median|(?:average|avg|mean)\s+(?:price|over|during))\b",
        re.I,
    )
    for ma_hz in _avg_pat.finditer(qd_l):
        if ma_hz.group("num"):
            avg_hz.add(_norm_dur(ma_hz.group("num"), ma_hz.group("nu"), ma_hz.group("dt") or ""))
        elif ma_hz.group("tnum"):
            avg_hz.add(_norm_dur(ma_hz.group("tnum"), ma_hz.group("tnu"), ma_hz.group("tdt") or ""))
        elif ma_hz.group("kw"):
            kw_l = ma_hz.group("kw").lower()
            avg_hz.add(_kw_hmap.get(kw_l, "m"))
        else:
            avg_hz.add("p")

    avg_methods: set[str] = set()
    for m_pat, m_tag in (
        (r"\b(?:twap|time[-\s]+weighted(?:\s+(?:average|avg|mean)(?:\s+price)?)?)\b", "TWAP"),
        (r"\b(?:vwap|volume[-\s]+weighted(?:\s+(?:average|avg|mean)(?:\s+price)?)?)\b", "VWAP"),
        (r"\b(?:ema|ewma|exponential(?:ly)?(?:\s+weighted)?(?:\s+(?:moving\s+)?(?:average|avg|mean))?)\b", "EMA"),
        (r"\b(?:wma|(?<!time[-\s])(?<!volume[-\s])(?<!exponentially[-\s])(?<!equal[-\s])(?<!equally[-\s])weighted(?:\s+moving)?\s+(?:average|avg|mean)|linearly\s+weighted)\b", "WMA"),
        (r"\b(?:sma|simple(?:\s+(?:rolling|moving))?\s+(?:average|avg|mean)|arithmetic\s+(?:average|avg|mean))\b", "SIMPLE"),
        (r"\bmedian\b", "MEDIAN"),
        (r"\bgeometric(?:\s+(?:average|avg|mean))?\b", "GEOMETRIC"),
        (r"\bharmonic(?:\s+(?:average|avg|mean))?\b", "HARMONIC"),
        (r"\btrimmed\s+(?:average|avg|mean)\b", "TRIMMED"),
    ):
        if re.search(m_pat, qd_l):
            avg_methods.add(m_tag)

    has_touch = bool(re.search(r"\b(?:hits?|reach(?:es)?|touch(?:es)?|dips?|drops?|falls?|at\s+any\s+point|anytime|intraday|candle\s+(?:high|low))\b", qd_l))
    has_avg = bool(re.search(r"\b(?:average(?:\s+price)?|mean|median|twap|vwap|sma|ema|ewma|wma)\b", qgl_ev_l) or avg_hz or avg_methods)
    if has_avg:
        for extra_d in re.finditer(rf"\b(\d+(?:\.\d+)?)[-\s]*(?:(business|calendar|trading|market|working)[-\s]+)?({_u_dur})\b", qd_l):
            avg_hz.add(_norm_dur(extra_d.group(1), extra_d.group(3), extra_d.group(2) or ""))
        for extra_kw in re.finditer(r"\b(biweekly|fortnightly|quarterly|annual(?:ly)?|yearly|ytd|mtd|qtd)\b", qd_l):
            avg_hz.add(_kw_hmap[extra_kw.group(1).lower()])
        if len(avg_hz) > 1 and "p" in avg_hz:
            avg_hz.discard("p")
    has_close = bool(
        re.search(r"\b(?:close|closing|settlement(?:\s+price)?|settled?|settle)\b", qgl_ev_l)
        or re.search(r"\b(?:clos(?:e|es|ed|ing)|settled?|settlement\s+(?:close|price|value|is)|final\s+settlement|candle\s+close|end[-\s]of[-\s](?:day|week|month)\b|at\s+expir(?:y|ation))\b", desc_rule)
    )
    if (has_close and (has_avg or has_touch)) or (has_avg and has_touch) or (kind == "RANGE" and has_touch) or len(avg_hz) > 1 or len(avg_methods) > 1:
        obs_mode = "AMBIGUOUS"
    elif has_avg:
        m_lbl = next(iter(avg_methods)) if avg_methods else "MEAN"
        hz_lbl = next(iter(avg_hz)) if avg_hz else "p"
        obs_mode = f"PERIOD_AVERAGE:{m_lbl}:{hz_lbl}"
    elif has_touch:
        obs_mode = "TOUCH_ANYTIME:INTRA" if re.search(r"\b(?:intraday|candle\s+(?:high|low))\b", qd_l) else "TOUCH_ANYTIME"
    elif has_close:
        obs_mode = "CLOSE_OR_POINT"
    else:
        obs_mode = "POINT_DATE" if is_pt else "AMBIGUOUS"

    def _gas_validate_desc_whitelist() -> Optional[Tuple[str, ...]]:
        if obs_mode == "AMBIGUOUS":
            return ()
        s_nb = re.sub(r"https?://\S+", " ", desc_norm_c.lower())
        s_nb = _GAS_DESC_CANCEL_BOILERPLATE_RE.sub(" ", s_nb)
        if "diesel" in commodity.lower():
            s_nb = _GAS_DESC_NEG_DIESEL_EXEMPT_RE.sub(" ", s_nb)
        else:
            s_nb = _GAS_DESC_NEG_GRADE_EXEMPT_RE.sub(" ", s_nb)
        if has_low_mark:
            s_nb = re.sub(r"\(\s*low\s*\)", " ", s_nb, flags=re.I)
        if has_high_mark:
            s_nb = re.sub(r"\(\s*high\s*\)", " ", s_nb, flags=re.I)
        s_nb = _GAS_TZ_OFFSET_RE.sub(" ", s_nb)
        s_nb = _GAS_TZ_DESC_SANITIZE_RE.sub(" ", s_nb)
        for pat_tz, _, _ in _GAS_TZ_CHECK_PATTERNS:
            s_nb = pat_tz.sub(" ", s_nb)
        s_nb = _GAS_DESC_SETTLE_CLOCK_RE.sub(" ", s_nb)
        s_nb = _GAS_1159_TRAIL_RE.sub(" ", s_nb)
        s_nb = _GAS_DESC_UNIT_SLASH_RE.sub(" ", s_nb)
        raw_parts: List[str] = []
        for pm in re.finditer(r"\(([^)]*)\)", s_nb):
            pc_s = re.sub(r"\s+", " ", pm.group(1)).strip()
            if pc_s:
                raw_parts.append(pc_s)
        for rc in re.split(r"(?<!\d)\.(?!\d)|\.(?=\s|$)|[!?;\n()]+", s_nb):
            cl_s = re.sub(r"\s+", " ", rc).strip()
            if cl_s:
                raw_parts.append(cl_s)
        canon_sigs: List[str] = []
        for cl_s in raw_parts:
            if (
                _GAS_DESC_CANON_IF_CLAUSE_RE.match(cl_s)
                or _GAS_DESC_EXACT_BOUNDARY_EXCL_RE.match(cl_s)
                or _GAS_DESC_CANON_BOUNDARY_NO_RE.match(cl_s)
            ):
                cl_nums = [float(nx.replace(",", "")) for nx in re.findall(_GAS_NUM_PAT, cl_s)]
                if cl_nums and all(any(abs(nv - tv) <= 1e-4 for tv in (lo, hi) if tv is not None) for nv in cl_nums):
                    canon_sigs.append(cl_s)
                    continue
                if not cl_nums and re.search(r"\bexact(?:ly)?\b", cl_s, re.I):
                    canon_sigs.append(cl_s)
                    continue
                return None
            if _GAS_DESC_STRICT_BOUND_RE.match(cl_s):
                sb_nums = [float(nx.replace(",", "")) for nx in re.findall(_GAS_NUM_PAT, cl_s)]
                if sb_nums:
                    if all(any(abs(nv - tv) <= 1e-4 for tv in (lo, hi) if tv is not None) for nv in sb_nums):
                        canon_sigs.append(cl_s)
                        continue
                    return None
                if kind == "RANGE":
                    canon_sigs.append(cl_s)
                    continue
                return None
            if kind == "RANGE":
                cl_sb = re.sub(_GAS_DESC_STRICT_BOUND_PAT, " ", cl_s, flags=re.I)
                cl_sb = re.sub(r"\s+", " ", cl_sb).strip()
                if cl_sb != cl_s:
                    sb_nums = [float(nx.replace(",", "")) for nx in re.findall(_GAS_NUM_PAT, cl_s)]
                    if sb_nums and not all(any(abs(nv - tv) <= 1e-4 for tv in (lo, hi) if tv is not None) for nv in sb_nums):
                        return None
                    canon_sigs.append(cl_s)
                    cl_s = cl_sb
                    if not cl_s:
                        continue
            if _GAS_DESC_OBS_PHRASE_RE.match(cl_s):
                canon_sigs.append(cl_s)
                continue
            cl_u_clean = re.sub(r"\bm(?:\^3|³|3)(?=\W|$)", " m3 ", cl_s)
            if re.search(r"[%¢$/½⅓¼⅔¾=<>≥≤~!\?↑↓\d]", re.sub(r"\bm3\b", " ", cl_u_clean)):
                return None
            if re.search(r"[^a-z0-9\s,.:'\-\"]", cl_u_clean):
                return None
            toks_nb = [t for t in re.sub(r"[,.:'\-\"]+", " ", cl_u_clean).split() if t]
            if not toks_nb:
                continue
            if all(t in _GAS_DESC_BOILERPLATE_WORDS for t in toks_nb):
                continue
            return None
        return tuple(sorted(set(canon_sigs)))

    nb_sig = _gas_validate_desc_whitelist()
    if nb_sig is None:
        return None

    return GasR0ParsedContract(
        market=m, commodity=commodity, kind=kind, comp=comp, lo=lo, hi=hi, lo_inc=lo_inc, hi_inc=hi_inc,
        win_start_ts=win_start_ts, win_end_ts=win_end_ts, is_point_date=is_pt, obs_mode=obs_mode,
        authority_sig=str(extract_auth_fn(m) or "UNSPECIFIED_AUTHORITY"), tz_tag=tz_tag_s,
        exception_sig=tuple(sorted(extract_exc_fn(m))),
        unit_sig=(cur_u, qty_u), desc_clock_sig=clk_sig,
        non_boilerplate_desc_sig=nb_sig,
    )


def gas_r0_detect_cross_horizon_and_ladder(
    markets: Sequence[Any],
    books: Mapping[str, Any],
    *,
    verifier: Optional[Any] = None,
    holdings: Optional[Mapping[str, Any]] = None,
    now_ts: Optional[float] = None,
    max_candidates: int = 200,
    ny_tz: Any = _GAS_NY_TZ_DEFAULT,
    parse_daily_bracket_fn: Any = None,
) -> List[Any]:
    from src.polymarket_research.detectors_logical_and_specialized import (
        StateSpaceBuilder,
        _build_leg_with_optional_inventory,
        _fallback_resolution_mismatch_reason,
        _finalize_detected_opportunity,
        _make_candidate_id,
        extract_exception_clause_signature,
        extract_resolution_authority_signature,
        extract_timezone_signature,
    )

    def _gas_same_atomic_void_group(ma: Any, mb: Any) -> bool:
        nr_a = bool(getattr(ma, "neg_risk", False))
        nr_b = bool(getattr(mb, "neg_risk", False))
        if nr_a != nr_b:
            return False
        if nr_a:
            gid_a = str(getattr(ma, "neg_risk_market_id", "") or "").strip()
            gid_b = str(getattr(mb, "neg_risk_market_id", "") or "").strip()
            return (
                bool(gid_a)
                and gid_a == gid_b
                and not bool(getattr(ma, "neg_risk_augmented", False))
                and not bool(getattr(mb, "neg_risk_augmented", False))
            )
        ev_a = str(getattr(ma, "event_id", "") or "").strip()
        ev_b = str(getattr(mb, "event_id", "") or "").strip()
        ca = str(getattr(ma, "cancel_rule_tag", "") or "50_50").strip().upper()
        cb = str(getattr(mb, "cancel_rule_tag", "") or "50_50").strip().upper()
        return bool(ev_a) and ev_a == ev_b and ca == cb

    def _gas_void_payouts(tag: Any, *, neg_risk: bool = False, is_other: bool = False) -> Optional[Tuple[float, float]]:
        t = str(tag or "").strip().upper()
        if t in {"VOID_REFUND", "DIVERGENT", "CANCEL_RESOLVES_NEITHER"}:
            return None
        if t in {"NEGRISK_YES", "CANCEL_RESOLVES_YES", "RESOLVE_YES"} or (neg_risk and is_other):
            return (1.0, 0.0)
        if t in {"NEGRISK_NO", "CANCEL_RESOLVES_NO", "RESOLVE_NO", "ZERO_YES"}:
            return (0.0, 1.0)
        if t in {"", "50_50"}:
            return (0.0, 1.0) if neg_risk else (0.5, 0.5)
        return None

    def _void_pair_info(ma: Any, mb: Any) -> Optional[Tuple[str, str, Tuple[float, float], Tuple[float, float]]]:
        ca_v = str(getattr(ma, "cancel_rule_tag", "") or "").strip().upper()
        cb_v = str(getattr(mb, "cancel_rule_tag", "") or "").strip().upper()
        va_v = _gas_void_payouts(ca_v, neg_risk=bool(getattr(ma, "neg_risk", False)), is_other=bool(getattr(ma, "is_other_outcome", False)))
        vb_v = _gas_void_payouts(cb_v, neg_risk=bool(getattr(mb, "neg_risk", False)), is_other=bool(getattr(mb, "is_other_outcome", False)))
        return None if (va_v is None or vb_v is None) else (ca_v, cb_v, va_v, vb_v)

    def _add_indep_voids(st_list: List[Any], ma: Any, mb: Any, va: Tuple[float, float], vb: Tuple[float, float]) -> None:
        if not _gas_same_atomic_void_group(ma, mb):
            vya, vna = va
            vyb, vnb = vb
            ya, na, yb, nb = ma.yes_token_id, ma.no_token_id, mb.yes_token_id, mb.no_token_id
            st_list.extend(
                StateSpec(k, d, 0.0, is_edge_or_void_state=True)
                for k, d in (
                    ("OMEGA_VOID_A_ONLY_B_YES", {ya: vya, na: vna, yb: 1.0, nb: 0.0}),
                    ("OMEGA_VOID_A_ONLY_B_NO", {ya: vya, na: vna, yb: 0.0, nb: 1.0}),
                    ("OMEGA_VOID_B_ONLY_A_YES", {ya: 1.0, na: 0.0, yb: vyb, nb: vnb}),
                    ("OMEGA_VOID_B_ONLY_A_NO", {ya: 0.0, na: 1.0, yb: vyb, nb: vnb}),
                )
            )

    ver = verifier or UniversalArbVerifier()
    now_f = float(_gas_time.time() if now_ts is None else now_ts)
    parsed: List[GasR0ParsedContract] = []
    for m in markets:
        if str(getattr(m, "cancel_rule_tag", "") or "").strip().upper() not in _GAS_ALLOWED_CANCEL_TAGS:
            continue
        pg = gas_r0_parse_energy_contract(
            m,
            extract_auth_fn=extract_resolution_authority_signature,
            extract_tz_fn=extract_timezone_signature,
            extract_exc_fn=extract_exception_clause_signature,
            ny_tz=ny_tz,
            parse_daily_bracket_fn=parse_daily_bracket_fn,
        )
        if pg is not None and pg.win_end_ts > now_f - 3600.0:
            parsed.append(pg)

    by_comm: Dict[str, List[GasR0ParsedContract]] = {}
    for pg in parsed:
        by_comm.setdefault(pg.commodity, []).append(pg)

    out: List[Any] = []
    seen_pairs: set[Tuple[str, str]] = set()

    def _emit_gas(a_g: GasR0ParsedContract, b_g: GasR0ParsedContract, rel_t: str, tag_id: str, fam: str, tk_a: str, tk_b: str, lb_a: str, lb_b: str, summ: str, ca_g: str, cb_g: str, va_g: Tuple[float, float], vb_g: Tuple[float, float], rsn: List[str]) -> bool:
        ma_g, mb_g = a_g.market, b_g.market
        sts = list(StateSpaceBuilder.two_market_logical_states(ma_g.yes_token_id, ma_g.no_token_id, mb_g.yes_token_id, mb_g.no_token_id, relation=rel_t if not rsn else "UNCONSTRAINED", cancel_rule_a=ca_g, cancel_rule_b=cb_g))
        _add_indep_voids(sts, ma_g, mb_g, va_g, vb_g)
        opp = _finalize_detected_opportunity(
            ver, books, holdings, candidate_id=_make_candidate_id("F", tag_id, [ma_g.market_id, mb_g.market_id]),
            family=fam, sub_type="GAS_CROSS_HORIZON_R0", relationship_type=rel_t,
            edge_proof_status="VERIFIED_MATHEMATICAL" if not rsn else "RULE_MISMATCH_REJECTED",
            markets=[ma_g, mb_g],
            legs=[_build_leg_with_optional_inventory(tk_a, ma_g.market_id, lb_a, holdings), _build_leg_with_optional_inventory(tk_b, mb_g.market_id, lb_b, holdings)],
            states=sts, title_summary=summ, rule_verified=len(rsn) == 0,
            rule_compatibility_notes=[f"commodity={a_g.commodity}", f"auth={a_g.authority_sig}"],
            divergence_or_rejection_reasons=rsn,
        )
        if opp.proof.min_state_net_payoff_usd > 0.0 and len(opp.structure.legs) <= 2:
            out.append(opp)
            return len(out) >= max_candidates
        return False

    for comm, grp in by_comm.items():
        if len(grp) < 2:
            continue
        for i in range(len(grp)):
            for j in range(len(grp)):
                if i == j:
                    continue
                a, b = grp[i], grp[j]
                ma, mb = a.market, b.market
                if (
                    ma.market_id == mb.market_id
                    or a.authority_sig == "UNSPECIFIED_AUTHORITY"
                    or a.authority_sig != b.authority_sig
                    or a.tz_tag.startswith("CONFLICTING_TZ")
                    or a.tz_tag != b.tz_tag
                    or a.desc_clock_sig != b.desc_clock_sig
                    or a.exception_sig != b.exception_sig
                    or a.unit_sig != b.unit_sig
                    or a.non_boilerplate_desc_sig != b.non_boilerplate_desc_sig
                    or _fallback_resolution_mismatch_reason([ma, mb])
                ):
                    continue
                rb_a, rb_b = str(getattr(ma, "resolved_by", "") or "").strip(), str(getattr(mb, "resolved_by", "") or "").strip()
                if rb_a and rb_b and rb_a != rb_b:
                    continue
                if a.obs_mode != b.obs_mode or a.obs_mode == "AMBIGUOUS" or a.is_point_date != b.is_point_date or a.win_end_ts > b.win_end_ts + 60.0:
                    continue
                same_window = abs(a.win_end_ts - b.win_end_ts) <= 120.0 and ((a.win_start_ts is None and b.win_start_ts is None) or (a.win_start_ts is not None and b.win_start_ts is not None and abs(a.win_start_ts - b.win_start_ts) <= 120.0))
                if a.tz_tag == "UNSPECIFIED":
                    da_s = str(getattr(ma, "description", "") or "").strip()
                    db_s = str(getattr(mb, "description", "") or "").strip()
                    sa_s = str(getattr(ma, "resolution_source", "") or "").strip().lower()
                    sb_s = str(getattr(mb, "resolution_source", "") or "").strip().lower()
                    if not (da_s and db_s and sa_s and sa_s == sb_s):
                        continue
                    _unspec_ts_ok = True
                    for _ux, _um in ((a, ma), (b, mb)):
                        _et_u = getattr(_um, "end_ts", None)
                        try:
                            _et_f = float(_et_u)
                            if not math.isfinite(_et_f) or _et_f <= 0.0:
                                _unspec_ts_ok = False
                                break
                        except (TypeError, ValueError):
                            _unspec_ts_ok = False
                            break
                        _diff_u = _et_f - float(_ux.win_end_ts)
                        if _diff_u < -120.0:
                            _unspec_ts_ok = False
                            break
                        if _diff_u > 120.0:
                            _dt_u = _gas_datetime.fromtimestamp(_et_f, tz=ny_tz)
                            if _diff_u < 82680.0 or (_dt_u.hour, _dt_u.minute) != (23, 59):
                                _unspec_ts_ok = False
                                break
                    if not _unspec_ts_ok:
                        continue
                    if same_window and abs(float(ma.end_ts) - float(mb.end_ts)) > 120.0:
                        if da_s != db_s:
                            continue
                        _hi_m = ma if float(ma.end_ts) > float(mb.end_ts) else mb
                        if not re.search(r"\b(?:through|thru|until|til|till|up\s+to)\b|(?<!\w)'til\b", str(getattr(_hi_m, "question", "") or ""), re.I):
                            continue
                is_t = a.obs_mode.startswith("TOUCH_ANYTIME")
                if not same_window and (not is_t or a.is_point_date or b.is_point_date):
                    continue
                if is_t and (a.win_start_ts is None or b.win_start_ts is None or b.win_start_ts > a.win_start_ts + 60.0):
                    continue

                implies_ok = (
                    (a.kind == "UP" and b.kind == "UP" and (a.lo > b.lo + 1e-9 or (abs(a.lo - b.lo) <= 1e-9 and ((not same_window and not (a.comp == "GTE" and b.comp == "GT")) or (a.comp == "GT" and b.comp == "GTE")))))
                    or (a.kind == "DOWN" and b.kind == "DOWN" and (a.lo < b.lo - 1e-9 or (abs(a.lo - b.lo) <= 1e-9 and ((not same_window and not (a.comp == "LTE" and b.comp == "LT")) or (a.comp == "LT" and b.comp == "LTE")))))
                    or (a.kind == "RANGE" and b.kind == "UP" and (a.lo > b.lo + 1e-9 or (abs(a.lo - b.lo) <= 1e-9 and (not a.lo_inc or b.comp == "GTE"))))
                    or (a.kind == "RANGE" and b.kind == "DOWN" and a.hi is not None and (a.hi < b.lo - 1e-9 or (abs(a.hi - b.lo) <= 1e-9 and (not a.hi_inc or b.comp == "LTE"))))
                )
                na, yb, nb = ma.no_token_id, mb.yes_token_id, mb.no_token_id
                if implies_ok:
                    v_inf = _void_pair_info(ma, mb)
                    if v_inf is None:
                        continue
                    ca, cb, va_void, vb_void = v_inf
                    pk = (na, yb)
                    if pk not in seen_pairs and na in books and yb in books:
                        seen_pairs.add(pk)
                        rsns = ["ASYMMETRIC_VOID_SETTLEMENT_5050_VS_NEGRISK_NO"] if (ca == "50_50" and cb == "NEGRISK_NO") else []
                        if _emit_gas(a, b, "A_IMPLIES_B", "GAS_CROSS_HORIZON_R0", "FAMILY_E_TEMPORAL_DEADLINE" if not same_window else "FAMILY_F_PRICE_STRIKE_LADDER", na, yb, f"NO[{comm} {a.comp} {a.lo:g}]", f"YES[{comm} {b.comp} {b.lo:g}]", f"[GAS_R0:{comm}] NO({a.comp} {a.lo:g}) + YES({b.comp} {b.lo:g})", ca, cb, va_void, vb_void, rsns):
                            return out

                if same_window and not is_t and a.kind == "RANGE" and b.kind == "RANGE" and a.hi is not None and b.hi is not None and not (ma.event_id == mb.event_id and ma.neg_risk and mb.neg_risk):
                    if a.hi < b.lo - 1e-9 or (abs(a.hi - b.lo) <= 1e-9 and (not a.hi_inc or not b.lo_inc)):
                        pk_me = tuple(sorted((na, nb)))
                        if pk_me not in seen_pairs and na in books and nb in books:
                            v_me = _void_pair_info(ma, mb)
                            if v_me is None:
                                continue
                            ca_me, cb_me, va_void, vb_void = v_me
                            if va_void[1] + vb_void[1] < 1.0 - 1e-9:
                                continue
                            seen_pairs.add(pk_me)
                            if _emit_gas(a, b, "MUTUAL_EXCLUSION", "GAS_CROSS_HORIZON_R0_ME", "FAMILY_F_PRICE_STRIKE_LADDER", na, nb, f"NO[{comm} {a.lo:g}-{a.hi:g}]", f"NO[{comm} {b.lo:g}-{b.hi:g}]", f"[GAS_R0_ME:{comm}] NO({a.lo:g}-{a.hi:g}) + NO({b.lo:g}-{b.hi:g})", ca_me, cb_me, va_void, vb_void, []):
                                return out
    return out


def gas_r0_scan_from_gamma_events(
    events: Sequence[Dict[str, Any]],
    raw_books: Mapping[str, Mapping[str, Any]],
    *,
    nav_usd: float = 263.94,
    now_ts: Optional[float] = None,
    ny_tz: Any = _GAS_NY_TZ_DEFAULT,
    parse_daily_bracket_fn: Any = None,
) -> List[Dict[str, Any]]:
    if not events or not raw_books:
        return []
    try:
        from src.polymarket_research.detectors_logical_and_specialized import (
            build_instrument_order_books,
            normalize_universe_to_canonical_markets,
        )
        from src.polymarket_research.universal_arb_verifier import VerificationConfig
    except ImportError:
        return []

    now_f = float(_gas_time.time() if now_ts is None else now_ts)
    safe_events = [
        ev for ev in events
        if not (
            isinstance(ev, dict)
            and (
                ("void" in str(ev.get("description") or "").lower() and "refund" in str(ev.get("description") or "").lower())
                or bool(re.search(
                    r"\b(?:void(?:ed|ing)?|cancel(?:l?ed|ing|lation)?)\b[^\n.!?]{0,200}\brefund(?:ed|s|ing)?\b|\brefund(?:ed|s|ing)?\b[^\n.!?]{0,200}\b(?:void(?:ed|ing)?|cancel(?:l?ed|ing|lation)?)\b",
                    str(ev.get("description") or "").lower(),
                ))
            )
        )
    ]
    if not safe_events:
        return []
    canon = normalize_universe_to_canonical_markets(safe_events)
    if len(canon) < 2:
        return []
    t_books = build_instrument_order_books(canon, raw_books, default_fetch_ts=now_f)
    ver = UniversalArbVerifier(VerificationConfig(max_budget_usd=35.0, reconciled_nav_usd=max(50.0, float(nav_usd)), now_ts=now_f))
    opps = gas_r0_detect_cross_horizon_and_ladder(canon, t_books, verifier=ver, now_ts=now_f, ny_tz=ny_tz, parse_daily_bracket_fn=parse_daily_bracket_fn)
    by_mid = {m.market_id: m for m in canon}
    out: List[Dict[str, Any]] = []
    for o in opps:
        if o.proof.opportunity_class not in (OpportunityClass.CLASS_A, OpportunityClass.CLASS_B):
            continue
        if o.proof.min_state_net_payoff_usd <= 0.0 or len(o.structure.legs) != 2:
            continue
        lg_a, lg_b = o.structure.legs[0], o.structure.legs[1]
        ma, mb = by_mid.get(lg_a.market_id), by_mid.get(lg_b.market_id)
        if ma is None or mb is None:
            continue
        _glg = lambda lg, mk: {
            "token_id": lg.instrument_id,
            "opp_token_id": mk.yes_token_id if lg.instrument_id == mk.no_token_id else mk.no_token_id,
            "condition_id": mk.condition_id,
            "side": "NO" if lg.instrument_id == mk.no_token_id else "YES",
            "label": lg.label,
            "market_id": mk.market_id,
            "fee_rate": float(mk.fee_rate_bps) / 10_000.0,
            "fee_exponent": float(mk.fee_exponent),
            "neg_risk": bool(mk.neg_risk),
        }
        out.append({
            "sleeve": "GAS_CROSS_HORIZON_AND_LADDER_R0",
            "dedupe_key": f"GASR0_{ma.market_id}_{mb.market_id}_{lg_a.instrument_id[-6:]}_{lg_b.instrument_id[-6:]}",
            "title": o.title_summary,
            "close_ts": max(float(ma.end_ts or (now_f + 86400.0)), float(mb.end_ts or (now_f + 86400.0))),
            "min_state_net_payoff_usd": float(o.proof.min_state_net_payoff_usd),
            "leg_a": _glg(lg_a, ma),
            "leg_b": _glg(lg_b, mb),
        })
    return out
