from datetime import datetime

from aiogram import Bot, F, Router
from aiogram.filters import Command, CommandStart, Filter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup, Message

from ..bedolaga import BedolagaClient
from ..config import Config
from ..db import Database
from ..scheduler import GiveawayScheduler
from ..services import (
    cancel_giveaway,
    fmt_rubles,
    issue_balance_prizes,
    notify_admin_unissued,
    run_self_test,
)
from ..timeutil import fmt_local, now_utc, parse_iso, parse_local

STATUS_RU = {
    "scheduled": "🕒 запланирован",
    "active": "🟢 активен",
    "finished": "🏁 завершён",
    "cancelled": "❌ отменён",
}
WEEKDAYS_RU = ["Понедельник", "Вторник", "Среда", "Четверг", "Пятница", "Суббота", "Воскресенье"]
WEEKDAYS_SHORT = ["пн", "вт", "ср", "чт", "пт", "сб", "вс"]
PRIZE_STATUS_RU = {
    "issued": "✅ выдано",
    "not_found": "❌ не найден в Bedolaga",
    "error": "⚠️ ошибка выдачи",
    "pending": "🕒 ожидает выдачи",
}
BALANCE_QUESTION = "Приз на баланс Bedolaga в ₽ (0 — нет)?"


class IsAdmin(Filter):
    def __init__(self, ids: frozenset[int]):
        self.ids = ids

    async def __call__(self, event: Message | CallbackQuery) -> bool:
        return event.from_user is not None and event.from_user.id in self.ids


class NewGiveaway(StatesGroup):
    title = State()
    prize = State()
    balance_prize = State()
    winners = State()
    start_at = State()
    end_at = State()
    post = State()
    confirm = State()


class NewPost(StatesGroup):
    text = State()
    photo = State()


class NewSeries(StatesGroup):
    title = State()
    prize = State()
    balance_prize = State()
    winners = State()
    weekday = State()
    start_time = State()
    duration = State()
    post = State()
    confirm = State()


def main_menu_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="🎁 Розыгрыши", callback_data="menu:giv"),
                InlineKeyboardButton(text="📝 Посты", callback_data="menu:posts"),
            ],
            [
                InlineKeyboardButton(text="➕ Новый розыгрыш", callback_data="new:giv"),
                InlineKeyboardButton(text="✍️ Новый пост", callback_data="new:post"),
            ],
            [InlineKeyboardButton(text="🔁 Серии (повторяющиеся)", callback_data="menu:series")],
        ]
    )


def cancel_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="❌ Отмена", callback_data="fsm:cancel")]]
    )


def _back_kb(target: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(text="⬅️ Назад", callback_data=target)]]
    )


MENU_TEXT = "🎛 Админ-меню розыгрышей. Выбери действие:"
HELP_TEXT = (
    "Команды:\n"
    "/start — меню\n"
    "/newgiveaway — создать розыгрыш\n"
    "/newpost — создать пост\n"
    "/newseries — создать серию (еженедельный розыгрыш)\n"
    "/test [сумма ₽] — самопроверка: канал, подписка, Bedolaga, пополнение\n"
    "   твоего баланса (по умолчанию 1 ₽)\n"
    "/cancel — сбросить текущий диалог\n\n"
    "Время вводится в формате ДД.ММ.ГГГГ ЧЧ:ММ (или «сейчас» для старта)."
)


def build_admin_router(cfg: Config) -> Router:
    r = Router(name="admin")
    r.message.filter(F.chat.type == "private", IsAdmin(cfg.admin_ids))
    r.callback_query.filter(IsAdmin(cfg.admin_ids))

    async def _menu(target: Message) -> None:
        await target.answer(MENU_TEXT, reply_markup=main_menu_kb())

    @r.message(Command("cancel"))
    async def cmd_cancel(m: Message, state: FSMContext) -> None:
        await state.clear()
        await _menu(m)

    @r.message(CommandStart())
    @r.message(Command("help"))
    async def cmd_start(m: Message, state: FSMContext) -> None:
        await state.clear()
        await m.answer(HELP_TEXT)
        await _menu(m)

    @r.message(Command("newgiveaway"))
    async def cmd_new_giv(m: Message, state: FSMContext) -> None:
        await state.clear()
        await state.set_state(NewGiveaway.title)
        await m.answer("Название розыгрыша?", reply_markup=cancel_kb())

    @r.message(Command("newpost"))
    async def cmd_new_post(m: Message, state: FSMContext) -> None:
        await state.clear()
        await state.set_state(NewPost.text)
        await m.answer("Текст поста?", reply_markup=cancel_kb())

    @r.message(Command("test"))
    async def cmd_test(m: Message, bot: Bot, bedolaga: BedolagaClient | None) -> None:
        parts = (m.text or "").split()
        kopeks = 100
        if len(parts) > 1:
            try:
                rub = float(parts[1].replace(",", "."))
                if rub < 0:
                    raise ValueError
            except ValueError:
                await m.answer(
                    "Формат: /test [сумма ₽] — сумма пополнения твоего баланса "
                    "в Bedolaga (по умолчанию 1 ₽)."
                )
                return
            kopeks = round(rub * 100)
        lines = await run_self_test(bot, cfg, bedolaga, m.from_user.id, kopeks)
        await m.answer("\n".join(lines))

    @r.callback_query(F.data == "fsm:cancel")
    async def cb_fsm_cancel(cb: CallbackQuery, state: FSMContext) -> None:
        await state.clear()
        await cb.message.edit_text(MENU_TEXT, reply_markup=main_menu_kb())
        await cb.answer()

    @r.callback_query(F.data == "menu:main")
    async def cb_menu(cb: CallbackQuery) -> None:
        await cb.message.edit_text(MENU_TEXT, reply_markup=main_menu_kb())
        await cb.answer()

    @r.callback_query(F.data == "menu:giv")
    async def cb_giv_list(cb: CallbackQuery, db: Database) -> None:
        gs = await db.list_giveaways()
        rows = [
            [
                InlineKeyboardButton(
                    text=f"#{g['id']} {g['title'][:30]} — {STATUS_RU[g['status']]}",
                    callback_data=f"giv:{g['id']}",
                )
            ]
            for g in gs
        ]
        rows.append(
            [
                InlineKeyboardButton(text="➕ Новый", callback_data="new:giv"),
                InlineKeyboardButton(text="⬅️ Меню", callback_data="menu:main"),
            ]
        )
        text = "🎁 Розыгрыши:" if gs else "Розыгрышей пока нет."
        await cb.message.edit_text(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))
        await cb.answer()

    @r.callback_query(F.data == "menu:posts")
    async def cb_post_list(cb: CallbackQuery, db: Database) -> None:
        posts = await db.list_posts()
        rows = [
            [
                InlineKeyboardButton(
                    text=f"#{p['id']} {p['text'][:40]}", callback_data=f"post:{p['id']}"
                )
            ]
            for p in posts
        ]
        rows.append(
            [
                InlineKeyboardButton(text="➕ Новый", callback_data="new:post"),
                InlineKeyboardButton(text="⬅️ Меню", callback_data="menu:main"),
            ]
        )
        text = "📝 Посты:" if posts else "Постов пока нет."
        await cb.message.edit_text(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))
        await cb.answer()

    async def _show_card(target: CallbackQuery, db: Database, gid: int) -> None:
        g = await db.get_giveaway(gid)
        if g is None:
            await target.answer("Розыгрыш не найден.", show_alert=True)
            return
        lines = [
            f"🎁 Розыгрыш #{g['id']}: {g['title']}",
            f"Приз: {g['prize']}",
            f"Победителей: {g['winners_count']}",
            f"Старт: {fmt_local(g['start_at'], cfg.utc_offset_hours)}",
            f"Финиш: {fmt_local(g['end_at'], cfg.utc_offset_hours)}",
            f"Статус: {STATUS_RU[g['status']]}",
            f"Пост: #{g['post_id']}" if g["post_id"] else "Пост: не привязан",
        ]
        if g.get("series_id"):
            lines.append(f"Серия: #{g['series_id']}")
        if g["balance_prize_kopeks"] > 0:
            lines.insert(2, f"Приз на баланс: {fmt_rubles(g['balance_prize_kopeks'])}")
        if g["status"] in ("active", "finished"):
            lines.append(f"Участников: {await db.count_participants(gid)}")
        rows = []
        if g["status"] in ("scheduled", "active"):
            rows.append(
                [InlineKeyboardButton(text="❌ Отменить розыгрыш", callback_data=f"giv:cancel:{gid}")]
            )
        if g["status"] == "scheduled":
            rows.append(
                [InlineKeyboardButton(text="🔗 Привязать пост", callback_data=f"giv:link:{gid}")]
            )
        if g["status"] == "finished" and g["balance_prize_kopeks"] > 0:
            wins = await db.wins_with_status(gid)
            for w in wins:
                contact = (
                    f"@{w['username']}" if w["username"] else (w["full_name"] or f"id {w['user_id']}")
                )
                status = PRIZE_STATUS_RU.get(w["prize_status"] or "pending", w["prize_status"])
                lines.append(f"Приз: {contact} — {status}")
            if any(w["prize_status"] != "issued" for w in wins):
                rows.append(
                    [InlineKeyboardButton(text="🔁 Выдать невыданные", callback_data=f"giv:prizes:{gid}")]
                )
        rows.append([InlineKeyboardButton(text="⬅️ К списку", callback_data="menu:giv")])
        await target.message.edit_text(
            "\n".join(lines), reply_markup=InlineKeyboardMarkup(inline_keyboard=rows)
        )
        await target.answer()

    @r.callback_query(F.data.regexp(r"^giv:\d+$"))
    async def cb_giv_card(cb: CallbackQuery, db: Database) -> None:
        await _show_card(cb, db, int(cb.data.split(":")[1]))

    @r.callback_query(F.data.startswith("giv:cancel:"))
    async def cb_giv_cancel(cb: CallbackQuery, bot: Bot, db: Database, sched: GiveawayScheduler) -> None:
        gid = int(cb.data.split(":")[2])
        await cancel_giveaway(bot, db, sched, cfg, gid)
        await cb.answer("Розыгрыш отменён.")
        await _show_card(cb, db, gid)

    @r.callback_query(F.data.startswith("giv:prizes:"))
    async def cb_giv_prizes(
        cb: CallbackQuery, bot: Bot, db: Database, bedolaga: BedolagaClient | None
    ) -> None:
        gid = int(cb.data.split(":")[2])
        g = await db.get_giveaway(gid)
        if bedolaga is None:
            await cb.answer("Bedolaga не настроен (.env).", show_alert=True)
            return
        if not g or g["balance_prize_kopeks"] <= 0:
            await cb.answer("У розыгрыша нет приза на баланс.", show_alert=True)
            return
        unissued = await issue_balance_prizes(db, bedolaga, gid)
        if unissued:
            await notify_admin_unissued(bot, cfg, g, unissued)
            await cb.answer(
                f"Не выдано: {len(unissued)}. Контакты отправлены в личку.", show_alert=True
            )
        else:
            await cb.answer("Все призы выданы ✅")
        await _show_card(cb, db, gid)

    @r.callback_query(F.data.startswith("giv:link:"))
    async def cb_giv_link(cb: CallbackQuery, db: Database) -> None:
        gid = int(cb.data.split(":")[2])
        posts = await db.list_posts()
        if not posts:
            await cb.answer("Сначала создай пост (/newpost).", show_alert=True)
            return
        rows = [
            [
                InlineKeyboardButton(
                    text=f"#{p['id']} {p['text'][:40]}", callback_data=f"link:{gid}:{p['id']}"
                )
            ]
            for p in posts
        ]
        rows.append([InlineKeyboardButton(text="⬅️ Назад", callback_data=f"giv:{gid}")])
        await cb.message.edit_text(
            "Какой пост привязать?", reply_markup=InlineKeyboardMarkup(inline_keyboard=rows)
        )
        await cb.answer()

    @r.callback_query(F.data.startswith("link:"))
    async def cb_link(cb: CallbackQuery, db: Database) -> None:
        _, gid, pid = cb.data.split(":")
        await db.set_post(int(gid), int(pid))
        await cb.answer(f"Пост #{pid} привязан.")
        await _show_card(cb, db, int(gid))

    @r.callback_query(F.data.regexp(r"^post:\d+$"))
    async def cb_post_card(cb: CallbackQuery, db: Database) -> None:
        p = await db.get_post(int(cb.data.split(":")[1]))
        if p is None:
            await cb.answer("Пост не найден.", show_alert=True)
            return
        photo_mark = " 🖼" if p["photo_file_id"] else ""
        await cb.message.edit_text(
            f"📝 Пост #{p['id']}{photo_mark}\n\n{p['text']}", reply_markup=_back_kb("menu:posts")
        )
        await cb.answer()

    @r.callback_query(F.data == "new:giv")
    async def cb_new_giv(cb: CallbackQuery, state: FSMContext) -> None:
        await state.clear()
        await state.set_state(NewGiveaway.title)
        await cb.message.edit_text("Название розыгрыша?", reply_markup=cancel_kb())
        await cb.answer()

    @r.callback_query(F.data == "new:post")
    async def cb_new_post(cb: CallbackQuery, state: FSMContext) -> None:
        await state.clear()
        await state.set_state(NewPost.text)
        await cb.message.edit_text("Текст поста?", reply_markup=cancel_kb())
        await cb.answer()

    @r.callback_query(F.data == "new:post:resume")
    async def cb_new_post_resume(cb: CallbackQuery, state: FSMContext) -> None:
        await state.update_data(resume_giveaway=True)
        await state.set_state(NewPost.text)
        await cb.message.edit_text("Текст нового поста?", reply_markup=cancel_kb())
        await cb.answer()

    @r.callback_query(F.data.startswith("pickpost:"))
    async def cb_pick_post(cb: CallbackQuery, state: FSMContext, db: Database) -> None:
        await state.update_data(post_id=int(cb.data.split(":")[1]))
        await state.set_state(NewGiveaway.confirm)
        await _show_confirm(cb.message, state, db)
        await cb.answer()

    async def _show_confirm(target: Message, state: FSMContext, db: Database) -> None:
        d = await state.get_data()
        post = await db.get_post(d["post_id"])
        preview = post["text"][:100] if post else "—"
        balance = d.get("balance_prize_kopeks", 0)
        balance_line = f"Приз на баланс: {fmt_rubles(balance)}\n" if balance else ""
        text = (
            "📋 Проверь розыгрыш:\n"
            f"Название: {d['title']}\n"
            f"Приз: {d['prize']}\n"
            f"{balance_line}"
            f"Победителей: {d['winners_count']}\n"
            f"Старт: {fmt_local(parse_iso(d['start_at']), cfg.utc_offset_hours)}\n"
            f"Финиш: {fmt_local(parse_iso(d['end_at']), cfg.utc_offset_hours)}\n"
            f"Пост #{d['post_id']}: {preview}"
        )
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="✅ Создать", callback_data="giv:create")],
                [InlineKeyboardButton(text="❌ Отмена", callback_data="fsm:cancel")],
            ]
        )
        await target.answer(text, reply_markup=kb)

    @r.callback_query(F.data == "giv:create")
    async def cb_giv_create(cb: CallbackQuery, state: FSMContext, db: Database, sched: GiveawayScheduler) -> None:
        d = await state.get_data()
        start, end = parse_iso(d["start_at"]), parse_iso(d["end_at"])
        gid = await db.create_giveaway(
            d["title"],
            d["prize"],
            d["winners_count"],
            start,
            end,
            d["post_id"],
            balance_prize_kopeks=d.get("balance_prize_kopeks", 0),
        )
        sched.schedule_start({"id": gid, "start_at": start})
        await state.clear()
        await cb.message.edit_text(
            f"✅ Розыгрыш #{gid} создан и запланирован.", reply_markup=main_menu_kb()
        )
        await cb.answer()

    @r.message(NewGiveaway.title)
    async def step_title(m: Message, state: FSMContext) -> None:
        await state.update_data(title=m.text.strip())
        await state.set_state(NewGiveaway.prize)
        await m.answer("Приз?", reply_markup=cancel_kb())

    @r.message(NewGiveaway.prize)
    async def step_prize(m: Message, state: FSMContext) -> None:
        await state.update_data(prize=m.text.strip())
        await state.set_state(NewGiveaway.balance_prize)
        await m.answer(BALANCE_QUESTION, reply_markup=cancel_kb())

    async def _parse_balance(m: Message, state: FSMContext) -> int | None:
        try:
            rub = float(m.text.strip().replace(",", "."))
            if rub < 0:
                raise ValueError
        except ValueError:
            await m.answer("Нужно число ≥ 0, например 100 или 0.", reply_markup=cancel_kb())
            return None
        kopeks = round(rub * 100)
        if kopeks > 0 and not (cfg.bedolaga_url and cfg.bedolaga_api_key):
            await m.answer(
                "Bedolaga не настроен (BEDOLAGA_URL и BEDOLAGA_API_KEY в .env). "
                "Введи 0 или настрой интеграцию.",
                reply_markup=cancel_kb(),
            )
            return None
        return kopeks

    @r.message(NewGiveaway.balance_prize)
    async def step_balance_prize(m: Message, state: FSMContext) -> None:
        kopeks = await _parse_balance(m, state)
        if kopeks is None:
            return
        await state.update_data(balance_prize_kopeks=kopeks)
        await state.set_state(NewGiveaway.winners)
        await m.answer("Сколько победителей (число)?", reply_markup=cancel_kb())

    @r.message(NewGiveaway.winners)
    async def step_winners(m: Message, state: FSMContext) -> None:
        try:
            n = int(m.text.strip())
            if n < 1:
                raise ValueError
        except ValueError:
            await m.answer("Нужно целое число ≥ 1.", reply_markup=cancel_kb())
            return
        await state.update_data(winners_count=n)
        await state.set_state(NewGiveaway.start_at)
        await m.answer(
            "Время старта (ДД.ММ.ГГГГ ЧЧ:ММ или «сейчас»)?", reply_markup=cancel_kb()
        )

    @r.message(NewGiveaway.start_at)
    async def step_start(m: Message, state: FSMContext) -> None:
        text = m.text.strip()
        if text.casefold() in {"сейчас", "now"}:
            start = now_utc()
        else:
            try:
                start = parse_local(text, cfg.utc_offset_hours)
            except ValueError:
                await m.answer(
                    "Не понял формат. Пример: 25.12.2026 18:00 или «сейчас».",
                    reply_markup=cancel_kb(),
                )
                return
        await state.update_data(start_at=start.isoformat())
        await state.set_state(NewGiveaway.end_at)
        await m.answer("Время финиша (ДД.ММ.ГГГГ ЧЧ:ММ)?", reply_markup=cancel_kb())

    @r.message(NewGiveaway.end_at)
    async def step_end(m: Message, state: FSMContext, db: Database) -> None:
        try:
            end = parse_local(m.text.strip(), cfg.utc_offset_hours)
        except ValueError:
            await m.answer("Не понял формат. Пример: 26.12.2026 18:00.", reply_markup=cancel_kb())
            return
        d = await state.get_data()
        if end <= parse_iso(d["start_at"]):
            await m.answer("Финиш должен быть позже старта.", reply_markup=cancel_kb())
            return
        await state.update_data(end_at=end.isoformat())
        posts = await db.list_posts()
        if not posts:
            await state.update_data(resume_giveaway=True)
            await state.set_state(NewPost.text)
            await m.answer("Постов пока нет — создадим первый. Текст поста?", reply_markup=cancel_kb())
            return
        await state.set_state(NewGiveaway.post)
        rows = [
            [
                InlineKeyboardButton(
                    text=f"#{p['id']} {p['text'][:40]}", callback_data=f"pickpost:{p['id']}"
                )
            ]
            for p in posts
        ]
        rows.append([InlineKeyboardButton(text="➕ Новый пост", callback_data="new:post:resume")])
        rows.append([InlineKeyboardButton(text="❌ Отмена", callback_data="fsm:cancel")])
        await m.answer(
            "Какой пост привязать к розыгрышу?",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
        )

    @r.message(NewPost.text)
    async def step_post_text(m: Message, state: FSMContext) -> None:
        await state.update_data(post_text=m.text.strip())
        await state.set_state(NewPost.photo)
        await m.answer(
            "Пришли фото для поста или напиши «пропустить».", reply_markup=cancel_kb()
        )

    async def _save_post(m: Message, state: FSMContext, db: Database) -> None:
        d = await state.get_data()
        pid = await db.create_post(d["post_text"], d.get("photo_file_id"))
        if d.get("resume_giveaway"):
            await state.update_data(post_id=pid, resume_giveaway=False)
            await state.set_state(NewGiveaway.confirm)
            await _show_confirm(m, state, db)
        elif d.get("resume_series"):
            await state.update_data(post_id=pid, resume_series=False)
            await state.set_state(NewSeries.confirm)
            await _show_series_confirm(m, state, db)
        else:
            await state.clear()
            await m.answer(f"✅ Пост #{pid} создан.", reply_markup=main_menu_kb())

    @r.message(NewPost.photo, F.photo)
    async def step_post_photo(m: Message, state: FSMContext, db: Database) -> None:
        await state.update_data(photo_file_id=m.photo[-1].file_id)
        await _save_post(m, state, db)

    @r.message(NewPost.photo, F.text)
    async def step_post_skip(m: Message, state: FSMContext, db: Database) -> None:
        if m.text.strip().casefold() not in {"пропустить", "skip", "-"}:
            await m.answer("Пришли фото или напиши «пропустить».", reply_markup=cancel_kb())
            return
        await state.update_data(photo_file_id=None)
        await _save_post(m, state, db)

    @r.message(Command("newseries"))
    async def cmd_new_series(m: Message, state: FSMContext) -> None:
        await state.clear()
        await state.set_state(NewSeries.title)
        await m.answer("Название серии (повторяющегося розыгрыша)?", reply_markup=cancel_kb())

    async def _render_series_list(cb: CallbackQuery, db: Database) -> None:
        ss = await db.list_series()
        rows = [
            [
                InlineKeyboardButton(
                    text=(
                        f"#{s['id']} {s['title'][:25]} — {WEEKDAYS_SHORT[s['weekday']]} "
                        f"{s['start_time']} {'🟢' if s['enabled'] else '⏸'}"
                    ),
                    callback_data=f"series:{s['id']}",
                )
            ]
            for s in ss
        ]
        rows.append(
            [
                InlineKeyboardButton(text="➕ Новая", callback_data="new:series"),
                InlineKeyboardButton(text="⬅️ Меню", callback_data="menu:main"),
            ]
        )
        text = "🔁 Серии — повторяющиеся розыгрыши:" if ss else "Серий пока нет."
        await cb.message.edit_text(
            text, reply_markup=InlineKeyboardMarkup(inline_keyboard=rows)
        )
        await cb.answer()

    @r.callback_query(F.data == "menu:series")
    async def cb_series_list(cb: CallbackQuery, db: Database) -> None:
        await _render_series_list(cb, db)

    @r.callback_query(F.data == "new:series")
    async def cb_new_series(cb: CallbackQuery, state: FSMContext) -> None:
        await state.clear()
        await state.set_state(NewSeries.title)
        await cb.message.edit_text(
            "Название серии (повторяющегося розыгрыша)?", reply_markup=cancel_kb()
        )
        await cb.answer()

    async def _show_series_card(
        cb: CallbackQuery, db: Database, sched: GiveawayScheduler, sid: int
    ) -> None:
        s = await db.get_series(sid)
        if s is None:
            await cb.answer("Серия не найдена.", show_alert=True)
            return
        lines = [
            f"🔁 Серия #{s['id']}: {s['title']}",
            f"Приз: {s['prize']}",
            f"Победителей: {s['winners_count']}",
            f"Повтор: {WEEKDAYS_SHORT[s['weekday']]} в {s['start_time']} (еженедельно)",
            f"Длительность: {s['duration_hours']} ч",
            f"Пост: #{s['post_id']}",
            f"Статус: {'🟢 активна' if s['enabled'] else '⏸ пауза'}",
        ]
        if s["balance_prize_kopeks"] > 0:
            lines.insert(2, f"Приз на баланс: {fmt_rubles(s['balance_prize_kopeks'])}")
        nxt = sched.next_run_time(sid)
        if nxt is not None:
            lines.append(f"Ближайший запуск: {fmt_local(nxt, cfg.utc_offset_hours)}")
        rows = [
            [
                InlineKeyboardButton(
                    text="⏸ Пауза" if s["enabled"] else "▶️ Возобновить",
                    callback_data=f"series:toggle:{sid}",
                )
            ],
            [InlineKeyboardButton(text="🗑 Удалить", callback_data=f"series:delete:{sid}")],
            [InlineKeyboardButton(text="⬅️ К списку", callback_data="menu:series")],
        ]
        await cb.message.edit_text(
            "\n".join(lines), reply_markup=InlineKeyboardMarkup(inline_keyboard=rows)
        )
        await cb.answer()

    @r.callback_query(F.data.regexp(r"^series:\d+$"))
    async def cb_series_card(cb: CallbackQuery, db: Database, sched: GiveawayScheduler) -> None:
        await _show_series_card(cb, db, sched, int(cb.data.split(":")[1]))

    @r.callback_query(F.data.startswith("series:toggle:"))
    async def cb_series_toggle(cb: CallbackQuery, db: Database, sched: GiveawayScheduler) -> None:
        sid = int(cb.data.split(":")[2])
        s = await db.get_series(sid)
        if s is None:
            await cb.answer("Серия не найдена.", show_alert=True)
            return
        enabled = not s["enabled"]
        await db.set_series_enabled(sid, enabled)
        if enabled:
            sched.schedule_series(await db.get_series(sid))
        else:
            sched.cancel_series(sid)
        await cb.answer("Серия возобновлена." if enabled else "Серия на паузе.")
        await _show_series_card(cb, db, sched, sid)

    @r.callback_query(F.data.startswith("series:delete:"))
    async def cb_series_delete(cb: CallbackQuery, db: Database, sched: GiveawayScheduler) -> None:
        sid = int(cb.data.split(":")[2])
        sched.cancel_series(sid)
        await db.delete_series(sid)
        await cb.answer("Серия удалена. Созданные розыгрыши доживут свой цикл.")
        await _render_series_list(cb, db)

    @r.message(NewSeries.title)
    async def series_title(m: Message, state: FSMContext) -> None:
        await state.update_data(title=m.text.strip())
        await state.set_state(NewSeries.prize)
        await m.answer("Приз?", reply_markup=cancel_kb())

    @r.message(NewSeries.prize)
    async def series_prize(m: Message, state: FSMContext) -> None:
        await state.update_data(prize=m.text.strip())
        await state.set_state(NewSeries.balance_prize)
        await m.answer(BALANCE_QUESTION, reply_markup=cancel_kb())

    @r.message(NewSeries.balance_prize)
    async def series_balance_prize(m: Message, state: FSMContext) -> None:
        kopeks = await _parse_balance(m, state)
        if kopeks is None:
            return
        await state.update_data(balance_prize_kopeks=kopeks)
        await state.set_state(NewSeries.winners)
        await m.answer("Сколько победителей (число)?", reply_markup=cancel_kb())

    @r.message(NewSeries.winners)
    async def series_winners(m: Message, state: FSMContext) -> None:
        try:
            n = int(m.text.strip())
            if n < 1:
                raise ValueError
        except ValueError:
            await m.answer("Нужно целое число ≥ 1.", reply_markup=cancel_kb())
            return
        await state.update_data(winners_count=n)
        await state.set_state(NewSeries.weekday)
        rows = [
            [
                InlineKeyboardButton(text=name, callback_data=f"wd:{i}")
                for i, name in enumerate(WEEKDAYS_RU)
            ],
            [InlineKeyboardButton(text="❌ Отмена", callback_data="fsm:cancel")],
        ]
        await m.answer("День недели старта?", reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))

    @r.callback_query(NewSeries.weekday, F.data.startswith("wd:"))
    async def series_weekday(cb: CallbackQuery, state: FSMContext) -> None:
        await state.update_data(weekday=int(cb.data.split(":")[1]))
        await state.set_state(NewSeries.start_time)
        await cb.message.edit_text("Время старта (ЧЧ:ММ)?", reply_markup=cancel_kb())
        await cb.answer()

    @r.message(NewSeries.start_time)
    async def series_start_time(m: Message, state: FSMContext) -> None:
        text = m.text.strip()
        try:
            datetime.strptime(text, "%H:%M")
        except ValueError:
            await m.answer("Не понял формат. Пример: 18:00.", reply_markup=cancel_kb())
            return
        await state.update_data(start_time=text)
        await state.set_state(NewSeries.duration)
        await m.answer("Длительность розыгрыша в часах (1–168)?", reply_markup=cancel_kb())

    @r.message(NewSeries.duration)
    async def series_duration(m: Message, state: FSMContext, db: Database) -> None:
        try:
            hours = int(m.text.strip())
            if not 1 <= hours <= 168:
                raise ValueError
        except ValueError:
            await m.answer("Нужно целое число от 1 до 168 (неделя).", reply_markup=cancel_kb())
            return
        await state.update_data(duration_hours=hours)
        posts = await db.list_posts()
        if not posts:
            await state.update_data(resume_series=True)
            await state.set_state(NewPost.text)
            await m.answer(
                "Постов пока нет — создадим первый. Текст поста?", reply_markup=cancel_kb()
            )
            return
        await state.set_state(NewSeries.post)
        rows = [
            [
                InlineKeyboardButton(
                    text=f"#{p['id']} {p['text'][:40]}", callback_data=f"spick:{p['id']}"
                )
            ]
            for p in posts
        ]
        rows.append(
            [InlineKeyboardButton(text="➕ Новый пост", callback_data="new:post:series_resume")]
        )
        rows.append([InlineKeyboardButton(text="❌ Отмена", callback_data="fsm:cancel")])
        await m.answer(
            "Какой пост привязать к серии?",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
        )

    @r.callback_query(F.data == "new:post:series_resume")
    async def cb_new_post_series_resume(cb: CallbackQuery, state: FSMContext) -> None:
        await state.update_data(resume_series=True)
        await state.set_state(NewPost.text)
        await cb.message.edit_text("Текст нового поста?", reply_markup=cancel_kb())
        await cb.answer()

    @r.callback_query(F.data.startswith("spick:"))
    async def cb_spick(cb: CallbackQuery, state: FSMContext, db: Database) -> None:
        await state.update_data(post_id=int(cb.data.split(":")[1]))
        await state.set_state(NewSeries.confirm)
        await _show_series_confirm(cb.message, state, db)
        await cb.answer()

    async def _show_series_confirm(target: Message, state: FSMContext, db: Database) -> None:
        d = await state.get_data()
        post = await db.get_post(d["post_id"])
        preview = post["text"][:100] if post else "—"
        balance = d.get("balance_prize_kopeks", 0)
        balance_line = f"Приз на баланс: {fmt_rubles(balance)}\n" if balance else ""
        text = (
            "📋 Проверь серию:\n"
            f"Название: {d['title']}\n"
            f"Приз: {d['prize']}\n"
            f"{balance_line}"
            f"Победителей: {d['winners_count']}\n"
            f"Повтор: {WEEKDAYS_SHORT[d['weekday']]} в {d['start_time']} (еженедельно)\n"
            f"Длительность: {d['duration_hours']} ч\n"
            f"Пост #{d['post_id']}: {preview}"
        )
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text="✅ Создать", callback_data="series:create")],
                [InlineKeyboardButton(text="❌ Отмена", callback_data="fsm:cancel")],
            ]
        )
        await target.answer(text, reply_markup=kb)

    @r.callback_query(F.data == "series:create")
    async def cb_series_create(
        cb: CallbackQuery, state: FSMContext, db: Database, sched: GiveawayScheduler
    ) -> None:
        d = await state.get_data()
        sid = await db.create_series(
            d["title"],
            d["prize"],
            d["winners_count"],
            d["post_id"],
            d["weekday"],
            d["start_time"],
            d["duration_hours"],
            balance_prize_kopeks=d.get("balance_prize_kopeks", 0),
        )
        sched.schedule_series(await db.get_series(sid))
        await state.clear()
        await cb.message.edit_text(
            f"✅ Серия #{sid} создана. Розыгрыши будут создаваться автоматически.",
            reply_markup=main_menu_kb(),
        )
        await cb.answer()

    return r
