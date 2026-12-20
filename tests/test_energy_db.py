"""Tests for SQLite energy telemetry storage and retention pruning."""

from __future__ import annotations

import time

from tapodesk.database import HistoryDatabase


def test_energy_samples_rollups_and_pruning(tmp_db: HistoryDatabase):
    now = int(time.time())
    old_ts = now - 45 * 86400
    tmp_db.record_energy_sample("plug1", power_w=120.0, today_kwh=1.2, month_kwh=20.0, ts=old_ts)
    tmp_db.record_energy_sample("plug1", power_w=185.5, today_kwh=2.1, month_kwh=44.5, ts=now - 600)
    tmp_db.record_energy_sample("plug1", power_w=210.0, today_kwh=2.4, month_kwh=44.8, ts=now - 60)

    hist_24h = tmp_db.get_energy_history("plug1", "24h")
    assert len(hist_24h["points"]) == 2
    assert hist_24h["summary"]["peak_w"] == 210.0
    assert hist_24h["summary"]["today_kwh"] == 2.4

    hist_30d = tmp_db.get_energy_history("plug1", "30d")
    assert len(hist_30d["points"]) >= 1
    assert hist_30d["unit"] == "kWh"

    deleted = tmp_db.prune_old_samples(retention_days=30)
    assert deleted == 1

    tmp_db.log_activity("test", "Recorded test event")
    logs = tmp_db.recent_activity(10)
    assert len(logs) == 1
    assert logs[0]["source"] == "test"
