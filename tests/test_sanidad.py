"""Libro sanitario y previsión de consumo: python3 -m unittest tests.test_sanidad

Usan la copia local de Brain (brain_local) como datos: animales, fechas y programa reales.
"""

import os
import tempfile
import unittest
from datetime import date
from unittest import mock

from brain_local import db
from PedidoPienso import consumo, sanidad
from tests.test_flujo_pedido import llm, pedido, turno


def con_sanidad(respuesta, **datos):
    respuesta["ModelParms"]["Sanidad"] = datos
    return respuesta


class SintomasTest(unittest.TestCase):
    def test_detecta_sintomas_dichos_por_voz(self):
        self.assertEqual(sanidad.detectar_sintomas("seis cerdos tosen y tienen fiebre"), ["tos", "fiebre"])
        self.assertEqual(sanidad.detectar_sintomas("tienen diarrea con sangre"), ["diarrea", "sangre"])
        self.assertEqual(sanidad.detectar_sintomas("están bien"), [])

    def test_orienta_hacia_la_enfermedad_que_mas_encaja(self):
        primera = sanidad.posibles_enfermedades(["tos", "fiebre", "estornudos"])[0]
        self.assertEqual(primera["id"], "gripe")
        self.assertEqual(sanidad.posibles_enfermedades(["diarrea", "sangre"])[0]["id"], "disenteria")

    def test_la_peste_porcina_africana_siempre_se_avisa(self):
        ids = [e["id"] for e in sanidad.posibles_enfermedades(["fiebre", "manchas_piel", "muertes"])]
        self.assertEqual(ids[0], "ppa")


class LibroSanitarioTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"BRAIN_LOCAL_DB": os.path.join(self.dir.name, "b.sqlite3")})
        self.env.start()
        self.brain = db.api()

    def tearDown(self):
        self.env.stop()
        self.dir.cleanup()

    def test_apuntar_incidencia_orienta_y_no_toca_el_pedido(self):
        lineas = [{"Pienso": "CC-31", "LineasPienso": [{"Kilos": "8000", "Silo": "1"}]}]
        en_curso = {"ModelName": "PedidoPienso", "ModelParms": {
            "Pedido": [pedido("0001", lineas, lote="03", fecha="20261130")], "Estado": "PP_CAPTURE", "Validado": "No"}}
        r = turno(self.brain, en_curso, "en los almendros hay seis cerdos con tos y fiebre",
                  con_sanidad(llm("PP_SANIDAD_INCIDENCIA", pedido("los almendros")), Sintomas="tos y fiebre", Afectados="6"))
        self.assertIn("Apuntado en Los Almendros: 6 con tos, fiebre (0,4 % del lote).", r["reply"])
        self.assertIn("gripe porcina", r["reply"])
        self.assertIn(sanidad.AVISO, r["reply"])
        self.assertFalse(r["delete_conversation"])
        self.assertEqual(r["agent_state"]["ModelParms"]["Pedido"][0]["Lineas"], lineas)
        self.assertEqual(len(sanidad.incidencias_abiertas("0001")), 1)

    def test_bajas_con_porcentaje_real_del_lote_y_alerta(self):
        r = turno(self.brain, None, "hoy se han muerto dos en can rovira",
                  con_sanidad(llm("PP_SANIDAD_BAJAS", pedido("can rovira")), Bajas="2"))
        self.assertIn("El lote 04 lleva 2 (0,3 % de 760). Dentro de lo normal.", r["reply"])
        r = turno(self.brain, None, "se han muerto treinta",
                  con_sanidad(llm("PP_SANIDAD_BAJAS", pedido("can rovira")), Bajas="30"))
        self.assertIn("por encima de lo normal", r["reply"])

    def test_consultar_y_cerrar(self):
        turno(self.brain, None, "x", con_sanidad(llm("PP_SANIDAD_INCIDENCIA", pedido("los almendros")),
                                                  Sintomas="diarrea", Afectados="3"))
        r = turno(self.brain, None, "¿hay algún problema sanitario?", llm("PP_INFO_SANIDAD"))
        self.assertIn("Hay incidencias abiertas en Los Almendros (1).", r["reply"])
        r = turno(self.brain, None, "¿cómo va la salud de los almendros?", llm("PP_INFO_SANIDAD", pedido("los almendros")))
        self.assertIn("Los Almendros: 1 incidencia abierta; la última, diarrea", r["reply"])
        r = turno(self.brain, None, "ya están curados", llm("PP_SANIDAD_CERRAR", pedido("los almendros")))
        self.assertIn("Cerrada la incidencia de Los Almendros.", r["reply"])
        self.assertEqual(sanidad.incidencias_abiertas(), [])

    def test_sin_granja_la_pide(self):
        r = turno(self.brain, None, "hay cerdos con tos", con_sanidad(llm("PP_SANIDAD_INCIDENCIA"), Sintomas="tos"))
        self.assertEqual(r["reply"], "¿De qué granja?")


class ConsumoTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"BRAIN_LOCAL_DB": os.path.join(self.dir.name, "b.sqlite3")})
        self.env.start()
        self.brain = db.api()

    def tearDown(self):
        self.env.stop()
        self.dir.cleanup()

    def test_calculo_con_datos_reales_de_los_almendros(self):
        d = consumo.calcular(self.brain, "0001", hoy=date(2026, 11, 28))
        self.assertEqual((d["vivos"], d["dias"], d["real_total"], d["etapa"]), (1420, 131, 14550.0, 2))
        self.assertAlmostEqual(d["kg_animal"], 10.25, places=2)
        self.assertEqual((d["pendiente_etapa"], d["dias_etapa"], d["pienso_siguiente"]), (2900.0, 26, "CC-31"))

    def test_las_bajas_apuntadas_reducen_los_animales(self):
        sanidad.registrar_bajas("0001", "03", 20)
        d = consumo.calcular(self.brain, "0001", hoy=date(2026, 11, 28))
        self.assertEqual((d["bajas"], d["vivos"]), (20, 1400))

    def test_respuesta_por_voz(self):
        r = turno(self.brain, None, "¿cuánto come cada cerdo en los almendros?", llm("PP_INFO_CONSUMO", pedido("los almendros")))
        self.assertIn("Los Almendros: 1420 animales", r["reply"])
        self.assertIn("Etapa 2: faltan 2900 kg", r["reply"])
        self.assertIn("después toca CC-31", r["reply"])
        r = turno(self.brain, None, "¿y en can rovira?", llm("PP_INFO_CONSUMO", pedido("can rovira")))
        self.assertIn("no tienen previsión por etapas", r["reply"])


if __name__ == "__main__":
    unittest.main()
