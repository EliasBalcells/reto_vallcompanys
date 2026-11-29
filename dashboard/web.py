"""Flask routes of the dashboard.

Registered in app.py as a separate blueprint: it does not touch /agent nor the
contract with Brain.
"""
import os

from flask import Blueprint, jsonify, send_from_directory

from dashboard import store
from dashboard.datos import recordatorios_pendientes, resumen_granjas

_STATIC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
# Compiled React panel (source in dashboard-ui/, `npm run build` regenerates it here).
_GLASS = os.path.join(_STATIC, "glass")


def crear_blueprint(brain_api_factory, logger=None):
    """`brain_api_factory()` returns PedidoPienso's dict of Brain helpers."""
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
            fila.pop("pedidos", None)  # the detail is not needed in the panel
        return jsonify({"pedidos": store.list_pedidos(), "programados": prog})

    @bp.route("/api/pedidos/version", methods=["GET"])
    def api_pedidos_version():
        """Polled every few seconds by the panel: it reloads only when this changes
        (a new order, or a message sent or delivered)."""
        from PedidoPienso import mensajes

        try:
            msj = mensajes.version()
        except Exception:
            msj = ""
        return jsonify({"version": f"{store.version_pedidos()}|{msj}"})

    @bp.route("/api/sanidad", methods=["GET"])
    def api_sanidad():
        """Health book: open incidents and deaths of the active lot per farm."""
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
        """Per-animal consumption forecast of each valid farm."""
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

    @bp.route("/api/tiempo", methods=["GET"])
    def api_tiempo():
        """Heat, cold and frost alerts (Open-Meteo) for the valid farms, 3 days."""
        from PedidoPienso import tiempo

        api = brain_api_factory()
        farms = [f for f in api["get_farms"]().get("farms") or [] if f.get("Vigente") is not False]
        try:
            tiempo.precargar([f.get("Localidad") for f in farms])
        except Exception as exc:
            return jsonify({"granjas": [], "error": str(exc)}), 502
        salida = []
        for farm in farms:
            try:
                prev = tiempo.prevision(farm.get("Localidad"), 3)
                alertas = tiempo.alertas_granja(farm.get("Localidad"), 3)
            except Exception:
                prev, alertas = [], []
            salida.append({"granja": farm["Granja"], "nombre": farm.get("Nombre"),
                           "localidad": farm.get("Localidad"), "prevision": prev, "alertas": alertas})
        return jsonify({"granjas": salida})

    @bp.route("/api/parte", methods=["GET"])
    def api_parte():
        """The same daily report the watch answers."""
        from PedidoPienso.PedidoPiensoAgent import PedidoPiensoAgent

        agente = PedidoPiensoAgent({"user_text": ""}, brain_api_factory(), logger)
        texto, voz = agente._parte_del_dia()
        return jsonify({"texto": texto, "voz": voz})

    @bp.route("/api/recomendaciones", methods=["GET"])
    def api_recomendaciones():
        """What to do today on each farm (critico, revisar…), with the suggested order already validated."""
        from PedidoPienso import recomendaciones
        from PedidoPienso.PedidoPiensoAgent import PedidoPiensoAgent

        api = brain_api_factory()
        agente = PedidoPiensoAgent({"user_text": ""}, api, logger)
        try:
            hallazgos = recomendaciones.analizar(
                recomendaciones.reunir(api, log=logger.warning if logger else None), proponer=agente._proponer_pedido
            )
        except Exception as exc:
            if logger:
                logger.exception("dashboard: recomendaciones")
            return jsonify({"hallazgos": [], "error": str(exc)}), 502
        texto, voz = recomendaciones.recomendaciones(hallazgos)
        return jsonify({"hallazgos": hallazgos, "avisos": recomendaciones.avisos(hallazgos)[0], "texto": texto, "voz": voz})

    @bp.route("/api/silos", methods=["GET"])
    def api_silos():
        """Per-silo planning: (simulated) level, when it empties, free room and what to order."""
        from PedidoPienso import planificacion_silos

        try:
            return jsonify({"granjas": planificacion_silos.plan_todas(brain_api_factory()),
                            "aviso": planificacion_silos.AVISO})
        except Exception as exc:
            if logger:
                logger.exception("dashboard: planificación de silos")
            return jsonify({"granjas": [], "error": str(exc)}), 502

    @bp.route("/api/presentes", methods=["GET"])
    def api_presentes():
        """People present on each farm per the master terminal (simulated Tempo)."""
        from PedidoPienso import presencia

        api = brain_api_factory()
        try:
            farms = [f for f in api["get_farms"]().get("farms") or [] if f.get("Vigente") is not False]
            gente = presencia.presentes(farms)
        except Exception as exc:
            if logger:
                logger.exception("dashboard: presentes")
            return jsonify({"presentes": [], "error": str(exc)}), 502
        return jsonify({"presentes": gente, "aviso": presencia.AVISO})

    @bp.route("/api/mensajes", methods=["GET"])
    def api_mensajes():
        """Messages sent from the watch to other workers (simulated)."""
        from PedidoPienso import mensajes

        api = brain_api_factory()
        try:
            farms = [f for f in api["get_farms"]().get("farms") or [] if f.get("Vigente") is not False]
            return jsonify({"mensajes": mensajes.listar(farms), "aviso": mensajes.AVISO})
        except Exception as exc:
            if logger:
                logger.exception("dashboard: mensajes")
            return jsonify({"mensajes": [], "error": str(exc)}), 502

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
        import os

        if os.environ.get("BRAIN_FUENTE", "").lower() == "local":
            import config
            from brain_local import servicios

            pendientes = servicios.crear_api_recordatorios(config.DEVICE_ID)["list_reminders"](limit=50)["reminders"]
            return jsonify({"recordatorios": pendientes, "aviso": "Modo local: recordatorios en la réplica local de Brain."})
        try:
            return jsonify({"recordatorios": recordatorios_pendientes()})
        except Exception as exc:
            if logger:
                logger.exception("dashboard: no se pudieron leer los recordatorios")
            return jsonify({"recordatorios": [], "error": str(exc)}), 502

    return bp
