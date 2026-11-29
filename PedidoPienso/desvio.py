"""Phrases Brain may route to Recordatorios that PedidoPienso answers (report, alerts, presence, messages).

app.py only calls ``desviar_a_pedido_pienso``; the routing rules live here.
"""
import re

from PedidoPienso.intenciones import pide_fichaje, pide_mensaje, pide_parte, pide_presentes, pide_recomendaciones
from PedidoPienso.matching import normalize

# «alerta» is safe to divert; «aviso» is not (it also means reminder), so it is left to Recordatorios.
_ALERTAS_RE = re.compile(r"\b(alertas?|que es urgente)\b")


def _recordatorio_libre(payload):
    """True when the Recordatorios conversation has no half-made reminder."""
    previo = payload.get("previous_state")
    if not isinstance(previo, dict) or previo.get("ModelName") != "Recordatorios":
        return True
    estado = str((previo.get("ModelParms") or {}).get("Estado") or "")
    return estado in ("", "REM_WAITING_REQUEST", "REM_EXIT")


def _cerrar(resultado, payload):
    """Close the conversation so the next phrase picks an agent again; keep the previous state."""
    previo = payload.get("previous_state")
    resultado["delete_conversation"] = True
    resultado["agent_state"] = previo if isinstance(previo, dict) else {}
    return resultado


def desviar_a_pedido_pienso(payload, user_text, handle_pedido_pienso, brain_api_factory, logger=None):
    """Answer with PedidoPienso when Recordatorios got a phrase that belongs to it; None otherwise."""
    if not _recordatorio_libre(payload):
        return None
    if pide_parte(user_text):
        # Daily report: no LLM needed.
        from PedidoPienso.PedidoPiensoAgent import PedidoPiensoAgent

        agente = PedidoPiensoAgent(payload={"user_text": ""}, brain_api=brain_api_factory(), logger=logger)
        texto, voz = agente._parte_del_dia()
        return _cerrar({"reply": texto, "voice_reply": voz}, payload)
    texto = normalize(user_text)
    if pide_presentes(user_text) or pide_mensaje(user_text) or pide_fichaje(user_text) \
            or pide_recomendaciones(user_text) or _ALERTAS_RE.search(texto):
        resultado = handle_pedido_pienso(dict(payload, selected_agent="PedidoPienso", previous_state=None))
        return _cerrar(resultado, payload)
    return None
