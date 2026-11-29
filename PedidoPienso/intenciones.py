"""Phrase detectors: exit, daily report, alerts, recommendations, presence, messages, clock-in."""

import re

from PedidoPienso.matching import normalize


# Exit is always possible (rule 10), even if the LLM misses it.
EXIT_RE = re.compile(r"\b(salir|sal|salte|terminar|termina|adios|volver al selector)\b")


# «cancelar» only closes the agent if it is all that is said (or «el pedido»/«todo»).
# «cancela esa línea» or «cancela el pienso» are corrections, not an exit.
CANCEL_RE = re.compile(
    r"^(quiero |quisiera |vamos a |puedes |mejor )?(cancelar|cancela|cancelalo|cancelamos)"
    r"(\s+(el|este|todo|pedido|esto|lo|por|favor))*$"
)


# «no quiero salir» is not an exit.
NO_SALIR_RE = re.compile(
    r"\bno\s+(quiero|queria|voy a|vamos a|hace falta)\s+(salir|terminar|cancelar)\b"
)


MSG_BRAIN_CAIDO = "No he podido consultar los datos. Repite el último dato."


# Clear daily-report requests. Safety net in case the LLM takes them for a greeting.
PARTE_RE = re.compile(
    r"\b(como esta todo|como va todo|como van las granjas|como estan las granjas|dame el parte|"
    r"el parte( del dia)?|alguna novedad|que novedades|novedades del dia|resumen del dia|"
    r"(hazme|haz|dame|quiero|prepara(me)?) (un |el )?informe|informe (de|del) (las |la |los )?(granjas?|dia|hoy))\b"
)


def pide_parte(texto):
    return bool(PARTE_RE.search(normalize(texto)))


# Clear requests for alerts («avisos» too) or recommendations. Same safety net as the report.
RECOMENDACIONES_RE = re.compile(
    r"\b(que me recomiendas|que recomiendas|recomendacion(es)?|recomiendame|que deberia pedir|que debo pedir|"
    r"que tengo que pedir|que hay que pedir|que toca pedir|que pido hoy|que hago hoy|que toca hoy|prioridades)\b"
)


AVISOS_RE = re.compile(r"\b(avisos?|alertas?|alguna alerta|que es urgente)\b")


def pide_recomendaciones(texto):
    return bool(RECOMENDACIONES_RE.search(normalize(texto)))


def pide_avisos(texto):
    return bool(AVISOS_RE.search(normalize(texto)))


# Who is on the farm (Tempo clock-ins). Same safety net as the report.
PRESENTES_RE = re.compile(
    r"\b(quien|quienes) (esta|estan|hay|ha fichado|han fichado)\b|"
    r"\b(cuanta gente|cuantas personas|cuantos trabajadores) (hay|estan)\b|"
    r"\b(personal|gente|trabajadores) (presente|presentes|en la granja|en las granjas|fichado)\b|"
    r"\b(ha|han) fichado\b|\bpresentes\b"
)


def pide_presentes(texto):
    return bool(PRESENTES_RE.search(normalize(texto)))


# Messages to other workers. Not «avísame»/«mándame» (those are reminders or orders).
MENSAJE_RE = re.compile(
    r"\b(dile|digale|decirle|diselo)\b|"
    r"\b(avisa|avisale|comunica|comunicale)\s+(a|al)\b|"
    r"\b(manda|mandale|envia|enviale|deja|dejale)\b.*\bmensaje\b"
)


INFO_MENSAJE_RE = re.compile(
    r"\bha (recibido|leido|visto|llegado)\b.*\bmensaje\b|\bque mensajes\b|\bmensajes (enviados|pendientes)\b|"
    r"\b(le|les) ha llegado\b"
)


def pide_mensaje(texto):
    t = normalize(texto)
    return bool(MENSAJE_RE.search(t) or INFO_MENSAJE_RE.search(t))


# Voice clock-in and asking where I am.
FICHAJE_RE = re.compile(
    r"\bficha(me|r)?\b.*\b(entrada|salida)\b|\b(he llegado|acabo de llegar|estoy llegando) (a|al)\b|"
    r"\b(me voy|salgo|me marcho) de\b|\b(donde estoy|en que granja estoy|donde me ubicas)\b"
)


def pide_fichaje(texto):
    return bool(FICHAJE_RE.search(normalize(texto)))


def quiere_salir(texto):
    """True if the user's text asks to leave the agent (rule 10)."""
    t = normalize(texto)
    if NO_SALIR_RE.search(t):
        return False
    return bool(EXIT_RE.search(t) or CANCEL_RE.match(t))
