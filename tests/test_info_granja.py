"""Tests de infoGranja. No llaman a Brain ni importan app.py.

Ejecutar: python -m unittest tests.test_info_granja
"""

import unittest

from PedidoPienso.PedidoPiensoAgent import PedidoPiensoAgent
from PedidoPienso.test_validate_pedido import (
    BrainFalso,
    brain_engorde,
    ficha_pienso,
    fila_etapa,
    fila_madres,
    granja,
    lote,
    pedido,
    silo,
)


def veces(brain, nombre):
    return sum(1 for llamada in brain.calls if llamada[0] == nombre)


def agente(brain):
    return PedidoPiensoAgent(payload={}, brain_api=brain.api())


class InfoGranjaTest(unittest.TestCase):
    def test_engorde_etapa_pienso_principal_y_pendiente(self):
        # El secundario va primero y no es Principal. La etapa actual es la 2
        # (la 3 tiene Real 0). El código del programa no respeta las mayúsculas.
        rows = [
            fila_etapa(2, "CC-22S", real=0, prevista=1000),
            fila_etapa(2, "cc-21", real=7100, prevista=10000),
            fila_etapa(1, "CC-11", real=4000, prevista=20000),
            fila_etapa(3, "CC-31", real=0, prevista=20000),
        ]
        brain = brain_engorde(rows)
        brain.piensos.append(ficha_pienso("CC-22S", 2, principal=False))
        info = agente(brain).infoGranja("0002")

        self.assertEqual(
            info,
            # margen = máximo de la etapa - Real: 10000 * 1.4 - 7100.
            {"tipo": "ENGORDE", "etapa": 2, "pienso": "CC-21", "pendiente": 2900.0, "margen": 6900.0},
        )

    def test_engorde_sin_consumo_empieza_en_la_etapa_1(self):
        rows = [
            fila_etapa(2, "CC-21", real=0, prevista=8000),
            fila_etapa(1, "CC-11", real=0, prevista=10000),
        ]
        info = agente(brain_engorde(rows)).infoGranja("0002")
        self.assertEqual(info["etapa"], 1)
        self.assertEqual(info["pienso"], "CC-11")
        self.assertEqual(info["pendiente"], 10000.0)

    def test_pendiente_de_la_misma_fila_que_limita_los_kilos(self):
        # El secundario lleva más Real, así que validatePedido toma su Prevista
        # y su Real como límite de la etapa. El nombre sigue siendo el principal.
        rows = [
            fila_etapa(2, "CC-22S", real=8000, prevista=9000),
            fila_etapa(2, "CC-21", real=1000, prevista=10000),
        ]
        brain = brain_engorde(rows)
        brain.piensos.append(ficha_pienso("CC-22S", 2, principal=False))
        info = agente(brain).infoGranja("0002")
        self.assertEqual(info["pienso"], "CC-21")
        self.assertEqual(info["etapa"], 2)
        self.assertEqual(info["pendiente"], 1000.0)

    def test_pendiente_no_es_negativo(self):
        rows = [fila_etapa(2, "CC-21", real=12000, prevista=10000)]
        info = agente(brain_engorde(rows)).infoGranja("0002")
        self.assertEqual(info["pendiente"], 0.0)

    def test_madres_silos_y_pienso_de_cada_uno(self):
        # Can Rovira: el programa reparte el pienso por silo. get_farm_silos
        # no dice qué pienso va en cada uno.
        brain = BrainFalso()
        brain.alta(
            granja("0003", "MADRES", nombre="Can Rovira"),
            [lote("0003", "01")],
            [silo("0003", numero, 20000) for numero in (1, 2, 3)],
            {
                "program_type": "MADRES",
                "farm": "0003",
                "rows": [
                    fila_madres("0003", "CM-40", 3),
                    fila_madres("0003", "CM-20", 1),
                    fila_madres("0003", "cm-30", 2),
                    fila_madres("0003", "CM-20", 1),
                    {"Granja": "0003", "Pienso": "", "Silo": 4},
                    {"Granja": "0003", "Pienso": "CM-99"},
                    "basura",
                ],
            },
        )
        info = agente(brain).infoGranja("0003")
        self.assertEqual(
            info,
            {
                "tipo": "MADRES",
                "silos": [(1, "CM-20"), (2, "cm-30"), (3, "CM-40")],
            },
        )
        self.assertEqual(veces(brain, "get_piensos"), 0)
        self.assertEqual(veces(brain, "get_farm_silos"), 0)

    def test_varios_lotes_el_programa_es_de_la_granja(self):
        # 0002 El Robledal tiene dos lotes activos. El programa documentado no
        # trae lote, y validatePedido calcula la etapa con todas las filas.
        # infoGranja usa esa misma etapa: no cambia según el lote del pedido.
        rows = [
            fila_etapa(1, "CC-11", real=20000, prevista=20000),
            fila_etapa(2, "cc-21", real=7100, prevista=10000),
            fila_etapa(3, "CC-31", real=0, prevista=15000),
        ]
        brain = brain_engorde(rows)
        brain.farms["0002"]["Nombre"] = "El Robledal"
        brain.lots["0002"] = [lote("0002", "01"), lote("0002", "02")]
        agent = agente(brain)
        agent.chatGPTResponse["ModelParms"]["Pedido"] = [
            {"Granja": "0002", "LoteGranja": "01", "Lineas": []}
        ]

        info = agent.infoGranja("0002")
        resultado = agent.validatePedido(
            pedido(granja="0002", lote="01", pienso="CC-21", kilos=5000)
        )
        self.assertTrue(resultado["ok"])
        self.assertEqual(info["etapa"], resultado["contexto"]["etapa_actual"])
        self.assertEqual(info["pienso"], "CC-21")
        self.assertEqual(info["pendiente"], 2900.0)

        agent.chatGPTResponse["ModelParms"]["Pedido"] = [
            {"Granja": "0002", "LoteGranja": "02", "Lineas": []}
        ]
        self.assertEqual(agent.infoGranja("0002"), info)
        self.assertEqual(veces(brain, "get_farm_program"), 1)
        self.assertEqual(veces(brain, "get_piensos"), 1)

    def test_sin_programa(self):
        def consultar(program_rows, program_type="ENGORDE", codigo="0002"):
            brain = brain_engorde([fila_etapa(1, "CC-11", real=0)])
            brain.programs["0002"]["program_type"] = program_type
            brain.programs["0002"]["rows"] = program_rows
            return agente(brain).infoGranja(codigo)

        self.assertIsNone(consultar([]))
        self.assertIsNone(consultar([fila_etapa(1, "CC-11", real=10, codigo="9999")]))
        self.assertIsNone(consultar([fila_madres("0002", "CC-M1", 1)]))
        self.assertIsNone(consultar([fila_etapa(1, "CC-11", real=10)], program_type=""))

        brain = brain_engorde([fila_etapa(1, "CC-11", real=0)])
        del brain.programs["0002"]
        agent = agente(brain)
        self.assertIsNone(agent.infoGranja("0002"))

        madres = BrainFalso()
        madres.alta(
            granja("0003", "MADRES", nombre="Can Rovira"),
            [],
            [],
            {"program_type": "MADRES", "farm": "0003", "rows": []},
        )
        self.assertIsNone(agente(madres).infoGranja("0003"))
        self.assertIsNone(agent.infoGranja("   "))
        self.assertIsNone(agent.infoGranja(None))

    def test_brain_con_error_devuelve_none(self):
        rows = [fila_etapa(2, "CC-21", real=1000, prevista=5000)]
        brain = brain_engorde(rows)
        agent = agente(brain)

        brain.fallos.add("get_farm_program")
        self.assertIsNone(agent.infoGranja("0002"))
        brain.fallos.clear()

        brain.fallos.add("get_piensos")
        self.assertIsNone(agent.infoGranja("0002"))
        brain.fallos.clear()
        # El fallo no se cachea: la siguiente lectura vuelve a Brain y vale.
        info = agent.infoGranja("0002")
        self.assertEqual(info["pienso"], "CC-21")
        self.assertGreaterEqual(veces(brain, "get_piensos"), 2)

        brain.programs["0002"]["rows"] = "no-es-una-lista"
        self.assertIsNone(agente(brain).infoGranja("0002"))

        vacio = PedidoPiensoAgent(payload={}, brain_api={})
        self.assertIsNone(vacio.infoGranja("0002"))

        def rompe(_granja):
            raise RuntimeError("fallo interno")

        agent._datos_info_granja = rompe
        self.assertIsNone(agent.infoGranja("0002"))

    def test_catalogo_sin_principal(self):
        # CC-21 es principal de la etapa 2 en el catálogo, pero esta granja no
        # lo tiene en el programa. El único pienso de la etapa es secundario.
        rows = [fila_etapa(2, "CC-22S", real=2000, prevista=9000)]
        brain = brain_engorde(rows)
        brain.piensos.append(ficha_pienso("CC-22S", 2, principal=False))
        info = agente(brain).infoGranja("0002")
        self.assertEqual(info["tipo"], "ENGORDE")
        self.assertEqual(info["etapa"], 2)
        self.assertIsNone(info["pienso"])
        self.assertEqual(info["pendiente"], 7000.0)
        self.assertNotEqual(info["pienso"], "CC-22S")
        self.assertNotEqual(info["pienso"], "CC-21")

    def test_reutiliza_la_cache_del_turno(self):
        rows = [
            fila_etapa(1, "CC-11", real=0, prevista=100000),
            fila_etapa(2, "CC-21", real=0, prevista=100000),
        ]
        brain = brain_engorde(rows)
        agent = agente(brain)
        primera = agent.infoGranja("0002")
        segunda = agent.infoGranja("0002")
        self.assertEqual(primera, segunda)
        self.assertEqual(primera["pienso"], "CC-11")

        resultado = agent.validatePedido(
            pedido(granja="0002", lote="03", pienso="CC-11", kilos=6000)
        )
        self.assertTrue(resultado["ok"])
        self.assertEqual(veces(brain, "get_farm_program"), 1)
        self.assertEqual(veces(brain, "get_piensos"), 1)

        brain2 = brain_engorde(rows)
        agent2 = agente(brain2)
        self.assertTrue(
            agent2.validatePedido(
                pedido(granja="0002", lote="03", pienso="CC-11", kilos=6000)
            )["ok"]
        )
        self.assertEqual(agent2.infoGranja("0002")["etapa"], 1)
        self.assertEqual(veces(brain2, "get_farm_program"), 1)
        self.assertEqual(veces(brain2, "get_piensos"), 1)


if __name__ == "__main__":
    unittest.main()
