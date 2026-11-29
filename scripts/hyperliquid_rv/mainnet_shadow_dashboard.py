"""Unified Live Mainnet Shadow Trading Dashboard Renderer (Read-Only, Pure Python 3.12 Stdlib).

Combines live state from:
  - Engine 1: Hourly 6.0x Validated Cascade + Patched Idle-Cash Carry Mainnet Shadow
  - Engine 2: Real-Time WebSocket Tape-Verified Alo Intra-Bar Cascade Mainnet Shadow
  - Live Mainnet /info mid prices & funding rates for real-time MTM unrealized PnL
  - SQLite L2/ctx/1m-trade telemetry counts

Writes ``docs/hyperliquid_rv/MAINNET_SHADOW_DASHBOARD.md`` and prints a concise terminal summary.
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
import sys
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.hyperliquid_rv.exchange.client import InfoClient, MAINNET_API_URL


def _read_json(path: Path) -> dict[str, Any]:
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        return raw if isinstance(raw, dict) else {}
    except Exception:
        return {}


def main() -> int:
    s1_path = REPO_ROOT / "data/hyperliquid_rv/mainnet_shadow_hourly/state/soak_state.json"
    s2_path = REPO_ROOT / "data/hyperliquid_rv/mainnet_shadow_ws/state/ws_soak_state.json"
    db_path = REPO_ROOT / "data/hyperliquid_rv/phase5_ws_live/ws_microstructure.sqlite"
    out_md = REPO_ROOT / "docs/hyperliquid_rv/MAINNET_SHADOW_DASHBOARD.md"

    s1 = _read_json(s1_path)
    s2 = _read_json(s2_path)

    mids: dict[str, float] = {}
    frs: dict[str, float] = {}
    try:
        ic = InfoClient(base_url=MAINNET_API_URL, max_retries=2)
        mm, mc = ic.meta_and_asset_ctxs()
        for u, c in zip(mm.get("universe") or [], mc):
            name = str(u.get("name", ""))
            mids[name] = float(c.get("midPx") or c.get("markPx") or 0.0)
            frs[name] = float(c.get("funding") or 0.0) * 10_000.0
    except Exception:
        pass

    def _open_mtm(slots: list[dict[str, Any]]) -> tuple[float, list[str]]:
        tot = 0.0
        rows = []
        for sl in slots:
            ntl = float(sl.get("slot_notional_usd") or 0.0)
            tw = sl.get("target_weights") or {sl["long_coin"]: 0.5, sl["short_coin"]: -0.5}
            upnl = 0.0
            for c, w in tw.items():
                en = float((sl.get("shadow_entry_px") or {}).get(c, mids.get(c, 1.0)))
                cur = mids.get(c, en)
                sgn = 1.0 if float(w) > 0.0 else -1.0
                upnl += sgn * abs(float(w)) * ntl * ((cur - en) / max(1e-9, en))
            tot += upnl
            rows.append(
                f"| `{sl['slot_id']}` | `{sl['pair_id']}` | `{sl.get('slot_type', sl.get('fill_mode', 'cascade'))}` | "
                f"${ntl:.2f} | `${upnl:+.4f}` (`{upnl / max(1e-9, ntl) * 10000:+.1f} bps`) |"
            )
        return tot, rows

    mtm1, r1 = _open_mtm(list(s1.get("open_slots") or []))
    mtm2, r2 = _open_mtm(list(s2.get("open_slots") or []))

    p1 = float(s1.get("realized_shadow_pnl_usd") or 0.0)
    p2 = float(s2.get("realized_shadow_pnl_usd") or 0.0)
    comb_real = p1 + p2
    comb_mtm = mtm1 + mtm2
    comb_tot = comb_real + comb_mtm

    alo_l = int(s2.get("shadow_alo_legs_filled") or 0)
    ioc_l = int(s2.get("shadow_ioc_hedge_legs") or 0)
    maker_pct = (alo_l / float(alo_l + ioc_l) * 100.0) if (alo_l + ioc_l) > 0 else 0.0

    sql_counts = {}
    if db_path.is_file():
        conn = sqlite3.connect(db_path)
        for tbl in ("ws_l2_ticks", "ws_ctx_ticks", "ws_trade_1m_bars"):
            try:
                sql_counts[tbl] = int(conn.execute(f"SELECT COUNT(*) FROM {tbl}").fetchone()[0])
            except Exception:
                sql_counts[tbl] = 0
        conn.close()

    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    lines = [
        "# Hyperliquid RV — Live Real-Mainnet Shadow Trading Dashboard",
        "",
        f"- **Updated:** `{now_utc}` | **Mainnet Write Lock:** `live_trading_enabled: false` (`0` real orders)",
        f"- **Combined Shadow Realized PnL:** `${comb_real:+.4f}` | **Open MTM:** `${comb_mtm:+.4f}` | **Combined Total:** **`${comb_tot:+.4f}`**",
        f"- **Recorded Mainnet Microstructure SQLite:** `{sum(sql_counts.values()):,}` rows (`L2={sql_counts.get('ws_l2_ticks', 0):,}`, `Ctx={sql_counts.get('ws_ctx_ticks', 0):,}`, `1mTrades={sql_counts.get('ws_trade_1m_bars', 0):,}`)",
        "",
        "## Engine Breakdown",
        "",
        "| Engine | Status / Last Update | Closed Trades | Open Slots | Realized Net ($) | Open MTM ($) | Fees / Funding ($) | Virtual Eq ($600 start) |",
        "|---|---|---:|---:|---:|---:|---|---:|",
        f"| **Engine 1: `1h` `6.0×` Cascade + Idle-Cash Carry** | `{s1.get('last_cycle_utc', 'N/A')[:19]}` | `{int(s1.get('shadow_slots_closed') or 0)}` | `{len(s1.get('open_slots') or [])}` | `${p1:+.4f}` | `${mtm1:+.4f}` | `${float(s1.get('realized_shadow_fees_usd') or 0.0):.4f}` / `${float(s1.get('realized_shadow_funding_usd') or 0.0):+.4f}` | `${float(s1.get('shadow_virtual_equity_usd') or 600.0):.2f}` |",
        f"| **Engine 2: Live WS Tape-Verified `4.5×` `120m/480m` Intra-Bar Cascade** | `{s2.get('last_eval_utc', 'N/A')[:19]}` | `{int(s2.get('shadow_slots_closed') or 0)}` (`{maker_pct:.1f}%` Maker) | `{len(s2.get('open_slots') or [])}` (+`{len(s2.get('pending_shadow_alo') or [])}` pend) | `${p2:+.4f}` | `${mtm2:+.4f}` | `${float(s2.get('realized_shadow_fees_usd') or 0.0):.4f}` / `${float(s2.get('realized_shadow_funding_usd') or 0.0):+.4f}` | `${float(s2.get('shadow_virtual_equity_usd') or 600.0):.2f}` |",
        "",
        "## Live Pilot Compounding Tracks (`$100` / `$250` / `$600` Starting Capital)",
        "",
        "| Pilot Tier | Engine 1 Equity (`ROI%`, `MaxDD%`) | Engine 2 Equity (`ROI%`, `MaxDD%`) |",
        "|---:|---|---|",
    ]
    t1 = s1.get("compounding_tracks") or {}
    t2 = s2.get("compounding_tracks") or {}
    for tk in ("100", "250", "600"):
        a = t1.get(tk) or {"equity": float(tk), "roi_pct": 0.0, "max_dd_pct": 0.0}
        b = t2.get(tk) or {"equity": float(tk), "roi_pct": 0.0, "max_dd_pct": 0.0}
        lines.append(
            f"| `${tk}` | `${float(a['equity']):.2f}` (`{float(a['roi_pct']):+.2f}%`, DD `{float(a['max_dd_pct']):.2f}%`) | "
            f"`${float(b['equity']):.2f}` (`{float(b['roi_pct']):+.2f}%`, DD `{float(b['max_dd_pct']):.2f}%`) |"
        )
    lines.append("")

    if r1 or r2:
        lines.extend([
            "## Currently Open Mainnet Shadow Positions",
            "",
            "| Slot ID | Pair | Type / Fill Mode | Gross Ntl ($) | Live MTM PnL |",
            "|---|---|---|---:|---:|",
            *r1,
            *r2,
            "",
        ])

    out_md.parent.mkdir(parents=True, exist_ok=True)
    out_md.write_text("\n".join(lines), encoding="utf-8")
    print(f"MAINNET SHADOW DASHBOARD UPDATED: realized=${comb_real:+.4f} mtm=${comb_mtm:+.4f} total=${comb_tot:+.4f} open={len(r1)+len(r2)} sqlite_rows={sum(sql_counts.values())}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
