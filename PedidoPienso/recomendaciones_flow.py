"""Alerts and recommendations (suggest only, never create)."""

from PedidoPienso import recomendaciones, stock
from PedidoPienso.reglas import KILOS_MAXIMO_PEDIDO, KILOS_MINIMO_PEDIDO


class RecomendacionesFlow:
    """Alerts and recommendations (suggest only, never create)."""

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
