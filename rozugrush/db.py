from datetime import datetime

import aiosqlite

from .timeutil import now_utc, parse_iso

SCHEMA = """
CREATE TABLE IF NOT EXISTS posts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    text TEXT NOT NULL,
    photo_file_id TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS giveaways (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    prize TEXT NOT NULL,
    winners_count INTEGER NOT NULL,
    start_at TEXT NOT NULL,
    end_at TEXT NOT NULL,
    post_id INTEGER REFERENCES posts(id),
    status TEXT NOT NULL DEFAULT 'scheduled',
    channel_message_id INTEGER,
    created_at TEXT NOT NULL,
    finished_at TEXT,
    series_id INTEGER REFERENCES series(id),
    balance_prize_kopeks INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS wins (
    giveaway_id INTEGER NOT NULL REFERENCES giveaways(id),
    user_id INTEGER NOT NULL,
    created_at TEXT NOT NULL,
    prize_status TEXT,
    PRIMARY KEY (giveaway_id, user_id)
);
CREATE TABLE IF NOT EXISTS participants (
    giveaway_id INTEGER NOT NULL REFERENCES giveaways(id),
    user_id INTEGER NOT NULL,
    username TEXT,
    full_name TEXT,
    joined_at TEXT NOT NULL,
    PRIMARY KEY (giveaway_id, user_id)
);
CREATE TABLE IF NOT EXISTS series (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    prize TEXT NOT NULL,
    winners_count INTEGER NOT NULL,
    post_id INTEGER REFERENCES posts(id),
    weekday INTEGER NOT NULL,
    start_time TEXT NOT NULL,
    duration_hours INTEGER NOT NULL,
    enabled INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL,
    balance_prize_kopeks INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS texts (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL,
    disabled INTEGER NOT NULL DEFAULT 0
);
"""


def _giv(row: aiosqlite.Row) -> dict:
    g = dict(row)
    g["start_at"] = parse_iso(g["start_at"])
    g["end_at"] = parse_iso(g["end_at"])
    return g


class Database:
    def __init__(self, path: str):
        self.path = path
        self._conn: aiosqlite.Connection | None = None

    async def connect(self) -> None:
        self._conn = await aiosqlite.connect(self.path)
        self._conn.row_factory = aiosqlite.Row
        await self._conn.executescript(SCHEMA)
        async with self._conn.execute("PRAGMA table_info(giveaways)") as cur:
            cols = {r["name"] for r in await cur.fetchall()}
        if "finished_at" not in cols:
            await self._conn.execute("ALTER TABLE giveaways ADD COLUMN finished_at TEXT")
        if "series_id" not in cols:
            await self._conn.execute(
                "ALTER TABLE giveaways ADD COLUMN series_id INTEGER REFERENCES series(id)"
            )
        if "balance_prize_kopeks" not in cols:
            await self._conn.execute(
                "ALTER TABLE giveaways ADD COLUMN balance_prize_kopeks INTEGER NOT NULL DEFAULT 0"
            )
        async with self._conn.execute("PRAGMA table_info(series)") as cur:
            series_cols = {r["name"] for r in await cur.fetchall()}
        if "balance_prize_kopeks" not in series_cols:
            await self._conn.execute(
                "ALTER TABLE series ADD COLUMN balance_prize_kopeks INTEGER NOT NULL DEFAULT 0"
            )
        async with self._conn.execute("PRAGMA table_info(wins)") as cur:
            win_cols = {r["name"] for r in await cur.fetchall()}
        if "prize_status" not in win_cols:
            await self._conn.execute("ALTER TABLE wins ADD COLUMN prize_status TEXT")
        async with self._conn.execute("PRAGMA table_info(texts)") as cur:
            text_cols = {r["name"] for r in await cur.fetchall()}
        if "disabled" not in text_cols:
            await self._conn.execute(
                "ALTER TABLE texts ADD COLUMN disabled INTEGER NOT NULL DEFAULT 0"
            )
        # локальный импорт: texts.py импортирует db на уровне модуля
        from .texts import REMOVED_TEXT_KEYS

        await self._conn.executemany(
            "DELETE FROM texts WHERE key = ?", [(k,) for k in REMOVED_TEXT_KEYS]
        )
        await self._conn.commit()

    async def close(self) -> None:
        if self._conn is not None:
            await self._conn.close()

    async def create_post(self, text: str, photo_file_id: str | None) -> int:
        cur = await self._conn.execute(
            "INSERT INTO posts (text, photo_file_id, created_at) VALUES (?, ?, ?)",
            (text, photo_file_id, now_utc().isoformat()),
        )
        await self._conn.commit()
        return cur.lastrowid

    async def get_post(self, post_id: int) -> dict | None:
        async with self._conn.execute(
            "SELECT * FROM posts WHERE id = ?", (post_id,)
        ) as cur:
            row = await cur.fetchone()
        return dict(row) if row else None

    async def list_posts(self) -> list[dict]:
        async with self._conn.execute("SELECT * FROM posts ORDER BY id DESC") as cur:
            return [dict(r) for r in await cur.fetchall()]

    async def create_giveaway(
        self,
        title: str,
        prize: str,
        winners_count: int,
        start_at: datetime,
        end_at: datetime,
        post_id: int,
        series_id: int | None = None,
        balance_prize_kopeks: int = 0,
    ) -> int:
        cur = await self._conn.execute(
            "INSERT INTO giveaways (title, prize, winners_count, start_at, end_at,"
            " post_id, status, created_at, series_id, balance_prize_kopeks)"
            " VALUES (?, ?, ?, ?, ?, ?, 'scheduled', ?, ?, ?)",
            (
                title,
                prize,
                winners_count,
                start_at.isoformat(),
                end_at.isoformat(),
                post_id,
                now_utc().isoformat(),
                series_id,
                balance_prize_kopeks,
            ),
        )
        await self._conn.commit()
        return cur.lastrowid

    async def get_giveaway(self, giveaway_id: int) -> dict | None:
        async with self._conn.execute(
            "SELECT * FROM giveaways WHERE id = ?", (giveaway_id,)
        ) as cur:
            row = await cur.fetchone()
        return _giv(row) if row else None

    async def list_giveaways(self) -> list[dict]:
        async with self._conn.execute(
            "SELECT * FROM giveaways ORDER BY id DESC"
        ) as cur:
            return [_giv(r) for r in await cur.fetchall()]

    async def list_by_status(self, status: str) -> list[dict]:
        async with self._conn.execute(
            "SELECT * FROM giveaways WHERE status = ? ORDER BY id", (status,)
        ) as cur:
            return [_giv(r) for r in await cur.fetchall()]

    async def set_status(self, giveaway_id: int, status: str) -> None:
        if status == "finished":
            await self._conn.execute(
                "UPDATE giveaways SET status = ?, finished_at = ? WHERE id = ?",
                (status, now_utc().isoformat(), giveaway_id),
            )
        else:
            await self._conn.execute(
                "UPDATE giveaways SET status = ? WHERE id = ?", (status, giveaway_id)
            )
        await self._conn.commit()

    async def record_winners(
        self, giveaway_id: int, user_ids: list[int], initial_status: str | None = None
    ) -> None:
        await self._conn.executemany(
            "INSERT OR IGNORE INTO wins (giveaway_id, user_id, created_at, prize_status)"
            " VALUES (?, ?, ?, ?)",
            [(giveaway_id, uid, now_utc().isoformat(), initial_status) for uid in user_ids],
        )
        await self._conn.commit()

    async def set_win_prize_status(self, giveaway_id: int, user_id: int, status: str) -> None:
        await self._conn.execute(
            "UPDATE wins SET prize_status = ? WHERE giveaway_id = ? AND user_id = ?",
            (status, giveaway_id, user_id),
        )
        await self._conn.commit()

    async def wins_with_status(self, giveaway_id: int) -> list[dict]:
        async with self._conn.execute(
            "SELECT w.user_id, w.prize_status, p.username, p.full_name"
            " FROM wins w LEFT JOIN participants p"
            " ON p.giveaway_id = w.giveaway_id AND p.user_id = w.user_id"
            " WHERE w.giveaway_id = ? ORDER BY w.created_at",
            (giveaway_id,),
        ) as cur:
            return [dict(r) for r in await cur.fetchall()]

    async def winner_ids(self, giveaway_id: int) -> list[int]:
        async with self._conn.execute(
            "SELECT user_id FROM wins WHERE giveaway_id = ?", (giveaway_id,)
        ) as cur:
            return [r["user_id"] for r in await cur.fetchall()]

    async def previous_finished_id(self, giveaway_id: int) -> int | None:
        async with self._conn.execute(
            "SELECT id FROM giveaways WHERE status = 'finished' AND id != ?"
            " ORDER BY finished_at DESC, id DESC LIMIT 1",
            (giveaway_id,),
        ) as cur:
            row = await cur.fetchone()
        return row["id"] if row else None

    async def set_channel_message(self, giveaway_id: int, message_id: int) -> None:
        await self._conn.execute(
            "UPDATE giveaways SET channel_message_id = ? WHERE id = ?",
            (message_id, giveaway_id),
        )
        await self._conn.commit()

    async def set_post(self, giveaway_id: int, post_id: int) -> None:
        await self._conn.execute(
            "UPDATE giveaways SET post_id = ? WHERE id = ?", (post_id, giveaway_id)
        )
        await self._conn.commit()

    async def add_participant(
        self, giveaway_id: int, user_id: int, username: str | None, full_name: str
    ) -> bool:
        cur = await self._conn.execute(
            "INSERT OR IGNORE INTO participants (giveaway_id, user_id, username,"
            " full_name, joined_at) VALUES (?, ?, ?, ?, ?)",
            (giveaway_id, user_id, username, full_name, now_utc().isoformat()),
        )
        await self._conn.commit()
        return cur.rowcount > 0

    async def count_participants(self, giveaway_id: int) -> int:
        async with self._conn.execute(
            "SELECT COUNT(*) AS n FROM participants WHERE giveaway_id = ?",
            (giveaway_id,),
        ) as cur:
            row = await cur.fetchone()
        return row["n"]

    async def list_participants(self, giveaway_id: int) -> list[dict]:
        async with self._conn.execute(
            "SELECT * FROM participants WHERE giveaway_id = ? ORDER BY joined_at",
            (giveaway_id,),
        ) as cur:
            return [dict(r) for r in await cur.fetchall()]

    async def create_series(
        self,
        title: str,
        prize: str,
        winners_count: int,
        post_id: int,
        weekday: int,
        start_time: str,
        duration_hours: int,
        balance_prize_kopeks: int = 0,
    ) -> int:
        cur = await self._conn.execute(
            "INSERT INTO series (title, prize, winners_count, post_id, weekday,"
            " start_time, duration_hours, enabled, created_at, balance_prize_kopeks)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, 1, ?, ?)",
            (
                title,
                prize,
                winners_count,
                post_id,
                weekday,
                start_time,
                duration_hours,
                now_utc().isoformat(),
                balance_prize_kopeks,
            ),
        )
        await self._conn.commit()
        return cur.lastrowid

    async def get_series(self, series_id: int) -> dict | None:
        async with self._conn.execute(
            "SELECT * FROM series WHERE id = ?", (series_id,)
        ) as cur:
            row = await cur.fetchone()
        return dict(row) if row else None

    async def list_series(self, enabled_only: bool = False) -> list[dict]:
        query = "SELECT * FROM series"
        if enabled_only:
            query += " WHERE enabled = 1"
        async with self._conn.execute(query + " ORDER BY id DESC") as cur:
            return [dict(r) for r in await cur.fetchall()]

    async def set_series_enabled(self, series_id: int, enabled: bool) -> None:
        await self._conn.execute(
            "UPDATE series SET enabled = ? WHERE id = ?", (int(enabled), series_id)
        )
        await self._conn.commit()

    async def delete_series(self, series_id: int) -> None:
        await self._conn.execute("DELETE FROM series WHERE id = ?", (series_id,))
        await self._conn.commit()

    async def get_text_row(self, key: str) -> dict | None:
        async with self._conn.execute(
            "SELECT * FROM texts WHERE key = ?", (key,)
        ) as cur:
            row = await cur.fetchone()
        return dict(row) if row else None

    async def get_text(self, key: str) -> str | None:
        row = await self.get_text_row(key)
        return row["value"] if row else None

    async def set_text(self, key: str, value: str) -> None:
        await self._conn.execute(
            "INSERT INTO texts (key, value, disabled) VALUES (?, ?, 0)"
            " ON CONFLICT(key) DO UPDATE SET value = excluded.value, disabled = 0",
            (key, value),
        )
        await self._conn.commit()

    async def set_text_disabled(self, key: str, disabled: bool, default_value: str) -> None:
        await self._conn.execute(
            "INSERT INTO texts (key, value, disabled) VALUES (?, ?, ?)"
            " ON CONFLICT(key) DO UPDATE SET disabled = excluded.disabled",
            (key, default_value, int(disabled)),
        )
        await self._conn.commit()

    async def reset_text(self, key: str) -> None:
        await self._conn.execute("DELETE FROM texts WHERE key = ?", (key,))
        await self._conn.commit()

    async def list_text_keys(self) -> list[str]:
        async with self._conn.execute("SELECT key FROM texts ORDER BY key") as cur:
            return [r["key"] for r in await cur.fetchall()]

    async def list_texts(self) -> list[dict]:
        async with self._conn.execute("SELECT * FROM texts ORDER BY key") as cur:
            return [dict(r) for r in await cur.fetchall()]
