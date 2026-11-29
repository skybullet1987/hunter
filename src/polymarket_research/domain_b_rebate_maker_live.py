"""
DOMINUS v13.0 — Production Domain B Maker-Rebate Orchestrator (`24_B3_NO_TAKER_DUMP_POLITICS` / `18_B1` / `19_B2`)
(`src/polymarket_research/domain_b_rebate_maker_live.py`).

Strictly opt-in behind `riskless_boxes.enable_domain_b_rebate_maker_live` (default `False` until a Domain B
shadow track officially clears its 48h auto-graduation gate!).

Design invariants:
  1. Zero-borrow `1.0x` leverage native Polymarket quoting:
     - `SHIELDED_TWO_SIDED_L1` (`24_B3` / `18_B1`): Posts two-sided `POST_ONLY` `BUY YES @ best_bid(YES)` +
       `BUY NO @ best_bid(NO)` (`bY + bN <= 0.995`, behind `>= 250sh` 3c cushion, `0` Relayer calls, `0` shorting).
     - `ONE_SIDED_OBI` (`19_B2`): Posts single `POST_ONLY` `BUY YES` or `BUY NO` on the thick-cushion side (`|OBI| >= 0.35`).
  2. Strict fee-category hygiene:
     - Allows ONLY configured `domain_b_rebate_maker_allowed_fee_types` (default `politics_elections_fees` and
       pre-game `>= 2h` `sports_fees_v3`). Hard-blocks `politics_fees`, `finance_prices_fees`, `tech_fees`,
       `economics_fees`, `disputed`, and `D-001` frozen markets.
  3. Dual Passive Exit + `$0`-Fee Opposing-Leg MERGE (`24_B3` `2h` patient exit):
     - On 1-leg fill (`filled_tok` @ `fill_px` for `q` shares), immediately cancels the unfilled entry quote and
       posts BOTH:
         a) Direct `POST_ONLY` `SELL filled_tok @ fill_px + tick` via `post_maker_exit_order` + `reserve_inventory`
            (`+1c` spread + maker rebate #2), AND
         b) Opposing `POST_ONLY` `BUY opp_tok @ 1.00 - fill_px - tick` (`+1c` spread + maker rebate #2 + gasless
            `$0`-fee `merge_complete_set_positions` returning `$1.00/sh`).
     - At `min(30m, 0.5 * timeout)` (`30m` for `24_B3`), steps passive exits to breakeven (`fill_px` / `1.00 - fill_px`, `2x` rebates).
     - Hard `-3c` adverse stop (`domain_b_rebate_maker_rt_stop_usd`), sports `< 90m` pre-game cutoff, or `2h`
       (`7200s`) timeout triggers immediate `execute_unwind_order` flatten.
  4. Full `PAAAccountant` & Restart Parity (`PCL-034.1`):
     - Mirrors resting quotes to `harvester.pending_entry_intents` (`DOMB_Q_*`) and open inventory to
       `harvester.active_positions[slot_id]` (`box_type="DOMAIN_B_REBATE_MAKER"`).
     - Hydrates both maps from persisted harvester state on startup so restarts NEVER orphan ERC-1155 inventory.
     - Syncs `live_bankroll` (`_v8_sync_harvester_collateral`) and persists state (`_v8_save_harvester_state_safe`)
       on every fill/exit/merge; verifies `merge_complete_set_positions` success with 60s retry backoff on transient
       Relayer errors instead of popping unmerged tokens.
  5. Hard `D-014` Circuit-Breaker Isolation:
     - Shares the unified UTC daily loss circuit breaker (`$7.50` net / `$12.00` gross / `3` losses) with `R1` + `LP_2A`;
       never touches pure-`R0` sleeves or ruin floor.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import logging
import math
import threading
import time
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple
import urllib.request

logger = logging.getLogger("DomainBRebateMakerLive")

GAMMA_MARKETS_URL = "https://gamma-api.polymarket.com/markets"
CLOB_BOOKS_URL = "https://clob.polymarket.com/books"
HTTP_HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) DominusDomainB/13.0",
    "Accept": "application/json",
}

HARD_BLOCKED_FEE_TYPES = frozenset({
    "politics_fees",
    "finance_prices_fees",
    "tech_fees",
    "economics_fees",
    "crypto_fees",
    "zero_fees",
})
HARD_BLOCKED_QUESTION_PATS = (
    "section 232",
    "tariff",
    "military action",
    "airstrike",
    "missile strike",
    "invade ",
    "ornn",
    "cpi ",
    "fomc",
    "nonfarm",
)


def _sf(val: Any, default: float = 0.0) -> float:
    if val is None or isinstance(val, bool):
        return float(default)
    try:
        f = float(val)
        return f if math.isfinite(f) else float(default)
    except (TypeError, ValueError):
        return float(default)


def _parse_iso_ts(val: Any) -> Optional[float]:
    if val is None or isinstance(val, bool):
        return None
    if isinstance(val, (int, float)):
        return float(val) if math.isfinite(float(val)) else None
    s = str(val).strip()
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except Exception:
        return None


def compute_exact_rebate_usd(
    shares: float,
    price: float,
    fee_rate: float,
    fee_exponent: float,
    rebate_rate: float,
) -> float:
    p = max(0.001, min(0.999, float(price)))
    q = max(0.0, float(shares))
    fr = max(0.0, float(fee_rate))
    fe = max(0.5, float(fee_exponent))
    rr = max(0.0, float(rebate_rate))
    if q <= 0.0 or fr <= 0.0 or rr <= 0.0:
        return 0.0
    return round(q * fr * ((p * (1.0 - p)) ** fe) * rr, 6)


def compute_book_obi_3c(bk: Any) -> Tuple[float, float, float]:
    """Returns `(obi, bid_3c_shares, ask_3c_shares)` across top 3c of normalized L2 book."""
    if bk is None or getattr(bk, "best_bid", None) is None or getattr(bk, "best_ask", None) is None:
        return 0.0, 0.0, 0.0
    bb = float(bk.best_bid)
    ba = float(bk.best_ask)
    b3 = sum(
        float(lvl[1] if isinstance(lvl, (tuple, list)) else lvl.size)
        for lvl in (bk.bids or ())
        if float(lvl[0] if isinstance(lvl, (tuple, list)) else lvl.price) >= bb - 0.0301
    )
    a3 = sum(
        float(lvl[1] if isinstance(lvl, (tuple, list)) else lvl.size)
        for lvl in (bk.asks or ())
        if float(lvl[0] if isinstance(lvl, (tuple, list)) else lvl.price) <= ba + 0.0301
    )
    tot = b3 + a3
    if tot <= 1e-9:
        return 0.0, 0.0, 0.0
    return round((b3 - a3) / tot, 6), round(b3, 4), round(a3, 4)


def filter_domain_b_candidates(
    raw_candidates: Sequence[Mapping[str, Any]],
    *,
    allowed_fee_types: Sequence[str],
    now_ts: float,
    min_pregame_sec: float = 7200.0,
    min_vol24_usd: float = 10_000.0,
    min_liq_usd: float = 2_500.0,
    min_cushion_3c_shares: float = 250.0,
    max_spread: float = 0.0205,
    mode: str = "SHIELDED_TWO_SIDED_L1",
) -> List[Dict[str, Any]]:
    """
    Strictly filters Domain B maker-rebate candidates matching shadow `24_B3` / `18_B1` / `19_B2` rules.
    """
    from src.polymarket_research.v8_profit_maximization_engines import (
        check_v8_market_safety_guard,
        normalize_l2_book,
    )

    allowed_set = {str(x).strip().lower() for x in allowed_fee_types if str(x).strip()}
    allowed_set.difference_update(HARD_BLOCKED_FEE_TYPES)
    if not allowed_set:
        return []
    mode_u = str(mode or "SHIELDED_TWO_SIDED_L1").strip().upper()
    out: List[Dict[str, Any]] = []

    for c in raw_candidates:
        if not isinstance(c, Mapping):
            continue
        mid = str(c.get("market_id") or "").strip()
        cid = str(c.get("condition_id") or "").strip()
        y_tok = str(c.get("yes_token") or c.get("yes_token_id") or "").strip()
        n_tok = str(c.get("no_token") or c.get("no_token_id") or "").strip()
        if not mid or not cid or not y_tok or not n_tok or y_tok == n_tok:
            continue
        uma_st = str(c.get("uma_status") or c.get("umaResolutionStatus") or "").strip()
        ok_s, _ = check_v8_market_safety_guard(market_ids=(mid,), uma_statuses=(uma_st,))
        if not ok_s:
            continue
        ft = str(c.get("fee_type") or "").strip().lower()
        if ft not in allowed_set or ft in HARD_BLOCKED_FEE_TYPES:
            continue
        fr = _sf(c.get("fee_rate"), 0.0)
        fe = _sf(c.get("fee_exponent"), 1.0)
        rr = _sf(c.get("rebate_rate"), 0.0)
        if fr <= 0.0 or rr <= 0.0:
            continue
        q_txt = str(c.get("question") or "").strip()
        q_low = q_txt.lower()
        if any(pat in q_low for pat in HARD_BLOCKED_QUESTION_PATS):
            continue
        if ft != "sports_fees_v3":
            try:
                from src.polymarket_research.v8_profit_maximization_engines import is_domain_a_jump_market

                if is_domain_a_jump_market(q_txt, str(c.get("slug") or "")):
                    continue
            except Exception:
                pass
        vol24 = _sf(c.get("volume_24hr"), 0.0)
        liq = _sf(c.get("liquidity_usd"), 0.0)
        if vol24 < min_vol24_usd or liq < min_liq_usd:
            continue
        end_ts = _parse_iso_ts(c.get("end_ts"))
        if end_ts is not None and (end_ts - now_ts) < 24.0 * 3600.0:
            continue
        gs_ts = _parse_iso_ts(c.get("game_start_ts"))
        if ft == "sports_fees_v3":
            if gs_ts is None or (gs_ts - now_ts) < float(min_pregame_sec):
                continue

        yb_raw = c.get("yes_book")
        nb_raw = c.get("no_book")
        yb = yb_raw if hasattr(yb_raw, "best_bid") else (normalize_l2_book(yb_raw, token_id=y_tok) if isinstance(yb_raw, Mapping) else None)
        nb = nb_raw if hasattr(nb_raw, "best_bid") else (normalize_l2_book(nb_raw, token_id=n_tok) if isinstance(nb_raw, Mapping) else None)
        if yb is None or nb is None:
            continue
        if yb.best_bid is None or yb.best_ask is None or nb.best_bid is None or nb.best_ask is None:
            continue
        if yb.best_bid >= yb.best_ask - 1e-9 or nb.best_bid >= nb.best_ask - 1e-9:
            continue
        sp = float(yb.best_ask - yb.best_bid)
        if sp > max_spread + 1e-9:
            continue
        ymid = float(yb.midpoint or (0.5 * (yb.best_bid + yb.best_ask)))
        if not (0.15 <= ymid <= 0.85):
            continue
        if (float(yb.best_bid) + float(nb.best_bid)) > 0.995 + 1e-9:
            continue

        obi, b3, a3 = compute_book_obi_3c(yb)
        if mode_u == "ONE_SIDED_OBI":
            if abs(obi) < 0.35:
                continue
            q_side = "YES" if obi >= 0.35 else "NO"
            cush = b3 if q_side == "YES" else a3
            if cush < min_cushion_3c_shares:
                continue
        else:
            q_side = "BOTH"
            if min(b3, a3) < min_cushion_3c_shares:
                continue

        ev_reb = compute_exact_rebate_usd(20.0, ymid, fr, fe, rr)
        score = ev_reb * math.log1p(vol24) * (1.0 + abs(obi) if mode_u == "ONE_SIDED_OBI" else 1.0)
        out.append({
            "market_id": mid,
            "condition_id": cid,
            "event_id": str(c.get("event_id") or mid),
            "question": q_txt[:140],
            "yes_token": y_tok,
            "no_token": n_tok,
            "neg_risk": bool(c.get("neg_risk", False)),
            "fee_type": ft,
            "fee_rate": fr,
            "fee_exponent": fe,
            "rebate_rate": rr,
            "tick_size": max(0.001, _sf(c.get("tick_size"), float(yb.tick_size or 0.01))),
            "volume_24hr": vol24,
            "liquidity_usd": liq,
            "game_start_ts": gs_ts,
            "end_ts": end_ts,
            "yes_best_bid": round(float(yb.best_bid), 4),
            "no_best_bid": round(float(nb.best_bid), 4),
            "midpoint": round(ymid, 4),
            "obi": obi,
            "bid_cush_3c": b3,
            "ask_cush_3c": a3,
            "quote_side": q_side,
            "score": round(score, 6),
        })
    out.sort(key=lambda r: -float(r["score"]))
    return out


def fetch_domain_b_candidates_http(
    allowed_fee_types: Sequence[str],
    *,
    now_ts: Optional[float] = None,
    min_pregame_sec: float = 7200.0,
    mode: str = "SHIELDED_TWO_SIDED_L1",
) -> List[Dict[str, Any]]:
    """Background HTTP fetcher (runs strictly off the hot path in a daemon thread every 300s)."""
    now_f = float(time.time() if now_ts is None else now_ts)
    allowed_set = {str(x).strip().lower() for x in allowed_fee_types if str(x).strip()}
    allowed_set.difference_update(HARD_BLOCKED_FEE_TYPES)
    if not allowed_set:
        return []
    raw_metas: List[Dict[str, Any]] = []
    for offset in (0, 200, 400):
        url = (
            f"{GAMMA_MARKETS_URL}?active=true&closed=false&archived=false"
            f"&order=volume24hr&ascending=false&limit=200&offset={offset}"
        )
        req = urllib.request.Request(url, headers=HTTP_HEADERS)
        try:
            with urllib.request.urlopen(req, timeout=12.0) as resp:
                rows = json.loads(resp.read().decode("utf-8"))
        except Exception:
            break
        if not isinstance(rows, list) or not rows:
            break
        for m in rows:
            if not isinstance(m, Mapping) or not bool(m.get("feesEnabled")):
                continue
            ft = str(m.get("feeType") or "").strip().lower()
            if ft not in allowed_set:
                continue
            toks = m.get("clobTokenIds")
            if isinstance(toks, str):
                try:
                    toks = json.loads(toks)
                except Exception:
                    toks = []
            if not isinstance(toks, list) or len(toks) != 2:
                continue
            fs = m.get("feeSchedule") if isinstance(m.get("feeSchedule"), Mapping) else {}
            evs = m.get("events") if isinstance(m.get("events"), list) else []
            ev0 = evs[0] if (evs and isinstance(evs[0], Mapping)) else {}
            raw_metas.append({
                "market_id": str(m.get("id") or ""),
                "condition_id": str(m.get("conditionId") or "").strip().lower(),
                "event_id": str(ev0.get("id") or m.get("id") or ""),
                "question": str(m.get("question") or ""),
                "yes_token": str(toks[0]).strip(),
                "no_token": str(toks[1]).strip(),
                "neg_risk": bool(m.get("negRisk") or m.get("enableNegRisk")),
                "fee_type": ft,
                "fee_rate": _sf(fs.get("rate")),
                "fee_exponent": _sf(fs.get("exponent"), 1.0),
                "rebate_rate": _sf(fs.get("rebateRate")),
                "volume_24hr": _sf(m.get("volume24hr")),
                "liquidity_usd": _sf(m.get("liquidityNum") or m.get("liquidityClob")),
                "tick_size": _sf(m.get("orderPriceMinTickSize"), 0.01) or 0.01,
                "uma_status": str(m.get("umaResolutionStatus") or ""),
                "end_ts": _parse_iso_ts(m.get("endDate")),
                "game_start_ts": _parse_iso_ts(m.get("gameStartTime") or ev0.get("startTime")),
            })
    if not raw_metas:
        return []
    # Batch fetch L2 books for shortlisted markets (max 60 tokens = 30 markets)
    short = sorted(raw_metas, key=lambda r: -float(r["volume_24hr"]))[:30]
    toks_req = []
    for m in short:
        toks_req.extend([{"token_id": m["yes_token"]}, {"token_id": m["no_token"]}])
    books_by_tok: Dict[str, Mapping[str, Any]] = {}
    try:
        req_b = urllib.request.Request(
            CLOB_BOOKS_URL,
            data=json.dumps(toks_req).encode("utf-8"),
            headers={**HTTP_HEADERS, "Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req_b, timeout=12.0) as resp_b:
            bk_rows = json.loads(resp_b.read().decode("utf-8"))
        if isinstance(bk_rows, list):
            for row in bk_rows:
                if isinstance(row, Mapping) and row.get("asset_id"):
                    books_by_tok[str(row["asset_id"]).strip()] = row
    except Exception:
        return []
    for m in short:
        m["yes_book"] = books_by_tok.get(m["yes_token"])
        m["no_book"] = books_by_tok.get(m["no_token"])
    return filter_domain_b_candidates(
        short,
        allowed_fee_types=allowed_fee_types,
        now_ts=now_f,
        min_pregame_sec=min_pregame_sec,
        mode=mode,
    )


def _release_inv_safe(ex: Any, oid: str) -> None:
    if not oid:
        return
    rel_fn = getattr(ex, "release_inventory", None)
    if callable(rel_fn):
        try:
            rel_fn(reservation_id=oid)
        except Exception:
            pass


def _cancel_safe(ex: Any, oid: str, tok: str, *, side: str = "BUY") -> Tuple[bool, float]:
    """
    Phase 2 P0-13: Strictly fail-closed cancel delegated to `execution_control_plane.cancel_order_and_reconcile_unified`.
    NEVER calls non-existent `ex.get_order()` on live executor and NEVER defaults `is_canceled=True` on failure!
    Returns `(is_canceled, matched_shares)`.
    """
    if not oid:
        return True, 0.0
    from src.polymarket_research.execution_control_plane import cancel_order_and_reconcile_unified

    cres = cancel_order_and_reconcile_unified(ex, str(oid), str(tok or ""), side=side)
    return bool(cres.is_canceled), float(cres.matched_shares or 0.0)


def _post_passive_sell_safe(
    ex: Any,
    token_id: str,
    price: float,
    shares: float,
    *,
    neg_risk: bool = False,
) -> str:
    """
    Posts a `POST_ONLY` maker `SELL` exit via `ex.post_maker_exit_order` + guarded `ex.reserve_inventory`
    (never overwriting a partial-fill reservation already set inside `post_maker_exit_order`).
    """
    sh_f = round(max(0.0, float(shares)), 4)
    px_f = round(max(0.01, min(0.99, float(price))), 4)
    if sh_f < 5.0 - 1e-6:
        return ""
    exit_fn = getattr(ex, "post_maker_exit_order", None)
    if callable(exit_fn):
        try:
            ps = exit_fn(token_id, px_f, sh_f, side="SELL", neg_risk=neg_risk)
            oid = str(ps.get("orderID") or "").strip() if isinstance(ps, Mapping) and ps.get("success") else ""
            if oid:
                res_fn = getattr(ex, "reserve_inventory", None)
                res_map = getattr(ex, "reservation_records", None)
                if callable(res_fn) and not (isinstance(res_map, Mapping) and oid in res_map):
                    try:
                        res_fn(token_id, sh_f, reservation_id=oid)
                    except Exception:
                        pass
                return oid
        except Exception:
            return ""
        return ""
    # Minimal mock fallback (unit tests without `post_maker_exit_order`)
    try:
        ps2 = ex.post_maker_entry_order(
            token_id,
            px_f,
            round(sh_f * px_f + 0.0005, 4),
            side="SELL",
            neg_risk=neg_risk,
            sleeve_source="DOMAIN_B_REBATE_MAKER",
        )
        if isinstance(ps2, Mapping) and ps2.get("success") and ps2.get("orderID"):
            return str(ps2["orderID"]).strip()
    except Exception:
        pass
    return ""


def _post_passive_buy_safe(
    ex: Any,
    token_id: str,
    price: float,
    shares: float,
    *,
    neg_risk: bool = False,
) -> Tuple[str, float, float]:
    """
    Posts a `POST_ONLY` maker `BUY` with `+0.0005` IEEE-754 floor guard so exact `shares` are ordered.
    Returns `(order_id, actual_posted_price, actual_posted_shares)` capturing any silent `postOnly` reprice!
    """
    sh_f = round(max(0.0, float(shares)), 4)
    px_f = round(max(0.01, min(0.99, float(price))), 4)
    if sh_f < 5.0 - 1e-6:
        return "", px_f, 0.0
    try:
        po = ex.post_maker_entry_order(
            token_id,
            px_f,
            round(sh_f * px_f + 0.0005, 4),
            side="BUY",
            neg_risk=neg_risk,
            sleeve_source="DOMAIN_B_REBATE_MAKER",
        )
        if isinstance(po, Mapping) and po.get("success") and po.get("orderID"):
            oid_s = str(po["orderID"]).strip()
            act_px = _sf(po.get("posted_price", po.get("price")), px_f)
            if not (0.001 <= act_px <= 0.999):
                act_px = px_f
            act_sh = _sf(po.get("posted_shares", po.get("size")), sh_f)
            if act_sh <= 0.0:
                act_sh = sh_f
            return oid_s, round(act_px, 4), round(act_sh, 4)
    except Exception:
        pass
    return "", px_f, 0.0


def _execute_merge_checked(ex: Any, condition_id: str, shares: float, *, neg_risk: bool = False) -> bool:
    """Calls `ex.merge_complete_set_positions` after checking Relayer V2 deferral quota; verifies explicit success."""
    if callable(getattr(ex, "should_defer_relayer_v2_op", None)):
        try:
            defer_b, _, _ = ex.should_defer_relayer_v2_op(f"merge:{condition_id}")
            if defer_b:
                return False
        except Exception:
            pass
    merge_fn = getattr(ex, "merge_complete_set_positions", None)
    if not callable(merge_fn):
        return True
    try:
        res = merge_fn(str(condition_id), float(shares), neg_risk=bool(neg_risk))
        if isinstance(res, Mapping):
            if "success" in res:
                return bool(res.get("success"))
            if "merged" in res:
                return bool(res.get("merged"))
            return not bool(res.get("error"))
        return bool(res)
    except Exception as exc_m:
        logger.warning(f"[V13 DOMAIN B MERGE FAILED] cid={condition_id[:14]} sh={shares:.2f}: {exc_m}")
        return False


def _query_fill(ex: Any, oid: str, tok: str, limit_px: float, *, side: str = "BUY") -> Tuple[float, str]:
    if not oid:
        return 0.0, ""
    from src.polymarket_research.execution_control_plane import query_order_fill_state_unified

    m_sh, _, _, st = query_order_fill_state_unified(ex, str(oid), str(tok or ""), float(limit_px), side=side)
    return float(m_sh or 0.0), str(st or "").upper()


def _hydrate_domain_b_state(
    harvester: Any,
    quotes: Dict[str, Dict[str, Any]],
    inv_map: Dict[str, Dict[str, Any]],
) -> None:
    """Reconstructs `inv_map` & `quotes` from persisted `active_positions` / `pending_entry_intents` after restart."""
    act_pos = getattr(harvester, "active_positions", None)
    if not inv_map and isinstance(act_pos, dict):
        for tid, pos in act_pos.items():
            if not isinstance(pos, Mapping):
                continue
            if str(pos.get("box_type") or "").upper() != "DOMAIN_B_REBATE_MAKER":
                continue
            mid = str(pos.get("market_id") or "").strip()
            f_tok = str(pos.get("token_id") or "").strip()
            o_tok = str(pos.get("opp_token_id") or "").strip()
            if not mid or not f_tok:
                continue
            sh_h = _sf(pos.get("remaining_shares", pos.get("entry_shares")), 0.0)
            px_h = _sf(pos.get("entry_price"), 0.5)
            inv_map[mid] = {
                "slot_id": str(pos.get("trade_id") or tid),
                "market_id": mid,
                "condition_id": str(pos.get("condition_id") or ""),
                "question": str(pos.get("question") or ""),
                "fee_type": str(pos.get("fee_type") or ""),
                "fee_rate": _sf(pos.get("fee_rate")),
                "fee_exponent": _sf(pos.get("fee_exponent"), 1.0),
                "rebate_rate": _sf(pos.get("rebate_rate")),
                "neg_risk": bool(pos.get("neg_risk", False)),
                "tick_size": max(0.001, _sf(pos.get("tick_size"), 0.01)),
                "game_start_ts": pos.get("game_start_ts"),
                "filled_side": str(pos.get("outcome") or "YES"),
                "filled_token": f_tok,
                "opp_token": o_tok,
                "shares": round(sh_h, 4),
                "fill_px": round(px_h, 4),
                "collateral_usd": round(_sf(pos.get("remaining_cost_basis"), sh_h * px_h), 4),
                "entry_rebate_usd": _sf(pos.get("entry_rebate_usd")),
                "sell_oid": str(pos.get("exit_order_id") or ""),
                "sell_px": _sf(pos.get("sell_px", pos.get("target_exit_price")), px_h),
                "opp_oid": str(pos.get("opp_buy_order_id") or ""),
                "opp_px": _sf(pos.get("opp_px"), max(0.01, round(1.0 - px_h, 4))),
                "entry_ts": _sf(pos.get("entry_ts"), time.time()),
                "stepped_breakeven": bool(pos.get("stepped_breakeven", False)),
                "pending_merge_shares": _sf(pos.get("pending_merge_shares"), 0.0),
                "pending_merge_opp_px": _sf(pos.get("pending_merge_opp_px"), 0.0),
                "pending_merge_retry_after_ts": _sf(pos.get("pending_merge_retry_after_ts"), 0.0),
            }
            logger.info(f"[V13 DOMAIN B HYDRATE] Restored open inventory {tid} mkt={mid} sh={sh_h:.2f}@{px_h:.4f}")

    pend = getattr(harvester, "pending_entry_intents", None)
    if not quotes and isinstance(pend, dict):
        grouped: Dict[str, Dict[str, Any]] = {}
        for iid, it in pend.items():
            if not isinstance(it, Mapping):
                continue
            if str(it.get("box_type") or "").upper() != "DOMAIN_B_REBATE_MAKER":
                continue
            if not str(iid).startswith("DOMB_Q_"):
                continue
            mid = str(it.get("market_id") or "").strip()
            if not mid or mid in inv_map:
                continue
            side_l = str(it.get("leg_side") or "").upper()
            meta = it.get("_domain_b_quote_meta") if isinstance(it.get("_domain_b_quote_meta"), Mapping) else {}
            rec = grouped.setdefault(mid, {
                "market_id": mid,
                "condition_id": str(it.get("condition_id") or meta.get("condition_id") or ""),
                "question": str(meta.get("question") or it.get("question") or ""),
                "yes_token": str(meta.get("yes_token") or ""),
                "no_token": str(meta.get("no_token") or ""),
                "neg_risk": bool(meta.get("neg_risk", it.get("neg_risk", False))),
                "fee_type": str(meta.get("fee_type") or ""),
                "fee_rate": _sf(meta.get("fee_rate")),
                "fee_exponent": _sf(meta.get("fee_exponent"), 1.0),
                "rebate_rate": _sf(meta.get("rebate_rate")),
                "tick_size": max(0.001, _sf(meta.get("tick_size"), 0.01)),
                "game_start_ts": meta.get("game_start_ts"),
                "yes_oid": "",
                "no_oid": "",
                "bid_yes_px": _sf(meta.get("bid_yes_px")),
                "bid_no_px": _sf(meta.get("bid_no_px")),
                "shares": _sf(it.get("shares"), _sf(meta.get("shares"))),
                "notional_usd": 0.0,
                "entry_bid_cush": _sf(meta.get("entry_bid_cush")),
                "entry_ask_cush": _sf(meta.get("entry_ask_cush")),
                "quoted_mid": _sf(meta.get("quoted_mid"), 0.5),
                "quoted_ts": _sf(it.get("submitted_at_ts"), time.time()),
            })
            if side_l == "YES":
                rec["yes_oid"] = str(it.get("order_id") or "")
                rec["yes_token"] = rec["yes_token"] or str(it.get("token_id") or "")
                rec["bid_yes_px"] = _sf(it.get("price"), rec["bid_yes_px"])
            elif side_l == "NO":
                rec["no_oid"] = str(it.get("order_id") or "")
                rec["no_token"] = rec["no_token"] or str(it.get("token_id") or "")
                rec["bid_no_px"] = _sf(it.get("price"), rec["bid_no_px"])
            rec["notional_usd"] = round(rec["notional_usd"] + _sf(it.get("notional_usd")), 4)
        for mid, rec in grouped.items():
            if (rec["yes_oid"] or rec["no_oid"]) and rec["yes_token"] and rec["no_token"]:
                quotes[mid] = rec
                logger.info(f"[V13 DOMAIN B HYDRATE] Restored resting quote mkt={mid} sh={rec['shares']:.1f}")


def _sync_domain_b_state_mirrors(
    harvester: Any,
    quotes: Mapping[str, Mapping[str, Any]],
    inv_map: Mapping[str, Mapping[str, Any]],
    now_f: float,
) -> None:
    """
    Mirrors live Domain B quotes into `harvester.pending_entry_intents` (`DOMB_Q_*`) and open inventory
    into `harvester.active_positions[slot_id]` (`box_type="DOMAIN_B_REBATE_MAKER"`) for exact
    `PAAAccountant` cash + ERC-1155 reconciliation and zero-orphan restarts.
    """
    pend = harvester.__dict__.setdefault("pending_entry_intents", {})
    if isinstance(pend, dict):
        wanted_q_keys: set[str] = set()
        for mid, qr in quotes.items():
            sh_q = _sf(qr.get("shares"))
            q_meta = {
                "condition_id": str(qr.get("condition_id") or ""),
                "question": str(qr.get("question") or ""),
                "yes_token": str(qr.get("yes_token") or ""),
                "no_token": str(qr.get("no_token") or ""),
                "neg_risk": bool(qr.get("neg_risk", False)),
                "fee_type": str(qr.get("fee_type") or ""),
                "fee_rate": _sf(qr.get("fee_rate")),
                "fee_exponent": _sf(qr.get("fee_exponent"), 1.0),
                "rebate_rate": _sf(qr.get("rebate_rate")),
                "tick_size": _sf(qr.get("tick_size"), 0.01),
                "game_start_ts": qr.get("game_start_ts"),
                "bid_yes_px": _sf(qr.get("bid_yes_px")),
                "bid_no_px": _sf(qr.get("bid_no_px")),
                "shares": sh_q,
                "entry_bid_cush": _sf(qr.get("entry_bid_cush")),
                "entry_ask_cush": _sf(qr.get("entry_ask_cush")),
                "quoted_mid": _sf(qr.get("quoted_mid"), 0.5),
            }
            for leg_side, oid_k, tok_k, px_k in (
                ("YES", "yes_oid", "yes_token", "bid_yes_px"),
                ("NO", "no_oid", "no_token", "bid_no_px"),
            ):
                oid_v = str(qr.get(oid_k) or "").strip()
                if not oid_v:
                    continue
                ikey = f"DOMB_Q_{mid}_{leg_side}"
                wanted_q_keys.add(ikey)
                px_v = _sf(qr.get(px_k))
                pend[ikey] = {
                    "trade_id": ikey,
                    "box_type": "DOMAIN_B_REBATE_MAKER",
                    "strategy_family": "DOMAIN_B_REBATE_MAKER",
                    "sleeve": "DOMAIN_B_REBATE_MAKER",
                    "sleeve_source": "DOMAIN_B_REBATE_MAKER",
                    "live_maker_anchor_inflight": True,
                    "side": "BUY",
                    "market_id": str(mid),
                    "condition_id": str(qr.get("condition_id") or ""),
                    "question": str(qr.get("question") or ""),
                    "leg_side": leg_side,
                    "token_id": str(qr.get(tok_k) or ""),
                    "order_id": oid_v,
                    "entry_order_id": oid_v,
                    "price": px_v,
                    "anchor_bid_px": px_v,
                    "shares": sh_q,
                    "notional_usd": round(sh_q * px_v, 4),
                    "matched_notional_usd": 0.0,
                    "neg_risk": bool(qr.get("neg_risk", False)),
                    "heartbeat_ts": now_f,
                    "submitted_at_ts": _sf(qr.get("quoted_ts"), now_f),
                    "_domain_b_quote_meta": q_meta,
                }
        for stale_k in [
            k for k, v in list(pend.items())
            if isinstance(v, Mapping)
            and str(v.get("box_type") or "").upper() == "DOMAIN_B_REBATE_MAKER"
            and k not in wanted_q_keys
        ]:
            pend.pop(stale_k, None)

    act_pos = getattr(harvester, "active_positions", None)
    if isinstance(act_pos, dict):
        wanted_p_keys: set[str] = set()
        for mid, inv in inv_map.items():
            sid = str(inv.get("slot_id") or f"DOMB_{mid}")
            wanted_p_keys.add(sid)
            sh_i = _sf(inv.get("shares"))
            px_i = _sf(inv.get("fill_px"))
            collat_i = round(_sf(inv.get("collateral_usd"), sh_i * px_i), 4)
            pend_merge_sh = _sf(inv.get("pending_merge_shares"), 0.0)
            filled_side_s = str(inv.get("filled_side") or "YES").upper()
            f_tok_s = str(inv.get("filled_token") or "")
            o_tok_s = str(inv.get("opp_token") or "")
            age_inv = max(0.0, now_f - _sf(inv.get("entry_ts"), now_f))
            is_dry_h = bool(getattr(harvester, "dry_run", False))
            if pend_merge_sh > 0.0:
                pos_st_s = "AWAITING_ONCHAIN_SETTLEMENT"
            elif (not is_dry_h) and age_inv < 15.0 and not bool(inv.get("settled_confirmed", False)):
                pos_st_s = "MATCHED_PENDING_SETTLEMENT"
            else:
                pos_st_s = "POSITION_CONFIRMED"
            act_pos[sid] = {
                "trade_id": sid,
                "position_id": sid,
                "box_type": "DOMAIN_B_REBATE_MAKER",
                "strategy_family": "DOMAIN_B_REBATE_MAKER",
                "sleeve": "DOMAIN_B_REBATE_MAKER",
                "sleeve_source": "DOMAIN_B_REBATE_MAKER",
                "market_id": str(mid),
                "condition_id": str(inv.get("condition_id") or ""),
                "question": str(inv.get("question") or ""),
                "token_id": f_tok_s,
                "opp_token_id": o_tok_s,
                "yes_token_id": (f_tok_s if filled_side_s == "YES" else o_tok_s),
                "no_token_id": (o_tok_s if filled_side_s == "YES" else f_tok_s),
                "target_token": filled_side_s,
                "outcome": filled_side_s,
                "neg_risk": bool(inv.get("neg_risk", False)),
                "entry_price": px_i,
                "entry_shares": sh_i,
                "remaining_shares": sh_i,
                "entry_cost_usd": collat_i,
                "remaining_cost_basis": collat_i,
                "notional_usd": collat_i,
                "status": pos_st_s,
                "exit_order_id": str(inv.get("sell_oid") or ""),
                "opp_buy_order_id": str(inv.get("opp_oid") or ""),
                "target_exit_price": _sf(inv.get("sell_px"), px_i),
                "sell_px": _sf(inv.get("sell_px"), px_i),
                "opp_px": _sf(inv.get("opp_px")),
                "entry_ts": _sf(inv.get("entry_ts"), now_f),
                "fee_type": str(inv.get("fee_type") or ""),
                "fee_rate": _sf(inv.get("fee_rate")),
                "fee_exponent": _sf(inv.get("fee_exponent"), 1.0),
                "rebate_rate": _sf(inv.get("rebate_rate")),
                "tick_size": _sf(inv.get("tick_size"), 0.01),
                "game_start_ts": inv.get("game_start_ts"),
                "entry_rebate_usd": _sf(inv.get("entry_rebate_usd")),
                "stepped_breakeven": bool(inv.get("stepped_breakeven", False)),
                "pending_merge_shares": pend_merge_sh,
                "pending_merge_opp_px": _sf(inv.get("pending_merge_opp_px")),
                "pending_merge_retry_after_ts": _sf(inv.get("pending_merge_retry_after_ts")),
                "last_updated_ts": now_f,
            }
        for stale_p in [
            k for k, v in list(act_pos.items())
            if isinstance(v, Mapping)
            and str(v.get("box_type") or "").upper() == "DOMAIN_B_REBATE_MAKER"
            and k not in wanted_p_keys
        ]:
            act_pos.pop(stale_p, None)


def _record_domain_b_close(
    harvester: Any,
    *,
    inv: Mapping[str, Any],
    exit_kind: str,
    exit_reason: str,
    net_pnl_usd: float,
    now_f: float,
    realized_cash_pnl_usd: Optional[float] = None,
    est_rebate_usd: float = 0.0,
) -> Dict[str, Any]:
    cash_pnl = round(float(net_pnl_usd if realized_cash_pnl_usd is None else realized_cash_pnl_usd), 6)
    rec = {
        "trade_id": str(inv.get("slot_id") or f"DOMB_{inv.get('market_id')}_{int(now_f)}"),
        "sleeve": "DOMAIN_B_REBATE_MAKER",
        "sleeve_source": "DOMAIN_B_REBATE_MAKER",
        "market_id": str(inv.get("market_id") or ""),
        "condition_id": str(inv.get("condition_id") or ""),
        "question": str(inv.get("question") or ""),
        "fee_type": str(inv.get("fee_type") or ""),
        "entry_ts": _sf(inv.get("entry_ts"), now_f),
        "exit_ts": now_f,
        "settled_at_utc": datetime.fromtimestamp(now_f, tz=timezone.utc).isoformat(),
        "entry_price": _sf(inv.get("fill_px")),
        "entry_shares": _sf(inv.get("shares")),
        "notional_usd": round(_sf(inv.get("shares")) * _sf(inv.get("fill_px")), 4),
        "net_pnl_usd": round(float(net_pnl_usd), 6),
        "realized_cash_pnl_usd": cash_pnl,
        "est_rebate_usd": round(float(est_rebate_usd or 0.0), 6),
        "close_reason": f"DOMAIN_B_{exit_kind}:{exit_reason}",
        "exit_kind": exit_kind,
        "status": "SETTLED",
        "won": bool(net_pnl_usd > 0.0),
    }
    closed_list = getattr(harvester, "closed_positions", None)
    if isinstance(closed_list, list):
        closed_list.append(rec)
    logger.info(
        f"[V13 DOMAIN B CLOSED] mkt={rec['market_id']} kind={exit_kind} ({exit_reason}) "
        f"sh={rec['entry_shares']:.1f}@{rec['entry_price']:.4f} net=${rec['net_pnl_usd']:+.4f}"
    )
    return rec


def step_v13_domain_b_rebate_maker_orchestrator(
    harvester: Any,
    *,
    candidates: Optional[Sequence[Mapping[str, Any]]] = None,
    now_ts: Optional[float] = None,
) -> Dict[str, Any]:
    """
    Production Domain B Maker-Rebate Orchestrator (`24_B3_NO_TAKER_DUMP_POLITICS` / `18_B1` / `19_B2`).
    Zero-overhead no-op when `riskless_boxes.enable_domain_b_rebate_maker_live` is `False` and no open
    quotes/inventory remain.
    """
    from src.polymarket_research.riskless_protocol_v2_expansion import (
        _v8_fetch_live_book_with_age,
        _v8_save_harvester_state_safe,
        _v8_sync_harvester_collateral,
        get_v8_riskless_boxes_config,
    )
    from src.polymarket_research.stage_c_zero_loss_velocity import evaluate_r1_and_faml_daily_loss_breaker
    from src.polymarket_research.v8_profit_maximization_engines import normalize_l2_book

    now_f = float(time.time() if now_ts is None else now_ts)
    v8_cfg = get_v8_riskless_boxes_config(harvester)
    enabled = bool(v8_cfg.get("enable_domain_b_rebate_maker_live", False))
    quotes: Dict[str, Dict[str, Any]] = harvester.__dict__.setdefault("_domain_b_active_quotes", {})
    inv_map: Dict[str, Dict[str, Any]] = harvester.__dict__.setdefault("_domain_b_open_inventory", {})
    actions: List[Dict[str, Any]] = []

    # Hydrate any persisted Domain B quotes/inventory BEFORE checking dormant short-circuit
    _hydrate_domain_b_state(harvester, quotes, inv_map)

    if not enabled and not quotes and not inv_map:
        return {"enabled": False, "active_quotes": 0, "open_inventory": 0, "actions": []}

    ex = getattr(harvester, "executor", None)
    if ex is None:
        return {"enabled": enabled, "active_quotes": len(quotes), "open_inventory": len(inv_map), "actions": []}

    from src.polymarket_research.execution_control_plane import compute_nav_proportional_scaling_envelope
    _nav_db_f = max(
        _sf(getattr(harvester, "reconciled_nav_usd", None), 0.0),
        _sf(getattr(harvester, "_last_known_collateral", None), 0.0),
        _sf(getattr(harvester, "live_bankroll", None), 0.0),
    )
    _db_env = compute_nav_proportional_scaling_envelope(_nav_db_f, v8_cfg)
    budget_usd = max(5.0, min(400.0, float(_db_env["domain_b_cap_usd"])))
    max_slots = max(1, min(8, int(_db_env["domain_b_max_slots"])))
    mode_u = str(v8_cfg.get("domain_b_rebate_maker_mode") or "SHIELDED_TWO_SIDED_L1").strip().upper()
    allowed_fts = list(v8_cfg.get("domain_b_rebate_maker_allowed_fee_types") or ["politics_elections_fees", "sports_fees_v3"])
    min_pregame_sec = max(1800.0, _sf(v8_cfg.get("domain_b_rebate_maker_sports_min_pregame_sec"), 7200.0))
    rt_timeout_sec = max(300.0, _sf(v8_cfg.get("domain_b_rebate_maker_rt_timeout_sec"), 7200.0))
    rt_stop_usd = max(0.015, _sf(v8_cfg.get("domain_b_rebate_maker_rt_stop_usd"), 0.030))
    enable_merge_exit = bool(v8_cfg.get("domain_b_rebate_maker_enable_opposing_leg_merge_exit", True))
    max_ws_age = max(1.0, _sf(v8_cfg.get("maker_ws_book_max_age_sec"), 5.0))
    be_step_sec = min(1800.0, 0.5 * rt_timeout_sec)

    brk_veto = (
        evaluate_r1_and_faml_daily_loss_breaker(harvester, v8_cfg, sleeve="DOMAIN_B_REBATE_MAKER", now_ts=now_f)
        if bool(v8_cfg.get("enable_r1_daily_loss_breaker", False))
        else None
    )
    state_dirty = False

    def _get_norm_book(tok: str, ov: Optional[Mapping[str, Any]] = None) -> Tuple[Optional[Any], bool]:
        raw_b, age_b = _v8_fetch_live_book_with_age(harvester, tok, now_ts=now_f, override_book=ov, max_ws_age_sec=max_ws_age)
        stale = (not isinstance(raw_b, Mapping)) or (age_b is not None and age_b > max_ws_age)
        return (normalize_l2_book(raw_b, token_id=tok) if isinstance(raw_b, Mapping) else None), stale

    def _open_passive_inventory(
        q_rec: Mapping[str, Any],
        *,
        filled_side: str,
        filled_shares: float,
        fill_px: float,
    ) -> None:
        nonlocal state_dirty
        mid = str(q_rec["market_id"])
        y_tok = str(q_rec["yes_token"])
        n_tok = str(q_rec["no_token"])
        f_tok = y_tok if filled_side == "YES" else n_tok
        o_tok = n_tok if filled_side == "YES" else y_tok
        nr = bool(q_rec.get("neg_risk", False))
        tk = max(0.001, _sf(q_rec.get("tick_size"), 0.01))
        sell_px = round(min(0.99, fill_px + tk), 4)
        opp_px = round(max(0.01, 1.0 - sell_px), 4)
        # 1. Direct POST_ONLY SELL of filled inventory (+1 tick) via post_maker_exit_order + reserve_inventory
        sell_oid = _post_passive_sell_safe(ex, f_tok, sell_px, filled_shares, neg_risk=nr)
        # 2. Opposing-leg POST_ONLY BUY for $0-fee complete-set MERGE
        opp_oid = ""
        if enable_merge_exit and opp_px > 0.01:
            opp_oid, opp_px_act, _ = _post_passive_buy_safe(ex, o_tok, opp_px, filled_shares, neg_risk=nr)
            if opp_oid:
                opp_px = opp_px_act
        cost_usd = round(filled_shares * fill_px, 4)
        inv_map[mid] = {
            "slot_id": f"DOMB_{mid}_{int(now_f)}",
            "market_id": mid,
            "condition_id": str(q_rec["condition_id"]),
            "question": str(q_rec.get("question") or ""),
            "fee_type": str(q_rec.get("fee_type") or ""),
            "fee_rate": _sf(q_rec.get("fee_rate")),
            "fee_exponent": _sf(q_rec.get("fee_exponent"), 1.0),
            "rebate_rate": _sf(q_rec.get("rebate_rate")),
            "neg_risk": nr,
            "tick_size": tk,
            "game_start_ts": q_rec.get("game_start_ts"),
            "filled_side": filled_side,
            "filled_token": f_tok,
            "opp_token": o_tok,
            "shares": round(filled_shares, 4),
            "fill_px": round(fill_px, 4),
            "collateral_usd": cost_usd,
            "entry_rebate_usd": compute_exact_rebate_usd(
                filled_shares, fill_px, _sf(q_rec.get("fee_rate")), _sf(q_rec.get("fee_exponent"), 1.0), _sf(q_rec.get("rebate_rate"))
            ),
            "sell_oid": sell_oid,
            "sell_px": sell_px,
            "opp_oid": opp_oid,
            "opp_px": opp_px,
            "entry_ts": now_f,
            "sell_retry_after_ts": (now_f + 3.0) if not sell_oid else 0.0,
            "settled_confirmed": bool(sell_oid),
            "stepped_breakeven": False,
            "pending_merge_shares": 0.0,
            "pending_merge_opp_px": 0.0,
            "pending_merge_retry_after_ts": 0.0,
            "pending_excess_side": "",
            "pending_excess_shares": 0.0,
            "pending_excess_px": 0.0,
        }
        _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=-cost_usd)
        state_dirty = True
        actions.append({"market_id": mid, "action": "DOMAIN_B_INVENTORY_OPENED", "side": filled_side, "shares": filled_shares, "fill_px": fill_px})

    # ------------------------------------------------------------------
    # Phase 1: Supervise Open Round-Trip Inventory (Pending Merge Retry + Sell Retry + Dual Passive Exit + MERGE + Stop + Timeout)
    # ------------------------------------------------------------------
    for mid, inv in list(inv_map.items()):
        q_sh = _sf(inv.get("shares"), 0.0)
        fill_px = _sf(inv.get("fill_px"), 0.5)
        f_tok = str(inv["filled_token"])
        o_tok = str(inv["opp_token"])
        nr = bool(inv.get("neg_risk", False))
        tk_i = max(0.001, _sf(inv.get("tick_size"), 0.01))
        fr, fe, rr = _sf(inv.get("fee_rate")), _sf(inv.get("fee_exponent"), 1.0), _sf(inv.get("rebate_rate"))
        ent_reb = _sf(inv.get("entry_rebate_usd"))

        # 1.0 Retry any previously failed Relayer V2 merge before touching orders!
        pend_m_sh = _sf(inv.get("pending_merge_shares"), 0.0)
        if pend_m_sh >= 1.0:
            if now_f >= _sf(inv.get("pending_merge_retry_after_ts"), 0.0):
                if _execute_merge_checked(ex, str(inv["condition_id"]), pend_m_sh, neg_risk=nr):
                    opp_px_m = _sf(inv.get("pending_merge_opp_px"), max(0.01, 1.0 - fill_px))
                    ex_reb = compute_exact_rebate_usd(pend_m_sh, opp_px_m, fr, fe, rr)
                    cash_pnl_m = (1.0 - fill_px - opp_px_m) * pend_m_sh
                    pnl = cash_pnl_m + ent_reb + ex_reb
                    ex_rem_sh = _sf(inv.get("pending_excess_shares"), 0.0)
                    ex_rem_side = str(inv.get("pending_excess_side") or "").upper()
                    ex_rem_px = _sf(inv.get("pending_excess_px"), fill_px)
                    inv_map.pop(mid, None)
                    _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=round(pend_m_sh, 4))
                    _record_domain_b_close(
                        harvester, inv=inv, exit_kind="MAKER_MERGE_EXIT", exit_reason="PASSIVE_OPP_MERGE_RETRY_OK",
                        net_pnl_usd=pnl, realized_cash_pnl_usd=cash_pnl_m, est_rebate_usd=(ent_reb + ex_reb), now_f=now_f,
                    )
                    actions.append({"market_id": mid, "action": "MAKER_MERGE_EXIT", "pnl_usd": round(pnl, 4)})
                    # Preserve any asymmetric excess shares from dual-leg fill!
                    if ex_rem_sh >= 1.0 and ex_rem_side in {"YES", "NO"}:
                        _q_synth = {
                            **inv,
                            "yes_token": (f_tok if str(inv.get("filled_side") or "YES").upper() == "YES" else o_tok),
                            "no_token": (o_tok if str(inv.get("filled_side") or "YES").upper() == "YES" else f_tok),
                        }
                        _open_passive_inventory(_q_synth, filled_side=ex_rem_side, filled_shares=ex_rem_sh, fill_px=ex_rem_px)
                    state_dirty = True
                else:
                    inv["pending_merge_retry_after_ts"] = now_f + 60.0
                    state_dirty = True
            continue

        # 1.0b Retry missing passive SELL exit (e.g. initial post failed on 2-10s ERC-1155 settlement lag)
        bk_f, _ = _get_norm_book(f_tok, inv.get("_override_filled_book"))
        if not inv.get("sell_oid") and q_sh >= 5.0 - 1e-6 and now_f >= _sf(inv.get("sell_retry_after_ts"), 0.0):
            # Invalidate conditional balance cache so CLOB sees newly settled shares
            _inv_cb = getattr(ex, "invalidate_conditional_balance_cache", None)
            if callable(_inv_cb):
                try:
                    _inv_cb(f_tok)
                except Exception:
                    pass
            des_sell_px = _sf(inv.get("sell_px"), round(min(0.99, fill_px + tk_i), 4))
            if bk_f is not None and bk_f.best_bid is not None:
                des_sell_px = max(des_sell_px, round(min(0.99, float(bk_f.best_bid) + tk_i), 4))
            retry_soid = _post_passive_sell_safe(ex, f_tok, des_sell_px, q_sh, neg_risk=nr)
            if retry_soid:
                inv["sell_oid"] = retry_soid
                inv["sell_px"] = des_sell_px
                inv["settled_confirmed"] = True
                inv["sell_retry_after_ts"] = 0.0
                state_dirty = True
            else:
                inv["sell_retry_after_ts"] = now_f + 5.0
                state_dirty = True

        m_sell, _ = _query_fill(ex, str(inv.get("sell_oid") or ""), f_tok, _sf(inv.get("sell_px")), side="SELL")
        m_opp, _ = _query_fill(ex, str(inv.get("opp_oid") or ""), o_tok, _sf(inv.get("opp_px")), side="BUY")

        # 1a. Direct passive SELL filled (>= 99.5% filled, or cancel residual & reconcile cleanly)!
        if m_sell >= max(1.0, q_sh * 0.995):
            if inv.get("sell_oid"):
                _release_inv_safe(ex, str(inv["sell_oid"]))
            opp_canc_ok, opp_race_m = (True, 0.0)
            if inv.get("opp_oid"):
                opp_canc_ok, opp_race_m = _cancel_safe(ex, str(inv["opp_oid"]), o_tok, side="BUY")
                if not opp_canc_ok and opp_race_m <= 0.01:
                    # Keep slot open until opposing BUY is confirmed cancelled (fail-closed!)
                    continue
                inv["opp_oid"] = ""
            sell_px = _sf(inv.get("sell_px"), fill_px)
            ex_reb = compute_exact_rebate_usd(m_sell, sell_px, fr, fe, rr)
            cash_pnl_s = (sell_px - fill_px) * m_sell
            pnl = cash_pnl_s + ent_reb + ex_reb
            inv_map.pop(mid, None)
            _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=round(m_sell * sell_px, 4))
            _record_domain_b_close(
                harvester, inv=inv, exit_kind="MAKER_EXIT", exit_reason="PASSIVE_SELL_FILLED",
                net_pnl_usd=pnl, realized_cash_pnl_usd=cash_pnl_s, est_rebate_usd=(ent_reb + ex_reb), now_f=now_f,
            )
            actions.append({"market_id": mid, "action": "MAKER_EXIT", "pnl_usd": round(pnl, 4)})
            # If opposing BUY raced and filled >= 1sh while cancelling, open passive inventory for those opp shares!
            if opp_race_m >= 1.0:
                opp_side_lbl = "NO" if str(inv.get("filled_side") or "YES").upper() == "YES" else "YES"
                _q_r = {
                    **inv,
                    "yes_token": (f_tok if str(inv.get("filled_side") or "YES").upper() == "YES" else o_tok),
                    "no_token": (o_tok if str(inv.get("filled_side") or "YES").upper() == "YES" else f_tok),
                }
                _open_passive_inventory(_q_r, filled_side=opp_side_lbl, filled_shares=opp_race_m, fill_px=_sf(inv.get("opp_px"), 1.0 - sell_px))
            state_dirty = True
            continue

        # 1b. Opposing passive BUY filled -> Gasless $0-fee MERGE (with checked success, residual cancel & retry retention)!
        if m_opp >= max(1.0, q_sh * 0.90):
            if inv.get("sell_oid"):
                s_canc_ok, s_race_m = _cancel_safe(ex, str(inv["sell_oid"]), f_tok, side="SELL")
                if not s_canc_ok and s_race_m <= 0.01:
                    continue
                inv["sell_oid"] = ""
                if s_race_m > 0.01:
                    q_sh = max(0.0, round(q_sh - s_race_m, 4))
            if inv.get("opp_oid") and m_opp < q_sh - 0.05:
                o_canc_ok, o_m2 = _cancel_safe(ex, str(inv["opp_oid"]), o_tok, side="BUY")
                m_opp = max(m_opp, o_m2)
                if not o_canc_ok and m_opp < q_sh - 0.05:
                    continue
            inv["opp_oid"] = ""
            opp_px = _sf(inv.get("opp_px"), 1.0 - fill_px)
            paired_m = round(min(q_sh, m_opp), 4)
            merge_ok = _execute_merge_checked(ex, str(inv["condition_id"]), paired_m, neg_risk=nr) if paired_m >= 1.0 else False
            if not merge_ok and paired_m >= 1.0:
                inv["pending_merge_shares"] = paired_m
                inv["pending_merge_opp_px"] = opp_px
                inv["pending_merge_retry_after_ts"] = now_f + 60.0
                _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=-round(paired_m * opp_px, 4))
                state_dirty = True
                actions.append({"market_id": mid, "action": "MERGE_RETRY_QUEUED", "shares": paired_m})
                continue
            ex_reb = compute_exact_rebate_usd(paired_m, opp_px, fr, fe, rr)
            cash_pnl_mg = (1.0 - fill_px - opp_px) * paired_m
            pnl = cash_pnl_mg + ent_reb + ex_reb
            inv_map.pop(mid, None)
            _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=round(paired_m * (1.0 - opp_px), 4))
            _record_domain_b_close(
                harvester, inv=inv, exit_kind="MAKER_MERGE_EXIT", exit_reason="PASSIVE_OPP_MERGE",
                net_pnl_usd=pnl, realized_cash_pnl_usd=cash_pnl_mg, est_rebate_usd=(ent_reb + ex_reb), now_f=now_f,
            )
            actions.append({"market_id": mid, "action": "MAKER_MERGE_EXIT", "pnl_usd": round(pnl, 4)})
            state_dirty = True
            continue

        age = now_f - _sf(inv.get("entry_ts"), now_f)
        gs = inv.get("game_start_ts")
        adverse_stop = bool(bk_f is not None and bk_f.best_bid is not None and float(bk_f.best_bid) <= fill_px - rt_stop_usd + 1e-6)
        pregame_cut = bool(inv.get("fee_type") == "sports_fees_v3" and gs is not None and (float(gs) - now_f) < 5400.0)
        timed_out = bool(age >= rt_timeout_sec)
        # Sub-5sh partial entry dust cannot post a GTC maker exit -> sweep promptly via marketable FAK!
        sub_min_dust = bool(q_sh < 5.0 - 1e-6 and age >= 10.0)

        # Phase 2 P0 fix: When `not enabled` (rollback/disabled), DO NOT instant taker-dump open inventory!
        # Let existing passive SELL/MERGE exit naturally, still guarded by adverse_stop / pregame_cut / timed_out.
        if adverse_stop or pregame_cut or timed_out or sub_min_dust:
            if inv.get("sell_oid"):
                s_ok_u, s_m_u = _cancel_safe(ex, str(inv["sell_oid"]), f_tok, side="SELL")
                if s_m_u > 0.01:
                    q_sh = max(0.0, round(q_sh - s_m_u, 4))
                    inv["shares"] = q_sh
                if not s_ok_u and s_m_u <= 0.01:
                    continue
                inv["sell_oid"] = ""
            if inv.get("opp_oid"):
                o_ok_u, o_m_u = _cancel_safe(ex, str(inv["opp_oid"]), o_tok, side="BUY")
                if not o_ok_u and o_m_u <= 0.01:
                    continue
                inv["opp_oid"] = ""
                if o_m_u >= 1.0 and q_sh >= 1.0:
                    # Opposing leg filled during cancel -> queue merge instead of taker dump!
                    inv["pending_merge_shares"] = round(min(q_sh, o_m_u), 4)
                    inv["pending_merge_opp_px"] = _sf(inv.get("opp_px"), 1.0 - fill_px)
                    inv["pending_merge_retry_after_ts"] = now_f
                    state_dirty = True
                    continue
            if q_sh <= 0.05:
                inv_map.pop(mid, None)
                state_dirty = True
                continue
            unw_res: Dict[str, Any] = {}
            if callable(getattr(ex, "execute_unwind_order", None)):
                try:
                    unw_res = ex.execute_unwind_order(
                        f_tok, size=round(q_sh, 2), side="SELL", min_price=max(0.01, round(fill_px - 0.06, 4)), neg_risk=nr, strict_fok=False
                    ) or {}
                except Exception:
                    unw_res = {}
            unw_ok = bool(isinstance(unw_res, Mapping) and unw_res.get("success"))
            unw_matched = _sf(unw_res.get("matched_size"), q_sh if unw_ok else 0.0) if isinstance(unw_res, Mapping) else 0.0
            if (not unw_ok) and unw_matched <= 0.01:
                # Phase 2 P0 fix: NEVER fabricate cash or pop inv_map when unwind fails! Retain & retry cleanly!
                logger.warning(f"[V13 DOMAIN B UNWIND RETRY] mkt={mid} sh={q_sh:.2f} unwind returned 0 fill; retaining inventory.")
                _inv_cb2 = getattr(ex, "invalidate_conditional_balance_cache", None)
                if callable(_inv_cb2):
                    try:
                        _inv_cb2(f_tok)
                    except Exception:
                        pass
                state_dirty = True
                continue
            unw_fee = max(0.0, _sf(unw_res.get("fee_usd"), 0.0)) if isinstance(unw_res, Mapping) else 0.0
            unw_gross = _sf(unw_res.get("taking_amount"), 0.0) if isinstance(unw_res, Mapping) else 0.0
            if unw_gross <= 0.0:
                ref_b = float(bk_f.best_bid) if (bk_f is not None and bk_f.best_bid is not None) else max(0.01, fill_px - rt_stop_usd)
                unw_gross = max(0.0, ref_b * unw_matched)
                if unw_fee <= 0.0:
                    unw_fee = unw_matched * fr * ((ref_b * (1.0 - ref_b)) ** fe)
            unw_cash = max(0.0, unw_gross - unw_fee)
            rem_after_unw = round(max(0.0, q_sh - unw_matched), 4)
            if rem_after_unw > 0.05:
                inv["shares"] = rem_after_unw
                inv["collateral_usd"] = round(rem_after_unw * fill_px, 4)
                _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=round(unw_cash, 4))
                state_dirty = True
                continue
            cash_pnl_u = unw_cash - (q_sh * fill_px)
            pnl = cash_pnl_u + ent_reb
            ek = "TAKER_STOP" if adverse_stop else "TAKER_TIMEOUT"
            er = "ADVERSE_STOP" if adverse_stop else ("SPORTS_PREGAME_CUTOFF" if pregame_cut else ("SUB_MIN_DUST_SWEEP" if sub_min_dust else "TIMEOUT_FLATTEN"))
            inv_map.pop(mid, None)
            _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=round(unw_cash, 4))
            _record_domain_b_close(
                harvester, inv=inv, exit_kind=ek, exit_reason=er,
                net_pnl_usd=pnl, realized_cash_pnl_usd=cash_pnl_u, est_rebate_usd=ent_reb, now_f=now_f,
            )
            actions.append({"market_id": mid, "action": ek, "reason": er, "pnl_usd": round(pnl, 4)})
            state_dirty = True
            continue

        # 1c. Breakeven step at `min(30m, 0.5 * timeout)` (matches shadow 24_B3; still collects 2x maker rebates!)
        if age >= be_step_sec and not bool(inv.get("stepped_breakeven")):
            if inv.get("sell_oid"):
                s_be_ok, s_be_m = _cancel_safe(ex, str(inv["sell_oid"]), f_tok, side="SELL")
                if s_be_m > 0.01:
                    q_sh = max(0.0, round(q_sh - s_be_m, 4))
                    inv["shares"] = q_sh
                if not s_be_ok and s_be_m <= 0.01:
                    continue
                inv["sell_oid"] = ""
            if inv.get("opp_oid"):
                o_be_ok, o_be_m = _cancel_safe(ex, str(inv["opp_oid"]), o_tok, side="BUY")
                if not o_be_ok and o_be_m <= 0.01:
                    continue
                inv["opp_oid"] = ""
                if o_be_m >= 1.0 and q_sh >= 1.0:
                    inv["pending_merge_shares"] = round(min(q_sh, o_be_m), 4)
                    inv["pending_merge_opp_px"] = _sf(inv.get("opp_px"), 1.0 - fill_px)
                    inv["pending_merge_retry_after_ts"] = now_f
                    state_dirty = True
                    continue
            if q_sh <= 0.05:
                inv_map.pop(mid, None)
                state_dirty = True
                continue
            be_sell = round(fill_px, 4)
            be_opp = round(max(0.01, 1.0 - fill_px), 4)
            new_s_oid = _post_passive_sell_safe(ex, f_tok, be_sell, q_sh, neg_risk=nr)
            new_o_oid = ""
            if enable_merge_exit and be_opp > 0.01:
                new_o_oid, be_opp_act, _ = _post_passive_buy_safe(ex, o_tok, be_opp, q_sh, neg_risk=nr)
                if new_o_oid:
                    be_opp = be_opp_act
            inv["sell_oid"], inv["sell_px"] = new_s_oid, be_sell
            inv["opp_oid"], inv["opp_px"] = new_o_oid, be_opp
            inv["stepped_breakeven"] = True
            state_dirty = True
            actions.append({"market_id": mid, "action": "BREAKEVEN_STEP", "sell_px": be_sell, "opp_px": be_opp})

    # ------------------------------------------------------------------
    # Phase 2: Supervise Resting Entry Quotes (Fills + Cushion/Mid-Jump Shield)
    # ------------------------------------------------------------------
    for mid, qr in list(quotes.items()):
        y_tok, n_tok = str(qr["yes_token"]), str(qr["no_token"])
        y_oid, n_oid = str(qr.get("yes_oid") or ""), str(qr.get("no_oid") or "")
        by_px, bn_px = _sf(qr.get("bid_yes_px")), _sf(qr.get("bid_no_px"))
        m_y, _ = _query_fill(ex, y_oid, y_tok, by_px, side="BUY") if y_oid else (0.0, "")
        m_n, _ = _query_fill(ex, n_oid, n_tok, bn_px, side="BUY") if n_oid else (0.0, "")

        # Entry fill(s) detected!
        if m_y >= 1.0 or m_n >= 1.0:
            y_canc_ok, n_canc_ok = True, True
            if y_oid and m_y < _sf(qr.get("shares")) - 0.05:
                y_canc_ok, my2 = _cancel_safe(ex, y_oid, y_tok, side="BUY")
                m_y = max(m_y, my2)
            if n_oid and m_n < _sf(qr.get("shares")) - 0.05:
                n_canc_ok, mn2 = _cancel_safe(ex, n_oid, n_tok, side="BUY")
                m_n = max(m_n, mn2)
            if (not y_canc_ok and m_y < _sf(qr.get("shares")) - 0.05) or (not n_canc_ok and m_n < _sf(qr.get("shares")) - 0.05):
                # Fail-closed: keep quote tracked until remaining open order cancels cleanly
                continue
            quotes.pop(mid, None)
            state_dirty = True
            paired = math.floor(min(m_y, m_n) * 100.0) / 100.0
            ex_y = round(max(0.0, m_y - paired), 4)
            ex_n = round(max(0.0, m_n - paired), 4)
            if paired >= 1.0:
                merge_both_ok = _execute_merge_checked(ex, str(qr["condition_id"]), paired, neg_risk=bool(qr.get("neg_risk")))
                if merge_both_ok:
                    reb_p = (
                        compute_exact_rebate_usd(paired, by_px, _sf(qr.get("fee_rate")), _sf(qr.get("fee_exponent"), 1.0), _sf(qr.get("rebate_rate")))
                        + compute_exact_rebate_usd(paired, bn_px, _sf(qr.get("fee_rate")), _sf(qr.get("fee_exponent"), 1.0), _sf(qr.get("rebate_rate")))
                    )
                    cash_p = (1.0 - by_px - bn_px) * paired
                    pnl_p = cash_p + reb_p
                    _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=round(cash_p, 4))
                    _record_domain_b_close(
                        harvester,
                        inv={**qr, "fill_px": round(by_px + bn_px, 4), "shares": paired, "entry_ts": now_f},
                        exit_kind="MAKER_MERGE_EXIT",
                        exit_reason="BOTH_ENTRY_LEGS_MERGED",
                        net_pnl_usd=pnl_p,
                        realized_cash_pnl_usd=cash_p,
                        est_rebate_usd=reb_p,
                        now_f=now_f,
                    )
                    actions.append({"market_id": mid, "action": "BOTH_LEGS_MERGED", "pnl_usd": round(pnl_p, 4)})
                else:
                    # Retain paired unmerged tokens AND preserve any asymmetric excess shares for post-merge!
                    inv_map[mid] = {
                        "slot_id": f"DOMB_{mid}_{int(now_f)}",
                        "market_id": mid,
                        "condition_id": str(qr["condition_id"]),
                        "question": str(qr.get("question") or ""),
                        "fee_type": str(qr.get("fee_type") or ""),
                        "fee_rate": _sf(qr.get("fee_rate")),
                        "fee_exponent": _sf(qr.get("fee_exponent"), 1.0),
                        "rebate_rate": _sf(qr.get("rebate_rate")),
                        "neg_risk": bool(qr.get("neg_risk", False)),
                        "tick_size": max(0.001, _sf(qr.get("tick_size"), 0.01)),
                        "game_start_ts": qr.get("game_start_ts"),
                        "filled_side": "YES",
                        "filled_token": y_tok,
                        "opp_token": n_tok,
                        "shares": paired,
                        "fill_px": by_px,
                        "collateral_usd": round(paired * (by_px + bn_px), 4),
                        "entry_rebate_usd": compute_exact_rebate_usd(
                            paired, by_px, _sf(qr.get("fee_rate")), _sf(qr.get("fee_exponent"), 1.0), _sf(qr.get("rebate_rate"))
                        ),
                        "sell_oid": "",
                        "sell_px": by_px,
                        "opp_oid": "",
                        "opp_px": bn_px,
                        "entry_ts": now_f,
                        "stepped_breakeven": False,
                        "pending_merge_shares": paired,
                        "pending_merge_opp_px": bn_px,
                        "pending_merge_retry_after_ts": now_f + 60.0,
                        "pending_excess_side": ("YES" if ex_y >= 1.0 else ("NO" if ex_n >= 1.0 else "")),
                        "pending_excess_shares": (ex_y if ex_y >= 1.0 else (ex_n if ex_n >= 1.0 else 0.0)),
                        "pending_excess_px": (by_px if ex_y >= 1.0 else (bn_px if ex_n >= 1.0 else 0.0)),
                    }
                    _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=-round(paired * (by_px + bn_px), 4))
                    actions.append({"market_id": mid, "action": "MERGE_RETRY_QUEUED", "shares": paired})
            if ex_y >= 1.0 and mid not in inv_map:
                _open_passive_inventory(qr, filled_side="YES", filled_shares=ex_y, fill_px=by_px)
            elif ex_n >= 1.0 and mid not in inv_map:
                _open_passive_inventory(qr, filled_side="NO", filled_shares=ex_n, fill_px=bn_px)
            continue

        # 0-fill pre-cancel shield (reconciling any race fill returned by cancel!)
        yb, stale_y = _get_norm_book(y_tok, qr.get("_override_yes_book"))
        gs = qr.get("game_start_ts")
        pregame_blk = bool(qr.get("fee_type") == "sports_fees_v3" and gs is not None and (float(gs) - now_f) < min_pregame_sec)
        shield_trip = bool((not enabled) or (brk_veto is not None) or stale_y or pregame_blk or (now_f - _sf(qr.get("quoted_ts"), now_f)) >= 300.0)
        if not shield_trip and yb is not None and yb.midpoint is not None:
            _, b3, a3 = compute_book_obi_3c(yb)
            eb, ea = _sf(qr.get("entry_bid_cush")), _sf(qr.get("entry_ask_cush"))
            q_mid = _sf(qr.get("quoted_mid"), float(yb.midpoint))
            if (eb > 20.0 and b3 < eb * 0.50) or (ea > 20.0 and a3 < ea * 0.50) or abs(float(yb.midpoint) - q_mid) >= 0.020:
                shield_trip = True
        if shield_trip:
            y_sh_ok, y_sh_m = _cancel_safe(ex, y_oid, y_tok, side="BUY") if y_oid else (True, 0.0)
            n_sh_ok, n_sh_m = _cancel_safe(ex, n_oid, n_tok, side="BUY") if n_oid else (True, 0.0)
            if not (y_sh_ok and n_sh_ok) and y_sh_m <= 0.01 and n_sh_m <= 0.01:
                continue
            quotes.pop(mid, None)
            state_dirty = True
            if y_sh_m >= 1.0 or n_sh_m >= 1.0:
                if y_sh_m >= 1.0 and n_sh_m < 1.0:
                    _open_passive_inventory(qr, filled_side="YES", filled_shares=y_sh_m, fill_px=by_px)
                elif n_sh_m >= 1.0 and y_sh_m < 1.0:
                    _open_passive_inventory(qr, filled_side="NO", filled_shares=n_sh_m, fill_px=bn_px)
                else:
                    _p_r = math.floor(min(y_sh_m, n_sh_m) * 100.0) / 100.0
                    if _p_r >= 1.0:
                        _execute_merge_checked(ex, str(qr["condition_id"]), _p_r, neg_risk=bool(qr.get("neg_risk")))
            else:
                actions.append({"market_id": mid, "action": "SHIELD_CANCEL_ZERO_LOSS"})

    # ------------------------------------------------------------------
    # Phase 3: Refresh Candidates (Non-Blocking Background) & Post New Quotes
    # ------------------------------------------------------------------
    from src.polymarket_research.riskless_protocol_v2_expansion import _v8_harvester_global_halt_reason

    if enabled and (brk_veto is None) and (_v8_harvester_global_halt_reason(harvester) is None):
        cand_list: List[Dict[str, Any]]
        if candidates is not None:
            cand_list = filter_domain_b_candidates(
                candidates, allowed_fee_types=allowed_fts, now_ts=now_f, min_pregame_sec=min_pregame_sec, mode=mode_u
            )
        else:
            last_ref = _sf(harvester.__dict__.get("_domain_b_last_refresh_ts"), 0.0)
            if not bool(harvester.__dict__.get("_domain_b_refresh_inflight", False)) and (now_f - last_ref) >= 300.0:
                harvester.__dict__["_domain_b_refresh_inflight"] = True
                harvester.__dict__["_domain_b_last_refresh_ts"] = now_f

                def _bg_fetch() -> None:
                    try:
                        fetched = fetch_domain_b_candidates_http(allowed_fts, now_ts=time.time(), min_pregame_sec=min_pregame_sec, mode=mode_u)
                        harvester.__dict__["_domain_b_cached_candidates"] = fetched
                        # Register candidate tokens with live WS watcher
                        rec_ws = harvester.__dict__.setdefault("_recent_candidate_ws_tokens", {})
                        exp_t = time.time() + 600.0
                        for fc in fetched[:12]:
                            rec_ws[fc["yes_token"]] = exp_t
                            rec_ws[fc["no_token"]] = exp_t
                    except Exception as exc_f:
                        logger.debug(f"[V13 DOMAIN B REFRESH] Skipped: {exc_f}")
                    finally:
                        harvester.__dict__["_domain_b_refresh_inflight"] = False

                threading.Thread(target=_bg_fetch, name="dominus-domain-b-refresh", daemon=True).start()
            cand_list = list(harvester.__dict__.get("_domain_b_cached_candidates") or [])

        used_budget = sum(_sf(p.get("collateral_usd")) for p in inv_map.values()) + sum(
            _sf(q.get("notional_usd")) for q in quotes.values()
        )
        active_slots = len(inv_map) + len(quotes)
        cp_domb = getattr(harvester, "control_plane", None)
        from src.polymarket_research.riskless_protocol_v2_expansion import (
            check_per_event_concentration_cap,
            is_market_busy_for_scaling,
        )

        for c in cand_list:
            if active_slots >= max_slots or used_budget >= budget_usd - 5.0:
                break
            mid = str(c["market_id"])
            if mid in inv_map or mid in quotes:
                continue
            # Phase 2 P0-14: Cross-engine market lock (prevents LP_2A / SLL / Domain B collision on same market!)
            if cp_domb is not None and cp_domb.is_market_locked_by_other_engine(mid, "DOMAIN_B_REBATE"):
                continue
            if is_market_busy_for_scaling(harvester, mid):
                continue
            # Enforce D-007 per-event concentration cap
            _evt_b_ok, _, _, _ = check_per_event_concentration_cap(
                harvester,
                {"market_id": mid, "event_id": c.get("event_id"), "box_type": "COMPLETE_SET", "sleeve_source": "DOMAIN_B_REBATE_MAKER"},
                market_ids=[mid],
                now_ts=now_f,
                min_headroom_usd=5.0,
            )
            if not _evt_b_ok:
                continue
            # Refresh live WS/REST top-of-book when quoting from 5m-cached candidates (never post stale prices!)
            by_px, bn_px = _sf(c["yes_best_bid"]), _sf(c["no_best_bid"])
            live_mid = _sf(c.get("midpoint"), 0.5)
            live_b3 = _sf(c.get("bid_cush_3c"))
            live_a3 = _sf(c.get("ask_cush_3c"))
            if candidates is None:
                yb_live, st_yl = _get_norm_book(c["yes_token"])
                nb_live, st_nl = _get_norm_book(c["no_token"])
                if st_yl or st_nl or yb_live is None or nb_live is None or yb_live.best_bid is None or nb_live.best_bid is None:
                    continue
                if yb_live.best_ask is None or nb_live.best_ask is None:
                    continue
                if (float(yb_live.best_ask) - float(yb_live.best_bid)) > 0.0205 + 1e-9:
                    continue
                by_px, bn_px = round(float(yb_live.best_bid), 4), round(float(nb_live.best_bid), 4)
                if (by_px + bn_px) > 0.995 + 1e-9:
                    continue
                _, live_b3, live_a3 = compute_book_obi_3c(yb_live)
                if min(live_b3, live_a3) < 250.0:
                    continue
                live_mid = round(float(yb_live.midpoint or (0.5 * (by_px + float(yb_live.best_ask)))), 4)

            rem_b = budget_usd - used_budget
            if cp_domb is not None and not bool(getattr(harvester, "dry_run", False)):
                free_collat = cp_domb.available_free_collateral_usd(for_engine="DOMAIN_B_REBATE", rb_cfg=v8_cfg)
                if free_collat is not None:
                    rem_b = min(rem_b, max(0.0, free_collat))
            if rem_b < 5.0:
                break
            per_slot_cap = min(rem_b, max(6.0, budget_usd / float(max_slots)))
            q_side = str(c.get("quote_side") or "BOTH")
            unit_c = (by_px + bn_px) if q_side == "BOTH" else (by_px if q_side == "YES" else bn_px)
            if unit_c <= 0.05:
                continue
            # PCL-038: Scale Domain B shares cleanly with NAV-scaled per_slot_cap (bounded by 15% of 3c book depth)
            # instead of hardcoding <=20sh (which stranded 45%-59% of scaled budget at $2,700-$5,000 NAV).
            _domb_depth_cap_sh = max(20, int(math.floor(0.15 * min(float(live_b3), float(live_a3))))) if (live_b3 > 0.0 and live_a3 > 0.0) else 20
            q_sh = int(min(_domb_depth_cap_sh, math.floor(per_slot_cap / unit_c)))
            if q_sh < 5:
                continue
            nr = bool(c.get("neg_risk", False))
            y_oid, by_act, y_sh_act = _post_passive_buy_safe(ex, c["yes_token"], by_px, q_sh, neg_risk=nr) if q_side in {"BOTH", "YES"} else ("", by_px, 0.0)
            n_oid, bn_act, n_sh_act = _post_passive_buy_safe(ex, c["no_token"], bn_px, q_sh, neg_risk=nr) if q_side in {"BOTH", "NO"} else ("", bn_px, 0.0)
            if q_side == "BOTH" and not (y_oid and n_oid):
                if y_oid:
                    _, y_p_m = _cancel_safe(ex, y_oid, c["yes_token"], side="BUY")
                    if y_p_m >= 1.0:
                        _open_passive_inventory(c, filled_side="YES", filled_shares=y_p_m, fill_px=by_act)
                if n_oid:
                    _, n_p_m = _cancel_safe(ex, n_oid, c["no_token"], side="BUY")
                    if n_p_m >= 1.0:
                        _open_passive_inventory(c, filled_side="NO", filled_shares=n_p_m, fill_px=bn_act)
                continue
            if not (y_oid or n_oid):
                continue
            eff_q_sh = min(y_sh_act or q_sh, n_sh_act or q_sh) if q_side == "BOTH" else (y_sh_act if y_oid else n_sh_act)
            eff_unit_c = (by_act + bn_act) if q_side == "BOTH" else (by_act if y_oid else bn_act)
            slot_not = round(eff_q_sh * eff_unit_c, 4)
            quotes[mid] = {
                **c,
                "yes_oid": y_oid,
                "no_oid": n_oid,
                "bid_yes_px": by_act,
                "bid_no_px": bn_act,
                "shares": float(eff_q_sh),
                "notional_usd": slot_not,
                "entry_bid_cush": live_b3,
                "entry_ask_cush": live_a3,
                "quoted_mid": live_mid,
                "quoted_ts": now_f,
            }
            used_budget += slot_not
            active_slots += 1
            state_dirty = True
            actions.append({"market_id": mid, "action": "DOMAIN_B_QUOTE_POSTED", "shares": eff_q_sh, "side": q_side, "notional_usd": slot_not})
            logger.info(
                f"[V13 DOMAIN B QUOTE] mkt={mid} ft={c['fee_type']} mode={q_side} q={eff_q_sh} "
                f"bY={by_act:.4f} bN={bn_act:.4f} not=${slot_not:.2f}"
            )

    # Always synchronize mirrors with `pending_entry_intents` & `active_positions` and persist on any state mutation
    _sync_domain_b_state_mirrors(harvester, quotes, inv_map, now_f)
    if state_dirty:
        _v8_save_harvester_state_safe(harvester)

    return {"enabled": enabled, "active_quotes": len(quotes), "open_inventory": len(inv_map), "actions": actions}
