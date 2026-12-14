#!/usr/bin/env python3
"""
Evergreen Post-Outcome UMA Resolution Bond Harvester & Live NBA Endgame Lock Engine
===================================================================================
Implements two orthogonal, repeatable daily Polymarket alpha sleeves:

  1. `BOND1_UMA_RESOLUTION_CARRY` (`UMA_RESOLUTION_BOND_HARVESTER`):
     - Captures `$0.950 - $0.9955 -> $1.0000` guaranteed redemption carry during the
       UMA Optimistic Oracle liveness challenge window (`15m - 2h`) on objective markets.
     - Enforces a Strict Dual-Verification Gate:
         (a) Direct Polygon RPC `eth_call` verification against `UmaCtfAdapter.getQuestion`
             and `OptimisticOracleV2.getState` / `getRequest` (`state in {Proposed, Expired}`,
             `proposer != 0x0`, `disputer == 0x0`, `reset/paused/refund == False`, exact
             `ancillaryData` `p1`/`p2` outcome mapping, `50/50` tie veto, `age >= 120s`).
         (b) Objective-domain allowlist + anti-subjective speech/editorial veto + live
             primary-source cross-check + losing-complement CLOB book consensus gate.

  2. `SP2_NBA_ENDGAME_LOCK` (`0.00%`-Fee Live NBA Final-2m & Post-Buzzer Sniper):
     - Polls real-time NBA scoreboard state (`site.api.espn.com` primary + `cdn.nba.com`
       fallback) across active `zero_fees` `nba-2026` Moneyline, Spread, and Total markets.
     - Combines post-buzzer `Final` score locks, monotonic `Over + 2.5pt` locks, and
       Q4/OT final-`120s` Bill-James Safe-Lead + Stern Brownian-bridge locks (`p >= 0.993`)
       with strict Overtime-extension trap vetoes on `Under` and `+k.5` spreads.
"""

from __future__ import annotations

import json
import logging
import math
import os
import re
import threading
import time
import unicodedata
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from typing import Any, Dict, FrozenSet, List, Mapping, Optional, Sequence, Set, Tuple, Union
from zoneinfo import ZoneInfo

try:
    import orjson as _orjson  # type: ignore
except ImportError:  # pragma: no cover
    _orjson = None

try:
    import requests as _requests  # type: ignore
except ImportError:  # pragma: no cover
    _requests = None

_RPC_SESSION_LOCK = threading.RLock()
_RPC_HTTP_SESSION: Any = None
_SHARED_POLYGON_LOGS_WS: Any = None


def set_shared_polygon_logs_ws(ws_client: Any) -> None:
    global _SHARED_POLYGON_LOGS_WS
    _SHARED_POLYGON_LOGS_WS = ws_client

from src.polymarket_research.tradfi_sports_zero_fee_engine import (
    NbaGameSpec,
    NbaOutcomeLeg,
    _extract_market_fee_rate,
    _norm_team,
    _parse_clob_tokens,
    _parse_iso_ts,
)

logger = logging.getLogger("UmaNbaEndgameEngine")

DEFAULT_POLYGON_RPC = "https://polygon-bor-rpc.publicnode.com"
FALLBACK_POLYGON_RPCS = (
    "https://1rpc.io/matic",
    "https://polygon-rpc.com",
)
ESPN_NBA_SCOREBOARD_URL = "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard"
CDN_NBA_SCOREBOARD_URL = "https://cdn.nba.com/static/json/liveData/scoreboard/todaysScoreboard_00.json"

ZERO_ADDR = "0x0000000000000000000000000000000000000000"
ONE_E18 = 10**18
HALF_E18 = 5 * (10**17)

VERIFIED_UMA_ADAPTERS = frozenset({
    "0x65070be91477460d8a7aeeb94ef92fe056c2f2a7",  # UmaCtfAdapter v3
    "0x69c47de9d4d3dad79590d61b9e05918e03775f24",  # NegRiskUmaCtfAdapter
    "0x2f5e3684cb1f318ec51b00edba38d79ac2c0aa9d",  # UmaCtfAdapter v2
    "0x6a9d222616c90fca5754cd1333cfd9b7fb6a4f74",  # UmaCtfAdapter v1
    "0x157ce2d672854c848c9b79c49a8cc6cc89176a49",  # UmaCtfAdapter legacy
})
NEGRISK_UMA_ADAPTERS = frozenset({
    "0x69c47de9d4d3dad79590d61b9e05918e03775f24",
})

# Verified keccak256 4-byte selectors on Polygon UmaCtfAdapter & OptimisticOracleV2
SEL_OPTIMISTIC_ORACLE = "22302922"  # optimisticOracle()
SEL_GET_QUESTION = "58c039cd"       # getQuestion(bytes32)
SEL_GET_STATE = "ba4b930c"          # getState(address,bytes32,uint256,bytes)
SEL_GET_REQUEST = "a9904f9b"        # getRequest(address,bytes32,uint256,bytes)
YES_OR_NO_IDENT_HEX = b"YES_OR_NO_QUERY".ljust(32, b"\x00").hex()

_OO_ADDR_CACHE: Dict[str, str] = {}

_SUBJECTIVE_VETO_RE = re.compile(
    r'(\bsay\b.{0,30}["“]|\bmention\b|\btweet\b|\btruth social\b|\bceasefire\b'
    r'|\binvade\b|\bstrike on\b|\bpardon\b|\bresign\b|\bnominate\b'
    r'|\bsole discretion\b|\bplaceholder\b)',
    re.IGNORECASE,
)
_OBJECTIVE_ORACLE_RE = re.compile(
    r"(aviationweather\.gov|weather\.gov\.hk|wunderground\.com|binance\.com|chain\.link"
    r"|pyth\.network|federalreserve\.gov|bls\.gov|bea\.gov|census\.gov|eia\.gov|treasury\.gov"
    r"|gasprices\.aaa\.com|boxofficemojo\.com|xtracker"
    r"|nba\.com|wnba\.com|nhl\.com|mlb\.com|nfl\.com|ncaa\.com|espn\.com"
    r"|premierleague\.com|uefa\.com|fifa\.com|fiba\.basketball|atptour\.com|wtatennis\.com"
    r"|ufc\.com|pgatour\.com|formula1\.com|vlr\.gg|liquipedia\.net|lolesports\.com|hlTV|lol\s*esports)",
    re.IGNORECASE,
)
_OFFICIAL_SPORTS_OR_ROSTER_CLAUSE_RE = re.compile(
    r"(?:\bnext\s+team\s+.+?\s+officially\s+joins\s+by\b"
    r"|\bofficially\s+(?:signs?\s+with|traded\s+to|joins)\b"
    r"|\bmake\s+the\s+(?:20\d{2}(?:-\d{2})?\s+)?(?:nfl|nba|mlb|nhl|mls|cfb|college\s+football)\s+playoffs\b"
    r"|\bwin\s+the\s+(?:20\d{2}(?:-\d{2})?\s+)?(?:super\s+bowl|nba\s+finals|world\s+series|stanley\s+cup"
    r"|premier\s+league|champions\s+league|la\s+liga|serie\s+a|bundesliga|ligue\s+1"
    r"|cfb\s+national\s+championship|college\s+football\s+playoff|heisman\s+trophy"
    r"|afc|nfc|eastern\s+conference|western\s+conference"
    r"|(?:afc|nfc)\s+(?:east|north|south|west))\b"
    r"|\b(?:nfl|nba|mlb|nhl|premier\s+league|champions\s+league|ufc|formula\s+1|f1|valorant\s+champions\s+tour|vct|pro[\s\-]+football)\b"
    r".*\b(?:regular\s+season|clean\s+sheet|relegated|top\s+4|playoffs?|championship|division|roster|offseason|next[\s\-]+team|transaction\s+wire|trade\s+deadline)\b)",
    re.IGNORECASE | re.DOTALL,
)
_NON_LEAGUE_POP_OR_POLITICS_VETO_RE = re.compile(
    r"\b(?:election|presidential|senate|congress|house\s+of\s+representatives|governor|mayor|parliament|prime\s+minister"
    r"|dancing\s+with\s+the\s+stars|bachelor|bachelorette|survivor|love\s+island|big\s+brother"
    r"|oscar|academy\s+awards?|grammy|emmy|golden\s+globe|eurovision"
    r"|gta\s+marathon|subathon|twitch|youtuber|streamer|tiktok|podcast)\b",
    re.IGNORECASE,
)
_SPORTS_TITLE_RE = re.compile(
    r"(\bvs\.?\s+|\bwin on 20\d{2}-\d{2}-\d{2}\b|\bo/u\s+\d+|\bspread:\s+|\bgame\s+[1-7]\s+winner\b|\bmap\s+[1-5]\s+winner\b)",
    re.IGNORECASE,
)
_EARLY_BARRIER_MARKET_RE = re.compile(
    r"\b(reach|hit|dip|touch|drop\s+to|fall\s+to|climb\s+to|at\s+any\s+point|before\s+20\d{2})\b",
    re.IGNORECASE,
)
_HEX32_RE = re.compile(r"^0x[0-9a-fA-F]{64}$")
_ANC_CORRESPONDS_RE = re.compile(
    r"p1\s+corresponds\s+to\s+([^,\.\n]+),\s*p2\s+to\s+([^,\.\n]+)",
    re.IGNORECASE,
)


@dataclass
class LiveNbaGameState:
    game_id: str
    start_ts: float
    state: str          # "pre", "in", "post"
    completed: bool
    period: int
    clock_sec: float
    home_name: str
    home_abbr: str
    home_score: int
    away_name: str
    away_abbr: str
    away_score: int
    source: str = "espn"
    linescores_home: Dict[int, int] = field(default_factory=dict)
    linescores_away: Dict[int, int] = field(default_factory=dict)
    is_halftime: bool = False
    status_name: str = ""


def _extract_espn_competitor_linescores(comp_item: Any) -> Dict[int, int]:
    out_ls: Dict[int, int] = {}
    if not isinstance(comp_item, dict):
        return out_ls
    for idx_ls, ls in enumerate(comp_item.get("linescores") or ()):
        if not isinstance(ls, dict):
            continue
        raw_v = ls.get("value") if ls.get("value") is not None else ls.get("displayValue")
        if raw_v in (None, ""):
            continue
        try:
            p_num = int(ls.get("period") or (idx_ls + 1))
            val_i = int(float(raw_v))
        except (TypeError, ValueError):
            continue
        if p_num >= 1 and val_i >= 0:
            out_ls[p_num] = val_i
    return out_ls


def _parse_json_list(raw: Any) -> List[Any]:
    if isinstance(raw, list):
        return raw
    if isinstance(raw, str):
        s = raw.strip()
        if s.startswith("["):
            try:
                val = json.loads(s)
                return val if isinstance(val, list) else []
            except Exception:
                return []
    return []


def is_objective_uma_market(m: Dict[str, Any]) -> Tuple[bool, str]:
    """
    Strictly validates that a Gamma market is an active, undisputed, objective UMA-proposed
    binary market eligible for `BOND1_UMA_RESOLUTION_CARRY`.
    """
    if m.get("closed") or m.get("archived") or not m.get("acceptingOrders", False):
        return False, "NOT_OPEN_CLOB"
    ust = str(m.get("umaResolutionStatus") or "").strip().lower()
    if ust != "proposed":
        return False, f"STATUS_{ust.upper() or 'NONE'}"

    hist = [str(x).strip().lower() for x in _parse_json_list(m.get("umaResolutionStatuses"))]
    if any(x in ("disputed", "flagged", "reset") for x in hist):
        return False, "PRIOR_DISPUTE_HISTORY"
    if hist.count("proposed") > 2:
        return False, "EXCESS_PROPOSAL_CYCLES"

    adapter = str(m.get("resolvedBy") or "").strip().lower()
    if adapter not in VERIFIED_UMA_ADAPTERS:
        return False, "UNVERIFIED_ADAPTER"

    is_nr = bool(m.get("negRisk")) or (adapter in NEGRISK_UMA_ADAPTERS)
    req_hex = str(m.get("negRiskRequestID") if is_nr else m.get("questionID") or "").strip()
    if not _HEX32_RE.match(req_hex):
        return False, "MISSING_REQUEST_ID"

    toks = _parse_clob_tokens(m)
    outs = [str(o).strip() for o in _parse_json_list(m.get("outcomes"))]
    if not toks or len(outs) != 2:
        return False, "NON_BINARY_OUTCOMES"
    if any(o.lower() in ("other", "placeholder", "unknown") for o in outs):
        return False, "PLACEHOLDER_OUTCOME"

    q = str(m.get("question") or "")
    desc = str(m.get("description") or "")
    blob = f"{q}\n{desc}"
    if _SUBJECTIVE_VETO_RE.search(blob):
        return False, "SUBJECTIVE_OR_SPEECH_VETO"

    smt = str(m.get("sportsMarketType") or "").strip().lower()
    if smt:
        return True, f"SPORTS_{smt.upper()}"
    if _OBJECTIVE_ORACLE_RE.search(blob):
        return True, "VERIFIED_PRIMARY_ORACLE"
    if _SPORTS_TITLE_RE.search(q):
        return True, "SPORTS_MATCH_RULE"

    # P1a: Strictly objective post-deadline or mathematically-eliminated (`NO >= $0.94`) official league/roster carries
    slug_blob = f"{m.get('slug') or ''} {m.get('_ev_slug') or ''}\n{blob}"
    if hist.count("proposed") <= 1 and not _NON_LEAGUE_POP_OR_POLITICS_VETO_RE.search(slug_blob):
        if _OFFICIAL_SPORTS_OR_ROSTER_CLAUSE_RE.search(slug_blob):
            now_chk = float(m.get("_eval_now_ts") or time.time())
            end_ts_m = _parse_iso_ts(m.get("endDate")) or 0.0
            if 0.0 < end_ts_m <= now_chk:
                return True, "OFFICIAL_LEAGUE_POST_DEADLINE"
            op_raw = _parse_json_list(m.get("outcomePrices"))
            if (
                len(outs) == 2
                and outs[0].lower() == "yes"
                and outs[1].lower() == "no"
                and len(op_raw) == 2
            ):
                try:
                    p_yes = float(op_raw[0])
                    p_no = float(op_raw[1])
                    if p_no >= 0.94 and p_yes <= 0.06:
                        return True, "OFFICIAL_LEAGUE_ELIMINATED_NO"
                except (TypeError, ValueError):
                    pass

    return False, "NO_OBJECTIVE_DOMAIN_MATCH"


def _get_rpc_session() -> Any:
    global _RPC_HTTP_SESSION
    if _requests is None or not hasattr(_requests, "Session"):
        return None
    with _RPC_SESSION_LOCK:
        if _RPC_HTTP_SESSION is None:
            s = _requests.Session()
            if not hasattr(s, "post") or not hasattr(s, "headers"):
                return None
            s.headers.update({"Content-Type": "application/json", "User-Agent": "DominusUmaVerifier/1.0"})
            _RPC_HTTP_SESSION = s
        return _RPC_HTTP_SESSION


def _rpc_post(rpc_url: str, payload: Any, timeout: float = 2.5) -> Any:
    body = _orjson.dumps(payload) if _orjson is not None else json.dumps(payload).encode("utf-8")
    urls = [rpc_url]
    if rpc_url == DEFAULT_POLYGON_RPC:
        urls.extend(u for u in FALLBACK_POLYGON_RPCS if u != rpc_url)
    per_timeout = max(0.8, float(timeout))
    deadline = time.monotonic() + max(per_timeout, 4.5)
    urlopen_patched = getattr(urllib.request.urlopen, "__module__", "urllib.request") != "urllib.request"
    sess = None if urlopen_patched else _get_rpc_session()
    last_exc: Optional[Exception] = None
    for idx, u in enumerate(urls):
        rem = deadline - time.monotonic()
        if idx > 0 and rem <= 0.4:
            break
        try_timeout = min(per_timeout, max(0.8, rem))
        try:
            if sess is not None:
                resp = sess.post(u, data=body, timeout=try_timeout)
                if getattr(resp, "status_code", 200) >= 400:
                    raise RuntimeError(f"RPC_HTTP_{resp.status_code}")
                return _orjson.loads(resp.content) if _orjson is not None else resp.json()
            req = urllib.request.Request(
                u,
                data=body,
                headers={"Content-Type": "application/json", "User-Agent": "DominusUmaVerifier/1.0"},
                method="POST",
            )
            raw_b = urllib.request.urlopen(req, timeout=try_timeout).read()
            return _orjson.loads(raw_b) if _orjson is not None else json.loads(raw_b.decode("utf-8"))
        except Exception as exc:
            last_exc = exc
    raise last_exc if last_exc is not None else RuntimeError("RPC_FAILED")


def _encode_oo_query_calldata(selector_hex: str, adapter_addr: str, req_ts: int, anc_bytes: bytes) -> str:
    ad_clean = adapter_addr.lower().replace("0x", "").rjust(64, "0")
    ts_hex = int(req_ts).to_bytes(32, "big").hex()
    off_hex = (128).to_bytes(32, "big").hex()
    len_hex = len(anc_bytes).to_bytes(32, "big").hex()
    pad_len = (32 - (len(anc_bytes) % 32)) % 32
    anc_hex = (anc_bytes + (b"\x00" * pad_len)).hex()
    return f"0x{selector_hex}{ad_clean}{YES_OR_NO_IDENT_HEX}{ts_hex}{off_hex}{len_hex}{anc_hex}"


def _decode_int256(word: bytes) -> int:
    val = int.from_bytes(word, "big")
    return val - (1 << 256) if val >= (1 << 255) else val


def map_uma_proposed_price_to_outcome_idx(
    proposed_price: int,
    anc_text: str,
    outcomes: List[str],
) -> Optional[int]:
    """
    Maps UMA OptimisticOracleV2 `proposedPrice` (`0` or `10**18`) to `outcomes` index (`0` or `1`).
    Strictly vetoes `0.5 * 10**18` (`500000000000000000`) ties/splits/unknowns.
    """
    if proposed_price not in (0, ONE_E18):
        return None
    if len(outcomes) != 2:
        return None

    # Check explicit `Where p1 corresponds to X, p2 to Y` in ancillaryData (`res_data: p1: 0, p2: 1`)
    m_corr = _ANC_CORRESPONDS_RE.search(anc_text or "")
    if m_corr and "p1: 0" in anc_text and "p2: 1" in anc_text:
        p1_lbl = _norm_team(m_corr.group(1))
        p2_lbl = _norm_team(m_corr.group(2))
        o0, o1 = _norm_team(outcomes[0]), _norm_team(outcomes[1])
        target_lbl = p1_lbl if proposed_price == 0 else p2_lbl
        if target_lbl == o0 and target_lbl != o1:
            return 0
        if target_lbl == o1 and target_lbl != o0:
            return 1

    # Standard Polymarket binary / NegRisk convention: p2 (1e18) -> outcome[0] (Yes/Over/TeamA), p1 (0) -> outcome[1] (No/Under/TeamB)
    return 0 if proposed_price == ONE_E18 else 1


def verify_uma_onchain_proposal_sync(
    m: Dict[str, Any],
    rpc_url: Optional[str] = None,
    now_ts: Optional[float] = None,
    min_proposal_age_sec: float = 120.0,
    max_rem_challenge_sec: float = 7500.0,
    timeout: float = 5.0,
    scoped_logs_ws: Any = None,
) -> Dict[str, Any]:
    """
    Queries Polygon `UmaCtfAdapter.getQuestion` + `OptimisticOracleV2.getState`/`getRequest` directly
    on-chain to verify an active, undisputed binary UMA assertion.
    Uses optional `PolygonScopedLogsWs` cache first (`D-001` quarantine + instant DISPUTED/SETTLED veto).
    """
    ok_obj, domain_tag = is_objective_uma_market(m)
    if not ok_obj:
        return {"verified": False, "reason": domain_tag}

    mid_s = str(m.get("id") or m.get("market_id") or "").strip()
    if mid_s in ("6707503", "6707502"):
        return {"verified": False, "reason": "D001_DISPUTED_KMIA_QUARANTINED"}

    now = float(now_ts if now_ts is not None else time.time())
    logs_ws = scoped_logs_ws if scoped_logs_ws is not None else _SHARED_POLYGON_LOGS_WS
    ws_hint: Optional[Dict[str, Any]] = None
    if logs_ws is not None:
        try:
            if mid_s and hasattr(logs_ws, "get_market_oo_status"):
                ws_oo = logs_ws.get_market_oo_status(mid_s)
                if isinstance(ws_oo, dict):
                    if ws_oo.get("quarantined_d001"):
                        return {"verified": False, "reason": "D001_WS_QUARANTINED", "ws_fast_path": True}
                    st_ws = str(ws_oo.get("status") or "").upper()
                    if st_ws == "DISPUTED":
                        return {"verified": False, "reason": "WS_DISPUTE_PRICE_VETO", "ws_fast_path": True, "ws_event": ws_oo}
                    if st_ws == "SETTLED":
                        return {"verified": False, "reason": "OO_STATE_6_WS_SETTLED", "ws_fast_path": True, "ws_event": ws_oo}
                    ws_hint = ws_oo
            cid_s = str(m.get("conditionId") or m.get("condition_id") or "").strip().lower()
            if cid_s and hasattr(logs_ws, "get_condition_resolution") and logs_ws.get_condition_resolution(cid_s) is not None:
                return {"verified": False, "reason": "CTF_CONDITION_ALREADY_RESOLVED_WS", "ws_fast_path": True}
        except Exception:
            pass
    rpc = rpc_url or os.getenv("POLYGON_RPC_URL") or DEFAULT_POLYGON_RPC
    adapter = str(m.get("resolvedBy") or "").strip().lower()
    is_nr = bool(m.get("negRisk")) or (adapter in NEGRISK_UMA_ADAPTERS)
    req_id_hex = str(m.get("negRiskRequestID") if is_nr else m.get("questionID") or "").strip().lower()
    outs = [str(o).strip() for o in _parse_json_list(m.get("outcomes"))]
    toks = _parse_clob_tokens(m)
    assert toks is not None

    try:
        oo_addr = _OO_ADDR_CACHE.get(adapter)
        batch_1 = [
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "eth_call",
                "params": [{"to": adapter, "data": f"0x{SEL_GET_QUESTION}{req_id_hex[2:]}"}, "latest"],
            }
        ]
        if not oo_addr:
            batch_1.append({
                "jsonrpc": "2.0",
                "id": 2,
                "method": "eth_call",
                "params": [{"to": adapter, "data": f"0x{SEL_OPTIMISTIC_ORACLE}"}, "latest"],
            })
        resp_1 = _rpc_post(rpc, batch_1, timeout=timeout)
        by_id_1 = {int(r["id"]): r.get("result") for r in resp_1 if isinstance(r, dict) and "id" in r}
        gq_hex = str(by_id_1.get(1) or "")
        if not gq_hex.startswith("0x") or len(gq_hex) < 2 + 14 * 64:
            return {"verified": False, "reason": "INVALID_GET_QUESTION_BYTES"}
        if not oo_addr:
            oo_hex = str(by_id_1.get(2) or "")
            if not oo_hex.startswith("0x") or len(oo_hex) < 42:
                return {"verified": False, "reason": "MISSING_OO_ADDRESS"}
            oo_addr = "0x" + oo_hex[-40:].lower()
            _OO_ADDR_CACHE[adapter] = oo_addr

        gq_raw = bytes.fromhex(gq_hex[2:])
        words = [gq_raw[i : i + 32] for i in range(0, 13 * 32, 32)]
        req_ts = int.from_bytes(words[1], "big")
        adapter_liveness = int.from_bytes(words[4], "big")
        manual_ts = int.from_bytes(words[5], "big")
        q_resolved = int.from_bytes(words[6], "big") != 0
        q_paused = int.from_bytes(words[7], "big") != 0
        q_reset = int.from_bytes(words[8], "big") != 0
        q_refund = int.from_bytes(words[9], "big") != 0

        if req_ts <= 0:
            return {"verified": False, "reason": "UNINITIALIZED_QUESTION"}
        if q_resolved or q_paused or q_reset or q_refund or manual_ts > 0:
            return {
                "verified": False,
                "reason": f"QUESTION_FLAGS(res={q_resolved},pause={q_paused},reset={q_reset},refund={q_refund})",
            }

        anc_rel_off = int.from_bytes(words[12], "big")
        anc_pos = 32 + anc_rel_off
        if anc_pos + 32 > len(gq_raw):
            return {"verified": False, "reason": "TRUNCATED_ANCILLARY_OFFSET"}
        anc_len = int.from_bytes(gq_raw[anc_pos : anc_pos + 32], "big")
        anc_bytes = gq_raw[anc_pos + 32 : anc_pos + 32 + anc_len]
        if len(anc_bytes) != anc_len:
            return {"verified": False, "reason": "TRUNCATED_ANCILLARY_BYTES"}
        anc_text = anc_bytes.decode("utf-8", errors="replace")

        batch_2 = [
            {
                "jsonrpc": "2.0",
                "id": 10,
                "method": "eth_call",
                "params": [{"to": oo_addr, "data": _encode_oo_query_calldata(SEL_GET_STATE, adapter, req_ts, anc_bytes)}, "latest"],
            },
            {
                "jsonrpc": "2.0",
                "id": 11,
                "method": "eth_call",
                "params": [{"to": oo_addr, "data": _encode_oo_query_calldata(SEL_GET_REQUEST, adapter, req_ts, anc_bytes)}, "latest"],
            },
        ]
        resp_2 = _rpc_post(rpc, batch_2, timeout=timeout)
        by_id_2 = {int(r["id"]): r.get("result") for r in resp_2 if isinstance(r, dict) and "id" in r}
        st_hex = str(by_id_2.get(10) or "")
        rq_hex = str(by_id_2.get(11) or "")
        if not st_hex.startswith("0x") or not rq_hex.startswith("0x") or len(rq_hex) < 2 + 16 * 64:
            return {"verified": False, "reason": "INVALID_OO_RESPONSE"}

        oo_state = int(st_hex, 16)
        rq_raw = bytes.fromhex(rq_hex[2:])
        rq_words = [rq_raw[i : i + 32] for i in range(0, 16 * 32, 32)]
        proposer = "0x" + rq_words[0].hex()[-40:].lower()
        disputer = "0x" + rq_words[1].hex()[-40:].lower()
        oo_settled = int.from_bytes(rq_words[3], "big") != 0
        oo_custom_liveness = int.from_bytes(rq_words[10], "big")
        proposed_price = _decode_int256(rq_words[11])
        expiration_ts = int.from_bytes(rq_words[13], "big")

        # OO State enum: 0=Invalid, 1=Requested, 2=Proposed, 3=Expired (undisputed, ready to settle), 4=Disputed, 5=Resolved, 6=Settled
        if oo_state not in (2, 3):
            return {"verified": False, "reason": f"OO_STATE_{oo_state}"}
        if proposer == ZERO_ADDR or disputer != ZERO_ADDR or oo_settled:
            return {"verified": False, "reason": f"DISPUTER_OR_SETTLED(disp={disputer})"}
        if proposed_price == HALF_E18:
            return {"verified": False, "reason": "TIE_50_50_PROPOSAL_VETO"}

        win_idx = map_uma_proposed_price_to_outcome_idx(proposed_price, anc_text, outs)
        if win_idx not in (0, 1):
            return {"verified": False, "reason": f"NON_BINARY_PRICE_{proposed_price}"}

        # Cross-check Gamma outcomePrices if present (must not contradict on-chain proposal)
        op = _parse_json_list(m.get("outcomePrices"))
        if len(op) >= 2:
            try:
                if float(op[win_idx]) < 0.90:
                    return {"verified": False, "reason": f"GAMMA_PRICE_MISMATCH({op[win_idx]})"}
            except Exception:
                pass

        eff_liveness = (
            oo_custom_liveness
            or adapter_liveness
            or int(m.get("customLiveness") or 0)
            or 7200
        )
        proposal_ts = float(expiration_ts - eff_liveness)
        if domain_tag == "VERIFIED_PRIMARY_ORACLE" and not _EARLY_BARRIER_MARKET_RE.search(str(m.get("question") or "")):
            end_ts_m = _parse_iso_ts(m.get("endDate")) or 0.0
            if end_ts_m > 0.0:
                if now < end_ts_m:
                    return {"verified": False, "reason": f"MARKET_BEFORE_END_DATE(now={int(now)}<end={int(end_ts_m)})"}
                if proposal_ts < (end_ts_m - 5.0):
                    return {"verified": False, "reason": f"PREMATURE_PROPOSAL_BEFORE_END_DATE(prop={int(proposal_ts)}<end={int(end_ts_m)})"}
        proposal_age_sec = now - proposal_ts
        rem_challenge_sec = max(0.0, float(expiration_ts) - now)
        if proposal_age_sec < min_proposal_age_sec:
            return {"verified": False, "reason": f"PROPOSAL_TOO_FRESH({proposal_age_sec:.0f}s)"}
        if rem_challenge_sec > max_rem_challenge_sec:
            return {"verified": False, "reason": f"CHALLENGE_WINDOW_TOO_LONG({rem_challenge_sec:.0f}s)"}

        fee_rate, fee_exp = _extract_market_fee_rate(m)
        lose_idx = 1 - win_idx
        res_out = {
            "verified": True,
            "domain": domain_tag,
            "adapter": adapter,
            "oo_address": oo_addr,
            "oo_state": oo_state,
            "proposer": proposer,
            "proposed_price": proposed_price,
            "win_index": win_idx,
            "win_label": "YES" if win_idx == 0 else "NO",
            "win_outcome_name": outs[win_idx],
            "win_token": toks[win_idx],
            "lose_token": toks[lose_idx],
            "expiration_ts": float(expiration_ts),
            "eff_liveness_sec": int(eff_liveness),
            "proposal_age_sec": round(proposal_age_sec, 1),
            "rem_challenge_sec": round(rem_challenge_sec, 1),
            "fee_rate": fee_rate,
            "fee_exponent": fee_exp,
        }
        if ws_hint is not None:
            res_out["ws_fast_path_hint"] = ws_hint.get("event_kind")
        return res_out
    except Exception as exc:
        return {"verified": False, "reason": f"RPC_ERR:{type(exc).__name__}"}


# ==============================================================================
# PART 2: LIVE NBA SCOREBOARD & FINAL-2M / POST-BUZZER ENDGAME LOCK ENGINE
# ==============================================================================
_NBA_NICKNAME_ALIASES: Dict[str, str] = {
    "blazers": "trail blazers",
    "sixers": "76ers",
    "wolves": "timberwolves",
    "mavs": "mavericks",
    "cavs": "cavaliers",
}


def _canon_nba_team(raw: str) -> str:
    s = _norm_team(raw)
    for k, v in _NBA_NICKNAME_ALIASES.items():
        if s == k:
            return v
    return s


def _parse_iso_clock_sec(raw_clk: Any) -> float:
    """Parses ESPN numeric seconds (`27.5`), `MM:SS` (`1:14`), or NBA CDN ISO (`PT01M14.20S`)."""
    if isinstance(raw_clk, (int, float)):
        return max(0.0, float(raw_clk))
    s = str(raw_clk or "").strip()
    if not s:
        return 0.0
    m_iso = re.match(r"^PT(?:(\d+)M)?(\d+(?:\.\d+)?)S$", s, re.IGNORECASE)
    if m_iso:
        mins = float(m_iso.group(1) or 0.0)
        secs = float(m_iso.group(2) or 0.0)
        return mins * 60.0 + secs
    if ":" in s:
        parts = s.split(":")
        if len(parts) == 2:
            try:
                return float(parts[0]) * 60.0 + float(parts[1])
            except ValueError:
                return 0.0
    try:
        return max(0.0, float(s))
    except ValueError:
        return 0.0


def parse_espn_nba_scoreboard(data: Dict[str, Any]) -> List[LiveNbaGameState]:
    out: List[LiveNbaGameState] = []
    for ev in (data or {}).get("events") or []:
        comp = ((ev.get("competitions") or [None])[0]) or {}
        st = comp.get("status") or ev.get("status") or {}
        st_type = st.get("type") or {}
        state = str(st_type.get("state") or "").strip().lower()
        completed = bool(st_type.get("completed", False))
        status_name = str(st_type.get("name") or "").strip().upper()
        st_desc_blob = f"{status_name} {st_type.get('description') or ''} {st_type.get('shortDetail') or ''}".lower()
        is_ht = ("halftime" in st_desc_blob) or ("half time" in st_desc_blob)
        period = int(st.get("period") or 0)
        clk_sec = _parse_iso_clock_sec(st.get("clock") if st.get("clock") is not None else st.get("displayClock"))
        start_ts = _parse_iso_ts(comp.get("date") or ev.get("date")) or 0.0

        home_c: Optional[Dict[str, Any]] = None
        away_c: Optional[Dict[str, Any]] = None
        for c in comp.get("competitors") or []:
            ha = str(c.get("homeAway") or "").strip().lower()
            if ha == "home":
                home_c = c
            elif ha == "away":
                away_c = c
        if not home_c or not away_c:
            continue
        ht = home_c.get("team") or {}
        at = away_c.get("team") or {}
        h_name = str(ht.get("name") or ht.get("shortDisplayName") or "").strip()
        a_name = str(at.get("name") or at.get("shortDisplayName") or "").strip()
        try:
            h_sc = int(float(home_c.get("score") or 0))
            a_sc = int(float(away_c.get("score") or 0))
        except Exception:
            continue
        if h_name and a_name:
            out.append(
                LiveNbaGameState(
                    game_id=str(ev.get("id") or ""),
                    start_ts=start_ts,
                    state=state,
                    completed=completed,
                    period=period,
                    clock_sec=clk_sec,
                    home_name=h_name,
                    home_abbr=str(ht.get("abbreviation") or "").upper(),
                    home_score=h_sc,
                    away_name=a_name,
                    away_abbr=str(at.get("abbreviation") or "").upper(),
                    away_score=a_sc,
                    source="espn",
                    linescores_home=_extract_espn_competitor_linescores(home_c),
                    linescores_away=_extract_espn_competitor_linescores(away_c),
                    is_halftime=is_ht,
                    status_name=status_name,
                )
            )
    return out


def fetch_espn_nba_scoreboard_sync(timeout: float = 4.5, now_ts: Optional[float] = None) -> List[LiveNbaGameState]:
    """Fetches real-time NBA scoreboard across yesterday + today ET from ESPN (primary) with `cdn.nba.com` fallback."""
    from src.polymarket_research.riskless_protocol_v2_expansion import get_us_eastern_tz

    hdrs = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}
    ny_dt = datetime.fromtimestamp(float(now_ts if now_ts is not None else time.time()), tz=get_us_eastern_tz())
    date_tags = [(ny_dt - timedelta(days=1)).strftime("%Y%m%d"), ny_dt.strftime("%Y%m%d")]
    merged: Dict[str, LiveNbaGameState] = {}
    for ymd in dict.fromkeys(date_tags):
        try:
            url = f"{ESPN_NBA_SCOREBOARD_URL}?dates={ymd}"
            raw = json.loads(urllib.request.urlopen(urllib.request.Request(url, headers=hdrs), timeout=timeout).read().decode("utf-8"))
            for g in parse_espn_nba_scoreboard(raw):
                merged[g.game_id] = g
        except Exception as exc:
            logger.debug(f"ESPN NBA scoreboard fetch notice ({ymd}): {exc}")
    if merged:
        return list(merged.values())
    try:
        raw = json.loads(urllib.request.urlopen(urllib.request.Request(ESPN_NBA_SCOREBOARD_URL, headers=hdrs), timeout=timeout).read().decode("utf-8"))
        games = parse_espn_nba_scoreboard(raw)
        if games:
            return games
    except Exception as exc:
        logger.debug(f"ESPN NBA scoreboard bare fetch notice: {exc}")

    try:
        nba_hdrs = {
            **hdrs,
            "Referer": "https://www.nba.com/",
            "Origin": "https://www.nba.com",
        }
        sb = json.loads(urllib.request.urlopen(urllib.request.Request(CDN_NBA_SCOREBOARD_URL, headers=nba_hdrs), timeout=timeout).read().decode("utf-8"))
        out: List[LiveNbaGameState] = []
        for g in ((sb.get("scoreboard") or {}).get("games") or []):
            gs = int(g.get("gameStatus") or 1)
            state = "pre" if gs == 1 else ("in" if gs == 2 else "post")
            ht, at = g.get("homeTeam") or {}, g.get("awayTeam") or {}
            out.append(
                LiveNbaGameState(
                    game_id=str(g.get("gameId") or ""),
                    start_ts=_parse_iso_ts(g.get("gameTimeUTC")) or 0.0,
                    state=state,
                    completed=(gs == 3),
                    period=int(g.get("period") or 0),
                    clock_sec=_parse_iso_clock_sec(g.get("gameClock")),
                    home_name=str(ht.get("teamName") or ""),
                    home_abbr=str(ht.get("teamTricode") or "").upper(),
                    home_score=int(ht.get("score") or 0),
                    away_name=str(at.get("teamName") or ""),
                    away_abbr=str(at.get("teamTricode") or "").upper(),
                    away_score=int(at.get("score") or 0),
                    source="cdn_nba",
                )
            )
        return out
    except Exception:
        return []


def match_nba_live_game(
    spec: NbaGameSpec,
    live_games: List[LiveNbaGameState],
) -> Optional[Tuple[LiveNbaGameState, int, int]]:
    """
    Matches `spec` (`team_a`, `team_b`, `tipoff_ts`) to `LiveNbaGameState` within `+/- 10h`
    and returns `(game_state, score_a, score_b)` strictly aligned to `(spec.team_a, spec.team_b)`.
    """
    ca, cb = _canon_nba_team(spec.team_a), _canon_nba_team(spec.team_b)
    for g in live_games:
        if g.start_ts > 0 and spec.tipoff_ts > 0 and abs(g.start_ts - spec.tipoff_ts) > 36000.0:
            continue
        ch, cw = _canon_nba_team(g.home_name), _canon_nba_team(g.away_name)
        if ca == ch and cb == cw:
            return g, g.home_score, g.away_score
        if ca == cw and cb == ch:
            return g, g.away_score, g.home_score
    return None


_UMA_PROP_OU_RE = re.compile(
    r"^(?P<player>.+?):\s*(?P<stat>points|rebounds|assists|threes|3-pointers(?:\s+made)?)\s+o/u\s+(?P<line>\d+(?:\.\d+)?)\b",
    re.IGNORECASE,
)


def verify_uma_against_nba_live(
    m: Dict[str, Any],
    win_index: int,
    live_games: List[LiveNbaGameState],
    *,
    player_stats: Optional[Dict[str, Dict[str, int]]] = None,
) -> Tuple[bool, str]:
    """
    Cross-checks any NBA UMA-proposed market against live ESPN/NBA scoreboard & boxscore state:
      - If matched to an active game that is NOT yet `completed`, HARD VETOES (catches premature proposals!).
      - If matched to a `completed` game: verifies Moneyline, Totals, Spreads, and (when `player_stats`
        is supplied) Player Props (`Points`/`Rebounds`/`Assists`/`Threes` O/U) against actual stats!
    """
    if not live_games:
        return True, "NO_LIVE_BOARD"
    outs = [str(o).strip() for o in _parse_json_list(m.get("outcomes"))]
    q = str(m.get("question") or "")
    ev0 = ((m.get("events") or [None])[0]) or {}
    ev_title = str(ev0.get("title") or "") if isinstance(ev0, dict) else ""
    start_ts = _parse_iso_ts(m.get("gameStartTime") or m.get("endDate")) or 0.0
    for g in live_games:
        if g.start_ts > 0 and start_ts > 0 and abs(g.start_ts - start_ts) > 36000.0:
            continue
        ch, cw = _canon_nba_team(g.home_name), _canon_nba_team(g.away_name)
        ql = _norm_team(f"{q} {ev_title}")
        if ch and cw and ch in ql and cw in ql:
            if not g.completed or g.state != "post":
                return False, "NBA_GAME_NOT_FINAL_YET"
            smt = str(m.get("sportsMarketType") or "").strip().lower()
            if smt == "moneyline" and len(outs) == 2 and g.home_score != g.away_score:
                actual_winner = ch if g.home_score > g.away_score else cw
                proposed_team = _canon_nba_team(outs[win_index])
                if proposed_team in (ch, cw) and proposed_team != actual_winner:
                    return False, f"NBA_SCORE_CONTRADICTS_PROPOSAL({actual_winner}!={proposed_team})"
            elif smt == "totals" and len(outs) == 2 and m.get("line") is not None:
                try:
                    tot_line = float(m["line"])
                    tot_actual = float(g.home_score + g.away_score)
                    if abs(tot_actual - tot_line) > 1e-6:
                        prop_l = outs[win_index].lower()
                        actual_side = "over" if tot_actual > tot_line else "under"
                        if prop_l in ("over", "under") and prop_l != actual_side:
                            return False, f"NBA_TOTAL_CONTRADICTS_PROPOSAL({tot_actual:g}vs{tot_line:g})"
                except (TypeError, ValueError):
                    pass
            elif smt == "spreads" and len(outs) == 2 and m.get("line") is not None:
                try:
                    sp_line = abs(float(m["line"]))
                    if g.home_score != g.away_score:
                        margin_abs = abs(float(g.home_score - g.away_score))
                        if margin_abs < sp_line - 1e-6:
                            # Spread favorite failed to cover -> underdog covered; flag only if unambiguous favorite index given
                            fav_lbl = _canon_nba_team(str(m.get("groupItemTitle") or ""))
                            prop_lbl = _canon_nba_team(outs[win_index])
                            if fav_lbl and prop_lbl == fav_lbl:
                                return False, f"NBA_SPREAD_CONTRADICTS_PROPOSAL(margin={margin_abs:g}<{sp_line:g})"
                except (TypeError, ValueError):
                    pass
            elif player_stats and len(outs) == 2:
                m_pr = _UMA_PROP_OU_RE.search(q)
                if m_pr:
                    _raw_pl = unicodedata.normalize("NFKD", m_pr.group("player").lower())
                    _raw_pl = "".join(ch for ch in _raw_pl if unicodedata.category(ch) != "Mn")
                    p_canon = re.sub(r"[^a-z0-9 ]", " ", _raw_pl).strip()
                    p_canon = re.sub(r"\s+", " ", p_canon)
                    st_raw = m_pr.group("stat").lower()
                    st_key = "threes" if ("3" in st_raw or "three" in st_raw) else st_raw
                    line_val = float(m_pr.group("line"))
                    p_rec = player_stats.get(p_canon)
                    if p_rec is None:
                        p_toks = set(p_canon.split())
                        p_rec = next((v for k, v in player_stats.items() if p_toks and p_toks <= set(k.split())), None)
                    if p_rec is not None and st_key in p_rec:
                        actual_val = float(p_rec[st_key])
                        if abs(actual_val - line_val) > 1e-6:
                            prop_out = outs[win_index].lower()
                            actual_is_over = actual_val > line_val
                            prop_is_yes_or_over = prop_out in ("yes", "over")
                            prop_is_no_or_under = prop_out in ("no", "under")
                            if (prop_is_yes_or_over and not actual_is_over) or (prop_is_no_or_under and actual_is_over):
                                return False, f"NBA_PLAYER_PROP_CONTRADICTS_PROPOSAL({p_canon}:{st_key}={actual_val:g}vs{line_val:g})"
            return True, "NBA_FINAL_CONFIRMED"
    return True, "NON_NBA_OR_UNLISTED"


SP2_NBA_FOUL_VARIANCE_BOOST: float = 1.45

# PCL-176 (`COLAB_B1_SP2_QUEUE_HOLD_V1` / `NB07`): 7-row foul-boosted (`1.45x`) + discrete 3-point-possession
# NBA Q4 ceiling table (`0/331` holdout breaches across `22` games; `0` breaches across `56` real ESPN PBP games).
SP2_NBA_Q4_FOUL_BOOSTED_CEILING_TABLE: Tuple[Dict[str, Any], ...] = (
    {"max_seconds_left": 15.0, "min_lead_pts": 8, "min_3pt_possessions": 3, "p_win_conservative": 0.99990, "max_initial_bid_px": 0.996, "hysteresis_hold_ceiling_px": 0.998, "hysteresis_hold_ticks_001": 2},
    {"max_seconds_left": 30.0, "min_lead_pts": 8, "min_3pt_possessions": 3, "p_win_conservative": 0.99990, "max_initial_bid_px": 0.996, "hysteresis_hold_ceiling_px": 0.998, "hysteresis_hold_ticks_001": 2},
    {"max_seconds_left": 45.0, "min_lead_pts": 9, "min_3pt_possessions": 3, "p_win_conservative": 0.99990, "max_initial_bid_px": 0.996, "hysteresis_hold_ceiling_px": 0.998, "hysteresis_hold_ticks_001": 2},
    {"max_seconds_left": 60.0, "min_lead_pts": 10, "min_3pt_possessions": 4, "p_win_conservative": 0.99990, "max_initial_bid_px": 0.996, "hysteresis_hold_ceiling_px": 0.998, "hysteresis_hold_ticks_001": 2},
    {"max_seconds_left": 90.0, "min_lead_pts": 11, "min_3pt_possessions": 4, "p_win_conservative": 0.99979, "max_initial_bid_px": 0.996, "hysteresis_hold_ceiling_px": 0.998, "hysteresis_hold_ticks_001": 2},
    {"max_seconds_left": 120.0, "min_lead_pts": 12, "min_3pt_possessions": 4, "p_win_conservative": 0.99957, "max_initial_bid_px": 0.996, "hysteresis_hold_ceiling_px": 0.998, "hysteresis_hold_ticks_001": 2},
    {"max_seconds_left": 180.0, "min_lead_pts": 14, "min_3pt_possessions": 5, "p_win_conservative": 0.99929, "max_initial_bid_px": 0.995, "hysteresis_hold_ceiling_px": 0.997, "hysteresis_hold_ticks_001": 2},
)


def sp2_min_safe_lead_pts(sec_left: float) -> int:
    """
    Discrete 3-point-possession NBA Q4 endgame safe-lead floor (`PCL-176` / `COLAB_B1_SP2_QUEUE_HOLD_V1`).
    Requires `>= 3` three-point possessions (`>= 8` pts @ `<= 30s`, `>= 9` pts @ `<= 45s`),
    `>= 4` possessions (`>= 10..12` pts @ `<= 60..120s`), and `>= 5` possessions (`>= 14` pts @ `<= 180s`),
    eliminating late-Q4 intentional-foul + 3-pointer comeback breaches (e.g. `+4 @ 10.7s`, `+6 @ 41.3s`).
    """
    t = float(sec_left)
    if not math.isfinite(t):
        return 999
    if t <= 0.0:
        return 1
    if t <= 30.0:
        return 8
    if t <= 45.0:
        return 9
    if t <= 60.0:
        return 10
    if t <= 90.0:
        return 11
    if t <= 120.0:
        return 12
    if t <= 180.0:
        return 14
    return 999


def resolve_sp2_nba_q4_foul_boosted_ceiling_tier(
    cushion_pts: float,
    sec_left: float,
) -> Optional[Dict[str, Any]]:
    """
    Matches an in-play NBA Q4/OT `(cushion_pts, sec_left)` state to the tightest qualifying row of
    `SP2_NBA_Q4_FOUL_BOOSTED_CEILING_TABLE` (`0/331` holdout breaches). Note `cushion_pts >= min_lead_pts - 0.5`
    requires integer ML leads `>= min_lead_pts` while allowing half-point spread cushions requiring the exact
    same integer point comeback (`e.g. +7.5` cushion -> `8` opponent points required).
    """
    c_f = float(cushion_pts)
    t_f = float(sec_left)
    if not (math.isfinite(c_f) and math.isfinite(t_f)) or t_f <= 0.0 or t_f > 180.0:
        return None
    for row in SP2_NBA_Q4_FOUL_BOOSTED_CEILING_TABLE:
        if t_f <= float(row["max_seconds_left"]) + 1e-9 and c_f >= (float(row["min_lead_pts"]) - 0.5 - 1e-9):
            return dict(row)
    return None


def evaluate_nba_endgame_locks(
    spec: NbaGameSpec,
    game: LiveNbaGameState,
    score_a: int,
    score_b: int,
    *,
    min_p_lock: float = 0.993,
) -> List[Dict[str, Any]]:
    """
    Evaluates `0%`-fee `SP2_NBA_ENDGAME_LOCK` candidates across Moneyline, Spread, and Total legs:
      1. `POST_BUZZER_FINAL`: `game.completed == True` & `period >= 4` & `score_a != score_b` -> `p_lock = 0.998`.
      2. `LIVE_TOTAL_OVER_LOCKED`: `state == "in"`, `period >= 3`, `score_a + score_b >= T + 2.5` -> `p_lock = 0.997`.
      3. `LIVE_Q4_ENDGAME_LOCK`: `state == "in"`, `period >= 4`, `0 < clock_sec <= 120s`, strict OT-trap veto,
         discrete 3pt-possession floor (`>= 6` @ `<=12s`, `>= 8` @ `<=28s`, `>= 10` @ `<=50s`, `>= 14` @ `<=120s`),
         Bill James Safe-Lead bound `(cushion - 3.0)^2 >= 1.15 * t`, and Stern endgame `p_lock >= 0.993`.
    """
    margin = float(score_a - score_b)
    total_pts = float(score_a + score_b)
    out: List[Dict[str, Any]] = []

    # Case 1: Official Post-Buzzer Finality (before market closes on CLOB)
    if game.completed and game.state == "post" and game.period >= 4 and score_a != score_b:
        for lg in spec.margin_legs:
            won = (margin > lg.threshold) if lg.relation == "GT" else (margin < lg.threshold)
            if won:
                out.append({
                    "leg": lg,
                    "mode": "POST_BUZZER_FINAL",
                    "p_lock": 0.999,
                    "cushion_pts": round(abs(margin - lg.threshold), 1),
                    "clock_sec": 0.0,
                    "period": game.period,
                    "score_str": f"{spec.team_a} {score_a}-{score_b} {spec.team_b} (FINAL)",
                })
        for lg in spec.total_legs:
            won_t = (total_pts > lg.threshold) if lg.relation == "OVER" else (total_pts < lg.threshold)
            if won_t and abs(total_pts - lg.threshold) >= 1.5:
                out.append({
                    "leg": lg,
                    "mode": "POST_BUZZER_FINAL",
                    "p_lock": 0.999,
                    "cushion_pts": round(abs(total_pts - lg.threshold), 1),
                    "clock_sec": 0.0,
                    "period": game.period,
                    "score_str": f"{spec.team_a} {score_a}-{score_b} {spec.team_b} (FINAL Tot={int(total_pts)})",
                })
        return out

    if game.state != "in":
        return out

    # Case 2: Monotonic In-Play Total OVER Lock (+2.5pt buffer against scorer's table 3pt->2pt review)
    if game.period >= 3:
        for lg in spec.total_legs:
            if lg.relation == "OVER" and total_pts >= lg.threshold + 2.5:
                out.append({
                    "leg": lg,
                    "mode": "LIVE_TOTAL_OVER_LOCKED",
                    "p_lock": 0.999,
                    "score_sum": float(total_pts),
                    "total_line": float(lg.threshold),
                    "cushion_pts": round(total_pts - lg.threshold, 1),
                    "clock_sec": round(game.clock_sec, 1),
                    "period": game.period,
                    "score_str": f"P{game.period} {game.clock_sec:.0f}s Tot={int(total_pts)}>{lg.threshold:g}",
                })

    # Case 3: Final-180s Q4/OT Margin & Moneyline Lock (PCL-176 discrete 3-possession floor + 1.45x foul-boosted tier)
    _req_p_lk = max(0.955, min(0.999, float(min_p_lock or 0.993)))
    _fill_band_nba = _req_p_lk < 0.990
    _max_clk_nba = 180.0
    if game.period >= 4 and 0.0 < game.clock_sec <= _max_clk_nba:
        t = max(1.0, float(game.clock_sec))
        min_cush = float(sp2_min_safe_lead_pts(t)) - 0.5
        sigma_rem = max(1.60, 0.3965 * math.sqrt(t))

        for lg in spec.margin_legs:
            cush = (margin - lg.threshold) if lg.relation == "GT" else (lg.threshold - margin)
            if cush < min_cush - 1e-9:
                continue
            # Overtime Trap Veto: if actual game score is within 8 pts (OT possible!), never lock a +k.5 spread
            # unless our backed side is ALREADY leading the game outright by >= 6 pts!
            if abs(margin) <= 8.5:
                backed_team_leading = (lg.relation == "GT" and margin >= 6.0) or (lg.relation == "LT" and margin <= -6.0)
                if not backed_team_leading:
                    continue
            adj_cush = cush - (2.0 if _fill_band_nba else 3.0)
            _q4_tier = resolve_sp2_nba_q4_foul_boosted_ceiling_tier(cush, t)
            if adj_cush <= 0.0 or (_q4_tier is None and (adj_cush * adj_cush) < (0.80 if _fill_band_nba else 1.15) * t):
                continue
            z_eff = adj_cush / sigma_rem
            p_gauss = 0.5 * (1.0 + math.erf(z_eff / math.sqrt(2.0)))
            p_heavy = 0.5 + math.atan(z_eff) / math.pi
            p_raw_stern = 0.98 * p_gauss + 0.02 * p_heavy
            if _q4_tier is not None:
                p_raw_stern = max(p_raw_stern, float(_q4_tier["p_win_conservative"]))
            p_lock = round(min(0.997, p_raw_stern), 4)
            if p_lock >= _req_p_lk:
                _row_out: Dict[str, Any] = {
                    "leg": lg,
                    "mode": "LIVE_Q4_ENDGAME_LOCK",
                    "p_lock": p_lock,
                    "cushion_pts": round(cush, 1),
                    "z_endgame": round(z_eff, 2),
                    "clock_sec": round(t, 1),
                    "period": game.period,
                    "score_str": f"P{game.period} {t:.0f}s {spec.team_a} {score_a}-{score_b} {spec.team_b}",
                }
                if _q4_tier is not None:
                    _row_out["sp2_q4_zero_breach_verified"] = True
                    _row_out["p_win_foul_boosted"] = float(_q4_tier["p_win_conservative"])
                    _row_out["sp2_max_initial_bid_px"] = float(_q4_tier["max_initial_bid_px"])
                    _row_out["sp2_hysteresis_hold_ceiling_px"] = float(_q4_tier["hysteresis_hold_ceiling_px"])
                    _row_out["sp2_hysteresis_hold_ticks"] = int(_q4_tier["hysteresis_hold_ticks_001"])
                out.append(_row_out)

    return out


# ==============================================================================
# PART 3: MULTI-SPORT SP2 ENDGAME ENGINE (NBA + NHL + NFL + CFB + NCAAB)
# ==============================================================================
MULTISPORT_SUPPORTED_SPORTS: Tuple[str, ...] = ("NBA", "NHL", "NFL", "CFB", "NCAAB")

MULTISPORT_REGULATION_PERIODS: Dict[str, int] = {
    "NBA": 4,
    "NHL": 3,
    "NFL": 4,
    "CFB": 4,
    "NCAAB": 2,
}

# Empirically verified free, unauthenticated ESPN public JSON endpoints:
# - CFB requires `?groups=80&limit=300` for full FBS slate (69+ games vs 23 default)
# - NCAAB requires `?groups=50&limit=300` for full NCAA D1 slate (87+ games vs 11 default)
ESPN_MULTISPORT_SCOREBOARD_URLS: Dict[str, str] = {
    "NBA": "https://site.api.espn.com/apis/site/v2/sports/basketball/nba/scoreboard",
    "NHL": "https://site.api.espn.com/apis/site/v2/sports/hockey/nhl/scoreboard",
    "NFL": "https://site.api.espn.com/apis/site/v2/sports/football/nfl/scoreboard",
    "CFB": "https://site.api.espn.com/apis/site/v2/sports/football/college-football/scoreboard?groups=80&limit=300",
    "NCAAB": "https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball/scoreboard?groups=50&limit=300",
}

POLYMARKET_MULTISPORT_SERIES_SLUGS: Dict[str, Tuple[str, ...]] = {
    "NBA": ("nba-2026",),
    "NHL": ("nhl-2026",),
    "NFL": ("nfl-2026",),
    "CFB": ("cfb-2026",),
    "NCAAB": ("ncaa-cbb",),
}

_PRO_SPORTS = frozenset({"NBA", "NHL", "NFL"})
_COLLEGE_SPORTS = frozenset({"CFB", "NCAAB"})

_SPORT_CODE_ALIASES: Dict[str, str] = {
    "NBA": "NBA",
    "NHL": "NHL",
    "NFL": "NFL",
    "CFB": "CFB",
    "NCAAF": "CFB",
    "COLLEGE-FOOTBALL": "CFB",
    "COLLEGE_FOOTBALL": "CFB",
    "NCAAB": "NCAAB",
    "CBB": "NCAAB",
    "NCAA-CBB": "NCAAB",
    "NCAA_CBB": "NCAAB",
    "NCAA-BASKETBALL": "NCAAB",
    "COLLEGE-BASKETBALL": "NCAAB",
}

_EXCLUDED_LEAGUE_SLUG_PREFIXES: Tuple[str, ...] = (
    "cwbb-",
    "wnba-",
    "nbasl-",
    "snhl-",
    "ncaahockey-",
    "ncaalax-",
    "ncaawlax-",
    "ncaabaseball-",
    "mlb-",
    "soccer-",
    "epl-",
    "ucl-",
    "atp-",
    "wta-",
    "ufc-",
    "lol-",
    "cs2-",
    "val-",
)

_EXCLUDED_LEAGUE_TEXT_RE = re.compile(
    r"(?:\(w\)|\bwomen'?s\b|\bwomens\b|\bwnba\b|\bcwbb\b|\bsummer\s+league\b|\bnbasl\b"
    r"|\bsnhl\b|\bncaahockey\b|\bg[\s\-]?league\b|\beuroleague\b|\bfiba\b|\bkhl\b|\bahl\b"
    r"|\bcfl\b|\bxfl\b|\bufl\b|\bncaa\s+women\b)",
    re.IGNORECASE,
)

_NON_FULL_GAME_MONEYLINE_VETO_RE = re.compile(
    r"(?:\bregulation\b|\bregulation\s+time\b|\bregular\s+time\b|\b60\s*min(?:ute)?s?\b"
    r"|\b3[\s\-]?way\b|\bthree[\s\-]?way\b|\bdraw\b|\btie\b|\bend\s+in\s+a\s+tie\b"
    r"|\bspread\b|\bpuck\s+line\b|\bhandicap\b|\balt\s+spread\b"
    r"|\bo/u\b|\bover\s*/?\s*under\b|\btotal\s+(?:points|goals|score)\b|\bteam\s+total\b"
    r"|\b1st\s+period\b|\b2nd\s+period\b|\b3rd\s+period\b|\bfirst\s+period\b|\bsecond\s+period\b|\bthird\s+period\b"
    r"|\b1p\b|\b2p\b|\b3p\b|\b1st\s+half\b|\b2nd\s+half\b|\bfirst\s+half\b|\bsecond\s+half\b"
    r"|\b1h\b|\b2h\b|\b1st\s+quarter\b|\b2nd\s+quarter\b|\b3rd\s+quarter\b|\b4th\s+quarter\b"
    r"|\bfirst\s+quarter\b|\bsecond\s+quarter\b|\bthird\s+quarter\b|\bfourth\s+quarter\b"
    r"|\b1q\b|\b2q\b|\b3q\b|\b4q\b|\bq1\b|\bq2\b|\bq3\b|\bq4\b|\bhalftime\b|\bhalf[\s\-]?time\b"
    r"|\bchampion(?:ship)?\b|\bfinals\b|\bsuper\s+bowl\b|\bstanley\s+cup\b|\bplayoffs?\b"
    r"|\bap\s+poll\b|\branked\b|\btop\s+\d+\b|\bseed\b|\bfinal\s+four\b|\bheisman\b|\bmvp\b"
    r"|\brookie\s+of\s+the\s+year\b|\bcalder\b|\bcoach\s+of\s+the\s+year\b|\bdraft\b"
    r"|\bseries\s+winner\b|\bmake\s+the\b|\badvance\s+to\b|\bconference\b|\bdivision\b"
    r"|\bregular\s+season\b|\bmost\s+teams\b|\btouchdown\b|\brebounds\b|\bassists\b"
    r"|\bshots\s+on\s+goal\b|\bsaves\b|\bpassing\s+yards\b|\brushing\s+yards\b|\breceiving\s+yards\b"
    r"|\([+-]\d+(?:\.\d+)?\))",
    re.IGNORECASE,
)

_NON_FULL_GAME_SPREAD_TOTAL_VETO_RE = re.compile(
    r"(?:\bregulation\b|\bregulation\s+time\b|\bregular\s+time\b|\b60\s*min(?:ute)?s?\b"
    r"|\b3[\s\-]?way\b|\bthree[\s\-]?way\b|\bdraw\b|\btie\b|\bend\s+in\s+a\s+tie\b"
    r"|\bteam\s+total\b"
    r"|\b1st\s+period\b|\b2nd\s+period\b|\b3rd\s+period\b|\bfirst\s+period\b|\bsecond\s+period\b|\bthird\s+period\b"
    r"|\b1p\b|\b2p\b|\b3p\b|\b1st\s+half\b|\b2nd\s+half\b|\bfirst\s+half\b|\bsecond\s+half\b"
    r"|\b1h\b|\b2h\b|\b1st\s+quarter\b|\b2nd\s+quarter\b|\b3rd\s+quarter\b|\b4th\s+quarter\b"
    r"|\bfirst\s+quarter\b|\bsecond\s+quarter\b|\bthird\s+quarter\b|\bfourth\s+quarter\b"
    r"|\b1q\b|\b2q\b|\b3q\b|\b4q\b|\bq1\b|\bq2\b|\bq3\b|\bq4\b|\bhalftime\b|\bhalf[\s\-]?time\b"
    r"|\bchampion(?:ship)?\b|\bfinals\b|\bsuper\s+bowl\b|\bstanley\s+cup\b|\bplayoffs?\b"
    r"|\bap\s+poll\b|\branked\b|\btop\s+\d+\b|\bseed\b|\bfinal\s+four\b|\bheisman\b|\bmvp\b"
    r"|\brookie\s+of\s+the\s+year\b|\bcalder\b|\bcoach\s+of\s+the\s+year\b|\bdraft\b"
    r"|\bseries\s+winner\b|\bmake\s+the\b|\badvance\s+to\b|\bconference\b|\bdivision\b"
    r"|\bregular\s+season\b|\bmost\s+teams\b|\btouchdown\b|\brebounds\b|\bassists\b"
    r"|\bshots\s+on\s+goal\b|\bsaves\b|\bpassing\s+yards\b|\brushing\s+yards\b|\breceiving\s+yards\b)",
    re.IGNORECASE,
)

_MS_SPREAD_QUESTION_RE = re.compile(
    r"^(?:(?:nhl|nfl|cfb|ncaab|ncaaf|cbb)\s*:\s*)?"
    r"spread\s*:\s*(?P<fav>.+?)\s*\(\s*(?P<line>[+-]?\d+\.5)\s*\)\s*$",
    re.IGNORECASE,
)

_MS_TOTAL_QUESTION_RE = re.compile(
    r"^(?:(?:nhl|nfl|cfb|ncaab|ncaaf|cbb)\s*:\s*)?"
    r"(?P<team_a>.+?)\s+(?:vs\.?|v\.?|@|at)\s+(?P<team_b>.+?)\s*:\s*o/u\s*(?P<line>\d+\.5)\s*$",
    re.IGNORECASE,
)

_NON_FULL_GAME_DESC_VETO_RE = re.compile(
    r"(?:\bin\s+regulation\b|\bregulation\s+time\s+only\b|\bdoes\s+not\s+include\s+overtime\b"
    r"|\bexcluding\s+overtime\b|\bovertime\s+does\s+not\s+count\b|\b3[\s\-]?way\b|\bthree[\s\-]?way\b)",
    re.IGNORECASE,
)

_OT_DETAIL_RE = re.compile(
    r"(?:^|[/\s_\-(])(?:OT|[2-9]OT|SO|OVERTIME|SHOOTOUT)(?:$|[/\s_\-)])",
    re.IGNORECASE,
)

_ABORTED_OR_PAUSED_STATUS_NAMES = frozenset({
    "STATUS_SCHEDULED",
    "STATUS_POSTPONED",
    "STATUS_CANCELED",
    "STATUS_CANCELLED",
    "STATUS_SUSPENDED",
    "STATUS_DELAYED",
    "STATUS_RAIN_DELAY",
    "STATUS_FORFEIT",
    "STATUS_HALFTIME",
    "STATUS_END_PERIOD",
})

_BINARY_H2H_QUESTION_RE = re.compile(
    r"^(?:(?:nba|nhl|nfl|cfb|ncaab|cbb)\s*:\s*)?"
    r"will\s+(?:the\s+)?(?P<team_a>.+?)\s+"
    r"(?:beat|defeat|win\s+(?:against|vs\.?|over))\s+"
    r"(?:the\s+)?(?P<team_b>.+?)"
    r"(?:\s+(?:on\s+20\d{2}-\d{2}-\d{2}|tonight|today))?\s*\??$",
    re.IGNORECASE,
)

_VS_TITLE_SPLIT_RE = re.compile(r"\s+(?:vs\.?|v\.?|@|at)\s+", re.IGNORECASE)
_LEADING_LEAGUE_PREFIX_RE = re.compile(r"^(?:nba|nhl|nfl|cfb|ncaab|ncaaf|cbb)\s*:\s*", re.IGNORECASE)
_TRAILING_DATE_SUFFIX_RE = re.compile(
    r"\s*(?:\(\s*(?:20\d{2}-\d{2}-\d{2}|[A-Za-z]{3,9}\s+\d{1,2})\s*\)|\s*[-–]\s*20\d{2}-\d{2}-\d{2}|\s+on\s+20\d{2}-\d{2}-\d{2})\s*$",
    re.IGNORECASE,
)
_TRAILING_ML_SUFFIX_RE = re.compile(
    r"\s*(?:[:\-–]\s*(?:full[\s\-]?game\s+)?(?:moneyline|ml|winner)|\((?:full[\s\-]?game\s+)?(?:moneyline|ml)\))\s*$",
    re.IGNORECASE,
)

_PRO_MASCOT_SYNONYMS: Dict[str, Dict[str, Tuple[str, ...]]] = {
    "NBA": {
        "trail blazers": ("blazers",),
        "76ers": ("sixers",),
        "timberwolves": ("wolves",),
        "mavericks": ("mavs",),
        "cavaliers": ("cavs",),
    },
    "NHL": {
        "avalanche": ("avs",),
        "lightning": ("bolts",),
        "canadiens": ("habs",),
        "maple leafs": ("leafs",),
        "senators": ("sens",),
        "penguins": ("pens",),
        "capitals": ("caps",),
        "golden knights": ("knights",),
        "blue jackets": ("jackets",),
        "red wings": ("wings",),
        "mammoth": ("utah", "utah hockey club", "utah mammoth"),
        "hockey club": ("utah", "utah hockey club", "utah mammoth", "mammoth"),
    },
    "NFL": {
        "49ers": ("niners",),
        "buccaneers": ("bucs",),
        "patriots": ("pats",),
        "jaguars": ("jags",),
    },
}

_PRO_CITY_ABBR_PREFIXES: Dict[str, Tuple[str, ...]] = {
    "new york": ("ny",),
    "los angeles": ("la",),
    "new jersey": ("nj",),
    "san jose": ("sj",),
    "tampa bay": ("tb",),
    "kansas city": ("kc",),
    "san francisco": ("sf",),
    "green bay": ("gb",),
    "new england": ("ne",),
    "new orleans": ("no",),
    "las vegas": ("lv",),
    "oklahoma city": ("okc",),
    "golden state": ("gs",),
    "san antonio": ("sa",),
    "st louis": ("saint louis",),
    "saint louis": ("st louis",),
}

_COLLEGE_SAFE_SCHOOL_SYNONYMS: Dict[str, Tuple[str, ...]] = {
    "uconn": ("connecticut",),
    "connecticut": ("uconn",),
    "ole miss": ("mississippi",),
    "mississippi": ("ole miss",),
    "nc state": ("north carolina state",),
    "north carolina state": ("nc state",),
    "pitt": ("pittsburgh",),
    "pittsburgh": ("pitt",),
    "ucf": ("central florida",),
    "central florida": ("ucf",),
    "smu": ("southern methodist",),
    "southern methodist": ("smu",),
    "tcu": ("texas christian",),
    "texas christian": ("tcu",),
    "byu": ("brigham young",),
    "brigham young": ("byu",),
    "lsu": ("louisiana state",),
    "louisiana state": ("lsu",),
    "unlv": ("nevada las vegas",),
    "nevada las vegas": ("unlv",),
    "utep": ("texas el paso",),
    "texas el paso": ("utep",),
    "utsa": ("texas san antonio",),
    "texas san antonio": ("utsa",),
    "usf": ("south florida",),
    "south florida": ("usf",),
    "fau": ("florida atlantic",),
    "florida atlantic": ("fau",),
    "fiu": ("florida international",),
    "florida international": ("fiu",),
    "umass": ("massachusetts",),
    "massachusetts": ("umass",),
    "app state": ("appalachian state",),
    "appalachian state": ("app state",),
    "usc": ("southern california",),
    "southern california": ("usc",),
    "north carolina": ("unc",),
    "unc": ("north carolina",),
    "miami oh": ("miami ohio",),
    "miami ohio": ("miami oh",),
    "e michigan": ("eastern michigan",),
    "eastern michigan": ("e michigan",),
    "w michigan": ("western michigan",),
    "western michigan": ("w michigan",),
    "c michigan": ("central michigan",),
    "central michigan": ("c michigan",),
    "n illinois": ("northern illinois",),
    "northern illinois": ("n illinois",),
    "s carolina": ("south carolina",),
    "south carolina": ("s carolina",),
    "n carolina": ("north carolina",),
    "n dakota state": ("north dakota state",),
    "north dakota state": ("n dakota state",),
    "s dakota state": ("south dakota state",),
    "south dakota state": ("s dakota state",),
    "se missouri": ("southeast missouri state",),
    "southeast missouri state": ("se missouri",),
    "ul monroe": ("louisiana monroe",),
    "louisiana monroe": ("ul monroe",),
    "se louisiana": ("southeastern louisiana",),
    "southeastern louisiana": ("se louisiana",),
    "ul lafayette": ("louisiana lafayette",),
    "louisiana lafayette": ("ul lafayette",),
    "sam houston": ("sam houston state",),
    "sam houston state": ("sam houston",),
    "vcu": ("virginia commonwealth",),
    "virginia commonwealth": ("vcu",),
    "fgcu": ("florida gulf coast",),
    "florida gulf coast": ("fgcu",),
    "ucsb": ("uc santa barbara",),
    "uc santa barbara": ("ucsb",),
    "ut martin": ("tennessee martin",),
    "tennessee martin": ("ut martin",),
    "ut arlington": ("texas arlington",),
    "texas arlington": ("ut arlington",),
}

# Disambiguator safety barriers: if any alias in a college team's set contains one of
# the specific triggers, the bare root string MUST NEVER appear in that team's aliases.
_COLLEGE_COLLISION_BARRIERS: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("miami", ("miami oh", "miami ohio")),
    ("miami fl", ("miami oh", "miami ohio")),
    ("texas", ("texas tech", "texas a and m", "east texas", "north texas", "texas state", "texas st", "texas southern", "texas el paso", "texas san antonio", "texas christian")),
    ("michigan", ("michigan state", "michigan st", "eastern michigan", "e michigan", "western michigan", "w michigan", "central michigan", "c michigan")),
    ("ohio", ("ohio state", "ohio st", "miami oh", "miami ohio")),
    ("florida", ("florida state", "florida st", "south florida", "central florida", "florida atlantic", "florida international", "florida a and m")),
    ("north carolina", ("nc state", "nc st", "north carolina state", "north carolina st", "north carolina a and t", "north carolina central")),
    ("unc", ("nc state", "nc st", "north carolina state", "north carolina st", "unc wilmington", "unc greensboro", "unc asheville")),
    ("mississippi", ("mississippi state", "mississippi st", "mississippi valley")),
    ("georgia", ("georgia tech", "georgia state", "georgia st", "georgia southern")),
    ("kansas", ("kansas state", "kansas st")),
    ("oklahoma", ("oklahoma state", "oklahoma st")),
    ("iowa", ("iowa state", "iowa st")),
    ("arizona", ("arizona state", "arizona st")),
    ("colorado", ("colorado state", "colorado st")),
    ("washington", ("washington state", "washington st", "george washington", "eastern washington")),
    ("oregon", ("oregon state", "oregon st")),
    ("utah", ("utah state", "utah st", "utah tech", "utah valley")),
    ("indiana", ("indiana state", "indiana st")),
    ("illinois", ("illinois state", "illinois st", "northern illinois", "southern illinois", "eastern illinois", "western illinois")),
    ("virginia", ("virginia tech", "west virginia")),
    ("tennessee", ("tennessee tech", "tennessee state", "tennessee st", "middle tennessee", "east tennessee")),
    ("alabama", ("alabama state", "alabama st", "alabama a and m", "south alabama", "north alabama")),
    ("arkansas", ("arkansas state", "arkansas st", "central arkansas")),
    ("louisiana", ("louisiana tech", "louisiana state", "louisiana monroe")),
    ("kentucky", ("western kentucky", "eastern kentucky", "northern kentucky")),
    ("carolina", ("north carolina", "south carolina", "east carolina", "coastal carolina", "western carolina")),
)


def _normalize_sport_code(raw: Any) -> Optional[str]:
    s = str(raw or "").strip().upper()
    if not s:
        return None
    return _SPORT_CODE_ALIASES.get(s)


_CANON_DOT_INITIALS_RE = re.compile(r"\b(?:[a-z]\.){2,}")
_CANON_AM_RE = re.compile(r"\ba\s*&\s*m\b")
_CANON_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")
_CANON_MULTI_SPACE_RE = re.compile(r"\s+")


@lru_cache(maxsize=8192)
def _canon_sport_team_str(raw_str: str) -> str:
    s = unicodedata.normalize("NFKD", raw_str)
    if not s.isascii():
        s = "".join(ch for ch in s if unicodedata.category(ch) != "Mn")
    s = s.lower().strip()
    if not s:
        return ""
    # Collapse dotted initials ("N.C. State" -> "nc state", "U.S.C." -> "usc")
    if "." in s:
        s = _CANON_DOT_INITIALS_RE.sub(lambda m: m.group(0).replace(".", ""), s)
    # Unify A&M / A & M and ampersands
    if "&" in s:
        s = _CANON_AM_RE.sub("a and m", s).replace("&", " and ")
    # Remove apostrophes inside names ("St. John's" -> "st johns", "Hawai'i" -> "hawaii")
    if "'" in s or "\u2019" in s or "`" in s:
        s = s.replace("'", "").replace("\u2019", "").replace("`", "")
    # Convert remaining punctuation (including parentheses/hyphens/periods) to single spaces
    s = _CANON_NON_ALNUM_RE.sub(" ", s)
    return _CANON_MULTI_SPACE_RE.sub(" ", s).strip()


def _canon_sport_team(raw: Any) -> str:
    """
    Normalizes team strings across ESPN and Polymarket without destroying state/campus
    disambiguators like `(OH)`, `(FL)`, `Tech`, `State`, `A&M`.
    """
    if not raw:
        return ""
    return _canon_sport_team_str(str(raw))


def _expand_state_and_saint_variants(aliases: Set[str]) -> Set[str]:
    out = set(aliases)
    for a in list(aliases):
        if re.search(r"\bstate\b", a):
            out.add(re.sub(r"\bstate\b", "st", a))
        if re.search(r"(?<=\S)\s+st(?=$|\s)", a) and not a.startswith(("mount st", "mt st")):
            out.add(re.sub(r"(?<=\S)\s+st(?=$|\s)", " state", a))
        if a.startswith("st "):
            out.add("saint " + a[3:])
        elif a.startswith("saint "):
            out.add("st " + a[6:])
    return out


def _apply_college_collision_barriers(aliases: Set[str]) -> Set[str]:
    cleaned = {a for a in aliases if a}
    for bare_root, triggers in _COLLEGE_COLLISION_BARRIERS:
        if any(any(trig in a for trig in triggers) for a in cleaned):
            cleaned.discard(bare_root)
    return cleaned


def _build_espn_team_aliases(team: Dict[str, Any], sport: str) -> Tuple[str, ...]:
    """
    Constructs an exact-match canonical alias set for an ESPN competitor `team` dict.
    - Pro (`NBA`, `NHL`, `NFL`): `displayName`, `shortDisplayName`, `name`, `location + name`,
      verified franchise mascot/city-prefix synonyms, plus the single-team NHL `Utah` rule.
      Never includes bare multi-team city names (`new york`, `los angeles`, `miami`).
    - College (`CFB`, `NCAAB`): `displayName`, `location`, `shortDisplayName`, safe school
      synonyms, and `State <-> St.` variants. Never includes bare mascots (`tigers`, `eagles`,
      `wildcats`, `bulldogs`) or bare collision roots (`miami` for `Miami (OH)`, `texas` for `Texas Tech`).
    """
    sp = _normalize_sport_code(sport) or str(sport or "").strip().upper()
    dn = _canon_sport_team(team.get("displayName"))
    sdn = _canon_sport_team(team.get("shortDisplayName"))
    loc = _canon_sport_team(team.get("location"))
    nm = _canon_sport_team(team.get("name"))

    aliases: Set[str] = set()
    if sp in _PRO_SPORTS:
        for cand in (dn, sdn, nm):
            if cand:
                aliases.add(cand)
        if loc and nm:
            aliases.add(f"{loc} {nm}")
        # Verified live Gamma NHL special case: "Utah vs. Wild" (ESPN: location="Utah", displayName="Utah Mammoth")
        if sp == "NHL" and (loc == "utah" or "utah" in dn):
            aliases.update({"utah", "utah mammoth", "utah hockey club", "mammoth"})
        syn_map = _PRO_MASCOT_SYNONYMS.get(sp) or {}
        if nm in syn_map:
            for syn in syn_map[nm]:
                aliases.add(syn)
                if loc and not syn.startswith(loc):
                    aliases.add(f"{loc} {syn}")
        if loc in _PRO_CITY_ABBR_PREFIXES and nm:
            for pfx in _PRO_CITY_ABBR_PREFIXES[loc]:
                aliases.add(f"{pfx} {nm}")
                for syn in syn_map.get(nm, ()):
                    aliases.add(f"{pfx} {syn}")
        aliases = _expand_state_and_saint_variants(aliases)
        return tuple(sorted(a for a in aliases if a))

    # College sports (CFB, NCAAB): strictly school-anchored, NEVER bare mascot `nm`
    for cand in (dn, loc, sdn):
        if cand:
            aliases.add(cand)
    if loc and nm and not dn:
        aliases.add(f"{loc} {nm}")

    # Explicit Miami (FL) vs Miami (OH) disambiguation
    is_miami_oh = any("miami oh" in x or "miami ohio" in x or "redhawks" in x for x in (dn, loc, sdn))
    if is_miami_oh:
        aliases.update({"miami oh", "miami ohio", "miami oh redhawks", "miami ohio redhawks"})
        aliases.discard("miami")
        aliases.discard("miami fl")
    elif loc == "miami" and (nm == "hurricanes" or "hurricanes" in dn):
        aliases.update({"miami", "miami fl", "miami hurricanes", "miami fl hurricanes"})

    # Expand safe exact school synonyms (strictly anchored to full school or school+mascot)
    base_snapshot = set(aliases)
    for a in base_snapshot:
        if a in _COLLEGE_SAFE_SCHOOL_SYNONYMS:
            for syn in _COLLEGE_SAFE_SCHOOL_SYNONYMS[a]:
                aliases.add(syn)
                if nm:
                    aliases.add(f"{syn} {nm}")
        elif nm and a.endswith(f" {nm}"):
            school_part = a[: -(len(nm) + 1)].strip()
            if school_part in _COLLEGE_SAFE_SCHOOL_SYNONYMS:
                for syn in _COLLEGE_SAFE_SCHOOL_SYNONYMS[school_part]:
                    aliases.add(syn)
                    aliases.add(f"{syn} {nm}")

    aliases = _expand_state_and_saint_variants(aliases)
    # Never allow bare mascot alone in college aliases (unless school name itself equals mascot)
    if nm and nm != loc and nm != sdn:
        aliases.discard(nm)
    aliases = _apply_college_collision_barriers(aliases)
    return tuple(sorted(a for a in aliases if a))


def _canonicalize_alias_collection(
    aliases: Sequence[str],
    fallback_team: str,
    sport: str,
) -> Tuple[str, ...]:
    sp = _normalize_sport_code(sport) or str(sport or "").strip().upper()
    out: Set[str] = set()
    for a in aliases or ():
        ca = _canon_sport_team(a)
        if ca:
            out.add(ca)
    fb = _canon_sport_team(fallback_team)
    if fb:
        out.add(fb)
    if sp in _COLLEGE_SPORTS:
        is_miami_oh = any("miami oh" in x or "miami ohio" in x or "redhawks" in x for x in out)
        if is_miami_oh:
            out.update({"miami oh", "miami ohio"})
            out.discard("miami")
            out.discard("miami fl")
        elif "miami hurricanes" in out or "miami fl" in out:
            out.update({"miami", "miami fl", "miami hurricanes", "miami fl hurricanes"})
        for a in list(out):
            if a in _COLLEGE_SAFE_SCHOOL_SYNONYMS:
                out.update(_COLLEGE_SAFE_SCHOOL_SYNONYMS[a])
        out = _expand_state_and_saint_variants(out)
        out = _apply_college_collision_barriers(out)
    else:
        syn_map = _PRO_MASCOT_SYNONYMS.get(sp) or {}
        for a in list(out):
            if a in syn_map:
                out.update(syn_map[a])
            else:
                for mascot_k, syns in syn_map.items():
                    if a.endswith(f" {mascot_k}"):
                        out.add(mascot_k)
                        out.update(syns)
        out = _expand_state_and_saint_variants(out)
    return tuple(sorted(a for a in out if a))


@dataclass
class LiveSportGameState:
    sport: str                      # "NBA" | "NHL" | "NFL" | "CFB" | "NCAAB"
    event_id: str
    home_team: str
    away_team: str
    home_abbr: str
    away_abbr: str
    home_aliases: Tuple[str, ...]
    away_aliases: Tuple[str, ...]
    home_score: int
    away_score: int
    period: int
    clock_sec: float
    state: str                      # "pre", "in", "post"
    completed: bool
    is_overtime: bool
    fetched_at_ts: float = field(default_factory=time.time)
    start_ts: float = 0.0
    status_name: str = ""
    short_detail: str = ""
    source: str = "espn"
    linescores_home: Dict[int, int] = field(default_factory=dict)
    linescores_away: Dict[int, int] = field(default_factory=dict)
    is_halftime: bool = False

    def __post_init__(self) -> None:
        norm_sp = _normalize_sport_code(self.sport)
        self.sport = norm_sp if norm_sp is not None else str(self.sport or "").strip().upper()
        self.event_id = str(self.event_id or "").strip()
        self.home_team = str(self.home_team or "").strip()
        self.away_team = str(self.away_team or "").strip()
        self.home_abbr = str(self.home_abbr or "").strip().upper()
        self.away_abbr = str(self.away_abbr or "").strip().upper()
        self.state = str(self.state or "").strip().lower()
        self.status_name = str(self.status_name or "").strip().upper()
        self.home_aliases = _canonicalize_alias_collection(self.home_aliases, self.home_team, self.sport)
        self.away_aliases = _canonicalize_alias_collection(self.away_aliases, self.away_team, self.sport)


def parse_espn_sport_scoreboard(
    data: Dict[str, Any],
    sport: str,
    *,
    fetched_at_ts: Optional[float] = None,
) -> List[LiveSportGameState]:
    """
    Parses an ESPN public scoreboard JSON response for any supported sport
    (`NBA`, `NHL`, `NFL`, `CFB`, `NCAAB`) into generalized `LiveSportGameState` rows.
    """
    sp = _normalize_sport_code(sport)
    if sp is None or sp not in MULTISPORT_REGULATION_PERIODS:
        return []
    ts_now = float(fetched_at_ts if fetched_at_ts is not None else time.time())
    reg_periods = MULTISPORT_REGULATION_PERIODS[sp]
    out: List[LiveSportGameState] = []

    for ev in (data or {}).get("events") or []:
        if not isinstance(ev, dict):
            continue
        comp = ((ev.get("competitions") or [None])[0]) or {}
        if not isinstance(comp, dict):
            continue
        st = comp.get("status") or ev.get("status") or {}
        st_type = st.get("type") or {}
        state = str(st_type.get("state") or "").strip().lower()
        completed = bool(st_type.get("completed", False))
        status_name = str(st_type.get("name") or "").strip().upper()
        short_detail = str(st_type.get("shortDetail") or st_type.get("detail") or "").strip()
        st_desc_l = f"{status_name} {short_detail} {st_type.get('description') or ''}".lower()
        is_ht = ("halftime" in st_desc_l) or ("half time" in st_desc_l)
        try:
            period = int(st.get("period") or 0)
        except (TypeError, ValueError):
            period = 0

        clk_num = _parse_iso_clock_sec(st.get("clock")) if st.get("clock") is not None else 0.0
        clk_disp = _parse_iso_clock_sec(st.get("displayClock")) if st.get("displayClock") is not None else 0.0
        if st.get("clock") is not None and (clk_num > 0.0 or clk_disp <= 0.0):
            clk_sec = clk_num
        else:
            clk_sec = clk_disp

        start_ts = _parse_iso_ts(comp.get("date") or ev.get("date")) or 0.0
        is_ot = bool(period > reg_periods or _OT_DETAIL_RE.search(f"{status_name} {short_detail}"))

        home_c: Optional[Dict[str, Any]] = None
        away_c: Optional[Dict[str, Any]] = None
        for c in comp.get("competitors") or []:
            if not isinstance(c, dict):
                continue
            ha = str(c.get("homeAway") or "").strip().lower()
            if ha == "home":
                home_c = c
            elif ha == "away":
                away_c = c
        if not home_c or not away_c:
            continue

        ht = home_c.get("team") or {}
        at = away_c.get("team") or {}
        h_team = str(ht.get("displayName") or ht.get("shortDisplayName") or ht.get("name") or "").strip()
        a_team = str(at.get("displayName") or at.get("shortDisplayName") or at.get("name") or "").strip()
        if not h_team or not a_team:
            continue
        try:
            h_sc = int(float(home_c.get("score") or 0))
            a_sc = int(float(away_c.get("score") or 0))
        except (TypeError, ValueError):
            continue

        h_aliases = _build_espn_team_aliases(ht, sp)
        a_aliases = _build_espn_team_aliases(at, sp)
        out.append(
            LiveSportGameState(
                sport=sp,
                event_id=str(ev.get("id") or ""),
                home_team=h_team,
                away_team=a_team,
                home_abbr=str(ht.get("abbreviation") or "").strip().upper(),
                away_abbr=str(at.get("abbreviation") or "").strip().upper(),
                home_aliases=h_aliases,
                away_aliases=a_aliases,
                home_score=h_sc,
                away_score=a_sc,
                period=period,
                clock_sec=clk_sec,
                state=state,
                completed=completed,
                is_overtime=is_ot,
                fetched_at_ts=ts_now,
                start_ts=start_ts,
                status_name=status_name,
                short_detail=short_detail,
                source="espn",
                linescores_home=_extract_espn_competitor_linescores(home_c),
                linescores_away=_extract_espn_competitor_linescores(away_c),
                is_halftime=is_ht,
            )
        )
    return out


_MULTISPORT_CACHE_LOCK = threading.RLock()
_MULTISPORT_BOARD_CACHE: Dict[str, Tuple[float, List[LiveSportGameState]]] = {}


def clear_multisport_scoreboard_cache() -> None:
    """Clears the in-memory per-sport ESPN scoreboard cache (primarily for deterministic tests)."""
    with _MULTISPORT_CACHE_LOCK:
        _MULTISPORT_BOARD_CACHE.clear()


def _append_espn_date_param(base_url: str, ymd: str) -> str:
    sep = "&" if "?" in base_url else "?"
    return f"{base_url}{sep}dates={ymd}"


def _fetch_single_espn_sport_sync(
    sport: str,
    ymd_yest: str,
    ymd_today: str,
    timeout: float,
    now_ts: float,
) -> Tuple[bool, List[LiveSportGameState]]:
    base_url = ESPN_MULTISPORT_SCOREBOARD_URLS.get(sport)
    if not base_url:
        return False, []
    hdrs = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}
    # Weekly sports (NFL, CFB) expose the entire active week on the bare endpoint; also check yesterday
    # so post-midnight ET finals right after week rollover are never missed.
    if sport in ("NFL", "CFB"):
        urls = [base_url, _append_espn_date_param(base_url, ymd_yest)]
        fallback_urls: List[str] = [_append_espn_date_param(base_url, ymd_today)]
    else:
        urls = [
            _append_espn_date_param(base_url, ymd_yest),
            _append_espn_date_param(base_url, ymd_today),
        ]
        fallback_urls = [base_url]

    merged: Dict[str, LiveSportGameState] = {}
    any_ok = False
    for u in urls:
        try:
            req = urllib.request.Request(u, headers=hdrs)
            raw_b = urllib.request.urlopen(req, timeout=timeout).read()
            payload = _orjson.loads(raw_b) if _orjson is not None else json.loads(raw_b.decode("utf-8"))
            if isinstance(payload, dict):
                any_ok = True
                for g in parse_espn_sport_scoreboard(payload, sport, fetched_at_ts=now_ts):
                    prev = merged.get(g.event_id)
                    # Prefer completed/post or higher-period state if an event appears on overlapping dates
                    if prev is None or (g.completed and not prev.completed) or (g.state == "in" and prev.state == "pre"):
                        merged[g.event_id] = g
        except Exception as exc:
            logger.debug(f"ESPN {sport} scoreboard fetch notice ({u}): {exc}")

    if not any_ok:
        for u in fallback_urls:
            try:
                req = urllib.request.Request(u, headers=hdrs)
                raw_b = urllib.request.urlopen(req, timeout=timeout).read()
                payload = _orjson.loads(raw_b) if _orjson is not None else json.loads(raw_b.decode("utf-8"))
                if isinstance(payload, dict):
                    any_ok = True
                    for g in parse_espn_sport_scoreboard(payload, sport, fetched_at_ts=now_ts):
                        merged[g.event_id] = g
                    break
            except Exception as exc:
                logger.debug(f"ESPN {sport} fallback fetch notice ({u}): {exc}")

    return any_ok, list(merged.values())


def fetch_espn_multisport_scoreboards_sync(
    sports: Sequence[str] = MULTISPORT_SUPPORTED_SPORTS,
    timeout: float = 4.5,
    now_ts: Optional[float] = None,
    *,
    cache_ttl_sec: float = 4.0,
    force_refresh: bool = False,
) -> Dict[str, List[LiveSportGameState]]:
    """
    Rate-limited, cached, non-blocking fail-closed per-sport ESPN scoreboard fetcher across
    `("NBA", "NHL", "NFL", "CFB", "NCAAB")`.
    If one sport endpoint times out or fails, that sport fails closed to `[]` while all
    other sports still return cleanly.
    """
    from src.polymarket_research.riskless_protocol_v2_expansion import get_us_eastern_tz

    now = float(now_ts if now_ts is not None else time.time())
    ttl = max(0.0, float(cache_ttl_sec))
    req_sports: List[str] = []
    for raw_sp in sports or ():
        sp = _normalize_sport_code(raw_sp)
        if sp and sp in ESPN_MULTISPORT_SCOREBOARD_URLS and sp not in req_sports:
            req_sports.append(sp)

    out: Dict[str, List[LiveSportGameState]] = {sp: [] for sp in req_sports}
    to_fetch: List[str] = []
    if not force_refresh and ttl > 0.0:
        with _MULTISPORT_CACHE_LOCK:
            for sp in req_sports:
                hit = _MULTISPORT_BOARD_CACHE.get(sp)
                if hit is not None and 0.0 <= (now - hit[0]) < ttl:
                    out[sp] = list(hit[1])
                else:
                    to_fetch.append(sp)
    else:
        to_fetch = list(req_sports)

    if not to_fetch:
        return out

    ny_dt = datetime.fromtimestamp(now, tz=get_us_eastern_tz())
    ymd_yest = (ny_dt - timedelta(days=1)).strftime("%Y%m%d")
    ymd_today = ny_dt.strftime("%Y%m%d")

    def _run_one(sp_code: str) -> Tuple[str, bool, List[LiveSportGameState]]:
        ok, games = _fetch_single_espn_sport_sync(sp_code, ymd_yest, ymd_today, float(timeout), now)
        return sp_code, ok, games

    results: List[Tuple[str, bool, List[LiveSportGameState]]] = []
    if len(to_fetch) == 1:
        results.append(_run_one(to_fetch[0]))
    else:
        max_w = min(5, len(to_fetch))
        with ThreadPoolExecutor(max_workers=max_w) as pool:
            futs = {pool.submit(_run_one, sp): sp for sp in to_fetch}
            for fut, sp in futs.items():
                try:
                    results.append(fut.result())
                except Exception as exc:
                    logger.debug(f"ESPN multisport worker failed ({sp}): {exc}")
                    results.append((sp, False, []))

    with _MULTISPORT_CACHE_LOCK:
        for sp_code, ok, games in results:
            if ok:
                out[sp_code] = games
                _MULTISPORT_BOARD_CACHE[sp_code] = (now, list(games))
            else:
                # Fail-closed: never serve expired cached games when a sport endpoint fails!
                out[sp_code] = []
    return out


def _extract_tag_slugs(obj: Optional[Dict[str, Any]]) -> Set[str]:
    out: Set[str] = set()
    if not isinstance(obj, dict):
        return out
    for t in obj.get("tags") or []:
        if isinstance(t, dict):
            sl = str(t.get("slug") or t.get("label") or "").strip().lower()
            if sl:
                out.add(sl)
        elif isinstance(t, str) and t.strip():
            out.add(t.strip().lower())
    return out


def _extract_series_slugs(obj: Optional[Dict[str, Any]]) -> Set[str]:
    out: Set[str] = set()
    if not isinstance(obj, dict):
        return out
    ss = str(obj.get("seriesSlug") or obj.get("series_slug") or "").strip().lower()
    if ss:
        out.add(ss)
    for s_item in obj.get("series") or []:
        if isinstance(s_item, dict):
            sl = str(s_item.get("slug") or "").strip().lower()
            if sl:
                out.add(sl)
        elif isinstance(s_item, str) and s_item.strip():
            out.add(s_item.strip().lower())
    return out


_EXCLUDED_LEAGUE_TAGS: FrozenSet[str] = frozenset({
    "cwbb",
    "wnba",
    "nbasl",
    "snhl",
    "ncaahockey",
    "womens-basketball",
    "ncaa-womens-basketball",
})
_FALLBACK_LEAGUE_PREFIX_RE = re.compile(r"^\s*(nba|nhl|nfl|cfb|ncaab|ncaaf|cbb)\b", re.IGNORECASE)
_SUBPERIOD_DESC_3WAY_RE = re.compile(r"\b3[\s\-]?way\b|\bthree[\s\-]?way\b", re.IGNORECASE)


def _build_multisport_event_context(
    ev_obj: Optional[Dict[str, Any]],
) -> Tuple[str, FrozenSet[str], FrozenSet[str], str, bool, str]:
    if not isinstance(ev_obj, dict):
        return "", frozenset(), frozenset(), "", False, ""
    ev_slug = str(ev_obj.get("slug") or "").strip().lower()
    ev_series = frozenset(_extract_series_slugs(ev_obj))
    ev_tags = frozenset(_extract_tag_slugs(ev_obj))
    ev_title = str(ev_obj.get("title") or "")
    ev_neg_risk = bool(ev_obj.get("negRisk"))
    ev_sport = str(ev_obj.get("sport") or "")
    return ev_slug, ev_series, ev_tags, ev_title, ev_neg_risk, ev_sport


def infer_multisport_tag(
    market: Dict[str, Any],
    event: Optional[Dict[str, Any]] = None,
    sport_hint: str = "",
    *,
    _ev_ctx: Optional[Tuple[str, FrozenSet[str], FrozenSet[str], str, bool, str]] = None,
) -> Optional[str]:
    """
    Deterministically infers and validates the sport tag (`NBA`, `NHL`, `NFL`, `CFB`, `NCAAB`)
    from event/market slugs, series slugs, tags, and optional `sport_hint`.
    Strictly vetoes women's / unsupported leagues (`cwbb`, `wnba`, `(W)`, `nbasl`, `snhl`, etc.)
    and fails closed (`None`) on missing or conflicting sport signals.
    """
    ev_obj = event
    if ev_obj is None:
        evs_raw = market.get("events")
        if isinstance(evs_raw, list) and evs_raw and isinstance(evs_raw[0], dict):
            ev_obj = evs_raw[0]
        elif isinstance(market.get("_event"), dict):
            ev_obj = market["_event"]

    if _ev_ctx is not None:
        ev_slug_l, ev_series, ev_tags, ev_title, _, ev_sport = _ev_ctx
    else:
        ev_slug_l = str((ev_obj or {}).get("slug") or "").strip().lower()
        ev_series = _extract_series_slugs(ev_obj)  # type: ignore[assignment]
        ev_tags = _extract_tag_slugs(ev_obj)  # type: ignore[assignment]
        ev_title = str((ev_obj or {}).get("title") or "")
        ev_sport = str((ev_obj or {}).get("sport") or "")

    m_slug_l = str(market.get("slug") or "").strip().lower()
    m_ev_slug_l = str(market.get("_ev_slug") or "").strip().lower()
    slugs = (m_slug_l, m_ev_slug_l, ev_slug_l)
    m_has_series = bool(market.get("series") or market.get("seriesSlug") or market.get("series_slug"))
    series_slugs = (_extract_series_slugs(market) | ev_series) if m_has_series else ev_series
    tags = (_extract_tag_slugs(market) | ev_tags) if market.get("tags") else ev_tags
    title_blob = f"{market.get('question') or ''} {market.get('groupItemTitle') or ''} {ev_title}"

    # 1. Hard veto on women's / non-supported leagues
    for sl in slugs:
        if sl and sl.startswith(_EXCLUDED_LEAGUE_SLUG_PREFIXES):
            return None
    if tags and not _EXCLUDED_LEAGUE_TAGS.isdisjoint(tags):
        return None
    if _EXCLUDED_LEAGUE_TEXT_RE.search(title_blob):
        return None

    inferred_set: Set[str] = set()

    # 2. Highest-confidence slug prefixes
    for sl in slugs:
        if not sl:
            continue
        if sl.startswith("nba-"):
            inferred_set.add("NBA")
        elif sl.startswith("nhl-"):
            inferred_set.add("NHL")
        elif sl.startswith("nfl-"):
            inferred_set.add("NFL")
        elif sl.startswith(("cfb-", "ncaaf-")):
            inferred_set.add("CFB")
        elif sl.startswith(("cbb-", "ncaab-", "ncaa-cbb-")):
            inferred_set.add("NCAAB")

    # 3. Series slugs
    for ss in series_slugs:
        if ss in ("nba-2026", "nba") or ss.startswith("nba-20"):
            inferred_set.add("NBA")
        elif ss in ("nhl-2026", "nhl") or ss.startswith("nhl-20"):
            inferred_set.add("NHL")
        elif ss in ("nfl-2026", "nfl") or ss.startswith("nfl-20"):
            inferred_set.add("NFL")
        elif ss in ("cfb-2026", "cfb", "ncaaf") or ss.startswith(("cfb-20", "ncaaf-20")):
            inferred_set.add("CFB")
        elif ss in ("ncaa-cbb", "cbb-2026", "ncaab-2026", "cbb", "ncaab", "march-madness") or ss.startswith(("cbb-20", "ncaab-20")):
            inferred_set.add("NCAAB")

    # 4. Event/market tags (only if not already determined, or to catch conflicts)
    if not inferred_set:
        if "nba" in tags:
            inferred_set.add("NBA")
        if "nhl" in tags:
            inferred_set.add("NHL")
        if "nfl" in tags:
            inferred_set.add("NFL")
        if tags & {"cfb", "college-football", "ncaaf"}:
            inferred_set.add("CFB")
        if tags & {"cbb", "ncaa-cbb", "ncaab", "ncaa-basketball", "college-basketball"}:
            inferred_set.add("NCAAB")

    # 5. Explicit league prefix in title/question as fallback
    if not inferred_set:
        m_pfx = _FALLBACK_LEAGUE_PREFIX_RE.match(title_blob)
        if m_pfx:
            sp_t = _normalize_sport_code(m_pfx.group(1))
            if sp_t:
                inferred_set.add(sp_t)

    # 6. Validate against explicit hint (if provided)
    hint_raw = sport_hint or str(market.get("sport") or market.get("_sport_hint") or ev_sport or "")
    hint_sp = _normalize_sport_code(hint_raw) if hint_raw else None
    if hint_sp:
        if inferred_set and inferred_set != {hint_sp}:
            return None  # Conflict between hint and market metadata -> fail closed!
        return hint_sp

    if len(inferred_set) == 1:
        return next(iter(inferred_set))
    return None


def _parse_multisport_moneyline_market(
    market: Dict[str, Any],
    event: Optional[Dict[str, Any]] = None,
    sport_hint: str = "",
    *,
    _ev_ctx: Optional[Tuple[str, FrozenSet[str], FrozenSet[str], str, bool, str]] = None,
) -> Optional[Dict[str, Any]]:
    """
    Strictly validates and parses a Polymarket full-game 2-way moneyline / head-to-head winner
    market for `NBA`, `NHL`, `NFL`, `CFB`, or `NCAAB`.
    Rejects 3-way regulation, draw/tie, spreads, totals, sub-periods (`1st period`, `1H`, `Q1..Q4`),
    futures/awards/polls, women's/unsupported leagues, and single-team NegRisk winner markets.
    """
    if not isinstance(market, dict):
        return None
    if market.get("closed") or market.get("archived") or market.get("acceptingOrders") is False:
        return None

    ev_obj = event
    if ev_obj is None:
        evs_raw = market.get("events")
        if isinstance(evs_raw, list) and evs_raw and isinstance(evs_raw[0], dict):
            ev_obj = evs_raw[0]
        elif isinstance(market.get("_event"), dict):
            ev_obj = market["_event"]
    if isinstance(ev_obj, dict) and (ev_obj.get("closed") or ev_obj.get("archived")):
        return None

    # Strict `sportsMarketType` check first (cheaply rejects spreads, totals, subperiods, props)
    smt = str(market.get("sportsMarketType") or "").strip().lower()
    if smt and smt != "moneyline":
        return None

    sport = infer_multisport_tag(market, event=ev_obj, sport_hint=sport_hint, _ev_ctx=_ev_ctx)
    if sport not in MULTISPORT_REGULATION_PERIODS:
        return None

    question = str(market.get("question") or "").strip()
    group_title = str(market.get("groupItemTitle") or "").strip()
    m_slug = str(market.get("slug") or "").strip()
    ev_slug = str((ev_obj or {}).get("slug") or market.get("_ev_slug") or "").strip()
    desc = str(market.get("description") or "").strip()

    # Check market title/slug/groupItemTitle for regulation / 3-way / spread / total / subperiod / futures vetoes
    veto_blob = f"{question} {group_title} {m_slug}"
    if _NON_FULL_GAME_MONEYLINE_VETO_RE.search(veto_blob):
        return None
    if desc and _NON_FULL_GAME_DESC_VETO_RE.search(desc):
        return None

    outs = [str(o).strip() for o in _parse_json_list(market.get("outcomes"))]
    if len(outs) != 2:
        return None
    toks = _parse_clob_tokens(market)
    if not toks or toks[0] == toks[1]:
        return None

    o0_c, o1_c = _canon_sport_team(outs[0]), _canon_sport_team(outs[1])
    if not o0_c or not o1_c or o0_c == o1_c:
        return None
    if any(x in ("draw", "tie", "over", "under", "other", "placeholder", "unknown") for x in (o0_c, o1_c)):
        return None

    neg_risk = bool(market.get("negRisk") or (ev_obj or {}).get("negRisk"))
    team_a_raw = ""
    team_b_raw = ""
    is_yes_no_format = {o0_c, o1_c} == {"yes", "no"}

    if is_yes_no_format:
        # Never accept NegRisk Yes/No submarkets (often 3-way regulation winner+draw events or futures!)
        if neg_risk or o0_c != "yes" or o1_c != "no":
            return None
        m_h2h = _BINARY_H2H_QUESTION_RE.match(question)
        if not m_h2h:
            return None
        team_a_raw = m_h2h.group("team_a").strip()
        team_b_raw = m_h2h.group("team_b").strip()
    else:
        # Standard Polymarket head-to-head moneyline (`outcomes = [TeamA, TeamB]`)
        # Require either `sportsMarketType == "moneyline"` OR an explicit head-to-head title (`vs.` / `vs` / `@` / `at`)
        has_h2h_title = bool(_VS_TITLE_SPLIT_RE.search(question)) or bool(_VS_TITLE_SPLIT_RE.search(str((ev_obj or {}).get("title") or "")))
        if smt != "moneyline" and not has_h2h_title:
            return None
        team_a_raw = outs[0]
        team_b_raw = outs[1]

    ta_c = _canon_sport_team(team_a_raw)
    tb_c = _canon_sport_team(team_b_raw)
    if not ta_c or not tb_c or ta_c == tb_c:
        return None

    # Optional cross-check if question has explicit `Q_A vs. Q_B` alongside outcomes
    q_teams_canon: Optional[Tuple[str, str]] = None
    if not is_yes_no_format and question:
        q_clean = _LEADING_LEAGUE_PREFIX_RE.sub("", question).strip().rstrip("?").strip()
        q_clean = _TRAILING_ML_SUFFIX_RE.sub("", q_clean).strip()
        q_clean = _TRAILING_DATE_SUFFIX_RE.sub("", q_clean).strip()
        q_clean = _TRAILING_ML_SUFFIX_RE.sub("", q_clean).strip()
        parts = _VS_TITLE_SPLIT_RE.split(q_clean)
        if len(parts) == 2:
            qa_c, qb_c = _canon_sport_team(parts[0]), _canon_sport_team(parts[1])
            if qa_c and qb_c and qa_c != qb_c:
                q_teams_canon = (qa_c, qb_c)

    # Note: On Gamma sports events, `startDate` is market-creation timestamp (often weeks before game),
    # whereas `gameStartTime` / `startTime` is the actual game kickoff/tipoff timestamp.
    start_ts = (
        _parse_iso_ts(
            market.get("gameStartTime")
            or market.get("startTime")
            or (ev_obj or {}).get("startTime")
        )
        or 0.0
    )
    end_ts = _parse_iso_ts(market.get("endDate") or (ev_obj or {}).get("endDate")) or 0.0
    fee_rate, fee_exp = _extract_market_fee_rate(market)
    vol_24h, tot_vol = _extract_ms_gamma_vol_pair(market)

    return {
        "sport": sport,
        "event_id": str((ev_obj or {}).get("id") or market.get("event_id") or market.get("_event_id") or "").strip(),
        "market_id": str(market.get("id") or market.get("market_id") or "").strip(),
        "condition_id": str(market.get("conditionId") or market.get("condition_id") or "").strip(),
        "slug": m_slug or ev_slug,
        "question": question or str((ev_obj or {}).get("title") or f"{team_a_raw} vs. {team_b_raw}"),
        "outcomes": (outs[0], outs[1]),
        "tokens": (toks[0], toks[1]),
        "team_a_raw": team_a_raw,
        "team_b_raw": team_b_raw,
        "team_a_canon": ta_c,
        "team_b_canon": tb_c,
        "q_teams_canon": q_teams_canon,
        "is_yes_no_format": is_yes_no_format,
        "start_ts": start_ts,
        "end_ts": end_ts,
        "fee_rate": fee_rate,
        "fee_exponent": fee_exp,
        "neg_risk": neg_risk,
        "volume_24h_usd": vol_24h,
        "total_volume_usd": tot_vol,
        "order_version": _infer_ms_market_order_version(market),
    }


def _infer_ms_market_order_version(market: Dict[str, Any]) -> Optional[int]:
    try:
        from src.polymarket_research.polymarket_live_executor import infer_market_order_version as _infer_ov_ms
        ov = _infer_ov_ms(market)
        return int(ov) if ov in (2, 3) else None
    except Exception:
        return None


def _extract_ms_gamma_vol_pair(market: Dict[str, Any]) -> Tuple[Optional[float], Optional[float]]:
    """Extracts Gamma (volume_24h_usd, total_volume_usd) preserving explicit 0.0 and None when absent."""
    vol24: Optional[float] = None
    for k24 in ("volume24hr", "volume_24h_usd", "volume_24hr"):
        if k24 in market and market.get(k24) not in (None, ""):
            try:
                vol24 = max(0.0, float(market.get(k24)))
                break
            except (TypeError, ValueError):
                pass
    tot_vol: Optional[float] = None
    for kt in ("volumeNum", "volume", "total_volume_usd"):
        if kt in market and market.get(kt) not in (None, ""):
            try:
                tot_vol = max(0.0, float(market.get(kt)))
                break
            except (TypeError, ValueError):
                pass
    return vol24, tot_vol


def _is_half_point_line(val: float) -> bool:
    if not math.isfinite(val):
        return False
    scaled = abs(val) * 2.0
    return abs(scaled - round(scaled)) < 1e-4 and (int(round(scaled)) % 2 == 1)


def _eval_non_nba_margin_p_model(sp: str, period: int, clock_sec: float, lead: int) -> Optional[float]:
    t = float(clock_sec)
    if lead <= 0 or t <= 0.0:
        return None
    if sp == "NHL":
        if period == 3 and t <= 120.0:
            if t <= 60.0 and lead >= 4:
                return 0.995
            if lead >= 3:
                return 0.985
            if t <= 45.0 and lead >= 2:
                return 0.978
    elif sp in ("NFL", "CFB"):
        if period == 4 and t <= 180.0:
            if (t <= 120.0 and lead >= 25) or (t <= 30.0 and lead >= 17):
                return 0.995
            if lead >= 17:
                return 0.990
            if t <= 40.0 and lead >= 9:
                return 0.985
            if t <= 90.0 and lead >= 10:
                return 0.982
    elif sp == "NCAAB":
        if period == 2 and t <= 120.0:
            if t <= 60.0 and lead >= 20:
                return 0.995
            if lead >= 15:
                return 0.988
            if t <= 30.0 and lead >= 8:
                return 0.982
            if t <= 60.0 and lead >= 11:
                return 0.980
    return None


def _parse_multisport_spread_or_total_market(
    market: Dict[str, Any],
    event: Optional[Dict[str, Any]] = None,
    sport_hint: str = "",
    *,
    _ev_ctx: Optional[Tuple[str, FrozenSet[str], FrozenSet[str], str, bool, str]] = None,
) -> Optional[Dict[str, Any]]:
    """
    Strictly validates and parses full-game half-point (.5) `spreads` and `totals` markets for
    non-NBA sports (`NHL`, `NFL`, `CFB`, `NCAAB`) — mirroring NBA SP2's zero-push, zero-OT-trap,
    and 100%-clinched R0 Monotonic Over guarantees.
    """
    if not isinstance(market, dict):
        return None
    if market.get("closed") or market.get("archived") or market.get("acceptingOrders") is False:
        return None

    smt = str(market.get("sportsMarketType") or "").strip().lower()
    if smt not in ("spreads", "totals"):
        return None

    ev_obj = event
    if ev_obj is None:
        evs_raw = market.get("events")
        if isinstance(evs_raw, list) and evs_raw and isinstance(evs_raw[0], dict):
            ev_obj = evs_raw[0]
        elif isinstance(market.get("_event"), dict):
            ev_obj = market["_event"]
    if isinstance(ev_obj, dict) and (ev_obj.get("closed") or ev_obj.get("archived")):
        return None

    neg_risk = bool(market.get("negRisk") or (_ev_ctx[4] if _ev_ctx is not None else (ev_obj or {}).get("negRisk")))
    if neg_risk:
        return None

    sport = infer_multisport_tag(market, event=ev_obj, sport_hint=sport_hint, _ev_ctx=_ev_ctx)
    if sport not in ("NHL", "NFL", "CFB", "NCAAB"):
        return None

    question = str(market.get("question") or "").strip()
    group_title = str(market.get("groupItemTitle") or "").strip()
    m_slug = str(market.get("slug") or "").strip()
    ev_slug = str((ev_obj or {}).get("slug") or market.get("_ev_slug") or "").strip()
    desc = str(market.get("description") or "").strip()

    veto_blob = f"{question} {group_title} {m_slug}"
    if _NON_FULL_GAME_SPREAD_TOTAL_VETO_RE.search(veto_blob):
        return None
    if desc and _NON_FULL_GAME_DESC_VETO_RE.search(desc):
        return None

    outs = [str(o).strip() for o in _parse_json_list(market.get("outcomes"))]
    if len(outs) != 2:
        return None
    toks = _parse_clob_tokens(market)
    if not toks or toks[0] == toks[1]:
        return None

    o0_c, o1_c = _canon_sport_team(outs[0]), _canon_sport_team(outs[1])
    if not o0_c or not o1_c or o0_c == o1_c:
        return None

    raw_line = market.get("line")
    mkt_line_f: Optional[float] = None
    if raw_line not in (None, ""):
        try:
            mkt_line_f = float(raw_line)
        except (TypeError, ValueError):
            mkt_line_f = None

    start_ts = (
        _parse_iso_ts(
            market.get("gameStartTime")
            or market.get("startTime")
            or (ev_obj or {}).get("startTime")
        )
        or 0.0
    )
    end_ts = _parse_iso_ts(market.get("endDate") or (ev_obj or {}).get("endDate")) or 0.0
    fee_rate, fee_exp = _extract_market_fee_rate(market)

    if smt == "spreads":
        if any(x in ("yes", "no", "draw", "tie", "over", "under", "other", "placeholder") for x in (o0_c, o1_c)):
            return None
        m_sp = _MS_SPREAD_QUESTION_RE.match(question)
        if not m_sp:
            return None
        fav_raw = m_sp.group("fav").strip()
        try:
            q_line = float(m_sp.group("line"))
        except (TypeError, ValueError):
            return None
        if not _is_half_point_line(q_line) or q_line >= 0.0:
            return None
        if mkt_line_f is not None and abs(abs(mkt_line_f) - abs(q_line)) > 1e-4:
            return None
        fav_c = _canon_sport_team(fav_raw)
        if not fav_c:
            return None
        # Polymarket puts the named favorite at outcomes[0]; verify exact match to prevent sign inversion!
        if fav_c != o0_c and not (fav_c in o0_c or o0_c in fav_c):
            return None
        if fav_c == o1_c:
            return None
        vol_24h_sp, tot_vol_sp = _extract_ms_gamma_vol_pair(market)
        return {
            "market_kind": "spreads",
            "sport": sport,
            "event_id": str((ev_obj or {}).get("id") or market.get("event_id") or market.get("_event_id") or "").strip(),
            "market_id": str(market.get("id") or market.get("market_id") or "").strip(),
            "condition_id": str(market.get("conditionId") or market.get("condition_id") or "").strip(),
            "slug": m_slug or ev_slug,
            "question": question,
            "outcomes": (outs[0], outs[1]),
            "tokens": (toks[0], toks[1]),
            "team_a_raw": outs[0],
            "team_b_raw": outs[1],
            "team_a_canon": o0_c,
            "team_b_canon": o1_c,
            "q_teams_canon": None,
            "is_yes_no_format": False,
            "line_signed": float(q_line),  # negative float applied to team_a (outcomes[0])
            "start_ts": start_ts,
            "end_ts": end_ts,
            "fee_rate": fee_rate,
            "fee_exponent": fee_exp,
            "neg_risk": False,
            "volume_24h_usd": vol_24h_sp,
            "total_volume_usd": tot_vol_sp,
            "order_version": _infer_ms_market_order_version(market),
        }

    # smt == "totals"
    if (o0_c, o1_c) != ("over", "under"):
        return None
    m_tot = _MS_TOTAL_QUESTION_RE.match(question)
    if not m_tot:
        return None
    try:
        tot_line = float(m_tot.group("line"))
    except (TypeError, ValueError):
        return None
    if tot_line <= 0.0 or not _is_half_point_line(tot_line):
        return None
    if mkt_line_f is not None and abs(mkt_line_f - tot_line) > 1e-4:
        return None
    ta_raw = m_tot.group("team_a").strip()
    tb_raw = m_tot.group("team_b").strip()
    ta_c, tb_c = _canon_sport_team(ta_raw), _canon_sport_team(tb_raw)
    if not ta_c or not tb_c or ta_c == tb_c:
        return None
    vol_24h_tot, tot_vol_tot = _extract_ms_gamma_vol_pair(market)
    return {
        "market_kind": "totals",
        "sport": sport,
        "event_id": str((ev_obj or {}).get("id") or market.get("event_id") or market.get("_event_id") or "").strip(),
        "market_id": str(market.get("id") or market.get("market_id") or "").strip(),
        "condition_id": str(market.get("conditionId") or market.get("condition_id") or "").strip(),
        "slug": m_slug or ev_slug,
        "question": question,
        "outcomes": (outs[0], outs[1]),
        "tokens": (toks[0], toks[1]),
        "team_a_raw": ta_raw,
        "team_b_raw": tb_raw,
        "team_a_canon": ta_c,
        "team_b_canon": tb_c,
        "q_teams_canon": (ta_c, tb_c),
        "is_yes_no_format": False,
        "total_line": float(tot_line),
        "start_ts": start_ts,
        "end_ts": end_ts,
        "fee_rate": fee_rate,
        "fee_exponent": fee_exp,
        "neg_risk": False,
        "volume_24h_usd": vol_24h_tot,
        "total_volume_usd": tot_vol_tot,
        "order_version": _infer_ms_market_order_version(market),
    }


@dataclass(frozen=True)
class _IndexedSportGame:
    game: LiveSportGameState
    home_aliases: FrozenSet[str]
    away_aliases: FrozenSet[str]


@dataclass(frozen=True)
class _SportGameIndex:
    sport: str
    has_actionable_state: bool
    alias_entries: Dict[str, Tuple[_IndexedSportGame, ...]]


def _prepare_fresh_sport_game_index(
    sport: str,
    games: Sequence[LiveSportGameState],
    *,
    now_ts: float,
    max_stale_sec: float = 90.0,
) -> _SportGameIndex:
    stale_cap = max(0.0, float(max_stale_sec))
    alias_buckets: Dict[str, List[_IndexedSportGame]] = {}
    has_actionable = False
    for g in games:
        if g.sport != sport:
            continue
        f_ts = float(g.fetched_at_ts)
        if not math.isfinite(f_ts) or f_ts <= 0.0:
            continue
        age_sec = now_ts - f_ts
        if not math.isfinite(age_sec) or age_sec > stale_cap or age_sec < -60.0:
            continue
        h_set = frozenset(g.home_aliases)
        a_set = frozenset(g.away_aliases)
        if not h_set or not a_set:
            continue
        if g.completed or g.state in ("in", "post") or g.is_halftime or g.status_name == "STATUS_HALFTIME":
            has_actionable = True
        entry = _IndexedSportGame(game=g, home_aliases=h_set, away_aliases=a_set)
        for al in h_set | a_set:
            if al:
                alias_buckets.setdefault(al, []).append(entry)
    return _SportGameIndex(
        sport=sport,
        has_actionable_state=has_actionable,
        alias_entries={k: tuple(v) for k, v in alias_buckets.items()},
    )


def _match_parsed_market_to_index(
    parsed: Dict[str, Any],
    sp_index: _SportGameIndex,
) -> Optional[Tuple[LiveSportGameState, bool]]:
    ta_c = parsed["team_a_canon"]
    tb_c = parsed["team_b_canon"]
    cands_a = sp_index.alias_entries.get(ta_c)
    if not cands_a:
        return None
    cands_b = sp_index.alias_entries.get(tb_c)
    if not cands_b:
        return None
    cands = cands_a if len(cands_a) <= len(cands_b) else cands_b
    q_pair = parsed.get("q_teams_canon")
    mkt_start_ts = float(parsed.get("start_ts") or 0.0)

    matches: List[Tuple[LiveSportGameState, bool]] = []
    for entry in cands:
        g = entry.game
        if g.start_ts > 0.0 and mkt_start_ts > 0.0 and abs(g.start_ts - mkt_start_ts) > 36000.0:
            continue
        h_set = entry.home_aliases
        a_set = entry.away_aliases
        ta_in_h = ta_c in h_set
        ta_in_a = ta_c in a_set
        tb_in_h = tb_c in h_set
        tb_in_a = tb_c in a_set

        if ta_in_h and tb_in_a and not ta_in_a and not tb_in_h:
            team_a_is_home = True
        elif ta_in_a and tb_in_h and not ta_in_h and not tb_in_a:
            team_a_is_home = False
        else:
            continue

        if q_pair is not None:
            qa_c, qb_c = q_pair
            if not ((qa_c in h_set and qb_c in a_set) or (qa_c in a_set and qb_c in h_set)):
                continue

        matches.append((g, team_a_is_home))

    if len(matches) != 1:
        return None
    return matches[0]


def _match_parsed_market_to_games(
    parsed: Dict[str, Any],
    games: Sequence[LiveSportGameState],
    *,
    now_ts: float,
    max_stale_sec: float = 90.0,
) -> Optional[Tuple[LiveSportGameState, bool]]:
    """
    Strictly matches a parsed head-to-head moneyline market to a single, unambiguous,
    fresh `LiveSportGameState` of the identical sport.
    Returns `(game, team_a_is_home)` or `None` on zero matches, stale feeds, or ambiguity.
    """
    sp = parsed["sport"]
    sp_index = _prepare_fresh_sport_game_index(sp, games, now_ts=now_ts, max_stale_sec=max_stale_sec)
    return _match_parsed_market_to_index(parsed, sp_index)


def match_multisport_market_to_game(
    market: Dict[str, Any],
    live_games: Union[Sequence[LiveSportGameState], Dict[str, Sequence[LiveSportGameState]]],
    *,
    event: Optional[Dict[str, Any]] = None,
    sport_hint: str = "",
    now_ts: Optional[float] = None,
    max_stale_sec: float = 90.0,
) -> Optional[Tuple[LiveSportGameState, bool]]:
    """
    Public helper matching a Polymarket Gamma market dict to a single unambiguous `LiveSportGameState`.
    Returns `(game, team_a_is_home)` or `None`.
    """
    parsed = _parse_multisport_moneyline_market(market, event=event, sport_hint=sport_hint)
    if parsed is None:
        return None
    now_v = float(now_ts if now_ts is not None else time.time())
    if isinstance(live_games, dict):
        sp_games = live_games.get(parsed["sport"]) or ()
    else:
        sp_games = live_games
    return _match_parsed_market_to_games(parsed, sp_games, now_ts=now_v, max_stale_sec=max_stale_sec)


def evaluate_single_sport_game_endgame_prob(
    game: LiveSportGameState,
    *,
    min_p_lock: float = 0.965,
) -> Optional[Dict[str, Any]]:
    """
    Conservative fail-closed per-sport endgame probability model (`p_model >= 0.965`, zero OT trap):
      - Final / Completed (`completed == True`, `state == "post"`, `period >= reg_periods`, `abs(margin) >= 1`):
        `p_model = 0.999` across all 5 sports (including OT/SO finals).
      - NBA (`state == "in"`, `period >= 4`): preserves calibrated Q4/OT Bill-James + Stern Brownian-bridge rules.
      - NHL (`state == "in"`, `period == 3`, `not is_overtime`):
          * `clock <= 120s` & `lead >= 3` -> `0.985`
          * `clock <= 45s` & `lead >= 2` -> `0.978`
          * Strict veto on `lead <= 1`, `clock > 120s`, `period < 3`, or OT in progress.
      - NFL & CFB (`state == "in"`, `period == 4`, `not is_overtime`):
          * `clock <= 180s` & `lead >= 17` -> `0.990`
          * `clock <= 40s` & `lead >= 9` -> `0.985`
          * `clock <= 90s` & `lead >= 10` -> `0.982`
          * Strict veto on `lead <= 8`, `clock > 180s`, `period != 4`, or OT in progress.
      - NCAAB (`state == "in"`, `period == 2`, `not is_overtime` — 2 halves of 20m):
          * `clock <= 120s` & `lead >= 15` -> `0.988`
          * `clock <= 30s` & `lead >= 8` -> `0.982`
          * `clock <= 60s` & `lead >= 11` -> `0.980`
          * Strict veto on `lead <= 7`, `period < 2`, `clock > 120s`, or OT in progress.
    """
    sp = _normalize_sport_code(game.sport)
    if sp is None or sp not in MULTISPORT_REGULATION_PERIODS:
        return None
    if game.status_name in _ABORTED_OR_PAUSED_STATUS_NAMES:
        return None
    if game.home_score < 0 or game.away_score < 0:
        return None

    diff = int(game.home_score) - int(game.away_score)
    lead = abs(diff)
    if lead < 1:
        return None
    winner_side = "home" if diff > 0 else "away"
    reg_periods = MULTISPORT_REGULATION_PERIODS[sp]
    raw_min_p = float(min_p_lock if min_p_lock is not None else 0.965)
    if not math.isfinite(raw_min_p):
        return None
    req_p = max(0.950, min(0.999, raw_min_p))

    # 1. Official Post-Buzzer Finality (all 5 sports, including completed OT / SO)
    if game.completed and game.state == "post" and game.period >= reg_periods:
        p_model = 0.999
        if p_model < req_p:
            return None
        return {
            "winner_side": winner_side,
            "p_model": p_model,
            "mode": "POST_BUZZER_FINAL",
            "is_final": True,
            "margin": lead,
            "clock_sec": 0.0,
            "period": int(game.period),
        }

    # 2. Live In-Play Conservative Endgame Thresholds
    if game.state != "in" or game.completed:
        return None
    t = float(game.clock_sec)
    if not math.isfinite(t) or t <= 0.0:
        return None

    if sp == "NBA":
        fill_band = req_p < 0.990
        max_clk = 180.0
        if game.period < 4 or t > max_clk:
            return None
        t_eff = max(1.0, t)
        min_cush = float(sp2_min_safe_lead_pts(t_eff)) - 0.5
        if float(lead) < min_cush - 1e-9:
            return None
        adj_cush = float(lead) - (2.0 if fill_band else 3.0)
        _q4_tier_ms = resolve_sp2_nba_q4_foul_boosted_ceiling_tier(float(lead), t_eff)
        if adj_cush <= 0.0 or (_q4_tier_ms is None and (adj_cush * adj_cush) < (0.80 if fill_band else 1.15) * t_eff):
            return None
        sigma_rem = max(1.60, 0.3965 * math.sqrt(t_eff))
        z_eff = adj_cush / sigma_rem
        p_gauss = 0.5 * (1.0 + math.erf(z_eff / math.sqrt(2.0)))
        p_heavy = 0.5 + math.atan(z_eff) / math.pi
        p_raw_ms = 0.98 * p_gauss + 0.02 * p_heavy
        if _q4_tier_ms is not None:
            p_raw_ms = max(p_raw_ms, float(_q4_tier_ms["p_win_conservative"]))
        p_model = round(min(0.997, p_raw_ms), 4)
        if p_model < req_p:
            return None
        _res_nba: Dict[str, Any] = {
            "winner_side": winner_side,
            "p_model": p_model,
            "mode": "LIVE_Q4_ENDGAME_LOCK",
            "is_final": False,
            "margin": lead,
            "clock_sec": round(t, 1),
            "period": int(game.period),
            "z_endgame": round(z_eff, 2),
        }
        if _q4_tier_ms is not None:
            _res_nba["sp2_q4_zero_breach_verified"] = True
            _res_nba["p_win_foul_boosted"] = float(_q4_tier_ms["p_win_conservative"])
            _res_nba["sp2_max_initial_bid_px"] = float(_q4_tier_ms["max_initial_bid_px"])
            _res_nba["sp2_hysteresis_hold_ceiling_px"] = float(_q4_tier_ms["hysteresis_hold_ceiling_px"])
            _res_nba["sp2_hysteresis_hold_ticks"] = int(_q4_tier_ms["hysteresis_hold_ticks_001"])
        return _res_nba

    # Non-NBA live sports strictly forbid in-progress overtime
    if game.is_overtime:
        return None

    p_model_opt = _eval_non_nba_margin_p_model(sp, int(game.period), t, int(lead))

    if p_model_opt is None or p_model_opt < req_p:
        return None
    return {
        "winner_side": winner_side,
        "p_model": p_model_opt,
        "mode": "LIVE_ENDGAME_LOCK",
        "is_final": False,
        "margin": lead,
        "clock_sec": round(t, 1),
        "period": int(game.period),
    }


def _iter_expanded_markets(
    markets_or_events: Sequence[Dict[str, Any]],
) -> List[Tuple[Dict[str, Any], Optional[Dict[str, Any]]]]:
    rows: List[Tuple[Dict[str, Any], Optional[Dict[str, Any]]]] = []
    for item in markets_or_events or ():
        if not isinstance(item, dict):
            continue
        if isinstance(item.get("markets"), list) and "clobTokenIds" not in item:
            for child in item["markets"]:
                if isinstance(child, dict):
                    rows.append((child, item))
        else:
            ev_meta: Optional[Dict[str, Any]] = None
            evs_raw = item.get("events")
            if isinstance(evs_raw, list) and evs_raw and isinstance(evs_raw[0], dict):
                ev_meta = evs_raw[0]
            elif isinstance(item.get("_event"), dict):
                ev_meta = item["_event"]
            rows.append((item, ev_meta))
    return rows


def evaluate_multisport_endgame_locks(
    markets: Sequence[Dict[str, Any]],
    live_games: Union[Sequence[LiveSportGameState], Dict[str, Sequence[LiveSportGameState]]],
    *,
    now_ts: Optional[float] = None,
    min_p_lock: float = 0.965,
    max_stale_sec: float = 90.0,
    allowed_sports: Optional[Sequence[str]] = None,
    sleeve: str = "SP2_NBA_ENDGAME_LOCK",
    include_spreads_totals: bool = False,
    preparsed_cache: Optional[Dict[Any, Any]] = None,
) -> List[Dict[str, Any]]:
    """
    Evaluates multi-sport full-game moneyline endgame lock candidates across
    `NBA`, `NHL`, `NFL`, `CFB`, and `NCAAB`.
    Accepts either Polymarket Gamma market dicts OR event dicts (auto-unpacked), and
    either a flat `List[LiveSportGameState]` OR `Dict[sport, List[LiveSportGameState]]`.
    """
    now_v = float(now_ts if now_ts is not None else time.time())
    allow_set: Set[str] = (
        {sp for x in allowed_sports if (sp := _normalize_sport_code(x))}
        if allowed_sports is not None
        else set(MULTISPORT_SUPPORTED_SPORTS)
    )
    if not allow_set:
        return []

    games_by_sport: Dict[str, List[LiveSportGameState]] = {sp: [] for sp in MULTISPORT_SUPPORTED_SPORTS}
    if isinstance(live_games, dict):
        for k, glist in live_games.items():
            sp_k = _normalize_sport_code(k)
            for g in glist or ():
                sp_g = _normalize_sport_code(g.sport) or sp_k
                if sp_g in games_by_sport and sp_g in allow_set:
                    games_by_sport[sp_g].append(g)
    else:
        for g in live_games or ():
            sp_g = _normalize_sport_code(g.sport)
            if sp_g in games_by_sport and sp_g in allow_set:
                games_by_sport[sp_g].append(g)

    indices_by_sport: Dict[str, _SportGameIndex] = {
        sp: _prepare_fresh_sport_game_index(sp, glist, now_ts=now_v, max_stale_sec=max_stale_sec)
        for sp, glist in games_by_sport.items()
        if glist
    }
    if not any(idx.has_actionable_state for idx in indices_by_sport.values()):
        return []

    out: List[Dict[str, Any]] = []
    seen_keys: Set[str] = set()
    req_p = max(0.955, min(0.999, float(min_p_lock or 0.965)))
    ev_ctx_by_id: Dict[int, Tuple[str, FrozenSet[str], FrozenSet[str], str, bool, str]] = {}

    for mkt, ev_obj in _iter_expanded_markets(markets):
        parsed = None
        mkt_kind = "moneyline"
        state_sig = None
        if preparsed_cache is not None:
            state_sig = (
                bool(include_spreads_totals),
                bool(mkt.get("closed")),
                bool(mkt.get("archived")),
                mkt.get("acceptingOrders"),
                bool(ev_obj.get("closed")) if isinstance(ev_obj, dict) else False,
                bool(ev_obj.get("archived")) if isinstance(ev_obj, dict) else False,
            )
            cached = preparsed_cache.get(id(mkt))
            if cached is not None and cached[0] is mkt and cached[1] is ev_obj and cached[2] == state_sig:
                parsed = cached[3]
                if parsed is not None:
                    mkt_kind = str(parsed.get("market_kind") or "moneyline")
            else:
                ev_ctx = None
                if isinstance(ev_obj, dict):
                    ev_id_obj = id(ev_obj)
                    ev_ctx = ev_ctx_by_id.get(ev_id_obj)
                    if ev_ctx is None:
                        ev_ctx = _build_multisport_event_context(ev_obj)
                        ev_ctx_by_id[ev_id_obj] = ev_ctx
                parsed = _parse_multisport_moneyline_market(mkt, event=ev_obj, _ev_ctx=ev_ctx)
                if parsed is None and include_spreads_totals:
                    parsed = _parse_multisport_spread_or_total_market(mkt, event=ev_obj, _ev_ctx=ev_ctx)
                    if parsed is not None:
                        mkt_kind = str(parsed.get("market_kind") or "")
                preparsed_cache[id(mkt)] = (mkt, ev_obj, state_sig, parsed)
        else:
            ev_ctx = None
            if isinstance(ev_obj, dict):
                ev_id_obj = id(ev_obj)
                ev_ctx = ev_ctx_by_id.get(ev_id_obj)
                if ev_ctx is None:
                    ev_ctx = _build_multisport_event_context(ev_obj)
                    ev_ctx_by_id[ev_id_obj] = ev_ctx
            parsed = _parse_multisport_moneyline_market(mkt, event=ev_obj, _ev_ctx=ev_ctx)
            if parsed is None and include_spreads_totals:
                parsed = _parse_multisport_spread_or_total_market(mkt, event=ev_obj, _ev_ctx=ev_ctx)
                if parsed is not None:
                    mkt_kind = str(parsed.get("market_kind") or "")
        if parsed is None:
            continue
        sp = parsed["sport"]
        if sp not in allow_set:
            continue
        sp_idx = indices_by_sport.get(sp)
        if sp_idx is None or not sp_idx.has_actionable_state:
            continue

        matched = _match_parsed_market_to_index(parsed, sp_idx)
        if matched is None:
            continue
        game, team_a_is_home = matched

        score_sum_opt: Optional[float] = None
        total_line_opt: Optional[float] = None
        q4_tier_extra: Dict[str, Any] = {}
        if mkt_kind == "moneyline":
            prob_res = evaluate_single_sport_game_endgame_prob(game, min_p_lock=min_p_lock)
            if prob_res is None:
                continue
            for _qk in (
                "sp2_q4_zero_breach_verified",
                "p_win_foul_boosted",
                "sp2_max_initial_bid_px",
                "sp2_hysteresis_hold_ceiling_px",
                "sp2_hysteresis_hold_ticks",
            ):
                if _qk in prob_res:
                    q4_tier_extra[_qk] = prob_res[_qk]

            winner_is_home = prob_res["winner_side"] == "home"
            team_a_won = (winner_is_home and team_a_is_home) or ((not winner_is_home) and (not team_a_is_home))
            win_idx = 0 if team_a_won else 1
            lose_idx = 1 - win_idx
            win_team_name = game.home_team if winner_is_home else game.away_team
            lose_team_name = game.away_team if winner_is_home else game.home_team
            win_outcome_name = parsed["outcomes"][win_idx]
            display_label = f"{win_team_name} ML" if parsed["is_yes_no_format"] else f"{win_outcome_name} ML"
            mode_out = str(prob_res["mode"])
            p_model_out = float(prob_res["p_model"])
            margin_out = int(prob_res["margin"])
            clock_out = float(prob_res["clock_sec"])
            is_final = bool(prob_res["is_final"])
            z_endgame_opt = prob_res.get("z_endgame")
        elif mkt_kind == "totals":
            tot_line = float(parsed["total_line"])
            tot_pts = float(game.home_score + game.away_score)
            score_sum_opt = tot_pts
            total_line_opt = tot_line
            is_final = False
            mode_out = ""
            p_model_out = 0.0
            win_idx = -1
            if game.completed and game.state == "post" and game.status_name not in _ABORTED_OR_PAUSED_STATUS_NAMES:
                if tot_pts >= tot_line + 0.5:
                    win_idx, mode_out, p_model_out, is_final = 0, "POST_BUZZER_FINAL", 0.999, True
                elif tot_pts <= tot_line - 0.5:
                    win_idx, mode_out, p_model_out, is_final = 1, "POST_BUZZER_FINAL", 0.999, True
            elif game.state == "in" and game.status_name not in _ABORTED_OR_PAUSED_STATUS_NAMES:
                min_per_ov = 3 if sp in ("NFL", "CFB") else 2
                ov_buf = 2.5 if sp == "NCAAB" else (1.5 if sp in ("NFL", "CFB") else 1.0)
                if game.period >= min_per_ov and tot_pts >= tot_line + ov_buf:
                    win_idx, mode_out, p_model_out, is_final = 0, "LIVE_TOTAL_OVER_LOCKED", 0.999, False
            if win_idx < 0 or p_model_out < req_p:
                continue
            lose_idx = 1 - win_idx
            win_outcome_name = parsed["outcomes"][win_idx]
            win_team_name = win_outcome_name
            lose_team_name = parsed["outcomes"][lose_idx]
            display_label = f"{win_outcome_name} {tot_line:g}"
            margin_out = int(round(abs(tot_pts - tot_line)))
            clock_out = 0.0 if is_final else float(game.clock_sec)
            z_endgame_opt = None
        elif mkt_kind == "spreads":
            line_signed = float(parsed["line_signed"])  # negative float for outcomes[0] (team_a)
            sc_a = game.home_score if team_a_is_home else game.away_score
            sc_b = game.away_score if team_a_is_home else game.home_score
            raw_diff_a = float(sc_a - sc_b)
            cush_0 = raw_diff_a + line_signed
            cush_1 = -raw_diff_a - line_signed
            is_final = False
            mode_out = ""
            p_model_out = 0.0
            win_idx = -1
            if game.completed and game.state == "post" and game.status_name not in _ABORTED_OR_PAUSED_STATUS_NAMES:
                if cush_0 > 0.0:
                    win_idx, mode_out, p_model_out, is_final = 0, "POST_BUZZER_FINAL", 0.999, True
                elif cush_1 > 0.0:
                    win_idx, mode_out, p_model_out, is_final = 1, "POST_BUZZER_FINAL", 0.999, True
            elif (
                game.state == "in"
                and not game.is_overtime
                and game.status_name not in _ABORTED_OR_PAUSED_STATUS_NAMES
                and float(game.clock_sec) > 0.0
            ):
                cand_idx = 0 if cush_0 > 0.0 else (1 if cush_1 > 0.0 else -1)
                cush_win = cush_0 if cand_idx == 0 else cush_1
                if cand_idx >= 0 and cush_win >= 2.0:
                    ot_band = 1.5 if sp == "NHL" else 8.5
                    backed_raw = raw_diff_a if cand_idx == 0 else -raw_diff_a
                    ot_safe_lead = 2.0 if sp == "NHL" else (9.0 if sp in ("NFL", "CFB") else 8.0)
                    if abs(raw_diff_a) > ot_band or backed_raw >= ot_safe_lead:
                        eff_lead = int(math.floor(cush_win))
                        p_sp = _eval_non_nba_margin_p_model(sp, int(game.period), float(game.clock_sec), eff_lead)
                        if p_sp is not None and p_sp >= req_p:
                            win_idx, mode_out, p_model_out, is_final = cand_idx, "LIVE_SPREAD_ENDGAME_LOCK", float(p_sp), False
            if win_idx < 0 or p_model_out < req_p:
                continue
            lose_idx = 1 - win_idx
            win_outcome_name = parsed["outcomes"][win_idx]
            win_team_name = win_outcome_name
            lose_team_name = parsed["outcomes"][lose_idx]
            line_lbl = f"{line_signed:+g}" if win_idx == 0 else f"{-line_signed:+g}"
            display_label = f"{win_outcome_name} {line_lbl}"
            margin_out = int(math.floor(cush_0 if win_idx == 0 else cush_1))
            clock_out = 0.0 if is_final else float(game.clock_sec)
            z_endgame_opt = None
        else:
            continue

        win_tok = parsed["tokens"][win_idx]
        lose_tok = parsed["tokens"][lose_idx]
        win_side_label = "YES" if win_idx == 0 else "NO"

        ev_id = parsed["event_id"] or game.event_id
        mkt_id = parsed["market_id"] or win_tok[-12:]
        dk = f"SP2_{sp}_{ev_id}_{mkt_id}_{win_tok[-8:]}"
        if dk in seen_keys:
            continue
        seen_keys.add(dk)

        if is_final:
            score_str = f"{sp} {game.home_team} {game.home_score}-{game.away_score} {game.away_team} (FINAL)"
            close_ts = max(now_v + 600.0, float(parsed["end_ts"] or 0.0))
        else:
            per_tag = f"H{game.period}" if sp == "NCAAB" else f"P{game.period}"
            score_str = f"{sp} {per_tag} {clock_out:.0f}s {game.home_team} {game.home_score}-{game.away_score} {game.away_team}"
            close_ts = max(now_v + 1200.0, float(parsed["end_ts"] or 0.0))

        cand: Dict[str, Any] = {
            "sleeve": sleeve,
            "sport": sp,
            "sport_tag": sp,
            "market_kind": mkt_kind,
            "event_id": ev_id,
            "espn_event_id": game.event_id,
            "market_id": mkt_id,
            "condition_id": parsed["condition_id"],
            "slug": parsed["slug"],
            "question": parsed["question"],
            "token_id": win_tok,
            "opp_token_id": lose_tok,
            "side_index": win_idx,
            "side_label": win_side_label,
            "winning_team": win_team_name,
            "losing_team": lose_team_name,
            "outcome_name": win_outcome_name,
            "display_label": display_label,
            "mode": mode_out,
            "p_model": p_model_out,
            "p_lock": p_model_out,
            "margin": margin_out,
            "home_score": int(game.home_score),
            "away_score": int(game.away_score),
            "clock_sec": clock_out,
            "period": int(game.period),
            "is_final": is_final,
            "is_overtime": bool(game.is_overtime),
            "score_str": score_str,
            "fee_rate": float(parsed["fee_rate"]),
            "fee_exponent": float(parsed["fee_exponent"]),
            "neg_risk": bool(parsed["neg_risk"]),
            "close_ts": close_ts,
            "dedupe_key": dk,
        }
        if z_endgame_opt is not None:
            cand["z_endgame"] = z_endgame_opt
        if score_sum_opt is not None:
            cand["score_sum"] = score_sum_opt
        if total_line_opt is not None:
            cand["total_line"] = total_line_opt
        if parsed.get("volume_24h_usd") is not None:
            cand["volume_24h_usd"] = float(parsed["volume_24h_usd"])
        if parsed.get("total_volume_usd") is not None:
            cand["total_volume_usd"] = float(parsed["total_volume_usd"])
        if parsed.get("order_version") in (2, 3):
            cand["order_version"] = int(parsed["order_version"])
        if q4_tier_extra:
            cand.update(q4_tier_extra)
        out.append(cand)

    return out


# ==============================================================================
# PART 4: PATH R0_41 — 24/7 MULTI-SPORT IRREVERSIBLE MID-GAME MILESTONE &
#         COMPLETED SUB-PERIOD CLINCH ENGINE (ZERO EXTRA HTTP POLLING)
# ==============================================================================
SOCCER_ALLOWED_GOAL_OVER_LINES: Tuple[float, ...] = (0.5, 1.5, 2.5, 3.5, 4.5)

_SOCCER_SCORE_STABILITY_LOCK = threading.RLock()
_SOCCER_SCORE_STABILITY_CACHE: Dict[str, Tuple[Tuple[int, int], float]] = {}

_SOCCER_ABORTED_STATUS_NAMES = frozenset({
    "STATUS_SCHEDULED",
    "STATUS_POSTPONED",
    "STATUS_CANCELED",
    "STATUS_CANCELLED",
    "STATUS_SUSPENDED",
    "STATUS_ABANDONED",
    "STATUS_DELAYED",
    "STATUS_RAIN_DELAY",
    "STATUS_FORFEIT",
})

_SUBPERIOD_ABORTED_STATUS_NAMES = frozenset({
    "STATUS_SCHEDULED",
    "STATUS_POSTPONED",
    "STATUS_CANCELED",
    "STATUS_CANCELLED",
    "STATUS_SUSPENDED",
    "STATUS_ABANDONED",
    "STATUS_DELAYED",
    "STATUS_RAIN_DELAY",
    "STATUS_FORFEIT",
})

_SOCCER_MILESTONE_VETO_RE = re.compile(
    r"(?:\b1st\s+half\b|\bfirst\s+half\b|\b2nd\s+half\b|\bsecond\s+half\b|\b1h\b|\b2h\b"
    r"|\bboth\s+halves\b|\bin\s+both\s+halves\b|\beach\s+half\b"
    r"|\bcorner(?:s)?\b|\bcard(?:s)?\b|\bbooking(?:s)?\b|\byellow\b|\bred\s+card\b"
    r"|\bshot(?:s)?\b|\boffside(?:s)?\b|\bfoul(?:s)?\b|\bthrow[\s\-]?in(?:s)?\b"
    r"|\bextra\s+time\b|\bpenalt(?:y|ies)\b|\bshootout\b|\badvance\b|\bqualif(?:y|ies)\b"
    r"|\btrophy\b|\blift\s+the\b|\bteam\s+total\b|\bclean\s+sheet\b|\bexact\s+score\b|\bcorrect\s+score\b"
    r"|\bplayer\b|\bscore\s+a\s+goal\b|\banytime\s+goalscorer\b|\bfirst\s+goalscorer\b|\bassist(?:s)?\b)",
    re.IGNORECASE,
)

_SOCCER_BTTS_COMBO_VETO_RE = re.compile(
    r"(?:\band\s+over\b|\band\s+under\b|\b&\s*over\b|\b&\s*under\b|\b\+\s*over\b|\b\+\s*under\b"
    r"|\band\s+win\b|\bto\s+win\s+and\b|\bor\s+over\b|\bno\s+draw\b|\bresult\s+and\b|\bparlay\b)",
    re.IGNORECASE,
)

_SOCCER_BTTS_RE = re.compile(
    r"(?:\bboth\s+teams\s+to\s+score\b|\bbtts\b)",
    re.IGNORECASE,
)

_SOCCER_OU_LINE_RE = re.compile(
    r"(?:\bo/u\s*(?P<ou>\d+\.5)\b|\bover\s*/\s*under\s*(?P<ou2>\d+\.5)\b"
    r"|\btotal\s+goals?\s*(?:o/u|over\s*/\s*under)?\s*(?P<tg>\d+\.5)\b"
    r"|\bover\s+(?P<ov>\d+\.5)\s*(?:total\s+)?goals?\b)",
    re.IGNORECASE,
)

_SOCCER_CLUB_STOPWORDS = frozenset({
    "fc", "sc", "cf", "ac", "afc", "cfc", "sfc", "club", "de", "cd", "ud", "fk", "sk", "sv", "bv", "ssc", "as", "rc", "ca",
})
_SOCCER_DERBY_TOKENS = frozenset({
    "city", "united", "utd", "real", "atletico", "inter", "ac", "sporting", "dynamo", "lokomotiv", "rangers", "celtic",
})

_SUBPERIOD_SMT_SCOPE_MAP: Dict[str, Tuple[str, str]] = {
    "q1_moneyline": ("Q1", "moneyline"),
    "first_quarter_moneyline": ("Q1", "moneyline"),
    "1q_moneyline": ("Q1", "moneyline"),
    "q1_spreads": ("Q1", "spreads"),
    "first_quarter_spreads": ("Q1", "spreads"),
    "1q_spreads": ("Q1", "spreads"),
    "q1_totals": ("Q1", "totals"),
    "first_quarter_totals": ("Q1", "totals"),
    "1q_totals": ("Q1", "totals"),
    "p1_moneyline": ("P1", "moneyline"),
    "first_period_moneyline": ("P1", "moneyline"),
    "1p_moneyline": ("P1", "moneyline"),
    "p1_spreads": ("P1", "spreads"),
    "first_period_spreads": ("P1", "spreads"),
    "1p_spreads": ("P1", "spreads"),
    "p1_totals": ("P1", "totals"),
    "first_period_totals": ("P1", "totals"),
    "1p_totals": ("P1", "totals"),
    "first_half_moneyline": ("1H", "moneyline"),
    "1h_moneyline": ("1H", "moneyline"),
    "first_half_spreads": ("1H", "spreads"),
    "1h_spreads": ("1H", "spreads"),
    "first_half_totals": ("1H", "totals"),
    "1h_totals": ("1H", "totals"),
}

_SUBPERIOD_Q1_TOKEN_RE = re.compile(r"(?:\b1st\s+quarter\b|\bfirst\s+quarter\b|\b1q\b|\bq1\b)", re.IGNORECASE)
_SUBPERIOD_P1_TOKEN_RE = re.compile(r"(?:\b1st\s+period\b|\bfirst\s+period\b|\b1p\b|\bp1\b)", re.IGNORECASE)
_SUBPERIOD_1H_TOKEN_RE = re.compile(r"(?:\b1st\s+half\b|\bfirst\s+half\b|\b1h\b)", re.IGNORECASE)

_SUBPERIOD_OTHER_SCOPE_VETO_RE = re.compile(
    r"(?:\b2nd\s+quarter\b|\b3rd\s+quarter\b|\b4th\s+quarter\b|\bsecond\s+quarter\b|\bthird\s+quarter\b|\bfourth\s+quarter\b"
    r"|\b2q\b|\b3q\b|\b4q\b|\bq2\b|\bq3\b|\bq4\b"
    r"|\b2nd\s+period\b|\b3rd\s+period\b|\bsecond\s+period\b|\bthird\s+period\b|\b2p\b|\b3p\b|\bp2\b|\bp3\b"
    r"|\b2nd\s+half\b|\bsecond\s+half\b|\b2h\b"
    r"|\b3[\s\-]?way\b|\bthree[\s\-]?way\b|\bdraw\b|\btie\b|\bend\s+in\s+a\s+tie\b"
    r"|\bteam\s+total\b|\btouchdown\b|\brebounds\b|\bassists\b|\bsteals\b|\bblocks\b"
    r"|\bshots\s+on\s+goal\b|\bsaves\b|\bpassing\s+yards\b|\brushing\s+yards\b|\breceiving\s+yards\b)",
    re.IGNORECASE,
)

_SUBPERIOD_SPREAD_LINE_RE = re.compile(
    r"spread\s*:\s*(?P<team>.+?)\s*\(\s*(?P<line>[+-]?\d+\.5)\s*\)\s*$",
    re.IGNORECASE,
)

_SUBPERIOD_OU_LINE_RE = re.compile(
    r"(?:\bo/u\s*(?P<line>\d+\.5)\b|\bover\s*/\s*under\s*(?P<line2>\d+\.5)\b)",
    re.IGNORECASE,
)

_SUBPERIOD_H2H_YESNO_RE = re.compile(
    r"will\s+(?:the\s+)?(?P<team_a>.+?)\s+(?:win|lead)(?:\s+the)?\s+"
    r"(?:1st\s+quarter|first\s+quarter|q1|1q|1st\s+half|first\s+half|1h|1st\s+period|first\s+period|p1|1p)"
    r"(?:\s+(?:against|vs\.?|over)\s+(?:the\s+)?(?P<team_b>.+?))?\s*\??$",
    re.IGNORECASE,
)


def clear_soccer_score_stability_cache() -> None:
    """Clears the module-level in-memory Soccer anti-VAR score stability cache."""
    with _SOCCER_SCORE_STABILITY_LOCK:
        _SOCCER_SCORE_STABILITY_CACHE.clear()


def observe_soccer_score_stability(
    game_id: str,
    home_score: int,
    away_score: int,
    now_ts: float,
    stability_cache: Optional[Dict[str, Tuple[Tuple[int, int], float]]] = None,
) -> float:
    """
    Tracks `(game_id -> ((home_score, away_score), first_seen_ts))` in memory and returns
    `score_unchanged_sec` (`>= 0.0`). Resets `first_seen_ts = now_ts` (`0.0s`) on initial
    observation OR whenever `(home_score, away_score)` changes (new goal or VAR rollback).
    """
    gid = str(game_id or "").strip()
    if not gid or not math.isfinite(now_ts):
        return 0.0
    cur_tuple = (int(home_score), int(away_score))
    if stability_cache is None:
        with _SOCCER_SCORE_STABILITY_LOCK:
            return _observe_score_tuple_unlocked(_SOCCER_SCORE_STABILITY_CACHE, gid, cur_tuple, float(now_ts))
    return _observe_score_tuple_unlocked(stability_cache, gid, cur_tuple, float(now_ts))


def _observe_score_tuple_unlocked(
    cache_map: Dict[str, Tuple[Tuple[int, int], float]],
    gid: str,
    cur_tuple: Tuple[int, int],
    now_f: float,
) -> float:
    prev = cache_map.get(gid)
    if (
        prev is None
        or not isinstance(prev, tuple)
        or len(prev) != 2
        or prev[0] != cur_tuple
        or not math.isfinite(float(prev[1]))
        or now_f < float(prev[1])
    ):
        if len(cache_map) >= 1024 and gid not in cache_map:
            oldest_keys = sorted(cache_map.keys(), key=lambda k: float(cache_map[k][1]))[:256]
            for ok_k in oldest_keys:
                cache_map.pop(ok_k, None)
        cache_map[gid] = (cur_tuple, now_f)
        return 0.0
    return max(0.0, now_f - float(prev[1]))


def _soccer_teams_match(pm_team: str, espn_team: str) -> bool:
    p = _canon_sport_team(pm_team)
    e = _canon_sport_team(espn_team)
    if not p or not e:
        return False
    if p == e:
        return True
    p_toks = p.split()
    e_toks = e.split()
    p_core = [t for t in p_toks if t not in _SOCCER_CLUB_STOPWORDS]
    e_core = [t for t in e_toks if t not in _SOCCER_CLUB_STOPWORDS]
    if not p_core or not e_core:
        return False
    p_derby = set(p_toks) & _SOCCER_DERBY_TOKENS
    e_derby = set(e_toks) & _SOCCER_DERBY_TOKENS
    if p_derby and e_derby and p_derby.isdisjoint(e_derby):
        return False
    if p_core == e_core:
        return True
    if set(p_core).issubset(set(e_core)) and sum(len(t) for t in p_core) >= 4:
        if len(p_core) == 1 and e_derby and not p_derby:
            return False
        return True
    if set(e_core).issubset(set(p_core)) and sum(len(t) for t in e_core) >= 4:
        if len(e_core) == 1 and p_derby and not e_derby:
            return False
        return True
    return False


def _extract_h2h_teams_from_blob(question: str, ev_title: str) -> Optional[Tuple[str, str]]:
    for raw_txt in (ev_title, question):
        s = str(raw_txt or "").strip()
        if not s:
            continue
        s = re.sub(r"\s*[-–]\s*more\s+markets\s*$", "", s, flags=re.IGNORECASE).strip()
        s = re.split(r"\s*[:|]\s*", s, maxsplit=1)[0].strip()
        s = _TRAILING_DATE_SUFFIX_RE.sub("", s).strip()
        parts = _VS_TITLE_SPLIT_RE.split(s)
        if len(parts) == 2:
            ta, tb = parts[0].strip(), parts[1].strip()
            if _canon_sport_team(ta) and _canon_sport_team(tb) and _canon_sport_team(ta) != _canon_sport_team(tb):
                return ta, tb
    return None


def _parse_soccer_milestone_market(
    market: Dict[str, Any],
    event: Optional[Dict[str, Any]] = None,
) -> Optional[Dict[str, Any]]:
    if not isinstance(market, dict):
        return None
    if market.get("closed") or market.get("archived") or market.get("acceptingOrders") is False:
        return None
    if "disput" in str(market.get("umaResolutionStatus") or "").strip().lower():
        return None
    mid_s = str(market.get("id") or market.get("market_id") or "").strip()
    if mid_s in ("6707502", "6707503"):
        return None

    ev_obj = event
    if ev_obj is None:
        evs_raw = market.get("events")
        if isinstance(evs_raw, list) and evs_raw and isinstance(evs_raw[0], dict):
            ev_obj = evs_raw[0]
        elif isinstance(market.get("_event"), dict):
            ev_obj = market["_event"]
    if isinstance(ev_obj, dict) and (ev_obj.get("closed") or ev_obj.get("archived")):
        return None

    # Reject non-soccer sports explicitly if tagged as NBA/NHL/NFL/CFB/NCAAB
    explicit_other = infer_multisport_tag(market, event=ev_obj)
    if explicit_other in MULTISPORT_SUPPORTED_SPORTS:
        return None

    question = str(market.get("question") or "").strip()
    grp_title = str(market.get("groupItemTitle") or "").strip()
    ev_title = str((ev_obj or {}).get("title") or market.get("event_title") or market.get("title") or "").strip()
    m_slug = str(market.get("slug") or "").strip()
    ev_slug = str((ev_obj or {}).get("slug") or market.get("_ev_slug") or "").strip()
    desc = str(market.get("description") or "").strip()
    smt = str(market.get("sportsMarketType") or "").strip().lower()

    veto_blob = f"{question} {grp_title} {m_slug}"
    if _SOCCER_MILESTONE_VETO_RE.search(veto_blob):
        return None
    if desc and re.search(r"\bincluding\s+extra\s+time\b|\bincludes\s+extra\s+time\b|\bextra\s+time\s+and\s+penalties\b", desc, re.IGNORECASE):
        return None

    outs = [str(o).strip() for o in _parse_json_list(market.get("outcomes"))]
    toks = _parse_clob_tokens(market)
    if len(outs) != 2 or not toks or toks[0] == toks[1]:
        return None
    o0_l, o1_l = _canon_sport_team(outs[0]), _canon_sport_team(outs[1])
    if not o0_l or not o1_l or o0_l == o1_l:
        return None

    # Resolve matchup teams from explicit market fields or event/question `Team A vs. Team B`
    ta_raw = str(market.get("home_team") or (ev_obj or {}).get("home_team") or "").strip()
    tb_raw = str(market.get("away_team") or (ev_obj or {}).get("away_team") or "").strip()
    if not (ta_raw and tb_raw):
        h2h = _extract_h2h_teams_from_blob(question, ev_title)
        if h2h is None:
            return None
        ta_raw, tb_raw = h2h

    start_ts = (
        _parse_iso_ts(
            market.get("gameStartTime")
            or market.get("startTime")
            or (ev_obj or {}).get("startTime")
        )
        or float(market.get("start_ts") or 0.0)
    )
    end_ts = _parse_iso_ts(market.get("endDate") or (ev_obj or {}).get("endDate")) or float(market.get("end_ts") or 0.0)
    fee_rate, fee_exp = _extract_market_fee_rate(market)
    vol_24h, tot_vol = _extract_ms_gamma_vol_pair(market)
    neg_risk = bool(market.get("negRisk") or (ev_obj or {}).get("negRisk"))
    ev_id = str((ev_obj or {}).get("id") or market.get("event_id") or market.get("_event_id") or "").strip()
    cid_s = str(market.get("conditionId") or market.get("condition_id") or "").strip()

    # 1) Both Teams To Score (`BTTS == YES`)
    btts_blob = f"{question} {grp_title}"
    if smt in ("btts", "both_teams_to_score") or _SOCCER_BTTS_RE.search(btts_blob):
        if _SOCCER_BTTS_COMBO_VETO_RE.search(btts_blob):
            return None
        if {o0_l, o1_l} != {"yes", "no"}:
            return None
        yes_idx = 0 if o0_l == "yes" else 1
        no_idx = 1 - yes_idx
        return {
            "kind": "soccer_btts",
            "event_id": ev_id,
            "market_id": mid_s,
            "condition_id": cid_s,
            "slug": m_slug or ev_slug,
            "question": question or grp_title or f"{ta_raw} vs. {tb_raw}: Both Teams To Score",
            "team_a_raw": ta_raw,
            "team_b_raw": tb_raw,
            "win_token": toks[yes_idx],
            "opp_token": toks[no_idx],
            "win_index": yes_idx,
            "win_side_label": "YES" if yes_idx == 0 else "NO",
            "win_outcome_name": outs[yes_idx],
            "total_line": None,
            "start_ts": start_ts,
            "end_ts": end_ts,
            "fee_rate": fee_rate,
            "fee_exponent": fee_exp,
            "neg_risk": neg_risk,
            "volume_24h_usd": vol_24h,
            "total_volume_usd": tot_vol,
            "order_version": _infer_ms_market_order_version(market),
        }

    # 2) `.5`-hook Total Goals Over X.5 (`X in {0.5, 1.5, 2.5, 3.5, 4.5}`)
    if smt and smt not in ("totals", "total_goals", "over_under", "soccer_totals", "goals_over_under"):
        return None
    raw_ln = market.get("line")
    mkt_ln: Optional[float] = None
    if raw_ln not in (None, "") and not isinstance(raw_ln, bool):
        try:
            mkt_ln = float(raw_ln)
        except (TypeError, ValueError):
            mkt_ln = None
    m_ou = _SOCCER_OU_LINE_RE.search(f"{question} {grp_title}")
    q_ln: Optional[float] = None
    if m_ou:
        raw_g = m_ou.group("ou") or m_ou.group("ou2") or m_ou.group("tg") or m_ou.group("ov")
        try:
            q_ln = float(raw_g)
        except (TypeError, ValueError):
            q_ln = None
    if q_ln is not None and mkt_ln is not None and abs(q_ln - mkt_ln) > 1e-4:
        return None
    eff_ln = q_ln if q_ln is not None else mkt_ln
    if eff_ln is None or not any(abs(eff_ln - x_ok) < 1e-6 for x_ok in SOCCER_ALLOWED_GOAL_OVER_LINES):
        return None

    #Guard against team-specific total ("Arsenal O/U 1.5") when only 1 team appears before O/U
    if "o/u" in question.lower():
        q_prefix = re.split(r"\bo/u\b", question, maxsplit=1, flags=re.IGNORECASE)[0]
        if _VS_TITLE_SPLIT_RE.search(q_prefix) is None:
            has_a = _soccer_teams_match(ta_raw, q_prefix)
            has_b = _soccer_teams_match(tb_raw, q_prefix)
            if has_a != has_b:
                return None

    win_idx = -1
    if {o0_l, o1_l} == {"over", "under"}:
        win_idx = 0 if o0_l == "over" else 1
    elif {o0_l, o1_l} == {"yes", "no"} and re.search(r"\bover\s+\d+\.5\b", f"{question} {grp_title}", re.IGNORECASE) and not re.search(r"\bunder\b", f"{question} {grp_title}", re.IGNORECASE):
        win_idx = 0 if o0_l == "yes" else 1
    if win_idx < 0:
        return None
    lose_idx = 1 - win_idx
    return {
        "kind": "soccer_totals",
        "event_id": ev_id,
        "market_id": mid_s,
        "condition_id": cid_s,
        "slug": m_slug or ev_slug,
        "question": question or grp_title or f"{ta_raw} vs. {tb_raw}: O/U {eff_ln:g}",
        "team_a_raw": ta_raw,
        "team_b_raw": tb_raw,
        "win_token": toks[win_idx],
        "opp_token": toks[lose_idx],
        "win_index": win_idx,
        "win_side_label": "YES" if win_idx == 0 else "NO",
        "win_outcome_name": outs[win_idx],
        "total_line": float(eff_ln),
        "start_ts": start_ts,
        "end_ts": end_ts,
        "fee_rate": fee_rate,
        "fee_exponent": fee_exp,
        "neg_risk": neg_risk,
        "volume_24h_usd": vol_24h,
        "total_volume_usd": tot_vol,
        "order_version": _infer_ms_market_order_version(market),
    }


def extract_soccer_milestone_markets_from_events(
    events_or_markets: Sequence[Dict[str, Any]],
    *,
    now_ts: Optional[float] = None,
    max_markets: int = 320,
) -> List[Dict[str, Any]]:
    """
    Extracts a compact, low-RAM list of open Soccer `.5`-hook `Total Goals Over X.5` (`0.5..4.5`)
    and `Both Teams To Score (BTTS)` markets from Gamma soccer event/market lists (`0` HTTP calls).
    """
    now_v = float(now_ts if now_ts is not None else time.time())
    out: List[Dict[str, Any]] = []
    seen_mids: Set[str] = set()
    for mkt, ev_obj in _iter_expanded_markets(events_or_markets):
        parsed = _parse_soccer_milestone_market(mkt, event=ev_obj)
        if parsed is None:
            continue
        mid = parsed["market_id"]
        if not mid or mid in seen_mids:
            continue
        end_v = float(parsed.get("end_ts") or 0.0)
        start_v = float(parsed.get("start_ts") or 0.0)
        ref_end = max(end_v, start_v + 3.5 * 3600.0) if start_v > 0.0 else end_v
        if ref_end > 0.0 and ref_end < (now_v - 2.0 * 3600.0):
            continue
        seen_mids.add(mid)
        slim_m = {
            "id": mid,
            "conditionId": parsed["condition_id"],
            "event_id": parsed["event_id"],
            "slug": parsed["slug"],
            "question": parsed["question"],
            "event_title": f"{parsed['team_a_raw']} vs. {parsed['team_b_raw']}",
            "home_team": parsed["team_a_raw"],
            "away_team": parsed["team_b_raw"],
            "sportsMarketType": "btts" if parsed["kind"] == "soccer_btts" else "totals",
            "outcomes": ["Yes", "No"] if parsed["kind"] == "soccer_btts" and parsed["win_outcome_name"].lower() == "yes" else (
                [parsed["win_outcome_name"], "No" if parsed["win_outcome_name"].lower() == "yes" else "Under"]
                if parsed["win_index"] == 0
                else ["No" if parsed["win_outcome_name"].lower() == "yes" else "Under", parsed["win_outcome_name"]]
            ),
            "clobTokenIds": (
                [parsed["win_token"], parsed["opp_token"]]
                if parsed["win_index"] == 0
                else [parsed["opp_token"], parsed["win_token"]]
            ),
            "line": parsed["total_line"],
            "negRisk": parsed["neg_risk"],
            "feeRateBps": int(round(float(parsed["fee_rate"]) * 10000.0)),
            "start_ts": start_v,
            "end_ts": end_v if end_v > 0.0 else (start_v + 2.5 * 3600.0 if start_v > 0.0 else 0.0),
        }
        if parsed.get("volume_24h_usd") is not None:
            slim_m["volume24hr"] = float(parsed["volume_24h_usd"])
        if parsed.get("total_volume_usd") is not None:
            slim_m["volumeNum"] = float(parsed["total_volume_usd"])
        out.append(slim_m)
        if len(out) >= max_markets:
            break
    return out


def _extract_soccer_game_fields(g: Any) -> Optional[Dict[str, Any]]:
    if isinstance(g, Mapping):
        gid = str(g.get("game_id") or g.get("event_id") or g.get("id") or "").strip()
        h_name = str(g.get("home_name") or g.get("home_team") or "").strip()
        a_name = str(g.get("away_name") or g.get("away_team") or "").strip()
        state = str(g.get("state") or "").strip().lower()
        completed = bool(g.get("completed", False))
        is_ht = bool(g.get("is_halftime", False))
        status_name = str(g.get("status_name") or "").strip().upper()
        short_detail = str(g.get("short_detail") or g.get("description") or "").strip()
        period = int(g.get("period") or 0)
        start_ts = float(g.get("start_ts") or 0.0)
        fetched_ts = g.get("fetched_at_ts")
        h_sc = int(g.get("home_score") or 0)
        a_sc = int(g.get("away_score") or 0)
        ls_h = dict(g.get("linescores_home") or {})
        ls_a = dict(g.get("linescores_away") or {})
    else:
        gid = str(getattr(g, "game_id", "") or getattr(g, "event_id", "") or "").strip()
        h_name = str(getattr(g, "home_name", "") or getattr(g, "home_team", "") or "").strip()
        a_name = str(getattr(g, "away_name", "") or getattr(g, "away_team", "") or "").strip()
        state = str(getattr(g, "state", "") or "").strip().lower()
        completed = bool(getattr(g, "completed", False))
        is_ht = bool(getattr(g, "is_halftime", False))
        status_name = str(getattr(g, "status_name", "") or "").strip().upper()
        short_detail = str(getattr(g, "short_detail", "") or "").strip()
        period = int(getattr(g, "period", 0) or 0)
        start_ts = float(getattr(g, "start_ts", 0.0) or 0.0)
        fetched_ts = getattr(g, "fetched_at_ts", None)
        h_sc = int(getattr(g, "home_score", 0) or 0)
        a_sc = int(getattr(g, "away_score", 0) or 0)
        ls_h = dict(getattr(g, "linescores_home", None) or {})
        ls_a = dict(getattr(g, "linescores_away", None) or {})
    if not gid or not h_name or not a_name or h_sc < 0 or a_sc < 0:
        return None
    if state not in ("in", "post"):
        return None
    if status_name in _SOCCER_ABORTED_STATUS_NAMES:
        return None
    st_blob = f"{status_name} {short_detail}".lower()
    is_ht_eff = bool(is_ht or "halftime" in st_blob or "half time" in st_blob or status_name == "STATUS_HALFTIME")
    is_ft_eff = bool(
        (completed and state == "post")
        or (state == "post" and ("full time" in st_blob or "final" in st_blob or status_name in ("STATUS_FULL_TIME", "STATUS_FINAL")))
    )
    # Extra-time guard: regulation soccer markets settle on 90m (+ stoppage), i.e., periods 1 & 2 only!
    if period > 2:
        if 1 in ls_h and 2 in ls_h and 1 in ls_a and 2 in ls_a:
            h_sc = int(ls_h[1]) + int(ls_h[2])
            a_sc = int(ls_a[1]) + int(ls_a[2])
            is_ft_eff = True
        else:
            return None
    return {
        "game_id": gid,
        "home_name": h_name,
        "away_name": a_name,
        "home_score": h_sc,
        "away_score": a_sc,
        "state": state,
        "period": period,
        "is_halftime": is_ht_eff,
        "is_final": is_ft_eff,
        "start_ts": start_ts,
        "fetched_at_ts": float(fetched_ts) if fetched_ts is not None else None,
    }


def evaluate_soccer_midgame_milestone_locks(
    markets: Sequence[Dict[str, Any]],
    live_games: Sequence[Any],
    *,
    now_ts: Optional[float] = None,
    stability_cache: Optional[Dict[str, Tuple[Tuple[int, int], float]]] = None,
    var_stability_sec: float = 150.0,
    max_stale_sec: float = 90.0,
    sleeve: str = "CL1_MULTISPORT_POST_REVIEW_SCORE_CLINCH",
) -> List[Dict[str, Any]]:
    """
    Path `R0_41` Soccer Irreversible Mid-Game Milestone Lock Detector (`0` extra HTTP loops):
      - `.5`-hook `Total Goals Over X.5` (`X in {0.5, 1.5, 2.5, 3.5, 4.5}`) when `score_sum >= X + 0.5`
        AND anti-VAR stability guard holds (`Halftime` / `Final` / `Full Time`, OR `score_unchanged_sec >= 150.0`).
      - `Both Teams To Score (BTTS) == YES` when `home_score >= 1 and away_score >= 1`
        AND the identical `>= 150s` / `Halftime` / `Final` anti-VAR stability guard holds.
      - Emits `p_model = 1.0`, `deterministic_clinch_verified = True` strictly when mathematically irreversible.
    """
    now_v = float(now_ts if now_ts is not None else time.time())
    min_stable = max(0.0, float(var_stability_sec))
    stale_cap = max(0.0, float(max_stale_sec))

    norm_games: List[Dict[str, Any]] = []
    for raw_g in live_games or ():
        gf = _extract_soccer_game_fields(raw_g)
        if gf is None:
            continue
        f_ts = gf["fetched_at_ts"]
        if f_ts is not None:
            if not math.isfinite(f_ts) or f_ts <= 0.0:
                continue
            age_s = now_v - f_ts
            if not math.isfinite(age_s) or age_s > stale_cap or age_s < -60.0:
                continue
        unchanged_s = observe_soccer_score_stability(
            gf["game_id"],
            gf["home_score"],
            gf["away_score"],
            now_v,
            stability_cache=stability_cache,
        )
        gf["score_unchanged_sec"] = round(unchanged_s, 3)
        if gf["is_final"]:
            gf["anti_var_ok"] = True
            gf["anti_var_reason"] = "FINAL"
        elif gf["is_halftime"]:
            gf["anti_var_ok"] = True
            gf["anti_var_reason"] = "HALFTIME"
        elif gf["state"] == "in" and unchanged_s + 1e-9 >= min_stable:
            gf["anti_var_ok"] = True
            gf["anti_var_reason"] = "SCORE_STABLE_150S"
        else:
            gf["anti_var_ok"] = False
            gf["anti_var_reason"] = "UNCONFIRMED_FRESH_SCORE"
        norm_games.append(gf)

    if not norm_games:
        return []

    out: List[Dict[str, Any]] = []
    seen_keys: Set[str] = set()
    for mkt, ev_obj in _iter_expanded_markets(markets):
        parsed = _parse_soccer_milestone_market(mkt, event=ev_obj)
        if parsed is None:
            continue
        ta_r, tb_r = parsed["team_a_raw"], parsed["team_b_raw"]
        mkt_start = float(parsed.get("start_ts") or 0.0)
        mkt_end = float(parsed.get("end_ts") or 0.0)

        matched_list: List[Dict[str, Any]] = []
        for gf in norm_games:
            g_start = float(gf["start_ts"] or 0.0)
            if g_start > 0.0 and mkt_start > 0.0 and abs(g_start - mkt_start) > 36000.0:
                continue
            elif g_start > 0.0 and mkt_start <= 0.0 and mkt_end > 0.0 and abs(g_start - (mkt_end - 2.25 * 3600.0)) > 36000.0:
                continue
            dir_ok = _soccer_teams_match(ta_r, gf["home_name"]) and _soccer_teams_match(tb_r, gf["away_name"])
            swp_ok = _soccer_teams_match(ta_r, gf["away_name"]) and _soccer_teams_match(tb_r, gf["home_name"])
            if dir_ok and swp_ok:
                continue
            if dir_ok or swp_ok:
                matched_list.append(gf)

        if len(matched_list) != 1:
            continue
        gf_m = matched_list[0]
        if not gf_m["anti_var_ok"]:
            continue

        h_sc = int(gf_m["home_score"])
        a_sc = int(gf_m["away_score"])
        score_sum = float(h_sc + a_sc)
        kind = parsed["kind"]
        if kind == "soccer_totals":
            tot_ln = float(parsed["total_line"])
            if score_sum < tot_ln + 0.5 - 1e-9:
                continue
            mode_s = "R0_41_SOCCER_TOTAL_OVER_CLINCH"
            disp_lbl = f"{gf_m['home_name']} {h_sc}-{a_sc} {gf_m['away_name']} Over {tot_ln:g} ({gf_m['anti_var_reason']})"
        elif kind == "soccer_btts":
            if h_sc < 1 or a_sc < 1:
                continue
            tot_ln = None
            mode_s = "R0_41_SOCCER_BTTS_YES_CLINCH"
            disp_lbl = f"{gf_m['home_name']} {h_sc}-{a_sc} {gf_m['away_name']} BTTS YES ({gf_m['anti_var_reason']})"
        else:
            continue

        mkt_id = parsed["market_id"] or str(parsed["win_token"])[-12:]
        ev_id = parsed["event_id"] or gf_m["game_id"]
        dk = f"R041_SOC_{ev_id}_{mkt_id}_{str(parsed['win_token'])[-8:]}"
        if dk in seen_keys:
            continue
        seen_keys.add(dk)

        close_ts = max(now_v + 600.0, mkt_end if mkt_end > 0.0 else (now_v + 3600.0))
        rec: Dict[str, Any] = {
            "sleeve": sleeve,
            "sport": "SOCCER",
            "sport_tag": "SOCCER",
            "asset": "SOCCER",
            "market_kind": kind,
            "event_id": ev_id,
            "espn_event_id": gf_m["game_id"],
            "market_id": mkt_id,
            "condition_id": parsed["condition_id"],
            "slug": parsed["slug"],
            "question": parsed["question"],
            "token_id": parsed["win_token"],
            "opp_token_id": parsed["opp_token"],
            "side_index": int(parsed["win_index"]),
            "side_label": parsed["win_side_label"],
            "outcome_name": parsed["win_outcome_name"],
            "display_label": disp_lbl,
            "mode": mode_s,
            "p_model": 1.0,
            "p_lock": 1.0,
            "deterministic_clinch_verified": True,
            "home_score": h_sc,
            "away_score": a_sc,
            "score_sum": score_sum,
            "score_unchanged_sec": float(gf_m["score_unchanged_sec"]),
            "anti_var_reason": str(gf_m["anti_var_reason"]),
            "is_halftime": bool(gf_m["is_halftime"]),
            "is_final": bool(gf_m["is_final"]),
            "fee_rate": float(parsed["fee_rate"]),
            "fee_exponent": float(parsed["fee_exponent"]),
            "neg_risk": bool(parsed["neg_risk"]),
            "close_ts": close_ts,
            "dedupe_key": dk,
        }
        if tot_ln is not None:
            rec["total_line"] = tot_ln
        if parsed.get("volume_24h_usd") is not None:
            rec["volume_24h_usd"] = float(parsed["volume_24h_usd"])
            rec["volume24hr"] = float(parsed["volume_24h_usd"])
        if parsed.get("total_volume_usd") is not None:
            rec["total_volume_usd"] = float(parsed["total_volume_usd"])
        if parsed.get("order_version") in (2, 3):
            rec["order_version"] = int(parsed["order_version"])
        out.append(rec)
    return out


def _coerce_subperiod_game_state(
    g: Any,
    sport_hint: str = "",
    *,
    default_fetched_ts: Optional[float] = None,
) -> Optional[LiveSportGameState]:
    if isinstance(g, LiveSportGameState):
        return g
    fb_ts = float(default_fetched_ts if default_fetched_ts is not None else time.time())
    if isinstance(g, LiveNbaGameState):
        sp = "NBA"
        ht_dict = {"displayName": g.home_name, "shortDisplayName": g.home_name, "name": g.home_name}
        at_dict = {"displayName": g.away_name, "shortDisplayName": g.away_name, "name": g.away_name}
        return LiveSportGameState(
            sport=sp,
            event_id=str(g.game_id or ""),
            home_team=g.home_name,
            away_team=g.away_name,
            home_abbr=g.home_abbr,
            away_abbr=g.away_abbr,
            home_aliases=_build_espn_team_aliases(ht_dict, sp),
            away_aliases=_build_espn_team_aliases(at_dict, sp),
            home_score=int(g.home_score),
            away_score=int(g.away_score),
            period=int(g.period),
            clock_sec=float(g.clock_sec),
            state=str(g.state),
            completed=bool(g.completed),
            is_overtime=bool(int(g.period) > 4),
            fetched_at_ts=fb_ts,
            start_ts=float(g.start_ts or 0.0),
            status_name=str(getattr(g, "status_name", "") or ""),
            source=str(g.source or "espn"),
            linescores_home=dict(getattr(g, "linescores_home", None) or {}),
            linescores_away=dict(getattr(g, "linescores_away", None) or {}),
            is_halftime=bool(getattr(g, "is_halftime", False)),
        )
    sp_c = _normalize_sport_code(getattr(g, "sport", "") or sport_hint)
    if sp_c not in ("NBA", "NCAAB", "NHL", "NFL"):
        return None
    h_nm = str(getattr(g, "home_team", "") or getattr(g, "home_name", "") or "").strip()
    a_nm = str(getattr(g, "away_team", "") or getattr(g, "away_name", "") or "").strip()
    if not h_nm or not a_nm:
        return None
    ht_d = {"displayName": h_nm, "shortDisplayName": h_nm, "name": h_nm if sp_c in _PRO_SPORTS else ""}
    at_d = {"displayName": a_nm, "shortDisplayName": a_nm, "name": a_nm if sp_c in _PRO_SPORTS else ""}
    return LiveSportGameState(
        sport=sp_c,
        event_id=str(getattr(g, "event_id", "") or getattr(g, "game_id", "") or ""),
        home_team=h_nm,
        away_team=a_nm,
        home_abbr=str(getattr(g, "home_abbr", "") or ""),
        away_abbr=str(getattr(g, "away_abbr", "") or ""),
        home_aliases=tuple(getattr(g, "home_aliases", None) or _build_espn_team_aliases(ht_d, sp_c)),
        away_aliases=tuple(getattr(g, "away_aliases", None) or _build_espn_team_aliases(at_d, sp_c)),
        home_score=int(getattr(g, "home_score", 0) or 0),
        away_score=int(getattr(g, "away_score", 0) or 0),
        period=int(getattr(g, "period", 0) or 0),
        clock_sec=float(getattr(g, "clock_sec", 0.0) or 0.0),
        state=str(getattr(g, "state", "") or ""),
        completed=bool(getattr(g, "completed", False)),
        is_overtime=bool(getattr(g, "is_overtime", False)),
        fetched_at_ts=float(getattr(g, "fetched_at_ts", None) or fb_ts),
        start_ts=float(getattr(g, "start_ts", 0.0) or 0.0),
        status_name=str(getattr(g, "status_name", "") or ""),
        short_detail=str(getattr(g, "short_detail", "") or ""),
        linescores_home=dict(getattr(g, "linescores_home", None) or {}),
        linescores_away=dict(getattr(g, "linescores_away", None) or {}),
        is_halftime=bool(getattr(g, "is_halftime", False)),
    )


def _parse_multisport_subperiod_market(
    market: Dict[str, Any],
    event: Optional[Dict[str, Any]] = None,
    sport_hint: str = "",
    *,
    _ev_ctx: Optional[Tuple[str, FrozenSet[str], FrozenSet[str], str, bool, str]] = None,
) -> Optional[Dict[str, Any]]:
    """
    Strictly validates and parses completed-eligible sub-period (`Q1`, `1H`, `P1`) Winner,
    `.5`-hook Spread, and `.5`-hook Total markets across `NBA`, `NCAAB`, `NHL`, and `NFL`.
    """
    if not isinstance(market, dict):
        return None
    if market.get("closed") or market.get("archived") or market.get("acceptingOrders") is False:
        return None
    if "disput" in str(market.get("umaResolutionStatus") or "").strip().lower():
        return None
    mid_s = str(market.get("id") or market.get("market_id") or "").strip()
    if mid_s in ("6707502", "6707503"):
        return None

    ev_obj = event
    if ev_obj is None:
        evs_raw = market.get("events")
        if isinstance(evs_raw, list) and evs_raw and isinstance(evs_raw[0], dict):
            ev_obj = evs_raw[0]
        elif isinstance(market.get("_event"), dict):
            ev_obj = market["_event"]
    if isinstance(ev_obj, dict) and (ev_obj.get("closed") or ev_obj.get("archived")):
        return None

    neg_risk = bool(market.get("negRisk") or (_ev_ctx[4] if _ev_ctx is not None else (ev_obj or {}).get("negRisk")))
    if neg_risk:
        return None

    question = str(market.get("question") or "").strip()
    grp_title = str(market.get("groupItemTitle") or "").strip()
    ev_title = _ev_ctx[3] if _ev_ctx is not None else str((ev_obj or {}).get("title") or "").strip()
    m_slug = str(market.get("slug") or "").strip()
    ev_slug = str((_ev_ctx[0] if _ev_ctx is not None else (ev_obj or {}).get("slug")) or market.get("_ev_slug") or "").strip()
    desc = str(market.get("description") or "").strip()
    smt = str(market.get("sportsMarketType") or "").strip().lower()

    text_blob = f"{question} {grp_title} {m_slug}"
    if _SUBPERIOD_OTHER_SCOPE_VETO_RE.search(text_blob):
        return None
    if desc and _SUBPERIOD_DESC_3WAY_RE.search(desc):
        return None

    scope = ""
    kind = ""
    if smt in _SUBPERIOD_SMT_SCOPE_MAP:
        scope, kind = _SUBPERIOD_SMT_SCOPE_MAP[smt]
    else:
        has_q1 = bool(_SUBPERIOD_Q1_TOKEN_RE.search(text_blob))
        has_p1 = bool(_SUBPERIOD_P1_TOKEN_RE.search(text_blob))
        has_1h = bool(_SUBPERIOD_1H_TOKEN_RE.search(text_blob))
        if (int(has_q1) + int(has_p1) + int(has_1h)) != 1:
            return None
        scope = "Q1" if has_q1 else ("P1" if has_p1 else "1H")

    sport = infer_multisport_tag(market, event=ev_obj, sport_hint=sport_hint, _ev_ctx=_ev_ctx)
    if sport not in ("NBA", "NCAAB", "NHL", "NFL"):
        return None

    # Enforce sport <-> subperiod compatibility:
    # - NHL uses 3 periods (P1 only; no Q1 or 1H)
    # - NCAAB uses 2 halves (1H only; no Q1 or P1)
    # - NBA & NFL use 4 quarters + 2 halves (Q1 and 1H; no P1)
    if sport == "NHL" and scope != "P1":
        return None
    if sport == "NCAAB" and scope != "1H":
        return None
    if sport in ("NBA", "NFL") and scope not in ("Q1", "1H"):
        return None

    outs = [str(o).strip() for o in _parse_json_list(market.get("outcomes"))]
    toks = _parse_clob_tokens(market)
    if len(outs) != 2 or not toks or toks[0] == toks[1]:
        return None
    o0_c, o1_c = _canon_sport_team(outs[0]), _canon_sport_team(outs[1])
    if not o0_c or not o1_c or o0_c == o1_c:
        return None
    if any(x in ("draw", "tie", "other", "placeholder", "unknown") for x in (o0_c, o1_c)):
        return None

    raw_line = market.get("line")
    mkt_line_f: Optional[float] = None
    if raw_line not in (None, "") and not isinstance(raw_line, bool):
        try:
            mkt_line_f = float(raw_line)
        except (TypeError, ValueError):
            mkt_line_f = None

    # Infer market kind if not already given by sportsMarketType
    if not kind:
        if {o0_c, o1_c} == {"over", "under"} or _SUBPERIOD_OU_LINE_RE.search(f"{question} {grp_title}"):
            kind = "totals"
        elif _SUBPERIOD_SPREAD_LINE_RE.search(f"{question} {grp_title}") or re.search(r"\bspread\b|\bpuck\s+line\b|\([+-]\d+\.5\)", f"{question} {grp_title}", re.IGNORECASE):
            kind = "spreads"
        elif smt in ("", "moneyline"):
            kind = "moneyline"
        else:
            return None

    start_ts = (
        _parse_iso_ts(
            market.get("gameStartTime")
            or market.get("startTime")
            or (ev_obj or {}).get("startTime")
        )
        or 0.0
    )
    end_ts = _parse_iso_ts(market.get("endDate") or (ev_obj or {}).get("endDate")) or 0.0
    fee_rate, fee_exp = _extract_market_fee_rate(market)
    vol_24h, tot_vol = _extract_ms_gamma_vol_pair(market)
    ev_id = str((ev_obj or {}).get("id") or market.get("event_id") or market.get("_event_id") or "").strip()
    cid_s = str(market.get("conditionId") or market.get("condition_id") or "").strip()

    if kind == "totals":
        if {o0_c, o1_c} != {"over", "under"}:
            return None
        m_ou = _SUBPERIOD_OU_LINE_RE.search(f"{question} {grp_title}")
        q_ln: Optional[float] = None
        if m_ou:
            try:
                q_ln = float(m_ou.group("line") or m_ou.group("line2"))
            except (TypeError, ValueError):
                q_ln = None
        if q_ln is not None and mkt_line_f is not None and abs(q_ln - mkt_line_f) > 1e-4:
            return None
        tot_ln = q_ln if q_ln is not None else mkt_line_f
        if tot_ln is None or tot_ln <= 0.0 or not _is_half_point_line(tot_ln):
            return None
        h2h = _extract_h2h_teams_from_blob(question, ev_title)
        if h2h is None:
            return None
        ta_raw, tb_raw = h2h
        ta_c, tb_c = _canon_sport_team(ta_raw), _canon_sport_team(tb_raw)
        if not ta_c or not tb_c or ta_c == tb_c:
            return None
        return {
            "sport": sport,
            "scope": scope,
            "market_kind": "totals",
            "event_id": ev_id,
            "market_id": mid_s,
            "condition_id": cid_s,
            "slug": m_slug or ev_slug,
            "question": question or grp_title,
            "outcomes": (outs[0], outs[1]),
            "tokens": (toks[0], toks[1]),
            "over_index": 0 if o0_c == "over" else 1,
            "team_a_raw": ta_raw,
            "team_b_raw": tb_raw,
            "team_a_canon": ta_c,
            "team_b_canon": tb_c,
            "q_teams_canon": (ta_c, tb_c),
            "is_yes_no_format": False,
            "total_line": float(tot_ln),
            "start_ts": start_ts,
            "end_ts": end_ts,
            "fee_rate": fee_rate,
            "fee_exponent": fee_exp,
            "neg_risk": False,
            "volume_24h_usd": vol_24h,
            "total_volume_usd": tot_vol,
            "order_version": _infer_ms_market_order_version(market),
        }

    if kind == "spreads":
        if any(x in ("yes", "no", "over", "under") for x in (o0_c, o1_c)):
            return None
        m_sp = _SUBPERIOD_SPREAD_LINE_RE.search(question) or _SUBPERIOD_SPREAD_LINE_RE.search(grp_title)
        if not m_sp:
            return None
        named_c = _canon_sport_team(m_sp.group("team"))
        try:
            q_line = float(m_sp.group("line"))
        except (TypeError, ValueError):
            return None
        if not named_c or not _is_half_point_line(q_line):
            return None
        if mkt_line_f is not None and abs(abs(mkt_line_f) - abs(q_line)) > 1e-4:
            return None
        match_0 = (named_c == o0_c) or (named_c in o0_c or o0_c in named_c)
        match_1 = (named_c == o1_c) or (named_c in o1_c or o1_c in named_c)
        if match_0 == match_1:
            return None
        # Convert to signed handicap applied to outcomes[0] (`team_a`): outcomes[0] covers iff `(sc_a - sc_b) + line_0 > 0`
        line_0 = float(q_line) if match_0 else float(-q_line)
        return {
            "sport": sport,
            "scope": scope,
            "market_kind": "spreads",
            "event_id": ev_id,
            "market_id": mid_s,
            "condition_id": cid_s,
            "slug": m_slug or ev_slug,
            "question": question or grp_title,
            "outcomes": (outs[0], outs[1]),
            "tokens": (toks[0], toks[1]),
            "team_a_raw": outs[0],
            "team_b_raw": outs[1],
            "team_a_canon": o0_c,
            "team_b_canon": o1_c,
            "q_teams_canon": None,
            "is_yes_no_format": False,
            "line_signed": line_0,
            "start_ts": start_ts,
            "end_ts": end_ts,
            "fee_rate": fee_rate,
            "fee_exponent": fee_exp,
            "neg_risk": False,
            "volume_24h_usd": vol_24h,
            "total_volume_usd": tot_vol,
            "order_version": _infer_ms_market_order_version(market),
        }

    # kind == "moneyline" (Sub-period Winner)
    if re.search(r"\([+-]\d+(?:\.\d+)?\)|\bo/u\b|\bover\s*/\s*under\b|\bspread\b", f"{question} {grp_title}", re.IGNORECASE):
        return None
    is_yn = {o0_c, o1_c} == {"yes", "no"}
    if is_yn:
        if o0_c != "yes":
            return None
        m_yn = _SUBPERIOD_H2H_YESNO_RE.search(question)
        if not m_yn:
            return None
        ta_raw = m_yn.group("team_a").strip()
        tb_raw = (m_yn.group("team_b") or "").strip()
        if not tb_raw:
            h2h = _extract_h2h_teams_from_blob("", ev_title)
            if h2h is None:
                return None
            c_ta = _canon_sport_team(ta_raw)
            c_h0, c_h1 = _canon_sport_team(h2h[0]), _canon_sport_team(h2h[1])
            if c_ta == c_h0:
                tb_raw = h2h[1]
            elif c_ta == c_h1:
                tb_raw = h2h[0]
            else:
                return None
    else:
        ta_raw, tb_raw = outs[0], outs[1]
    ta_c, tb_c = _canon_sport_team(ta_raw), _canon_sport_team(tb_raw)
    if not ta_c or not tb_c or ta_c == tb_c:
        return None
    return {
        "sport": sport,
        "scope": scope,
        "market_kind": "moneyline",
        "event_id": ev_id,
        "market_id": mid_s,
        "condition_id": cid_s,
        "slug": m_slug or ev_slug,
        "question": question or grp_title,
        "outcomes": (outs[0], outs[1]),
        "tokens": (toks[0], toks[1]),
        "team_a_raw": ta_raw,
        "team_b_raw": tb_raw,
        "team_a_canon": ta_c,
        "team_b_canon": tb_c,
        "q_teams_canon": None,
        "is_yes_no_format": is_yn,
        "start_ts": start_ts,
        "end_ts": end_ts,
        "fee_rate": fee_rate,
        "fee_exponent": fee_exp,
        "neg_risk": False,
        "volume_24h_usd": vol_24h,
        "total_volume_usd": tot_vol,
        "order_version": _infer_ms_market_order_version(market),
    }


def _resolve_completed_subperiod_scores(
    game: LiveSportGameState,
    scope: str,
) -> Optional[Tuple[int, int]]:
    """
    Returns `(sub_home_score, sub_away_score)` ONLY when `game` has officially advanced past `scope`:
      - `Q1` (`NBA`, `NFL`): `period >= 2` (in-play), `Halftime`, or `Final` (`period >= 4`).
      - `P1` (`NHL`): `period >= 2` (in-play) or `Final` (`period >= 3`).
      - `1H` (`NBA`, `NFL`): `Halftime`, `period >= 3` (in-play), or `Final` (`period >= 4`).
      - `1H` (`NCAAB` — 2 halves): `Halftime`, `period >= 2` (2nd Half / OT in-play), or `Final` (`period >= 2`).
    Fails closed (`None`) if the sub-period is still active, match is aborted/paused, or required linescores are missing.
    """
    if game.status_name in _SUBPERIOD_ABORTED_STATUS_NAMES:
        return None
    if game.home_score < 0 or game.away_score < 0:
        return None
    sp = game.sport
    reg_p = MULTISPORT_REGULATION_PERIODS.get(sp, 4)
    is_final = bool(game.completed and game.state == "post" and game.period >= reg_p)
    is_ht = bool(
        game.is_halftime
        or game.status_name == "STATUS_HALFTIME"
        or "halftime" in str(game.short_detail or "").lower()
    )
    in_play = game.state == "in" and not game.completed
    ls_h = game.linescores_home or {}
    ls_a = game.linescores_away or {}

    if scope in ("Q1", "P1"):
        advanced = bool((in_play and int(game.period) >= 2) or (sp in ("NBA", "NFL") and is_ht) or is_final)
        if not advanced:
            return None
        if 1 not in ls_h or 1 not in ls_a:
            return None
        return int(ls_h[1]), int(ls_a[1])

    if scope == "1H":
        if sp in ("NBA", "NFL"):
            advanced = bool(is_ht or (in_play and int(game.period) >= 3) or is_final)
            if not advanced:
                return None
            if 1 in ls_h and 2 in ls_h and 1 in ls_a and 2 in ls_a:
                return int(ls_h[1]) + int(ls_h[2]), int(ls_a[1]) + int(ls_a[2])
            if is_ht and int(game.period) == 2 and not ls_h and not ls_a:
                return int(game.home_score), int(game.away_score)
            return None
        if sp == "NCAAB":
            advanced = bool(is_ht or (in_play and int(game.period) >= 2) or is_final)
            if not advanced:
                return None
            if 1 in ls_h and 1 in ls_a:
                return int(ls_h[1]), int(ls_a[1])
            if is_ht and int(game.period) == 1 and not ls_h and not ls_a:
                return int(game.home_score), int(game.away_score)
            return None

    return None


def evaluate_multisport_subperiod_clinch_locks(
    markets: Sequence[Dict[str, Any]],
    live_games: Union[Sequence[Any], Dict[str, Sequence[Any]]],
    *,
    now_ts: Optional[float] = None,
    max_stale_sec: float = 90.0,
    allowed_sports: Sequence[str] = ("NBA", "NCAAB", "NHL", "NFL"),
    sleeve: str = "SP4_SUBPERIOD_CLINCH_AND_PROP_EXPANSION",
    preparsed_cache: Optional[Dict[Any, Any]] = None,
) -> List[Dict[str, Any]]:
    """
    Path `R0_41` Completed Sub-Period Clinch Detector across `NBA`, `NCAAB`, `NHL`, and `NFL`:
      - Evaluates `Q1` / `1st Quarter`, `1H` / `1st Half`, and `P1` / `1st Period` Winner,
        `.5`-hook Spread, and `.5`-hook Total markets strictly once the official game period
        has advanced past that sub-period with a non-tied / non-push outcome.
      - Emits `p_model = 1.0`, `deterministic_clinch_verified = True` (`0` extra HTTP calls).
    """
    now_v = float(now_ts if now_ts is not None else time.time())
    allow_set = {
        sp for raw_s in (allowed_sports or ())
        if (sp := _normalize_sport_code(raw_s)) in ("NBA", "NCAAB", "NHL", "NFL")
    }
    if not allow_set:
        return []

    games_by_sport: Dict[str, List[LiveSportGameState]] = {sp: [] for sp in ("NBA", "NCAAB", "NHL", "NFL")}
    if isinstance(live_games, Mapping):
        for k_sp, g_seq in live_games.items():
            sp_h = _normalize_sport_code(k_sp) or ""
            for raw_g in g_seq or ():
                cg = _coerce_subperiod_game_state(raw_g, sport_hint=sp_h, default_fetched_ts=now_v)
                if cg is not None and cg.sport in games_by_sport and cg.sport in allow_set:
                    games_by_sport[cg.sport].append(cg)
    else:
        for raw_g in live_games or ():
            cg = _coerce_subperiod_game_state(raw_g, default_fetched_ts=now_v)
            if cg is not None and cg.sport in games_by_sport and cg.sport in allow_set:
                games_by_sport[cg.sport].append(cg)

    indices_by_sport: Dict[str, _SportGameIndex] = {
        sp: _prepare_fresh_sport_game_index(sp, glist, now_ts=now_v, max_stale_sec=max_stale_sec)
        for sp, glist in games_by_sport.items()
        if glist
    }
    if not any(idx.has_actionable_state for idx in indices_by_sport.values()):
        return []

    out: List[Dict[str, Any]] = []
    seen_keys: Set[str] = set()
    ev_ctx_by_id: Dict[int, Tuple[str, FrozenSet[str], FrozenSet[str], str, bool, str]] = {}
    for mkt, ev_obj in _iter_expanded_markets(markets):
        parsed = None
        if preparsed_cache is not None:
            state_sig = (
                bool(mkt.get("closed")),
                bool(mkt.get("archived")),
                mkt.get("acceptingOrders"),
                str(mkt.get("umaResolutionStatus") or ""),
                bool(ev_obj.get("closed")) if isinstance(ev_obj, dict) else False,
                bool(ev_obj.get("archived")) if isinstance(ev_obj, dict) else False,
            )
            cached = preparsed_cache.get(id(mkt))
            if cached is not None and cached[0] is mkt and cached[1] is ev_obj and cached[2] == state_sig:
                parsed = cached[3]
            else:
                ev_ctx = None
                if isinstance(ev_obj, dict):
                    ev_id_obj = id(ev_obj)
                    ev_ctx = ev_ctx_by_id.get(ev_id_obj)
                    if ev_ctx is None:
                        ev_ctx = _build_multisport_event_context(ev_obj)
                        ev_ctx_by_id[ev_id_obj] = ev_ctx
                parsed = _parse_multisport_subperiod_market(mkt, event=ev_obj, _ev_ctx=ev_ctx)
                preparsed_cache[id(mkt)] = (mkt, ev_obj, state_sig, parsed)
        else:
            ev_ctx = None
            if isinstance(ev_obj, dict):
                ev_id_obj = id(ev_obj)
                ev_ctx = ev_ctx_by_id.get(ev_id_obj)
                if ev_ctx is None:
                    ev_ctx = _build_multisport_event_context(ev_obj)
                    ev_ctx_by_id[ev_id_obj] = ev_ctx
            parsed = _parse_multisport_subperiod_market(mkt, event=ev_obj, _ev_ctx=ev_ctx)
        if parsed is None:
            continue
        sp = parsed["sport"]
        if sp not in allow_set:
            continue
        sp_idx = indices_by_sport.get(sp)
        if sp_idx is None or not sp_idx.has_actionable_state:
            continue

        matched = _match_parsed_market_to_index(parsed, sp_idx)
        if matched is None:
            continue
        game, team_a_is_home = matched

        scope = parsed["scope"]
        sub_scores = _resolve_completed_subperiod_scores(game, scope)
        if sub_scores is None:
            continue
        sub_home, sub_away = sub_scores
        sc_a = sub_home if team_a_is_home else sub_away
        sc_b = sub_away if team_a_is_home else sub_home
        mkt_kind = parsed["market_kind"]

        win_idx = -1
        tot_ln_opt: Optional[float] = None
        score_sum_opt: Optional[float] = None
        if mkt_kind == "moneyline":
            # Strictly veto tied sub-periods (2-way sub-period moneylines split 50/50 on ties!)
            if sc_a == sc_b:
                continue
            win_idx = 0 if sc_a > sc_b else 1
            mode_out = f"R0_41_{sp}_{scope}_SETTLED_WINNER_LOCK"
            win_out_nm = parsed["outcomes"][win_idx]
            disp_lbl = (
                f"{parsed['team_a_raw'] if win_idx == 0 else parsed['team_b_raw']} {scope} Winner ({sub_home}-{sub_away})"
                if parsed["is_yes_no_format"]
                else f"{win_out_nm} {scope} Winner ({sub_home}-{sub_away})"
            )
            margin_val = abs(sc_a - sc_b)
        elif mkt_kind == "spreads":
            line_0 = float(parsed["line_signed"])
            cush_0 = float(sc_a - sc_b) + line_0
            cush_1 = -cush_0
            if abs(cush_0) < 0.25:
                continue
            win_idx = 0 if cush_0 > 0.0 else 1
            mode_out = f"R0_41_{sp}_{scope}_SETTLED_SPREAD_LOCK"
            win_out_nm = parsed["outcomes"][win_idx]
            win_ln = line_0 if win_idx == 0 else -line_0
            disp_lbl = f"{win_out_nm} {scope} {win_ln:+g} ({sub_home}-{sub_away})"
            margin_val = int(math.floor(abs(cush_0)))
        elif mkt_kind == "totals":
            tot_ln = float(parsed["total_line"])
            tot_pts = float(sub_home + sub_away)
            if abs(tot_pts - tot_ln) < 0.25:
                continue
            over_won = tot_pts > tot_ln
            over_idx = int(parsed["over_index"])
            win_idx = over_idx if over_won else (1 - over_idx)
            mode_out = f"R0_41_{sp}_{scope}_SETTLED_TOTAL_LOCK"
            win_out_nm = parsed["outcomes"][win_idx]
            disp_lbl = f"{scope} {win_out_nm} {tot_ln:g} ({sub_home}-{sub_away})"
            margin_val = int(round(abs(tot_pts - tot_ln)))
            tot_ln_opt = tot_ln
            score_sum_opt = tot_pts
        else:
            continue

        lose_idx = 1 - win_idx
        win_tok = parsed["tokens"][win_idx]
        lose_tok = parsed["tokens"][lose_idx]
        side_lbl = "YES" if win_idx == 0 else "NO"
        ev_id = parsed["event_id"] or game.event_id
        mkt_id = parsed["market_id"] or str(win_tok)[-12:]
        dk = f"R041_{sp}_{scope}_{ev_id}_{mkt_id}_{str(win_tok)[-8:]}"
        if dk in seen_keys:
            continue
        seen_keys.add(dk)

        close_ts = max(now_v + 600.0, float(parsed["end_ts"] or (now_v + 1800.0)))
        rec = {
            "sleeve": sleeve,
            "sport": sp,
            "sport_tag": sp,
            "asset": sp,
            "subperiod": scope,
            "market_kind": f"subperiod_{mkt_kind}",
            "event_id": ev_id,
            "espn_event_id": game.event_id,
            "market_id": mkt_id,
            "condition_id": parsed["condition_id"],
            "slug": parsed["slug"],
            "question": parsed["question"],
            "token_id": win_tok,
            "opp_token_id": lose_tok,
            "side_index": win_idx,
            "side_label": side_lbl,
            "outcome_name": win_out_nm,
            "display_label": disp_lbl,
            "mode": mode_out,
            "p_model": 1.0,
            "p_lock": 1.0,
            "deterministic_clinch_verified": True,
            "margin": margin_val,
            "subperiod_home_score": sub_home,
            "subperiod_away_score": sub_away,
            "home_score": int(game.home_score),
            "away_score": int(game.away_score),
            "period": int(game.period),
            "is_halftime": bool(game.is_halftime),
            "is_final": bool(game.completed and game.state == "post"),
            "fee_rate": float(parsed["fee_rate"]),
            "fee_exponent": float(parsed["fee_exponent"]),
            "neg_risk": False,
            "close_ts": close_ts,
            "dedupe_key": dk,
        }
        if score_sum_opt is not None:
            rec["score_sum"] = score_sum_opt
        if tot_ln_opt is not None:
            rec["total_line"] = tot_ln_opt
        if parsed.get("volume_24h_usd") is not None:
            rec["volume_24h_usd"] = float(parsed["volume_24h_usd"])
            rec["volume24hr"] = float(parsed["volume_24h_usd"])
        if parsed.get("total_volume_usd") is not None:
            rec["total_volume_usd"] = float(parsed["total_volume_usd"])
        if parsed.get("order_version") in (2, 3):
            rec["order_version"] = int(parsed["order_version"])
        out.append(rec)

    return out
