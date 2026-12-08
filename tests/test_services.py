from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from aiogram import Bot
from aiogram.enums import ChatMemberStatus
from aiogram.exceptions import TelegramForbiddenError

from rozugrush.config import Config
from rozugrush.db import Database
from rozugrush.services import cancel_giveaway, finish_giveaway, run_self_test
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
    g1 = await _active_giveaway(db, winners_count=2)
    await _join(db, g1, 1, 2)
    await finish_giveaway(bot, db, CFG, g1)
    assert len(await db.winner_ids(g1)) == 2

    g2 = await _active_giveaway(db)
    await _join(db, g2, 1, 2)
    await finish_giveaway(bot, db, CFG, g2)
    assert await db.winner_ids(g2) == []
    assert (await db.get_giveaway(g2))["status"] == "finished"


def _real_bot():
    bot = Bot("123456:TEST")
    bot.session = AsyncMock(
        return_value=SimpleNamespace(status=ChatMemberStatus.MEMBER, message_id=77)
    )
    return bot


async def test_finish_real_bot_method_signatures(db):
    gid = await _active_giveaway(db)
    await _join(db, gid, 1, 2)
    await finish_giveaway(_real_bot(), db, CFG, gid)
    assert (await db.get_giveaway(gid))["status"] == "finished"


async def test_cancel_real_bot_method_signatures(db):
    gid = await _active_giveaway(db)
    sched = SimpleNamespace(cancel=lambda gid: None)
    await cancel_giveaway(_real_bot(), db, sched, CFG, gid)
    assert (await db.get_giveaway(gid))["status"] == "cancelled"


def _selftest_bot():
    bot = AsyncMock()
    bot.send_message.return_value = SimpleNamespace(message_id=77)
    bot.get_chat_member.return_value = SimpleNamespace(status=ChatMemberStatus.MEMBER)
    return bot


async def test_self_test_all_ok(db):
    client = AsyncMock()
    client.health.return_value = {"status": "ok"}
    client.get_user_id.return_value = 55
    lines = await run_self_test(_selftest_bot(), db, CFG, client, 111, 100)
    text = "\n".join(lines)
    assert "❌" not in text
    assert "Пополнение" in text
    client.add_balance.assert_awaited_once_with(55, 100, "Rozugrush /test")


async def test_self_test_no_bedolaga(db):
    lines = await run_self_test(_selftest_bot(), db, CFG, None, 111, 100)
    assert any("не настроен" in line for line in lines)


async def test_self_test_channel_fail(db):
    bot = _selftest_bot()
    bot.send_message.side_effect = TelegramForbiddenError(
        SimpleNamespace(), "bot is not a member"
    )
    lines = await run_self_test(bot, db, CFG, None, 111, 0)
    assert any("❌ Отправка в канал" in line for line in lines)


async def test_self_test_user_not_found(db):
    client = AsyncMock()
    client.health.return_value = {"status": "ok"}
    client.get_user_id.return_value = None
    lines = await run_self_test(_selftest_bot(), db, CFG, client, 111, 100)
    assert any("не найден в Bedolaga" in line for line in lines)
    client.add_balance.assert_not_awaited()


async def test_self_test_topup_dm(db):
    client = AsyncMock()
    client.health.return_value = {"status": "ok"}
    client.get_user_id.return_value = 55
    bot = _selftest_bot()
    await run_self_test(bot, db, CFG, client, 111, 100)
    dms = [c for c in bot.send_message.await_args_list if c.kwargs["chat_id"] == 111]
    assert len(dms) == 1
    assert "1 ₽" in dms[0].kwargs["text"]


async def test_solo_participant_wins_repeatedly(db):
    bot = _bot()
    g1 = await _active_giveaway(db)
    await _join(db, g1, 1)
    await finish_giveaway(bot, db, CFG, g1)
    assert await db.winner_ids(g1) == [1]
    g2 = await _active_giveaway(db)
    await _join(db, g2, 1)
    await finish_giveaway(bot, db, CFG, g2)
    assert await db.winner_ids(g2) == [1]


async def test_result_template_editable(db):
    await db.set_text("result_message", "🏁 «{title}» готово!\nУчастников: {count}\n{winners}")
    gid = await _active_giveaway(db)
    await _join(db, gid, 1)
    bot = _bot()
    await finish_giveaway(bot, db, CFG, gid)
    channel_calls = [
        c for c in bot.send_message.await_args_list if c.kwargs["chat_id"] == CFG.channel_id
    ]
    text = channel_calls[0].kwargs["text"]
    assert "Приз:" not in text
    assert "готово" in text
    assert "🏆 Победители:" in text


async def test_result_no_participants_builtin(db):
    gid = await _active_giveaway(db)
    bot = _bot()
    await finish_giveaway(bot, db, CFG, gid)
    channel_calls = [
        c for c in bot.send_message.await_args_list if c.kwargs["chat_id"] == CFG.channel_id
    ]
    assert "Никто не участвовал." in channel_calls[0].kwargs["text"]


async def test_result_no_winners_builtin(db):
    from rozugrush.services import RESULT_NO_WINNERS

    g1 = await _active_giveaway(db, winners_count=2)
    await _join(db, g1, 1, 2)
    await finish_giveaway(_bot(), db, CFG, g1)
    g2 = await _active_giveaway(db)
    await _join(db, g2, 1, 2)
    bot = _bot()
    await finish_giveaway(bot, db, CFG, g2)
    channel_calls = [
        c for c in bot.send_message.await_args_list if c.kwargs["chat_id"] == CFG.channel_id
    ]
    assert RESULT_NO_WINNERS in channel_calls[0].kwargs["text"]


async def test_disabled_result_message_skips_channel_post(db):
    from rozugrush.texts import DEFAULT_TEXTS

    await db.set_text_disabled("result_message", True, DEFAULT_TEXTS["result_message"])
    gid = await _active_giveaway(db)
    await _join(db, gid, 1)
    bot = _bot()
    await finish_giveaway(bot, db, CFG, gid)
    channel_calls = [
        c for c in bot.send_message.await_args_list if c.kwargs["chat_id"] == CFG.channel_id
    ]
    assert channel_calls == []
    assert (await db.get_giveaway(gid))["status"] == "finished"
    assert await db.winner_ids(gid) == [1]


async def test_repeat_giveaway_one_minute(db):
    from rozugrush.services import repeat_giveaway

    pid = await db.create_post("Пост", None)
    start = now_utc() - timedelta(hours=2)
    gid = await db.create_giveaway(
        "G", "Приз", 2, start, start + timedelta(hours=1), pid, balance_prize_kopeks=5000
    )
    await db.set_status(gid, "finished")
    calls = []
    sched = SimpleNamespace(schedule_start=lambda g: calls.append(g))
    new_id = await repeat_giveaway(db, sched, gid)
    ng = await db.get_giveaway(new_id)
    assert ng["status"] == "scheduled"
    assert ng["title"] == "G"
    assert ng["winners_count"] == 2
    assert ng["post_id"] == pid
    assert ng["balance_prize_kopeks"] == 5000
    assert ng["series_id"] is None
    assert timedelta(seconds=59) < ng["end_at"] - ng["start_at"] <= timedelta(seconds=60)
    assert calls[0]["id"] == new_id
    assert await repeat_giveaway(db, sched, 999) is None


async def test_prize_dm_forbidden_swallowed(db):
    pid = await db.create_post("Пост", None)
    start = now_utc() - timedelta(minutes=5)
    gid = await db.create_giveaway(
        "G", "Приз", 1, start, start + timedelta(minutes=1), pid, balance_prize_kopeks=10000
    )
    await db.set_status(gid, "active")
    await db.set_channel_message(gid, 100)
    await _join(db, gid, 1)
    bot = _bot()

    async def send(chat_id, text, **kw):
        if chat_id == 1:
            raise TelegramForbiddenError(SimpleNamespace(), "bot can't initiate")
        return SimpleNamespace(message_id=1)

    bot.send_message.side_effect = send
    client = AsyncMock()
    client.get_user_id.return_value = 55
    await finish_giveaway(bot, db, CFG, gid, bedolaga=client)
    assert (await db.get_giveaway(gid))["status"] == "finished"
    assert (await db.wins_with_status(gid))[0]["prize_status"] == "issued"
