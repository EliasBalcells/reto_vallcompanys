"""Copia local de Brain: python3 -m unittest tests.test_brain_local"""

import json
import os
import tempfile
import unittest
from unittest import mock

from brain_local import db
from PedidoPienso.PedidoPiensoAgent import PedidoPiensoAgent


def _dump(nombre):
    with open(os.path.join(db.DUMP, nombre), encoding="utf-8") as f:
        return json.load(f)


class BrainLocalTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.TemporaryDirectory()
        cls.env = mock.patch.dict(os.environ, {"BRAIN_LOCAL_DB": os.path.join(cls.dir.name, "b.sqlite3")})
        cls.env.start()
        db.construir()

    @classmethod
    def tearDownClass(cls):
        cls.env.stop()
        cls.dir.cleanup()

    def test_misma_forma_que_el_volcado(self):
        self.assertEqual(db.get_farms(vigente_only=False)["farms"], _dump("farms_todas.json")["farms"])
        self.assertEqual(db.get_farms()["farms"], _dump("farms_vigentes.json")["farms"])
        self.assertEqual(db.get_piensos()["piensos"], _dump("piensos.json")["piensos"])
        for f in _dump("farms_todas.json")["farms"]:
            g, t = f["Granja"], f["TipoGranja"]
            self.assertEqual(db.get_farm(g)["farm"], _dump(f"farm_{g}_{t}.json")["farm"])
            self.assertEqual(db.get_farm_lots(g)["lots"], _dump(f"farm_{g}_{t}_lotes.json")["lots"])
            self.assertEqual(db.get_farm_silos(g)["silos"], _dump(f"farm_{g}_{t}_silos.json")["silos"])
            self.assertEqual(db.get_farm_program(g)["program"], _dump(f"farm_{g}_{t}_programa.json")["program"])

    def test_granja_inexistente_lanza_error_como_brain(self):
        with self.assertRaises(LookupError):
            db.get_farm("9999")

    def test_la_validacion_del_agente_funciona_con_la_copia(self):
        agente = PedidoPiensoAgent({"user_text": ""}, db.api())
        valido = {"Granja": "0001", "FechaPedido": "20261130", "LoteGranja": "", "Observaciones": "",
                  "Lineas": [{"Pienso": "CC-31", "LineasPienso": [{"Kilos": "8000", "Silo": "1"}]}]}
        resultado = agente.validatePedido(valido)
        self.assertTrue(resultado["ok"], resultado.get("motivo"))
        self.assertEqual(resultado["pedido"]["LoteGranja"], "03")
        no_vigente = dict(valido, Granja="0010")
        self.assertEqual(agente.validatePedido(no_vigente)["codigo"], "granja_no_vigente")


if __name__ == "__main__":
    unittest.main()
