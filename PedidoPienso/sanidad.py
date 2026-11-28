"""Libro sanitario por voz: incidencias, bajas y orientación sobre enfermedades del porcino.

Funcionalidad adicional (comunicado oficial: «una base de dades local amb dades
inventades… sobre malalties del porcí»). Las tablas viven en la base local de
brain_local (brain_local/brain_local.sqlite3). El catálogo de enfermedades es
ORIENTATIVO y simplificado: las respuestas siempre remiten al veterinario.
"""
import re
from datetime import date, datetime, timedelta

from brain_local import db
from PedidoPienso.matching import normalize

AVISO = "Orientativo: confírmalo con el veterinario."

# Síntoma -> patrones sobre el texto normalizado (sin acentos, números en cifra).
SINTOMAS = {
    "tos": r"\btos(en|e|iendo)?\b",
    "fiebre": r"\b(fiebre|calentura|caliente[s]?|temperatura)\b",
    "estornudos": r"\bestornud",
    "respiracion": r"\b(respira|ahog|jade|asfix)",
    "apatia": r"\b(apatic|apatia|decaid|triste|tumbad|sin fuerza|flojo)",
    "no_come": r"\b(no come|no comen|sin apetito|inapetenc|dejan? de comer)",
    "diarrea": r"\b(diarrea|cagalera|heces liquidas)",
    "sangre": r"\b(sangre|sangr)",
    "vomitos": r"\bvomit",
    "abortos": r"\babort",
    "manchas_piel": r"\b(mancha|rojez|enrojecid|morad|piel roja|rombo)",
    "cojera": r"\b(coje|cojo|coja|cojea|cojera|patas? inflamad|articulacion)",
    "temblores": r"\b(tembl|convuls|pataleo|descoordin|nervios)",
    "adelgazamiento": r"\b(adelgaz|delgad|flac|no crecen|retraso)",
    "picor": r"\b(pic(or|an|a)|rasc|costra|sarn)",
    "muertes": r"\b(muert|mueren|murieron|muriendo|bajas)",
    "orejas_azules": r"\borejas? azul",
}

NOMBRE_SINTOMA = {
    "tos": "tos", "fiebre": "fiebre", "estornudos": "estornudos", "respiracion": "dificultad para respirar",
    "apatia": "apatía", "no_come": "no comen", "diarrea": "diarrea", "sangre": "sangre", "vomitos": "vómitos",
    "abortos": "abortos", "manchas_piel": "manchas en la piel", "cojera": "cojera", "temblores": "temblores",
    "adelgazamiento": "adelgazamiento", "picor": "picor", "muertes": "muertes", "orejas_azules": "orejas azuladas",
}

# Catálogo inventado y simplificado, solo para orientar. Nunca es un diagnóstico.
ENFERMEDADES = [
    {"id": "gripe", "nombre": "gripe porcina", "sintomas": {"tos", "fiebre", "estornudos", "apatia", "no_come"},
     "accion": "Aísla los afectados, mejora la ventilación y avisa al veterinario.", "grave": False},
    {"id": "app", "nombre": "neumonía por App", "sintomas": {"tos", "fiebre", "respiracion", "sangre", "muertes"},
     "accion": "Llama al veterinario hoy: puede necesitar tratamiento antibiótico.", "grave": True},
    {"id": "prrs", "nombre": "PRRS", "sintomas": {"abortos", "fiebre", "respiracion", "orejas_azules", "apatia"},
     "accion": "Avisa al veterinario y refuerza la bioseguridad de la nave.", "grave": True},
    {"id": "circovirus", "nombre": "circovirus", "sintomas": {"adelgazamiento", "diarrea", "respiracion", "apatia"},
     "accion": "Comenta con el veterinario el plan de vacunación.", "grave": False},
    {"id": "dep", "nombre": "diarrea epidémica porcina", "sintomas": {"diarrea", "vomitos", "no_come", "muertes"},
     "accion": "Aísla la nave, extrema la limpieza y avisa al veterinario.", "grave": True},
    {"id": "disenteria", "nombre": "disentería porcina", "sintomas": {"diarrea", "sangre", "adelgazamiento"},
     "accion": "Avisa al veterinario y revisa la limpieza de los corrales.", "grave": False},
    {"id": "mal_rojo", "nombre": "mal rojo", "sintomas": {"fiebre", "manchas_piel", "cojera", "no_come"},
     "accion": "Avisa al veterinario: suele responder bien al tratamiento.", "grave": False},
    {"id": "estreptococo", "nombre": "estreptococia", "sintomas": {"temblores", "cojera", "fiebre", "muertes"},
     "accion": "Llama al veterinario hoy y usa guantes: puede pasar a personas.", "grave": True},
    {"id": "ppa", "nombre": "peste porcina africana", "sintomas": {"fiebre", "manchas_piel", "sangre", "muertes", "no_come"},
     "accion": "Avisa YA al veterinario oficial: es de declaración obligatoria. No muevas animales.", "grave": True,
     "obligatoria": True},
    {"id": "sarna", "nombre": "sarna", "sintomas": {"picor"},
     "accion": "Comenta con el veterinario un tratamiento antiparasitario.", "grave": False},
    {"id": "artritis", "nombre": "artritis por micoplasma", "sintomas": {"cojera", "apatia"},
     "accion": "Separa los que cojean y avisa al veterinario.", "grave": False},
]

# Umbrales orientativos de mortalidad registrada (porcentaje sobre los animales del lote).
UMBRAL_LOTE = 3.0
UMBRAL_SEMANA = 1.0

_SCHEMA = """
CREATE TABLE IF NOT EXISTS incidencias (
    id INTEGER PRIMARY KEY AUTOINCREMENT, fecha TEXT, granja TEXT, lote TEXT,
    descripcion TEXT, sintomas TEXT, afectados INTEGER, sospecha TEXT, estado TEXT
);
CREATE TABLE IF NOT EXISTS bajas (
    id INTEGER PRIMARY KEY AUTOINCREMENT, fecha TEXT, granja TEXT, lote TEXT, cantidad INTEGER, causa TEXT
);
"""


def _conn():
    conn = db.conectar()
    conn.executescript(_SCHEMA)
    return conn


def _ahora():
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def detectar_sintomas(texto):
    t = normalize(texto)
    return [s for s, patron in SINTOMAS.items() if re.search(patron, t)]


def posibles_enfermedades(sintomas, maximo=2):
    """Enfermedades del catálogo ordenadas por coincidencia. Solo orientativo."""
    vistos = set(sintomas)
    puntuadas = []
    for e in ENFERMEDADES:
        comunes = vistos & e["sintomas"]
        if not comunes:
            continue
        # Cuántos síntomas coinciden, y qué parte del cuadro de la enfermedad cubren.
        puntuadas.append((len(comunes) + len(comunes) / len(e["sintomas"]), e))
    puntuadas.sort(key=lambda par: par[0], reverse=True)
    elegidas = [e for _, e in puntuadas[:maximo]]
    # La peste porcina africana se avisa siempre que el cuadro encaje, aunque no sea la primera.
    ppa = next(e for e in ENFERMEDADES if e["id"] == "ppa")
    if ppa not in elegidas and len(vistos & {"fiebre", "manchas_piel", "sangre", "muertes"}) >= 3:
        elegidas.insert(0, ppa)
    return elegidas


def _entero(valor):
    m = re.search(r"\d+", normalize(str(valor or "")))
    return int(m.group(0)) if m else None


def registrar_incidencia(granja, lote, descripcion, afectados):
    sintomas = detectar_sintomas(descripcion)
    enfermedades = posibles_enfermedades(sintomas)
    conn = _conn()
    try:
        cur = conn.execute(
            "INSERT INTO incidencias (fecha, granja, lote, descripcion, sintomas, afectados, sospecha, estado)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, 'abierta')",
            (_ahora(), granja, lote, descripcion, ",".join(sintomas), _entero(afectados),
             ",".join(e["nombre"] for e in enfermedades)),
        )
        conn.commit()
        return cur.lastrowid, sintomas, enfermedades
    finally:
        conn.close()


def cerrar_incidencias(granja):
    conn = _conn()
    try:
        cur = conn.execute("UPDATE incidencias SET estado = 'cerrada' WHERE granja = ? AND estado = 'abierta'", (granja,))
        conn.commit()
        return cur.rowcount
    finally:
        conn.close()


def registrar_bajas(granja, lote, cantidad, causa=""):
    conn = _conn()
    try:
        conn.execute(
            "INSERT INTO bajas (fecha, granja, lote, cantidad, causa) VALUES (?, ?, ?, ?, ?)",
            (_ahora(), granja, lote, int(cantidad), causa or ""),
        )
        conn.commit()
    finally:
        conn.close()


def bajas_lote(granja, lote, desde=None):
    """Bajas registradas del lote (opcionalmente desde una fecha YYYY-MM-DD)."""
    conn = _conn()
    try:
        sql, args = "SELECT COALESCE(SUM(cantidad), 0) FROM bajas WHERE granja = ? AND lote = ?", [granja, lote]
        if desde:
            sql += " AND fecha >= ?"
            args.append(desde)
        return int(conn.execute(sql, args).fetchone()[0])
    finally:
        conn.close()


def incidencias_abiertas(granja=None):
    conn = _conn()
    try:
        sql, args = "SELECT * FROM incidencias WHERE estado = 'abierta'", []
        if granja:
            sql += " AND granja = ?"
            args.append(granja)
        return [dict(f) for f in conn.execute(sql + " ORDER BY fecha DESC", args).fetchall()]
    finally:
        conn.close()


def resumen_bajas(granja, lote, animales):
    """(total lote, % lote, últimos 7 días, % semana, alerta)."""
    total = bajas_lote(granja, lote)
    semana = bajas_lote(granja, lote, (date.today() - timedelta(days=7)).isoformat())
    pct = 100.0 * total / animales if animales else 0.0
    pct_semana = 100.0 * semana / animales if animales else 0.0
    alerta = pct >= UMBRAL_LOTE or pct_semana >= UMBRAL_SEMANA
    return total, pct, semana, pct_semana, alerta


def pct(valor):
    return f"{valor:.1f}".replace(".", ",") + " %"
