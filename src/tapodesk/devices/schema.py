"""Unified capability-driven device state schema."""

from __future__ import annotations

from typing import Any


def normalize_device_id(mac: str | None = None, device_id: str | None = None, ip: str = "") -> str:
    """Derive a stable, filesystem/URL-safe device identifier."""
    if mac:
        cleaned = "".join(ch for ch in mac.lower() if ch.isalnum())
        if cleaned:
            return cleaned
    if device_id:
        cleaned = "".join(ch for ch in device_id.lower() if ch.isalnum() or ch in ("_", "-"))
        if cleaned:
            return cleaned[:32]
    safe_ip = ip.replace(".", "_").replace(":", "_")
    return f"manual_{safe_ip}" if safe_ip else "unknown"


def make_offline_state(
    entry: dict[str, Any],
    error: str,
    error_code: str = "unreachable",
) -> dict[str, Any]:
    """Build a consistent offline state dict from a stored config entry."""
    return {
        "id": entry["id"],
        "name": entry.get("name") or entry.get("ip") or "Tapo Device",
        "alias": entry.get("name") or "",
        "ip": entry.get("ip") or "",
        "mac": entry.get("mac") or "",
        "model": entry.get("cached_model") or "Tapo",
        "device_type": entry.get("cached_type") or "other",
        "room_id": entry.get("room_id"),
        "order": entry.get("order", 0),
        "online": False,
        "error": error,
        "error_code": error_code,
        "has_power": entry.get("cached_type") not in ("sensor",),
        "is_on": False,
        "firmware": None,
        "rssi": None,
        "capabilities": [],
        "light": None,
        "energy": None,
        "children": [],
        "sensors": [],
        "alarm": None,
        "status_led": None,
        "auto_off": None,
        "features": [],
        "sleep_timer": None,
    }
