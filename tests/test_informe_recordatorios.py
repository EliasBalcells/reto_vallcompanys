"""«Hazme un informe» aunque Brain lo mande a Recordatorios: python3 -m unittest tests.test_informe_recordatorios"""

import os
import tempfile
import unittest
from unittest import mock

try:
    import flask  # noqa: F401
    HAY_FLASK = True
except ImportError:
    HAY_FLASK = False


@unittest.skipUnless(HAY_FLASK, "Flask no instalado")
class InformeDesdeRecordatoriosTest(unittest.TestCase):
    def setUp(self):
        import app
        from brain_local import db
        from PedidoPienso import tiempo

        self.app = app
        self.dir = tempfile.TemporaryDirectory()
        self.patches = [
            mock.patch.dict(os.environ, {"BRAIN_LOCAL_DB": os.path.join(self.dir.name, "b"),
                                         "PROGRAMADOS_DB": os.path.join(self.dir.name, "p"),
                                         "DASHBOARD_DB": os.path.join(self.dir.name, "d")}),
            mock.patch.object(app, "build_pedido_pienso_brain_api", db.api),
            mock.patch.object(tiempo, "prevision", lambda loc, dias=3, fetch=None: []),
            mock.patch.object(app, "handle_recordatorios", lambda payload: {"reply": "agente de recordatorios"}),
        ]
        for p in self.patches:
            p.start()

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()
        self.dir.cleanup()

    def pedir(self, texto, previo=None):
        return self.app.handle_agent_request(
            {"user_text": texto, "selected_agent": "Recordatorios", "previous_state": previo})

    def test_informe_aunque_lo_reciba_recordatorios(self):
        r = self.pedir("hazme un informe de las granjas")
        self.assertTrue(r["reply"].startswith("Informe de las granjas."))
        self.assertTrue(r["delete_conversation"])

    def test_no_interrumpe_un_recordatorio_a_medias(self):
        previo = {"ModelName": "Recordatorios", "ModelParms": {"Estado": "REM_CAPTURE"}}
        self.assertEqual(self.pedir("hazme un informe", previo)["reply"], "agente de recordatorios")

    def test_lo_demas_sigue_yendo_a_recordatorios(self):
        self.assertEqual(self.pedir("avísame mañana a las 9")["reply"], "agente de recordatorios")


if __name__ == "__main__":
    unittest.main()
