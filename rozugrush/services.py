import asyncio
import html
import logging
import random
from collections.abc import Awaitable, Callable
from datetime import timedelta

import aiohttp
from aiogram import Bot
from aiogram.enums import ChatMemberStatus, ParseMode
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest, TelegramForbiddenError
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup

from .bedolaga import BedolagaClient, BedolagaError
from .config import Config
from .db import Database
from .texts import DEFAULT_TEXTS, btn, get_text
from .timeutil import now_utc

log = logging.getLogger(__name__)

SUBSCRIBED_STATUSES = {
    ChatMemberStatus.CREATOR,
    ChatMemberStatus.ADMINISTRATOR,
    ChatMemberStatus.MEMBER,
}

# Блок {winners} в итогах: часть единственного шаблона result_message,
# поэтому не выносится в отдельные редактируемые настройки.
RESULT_WINNERS_HEADER = "🏆 Победители:"
RESULT_NO_WINNERS = "Победителей нет: все участники отписаны от канала или выиграли предыдущий розыгрыш."
RESULT_NO_PARTICIPANTS = "Никто не участвовал."


async def is_subscribed(bot: Bot, channel_id: int | str, user_id: int) -> bool:
    try:
        member = await bot.get_chat_member(chat_id=channel_id, user_id=user_id)
    except (TelegramBadRequest, TelegramForbiddenError):
        return False
    if member.status == ChatMemberStatus.RESTRICTED:
        return bool(member.is_member)
    return member.status in SUBSCRIBED_STATUSES


async def join_keyboard(db: Database, giveaway_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=await btn(db, "btn_join"),
                    callback_data=f"join:{giveaway_id}",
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
    kb = await join_keyboard(db, gid)
    if post["photo_file_id"]:
        msg = await bot.send_photo(
            chat_id=cfg.channel_id,
            photo=post["photo_file_id"],
            caption=post["text"],
            reply_markup=kb,
            parse_mode=None,
        )
    else:
        msg = await bot.send_message(
            chat_id=cfg.channel_id, text=post["text"], reply_markup=kb, parse_mode=None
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


def fmt_rubles(kopeks: int) -> str:
    text = f"{kopeks / 100:.2f}".rstrip("0").rstrip(".")
    return f"{text} ₽"


async def _dm(bot: Bot, user_id: int, text: str) -> None:
    if not text:
        return
    try:
        await bot.send_message(chat_id=user_id, text=text)
    except (TelegramBadRequest, TelegramForbiddenError):
        log.info("DM не доставлен пользователю %s (не запускал бота)", user_id)


async def issue_balance_prizes(
    bot: Bot, db: Database, cfg: Config, bedolaga: BedolagaClient, gid: int
) -> list[dict]:
    g = await db.get_giveaway(gid)
    amount = fmt_rubles(g["balance_prize_kopeks"])
    description = await get_text(db, "bedolaga_prize_description", id=gid, title=g["title"])
    rows = await db.wins_with_status(gid)
    pending = [r for r in rows if r["prize_status"] != "issued"]
    for r in pending:
        try:
            user_id = await bedolaga.get_user_id(r["user_id"])
            if user_id is None:
                status = "not_found"
            else:
                await bedolaga.add_balance(user_id, g["balance_prize_kopeks"], description)
                status = "issued"
        except (BedolagaError, aiohttp.ClientError, asyncio.TimeoutError):
            log.exception("Ошибка выдачи приза в розыгрыше %s пользователю %s", gid, r["user_id"])
            status = "error"
        await db.set_win_prize_status(gid, r["user_id"], status)
        r["prize_status"] = status
        if status == "issued":
            await _dm(
                bot,
                r["user_id"],
                await get_text(db, "prize_dm", title=g["title"], amount=amount),
            )
    return [r for r in pending if r["prize_status"] != "issued"]


async def notify_admin_unissued(bot: Bot, db: Database, cfg: Config, g: dict, unissued: list[dict]) -> None:
    amount = fmt_rubles(g["balance_prize_kopeks"])
    lines = [
        await get_text(db, "admin_unissued_header", id=g["id"], title=g["title"], amount=amount),
    ]
    for r in unissued:
        contact = f"@{r['username']}" if r["username"] else (r["full_name"] or "Участник")
        reason = await get_text(
            db,
            "unissued_reason_not_found" if r["prize_status"] == "not_found" else "unissued_reason_error",
        )
        lines.append(
            await get_text(db, "admin_unissued_line", contact=contact, user_id=r["user_id"], reason=reason)
        )
    text = "\n".join(line for line in lines if line)
    for admin_id in cfg.admin_ids:
        await _dm(bot, admin_id, text)


async def run_self_test(
    bot: Bot, db: Database, cfg: Config, bedolaga: BedolagaClient | None, admin_id: int, kopeks: int
) -> list[str]:
    lines = [await get_text(db, "selftest_header")]
    try:
        msg = await bot.send_message(
            chat_id=cfg.channel_id,
            text=await get_text(db, "selftest_channel_msg") or DEFAULT_TEXTS["selftest_channel_msg"],
        )
        lines.append(await get_text(db, "selftest_channel_ok"))
        try:
            await bot.delete_message(chat_id=cfg.channel_id, message_id=msg.message_id)
        except TelegramAPIError:
            lines.append(await get_text(db, "selftest_channel_not_deleted"))
    except TelegramAPIError as e:
        lines.append(await get_text(db, "selftest_channel_fail", error=e))
    try:
        member = await bot.get_chat_member(chat_id=cfg.channel_id, user_id=admin_id)
        lines.append(await get_text(db, "selftest_sub_ok", status=member.status))
    except TelegramAPIError as e:
        lines.append(await get_text(db, "selftest_sub_fail", error=e))
    if bedolaga is None:
        lines.append(await get_text(db, "selftest_no_bedolaga"))
        return lines
    bedolaga_errors = (BedolagaError, aiohttp.ClientError, asyncio.TimeoutError)
    try:
        health = await bedolaga.health()
        lines.append(await get_text(db, "selftest_health_ok", status=health.get("status", "?")))
    except bedolaga_errors as e:
        lines.append(await get_text(db, "selftest_health_fail", error=e))
    try:
        uid = await bedolaga.get_user_id(admin_id)
    except bedolaga_errors as e:
        lines.append(await get_text(db, "selftest_lookup_fail", error=e))
        return lines
    if uid is None:
        lines.append(await get_text(db, "selftest_not_found"))
        return lines
    lines.append(await get_text(db, "selftest_lookup_ok", uid=uid))
    if kopeks > 0:
        try:
            description = await get_text(db, "bedolaga_test_description")
            await bedolaga.add_balance(uid, kopeks, description)
            amount = fmt_rubles(kopeks)
            lines.append(await get_text(db, "selftest_topup_ok", amount=amount))
            await _dm(bot, admin_id, await get_text(db, "test_dm", amount=amount))
        except bedolaga_errors as e:
            lines.append(await get_text(db, "selftest_topup_fail", error=e))
    return lines


async def finish_giveaway(
    bot: Bot, db: Database, cfg: Config, gid: int, bedolaga: BedolagaClient | None = None
) -> None:
    g = await db.get_giveaway(gid)
    if not g or g["status"] != "active":
        return
    participants = await db.list_participants(gid)
    excluded = (
        await streak_excluded_ids(db, gid) if len(participants) > 1 else frozenset()
    )
    winners = await select_winners(
        participants,
        g["winners_count"],
        lambda uid: is_subscribed(bot, cfg.channel_id, uid),
        excluded,
    )
    if winners:
        winners_block = RESULT_WINNERS_HEADER + "\n" + "\n".join(_mention(p) for p in winners)
    elif participants:
        winners_block = RESULT_NO_WINNERS
    else:
        winners_block = RESULT_NO_PARTICIPANTS
    text = await get_text(
        db,
        "result_message",
        title=html.escape(g["title"]),
        prize=html.escape(g["prize"]),
        count=len(participants),
        winners=winners_block,
    )
    if text:
        await bot.send_message(
            chat_id=cfg.channel_id,
            text=text.rstrip(),
            reply_to_message_id=g["channel_message_id"],
            parse_mode=ParseMode.HTML,
        )
    if g["channel_message_id"]:
        try:
            await bot.edit_message_reply_markup(
                chat_id=cfg.channel_id, message_id=g["channel_message_id"], reply_markup=None
            )
        except TelegramBadRequest:
            pass
    balance_prize = g["balance_prize_kopeks"] > 0 and bedolaga is not None
    await db.record_winners(
        gid, [w["user_id"] for w in winners], initial_status="pending" if balance_prize else None
    )
    if balance_prize:
        unissued = await issue_balance_prizes(bot, db, cfg, bedolaga, gid)
        if unissued:
            await notify_admin_unissued(bot, db, cfg, g, unissued)
    await db.set_status(gid, "finished")


async def repeat_giveaway(db: Database, sched, gid: int) -> int | None:
    g = await db.get_giveaway(gid)
    if not g:
        return None
    start = now_utc()
    new_id = await db.create_giveaway(
        g["title"],
        g["prize"],
        g["winners_count"],
        start,
        start + timedelta(minutes=1),
        g["post_id"],
        balance_prize_kopeks=g["balance_prize_kopeks"],
    )
    sched.schedule_start({"id": new_id, "start_at": start})
    return new_id


async def spawn_series_giveaway(db: Database, sched, sid: int) -> None:
    s = await db.get_series(sid)
    if not s or not s["enabled"]:
        return
    start = now_utc()
    end = start + timedelta(hours=s["duration_hours"])
    gid = await db.create_giveaway(
        s["title"],
        s["prize"],
        s["winners_count"],
        start,
        end,
        s["post_id"],
        series_id=sid,
        balance_prize_kopeks=s["balance_prize_kopeks"],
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
                chat_id=cfg.channel_id, message_id=g["channel_message_id"], reply_markup=None
            )
        except TelegramBadRequest:
            pass
    await db.set_status(gid, "cancelled")
