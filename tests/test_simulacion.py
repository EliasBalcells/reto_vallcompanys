"""Tests de la simulación de pedidos (PP_INFO_SIMULAR) y de los filtros de granjas.

Ninguno llama a Brain ni crea pedidos.
Ejecutar: python3 -m unittest tests.test_simulacion
"""

import unittest

from PedidoPienso.PedidoPiensoAgent import PedidoPiensoAgent
from tests.test_flujo_pedido import FakeBrain, llm, pedido, turno


def linea(pienso, kilos, silo=""):
    return [{"Pienso": pienso, "LineasPienso": [{"Kilos": str(kilos), "Silo": silo}]}]


class SimulacionTest(unittest.TestCase):
    def setUp(self):
        self.brain = FakeBrain()

    def simular(self, granja, lineas, prev=None, texto="¿si pido esto, cabe?"):
        return turno(self.brain, prev, texto, llm("PP_INFO_SIMULAR", pedido(granja, lineas)))

    def test_estado_conocido(self):
        self.assertIn("PP_INFO_SIMULAR", PedidoPiensoAgent.VALID_STATES)
        self.assertIn("PP_INFO_SIMULAR", PedidoPiensoAgent.INFO_STATES)

    def test_cabe_con_silo(self):
        r = self.simular("los olivos", linea("crecimiento 31", 10000, "1"))
        self.assertTrue(r["reply"].startswith("Sí, cabe"), r["reply"])
        self.assertIn("No he creado nada", r["reply"])
        self.assertEqual(self.brain.creados, [])
        self.assertEqual(r["agent_state"]["ModelParms"]["Pedido"], [])
        self.assertFalse(r["delete_conversation"])

    def test_sin_silo_dice_en_cuales_cabe(self):
        # 12000 kg: caben en el silo 1 (15000) pero no en el 2 (10000).
        r = self.simular("los olivos", linea("crecimiento 31", 12000))
        self.assertTrue(r["reply"].startswith("Sí, cabe"), r["reply"])
        self.assertIn("silo 1", r["reply"])
        self.assertNotIn("silo 2", r["reply"])

    def test_kilos_en_toneladas(self):
        # Reutiliza kilos_hablados: «10 toneladas» son 10000 kg.
        r = self.simular("los olivos", linea("crecimiento 31", "10 toneladas", "1"))
        self.assertTrue(r["reply"].startswith("Sí, cabe"), r["reply"])
        self.assertIn("10000 kg", r["reply"])

    def test_pedido_grande_sin_silo_se_parte_y_no_lista_silos(self):
        # Más de 27000 kg se parte en entregas: no tiene sentido decir "cabe en
        # los silos 1 y 2", como si el pedido entero entrara en un silo.
        r = self.simular("los olivos", linea("crecimiento 31", 30000))
        self.assertTrue(r["reply"].startswith("Sí, se parte en"), r["reply"])
        self.assertIn("entregas", r["reply"])
        self.assertIn("30000 kg", r["reply"])
        self.assertNotIn("silo", r["reply"].lower().replace("no he creado", ""))
        self.assertEqual(self.brain.creados, [])

    def test_pedido_grande_con_silo_sigue_diciendo_que_se_parte(self):
        r = self.simular("los olivos", linea("crecimiento 31", 30000, "1"))
        self.assertTrue(r["reply"].startswith("Sí, se parte en"), r["reply"])

    def test_sin_silo_varios_silos_redaccion(self):
        # 8000 kg caben en los dos silos de Los Olivos.
        r = self.simular("los olivos", linea("crecimiento 31", 8000))
        self.assertIn("en los silos 1 y 2", r["reply"])
        self.assertNotIn("silo 1, 2", r["reply"])

    def test_sin_silo_y_no_cabe_en_ninguno(self):
        r = self.simular("los olivos", linea("crecimiento 31", 16000))
        self.assertIn("No se puede", r["reply"])
        self.assertIn("15000", r["reply"])
        self.assertEqual(self.brain.creados, [])

    def test_rechazo_de_negocio_da_el_motivo(self):
        r = self.simular("los olivos", linea("crecimiento 31", 3000, "1"))
        self.assertIn("No se puede", r["reply"])
        self.assertIn("5000", r["reply"])

    def test_granja_no_vigente(self):
        r = self.simular("can roig", linea("crecimiento 31", 8000, "1"))
        self.assertIn("No se puede", r["reply"])
        self.assertIn("no está vigente", r["reply"])

    def test_pienso_de_otra_etapa(self):
        # CC-32 es de la etapa 4 y la granja va por la 3 sin llegar al mínimo.
        r = self.simular("los olivos", linea("CC-32", 8000, "1"))
        self.assertIn("No se puede", r["reply"])

    def test_faltan_datos_pregunta(self):
        r = self.simular("", [])
        self.assertIn("granja", r["reply"].lower())
        r = self.simular("los olivos", [])
        self.assertIn("pienso", r["reply"].lower())
        r = self.simular("los olivos", [{"Pienso": "crecimiento 31", "LineasPienso": []}])
        self.assertIn("kilos", r["reply"].lower())

    def test_granja_desconocida_no_revienta(self):
        r = self.simular("la luna", linea("crecimiento 31", 8000, "1"))
        self.assertIn("No encuentro la granja", r["reply"])

    def test_no_toca_el_pedido_en_curso(self):
        lineas = linea("crecimiento 31", 6000, "1")
        r1 = turno(self.brain, None, "pedido", llm("PP_CONFIRM", pedido("los olivos", lineas)))
        estado = r1["agent_state"]
        self.assertEqual(estado["ModelParms"]["Estado"], "PP_CONFIRM")
        r2 = self.simular("mas pla", linea("CC-31", 8000, "1"), prev=estado)
        parms = r2["agent_state"]["ModelParms"]
        self.assertEqual(parms["Estado"], "PP_CONFIRM")
        self.assertEqual(parms["Pedido"][0]["Granja"], "0009")
        self.assertIn("¿Confirmo el pedido?", r2["reply"])
        self.assertEqual(self.brain.creados, [])

    def test_brain_caido_no_revienta(self):
        def boom(*a, **k):
            raise RuntimeError("502")
        self.brain["get_farms"] = boom
        r = self.simular("los olivos", linea("crecimiento 31", 8000, "1"))
        self.assertIn("No he podido", r["reply"])


class FiltrosGranjasTest(unittest.TestCase):
    def setUp(self):
        self.brain = FakeBrain()

    def listar(self, texto, granja=""):
        p = pedido(granja) if granja else None
        return turno(self.brain, None, texto, llm("PP_INFO_FARMS", p))

    def test_por_tipo_madres(self):
        r = self.listar("¿qué granjas de madres hay?", "madres")
        self.assertIn("Mas Pla", r["reply"])
        self.assertNotIn("Los Olivos", r["reply"])

    def test_por_tipo_engorde_solo_vigentes(self):
        r = self.listar("¿qué granjas de engorde hay?")
        self.assertIn("Los Olivos", r["reply"])
        self.assertNotIn("Can Roig", r["reply"])  # no vigente

    def test_por_localidad(self):
        r = self.listar("¿qué granjas hay en Lleida?")
        self.assertIn("Los Olivos", r["reply"])
        self.assertNotIn("Mas Pla", r["reply"])

    def test_singular_y_plural(self):
        r = self.listar("¿qué granjas hay en Lleida?")
        self.assertIn("Hay 1 granja vigente en Lleida", r["reply"])
        r = self.listar("¿qué granjas de engorde hay?")
        self.assertIn("Hay 1 granja vigente de engorde", r["reply"])

    def test_no_vigentes(self):
        r = self.listar("¿qué granjas no vigentes hay?")
        self.assertIn("Can Roig", r["reply"])
        self.assertNotIn("Los Olivos", r["reply"])

    def test_sin_resultados(self):
        r = self.listar("¿qué granjas de madres hay en Lleida?")
        self.assertIn("No hay", r["reply"])

    def test_granja_concreta_sigue_dando_su_ficha(self):
        r = self.listar("¿los olivos es de engorde?", "los olivos")
        self.assertIn("Los Olivos", r["reply"])
        self.assertIn("engorde", r["reply"].lower())
        self.assertNotIn("Mas Pla", r["reply"])

    def test_sin_filtro_lista_las_vigentes(self):
        r = self.listar("qué granjas hay")
        self.assertIn("Los Olivos", r["reply"])
        self.assertIn("Mas Pla", r["reply"])


if __name__ == "__main__":
    unittest.main()
