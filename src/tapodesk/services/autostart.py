"""Cross-platform OS login autostart manager (Windows, macOS, Linux)."""

from __future__ import annotations

import contextlib
import logging
import os
import plistlib
import shlex
import sys
from pathlib import Path

from tapodesk import APP_NAME

logger = logging.getLogger(__name__)


def _launch_args(minimized: bool = True) -> list[str]:
    if getattr(sys, "frozen", False):
        cmd = [sys.executable]
    else:
        exe = sys.executable
        if sys.platform == "win32" and exe.lower().endswith("python.exe"):
            pythonw = Path(exe).with_name("pythonw.exe")
            if pythonw.exists():
                exe = str(pythonw)
        cmd = [exe, "-m", "tapodesk"]
    if minimized:
        cmd.append("--minimized")
    return cmd


def is_autostart_enabled() -> bool:
    try:
        if sys.platform == "win32":
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Run",
                0,
                winreg.KEY_READ,
            ) as key:
                try:
                    winreg.QueryValueEx(key, APP_NAME)
                    return True
                except FileNotFoundError:
                    return False

        if sys.platform == "darwin":
            plist = Path.home() / "Library" / "LaunchAgents" / "com.tapodesk.app.plist"
            return plist.exists()

        desktop = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "autostart" / "tapodesk.desktop"
        return desktop.exists()
    except Exception:
        return False


def set_autostart(enabled: bool, minimized: bool = True) -> tuple[bool, str]:
    """Enable or disable starting TapoDesk automatically at OS login."""
    try:
        if sys.platform == "win32":
            import winreg

            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER,
                r"Software\Microsoft\Windows\CurrentVersion\Run",
                0,
                winreg.KEY_SET_VALUE,
            ) as key:
                if enabled:
                    args = _launch_args(minimized=minimized)
                    cmd_str = " ".join(f'"{a}"' if " " in a else a for a in args)
                    winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, cmd_str)
                else:
                    with contextlib.suppress(FileNotFoundError):
                        winreg.DeleteValue(key, APP_NAME)
            return True, "Windows startup preference updated."

        if sys.platform == "darwin":
            agents_dir = Path.home() / "Library" / "LaunchAgents"
            plist_path = agents_dir / "com.tapodesk.app.plist"
            if enabled:
                agents_dir.mkdir(parents=True, exist_ok=True)
                data = {
                    "Label": "com.tapodesk.app",
                    "ProgramArguments": _launch_args(minimized=minimized),
                    "RunAtLoad": True,
                    "KeepAlive": False,
                }
                with open(plist_path, "wb") as f:
                    plistlib.dump(data, f)
            elif plist_path.exists():
                plist_path.unlink()
            return True, "macOS LaunchAgent updated."

        autostart_dir = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "autostart"
        desktop_path = autostart_dir / "tapodesk.desktop"
        if enabled:
            autostart_dir.mkdir(parents=True, exist_ok=True)
            exec_cmd = " ".join(shlex.quote(a) for a in _launch_args(minimized=minimized))
            content = (
                "[Desktop Entry]\n"
                "Type=Application\n"
                f"Name={APP_NAME}\n"
                f"Exec={exec_cmd}\n"
                "Terminal=false\n"
                "X-GNOME-Autostart-enabled=true\n"
            )
            desktop_path.write_text(content, encoding="utf-8")
        elif desktop_path.exists():
            desktop_path.unlink()
        return True, "Linux XDG autostart entry updated."
    except Exception as exc:
        logger.warning("Failed to update autostart: %s", exc)
        return False, f"Could not update OS startup setting: {exc}"
