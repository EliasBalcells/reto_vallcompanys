"""User-facing messages (Spanish: the watch speaks to Spanish-speaking users).

Functions returning a pair give (screen text, spoken text).
"""

ASK_DATE_AND_TIME = "Dime la fecha y la hora."
ASK_DAY = "¿Qué día?"
ASK_HOUR = "¿A qué hora?"
BAD_DATE = "No entiendo la fecha. Dímela así: 20-08-2026."
BAD_TIME = "No entiendo la hora. Dímela así: 15:00."
IN_THE_PAST = "Esa fecha y hora ya han pasado. ¿Para cuándo lo programo?"
ASK_CHANGE = "¿Qué quieres cambiar?"
GOODBYE = "Hasta luego."

CREATE_FAILED = (
    "No he podido crear el recordatorio. ¿Lo intento de nuevo?",
    "No he podido crearlo. ¿Lo intento de nuevo?",
)
LIST_FAILED = "No he podido consultar tus recordatorios."
NO_REMINDERS = "No tienes recordatorios pendientes."
CANCELLED = "Recordatorio cancelado."
CANCEL_ABORTED = "Vale, no lo cancelo."
CANCEL_FAILED_PREFIX = "No he podido cancelarlo. "

INTRO_MANY_MATCHES = "Varios coinciden:"
INTRO_NO_MATCH = "No encuentro ese. Tienes:"
INTRO_ALL = "Tienes:"


def summary(reminder):
    when = f"{reminder['Fecha']} {reminder['Hora']}"
    if reminder["Texto"]:
        return (
            f'{when}: "{reminder["Texto"]}" ({reminder["Tono"]}). ¿Lo creo?',
            f'Recordatorio el {reminder["Fecha"]} a las {reminder["Hora"]}: '
            f'{reminder["Texto"]}. ¿Lo creo?',
        )
    return (
        f"Alarma {when} ({reminder['Tono']}). ¿La creo?",
        f'Alarma el {reminder["Fecha"]} a las {reminder["Hora"]}. ¿La creo?',
    )


def created(reminder):
    return (
        f"Recordatorio creado para el {reminder['Fecha']} {reminder['Hora']}.",
        f"Listo. Te avisaré el {reminder['Fecha']} a las {reminder['Hora']}.",
    )


def listing(count, numbered):
    return f"Tienes {count}: {numbered}.", f"Tienes {count} recordatorios."


def ask_which(intro, numbered):
    return f"{intro} {numbered}. ¿Cuál?", f"{intro} ¿Cuál cancelo?"


def confirm_cancel(label, prefix=""):
    return f"{prefix}¿Cancelo {label}?", f"{prefix}¿Lo cancelo?"
