"""Recomendaciones y alertas: qué granja necesita qué hoy.

Junta datos reales de Brain (lotes, programa, silos), el libro sanitario y el
tiempo con el stock simulado (PedidoPienso/stock.py). Es el código quien decide
el nivel de cada granja; el LLM solo interpreta la pregunta. Nunca crea nada:
solo sugiere un pedido (ya validado) y el usuario decide si lo pide.

Dos consultas distintas sobre los mismos hallazgos:
  alertas         qué pasa en cada granja (nivel y motivo), sin decir qué hacer
  recomendaciones qué hacer ahora, en orden, con el pedido sugerido

Niveles, de más a menos urgente:
  critico        stock para pocos días o bajas por encima de lo normal
  revisar        stock que conviene reponer pronto o incidencia sanitaria abierta
  puede_avanzar  la etapa actual ya está completa y toca el pienso siguiente
  bloqueada      sin lote activo: no se puede pedir
  al_dia         nada que hacer
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from PedidoPienso import consumo, sanidad, stock, tiempo

CRITICO, REVISAR, AVANZAR, BLOQUEADA, AL_DIA = "critico", "revisar", "puede_avanzar", "bloqueada", "al_dia"
ORDEN = {CRITICO: 0, REVISAR: 1, AVANZAR: 2, BLOQUEADA: 3, AL_DIA: 4}
ETIQUETA = {CRITICO: "crítico", REVISAR: "revisar", AVANZAR: "puede avanzar", BLOQUEADA: "bloqueada", AL_DIA: "al día"}

DIAS_CRITICO = 3  # el pienso tarda en llegar: con menos de esto ya es tarde
DIAS_PRONTO = 6


def _dias_texto(dias):
    if dias < 1:
        return "menos de 1 día"
    n = int(round(dias))
    return "1 día" if n == 1 else f"unos {n} días"


def _datos_granja(brain_api, farm, ahora):
    granja = farm["Granja"]
    cons = consumo.calcular(brain_api, granja)
    abiertas = sanidad.incidencias_abiertas(granja)
    bajas = None
    if cons and cons["lote"]:
        _, pct, _, _, alerta = sanidad.resumen_bajas(granja, cons["lote"], cons["animales"])
        bajas = {"pct": pct, "alerta": alerta}
    return {
        "granja": granja, "nombre": farm.get("Nombre") or granja, "localidad": farm.get("Localidad"),
        "tipo": str(farm.get("TipoGranja") or "").upper(), "consumo": cons,
        "stock": stock.estado(brain_api, granja, ahora) if cons else None,
        "incidencias": abiertas, "bajas": bajas, "tiempo": [],
    }


def reunir(brain_api, ahora=None, log=None):
    """Una ficha por granja vigente con todo lo necesario para analizarla."""
    ahora = ahora or datetime.now()
    farms = [f for f in brain_api["get_farms"]().get("farms") or [] if f.get("Vigente") is not False]
    with ThreadPoolExecutor(max_workers=min(len(farms), 6) or 1) as pool:
        fichas = list(pool.map(lambda f: _datos_granja(brain_api, f, ahora), farms))
    try:
        tiempo.precargar([f["localidad"] for f in fichas])
        for ficha in fichas:
            ficha["tiempo"] = tiempo.alertas_granja(ficha["localidad"], 2) or []
    except Exception as exc:  # sin red el resto de avisos sigue valiendo
        if log:
            log("recomendaciones: tiempo no disponible: %s", exc)
    return fichas


def _motivos(d):
    """[(nivel, motivo, acción)] de una granja. La acción es None cuando es un pedido (lo calcula ``proponer``)."""
    cons, st = d["consumo"], d["stock"]
    if not cons:
        return [(BLOQUEADA, "no tiene lote activo, no se puede pedir", None)]
    salida = []
    if st and st["dias"] is not None:
        if st["dias"] <= DIAS_CRITICO:
            salida.append((CRITICO, f"stock para {_dias_texto(st['dias'])}", None))
        elif st["dias"] <= DIAS_PRONTO:
            salida.append((REVISAR, f"stock para {_dias_texto(st['dias'])}", None))
    if d["bajas"] and d["bajas"]["alerta"]:
        salida.append((CRITICO, f"bajas por encima de lo normal ({sanidad.pct(d['bajas']['pct'])} del lote)",
                       "avisa al veterinario por las bajas"))
    if d["incidencias"]:
        n = len(d["incidencias"])
        salida.append((REVISAR, f"{n} incidencia{'s' if n > 1 else ''} sanitaria{'s' if n > 1 else ''} abierta{'s' if n > 1 else ''}",
                       "revisa con el veterinario la incidencia abierta"))
    if cons.get("pienso_siguiente") and cons.get("pendiente_etapa") == 0:
        salida.append((AVANZAR, f"etapa {cons['etapa']} completada: toca {cons['pienso_siguiente']}",
                       f"pasa al siguiente pienso, {cons['pienso_siguiente']}"))
    return salida


def analizar(fichas, proponer=None):
    """Hallazgo por granja, de más a menos urgente.

    ``proponer(ficha)`` devuelve un pedido sugerido ya validado (o None); solo se
    pide para granjas con el stock bajo.
    """
    hallazgos = []
    for d in fichas:
        motivos = sorted(_motivos(d), key=lambda m: ORDEN[m[0]])
        nivel = motivos[0][0] if motivos else AL_DIA
        pedido = None
        if proponer and any(t.startswith("stock") for n, t, _ in motivos if n in (CRITICO, REVISAR)):
            pedido = proponer(d)
        acciones = [a for _, _, a in motivos if a]
        if pedido:
            acciones.insert(0, f"pide {_kg(pedido['kilos'])} kg de {pedido['pienso']} al silo {pedido['silo']}")
        elif any(t.startswith("stock") for _, t, _ in motivos):
            acciones.insert(0, "revisa el stock y prepara un pedido")
        hallazgos.append({
            "granja": d["granja"], "nombre": d["nombre"], "tipo": d["tipo"], "nivel": nivel,
            "motivos": [t for _, t, _ in motivos], "acciones": acciones,
            "notas": [tiempo.frase_alerta(a) for a in d["tiempo"][:2]], "pedido": pedido,
            "stock": d["stock"] and {"dias": d["stock"]["dias"], "total": d["stock"]["total"],
                                     "capacidad": d["stock"]["capacidad"]},
        })
    hallazgos.sort(key=lambda h: (ORDEN[h["nivel"]], h["nombre"]))
    return hallazgos


def _kg(kilos):
    return f"{int(kilos):,}".replace(",", ".")


def _lista(nombres):
    return nombres[0] if len(nombres) == 1 else ", ".join(nombres[:-1]) + " y " + nombres[-1]


def _simulado(hallazgos):
    return " Stock simulado." if any(m.startswith("stock") for h in hallazgos for m in h["motivos"]) else ""


# ---------------------------------------------------------------- avisos
_TITULO = {CRITICO: "crítica{s}", REVISAR: "a revisar", AVANZAR: "puede{n} avanzar"}


def avisos(hallazgos):
    """«¿Qué alertas hay?»: qué granjas hay en cada nivel y por qué, sin decir qué hacer."""
    por_nivel = {n: [h for h in hallazgos if h["nivel"] == n] for n in ORDEN}
    if not any(por_nivel[n] for n in (CRITICO, REVISAR, AVANZAR, BLOQUEADA)):
        return "Sin alertas: todas las granjas están al día.", "Sin alertas."
    texto, voz = [], []
    for nivel in (CRITICO, REVISAR, AVANZAR):
        hs = por_nivel[nivel]
        if not hs:
            continue
        titulo = _TITULO[nivel].format(s="s" if len(hs) > 1 else "", n="n" if len(hs) > 1 else "")
        texto.append(f"{len(hs)} {titulo}: " + "; ".join(f"{h['nombre']} ({h['motivos'][0]})" for h in hs) + ".")
        # En voz, el motivo solo de las críticas: del resto, solo los nombres.
        quienes = "; ".join(f"{h['nombre']}, {h['motivos'][0]}" for h in hs) if nivel == CRITICO else _lista([h["nombre"] for h in hs])
        voz.append(f"{len(hs)} {titulo}: {quienes}.")
    if por_nivel[BLOQUEADA]:
        texto.append(f"Sin lote activo: {_lista([h['nombre'] for h in por_nivel[BLOQUEADA]])}.")
        voz.append(texto[-1])
    if por_nivel[AL_DIA]:
        texto.append(f"{len(por_nivel[AL_DIA])} al día.")
    return " ".join(texto) + _simulado(hallazgos), " ".join(voz)


def aviso_granja(h):
    """«¿Qué alerta hay en X?»: el nivel, todos los motivos y el tiempo de esa granja."""
    if not h["motivos"]:
        texto, voz = f"{h['nombre']} (al día): sin alertas.", f"{h['nombre']}: sin alertas."
    else:
        texto = f"{h['nombre']} ({ETIQUETA[h['nivel']]}): " + "; ".join(h["motivos"]) + "."
        voz = f"{h['nombre']}: {ETIQUETA[h['nivel']]}, " + "; ".join(h["motivos"]) + "."
    if h["notas"]:
        texto += " Tiempo: " + "; ".join(h["notas"]) + "."
    return texto + _simulado([h]), voz


# --------------------------------------------------------- recomendaciones
def recomendaciones(hallazgos, maximo=3):
    """«¿Qué me recomiendas?»: qué hacer ahora, por orden de urgencia."""
    con_accion = [h for h in hallazgos if h["acciones"]]
    if not con_accion:
        return "Nada que hacer hoy: todas las granjas están al día.", "Nada que hacer hoy."
    frases = [f"{i}. {h['nombre']}: {'; '.join(h['acciones'])}." for i, h in enumerate(con_accion[:maximo], 1)]
    if len(con_accion) > maximo:
        resto = [h["nombre"] for h in con_accion[maximo:]]
        frases.append(f"Después: {_lista(resto)}.")
    voz = " ".join(f"{h['nombre']}: {h['acciones'][0]}." for h in con_accion[:2])
    return "Te recomiendo: " + " ".join(frases) + _simulado(con_accion), "Te recomiendo. " + voz


def recomendacion_granja(h):
    if not h["acciones"]:
        return f"{h['nombre']}: nada que hacer, está al día.", f"{h['nombre']}: nada que hacer."
    texto = f"{h['nombre']}: {'; '.join(h['acciones'])}." + _simulado([h])
    return texto, f"{h['nombre']}: {h['acciones'][0]}."
