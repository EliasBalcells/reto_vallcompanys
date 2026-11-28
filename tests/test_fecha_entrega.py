"""Fecha de entrega (opcional 6). ahora es fijo: no depende del reloj del sistema.

Ejecutar: python3 -m unittest tests.test_fecha_entrega
"""

import unittest
from datetime import datetime

try:
    from zoneinfo import ZoneInfo
except ImportError:  # Python 3.8 has no zoneinfo
    raise unittest.SkipTest("zoneinfo requiere Python 3.9 o superior")

from PedidoPienso.PedidoPiensoAgent import PedidoPiensoAgent, fecha_entrega
from PedidoPienso.test_validate_pedido import brain_madres, pedido
from tests.test_flujo_pedido import FakeBrain, llm, pedido as pedido_flujo, turno

MADRID = ZoneInfo("Europe/Madrid")
UTC = ZoneInfo("UTC")


def cuando(anio, mes, dia, hora, minuto=0, tz=MADRID):
    return datetime(anio, mes, dia, hora, minuto, tzinfo=tz)


class FechaEntregaTest(unittest.TestCase):
    def assert_fecha(self, texto, momento, esperado):
        self.assertEqual(fecha_entrega(texto, momento), esperado)

    def test_corte_y_fin_de_semana(self):
        # Lunes 30/11/2026.
        self.assert_fecha("", cuando(2026, 11, 30, 12, 59), "20261201")
        self.assert_fecha(None, cuando(2026, 11, 30, 13, 0), "20261202")
        # Jueves: antes del corte, viernes; a partir del corte, sábado -> lunes.
        self.assert_fecha("", cuando(2026, 11, 26, 10), "20261127")
        self.assert_fecha("", cuando(2026, 11, 26, 13), "20261130")
        # Viernes: lunes antes del corte, martes a partir del corte.
        self.assert_fecha("", cuando(2026, 11, 27, 12, 59), "20261130")
        self.assert_fecha("", cuando(2026, 11, 27, 13), "20261201")
        # Sábado y domingo.
        self.assert_fecha("", cuando(2026, 11, 28, 9), "20261130")
        self.assert_fecha("", cuando(2026, 11, 28, 18), "20261130")
        self.assert_fecha("", cuando(2026, 11, 29, 10), "20261130")
        self.assert_fecha("", cuando(2026, 11, 29, 13), "20261201")

    def test_hora_de_espana_aunque_ahora_venga_en_utc(self):
        # 12:00 UTC del viernes es las 13:00 en Madrid (CET): entrega el martes.
        self.assert_fecha("", cuando(2026, 11, 27, 12, tz=UTC), "20261201")
        # 11:30 UTC son las 12:30 en Madrid: aún antes del corte, el lunes.
        self.assert_fecha("", cuando(2026, 11, 27, 11, 30, tz=UTC), "20261130")

    def test_datetime_ingenuo_se_lee_como_madrid(self):
        self.assert_fecha("", datetime(2026, 11, 27, 13, 0), "20261201")

    def test_fecha_concreta_laborable_se_respeta(self):
        momento = cuando(2026, 11, 28, 18)
        self.assert_fecha("20260819", momento, "20260819")
        self.assert_fecha("2026-11-25", momento, "20261125")
        self.assert_fecha("25/11/2026", momento, "20261125")
        self.assert_fecha("25-11-2026", momento, "20261125")
        self.assert_fecha("25 de noviembre de 2026", momento, "20261125")

    def test_fin_de_semana_indicado_por_el_usuario(self):
        # 22/08/2026 es sábado.
        self.assert_fecha("22/08/2026", cuando(2026, 11, 2, 10), "20260824")
        self.assert_fecha("20260822", cuando(2026, 11, 2, 13), "20260825")
        self.assert_fecha("domingo 29/11/2026", cuando(2026, 11, 2, 9), "20261130")
        self.assert_fecha("29/11/2026", cuando(2026, 11, 2, 15), "20261201")

    def test_dia_del_mes(self):
        # El 25 de noviembre de 2026 es miércoles y aún no ha pasado el día 10.
        self.assert_fecha("día 25", cuando(2026, 11, 10, 9), "20261125")
        self.assert_fecha("el dia veinticinco", cuando(2026, 11, 10, 9), "20261125")
        # El 26 ya pasó el 25: el siguiente es el 25 de diciembre, viernes.
        self.assert_fecha("dia 25", cuando(2026, 11, 26, 11), "20261225")
        # El 25 de noviembre de 2027 es jueves.
        self.assert_fecha("25 de noviembre", cuando(2026, 11, 26, 11), "20271125")
        # Hoy es el 25: no ha pasado.
        self.assert_fecha("día 25", cuando(2026, 11, 25, 20), "20261125")
        # Noviembre no tiene día 31. El 31 de diciembre de 2026 es jueves.
        self.assert_fecha("día 31", cuando(2026, 11, 28, 10), "20261231")
        # 31 de mayo de 2026 es domingo. Antes del corte, lunes 1 de junio.
        self.assert_fecha("día 31", cuando(2026, 4, 15, 10), "20260601")
        self.assert_fecha("día 31", cuando(2026, 4, 15, 13), "20260602")
        # El 28 es sábado. Antes del corte, lunes; a partir del corte, martes.
        self.assert_fecha("día 28", cuando(2026, 11, 28, 10), "20261130")
        self.assert_fecha("día 28", cuando(2026, 11, 28, 13), "20261201")

    def test_relativas(self):
        viernes = cuando(2026, 11, 27, 10)
        self.assert_fecha("hoy", viernes, "20261127")
        # Mañana es sábado -> lunes, porque el pedido es antes de las 13:00.
        self.assert_fecha("mañana", viernes, "20261130")
        self.assert_fecha("para mañana", cuando(2026, 11, 27, 13), "20261201")
        # Pasado mañana del jueves es sábado.
        self.assert_fecha("pasado mañana", cuando(2026, 11, 26, 9), "20261130")
        self.assert_fecha("pasado mañana", cuando(2026, 11, 26, 13), "20261201")
        self.assert_fecha("hoy", cuando(2026, 11, 28, 8), "20261130")

    def test_la_saca_de_una_frase_y_el_texto_sin_fecha_no_inventa(self):
        momento = cuando(2026, 11, 10, 9)
        self.assert_fecha("quiero el pedido para el día 25", momento, "20261125")
        self.assertIsNone(fecha_entrega("6000 kilos de CC-21 en el silo 1", momento))
        self.assertIsNone(fecha_entrega("día 32", momento))
        self.assertIsNone(fecha_entrega("20260231", momento))
        self.assertIsNone(fecha_entrega("no es una fecha", momento))

    def test_validate_pedido_exige_laborable_si_hay_fecha(self):
        agent = PedidoPiensoAgent({}, brain_madres().api())
        sabado = agent.validatePedido(pedido(fecha="20260822"))
        self.assertFalse(sabado["ok"])
        self.assertEqual(sabado["codigo"], "fecha_invalida")
        self.assertEqual(sabado["campo"], "FechaPedido")
        imposible = agent.validatePedido(pedido(fecha="20260231"))
        self.assertEqual(imposible["codigo"], "fecha_invalida")
        vacia = agent.validatePedido(pedido(fecha=""))
        self.assertTrue(vacia["ok"])
        self.assertEqual(vacia["pedido"]["FechaPedido"], "")
        buena = agent.validatePedido(pedido(fecha="20260819"))
        self.assertTrue(buena["ok"])
        self.assertEqual(buena["pedido"]["FechaPedido"], "20260819")

    def test_el_flujo_rellena_la_fecha_con_fecha_entrega(self):
        lineas = [{"Pienso": "CC-31", "LineasPienso": [{"Kilos": "6000", "Silo": "1"}]}]
        r = turno(
            FakeBrain(),
            None,
            "granja los olivos, 6000 de CC-31 al silo 1 para el día 25",
            llm("PP_CONFIRM", pedido_flujo("los olivos", lineas), "vale"),
        )
        fecha = r["agent_state"]["ModelParms"]["Pedido"][0]["FechaPedido"]
        self.assertEqual(fecha, fecha_entrega("granja los olivos, 6000 de CC-31 al silo 1 para el día 25"))
        self.assertEqual(r["agent_state"]["ModelParms"]["Estado"], "PP_CONFIRM")

        r2 = turno(
            FakeBrain(),
            None,
            "granja los olivos, 6000 de CC-31 al silo 1",
            llm("PP_CONFIRM", pedido_flujo("los olivos", lineas, fecha="20260822"), "vale"),
        )
        self.assertEqual(
            r2["agent_state"]["ModelParms"]["Pedido"][0]["FechaPedido"],
            fecha_entrega("20260822"),
        )


if __name__ == "__main__":
    unittest.main()
