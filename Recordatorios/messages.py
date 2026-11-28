"""User-facing messages (Spanish: the watch speaks to Spanish-speaking users).

Functions returning a pair give (screen text, spoken text). Screen text is
compact (DD-MM-YYYY HH:MM); spoken text uses natural dates ("mañana a las 10:00").
"""
from .datetime_utils import parse_date, spoken_date

ASK_DATE_AND_TIME = "Dime la fecha y la hora."
ASK_DAY = "¿Qué día?"
ASK_HOUR = "¿A qué hora?"
BAD_DATE = "No entiendo la fecha. Dímela así: 20-08-2026."
BAD_TIME = "No entiendo la hora. Dímela así: 15:00."
IN_THE_PAST = "Esa fecha y hora ya han pasado. ¿Para cuándo lo programo?"
ASK_CHANGE = "¿Qué quieres cambiar?"
GOODBYE = "Hasta luego."
DUPLICATE_PREFIX = "Ya tienes una a esa hora. "

CREATE_FAILED = (
    "No he podido crear el recordatorio. ¿Lo intento de nuevo?",
    "No he podido crearlo. ¿Lo intento de nuevo?",
)
LIST_FAILED = "No he podido consultar tus recordatorios."
NO_REMINDERS = "No tienes recordatorios pendientes."

CANCELLED = "Recordatorio cancelado."
CANCEL_ABORTED = "Vale, no lo cancelo."
CANCEL_FAILED_PREFIX = "No he podido cancelarlo. "

ASK_NEW_TIME = "¿Para cuándo lo muevo?"
RESCHEDULE_ABORTED = "Vale, lo dejo como está."
RESCHEDULE_FAILED_PREFIX = "No he podido moverlo. "
RESCHEDULE_PARTIAL = (
    "He creado el nuevo, pero no he podido cancelar el anterior.",
    "He creado el nuevo, pero el anterior sigue activo.",
)

INTRO_MANY_MATCHES = "Varios coinciden:"
INTRO_NO_MATCH = "No encuentro ese. Tienes:"
INTRO_ALL = "Tienes:"


def spoken_when(fecha, hora, today):
    """'20-08-2026', '10:00' -> 'el 20 de agosto a las 10:00' (falls back to raw text)."""
    date_value = parse_date(fecha)
    day = spoken_date(date_value, today) if date_value else fecha
    return f"{day} a las {hora}"


def summary(reminder, today, duplicate=False):
    when = f"{reminder['Fecha']} {reminder['Hora']}"
    spoken = spoken_when(reminder["Fecha"], reminder["Hora"], today)
    if reminder["Texto"]:
        text = f'{when}: "{reminder["Texto"]}" ({reminder["Tono"]}). ¿Lo creo?'
        voice = f'Recordatorio {spoken}: {reminder["Texto"]}. ¿Lo creo?'
    else:
        text = f"Alarma {when} ({reminder['Tono']}). ¿La creo?"
        voice = f"Alarma {spoken}. ¿La creo?"
    if duplicate:
        return DUPLICATE_PREFIX + text, DUPLICATE_PREFIX + voice
    return text, voice


def created(reminder, today):
    spoken = spoken_when(reminder["Fecha"], reminder["Hora"], today)
    return (
        f"Recordatorio creado para el {reminder['Fecha']} {reminder['Hora']}.",
        f"Listo. Te avisaré {spoken}.",
    )


def listing(count, numbered):
    noun = "recordatorio" if count == 1 else "recordatorios"
    return f"Tienes {count}: {numbered}.", f"Tienes {count} {noun}."


def ask_which(intro, numbered):
    return f"{intro} {numbered}. ¿Cuál?", f"{intro} ¿Cuál elijo?"


def confirm_cancel(label, prefix=""):
    return f"{prefix}¿Cancelo {label}?", f"{prefix}¿Lo cancelo?"


def confirm_reschedule(label, fecha, hora, today, prefix=""):
    spoken = spoken_when(fecha, hora, today)
    return (
        f"{prefix}¿Muevo {label} al {fecha} {hora}?",
        f"{prefix}¿Lo muevo para {spoken}?",
    )


def rescheduled(fecha, hora, today):
    return (
        f"Recordatorio movido al {fecha} {hora}.",
        f"Listo. Lo he movido para {spoken_when(fecha, hora, today)}.",
    )
