"""Scheduled orders: confirm now, create later."""

import re
from datetime import datetime

from PedidoPienso import programados
from PedidoPienso.numeros import _fmt_kg, _parse_kilos
from PedidoPienso.fechas import _cuando, fecha_entrega


class ProgramadosFlow:
    """Scheduled orders: confirm now, create later."""

    # ------------------------------------------------------------------
    # Scheduled orders: confirmed now, created at their time
    # (PedidoPienso/programados.py and the scheduler started from app.py).
    # ------------------------------------------------------------------
    def _programar(self, parms, trozos):
        momento, error = programados.interpretar(parms.get("Programado"))
        if error:
            parms["Estado"] = "PP_CAPTURE"
            parms["Validado"] = "No"
            self.set_message(error)
            return
        # If the delivery is the automatic one, it is recomputed when really created.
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
