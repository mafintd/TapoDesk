"""Weekly recurring scheduler and one-shot sleep timers."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import time
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from typing import Any

from tapodesk.config import ConfigStore
from tapodesk.database import HistoryDatabase
from tapodesk.devices.manager import DeviceManager
from tapodesk.services.scenes import SceneService

logger = logging.getLogger(__name__)


class SchedulerService:
    """Evaluates recurring weekly schedules and one-shot countdown sleep timers."""

    def __init__(
        self,
        config: ConfigStore,
        devices: DeviceManager,
        scenes: SceneService,
        db: HistoryDatabase,
        on_event: Callable[[str, dict[str, Any]], Awaitable[None]] | None = None,
    ) -> None:
        self.config = config
        self.devices = devices
        self.scenes = scenes
        self.db = db
        self.on_event = on_event

        self._task: asyncio.Task[None] | None = None
        self._running = False
        self._fired_minute_keys: dict[str, str] = {}
        # device_id -> {"expires_at": float, "action": "off"|"on"}
        self._sleep_timers: dict[str, dict[str, Any]] = {}

    def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._task = asyncio.create_task(self._loop(), name="tapodesk-scheduler")

    async def stop(self) -> None:
        self._running = False
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None

    def set_sleep_timer(self, device_id: str, minutes: int, action: str = "off") -> dict[str, Any] | None:
        if minutes <= 0:
            self._sleep_timers.pop(device_id, None)
            return None
        expires_at = time.time() + minutes * 60
        timer = {
            "device_id": device_id,
            "expires_at": expires_at,
            "expires_iso": datetime.fromtimestamp(expires_at, tz=timezone.utc).isoformat(),
            "action": "on" if action == "on" else "off",
        }
        self._sleep_timers[device_id] = timer
        self.db.log_activity("timer", f"Set {minutes}m sleep timer ({timer['action']}) on {device_id}")
        return self.get_sleep_timer(device_id)

    def get_sleep_timer(self, device_id: str) -> dict[str, Any] | None:
        timer = self._sleep_timers.get(device_id)
        if not timer:
            return None
        remaining = int(max(0, timer["expires_at"] - time.time()))
        return {
            "expires_at": timer["expires_iso"],
            "remaining_sec": remaining,
            "action": timer["action"],
        }

    def attach_timers(self, states: list[dict[str, Any]]) -> list[dict[str, Any]]:
        for st in states:
            st["sleep_timer"] = self.get_sleep_timer(st["id"])
        return states

    async def run_startup_scene_if_configured(self) -> None:
        scene_id = self.config.get("preferences", {}).get("startup_scene_id")
        if not scene_id:
            return
        try:
            res = await self.scenes.apply_scene(scene_id, source="startup")
            if self.on_event:
                await self.on_event("scene_applied", {"scene": res["scene"], "source": "startup"})
        except Exception as exc:
            logger.warning("Startup scene '%s' failed: %s", scene_id, exc)

    async def tick_once(self, now: datetime | None = None) -> list[str]:
        """Evaluate all schedules and expired sleep timers once (testable deterministically)."""
        triggered: list[str] = []
        current = now or datetime.now()
        weekday = current.weekday()  # 0=Mon .. 6=Sun
        hhmm = current.strftime("%H:%M")
        minute_key = current.strftime("%Y-%m-%d %H:%M")

        for sched in self.config.list_schedules():
            if not sched.get("enabled"):
                continue
            if weekday not in (sched.get("days") or []):
                continue
            if sched.get("time") != hhmm:
                continue
            sid = sched["id"]
            if self._fired_minute_keys.get(sid) == minute_key:
                continue
            self._fired_minute_keys[sid] = minute_key
            await self._execute_schedule(sched, current.isoformat(timespec="seconds"))
            triggered.append(sid)

        # Check expired sleep timers
        now_ts = time.time()
        expired = [did for did, t in self._sleep_timers.items() if t["expires_at"] <= now_ts]
        for dev_id in expired:
            timer = self._sleep_timers.pop(dev_id, None)
            if not timer:
                continue
            try:
                on = timer["action"] == "on"
                state = await self.devices.perform_action(dev_id, "power", {"on": on})
                self.db.log_activity("timer", f"Sleep timer turned {state['name']} {'on' if on else 'off'}")
                if self.on_event:
                    await self.on_event(
                        "toast",
                        {"message": f"Sleep timer turned {state['name']} {'on' if on else 'off'}"},
                    )
                triggered.append(f"sleep:{dev_id}")
            except Exception as exc:
                logger.warning("Sleep timer failed for %s: %s", dev_id, exc)

        return triggered

    async def _execute_schedule(self, sched: dict[str, Any], iso_now: str) -> None:
        target_type = sched.get("target_type")
        target_id = sched.get("target_id") or ""
        try:
            if target_type == "scene" and target_id:
                res = await self.scenes.apply_scene(target_id, source="schedule")
                self.config.mark_schedule_run(sched["id"], iso_now)
                if self.on_event:
                    await self.on_event(
                        "schedule_triggered",
                        {"schedule": sched, "scene": res["scene"], "devices": res["devices"]},
                    )
            elif target_type == "device" and target_id:
                power = bool((sched.get("action") or {}).get("power", False))
                await self.devices.perform_action(target_id, "power", {"on": power})
                self.config.mark_schedule_run(sched["id"], iso_now)
                self.db.log_activity("schedule", f"Schedule '{sched['name']}' set device power={power}")
                if self.on_event:
                    await self.on_event("schedule_triggered", {"schedule": sched})
        except Exception as exc:
            logger.warning("Schedule '%s' execution failed: %s", sched.get("name"), exc)
            self.db.log_activity("schedule", f"Schedule '{sched.get('name')}' failed: {exc}", level="error")

    async def _loop(self) -> None:
        while self._running:
            try:
                await self.tick_once()
                await asyncio.sleep(5.0)
            except asyncio.CancelledError:
                break
            except Exception as exc:
                logger.debug("Scheduler tick error: %s", exc)
                await asyncio.sleep(5.0)
