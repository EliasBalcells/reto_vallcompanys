"""Dashboard: registro de pedidos y API. python3 -m unittest tests.test_dashboard"""

import os
import tempfile
import unittest
from unittest import mock

from dashboard import store
from tests.test_flujo_pedido import FakeBrain, llm, pedido, turno

try:
    import flask  # noqa: F401
    HAY_FLASK = True
except ImportError:  # el CI instala requirements; en local puede faltar
    HAY_FLASK = False


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"DASHBOARD_DB": os.path.join(self.dir.name, "p.sqlite3")})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.dir.cleanup()

    def test_registra_y_lista_del_mas_nuevo_al_mas_viejo(self):
        store.record_pedido({"pedido": {"pedido_id": 1, "granja": "0001", "kilos_totales": 6000.0,
                                        "lineas": [{"pienso": "CC-31", "kilos": 6000, "silo": "1"}]}})
        store.record_pedido({"pedido": {"pedido_id": 2, "granja": "0003", "kilos_totales": 8000.0,
                                        "lineas": [{"pienso": "CM-20", "kilos": 8000, "silo": 1}]}})
        pedidos = store.list_pedidos()
        self.assertEqual([p["pedido_id"] for p in pedidos], [2, 1])
        self.assertEqual(pedidos[0]["lineas"], [{"pienso": "CM-20", "kilos": 8000.0, "silo": "1"}])

    def test_la_version_cambia_al_entrar_un_pedido(self):
        antes = store.version_pedidos()
        self.assertEqual(antes, store.version_pedidos())
        store.record_pedido({"pedido": {"pedido_id": 7, "granja": "0001", "kilos_totales": 5000.0,
                                        "lineas": [{"pienso": "CC-21", "kilos": 5000, "silo": "2"}]}})
        self.assertNotEqual(antes, store.version_pedidos())

    def test_sin_pedido_id_no_registra(self):
        self.assertFalse(store.record_pedido({"pedido": {}}))
        self.assertFalse(store.record_pedido(None))
        self.assertEqual(store.list_pedidos(), [])

    def test_si_brain_no_devuelve_lineas_usa_las_del_pedido(self):
        enviado = {"Granja": "0001", "FechaPedido": "20261130", "LoteGranja": "03", "Observaciones": "urgente",
                   "Lineas": [{"Pienso": "CC-31", "LineasPienso": [{"Kilos": 6000, "Silo": "1"}]}]}
        store.record_pedido({"pedido": {"pedido_id": 5}}, enviado)
        p = store.list_pedidos()[0]
        self.assertEqual((p["granja"], p["lote_granja"], p["observaciones"], p["kilos_totales"]),
                         ("0001", "03", "urgente", 6000.0))

    def test_el_agente_registra_al_crear(self):
        brain = FakeBrain()
        lineas = [{"Pienso": "CC-31", "LineasPienso": [{"Kilos": "6000", "Silo": "1"}]}]
        r1 = turno(brain, None, "x", llm("PP_CONFIRM", pedido("0009", lineas)))
        p = r1["agent_state"]["ModelParms"]["Pedido"][0]
        self.assertEqual(store.list_pedidos(), [])  # resumen: aún no se registra nada
        turno(brain, r1["agent_state"], "sí", llm("PP_CREATE", p))
        registrados = store.list_pedidos()
        self.assertEqual(len(registrados), 1)
        self.assertEqual(registrados[0]["pedido_id"], 123)

    def test_si_falla_el_registro_el_pedido_se_crea_igual(self):
        brain = FakeBrain()
        lineas = [{"Pienso": "CC-31", "LineasPienso": [{"Kilos": "6000", "Silo": "1"}]}]
        r1 = turno(brain, None, "x", llm("PP_CONFIRM", pedido("0009", lineas)))
        p = r1["agent_state"]["ModelParms"]["Pedido"][0]
        with mock.patch.object(store, "record_pedido", side_effect=OSError("disco lleno")):
            r2 = turno(brain, r1["agent_state"], "sí", llm("PP_CREATE", p))
        self.assertIn("Pedido 123", r2["reply"])
        self.assertEqual(len(brain.creados), 1)


@unittest.skipUnless(HAY_FLASK, "Flask no instalado")
class ApiTest(unittest.TestCase):
    def setUp(self):
        from flask import Flask
        from dashboard.web import crear_blueprint

        self.dir = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"DASHBOARD_DB": os.path.join(self.dir.name, "p.sqlite3")})
        self.env.start()
        app = Flask(__name__)
        app.register_blueprint(crear_blueprint(FakeBrain))
        self.client = app.test_client()

    def tearDown(self):
        self.env.stop()
        self.dir.cleanup()

    def test_pagina(self):
        r = self.client.get("/dashboard")
        self.assertEqual(r.status_code, 200)
        self.assertIn(b"Pedidos de pienso", r.data)

    def test_api_pedidos(self):
        store.record_pedido({"pedido": {"pedido_id": 7, "granja": "0009", "kilos_totales": 6000.0,
                                        "lineas": [{"pienso": "CC-31", "kilos": 6000, "silo": "1"}]}})
        self.assertEqual(self.client.get("/dashboard/api/pedidos").get_json()["pedidos"][0]["pedido_id"], 7)

    def test_api_granjas_solo_vigentes_con_etapa(self):
        granjas = {g["granja"]: g for g in self.client.get("/dashboard/api/granjas").get_json()["granjas"]}
        self.assertNotIn("0012", granjas)  # Can Roig no está vigente
        olivos = granjas["0009"]
        self.assertEqual(olivos["etapa_actual"], 3)
        self.assertEqual([s["silo"] for s in olivos["silos"]], ["1", "2"])
        self.assertEqual(olivos["lotes"][0]["lote"], "03")

    def test_panel_glass_se_sirve_compilado(self):
        r = self.client.get("/dashboard/glass/")
        self.assertEqual(r.status_code, 200)
        self.assertIn(b'<div id="root">', r.data)
        r.close()
        # Los assets cuelgan de la misma ruta (Vite compila con base /dashboard/glass/).
        self.assertEqual(self.client.get("/dashboard/glass/fondo-campo.jpg").status_code, 200)
        self.assertEqual(self.client.get("/dashboard/glass/no-existe.js").status_code, 404)

    def test_api_recordatorios_devuelve_los_pendientes(self):
        falso = mock.Mock()
        falso.json.return_value = {"reminders": [
            {"reminder_id": 78, "scheduled_at": "2026-11-28T19:18:00", "status": "pending", "text": "", "tone": "tono1", "extra": "x"},
            "basura",
        ]}
        with mock.patch("dashboard.datos.requests.get", return_value=falso) as get:
            r = self.client.get("/dashboard/api/recordatorios")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.get_json()["recordatorios"], [
            {"reminder_id": "78", "scheduled_at": "2026-11-28T19:18:00", "status": "pending", "text": "", "tone": "tono1"}])
        self.assertEqual(get.call_args.kwargs["params"]["include_closed"], 0)

    def test_api_recordatorios_si_brain_falla_no_tumba_el_panel(self):
        with mock.patch("dashboard.datos.requests.get", side_effect=OSError("sin red")):
            r = self.client.get("/dashboard/api/recordatorios")
        self.assertEqual(r.status_code, 502)
        self.assertEqual(r.get_json()["recordatorios"], [])


if __name__ == "__main__":
    unittest.main()
