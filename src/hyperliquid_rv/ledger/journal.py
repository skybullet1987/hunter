"""Append-only SHA-256 hash-chained JSONL event journal (F-14)."""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
from pathlib import Path
from typing import Any, Mapping, Optional

from src.hyperliquid_rv.locks import CrossPlatformFileLock

GENESIS_HASH: str = "0" * 64
_REQUIRED_KEYS: frozenset[str] = frozenset(
    {"seq", "ts_ms", "type", "payload", "prev_hash", "entry_hash"}
)


def _compute_entry_hash(
    seq: int,
    ts_ms: int,
    event_type: str,
    payload: Mapping[str, Any],
    prev_hash: str,
) -> str:
    body = {
        "seq": int(seq),
        "ts_ms": int(ts_ms),
        "type": str(event_type),
        "payload": dict(payload),
        "prev_hash": str(prev_hash),
    }
    raw = json.dumps(
        body,
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


class EventJournal:
    """Thread-safe, cross-platform locked, SHA-256 hash-chained JSONL journal."""

    def __init__(self, journal_path: Path | str) -> None:
        self.path: Path = Path(journal_path)
        self._thread_lock: threading.RLock = threading.RLock()
        self.lock: CrossPlatformFileLock = CrossPlatformFileLock(
            self.path.with_suffix(self.path.suffix + ".lock"),
            blocking=True,
            timeout_sec=5.0,
        )

    def _scan_unlocked(self) -> tuple[int, str, list[dict[str, Any]]]:
        if not self.path.exists():
            return 0, GENESIS_HASH, []
        raw_text = self.path.read_text(encoding="utf-8")
        if not raw_text:
            return 0, GENESIS_HASH, []
        if not raw_text.endswith("\n"):
            raise ValueError(f"Truncated or unterminated JSONL tail in {self.path}")

        lines = raw_text.splitlines()
        events: list[dict[str, Any]] = []
        expected_seq = 1
        expected_prev = GENESIS_HASH

        for idx, line in enumerate(lines, start=1):
            if not line.strip():
                raise ValueError(f"Empty/corrupt line at line {idx} in {self.path}")
            try:
                rec = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"Invalid JSON at line {idx} in {self.path}: {exc}") from exc
            if not isinstance(rec, dict) or not _REQUIRED_KEYS.issubset(rec.keys()):
                raise ValueError(f"Missing required journal keys at line {idx} in {self.path}")
            if int(rec["seq"]) != expected_seq:
                raise ValueError(
                    f"Sequence mismatch at line {idx}: got {rec['seq']}, expected {expected_seq}"
                )
            if str(rec["prev_hash"]) != expected_prev:
                raise ValueError(
                    f"prev_hash mismatch at seq={expected_seq} in {self.path}"
                )
            if not isinstance(rec["payload"], Mapping):
                raise ValueError(f"Invalid payload type at seq={expected_seq} in {self.path}")
            expected_hash = _compute_entry_hash(
                seq=int(rec["seq"]),
                ts_ms=int(rec["ts_ms"]),
                event_type=str(rec["type"]),
                payload=rec["payload"],
                prev_hash=str(rec["prev_hash"]),
            )
            if str(rec["entry_hash"]) != expected_hash:
                raise ValueError(
                    f"SHA-256 entry_hash mismatch at seq={expected_seq} in {self.path}"
                )
            events.append(rec)
            expected_seq += 1
            expected_prev = expected_hash

        return len(events), expected_prev, events

    def append(
        self,
        event_or_type: Mapping[str, Any] | str,
        payload: Optional[Mapping[str, Any]] = None,
        *,
        ts_ms: Optional[int] = None,
    ) -> dict[str, Any]:
        """Append a single event to the hash-chained journal (accepts dict OR (type, payload))."""
        if isinstance(event_or_type, Mapping) and payload is None:
            event_type = str(event_or_type.get("type", "EVENT"))
            eff_ts = (
                int(event_or_type["ts_ms"])
                if event_or_type.get("ts_ms") is not None
                else (int(ts_ms) if ts_ms is not None else int(time.time() * 1000))
            )
            payload_dict = {
                str(k): v
                for k, v in event_or_type.items()
                if k not in ("type", "seq", "ts_ms", "prev_hash", "entry_hash")
            }
        elif isinstance(event_or_type, str):
            event_type = str(event_or_type)
            payload_dict = dict(payload or {})
            raw_ts = payload_dict.pop("ts_ms", None) if ts_ms is None else ts_ms
            eff_ts = int(raw_ts) if raw_ts is not None else int(time.time() * 1000)
        else:
            raise TypeError("append() expects either a mapping or (event_type: str, payload: Mapping)")

        with self._thread_lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.lock:
                last_seq, prev_hash, _ = self._scan_unlocked()
                next_seq = last_seq + 1
                entry_hash = _compute_entry_hash(
                    seq=next_seq,
                    ts_ms=eff_ts,
                    event_type=event_type,
                    payload=payload_dict,
                    prev_hash=prev_hash,
                )
                record = {
                    "seq": next_seq,
                    "ts_ms": eff_ts,
                    "type": event_type,
                    "payload": payload_dict,
                    "prev_hash": prev_hash,
                    "entry_hash": entry_hash,
                }
                line = json.dumps(
                    record,
                    sort_keys=True,
                    separators=(",", ":"),
                    ensure_ascii=False,
                    allow_nan=False,
                ) + "\n"
                with open(self.path, "a", encoding="utf-8") as fh:
                    fh.write(line)
                    fh.flush()
                    os.fsync(fh.fileno())
                return record

    def verify_chain(self, *, raise_on_error: bool = False) -> bool:
        """Verify SHA-256 hash chain integrity across every record in the journal."""
        with self._thread_lock, self.lock:
            try:
                self._scan_unlocked()
                return True
            except ValueError:
                if raise_on_error:
                    raise
                return False

    def read_events(self) -> list[dict[str, Any]]:
        """Verify chain integrity and return all parsed journal records."""
        with self._thread_lock, self.lock:
            _, _, events = self._scan_unlocked()
            return events

    def head_hash(self) -> str:
        """Return the current head SHA-256 hash (or GENESIS_HASH if empty)."""
        with self._thread_lock, self.lock:
            _, head, _ = self._scan_unlocked()
            return head


HashChainedJournal = EventJournal


def verify_journal_chain(
    journal_path: Path | str,
    *,
    raise_on_error: bool = False,
) -> bool:
    """Verify SHA-256 hash chain integrity for a JSONL journal file."""
    return EventJournal(journal_path).verify_chain(raise_on_error=raise_on_error)


verify_chain = verify_journal_chain

__all__ = [
    "GENESIS_HASH",
    "EventJournal",
    "HashChainedJournal",
    "verify_chain",
    "verify_journal_chain",
]
