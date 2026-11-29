"""Mensajes a otros trabajadores (simulado): python3 -m unittest tests.test_mensajes"""

import os
import tempfile
import unittest
from datetime import datetime
from unittest import mock

from brain_local import db
from PedidoPienso import mensajes, presencia
from PedidoPienso.PedidoPiensoAgent import pide_mensaje
from tests.test_flujo_pedido import llm, pedido, turno

MANANA = datetime(2026, 11, 28, 10, 0)
TARDE = datetime(2026, 11, 28, 16, 0)
NOCHE = datetime(2026, 11, 28, 3, 0)


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {
            "BRAIN_LOCAL_DB": os.path.join(self.dir.name, "b"), "PROGRAMADOS_DB": os.path.join(self.dir.name, "p"),
            "DASHBOARD_DB": os.path.join(self.dir.name, "d"),
        })
        self.env.start()
        self.api = db.api()
        self.farms = self.api["get_farms"]()["farms"]

    def tearDown(self):
        self.env.stop()
        self.dir.cleanup()

    def persona(self, granja, puesto):
        return next(e for e in mensajes._empleados(self.farms) if e["granja_base"] == granja and e["puesto"] == puesto)


class LogicaTest(Base):
    def test_a_quien_esta_presente_se_le_entrega_al_momento(self):
        resp = self.persona("0001", "Responsable de granja")
        dest, aclaracion = mensajes.destinatarios(self.farms, resp["nombre"].split()[0], ahora=MANANA)
        self.assertIsNone(aclaracion)
        enviado = mensajes.enviar(self.farms, dest, "revisa el silo 2", ahora=MANANA)[0]
        self.assertEqual(enviado["estado"], "entregado")

    def test_la_version_cambia_al_enviar(self):
        antes = mensajes.version()
        resp = self.persona("0001", "Responsable de granja")
        mensajes.enviar(self.farms, [resp], "revisa el silo 2", ahora=MANANA)
        self.assertNotEqual(antes, mensajes.version())

    def test_si_no_ha_fichado_se_entrega_al_fichar(self):
        tarde = self.persona("0001", "Turno de tarde")
        dest, _ = mensajes.destinatarios(self.farms, tarde["nombre"], ahora=MANANA)
        self.assertEqual(mensajes.enviar(self.farms, dest, "trae guantes", ahora=MANANA)[0]["estado"], "pendiente")
        m = mensajes.listar(self.farms, ahora=TARDE)[0]
        self.assertEqual((m["estado"], m["via"]), ("entregado", "al fichar"))
        self.assertGreater(m["entregado"], "2026-11-28 14:00")

    def test_al_que_este_y_si_no_hay_nadie_al_responsable(self):
        dest, _ = mensajes.destinatarios(self.farms, rol="presente", granja="0003", ahora=NOCHE)
        self.assertEqual([d["puesto"] for d in dest], ["Turno de noche (partos)"])
        dest, _ = mensajes.destinatarios(self.farms, rol="presente", granja="0001", ahora=NOCHE)
        self.assertEqual([d["puesto"] for d in dest], ["Responsable de granja"])

    def test_veterinario_y_nombres(self):
        dest, _ = mensajes.destinatarios(self.farms, "al veterinario", ahora=MANANA)
        self.assertIn("veterinario", dest[0]["puesto"].lower())
        self.assertEqual(len(mensajes.buscar_persona("la doctora Llorens", self.farms)), 1)
        _, aclaracion = mensajes.destinatarios(self.farms, "Pepito Grillo", ahora=MANANA)
        self.assertIn("No encuentro", aclaracion)

    def test_limpiar_texto(self):
        self.assertEqual(mensajes.limpiar_texto("«que revise el silo 2»"), "revise el silo 2")
        self.assertEqual(mensajes.limpiar_texto("de que llega el camión a las 10"), "llega el camión a las 10")


PRESENTES = [{"id": 100, "nombre": "Marta Ribes", "puesto": "Responsable de granja", "granja": "0001",
              "desde": f"{datetime.now():%Y-%m-%d} 07:38:00"}]


def con_mensaje(respuesta, **datos):
    respuesta["ModelParms"]["Mensaje"] = datos
    return respuesta


class AgenteTest(Base):
    def test_enviar_a_quien_esta_presente(self):
        with mock.patch.object(presencia, "presentes", lambda farms, granja=None, ahora=None: PRESENTES):
            r = turno(self.api, None, "dile a Marta que revise el silo 2",
                      con_mensaje(llm("PP_MENSAJE_ENVIAR"), Para="Marta", Texto="que revise el silo 2"))
        self.assertEqual(r["reply"], "Enviado a Marta Ribes: «revise el silo 2». Ya lo tiene: está en Los Almendros desde las 7:38.")
        self.assertFalse(r["delete_conversation"])

    def test_enviar_a_quien_no_ha_fichado_y_consultar(self):
        with mock.patch.object(presencia, "presentes", lambda farms, granja=None, ahora=None: []):
            r = turno(self.api, None, "dile a Jordi Puig que traiga guantes",
                      con_mensaje(llm("PP_MENSAJE_ENVIAR"), Para="Jordi Puig", Texto="que traiga guantes"))
            self.assertIn("No ha fichado; se lo entregaré cuando entre.", r["reply"])
            r = turno(self.api, None, "¿ha recibido Jordi el mensaje?", con_mensaje(llm("PP_INFO_MENSAJES"), Para="Jordi"))
        self.assertTrue(r["reply"].startswith("Aún no: Jordi Puig no ha fichado"))

    def test_sin_texto_pregunta(self):
        r = turno(self.api, None, "dile a Marta", con_mensaje(llm("PP_MENSAJE_ENVIAR"), Para="Marta", Texto=""))
        self.assertEqual(r["reply"], "¿Qué mensaje le envío?")

    def test_red_de_seguridad_no_se_confunde(self):
        for frase in ["dile a Marta que revise el silo 2", "avisa al que esté en Can Rovira de que llega el camión",
                      "deja un mensaje a Jordi", "¿ha recibido Marta el mensaje?"]:
            self.assertTrue(pide_mensaje(frase), frase)
        for frase in ["avísame mañana a las 9", "mándame un informe", "manda 5000 kilos a los almendros", "hola"]:
            self.assertFalse(pide_mensaje(frase), frase)


if __name__ == "__main__":
    unittest.main()
