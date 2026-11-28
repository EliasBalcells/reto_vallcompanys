"""Planificación por silo: python3 -m unittest tests.test_planificacion_silos"""

import os
import tempfile
import unittest
from datetime import datetime, timedelta
from unittest import mock

from brain_local import db
from PedidoPienso import planificacion_silos, programados


class PlanificacionTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {
            "BRAIN_LOCAL_DB": os.path.join(self.dir.name, "b"), "PROGRAMADOS_DB": os.path.join(self.dir.name, "p"),
        })
        self.env.start()
        self.api = db.api()
        self.ahora = datetime(2026, 11, 28, 12, 0)

    def tearDown(self):
        self.env.stop()
        self.dir.cleanup()

    def test_madres_un_pienso_por_silo_y_espacio_libre(self):
        plan = planificacion_silos.plan_granja(self.api, "0003", self.ahora)
        silos = {s["silo"]: s for s in plan["silos"]}
        self.assertEqual({k: v["pienso"] for k, v in silos.items()}, {"1": "CM-20", "2": "CM-30", "3": "CM-40"})
        for s in plan["silos"]:
            self.assertAlmostEqual(s["libre"], s["capacidad"] - s["kg"], places=0)
            # Sin entregas, el espacio libre solo crece con los días.
            self.assertGreaterEqual(s["libre_en"]["7"], s["libre_en"]["3"])
            self.assertEqual(len(s["proyeccion"]), planificacion_silos.DIAS_PROYECCION + 1)

    def test_engorde_usa_el_pienso_de_la_etapa_actual(self):
        plan = planificacion_silos.plan_granja(self.api, "0001", self.ahora)
        self.assertEqual({s["pienso"] for s in plan["silos"]}, {"CC-21"})

    def test_silo_que_se_vacia_pronto_tiene_sugerencia_y_alerta(self):
        plan = planificacion_silos.plan_granja(self.api, "0003", self.ahora)
        pronto = [s for s in plan["silos"] if s["dias_hasta_vacio"] is not None
                  and s["dias_hasta_vacio"] <= planificacion_silos.UMBRAL_DIAS]
        self.assertTrue(pronto, "con el stock simulado de Can Rovira algún silo se vacía pronto")
        for s in pronto:
            self.assertIn(s["estado"], ("critico", "revisar"))
            self.assertIsNotNone(s["sugerencia"])
            self.assertLessEqual(s["sugerencia"]["kilos"], s["capacidad"])

    def test_un_programado_sube_la_proyeccion_y_quita_la_alerta(self):
        antes = {s["silo"]: s for s in planificacion_silos.plan_granja(self.api, "0003", self.ahora)["silos"]}
        silo = min(antes.values(), key=lambda s: s["dias_hasta_vacio"])
        programados.programar(
            [{"Granja": "0003", "Lineas": [{"Pienso": silo["pienso"], "LineasPienso": [{"Kilos": "5000", "Silo": silo["silo"]}]}]}],
            self.ahora + timedelta(days=1), True)
        despues = {s["silo"]: s for s in planificacion_silos.plan_granja(self.api, "0003", self.ahora)["silos"]}[silo["silo"]]
        self.assertEqual(len(despues["entregas"]), 1)
        self.assertGreater(despues["proyeccion"][2]["kg"], antes[silo["silo"]]["proyeccion"][2]["kg"])
        self.assertEqual(despues["estado"], "ok")
        self.assertIsNone(despues["sugerencia"])

    def test_todas_las_granjas_vigentes(self):
        granjas = planificacion_silos.plan_todas(self.api, self.ahora)
        self.assertEqual(len(granjas), 9)
        self.assertTrue(all(g["nombre"] for g in granjas))


if __name__ == "__main__":
    unittest.main()


class FechaVacioTest(unittest.TestCase):
    def test_medio_dia_de_stock_se_vacia_hoy(self):
        from PedidoPienso import stock

        ahora = datetime(2026, 11, 28, 9, 0)
        estado = {"consumo_dia": 300.0, "silos": [{"silo": "1", "capacidad": 8000.0, "kg": 150.0, "pct": 1.9}],
                  "total": 150.0, "capacidad": 8000.0, "dias": 0.5}
        api = {"get_farm_program": lambda g: {"program": {"program_type": "MADRES", "rows": []}}}
        with mock.patch.object(stock, "estado", return_value=estado), \
             mock.patch.object(programados, "listar", return_value=[]):
            silo = planificacion_silos.plan_granja(api, "0003", ahora)["silos"][0]
        self.assertEqual(silo["fecha_vacio"], "2026-11-28")
        self.assertEqual(silo["estado"], "critico")
