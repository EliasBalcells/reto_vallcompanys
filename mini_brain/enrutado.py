"""Agent choice and per-device conversation state (what Brain does between the watch and /agent)."""
import re
import threading

from PedidoPienso.matching import normalize

# Reminder phrases go to Recordatorios; everything else to PedidoPienso (it covers orders,
# reports, presence, messages, weather...). An open conversation keeps its agent.
_RECORDATORIO_RE = re.compile(
    r"\b(recuerdame|recordatorios?|recordar|avisame|alarma|despiertame|cancela(r)? (el|la|los) (aviso|recordatorio|alarma))\b"
)

_sesiones = {}
_lock = threading.Lock()


def elegir_agente(texto):
    return "Recordatorios" if _RECORDATORIO_RE.search(normalize(texto)) else "PedidoPienso"


def responder(device_id, texto, handle_agent_request):
    """Runs one turn for a device and returns the agent's result dict."""
    with _lock:
        sesion = _sesiones.get(device_id)
    if sesion:
        agente, previo = sesion["agent"], sesion["state"]
    else:
        agente, previo = elegir_agente(texto), None
    payload = {"user_text": texto, "selected_agent": agente, "previous_state": previo, "device_id": device_id}
    resultado = handle_agent_request(payload) or {}
    with _lock:
        if resultado.get("delete_conversation"):
            _sesiones.pop(device_id, None)
        else:
            _sesiones[device_id] = {"agent": agente, "state": resultado.get("agent_state")}
    return resultado


def olvidar(device_id=None):
    with _lock:
        if device_id is None:
            _sesiones.clear()
        else:
            _sesiones.pop(device_id, None)
