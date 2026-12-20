"""Cross-platform global hotkey listener with graceful Wayland/macOS degradation."""

from __future__ import annotations

import contextlib
import logging
import os
import platform
import sys
from collections.abc import Callable
from typing import Any

logger = logging.getLogger(__name__)

SPECIAL_TOKENS = {
    "ctrl": "<ctrl>",
    "control": "<ctrl>",
    "alt": "<alt>",
    "option": "<alt>",
    "shift": "<shift>",
    "cmd": "<cmd>",
    "win": "<cmd>",
    "super": "<cmd>",
    "meta": "<cmd>",
    "space": "<space>",
    "enter": "<enter>",
    "tab": "<tab>",
    "esc": "<esc>",
    "up": "<up>",
    "down": "<down>",
    "left": "<left>",
    "right": "<right>",
}
for _fn in range(1, 13):
    SPECIAL_TOKENS[f"f{_fn}"] = f"<f{_fn}>"


def format_pynput_combo(combo: str) -> str | None:
    """Convert user-friendly combo like 'ctrl+alt+1' to pynput format '<ctrl>+<alt>+1'."""
    parts = [p.strip().lower() for p in combo.split("+") if p.strip()]
    if not parts:
        return None
    converted = []
    for p in parts:
        if p in SPECIAL_TOKENS:
            converted.append(SPECIAL_TOKENS[p])
        elif len(p) == 1 and p.isalnum():
            converted.append(p)
        else:
            return None
    return "+".join(converted)


class HotkeyManager:
    """Registers global keyboard shortcuts via pynput when supported by the OS."""

    def __init__(self, on_trigger: Callable[[dict[str, Any]], None]) -> None:
        self.on_trigger = on_trigger
        self._listener: Any | None = None
        self._active_count = 0
        self._error: str | None = None
        self._wayland = sys.platform.startswith("linux") and bool(os.environ.get("WAYLAND_DISPLAY"))

    def status(self) -> dict[str, Any]:
        if self._wayland:
            return {
                "available": False,
                "platform": platform.system(),
                "wayland": True,
                "active_count": 0,
                "reason": (
                    "Linux Wayland restricts background global hotkeys for security. "
                    "Bind a desktop shortcut to `tapodesk scene <name>` instead."
                ),
            }
        try:
            import pynput  # noqa: F401

            available = self._error is None
            return {
                "available": available,
                "platform": platform.system(),
                "wayland": False,
                "active_count": self._active_count,
                "reason": self._error,
            }
        except ImportError:
            return {
                "available": False,
                "platform": platform.system(),
                "wayland": False,
                "active_count": 0,
                "reason": "Optional desktop package `pynput` is not installed.",
            }

    def reload(self, hotkeys: list[dict[str, Any]]) -> None:
        self.stop()
        if self._wayland or not hotkeys:
            return

        try:
            from pynput import keyboard
        except ImportError:
            self._error = "Install `tapodesk[desktop]` to enable global hotkeys."
            return

        mapping: dict[str, Callable[[], None]] = {}
        for item in hotkeys:
            formatted = format_pynput_combo(str(item.get("combo") or ""))
            if not formatted:
                logger.warning("Skipping invalid hotkey combo: %s", item.get("combo"))
                continue

            def _make_cb(entry: dict[str, Any]) -> Callable[[], None]:
                return lambda: self.on_trigger(entry)

            mapping[formatted] = _make_cb(dict(item))

        if not mapping:
            return

        try:
            self._listener = keyboard.GlobalHotKeys(mapping)
            self._listener.daemon = True
            self._listener.start()
            self._active_count = len(mapping)
            self._error = None
        except Exception as exc:
            self._listener = None
            self._active_count = 0
            self._error = f"Global hotkeys could not be started ({exc}). Check OS accessibility permissions."
            logger.warning("%s", self._error)

    def stop(self) -> None:
        if self._listener is not None:
            with contextlib.suppress(Exception):
                self._listener.stop()
            self._listener = None
        self._active_count = 0
