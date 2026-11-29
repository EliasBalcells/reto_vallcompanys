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

    @bp.route("/api/tiempo", methods=["GET"])
    def api_tiempo():
        """Alertas de calor, frío y helada (Open-Meteo) de las granjas vigentes, 3 días."""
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
        """El mismo parte del día que responde el reloj."""
        from PedidoPienso.PedidoPiensoAgent import PedidoPiensoAgent

        agente = PedidoPiensoAgent({"user_text": ""}, brain_api_factory(), logger)
        texto, voz = agente._parte_del_dia()
        return jsonify({"texto": texto, "voz": voz})

    @bp.route("/api/recomendaciones", methods=["GET"])
    def api_recomendaciones():
        """Qué hacer hoy en cada granja (crítico, revisar…), con el pedido sugerido ya validado."""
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
        """Planificación por silo: nivel (simulado), cuándo se vacía, espacio libre y qué pedir."""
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
        """Personas presentes en cada granja según el fichador maestro (Tempo simulado)."""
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
        """Mensajes enviados desde el reloj a otros trabajadores (simulado)."""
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
