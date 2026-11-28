"""Rutas Flask del dashboard.

Se registra en app.py como un blueprint aparte: no toca /agent ni el contrato
con Brain.
"""
import os

from flask import Blueprint, jsonify, send_from_directory

from dashboard import store
from dashboard.datos import recordatorios_pendientes, resumen_granjas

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

    @bp.route("/api/sanidad", methods=["GET"])
    def api_sanidad():
        """Libro sanitario: incidencias abiertas y bajas del lote activo por granja."""
        from PedidoPienso import sanidad

        api = brain_api_factory()
        granjas = []
        try:
            for farm in api["get_farms"]().get("farms") or []:
                g = farm["Granja"]
                lotes = api["get_farm_lots"](g).get("lots") or []
                activo = next((l for l in lotes if l.get("Estado") is True), None)
                fila = {"granja": g, "nombre": farm.get("Nombre"), "incidencias": sanidad.incidencias_abiertas(g)}
                if activo:
                    total, pct_lote, semana, _, alerta = sanidad.resumen_bajas(g, activo["Lote"], int(activo.get("Cantidad") or 0))
                    fila.update({"lote": activo["Lote"], "animales": activo.get("Cantidad"), "bajas": total,
                                 "bajas_pct": round(pct_lote, 2), "bajas_semana": semana, "alerta": alerta})
                granjas.append(fila)
            return jsonify({"granjas": granjas})
        except Exception as exc:
            if logger:
                logger.exception("dashboard: libro sanitario")
            return jsonify({"granjas": [], "error": str(exc)}), 502

    @bp.route("/api/consumo", methods=["GET"])
    def api_consumo():
        """Previsión de consumo por animal de cada granja vigente."""
        from PedidoPienso import consumo

        api = brain_api_factory()
        salida = []
        for farm in api["get_farms"]().get("farms") or []:
            try:
                datos = consumo.calcular(api, farm["Granja"]) or {}
            except Exception as exc:
                datos = {"error": str(exc)}
            salida.append(dict(datos, granja=farm["Granja"], nombre=farm.get("Nombre")))
        return jsonify({"granjas": salida})

    @bp.route("/api/granjas", methods=["GET"])
    def api_granjas():
        try:
            return jsonify({"granjas": resumen_granjas(brain_api_factory())})
        except Exception as exc:
            if logger:
                logger.exception("dashboard: no se pudieron leer las granjas")
            return jsonify({"granjas": [], "error": str(exc)}), 502

    @bp.route("/api/recordatorios", methods=["GET"])
    def api_recordatorios():
        try:
            return jsonify({"recordatorios": recordatorios_pendientes()})
        except Exception as exc:
            if logger:
                logger.exception("dashboard: no se pudieron leer los recordatorios")
            return jsonify({"recordatorios": [], "error": str(exc)}), 502

    return bp
