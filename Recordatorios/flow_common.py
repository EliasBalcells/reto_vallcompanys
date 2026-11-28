"""Shared logic for flows that act on an existing reminder (cancel, reschedule).

Mixin: expects the host agent to provide brain_api, userMessageText, _parms(),
_set_state(), _finish_task(), _log_error() and set_message().
"""
from . import messages, reminder_queries as queries
from .constants import FETCH_LIMIT, MAX_LISTED


class ReminderPickerMixin:
    def _select_reminder(self, state, candidates_key, previous_candidates, criteria):
        """Return the chosen active reminder, or None after replying to the user.

        When several reminders fit, asks which one and stores the numbered list
        under `candidates_key` so the next turn can answer "the second one".
        """
        try:
            items = queries.fetch_active(self.brain_api, FETCH_LIMIT)
        except Exception:
            self._log_error("Could not list reminders")
            self._finish_task(messages.LIST_FAILED, reset=False)
            return None
        if not items:
            self._finish_task(messages.NO_REMINDERS)
            return None

        target, matches = queries.find_target(
            items, previous_candidates, self.userMessageText, criteria
        )
        if target is not None:
            return target

        if matches:
            intro, shown = messages.INTRO_MANY_MATCHES, matches
        elif matches is not None:
            intro, shown = messages.INTRO_NO_MATCH, items
        else:
            intro, shown = messages.INTRO_ALL, items
        self._set_state(state)
        self._parms()[candidates_key] = queries.candidate_refs(shown)
        self.set_message(*messages.ask_which(intro, queries.numbered(shown[:MAX_LISTED])))
        return None
