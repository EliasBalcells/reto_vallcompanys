"""División de pedidos de más de 27000 kg (opcional 2).

Ejecutar: python3 -m unittest tests.test_dividir_pedido
"""

import unittest

from PedidoPienso.test_validate_pedido import (
    brain_engorde,
    brain_madres,
    fila_etapa,
    pedido,
    silo,
)
from tests.test_flujo_pedido import FakeBrain, llm, pedido as pedido_flujo, turno


def validar(brain, datos):
    from PedidoPienso.PedidoPiensoAgent import PedidoPiensoAgent

    return PedidoPiensoAgent({}, brain.api()).validatePedido(datos)


def kilos_de(parte):
    return sum(reparto["Kilos"] for linea in parte["Lineas"] for reparto in linea["LineasPienso"])


class DividirPedidoTest(unittest.TestCase):
    def test_parte_en_entregas_de_entre_5000_y_27000(self):
        resultado = validar(brain_madres(), pedido(kilos=40000))
        self.assertTrue(resultado["ok"])
        partes = resultado["pedido"]
        self.assertGreaterEqual(len(partes), 2)
        self.assertEqual(sum(kilos_de(parte) for parte in partes), 40000)
        for parte in partes:
            self.assertGreaterEqual(kilos_de(parte), 5000)
            self.assertLessEqual(kilos_de(parte), 27000)
            self.assertEqual(parte["Granja"], "0001")
            self.assertEqual(parte["LoteGranja"], "01")

    def test_27000_sigue_siendo_un_solo_pedido(self):
        resultado = validar(brain_madres(), pedido(kilos=27000))
        self.assertTrue(resultado["ok"])
        self.assertIsInstance(resultado["pedido"], dict)

    def test_no_parte_si_se_pasa_el_maximo_de_etapa(self):
        rows = [fila_etapa(1, "CC-11", real=0, prevista=10000, desvio_inf=25, desvio=40)]
        resultado = validar(
            brain_engorde(rows),
            pedido(granja="0002", lote="03", pienso="CC-11", kilos=30000),
        )
        self.assertEqual(resultado["codigo"], "etapa_maximo")
        self.assertIsNone(resultado["pedido"])

    def test_no_parte_si_el_silo_no_da_para_entregas_de_5000(self):
        brain = brain_madres()
        brain.silos["0001"] = [silo("0001", 1, 4000)]
        resultado = validar(brain, pedido(kilos=40000))
        self.assertEqual(resultado["codigo"], "silo_capacidad")
        self.assertIsNone(resultado["pedido"])

    def test_el_flujo_confirma_y_crea_cada_entrega(self):
        lineas = [{"Pienso": "CC-31", "LineasPienso": [{"Kilos": "30000", "Silo": "1"}]}]
        brain = FakeBrain()
        primero = turno(
            brain,
            None,
            "30000 de CC-31 en el silo 1 de los olivos",
            llm("PP_CONFIRM", pedido_flujo("0009", lineas)),
        )
        self.assertEqual(primero["agent_state"]["ModelParms"]["Estado"], "PP_CONFIRM")
        self.assertIn("Lo parto en 2 pedidos", primero["reply"])
        pedidos = primero["agent_state"]["ModelParms"]["Pedido"]
        self.assertEqual(len(pedidos), 2)
        self.assertEqual(brain.creados, [])

        respuesta = llm("PP_CREATE")
        respuesta["ModelParms"]["Pedido"] = pedidos
        segundo = turno(brain, primero["agent_state"], "sí", respuesta)
        self.assertEqual(len(brain.creados), 2)
        self.assertEqual(sum(linea["kilos"] for creado in brain.creados for linea in creado["lines"]), 30000)
        self.assertIn("Creados 2 pedidos", segundo["voice_reply"])


if __name__ == "__main__":
    unittest.main()
