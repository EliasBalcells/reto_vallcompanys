"""Weather alerts and the daily report."""

from datetime import datetime

from PedidoPienso import presencia, programados, sanidad, tiempo
from PedidoPienso.matching import normalize
from PedidoPienso.numeros import _fmt_kg, _texto
from PedidoPienso.fechas import _cuando


class TiempoFlow:
    """Weather alerts and the daily report."""

    # ------------------------------------------------------------------
    # Alertas de tiempo (Open-Meteo) y parte del día (funcionalidades adicionales).
    # ------------------------------------------------------------------
    def _granjas_vigentes(self):
        return [f for f in self.brain_api["get_farms"]().get("farms") or [] if f.get("Vigente") is not False]

    def _alertas_tiempo(self, farms, dias):
        """{granja: [alertas]}. Una sola llamada a Open-Meteo para todas las localidades."""
        try:
            tiempo.precargar([f.get("Localidad") for f in farms])
        except Exception as exc:
            self.log("tiempo no disponible: %s", exc)
        salida = {}
        for farm in farms:
            try:
                salida[farm["Granja"]] = tiempo.alertas_granja(farm.get("Localidad"), dias)
            except Exception as exc:
                self.log("tiempo %s no disponible: %s", farm.get("Localidad"), exc)
                salida[farm["Granja"]] = None
        return salida

    def _info_tiempo(self):
        dias = 7 if "semana" in normalize(self.userMessageText) else 3
        periodo = "esta semana" if dias == 7 else "los próximos 3 días"
        granja, _ = self._granja_para_consulta(obligatoria=False)
        if granja:
            farm = self.brain_api["get_farm"](granja).get("farm") or {}
            nombre = _texto(farm.get("Nombre")) or granja
            lugar = _texto(farm.get("Localidad")).title()
            try:
                dias_prev = tiempo.prevision(farm.get("Localidad"), dias)
                alertas = tiempo.alertas_granja(farm.get("Localidad"), dias)
            except Exception as exc:
                self.log("tiempo no disponible: %s", exc)
                return "No he podido consultar el tiempo ahora.", "No he podido consultar el tiempo."
            if not dias_prev:
                return f"No tengo previsión para {lugar}.", "No tengo previsión."
            manana = dias_prev[1] if len(dias_prev) > 1 else dias_prev[0]
            base = f"{nombre} ({lugar}): mañana entre {round(manana['tmin'])} y {round(manana['tmax'])} °C."
            if not alertas:
                return f"{base} Sin riesgo de calor ni de frío en {periodo}.", f"{nombre}: sin riesgo de tiempo."
            frases = "; ".join(tiempo.frase_alerta(a) for a in alertas[:3])
            return f"{base} Ojo: {frases}.", f"{nombre}: {tiempo.frase_alerta(alertas[0])}."
        farms = self._granjas_vigentes()
        por_granja = self._alertas_tiempo(farms, dias)
        if all(v is None for v in por_granja.values()):
            return "No he podido consultar el tiempo ahora.", "No he podido consultar el tiempo."
        texto, voz = self._resumen_alertas(farms, por_granja)
        if not texto:
            return f"Sin riesgo de calor ni de frío en ninguna granja {periodo}.", "Sin riesgo de tiempo."
        return texto, voz

    def _resumen_alertas(self, farms, por_granja, maximo=3):
        """Agrupa por riesgo y día: «Mañana helada en El Encinar (Segovia) y …»."""
        grupos = {}
        for farm in farms:
            for a in por_granja.get(farm["Granja"]) or []:
                clave = (a["fecha"], a["tipo"], a["cuando"])
                grupos.setdefault(clave, []).append(f"{farm.get('Nombre')} ({_texto(farm.get('Localidad')).title()})")
        if not grupos:
            return None, None
        frases = []
        for (fecha, tipo, cuando), sitios in sorted(grupos.items())[:maximo]:
            que = {"calor": "calor", "helada": "helada", "frio": "frío"}[tipo]
            lista = ", ".join(sitios[:3]) + (f" y {len(sitios) - 3} más" if len(sitios) > 3 else "")
            frases.append(f"{cuando.capitalize()} {que} en {lista}: {tiempo.CONSEJO[tipo]}.")
        primero = sorted(grupos)[0]
        voz = f"{primero[2].capitalize()} {'helada' if primero[1] == 'helada' else primero[1]} en {len(grupos[primero])} granjas."
        return " ".join(frases), voz

    def _parte_del_dia(self):
        """Resumen corto de todo: sanidad, tiempo, programados y pedidos de hoy."""
        partes, voz = [], []
        farms = []
        try:
            farms = self._granjas_vigentes()
        except Exception as exc:
            self.log("parte: granjas no disponibles: %s", exc)

        # Sanidad: incidencias abiertas y bajas por encima de lo normal.
        try:
            abiertas = sanidad.incidencias_abiertas()
            con_alerta = []
            for farm in farms:
                lote, animales = self._lote_activo(farm["Granja"])
                if lote and sanidad.resumen_bajas(farm["Granja"], lote, animales)[4]:
                    con_alerta.append(farm.get("Nombre"))
            if abiertas:
                nombres = sorted({self._nombre_granja(i["granja"]) for i in abiertas})
                partes.append(f"Sanidad: {len(abiertas)} incidencia{'s' if len(abiertas) > 1 else ''} abierta{'s' if len(abiertas) > 1 else ''} ({', '.join(nombres)}).")
                voz.append(f"{len(abiertas)} incidencias abiertas")
            if con_alerta:
                partes.append(f"Bajas por encima de lo normal en {', '.join(con_alerta)}.")
                voz.append("bajas altas")
            if not abiertas and not con_alerta:
                partes.append("Sanidad: sin incidencias.")
        except Exception as exc:
            self.log("parte: sanidad no disponible: %s", exc)

        # Tiempo: alertas de hoy y mañana.
        if farms:
            por_granja = self._alertas_tiempo(farms, 2)
            if any(v is not None for v in por_granja.values()):
                texto, voz_tiempo = self._resumen_alertas(farms, por_granja, maximo=2)
                partes.append(f"Tiempo: {texto}" if texto else "Tiempo: sin riesgo hoy ni mañana.")
                if voz_tiempo:
                    voz.append(voz_tiempo.rstrip(".").lower())

        # Personal presente (fichajes simulados de Tempo).
        if farms:
            try:
                gente = presencia.presentes(farms)
                if gente:
                    n_granjas = len({p["granja"] for p in gente})
                    partes.append(f"Personal: {len(gente)} persona{'s' if len(gente) > 1 else ''} en {n_granjas} granja{'s' if n_granjas > 1 else ''}.")
            except Exception as exc:
                self.log("parte: presencia no disponible: %s", exc)

        # Pedidos programados pendientes.
        try:
            pendientes = programados.listar(estado="pendiente")
            if pendientes:
                siguiente = datetime.strptime(pendientes[0]["ejecutar"], programados.FORMATO)
                partes.append(
                    f"{len(pendientes)} pedido{'s' if len(pendientes) > 1 else ''} programado{'s' if len(pendientes) > 1 else ''};"
                    f" el próximo, {self._nombre_granja(pendientes[0]['granja'])} el {_cuando(siguiente)}."
                )
                voz.append(f"{len(pendientes)} programados")
        except Exception as exc:
            self.log("parte: programados no disponibles: %s", exc)

        # Pedidos creados hoy (registro del panel).
        try:
            from dashboard import store

            hoy = datetime.now().strftime("%Y-%m-%d")
            de_hoy = [p for p in store.list_pedidos() if str(p.get("creado", "")).startswith(hoy)]
            if de_hoy:
                kilos = sum(p.get("kilos_totales") or 0 for p in de_hoy)
                if len(de_hoy) == 1:
                    partes.append(f"Hoy se ha creado 1 pedido ({_fmt_kg(kilos)} kg).")
                else:
                    partes.append(f"Hoy se han creado {len(de_hoy)} pedidos ({_fmt_kg(kilos)} kg).")
        except Exception as exc:
            self.log("parte: pedidos no disponibles: %s", exc)

        if not partes:
            return "No he podido preparar el parte ahora.", "No he podido preparar el parte."
        resumen_voz = ("Informe: " + ", ".join(voz) + ".") if voz else "Todo en orden."
        return "Informe de las granjas. " + " ".join(partes), resumen_voz
