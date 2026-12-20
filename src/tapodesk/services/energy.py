"""Periodic background sampler for smart plug energy monitoring."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections.abc import Awaitable, Callable
from typing import Any

from tapodesk.config import ConfigStore
from tapodesk.database import HistoryDatabase
from tapodesk.devices.manager import DeviceManager

logger = logging.getLogger(__name__)


class EnergyService:
    """Polls energy-capable devices and stores time-series samples in SQLite."""

    def __init__(
        self,
        config: ConfigStore,
        devices: DeviceManager,
        db: HistoryDatabase,
        on_energy_sample: Callable[[dict[str, Any]], Awaitable[None]] | None = None,
    ) -> None:
        self.config = config
        self.devices = devices
        self.db = db
        self.on_energy_sample = on_energy_sample
        self._task: asyncio.Task[None] | None = None
        self._running = False

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._task = asyncio.create_task(self._loop(), name="tapodesk-energy")

    async def stop(self) -> None:
        self._running = False
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None

    async def sample_once(self) -> int:
        recorded = 0
        for entry in self.config.list_devices():
            cached_type = entry.get("cached_type", "")
            if cached_type not in ("plug", "power_strip", "other"):
                continue
            state = await self.devices.fetch_device_state(entry)
            energy = state.get("energy")
            if state.get("online") and energy is not None:
                self.db.record_energy_sample(
                    device_id=state["id"],
                    power_w=energy["current_w"],
                    today_kwh=energy["today_kwh"],
                    month_kwh=energy["month_kwh"],
                )
                recorded += 1
                if self.on_energy_sample:
                    await self.on_energy_sample({"device_id": state["id"], "energy": energy})
        return recorded

    async def _loop(self) -> None:
        ticks = 0
        while self._running:
            interval = max(15, int(self.config.get("preferences", {}).get("energy_poll_interval_sec", 60)))
            try:
                await asyncio.sleep(interval)
                await self.sample_once()
                ticks += 1
                if ticks % 60 == 0:
                    self.db.prune_old_samples(retention_days=30)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.debug("Energy poll cycle skipped: %s", exc)
