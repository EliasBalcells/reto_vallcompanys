"""Kilos dichos por voz: python3 -m unittest tests.test_kilos"""

import unittest

from PedidoPienso.PedidoPiensoAgent import kilos_hablados
from tests.test_flujo_pedido import FakeBrain, llm, pedido, turno


class KilosHabladosTest(unittest.TestCase):
    def test_conversiones(self):
        casos = {
            "6000": 6000, "6.000": 6000, "12.500": 12500, "seis mil": 6000, "doce mil": 12000,
            "5 toneladas": 5000, "cinco toneladas": 5000, "veinte toneladas": 20000,
            "5,5 t": 5500, "5.5 toneladas": 5500, "8 tn": 8000,
            "dos toneladas y media": 2500, "media tonelada": 500,
            "una tonelada y media": 1500, "tonelada y media": 1500,
            "3000 kg": 3000, "6000 kilos": 6000, 7000: 7000, "6000.5": 6000.5,
        }
        for texto, esperado in casos.items():
            self.assertEqual(kilos_hablados(texto), esperado, texto)

    def test_no_entendidos(self):
        for texto in ["", None, "mucho", "un montón"]:
            self.assertIsNone(kilos_hablados(texto), texto)

    def test_el_flujo_acepta_toneladas_sin_convertir(self):
        lineas = [{"Pienso": "CC-31", "LineasPienso": [{"Kilos": "cinco toneladas", "Silo": "1"}]}]
        r = turno(FakeBrain(), None, "x", llm("PP_CONFIRM", pedido("0009", lineas)))
        self.assertEqual(r["agent_state"]["ModelParms"]["Estado"], "PP_CONFIRM")
        self.assertIn("CC-31: 5000 kg silo 1", r["reply"])


if __name__ == "__main__":
    unittest.main()
