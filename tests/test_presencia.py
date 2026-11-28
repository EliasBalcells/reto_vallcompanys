"""Personas presentes (réplica simulada de Tempo): python3 -m unittest tests.test_presencia"""

import os
import tempfile
import unittest
from datetime import datetime
from unittest import mock

from brain_local import db
from PedidoPienso import presencia, tiempo
from PedidoPienso.PedidoPiensoAgent import pide_presentes
from tests.test_flujo_pedido import llm, pedido, turno


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {
            "BRAIN_LOCAL_DB": os.path.join(self.dir.name, "b"), "PROGRAMADOS_DB": os.path.join(self.dir.name, "p"),
            "DASHBOARD_DB": os.path.join(self.dir.name, "d"),
        })
        self.env.start()
        self.api = db.api()
        self.farms = self.api["get_farms"]()["farms"]

    def tearDown(self):
        self.env.stop()
        self.dir.cleanup()


class SimulacionTempoTest(Base):
    def test_de_madrugada_solo_el_turno_de_noche_de_madres(self):
        gente = presencia.presentes(self.farms, ahora=datetime(2026, 11, 28, 3, 0))
        self.assertTrue(gente)
        madres = {f["Granja"] for f in self.farms if f["TipoGranja"] == "MADRES"}
        self.assertTrue(all(p["granja"] in madres and "noche" in p["puesto"] for p in gente))

    def test_por_la_manana_hay_responsables_y_es_repetible(self):
        ahora = datetime(2026, 11, 28, 10, 0)
        una = presencia.presentes(self.farms, ahora=ahora)
        otra = presencia.presentes(self.farms, ahora=ahora)
        self.assertEqual(una, otra)
        self.assertGreaterEqual(sum("Responsable" in p["puesto"] for p in una), 8)

    def test_el_ultimo_marcaje_del_fichador_maestro_manda(self):
        ahora = datetime(2026, 11, 28, 10, 0)
        presente = presencia.presentes(self.farms, "0001", ahora)[0]
        presencia.fichar(presente["id"], "0001", "S", datetime(2026, 11, 28, 10, 5))
        despues = presencia.presentes(self.farms, "0001", datetime(2026, 11, 28, 10, 10))
        self.assertNotIn(presente["id"], [p["id"] for p in despues])
        presencia.fichar(presente["id"], "0001", "E", datetime(2026, 11, 28, 10, 20))
        otra_vez = presencia.presentes(self.farms, "0001", datetime(2026, 11, 28, 10, 30))
        self.assertIn(presente["id"], [p["id"] for p in otra_vez])

    def test_sin_datos_reales(self):
        nombres = {p["nombre"] for p in presencia.presentes(self.farms, ahora=datetime(2026, 11, 28, 10, 0))}
        self.assertTrue(nombres <= set(presencia._NOMBRES) | set(presencia._VETERINARIOS))


GENTE = [
    {"id": 100, "nombre": "Marta Ribes", "puesto": "Responsable de granja", "granja": "0001", "desde": f"{datetime.now():%Y-%m-%d} 07:38:00"},
    {"id": 101, "nombre": "Jordi Puig", "puesto": "Turno de mañana", "granja": "0001", "desde": f"{datetime.now():%Y-%m-%d} 08:09:00"},
    {"id": 900, "nombre": "Dra. Alba Llorens", "puesto": "Servicio veterinario", "granja": "0003", "desde": f"{datetime.now():%Y-%m-%d} 10:12:00"},
]


def _filtrar(farms, granja=None, ahora=None):
    return [p for p in GENTE if granja is None or p["granja"] == granja]


class AgenteTest(Base):
    def test_quien_esta_en_una_granja(self):
        with mock.patch.object(presencia, "presentes", _filtrar):
            r = turno(self.api, None, "¿quién está en los almendros?", llm("PP_INFO_PRESENTES", pedido("los almendros")))
        self.assertEqual(r["reply"], "En Los Almendros hay 2 personas: Marta Ribes (responsable, desde las 7:38) "
                                     "y Jordi Puig (turno de mañana, desde las 8:09).")
        self.assertFalse(r["delete_conversation"])

    def test_resumen_de_todas_con_veterinario(self):
        with mock.patch.object(presencia, "presentes", _filtrar):
            r = turno(self.api, None, "¿cuánta gente hay en las granjas?", llm("PP_INFO_PRESENTES"))
        self.assertIn("Ahora hay 3 personas en 2 granjas: Los Almendros 2, Can Rovira 1.", r["reply"])
        self.assertIn("Servicio veterinario: Dra. Alba Llorens en Can Rovira.", r["reply"])

    def test_nadie_y_red_de_seguridad(self):
        with mock.patch.object(presencia, "presentes", lambda farms, granja=None, ahora=None: []):
            r = turno(self.api, None, "¿quién hay en el robledal?", llm("PP_WAITING_REQUEST", pedido("el robledal")))
        self.assertEqual(r["reply"], "Ahora no hay nadie fichado en El Robledal.")
        for frase in ["¿Quién está en Can Rovira?", "¿cuánta gente hay?", "¿ha fichado alguien?", "personal presente"]:
            self.assertTrue(pide_presentes(frase), frase)
        for frase in ["hola", "quiero un pedido", "hazme un informe"]:
            self.assertFalse(pide_presentes(frase), frase)

    def test_el_informe_incluye_el_personal(self):
        with mock.patch.object(presencia, "presentes", _filtrar), \
             mock.patch.object(tiempo, "prevision", lambda loc, dias=3, fetch=None: []):
            r = turno(self.api, None, "hazme un informe", llm("PP_INFO_PARTE"))
        self.assertIn("Personal: 3 personas en 2 granjas.", r["reply"])


if __name__ == "__main__":
    unittest.main()
