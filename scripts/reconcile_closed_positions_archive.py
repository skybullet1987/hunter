#!/usr/bin/env python3
"""
Safe, Non-Destructive & Idempotent Closed-Positions Archive Backfill Helper (PCL-043)
=====================================================================================
Appends missing historical closed trade rows from optional backup state files (e.g.
`live_harvester_state.pre_d395907_1793916826.bak`) and the current `live_harvester_state.json`
into `closed_positions_archive.jsonl` WITHOUT ever mutating or deleting any existing line,
and deterministically computes/rebuilds `archived_closed_pnl_rollup` for evicted rows.

Default mode is `--dry-run`. Pass `--apply` only when the harvester is paused/reloading
so state updates cannot be overwritten by an in-flight `save_state()`.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def closed_trade_archive_key(row: Mapping[str, Any]) -> str:
    return str(
        row.get("trade_id")
        or f"{row.get('market_id', '')}_{row.get('closed_at_ts', row.get('exit_ts', ''))}"
    ).strip()


def build_evicted_rollup(evicted_rows: Sequence[Mapping[str, Any]]) -> Dict[str, Any]:
    """Deterministically builds `archived_closed_pnl_rollup` (raw + reconciled) from evicted rows."""
    try:
        from scripts.paa_autonomous_controller import (
            is_phantom_unfilled_position,
            reconcile_closed_position_record,
        )
    except Exception:
        is_phantom_unfilled_position = None  # type: ignore[assignment]
        reconcile_closed_position_record = None  # type: ignore[assignment]

    rollup: Dict[str, Any] = {
        "archived_count": 0,
        "archived_net_pnl_usd": 0.0,
        "archived_verified_net_pnl_usd": 0.0,
        "archived_phantom_adjustment_usd": 0.0,
        "archived_fees_usd": 0.0,
        "archived_notional_usd": 0.0,
        "archived_by_sleeve": {},
    }
    by_sl = rollup["archived_by_sleeve"]
    for ev in evicted_rows:
        if not isinstance(ev, Mapping):
            continue
        pnl_raw = float(ev.get("net_pnl_usd", 0.0) or 0.0)
        sl = str(ev.get("sleeve") or ev.get("sleeve_source") or "UNKNOWN").strip().upper()
        fee = float(ev.get("entry_fee_cash_usd", ev.get("fee_usd", 0.0)) or 0.0) + float(ev.get("realized_exit_fee", 0.0) or 0.0)
        notional = float(ev.get("notional_usd", 0.0) or 0.0)
        is_ph = bool(is_phantom_unfilled_position(dict(ev))) if callable(is_phantom_unfilled_position) else False
        if is_ph:
            pnl_ver = 0.0
            ph_adj = -pnl_raw
        elif callable(reconcile_closed_position_record):
            _, pnl_ver_c, raw_c, was_rec = reconcile_closed_position_record(dict(ev))
            pnl_ver = float(pnl_ver_c)
            ph_adj = round(pnl_ver - float(raw_c), 6) if was_rec else 0.0
        else:
            pnl_ver = pnl_raw
            ph_adj = 0.0
        rsn = str(ev.get("close_reason") or "").upper()
        is_flat_merge = (not is_ph) and abs(pnl_ver) <= 1e-6 and (bool(ev.get("won")) or "MERGED" in rsn)

        rollup["archived_count"] += 1
        rollup["archived_net_pnl_usd"] = round(rollup["archived_net_pnl_usd"] + pnl_raw, 6)
        rollup["archived_verified_net_pnl_usd"] = round(rollup["archived_verified_net_pnl_usd"] + pnl_ver, 6)
        rollup["archived_phantom_adjustment_usd"] = round(rollup["archived_phantom_adjustment_usd"] + ph_adj, 6)
        if not is_ph:
            rollup["archived_fees_usd"] = round(rollup["archived_fees_usd"] + fee, 6)
            rollup["archived_notional_usd"] = round(rollup["archived_notional_usd"] + notional, 4)

        sl_rec = by_sl.setdefault(
            sl,
            {
                "count": 0,
                "real_trades": 0,
                "wins": 0,
                "losses": 0,
                "flat_merges": 0,
                "net_pnl_usd": 0.0,
                "verified_net_pnl_usd": 0.0,
                "fees_usd": 0.0,
                "notional_usd": 0.0,
            },
        )
        sl_rec["count"] += 1
        sl_rec["net_pnl_usd"] = round(sl_rec["net_pnl_usd"] + pnl_raw, 6)
        sl_rec["verified_net_pnl_usd"] = round(sl_rec["verified_net_pnl_usd"] + pnl_ver, 6)
        if not is_ph:
            sl_rec["fees_usd"] = round(sl_rec["fees_usd"] + fee, 6)
            sl_rec["notional_usd"] = round(sl_rec["notional_usd"] + notional, 4)
            if is_flat_merge:
                sl_rec["flat_merges"] += 1
            else:
                sl_rec["real_trades"] += 1
                if ev.get("won") is True or pnl_ver > 1e-6:
                    sl_rec["wins"] += 1
                elif ev.get("won") is False or pnl_ver < -1e-6:
                    sl_rec["losses"] += 1
    return rollup


def reconcile_closed_positions_archive(
    data_dir: Path,
    *,
    seed_backups: Sequence[Path] = (),
    apply: bool = False,
    update_state_rollup: bool = False,
) -> Dict[str, Any]:
    """
    Append-only idempotent reconciliation of `closed_positions_archive.jsonl` and
    deterministic rebuild of `archived_closed_pnl_rollup`.
    """
    data_dir = Path(data_dir)
    state_path = data_dir / "live_harvester_state.json"
    archive_path = data_dir / "closed_positions_archive.jsonl"

    state_obj: Dict[str, Any] = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {}
    state_closed: List[Dict[str, Any]] = [r for r in (state_obj.get("closed_positions") or []) if isinstance(r, dict)]
    state_keys = {closed_trade_archive_key(r) for r in state_closed if closed_trade_archive_key(r)}

    existing_archive_rows: Dict[str, Dict[str, Any]] = {}
    existing_line_count = 0
    if archive_path.exists():
        with open(archive_path, "r", encoding="utf-8", errors="ignore") as af:
            for raw_ln in af:
                s = raw_ln.strip()
                if not s:
                    continue
                existing_line_count += 1
                try:
                    obj = json.loads(s)
                except Exception:
                    continue
                if isinstance(obj, dict):
                    k = closed_trade_archive_key(obj)
                    if k and k not in existing_archive_rows:
                        existing_archive_rows[k] = obj

    to_append: List[Tuple[str, Dict[str, Any]]] = []
    seen_planned = set(existing_archive_rows.keys())

    def _collect_missing(rows: Iterable[Mapping[str, Any]]) -> None:
        for r in rows:
            if not isinstance(r, Mapping):
                continue
            k = closed_trade_archive_key(r)
            if not k or k in seen_planned:
                continue
            seen_planned.add(k)
            to_append.append((k, dict(r)))

    for bk_p in seed_backups:
        p = Path(bk_p)
        if not p.exists():
            continue
        bk_obj = json.loads(p.read_text(encoding="utf-8"))
        bk_rows = bk_obj.get("closed_positions") if isinstance(bk_obj, dict) else (bk_obj if isinstance(bk_obj, list) else [])
        _collect_missing(bk_rows or ())

    _collect_missing(state_closed)

    if apply and to_append:
        archive_path.parent.mkdir(parents=True, exist_ok=True)
        with open(archive_path, "a", encoding="utf-8") as af:
            for _, row in to_append:
                af.write(json.dumps(row, separators=(",", ":"), allow_nan=False) + "\n")
            af.flush()
            try:
                os.fsync(af.fileno())
            except OSError:
                pass

    all_deduped: Dict[str, Dict[str, Any]] = dict(existing_archive_rows)
    for k, row in to_append:
        all_deduped[k] = row
    for row in state_closed:
        k = closed_trade_archive_key(row)
        if k:
            all_deduped[k] = row  # state wins on collision

    evicted_rows = [row for k, row in all_deduped.items() if k not in state_keys]
    rebuilt_rollup = build_evicted_rollup(evicted_rows)

    state_raw_sum = round(sum(float(r.get("net_pnl_usd", 0.0) or 0.0) for r in state_closed), 6)
    all_raw_sum = round(sum(float(r.get("net_pnl_usd", 0.0) or 0.0) for r in all_deduped.values()), 6)
    sum_invariant_diff = round((rebuilt_rollup["archived_net_pnl_usd"] + state_raw_sum) - all_raw_sum, 6)
    if abs(sum_invariant_diff) > 1e-4:
        raise AssertionError(
            f"Rollup conservation mismatch: rollup={rebuilt_rollup['archived_net_pnl_usd']} + "
            f"state={state_raw_sum} != lifetime={all_raw_sum} (diff={sum_invariant_diff})"
        )

    state_backup_path: Optional[str] = None
    if apply and update_state_rollup and state_path.exists():
        bak_p = state_path.with_name(f"{state_path.name}.pre_rollup_rebuild_{int(time.time())}.bak")
        shutil.copy2(state_path, bak_p)
        state_backup_path = str(bak_p)
        state_obj["archived_closed_pnl_rollup"] = rebuilt_rollup
        tmp_p = state_path.with_suffix(".json.tmp_rollup")
        with open(tmp_p, "w", encoding="utf-8") as tf:
            json.dump(state_obj, tf, indent=2, allow_nan=False)
            tf.flush()
            try:
                os.fsync(tf.fileno())
            except OSError:
                pass
        os.replace(tmp_p, state_path)

    return {
        "applied": bool(apply),
        "updated_state_rollup": bool(apply and update_state_rollup),
        "state_backup_path": state_backup_path,
        "existing_archive_lines": existing_line_count,
        "existing_archive_unique": len(existing_archive_rows),
        "appended_rows": len(to_append),
        "state_closed_count": len(state_closed),
        "lifetime_unique_count": len(all_deduped),
        "evicted_count": len(evicted_rows),
        "state_raw_pnl_usd": state_raw_sum,
        "evicted_raw_pnl_usd": rebuilt_rollup["archived_net_pnl_usd"],
        "lifetime_raw_pnl_usd": all_raw_sum,
        "sum_invariant_diff_usd": sum_invariant_diff,
        "rebuilt_rollup": rebuilt_rollup,
    }


def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Non-destructive append-only closed_positions_archive.jsonl backfill.")
    ap.add_argument("--data-dir", default=str(REPO_ROOT / "data" / "polymarket"))
    ap.add_argument("--seed-backup", action="append", default=[])
    ap.add_argument("--apply", action="store_true", help="Append missing rows to closed_positions_archive.jsonl.")
    ap.add_argument(
        "--update-state-rollup",
        action="store_true",
        help="Also atomically rebuild archived_closed_pnl_rollup in live_harvester_state.json (requires --apply).",
    )
    args = ap.parse_args(argv)
    res = reconcile_closed_positions_archive(
        Path(args.data_dir),
        seed_backups=[Path(p) for p in args.seed_backup],
        apply=bool(args.apply),
        update_state_rollup=bool(args.update_state_rollup),
    )
    print(json.dumps(res, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
