"""Cross-platform system tray integration with quick per-device toggle menu."""

from __future__ import annotations

import contextlib
import logging
import sys
from collections.abc import Callable
from typing import Any

from tapodesk import APP_NAME
from tapodesk.desktop.icon import create_app_icon_image

logger = logging.getLogger(__name__)

DEVICE_BADGES: dict[str, str] = {
    "bulb": "💡",
    "light_strip": "🌈",
    "plug": "🔌",
    "power_strip": "⚡",
    "switch": "🔘",
    "dimmer": "🔆",
    "fan": "🌀",
    "thermostat": "🌡️",
}


def format_device_menu_label(device: dict[str, Any]) -> str:
    """Build a compact label with mini icon and power/offline state for the tray menu."""
    badge = DEVICE_BADGES.get(str(device.get("device_type") or ""), "💡")
    name = str(device.get("name") or device.get("model") or "Tapo Device")
    if not device.get("online", True):
        return f"{badge} {name}  (Offline)"
    status = "ON" if device.get("is_on") else "OFF"
    return f"{badge} {name}  —  {status}"


class TrayManager:
    """Manages the OS system tray icon with instant left/right-click device toggles."""

    def __init__(
        self,
        get_devices: Callable[[], list[dict[str, Any]]],
        get_scenes: Callable[[], list[dict[str, Any]]],
        on_toggle_device: Callable[[str, bool], None],
        on_toggle_flyout: Callable[[], None] | None,
        on_open: Callable[[], None],
        on_apply_scene: Callable[[str], None],
        on_quit: Callable[[], None],
    ) -> None:
        self.get_devices = get_devices
        self.get_scenes = get_scenes
        self.on_toggle_device = on_toggle_device
        self.on_toggle_flyout = on_toggle_flyout
        self.on_open = on_open
        self.on_apply_scene = on_apply_scene
        self.on_quit = on_quit
        self._icon: Any | None = None
        self._active = False
        self._last_signature: Any = None

    @property
    def active(self) -> bool:
        return self._active

    def _compute_signature(
        self,
        devices: list[dict[str, Any]],
        scenes: list[dict[str, Any]],
    ) -> tuple[Any, ...]:
        dev_sig = tuple(
            (d.get("id"), d.get("name"), bool(d.get("is_on")), bool(d.get("online")), d.get("device_type"))
            for d in devices
            if d.get("has_power", True)
        )
        scene_sig = tuple((s.get("id"), s.get("name")) for s in scenes[:10])
        return (dev_sig, scene_sig)

    def _build_menu(self) -> Any:
        import pystray

        devices = [d for d in self.get_devices() if d.get("has_power", True)]
        scenes = self.get_scenes()[:10]
        self._last_signature = self._compute_signature(devices, scenes)

        items: list[Any] = []

        # Quick per-device toggles directly at the top of the popup menu
        if devices:
            for dev in devices[:14]:
                dev_id = str(dev["id"])
                is_on = bool(dev.get("is_on"))
                online = bool(dev.get("online", True))
                label = format_device_menu_label(dev)
                items.append(
                    pystray.MenuItem(
                        label,
                        (lambda did, target_on: lambda *_: self.on_toggle_device(did, target_on))(dev_id, not is_on),
                        checked=(lambda cur_on: lambda _: cur_on)(is_on),
                        enabled=online,
                    )
                )
            items.append(pystray.Menu.SEPARATOR)
        else:
            items.append(pystray.MenuItem("No controllable devices yet", None, enabled=False))
            items.append(pystray.Menu.SEPARATOR)

        # Quick Scenes submenu + instant All On / All Off
        if scenes:
            scene_map = {s["id"]: s for s in scenes}
            if "all_on" in scene_map:
                items.append(pystray.MenuItem("☀️ All Lights On", lambda *_: self.on_apply_scene("all_on")))
            if "all_off" in scene_map:
                items.append(pystray.MenuItem("🌙 All Lights Off", lambda *_: self.on_apply_scene("all_off")))

            other_scenes = [s for s in scenes if s["id"] not in ("all_on", "all_off")]
            if other_scenes:
                scene_items = [
                    pystray.MenuItem(
                        f"✨ {sc['name']}",
                        (lambda s_id: lambda *_: self.on_apply_scene(s_id))(sc["id"]),
                    )
                    for sc in other_scenes
                ]
                items.append(pystray.MenuItem("✨ Scenes", pystray.Menu(*scene_items)))
            items.append(pystray.Menu.SEPARATOR)

        items.append(pystray.MenuItem(f"🖥️ Open {APP_NAME}", lambda *_: self.on_open()))
        items.append(pystray.MenuItem(f"✖ Quit {APP_NAME}", lambda *_: self.on_quit()))
        return pystray.Menu(*items)

    def start(self) -> bool:
        # On macOS, Cocoa requires both pywebview and pystray on the main thread.
        if sys.platform == "darwin":
            logger.info("Using macOS native Dock lifecycle alongside pywebview.")
            return False

        try:
            import pystray
        except ImportError:
            logger.info("pystray not installed; running without system tray.")
            return False

        try:
            image = create_app_icon_image(64)
            icon_cls: Any = pystray.Icon

            # On Windows, both left-click and right-click open the sleek dark floating flyout panel
            # (removing the legacy gray Win32 context menu completely).
            icon_menu: Any = self._build_menu()
            if sys.platform == "win32":
                from pystray._util import win32

                flyout_cb = self.on_toggle_flyout
                if flyout_cb is not None:
                    icon_menu = None

                class _QuickMenuIcon(pystray.Icon):
                    def _on_notify(self, wparam: Any, lparam: Any) -> Any:
                        if flyout_cb is not None and lparam in (win32.WM_LBUTTONUP, win32.WM_RBUTTONUP):
                            flyout_cb()
                            return
                        return super()._on_notify(wparam, lparam)

                icon_cls = _QuickMenuIcon

            self._icon = icon_cls(
                name=APP_NAME.lower(),
                icon=image,
                title=f"{APP_NAME} — Click for quick controls",
                menu=icon_menu,
            )
            self._icon.run_detached()
            self._active = True
            return True
        except Exception as exc:
            logger.warning("System tray unavailable: %s", exc)
            self._icon = None
            self._active = False
            return False

    def refresh(self, force: bool = False) -> None:
        if self._icon is None or not self._active:
            return
        # On Windows flyout mode, menu is None (the HTML flyout updates live over WebSocket)
        if sys.platform == "win32" and self.on_toggle_flyout is not None:
            return
        with contextlib.suppress(Exception):
            devices = [d for d in self.get_devices() if d.get("has_power", True)]
            scenes = self.get_scenes()[:10]
            sig = self._compute_signature(devices, scenes)
            if not force and sig == self._last_signature:
                return
            self._icon.menu = self._build_menu()
            self._icon.update_menu()

    def stop(self) -> None:
        if self._icon is not None:
            with contextlib.suppress(Exception):
                self._icon.stop()
            self._icon = None
        self._active = False
