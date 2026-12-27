"""The time of a scheduled post: what is accepted, and how LinkedIn's English window writes it"""
from __future__ import annotations

from datetime import datetime, timedelta

INPUT_FORMAT = "%Y-%m-%d %H:%M"
# LinkedIn 창이 받는 범위를 실계정에서 확인하지 않음: 좁게 잡고, 그 밖의 거절은 화면이 함
MIN_AHEAD = timedelta(minutes=10)
MAX_AHEAD = timedelta(days=90)
WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")
MONTHS = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def problem(value: str, now: datetime | None = None) -> str | None:
    """Why this time cannot be used (this computer's clock), else None"""
    try:
        when = datetime.strptime(value, INPUT_FORMAT)
    except ValueError:
        return 'schedule must be "YYYY-MM-DD HH:MM" in this computer\'s time'
    ahead = when - (now or datetime.now())
    if ahead < MIN_AHEAD:
        return "schedule must be at least 10 minutes from now"
    return "schedule must be within 90 days" if ahead > MAX_AHEAD else None


def date_text(value: str) -> str:
    return datetime.strptime(value, INPUT_FORMAT).strftime("%m/%d/%Y")


def time_text(value: str) -> str:
    when = datetime.strptime(value, INPUT_FORMAT)
    return f"{when.hour % 12 or 12}:{when.minute:02d} {'AM' if when.hour < 12 else 'PM'}"


def shown_text(value: str) -> str:
    """As the composer writes it, for example Sun, Dec 27, 1:30 PM"""
    when = datetime.strptime(value, INPUT_FORMAT)
    return f"{WEEKDAYS[when.weekday()]}, {MONTHS[when.month - 1]} {when.day}, {time_text(value)}"
