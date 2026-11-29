"""Recommendations and alerts: which farm needs what today.

Joins real Brain data (lots, program, silos), the health book and the weather
with the simulated stock (PedidoPienso/stock.py). The code decides each farm's
level; the LLM only interprets the question. It never creates anything: it only
suggests an (already validated) order and the user decides whether to place it.

Two different queries over the same findings:
  alerts           what is going on in each farm (level and reason), no advice
  recommendations  what to do now, in order, with the suggested order

Levels, most to least urgent:
  critico        stock for a few days or deaths above normal
  revisar        stock to refill soon or an open health incident
  puede_avanzar  the current stage is complete and the next feed is due
  bloqueada      no active lot: cannot order
  al_dia         nothing to do
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from PedidoPienso import consumo, sanidad, stock, tiempo

CRITICO, REVISAR, AVANZAR, BLOQUEADA, AL_DIA = "critico", "revisar", "puede_avanzar", "bloqueada", "al_dia"
ORDEN = {CRITICO: 0, REVISAR: 1, AVANZAR: 2, BLOQUEADA: 3, AL_DIA: 4}
ETIQUETA = {CRITICO: "crítico", REVISAR: "revisar", AVANZAR: "puede avanzar", BLOQUEADA: "bloqueada", AL_DIA: "al día"}

DIAS_CRITICO = 3  # feed takes time to arrive: below this it is already late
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
    """One record per valid farm with everything needed to analyse it."""
    ahora = ahora or datetime.now()
    farms = [f for f in brain_api["get_farms"]().get("farms") or [] if f.get("Vigente") is not False]
    with ThreadPoolExecutor(max_workers=min(len(farms), 6) or 1) as pool:
        fichas = list(pool.map(lambda f: _datos_granja(brain_api, f, ahora), farms))
    try:
        tiempo.precargar([f["localidad"] for f in fichas])
        for ficha in fichas:
            ficha["tiempo"] = tiempo.alertas_granja(ficha["localidad"], 2) or []
    except Exception as exc:  # without network the rest of the alerts still hold
        if log:
            log("recomendaciones: tiempo no disponible: %s", exc)
    return fichas


def _motivos(d):
    """[(level, reason, action, why)] of a farm.

    The action is None for an order (computed by ``proponer``); the why explains
    the action in the recommendation («…, porque solo queda stock para 3 días»).
    """
    cons, st = d["consumo"], d["stock"]
    if not cons:
        return [(BLOQUEADA, "no tiene lote activo, no se puede pedir", None, None)]
    salida = []
    if st and st["dias"] is not None and st["dias"] <= DIAS_PRONTO:
        nivel = CRITICO if st["dias"] <= DIAS_CRITICO else REVISAR
        salida.append((nivel, f"stock para {_dias_texto(st['dias'])}", None,
                       f"solo queda stock para {_dias_texto(st['dias'])}"))
    if d["bajas"] and d["bajas"]["alerta"]:
        salida.append((CRITICO, f"bajas por encima de lo normal ({sanidad.pct(d['bajas']['pct'])} del lote)",
                       "avisa al veterinario", f"las bajas están por encima de lo normal ({sanidad.pct(d['bajas']['pct'])} del lote)"))
    if d["incidencias"]:
        n = len(d["incidencias"])
        salida.append((REVISAR, f"{n} incidencia{'s' if n > 1 else ''} sanitaria{'s' if n > 1 else ''} abierta{'s' if n > 1 else ''}",
                       "revisa los animales con el veterinario",
                       f"hay {n} incidencia{'s' if n > 1 else ''} sanitaria{'s' if n > 1 else ''} abierta{'s' if n > 1 else ''}"))
    if cons.get("pienso_siguiente") and cons.get("pendiente_etapa") == 0:
        salida.append((AVANZAR, f"etapa {cons['etapa']} completada: toca {cons['pienso_siguiente']}",
                       f"pasa al siguiente pienso, {cons['pienso_siguiente']}", f"la etapa {cons['etapa']} ya está completa"))
    return salida


def analizar(fichas, proponer=None):
    """One finding per farm, most to least urgent.

    ``proponer(ficha)`` returns an already validated suggested order (or None); it
    is only asked for farms with low stock.
    """
    hallazgos = []
    for d in fichas:
        motivos = sorted(_motivos(d), key=lambda m: ORDEN[m[0]])
        nivel = motivos[0][0] if motivos else AL_DIA
        pedido = proponer(d) if proponer and any(t.startswith("stock") for _, t, _, _ in motivos) else None
        pasos = []  # [{"accion", "razon"}] in order of urgency
        for _, texto, accion, razon in motivos:
            if texto.startswith("stock"):
                accion = (f"pide {_kg(pedido['kilos'])} kg de {pedido['pienso']} al silo {pedido['silo']}"
                          if pedido else "revisa el stock y prepara un pedido")
            if accion:
                pasos.append({"accion": accion, "razon": razon})
        st = d["stock"]
        hallazgos.append({
            "granja": d["granja"], "nombre": d["nombre"], "tipo": d["tipo"], "nivel": nivel,
            "motivos": [t for _, t, _, _ in motivos], "acciones": [p["accion"] for p in pasos], "pasos": pasos,
            "notas": [tiempo.frase_alerta(a) for a in d["tiempo"][:2]], "pedido": pedido,
            "stock": st and {"dias": st["dias"], "total": st["total"], "capacidad": st["capacidad"],
                             "consumo_dia": st["consumo_dia"]},
        })
    hallazgos.sort(key=lambda h: (ORDEN[h["nivel"]], h["nombre"]))
    return hallazgos


def _kg(kilos):
    return f"{int(kilos):,}".replace(",", ".")


def _lista(nombres):
    return nombres[0] if len(nombres) == 1 else ", ".join(nombres[:-1]) + " y " + nombres[-1]


def _simulado(hallazgos):
    return " Stock simulado." if any(m.startswith("stock") for h in hallazgos for m in h["motivos"]) else ""


# ---------------------------------------------------------------- alertas
_ESTADO = {CRITICO: "Crítico", REVISAR: "Revisar", AVANZAR: "Puede avanzar", BLOQUEADA: "Bloqueada", AL_DIA: "Al día"}


def _frase(texto):
    return texto[:1].upper() + texto[1:]


def avisos(hallazgos):
    """«¿Qué alertas hay?»: only each farm's status, most to least urgent."""
    por_nivel = {n: [h["nombre"] for h in hallazgos if h["nivel"] == n] for n in ORDEN}
    if not any(por_nivel[n] for n in (CRITICO, REVISAR, AVANZAR, BLOQUEADA)):
        return "Sin alertas: todas las granjas están al día.", "Sin alertas."
    texto = " ".join(f"{_ESTADO[n]}: {_lista(nombres)}." for n, nombres in por_nivel.items() if nombres)
    # By voice, the up-to-date ones are only counted.
    voz = " ".join(f"{_ESTADO[n]}: {_lista(nombres)}." for n, nombres in por_nivel.items() if nombres and n != AL_DIA)
    if por_nivel[AL_DIA]:
        voz += f" {len(por_nivel[AL_DIA])} al día."
    return texto, voz


def _descripcion(h, motivo):
    st = h["stock"]
    if motivo.startswith("stock") and st:
        pct = round(100 * st["total"] / st["capacidad"]) if st["capacidad"] else 0
        return (f"{_frase(motivo)}: quedan {_kg(st['total'])} de {_kg(st['capacidad'])} kg ({pct} %)"
                f" y consume unos {_kg(st['consumo_dia'])} kg al día.")
    return _frase(motivo) + "."


def aviso_granja(h):
    """«¿Qué alerta hay en X?»: the status, then each alert's description."""
    estado = ETIQUETA[h["nivel"]]
    if not h["motivos"]:
        return f"{h['nombre']}: al día. Sin alertas.", f"{h['nombre']}: al día, sin alertas."
    texto = f"{h['nombre']}: {estado}. " + " ".join(_descripcion(h, m) for m in h["motivos"])
    voz = f"{h['nombre']}: {estado}. " + " ".join(_frase(m) + "." for m in h["motivos"])
    if h["notas"]:
        texto += " Tiempo: " + "; ".join(h["notas"]) + "."
    return texto + _simulado([h]), voz


# --------------------------------------------------------- recomendaciones
def recomendaciones(hallazgos, maximo=3):
    """«¿Qué me recomiendas?»: what to do now, by urgency, and why."""
    con_accion = [h for h in hallazgos if h["pasos"]]
    if not con_accion:
        return "Nada que hacer hoy: todas las granjas están al día.", "Nada que hacer hoy."
    frases = [f"{i}. {h['nombre']}: {h['pasos'][0]['accion']}, porque {h['pasos'][0]['razon']}."
              for i, h in enumerate(con_accion[:maximo], 1)]
    if len(con_accion) > maximo:
        frases.append(f"Después: {_lista([h['nombre'] for h in con_accion[maximo:]])}.")
    voz = " ".join(f"{h['nombre']}: {h['pasos'][0]['accion']}." for h in con_accion[:2])
    return "Te recomiendo: " + " ".join(frases) + _simulado(con_accion), "Te recomiendo. " + voz


def recomendacion_granja(h):
    """What to do on one farm, each action with its why."""
    if not h["pasos"]:
        return f"{h['nombre']}: nada que hacer, está al día.", f"{h['nombre']}: nada que hacer."
    texto = f"{h['nombre']}: " + " ".join(f"{p['accion']}, porque {p['razon']}." for p in h["pasos"])
    voz = f"{h['nombre']}: {h['pasos'][0]['accion']}, porque {h['pasos'][0]['razon']}."
    return texto + _simulado([h]), voz
