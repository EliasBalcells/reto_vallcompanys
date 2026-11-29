"""Messages from the farmer to other workers (SIMULATED).

There is no real channel to other watches or phones: Brain only accepts our watch.
Messages are stored in the local database (brain_local) and the recipients are the
fictional people of the Tempo replica (PedidoPienso/presencia.py):

- if the recipient is present (last clock mark = entry), it is delivered at once;
- otherwise it stays pending and is delivered when they clock in.
"""
import re
from datetime import datetime

from brain_local import db
from PedidoPienso import presencia
from PedidoPienso.matching import normalize

AVISO = "Mensajería simulada: se guarda en la base local y se entrega al fichar (Tempo simulado)."
REMITENTE = "Reloj del granjero"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS mensajes (
    id INTEGER PRIMARY KEY AUTOINCREMENT, creado TEXT NOT NULL, remitente TEXT NOT NULL,
    destinatario_id INTEGER NOT NULL, destinatario TEXT NOT NULL, granja TEXT, texto TEXT NOT NULL,
    estado TEXT NOT NULL, entregado TEXT, via TEXT
);
"""


def _conn():
    conn = db.conectar()
    conn.executescript(_SCHEMA)
    return conn


def _empleados(farms):
    presencia.preparar(farms)
    conn = _conn()
    try:
        return [dict(f) for f in conn.execute("SELECT * FROM tempo_empleados ORDER BY id")]
    finally:
        conn.close()


_TRATAMIENTOS = {"dr", "dra", "doctor", "doctora", "sr", "sra", "senor", "senora",
                 "a", "al", "la", "el", "de", "del", "los", "las"}


def _tokens(texto):
    return [t for t in normalize(texto).split() if t not in _TRATAMIENTOS]


def buscar_persona(texto, farms):
    """Employees whose name matches what was said («Marta», «Marta Ribes», «la doctora Llorens»)."""
    buscados = _tokens(texto)
    if not buscados:
        return []
    encajan = []
    for e in _empleados(farms):
        nombre = _tokens(e["nombre"])
        if all(t in nombre for t in buscados):
            encajan.append(e)
    return encajan


def destinatarios(farms, para="", rol="", granja=None, ahora=None):
    """Resolves who the message is for. Returns (list of employees, clarification or None).

    rol: «presente» (whoever is on the farm), «responsable», «veterinario» or empty (by name).
    """
    ahora = ahora or datetime.now()
    rol = normalize(rol)
    if "veterinari" in rol or "veterinari" in normalize(para):
        vets = [e for e in _empleados(farms) if "veterinario" in e["puesto"].lower()]
        presentes = {p["id"] for p in presencia.presentes(farms, ahora=ahora)}
        ahora_mismo = [v for v in vets if v["id"] in presentes]
        return (ahora_mismo or vets[:1]), None
    if rol.startswith("responsable"):
        if not granja:
            return [], "¿De qué granja es el responsable?"
        resp = [e for e in _empleados(farms) if e["granja_base"] == granja and e["puesto"].startswith("Responsable")]
        return resp, None if resp else "Esa granja no tiene responsable en el sistema de fichajes."
    if rol.startswith("presente") or (not para and granja):
        if not granja:
            return [], "¿A qué granja?"
        gente = presencia.presentes(farms, granja, ahora)
        if gente:
            return [dict(id=p["id"], nombre=p["nombre"], puesto=p["puesto"], granja_base=p["granja"]) for p in gente], None
        # Nobody clocked in: to the manager, who will see it on arrival.
        return destinatarios(farms, rol="responsable", granja=granja, ahora=ahora)
    if not para:
        return [], "¿A quién se lo envío?"
    encajan = buscar_persona(para, farms)
    if granja and len(encajan) > 1:
        encajan = [e for e in encajan if e["granja_base"] == granja] or encajan
    if not encajan:
        return [], f"No encuentro a «{para}» en el personal. ¿Me dices nombre y apellido?"
    if len(encajan) > 1:
        nombres = ", ".join(e["nombre"] for e in encajan[:4])
        return [], f"Hay varias personas que encajan: {nombres}. ¿A cuál?"
    return encajan, None


def enviar(farms, destinatarios_, texto, granja=None, ahora=None):
    """Stores the message for each recipient and delivers it if already present."""
    ahora = ahora or datetime.now()
    presentes = {p["id"]: p for p in presencia.presentes(farms, ahora=ahora)}
    salida = []
    conn = _conn()
    try:
        for e in destinatarios_:
            esta = presentes.get(e["id"])
            estado = "entregado" if esta else "pendiente"
            granja_msj = granja or (esta or {}).get("granja") or e.get("granja_base")
            cur = conn.execute(
                "INSERT INTO mensajes (creado, remitente, destinatario_id, destinatario, granja, texto, estado, entregado, via)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (ahora.strftime(presencia.FORMATO), REMITENTE, e["id"], e["nombre"], granja_msj, texto, estado,
                 ahora.strftime(presencia.FORMATO) if esta else None, "presente" if esta else None),
            )
            salida.append({"id": cur.lastrowid, "destinatario": e["nombre"], "estado": estado,
                           "granja": granja_msj, "desde": (esta or {}).get("desde")})
        conn.commit()
    finally:
        conn.close()
    return salida


def entregar_pendientes(farms, ahora=None):
    """Delivers the pending ones whose recipient clocked in after it was sent."""
    ahora = ahora or datetime.now()
    presencia.sincronizar(farms, ahora)
    conn = _conn()
    try:
        pendientes = conn.execute("SELECT * FROM mensajes WHERE estado = 'pendiente'").fetchall()
        for m in pendientes:
            entrada = conn.execute(
                "SELECT MIN(m.fecha_hora) FROM tempo_marcajes m JOIN tempo_terminales t ON t.id = m.terminal_id AND t.maestro = 1"
                " WHERE m.empleado_id = ? AND m.tipo = 'E' AND m.fecha_hora >= ? AND m.fecha_hora <= ?",
                (m["destinatario_id"], m["creado"], ahora.strftime(presencia.FORMATO)),
            ).fetchone()[0]
            if entrada:
                conn.execute("UPDATE mensajes SET estado = 'entregado', entregado = ?, via = 'al fichar' WHERE id = ?",
                             (entrada, m["id"]))
        conn.commit()
    finally:
        conn.close()


def listar(farms, limite=30, ahora=None):
    entregar_pendientes(farms, ahora)
    conn = _conn()
    try:
        return [dict(f) for f in conn.execute("SELECT * FROM mensajes ORDER BY creado DESC, id DESC LIMIT ?", (limite,))]
    finally:
        conn.close()


def ultimo_a(farms, para, ahora=None):
    """Last message sent to a person (for «¿ha recibido Marta el mensaje?»)."""
    encajan = buscar_persona(para, farms)
    if len(encajan) != 1:
        return None, encajan
    entregar_pendientes(farms, ahora)
    conn = _conn()
    try:
        fila = conn.execute("SELECT * FROM mensajes WHERE destinatario_id = ? ORDER BY creado DESC, id DESC LIMIT 1",
                            (encajan[0]["id"],)).fetchone()
        return (dict(fila) if fila else None), encajan
    finally:
        conn.close()


def version():
    """Cheap fingerprint of the messages (sent or delivered): the panel reloads when it changes."""
    conn = _conn()
    try:
        total, ultimo, entregados = conn.execute(
            "SELECT COUNT(*), MAX(id), SUM(estado = 'entregado') FROM mensajes").fetchone()
    finally:
        conn.close()
    return f"{total}:{ultimo or 0}:{entregados or 0}"


def limpiar_texto(texto):
    """Strips quotes and the leading «que»: «que revise el silo 2» -> «revise el silo 2»."""
    t = str(texto or "").strip().strip("«»\"'").strip()
    return re.sub(r"^(que|de que)\s+", "", t, flags=re.IGNORECASE)
