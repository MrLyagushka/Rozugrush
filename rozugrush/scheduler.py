from datetime import timezone

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.date import DateTrigger

from . import services
from .config import Config
from .db import Database
from .timeutil import now_utc


class GiveawayScheduler:
    def __init__(self, bot, db: Database, cfg: Config):
        self.bot = bot
        self.db = db
        self.cfg = cfg
        self._sched = AsyncIOScheduler(timezone=timezone.utc)

    def start(self) -> None:
        self._sched.start()

    def shutdown(self) -> None:
        self._sched.shutdown(wait=False)

    def schedule_start(self, g: dict) -> None:
        self._sched.add_job(
            services.publish_giveaway,
            DateTrigger(run_date=max(g["start_at"], now_utc())),
            kwargs={
                "bot": self.bot,
                "db": self.db,
                "sched": self,
                "cfg": self.cfg,
                "gid": g["id"],
            },
            id=f"start_{g['id']}",
            replace_existing=True,
        )

    def schedule_end(self, g: dict) -> None:
        self._sched.add_job(
            services.finish_giveaway,
            DateTrigger(run_date=max(g["end_at"], now_utc())),
            kwargs={"bot": self.bot, "db": self.db, "cfg": self.cfg, "gid": g["id"]},
            id=f"end_{g['id']}",
            replace_existing=True,
        )

    def cancel(self, gid: int) -> None:
        for prefix in ("start_", "end_"):
            job = self._sched.get_job(f"{prefix}{gid}")
            if job is not None:
                job.remove()

    async def restore(self) -> None:
        for g in await self.db.list_by_status("scheduled"):
            self.schedule_start(g)
        for g in await self.db.list_by_status("active"):
            self.schedule_end(g)
