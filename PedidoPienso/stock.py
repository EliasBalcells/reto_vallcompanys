"""SIMULATED silo stock (invented data, allowed by the official notice).

Brain does not give silo levels, so they are invented in the local database
(brain_local): each silo starts at a repeatable level (by farm and silo) and goes
down every day with the living animals. When an order is created in Brain, and
only if Brain accepts it, the delivery is recorded here (double write, Brain first).
Everything this module outputs is an estimate and the user is told so.
"""
import hashlib
import math
from datetime import datetime

from brain_local import db
from PedidoPienso import consumo

# Simulated daily consumption per living animal.
KG_ANIMAL_DIA = {"ENGORDE": 2.4, "MADRES": 3.0}
NIVEL_MINIMO, NIVEL_MAXIMO = 0.05, 0.90  # invented initial level, as a fraction of capacity
FORMATO = "%Y-%m-%d %H:%M:%S"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS stock_silos (
    granja TEXT, silo TEXT, kg REAL, actualizado TEXT, PRIMARY KEY (granja, silo)
);
"""


def _conn():
    conn = db.conectar()
    conn.executescript(_SCHEMA)
    return conn


def _nivel_inicial(granja, silo):
    """Repeatable fill fraction, no randomness: the same on every start."""
    u = int(hashlib.md5(f"{granja}-{silo}".encode()).hexdigest()[:6], 16) / 0xFFFFFF
    # u cubed: few full silos and several half-empty, as on a real farm.
    return NIVEL_MINIMO + (NIVEL_MAXIMO - NIVEL_MINIMO) * u ** 3


def _consumo_dia(datos):
    if not datos:
        return 0.0
    return datos["vivos"] * KG_ANIMAL_DIA.get(datos["tipo"], KG_ANIMAL_DIA["ENGORDE"])


def _dias(desde, ahora):
    return max((ahora - datetime.strptime(desde, FORMATO)).total_seconds() / 86400.0, 0.0)


def estado(brain_api, granja, ahora=None):
    """Current silo levels of a farm, or None if it has no silos.

    {"consumo_dia", "silos": [{"silo", "capacidad", "kg", "pct"}], "total", "capacidad", "dias"}
    ("dias" is None if there is no consumption, e.g. no active lot).
    """
    ahora = ahora or datetime.now()
    silos = brain_api["get_farm_silos"](granja).get("silos") or []
    if not silos:
        return None
    consumo_dia = _consumo_dia(consumo.calcular(brain_api, granja))
    por_silo = consumo_dia / len(silos)
    conn = _conn()
    try:
        guardados = {f["silo"]: f for f in conn.execute("SELECT * FROM stock_silos WHERE granja = ?", (granja,))}
        niveles = []
        for s in silos:
            codigo, capacidad = str(s["Silo"]), float(s["Capacidad"])
            fila = guardados.get(codigo)
            if fila is None:
                kg = round(capacidad * _nivel_inicial(granja, codigo), 1)
                conn.execute("INSERT INTO stock_silos VALUES (?, ?, ?, ?)", (granja, codigo, kg, ahora.strftime(FORMATO)))
                actual = kg
            else:
                actual = max(fila["kg"] - por_silo * _dias(fila["actualizado"], ahora), 0.0)
            niveles.append({"silo": codigo, "capacidad": capacidad, "kg": actual, "pct": 100.0 * actual / capacidad})
        conn.commit()
    finally:
        conn.close()
    total = sum(n["kg"] for n in niveles)
    return {
        "consumo_dia": consumo_dia,
        "silos": niveles,
        "total": total,
        "capacidad": sum(n["capacidad"] for n in niveles),
        "dias": total / consumo_dia if consumo_dia else None,
    }


def registrar_entrega(brain_api, granja, silo, kilos, ahora=None):
    """Adds to the silo the kilos of an order already created in Brain (up to its capacity)."""
    ahora = ahora or datetime.now()
    actual = estado(brain_api, granja, ahora)
    nivel = next((n for n in (actual or {}).get("silos", []) if n["silo"] == str(silo)), None)
    if nivel is None:
        return False
    nuevo = min(nivel["kg"] + float(kilos), nivel["capacidad"])
    conn = _conn()
    try:
        conn.execute(
            "UPDATE stock_silos SET kg = ?, actualizado = ? WHERE granja = ? AND silo = ?",
            (nuevo, ahora.strftime(FORMATO), granja, nivel["silo"]),
        )
        conn.commit()
    finally:
        conn.close()
    return True


def redondear_kilos(kilos, paso=500):
    """Kilos rounded down to multiples of ``paso``: orders are placed in round figures."""
    return int(math.floor(kilos / paso) * paso)
