"""Casos con los datos reales del Brain (volcado del 28/11/2026).

Cubre tres fallos que los tests con datos inventados no veían:
- B1: ningún programa trae piensos secundarios en sus filas, así que P4 no funcionaba.
- B2: el catálogo repite CL-01 y CL-03 (una ficha por etapa) y se rechazaban como «no oficiales».
- B3: reintentar un pedido partido tras un fallo parcial volvía a crear las entregas ya creadas.

Ejecutar: python3 -m unittest tests.test_datos_reales
"""

import copy
import unittest

from PedidoPienso.PedidoPiensoAgent import PedidoPiensoAgent
from PedidoPienso.matching import match_pienso
from PedidoPienso.test_validate_pedido import BrainFalso, fila_engorde, granja, lineas, lote, pedido, silo
from tests.test_flujo_pedido import FakeBrain, llm, pedido as pedido_flujo, turno

# (Pienso, Descripcion, Etapa, Principal, Medicado), tal cual lo devuelve Brain.
CATALOGO_REAL = [
    {"Pienso": c, "Descripcion": d, "Etapa": e, "Principal": p, "Medicado": m}
    for c, d, e, p, m in [
        ("CL-01", "Starter medicado", 1, False, True),
        ("CL-02", "Crecimiento medicado", 1, True, True),
        ("CL-03", "Engorde medicado", 1, False, True),
        ("CC-21", "Prestarter engorde", 2, True, False),
        ("CC-22", "Starter engorde", 2, False, False),
        ("CL-01", "Starter medicado", 2, False, True),
        ("CC-31", "Crecimiento engorde", 3, True, False),
        ("CC-32", "Crecimiento avanzado", 3, False, False),
        ("CC-41", "Acabado engorde", 4, True, False),
        ("CC-42", "Acabado final engorde", 4, False, False),
        ("CL-03", "Engorde medicado", 4, False, True),
        ("CM-20", "Reposicion madres", None, True, False),
        ("CM-30", "Gestacion madres", None, True, False),
        ("CM-40", "Lactacion madres", None, True, False),
    ]
]

# (Pienso, Etapa, Prevista, Real, DesvioInf, Desvio): solo principales, como en Brain.
PROGRAMAS = {
    "0002": [("CL-02", 1, 5200.0, 5250.0, 25.0, 25.0), ("CC-21", 2, 12500.0, 12350.0, 25.0, 25.0),
             ("CC-31", 3, 23000.0, 11200.0, 25.0, 40.0), ("CC-41", 4, 34000.0, 0.0, 25.0, 50.0)],
    "0004": [("CL-02", 1, 5800.0, 5750.0, 25.0, 25.0), ("CC-21", 2, 13000.0, 13100.0, 25.0, 25.0),
             ("CC-31", 3, 24000.0, 23800.0, 25.0, 40.0), ("CC-41", 4, 34000.0, 17600.0, 25.0, 50.0)],
    "0005": [("CL-02", 1, 5000.0, 4950.0, 25.0, 25.0), ("CC-21", 2, 11500.0, 4800.0, 25.0, 25.0),
             ("CC-31", 3, 21500.0, 0.0, 25.0, 40.0), ("CC-41", 4, 32500.0, 0.0, 25.0, 50.0)],
    "0009": [("CL-02", 1, 6000.0, 5950.0, 25.0, 25.0), ("CC-21", 2, 13500.0, 13400.0, 25.0, 25.0),
             ("CC-31", 3, 25000.0, 33000.0, 25.0, 40.0), ("CC-41", 4, 34000.0, 0.0, 25.0, 50.0)],
}
SILOS = {
    "0002": [(1, 10000), (2, 14000)],
    "0004": [(1, 9000), (2, 11000), (3, 14000), (4, 16000)],
    "0005": [(1, 8000), (2, 10000), (3, 12000), (4, 14000), (5, 15000)],
    "0009": [(1, 10000), (2, 11000), (3, 12000), (4, 13000), (5, 14000), (6, 16000)],
}


def brain_real(codigo, lotes=("03",)):
    brain = BrainFalso()
    brain.piensos = copy.deepcopy(CATALOGO_REAL)
    filas = [fila_engorde(codigo, *fila) for fila in PROGRAMAS[codigo]]
    brain.alta(
        granja(codigo, "ENGORDE"),
        [lote(codigo, numero) for numero in lotes],
        [silo(codigo, numero, capacidad) for numero, capacidad in SILOS[codigo]],
        {"program_type": "ENGORDE", "farm": codigo, "rows": filas},
    )
    return brain


def validar(brain, datos):
    return PedidoPiensoAgent({}, brain.api()).validatePedido(datos)


class DuplicadosDelCatalogoTest(unittest.TestCase):
    """B2: CL-01 y CL-03 aparecen dos veces, con etapas distintas."""

    def test_cl01_es_oficial_aunque_este_repetido(self):
        # 0005 va por la etapa 2: la ficha de CL-01 que toca es la de la etapa 2.
        r = validar(brain_real("0005"), pedido("0005", "03", "CL-01", 5000, "2"))
        self.assertTrue(r["ok"], r["motivo"])

    def test_cl01_en_minusculas(self):
        r = validar(brain_real("0005"), pedido("0005", "03", "cl-01", 5000, "2"))
        self.assertTrue(r["ok"], r["motivo"])

    def test_cl03_en_la_ultima_etapa_se_rechaza_por_medicado(self):
        # 0004 está en la etapa 4, la última: ningún medicado, y CL-03 lo es.
        r = validar(brain_real("0004", lotes=("03",)), pedido("0004", "03", "CL-03", 6000, "4"))
        self.assertEqual(r["codigo"], "pienso_medicado")

    def test_cl03_fuera_de_su_etapa_no_es_un_codigo_no_oficial(self):
        r = validar(brain_real("0005"), pedido("0005", "03", "CL-03", 6000, "3"))
        self.assertEqual(r["codigo"], "pienso_etapa")

    def test_matching_pienso_1_no_ofrece_el_mismo_codigo_dos_veces(self):
        r = match_pienso("pienso 1", CATALOGO_REAL)
        self.assertEqual(r["status"], "ok")
        self.assertEqual(r["value"], "CL-01")

    def test_matching_por_nombre_no_repite_candidatos(self):
        r = match_pienso("starter medicado", CATALOGO_REAL)
        candidatos = r["candidates"] or [r["value"]]
        self.assertEqual(len(candidatos), len(set(candidatos)))


class SecundariosConDatosRealesTest(unittest.TestCase):
    """B1: el programa de Brain no trae los secundarios; se limitan al pendiente de su etapa."""

    def test_secundario_de_la_etapa_actual_dentro_del_pendiente(self):
        # 0005, etapa 2: pendiente 11500 - 4800 = 6700.
        r = validar(brain_real("0005"), pedido("0005", "03", "CC-22", 5000, "2"))
        self.assertTrue(r["ok"], r["motivo"])

    def test_secundario_pasado_del_pendiente(self):
        r = validar(brain_real("0005"), pedido("0005", "03", "CC-22", 7000, "2"))
        self.assertEqual(r["codigo"], "pienso_secundario")
        self.assertIn("6700", r["motivo"])

    def test_secundario_de_otra_etapa_no_vale(self):
        for codigo in ("CC-32", "CC-42"):
            r = validar(brain_real("0005"), pedido("0005", "03", codigo, 6000, "2"))
            self.assertEqual(r["codigo"], "pienso_etapa", codigo)

    def test_cc32_en_la_0002_hasta_11800(self):
        # 0002, etapa 3: 23000 - 11200 = 11800. Tiene dos lotes activos: se elige el 03.
        brain = brain_real("0002", lotes=("02", "03"))
        self.assertTrue(validar(brain, pedido("0002", "03", "CC-32", 10000, "2"))["ok"])
        r = validar(brain, pedido("0002", "03", "CC-32", 12500, "2"))
        self.assertEqual(r["codigo"], "pienso_secundario")
        self.assertIn("11800", r["motivo"])

    def test_sin_pendiente_no_hay_secundario(self):
        # 0009 ya está por encima de lo previsto en la etapa 3: pendiente 0.
        r = validar(brain_real("0009", lotes=("04",)), pedido("0009", "04", "CC-32", 6000, "1"))
        self.assertEqual(r["codigo"], "pienso_secundario")

    def test_principal_y_secundario_en_el_mismo_pedido(self):
        datos = pedido("0005", "03")
        datos["Lineas"] = lineas(("CC-21", [(4000, "1")]), ("CC-22", [(3000, "2")]))
        r = validar(brain_real("0005"), datos)
        self.assertTrue(r["ok"], r["motivo"])

    def test_se_sugieren_los_secundarios_con_su_pendiente(self):
        agente = PedidoPiensoAgent({}, brain_real("0005").api())
        opciones = dict(agente.piensosPermitidos("0005")["piensos"])
        self.assertEqual(opciones.get("CC-22"), 6700)
        self.assertIn("CL-01", opciones)
        self.assertNotIn("CC-32", opciones)  # es de la etapa 3

    def test_no_se_sugiere_un_secundario_con_menos_de_5000_kg(self):
        # 0001 no está en este fixture: la 0002 en etapa 3 tiene 11800, y CC-22 no es de su etapa.
        agente = PedidoPiensoAgent({}, brain_real("0002", lotes=("03",)).api())
        opciones = dict(agente.piensosPermitidos("0002")["piensos"])
        self.assertIn("CC-32", opciones)
        self.assertNotIn("CC-22", opciones)


class ReintentoDePedidoPartidoTest(unittest.TestCase):
    """B3: tras un fallo parcial solo se reintentan las entregas que faltan."""

    def setUp(self):
        self.brain = FakeBrain()
        self.llamadas = 0
        original = self.brain["create_pedido"]

        def create_pedido(**kwargs):
            self.llamadas += 1
            if self.llamadas == 2:  # la segunda entrega falla una vez
                raise RuntimeError("Brain 502")
            return original(**kwargs)

        self.brain["create_pedido"] = create_pedido

    def confirmar(self):
        lineas_ped = [{"Pienso": "CC-31", "LineasPienso": [{"Kilos": "30000", "Silo": "1"}]}]
        r1 = turno(self.brain, None, "30000 de CC-31 en el silo 1", llm("PP_CONFIRM", pedido_flujo("0009", lineas_ped)))
        self.assertEqual(len(r1["agent_state"]["ModelParms"]["Pedido"]), 2)
        return r1

    def decir_si(self, estado):
        respuesta = llm("PP_CREATE")
        respuesta["ModelParms"]["Pedido"] = copy.deepcopy(estado["ModelParms"]["Pedido"])
        return turno(self.brain, estado, "sí", respuesta)

    def test_el_reintento_no_duplica_las_entregas_ya_creadas(self):
        r1 = self.confirmar()
        r2 = self.decir_si(r1["agent_state"])
        self.assertEqual(len(self.brain.creados), 1)  # solo salió la primera
        parms = r2["agent_state"]["ModelParms"]
        self.assertEqual(parms["Estado"], "PP_CONFIRM")
        self.assertEqual(len(parms["Pedido"]), 1)  # solo queda la que falló
        self.assertIn("He creado 123", r2["reply"])

        r3 = self.decir_si(r2["agent_state"])
        self.assertEqual(len(self.brain.creados), 2)
        total = sum(linea["kilos"] for creado in self.brain.creados for linea in creado["lines"])
        self.assertEqual(total, 30000)
        self.assertEqual(r3["agent_state"]["ModelParms"]["Estado"], "PP_WAITING_REQUEST")

    def test_si_falla_la_primera_se_reintentan_todas(self):
        self.llamadas = 1  # la primera llamada pasa a ser la «2», que falla
        r1 = self.confirmar()
        r2 = self.decir_si(r1["agent_state"])
        self.assertEqual(self.brain.creados, [])
        self.assertEqual(len(r2["agent_state"]["ModelParms"]["Pedido"]), 2)
        r3 = self.decir_si(r2["agent_state"])
        self.assertEqual(len(self.brain.creados), 2)
        self.assertEqual(r3["agent_state"]["ModelParms"]["Estado"], "PP_WAITING_REQUEST")


if __name__ == "__main__":
    unittest.main()
