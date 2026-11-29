"""Phrase detectors: exit, daily report, alerts, recommendations, presence, messages, clock-in."""

import re

from PedidoPienso.matching import normalize


# Salida siempre posible (regla 10), aunque el LLM no la detecte.
EXIT_RE = re.compile(r"\b(salir|sal|salte|terminar|termina|adios|volver al selector)\b")


# «cancelar» solo cierra el agente si es lo único que se dice (o «el pedido»/«todo»).
# «cancela esa línea» o «cancela el pienso» son correcciones, no una salida.
CANCEL_RE = re.compile(
    r"^(quiero |quisiera |vamos a |puedes |mejor )?(cancelar|cancela|cancelalo|cancelamos)"
    r"(\s+(el|este|todo|pedido|esto|lo|por|favor))*$"
)


# «no quiero salir» no es una salida.
NO_SALIR_RE = re.compile(
    r"\bno\s+(quiero|queria|voy a|vamos a|hace falta)\s+(salir|terminar|cancelar)\b"
)


MSG_BRAIN_CAIDO = "No he podido consultar los datos. Repite el último dato."


# Peticiones claras del parte del día. Red de seguridad por si el LLM las toma por un saludo.
PARTE_RE = re.compile(
    r"\b(como esta todo|como va todo|como van las granjas|como estan las granjas|dame el parte|"
    r"el parte( del dia)?|alguna novedad|que novedades|novedades del dia|resumen del dia|"
    r"(hazme|haz|dame|quiero|prepara(me)?) (un |el )?informe|informe (de|del) (las |la |los )?(granjas?|dia|hoy))\b"
)


def pide_parte(texto):
    return bool(PARTE_RE.search(normalize(texto)))


# Peticiones claras de alertas («avisos» también) o de recomendaciones. Misma red de seguridad que el parte.
RECOMENDACIONES_RE = re.compile(
    r"\b(que me recomiendas|que recomiendas|recomendacion(es)?|recomiendame|que deberia pedir|que debo pedir|"
    r"que tengo que pedir|que hay que pedir|que toca pedir|que pido hoy|que hago hoy|que toca hoy|prioridades)\b"
)


AVISOS_RE = re.compile(r"\b(avisos?|alertas?|alguna alerta|que es urgente)\b")


def pide_recomendaciones(texto):
    return bool(RECOMENDACIONES_RE.search(normalize(texto)))


def pide_avisos(texto):
    return bool(AVISOS_RE.search(normalize(texto)))


# Quién está en la granja (fichajes de Tempo). Red de seguridad como la del informe.
PRESENTES_RE = re.compile(
    r"\b(quien|quienes) (esta|estan|hay|ha fichado|han fichado)\b|"
    r"\b(cuanta gente|cuantas personas|cuantos trabajadores) (hay|estan)\b|"
    r"\b(personal|gente|trabajadores) (presente|presentes|en la granja|en las granjas|fichado)\b|"
    r"\b(ha|han) fichado\b|\bpresentes\b"
)


def pide_presentes(texto):
    return bool(PRESENTES_RE.search(normalize(texto)))


# Mensajes a otros trabajadores. Sin «avísame»/«mándame» (eso son recordatorios o pedidos).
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


# Fichar por voz y preguntar dónde estoy.
FICHAJE_RE = re.compile(
    r"\bficha(me|r)?\b.*\b(entrada|salida)\b|\b(he llegado|acabo de llegar|estoy llegando) (a|al)\b|"
    r"\b(me voy|salgo|me marcho) de\b|\b(donde estoy|en que granja estoy|donde me ubicas)\b"
)


def pide_fichaje(texto):
    return bool(FICHAJE_RE.search(normalize(texto)))


def quiere_salir(texto):
    """True si el texto del usuario pide salir del agente (regla 10)."""
    t = normalize(texto)
    if NO_SALIR_RE.search(t):
        return False
    return bool(EXIT_RE.search(t) or CANCEL_RE.match(t))
