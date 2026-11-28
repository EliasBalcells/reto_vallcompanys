"""Cancel flow: find the reminder, ask for confirmation, then cancel it in brain."""
from . import messages, reminder_queries as queries
from .constants import (
    AFFIRMATIVE,
    KEY_CANCEL_CANDIDATES,
    KEY_CANCEL_TARGET,
    NEGATIVE,
    STATE_CANCEL,
)
from .flow_common import ReminderPickerMixin
from .text_utils import normalize_phrase


class CancelFlowMixin(ReminderPickerMixin):
    def handle_cancel_state(self):
        previous = self._previous_parms()
        pending = previous.get(KEY_CANCEL_TARGET)
        if isinstance(pending, dict) and pending.get("id"):
            self._answer_cancel_confirmation(pending)
            return

        target = self._select_reminder(
            STATE_CANCEL,
            KEY_CANCEL_CANDIDATES,
            previous.get(KEY_CANCEL_CANDIDATES) or [],
            self._parms()["Reminder"],  # what the user said about the reminder
        )
        if target is not None:
            self._ask_cancel_confirmation(
                {"id": str(target.get("reminder_id")), "label": queries.label(target)}
            )

    def _answer_cancel_confirmation(self, pending):
        answer = normalize_phrase(self.userMessageText)
        if answer in NEGATIVE:
            self._finish_task(messages.CANCEL_ABORTED)
            return
        if answer not in AFFIRMATIVE:
            self._ask_cancel_confirmation(pending)
            return

        try:
            response = self.brain_api["cancel_reminder"](pending["id"])
            if not (response or {}).get("updated", True):
                raise ValueError("Brain did not update the reminder")
        except Exception:
            self._log_error("Could not cancel the reminder")
            self._ask_cancel_confirmation(pending, messages.CANCEL_FAILED_PREFIX)
            return

        self._finish_task(messages.CANCELLED)
        self.end_conversation()

    def _ask_cancel_confirmation(self, pending, prefix=""):
        self._set_state(STATE_CANCEL)
        self._parms()[KEY_CANCEL_TARGET] = pending
        self.set_message(*messages.confirm_cancel(pending["label"], prefix))
