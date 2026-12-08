from datetime import datetime, timezone

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.date import DateTrigger

from . import services
from .config import Config
from .db import Database
from .timeutil import local_tz, now_utc


class GiveawayScheduler:
    def __init__(self, bot, db: Database, cfg: Config, bedolaga=None):
        self.bot = bot
        self.db = db
        self.cfg = cfg
        self.bedolaga = bedolaga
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
            kwargs={
                "bot": self.bot,
                "db": self.db,
                "cfg": self.cfg,
                "gid": g["id"],
                "bedolaga": self.bedolaga,
            },
            id=f"end_{g['id']}",
            replace_existing=True,
        )

    def cancel(self, gid: int) -> None:
        for prefix in ("start_", "end_"):
            job = self._sched.get_job(f"{prefix}{gid}")
            if job is not None:
                job.remove()

    def schedule_series(self, s: dict) -> None:
        hour, minute = map(int, s["start_time"].split(":"))
        self._sched.add_job(
            services.spawn_series_giveaway,
            CronTrigger(
                day_of_week=s["weekday"],
                hour=hour,
                minute=minute,
                timezone=local_tz(self.cfg.utc_offset_hours),
            ),
            kwargs={"db": self.db, "sched": self, "sid": s["id"]},
            id=f"series_{s['id']}",
            replace_existing=True,
        )

    def cancel_series(self, sid: int) -> None:
        job = self._sched.get_job(f"series_{sid}")
        if job is not None:
            job.remove()

    def next_run_time(self, sid: int) -> datetime | None:
        job = self._sched.get_job(f"series_{sid}")
        return job.next_run_time if job is not None else None

    async def restore(self) -> None:
        for g in await self.db.list_by_status("scheduled"):
            self.schedule_start(g)
        for g in await self.db.list_by_status("active"):
            self.schedule_end(g)
        for s in await self.db.list_series(enabled_only=True):
            self.schedule_series(s)
