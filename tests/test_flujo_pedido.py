"""Tests del flujo de PedidoPienso sin LLM ni Brain reales.

Ejecutar: python3 -m unittest tests.test_flujo_pedido
"""

import copy
import unittest

from PedidoPienso.PedidoPiensoAgent import PedidoPiensoAgent


FARMS = [
    {"Granja": "0009", "Nombre": "Los Olivos", "TipoGranja": "ENGORDE", "Localidad": "Lleida", "Vigente": True},
    {"Granja": "0004", "Nombre": "Mas Pla", "TipoGranja": "MADRES", "Localidad": "Tarrega", "Vigente": True},
    {"Granja": "0012", "Nombre": "Can Roig", "TipoGranja": "ENGORDE", "Localidad": "Mollerussa", "Vigente": False},
]
PIENSOS = [
    {"Pienso": "CC-31", "Descripcion": "Crecimiento engorde", "Principal": True, "Medicado": False, "Etapa": 3},
    {"Pienso": "CC-32", "Descripcion": "Acabado engorde", "Principal": True, "Medicado": False, "Etapa": 4},
    {"Pienso": "CL-02", "Descripcion": "Lechones", "Principal": True, "Medicado": False, "Etapa": 1},
]
SILOS = {"0009": [{"Granja": "0009", "Silo": 1, "Capacidad": 15000}, {"Granja": "0009", "Silo": 2, "Capacidad": 10000}],
         "0004": [{"Granja": "0004", "Silo": 1, "Capacidad": 15000}]}
LOTS = {"0009": [{"Granja": "0009", "Lote": "03", "Estado": True}],
        "0004": [{"Granja": "0004", "Lote": "01", "Estado": True}, {"Granja": "0004", "Lote": "02", "Estado": True}]}


PROGRAMS = {
    "0009": {"program_type": "ENGORDE", "farm": "0009", "rows": [
        {"Granja": "0009", "Pienso": "CC-31", "Descripcion": "Crecimiento", "Etapa": 3,
         "Prevista": 25000, "Real": 5000, "DesvioInf": 25, "Desvio": 40},
        {"Granja": "0009", "Pienso": "CC-32", "Descripcion": "Acabado", "Etapa": 4,
         "Prevista": 25000, "Real": 0, "DesvioInf": 25, "Desvio": 40},
    ]},
    "0004": {"program_type": "MADRES", "farm": "0004", "rows": []},
}


def _get_farm(codigo):
    for f in FARMS:
        if f["Granja"] == codigo:
            return {"farm": f}
    raise RuntimeError("404")


class FakeBrain(dict):
    def __init__(self):
        super().__init__(
            get_farm=_get_farm,
            get_farm_program=lambda g: {"program": PROGRAMS[g]},
            get_farms=lambda vigente_only=True: {"farms": FARMS},
            get_piensos=lambda: {"piensos": PIENSOS},
            get_farm_silos=lambda g: {"silos": SILOS.get(g, [])},
            get_farm_lots=lambda g: {"lots": LOTS.get(g, [])},
            create_pedido=self._create,
        )
        self.creados = []

    def _create(self, **kwargs):
        self.creados.append(kwargs)
        total = sum(l["kilos"] for l in kwargs["lines"])
        return {"pedido": {"pedido_id": 123, "kilos_totales": float(total)}}


def llm(estado, pedido=None, msg=""):
    return {
        "ModelName": "PedidoPienso",
        "ModelParms": {"Pedido": [pedido] if pedido else [], "Estado": estado, "Validado": "No"},
        "Message_text": msg,
        "Message_voice": msg,
    }


def pedido(granja="", lineas=None, lote="", fecha=""):
    return {"Granja": granja, "FechaPedido": fecha, "LoteGranja": lote,
            "Lineas": lineas or [], "Observaciones": ""}


def turno(brain, prev_state, user_text, llm_response):
    agent = PedidoPiensoAgent({"user_text": user_text, "previous_state": prev_state}, brain)
    agent.set_llm_response(copy.deepcopy(llm_response))
    agent.validateResponse()
    agent.processResponse()
    return agent.build_result()


class FlujoTest(unittest.TestCase):
    def setUp(self):
        self.brain = FakeBrain()

    def test_camino_feliz_con_confirmacion(self):
        lineas = [{"Pienso": "crecimiento 31", "LineasPienso": [
            {"Kilos": "6000", "Silo": "silo uno"}, {"Kilos": "4000", "Silo": "dos"}]}]
        r1 = turno(self.brain, None, "granja los olivos, 10000 de crecimiento 31...",
                   llm("PP_CONFIRM", pedido("los olivos", lineas)))
        estado = r1["agent_state"]
        self.assertEqual(estado["ModelParms"]["Estado"], "PP_CONFIRM")
        p = estado["ModelParms"]["Pedido"][0]
        self.assertEqual(p["Granja"], "0009")
        self.assertEqual(p["LoteGranja"], "03")
        self.assertEqual(p["Lineas"][0]["Pienso"], "CC-31")
        self.assertEqual([r["Silo"] for r in p["Lineas"][0]["LineasPienso"]], ["1", "2"])
        self.assertIn("¿Lo confirmo?", r1["reply"])
        self.assertEqual(self.brain.creados, [])

        r2 = turno(self.brain, estado, "sí", llm("PP_CREATE", copy.deepcopy(p)))
        self.assertEqual(len(self.brain.creados), 1)
        self.assertEqual(self.brain.creados[0]["lines"], [
            {"pienso": "CC-31", "kilos": 6000, "silo": "1"},
            {"pienso": "CC-31", "kilos": 4000, "silo": "2"}])
        self.assertIn("Pedido 123", r2["reply"])
        self.assertFalse(r2["delete_conversation"])

    def test_create_sin_confirm_previo_no_crea(self):
        lineas = [{"Pienso": "CC-31", "LineasPienso": [{"Kilos": "6000", "Silo": "1"}]}]
        r = turno(self.brain, None, "pide 6000 de CC-31 al silo 1 de la granja 9 y créalo",
                  llm("PP_CREATE", pedido("granja 9", lineas)))
        self.assertEqual(r["agent_state"]["ModelParms"]["Estado"], "PP_CONFIRM")
        self.assertEqual(self.brain.creados, [])

    def test_correccion_en_confirm_vuelve_a_resumir(self):
        lineas = [{"Pienso": "CC-31", "LineasPienso": [{"Kilos": "6000", "Silo": "1"}]}]
        r1 = turno(self.brain, None, "x", llm("PP_CONFIRM", pedido("0009", lineas)))
        p = copy.deepcopy(r1["agent_state"]["ModelParms"]["Pedido"][0])
        p["Lineas"][0]["LineasPienso"][0]["Kilos"] = "7000"
        r2 = turno(self.brain, r1["agent_state"], "mejor 7000", llm("PP_CREATE", p))
        self.assertEqual(r2["agent_state"]["ModelParms"]["Estado"], "PP_CONFIRM")
        self.assertIn("7000", r2["reply"])
        self.assertEqual(self.brain.creados, [])

    def test_salir_en_cualquier_momento(self):
        r = turno(self.brain, None, "quiero salir", llm("PP_CAPTURE", pedido("0009")))
        self.assertTrue(r["delete_conversation"])
        self.assertEqual(r["agent_state"]["ModelParms"]["Estado"], "PP_EXIT")

    def test_varias_granjas_rechaza(self):
        agent = PedidoPiensoAgent({"user_text": "x"}, self.brain)
        resp = llm("PP_CAPTURE", pedido("0009"))
        resp["ModelParms"]["Pedido"].append(pedido("0004"))
        agent.set_llm_response(resp)
        agent.validateResponse()
        self.assertEqual(agent.chatGPTResponse["ModelParms"]["Estado"], "PP_CAPTURE")
        self.assertIn("una granja", agent.chatGPTResponse["Message_text"])

    def test_varios_lotes_pregunta(self):
        r = turno(self.brain, None, "granja mas pla", llm("PP_CAPTURE", pedido("mas pla")))
        self.assertEqual(r["agent_state"]["ModelParms"]["Estado"], "PP_CAPTURE")
        self.assertIn("01", r["reply"])
        self.assertIn("02", r["reply"])
        self.assertEqual(r["agent_state"]["ModelParms"]["Pedido"][0]["LoteGranja"], "")

    def test_granja_no_vigente_rechaza_sin_crear(self):
        lineas = [{"Pienso": "CC-31", "LineasPienso": [{"Kilos": "6000", "Silo": "1"}]}]
        r = turno(self.brain, None, "x", llm("PP_CONFIRM", pedido("can roig", lineas)))
        self.assertEqual(r["agent_state"]["ModelParms"]["Estado"], "PP_CAPTURE")
        self.assertIn("no está vigente", r["reply"])
        self.assertEqual(self.brain.creados, [])

    def test_info_granja_engorde_al_validarla(self):
        r1 = turno(self.brain, None, "granja los olivos", llm("PP_CAPTURE", pedido("los olivos"), "¿Qué pienso?"))
        self.assertTrue(r1["reply"].startswith("Los Olivos va por la etapa 3 (CC-31). Quedan 20000 kg previstos."))
        self.assertIn("¿Qué pienso?", r1["reply"])
        # El turno siguiente, con la misma granja, ya no lo repite.
        p = r1["agent_state"]["ModelParms"]["Pedido"][0]
        r2 = turno(self.brain, r1["agent_state"], "crecimiento", llm("PP_CAPTURE", p, "¿Cuántos kilos?"))
        self.assertNotIn("etapa", r2["reply"])

    def test_info_granja_no_se_muestra_si_hay_error(self):
        r = turno(self.brain, None, "x", llm("PP_CAPTURE", pedido("can roig")))
        self.assertNotIn("etapa", r["reply"])
        self.assertIn("no está vigente", r["reply"])

    def test_sugiere_pienso_valido_si_no_toca(self):
        lineas = [{"Pienso": "CL-02", "LineasPienso": [{"Kilos": "6000", "Silo": "1"}]}]
        r = turno(self.brain, None, "x", llm("PP_CONFIRM", pedido("0009", lineas)))
        self.assertEqual(r["agent_state"]["ModelParms"]["Estado"], "PP_CAPTURE")
        self.assertIn("no está disponible en la granja-etapa actual", r["reply"])
        self.assertIn("Puedes pedir CC-31 (hasta 27000 kg).", r["reply"])
        # No se cambia el pienso por el usuario.
        self.assertEqual(r["agent_state"]["ModelParms"]["Pedido"][0]["Lineas"][0]["Pienso"], "CL-02")
        self.assertEqual(self.brain.creados, [])

    def test_sugiere_kilos_que_faltan(self):
        lineas = [{"Pienso": "CC-31", "LineasPienso": [{"Kilos": "3000", "Silo": "1"}]}]
        r = turno(self.brain, None, "x", llm("PP_CONFIRM", pedido("0009", lineas)))
        self.assertIn("Añade al menos 2000 kg.", r["reply"])

    def test_sugiere_capacidad_de_silos(self):
        lineas = [{"Pienso": "CC-31", "LineasPienso": [{"Kilos": "12000", "Silo": "2"}]}]
        r = turno(self.brain, None, "x", llm("PP_CONFIRM", pedido("0009", lineas)))
        self.assertIn("admite 10000 kg y el pedido lleva 12000. El resto puede ir al silo 1 (15000 kg libres).", r["reply"])
        self.assertEqual(self.brain.creados, [])

    def test_granja_desconocida_pide_aclaracion(self):
        r = turno(self.brain, None, "granja la luna", llm("PP_CAPTURE", pedido("la luna")))
        self.assertIn("No encuentro la granja", r["reply"])

    def test_silo_de_otra_granja(self):
        lineas = [{"Pienso": "CC-31", "LineasPienso": [{"Kilos": "6000", "Silo": "7"}]}]
        r = turno(self.brain, None, "x", llm("PP_CONFIRM", pedido("0009", lineas)))
        self.assertEqual(r["agent_state"]["ModelParms"]["Estado"], "PP_CAPTURE")
        self.assertIn("no es de esta granja", r["reply"])

    def test_menos_de_5000_no_confirma(self):
        lineas = [{"Pienso": "CC-31", "LineasPienso": [{"Kilos": "3000", "Silo": "1"}]}]
        r = turno(self.brain, None, "x", llm("PP_CONFIRM", pedido("0009", lineas)))
        self.assertEqual(r["agent_state"]["ModelParms"]["Estado"], "PP_CAPTURE")
        self.assertIn("5000", r["reply"])

    def test_brain_caido_en_el_matching_no_revienta(self):
        def boom(*args, **kwargs):
            raise RuntimeError("Brain 502")

        for nombre in ("get_farms", "get_piensos", "get_farm_silos"):
            brain = FakeBrain()
            brain[nombre] = boom
            lineas = [{"Pienso": "crecimiento", "LineasPienso": [{"Kilos": "6000", "Silo": "1"}]}]
            r = turno(brain, None, "x", llm("PP_CONFIRM", pedido("0009", lineas)))
            self.assertEqual(r["agent_state"]["ModelParms"]["Estado"], "PP_CAPTURE", nombre)
            self.assertIn("No he podido", r["reply"], nombre)
            self.assertEqual(brain.creados, [], nombre)

    def test_cancelar_una_linea_no_cierra_el_agente(self):
        lineas = [{"Pienso": "CC-31", "LineasPienso": [{"Kilos": "6000", "Silo": "1"}]}]
        for texto in ("cancela esa línea", "cancela el pienso", "no quiero salir todavía"):
            r = turno(self.brain, None, texto, llm("PP_CAPTURE", pedido("0009", lineas)))
            self.assertFalse(r["delete_conversation"], texto)
            self.assertNotEqual(r["agent_state"]["ModelParms"]["Estado"], "PP_EXIT", texto)

    def test_cancelar_el_pedido_entero_sale(self):
        for texto in ("cancelar", "cancela", "cancela el pedido", "cancela todo", "salir"):
            r = turno(self.brain, None, texto, llm("PP_CAPTURE", pedido("0009")))
            self.assertTrue(r["delete_conversation"], texto)

    def test_respuesta_llm_rota_no_rompe(self):
        agent = PedidoPiensoAgent({"user_text": "hola"}, self.brain)
        agent.set_llm_response({"foo": "bar"})
        agent.validateResponse()
        agent.processResponse()
        self.assertIn("repetirlo", agent.build_result()["reply"])


if __name__ == "__main__":
    unittest.main()


class ConsultasTest(unittest.TestCase):
    def setUp(self):
        self.brain = FakeBrain()

    def test_lista_granjas_vigentes(self):
        r = turno(self.brain, None, "qué granjas hay", llm("PP_INFO_FARMS"))
        self.assertIn("Hay 2 granjas vigentes: 0009 Los Olivos, 0004 Mas Pla.", r["reply"])
        self.assertFalse(r["delete_conversation"])

    def test_datos_de_una_granja_no_vigente(self):
        r = turno(self.brain, None, "la granja can roig está vigente?", llm("PP_INFO_FARMS", pedido("can roig")))
        self.assertIn("0012 Can Roig: engorde, Mollerussa, no vigente.", r["reply"])

    def test_silos_sin_tocar_el_pedido_en_curso(self):
        lineas = [{"Pienso": "CC-31", "LineasPienso": [{"Kilos": "6000", "Silo": "1"}]}]
        r1 = turno(self.brain, None, "x", llm("PP_CAPTURE", pedido("0009", lineas[:0])))
        r2 = turno(self.brain, r1["agent_state"], "qué silos tiene mas pla",
                   llm("PP_INFO_SILOS", pedido("mas pla")))
        self.assertIn("Mas Pla tiene 1 silo: 1 (15000 kg).", r2["reply"])
        self.assertIn("¿Seguimos con el pedido?", r2["reply"])
        self.assertEqual(r2["agent_state"]["ModelParms"]["Pedido"][0]["Granja"], "0009")
        self.assertEqual(r2["agent_state"]["ModelParms"]["Estado"], "PP_CAPTURE")

    def test_programa_engorde_con_lo_que_se_puede_pedir(self):
        r = turno(self.brain, None, "qué toca en los olivos", llm("PP_INFO_PROGRAM", pedido("los olivos")))
        self.assertIn("Los Olivos va por la etapa 3 (CC-31).", r["reply"])
        self.assertIn("Puedes pedir CC-31", r["reply"])

    def test_consulta_sin_granja_la_pide(self):
        r = turno(self.brain, None, "qué silos hay", llm("PP_INFO_SILOS"))
        self.assertEqual(r["reply"], "¿De qué granja?")

    def test_consulta_en_confirm_mantiene_la_confirmacion(self):
        lineas = [{"Pienso": "CC-31", "LineasPienso": [{"Kilos": "6000", "Silo": "1"}]}]
        r1 = turno(self.brain, None, "x", llm("PP_CONFIRM", pedido("0009", lineas)))
        p = copy.deepcopy(r1["agent_state"]["ModelParms"]["Pedido"][0])
        r2 = turno(self.brain, r1["agent_state"], "repíteme el pedido", llm("PP_INFO_PEDIDO", p))
        self.assertIn("Pedido listo para confirmar para la granja 0009: CC-31 6000 kg silo 1.", r2["reply"])
        self.assertEqual(r2["agent_state"]["ModelParms"]["Estado"], "PP_CONFIRM")
        self.assertEqual(r2["agent_state"]["ModelParms"]["Validado"], "Si")
        self.assertEqual(self.brain.creados, [])
        turno(self.brain, r2["agent_state"], "sí", llm("PP_CREATE", copy.deepcopy(p)))
        self.assertEqual(len(self.brain.creados), 1)

    def test_info_pedido_vacio(self):
        r = turno(self.brain, None, "qué llevo", llm("PP_INFO_PEDIDO"))
        self.assertIn("No hay ningún pedido en curso.", r["reply"])


class ResumenDivisionTest(unittest.TestCase):
    def _pedido(self, lineas):
        return {"Granja": "0001", "FechaPedido": "20261130", "LoteGranja": "03",
                "Lineas": lineas, "Observaciones": ""}

    def test_pedidos_iguales_en_una_frase(self):
        mitad = [{"Pienso": "CC-21", "LineasPienso": [{"Kilos": 1500, "Silo": "1"}]},
                 {"Pienso": "CC-31", "LineasPienso": [{"Kilos": 4500, "Silo": "1"}, {"Kilos": 4500, "Silo": "2"},
                                                      {"Kilos": 5000, "Silo": "3"}]}]
        agent = PedidoPiensoAgent({"user_text": "x"}, FakeBrain())
        texto, voz = agent._resumen_pedidos([self._pedido(mitad), self._pedido(copy.deepcopy(mitad))])
        self.assertEqual(
            texto,
            "Granja 0001, entrega 30/11. Lo parto en 2 pedidos iguales de 15500 kg: "
            "CC-21 1500 kg silo 1; CC-31 14000 kg silos 1, 2 y 3. Total 31000 kg. ¿Lo confirmo?",
        )
        self.assertIn("2 pedidos", voz)

    def test_pedidos_distintos_numerados(self):
        a = [{"Pienso": "CC-31", "LineasPienso": [{"Kilos": 20000, "Silo": "1"}]}]
        b = [{"Pienso": "CC-31", "LineasPienso": [{"Kilos": 8000, "Silo": "2"}]}]
        agent = PedidoPiensoAgent({"user_text": "x"}, FakeBrain())
        texto, _ = agent._resumen_pedidos([self._pedido(a), self._pedido(b)])
        self.assertIn("1) CC-31 20000 kg silo 1 (20000 kg). 2) CC-31 8000 kg silo 2 (8000 kg).", texto)
        self.assertIn("Total 28000 kg.", texto)


class QuiereSalirTest(unittest.TestCase):
    def test_frases(self):
        from PedidoPienso.PedidoPiensoAgent import quiere_salir
        salen = ["salir", "quiero salir", "cancela", "cancelar el pedido", "quiero cancelar el pedido",
                 "cancélalo todo", "termina", "adiós", "cancela por favor"]
        no_salen = ["cancela esa línea", "cancela el CC-31", "no quiero salir", "quita el silo 2",
                    "cancela la línea del silo 3"]
        for frase in salen:
            self.assertTrue(quiere_salir(frase), frase)
        for frase in no_salen:
            self.assertFalse(quiere_salir(frase), frase)
