"""Validation of a reminder's date, time and tone."""
from dataclasses import dataclass
from datetime import datetime

from . import messages
from .constants import DEFAULT_TONE, VALID_TONES
from .datetime_utils import (
    build_scheduled_at,
    format_date,
    format_time,
    parse_date,
    parse_time,
)
from .reminder_state import default_reminder
from .text_utils import as_text

# Problem codes
MISSING_BOTH = "missing_both"
MISSING_DATE = "missing_date"
MISSING_TIME = "missing_time"
BAD_DATE = "bad_date"
BAD_TIME = "bad_time"
PAST = "past"


@dataclass
class ValidationResult:
    ok: bool
    scheduled_at: str = ""  # "YYYY-MM-DD HH:MM" when ok
    problem: str = ""
    reason: str = ""  # message to show the user when not ok


def _invalid(problem, reason):
    return ValidationResult(ok=False, problem=problem, reason=reason)


def validate_reminder(reminder, now):
    """Validate `reminder` and normalize its fields in place.

    Date and time must be real values and the instant must be after `now`.
    The text may be empty; an invalid tone silently falls back to the default.
    """
    tone = as_text(reminder.get("Tono")).lower()
    reminder["Tono"] = tone if tone in VALID_TONES else DEFAULT_TONE
    reminder["Texto"] = as_text(reminder.get("Texto"))

    raw_date = as_text(reminder.get("Fecha"))
    raw_time = as_text(reminder.get("Hora"))
    if not raw_date and not raw_time:
        return _invalid(MISSING_BOTH, messages.ASK_DATE_AND_TIME)

    date_value = parse_date(raw_date) if raw_date else None
    time_value = parse_time(raw_time) if raw_time else None

    if raw_date and date_value is None:
        return _invalid(BAD_DATE, messages.BAD_DATE)
    if raw_time and time_value is None:
        return _invalid(BAD_TIME, messages.BAD_TIME)
    if date_value is None:
        return _invalid(MISSING_DATE, messages.ASK_DAY)
    if time_value is None:
        return _invalid(MISSING_TIME, messages.ASK_HOUR)

    reminder["Fecha"] = format_date(date_value)
    reminder["Hora"] = format_time(time_value)

    if datetime.combine(date_value, time_value) <= now:
        return _invalid(PAST, messages.IN_THE_PAST)

    return ValidationResult(ok=True, scheduled_at=build_scheduled_at(date_value, time_value))


def reminder_key(reminder_data, now):
    """Comparable (instant, text, tone) of a valid reminder; None if invalid."""
    if not isinstance(reminder_data, dict):
        return None
    probe = {key: as_text(reminder_data.get(key)) for key in default_reminder()}
    result = validate_reminder(probe, now)
    if not result.ok:
        return None
    return (result.scheduled_at, probe["Texto"], probe["Tono"])
