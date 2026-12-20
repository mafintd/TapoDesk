"""Cross-platform single-instance lock and wake-existing-window signaling."""

from __future__ import annotations

import contextlib
import json
import logging
import secrets
import sys
import urllib.error
import urllib.request
from typing import Any

from tapodesk.config import get_data_dir

logger = logging.getLogger(__name__)


class SingleInstanceGuard:
    """Ensures only one desktop instance of TapoDesk runs at a time."""

    def __init__(self, demo_mode: bool = False) -> None:
        self.demo_mode = demo_mode
        suffix = "demo" if demo_mode else "main"
        self._mutex_name = f"Local\\TapoDesk_SingleInstance_{suffix}"
        self._lock_file = get_data_dir() / f"tapodesk-{suffix}.lock"
        self._info_file = get_data_dir() / f"instance-{suffix}.json"
        self._win_handle: Any | None = None
        self._posix_fd: Any | None = None
        self.token = secrets.token_hex(16)

    def acquire(self) -> bool:
        """Attempt to acquire the OS-level single-instance lock. Returns False if already running."""
        if sys.platform == "win32":
            import ctypes

            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            handle = kernel32.CreateMutexW(None, False, self._mutex_name)
            err = ctypes.get_last_error()
            error_already_exists = 183
            if not handle:
                return True  # Fail-open only if OS refuses mutex creation
            if err == error_already_exists:
                kernel32.CloseHandle(handle)
                return False
            self._win_handle = handle
            return True

        try:
            import fcntl

            self._lock_file.parent.mkdir(parents=True, exist_ok=True)
            fd = self._lock_file.open("w", encoding="utf-8")  # noqa: SIM115
            fcntl.flock(fd.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            self._posix_fd = fd
            return True
        except OSError:
            return False

    def publish_running_info(self, port: int) -> None:
        """Persist local server port and wake token for secondary launches & CLI."""
        self._info_file.parent.mkdir(parents=True, exist_ok=True)
        payload = {"port": int(port), "token": self.token}
        with contextlib.suppress(OSError):
            self._info_file.write_text(json.dumps(payload), encoding="utf-8")

    def read_running_info(self) -> dict[str, Any] | None:
        if not self._info_file.exists():
            return None
        try:
            data = json.loads(self._info_file.read_text(encoding="utf-8"))
            if isinstance(data, dict) and "port" in data:
                return data
        except Exception:
            pass
        return None

    def wake_existing_instance(self) -> bool:
        """Ask the already-running instance to show/focus its window."""
        info = self.read_running_info()
        if not info:
            return False
        port = int(info["port"])
        token = str(info.get("token") or "")
        url = f"http://127.0.0.1:{port}/api/window/show"
        body = json.dumps({"token": token}).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=body,
            method="POST",
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=2.0) as resp:
                return resp.status == 200
        except (urllib.error.URLError, TimeoutError, OSError):
            return False

    def release(self) -> None:
        with contextlib.suppress(OSError):
            if self._info_file.exists():
                self._info_file.unlink()

        if sys.platform == "win32" and self._win_handle is not None:
            with contextlib.suppress(Exception):
                import ctypes

                ctypes.windll.kernel32.CloseHandle(self._win_handle)
            self._win_handle = None

        if self._posix_fd is not None:
            with contextlib.suppress(Exception):
                import fcntl

                fcntl.flock(self._posix_fd.fileno(), fcntl.LOCK_UN)
                self._posix_fd.close()
            self._posix_fd = None
