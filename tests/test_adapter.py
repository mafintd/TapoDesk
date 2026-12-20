"""Tests for capability-driven python-kasa device adapter."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from kasa import DeviceType, Feature, Module

from tapodesk.devices.adapter import classify_error, execute_device_action, extract_device_state


def _fake_feature(
    ftype: Feature.Type,
    value,
    name: str = "Feature",
    unit: str = "",
    minimum_value=None,
    maximum_value=None,
    choices=None,
    category=Feature.Category.Primary,
):
    return SimpleNamespace(
        type=ftype,
        value=value,
        name=name,
        unit=unit,
        minimum_value=minimum_value,
        maximum_value=maximum_value,
        choices=choices,
        category=category,
        set_value=AsyncMock(),
    )


def test_extract_dimmable_only_bulb():
    light = SimpleNamespace(
        brightness=65,
        is_color=False,
        is_variable_color_temp=False,
        is_dimmable=True,
        hsv=None,
        color_temp=None,
        valid_temperature_range=None,
        has_feature=lambda k: k == "brightness",
    )
    dev = SimpleNamespace(
        device_type=DeviceType.Bulb,
        model="L510",
        alias="Bedside Lamp",
        host="192.168.1.20",
        mac="AA:BB:CC:11:22:33",
        is_on=True,
        modules={Module.Light: light},
        features={"state": _fake_feature(Feature.Type.Switch, True), "rssi": _fake_feature(Feature.Type.Sensor, -52)},
        children=[],
        hw_info={"sw_ver": "1.1.2"},
    )
    state = extract_device_state({"id": "aabbcc112233", "name": "Bedside Lamp", "ip": "192.168.1.20"}, dev)
    assert state["device_type"] == "bulb"
    assert state["light"]["is_dimmable"] is True
    assert state["light"]["is_color"] is False
    assert state["light"]["is_color_temp"] is False
    assert "brightness" in state["capabilities"]
    assert "color" not in state["capabilities"]
    assert state["rssi"] == -52


def test_extract_light_strip_with_effects():
    light = SimpleNamespace(
        brightness=80,
        is_color=True,
        is_variable_color_temp=True,
        is_dimmable=True,
        hsv=SimpleNamespace(hue=275, saturation=90, value=80),
        color_temp=0,
        valid_temperature_range=SimpleNamespace(min=2500, max=6500),
        has_feature=lambda _: True,
    )
    eff = SimpleNamespace(effect="Aurora", effect_list=["Off", "Aurora", "Rainbow"])
    dev = SimpleNamespace(
        device_type=DeviceType.LightStrip,
        model="L920",
        alias="Desk Strip",
        host="192.168.1.21",
        mac="AA:BB:CC:11:22:34",
        is_on=True,
        modules={Module.Light: light, Module.LightEffect: eff},
        features={"state": _fake_feature(Feature.Type.Switch, True)},
        children=[],
        hw_info={},
    )
    state = extract_device_state({"id": "strip1", "name": "Desk Strip", "ip": "192.168.1.21"}, dev)
    assert state["device_type"] == "light_strip"
    assert state["light"]["effects"] == ["Aurora", "Rainbow"]
    assert state["light"]["effect_active"] is True
    assert state["light"]["active_effect"] == "Aurora"
    assert "effects" in state["capabilities"]


def test_extract_plug_with_energy_and_hub_with_sensors():
    energy = SimpleNamespace(
        current_consumption=142.5,
        consumption_today=1.25,
        consumption_this_month=32.4,
        voltage=230.0,
        current=0.62,
    )
    led = SimpleNamespace(led=True)
    plug = SimpleNamespace(
        device_type=DeviceType.Plug,
        model="P115",
        alias="PC Plug",
        host="192.168.1.30",
        mac="AA:BB:CC:11:22:35",
        is_on=True,
        modules={Module.Energy: energy, Module.Led: led},
        features={"state": _fake_feature(Feature.Type.Switch, True)},
        children=[],
        hw_info={},
    )
    p_state = extract_device_state({"id": "plug1", "name": "PC Plug", "ip": "192.168.1.30"}, plug)
    assert p_state["energy"]["current_w"] == 142.5
    assert p_state["status_led"] is True
    assert "energy" in p_state["capabilities"]

    sensor_child = SimpleNamespace(
        device_id="child_t315",
        device_type=DeviceType.Sensor,
        model="T315",
        alias="Living Climate",
        mac=None,
        is_on=None,
        modules={},
        features={
            "temperature": _fake_feature(Feature.Type.Sensor, 23.1, "Temperature", "°C"),
            "humidity": _fake_feature(Feature.Type.Sensor, 48, "Humidity", "%"),
            "contact_sensor": _fake_feature(Feature.Type.BinarySensor, False, "Door"),
        },
    )
    alarm = SimpleNamespace(active=False, alarm_sounds=["Doorbell 1", "Alarm 1"])
    hub = SimpleNamespace(
        device_type=DeviceType.Hub,
        model="H100",
        alias="Hub",
        host="192.168.1.40",
        mac="AA:BB:CC:11:22:36",
        is_on=None,
        modules={Module.Alarm: alarm},
        features={},
        children=[sensor_child],
        hw_info={},
    )
    h_state = extract_device_state({"id": "hub1", "name": "Hub", "ip": "192.168.1.40"}, hub)
    assert h_state["device_type"] == "hub"
    assert h_state["has_power"] is False
    assert h_state["alarm"]["sounds"] == ["Doorbell 1", "Alarm 1"]
    assert len(h_state["children"]) == 1
    sensor_map = {s["kind"]: s["value"] for s in h_state["children"][0]["sensors"]}
    assert sensor_map["temperature"] == 23.1
    assert sensor_map["contact"] == "Closed"


@pytest.mark.asyncio
async def test_execute_device_actions():
    light = SimpleNamespace(
        brightness=50,
        valid_temperature_range=SimpleNamespace(min=2500, max=6500),
        set_brightness=AsyncMock(),
        set_hsv=AsyncMock(),
        set_color_temp=AsyncMock(),
    )
    eff = SimpleNamespace(set_effect=AsyncMock())
    led = SimpleNamespace(set_led=AsyncMock())
    alarm = SimpleNamespace(play=AsyncMock(), stop=AsyncMock())
    child = SimpleNamespace(device_id="c1", mac=None, alias="Outlet 1", turn_on=AsyncMock(), turn_off=AsyncMock())
    feat = _fake_feature(Feature.Type.Number, 2, "Fan Speed", minimum_value=0, maximum_value=4)
    dev = SimpleNamespace(
        turn_on=AsyncMock(),
        turn_off=AsyncMock(),
        modules={Module.Light: light, Module.LightEffect: eff, Module.Led: led, Module.Alarm: alarm},
        children=[child],
        features={"fan_speed": feat},
    )

    await execute_device_action(dev, "power", {"on": True})
    dev.turn_on.assert_awaited_once()
    await execute_device_action(dev, "brightness", {"brightness": 150})
    light.set_brightness.assert_awaited_once_with(100)
    await execute_device_action(dev, "color", {"hue": 120, "saturation": 80, "brightness": 70})
    light.set_hsv.assert_awaited_once_with(120, 80, 70)
    await execute_device_action(dev, "temp", {"kelvin": 9000, "brightness": 85})
    light.set_color_temp.assert_awaited_once_with(6500, brightness=85)
    await execute_device_action(dev, "effect", {"effect": "Aurora"})
    eff.set_effect.assert_awaited_once_with("Aurora")
    await execute_device_action(dev, "status_led", {"enabled": False})
    led.set_led.assert_awaited_once_with(False)
    await execute_device_action(dev, "child_power", {"child_id": "c1", "on": False})
    child.turn_off.assert_awaited_once()
    await execute_device_action(dev, "alarm", {"active": True, "sound": "Doorbell 1"})
    alarm.play.assert_awaited_once_with(alarm_sound="Doorbell 1")
    await execute_device_action(dev, "feature", {"feature_id": "fan_speed", "value": 3})
    feat.set_value.assert_awaited_once_with(3)


def test_classify_errors():
    assert classify_error(RuntimeError("Invalid authentication credentials"))[0] == "auth"
    assert classify_error(TimeoutError("timed out"))[0] == "timeout"
    assert classify_error(RuntimeError("Host is unreachable"))[0] == "unreachable"
