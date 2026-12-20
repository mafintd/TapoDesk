"""Tests for ConfigStore atomicity, MAC deduplication, and CredentialStore security."""

from __future__ import annotations

import json
from pathlib import Path

from tapodesk.config import ConfigStore
from tapodesk.credentials import CredentialStore


def test_multiple_same_model_bulbs_do_not_overwrite_each_other(tmp_config: ConfigStore):
    b1 = tmp_config.upsert_device(
        {"id": "aabbcc000001", "name": "Left L530", "ip": "192.168.1.10", "mac": "AA:BB:CC:00:00:01", "cached_model": "L530"}
    )
    b2 = tmp_config.upsert_device(
        {"id": "aabbcc000002", "name": "Right L530", "ip": "192.168.1.11", "mac": "AA:BB:CC:00:00:02", "cached_model": "L530"}
    )
    assert b1["id"] != b2["id"]
    assert len(tmp_config.list_devices()) == 2

    # DHCP changes IP of bulb 1 -> matched by MAC, never creates a duplicate
    tmp_config.upsert_device(
        {"id": "aabbcc000001", "name": "Tapo L530", "ip": "192.168.1.55", "mac": "AA:BB:CC:00:00:01", "cached_model": "L530"}
    )
    devices = tmp_config.list_devices()
    assert len(devices) == 2
    by_id = {d["id"]: d for d in devices}
    assert by_id["aabbcc000001"]["ip"] == "192.168.1.55"


def test_plaintext_password_is_never_kept_in_config_json(tmp_path: Path):
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(
        json.dumps({"email": "u@example.com", "password": "secret", "account": {"email": "u@example.com", "password": "secret"}}),
        encoding="utf-8",
    )
    store = ConfigStore(config_path=cfg_path)
    store.save()
    raw_text = cfg_path.read_text(encoding="utf-8")
    assert "secret" not in raw_text


def test_room_deletion_unassigns_devices(tmp_config: ConfigStore):
    assert tmp_config.get("preferences")["minimize_to_tray"] is False
    room = tmp_config.create_room("Office")
    dev = tmp_config.upsert_device({"id": "dev1", "name": "Lamp", "ip": "192.168.1.8", "room_id": room["id"]})
    assert dev["room_id"] == room["id"]
    assert tmp_config.delete_room(room["id"]) is True
    assert tmp_config.get_device("dev1")["room_id"] is None


def test_keyring_credential_lifecycle(mem_cred_store: CredentialStore, monkeypatch):
    ok, src = mem_cred_store.set_password("alice@example.com", "hunter2")
    assert ok is True
    assert src == "keyring"
    assert mem_cred_store.get_password("alice@example.com") == "hunter2"

    monkeypatch.setenv("TAPODESK_PASSWORD", "env_override")
    assert mem_cred_store.get_password("alice@example.com") == "env_override"
    monkeypatch.delenv("TAPODESK_PASSWORD")

    mem_cred_store.delete_password("alice@example.com")
    assert mem_cred_store.get_password("alice@example.com") is None
