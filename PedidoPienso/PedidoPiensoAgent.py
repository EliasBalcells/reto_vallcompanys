import copy
import re
from datetime import datetime

try:
    from zoneinfo import ZoneInfo
except ImportError:  # Python 3.8
    ZoneInfo = None

from PedidoPienso.matching import match_granja, match_pienso, match_silo, normalize


EXIT_RE = re.compile(
    r"\b(salir|sal|salte|cancelar|cancela|cancelalo|terminar|termina|adios|volver al selector)\b"
)


def _texto(valor):
    return str(valor if valor is not None else "").strip()


def _parse_kilos(valor):
    """Convierte '6000', '6.000', '6000 kg' o 6000 en int. Devuelve None si no se puede."""
    if isinstance(valor, (int, float)) and not isinstance(valor, bool):
        return int(valor) if float(valor).is_integer() else float(valor)
    texto = _texto(valor).lower().replace("kg", "").replace("kilos", "").strip()
    if not texto:
        return None
    texto = texto.replace(".", "").replace(" ", "").replace(",", ".")
    try:
        numero = float(texto)
    except ValueError:
        return None
    return int(numero) if numero.is_integer() else numero


def _hoy_yyyymmdd():
    if ZoneInfo is not None:
        return datetime.now(ZoneInfo("Europe/Madrid")).strftime("%Y%m%d")
    return datetime.now().strftime("%Y%m%d")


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
        self._farm_cache = {}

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
        respuesta = self.chatGPTResponse if isinstance(self.chatGPTResponse, dict) else {}
        prev_parms = self.prevState.get("ModelParms") or {}
        prev_estado = _texto(prev_parms.get("Estado"))
        prev_pedido = (prev_parms.get("Pedido") or [None])[0]

        model_parms = respuesta.get("ModelParms")
        if not isinstance(model_parms, dict):
            # Respuesta del LLM inservible: conservamos el estado anterior.
            self.chatGPTResponse = copy.deepcopy(self.prevState)
            self.chatGPTResponse["ModelParms"]["Validado"] = "No"
            self.set_message("No te he entendido. ¿Puedes repetirlo?")
            return

        estado = _texto(model_parms.get("Estado")).upper()
        if estado not in self.VALID_STATES:
            estado = "PP_CAPTURE"

        # Salida siempre posible (regla 10), aunque el LLM no lo detecte.
        if EXIT_RE.search(normalize(self.userMessageText)):
            estado = "PP_EXIT"

        self.chatGPTResponse = {
            "ModelName": self.AGENT_NAME,
            "ModelParms": {
                "Pedido": model_parms.get("Pedido") if isinstance(model_parms.get("Pedido"), list) else [],
                "Estado": estado,
                "Validado": "No",
            },
            "Message_text": _texto(respuesta.get("Message_text")),
            "Message_voice": _texto(respuesta.get("Message_voice")),
        }
        parms = self.chatGPTResponse["ModelParms"]

        if estado == "PP_EXIT":
            return
        if estado in self.INFO_STATES:
            # Las consultas no tocan el pedido en curso.
            parms["Pedido"] = copy.deepcopy(prev_parms.get("Pedido") or [])
            parms["Estado"] = estado
            return
        if estado == "PP_WAITING_REQUEST" and not parms["Pedido"]:
            if not self.chatGPTResponse["Message_text"]:
                self.set_message("¿Quieres hacer un pedido de pienso? Dime la granja.")
            return

        # Regla 1: una sola granja por pedido.
        pedidos = [p for p in parms["Pedido"] if isinstance(p, dict)]
        granjas = {_texto(p.get("Granja")) for p in pedidos if _texto(p.get("Granja"))}
        if len(granjas) > 1:
            parms["Pedido"] = copy.deepcopy(prev_parms.get("Pedido") or [])
            return self._capturar("Un pedido solo puede ser de una granja. ¿Para cuál lo hacemos?")

        pedido = self._normalizar_pedido(pedidos[0] if pedidos else self.build_default_pedido())
        parms["Pedido"] = [pedido]

        # Regla 7: matching a códigos oficiales.
        aclaracion = self._resolver_codigos(pedido)
        if aclaracion:
            return self._capturar(aclaracion)

        falta = self._siguiente_dato(pedido)

        # Reglas de negocio (Persona 3) sobre lo que ya tenemos.
        resultado = self.validatePedido(pedido) if pedido["Granja"] else {"ok": True, "errores": []}
        if resultado.get("errores"):
            return self._capturar(resultado["errores"][0])
        if resultado.get("opciones") and resultado.get("pendiente"):
            opciones = ", ".join(resultado["opciones"][:5])
            return self._capturar(f"¿Qué {resultado['pendiente']} quieres? Opciones: {opciones}.")

        if falta:
            # Mantenemos la pregunta del LLM si la hay; si no, la nuestra.
            return self._capturar(None if self.chatGPTResponse["Message_text"] else falta)

        # Pedido completo y válido.
        parms["Validado"] = "Si"
        mismo_pedido = prev_pedido is not None and self._normalizar_pedido(prev_pedido) == pedido
        confirmado = (
            estado == "PP_CREATE"
            and prev_estado == "PP_CONFIRM"
            and _texto(prev_parms.get("Validado")) == "Si"
            and mismo_pedido
        )
        if confirmado:
            parms["Estado"] = "PP_CREATE"
            return

        # Regla 9: siempre resumen + confirmación antes de crear.
        parms["Estado"] = "PP_CONFIRM"
        texto, voz = self._resumen(pedido)
        self.set_message(texto, voz)

    def _capturar(self, mensaje):
        parms = self.chatGPTResponse["ModelParms"]
        parms["Estado"] = "PP_CAPTURE"
        parms["Validado"] = "No"
        if mensaje:
            self.set_message(mensaje)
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

    # ------------------------------------------------------------------
    # Matching (regla 7)
    # ------------------------------------------------------------------
    def _resolver_codigos(self, pedido):
        """Sustituye granja, pienso y silo por códigos oficiales.
        Devuelve un mensaje de aclaración si algo no se puede resolver."""
        if pedido["Granja"]:
            farms = self.brain_api["get_farms"](vigente_only=False).get("farms") or []
            res = match_granja(pedido["Granja"], farms)
            if res["status"] == "ok":
                pedido["Granja"] = res["value"]
            elif res["status"] == "ambiguous":
                nombres = {_texto(f.get("Granja")): _texto(f.get("Nombre")) for f in farms}
                ops = ", ".join(f"{c} {nombres.get(c, '')}".strip() for c in res["candidates"])
                pedido["Granja"] = ""
                return f"Hay varias granjas parecidas: {ops}. ¿Cuál es?"
            else:
                texto = pedido["Granja"]
                pedido["Granja"] = ""
                return f"No encuentro la granja «{texto}». ¿Me dices el código o el nombre?"

        if any(l["Pienso"] for l in pedido["Lineas"]):
            piensos = self.brain_api["get_piensos"]().get("piensos") or []
            for linea in pedido["Lineas"]:
                if not linea["Pienso"]:
                    continue
                res = match_pienso(linea["Pienso"], piensos)
                if res["status"] == "ok":
                    linea["Pienso"] = res["value"]
                elif res["status"] == "ambiguous":
                    texto = linea["Pienso"]
                    linea["Pienso"] = ""
                    return f"«{texto}» puede ser {', '.join(res['candidates'])}. ¿Cuál?"
                else:
                    texto = linea["Pienso"]
                    linea["Pienso"] = ""
                    return f"No encuentro el pienso «{texto}». ¿Me dices el código?"

        repartos = [r for l in pedido["Lineas"] for r in l["LineasPienso"] if r["Silo"]]
        if repartos:
            if not pedido["Granja"]:
                return "Primero dime la granja."
            silos = self.brain_api["get_farm_silos"](pedido["Granja"]).get("silos") or []
            for reparto in repartos:
                res = match_silo(reparto["Silo"], silos)
                if res["status"] == "ok":
                    reparto["Silo"] = res["value"]
                else:
                    texto = reparto["Silo"]
                    reparto["Silo"] = ""
                    disponibles = ", ".join(_texto(s.get("Silo")) for s in silos)
                    return f"El silo «{texto}» no es de esta granja. Silos: {disponibles}."

        if pedido["Granja"]:
            return self._resolver_lote(pedido)
        return None

    def _resolver_lote(self, pedido):
        lotes = self.brain_api["get_farm_lots"](pedido["Granja"]).get("lots") or []
        activos = [_texto(l.get("Lote")) for l in lotes if l.get("Estado") is True]
        if not activos:
            return None  # validatePedido lo rechaza (regla 4)
        if pedido["LoteGranja"]:
            pedido_lote = normalize(pedido["LoteGranja"]).replace("lote", "").strip()
            for lote in activos:
                if lote == pedido["LoteGranja"] or (
                    pedido_lote.isdigit() and lote.isdigit() and int(lote) == int(pedido_lote)
                ):
                    pedido["LoteGranja"] = lote
                    return None
            pedido["LoteGranja"] = ""
            return f"Ese lote no está activo. Lotes activos: {', '.join(activos)}."
        if len(activos) == 1:
            pedido["LoteGranja"] = activos[0]
            return None
        return f"La granja tiene varios lotes activos: {', '.join(activos)}. ¿Cuál uso?"

    def _siguiente_dato(self, pedido):
        """Devuelve la pregunta del siguiente dato que falta, o None si está completo."""
        if not pedido["Granja"]:
            return "¿Para qué granja es el pedido?"
        if not pedido["LoteGranja"]:
            return "¿Qué lote uso?"
        if not pedido["Lineas"]:
            return "¿Qué pienso quieres pedir?"
        for linea in pedido["Lineas"]:
            if not linea["Pienso"]:
                return "¿Qué pienso es?"
            if not linea["LineasPienso"]:
                return f"¿Cuántos kilos de {linea['Pienso']} y en qué silo?"
            for reparto in linea["LineasPienso"]:
                kilos = _parse_kilos(reparto["Kilos"])
                if kilos is None:
                    return f"¿Cuántos kilos de {linea['Pienso']}?"
                if kilos <= 0:
                    return "Los kilos deben ser mayores que cero. ¿Cuántos?"
                reparto["Kilos"] = str(kilos)
                if not reparto["Silo"]:
                    return f"¿En qué silo van los {kilos} kg de {linea['Pienso']}?"
        if not pedido["FechaPedido"]:
            pedido["FechaPedido"] = _hoy_yyyymmdd()
        if not re.fullmatch(r"\d{8}", pedido["FechaPedido"]):
            pedido["FechaPedido"] = ""
            return "No entiendo la fecha de entrega. ¿Qué día la quieres?"
        return None

    def _resumen(self, pedido):
        total = 0
        partes = []
        for linea in pedido["Lineas"]:
            repartos = []
            for r in linea["LineasPienso"]:
                kilos = _parse_kilos(r["Kilos"])
                total += kilos
                repartos.append(f"{kilos} kg silo {r['Silo']}")
            partes.append(f"{linea['Pienso']}: {', '.join(repartos)}")
        fecha = pedido["FechaPedido"]
        fecha_txt = f"{fecha[6:8]}/{fecha[4:6]}/{fecha[0:4]}"
        texto = (
            f"Granja {pedido['Granja']}, lote {pedido['LoteGranja']}, entrega {fecha_txt}. "
            + ". ".join(partes)
            + f". Total {total} kg."
            + (f" Obs: {pedido['Observaciones']}." if pedido["Observaciones"] else "")
            + " ¿Lo confirmo?"
        )
        voz = f"Pedido de {total} kilos para la granja {pedido['Granja']}. ¿Lo confirmo?"
        return texto, voz

    # ------------------------------------------------------------------
    # processResponse: efectos reales (Persona 1)
    # ------------------------------------------------------------------
    def processResponse(self):
        parms = self.chatGPTResponse["ModelParms"]
        estado = parms["Estado"]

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

        pedido = parms["Pedido"][0] if parms["Pedido"] else None
        if parms.get("Validado") != "Si" or not pedido:
            parms["Estado"] = "PP_CAPTURE"
            self.set_message("El pedido no está validado todavía.")
            return

        # Revalidación justo antes de crear.
        resultado = self.validatePedido(pedido)
        if not resultado.get("ok") or resultado.get("errores"):
            parms["Estado"] = "PP_CAPTURE"
            parms["Validado"] = "No"
            self.set_message((resultado.get("errores") or ["El pedido ya no es válido."])[0])
            return

        try:
            creado = self.createPedido(pedido)
        except Exception as exc:  # el helper lanza si Brain falla
            self.log("error creando pedido: %s", exc)
            parms["Estado"] = "PP_CONFIRM"
            self.set_message("No he podido crear el pedido. ¿Lo intento otra vez?", "No he podido crearlo.")
            return

        info = (creado or {}).get("pedido") or {}
        pedido_id = info.get("pedido_id")
        if pedido_id is None:
            parms["Estado"] = "PP_CONFIRM"
            self.set_message("Brain no ha confirmado el pedido. ¿Lo intento otra vez?")
            return

        kilos = info.get("kilos_totales")
        kilos_txt = f" de {int(kilos) if float(kilos).is_integer() else kilos} kg" if kilos else ""
        self.set_message(f"Pedido {pedido_id}{kilos_txt} creado.", f"Pedido {pedido_id} creado.")
        parms["Pedido"] = []
        parms["Validado"] = "No"
        parms["Estado"] = "PP_WAITING_REQUEST"
        if self.should_end_conversation_after_create(creado):
            self.end_conversation()

    # ------------------------------------------------------------------
    # validatePedido: reglas de negocio (Persona 3)
    # ------------------------------------------------------------------
    def validatePedido(self, pedido):
        """Contrato acordado (Persona 1 <-> Persona 3).

        Recibe el pedido ya normalizado con códigos oficiales; puede estar
        incompleto (validar solo lo que haya). No crea nada. Devuelve:
            {"ok": bool,
             "errores": [str],        # mensajes cortos para el reloj; el primero se muestra
             "pendiente": str|None,   # dato a elegir, p. ej. "lote"
             "opciones": [str]}       # opciones para ese dato

        TODO Persona 3: reglas 3, 4, 5, 6 y 8. Esto es solo un stub provisional
        con los kilos (regla 8) para que el flujo funcione mientras tanto.
        """
        errores = []
        repartos = [r for l in pedido.get("Lineas", []) for r in l.get("LineasPienso", [])]
        completos = repartos and all(_parse_kilos(r.get("Kilos")) is not None for r in repartos)
        if completos:
            total = sum(_parse_kilos(r["Kilos"]) for r in repartos)
            if any(_parse_kilos(r["Kilos"]) <= 0 for r in repartos):
                errores.append("Los kilos de cada línea deben ser mayores que cero.")
            elif total < 5000:
                errores.append(f"El pedido suma {total} kg y el mínimo es 5000. ¿Añades más?")
            elif total > 27000:
                errores.append(f"El pedido suma {total} kg y el máximo es 27000. ¿Lo reduces?")
        return {"ok": not errores, "errores": errores, "pendiente": None, "opciones": []}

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
        lines = [
            {"pienso": linea["Pienso"], "kilos": _parse_kilos(r["Kilos"]), "silo": r["Silo"]}
            for linea in pedido["Lineas"]
            for r in linea["LineasPienso"]
        ]
        return self.brain_api["create_pedido"](
            granja=pedido["Granja"],
            fecha_pedido=pedido["FechaPedido"],
            lote_granja=pedido["LoteGranja"],
            lines=lines,
            observaciones=pedido.get("Observaciones", ""),
        )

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
