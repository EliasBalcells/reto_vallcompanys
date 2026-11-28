"""Rutas Flask del dashboard.

Se registra en app.py como un blueprint aparte: no toca /agent ni el contrato
con Brain.
"""
import copy
import os
import threading
import time

from flask import Blueprint, jsonify, request, send_from_directory

from common import brain_cache
from dashboard import store
from dashboard.datos import crear_recordatorio, recomendaciones, recordatorios_pendientes, resumen_granjas

COPILOTO_TTL_SEGUNDOS = 30.0


def _minuto(fecha):
    """«2026-11-30T12:30:00» y «2026-11-30 12:30» → «2026-11-30 12:30»."""
    return str(fecha or "").replace("T", " ")[:16]

_STATIC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
# Panel React compilado (código fuente en dashboard-ui/, `npm run build` lo regenera aquí).
_GLASS = os.path.join(_STATIC, "glass")


def crear_blueprint(brain_api_factory, logger=None):
    """`brain_api_factory()` devuelve el dict de helpers de Brain de PedidoPienso."""
    bp = Blueprint("dashboard", __name__, url_prefix="/dashboard")

    @bp.route("", methods=["GET"])
    @bp.route("/", methods=["GET"])
    def pagina():
        return send_from_directory(_STATIC, "index.html")

    @bp.route("/glass", methods=["GET"])
    @bp.route("/glass/", methods=["GET"])
    def glass():
        return send_from_directory(_GLASS, "index.html")

    @bp.route("/glass/<path:ruta>", methods=["GET"])
    def glass_archivo(ruta):
        return send_from_directory(_GLASS, ruta)

    @bp.route("/api/pedidos", methods=["GET"])
    def api_pedidos():
        from PedidoPienso import programados

        try:
            prog = programados.listar(estado="pendiente") + programados.recientes(limit=5)
        except Exception:
            prog = []
        for fila in prog:
            fila.pop("pedidos", None)  # el detalle no hace falta en el panel
        return jsonify({"pedidos": store.list_pedidos(), "programados": prog})

    @bp.route("/api/granjas", methods=["GET"])
    def api_granjas():
        try:
            return jsonify({"granjas": resumen_granjas(brain_api_factory())})
        except Exception as exc:
            if logger:
                logger.exception("dashboard: no se pudieron leer las granjas")
            return jsonify({"granjas": [], "error": str(exc)}), 502

    cache = {"momento": None, "datos": None}
    candado = threading.Lock()

    def hallazgos():
        """Recomendaciones del copiloto, recalculadas como mucho cada 30 s."""
        with candado:
            if cache["datos"] is None or time.monotonic() - cache["momento"] > COPILOTO_TTL_SEGUNDOS:
                cache["datos"] = recomendaciones(brain_api_factory())
                cache["momento"] = time.monotonic()
            return copy.deepcopy(cache["datos"])

    def programados():
        """Alarmas ya pendientes, como {(texto, minuto)}; vacío si Brain no responde."""
        try:
            return {(r["text"], _minuto(r["scheduled_at"])) for r in recordatorios_pendientes()}
        except Exception:
            return set()

    @bp.route("/api/copiloto", methods=["GET"])
    def api_copiloto():
        try:
            lista = hallazgos()
        except Exception as exc:
            if logger:
                logger.exception("dashboard: no se pudo calcular el copiloto")
            return jsonify({"hallazgos": [], "error": str(exc)}), 502
        ya = programados()
        for h in lista:
            if h["recordatorio"]:
                h["recordatorio"]["programado"] = (h["recordatorio"]["texto"], h["recordatorio"]["scheduled_at"]) in ya
        return jsonify({"hallazgos": lista})

    @bp.route("/api/copiloto/<granja>/recordatorio", methods=["POST"])
    def api_copiloto_recordatorio(granja):
        """Programa en el reloj la alarma que propone el copiloto para esa granja.

        Es lo único que escribe el copiloto, y solo con confirmación explícita. El
        texto y la hora salen del cálculo del servidor, nunca del navegador, y una
        alarma que ya existe no se duplica.
        """
        cuerpo = request.get_json(silent=True)
        if not isinstance(cuerpo, dict) or cuerpo.get("confirmar") is not True:
            return jsonify({"error": "Falta la confirmación (confirmar: true)."}), 400
        try:
            hallazgo = next((h for h in hallazgos() if h["granja"] == granja), None)
        except Exception as exc:
            if logger:
                logger.exception("dashboard: no se pudo calcular el copiloto")
            return jsonify({"error": str(exc)}), 502
        if hallazgo is None:
            return jsonify({"error": "Esa granja no está entre las vigentes."}), 404
        recordatorio = hallazgo["recordatorio"]
        if not recordatorio:
            return jsonify({"error": "Esa granja no necesita ningún aviso."}), 400
        if (recordatorio["texto"], recordatorio["scheduled_at"]) in programados():
            return jsonify({"creado": False, "ya_programado": True, "recordatorio": recordatorio})
        try:
            creado = crear_recordatorio(recordatorio["texto"], recordatorio["scheduled_at"], recordatorio["tono"])
        except Exception as exc:
            if logger:
                logger.exception("dashboard: no se pudo crear el recordatorio")
            return jsonify({"error": f"Brain no ha creado la alarma: {exc}"}), 502
        brain_cache.clear()  # el agente de Recordatorios no debe servir una lista antigua
        return jsonify({"creado": True, "ya_programado": False, "recordatorio": recordatorio, "reminder": creado})

    @bp.route("/api/recordatorios", methods=["GET"])
    def api_recordatorios():
        try:
            return jsonify({"recordatorios": recordatorios_pendientes()})
        except Exception as exc:
            if logger:
                logger.exception("dashboard: no se pudieron leer los recordatorios")
            return jsonify({"recordatorios": [], "error": str(exc)}), 502

    return bp
