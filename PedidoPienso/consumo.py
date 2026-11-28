"""Previsión de consumo por animal a partir de los datos reales de Brain.

Usa el lote activo (animales y fecha de entrada) y el programa (Prevista y Real
por etapa). Descuenta las bajas apuntadas en el libro sanitario. La previsión
supone el ritmo medio desde la entrada del lote: es una estimación, porque el
consumo real crece con la edad de los animales.
"""
from datetime import date, datetime

from PedidoPienso import sanidad


def _num(valor):
    try:
        return float(valor)
    except (TypeError, ValueError):
        return None


def _entero(valor):
    try:
        return int(str(valor).strip())
    except (TypeError, ValueError):
        return None


def calcular(brain_api, granja, hoy=None):
    """Dict con el consumo de la granja, o None si no hay lote activo.

    Claves: tipo, lote, animales, bajas, vivos, dias, y en ENGORDE además:
    real_total, prevista_total, kg_animal, kg_animal_dia, kg_granja_dia,
    kg_previstos_animal, pendiente_total, dias_ciclo, etapa, pendiente_etapa,
    dias_etapa, pienso_siguiente.
    """
    hoy = hoy or date.today()
    lotes = brain_api["get_farm_lots"](granja).get("lots") or []
    activo = next((l for l in lotes if isinstance(l, dict) and l.get("Estado") is True), None)
    if not activo:
        return None
    animales = _entero(activo.get("Cantidad")) or 0
    try:
        entrada = datetime.fromisoformat(str(activo.get("FechaEntrada"))[:10]).date()
        dias = max((hoy - entrada).days, 1)
    except ValueError:
        dias = None
    lote = str(activo.get("Lote") or "")
    bajas = sanidad.bajas_lote(granja, lote)
    vivos = max(animales - bajas, 0)

    programa = brain_api["get_farm_program"](granja).get("program") or {}
    tipo = str(programa.get("program_type") or "").upper()
    datos = {"tipo": tipo, "lote": lote, "animales": animales, "bajas": bajas, "vivos": vivos, "dias": dias}
    if tipo != "ENGORDE" or not vivos or not dias:
        return datos

    por_etapa = {}
    for fila in programa.get("rows") or []:
        etapa = _entero(fila.get("Etapa"))
        if etapa is None:
            continue
        info = por_etapa.setdefault(etapa, {"prevista": 0.0, "real": 0.0, "piensos": []})
        info["prevista"] = max(info["prevista"], _num(fila.get("Prevista")) or 0.0)
        info["real"] = max(info["real"], _num(fila.get("Real")) or 0.0)
        info["piensos"].append(str(fila.get("Pienso") or ""))
    if not por_etapa:
        return datos

    real_total = sum(e["real"] for e in por_etapa.values())
    prevista_total = sum(e["prevista"] for e in por_etapa.values())
    con_consumo = [n for n, e in por_etapa.items() if e["real"] > 0]
    etapa = max(con_consumo) if con_consumo else min(por_etapa)
    kg_granja_dia = real_total / dias if real_total else 0.0
    pendiente_etapa = max(por_etapa[etapa]["prevista"] - por_etapa[etapa]["real"], 0.0)
    pendiente_total = max(prevista_total - real_total, 0.0)
    siguientes = sorted(n for n in por_etapa if n > etapa)
    datos.update({
        "real_total": real_total,
        "prevista_total": prevista_total,
        "kg_animal": real_total / vivos,
        "kg_animal_dia": kg_granja_dia / vivos,
        "kg_granja_dia": kg_granja_dia,
        "kg_previstos_animal": prevista_total / vivos,
        "pendiente_total": pendiente_total,
        "dias_ciclo": round(pendiente_total / kg_granja_dia) if kg_granja_dia else None,
        "etapa": etapa,
        "pendiente_etapa": pendiente_etapa,
        "dias_etapa": round(pendiente_etapa / kg_granja_dia) if kg_granja_dia else None,
        "pienso_siguiente": por_etapa[siguientes[0]]["piensos"][0] if siguientes else None,
    })
    return datos
