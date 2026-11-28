"""Registro local de los pedidos que crea el agente, para el dashboard.

Brain no permite listar ni leer pedidos (solo crearlos), así que el dashboard
solo puede enseñar los que este backend ha creado. Se guarda la respuesta de
Brain tal cual llega: lo que se ve coincide con lo que existe en Brain.

La ruta de la base de datos sale de DASHBOARD_DB (los tests usan ":memory:").
"""
import json
import os
import sqlite3
import threading
from datetime import datetime

_DEFAULT_DB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "pedidos.sqlite3")
_LOCK = threading.Lock()

_SCHEMA = """
CREATE TABLE IF NOT EXISTS pedidos (
    pedido_id     INTEGER PRIMARY KEY,
    creado        TEXT NOT NULL,
    granja        TEXT NOT NULL,
    fecha_pedido  TEXT,
    lote_granja   TEXT,
    observaciones TEXT,
    kilos_totales REAL,
    lineas        TEXT NOT NULL
)
"""


def _db_path():
    return os.environ.get("DASHBOARD_DB", _DEFAULT_DB)


def _connect():
    path = _db_path()
    if path != ":memory:":
        os.makedirs(os.path.dirname(path), exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute(_SCHEMA)
    return conn


def record_pedido(resultado_brain, pedido=None):
    """Guarda un pedido recién creado. `resultado_brain` es lo que devuelve
    create_pedido; `pedido` (opcional) es el pedido enviado, por si a la
    respuesta de Brain le falta algún campo. Devuelve True si lo guarda."""
    info = (resultado_brain or {}).get("pedido") or {}
    pedido_id = info.get("pedido_id")
    if pedido_id is None:
        return False
    pedido = pedido or {}
    lineas = info.get("lineas")
    if not lineas:
        lineas = [
            {"pienso": l.get("Pienso"), "kilos": r.get("Kilos"), "silo": r.get("Silo")}
            for l in pedido.get("Lineas", [])
            for r in l.get("LineasPienso", [])
        ]
    lineas = [
        {"pienso": str(l.get("pienso") or ""), "kilos": float(l.get("kilos") or 0), "silo": str(l.get("silo") or "")}
        for l in lineas
    ]
    kilos = info.get("kilos_totales")
    if kilos is None:
        kilos = sum(l["kilos"] for l in lineas)
    fila = (
        int(pedido_id),
        datetime.now().isoformat(timespec="seconds"),
        str(info.get("granja") or pedido.get("Granja") or ""),
        str(info.get("fecha_pedido") or pedido.get("FechaPedido") or ""),
        str(info.get("lote_granja") or pedido.get("LoteGranja") or ""),
        str(info.get("observaciones") or pedido.get("Observaciones") or ""),
        float(kilos),
        json.dumps(lineas, ensure_ascii=False),
    )
    with _LOCK:
        conn = _connect()
        try:
            conn.execute("INSERT OR REPLACE INTO pedidos VALUES (?, ?, ?, ?, ?, ?, ?, ?)", fila)
            conn.commit()
        finally:
            conn.close()
    return True


def list_pedidos(limit=100):
    """Pedidos registrados, del más reciente al más antiguo."""
    with _LOCK:
        conn = _connect()
        try:
            filas = conn.execute(
                "SELECT * FROM pedidos ORDER BY creado DESC, pedido_id DESC LIMIT ?", (int(limit),)
            ).fetchall()
        finally:
            conn.close()
    pedidos = []
    for f in filas:
        p = dict(f)
        p["lineas"] = json.loads(p["lineas"])
        pedidos.append(p)
    return pedidos
