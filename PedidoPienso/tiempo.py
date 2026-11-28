"""Alertas de tiempo para las granjas con la previsión real de Open-Meteo.

La `Localidad` de cada granja viene de Brain (son provincias). Con la previsión
diaria (máxima, mínima y humedad) se avisa de:
- calor: índice THI de la máxima con la humedad media (NRC 1971). Riesgo moderado
  a partir de 72 y alto a partir de 78 (umbrales habituales para porcino);
- frío: mínima de 2 °C o menos (corrientes y calefacción de las naves);
- helada: mínima bajo 0 °C (bebederos y tuberías de agua).
Umbrales orientativos. Open-Meteo es gratuito y no necesita clave; solo se le
envían coordenadas de provincias.
"""
import threading
import time
from datetime import date, datetime

# Capital de cada provincia que usa Brain como Localidad. NAVARRA -> Pamplona.
COORDENADAS = {
    "BARCELONA": (41.3888, 2.1590), "CASTELLON": (39.9864, -0.0513), "GIRONA": (41.9794, 2.8214),
    "HUESCA": (42.1361, -0.4087), "LLEIDA": (41.6176, 0.6200), "NAVARRA": (42.8125, -1.6458),
    "SEGOVIA": (40.9481, -4.1184), "TARRAGONA": (41.1189, 1.2445), "TERUEL": (40.3456, -1.1065),
    "TOLEDO": (39.8628, -4.0273), "VALENCIA": (39.4699, -0.3763), "ZARAGOZA": (41.6488, -0.8891),
}

THI_MODERADO = 72.0
THI_ALTO = 78.0
FRIO = 2.0
HELADA = 0.0
TTL_SEGUNDOS = 1800

_CACHE = {}
_LOCK = threading.Lock()
_DIAS = ("lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo")


def thi(temp_c, humedad):
    """Índice temperatura-humedad (NRC 1971) a partir de °C y % de humedad relativa."""
    f = 1.8 * temp_c + 32
    return f - (0.55 - 0.0055 * humedad) * (1.8 * temp_c - 26)


def _get(url, params):
    import requests  # solo al consultar: el agente se importa sin depender de la red

    for intento in range(2):
        respuesta = requests.get(url, params=params, timeout=10)
        if respuesta.status_code == 429 and intento == 0:
            time.sleep(1.5)  # límite de peticiones de Open-Meteo: un reintento
            continue
        respuesta.raise_for_status()
        return respuesta.json()


def coordenadas(localidad, fetch=None):
    fetch = fetch or _get
    clave = str(localidad or "").strip().upper()
    if clave in COORDENADAS:
        return COORDENADAS[clave]
    datos = fetch(
        "https://geocoding-api.open-meteo.com/v1/search",
        {"name": localidad, "count": 1, "language": "es", "countryCode": "ES"},
    )
    resultado = (datos.get("results") or [None])[0]
    if not resultado:
        return None
    return resultado["latitude"], resultado["longitude"]


DIAS_CACHE = 7


def _filas(datos):
    d = datos.get("daily") or {}
    return [
        {"fecha": f, "tmax": tmax, "tmin": tmin, "humedad": hum}
        for f, tmax, tmin, hum in zip(
            d.get("time", []), d.get("temperature_2m_max", []),
            d.get("temperature_2m_min", []), d.get("relative_humidity_2m_mean", []),
        )
        if tmax is not None and tmin is not None
    ]


def _en_cache(clave):
    with _LOCK:
        guardado = _CACHE.get(clave)
        if guardado and guardado[0] > time.time():
            return guardado[1]
    return None


def precargar(localidades, fetch=None):
    """Pide en UNA sola llamada la previsión de 7 días de todas las localidades
    que no estén en caché (Open-Meteo corta con 429 si se le piden muchas a la vez)."""
    fetch = fetch or _get
    pendientes = []
    for loc in dict.fromkeys(str(l).upper() for l in localidades if l):
        if _en_cache(loc) is None:
            coord = coordenadas(loc, fetch)
            if coord:
                pendientes.append((loc, coord))
    if not pendientes:
        return
    datos = fetch(
        "https://api.open-meteo.com/v1/forecast",
        {
            "latitude": ",".join(str(c[0]) for _, c in pendientes),
            "longitude": ",".join(str(c[1]) for _, c in pendientes),
            "timezone": "Europe/Madrid", "forecast_days": DIAS_CACHE,
            "daily": "temperature_2m_max,temperature_2m_min,relative_humidity_2m_mean",
        },
    )
    respuestas = datos if isinstance(datos, list) else [datos]
    with _LOCK:
        for (loc, _), respuesta in zip(pendientes, respuestas):
            _CACHE[loc] = (time.time() + TTL_SEGUNDOS, _filas(respuesta))


def prevision(localidad, dias=3, fetch=None):
    """Lista de días {fecha, tmax, tmin, humedad} (caché de 30 min por localidad)."""
    clave = str(localidad).upper()
    filas = _en_cache(clave)
    if filas is None:
        precargar([clave], fetch)
        filas = _en_cache(clave) or []
    return filas[:dias]


def riesgos_dia(dia):
    """Riesgos de un día: lista de (tipo, nivel, valor)."""
    riesgos = []
    indice = thi(dia["tmax"], dia["humedad"] if dia["humedad"] is not None else 50)
    if indice >= THI_ALTO:
        riesgos.append(("calor", "alto", indice))
    elif indice >= THI_MODERADO:
        riesgos.append(("calor", "moderado", indice))
    if dia["tmin"] < HELADA:
        riesgos.append(("helada", "alto", dia["tmin"]))
    elif dia["tmin"] <= FRIO:
        riesgos.append(("frio", "moderado", dia["tmin"]))
    return riesgos


CONSEJO = {
    "calor": "revisa la ventilación y que no falte agua fresca",
    "helada": "protege bebederos y tuberías del agua",
    "frio": "evita corrientes y revisa la calefacción",
}


def nombre_dia(fecha_iso, hoy=None):
    hoy = hoy or date.today()
    dia = datetime.strptime(fecha_iso, "%Y-%m-%d").date()
    delta = (dia - hoy).days
    if delta == 0:
        return "hoy"
    if delta == 1:
        return "mañana"
    return f"el {_DIAS[dia.weekday()]}"


def alertas_granja(localidad, dias=3, fetch=None, hoy=None):
    """Alertas de una localidad: lista de dicts {cuando, tipo, nivel, tmax, tmin, thi}."""
    salida = []
    for dia in prevision(localidad, dias, fetch):
        for tipo, nivel, _ in riesgos_dia(dia):
            salida.append({
                "fecha": dia["fecha"], "cuando": nombre_dia(dia["fecha"], hoy), "tipo": tipo, "nivel": nivel,
                "tmax": dia["tmax"], "tmin": dia["tmin"],
                "thi": round(thi(dia["tmax"], dia["humedad"] if dia["humedad"] is not None else 50), 1),
            })
    return salida


def frase_alerta(alerta):
    """«mañana helada (-2 °C): protege bebederos y tuberías del agua»."""
    if alerta["tipo"] == "calor":
        que = f"calor {alerta['nivel']} ({round(alerta['tmax'])} °C)"
    elif alerta["tipo"] == "helada":
        que = f"helada ({round(alerta['tmin'])} °C)"
    else:
        que = f"frío ({round(alerta['tmin'])} °C)"
    return f"{alerta['cuando']} {que}: {CONSEJO[alerta['tipo']]}"
