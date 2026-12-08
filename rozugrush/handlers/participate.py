from aiogram import Bot, F, Router
from aiogram.types import CallbackQuery

from ..config import Config
from ..db import Database
from ..services import is_subscribed

router = Router(name="participate")


@router.callback_query(F.data.startswith("join:"))
async def on_join(cb: CallbackQuery, bot: Bot, db: Database, cfg: Config) -> None:
    gid = int(cb.data.split(":")[1])
    g = await db.get_giveaway(gid)
    if not g or g["status"] != "active":
        await cb.answer("Розыгрыш уже не активен.", show_alert=True)
        return
    if not await is_subscribed(bot, cfg.channel_id, cb.from_user.id):
        await cb.answer(
            "Чтобы участвовать, подпишитесь на канал и нажмите «Участвовать» ещё раз.",
            show_alert=True,
        )
        return
    new = await db.add_participant(
        gid, cb.from_user.id, cb.from_user.username, cb.from_user.full_name
    )
    n = await db.count_participants(gid)
    prefix = "✅ Вы участвуете! " if new else "Вы уже участвуете. "
    await cb.answer(f"{prefix}Участников: {n}")
