"""
DOMINUS — Autonomous 48h Shadow-to-Production Auto-Graduator & Post-Graduation Rollback Watchdog
(`scripts/auto_graduate_shadow_winners.py`).

Runs on a lightweight 30-minute `systemd --user` timer (`polymarket-shadow-auto-graduator.timer`)
on `kraken-finland`:
  1. Evaluates the live 27-track Shadow Rewards Arena (`data/shadow_rewards_lab/arena_state.json`)
     and `alpha124_shadow_state.json` via `evaluate_graduation(...)`.
  2. When a domain officially clears its `>= 48h` objective gate (`Domain A`, `Domain B`, or `B4`):
       - Verifies `PAA_MASTER_STOP` / `STOP_TRADING` kill switches are NOT present.
       - Verifies `arena_state.json` is fresh (not stale/crashed).
       - Saves a timestamped backup of `config/polymarket_strategy_and_risk.json`.
       - Applies the winner's `config_deltas`, validates the entire merged config via
         `holistic_strategy_governance._deep_merge_validated`, and atomically writes
         `config/polymarket_strategy_and_risk.json` (`os.replace`) for 2-second zero-downtime
         hot-reload by `polymarket-live-harvester.service`!
       - Domain B starts conservatively at `$20.0` canary cap (`2` slots) and automatically scales
         to `$40.0` (`3` slots) after `>= 24h` profitable live execution (`>= 4` trades, net >= `$0`,
         max loss `<= $1.25`).
  3. Post-Graduation Automatic Rollback Watchdog:
       - Continuously inspects post-graduation live `closed_positions` in `live_harvester_state.json`.
       - Immediately reverts any graduated domain that breaches live safety guardrails
         (Domain B: net `<= -$3.00`, single loss `> $1.50`, or `>= 8` trades & PF `< 1.00`;
          Domain A: single scratch `> $2.00` or `>= 3` losses & net `<= -$4.50`;
          B4: `>= 2` losses or net `<= -$8.00`), locking it against re-graduation until manually reset.
       - Preserves Wave 0 jump protection (`v8_lp_2a_enable_domain_a_jump_filter = true`) unconditionally.

Zero touches to the 16 protected files (100% `PermissionGate == (True, [])` compliant).
"""

from __future__ import annotations

import argparse
import copy
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
import time
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.evaluate_shadow_rewards_graduation import (  # noqa: E402
    _parse_ts,
    evaluate_graduation,
    render_graduation_markdown,
)
from src.paa_os.permissions import PermissionGate  # noqa: E402
from src.polymarket_research.holistic_strategy_governance import (  # noqa: E402
    DEFAULT_HOLISTIC_CONFIG,
    _deep_merge_validated,
)
from src.polymarket_research.tournament_graduation_evaluator import (  # noqa: E402
    evaluate_barbell_tournament_graduation,
    evaluate_directional_alpha_graduation,
    render_extended_tournaments_markdown,
)

DEFAULT_LAB_DIR = REPO_ROOT / "data" / "shadow_rewards_lab"
DEFAULT_PROD_DATA_DIR = REPO_ROOT / "data" / "polymarket"
DEFAULT_BARBELL_STATE_PATH = REPO_ROOT / "data" / "barbell_shadow_arena" / "barbell_shadow_state.json"
DEFAULT_DIRECTIONAL_DB_PATH = REPO_ROOT / "data" / "directional_alpha" / "shadow_research.sqlite3"
DEFAULT_STRATEGY_CONFIG_PATH = REPO_ROOT / "config" / "polymarket_strategy_and_risk.json"
DEFAULT_MASTER_STOP_PATHS = (
    REPO_ROOT / "data" / "polymarket" / "paa" / "PAA_MASTER_STOP",
    REPO_ROOT / "data" / "polymarket" / "STOP_TRADING",
    REPO_ROOT / "data" / "polymarket" / "KILL_SWITCH",
)

# Canary Scaling & Automatic Rollback Thresholds
DOMAIN_B_CANARY_SCALE_HOURS = 24.0
DOMAIN_B_CANARY_SCALE_MIN_TRADES = 4
DOMAIN_B_ROLLBACK_MAX_LOSS_USD = 1.50
DOMAIN_B_ROLLBACK_NET_DD_USD = -3.00
DOMAIN_B_ROLLBACK_MIN_TRADES_PF = 8

DOMAIN_A_ROLLBACK_MAX_SINGLE_LOSS_USD = 1.50
DOMAIN_A_ROLLBACK_NET_SCRATCH_USD = -4.50
DOMAIN_A_ROLLBACK_MIN_LOSSES = 3
DOMAIN_A_V14_SHIELD_TRACK = "27_A7_ZERO_BLEED_SHIELD"
DOMAIN_A_V14_ROLLBACK_MAX_SINGLE_LOSS_USD = 1.00
DOMAIN_A_V14_ROLLBACK_NET_SCRATCH_USD = -2.50
DOMAIN_A_V14_ROLLBACK_MIN_LOSSES = 2

B4_ROLLBACK_MAX_LOSSES = 2
B4_ROLLBACK_NET_DD_USD = -8.00

# PCL-041 / R4: Wave B Barbell & Directional Alpha Live Canary Scaling (3% -> 5% -> 7% NAV) & Rollback Thresholds
TOURNAMENT_CANARY_SCALE_HOURS = 168.0  # 7 days live canary before 3% -> 5% -> 7% NAV scale-up
TOURNAMENT_CANARY_SCALE_MIN_TRADES = 10
TOURNAMENT_CANARY_SCALE_MIN_PF = 1.35
TOURNAMENT_ROLLBACK_NET_DD_USD = -10.00
TOURNAMENT_ROLLBACK_MIN_TRADES_PF = 10
TOURNAMENT_ROLLBACK_MIN_PF = 0.95
TOURNAMENT_ROLLBACK_MAX_SINGLE_LOSS_NAV_PCT = 0.055

FREEZE_DOMAIN_A_AUTO_GRADUATION = True
RETIRED_DOMAIN_B_PREFIXES: Tuple[str, ...] = ("18_B1", "19_B2", "24_B3")

QUARANTINED_DEFERRED_BARBELL_TRACKS: Tuple[str, ...] = (
    "T4B_STRIKE_LADDER_CONVEXITY_RV",
    "T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV",
    "T2E_EQUITY_COMMODITY_IV_NO",
    "T9J_EQUITY_COMMODITY_MIDRANGE_SKEW_RV",
    "T4G_ESPORTS_BO3_MATH_RV",
    "T5B_KALSHI_MACRO_AND_MAKER_ORACLE",
    "T5H_ESPORTS_POSTMAP1_AND_COMBAT_TREES",
    "T2B_SPORTS_SHARP_ANCHOR",
)
QUARANTINED_PAUSED_SLEEVE_PREFIXES: Tuple[str, ...] = (
    "LP_2A_",
    "S2_",
    "DOMAIN_B_",
)
QUARANTINED_PAUSED_SHADOW_TRACKS: Tuple[str, ...] = (
    "T9E_KALSHI_MOVIES_TECH_NDX_ORACLE",
    "R0_36_BOX_OFFICE_AND_STEAM_POST_CLINCH_LOCK",
    "T2E_EQUITY_COMMODITY_IV_NO",
    "T8D_TENNIS_HANDICAP_BO5_AND_POSTSET1_TREE_RV",
    "T11G_WEATHER_CLI_VS_METAR_BASIS_ARBITRAGE",
)
QUARANTINED_PAUSED_SLEEVES: Tuple[str, ...] = (
    "LP_2A_COVER_FLOOR_COMPLETE_SET",
    "S2_RTDS_EXACT_TWAP_INTEGRATOR",
    "S2_EXACT_TWAP_LOCK",
    "B2_BARRIER_NO_LOCK",
    "DOMAIN_B_REBATE_MAKER",
)


def _is_quarantined_paused_sleeve(
    sleeve: Any,
    *,
    include_lp2a: bool = True,
    include_domain_b: bool = True,
) -> bool:
    s = str(sleeve or "").strip().upper()
    if not s:
        return False
    if s == "B2_BARRIER_NO_LOCK" or s.startswith("B2_BARRIER"):
        return True
    if s.startswith("S2_"):
        return True
    if include_lp2a and s.startswith("LP_2A_"):
        return True
    if include_domain_b and s.startswith("DOMAIN_B_"):
        return True
    return False


def _blocked_barbell_tracks_set(
    rb_cfg: Optional[Mapping[str, Any]] = None,
    extra_rb_cfg: Optional[Mapping[str, Any]] = None,
    *,
    is_prod_config: bool = False,
) -> set[str]:
    has_explicit_list = (
        isinstance(rb_cfg, Mapping)
        and ("wave2_deferred_barbell_tracks" in rb_cfg)
        and (rb_cfg.get("wave2_deferred_barbell_tracks") is not None)
    )
    include_hardcoded = bool(is_prod_config) or (not has_explicit_list)
    out = (
        (
            {str(x).strip().upper() for x in QUARANTINED_DEFERRED_BARBELL_TRACKS if str(x).strip()}
            | {str(x).strip().upper() for x in QUARANTINED_PAUSED_SHADOW_TRACKS if str(x).strip()}
        )
        if include_hardcoded
        else set()
    )
    for cfg_src in (rb_cfg, extra_rb_cfg):
        if isinstance(cfg_src, Mapping):
            for x in (cfg_src.get("wave2_deferred_barbell_tracks") or ()):
                sx = str(x).strip().upper()
                if sx:
                    out.add(sx)
    return out


def _sanitize_quarantined_overlay_dict(
    ov_doc: Mapping[str, Any],
    *,
    base_rb_cfg: Optional[Mapping[str, Any]] = None,
    protect_lp2a: bool = True,
    protect_domain_b: bool = True,
    is_prod_config: bool = False,
) -> Tuple[Dict[str, Any], List[str]]:
    """
    Strips any stale/attempted re-enablement of `wave2_deferred_barbell_tracks` or
    quarantined `paused_riskless_sleeves` (`LP_2A_*`, `S2_*`, `B2_BARRIER_NO_LOCK`, `DOMAIN_B_*`)
    from `auto_grad_config_overlay.json` structures (including `directional_graduated_sleeves`).
    """
    ov_clean: Dict[str, Any] = copy.deepcopy(dict(ov_doc))
    stripped: List[str] = []
    ov_rb_sec = ov_clean.get("riskless_boxes") if isinstance(ov_clean.get("riskless_boxes"), Mapping) else None
    post_clinch_only = bool((base_rb_cfg or {}).get("single_leg_post_clinch_only_mode", False))
    blocked_bb = _blocked_barbell_tracks_set(base_rb_cfg, ov_rb_sec, is_prod_config=is_prod_config)
    ov_sd_raw = ov_clean.get("set_deltas") if isinstance(ov_clean.get("set_deltas"), Mapping) else {}
    _sd_deferred = ov_sd_raw.get("riskless_boxes.wave2_deferred_barbell_tracks")
    if isinstance(_sd_deferred, (list, tuple)):
        for _dx in _sd_deferred:
            _dxu = str(_dx).strip().upper()
            if _dxu:
                blocked_bb.add(_dxu)

    def _is_blocked_entry(item: Any) -> bool:
        iu = str(item).strip().upper()
        if not iu:
            return False
        if post_clinch_only:
            return True
        if iu in blocked_bb:
            return True
        return _is_quarantined_paused_sleeve(iu, include_lp2a=protect_lp2a, include_domain_b=protect_domain_b)

    def _clean_track_list(seq: Any, label: str) -> Any:
        if not isinstance(seq, list):
            return seq
        kept: List[Any] = []
        for item in seq:
            if _is_blocked_entry(item):
                stripped.append(f"{label}:{item}")
            else:
                kept.append(item)
        return kept

    def _clean_track_map(mp: Any, label: str) -> Any:
        if not isinstance(mp, dict):
            return mp
        out_m: Dict[str, Any] = {}
        for k, v in mp.items():
            if _is_blocked_entry(k):
                stripped.append(f"{label}:{k}")
            else:
                out_m[k] = v
        return out_m

    def _sanitize_rb_mapping(rb_map: Dict[str, Any], prefix: str) -> None:
        for list_k in (
            "barbell_graduated_tracks",
            "graduated_wave1_allowed_barbell_tracks",
            "directional_graduated_sleeves",
        ):
            full_k = f"{prefix}{list_k}"
            if full_k in rb_map and isinstance(rb_map[full_k], list):
                rb_map[full_k] = _clean_track_list(rb_map[full_k], full_k)
        for map_k in (
            "barbell_track_nav_pct_overrides",
            "graduated_kelly_min_nav_pct_overrides",
            "directional_sleeve_nav_pct_overrides",
        ):
            full_k = f"{prefix}{map_k}"
            if full_k in rb_map and isinstance(rb_map[full_k], dict):
                rb_map[full_k] = _clean_track_map(rb_map[full_k], full_k)
        bb_list_k = f"{prefix}barbell_graduated_tracks"
        bb_en_k = f"{prefix}enable_barbell_graduated_live"
        if bb_list_k in rb_map and isinstance(rb_map[bb_list_k], list) and not rb_map[bb_list_k] and bool(rb_map.get(bb_en_k)):
            rb_map[bb_en_k] = False
            stripped.append(f"{bb_en_k}=False")
        dir_list_k = f"{prefix}directional_graduated_sleeves"
        dir_en_k = f"{prefix}enable_directional_graduated_live"
        if dir_list_k in rb_map and isinstance(rb_map[dir_list_k], list) and not rb_map[dir_list_k] and bool(rb_map.get(dir_en_k)):
            rb_map[dir_en_k] = False
            stripped.append(f"{dir_en_k}=False")
        for flag_k in (
            "enable_barbell_t5b_weather_live",
            "enable_barbell_t5b_sports_live",
            "enable_barbell_t4g_map_winner_live",
        ):
            full_k = f"{prefix}{flag_k}"
            if full_k in rb_map and bool(rb_map[full_k]):
                rb_map[full_k] = False
                stripped.append(f"{full_k}=False")
        for s2_k in ("enable_s2_twap_lock_live", "enable_s2_negrisk_presplit_yes_live"):
            full_k = f"{prefix}{s2_k}"
            if full_k in rb_map and bool(rb_map[full_k]):
                rb_map[full_k] = False
                stripped.append(f"{full_k}=False")
        if protect_domain_b:
            db_k = f"{prefix}enable_domain_b_rebate_maker_live"
            if db_k in rb_map and bool(rb_map[db_k]):
                rb_map[db_k] = False
                stripped.append(f"{db_k}=False")
        if protect_lp2a:
            for lp_k in ("enable_v8_lp_2a_cover_floor_complete_set", "v8_lp_2a_allow_managed_loss_quoter"):
                full_k = f"{prefix}{lp_k}"
                if full_k in rb_map and bool(rb_map[full_k]):
                    rb_map[full_k] = False
                    stripped.append(f"{full_k}=False")
        for k_any in list(rb_map.keys()):
            k_sub = str(k_any)[len(prefix):] if prefix and str(k_any).startswith(prefix) else str(k_any)
            k_low = k_sub.strip().lower()
            if k_low.startswith("enable_b2_") and bool(rb_map[k_any]):
                rb_map[k_any] = False
                stripped.append(f"{k_any}=False")
        if post_clinch_only:
            sl_k = f"{prefix}single_leg_post_clinch_only_mode"
            if sl_k in rb_map and rb_map[sl_k] is not True:
                rb_map[sl_k] = True
                stripped.append(f"{sl_k}=True")
            for pco_false_k in (
                "enable_barbell_graduated_live",
                "enable_directional_graduated_live",
                "enable_two_leg_maker_anchor_boxes",
                "enable_c1_passive_maker_first",
                "enable_xm_passive_maker_canary",
                "enable_live_synth_split_router",
                "enable_zerofee1_mergeable_sweeper",
                "enable_nr_m1_dead_seed_fanout",
            ):
                full_pco_k = f"{prefix}{pco_false_k}"
                if full_pco_k in rb_map and bool(rb_map[full_pco_k]):
                    rb_map[full_pco_k] = False
                    stripped.append(f"{full_pco_k}=False")
        paused_k = f"{prefix}paused_riskless_sleeves"
        if paused_k in rb_map and isinstance(rb_map[paused_k], list):
            cur_p = list(rb_map[paused_k])
            cur_pu = {str(x).strip().upper() for x in cur_p if str(x).strip()}
            base_paused_src = list((base_rb_cfg or {}).get("paused_riskless_sleeves") or ())
            for bp in base_paused_src + list(QUARANTINED_PAUSED_SLEEVES):
                bp_s = str(bp).strip()
                if bp_s and _is_quarantined_paused_sleeve(
                    bp_s, include_lp2a=protect_lp2a, include_domain_b=protect_domain_b
                ) and bp_s.upper() not in cur_pu:
                    cur_p.append(bp_s)
                    cur_pu.add(bp_s.upper())
                    stripped.append(f"{paused_k}+={bp_s}")
            rb_map[paused_k] = cur_p

    if isinstance(ov_clean.get("selective_barbell_allowlist"), list):
        ov_clean["selective_barbell_allowlist"] = _clean_track_list(
            ov_clean["selective_barbell_allowlist"], "selective_barbell_allowlist"
        )
    if isinstance(ov_clean.get("riskless_boxes"), dict):
        _sanitize_rb_mapping(ov_clean["riskless_boxes"], "")
    if isinstance(ov_clean.get("set_deltas"), dict):
        _sanitize_rb_mapping(ov_clean["set_deltas"], "riskless_boxes.")

    if post_clinch_only:
        for ov_canary_k in ("allow_r0_tournament_auto_canary", "allow_barbell_auto_canary"):
            if bool(ov_clean.get(ov_canary_k, False)):
                ov_clean[ov_canary_k] = False
                stripped.append(f"{ov_canary_k}=False")
        if ov_clean.get("manual_graduation_only") is False:
            ov_clean["manual_graduation_only"] = True
            stripped.append("manual_graduation_only=True")

    if isinstance(ov_clean.get("remove_paused_riskless_sleeves"), list):
        new_rm: List[Any] = []
        for s_rm in ov_clean["remove_paused_riskless_sleeves"]:
            if _is_quarantined_paused_sleeve(s_rm, include_lp2a=protect_lp2a, include_domain_b=protect_domain_b):
                stripped.append(f"remove_paused_riskless_sleeves:{s_rm}")
            else:
                new_rm.append(s_rm)
        ov_clean["remove_paused_riskless_sleeves"] = new_rm

    return ov_clean, sorted(set(stripped))


def _sf(val: Any, default: float = 0.0) -> float:
    if val is None or isinstance(val, bool):
        return float(default)
    try:
        return float(val)
    except (TypeError, ValueError):
        return float(default)


def _load_json(path: Path) -> Optional[Dict[str, Any]]:
    if not path.exists():
        return None
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
        return doc if isinstance(doc, dict) else None
    except Exception:
        return None


def _atomic_write_json(path: Path, obj: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(obj, indent=2, sort_keys=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def _append_jsonl(path: Path, rec: Mapping[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, sort_keys=True) + "\n")


def _get_dotted(doc: Mapping[str, Any], dotted_key: str) -> Any:
    cur: Any = doc
    for part in dotted_key.split("."):
        if not isinstance(cur, Mapping) or part not in cur:
            return None
        cur = cur[part]
    return cur


def _set_dotted(doc: Dict[str, Any], dotted_key: str, value: Any) -> None:
    parts = dotted_key.split(".")
    cur = doc
    for part in parts[:-1]:
        nxt = cur.get(part)
        if not isinstance(nxt, dict):
            nxt = {}
            cur[part] = nxt
        cur = nxt
    cur[parts[-1]] = value


def _apply_validated_config_mutation(
    config_path: Path,
    *,
    set_deltas: Mapping[str, Any],
    remove_paused_sleeves: Sequence[str] = (),
    add_paused_sleeves: Sequence[str] = (),
    backup_dir: Optional[Path] = None,
    dry_run: bool = True,
    now_ts: float,
    approvals_dir: Optional[Path] = None,
    enforce_permission_gate: bool = True,
    overlay_path: Optional[Path] = None,
    write_base_config: bool = True,
    domain_tag: str = "all",
    overlay_extra: Optional[Mapping[str, Any]] = None,
    clear_overlay_keys: Sequence[str] = (),
) -> Tuple[Dict[str, Any], Dict[str, Any], Optional[str]]:
    """
    Validates & (when `dry_run=False`) atomically updates runtime overlay (`auto_grad_config_overlay.json`)
    — and optionally base `config_path` — so `deploy_polymarket_live.py` NEVER clobbers graduated winners
    or resurrects rolled-back losers!
    Returns `(previous_values_map, applied_deltas_map, backup_file_path_str)`.
    Raises `ValueError`/`PermissionError` before touching disk if `_deep_merge_validated` or `PermissionGate` rejects.
    """
    from src.polymarket_research.holistic_strategy_governance import _apply_auto_grad_overlay_dict

    raw_base = json.loads(config_path.read_text(encoding="utf-8"))
    _is_prod_cfg_mut = Path(config_path).resolve() == DEFAULT_STRATEGY_CONFIG_PATH.resolve()
    _base_rb_mut = raw_base.get("riskless_boxes") if isinstance(raw_base.get("riskless_boxes"), Mapping) else {}
    _allow_v14_shield_mut = bool(_base_rb_mut.get("allow_graduated_v14_bleed_shield_domain_a_promotion", False))
    _v14_shield_grad_call = bool(
        domain_tag == "domain_a_grad"
        and _allow_v14_shield_mut
        and isinstance(overlay_extra, Mapping)
        and str(overlay_extra.get("domain_a_approved_winner_track") or "").strip() == DOMAIN_A_V14_SHIELD_TRACK
    )
    _protect_lp2a_mut = (
        False
        if _v14_shield_grad_call
        else bool(
            FREEZE_DOMAIN_A_AUTO_GRADUATION
            or _base_rb_mut.get("freeze_domain_a_auto_graduation", False)
            or (not bool(_base_rb_mut.get("enable_v8_lp_2a_cover_floor_complete_set", False)))
        )
    )
    _protect_domb_mut = bool(RETIRED_DOMAIN_B_PREFIXES)
    _blocked_bb_mut = _blocked_barbell_tracks_set(_base_rb_mut, is_prod_config=_is_prod_cfg_mut)

    def _is_quarantined_item_mut(item: Any) -> bool:
        iu = str(item).strip().upper()
        if not iu:
            return False
        if iu in _blocked_bb_mut:
            return True
        return _is_quarantined_paused_sleeve(iu, include_lp2a=_protect_lp2a_mut, include_domain_b=_protect_domb_mut)

    existing_ov: Dict[str, Any] = {}
    if overlay_path is not None and overlay_path.exists():
        try:
            loaded_ov = json.loads(overlay_path.read_text(encoding="utf-8"))
            if isinstance(loaded_ov, dict):
                existing_ov = loaded_ov
        except Exception:
            existing_ov = {}
    raw_cfg = (
        _apply_auto_grad_overlay_dict(raw_base, existing_ov, approvals_dir=approvals_dir)
        if existing_ov
        else copy.deepcopy(raw_base)
    )

    if enforce_permission_gate:
        for _dk_chk, _dv_chk in set_deltas.items():
            _dk_cs = str(_dk_chk)
            if _dk_cs in (
                "riskless_boxes.barbell_graduated_tracks",
                "riskless_boxes.graduated_wave1_allowed_barbell_tracks",
                "riskless_boxes.directional_graduated_sleeves",
            ) and isinstance(_dv_chk, list):
                _prev_items_u = {str(x).strip().upper() for x in (_get_dotted(raw_cfg, _dk_cs) or ())}
                _bad_items = [
                    x for x in _dv_chk
                    if _is_quarantined_item_mut(x) and str(x).strip().upper() not in _prev_items_u
                ]
                if _bad_items:
                    raise PermissionError(f"QUARANTINED_SLEEVE_BLOCKED: {_dk_cs} contains {_bad_items}")
            elif _dk_cs in (
                "riskless_boxes.barbell_track_nav_pct_overrides",
                "riskless_boxes.graduated_kelly_min_nav_pct_overrides",
                "riskless_boxes.directional_sleeve_nav_pct_overrides",
            ) and isinstance(_dv_chk, dict):
                _prev_map_chk = _get_dotted(raw_cfg, _dk_cs)
                _prev_keys_u = (
                    {str(k).strip().upper() for k in _prev_map_chk.keys()}
                    if isinstance(_prev_map_chk, Mapping)
                    else set()
                )
                _bad_keys = [
                    k for k in _dv_chk.keys()
                    if _is_quarantined_item_mut(k) and str(k).strip().upper() not in _prev_keys_u
                ]
                if _bad_keys:
                    raise PermissionError(f"QUARANTINED_SLEEVE_BLOCKED: {_dk_cs} contains {_bad_keys}")
            elif _dk_cs in (
                "riskless_boxes.enable_barbell_t5b_weather_live",
                "riskless_boxes.enable_barbell_t5b_sports_live",
                "riskless_boxes.enable_barbell_t4g_map_winner_live",
                "riskless_boxes.enable_s2_twap_lock_live",
                "riskless_boxes.enable_s2_negrisk_presplit_yes_live",
            ) and bool(_dv_chk):
                raise PermissionError(f"QUARANTINED_SLEEVE_BLOCKED: {_dk_cs}=True")
            elif _dk_cs.lower().startswith("riskless_boxes.enable_b2_") and bool(_dv_chk):
                raise PermissionError(f"QUARANTINED_SLEEVE_BLOCKED: {_dk_cs}=True")
            elif _protect_domb_mut and _dk_cs == "riskless_boxes.enable_domain_b_rebate_maker_live" and bool(_dv_chk):
                raise PermissionError("QUARANTINED_SLEEVE_BLOCKED: riskless_boxes.enable_domain_b_rebate_maker_live=True")
            elif _protect_lp2a_mut and _dk_cs in (
                "riskless_boxes.enable_v8_lp_2a_cover_floor_complete_set",
                "riskless_boxes.v8_lp_2a_allow_managed_loss_quoter",
            ) and bool(_dv_chk):
                raise PermissionError(f"QUARANTINED_SLEEVE_BLOCKED: {_dk_cs}=True")
        if bool(set_deltas.get("riskless_boxes.enable_directional_graduated_live", False)):
            _req_dir_sl = set_deltas.get("riskless_boxes.directional_graduated_sleeves")
            if isinstance(_req_dir_sl, list) and not [x for x in _req_dir_sl if not _is_quarantined_item_mut(x)]:
                raise PermissionError("QUARANTINED_SLEEVE_BLOCKED: enable_directional_graduated_live=True with no non-quarantined sleeves")
        for _s_rm_chk in remove_paused_sleeves:
            if _is_quarantined_paused_sleeve(_s_rm_chk, include_lp2a=_protect_lp2a_mut, include_domain_b=_protect_domb_mut):
                raise PermissionError(f"QUARANTINED_SLEEVE_BLOCKED: remove_paused_sleeves={_s_rm_chk}")

    # Filter quarantined deferred tracks & paused sleeves out of incoming mutations (e.g. enforce_permission_gate=False)
    clean_set_deltas: Dict[str, Any] = {}
    for _dk_in, _dv_in in set_deltas.items():
        _dk_s = str(_dk_in)
        _dv_c = copy.deepcopy(_dv_in)
        if _dk_s in (
            "riskless_boxes.barbell_graduated_tracks",
            "riskless_boxes.graduated_wave1_allowed_barbell_tracks",
            "riskless_boxes.directional_graduated_sleeves",
        ) and isinstance(_dv_c, list):
            _dv_c = [x for x in _dv_c if not _is_quarantined_item_mut(x)]
        elif _dk_s in (
            "riskless_boxes.barbell_track_nav_pct_overrides",
            "riskless_boxes.graduated_kelly_min_nav_pct_overrides",
            "riskless_boxes.directional_sleeve_nav_pct_overrides",
        ) and isinstance(_dv_c, dict):
            _dv_c = {k: v for k, v in _dv_c.items() if not _is_quarantined_item_mut(k)}
        elif _dk_s in (
            "riskless_boxes.enable_barbell_t5b_weather_live",
            "riskless_boxes.enable_barbell_t5b_sports_live",
            "riskless_boxes.enable_barbell_t4g_map_winner_live",
            "riskless_boxes.enable_s2_twap_lock_live",
            "riskless_boxes.enable_s2_negrisk_presplit_yes_live",
        ) and bool(_dv_c):
            _dv_c = False
        elif _dk_s.lower().startswith("riskless_boxes.enable_b2_") and bool(_dv_c):
            _dv_c = False
        elif _protect_domb_mut and _dk_s == "riskless_boxes.enable_domain_b_rebate_maker_live" and bool(_dv_c):
            _dv_c = False
        elif _protect_lp2a_mut and _dk_s in (
            "riskless_boxes.enable_v8_lp_2a_cover_floor_complete_set",
            "riskless_boxes.v8_lp_2a_allow_managed_loss_quoter",
        ) and bool(_dv_c):
            _dv_c = False
        elif _dk_s == "riskless_boxes.paused_riskless_sleeves" and isinstance(_dv_c, list):
            _cur_pu_m = {str(x).strip().upper() for x in _dv_c if str(x).strip()}
            for _bp_m in list(_base_rb_mut.get("paused_riskless_sleeves") or ()) + list(QUARANTINED_PAUSED_SLEEVES):
                _bp_ms = str(_bp_m).strip()
                if _bp_ms and _is_quarantined_paused_sleeve(
                    _bp_ms, include_lp2a=_protect_lp2a_mut, include_domain_b=_protect_domb_mut
                ) and _bp_ms.upper() not in _cur_pu_m:
                    _dv_c.append(_bp_ms)
                    _cur_pu_m.add(_bp_ms.upper())
        clean_set_deltas[_dk_s] = _dv_c
    if (
        "riskless_boxes.directional_graduated_sleeves" in clean_set_deltas
        and isinstance(clean_set_deltas["riskless_boxes.directional_graduated_sleeves"], list)
        and not clean_set_deltas["riskless_boxes.directional_graduated_sleeves"]
        and bool(clean_set_deltas.get("riskless_boxes.enable_directional_graduated_live"))
    ):
        clean_set_deltas["riskless_boxes.enable_directional_graduated_live"] = False
    clean_remove_paused = [
        s_rm for s_rm in remove_paused_sleeves
        if not _is_quarantined_paused_sleeve(
            s_rm, include_lp2a=_protect_lp2a_mut, include_domain_b=_protect_domb_mut
        )
    ]

    new_cfg = copy.deepcopy(raw_cfg)
    prev_vals: Dict[str, Any] = {}
    applied: Dict[str, Any] = {}

    for dk, dv in clean_set_deltas.items():
        prev_vals[dk] = copy.deepcopy(_get_dotted(raw_cfg, dk))
        _set_dotted(new_cfg, dk, copy.deepcopy(dv))
        applied[dk] = copy.deepcopy(dv)

    if clean_remove_paused or add_paused_sleeves:
        rb = new_cfg.setdefault("riskless_boxes", {})
        cur_p = list(rb.get("paused_riskless_sleeves") or [])
        prev_vals["riskless_boxes.paused_riskless_sleeves"] = list(cur_p)
        for s_rm in clean_remove_paused:
            cur_p = [x for x in cur_p if str(x) != str(s_rm)]
        for s_add in add_paused_sleeves:
            if str(s_add) not in cur_p:
                cur_p.append(str(s_add))
        rb["paused_riskless_sleeves"] = cur_p
        applied["riskless_boxes.paused_riskless_sleeves"] = list(cur_p)

    # Strict governance & Zero-Trust PermissionGate validation BEFORE touching disk!
    _deep_merge_validated(DEFAULT_HOLISTIC_CONFIG, new_cfg)
    if enforce_permission_gate:
        gate = PermissionGate(approvals_dir=approvals_dir)
        pg_ok, pg_viols = gate.inspect_config_envelope(raw_cfg, new_cfg)
        if not pg_ok:
            raise PermissionError(f"PermissionGate rejected config mutation: {'; '.join(pg_viols)}")

    bak_str: Optional[str] = None
    if not dry_run:
        if backup_dir is not None:
            backup_dir.mkdir(parents=True, exist_ok=True)
            stamp = datetime.fromtimestamp(now_ts, tz=timezone.utc).strftime("%Y%m%d_%H%M%S")
            safe_tag = "".join(ch for ch in str(domain_tag or "all").lower() if ch.isalnum() or ch == "_") or "all"
            bak_p = backup_dir / f"strategy_and_risk.pre_grad_{safe_tag}_{stamp}.json"
            bak_p.write_text(json.dumps(raw_cfg, indent=2, sort_keys=False) + "\n", encoding="utf-8")
            bak_str = str(bak_p)
        if overlay_path is not None:
            ov_out = copy.deepcopy(existing_ov) if isinstance(existing_ov, dict) else {}
            ov_deltas = dict(ov_out.get("set_deltas") or {})
            for ck in clear_overlay_keys:
                ov_deltas.pop(str(ck), None)
            for dk, dv in clean_set_deltas.items():
                ov_deltas[str(dk)] = copy.deepcopy(dv)
            ov_out["schema"] = "dominus_auto_grad_config_overlay_v1"
            ov_out["set_deltas"] = ov_deltas
            rm_list = list(ov_out.get("remove_paused_riskless_sleeves") or [])
            add_list = list(ov_out.get("add_paused_riskless_sleeves") or [])
            for s_rm in clean_remove_paused:
                s_u = str(s_rm).strip()
                add_list = [x for x in add_list if str(x).strip().upper() != s_u.upper()]
                if s_u and s_u.upper() not in {str(x).strip().upper() for x in rm_list}:
                    rm_list.append(s_u)
            for s_add in add_paused_sleeves:
                s_u = str(s_add).strip()
                rm_list = [x for x in rm_list if str(x).strip().upper() != s_u.upper()]
                if s_u and s_u.upper() not in {str(x).strip().upper() for x in add_list}:
                    add_list.append(s_u)
            ov_out["remove_paused_riskless_sleeves"] = rm_list
            ov_out["add_paused_riskless_sleeves"] = add_list
            if isinstance(overlay_extra, Mapping):
                for ek, ev in overlay_extra.items():
                    ov_out[str(ek)] = copy.deepcopy(ev)
            ov_out, _ = _sanitize_quarantined_overlay_dict(
                ov_out,
                base_rb_cfg=_base_rb_mut,
                protect_lp2a=_protect_lp2a_mut,
                protect_domain_b=_protect_domb_mut,
                is_prod_config=_is_prod_cfg_mut,
            )
            _ov_sem_old = (
                {k: v for k, v in existing_ov.items() if k != "updated_at_utc"}
                if isinstance(existing_ov, dict)
                else None
            )
            _ov_sem_new = {k: v for k, v in ov_out.items() if k != "updated_at_utc"}
            if (not overlay_path.exists()) or (_ov_sem_new != _ov_sem_old):
                ov_out["updated_at_utc"] = datetime.fromtimestamp(now_ts, tz=timezone.utc).isoformat()
                _atomic_write_json(overlay_path, ov_out)
        if write_base_config:
            _atomic_write_json(config_path, new_cfg)
    return prev_vals, applied, bak_str


def _emergency_kill_overlay(
    overlay_path: Optional[Path],
    *,
    set_deltas: Mapping[str, Any],
    add_paused_sleeves: Sequence[str] = (),
    clear_overlay_keys: Sequence[str] = (),
    now_ts: float,
) -> bool:
    """Fail-safe minimal kill write directly to runtime overlay when full validated rollback raises."""
    if overlay_path is None:
        return False
    try:
        ov_out: Dict[str, Any] = {}
        if overlay_path.exists():
            try:
                loaded = json.loads(overlay_path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict):
                    ov_out = loaded
            except Exception:
                ov_out = {}
        ov_deltas = dict(ov_out.get("set_deltas") or {})
        for ck in clear_overlay_keys:
            ov_deltas.pop(str(ck), None)
        for dk, dv in set_deltas.items():
            ov_deltas[str(dk)] = copy.deepcopy(dv)
        ov_out["schema"] = "dominus_auto_grad_config_overlay_v1"
        ov_out["set_deltas"] = ov_deltas
        rm_list = list(ov_out.get("remove_paused_riskless_sleeves") or [])
        add_list = list(ov_out.get("add_paused_riskless_sleeves") or [])
        for s_add in add_paused_sleeves:
            s_u = str(s_add).strip()
            rm_list = [x for x in rm_list if str(x).strip().upper() != s_u.upper()]
            if s_u and s_u.upper() not in {str(x).strip().upper() for x in add_list}:
                add_list.append(s_u)
        ov_out["remove_paused_riskless_sleeves"] = rm_list
        ov_out["add_paused_riskless_sleeves"] = add_list
        ov_out["updated_at_utc"] = datetime.fromtimestamp(now_ts, tz=timezone.utc).isoformat()
        _atomic_write_json(overlay_path, ov_out)
        return True
    except Exception:
        return False


def _post_grad_live_stats(
    live_harvester_state: Optional[Mapping[str, Any]],
    *,
    sleeve_match: str,
    since_ts: float,
    archive_path: Optional[Path] = None,
    use_entry_ts: bool = False,
    prefer_cash_pnl: bool = False,
    lp_rewards_ledger: Optional[Mapping[str, Any]] = None,
) -> Dict[str, Any]:
    """Computes live realized stats strictly for trades AFTER `since_ts` (including archived closed trades)."""
    rows: List[Mapping[str, Any]] = []
    seen_tids: set[str] = set()
    if archive_path is not None and archive_path.exists():
        try:
            _arch_lines = archive_path.read_text(encoding="utf-8", errors="ignore").splitlines()
        except Exception:
            _arch_lines = []
        for ln in _arch_lines:
            ln_s = ln.strip()
            if not ln_s:
                continue
            try:
                obj = json.loads(ln_s)
            except Exception:
                continue
            if isinstance(obj, Mapping):
                tk = str(obj.get("trade_id") or "").strip()
                if tk:
                    seen_tids.add(tk)
                rows.append(obj)
    if isinstance(live_harvester_state, Mapping):
        for tr in (live_harvester_state.get("closed_positions") or []):
            if not isinstance(tr, Mapping):
                continue
            tk = str(tr.get("trade_id") or "").strip()
            if tk and tk in seen_tids:
                continue
            rows.append(tr)
    if not rows:
        return {"closed": 0, "wins": 0, "losses": 0, "net_pnl": 0.0, "max_loss": 0.0, "pf": 0.0, "lp_rewards_usd": 0.0}
    target = sleeve_match.upper()
    closed, wins, losses = 0, 0, 0
    net, gw, gl, max_l = 0.0, 0.0, 0.0, 0.0
    for tr in rows:
        slv = str(tr.get("sleeve") or tr.get("strategy_id") or "").upper()
        if target not in slv:
            continue
        if use_entry_ts:
            ts = _parse_ts(tr.get("entry_ts")) or _parse_ts(tr.get("exit_ts")) or _parse_ts(tr.get("settled_at_utc"))
        else:
            ts = (
                _parse_ts(tr.get("exit_ts"))
                or _parse_ts(tr.get("settled_at_utc"))
                or _parse_ts(tr.get("closed_ts"))
                or _parse_ts(tr.get("entry_ts"))
            )
        if ts > 0.0 and ts < float(since_ts) - 1e-6:
            continue
        if prefer_cash_pnl and tr.get("realized_cash_pnl_usd") is not None:
            pnl = _sf(tr.get("realized_cash_pnl_usd"), 0.0)
        else:
            pnl = _sf(tr.get("net_pnl_usd"), 0.0)
        closed += 1
        net += pnl
        if pnl > 1e-9:
            wins += 1
            gw += pnl
        elif pnl < -1e-9:
            losses += 1
            gl += abs(pnl)
            max_l = max(max_l, abs(pnl))
    lp_rew_credit = 0.0
    if isinstance(lp_rewards_ledger, Mapping) and "LP_2A" in target:
        since_day = datetime.fromtimestamp(float(since_ts), tz=timezone.utc).strftime("%Y-%m-%d")
        daily_u = lp_rewards_ledger.get("daily_usd") if isinstance(lp_rewards_ledger.get("daily_usd"), Mapping) else {}
        for dk, dv in daily_u.items():
            if str(dk) > since_day:
                lp_rew_credit += max(0.0, _sf(dv, 0.0))
        net += lp_rew_credit
    pf = round(gw / max(1e-6, gl), 3) if gl > 0.0 else (99.0 if gw > 0.0 else 0.0)
    return {
        "closed": closed,
        "wins": wins,
        "losses": losses,
        "net_pnl": round(net, 6),
        "max_loss": round(max_l, 4),
        "pf": pf,
        "lp_rewards_usd": round(lp_rew_credit, 4),
    }


def run_auto_graduation_cycle(
    *,
    lab_dir: Path = DEFAULT_LAB_DIR,
    prod_data_dir: Path = DEFAULT_PROD_DATA_DIR,
    strategy_config_path: Path = DEFAULT_STRATEGY_CONFIG_PATH,
    master_stop_paths: Sequence[Path] = DEFAULT_MASTER_STOP_PATHS,
    approvals_dir: Optional[Path] = None,
    barbell_state_path: Optional[Path] = None,
    directional_db_path: Optional[Path] = None,
    apply: bool = False,
    manual_graduation_only: bool = False,
    max_arena_age_sec: float = 1800.0,
    now_ts: Optional[float] = None,
) -> Dict[str, Any]:
    """
    Executes one deterministic, idempotent auto-graduation + canary-scaling + rollback cycle.
    """
    now_f = float(time.time() if now_ts is None else now_ts)
    now_iso = datetime.fromtimestamp(now_f, tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    for stop_p in master_stop_paths:
        if Path(stop_p).exists():
            return {"status": "SKIPPED_MASTER_STOP", "evaluated_utc": now_iso, "stop_file": str(stop_p), "actions": []}

    _is_default_lab = Path(lab_dir).resolve() == DEFAULT_LAB_DIR.resolve()
    eff_barbell_path = (
        Path(barbell_state_path)
        if barbell_state_path is not None
        else (
            (Path(lab_dir).parent / "barbell_shadow_arena" / "barbell_shadow_state.json")
            if (Path(lab_dir).parent / "barbell_shadow_arena" / "barbell_shadow_state.json").exists()
            else (DEFAULT_BARBELL_STATE_PATH if _is_default_lab else None)
        )
    )
    eff_dir_db_path = (
        Path(directional_db_path)
        if directional_db_path is not None
        else (
            (Path(lab_dir).parent / "directional_alpha" / "shadow_research.sqlite3")
            if (Path(lab_dir).parent / "directional_alpha" / "shadow_research.sqlite3").exists()
            else (DEFAULT_DIRECTIONAL_DB_PATH if _is_default_lab else None)
        )
    )
    _has_bb_or_dir = bool(
        (eff_barbell_path is not None and eff_barbell_path.exists())
        or (eff_dir_db_path is not None and eff_dir_db_path.exists())
    )

    arena_path = lab_dir / "arena_state.json"
    arena_state = _load_json(arena_path)
    arena_age_s = 0.0
    arena_stale = False
    if arena_state is None:
        if not _has_bb_or_dir:
            return {"status": "SKIPPED_NO_ARENA_STATE", "evaluated_utc": now_iso, "actions": []}
        arena_stale = True
    elif max_arena_age_sec > 0.0:
        try:
            arena_age_s = max(0.0, now_f - arena_path.stat().st_mtime)
        except OSError:
            arena_age_s = 999999.0
        if arena_age_s > max_arena_age_sec:
            if not _has_bb_or_dir:
                return {"status": "SKIPPED_STALE_ARENA_STATE", "evaluated_utc": now_iso, "arena_age_sec": round(arena_age_s, 1), "actions": []}
            arena_stale = True

    baseline_20 = _load_json(lab_dir / "arena_state.pre_20track.bak.json")
    baseline_v3 = _load_json(lab_dir / "arena_state.pre_v3_3to5pct.bak.json")
    lp_ledger = _load_json(prod_data_dir / "lp_rewards_ledger.json") or _load_json(lab_dir / "prod_telemetry" / "lp_rewards_ledger.json")
    live_st = _load_json(prod_data_dir / "live_harvester_state.json") or _load_json(lab_dir / "prod_telemetry" / "live_harvester_state.json") or {}
    a124_st = _load_json(prod_data_dir / "alpha124_shadow_state.json") or _load_json(lab_dir / "prod_telemetry" / "alpha124_shadow_state.json")
    eff_approvals_dir = Path(approvals_dir) if approvals_dir is not None else (prod_data_dir / "paa" / "approvals")

    # Safety halt check: Phase A rollbacks ALWAYS run; Phase B new promotions & canary scale-ups block!
    acct_safeguard_file = prod_data_dir / "paa" / "ACCOUNTING_SAFEGUARD_ACTIVE.json"
    safety_halt_reasons: List[str] = []
    if acct_safeguard_file.exists():
        safety_halt_reasons.append(f"ACCOUNTING_SAFEGUARD_FILE:{acct_safeguard_file}")
    if isinstance(live_st, Mapping):
        if bool(live_st.get("risk_halt")):
            safety_halt_reasons.append("LIVE_HARVESTER_RISK_HALT")
        if bool(live_st.get("accounting_safeguard_active")):
            safety_halt_reasons.append("LIVE_HARVESTER_ACCOUNTING_SAFEGUARD")

    # Owner manual-graduation-only directive: blocks ALL Phase A canary auto-scale-ups & ALL Phase B
    # auto-promotions while still generating fresh scorecards/reports and running Phase A safety rollbacks.
    overlay_path_pre = Path(prod_data_dir) / "auto_grad_config_overlay.json"
    _ov_pre = _load_json(overlay_path_pre) or {}
    _base_rb_pre = (_load_json(strategy_config_path) or {}).get("riskless_boxes") or {}
    _post_clinch_only_pre = bool(_base_rb_pre.get("single_leg_post_clinch_only_mode", False))
    manual_only_reasons: List[str] = []
    if _post_clinch_only_pre:
        manual_only_reasons.append("SINGLE_LEG_POST_CLINCH_ONLY_MODE")
    if bool(manual_graduation_only):
        manual_only_reasons.append("CLI_MANUAL_GRADUATION_ONLY")
    has_sentinel_manual = False
    for _m_path in (
        Path(prod_data_dir) / "MANUAL_GRADUATION_ONLY",
        Path(prod_data_dir) / "paa" / "MANUAL_GRADUATION_ONLY",
    ):
        if _m_path.exists():
            has_sentinel_manual = True
            manual_only_reasons.append(f"SENTINEL_FILE:{_m_path}")
    if bool(_ov_pre.get("manual_graduation_only", False)):
        manual_only_reasons.append("OVERLAY_MANUAL_GRADUATION_ONLY")
    is_manual_graduation_only = len(manual_only_reasons) > 0
    promotions_blocked = (len(safety_halt_reasons) > 0) or is_manual_graduation_only
    # PCL-082: Selective opt-in auto-canary (`default: False`!) allowing ONLY statistically graduated
    # Wave-6 `R0_01..R0_32` (`<= 2.5%` NAV) or Barbell (`<= 3.0%` NAV) tracks while keeping
    # Domain A (`LP_2A`/`S2`), Domain B, B4 & directional sleeves strictly frozen under
    # `manual_graduation_only: true`. Emergency CLI flag, sentinel file, or `single_leg_post_clinch_only_mode` ALWAYS overrides!
    _hard_manual_override = bool(manual_graduation_only) or has_sentinel_manual or _post_clinch_only_pre
    allow_r0_selective_canary = bool(
        (not _hard_manual_override)
        and (not safety_halt_reasons)
        and bool(_ov_pre.get("allow_r0_tournament_auto_canary", False))
    )
    allow_barbell_selective_canary = bool(
        (not _hard_manual_override)
        and (not safety_halt_reasons)
        and bool(_ov_pre.get("allow_barbell_auto_canary", False))
    )
    _sel_r0_cap_pct = min(0.025, max(0.010, float(_ov_pre.get("selective_r0_canary_max_nav_pct", 0.025) or 0.025)))
    _sel_bb_cap_pct = min(0.030, max(0.010, float(_ov_pre.get("selective_barbell_canary_max_nav_pct", 0.030) or 0.030)))
    _sel_bb_allowlist = {
        str(x).strip().upper()
        for x in (_ov_pre.get("selective_barbell_allowlist") or ())
        if str(x).strip()
    }
    _selective_promoted_tracks: List[str] = []
    _selective_awaiting_tracks: List[str] = []

    if not arena_stale and arena_state is not None:
        report = evaluate_graduation(
            arena_state,
            baseline_20track=baseline_20,
            baseline_v3=baseline_v3,
            lp_rewards_ledger=lp_ledger,
            live_harvester_state=live_st,
            alpha124_shadow_state=a124_st,
            now_ts=now_f,
        )
    else:
        # PCL-044 / PCL-045: Decouple Barbell & Directional Phase A rollbacks / Phase B evaluation
        # from stale or retired Rewards Arena while keeping `render_graduation_markdown()` schema-valid!
        _retired_ctrl = {"run_rate_usd_day": 0.0, "hours": 0.0}
        report = {
            "schema": "dominus_shadow_graduation_report_v2",
            "evaluated_utc": now_iso,
            "evaluated_at_utc": now_iso,
            "control_full": dict(_retired_ctrl),
            "control_h2h": dict(_retired_ctrl),
            "domain_a": {
                "status": "STALE_SKIPPED",
                "winner": None,
                "winner_track": None,
                "candidates": {},
                "tracks": {},
                "promotion_manifest": None,
            },
            "domain_b": {
                "status": "STALE_SKIPPED",
                "winner": None,
                "winner_track": None,
                "candidates": {},
                "tracks": {},
                "promotion_manifest": None,
            },
            "b4_wick_lock": {"status": "NO_GRADUATION_KEEP_PAUSED"},
        }

    # PCL-041: Evaluate Wave B Barbell Shadow Arena & Directional Alpha Shadow Engine
    barbell_eval: Optional[Dict[str, Any]] = None
    if eff_barbell_path is not None and eff_barbell_path.exists():
        bb_st = _load_json(eff_barbell_path)
        if bb_st is not None:
            barbell_eval = evaluate_barbell_tournament_graduation(bb_st, now_ts=now_f)
    directional_eval: Optional[Dict[str, Any]] = None
    if eff_dir_db_path is not None and eff_dir_db_path.exists():
        dir_st_doc = _load_json(eff_dir_db_path.parent / "directional_shadow_status.json")
        directional_eval = evaluate_directional_alpha_graduation(eff_dir_db_path, now_ts=now_f, status_doc=dir_st_doc)
    report["barbell_wave_b"] = barbell_eval
    report["directional_alpha"] = directional_eval

    state_path = lab_dir / "auto_graduation_state.json"
    events_path = lab_dir / "auto_graduation_events.jsonl"
    backup_dir = lab_dir / "auto_grad_backups"
    ag_state = _load_json(state_path) or {"schema": "dominus_auto_graduation_state_v1", "domains": {}}
    domains: Dict[str, Dict[str, Any]] = ag_state.setdefault("domains", {})
    actions: List[Dict[str, Any]] = []

    def _log_event(ev: Dict[str, Any]) -> None:
        actions.append(ev)
        if apply:
            _append_jsonl(events_path, ev)

    overlay_path = Path(prod_data_dir) / "auto_grad_config_overlay.json"
    archive_path = Path(prod_data_dir) / "closed_positions_archive.jsonl"
    # On production default config path, write ONLY the deploy-safe runtime overlay (never dirtying git/DEPLOY_MANIFEST);
    # when a caller passes a custom temp strategy_config_path (e.g. unit tests), also update it for backward compat.
    write_base_cfg = Path(strategy_config_path).resolve() != DEFAULT_STRATEGY_CONFIG_PATH.resolve()

    # ------------------------------------------------------------------
    # PHASE A: Post-Graduation Automatic Rollback & Canary Scaling Watchdog
    #          (PCL-038: NAV-scaled via execution_control_plane above $260 NAV
    #          so $500-$5,000 deposits never trigger false-positive lockouts!)
    # ------------------------------------------------------------------
    _nav_rb = _sf(live_st.get("reconciled_nav_usd"), _sf(live_st.get("live_bankroll"), 0.0))
    _rb_cfg_ag = (_load_json(strategy_config_path) or {}).get("riskless_boxes") or {}
    _allow_v14_shield = bool(_rb_cfg_ag.get("allow_graduated_v14_bleed_shield_domain_a_promotion", False))
    _da_existing = domains.get("domain_a") if isinstance(domains.get("domain_a"), Mapping) else {}
    _v14_shield_active_grad = bool(
        _allow_v14_shield
        and _da_existing.get("status") == "GRADUATED"
        and str(_da_existing.get("winner_track") or "") == DOMAIN_A_V14_SHIELD_TRACK
    )
    _freeze_domain_a = bool(
        FREEZE_DOMAIN_A_AUTO_GRADUATION
        or _rb_cfg_ag.get("freeze_domain_a_auto_graduation", False)
        or (not bool(_rb_cfg_ag.get("enable_v8_lp_2a_cover_floor_complete_set", False)))
    )
    if _freeze_domain_a and (not _v14_shield_active_grad) and apply and overlay_path.exists():
        _ov_cur = _load_json(overlay_path)
        if isinstance(_ov_cur, dict):
            _ov_clean = copy.deepcopy(_ov_cur)
            _ov_clean["domain_a_frozen"] = True
            _ov_rb = _ov_clean.get("riskless_boxes")
            if isinstance(_ov_rb, dict):
                for _ok in list(_ov_rb.keys()):
                    if str(_ok).startswith(("v8_lp_2a_", "enable_v8_lp_2a_", "lp_2a_", "shadow_promoted_lp_track")):
                        del _ov_rb[_ok]
            _ov_sd = dict(_ov_clean.get("set_deltas") or {})
            for _dk in list(_ov_sd.keys()):
                if str(_dk).startswith(("riskless_boxes.v8_lp_2a_", "riskless_boxes.enable_v8_lp_2a_", "riskless_boxes.lp_2a_", "riskless_boxes.shadow_promoted_lp_track")):
                    del _ov_sd[_dk]
            _ov_sd["riskless_boxes.enable_v8_lp_2a_cover_floor_complete_set"] = False
            _ov_sd["riskless_boxes.v8_lp_2a_allow_managed_loss_quoter"] = False
            _ov_clean["set_deltas"] = _ov_sd
            _rm_ov = [x for x in (_ov_clean.get("remove_paused_riskless_sleeves") or []) if str(x).strip().upper() != "LP_2A_COVER_FLOOR_COMPLETE_SET"]
            _add_ov = list(_ov_clean.get("add_paused_riskless_sleeves") or [])
            if "LP_2A_COVER_FLOOR_COMPLETE_SET" not in {str(x).strip().upper() for x in _add_ov}:
                _add_ov.append("LP_2A_COVER_FLOOR_COMPLETE_SET")
            _ov_clean["remove_paused_riskless_sleeves"] = _rm_ov
            _ov_clean["add_paused_riskless_sleeves"] = _add_ov
            if _ov_clean != _ov_cur:
                _atomic_write_json(overlay_path, _ov_clean)
                _log_event({"ts": round(now_f, 2), "utc": now_iso, "domain": "domain_a", "action": "STRIPPED_STALE_DOMAIN_A_OVERLAY"})
    _is_prod_cfg_cycle = not write_base_cfg
    _protect_lp2a_cycle = bool(_freeze_domain_a and (not _v14_shield_active_grad))
    _protect_domb_cycle = bool(RETIRED_DOMAIN_B_PREFIXES)
    if apply and overlay_path.exists():
        _ov_q_cur = _load_json(overlay_path)
        if isinstance(_ov_q_cur, dict):
            _ov_q_clean, _stripped_q = _sanitize_quarantined_overlay_dict(
                _ov_q_cur,
                base_rb_cfg=_rb_cfg_ag,
                protect_lp2a=_protect_lp2a_cycle,
                protect_domain_b=_protect_domb_cycle,
                is_prod_config=_is_prod_cfg_cycle,
            )
            if _ov_q_clean != _ov_q_cur:
                _ov_q_clean["updated_at_utc"] = datetime.fromtimestamp(now_f, tz=timezone.utc).isoformat()
                _atomic_write_json(overlay_path, _ov_q_clean)
                _log_event({
                    "ts": round(now_f, 2),
                    "utc": now_iso,
                    "domain": "quarantine_guard",
                    "action": "STRIPPED_STALE_QUARANTINED_OVERLAY",
                    "stripped": _stripped_q,
                })
    _domb_rb_max_loss = DOMAIN_B_ROLLBACK_MAX_LOSS_USD
    _domb_rb_net_dd = DOMAIN_B_ROLLBACK_NET_DD_USD
    _domb_canary_max_loss = 1.25
    _doma_rb_max_loss = DOMAIN_A_ROLLBACK_MAX_SINGLE_LOSS_USD
    _doma_rb_net_dd = DOMAIN_A_ROLLBACK_NET_SCRATCH_USD
    _b4_rb_net_dd = B4_ROLLBACK_NET_DD_USD
    if _nav_rb > 260.0:
        try:
            from src.polymarket_research.execution_control_plane import compute_nav_proportional_scaling_envelope as _cnse_ag

            _env_ag = _cnse_ag(_nav_rb, _rb_cfg_ag)
            _doma_rb_max_loss = max(DOMAIN_A_ROLLBACK_MAX_SINGLE_LOSS_USD, _sf(_env_ag.get("lp2a_severe_scratch_strike_usd"), DOMAIN_A_ROLLBACK_MAX_SINGLE_LOSS_USD))
            _doma_rb_net_dd = min(DOMAIN_A_ROLLBACK_NET_SCRATCH_USD, -round(0.60 * _sf(_env_ag.get("faml_daily_net_loss_usd"), 7.50), 2))
            _domb_dn = _sf(_env_ag.get("domain_b_daily_net_loss_usd"), 4.00)
            _domb_rb_max_loss = max(DOMAIN_B_ROLLBACK_MAX_LOSS_USD, round(0.375 * _domb_dn, 2))
            _domb_rb_net_dd = min(DOMAIN_B_ROLLBACK_NET_DD_USD, -round(0.75 * _domb_dn, 2))
            _domb_canary_max_loss = max(1.25, round(0.3125 * _domb_dn, 2))
            _b4_rb_net_dd = min(B4_ROLLBACK_NET_DD_USD, -round(1.05 * _sf(_env_ag.get("r1_daily_net_loss_usd"), 7.50), 2))
        except Exception:
            pass

    # 1. Domain B live rollback & $20 -> $40 24h canary scaling
    db_rec = domains.get("domain_b")
    if isinstance(db_rec, dict) and db_rec.get("status") in {"GRADUATED_CANARY", "GRADUATED"}:
        try:
            g_ts = _sf(db_rec.get("graduated_at_ts"), now_f)
            st_b = _post_grad_live_stats(
                live_st, sleeve_match="DOMAIN_B_REBATE_MAKER", since_ts=g_ts,
                archive_path=archive_path, use_entry_ts=True, prefer_cash_pnl=True,
            )
            rb_rsn = ""
            if st_b["max_loss"] > _domb_rb_max_loss + 1e-9:
                rb_rsn = f"MAX_SINGLE_LOSS_{st_b['max_loss']:.2f}>{_domb_rb_max_loss:.2f}"
            elif st_b["net_pnl"] <= _domb_rb_net_dd - 1e-9:
                rb_rsn = f"NET_DRAWDOWN_{st_b['net_pnl']:.2f}<={_domb_rb_net_dd:.2f}"
            elif st_b["closed"] >= DOMAIN_B_ROLLBACK_MIN_TRADES_PF and st_b["pf"] < 1.00:
                rb_rsn = f"REALIZED_PF_{st_b['pf']:.2f}<1.00_OVER_{st_b['closed']}_TRADES"
            if rb_rsn:
                rev_deltas = dict(db_rec.get("previous_config_values") or {})
                clear_none_b = [k for k, v in rev_deltas.items() if v is None]
                rev_deltas["riskless_boxes.enable_domain_b_rebate_maker_live"] = False
                rev_clean = {k: v for k, v in rev_deltas.items() if v is not None}
                try:
                    _, applied_rb, bak_rb = _apply_validated_config_mutation(
                        strategy_config_path, set_deltas=rev_clean, backup_dir=backup_dir, dry_run=(not apply),
                        now_ts=now_f, approvals_dir=eff_approvals_dir, enforce_permission_gate=False,
                        overlay_path=overlay_path, write_base_config=write_base_cfg, domain_tag="domain_b_rb",
                        clear_overlay_keys=clear_none_b,
                    )
                except Exception as _rb_err_b:
                    if apply:
                        _emergency_kill_overlay(
                            overlay_path,
                            set_deltas={"riskless_boxes.enable_domain_b_rebate_maker_live": False},
                            clear_overlay_keys=clear_none_b,
                            now_ts=now_f,
                        )
                        db_rec["status"] = "ROLLED_BACK"
                        db_rec["rollback_reason"] = f"{rb_rsn}|EMERGENCY_KILL:{_rb_err_b}"
                        db_rec["rollback_at_utc"] = now_iso
                        db_rec["rollback_live_stats"] = st_b
                    raise
                if apply:
                    db_rec["status"] = "ROLLED_BACK"
                    db_rec["rollback_reason"] = rb_rsn
                    db_rec["rollback_at_utc"] = now_iso
                    db_rec["rollback_live_stats"] = st_b
                _log_event({"ts": round(now_f, 2), "utc": now_iso, "domain": "domain_b", "action": "ROLLED_BACK" if apply else "WOULD_ROLLBACK", "reason": rb_rsn, "live_stats": st_b, "backup": bak_rb, "applied": applied_rb})
            elif (
                not promotions_blocked
                and db_rec.get("status") == "GRADUATED_CANARY"
                and (now_f - g_ts) >= DOMAIN_B_CANARY_SCALE_HOURS * 3600.0
                and st_b["closed"] >= DOMAIN_B_CANARY_SCALE_MIN_TRADES
                and st_b["net_pnl"] >= 0.0
                and st_b["max_loss"] <= _domb_canary_max_loss
            ):
                scale_d = dict(db_rec.get("scaled_config_deltas_after_24h_canary") or {
                    "riskless_boxes.domain_b_rebate_maker_cap_usd": 40.0,
                    "riskless_boxes.domain_b_rebate_maker_max_slots": 3,
                })
                _, applied_sc, bak_sc = _apply_validated_config_mutation(
                    strategy_config_path, set_deltas=scale_d, backup_dir=backup_dir, dry_run=(not apply),
                    now_ts=now_f, approvals_dir=eff_approvals_dir,
                    overlay_path=overlay_path, write_base_config=write_base_cfg, domain_tag="domain_b_scale",
                )
                if apply:
                    db_rec["status"] = "GRADUATED"
                    db_rec["canary_scaled_at_utc"] = now_iso
                    db_rec["canary_scale_live_stats"] = st_b
                _log_event({"ts": round(now_f, 2), "utc": now_iso, "domain": "domain_b", "action": "CANARY_SCALED_TO_40_USD" if apply else "WOULD_SCALE_CANARY", "live_stats": st_b, "backup": bak_sc, "applied": applied_sc})
        except Exception as _exc_db_a:
            _log_event({"ts": round(now_f, 2), "utc": now_iso, "domain": "domain_b", "action": "ERROR_PHASE_A", "error": str(_exc_db_a)})

    # 2. Domain A live rollback watchdog (always keeps Wave 0 `domain_a_jump_filter = True`!)
    da_rec = domains.get("domain_a")
    if isinstance(da_rec, dict) and da_rec.get("status") == "GRADUATED":
        try:
            g_ts = _sf(da_rec.get("graduated_at_ts"), now_f)
            is_v14_shield_rec = str(da_rec.get("winner_track") or "") == DOMAIN_A_V14_SHIELD_TRACK
            eff_da_max_l = DOMAIN_A_V14_ROLLBACK_MAX_SINGLE_LOSS_USD if is_v14_shield_rec else _doma_rb_max_loss
            eff_da_net_dd = DOMAIN_A_V14_ROLLBACK_NET_SCRATCH_USD if is_v14_shield_rec else _doma_rb_net_dd
            eff_da_min_l = DOMAIN_A_V14_ROLLBACK_MIN_LOSSES if is_v14_shield_rec else DOMAIN_A_ROLLBACK_MIN_LOSSES
            st_a = _post_grad_live_stats(
                live_st, sleeve_match="LP_2A_COVER_FLOOR_COMPLETE_SET", since_ts=g_ts,
                archive_path=archive_path, use_entry_ts=True, lp_rewards_ledger=lp_ledger,
            )
            rb_rsn = ""
            if st_a["max_loss"] > eff_da_max_l + 1e-9:
                rb_rsn = f"LP2A_SINGLE_LOSS_{st_a['max_loss']:.2f}>{eff_da_max_l:.2f}"
            elif st_a["losses"] >= eff_da_min_l and st_a["net_pnl"] <= eff_da_net_dd - 1e-9:
                rb_rsn = f"LP2A_SCRATCH_DD_{st_a['net_pnl']:.2f}_OVER_{st_a['losses']}_LOSSES"
            if rb_rsn:
                _prev_a = dict(da_rec.get("previous_config_values") or {})
                clear_none_a = [k for k, v in _prev_a.items() if v is None]
                rev_a = {k: v for k, v in _prev_a.items() if v is not None}
                rev_a.pop("riskless_boxes.paused_riskless_sleeves", None)
                rev_a["riskless_boxes.v8_lp_2a_enable_domain_a_jump_filter"] = True  # Wave 0 stays permanently armed!
                if is_v14_shield_rec:
                    rev_a["riskless_boxes.enable_v8_lp_2a_cover_floor_complete_set"] = False
                    rev_a["riskless_boxes.v8_lp_2a_allow_managed_loss_quoter"] = False
                try:
                    _, applied_ra, bak_ra = _apply_validated_config_mutation(
                        strategy_config_path,
                        set_deltas=rev_a,
                        add_paused_sleeves=(["LP_2A_COVER_FLOOR_COMPLETE_SET"] if is_v14_shield_rec else ()),
                        backup_dir=backup_dir,
                        dry_run=(not apply),
                        now_ts=now_f,
                        approvals_dir=eff_approvals_dir,
                        enforce_permission_gate=False,
                        overlay_path=overlay_path,
                        write_base_config=write_base_cfg,
                        domain_tag="domain_a_rb",
                        overlay_extra=({"domain_a_frozen": True, "domain_a_approved_winner_track": ""} if is_v14_shield_rec else None),
                        clear_overlay_keys=clear_none_a,
                    )
                except Exception as _rb_err_a:
                    if apply:
                        _emergency_kill_overlay(
                            overlay_path,
                            set_deltas={
                                "riskless_boxes.enable_v8_lp_2a_cover_floor_complete_set": False,
                                "riskless_boxes.v8_lp_2a_allow_managed_loss_quoter": False,
                            },
                            add_paused_sleeves=["LP_2A_COVER_FLOOR_COMPLETE_SET"],
                            clear_overlay_keys=clear_none_a,
                            now_ts=now_f,
                        )
                        da_rec["status"] = "ROLLED_BACK"
                        da_rec["rollback_reason"] = f"{rb_rsn}|EMERGENCY_KILL:{_rb_err_a}"
                        da_rec["rollback_at_utc"] = now_iso
                        da_rec["rollback_live_stats"] = st_a
                    raise
                if apply:
                    da_rec["status"] = "ROLLED_BACK"
                    da_rec["rollback_reason"] = rb_rsn
                    da_rec["rollback_at_utc"] = now_iso
                    da_rec["rollback_live_stats"] = st_a
                _log_event({"ts": round(now_f, 2), "utc": now_iso, "domain": "domain_a", "action": "ROLLED_BACK" if apply else "WOULD_ROLLBACK", "reason": rb_rsn, "live_stats": st_a, "backup": bak_ra, "applied": applied_ra})
        except Exception as _exc_da_a:
            _log_event({"ts": round(now_f, 2), "utc": now_iso, "domain": "domain_a", "action": "ERROR_PHASE_A", "error": str(_exc_da_a)})

    # 3. B4 live rollback watchdog
    b4_rec = domains.get("b4_wick_lock")
    if isinstance(b4_rec, dict) and b4_rec.get("status") == "GRADUATED":
        try:
            g_ts = _sf(b4_rec.get("graduated_at_ts"), now_f)
            st_b4 = _post_grad_live_stats(
                live_st, sleeve_match="B4_TOUCHED_BARRIER_WICK_LOCK", since_ts=g_ts,
                archive_path=archive_path, use_entry_ts=True,
            )
            rb_rsn = ""
            if st_b4["losses"] >= B4_ROLLBACK_MAX_LOSSES:
                rb_rsn = f"B4_LOSSES_{st_b4['losses']}>={B4_ROLLBACK_MAX_LOSSES}"
            elif st_b4["net_pnl"] <= _b4_rb_net_dd - 1e-9:
                rb_rsn = f"B4_NET_DD_{st_b4['net_pnl']:.2f}<={_b4_rb_net_dd:.2f}"
            if rb_rsn:
                try:
                    _, applied_r4, bak_r4 = _apply_validated_config_mutation(
                        strategy_config_path, set_deltas={}, add_paused_sleeves=["B4_TOUCHED_BARRIER_WICK_LOCK"],
                        backup_dir=backup_dir, dry_run=(not apply), now_ts=now_f, approvals_dir=eff_approvals_dir,
                        enforce_permission_gate=False, overlay_path=overlay_path, write_base_config=write_base_cfg,
                        domain_tag="b4_rb",
                    )
                except Exception as _rb_err_4:
                    if apply:
                        _emergency_kill_overlay(
                            overlay_path,
                            set_deltas={},
                            add_paused_sleeves=["B4_TOUCHED_BARRIER_WICK_LOCK"],
                            now_ts=now_f,
                        )
                        b4_rec["status"] = "ROLLED_BACK"
                        b4_rec["rollback_reason"] = f"{rb_rsn}|EMERGENCY_KILL:{_rb_err_4}"
                        b4_rec["rollback_at_utc"] = now_iso
                        b4_rec["rollback_live_stats"] = st_b4
                    raise
                if apply:
                    b4_rec["status"] = "ROLLED_BACK"
                    b4_rec["rollback_reason"] = rb_rsn
                    b4_rec["rollback_at_utc"] = now_iso
                    b4_rec["rollback_live_stats"] = st_b4
                _log_event({"ts": round(now_f, 2), "utc": now_iso, "domain": "b4_wick_lock", "action": "ROLLED_BACK" if apply else "WOULD_ROLLBACK", "reason": rb_rsn, "live_stats": st_b4, "backup": bak_r4, "applied": applied_r4})
        except Exception as _exc_b4_a:
            _log_event({"ts": round(now_f, 2), "utc": now_iso, "domain": "b4_wick_lock", "action": "ERROR_PHASE_A", "error": str(_exc_b4_a)})

    # Helper to read currently active Barbell/Directional overlay lists cleanly
    def _read_active_rb_cfg() -> Dict[str, Any]:
        from src.polymarket_research.holistic_strategy_governance import _apply_auto_grad_overlay_dict

        _base_d = _load_json(strategy_config_path) or {}
        _ov_d = _load_json(overlay_path) if overlay_path.exists() else None
        _merged = (
            _apply_auto_grad_overlay_dict(_base_d, _ov_d, approvals_dir=eff_approvals_dir)
            if isinstance(_ov_d, dict)
            else _base_d
        )
        return dict(_merged.get("riskless_boxes") or {})

    _tourn_nav_scale = max(1.0, _nav_rb / 260.0) if _nav_rb > 260.0 else 1.0
    _tourn_rb_dd = round(TOURNAMENT_ROLLBACK_NET_DD_USD * _tourn_nav_scale, 2)
    _tourn_rb_max_l = round(max(12.0, max(_nav_rb, 210.0) * TOURNAMENT_ROLLBACK_MAX_SINGLE_LOSS_NAV_PCT), 2)

    # 4. PCL-041: Wave B Barbell & Directional Alpha per-track Live Rollback & 7d Canary Scaling Watchdog
    for _dom_key, _enable_k, _list_k, _ov_map_k in (
        (
            "barbell_tracks",
            "riskless_boxes.enable_barbell_graduated_live",
            "riskless_boxes.barbell_graduated_tracks",
            "riskless_boxes.barbell_track_nav_pct_overrides",
        ),
        (
            "directional_sleeves",
            "riskless_boxes.enable_directional_graduated_live",
            "riskless_boxes.directional_graduated_sleeves",
            "riskless_boxes.directional_sleeve_nav_pct_overrides",
        ),
    ):
        _tmap = domains.get(_dom_key)
        if not isinstance(_tmap, dict):
            continue
        for _tid, _trec in list(_tmap.items()):
            if not isinstance(_trec, dict) or _trec.get("status") not in {"GRADUATED_CANARY", "GRADUATED"}:
                continue
            try:
                _live_slv = str(_trec.get("live_sleeve") or "").strip()
                if not _live_slv:
                    continue
                _g_ts = _sf(_trec.get("graduated_at_ts"), now_f)
                _st_t = _post_grad_live_stats(
                    live_st, sleeve_match=_live_slv, since_ts=_g_ts,
                    archive_path=archive_path, use_entry_ts=True,
                )
                _rb_r = ""
                _tid_u_rb = str(_tid).strip().upper()
                if _dom_key == "barbell_tracks" and _tid_u_rb in _blocked_barbell_tracks_set(_rb_cfg_ag, is_prod_config=_is_prod_cfg_cycle):
                    _rb_r = "DEFERRED_QUARANTINED_POLICY_BLOCK"
                elif _dom_key == "directional_sleeves" and (
                    _tid_u_rb in _blocked_barbell_tracks_set(_rb_cfg_ag, is_prod_config=_is_prod_cfg_cycle)
                    or _is_quarantined_paused_sleeve(_tid_u_rb, include_lp2a=_protect_lp2a_cycle, include_domain_b=_protect_domb_cycle)
                ):
                    _rb_r = "QUARANTINED_DIRECTIONAL_POLICY_BLOCK"
                elif _st_t["max_loss"] > _tourn_rb_max_l + 1e-9:
                    _rb_r = f"MAX_SINGLE_LOSS_{_st_t['max_loss']:.2f}>{_tourn_rb_max_l:.2f}"
                elif _st_t["net_pnl"] <= _tourn_rb_dd - 1e-9:
                    _rb_r = f"NET_DRAWDOWN_{_st_t['net_pnl']:.2f}<={_tourn_rb_dd:.2f}"
                elif _st_t["closed"] >= TOURNAMENT_ROLLBACK_MIN_TRADES_PF and _st_t["pf"] < TOURNAMENT_ROLLBACK_MIN_PF:
                    _rb_r = f"REALIZED_PF_{_st_t['pf']:.2f}<{TOURNAMENT_ROLLBACK_MIN_PF:.2f}_OVER_{_st_t['closed']}"
                if _rb_r:
                    _cur_rb = _read_active_rb_cfg()
                    _sub_list_k = _list_k.split(".", 1)[1]
                    _sub_ov_k = _ov_map_k.split(".", 1)[1]
                    _new_tracks = [str(x) for x in (_cur_rb.get(_sub_list_k) or []) if str(x) != str(_tid)]
                    _new_ov = dict(_cur_rb.get(_sub_ov_k) or {})
                    _new_ov.pop(str(_tid), None)
                    _mut: Dict[str, Any] = {
                        _list_k: _new_tracks,
                        _enable_k: bool(len(_new_tracks) > 0),
                        _ov_map_k: _new_ov,
                    }
                    if _dom_key == "barbell_tracks":
                        _cur_w1_rb = [
                            str(x) for x in (_cur_rb.get("graduated_wave1_allowed_barbell_tracks") or []) if str(x).strip()
                        ]
                        if _cur_w1_rb:
                            _tid_rb_u = str(_tid).strip().upper()
                            _new_w1_rb = [x for x in _cur_w1_rb if x.strip().upper() != _tid_rb_u]
                            if _new_w1_rb and len(_new_w1_rb) != len(_cur_w1_rb):
                                _mut["riskless_boxes.graduated_wave1_allowed_barbell_tracks"] = _new_w1_rb
                    _, _app_rb, _bak_rb = _apply_validated_config_mutation(
                        strategy_config_path, set_deltas=_mut, backup_dir=backup_dir, dry_run=(not apply),
                        now_ts=now_f, approvals_dir=eff_approvals_dir, enforce_permission_gate=False,
                        overlay_path=overlay_path, write_base_config=write_base_cfg, domain_tag=f"{_dom_key}_rb",
                    )
                    if apply:
                        _trec["status"] = "ROLLED_BACK"
                        _trec["rollback_reason"] = _rb_r
                        _trec["rollback_at_utc"] = now_iso
                        _trec["rollback_live_stats"] = _st_t
                    _log_event({"ts": round(now_f, 2), "utc": now_iso, "domain": _dom_key, "track": _tid, "action": "ROLLED_BACK" if apply else "WOULD_ROLLBACK", "reason": _rb_r, "live_stats": _st_t, "backup": _bak_rb, "applied": _app_rb})
                elif (
                    not promotions_blocked
                    and _trec.get("status") == "GRADUATED_CANARY"
                    and (now_f - _g_ts) >= TOURNAMENT_CANARY_SCALE_HOURS * 3600.0
                    and _st_t["closed"] >= TOURNAMENT_CANARY_SCALE_MIN_TRADES
                    and _st_t["net_pnl"] > 0.0
                    and _st_t["pf"] >= TOURNAMENT_CANARY_SCALE_MIN_PF
                ):
                    _cur_rb = _read_active_rb_cfg()
                    _sub_ov_k = _ov_map_k.split(".", 1)[1]
                    _new_ov = dict(_cur_rb.get(_sub_ov_k) or {})
                    _target_5pct = float(_trec.get("scaled_nav_pct") or 0.050)
                    _new_ov[str(_tid)] = _target_5pct
                    _, _app_sc, _bak_sc = _apply_validated_config_mutation(
                        strategy_config_path, set_deltas={_ov_map_k: _new_ov}, backup_dir=backup_dir,
                        dry_run=(not apply), now_ts=now_f, approvals_dir=eff_approvals_dir,
                        overlay_path=overlay_path, write_base_config=write_base_cfg, domain_tag=f"{_dom_key}_scale",
                    )
                    if apply:
                        _trec["status"] = "GRADUATED"
                        _trec["current_nav_pct"] = _target_5pct
                        _trec["scaled_to_5pct_at_ts"] = now_f
                        _trec["canary_scaled_at_utc"] = now_iso
                        _trec["canary_scale_live_stats"] = _st_t
                    _log_event({"ts": round(now_f, 2), "utc": now_iso, "domain": _dom_key, "track": _tid, "action": "CANARY_SCALED_5PCT" if apply else "WOULD_SCALE_CANARY", "live_stats": _st_t, "backup": _bak_sc, "applied": _app_sc})
                elif (
                    not promotions_blocked
                    and _trec.get("status") == "GRADUATED"
                ):
                    _cur_rb = _read_active_rb_cfg()
                    _sub_ov_k = _ov_map_k.split(".", 1)[1]
                    _cur_ov_map = dict(_cur_rb.get(_sub_ov_k) or {})
                    _cur_pct = _sf(_trec.get("current_nav_pct"), _sf(_cur_ov_map.get(str(_tid)), 0.050))
                    _max_stage2_pct = 0.070 if _dom_key == "barbell_tracks" else 0.060
                    if _cur_pct < _max_stage2_pct - 1e-6:
                        _s5_ts = _sf(_trec.get("scaled_to_5pct_at_ts"), _g_ts + TOURNAMENT_CANARY_SCALE_HOURS * 3600.0)
                        _st_5 = _post_grad_live_stats(
                            live_st, sleeve_match=_live_slv, since_ts=_s5_ts,
                            archive_path=archive_path, use_entry_ts=True,
                        )
                        if (
                            (now_f - _s5_ts) >= TOURNAMENT_CANARY_SCALE_HOURS * 3600.0
                            and _st_5["closed"] >= TOURNAMENT_CANARY_SCALE_MIN_TRADES
                            and _st_5["net_pnl"] > 0.0
                            and _st_5["pf"] >= TOURNAMENT_CANARY_SCALE_MIN_PF
                        ):
                            _cur_ov_map[str(_tid)] = _max_stage2_pct
                            _, _app_sc2, _bak_sc2 = _apply_validated_config_mutation(
                                strategy_config_path, set_deltas={_ov_map_k: _cur_ov_map}, backup_dir=backup_dir,
                                dry_run=(not apply), now_ts=now_f, approvals_dir=eff_approvals_dir,
                                overlay_path=overlay_path, write_base_config=write_base_cfg, domain_tag=f"{_dom_key}_scale7",
                            )
                            if apply:
                                _trec["current_nav_pct"] = _max_stage2_pct
                                _trec["scaled_to_7pct_at_ts"] = now_f
                                _trec["scaled_7pct_at_utc"] = now_iso
                                _trec["scaled_7pct_live_stats"] = _st_5
                            _log_event({"ts": round(now_f, 2), "utc": now_iso, "domain": _dom_key, "track": _tid, "action": "CANARY_SCALED_7PCT" if apply else "WOULD_SCALE_7PCT", "live_stats": _st_5, "backup": _bak_sc2, "applied": _app_sc2})
            except Exception as _exc_ta:
                _log_event({"ts": round(now_f, 2), "utc": now_iso, "domain": _dom_key, "track": _tid, "action": "ERROR_PHASE_A", "error": str(_exc_ta)})

    # ------------------------------------------------------------------
    # PHASE B: Auto-Promote Any Domain That Officially Passed Its Gate
    #          (Strictly blocked if live risk_halt or ACCOUNTING_SAFEGUARD_ACTIVE!)
    # ------------------------------------------------------------------
    da = report["domain_a"]
    db = report["domain_b"]
    b4 = report.get("b4_wick_lock") or {}

    if (not safety_halt_reasons) and _freeze_domain_a and not _v14_shield_active_grad:
        cur_da_st_pre = (domains.get("domain_a") or {}).get("status", "COLLECTING")
        da_winner_pre = str(da.get("winner") or "")
        _v14_shield_eligible_pre = bool(
            (not promotions_blocked)
            and _allow_v14_shield
            and da["status"] == "READY_FOR_LIVE_GRADUATION"
            and da_winner_pre == DOMAIN_A_V14_SHIELD_TRACK
            and da.get("promotion_manifest")
        )
        if not _v14_shield_eligible_pre:
            if da["status"] == "READY_FOR_LIVE_GRADUATION" or cur_da_st_pre not in {"ROLLED_BACK", "FROZEN_BY_POLICY"}:
                if apply and cur_da_st_pre != "ROLLED_BACK":
                    domains["domain_a"] = {
                        "status": "FROZEN_BY_POLICY",
                        "checked_at_utc": now_iso,
                        "winner_track": da.get("winner"),
                        "reason": "F1_DOMAIN_A_FROZEN_BY_POLICY",
                    }
                _log_event({"ts": round(now_f, 2), "utc": now_iso, "domain": "domain_a", "action": "SKIPPED_DOMAIN_A_FROZEN", "winner_track": da.get("winner")})

    if not promotions_blocked:
        # 1. Domain A (`LP_2A`) — legacy tracks remain frozen by F1; ONLY `27_A7_ZERO_BLEED_SHIELD`
        #    may promote when it clears 48h AND PermissionGate verifies human approval!
        cur_da_st = (domains.get("domain_a") or {}).get("status", "COLLECTING")
        da_winner = str(da.get("winner") or "")
        _v14_shield_eligible = bool(
            _allow_v14_shield
            and da["status"] == "READY_FOR_LIVE_GRADUATION"
            and da_winner == DOMAIN_A_V14_SHIELD_TRACK
            and da.get("promotion_manifest")
        )
        if _freeze_domain_a and not _v14_shield_eligible and not _v14_shield_active_grad:
            pass
        elif da["status"] == "READY_FOR_LIVE_GRADUATION" and da.get("promotion_manifest") and cur_da_st not in {"GRADUATED", "ROLLED_BACK"}:
            pm = da["promotion_manifest"]
            try:
                _da_ov_extra = (
                    {"domain_a_frozen": False, "domain_a_approved_winner_track": DOMAIN_A_V14_SHIELD_TRACK}
                    if da_winner == DOMAIN_A_V14_SHIELD_TRACK
                    else None
                )
                prev_v, app_v, bak_p = _apply_validated_config_mutation(
                    strategy_config_path,
                    set_deltas=pm["config_deltas"],
                    remove_paused_sleeves=pm.get("remove_paused_riskless_sleeves") or (),
                    backup_dir=backup_dir,
                    dry_run=(not apply),
                    now_ts=now_f,
                    approvals_dir=eff_approvals_dir,
                    enforce_permission_gate=True,
                    overlay_path=overlay_path,
                    write_base_config=write_base_cfg,
                    domain_tag="domain_a_grad",
                    overlay_extra=_da_ov_extra,
                )
                if apply:
                    domains["domain_a"] = {
                        "status": "GRADUATED",
                        "winner_track": pm["winner_track"],
                        "graduated_at_ts": now_f,
                        "graduated_at_utc": now_iso,
                        "previous_config_values": prev_v,
                        "applied_config_deltas": app_v,
                        "backup_path": bak_p,
                    }
                _log_event({"ts": round(now_f, 2), "utc": now_iso, "domain": "domain_a", "action": "GRADUATED" if apply else "WOULD_GRADUATE", "winner_track": pm["winner_track"], "backup": bak_p, "applied": app_v})
            except PermissionError as pg_da_exc:
                if apply:
                    domains["domain_a"] = {
                        "status": "READY_AWAITING_EXPLICIT_APPROVAL",
                        "winner_track": pm["winner_track"],
                        "checked_at_utc": now_iso,
                        "permission_gate_reason": str(pg_da_exc),
                    }
                _log_event({"ts": round(now_f, 2), "utc": now_iso, "domain": "domain_a", "action": "BLOCKED_BY_PERMISSION_GATE", "winner_track": pm["winner_track"], "reason": str(pg_da_exc)})
            except Exception as _exc_da_b:
                _log_event({"ts": round(now_f, 2), "utc": now_iso, "domain": "domain_a", "action": "ERROR_PHASE_B", "error": str(_exc_da_b)})

        # 2. Domain B (`24_B3` / `18_B1` / `19_B2`) -> permanently retired (never inject Domain B deltas!)
        cur_db_st = (domains.get("domain_b") or {}).get("status", "COLLECTING")
        _db_winner = str(db.get("winner") or "")
        if db["status"] in {"DEAD_RETIRE_PERMANENT", "RETIRED_PERMANENTLY"} or _db_winner.startswith(RETIRED_DOMAIN_B_PREFIXES):
            if cur_db_st not in {"GRADUATED_CANARY", "GRADUATED", "ROLLED_BACK", "DEAD_RETIRE_PERMANENT", "RETIRED_PERMANENTLY"}:
                try:
                    _, app_ret, bak_ret = _apply_validated_config_mutation(
                        strategy_config_path,
                        set_deltas={"riskless_boxes.enable_domain_b_rebate_maker_live": False},
                        backup_dir=backup_dir,
                        dry_run=(not apply),
                        now_ts=now_f,
                        approvals_dir=eff_approvals_dir,
                        enforce_permission_gate=False,
                        overlay_path=overlay_path,
                        write_base_config=write_base_cfg,
                        domain_tag="domain_b_retire",
                    )
                    if apply:
                        domains["domain_b"] = {
                            "status": "RETIRED_PERMANENTLY",
                            "retired_at_ts": now_f,
                            "retired_at_utc": now_iso,
                            "applied_config_deltas": app_ret,
                            "backup_path": bak_ret,
                        }
                    _log_event({"ts": round(now_f, 2), "utc": now_iso, "domain": "domain_b", "action": "DOMAIN_B_RETIRED_PERMANENT" if apply else "WOULD_RETIRE_DOMAIN_B", "backup": bak_ret, "applied": app_ret})
                except Exception as _exc_db_ret:
                    _log_event({"ts": round(now_f, 2), "utc": now_iso, "domain": "domain_b", "action": "ERROR_PHASE_B", "error": str(_exc_db_ret)})
        elif db["status"] == "READY_FOR_CANARY_GRADUATION" and db.get("promotion_manifest") and cur_db_st not in {"GRADUATED_CANARY", "GRADUATED", "ROLLED_BACK", "DEAD_RETIRE_PERMANENT", "RETIRED_PERMANENTLY"}:
            pm = db["promotion_manifest"]
            try:
                prev_v, app_v, bak_p = _apply_validated_config_mutation(
                    strategy_config_path, set_deltas=pm["config_deltas"], backup_dir=backup_dir, dry_run=(not apply),
                    now_ts=now_f, approvals_dir=eff_approvals_dir, overlay_path=overlay_path,
                    write_base_config=write_base_cfg, domain_tag="domain_b_grad",
                )
                if apply:
                    domains["domain_b"] = {
                        "status": "GRADUATED_CANARY",
                        "winner_track": pm["winner_track"],
                        "graduated_at_ts": now_f,
                        "graduated_at_utc": now_iso,
                        "previous_config_values": prev_v,
                        "applied_config_deltas": app_v,
                        "scaled_config_deltas_after_24h_canary": pm.get("scaled_config_deltas_after_24h_canary") or {},
                        "backup_path": bak_p,
                    }
                _log_event({"ts": round(now_f, 2), "utc": now_iso, "domain": "domain_b", "action": "GRADUATED_CANARY_20_USD" if apply else "WOULD_GRADUATE_CANARY", "winner_track": pm["winner_track"], "backup": bak_p, "applied": app_v})
            except Exception as _exc_db_b:
                _log_event({"ts": round(now_f, 2), "utc": now_iso, "domain": "domain_b", "action": "ERROR_PHASE_B", "error": str(_exc_db_b)})

        # 3. Shadow `B4_TOUCHED_BARRIER_WICK_LOCK` (Zero-Trust PermissionGate enforced on paused_riskless_sleeves!)
        cur_b4_st = (domains.get("b4_wick_lock") or {}).get("status", "COLLECTING")
        if b4.get("status") == "READY_FOR_LIVE_GRADUATION" and b4.get("promotion_manifest") and cur_b4_st not in {"GRADUATED", "ROLLED_BACK"}:
            pm = b4["promotion_manifest"]
            try:
                prev_v, app_v, bak_p = _apply_validated_config_mutation(
                    strategy_config_path,
                    set_deltas=pm.get("config_deltas") or {},
                    remove_paused_sleeves=pm.get("remove_paused_riskless_sleeves") or [],
                    backup_dir=backup_dir,
                    dry_run=(not apply),
                    now_ts=now_f,
                    approvals_dir=eff_approvals_dir,
                    enforce_permission_gate=True,
                    overlay_path=overlay_path,
                    write_base_config=write_base_cfg,
                    domain_tag="b4_grad",
                )
                if apply:
                    domains["b4_wick_lock"] = {
                        "status": "GRADUATED",
                        "winner_track": "B4_TOUCHED_BARRIER_WICK_LOCK",
                        "graduated_at_ts": now_f,
                        "graduated_at_utc": now_iso,
                        "previous_config_values": prev_v,
                        "applied_config_deltas": app_v,
                        "backup_path": bak_p,
                    }
                _log_event({"ts": round(now_f, 2), "utc": now_iso, "domain": "b4_wick_lock", "action": "GRADUATED" if apply else "WOULD_GRADUATE", "winner_track": "B4_TOUCHED_BARRIER_WICK_LOCK", "backup": bak_p, "applied": app_v})
            except PermissionError as pg_exc:
                if apply:
                    domains["b4_wick_lock"] = {
                        "status": "READY_AWAITING_EXPLICIT_APPROVAL",
                        "winner_track": "B4_TOUCHED_BARRIER_WICK_LOCK",
                        "checked_at_utc": now_iso,
                        "permission_gate_reason": str(pg_exc),
                    }
                _log_event({"ts": round(now_f, 2), "utc": now_iso, "domain": "b4_wick_lock", "action": "BLOCKED_BY_PERMISSION_GATE", "reason": str(pg_exc)})
            except Exception as _exc_b4_b:
                _log_event({"ts": round(now_f, 2), "utc": now_iso, "domain": "b4_wick_lock", "action": "ERROR_PHASE_B", "error": str(_exc_b4_b)})

        # 4. PCL-041 / R4: Wave B Barbell Auto-Promotion to Stage-1 Canary (enforcing Wave 1 allowlist & Wave 2 deferral)
        if isinstance(barbell_eval, Mapping) and not bool(barbell_eval.get("stale", False)):
            bb_dom = domains.setdefault("barbell_tracks", {})
            _cur_rb_bb = _read_active_rb_cfg()
            _w1_allow_bb = {
                str(x).strip().upper()
                for x in (_cur_rb_bb.get("graduated_wave1_allowed_barbell_tracks") or ())
                if str(x).strip()
            }
            _w2_defer_bb = _blocked_barbell_tracks_set(_cur_rb_bb, is_prod_config=_is_prod_cfg_cycle)
            for tid in (barbell_eval.get("ready_tracks") or []):
                ev_t = (barbell_eval.get("tracks") or {}).get(tid) or {}
                pm_t = ev_t.get("promotion_manifest")
                cur_t_st = (bb_dom.get(tid) or {}).get("status", "COLLECTING")
                if not pm_t or cur_t_st in {"GRADUATED_CANARY", "GRADUATED", "ROLLED_BACK"}:
                    continue
                if tid.strip().upper() in _w2_defer_bb:
                    _log_event({"ts": round(now_f, 2), "utc": now_iso, "domain": "barbell_tracks", "track": tid, "action": "SKIPPED_WAVE2_DEFERRED"})
                    continue
                if tid != "S4A_DISPUTED_COMPLETE_SET_MERGE" and not str(tid).strip().upper().startswith("R0_"):
                    _min_clv_ag = max(0.0, float(_cur_rb_bb.get("barbell_min_clv_bps_for_graduation", 0.0) or 0.0))
                    _ev_clv_n = int(ev_t.get("clv_n") or 0)
                    _ev_clv_bps = ev_t.get("avg_clv_bps")
                    if _min_clv_ag > 0.0 and (
                        (_ev_clv_n > 0 and (_ev_clv_bps is None or float(_ev_clv_bps) < _min_clv_ag))
                        or (_is_prod_cfg_cycle and _ev_clv_n < 3)
                    ):
                        _log_event({"ts": round(now_f, 2), "utc": now_iso, "domain": "barbell_tracks", "track": tid, "action": "SKIPPED_NEGATIVE_OR_LOW_CLV", "clv_n": _ev_clv_n, "avg_clv_bps": _ev_clv_bps, "min_clv_bps": _min_clv_ag})
                        continue
                if tid != "S4A_DISPUTED_COMPLETE_SET_MERGE":
                    if _w1_allow_bb and tid.upper() not in _w1_allow_bb:
                        _log_event({"ts": round(now_f, 2), "utc": now_iso, "domain": "barbell_tracks", "track": tid, "action": "SKIPPED_OUTSIDE_WAVE1_ALLOWLIST"})
                        continue
                try:
                    cur_rb = _read_active_rb_cfg()
                    active_bb = list(dict.fromkeys([str(x) for x in (cur_rb.get("barbell_graduated_tracks") or [])] + [str(tid)]))
                    ov_pcts = dict(cur_rb.get("barbell_track_nav_pct_overrides") or {})
                    ov_pcts[str(tid)] = float(pm_t.get("canary_nav_pct", 0.030))
                    deltas_bb = {
                        "riskless_boxes.enable_barbell_graduated_live": True,
                        "riskless_boxes.barbell_graduated_tracks": active_bb,
                        "riskless_boxes.barbell_track_nav_pct_overrides": ov_pcts,
                    }
                    prev_v, app_v, bak_p = _apply_validated_config_mutation(
                        strategy_config_path, set_deltas=deltas_bb, backup_dir=backup_dir, dry_run=(not apply),
                        now_ts=now_f, approvals_dir=eff_approvals_dir, enforce_permission_gate=True,
                        overlay_path=overlay_path, write_base_config=write_base_cfg, domain_tag=f"barbell_{tid}",
                    )
                    if apply:
                        bb_dom[tid] = {
                            "status": "GRADUATED_CANARY",
                            "track_id": tid,
                            "live_sleeve": pm_t["live_sleeve"],
                            "canary_nav_pct": float(pm_t.get("canary_nav_pct", 0.030)),
                            "scaled_nav_pct": float(pm_t.get("scaled_nav_pct", 0.050)),
                            "graduated_at_ts": now_f,
                            "graduated_at_utc": now_iso,
                            "previous_config_values": prev_v,
                            "applied_config_deltas": app_v,
                            "backup_path": bak_p,
                        }
                    _log_event({"ts": round(now_f, 2), "utc": now_iso, "domain": "barbell_tracks", "track": tid, "action": "GRADUATED_CANARY" if apply else "WOULD_GRADUATE_CANARY", "live_sleeve": pm_t["live_sleeve"], "backup": bak_p, "applied": app_v})
                except Exception as _exc_bb_b:
                    _log_event({"ts": round(now_f, 2), "utc": now_iso, "domain": "barbell_tracks", "track": tid, "action": "ERROR_PHASE_B", "error": str(_exc_bb_b)})

        # 5. PCL-041 / R2: Directional Alpha Auto-Promotion to Stage-1 Canary (respecting unpromoted + quarantine guards)
        if isinstance(directional_eval, Mapping) and not bool(directional_eval.get("stale", False)):
            dir_dom = domains.setdefault("directional_sleeves", {})
            _cur_rb_dir = _read_active_rb_cfg()
            _unprom_dir = {
                str(x).strip().upper()
                for x in (_cur_rb_dir.get("graduated_unpromoted_directional_sleeves") or ())
                if str(x).strip()
            }
            _blocked_dir = (
                _unprom_dir
                | _blocked_barbell_tracks_set(_cur_rb_dir, is_prod_config=_is_prod_cfg_cycle)
                | {x.upper() for x in QUARANTINED_PAUSED_SLEEVES}
            )
            def _is_dir_quarantined(name: Any) -> bool:
                nu = str(name).strip().upper()
                if not nu:
                    return True
                if nu in _blocked_dir:
                    return True
                return _is_quarantined_paused_sleeve(
                    nu, include_lp2a=_protect_lp2a_cycle, include_domain_b=_protect_domb_cycle
                )

            for sid in (directional_eval.get("ready_sleeves") or []):
                ev_s = (directional_eval.get("sleeves") or {}).get(sid) or {}
                pm_s = ev_s.get("promotion_manifest")
                cur_s_st = (dir_dom.get(sid) or {}).get("status", "COLLECTING")
                if not pm_s or cur_s_st in {"GRADUATED_CANARY", "GRADUATED", "ROLLED_BACK"}:
                    continue
                if sid.strip().upper() in _unprom_dir:
                    _log_event({"ts": round(now_f, 2), "utc": now_iso, "domain": "directional_sleeves", "sleeve": sid, "action": "SKIPPED_UNPROMOTED_DIRECTIONAL_SLEEVE"})
                    continue
                if _is_dir_quarantined(sid):
                    _log_event({"ts": round(now_f, 2), "utc": now_iso, "domain": "directional_sleeves", "sleeve": sid, "action": "SKIPPED_QUARANTINED_DIRECTIONAL_SLEEVE"})
                    continue
                try:
                    cur_rb = _read_active_rb_cfg()
                    active_dir = [
                        str(x)
                        for x in dict.fromkeys([str(x) for x in (cur_rb.get("directional_graduated_sleeves") or [])] + [str(sid)])
                        if not _is_dir_quarantined(x)
                    ]
                    if not active_dir:
                        _log_event({"ts": round(now_f, 2), "utc": now_iso, "domain": "directional_sleeves", "sleeve": sid, "action": "SKIPPED_NO_NONQUARANTINED_DIRECTIONAL_SLEEVES"})
                        continue
                    ov_pcts = {
                        k: v for k, v in dict(cur_rb.get("directional_sleeve_nav_pct_overrides") or {}).items()
                        if not _is_dir_quarantined(k)
                    }
                    ov_pcts[str(sid)] = float(pm_s.get("canary_nav_pct", 0.030))
                    deltas_dir = {
                        "riskless_boxes.enable_directional_graduated_live": True,
                        "riskless_boxes.directional_graduated_sleeves": active_dir,
                        "riskless_boxes.directional_sleeve_nav_pct_overrides": ov_pcts,
                    }
                    prev_v, app_v, bak_p = _apply_validated_config_mutation(
                        strategy_config_path, set_deltas=deltas_dir, backup_dir=backup_dir, dry_run=(not apply),
                        now_ts=now_f, approvals_dir=eff_approvals_dir, enforce_permission_gate=True,
                        overlay_path=overlay_path, write_base_config=write_base_cfg, domain_tag=f"dir_{sid}",
                    )
                    if apply:
                        dir_dom[sid] = {
                            "status": "GRADUATED_CANARY",
                            "sleeve_id": sid,
                            "live_sleeve": pm_s["live_sleeve"],
                            "canary_nav_pct": float(pm_s.get("canary_nav_pct", 0.030)),
                            "scaled_nav_pct": float(pm_s.get("scaled_nav_pct", 0.050)),
                            "graduated_at_ts": now_f,
                            "graduated_at_utc": now_iso,
                            "previous_config_values": prev_v,
                            "applied_config_deltas": app_v,
                            "backup_path": bak_p,
                        }
                    _log_event({"ts": round(now_f, 2), "utc": now_iso, "domain": "directional_sleeves", "sleeve": sid, "action": "GRADUATED_CANARY" if apply else "WOULD_GRADUATE_CANARY", "live_sleeve": pm_s["live_sleeve"], "backup": bak_p, "applied": app_v})
                except Exception as _exc_dir_b:
                    _log_event({"ts": round(now_f, 2), "utc": now_iso, "domain": "directional_sleeves", "sleeve": sid, "action": "ERROR_PHASE_B", "error": str(_exc_dir_b)})

    if is_manual_graduation_only and not safety_halt_reasons:
        _selective_enabled_any = allow_r0_selective_canary or allow_barbell_selective_canary
        _paused_bb_shadow: set[str] = set()
        _cur_rb_sel = _read_active_rb_cfg()
        _w2_defer_sel = _blocked_barbell_tracks_set(_cur_rb_sel, is_prod_config=_is_prod_cfg_cycle)
        _bb_live_on_sel = bool(_cur_rb_sel.get("enable_barbell_graduated_live", False)) and not bool(
            _cur_rb_sel.get("single_leg_post_clinch_only_mode", False)
        )
        _w1_allow_sel = {
            str(x).strip().upper()
            for x in (_cur_rb_sel.get("graduated_wave1_allowed_barbell_tracks") or ())
            if str(x).strip()
        }
        _already_live_bb_tracks_u: set[str] = set()
        if _bb_live_on_sel:
            for _x_lv in (_cur_rb_sel.get("barbell_graduated_tracks") or ()):
                _xu = str(_x_lv).strip().upper()
                if not _xu or _xu in _w2_defer_sel:
                    continue
                if (not _xu.startswith("R0_")) and _w1_allow_sel and _xu not in _w1_allow_sel:
                    continue
                _already_live_bb_tracks_u.add(_xu)
        if _selective_enabled_any:
            try:
                from scripts.barbell_shadow_arena import PAUSED_LIVE_SHADOW_TRACKS as _PS_BB
                _paused_bb_shadow = {str(x).strip().upper() for x in _PS_BB}
            except Exception:
                _paused_bb_shadow = set()
            bb_dom_sel = domains.setdefault("barbell_tracks", {})
        for _ready_bb in list((barbell_eval or {}).get("ready_tracks") or []):
            _tid_s = str(_ready_bb)
            _tid_u = _tid_s.strip().upper()
            if _tid_u in _already_live_bb_tracks_u:
                _log_event({
                    "ts": round(now_f, 2),
                    "utc": now_iso,
                    "domain": "barbell_tracks",
                    "track": _tid_s,
                    "action": "ALREADY_LIVE_GRADUATED",
                })
                continue
            _is_r0_tid = _tid_u.startswith("R0_")
            _eligible_sel = bool(
                _selective_enabled_any
                and isinstance(barbell_eval, Mapping)
                and not bool(barbell_eval.get("stale", False))
                and _tid_u != "S4A_DISPUTED_COMPLETE_SET_MERGE"
                and (
                    (_is_r0_tid and (allow_r0_selective_canary or allow_barbell_selective_canary))
                    or ((not _is_r0_tid) and allow_barbell_selective_canary)
                )
            )
            if _eligible_sel:
                if _tid_u in _paused_bb_shadow or _tid_u in _w2_defer_sel:
                    _selective_awaiting_tracks.append(_tid_s)
                    _log_event({"ts": round(now_f, 2), "utc": now_iso, "domain": "barbell_tracks", "track": _tid_s, "action": "SKIPPED_SELECTIVE_PAUSED_OR_DEFERRED"})
                    continue
                if (not _is_r0_tid) and _sel_bb_allowlist and _tid_u not in _sel_bb_allowlist:
                    _selective_awaiting_tracks.append(_tid_s)
                    _log_event({"ts": round(now_f, 2), "utc": now_iso, "domain": "barbell_tracks", "track": _tid_s, "action": "READY_AWAITING_OWNER_DECISION", "reasons": list(manual_only_reasons) + ["OUTSIDE_SELECTIVE_BARBELL_ALLOWLIST"]})
                    continue
                ev_t_sel = (barbell_eval.get("tracks") or {}).get(_tid_s) or {}
                if not _is_r0_tid:
                    _min_clv_sel = max(0.0, float(_cur_rb_sel.get("barbell_min_clv_bps_for_graduation", 0.0) or 0.0))
                    _sel_clv_n = int(ev_t_sel.get("clv_n") or 0)
                    _sel_clv_bps = ev_t_sel.get("avg_clv_bps")
                    if _min_clv_sel > 0.0 and (
                        (_sel_clv_n > 0 and (_sel_clv_bps is None or float(_sel_clv_bps) < _min_clv_sel))
                        or (_is_prod_cfg_cycle and _sel_clv_n < 3)
                    ):
                        _selective_awaiting_tracks.append(_tid_s)
                        _log_event({"ts": round(now_f, 2), "utc": now_iso, "domain": "barbell_tracks", "track": _tid_s, "action": "SKIPPED_NEGATIVE_OR_LOW_CLV", "clv_n": _sel_clv_n, "avg_clv_bps": _sel_clv_bps, "min_clv_bps": _min_clv_sel})
                        continue
                pm_t_sel = ev_t_sel.get("promotion_manifest")
                cur_t_sel = (bb_dom_sel.get(_tid_s) or {}).get("status", "COLLECTING")
                if pm_t_sel and cur_t_sel not in {"GRADUATED_CANARY", "GRADUATED", "ROLLED_BACK"}:
                    try:
                        cur_rb_s = _read_active_rb_cfg()
                        active_bb_s = list(dict.fromkeys([str(x) for x in (cur_rb_s.get("barbell_graduated_tracks") or [])] + [_tid_s]))
                        ov_pcts_s = dict(cur_rb_s.get("barbell_track_nav_pct_overrides") or {})
                        _raw_cp = float(pm_t_sel.get("canary_nav_pct", _sel_r0_cap_pct if _is_r0_tid else _sel_bb_cap_pct))
                        _capped_cp = round(min(_raw_cp, _sel_r0_cap_pct if _is_r0_tid else _sel_bb_cap_pct), 4)
                        ov_pcts_s[_tid_s] = _capped_cp
                        deltas_sel: Dict[str, Any] = {
                            "riskless_boxes.enable_barbell_graduated_live": True,
                            "riskless_boxes.barbell_graduated_tracks": active_bb_s,
                            "riskless_boxes.barbell_track_nav_pct_overrides": ov_pcts_s,
                        }
                        if not _is_r0_tid:
                            _cur_w1_s = [
                                str(x) for x in (cur_rb_s.get("graduated_wave1_allowed_barbell_tracks") or []) if str(x).strip()
                            ]
                            if _cur_w1_s and _tid_u not in {x.strip().upper() for x in _cur_w1_s}:
                                deltas_sel["riskless_boxes.graduated_wave1_allowed_barbell_tracks"] = list(
                                    dict.fromkeys(_cur_w1_s + [_tid_s])
                                )
                        prev_vs, app_vs, bak_ps = _apply_validated_config_mutation(
                            strategy_config_path, set_deltas=deltas_sel, backup_dir=backup_dir, dry_run=(not apply),
                            now_ts=now_f, approvals_dir=eff_approvals_dir, enforce_permission_gate=True,
                            overlay_path=overlay_path, write_base_config=write_base_cfg, domain_tag=f"sel_canary_{_tid_s}",
                        )
                        if apply:
                            bb_dom_sel[_tid_s] = {
                                "status": "GRADUATED_CANARY",
                                "track_id": _tid_s,
                                "live_sleeve": pm_t_sel["live_sleeve"],
                                "canary_nav_pct": _capped_cp,
                                "scaled_nav_pct": float(pm_t_sel.get("scaled_nav_pct", 0.050)),
                                "selective_mode": "R0_AUTO_CANARY" if _is_r0_tid else "BARBELL_AUTO_CANARY",
                                "graduated_at_ts": now_f,
                                "graduated_at_utc": now_iso,
                                "previous_config_values": prev_vs,
                                "applied_config_deltas": app_vs,
                                "backup_path": bak_ps,
                            }
                        _selective_promoted_tracks.append(_tid_s)
                        _log_event({
                            "ts": round(now_f, 2),
                            "utc": now_iso,
                            "domain": "barbell_tracks",
                            "track": _tid_s,
                            "action": "GRADUATED_CANARY" if apply else "WOULD_GRADUATE_CANARY",
                            "selective_mode": "R0_AUTO_CANARY" if _is_r0_tid else "BARBELL_AUTO_CANARY",
                            "canary_nav_pct": _capped_cp,
                            "live_sleeve": pm_t_sel["live_sleeve"],
                            "backup": bak_ps,
                            "applied": app_vs,
                        })
                    except Exception as _exc_sel:
                        _log_event({"ts": round(now_f, 2), "utc": now_iso, "domain": "barbell_tracks", "track": _tid_s, "action": "ERROR_SELECTIVE_CANARY", "error": str(_exc_sel)})
                continue
            _selective_awaiting_tracks.append(_tid_s)
            _log_event({
                "ts": round(now_f, 2),
                "utc": now_iso,
                "domain": "barbell_tracks",
                "track": _tid_s,
                "action": "READY_AWAITING_OWNER_DECISION",
                "reasons": list(manual_only_reasons),
            })
        for _ready_dir in list((directional_eval or {}).get("ready_sleeves") or []):
            _log_event({
                "ts": round(now_f, 2),
                "utc": now_iso,
                "domain": "directional_sleeves",
                "sleeve": str(_ready_dir),
                "action": "READY_AWAITING_OWNER_DECISION",
                "reasons": list(manual_only_reasons),
            })

    ag_state["last_checked_utc"] = now_iso
    ag_state["last_checked_ts"] = round(now_f, 3)
    ag_state["manual_graduation_only"] = is_manual_graduation_only
    ag_state["manual_graduation_reasons"] = manual_only_reasons
    ag_state["selective_auto_canary"] = {
        "allow_r0_tournament_auto_canary": bool(allow_r0_selective_canary),
        "allow_barbell_auto_canary": bool(allow_barbell_selective_canary),
        "hard_manual_override": bool(_hard_manual_override),
        "canary_cap_r0_nav_pct": round(_sel_r0_cap_pct, 4),
        "canary_cap_barbell_nav_pct": round(_sel_bb_cap_pct, 4),
        "promoted_this_cycle": list(_selective_promoted_tracks),
        "awaiting_owner_tracks": list(_selective_awaiting_tracks),
    }
    ag_state["safety_halt_reasons"] = safety_halt_reasons
    ag_state["last_report_summary"] = {
        "domain_a_status": da["status"],
        "domain_a_winner": da.get("winner"),
        "domain_b_status": db["status"],
        "domain_b_winner": db.get("winner"),
        "b4_status": b4.get("status"),
        "barbell_status": (barbell_eval or {}).get("status", "NO_STATE"),
        "barbell_ready_tracks": list((barbell_eval or {}).get("ready_tracks") or []),
        "directional_status": (directional_eval or {}).get("status", "NO_DB"),
        "directional_ready_sleeves": list((directional_eval or {}).get("ready_sleeves") or []),
    }
    if apply:
        lab_dir.mkdir(parents=True, exist_ok=True)
        _atomic_write_json(state_path, ag_state)
        _atomic_write_json(lab_dir / "GRADUATION_REPORT.json", report)
        md_p = lab_dir / "GRADUATION_REPORT.md"
        tmp_md = md_p.with_suffix(".md.tmp")
        tmp_md.write_text(render_graduation_markdown(report), encoding="utf-8")
        os.replace(tmp_md, md_p)
        try:
            cp_st = _load_json(prod_data_dir / "execution_control_plane_status.json")
            proj_d = _load_json(prod_data_dir / "live_daily_projections.json")
            ov_d = _load_json(overlay_path)
            uni_p = lab_dir / "UNIFIED_STATUS_AND_TOURNAMENTS.md"
            tmp_uni = uni_p.with_suffix(".md.tmp")
            _rb_uni = _read_active_rb_cfg()
            tmp_uni.write_text(
                render_unified_status_and_tournaments_markdown(
                    now_iso=now_iso,
                    arena_state=arena_state,
                    report=report,
                    ag_state=ag_state,
                    live_st=live_st,
                    cp_status=cp_st,
                    proj_doc=proj_d,
                    overlay_doc=ov_d,
                    strategy_rb_cfg=_rb_uni,
                ),
                encoding="utf-8",
            )
            os.replace(tmp_uni, uni_p)
        except Exception:
            pass

    if safety_halt_reasons and not actions:
        top_status = "SKIPPED_PROMOTION_SAFETY_HALT"
    elif is_manual_graduation_only and not any(
        a.get("action") in ("ROLLED_BACK", "WOULD_ROLLBACK", "GRADUATED_CANARY", "WOULD_GRADUATE_CANARY")
        for a in actions
    ):
        top_status = "MANUAL_GRADUATION_ONLY_REPORT_ONLY"
    elif apply and actions:
        top_status = "APPLIED"
    elif actions:
        top_status = "DRY_RUN_ACTIONS"
    else:
        top_status = "NO_OP_COLLECTING"

    return {
        "status": top_status,
        "evaluated_utc": now_iso,
        "apply": apply,
        "manual_graduation_only": is_manual_graduation_only,
        "manual_graduation_reasons": manual_only_reasons,
        "selective_auto_canary": ag_state["selective_auto_canary"],
        "safety_halt_reasons": safety_halt_reasons,
        "domains_state": domains,
        "report_summary": ag_state["last_report_summary"],
        "actions": actions,
    }


def render_unified_status_and_tournaments_markdown(
    *,
    now_iso: str,
    arena_state: Mapping[str, Any],
    report: Mapping[str, Any],
    ag_state: Mapping[str, Any],
    live_st: Optional[Mapping[str, Any]] = None,
    cp_status: Optional[Mapping[str, Any]] = None,
    proj_doc: Optional[Mapping[str, Any]] = None,
    overlay_doc: Optional[Mapping[str, Any]] = None,
    strategy_rb_cfg: Optional[Mapping[str, Any]] = None,
) -> str:
    """Renders ONE combined live-status + NAV-scaling + Domain A/B/B4 shadow tournament report."""
    lines: List[str] = [
        "# Dominus Unified Live Status, NAV Scaling & Shadow Tournaments Report",
        "",
        f"**Updated:** `{now_iso}`",
        "",
    ]
    hv = live_st if isinstance(live_st, Mapping) else {}
    cp = cp_status if isinstance(cp_status, Mapping) else {}
    env = cp.get("nav_scaling_envelope") if isinstance(cp.get("nav_scaling_envelope"), Mapping) else {}
    rh = cp.get("rolling_health") if isinstance(cp.get("rolling_health"), Mapping) else {}
    emp = ((proj_doc or {}).get("r0_r1_rewards_attribution") or {}).get("empirical_windows") if isinstance(proj_doc, Mapping) else {}
    w24 = emp.get("window_24h") if isinstance(emp, Mapping) else {}
    w72 = emp.get("window_72h") if isinstance(emp, Mapping) else {}
    w7d = emp.get("window_7d") if isinstance(emp, Mapping) else {}

    bankroll = _sf(hv.get("live_bankroll"), _sf(cp.get("live_bankroll_usd"), 0.0))
    tot_eq = _sf(hv.get("total_account_equity"), _sf(cp.get("total_account_equity_usd"), bankroll))
    lines.extend([
        "## 1. Live Account Summary & Control Plane",
        f"- **Total Book Equity:** `${tot_eq:.2f}` | **Liquid Cash (`pUSD`):** `${bankroll:.2f}` | **Risk Halt:** `{bool(hv.get('risk_halt', False))}`",
        f"- **Free Collateral:** `R0=${_sf(cp.get('free_collateral_r0_usd')):.2f}` / `LP=${_sf(cp.get('free_collateral_lp_usd')):.2f}` | **Tracked OIDs:** `{int(_sf(cp.get('tracked_order_ids_count')))}` | **Collisions:** `{int(_sf(cp.get('cross_engine_market_collisions')))}`",
        f"- **Rolling Health (10m/1h):** `http_500={int(_sf(rh.get('http_500_10m')))}`, `poly_1271={int(_sf(rh.get('poly_1271_10m')))}`, `tick_400={int(_sf(rh.get('tick_400_10m')))}`, `lp2a_evac_1h={int(_sf(rh.get('lp2a_evac_1h')))}`",
        f"- **NAV-Proportional Envelope (`{_sf(env.get('nav_scale_ratio'), 1.0):.2f}x`):** `D-007=${_sf(env.get('d007_event_cap_usd')):.0f}`, `SLL_Liq=${_sf(env.get('sll_liquid_zero_ask_max_clip_usd'), 32.0):.0f}`, `R1=${_sf(env.get('sp2_clip_cap_usd'), 7.5):.1f}/${_sf(env.get('r1_daily_net_loss_usd'), 7.5):.1f}`, `DomB=${_sf(env.get('domain_b_cap_usd'), 20.0):.0f}/${_sf(env.get('domain_b_daily_net_loss_usd'), 4.0):.1f}`, `MaxSlots={int(_sf(env.get('max_total_slots'), 26))}`",
    ])
    if isinstance(w24, Mapping) and w24:
        lines.append(
            f"- **Empirical Net Changes (excl. VM):** `24h={_sf(w24.get('combined_daily_before_vm_usd')):+.2f}` | "
            f"`72h={_sf(w72.get('combined_daily_before_vm_usd')) * 3.0:+.2f}` | `7d={_sf(w7d.get('combined_daily_before_vm_usd')) * 7.0:+.2f}`"
        )
    ov_keys = sorted(
        list(((overlay_doc or {}).get("set_deltas") or (overlay_doc or {}).get("riskless_boxes") or {}).keys())
    ) if isinstance(overlay_doc, Mapping) else []
    _as_map = arena_state if isinstance(arena_state, Mapping) else {}
    b3 = _as_map.get("b3_passive_merge_pol_sports") if isinstance(_as_map.get("b3_passive_merge_pol_sports"), Mapping) else {}
    b3_st = _sf(b3.get("rt_started_ts"), 0.0)
    eta48 = datetime.fromtimestamp(b3_st + 48.0 * 3600.0, tz=timezone.utc).strftime("%Y-%m-%d %H:%M UTC") if b3_st > 1e9 else "computing"
    grad_mode = "MANUAL_ONLY (owner decides)" if bool(ag_state.get("manual_graduation_only", False)) else "AUTO_PROMOTE"
    lines.extend([
        "",
        "## 2. Unified Shadow Tournaments & Graduation Monitor",
        f"- **Graduation Mode:** `{grad_mode}` | **Single 48h Decision ETA:** `{eta48}` | **Last Check:** `{ag_state.get('last_checked_utc', now_iso)}` | **Active Overlay Keys:** `{ov_keys}`",
        "",
        render_graduation_markdown(report),
    ])
    _rb_s = strategy_rb_cfg if isinstance(strategy_rb_cfg, Mapping) else {}
    _w1_allow_u = {str(x).strip().upper() for x in (_rb_s.get("graduated_wave1_allowed_barbell_tracks") or ()) if str(x).strip()}
    _w2_defer_u = {str(x).strip().upper() for x in (_rb_s.get("wave2_deferred_barbell_tracks") or ()) if str(x).strip()}
    _live_bb_trks = (
        [
            str(x).strip()
            for x in (_rb_s.get("barbell_graduated_tracks") or ())
            if str(x).strip()
            and str(x).strip().upper() not in _w2_defer_u
            and (not _w1_allow_u or str(x).strip().upper() in _w1_allow_u or str(x).strip().upper() == "S4A_DISPUTED_COMPLETE_SET_MERGE")
        ]
        if bool(_rb_s.get("enable_barbell_graduated_live", False))
        else ()
    )
    _unprom_dir_u = {str(x).strip().upper() for x in (_rb_s.get("graduated_unpromoted_directional_sleeves") or ()) if str(x).strip()}
    _live_dir_slvs = (
        [
            str(x).strip()
            for x in (_rb_s.get("directional_graduated_sleeves") or ())
            if str(x).strip() and str(x).strip().upper() not in _unprom_dir_u
        ]
        if bool(_rb_s.get("enable_directional_graduated_live", False))
        else ()
    )
    ext_md = render_extended_tournaments_markdown(
        report.get("barbell_wave_b"),
        report.get("directional_alpha"),
        ag_state.get("domains") if isinstance(ag_state, Mapping) else None,
        active_live_barbell_tracks=_live_bb_trks,
        active_live_directional_sleeves=_live_dir_slvs,
    )
    if ext_md:
        lines.append(ext_md)
    return "\n".join(lines).strip() + "\n"


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Dominus 48h Shadow-to-Prod Auto-Graduator & Rollback Watchdog")
    parser.add_argument("--apply", action="store_true", help="Apply validated config promotions/rollbacks (default is dry-run)")
    parser.add_argument(
        "--manual-graduation-only",
        action="store_true",
        help="Owner manual-graduation mode: block all auto-promotions and canary auto-scale-ups while still updating reports and running Phase A safety rollbacks.",
    )
    parser.add_argument("--lab-dir", type=str, default=str(DEFAULT_LAB_DIR))
    parser.add_argument("--prod-data-dir", type=str, default=str(DEFAULT_PROD_DATA_DIR))
    parser.add_argument("--config-path", type=str, default=str(DEFAULT_STRATEGY_CONFIG_PATH))
    parser.add_argument("--max-arena-age-sec", type=float, default=1800.0)
    args = parser.parse_args(argv)

    res = run_auto_graduation_cycle(
        lab_dir=Path(args.lab_dir),
        prod_data_dir=Path(args.prod_data_dir),
        strategy_config_path=Path(args.config_path),
        apply=bool(args.apply),
        manual_graduation_only=bool(args.manual_graduation_only),
        max_arena_age_sec=float(args.max_arena_age_sec),
    )
    print(json.dumps(res, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
