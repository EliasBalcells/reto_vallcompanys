"""Pistas al rechazar: mismo criterio que validatePedido, sin sustituir el pedido.

Ejecutar: python3 -m unittest tests.test_sugerencias
"""

import unittest

from PedidoPienso.PedidoPiensoAgent import PedidoPiensoAgent
from PedidoPienso.test_validate_pedido import (
    brain_engorde,
    brain_madres,
    ficha_pienso,
    fila_etapa,
    pedido,
    silo,
)


def agente(brain):
    return PedidoPiensoAgent({}, brain.api())


class SugerenciasTest(unittest.TestCase):
    def test_hasta_es_el_minimo_entre_el_margen_y_27000(self):
        # Máximo 35000, Real 5000: el margen es 30000, pero un pedido no pasa de 27000.
        rows = [fila_etapa(3, "cc-31", real=5000, prevista=25000, desvio_inf=25, desvio=40)]
        opciones = agente(brain_engorde(rows)).piensosPermitidos("0002")
        self.assertEqual(opciones["piensos"], [("CC-31", 27000.0)])

    def test_no_ofrece_un_pedido_menor_de_5000(self):
        # Máximo 14000, Real 10000: quedan 4000, por debajo del mínimo de pedido.
        rows = [fila_etapa(1, "CC-11", real=10000, prevista=10000, desvio_inf=25, desvio=40)]
        self.assertEqual(agente(brain_engorde(rows)).piensosPermitidos("0002")["piensos"], [])

    def test_secundario_actual_y_no_el_de_la_siguiente(self):
        rows = [
            fila_etapa(1, "CC-11", real=1000, prevista=100000),
            fila_etapa(1, "CC-SEC", real=1000, prevista=8000),
            fila_etapa(2, "CC-22S", real=0, prevista=9000),
        ]
        brain = brain_engorde(rows)
        brain.piensos.append(ficha_pienso("CC-22S", 2, principal=False))
        codigos = [codigo for codigo, _ in agente(brain).piensosPermitidos("0002")["piensos"]]
        self.assertEqual(codigos, ["CC-11", "CC-SEC"])

    def test_no_sugiere_si_la_etapa_del_catalogo_no_coincide_ni_si_es_medicado_final(self):
        rows = [
            fila_etapa(1, "CC-21", real=0, prevista=100000),
            fila_etapa(1, "CC-11M", real=0, prevista=100000),
        ]
        # CC-21 es principal de la etapa 2 en el catálogo: no se ofrece en la 1.
        # CC-11M es medicado y esta es la última etapa.
        # Solo queda CC-SEC, el secundario de la etapa 1 (los secundarios salen del catálogo).
        opciones = agente(brain_engorde(rows)).piensosPermitidos("0002")["piensos"]
        self.assertEqual([codigo for codigo, _ in opciones], ["CC-SEC"])

    def test_la_pista_sigue_si_infogranja_no_puede(self):
        brain = brain_engorde([fila_etapa(1, "CC-11", real=0, prevista=100000)])
        brain.programs["0002"]["program_type"] = ""
        quien = agente(brain)
        self.assertIsNone(quien.infoGranja("0002"))
        self.assertEqual(quien.piensosPermitidos("0002")["piensos"][0][0], "CC-11")

    def test_madres_omite_silos_sin_pienso_y_tiene_voz(self):
        brain = brain_madres()
        brain.programs["0001"]["rows"].append({"Granja": "0001", "Pienso": "", "Silo": 9})
        quien = agente(brain)
        opciones = quien.piensosPermitidos("0001")
        self.assertEqual(opciones["silos"], [(1, "CC-M1"), (2, "CC-M2")])
        resultado = quien.validatePedido(pedido(pienso="CC-11", kilos=6000))
        motivo, voz = quien._motivo_con_sugerencia(resultado, pedido(pienso="CC-11", kilos=6000))
        self.assertIn("silo 1 CC-M1", motivo)
        self.assertNotIn("silo 9", motivo)
        self.assertIn("silo 1 CC-M1", voz)

    def test_etapa_minimo_y_maximo_tambien_orientan(self):
        rows = [
            fila_etapa(1, "CC-11", real=0, prevista=25000, desvio_inf=25, desvio=40),
            fila_etapa(2, "CC-21", real=0, prevista=25000, desvio_inf=25, desvio=40),
        ]
        brain = brain_engorde(rows)
        quien = agente(brain)
        minimo = quien.validatePedido(pedido(granja="0002", lote="03", pienso="CC-21", kilos=6000))
        self.assertEqual(minimo["codigo"], "etapa_minimo")
        motivo, voz = quien._motivo_con_sugerencia(minimo, pedido(granja="0002", lote="03", pienso="CC-21", kilos=6000))
        # CC-SEC es secundario de la etapa 1 en el catálogo: se ofrece con su pendiente.
        self.assertIn("Puedes pedir CC-11 (hasta 27000 kg) o CC-SEC (hasta 25000 kg).", motivo)
        self.assertIn("Puedes pedir CC-11.", voz)  # la voz solo nombra la primera opción

    def test_la_coletilla_tambien_sale_de_la_voz(self):
        brain = brain_engorde([fila_etapa(1, "CC-11", real=0, prevista=100000)])
        quien = agente(brain)
        motivo, voz = quien._motivo_con_sugerencia(
            {
                "codigo": "pienso_etapa",
                "motivo": "Este pienso no está disponible en la granja-etapa actual. Indica otro pienso.",
                "voz": "No toca. Indica otro pienso.",
            },
            pedido(granja="0002", lote="03", pienso="CC-21", kilos=6000),
        )
        self.assertNotIn("Indica otro pienso", motivo)
        self.assertNotIn("Indica otro pienso", voz)
        self.assertTrue(voz.endswith("Puedes pedir CC-11."))

    def test_el_exceso_de_silo_solo_cabe_si_entra(self):
        brain = brain_engorde([fila_etapa(1, "CC-11", real=0, prevista=100000)])
        brain.silos["0002"] = [silo("0002", 1, 8000), silo("0002", 2, 5000)]
        quien = agente(brain)
        datos = pedido(granja="0002", lote="03", pienso="CC-11", kilos=20000, silo="1")
        texto, _voz = quien._sugerencia_silos("0002", datos)
        self.assertIn("no entran", texto)
        self.assertIn("5000 kg libres", texto)
        self.assertNotIn("puede ir", texto)

        brain.silos["0002"] = [silo("0002", 1, 10000), silo("0002", 2, 15000)]
        texto_cabe, _voz = agente(brain)._sugerencia_silos("0002", datos)
        self.assertIn("El resto puede ir al silo 2 (15000 kg libres).", texto_cabe)

    def test_avisa_de_todos_los_silos_que_se_pasan(self):
        brain = brain_engorde([fila_etapa(1, "CC-11", real=0, prevista=100000)])
        brain.silos["0002"] = [silo("0002", 1, 6000), silo("0002", 2, 6000), silo("0002", 3, 30000)]
        quien = agente(brain)
        datos = pedido(granja="0002", lote="03")
        datos["Lineas"] = [
            {"Pienso": "CC-11", "LineasPienso": [{"Kilos": 8000, "Silo": "1"}, {"Kilos": 8000, "Silo": "2"}]}
        ]
        texto, _voz = quien._sugerencia_silos("0002", datos)
        self.assertIn("silo 1", texto)
        self.assertIn("silo 2", texto)


if __name__ == "__main__":
    unittest.main()
