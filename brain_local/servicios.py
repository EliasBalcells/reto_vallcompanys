"""Réplica local de las escrituras de la API de Brain (pedidos y recordatorios).

Con BRAIN_FUENTE=local, app.py usa estas funciones en lugar de las de Brain, con la
misma firma y la misma forma de respuesta. Los datos se guardan en la base local de
brain_local. Útil mientras Brain esté caído; el reloj real sigue necesitando Brain
(audio, voz y elección de agente).
"""
import json
from datetime import datetime

from brain_local import db

ID_PEDIDO_INICIAL = 10000  # lejos de los ids reales de Brain y de los de la demo (5000+)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS pedidos_local (
    pedido_id INTEGER PRIMARY KEY, creado TEXT, granja TEXT, fecha_pedido TEXT, lote_granja TEXT,
    observaciones TEXT, kilos_totales REAL, lineas TEXT, metadata TEXT
);
CREATE TABLE IF NOT EXISTS recordatorios_local (
    reminder_id INTEGER PRIMARY KEY AUTOINCREMENT, device_id TEXT, text TEXT, scheduled_at TEXT,
    tone TEXT, status TEXT, created_at TEXT, cancelled_at TEXT, metadata TEXT
);
"""


def _conn():
    conn = db.conectar()
    conn.executescript(_SCHEMA)
    columnas = {c[1] for c in conn.execute("PRAGMA table_info(recordatorios_local)")}
    if "shown_at" not in columnas:  # tables created before the watch endpoints existed
        conn.execute("ALTER TABLE recordatorios_local ADD COLUMN shown_at TEXT")
    return conn


def _ahora():
    return datetime.now().isoformat(timespec="seconds")


def create_pedido(granja, fecha_pedido, lote_granja, lines, metadata=None, observaciones=""):
    lineas = [{"pienso": str(l["pienso"]), "kilos": float(l["kilos"]), "silo": l["silo"]} for l in lines]
    conn = _conn()
    try:
        ultimo = conn.execute("SELECT MAX(pedido_id) FROM pedidos_local").fetchone()[0]
        pedido_id = max(int(ultimo or 0) + 1, ID_PEDIDO_INICIAL)
        total = sum(l["kilos"] for l in lineas)
        conn.execute(
            "INSERT INTO pedidos_local VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (pedido_id, _ahora(), str(granja), str(fecha_pedido), str(lote_granja), observaciones or "",
             total, json.dumps(lineas, ensure_ascii=False), json.dumps(metadata or {}, ensure_ascii=False)),
        )
        conn.commit()
    finally:
        conn.close()
    return {"pedido": {"pedido_id": pedido_id, "granja": str(granja), "fecha_pedido": str(fecha_pedido),
                       "lote_granja": str(lote_granja), "observaciones": observaciones or "",
                       "kilos_totales": total, "lineas": lineas}}


def _recordatorio(fila):
    return {
        "reminder_id": str(fila["reminder_id"]), "device_id": fila["device_id"], "text": fila["text"] or "",
        "scheduled_at": fila["scheduled_at"], "tone": fila["tone"], "status": fila["status"],
        "shown_at": fila["shown_at"], "dismissed_at": fila["cancelled_at"],
    }


def crear_api_recordatorios(device_id):
    """list_reminders / create_reminder / cancel_reminder para un reloj, como en app.py."""

    def list_reminders(include_closed=False, limit=10):
        conn = _conn()
        try:
            sql = "SELECT * FROM recordatorios_local WHERE device_id = ?"
            if not include_closed:
                sql += " AND status = 'pending'"
            filas = conn.execute(sql + " ORDER BY scheduled_at LIMIT ?", (device_id, int(limit))).fetchall()
        finally:
            conn.close()
        items = [_recordatorio(f) for f in filas]
        return {"count": len(items), "device_id": device_id, "reminders": items}

    def create_reminder(text, scheduled_at, tone="tono1", metadata=None):
        conn = _conn()
        try:
            cur = conn.execute(
                "INSERT INTO recordatorios_local (device_id, text, scheduled_at, tone, status, created_at, metadata)"
                " VALUES (?, ?, ?, ?, 'pending', ?, ?)",
                (device_id, text or "", str(scheduled_at).replace(" ", "T"), tone or "tono1", _ahora(),
                 json.dumps(metadata or {}, ensure_ascii=False)),
            )
            conn.commit()
            fila = conn.execute("SELECT * FROM recordatorios_local WHERE reminder_id = ?", (cur.lastrowid,)).fetchone()
        finally:
            conn.close()
        return {"reminder": _recordatorio(fila)}

    def cancel_reminder(reminder_id):
        conn = _conn()
        try:
            cur = conn.execute(
                "UPDATE recordatorios_local SET status = 'cancelled', cancelled_at = ?"
                " WHERE reminder_id = ? AND device_id = ? AND status = 'pending'",
                (_ahora(), int(reminder_id), device_id),
            )
            conn.commit()
            if cur.rowcount != 1:
                raise LookupError(f"Recordatorio {reminder_id} no encontrado o ya cerrado")
            fila = conn.execute("SELECT * FROM recordatorios_local WHERE reminder_id = ?", (int(reminder_id),)).fetchone()
        finally:
            conn.close()
        return {"reminder": _recordatorio(fila)}

    return {"list_reminders": list_reminders, "create_reminder": create_reminder, "cancel_reminder": cancel_reminder}


def recordatorio_vencido(device_id, ahora=None):
    """Oldest pending reminder already due for this watch (what /watch/reminders/pending returns)."""
    ahora = (ahora or datetime.now()).isoformat(timespec="seconds")
    conn = _conn()
    try:
        fila = conn.execute(
            "SELECT * FROM recordatorios_local WHERE device_id = ? AND status = 'pending' AND scheduled_at <= ?"
            " ORDER BY scheduled_at LIMIT 1",
            (device_id, ahora),
        ).fetchone()
    finally:
        conn.close()
    return _recordatorio(fila) if fila else None


def marcar_recordatorio(device_id, reminder_id, accion):
    """accion "shown" stamps shown_at; "dismiss" closes the reminder. True if it existed."""
    try:
        rid = int(reminder_id)
    except (TypeError, ValueError):
        return False
    if accion == "shown":
        sql = "UPDATE recordatorios_local SET shown_at = COALESCE(shown_at, ?) WHERE reminder_id = ? AND device_id = ?"
    else:
        sql = ("UPDATE recordatorios_local SET status = 'dismissed', cancelled_at = ?"
               " WHERE reminder_id = ? AND device_id = ? AND status = 'pending'")
    conn = _conn()
    try:
        cur = conn.execute(sql, (_ahora(), rid, device_id))
        conn.commit()
        return cur.rowcount == 1
    finally:
        conn.close()
