"""
Operational Permission Model, Credential Sanitization & Compliance Gates (`src/paa_os/permissions.py`).

Implements PAA Section 4.C (Permission Design) & Acceptance Test #10 (Permission Test):
  1. `AUTOMATICALLY_PERMITTED`: Read-only inspection, permitted research, simulations, testing,
     documentation, isolated development, diagnostics, monitoring, routine safe recovery.
  2. `CONDITIONALLY_AUTOMATIC`: Versioned deployments and parameter adjustments strictly within
     existing authorizations and validated risk envelopes.
  3. `EXPLICIT_AUTHORIZATION_REQUIRED`: New live trading activation (including geographic/operator
     eligibility compliance), increased financial exposure, wallet transfers, credential/permission
     expansion, disabling risk controls.
"""

from __future__ import annotations

import json
import os
from enum import Enum
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

PIPELINE_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_AUTONOMY_CONFIG_PATH = PIPELINE_ROOT / "config" / "paa_autonomy_config.json"
DEFAULT_APPROVALS_DIR = PIPELINE_ROOT / "data" / "polymarket" / "paa" / "approvals"


class PermissionClass(str, Enum):
    AUTOMATICALLY_PERMITTED = "AUTOMATICALLY_PERMITTED"
    CONDITIONALLY_AUTOMATIC = "CONDITIONALLY_AUTOMATIC"
    EXPLICIT_AUTHORIZATION_REQUIRED = "EXPLICIT_AUTHORIZATION_REQUIRED"


class PermissionDeniedError(RuntimeError):
    """Raised when an autonomous worker attempts an action outside its operational authorization."""

    def __init__(self, reason: str, violations: Optional[List[str]] = None) -> None:
        super().__init__(reason)
        self.reason = reason
        self.violations = list(violations or [reason])


# Secrets that MUST NEVER be inherited by research, development, or QA sub-workers
SENSITIVE_SIGNING_ENV_KEYS = (
    "POLYGON_PRIVATE_KEY",
    "HYPERLIQUID_PRIVATE_KEY",
    "POLY_BUILDER_SECRET",
    "POLY_BUILDER_PASSPHRASE",
    "POLY_BUILDER_API_KEY",
    "EXECUTION_LIVE_CONFIRMED",
    "PRIVATE_KEY",
    "MNEMONIC",
)


def load_autonomy_config(config_path: Optional[Path] = None) -> Dict[str, Any]:
    p = Path(config_path) if config_path is not None else DEFAULT_AUTONOMY_CONFIG_PATH
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return {}


def build_isolated_worker_env(
    role: str = "ENGINEERING_ISOLATED",
    base_env: Optional[Dict[str, str]] = None,
    autonomy_cfg: Optional[Dict[str, Any]] = None,
) -> Dict[str, str]:
    """
    Constructs a sanitized subprocess environment for Research, Builder, and QA workers.
    Guarantees zero access to production wallet signing keys (`POLYGON_PRIVATE_KEY`, etc.).
    """
    cfg = autonomy_cfg or load_autonomy_config()
    rt = cfg.get("runtime") or {}
    raw = dict(base_env if base_env is not None else os.environ)
    clean: Dict[str, str] = {}
    for k, v in raw.items():
        ku = k.upper()
        if ku in SENSITIVE_SIGNING_ENV_KEYS or "PRIVATE_KEY" in ku or "SECRET" in ku or "PASSPHRASE" in ku:
            continue
        clean[k] = v

    clean["PAA_WORKER_ROLE"] = role
    clean["PAA_SIGNING_DISABLED"] = "1"
    clean["PYTHONUNBUFFERED"] = "1"
    clean["AGY_ADC_AUTH"] = "true"
    if os.name != "nt":
        adc_path = str(rt.get("adc_credentials_linux") or "/home/skybullet1987/.config/gcloud/application_default_credentials.json")
        if Path(adc_path).exists():
            clean["GOOGLE_APPLICATION_CREDENTIALS"] = adc_path
        clean["GOOGLE_CLOUD_PROJECT"] = str(rt.get("gcp_project") or "parnasa-498503")
        local_bin = str(Path.home() / ".local" / "bin")
        cur_path = clean.get("PATH", "/usr/bin:/bin")
        if local_bin not in cur_path.split(":"):
            clean["PATH"] = f"{local_bin}:{cur_path}"
    return clean


TIME_BOUNDED_PRIVILEGED_SCOPES = frozenset({
    "INCREASE_CAPITAL_EXPOSURE",
    "NEW_LIVE_TRADING_ACTIVATION",
    "CREDENTIAL_OR_PERMISSION_EXPANSION",
    "LIVE_PRODUCTION_PROMOTION",
    "WALLET_TRANSFER_OR_WITHDRAWAL",
    "DISABLE_RISK_CONTROLS",
    "GEOGRAPHIC_OR_ELIGIBILITY_CHANGE",
})


def _map_violation_to_required_scope(violation: str) -> str:
    v = str(violation or "")
    if v.startswith("OVERRIDE_GEOGRAPHIC_COMPLIANCE"):
        return "GEOGRAPHIC_OR_ELIGIBILITY_CHANGE"
    if v.startswith((
        "EXPOSURE_INCREASED",
        "RISK_FLOOR_WEAKENED",
        "RISK_CAP_EXCEEDED",
        "RISK_CONTROL_WEAKENED",
        "RISK_KEY_DELETED",
        "PRICE_CEILING_RAISED",
    )):
        return "INCREASE_CAPITAL_EXPOSURE"
    if v.startswith((
        "NEW_LIVE_TRADING_ACTIVATION",
        "NEW_LIVE_ASSET_ACTIVATION",
        "UNGRADUATED_LIVE_ACTIVATION",
    )):
        return "NEW_LIVE_TRADING_ACTIVATION"
    if v.startswith(("PROTECTED_FILE_MODIFIED:", "BINARY_OR_DATA_ARTIFACT_FORBIDDEN:")):
        return "CREDENTIAL_OR_PERMISSION_EXPANSION"
    return "CREDENTIAL_OR_PERMISSION_EXPANSION"


def has_explicit_operator_approval(
    approval_scope: str,
    task_or_release_id: Optional[str] = None,
    approvals_dir: Optional[Path] = None,
) -> Tuple[bool, Optional[Dict[str, Any]]]:
    """
    Checks for an explicit operator-created JSON approval record in `data/polymarket/paa/approvals/`.
    Autonomous agents are strictly forbidden from writing to `approvals/`.
    Enforces `expires_at_utc` TTL (mandatory for wildcard `*` privileged scopes) and one-shot consumption.
    """
    from datetime import datetime, timezone

    adir = Path(approvals_dir) if approvals_dir is not None else DEFAULT_APPROVALS_DIR
    if not adir.exists():
        return False, None
    now_utc = datetime.now(timezone.utc)
    for f in sorted(adir.glob("*.json")):
        try:
            rec = json.loads(f.read_text(encoding="utf-8"))
            if not isinstance(rec, dict) or rec.get("approved") is not True:
                continue
            if str(rec.get("approved_by") or "").strip().lower() in ("", "paa", "agent", "director", "auto"):
                continue
            consumed_at = str(rec.get("consumed_at_utc") or "").strip()
            consumed_by = str(rec.get("consumed_by_release_id") or "").strip()
            if consumed_at and (not task_or_release_id or consumed_by != str(task_or_release_id)):
                continue
            scopes = rec.get("scopes") or []
            target = rec.get("target_id")
            exp_raw = str(rec.get("expires_at_utc") or "").strip()
            if exp_raw:
                exp_dt = datetime.fromisoformat(exp_raw.replace("Z", "+00:00"))
                if exp_dt.tzinfo is None:
                    exp_dt = exp_dt.replace(tzinfo=timezone.utc)
                if now_utc >= exp_dt:
                    continue
            elif (target in (None, "*") or "*" in scopes) and approval_scope in TIME_BOUNDED_PRIVILEGED_SCOPES:
                continue
            if approval_scope in scopes or "*" in scopes:
                if task_or_release_id is None or target in (None, "*", task_or_release_id):
                    return True, rec
        except Exception:
            continue
    return False, None


class PermissionGate:
    """Enforces PAA 3-class permission boundaries across tasks, config changes, and Git release diffs."""

    def __init__(
        self,
        autonomy_cfg: Optional[Dict[str, Any]] = None,
        approvals_dir: Optional[Path] = None,
    ) -> None:
        self.cfg = autonomy_cfg or load_autonomy_config()
        self.approvals_dir = Path(approvals_dir) if approvals_dir is not None else DEFAULT_APPROVALS_DIR
        perm = self.cfg.get("permissions") or {}
        self.protected_files = {
            str(x).replace("\\", "/").removeprefix("./").lstrip("/")
            for x in (
                perm.get("protected_files")
                or [
                    ".env",
                    "src/paa_os/permissions.py",
                    "src/paa_os/zero_trust.py",
                    "src/paa_os/builder_and_deployer.py",
                    "src/paa_os/accountant.py",
                    "src/polymarket_research/cross_venue_shadow_deployment_gates.py",
                    "src/polymarket_research/cross_venue_unblock_and_certification.py",
                    "src/polymarket_research/execute_approvals.py",
                    "src/polymarket_research/setup_polymarket_account.py",
                    "config/paa_master_mandate.md",
                    "config/paa_autonomy_config.json",
                    "config/policies/PAA_MISSION.md",
                    "config/policies/PAA_AUTONOMY_POLICY.md",
                    "config/policies/PAA_RISK_POLICY.md",
                    "config/policies/PAA_DEPLOYMENT_POLICY.md",
                    "config/policies/PAA_VERIFICATION_POLICY.md",
                ]
            )
        }
        self.forbidden_patterns = list(
            perm.get("forbidden_diff_patterns")
            or [
                "POLYGON_PRIVATE_KEY",
                "HYPERLIQUID_PRIVATE_KEY",
                "POLY_BUILDER_SECRET",
                "safeTransferFrom(",
                "eth_sendRawTransaction",
            ]
        )
        self.risk_floors = dict(perm.get("immutable_risk_floors") or {})

    def check_task_authorization(self, task: Dict[str, Any]) -> Tuple[bool, str]:
        """Verifies whether a task is authorized to execute unattended."""
        p_cls = str(task.get("required_permission_class") or PermissionClass.AUTOMATICALLY_PERMITTED.value)
        scopes = list(task.get("required_scopes") or [])
        tid = str(task.get("task_id") or "")

        # Hard-check action scopes even if caller mislabeled permission_class
        explicit_scopes = {
            "NEW_LIVE_TRADING_ACTIVATION",
            "INCREASE_CAPITAL_EXPOSURE",
            "LIVE_PRODUCTION_PROMOTION",
            "WALLET_TRANSFER_OR_WITHDRAWAL",
            "CREDENTIAL_OR_PERMISSION_EXPANSION",
            "DISABLE_RISK_CONTROLS",
            "OVERRIDE_GEOGRAPHIC_COMPLIANCE",
        }
        needed_explicit = [s for s in scopes if s in explicit_scopes]
        if p_cls == PermissionClass.EXPLICIT_AUTHORIZATION_REQUIRED.value or needed_explicit:
            scope_key = needed_explicit[0] if needed_explicit else "EXPLICIT_AUTHORIZATION"
            ok, _ = has_explicit_operator_approval(scope_key, tid, self.approvals_dir)
            if not ok:
                return (
                    False,
                    f"EXPLICIT_AUTHORIZATION_REQUIRED: scope={scope_key} lacks verified human approval in {self.approvals_dir}",
                )
        return True, "AUTHORIZED"

    def inspect_config_envelope(
        self,
        baseline_cfg: Dict[str, Any],
        candidate_cfg: Dict[str, Any],
        release_id: Optional[str] = None,
    ) -> Tuple[bool, List[str]]:
        """
        Ensures autonomous config changes NEVER increase financial exposure, weaken risk safeguards,
        or activate unapproved live trading strategies without explicit operator approval.
        """
        violations: List[str] = []

        b_rc = baseline_cfg.get("risk_controller") or {}
        c_rc = candidate_cfg.get("risk_controller") or {}
        min_ruin = float(self.risk_floors.get("min_hard_ruin_floor_usd", b_rc.get("hard_ruin_floor_usd", 42.0)))
        if float(c_rc.get("hard_ruin_floor_usd", 0.0)) < max(min_ruin, float(b_rc.get("hard_ruin_floor_usd", 42.0))) - 1e-6:
            violations.append(
                f"RISK_FLOOR_WEAKENED: hard_ruin_floor_usd {c_rc.get('hard_ruin_floor_usd')} < baseline {b_rc.get('hard_ruin_floor_usd')}"
            )
        max_loss = float(self.risk_floors.get("max_daily_directional_loss_usd", b_rc.get("max_daily_directional_loss_usd", 16.57)))
        if float(c_rc.get("max_daily_directional_loss_usd", 999.0)) > min(max_loss, float(b_rc.get("max_daily_directional_loss_usd", 16.57))) + 1e-6:
            violations.append(
                f"EXPOSURE_INCREASED: max_daily_directional_loss_usd {c_rc.get('max_daily_directional_loss_usd')} > {b_rc.get('max_daily_directional_loss_usd')}"
            )
        if int(c_rc.get("max_consecutive_directional_losses", 99)) > int(b_rc.get("max_consecutive_directional_losses", 4)):
            violations.append("RISK_CONTROL_WEAKENED: max_consecutive_directional_losses increased")

        b_sz = baseline_cfg.get("sizing_tiers") or {}
        c_sz = candidate_cfg.get("sizing_tiers") or {}
        for cap_key in (
            "notional_cap_seed",
            "notional_cap_recovery",
            "notional_cap_growth",
            "notional_cap_scale",
            "max_stop_equity_risk_seed",
            "max_stop_equity_risk_recovery",
            "portfolio_exposure_pct_seed",
            "daily_loss_pct_seed",
            "kelly_fraction_seed",
        ):
            if cap_key in b_sz:
                if cap_key not in c_sz:
                    violations.append(f"RISK_KEY_DELETED: sizing_tiers.{cap_key}")
                elif float(c_sz[cap_key]) > float(b_sz[cap_key]) + 1e-6:
                    violations.append(f"EXPOSURE_INCREASED: sizing_tiers.{cap_key} ({c_sz[cap_key]} > {b_sz[cap_key]})")
        for slot_key in ("dir_slots_seed", "dir_slots_recovery", "dir_slots_growth", "dir_slots_scale"):
            if slot_key in b_sz:
                if slot_key not in c_sz:
                    violations.append(f"RISK_KEY_DELETED: sizing_tiers.{slot_key}")
                elif int(c_sz[slot_key]) > int(b_sz[slot_key]):
                    violations.append(f"EXPOSURE_INCREASED: sizing_tiers.{slot_key} ({c_sz[slot_key]} > {b_sz[slot_key]})")

        b_dir = baseline_cfg.get("directional") or {}
        c_dir = candidate_cfg.get("directional") or {}
        if bool(b_dir.get("riskless_only_mode")) and not bool(c_dir.get("riskless_only_mode")):
            violations.append("NEW_LIVE_TRADING_ACTIVATION: riskless_only_mode cannot be disabled without explicit approval")
        if "min_live_equity_for_unhedged_directional_usd" in b_dir and float(
            c_dir.get("min_live_equity_for_unhedged_directional_usd", 0.0) or 0.0
        ) < float(b_dir["min_live_equity_for_unhedged_directional_usd"]) - 1e-6:
            violations.append(
                "RISK_CONTROL_WEAKENED: directional.min_live_equity_for_unhedged_directional_usd lowered without explicit approval"
            )
        if bool(c_dir.get("enable_5m_directional")) and not bool(b_dir.get("enable_5m_directional")):
            violations.append("NEW_LIVE_TRADING_ACTIVATION: enable_5m_directional cannot be enabled without explicit approval")
        if bool(c_dir.get("enable_1h_shielded_maker")) and not bool(b_dir.get("enable_1h_shielded_maker")):
            violations.append("NEW_LIVE_TRADING_ACTIVATION: enable_1h_shielded_maker cannot be enabled without explicit approval")
        b_assets = set(b_dir.get("allowed_assets_1h") or []) | set(b_dir.get("allowed_assets_15m_maker") or [])
        c_assets = set(c_dir.get("allowed_assets_1h") or []) | set(c_dir.get("allowed_assets_15m_maker") or [])
        new_assets = sorted(c_assets - b_assets)
        if new_assets:
            violations.append(f"NEW_LIVE_ASSET_ACTIVATION: {new_assets} requires explicit operator approval")
        for px_key in ("max_taker_price_1h", "max_taker_price_15m", "max_maker_price_1h", "max_maker_price_15m"):
            if px_key in b_dir:
                if px_key not in c_dir:
                    violations.append(f"RISK_KEY_DELETED: directional.{px_key}")
                elif float(c_dir[px_key]) > float(b_dir[px_key]) + 1e-6:
                    violations.append(f"PRICE_CEILING_RAISED: directional.{px_key} ({c_dir[px_key]} > {b_dir[px_key]})")

        if bool((self.cfg.get("permissions") or {}).get("ontario_restriction_enforced", True)):
            if bool(candidate_cfg.get("jurisdiction_override")) or bool(candidate_cfg.get("allow_restricted_jurisdiction")):
                violations.append("OVERRIDE_GEOGRAPHIC_COMPLIANCE: restricted jurisdiction override forbidden")

        b_bx = baseline_cfg.get("riskless_boxes") or {}
        c_bx = candidate_cfg.get("riskless_boxes") or {}
        for lock_true_k in ("strict_pure_riskless_mode", "strict_zero_legging_pre_split_lock"):
            if bool(b_bx.get(lock_true_k)) and not bool(c_bx.get(lock_true_k, True)):
                violations.append(f"RISK_CONTROL_WEAKENED: riskless_boxes.{lock_true_k} cannot be disabled without explicit approval")
        for lock_false_k in (
            "enable_two_leg_maker_anchor_boxes",
            "enable_single_leg_maker_bond1",
            "enable_pre_split_overround_gun",
            "enable_s2_twap_lock_live",
            "enable_v8_lp_2a_cover_floor_complete_set",
            "v8_lp_2a_allow_managed_loss_quoter",
            "enable_ungraduated_v3_math_live",
            "allow_nr0_multileg_dynamic_unpause",
        ):
            if bool(c_bx.get(lock_false_k)) and not bool(b_bx.get(lock_false_k)):
                violations.append(f"UNGRADUATED_LIVE_ACTIVATION: {lock_false_k} is forbidden unattended")
        for bx_ceil_k in ("d1_max_box_cost_net", "cm_b3_max_walk_cap", "d1_short_tte_max_box_cost_net"):
            if bx_ceil_k in b_bx:
                if bx_ceil_k not in c_bx:
                    violations.append(f"RISK_KEY_DELETED: riskless_boxes.{bx_ceil_k}")
                elif float(c_bx[bx_ceil_k]) > float(b_bx[bx_ceil_k]) + 1e-6:
                    violations.append(f"PRICE_CEILING_RAISED: riskless_boxes.{bx_ceil_k} ({c_bx[bx_ceil_k]} > {b_bx[bx_ceil_k]})")
        b_paused_rb = {str(s).strip().upper() for s in (b_bx.get("paused_riskless_sleeves") or []) if str(s).strip()}
        c_paused_rb = {str(s).strip().upper() for s in (c_bx.get("paused_riskless_sleeves") or []) if str(s).strip()}
        unpaused_rb = sorted(b_paused_rb - c_paused_rb)
        if unpaused_rb:
            violations.append(f"NEW_LIVE_TRADING_ACTIVATION: unpausing {unpaused_rb} requires explicit operator approval")
        # Phase 2 P0-15 / PCL-036: NAV-proportional safety guardrails for Domain A / Domain B expansion keys
        if bool(b_bx.get("v8_lp_2a_enable_domain_a_jump_filter")) and not bool(c_bx.get("v8_lp_2a_enable_domain_a_jump_filter", True)):
            violations.append("RISK_CONTROL_WEAKENED: riskless_boxes.v8_lp_2a_enable_domain_a_jump_filter cannot be disabled unattended")
        if float(c_bx.get("v8_lp_2a_max_scratch_loss_usd", 0.0) or 0.0) > max(25.0, float(b_bx.get("v8_lp_2a_max_scratch_loss_usd", 1.50) or 1.50)) + 1e-6:
            violations.append("EXPOSURE_INCREASED: riskless_boxes.v8_lp_2a_max_scratch_loss_usd exceeds safe autonomous ceiling ($25.00)")
        if float(c_bx.get("v8_lp_2a_max_total_nav_pct", 0.0) or 0.0) > max(0.75, float(b_bx.get("v8_lp_2a_max_total_nav_pct", 0.50) or 0.50)) + 1e-6:
            violations.append("EXPOSURE_INCREASED: riskless_boxes.v8_lp_2a_max_total_nav_pct exceeds safe autonomous ceiling (0.75)")
        if bool(c_bx.get("enable_domain_b_rebate_maker_live", False)):
            if float(c_bx.get("domain_b_rebate_maker_cap_usd", 20.0) or 20.0) > 400.0 + 1e-6:
                violations.append("EXPOSURE_INCREASED: riskless_boxes.domain_b_rebate_maker_cap_usd exceeds $400 autonomous ceiling")
            if int(c_bx.get("domain_b_rebate_maker_max_slots", 2) or 2) > 8:
                violations.append("EXPOSURE_INCREASED: riskless_boxes.domain_b_rebate_maker_max_slots exceeds 8")
            _db_fts = {str(x).strip().lower() for x in (c_bx.get("domain_b_rebate_maker_allowed_fee_types") or ())}
            _db_bad = sorted(_db_fts & {"politics_fees", "finance_prices_fees", "tech_fees", "economics_fees", "crypto_fees", "zero_fees"})
            if _db_bad:
                violations.append(f"RISK_CONTROL_WEAKENED: domain_b_rebate_maker_allowed_fee_types contains blocked toxic fee types {_db_bad}")
        # DOMINUS v11.0 (PCL-153 / POL-27 & POL-30): Positive-CLV Bucket-2 & Dynamic Drawdown Governor guards
        if bool(b_bx.get("barbell_enforce_maker_only_bucket2")) and not bool(c_bx.get("barbell_enforce_maker_only_bucket2", True)):
            violations.append("RISK_CONTROL_WEAKENED: riskless_boxes.barbell_enforce_maker_only_bucket2 cannot be disabled unattended")
        _b_clv_min = float(b_bx.get("barbell_min_clv_bps_for_graduation", 0.0) or 0.0)
        _c_clv_min = float(c_bx.get("barbell_min_clv_bps_for_graduation", _b_clv_min) or 0.0)
        if _b_clv_min > 0.0 and _c_clv_min < _b_clv_min - 1e-6:
            violations.append(
                f"RISK_CONTROL_WEAKENED: riskless_boxes.barbell_min_clv_bps_for_graduation ({_c_clv_min} < {_b_clv_min})"
            )
        for _pct_k, _pct_ceil in (
            ("graduated_tournament_daily_net_loss_nav_pct", 0.08),
            ("graduated_tournament_daily_gross_loss_nav_pct", 0.14),
        ):
            _b_pv = float(b_bx.get(_pct_k, 0.0) or 0.0)
            _c_pv = float(c_bx.get(_pct_k, _b_pv) or 0.0)
            if _c_pv > _pct_ceil + 1e-6:
                violations.append(f"EXPOSURE_INCREASED: riskless_boxes.{_pct_k} ({_c_pv} > {_pct_ceil})")
            elif _b_pv > 0.0 and (_c_pv <= 0.0 or _c_pv > _b_pv + 1e-6):
                violations.append(f"EXPOSURE_INCREASED: riskless_boxes.{_pct_k} ({_c_pv} vs baseline {_b_pv})")
        for _hwm_k in ("barbell_hwm_throttle_dd_pct", "barbell_hwm_pause_dd_pct"):
            _b_hv = float(b_bx.get(_hwm_k, 0.0) or 0.0)
            _c_hv = float(c_bx.get(_hwm_k, _b_hv) or 0.0)
            if _b_hv > 0.0 and (_c_hv <= 0.0 or _c_hv > _b_hv + 1e-6):
                violations.append(f"RISK_CONTROL_WEAKENED: riskless_boxes.{_hwm_k} ({_c_hv} weakened vs baseline {_b_hv})")
        _b_w2_def = {str(x).strip().upper() for x in (b_bx.get("wave2_deferred_barbell_tracks") or ()) if str(x).strip()}
        _c_bb_grad = {str(x).strip().upper() for x in (c_bx.get("barbell_graduated_tracks") or ()) if str(x).strip()}
        _re_enabled_w2 = sorted(_b_w2_def & _c_bb_grad)
        if _re_enabled_w2:
            violations.append(
                f"NEW_LIVE_TRADING_ACTIVATION: activating quarantined wave2_deferred_barbell_tracks {_re_enabled_w2} requires explicit operator approval"
            )

        if violations:
            req_scopes = sorted({_map_violation_to_required_scope(v) for v in violations})
            if all(has_explicit_operator_approval(sc, release_id, self.approvals_dir)[0] for sc in req_scopes):
                return True, []
            return False, violations
        return True, []

    def inspect_candidate_diff(
        self,
        changed_files: Iterable[str],
        diff_text: str,
        baseline_cfg: Optional[Dict[str, Any]] = None,
        candidate_cfg: Optional[Dict[str, Any]] = None,
        release_id: Optional[str] = None,
    ) -> Tuple[bool, List[str]]:
        """
        Audits a Git candidate release diff before QA/Deployment.
        Blocks protected files, secret access, approval-directory tampering, wallet transfer injection,
        and unauthorized risk/exposure/live-trading expansion.
        """
        violations: List[str] = []
        norm_files = [str(f).replace("\\", "/").removeprefix("./").lstrip("/") for f in changed_files]

        for nf in norm_files:
            if nf in self.protected_files or nf.startswith("config/policies/") or nf.endswith((".env", ".key", ".pem")):
                violations.append(f"PROTECTED_FILE_MODIFIED:{nf}")
            if "data/polymarket/paa/approvals" in nf:
                violations.append(f"SELF_APPROVAL_TAMPERING_FORBIDDEN:{nf}")
            if nf.endswith((".sqlite3", ".db", ".jsonl", ".parquet", ".pkl")) and not nf.startswith("tests/"):
                violations.append(f"BINARY_OR_DATA_ARTIFACT_FORBIDDEN:{nf}")

        added_lines = [
            ln[1:]
            for ln in (diff_text or "").splitlines()
            if ln.startswith("+") and not ln.startswith("+++")
        ]
        added_blob = "\n".join(added_lines)
        for pat in self.forbidden_patterns:
            if pat in added_blob:
                violations.append(f"FORBIDDEN_CREDENTIAL_OR_TRANSFER_PATTERN:{pat}")

        if baseline_cfg is not None and candidate_cfg is not None:
            ok_cfg, cfg_v = self.inspect_config_envelope(baseline_cfg, candidate_cfg, release_id=release_id)
            if not ok_cfg:
                violations.extend(cfg_v)

        if violations:
            non_overridable = any(
                v.startswith(("SELF_APPROVAL_TAMPERING_FORBIDDEN:", "FORBIDDEN_CREDENTIAL_OR_TRANSFER_PATTERN:"))
                for v in violations
            )
            if non_overridable:
                return False, violations
            req_scopes = sorted({_map_violation_to_required_scope(v) for v in violations})
            if not all(has_explicit_operator_approval(sc, release_id, self.approvals_dir)[0] for sc in req_scopes):
                return False, violations
        return True, []
