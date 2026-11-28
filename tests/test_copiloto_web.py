"""Rutas del copiloto en el panel. python3 -m unittest tests.test_copiloto_web"""
import unittest
from unittest import mock

try:
    from flask import Flask
    HAY_FLASK = True
except ImportError:  # el CI instala requirements; en local puede faltar
    HAY_FLASK = False

if HAY_FLASK:
    from dashboard import web

OLIVOS = {
    "granja": "0009", "nombre": "Los Olivos", "etiqueta": "critico", "titulo": "Consumo 3,3 veces la mediana",
    "recordatorio": {"texto": "Los Olivos: consumo 3,3x. Pedir CC-41", "scheduled_at": "2026-11-30 12:30",
                     "cuando_texto": "lunes 30 nov a las 12:30", "tono": "tono1"},
}
ENCINAR = {"granja": "0005", "nombre": "El Encinar", "etiqueta": "al_dia", "titulo": "Dentro de lo previsto", "recordatorio": None}


@unittest.skipUnless(HAY_FLASK, "Flask no está instalado")
class CopilotoWebTests(unittest.TestCase):
    def setUp(self):
        self.recomendaciones = mock.Mock(side_effect=lambda api: [dict(OLIVOS, recordatorio=dict(OLIVOS["recordatorio"])), dict(ENCINAR)])
        self.pendientes = mock.Mock(return_value=[])
        self.crear = mock.Mock(return_value={"reminder_id": "r-9"})
        patches = [
            mock.patch.object(web, "recomendaciones", self.recomendaciones),
            mock.patch.object(web, "recordatorios_pendientes", self.pendientes),
            mock.patch.object(web, "crear_recordatorio", self.crear),
            mock.patch.object(web.brain_cache, "clear"),
        ]
        self.clear = patches[3].start()
        for p in patches[:3]:
            p.start()
        self.addCleanup(mock.patch.stopall)
        app = Flask(__name__)
        app.register_blueprint(web.crear_blueprint(lambda: {}))
        self.cliente = app.test_client()

    def post(self, granja="0009", **kw):
        return self.cliente.post(f"/dashboard/api/copiloto/{granja}/recordatorio", **kw)

    # ----- lectura
    def test_get_devuelve_los_hallazgos(self):
        respuesta = self.cliente.get("/dashboard/api/copiloto")
        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual([h["granja"] for h in respuesta.get_json()["hallazgos"]], ["0009", "0005"])

    def test_marca_las_alarmas_que_ya_estan_programadas(self):
        self.pendientes.return_value = [{"text": "Los Olivos: consumo 3,3x. Pedir CC-41", "scheduled_at": "2026-11-30T12:30:00"}]
        hallazgos = self.cliente.get("/dashboard/api/copiloto").get_json()["hallazgos"]
        self.assertTrue(hallazgos[0]["recordatorio"]["programado"])
        self.assertIsNone(hallazgos[1]["recordatorio"])

    def test_el_resultado_se_reutiliza_30_segundos(self):
        self.cliente.get("/dashboard/api/copiloto")
        self.cliente.get("/dashboard/api/copiloto")
        self.assertEqual(self.recomendaciones.call_count, 1)

    def test_si_brain_falla_responde_502_sin_romper(self):
        self.recomendaciones.side_effect = RuntimeError("brain caído")
        respuesta = self.cliente.get("/dashboard/api/copiloto")
        self.assertEqual(respuesta.status_code, 502)
        self.assertEqual(respuesta.get_json()["hallazgos"], [])

    def test_si_no_se_pueden_leer_las_alarmas_el_get_sigue_funcionando(self):
        self.pendientes.side_effect = RuntimeError("sin red")
        self.assertEqual(self.cliente.get("/dashboard/api/copiloto").status_code, 200)

    # ----- escritura: solo con confirmación explícita
    def test_sin_confirmacion_no_se_crea_nada(self):
        casos = [{}, {"json": {}}, {"json": {"confirmar": False}}, {"json": {"confirmar": "true"}},
                 {"data": "confirmar=true"}, {"json": ["confirmar"]}]
        for caso in casos:
            self.assertEqual(self.post(**caso).status_code, 400, caso)
        self.crear.assert_not_called()

    def test_con_confirmacion_crea_la_alarma_calculada_por_el_servidor(self):
        respuesta = self.post(json={"confirmar": True, "texto": "otra cosa", "scheduled_at": "2030-01-01 00:00"})
        self.assertEqual(respuesta.status_code, 200)
        cuerpo = respuesta.get_json()
        self.assertTrue(cuerpo["creado"])
        # el navegador no puede cambiar ni el texto ni la hora
        self.crear.assert_called_once_with("Los Olivos: consumo 3,3x. Pedir CC-41", "2026-11-30 12:30", "tono1")
        self.clear.assert_called_once()

    def test_una_alarma_ya_programada_no_se_duplica(self):
        self.pendientes.return_value = [{"text": "Los Olivos: consumo 3,3x. Pedir CC-41", "scheduled_at": "2026-11-30T12:30:00"}]
        cuerpo = self.post(json={"confirmar": True}).get_json()
        self.assertEqual((cuerpo["creado"], cuerpo["ya_programado"]), (False, True))
        self.crear.assert_not_called()

    def test_granja_sin_aviso_o_desconocida(self):
        self.assertEqual(self.post("0005", json={"confirmar": True}).status_code, 400)
        self.assertEqual(self.post("9999", json={"confirmar": True}).status_code, 404)
        self.crear.assert_not_called()

    def test_si_brain_rechaza_la_alarma_no_se_dice_que_esta_creada(self):
        self.crear.side_effect = RuntimeError("500")
        respuesta = self.post(json={"confirmar": True})
        self.assertEqual(respuesta.status_code, 502)
        self.assertNotIn("creado", respuesta.get_json())
        self.clear.assert_not_called()


if __name__ == "__main__":
    unittest.main()
