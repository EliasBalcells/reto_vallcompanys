"""Recomendaciones y avisos: qué granja necesita qué hoy.

Junta datos reales de Brain (lotes, programa, silos), el libro sanitario y el
tiempo con el stock simulado (PedidoPienso/stock.py). Es el código quien decide
el nivel de cada granja; el LLM solo interpreta la pregunta. Nunca crea nada:
solo sugiere un pedido (ya validado) y el usuario decide si lo pide.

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
    """[(nivel, texto)] de una granja, sin ordenar."""
    cons, st = d["consumo"], d["stock"]
    if not cons:
        return [(BLOQUEADA, "no tiene lote activo, no se puede pedir")]
    salida = []
    if st and st["dias"] is not None:
        if st["dias"] <= DIAS_CRITICO:
            salida.append((CRITICO, f"stock para {_dias_texto(st['dias'])}"))
        elif st["dias"] <= DIAS_PRONTO:
            salida.append((REVISAR, f"stock para {_dias_texto(st['dias'])}"))
    if d["bajas"] and d["bajas"]["alerta"]:
        salida.append((CRITICO, f"bajas por encima de lo normal ({sanidad.pct(d['bajas']['pct'])} del lote)"))
    if d["incidencias"]:
        n = len(d["incidencias"])
        salida.append((REVISAR, f"{n} incidencia{'s' if n > 1 else ''} sanitaria{'s' if n > 1 else ''} abierta{'s' if n > 1 else ''}"))
    if cons.get("pienso_siguiente") and cons.get("pendiente_etapa") == 0:
        salida.append((AVANZAR, f"etapa {cons['etapa']} completada: toca {cons['pienso_siguiente']}"))
    return salida


def analizar(fichas, proponer=None):
    """Hallazgo por granja, de más a menos urgente.

    ``proponer(ficha)`` devuelve un pedido sugerido ya validado (o None); solo se
    pide para granjas críticas o con stock bajo.
    """
    hallazgos = []
    for d in fichas:
        motivos = _motivos(d)
        nivel = min((n for n, _ in motivos), key=ORDEN.get) if motivos else AL_DIA
        pedido = None
        if proponer and any("stock" in t for n, t in motivos if n in (CRITICO, REVISAR)):
            pedido = proponer(d)
        notas = [tiempo.frase_alerta(a) for a in d["tiempo"][:2]]
        hallazgos.append({
            "granja": d["granja"], "nombre": d["nombre"], "tipo": d["tipo"], "nivel": nivel,
            "motivos": [t for _, t in sorted(motivos, key=lambda m: ORDEN[m[0]])], "notas": notas,
            "pedido": pedido, "stock": d["stock"] and {"dias": d["stock"]["dias"], "total": d["stock"]["total"],
                                                         "capacidad": d["stock"]["capacidad"]},
        })
    hallazgos.sort(key=lambda h: (ORDEN[h["nivel"]], h["nombre"]))
    return hallazgos


def _sugerencia(h):
    p = h["pedido"]
    if not p:
        return ""
    return f" Sugiero pedir {_kg(p['kilos'])} kg de {p['pienso']} al silo {p['silo']}."


def _kg(kilos):
    return f"{int(kilos):,}".replace(",", ".")


def detalle(h):
    """Texto y voz de una sola granja."""
    texto = f"{h['nombre']} ({ETIQUETA[h['nivel']]})"
    texto += ": " + "; ".join(h["motivos"]) + "." if h["motivos"] else ": todo al día."
    texto += _sugerencia(h)
    if h["notas"]:
        texto += " Tiempo: " + "; ".join(h["notas"]) + "."
    if any("stock" in m for m in h["motivos"]):
        texto += " Stock simulado."
    voz = f"{h['nombre']}: {ETIQUETA[h['nivel']]}" + (f", {h['motivos'][0]}." if h["motivos"] else ".")
    if h["pedido"]:
        voz += f" Sugiero {_kg(h['pedido']['kilos'])} kilos de {h['pedido']['pienso']}."
    return texto, voz


def resumen(hallazgos, maximo=3):
    """Texto y voz de todas las granjas: lo urgente primero y nada de lo que está al día."""
    pendientes = [h for h in hallazgos if h["nivel"] not in (AL_DIA, BLOQUEADA)]
    bloqueadas = [h["nombre"] for h in hallazgos if h["nivel"] == BLOQUEADA]
    if not pendientes and not bloqueadas:
        return "Todo al día: ninguna granja necesita pedido ni revisión.", "Todo al día."
    frases = []
    for h in pendientes[:maximo]:
        frases.append(f"{h['nombre']} ({ETIQUETA[h['nivel']]}): {'; '.join(h['motivos'])}.{_sugerencia(h)}")
    if len(pendientes) > maximo:
        resto = [h["nombre"] for h in pendientes[maximo:]]
        frases.append(f"Y {len(resto)} más: {', '.join(resto[:-1])} y {resto[-1]}." if len(resto) > 1 else f"Y 1 más: {resto[0]}.")
    if bloqueadas:
        frases.append(f"Sin lote activo: {', '.join(bloqueadas)}.")
    texto = " ".join(frases)
    if any("stock" in m for h in pendientes for m in h["motivos"]):
        texto += " Stock simulado."
    criticas = [h for h in pendientes if h["nivel"] == CRITICO]
    # La voz dice qué granja y por qué, no solo cuántas.
    if criticas:
        cabecera = f"{len(criticas)} crítica{'s' if len(criticas) > 1 else ''}. "
        voz = cabecera + " ".join(f"{h['nombre']}: {h['motivos'][0]}." for h in criticas[:2])
    elif pendientes:
        voz = f"{len(pendientes)} para revisar. " + " ".join(f"{h['nombre']}: {h['motivos'][0]}." for h in pendientes[:2])
    else:
        voz = f"Sin lote activo: {', '.join(bloqueadas)}."
    con_pedido = next((h for h in pendientes if h["pedido"]), None)
    if con_pedido:
        voz += f" Sugiero {_kg(con_pedido['pedido']['kilos'])} kilos de {con_pedido['pedido']['pienso']} en {con_pedido['nombre']}."
    return texto, voz
