from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from aiogram.enums import ChatMemberStatus

from rozugrush.config import Config
from rozugrush.db import Database
from rozugrush.services import finish_giveaway
from rozugrush.timeutil import now_utc

CFG = Config("x", frozenset({1}), -100, 3, "unused")


@pytest.fixture
async def db(tmp_path):
    d = Database(str(tmp_path / "t.db"))
    await d.connect()
    yield d
    await d.close()


def _bot():
    bot = AsyncMock()
    bot.get_chat_member.return_value = SimpleNamespace(status=ChatMemberStatus.MEMBER)
    return bot


async def _active_giveaway(db, winners_count=1):
    pid = await db.create_post("Пост", None)
    start = now_utc() - timedelta(minutes=5)
    end = now_utc() + timedelta(minutes=5)
    gid = await db.create_giveaway("G", "Приз", winners_count, start, end, pid)
    await db.set_status(gid, "active")
    await db.set_channel_message(gid, 100)
    return gid


async def _join(db, gid, *uids):
    for uid in uids:
        await db.add_participant(gid, uid, f"u{uid}", f"U{uid}")


async def test_no_consecutive_wins(db):
    bot = _bot()
    g1 = await _active_giveaway(db)
    await _join(db, g1, 1, 2)
    await finish_giveaway(bot, db, CFG, g1)
    w1 = await db.winner_ids(g1)
    assert len(w1) == 1

    g2 = await _active_giveaway(db)
    await _join(db, g2, 1, 2)
    await finish_giveaway(bot, db, CFG, g2)
    w2 = await db.winner_ids(g2)
    assert len(w2) == 1
    assert w2[0] != w1[0]
    assert (await db.get_giveaway(g2))["status"] == "finished"


async def test_winner_eligible_again_after_one_giveaway(db):
    bot = _bot()
    g1 = await _active_giveaway(db)
    await _join(db, g1, 1, 2)
    await finish_giveaway(bot, db, CFG, g1)
    w1 = (await db.winner_ids(g1))[0]

    g2 = await _active_giveaway(db)
    await _join(db, g2, 1, 2)
    await finish_giveaway(bot, db, CFG, g2)

    g3 = await _active_giveaway(db)
    await _join(db, g3, w1)
    await finish_giveaway(bot, db, CFG, g3)
    assert await db.winner_ids(g3) == [w1]


async def test_all_participants_excluded_no_winners(db):
    bot = _bot()
    g1 = await _active_giveaway(db)
    await _join(db, g1, 1)
    await finish_giveaway(bot, db, CFG, g1)

    g2 = await _active_giveaway(db)
    await _join(db, g2, 1)
    await finish_giveaway(bot, db, CFG, g2)
    assert await db.winner_ids(g2) == []
    assert (await db.get_giveaway(g2))["status"] == "finished"
