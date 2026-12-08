from aiogram import Bot, F, Router
from aiogram.types import CallbackQuery

from ..config import Config
from ..db import Database
from ..services import is_subscribed
from ..texts import get_text

router = Router(name="participate")


async def _answer(cb: CallbackQuery, db: Database, key: str, alert: bool = False, **kw) -> None:
    text = await get_text(db, key, **kw)
    if text:
        await cb.answer(text, show_alert=alert)
    else:
        await cb.answer()


@router.callback_query(F.data.startswith("join:"))
async def on_join(cb: CallbackQuery, bot: Bot, db: Database, cfg: Config) -> None:
    gid = int(cb.data.split(":")[1])
    g = await db.get_giveaway(gid)
    if not g or g["status"] != "active":
        await _answer(cb, db, "join_inactive", alert=True)
        return
    if not await is_subscribed(bot, cfg.channel_id, cb.from_user.id):
        await _answer(cb, db, "join_subscribe", alert=True)
        return
    new = await db.add_participant(
        gid, cb.from_user.id, cb.from_user.username, cb.from_user.full_name
    )
    n = await db.count_participants(gid)
    await _answer(cb, db, "join_ok" if new else "join_already", count=n)
