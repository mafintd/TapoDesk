"""TapoDesk command-line interface and desktop entry points."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import urllib.error
import urllib.request
from typing import Any

from tapodesk import APP_NAME, __version__
from tapodesk.app import run_desktop_app, run_web_server
from tapodesk.config import ConfigStore
from tapodesk.credentials import CredentialStore
from tapodesk.database import HistoryDatabase
from tapodesk.devices.manager import DeviceManager
from tapodesk.services.scenes import SceneService
from tapodesk.services.shortcuts import create_desktop_shortcut


def _try_local_api(port: int, path: str, method: str = "GET", body: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """Fast path: talk to an already-running TapoDesk instance on localhost."""
    url = f"http://127.0.0.1:{port}{path}"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(
        url,
        data=data,
        method=method,
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=2.5) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, OSError):
        return None


async def _run_cli_subcommand(args: argparse.Namespace) -> int:
    port = args.port or 8765

    if args.command == "create-shortcut":
        ok, msg, _ = create_desktop_shortcut()
        print(msg, file=sys.stdout if ok else sys.stderr)
        return 0 if ok else 1

    if args.command == "scene":
        live = _try_local_api(port, f"/api/scenes/{args.target}/apply", method="POST", body={})
        if live and live.get("ok"):
            print(f"Applied scene '{live['scene']['name']}' ({live.get('applied_count', 0)} device(s)).")
            return 0

        cfg = ConfigStore(demo_mode=args.demo)
        creds = CredentialStore()
        db = HistoryDatabase(demo_mode=args.demo)
        dm = DeviceManager(cfg, creds, demo_mode=args.demo)
        scenes = SceneService(cfg, dm, db)
        try:
            await dm.fetch_all_states()
            res = await scenes.apply_scene(args.target, source="cli")
            print(f"Applied scene '{res['scene']['name']}' ({res['applied_count']} device(s)).")
            return 0
        except KeyError as exc:
            print(str(exc), file=sys.stderr)
            return 1
        finally:
            await dm.close_all()
            db.close()

    if args.command == "toggle":
        cfg = ConfigStore(demo_mode=args.demo)
        creds = CredentialStore()
        dm = DeviceManager(cfg, creds, demo_mode=args.demo)
        try:
            target_low = args.target.lower()
            entry = next(
                (d for d in cfg.list_devices() if d["id"].lower() == target_low or d["name"].lower() == target_low),
                None,
            )
            if entry is None:
                print(f"Device '{args.target}' not found.", file=sys.stderr)
                return 1
            cur = await dm.fetch_device_state(entry)
            new_power = not bool(cur.get("is_on"))
            updated = await dm.perform_action(entry["id"], "power", {"on": new_power})
            print(f"{updated['name']}: {'ON' if updated['is_on'] else 'OFF'}")
            return 0
        finally:
            await dm.close_all()

    if args.command == "list":
        cfg = ConfigStore(demo_mode=args.demo)
        creds = CredentialStore()
        dm = DeviceManager(cfg, creds, demo_mode=args.demo)
        try:
            states = await dm.fetch_all_states()
            if not states:
                print("No devices configured. Run `tapodesk discover` or launch TapoDesk.")
                return 0
            for s in states:
                status = "ONLINE" if s["online"] else "OFFLINE"
                power = "ON" if s["is_on"] else ("OFF" if s["has_power"] else "-")
                print(f"- {s['name']} [{s['model']}] ({s['ip']}) :: {status} / {power}")
            return 0
        finally:
            await dm.close_all()

    if args.command == "discover":
        cfg = ConfigStore(demo_mode=args.demo)
        creds = CredentialStore()
        dm = DeviceManager(cfg, creds, demo_mode=args.demo)
        try:
            count, states = await dm.discover()
            print(f"Discovery complete: found {count} device(s).")
            for s in states:
                print(f"- {s['name']} [{s['model']}] ({s['ip']})")
            return 0
        finally:
            await dm.close_all()

    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tapodesk",
        description=f"{APP_NAME} v{__version__} — Local desktop controller for TP-Link Tapo & Kasa devices",
    )
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {__version__}")
    parser.add_argument("--web", action="store_true", help="Run as a local web server instead of a native window")
    parser.add_argument("--lan", action="store_true", help="Allow LAN access in --web mode (binds 0.0.0.0)")
    parser.add_argument("--no-browser", action="store_true", help="Do not auto-open browser in --web mode")
    parser.add_argument("--demo", action="store_true", help="Launch with simulated Tapo devices (no hardware needed)")
    parser.add_argument("--minimized", action="store_true", help="Start minimized to system tray")
    parser.add_argument("--host", default="127.0.0.1", help="Bind host for --web mode (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8765, help="Local server port (default: 8765)")

    sub = parser.add_subparsers(dest="command")
    p_scene = sub.add_parser("scene", help="Apply a scene by ID or name (great for Wayland shortcuts / Stream Deck)")
    p_scene.add_argument("target", help="Scene ID or name (e.g. gaming, all_off)")

    p_toggle = sub.add_parser("toggle", help="Toggle a device on/off by ID or name")
    p_toggle.add_argument("target", help="Device ID or display name")

    sub.add_parser("list", help="List configured devices and live status")
    sub.add_parser("discover", help="Discover Tapo & Kasa devices on the local network")
    sub.add_parser("create-shortcut", help="Create a Desktop shortcut / launcher for TapoDesk")
    return parser


def cli_main(argv: list[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command:
        code = asyncio.run(_run_cli_subcommand(args))
        raise SystemExit(code)

    if args.web:
        run_web_server(
            host=args.host,
            port=args.port,
            demo_mode=args.demo,
            allow_lan=args.lan,
            open_browser=not args.no_browser,
        )
        return

    run_desktop_app(port=args.port, demo_mode=args.demo, start_minimized=args.minimized)


def gui_main() -> None:
    cli_main([])


if __name__ == "__main__":
    cli_main()
