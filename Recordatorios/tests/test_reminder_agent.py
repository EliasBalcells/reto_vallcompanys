import copy
import unittest
from datetime import datetime

from Recordatorios.ReminderAgent import ReminderAgent
from Recordatorios.datetime_utils import parse_date, parse_time

NOW = datetime(2026, 3, 10, 12, 0)


class FakeBrain:
    def __init__(self, fail=False, reminders=None):
        self.created = []
        self.cancelled = []
        self.fail = fail
        self.reminders = reminders or []

    def api(self):
        return {
            "create_reminder": self.create_reminder,
            "list_reminders": self.list_reminders,
            "cancel_reminder": self.cancel_reminder,
        }

    def list_reminders(self, include_closed=False, limit=10):
        return {"count": len(self.reminders), "reminders": self.reminders[:limit]}

    def cancel_reminder(self, reminder_id):
        self.cancelled.append(reminder_id)
        return {"updated": True, "reminder": {"reminder_id": reminder_id}}

    def create_reminder(self, text, scheduled_at, tone="tono1", metadata=None):
        if self.fail:
            raise RuntimeError("brain caido")
        self.created.append((text, scheduled_at, tone))
        return {"reminder": {"reminder_id": "r-1", "text": text, "scheduled_at": scheduled_at, "tone": tone}}


def llm(estado, fecha="", hora="", texto="", tono="tono1", validado="No", msg="msg"):
    return {
        "ModelName": "Recordatorios",
        "ModelParms": {
            "Estado": estado,
            "Validado": validado,
            "Reminder": {"ReminderId": "", "Texto": texto, "Fecha": fecha, "Hora": hora, "Tono": tono},
        },
        "Message_text": msg,
        "Message_voice": msg,
    }


def run(user_text, llm_json, previous_state=None, brain=None):
    brain = brain or FakeBrain()
    payload = {"user_text": user_text}
    if previous_state is not None:
        payload["previous_state"] = previous_state
    agent = ReminderAgent(payload, brain.api())
    agent.now = lambda: NOW
    agent.set_llm_response(copy.deepcopy(llm_json))
    agent.validateResponse()
    agent.processResponse()
    return agent.build_result(), brain


def state_of(result):
    return result["agent_state"]["ModelParms"]["Estado"]


class ParsingTests(unittest.TestCase):
    def test_formats(self):
        self.assertEqual(parse_date("20-08-2026").day, 20)
        self.assertEqual(parse_date("2026-08-20").month, 8)
        self.assertEqual(parse_date("20/08/2026").year, 2026)
        self.assertIsNone(parse_date("31-02-2026"))
        self.assertIsNone(parse_date("mañana"))
        self.assertEqual(parse_time("9:05").minute, 5)
        self.assertIsNone(parse_time("25:00"))
        self.assertIsNone(parse_time("12:61"))


class CaptureTests(unittest.TestCase):
    def test_greeting_stays_waiting(self):
        result, _ = run("hola", llm("REM_WAITING_REQUEST", msg="Hola, dime"))
        self.assertEqual(state_of(result), "REM_WAITING_REQUEST")
        self.assertEqual(result["reply"], "Hola, dime")

    def test_missing_hour_asks_for_it(self):
        result, _ = run("el 20-08-2026", llm("REM_CONFIRM", fecha="20-08-2026"))
        self.assertEqual(state_of(result), "REM_CAPTURE")
        self.assertIn("hora", result["reply"].lower())

    def test_invalid_date_rejected(self):
        result, _ = run("x", llm("REM_CONFIRM", fecha="31-02-2027", hora="10:00"))
        self.assertEqual(state_of(result), "REM_CAPTURE")

    def test_invalid_hour_rejected(self):
        result, _ = run("x", llm("REM_CONFIRM", fecha="20-08-2027", hora="25:00"))
        self.assertEqual(state_of(result), "REM_CAPTURE")

    def test_past_rejected(self):
        result, _ = run("x", llm("REM_CONFIRM", fecha="10-03-2026", hora="11:00"))
        self.assertEqual(state_of(result), "REM_CAPTURE")
        self.assertIn("pasado", result["reply"])

    def test_valid_goes_to_confirm_without_text(self):
        result, brain = run("x", llm("REM_CONFIRM", fecha="20-08-2027", hora="10:00"))
        self.assertEqual(state_of(result), "REM_CONFIRM")
        self.assertIn("Alarma", result["reply"])
        self.assertEqual(brain.created, [])

    def test_invalid_tone_defaults(self):
        result, _ = run("x", llm("REM_CONFIRM", fecha="20-08-2027", hora="10:00", tono="tono9"))
        self.assertEqual(result["agent_state"]["ModelParms"]["Reminder"]["Tono"], "tono1")

    def test_broken_llm_output_does_not_crash(self):
        for bad in ({}, {"ModelParms": "x"}, {"ModelParms": {"Estado": "FOO", "Reminder": None}}):
            result, _ = run("x", bad)
            self.assertIn(state_of(result), {"REM_CAPTURE", "REM_WAITING_REQUEST"})


class CreationTests(unittest.TestCase):
    def confirm_state(self, **kw):
        base = dict(fecha="20-08-2027", hora="10:00", texto="Reunion", tono="tono2")
        base.update(kw)
        return llm("REM_CONFIRM", validado="Si", **base)

    def test_create_without_prior_confirmation_is_blocked(self):
        result, brain = run("si", llm("REM_CREATE", fecha="20-08-2027", hora="10:00", validado="Si"))
        self.assertEqual(state_of(result), "REM_CONFIRM")
        self.assertEqual(brain.created, [])
        self.assertFalse(result["delete_conversation"])

    def test_create_after_confirmation(self):
        result, brain = run(
            "si",
            llm("REM_CREATE", fecha="20-08-2027", hora="10:00", texto="Reunion", tono="tono2", validado="Si"),
            previous_state=self.confirm_state(),
        )
        self.assertEqual(brain.created, [("Reunion", "2027-08-20 10:00", "tono2")])
        self.assertTrue(result["delete_conversation"])
        self.assertEqual(result["agent_state"]["ModelParms"]["Reminder"]["ReminderId"], "r-1")

    def test_changed_data_requires_new_confirmation(self):
        result, brain = run(
            "mejor a las 11 y si",
            llm("REM_CREATE", fecha="20-08-2027", hora="11:00", texto="Reunion", tono="tono2", validado="Si"),
            previous_state=self.confirm_state(),
        )
        self.assertEqual(state_of(result), "REM_CONFIRM")
        self.assertEqual(brain.created, [])
        self.assertIn("11:00", result["reply"])

    def test_rejecting_summary_keeps_capture(self):
        result, brain = run(
            "no",
            llm("REM_CAPTURE", fecha="20-08-2027", hora="10:00", texto="Reunion", tono="tono2", msg="¿Qué cambio?"),
            previous_state=self.confirm_state(),
        )
        self.assertEqual(state_of(result), "REM_CAPTURE")
        self.assertEqual(result["reply"], "¿Qué cambio?")
        self.assertEqual(brain.created, [])

    def test_brain_failure_is_not_reported_as_created(self):
        result, brain = run(
            "si",
            llm("REM_CREATE", fecha="20-08-2027", hora="10:00", texto="Reunion", tono="tono2", validado="Si"),
            previous_state=self.confirm_state(),
            brain=FakeBrain(fail=True),
        )
        self.assertEqual(state_of(result), "REM_CONFIRM")
        self.assertFalse(result["delete_conversation"])
        self.assertNotIn("creado para", result["reply"])


class ExitTests(unittest.TestCase):
    def test_exit_state(self):
        result, brain = run("adiós", llm("REM_EXIT"))
        self.assertTrue(result["delete_conversation"])
        self.assertEqual(brain.created, [])

    def test_exit_keyword_even_if_llm_ignores_it(self):
        result, _ = run("Salir.", llm("REM_CAPTURE", fecha="20-08-2027", hora="10:00"))
        self.assertTrue(result["delete_conversation"])

    def test_exit_never_creates(self):
        prev = llm("REM_CONFIRM", fecha="20-08-2027", hora="10:00", validado="Si")
        result, brain = run("cancelar", llm("REM_CREATE", fecha="20-08-2027", hora="10:00", validado="Si"), prev)
        self.assertTrue(result["delete_conversation"])
        self.assertEqual(brain.created, [])


def rem(i, when, text):
    return {"reminder_id": i, "scheduled_at": when, "text": text, "status": "pending", "tone": "tono1"}


TWO = [rem("a", "2027-08-20T10:00:00", "Reunion"), rem("b", "2027-08-21T09:30:00", "Dentista")]


class InfoTests(unittest.TestCase):
    def test_list(self):
        result, _ = run("que tengo", llm("REM_INFO_LIST"), brain=FakeBrain(reminders=TWO))
        self.assertIn("20-08-2027 10:00 Reunion", result["reply"])
        self.assertEqual(state_of(result), "REM_WAITING_REQUEST")
        self.assertFalse(result["delete_conversation"])

    def test_list_empty_and_failure(self):
        result, _ = run("x", llm("REM_INFO_LIST"), brain=FakeBrain())
        self.assertIn("No tienes", result["reply"])

        class Broken(FakeBrain):
            def list_reminders(self, **kw):
                raise RuntimeError("x")

        result, _ = run("x", llm("REM_INFO_LIST"), brain=Broken())
        self.assertIn("No he podido", result["reply"])


class CancelTests(unittest.TestCase):
    def test_single_match_asks_confirmation_then_cancels(self):
        brain = FakeBrain(reminders=TWO)
        result, _ = run("cancela el de las 10", llm("REM_CANCEL", fecha="", hora="10:00"), brain=brain)
        self.assertEqual(state_of(result), "REM_CANCEL")
        self.assertIn("Reunion", result["reply"])
        self.assertEqual(brain.cancelled, [])

        result2, _ = run("si", llm("REM_CAPTURE"), previous_state=result["agent_state"], brain=brain)
        self.assertEqual(brain.cancelled, ["a"])
        self.assertTrue(result2["delete_conversation"])

    def test_negative_aborts_even_if_llm_says_exit(self):
        brain = FakeBrain(reminders=TWO)
        first, _ = run("cancela el de las 10", llm("REM_CANCEL", hora="10:00"), brain=brain)
        result, _ = run("no", llm("REM_EXIT"), previous_state=first["agent_state"], brain=brain)
        self.assertEqual(brain.cancelled, [])
        self.assertFalse(result["delete_conversation"])

    def test_ambiguous_lists_then_ordinal_picks(self):
        brain = FakeBrain(reminders=TWO)
        first, _ = run("cancela una", llm("REM_CANCEL"), brain=brain)
        self.assertIn("1)", first["reply"])
        second, _ = run("el segundo", llm("REM_CANCEL"), previous_state=first["agent_state"], brain=brain)
        self.assertIn("Dentista", second["reply"])
        run("vale", llm("REM_CANCEL"), previous_state=second["agent_state"], brain=brain)
        self.assertEqual(brain.cancelled, ["b"])

    def test_only_one_reminder_goes_straight_to_confirmation(self):
        result, _ = run("cancela el recordatorio", llm("REM_CANCEL"), brain=FakeBrain(reminders=TWO[:1]))
        self.assertIn("¿Cancelo", result["reply"])

    def test_nothing_to_cancel(self):
        result, _ = run("cancela el recordatorio", llm("REM_CANCEL"), brain=FakeBrain())
        self.assertIn("No tienes", result["reply"])


class EdgeCaseTests(unittest.TestCase):
    def test_malformed_brain_response_is_not_reported_as_created(self):
        class NoId(FakeBrain):
            def create_reminder(self, **kw):
                return {"reminder": {}}

        prev = llm("REM_CONFIRM", fecha="20-08-2027", hora="10:00", validado="Si")
        result, _ = run(
            "si", llm("REM_CREATE", fecha="20-08-2027", hora="10:00", validado="Si"), prev, brain=NoId()
        )
        self.assertEqual(state_of(result), "REM_CONFIRM")
        self.assertFalse(result["delete_conversation"])

    def test_previous_state_of_another_agent_is_ignored(self):
        other = {"ModelName": "PedidoPienso", "ModelParms": {"Estado": "PP_CONFIRM"}}
        result, brain = run("si", llm("REM_CREATE", fecha="20-08-2027", hora="10:00"), other)
        self.assertEqual(state_of(result), "REM_CONFIRM")
        self.assertEqual(brain.created, [])

    def test_exit_while_confirming(self):
        prev = llm("REM_CONFIRM", fecha="20-08-2027", hora="10:00", validado="Si")
        result, brain = run("salir", llm("REM_CONFIRM", fecha="20-08-2027", hora="10:00"), prev)
        self.assertTrue(result["delete_conversation"])
        self.assertEqual(brain.created, [])

    def test_validated_flag_from_llm_is_not_trusted(self):
        result, brain = run("x", llm("REM_CREATE", fecha="20-08-2027", hora="10:00", validado="Si"))
        self.assertEqual(brain.created, [])
        self.assertEqual(state_of(result), "REM_CONFIRM")


if __name__ == "__main__":
    unittest.main()
