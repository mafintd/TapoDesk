"""Custom scene creation, live state capture, and multi-device execution."""

from __future__ import annotations

import asyncio
import logging
from typing import Any

from tapodesk.config import ConfigStore
from tapodesk.database import HistoryDatabase
from tapodesk.devices.manager import DeviceManager

logger = logging.getLogger(__name__)


class SceneService:
    """Executes template and custom per-device scenes in parallel."""

    def __init__(
        self,
        config: ConfigStore,
        devices: DeviceManager,
        db: HistoryDatabase,
    ) -> None:
        self.config = config
        self.devices = devices
        self.db = db

    def list_scenes(self) -> list[dict[str, Any]]:
        return self.config.list_scenes()

    def save_scene(self, payload: dict[str, Any]) -> dict[str, Any]:
        return self.config.save_scene(payload)

    def delete_scene(self, scene_id: str) -> bool:
        return self.config.delete_scene(scene_id)

    async def capture_current_state(
        self,
        name: str,
        icon: str = "sparkles",
        accent: str = "#6c8cff",
        device_ids: list[str] | None = None,
    ) -> dict[str, Any]:
        """Snapshot current state of online controllable devices as a reusable scene."""
        states = await self.devices.fetch_all_states()
        selected_set = set(device_ids) if device_ids else None
        actions: list[dict[str, Any]] = []

        for st in states:
            if selected_set is not None and st["id"] not in selected_set:
                continue
            if not st.get("online") or not st.get("has_power"):
                continue

            act: dict[str, Any] = {
                "device_id": st["id"],
                "power": bool(st.get("is_on")),
            }
            light = st.get("light")
            if light and st.get("is_on"):
                if light.get("effect_active") and light.get("active_effect"):
                    act["effect"] = light["active_effect"]
                elif light.get("mode") == "color" and light.get("is_color"):
                    act["hsv"] = list(light["hsv"])
                elif light.get("is_color_temp"):
                    act["color_temp"] = int(light["color_temp"])
                    act["brightness"] = int(light["brightness"])
                elif light.get("is_dimmable"):
                    act["brightness"] = int(light["brightness"])
            actions.append(act)

        scene = self.config.save_scene(
            {
                "name": name.strip() or "Captured Scene",
                "icon": icon,
                "accent": accent,
                "builtin": False,
                "actions": actions,
            }
        )
        self.db.log_activity("scenes", f"Captured scene '{scene['name']}' ({len(actions)} devices)")
        return scene

    async def apply_scene(self, scene_id: str, source: str = "ui") -> dict[str, Any]:
        scene = self.config.get_scene(scene_id)
        if scene is None:
            # Also allow case-insensitive name lookup for CLI ergonomics
            for candidate in self.config.list_scenes():
                if candidate["name"].lower() == scene_id.lower():
                    scene = candidate
                    break
        if scene is None:
            raise KeyError(f"Scene '{scene_id}' not found.")

        entries = self.config.list_devices()
        states_by_id = {s["id"]: s for s in self.devices.get_cached_states()}

        # Build effective action per device_id (specific device_id overrides group target)
        planned: dict[str, dict[str, Any]] = {}
        for act in scene.get("actions", []):
            target = act.get("target")
            explicit_id = act.get("device_id")

            if explicit_id:
                if any(e["id"] == explicit_id for e in entries):
                    planned[explicit_id] = act
                continue

            for entry in entries:
                dev_id = entry["id"]
                cached_type = (states_by_id.get(dev_id) or {}).get("device_type") or entry.get("cached_type", "other")
                is_light = cached_type in ("bulb", "light_strip", "dimmer")
                matched = False
                if target == "all_devices":
                    matched = cached_type not in ("hub", "sensor")
                elif target == "all_lights":
                    matched = is_light
                elif target == "light_strips":
                    matched = cached_type == "light_strip"
                elif target == "bulbs":
                    matched = cached_type in ("bulb", "dimmer")
                elif isinstance(target, str) and target.startswith("room:"):
                    room_id = target.split(":", 1)[1]
                    matched = entry.get("room_id") == room_id and cached_type not in ("hub", "sensor")
                if matched:
                    planned[dev_id] = act

        async def _apply_one(dev_id: str, act: dict[str, Any]) -> dict[str, Any] | None:
            try:
                power = act.get("power")
                if power is False:
                    return await self.devices.perform_action(dev_id, "power", {"on": False})

                state: dict[str, Any] | None = None
                if power is True:
                    state = await self.devices.perform_action(dev_id, "power", {"on": True})

                caps = set((state or states_by_id.get(dev_id) or {}).get("capabilities") or [])
                effect = act.get("effect")
                hsv = act.get("hsv")
                color_temp = act.get("color_temp")
                brightness = act.get("brightness")

                if effect and (not caps or "effects" in caps):
                    state = await self.devices.perform_action(dev_id, "effect", {"effect": effect})
                elif hsv and isinstance(hsv, list) and len(hsv) >= 2:
                    if not caps or "color" in caps:
                        bri = hsv[2] if len(hsv) >= 3 else brightness
                        state = await self.devices.perform_action(
                            dev_id,
                            "color",
                            {"hue": hsv[0], "saturation": hsv[1], "brightness": bri},
                        )
                    elif "brightness" in caps and (len(hsv) >= 3 or brightness is not None):
                        state = await self.devices.perform_action(
                            dev_id,
                            "brightness",
                            {"brightness": hsv[2] if len(hsv) >= 3 else brightness},
                        )
                elif color_temp is not None:
                    if not caps or "color_temp" in caps:
                        state = await self.devices.perform_action(
                            dev_id,
                            "temp",
                            {"kelvin": color_temp, "brightness": brightness},
                        )
                    elif "brightness" in caps and brightness is not None:
                        state = await self.devices.perform_action(
                            dev_id,
                            "brightness",
                            {"brightness": brightness},
                        )
                elif brightness is not None and (not caps or "brightness" in caps):
                    state = await self.devices.perform_action(
                        dev_id,
                        "brightness",
                        {"brightness": brightness},
                    )
                return state
            except Exception as exc:
                logger.warning("Scene '%s' failed on device '%s': %s", scene["name"], dev_id, exc)
                return None

        results = await asyncio.gather(*(_apply_one(did, a) for did, a in planned.items()))
        applied = [r for r in results if r is not None]
        self.db.log_activity(source, f"Applied scene '{scene['name']}' ({len(applied)}/{len(planned)} devices)")
        return {
            "scene": scene,
            "applied_count": len(applied),
            "devices": self.devices.get_cached_states(),
        }
