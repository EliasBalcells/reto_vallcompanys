"""Datos de las granjas para el dashboard (solo lectura de Brain).

Las lecturas pasan por la caché de common/brain_cache.py y se piden en
paralelo: las 9 granjas una detrás de otra tardan unos 8 s.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime

import requests

import config

from common.brain_cache import cached_call
from dashboard import copiloto
from PedidoPienso.PedidoPiensoAgent import (
    PedidoPiensoAgent,
    _entero,
    _etapa_actual,
    _limites_de_etapa,
    _numero,
    _texto,
    fecha_entrega,
)

TTL_SEGUNDOS = 60.0


def _leer(brain_api, nombre, *args):
    return cached_call(brain_api[nombre], TTL_SEGUNDOS, args, {})


def _dias_desde(fecha_iso):
    try:
        entrada = datetime.fromisoformat(_texto(fecha_iso)[:10]).date()
    except ValueError:
        return None
    return (date.today() - entrada).days


def _resumen_granja(brain_api, farm):
    granja = _texto(farm.get("Granja"))
    tipo = _texto(farm.get("TipoGranja")).upper()
    resumen = {
        "granja": granja,
        "nombre": _texto(farm.get("Nombre")),
        "localidad": _texto(farm.get("Localidad")).title(),
        "tipo": tipo,
        "lotes": [],
        "silos": [],
        "etapas": [],
        "etapa_actual": None,
        "error": None,
    }
    try:
        lotes = _leer(brain_api, "get_farm_lots", granja).get("lots") or []
        silos = _leer(brain_api, "get_farm_silos", granja).get("silos") or []
        programa = (_leer(brain_api, "get_farm_program", granja) or {}).get("program") or {}
    except Exception as exc:  # una granja que falla no tumba el dashboard
        resumen["error"] = str(exc)
        return resumen

    resumen["lotes"] = [
        {
            "lote": _texto(l.get("Lote")),
            "animales": l.get("Cantidad"),
            "entrada": _texto(l.get("FechaEntrada"))[:10],
            "dias": _dias_desde(l.get("FechaEntrada")),
        }
        for l in lotes
        if isinstance(l, dict) and l.get("Estado") is True
    ]
    filas = [f for f in programa.get("rows") or [] if isinstance(f, dict)]
    pienso_por_silo = {}
    if tipo == "MADRES":
        for f in filas:
            silo = _entero(f.get("Silo"))
            if silo is not None:
                pienso_por_silo[str(silo)] = _texto(f.get("Pienso"))
    resumen["silos"] = [
        {
            "silo": _texto(s.get("Silo")),
            "capacidad": _numero(s.get("Capacidad")) or 0,
            "pienso": pienso_por_silo.get(_texto(s.get("Silo"))),
        }
        for s in silos
        if isinstance(s, dict)
    ]

    if tipo == "ENGORDE":
        por_etapa = {}
        for f in filas:
            etapa = _entero(f.get("Etapa"))
            if etapa is not None:
                por_etapa.setdefault(etapa, []).append(f)
        if por_etapa:
            resumen["etapa_actual"] = _etapa_actual(por_etapa)
            for etapa in sorted(por_etapa):
                limites = _limites_de_etapa(por_etapa[etapa]) or {}
                resumen["etapas"].append(
                    {
                        "etapa": etapa,
                        "piensos": sorted({_texto(f.get("Pienso")) for f in por_etapa[etapa] if _texto(f.get("Pienso"))}),
                        "prevista": limites.get("prevista"),
                        "real": limites.get("real"),
                        "minimo": limites.get("minimo"),
                        "maximo": limites.get("maximo"),
                    }
                )
    return resumen


def resumen_granjas(brain_api):
    """Una entrada por granja vigente, con lote, silos y etapas."""
    farms = _leer(brain_api, "get_farms").get("farms") or []
    farms = [f for f in farms if isinstance(f, dict) and f.get("Vigente") is True]
    with ThreadPoolExecutor(max_workers=8) as pool:
        return list(pool.map(lambda f: _resumen_granja(brain_api, f), farms))


def _cabeceras_brain():
    return {
        "X-Brain-Participant-Token": config.BRAIN_TOKEN,
        "X-Brain-Register-Token": config.BRAIN_TOKEN,
        "X-Device-Id": config.DEVICE_ID,
    }


def crear_recordatorio(texto, scheduled_at, tono="tono1"):
    """Crea una alarma en el reloj (POST /participant_api/reminders). Devuelve el recordatorio de Brain.

    Solo se llama tras una confirmación explícita de una persona en el panel.
    """
    respuesta = requests.post(
        config.BRAIN_BASE_URL.rstrip("/") + "/participant_api/reminders",
        json={
            "device_id": config.DEVICE_ID,
            "text": texto,
            "scheduled_at": scheduled_at,
            "tone": tono,
            "metadata": {"origen": "copiloto"},
        },
        headers=_cabeceras_brain(),
        timeout=config.HTTP_TIMEOUT_SECONDS,
    )
    respuesta.raise_for_status()
    return respuesta.json().get("reminder") or {}


def recordatorios_pendientes(limite=50):
    """Alarmas pendientes de este reloj, solo lectura. Brain las lista por device_id."""
    respuesta = requests.get(
        config.BRAIN_BASE_URL.rstrip("/") + "/participant_api/reminders",
        params={"device_id": config.DEVICE_ID, "include_closed": 0, "limit": int(limite)},
        headers=_cabeceras_brain(),
        timeout=config.HTTP_TIMEOUT_SECONDS,
    )
    respuesta.raise_for_status()
    return [
        {
            "reminder_id": _texto(r.get("reminder_id")),
            "scheduled_at": _texto(r.get("scheduled_at")),
            "status": _texto(r.get("status")),
            "text": _texto(r.get("text")),
            "tone": _texto(r.get("tone")),
        }
        for r in respuesta.json().get("reminders") or []
        if isinstance(r, dict)
    ]


def recomendaciones(brain_api, ahora=None):
    """Hallazgos del copiloto con datos reales de Brain.

    Cada pedido sugerido pasa por el `validatePedido` del agente de PedidoPienso,
    así que solo se ofrecen pedidos que el propio agente aceptaría.
    """
    def validar(pedido):  # un agente por pedido: guarda estado interno y se llama desde varios hilos
        return PedidoPiensoAgent({}, brain_api).validatePedido(pedido)

    return copiloto.analizar(resumen_granjas(brain_api), ahora or datetime.now(), validar, fecha_entrega)
