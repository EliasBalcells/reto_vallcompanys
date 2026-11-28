"""Pedidos programados: se confirman ahora y este servidor los crea a su hora.

Brain no programa pedidos ni avisa al reloj por su cuenta, así que:
- el pedido confirmado se guarda en un SQLite local con la hora de creación;
- un hilo de app.py (iniciar_planificador) revisa cada pocos segundos los vencidos;
- a su hora se vuelve a validar con validatePedido() y, si sigue siendo válido,
  se crea con createPedido(). Si no, queda «fallido» con el motivo.
El resultado se consulta por voz («¿qué pedidos tengo programados?») y en el panel.

Ruta de la base de datos: PROGRAMADOS_DB (por defecto dashboard/data/programados.sqlite3).
"""
import json
import os
import sqlite3
import threading
import time
from datetime import datetime, timedelta

_DEFAULT_DB = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "dashboard", "data", "programados.sqlite3"
)
_LOCK = threading.Lock()
FORMATO = "%Y-%m-%d %H:%M"
MAX_DIAS = 14

_SCHEMA = """
CREATE TABLE IF NOT EXISTS programados (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    creado     TEXT NOT NULL,
    ejecutar   TEXT NOT NULL,
    granja     TEXT NOT NULL,
    kilos      REAL NOT NULL,
    pedidos    TEXT NOT NULL,
    fecha_auto INTEGER NOT NULL,
    estado     TEXT NOT NULL,
    resultado  TEXT NOT NULL DEFAULT '',
    ejecutado  TEXT NOT NULL DEFAULT ''
)
"""


def _ahora():
    """Hora de España sin zona (como la que lleva el prompt del LLM)."""
    try:
        from zoneinfo import ZoneInfo

        return datetime.now(ZoneInfo("Europe/Madrid")).replace(tzinfo=None)
    except Exception:
        return datetime.now()


def _connect():
    path = os.environ.get("PROGRAMADOS_DB", _DEFAULT_DB)
    if path != ":memory:":
        os.makedirs(os.path.dirname(path), exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute(_SCHEMA)
    return conn


def _consulta(sql, args=(), escribir=False):
    with _LOCK:
        conn = _connect()
        try:
            cur = conn.execute(sql, args)
            if escribir:
                conn.commit()
                return cur
            return [dict(f) for f in cur.fetchall()]
        finally:
            conn.close()


def interpretar(texto, ahora=None):
    """«YYYY-MM-DD HH:MM» -> (datetime, None) o (None, mensaje de error)."""
    ahora = ahora or _ahora()
    try:
        momento = datetime.strptime(str(texto).strip()[:16], FORMATO)
    except ValueError:
        return None, "No entiendo cuándo quieres que lo cree. Dime el día y la hora."
    if momento <= ahora + timedelta(minutes=1):
        return None, "Esa hora ya ha pasado. ¿Cuándo quieres que lo cree?"
    if momento > ahora + timedelta(days=MAX_DIAS):
        return None, f"Solo puedo programarlo con {MAX_DIAS} días de antelación como mucho."
    return momento, None


def _kilos(pedidos):
    total = 0.0
    for p in pedidos:
        for linea in p.get("Lineas", []):
            for r in linea.get("LineasPienso", []):
                try:
                    total += float(r.get("Kilos") or 0)
                except (TypeError, ValueError):
                    pass
    return total


def programar(pedidos, ejecutar, fecha_auto):
    """Guarda pedidos ya validados para crearlos en `ejecutar`. Devuelve el id."""
    cur = _consulta(
        "INSERT INTO programados (creado, ejecutar, granja, kilos, pedidos, fecha_auto, estado) "
        "VALUES (?, ?, ?, ?, ?, ?, 'pendiente')",
        (
            _ahora().strftime(FORMATO),
            ejecutar.strftime(FORMATO),
            str(pedidos[0].get("Granja") or ""),
            _kilos(pedidos),
            json.dumps(pedidos, ensure_ascii=False),
            1 if fecha_auto else 0,
        ),
        escribir=True,
    )
    return cur.lastrowid


def listar(estado=None, granja=None, limit=50):
    sql, args = "SELECT * FROM programados WHERE 1=1", []
    if estado:
        sql += " AND estado = ?"
        args.append(estado)
    if granja:
        sql += " AND granja = ?"
        args.append(granja)
    sql += " ORDER BY ejecutar ASC, id ASC LIMIT ?"
    args.append(int(limit))
    filas = _consulta(sql, tuple(args))
    for f in filas:
        f["pedidos"] = json.loads(f["pedidos"])
    return filas


def recientes(limit=5):
    """Los últimos que ya se han resuelto (creados, fallidos o cancelados)."""
    filas = _consulta(
        "SELECT * FROM programados WHERE estado != 'pendiente' ORDER BY ejecutado DESC, id DESC LIMIT ?",
        (int(limit),),
    )
    for f in filas:
        f["pedidos"] = json.loads(f["pedidos"])
    return filas


def cancelar(programado_id):
    """True si estaba pendiente y se ha cancelado."""
    cur = _consulta(
        "UPDATE programados SET estado = 'cancelado', ejecutado = ? WHERE id = ? AND estado = 'pendiente'",
        (_ahora().strftime(FORMATO), int(programado_id)),
        escribir=True,
    )
    return cur.rowcount == 1


def _marcar(programado_id, estado, resultado):
    _consulta(
        "UPDATE programados SET estado = ?, resultado = ?, ejecutado = ? WHERE id = ?",
        (estado, resultado, _ahora().strftime(FORMATO), int(programado_id)),
        escribir=True,
    )


def _reclamar(programado_id):
    """Pasa de pendiente a ejecutando de forma atómica: nunca se crea dos veces."""
    cur = _consulta(
        "UPDATE programados SET estado = 'ejecutando' WHERE id = ? AND estado = 'pendiente'",
        (int(programado_id),),
        escribir=True,
    )
    return cur.rowcount == 1


def ejecutar_vencidos(brain_api, ahora=None, logger=None):
    """Crea los programados cuya hora ya ha llegado. Devuelve cuántos ha tratado."""
    from PedidoPienso.PedidoPiensoAgent import PedidoPiensoAgent, fecha_entrega

    ahora = ahora or _ahora()
    vencidos = _consulta(
        "SELECT * FROM programados WHERE estado = 'pendiente' AND ejecutar <= ? ORDER BY ejecutar",
        (ahora.strftime(FORMATO),),
    )
    for fila in vencidos:
        if not _reclamar(fila["id"]):
            continue
        agente = PedidoPiensoAgent({"user_text": ""}, brain_api, logger)
        try:
            pedidos = json.loads(fila["pedidos"])
            trozos = []
            for pedido in pedidos:
                if fila["fecha_auto"]:
                    # La entrega se calcula desde el momento real de creación.
                    pedido["FechaPedido"] = fecha_entrega(None, ahora=ahora) or pedido["FechaPedido"]
                resultado = agente.validatePedido(pedido)
                if not resultado["ok"]:
                    _marcar(fila["id"], "fallido", resultado.get("motivo") or "Ya no es válido.")
                    break
                ok = resultado["pedido"]
                trozos.extend(ok if isinstance(ok, list) else [ok])
            else:
                ids = []
                for trozo in trozos:
                    creado = agente.createPedido(trozo)
                    pedido_id = ((creado or {}).get("pedido") or {}).get("pedido_id")
                    if pedido_id is None:
                        raise RuntimeError("Brain no ha confirmado el pedido")
                    ids.append(str(pedido_id))
                _marcar(fila["id"], "creado", ", ".join(ids))
        except Exception as exc:
            if logger:
                logger.exception("programado %s: error al crearlo", fila["id"])
            _marcar(fila["id"], "fallido", f"Error al crearlo: {exc}")
    return len(vencidos)


def iniciar_planificador(brain_api_factory, logger=None, intervalo=20):
    """Hilo de fondo que crea los pedidos programados a su hora."""

    def bucle():
        while True:
            try:
                ejecutar_vencidos(brain_api_factory(), logger=logger)
            except Exception:
                if logger:
                    logger.exception("planificador de pedidos programados")
            time.sleep(intervalo)

    hilo = threading.Thread(target=bucle, name="pedidos-programados", daemon=True)
    hilo.start()
    return hilo
