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
from .timeutil import now_utc

log = logging.getLogger(__name__)

SUBSCRIBED_STATUSES = {
    ChatMemberStatus.CREATOR,
    ChatMemberStatus.ADMINISTRATOR,
    ChatMemberStatus.MEMBER,
}


async def is_subscribed(bot: Bot, channel_id: int | str, user_id: int) -> bool:
    try:
        member = await bot.get_chat_member(chat_id=channel_id, user_id=user_id)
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


async def issue_balance_prizes(db: Database, bedolaga: BedolagaClient, gid: int) -> list[dict]:
    g = await db.get_giveaway(gid)
    rows = await db.wins_with_status(gid)
    pending = [r for r in rows if r["prize_status"] != "issued"]
    for r in pending:
        try:
            user_id = await bedolaga.get_user_id(r["user_id"])
            if user_id is None:
                status = "not_found"
            else:
                await bedolaga.add_balance(
                    user_id,
                    g["balance_prize_kopeks"],
                    f"Приз в розыгрыше #{gid} «{g['title']}»",
                )
                status = "issued"
        except (BedolagaError, aiohttp.ClientError, asyncio.TimeoutError):
            log.exception("Ошибка выдачи приза в розыгрыше %s пользователю %s", gid, r["user_id"])
            status = "error"
        await db.set_win_prize_status(gid, r["user_id"], status)
        r["prize_status"] = status
    return [r for r in pending if r["prize_status"] != "issued"]


async def notify_admin_unissued(bot: Bot, cfg: Config, g: dict, unissued: list[dict]) -> None:
    amount = fmt_rubles(g["balance_prize_kopeks"])
    lines = [
        f"⚠️ Приз на баланс не выдан автоматически — розыгрыш #{g['id']} «{g['title']}».",
        f"Начисли вручную в Bedolaga по {amount}:",
    ]
    for r in unissued:
        contact = f"@{r['username']}" if r["username"] else (r["full_name"] or "Участник")
        reason = "не найден в Bedolaga" if r["prize_status"] == "not_found" else "ошибка API"
        lines.append(f"• {contact} (id {r['user_id']}) — {reason}")
    text = "\n".join(lines)
    for admin_id in cfg.admin_ids:
        try:
            await bot.send_message(chat_id=admin_id, text=text)
        except (TelegramBadRequest, TelegramForbiddenError):
            log.warning("Не удалось отправить уведомление админу %s", admin_id)


async def run_self_test(
    bot: Bot, cfg: Config, bedolaga: BedolagaClient | None, admin_id: int, kopeks: int
) -> list[str]:
    lines = ["🧪 Тест Rozugrush:"]
    try:
        msg = await bot.send_message(
            chat_id=cfg.channel_id,
            text="🧪 Тест Rozugrush: отправка сообщений в канал работает.",
        )
        lines.append("✅ Отправка сообщений в канал")
        try:
            await bot.delete_message(chat_id=cfg.channel_id, message_id=msg.message_id)
        except TelegramAPIError:
            lines.append("⚠️ Тестовое сообщение не удалено (нет права удаления)")
    except TelegramAPIError as e:
        lines.append(f"❌ Отправка в канал: {e}")
    try:
        member = await bot.get_chat_member(chat_id=cfg.channel_id, user_id=admin_id)
        lines.append(f"✅ Проверка подписки (твой статус: {member.status})")
    except TelegramAPIError as e:
        lines.append(f"❌ Проверка подписки: {e}")
    if bedolaga is None:
        lines.append("⚪ Bedolaga не настроен (BEDOLAGA_URL / BEDOLAGA_API_KEY в .env)")
        return lines
    bedolaga_errors = (BedolagaError, aiohttp.ClientError, asyncio.TimeoutError)
    try:
        health = await bedolaga.health()
        lines.append(f"✅ Bedolaga /health: {health.get('status', '?')}")
    except bedolaga_errors as e:
        lines.append(f"❌ Bedolaga /health: {e}")
    try:
        uid = await bedolaga.get_user_id(admin_id)
    except bedolaga_errors as e:
        lines.append(f"❌ Поиск тебя в Bedolaga: {e}")
        return lines
    if uid is None:
        lines.append("⚠️ Ты не найден в Bedolaga — запусти бота-магазина (/start)")
        return lines
    lines.append(f"✅ Поиск в Bedolaga (твой id: {uid})")
    if kopeks > 0:
        try:
            await bedolaga.add_balance(uid, kopeks, "Rozugrush /test")
            lines.append(f"✅ Пополнение твоего баланса на {fmt_rubles(kopeks)}")
        except bedolaga_errors as e:
            lines.append(f"❌ Пополнение баланса: {e}")
    return lines


async def finish_giveaway(
    bot: Bot, db: Database, cfg: Config, gid: int, bedolaga: BedolagaClient | None = None
) -> None:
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
        chat_id=cfg.channel_id,
        text="\n".join(lines),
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
        unissued = await issue_balance_prizes(db, bedolaga, gid)
        if unissued:
            await notify_admin_unissued(bot, cfg, g, unissued)
    await db.set_status(gid, "finished")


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
