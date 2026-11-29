import copy
import math
import re
from datetime import datetime, timedelta

try:
    from zoneinfo import ZoneInfo
except ImportError:  # Python 3.8
    ZoneInfo = None

from PedidoPienso import mensajes, presencia
from PedidoPienso import consumo, programados, recomendaciones, sanidad, stock, tiempo
from PedidoPienso.matching import match_granja, match_pienso, match_silo, normalize
from common.brain_cache import cached_brain_api


# Salida siempre posible (regla 10), aunque el LLM no la detecte.
EXIT_RE = re.compile(r"\b(salir|sal|salte|terminar|termina|adios|volver al selector)\b")
# «cancelar» solo cierra el agente si es lo único que se dice (o «el pedido»/«todo»).
# «cancela esa línea» o «cancela el pienso» son correcciones, no una salida.
CANCEL_RE = re.compile(
    r"^(quiero |quisiera |vamos a |puedes |mejor )?(cancelar|cancela|cancelalo|cancelamos)"
    r"(\s+(el|este|todo|pedido|esto|lo|por|favor))*$"
)
# «no quiero salir» no es una salida.
NO_SALIR_RE = re.compile(
    r"\bno\s+(quiero|queria|voy a|vamos a|hace falta)\s+(salir|terminar|cancelar)\b"
)

MSG_BRAIN_CAIDO = "No he podido consultar los datos. Repite el último dato."


_UNIDAD_TONELADA = re.compile(r"\b(toneladas?|tn|tm|t)\b")
_UNIDAD_KILO = re.compile(r"\b(kilos?|kilogramos?|kg|kgs)\b")


def kilos_hablados(valor):
    """Kilos a partir de lo que dice el usuario, o None si no se entiende.

    «6000», «6.000», «seis mil», «5 toneladas», «5,5 t», «8 tn»,
    «dos toneladas y media», «media tonelada», «tonelada y media».
    Red de seguridad por si el LLM no convierte las unidades.
    """
    if isinstance(valor, (int, float)) and not isinstance(valor, bool):
        return valor
    texto = _texto(valor).lower()
    if not texto:
        return None
    # normalize() quita la puntuación: antes se resuelven los separadores.
    # «6.000» es punto de millares; «5,5» o «5.5» es decimal.
    texto = re.sub(r"(\d)\.(\d{3})\b", r"\1\2", texto)
    texto = re.sub(r"(\d)[.,](\d)", r"\1xdecx\2", texto)
    t = normalize(texto).replace("xdecx", ".")
    factor = 1000 if _UNIDAD_TONELADA.search(t) else 1
    t = _UNIDAD_TONELADA.sub(" ", _UNIDAD_KILO.sub(" ", t))
    media = bool(re.search(r"\by media\b", t))
    t = re.sub(r"\by media\b", " ", t)
    if re.fullmatch(r"\s*(una?\s+)?media\s*", t):
        return 500 if factor == 1000 else None
    if factor == 1000 and not t.strip():
        return 1500 if media else 1000  # «tonelada y media», «tonelada»
    t = re.sub(r"\buna?\b", "1", t)
    t = re.sub(r"\s+", " ", t).strip()
    m = re.fullmatch(r"(\d+(?:\.\d+)?)(?: (mil))?", t)
    if not m:
        return None
    numero = float(m.group(1))
    if m.group(2):
        numero *= 1000
    if media:
        numero += 0.5
    kilos = numero * factor
    return int(kilos) if float(kilos).is_integer() else kilos


# Peticiones claras del parte del día. Red de seguridad por si el LLM las toma por un saludo.
PARTE_RE = re.compile(
    r"\b(como esta todo|como va todo|como van las granjas|como estan las granjas|dame el parte|"
    r"el parte( del dia)?|alguna novedad|que novedades|novedades del dia|resumen del dia|"
    r"(hazme|haz|dame|quiero|prepara(me)?) (un |el )?informe|informe (de|del) (las |la |los )?(granjas?|dia|hoy))\b"
)


def pide_parte(texto):
    return bool(PARTE_RE.search(normalize(texto)))


# Peticiones claras de alertas («avisos» también) o de recomendaciones. Misma red de seguridad que el parte.
RECOMENDACIONES_RE = re.compile(
    r"\b(que me recomiendas|que recomiendas|recomendacion(es)?|recomiendame|que deberia pedir|que debo pedir|"
    r"que tengo que pedir|que hay que pedir|que toca pedir|que pido hoy|que hago hoy|que toca hoy|prioridades)\b"
)
AVISOS_RE = re.compile(r"\b(avisos?|alertas?|alguna alerta|que es urgente)\b")


def pide_recomendaciones(texto):
    return bool(RECOMENDACIONES_RE.search(normalize(texto)))


def pide_avisos(texto):
    return bool(AVISOS_RE.search(normalize(texto)))


# Quién está en la granja (fichajes de Tempo). Red de seguridad como la del informe.
PRESENTES_RE = re.compile(
    r"\b(quien|quienes) (esta|estan|hay|ha fichado|han fichado)\b|"
    r"\b(cuanta gente|cuantas personas|cuantos trabajadores) (hay|estan)\b|"
    r"\b(personal|gente|trabajadores) (presente|presentes|en la granja|en las granjas|fichado)\b|"
    r"\b(ha|han) fichado\b|\bpresentes\b"
)


def pide_presentes(texto):
    return bool(PRESENTES_RE.search(normalize(texto)))


# Mensajes a otros trabajadores. Sin «avísame»/«mándame» (eso son recordatorios o pedidos).
MENSAJE_RE = re.compile(
    r"\b(dile|digale|decirle|diselo)\b|"
    r"\b(avisa|avisale|comunica|comunicale)\s+(a|al)\b|"
    r"\b(manda|mandale|envia|enviale|deja|dejale)\b.*\bmensaje\b"
)
INFO_MENSAJE_RE = re.compile(
    r"\bha (recibido|leido|visto|llegado)\b.*\bmensaje\b|\bque mensajes\b|\bmensajes (enviados|pendientes)\b|"
    r"\b(le|les) ha llegado\b"
)


def pide_mensaje(texto):
    t = normalize(texto)
    return bool(MENSAJE_RE.search(t) or INFO_MENSAJE_RE.search(t))


# Fichar por voz y preguntar dónde estoy.
FICHAJE_RE = re.compile(
    r"\bficha(me|r)?\b.*\b(entrada|salida)\b|\b(he llegado|acabo de llegar|estoy llegando) (a|al)\b|"
    r"\b(me voy|salgo|me marcho) de\b|\b(donde estoy|en que granja estoy|donde me ubicas)\b"
)


def pide_fichaje(texto):
    return bool(FICHAJE_RE.search(normalize(texto)))


def quiere_salir(texto):
    """True si el texto del usuario pide salir del agente (regla 10)."""
    t = normalize(texto)
    if NO_SALIR_RE.search(t):
        return False
    return bool(EXIT_RE.search(t) or CANCEL_RE.match(t))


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


# Límites inclusivos de la regla 8. Por encima de 27000 kg el pedido se parte
# en varias entregas y cada una vuelve a pasar por estas reglas.
KILOS_MINIMO_PEDIDO = 5000
KILOS_MAXIMO_PEDIDO = 27000

# Un límite calculado con flotantes (p. ej. Prevista * 1.4) no debe rechazarse
# por un resto binario ínfimo. El ejemplo de la guía (25000, 25 %, 40 %) cae
# en 18750 y 35000 exactos; la tolerancia cubre el resto de porcentajes.
_TOLERANCIA_KG = 1e-6

# Una granja por pedido. Se parten códigos escritos juntos («0001, 0002» o
# «0001 y 0002»). No se parte por guion ni por barra: un código oficial no
# lleva esos separadores en los ejemplos, y una barra podría ser parte del código.
_SEPARADOR_GRANJAS = re.compile(r"\s*(?:,|;|\sy\s)\s*", re.IGNORECASE)


def _rechazo(codigo, motivo, voz, campo=None, opciones=None, contexto=None, aclaracion=False):
    """Resultado de negocio no válido. No crea el pedido ni cierra el agente."""
    return {
        "ok": False,
        "codigo": codigo,
        "motivo": motivo,
        "voz": voz or motivo,
        "campo": campo,
        "opciones": list(opciones or []),
        "aclaracion": aclaracion,
        "pedido": None,
        "contexto": contexto or {},
    }


def _aceptar(pedido, contexto):
    return {
        "ok": True,
        "codigo": "ok",
        "motivo": "",
        "voz": "",
        "campo": None,
        "opciones": [],
        "aclaracion": False,
        "pedido": pedido,
        "contexto": contexto or {},
    }


def _menor(valor, limite):
    return valor < limite - _TOLERANCIA_KG


def _mayor(valor, limite):
    return valor > limite + _TOLERANCIA_KG


def _suma_grupos(grupos):
    total = 0.0
    for grupo in grupos:
        for linea in grupo["lineas"]:
            total += linea["kilos"]
    return total


def _lista_silos(silos):
    """['1'] -> 'en el silo 1'; ['1', '3'] -> 'en los silos 1 y 3'."""
    if len(silos) == 1:
        return f"en el silo {silos[0]}"
    return f"en los silos {', '.join(silos[:-1])} y {silos[-1]}"


_DIAS_SEMANA = ("lun", "mar", "mié", "jue", "vie", "sáb", "dom")


def _cuando(momento):
    """«sáb 29/11 a las 08:00» para un pedido programado."""
    return f"{_DIAS_SEMANA[momento.weekday()]} {momento:%d/%m} a las {momento:%H:%M}"


def _fmt_kg(valor):
    if abs(valor - round(valor)) < 0.05:
        return str(int(round(valor)))
    return f"{valor:.1f}".replace(".", ",")


def _kilos_salida(valor):
    redondeado = round(valor)
    if abs(valor - redondeado) < 1e-9:
        return int(redondeado)
    return round(valor, 4)


def _texto(valor):
    if valor is None:
        return ""
    return str(valor).strip()


def _es_numero(valor):
    return isinstance(valor, (int, float)) and not isinstance(valor, bool)


def _parse_kilos(valor):
    """Convierte los kilos de una línea. None si no son un número finito."""
    if isinstance(valor, bool) or valor is None:
        return None
    if isinstance(valor, (int, float)):
        numero = float(valor)
    elif isinstance(valor, str):
        texto = valor.strip().replace(" ", "")
        if not texto:
            return None
        # Una coma decimal («6000,5»). No se interpreta el punto de millares:
        # «6.000» sería 6 kg y lo rechazará el mínimo, no un código inventado.
        if texto.count(",") == 1 and "." not in texto:
            texto = texto.replace(",", ".")
        try:
            numero = float(texto)
        except ValueError:
            return None
    else:
        return None
    if not math.isfinite(numero):
        return None
    return numero


def _entero(valor):
    """Entero exacto, o None. «02» y 2 valen 2. Un bool no es un silo."""
    if isinstance(valor, bool) or valor is None:
        return None
    if isinstance(valor, int):
        return valor
    if isinstance(valor, float):
        if not math.isfinite(valor) or abs(valor - round(valor)) >= 1e-9:
            return None
        return int(round(valor))
    texto = _texto(valor)
    if not texto:
        return None
    signo = ""
    if texto[0] in "+-":
        signo, texto = texto[0], texto[1:]
    if not texto.isdigit():
        return None
    return int(signo + texto)


def _numero(valor):
    """Número finito de un campo de programa (Prevista, Real, desvíos)."""
    if isinstance(valor, bool) or valor is None:
        return None
    if isinstance(valor, (int, float)):
        numero = float(valor)
    elif isinstance(valor, str):
        texto = valor.strip().replace(" ", "")
        if texto.count(",") == 1 and "." not in texto:
            texto = texto.replace(",", ".")
        try:
            numero = float(texto)
        except ValueError:
            return None
    else:
        return None
    if not math.isfinite(numero):
        return None
    return numero


def _partir_granja(valor):
    if isinstance(valor, (list, tuple)):
        codigos = []
        for item in valor:
            codigos.extend(_partir_granja(item))
        return codigos
    texto = _texto(valor)
    if not texto:
        return []
    return [parte.strip() for parte in _SEPARADOR_GRANJAS.split(texto) if parte.strip()]


def _unir_opciones(opciones, limite=8):
    if len(opciones) <= limite:
        return ", ".join(opciones)
    return ", ".join(opciones[:limite]) + "…"


def _circuito_pienso(ficha):
    """Etapa null (o ausente) es MADRES. Cualquier etapa informada es ENGORDE."""
    if ficha.get("Etapa") is None:
        return "MADRES"
    return "ENGORDE"


def _limites_fila(fila):
    """Mínimo y máximo de una fila ENGORDE.

    mínimo = Prevista * (1 - DesvioInf / 100)
    máximo = Prevista * (1 + Desvio / 100)
    La división es real (`/`), no entera.
    """
    prevista = _numero(fila.get("Prevista"))
    real = _numero(fila.get("Real"))
    desvio_inf = _numero(fila.get("DesvioInf"))
    desvio = _numero(fila.get("Desvio"))
    if None in (prevista, real, desvio_inf, desvio):
        return None
    return {
        "prevista": prevista,
        "real": real,
        "minimo": prevista * (1 - desvio_inf / 100.0),
        "maximo": prevista * (1 + desvio / 100.0),
    }


def _fila_de_referencia(filas):
    """Fila de la etapa de la que salen Prevista, Real y los desvíos.

    Es la de mayor Real; si empatan, la primera. ``_limites_de_etapa`` y el
    pendiente del mensaje informativo leen esta misma fila.
    """
    elegida = None
    real_elegido = None
    for fila in filas:
        if not isinstance(fila, dict):
            continue
        limites = _limites_fila(fila)
        if limites is None:
            continue
        if real_elegido is None or limites["real"] > real_elegido:
            elegida = fila
            real_elegido = limites["real"]
    return elegida


def _limites_de_etapa(filas):
    """Límites de una etapa que puede traer varias filas.

    Real es el máximo de las filas (cualquier consumo > 0 cuenta para saber
    la etapa). Prevista y los desvíos salen de la fila que aporta ese Real.
    Los kilos de todos los piensos de la etapa se suman aparte, al pedido.
    """
    fila = _fila_de_referencia(filas)
    if fila is None:
        return None
    return _limites_fila(fila)


# Marca de «no está en la caché del turno». None sería un valor válido.
_SIN_CACHE = object()


def _etapa_actual(por_etapa):
    """La etapa actual es la más alta con Real > 0. Si todas están a 0, es la 1."""
    candidatas = []
    for etapa, filas in por_etapa.items():
        for fila in filas:
            if not isinstance(fila, dict):
                continue
            real = _numero(fila.get("Real"))
            if real is not None and real > 0:
                candidatas.append(etapa)
                break
    if not candidatas:
        return 1
    return max(candidatas)


def _ultima_etapa(por_etapa):
    """Última etapa de ENGORDE.

    La guía prohíbe el pienso medicado en la última etapa y no dice cómo
    reconocerla. Se toma el mayor número de Etapa presente en el programa:
    es el cierre del circuito y no depende del orden de las filas.
    """
    if not por_etapa:
        return None
    return max(por_etapa)


def _etapa_siguiente(por_etapa, actual):
    """Etapa inmediatamente posterior en el programa.

    No se salta a etapas más allá de esa, aunque los kilos de este pedido
    cubrieran también el mínimo de la intermedia. «La siguiente» es una sola.
    """
    posteriores = sorted(etapa for etapa in por_etapa if etapa > actual)
    if not posteriores:
        return None
    return posteriores[0]


class PedidoPiensoAgent:
    AGENT_NAME = "PedidoPienso"
    EXIT_STATES = {"PP_EXIT"}
    INFO_STATES = {
        "PP_INFO_FARMS",
        "PP_INFO_SILOS",
        "PP_INFO_PROGRAM",
        "PP_INFO_PEDIDO",
        "PP_INFO_SIMULAR",
        "PP_INFO_PROGRAMADOS",
        "PP_CANCEL_PROGRAMADO",
        "PP_SANIDAD_INCIDENCIA",
        "PP_SANIDAD_BAJAS",
        "PP_SANIDAD_CERRAR",
        "PP_INFO_SANIDAD",
        "PP_INFO_CONSUMO",
        "PP_INFO_TIEMPO",
        "PP_INFO_PARTE",
        "PP_INFO_PRESENTES",
        "PP_MENSAJE_ENVIAR",
        "PP_INFO_MENSAJES",
        "PP_FICHAR",
        "PP_INFO_UBICACION",
        "PP_INFO_AVISOS",
        "PP_INFO_RECOMENDACIONES",
    }
    ESTADOS_SANIDAD = {
        "PP_SANIDAD_INCIDENCIA", "PP_SANIDAD_BAJAS", "PP_SANIDAD_CERRAR", "PP_INFO_SANIDAD", "PP_INFO_CONSUMO",
    }
    VALID_STATES = {
        "PP_WAITING_REQUEST",
        "PP_CAPTURE",
        "PP_CONFIRM",
        "PP_CREATE",
        "PP_INFO_FARMS",
        "PP_INFO_SILOS",
        "PP_INFO_PROGRAM",
        "PP_INFO_PEDIDO",
        "PP_INFO_SIMULAR",
        "PP_INFO_PROGRAMADOS",
        "PP_CANCEL_PROGRAMADO",
        "PP_SANIDAD_INCIDENCIA",
        "PP_SANIDAD_BAJAS",
        "PP_SANIDAD_CERRAR",
        "PP_INFO_SANIDAD",
        "PP_INFO_CONSUMO",
        "PP_INFO_TIEMPO",
        "PP_INFO_PARTE",
        "PP_INFO_PRESENTES",
        "PP_MENSAJE_ENVIAR",
        "PP_INFO_MENSAJES",
        "PP_FICHAR",
        "PP_INFO_UBICACION",
        "PP_INFO_AVISOS",
        "PP_INFO_RECOMENDACIONES",
        "PP_EXIT",
    }

    # Lecturas a Brain que se cachean unos segundos y se precargan en segundo plano.
    LECTURAS_BRAIN = (
        "get_farms", "get_farm", "get_farm_lots", "get_farm_silos",
        "get_farm_program", "get_piensos",
    )

    def __init__(self, payload, brain_api, logger=None):
        self.payload = payload or {}
        self.brain_api = cached_brain_api(
            brain_api, reads=self.LECTURAS_BRAIN, writes=("create_pedido",)
        )
        self.logger = logger

        self.userMessageText = (self.payload.get("user_text") or "").strip()
        self.prevState = self.load_previous_state()
        self.chatGPTResponse = self.prevState
        self.delete_conversation_requested = False
        # Programa, catálogo y listas ya pedidos en este turno. Un agente atiende
        # un solo turno, así que la caché no se arrastra a la petición siguiente.
        self._consultas_turno = {}
        self._precalentar_brain()

    def _precalentar_brain(self):
        """Pide a Brain, mientras el LLM piensa, lo que este turno va a necesitar."""
        api = self.brain_api
        if not hasattr(api, "prefetch"):
            return
        api.prefetch("get_farms", vigente_only=False)
        api.prefetch("get_piensos")
        try:
            pedidos = self.prevState["ModelParms"]["Pedido"]
            for pedido in pedidos if isinstance(pedidos, list) else []:
                partes = _partir_granja(pedido.get("Granja"))
                if partes:
                    self._precalentar_granja(partes[0])
        except (KeyError, TypeError, AttributeError):
            pass

    def _precalentar_granja(self, codigo):
        """Las cuatro consultas de una granja, en paralelo en vez de una tras otra."""
        api = self.brain_api
        if codigo and hasattr(api, "prefetch"):
            for nombre in ("get_farm", "get_farm_lots", "get_farm_silos", "get_farm_program"):
                api.prefetch(nombre, codigo)

    def run(self):
        raise NotImplementedError("app.py debe orquestar el flujo del agente.")

    def end_conversation(self):
        """Solicita a Brain que elimine el contexto al terminar esta respuesta."""
        self.delete_conversation_requested = True

    def build_default_pedido(self):
        return {
            "Granja": "",
            "FechaPedido": "",
            "LoteGranja": "",
            "Lineas": [],
            "Observaciones": "",
        }

    def build_default_state(self):
        return {
            "ModelName": self.AGENT_NAME,
            "ModelParms": {
                "Pedido": [],
                "Estado": "PP_WAITING_REQUEST",
                "Validado": "No",
            },
            "Message_text": "Hola. Indicame que quieres hacer con el pedido de pienso.",
            "Message_voice": "Hola. Indicame que quieres hacer con el pedido de pienso.",
        }

    def load_previous_state(self):
        previous_state = self.payload.get("previous_state")
        if not isinstance(previous_state, dict):
            return self.build_default_state()

        if str(previous_state.get("ModelName") or "").strip() != self.AGENT_NAME:
            return self.build_default_state()

        return previous_state

    def set_llm_response(self, llm_response):
        self.chatGPTResponse = llm_response

    def log(self, msg, *args):
        if self.logger:
            self.logger.info("PedidoPienso | " + msg, *args)

    # ------------------------------------------------------------------
    # validateResponse: estructura + flujo de estados (Persona 1)
    # ------------------------------------------------------------------
    def validateResponse(self):
        self._info_granja = None
        self._nombres_granja = {}
        self._granja_por_fichaje = None
        self._validar_respuesta()
        # Opcional 5: info de la granja delante de la respuesta, solo el turno
        # en que la granja queda validada por primera vez.
        if self._info_granja and self.chatGPTResponse["ModelParms"].get("Estado") == "PP_CAPTURE":
            texto, voz = self._info_granja
            self.set_message(
                f"{texto} {self.chatGPTResponse.get('Message_text', '')}".strip(),
                f"{voz} {self.chatGPTResponse.get('Message_voice', '')}".strip(),
            )
        # Granja deducida de los fichajes: se dice una vez, al empezar el pedido.
        ubic = self._granja_por_fichaje
        if ubic and self.chatGPTResponse["ModelParms"].get("Estado") in ("PP_CAPTURE", "PP_CONFIRM"):
            aviso = f"Granja: {self._nombre_granja(ubic['granja'])}, donde has fichado a las {self._hora(ubic['desde'])}."
            self.set_message(f"{aviso} {self.chatGPTResponse.get('Message_text', '')}".strip(),
                             f"En {self._nombre_granja(ubic['granja'])}. {self.chatGPTResponse.get('Message_voice', '')}".strip())

    def _validar_respuesta(self):
        respuesta = self.chatGPTResponse if isinstance(self.chatGPTResponse, dict) else {}
        prev_parms = self.prevState.get("ModelParms") or {}
        prev_estado = _texto(prev_parms.get("Estado"))
        prev_pedido = (prev_parms.get("Pedido") or [None])[0]

        model_parms = respuesta.get("ModelParms")
        if not isinstance(model_parms, dict):
            # Respuesta del LLM inservible: conservamos el estado anterior.
            self.chatGPTResponse = copy.deepcopy(self.prevState)
            self.chatGPTResponse.setdefault("ModelParms", {})["Validado"] = "No"
            self.set_message("No te he entendido. ¿Puedes repetirlo?")
            return

        estado = _texto(model_parms.get("Estado")).upper()
        if estado not in self.VALID_STATES:
            estado = "PP_CAPTURE"
        if quiere_salir(self.userMessageText):
            estado = "PP_EXIT"
        elif estado == "PP_WAITING_REQUEST" and pide_parte(self.userMessageText):
            estado = "PP_INFO_PARTE"
        elif estado == "PP_WAITING_REQUEST" and re.search(r"\b(donde estoy|en que granja estoy|donde me ubicas)\b", normalize(self.userMessageText)):
            estado = "PP_INFO_UBICACION"
        elif estado == "PP_WAITING_REQUEST" and pide_fichaje(self.userMessageText):
            estado = "PP_FICHAR"
        elif estado == "PP_WAITING_REQUEST" and INFO_MENSAJE_RE.search(normalize(self.userMessageText)):
            estado = "PP_INFO_MENSAJES"
        elif estado == "PP_WAITING_REQUEST" and MENSAJE_RE.search(normalize(self.userMessageText)):
            estado = "PP_MENSAJE_ENVIAR"
        elif estado == "PP_WAITING_REQUEST" and pide_presentes(self.userMessageText):
            estado = "PP_INFO_PRESENTES"
        elif estado == "PP_WAITING_REQUEST" and pide_recomendaciones(self.userMessageText):
            estado = "PP_INFO_RECOMENDACIONES"
        elif estado == "PP_WAITING_REQUEST" and pide_avisos(self.userMessageText):
            estado = "PP_INFO_AVISOS"

        self.chatGPTResponse = {
            "ModelName": self.AGENT_NAME,
            "ModelParms": {
                "Pedido": model_parms.get("Pedido") if isinstance(model_parms.get("Pedido"), list) else [],
                "Estado": estado,
                "Validado": "No",
                "Programado": "",
            },
            "Message_text": _texto(respuesta.get("Message_text")),
            "Message_voice": _texto(respuesta.get("Message_voice")),
        }
        parms = self.chatGPTResponse["ModelParms"]
        # Última granja de la que se pidió la alerta: «¿qué me recomiendas?» se refiere a ella.
        if _texto(prev_parms.get("UltimaGranja")):
            parms["UltimaGranja"] = _texto(prev_parms.get("UltimaGranja"))
        self._programado = None
        self._programado_id = _texto(model_parms.get("ProgramadoId"))

        if estado == "PP_EXIT":
            return
        if estado in self.INFO_STATES:
            parms["Programado"] = _texto(prev_parms.get("Programado"))
        else:
            # Pedido programado: «créalo mañana a las 8» -> ModelParms.Programado.
            programado = _texto(model_parms.get("Programado"))
            if programado:
                momento, error = programados.interpretar(programado)
                if error:
                    return self._capturar(error)
                self._programado = momento
                parms["Programado"] = momento.strftime(programados.FORMATO)
        if estado in self.INFO_STATES:
            # Las consultas no tocan el pedido en curso. La granja por la que se
            # pregunta llega en el Pedido del LLM y solo se usa para la consulta.
            consultado = next((p for p in parms["Pedido"] if isinstance(p, dict)), {})
            self._granja_consulta = _texto(consultado.get("Granja"))
            # Simulación: el pedido hipotético solo vive en este turno; el pedido
            # en curso se restaura intacto justo debajo.
            self._simulacion = copy.deepcopy(consultado) if estado == "PP_INFO_SIMULAR" else None
            # Fichaje por voz: entrada o salida.
            self._fichaje = model_parms.get("Fichaje") if isinstance(model_parms.get("Fichaje"), dict) else {}
            # Mensajes a otros trabajadores: para quién, qué texto y por qué rol.
            self._mensaje = model_parms.get("Mensaje") if isinstance(model_parms.get("Mensaje"), dict) else {}
            # Libro sanitario: síntomas, afectados, bajas y causa que dicta el usuario.
            self._sanidad = model_parms.get("Sanidad") if isinstance(model_parms.get("Sanidad"), dict) else {}
            parms["Pedido"] = copy.deepcopy(prev_parms.get("Pedido") or [])
            # Al acabar la consulta se vuelve a donde estaba (p. ej. PP_CONFIRM).
            self._estado_previo = (
                prev_estado if prev_estado in ("PP_CAPTURE", "PP_CONFIRM") else "PP_WAITING_REQUEST",
                _texto(prev_parms.get("Validado")) or "No",
            )
            return
        if estado == "PP_WAITING_REQUEST" and not parms["Pedido"]:
            if not self.chatGPTResponse["Message_text"]:
                self.set_message("¿Quieres hacer un pedido de pienso? Dime la granja.")
            return

        # Confirmar un pedido partido: el LLM puede devolver solo la primera entrega
        # (el prompt le pide un solo pedido). Quien confirma no cambia nada: se
        # recupera la lista completa del estado previo.
        lista_previa = [p for p in (prev_parms.get("Pedido") or []) if isinstance(p, dict)]
        if (
            estado == "PP_CREATE"
            and prev_estado == "PP_CONFIRM"
            and len(lista_previa) > 1
            and len(parms["Pedido"]) != len(lista_previa)
        ):
            parms["Pedido"] = copy.deepcopy(lista_previa)

        # Regla 1: una sola granja por pedido.
        pedidos = [p for p in parms["Pedido"] if isinstance(p, dict)]
        granjas = {_texto(p.get("Granja")) for p in pedidos if _texto(p.get("Granja"))}
        if len(granjas) > 1:
            parms["Pedido"] = copy.deepcopy(prev_parms.get("Pedido") or [])
            return self._capturar("Un pedido solo puede ser de una granja. ¿Para cuál lo hacemos?")

        # Un pedido grande ya partido llega como lista. No nos quedamos solo con el primero.
        if len(pedidos) > 1:
            return self._flujo_varios(pedidos, estado, prev_estado, prev_parms, prev_pedido)

        pedido = self._normalizar_pedido(pedidos[0] if pedidos else self.build_default_pedido())
        parms["Pedido"] = [pedido]

        # Sin granja dicha: la granja en la que ha fichado quien lleva el reloj (Tempo).
        prev_sin_granja = not (isinstance(prev_pedido, dict) and _texto(prev_pedido.get("Granja")))
        if not pedido["Granja"] and estado in ("PP_CAPTURE", "PP_CONFIRM", "PP_CREATE") and prev_sin_granja:
            ubic = self._mi_ubicacion()
            if ubic:
                pedido["Granja"] = ubic["granja"]
                self._granja_por_fichaje = ubic

        # Regla 7: matching de voz a códigos oficiales. Primero la granja.
        aclaracion = self._resolver_granja(pedido)
        if aclaracion:
            return self._capturar(aclaracion)
        if not pedido["Granja"]:
            return self._capturar(None if self.chatGPTResponse["Message_text"] else "¿Para qué granja es el pedido?")

        # Granja vigente y lote (reglas 3 y 4) antes de mirar piensos y silos.
        cabecera = self.validatePedido(dict(pedido, Lineas=[]))
        granja_previa = _texto((prev_pedido or {}).get("Granja")) if isinstance(prev_pedido, dict) else ""
        if not cabecera["ok"] and cabecera.get("campo") in ("Granja", "LoteGranja"):
            # La granja ya es válida si lo que falla es el lote (varios o ninguno
            # activo): su mensaje informativo sale antes de preguntarlo.
            if cabecera.get("campo") == "LoteGranja" and pedido["Granja"] != granja_previa:
                self._info_granja = self._mensaje_info_granja(pedido["Granja"])
            return self._capturar(cabecera["motivo"], cabecera.get("voz"))
        if pedido["Granja"] != granja_previa:
            self._info_granja = self._mensaje_info_granja(pedido["Granja"])

        aclaracion = self._resolver_lineas(pedido)
        if aclaracion:
            return self._capturar(aclaracion)

        falta = self._siguiente_dato(pedido)

        # Reglas de negocio (Persona 3). Valida granja y lote aunque falten líneas.
        resultado = self.validatePedido(pedido)
        if not resultado["ok"]:
            if falta and resultado.get("campo") not in ("Granja", "LoteGranja"):
                # Lo que falla es solo que el pedido está incompleto: pedimos el dato.
                return self._capturar(None if self.chatGPTResponse["Message_text"] else falta)
            return self._capturar(*self._motivo_con_sugerencia(resultado, pedido))
        if falta:
            return self._capturar(None if self.chatGPTResponse["Message_text"] else falta)

        # Pedido completo y válido. Si pasaba de 27000 kg, resultado["pedido"] es la lista.
        self._cerrar_validado(resultado, estado, prev_estado, prev_parms)

    def _flujo_varios(self, pedidos, estado, prev_estado, prev_parms, prev_pedido):
        """Varios pedidos de la misma granja: el caso del pedido ya partido."""
        normalizados = []
        for bruto in pedidos:
            pedido = self._normalizar_pedido(bruto)
            aclaracion = self._resolver_granja(pedido)
            if aclaracion:
                return self._capturar(aclaracion)
            if not pedido["Granja"]:
                return self._capturar("¿Para qué granja es el pedido?")
            aclaracion = self._resolver_lineas(pedido)
            if aclaracion:
                return self._capturar(aclaracion)
            falta = self._siguiente_dato(pedido)
            if falta:
                self.chatGPTResponse["ModelParms"]["Pedido"] = [pedido]
                return self._capturar(falta)
            normalizados.append(pedido)
        granja = normalizados[0]["Granja"]
        granja_previa = _texto((prev_pedido or {}).get("Granja")) if isinstance(prev_pedido, dict) else ""
        if granja != granja_previa:
            self._info_granja = self._mensaje_info_granja(granja)
        resultado = self.validatePedido(normalizados)
        if not resultado["ok"]:
            self.chatGPTResponse["ModelParms"]["Pedido"] = normalizados
            return self._capturar(*self._motivo_con_sugerencia(resultado, normalizados[0]))
        self._cerrar_validado(resultado, estado, prev_estado, prev_parms)

    def _cerrar_validado(self, resultado, estado, prev_estado, prev_parms):
        """Guarda el pedido (o la lista partida), resume y solo crea si no cambió."""
        parms = self.chatGPTResponse["ModelParms"]
        pedidos_ok = resultado["pedido"]
        if not isinstance(pedidos_ok, list):
            pedidos_ok = [pedidos_ok]
        parms["Pedido"] = pedidos_ok
        parms["Validado"] = "Si"
        prev_lista = [p for p in (prev_parms.get("Pedido") or []) if isinstance(p, dict)]
        confirmado = (
            estado == "PP_CREATE"
            and prev_estado == "PP_CONFIRM"
            and _texto(prev_parms.get("Validado")) == "Si"
            and bool(prev_lista)
            and self._clave_lista(prev_lista) == self._clave_lista(pedidos_ok)
            and _texto(prev_parms.get("Programado")) == _texto(parms.get("Programado"))
        )
        if confirmado:
            parms["Estado"] = "PP_CREATE"
            return
        parms["Estado"] = "PP_CONFIRM"
        if len(pedidos_ok) == 1:
            texto, voz = self._resumen(pedidos_ok[0])
        else:
            texto, voz = self._resumen_pedidos(pedidos_ok)
        if getattr(self, "_programado", None):
            cuando = _cuando(self._programado)
            texto = texto.replace("¿Lo confirmo?", f"Lo crearé el {cuando}. ¿Lo programo?")
            voz = voz.replace("¿Lo confirmo?", f"Lo crearé el {cuando}. ¿Lo programo?")
        self.set_message(texto, voz)

    def _clave_lista(self, pedidos):
        return tuple(self._clave_pedido(pedido) for pedido in pedidos)

    def _capturar(self, mensaje, voz=None):
        parms = self.chatGPTResponse["ModelParms"]
        parms["Estado"] = "PP_CAPTURE"
        parms["Validado"] = "No"
        if mensaje:
            self.set_message(mensaje, voz)
        elif not self.chatGPTResponse.get("Message_text"):
            self.set_message("¿Qué más necesitas en el pedido?")

    def _normalizar_pedido(self, pedido):
        base = self.build_default_pedido()
        for campo in ("Granja", "FechaPedido", "LoteGranja", "Observaciones"):
            base[campo] = _texto(pedido.get(campo))
        lineas = []
        for linea in pedido.get("Lineas") or []:
            if not isinstance(linea, dict):
                continue
            repartos = []
            for reparto in linea.get("LineasPienso") or []:
                if not isinstance(reparto, dict):
                    continue
                kilos, silo = _texto(reparto.get("Kilos")), _texto(reparto.get("Silo"))
                if kilos or silo:
                    repartos.append({"Kilos": kilos, "Silo": silo})
            pienso = _texto(linea.get("Pienso"))
            if pienso or repartos:
                lineas.append({"Pienso": pienso, "LineasPienso": repartos})
        base["Lineas"] = lineas
        return base

    def _clave_pedido(self, pedido):
        """Forma comparable de un pedido, para saber si cambió entre turnos."""
        p = self._normalizar_pedido(pedido)
        return (
            p["Granja"], p["FechaPedido"], p["LoteGranja"], p["Observaciones"],
            tuple(
                (l["Pienso"], tuple((_parse_kilos(r["Kilos"]), _texto(r["Silo"])) for r in l["LineasPienso"]))
                for l in p["Lineas"]
            ),
        )

    # ------------------------------------------------------------------
    # Matching (regla 7)
    # ------------------------------------------------------------------
    def _resolver_granja(self, pedido):
        """Sustituye granja y lote por sus códigos oficiales.
        Devuelve un mensaje de aclaración si no se puede resolver."""
        if pedido["Granja"]:
            try:
                farms = self.brain_api["get_farms"](vigente_only=False).get("farms") or []
            except Exception as exc:
                self.log("error consultando granjas: %s", exc)
                return MSG_BRAIN_CAIDO
            res = match_granja(pedido["Granja"], farms)
            texto = pedido["Granja"]
            self._nombres_granja = {_texto(f.get("Granja")): _texto(f.get("Nombre")) for f in farms}
            if res["status"] == "ok":
                pedido["Granja"] = res["value"]
                self._precalentar_granja(res["value"])
            elif res["status"] == "ambiguous":
                nombres = {_texto(f.get("Granja")): _texto(f.get("Nombre")) for f in farms}
                ops = ", ".join(f"{c} {nombres.get(c, '')}".strip() for c in res["candidates"])
                pedido["Granja"] = ""
                return f"Hay varias granjas parecidas: {ops}. ¿Cuál es?"
            else:
                pedido["Granja"] = ""
                return f"No encuentro la granja «{texto}». ¿Me dices el código o el nombre?"
        if pedido["Granja"] and pedido["LoteGranja"]:
            self._normalizar_lote(pedido)
        return None

    def _resolver_lineas(self, pedido):
        """Sustituye pienso y silo por sus códigos oficiales."""
        if any(l["Pienso"] for l in pedido["Lineas"]):
            try:
                piensos = self.brain_api["get_piensos"]().get("piensos") or []
            except Exception as exc:
                self.log("error consultando piensos: %s", exc)
                return MSG_BRAIN_CAIDO
            for linea in pedido["Lineas"]:
                if not linea["Pienso"]:
                    continue
                texto = linea["Pienso"]
                res = match_pienso(texto, piensos)
                if res["status"] == "ok":
                    linea["Pienso"] = res["value"]
                elif res["status"] == "ambiguous":
                    linea["Pienso"] = ""
                    return f"«{texto}» puede ser {', '.join(res['candidates'])}. ¿Cuál?"
                else:
                    linea["Pienso"] = ""
                    return f"No encuentro el pienso «{texto}». ¿Me dices el código?"

        repartos = [r for l in pedido["Lineas"] for r in l["LineasPienso"] if r["Silo"]]
        if repartos:
            if not pedido["Granja"]:
                return "Primero dime la granja."
            try:
                silos = self.brain_api["get_farm_silos"](pedido["Granja"]).get("silos") or []
            except Exception as exc:
                self.log("error consultando silos: %s", exc)
                return MSG_BRAIN_CAIDO
            for reparto in repartos:
                texto = reparto["Silo"]
                res = match_silo(texto, silos)
                if res["status"] == "ok":
                    reparto["Silo"] = res["value"]
                else:
                    reparto["Silo"] = ""
                    disponibles = ", ".join(_texto(s.get("Silo")) for s in silos)
                    return f"El silo «{texto}» no es de esta granja. Silos: {disponibles}."
        return None

    def _normalizar_lote(self, pedido):
        """«lote tres» -> «03» si coincide en número con un lote activo.
        Ninguno, varios o no activo lo decide validatePedido (regla 4)."""
        numero = normalize(pedido["LoteGranja"]).replace("lote", "").strip()
        if not numero.isdigit():
            return
        try:
            lotes = self.brain_api["get_farm_lots"](pedido["Granja"]).get("lots") or []
        except Exception:
            return
        activos = [_texto(l.get("Lote")) for l in lotes if l.get("Estado") is True]
        coinciden = [l for l in activos if l.isdigit() and int(l) == int(numero)]
        if len(coinciden) == 1:
            pedido["LoteGranja"] = coinciden[0]

    def _siguiente_dato(self, pedido):
        """Pregunta del siguiente dato que falta (sin contar el lote), o None."""
        if not pedido["Granja"]:
            return "¿Para qué granja es el pedido?"
        if not pedido["Lineas"]:
            return "¿Qué pienso quieres pedir?"
        for linea in pedido["Lineas"]:
            if not linea["Pienso"]:
                return "¿Qué pienso es?"
            if not linea["LineasPienso"]:
                return f"¿Cuántos kilos de {linea['Pienso']} y en qué silo?"
            for reparto in linea["LineasPienso"]:
                kilos = kilos_hablados(reparto["Kilos"])
                if kilos is None:
                    return f"¿Cuántos kilos de {linea['Pienso']}?"
                reparto["Kilos"] = str(_kilos_salida(kilos))
                if not reparto["Silo"]:
                    return f"¿En qué silo van los {_fmt_kg(kilos)} kg de {linea['Pienso']}?"
        if not pedido["FechaPedido"]:
            # Vacía: la fecha del mensaje, o la entrega automática si no dijo ninguna.
            programado = getattr(self, "_programado", None)
            if programado:
                # Programado: la entrega cuenta desde que se cree, no desde ahora
                # (y «mañana a las 8» es la hora de creación, no la de entrega).
                pedido["FechaPedido"] = fecha_entrega(None, ahora=programado) or ""
            else:
                pedido["FechaPedido"] = fecha_entrega(self.userMessageText) or fecha_entrega(None) or ""
            if not pedido["FechaPedido"]:
                return "No he podido calcular la fecha de entrega. ¿Qué día la quieres?"
            return None
        if _es_fecha_laborable(pedido["FechaPedido"]):
            return None
        interpretada = fecha_entrega(pedido["FechaPedido"])
        if not interpretada:
            pedido["FechaPedido"] = ""
            return "No entiendo la fecha de entrega. ¿Qué día la quieres?"
        pedido["FechaPedido"] = interpretada
        return None

    def _resumen(self, pedido):
        total = 0
        partes = []
        for linea in pedido["Lineas"]:
            repartos = []
            for r in linea["LineasPienso"]:
                kilos = _parse_kilos(r["Kilos"])
                total += kilos
                repartos.append(f"{_fmt_kg(kilos)} kg silo {r['Silo']}")
            partes.append(f"{linea['Pienso']}: {', '.join(repartos)}")
        fecha = pedido["FechaPedido"]
        fecha_txt = f"{fecha[6:8]}/{fecha[4:6]}/{fecha[0:4]}" if len(fecha) == 8 else fecha
        nombre = getattr(self, "_nombres_granja", {}).get(pedido["Granja"])
        texto = (
            f"Granja {pedido['Granja']}{' ' + nombre if nombre else ''}, lote {pedido['LoteGranja']}, entrega {fecha_txt}. "
            + ". ".join(partes)
            + f". Total {_fmt_kg(total)} kg."
            + (f" Obs: {pedido['Observaciones']}." if pedido["Observaciones"] else "")
            + " ¿Lo confirmo?"
        )
        destino = nombre or f"la granja {pedido['Granja']}"
        voz = f"Pedido de {_fmt_kg(total)} kilos para {destino}. ¿Lo confirmo?"
        return texto, voz

    @staticmethod
    def _lineas_compactas(pedido):
        """«CC-21 1500 kg silo 1; CC-31 14000 kg silos 1, 2 y 3» y el total.
        Agrupa por pienso para que quepa en la pantalla del reloj."""
        orden, kilos, silos = [], {}, {}
        for linea in pedido["Lineas"]:
            pienso = linea["Pienso"]
            if pienso not in kilos:
                orden.append(pienso)
                kilos[pienso], silos[pienso] = 0.0, []
            for reparto in linea["LineasPienso"]:
                kilos[pienso] += _parse_kilos(reparto["Kilos"]) or 0
                if reparto["Silo"] not in silos[pienso]:
                    silos[pienso].append(reparto["Silo"])
        partes = []
        for pienso in orden:
            lista = silos[pienso]
            if len(lista) == 1:
                donde = f"silo {lista[0]}"
            else:
                donde = "silos " + ", ".join(lista[:-1]) + f" y {lista[-1]}"
            partes.append(f"{pienso} {_fmt_kg(kilos[pienso])} kg {donde}")
        return "; ".join(partes), sum(kilos.values())

    def _resumen_pedidos(self, pedidos):
        """Resumen corto de las entregas en que se parte un pedido grande."""
        compactos = [self._lineas_compactas(p) for p in pedidos]
        total = sum(kg for _, kg in compactos)
        fechas = {p.get("FechaPedido") for p in pedidos}
        fecha = fechas.pop() if len(fechas) == 1 else ""
        fecha_txt = f", entrega {fecha[6:8]}/{fecha[4:6]}" if len(fecha) == 8 else ""
        n = len(pedidos)
        cabecera = f"Granja {pedidos[0]['Granja']}{fecha_txt}. "

        if len({texto for texto, _ in compactos}) == 1:
            texto_lineas, kg = compactos[0]
            texto = f"{cabecera}Lo parto en {n} pedidos iguales de {_fmt_kg(kg)} kg: {texto_lineas}."
        else:
            bloques = " ".join(f"{i}) {t} ({_fmt_kg(kg)} kg)." for i, (t, kg) in enumerate(compactos, 1))
            texto = f"{cabecera}Lo parto en {n} pedidos: {bloques}"
        aviso, aviso_voz = self._aviso_silos_compartidos(pedidos)
        texto += f" Total {_fmt_kg(total)} kg.{aviso} ¿Lo confirmo?"
        voz = f"Lo parto en {n} pedidos, {_fmt_kg(total)} kilos en total.{aviso_voz} ¿Lo confirmo?"
        return texto, voz

    def _aviso_silos_compartidos(self, pedidos):
        """Avisa si las entregas de un mismo día mandan a un silo más de lo que admite.

        Brain no da el stock del silo, así que no se rechaza: se dice en voz alta
        para que el usuario decida (más silos, o entregas otro día)."""
        if len({p.get("FechaPedido") for p in pedidos}) != 1:
            return "", ""
        try:
            silos, error = self._consultar_lista("get_farm_silos", "silos", pedidos[0]["Granja"])
        except Exception:
            return "", ""
        if error:
            return "", ""
        capacidad = {}
        for silo in silos or []:
            numero = _entero(silo.get("Silo"))
            if numero is not None and _numero(silo.get("Capacidad")):
                capacidad[str(numero)] = _numero(silo.get("Capacidad"))
        por_silo = {}
        for pedido in pedidos:
            for linea in pedido["Lineas"]:
                for reparto in linea["LineasPienso"]:
                    clave = str(reparto["Silo"])
                    por_silo[clave] = por_silo.get(clave, 0.0) + (_parse_kilos(reparto["Kilos"]) or 0.0)
        pasados = [
            (silo, suma) for silo, suma in sorted(por_silo.items())
            if silo in capacidad and _mayor(suma, capacidad[silo])
        ]
        if not pasados:
            return "", ""
        partes = ", ".join(
            f"el silo {silo} recibiría {_fmt_kg(suma)} kg y admite {_fmt_kg(capacidad[silo])}"
            for silo, suma in pasados
        )
        return f" Ojo: {partes} el mismo día.", " Ojo: un silo recibe varias entregas el mismo día."


    # ------------------------------------------------------------------
    # processResponse: efectos reales (Persona 1)
    # ------------------------------------------------------------------
    def processResponse(self):
        parms = self.chatGPTResponse.get("ModelParms") or {}
        estado = parms.get("Estado")

        if estado == "PP_EXIT":
            parms["Pedido"] = []
            parms["Validado"] = "No"
            self.set_message("Salgo del pedido de pienso. ¡Hasta luego!", "Hasta luego.")
            self.end_conversation()
            return

        if estado in self.INFO_STATES:
            self.handle_info_state(estado)
            return

        if estado != "PP_CREATE":
            return  # captura, confirmación o error: nunca se crea nada

        pedidos = [p for p in (parms.get("Pedido") or []) if isinstance(p, dict)]
        if parms.get("Validado") != "Si" or not pedidos:
            parms["Estado"] = "PP_CAPTURE"
            self.set_message("El pedido no está validado todavía.")
            return

        # Revalidación justo antes de crear. Un pedido grande puede volver partido.
        trozos = []
        for pedido in pedidos:
            resultado = self.validatePedido(pedido)
            if not resultado["ok"]:
                parms["Estado"] = "PP_CAPTURE"
                parms["Validado"] = "No"
                self.set_message(*self._motivo_con_sugerencia(resultado, pedido))
                return
            pedido_ok = resultado["pedido"]
            trozos.extend(pedido_ok if isinstance(pedido_ok, list) else [pedido_ok])

        if _texto(parms.get("Programado")):
            return self._programar(parms, trozos)

        ids = []
        kilos_suma = 0.0
        ultimo = None
        for trozo in trozos:
            try:
                creado = self.createPedido(trozo)
            except Exception as exc:  # el helper lanza si Brain falla
                self.log("error creando pedido: %s", exc)
                self._quedan_por_crear(parms, trozos, ids)
                aviso = f"He creado {', '.join(ids)}. " if ids else ""
                self.set_message(
                    aviso + "No he podido crear el pedido. ¿Lo intento otra vez?",
                    "No he podido crearlo.",
                )
                return
            info = (creado or {}).get("pedido") or {}
            pedido_id = info.get("pedido_id")
            if pedido_id is None:
                self._quedan_por_crear(parms, trozos, ids)
                aviso = f"He creado {', '.join(ids)}. " if ids else ""
                self.set_message(aviso + "Brain no ha confirmado el pedido. ¿Lo intento otra vez?")
                return
            ids.append(str(pedido_id))
            kilos = _parse_kilos(info.get("kilos_totales"))
            if kilos:
                kilos_suma += kilos
            ultimo = creado

        if len(ids) == 1:
            kilos_txt = f" de {_fmt_kg(kilos_suma)} kg" if kilos_suma else ""
            self.set_message(f"Pedido {ids[0]}{kilos_txt} creado.", f"Pedido {ids[0]} creado.")
        else:
            self.set_message(
                f"Pedidos {', '.join(ids)} creados, {_fmt_kg(kilos_suma)} kg.",
                f"Creados {len(ids)} pedidos.",
            )
        parms["Pedido"] = []
        parms["Validado"] = "No"
        parms["Estado"] = "PP_WAITING_REQUEST"
        if self.should_end_conversation_after_create(ultimo):
            self.end_conversation()

    def _quedan_por_crear(self, parms, trozos, ids):
        """Tras un fallo parcial deja en el estado solo las entregas que faltan.

        Si se reintentara la lista entera, las ya creadas saldrían otra vez y
        Brain tendría entregas duplicadas. Sigue en confirmación y validado: al
        decir «sí» se crean solo las pendientes."""
        parms["Pedido"] = list(trozos[len(ids):])
        parms["Estado"] = "PP_CONFIRM"

    def validatePedido(self, pedido):
        """Valida las reglas de negocio de un pedido. No crea nada ni cierra el agente.

        Recibe un pedido (dict) con la estructura oficial, o la lista ``Pedido``.
        Una lista de un solo elemento se valida como ese pedido. Varios elementos
        solo son válidos si todos son de la misma granja y cada uno cumple las
        reglas; si hay más de una granja, se rechaza. Un pedido de más de
        27000 kg se parte en varios: ``pedido`` es entonces una lista y cada
        elemento cumple el mínimo, el máximo, el silo y el resto de reglas.

        No lee ``Validado`` ni ``Estado``. No modifica ``chatGPTResponse``, no
        llama a ``set_message``, no llama a ``create_pedido`` y no llama a
        ``end_conversation``. Quien orquesta el flujo decide el estado: si el
        resultado no es válido, hay que quedarse en captura y enseñar el motivo.

        Devuelve siempre un dict con estas claves:

        - ``ok``: True solo si el pedido ya cumple todas las reglas obligatorias.
        - ``codigo``: ``ok`` o un código estable de rechazo (``granja_no_vigente``,
          ``lote_multiple``, ``silo_capacidad``, ``pienso_etapa``, ``kilos_minimo``…).
        - ``motivo``: frase corta en castellano para la pantalla. Vacía si ``ok``.
        - ``voz``: frase aún más corta para el reloj. Vacía si ``ok``.
          Quien responde puede usar ``set_message(motivo, voz)``.
        - ``campo``: dato a corregir (``Granja``, ``LoteGranja``, ``Pienso``,
          ``Silo``, ``Kilos``, ``Lineas`` o ``Pedido``), o None.
        - ``opciones``: lotes activos cuando hay que elegir. Si no, lista vacía.
        - ``aclaracion``: True cuando no se rechaza un dato malo, sino que hay
          que elegir (varios lotes activos). Tampoco entonces se crea ni se cierra.
        - ``pedido``: pedido normalizado si ``ok`` (o lista, si la entrada era
          una lista de varios). None si no es válido. Códigos oficiales:
          ``Granja``, ``LoteGranja`` y ``Pienso`` como en Brain; ``Silo`` como
          string del id; ``Kilos`` como int si es entero y si no como float.
          ``FechaPedido`` vacía se conserva: la rellena el flujo con
          ``fecha_entrega``. Si viene informada, tiene que ser un YYYYMMDD
          laborable (lunes a viernes).
        - ``contexto``: ``tipo_granja``, ``etapa_actual`` (None en MADRES) y
          ``lote`` cuando ya se conocen. En una lista de varios pedidos válidos,
          ``contexto`` es la lista de contextos.

        Los códigos de granja, pienso y silo tienen que ser ya los oficiales.
        Aquí no se hace matching de voz: un nombre que no esté en el catálogo
        se rechaza para que se corrija el código.
        """
        if isinstance(pedido, list):
            return self._validar_lista_pedidos(pedido)
        if not isinstance(pedido, dict):
            return _rechazo(
                "pedido_invalido",
                "El pedido no tiene el formato esperado. Repite los datos.",
                "Repite el pedido.",
                "Pedido",
            )
        mezcla = self._rechazo_si_mezcla_granjas(pedido)
        if mezcla:
            return mezcla
        return self._validar_un_pedido(pedido)

    def _validar_lista_pedidos(self, pedidos):
        if not pedidos:
            return _rechazo(
                "pedido_invalido",
                "No hay ningún pedido. Indica los datos del pedido.",
                "No hay ningún pedido.",
                "Pedido",
            )
        if not all(isinstance(item, dict) for item in pedidos):
            return _rechazo(
                "pedido_invalido",
                "El pedido no tiene el formato esperado. Repite los datos.",
                "Repite el pedido.",
                "Pedido",
            )
        codigos = []
        for item in pedidos:
            mezcla = self._rechazo_si_mezcla_granjas(item)
            if mezcla:
                return mezcla
            partes = _partir_granja(item.get("Granja"))
            if partes:
                codigos.append(partes[0])
        distintos = []
        for codigo in codigos:
            if codigo not in distintos:
                distintos.append(codigo)
        if len(distintos) > 1:
            return _rechazo(
                "granja_multiple",
                "Un pedido solo puede llevar una granja. Indica una sola.",
                "Indica una sola granja.",
                "Granja",
            )
        if len(pedidos) == 1:
            return self._validar_un_pedido(pedidos[0])

        normalizados = []
        contextos = []
        for item in pedidos:
            resultado = self._validar_un_pedido(item)
            if not resultado["ok"]:
                return resultado
            pedido_ok = resultado["pedido"]
            contexto = resultado["contexto"]
            if isinstance(pedido_ok, list):
                normalizados.extend(pedido_ok)
                contextos.extend(contexto if isinstance(contexto, list) else [contexto] * len(pedido_ok))
            else:
                normalizados.append(pedido_ok)
                contextos.append(contexto)
        aceptado = _aceptar(normalizados, contextos)
        return aceptado

    def _rechazo_si_mezcla_granjas(self, pedido):
        cabecera = _partir_granja(pedido.get("Granja"))
        if len(cabecera) > 1:
            return _rechazo(
                "granja_multiple",
                "Un pedido solo puede llevar una granja. Indica una sola.",
                "Indica una sola granja.",
                "Granja",
            )
        extra = []
        for linea in self._grupos_linea(pedido):
            if isinstance(linea, dict) and "Granja" in linea:
                extra.extend(_partir_granja(linea.get("Granja")))
            if not isinstance(linea, dict):
                continue
            sublineas = linea.get("LineasPienso")
            if not isinstance(sublineas, list):
                continue
            for sub in sublineas:
                if isinstance(sub, dict) and "Granja" in sub:
                    extra.extend(_partir_granja(sub.get("Granja")))
        oficiales = {codigo for codigo in cabecera}
        if any(codigo not in oficiales for codigo in extra):
            return _rechazo(
                "granja_multiple",
                "Un pedido solo puede llevar una granja. Indica una sola.",
                "Indica una sola granja.",
                "Granja",
            )
        return None

    def _grupos_linea(self, pedido):
        lineas = pedido.get("Lineas", [])
        if not isinstance(lineas, list):
            return []
        return lineas

    def _validar_un_pedido(self, pedido, programa_ya_validado=False):
        # La cabecera ya no trae varias granjas: _rechazo_si_mezcla_granjas
        # se ha ejecutado antes. Si aun así quedara un separador suelto,
        # nos quedamos con el único código.
        partes = _partir_granja(pedido.get("Granja"))
        if not partes:
            return _rechazo(
                "granja_vacia",
                "Falta la granja. Indica el código de la granja.",
                "Indica la granja.",
                "Granja",
            )
        codigo_granja = partes[0]
        self._precalentar_granja(codigo_granja)

        lineas = pedido.get("Lineas", [])
        if lineas is None:
            lineas = []
        if not isinstance(lineas, list):
            return _rechazo(
                "pedido_invalido",
                "El pedido no tiene el formato esperado. Repite los datos.",
                "Repite el pedido.",
                "Pedido",
            )

        farm, error = self._buscar_granja(codigo_granja)
        if error:
            return error
        granja_oficial = _texto(farm.get("Granja"))
        if farm.get("Vigente") is not True:
            # get_farms() por defecto oculta las no vigentes. get_farm sí las
            # devuelve, y solo Vigente True cuenta como vigente.
            return _rechazo(
                "granja_no_vigente",
                "La granja no está vigente. Indica otra granja.",
                "Esa granja no está vigente.",
                "Granja",
            )

        lote_oficial, error = self._resolver_lote(granja_oficial, pedido.get("LoteGranja"))
        if error:
            return error

        if len(lineas) == 0:
            return _rechazo(
                "lineas_vacias",
                "Faltan el pienso, los kilos y el silo. Indícalos.",
                "Indica pienso, kilos y silo.",
                "Lineas",
                contexto={"tipo_granja": None, "etapa_actual": None, "lote": lote_oficial},
            )

        grupos, error = self._leer_grupos(lineas)
        if error:
            return error

        silos, error = self._consultar_lista("get_farm_silos", "silos", granja_oficial)
        if error:
            return error
        piensos, error = self._consultar_lista("get_piensos", "piensos")
        if error:
            return error
        programa, error = self._consultar_programa(granja_oficial)
        if error:
            return error

        tipo, conflicto = self._resolver_tipo(farm, programa)
        if not tipo:
            if conflicto:
                return _rechazo(
                    "granja_tipo",
                    "El tipo de la granja no coincide con su programa. Indica otra granja.",
                    "El tipo de granja no coincide.",
                    "Granja",
                )
            return _rechazo(
                "granja_tipo",
                "No reconozco el tipo de esta granja. Indica otra granja.",
                "No reconozco el tipo de granja.",
                "Granja",
            )

        indice_piensos = self._indice_piensos(piensos)
        indice_silos = self._indice_silos(silos, granja_oficial)
        error = self._resolver_codigos_linea(grupos, indice_piensos, indice_silos)
        if error:
            return error
        if _mayor(_suma_grupos(grupos), KILOS_MAXIMO_PEDIDO):
            return self._validar_pedido_grande(
                pedido, programa, tipo, granja_oficial, lote_oficial, grupos
            )
        error = self._validar_capacidad_silos(grupos)
        if error:
            return error

        etapa_actual = None
        if not programa_ya_validado:
            filas = self._filas_de_la_granja(programa.get("rows") or [], granja_oficial)
            if not filas:
                return _rechazo(
                    "programa_invalido",
                    "No hay programa de alimentación para esta granja. Indica otra granja.",
                    "Esta granja no tiene programa.",
                    "Granja",
                )

            if tipo == "MADRES":
                error = self._validar_programa_madres(grupos, filas)
            else:
                error, etapa_actual = self._validar_programa_engorde(grupos, filas)
            if error:
                return error

        error = self._validar_total_kilos(grupos)
        if error:
            return error
        error = self._validar_fecha_entrega(pedido.get("FechaPedido"))
        if error:
            return error

        pedido_ok = self._pedido_normalizado(pedido, granja_oficial, lote_oficial, grupos)
        contexto = {
            "tipo_granja": tipo,
            "etapa_actual": etapa_actual,
            "lote": lote_oficial,
        }
        return _aceptar(pedido_ok, contexto)

    def _buscar_granja(self, codigo):
        """Localiza la granja por código oficial.

        Una excepción de get_farm se trata como granja inexistente: el helper
        de Brain responde así cuando el código no existe. No se usa get_farms()
        con el filtro por defecto, porque ese filtro no devuelve las no vigentes
        y una granja no vigente parecería inexistente.
        """
        funcion = self._funcion_brain("get_farm")
        if funcion is None:
            return None, self._fallo_consulta()
        try:
            resultado = funcion(codigo)
        except Exception:
            return None, _rechazo(
                "granja_inexistente",
                "La granja no existe. Indica otra granja.",
                "Esa granja no existe.",
                "Granja",
            )
        farm = None
        if isinstance(resultado, dict):
            if isinstance(resultado.get("farm"), dict):
                farm = resultado["farm"]
            elif "Granja" in resultado:
                farm = resultado
        if not isinstance(farm, dict) or not _texto(farm.get("Granja")):
            return None, _rechazo(
                "granja_inexistente",
                "La granja no existe. Indica otra granja.",
                "Esa granja no existe.",
                "Granja",
            )
        return farm, None

    def _funcion_brain(self, nombre):
        if not isinstance(self.brain_api, dict):
            return None
        funcion = self.brain_api.get(nombre)
        if not callable(funcion):
            return None
        return funcion

    def _fallo_consulta(self):
        return _rechazo(
            "consulta_fallida",
            "No he podido comprobar el pedido. Repite los datos.",
            "No he podido comprobar el pedido.",
            None,
        )

    def _consulta_en_cache(self, clave):
        cache = getattr(self, "_consultas_turno", None)
        if not isinstance(cache, dict) or clave not in cache:
            return _SIN_CACHE
        return cache[clave]

    def _guardar_consulta(self, clave, resultado):
        """Guarda solo consultas correctas. Un fallo no se cachea: el turno puede reintentar."""
        cache = getattr(self, "_consultas_turno", None)
        if isinstance(cache, dict):
            cache[clave] = resultado

    def _consultar_lista(self, nombre, clave, *args):
        clave_cache = ("lista", nombre, args)
        previa = self._consulta_en_cache(clave_cache)
        if previa is not _SIN_CACHE:
            return previa
        funcion = self._funcion_brain(nombre)
        if funcion is None:
            return None, self._fallo_consulta()
        try:
            resultado = funcion(*args) if args else funcion()
        except Exception:
            return None, self._fallo_consulta()
        if not isinstance(resultado, dict) or clave not in resultado:
            return None, self._fallo_consulta()
        valor = resultado[clave]
        if not isinstance(valor, list):
            return None, self._fallo_consulta()
        correcto = (valor, None)
        self._guardar_consulta(clave_cache, correcto)
        return correcto

    def _consultar_programa(self, granja):
        clave_cache = ("programa", granja)
        previa = self._consulta_en_cache(clave_cache)
        if previa is not _SIN_CACHE:
            return previa
        funcion = self._funcion_brain("get_farm_program")
        if funcion is None:
            return None, self._fallo_consulta()
        try:
            resultado = funcion(granja)
        except Exception:
            return None, self._fallo_consulta()
        if not isinstance(resultado, dict):
            return None, self._fallo_consulta()
        programa = resultado.get("program", resultado) if "program" in resultado else resultado
        if not isinstance(programa, dict) or "rows" not in programa:
            return None, self._fallo_consulta()
        if not isinstance(programa.get("rows"), list):
            return None, self._fallo_consulta()
        correcto = (programa, None)
        self._guardar_consulta(clave_cache, correcto)
        return correcto

    def _resolver_tipo(self, farm, programa):
        """Devuelve (tipo, conflicto).

        El circuito sale de TipoGranja o de program_type. Si los dos vienen
        informados y no coinciden, no se elige uno: el pedido se rechaza.
        """
        tipo_granja = _texto(farm.get("TipoGranja")).upper()
        tipo_programa = _texto(programa.get("program_type")).upper()
        validos = {"MADRES", "ENGORDE"}
        granja_ok = tipo_granja in validos
        programa_ok = tipo_programa in validos
        if granja_ok and programa_ok and tipo_granja != tipo_programa:
            return None, True
        tipo = tipo_programa if programa_ok else tipo_granja
        if tipo not in validos:
            return None, False
        return tipo, False

    def _resolver_lote(self, granja, lote_pedido):
        lotes, error = self._consultar_lista("get_farm_lots", "lots", granja)
        if error:
            return None, error
        activos = []
        vistos = set()
        coincide_inactivo = False
        pedido_lote = _texto(lote_pedido)
        for lote in lotes:
            if not isinstance(lote, dict):
                continue
            granja_lote = _texto(lote.get("Granja"))
            if granja_lote and granja_lote != granja:
                continue
            codigo = _texto(lote.get("Lote"))
            if not codigo:
                continue
            if lote.get("Estado") is True:
                clave = codigo.casefold()
                if clave not in vistos:
                    vistos.add(clave)
                    activos.append(codigo)
            elif pedido_lote and codigo.casefold() == pedido_lote.casefold():
                coincide_inactivo = True

        if not activos:
            return None, _rechazo(
                "lote_ninguno",
                "Esta granja no tiene ningún lote activo. Indica otra granja.",
                "No hay lote activo en esta granja.",
                "Granja",
            )

        if not pedido_lote:
            if len(activos) == 1:
                return activos[0], None
            lista = _unir_opciones(activos)
            return None, _rechazo(
                "lote_multiple",
                f"Hay varios lotes activos: {lista}. Indica cuál quieres.",
                "Hay varios lotes. Indica cuál.",
                "LoteGranja",
                opciones=activos,
                aclaracion=True,
            )

        coinciden = [codigo for codigo in activos if codigo.casefold() == pedido_lote.casefold()]
        if len(coinciden) == 1:
            return coinciden[0], None
        lista = _unir_opciones(activos)
        if coincide_inactivo:
            return None, _rechazo(
                "lote_no_activo",
                f"El lote {pedido_lote} no está activo. Elige uno: {lista}.",
                "Ese lote no está activo. Elige otro.",
                "LoteGranja",
                opciones=activos,
            )
        return None, _rechazo(
            "lote_no_oficial",
            f"El lote {pedido_lote} no es de esta granja. Elige uno: {lista}.",
            "Ese lote no es de la granja.",
            "LoteGranja",
            opciones=activos,
        )

    def _leer_grupos(self, lineas):
        grupos = []
        for grupo in lineas:
            if not isinstance(grupo, dict):
                return None, _rechazo(
                    "pedido_invalido",
                    "El pedido no tiene el formato esperado. Repite los datos.",
                    "Repite el pedido.",
                    "Pedido",
                )
            pienso_bruto = grupo.get("Pienso")
            if not _texto(pienso_bruto):
                return None, _rechazo(
                    "pienso_vacio",
                    "Falta el pienso. Indica el código del pienso.",
                    "Indica el pienso.",
                    "Pienso",
                )
            sublineas = grupo.get("LineasPienso")
            if not isinstance(sublineas, list) or len(sublineas) == 0:
                return None, _rechazo(
                    "lineas_vacias",
                    f"El pienso {_texto(pienso_bruto)} no tiene kilos ni silo. Indica kilos y silo.",
                    "Indica kilos y silo.",
                    "Lineas",
                )
            lineas_leidas = []
            for sub in sublineas:
                if not isinstance(sub, dict):
                    return None, _rechazo(
                        "pedido_invalido",
                        "El pedido no tiene el formato esperado. Repite los datos.",
                        "Repite el pedido.",
                        "Pedido",
                    )
                kilos = _parse_kilos(sub.get("Kilos"))
                if kilos is None:
                    return None, _rechazo(
                        "kilos_invalidos",
                        "Los kilos no son un número. Corrige los kilos.",
                        "Corrige los kilos.",
                        "Kilos",
                    )
                if kilos <= _TOLERANCIA_KG:
                    return None, _rechazo(
                        "kilos_no_positivos",
                        "Cada línea tiene que llevar kilos mayores que cero. Corrige los kilos.",
                        "Los kilos tienen que ser mayores que cero.",
                        "Kilos",
                    )
                silo_bruto = sub.get("Silo")
                if not _texto(silo_bruto) and not _es_numero(silo_bruto):
                    return None, _rechazo(
                        "silo_vacio",
                        "Falta el silo. Indica el silo.",
                        "Indica el silo.",
                        "Silo",
                    )
                if _entero(silo_bruto) is None:
                    return None, _rechazo(
                        "silo_no_oficial",
                        "El silo no es un código oficial. Indica el número de silo.",
                        "Indica el número de silo.",
                        "Silo",
                    )
                lineas_leidas.append({"kilos": kilos, "silo_bruto": silo_bruto})
            grupos.append({"pienso_bruto": pienso_bruto, "lineas": lineas_leidas})
        return grupos, None

    def _indice_piensos(self, piensos):
        indice = {}
        for ficha in piensos:
            if not isinstance(ficha, dict):
                continue
            codigo = _texto(ficha.get("Pienso"))
            if not codigo:
                continue
            indice.setdefault(codigo.casefold(), []).append(ficha)
        return indice

    def _indice_silos(self, silos, granja):
        indice = {}
        for silo in silos:
            if not isinstance(silo, dict):
                continue
            granja_silo = _texto(silo.get("Granja"))
            if granja_silo and granja_silo != granja:
                continue
            numero = _entero(silo.get("Silo"))
            if numero is None:
                continue
            indice[numero] = silo
        return indice

    def _resolver_codigos_linea(self, grupos, indice_piensos, indice_silos):
        for grupo in grupos:
            fichas = self._fichas_pienso(grupo["pienso_bruto"], indice_piensos)
            if not fichas:
                return _rechazo(
                    "pienso_no_oficial",
                    "El pienso no es un código oficial. Indica el código del pienso.",
                    "Indica el código del pienso.",
                    "Pienso",
                )
            grupo["pienso"] = _texto(fichas[0].get("Pienso"))
            grupo["fichas"] = fichas
            grupo["ficha"] = fichas[0]
            for linea in grupo["lineas"]:
                numero = _entero(linea["silo_bruto"])
                silo = indice_silos.get(numero)
                if silo is None:
                    return _rechazo(
                        "silo_no_granja",
                        f"El silo {numero} no es de esta granja. Indica otro silo.",
                        "Ese silo no es de la granja.",
                        "Silo",
                    )
                capacidad = _numero(silo.get("Capacidad"))
                if capacidad is None:
                    return self._fallo_consulta()
                linea["silo"] = numero
                linea["capacidad"] = capacidad
        return None

    def _fichas_pienso(self, texto, indice):
        """Todas las fichas del catálogo con ese código oficial.

        Solo ignora mayúsculas: no hay matching de nombres. El catálogo de Brain
        repite algunos códigos con etapas distintas (CL-01 en las etapas 1 y 2,
        CL-03 en la 1 y la 4): hay una ficha por etapa, y la que vale la elige
        la validación según la etapa de la granja. Dos códigos que solo difieren
        en mayúsculas no se dan por buenos.
        """
        bruto = _texto(texto)
        if not bruto:
            return []
        candidatos = indice.get(bruto.casefold(), [])
        exactos = [ficha for ficha in candidatos if _texto(ficha.get("Pienso")) == bruto]
        if exactos:
            return exactos
        if len({_texto(ficha.get("Pienso")) for ficha in candidatos}) == 1:
            return candidatos
        return []

    def _ficha_pienso(self, texto, indice, etapa=None):
        """La ficha de un código, o None si no es oficial o es ambigua.

        Con un código repetido en el catálogo hace falta la ``etapa`` para saber
        cuál de sus fichas se quiere."""
        fichas = self._fichas_pienso(texto, indice)
        if len(fichas) == 1:
            return fichas[0]
        if etapa is not None:
            de_etapa = [ficha for ficha in fichas if _entero(ficha.get("Etapa")) == etapa]
            if len(de_etapa) == 1:
                return de_etapa[0]
        return None

    def _validar_capacidad_silos(self, grupos):
        """Suma las líneas que van al mismo silo, aunque sean de piensos distintos.

        La API solo trae Capacidad, no un stock actual. Igualar la capacidad
        cabe; superarla, no.
        """
        por_silo = {}
        for grupo in grupos:
            for linea in grupo["lineas"]:
                info = por_silo.setdefault(
                    linea["silo"],
                    {"suma": 0.0, "capacidad": linea["capacidad"]},
                )
                info["suma"] += linea["kilos"]
        for silo, info in por_silo.items():
            if _mayor(info["suma"], info["capacidad"]):
                return _rechazo(
                    "silo_capacidad",
                    (
                        f"El silo {silo} admite {_fmt_kg(info['capacidad'])} kg "
                        f"y el pedido lleva {_fmt_kg(info['suma'])}. "
                        "Corrige los kilos o el silo."
                    ),
                    "El silo no admite tantos kilos.",
                    "Kilos",
                )
        return None

    def _filas_de_la_granja(self, rows, granja):
        propias = []
        for fila in rows:
            if not isinstance(fila, dict):
                continue
            granja_fila = _texto(fila.get("Granja"))
            if granja_fila and granja_fila != granja:
                continue
            propias.append(fila)
        return propias

    def _validar_programa_madres(self, grupos, filas):
        """En MADRES no hay etapas. Cada silo del programa admite un pienso.

        Un pienso secundario (Principal falso) no se admite en madres.
        """
        permitidos = {}
        for fila in filas:
            codigo = _texto(fila.get("Pienso"))
            silo = _entero(fila.get("Silo"))
            if not codigo or silo is None:
                continue
            permitidos.setdefault(codigo.casefold(), set()).add(silo)
        if not permitidos:
            return _rechazo(
                "programa_invalido",
                "No hay programa de alimentación para esta granja. Indica otra granja.",
                "Esta granja no tiene programa.",
                "Granja",
            )
        for grupo in grupos:
            if grupo["ficha"].get("Principal") is False:
                return _rechazo(
                    "pienso_secundario",
                    "En una granja de madres no se puede pedir un pienso secundario. Indica otro pienso.",
                    "En madres no vale un pienso secundario.",
                    "Pienso",
                )
            if _circuito_pienso(grupo["ficha"]) != "MADRES":
                return _rechazo(
                    "pienso_circuito",
                    "Este pienso no corresponde a esta granja. Indica otro pienso.",
                    "Ese pienso no corresponde a la granja.",
                    "Pienso",
                )
            silos_pienso = permitidos.get(grupo["pienso"].casefold())
            if not silos_pienso:
                return _rechazo(
                    "pienso_no_permitido",
                    "Este pienso no está permitido en esta granja. Indica otro pienso.",
                    "Ese pienso no está permitido.",
                    "Pienso",
                )
            for linea in grupo["lineas"]:
                if linea["silo"] in silos_pienso:
                    continue
                sugeridos = [str(numero) for numero in sorted(silos_pienso)]
                if len(sugeridos) == 1:
                    pista = f"Indica el silo {sugeridos[0]}."
                else:
                    pista = f"Indica uno de estos silos: {_unir_opciones(sugeridos)}."
                return _rechazo(
                    "pienso_silo",
                    (
                        f"El pienso {grupo['pienso']} no está permitido en el silo "
                        f"{linea['silo']}. {pista}"
                    ),
                    "Ese pienso no va en ese silo.",
                    "Silo",
                )
        return None

    def _validar_programa_engorde(self, grupos, filas):
        """Reglas de etapa, pienso permitido, mínimo, máximo y medicado.

        El pienso permitido en una etapa es el que aparece en una fila del
        programa de esa etapa y cuya Etapa del catálogo coincide. Un secundario
        (Principal falso) solo se admite en ENGORDE, solo en la etapa actual y
        solo si esa etapa lo tiene en el programa. Sus kilos no pueden pasar
        el pendiente de su fila (Prevista - Real). En la etapa siguiente no vale.

        El mínimo de la etapa actual solo impide pedir la etapa siguiente.
        Se puede pedir la etapa actual sin haber llegado a ese mínimo.
        El máximo se aplica a Real + kilos del pedido de esa etapa. Si una
        etapa no lleva kilos en el pedido, no se rechaza aunque su Real
        histórico ya supere el máximo.
        """
        por_etapa = {}
        for fila in filas:
            etapa = _entero(fila.get("Etapa"))
            if etapa is None:
                continue
            por_etapa.setdefault(etapa, []).append(fila)
        if not por_etapa:
            return (
                _rechazo(
                    "programa_invalido",
                    "No hay programa de alimentación para esta granja. Indica otra granja.",
                    "Esta granja no tiene programa.",
                    "Granja",
                ),
                None,
            )

        actual = _etapa_actual(por_etapa)
        ultima = _ultima_etapa(por_etapa)
        siguiente = _etapa_siguiente(por_etapa, actual)
        etapas_pienso = self._etapas_por_pienso(por_etapa)

        kilos_por_etapa = {}
        secundarios = {}
        for grupo in grupos:
            grupo["ficha"] = self._ficha_para_etapa(grupo, actual, siguiente)
            if _circuito_pienso(grupo["ficha"]) != "ENGORDE":
                return (
                    _rechazo(
                        "pienso_circuito",
                        "Este pienso no corresponde a esta granja. Indica otro pienso.",
                        "Ese pienso no corresponde a la granja.",
                        "Pienso",
                    ),
                    actual,
                )
            etapa_catalogo = _entero(grupo["ficha"].get("Etapa"))
            etapas_programa = etapas_pienso.get(grupo["pienso"].casefold(), [])
            es_secundario = grupo["ficha"].get("Principal") is False
            # El principal puede ser de la etapa actual o de la siguiente.
            # El secundario solo de la actual, y tiene que estar en el programa.
            etapa_permitida = etapa_catalogo == actual or (
                not es_secundario and etapa_catalogo == siguiente
            )
            # El programa de Brain solo lista los piensos principales: un
            # secundario no sale en sus filas, y basta con que su etapa exista.
            en_programa = etapa_catalogo in (por_etapa if es_secundario else etapas_programa)
            if etapa_catalogo is None or not en_programa or not etapa_permitida:
                return (
                    _rechazo(
                        "pienso_etapa",
                        "Este pienso no está disponible en la granja-etapa actual. Indica otro pienso.",
                        "Ese pienso no toca en esta etapa.",
                        "Pienso",
                    ),
                    actual,
                )
            # Prohibido en la última etapa del programa, tanto si la granja ya
            # está en ella como si este pedido entra en ella.
            if etapa_catalogo == ultima and grupo["ficha"].get("Medicado") is True:
                return (
                    _rechazo(
                        "pienso_medicado",
                        "En la última etapa no se puede pedir pienso medicado. Indica otro pienso.",
                        "En la última etapa no vale el pienso medicado.",
                        "Pienso",
                    ),
                    actual,
                )
            kilos = sum(linea["kilos"] for linea in grupo["lineas"])
            kilos_por_etapa[etapa_catalogo] = kilos_por_etapa.get(etapa_catalogo, 0.0) + kilos
            if es_secundario:
                clave = grupo["pienso"].casefold()
                info = secundarios.setdefault(
                    clave,
                    {"codigo": grupo["pienso"], "etapa": etapa_catalogo, "kilos": 0.0},
                )
                info["kilos"] += kilos

        error = self._validar_secundarios(secundarios, por_etapa)
        if error:
            return error, actual

        if siguiente is not None and kilos_por_etapa.get(siguiente, 0.0) > 0:
            limites_actual = _limites_de_etapa(por_etapa.get(actual, []))
            if limites_actual is None:
                return (
                    _rechazo(
                        "programa_invalido",
                        "No hay programa de alimentación para esta granja. Indica otra granja.",
                        "Esta granja no tiene programa.",
                        "Granja",
                    ),
                    actual,
                )
            proyectado = limites_actual["real"] + kilos_por_etapa.get(actual, 0.0)
            if _menor(proyectado, limites_actual["minimo"]):
                faltan = limites_actual["minimo"] - proyectado
                return (
                    _rechazo(
                        "etapa_minimo",
                        (
                            f"Aún no puedes pedir la etapa {siguiente}. "
                            f"Faltan {_fmt_kg(faltan)} kg de la etapa {actual}."
                        ),
                        "Aún no puedes cambiar de etapa.",
                        "Pienso",
                    ),
                    actual,
                )

        # Primero la etapa actual y después la siguiente, para no depender
        # del orden en que el usuario haya dictado los piensos.
        etapas_pedidas = [etapa for etapa in (actual, siguiente) if kilos_por_etapa.get(etapa, 0) > 0]
        for etapa in etapas_pedidas:
            kilos = kilos_por_etapa[etapa]
            limites = _limites_de_etapa(por_etapa.get(etapa, []))
            if limites is None:
                return (
                    _rechazo(
                        "programa_invalido",
                        "No hay programa de alimentación para esta granja. Indica otra granja.",
                        "Esta granja no tiene programa.",
                        "Granja",
                    ),
                    actual,
                )
            proyectado = limites["real"] + kilos
            if not _mayor(proyectado, limites["maximo"]):
                continue
            quedan = limites["maximo"] - limites["real"]
            texto_quedan = f" Quedan {_fmt_kg(quedan)} kg." if quedan > _TOLERANCIA_KG else ""
            # Con menos de un pedido de margen no hay unos kilos que corregir.
            corregir = not _menor(quedan, KILOS_MINIMO_PEDIDO)
            if etapa == ultima or siguiente is None or etapa != actual:
                return (
                    _rechazo(
                        "etapa_maximo",
                        f"Superas el máximo de la etapa {etapa}.{texto_quedan}" + (" Corrige los kilos." if corregir else ""),
                        "Demasiados kilos para esta etapa.",
                        "Kilos",
                    ),
                    actual,
                )
            alternativa = f" Indica un pienso de la etapa {siguiente}" + (" o corrige los kilos." if corregir else ".")
            return (
                _rechazo(
                    "etapa_maximo",
                    f"Superas el máximo de la etapa {etapa}.{texto_quedan}{alternativa}",
                    "Demasiados kilos para esta etapa.",
                    "Kilos",
                ),
                actual,
            )
        return None, actual

    def _ficha_para_etapa(self, grupo, actual, siguiente):
        """De las fichas de un código repetido, la que toca ahora: la de la etapa
        actual y, si es principal, la de la siguiente. Si ninguna, la primera, y
        la validación la rechaza por etapa."""
        fichas = grupo.get("fichas") or [grupo["ficha"]]
        for etapa in (actual, siguiente):
            for ficha in fichas:
                if _entero(ficha.get("Etapa")) != etapa:
                    continue
                if etapa == actual or ficha.get("Principal") is not False:
                    return ficha
        return fichas[0]

    def _validar_secundarios(self, secundarios, por_etapa):
        """Cada secundario se limita a lo que queda de su etapa: Prevista - Real.

        Si el programa trae una fila con el propio secundario, se usa esa; si no
        (lo normal en Brain), la fila de referencia de la etapa."""
        for info in secundarios.values():
            filas = [
                fila
                for fila in por_etapa.get(info["etapa"], [])
                if _texto(fila.get("Pienso")).casefold() == info["codigo"].casefold()
            ] or por_etapa.get(info["etapa"], [])
            limites = _limites_de_etapa(filas)
            if limites is None:
                return _rechazo(
                    "pienso_secundario",
                    f"No puedo calcular lo que queda de {info['codigo']}. Indica otro pienso.",
                    "No puedo calcular ese pienso secundario.",
                    "Pienso",
                )
            pendiente = max(0.0, limites["prevista"] - limites["real"])
            if not _mayor(info["kilos"], pendiente):
                continue
            return _rechazo(
                "pienso_secundario",
                (
                    f"De {info['codigo']} quedan {_fmt_kg(pendiente)} kg previstos. "
                    "Corrige los kilos."
                ),
                "Demasiados kilos de ese pienso.",
                "Kilos",
            )
        return None

    def _etapas_por_pienso(self, por_etapa):
        etapas = {}
        for etapa, filas in por_etapa.items():
            for fila in filas:
                codigo = _texto(fila.get("Pienso")).casefold()
                if not codigo:
                    continue
                destinos = etapas.setdefault(codigo, [])
                if etapa not in destinos:
                    destinos.append(etapa)
        return etapas

    def _validar_fecha_entrega(self, fecha):
        """Una fecha vacía aún no se ha pedido. Una fecha puesta tiene que ser laborable."""
        if not _texto(fecha):
            return None
        if _es_fecha_laborable(fecha):
            return None
        return _rechazo(
            "fecha_invalida",
            "La fecha de entrega tiene que ser un día laborable. ¿Qué día la quieres?",
            "Indica un día laborable.",
            "FechaPedido",
        )

    def _validar_pedido_grande(self, pedido, programa, tipo, granja, lote, grupos):
        """Parte un pedido de más de 27000 kg y valida cada entrega.

        El programa (etapa, máximo, secundarios) se mira sobre el total, para
        no saltarse un límite partiéndolo. El silo y los 5000–27000 kg se
        comprueban en cada entrega.
        """
        filas = self._filas_de_la_granja(programa.get("rows") or [], granja)
        if not filas:
            return _rechazo(
                "programa_invalido",
                "No hay programa de alimentación para esta granja. Indica otra granja.",
                "Esta granja no tiene programa.",
                "Granja",
            )
        etapa_total = None
        if tipo == "MADRES":
            error = self._validar_programa_madres(grupos, filas)
        else:
            error, etapa_total = self._validar_programa_engorde(grupos, filas)
        if error:
            return error
        error = self._validar_fecha_entrega(pedido.get("FechaPedido"))
        if error:
            return error
        partes = self._partir_en_lineas(grupos)
        if not partes:
            return self._rechazo_no_divisible(grupos)
        aceptados = []
        contextos = []
        for lineas in partes:
            sub = {
                "Granja": granja,
                "FechaPedido": "" if pedido.get("FechaPedido") is None else _texto(pedido.get("FechaPedido")),
                "LoteGranja": lote,
                "Lineas": lineas,
                "Observaciones": _texto(pedido.get("Observaciones")),
            }
            # La etapa (mínimo, máximo, secundarios) ya se ha mirado sobre el total:
            # volver a mirarla en cada entrega rechazaría pedidos válidos de dos piensos.
            resultado = self._validar_un_pedido(sub, programa_ya_validado=True)
            if not resultado["ok"] or isinstance(resultado.get("pedido"), list):
                return resultado if not resultado["ok"] else self._rechazo_no_divisible(grupos)
            aceptados.append(resultado["pedido"])
            contextos.append(dict(resultado["contexto"], etapa_actual=etapa_total))
        return _aceptar(aceptados, contextos)

    def _numero_de_pedidos(self, grupos):
        """Entregas necesarias para caber en 27000 kg y en la capacidad de cada silo."""
        total = _suma_grupos(grupos)
        numero = 1
        while _mayor(total, numero * KILOS_MAXIMO_PEDIDO):
            numero += 1
            if numero > 40:
                return None
        por_silo = {}
        for grupo in grupos:
            for linea in grupo["lineas"]:
                info = por_silo.setdefault(
                    linea["silo"],
                    {"suma": 0.0, "capacidad": linea["capacidad"]},
                )
                info["suma"] += linea["kilos"]
        for info in por_silo.values():
            if info["capacidad"] <= _TOLERANCIA_KG:
                return None
            necesarios = 1
            while _mayor(info["suma"], necesarios * info["capacidad"]):
                necesarios += 1
                if necesarios > 40:
                    return None
            numero = max(numero, necesarios)
        if _menor(total, numero * KILOS_MINIMO_PEDIDO):
            return None
        return numero

    @staticmethod
    def _repartir_kilos(kilos, numero, desfase):
        """Kilos de una línea entre ``numero`` entregas, en kilos enteros si se puede.

        El resto (27001 kg en 2 entregas) se reparte de uno en uno, empezando
        donde acabó la línea anterior, para que las entregas queden parejas.
        Devuelve las cantidades y el desfase con el que sigue la línea siguiente."""
        if float(kilos).is_integer():
            base, resto = divmod(int(round(kilos)), numero)
            cantidades = [base] * numero
            for paso in range(resto):
                cantidades[(desfase + paso) % numero] += 1
            return cantidades, (desfase + resto) % numero
        cuota = round(kilos / numero, 4)
        cantidades = [cuota] * (numero - 1)
        cantidades.append(round(kilos - cuota * (numero - 1), 4))
        return cantidades, desfase

    def _partir_en_lineas(self, grupos):
        """Reparte cada línea a partes (casi) iguales. None si alguna entrega no sería válida."""
        numero = self._numero_de_pedidos(grupos)
        if not numero or numero < 2:
            return None
        pedidos = [[] for _ in range(numero)]
        desfase = 0
        for grupo in grupos:
            trozos = [[] for _ in range(numero)]
            for linea in grupo["lineas"]:
                cantidades, desfase = self._repartir_kilos(linea["kilos"], numero, desfase)
                for indice, cantidad in enumerate(cantidades):
                    if cantidad <= _TOLERANCIA_KG:
                        continue
                    trozos[indice].append(
                        {"Kilos": _kilos_salida(cantidad), "Silo": str(linea["silo"])}
                    )
            for indice, lineas in enumerate(trozos):
                if lineas:
                    pedidos[indice].append({"Pienso": grupo["pienso"], "LineasPienso": lineas})
        pedidos = [parte for parte in pedidos if parte]
        if len(pedidos) < 2:
            return None
        return pedidos

    def _rechazo_no_divisible(self, grupos):
        for grupo in grupos:
            for linea in grupo["lineas"]:
                if _mayor(linea["kilos"], linea["capacidad"]):
                    return _rechazo(
                        "silo_capacidad",
                        (
                            f"El silo {linea['silo']} admite {_fmt_kg(linea['capacidad'])} kg "
                            f"por entrega y no puedo partir el pedido en entregas de al menos "
                            f"{KILOS_MINIMO_PEDIDO} kg."
                        ),
                        "El silo no da para partir el pedido.",
                        "Kilos",
                    )
        return _rechazo(
            "kilos_maximo",
            (
                f"No puedo partir este pedido en entregas de entre "
                f"{KILOS_MINIMO_PEDIDO} y {KILOS_MAXIMO_PEDIDO} kg."
            ),
            "No puedo partir este pedido.",
            "Kilos",
        )

    def _validar_total_kilos(self, grupos):
        total = 0.0
        for grupo in grupos:
            for linea in grupo["lineas"]:
                total += linea["kilos"]
        if _menor(total, KILOS_MINIMO_PEDIDO):
            return _rechazo(
                "kilos_minimo",
                (
                    f"El pedido suma {_fmt_kg(total)} kg. "
                    f"El mínimo es {KILOS_MINIMO_PEDIDO}. Corrige los kilos."
                ),
                "El pedido no llega a 5000 kilos.",
                "Kilos",
            )
        if _mayor(total, KILOS_MAXIMO_PEDIDO):
            return _rechazo(
                "kilos_maximo",
                (
                    f"El pedido suma {_fmt_kg(total)} kg. "
                    f"El máximo es {KILOS_MAXIMO_PEDIDO}. Corrige los kilos."
                ),
                "El pedido pasa de 27000 kilos.",
                "Kilos",
            )
        return None

    def _pedido_normalizado(self, pedido, granja, lote, grupos):
        lineas = []
        for grupo in grupos:
            lineas.append(
                {
                    "Pienso": grupo["pienso"],
                    "LineasPienso": [
                        {"Kilos": _kilos_salida(linea["kilos"]), "Silo": str(linea["silo"])}
                        for linea in grupo["lineas"]
                    ],
                }
            )
        fecha = pedido.get("FechaPedido")
        return {
            "Granja": granja,
            "FechaPedido": "" if fecha is None else _texto(fecha),
            "LoteGranja": lote,
            "Lineas": lineas,
            "Observaciones": _texto(pedido.get("Observaciones")),
        }

    # ------------------------------------------------------------------
    # Opcional 5: mensaje informativo de la granja
    # ------------------------------------------------------------------
    def _mensaje_info_granja(self, granja):
        """Texto y voz cortos con la situación de la granja, o None.
        Persona 1: el mensaje. Los datos salen de infoGranja() (Persona 3)."""
        try:
            info = self.infoGranja(granja)
        except Exception as exc:
            self.log("info granja %s no disponible: %s", granja, exc)
            return None
        if not info:
            return None
        nombre = self._nombres_granja.get(granja) or f"La granja {granja}"

        if info["tipo"] == "MADRES":
            silos = info.get("silos") or []
            if not silos:
                return None
            reparto = ", ".join(f"silo {s} {p}" for s, p in silos)
            return f"{nombre} es de madres: {reparto}.", f"{nombre}, granja de madres."

        etapa, pienso, pendiente = info.get("etapa"), info.get("pienso"), info.get("pendiente")
        if etapa is None:
            return None
        pienso_txt = f" ({pienso})" if pienso else ""
        margen = info.get("margen")
        if pendiente is None:
            pendiente_txt = voz_pendiente = ""
        elif pendiente <= _TOLERANCIA_KG:
            # Ya ha pasado lo previsto: decir «0 kg» sería engañoso.
            pendiente_txt = " Ya ha pasado lo previsto."
            voz_pendiente = ", ya ha pasado lo previsto"
        else:
            pendiente_txt = f" Quedan {_fmt_kg(pendiente)} kg previstos."
            voz_pendiente = f", quedan {_fmt_kg(pendiente)} kilos"
            # Lo previsto es menos que un pedido, pero el máximo de la etapa deja más.
            if pendiente < KILOS_MINIMO_PEDIDO and margen is not None and margen > pendiente + _TOLERANCIA_KG:
                pendiente_txt += f" Admite hasta {_fmt_kg(margen)} kg."
        return (
            f"{nombre} va por la etapa {etapa}{pienso_txt}.{pendiente_txt}",
            f"{nombre}: etapa {etapa}{voz_pendiente}.",
        )

    # ------------------------------------------------------------------
    # Sugerencias al rechazar: decir qué sí vale. Nunca se cambia el pedido
    # por el usuario; solo se le orienta (la guía prohíbe sustituir solo).
    # ------------------------------------------------------------------
    CODIGOS_PIENSO = {
        "pienso_etapa",
        "pienso_circuito",
        "pienso_no_permitido",
        "pienso_medicado",
        "pienso_secundario",
        "etapa_minimo",
        "etapa_maximo",
    }
    _COLETILLAS = (
        " Indica otro pienso.",
        " Corrige los kilos o el silo.",
        " Corrige los kilos.",
    )

    def _motivo_con_sugerencia(self, resultado, pedido):
        motivo = resultado.get("motivo") or "El pedido no es válido."
        voz = resultado.get("voz") or motivo
        try:
            extra, extra_voz = self._sugerencia(resultado.get("codigo"), pedido)
        except Exception as exc:  # una sugerencia nunca debe romper el rechazo
            self.log("sin sugerencia para %s: %s", resultado.get("codigo"), exc)
            extra = extra_voz = None
        if not extra:
            return motivo, voz
        motivo = self._sin_coletilla(motivo)
        voz = self._sin_coletilla(voz)
        return f"{motivo} {extra}", f"{voz} {extra_voz or ''}".strip()

    def _sin_coletilla(self, texto):
        for coletilla in self._COLETILLAS:
            if texto.endswith(coletilla):
                return texto[: -len(coletilla)]
        return texto

    def _sugerencia(self, codigo, pedido):
        granja = pedido.get("Granja")
        if codigo in self.CODIGOS_PIENSO:
            return self._texto_opciones(self.piensosPermitidos(granja))
        if codigo == "silo_capacidad":
            return self._sugerencia_silos(granja, pedido)
        if codigo in ("kilos_minimo", "kilos_maximo"):
            total = sum(
                _parse_kilos(r.get("Kilos")) or 0
                for l in pedido.get("Lineas") or []
                if isinstance(l, dict)
                for r in l.get("LineasPienso") or []
                if isinstance(r, dict)
            )
            if codigo == "kilos_minimo":
                faltan = KILOS_MINIMO_PEDIDO - total
                return f"Añade al menos {_fmt_kg(faltan)} kg.", f"Faltan {_fmt_kg(faltan)} kilos."
            sobran = total - KILOS_MAXIMO_PEDIDO
            return f"Quita al menos {_fmt_kg(sobran)} kg.", f"Sobran {_fmt_kg(sobran)} kilos."
        return None, None

    def _texto_opciones(self, opciones):
        if not opciones:
            return None, None
        if opciones["tipo"] == "MADRES":
            silos = [(s, p) for s, p in opciones.get("silos") or [] if _texto(p)]
            if not silos:
                return None, None
            reparto = ", ".join(f"silo {s} {p}" for s, p in silos)
            voz = ", ".join(f"silo {s} {p}" for s, p in silos)
            return f"En esta granja: {reparto}.", voz
        partes = [f"{p} (hasta {_fmt_kg(k)} kg)" for p, k in opciones.get("piensos") or []]
        if not partes:
            return None, None
        primero = opciones["piensos"][0][0]
        return f"Puedes pedir {' o '.join(partes)}.", f"Puedes pedir {primero}."

    def _sugerencia_silos(self, granja, pedido):
        """En ENGORDE, dice si el exceso cabe en otro silo o cuánto queda libre."""
        if self._tipo_de_programa(granja) != "ENGORDE":
            return None, None
        silos, error = self._consultar_lista("get_farm_silos", "silos", _texto(granja))
        if error or not silos:
            return None, None
        capacidad = {}
        for silo in silos:
            if not isinstance(silo, dict):
                continue
            numero = _texto(silo.get("Silo"))
            cap = _numero(silo.get("Capacidad"))
            if numero and cap is not None:
                capacidad[numero] = cap
        uso = {}
        for linea in pedido.get("Lineas") or []:
            if not isinstance(linea, dict):
                continue
            for reparto in linea.get("LineasPienso") or []:
                if not isinstance(reparto, dict):
                    continue
                numero = _texto(reparto.get("Silo"))
                uso[numero] = uso.get(numero, 0) + (_parse_kilos(reparto.get("Kilos")) or 0)
        llenos = [numero for numero, kg in uso.items() if _mayor(kg, capacidad.get(numero, 0))]
        if not llenos:
            return None, None
        frases = []
        cabe_alguno = False
        for silo in llenos:
            exceso = uso[silo] - capacidad.get(silo, 0)
            que_caben = []
            que_no = []
            for otro, cap in capacidad.items():
                if otro == silo:
                    continue
                libre = cap - uso.get(otro, 0)
                if libre <= _TOLERANCIA_KG:
                    continue
                texto = f"{otro} ({_fmt_kg(libre)} kg libres)"
                if not _mayor(exceso, libre):
                    que_caben.append(texto)
                else:
                    que_no.append(f"silo {otro}, {_fmt_kg(libre)} kg libres")
            if que_caben:
                cabe_alguno = True
                destino = f"al silo {' o '.join(que_caben)}"
                if len(llenos) == 1:
                    frases.append(f"El resto puede ir {destino}.")
                else:
                    frases.append(f"Lo que sobra del silo {silo} puede ir {destino}.")
            elif que_no:
                frases.append(
                    f"Sobran {_fmt_kg(exceso)} kg del silo {silo} y no entran: {', '.join(que_no)}."
                )
        if not frases:
            return None, None
        voz = "Reparte el resto en otro silo." if cabe_alguno else "El resto no cabe en los otros silos."
        return " ".join(frases), voz

    def _tipo_de_programa(self, granja):
        """ENGORDE o MADRES a partir del programa, sin pasar por infoGranja."""
        codigo = _texto(granja)
        if not codigo:
            return None
        programa, error = self._consultar_programa(codigo)
        if error or not isinstance(programa, dict):
            return None
        tipo = _texto(programa.get("program_type")).upper()
        if tipo in ("ENGORDE", "MADRES"):
            return tipo
        filas = [fila for fila in self._filas_de_la_granja(programa.get("rows") or [], codigo) if isinstance(fila, dict)]
        if any(_entero(fila.get("Etapa")) is not None for fila in filas):
            return "ENGORDE"
        if any(_entero(fila.get("Silo")) is not None and _texto(fila.get("Pienso")) for fila in filas):
            return "MADRES"
        return None

    def _tope_sugerido(self, margen):
        """Kilos que se pueden ofrecer: no más de 27000 ni un pedido menor de 5000."""
        if margen is None:
            return None
        tope = min(float(margen), float(KILOS_MAXIMO_PEDIDO))
        if _menor(tope, KILOS_MINIMO_PEDIDO):
            return None
        return tope

    def piensosPermitidos(self, granja):
        """Qué se puede pedir ahora, con el mismo criterio que validatePedido.

        No usa infoGranja: si esa consulta no puede resumir la granja, la pista
        sigue saliendo del programa y del catálogo.

        ENGORDE: {"tipo": "ENGORDE", "piensos": [(codigo, max_kg), ...]}
          Código oficial del catálogo, sin distinguir mayúsculas, y solo si su
          Etapa es la del programa. Principal de la etapa actual y, si el Real
          ya cubre el mínimo, el de la siguiente. Secundario solo de la etapa
          actual, hasta su Prevista - Real. Sin medicados en la última etapa.
          max_kg = min(margen de esa etapa, 27000). No se ofrece si queda por
          debajo de 5000 kg.
        MADRES: {"tipo": "MADRES", "silos": [(silo, pienso), ...]} sin silos
          que no tengan pienso.
        None si no se puede calcular.
        """
        codigo_granja = _texto(granja)
        tipo = self._tipo_de_programa(codigo_granja)
        if tipo is None:
            return None
        programa, error = self._consultar_programa(codigo_granja)
        if error or not isinstance(programa, dict):
            return None
        filas = self._filas_de_la_granja(programa.get("rows") or [], codigo_granja)
        if tipo == "MADRES":
            return self._opciones_madres(filas)
        return self._opciones_engorde(filas)

    def _opciones_madres(self, filas):
        vistos = set()
        silos = []
        for fila in filas:
            if not isinstance(fila, dict):
                continue
            numero = _entero(fila.get("Silo"))
            pienso = _texto(fila.get("Pienso"))
            if numero is None or not pienso:
                continue
            clave = (numero, pienso.casefold())
            if clave in vistos:
                continue
            vistos.add(clave)
            silos.append((numero, pienso))
        if not silos:
            return None
        silos.sort(key=lambda par: (par[0], par[1].casefold()))
        return {"tipo": "MADRES", "silos": silos}

    def _opciones_engorde(self, filas):
        por_etapa = {}
        for fila in filas:
            if not isinstance(fila, dict):
                continue
            etapa = _entero(fila.get("Etapa"))
            if etapa is not None:
                por_etapa.setdefault(etapa, []).append(fila)
        if not por_etapa:
            return None
        actual = _etapa_actual(por_etapa)
        siguiente = _etapa_siguiente(por_etapa, actual)
        ultima = _ultima_etapa(por_etapa)
        piensos, error = self._consultar_lista("get_piensos", "piensos")
        if error:
            return None
        indice = self._indice_piensos(piensos or [])

        etapas = [actual]
        limites_actual = _limites_de_etapa(por_etapa.get(actual, []))
        if (
            siguiente is not None
            and limites_actual
            and not _menor(limites_actual["real"], limites_actual["minimo"])
        ):
            etapas.append(siguiente)

        resultado = []
        vistos = set()
        for etapa in etapas:
            limites = _limites_de_etapa(por_etapa.get(etapa, []))
            margen_etapa = max(0.0, limites["maximo"] - limites["real"]) if limites else None
            for fila in por_etapa.get(etapa, []):
                ficha = self._ficha_pienso(fila.get("Pienso"), indice, etapa)
                if not isinstance(ficha, dict):
                    continue
                codigo = _texto(ficha.get("Pienso"))
                if not codigo or codigo.casefold() in vistos:
                    continue
                if _entero(ficha.get("Etapa")) != etapa:
                    continue
                if etapa == ultima and ficha.get("Medicado") is True:
                    continue
                if ficha.get("Principal") is False:
                    if etapa != actual:
                        continue
                    propias = [
                        candidata
                        for candidata in por_etapa.get(etapa, [])
                        if _texto(candidata.get("Pienso")).casefold() == codigo.casefold()
                    ]
                    limites_propio = _limites_de_etapa(propias)
                    if limites_propio is None:
                        continue
                    pendiente = max(0.0, limites_propio["prevista"] - limites_propio["real"])
                    margen = min(pendiente, margen_etapa) if margen_etapa is not None else pendiente
                else:
                    margen = margen_etapa
                tope = self._tope_sugerido(margen)
                if tope is None:
                    continue
                vistos.add(codigo.casefold())
                resultado.append((codigo, tope))
            if etapa != actual or limites is None:
                continue
            # Los secundarios no salen en el programa: se ofrecen desde el catálogo,
            # con lo que queda de la etapa (Prevista - Real) o el margen si es menor.
            pendiente = max(0.0, limites["prevista"] - limites["real"])
            margen = min(pendiente, margen_etapa) if margen_etapa is not None else pendiente
            tope = self._tope_sugerido(margen)
            if tope is None:
                continue
            secundarios = sorted(
                {
                    _texto(ficha.get("Pienso"))
                    for fichas in indice.values()
                    for ficha in fichas
                    if ficha.get("Principal") is False
                    and _entero(ficha.get("Etapa")) == etapa
                    and not (etapa == ultima and ficha.get("Medicado") is True)
                }
            )
            for codigo in secundarios:
                if codigo and codigo.casefold() not in vistos:
                    vistos.add(codigo.casefold())
                    resultado.append((codigo, tope))
        return {"tipo": "ENGORDE", "piensos": resultado}

    def infoGranja(self, granja):
        """Datos para el mensaje informativo de la granja (opcional 5).

        No lanza: si Brain falla o faltan datos, devuelve None y el turno sigue.
        Reutiliza la caché de ``_consultar_programa`` y ``_consultar_lista``.

        ENGORDE: {"tipo": "ENGORDE", "etapa": int, "pienso": str|None,
                  "pendiente": float|None, "margen": float|None}
            etapa: la misma que validatePedido (la más alta con Real > 0; si
            todas están a 0, la 1).
            pienso: el de esa etapa que el catálogo marca Principal y cuya
            Etapa del catálogo es esa etapa, si además sale en el programa.
            None si el catálogo no tiene un principal para la etapa.
            margen: max(0, máximo de la etapa - Real): lo que admite la etapa
            aunque lo previsto ya sea poco.
            pendiente: max(0, Prevista - Real) de la fila de referencia de la
            etapa (la de mayor Real), la misma que usa validatePedido para
            limitar los kilos. None si esa fila no se puede leer.
        MADRES: {"tipo": "MADRES", "silos": [(silo, pienso), ...]}
            El reparto sale de las filas del programa, no de get_farm_silos
            (ese endpoint solo trae la capacidad).
        El programa es de la granja, no del lote: varios lotes no cambian
        la etapa ni el pendiente.
        """
        try:
            return self._datos_info_granja(granja)
        except Exception as exc:
            self.log("infoGranja %s no disponible: %s", granja, exc)
            return None

    def _datos_info_granja(self, granja):
        codigo = _texto(granja)
        if not codigo:
            return None
        programa, error = self._consultar_programa(codigo)
        if error or not isinstance(programa, dict):
            return None
        filas = self._filas_de_la_granja(programa.get("rows") or [], codigo)
        tipo = _texto(programa.get("program_type")).upper()
        if tipo == "MADRES":
            return self._info_madres(filas)
        if tipo != "ENGORDE":
            return None
        return self._info_engorde(filas)

    def _info_madres(self, filas):
        vistos = set()
        silos = []
        for fila in filas:
            if not isinstance(fila, dict):
                continue
            numero = _entero(fila.get("Silo"))
            pienso = _texto(fila.get("Pienso"))
            if numero is None or not pienso:
                continue
            clave = (numero, pienso.casefold())
            if clave in vistos:
                continue
            vistos.add(clave)
            silos.append((numero, pienso))
        if not silos:
            return None
        silos.sort(key=lambda par: (par[0], par[1].casefold()))
        return {"tipo": "MADRES", "silos": silos}

    def _info_engorde(self, filas):
        por_etapa = {}
        for fila in filas:
            if not isinstance(fila, dict):
                continue
            etapa = _entero(fila.get("Etapa"))
            if etapa is None:
                continue
            por_etapa.setdefault(etapa, []).append(fila)
        if not por_etapa:
            return None
        actual = _etapa_actual(por_etapa)
        filas_actual = por_etapa.get(actual, [])
        piensos, error = self._consultar_lista("get_piensos", "piensos")
        if error:
            return None
        pienso = self._pienso_principal_etapa(filas_actual, actual, piensos or [])
        limites = _limites_de_etapa(filas_actual)
        pendiente = None
        margen = None
        if limites is not None:
            pendiente = max(0.0, limites["prevista"] - limites["real"])
            margen = max(0.0, limites["maximo"] - limites["real"])
        return {
            "tipo": "ENGORDE",
            "etapa": actual,
            "pienso": pienso,
            "pendiente": pendiente,
            "margen": margen,
        }

    def _pienso_principal_etapa(self, filas, etapa, piensos):
        """Código oficial del principal de la etapa, o None.

        Tiene que estar en las filas de esta etapa y el catálogo tiene que
        marcarlo Principal con esa misma Etapa. No se sustituye por otro
        pienso de la etapa si no hay principal: un secundario no se anuncia
        como principal. Si hay varios, se prefiere el de la fila de referencia
        (la que aporta el pendiente).
        """
        indice = self._indice_piensos(piensos)

        def oficial(codigo):
            ficha = self._ficha_pienso(codigo, indice, etapa)
            if not isinstance(ficha, dict) or ficha.get("Principal") is not True:
                return None
            if _entero(ficha.get("Etapa")) != etapa:
                return None
            codigo_oficial = _texto(ficha.get("Pienso"))
            return codigo_oficial or None

        referencia = _fila_de_referencia(filas)
        if referencia is not None:
            codigo = oficial(referencia.get("Pienso"))
            if codigo:
                return codigo
        for fila in filas:
            if not isinstance(fila, dict):
                continue
            codigo = oficial(fila.get("Pienso"))
            if codigo:
                return codigo
        return None

    # ------------------------------------------------------------------
    # Opcional 1: consultas informativas (Persona 1). No crean ni cambian nada.
    # ------------------------------------------------------------------
    def handle_info_state(self, estado):
        model_parms = self.chatGPTResponse["ModelParms"]
        estado_previo, validado_previo = getattr(self, "_estado_previo", ("PP_CAPTURE", "No"))
        model_parms["Estado"] = estado_previo
        model_parms["Validado"] = validado_previo if estado_previo == "PP_CONFIRM" else "No"

        try:
            filtrado = self._info_granjas_filtradas() if estado == "PP_INFO_FARMS" else None
            if estado == "PP_INFO_PEDIDO":
                texto, voz = self._info_pedido()
            elif estado == "PP_INFO_PROGRAMADOS":
                texto, voz = self._info_programados()
            elif estado == "PP_CANCEL_PROGRAMADO":
                texto, voz = self._cancelar_programado()
            elif estado == "PP_INFO_SIMULAR":
                texto, voz = self._info_simular()
            elif estado == "PP_INFO_TIEMPO":
                texto, voz = self._info_tiempo()
            elif estado == "PP_INFO_PARTE":
                texto, voz = self._parte_del_dia()
            elif estado == "PP_INFO_PRESENTES":
                texto, voz = self._info_presentes()
            elif estado == "PP_FICHAR":
                texto, voz = self._fichar()
            elif estado == "PP_INFO_UBICACION":
                texto, voz = self._info_ubicacion()
            elif estado == "PP_MENSAJE_ENVIAR":
                texto, voz = self._enviar_mensaje()
            elif estado == "PP_INFO_MENSAJES":
                texto, voz = self._info_mensajes()
            elif estado in ("PP_INFO_AVISOS", "PP_INFO_RECOMENDACIONES"):
                texto, voz = self._avisos_y_recomendaciones(estado)
            elif estado in self.ESTADOS_SANIDAD:
                texto, voz = self._libro_sanitario(estado)
            elif filtrado:
                texto, voz = filtrado
            else:
                granja, aviso = self._granja_para_consulta(obligatoria=estado != "PP_INFO_FARMS")
                if aviso:
                    texto, voz = aviso, aviso
                elif estado == "PP_INFO_FARMS":
                    texto, voz = self._info_granjas(granja)
                elif estado == "PP_INFO_SILOS":
                    texto, voz = self._info_silos(granja)
                else:
                    texto, voz = self._info_programa(granja)
                    if granja in getattr(self, "_no_vigentes", ()):
                        texto += " Ojo: la granja no está vigente."
                        voz += " No está vigente."
        except Exception as exc:
            self.log("consulta %s fallida: %s", estado, exc)
            texto = voz = "No he podido consultarlo ahora. Prueba otra vez."

        if model_parms.get("Pedido") and estado != "PP_INFO_PEDIDO":
            pregunta = "¿Confirmo el pedido?" if estado_previo == "PP_CONFIRM" else "¿Seguimos con el pedido?"
            texto, voz = f"{texto} {pregunta}", f"{voz} {pregunta}"
        self.set_message(texto, voz)

    # ------------------------------------------------------------------
    # Consultas sin crear nada: filtros de granjas y simulación de pedido.
    # ------------------------------------------------------------------
    def _info_granjas_filtradas(self):
        """«¿Qué granjas de madres hay en Lleida?». None si la pregunta no filtra
        o si nombra una granja concreta (entonces vale la ficha de esa granja)."""
        farms = self.brain_api["get_farms"](vigente_only=False).get("farms") or []
        nombrada = getattr(self, "_granja_consulta", "")
        if nombrada and match_granja(nombrada, farms)["status"] == "ok":
            return None
        t = normalize(self.userMessageText)
        tipo = None
        if re.search(r"\bmadres?\b", t):
            tipo = "MADRES"
        elif re.search(r"\bengorde\b", t):
            tipo = "ENGORDE"
        lugar = None
        for loc in sorted({_texto(f.get("Localidad")) for f in farms if _texto(f.get("Localidad"))}):
            if re.search(r"\b" + re.escape(normalize(loc)) + r"\b", t):
                lugar = loc
                break
        no_vigentes = bool(re.search(r"\bno vigentes?\b|\bde baja\b", t))
        if not (tipo or lugar or no_vigentes):
            return None

        elegidas = [
            f for f in farms
            if (not tipo or _texto(f.get("TipoGranja")).upper() == tipo)
            and (not lugar or normalize(f.get("Localidad")) == normalize(lugar))
            and (f.get("Vigente") is True) != no_vigentes
        ]
        n = len(elegidas)

        def descripcion(plural):
            texto = "no vigente" if no_vigentes else "vigente"
            texto += "s" if plural else ""
            if tipo:
                texto += f" de {tipo.lower()}"
            if lugar:
                texto += f" en {lugar.title()}"
            return texto

        if not elegidas:
            return f"No hay granjas {descripcion(True)}.", f"No hay granjas {descripcion(True)}."
        desc = descripcion(n != 1)
        nombre = "granja" if n == 1 else "granjas"
        lista = ", ".join(f"{_texto(f.get('Granja'))} {_texto(f.get('Nombre'))}" for f in elegidas[:6])
        mas = f" y {n - 6} más" if n > 6 else ""
        return (
            f"Hay {n} {nombre} {desc}: {lista}{mas}.",
            f"Hay {n} {nombre} {desc}.",
        )

    def _info_simular(self):
        """«¿Si pido 10.000 de CC-31 a Los Almendros, cabe?». Aplica validatePedido
        a un pedido hipotético. No crea nada ni toca el pedido en curso."""
        pedido = self._normalizar_pedido(getattr(self, "_simulacion", None) or {})
        if not pedido["Granja"]:
            en_curso = (self.chatGPTResponse["ModelParms"].get("Pedido") or [{}])[0]
            pedido["Granja"] = _texto(en_curso.get("Granja"))
        if not pedido["Granja"]:
            return "¿Para qué granja lo simulo?", "¿Para qué granja?"
        pedido["FechaPedido"] = ""

        aclaracion = self._resolver_granja(pedido)
        if aclaracion:
            return aclaracion, aclaracion
        # Granja inexistente o no vigente: se dice antes de mirar piensos y silos.
        cabecera = self._validar_simulado(dict(pedido, Lineas=[]))
        if not cabecera["ok"] and cabecera.get("campo") == "Granja":
            return f"No se puede: {cabecera['motivo']}", f"No se puede. {cabecera['voz']}"
        if not pedido["Lineas"] or any(not l["Pienso"] for l in pedido["Lineas"]):
            return "¿Qué pienso quieres simular?", "¿Qué pienso?"
        aclaracion = self._resolver_lineas(pedido)
        if aclaracion:
            return aclaracion, aclaracion

        repartos = [r for l in pedido["Lineas"] for r in l["LineasPienso"]]
        for r in repartos:
            kilos = kilos_hablados(r.get("Kilos"))
            if kilos is None:
                return "¿Cuántos kilos quieres simular?", "¿Cuántos kilos?"
            r["Kilos"] = str(_kilos_salida(kilos))
        if not repartos:
            return "¿Cuántos kilos quieres simular?", "¿Cuántos kilos?"

        nombre = self._nombres_granja.get(pedido["Granja"]) or f"la granja {pedido['Granja']}"
        total = sum(_parse_kilos(r["Kilos"]) or 0 for r in repartos)
        pienso = pedido["Lineas"][0]["Pienso"]
        sin_silo = [r for r in repartos if not r["Silo"]]

        if not sin_silo:
            res = self._validar_simulado(pedido)
            if res["ok"]:
                silos = ", ".join(sorted({r["Silo"] for r in repartos}))
                if isinstance(res["pedido"], list):
                    return self._simulacion_partida(len(res["pedido"]), total, pienso, nombre)
                return (
                    f"Sí, cabe: {_fmt_kg(total)} kg de {pienso} en el silo {silos} de {nombre}. No he creado nada.",
                    "Sí, cabe.",
                )
            return f"No se puede: {res['motivo']}", f"No se puede. {res['voz']}"

        if len(repartos) > 1:
            return "¿En qué silo va cada reparto?", "¿En qué silo?"

        # Un solo reparto sin silo: probamos los silos de la granja.
        try:
            silos = self.brain_api["get_farm_silos"](pedido["Granja"]).get("silos") or []
        except Exception as exc:
            self.log("simulación: error consultando silos: %s", exc)
            return MSG_BRAIN_CAIDO, MSG_BRAIN_CAIDO
        caben, fallos = [], []
        for s in silos:
            candidato = copy.deepcopy(pedido)
            candidato["Lineas"][0]["LineasPienso"][0]["Silo"] = _texto(s.get("Silo"))
            res = self._validar_simulado(candidato)
            if res["ok"] and isinstance(res["pedido"], list):
                # Más de 27000 kg: se parte en entregas. Listar silos sería decir
                # que el pedido entero entra en cada uno.
                return self._simulacion_partida(len(res["pedido"]), total, pienso, nombre)
            if res["ok"]:
                caben.append(_texto(s.get("Silo")))
            else:
                fallos.append(res)
        if caben:
            lista = _lista_silos(caben)
            return (
                f"Sí, cabe: {_fmt_kg(total)} kg de {pienso} en {nombre}, {lista}. No he creado nada.",
                f"Sí, cabe {lista}.",
            )
        if not fallos:
            return f"{nombre} no tiene silos.", "No tiene silos."
        otros = [f for f in fallos if f.get("codigo") != "silo_capacidad"]
        if otros:
            return f"No se puede: {otros[0]['motivo']}", f"No se puede. {otros[0]['voz']}"
        mayor = max((_numero(s.get("Capacidad")) or 0) for s in silos)
        return (
            f"No se puede: {_fmt_kg(total)} kg no caben en ningún silo (el mayor admite {_fmt_kg(mayor)} kg).",
            "No cabe en ningún silo.",
        )

    @staticmethod
    def _simulacion_partida(n, total, pienso, nombre):
        return (
            f"Sí, se parte en {n} entregas: {_fmt_kg(total)} kg de {pienso} en {nombre}. No he creado nada.",
            f"Sí, se parte en {n} entregas.",
        )

    def _validar_simulado(self, pedido):
        """validatePedido para una simulación. Con varios lotes activos usa el
        primero: el lote no cambia si cabe o no."""
        res = self.validatePedido(pedido)
        if not res["ok"] and res.get("aclaracion") and res.get("opciones"):
            pedido["LoteGranja"] = _texto(res["opciones"][0])
            res = self.validatePedido(pedido)
        return res

    def _granja_para_consulta(self, obligatoria, usar_ubicacion=True):
        """Granja por la que se pregunta; si no dice ninguna, la del pedido en curso."""
        texto = getattr(self, "_granja_consulta", "")
        if not texto:
            pedido = (self.chatGPTResponse["ModelParms"].get("Pedido") or [{}])[0]
            texto = _texto(pedido.get("Granja"))
        if not texto and usar_ubicacion and not re.search(r"\b(granjas|todas|todos|cada granja|en general)\b", normalize(self.userMessageText)):
            ubic = self._mi_ubicacion()
            if ubic:
                texto = ubic["granja"]
        if not texto:
            return None, ("¿De qué granja?" if obligatoria else None)
        farms = self.brain_api["get_farms"](vigente_only=False).get("farms") or []
        self._nombres_granja = {_texto(f.get("Granja")): _texto(f.get("Nombre")) for f in farms}
        self._no_vigentes = {_texto(f.get("Granja")) for f in farms if f.get("Vigente") is not True}
        res = match_granja(texto, farms)
        if res["status"] == "ok":
            return res["value"], None
        if res["status"] == "ambiguous":
            return None, f"¿Qué granja? {', '.join(res['candidates'])}."
        return None, f"No encuentro la granja «{texto}»."

    def _info_granjas(self, granja):
        farms = self.brain_api["get_farms"](vigente_only=False).get("farms") or []
        if granja:
            f = next((x for x in farms if _texto(x.get("Granja")) == granja), {})
            vigente = "vigente" if f.get("Vigente") is True else "no vigente"
            tipo = _texto(f.get("TipoGranja")).lower()
            lugar = _texto(f.get("Localidad")).title()
            texto = f"{granja} {_texto(f.get('Nombre'))}: {tipo}, {lugar}, {vigente}."
            return texto, f"{_texto(f.get('Nombre'))}, granja de {tipo}, {vigente}."
        vigentes = [f for f in farms if f.get("Vigente") is True]
        lista = ", ".join(f"{_texto(f.get('Granja'))} {_texto(f.get('Nombre'))}" for f in vigentes[:8])
        mas = f" y {len(vigentes) - 8} más" if len(vigentes) > 8 else ""
        return (
            f"Hay {len(vigentes)} granjas vigentes: {lista}{mas}.",
            f"Hay {len(vigentes)} granjas vigentes.",
        )

    def _info_silos(self, granja):
        silos = self.brain_api["get_farm_silos"](granja).get("silos") or []
        nombre = self._nombres_granja.get(granja) or f"La granja {granja}"
        if not silos:
            return f"{nombre} no tiene silos.", f"{nombre} no tiene silos."
        lista = ", ".join(
            f"{_texto(s.get('Silo'))} ({_fmt_kg(_numero(s.get('Capacidad')) or 0)} kg)" for s in silos
        )
        n = f"{len(silos)} silo" + ("" if len(silos) == 1 else "s")
        return f"{nombre} tiene {n}: {lista}.", f"{nombre} tiene {n}."

    def _info_programa(self, granja):
        nombre = self._nombres_granja.get(granja) or f"La granja {granja}"
        info = self.infoGranja(granja)
        if not info:
            return f"{nombre} no tiene programa de alimentación.", "No tiene programa."
        if info.get("tipo") == "MADRES":
            reparto = ", ".join(f"silo {s} {p}" for s, p in info.get("silos") or [])
            return f"{nombre} es de madres: {reparto}.", f"{nombre}, granja de madres."
        texto = f"{nombre} va por la etapa {info.get('etapa')}"
        if info.get("pienso"):
            texto += f" ({info['pienso']})"
        texto += "."
        if info.get("pendiente") is not None:
            texto += f" Quedan {_fmt_kg(info['pendiente'])} kg previstos."
        opciones, _ = self._texto_opciones(self.piensosPermitidos(granja))
        if opciones:
            texto += f" {opciones}"
        return texto, f"{nombre}: etapa {info.get('etapa')}."

    def _info_pedido(self):
        parms = self.chatGPTResponse["ModelParms"]
        pedidos = parms.get("Pedido") or []
        pedido = pedidos[0] if pedidos else None
        if not pedido or not _texto(pedido.get("Granja")):
            return "No hay ningún pedido en curso. ¿Para qué granja lo hacemos?", "No hay pedido en curso."
        if len(pedidos) > 1:
            return self._resumen_pedidos(pedidos)
        if not pedido.get("Lineas"):
            return f"Pedido para la granja {pedido['Granja']}, aún sin piensos. ¿Qué pienso quieres?", "Aún no hay piensos."
        lineas = []
        total = 0.0
        for linea in pedido["Lineas"]:
            for r in linea.get("LineasPienso", []):
                kg = _parse_kilos(r.get("Kilos")) or 0
                total += kg
                lineas.append(f"{linea.get('Pienso')} {_fmt_kg(kg)} kg silo {r.get('Silo')}")
        listo = parms.get("Estado") == "PP_CONFIRM"
        estado = "listo para confirmar" if listo else "sin terminar"
        pregunta = " ¿Lo confirmo?" if listo else ""
        return (
            f"Pedido {estado} para la granja {pedido['Granja']}: {', '.join(lineas)}. "
            f"Total {_fmt_kg(total)} kg.{pregunta}",
            f"Pedido de {_fmt_kg(total)} kilos, {estado}.{pregunta}",
        )


    # ------------------------------------------------------------------
    # Pedidos programados: se confirman ahora y se crean a su hora
    # (PedidoPienso/programados.py y el planificador de app.py).
    # ------------------------------------------------------------------
    def _programar(self, parms, trozos):
        momento, error = programados.interpretar(parms.get("Programado"))
        if error:
            parms["Estado"] = "PP_CAPTURE"
            parms["Validado"] = "No"
            self.set_message(error)
            return
        # Si la entrega es la automática, se recalcula cuando se cree de verdad.
        fecha_auto = all(t.get("FechaPedido") == fecha_entrega(None, ahora=momento) for t in trozos)
        try:
            programado_id = programados.programar(trozos, momento, fecha_auto)
        except Exception as exc:
            self.log("no se pudo programar el pedido: %s", exc)
            parms["Estado"] = "PP_CONFIRM"
            self.set_message("No he podido programar el pedido. ¿Lo intento otra vez?", "No he podido programarlo.")
            return
        kilos = sum(_parse_kilos(r.get("Kilos")) or 0 for t in trozos for l in t["Lineas"] for r in l["LineasPienso"])
        nombre = self._nombre_granja(trozos[0]["Granja"])
        cuando = _cuando(momento)
        self.set_message(
            f"Programado (n.º {programado_id}): {_fmt_kg(kilos)} kg para {nombre}. "
            f"Lo crearé el {cuando} si sigue siendo válido.",
            f"Programado para el {cuando}.",
        )
        parms["Pedido"] = []
        parms["Validado"] = "No"
        parms["Programado"] = ""
        parms["Estado"] = "PP_WAITING_REQUEST"

    def _nombre_granja(self, granja):
        nombre = (getattr(self, "_nombres_granja", None) or {}).get(granja)
        if nombre:
            return nombre
        try:
            farms = self.brain_api["get_farms"](vigente_only=False).get("farms") or []
            self._nombres_granja = {_texto(f.get("Granja")): _texto(f.get("Nombre")) for f in farms}
            return self._nombres_granja.get(granja) or f"la granja {granja}"
        except Exception:
            return f"la granja {granja}"

    def _describir_programado(self, fila):
        momento = datetime.strptime(fila["ejecutar"], programados.FORMATO)
        return f"n.º {fila['id']}, {self._nombre_granja(fila['granja'])}, {_fmt_kg(fila['kilos'])} kg, el {_cuando(momento)}"

    def _info_programados(self):
        pendientes = programados.listar(estado="pendiente")
        partes = []
        if pendientes:
            n = len(pendientes)
            partes.append(
                f"Tienes {n} pedido{'s' if n > 1 else ''} programado{'s' if n > 1 else ''}: "
                + "; ".join(self._describir_programado(f) for f in pendientes[:5]) + "."
            )
        for fila in programados.recientes(limit=3):
            if fila["estado"] == "creado":
                partes.append(f"El n.º {fila['id']} ya se creó: pedido {fila['resultado']}.")
            elif fila["estado"] == "fallido":
                partes.append(f"El n.º {fila['id']} no se pudo crear: {fila['resultado']}")
        if not partes:
            return "No tienes pedidos programados.", "No tienes pedidos programados."
        voz = f"Tienes {len(pendientes)} programados." if pendientes else "No tienes pedidos pendientes."
        return " ".join(partes), voz

    def _cancelar_programado(self):
        pendientes = programados.listar(estado="pendiente")
        if not pendientes:
            return "No tienes pedidos programados.", "No tienes pedidos programados."
        elegido = None
        numero = re.sub(r"\D", "", getattr(self, "_programado_id", "") or "")
        if numero:
            elegido = next((f for f in pendientes if f["id"] == int(numero)), None)
            if elegido is None:
                return f"No tengo ningún programado con el n.º {numero}.", "No encuentro ese programado."
        else:
            granja, _ = self._granja_para_consulta(obligatoria=False, usar_ubicacion=False)
            candidatos = [f for f in pendientes if not granja or f["granja"] == granja]
            if len(candidatos) == 1:
                elegido = candidatos[0]
            elif not candidatos:
                return "No hay pedidos programados para esa granja.", "No hay programados para esa granja."
            else:
                lista = "; ".join(self._describir_programado(f) for f in candidatos[:5])
                return f"¿Cuál cancelo? {lista}. Dime el número.", "¿Cuál cancelo? Dime el número."
        if programados.cancelar(elegido["id"]):
            return f"Cancelado el programado {self._describir_programado(elegido)}.", "Programado cancelado."
        return "Ese programado ya no estaba pendiente.", "Ya no estaba pendiente."


    # ------------------------------------------------------------------
    # Libro sanitario y previsión de consumo (funcionalidad adicional).
    # Datos sanitarios en la base local (PedidoPienso/sanidad.py); consumo con
    # los datos reales de Brain (PedidoPienso/consumo.py). No tocan el pedido.
    # ------------------------------------------------------------------
    def _libro_sanitario(self, estado):
        obligatoria = estado != "PP_INFO_SANIDAD"
        granja, aviso = self._granja_para_consulta(obligatoria=obligatoria)
        if aviso:
            return aviso, aviso
        if estado == "PP_INFO_SANIDAD" and not granja:
            return self._sanidad_general()
        if estado == "PP_INFO_CONSUMO":
            return self._consumo(granja)
        nombre = self._nombre_granja(granja)
        lote, animales = self._lote_activo(granja)
        if estado == "PP_SANIDAD_CERRAR":
            n = sanidad.cerrar_incidencias(granja)
            if not n:
                return f"{nombre} no tenía incidencias abiertas.", "No había incidencias abiertas."
            if n == 1:
                return f"Cerrada la incidencia de {nombre}.", "Incidencia cerrada."
            return f"Cerradas {n} incidencias de {nombre}.", "Incidencias cerradas."
        if estado == "PP_INFO_SANIDAD":
            return self._sanidad_granja(granja, nombre, lote, animales)
        if not lote:
            return f"{nombre} no tiene lote activo: no puedo apuntarlo.", "No hay lote activo."
        datos = getattr(self, "_sanidad", {}) or {}
        if estado == "PP_SANIDAD_BAJAS":
            return self._apuntar_bajas(granja, nombre, lote, animales, datos)
        return self._apuntar_incidencia(granja, nombre, lote, animales, datos)

    def _lote_activo(self, granja):
        lotes = self.brain_api["get_farm_lots"](granja).get("lots") or []
        activo = next((l for l in lotes if isinstance(l, dict) and l.get("Estado") is True), None)
        if not activo:
            return None, 0
        return _texto(activo.get("Lote")), int(activo.get("Cantidad") or 0)

    def _apuntar_incidencia(self, granja, nombre, lote, animales, datos):
        descripcion = _texto(datos.get("Sintomas")) or self.userMessageText
        afectados = sanidad._entero(datos.get("Afectados"))
        _, sintomas, enfermedades = sanidad.registrar_incidencia(granja, lote, descripcion, afectados)
        quienes = f"{afectados} " if afectados else ""
        cuota = f" ({sanidad.pct(100.0 * afectados / animales)} del lote)" if afectados and animales else ""
        if not sintomas:
            return (
                f"Apuntado en {nombre}, lote {lote}{cuota}. No reconozco los síntomas: si empeoran, "
                f"avisa al veterinario.",
                "Apuntado. Si empeoran, avisa al veterinario.",
            )
        lista = ", ".join(sanidad.NOMBRE_SINTOMA[s] for s in sintomas)
        texto = f"Apuntado en {nombre}: {quienes}con {lista}{cuota}."
        if enfermedades:
            nombres = " o ".join(e["nombre"] for e in enfermedades)
            primera = enfermedades[0]
            texto += f" Podría ser {nombres}. {primera['accion']}"
            voz = f"Apuntado. Podría ser {enfermedades[0]['nombre']}. {primera['accion']}"
        else:
            voz = "Apuntado. Avisa al veterinario."
        return f"{texto} {sanidad.AVISO}", voz

    def _apuntar_bajas(self, granja, nombre, lote, animales, datos):
        cantidad = sanidad._entero(datos.get("Bajas")) or sanidad._entero(self.userMessageText)
        if not cantidad or cantidad <= 0:
            return "¿Cuántas bajas apunto?", "¿Cuántas bajas?"
        sanidad.registrar_bajas(granja, lote, cantidad, _texto(datos.get("Causa")))
        total, pct_lote, semana, pct_semana, alerta = sanidad.resumen_bajas(granja, lote, animales)
        texto = (
            f"Apuntadas {cantidad} baja{'s' if cantidad > 1 else ''} en {nombre}. "
            f"El lote {lote} lleva {total} ({sanidad.pct(pct_lote)} de {animales})."
        )
        if alerta:
            texto += f" Está por encima de lo normal ({semana} esta semana): avisa al veterinario."
            voz = f"Apuntadas. Llevan {total}, por encima de lo normal. Avisa al veterinario."
        else:
            texto += " Dentro de lo normal."
            voz = f"Apuntadas. Llevan {total}, dentro de lo normal."
        return texto, voz

    def _sanidad_granja(self, granja, nombre, lote, animales):
        abiertas = sanidad.incidencias_abiertas(granja)
        partes = []
        if abiertas:
            ultima = abiertas[0]
            sintomas = ", ".join(sanidad.NOMBRE_SINTOMA[s] for s in ultima["sintomas"].split(",") if s)
            partes.append(
                f"{len(abiertas)} incidencia{'s' if len(abiertas) > 1 else ''} abierta{'s' if len(abiertas) > 1 else ''};"
                f" la última, {sintomas or 'sin síntomas claros'} ({ultima['fecha'][5:16].replace('-', '/', 1)})."
            )
        else:
            partes.append("Sin incidencias abiertas.")
        if lote:
            total, pct_lote, _, _, alerta = sanidad.resumen_bajas(granja, lote, animales)
            partes.append(
                f"Lote {lote}: {total} bajas apuntadas ({sanidad.pct(pct_lote)})"
                + (", por encima de lo normal." if alerta else ".")
            )
        voz = f"{nombre}: {len(abiertas)} incidencias abiertas." if abiertas else f"{nombre}: sin incidencias."
        return f"{nombre}: " + " ".join(partes), voz

    def _sanidad_general(self):
        abiertas = sanidad.incidencias_abiertas()
        if not abiertas:
            return "No hay incidencias sanitarias abiertas en ninguna granja.", "No hay incidencias abiertas."
        por_granja = {}
        for inc in abiertas:
            por_granja.setdefault(inc["granja"], []).append(inc)
        partes = [f"{self._nombre_granja(g)} ({len(v)})" for g, v in por_granja.items()]
        return (
            f"Hay incidencias abiertas en {', '.join(partes)}.",
            f"Hay incidencias en {len(por_granja)} granja{'s' if len(por_granja) > 1 else ''}.",
        )

    def _consumo(self, granja):
        nombre = self._nombre_granja(granja)
        datos = consumo.calcular(self.brain_api, granja)
        if not datos:
            return f"{nombre} no tiene lote activo.", "No tiene lote activo."
        vivos = datos["vivos"]
        bajas = f" ({datos['bajas']} bajas apuntadas)" if datos["bajas"] else ""
        texto = f"{nombre}: {vivos} animales{bajas}, {datos['dias']} días desde la entrada."
        if "kg_animal" not in datos:
            if datos["tipo"] == "MADRES":
                return texto + " Las granjas de madres no tienen previsión por etapas.", f"{nombre}: {vivos} madres."
            return texto + " No hay datos de consumo.", texto
        kg_dia = f"{datos['kg_animal_dia']:.2f}".replace(".", ",")
        kg_animal = f"{datos['kg_animal']:.1f}".replace(".", ",")
        texto += (
            f" Han comido {_fmt_kg(datos['real_total'])} kg: {kg_animal} kg por animal ({kg_dia} kg al día)."
        )
        if datos["dias_etapa"] is not None:
            texto += (
                f" Etapa {datos['etapa']}: faltan {_fmt_kg(datos['pendiente_etapa'])} kg, unos {datos['dias_etapa']}"
                f" días a este ritmo"
            )
            texto += f"; después toca {datos['pienso_siguiente']}." if datos["pienso_siguiente"] else "."
        texto += " Estimación a ritmo medio."
        voz = f"{kg_animal} kilos por animal. Etapa {datos['etapa']}, unos {datos['dias_etapa']} días para acabarla."
        return texto, voz


    # ------------------------------------------------------------------
    # Alertas de tiempo (Open-Meteo) y parte del día (funcionalidades adicionales).
    # ------------------------------------------------------------------
    def _granjas_vigentes(self):
        return [f for f in self.brain_api["get_farms"]().get("farms") or [] if f.get("Vigente") is not False]

    def _alertas_tiempo(self, farms, dias):
        """{granja: [alertas]}. Una sola llamada a Open-Meteo para todas las localidades."""
        try:
            tiempo.precargar([f.get("Localidad") for f in farms])
        except Exception as exc:
            self.log("tiempo no disponible: %s", exc)
        salida = {}
        for farm in farms:
            try:
                salida[farm["Granja"]] = tiempo.alertas_granja(farm.get("Localidad"), dias)
            except Exception as exc:
                self.log("tiempo %s no disponible: %s", farm.get("Localidad"), exc)
                salida[farm["Granja"]] = None
        return salida

    def _info_tiempo(self):
        dias = 7 if "semana" in normalize(self.userMessageText) else 3
        periodo = "esta semana" if dias == 7 else "los próximos 3 días"
        granja, _ = self._granja_para_consulta(obligatoria=False)
        if granja:
            farm = self.brain_api["get_farm"](granja).get("farm") or {}
            nombre = _texto(farm.get("Nombre")) or granja
            lugar = _texto(farm.get("Localidad")).title()
            try:
                dias_prev = tiempo.prevision(farm.get("Localidad"), dias)
                alertas = tiempo.alertas_granja(farm.get("Localidad"), dias)
            except Exception as exc:
                self.log("tiempo no disponible: %s", exc)
                return "No he podido consultar el tiempo ahora.", "No he podido consultar el tiempo."
            if not dias_prev:
                return f"No tengo previsión para {lugar}.", "No tengo previsión."
            manana = dias_prev[1] if len(dias_prev) > 1 else dias_prev[0]
            base = f"{nombre} ({lugar}): mañana entre {round(manana['tmin'])} y {round(manana['tmax'])} °C."
            if not alertas:
                return f"{base} Sin riesgo de calor ni de frío en {periodo}.", f"{nombre}: sin riesgo de tiempo."
            frases = "; ".join(tiempo.frase_alerta(a) for a in alertas[:3])
            return f"{base} Ojo: {frases}.", f"{nombre}: {tiempo.frase_alerta(alertas[0])}."
        farms = self._granjas_vigentes()
        por_granja = self._alertas_tiempo(farms, dias)
        if all(v is None for v in por_granja.values()):
            return "No he podido consultar el tiempo ahora.", "No he podido consultar el tiempo."
        texto, voz = self._resumen_alertas(farms, por_granja)
        if not texto:
            return f"Sin riesgo de calor ni de frío en ninguna granja {periodo}.", "Sin riesgo de tiempo."
        return texto, voz

    def _resumen_alertas(self, farms, por_granja, maximo=3):
        """Agrupa por riesgo y día: «Mañana helada en El Encinar (Segovia) y …»."""
        grupos = {}
        for farm in farms:
            for a in por_granja.get(farm["Granja"]) or []:
                clave = (a["fecha"], a["tipo"], a["cuando"])
                grupos.setdefault(clave, []).append(f"{farm.get('Nombre')} ({_texto(farm.get('Localidad')).title()})")
        if not grupos:
            return None, None
        frases = []
        for (fecha, tipo, cuando), sitios in sorted(grupos.items())[:maximo]:
            que = {"calor": "calor", "helada": "helada", "frio": "frío"}[tipo]
            lista = ", ".join(sitios[:3]) + (f" y {len(sitios) - 3} más" if len(sitios) > 3 else "")
            frases.append(f"{cuando.capitalize()} {que} en {lista}: {tiempo.CONSEJO[tipo]}.")
        primero = sorted(grupos)[0]
        voz = f"{primero[2].capitalize()} {'helada' if primero[1] == 'helada' else primero[1]} en {len(grupos[primero])} granjas."
        return " ".join(frases), voz

    def _parte_del_dia(self):
        """Resumen corto de todo: sanidad, tiempo, programados y pedidos de hoy."""
        partes, voz = [], []
        farms = []
        try:
            farms = self._granjas_vigentes()
        except Exception as exc:
            self.log("parte: granjas no disponibles: %s", exc)

        # Sanidad: incidencias abiertas y bajas por encima de lo normal.
        try:
            abiertas = sanidad.incidencias_abiertas()
            con_alerta = []
            for farm in farms:
                lote, animales = self._lote_activo(farm["Granja"])
                if lote and sanidad.resumen_bajas(farm["Granja"], lote, animales)[4]:
                    con_alerta.append(farm.get("Nombre"))
            if abiertas:
                nombres = sorted({self._nombre_granja(i["granja"]) for i in abiertas})
                partes.append(f"Sanidad: {len(abiertas)} incidencia{'s' if len(abiertas) > 1 else ''} abierta{'s' if len(abiertas) > 1 else ''} ({', '.join(nombres)}).")
                voz.append(f"{len(abiertas)} incidencias abiertas")
            if con_alerta:
                partes.append(f"Bajas por encima de lo normal en {', '.join(con_alerta)}.")
                voz.append("bajas altas")
            if not abiertas and not con_alerta:
                partes.append("Sanidad: sin incidencias.")
        except Exception as exc:
            self.log("parte: sanidad no disponible: %s", exc)

        # Tiempo: alertas de hoy y mañana.
        if farms:
            por_granja = self._alertas_tiempo(farms, 2)
            if any(v is not None for v in por_granja.values()):
                texto, voz_tiempo = self._resumen_alertas(farms, por_granja, maximo=2)
                partes.append(f"Tiempo: {texto}" if texto else "Tiempo: sin riesgo hoy ni mañana.")
                if voz_tiempo:
                    voz.append(voz_tiempo.rstrip(".").lower())

        # Personal presente (fichajes simulados de Tempo).
        if farms:
            try:
                gente = presencia.presentes(farms)
                if gente:
                    n_granjas = len({p["granja"] for p in gente})
                    partes.append(f"Personal: {len(gente)} persona{'s' if len(gente) > 1 else ''} en {n_granjas} granja{'s' if n_granjas > 1 else ''}.")
            except Exception as exc:
                self.log("parte: presencia no disponible: %s", exc)

        # Pedidos programados pendientes.
        try:
            pendientes = programados.listar(estado="pendiente")
            if pendientes:
                siguiente = datetime.strptime(pendientes[0]["ejecutar"], programados.FORMATO)
                partes.append(
                    f"{len(pendientes)} pedido{'s' if len(pendientes) > 1 else ''} programado{'s' if len(pendientes) > 1 else ''};"
                    f" el próximo, {self._nombre_granja(pendientes[0]['granja'])} el {_cuando(siguiente)}."
                )
                voz.append(f"{len(pendientes)} programados")
        except Exception as exc:
            self.log("parte: programados no disponibles: %s", exc)

        # Pedidos creados hoy (registro del panel).
        try:
            from dashboard import store

            hoy = datetime.now().strftime("%Y-%m-%d")
            de_hoy = [p for p in store.list_pedidos() if str(p.get("creado", "")).startswith(hoy)]
            if de_hoy:
                kilos = sum(p.get("kilos_totales") or 0 for p in de_hoy)
                if len(de_hoy) == 1:
                    partes.append(f"Hoy se ha creado 1 pedido ({_fmt_kg(kilos)} kg).")
                else:
                    partes.append(f"Hoy se han creado {len(de_hoy)} pedidos ({_fmt_kg(kilos)} kg).")
        except Exception as exc:
            self.log("parte: pedidos no disponibles: %s", exc)

        if not partes:
            return "No he podido preparar el parte ahora.", "No he podido preparar el parte."
        resumen_voz = ("Informe: " + ", ".join(voz) + ".") if voz else "Todo en orden."
        return "Informe de las granjas. " + " ".join(partes), resumen_voz

    # ------------------------------------------------------------------
    # Recomendaciones y avisos (funcionalidad adicional). Solo sugieren: nunca crean nada.
    # ------------------------------------------------------------------
    def _avisos_y_recomendaciones(self, estado):
        """«¿Qué alertas hay?» (estado de cada granja), «¿qué alerta hay en X?» (estado y
        descripción) y «¿qué me recomiendas?» (qué hacer; tras una alerta, de esa granja)."""
        avisos = estado == "PP_INFO_AVISOS"
        parms = self.chatGPTResponse["ModelParms"]
        granja = None
        if getattr(self, "_granja_consulta", ""):  # solo la granja que nombra, no la del pedido en curso
            granja, aviso = self._granja_para_consulta(obligatoria=False)
            if aviso:
                return aviso, aviso
        elif not avisos:
            granja = parms.get("UltimaGranja") or None
        try:
            hallazgos = recomendaciones.analizar(
                recomendaciones.reunir(self.brain_api, log=self.log), proponer=None if avisos else self._proponer_pedido
            )
        except Exception as exc:
            self.log("recomendaciones no disponibles: %s", exc)
            return "No he podido preparar las alertas ahora.", "No he podido preparar las alertas."
        if avisos:
            if granja:
                parms["UltimaGranja"] = granja
            else:
                parms.pop("UltimaGranja", None)  # alertas generales: la recomendación vuelve a ser general
        if not granja:
            return recomendaciones.avisos(hallazgos) if avisos else recomendaciones.recomendaciones(hallazgos)
        elegido = next((h for h in hallazgos if h["granja"] == granja), None)
        if not elegido:
            return f"{self._nombre_granja(granja)} no está entre las granjas vigentes.", "No está entre las vigentes."
        return recomendaciones.aviso_granja(elegido) if avisos else recomendaciones.recomendacion_granja(elegido)

    def _proponer_pedido(self, ficha):
        """Pedido sugerido para una granja con poco stock, ya validado; None si no hay uno razonable."""
        stock_granja, cons = ficha["stock"], ficha["consumo"]
        if not stock_granja or not cons:
            return None
        try:
            opciones = self.piensosPermitidos(ficha["granja"])
        except Exception as exc:
            self.log("recomendaciones: sin opciones para %s: %s", ficha["granja"], exc)
            return None
        if not opciones:
            return None
        libres = {n["silo"]: n["capacidad"] - n["kg"] for n in stock_granja["silos"]}
        if opciones["tipo"] == "ENGORDE":
            if not opciones["piensos"]:
                return None
            pienso, max_kg = opciones["piensos"][0]  # el principal de la etapa actual
            silo = max(libres, key=libres.get)  # el silo con más hueco
            tope = min(max_kg, KILOS_MAXIMO_PEDIDO, libres[silo])
        else:
            nivel = {n["silo"]: n["pct"] for n in stock_granja["silos"]}
            candidatos = [(str(s), p) for s, p in opciones["silos"] if str(s) in libres]
            if not candidatos:
                return None
            silo, pienso = min(candidatos, key=lambda sp: nivel[sp[0]])  # el silo más vacío
            tope = min(KILOS_MAXIMO_PEDIDO, libres[silo])
        kilos = stock.redondear_kilos(tope)
        if kilos < KILOS_MINIMO_PEDIDO:
            return None
        candidato = {
            "Granja": ficha["granja"], "FechaPedido": "", "LoteGranja": cons["lote"],
            "Lineas": [{"Pienso": pienso, "LineasPienso": [{"Kilos": str(kilos), "Silo": silo}]}],
            "Observaciones": "",
        }
        if not self.validatePedido(candidato).get("ok"):
            return None
        return {"granja": ficha["granja"], "pienso": pienso, "kilos": kilos, "silo": silo}


    # ------------------------------------------------------------------
    # Personas presentes (réplica simulada de los fichajes de Tempo).
    # ------------------------------------------------------------------
    @staticmethod
    def _hora(fecha_hora):
        """«2026-11-28 07:38:00» -> «7:38»; si no es de hoy, «ayer a las 22:09»."""
        cuando = datetime.strptime(fecha_hora, presencia.FORMATO)
        hora = f"{cuando.hour}:{cuando.minute:02d}"
        return hora if cuando.date() == datetime.now().date() else f"ayer a las {hora}"

    def _info_presentes(self):
        farms = self._granjas_vigentes()
        granja, _ = self._granja_para_consulta(obligatoria=False)
        gente = presencia.presentes(farms, granja)
        if granja:
            nombre = self._nombre_granja(granja)
            if not gente:
                return f"Ahora no hay nadie fichado en {nombre}.", f"No hay nadie en {nombre}."
            lista = [f"{p['nombre']} ({presencia.nombre_corto_puesto(p['puesto'])}, desde las {self._hora(p['desde'])})" for p in gente]
            texto = f"En {nombre} hay {len(gente)} persona{'s' if len(gente) > 1 else ''}: " + self._enumerar(lista) + "."
            voz = f"En {nombre} hay {len(gente)}: " + self._enumerar([p["nombre"] for p in gente]) + "."
            return texto, voz
        if not gente:
            return "Ahora no hay nadie fichado en ninguna granja.", "No hay nadie fichado."
        por_granja = {}
        for p in gente:
            por_granja.setdefault(p["granja"], []).append(p)
        resumen = ", ".join(f"{self._nombre_granja(g)} {len(v)}" for g, v in por_granja.items())
        texto = f"Ahora hay {len(gente)} persona{'s' if len(gente) > 1 else ''} en {len(por_granja)} granja{'s' if len(por_granja) > 1 else ''}: {resumen}."
        vets = [p for p in gente if "veterinario" in p["puesto"].lower()]
        if vets:
            texto += " Servicio veterinario: " + self._enumerar([f"{v['nombre']} en {self._nombre_granja(v['granja'])}" for v in vets]) + "."
        return texto, f"Hay {len(gente)} personas en {len(por_granja)} granjas."

    @staticmethod
    def _enumerar(cosas):
        cosas = list(cosas)
        return cosas[0] if len(cosas) == 1 else ", ".join(cosas[:-1]) + " y " + cosas[-1]


    # ------------------------------------------------------------------
    # Mensajes a otros trabajadores (simulado, sobre la réplica de Tempo).
    # ------------------------------------------------------------------
    def _enviar_mensaje(self):
        datos = getattr(self, "_mensaje", {}) or {}
        texto_msj = mensajes.limpiar_texto(datos.get("Texto"))
        if not texto_msj:
            return "¿Qué mensaje le envío?", "¿Qué le digo?"
        farms = self._granjas_vigentes()
        granja, _ = self._granja_para_consulta(obligatoria=False)
        para = _texto(datos.get("Para"))
        dest, aclaracion = mensajes.destinatarios(farms, para, _texto(datos.get("Rol")), granja)
        if aclaracion:
            return aclaracion, aclaracion
        enviados = mensajes.enviar(farms, dest, texto_msj, granja)
        if len(enviados) == 1:
            m = enviados[0]
            texto = f"Enviado a {m['destinatario']}: «{texto_msj}»."
            if m["estado"] == "entregado":
                lugar = self._nombre_granja(m["granja"]) if m["granja"] else "la granja"
                texto += f" Ya lo tiene: está en {lugar} desde las {self._hora(m['desde'])}."
                voz = f"Enviado. {m['destinatario']} ya lo tiene."
            else:
                texto += " No ha fichado; se lo entregaré cuando entre."
                voz = f"Enviado. {m['destinatario']} lo recibirá al fichar."
            return texto, voz
        nombres = self._enumerar([m["destinatario"] for m in enviados])
        lugar = f" en {self._nombre_granja(granja)}" if granja else ""
        return f"Enviado a {len(enviados)} personas{lugar} ({nombres}): «{texto_msj}».", f"Enviado a {len(enviados)} personas."

    def _info_mensajes(self):
        farms = self._granjas_vigentes()
        para = _texto((getattr(self, "_mensaje", {}) or {}).get("Para"))
        if para:
            ultimo, encajan = mensajes.ultimo_a(farms, para)
            if len(encajan) != 1:
                return f"No sé a quién te refieres con «{para}».", "No sé a quién te refieres."
            nombre = encajan[0]["nombre"]
            if not ultimo:
                return f"No le has enviado ningún mensaje a {nombre}.", f"No le has escrito a {nombre}."
            if ultimo["estado"] == "entregado":
                return (f"Sí: {nombre} lo recibió a las {self._hora(ultimo['entregado'])} («{ultimo['texto']}»).",
                        f"Sí, {nombre} lo recibió.")
            return (f"Aún no: {nombre} no ha fichado desde que se lo enviaste («{ultimo['texto']}»). Se lo daré al entrar.",
                    f"Aún no, {nombre} no ha fichado.")
        lista = mensajes.listar(farms, limite=50)
        hoy = datetime.now().strftime("%Y-%m-%d")
        de_hoy = [m for m in lista if m["creado"].startswith(hoy)]
        if not de_hoy:
            return "Hoy no has enviado mensajes.", "Hoy no has enviado mensajes."
        pendientes = [m for m in de_hoy if m["estado"] == "pendiente"]
        texto = f"Hoy has enviado {len(de_hoy)} mensaje{'s' if len(de_hoy) > 1 else ''}: {len(de_hoy) - len(pendientes)} entregado{'s' if len(de_hoy) - len(pendientes) != 1 else ''}"
        if pendientes:
            texto += f" y {len(pendientes)} pendiente{'s' if len(pendientes) > 1 else ''} ({self._enumerar(sorted({m['destinatario'] for m in pendientes}))})"
        return texto + ".", f"{len(de_hoy)} mensajes, {len(pendientes)} pendientes."


    # ------------------------------------------------------------------
    # Ubicación por fichajes: el reloj sabe en qué granja está quien lo lleva.
    # ------------------------------------------------------------------
    def _mi_ubicacion(self):
        """{"granja", "desde", "empleado"} según los fichajes, o None. Se calcula una vez por turno."""
        if not hasattr(self, "_ubicacion_cache"):
            try:
                self._ubicacion_cache = presencia.ubicacion(self.payload.get("device_id"), self._granjas_vigentes())
            except Exception as exc:
                self.log("ubicación no disponible: %s", exc)
                self._ubicacion_cache = None
        return self._ubicacion_cache

    def _fichar(self):
        farms = self._granjas_vigentes()
        yo = presencia.empleado_del_reloj(self.payload.get("device_id"), farms)
        if not yo:
            return "Este reloj no está asignado a nadie en el sistema de fichajes.", "El reloj no tiene a nadie asignado."
        datos = getattr(self, "_fichaje", {}) or {}
        tipo = normalize(datos.get("Tipo") or "")
        if not tipo:
            tipo = "salida" if re.search(r"\b(salida|me voy|salgo|me marcho)\b", normalize(self.userMessageText)) else "entrada"
        ahora = datetime.now()
        nombre_persona = yo["nombre"].split()[0]
        if tipo.startswith("salida"):
            ubic = self._mi_ubicacion()
            if not ubic:
                return f"{nombre_persona}, no te consta ninguna entrada fichada.", "No tienes ninguna entrada fichada."
            presencia.fichar(yo["id"], ubic["granja"], "S", ahora)
            self._ubicacion_cache = None
            lugar = self._nombre_granja(ubic["granja"])
            return f"Salida fichada de {lugar} a las {ahora:%H:%M}, {nombre_persona}.", f"Salida fichada de {lugar}."
        granja = _texto(getattr(self, "_granja_consulta", ""))
        if not granja:
            return "¿En qué granja ficho la entrada?", "¿En qué granja?"
        farms_todas = self.brain_api["get_farms"](vigente_only=False).get("farms") or []
        res = match_granja(granja, farms_todas)
        if res["status"] != "ok":
            return f"No encuentro la granja «{granja}».", "No encuentro esa granja."
        presencia.fichar(yo["id"], res["value"], "E", ahora)
        self._ubicacion_cache = None
        lugar = self._nombre_granja(res["value"])
        return (f"Entrada fichada en {lugar} a las {ahora:%H:%M}, {nombre_persona}. "
                f"Ya no hace falta que me digas la granja.", f"Entrada fichada en {lugar}.")

    def _info_ubicacion(self):
        ubic = self._mi_ubicacion()
        yo = presencia.empleado_del_reloj(self.payload.get("device_id"), self._granjas_vigentes())
        quien = yo["nombre"].split()[0] if yo else ""
        if not ubic:
            return (f"No te ubico{', ' + quien if quien else ''}: no has fichado la entrada en ninguna granja. "
                    "Dime «ficha mi entrada en …».", "No has fichado en ninguna granja.")
        lugar = self._nombre_granja(ubic["granja"])
        return (f"Estás en {lugar}{', ' + quien if quien else ''}: fichaste la entrada a las {self._hora(ubic['desde'])}.",
                f"Estás en {lugar}.")

    def createPedido(self, pedido):
        """Crea en Brain un pedido ya validado y normalizado (salida de validatePedido)."""
        lines = [
            {"pienso": linea["Pienso"], "kilos": _kilos_salida(_parse_kilos(r["Kilos"])), "silo": r["Silo"]}
            for linea in pedido["Lineas"]
            for r in linea["LineasPienso"]
        ]
        resultado = self.brain_api["create_pedido"](
            granja=pedido["Granja"],
            fecha_pedido=pedido["FechaPedido"],
            lote_granja=pedido["LoteGranja"],
            lines=lines,
            observaciones=pedido.get("Observaciones", ""),
        )
        # Dashboard: Brain no deja listar pedidos, así que apuntamos los que creamos.
        # Si falla el registro, el pedido ya está creado en Brain: solo se avisa en el log.
        try:
            from dashboard import store
            store.record_pedido(resultado, pedido)
        except Exception as exc:
            self.log("dashboard: no se pudo registrar el pedido: %s", exc)
        # Stock simulado: se apunta la entrega solo después de que Brain acepte el pedido.
        try:
            for linea in lines:
                stock.registrar_entrega(self.brain_api, pedido["Granja"], linea["silo"], linea["kilos"])
        except Exception as exc:
            self.log("stock simulado: no se pudo apuntar la entrega: %s", exc)
        return resultado

    def should_end_conversation_after_create(self, created_result):
        # Seguimos dentro del agente por si quiere hacer otro pedido.
        return False


    def set_message(self, message_text, message_voice=None):
        self.chatGPTResponse["Message_text"] = message_text
        self.chatGPTResponse["Message_voice"] = message_voice or message_text

    def build_result(self):
        reply_text = (self.chatGPTResponse.get("Message_text") or "").strip()
        reply_voice = (self.chatGPTResponse.get("Message_voice") or reply_text).strip()
        return {
            "reply": reply_text or "No tengo una respuesta valida ahora mismo.",
            "voice_reply": reply_voice or reply_text,
            "delete_conversation": self.delete_conversation_requested,
            "agent_state": self.chatGPTResponse,
        }
