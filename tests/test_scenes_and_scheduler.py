"""Tests for SceneService, SchedulerService, and Hotkey combo formatting."""

from __future__ import annotations

from datetime import datetime

import pytest

from tapodesk.desktop.hotkeys import format_pynput_combo
from tapodesk.server import TapoDeskRuntime


@pytest.mark.asyncio
async def test_capture_and_apply_custom_scene(demo_runtime: TapoDeskRuntime):
    await demo_runtime.devices.fetch_all_states()
    await demo_runtime.devices.perform_action("demo_l920", "effect", {"effect": "Aurora"})
    await demo_runtime.devices.perform_action("demo_l530", "temp", {"kelvin": 3000, "brightness": 45})

    captured = await demo_runtime.scenes.capture_current_state(
        name="Study Cozy",
        icon="sparkles",
        accent="#a855f7",
        device_ids=["demo_l920", "demo_l530"],
    )
    assert captured["name"] == "Study Cozy"
    assert len(captured["actions"]) == 2
    by_dev = {a["device_id"]: a for a in captured["actions"]}
    assert by_dev["demo_l920"]["effect"] == "Aurora"
    assert by_dev["demo_l530"]["color_temp"] == 3000

    # Turn everything off, then re-apply captured scene
    await demo_runtime.scenes.apply_scene("all_off")
    res = await demo_runtime.scenes.apply_scene(captured["id"])
    assert res["applied_count"] == 2
    states = {d["id"]: d for d in res["devices"]}
    assert states["demo_l920"]["light"]["active_effect"] == "Aurora"
    assert states["demo_l530"]["light"]["color_temp"] == 3000
    demo_runtime.db.close()


@pytest.mark.asyncio
async def test_scheduler_fires_once_per_minute_and_sleep_timer_expires(demo_runtime: TapoDeskRuntime):
    await demo_runtime.devices.fetch_all_states()
    sched = demo_runtime.config.save_schedule(
        {
            "name": "Test Trigger",
            "enabled": True,
            "days": [0],  # Monday
            "time": "09:15",
            "target_type": "scene",
            "target_id": "all_off",
        }
    )
    mon_0915 = datetime(2026, 12, 21, 9, 15, 10)  # Monday
    fired_first = await demo_runtime.scheduler.tick_once(now=mon_0915)
    assert sched["id"] in fired_first

    # Same minute should not double-fire
    fired_second = await demo_runtime.scheduler.tick_once(now=mon_0915)
    assert sched["id"] not in fired_second

    # Expired sleep timer turns plug off
    demo_runtime.scheduler.set_sleep_timer("demo_p115", minutes=1, action="off")
    demo_runtime.scheduler._sleep_timers["demo_p115"]["expires_at"] = 0
    fired_timer = await demo_runtime.scheduler.tick_once(now=mon_0915)
    assert "sleep:demo_p115" in fired_timer
    p115 = await demo_runtime.devices.fetch_device_state(demo_runtime.config.get_device("demo_p115"))
    assert p115["is_on"] is False
    demo_runtime.db.close()


def test_hotkey_combo_formatting():
    assert format_pynput_combo("ctrl+alt+1") == "<ctrl>+<alt>+1"
    assert format_pynput_combo("Ctrl + Shift + F5") == "<ctrl>+<shift>+<f5>"
    assert format_pynput_combo("win+space") == "<cmd>+<space>"
    assert format_pynput_combo("") is None
    assert format_pynput_combo("ctrl+notakey") is None
