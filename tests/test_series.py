from datetime import timedelta
from types import SimpleNamespace

import pytest

from rozugrush.config import Config
from rozugrush.db import Database
from rozugrush.scheduler import GiveawayScheduler
from rozugrush.services import spawn_series_giveaway
from rozugrush.timeutil import local_tz, now_utc

CFG = Config("x", frozenset({1}), -100, 3, "unused")


@pytest.fixture
async def db(tmp_path):
    d = Database(str(tmp_path / "t.db"))
    await d.connect()
    yield d
    await d.close()


async def _series(db, enabled=True):
    pid = await db.create_post("Пост серии", None)
    sid = await db.create_series("Еженедельный", "Приз", 2, pid, 0, "18:00", 24)
    if not enabled:
        await db.set_series_enabled(sid, False)
    return sid


async def test_spawn_creates_giveaway(db):
    sid = await _series(db)
    calls = []
    sched = SimpleNamespace(schedule_start=lambda g: calls.append(g))
    await spawn_series_giveaway(db, sched, sid)
    gs = await db.list_giveaways()
    assert len(gs) == 1
    g = gs[0]
    assert g["series_id"] == sid
    assert g["title"] == "Еженедельный"
    assert g["winners_count"] == 2
    assert g["status"] == "scheduled"
    assert timedelta(hours=23, minutes=59) < g["end_at"] - g["start_at"] <= timedelta(hours=24)
    assert len(calls) == 1 and calls[0]["id"] == g["id"]


async def test_spawn_disabled_series_noop(db):
    sid = await _series(db, enabled=False)

    def fail(g):
        pytest.fail("розыгрыш создан из выключенной серии")

    await spawn_series_giveaway(db, SimpleNamespace(schedule_start=fail), sid)
    assert await db.list_giveaways() == []


async def test_spawn_missing_series_noop(db):
    await spawn_series_giveaway(db, SimpleNamespace(), 999)
    assert await db.list_giveaways() == []


async def test_cron_next_run_weekly(db):
    sid = await _series(db)
    s = await db.get_series(sid)
    sched = GiveawayScheduler(None, db, CFG)
    sched.start()
    try:
        sched.schedule_series(s)
        job = sched._sched.get_job(f"series_{sid}")
        nxt = job.next_run_time.astimezone(local_tz(CFG.utc_offset_hours))
        assert nxt.weekday() == 0
        assert (nxt.hour, nxt.minute) == (18, 0)
        assert nxt > now_utc()
        second = job.trigger.get_next_fire_time(nxt, nxt)
        assert second - nxt == timedelta(days=7)
        assert sched.next_run_time(sid) is not None
        sched.cancel_series(sid)
        assert sched.next_run_time(sid) is None
    finally:
        sched.shutdown()


async def test_restore_schedules_enabled_series(db):
    sid = await _series(db)
    await _series(db, enabled=False)
    sched = GiveawayScheduler(None, db, CFG)
    sched.start()
    try:
        await sched.restore()
        assert sched.next_run_time(sid) is not None
        assert sched._sched.get_job(f"series_{sid + 1}") is None
    finally:
        sched.shutdown()
