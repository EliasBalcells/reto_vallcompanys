"""Delivery-date helpers: Madrid cut-off, working days and dates spoken by the user."""

import re
from datetime import datetime, timedelta

try:
    from zoneinfo import ZoneInfo
except ImportError:  # Python 3.8
    ZoneInfo = None

from PedidoPienso.matching import normalize
from PedidoPienso.numeros import _texto


_MESES = {
    "enero": 1,
    "febrero": 2,
    "marzo": 3,
    "abril": 4,
    "mayo": 5,
    "junio": 6,
    "julio": 7,
    "agosto": 8,
    "septiembre": 9,
    "setiembre": 9,
    "octubre": 10,
    "noviembre": 11,
    "diciembre": 12,
}


def _momento_madrid(ahora):
    """Hora de España. Un datetime ingenuo se interpreta como Madrid."""
    zona = ZoneInfo("Europe/Madrid") if ZoneInfo is not None else None
    if ahora is None:
        if zona is None:
            return datetime.now()
        return datetime.now(zona)
    if not isinstance(ahora, datetime):
        raise TypeError("ahora tiene que ser datetime o None")
    if ahora.tzinfo is None:
        if zona is None:
            return ahora
        return ahora.replace(tzinfo=zona)
    if zona is None:
        return ahora.replace(tzinfo=None)
    return ahora.astimezone(zona)


def _antes_del_corte(momento):
    """True antes de las 13:00. Las 13:00 en punto ya es a partir del corte."""
    return (momento.hour, momento.minute, momento.second, momento.microsecond) < (13, 0, 0, 0)


def _siguiente_laborable(fecha):
    """Sábado o domingo pasan al lunes. Un laborable se queda igual."""
    while fecha.weekday() >= 5:
        fecha += timedelta(days=1)
    return fecha


def _entrega_automatica(momento):
    """Día de entrega cuando el usuario no indica fecha.

    Antes de las 13:00, el día siguiente; a partir de las 13:00, el otro.
    Si cae en fin de semana, el lunes. El viernes es la excepción: lunes
    antes del corte y martes a partir del corte.
    """
    hoy = momento.date()
    if hoy.weekday() == 4:
        return hoy + timedelta(days=3 if _antes_del_corte(momento) else 4)
    salto = 1 if _antes_del_corte(momento) else 2
    return _siguiente_laborable(hoy + timedelta(days=salto))


def _ajustar_finde_usuario(fecha, momento):
    """Una fecha pedida en sábado o domingo se mueve según la hora del pedido."""
    if fecha.weekday() < 5:
        return fecha
    dias_hasta_lunes = 2 if fecha.weekday() == 5 else 1
    lunes = fecha + timedelta(days=dias_hasta_lunes)
    if _antes_del_corte(momento):
        return lunes
    return lunes + timedelta(days=1)


def _fecha_de_partes(anio, mes, dia):
    try:
        return datetime(int(anio), int(mes), int(dia)).date()
    except (TypeError, ValueError):
        return None


def _dia_del_mes(dia, momento):
    """Día N del mes en curso, o la siguiente vez que ese día existe."""
    if not 1 <= dia <= 31:
        return None
    hoy = momento.date()
    anio, mes = hoy.year, hoy.month
    for _ in range(48):
        candidata = _fecha_de_partes(anio, mes, dia)
        if candidata is not None and candidata >= hoy:
            return candidata
        mes += 1
        if mes > 12:
            mes = 1
            anio += 1
    return None


def _buscar_fecha(texto, momento):
    """Primera fecha reconocible del texto, ya ajustada si cae en fin de semana."""
    encontrados = []

    def anotar(inicio, fin, fecha):
        if fecha is None:
            return
        encontrados.append((inicio, inicio - fin, _ajustar_finde_usuario(fecha, momento)))

    for match in re.finditer(r"\b(\d{4})-(\d{2})-(\d{2})\b", texto):
        anotar(match.start(), match.end(), _fecha_de_partes(match.group(1), match.group(2), match.group(3)))
    for match in re.finditer(r"\b(\d{8})\b", texto):
        bruto = match.group(1)
        anotar(match.start(), match.end(), _fecha_de_partes(bruto[:4], bruto[4:6], bruto[6:8]))
    for match in re.finditer(r"\b(\d{1,2})-(\d{1,2})-(\d{4})\b", texto):
        anotar(match.start(), match.end(), _fecha_de_partes(match.group(3), match.group(2), match.group(1)))
    for match in re.finditer(r"\b(\d{1,2}) (\d{1,2}) (\d{4})\b", texto):
        anotar(match.start(), match.end(), _fecha_de_partes(match.group(3), match.group(2), match.group(1)))
    meses = "|".join(_MESES)
    for match in re.finditer(rf"\b(\d{{1,2}}) de ({meses})(?: de (\d{{4}}))?\b", texto):
        mes = _MESES[match.group(2)]
        anio = int(match.group(3)) if match.group(3) else momento.year
        fecha = _fecha_de_partes(anio, mes, match.group(1))
        if fecha is not None and match.group(3) is None and fecha < momento.date():
            fecha = _fecha_de_partes(anio + 1, mes, match.group(1))
        anotar(match.start(), match.end(), fecha)
    for match in re.finditer(r"\bdia (\d{1,2})\b", texto):
        anotar(match.start(), match.end(), _dia_del_mes(int(match.group(1)), momento))
    for match in re.finditer(r"\bpasado manana\b", texto):
        anotar(match.start(), match.end(), momento.date() + timedelta(days=2))
    for match in re.finditer(r"\bmanana\b", texto):
        if texto[max(0, match.start() - 7):match.start()] == "pasado ":
            continue
        anotar(match.start(), match.end(), momento.date() + timedelta(days=1))
    for match in re.finditer(r"\bhoy\b", texto):
        anotar(match.start(), match.end(), momento.date())
    if not encontrados:
        return None
    encontrados.sort()
    return encontrados[0][2]


def fecha_entrega(texto_usuario, ahora=None):
    """Fecha de entrega YYYYMMDD según las reglas del reto, o None.

    ``texto_usuario`` vacío calcula la entrega automática con la hora de
    España y el corte de las 13:00. Si el texto trae una fecha (YYYYMMDD,
    DD/MM/AAAA, «día 25», «mañana»…), se respeta si es laborable; sábado y
    domingo pasan al lunes antes de las 13:00 y al martes a partir de esa
    hora. ``ahora`` es un datetime inyectable; si es ingenuo, es hora de Madrid.
    None si el texto no contiene una fecha reconocible.
    """
    try:
        momento = _momento_madrid(ahora)
        texto = normalize(texto_usuario)
        if not texto:
            return _entrega_automatica(momento).strftime("%Y%m%d")
        fecha = _buscar_fecha(texto, momento)
        if fecha is None:
            return None
        return fecha.strftime("%Y%m%d")
    except Exception:
        return None


def _es_fecha_laborable(texto):
    """True si es YYYYMMDD de un lunes a viernes que existe en el calendario."""
    bruto = _texto(texto)
    if not re.fullmatch(r"\d{8}", bruto):
        return False
    fecha = _fecha_de_partes(bruto[:4], bruto[4:6], bruto[6:8])
    return fecha is not None and fecha.weekday() < 5


_DIAS_SEMANA = ("lun", "mar", "mié", "jue", "vie", "sáb", "dom")


def _cuando(momento):
    """«sáb 29/11 a las 08:00» para un pedido programado."""
    return f"{_DIAS_SEMANA[momento.weekday()]} {momento:%d/%m} a las {momento:%H:%M}"
