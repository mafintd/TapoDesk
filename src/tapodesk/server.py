"""aiohttp local web server, WebSocket event hub, and REST API for TapoDesk."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import platform
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from aiohttp import web

from tapodesk import APP_NAME, __version__
from tapodesk.config import ConfigStore
from tapodesk.credentials import CredentialStore
from tapodesk.database import HistoryDatabase
from tapodesk.devices.manager import DeviceManager
from tapodesk.services.autostart import is_autostart_enabled, set_autostart
from tapodesk.services.energy import EnergyService
from tapodesk.services.scenes import SceneService
from tapodesk.services.scheduler import SchedulerService
from tapodesk.services.shortcuts import create_desktop_shortcut

logger = logging.getLogger(__name__)

LOCAL_HOSTS = {"127.0.0.1", "localhost", "::1", "[::1]"}


def get_static_dir() -> Path:
    """Resolve static frontend directory in both dev/installed and PyInstaller bundles."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        candidate = Path(sys._MEIPASS) / "tapodesk" / "static"
        if candidate.exists():
            return candidate
    return Path(__file__).resolve().parent / "static"


def get_assets_dir() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        candidate = Path(sys._MEIPASS) / "assets"
        if candidate.exists():
            return candidate
    # Dev layout: repo_root/assets alongside src/tapodesk
    pkg_parent = Path(__file__).resolve().parents[2] / "assets"
    if pkg_parent.exists():
        return pkg_parent
    return Path(__file__).resolve().parent / "static"


class TapoDeskRuntime:
    """Central runtime owning all backend services and WebSocket broadcasts."""

    def __init__(
        self,
        config: ConfigStore | None = None,
        credentials: CredentialStore | None = None,
        db: HistoryDatabase | None = None,
        demo_mode: bool = False,
        allow_lan: bool = False,
        hotkey_status_provider: Callable[[], dict[str, Any]] | None = None,
        on_hotkeys_changed: Callable[[list[dict[str, Any]]], None] | None = None,
        on_tray_refresh: Callable[[], None] | None = None,
        on_show_window: Callable[[str | None], None] | None = None,
        on_hide_flyout: Callable[[], None] | None = None,
        on_quit_app: Callable[[], None] | None = None,
        instance_token: str | None = None,
    ) -> None:
        self.demo_mode = demo_mode
        self.allow_lan = allow_lan
        self.config = config or ConfigStore(demo_mode=demo_mode)
        self.credentials = credentials or CredentialStore()
        self.db = db or HistoryDatabase(demo_mode=demo_mode)

        self.hotkey_status_provider = hotkey_status_provider
        self.on_hotkeys_changed = on_hotkeys_changed
        self.on_tray_refresh = on_tray_refresh
        self.on_show_window = on_show_window
        self.on_hide_flyout = on_hide_flyout
        self.on_quit_app = on_quit_app
        self.instance_token = instance_token

        self._ws_clients: set[web.WebSocketResponse] = set()
        self._poll_task: asyncio.Task[None] | None = None
        self._running = False

        self.devices = DeviceManager(
            config=self.config,
            credentials=self.credentials,
            demo_mode=demo_mode,
            on_state_change=self._on_device_state_changed,
        )
        self.scenes = SceneService(config=self.config, devices=self.devices, db=self.db)
        self.energy = EnergyService(
            config=self.config,
            devices=self.devices,
            db=self.db,
            on_energy_sample=self._on_energy_sample,
        )
        self.scheduler = SchedulerService(
            config=self.config,
            devices=self.devices,
            scenes=self.scenes,
            db=self.db,
            on_event=self.broadcast,
        )

    async def start_background_services(self) -> None:
        if self._running:
            return
        self._running = True
        self.energy.start()
        self.scheduler.start()
        self._poll_task = asyncio.create_task(self._poll_devices_loop(), name="tapodesk-poller")
        asyncio.create_task(self._initial_warmup(), name="tapodesk-warmup")

    async def _initial_warmup(self) -> None:
        try:
            states = await self.devices.fetch_all_states()
            self.scheduler.attach_timers(states)
            await self.broadcast("devices_snapshot", {"devices": states})
            self.notify_tray()
            await self.scheduler.run_startup_scene_if_configured()
        except Exception as exc:
            logger.debug("Initial warmup error: %s", exc)

    async def _poll_devices_loop(self) -> None:
        while self._running:
            interval = max(5, int(self.config.get("preferences", {}).get("poll_interval_sec", 12)))
            try:
                await asyncio.sleep(interval)
                if not self._ws_clients and not self.config.list_devices():
                    continue
                states = await self.devices.fetch_all_states()
                self.scheduler.attach_timers(states)
                await self.broadcast("devices_snapshot", {"devices": states})
                self.notify_tray()
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.debug("Device poll skipped: %s", exc)

    async def stop_background_services(self) -> None:
        self._running = False
        if self._poll_task is not None:
            self._poll_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._poll_task
            self._poll_task = None
        await self.energy.stop()
        await self.scheduler.stop()
        await self.devices.close_all()
        for ws in list(self._ws_clients):
            with contextlib.suppress(Exception):
                await ws.close()
        self._ws_clients.clear()
        self.db.close()

    async def _on_device_state_changed(self, state: dict[str, Any]) -> None:
        state["sleep_timer"] = self.scheduler.get_sleep_timer(state["id"])
        await self.broadcast("device_updated", {"device": state})
        self.notify_tray()

    async def _on_energy_sample(self, payload: dict[str, Any]) -> None:
        await self.broadcast("energy_updated", payload)

    async def broadcast(self, event_type: str, data: dict[str, Any]) -> None:
        if not self._ws_clients:
            return
        message = {"type": event_type, "data": data}
        stale: list[web.WebSocketResponse] = []
        for ws in list(self._ws_clients):
            try:
                await ws.send_json(message)
            except Exception:
                stale.append(ws)
        for ws in stale:
            self._ws_clients.discard(ws)

    def notify_tray(self) -> None:
        if self.on_tray_refresh:
            with contextlib.suppress(Exception):
                self.on_tray_refresh()

    def get_hotkey_status(self) -> dict[str, Any]:
        if self.hotkey_status_provider:
            return self.hotkey_status_provider()
        is_wayland = sys.platform.startswith("linux") and bool(os.environ.get("WAYLAND_DISPLAY"))
        return {
            "available": not is_wayland,
            "platform": platform.system(),
            "wayland": is_wayland,
            "reason": (
                "Wayland restricts background global hotkeys. Bind OS shortcuts to "
                "`tapodesk scene <name>` instead."
                if is_wayland
                else None
            ),
        }


def _create_csrf_middleware(allow_lan: bool) -> Any:
    @web.middleware
    async def csrf_guard(request: web.Request, handler: Any) -> web.StreamResponse:
        host_header = request.host.split(":")[0].lower() if request.host else ""
        if not allow_lan and host_header and host_header not in LOCAL_HOSTS:
            return web.json_response({"ok": False, "error": "Forbidden host header."}, status=403)

        origin = request.headers.get("Origin")
        if origin and (request.method not in ("GET", "HEAD", "OPTIONS") or request.path == "/ws"):
            parsed = urlparse(origin)
            origin_host = (parsed.hostname or "").lower()
            if origin_host and origin_host != host_header and not (
                origin_host in LOCAL_HOSTS and host_header in LOCAL_HOSTS
            ):
                return web.json_response({"ok": False, "error": "Cross-origin request blocked."}, status=403)

        return await handler(request)

    return csrf_guard


async def _read_json(request: web.Request) -> dict[str, Any]:
    try:
        data = await request.json()
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


RUNTIME_KEY: web.AppKey[TapoDeskRuntime] = web.AppKey("runtime", TapoDeskRuntime)


def create_app(runtime: TapoDeskRuntime) -> web.Application:
    """Create and configure the aiohttp web application."""
    static_dir = get_static_dir()
    assets_dir = get_assets_dir()
    app = web.Application(middlewares=[_create_csrf_middleware(runtime.allow_lan)])
    app[RUNTIME_KEY] = runtime

    async def on_startup(_: web.Application) -> None:
        await runtime.start_background_services()

    async def on_shutdown(_: web.Application) -> None:
        await runtime.stop_background_services()

    app.on_startup.append(on_startup)
    app.on_shutdown.append(on_shutdown)

    # --- Static & Shell ---

    async def handle_index(_: web.Request) -> web.FileResponse:
        return web.FileResponse(static_dir / "index.html")

    async def handle_tray_page(_: web.Request) -> web.FileResponse:
        return web.FileResponse(static_dir / "tray.html")

    async def handle_favicon(_: web.Request) -> web.StreamResponse:
        for candidate in (assets_dir / "icon.ico", assets_dir / "icon.png", static_dir / "icon.png"):
            if candidate.exists():
                return web.FileResponse(candidate)
        return web.Response(status=404)

    async def handle_ws(request: web.Request) -> web.WebSocketResponse:
        ws = web.WebSocketResponse(heartbeat=20)
        await ws.prepare(request)
        runtime._ws_clients.add(ws)
        try:
            states = runtime.devices.get_cached_states()
            runtime.scheduler.attach_timers(states)
            await ws.send_json({"type": "devices_snapshot", "data": {"devices": states}})
            async for _ in ws:
                pass
        finally:
            runtime._ws_clients.discard(ws)
        return ws

    # --- Status, Settings, Onboarding & Credentials ---

    async def handle_status(_: web.Request) -> web.Response:
        cfg = runtime.config.snapshot()
        email = cfg["account"].get("email", "")
        cred_status = runtime.credentials.status(email)
        states = runtime.devices.get_cached_states()
        runtime.scheduler.attach_timers(states)
        return web.json_response(
            {
                "ok": True,
                "app_name": APP_NAME,
                "version": __version__,
                "demo_mode": runtime.demo_mode,
                "os": platform.system(),
                "onboarding_completed": bool(cfg.get("onboarding_completed", False)),
                "credentials": {
                    "email": email,
                    "has_credentials": True if runtime.demo_mode else cred_status.has_credentials,
                    "backend_available": cred_status.backend_available,
                    "backend_name": cred_status.backend_name,
                    "source": "demo" if runtime.demo_mode else cred_status.source,
                },
                "preferences": cfg["preferences"],
                "autostart_enabled": is_autostart_enabled(),
                "hotkeys_status": runtime.get_hotkey_status(),
                "rooms": runtime.config.list_rooms(),
                "scenes": runtime.config.list_scenes(),
                "schedules": runtime.config.list_schedules(),
                "hotkeys": runtime.config.list_hotkeys(),
                "devices": states,
                "activity": runtime.db.recent_activity(25),
            }
        )

    async def handle_onboarding_complete(_: web.Request) -> web.Response:
        runtime.config.set_onboarding_completed(True)
        return web.json_response({"ok": True})

    async def handle_update_settings(request: web.Request) -> web.Response:
        body = await _read_json(request)
        prefs = runtime.config.update_preferences(body)
        autostart_msg = None
        if "start_on_login" in body or "start_minimized" in body:
            ok, msg = set_autostart(
                enabled=bool(prefs.get("start_on_login")),
                minimized=bool(prefs.get("start_minimized", True)),
            )
            autostart_msg = msg if not ok else None
        return web.json_response(
            {
                "ok": True,
                "preferences": prefs,
                "autostart_enabled": is_autostart_enabled(),
                "warning": autostart_msg,
            }
        )

    async def handle_save_credentials(request: web.Request) -> web.Response:
        body = await _read_json(request)
        email = str(body.get("email") or "").strip()
        password = str(body.get("password") or "")
        if not email:
            return web.json_response({"ok": False, "error": "Email address is required."}, status=400)

        runtime.config.set_account_email(email)
        warning = None
        if password:
            stored_in_keyring, detail = runtime.credentials.set_password(email, password)
            if not stored_in_keyring:
                warning = detail

        await runtime.devices.close_all()
        states = await runtime.devices.fetch_all_states()
        runtime.scheduler.attach_timers(states)
        await runtime.broadcast("devices_snapshot", {"devices": states})
        cred_status = runtime.credentials.status(email)
        return web.json_response(
            {
                "ok": True,
                "warning": warning,
                "credentials": {
                    "email": email,
                    "has_credentials": True if runtime.demo_mode else cred_status.has_credentials,
                    "source": "demo" if runtime.demo_mode else cred_status.source,
                    "backend_available": cred_status.backend_available,
                },
                "devices": states,
            }
        )

    async def handle_test_credentials(request: web.Request) -> web.Response:
        body = await _read_json(request)
        email = str(body.get("email") or runtime.config.get("account", {}).get("email") or "").strip()
        password = str(body.get("password") or "")
        if not password and email:
            password = runtime.credentials.get_password(email) or ""
        if not email or not password:
            return web.json_response({"ok": False, "message": "Please enter both email and password."}, status=400)
        result = await runtime.devices.test_credentials(email, password)
        return web.json_response(result, status=200 if result.get("ok") else 400)

    async def handle_delete_credentials(_: web.Request) -> web.Response:
        email = runtime.config.get("account", {}).get("email", "")
        runtime.credentials.delete_password(email)
        runtime.config.set_account_email("")
        await runtime.devices.close_all()
        return web.json_response({"ok": True})

    # --- Devices ---

    async def handle_get_devices(request: web.Request) -> web.Response:
        refresh = request.query.get("refresh", "1") != "0"
        states = await runtime.devices.fetch_all_states() if refresh else runtime.devices.get_cached_states()
        runtime.scheduler.attach_timers(states)
        return web.json_response({"ok": True, "devices": states})

    async def handle_discover(request: web.Request) -> web.Response:
        body = await _read_json(request)
        target = str(body.get("target") or "255.255.255.255").strip()
        try:
            count, states = await runtime.devices.discover(target=target)
            runtime.scheduler.attach_timers(states)
            await runtime.broadcast("devices_snapshot", {"devices": states})
            runtime.db.log_activity("discovery", f"Network scan found {count} device(s)")
            runtime.notify_tray()
            return web.json_response({"ok": True, "found_count": count, "devices": states})
        except Exception as exc:
            return web.json_response({"ok": False, "error": str(exc)}, status=500)

    async def handle_add_device(request: web.Request) -> web.Response:
        body = await _read_json(request)
        ip = str(body.get("ip") or "").strip()
        name = str(body.get("name") or "").strip()
        room_id = body.get("room_id") or None
        if not ip:
            return web.json_response({"ok": False, "error": "IP address is required."}, status=400)
        try:
            state = await runtime.devices.add_manual_device(ip=ip, name=name, room_id=room_id)
            state["sleep_timer"] = runtime.scheduler.get_sleep_timer(state["id"])
            runtime.db.log_activity("devices", f"Added device '{state['name']}' ({ip})")
            runtime.notify_tray()
            return web.json_response({"ok": True, "device": state})
        except Exception as exc:
            return web.json_response({"ok": False, "error": str(exc)}, status=400)

    async def handle_patch_device(request: web.Request) -> web.Response:
        dev_id = request.match_info["id"]
        body = await _read_json(request)
        old = runtime.config.get_device(dev_id)
        if old is None:
            return web.json_response({"ok": False, "error": "Device not found."}, status=404)
        updated = runtime.config.update_device(dev_id, body)
        if updated and body.get("ip") and body["ip"] != old.get("ip"):
            await runtime.devices.close_device(dev_id)
        state = await runtime.devices.fetch_device_state(updated) if updated else None
        if state:
            state["sleep_timer"] = runtime.scheduler.get_sleep_timer(dev_id)
            await runtime.broadcast("device_updated", {"device": state})
        runtime.notify_tray()
        return web.json_response({"ok": True, "entry": updated, "device": state})

    async def handle_delete_device(request: web.Request) -> web.Response:
        dev_id = request.match_info["id"]
        await runtime.devices.close_device(dev_id)
        deleted = runtime.config.delete_device(dev_id)
        if not deleted:
            return web.json_response({"ok": False, "error": "Device not found."}, status=404)
        states = runtime.devices.get_cached_states()
        await runtime.broadcast("devices_snapshot", {"devices": states})
        runtime.notify_tray()
        return web.json_response({"ok": True, "devices": states})

    async def handle_reorder_devices(request: web.Request) -> web.Response:
        body = await _read_json(request)
        ordered_ids = body.get("ids") or []
        if not isinstance(ordered_ids, list):
            return web.json_response({"ok": False, "error": "ids must be a list."}, status=400)
        runtime.config.reorder_devices([str(x) for x in ordered_ids])
        states = runtime.devices.get_cached_states()
        runtime.scheduler.attach_timers(states)
        return web.json_response({"ok": True, "devices": states})

    async def _run_device_action(request: web.Request, action: str, extra: dict[str, Any] | None = None) -> web.Response:
        dev_id = request.match_info["id"]
        body = await _read_json(request)
        if extra:
            body.update(extra)
        try:
            state = await runtime.devices.perform_action(dev_id, action, body)
            state["sleep_timer"] = runtime.scheduler.get_sleep_timer(dev_id)
            return web.json_response({"ok": True, "device": state})
        except KeyError:
            return web.json_response({"ok": False, "error": "Device not found."}, status=404)
        except ValueError as exc:
            return web.json_response({"ok": False, "error": str(exc)}, status=400)
        except Exception as exc:
            return web.json_response({"ok": False, "error": str(exc)}, status=500)

    async def handle_sleep_timer(request: web.Request) -> web.Response:
        dev_id = request.match_info["id"]
        if runtime.config.get_device(dev_id) is None:
            return web.json_response({"ok": False, "error": "Device not found."}, status=404)
        body = await _read_json(request)
        minutes = int(body.get("minutes", 0))
        action = str(body.get("action") or "off")
        timer = runtime.scheduler.set_sleep_timer(dev_id, minutes=minutes, action=action)
        states = runtime.devices.get_cached_states()
        runtime.scheduler.attach_timers(states)
        await runtime.broadcast("devices_snapshot", {"devices": states})
        return web.json_response({"ok": True, "sleep_timer": timer})

    async def handle_device_energy(request: web.Request) -> web.Response:
        dev_id = request.match_info["id"]
        range_key = request.query.get("range", "24h")
        if range_key not in ("24h", "7d", "30d"):
            range_key = "24h"
        history = runtime.db.get_energy_history(dev_id, range_key=range_key)
        prefs = runtime.config.get("preferences", {})
        history["rate_kwh"] = float(prefs.get("energy_rate_kwh", 0.15))
        history["currency"] = str(prefs.get("currency", "USD"))
        return web.json_response({"ok": True, **history})

    # --- Rooms ---

    async def handle_list_rooms(_: web.Request) -> web.Response:
        return web.json_response({"ok": True, "rooms": runtime.config.list_rooms()})

    async def handle_create_room(request: web.Request) -> web.Response:
        body = await _read_json(request)
        name = str(body.get("name") or "").strip()
        if not name:
            return web.json_response({"ok": False, "error": "Room name is required."}, status=400)
        room = runtime.config.create_room(name=name, icon=str(body.get("icon") or "home"))
        return web.json_response({"ok": True, "room": room, "rooms": runtime.config.list_rooms()})

    async def handle_patch_room(request: web.Request) -> web.Response:
        room_id = request.match_info["id"]
        body = await _read_json(request)
        room = runtime.config.update_room(room_id, body)
        if room is None:
            return web.json_response({"ok": False, "error": "Room not found."}, status=404)
        return web.json_response({"ok": True, "room": room, "rooms": runtime.config.list_rooms()})

    async def handle_delete_room(request: web.Request) -> web.Response:
        room_id = request.match_info["id"]
        if not runtime.config.delete_room(room_id):
            return web.json_response({"ok": False, "error": "Room not found."}, status=404)
        return web.json_response({"ok": True, "rooms": runtime.config.list_rooms()})

    async def handle_room_power(request: web.Request) -> web.Response:
        room_id = request.match_info["id"]
        body = await _read_json(request)
        on = bool(body.get("on", True))
        targets = [d for d in runtime.config.list_devices() if d.get("room_id") == room_id]
        results = await asyncio.gather(
            *(runtime.devices.perform_action(d["id"], "power", {"on": on}) for d in targets),
            return_exceptions=True,
        )
        ok_count = sum(1 for r in results if not isinstance(r, Exception))
        states = runtime.devices.get_cached_states()
        runtime.scheduler.attach_timers(states)
        return web.json_response({"ok": True, "applied_count": ok_count, "devices": states})

    # --- Scenes ---

    async def handle_list_scenes(_: web.Request) -> web.Response:
        return web.json_response({"ok": True, "scenes": runtime.scenes.list_scenes()})

    async def handle_save_scene(request: web.Request) -> web.Response:
        body = await _read_json(request)
        if "id" in request.match_info:
            body["id"] = request.match_info["id"]
        scene = runtime.scenes.save_scene(body)
        runtime.notify_tray()
        return web.json_response({"ok": True, "scene": scene, "scenes": runtime.scenes.list_scenes()})

    async def handle_capture_scene(request: web.Request) -> web.Response:
        body = await _read_json(request)
        name = str(body.get("name") or "").strip()
        if not name:
            return web.json_response({"ok": False, "error": "Scene name is required."}, status=400)
        scene = await runtime.scenes.capture_current_state(
            name=name,
            icon=str(body.get("icon") or "sparkles"),
            accent=str(body.get("accent") or "#6c8cff"),
            device_ids=body.get("device_ids"),
        )
        runtime.notify_tray()
        return web.json_response({"ok": True, "scene": scene, "scenes": runtime.scenes.list_scenes()})

    async def handle_delete_scene(request: web.Request) -> web.Response:
        scene_id = request.match_info["id"]
        if not runtime.scenes.delete_scene(scene_id):
            return web.json_response({"ok": False, "error": "Scene not found."}, status=404)
        runtime.notify_tray()
        return web.json_response({"ok": True, "scenes": runtime.scenes.list_scenes()})

    async def handle_apply_scene(request: web.Request) -> web.Response:
        scene_id = request.match_info["id"]
        try:
            res = await runtime.scenes.apply_scene(scene_id, source="ui")
            runtime.scheduler.attach_timers(res["devices"])
            await runtime.broadcast("scene_applied", {"scene": res["scene"], "devices": res["devices"]})
            return web.json_response({"ok": True, **res})
        except KeyError:
            return web.json_response({"ok": False, "error": "Scene not found."}, status=404)

    # --- Schedules & Hotkeys ---

    async def handle_list_schedules(_: web.Request) -> web.Response:
        return web.json_response({"ok": True, "schedules": runtime.config.list_schedules()})

    async def handle_save_schedule(request: web.Request) -> web.Response:
        body = await _read_json(request)
        if "id" in request.match_info:
            body["id"] = request.match_info["id"]
        sched = runtime.config.save_schedule(body)
        return web.json_response({"ok": True, "schedule": sched, "schedules": runtime.config.list_schedules()})

    async def handle_delete_schedule(request: web.Request) -> web.Response:
        sched_id = request.match_info["id"]
        if not runtime.config.delete_schedule(sched_id):
            return web.json_response({"ok": False, "error": "Schedule not found."}, status=404)
        return web.json_response({"ok": True, "schedules": runtime.config.list_schedules()})

    async def handle_get_hotkeys(_: web.Request) -> web.Response:
        return web.json_response(
            {
                "ok": True,
                "hotkeys": runtime.config.list_hotkeys(),
                "status": runtime.get_hotkey_status(),
            }
        )

    async def handle_put_hotkeys(request: web.Request) -> web.Response:
        body = await _read_json(request)
        items = body.get("hotkeys")
        if not isinstance(items, list):
            return web.json_response({"ok": False, "error": "hotkeys must be a list."}, status=400)
        saved = runtime.config.set_hotkeys(items)
        if runtime.on_hotkeys_changed:
            runtime.on_hotkeys_changed(saved)
        return web.json_response({"ok": True, "hotkeys": saved, "status": runtime.get_hotkey_status()})

    async def handle_diagnostics(_: web.Request) -> web.Response:
        return web.json_response({"ok": True, "diagnostics": runtime.devices.build_diagnostics()})

    async def handle_activity(_: web.Request) -> web.Response:
        return web.json_response({"ok": True, "activity": runtime.db.recent_activity(50)})

    async def handle_create_shortcut(_: web.Request) -> web.Response:
        ok, msg, path = create_desktop_shortcut()
        return web.json_response({"ok": ok, "message": msg, "path": path}, status=200 if ok else 500)

    async def handle_show_window(request: web.Request) -> web.Response:
        body = await _read_json(request)
        if runtime.instance_token and body.get("token") != runtime.instance_token:
            return web.json_response({"ok": False, "error": "Invalid instance token."}, status=403)
        if runtime.on_show_window:
            runtime.on_show_window(None)
        return web.json_response({"ok": True})

    async def handle_tray_open_main(request: web.Request) -> web.Response:
        body = await _read_json(request)
        view = str(body.get("view") or "dashboard")
        if runtime.on_hide_flyout:
            runtime.on_hide_flyout()
        if runtime.on_show_window:
            runtime.on_show_window(view)
        await runtime.broadcast("navigate", {"view": view})
        return web.json_response({"ok": True})

    async def handle_tray_hide(_: web.Request) -> web.Response:
        if runtime.on_hide_flyout:
            runtime.on_hide_flyout()
        return web.json_response({"ok": True})

    async def handle_tray_quit(_: web.Request) -> web.Response:
        if runtime.on_quit_app:
            asyncio.get_running_loop().call_later(0.05, runtime.on_quit_app)
        return web.json_response({"ok": True})

    # --- Route Table ---

    app.router.add_get("/", handle_index)
    app.router.add_get("/tray", handle_tray_page)
    app.router.add_get("/favicon.ico", handle_favicon)
    app.router.add_get("/ws", handle_ws)
    if static_dir.exists():
        app.router.add_static("/static/", static_dir, show_index=False)

    app.router.add_get("/api/status", handle_status)
    app.router.add_post("/api/onboarding/complete", handle_onboarding_complete)
    app.router.add_put("/api/settings", handle_update_settings)
    app.router.add_post("/api/credentials", handle_save_credentials)
    app.router.add_post("/api/credentials/test", handle_test_credentials)
    app.router.add_delete("/api/credentials", handle_delete_credentials)

    app.router.add_get("/api/devices", handle_get_devices)
    app.router.add_post("/api/devices/discover", handle_discover)
    app.router.add_post("/api/devices", handle_add_device)
    app.router.add_post("/api/devices/reorder", handle_reorder_devices)
    app.router.add_patch("/api/devices/{id}", handle_patch_device)
    app.router.add_delete("/api/devices/{id}", handle_delete_device)

    def _action_handler(action: str, child_param: str | None = None, feature_param: str | None = None) -> Any:
        async def _handler(request: web.Request) -> web.Response:
            extra: dict[str, Any] = {}
            if child_param:
                extra["child_id"] = request.match_info[child_param]
            if feature_param:
                extra["feature_id"] = request.match_info[feature_param]
            return await _run_device_action(request, action, extra or None)

        return _handler

    app.router.add_post("/api/devices/{id}/power", _action_handler("power"))
    app.router.add_post("/api/devices/{id}/brightness", _action_handler("brightness"))
    app.router.add_post("/api/devices/{id}/color", _action_handler("color"))
    app.router.add_post("/api/devices/{id}/temp", _action_handler("temp"))
    app.router.add_post("/api/devices/{id}/effect", _action_handler("effect"))
    app.router.add_post("/api/devices/{id}/status-led", _action_handler("status_led"))
    app.router.add_post("/api/devices/{id}/alarm", _action_handler("alarm"))
    app.router.add_post("/api/devices/{id}/child/{child_id}/power", _action_handler("child_power", child_param="child_id"))
    app.router.add_post("/api/devices/{id}/feature/{feature_id}", _action_handler("feature", feature_param="feature_id"))
    app.router.add_post("/api/devices/{id}/sleep-timer", handle_sleep_timer)
    app.router.add_get("/api/devices/{id}/energy", handle_device_energy)

    app.router.add_get("/api/rooms", handle_list_rooms)
    app.router.add_post("/api/rooms", handle_create_room)
    app.router.add_patch("/api/rooms/{id}", handle_patch_room)
    app.router.add_delete("/api/rooms/{id}", handle_delete_room)
    app.router.add_post("/api/rooms/{id}/power", handle_room_power)

    app.router.add_get("/api/scenes", handle_list_scenes)
    app.router.add_post("/api/scenes", handle_save_scene)
    app.router.add_post("/api/scenes/capture", handle_capture_scene)
    app.router.add_patch("/api/scenes/{id}", handle_save_scene)
    app.router.add_delete("/api/scenes/{id}", handle_delete_scene)
    app.router.add_post("/api/scenes/{id}/apply", handle_apply_scene)

    app.router.add_get("/api/schedules", handle_list_schedules)
    app.router.add_post("/api/schedules", handle_save_schedule)
    app.router.add_patch("/api/schedules/{id}", handle_save_schedule)
    app.router.add_delete("/api/schedules/{id}", handle_delete_schedule)

    app.router.add_get("/api/hotkeys", handle_get_hotkeys)
    app.router.add_put("/api/hotkeys", handle_put_hotkeys)
    app.router.add_get("/api/diagnostics", handle_diagnostics)
    app.router.add_get("/api/activity", handle_activity)
    app.router.add_post("/api/shortcut", handle_create_shortcut)
    app.router.add_post("/api/window/show", handle_show_window)
    app.router.add_post("/api/tray/open-main", handle_tray_open_main)
    app.router.add_post("/api/tray/hide", handle_tray_hide)
    app.router.add_post("/api/tray/quit", handle_tray_quit)

    return app
