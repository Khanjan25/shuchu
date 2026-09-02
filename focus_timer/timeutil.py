from __future__ import annotations

from datetime import datetime, timezone


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


def utc_iso(value: datetime | None = None) -> str:
    value = value or utc_now()
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def local_context(value: datetime | None = None) -> tuple[int, str]:
    local = (value or utc_now()).astimezone()
    offset = local.utcoffset()
    return int(offset.total_seconds() // 60) if offset else 0, str(local.tzinfo)


def parse_utc(value: str) -> datetime:
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(timezone.utc)


def format_local(value: str) -> str:
    return parse_utc(value).astimezone().strftime("%b %d, %I:%M %p").replace(" 0", " ")


def format_period(start: str, end: str) -> str:
    a = parse_utc(start).astimezone()
    b = parse_utc(end).astimezone()
    minutes = max(0, round((b - a).total_seconds() / 60))
    if minutes < 60:
        duration = f"{minutes} min"
    else:
        hours, mins = divmod(minutes, 60)
        duration = f"{hours} hr" + (f" {mins} min" if mins else "")
    left = a.strftime("%I:%M %p").lstrip("0")
    right = b.strftime("%I:%M %p").lstrip("0")
    return f"{left}–{right} · {duration}"


def trim_words(text: str, limit: int = 250) -> tuple[str, int]:
    words = text.split()
    return (text if len(words) <= limit else " ".join(words[:limit]), min(len(words), limit))
