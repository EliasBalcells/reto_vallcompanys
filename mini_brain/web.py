"""Routes the watch calls: /ask (audio or text) and /watch/reminders/{pending,shown,dismiss}."""
import json

from flask import Blueprint, Response, jsonify, request

from brain_local import servicios
from mini_brain import enrutado, voz

# The watch parses the answer with a 2048-byte JSON buffer: keep the reply well below it.
MAX_REPLY = 1200


def _recortar(texto):
    texto = (texto or "").strip()
    return texto if len(texto) <= MAX_REPLY else texto[: MAX_REPLY - 1].rstrip() + "…"


def _json_utf8(datos, status=200):
    """Raw UTF-8 (no \\u escapes) so the watch shows accents without decoding them."""
    return Response(json.dumps(datos, ensure_ascii=False), status=status, mimetype="application/json; charset=utf-8")


def crear_blueprint(handle_agent_request, device_id_por_defecto, logger=None):
    bp = Blueprint("mini_brain", __name__)

    def _device():
        return request.headers.get("X-Device-Id") or request.args.get("device_id") or device_id_por_defecto

    @bp.route("/ask", methods=["POST"])
    def ask():
        device_id = _device()
        try:
            if request.is_json:  # for tests and scripts: {"text": "..."}
                texto = str((request.get_json(silent=True) or {}).get("text") or "").strip()
            else:
                texto = voz.transcribir(request.get_data())
            if logger:
                logger.info("mini-Brain /ask | device=%s | texto=%r", device_id, texto)
            if not texto:
                return _json_utf8({"reply": "No te he entendido. ¿Puedes repetirlo?", "user_text": ""})
            resultado = enrutado.responder(device_id, texto, handle_agent_request)
            reply = _recortar(resultado.get("reply")) or "No tengo respuesta para eso."
            return _json_utf8({"reply": reply, "user_text": texto})
        except Exception as error:
            if logger:
                logger.exception("mini-Brain: error en /ask")
            return _json_utf8({"reply": f"Error del servidor: {error}"[:200]}, 500)

    @bp.route("/watch/reminders/pending", methods=["GET"])
    def pendiente():
        r = servicios.recordatorio_vencido(_device())
        return _json_utf8({"has_reminder": bool(r), "reminder": r})

    def _accion(nombre):
        datos = request.get_json(silent=True) or {}
        ok = servicios.marcar_recordatorio(datos.get("device_id") or _device(), datos.get("reminder_id"), nombre)
        return jsonify({"ok": ok}), 200

    @bp.route("/watch/reminders/shown", methods=["POST"])
    def mostrado():
        return _accion("shown")

    @bp.route("/watch/reminders/dismiss", methods=["POST"])
    def descartado():
        return _accion("dismiss")

    return bp
