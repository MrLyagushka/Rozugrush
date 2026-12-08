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
    repeat_giveaway,
    run_self_test,
)
from ..texts import (
    DEFAULT_TEXTS,
    KEY_GROUP,
    TEXT_GROUPS,
    TEXT_LABELS,
    btn,
    get_text,
    placeholders,
)
from ..timeutil import fmt_local, now_utc, parse_iso, parse_local

PAGE_SIZE = 8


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


class TextEdit(StatesGroup):
    value = State()


async def main_menu_kb(db: Database) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text=await btn(db, "btn_giveaways"), callback_data="menu:giv"),
                InlineKeyboardButton(text=await btn(db, "btn_posts"), callback_data="menu:posts"),
            ],
            [
                InlineKeyboardButton(text=await btn(db, "btn_new_giveaway"), callback_data="new:giv"),
                InlineKeyboardButton(text=await btn(db, "btn_new_post"), callback_data="new:post"),
            ],
            [InlineKeyboardButton(text=await btn(db, "btn_series"), callback_data="menu:series")],
        ]
    )


async def cancel_kb(db: Database) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=await btn(db, "btn_cancel"), callback_data="fsm:cancel")]
        ]
    )


async def back_kb(db: Database, target: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=await btn(db, "btn_back"), callback_data=target)]
        ]
    )


def groups_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=group, callback_data=f"txt:g:{group}:0")]
            for group in TEXT_GROUPS
        ]
    )


async def key_view(db: Database, key: str) -> tuple[str, InlineKeyboardMarkup]:
    row = await db.get_text_row(key)
    override = row["value"] if row else None
    disabled = bool(row and row["disabled"])
    current = override if override is not None else DEFAULT_TEXTS[key]
    ph = placeholders(key)
    lines = [f"✏️ {TEXT_LABELS[key]}", "", "Текущий текст:", current]
    if disabled:
        lines += ["", "🚫 Отключён — кусочек не отправляется."]
    if ph:
        lines += ["", "Подстановки: " + ", ".join("{" + p + "}" for p in ph)]
    if row is not None:
        lines += ["", "Стандарт: " + DEFAULT_TEXTS[key]]
    rows = [[InlineKeyboardButton(text="✏️ Изменить", callback_data=f"txt:e:{key}")]]
    rows.append(
        [
            InlineKeyboardButton(
                text="🔛 Включить" if disabled else "🚫 Отключить (/off)",
                callback_data=f"txt:{'on' if disabled else 'off'}:{key}",
            )
        ]
    )
    if row is not None:
        rows.append([InlineKeyboardButton(text="↩️ Сброс к стандарту", callback_data=f"txt:r:{key}")])
    rows.append([InlineKeyboardButton(text="⬅️ Назад", callback_data=f"txt:g:{KEY_GROUP[key]}:0")])
    return "\n".join(lines), InlineKeyboardMarkup(inline_keyboard=rows)


def build_admin_router(cfg: Config) -> Router:
    r = Router(name="admin")
    r.message.filter(F.chat.type == "private", IsAdmin(cfg.admin_ids))
    r.callback_query.filter(IsAdmin(cfg.admin_ids))

    async def _menu(target: Message, db: Database) -> None:
        await target.answer(await get_text(db, "menu_main"), reply_markup=await main_menu_kb(db))

    @r.message(Command("cancel"))
    async def cmd_cancel(m: Message, state: FSMContext, db: Database) -> None:
        await state.clear()
        await _menu(m, db)

    @r.message(CommandStart())
    @r.message(Command("help"))
    async def cmd_start(m: Message, state: FSMContext, db: Database) -> None:
        await state.clear()
        await m.answer(await get_text(db, "help"))
        await _menu(m, db)

    @r.message(Command("newgiveaway"))
    async def cmd_new_giv(m: Message, state: FSMContext, db: Database) -> None:
        await state.clear()
        await state.set_state(NewGiveaway.title)
        await m.answer(await get_text(db, "q_giv_title"), reply_markup=await cancel_kb(db))

    @r.message(Command("newpost"))
    async def cmd_new_post(m: Message, state: FSMContext, db: Database) -> None:
        await state.clear()
        await state.set_state(NewPost.text)
        await m.answer(await get_text(db, "q_post_text"), reply_markup=await cancel_kb(db))

    @r.message(Command("newseries"))
    async def cmd_new_series(m: Message, state: FSMContext, db: Database) -> None:
        await state.clear()
        await state.set_state(NewSeries.title)
        await m.answer(await get_text(db, "q_series_title"), reply_markup=await cancel_kb(db))

    @r.message(Command("test"))
    async def cmd_test(m: Message, bot: Bot, db: Database, bedolaga: BedolagaClient | None) -> None:
        parts = (m.text or "").split()
        kopeks = 100
        if len(parts) > 1:
            try:
                rub = float(parts[1].replace(",", "."))
                if rub < 0:
                    raise ValueError
            except ValueError:
                await m.answer(await get_text(db, "err_test_format"))
                return
            kopeks = round(rub * 100)
        lines = await run_self_test(bot, db, cfg, bedolaga, m.from_user.id, kopeks)
        await m.answer("\n".join(line for line in lines if line))

    @r.message(Command("admin"))
    async def cmd_admin(m: Message, state: FSMContext) -> None:
        await state.clear()
        await m.answer("✏️ Панель текстов бота. Выбери группу:", reply_markup=groups_kb())

    @r.callback_query(F.data == "txt:groups")
    async def cb_txt_groups(cb: CallbackQuery) -> None:
        await cb.message.edit_text("✏️ Панель текстов бота. Выбери группу:", reply_markup=groups_kb())
        await cb.answer()

    @r.callback_query(F.data == "txt:noop")
    async def cb_txt_noop(cb: CallbackQuery) -> None:
        await cb.answer()

    @r.callback_query(F.data.startswith("txt:g:"))
    async def cb_txt_group(cb: CallbackQuery, db: Database) -> None:
        parts = cb.data.split(":")
        group = parts[2]
        page = int(parts[3]) if len(parts) > 3 else 0
        keys = TEXT_GROUPS[group]
        states = {r["key"]: r["disabled"] for r in await db.list_texts()}
        pages = max(1, (len(keys) + PAGE_SIZE - 1) // PAGE_SIZE)
        page = min(max(page, 0), pages - 1)
        chunk = keys[page * PAGE_SIZE : (page + 1) * PAGE_SIZE]
        rows = [
            [
                InlineKeyboardButton(
                    text=TEXT_LABELS[k]
                    + (" 🚫" if states.get(k) else " ✏️" if k in states else ""),
                    callback_data=f"txt:k:{k}",
                )
            ]
            for k in chunk
        ]
        nav = []
        if page > 0:
            nav.append(InlineKeyboardButton(text="◀️", callback_data=f"txt:g:{group}:{page - 1}"))
        nav.append(InlineKeyboardButton(text=f"{page + 1}/{pages}", callback_data="txt:noop"))
        if page < pages - 1:
            nav.append(InlineKeyboardButton(text="▶️", callback_data=f"txt:g:{group}:{page + 1}"))
        rows.append(nav)
        rows.append([InlineKeyboardButton(text="⬅️ Группы", callback_data="txt:groups")])
        await cb.message.edit_text(
            f"✏️ {group} — выбери текст:", reply_markup=InlineKeyboardMarkup(inline_keyboard=rows)
        )
        await cb.answer()

    @r.callback_query(F.data.startswith("txt:k:"))
    async def cb_txt_key(cb: CallbackQuery, db: Database) -> None:
        text, kb = await key_view(db, cb.data.split(":", 2)[2])
        await cb.message.edit_text(text, reply_markup=kb)
        await cb.answer()

    @r.callback_query(F.data.startswith("txt:e:"))
    async def cb_txt_edit(cb: CallbackQuery, state: FSMContext, db: Database) -> None:
        key = cb.data.split(":", 2)[2]
        await state.set_state(TextEdit.value)
        await state.update_data(key=key)
        ph = placeholders(key)
        hint = ("Подстановки: " + ", ".join("{" + p + "}" for p in ph) + "\n") if ph else ""
        await cb.message.edit_text(
            f"Пришли новый текст для «{TEXT_LABELS[key]}».\n{hint}"
            "/off — отключить кусочек.\n/cancel — отмена.",
            reply_markup=await cancel_kb(db),
        )
        await cb.answer()

    @r.callback_query(F.data.startswith("txt:r:"))
    async def cb_txt_reset(cb: CallbackQuery, db: Database) -> None:
        key = cb.data.split(":", 2)[2]
        await db.reset_text(key)
        await cb.answer("Сброшено к стандарту.")
        text, kb = await key_view(db, key)
        await cb.message.edit_text(text, reply_markup=kb)

    @r.callback_query(F.data.startswith("txt:off:"))
    async def cb_txt_off(cb: CallbackQuery, db: Database) -> None:
        key = cb.data.split(":", 2)[2]
        await db.set_text_disabled(key, True, DEFAULT_TEXTS[key])
        await cb.answer("🚫 Кусочек отключён.")
        text, kb = await key_view(db, key)
        await cb.message.edit_text(text, reply_markup=kb)

    @r.callback_query(F.data.startswith("txt:on:"))
    async def cb_txt_on(cb: CallbackQuery, db: Database) -> None:
        key = cb.data.split(":", 2)[2]
        await db.set_text_disabled(key, False, DEFAULT_TEXTS[key])
        await cb.answer("🔛 Кусочек включён.")
        text, kb = await key_view(db, key)
        await cb.message.edit_text(text, reply_markup=kb)

    @r.message(TextEdit.value, Command("off"))
    async def cmd_off(m: Message, state: FSMContext, db: Database) -> None:
        d = await state.get_data()
        key = d.get("key")
        await state.clear()
        if not key:
            await _menu(m, db)
            return
        await db.set_text_disabled(key, True, DEFAULT_TEXTS[key])
        text, kb = await key_view(db, key)
        await m.answer("🚫 Кусочек отключён.\n\n" + text, reply_markup=kb)

    @r.message(TextEdit.value)
    async def step_text_value(m: Message, state: FSMContext, db: Database) -> None:
        d = await state.get_data()
        await db.set_text(d["key"], m.text)
        await state.clear()
        text, kb = await key_view(db, d["key"])
        await m.answer("✅ Текст сохранён.\n\n" + text, reply_markup=kb)

    @r.callback_query(F.data == "fsm:cancel")
    async def cb_fsm_cancel(cb: CallbackQuery, state: FSMContext, db: Database) -> None:
        await state.clear()
        await cb.message.edit_text(
            await get_text(db, "menu_main"), reply_markup=await main_menu_kb(db)
        )
        await cb.answer()

    @r.callback_query(F.data == "menu:main")
    async def cb_menu(cb: CallbackQuery, db: Database) -> None:
        await cb.message.edit_text(
            await get_text(db, "menu_main"), reply_markup=await main_menu_kb(db)
        )
        await cb.answer()

    @r.callback_query(F.data == "menu:giv")
    async def cb_giv_list(cb: CallbackQuery, db: Database) -> None:
        gs = await db.list_giveaways()
        rows = []
        for g in gs:
            status = await get_text(db, f"status_{g['status']}")
            rows.append(
                [
                    InlineKeyboardButton(
                        text=f"#{g['id']} {g['title'][:30]} — {status}",
                        callback_data=f"giv:{g['id']}",
                    )
                ]
            )
        rows.append(
            [
                InlineKeyboardButton(text=await btn(db, "btn_new_m"), callback_data="new:giv"),
                InlineKeyboardButton(text=await btn(db, "btn_menu"), callback_data="menu:main"),
            ]
        )
        text = await get_text(db, "giv_list_title" if gs else "giv_list_empty")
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
                InlineKeyboardButton(text=await btn(db, "btn_new_m"), callback_data="new:post"),
                InlineKeyboardButton(text=await btn(db, "btn_menu"), callback_data="menu:main"),
            ]
        )
        text = await get_text(db, "post_list_title" if posts else "post_list_empty")
        await cb.message.edit_text(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))
        await cb.answer()

    async def _show_card(target: CallbackQuery, db: Database, gid: int) -> None:
        g = await db.get_giveaway(gid)
        if g is None:
            await target.answer(await get_text(db, "alert_not_found_giv"), show_alert=True)
            return
        lines = [
            await get_text(db, "card_giv_header", id=g["id"], title=g["title"]),
            await get_text(db, "card_prize", prize=g["prize"]),
            await get_text(db, "card_winners", count=g["winners_count"]),
            await get_text(db, "card_start", time=fmt_local(g["start_at"], cfg.utc_offset_hours)),
            await get_text(db, "card_end", time=fmt_local(g["end_at"], cfg.utc_offset_hours)),
            await get_text(db, "card_status", status=await get_text(db, f"status_{g['status']}")),
            await get_text(db, "card_post", id=g["post_id"])
            if g["post_id"]
            else await get_text(db, "card_no_post"),
        ]
        if g.get("series_id"):
            lines.append(await get_text(db, "card_series", id=g["series_id"]))
        if g["balance_prize_kopeks"] > 0:
            lines.insert(
                2, await get_text(db, "card_balance_prize", amount=fmt_rubles(g["balance_prize_kopeks"]))
            )
        if g["status"] in ("active", "finished"):
            lines.append(await get_text(db, "card_participants", count=await db.count_participants(gid)))
        rows = []
        if g["status"] in ("scheduled", "active"):
            rows.append(
                [
                    InlineKeyboardButton(
                        text=await btn(db, "btn_cancel_giv"), callback_data=f"giv:cancel:{gid}"
                    )
                ]
            )
        if g["status"] == "scheduled":
            rows.append(
                [
                    InlineKeyboardButton(
                        text=await btn(db, "btn_link_post"), callback_data=f"giv:link:{gid}"
                    )
                ]
            )
        if g["status"] == "finished" and g["balance_prize_kopeks"] > 0:
            wins = await db.wins_with_status(gid)
            for w in wins:
                contact = (
                    f"@{w['username']}" if w["username"] else (w["full_name"] or f"id {w['user_id']}")
                )
                status = await get_text(db, f"prize_status_{w['prize_status'] or 'pending'}")
                lines.append(await get_text(db, "card_prize_line", contact=contact, status=status))
            if any(w["prize_status"] != "issued" for w in wins):
                rows.append(
                    [
                        InlineKeyboardButton(
                            text=await btn(db, "btn_retry_prizes"),
                            callback_data=f"giv:prizes:{gid}",
                        )
                    ]
                )
        rows.append(
            [InlineKeyboardButton(text=await btn(db, "btn_repeat"), callback_data=f"giv:repeat:{gid}")]
        )
        rows.append(
            [InlineKeyboardButton(text=await btn(db, "btn_to_list"), callback_data="menu:giv")]
        )
        await target.message.edit_text(
            "\n".join(line for line in lines if line),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
        )
        await target.answer()

    @r.callback_query(F.data.regexp(r"^giv:\d+$"))
    async def cb_giv_card(cb: CallbackQuery, db: Database) -> None:
        await _show_card(cb, db, int(cb.data.split(":")[1]))

    @r.callback_query(F.data.startswith("giv:cancel:"))
    async def cb_giv_cancel(cb: CallbackQuery, bot: Bot, db: Database, sched: GiveawayScheduler) -> None:
        gid = int(cb.data.split(":")[2])
        await cancel_giveaway(bot, db, sched, cfg, gid)
        await cb.answer(await get_text(db, "giv_cancelled"))
        await _show_card(cb, db, gid)

    @r.callback_query(F.data.startswith("giv:repeat:"))
    async def cb_giv_repeat(cb: CallbackQuery, db: Database, sched: GiveawayScheduler) -> None:
        gid = int(cb.data.split(":")[2])
        new_id = await repeat_giveaway(db, sched, gid)
        if new_id is None:
            await cb.answer(await get_text(db, "alert_not_found_giv"), show_alert=True)
            return
        await cb.answer(await get_text(db, "repeat_created"))
        await _show_card(cb, db, new_id)

    @r.callback_query(F.data.startswith("giv:prizes:"))
    async def cb_giv_prizes(
        cb: CallbackQuery, bot: Bot, db: Database, bedolaga: BedolagaClient | None
    ) -> None:
        gid = int(cb.data.split(":")[2])
        g = await db.get_giveaway(gid)
        if bedolaga is None:
            await cb.answer(await get_text(db, "alert_bedolaga_unset"), show_alert=True)
            return
        if not g or g["balance_prize_kopeks"] <= 0:
            await cb.answer(await get_text(db, "alert_no_balance_prize"), show_alert=True)
            return
        unissued = await issue_balance_prizes(bot, db, cfg, bedolaga, gid)
        if unissued:
            await notify_admin_unissued(bot, db, cfg, g, unissued)
            await cb.answer(
                await get_text(db, "prizes_retry_fail", count=len(unissued)), show_alert=True
            )
        else:
            await cb.answer(await get_text(db, "prizes_all_issued"))
        await _show_card(cb, db, gid)

    @r.callback_query(F.data.startswith("giv:link:"))
    async def cb_giv_link(cb: CallbackQuery, db: Database) -> None:
        gid = int(cb.data.split(":")[2])
        posts = await db.list_posts()
        if not posts:
            await cb.answer(await get_text(db, "alert_no_posts"), show_alert=True)
            return
        rows = [
            [
                InlineKeyboardButton(
                    text=f"#{p['id']} {p['text'][:40]}", callback_data=f"link:{gid}:{p['id']}"
                )
            ]
            for p in posts
        ]
        rows.append([InlineKeyboardButton(text=await btn(db, "btn_back"), callback_data=f"giv:{gid}")])
        await cb.message.edit_text(
            await get_text(db, "q_link_post"), reply_markup=InlineKeyboardMarkup(inline_keyboard=rows)
        )
        await cb.answer()

    @r.callback_query(F.data.startswith("link:"))
    async def cb_link(cb: CallbackQuery, db: Database) -> None:
        _, gid, pid = cb.data.split(":")
        await db.set_post(int(gid), int(pid))
        await cb.answer(await get_text(db, "post_linked", id=pid))
        await _show_card(cb, db, int(gid))

    @r.callback_query(F.data.regexp(r"^post:\d+$"))
    async def cb_post_card(cb: CallbackQuery, db: Database) -> None:
        p = await db.get_post(int(cb.data.split(":")[1]))
        if p is None:
            await cb.answer(await get_text(db, "alert_not_found_post"), show_alert=True)
            return
        photo = await get_text(db, "photo_mark") if p["photo_file_id"] else ""
        header = await get_text(db, "card_post_header", id=p["id"], photo=photo)
        await cb.message.edit_text(
            f"{header}\n\n{p['text']}", reply_markup=await back_kb(db, "menu:posts")
        )
        await cb.answer()

    @r.callback_query(F.data == "new:giv")
    async def cb_new_giv(cb: CallbackQuery, state: FSMContext, db: Database) -> None:
        await state.clear()
        await state.set_state(NewGiveaway.title)
        await cb.message.edit_text(await get_text(db, "q_giv_title"), reply_markup=await cancel_kb(db))
        await cb.answer()

    @r.callback_query(F.data == "new:post")
    async def cb_new_post(cb: CallbackQuery, state: FSMContext, db: Database) -> None:
        await state.clear()
        await state.set_state(NewPost.text)
        await cb.message.edit_text(await get_text(db, "q_post_text"), reply_markup=await cancel_kb(db))
        await cb.answer()

    @r.callback_query(F.data == "new:post:resume")
    async def cb_new_post_resume(cb: CallbackQuery, state: FSMContext, db: Database) -> None:
        await state.update_data(resume_giveaway=True)
        await state.set_state(NewPost.text)
        await cb.message.edit_text(await get_text(db, "q_new_post_text"), reply_markup=await cancel_kb(db))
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
        lines = [
            await get_text(db, "confirm_giv_header"),
            await get_text(db, "confirm_title", title=d["title"]),
            await get_text(db, "confirm_prize", prize=d["prize"]),
        ]
        if balance:
            lines.append(await get_text(db, "confirm_balance", amount=fmt_rubles(balance)))
        lines += [
            await get_text(db, "confirm_winners", count=d["winners_count"]),
            await get_text(db, "confirm_start", time=fmt_local(parse_iso(d["start_at"]), cfg.utc_offset_hours)),
            await get_text(db, "confirm_end", time=fmt_local(parse_iso(d["end_at"]), cfg.utc_offset_hours)),
            await get_text(db, "confirm_post", id=d["post_id"], preview=preview),
        ]
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text=await btn(db, "btn_create"), callback_data="giv:create")],
                [InlineKeyboardButton(text=await btn(db, "btn_cancel"), callback_data="fsm:cancel")],
            ]
        )
        await target.answer("\n".join(line for line in lines if line), reply_markup=kb)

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
            await get_text(db, "giv_created", id=gid), reply_markup=await main_menu_kb(db)
        )
        await cb.answer()

    @r.message(NewGiveaway.title)
    async def step_title(m: Message, state: FSMContext, db: Database) -> None:
        await state.update_data(title=m.text.strip())
        await state.set_state(NewGiveaway.prize)
        await m.answer(await get_text(db, "q_prize"), reply_markup=await cancel_kb(db))

    @r.message(NewGiveaway.prize)
    async def step_prize(m: Message, state: FSMContext, db: Database) -> None:
        await state.update_data(prize=m.text.strip())
        await state.set_state(NewGiveaway.balance_prize)
        await m.answer(await get_text(db, "q_balance"), reply_markup=await cancel_kb(db))

    async def _parse_balance(m: Message, db: Database) -> int | None:
        try:
            rub = float(m.text.strip().replace(",", "."))
            if rub < 0:
                raise ValueError
        except ValueError:
            await m.answer(await get_text(db, "err_balance"), reply_markup=await cancel_kb(db))
            return None
        kopeks = round(rub * 100)
        if kopeks > 0 and not (cfg.bedolaga_url and cfg.bedolaga_api_key):
            await m.answer(await get_text(db, "err_bedolaga_unset"), reply_markup=await cancel_kb(db))
            return None
        return kopeks

    @r.message(NewGiveaway.balance_prize)
    async def step_balance_prize(m: Message, state: FSMContext, db: Database) -> None:
        kopeks = await _parse_balance(m, db)
        if kopeks is None:
            return
        await state.update_data(balance_prize_kopeks=kopeks)
        await state.set_state(NewGiveaway.winners)
        await m.answer(await get_text(db, "q_winners"), reply_markup=await cancel_kb(db))

    @r.message(NewGiveaway.winners)
    async def step_winners(m: Message, state: FSMContext, db: Database) -> None:
        try:
            n = int(m.text.strip())
            if n < 1:
                raise ValueError
        except ValueError:
            await m.answer(await get_text(db, "err_number"), reply_markup=await cancel_kb(db))
            return
        await state.update_data(winners_count=n)
        await state.set_state(NewGiveaway.start_at)
        await m.answer(await get_text(db, "q_start"), reply_markup=await cancel_kb(db))

    @r.message(NewGiveaway.start_at)
    async def step_start(m: Message, state: FSMContext, db: Database) -> None:
        text = m.text.strip()
        if text.casefold() in {"сейчас", "now"}:
            start = now_utc()
        else:
            try:
                start = parse_local(text, cfg.utc_offset_hours)
            except ValueError:
                await m.answer(await get_text(db, "err_start_format"), reply_markup=await cancel_kb(db))
                return
        await state.update_data(start_at=start.isoformat())
        await state.set_state(NewGiveaway.end_at)
        await m.answer(await get_text(db, "q_end"), reply_markup=await cancel_kb(db))

    @r.message(NewGiveaway.end_at)
    async def step_end(m: Message, state: FSMContext, db: Database) -> None:
        try:
            end = parse_local(m.text.strip(), cfg.utc_offset_hours)
        except ValueError:
            await m.answer(await get_text(db, "err_end_format"), reply_markup=await cancel_kb(db))
            return
        d = await state.get_data()
        if end <= parse_iso(d["start_at"]):
            await m.answer(await get_text(db, "err_end_before_start"), reply_markup=await cancel_kb(db))
            return
        await state.update_data(end_at=end.isoformat())
        posts = await db.list_posts()
        if not posts:
            await state.update_data(resume_giveaway=True)
            await state.set_state(NewPost.text)
            await m.answer(await get_text(db, "q_no_posts_create"), reply_markup=await cancel_kb(db))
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
        rows.append(
            [InlineKeyboardButton(text=await btn(db, "btn_new_post"), callback_data="new:post:resume")]
        )
        rows.append([InlineKeyboardButton(text=await btn(db, "btn_cancel"), callback_data="fsm:cancel")])
        await m.answer(
            await get_text(db, "q_post_pick"), reply_markup=InlineKeyboardMarkup(inline_keyboard=rows)
        )

    @r.message(NewPost.text)
    async def step_post_text(m: Message, state: FSMContext, db: Database) -> None:
        await state.update_data(post_text=m.text.strip())
        await state.set_state(NewPost.photo)
        await m.answer(await get_text(db, "q_post_photo"), reply_markup=await cancel_kb(db))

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
            await m.answer(await get_text(db, "post_created", id=pid), reply_markup=await main_menu_kb(db))

    @r.message(NewPost.photo, F.photo)
    async def step_post_photo(m: Message, state: FSMContext, db: Database) -> None:
        await state.update_data(photo_file_id=m.photo[-1].file_id)
        await _save_post(m, state, db)

    @r.message(NewPost.photo, F.text)
    async def step_post_skip(m: Message, state: FSMContext, db: Database) -> None:
        if m.text.strip().casefold() not in {"пропустить", "skip", "-"}:
            await m.answer(await get_text(db, "err_photo"), reply_markup=await cancel_kb(db))
            return
        await state.update_data(photo_file_id=None)
        await _save_post(m, state, db)

    async def _render_series_list(cb: CallbackQuery, db: Database) -> None:
        ss = await db.list_series()
        rows = []
        for s in ss:
            wd = await get_text(db, f"weekday_short_{s['weekday']}")
            mark = "🟢" if s["enabled"] else "⏸"
            rows.append(
                [
                    InlineKeyboardButton(
                        text=f"#{s['id']} {s['title'][:25]} — {wd} {s['start_time']} {mark}",
                        callback_data=f"series:{s['id']}",
                    )
                ]
            )
        rows.append(
            [
                InlineKeyboardButton(text=await btn(db, "btn_new_f"), callback_data="new:series"),
                InlineKeyboardButton(text=await btn(db, "btn_menu"), callback_data="menu:main"),
            ]
        )
        text = await get_text(db, "series_list_title" if ss else "series_list_empty")
        await cb.message.edit_text(text, reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))
        await cb.answer()

    @r.callback_query(F.data == "menu:series")
    async def cb_series_list(cb: CallbackQuery, db: Database) -> None:
        await _render_series_list(cb, db)

    @r.callback_query(F.data == "new:series")
    async def cb_new_series(cb: CallbackQuery, state: FSMContext, db: Database) -> None:
        await state.clear()
        await state.set_state(NewSeries.title)
        await cb.message.edit_text(await get_text(db, "q_series_title"), reply_markup=await cancel_kb(db))
        await cb.answer()

    async def _show_series_card(
        cb: CallbackQuery, db: Database, sched: GiveawayScheduler, sid: int
    ) -> None:
        s = await db.get_series(sid)
        if s is None:
            await cb.answer(await get_text(db, "alert_not_found_series"), show_alert=True)
            return
        wd = await get_text(db, f"weekday_short_{s['weekday']}")
        status = await get_text(db, "series_active" if s["enabled"] else "series_paused")
        lines = [
            await get_text(db, "card_series_header", id=s["id"], title=s["title"]),
            await get_text(db, "card_prize", prize=s["prize"]),
            await get_text(db, "card_winners", count=s["winners_count"]),
            await get_text(db, "card_repeat", weekday=wd, time=s["start_time"]),
            await get_text(db, "card_duration", hours=s["duration_hours"]),
            await get_text(db, "card_post", id=s["post_id"]),
            await get_text(db, "card_series_status", status=status),
        ]
        if s["balance_prize_kopeks"] > 0:
            lines.insert(
                2, await get_text(db, "card_balance_prize", amount=fmt_rubles(s["balance_prize_kopeks"]))
            )
        nxt = sched.next_run_time(sid)
        if nxt is not None:
            lines.append(
                await get_text(db, "card_next_run", time=fmt_local(nxt, cfg.utc_offset_hours))
            )
        rows = [
            [
                InlineKeyboardButton(
                    text=await btn(db, "btn_pause" if s["enabled"] else "btn_resume"),
                    callback_data=f"series:toggle:{sid}",
                )
            ],
            [
                InlineKeyboardButton(
                    text=await btn(db, "btn_delete"), callback_data=f"series:delete:{sid}"
                )
            ],
            [InlineKeyboardButton(text=await btn(db, "btn_to_list"), callback_data="menu:series")],
        ]
        await cb.message.edit_text(
            "\n".join(line for line in lines if line),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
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
            await cb.answer(await get_text(db, "alert_not_found_series"), show_alert=True)
            return
        enabled = not s["enabled"]
        await db.set_series_enabled(sid, enabled)
        if enabled:
            sched.schedule_series(await db.get_series(sid))
        else:
            sched.cancel_series(sid)
        await cb.answer(await get_text(db, "series_resumed" if enabled else "series_paused_msg"))
        await _show_series_card(cb, db, sched, sid)

    @r.callback_query(F.data.startswith("series:delete:"))
    async def cb_series_delete(cb: CallbackQuery, db: Database, sched: GiveawayScheduler) -> None:
        sid = int(cb.data.split(":")[2])
        sched.cancel_series(sid)
        await db.delete_series(sid)
        await cb.answer(await get_text(db, "series_deleted"))
        await _render_series_list(cb, db)

    @r.message(NewSeries.title)
    async def series_title(m: Message, state: FSMContext, db: Database) -> None:
        await state.update_data(title=m.text.strip())
        await state.set_state(NewSeries.prize)
        await m.answer(await get_text(db, "q_prize"), reply_markup=await cancel_kb(db))

    @r.message(NewSeries.prize)
    async def series_prize(m: Message, state: FSMContext, db: Database) -> None:
        await state.update_data(prize=m.text.strip())
        await state.set_state(NewSeries.balance_prize)
        await m.answer(await get_text(db, "q_balance"), reply_markup=await cancel_kb(db))

    @r.message(NewSeries.balance_prize)
    async def series_balance_prize(m: Message, state: FSMContext, db: Database) -> None:
        kopeks = await _parse_balance(m, db)
        if kopeks is None:
            return
        await state.update_data(balance_prize_kopeks=kopeks)
        await state.set_state(NewSeries.winners)
        await m.answer(await get_text(db, "q_winners"), reply_markup=await cancel_kb(db))

    @r.message(NewSeries.winners)
    async def series_winners(m: Message, state: FSMContext, db: Database) -> None:
        try:
            n = int(m.text.strip())
            if n < 1:
                raise ValueError
        except ValueError:
            await m.answer(await get_text(db, "err_number"), reply_markup=await cancel_kb(db))
            return
        await state.update_data(winners_count=n)
        await state.set_state(NewSeries.weekday)
        buttons = []
        for i in range(7):
            buttons.append(
                InlineKeyboardButton(text=await btn(db, f"weekday_{i}"), callback_data=f"wd:{i}")
            )
        rows = [
            buttons,
            [InlineKeyboardButton(text=await btn(db, "btn_cancel"), callback_data="fsm:cancel")],
        ]
        await m.answer(await get_text(db, "q_weekday"), reply_markup=InlineKeyboardMarkup(inline_keyboard=rows))

    @r.callback_query(NewSeries.weekday, F.data.startswith("wd:"))
    async def series_weekday(cb: CallbackQuery, state: FSMContext, db: Database) -> None:
        await state.update_data(weekday=int(cb.data.split(":")[1]))
        await state.set_state(NewSeries.start_time)
        await cb.message.edit_text(await get_text(db, "q_series_time"), reply_markup=await cancel_kb(db))
        await cb.answer()

    @r.message(NewSeries.start_time)
    async def series_start_time(m: Message, state: FSMContext, db: Database) -> None:
        text = m.text.strip()
        try:
            datetime.strptime(text, "%H:%M")
        except ValueError:
            await m.answer(await get_text(db, "err_time_format"), reply_markup=await cancel_kb(db))
            return
        await state.update_data(start_time=text)
        await state.set_state(NewSeries.duration)
        await m.answer(await get_text(db, "q_duration"), reply_markup=await cancel_kb(db))

    @r.message(NewSeries.duration)
    async def series_duration(m: Message, state: FSMContext, db: Database) -> None:
        try:
            hours = int(m.text.strip())
            if not 1 <= hours <= 168:
                raise ValueError
        except ValueError:
            await m.answer(await get_text(db, "err_duration"), reply_markup=await cancel_kb(db))
            return
        await state.update_data(duration_hours=hours)
        posts = await db.list_posts()
        if not posts:
            await state.update_data(resume_series=True)
            await state.set_state(NewPost.text)
            await m.answer(await get_text(db, "q_no_posts_create"), reply_markup=await cancel_kb(db))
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
            [InlineKeyboardButton(text=await btn(db, "btn_new_post"), callback_data="new:post:series_resume")]
        )
        rows.append([InlineKeyboardButton(text=await btn(db, "btn_cancel"), callback_data="fsm:cancel")])
        await m.answer(
            await get_text(db, "q_series_post_pick"),
            reply_markup=InlineKeyboardMarkup(inline_keyboard=rows),
        )

    @r.callback_query(F.data == "new:post:series_resume")
    async def cb_new_post_series_resume(cb: CallbackQuery, state: FSMContext, db: Database) -> None:
        await state.update_data(resume_series=True)
        await state.set_state(NewPost.text)
        await cb.message.edit_text(await get_text(db, "q_new_post_text"), reply_markup=await cancel_kb(db))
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
        wd = await get_text(db, f"weekday_short_{d['weekday']}")
        lines = [
            await get_text(db, "confirm_series_header"),
            await get_text(db, "confirm_title", title=d["title"]),
            await get_text(db, "confirm_prize", prize=d["prize"]),
        ]
        if balance:
            lines.append(await get_text(db, "confirm_balance", amount=fmt_rubles(balance)))
        lines += [
            await get_text(db, "confirm_winners", count=d["winners_count"]),
            await get_text(db, "confirm_repeat", weekday=wd, time=d["start_time"]),
            await get_text(db, "confirm_duration", hours=d["duration_hours"]),
            await get_text(db, "confirm_post", id=d["post_id"], preview=preview),
        ]
        kb = InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text=await btn(db, "btn_create"), callback_data="series:create")],
                [InlineKeyboardButton(text=await btn(db, "btn_cancel"), callback_data="fsm:cancel")],
            ]
        )
        await target.answer("\n".join(line for line in lines if line), reply_markup=kb)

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
            await get_text(db, "series_created", id=sid), reply_markup=await main_menu_kb(db)
        )
        await cb.answer()

    return r
