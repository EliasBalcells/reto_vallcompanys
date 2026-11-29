"""El reloj sabe dónde está quien lo lleva (fichajes Tempo): python3 -m unittest tests.test_ubicacion"""

import os
import tempfile
import unittest
from datetime import date, datetime, timedelta
from unittest import mock

from brain_local import db
from PedidoPienso import presencia, tiempo
from PedidoPienso.PedidoPiensoAgent import PedidoPiensoAgent, pide_fichaje
from tests.test_flujo_pedido import llm, pedido

HOY = f"{datetime.now():%Y-%m-%d}"
EN_ALMENDROS = {"granja": "0001", "desde": f"{HOY} 08:14:00",
                "empleado": {"id": 100, "nombre": "Marta Ribes", "puesto": "Responsable de granja", "granja_base": "0001"}}


def turno(brain, previo, texto, respuesta, device="raton13"):
    agent = PedidoPiensoAgent({"user_text": texto, "previous_state": previo, "device_id": device}, brain)
    agent.set_llm_response(respuesta)
    agent.validateResponse()
    agent.processResponse()
    return agent.build_result()


def dias(*pares):
    return [{"fecha": (date.today() + timedelta(days=i)).isoformat(), "tmax": tmax, "tmin": tmin, "humedad": 60}
            for i, (tmax, tmin) in enumerate(pares)]


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {
            "BRAIN_LOCAL_DB": os.path.join(self.dir.name, "b"), "PROGRAMADOS_DB": os.path.join(self.dir.name, "p"),
            "DASHBOARD_DB": os.path.join(self.dir.name, "d"),
        })
        self.env.start()
        self.api = db.api()

    def tearDown(self):
        self.env.stop()
        self.dir.cleanup()


class UbicacionEnPedidosYConsultasTest(Base):
    def test_pedido_sin_granja_usa_donde_ha_fichado(self):
        with mock.patch.object(presencia, "ubicacion", lambda device, farms, ahora=None: EN_ALMENDROS):
            r = turno(self.api, None, "quiero hacer un pedido de pienso", llm("PP_CAPTURE", pedido(""), "¿Qué pienso?"))
        self.assertEqual(r["agent_state"]["ModelParms"]["Pedido"][0]["Granja"], "0001")
        self.assertTrue(r["reply"].startswith("Granja: Los Almendros, donde has fichado a las 8:14."))

    def test_sin_fichar_pregunta_la_granja(self):
        with mock.patch.object(presencia, "ubicacion", lambda device, farms, ahora=None: None):
            r = turno(self.api, None, "quiero hacer un pedido de pienso", llm("PP_CAPTURE", pedido("")))
        self.assertEqual(r["reply"], "¿Para qué granja es el pedido?")

    def test_si_dice_otra_granja_manda_lo_que_dice(self):
        with mock.patch.object(presencia, "ubicacion", lambda device, farms, ahora=None: EN_ALMENDROS):
            r = turno(self.api, None, "pedido para can rovira", llm("PP_CAPTURE", pedido("can rovira")))
        self.assertEqual(r["agent_state"]["ModelParms"]["Pedido"][0]["Granja"], "0003")
        self.assertNotIn("donde has fichado", r["reply"])

    def test_tiempo_de_manana_es_el_de_su_granja_salvo_que_pida_todas(self):
        frio = dias((10, 3), (8, -2), (11, 4))
        with mock.patch.object(presencia, "ubicacion", lambda device, farms, ahora=None: EN_ALMENDROS), \
             mock.patch.object(tiempo, "prevision", lambda loc, d=3, fetch=None: frio if loc == "LLEIDA" else []), \
             mock.patch.object(tiempo, "precargar", lambda locs, fetch=None: None):
            r = turno(self.api, None, "¿qué tiempo hará mañana?", llm("PP_INFO_TIEMPO"))
            self.assertTrue(r["reply"].startswith("Los Almendros (Lleida): mañana entre -2 y 8 °C."))
            r = turno(self.api, None, "¿hay riesgo de heladas en las granjas?", llm("PP_INFO_TIEMPO"))
            self.assertTrue(r["reply"].startswith("Mañana helada en Los Almendros (Lleida)"))


class FicharPorVozTest(Base):
    def test_fichar_entrada_ubicar_y_salida(self):
        r = turno(self.api, None, "ficha mi entrada en can rovira", llm("PP_FICHAR", pedido("can rovira")))
        self.assertTrue(r["reply"].startswith("Entrada fichada en Can Rovira a las"))
        r = turno(self.api, None, "¿dónde estoy?", llm("PP_INFO_UBICACION"))
        self.assertTrue(r["reply"].startswith("Estás en Can Rovira, Marta: fichaste la entrada a las"))
        r = turno(self.api, None, "ficha mi salida", llm("PP_FICHAR"))
        self.assertTrue(r["reply"].startswith("Salida fichada de Can Rovira"))
        r = turno(self.api, None, "¿dónde estoy?", llm("PP_INFO_UBICACION"))
        self.assertTrue(r["reply"].startswith("No te ubico, Marta"))

    def test_entrada_sin_granja_la_pide(self):
        r = turno(self.api, None, "ficha mi entrada", llm("PP_FICHAR"))
        self.assertEqual(r["reply"], "¿En qué granja ficho la entrada?")

    def test_otro_reloj_otra_persona(self):
        presencia.asignar_reloj("raton99", 101)
        r = turno(self.api, None, "ficha mi entrada en los almendros", llm("PP_FICHAR", pedido("los almendros")), device="raton99")
        self.assertIn(", Jordi.", r["reply"])

    def test_frases(self):
        for frase in ["ficha mi entrada en Can Rovira", "he llegado a Los Almendros", "ficha mi salida",
                      "me voy de la granja", "¿dónde estoy?"]:
            self.assertTrue(pide_fichaje(frase), frase)
        for frase in ["salir", "quiero salir del pedido", "avísame mañana", "hazme un informe"]:
            self.assertFalse(pide_fichaje(frase), frase)


if __name__ == "__main__":
    unittest.main()
