import unittest
from datetime import datetime

from Recordatorios import reminder_queries as queries
from Recordatorios.datetime_utils import build_scheduled_at, parse_date, parse_time, split_iso
from Recordatorios.reminder_state import default_reminder, normalize_response
from Recordatorios.text_utils import as_text, normalize_phrase
from Recordatorios.validation import (
    BAD_DATE, BAD_TIME, MISSING_BOTH, MISSING_DATE, MISSING_TIME, PAST,
    reminder_key, validate_reminder,
)

NOW = datetime(2026, 3, 10, 12, 0)


def reminder(**kw):
    data = default_reminder()
    data.update(kw)
    return data


class DatetimeUtilsTests(unittest.TestCase):
    def test_parse_and_build(self):
        self.assertEqual(build_scheduled_at(parse_date("20-08-2026"), parse_time("9:05")), "2026-08-20 09:05")
        self.assertEqual(parse_time("15:00:59").second, 0)

    def test_split_iso(self):
        self.assertEqual(split_iso("2026-08-20T15:00:00"), ("20-08-2026", "15:00"))
        self.assertEqual(split_iso("garbage"), ("garbage", ""))


class TextUtilsTests(unittest.TestCase):
    def test_helpers(self):
        self.assertEqual(as_text(None), "")
        self.assertEqual(normalize_phrase("¡Sí, Cancélalo!"), "si cancelalo")


class ValidationTests(unittest.TestCase):
    def check(self, fecha, hora, problem, **kw):
        result = validate_reminder(reminder(Fecha=fecha, Hora=hora, **kw), NOW)
        self.assertFalse(result.ok)
        self.assertEqual(result.problem, problem)

    def test_problems(self):
        self.check("", "", MISSING_BOTH)
        self.check("20-08-2027", "", MISSING_TIME)
        self.check("", "10:00", MISSING_DATE)
        self.check("31-02-2027", "10:00", BAD_DATE)
        self.check("20-08-2027", "25:00", BAD_TIME)
        self.check("10-03-2026", "12:00", PAST)  # exactly now is not the future

    def test_valid_normalizes_fields(self):
        data = reminder(Fecha="2027/08/20".replace("/", "-"), Hora="9:05", Tono="TONO3", Texto=" hi ")
        result = validate_reminder(data, NOW)
        self.assertTrue(result.ok)
        self.assertEqual(result.scheduled_at, "2027-08-20 09:05")
        self.assertEqual((data["Hora"], data["Tono"], data["Texto"]), ("09:05", "tono3", "hi"))

    def test_invalid_tone_defaults(self):
        data = reminder(Fecha="20-08-2027", Hora="10:00", Tono="loud")
        validate_reminder(data, NOW)
        self.assertEqual(data["Tono"], "tono1")

    def test_reminder_key(self):
        self.assertIsNone(reminder_key({"Fecha": "bad"}, NOW))
        self.assertIsNone(reminder_key(None, NOW))
        key = reminder_key(reminder(Fecha="20-08-2027", Hora="10:00"), NOW)
        self.assertEqual(key, ("2027-08-20 10:00", "", "tono1"))


class NormalizeResponseTests(unittest.TestCase):
    def test_bad_structure(self):
        for bad in (None, "x", {}, {"ModelParms": 5}):
            state = normalize_response(bad, {})
            self.assertEqual(state["ModelName"], "Recordatorios")
            self.assertEqual(state["ModelParms"]["Estado"], "REM_CAPTURE")
            self.assertEqual(state["ModelParms"]["Validado"], "No")

    def test_falls_back_to_previous_reminder_and_resets_validated(self):
        previous = {"ModelParms": {"Reminder": reminder(Fecha="20-08-2027", Hora="10:00")}}
        response = {"ModelParms": {"Estado": "REM_CONFIRM", "Validado": "Si", "Reminder": {"Hora": "11:00"}}}
        parms = normalize_response(response, previous)["ModelParms"]
        self.assertEqual((parms["Reminder"]["Fecha"], parms["Reminder"]["Hora"]), ("20-08-2027", "11:00"))
        self.assertEqual(parms["Validado"], "No")


class QueriesTests(unittest.TestCase):
    ITEMS = [
        {"reminder_id": "a", "scheduled_at": "2027-08-20T10:00:00", "text": "Reunion"},
        {"reminder_id": "b", "scheduled_at": "2027-08-21T09:30:00", "text": ""},
    ]

    def test_fetch_sorts_and_ignores_garbage(self):
        api = {"list_reminders": lambda **kw: {"reminders": [self.ITEMS[1], "x", self.ITEMS[0]]}}
        self.assertEqual([r["reminder_id"] for r in queries.fetch_active(api, 5)], ["a", "b"])
        self.assertEqual(queries.fetch_active({"list_reminders": lambda **kw: None}, 5), [])

    def test_label_and_numbered(self):
        self.assertEqual(queries.label(self.ITEMS[0]), "20-08-2027 10:00 Reunion")
        self.assertEqual(queries.label(self.ITEMS[1]), "21-08-2027 09:30 (alarma)")
        self.assertTrue(queries.numbered(self.ITEMS).startswith("1) "))

    def test_pick_by_ordinal(self):
        self.assertEqual(queries.pick_by_ordinal("el segundo", self.ITEMS)["reminder_id"], "b")
        self.assertEqual(queries.pick_by_ordinal("1", self.ITEMS)["reminder_id"], "a")
        self.assertEqual(queries.pick_by_ordinal("el último", self.ITEMS)["reminder_id"], "b")
        self.assertIsNone(queries.pick_by_ordinal("5", self.ITEMS))
        self.assertIsNone(queries.pick_by_ordinal("cancela el de las 9 de la mañana", self.ITEMS))

    def test_filter_by_fields(self):
        self.assertIsNone(queries.filter_by_fields(self.ITEMS, reminder()))
        by_time = queries.filter_by_fields(self.ITEMS, reminder(Hora="10:00"))
        self.assertEqual([r["reminder_id"] for r in by_time], ["a"])
        self.assertEqual(queries.filter_by_fields(self.ITEMS, reminder(Texto="reun"))[0]["reminder_id"], "a")
        self.assertEqual(queries.filter_by_fields(self.ITEMS, reminder(Hora="23:00")), [])


if __name__ == "__main__":
    unittest.main()
