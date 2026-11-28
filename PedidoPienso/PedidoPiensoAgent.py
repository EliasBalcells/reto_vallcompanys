import math
import re


# Límites inclusivos de la regla 8. La división de un pedido mayor es opcional
# y aquí no se hace: por encima de 27000 kg el pedido se rechaza.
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


def _limites_de_etapa(filas):
    """Límites de una etapa que puede traer varias filas.

    Real es el máximo de las filas (cualquier consumo > 0 cuenta para saber
    la etapa). Prevista y los desvíos salen de la fila que aporta ese Real.
    Los kilos de todos los piensos de la etapa se suman aparte, al pedido.
    """
    elegido = None
    for fila in filas:
        if not isinstance(fila, dict):
            continue
        limites = _limites_fila(fila)
        if limites is None:
            continue
        if elegido is None or limites["real"] > elegido["real"]:
            elegido = limites
    return elegido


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
        "PP_EXIT",
    }

    def __init__(self, payload, brain_api, logger=None):
        self.payload = payload or {}
        self.brain_api = brain_api
        self.logger = logger

        self.userMessageText = (self.payload.get("user_text") or "").strip()
        self.prevState = self.load_previous_state()
        self.chatGPTResponse = self.prevState
        self.delete_conversation_requested = False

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

    def validateResponse(self):
        raise NotImplementedError(
            "Implementa validateResponse para validar datos y estados."
        )

    def processResponse(self):
        raise NotImplementedError(
            "Implementa processResponse para procesar los datos."
        )

    def validatePedido(self, pedido):
        """Valida las reglas de negocio de un pedido. No crea nada ni cierra el agente.

        Recibe un pedido (dict) con la estructura oficial, o la lista ``Pedido``.
        Una lista de un solo elemento se valida como ese pedido. Varios elementos
        solo son válidos si todos son de la misma granja y cada uno cumple las
        reglas; si hay más de una granja, se rechaza. No parte un pedido grande.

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
          ``FechaPedido`` se conserva tal cual: el cálculo de entrega es opcional
          y no forma parte de esta validación.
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
            normalizados.append(resultado["pedido"])
            contextos.append(resultado["contexto"])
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

    def _validar_un_pedido(self, pedido):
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
        error = self._validar_capacidad_silos(grupos)
        if error:
            return error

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
            etapa_actual = None
        else:
            error, etapa_actual = self._validar_programa_engorde(grupos, filas)
        if error:
            return error

        error = self._validar_total_kilos(grupos)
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

    def _consultar_lista(self, nombre, clave, *args):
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
        return valor, None

    def _consultar_programa(self, granja):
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
        return programa, None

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
            ficha = self._ficha_pienso(grupo["pienso_bruto"], indice_piensos)
            if ficha is None:
                return _rechazo(
                    "pienso_no_oficial",
                    "El pienso no es un código oficial. Indica el código del pienso.",
                    "Indica el código del pienso.",
                    "Pienso",
                )
            grupo["pienso"] = _texto(ficha.get("Pienso"))
            grupo["ficha"] = ficha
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

    def _ficha_pienso(self, texto, indice):
        """Código oficial del catálogo. Solo ignora mayúsculas: no hay matching de nombres."""
        bruto = _texto(texto)
        if not bruto:
            return None
        candidatos = indice.get(bruto.casefold(), [])
        if len(candidatos) == 1:
            return candidatos[0]
        exactos = [ficha for ficha in candidatos if _texto(ficha.get("Pienso")) == bruto]
        if len(exactos) == 1:
            return exactos[0]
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
        """En MADRES no hay etapas. Cada silo del programa admite un pienso."""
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
        que solo está en el catálogo se rechaza: la regla opcional de secundarios
        no está implementada.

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
        for grupo in grupos:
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
            if (
                etapa_catalogo is None
                or etapa_catalogo not in etapas_programa
                or (etapa_catalogo != actual and etapa_catalogo != siguiente)
            ):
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
            if etapa == ultima or siguiente is None or etapa != actual:
                return (
                    _rechazo(
                        "etapa_maximo",
                        f"Superas el máximo de la etapa {etapa}. Corrige los kilos.",
                        "Demasiados kilos para esta etapa.",
                        "Kilos",
                    ),
                    actual,
                )
            quedan = limites["maximo"] - limites["real"]
            texto_quedan = ""
            if quedan > _TOLERANCIA_KG:
                texto_quedan = f" Quedan {_fmt_kg(quedan)} kg."
            return (
                _rechazo(
                    "etapa_maximo",
                    (
                        f"Superas el máximo de la etapa {etapa}.{texto_quedan} "
                        f"Indica un pienso de la etapa {siguiente} o corrige los kilos."
                    ),
                    "Demasiados kilos para esta etapa.",
                    "Kilos",
                ),
                actual,
            )
        return None, actual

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

    def handle_info_state(self, estado):
        model_parms = self.chatGPTResponse["ModelParms"]
        model_parms["Validado"] = "No"
        model_parms["Estado"] = "PP_CAPTURE"

        # TODO participantes:
        # Implementar aqui las consultas informativas opcionales:
        # - PP_INFO_FARMS
        # - PP_INFO_SILOS
        # - PP_INFO_PROGRAM
        # - PP_INFO_PEDIDO
        self.set_message(
            f"Consulta informativa {estado} no implementada todavia."
        )

    def createPedido(self, pedido):
        # TODO participantes:
        # 1. Convertir el pedido a la estructura lines esperada por brain
        # 2. Llamar a brain_api["create_pedido"](...)
        raise NotImplementedError(
            "Implementa createPedido() para crear el pedido real en brain."
        )

    def should_end_conversation_after_create(self, created_result):
        # TODO participantes:
        # Devuelve True si quieres cerrar el agente al crear pedido.
        # Devuelve False si quieres seguir dentro del agente.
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
