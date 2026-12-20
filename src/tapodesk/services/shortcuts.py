"""Cross-platform desktop and application launcher shortcut creator."""

from __future__ import annotations

import logging
import os
import shlex
import subprocess
import sys
from pathlib import Path

from tapodesk import APP_NAME
from tapodesk.desktop.icon import generate_asset_icons

logger = logging.getLogger(__name__)


def _resolve_target_command() -> tuple[str, str, str]:
    """Return (executable, arguments, working_dir) for the current installation."""
    if getattr(sys, "frozen", False):
        exe = Path(sys.executable).resolve()
        return str(exe), "", str(exe.parent)

    exe = Path(sys.executable).resolve()
    if sys.platform == "win32" and exe.name.lower() == "python.exe":
        pythonw = exe.with_name("pythonw.exe")
        if pythonw.exists():
            exe = pythonw
    return str(exe), "-m tapodesk", str(Path.cwd())


def _find_assets_dir() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        candidate = Path(sys._MEIPASS) / "assets"
        if candidate.exists():
            return candidate
    repo_assets = Path(__file__).resolve().parents[3] / "assets"
    if repo_assets.exists():
        return repo_assets
    return Path(__file__).resolve().parents[1] / "static"


def _resolve_icon_path() -> Path:
    assets_dir = _find_assets_dir()
    icon_name = "icon.ico" if sys.platform == "win32" else "icon.png"
    candidate = assets_dir / icon_name
    if candidate.exists():
        return candidate
    # Generate fallback icon in user data dir if running from a stripped wheel
    from tapodesk.config import get_data_dir

    fallback_dir = get_data_dir() / "assets"
    generate_asset_icons(fallback_dir)
    return fallback_dir / icon_name


def create_desktop_shortcut() -> tuple[bool, str, str | None]:
    """Create a Desktop shortcut (and Linux app menu entry) for TapoDesk."""
    try:
        target, args, workdir = _resolve_target_command()
        icon_path = _resolve_icon_path()

        if sys.platform == "win32":
            # Resolve actual Desktop folder (supports OneDrive Desktop redirection)
            ps_script = (
                "$desktop = [Environment]::GetFolderPath('Desktop');"
                f"$lnk = Join-Path $desktop '{APP_NAME}.lnk';"
                "$ws = New-Object -ComObject WScript.Shell;"
                "$sc = $ws.CreateShortcut($lnk);"
                f"$sc.TargetPath = '{target.replace(chr(39), chr(39)*2)}';"
                f"$sc.Arguments = '{args.replace(chr(39), chr(39)*2)}';"
                f"$sc.WorkingDirectory = '{workdir.replace(chr(39), chr(39)*2)}';"
                f"$sc.IconLocation = '{str(icon_path).replace(chr(39), chr(39)*2)}';"
                f"$sc.Description = '{APP_NAME} — Local TP-Link Tapo & Kasa Controller';"
                "$sc.Save();"
                "Write-Output $lnk"
            )
            proc = subprocess.run(
                ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps_script],
                capture_output=True,
                text=True,
                check=True,
                timeout=10,
            )
            created_path = proc.stdout.strip()
            return True, f"Desktop shortcut created at {created_path}", created_path

        if sys.platform == "darwin":
            desktop = Path.home() / "Desktop"
            cmd_path = desktop / f"{APP_NAME}.command"
            exec_line = f"{shlex.quote(target)} {args}".strip()
            cmd_path.write_text(
                f"#!/bin/sh\nnohup {exec_line} >/dev/null 2>&1 &\n",
                encoding="utf-8",
            )
            cmd_path.chmod(0o755)
            return True, f"Desktop launcher created at {cmd_path}", str(cmd_path)

        # Linux: create XDG application entry + Desktop launcher
        exec_line = f"{shlex.quote(target)} {args}".strip()
        entry_text = (
            "[Desktop Entry]\n"
            "Type=Application\n"
            f"Name={APP_NAME}\n"
            "Comment=Local TP-Link Tapo & Kasa Smart Home Controller\n"
            f"Exec={exec_line}\n"
            f"Icon={icon_path}\n"
            "Terminal=false\n"
            "Categories=Utility;HomeAutomation;\n"
        )
        apps_dir = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local" / "share")) / "applications"
        apps_dir.mkdir(parents=True, exist_ok=True)
        app_entry = apps_dir / "tapodesk.desktop"
        app_entry.write_text(entry_text, encoding="utf-8")
        app_entry.chmod(0o755)

        desktop = Path.home() / "Desktop"
        created = str(app_entry)
        if desktop.exists():
            desk_entry = desktop / f"{APP_NAME}.desktop"
            desk_entry.write_text(entry_text, encoding="utf-8")
            desk_entry.chmod(0o755)
            created = str(desk_entry)
        return True, f"Launcher created at {created}", created

    except Exception as exc:
        logger.warning("Failed to create desktop shortcut: %s", exc)
        return False, f"Could not create desktop shortcut: {exc}", None
