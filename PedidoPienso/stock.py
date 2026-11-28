"""Stock de silos SIMULADO (datos inventados, permitidos por el comunicado oficial).

Brain no da el nivel de los silos, así que se inventa en la base local
(brain_local): cada silo arranca con un nivel repetible (según granja y silo) y
baja cada día según los animales vivos. Al crear un pedido en Brain, y solo si
Brain lo acepta, se apunta la entrega aquí (escritura doble, Brain primero).
Todo lo que sale de este módulo es una estimación y así se dice al usuario.
"""
import hashlib
import math
from datetime import datetime

from brain_local import db
from PedidoPienso import consumo

# Consumo diario simulado por animal vivo.
KG_ANIMAL_DIA = {"ENGORDE": 2.4, "MADRES": 3.0}
NIVEL_MINIMO, NIVEL_MAXIMO = 0.05, 0.90  # nivel inicial inventado, sobre la capacidad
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
    """Fracción de llenado repetible, sin azar: la misma en cada arranque."""
    u = int(hashlib.md5(f"{granja}-{silo}".encode()).hexdigest()[:6], 16) / 0xFFFFFF
    # u al cubo: pocos silos llenos y varios a medias, como en una granja real.
    return NIVEL_MINIMO + (NIVEL_MAXIMO - NIVEL_MINIMO) * u ** 3


def _consumo_dia(datos):
    if not datos:
        return 0.0
    return datos["vivos"] * KG_ANIMAL_DIA.get(datos["tipo"], KG_ANIMAL_DIA["ENGORDE"])


def _dias(desde, ahora):
    return max((ahora - datetime.strptime(desde, FORMATO)).total_seconds() / 86400.0, 0.0)


def estado(brain_api, granja, ahora=None):
    """Niveles actuales de los silos de una granja, o None si no tiene silos.

    {"consumo_dia", "silos": [{"silo", "capacidad", "kg", "pct"}], "total", "capacidad", "dias"}
    ("dias" es None si no hay consumo, p. ej. sin lote activo).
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
    """Suma al silo los kilos de un pedido ya creado en Brain (sin pasar de su capacidad)."""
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
    """Kilos hacia abajo en múltiplos de ``paso``: los pedidos se piden en cifras redondas."""
    return int(math.floor(kilos / paso) * paso)
