"""
DOMINUS v14.3 (`PCL-041`) — Live Execution Bridge for Auto-Graduated Shadow Tournament Winners
(`src/polymarket_research/graduated_tournament_live_executor.py`).

Strictly opt-in & fail-closed until a shadow track/sleeve officially clears its objective statistical
graduation gate via `scripts/auto_graduate_shadow_winners.py` and writes to `auto_grad_config_overlay.json`:
  - Wave B Barbell (`riskless_boxes.enable_barbell_graduated_live` + `barbell_graduated_tracks`):
      * `T2B_SPORTS_SHARP_ANCHOR`          -> live sleeve `BARBELL_T2B_SPORTS_SHARP`
      * `T2C_DERIBIT_IV_AND_MACRO_LADDERS` -> live sleeve `BARBELL_T2C_DERIBIT_IV`
      * `S4A_DISPUTED_COMPLETE_SET_MERGE`  -> live sleeve `BARBELL_S4A_DISPUTED_MERGE` (pure-R0 instant merge)
  - Directional Alpha (`riskless_boxes.enable_directional_graduated_live` + `directional_graduated_sleeves`):
      * `P3_LIQUIDITY_SHOCK_SNAPBACK__HOLD`     -> live sleeve `DIR_P3_LIQUIDITY_SHOCK_HOLD`
      * `P1_SHORT_OVERREACTION_REVERSION__HOLD` -> live sleeve `DIR_P1_SHORT_OVERREACTION_HOLD`

Hard Safety, Isolation & Accounting Invariants:
  1. Zero-overhead dormant short-circuit when both flags are `False` and no open quotes/positions exist.
  2. Read-only IPC consumption from shadow daemons' isolated signal files:
       - `data/barbell_shadow_arena/live_graduated_signals.jsonl`
       - `data/directional_alpha/live_graduated_signals.jsonl`
     Shadow daemons NEVER load credentials, NEVER touch `data/polymarket/*`, and NEVER send orders.
  3. Fresh live CLOB L2 re-verification before EVERY order:
       - Rejects signals older than `graduated_tournament_signal_max_age_sec` (default `90s`).
       - Rejects `D-001` frozen markets (`6707502`, `6707503`) and `umaResolutionStatus == "disputed"`
         (except `S4A_DISPUTED_COMPLETE_SET_MERGE` atomic complete-set merge!).
       - Enforces `T2B` pre-game kickoff buffer (`>= 120s` before `game_start_ts`).
       - Re-walks live CLOB L2 book and verifies positive net edge after Polymarket curved fees (`calculate_taker_fee`).
  4. Strict Bounded Sizing & Isolated Circuit Breaker:
       - Per-trade clip capped at `min(nav * track_nav_pct, free_collateral * 0.85, event_headroom)`
         starting at Stage-1 Canary `3.0%` NAV (`~$6.25` at `$209` NAV), auto-scaling to `5.0%` after 7d/10 profitable live trades.
       - Hard `D-007` `15%` per-event/factor cap + engine-wide `15%` open NAV cap (`max 4` slots per engine).
       - Shares ONLY the isolated `GRAD_TOURN` UTC daily loss breaker (`$7.50` net / `$12.00` gross / `3` losses) —
         NEVER halts pure-`R0`, `B2`/`SP2`, or `LP_2A`!
  5. Full `PAAAccountant` & Restart Parity:
       - Mirrors resting maker quotes to `harvester.pending_entry_intents["GTRN_Q_*"]` and open positions to
         `harvester.active_positions[slot_id]` (`box_type="GRADUATED_TOURNAMENT"`, `hold_to_maturity_lock=True`).
       - Hydrates both from persisted harvester state on startup, reconciles Gamma settlement & on-chain redemption,
         syncs collateral via `_v8_sync_harvester_collateral`, and records canonical closed trades into
         `harvester.closed_positions` for `auto_graduate_shadow_winners.py`'s Phase A rollback watchdog!
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import logging
import math
from pathlib import Path
import time
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple
import urllib.request

from src.polymarket_research.sleeve_registry import (
    BARBELL_TRACK_TO_LIVE_SLEEVE,
    DIRECTIONAL_SLEEVE_TO_LIVE_SLEEVE,
)

logger = logging.getLogger("GraduatedTournamentLive")

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_BARBELL_SIGNALS_PATH = REPO_ROOT / "data" / "barbell_shadow_arena" / "live_graduated_signals.jsonl"
DEFAULT_DIRECTIONAL_SIGNALS_PATH = REPO_ROOT / "data" / "directional_alpha" / "live_graduated_signals.jsonl"
FROZEN_KMIA_MARKET_IDS = frozenset({"6707503", "6707502"})
GAMMA_MARKET_URL_TMPL = "https://gamma-api.polymarket.com/markets/{market_id}"
HTTP_HEADERS = {
    "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) DominusGraduatedLive/14.3",
    "Accept": "application/json",
}
PREGAME_MIN_BUFFER_SEC = 120.0
MIN_LIVE_EDGE_NET = 0.012  # >= 120 bps net edge after fresh live L2 ask + Polymarket fee
MIN_ORDER_SHARES = 5.0
MIN_ORDER_NOTIONAL_USD = 2.0


def _sf(val: Any, default: float = 0.0) -> float:
    if val is None or isinstance(val, bool):
        return float(default)
    try:
        f = float(val)
        return f if math.isfinite(f) else float(default)
    except (TypeError, ValueError):
        return float(default)


def _parse_json_list(val: Any) -> List[Any]:
    if isinstance(val, list):
        return val
    if isinstance(val, str):
        s = val.strip()
        if s.startswith("["):
            try:
                parsed = json.loads(s)
                if isinstance(parsed, list):
                    return parsed
            except Exception:
                return []
    return []


def _read_recent_signals(path: Path, *, now_ts: float, max_age_sec: float) -> List[Dict[str, Any]]:
    """Reads fresh JSONL signal candidates written by isolated shadow daemons (strictly read-only)."""
    if not path.exists():
        return []
    out: List[Dict[str, Any]] = []
    try:
        lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
    except Exception:
        return []
    for ln in lines[-120:]:
        s = ln.strip()
        if not s:
            continue
        try:
            rec = json.loads(s)
        except Exception:
            continue
        if not isinstance(rec, dict):
            continue
        em_ts = _sf(rec.get("emitted_ts"), 0.0)
        sig_ttl = min(float(max_age_sec), _sf(rec.get("ttl_sec"), max_age_sec))
        if em_ts <= 0.0 or (now_ts - em_ts) > max(5.0, sig_ttl) or (em_ts - now_ts) > 120.0:
            continue
        out.append(rec)
    return out


def _estimate_taker_fee_per_share(price: float, fee_rate: float, fee_exponent: float) -> float:
    p = max(0.001, min(0.999, float(price)))
    fr = max(0.0, float(fee_rate))
    fe = max(0.5, float(fee_exponent))
    if fr <= 0.0:
        return 0.0
    return fr * ((p * (1.0 - p)) ** fe)


def _fetch_gamma_market_meta(market_id: str, timeout: float = 5.0) -> Optional[Dict[str, Any]]:
    try:
        req = urllib.request.Request(GAMMA_MARKET_URL_TMPL.format(market_id=market_id), headers=HTTP_HEADERS)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            doc = json.loads(resp.read().decode("utf-8", errors="replace"))
            return doc if isinstance(doc, dict) else None
    except Exception:
        return None


def _hydrate_graduated_state(
    harvester: Any,
    quotes: Dict[str, Dict[str, Any]],
    positions: Dict[str, Dict[str, Any]],
) -> None:
    """Restores persisted `GRADUATED_TOURNAMENT` resting quotes & open positions across restarts."""
    if harvester.__dict__.get("_grad_tourn_hydrated"):
        return
    harvester.__dict__["_grad_tourn_hydrated"] = True

    pend = getattr(harvester, "pending_entry_intents", None)
    if isinstance(pend, dict):
        for pk, pv in list(pend.items()):
            if not isinstance(pv, Mapping):
                continue
            if str(pk).startswith("GTRN_Q_") or str(pv.get("box_type") or "").upper() == "GRADUATED_TOURNAMENT":
                mid = str(pv.get("market_id") or "").strip()
                if mid and mid not in quotes:
                    quotes[mid] = dict(pv)

    act = getattr(harvester, "active_positions", None)
    if isinstance(act, dict):
        for ak, av in list(act.items()):
            if not isinstance(av, Mapping):
                continue
            if str(av.get("box_type") or "").upper() == "GRADUATED_TOURNAMENT":
                mid = str(av.get("market_id") or "").strip()
                if mid and mid not in positions:
                    rec = dict(av)
                    rec.setdefault("slot_id", str(ak))
                    positions[mid] = rec


def _sync_graduated_state_mirrors(
    harvester: Any,
    quotes: Mapping[str, Mapping[str, Any]],
    positions: Mapping[str, Mapping[str, Any]],
    now_f: float,
) -> None:
    """Mirrors active quotes & open positions to `pending_entry_intents` and `active_positions` for PAAAccountant."""
    pend = getattr(harvester, "pending_entry_intents", None)
    if isinstance(pend, dict):
        wanted_q: set[str] = set()
        for mid, qr in quotes.items():
            pk = f"GTRN_Q_{mid}"
            wanted_q.add(pk)
            _q_not = round(_sf(qr.get("notional_usd"), _sf(qr.get("shares")) * _sf(qr.get("limit_px"))), 4)
            pend[pk] = {
                **dict(qr),
                "trade_id": pk,
                "box_type": "GRADUATED_TOURNAMENT",
                "sleeve": str(qr.get("live_sleeve") or ""),
                "sleeve_source": str(qr.get("live_sleeve") or ""),
                "notional_usd": _q_not,
                "live_maker_anchor_inflight": True,
                "heartbeat_ts": now_f,
                "last_updated_ts": now_f,
            }
        for stale_k in [
            k for k, v in list(pend.items())
            if (str(k).startswith("GTRN_Q_") or (isinstance(v, Mapping) and str(v.get("box_type") or "").upper() == "GRADUATED_TOURNAMENT"))
            and k not in wanted_q
        ]:
            pend.pop(stale_k, None)

    act = getattr(harvester, "active_positions", None)
    if isinstance(act, dict):
        wanted_p: set[str] = set()
        for mid, pr in positions.items():
            sid = str(pr.get("slot_id") or f"GTRN_{mid}")
            wanted_p.add(sid)
            _sh_m = round(_sf(pr.get("shares"), _sf(pr.get("remaining_shares"), _sf(pr.get("entry_shares")))), 4)
            _epx_m = round(_sf(pr.get("entry_px"), _sf(pr.get("entry_price"))), 4)
            _cost_m = round(_sf(pr.get("cost_usd"), _sf(pr.get("notional_usd"), _sh_m * _epx_m)), 4)
            _efa_m = str(pr.get("entry_fee_asset") or "").strip().upper()
            _ef_cash_m = round(_sf(pr.get("entry_fee_cash_usd"), 0.0), 6)
            _fee_m = round(_sf(pr.get("fee_usd"), _ef_cash_m), 6)
            if _efa_m == "PUSD" and _ef_cash_m > 0.0:
                _not_m = round(_sf(pr.get("raw_notional_usd"), max(0.0, _cost_m - _ef_cash_m)), 4)
            else:
                _not_m = round(_sf(pr.get("raw_notional_usd"), _cost_m), 4)
            _side_m = str(pr.get("side") or pr.get("target_token") or "YES").strip().upper()
            _st_m = str(pr.get("status") or "POSITION_CONFIRMED").strip().upper()
            _ex_st_m = str(
                pr.get("exit_order_status") or ("AWAITING_REDEMPTION" if _st_m == "AWAITING_REDEMPTION" else "")
            ).strip().upper()
            _exp_m = _sf(pr.get("end_ts"), _sf(pr.get("candle_expiry_ts"), _sf(pr.get("expiry_ts"), 0.0)))
            _mir = {
                **dict(pr),
                "trade_id": sid,
                "slot_id": sid,
                "box_type": "GRADUATED_TOURNAMENT",
                "status": _st_m,
                "sleeve": str(pr.get("live_sleeve") or ""),
                "sleeve_source": str(pr.get("live_sleeve") or ""),
                "target_token": _side_m,
                "side": _side_m,
                "shares": _sh_m,
                "entry_shares": _sh_m,
                "remaining_shares": _sh_m,
                "entry_px": _epx_m,
                "entry_price": _epx_m,
                "cost_usd": _cost_m,
                "notional_usd": _not_m,
                "cost_basis_usd": _cost_m,
                "remaining_cost_basis": _cost_m,
                "collateral_usd": _cost_m,
                "best_bid": round(_sf(pr.get("best_bid"), _epx_m), 4),
                "candle_expiry_ts": _exp_m,
                "hold_to_maturity_lock": True,
                "last_updated_ts": now_f,
            }
            if _ex_st_m:
                _mir["exit_order_status"] = _ex_st_m
            if _efa_m:
                _mir["entry_fee_asset"] = _efa_m
            if "fee_usd" in pr or _fee_m > 0.0:
                _mir["fee_usd"] = _fee_m
            if "entry_fee_cash_usd" in pr or _ef_cash_m > 0.0 or _efa_m in {"PUSD", "SHARES", "USDC"}:
                _mir["entry_fee_cash_usd"] = _ef_cash_m
            if pr.get("order_version") is not None:
                _mir["order_version"] = int(pr["order_version"])
            act[sid] = _mir
        for stale_p in [
            k for k, v in list(act.items())
            if isinstance(v, Mapping)
            and str(v.get("box_type") or "").upper() == "GRADUATED_TOURNAMENT"
            and k not in wanted_p
        ]:
            act.pop(stale_p, None)


def _record_graduated_close(
    harvester: Any,
    *,
    pos: Mapping[str, Any],
    exit_reason: str,
    net_pnl_usd: float,
    payout_per_share: float,
    now_f: float,
) -> Dict[str, Any]:
    live_slv = str(pos.get("live_sleeve") or "")
    rec = {
        "trade_id": str(pos.get("slot_id") or f"GTRN_{pos.get('market_id')}_{int(now_f)}"),
        "sleeve": live_slv,
        "sleeve_source": live_slv,
        "strategy_id": str(pos.get("track_id") or live_slv),
        "source_tournament": str(pos.get("source") or ""),
        "market_id": str(pos.get("market_id") or ""),
        "condition_id": str(pos.get("condition_id") or ""),
        "event_id": str(pos.get("event_id") or ""),
        "question": str(pos.get("question") or ""),
        "side": str(pos.get("side") or "YES"),
        "entry_ts": _sf(pos.get("entry_ts"), now_f),
        "exit_ts": now_f,
        "settled_at_utc": datetime.fromtimestamp(now_f, tz=timezone.utc).isoformat(),
        "entry_price": _sf(pos.get("entry_px")),
        "exit_price": round(float(payout_per_share), 4),
        "entry_shares": _sf(pos.get("shares")),
        "notional_usd": round(_sf(pos.get("cost_usd")), 4),
        "net_pnl_usd": round(float(net_pnl_usd), 6),
        "realized_cash_pnl_usd": round(float(net_pnl_usd), 6),
        "close_reason": f"GRAD_TOURN:{exit_reason}",
        "status": "SETTLED",
        "won": bool(net_pnl_usd > 0.0),
    }
    closed_list = getattr(harvester, "closed_positions", None)
    if isinstance(closed_list, list):
        closed_list.append(rec)
    logger.info(
        f"[V14 GRADUATED CLOSED] sleeve={live_slv} mkt={rec['market_id']} reason={exit_reason} "
        f"sh={rec['entry_shares']:.2f}@{rec['entry_price']:.4f} net=${rec['net_pnl_usd']:+.4f}"
    )
    return rec


def _check_order_filled_qty(ex: Any, oid: str, harvester: Any = None) -> Tuple[str, float]:
    if not oid:
        return "UNKNOWN", 0.0
    try:
        from src.polymarket_research.execution_control_plane import query_order_fill_state_unified

        u_res = query_order_fill_state_unified(harvester, ex, oid)
        if isinstance(u_res, Mapping) and str(u_res.get("status") or "").strip():
            st_u = str(u_res.get("status") or "").strip().upper()
            m_u = max(_sf(u_res.get("matched"), 0.0), _sf(u_res.get("size_matched"), 0.0))
            if st_u != "UNKNOWN" or m_u > 0.0:
                return st_u, m_u
    except Exception:
        pass
    try:
        st = ex.get_order_status(oid)
    except Exception:
        return "UNKNOWN", 0.0
    if not isinstance(st, Mapping):
        return "UNKNOWN", 0.0
    status_u = str(st.get("status") or "").strip().upper()
    matched = max(_sf(st.get("matched"), 0.0), _sf(st.get("size_matched"), _sf(st.get("filled_size"), 0.0)))
    return status_u, matched


def _cancel_order_safe(ex: Any, oid: str, harvester: Any = None) -> Tuple[bool, float]:
    if not oid:
        return True, 0.0
    try:
        res = ex.cancel_order(oid)
        if isinstance(res, Mapping):
            matched = max(_sf(res.get("matched"), 0.0), _sf(res.get("size_matched"), 0.0))
            outcome_u = str(res.get("outcome") or "").strip().upper()
            status_u = str(res.get("status") or "").strip().upper()
            canceled_v = res.get("canceled")
            in_canceled = (
                (isinstance(canceled_v, bool) and canceled_v)
                or (isinstance(canceled_v, (list, tuple, set)) and str(oid) in {str(x) for x in canceled_v})
            )
            ok = (
                bool(res.get("is_canceled", False))
                or bool(res.get("success", False))
                or in_canceled
                or outcome_u in ("CANCELED", "FILLED", "PARTIALLY_FILLED_CANCELED")
                or status_u.startswith(("CANCEL", "MATCH", "FILL"))
            )
            if ok:
                return True, matched
    except Exception:
        pass
    st_u, matched = _check_order_filled_qty(ex, oid, harvester=harvester)
    if st_u.startswith(("CANCEL", "EXPIRED", "INVALID", "MATCH", "FILL")):
        return True, matched
    return False, matched


def step_v14_graduated_tournament_orchestrator(
    harvester: Any,
    *,
    now_ts: Optional[float] = None,
    barbell_signals_path: Optional[Path] = None,
    directional_signals_path: Optional[Path] = None,
    signals_override: Optional[Sequence[Mapping[str, Any]]] = None,
    meta_fetcher: Optional[Any] = None,
) -> Dict[str, Any]:
    """
    Production live execution bridge for auto-graduated Wave B Barbell & Directional Alpha winners.
    Zero-overhead dormant no-op when both enable flags are `False` and no open quotes/positions exist.
    """
    from src.polymarket_research.riskless_protocol_v2_expansion import (
        _v8_fetch_live_book_with_age,
        _v8_harvester_global_halt_reason,
        _v8_save_harvester_state_safe,
        _v8_sync_harvester_collateral,
        check_per_event_concentration_cap,
        get_v8_riskless_boxes_config,
        is_market_busy_for_scaling,
    )
    from src.polymarket_research.stage_c_zero_loss_velocity import evaluate_r1_and_faml_daily_loss_breaker
    from src.polymarket_research.v8_profit_maximization_engines import (
        check_v8_market_safety_guard,
        normalize_l2_book,
    )

    now_f = float(time.time() if now_ts is None else now_ts)
    v8_cfg = get_v8_riskless_boxes_config(harvester)
    bb_enabled = bool(v8_cfg.get("enable_barbell_graduated_live", False))
    dir_enabled = bool(v8_cfg.get("enable_directional_graduated_live", False))
    bb_tracks = {str(x).strip() for x in (v8_cfg.get("barbell_graduated_tracks") or ()) if str(x).strip()}
    dir_sleeves = {str(x).strip() for x in (v8_cfg.get("directional_graduated_sleeves") or ()) if str(x).strip()}

    quotes: Dict[str, Dict[str, Any]] = harvester.__dict__.setdefault("_grad_tourn_active_quotes", {})
    positions: Dict[str, Dict[str, Any]] = harvester.__dict__.setdefault("_grad_tourn_open_positions", {})
    seen_sigs: Dict[str, float] = harvester.__dict__.setdefault("_grad_tourn_seen_signal_ids", {})
    actions: List[Dict[str, Any]] = []

    _hydrate_graduated_state(harvester, quotes, positions)

    if not bb_enabled and not dir_enabled and not quotes and not positions:
        return {
            "enabled": False,
            "barbell_enabled": False,
            "directional_enabled": False,
            "active_quotes": 0,
            "open_positions": 0,
            "actions": [],
        }

    ex = getattr(harvester, "executor", None)
    if ex is None:
        return {
            "enabled": bool(bb_enabled or dir_enabled),
            "barbell_enabled": bb_enabled,
            "directional_enabled": dir_enabled,
            "active_quotes": len(quotes),
            "open_positions": len(positions),
            "actions": [],
        }

    # Prune old dedup signal IDs (> 6h)
    for _sk, _st in list(seen_sigs.items()):
        if (now_f - _sf(_st, 0.0)) > 21600.0:
            seen_sigs.pop(_sk, None)

    state_dirty = False
    max_ws_age = max(1.0, _sf(v8_cfg.get("maker_ws_book_max_age_sec"), 5.0))
    sig_max_age = max(10.0, _sf(v8_cfg.get("graduated_tournament_signal_max_age_sec"), 90.0))
    fetch_meta_fn = meta_fetcher if callable(meta_fetcher) else _fetch_gamma_market_meta

    def _get_norm_book(tok: str, ov: Optional[Mapping[str, Any]] = None) -> Tuple[Optional[Any], bool]:
        raw_b, age_b = _v8_fetch_live_book_with_age(
            harvester,
            tok,
            now_ts=now_f,
            override_book=ov,
            max_ws_age_sec=max_ws_age,
            allow_rest_fallback=True,
        )
        if isinstance(raw_b, Mapping) and callable(getattr(ex, "set_token_order_version", None)):
            try:
                from src.polymarket_research.polymarket_live_executor import infer_market_order_version

                _inf_ov = infer_market_order_version(raw_b)
                if _inf_ov in (2, 3):
                    ex.set_token_order_version(tok, _inf_ov, verified=False)
            except Exception:
                pass
        stale = (not isinstance(raw_b, Mapping)) or (age_b is not None and age_b > max_ws_age)
        return (normalize_l2_book(raw_b, token_id=tok) if isinstance(raw_b, Mapping) else None), stale

    # ------------------------------------------------------------------
    # Phase 1: Reconcile Open Positions (Settlement / On-Chain Redemption)
    # ------------------------------------------------------------------
    # First: clear any AWAITING_REDEMPTION position already confirmed & closed by `poll_onchain_redemptions`
    _act_map_p1 = getattr(harvester, "active_positions", None)
    if isinstance(_act_map_p1, Mapping):
        for mid in list(positions.keys()):
            _pos_r = positions[mid]
            _sid_r = str(_pos_r.get("slot_id") or f"GTRN_{mid}")
            if str(_pos_r.get("status") or "").upper() == "AWAITING_REDEMPTION" and _sid_r not in _act_map_p1:
                positions.pop(mid, None)
                state_dirty = True

    last_settle_poll = _sf(harvester.__dict__.get("_grad_tourn_last_settle_poll_ts"), 0.0)
    if positions and (meta_fetcher is not None or (now_f - last_settle_poll) >= 60.0):
        harvester.__dict__["_grad_tourn_last_settle_poll_ts"] = now_f
        for mid in list(positions.keys()):
            pos = positions[mid]
            if str(pos.get("status") or "").upper() == "AWAITING_REDEMPTION":
                continue
            gm = fetch_meta_fn(mid)
            if not isinstance(gm, Mapping):
                continue
            uma_st = str(gm.get("umaResolutionStatus") or "").strip().lower()
            if not (gm.get("closed") is True or uma_st == "resolved"):
                continue
            prices = [_sf(x, -1.0) for x in _parse_json_list(gm.get("outcomePrices"))]
            outs = [str(x).strip().lower() for x in _parse_json_list(gm.get("outcomes"))]
            if len(prices) < 2:
                continue
            yes_idx = 1 if (len(outs) >= 2 and outs[0] == "no" and outs[1] == "yes") else 0
            no_idx = 1 - yes_idx
            p_y, p_n = prices[yes_idx], prices[no_idx]
            if max(p_y, p_n) < 0.45:
                continue
            side = str(pos.get("side") or "YES").upper()
            if abs(p_y - 0.5) <= 0.05 and abs(p_n - 0.5) <= 0.05:
                payout = 0.5
                reason = "SETTLED_50_50_VOID"
            else:
                payout = 1.0 if ((side == "YES" and p_y >= 0.95) or (side == "NO" and p_n >= 0.95)) else 0.0
                reason = "SETTLED_WIN" if payout >= 0.95 else "SETTLED_LOSS"
            sh = _sf(pos.get("shares"))
            cost = _sf(pos.get("cost_usd"))
            proceeds = round(sh * payout, 6)
            net_pnl = round(proceeds - cost, 6)
            # PCL-044 [P0-5]: Real live on-chain redemption via `attempt_onchain_redemption` + `AWAITING_REDEMPTION`
            # handoff to `poll_onchain_redemptions` so winning ERC-1155 shares are NEVER stranded unredeemed!
            if (
                payout > 0.0
                and not bool(getattr(harvester, "dry_run", False))
                and hasattr(ex, "attempt_onchain_redemption")
            ):
                cid_red = str(pos.get("condition_id") or "")
                tx_red = None
                if cid_red:
                    try:
                        tx_red = ex.attempt_onchain_redemption(cid_red, neg_risk=bool(pos.get("neg_risk", False)))
                    except TypeError:
                        try:
                            tx_red = ex.attempt_onchain_redemption(cid_red)
                        except Exception as exc_red2:
                            logger.debug(f"[V14 GRADUATED REDEEM] Deferred for {mid}: {exc_red2}")
                    except Exception as exc_red:
                        logger.debug(f"[V14 GRADUATED REDEEM] Deferred for {mid}: {exc_red}")
                pos["status"] = "AWAITING_REDEMPTION"
                pos["exit_order_status"] = "AWAITING_REDEMPTION"
                pos["winning_shares_held"] = round(sh * payout, 4)
                pos["expected_terminal_payout_usd"] = proceeds
                pos["redemption_receivable_usd"] = proceeds
                pos["resolved_winning_outcome"] = side
                if tx_red:
                    pos["pending_redemption_tx_hash"] = str(tx_red)
                    pos["pending_redemption_submitted_ts"] = now_f
                _sync_graduated_state_mirrors(harvester, quotes, positions, now_f)
                sid_red = str(pos.get("slot_id") or f"GTRN_{mid}")
                if hasattr(harvester, "confirm_onchain_redemption") and harvester.confirm_onchain_redemption(
                    sid_red, tx_hash=tx_red or pos.get("pending_redemption_tx_hash")
                ):
                    positions.pop(mid, None)
                    actions.append({"market_id": mid, "sleeve": pos.get("live_sleeve"), "action": reason, "net_pnl_usd": round(net_pnl, 4)})
                else:
                    actions.append({"market_id": mid, "sleeve": pos.get("live_sleeve"), "action": "AWAITING_ONCHAIN_REDEMPTION", "tx_hash": str(tx_red or "")})
                state_dirty = True
                continue
            _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=proceeds)
            _record_graduated_close(harvester, pos=pos, exit_reason=reason, net_pnl_usd=net_pnl, payout_per_share=payout, now_f=now_f)
            positions.pop(mid, None)
            state_dirty = True
            actions.append({"market_id": mid, "sleeve": pos.get("live_sleeve"), "action": reason, "net_pnl_usd": round(net_pnl, 4)})

    # Pre-load fresh signals once so Phase 2 can detect T2B side-flips/repricing on resting quotes
    # and Phase 3 can reuse the exact same list without double disk I/O (PCL-052).
    raw_signals: List[Dict[str, Any]] = []
    if signals_override is not None:
        for s in signals_override:
            if isinstance(s, Mapping):
                em_t = _sf(s.get("emitted_ts"), now_f)
                if (now_f - em_t) <= sig_max_age:
                    raw_signals.append(dict(s))
    else:
        if bb_enabled and bb_tracks:
            bb_p = Path(barbell_signals_path) if barbell_signals_path is not None else DEFAULT_BARBELL_SIGNALS_PATH
            raw_signals.extend(_read_recent_signals(bb_p, now_ts=now_f, max_age_sec=sig_max_age))
        if dir_enabled and dir_sleeves:
            dir_p = Path(directional_signals_path) if directional_signals_path is not None else DEFAULT_DIRECTIONAL_SIGNALS_PATH
            raw_signals.extend(_read_recent_signals(dir_p, now_ts=now_f, max_age_sec=sig_max_age))

    fresh_t2b_sigs_by_mid: Dict[str, List[Dict[str, Any]]] = {}
    for _rs in raw_signals:
        if str(_rs.get("track_id") or "").strip() == "T2B_SPORTS_SHARP_ANCHOR":
            _rm = str(_rs.get("market_id") or "").strip()
            if _rm:
                fresh_t2b_sigs_by_mid.setdefault(_rm, []).append(_rs)

    # ------------------------------------------------------------------
    # Phase 2: Reconcile Resting Passive Maker Entry Quotes
    # ------------------------------------------------------------------
    for mid in list(quotes.keys()):
        qr = quotes[mid]
        oid = str(qr.get("order_id") or "")
        st_u, matched = _check_order_filled_qty(ex, oid, harvester=harvester)
        src = str(qr.get("source") or "")
        tid = str(qr.get("track_id") or "")
        still_allowed = (
            (src == "BARBELL" and bb_enabled and tid in bb_tracks)
            or (src == "DIRECTIONAL" and dir_enabled and tid in dir_sleeves)
        )
        gs_ts = _sf(qr.get("game_start_ts"), 0.0)
        pregame_cutoff = bool(gs_ts > 0.0 and (gs_ts - now_f) < PREGAME_MIN_BUFFER_SEC)
        _q_default_ttl = 300.0 if tid == "T2B_SPORTS_SHARP_ANCHOR" else 3600.0
        expired = bool((now_f - _sf(qr.get("quoted_ts"), now_f)) >= _sf(qr.get("quote_ttl_sec"), _q_default_ttl))

        if st_u in {"MATCHED", "FILLED", "CONFIRMED"} or matched >= MIN_ORDER_SHARES:
            if st_u not in {"MATCHED", "FILLED", "CONFIRMED"}:
                _cancel_order_safe(ex, oid, harvester=harvester)
            fill_px = _sf(qr.get("limit_px"))
            fill_sh = round(matched if matched > 0.0 else _sf(qr.get("shares")), 4)
            cost_usd = round(fill_sh * fill_px, 4)
            positions[mid] = {
                "slot_id": f"GTRN_{mid}_{int(now_f)}",
                "market_id": mid,
                "condition_id": str(qr.get("condition_id") or ""),
                "event_id": str(qr.get("event_id") or mid),
                "cluster_id": str(qr.get("cluster_id") or mid),
                "factor_key": str(qr.get("factor_key") or f"{src}:{mid}"),
                "question": str(qr.get("question") or ""),
                "source": src,
                "track_id": tid,
                "live_sleeve": str(qr.get("live_sleeve") or ""),
                "side": str(qr.get("side") or "YES"),
                "token_id": str(qr.get("token_id") or ""),
                "neg_risk": bool(qr.get("neg_risk", False)),
                "shares": fill_sh,
                "gross_entry_shares": fill_sh,
                "entry_px": fill_px,
                "cost_usd": cost_usd,
                "collateral_usd": cost_usd,
                "end_ts": _sf(qr.get("end_ts"), 0.0),
                "entry_ts": now_f,
            }
            quotes.pop(mid, None)
            _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=-cost_usd)
            state_dirty = True
            actions.append({"market_id": mid, "sleeve": qr.get("live_sleeve"), "action": "MAKER_FILLED", "shares": fill_sh, "entry_px": fill_px})
            continue

        # PCL-052: Cancel resting T2B maker quote if fresh signal flips side or live book midpoint drops >= 1.5c below limit_px
        adverse_t2b_cancel = False
        if (
            tid == "T2B_SPORTS_SHARP_ANCHOR"
            and still_allowed
            and not pregame_cutoff
            and not expired
            and not st_u.startswith(("CANCEL", "EXPIRED", "REJECTED", "INVALID"))
        ):
            qr_side = str(qr.get("side") or "YES").strip().upper()
            qr_lim = _sf(qr.get("limit_px"), 0.0)
            for _fs in fresh_t2b_sigs_by_mid.get(mid, ()):
                _fs_side = str(_fs.get("side") or "").strip().upper()
                if _fs_side and _fs_side != qr_side:
                    adverse_t2b_cancel = True
                    break
                _fs_pm = _sf(_fs.get("p_side_model"), 0.0)
                if _fs_side == qr_side and _fs_pm > 0.0 and qr_lim > 0.0 and (_fs_pm - qr_lim) < 0.015:
                    adverse_t2b_cancel = True
                    break
            if not adverse_t2b_cancel and qr_lim > 0.0:
                _q_tok = str(qr.get("token_id") or "")
                if _q_tok:
                    _bk_q, _st_q = _get_norm_book(_q_tok, qr.get("_override_book"))
                    if (
                        not _st_q
                        and _bk_q is not None
                        and _bk_q.best_bid is not None
                        and _bk_q.best_ask is not None
                    ):
                        _mid_q = 0.5 * (float(_bk_q.best_bid) + float(_bk_q.best_ask))
                        if (qr_lim - _mid_q) >= 0.015 - 1e-9:
                            adverse_t2b_cancel = True

        if (not still_allowed) or pregame_cutoff or expired or adverse_t2b_cancel or st_u.startswith(("CANCEL", "EXPIRED", "REJECTED", "INVALID")):
            ok_c, m_c = _cancel_order_safe(ex, oid, harvester=harvester)
            m_c_eff = max(m_c, matched)
            if ok_c or m_c_eff >= MIN_ORDER_SHARES:
                quotes.pop(mid, None)
                state_dirty = True
                if m_c_eff >= 0.1:
                    fill_px = _sf(qr.get("limit_px"))
                    fill_sh_c = round(m_c_eff, 4)
                    cost_usd = round(fill_sh_c * fill_px, 4)
                    positions[mid] = {
                        "slot_id": f"GTRN_{mid}_{int(now_f)}",
                        "market_id": mid,
                        "condition_id": str(qr.get("condition_id") or ""),
                        "event_id": str(qr.get("event_id") or mid),
                        "cluster_id": str(qr.get("cluster_id") or mid),
                        "factor_key": str(qr.get("factor_key") or f"{src}:{mid}"),
                        "question": str(qr.get("question") or ""),
                        "source": src,
                        "track_id": tid,
                        "live_sleeve": str(qr.get("live_sleeve") or ""),
                        "side": str(qr.get("side") or "YES"),
                        "token_id": str(qr.get("token_id") or ""),
                        "neg_risk": bool(qr.get("neg_risk", False)),
                        "shares": fill_sh_c,
                        "gross_entry_shares": fill_sh_c,
                        "entry_px": fill_px,
                        "cost_usd": cost_usd,
                        "collateral_usd": cost_usd,
                        "end_ts": _sf(qr.get("end_ts"), 0.0),
                        "entry_ts": now_f,
                    }
                    _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=-cost_usd)
                    actions.append({"market_id": mid, "sleeve": qr.get("live_sleeve"), "action": "MAKER_RACE_FILLED", "shares": fill_sh_c})
                else:
                    actions.append({"market_id": mid, "sleeve": qr.get("live_sleeve"), "action": "MAKER_QUOTE_CANCELED"})

    # ------------------------------------------------------------------
    # Phase 3: Consume Fresh Validated Signals ONLY for Graduated Tracks/Sleeves
    # ------------------------------------------------------------------
    if (bb_enabled or dir_enabled) and (_v8_harvester_global_halt_reason(harvester) is None):
        nav_f = max(
            _sf(getattr(harvester, "reconciled_nav_usd", None), 0.0),
            _sf(getattr(harvester, "total_account_equity", None), 0.0),
            _sf(getattr(harvester, "_last_known_collateral", None), 0.0),
            _sf(getattr(harvester, "live_bankroll", None), 0.0),
        )
        cp_gt = getattr(harvester, "control_plane", None)

        bb_open_cap_usd = nav_f * _sf(v8_cfg.get("barbell_max_open_nav_pct"), 0.150)
        dir_open_cap_usd = nav_f * _sf(v8_cfg.get("directional_max_open_nav_pct"), 0.150)
        bb_max_slots = max(1, int(_sf(v8_cfg.get("barbell_max_open_slots"), 4.0)))
        dir_max_slots = max(1, int(_sf(v8_cfg.get("directional_max_open_slots"), 4.0)))
        bb_ov_pcts = v8_cfg.get("barbell_track_nav_pct_overrides") if isinstance(v8_cfg.get("barbell_track_nav_pct_overrides"), Mapping) else {}
        dir_ov_pcts = v8_cfg.get("directional_sleeve_nav_pct_overrides") if isinstance(v8_cfg.get("directional_sleeve_nav_pct_overrides"), Mapping) else {}

        for sig in raw_signals:
            src = str(sig.get("source") or "").strip().upper()
            tid = str(sig.get("track_id") or sig.get("strategy_id") or "").strip()
            mid = str(sig.get("market_id") or "").strip()
            cid = str(sig.get("condition_id") or "").strip()
            tok = str(sig.get("token_id") or "").strip()
            side = str(sig.get("side") or "YES").strip().upper()
            sig_id = str(sig.get("signal_id") or f"{src}:{tid}:{mid}:{side}")
            if not mid or not tok or side not in {"YES", "NO"} or sig_id in seen_sigs:
                continue

            # Strict allowlist verification
            if src == "BARBELL":
                if not (bb_enabled and tid in bb_tracks and tid in BARBELL_TRACK_TO_LIVE_SLEEVE):
                    continue
                live_slv = BARBELL_TRACK_TO_LIVE_SLEEVE[tid]
                track_nav_pct = min(0.08, max(0.005, _sf(bb_ov_pcts.get(tid), _sf(v8_cfg.get("barbell_canary_max_nav_pct"), 0.030))))
                eng_cap_usd = bb_open_cap_usd
                eng_max_slots = bb_max_slots
            elif src == "DIRECTIONAL":
                if not (dir_enabled and tid in dir_sleeves and tid in DIRECTIONAL_SLEEVE_TO_LIVE_SLEEVE):
                    continue
                live_slv = DIRECTIONAL_SLEEVE_TO_LIVE_SLEEVE[tid]
                track_nav_pct = min(0.06, max(0.005, _sf(dir_ov_pcts.get(tid), _sf(v8_cfg.get("directional_canary_max_nav_pct"), 0.030))))
                eng_cap_usd = dir_open_cap_usd
                eng_max_slots = dir_max_slots
            else:
                continue

            # Isolated GRAD_TOURN daily loss circuit breaker check
            brk_v = (
                evaluate_r1_and_faml_daily_loss_breaker(harvester, v8_cfg, sleeve=live_slv, now_ts=now_f)
                if bool(v8_cfg.get("enable_r1_daily_loss_breaker", True))
                else None
            )
            if brk_v is not None:
                continue

            # Hard D-001 KMIA & disputed safety check (except S4A atomic complete-set merge)
            if mid in FROZEN_KMIA_MARKET_IDS:
                continue
            if tid != "S4A_DISPUTED_COMPLETE_SET_MERGE":
                ok_s, _ = check_v8_market_safety_guard(market_ids=(mid,), uma_statuses=(str(sig.get("uma_status") or ""),))
                if not ok_s:
                    continue

            # Dedup open/quoted market & cross-engine lock
            if mid in positions or mid in quotes:
                continue
            if cp_gt is not None and cp_gt.is_market_locked_by_other_engine(mid, "GRADUATED_TOURNAMENT"):
                continue
            if is_market_busy_for_scaling(harvester, mid):
                continue

            # Engine slot & exposure caps
            eng_used = sum(_sf(p.get("cost_usd")) for p in positions.values() if p.get("source") == src) + sum(
                _sf(q.get("notional_usd")) for q in quotes.values() if q.get("source") == src
            )
            eng_slots = sum(1 for p in positions.values() if p.get("source") == src) + sum(
                1 for q in quotes.values() if q.get("source") == src
            )
            if eng_slots >= eng_max_slots or eng_used >= eng_cap_usd - MIN_ORDER_NOTIONAL_USD:
                continue

            # D-007 per-event/factor concentration check
            _ev_ok, _, _ev_headroom, _ = check_per_event_concentration_cap(
                harvester,
                {"market_id": mid, "event_id": str(sig.get("event_id") or mid), "box_type": "SINGLE_LEG_LOCK", "sleeve_source": live_slv},
                market_ids=[mid],
                now_ts=now_f,
                min_headroom_usd=MIN_ORDER_NOTIONAL_USD,
            )
            if not _ev_ok:
                continue

            # Pre-game kickoff buffer check for pregame sports/esports tracks (fail-closed if game_start_ts missing!)
            gs_ts = _sf(sig.get("game_start_ts"), 0.0)
            if tid in {
                "T2B_SPORTS_SHARP_ANCHOR",
                "T4E_SPORTS_HEAVY_FAV_MAKER",
                "T4G_ESPORTS_BO3_MATH_RV",
            } and (gs_ts <= 0.0 or (gs_ts - now_f) < PREGAME_MIN_BUFFER_SEC):
                continue

            # Max-TTE lockup cap for T2C / PCL-049 / PCL-050 tracks (prevents locking NAV into far-dated contracts)
            _sig_end_ts = _sf(sig.get("end_ts"), _sf(sig.get("expiry_ts"), 0.0))
            _sig_tte_d = _sf(sig.get("tte_days"), ((_sig_end_ts - now_f) / 86400.0) if _sig_end_ts > 0.0 else 0.0)
            _ql_guard = str(sig.get("question") or "").lower()
            if tid == "T2C_DERIBIT_IV_AND_MACRO_LADDERS":
                _max_t2c_tte_d = max(1.0, _sf(v8_cfg.get("barbell_t2c_max_tte_days"), 14.0))
                if _sig_tte_d > _max_t2c_tte_d:
                    continue
            elif tid in {
                "T2E_EQUITY_COMMODITY_IV_NO",
                "T2G_ALTCOIN_CONSERVATIVE_VOL_NO",
                "T2D_MENTIONS_AND_HAWKES_COUNTS",
                "T3C_SIBLING_LIQUIDITY_VACUUM",
                "T4A_CRYPTO_RANGE_VS_ABOVE_PARITY",
                "T4B_STRIKE_LADDER_CONVEXITY_RV",
                "T4C_MIDRANGE_DERIBIT_IV_SKEW",
            }:
                if _sig_tte_d > 14.5:
                    continue
            elif tid == "T4H_KALSHI_ORACLE_LAG":
                if "miami" in _ql_guard or "kmia" in _ql_guard or _sig_tte_d > 14.5:
                    continue
            elif tid == "T4D_FAVORITE_LONGSHOT_BIAS_NO":
                if _sig_tte_d > 30.5:
                    continue
            elif tid == "T3A_GLOBAL_ENSEMBLE_WEATHER_NO":
                if "miami" in _ql_guard or "kmia" in _ql_guard or _sig_tte_d > 5.0:
                    continue
            elif tid == "T3E_LIVE_METAR_WEATHER_LOCK":
                if "miami" in _ql_guard or "kmia" in _ql_guard or _sig_tte_d > 2.5:
                    continue
            elif tid == "T4I_CLOSING_HOUR_DRIFT":
                if _sig_tte_d > 3.1:
                    continue
            elif tid == "T4F_LIVE_SCOREBOARD_WINPROB":
                if _sig_tte_d > 1.6:
                    continue

            # Determine free collateral headroom (PCL-044 [P0-1], PCL-048 [P1-2]: preserve $20 R0 fast-arb reserve!)
            free_collat = _sf(getattr(harvester, "live_bankroll", None), nav_f)
            if cp_gt is not None and not bool(getattr(harvester, "dry_run", False)):
                cp_fc = cp_gt.available_free_collateral_usd(
                    for_engine=("R0_PURE" if tid == "S4A_DISPUTED_COMPLETE_SET_MERGE" else "GRADUATED_TOURNAMENT")
                )
                if cp_fc is not None:
                    free_collat = min(free_collat, max(0.0, float(cp_fc)))

            clip_usd = min(
                nav_f * track_nav_pct,
                eng_cap_usd - eng_used,
                free_collat * 0.85,
                max(0.0, _sf(_ev_headroom, nav_f * track_nav_pct)),
                _sf(sig.get("suggested_notional_usd"), nav_f * track_nav_pct),
            )
            clip_usd = round(clip_usd, 2)
            if clip_usd < MIN_ORDER_NOTIONAL_USD:
                continue

            # Special R0 path: S4A_DISPUTED_COMPLETE_SET_MERGE (atomic YES + NO buy + instant merge)
            if tid == "S4A_DISPUTED_COMPLETE_SET_MERGE":
                y_tok = str(sig.get("yes_token_id") or "")
                n_tok = str(sig.get("no_token_id") or "")
                if not cid or not y_tok or not n_tok:
                    continue
                yb, st_y = _get_norm_book(y_tok, sig.get("_override_yes_book"))
                nb, st_n = _get_norm_book(n_tok, sig.get("_override_no_book"))
                if st_y or st_n or yb is None or nb is None or yb.best_ask is None or nb.best_ask is None:
                    continue
                fr = _sf(sig.get("fee_rate"), 0.0)
                fe = _sf(sig.get("fee_exponent"), 1.0)
                ay, an = float(yb.best_ask), float(nb.best_ask)
                net_c = ay + an + _estimate_taker_fee_per_share(ay, fr, fe) + _estimate_taker_fee_per_share(an, fr, fe)
                if net_c >= 0.992:
                    continue
                q_sh = math.floor((clip_usd / max(0.10, ay + an)) * 100.0) / 100.0
                if q_sh < MIN_ORDER_SHARES:
                    continue
                seen_sigs[sig_id] = now_f
                r_y = ex.execute_snipe_order(
                    trade_id=f"GTRN_S4A_Y_{mid}_{int(now_f)}", token_id=y_tok, target_token="YES",
                    notional_usd=round(q_sh * ay, 4), target_price=ay, side="BUY", market_id=mid,
                    condition_id=cid, neg_risk=bool(sig.get("neg_risk", False)), max_ticket_cap=clip_usd,
                    min_price_floor=0.02, max_price_ceiling=0.99, allow_partial_fak=True, sleeve_source=live_slv,
                )
                if not getattr(r_y, "success", False):
                    continue
                r_n = ex.execute_snipe_order(
                    trade_id=f"GTRN_S4A_N_{mid}_{int(now_f)}", token_id=n_tok, target_token="NO",
                    notional_usd=round(q_sh * an, 4), target_price=an, side="BUY", market_id=mid,
                    condition_id=cid, neg_risk=bool(sig.get("neg_risk", False)), max_ticket_cap=clip_usd,
                    min_price_floor=0.02, max_price_ceiling=0.99, allow_partial_fak=True, sleeve_source=live_slv,
                )
                if getattr(r_n, "success", False):
                    paired = math.floor(min(_sf(getattr(r_y, "size", 0.0)), _sf(getattr(r_n, "size", 0.0))) * 100.0) / 100.0
                    if paired >= 1.0 and hasattr(ex, "merge_complete_set_positions"):
                        ex.merge_complete_set_positions(cid, paired, neg_risk=bool(sig.get("neg_risk", False)))
                    pnl_m = round(paired * (1.0 - net_c), 6)
                    _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=pnl_m)
                    _record_graduated_close(
                        harvester,
                        pos={"slot_id": f"GTRN_S4A_{mid}_{int(now_f)}", "market_id": mid, "condition_id": cid, "event_id": str(sig.get("event_id") or mid), "question": str(sig.get("question") or ""), "source": src, "track_id": tid, "live_sleeve": live_slv, "side": "BOTH", "shares": paired, "entry_px": net_c, "cost_usd": paired * net_c, "entry_ts": now_f},
                        exit_reason="S4A_INSTANT_MERGE", net_pnl_usd=pnl_m, payout_per_share=1.0, now_f=now_f,
                    )
                    state_dirty = True
                    actions.append({"market_id": mid, "sleeve": live_slv, "action": "S4A_MERGED", "net_pnl_usd": round(pnl_m, 4)})
                continue

            # Fresh Live CLOB L2 Book Verification for Directional / Barbell single-leg entries
            bk, stale_b = _get_norm_book(tok, sig.get("_override_book"))
            if stale_b or bk is None or bk.best_ask is None or bk.best_bid is None:
                continue
            live_bid = float(bk.best_bid)
            live_ask = float(bk.best_ask)
            if live_bid <= 0.01 or live_ask >= 0.99 or live_bid >= live_ask:
                continue

            p_side_model = _sf(sig.get("p_side_model"), 0.0)
            if p_side_model <= 0.0:
                p_yes_m = _sf(sig.get("model_p_yes_true"), _sf(sig.get("p_model"), 0.0))
                p_side_model = p_yes_m if side == "YES" else (1.0 - p_yes_m)
            fr = _sf(sig.get("fee_rate"), 0.0)
            fe = _sf(sig.get("fee_exponent"), 1.0)
            exec_mode = str(sig.get("execution_mode") or sig.get("exec_mode") or "TAKER").strip().upper()
            nr = bool(sig.get("neg_risk", False))

            if "MAKER" in exec_mode:
                # PCL-044 [P0-2]: Support inside-spread passive quoting snapped to tick + real `notional_usd=` signature!
                _tk_mkr = max(0.001, _sf(getattr(bk, "tick_size", None), 0.01))
                _sig_lim = _sf(sig.get("limit_px"), live_bid)
                _raw_lim = min(_sig_lim, round(live_ask - _tk_mkr, 4))
                lim_px = round(math.floor((_raw_lim + 1e-9) / _tk_mkr) * _tk_mkr, 4)
                if lim_px <= 0.02 or lim_px >= live_ask - 1e-9:
                    continue
                if p_side_model > 0.0 and (p_side_model - lim_px) < MIN_LIVE_EDGE_NET:
                    continue
                q_sh = math.floor(clip_usd / max(0.02, lim_px))
                if q_sh < MIN_ORDER_SHARES:
                    continue
                notional_mkr = round(float(q_sh) * lim_px, 4)
                seen_sigs[sig_id] = now_f
                import inspect as _insp
                _mkr_params = set(_insp.signature(ex.post_maker_entry_order).parameters.keys())
                _mkr_has_var_kw = any(
                    p.kind == _insp.Parameter.VAR_KEYWORD
                    for p in _insp.signature(ex.post_maker_entry_order).parameters.values()
                )
                if "notional_usd" in _mkr_params or _mkr_has_var_kw:
                    _mkr_kw: Dict[str, Any] = {
                        "token_id": tok,
                        "price": lim_px,
                        "notional_usd": notional_mkr,
                        "neg_risk": nr,
                    }
                    if "side" in _mkr_params or _mkr_has_var_kw:
                        _mkr_kw["side"] = "BUY"
                    if "target_token" in _mkr_params or _mkr_has_var_kw:
                        _mkr_kw["target_token"] = side
                    if "market_id" in _mkr_params or _mkr_has_var_kw:
                        _mkr_kw["market_id"] = mid
                    if "trade_id" in _mkr_params or _mkr_has_var_kw:
                        _mkr_kw["trade_id"] = f"GTRN_Q_{mid}_{int(now_f)}"
                    if "sleeve_source" in _mkr_params or _mkr_has_var_kw:
                        _mkr_kw["sleeve_source"] = live_slv
                    m_res = ex.post_maker_entry_order(**_mkr_kw)
                else:
                    m_res = ex.post_maker_entry_order(token_id=tok, price=lim_px, size=float(q_sh), neg_risk=nr)
                oid = str((m_res or {}).get("orderID") or (m_res or {}).get("order_id") or "") if isinstance(m_res, Mapping) else ""
                if oid:
                    _eff_m_px = _sf((m_res or {}).get("price"), lim_px) if isinstance(m_res, Mapping) else lim_px
                    _eff_m_sh = _sf((m_res or {}).get("shares"), float(q_sh)) if isinstance(m_res, Mapping) else float(q_sh)
                    quotes[mid] = {
                        "order_id": oid,
                        "market_id": mid,
                        "condition_id": cid,
                        "event_id": str(sig.get("event_id") or mid),
                        "cluster_id": str(sig.get("cluster_id") or mid),
                        "factor_key": str(sig.get("factor_key") or f"{src}:{mid}"),
                        "question": str(sig.get("question") or "")[:140],
                        "source": src,
                        "track_id": tid,
                        "live_sleeve": live_slv,
                        "side": side,
                        "token_id": tok,
                        "neg_risk": nr,
                        "limit_px": round(_eff_m_px, 4),
                        "shares": round(_eff_m_sh, 4),
                        "notional_usd": round(_eff_m_sh * _eff_m_px, 4),
                        "game_start_ts": gs_ts,
                        "end_ts": _sig_end_ts,
                        "quoted_ts": now_f,
                        "quote_ttl_sec": min(
                            900.0 if tid == "T2B_SPORTS_SHARP_ANCHOR" else 7200.0,
                            _sf(sig.get("quote_ttl_sec"), 300.0 if tid == "T2B_SPORTS_SHARP_ANCHOR" else 3600.0),
                        ),
                    }
                    state_dirty = True
                    actions.append({"market_id": mid, "sleeve": live_slv, "action": "MAKER_QUOTE_POSTED", "shares": round(_eff_m_sh, 2), "limit_px": round(_eff_m_px, 4)})
            else:
                # TAKER entry: re-verify live ask + fee edge!
                fee_ps = _estimate_taker_fee_per_share(live_ask, fr, fe)
                eff_ask = live_ask + fee_ps
                if p_side_model > 0.0 and (p_side_model - eff_ask) < MIN_LIVE_EDGE_NET:
                    continue
                max_ask_lim = min(0.98, round(live_ask + 0.01, 4))
                if (clip_usd / max(0.02, live_ask)) < MIN_ORDER_SHARES:
                    continue
                seen_sigs[sig_id] = now_f
                if callable(getattr(ex, "set_token_order_version", None)):
                    try:
                        from src.polymarket_research.polymarket_live_executor import infer_market_order_version

                        _sig_ov = infer_market_order_version(sig)
                        if _sig_ov in (2, 3):
                            ex.set_token_order_version(tok, _sig_ov, verified=False)
                    except Exception:
                        pass
                # PCL-044 [P0-3]: Pass `min_price_floor=0.02` & `allow_partial_fak=True` so sub-$0.55 entries
                # and $6.36 canary clips pass `PriceGuard` and `verify_pre_trade_depth`!
                o_res = ex.execute_snipe_order(
                    trade_id=f"GTRN_{mid}_{int(now_f)}",
                    token_id=tok,
                    target_token=side,
                    notional_usd=clip_usd,
                    target_price=live_ask,
                    side="BUY",
                    market_id=mid,
                    condition_id=cid,
                    market_fee_rate=fr if fr > 0.0 else None,
                    market_fee_exponent=fe if fr > 0.0 else None,
                    min_price_floor=0.02,
                    max_price_ceiling=max_ask_lim,
                    max_ticket_cap=clip_usd,
                    neg_risk=nr,
                    expected_best_price=live_ask,
                    max_book_buffer=0.015,
                    min_order_shares=MIN_ORDER_SHARES,
                    allow_partial_fak=True,
                    sleeve_source=live_slv,
                )
                if getattr(o_res, "success", False):
                    fill_sh = _sf(getattr(o_res, "size", 0.0))
                    fill_px = _sf(getattr(o_res, "price", live_ask), live_ask)
                    fee_u = max(0.0, _sf(getattr(o_res, "fee_usd", 0.0)))
                    raw_notional = round(_sf(getattr(o_res, "notional_usd", fill_sh * fill_px), fill_sh * fill_px), 4)
                    # PCL-048 [P0-4] / PCL-052: Exact Exchange V3 (PUSD fee, gross shares) vs Legacy V2 (SHARES fee, net shares),
                    # plus live `balance_delta` confirmation when Protocol V2 delivers gross shares + charges fee in PUSD.
                    ord_ver = 2
                    if callable(getattr(ex, "get_token_order_version", None)):
                        try:
                            ord_ver = 3 if int(ex.get_token_order_version(tok)) == 3 else 2
                        except Exception:
                            ord_ver = 2
                    _o_details = getattr(o_res, "details", None)
                    _bal_delta_raw = _o_details.get("balance_delta") if isinstance(_o_details, Mapping) else None
                    _bal_delta = _sf(_bal_delta_raw, -1.0) if _bal_delta_raw is not None else -1.0
                    _v2_gross_pusd_confirmed = bool(
                        fr > 0.0
                        and ord_ver == 2
                        and fill_sh > 0.0
                        and _bal_delta > 0.0
                        and abs(_bal_delta - fill_sh) <= 0.02
                    )
                    if fr > 0.0 and (ord_ver == 3 or _v2_gross_pusd_confirmed):
                        entry_fee_asset = "PUSD"
                        eff_shares = round(fill_sh, 4)
                        entry_fee_cash_usd = round(fee_u, 6)
                        cost_usd = round(raw_notional + fee_u, 4)
                    elif fr > 0.0:
                        entry_fee_asset = "SHARES"
                        eff_shares = round(max(0.0, fill_sh - (fee_u / max(0.01, fill_px))), 4)
                        entry_fee_cash_usd = 0.0
                        cost_usd = round(raw_notional, 4)
                    else:
                        entry_fee_asset = "USDC"
                        eff_shares = round(fill_sh, 4)
                        entry_fee_cash_usd = 0.0
                        cost_usd = round(raw_notional, 4)
                    if eff_shares >= 1.0:
                        positions[mid] = {
                            "slot_id": f"GTRN_{mid}_{int(now_f)}",
                            "market_id": mid,
                            "condition_id": cid,
                            "event_id": str(sig.get("event_id") or mid),
                            "cluster_id": str(sig.get("cluster_id") or mid),
                            "factor_key": str(sig.get("factor_key") or f"{src}:{mid}"),
                            "question": str(sig.get("question") or "")[:140],
                            "source": src,
                            "track_id": tid,
                            "live_sleeve": live_slv,
                            "side": side,
                            "token_id": tok,
                            "neg_risk": nr,
                            "shares": eff_shares,
                            "gross_entry_shares": round(fill_sh, 4),
                            "entry_px": round(fill_px, 4),
                            "raw_notional_usd": raw_notional,
                            "notional_usd": raw_notional,
                            "cost_usd": cost_usd,
                            "collateral_usd": cost_usd,
                            "fee_usd": round(fee_u, 6),
                            "entry_fee_asset": entry_fee_asset,
                            "entry_fee_cash_usd": entry_fee_cash_usd,
                            "order_version": ord_ver,
                            "end_ts": _sig_end_ts,
                            "entry_ts": now_f,
                        }
                        _v8_sync_harvester_collateral(harvester, ex, delta_dry_run=-cost_usd)
                        state_dirty = True
                        actions.append({"market_id": mid, "sleeve": live_slv, "action": "TAKER_FILLED", "shares": round(eff_shares, 2), "entry_px": round(fill_px, 4), "cost_usd": cost_usd})
                        logger.info(
                            f"[V14 GRADUATED ENTRY] sleeve={live_slv} mkt={mid} side={side} "
                            f"sh={eff_shares:.2f}@{fill_px:.4f} cost=${cost_usd:.2f} v={ord_ver} fee_asset={entry_fee_asset}"
                        )

    _sync_graduated_state_mirrors(harvester, quotes, positions, now_f)
    if state_dirty:
        _v8_save_harvester_state_safe(harvester)

    return {
        "enabled": bool(bb_enabled or dir_enabled),
        "barbell_enabled": bb_enabled,
        "directional_enabled": dir_enabled,
        "active_quotes": len(quotes),
        "open_positions": len(positions),
        "actions": actions,
    }
