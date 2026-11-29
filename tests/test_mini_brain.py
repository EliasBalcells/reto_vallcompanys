"""Mini-Brain (watch endpoints without Brain): python3 -m unittest tests.test_mini_brain"""

import os
import tempfile
import unittest
from datetime import datetime, timedelta
from unittest import mock

from flask import Flask

from brain_local import servicios
from mini_brain import crear_blueprint, enrutado, voz

DEVICE = "raton13"


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {"BRAIN_LOCAL_DB": os.path.join(self.dir.name, "b")})
        self.env.start()
        enrutado.olvidar()
        self.llamadas = []
        app = Flask(__name__)
        app.register_blueprint(crear_blueprint(self.agente_falso, DEVICE))
        self.client = app.test_client()

    def tearDown(self):
        enrutado.olvidar()
        self.env.stop()
        self.dir.cleanup()

    def agente_falso(self, payload):
        self.llamadas.append(payload)
        cerrar = payload["user_text"] == "sí"
        return {"reply": "vale " + payload["selected_agent"], "delete_conversation": cerrar,
                "agent_state": {"turno": len(self.llamadas)}}

    def ask(self, texto):
        return self.client.post("/ask", json={"text": texto}, headers={"X-Device-Id": DEVICE}).get_json()


class AskTest(Base):
    def test_responde_reply_y_user_text(self):
        self.assertEqual(self.ask("quiero pienso"), {"reply": "vale PedidoPienso", "user_text": "quiero pienso"})

    def test_frase_de_recordatorio_va_a_recordatorios(self):
        self.assertEqual(self.ask("Recuérdame mañana llamar al veterinario")["reply"], "vale Recordatorios")

    def test_la_conversacion_abierta_mantiene_agente_y_estado(self):
        self.ask("avísame a las diez")
        self.ask("quiero pienso")  # sigue en Recordatorios: la conversación no se ha cerrado
        self.assertEqual(self.llamadas[1]["selected_agent"], "Recordatorios")
        self.assertEqual(self.llamadas[1]["previous_state"], {"turno": 1})

    def test_al_cerrar_la_conversacion_se_vuelve_a_elegir_agente(self):
        self.ask("avísame a las diez")
        self.ask("sí")
        self.ask("quiero pienso")
        self.assertEqual(self.llamadas[2]["selected_agent"], "PedidoPienso")
        self.assertIsNone(self.llamadas[2]["previous_state"])

    def test_texto_vacio_pide_repetir(self):
        self.assertIn("repetir", self.ask("  ")["reply"])
        self.assertEqual(self.llamadas, [])

    def test_respuesta_larga_se_recorta_para_el_reloj(self):
        app = Flask(__name__)
        app.register_blueprint(crear_blueprint(lambda p: {"reply": "x" * 5000}, DEVICE))
        r = app.test_client().post("/ask", json={"text": "hola"}).get_json()
        self.assertLessEqual(len(r["reply"]), 1200)


class CorreccionVozTest(unittest.TestCase):
    def test_siglo_se_corrige_a_silo(self):
        self.assertEqual(voz.corregir("8.000 kilos en el siglo I."), "8.000 kilos en el silo 1.")
        self.assertEqual(voz.corregir("en el siglo dos"), "en el silo dos")

    def test_respuesta_en_utf8_sin_escapes(self):
        app = Flask(__name__)
        app.register_blueprint(crear_blueprint(lambda p: {"reply": "Estás en Los Almendros"}, DEVICE))
        self.assertIn("Estás".encode("utf-8"), app.test_client().post("/ask", json={"text": "hola"}).data)


class RecordatoriosRelojTest(Base):
    def crear(self, minutos):
        api = servicios.crear_api_recordatorios(DEVICE)
        cuando = (datetime.now() + timedelta(minutes=minutos)).isoformat(timespec="seconds")
        return api["create_reminder"]("Revisar silo 2", cuando)["reminder"]["reminder_id"]

    def pendiente(self):
        return self.client.get("/watch/reminders/pending?device_id=" + DEVICE).get_json()

    def test_solo_devuelve_los_vencidos(self):
        self.crear(+30)
        self.assertFalse(self.pendiente()["has_reminder"])
        rid = self.crear(-1)
        r = self.pendiente()
        self.assertTrue(r["has_reminder"])
        self.assertEqual((r["reminder"]["reminder_id"], r["reminder"]["text"]), (rid, "Revisar silo 2"))

    def test_mostrado_sigue_pendiente_y_descartado_desaparece(self):
        rid = self.crear(-1)
        self.client.post("/watch/reminders/shown", json={"device_id": DEVICE, "reminder_id": rid})
        self.assertIsNotNone(self.pendiente()["reminder"]["shown_at"])
        r = self.client.post("/watch/reminders/dismiss", json={"device_id": DEVICE, "reminder_id": rid}).get_json()
        self.assertTrue(r["ok"])
        self.assertFalse(self.pendiente()["has_reminder"])

    def test_id_invalido_no_rompe(self):
        r = self.client.post("/watch/reminders/dismiss", json={"device_id": DEVICE, "reminder_id": "abc"}).get_json()
        self.assertFalse(r["ok"])


if __name__ == "__main__":
    unittest.main()
