"""Application configuration persistence using platformdirs and atomic writes."""

from __future__ import annotations

import contextlib
import copy
import json
import os
import tempfile
import threading
import uuid
from pathlib import Path
from typing import Any

from platformdirs import user_config_dir, user_data_dir

from tapodesk import APP_NAME

SCHEMA_VERSION = 1


def get_config_dir() -> Path:
    """Return OS-appropriate config directory (overridable via TAPODESK_CONFIG_DIR)."""
    override = os.environ.get("TAPODESK_CONFIG_DIR")
    path = Path(override) if override else Path(user_config_dir(APP_NAME, appauthor=False))
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_data_dir() -> Path:
    """Return OS-appropriate data directory (overridable via TAPODESK_DATA_DIR)."""
    override = os.environ.get("TAPODESK_DATA_DIR")
    path = Path(override) if override else Path(user_data_dir(APP_NAME, appauthor=False))
    path.mkdir(parents=True, exist_ok=True)
    return path


def default_scenes() -> list[dict[str, Any]]:
    """Starter scene templates that users can edit or delete freely."""
    return [
        {
            "id": "all_on",
            "name": "All On",
            "icon": "sun",
            "accent": "#fbbf24",
            "builtin": True,
            "scope": "all_lights",
            "actions": [{"target": "all_lights", "power": True}],
        },
        {
            "id": "all_off",
            "name": "All Off",
            "icon": "moon",
            "accent": "#94a3b8",
            "builtin": True,
            "scope": "all_lights",
            "actions": [{"target": "all_lights", "power": False}],
        },
        {
            "id": "focus",
            "name": "Focus",
            "icon": "zap",
            "accent": "#60a5fa",
            "builtin": True,
            "scope": "all_lights",
            "actions": [
                {
                    "target": "all_lights",
                    "power": True,
                    "brightness": 90,
                    "color_temp": 5000,
                }
            ],
        },
        {
            "id": "warm_evening",
            "name": "Warm Evening",
            "icon": "flame",
            "accent": "#f59e0b",
            "builtin": True,
            "scope": "all_lights",
            "actions": [
                {
                    "target": "all_lights",
                    "power": True,
                    "brightness": 55,
                    "color_temp": 2700,
                }
            ],
        },
        {
            "id": "gaming",
            "name": "Gaming",
            "icon": "gamepad",
            "accent": "#a855f7",
            "builtin": True,
            "scope": "all_lights",
            "actions": [
                {
                    "target": "light_strips",
                    "power": True,
                    "hsv": [275, 95, 80],
                },
                {
                    "target": "bulbs",
                    "power": True,
                    "hsv": [220, 85, 35],
                },
            ],
        },
        {
            "id": "cinema",
            "name": "Cinema",
            "icon": "film",
            "accent": "#f97316",
            "builtin": True,
            "scope": "all_lights",
            "actions": [
                {
                    "target": "light_strips",
                    "power": True,
                    "hsv": [24, 90, 22],
                },
                {
                    "target": "bulbs",
                    "power": False,
                },
            ],
        },
    ]


def default_config() -> dict[str, Any]:
    """Return a clean initial configuration with zero personal data."""
    return {
        "schema_version": SCHEMA_VERSION,
        "onboarding_completed": False,
        "account": {
            "email": "",
        },
        "preferences": {
            "minimize_to_tray": False,
            "start_on_login": False,
            "start_minimized": False,
            "poll_interval_sec": 12,
            "energy_poll_interval_sec": 60,
            "energy_rate_kwh": 0.15,
            "currency": "USD",
            "startup_scene_id": None,
            "theme": "dark",
            "port": 8765,
        },
        "rooms": [],
        "devices": [],
        "scenes": default_scenes(),
        "schedules": [],
        "hotkeys": [],
    }


def _deep_merge_defaults(base: dict[str, Any], incoming: dict[str, Any]) -> dict[str, Any]:
    result = copy.deepcopy(base)
    for key, val in incoming.items():
        if key in result and isinstance(result[key], dict) and isinstance(val, dict):
            result[key] = _deep_merge_defaults(result[key], val)
        else:
            result[key] = val
    return result


class ConfigStore:
    """Thread-safe JSON config store with atomic disk writes."""

    def __init__(self, config_path: Path | None = None, demo_mode: bool = False) -> None:
        self.demo_mode = demo_mode
        if config_path is not None:
            self.path = config_path
        elif demo_mode:
            self.path = get_config_dir() / "demo-config.json"
        else:
            self.path = get_config_dir() / "config.json"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._data: dict[str, Any] = self._load_from_disk()

    def _load_from_disk(self) -> dict[str, Any]:
        defaults = default_config()
        if self.demo_mode:
            return self._build_demo_config()
        if not self.path.exists():
            self._atomic_write(defaults)
            return defaults
        try:
            with open(self.path, encoding="utf-8") as f:
                raw = json.load(f)
            if not isinstance(raw, dict):
                return defaults
            # Strip any accidentally persisted plaintext password field
            raw.pop("password", None)
            if isinstance(raw.get("account"), dict):
                raw["account"].pop("password", None)
            merged = _deep_merge_defaults(defaults, raw)
            merged["schema_version"] = SCHEMA_VERSION
            return merged
        except Exception:
            return defaults

    @staticmethod
    def _build_demo_config() -> dict[str, Any]:
        cfg = default_config()
        cfg["onboarding_completed"] = True
        cfg["account"]["email"] = "demo@tapodesk.local"
        cfg["rooms"] = [
            {"id": "desk", "name": "Desk Setup", "icon": "monitor", "order": 0},
            {"id": "living", "name": "Living Room", "icon": "sofa", "order": 1},
            {"id": "bedroom", "name": "Bedroom", "icon": "bed", "order": 2},
        ]
        cfg["devices"] = [
            {
                "id": "demo_l920",
                "name": "Desk Ambient Strip",
                "ip": "192.168.1.101",
                "mac": "AA:BB:CC:00:01:01",
                "room_id": "desk",
                "order": 0,
                "cached_type": "light_strip",
                "cached_model": "L920",
            },
            {
                "id": "demo_l530",
                "name": "Main Desk Lamp",
                "ip": "192.168.1.102",
                "mac": "AA:BB:CC:00:01:02",
                "room_id": "desk",
                "order": 1,
                "cached_type": "bulb",
                "cached_model": "L530",
            },
            {
                "id": "demo_p115",
                "name": "Workstation Plug",
                "ip": "192.168.1.103",
                "mac": "AA:BB:CC:00:01:03",
                "room_id": "desk",
                "order": 2,
                "cached_type": "plug",
                "cached_model": "P115",
            },
            {
                "id": "demo_p300",
                "name": "TV Media Strip",
                "ip": "192.168.1.104",
                "mac": "AA:BB:CC:00:01:04",
                "room_id": "living",
                "order": 3,
                "cached_type": "power_strip",
                "cached_model": "P300",
            },
            {
                "id": "demo_l510",
                "name": "Bedside Warm Bulb",
                "ip": "192.168.1.105",
                "mac": "AA:BB:CC:00:01:05",
                "room_id": "bedroom",
                "order": 4,
                "cached_type": "bulb",
                "cached_model": "L510",
            },
            {
                "id": "demo_h100",
                "name": "Home Smart Hub",
                "ip": "192.168.1.106",
                "mac": "AA:BB:CC:00:01:06",
                "room_id": "living",
                "order": 5,
                "cached_type": "hub",
                "cached_model": "H100",
            },
        ]
        cfg["schedules"] = [
            {
                "id": "sched_morning",
                "name": "Weekday Focus",
                "enabled": True,
                "days": [0, 1, 2, 3, 4],
                "time": "08:30",
                "target_type": "scene",
                "target_id": "focus",
                "last_run": None,
            },
            {
                "id": "sched_evening",
                "name": "Evening Wind-down",
                "enabled": True,
                "days": [0, 1, 2, 3, 4, 5, 6],
                "time": "21:30",
                "target_type": "scene",
                "target_id": "warm_evening",
                "last_run": None,
            },
        ]
        cfg["hotkeys"] = [
            {
                "id": "hk_gaming",
                "combo": "ctrl+alt+1",
                "action_type": "scene",
                "target_id": "gaming",
                "label": "Gaming Scene",
            },
            {
                "id": "hk_all_off",
                "combo": "ctrl+alt+0",
                "action_type": "scene",
                "target_id": "all_off",
                "label": "All Lights Off",
            },
        ]
        return cfg

    def _atomic_write(self, data: dict[str, Any]) -> None:
        if self.demo_mode:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(dir=str(self.path.parent), suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp_name, self.path)
        except Exception:
            with contextlib.suppress(OSError):
                os.unlink(tmp_name)
            raise

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return copy.deepcopy(self._data)

    def save(self) -> None:
        with self._lock:
            self._atomic_write(self._data)

    def get(self, key: str, default: Any = None) -> Any:
        with self._lock:
            return copy.deepcopy(self._data.get(key, default))

    def update_preferences(self, patch: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            prefs = self._data["preferences"]
            for key, value in patch.items():
                if key in prefs:
                    prefs[key] = value
            self._atomic_write(self._data)
            return copy.deepcopy(prefs)

    def set_account_email(self, email: str) -> None:
        with self._lock:
            self._data["account"]["email"] = email.strip()
            self._atomic_write(self._data)

    def set_onboarding_completed(self, completed: bool = True) -> None:
        with self._lock:
            self._data["onboarding_completed"] = bool(completed)
            self._atomic_write(self._data)

    # --- Devices ---

    def list_devices(self) -> list[dict[str, Any]]:
        with self._lock:
            devices = copy.deepcopy(self._data["devices"])
            devices.sort(key=lambda d: (d.get("order", 9999), d.get("name", "").lower()))
            return devices

    def get_device(self, device_id: str) -> dict[str, Any] | None:
        with self._lock:
            for d in self._data["devices"]:
                if d["id"] == device_id:
                    return copy.deepcopy(d)
            return None

    def upsert_device(self, entry: dict[str, Any]) -> dict[str, Any]:
        """Insert or update a device record, matching by stable ID, MAC, or IP."""
        with self._lock:
            devices = self._data["devices"]
            mac = (entry.get("mac") or "").upper()
            dev_id = entry.get("id")
            ip = (entry.get("ip") or "").strip()

            existing = None
            for d in devices:
                if dev_id and d["id"] == dev_id:
                    existing = d
                    break
            if existing is None and mac:
                for d in devices:
                    if (d.get("mac") or "").upper() == mac:
                        existing = d
                        break
            if existing is None and ip:
                for d in devices:
                    if d.get("ip") == ip and not (mac and d.get("mac") and d["mac"].upper() != mac):
                        existing = d
                        break

            if existing is not None:
                # If a manual IP entry gains a real MAC-based ID, migrate cleanly
                if mac and existing["id"].startswith("manual_") and dev_id and not dev_id.startswith("manual_"):
                    old_id = existing["id"]
                    existing["id"] = dev_id
                    self._remap_device_id(old_id, dev_id)
                for key in ("ip", "mac", "cached_type", "cached_model"):
                    if entry.get(key):
                        existing[key] = entry[key]
                if entry.get("name") and not existing.get("custom_name"):
                    existing["name"] = entry["name"]
                self._atomic_write(self._data)
                return copy.deepcopy(existing)

            record = {
                "id": dev_id or f"manual_{uuid.uuid4().hex[:10]}",
                "name": entry.get("name") or f"Tapo {entry.get('cached_model') or ip}",
                "custom_name": bool(entry.get("custom_name", False)),
                "ip": ip,
                "mac": mac,
                "room_id": entry.get("room_id"),
                "order": entry.get("order", len(devices)),
                "cached_type": entry.get("cached_type", "other"),
                "cached_model": entry.get("cached_model", "Tapo"),
            }
            devices.append(record)
            self._atomic_write(self._data)
            return copy.deepcopy(record)

    def _remap_device_id(self, old_id: str, new_id: str) -> None:
        for scene in self._data.get("scenes", []):
            for action in scene.get("actions", []):
                if action.get("device_id") == old_id:
                    action["device_id"] = new_id
        for sched in self._data.get("schedules", []):
            if sched.get("target_type") == "device" and sched.get("target_id") == old_id:
                sched["target_id"] = new_id
        for hk in self._data.get("hotkeys", []):
            if hk.get("action_type") == "device_toggle" and hk.get("target_id") == old_id:
                hk["target_id"] = new_id

    def update_device(self, device_id: str, patch: dict[str, Any]) -> dict[str, Any] | None:
        with self._lock:
            for d in self._data["devices"]:
                if d["id"] == device_id:
                    if "name" in patch and str(patch["name"]).strip():
                        d["name"] = str(patch["name"]).strip()
                        d["custom_name"] = True
                    if "ip" in patch and str(patch["ip"]).strip():
                        d["ip"] = str(patch["ip"]).strip()
                    if "room_id" in patch:
                        d["room_id"] = patch["room_id"] or None
                    if "order" in patch and isinstance(patch["order"], int):
                        d["order"] = patch["order"]
                    self._atomic_write(self._data)
                    return copy.deepcopy(d)
            return None

    def delete_device(self, device_id: str) -> bool:
        with self._lock:
            before = len(self._data["devices"])
            self._data["devices"] = [d for d in self._data["devices"] if d["id"] != device_id]
            changed = len(self._data["devices"]) != before
            if changed:
                self._atomic_write(self._data)
            return changed

    def reorder_devices(self, ordered_ids: list[str]) -> list[dict[str, Any]]:
        with self._lock:
            order_map = {dev_id: idx for idx, dev_id in enumerate(ordered_ids)}
            next_idx = len(ordered_ids)
            for d in self._data["devices"]:
                if d["id"] in order_map:
                    d["order"] = order_map[d["id"]]
                else:
                    d["order"] = next_idx
                    next_idx += 1
            self._atomic_write(self._data)
            return self.list_devices()

    # --- Rooms ---

    def list_rooms(self) -> list[dict[str, Any]]:
        with self._lock:
            rooms = copy.deepcopy(self._data["rooms"])
            rooms.sort(key=lambda r: (r.get("order", 9999), r.get("name", "").lower()))
            return rooms

    def create_room(self, name: str, icon: str = "home") -> dict[str, Any]:
        with self._lock:
            room = {
                "id": f"room_{uuid.uuid4().hex[:8]}",
                "name": name.strip(),
                "icon": icon or "home",
                "order": len(self._data["rooms"]),
            }
            self._data["rooms"].append(room)
            self._atomic_write(self._data)
            return copy.deepcopy(room)

    def update_room(self, room_id: str, patch: dict[str, Any]) -> dict[str, Any] | None:
        with self._lock:
            for r in self._data["rooms"]:
                if r["id"] == room_id:
                    if "name" in patch and str(patch["name"]).strip():
                        r["name"] = str(patch["name"]).strip()
                    if "icon" in patch and patch["icon"]:
                        r["icon"] = str(patch["icon"])
                    if "order" in patch and isinstance(patch["order"], int):
                        r["order"] = patch["order"]
                    self._atomic_write(self._data)
                    return copy.deepcopy(r)
            return None

    def delete_room(self, room_id: str) -> bool:
        with self._lock:
            before = len(self._data["rooms"])
            self._data["rooms"] = [r for r in self._data["rooms"] if r["id"] != room_id]
            if len(self._data["rooms"]) != before:
                for d in self._data["devices"]:
                    if d.get("room_id") == room_id:
                        d["room_id"] = None
                self._atomic_write(self._data)
                return True
            return False

    # --- Scenes ---

    def list_scenes(self) -> list[dict[str, Any]]:
        with self._lock:
            return copy.deepcopy(self._data["scenes"])

    def get_scene(self, scene_id: str) -> dict[str, Any] | None:
        with self._lock:
            for s in self._data["scenes"]:
                if s["id"] == scene_id:
                    return copy.deepcopy(s)
            return None

    def save_scene(self, scene: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            scene_id = scene.get("id") or f"scene_{uuid.uuid4().hex[:8]}"
            record = {
                "id": scene_id,
                "name": str(scene.get("name") or "Untitled Scene").strip(),
                "icon": str(scene.get("icon") or "sparkles"),
                "accent": str(scene.get("accent") or "#6c8cff"),
                "builtin": bool(scene.get("builtin", False)),
                "actions": copy.deepcopy(scene.get("actions") or []),
            }
            for idx, existing in enumerate(self._data["scenes"]):
                if existing["id"] == scene_id:
                    self._data["scenes"][idx] = record
                    self._atomic_write(self._data)
                    return copy.deepcopy(record)
            self._data["scenes"].append(record)
            self._atomic_write(self._data)
            return copy.deepcopy(record)

    def delete_scene(self, scene_id: str) -> bool:
        with self._lock:
            before = len(self._data["scenes"])
            self._data["scenes"] = [s for s in self._data["scenes"] if s["id"] != scene_id]
            changed = len(self._data["scenes"]) != before
            if changed:
                self._atomic_write(self._data)
            return changed

    # --- Schedules ---

    def list_schedules(self) -> list[dict[str, Any]]:
        with self._lock:
            return copy.deepcopy(self._data["schedules"])

    def save_schedule(self, schedule: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            sched_id = schedule.get("id") or f"sched_{uuid.uuid4().hex[:8]}"
            days = sorted({int(d) for d in schedule.get("days", [0, 1, 2, 3, 4, 5, 6]) if 0 <= int(d) <= 6})
            record = {
                "id": sched_id,
                "name": str(schedule.get("name") or "Schedule").strip(),
                "enabled": bool(schedule.get("enabled", True)),
                "days": days or [0, 1, 2, 3, 4, 5, 6],
                "time": str(schedule.get("time") or "08:00"),
                "target_type": str(schedule.get("target_type") or "scene"),
                "target_id": str(schedule.get("target_id") or ""),
                "action": schedule.get("action"),
                "last_run": schedule.get("last_run"),
            }
            for idx, existing in enumerate(self._data["schedules"]):
                if existing["id"] == sched_id:
                    if "last_run" not in schedule:
                        record["last_run"] = existing.get("last_run")
                    self._data["schedules"][idx] = record
                    self._atomic_write(self._data)
                    return copy.deepcopy(record)
            self._data["schedules"].append(record)
            self._atomic_write(self._data)
            return copy.deepcopy(record)

    def delete_schedule(self, schedule_id: str) -> bool:
        with self._lock:
            before = len(self._data["schedules"])
            self._data["schedules"] = [s for s in self._data["schedules"] if s["id"] != schedule_id]
            changed = len(self._data["schedules"]) != before
            if changed:
                self._atomic_write(self._data)
            return changed

    def mark_schedule_run(self, schedule_id: str, iso_timestamp: str) -> None:
        with self._lock:
            for s in self._data["schedules"]:
                if s["id"] == schedule_id:
                    s["last_run"] = iso_timestamp
                    self._atomic_write(self._data)
                    return

    # --- Hotkeys ---

    def list_hotkeys(self) -> list[dict[str, Any]]:
        with self._lock:
            return copy.deepcopy(self._data["hotkeys"])

    def set_hotkeys(self, hotkeys: list[dict[str, Any]]) -> list[dict[str, Any]]:
        with self._lock:
            cleaned = []
            for hk in hotkeys:
                combo = str(hk.get("combo") or "").strip().lower()
                if not combo:
                    continue
                cleaned.append(
                    {
                        "id": hk.get("id") or f"hk_{uuid.uuid4().hex[:8]}",
                        "combo": combo,
                        "action_type": str(hk.get("action_type") or "scene"),
                        "target_id": str(hk.get("target_id") or ""),
                        "label": str(hk.get("label") or combo),
                    }
                )
            self._data["hotkeys"] = cleaned
            self._atomic_write(self._data)
            return copy.deepcopy(cleaned)
