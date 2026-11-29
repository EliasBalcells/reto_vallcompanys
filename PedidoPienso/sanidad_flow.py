"""Health book and per-animal feed consumption."""

from PedidoPienso import consumo, sanidad
from PedidoPienso.numeros import _fmt_kg, _texto


class SanidadFlow:
    """Health book and per-animal feed consumption."""

    # ------------------------------------------------------------------
    # Libro sanitario y previsión de consumo (funcionalidad adicional).
    # Datos sanitarios en la base local (PedidoPienso/sanidad.py); consumo con
    # los datos reales de Brain (PedidoPienso/consumo.py). No tocan el pedido.
    # ------------------------------------------------------------------
    def _libro_sanitario(self, estado):
        obligatoria = estado != "PP_INFO_SANIDAD"
        granja, aviso = self._granja_para_consulta(obligatoria=obligatoria)
        if aviso:
            return aviso, aviso
        if estado == "PP_INFO_SANIDAD" and not granja:
            return self._sanidad_general()
        if estado == "PP_INFO_CONSUMO":
            return self._consumo(granja)
        nombre = self._nombre_granja(granja)
        lote, animales = self._lote_activo(granja)
        if estado == "PP_SANIDAD_CERRAR":
            n = sanidad.cerrar_incidencias(granja)
            if not n:
                return f"{nombre} no tenía incidencias abiertas.", "No había incidencias abiertas."
            if n == 1:
                return f"Cerrada la incidencia de {nombre}.", "Incidencia cerrada."
            return f"Cerradas {n} incidencias de {nombre}.", "Incidencias cerradas."
        if estado == "PP_INFO_SANIDAD":
            return self._sanidad_granja(granja, nombre, lote, animales)
        if not lote:
            return f"{nombre} no tiene lote activo: no puedo apuntarlo.", "No hay lote activo."
        datos = getattr(self, "_sanidad", {}) or {}
        if estado == "PP_SANIDAD_BAJAS":
            return self._apuntar_bajas(granja, nombre, lote, animales, datos)
        return self._apuntar_incidencia(granja, nombre, lote, animales, datos)

    def _lote_activo(self, granja):
        lotes = self.brain_api["get_farm_lots"](granja).get("lots") or []
        activo = next((l for l in lotes if isinstance(l, dict) and l.get("Estado") is True), None)
        if not activo:
            return None, 0
        return _texto(activo.get("Lote")), int(activo.get("Cantidad") or 0)

    def _apuntar_incidencia(self, granja, nombre, lote, animales, datos):
        descripcion = _texto(datos.get("Sintomas")) or self.userMessageText
        afectados = sanidad._entero(datos.get("Afectados"))
        _, sintomas, enfermedades = sanidad.registrar_incidencia(granja, lote, descripcion, afectados)
        quienes = f"{afectados} " if afectados else ""
        cuota = f" ({sanidad.pct(100.0 * afectados / animales)} del lote)" if afectados and animales else ""
        if not sintomas:
            return (
                f"Apuntado en {nombre}, lote {lote}{cuota}. No reconozco los síntomas: si empeoran, "
                f"avisa al veterinario.",
                "Apuntado. Si empeoran, avisa al veterinario.",
            )
        lista = ", ".join(sanidad.NOMBRE_SINTOMA[s] for s in sintomas)
        texto = f"Apuntado en {nombre}: {quienes}con {lista}{cuota}."
        if enfermedades:
            nombres = " o ".join(e["nombre"] for e in enfermedades)
            primera = enfermedades[0]
            texto += f" Podría ser {nombres}. {primera['accion']}"
            voz = f"Apuntado. Podría ser {enfermedades[0]['nombre']}. {primera['accion']}"
        else:
            voz = "Apuntado. Avisa al veterinario."
        return f"{texto} {sanidad.AVISO}", voz

    def _apuntar_bajas(self, granja, nombre, lote, animales, datos):
        cantidad = sanidad._entero(datos.get("Bajas")) or sanidad._entero(self.userMessageText)
        if not cantidad or cantidad <= 0:
            return "¿Cuántas bajas apunto?", "¿Cuántas bajas?"
        sanidad.registrar_bajas(granja, lote, cantidad, _texto(datos.get("Causa")))
        total, pct_lote, semana, pct_semana, alerta = sanidad.resumen_bajas(granja, lote, animales)
        texto = (
            f"Apuntadas {cantidad} baja{'s' if cantidad > 1 else ''} en {nombre}. "
            f"El lote {lote} lleva {total} ({sanidad.pct(pct_lote)} de {animales})."
        )
        if alerta:
            texto += f" Está por encima de lo normal ({semana} esta semana): avisa al veterinario."
            voz = f"Apuntadas. Llevan {total}, por encima de lo normal. Avisa al veterinario."
        else:
            texto += " Dentro de lo normal."
            voz = f"Apuntadas. Llevan {total}, dentro de lo normal."
        return texto, voz

    def _sanidad_granja(self, granja, nombre, lote, animales):
        abiertas = sanidad.incidencias_abiertas(granja)
        partes = []
        if abiertas:
            ultima = abiertas[0]
            sintomas = ", ".join(sanidad.NOMBRE_SINTOMA[s] for s in ultima["sintomas"].split(",") if s)
            partes.append(
                f"{len(abiertas)} incidencia{'s' if len(abiertas) > 1 else ''} abierta{'s' if len(abiertas) > 1 else ''};"
                f" la última, {sintomas or 'sin síntomas claros'} ({ultima['fecha'][5:16].replace('-', '/', 1)})."
            )
        else:
            partes.append("Sin incidencias abiertas.")
        if lote:
            total, pct_lote, _, _, alerta = sanidad.resumen_bajas(granja, lote, animales)
            partes.append(
                f"Lote {lote}: {total} bajas apuntadas ({sanidad.pct(pct_lote)})"
                + (", por encima de lo normal." if alerta else ".")
            )
        voz = f"{nombre}: {len(abiertas)} incidencias abiertas." if abiertas else f"{nombre}: sin incidencias."
        return f"{nombre}: " + " ".join(partes), voz

    def _sanidad_general(self):
        abiertas = sanidad.incidencias_abiertas()
        if not abiertas:
            return "No hay incidencias sanitarias abiertas en ninguna granja.", "No hay incidencias abiertas."
        por_granja = {}
        for inc in abiertas:
            por_granja.setdefault(inc["granja"], []).append(inc)
        partes = [f"{self._nombre_granja(g)} ({len(v)})" for g, v in por_granja.items()]
        return (
            f"Hay incidencias abiertas en {', '.join(partes)}.",
            f"Hay incidencias en {len(por_granja)} granja{'s' if len(por_granja) > 1 else ''}.",
        )

    def _consumo(self, granja):
        nombre = self._nombre_granja(granja)
        datos = consumo.calcular(self.brain_api, granja)
        if not datos:
            return f"{nombre} no tiene lote activo.", "No tiene lote activo."
        vivos = datos["vivos"]
        bajas = f" ({datos['bajas']} bajas apuntadas)" if datos["bajas"] else ""
        texto = f"{nombre}: {vivos} animales{bajas}, {datos['dias']} días desde la entrada."
        if "kg_animal" not in datos:
            if datos["tipo"] == "MADRES":
                return texto + " Las granjas de madres no tienen previsión por etapas.", f"{nombre}: {vivos} madres."
            return texto + " No hay datos de consumo.", texto
        kg_dia = f"{datos['kg_animal_dia']:.2f}".replace(".", ",")
        kg_animal = f"{datos['kg_animal']:.1f}".replace(".", ",")
        texto += (
            f" Han comido {_fmt_kg(datos['real_total'])} kg: {kg_animal} kg por animal ({kg_dia} kg al día)."
        )
        if datos["dias_etapa"] is not None:
            texto += (
                f" Etapa {datos['etapa']}: faltan {_fmt_kg(datos['pendiente_etapa'])} kg, unos {datos['dias_etapa']}"
                f" días a este ritmo"
            )
            texto += f"; después toca {datos['pienso_siguiente']}." if datos["pienso_siguiente"] else "."
        texto += " Estimación a ritmo medio."
        voz = f"{kg_animal} kilos por animal. Etapa {datos['etapa']}, unos {datos['dias_etapa']} días para acabarla."
        return texto, voz
