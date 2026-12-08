import os
from dataclasses import dataclass

from dotenv import load_dotenv


@dataclass(frozen=True)
class Config:
    bot_token: str
    admin_ids: frozenset[int]
    channel_id: int | str
    utc_offset_hours: int
    db_path: str
    bedolaga_url: str = ""
    bedolaga_api_key: str = ""


def load_config() -> Config:
    load_dotenv()
    token = os.environ.get("BOT_TOKEN", "").strip()
    if not token:
        raise SystemExit("BOT_TOKEN не задан — заполни .env (см. .env.example)")
    admins = frozenset(
        int(x) for x in os.environ.get("ADMIN_IDS", "").split(",") if x.strip()
    )
    if not admins:
        raise SystemExit("ADMIN_IDS не задан — заполни .env")
    raw_channel = os.environ.get("CHANNEL_ID", "").strip()
    if not raw_channel:
        raise SystemExit("CHANNEL_ID не задан — заполни .env")
    channel: int | str = (
        int(raw_channel) if raw_channel.lstrip("-").isdigit() else raw_channel
    )
    return Config(
        bot_token=token,
        admin_ids=admins,
        channel_id=channel,
        utc_offset_hours=int(os.environ.get("UTC_OFFSET_HOURS", "3")),
        db_path=os.environ.get("DB_PATH", "rozugrush.db"),
        bedolaga_url=os.environ.get("BEDOLAGA_URL", "").strip().rstrip("/"),
        bedolaga_api_key=os.environ.get("BEDOLAGA_API_KEY", "").strip(),
    )
