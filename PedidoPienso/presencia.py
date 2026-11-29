"""Personas presentes en cada granja, replicando la consulta al sistema de fichaje Tempo.

En Vall Companys el personal ficha en terminales Tempo. Aquí no tenemos acceso a esa
base, así que se replica en la base local (brain_local) con DATOS SIMULADOS:

- tempo_empleados: personas ficticias con su puesto;
- tempo_terminales: los fichadores de cada granja; uno es el «maestro» (entrada);
- tempo_marcajes: entradas (E) y salidas (S) con fecha y hora.

«Presentes» es lo que devolvería la consulta a Tempo: quien tiene como ÚLTIMO
marcaje en el fichador maestro de la granja una ENTRADA, en las últimas 16 h
(así cuenta el turno de noche). Los marcajes se generan de forma repetible según
el día y la hora: turnos de mañana y tarde, noche en las granjas de madres y
visitas del veterinario. Nombres inventados, sin datos personales reales.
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
    """Número repetible en [0, 1) a partir de un texto."""
    return int(hashlib.md5("|".join(map(str, partes)).encode()).hexdigest()[:8], 16) / 0xFFFFFFFF


def _min(base, desde, hasta, *semilla):
    return base + timedelta(minutes=int(desde + (hasta - desde) * _h(*semilla)))


def preparar(farms):
    """Crea empleados y terminales de las granjas (idempotente). Devuelve el plantel por granja."""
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
                # REPLACE: así una base creada antes se corrige si cambia la lista de nombres.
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
    """Marcajes previstos de un día: (empleado, granja, fecha_hora, tipo)."""
    base = datetime(dia.year, dia.month, dia.day)
    marcas = []
    for g, empleados in plantel.items():
        for emp_id, puesto in empleados:
            if _h(dia, emp_id, "libra") < 0.12 and "Responsable" not in puesto:
                continue  # día libre
            if "mañana" in puesto or "Responsable" in puesto:
                entra = _min(base, 6 * 60 + 30, 8 * 60 + 15, dia, emp_id, "e")
                sale = _min(base, 14 * 60, 15 * 60 + 30, dia, emp_id, "s")
            elif "tarde" in puesto:
                entra = _min(base, 14 * 60, 15 * 60, dia, emp_id, "e")
                sale = _min(base, 21 * 60 + 30, 22 * 60 + 30, dia, emp_id, "s")
            else:  # noche: entra hoy y sale mañana
                entra = _min(base, 21 * 60 + 45, 22 * 60 + 15, dia, emp_id, "e")
                sale = _min(base + timedelta(days=1), 6 * 60, 6 * 60 + 30, dia, emp_id, "s")
            marcas += [(emp_id, g, entra, "E"), (emp_id, g, sale, "S")]
    # Visitas del veterinario: cada veterinario visita una granja distinta por la mañana.
    granjas = sorted(plantel)
    for j, vet in enumerate((900, 901)):
        if granjas and _h(dia, vet, "visita") < 0.85:
            g = granjas[int(_h(dia, vet, "granja") * len(granjas))]
            entra = _min(base, 9 * 60 + 30, 11 * 60, dia, vet, "e")
            marcas += [(vet, g, entra, "E"), (vet, g, entra + timedelta(minutes=60 + int(90 * _h(dia, vet, "d"))), "S")]
    return marcas


def sincronizar(farms, ahora=None):
    """Simula lo que el fichador maestro habría registrado hasta `ahora` (ayer y hoy)."""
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


# Consulta equivalente a la de Tempo: último marcaje de cada persona en el fichador
# maestro de la granja; está presente si ese último marcaje es una entrada.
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
    """Lista de personas presentes ahora (todas las granjas o una)."""
    ahora = ahora or datetime.now()
    sincronizar(farms, ahora)
    conn = _conn()
    try:
        filas = conn.execute(_CONSULTA_PRESENTES, {
            "desde": (ahora - timedelta(hours=VENTANA_HORAS)).strftime(FORMATO),
            # Margen de unos segundos: un marcaje recién hecho por voz cuenta ya.
            "ahora": (ahora + timedelta(seconds=5)).strftime(FORMATO), "granja": granja,
        }).fetchall()
        return [dict(f) for f in filas]
    finally:
        conn.close()


def fichar(empleado_id, granja, tipo, ahora=None):
    """Registra un marcaje en el fichador maestro (para pruebas o una futura integración)."""
    ahora = ahora or datetime.now()
    conn = _conn()
    try:
        # Un marcaje siempre queda después del anterior de esa persona (si no, empatarían).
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
    «Servicio veterinario» se queda igual."""
    corto = puesto.split(" (")[0]
    return "responsable" if corto.startswith("Responsable") else corto.lower()


# ---------------------------------------------------------------------------
# Ubicación del reloj: quién lo lleva y en qué granja ha fichado la entrada.
# ---------------------------------------------------------------------------
# Por defecto el reloj lo lleva la persona responsable de la primera granja (id 100).
# Se puede cambiar con la variable de entorno RELOJ_EMPLEADO_ID o con asignar_reloj().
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
    """La persona que lleva el reloj (dict con id, nombre y puesto)."""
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
    """Granja en la que está quien lleva el reloj, según su último marcaje en un
    fichador maestro: {"granja", "desde", "empleado"} o None si no ha fichado la entrada."""
    if not device_id:
        return None  # sin reloj identificado no hay a quién ubicar
    emp = empleado_del_reloj(device_id, farms)
    if not emp:
        return None
    aqui = next((p for p in presentes(farms, ahora=ahora) if p["id"] == emp["id"]), None)
    if not aqui:
        return None
    return {"granja": aqui["granja"], "desde": aqui["desde"], "empleado": emp}
