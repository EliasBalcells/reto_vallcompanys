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
        self.assertEqual(h[0]["acciones"], ["pide 5.000 kg de X al silo 1"])
        self.assertEqual(h[2]["acciones"], ["revisa con el veterinario la incidencia abierta"])

    def test_avisos_agrupa_por_nivel_con_motivo(self):
        h = rec.analizar([ficha("A", dias=1), ficha("B", dias=4), ficha("C", dias=4), ficha("D", etapa_completa=True),
                          ficha("E", lote=False), ficha("F", dias=20)])
        texto, voz = rec.avisos(h)
        self.assertIn("1 crítica: A (stock para 1 día).", texto)
        self.assertIn("2 a revisar: B (stock para unos 4 días); C (stock para unos 4 días).", texto)
        self.assertIn("1 puede avanzar: D (etapa 2 completada: toca CC-41).", texto)
        self.assertIn("Sin lote activo: E.", texto)
        self.assertIn("1 al día.", texto)
        self.assertEqual(voz, "1 crítica: A, stock para 1 día. 2 a revisar: B y C. 1 puede avanzar: D. Sin lote activo: E.")
        self.assertEqual(rec.avisos(rec.analizar([ficha(dias=20)])), ("Sin alertas: todas las granjas están al día.", "Sin alertas."))

    def test_aviso_de_una_granja_da_todos_los_motivos(self):
        h = rec.analizar([ficha("A", dias=1, incidencias=2, bajas=True)])[0]
        texto, voz = rec.aviso_granja(h)
        self.assertTrue(texto.startswith("A (crítico): stock para 1 día; bajas por encima de lo normal"), texto)
        self.assertIn("2 incidencias sanitarias abiertas", texto)
        self.assertTrue(voz.startswith("A: crítico, stock para 1 día;"), voz)

    def test_recomendaciones_dicen_que_hacer_en_orden_y_omiten_lo_que_esta_al_dia(self):
        def proponer(f):
            return {"granja": f["granja"], "pienso": "X", "kilos": 8000, "silo": "2"}
        h = rec.analizar([ficha("A", dias=1), ficha("B", dias=4), ficha("C", dias=20), ficha("D", etapa_completa=True),
                          ficha("E", bajas=True, dias=30)], proponer=proponer)
        texto, voz = rec.recomendaciones(h, maximo=2)
        self.assertTrue(texto.startswith("Te recomiendo: 1. A: pide 8.000 kg de X al silo 2."), texto)
        self.assertNotIn("C", texto.replace("Te recomiendo", ""))
        self.assertIn("Después:", texto)
        self.assertEqual(voz, "Te recomiendo. A: pide 8.000 kg de X al silo 2. E: avisa al veterinario por las bajas.")
        self.assertEqual(rec.recomendacion_granja(h[-1])[0], "C: nada que hacer, está al día.")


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
    def test_avisos_en_general_dicen_nivel_y_motivo(self):
        r = turno(self.brain, None, "¿qué alertas hay?", llm("PP_INFO_AVISOS"))
        self.assertIn("1 crítica: Can Rovira (stock para unos 3 días).", r["reply"])
        self.assertIn("Sin lote activo: La Pradera.", r["reply"])
        self.assertNotIn("Sugiero", r["reply"])
        self.assertIn("Can Rovira, stock para", r["voice_reply"])
        self.assertFalse(r["delete_conversation"])

    def test_aviso_de_una_granja_da_el_detalle(self):
        r = turno(self.brain, None, "¿qué alerta hay en can rovira?", llm("PP_INFO_AVISOS", pedido("can rovira")))
        self.assertTrue(r["reply"].startswith("Can Rovira (crítico): stock para unos 3 días."), r["reply"])
        self.assertEqual(r["voice_reply"], "Can Rovira: crítico, stock para unos 3 días.")

    def test_recomendaciones_dicen_que_pedir_con_pedido_validado(self):
        r = turno(self.brain, None, "¿qué me recomiendas hoy?", llm("PP_INFO_RECOMENDACIONES"))
        self.assertTrue(r["reply"].startswith("Te recomiendo: 1. Can Rovira: pide "), r["reply"])
        self.assertIn("kg de CM-40 al silo 3", r["reply"])
        r = turno(self.brain, None, "¿qué hago en los almendros?", llm("PP_INFO_RECOMENDACIONES", pedido("los almendros")))
        self.assertTrue(r["reply"].startswith("Los Almendros: pide "), r["reply"])

    def test_si_el_llm_lo_toma_por_saludo_lo_recoge_la_red_de_seguridad(self):
        for frase, empieza in (("¿hay alguna alerta?", "1 crítica"), ("¿hay algún aviso?", "1 crítica"), ("¿qué alertas hay?", "1 crítica"),
                               ("¿qué debería pedir hoy?", "Te recomiendo"), ("dame las recomendaciones", "Te recomiendo")):
            r = turno(self.brain, None, frase, llm("PP_WAITING_REQUEST"))
            self.assertEqual(r["agent_state"]["ModelParms"]["Estado"], "PP_WAITING_REQUEST", frase)
            self.assertTrue(r["reply"].startswith(empieza), (frase, r["reply"]))

    def test_las_incidencias_y_las_bajas_entran_en_los_avisos(self):
        sanidad.registrar_incidencia("0006", "01", "tos y fiebre", 6)  # Mas del Sol
        r = turno(self.brain, None, "¿qué aviso hay en mas del sol?", llm("PP_INFO_AVISOS", pedido("mas del sol")))
        self.assertIn("1 incidencia sanitaria abierta", r["reply"])
        sanidad.registrar_bajas("0011", "03", 40)  # Masia La Font: 6,4 % del lote
        r = turno(self.brain, None, "¿qué avisos hay?", llm("PP_INFO_AVISOS"))
        self.assertIn("Masia La Font (bajas por encima de lo normal", r["reply"])

    def test_no_toca_el_pedido_en_curso(self):
        lineas = [{"Pienso": "CC-31", "LineasPienso": [{"Kilos": "8000", "Silo": "1"}]}]
        en_curso = {"ModelName": "PedidoPienso", "ModelParms": {
            "Pedido": [pedido("0001", lineas, lote="03")], "Estado": "PP_CAPTURE", "Validado": "No"}}
        r = turno(self.brain, en_curso, "¿qué avisos hay?", llm("PP_INFO_AVISOS"))
        self.assertEqual(r["agent_state"]["ModelParms"]["Pedido"][0]["Lineas"], lineas)
        self.assertEqual(r["agent_state"]["ModelParms"]["Estado"], "PP_CAPTURE")

    def test_sin_red_el_tiempo_no_tumba_las_recomendaciones(self):
        with mock.patch.object(tiempo, "precargar", side_effect=OSError("sin red")):
            r = turno(self.brain, None, "¿qué avisos hay?", llm("PP_INFO_AVISOS"))
        self.assertIn("1 crítica", r["reply"])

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
        self.assertIn("1 crítica", datos["avisos"])


if __name__ == "__main__":
    unittest.main()
