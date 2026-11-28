"""Copiloto de reposición: convierte los datos de las granjas en acciones.

Entrada: lo que ya calcula `datos.resumen_granjas` (lotes, silos y etapas).
Salida: una lista ordenada por urgencia, con una etiqueta, el porqué, un pedido
sugerido (comprobado con el mismo validador que usa el agente) y el recordatorio
que se puede programar en el reloj.

Solo lee: no crea nada. El recordatorio lo crea una persona desde el panel.
El consumo por animal es un promedio (Brain no da histórico) y no se conoce el
stock actual de los silos, solo su capacidad.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from statistics import median

# --- etiquetas (de más a menos urgente) ---------------------------------------
CRITICO = "critico"
BLOQUEADA = "bloqueada"
PUEDE_AVANZAR = "puede_avanzar"
REVISAR = "revisar"
AL_DIA = "al_dia"
PRIORIDAD = {CRITICO: 0, BLOQUEADA: 1, PUEDE_AVANZAR: 2, REVISAR: 3, AL_DIA: 4}

# --- umbrales (propuesta: ajustables) -----------------------------------------
UMBRAL_CONSUMO_CRITICO = 2.0   # veces la mediana de consumo por animal y día
UMBRAL_CONSUMO_REVISAR = 1.5
MARGEN_CRITICO = 0.10          # queda un 10 % o menos hasta el máximo de la etapa
UMBRAL_LOTE_ANTIGUO = 2.0      # veces la mediana de días de los lotes activos
MINIMO_GRANJAS_COMPARABLES = 3  # con menos no hay mediana que valga

# --- reglas de pedido (regla 8 del reto) --------------------------------------
KILOS_MINIMO_PEDIDO = 5000
KILOS_MAXIMO_PEDIDO = 27000
REDONDEO_KG = 500

HORA_PEDIDO = (12, 30)   # antes del corte de las 13:00
HORA_REVISION = (10, 0)

DIAS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")
MESES = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")


# ------------------------------------------------------------------ formato
def _miles(valor):
    return f"{int(round(valor)):,}".replace(",", ".")


def _kg(valor):
    return f"{_miles(valor)} kg"


def _decimal(valor, cifras=1):
    return f"{valor:.{cifras}f}".replace(".", ",")


def _fecha_corta(fecha):
    return f"{DIAS[fecha.weekday()]} {fecha.day} {MESES[fecha.month - 1]}"


# ------------------------------------------------------------------ cálculos
def _consumo_total(granja):
    return sum((e.get("real") or 0) for e in granja.get("etapas") or [])


def _lote_unico(granja):
    lotes = granja.get("lotes") or []
    return lotes[0] if len(lotes) == 1 else None


def _consumo_por_animal_dia(granja):
    """kg por animal y día (promedio del lote activo), o None si no se puede."""
    lote = _lote_unico(granja)
    if not lote or not lote.get("animales") or not lote.get("dias"):
        return None
    total = _consumo_total(granja)
    if total <= 0:
        return None
    return total / lote["animales"] / lote["dias"]


def _mediana(valores, minimo=MINIMO_GRANJAS_COMPARABLES):
    valores = [v for v in valores if v]
    return median(valores) if len(valores) >= minimo else None


def _etapa_actual(granja):
    for etapa in granja.get("etapas") or []:
        if etapa.get("etapa") == granja.get("etapa_actual"):
            return etapa
    return None


def _etapa_siguiente(granja):
    actual = granja.get("etapa_actual")
    if actual is None:
        return None
    for etapa in granja.get("etapas") or []:
        if etapa.get("etapa") == actual + 1:
            return etapa
    return None


def proxima_hora(ahora, hora, minuto):
    """Próximo día laborable a esa hora, siempre al menos 5 minutos en el futuro."""
    limite = ahora + timedelta(minutes=5)
    candidato = ahora.replace(hour=hora, minute=minuto, second=0, microsecond=0)
    while candidato <= limite or candidato.weekday() >= 5:
        candidato = (candidato + timedelta(days=1)).replace(hour=hora, minute=minuto)
    return candidato


def _redondear_arriba(kilos):
    return int(-(-kilos // REDONDEO_KG) * REDONDEO_KG)


def _repartir_en_silos(kilos, silos):
    """Reparte `kilos` entre los silos (los más grandes primero), o None si no caben."""
    reparto, resto = [], kilos
    for silo in sorted(silos, key=lambda s: -(s.get("capacidad") or 0)):
        if resto <= 0:
            break
        cabe = int(min(resto, silo.get("capacidad") or 0))
        if cabe > 0:
            reparto.append({"silo": silo["silo"], "kilos": cabe})
            resto -= cabe
    return reparto if resto <= 0 else None


# ------------------------------------------------------------------ pedido sugerido
def _candidatos(granja, etapa, siguiente, margen_critico):
    """Pedidos posibles, del más al menos recomendable: (pienso, kilos, etapa)."""
    capacidad = sum(s.get("capacidad") or 0 for s in granja.get("silos") or [])
    tope = min(KILOS_MAXIMO_PEDIDO, capacidad)
    candidatos = []

    real = etapa.get("real") or 0
    piensos = etapa.get("piensos") or []
    if piensos:
        kilos = _redondear_arriba(max(KILOS_MINIMO_PEDIDO, (etapa.get("prevista") or 0) - real))
        kilos = min(kilos, tope)
        if etapa.get("maximo") is not None:
            kilos = min(kilos, int((etapa["maximo"] - real) // REDONDEO_KG * REDONDEO_KG))
        if kilos >= KILOS_MINIMO_PEDIDO:
            candidatos.append((piensos[0], kilos, etapa["etapa"]))

    if siguiente and siguiente.get("piensos") and etapa.get("minimo") is not None and real >= etapa["minimo"]:
        siguiente_pedido = (siguiente["piensos"][0], KILOS_MINIMO_PEDIDO, siguiente["etapa"])
        if margen_critico:  # casi en el máximo: lo sensato es pasar de etapa
            candidatos.insert(0, siguiente_pedido)
        else:
            candidatos.append(siguiente_pedido)
    return candidatos


def _pedido_sugerido(granja, etapa, siguiente, margen_critico, ahora, validar, fecha_entrega):
    lote = _lote_unico(granja)
    if not lote or not etapa:
        return None
    motivo_rechazo = None
    for pienso, kilos, etapa_num in _candidatos(granja, etapa, siguiente, margen_critico):
        reparto = _repartir_en_silos(kilos, granja.get("silos") or [])
        if not reparto:
            continue
        pedido = {
            "Granja": granja["granja"],
            "FechaPedido": fecha_entrega(None, ahora) or "",
            "LoteGranja": lote["lote"],
            "Lineas": [{
                "Pienso": pienso,
                "LineasPienso": [{"Kilos": r["kilos"], "Silo": r["silo"]} for r in reparto],
            }],
            "Observaciones": "Sugerido por el copiloto",
        }
        resultado = validar(pedido) or {}
        if resultado.get("ok"):
            entrega = _fecha_de_yyyymmdd(pedido["FechaPedido"])
            return {
                "pienso": pienso,
                "etapa": etapa_num,
                "kilos": kilos,
                "silos": reparto,
                "entrega": entrega.isoformat() if entrega else None,
                "entrega_texto": _fecha_corta(entrega) if entrega else None,
                "validado": True,
                "resumen": f"{_kg(kilos)} de {pienso} · silo " + " y ".join(r["silo"] for r in reparto),
            }
        motivo_rechazo = motivo_rechazo or resultado.get("motivo")
    return {"validado": False, "motivo": motivo_rechazo or "Ningún pedido cumple las reglas ahora mismo."}


def _fecha_de_yyyymmdd(texto):
    try:
        return datetime.strptime(texto, "%Y%m%d").date()
    except (TypeError, ValueError):
        return None


# ------------------------------------------------------------------ análisis por granja
def _analizar_granja(granja, contexto, ahora, validar, fecha_entrega):
    nombre = granja.get("nombre") or granja.get("granja")
    motivos = {CRITICO: [], BLOQUEADA: [], PUEDE_AVANZAR: [], REVISAR: []}
    detalle = []
    lote = _lote_unico(granja)
    consumo = _consumo_por_animal_dia(granja)
    mediana_consumo = contexto["consumo"]
    ratio = consumo / mediana_consumo if consumo and mediana_consumo else None
    etapa = _etapa_actual(granja)
    siguiente = _etapa_siguiente(granja)
    margen_critico = False

    if granja.get("error"):
        motivos[BLOQUEADA].append("No se han podido leer los datos de Brain")
    elif not granja.get("lotes"):
        motivos[BLOQUEADA].append("Sin lote activo")
        total = _consumo_total(granja)
        detalle.append(
            "Es una granja vigente sin lote activo: la regla 4 impide crear pedidos hasta corregirlo."
            + (f" Tiene {_kg(total)} consumidos registrados." if total else "")
        )
    elif len(granja["lotes"]) > 1:
        lotes = sorted(granja["lotes"], key=lambda l: -(l.get("dias") or 0))
        motivos[REVISAR].append(f"{len(lotes)} lotes activos")
        listado = ", ".join(f"lote {l['lote']} ({l.get('dias')} días)" for l in lotes)
        detalle.append(
            f"Hay varios lotes activos: {listado}. El agente tendrá que preguntar cuál usar; "
            f"conviene cerrar el que ya terminó (probablemente el lote {lotes[0]['lote']})."
        )

    if ratio is not None:
        if ratio >= UMBRAL_CONSUMO_CRITICO:
            motivos[CRITICO].append(f"Consumo {_decimal(ratio)} veces la mediana")
            detalle.append(
                f"Consumo de {_decimal(consumo, 3)} kg por animal y día frente a {_decimal(mediana_consumo, 3)} "
                "de mediana (promedio del lote activo)."
            )
        elif ratio >= UMBRAL_CONSUMO_REVISAR:
            motivos[REVISAR].append(f"Consumo {_decimal(ratio)} veces la mediana")

    if lote and contexto["dias"] and lote.get("dias") and lote["dias"] >= UMBRAL_LOTE_ANTIGUO * contexto["dias"]:
        motivos[REVISAR].append(f"Lote activo desde hace {lote['dias']} días")
        detalle.append(
            f"El resto de lotes activos tiene una mediana de {int(contexto['dias'])} días. "
            "Puede ser un lote que no se cerró."
        )

    if etapa and not motivos[BLOQUEADA]:
        real, maximo = etapa.get("real") or 0, etapa.get("maximo")
        if maximo and (maximo - real) / maximo <= MARGEN_CRITICO:
            margen_critico = True
            porcentaje = round(real / etapa["prevista"] * 100) if etapa.get("prevista") else None
            motivos[CRITICO].append(
                f"Etapa {etapa['etapa']} cerca del máximo" + (f" ({porcentaje} % de lo previsto)" if porcentaje else "")
            )
            detalle.append(
                f"Lleva {_kg(real)} de {_kg(etapa.get('prevista') or 0)} previstos (máximo {_kg(maximo)}): "
                f"solo caben {_kg(max(0, maximo - real))} más de ese pienso."
            )
        if siguiente and etapa.get("minimo") is not None and real >= etapa["minimo"]:
            motivos[PUEDE_AVANZAR].append(f"Ya puede pasar a la etapa {siguiente['etapa']}")
            frase = f"El mínimo para pasar de etapa ({_kg(etapa['minimo'])}) ya está alcanzado."
            if not margen_critico:  # si no, el consumo ya se ha contado arriba
                frase = f"Lleva {_kg(real)} consumidos. " + frase
            if etapa.get("prevista") and real < etapa["prevista"]:
                frase += f" Quedan {_kg(etapa['prevista'] - real)} previstos del pienso actual."
            detalle.append(frase)

    etiqueta = next((e for e in (CRITICO, BLOQUEADA, PUEDE_AVANZAR, REVISAR) if motivos[e]), AL_DIA)
    titulo = "Dentro de lo previsto"
    if etiqueta != AL_DIA:
        primero, *resto = motivos[etiqueta]
        titulo = " y ".join([primero] + [m[0].lower() + m[1:] for m in resto])
    if etiqueta == AL_DIA:
        if etapa and etapa.get("prevista"):
            detalle.append(
                f"Etapa {etapa['etapa']} al {round((etapa.get('real') or 0) / etapa['prevista'] * 100)} %. "
                f"Quedan {_kg(max(0, etapa['prevista'] - (etapa.get('real') or 0)))} previstos. Sin acciones urgentes."
            )
        else:
            detalle.append("Sin datos de consumo para comparar (programa por silo). Sin acciones urgentes.")

    pedido = None
    # Solo se propone pedido cuando la situación es accionable: con datos dudosos
    # (lote sin cerrar, varios lotes) lo primero es revisarlos.
    if etiqueta in (CRITICO, PUEDE_AVANZAR) and granja.get("tipo") == "ENGORDE":
        pedido = _pedido_sugerido(granja, etapa, siguiente, margen_critico, ahora, validar, fecha_entrega)

    return {
        "granja": granja["granja"],
        "nombre": nombre,
        "tipo": granja.get("tipo"),
        "etiqueta": etiqueta,
        "prioridad": PRIORIDAD[etiqueta],
        "titulo": titulo,
        "por_que": " ".join(detalle),
        "consumo_ratio": round(ratio, 2) if ratio else None,
        "etapa": etapa["etapa"] if etapa else None,
        "pedido": pedido,
        "recordatorio": _recordatorio(nombre, etiqueta, motivos, pedido, ratio, ahora),
        "_orden": -(ratio or 0),
    }


def _recordatorio(nombre, etiqueta, motivos, pedido, ratio, ahora):
    if etiqueta == AL_DIA:
        return None
    if pedido and pedido.get("validado"):
        if etiqueta == PUEDE_AVANZAR:
            texto = f"Pedir pienso {nombre}: {pedido['kilos']} kg {pedido['pienso']}"
        else:
            texto = f"{nombre}: " + (f"consumo {_decimal(ratio)}x. " if ratio and ratio >= UMBRAL_CONSUMO_CRITICO else "") \
                + f"Pedir {pedido['pienso']}"
        cuando = proxima_hora(ahora, *HORA_PEDIDO)
    else:
        corto = {
            BLOQUEADA: "revisar datos y lote",
            CRITICO: f"consumo {_decimal(ratio)}x. Revisar" if ratio else "etapa al limite. Revisar",
            REVISAR: "revisar lotes",
        }.get(etiqueta, "revisar")
        texto = f"{nombre}: {corto}"
        cuando = proxima_hora(ahora, *HORA_REVISION)
    return {
        "texto": texto,
        "scheduled_at": cuando.strftime("%Y-%m-%d %H:%M"),
        "cuando_texto": f"{_fecha_corta(cuando)} a las {cuando.strftime('%H:%M')}",
        "tono": "tono1",
    }


# ------------------------------------------------------------------ API pública
def analizar(granjas, ahora=None, validar=None, fecha_entrega=None):
    """Hallazgos ordenados por urgencia.

    `granjas`: salida de `datos.resumen_granjas`. `validar(pedido)` debe devolver
    un dict con `ok` (el `validatePedido` del agente). `fecha_entrega(texto, ahora)`
    devuelve YYYYMMDD (el del agente).
    """
    ahora = ahora or datetime.now()
    validar = validar or (lambda pedido: {"ok": True})
    fecha_entrega = fecha_entrega or (lambda texto, momento: "")

    contexto = {
        "consumo": _mediana([_consumo_por_animal_dia(g) for g in granjas]),
        "dias": _mediana([(_lote_unico(g) or {}).get("dias") for g in granjas]),
    }
    with ThreadPoolExecutor(max_workers=4) as pool:  # validar un pedido consulta a Brain
        hallazgos = list(pool.map(lambda g: _analizar_granja(g, contexto, ahora, validar, fecha_entrega), granjas))
    hallazgos.sort(key=lambda h: (h["prioridad"], h["_orden"], h["nombre"]))
    for hallazgo in hallazgos:
        del hallazgo["_orden"]
    return hallazgos
