"""Legging-risk execution state machine with atomic JSON persistence (F-13)."""

from __future__ import annotations

import json
import os
import time
from enum import Enum
from pathlib import Path
from typing import Any, Mapping, Optional

from src.hyperliquid_rv.locks import CrossPlatformFileLock


class PairExecutionState(str, Enum):
    """Explicit lifecycle states for 2-leg/multi-leg pair execution and imbalance recovery."""

    INIT = "INIT"
    LEG1_SUBMITTED = "LEG1_SUBMITTED"
    LEG1_FILLED = "LEG1_FILLED"
    HEDGING = "HEDGING"
    HEDGED = "HEDGED"
    EXITING = "EXITING"
    FLAT = "FLAT"
    IMBALANCED = "IMBALANCED"
    UNWINDING = "UNWINDING"
    FAILED = "FAILED"


class InvalidStateTransitionError(ValueError):
    """Raised when an illegal PairExecutionState transition is attempted."""


_VALID_TRANSITIONS: dict[PairExecutionState, frozenset[PairExecutionState]] = {
    PairExecutionState.INIT: frozenset(
        {PairExecutionState.LEG1_SUBMITTED, PairExecutionState.FAILED, PairExecutionState.FLAT}
    ),
    PairExecutionState.LEG1_SUBMITTED: frozenset(
        {
            PairExecutionState.LEG1_FILLED,
            PairExecutionState.IMBALANCED,
            PairExecutionState.FAILED,
            PairExecutionState.FLAT,
        }
    ),
    PairExecutionState.LEG1_FILLED: frozenset(
        {
            PairExecutionState.HEDGING,
            PairExecutionState.IMBALANCED,
            PairExecutionState.UNWINDING,
            PairExecutionState.FAILED,
        }
    ),
    PairExecutionState.HEDGING: frozenset(
        {
            PairExecutionState.HEDGED,
            PairExecutionState.IMBALANCED,
            PairExecutionState.UNWINDING,
            PairExecutionState.FAILED,
        }
    ),
    PairExecutionState.HEDGED: frozenset(
        {
            PairExecutionState.EXITING,
            PairExecutionState.IMBALANCED,
            PairExecutionState.UNWINDING,
        }
    ),
    PairExecutionState.EXITING: frozenset(
        {
            PairExecutionState.FLAT,
            PairExecutionState.IMBALANCED,
            PairExecutionState.UNWINDING,
            PairExecutionState.FAILED,
        }
    ),
    PairExecutionState.IMBALANCED: frozenset(
        {
            PairExecutionState.UNWINDING,
            PairExecutionState.HEDGED,
            PairExecutionState.FAILED,
            PairExecutionState.FLAT,
        }
    ),
    PairExecutionState.UNWINDING: frozenset(
        {PairExecutionState.FLAT, PairExecutionState.FAILED}
    ),
    PairExecutionState.FAILED: frozenset(
        {PairExecutionState.UNWINDING, PairExecutionState.FLAT}
    ),
    PairExecutionState.FLAT: frozenset(),
}


class PairExecutionStateMachine:
    """Deterministic pair execution state machine with crash-safe JSON serialization."""

    def __init__(
        self,
        thesis_id: str,
        pair_id: str,
        *,
        legs: tuple[str, ...] = (),
        target_sizes: tuple[float, ...] = (),
        initial_state: PairExecutionState = PairExecutionState.INIT,
    ) -> None:
        self.thesis_id: str = str(thesis_id)
        self.pair_id: str = str(pair_id)
        self.legs: tuple[str, ...] = tuple(str(x) for x in legs)
        self.target_sizes: tuple[float, ...] = tuple(float(x) for x in target_sizes)
        self.state: PairExecutionState = PairExecutionState(initial_state)
        self.transitions: list[PairExecutionState] = [self.state]

        self.leg1_cloid: Optional[str] = None
        self.leg2_cloid: Optional[str] = None
        self.unwind_cloid: Optional[str] = None
        self.exit_cloids: list[str] = []
        self.leg1_coin: str = self.legs[0] if len(self.legs) > 0 else ""
        self.leg2_coin: str = self.legs[1] if len(self.legs) > 1 else ""
        self.leg1_target_sz: float = self.target_sizes[0] if len(self.target_sizes) > 0 else 0.0
        self.leg2_target_sz: float = self.target_sizes[1] if len(self.target_sizes) > 1 else 0.0
        self.leg1_filled_sz: float = 0.0
        self.leg2_filled_sz: float = 0.0
        self.leg1_avg_px: float = 0.0
        self.leg2_avg_px: float = 0.0
        self.leg1_oid: Optional[int] = None
        self.leg2_oid: Optional[int] = None
        self.last_error: str = ""
        self.updated_ts_ms: int = int(time.time() * 1000)

    def _transition(self, target: PairExecutionState) -> PairExecutionState:
        allowed = _VALID_TRANSITIONS.get(self.state, frozenset())
        if target not in allowed:
            raise InvalidStateTransitionError(
                f"Illegal transition {self.state.value} -> {target.value} for thesis={self.thesis_id}"
            )
        self.state = target
        self.transitions.append(target)
        self.updated_ts_ms = int(time.time() * 1000)
        return self.state

    def on_leg1_submitted(
        self,
        cloid: str,
        *,
        coin: str = "",
        target_sz: float = 0.0,
    ) -> PairExecutionState:
        if coin:
            self.leg1_coin = str(coin)
        if target_sz != 0.0:
            self.leg1_target_sz = float(target_sz)
        self.leg1_cloid = str(cloid)
        return self._transition(PairExecutionState.LEG1_SUBMITTED)

    def on_leg1_filled(
        self,
        filled_sz: float,
        *,
        avg_px: float = 0.0,
        oid: Optional[int] = None,
    ) -> PairExecutionState:
        self.leg1_filled_sz = float(filled_sz)
        if avg_px > 0.0:
            self.leg1_avg_px = float(avg_px)
        if oid is not None:
            self.leg1_oid = int(oid)
        return self._transition(PairExecutionState.LEG1_FILLED)

    def on_hedging_submitted(
        self,
        cloid: str,
        *,
        coin: str = "",
        target_sz: float = 0.0,
    ) -> PairExecutionState:
        if coin:
            self.leg2_coin = str(coin)
        if target_sz != 0.0:
            self.leg2_target_sz = float(target_sz)
        self.leg2_cloid = str(cloid)
        return self._transition(PairExecutionState.HEDGING)

    def on_hedged(
        self,
        filled_sz: float = 0.0,
        *,
        avg_px: float = 0.0,
        oid: Optional[int] = None,
    ) -> PairExecutionState:
        self.leg2_filled_sz = float(filled_sz)
        if avg_px > 0.0:
            self.leg2_avg_px = float(avg_px)
        if oid is not None:
            self.leg2_oid = int(oid)
        return self._transition(PairExecutionState.HEDGED)

    def on_exiting(self, *, cloid: Optional[str] = None) -> PairExecutionState:
        if cloid:
            self.exit_cloids.append(str(cloid))
        return self._transition(PairExecutionState.EXITING)

    def on_imbalanced(self, reason: str = "") -> PairExecutionState:
        if reason:
            self.last_error = str(reason)
        return self._transition(PairExecutionState.IMBALANCED)

    def on_unwinding(self, *, cloid: Optional[str] = None) -> PairExecutionState:
        if cloid:
            self.unwind_cloid = str(cloid)
        return self._transition(PairExecutionState.UNWINDING)

    def on_flat(self) -> PairExecutionState:
        return self._transition(PairExecutionState.FLAT)

    def on_failed(self, reason: str = "") -> PairExecutionState:
        if reason:
            self.last_error = str(reason)
        return self._transition(PairExecutionState.FAILED)

    def to_dict(self) -> dict[str, Any]:
        return {
            "thesis_id": self.thesis_id,
            "pair_id": self.pair_id,
            "legs": list(self.legs),
            "target_sizes": list(self.target_sizes),
            "state": self.state.value,
            "transitions": [s.value for s in self.transitions],
            "leg1_cloid": self.leg1_cloid,
            "leg2_cloid": self.leg2_cloid,
            "unwind_cloid": self.unwind_cloid,
            "exit_cloids": list(self.exit_cloids),
            "leg1_coin": self.leg1_coin,
            "leg2_coin": self.leg2_coin,
            "leg1_target_sz": self.leg1_target_sz,
            "leg2_target_sz": self.leg2_target_sz,
            "leg1_filled_sz": self.leg1_filled_sz,
            "leg2_filled_sz": self.leg2_filled_sz,
            "leg1_avg_px": self.leg1_avg_px,
            "leg2_avg_px": self.leg2_avg_px,
            "leg1_oid": self.leg1_oid,
            "leg2_oid": self.leg2_oid,
            "last_error": self.last_error,
            "updated_ts_ms": self.updated_ts_ms,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> PairExecutionStateMachine:
        sm = cls(
            thesis_id=str(data["thesis_id"]),
            pair_id=str(data["pair_id"]),
            legs=tuple(str(x) for x in data.get("legs", ())),
            target_sizes=tuple(float(x) for x in data.get("target_sizes", ())),
            initial_state=PairExecutionState(str(data.get("state", "INIT"))),
        )
        raw_trans = data.get("transitions") or [sm.state.value]
        sm.transitions = [PairExecutionState(str(s)) for s in raw_trans]
        sm.leg1_cloid = data.get("leg1_cloid")
        sm.leg2_cloid = data.get("leg2_cloid")
        sm.unwind_cloid = data.get("unwind_cloid")
        sm.exit_cloids = [str(c) for c in (data.get("exit_cloids") or [])]
        sm.leg1_coin = str(data.get("leg1_coin", sm.leg1_coin))
        sm.leg2_coin = str(data.get("leg2_coin", sm.leg2_coin))
        sm.leg1_target_sz = float(data.get("leg1_target_sz", sm.leg1_target_sz))
        sm.leg2_target_sz = float(data.get("leg2_target_sz", sm.leg2_target_sz))
        sm.leg1_filled_sz = float(data.get("leg1_filled_sz", 0.0))
        sm.leg2_filled_sz = float(data.get("leg2_filled_sz", 0.0))
        sm.leg1_avg_px = float(data.get("leg1_avg_px", 0.0))
        sm.leg2_avg_px = float(data.get("leg2_avg_px", 0.0))
        sm.leg1_oid = int(data["leg1_oid"]) if data.get("leg1_oid") is not None else None
        sm.leg2_oid = int(data["leg2_oid"]) if data.get("leg2_oid") is not None else None
        sm.last_error = str(data.get("last_error", ""))
        sm.updated_ts_ms = int(data.get("updated_ts_ms", sm.updated_ts_ms))
        return sm

    def save_atomic(self, state_path: Path | str) -> Path:
        path = Path(state_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        lock = CrossPlatformFileLock(path.with_suffix(path.suffix + ".lock"), blocking=True, timeout_sec=5.0)
        payload = json.dumps(self.to_dict(), sort_keys=True, indent=2, allow_nan=False).encode("utf-8")
        tmp_path = path.with_name(f".{path.name}.tmp.{os.getpid()}")
        with lock:
            with open(tmp_path, "wb") as fh:
                fh.write(payload)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp_path, path)
        return path

    @classmethod
    def load_from_file(cls, state_path: Path | str) -> PairExecutionStateMachine:
        path = Path(state_path)
        lock = CrossPlatformFileLock(path.with_suffix(path.suffix + ".lock"), blocking=True, timeout_sec=5.0)
        with lock:
            raw = json.loads(path.read_text(encoding="utf-8"))
        return cls.from_dict(raw)


__all__ = [
    "InvalidStateTransitionError",
    "PairExecutionState",
    "PairExecutionStateMachine",
]
