import unittest

from PedidoPienso.matching import (
    match_granja,
    match_pienso,
    match_silo,
    normalize,
)


class MatchingTests(unittest.TestCase):
    def setUp(self):
        self.farms = [
            {"Granja": "0009", "Nombre": "Los Olivos", "TipoGranja": "ENGORDE",
             "Localidad": "Lleida", "Vigente": True},
            {"Granja": "0012", "Nombre": "Fábrica Norte", "TipoGranja": "CEBA",
             "Localidad": "Girona", "Vigente": True},
        ]
        self.piensos = [
            {"Pienso": "CC-31", "Descripcion": "Crecimiento engorde",
             "Principal": True, "Medicado": False, "Etapa": 3},
            {"Pienso": "MD-31", "Descripcion": "Mantenimiento digestivo",
             "Principal": False, "Medicado": True, "Etapa": 2},
            {"Pienso": "IN-12", "Descripcion": "Inicio", "Principal": False,
             "Medicado": False, "Etapa": 1},
        ]
        self.silos = [
            {"Granja": "0009", "Silo": 2, "Capacidad": 12000},
            {"Granja": "0009", "Silo": 7, "Capacidad": 8000},
        ]

    def test_normalize_number_words(self):
        self.assertEqual(normalize("TREINTA y uno"), "31")
        self.assertEqual(normalize("La granja NUEVE"), "la granja 9")
        self.assertEqual(normalize("Fábrica"), "fabrica")

    def test_farm_exact_code_variants(self):
        for text in ("0009", "9", "granja 9", "granja nueve"):
            self.assertEqual(match_granja(text, self.farms)["value"], "0009")

    def test_farm_name(self):
        for text in ("Los Olivos", "Olivos"):
            self.assertEqual(match_granja(text, self.farms)["value"], "0009")

    def test_accent_insensitive_name(self):
        self.assertEqual(match_granja("fabrica", self.farms)["value"], "0012")

    def test_pienso_code_variants(self):
        for text in ("CC-31", "CC 31", "cc31"):
            self.assertEqual(match_pienso(text, self.piensos)["value"], "CC-31")

    def test_pienso_description_and_digits(self):
        self.assertEqual(match_pienso("crecimiento 31", self.piensos)["value"], "CC-31")

    def test_pienso_digit_ambiguity(self):
        result = match_pienso("31", self.piensos)
        self.assertEqual(result["status"], "ambiguous")
        self.assertEqual(set(result["candidates"]), {"CC-31", "MD-31"})

    def test_silo_int_and_words(self):
        for text in ("2", "el 2", "silo dos"):
            self.assertEqual(match_silo(text, self.silos)["value"], "2")
        self.assertIsInstance(match_silo("2", self.silos)["value"], str)

    def test_no_match(self):
        self.assertEqual(match_granja("desierto del mar", self.farms)["status"], "none")
        self.assertEqual(match_pienso("alfalfa premium", self.piensos)["status"], "none")

    def test_empty_input_and_list(self):
        self.assertEqual(match_granja("", self.farms)["status"], "none")
        self.assertEqual(match_pienso(None, self.piensos)["status"], "none")
        self.assertEqual(match_silo("2", [])["status"], "none")


if __name__ == "__main__":
    unittest.main()
