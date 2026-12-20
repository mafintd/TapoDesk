"""Capability-driven adapter translating python-kasa devices into TapoDesk state."""

from __future__ import annotations

import asyncio
from typing import Any

from kasa import Device, DeviceType, Feature, Module
from kasa.interfaces import LightEffect

from tapodesk.devices.schema import normalize_device_id

DEVICE_TYPE_MAP: dict[DeviceType, str] = {
    DeviceType.Bulb: "bulb",
    DeviceType.LightStrip: "light_strip",
    DeviceType.Plug: "plug",
    DeviceType.Strip: "power_strip",
    DeviceType.StripSocket: "plug",
    DeviceType.WallSwitch: "switch",
    DeviceType.Dimmer: "dimmer",
    DeviceType.Hub: "hub",
    DeviceType.Sensor: "sensor",
    DeviceType.Fan: "fan",
    DeviceType.Thermostat: "thermostat",
    DeviceType.Camera: "camera",
    DeviceType.Chime: "hub",
    DeviceType.Doorbell: "camera",
    DeviceType.Vacuum: "other",
    DeviceType.Unknown: "other",
}


def classify_error(err: Exception) -> tuple[str, str]:
    """Return (error_code, user_friendly_message) in English."""
    msg = str(err)
    low = msg.lower()
    if any(k in low for k in ("authentication", "credential", "invalid", "auth", "unauthorized", "403")):
        return (
            "auth",
            "Authentication failed. Check your Tapo email/password and ensure "
            "Third-Party Compatibility is enabled in the Tapo app.",
        )
    if isinstance(err, asyncio.TimeoutError) or "timeout" in low or "timed out" in low:
        return (
            "timeout",
            "Device did not respond. It may be powered off or its local IP address changed.",
        )
    if "not configured" in low or "credentials" in low:
        return ("no_credentials", "Tapo/Kasa account credentials have not been configured yet.")
    if any(k in low for k in ("refused", "unreachable", "host is down", "no route", "cannot connect")):
        return ("unreachable", "Unable to reach device on the local network.")
    return ("unknown", f"Connection error: {msg[:110]}")


def _get_light_effect_module(dev: Device) -> Any | None:
    for mod_key in (Module.LightEffect, Module.SmartLightEffect, Module.IotLightEffect):
        mod = dev.modules.get(mod_key)
        if mod is not None:
            return mod
    return None


def _extract_sensors_from_features(dev: Device) -> list[dict[str, Any]]:
    sensors: list[dict[str, Any]] = []
    seen: set[str] = set()
    sensor_kinds = {
        "temperature": "temperature",
        "current_temperature": "temperature",
        "humidity": "humidity",
        "current_humidity": "humidity",
        "battery": "battery",
        "battery_level": "battery",
        "battery_low": "battery_low",
        "motion": "motion",
        "motion_detected": "motion",
        "contact": "contact",
        "is_open": "contact",
        "water_leak": "water_leak",
        "water_alert": "water_leak",
        "signal_level": "signal",
    }

    for fid, feat in (dev.features or {}).items():
        ftype = getattr(feat, "type", None)
        if ftype not in (Feature.Type.Sensor, Feature.Type.BinarySensor):
            continue
        if fid in ("rssi", "device_time", "cloud_connection", "overheated", "overloaded"):
            continue
        val = getattr(feat, "value", None)
        if val is None:
            continue
        unit = getattr(feat, "unit", None) or ""
        kind = "sensor"
        low_id = fid.lower()
        for token, mapped in sensor_kinds.items():
            if token in low_id:
                kind = mapped
                break
        if kind == "contact" and isinstance(val, bool):
            val = "Open" if val else "Closed"
        elif kind == "motion" and isinstance(val, bool):
            val = "Detected" if val else "Clear"
        elif kind == "water_leak" and isinstance(val, bool):
            val = "Leak Detected" if val else "Dry"
        elif isinstance(val, float):
            val = round(val, 1)

        if fid in seen:
            continue
        seen.add(fid)
        sensors.append(
            {
                "id": fid,
                "name": getattr(feat, "name", None) or fid.replace("_", " ").title(),
                "value": val,
                "unit": unit,
                "kind": kind,
            }
        )
    return sensors


def _extract_energy(dev: Device) -> dict[str, Any] | None:
    energy = dev.modules.get(Module.Energy)
    if energy is None:
        return None
    current_w = getattr(energy, "current_consumption", None)
    today_kwh = getattr(energy, "consumption_today", None)
    month_kwh = getattr(energy, "consumption_this_month", None)
    voltage = getattr(energy, "voltage", None)
    current_a = getattr(energy, "current", None)
    if all(v is None for v in (current_w, today_kwh, month_kwh)):
        return None
    return {
        "current_w": round(float(current_w), 2) if current_w is not None else 0.0,
        "today_kwh": round(float(today_kwh), 3) if today_kwh is not None else 0.0,
        "month_kwh": round(float(month_kwh), 3) if month_kwh is not None else 0.0,
        "voltage_v": round(float(voltage), 1) if voltage is not None else None,
        "current_a": round(float(current_a), 2) if current_a is not None else None,
    }


def _extract_light(dev: Device) -> dict[str, Any] | None:
    light = dev.modules.get(Module.Light)
    if light is None:
        return None

    brightness = int(light.brightness) if getattr(light, "brightness", None) is not None else 100
    is_color = bool(getattr(light, "is_color", False) or light.has_feature("hsv"))
    is_temp = bool(getattr(light, "is_variable_color_temp", False) or light.has_feature("color_temp"))
    is_dimmable = bool(getattr(light, "is_dimmable", True) or light.has_feature("brightness"))

    hsv = [0, 0, brightness]
    if is_color and getattr(light, "hsv", None) is not None:
        hsv = [int(light.hsv.hue), int(light.hsv.saturation), int(light.hsv.value)]

    temp_min, temp_max = 2500, 6500
    valid_range = getattr(light, "valid_temperature_range", None)
    if valid_range is not None:
        temp_min = int(valid_range.min)
        temp_max = int(valid_range.max)

    raw_temp = getattr(light, "color_temp", None)
    color_temp = int(raw_temp) if raw_temp and int(raw_temp) > 0 else 4000

    effects: list[str] = []
    active_effect: str | None = None
    effect_active = False
    eff_mod = _get_light_effect_module(dev)
    if eff_mod is not None:
        raw_list = getattr(eff_mod, "effect_list", None) or []
        off_sentinel = getattr(LightEffect, "LIGHT_EFFECTS_OFF", "Off")
        effects = [str(e) for e in raw_list if str(e) != off_sentinel]
        cur_eff = getattr(eff_mod, "effect", None)
        if cur_eff and str(cur_eff) != off_sentinel:
            active_effect = str(cur_eff)
            effect_active = True

    if effect_active:
        mode = "effect"
    elif is_color and hsv[1] > 10 and (not raw_temp or int(raw_temp) == 0):
        mode = "color"
    elif is_temp:
        mode = "temp"
    elif is_color:
        mode = "color"
    else:
        mode = "white"

    return {
        "brightness": brightness,
        "is_dimmable": is_dimmable,
        "is_color": is_color,
        "is_color_temp": is_temp,
        "hsv": hsv,
        "color_temp": color_temp,
        "temp_range": [temp_min, temp_max],
        "mode": mode,
        "effects": effects,
        "active_effect": active_effect,
        "effect_active": effect_active,
    }


def _extract_generic_features(dev: Device, device_type: str) -> list[dict[str, Any]]:
    """Expose writable/primary generic features for uncommon device types (Fan, Thermostat, etc.)."""
    if device_type in ("bulb", "light_strip", "plug", "power_strip", "hub"):
        return []
    handled_ids = {
        "state",
        "brightness",
        "hsv",
        "color_temp",
        "light_effect",
        "led",
        "rssi",
        "device_time",
        "reboot",
    }
    out: list[dict[str, Any]] = []
    for fid, feat in (dev.features or {}).items():
        if fid in handled_ids:
            continue
        category = getattr(feat, "category", None)
        if category == Feature.Category.Debug:
            continue
        ftype = getattr(feat, "type", None)
        type_map = {
            Feature.Type.Switch: "binary",
            Feature.Type.Number: "number",
            Feature.Type.Choice: "choice",
            Feature.Type.Action: "action",
            Feature.Type.Sensor: "sensor",
            Feature.Type.BinarySensor: "sensor",
        }
        mapped = type_map.get(ftype)
        if not mapped:
            continue
        writable = ftype in (
            Feature.Type.Switch,
            Feature.Type.Number,
            Feature.Type.Choice,
            Feature.Type.Action,
        )
        val = getattr(feat, "value", None)
        if isinstance(val, (dict, list)):
            continue
        out.append(
            {
                "id": fid,
                "name": getattr(feat, "name", None) or fid.replace("_", " ").title(),
                "type": mapped,
                "value": val,
                "unit": getattr(feat, "unit", None) or "",
                "min": getattr(feat, "minimum_value", None),
                "max": getattr(feat, "maximum_value", None),
                "choices": list(getattr(feat, "choices", None) or []),
                "writable": writable,
            }
        )
    return out[:12]


def extract_device_state(entry: dict[str, Any], dev: Device) -> dict[str, Any]:
    """Convert a connected python-kasa Device into TapoDesk's unified state schema."""
    raw_type = getattr(dev, "device_type", DeviceType.Unknown)
    device_type = DEVICE_TYPE_MAP.get(raw_type, "other")
    model = dev.model or entry.get("cached_model") or "Tapo"

    if device_type == "other" and dev.modules.get(Module.Light) is not None:
        device_type = "light_strip" if "L9" in model.upper() else "bulb"
    if device_type == "bulb" and "L9" in model.upper():
        device_type = "light_strip"

    light = _extract_light(dev)
    energy = _extract_energy(dev)
    sensors = _extract_sensors_from_features(dev)

    alarm_state = None
    alarm_mod = dev.modules.get(Module.Alarm)
    if alarm_mod is not None:
        alarm_state = {
            "active": bool(getattr(alarm_mod, "active", False)),
            "sounds": [str(s) for s in (getattr(alarm_mod, "alarm_sounds", None) or [])],
        }

    led_mod = dev.modules.get(Module.Led)
    status_led = bool(led_mod.led) if (led_mod is not None and getattr(led_mod, "led", None) is not None) else None

    auto_off = None
    auto_off_mod = dev.modules.get(Module.AutoOff)
    if auto_off_mod is not None:
        auto_off = {
            "enabled": bool(getattr(auto_off_mod, "enabled", False)),
            "delay_min": int(getattr(auto_off_mod, "delay", 0) or 0),
            "remaining_sec": None,
        }

    children: list[dict[str, Any]] = []
    for child in getattr(dev, "children", None) or []:
        c_type = DEVICE_TYPE_MAP.get(getattr(child, "device_type", DeviceType.Unknown), "other")
        c_has_power = c_type in ("plug", "bulb", "switch", "dimmer") or (
            "state" in (child.features or {}) and child.features["state"].type == Feature.Type.Switch
        )
        c_is_on = bool(child.is_on) if c_has_power and getattr(child, "is_on", None) is not None else None
        children.append(
            {
                "id": child.device_id or normalize_device_id(getattr(child, "mac", None), child.alias),
                "name": child.alias or child.model or "Sub-device",
                "model": child.model or "",
                "device_type": c_type,
                "online": bool(getattr(child, "is_on", True) is not None or child.features),
                "has_power": c_has_power,
                "is_on": c_is_on,
                "energy": _extract_energy(child),
                "sensors": _extract_sensors_from_features(child),
            }
        )

    has_power = device_type not in ("hub", "sensor") and (
        "state" in (dev.features or {}) or light is not None or device_type in ("plug", "power_strip", "switch", "dimmer")
    )
    is_on = bool(dev.is_on) if has_power else None

    capabilities: list[str] = []
    if has_power:
        capabilities.append("power")
    if light is not None:
        if light["is_dimmable"]:
            capabilities.append("brightness")
        if light["is_color"]:
            capabilities.append("color")
        if light["is_color_temp"]:
            capabilities.append("color_temp")
        if light["effects"]:
            capabilities.append("effects")
    if energy is not None:
        capabilities.append("energy")
    if children:
        capabilities.append("children")
    if sensors:
        capabilities.append("sensors")
    if alarm_state is not None:
        capabilities.append("alarm")
    if status_led is not None:
        capabilities.append("status_led")

    rssi_feat = (dev.features or {}).get("rssi")
    rssi = int(rssi_feat.value) if (rssi_feat is not None and rssi_feat.value is not None) else None
    hw_info = getattr(dev, "hw_info", None) or {}
    firmware = hw_info.get("sw_ver") or getattr(dev, "firmware_version", None)

    return {
        "id": entry["id"],
        "name": entry.get("name") or dev.alias or f"Tapo {model}",
        "alias": dev.alias or entry.get("name") or model,
        "ip": entry.get("ip") or dev.host,
        "mac": (getattr(dev, "mac", None) or entry.get("mac") or "").upper(),
        "model": model,
        "device_type": device_type,
        "room_id": entry.get("room_id"),
        "order": entry.get("order", 0),
        "online": True,
        "error": None,
        "error_code": None,
        "has_power": has_power,
        "is_on": is_on,
        "firmware": str(firmware) if firmware else None,
        "rssi": rssi,
        "capabilities": capabilities,
        "light": light,
        "energy": energy,
        "children": children,
        "sensors": sensors,
        "alarm": alarm_state,
        "status_led": status_led,
        "auto_off": auto_off,
        "features": _extract_generic_features(dev, device_type),
        "sleep_timer": None,
    }


async def execute_device_action(dev: Device, action: str, payload: dict[str, Any]) -> None:
    """Apply a normalized command to a connected python-kasa Device."""
    if action == "power":
        if payload.get("on", True):
            await dev.turn_on()
        else:
            await dev.turn_off()
        return

    if action == "child_power":
        child_id = str(payload.get("child_id") or "")
        on = bool(payload.get("on", True))
        for child in getattr(dev, "children", None) or []:
            cid = child.device_id or normalize_device_id(getattr(child, "mac", None), child.alias)
            if cid == child_id:
                if on:
                    await child.turn_on()
                else:
                    await child.turn_off()
                return
        raise ValueError(f"Child outlet/device '{child_id}' not found.")

    if action == "brightness":
        val = max(1, min(100, int(payload.get("brightness", 100))))
        light = dev.modules.get(Module.Light)
        if light is not None:
            await light.set_brightness(val)
        elif "brightness" in (dev.features or {}):
            await dev.features["brightness"].set_value(val)
        else:
            raise ValueError("Device does not support brightness control.")
        return

    if action == "color":
        light = dev.modules.get(Module.Light)
        if light is None:
            raise ValueError("Device does not support color control.")
        hue = max(0, min(360, int(payload.get("hue", 0))))
        sat = max(0, min(100, int(payload.get("saturation", 100))))
        bri = payload.get("brightness")
        if bri is None:
            bri = int(light.brightness) if light.brightness is not None else 100
        bri = max(1, min(100, int(bri)))
        await light.set_hsv(hue, sat, bri)
        return

    if action == "temp":
        light = dev.modules.get(Module.Light)
        if light is None:
            raise ValueError("Device does not support color temperature.")
        kelvin = int(payload.get("kelvin", 4000))
        valid_range = getattr(light, "valid_temperature_range", None)
        if valid_range is not None:
            kelvin = max(int(valid_range.min), min(int(valid_range.max), kelvin))
        else:
            kelvin = max(2500, min(6500, kelvin))
        bri = payload.get("brightness")
        await light.set_color_temp(kelvin, brightness=int(bri) if bri is not None else None)
        return

    if action == "effect":
        eff_mod = _get_light_effect_module(dev)
        if eff_mod is None:
            raise ValueError("Device does not support lighting effects.")
        effect_name = payload.get("effect")
        off_sentinel = getattr(LightEffect, "LIGHT_EFFECTS_OFF", "Off")
        if not effect_name or effect_name == off_sentinel:
            await eff_mod.set_effect(off_sentinel)
        else:
            await dev.turn_on()
            await eff_mod.set_effect(str(effect_name))
        return

    if action == "status_led":
        led_mod = dev.modules.get(Module.Led)
        if led_mod is None:
            raise ValueError("Device does not support status LED toggle.")
        await led_mod.set_led(bool(payload.get("enabled", True)))
        return

    if action == "alarm":
        alarm_mod = dev.modules.get(Module.Alarm)
        if alarm_mod is None:
            raise ValueError("Device does not have an alarm module.")
        if payload.get("active", True):
            sound = payload.get("sound")
            if sound:
                await alarm_mod.play(alarm_sound=str(sound))
            else:
                await alarm_mod.play()
        else:
            await alarm_mod.stop()
        return

    if action == "feature":
        fid = str(payload.get("feature_id") or "")
        feat = (dev.features or {}).get(fid)
        if feat is None:
            raise ValueError(f"Feature '{fid}' not found on device.")
        if feat.type == Feature.Type.Action:
            await feat.set_value(True)
        else:
            await feat.set_value(payload.get("value"))
        return

    raise ValueError(f"Unsupported action: {action}")
