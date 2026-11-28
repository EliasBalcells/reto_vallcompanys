"""Shared fakes and builders for the agent tests."""
import copy
from datetime import datetime

from Recordatorios.ReminderAgent import ReminderAgent

NOW = datetime(2026, 3, 10, 12, 0)


class FakeBrain:
    def __init__(self, fail=False, reminders=None, cancel_fails=False):
        self.created = []
        self.cancelled = []
        self.fail = fail
        self.cancel_fails = cancel_fails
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
        if self.cancel_fails:
            raise RuntimeError("cancel failed")
        self.cancelled.append(reminder_id)
        return {"updated": True, "reminder": {"reminder_id": reminder_id}}

    def create_reminder(self, text, scheduled_at, tone="tono1", metadata=None):
        if self.fail:
            raise RuntimeError("brain caido")
        self.created.append((text, scheduled_at, tone))
        return {"reminder": {"reminder_id": "r-1", "text": text, "scheduled_at": scheduled_at, "tone": tone}}


def llm(estado, fecha="", hora="", texto="", tono="tono1", validado="No", msg="msg", target=None):
    return {
        "ModelName": "Recordatorios",
        "ModelParms": {
            "Estado": estado,
            "Validado": validado,
            "Reminder": {"ReminderId": "", "Texto": texto, "Fecha": fecha, "Hora": hora, "Tono": tono},
            "Target": target or {"Texto": "", "Fecha": "", "Hora": ""},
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


def rem(reminder_id, when, text, tone="tono1"):
    return {"reminder_id": reminder_id, "scheduled_at": when, "text": text, "status": "pending", "tone": tone}


TWO = [rem("a", "2027-08-20T10:00:00", "Reunion"), rem("b", "2027-08-21T09:30:00", "Dentista")]
