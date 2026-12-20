"""SQLite persistence for energy monitoring history and activity logs."""

from __future__ import annotations

import math
import sqlite3
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from tapodesk.config import get_data_dir


class HistoryDatabase:
    """Thread-safe SQLite store for energy time-series and activity logs."""

    def __init__(self, db_path: Path | None = None, demo_mode: bool = False) -> None:
        self.demo_mode = demo_mode
        if db_path is not None:
            self.path = db_path
        elif demo_mode:
            self.path = Path(":memory:")
        else:
            self.path = get_data_dir() / "history.db"
        self._lock = threading.RLock()
        if str(self.path) != ":memory:":
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()
        if demo_mode:
            self._seed_demo_energy()

    def _init_schema(self) -> None:
        with self._lock:
            cur = self._conn.cursor()
            if str(self.path) != ":memory:":
                cur.execute("PRAGMA journal_mode=WAL;")
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS energy_samples (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    device_id TEXT NOT NULL,
                    ts INTEGER NOT NULL,
                    power_w REAL NOT NULL,
                    today_kwh REAL NOT NULL,
                    month_kwh REAL NOT NULL
                )
                """
            )
            cur.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_energy_dev_ts
                ON energy_samples (device_id, ts)
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS daily_energy (
                    device_id TEXT NOT NULL,
                    day TEXT NOT NULL,
                    kwh REAL NOT NULL,
                    peak_w REAL NOT NULL,
                    PRIMARY KEY (device_id, day)
                )
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS activity_log (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts INTEGER NOT NULL,
                    level TEXT NOT NULL,
                    source TEXT NOT NULL,
                    message TEXT NOT NULL
                )
                """
            )
            self._conn.commit()

    def _seed_demo_energy(self) -> None:
        """Seed realistic 24-hour and 30-day energy history for the demo P115 plug."""
        now = int(time.time())
        dev_id = "demo_p115"
        with self._lock:
            cur = self._conn.cursor()
            # 24h samples every 30 minutes ending aligned with live demo plug telemetry
            for i in range(47, -1, -1):
                ts = now - i * 1800
                if i == 0:
                    power_w = 184.6
                    today_kwh = 2.41
                else:
                    hour = datetime.fromtimestamp(ts, tz=timezone.utc).hour
                    base = 165.0 if 9 <= hour <= 23 else 24.0
                    wave = 38.0 * math.sin(i / 3.5) + 18.0 * math.cos(i / 1.9)
                    power_w = round(max(12.0, base + wave), 1)
                    today_kwh = round(max(0.1, (48 - i) * 0.05), 3)
                cur.execute(
                    "INSERT INTO energy_samples (device_id, ts, power_w, today_kwh, month_kwh) VALUES (?, ?, ?, ?, ?)",
                    (dev_id, ts, power_w, today_kwh, 54.2),
                )
            # 30-day daily rollups
            for d in range(29, -1, -1):
                day_ts = now - d * 86400
                day_str = datetime.fromtimestamp(day_ts, tz=timezone.utc).strftime("%Y-%m-%d")
                kwh = round(1.8 + 1.1 * abs(math.sin(d * 0.65)) + (0.5 if d % 7 in (5, 6) else 0.0), 2)
                peak = round(210.0 + 95.0 * abs(math.cos(d * 0.8)), 1)
                cur.execute(
                    "INSERT OR REPLACE INTO daily_energy (device_id, day, kwh, peak_w) VALUES (?, ?, ?, ?)",
                    (dev_id, day_str, kwh, peak),
                )
            self._conn.commit()

    def record_energy_sample(
        self,
        device_id: str,
        power_w: float,
        today_kwh: float,
        month_kwh: float,
        ts: int | None = None,
    ) -> None:
        now = int(ts if ts is not None else time.time())
        day_str = datetime.fromtimestamp(now, tz=timezone.utc).strftime("%Y-%m-%d")
        with self._lock:
            cur = self._conn.cursor()
            cur.execute(
                "INSERT INTO energy_samples (device_id, ts, power_w, today_kwh, month_kwh) VALUES (?, ?, ?, ?, ?)",
                (device_id, now, float(power_w), float(today_kwh), float(month_kwh)),
            )
            cur.execute(
                """
                INSERT INTO daily_energy (device_id, day, kwh, peak_w)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(device_id, day) DO UPDATE SET
                    kwh = MAX(daily_energy.kwh, excluded.kwh),
                    peak_w = MAX(daily_energy.peak_w, excluded.peak_w)
                """,
                (device_id, day_str, float(today_kwh), float(power_w)),
            )
            self._conn.commit()

    def prune_old_samples(self, retention_days: int = 30) -> int:
        cutoff = int(time.time()) - retention_days * 86400
        with self._lock:
            cur = self._conn.cursor()
            cur.execute("DELETE FROM energy_samples WHERE ts < ?", (cutoff,))
            deleted = cur.rowcount
            cur.execute(
                "DELETE FROM activity_log WHERE id NOT IN (SELECT id FROM activity_log ORDER BY id DESC LIMIT 500)"
            )
            self._conn.commit()
            return deleted

    def get_energy_history(self, device_id: str, range_key: str = "24h") -> dict[str, Any]:
        now = int(time.time())
        with self._lock:
            cur = self._conn.cursor()
            if range_key == "24h":
                since = now - 86400
                rows = cur.execute(
                    "SELECT ts, power_w, today_kwh, month_kwh FROM energy_samples "
                    "WHERE device_id = ? AND ts >= ? ORDER BY ts ASC",
                    (device_id, since),
                ).fetchall()
                points = [
                    {
                        "ts": int(r["ts"]),
                        "label": datetime.fromtimestamp(int(r["ts"])).strftime("%H:%M"),
                        "value": round(float(r["power_w"]), 2),
                    }
                    for r in rows
                ]
                latest = rows[-1] if rows else None
                return {
                    "device_id": device_id,
                    "range": "24h",
                    "unit": "W",
                    "points": points,
                    "summary": {
                        "current_w": round(float(latest["power_w"]), 2) if latest else 0.0,
                        "peak_w": round(max((p["value"] for p in points), default=0.0), 2),
                        "avg_w": round(
                            sum(p["value"] for p in points) / len(points), 2
                        )
                        if points
                        else 0.0,
                        "today_kwh": round(float(latest["today_kwh"]), 3) if latest else 0.0,
                        "month_kwh": round(float(latest["month_kwh"]), 3) if latest else 0.0,
                    },
                }

            days = 7 if range_key == "7d" else 30
            rows = cur.execute(
                "SELECT day, kwh, peak_w FROM daily_energy "
                "WHERE device_id = ? ORDER BY day DESC LIMIT ?",
                (device_id, days),
            ).fetchall()
            rows = list(reversed(rows))
            points = [
                {
                    "day": r["day"],
                    "label": r["day"][5:],
                    "value": round(float(r["kwh"]), 3),
                    "peak_w": round(float(r["peak_w"]), 1),
                }
                for r in rows
            ]
            total_kwh = round(sum(p["value"] for p in points), 3)
            return {
                "device_id": device_id,
                "range": "7d" if days == 7 else "30d",
                "unit": "kWh",
                "points": points,
                "summary": {
                    "total_kwh": total_kwh,
                    "avg_daily_kwh": round(total_kwh / len(points), 3) if points else 0.0,
                    "peak_w": round(max((p["peak_w"] for p in points), default=0.0), 1),
                },
            }

    def log_activity(self, source: str, message: str, level: str = "info") -> None:
        now = int(time.time())
        with self._lock:
            self._conn.execute(
                "INSERT INTO activity_log (ts, level, source, message) VALUES (?, ?, ?, ?)",
                (now, level, source, message),
            )
            self._conn.commit()

    def recent_activity(self, limit: int = 40) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, ts, level, source, message FROM activity_log ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
            return [
                {
                    "id": int(r["id"]),
                    "ts": int(r["ts"]),
                    "level": r["level"],
                    "source": r["source"],
                    "message": r["message"],
                }
                for r in rows
            ]

    def close(self) -> None:
        with self._lock:
            self._conn.close()
