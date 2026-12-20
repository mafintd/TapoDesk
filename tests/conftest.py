"""Shared pytest fixtures for TapoDesk."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tapodesk.config import ConfigStore
from tapodesk.credentials import CredentialStore
from tapodesk.database import HistoryDatabase
from tapodesk.server import TapoDeskRuntime, create_app


@pytest.fixture
def tmp_config(tmp_path: Path) -> ConfigStore:
    return ConfigStore(config_path=tmp_path / "config.json", demo_mode=False)


@pytest.fixture
def demo_runtime() -> TapoDeskRuntime:
    return TapoDeskRuntime(demo_mode=True)


@pytest.fixture
def demo_app(demo_runtime: TapoDeskRuntime) -> Any:
    return create_app(demo_runtime)


@pytest.fixture
def mem_cred_store(monkeypatch: pytest.MonkeyPatch) -> CredentialStore:
    store: dict[tuple[str, str], str] = {}
    monkeypatch.delenv("TAPODESK_PASSWORD", raising=False)
    monkeypatch.setattr("keyring.get_password", lambda svc, user: store.get((svc, user)))
    monkeypatch.setattr("keyring.set_password", lambda svc, user, pw: store.__setitem__((svc, user), pw))
    monkeypatch.setattr("keyring.delete_password", lambda svc, user: store.pop((svc, user), None))
    return CredentialStore()


@pytest.fixture
def tmp_db(tmp_path: Path) -> HistoryDatabase:
    db = HistoryDatabase(db_path=tmp_path / "history.db", demo_mode=False)
    yield db
    db.close()
