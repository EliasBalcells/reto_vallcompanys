"""Date and time parsing/formatting helpers."""
from datetime import datetime, timedelta

DATE_FORMATS = ("%d-%m-%Y", "%Y-%m-%d", "%d/%m/%Y", "%d.%m.%Y")
TIME_FORMATS = ("%H:%M", "%H:%M:%S", "%H.%M")


def _parse_with_formats(text, formats):
    text = (text or "").strip()
    for fmt in formats:
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    return None


def parse_date(text):
    """Return a real `date`, or None if the text is not a valid date."""
    parsed = _parse_with_formats(text, DATE_FORMATS)
    return parsed.date() if parsed else None


def parse_time(text):
    """Return a real `time` (seconds dropped), or None if invalid."""
    parsed = _parse_with_formats(text, TIME_FORMATS)
    return parsed.time().replace(second=0, microsecond=0) if parsed else None


def format_date(value):
    return value.strftime("%d-%m-%Y")


def format_time(value):
    return value.strftime("%H:%M")


def build_scheduled_at(date_value, time_value):
    """Format expected by brain: YYYY-MM-DD HH:MM."""
    return f"{date_value.strftime('%Y-%m-%d')} {time_value.strftime('%H:%M')}"


def split_iso(value):
    """'2026-08-20T15:00:00' -> ('20-08-2026', '15:00'); unparsable -> (text, '')."""
    try:
        parsed = datetime.fromisoformat(str(value))
    except ValueError:
        return str(value or ""), ""
    return format_date(parsed), format_time(parsed)


MONTHS = (
    "enero", "febrero", "marzo", "abril", "mayo", "junio", "julio",
    "agosto", "septiembre", "octubre", "noviembre", "diciembre",
)


def spoken_date(date_value, today):
    """Natural Spanish date for speech: 'hoy', 'mañana' or 'el 20 de agosto'."""
    if date_value == today:
        return "hoy"
    if date_value == today + timedelta(days=1):
        return "mañana"
    text = f"el {date_value.day} de {MONTHS[date_value.month - 1]}"
    if date_value.year != today.year:
        text += f" de {date_value.year}"
    return text
