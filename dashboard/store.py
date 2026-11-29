"""Local log of the orders the agent creates, for the dashboard.

Brain does not allow listing or reading orders (only creating them), so the
dashboard can only show the ones this backend created. Brain's reply is stored
as it arrives: what is shown matches what exists in Brain.

The database path comes from DASHBOARD_DB (tests use ":memory:").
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
    """Stores a just-created order. `resultado_brain` is what create_pedido
    returns; `pedido` (optional) is the order sent, in case Brain's reply lacks
    a field. Returns True if stored."""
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


def version_pedidos():
    """Cheap fingerprint of the orders table: changes whenever an order is logged."""
    with _LOCK:
        conn = _connect()
        try:
            total, ultimo = conn.execute("SELECT COUNT(*), MAX(creado || '#' || pedido_id) FROM pedidos").fetchone()
        finally:
            conn.close()
    return f"{total}:{ultimo or ''}"


def list_pedidos(limit=100):
    """Logged orders, newest first."""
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
