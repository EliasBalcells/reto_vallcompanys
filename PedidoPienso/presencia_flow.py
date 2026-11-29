"""Who is on a farm, messages to workers and clock-in location."""

import re
from datetime import datetime

from PedidoPienso import mensajes, presencia
from PedidoPienso.matching import match_granja, normalize
from PedidoPienso.numeros import _texto


class PresenciaFlow:
    """Who is on a farm, messages to workers and clock-in location."""

    # ------------------------------------------------------------------
    # Personas presentes (réplica simulada de los fichajes de Tempo).
    # ------------------------------------------------------------------
    @staticmethod
    def _hora(fecha_hora):
        """«2026-11-28 07:38:00» -> «7:38»; si no es de hoy, «ayer a las 22:09»."""
        cuando = datetime.strptime(fecha_hora, presencia.FORMATO)
        hora = f"{cuando.hour}:{cuando.minute:02d}"
        return hora if cuando.date() == datetime.now().date() else f"ayer a las {hora}"

    def _info_presentes(self):
        farms = self._granjas_vigentes()
        granja, _ = self._granja_para_consulta(obligatoria=False)
        gente = presencia.presentes(farms, granja)
        if granja:
            nombre = self._nombre_granja(granja)
            if not gente:
                return f"Ahora no hay nadie fichado en {nombre}.", f"No hay nadie en {nombre}."
            lista = [f"{p['nombre']} ({presencia.nombre_corto_puesto(p['puesto'])}, desde las {self._hora(p['desde'])})" for p in gente]
            texto = f"En {nombre} hay {len(gente)} persona{'s' if len(gente) > 1 else ''}: " + self._enumerar(lista) + "."
            voz = f"En {nombre} hay {len(gente)}: " + self._enumerar([p["nombre"] for p in gente]) + "."
            return texto, voz
        if not gente:
            return "Ahora no hay nadie fichado en ninguna granja.", "No hay nadie fichado."
        por_granja = {}
        for p in gente:
            por_granja.setdefault(p["granja"], []).append(p)
        resumen = ", ".join(f"{self._nombre_granja(g)} {len(v)}" for g, v in por_granja.items())
        texto = f"Ahora hay {len(gente)} persona{'s' if len(gente) > 1 else ''} en {len(por_granja)} granja{'s' if len(por_granja) > 1 else ''}: {resumen}."
        vets = [p for p in gente if "veterinario" in p["puesto"].lower()]
        if vets:
            texto += " Servicio veterinario: " + self._enumerar([f"{v['nombre']} en {self._nombre_granja(v['granja'])}" for v in vets]) + "."
        return texto, f"Hay {len(gente)} personas en {len(por_granja)} granjas."

    @staticmethod
    def _enumerar(cosas):
        cosas = list(cosas)
        return cosas[0] if len(cosas) == 1 else ", ".join(cosas[:-1]) + " y " + cosas[-1]

    # ------------------------------------------------------------------
    # Mensajes a otros trabajadores (simulado, sobre la réplica de Tempo).
    # ------------------------------------------------------------------
    def _enviar_mensaje(self):
        datos = getattr(self, "_mensaje", {}) or {}
        texto_msj = mensajes.limpiar_texto(datos.get("Texto"))
        if not texto_msj:
            return "¿Qué mensaje le envío?", "¿Qué le digo?"
        farms = self._granjas_vigentes()
        granja, _ = self._granja_para_consulta(obligatoria=False)
        para = _texto(datos.get("Para"))
        dest, aclaracion = mensajes.destinatarios(farms, para, _texto(datos.get("Rol")), granja)
        if aclaracion:
            return aclaracion, aclaracion
        enviados = mensajes.enviar(farms, dest, texto_msj, granja)
        if len(enviados) == 1:
            m = enviados[0]
            texto = f"Enviado a {m['destinatario']}: «{texto_msj}»."
            if m["estado"] == "entregado":
                lugar = self._nombre_granja(m["granja"]) if m["granja"] else "la granja"
                texto += f" Ya lo tiene: está en {lugar} desde las {self._hora(m['desde'])}."
                voz = f"Enviado. {m['destinatario']} ya lo tiene."
            else:
                texto += " No ha fichado; se lo entregaré cuando entre."
                voz = f"Enviado. {m['destinatario']} lo recibirá al fichar."
            return texto, voz
        nombres = self._enumerar([m["destinatario"] for m in enviados])
        lugar = f" en {self._nombre_granja(granja)}" if granja else ""
        return f"Enviado a {len(enviados)} personas{lugar} ({nombres}): «{texto_msj}».", f"Enviado a {len(enviados)} personas."

    def _info_mensajes(self):
        farms = self._granjas_vigentes()
        para = _texto((getattr(self, "_mensaje", {}) or {}).get("Para"))
        if para:
            ultimo, encajan = mensajes.ultimo_a(farms, para)
            if len(encajan) != 1:
                return f"No sé a quién te refieres con «{para}».", "No sé a quién te refieres."
            nombre = encajan[0]["nombre"]
            if not ultimo:
                return f"No le has enviado ningún mensaje a {nombre}.", f"No le has escrito a {nombre}."
            if ultimo["estado"] == "entregado":
                return (f"Sí: {nombre} lo recibió a las {self._hora(ultimo['entregado'])} («{ultimo['texto']}»).",
                        f"Sí, {nombre} lo recibió.")
            return (f"Aún no: {nombre} no ha fichado desde que se lo enviaste («{ultimo['texto']}»). Se lo daré al entrar.",
                    f"Aún no, {nombre} no ha fichado.")
        lista = mensajes.listar(farms, limite=50)
        hoy = datetime.now().strftime("%Y-%m-%d")
        de_hoy = [m for m in lista if m["creado"].startswith(hoy)]
        if not de_hoy:
            return "Hoy no has enviado mensajes.", "Hoy no has enviado mensajes."
        pendientes = [m for m in de_hoy if m["estado"] == "pendiente"]
        texto = f"Hoy has enviado {len(de_hoy)} mensaje{'s' if len(de_hoy) > 1 else ''}: {len(de_hoy) - len(pendientes)} entregado{'s' if len(de_hoy) - len(pendientes) != 1 else ''}"
        if pendientes:
            texto += f" y {len(pendientes)} pendiente{'s' if len(pendientes) > 1 else ''} ({self._enumerar(sorted({m['destinatario'] for m in pendientes}))})"
        return texto + ".", f"{len(de_hoy)} mensajes, {len(pendientes)} pendientes."

    # ------------------------------------------------------------------
    # Ubicación por fichajes: el reloj sabe en qué granja está quien lo lleva.
    # ------------------------------------------------------------------
    def _mi_ubicacion(self):
        """{"granja", "desde", "empleado"} según los fichajes, o None. Se calcula una vez por turno."""
        if not hasattr(self, "_ubicacion_cache"):
            try:
                self._ubicacion_cache = presencia.ubicacion(self.payload.get("device_id"), self._granjas_vigentes())
            except Exception as exc:
                self.log("ubicación no disponible: %s", exc)
                self._ubicacion_cache = None
        return self._ubicacion_cache

    def _fichar(self):
        farms = self._granjas_vigentes()
        yo = presencia.empleado_del_reloj(self.payload.get("device_id"), farms)
        if not yo:
            return "Este reloj no está asignado a nadie en el sistema de fichajes.", "El reloj no tiene a nadie asignado."
        datos = getattr(self, "_fichaje", {}) or {}
        tipo = normalize(datos.get("Tipo") or "")
        if not tipo:
            tipo = "salida" if re.search(r"\b(salida|me voy|salgo|me marcho)\b", normalize(self.userMessageText)) else "entrada"
        ahora = datetime.now()
        nombre_persona = yo["nombre"].split()[0]
        if tipo.startswith("salida"):
            ubic = self._mi_ubicacion()
            if not ubic:
                return f"{nombre_persona}, no te consta ninguna entrada fichada.", "No tienes ninguna entrada fichada."
            presencia.fichar(yo["id"], ubic["granja"], "S", ahora)
            self._ubicacion_cache = None
            lugar = self._nombre_granja(ubic["granja"])
            return f"Salida fichada de {lugar} a las {ahora:%H:%M}, {nombre_persona}.", f"Salida fichada de {lugar}."
        granja = _texto(getattr(self, "_granja_consulta", ""))
        if not granja:
            return "¿En qué granja ficho la entrada?", "¿En qué granja?"
        farms_todas = self.brain_api["get_farms"](vigente_only=False).get("farms") or []
        res = match_granja(granja, farms_todas)
        if res["status"] != "ok":
            return f"No encuentro la granja «{granja}».", "No encuentro esa granja."
        presencia.fichar(yo["id"], res["value"], "E", ahora)
        self._ubicacion_cache = None
        lugar = self._nombre_granja(res["value"])
        return (f"Entrada fichada en {lugar} a las {ahora:%H:%M}, {nombre_persona}. "
                f"Ya no hace falta que me digas la granja.", f"Entrada fichada en {lugar}.")

    def _info_ubicacion(self):
        ubic = self._mi_ubicacion()
        yo = presencia.empleado_del_reloj(self.payload.get("device_id"), self._granjas_vigentes())
        quien = yo["nombre"].split()[0] if yo else ""
        if not ubic:
            return (f"No te ubico{', ' + quien if quien else ''}: no has fichado la entrada en ninguna granja. "
                    "Dime «ficha mi entrada en …».", "No has fichado en ninguna granja.")
        lugar = self._nombre_granja(ubic["granja"])
        return (f"Estás en {lugar}{', ' + quien if quien else ''}: fichaste la entrada a las {self._hora(ubic['desde'])}.",
                f"Estás en {lugar}.")
