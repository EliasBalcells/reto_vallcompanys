"""Tests for the extra features: reschedule, duplicate warning, spoken dates, state reset."""
import unittest
from datetime import date

from Recordatorios.datetime_utils import spoken_date
from Recordatorios.tests.helpers import TWO, FakeBrain, llm, run, state_of


def start_move(user_text="mueve el de las 10 a las 11", brain=None, **llm_kw):
    """First turn of a move: the LLM reports the old reminder (Target) and the new time."""
    kw = {"hora": "11:00", "target": {"Texto": "", "Fecha": "", "Hora": "10:00"}}
    kw.update(llm_kw)
    return run(user_text, llm("REM_RESCHEDULE", **kw), brain=brain or FakeBrain(reminders=TWO))


class RescheduleTests(unittest.TestCase):
    def test_move_confirms_then_creates_new_and_cancels_old(self):
        brain = FakeBrain(reminders=TWO)
        first, _ = start_move(brain=brain)
        self.assertEqual(state_of(first), "REM_RESCHEDULE")
        self.assertIn("¿Muevo", first["reply"])
        self.assertIn("20-08-2027 11:00", first["reply"])  # date kept, hour changed
        self.assertEqual((brain.created, brain.cancelled), ([], []))

        done, _ = run("sí", llm("REM_CAPTURE"), first["agent_state"], brain)
        self.assertEqual(brain.created, [("Reunion", "2027-08-20 11:00", "tono1")])
        self.assertEqual(brain.cancelled, ["a"])
        self.assertTrue(done["delete_conversation"])
        self.assertIn("movido", done["reply"])

    def test_only_date_given_keeps_original_hour(self):
        result, _ = start_move("pásalo al 25", hora="", fecha="25-08-2027")
        self.assertIn("25-08-2027 10:00", result["reply"])

    def test_no_new_time_asks_for_it_then_accepts_it(self):
        brain = FakeBrain(reminders=TWO)
        first, _ = start_move("cambia el de las 10", brain=brain, hora="")
        self.assertIn("¿Para cuándo", first["reply"])
        second, _ = run("a las 11", llm("REM_RESCHEDULE", hora="11:00"), first["agent_state"], brain)
        self.assertIn("¿Muevo", second["reply"])
        self.assertEqual(brain.created, [])

    def test_declining_changes_nothing(self):
        brain = FakeBrain(reminders=TWO)
        first, _ = start_move(brain=brain)
        result, _ = run("no", llm("REM_EXIT"), first["agent_state"], brain)
        self.assertFalse(result["delete_conversation"])
        self.assertEqual((brain.created, brain.cancelled), ([], []))
        self.assertEqual(state_of(result), "REM_WAITING_REQUEST")

    def test_past_time_is_rejected(self):
        result, brain = start_move(hora="09:00", fecha="01-01-2020")
        self.assertEqual(state_of(result), "REM_RESCHEDULE")
        self.assertIn("pasado", result["reply"])
        self.assertEqual(brain.created, [])

    def test_ambiguous_target_lists_then_ordinal_picks(self):
        brain = FakeBrain(reminders=TWO)
        first, _ = start_move("mueve una alarma a las 12", brain=brain, hora="12:00", target=None)
        self.assertIn("1)", first["reply"])
        second, _ = run("el segundo", llm("REM_RESCHEDULE", hora="12:00"), first["agent_state"], brain)
        self.assertIn("Dentista", second["reply"])
        self.assertIn("21-08-2027 12:00", second["reply"])  # LLM echoes the new hour from turn 1

    def test_no_reminders(self):
        result, _ = start_move(brain=FakeBrain())
        self.assertIn("No tienes", result["reply"])

    def test_create_failure_keeps_old_reminder(self):
        brain = FakeBrain(reminders=TWO, fail=True)
        first, _ = start_move(brain=brain)
        result, _ = run("sí", llm("REM_CAPTURE"), first["agent_state"], brain)
        self.assertEqual(brain.cancelled, [])
        self.assertFalse(result["delete_conversation"])
        self.assertIn("No he podido moverlo", result["reply"])

    def test_cancel_failure_after_create_is_reported(self):
        brain = FakeBrain(reminders=TWO, cancel_fails=True)
        first, _ = start_move(brain=brain)
        result, _ = run("sí", llm("REM_CAPTURE"), first["agent_state"], brain)
        self.assertEqual(len(brain.created), 1)
        self.assertIn("no he podido cancelar", result["reply"])
        self.assertTrue(result["delete_conversation"])


class DuplicateWarningTests(unittest.TestCase):
    def test_warns_when_same_time_exists(self):
        result, _ = run("x", llm("REM_CONFIRM", fecha="20-08-2027", hora="10:00"), brain=FakeBrain(reminders=TWO))
        self.assertTrue(result["reply"].startswith("Ya tienes una a esa hora."))
        self.assertEqual(state_of(result), "REM_CONFIRM")  # still creatable after confirming

    def test_no_warning_for_a_free_slot(self):
        result, _ = run("x", llm("REM_CONFIRM", fecha="20-08-2027", hora="11:00"), brain=FakeBrain(reminders=TWO))
        self.assertNotIn("Ya tienes", result["reply"])

    def test_lookup_failure_does_not_block(self):
        class Broken(FakeBrain):
            def list_reminders(self, **kw):
                raise RuntimeError("down")

        result, _ = run("x", llm("REM_CONFIRM", fecha="20-08-2027", hora="10:00"), brain=Broken())
        self.assertEqual(state_of(result), "REM_CONFIRM")
        self.assertNotIn("Ya tienes", result["reply"])


class SpokenDateTests(unittest.TestCase):
    TODAY = date(2026, 3, 10)

    def test_spoken_date(self):
        self.assertEqual(spoken_date(date(2026, 3, 10), self.TODAY), "hoy")
        self.assertEqual(spoken_date(date(2026, 3, 11), self.TODAY), "mañana")
        self.assertEqual(spoken_date(date(2026, 8, 20), self.TODAY), "el 20 de agosto")
        self.assertEqual(spoken_date(date(2027, 1, 5), self.TODAY), "el 5 de enero de 2027")

    def test_voice_is_natural_and_screen_stays_compact(self):
        result, _ = run("x", llm("REM_CONFIRM", fecha="11-03-2026", hora="09:00", texto="Dentista"))
        self.assertIn("11-03-2026 09:00", result["reply"])
        self.assertEqual(result["voice_reply"], "Recordatorio mañana a las 09:00: Dentista. ¿Lo creo?")


class VoiceGrammarTests(unittest.TestCase):
    def test_move_voice_uses_para(self):
        first, _ = start_move()
        self.assertIn("para el 20 de agosto de 2027 a las 11:00", first["voice_reply"])

    def test_singular_listing(self):
        result, _ = run("x", llm("REM_INFO_LIST"), brain=FakeBrain(reminders=TWO[:1]))
        self.assertEqual(result["voice_reply"], "Tienes 1 recordatorio.")


class StateResetTests(unittest.TestCase):
    def test_aborted_cancel_clears_search_fields(self):
        brain = FakeBrain(reminders=TWO)
        first, _ = run("cancela el de las 10", llm("REM_CANCEL", hora="10:00"), brain=brain)
        result, _ = run("no", llm("REM_CANCEL"), first["agent_state"], brain)
        reminder = result["agent_state"]["ModelParms"]["Reminder"]
        self.assertEqual((reminder["Fecha"], reminder["Hora"]), ("", ""))

    def test_listing_keeps_a_draft(self):
        result, _ = run("x", llm("REM_INFO_LIST", fecha="20-08-2027"), brain=FakeBrain(reminders=TWO))
        self.assertEqual(result["agent_state"]["ModelParms"]["Reminder"]["Fecha"], "20-08-2027")


if __name__ == "__main__":
    unittest.main()
