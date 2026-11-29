"""Diverting PedidoPienso phrases that reach Recordatorios: python3 -m unittest tests.test_desvio"""

import unittest

from PedidoPienso.desvio import desviar_a_pedido_pienso


def resolver(payload):
    return {"reply": "respuesta de PedidoPienso", "agent_state": {"ModelName": "PedidoPienso"},
            "agente": payload["selected_agent"], "previo": payload["previous_state"]}


def desviar(texto, previo=None):
    payload = {"user_text": texto, "selected_agent": "Recordatorios", "previous_state": previo}
    return desviar_a_pedido_pienso(payload, texto, resolver, lambda: {})


class DesvioTest(unittest.TestCase):
    def test_alertas_y_recomendaciones_se_desvian_y_cierran_la_conversacion(self):
        previo = {"ModelName": "Recordatorios", "ModelParms": {"Estado": "REM_WAITING_REQUEST"}}
        for frase in ("¿qué alertas hay?", "¿qué me recomiendas?", "¿quién está en los almendros?", "avisa a Marta de que revise el silo"):
            r = desviar(frase, previo)
            self.assertEqual(r["agente"], "PedidoPienso", frase)
            self.assertTrue(r["delete_conversation"], frase)
            self.assertEqual(r["agent_state"], previo, frase)
            self.assertIsNone(r["previo"], frase)  # PedidoPienso starts fresh

    def test_avisos_y_recordatorios_normales_se_quedan_en_recordatorios(self):
        for frase in ("avísame mañana a las 9", "¿qué avisos tengo programados?", "pon una alarma a las 8"):
            self.assertIsNone(desviar(frase), frase)

    def test_no_interrumpe_un_recordatorio_a_medias(self):
        previo = {"ModelName": "Recordatorios", "ModelParms": {"Estado": "REM_CAPTURE"}}
        self.assertIsNone(desviar("¿qué alertas hay?", previo))


if __name__ == "__main__":
    unittest.main()
