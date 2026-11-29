"""Cross-platform advisory file locking for Hyperliquid RV components.

Uses Windows ``msvcrt.locking`` at byte offset 0 and POSIX ``fcntl.flock``
without top-level Unix-only imports or lockfile unlinking races.
"""

from __future__ import annotations

import errno
import os
import threading
import time
from pathlib import Path
from typing import Any


class FileLockBusyError(OSError):
    """Raised when a non-blocking or timed-out lock acquisition fails."""


class CrossPlatformFileLock:
    """Advisory exclusive file lock safe across Windows and POSIX."""

    def __init__(
        self,
        lock_path: Path | str,
        *,
        blocking: bool = False,
        timeout_sec: float = 0.0,
        poll_interval_sec: float = 0.02,
    ) -> None:
        self.lock_path = Path(lock_path)
        self.blocking = bool(blocking)
        self.timeout_sec = max(0.0, float(timeout_sec))
        self.poll_interval_sec = max(0.001, float(poll_interval_sec))
        self._thread_lock = threading.RLock()
        self._cond = threading.Condition(self._thread_lock)
        self._fd: int | None = None
        self._locked: bool = False
        self._owner_thread_id: int | None = None
        self._lock_depth: int = 0
        self._acquiring: bool = False

    def is_locked(self) -> bool:
        """Return whether this lock instance currently holds the OS file lock."""
        with self._cond:
            return self._locked and self._fd is not None

    @staticmethod
    def _try_lock_fd(fd: int) -> None:
        if os.name == "nt":
            import msvcrt

            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)

    @staticmethod
    def _unlock_fd(fd: int) -> None:
        if os.name == "nt":
            import msvcrt

            os.lseek(fd, 0, os.SEEK_SET)
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(fd, fcntl.LOCK_UN)

    def acquire(self) -> None:
        """Acquire the exclusive OS file lock, raising FileLockBusyError if held."""
        tid = threading.get_ident()
        deadline = time.monotonic() + self.timeout_sec
        with self._cond:
            if self._locked and self._fd is not None and self._owner_thread_id == tid:
                self._lock_depth += 1
                return
            while self._locked or self._acquiring:
                if not self.blocking:
                    raise FileLockBusyError(f"Lock held: {self.lock_path}")
                remaining = deadline - time.monotonic()
                if remaining <= 0.0:
                    raise FileLockBusyError(f"Lock held: {self.lock_path}")
                self._cond.wait(timeout=remaining)
            self._acquiring = True

        fd: int | None = None
        acquired = False
        try:
            self.lock_path.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(str(self.lock_path), os.O_CREAT | os.O_RDWR)
            while True:
                try:
                    self._try_lock_fd(fd)
                    acquired = True
                    break
                except (BlockingIOError, PermissionError, OSError) as exc:
                    busy_errnos = {
                        errno.EACCES,
                        errno.EAGAIN,
                        errno.EDEADLK,
                        getattr(errno, "EWOULDBLOCK", errno.EAGAIN),
                        13,
                        33,
                        36,
                    }
                    if exc.errno not in busy_errnos and not isinstance(
                        exc, (BlockingIOError, PermissionError)
                    ):
                        raise
                    if self.blocking and time.monotonic() < deadline:
                        time.sleep(self.poll_interval_sec)
                        continue
                    raise FileLockBusyError(f"Lock held: {self.lock_path}") from exc

            # Write PID metadata ONLY after OS lock acquisition succeeds.
            os.ftruncate(fd, 0)
            os.lseek(fd, 0, os.SEEK_SET)
            os.write(fd, f"{os.getpid()}\n".encode("ascii"))

            with self._cond:
                self._fd = fd
                self._locked = True
                self._owner_thread_id = tid
                self._lock_depth = 1
                self._acquiring = False
                self._cond.notify_all()
        except Exception:
            if acquired and fd is not None:
                try:
                    self._unlock_fd(fd)
                except OSError:
                    pass
            if fd is not None:
                try:
                    os.close(fd)
                except OSError:
                    pass
            with self._cond:
                self._acquiring = False
                self._cond.notify_all()
            raise

    def release(self) -> None:
        """Release the OS file lock idempotently without unlinking the lockfile."""
        tid = threading.get_ident()
        with self._cond:
            if self._fd is None:
                return
            if self._owner_thread_id == tid and self._lock_depth > 1:
                self._lock_depth -= 1
                return

            fd = self._fd
            was_locked = self._locked
            self._fd = None
            self._locked = False
            self._owner_thread_id = None
            self._lock_depth = 0
            try:
                if was_locked:
                    try:
                        self._unlock_fd(fd)
                    except OSError:
                        pass
            finally:
                try:
                    os.close(fd)
                except OSError:
                    pass
                self._cond.notify_all()

    @staticmethod
    def probe_locked(lock_path: Path | str) -> bool:
        """Probe whether another holder currently owns the advisory lock."""
        path = Path(lock_path)
        if not path.exists():
            return False
        probe = CrossPlatformFileLock(path, blocking=False)
        try:
            probe.acquire()
        except FileLockBusyError:
            return True
        except OSError:
            return True
        else:
            probe.release()
            return False

    def __enter__(self) -> CrossPlatformFileLock:
        self.acquire()
        return self

    def __exit__(self, *args: Any) -> None:
        self.release()
