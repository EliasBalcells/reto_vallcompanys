"""Pedidos programados: python3 -m unittest tests.test_programados"""

import copy
import os
import tempfile
import unittest
from datetime import timedelta
from unittest import mock

from PedidoPienso import programados
from PedidoPienso.PedidoPiensoAgent import fecha_entrega
from tests.test_flujo_pedido import FARMS, FakeBrain, llm, pedido, turno

LINEAS = [{"Pienso": "CC-31", "LineasPienso": [{"Kilos": "6000", "Silo": "1"}]}]


def manana_8():
    return (programados._ahora() + timedelta(days=1)).replace(hour=8, minute=0, second=0, microsecond=0)


def con_programado(respuesta, cuando):
    respuesta["ModelParms"]["Programado"] = cuando.strftime(programados.FORMATO)
    return respuesta


class InterpretarTest(unittest.TestCase):
    def test_valida(self):
        momento, error = programados.interpretar(manana_8().strftime(programados.FORMATO))
        self.assertIsNone(error)
        self.assertEqual(momento, manana_8())

    def test_errores(self):
        ahora = programados._ahora()
        casos = {
            (ahora - timedelta(hours=1)).strftime(programados.FORMATO): "ya ha pasado",
            (ahora + timedelta(days=30)).strftime(programados.FORMATO): "14 días",
            "mañana": "No entiendo",
        }
        for texto, esperado in casos.items():
            momento, error = programados.interpretar(texto)
            self.assertIsNone(momento)
            self.assertIn(esperado, error)


class ProgramadosTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"PROGRAMADOS_DB": os.path.join(self.dir.name, "p.sqlite3")})
        self.env.start()
        self.brain = FakeBrain()

    def tearDown(self):
        self.env.stop()
        self.dir.cleanup()

    def _confirmar_programado(self, cuando=None):
        cuando = cuando or manana_8()
        r1 = turno(self.brain, None, "6000 de CC-31 en el silo 1 para los olivos, hazlo mañana a las 8",
                   con_programado(llm("PP_CONFIRM", pedido("0009", LINEAS)), cuando))
        return r1, cuando

    def test_resumen_dice_cuando_se_creara(self):
        r1, cuando = self._confirmar_programado()
        self.assertEqual(r1["agent_state"]["ModelParms"]["Estado"], "PP_CONFIRM")
        self.assertIn(f"{cuando:%d/%m} a las 08:00. ¿Lo programo?", r1["reply"])
        self.assertTrue(r1["reply"].endswith("¿Lo programo?"))
        # La entrega automática cuenta desde la hora de creación, no desde ahora.
        fecha = r1["agent_state"]["ModelParms"]["Pedido"][0]["FechaPedido"]
        self.assertEqual(fecha, fecha_entrega(None, ahora=cuando))

    def test_confirmar_programa_sin_crear(self):
        r1, cuando = self._confirmar_programado()
        estado = r1["agent_state"]
        p = copy.deepcopy(estado["ModelParms"]["Pedido"][0])
        r2 = turno(self.brain, estado, "sí", con_programado(llm("PP_CREATE", p), cuando))
        self.assertEqual(self.brain.creados, [])
        self.assertIn("Programado (n.º 1)", r2["reply"])
        self.assertEqual(r2["agent_state"]["ModelParms"]["Pedido"], [])
        pendientes = programados.listar(estado="pendiente")
        self.assertEqual(len(pendientes), 1)
        self.assertEqual(pendientes[0]["granja"], "0009")
        self.assertEqual(pendientes[0]["kilos"], 6000)

    def test_cambiar_la_hora_pide_confirmar_otra_vez(self):
        r1, cuando = self._confirmar_programado()
        p = copy.deepcopy(r1["agent_state"]["ModelParms"]["Pedido"][0])
        otra = cuando + timedelta(hours=2)
        r2 = turno(self.brain, r1["agent_state"], "mejor a las 10", con_programado(llm("PP_CREATE", p), otra))
        self.assertEqual(r2["agent_state"]["ModelParms"]["Estado"], "PP_CONFIRM")
        self.assertIn("10:00", r2["reply"])
        self.assertEqual(programados.listar(), [])

    def test_hora_pasada_no_se_acepta(self):
        pasado = programados._ahora() - timedelta(hours=2)
        r = turno(self.brain, None, "x", con_programado(llm("PP_CONFIRM", pedido("0009", LINEAS)), pasado))
        self.assertEqual(r["agent_state"]["ModelParms"]["Estado"], "PP_CAPTURE")
        self.assertIn("ya ha pasado", r["reply"])

    def _programar(self):
        r1, cuando = self._confirmar_programado()
        p = copy.deepcopy(r1["agent_state"]["ModelParms"]["Pedido"][0])
        turno(self.brain, r1["agent_state"], "sí", con_programado(llm("PP_CREATE", p), cuando))
        return cuando

    def test_se_crea_a_su_hora_y_solo_una_vez(self):
        cuando = self._programar()
        self.assertEqual(programados.ejecutar_vencidos(self.brain, ahora=cuando - timedelta(minutes=5)), 0)
        self.assertEqual(self.brain.creados, [])
        programados.ejecutar_vencidos(self.brain, ahora=cuando)
        programados.ejecutar_vencidos(self.brain, ahora=cuando + timedelta(minutes=1))
        self.assertEqual(len(self.brain.creados), 1)
        self.assertEqual(self.brain.creados[0]["fecha_pedido"], fecha_entrega(None, ahora=cuando))
        fila = programados.recientes()[0]
        self.assertEqual((fila["estado"], fila["resultado"]), ("creado", "123"))

    def test_si_deja_de_ser_valido_no_se_crea(self):
        cuando = self._programar()
        no_vigente = [dict(f, Vigente=False) if f["Granja"] == "0009" else f for f in FARMS]
        with mock.patch("tests.test_flujo_pedido.FARMS", no_vigente):
            programados.ejecutar_vencidos(self.brain, ahora=cuando)
        self.assertEqual(self.brain.creados, [])
        fila = programados.recientes()[0]
        self.assertEqual(fila["estado"], "fallido")
        self.assertIn("no está vigente", fila["resultado"])

    def test_consultar_y_cancelar(self):
        self._programar()
        r = turno(self.brain, None, "qué tengo programado", llm("PP_INFO_PROGRAMADOS"))
        self.assertIn("Tienes 1 pedido programado: n.º 1, Los Olivos, 6000 kg", r["reply"])
        r = turno(self.brain, None, "cancela el programado de los olivos",
                  llm("PP_CANCEL_PROGRAMADO", pedido("los olivos")))
        self.assertIn("Cancelado el programado n.º 1", r["reply"])
        self.assertFalse(r["delete_conversation"])
        self.assertEqual(programados.listar(estado="pendiente"), [])
        self.assertEqual(programados.ejecutar_vencidos(self.brain, ahora=manana_8() + timedelta(hours=1)), 0)

    def test_cancelar_por_numero_con_varios(self):
        self._programar()
        self._programar()
        r = turno(self.brain, None, "cancela el programado", llm("PP_CANCEL_PROGRAMADO"))
        self.assertIn("¿Cuál cancelo?", r["reply"])
        resp = llm("PP_CANCEL_PROGRAMADO")
        resp["ModelParms"]["ProgramadoId"] = "2"
        r = turno(self.brain, None, "el número 2", resp)
        self.assertIn("Cancelado el programado n.º 2", r["reply"])
        self.assertEqual([f["id"] for f in programados.listar(estado="pendiente")], [1])


if __name__ == "__main__":
    unittest.main()
