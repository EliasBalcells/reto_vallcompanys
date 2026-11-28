"""Tests de validatePedido con un brain_api simulado.

No llaman a Brain, no importan app.py y no crean pedidos.
"""

import copy
import os
import unittest

# Estos tests asumen que cada lectura llega al Brain falso justo cuando se pide;
# la caché y la precarga (common/brain_cache.py) tienen sus propios tests.
os.environ["BRAIN_PREFETCH"] = "0"
# Los pedidos que crean los tests no van al registro del dashboard.
os.environ["DASHBOARD_DB"] = ":memory:"
os.environ["PROGRAMADOS_DB"] = ":memory:"

from PedidoPienso.PedidoPiensoAgent import PedidoPiensoAgent  # noqa: E402


def granja(codigo, tipo, vigente=True, nombre="Granja"):
    return {
        "Granja": codigo,
        "Nombre": nombre,
        "TipoGranja": tipo,
        "Localidad": "Lleida",
        "Vigente": vigente,
    }


def lote(codigo_granja, codigo_lote, activo=True):
    return {
        "Granja": codigo_granja,
        "Lote": codigo_lote,
        "Estado": activo,
        "FechaEntrada": "2026-01-01T00:00:00",
        "Cantidad": 100,
    }


def silo(codigo_granja, numero, capacidad):
    return {"Granja": codigo_granja, "Silo": numero, "Capacidad": capacidad}


def fila_madres(codigo_granja, codigo_pienso, numero_silo):
    return {
        "Granja": codigo_granja,
        "Pienso": codigo_pienso,
        "Descripcion": codigo_pienso,
        "Silo": numero_silo,
    }


def fila_engorde(codigo_granja, codigo_pienso, etapa, prevista, real, desvio_inf, desvio):
    return {
        "Granja": codigo_granja,
        "Pienso": codigo_pienso,
        "Descripcion": codigo_pienso,
        "Etapa": etapa,
        "Prevista": prevista,
        "Real": real,
        "DesvioInf": desvio_inf,
        "Desvio": desvio,
    }


def ficha_pienso(codigo, etapa, principal=True, medicado=False):
    return {
        "Pienso": codigo,
        "Descripcion": codigo,
        "Principal": principal,
        "Medicado": medicado,
        "Etapa": etapa,
    }


class BrainFalso:
    """Sustituto de self.brain_api. get_farm lanza si el código no existe."""

    def __init__(self):
        self.farms = {}
        self.lots = {}
        self.silos = {}
        self.programs = {}
        self.piensos = []
        self.calls = []
        self.created = []
        self.fallos = set()

    def alta(self, farm, lots, silos, programa):
        codigo = farm["Granja"]
        self.farms[codigo] = farm
        self.lots[codigo] = lots
        self.silos[codigo] = silos
        self.programs[codigo] = programa
        return self

    def get_farms(self, vigente_only=True):
        self.calls.append(("get_farms", vigente_only))
        farms = list(self.farms.values())
        if vigente_only:
            farms = [farm for farm in farms if farm.get("Vigente") is True]
        return {"count": len(farms), "farms": farms}

    def get_farm(self, codigo):
        self.calls.append(("get_farm", codigo))
        if "get_farm" in self.fallos:
            raise RuntimeError("fallo de red")
        farm = self.farms.get(codigo)
        if farm is None:
            raise LookupError(codigo)
        return {"farm": farm}

    def get_farm_lots(self, codigo):
        self.calls.append(("get_farm_lots", codigo))
        if "get_farm_lots" in self.fallos:
            raise RuntimeError("fallo de red")
        return {"count": len(self.lots.get(codigo, [])), "lots": self.lots.get(codigo, [])}

    def get_farm_silos(self, codigo):
        self.calls.append(("get_farm_silos", codigo))
        if "get_farm_silos" in self.fallos:
            raise RuntimeError("fallo de red")
        return {"count": len(self.silos.get(codigo, [])), "silos": self.silos.get(codigo, [])}

    def get_farm_program(self, codigo):
        self.calls.append(("get_farm_program", codigo))
        if "get_farm_program" in self.fallos:
            raise RuntimeError("fallo de red")
        programa = self.programs.get(codigo)
        if programa is None:
            raise LookupError(codigo)
        return {"program": programa}

    def get_piensos(self):
        self.calls.append(("get_piensos",))
        if "get_piensos" in self.fallos:
            raise RuntimeError("fallo de red")
        return {"count": len(self.piensos), "piensos": list(self.piensos)}

    def create_pedido(self, **kwargs):
        self.created.append(kwargs)
        return {"pedido": {"pedido_id": 1}}

    def api(self):
        return {
            "get_farms": self.get_farms,
            "get_farm": self.get_farm,
            "get_farm_lots": self.get_farm_lots,
            "get_farm_silos": self.get_farm_silos,
            "get_farm_program": self.get_farm_program,
            "get_piensos": self.get_piensos,
            "create_pedido": self.create_pedido,
        }


def pedido(granja="0001", lote="01", pienso="CC-M1", kilos=10000, silo="1", fecha="20260819", obs=""):
    return {
        "Granja": granja,
        "FechaPedido": fecha,
        "LoteGranja": lote,
        "Lineas": [
            {"Pienso": pienso, "LineasPienso": [{"Kilos": kilos, "Silo": silo}]},
        ],
        "Observaciones": obs,
    }


def lineas(*grupos):
    """grupos: (pienso, [(kilos, silo), ...])."""
    return [
        {
            "Pienso": pienso,
            "LineasPienso": [{"Kilos": kilos, "Silo": silo} for kilos, silo in reparto],
        }
        for pienso, reparto in grupos
    ]


CATALOGO = [
    ficha_pienso("CC-M1", None),
    ficha_pienso("CC-M2", None),
    ficha_pienso("CC-11", 1, medicado=False),
    ficha_pienso("CC-11M", 1, medicado=True),
    ficha_pienso("CC-21", 2),
    ficha_pienso("CC-31", 3),
    ficha_pienso("CC-41", 4),
    ficha_pienso("CC-SEC", 1, principal=False),
]


def brain_madres():
    brain = BrainFalso()
    brain.piensos = list(CATALOGO)
    brain.alta(
        granja("0001", "MADRES", nombre="Los Olivos"),
        [lote("0001", "01")],
        [silo("0001", 1, 30000), silo("0001", 2, 30000)],
        {
            "program_type": "MADRES",
            "farm": "0001",
            "rows": [fila_madres("0001", "CC-M1", 1), fila_madres("0001", "CC-M2", 2)],
        },
    )
    return brain


def brain_engorde(rows, codigo="0002", lote_codigo="03", capacidad=30000, silos_extra=None):
    brain = BrainFalso()
    brain.piensos = list(CATALOGO)
    silos = [silo(codigo, 1, capacidad), silo(codigo, 2, capacidad)]
    if silos_extra:
        silos.extend(silos_extra)
    brain.alta(
        granja(codigo, "ENGORDE"),
        [lote(codigo, lote_codigo)],
        silos,
        {"program_type": "ENGORDE", "farm": codigo, "rows": rows},
    )
    return brain


def fila_etapa(etapa, pienso, real, prevista=100000, desvio_inf=25, desvio=40, codigo="0002"):
    return fila_engorde(codigo, pienso, etapa, prevista, real, desvio_inf, desvio)


class ValidatePedidoTest(unittest.TestCase):
    def preparar(self, brain):
        agent = PedidoPiensoAgent(payload={}, brain_api=brain.api())
        agent.chatGPTResponse["ModelParms"]["Validado"] = "Si"
        self.estado_inicial = copy.deepcopy(agent.chatGPTResponse)
        self.agent = agent
        self.brain = brain
        return agent

    def validar(self, brain, datos):
        self.preparar(brain)
        return self.agent.validatePedido(datos)

    def assert_intacto(self):
        self.assertEqual(self.agent.chatGPTResponse, self.estado_inicial)
        self.assertFalse(self.agent.delete_conversation_requested)
        self.assertEqual(self.brain.created, [])
        self.assertEqual(self.agent.chatGPTResponse["ModelParms"]["Validado"], "Si")
        self.assertNotEqual(self.agent.chatGPTResponse["ModelParms"]["Estado"], "PP_EXIT")
        self.assertNotEqual(self.agent.chatGPTResponse["ModelParms"]["Estado"], "PP_CREATE")

    def assert_rechazo(self, resultado, codigo, campo):
        self.assertFalse(resultado["ok"])
        self.assertEqual(resultado["codigo"], codigo)
        self.assertEqual(resultado["campo"], campo)
        self.assertIsNone(resultado["pedido"])
        self.assertTrue(resultado["motivo"])
        self.assertTrue(resultado["voz"])
        self.assertLessEqual(len(resultado["motivo"]), 160)
        self.assertLessEqual(len(resultado["voz"]), 120)
        self.assert_intacto()

    def test_madres_valido_varios_piensos_y_silos(self):
        datos = pedido(obs="Urgente")
        datos["Lineas"] = lineas(("CC-M1", [(6000, "1")]), ("CC-M2", [(4000, "2")]))
        resultado = self.validar(brain_madres(), datos)
        self.assertTrue(resultado["ok"])
        self.assertEqual(resultado["codigo"], "ok")
        self.assertEqual(resultado["motivo"], "")
        self.assertEqual(resultado["voz"], "")
        self.assertEqual(
            resultado["pedido"],
            {
                "Granja": "0001",
                "FechaPedido": "20260819",
                "LoteGranja": "01",
                "Lineas": [
                    {"Pienso": "CC-M1", "LineasPienso": [{"Kilos": 6000, "Silo": "1"}]},
                    {"Pienso": "CC-M2", "LineasPienso": [{"Kilos": 4000, "Silo": "2"}]},
                ],
                "Observaciones": "Urgente",
            },
        )
        self.assertEqual(
            resultado["contexto"],
            {"tipo_granja": "MADRES", "etapa_actual": None, "lote": "01"},
        )
        self.assert_intacto()
        self.assertFalse(any(llamada[0] == "create_pedido" for llamada in self.brain.calls))

    def test_normaliza_codigos_oficiales_sin_mutar_la_entrada(self):
        datos = pedido(pienso="cc-m1", kilos="10000", silo="01", lote="01")
        snapshot = copy.deepcopy(datos)
        resultado = self.validar(brain_madres(), datos)
        self.assertTrue(resultado["ok"])
        self.assertEqual(resultado["pedido"]["Lineas"][0]["Pienso"], "CC-M1")
        self.assertEqual(resultado["pedido"]["Lineas"][0]["LineasPienso"][0]["Silo"], "1")
        self.assertEqual(resultado["pedido"]["Lineas"][0]["LineasPienso"][0]["Kilos"], 10000)
        self.assertEqual(datos, snapshot)
        self.assert_intacto()

    def test_unico_lote_activo_se_rellena_si_falta(self):
        datos = pedido(lote="")
        resultado = self.validar(brain_madres(), datos)
        self.assertTrue(resultado["ok"])
        self.assertEqual(resultado["pedido"]["LoteGranja"], "01")

    def test_limites_inclusivos_de_kilos(self):
        for kilos in (5000, 27000):
            resultado = self.validar(brain_madres(), pedido(kilos=kilos))
            self.assertTrue(resultado["ok"], kilos)
            self.assertEqual(resultado["pedido"]["Lineas"][0]["LineasPienso"][0]["Kilos"], kilos)

    def test_engorde_etapa_actual_con_real_mayor_que_cero(self):
        rows = [
            fila_etapa(1, "CC-11", real=100),
            fila_etapa(2, "CC-21", real=50),
            fila_etapa(3, "CC-31", real=0),
        ]
        resultado = self.validar(brain_engorde(rows), pedido(granja="0002", lote="03", pienso="CC-21", kilos=8000))
        self.assertTrue(resultado["ok"])
        self.assertEqual(resultado["contexto"]["etapa_actual"], 2)
        self.assertEqual(resultado["contexto"]["tipo_granja"], "ENGORDE")

    def test_engorde_etapa_1_si_todo_el_real_esta_a_cero(self):
        rows = [fila_etapa(1, "CC-11", real=0), fila_etapa(2, "CC-21", real=0)]
        resultado = self.validar(brain_engorde(rows), pedido(granja="0002", lote="03", pienso="CC-11", kilos=6000))
        self.assertTrue(resultado["ok"])
        self.assertEqual(resultado["contexto"]["etapa_actual"], 1)

    def test_se_puede_pedir_la_etapa_actual_sin_llegar_al_minimo(self):
        rows = [fila_etapa(1, "CC-11", real=0, prevista=25000, desvio_inf=25, desvio=40)]
        resultado = self.validar(brain_engorde(rows), pedido(granja="0002", lote="03", pienso="CC-11", kilos=6000))
        self.assertTrue(resultado["ok"])

    def test_guia_minimo_no_alcanzado_bloquea_la_siguiente(self):
        # Real 12700, mínimo 18750. 5000 kg dejan el consumo en 17700: faltan 1050.
        rows = [
            fila_etapa(3, "CC-31", real=12700, prevista=25000, desvio_inf=25, desvio=40),
            fila_etapa(4, "CC-41", real=0, prevista=25000, desvio_inf=25, desvio=40),
        ]
        datos = pedido(granja="0002", lote="03")
        datos["Lineas"] = lineas(("CC-31", [(5000, 1)]), ("CC-41", [(2000, 2)]))
        resultado = self.validar(brain_engorde(rows), datos)
        self.assert_rechazo(resultado, "etapa_minimo", "Pienso")
        self.assertIn("1050", resultado["motivo"])
        self.assertIn("etapa 4", resultado["motivo"])

    def test_guia_minimo_exacto_permite_la_siguiente(self):
        rows = [
            fila_etapa(3, "CC-31", real=12700, prevista=25000, desvio_inf=25, desvio=40),
            fila_etapa(4, "CC-41", real=0, prevista=25000, desvio_inf=25, desvio=40),
        ]
        datos = pedido(granja="0002", lote="03")
        datos["Lineas"] = lineas(("CC-31", [(3000, 1), (3050, 2)]), ("CC-41", [(2000, 1)]))
        resultado = self.validar(brain_engorde(rows), datos)
        self.assertTrue(resultado["ok"])
        self.assertEqual(resultado["pedido"]["Lineas"][0]["LineasPienso"][0]["Kilos"], 3000)
        self.assertEqual(resultado["pedido"]["Lineas"][0]["LineasPienso"][1]["Kilos"], 3050)

    def test_un_kilo_por_debajo_del_minimo_sigue_bloqueando(self):
        rows = [
            fila_etapa(3, "CC-31", real=12700, prevista=25000, desvio_inf=25, desvio=40),
            fila_etapa(4, "CC-41", real=0, prevista=25000, desvio_inf=25, desvio=40),
        ]
        datos = pedido(granja="0002", lote="03")
        datos["Lineas"] = lineas(("CC-31", [(6049, 1)]), ("CC-41", [(1000, 2)]))
        resultado = self.validar(brain_engorde(rows), datos)
        self.assert_rechazo(resultado, "etapa_minimo", "Pienso")
        self.assertIn("Faltan 1 kg", resultado["motivo"])

    def test_guia_maximo_de_etapa(self):
        # Máximo 35000, Real 33000. Pedir 5000 se rechaza: solo quedan 2000.
        rows = [
            fila_etapa(3, "CC-31", real=33000, prevista=25000, desvio_inf=25, desvio=40),
            fila_etapa(4, "CC-41", real=0, prevista=25000, desvio_inf=25, desvio=40),
        ]
        resultado = self.validar(
            brain_engorde(rows),
            pedido(granja="0002", lote="03", pienso="CC-31", kilos=5000),
        )
        self.assert_rechazo(resultado, "etapa_maximo", "Kilos")
        self.assertIn("2000", resultado["motivo"])
        self.assertIn("etapa 4", resultado["motivo"])

    def test_maximo_de_etapa_inclusive(self):
        rows = [fila_etapa(3, "CC-31", real=30000, prevista=25000, desvio_inf=25, desvio=40)]
        justo = self.validar(brain_engorde(rows), pedido(granja="0002", lote="03", pienso="CC-31", kilos=5000))
        self.assertTrue(justo["ok"])
        de_mas = self.validar(brain_engorde(rows), pedido(granja="0002", lote="03", pienso="CC-31", kilos=5001))
        self.assert_rechazo(de_mas, "etapa_maximo", "Kilos")

    def test_kilos_de_la_misma_etapa_se_suman_aunque_vayan_en_grupos(self):
        rows = [fila_etapa(3, "CC-31", real=30000, prevista=25000, desvio_inf=25, desvio=40)]
        datos = pedido(granja="0002", lote="03")
        datos["Lineas"] = lineas(("CC-31", [(3000, 1)]), ("CC-31", [(3000, 2)]))
        resultado = self.validar(brain_engorde(rows), datos)
        self.assert_rechazo(resultado, "etapa_maximo", "Kilos")

    def test_no_se_salta_a_la_etapa_posterior_a_la_siguiente(self):
        rows = [
            fila_etapa(1, "CC-11", real=20000, prevista=25000),
            fila_etapa(2, "CC-21", real=0, prevista=25000),
            fila_etapa(3, "CC-31", real=0, prevista=25000),
        ]
        resultado = self.validar(
            brain_engorde(rows),
            pedido(granja="0002", lote="03", pienso="CC-31", kilos=6000),
        )
        self.assert_rechazo(resultado, "pienso_etapa", "Pienso")
        self.assertIn("granja-etapa actual", resultado["motivo"])

    def test_siguiente_etapa_si_el_real_ya_cubre_el_minimo(self):
        rows = [
            fila_etapa(1, "CC-11", real=20000, prevista=25000, desvio_inf=25, desvio=40),
            fila_etapa(2, "CC-21", real=0, prevista=25000, desvio_inf=25, desvio=40),
        ]
        resultado = self.validar(
            brain_engorde(rows),
            pedido(granja="0002", lote="03", pienso="CC-21", kilos=6000),
        )
        self.assertTrue(resultado["ok"])

    def test_etapa_anterior_no_esta_permitida(self):
        rows = [
            fila_etapa(1, "CC-11", real=100),
            fila_etapa(2, "CC-21", real=50),
        ]
        resultado = self.validar(
            brain_engorde(rows),
            pedido(granja="0002", lote="03", pienso="CC-11", kilos=6000),
        )
        self.assert_rechazo(resultado, "pienso_etapa", "Pienso")

    def test_medicado_prohibido_en_la_ultima_etapa(self):
        rows = [
            fila_etapa(1, "CC-11", real=10),
            fila_etapa(2, "CC-21", real=0),
        ]
        # La última etapa del programa es la 2. Para entrar hace falta cubrir el mínimo.
        rows[0]["Prevista"] = 10000
        rows[0]["DesvioInf"] = 0
        rows[0]["Real"] = 10000
        brain = brain_engorde(rows)
        brain.piensos = list(CATALOGO) + [ficha_pienso("CC-21M", 2, medicado=True)]
        brain.programs["0002"]["rows"].append(fila_etapa(2, "CC-21M", real=0, prevista=100000))
        resultado = self.validar(brain, pedido(granja="0002", lote="03", pienso="CC-21M", kilos=6000))
        self.assert_rechazo(resultado, "pienso_medicado", "Pienso")
        self.assertIn("medicado", resultado["motivo"])

    def test_medicado_permitido_fuera_de_la_ultima_etapa(self):
        rows = [
            fila_etapa(1, "CC-11M", real=10, prevista=100000),
            fila_etapa(2, "CC-21", real=0, prevista=100000),
        ]
        resultado = self.validar(
            brain_engorde(rows),
            pedido(granja="0002", lote="03", pienso="CC-11M", kilos=6000),
        )
        self.assertTrue(resultado["ok"])

    def test_medicado_de_la_ultima_etapa_aunque_la_granja_aun_no_este_en_ella(self):
        rows = [
            fila_etapa(1, "CC-11", real=20000, prevista=25000, desvio_inf=25, desvio=40),
            fila_etapa(2, "CC-21M", real=0, prevista=25000, desvio_inf=25, desvio=40),
        ]
        brain = brain_engorde(rows)
        brain.piensos = [ficha for ficha in CATALOGO if ficha["Pienso"] != "CC-21"]
        brain.piensos.append(ficha_pienso("CC-21M", 2, medicado=True))
        resultado = self.validar(brain, pedido(granja="0002", lote="03", pienso="CC-21M", kilos=6000))
        self.assert_rechazo(resultado, "pienso_medicado", "Pienso")

    def test_secundario_de_la_etapa_actual_vale_aunque_no_este_en_el_programa(self):
        # Brain no incluye los secundarios en las filas del programa: basta con que
        # el catálogo lo marque secundario de la etapa actual (límite: Prevista - Real).
        rows = [fila_etapa(1, "CC-11", real=0)]
        resultado = self.validar(
            brain_engorde(rows),
            pedido(granja="0002", lote="03", pienso="CC-SEC", kilos=6000),
        )
        self.assertTrue(resultado["ok"], resultado["motivo"])

    def test_no_se_mezclan_circuitos(self):
        madres = self.validar(brain_madres(), pedido(pienso="CC-11", kilos=6000))
        self.assert_rechazo(madres, "pienso_circuito", "Pienso")
        rows = [fila_etapa(1, "CC-11", real=0)]
        engorde = self.validar(brain_engorde(rows), pedido(granja="0002", lote="03", pienso="CC-M1", kilos=6000))
        self.assert_rechazo(engorde, "pienso_circuito", "Pienso")

    def test_madres_pienso_en_silo_no_previsto(self):
        resultado = self.validar(brain_madres(), pedido(pienso="CC-M1", silo="2", kilos=6000))
        self.assert_rechazo(resultado, "pienso_silo", "Silo")
        self.assertIn("silo 1", resultado["motivo"])

    def test_madres_pienso_que_no_esta_en_el_programa(self):
        brain = brain_madres()
        brain.piensos.append(ficha_pienso("CC-M9", None))
        resultado = self.validar(brain, pedido(pienso="CC-M9", kilos=6000))
        self.assert_rechazo(resultado, "pienso_no_permitido", "Pienso")

    def test_granja_vacia_inexistente_y_no_vigente(self):
        vacia = self.validar(brain_madres(), pedido(granja=""))
        self.assert_rechazo(vacia, "granja_vacia", "Granja")
        self.assertEqual(self.brain.calls, [])

        inexistente = self.validar(brain_madres(), pedido(granja="9999"))
        self.assert_rechazo(inexistente, "granja_inexistente", "Granja")

        brain = brain_madres()
        brain.alta(
            granja("0007", "MADRES", vigente=False),
            [lote("0007", "01")],
            [silo("0007", 1, 20000)],
            {
                "program_type": "MADRES",
                "farm": "0007",
                "rows": [fila_madres("0007", "CC-M1", 1)],
            },
        )
        no_vigente = self.validar(brain, pedido(granja="0007"))
        self.assert_rechazo(no_vigente, "granja_no_vigente", "Granja")
        self.assertIn(("get_farm", "0007"), self.brain.calls)
        self.assertFalse(any(llamada[0] == "get_farms" and llamada[1] is True for llamada in self.brain.calls))
        self.assertTrue(all(farm["Vigente"] is True for farm in brain.get_farms()["farms"]))
        self.assertTrue(any(farm["Granja"] == "0007" for farm in brain.get_farms(vigente_only=False)["farms"]))

    def test_sin_lote_activo(self):
        brain = brain_madres()
        brain.lots["0001"] = [lote("0001", "01", activo=False)]
        resultado = self.validar(brain, pedido())
        self.assert_rechazo(resultado, "lote_ninguno", "Granja")

    def test_varios_lotes_piden_aclaracion_y_no_eligen(self):
        brain = brain_madres()
        brain.lots["0001"] = [lote("0001", "01"), lote("0001", "04"), lote("0001", "02", activo=False)]
        resultado = self.validar(brain, pedido(lote=""))
        self.assert_rechazo(resultado, "lote_multiple", "LoteGranja")
        self.assertTrue(resultado["aclaracion"])
        self.assertEqual(resultado["opciones"], ["01", "04"])
        self.assertIn("01", resultado["motivo"])
        self.assertIn("04", resultado["motivo"])
        self.assertNotIn("02", resultado["opciones"])
        self.assertFalse(any(llamada[0] == "get_piensos" for llamada in self.brain.calls))

    def test_lote_elegido_entre_varios_activos(self):
        brain = brain_madres()
        brain.lots["0001"] = [lote("0001", "01"), lote("0001", "04")]
        resultado = self.validar(brain, pedido(lote="04"))
        self.assertTrue(resultado["ok"])
        self.assertEqual(resultado["pedido"]["LoteGranja"], "04")
        self.assertFalse(resultado["aclaracion"])

    def test_lote_inactivo_y_lote_desconocido(self):
        brain = brain_madres()
        brain.lots["0001"] = [lote("0001", "01"), lote("0001", "09", activo=False)]
        inactivo = self.validar(brain, pedido(lote="09"))
        self.assert_rechazo(inactivo, "lote_no_activo", "LoteGranja")
        self.assertEqual(inactivo["opciones"], ["01"])

        desconocido = self.validar(brain, pedido(lote="99"))
        self.assert_rechazo(desconocido, "lote_no_oficial", "LoteGranja")

    def test_mezcla_de_granjas_en_un_pedido_y_en_la_lista(self):
        datos = pedido()
        datos["Granja"] = "0001, 0002"
        mezcla = self.validar(brain_madres(), datos)
        self.assert_rechazo(mezcla, "granja_multiple", "Granja")
        self.assertEqual(self.brain.calls, [])

        datos = pedido()
        datos["Lineas"][0]["Granja"] = "0002"
        en_linea = self.validar(brain_madres(), datos)
        self.assert_rechazo(en_linea, "granja_multiple", "Granja")

        lista = self.validar(brain_madres(), [pedido(granja="0001"), pedido(granja="0002")])
        self.assert_rechazo(lista, "granja_multiple", "Granja")
        self.assertEqual(self.brain.calls, [])

    def test_lista_de_la_misma_granja_valida_cada_pedido(self):
        primero = pedido(kilos=5000, obs="Uno")
        segundo = pedido(kilos=6000, pienso="CC-M2", silo="2", obs="Dos")
        resultado = self.validar(brain_madres(), [primero, segundo])
        self.assertTrue(resultado["ok"])
        self.assertEqual(len(resultado["pedido"]), 2)
        self.assertEqual(resultado["pedido"][0]["Observaciones"], "Uno")
        self.assertEqual(resultado["pedido"][1]["Lineas"][0]["Pienso"], "CC-M2")
        self.assertEqual(len(resultado["contexto"]), 2)

        corto = self.validar(brain_madres(), [pedido(kilos=5000), pedido(kilos=1000)])
        self.assert_rechazo(corto, "kilos_minimo", "Kilos")

    def test_silo_ajeno_silo_no_oficial_y_silo_vacio(self):
        ajeno = self.validar(brain_madres(), pedido(silo="9"))
        self.assert_rechazo(ajeno, "silo_no_granja", "Silo")
        self.assertIn("9", ajeno["motivo"])

        texto = self.validar(brain_madres(), pedido(silo="dos"))
        self.assert_rechazo(texto, "silo_no_oficial", "Silo")

        vacio = self.validar(brain_madres(), pedido(silo=""))
        self.assert_rechazo(vacio, "silo_vacio", "Silo")

    def test_capacidad_suma_lineas_del_mismo_silo(self):
        datos = pedido()
        datos["Lineas"] = lineas(("CC-M1", [(8000, 1)]), ("CC-M1", [(8000, "1")]))
        brain = brain_madres()
        brain.silos["0001"] = [silo("0001", 1, 10000), silo("0001", 2, 20000)]
        resultado = self.validar(brain, datos)
        self.assert_rechazo(resultado, "silo_capacidad", "Kilos")
        self.assertIn("10000", resultado["motivo"])
        self.assertIn("16000", resultado["motivo"])

    def test_capacidad_suma_piensos_distintos_en_el_mismo_silo(self):
        brain = brain_engorde([fila_etapa(1, "CC-11", real=0), fila_etapa(1, "CC-11M", real=0)])
        datos = pedido(granja="0002", lote="03")
        datos["Lineas"] = lineas(("CC-11", [(8000, 1)]), ("CC-11M", [(8000, 1)]))
        brain.silos["0002"] = [silo("0002", 1, 10000)]
        resultado = self.validar(brain, datos)
        self.assert_rechazo(resultado, "silo_capacidad", "Kilos")

    def test_kilos_no_positivos_invalidos_y_totales(self):
        cero = self.validar(brain_madres(), pedido(kilos=0))
        self.assert_rechazo(cero, "kilos_no_positivos", "Kilos")
        negativo = self.validar(brain_madres(), pedido(kilos=-5))
        self.assert_rechazo(negativo, "kilos_no_positivos", "Kilos")
        texto = self.validar(brain_madres(), pedido(kilos="muchos"))
        self.assert_rechazo(texto, "kilos_invalidos", "Kilos")
        self.assert_rechazo(self.validar(brain_madres(), pedido(kilos=True)), "kilos_invalidos", "Kilos")

        poco = self.validar(brain_madres(), pedido(kilos=4999))
        self.assert_rechazo(poco, "kilos_minimo", "Kilos")
        self.assertIn("5000", poco["motivo"])
        mucho = self.validar(brain_madres(), pedido(kilos=27001))
        self.assertTrue(mucho["ok"])
        self.assertEqual(len(mucho["pedido"]), 2)
        self.assertEqual(
            sum(
                reparto["Kilos"]
                for parte in mucho["pedido"]
                for linea in parte["Lineas"]
                for reparto in linea["LineasPienso"]
            ),
            27001,
        )

    def test_pienso_vacio_no_oficial_y_sin_lineas(self):
        datos = pedido()
        datos["Lineas"] = [{"Pienso": "", "LineasPienso": [{"Kilos": 6000, "Silo": "1"}]}]
        self.assert_rechazo(self.validar(brain_madres(), datos), "pienso_vacio", "Pienso")

        self.assert_rechazo(
            self.validar(brain_madres(), pedido(pienso="crecimiento 31")),
            "pienso_no_oficial",
            "Pienso",
        )

        datos = pedido()
        datos["Lineas"] = []
        vacias = self.validar(brain_madres(), datos)
        self.assert_rechazo(vacias, "lineas_vacias", "Lineas")
        self.assertFalse(any(llamada[0] == "get_piensos" for llamada in self.brain.calls))

    def test_tipo_de_granja_contradictorio_o_desconocido(self):
        brain = brain_madres()
        brain.programs["0001"]["program_type"] = "ENGORDE"
        conflicto = self.validar(brain, pedido())
        self.assert_rechazo(conflicto, "granja_tipo", "Granja")
        self.assertIn("no coincide", conflicto["motivo"])

        brain = brain_madres()
        brain.farms["0001"]["TipoGranja"] = ""
        brain.programs["0001"]["program_type"] = ""
        desconocido = self.validar(brain, pedido())
        self.assert_rechazo(desconocido, "granja_tipo", "Granja")

    def test_programa_vacio_y_consulta_fallida(self):
        brain = brain_madres()
        brain.programs["0001"]["rows"] = []
        vacio = self.validar(brain, pedido())
        self.assert_rechazo(vacio, "programa_invalido", "Granja")

        brain = brain_madres()
        brain.fallos.add("get_farm_program")
        fallo = self.validar(brain, pedido())
        self.assert_rechazo(fallo, "consulta_fallida", None)
        self.assertIn(("get_farm", "0001"), self.brain.calls)

    def test_pedido_con_forma_invalida(self):
        self.assert_rechazo(self.validar(brain_madres(), "0001"), "pedido_invalido", "Pedido")
        self.assert_rechazo(self.validar(brain_madres(), []), "pedido_invalido", "Pedido")
        datos = pedido()
        datos["Lineas"] = "no es una lista"
        self.assert_rechazo(self.validar(brain_madres(), datos), "pedido_invalido", "Pedido")

    def test_validado_del_llm_no_acredita_el_pedido(self):
        resultado = self.validar(brain_madres(), pedido(kilos=100))
        self.assertFalse(resultado["ok"])
        self.assertEqual(self.agent.chatGPTResponse["ModelParms"]["Validado"], "Si")
        self.assert_intacto()

    def test_lista_de_un_elemento_devuelve_un_pedido(self):
        resultado = self.validar(brain_madres(), [pedido()])
        self.assertTrue(resultado["ok"])
        self.assertIsInstance(resultado["pedido"], dict)
        self.assertEqual(resultado["pedido"]["Granja"], "0001")

    def test_misma_granja_en_la_linea_no_es_mezcla(self):
        datos = pedido()
        datos["Lineas"][0]["Granja"] = "0001"
        resultado = self.validar(brain_madres(), datos)
        self.assertTrue(resultado["ok"])

    def test_coma_decimal_en_kilos(self):
        resultado = self.validar(brain_madres(), pedido(kilos="10000,5"))
        self.assertTrue(resultado["ok"])
        self.assertEqual(resultado["pedido"]["Lineas"][0]["LineasPienso"][0]["Kilos"], 10000.5)


if __name__ == "__main__":
    unittest.main()
