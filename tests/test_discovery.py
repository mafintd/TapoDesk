"""Tests for hybrid Broadcast + Unicast LAN discovery."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from kasa import DeviceType, Feature, Module

from tapodesk.config import ConfigStore
from tapodesk.credentials import CredentialStore
from tapodesk.devices import manager as dm_mod
from tapodesk.devices.manager import DeviceManager


def _mock_kasa_bulb(model: str, alias: str, ip: str, mac: str):
    light = SimpleNamespace(
        brightness=80,
        is_color=True,
        is_variable_color_temp=True,
        is_dimmable=True,
        hsv=SimpleNamespace(hue=0, saturation=0, value=80),
        color_temp=4000,
        valid_temperature_range=SimpleNamespace(min=2500, max=6500),
        has_feature=lambda _: True,
    )
    return SimpleNamespace(
        device_type=DeviceType.Bulb,
        model=model,
        alias=alias,
        host=ip,
        mac=mac,
        device_id=mac,
        is_on=True,
        modules={Module.Light: light},
        features={"state": SimpleNamespace(type=Feature.Type.Switch, value=True)},
        children=[],
        hw_info={},
        update=AsyncMock(),
        disconnect=AsyncMock(),
    )


@pytest.mark.asyncio
async def test_hybrid_discovery_finds_bulbs_missed_by_udp_broadcast(
    tmp_config: ConfigStore,
    mem_cred_store: CredentialStore,
    monkeypatch: pytest.MonkeyPatch,
):
    l920 = _mock_kasa_bulb("L920", "Desk Strip", "192.168.1.4", "AA:BB:CC:00:00:01")
    l530 = _mock_kasa_bulb("L530E", "Room Bulb 1", "192.168.1.5", "AA:BB:CC:00:00:02")
    l535 = _mock_kasa_bulb("L535E", "Room Bulb 2", "192.168.1.6", "AA:BB:CC:00:00:03")

    # Simulate router dropping UDP broadcast for L530E & L535E
    monkeypatch.setattr(dm_mod.Discover, "discover", AsyncMock(return_value={"192.168.1.4": l920}))
    monkeypatch.setattr(dm_mod, "_detect_local_ipv4", lambda: "192.168.1.7")
    monkeypatch.setattr(
        dm_mod,
        "_sweep_tapo_kasa_candidates",
        AsyncMock(return_value=["192.168.1.1", "192.168.1.4", "192.168.1.5", "192.168.1.6"]),
    )

    async def fake_discover_single(ip: str, **kwargs):
        if ip == "192.168.1.5":
            return l530
        if ip == "192.168.1.6":
            return l535
        raise TimeoutError("Not a Tapo device")

    monkeypatch.setattr(dm_mod.Discover, "discover_single", fake_discover_single)

    dm = DeviceManager(tmp_config, mem_cred_store, demo_mode=False)
    # Stub state refresh after saving discovered devices
    monkeypatch.setattr(dm, "fetch_all_states", AsyncMock(return_value=[]))

    count, _ = await dm.discover()
    assert count == 3
    models = {d["cached_model"] for d in tmp_config.list_devices()}
    assert models == {"L920", "L530E", "L535E"}
