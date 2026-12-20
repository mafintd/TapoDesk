"""Tests for single-instance lock and tray quick-toggle device labels."""

from __future__ import annotations

from pathlib import Path

import pytest
from aiohttp.test_utils import TestClient, TestServer

from tapodesk.desktop.single_instance import SingleInstanceGuard
from tapodesk.desktop.tray import format_device_menu_label
from tapodesk.server import TapoDeskRuntime, create_app


def test_single_instance_blocks_second_acquire(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("TAPODESK_DATA_DIR", str(tmp_path))
    first = SingleInstanceGuard(demo_mode=True)
    second = SingleInstanceGuard(demo_mode=True)
    try:
        assert first.acquire() is True
        assert second.acquire() is False
    finally:
        first.release()

    # Once released, a new instance can acquire cleanly
    third = SingleInstanceGuard(demo_mode=True)
    try:
        assert third.acquire() is True
    finally:
        third.release()


def test_tray_device_menu_labels():
    assert "🌈" in format_device_menu_label({"name": "Desk Strip", "device_type": "light_strip", "online": True, "is_on": True})
    assert "ON" in format_device_menu_label({"name": "Desk Strip", "device_type": "light_strip", "online": True, "is_on": True})
    assert "OFF" in format_device_menu_label({"name": "Plug", "device_type": "plug", "online": True, "is_on": False})
    assert "Offline" in format_device_menu_label({"name": "Bulb", "device_type": "bulb", "online": False, "is_on": False})


@pytest.mark.asyncio
async def test_window_show_and_tray_flyout_endpoints():
    shown_views: list[str | None] = []
    hid_flyout: list[bool] = []
    runtime = TapoDeskRuntime(
        demo_mode=True,
        on_show_window=lambda view=None: shown_views.append(view),
        on_hide_flyout=lambda: hid_flyout.append(True),
        instance_token="tok123",
    )
    app = create_app(runtime)
    async with TestServer(app) as server, TestClient(server) as client:
        bad = await client.post("/api/window/show", json={"token": "wrong"})
        assert bad.status == 403
        assert shown_views == []

        ok = await client.post("/api/window/show", json={"token": "tok123"})
        assert ok.status == 200
        assert shown_views == [None]

        tray_page = await client.get("/tray")
        assert tray_page.status == 200
        assert "Quit TapoDesk" in await tray_page.text()

        nav = await client.post("/api/tray/open-main", json={"view": "schedules"})
        assert nav.status == 200
        assert hid_flyout == [True]
        assert shown_views[-1] == "schedules"
