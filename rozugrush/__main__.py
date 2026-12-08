import asyncio
import logging

from aiogram import Bot, Dispatcher

from .bedolaga import BedolagaClient
from .config import load_config
from .db import Database
from .handlers.admin import build_admin_router
from .handlers.participate import router as participate_router
from .scheduler import GiveawayScheduler


async def main() -> None:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    cfg = load_config()
    db = Database(cfg.db_path)
    await db.connect()
    bot = Bot(cfg.bot_token)
    bedolaga = (
        BedolagaClient(cfg.bedolaga_url, cfg.bedolaga_api_key)
        if cfg.bedolaga_url and cfg.bedolaga_api_key
        else None
    )
    sched = GiveawayScheduler(bot, db, cfg, bedolaga)
    dp = Dispatcher()
    dp["db"] = db
    dp["cfg"] = cfg
    dp["sched"] = sched
    dp["bedolaga"] = bedolaga
    dp.include_router(participate_router)
    dp.include_router(build_admin_router(cfg))
    sched.start()
    await sched.restore()
    logging.info("Бот запущен. Канал: %s, админов: %d", cfg.channel_id, len(cfg.admin_ids))
    try:
        await dp.start_polling(bot)
    finally:
        sched.shutdown()
        await db.close()
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
