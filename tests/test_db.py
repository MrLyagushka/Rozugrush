from datetime import timedelta

import pytest

from rozugrush.db import Database
from rozugrush.timeutil import now_utc


@pytest.fixture
async def db(tmp_path):
    d = Database(str(tmp_path / "test.db"))
    await d.connect()
    yield d
    await d.close()


async def _make_giveaway(db, start_offset_min=10, end_offset_min=60):
    pid = await db.create_post("Текст поста", None)
    start = now_utc() + timedelta(minutes=start_offset_min)
    end = now_utc() + timedelta(minutes=end_offset_min)
    gid = await db.create_giveaway("Тест", "Приз", 2, start, end, pid)
    return gid, pid


async def test_create_post_and_giveaway(db):
    gid, pid = await _make_giveaway(db)
    post = await db.get_post(pid)
    assert post["text"] == "Текст поста"
    assert post["photo_file_id"] is None
    g = await db.get_giveaway(gid)
    assert g["title"] == "Тест"
    assert g["winners_count"] == 2
    assert g["status"] == "scheduled"
    assert g["post_id"] == pid
    assert g["end_at"] > g["start_at"]


async def test_participant_unique(db):
    gid, _ = await _make_giveaway(db)
    assert await db.add_participant(gid, 1, "user1", "User One") is True
    assert await db.add_participant(gid, 1, "user1", "User One") is False
    assert await db.add_participant(gid, 2, None, "User Two") is True
    assert await db.count_participants(gid) == 2
    parts = await db.list_participants(gid)
    assert {p["user_id"] for p in parts} == {1, 2}


async def test_status_transitions_and_lists(db):
    gid, _ = await _make_giveaway(db)
    assert [g["id"] for g in await db.list_by_status("scheduled")] == [gid]
    await db.set_status(gid, "active")
    await db.set_channel_message(gid, 42)
    g = await db.get_giveaway(gid)
    assert g["status"] == "active"
    assert g["channel_message_id"] == 42
    assert await db.list_by_status("scheduled") == []
    await db.set_status(gid, "finished")
    assert [g["id"] for g in await db.list_by_status("finished")] == [gid]


async def test_rebind_post(db):
    gid, _ = await _make_giveaway(db)
    pid2 = await db.create_post("Другой пост", "file_id_123")
    await db.set_post(gid, pid2)
    g = await db.get_giveaway(gid)
    assert g["post_id"] == pid2
    assert (await db.get_post(pid2))["photo_file_id"] == "file_id_123"


async def test_missing_rows(db):
    assert await db.get_giveaway(999) is None
    assert await db.get_post(999) is None
    assert await db.count_participants(999) == 0


async def test_series_crud(db):
    pid = await db.create_post("Пост", None)
    sid = await db.create_series("Еженедельный", "Приз", 1, pid, 0, "18:00", 24)
    s = await db.get_series(sid)
    assert s["weekday"] == 0
    assert s["start_time"] == "18:00"
    assert s["duration_hours"] == 24
    assert s["enabled"]
    await db.set_series_enabled(sid, False)
    assert not (await db.get_series(sid))["enabled"]
    assert await db.list_series(enabled_only=True) == []
    await db.set_series_enabled(sid, True)
    assert len(await db.list_series(enabled_only=True)) == 1
    await db.delete_series(sid)
    assert await db.get_series(sid) is None


async def test_giveaway_series_link(db):
    pid = await db.create_post("Пост", None)
    sid = await db.create_series("S", "P", 1, pid, 0, "18:00", 24)
    start = now_utc()
    gid = await db.create_giveaway(
        "S", "P", 1, start, start + timedelta(hours=24), pid, series_id=sid
    )
    assert (await db.get_giveaway(gid))["series_id"] == sid
    g_plain, _ = await _make_giveaway(db)
    assert (await db.get_giveaway(g_plain))["series_id"] is None


async def test_migration_old_schema(tmp_path):
    import aiosqlite

    path = str(tmp_path / "old.db")
    async with aiosqlite.connect(path) as c:
        await c.execute(
            "CREATE TABLE giveaways (id INTEGER PRIMARY KEY, title TEXT, status TEXT)"
        )
        await c.commit()
    d = Database(path)
    await d.connect()
    async with d._conn.execute("PRAGMA table_info(giveaways)") as cur:
        cols = {r["name"] for r in await cur.fetchall()}
    assert {"finished_at", "series_id", "balance_prize_kopeks"} <= cols
    await d.close()


async def test_migration_series_balance_column(tmp_path):
    import aiosqlite

    path = str(tmp_path / "old_series.db")
    async with aiosqlite.connect(path) as c:
        await c.execute(
            "CREATE TABLE series (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL,"
            " prize TEXT NOT NULL, winners_count INTEGER NOT NULL, post_id INTEGER,"
            " weekday INTEGER NOT NULL, start_time TEXT NOT NULL, duration_hours INTEGER NOT NULL,"
            " enabled INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL)"
        )
        await c.commit()
    d = Database(path)
    await d.connect()
    async with d._conn.execute("PRAGMA table_info(series)") as cur:
        cols = {r["name"] for r in await cur.fetchall()}
    assert "balance_prize_kopeks" in cols
    pid = await d.create_post("Пост", None)
    sid = await d.create_series("S", "P", 1, pid, 0, "18:00", 24, balance_prize_kopeks=700)
    assert (await d.get_series(sid))["balance_prize_kopeks"] == 700
    await d.close()


async def test_balance_prize_and_win_status(db):
    pid = await db.create_post("Пост", None)
    start = now_utc()
    gid = await db.create_giveaway(
        "G", "P", 1, start, start + timedelta(hours=1), pid, balance_prize_kopeks=5000
    )
    assert (await db.get_giveaway(gid))["balance_prize_kopeks"] == 5000
    await db.add_participant(gid, 7, "u7", "U Seven")
    await db.record_winners(gid, [7], initial_status="pending")
    await db.set_win_prize_status(gid, 7, "issued")
    rows = await db.wins_with_status(gid)
    assert rows[0]["prize_status"] == "issued"
    assert rows[0]["username"] == "u7"
    sid = await db.create_series(
        "S", "P", 1, pid, 0, "18:00", 24, balance_prize_kopeks=700
    )
    assert (await db.get_series(sid))["balance_prize_kopeks"] == 700


async def test_wins_and_previous_finished(db):
    g1, _ = await _make_giveaway(db)
    g2, _ = await _make_giveaway(db)
    assert await db.previous_finished_id(g2) is None
    await db.set_status(g1, "finished")
    await db.record_winners(g1, [1, 2])
    assert (await db.get_giveaway(g1))["finished_at"] is not None
    assert set(await db.winner_ids(g1)) == {1, 2}
    assert await db.previous_finished_id(g2) == g1
    await db.set_status(g2, "finished")
    await db.record_winners(g2, [3])
    g3, _ = await _make_giveaway(db)
    assert await db.previous_finished_id(g3) == g2
    assert await db.winner_ids(g3) == []
