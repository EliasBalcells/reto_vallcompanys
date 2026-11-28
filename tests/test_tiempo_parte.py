"""Alertas de tiempo y parte del día: python3 -m unittest tests.test_tiempo_parte

La previsión se simula (sin red). Las granjas salen de la copia local de Brain.
"""

import os
import tempfile
import unittest
from datetime import date, timedelta
from unittest import mock

from brain_local import db
from PedidoPienso import programados, sanidad, tiempo
from tests.test_flujo_pedido import llm, pedido, turno


def dia(desfase, tmax, tmin, humedad=60):
    return {"fecha": (date.today() + timedelta(days=desfase)).isoformat(), "tmax": tmax, "tmin": tmin, "humedad": humedad}


SUAVE = [dia(0, 14, 6), dia(1, 15, 7), dia(2, 16, 8)]


def prevision_falsa(por_localidad):
    def prevision(localidad, dias=3, fetch=None):
        return por_localidad.get(str(localidad).upper(), SUAVE)[:dias]
    return prevision


class IndicesTest(unittest.TestCase):
    def test_thi_y_riesgos(self):
        self.assertGreaterEqual(tiempo.thi(35, 60), tiempo.THI_ALTO)
        self.assertLess(tiempo.thi(20, 60), tiempo.THI_MODERADO)
        self.assertEqual(tiempo.riesgos_dia(dia(0, 10, -3))[0][0], "helada")
        self.assertEqual(tiempo.riesgos_dia(dia(0, 10, 1))[0][0], "frio")
        self.assertEqual(tiempo.riesgos_dia(dia(0, 18, 8)), [])

    def test_coordenadas_fijas_y_busqueda_en_espana(self):
        self.assertEqual(tiempo.coordenadas("NAVARRA"), (42.8125, -1.6458))  # Pamplona, no México
        llamadas = []

        def fetch(url, params):
            llamadas.append(params)
            return {"results": [{"latitude": 1.0, "longitude": 2.0}]}
        self.assertEqual(tiempo.coordenadas("Soria", fetch), (1.0, 2.0))
        self.assertEqual(llamadas[0]["countryCode"], "ES")


class AgenteTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {
            "BRAIN_LOCAL_DB": os.path.join(self.dir.name, "b.sqlite3"),
            "PROGRAMADOS_DB": os.path.join(self.dir.name, "p.sqlite3"),
            "DASHBOARD_DB": os.path.join(self.dir.name, "d.sqlite3"),
        })
        self.env.start()
        self.brain = db.api()

    def tearDown(self):
        self.env.stop()
        self.dir.cleanup()

    def test_tiempo_de_una_granja_con_helada(self):
        frio = [dia(0, 9, 1), dia(1, 8, -2), dia(2, 10, 3)]
        with mock.patch.object(tiempo, "prevision", prevision_falsa({"LLEIDA": frio})):
            r = turno(self.brain, None, "¿va a helar en los almendros?", llm("PP_INFO_TIEMPO", pedido("los almendros")))
        self.assertIn("Los Almendros (Lleida): mañana entre -2 y 8 °C.", r["reply"])
        self.assertIn("mañana helada (-2 °C): protege bebederos y tuberías del agua", r["reply"])
        self.assertIn("hoy frío (1 °C)", r["reply"])

    def test_tiempo_de_todas_agrupado(self):
        helada = [dia(0, 9, 3), dia(1, 6, -4), dia(2, 8, 2)]
        with mock.patch.object(tiempo, "prevision", prevision_falsa({"SEGOVIA": helada})):
            r = turno(self.brain, None, "¿hay riesgo de heladas?", llm("PP_INFO_TIEMPO"))
        self.assertIn("Mañana helada en El Encinar (Segovia)", r["reply"])
        self.assertNotIn("Los Almendros", r["reply"])

    def test_sin_riesgo_y_sin_red(self):
        with mock.patch.object(tiempo, "prevision", prevision_falsa({})):
            r = turno(self.brain, None, "¿hará calor?", llm("PP_INFO_TIEMPO"))
        self.assertEqual(r["reply"], "Sin riesgo de calor ni de frío en ninguna granja los próximos 3 días.")
        with mock.patch.object(tiempo, "prevision", side_effect=OSError("sin red")):
            r = turno(self.brain, None, "¿hará calor?", llm("PP_INFO_TIEMPO"))
        self.assertEqual(r["reply"], "No he podido consultar el tiempo ahora.")

    def test_parte_del_dia_junta_todo_y_no_toca_el_pedido(self):
        sanidad.registrar_incidencia("0001", "03", "tos y fiebre", 6)
        programados.programar([{"Granja": "0003", "Lineas": []}], programados._ahora() + timedelta(days=1), True)
        lineas = [{"Pienso": "CC-31", "LineasPienso": [{"Kilos": "8000", "Silo": "1"}]}]
        en_curso = {"ModelName": "PedidoPienso", "ModelParms": {
            "Pedido": [pedido("0001", lineas, lote="03", fecha="20261130")], "Estado": "PP_CAPTURE", "Validado": "No"}}
        helada = [dia(0, 9, 3), dia(1, 6, -4)]
        with mock.patch.object(tiempo, "prevision", prevision_falsa({"SEGOVIA": helada})):
            r = turno(self.brain, en_curso, "¿cómo está todo?", llm("PP_INFO_PARTE"))
        texto = r["reply"]
        self.assertTrue(texto.startswith("Informe de las granjas. Sanidad: 1 incidencia abierta (Los Almendros)."))
        self.assertIn("Tiempo: Mañana helada en El Encinar (Segovia)", texto)
        self.assertIn("1 pedido programado; el próximo, Can Rovira", texto)
        self.assertEqual(r["agent_state"]["ModelParms"]["Pedido"][0]["Lineas"], lineas)
        self.assertIn("¿Seguimos con el pedido?", texto)

    def test_parte_tranquilo(self):
        from PedidoPienso import presencia

        with mock.patch.object(tiempo, "prevision", prevision_falsa({})), \
             mock.patch.object(presencia, "presentes", lambda farms, granja=None, ahora=None: []):
            r = turno(self.brain, None, "dame el parte", llm("PP_INFO_PARTE"))
        self.assertEqual(r["reply"], "Informe de las granjas. Sanidad: sin incidencias. Tiempo: sin riesgo hoy ni mañana.")
        self.assertEqual(r["voice_reply"], "Todo en orden.")


if __name__ == "__main__":
    unittest.main()


class UnaSolaLlamadaTest(unittest.TestCase):
    def setUp(self):
        tiempo._CACHE.clear()

    def test_todas_las_localidades_en_una_peticion(self):
        llamadas = []

        def fetch(url, params):
            llamadas.append(params)
            n = len(params["latitude"].split(","))
            return [{"daily": {"time": ["2026-11-28"], "temperature_2m_max": [10], "temperature_2m_min": [-1 - i],
                               "relative_humidity_2m_mean": [80]}} for i in range(n)]
        tiempo.precargar(["LLEIDA", "SEGOVIA", "LLEIDA"], fetch)
        self.assertEqual(len(llamadas), 1)
        self.assertEqual(len(llamadas[0]["latitude"].split(",")), 2)
        self.assertEqual(tiempo.prevision("SEGOVIA", 3, fetch)[0]["tmin"], -2)
        self.assertEqual(len(llamadas), 1)  # ya en caché


class RedDeSeguridadParteTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {
            "BRAIN_LOCAL_DB": os.path.join(self.dir.name, "b.sqlite3"),
            "PROGRAMADOS_DB": os.path.join(self.dir.name, "p.sqlite3"),
            "DASHBOARD_DB": os.path.join(self.dir.name, "d.sqlite3"),
        })
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.dir.cleanup()

    def test_si_el_llm_lo_toma_por_saludo_se_da_el_parte(self):
        from PedidoPienso.PedidoPiensoAgent import pide_parte
        for frase in ["¿Cómo está todo?", "dame el parte", "¿alguna novedad?", "¿cómo van las granjas?",
                      "Hazme un informe", "hazme un informe de las granjas", "prepárame el informe del día",
                      "quiero un informe"]:
            self.assertTrue(pide_parte(frase), frase)
        for frase in ["hola", "quiero un pedido", "¿cómo está Los Almendros de salud?", "informa al veterinario"]:
            self.assertFalse(pide_parte(frase), frase)
        with mock.patch.object(tiempo, "prevision", prevision_falsa({})):
            r = turno(db.api(), None, "¿cómo está todo?",
                      llm("PP_WAITING_REQUEST", msg="Todo bien. ¿Quieres hacer un pedido?"))
        self.assertTrue(r["reply"].startswith("Informe de las granjas."))
