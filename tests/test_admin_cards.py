from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from rozugrush.config import Config
from rozugrush.db import Database
from rozugrush.handlers.admin import build_admin_router
from rozugrush.timeutil import now_utc

CFG = Config("x", frozenset({1}), -100, 3, "unused")


@pytest.fixture
async def db(tmp_path):
    d = Database(str(tmp_path / "t.db"))
    await d.connect()
    yield d
    await d.close()


def _handler(name):
    r = build_admin_router(CFG)
    return next(h.callback for h in r.callback_query.handlers if h.callback.__name__ == name)


def _cb(data):
    return SimpleNamespace(
        data=data, answer=AsyncMock(), message=SimpleNamespace(edit_text=AsyncMock())
    )


async def test_giv_card_merged_template(db):
    pid = await db.create_post("Пост", None)
    sid = await db.create_series("S", "Приз", 1, pid, 0, "18:00", 24)
    start = now_utc() - timedelta(hours=2)
    gid = await db.create_giveaway(
        "G", "Приз", 1, start, start + timedelta(hours=1), pid,
        series_id=sid, balance_prize_kopeks=10000,
    )
    await db.add_participant(gid, 1, "u1", "U One")
    await db.record_winners(gid, [1], initial_status="issued")
    await db.set_status(gid, "finished")

    cb = _cb(f"giv:{gid}")
    await _handler("cb_giv_card")(cb, db=db)
    text = cb.message.edit_text.await_args.args[0]
    assert f"🎁 Розыгрыш #{gid}: G" in text
    assert "Приз на баланс: 100 ₽" in text
    assert f"Серия: #{sid}" in text
    assert "Участников: 1" in text
    assert "@u1 — ✅ выдано" in text
    assert "\n\n" not in text
    assert "{" not in text


async def test_giv_card_scheduled_no_optional_lines(db):
    pid = await db.create_post("Пост", None)
    start = now_utc() + timedelta(hours=1)
    gid = await db.create_giveaway("G", "Приз", 2, start, start + timedelta(hours=2), pid)

    cb = _cb(f"giv:{gid}")
    await _handler("cb_giv_card")(cb, db=db)
    text = cb.message.edit_text.await_args.args[0]
    assert "Приз на баланс" not in text
    assert "Серия:" not in text
    assert "Участников:" not in text
    assert f"Пост: #{pid}" in text
    assert "\n\n" not in text


async def test_series_card_merged_template(db):
    pid = await db.create_post("Пост", None)
    sid = await db.create_series(
        "Еженедельный", "Приз", 2, pid, 0, "18:00", 24, balance_prize_kopeks=5000
    )
    sched = SimpleNamespace(next_run_time=lambda sid: None)

    cb = _cb(f"series:{sid}")
    await _handler("cb_series_card")(cb, db=db, sched=sched)
    text = cb.message.edit_text.await_args.args[0]
    assert f"🔁 Серия #{sid}: Еженедельный" in text
    assert "Приз на баланс: 50 ₽" in text
    assert "Повтор: пн в 18:00 (еженедельно)" in text
    assert "Длительность: 24 ч" in text
    assert "Ближайший запуск" not in text
    assert "\n\n" not in text
    assert "{" not in text
