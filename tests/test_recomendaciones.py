"""Recomendaciones, avisos y stock simulado: python3 -m unittest tests.test_recomendaciones

Usan la copia local de Brain (brain_local) como datos. El tiempo se simula (sin red).
"""

import os
import tempfile
import unittest
from datetime import datetime, timedelta
from unittest import mock

from brain_local import db
from PedidoPienso import recomendaciones as rec, sanidad, stock, tiempo
from tests.test_flujo_pedido import FakeBrain, llm, pedido, turno

try:
    import flask  # noqa: F401
    HAY_FLASK = True
except ImportError:
    HAY_FLASK = False


def ficha(nombre="Granja", dias=10.0, etapa_completa=False, bajas=False, incidencias=0, lote=True):
    cons = {"lote": "01", "animales": 1000, "etapa": 2, "pendiente_etapa": 0 if etapa_completa else 500,
            "pienso_siguiente": "CC-41" if etapa_completa else None} if lote else None
    st = {"dias": dias, "total": 1000.0, "capacidad": 5000.0, "silos": []} if lote else None
    return {"granja": nombre, "nombre": nombre, "localidad": "LLEIDA", "tipo": "ENGORDE", "consumo": cons, "stock": st,
            "incidencias": [{}] * incidencias, "bajas": {"pct": 4.0, "alerta": bajas} if lote else None, "tiempo": []}


class MotorTest(unittest.TestCase):
    def nivel(self, **kw):
        return rec.analizar([ficha(**kw)])[0]["nivel"]

    def test_la_voz_dice_el_motivo_y_el_texto_nombra_las_que_faltan(self):
        h = rec.analizar([ficha("A", dias=1), ficha("B", dias=2), ficha("C", dias=4), ficha("D", dias=4),
                          ficha("E", dias=5), ficha("F", dias=5)])
        texto, voz = rec.resumen(h)
        self.assertIn("A: stock para 1 día. B: stock para unos 2 días.", voz)
        self.assertIn("Y 3 más: D, E y F.", texto)
        self.assertEqual(rec.detalle(h[0])[1], "A: crítico, stock para 1 día.")

    def test_niveles_segun_stock(self):
        self.assertEqual(self.nivel(dias=2.0), rec.CRITICO)
        self.assertEqual(self.nivel(dias=5.0), rec.REVISAR)
        self.assertEqual(self.nivel(dias=12.0), rec.AL_DIA)

    def test_bajas_altas_es_critico_e_incidencia_es_revisar(self):
        self.assertEqual(self.nivel(bajas=True), rec.CRITICO)
        self.assertEqual(self.nivel(incidencias=1), rec.REVISAR)

    def test_etapa_completa_puede_avanzar_y_sin_lote_esta_bloqueada(self):
        self.assertEqual(self.nivel(etapa_completa=True), rec.AVANZAR)
        self.assertEqual(self.nivel(lote=False), rec.BLOQUEADA)

    def test_orden_de_mas_a_menos_urgente_y_solo_propone_con_stock_bajo(self):
        pedidos = []
        h = rec.analizar([ficha("A", dias=12), ficha("B", dias=1), ficha("C", dias=5), ficha("D", incidencias=1)],
                         proponer=lambda f: pedidos.append(f["nombre"]) or {"granja": f["granja"], "pienso": "X", "kilos": 5000, "silo": "1"})
        self.assertEqual([x["nombre"] for x in h], ["B", "C", "D", "A"])
        self.assertEqual(sorted(pedidos), ["B", "C"])  # la incidencia sanitaria no pide pienso

    def test_resumen_dice_lo_urgente_y_omite_lo_que_esta_al_dia(self):
        texto, voz = rec.resumen(rec.analizar([ficha("Uno", dias=0.5), ficha("Dos", dias=20)]))
        self.assertIn("Uno (crítico): stock para menos de 1 día", texto)
        self.assertNotIn("Dos", texto)
        self.assertEqual(voz, "1 crítica. Uno: stock para menos de 1 día.")
        self.assertEqual(rec.resumen(rec.analizar([ficha(dias=20)])), ("Todo al día: ninguna granja necesita pedido ni revisión.", "Todo al día."))


class BaseLocalTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.env = mock.patch.dict(os.environ, {
            "BRAIN_LOCAL_DB": os.path.join(self.dir.name, "b.sqlite3"),
            "PROGRAMADOS_DB": os.path.join(self.dir.name, "p.sqlite3"),
            "DASHBOARD_DB": os.path.join(self.dir.name, "d.sqlite3"),
        })
        self.env.start()
        self.sin_red = [mock.patch.object(tiempo, "precargar"), mock.patch.object(tiempo, "alertas_granja", return_value=[])]
        for p in self.sin_red:
            p.start()
        self.brain = db.api()

    def tearDown(self):
        for p in self.sin_red:
            p.stop()
        self.env.stop()
        self.dir.cleanup()


class StockTest(BaseLocalTest):
    AHORA = datetime(2026, 11, 28, 12, 0)

    def test_el_nivel_inicial_es_repetible_y_baja_con_los_dias(self):
        antes = stock.estado(self.brain, "0001", self.AHORA)
        igual = stock.estado(self.brain, "0001", self.AHORA)
        self.assertEqual(antes["total"], igual["total"])
        despues = stock.estado(self.brain, "0001", self.AHORA + timedelta(days=1))
        self.assertAlmostEqual(antes["total"] - despues["total"], antes["consumo_dia"], delta=1.0)

    def test_sin_lote_activo_no_hay_consumo_ni_dias(self):
        st = stock.estado(self.brain, "0004", self.AHORA)  # La Pradera
        self.assertIsNone(st["dias"])

    def test_entrega_suma_sin_pasar_de_la_capacidad(self):
        antes = stock.estado(self.brain, "0001", self.AHORA)
        silo = antes["silos"][0]
        self.assertTrue(stock.registrar_entrega(self.brain, "0001", silo["silo"], 1000, self.AHORA))
        despues = stock.estado(self.brain, "0001", self.AHORA)["silos"][0]
        self.assertAlmostEqual(despues["kg"], min(silo["kg"] + 1000, silo["capacidad"]), delta=0.1)
        stock.registrar_entrega(self.brain, "0001", silo["silo"], 10 ** 6, self.AHORA)
        self.assertEqual(stock.estado(self.brain, "0001", self.AHORA)["silos"][0]["kg"], silo["capacidad"])
        self.assertFalse(stock.registrar_entrega(self.brain, "0001", "99", 1000, self.AHORA))


class AgenteTest(BaseLocalTest):
    def test_recomendaciones_por_voz_con_pedido_sugerido_validado(self):
        r = turno(self.brain, None, "¿qué me recomiendas hoy?", llm("PP_INFO_RECOMENDACIONES"))
        self.assertIn("(crítico)", r["reply"])
        self.assertIn("Sugiero pedir", r["reply"])
        self.assertIn("Stock simulado.", r["reply"])
        self.assertFalse(r["delete_conversation"])

    def test_si_el_llm_lo_toma_por_saludo_lo_recoge_la_red_de_seguridad(self):
        for frase in ("¿hay algún aviso?", "¿qué debería pedir hoy?", "dame las recomendaciones"):
            r = turno(self.brain, None, frase, llm("PP_WAITING_REQUEST"))
            self.assertEqual(r["agent_state"]["ModelParms"]["Estado"], "PP_WAITING_REQUEST", frase)
            self.assertIn("(", r["reply"], frase)  # una granja con su nivel, no un saludo

    def test_una_granja_concreta_da_su_detalle(self):
        r = turno(self.brain, None, "¿hay que pedir en los almendros?", llm("PP_INFO_RECOMENDACIONES", pedido("los almendros")))
        self.assertTrue(r["reply"].startswith("Los Almendros ("), r["reply"])

    def test_no_toca_el_pedido_en_curso(self):
        lineas = [{"Pienso": "CC-31", "LineasPienso": [{"Kilos": "8000", "Silo": "1"}]}]
        en_curso = {"ModelName": "PedidoPienso", "ModelParms": {
            "Pedido": [pedido("0001", lineas, lote="03")], "Estado": "PP_CAPTURE", "Validado": "No"}}
        r = turno(self.brain, en_curso, "¿qué me recomiendas?", llm("PP_INFO_RECOMENDACIONES"))
        self.assertEqual(r["agent_state"]["ModelParms"]["Pedido"][0]["Lineas"], lineas)
        self.assertEqual(r["agent_state"]["ModelParms"]["Estado"], "PP_CAPTURE")

    def test_sin_red_el_tiempo_no_tumba_las_recomendaciones(self):
        with mock.patch.object(tiempo, "precargar", side_effect=OSError("sin red")):
            r = turno(self.brain, None, "¿qué me recomiendas?", llm("PP_INFO_RECOMENDACIONES"))
        self.assertIn("(crítico)", r["reply"])

    def test_crear_un_pedido_apunta_la_entrega_en_el_stock_despues_de_brain(self):
        brain = FakeBrain()
        antes = stock.estado(brain, "0009")["silos"][0]["kg"]
        lineas = [{"Pienso": "CC-31", "LineasPienso": [{"Kilos": "6000", "Silo": "1"}]}]
        r1 = turno(brain, None, "x", llm("PP_CONFIRM", pedido("0009", lineas)))
        p = r1["agent_state"]["ModelParms"]["Pedido"][0]
        turno(brain, r1["agent_state"], "sí", llm("PP_CREATE", p))
        self.assertEqual(len(brain.creados), 1)
        despues = stock.estado(brain, "0009")["silos"][0]["kg"]
        self.assertAlmostEqual(despues, min(antes + 6000, 15000), delta=0.1)

    def test_si_falla_el_stock_el_pedido_se_crea_igual(self):
        brain = FakeBrain()
        lineas = [{"Pienso": "CC-31", "LineasPienso": [{"Kilos": "6000", "Silo": "1"}]}]
        r1 = turno(brain, None, "x", llm("PP_CONFIRM", pedido("0009", lineas)))
        p = r1["agent_state"]["ModelParms"]["Pedido"][0]
        with mock.patch.object(stock, "registrar_entrega", side_effect=OSError("disco lleno")):
            r2 = turno(brain, r1["agent_state"], "sí", llm("PP_CREATE", p))
        self.assertIn("Pedido 123", r2["reply"])
        self.assertEqual(len(brain.creados), 1)


@unittest.skipUnless(HAY_FLASK, "Flask no instalado")
class ApiTest(BaseLocalTest):
    def test_api_recomendaciones(self):
        from flask import Flask
        from dashboard.web import crear_blueprint

        app = Flask(__name__)
        app.register_blueprint(crear_blueprint(lambda: self.brain))
        r = app.test_client().get("/dashboard/api/recomendaciones")
        self.assertEqual(r.status_code, 200)
        datos = r.get_json()
        self.assertEqual(datos["hallazgos"][0]["nivel"], "critico")
        self.assertIn("Stock simulado.", datos["texto"])


if __name__ == "__main__":
    unittest.main()
