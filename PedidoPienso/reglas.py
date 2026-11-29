"""Order-rule helpers: rejection/acceptance results, silo and stage limits."""

import re

from PedidoPienso.numeros import _numero, _texto


# Límites inclusivos de la regla 8. Por encima de 27000 kg el pedido se parte
# en varias entregas y cada una vuelve a pasar por estas reglas.
KILOS_MINIMO_PEDIDO = 5000


KILOS_MAXIMO_PEDIDO = 27000


# Una granja por pedido. Se parten códigos escritos juntos («0001, 0002» o
# «0001 y 0002»). No se parte por guion ni por barra: un código oficial no
# lleva esos separadores en los ejemplos, y una barra podría ser parte del código.
_SEPARADOR_GRANJAS = re.compile(r"\s*(?:,|;|\sy\s)\s*", re.IGNORECASE)


def _rechazo(codigo, motivo, voz, campo=None, opciones=None, contexto=None, aclaracion=False):
    """Resultado de negocio no válido. No crea el pedido ni cierra el agente."""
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
    """['1'] -> 'en el silo 1'; ['1', '3'] -> 'en los silos 1 y 3'."""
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
    """Etapa null (o ausente) es MADRES. Cualquier etapa informada es ENGORDE."""
    if ficha.get("Etapa") is None:
        return "MADRES"
    return "ENGORDE"


def _limites_fila(fila):
    """Mínimo y máximo de una fila ENGORDE.

    mínimo = Prevista * (1 - DesvioInf / 100)
    máximo = Prevista * (1 + Desvio / 100)
    La división es real (`/`), no entera.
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
    """Fila de la etapa de la que salen Prevista, Real y los desvíos.

    Es la de mayor Real; si empatan, la primera. ``_limites_de_etapa`` y el
    pendiente del mensaje informativo leen esta misma fila.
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
    """Límites de una etapa que puede traer varias filas.

    Real es el máximo de las filas (cualquier consumo > 0 cuenta para saber
    la etapa). Prevista y los desvíos salen de la fila que aporta ese Real.
    Los kilos de todos los piensos de la etapa se suman aparte, al pedido.
    """
    fila = _fila_de_referencia(filas)
    if fila is None:
        return None
    return _limites_fila(fila)


# Marca de «no está en la caché del turno». None sería un valor válido.
_SIN_CACHE = object()


def _etapa_actual(por_etapa):
    """La etapa actual es la más alta con Real > 0. Si todas están a 0, es la 1."""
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
    """Última etapa de ENGORDE.

    La guía prohíbe el pienso medicado en la última etapa y no dice cómo
    reconocerla. Se toma el mayor número de Etapa presente en el programa:
    es el cierre del circuito y no depende del orden de las filas.
    """
    if not por_etapa:
        return None
    return max(por_etapa)


def _etapa_siguiente(por_etapa, actual):
    """Etapa inmediatamente posterior en el programa.

    No se salta a etapas más allá de esa, aunque los kilos de este pedido
    cubrieran también el mínimo de la intermedia. «La siguiente» es una sola.
    """
    posteriores = sorted(etapa for etapa in por_etapa if etapa > actual)
    if not posteriores:
        return None
    return posteriores[0]
