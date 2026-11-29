"""Weather alerts for the farms from the real Open-Meteo forecast.

Each farm's `Localidad` comes from Brain (they are provinces). From the daily
forecast (max, min and humidity) it warns about:
- heat: THI index of the max with the mean humidity (NRC 1971). Moderate risk from
  72 and high from 78 (usual thresholds for pigs);
- cold: minimum of 2 °C or less (draughts and barn heating);
- frost: minimum below 0 °C (drinkers and water pipes).
Indicative thresholds. Open-Meteo is free and needs no key; only province
coordinates are sent.
"""
import threading
import time
from datetime import date, datetime

# Capital of each province Brain uses as Localidad. NAVARRA -> Pamplona.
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
    """Temperature-humidity index (NRC 1971) from °C and % relative humidity."""
    f = 1.8 * temp_c + 32
    return f - (0.55 - 0.0055 * humedad) * (1.8 * temp_c - 26)


def _get(url, params):
    import requests  # only when querying: the agent imports without depending on the network

    for intento in range(2):
        respuesta = requests.get(url, params=params, timeout=10)
        if respuesta.status_code == 429 and intento == 0:
            time.sleep(1.5)  # Open-Meteo rate limit: one retry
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
    """Fetches in ONE call the 7-day forecast of every location not in cache
    (Open-Meteo answers 429 if many are asked at once)."""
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
    """List of days {fecha, tmax, tmin, humedad} (30 min cache per location)."""
    clave = str(localidad).upper()
    filas = _en_cache(clave)
    if filas is None:
        precargar([clave], fetch)
        filas = _en_cache(clave) or []
    return filas[:dias]


def riesgos_dia(dia):
    """Risks of a day: list of (type, level, value)."""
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
    """Alerts of a location: list of dicts {cuando, tipo, nivel, tmax, tmin, thi}."""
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
    """«mañana helada (-2 °C): protege bebederos y tuberías del agua» (user-facing Spanish)."""
    if alerta["tipo"] == "calor":
        que = f"calor {alerta['nivel']} ({round(alerta['tmax'])} °C)"
    elif alerta["tipo"] == "helada":
        que = f"helada ({round(alerta['tmin'])} °C)"
    else:
        que = f"frío ({round(alerta['tmin'])} °C)"
    return f"{alerta['cuando']} {que}: {CONSEJO[alerta['tipo']]}"
