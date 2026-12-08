import html
import random
from collections.abc import Awaitable, Callable
from datetime import timedelta

from aiogram import Bot
from aiogram.enums import ChatMemberStatus, ParseMode
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from .config import Config
from .db import Database
from .timeutil import now_utc

SUBSCRIBED_STATUSES = {
    ChatMemberStatus.CREATOR,
    ChatMemberStatus.ADMINISTRATOR,
    ChatMemberStatus.MEMBER,
}


async def is_subscribed(bot: Bot, channel_id: int | str, user_id: int) -> bool:
    try:
        member = await bot.get_chat_member(channel_id, user_id)
    except (TelegramBadRequest, TelegramForbiddenError):
        return False
    if member.status == ChatMemberStatus.RESTRICTED:
        return bool(member.is_member)
    return member.status in SUBSCRIBED_STATUSES


def join_keyboard(giveaway_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="🎉 Участвовать", callback_data=f"join:{giveaway_id}"
                )
            ]
        ]
    )


async def publish_giveaway(bot: Bot, db: Database, sched, cfg: Config, gid: int) -> None:
    g = await db.get_giveaway(gid)
    if not g or g["status"] != "scheduled":
        return
    post = await db.get_post(g["post_id"])
    if post is None:
        return
    kb = join_keyboard(gid)
    if post["photo_file_id"]:
        msg = await bot.send_photo(
            cfg.channel_id,
            photo=post["photo_file_id"],
            caption=post["text"],
            reply_markup=kb,
            parse_mode=None,
        )
    else:
        msg = await bot.send_message(
            cfg.channel_id, post["text"], reply_markup=kb, parse_mode=None
        )
    await db.set_channel_message(gid, msg.message_id)
    await db.set_status(gid, "active")
    sched.schedule_end(g)


async def streak_excluded_ids(db: Database, gid: int) -> frozenset[int]:
    prev = await db.previous_finished_id(gid)
    if prev is None:
        return frozenset()
    return frozenset(await db.winner_ids(prev))


async def select_winners(
    participants: list[dict],
    count: int,
    is_subscribed: Callable[[int], Awaitable[bool]],
    excluded_ids: frozenset[int] = frozenset(),
) -> list[dict]:
    pool = list(participants)
    random.shuffle(pool)
    winners = []
    for p in pool:
        if len(winners) >= count:
            break
        if p["user_id"] in excluded_ids:
            continue
        if await is_subscribed(p["user_id"]):
            winners.append(p)
    return winners


def _mention(p: dict) -> str:
    if p["username"]:
        return "@" + p["username"]
    name = html.escape(p["full_name"] or "Участник")
    return f'<a href="tg://user?id={p["user_id"]}">{name}</a>'


async def finish_giveaway(bot: Bot, db: Database, cfg: Config, gid: int) -> None:
    g = await db.get_giveaway(gid)
    if not g or g["status"] != "active":
        return
    participants = await db.list_participants(gid)
    excluded = await streak_excluded_ids(db, gid)
    winners = await select_winners(
        participants,
        g["winners_count"],
        lambda uid: is_subscribed(bot, cfg.channel_id, uid),
        excluded,
    )
    lines = [
        f"🏁 Розыгрыш «{html.escape(g['title'])}» завершён!",
        f"Приз: {html.escape(g['prize'])}",
        f"Участников: {len(participants)}",
        "",
    ]
    if winners:
        lines.append("🏆 Победители:")
        lines.extend(_mention(p) for p in winners)
    elif participants:
        lines.append(
            "Победителей нет: все участники отписаны от канала или выиграли предыдущий розыгрыш."
        )
    else:
        lines.append("Никто не участвовал.")
    await bot.send_message(
        cfg.channel_id,
        "\n".join(lines),
        reply_to_message_id=g["channel_message_id"],
        parse_mode=ParseMode.HTML,
    )
    if g["channel_message_id"]:
        try:
            await bot.edit_message_reply_markup(
                cfg.channel_id, g["channel_message_id"], reply_markup=None
            )
        except TelegramBadRequest:
            pass
    await db.record_winners(gid, [w["user_id"] for w in winners])
    await db.set_status(gid, "finished")


async def spawn_series_giveaway(db: Database, sched, sid: int) -> None:
    s = await db.get_series(sid)
    if not s or not s["enabled"]:
        return
    start = now_utc()
    end = start + timedelta(hours=s["duration_hours"])
    gid = await db.create_giveaway(
        s["title"], s["prize"], s["winners_count"], start, end, s["post_id"], series_id=sid
    )
    sched.schedule_start({"id": gid, "start_at": start})


async def cancel_giveaway(bot: Bot, db: Database, sched, cfg: Config, gid: int) -> None:
    g = await db.get_giveaway(gid)
    if not g or g["status"] not in ("scheduled", "active"):
        return
    sched.cancel(gid)
    if g["status"] == "active" and g["channel_message_id"]:
        try:
            await bot.edit_message_reply_markup(
                cfg.channel_id, g["channel_message_id"], reply_markup=None
            )
        except TelegramBadRequest:
            pass
    await db.set_status(gid, "cancelled")
