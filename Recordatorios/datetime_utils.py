from datetime import datetime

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
    """Devuelve un `date` real o None si el texto no es una fecha valida."""
    parsed = _parse_with_formats(text, DATE_FORMATS)
    return parsed.date() if parsed else None


def parse_time(text):
    """Devuelve un `time` real (sin segundos) o None si no es una hora valida."""
    parsed = _parse_with_formats(text, TIME_FORMATS)
    return parsed.time().replace(second=0, microsecond=0) if parsed else None


def format_date(value):
    return value.strftime("%d-%m-%Y")


def format_time(value):
    return value.strftime("%H:%M")


def build_scheduled_at(date_value, time_value):
    """Formato esperado por brain: YYYY-MM-DD HH:MM."""
    return f"{date_value.strftime('%Y-%m-%d')} {time_value.strftime('%H:%M')}"
