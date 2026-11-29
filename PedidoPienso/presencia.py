"""People present on each farm, replicating the query to the Tempo clock-in system.

At Vall Companys staff clock in on Tempo terminals. We have no access to that
database, so it is replicated in the local database (brain_local) with SIMULATED DATA:

- tempo_empleados: fictional people with their job;
- tempo_terminales: each farm's clock terminals; one is the «master» (entry);
- tempo_marcajes: entries (E) and exits (S) with date and time.

«Present» is what the Tempo query would return: whoever has an ENTRY as their LAST
mark on the farm's master terminal, within the last 16 h (so night shifts count).
Marks are generated repeatably from the day and hour: morning and afternoon shifts,
night on the sow farms, and vet visits. Invented names, no real personal data.
"""
import hashlib
from datetime import datetime, timedelta

from brain_local import db

AVISO = "Datos de fichaje simulados (réplica de Tempo con personas ficticias)."
VENTANA_HORAS = 16
FORMATO = "%Y-%m-%d %H:%M:%S"

_SCHEMA = """
CREATE TABLE IF NOT EXISTS tempo_empleados (
    id INTEGER PRIMARY KEY, nombre TEXT NOT NULL, puesto TEXT NOT NULL, granja_base TEXT
);
CREATE TABLE IF NOT EXISTS tempo_terminales (
    id TEXT PRIMARY KEY, granja TEXT NOT NULL, nombre TEXT NOT NULL, maestro INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS tempo_marcajes (
    id INTEGER PRIMARY KEY AUTOINCREMENT, empleado_id INTEGER NOT NULL, terminal_id TEXT NOT NULL,
    fecha_hora TEXT NOT NULL, tipo TEXT NOT NULL CHECK (tipo IN ('E', 'S')),
    UNIQUE (empleado_id, terminal_id, fecha_hora, tipo)
);
CREATE INDEX IF NOT EXISTS ix_marcajes_terminal ON tempo_marcajes (terminal_id, fecha_hora);
"""

# Nombres ficticios. Ninguno corresponde a personal real.
_NOMBRES = [
    "Marta Ribes", "Jordi Puig", "Laura Benet", "Pau Serra", "Nuria Vidal", "Oriol Mas", "Elena Roca",
    "Marc Soler", "Anna Ferrer", "David Prat", "Clara Font", "Sergi Vila", "Irene Camps", "Albert Pons",
    "Sílvia Grau", "Toni Riera", "Gemma Costa", "Xavi Bosch", "Rosa Mir", "Joan Sala", "Paula Gil",
    "Raúl Ortega", "Lucía Moreno", "Iván Navarro", "Carmen Ruiz", "Hugo Romero", "Sara Ortiz",
    "Pol Casals", "Júlia Torrent", "Àlex Bonet", "Eva Sanz", "Martí Coll", "Noelia Pastor", "Bruno Lara",
    "Aina Rovira", "Dani Esteve", "Olga Castell", "Gerard Pla", "Inés Marín", "Quim Sole", "Teresa Vall",
]
_VETERINARIOS = ["Dra. Alba Llorens", "Dr. Enric Capdevila"]


def _conn():
    conn = db.conectar()
    conn.executescript(_SCHEMA)
    return conn


def _h(*partes):
    """Repeatable number in [0, 1) from a text."""
    return int(hashlib.md5("|".join(map(str, partes)).encode()).hexdigest()[:8], 16) / 0xFFFFFFFF


def _min(base, desde, hasta, *semilla):
    return base + timedelta(minutes=int(desde + (hasta - desde) * _h(*semilla)))


def preparar(farms):
    """Creates employees and terminals for the farms (idempotent). Returns the staff per farm."""
    conn = _conn()
    try:
        plantel, i = {}, 0
        for farm in sorted(farms, key=lambda f: f["Granja"]):
            g = farm["Granja"]
            madres = str(farm.get("TipoGranja", "")).upper() == "MADRES"
            conn.execute("INSERT OR IGNORE INTO tempo_terminales VALUES (?, ?, ?, 1)", (f"T{g}-01", g, "Fichador maestro (entrada)"))
            conn.execute("INSERT OR IGNORE INTO tempo_terminales VALUES (?, ?, ?, 0)", (f"T{g}-02", g, "Terminal de nave"))
            puestos = ["Responsable de granja", "Turno de mañana", "Turno de tarde"] + (["Turno de noche (partos)"] if madres else [])
            plantel[g] = []
            for puesto in puestos:
                emp_id = 100 + i
                nombre = _NOMBRES[i] if i < len(_NOMBRES) else f"{_NOMBRES[i % len(_NOMBRES)]} {i // len(_NOMBRES) + 1}"
                # REPLACE: so a database created earlier is corrected if the names list changes.
                conn.execute("INSERT OR REPLACE INTO tempo_empleados VALUES (?, ?, ?, ?)", (emp_id, nombre, puesto, g))
                plantel[g].append((emp_id, puesto))
                i += 1
        for j, nombre in enumerate(_VETERINARIOS):
            conn.execute("INSERT OR IGNORE INTO tempo_empleados VALUES (?, ?, 'Servicio veterinario', NULL)", (900 + j, nombre))
        conn.commit()
        return plantel
    finally:
        conn.close()


def _plan_dia(dia, plantel):
    """Planned marks for a day: (employee, farm, datetime, type)."""
    base = datetime(dia.year, dia.month, dia.day)
    marcas = []
    for g, empleados in plantel.items():
        for emp_id, puesto in empleados:
            if _h(dia, emp_id, "libra") < 0.12 and "Responsable" not in puesto:
                continue  # day off
            if "mañana" in puesto or "Responsable" in puesto:
                entra = _min(base, 6 * 60 + 30, 8 * 60 + 15, dia, emp_id, "e")
                sale = _min(base, 14 * 60, 15 * 60 + 30, dia, emp_id, "s")
            elif "tarde" in puesto:
                entra = _min(base, 14 * 60, 15 * 60, dia, emp_id, "e")
                sale = _min(base, 21 * 60 + 30, 22 * 60 + 30, dia, emp_id, "s")
            else:  # night: enters today and leaves tomorrow
                entra = _min(base, 21 * 60 + 45, 22 * 60 + 15, dia, emp_id, "e")
                sale = _min(base + timedelta(days=1), 6 * 60, 6 * 60 + 30, dia, emp_id, "s")
            marcas += [(emp_id, g, entra, "E"), (emp_id, g, sale, "S")]
    # Vet visits: each vet visits a different farm in the morning.
    granjas = sorted(plantel)
    for j, vet in enumerate((900, 901)):
        if granjas and _h(dia, vet, "visita") < 0.85:
            g = granjas[int(_h(dia, vet, "granja") * len(granjas))]
            entra = _min(base, 9 * 60 + 30, 11 * 60, dia, vet, "e")
            marcas += [(vet, g, entra, "E"), (vet, g, entra + timedelta(minutes=60 + int(90 * _h(dia, vet, "d"))), "S")]
    return marcas


def sincronizar(farms, ahora=None):
    """Simulates what the master terminal would have recorded up to `ahora` (yesterday and today)."""
    ahora = ahora or datetime.now()
    plantel = preparar(farms)
    conn = _conn()
    try:
        for dia in (ahora.date() - timedelta(days=1), ahora.date()):
            for emp_id, g, cuando, tipo in _plan_dia(dia, plantel):
                if cuando <= ahora:
                    conn.execute(
                        "INSERT OR IGNORE INTO tempo_marcajes (empleado_id, terminal_id, fecha_hora, tipo) VALUES (?, ?, ?, ?)",
                        (emp_id, f"T{g}-01", cuando.strftime(FORMATO), tipo),
                    )
        conn.commit()
    finally:
        conn.close()


# Query equivalent to Tempo's: each person's last mark on the farm's master clock;
# present if that last mark is an entry.
_CONSULTA_PRESENTES = """
SELECT e.id, e.nombre, e.puesto, t.granja, m.fecha_hora AS desde
FROM tempo_marcajes m
JOIN tempo_terminales t ON t.id = m.terminal_id AND t.maestro = 1
JOIN tempo_empleados e ON e.id = m.empleado_id
WHERE m.fecha_hora >= :desde AND m.fecha_hora <= :ahora
  AND (:granja IS NULL OR t.granja = :granja)
  AND m.fecha_hora = (
      SELECT MAX(m2.fecha_hora) FROM tempo_marcajes m2
      JOIN tempo_terminales t2 ON t2.id = m2.terminal_id AND t2.maestro = 1
      WHERE m2.empleado_id = m.empleado_id AND m2.fecha_hora <= :ahora
  )
  AND m.tipo = 'E'
ORDER BY t.granja, m.fecha_hora
"""


def presentes(farms, granja=None, ahora=None):
    """List of people present now (all farms or one)."""
    ahora = ahora or datetime.now()
    sincronizar(farms, ahora)
    conn = _conn()
    try:
        filas = conn.execute(_CONSULTA_PRESENTES, {
            "desde": (ahora - timedelta(hours=VENTANA_HORAS)).strftime(FORMATO),
            # A few seconds of margin: a mark just made by voice already counts.
            "ahora": (ahora + timedelta(seconds=5)).strftime(FORMATO), "granja": granja,
        }).fetchall()
        return [dict(f) for f in filas]
    finally:
        conn.close()


def fichar(empleado_id, granja, tipo, ahora=None):
    """Records a mark on the master terminal (for tests or a future integration)."""
    ahora = ahora or datetime.now()
    conn = _conn()
    try:
        # A mark always lands after that person's previous one (otherwise they would tie).
        ultimo = conn.execute("SELECT MAX(fecha_hora) FROM tempo_marcajes WHERE empleado_id = ?", (empleado_id,)).fetchone()[0]
        if ultimo and ahora.strftime(FORMATO) <= ultimo:
            ahora = datetime.strptime(ultimo, FORMATO) + timedelta(seconds=1)
        conn.execute(
            "INSERT OR IGNORE INTO tempo_marcajes (empleado_id, terminal_id, fecha_hora, tipo) VALUES (?, ?, ?, ?)",
            (empleado_id, f"T{granja}-01", ahora.strftime(FORMATO), tipo),
        )
        conn.commit()
    finally:
        conn.close()


def nombre_corto_puesto(puesto):
    """«Turno de noche (partos)» -> «turno de noche»; «Responsable de granja» -> «responsable»;
    «Servicio veterinario» stays the same."""
    corto = puesto.split(" (")[0]
    return "responsable" if corto.startswith("Responsable") else corto.lower()


# ---------------------------------------------------------------------------
# Watch location: who wears it and on which farm they clocked in.
# ---------------------------------------------------------------------------
# By default the watch is worn by the manager of the first farm (id 100).
# Can be changed with the RELOJ_EMPLEADO_ID environment variable or asignar_reloj().
EMPLEADO_RELOJ_POR_DEFECTO = 100

_SCHEMA_RELOJ = """
CREATE TABLE IF NOT EXISTS tempo_relojes (device_id TEXT PRIMARY KEY, empleado_id INTEGER NOT NULL);
"""


def asignar_reloj(device_id, empleado_id):
    conn = _conn()
    try:
        conn.executescript(_SCHEMA_RELOJ)
        conn.execute("INSERT OR REPLACE INTO tempo_relojes VALUES (?, ?)", (str(device_id), int(empleado_id)))
        conn.commit()
    finally:
        conn.close()


def empleado_del_reloj(device_id, farms):
    """The person wearing the watch (dict with id, name and job)."""
    import os

    preparar(farms)
    conn = _conn()
    try:
        conn.executescript(_SCHEMA_RELOJ)
        fila = conn.execute("SELECT empleado_id FROM tempo_relojes WHERE device_id = ?", (str(device_id or ""),)).fetchone()
        emp_id = fila[0] if fila else int(os.environ.get("RELOJ_EMPLEADO_ID", EMPLEADO_RELOJ_POR_DEFECTO))
        emp = conn.execute("SELECT * FROM tempo_empleados WHERE id = ?", (emp_id,)).fetchone()
        return dict(emp) if emp else None
    finally:
        conn.close()


def ubicacion(device_id, farms, ahora=None):
    """Farm where the watch wearer is, from their last mark on a master
    terminal: {"granja", "desde", "empleado"} or None if they have not clocked in."""
    if not device_id:
        return None  # no identified watch wearer, nobody to locate
    emp = empleado_del_reloj(device_id, farms)
    if not emp:
        return None
    aqui = next((p for p in presentes(farms, ahora=ahora) if p["id"] == emp["id"]), None)
    if not aqui:
        return None
    return {"granja": aqui["granja"], "desde": aqui["desde"], "empleado": emp}
