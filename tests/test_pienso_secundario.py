"""Piensos secundarios de ENGORDE (opcional 4).

Ejecutar: python3 -m unittest tests.test_pienso_secundario
"""

import unittest

from PedidoPienso.PedidoPiensoAgent import PedidoPiensoAgent
from PedidoPienso.test_validate_pedido import (
    brain_engorde,
    brain_madres,
    ficha_pienso,
    fila_etapa,
    lineas,
    pedido,
)


def validar(brain, datos):
    return PedidoPiensoAgent({}, brain.api()).validatePedido(datos)


class PiensoSecundarioTest(unittest.TestCase):
    def test_secundario_de_la_etapa_actual_hasta_el_pendiente(self):
        # Prevista 8000, Real 1000: quedan 7000. El principal de la etapa no limita esto.
        rows = [
            fila_etapa(1, "CC-11", real=100, prevista=100000),
            fila_etapa(1, "CC-SEC", real=1000, prevista=8000),
        ]
        brain = brain_engorde(rows)
        justo = validar(brain, pedido(granja="0002", lote="03", pienso="CC-SEC", kilos=7000))
        self.assertTrue(justo["ok"])
        self.assertEqual(justo["pedido"]["Lineas"][0]["Pienso"], "CC-SEC")

        brain = brain_engorde(rows)
        de_mas = validar(brain, pedido(granja="0002", lote="03", pienso="CC-SEC", kilos=7001))
        self.assertFalse(de_mas["ok"])
        self.assertEqual(de_mas["codigo"], "pienso_secundario")
        self.assertEqual(de_mas["campo"], "Kilos")
        self.assertIn("7000", de_mas["motivo"])

    def test_la_suma_de_lineas_del_secundario_cuenta(self):
        rows = [fila_etapa(1, "CC-SEC", real=0, prevista=8000)]
        brain = brain_engorde(rows)
        datos = pedido(granja="0002", lote="03")
        datos["Lineas"] = lineas(("CC-SEC", [(5000, 1), (4000, 2)]))
        resultado = validar(brain, datos)
        self.assertEqual(resultado["codigo"], "pienso_secundario")

    def test_secundario_de_otra_etapa_no_vale_y_el_solo_del_catalogo_si(self):
        brain = brain_engorde(
            [
                fila_etapa(1, "CC-11", real=10000, prevista=20000),
                fila_etapa(2, "CC-22S", real=0, prevista=8000),
            ]
        )
        brain.piensos.append(ficha_pienso("CC-22S", 2, principal=False))
        siguiente = validar(brain, pedido(granja="0002", lote="03", pienso="CC-22S", kilos=6000))
        self.assertEqual(siguiente["codigo"], "pienso_etapa")

        # Un secundario que solo sale en el catálogo (como en Brain) vale en su etapa.
        solo_catalogo = validar(
            brain_engorde([fila_etapa(1, "CC-11", real=0)]),
            pedido(granja="0002", lote="03", pienso="CC-SEC", kilos=6000),
        )
        self.assertTrue(solo_catalogo["ok"], solo_catalogo["motivo"])

    def test_el_principal_no_se_limita_al_pendiente(self):
        # Prevista - Real = 2000, pero el máximo de la etapa es 14000.
        rows = [fila_etapa(1, "CC-11", real=8000, prevista=10000, desvio_inf=25, desvio=40)]
        resultado = validar(brain_engorde(rows), pedido(granja="0002", lote="03", pienso="CC-11", kilos=5000))
        self.assertTrue(resultado["ok"])

    def test_madres_rechaza_el_secundario(self):
        brain = brain_madres()
        brain.piensos = [dict(ficha) for ficha in brain.piensos]
        for ficha in brain.piensos:
            if ficha["Pienso"] == "CC-M1":
                ficha["Principal"] = False
        en_programa = validar(brain, pedido(pienso="CC-M1", kilos=6000))
        self.assertEqual(en_programa["codigo"], "pienso_secundario")
        self.assertEqual(en_programa["campo"], "Pienso")

        de_engorde = validar(brain_madres(), pedido(pienso="CC-SEC", kilos=6000))
        self.assertEqual(de_engorde["codigo"], "pienso_secundario")

    def test_secundario_sin_consumo_previsto_no_se_puede_calcular(self):
        fila = fila_etapa(1, "CC-SEC", real=0, prevista=8000)
        fila["Prevista"] = None
        resultado = validar(brain_engorde([fila]), pedido(granja="0002", lote="03", pienso="CC-SEC", kilos=6000))
        self.assertEqual(resultado["codigo"], "pienso_secundario")


if __name__ == "__main__":
    unittest.main()
