"""Reschedule flow: move an existing reminder to a new date/time.

Brain has no update endpoint, so a move is "create the new one, then cancel
the old one" (in that order, so a failure never loses the alarm).
"""
from . import messages, reminder_queries as queries
from .constants import (
    AFFIRMATIVE,
    KEY_RESCHEDULE_CANDIDATES,
    KEY_RESCHEDULE_TARGET,
    KEY_RESCHEDULE_WHEN,
    NEGATIVE,
    STATE_RESCHEDULE,
)
from .datetime_utils import split_iso
from .flow_common import ReminderPickerMixin
from .text_utils import as_text, normalize_phrase
from .validation import validate_reminder


def _target_ref(item):
    """Compact copy of the reminder being moved, kept in the state between turns."""
    date_text, time_text = split_iso(item.get("scheduled_at"))
    return {
        "id": str(item.get("reminder_id")),
        "label": queries.label(item),
        "text": as_text(item.get("text")),
        "tone": as_text(item.get("tone")) or "tono1",
        "date": date_text,
        "time": time_text,
    }


class RescheduleFlowMixin(ReminderPickerMixin):
    def handle_reschedule_state(self):
        previous = self._previous_parms()
        target = previous.get(KEY_RESCHEDULE_TARGET)
        target = target if isinstance(target, dict) and target.get("id") else None
        pending_when = previous.get(KEY_RESCHEDULE_WHEN)

        if target and pending_when:
            answer = normalize_phrase(self.userMessageText)
            if answer in NEGATIVE:
                self._finish_task(messages.RESCHEDULE_ABORTED)
                return
            if answer in AFFIRMATIVE:
                self._apply_reschedule(target, pending_when)
                return
            # Anything else is treated as a new date/time and re-proposed below.

        if target is None:
            picked = self._select_reminder(
                STATE_RESCHEDULE,
                KEY_RESCHEDULE_CANDIDATES,
                previous.get(KEY_RESCHEDULE_CANDIDATES) or [],
                self._parms()["Target"],  # which reminder the user wants to move
            )
            if picked is None:
                return
            target = _target_ref(picked)

        self._propose_reschedule(target)

    def _propose_reschedule(self, target):
        """Validate the new date/time (missing parts keep the old ones) and ask to confirm."""
        wanted = self._parms()["Reminder"]
        if not wanted["Fecha"] and not wanted["Hora"]:
            self._keep_target(target)
            self.set_message(messages.ASK_NEW_TIME)
            return

        probe = {
            "Fecha": wanted["Fecha"] or target["date"],
            "Hora": wanted["Hora"] or target["time"],
            "Texto": target["text"],
            "Tono": target["tone"],
        }
        result = validate_reminder(probe, self.now())
        self._keep_target(target)
        if not result.ok:
            self.set_message(result.reason)
            return
        self._ask_reschedule_confirmation(target, result.scheduled_at, probe)

    def _keep_target(self, target):
        self._set_state(STATE_RESCHEDULE)
        self._parms()[KEY_RESCHEDULE_TARGET] = target

    def _ask_reschedule_confirmation(self, target, scheduled_at, probe, prefix=""):
        self._keep_target(target)
        self._parms()[KEY_RESCHEDULE_WHEN] = scheduled_at
        self.set_message(*messages.confirm_reschedule(
            target["label"], probe["Fecha"], probe["Hora"], self.now().date(), prefix
        ))

    def _apply_reschedule(self, target, scheduled_at):
        fecha, hora = split_iso(scheduled_at)
        probe = {"Fecha": fecha, "Hora": hora}
        try:
            created = self.brain_api["create_reminder"](
                text=target["text"], scheduled_at=scheduled_at, tone=target["tone"]
            )
            if not ((created or {}).get("reminder") or {}).get("reminder_id"):
                raise ValueError("Brain did not return the created reminder")
        except Exception:
            self._log_error("Could not create the moved reminder")
            self._ask_reschedule_confirmation(
                target, scheduled_at, probe, messages.RESCHEDULE_FAILED_PREFIX
            )
            return

        try:
            self.brain_api["cancel_reminder"](target["id"])
        except Exception:
            self._log_error("Could not cancel the old reminder after moving it")
            self._finish_task(*messages.RESCHEDULE_PARTIAL)
            self.end_conversation()
            return

        self._finish_task(*messages.rescheduled(fecha, hora, self.now().date()))
        self.end_conversation()
