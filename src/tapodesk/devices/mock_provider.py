"""Rich virtual Tapo/Kasa device provider for --demo mode and automated testing."""

from __future__ import annotations

import copy
import math
import time
from typing import Any


class MockDeviceProvider:
    """In-memory simulation of diverse Tapo devices across all supported categories."""

    def __init__(self) -> None:
        self._devices: dict[str, dict[str, Any]] = self._create_initial_devices()

    def _create_initial_devices(self) -> dict[str, dict[str, Any]]:
        return {
            "demo_l920": {
                "id": "demo_l920",
                "name": "Desk Ambient Strip",
                "alias": "Desk Ambient Strip",
                "ip": "192.168.1.101",
                "mac": "AA:BB:CC:00:01:01",
                "model": "L920",
                "device_type": "light_strip",
                "online": True,
                "error": None,
                "error_code": None,
                "has_power": True,
                "is_on": True,
                "firmware": "1.1.8 Build 240912",
                "rssi": -46,
                "capabilities": ["power", "brightness", "color", "color_temp", "effects"],
                "light": {
                    "brightness": 82,
                    "is_dimmable": True,
                    "is_color": True,
                    "is_color_temp": True,
                    "hsv": [275, 92, 82],
                    "color_temp": 4000,
                    "temp_range": [2500, 6500],
                    "mode": "color",
                    "effects": [
                        "Aurora",
                        "Candy Cane",
                        "Flicker",
                        "Ocean",
                        "Rainbow",
                        "Raindrop",
                        "Sunset",
                    ],
                    "active_effect": None,
                    "effect_active": False,
                },
                "energy": None,
                "children": [],
                "sensors": [],
                "alarm": None,
                "status_led": None,
                "auto_off": None,
                "features": [],
            },
            "demo_l530": {
                "id": "demo_l530",
                "name": "Main Desk Lamp",
                "alias": "Main Desk Lamp",
                "ip": "192.168.1.102",
                "mac": "AA:BB:CC:00:01:02",
                "model": "L530",
                "device_type": "bulb",
                "online": True,
                "error": None,
                "error_code": None,
                "has_power": True,
                "is_on": True,
                "firmware": "1.1.5 Build 240810",
                "rssi": -51,
                "capabilities": ["power", "brightness", "color", "color_temp"],
                "light": {
                    "brightness": 75,
                    "is_dimmable": True,
                    "is_color": True,
                    "is_color_temp": True,
                    "hsv": [210, 12, 75],
                    "color_temp": 4200,
                    "temp_range": [2500, 6500],
                    "mode": "temp",
                    "effects": [],
                    "active_effect": None,
                    "effect_active": False,
                },
                "energy": None,
                "children": [],
                "sensors": [],
                "alarm": None,
                "status_led": None,
                "auto_off": None,
                "features": [],
            },
            "demo_p115": {
                "id": "demo_p115",
                "name": "Workstation Plug",
                "alias": "Workstation Plug",
                "ip": "192.168.1.103",
                "mac": "AA:BB:CC:00:01:03",
                "model": "P115",
                "device_type": "plug",
                "online": True,
                "error": None,
                "error_code": None,
                "has_power": True,
                "is_on": True,
                "firmware": "1.3.2 Build 250114",
                "rssi": -49,
                "capabilities": ["power", "energy", "status_led"],
                "light": None,
                "energy": {
                    "current_w": 184.6,
                    "today_kwh": 2.41,
                    "month_kwh": 54.2,
                    "voltage_v": 231.4,
                    "current_a": 0.80,
                },
                "children": [],
                "sensors": [],
                "alarm": None,
                "status_led": True,
                "auto_off": {"enabled": False, "delay_min": 60, "remaining_sec": None},
                "features": [],
            },
            "demo_p300": {
                "id": "demo_p300",
                "name": "TV Media Strip",
                "alias": "TV Media Strip",
                "ip": "192.168.1.104",
                "mac": "AA:BB:CC:00:01:04",
                "model": "P300",
                "device_type": "power_strip",
                "online": True,
                "error": None,
                "error_code": None,
                "has_power": True,
                "is_on": True,
                "firmware": "1.2.1 Build 241103",
                "rssi": -54,
                "capabilities": ["power", "children", "status_led"],
                "light": None,
                "energy": None,
                "children": [
                    {
                        "id": "demo_p300_s1",
                        "name": "OLED TV",
                        "model": "P300",
                        "device_type": "plug",
                        "online": True,
                        "has_power": True,
                        "is_on": True,
                        "energy": None,
                        "sensors": [],
                    },
                    {
                        "id": "demo_p300_s2",
                        "name": "Soundbar",
                        "model": "P300",
                        "device_type": "plug",
                        "online": True,
                        "has_power": True,
                        "is_on": True,
                        "energy": None,
                        "sensors": [],
                    },
                    {
                        "id": "demo_p300_s3",
                        "name": "Game Console",
                        "model": "P300",
                        "device_type": "plug",
                        "online": True,
                        "has_power": True,
                        "is_on": False,
                        "energy": None,
                        "sensors": [],
                    },
                ],
                "sensors": [],
                "alarm": None,
                "status_led": True,
                "auto_off": None,
                "features": [],
            },
            "demo_l510": {
                "id": "demo_l510",
                "name": "Bedside Warm Bulb",
                "alias": "Bedside Warm Bulb",
                "ip": "192.168.1.105",
                "mac": "AA:BB:CC:00:01:05",
                "model": "L510",
                "device_type": "bulb",
                "online": True,
                "error": None,
                "error_code": None,
                "has_power": True,
                "is_on": False,
                "firmware": "1.1.2 Build 240415",
                "rssi": -58,
                "capabilities": ["power", "brightness"],
                "light": {
                    "brightness": 40,
                    "is_dimmable": True,
                    "is_color": False,
                    "is_color_temp": False,
                    "hsv": [0, 0, 40],
                    "color_temp": 2700,
                    "temp_range": [2700, 2700],
                    "mode": "white",
                    "effects": [],
                    "active_effect": None,
                    "effect_active": False,
                },
                "energy": None,
                "children": [],
                "sensors": [],
                "alarm": None,
                "status_led": None,
                "auto_off": None,
                "features": [],
            },
            "demo_h100": {
                "id": "demo_h100",
                "name": "Home Smart Hub",
                "alias": "Home Smart Hub",
                "ip": "192.168.1.106",
                "mac": "AA:BB:CC:00:01:06",
                "model": "H100",
                "device_type": "hub",
                "online": True,
                "error": None,
                "error_code": None,
                "has_power": False,
                "is_on": None,
                "firmware": "1.5.10 Build 250201",
                "rssi": -42,
                "capabilities": ["alarm", "children"],
                "light": None,
                "energy": None,
                "children": [
                    {
                        "id": "demo_t315",
                        "name": "Living Room Climate",
                        "model": "T315",
                        "device_type": "sensor",
                        "online": True,
                        "has_power": False,
                        "is_on": None,
                        "energy": None,
                        "sensors": [
                            {"id": "temperature", "name": "Temperature", "value": 22.4, "unit": "°C", "kind": "temperature"},
                            {"id": "humidity", "name": "Humidity", "value": 46, "unit": "%", "kind": "humidity"},
                            {"id": "battery", "name": "Battery", "value": 92, "unit": "%", "kind": "battery"},
                        ],
                    },
                    {
                        "id": "demo_t110",
                        "name": "Front Door Contact",
                        "model": "T110",
                        "device_type": "sensor",
                        "online": True,
                        "has_power": False,
                        "is_on": None,
                        "energy": None,
                        "sensors": [
                            {"id": "contact", "name": "Door", "value": "Closed", "unit": "", "kind": "contact"},
                            {"id": "battery", "name": "Battery", "value": 87, "unit": "%", "kind": "battery"},
                        ],
                    },
                ],
                "sensors": [],
                "alarm": {
                    "active": False,
                    "sounds": ["Doorbell 1", "Doorbell 2", "Alarm 1", "Phone Ring"],
                },
                "status_led": True,
                "auto_off": None,
                "features": [],
            },
        }

    def get_state(self, entry: dict[str, Any]) -> dict[str, Any]:
        dev_id = entry["id"]
        raw = self._devices.get(dev_id)
        if raw is None:
            # Dynamically materialize manually added demo devices
            raw = {
                "id": dev_id,
                "name": entry.get("name") or f"Tapo {entry.get('ip')}",
                "alias": entry.get("name") or f"Tapo {entry.get('ip')}",
                "ip": entry.get("ip", "192.168.1.200"),
                "mac": entry.get("mac") or "AA:BB:CC:00:99:01",
                "model": entry.get("cached_model") or "L530",
                "device_type": entry.get("cached_type") or "bulb",
                "online": True,
                "error": None,
                "error_code": None,
                "has_power": True,
                "is_on": True,
                "firmware": "1.1.0",
                "rssi": -50,
                "capabilities": ["power", "brightness", "color", "color_temp"],
                "light": {
                    "brightness": 80,
                    "is_dimmable": True,
                    "is_color": True,
                    "is_color_temp": True,
                    "hsv": [220, 70, 80],
                    "color_temp": 4000,
                    "temp_range": [2500, 6500],
                    "mode": "temp",
                    "effects": [],
                    "active_effect": None,
                    "effect_active": False,
                },
                "energy": None,
                "children": [],
                "sensors": [],
                "alarm": None,
                "status_led": None,
                "auto_off": None,
                "features": [],
            }
            self._devices[dev_id] = raw

        state = copy.deepcopy(raw)
        state["name"] = entry.get("name") or state["name"]
        state["ip"] = entry.get("ip") or state["ip"]
        state["room_id"] = entry.get("room_id")
        state["order"] = entry.get("order", 0)

        # Gentle realistic fluctuation for demo energy plug
        if state.get("energy") is not None:
            if state["is_on"]:
                fluct = 12.0 * math.sin(time.time() / 9.0)
                w = round(max(15.0, 184.6 + fluct), 1)
                state["energy"]["current_w"] = w
                state["energy"]["current_a"] = round(w / 231.4, 2)
            else:
                state["energy"]["current_w"] = 0.0
                state["energy"]["current_a"] = 0.0
        return state

    def discover_entries(self) -> list[dict[str, Any]]:
        entries = []
        for idx, d in enumerate(self._devices.values()):
            entries.append(
                {
                    "id": d["id"],
                    "name": d["name"],
                    "ip": d["ip"],
                    "mac": d["mac"],
                    "cached_type": d["device_type"],
                    "cached_model": d["model"],
                    "order": idx,
                }
            )
        return entries

    def set_power(self, dev_id: str, on: bool) -> None:
        d = self._devices[dev_id]
        if d["has_power"]:
            d["is_on"] = bool(on)
            if d["device_type"] == "power_strip":
                for c in d["children"]:
                    c["is_on"] = bool(on)

    def set_child_power(self, dev_id: str, child_id: str, on: bool) -> None:
        d = self._devices[dev_id]
        for c in d["children"]:
            if c["id"] == child_id:
                c["is_on"] = bool(on)
                break
        if d["device_type"] == "power_strip":
            d["is_on"] = any(c["is_on"] for c in d["children"])

    def set_brightness(self, dev_id: str, brightness: int) -> None:
        d = self._devices[dev_id]
        val = max(1, min(100, int(brightness)))
        if d.get("light"):
            d["is_on"] = True
            d["light"]["brightness"] = val
            d["light"]["hsv"][2] = val

    def set_color(self, dev_id: str, hue: int, saturation: int, brightness: int | None = None) -> None:
        d = self._devices[dev_id]
        if d.get("light") and d["light"]["is_color"]:
            d["is_on"] = True
            bri = max(1, min(100, int(brightness))) if brightness is not None else d["light"]["brightness"]
            d["light"]["hsv"] = [max(0, min(360, int(hue))), max(0, min(100, int(saturation))), bri]
            d["light"]["brightness"] = bri
            d["light"]["mode"] = "color"
            d["light"]["effect_active"] = False
            d["light"]["active_effect"] = None

    def set_color_temp(self, dev_id: str, kelvin: int, brightness: int | None = None) -> None:
        d = self._devices[dev_id]
        if d.get("light") and d["light"]["is_color_temp"]:
            d["is_on"] = True
            lo, hi = d["light"]["temp_range"]
            d["light"]["color_temp"] = max(lo, min(hi, int(kelvin)))
            if brightness is not None:
                d["light"]["brightness"] = max(1, min(100, int(brightness)))
            d["light"]["mode"] = "temp"
            d["light"]["effect_active"] = False
            d["light"]["active_effect"] = None

    def set_effect(self, dev_id: str, effect_name: str | None) -> None:
        d = self._devices[dev_id]
        if d.get("light") and d["light"]["effects"]:
            if effect_name and effect_name in d["light"]["effects"]:
                d["is_on"] = True
                d["light"]["active_effect"] = effect_name
                d["light"]["effect_active"] = True
                d["light"]["mode"] = "effect"
            else:
                d["light"]["active_effect"] = None
                d["light"]["effect_active"] = False
                d["light"]["mode"] = "color"

    def set_status_led(self, dev_id: str, enabled: bool) -> None:
        d = self._devices[dev_id]
        if d.get("status_led") is not None:
            d["status_led"] = bool(enabled)

    def trigger_alarm(self, dev_id: str, active: bool, sound: str | None = None) -> None:
        d = self._devices[dev_id]
        if d.get("alarm") is not None:
            d["alarm"]["active"] = bool(active)
