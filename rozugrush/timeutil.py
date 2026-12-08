from datetime import datetime, timedelta, timezone


def local_tz(offset_hours: int) -> timezone:
    return timezone(timedelta(hours=offset_hours))


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def parse_local(text: str, offset_hours: int) -> datetime:
    dt = datetime.strptime(text.strip(), "%d.%m.%Y %H:%M")
    return dt.replace(tzinfo=local_tz(offset_hours)).astimezone(timezone.utc)


def fmt_local(dt: datetime, offset_hours: int) -> str:
    return dt.astimezone(local_tz(offset_hours)).strftime("%d.%m.%Y %H:%M")


def parse_iso(value: str) -> datetime:
    return datetime.fromisoformat(value)
