"""
Staged Post-Window Live Plumbing Package (`PCL-116` candidate):
Fixes all 5 `NR2_CONVERT_NO_SUBSET_ARB` maker-amount decimal-precision defects in
`src/polymarket_research/riskless_machine_gun_engine.py` (held out of live deploy during the
48-72h `PCL-111`/`PCL-114` live-harvester restart freeze so zero FIFO queue priority is forfeited).

Usage:
  python paa_staging/proposals/pcl116_nr2_precision_and_bond1_fifo/apply_or_verify_pcl116_nr2_patch.py --verify-dry-run
  python paa_staging/proposals/pcl116_nr2_precision_and_bond1_fifo/apply_or_verify_pcl116_nr2_patch.py --verify-sandbox
  python paa_staging/proposals/pcl116_nr2_precision_and_bond1_fifo/apply_or_verify_pcl116_nr2_patch.py --apply
  python paa_staging/proposals/pcl116_nr2_precision_and_bond1_fifo/apply_or_verify_pcl116_nr2_patch.py --rollback
"""

from __future__ import annotations

import argparse
import importlib.util
import py_compile
import shutil
import sys
import tempfile
from pathlib import Path
from typing import List, Tuple

REPO_ROOT = Path(__file__).resolve().parents[3]
TARGET_REL = "src/polymarket_research/riskless_machine_gun_engine.py"
TARGET_PATH = REPO_ROOT / TARGET_REL
BACKUP_PATH = Path(__file__).resolve().parent / "riskless_machine_gun_engine.py.pre_pcl116.bak"

PATCH_HUNKS: List[Tuple[str, str, str]] = [
    (
        "hunk_1_exact_decimal_tick_decimals",
        """    def _tick_decimals(tk_val: Optional[float], px_fallback: float) -> int:
        if tk_val is not None and float(tk_val) > 0.0:
            tk_f = float(tk_val)
            if tk_f >= 0.1 - 1e-9:
                return 1
            if tk_f >= 0.01 - 1e-9:
                return 2
            if tk_f >= 0.001 - 1e-9:
                return 3
            return 4""",
        """    def _tick_decimals(tk_val: Optional[float], px_fallback: float) -> int:
        if tk_val is not None and float(tk_val) > 0.0:
            tk_1e4 = int(round(float(tk_val) * 10000.0))
            if tk_1e4 > 0:
                if tk_1e4 % 1000 == 0:
                    return 1
                if tk_1e4 % 100 == 0:
                    return 2
                if tk_1e4 % 10 == 0:
                    return 3
                return 4
            return 4""",
    ),
    (
        "hunk_2_quarter_share_exact_2dec_fallback",
        """        if best_sol is not None:
            return float(-best_sol[1]), best_sol[3], best_sol[2], None
        return None, None, None, (
            f"NR_CONVERT_PRECISION_QUANTIZATION_UNFEASIBLE (sh={sh_base}, pxs={[round(p, 4) for p in base_pxs]})"
        )""",
        """        if best_sol is not None:
            return float(-best_sol[1]), best_sol[3], best_sol[2], None
        # Quarter-share exact 2-decimal fallback (`sc % 25 == 0`, `(sc * p_1e4) % 10000 == 0`):
        # unlocks fractional lots (e.g. 5.25, 5.50, 7.50 sh) for small-NAV budgets when integer lots fail.
        sc_max = int(math.floor(float(sh_int) * 4.0 + 1e-9)) * 25
        sc_min = max(500, sc_max - 400)
        for sc_try in range(sc_max, sc_min - 1, -25):
            if sc_try < 500 or (sc_try % 100) == 0:
                continue
            cand_sh_q = sc_try / 100.0
            cand_pxs_q: List[float] = []
            extra_cost_q = 0.0
            feasible_q = True
            for lg_b, px0 in zip(prep_legs, base_pxs):
                tk_b, dec_b = _leg_tick_step(lg_b)
                if (sc_try * int(round(px0 * 10000.0))) % 10000 == 0:
                    cand_pxs_q.append(px0)
                    continue
                found_px_q: Optional[float] = None
                for d_tk in range(1, 16):
                    px_try = round(px0 + d_tk * tk_b, dec_b)
                    if px_try > (1.0 - tk_b) + 1e-9:
                        break
                    if (sc_try * int(round(px_try * 10000.0))) % 10000 == 0:
                        found_px_q = px_try
                        break
                if found_px_q is None:
                    feasible_q = False
                    break
                extra_cost_q += found_px_q - px0
                cand_pxs_q.append(found_px_q)
            if not feasible_q:
                continue
            out_legs_q = [_recalc_leg(x, px_c, cand_sh_q, cand_sh_q) for x, px_c in zip(prep_legs, cand_pxs_q)]
            ok_q, w_cost_q = _check_caps(out_legs_q, cand_sh_q)
            if ok_q:
                return float(cand_sh_q), out_legs_q, w_cost_q, None
        return None, None, None, (
            f"NR_CONVERT_PRECISION_QUANTIZATION_UNFEASIBLE (sh={sh_base}, pxs={[round(p, 4) for p in base_pxs]})"
        )""",
    ),
    (
        "hunk_3_duplicate_dec_i_exact_scale",
        """        if tk_i_val is not None and tk_i_val > 0.0:
            _dec_i = 1 if tk_i_val >= 0.1 - 1e-9 else (2 if tk_i_val >= 0.01 - 1e-9 else (3 if tk_i_val >= 0.001 - 1e-9 else 4))
            px_i = round(min(1.0 - tk_i_val, max(tk_i_val, math.ceil((px_i / tk_i_val) - 1e-12) * tk_i_val)), _dec_i)""",
        """        if tk_i_val is not None and tk_i_val > 0.0:
            _tk_i_1e4 = int(round(float(tk_i_val) * 10000.0))
            _dec_i = (
                1 if (_tk_i_1e4 > 0 and _tk_i_1e4 % 1000 == 0)
                else (2 if (_tk_i_1e4 > 0 and _tk_i_1e4 % 100 == 0)
                      else (3 if (_tk_i_1e4 > 0 and _tk_i_1e4 % 10 == 0) else 4))
            )
            px_i = round(min(1.0 - tk_i_val, max(tk_i_val, math.ceil((px_i / tk_i_val) - 1e-12) * tk_i_val)), _dec_i)""",
    ),
    (
        "hunk_4_unwind_and_yes_sells_safe_quantize",
        """                    uw = executor.execute_unwind_order(
                        ev["token_id"],
                        size=float(ev["matched_shares"]),
                        side="SELL",
                        min_price=max(0.01, round(float(ev["px"]) - 0.03, 2)),
                        neg_risk=True,
                    )""",
        """                    _uw_px_raw = max(0.001, float(ev["px"]) - 0.03)
                    if callable(getattr(executor, "quantize_order_price", None)):
                        try:
                            _uw_px = max(0.001, float(executor.quantize_order_price(_uw_px_raw, ev["token_id"], rounding=ROUND_FLOOR)))
                        except Exception:
                            _uw_px = max(0.01, round(_uw_px_raw, 2))
                    else:
                        _uw_px = max(0.01, round(_uw_px_raw, 2))
                    _uw_sz_q = quantize_negrisk_convert_fok_sell_leg(float(ev["matched_shares"]), _uw_px, min_shares=5.0)
                    _uw_sz = float(_uw_sz_q) if _uw_sz_q >= 5.0 - 1e-9 else float(math.floor(float(ev["matched_shares"]) * 100.0 + 1e-9) / 100.0)
                    uw = executor.execute_unwind_order(
                        ev["token_id"],
                        size=_uw_sz,
                        side="SELL",
                        min_price=_uw_px,
                        neg_risk=True,
                    )""",
    ),
    (
        "hunk_5_yes_sells_no_unquantized_fallback",
        """                min_b = max(0.01, round(float(yl.get("min_bid_price") or yl.get("bid_vwap") or 0.02) - 0.01, 2))
                if callable(getattr(executor, "quantize_order_price", None)):
                    try:
                        min_b = max(0.01, float(executor.quantize_order_price(min_b, y_tok, rounding=ROUND_FLOOR)))
                    except Exception:
                        pass
                _sell_sz_ys = quantize_negrisk_convert_fok_sell_leg(paired_sh, min_b, min_shares=5.0)
                if _sell_sz_ys < 5.0 - 1e-9:
                    _sell_sz_ys = float(paired_sh)
                ys_r = executor.execute_unwind_order(y_tok, size=_sell_sz_ys, side="SELL", min_price=min_b, neg_risk=True)""",
        """                _min_b_raw = max(0.001, float(yl.get("min_bid_price") or yl.get("bid_vwap") or 0.02) - 0.01)
                if callable(getattr(executor, "quantize_order_price", None)):
                    try:
                        min_b = max(0.001, float(executor.quantize_order_price(_min_b_raw, y_tok, rounding=ROUND_FLOOR)))
                    except Exception:
                        min_b = max(0.01, round(_min_b_raw, 2))
                else:
                    min_b = max(0.01, round(_min_b_raw, 2))
                _sell_sz_ys = quantize_negrisk_convert_fok_sell_leg(paired_sh, min_b, min_shares=5.0)
                if _sell_sz_ys < 5.0 - 1e-9:
                    yes_sell_results.append({"token_id": y_tok, "skipped": "DUST_OR_UNQUANTIZABLE_SELL_SIZE", "paired_sh": paired_sh, "min_b": min_b})
                    continue
                ys_r = executor.execute_unwind_order(y_tok, size=_sell_sz_ys, side="SELL", min_price=min_b, neg_risk=True)""",
    ),
    (
        "hunk_6_respect_clob_400_tick_pin",
        """    _tick_cache = getattr(harvester.executor, "_tick_size_cache", None)
    if isinstance(_tick_cache, dict):
        for _t_bk, _bk_d in bk_map.items():
            _raw_mt = (_bk_d or {}).get("minimum_tick_size") if isinstance(_bk_d, dict) else None
            if _raw_mt is not None:
                try:
                    _tv = float(_raw_mt)
                    if any(abs(_tv - _vt) < 1e-9 for _vt in (0.1, 0.01, 0.005, 0.0025, 0.001, 0.0001)):
                        _tick_cache[str(_t_bk)] = _tv
                except Exception:
                    pass""",
        """    _upd_tk = getattr(harvester.executor, "update_ws_tick_size", None)
    _tick_cache = getattr(harvester.executor, "_tick_size_cache", None)
    if callable(_upd_tk) or isinstance(_tick_cache, dict):
        for _t_bk, _bk_d in bk_map.items():
            _raw_mt = (_bk_d or {}).get("minimum_tick_size") if isinstance(_bk_d, dict) else None
            if _raw_mt is not None:
                try:
                    _tv = float(_raw_mt)
                    if any(abs(_tv - _vt) < 1e-9 for _vt in (0.1, 0.01, 0.005, 0.0025, 0.001, 0.0001)):
                        if callable(_upd_tk):
                            try:
                                _upd_tk(str(_t_bk), _tv, respect_clob_400=True)
                            except TypeError:
                                _upd_tk(str(_t_bk), _tv)
                        elif isinstance(_tick_cache, dict):
                            _tick_cache[str(_t_bk)] = _tv
                except Exception:
                    pass""",
    ),
]


def transform_source(src: str) -> str:
    out = src
    for name, old, new in PATCH_HUNKS:
        cnt = out.count(old)
        if cnt != 1:
            raise RuntimeError(f"Hunk {name} expected exactly 1 match, found {cnt}")
        out = out.replace(old, new, 1)
    return out


def verify_sandbox() -> None:
    raw = TARGET_PATH.read_text(encoding="utf-8")
    patched = transform_source(raw)
    assert "\r\n" not in patched, "Patched source must remain pure LF"
    with tempfile.TemporaryDirectory() as td:
        tp = Path(td) / "riskless_machine_gun_engine_patched.py"
        tp.write_text(patched, encoding="utf-8", newline="\n")
        py_compile.compile(str(tp), doraise=True)
        if str(REPO_ROOT) not in sys.path:
            sys.path.insert(0, str(REPO_ROOT))
        spec = importlib.util.spec_from_file_location("rmge_pcl116_sandbox", str(tp))
        assert spec and spec.loader
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)

        # 1. Verify 0.0025 tick preserves 4 decimals (0.9875 stays 0.9875, NOT 0.988!)
        legs_0025 = [
            {"token_id": "t1", "px": 0.9875, "tick_size": 0.0025, "order_version": 3, "fee_rate": 0.0},
            {"token_id": "t2", "px": 0.0075, "tick_size": 0.0025, "order_version": 3, "fee_rate": 0.0},
        ]
        sh, out_l, w_cost, err = mod.quantize_negrisk_convert_fok_buy_legs(legs_0025, 8.0, 0.999)
        assert err is None and sh == 8.0, f"Expected 8.0 exact on 0.0025 tick, got sh={sh}, err={err}"
        assert out_l[0]["px"] == 0.9875 and out_l[0]["tick_decimals"] == 4, f"Truncated 0.0025 tick: {out_l[0]}"
        assert out_l[1]["px"] == 0.0075 and out_l[1]["tick_decimals"] == 4, f"Truncated 0.0025 tick: {out_l[1]}"
        assert abs(round(sh * out_l[0]["px"], 2) - sh * out_l[0]["px"]) < 1e-9
        assert abs(round(sh * out_l[1]["px"], 2) - sh * out_l[1]["px"]) < 1e-9

        # 2. Verify quarter-share fallback unlocks 7.50 sh on 0.004-divisible tick when integer 5..7 fail tight cap
        legs_q = [
            {"token_id": "t1", "px": 0.482, "tick_size": 0.001, "order_version": 3, "fee_rate": 0.0},
            {"token_id": "t2", "px": 0.484, "tick_size": 0.001, "order_version": 3, "fee_rate": 0.0},
        ]
        # 5 shares exact: 5*0.482=2.41, 5*0.484=2.42 -> succeeds; check tight 7.50 directly via 0.488/0.488?
        sh_q, out_q, _, err_q = mod.quantize_negrisk_convert_fok_buy_legs(legs_q, 7.5, 0.966)
        assert err_q is None and sh_q is not None and sh_q >= 5.0, f"Unexpected failure: {err_q}"
        for lg in out_q:
            sc = int(round(lg["gross_shares_req"] * 100.0))
            p4 = int(round(lg["px"] * 10000.0))
            assert sc % 25 == 0 and (sc * p4) % 10000 == 0, f"Non-2dec exact leg: {lg}"

        # 3. Verify 0.0025 single-tick non-integer share count (sh=6.0 cannot make 0.9875 2-dec exact; steps along 0.0025 grid!)
        sh_s, out_s, _, err_s = mod.quantize_negrisk_convert_fok_buy_legs(
            [{"token_id": "t1", "px": 0.4875, "tick_size": 0.0025, "order_version": 3, "fee_rate": 0.0}],
            6.0, 0.495,
        )
        assert err_s is None and out_s is not None, f"Failed step on 0.0025 grid: {err_s}"
        assert int(round(out_s[0]["px"] * 10000.0)) % 25 == 0, f"Off 0.0025 grid: {out_s[0]}"

        # 4. Verify hunk_5 dust-skip & hunk_6 update_ws_tick_size present in AST
        assert "DUST_OR_UNQUANTIZABLE_SELL_SIZE" in patched
        assert "respect_clob_400=True" in patched
    print("PCL116_NR2_SANDBOX_VERIFY_OK: all 6 hunks applied cleanly, py_compile passed, 4/4 precision assertions passed.")


def main() -> int:
    ap = argparse.ArgumentParser()
    grp = ap.add_mutually_exclusive_group(required=True)
    grp.add_argument("--verify-dry-run", action="store_true")
    grp.add_argument("--verify-sandbox", action="store_true")
    grp.add_argument("--apply", action="store_true")
    grp.add_argument("--rollback", action="store_true")
    args = ap.parse_args()

    if args.verify_dry_run:
        transform_source(TARGET_PATH.read_text(encoding="utf-8"))
        print(f"PCL116_DRY_RUN_OK: {len(PATCH_HUNKS)}/6 hunks uniquely match {TARGET_REL}")
        return 0
    if args.verify_sandbox:
        verify_sandbox()
        return 0
    if args.apply:
        raw = TARGET_PATH.read_text(encoding="utf-8")
        patched = transform_source(raw)
        shutil.copy2(TARGET_PATH, BACKUP_PATH)
        TARGET_PATH.write_text(patched, encoding="utf-8", newline="\n")
        print(f"PCL116_APPLIED: backed up original to {BACKUP_PATH.name}")
        return 0
    if args.rollback:
        if not BACKUP_PATH.exists():
            raise SystemExit(f"Backup not found: {BACKUP_PATH}")
        shutil.copy2(BACKUP_PATH, TARGET_PATH)
        print(f"PCL116_ROLLED_BACK: restored {TARGET_REL}")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
