"""Order-rule helpers: rejection/acceptance results, silo and stage limits."""

import re

from PedidoPienso.numeros import _numero, _texto


# Inclusive limits of rule 8. Above 27000 kg the order is split into several
# deliveries and each one goes through these rules again.
KILOS_MINIMO_PEDIDO = 5000


KILOS_MAXIMO_PEDIDO = 27000


# One farm per order. Codes written together are split («0001, 0002» or
# «0001 y 0002»). Not split on dash or slash: official codes in the examples
# carry no such separators, and a slash could be part of the code.
_SEPARADOR_GRANJAS = re.compile(r"\s*(?:,|;|\sy\s)\s*", re.IGNORECASE)


def _rechazo(codigo, motivo, voz, campo=None, opciones=None, contexto=None, aclaracion=False):
    """Invalid business result. Does not create the order nor close the agent."""
    return {
        "ok": False,
        "codigo": codigo,
        "motivo": motivo,
        "voz": voz or motivo,
        "campo": campo,
        "opciones": list(opciones or []),
        "aclaracion": aclaracion,
        "pedido": None,
        "contexto": contexto or {},
    }


def _aceptar(pedido, contexto):
    return {
        "ok": True,
        "codigo": "ok",
        "motivo": "",
        "voz": "",
        "campo": None,
        "opciones": [],
        "aclaracion": False,
        "pedido": pedido,
        "contexto": contexto or {},
    }


def _suma_grupos(grupos):
    total = 0.0
    for grupo in grupos:
        for linea in grupo["lineas"]:
            total += linea["kilos"]
    return total


def _lista_silos(silos):
    """['1'] -> 'en el silo 1'; ['1', '3'] -> 'en los silos 1 y 3' (spoken Spanish)."""
    if len(silos) == 1:
        return f"en el silo {silos[0]}"
    return f"en los silos {', '.join(silos[:-1])} y {silos[-1]}"


def _partir_granja(valor):
    if isinstance(valor, (list, tuple)):
        codigos = []
        for item in valor:
            codigos.extend(_partir_granja(item))
        return codigos
    texto = _texto(valor)
    if not texto:
        return []
    return [parte.strip() for parte in _SEPARADOR_GRANJAS.split(texto) if parte.strip()]


def _unir_opciones(opciones, limite=8):
    if len(opciones) <= limite:
        return ", ".join(opciones)
    return ", ".join(opciones[:limite]) + "…"


def _circuito_pienso(ficha):
    """A null (or missing) stage means MADRES. Any given stage means ENGORDE."""
    if ficha.get("Etapa") is None:
        return "MADRES"
    return "ENGORDE"


def _limites_fila(fila):
    """Minimum and maximum of an ENGORDE row.

    minimum = Prevista * (1 - DesvioInf / 100)
    maximum = Prevista * (1 + Desvio / 100)
    The division is real (`/`), not integer.
    """
    prevista = _numero(fila.get("Prevista"))
    real = _numero(fila.get("Real"))
    desvio_inf = _numero(fila.get("DesvioInf"))
    desvio = _numero(fila.get("Desvio"))
    if None in (prevista, real, desvio_inf, desvio):
        return None
    return {
        "prevista": prevista,
        "real": real,
        "minimo": prevista * (1 - desvio_inf / 100.0),
        "maximo": prevista * (1 + desvio / 100.0),
    }


def _fila_de_referencia(filas):
    """Row of the stage that provides Prevista, Real and the deviations.

    The one with the highest Real; on a tie, the first. ``_limites_de_etapa`` and
    the pending amount of the info message read this same row.
    """
    elegida = None
    real_elegido = None
    for fila in filas:
        if not isinstance(fila, dict):
            continue
        limites = _limites_fila(fila)
        if limites is None:
            continue
        if real_elegido is None or limites["real"] > real_elegido:
            elegida = fila
            real_elegido = limites["real"]
    return elegida


def _limites_de_etapa(filas):
    """Limits of a stage that may have several rows.

    Real is the maximum over the rows (any consumption > 0 counts to know the
    stage). Prevista and the deviations come from the row that gives that Real.
    The kilos of all the stage's feeds are added up separately, in the order.
    """
    fila = _fila_de_referencia(filas)
    if fila is None:
        return None
    return _limites_fila(fila)


# Marker for "not in this turn's cache". None would be a valid value.
_SIN_CACHE = object()


def _etapa_actual(por_etapa):
    """The current stage is the highest with Real > 0. If all are 0, it is stage 1."""
    candidatas = []
    for etapa, filas in por_etapa.items():
        for fila in filas:
            if not isinstance(fila, dict):
                continue
            real = _numero(fila.get("Real"))
            if real is not None and real > 0:
                candidatas.append(etapa)
                break
    if not candidatas:
        return 1
    return max(candidatas)


def _ultima_etapa(por_etapa):
    """Last ENGORDE stage.

    The guide forbids medicated feed in the last stage and does not say how to
    recognise it. The highest Etapa number in the program is used: it closes the
    circuit and does not depend on row order.
    """
    if not por_etapa:
        return None
    return max(por_etapa)


def _etapa_siguiente(por_etapa, actual):
    """The stage right after the current one in the program.

    No stage beyond that is skipped to, even if this order's kilos would also
    cover the minimum of the intermediate one. «The next one» is just one.
    """
    posteriores = sorted(etapa for etapa in por_etapa if etapa > actual)
    if not posteriores:
        return None
    return posteriores[0]
