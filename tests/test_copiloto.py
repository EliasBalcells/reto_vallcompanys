"""Copiloto de reposición, con los datos reales de las 9 granjas vigentes de raton13."""
import unittest
from datetime import datetime

from dashboard import copiloto
from dashboard.copiloto import (
    AL_DIA, BLOQUEADA, CRITICO, PUEDE_AVANZAR, REVISAR, analizar, proxima_hora,
)

AHORA = datetime(2026, 11, 28, 19, 0)  # sábado por la tarde


def etapa(numero, pienso, prevista, real, inferior=25, superior=25):
    return {
        "etapa": numero, "piensos": [pienso], "prevista": prevista, "real": real,
        "minimo": prevista * (1 - inferior / 100), "maximo": prevista * (1 + superior / 100),
    }


def silos(*capacidades):
    return [{"silo": str(i), "capacidad": c, "pienso": None} for i, c in enumerate(capacidades, 1)]


def granja(codigo, nombre, tipo, lote=None, animales=0, dias=0, caps=(), etapas=(), actual=None):
    return {
        "granja": codigo, "nombre": nombre, "localidad": "X", "tipo": tipo, "error": None,
        "lotes": [{"lote": lote, "animales": animales, "entrada": "2026-01-01", "dias": dias}] if lote else [],
        "silos": silos(*caps), "etapas": list(etapas), "etapa_actual": actual,
    }


def engorde_estandar(r1, r2, r3, r4):
    return [
        etapa(1, "CL-02", 5500, r1), etapa(2, "CC-21", 12000, r2, 25, 25),
        etapa(3, "CC-31", 22000, r3, 25, 40), etapa(4, "CC-41", 34000, r4, 25, 50),
    ]


GRANJAS = [
    granja("0001", "Los Almendros", "ENGORDE", "03", 1420, 131, (12000, 9000, 10000),
           engorde_estandar(5450, 9100, 0, 0), 2),
    dict(granja("0002", "El Robledal", "ENGORDE", "02", 1100, 442, (12000, 12000),
                [etapa(1, "CL-02", 5500, 5400), etapa(2, "CC-21", 12000, 12200), etapa(3, "CC-31", 23000, 11200, 25, 40),
                 etapa(4, "CC-41", 34000, 0, 25, 50)], 3),
         lotes=[{"lote": "02", "animales": 1100, "entrada": "2025-09-12", "dias": 442},
                {"lote": "03", "animales": 1250, "entrada": "2026-06-18", "dias": 163}]),
    granja("0003", "Can Rovira", "MADRES", "04", 760, 149, (10000, 10000, 10000)),
    granja("0004", "La Pradera", "ENGORDE", None, 0, 0, (12000, 12000, 13000, 13000),
           [etapa(1, "CL-02", 5500, 5500), etapa(2, "CC-21", 12000, 12000), etapa(3, "CC-31", 22000, 25150, 25, 40),
            etapa(4, "CC-41", 34000, 17600, 25, 50)], 4),
    granja("0005", "El Encinar", "ENGORDE", "03", 1180, 140, (12000, 12000, 12000, 12000, 11000),
           [etapa(1, "CL-02", 5500, 4950), etapa(2, "CC-21", 11500, 4800), etapa(3, "CC-31", 22000, 0, 25, 40),
            etapa(4, "CC-41", 34000, 0, 25, 50)], 2),
    granja("0006", "Mas del Sol", "MADRES", "04", 630, 123, (12000,) * 6 + ()),
    granja("0008", "Can Ferrer", "MADRES", "03", 735, 151, (11000, 11000, 11000, 12000)),
    granja("0009", "Los Olivos", "ENGORDE", "04", 1550, 132, (12000,) * 4 + (14000, 14000),
           [etapa(1, "CL-02", 5500, 5450), etapa(2, "CC-21", 12000, 13900), etapa(3, "CC-31", 25000, 33000, 25, 40),
            etapa(4, "CC-41", 34000, 0, 25, 50)], 3),
    granja("0011", "Masia La Font", "MADRES", "03", 625, 160, (12000, 12000, 12000, 12000, 11500)),
]


def entrega_martes(texto, momento):
    return "20261201"


class Validador:
    """Acepta todo y recuerda qué se le preguntó."""

    def __init__(self, acepta=True, motivo="Silo sin capacidad."):
        self.acepta, self.motivo, self.pedidos = acepta, motivo, []

    def __call__(self, pedido):
        self.pedidos.append(pedido)
        return {"ok": True} if self.acepta else {"ok": False, "motivo": self.motivo}


def por_nombre(hallazgos):
    return {h["nombre"]: h for h in hallazgos}


class AnalisisTests(unittest.TestCase):
    def setUp(self):
        self.validar = Validador()
        self.hallazgos = analizar(GRANJAS, AHORA, self.validar, entrega_martes)
        self.por = por_nombre(self.hallazgos)

    def test_orden_por_urgencia(self):
        nombres = [h["nombre"] for h in self.hallazgos]
        self.assertEqual(nombres[:4], ["Los Olivos", "La Pradera", "Los Almendros", "El Robledal"])
        self.assertEqual([h["etiqueta"] for h in self.hallazgos[:4]], [CRITICO, BLOQUEADA, PUEDE_AVANZAR, REVISAR])
        self.assertTrue(all(h["etiqueta"] == AL_DIA for h in self.hallazgos[4:]))

    def test_los_olivos_es_critico_por_consumo_y_por_margen(self):
        olivos = self.por["Los Olivos"]
        self.assertAlmostEqual(olivos["consumo_ratio"], 3.3, delta=0.1)
        self.assertIn("veces la mediana", olivos["titulo"])
        self.assertIn("y etapa 3 cerca del máximo", olivos["titulo"])  # minúscula tras la «y»
        self.assertIn("33.000 kg", olivos["por_que"])
        self.assertIn("2.000 kg", olivos["por_que"])  # solo caben 2.000 kg más

    def test_los_olivos_pasa_a_la_etapa_siguiente_porque_la_actual_no_deja_pedir(self):
        pedido = self.por["Los Olivos"]["pedido"]
        self.assertTrue(pedido["validado"])
        self.assertEqual((pedido["pienso"], pedido["kilos"], pedido["etapa"]), ("CC-41", 5000, 4))
        self.assertEqual(pedido["entrega_texto"], "martes 1 dic")

    def test_los_almendros_puede_avanzar_y_sugiere_su_pienso_actual(self):
        almendros = self.por["Los Almendros"]
        self.assertEqual(almendros["etiqueta"], PUEDE_AVANZAR)
        pedido = almendros["pedido"]
        self.assertEqual((pedido["pienso"], pedido["kilos"], pedido["etapa"]), ("CC-21", 5000, 2))
        self.assertEqual(pedido["silos"], [{"silo": "1", "kilos": 5000}])  # el silo más grande
        self.assertIn("9.000 kg", almendros["por_que"])

    def test_la_pradera_esta_bloqueada_sin_lote_y_no_sugiere_pedido(self):
        pradera = self.por["La Pradera"]
        self.assertEqual((pradera["etiqueta"], pradera["titulo"]), (BLOQUEADA, "Sin lote activo"))
        self.assertIsNone(pradera["pedido"])
        self.assertIn("60.250 kg", pradera["por_que"])
        self.assertIn("regla 4", pradera["por_que"])

    def test_el_robledal_tiene_dos_lotes_activos_y_se_indica_cual_es_el_viejo(self):
        robledal = self.por["El Robledal"]
        self.assertEqual(robledal["etiqueta"], REVISAR)
        self.assertEqual(robledal["titulo"], "2 lotes activos")
        self.assertIn("lote 02 (442 días), lote 03 (163 días)", robledal["por_que"])
        self.assertIn("probablemente el lote 02", robledal["por_que"])
        self.assertIsNone(robledal["pedido"])  # revisar no pide pienso

    def test_las_granjas_normales_y_las_de_madres_estan_al_dia(self):
        for nombre in ("El Encinar", "Can Rovira", "Mas del Sol", "Can Ferrer", "Masia La Font"):
            self.assertEqual(self.por[nombre]["etiqueta"], AL_DIA, nombre)
            self.assertIsNone(self.por[nombre]["recordatorio"], nombre)
            self.assertIsNone(self.por[nombre]["pedido"], nombre)
        self.assertIn("42 %", self.por["El Encinar"]["por_que"])

    def test_solo_se_validan_pedidos_de_granjas_con_algo_que_hacer(self):
        granjas_validadas = {p["Granja"] for p in self.validar.pedidos}
        self.assertEqual(granjas_validadas, {"0009", "0001"})  # Olivos y Almendros
        for pedido in self.validar.pedidos:
            self.assertEqual(pedido["FechaPedido"], "20261201")
            self.assertEqual(pedido["Observaciones"], "Sugerido por el copiloto")


class PedidoSugeridoTests(unittest.TestCase):
    def test_si_el_validador_lo_rechaza_no_se_ofrece_como_pedido(self):
        hallazgos = por_nombre(analizar(GRANJAS, AHORA, Validador(acepta=False), entrega_martes))
        pedido = hallazgos["Los Olivos"]["pedido"]
        self.assertFalse(pedido["validado"])
        self.assertEqual(pedido["motivo"], "Silo sin capacidad.")
        self.assertNotIn("Pedir", hallazgos["Los Olivos"]["recordatorio"]["texto"])

    def test_nunca_se_sugiere_menos_del_minimo_ni_mas_del_maximo_del_reto(self):
        validar = Validador()
        analizar(GRANJAS, AHORA, validar, entrega_martes)
        for pedido in validar.pedidos:
            kilos = sum(r["Kilos"] for l in pedido["Lineas"] for r in l["LineasPienso"])
            self.assertTrue(5000 <= kilos <= 27000, kilos)

    def test_el_reparto_en_silos_respeta_la_capacidad(self):
        silos_pequenos = [{"silo": "1", "capacidad": 3000}, {"silo": "2", "capacidad": 4000}]
        self.assertEqual(
            copiloto._repartir_en_silos(6000, silos_pequenos),
            [{"silo": "2", "kilos": 4000}, {"silo": "1", "kilos": 2000}],
        )
        self.assertIsNone(copiloto._repartir_en_silos(9000, silos_pequenos))

    def test_sin_validador_ni_fecha_no_se_rompe(self):
        hallazgos = analizar(GRANJAS, AHORA)
        self.assertEqual(hallazgos[0]["nombre"], "Los Olivos")
        self.assertEqual(hallazgos[0]["pedido"]["entrega"], None)


class RecordatorioTests(unittest.TestCase):
    def setUp(self):
        self.por = por_nombre(analizar(GRANJAS, AHORA, Validador(), entrega_martes))

    def test_pedido_antes_del_corte_de_las_13(self):
        recordatorio = self.por["Los Almendros"]["recordatorio"]
        self.assertEqual(recordatorio["texto"], "Pedir pienso Los Almendros: 5000 kg CC-21")
        self.assertEqual(recordatorio["scheduled_at"], "2026-11-30 12:30")  # el sábado pasa al lunes
        self.assertEqual(recordatorio["cuando_texto"], "lunes 30 nov a las 12:30")

    def test_critico_avisa_del_consumo_y_la_revision_va_a_media_manana(self):
        self.assertEqual(self.por["Los Olivos"]["recordatorio"]["texto"], "Los Olivos: consumo 3,3x. Pedir CC-41")
        pradera = self.por["La Pradera"]["recordatorio"]
        self.assertEqual(pradera["texto"], "La Pradera: revisar datos y lote")
        self.assertTrue(pradera["scheduled_at"].endswith("10:00"))

    def test_los_textos_caben_en_la_pantalla_del_reloj_y_no_usan_simbolos_raros(self):
        for hallazgo in self.por.values():
            if hallazgo["recordatorio"]:
                texto = hallazgo["recordatorio"]["texto"]
                self.assertLessEqual(len(texto), 60, texto)
                self.assertTrue(texto.isascii(), texto)  # la fuente del reloj es ASCII

    def test_proxima_hora_cae_siempre_en_dia_laborable_y_en_el_futuro(self):
        sabado = datetime(2026, 11, 28, 19, 0)
        self.assertEqual(proxima_hora(sabado, 12, 30), datetime(2026, 11, 30, 12, 30))
        lunes_temprano = datetime(2026, 11, 30, 9, 0)
        self.assertEqual(proxima_hora(lunes_temprano, 12, 30), datetime(2026, 11, 30, 12, 30))
        lunes_tarde = datetime(2026, 11, 30, 12, 29)  # a menos de 5 min: pasa al martes
        self.assertEqual(proxima_hora(lunes_tarde, 12, 30), datetime(2026, 12, 1, 12, 30))
        viernes_tarde = datetime(2026, 11, 27, 15, 0)
        self.assertEqual(proxima_hora(viernes_tarde, 10, 0), datetime(2026, 11, 30, 10, 0))


class CasosLimiteTests(unittest.TestCase):
    def test_con_pocas_granjas_no_hay_mediana_y_no_se_inventan_anomalias(self):
        hallazgos = analizar(GRANJAS[:2], AHORA, Validador(), entrega_martes)
        self.assertTrue(all(h["consumo_ratio"] is None for h in hallazgos))
        self.assertNotIn(CRITICO, [h["etiqueta"] for h in hallazgos])

    def test_una_granja_con_error_de_brain_queda_bloqueada_y_no_tumba_las_demas(self):
        rota = dict(GRANJAS[0], error="timeout", lotes=[], etapas=[])
        hallazgos = por_nombre(analizar([rota] + GRANJAS[1:], AHORA, Validador(), entrega_martes))
        self.assertEqual(hallazgos["Los Almendros"]["etiqueta"], BLOQUEADA)
        self.assertIn("Brain", hallazgos["Los Almendros"]["titulo"])
        self.assertEqual(hallazgos["Los Olivos"]["etiqueta"], CRITICO)

    def test_un_lote_unico_muy_antiguo_tambien_pide_revision(self):
        viejo = dict(GRANJAS[4])
        viejo["lotes"] = [dict(viejo["lotes"][0], dias=500)]
        hallazgo = por_nombre(analizar(GRANJAS[:4] + [viejo] + GRANJAS[5:], AHORA, Validador(), entrega_martes))["El Encinar"]
        self.assertEqual(hallazgo["etiqueta"], REVISAR)
        self.assertIn("500 días", hallazgo["titulo"])

    def test_varios_lotes_activos_piden_revision_y_no_sugieren_pedido(self):
        dos = dict(GRANJAS[4])
        dos["lotes"] = dos["lotes"] * 2
        hallazgo = por_nombre(analizar(GRANJAS[:4] + [dos] + GRANJAS[5:], AHORA, Validador(), entrega_martes))["El Encinar"]
        self.assertEqual(hallazgo["etiqueta"], REVISAR)
        self.assertIn("2 lotes activos", hallazgo["titulo"])
        self.assertIsNone(hallazgo["pedido"])

    def test_lista_vacia(self):
        self.assertEqual(analizar([], AHORA), [])


if __name__ == "__main__":
    unittest.main()
