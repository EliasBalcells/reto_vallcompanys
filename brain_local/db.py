"""SQLite database with Brain's copy and reads with the same shape.

The database is built from the JSON in brain_local/dump/ the first time it is
used (or with `python -m brain_local.db`). Path: BRAIN_LOCAL_DB or
brain_local/brain_local.sqlite3 (outside git: regenerated from the dump).
"""
import glob
import json
import os
import sqlite3
import threading

_DIR = os.path.dirname(os.path.abspath(__file__))
DUMP = os.path.join(_DIR, "dump")
_DEFAULT_DB = os.path.join(_DIR, "brain_local.sqlite3")
_LOCK = threading.Lock()

_SCHEMA = """
CREATE TABLE IF NOT EXISTS granjas (
    granja TEXT PRIMARY KEY, nombre TEXT, localidad TEXT, tipo TEXT, vigente INTEGER
);
CREATE TABLE IF NOT EXISTS lotes (
    granja TEXT, lote TEXT, activo INTEGER, fecha_entrada TEXT, animales INTEGER,
    PRIMARY KEY (granja, lote)
);
CREATE TABLE IF NOT EXISTS silos (
    granja TEXT, silo TEXT, capacidad INTEGER, PRIMARY KEY (granja, silo)
);
CREATE TABLE IF NOT EXISTS programa (
    id INTEGER PRIMARY KEY AUTOINCREMENT, granja TEXT, tipo TEXT, pienso TEXT, descripcion TEXT,
    silo TEXT, etapa INTEGER, prevista REAL, real REAL, desvio_inf REAL, desvio REAL
);
-- Brain repite algunos piensos secundarios en varias etapas (CL-01, CL-03): sin clave única por código.
CREATE TABLE IF NOT EXISTS piensos (
    id INTEGER PRIMARY KEY AUTOINCREMENT, pienso TEXT, descripcion TEXT, etapa INTEGER, medicado INTEGER, principal INTEGER
);
CREATE TABLE IF NOT EXISTS meta (clave TEXT PRIMARY KEY, valor TEXT);
"""


def ruta():
    return os.environ.get("BRAIN_LOCAL_DB", _DEFAULT_DB)


def _leer_json(nombre):
    with open(os.path.join(DUMP, nombre), encoding="utf-8") as f:
        return json.load(f)


def _cargar(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _num(valor, tipo=float):
    if valor is None or valor == "":
        return None
    try:
        return tipo(valor)
    except (TypeError, ValueError):
        return None


def construir(destino=None):
    """(Re)creates the database from the dump. Returns the path."""
    destino = destino or ruta()
    if destino != ":memory:" and os.path.exists(destino):
        os.remove(destino)
    conn = sqlite3.connect(destino)
    try:
        conn.executescript(_SCHEMA)
        for f in _leer_json("farms_todas.json")["farms"]:
            conn.execute(
                "INSERT INTO granjas VALUES (?, ?, ?, ?, ?)",
                (f["Granja"], f["Nombre"], f["Localidad"], f["TipoGranja"], 1 if f["Vigente"] else 0),
            )
        for path in sorted(glob.glob(os.path.join(DUMP, "farm_*_lotes.json"))):
            for l in _cargar(path)["lots"]:
                conn.execute(
                    "INSERT INTO lotes VALUES (?, ?, ?, ?, ?)",
                    (l["Granja"], l["Lote"], 1 if l["Estado"] else 0, l.get("FechaEntrada"), _num(l.get("Cantidad"), int)),
                )
        for path in sorted(glob.glob(os.path.join(DUMP, "farm_*_silos.json"))):
            for s in _cargar(path)["silos"]:
                conn.execute("INSERT INTO silos VALUES (?, ?, ?)", (s["Granja"], str(s["Silo"]), _num(s["Capacidad"], int)))
        for path in sorted(glob.glob(os.path.join(DUMP, "farm_*_programa.json"))):
            prog = _cargar(path)["program"]
            for r in prog.get("rows") or []:
                conn.execute(
                    "INSERT INTO programa (granja, tipo, pienso, descripcion, silo, etapa, prevista, real, desvio_inf, desvio)"
                    " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        r.get("Granja"), prog.get("program_type"), r.get("Pienso"), r.get("Descripcion"),
                        None if r.get("Silo") is None else str(r.get("Silo")),
                        _num(r.get("Etapa"), int), _num(r.get("Prevista")), _num(r.get("Real")),
                        _num(r.get("DesvioInf")), _num(r.get("Desvio")),
                    ),
                )
        for p in _leer_json("piensos.json")["piensos"]:
            conn.execute(
                "INSERT INTO piensos (pienso, descripcion, etapa, medicado, principal) VALUES (?, ?, ?, ?, ?)",
                (p["Pienso"], p["Descripcion"], p.get("Etapa"), 1 if p["Medicado"] else 0, 1 if p["Principal"] else 0),
            )
        conn.execute("INSERT INTO meta VALUES ('origen', 'Volcado de la API de Brain, 2026-11-28 17:54, raton13')")
        conn.commit()
    finally:
        conn.close()
    return destino


def conectar():
    """Connection to the database (built if missing). New features
    can create their own tables here."""
    path = ruta()
    with _LOCK:
        if path == ":memory:" or not os.path.exists(path):
            construir(path)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    return conn


def _filas(sql, args=()):
    conn = conectar()
    try:
        return [dict(f) for f in conn.execute(sql, args).fetchall()]
    finally:
        conn.close()


# ---------------------------------------------------------------------------
# Reads with the same shape as Brain's API
# ---------------------------------------------------------------------------
def _farm(f):
    return {
        "Granja": f["granja"], "Nombre": f["nombre"], "Localidad": f["localidad"],
        "TipoGranja": f["tipo"], "Vigente": bool(f["vigente"]),
    }


def get_farms(vigente_only=True):
    sql = "SELECT * FROM granjas" + (" WHERE vigente = 1" if vigente_only else "") + " ORDER BY granja"
    farms = [_farm(f) for f in _filas(sql)]
    return {"count": len(farms), "farms": farms}


def get_farm(granja):
    filas = _filas("SELECT * FROM granjas WHERE granja = ?", (str(granja),))
    if not filas:
        raise LookupError(f"Granja {granja} no encontrada")  # Brain answers with an error
    return {"farm": _farm(filas[0])}


def get_farm_lots(granja):
    lots = [
        {"Granja": l["granja"], "Lote": l["lote"], "Estado": bool(l["activo"]),
         "FechaEntrada": l["fecha_entrada"], "Cantidad": l["animales"]}
        for l in _filas("SELECT * FROM lotes WHERE granja = ? ORDER BY lote", (str(granja),))
    ]
    return {"count": len(lots), "granja": str(granja), "lots": lots}


def get_farm_silos(granja):
    silos = [
        {"Granja": s["granja"], "Silo": s["silo"], "Capacidad": s["capacidad"]}
        for s in _filas("SELECT * FROM silos WHERE granja = ? ORDER BY CAST(silo AS INTEGER)", (str(granja),))
    ]
    return {"count": len(silos), "granja": str(granja), "silos": silos}


def get_farm_program(granja):
    farm = get_farm(granja)["farm"]
    rows = []
    for r in _filas("SELECT * FROM programa WHERE granja = ? ORDER BY id", (str(granja),)):
        if r["tipo"] == "MADRES":
            rows.append({"Granja": r["granja"], "Pienso": r["pienso"], "Descripcion": r["descripcion"], "Silo": r["silo"]})
        else:
            rows.append({
                "Granja": r["granja"], "Pienso": r["pienso"], "Descripcion": r["descripcion"],
                "Etapa": None if r["etapa"] is None else str(r["etapa"]),
                "Prevista": r["prevista"], "Real": r["real"], "DesvioInf": r["desvio_inf"], "Desvio": r["desvio"],
            })
    return {"granja": str(granja), "program": {"farm": farm, "program_type": farm["TipoGranja"], "rows": rows}}


def get_piensos():
    piensos = [
        {"Pienso": p["pienso"], "Descripcion": p["descripcion"], "Etapa": p["etapa"],
         "Medicado": bool(p["medicado"]), "Principal": bool(p["principal"])}
        for p in _filas("SELECT * FROM piensos ORDER BY id")
    ]
    return {"count": len(piensos), "piensos": piensos}


def api():
    """Read helpers shaped like build_pedido_pienso_brain_api(), without create_pedido."""
    return {
        "get_farms": get_farms,
        "get_farm": get_farm,
        "get_farm_lots": get_farm_lots,
        "get_farm_silos": get_farm_silos,
        "get_farm_program": get_farm_program,
        "get_piensos": get_piensos,
    }



def api_modo_local():
    """api() for BRAIN_FUENTE=local: same reads, but creating an order raises."""

    def create_pedido_local(**_):
        raise RuntimeError("Modo local (BRAIN_FUENTE=local): no se crean pedidos en Brain.")

    return dict(api(), create_pedido=create_pedido_local)


if __name__ == "__main__":
    print("Base construida en", construir())
