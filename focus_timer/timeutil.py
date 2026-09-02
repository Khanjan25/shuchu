from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone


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


def format_period_with_date(start: str, end: str) -> str:
    a = parse_utc(start).astimezone()
    b = parse_utc(end).astimezone()
    base = format_period(start, end)
    left_date = a.strftime("%b %d, %Y").replace(" 0", " ")
    if a.date() == b.date():
        return f"{left_date} · {base}"
    right_date = b.strftime("%b %d, %Y").replace(" 0", " ")
    left_time = a.strftime("%I:%M %p").lstrip("0")
    right_time = b.strftime("%I:%M %p").lstrip("0")
    minutes = max(0, round((b - a).total_seconds() / 60))
    hours, mins = divmod(minutes, 60)
    duration = f"{hours} hr" + (f" {mins} min" if mins else "") if hours else f"{mins} min"
    return f"{left_date}, {left_time}–{right_date}, {right_time} · {duration}"


def local_day_bounds(value: str | date | None = None) -> tuple[datetime, datetime]:
    local_zone = datetime.now().astimezone().tzinfo
    chosen = date.fromisoformat(value) if isinstance(value, str) else (value or datetime.now().astimezone().date())
    start = datetime.combine(chosen, time.min, tzinfo=local_zone)
    end = datetime.combine(chosen + timedelta(days=1), time.min, tzinfo=local_zone)
    return start.astimezone(timezone.utc), end.astimezone(timezone.utc)


def local_input_to_utc(value: str) -> str:
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=datetime.now().astimezone().tzinfo)
    return utc_iso(parsed)


def trim_words(text: str, limit: int = 250) -> tuple[str, int]:
    words = text.split()
    return (text if len(words) <= limit else " ".join(words[:limit]), min(len(words), limit))
