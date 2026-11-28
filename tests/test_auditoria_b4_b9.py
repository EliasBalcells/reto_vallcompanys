"""Hallazgos B4 a B9 de la auditoría de pedidos (B7 ya está en el PR 21).

- B4: con varios lotes activos nunca salía el mensaje informativo de la granja.
- B5: un pedido partido podía mandar a un silo más kilos de los que admite, el mismo día.
- B6: el reparto a partes iguales rechazaba pedidos válidos y generaba kilos con decimales.
- B8: mensajes y sugerencias imprecisos.
- B9: al confirmar un pedido partido, el LLM podía devolver solo la primera entrega.

Ejecutar: python3 -m unittest tests.test_auditoria_b4_b9
"""

import copy
import unittest

from PedidoPienso.PedidoPiensoAgent import PedidoPiensoAgent
from PedidoPienso.test_validate_pedido import lineas, pedido
from tests import test_flujo_pedido as flujo
from tests.test_datos_reales import brain_real, validar
from tests.test_flujo_pedido import FakeBrain, llm, pedido as pedido_flujo, turno


def kilos_de(parte):
    return [r["Kilos"] for linea in parte["Lineas"] for r in linea["LineasPienso"]]


class ReparteEnKilosEnterosTest(unittest.TestCase):
    """B6: el reparto es en kilos enteros y el programa se mira sobre el total."""

    def test_27001_kg_no_genera_decimales(self):
        lineas_ped = [{"Pienso": "CC-31", "LineasPienso": [{"Kilos": "27001", "Silo": "1"}]}]
        r = turno(FakeBrain(), None, "x", llm("PP_CONFIRM", pedido_flujo("0009", lineas_ped)))
        partes = r["agent_state"]["ModelParms"]["Pedido"]
        self.assertEqual(len(partes), 2)
        kilos = [k for parte in partes for k in kilos_de(parte)]
        self.assertTrue(all(float(k).is_integer() for k in kilos), kilos)
        self.assertEqual(sum(kilos), 27001)

    def test_dos_piensos_que_cumplen_el_minimo_en_el_total(self):
        # 0005: CC-21 3825 kg + CC-31 24000 kg. El total sí llega al mínimo de la
        # etapa 2 (8625 con Real 4800); repartido a partes iguales, cada entrega
        # llevaba 1912,5 kg de CC-21 y se rechazaba.
        datos = pedido("0005", "03")
        datos["Lineas"] = lineas(("CC-21", [(3825, "1")]), ("CC-31", [(24000, "5")]))
        r = validar(brain_real("0005"), datos)
        self.assertTrue(r["ok"], r["motivo"])
        partes = r["pedido"]
        self.assertEqual(len(partes), 2)
        self.assertEqual(sum(k for parte in partes for k in kilos_de(parte)), 27825)

    def test_0002_cc31_y_cc41(self):
        datos = pedido("0002", "03")
        datos["Lineas"] = lineas(("CC-31", [(6050, "1")]), ("CC-41", [(21000, "2")]))
        r = validar(brain_real("0002", lotes=("02", "03")), datos)
        self.assertTrue(r["ok"], r["motivo"])

    def test_el_minimo_de_etapa_se_sigue_exigiendo_sobre_el_total(self):
        # 3824 kg de CC-21 no llegan al mínimo (faltaría 1 kg): se rechaza aunque se parta.
        datos = pedido("0005", "03")
        datos["Lineas"] = lineas(("CC-21", [(3824, "1")]), ("CC-31", [(24000, "5")]))
        r = validar(brain_real("0005"), datos)
        self.assertEqual(r["codigo"], "etapa_minimo")

    def test_cada_entrega_sigue_entre_5000_y_27000(self):
        datos = pedido("0005", "03")
        datos["Lineas"] = lineas(("CC-21", [(3825, "1")]), ("CC-31", [(24000, "5")]))
        for parte in validar(brain_real("0005"), datos)["pedido"]:
            total = sum(kilos_de(parte))
            self.assertTrue(5000 <= total <= 27000, total)


class SilosCompartidosTest(unittest.TestCase):
    """B5: se avisa cuando varias entregas del mismo día superan la capacidad de un silo."""

    def test_avisa_si_un_silo_recibiria_mas_de_lo_que_admite(self):
        # 0009, silo 6 (16000): 40000 kg de CC-41 en 3 entregas al mismo silo el mismo día.
        brain = brain_real("0009", lotes=("04",))
        lineas_ped = [{"Pienso": "CC-41", "LineasPienso": [{"Kilos": "40000", "Silo": "6"}]}]
        r = turno(brain.api(), None, "x", llm("PP_CONFIRM", pedido_flujo("0009", lineas_ped)))
        self.assertEqual(r["agent_state"]["ModelParms"]["Estado"], "PP_CONFIRM")
        self.assertIn("Ojo", r["reply"])
        self.assertIn("silo 6", r["reply"])
        self.assertIn("16000", r["reply"])
        self.assertIn("mismo día", r["reply"])
        self.assertIn("Ojo", r["voice_reply"])

    def test_no_avisa_si_cada_silo_recibe_lo_que_admite(self):
        # 0009: silos 5 (14000) y 6 (16000), 14000 + 16000 = 30000 kg repartidos a partes iguales.
        brain = brain_real("0009", lotes=("04",))
        lineas_ped = [{"Pienso": "CC-41", "LineasPienso": [{"Kilos": "14000", "Silo": "5"}, {"Kilos": "16000", "Silo": "6"}]}]
        r = turno(brain.api(), None, "x", llm("PP_CONFIRM", pedido_flujo("0009", lineas_ped)))
        self.assertEqual(r["agent_state"]["ModelParms"]["Estado"], "PP_CONFIRM")
        self.assertNotIn("Ojo", r["reply"])


class InfoConVariosLotesTest(unittest.TestCase):
    """B4: el mensaje informativo de la granja sale aunque haya que elegir lote."""

    def setUp(self):
        # La 0004 (MADRES, dos lotes activos) no trae filas de programa en el FakeBrain.
        previas = flujo.PROGRAMS["0004"]["rows"]
        flujo.PROGRAMS["0004"]["rows"] = [{"Granja": "0004", "Pienso": "CC-31", "Silo": 1}]
        self.addCleanup(flujo.PROGRAMS["0004"].__setitem__, "rows", previas)

    def test_madres_con_dos_lotes_da_la_info_y_pregunta_el_lote(self):
        r = turno(FakeBrain(), None, "granja mas pla", llm("PP_CAPTURE", pedido_flujo("mas pla")))
        self.assertIn("Mas Pla es de madres", r["reply"])
        self.assertIn("01", r["reply"])
        self.assertIn("02", r["reply"])

    def test_la_info_no_se_repite_en_el_turno_siguiente(self):
        brain = FakeBrain()
        r1 = turno(brain, None, "granja mas pla", llm("PP_CAPTURE", pedido_flujo("mas pla")))
        pedido_estado = r1["agent_state"]["ModelParms"]["Pedido"][0]
        r2 = turno(brain, r1["agent_state"], "el lote uno", llm("PP_CAPTURE", pedido_estado))
        self.assertNotIn("es de madres", r2["reply"])

    def test_si_la_granja_no_es_vigente_no_hay_info(self):
        r = turno(FakeBrain(), None, "can roig", llm("PP_CAPTURE", pedido_flujo("can roig")))
        self.assertIn("no está vigente", r["reply"])
        self.assertNotIn("va por la etapa", r["reply"])


class MensajesMasPrecisosTest(unittest.TestCase):
    """B8: mensajes y sugerencias que decían menos de lo que el código sabe."""

    def agente(self, brain):
        agente = PedidoPiensoAgent({}, brain.api())
        agente._nombres_granja = {}  # lo rellena validateResponse en el flujo real
        return agente

    def test_el_mensaje_de_granja_dice_hasta_cuanto_admite(self):
        # 0001 solo tiene 2900 kg previstos, pero admite hasta 5900 (máximo de la etapa).
        brain = brain_real("0005")
        brain.programs["0005"]["rows"][1]["Real"] = 9100.0  # etapa 2 como la 0001
        brain.programs["0005"]["rows"][1]["Prevista"] = 12000.0
        texto, _ = self.agente(brain)._mensaje_info_granja("0005")
        self.assertIn("Quedan 2900 kg previstos.", texto)
        self.assertIn("Admite hasta 5900 kg.", texto)

    def test_si_sobra_pendiente_no_se_alarga_el_mensaje(self):
        texto, _ = self.agente(brain_real("0005"))._mensaje_info_granja("0005")
        self.assertIn("Quedan 6700 kg previstos.", texto)
        self.assertNotIn("Admite hasta", texto)

    def test_etapa_por_encima_de_lo_previsto(self):
        texto, voz = self.agente(brain_real("0009", lotes=("04",)))._mensaje_info_granja("0009")
        self.assertIn("Ya ha pasado lo previsto", texto)
        self.assertNotIn("Quedan 0 kg", texto)

    def test_no_dice_corrige_los_kilos_si_no_hay_kilos_que_corregir(self):
        # 0009, etapa 3: solo admite 2000 kg más (menos del mínimo de 5000).
        r = validar(brain_real("0009", lotes=("04",)), pedido("0009", "04", "CC-31", 6000, "1"))
        self.assertEqual(r["codigo"], "etapa_maximo")
        self.assertIn("Quedan 2000 kg", r["motivo"])
        self.assertNotIn("corrige los kilos", r["motivo"])
        self.assertIn("etapa 4", r["motivo"])

    def test_el_maximo_de_la_ultima_etapa_dice_cuanto_queda(self):
        # 0004 está en la etapa 4: máximo 51000 con Real 17600.
        r = validar(brain_real("0004", lotes=("03",)), pedido("0004", "03", "CC-41", 40000, "4"))
        self.assertEqual(r["codigo"], "etapa_maximo")
        self.assertIn("Quedan 33400 kg", r["motivo"])

    def test_la_voz_de_la_confirmacion_usa_el_nombre_de_la_granja(self):
        lineas_ped = [{"Pienso": "CC-31", "LineasPienso": [{"Kilos": "6000", "Silo": "1"}]}]
        r = turno(FakeBrain(), None, "x", llm("PP_CONFIRM", pedido_flujo("0009", lineas_ped)))
        self.assertIn("Los Olivos", r["voice_reply"])
        self.assertIn("Granja 0009 Los Olivos", r["reply"])

    def test_el_programa_de_una_granja_no_vigente_lo_dice(self):
        flujo.PROGRAMS["0012"] = {"program_type": "ENGORDE", "farm": "0012", "rows": [
            {"Granja": "0012", "Pienso": "CC-31", "Descripcion": "Crecimiento", "Etapa": 3,
             "Prevista": 25000, "Real": 5000, "DesvioInf": 25, "Desvio": 40}]}
        self.addCleanup(flujo.PROGRAMS.pop, "0012", None)
        r = turno(FakeBrain(), None, "qué toca en can roig", llm("PP_INFO_PROGRAM", pedido_flujo("can roig")))
        self.assertIn("no está vigente", r["reply"])


class ConfirmarUnPedidoPartidoTest(unittest.TestCase):
    """B9: si el LLM devuelve solo la primera entrega al confirmar, se crean todas."""

    def test_el_llm_devuelve_solo_la_primera_entrega(self):
        brain = FakeBrain()
        lineas_ped = [{"Pienso": "CC-31", "LineasPienso": [{"Kilos": "30000", "Silo": "1"}]}]
        r1 = turno(brain, None, "x", llm("PP_CONFIRM", pedido_flujo("0009", lineas_ped)))
        partes = r1["agent_state"]["ModelParms"]["Pedido"]
        self.assertEqual(len(partes), 2)
        respuesta = llm("PP_CREATE", copy.deepcopy(partes[0]))  # solo la primera
        r2 = turno(brain, r1["agent_state"], "sí", respuesta)
        self.assertEqual(len(brain.creados), 2)
        total = sum(linea["kilos"] for creado in brain.creados for linea in creado["lines"])
        self.assertEqual(total, 30000)
        self.assertIn("Creados 2 pedidos", r2["voice_reply"])

    def test_si_el_usuario_corrige_en_vez_de_confirmar_no_se_toca_la_lista(self):
        brain = FakeBrain()
        lineas_ped = [{"Pienso": "CC-31", "LineasPienso": [{"Kilos": "30000", "Silo": "1"}]}]
        r1 = turno(brain, None, "x", llm("PP_CONFIRM", pedido_flujo("0009", lineas_ped)))
        corregido = [{"Pienso": "CC-31", "LineasPienso": [{"Kilos": "9000", "Silo": "1"}]}]
        turno(brain, r1["agent_state"], "mejor 9000", llm("PP_CAPTURE", pedido_flujo("0009", corregido)))
        self.assertEqual(brain.creados, [])

    def test_el_prompt_explica_la_lista_de_pedidos(self):
        from PedidoPienso.PedidoPiensoPrompt import PedidoPiensoPrompt
        self.assertIn("varios pedidos", PedidoPiensoPrompt)


if __name__ == "__main__":
    unittest.main()
