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
    """[(nivel, motivo, acción, razón)] de una granja.

    La acción es None si es un pedido (lo calcula ``proponer``); la razón explica
    la acción en la recomendación («…, porque solo queda stock para 3 días»).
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
    """Hallazgo por granja, de más a menos urgente.

    ``proponer(ficha)`` devuelve un pedido sugerido ya validado (o None); solo se
    pide para granjas con el stock bajo.
    """
    hallazgos = []
    for d in fichas:
        motivos = sorted(_motivos(d), key=lambda m: ORDEN[m[0]])
        nivel = motivos[0][0] if motivos else AL_DIA
        pedido = proponer(d) if proponer and any(t.startswith("stock") for _, t, _, _ in motivos) else None
        pasos = []  # [{"accion", "razon"}] en orden de urgencia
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
    """«¿Qué alertas hay?»: solo el estado de cada granja, de más a menos urgente."""
    por_nivel = {n: [h["nombre"] for h in hallazgos if h["nivel"] == n] for n in ORDEN}
    if not any(por_nivel[n] for n in (CRITICO, REVISAR, AVANZAR, BLOQUEADA)):
        return "Sin alertas: todas las granjas están al día.", "Sin alertas."
    texto = " ".join(f"{_ESTADO[n]}: {_lista(nombres)}." for n, nombres in por_nivel.items() if nombres)
    # En voz, las que están al día solo se cuentan.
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
    """«¿Qué alerta hay en X?»: el estado y después la descripción de cada alerta."""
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
    """«¿Qué me recomiendas?»: qué hacer ahora, por orden de urgencia, y por qué."""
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
    """Qué hacer en una granja, cada acción con su porqué."""
    if not h["pasos"]:
        return f"{h['nombre']}: nada que hacer, está al día.", f"{h['nombre']}: nada que hacer."
    texto = f"{h['nombre']}: " + " ".join(f"{p['accion']}, porque {p['razon']}." for p in h["pasos"])
    voz = f"{h['nombre']}: {h['pasos'][0]['accion']}, porque {h['pasos'][0]['razon']}."
    return texto + _simulado([h]), voz
