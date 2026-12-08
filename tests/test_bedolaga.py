from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from aiogram.enums import ChatMemberStatus

from rozugrush.bedolaga import BedolagaError
from rozugrush.config import Config
from rozugrush.db import Database
from rozugrush.services import finish_giveaway, fmt_rubles, issue_balance_prizes
from rozugrush.timeutil import now_utc

CFG = Config("x", frozenset({111}), -100, 3, "unused")


@pytest.fixture
async def db(tmp_path):
    d = Database(str(tmp_path / "t.db"))
    await d.connect()
    yield d
    await d.close()


async def _active_giveaway(db, kopeks=10000):
    pid = await db.create_post("Пост", None)
    start = now_utc() - timedelta(minutes=10)
    end = now_utc() - timedelta(minutes=5)
    gid = await db.create_giveaway(
        "G", "Приз", 1, start, end, pid, balance_prize_kopeks=kopeks
    )
    await db.set_status(gid, "active")
    await db.set_channel_message(gid, 100)
    await db.add_participant(gid, 1, "u1", "U One")
    await db.add_participant(gid, 2, None, "U Two")
    return gid


def _bot():
    bot = AsyncMock()
    bot.get_chat_member.return_value = SimpleNamespace(status=ChatMemberStatus.MEMBER)
    return bot


def test_fmt_rubles():
    assert fmt_rubles(10000) == "100 ₽"
    assert fmt_rubles(10050) == "100.5 ₽"
    assert fmt_rubles(1) == "0.01 ₽"


async def test_issue_success(db):
    gid = await _active_giveaway(db)
    await db.record_winners(gid, [1], initial_status="pending")
    client = AsyncMock()
    client.get_user_id.return_value = 55
    bot = _bot()
    unissued = await issue_balance_prizes(bot, db, CFG, client, gid)
    assert unissued == []
    client.add_balance.assert_awaited_once()
    args = client.add_balance.await_args.args
    assert args[0] == 55
    assert args[1] == 10000
    rows = await db.wins_with_status(gid)
    assert rows[0]["prize_status"] == "issued"
    dm = [c for c in bot.send_message.await_args_list if c.kwargs["chat_id"] == 1]
    assert len(dm) == 1
    assert "100 ₽" in dm[0].kwargs["text"]


async def test_issue_not_found_and_error(db):
    gid = await _active_giveaway(db)
    await db.record_winners(gid, [1, 2], initial_status="pending")
    client = AsyncMock()

    async def get_user(tid):
        return None if tid == 1 else 55

    client.get_user_id.side_effect = get_user
    client.add_balance.side_effect = BedolagaError("HTTP 500")
    unissued = await issue_balance_prizes(_bot(), db, CFG, client, gid)
    assert {r["user_id"]: r["prize_status"] for r in unissued} == {
        1: "not_found",
        2: "error",
    }


async def test_retry_skips_issued(db):
    gid = await _active_giveaway(db)
    await db.record_winners(gid, [1], initial_status="issued")
    client = AsyncMock()
    unissued = await issue_balance_prizes(_bot(), db, CFG, client, gid)
    assert unissued == []
    client.get_user_id.assert_not_awaited()


async def test_finish_not_found_dms_admin_post_unchanged(db):
    gid = await _active_giveaway(db)
    bot = _bot()
    client = AsyncMock()
    client.get_user_id.return_value = None
    await finish_giveaway(bot, db, CFG, gid, bedolaga=client)
    channel_calls = [
        c for c in bot.send_message.await_args_list if c.kwargs["chat_id"] == CFG.channel_id
    ]
    assert len(channel_calls) == 1
    assert "не найден" not in channel_calls[0].kwargs["text"]
    admin_calls = [c for c in bot.send_message.await_args_list if c.kwargs["chat_id"] == 111]
    assert len(admin_calls) == 1
    text = admin_calls[0].kwargs["text"]
    assert "100 ₽" in text
    assert "id" in text
    rows = await db.wins_with_status(gid)
    assert rows[0]["prize_status"] == "not_found"
    assert (await db.get_giveaway(gid))["status"] == "finished"


async def test_finish_issued_no_admin_dm(db):
    gid = await _active_giveaway(db)
    bot = _bot()
    client = AsyncMock()
    client.get_user_id.return_value = 55
    await finish_giveaway(bot, db, CFG, gid, bedolaga=client)
    admin_calls = [c for c in bot.send_message.await_args_list if c.kwargs["chat_id"] == 111]
    assert admin_calls == []
    rows = await db.wins_with_status(gid)
    assert rows[0]["prize_status"] == "issued"


async def test_finish_without_bedolaga_no_statuses(db):
    gid = await _active_giveaway(db, kopeks=0)
    bot = _bot()
    await finish_giveaway(bot, db, CFG, gid)
    rows = await db.wins_with_status(gid)
    assert rows[0]["prize_status"] is None
