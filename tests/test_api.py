"""End-to-end aiohttp REST API, WebSocket, and CSRF guard tests."""

from __future__ import annotations

import pytest
from aiohttp.test_utils import TestClient, TestServer

from tapodesk.server import TapoDeskRuntime, create_app


@pytest.mark.asyncio
async def test_api_lifecycle_and_csrf_protection():
    runtime = TapoDeskRuntime(demo_mode=True)
    app = create_app(runtime)
    async with TestServer(app) as server, TestClient(server) as client:
        # Status endpoint
        res = await client.get("/api/status")
        assert res.status == 200
        body = await res.json()
        assert body["demo_mode"] is True
        assert len(body["devices"]) == 6
        assert len(body["scenes"]) == 6

        # CSRF cross-origin POST must be blocked with 403
        blocked = await client.post(
            "/api/devices/demo_l530/power",
            json={"on": False},
            headers={"Origin": "https://evil.example"},
        )
        assert blocked.status == 403

        # Device actions across categories
        r_pow = await client.post("/api/devices/demo_l530/power", json={"on": False})
        assert r_pow.status == 200
        assert (await r_pow.json())["device"]["is_on"] is False

        r_eff = await client.post("/api/devices/demo_l920/effect", json={"effect": "Rainbow"})
        assert r_eff.status == 200
        assert (await r_eff.json())["device"]["light"]["active_effect"] == "Rainbow"

        r_child = await client.post("/api/devices/demo_p300/child/demo_p300_s3/power", json={"on": True})
        assert r_child.status == 200
        kids = {c["id"]: c for c in (await r_child.json())["device"]["children"]}
        assert kids["demo_p300_s3"]["is_on"] is True

        r_energy = await client.get("/api/devices/demo_p115/energy?range=24h")
        assert r_energy.status == 200
        assert len((await r_energy.json())["points"]) > 10

        # Room CRUD
        r_room = await client.post("/api/rooms", json={"name": "Studio"})
        assert r_room.status == 200
        room_id = (await r_room.json())["room"]["id"]
        r_del_room = await client.delete(f"/api/rooms/{room_id}")
        assert r_del_room.status == 200

        # Anonymized diagnostics must never include IP or email
        r_diag = await client.get("/api/diagnostics")
        diag_text = await r_diag.text()
        assert "192.168.1." not in diag_text
        assert "demo@tapodesk.local" not in diag_text

        # WebSocket snapshot delivery
        async with client.ws_connect("/ws") as ws:
            msg = await ws.receive_json(timeout=3)
            assert msg["type"] == "devices_snapshot"
            assert len(msg["data"]["devices"]) == 6
