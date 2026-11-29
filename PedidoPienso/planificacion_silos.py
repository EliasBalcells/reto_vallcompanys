"""Per-silo planning: level, when it empties, expected free room and what to order.

Built on the SIMULATED stock of PedidoPienso/stock.py (Brain does not give silo
levels): current kg and daily consumption split across the farm's silos. Orders
already created are already added to the stock; pending scheduled ones are added
as future deliveries at their time. Everything is an estimate and shown as such.
"""
import json
from datetime import datetime, timedelta

from PedidoPienso import programados, stock

AVISO = "Estimación con stock simulado: Brain no da el nivel real de los silos."
DIAS_PROYECCION = 14
UMBRAL_DIAS = 5          # warn if a silo empties before this
MARGEN_DIAS = 2          # order with this margin before it empties
LIBRE_EN = (3, 7)


def _entero(valor):
    try:
        return int(str(valor).strip())
    except (TypeError, ValueError):
        return None


def _pienso_por_silo(brain_api, granja, silos):
    """MADRES: the feed the program assigns to each silo. ENGORDE: the current stage's."""
    programa = brain_api["get_farm_program"](granja).get("program") or {}
    filas = [f for f in programa.get("rows") or [] if isinstance(f, dict)]
    tipo = str(programa.get("program_type") or "").upper()
    if tipo == "MADRES":
        por_silo = {str(f.get("Silo")): str(f.get("Pienso") or "") for f in filas if f.get("Silo") is not None}
        return tipo, {s: por_silo.get(s) for s in silos}
    etapas = {}
    for f in filas:
        e = _entero(f.get("Etapa"))
        if e is not None:
            etapas.setdefault(e, []).append(f)
    con_real = [e for e, fs in etapas.items() if any((f.get("Real") or 0) > 0 for f in fs)]
    actual = max(con_real) if con_real else (min(etapas) if etapas else None)
    pienso = str(etapas[actual][0].get("Pienso") or "") if actual is not None else None
    return tipo, {s: pienso for s in silos}


def _entregas_programadas(granja):
    """{silo: [{"fecha": datetime, "kilos": float, "programado": id}]} of the pending scheduled orders."""
    salida = {}
    for fila in programados.listar(estado="pendiente", granja=granja):
        cuando = datetime.strptime(fila["ejecutar"], programados.FORMATO)
        pedidos = fila["pedidos"] if isinstance(fila["pedidos"], list) else json.loads(fila["pedidos"])
        for pedido in pedidos:
            for linea in pedido.get("Lineas", []):
                for r in linea.get("LineasPienso", []):
                    try:
                        kilos = float(r.get("Kilos") or 0)
                    except (TypeError, ValueError):
                        continue
                    salida.setdefault(str(r.get("Silo")), []).append(
                        {"fecha": cuando, "kilos": kilos, "programado": fila["id"], "pienso": linea.get("Pienso")}
                    )
    return salida


def plan_granja(brain_api, granja, ahora=None, dias=DIAS_PROYECCION):
    """Plan for a farm's silos, or None if it has no silos."""
    ahora = ahora or datetime.now()
    estado = stock.estado(brain_api, granja, ahora)
    if not estado:
        return None
    n = len(estado["silos"]) or 1
    por_silo_dia = estado["consumo_dia"] / n
    tipo, piensos = _pienso_por_silo(brain_api, granja, [s["silo"] for s in estado["silos"]])
    entregas = _entregas_programadas(granja)

    silos = []
    for s in estado["silos"]:
        cap, kg = s["capacidad"], s["kg"]
        futuras = sorted(entregas.get(s["silo"], []), key=lambda e: e["fecha"])
        # Day-by-day projection: consumption goes down, scheduled deliveries go up.
        proyeccion, nivel = [], kg
        for d in range(dias + 1):
            momento = ahora + timedelta(days=d)
            if d:
                nivel = max(nivel - por_silo_dia, 0.0)
                for e in futuras:
                    if momento - timedelta(days=1) < e["fecha"] <= momento:
                        nivel = min(nivel + e["kilos"], cap)
            proyeccion.append({"fecha": momento.date().isoformat(), "kg": round(nivel, 1)})
        dias_vacio = kg / por_silo_dia if por_silo_dia else None
        # Date it empties at the current pace, counting scheduled deliveries.
        fecha_vacio = None
        if por_silo_dia:
            if futuras:
                vacio = next((p for p in proyeccion if p["kg"] <= 0), None)
                fecha_vacio = vacio["fecha"] if vacio else None
            else:
                fecha_vacio = (ahora + timedelta(days=dias_vacio)).date().isoformat()
        libre_en = {str(k): round(cap - proyeccion[min(k, dias)]["kg"], 1) for k in LIBRE_EN}

        sugerencia = None
        if por_silo_dia and not futuras and dias_vacio is not None and dias_vacio <= UMBRAL_DIAS + MARGEN_DIAS:
            pedir_antes = ahora + timedelta(days=max(dias_vacio - MARGEN_DIAS, 0))
            # It fits whatever will be free that day (some has been consumed by then).
            cabe = cap - max(kg - por_silo_dia * max(dias_vacio - MARGEN_DIAS, 0), 0)
            kilos = stock.redondear_kilos(cabe)
            if kilos >= 500:
                sugerencia = {"kilos": kilos, "pienso": piensos.get(s["silo"]),
                              "antes_de": pedir_antes.date().isoformat()}

        if dias_vacio is not None and dias_vacio <= UMBRAL_DIAS and not futuras:
            nivel_alerta = "critico" if dias_vacio <= 2 else "revisar"
        else:
            nivel_alerta = "ok"
        silos.append({
            "silo": s["silo"], "capacidad": cap, "kg": round(kg, 1), "pct": round(s["pct"], 1),
            "pienso": piensos.get(s["silo"]), "consumo_dia": round(por_silo_dia, 1),
            "dias_hasta_vacio": round(dias_vacio, 1) if dias_vacio is not None else None,
            "fecha_vacio": fecha_vacio, "libre": round(cap - kg, 1), "libre_en": libre_en,
            "entregas": [{"fecha": e["fecha"].strftime(programados.FORMATO), "kilos": e["kilos"],
                          "programado": e["programado"], "pienso": e["pienso"]} for e in futuras],
            "proyeccion": proyeccion, "sugerencia": sugerencia, "estado": nivel_alerta,
        })
    return {
        "granja": granja, "tipo": tipo, "consumo_dia": round(estado["consumo_dia"], 1),
        "total": round(estado["total"], 1), "capacidad": estado["capacidad"],
        "dias": round(estado["dias"], 1) if estado["dias"] is not None else None, "silos": silos,
    }


def plan_todas(brain_api, ahora=None):
    farms = [f for f in brain_api["get_farms"]().get("farms") or [] if f.get("Vigente") is not False]
    salida = []
    for farm in farms:
        try:
            plan = plan_granja(brain_api, farm["Granja"], ahora)
        except Exception as exc:  # a failing farm does not take down the rest
            plan = {"granja": farm["Granja"], "error": str(exc), "silos": []}
        if plan:
            plan["nombre"] = farm.get("Nombre")
            plan["localidad"] = farm.get("Localidad")
            salida.append(plan)
    return salida
