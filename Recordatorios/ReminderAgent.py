"""Conversational agent that creates, lists and cancels watch reminders.

The LLM only interprets what the user says. This code decides the next
state and whether anything is created or cancelled.
"""
import copy
from datetime import datetime

from common.brain_cache import cached_brain_api

from . import messages, reminder_queries as queries
from .cancel_flow import CancelFlowMixin
from .constants import (
    AGENT_NAME,
    DEFAULT_TONE,
    EXIT_PHRASES,
    EXIT_STATES,
    FETCH_LIMIT,
    FLOW_KEYS,
    INFO_STATES,
    MAX_LISTED,
    STATE_CANCEL,
    STATE_CAPTURE,
    STATE_CONFIRM,
    STATE_CREATE,
    STATE_EXIT,
    STATE_RESCHEDULE,
    STATE_WAITING,
    VALID_STATES,
    VALID_TONES,
)
from .reminder_state import default_reminder, default_state, default_target, normalize_response
from .reschedule_flow import RescheduleFlowMixin
from .text_utils import normalize_phrase
from .validation import MISSING_BOTH, reminder_key, validate_reminder

GREETING = "Hola. Dime que recordatorio quieres crear o consultar."


class ReminderAgent(CancelFlowMixin, RescheduleFlowMixin):
    AGENT_NAME = AGENT_NAME
    EXIT_STATES = EXIT_STATES
    INFO_STATES = INFO_STATES
    VALID_STATES = VALID_STATES
    VALID_TONES = VALID_TONES
    DEFAULT_TONE = DEFAULT_TONE

    def __init__(self, payload, brain_api, logger=None):
        self.payload = payload or {}
        self.brain_api = cached_brain_api(
            brain_api,
            reads=("list_reminders",),
            writes=("create_reminder", "cancel_reminder"),
        )
        self.logger = logger

        self.userMessageText = (self.payload.get("user_text") or "").strip()
        self.prevState = self.load_previous_state()
        self.chatGPTResponse = self.prevState
        self.delete_conversation_requested = False
        self._create_authorized = False
        self._prefetch_reminders()

    def _prefetch_reminders(self):
        """Load the active reminders while the LLM thinks (duplicate check, cancel, move)."""
        if hasattr(self.brain_api, "prefetch"):
            self.brain_api.prefetch("list_reminders", include_closed=False, limit=FETCH_LIMIT)

    # ------------------------------------------------------------------
    # Template plumbing
    # ------------------------------------------------------------------
    def end_conversation(self):
        """Ask Brain to delete the conversation context after this response."""
        self.delete_conversation_requested = True

    def build_default_reminder(self):
        return default_reminder()

    def build_default_state(self):
        return default_state(GREETING)

    def load_previous_state(self):
        previous_state = self.payload.get("previous_state")
        if not isinstance(previous_state, dict):
            return self.build_default_state()
        if str(previous_state.get("ModelName") or "").strip() != self.AGENT_NAME:
            return self.build_default_state()
        return previous_state

    def set_llm_response(self, llm_response):
        self.chatGPTResponse = llm_response

    def now(self):
        return datetime.now()

    def set_message(self, text, voice_text=None):
        message_text = (text or "").strip() or "Indicame que necesitas."
        message_voice = (voice_text or message_text).strip() or message_text
        self.chatGPTResponse["Message_text"] = message_text
        self.chatGPTResponse["Message_voice"] = message_voice

    def build_result(self):
        reply = (self.chatGPTResponse.get("Message_text") or "").strip()
        voice_reply = (self.chatGPTResponse.get("Message_voice") or reply).strip() or reply
        return {
            "reply": reply,
            "voice_reply": voice_reply,
            "delete_conversation": self.delete_conversation_requested,
            "agent_state": self.chatGPTResponse,
        }

    def should_end_conversation_after_create(self, created_result):
        return True

    # ------------------------------------------------------------------
    # Small shared helpers
    # ------------------------------------------------------------------
    def validateReminder(self, reminder):
        return validate_reminder(reminder, self.now())

    def _parms(self):
        return self.chatGPTResponse["ModelParms"]

    def _previous_parms(self):
        parms = self.prevState.get("ModelParms") if isinstance(self.prevState, dict) else None
        return parms if isinstance(parms, dict) else {}

    def _user_wants_exit(self):
        return normalize_phrase(self.userMessageText) in EXIT_PHRASES

    def _log_error(self, text):
        if self.logger:
            self.logger.exception(text)

    def _set_state(self, state, validated="No"):
        parms = self._parms()
        parms["Estado"] = state
        parms["Validado"] = validated

    def _finish_task(self, message, voice=None, reset=True):
        """Return to idle. `reset` also clears the fields of the finished task."""
        self._set_state(STATE_WAITING)
        if reset:
            parms = self._parms()
            parms["Reminder"] = default_reminder()
            parms["Target"] = default_target()
        self.set_message(message, voice)

    def _has_duplicate(self, reminder):
        """True if another active reminder is at the same time (best effort)."""
        try:
            return queries.has_reminder_at(self.brain_api, reminder["Fecha"], reminder["Hora"])
        except Exception:
            self._log_error("Could not check for duplicate reminders")
            return False

    def _show_summary(self, check_duplicate=False):
        reminder = self._parms()["Reminder"]
        duplicate = check_duplicate and self._has_duplicate(reminder)
        self.set_message(*messages.summary(reminder, self.now().date(), duplicate))

    # ------------------------------------------------------------------
    # validateResponse: the state machine
    # ------------------------------------------------------------------
    def validateResponse(self):
        self._create_authorized = False
        previous = copy.deepcopy(self.prevState) if isinstance(self.prevState, dict) else {}
        self.chatGPTResponse = normalize_response(self.chatGPTResponse, previous)
        parms = self._parms()
        proposed = parms["Estado"]

        previous_parms = previous.get("ModelParms") or {}
        previous_state = previous_parms.get("Estado")
        in_flow = previous_state in FLOW_KEYS and any(
            previous_parms.get(key) for key in FLOW_KEYS[previous_state]
        )

        # Inside a cancel/move flow a plain "no" is answered by the code, not the LLM.
        if self._user_wants_exit() or (proposed in EXIT_STATES and not in_flow):
            parms["Estado"] = STATE_EXIT
        elif in_flow:
            parms["Estado"] = previous_state
        elif proposed in INFO_STATES or proposed in (STATE_CANCEL, STATE_RESCHEDULE):
            return
        else:
            self._validate_capture(previous_parms, proposed)

    def _validate_capture(self, previous_parms, proposed):
        """Decide between capture, confirm and create for a reminder being built."""
        parms = self._parms()
        reminder = parms["Reminder"]
        result = self.validateReminder(reminder)

        if not result.ok:
            nothing_yet = (
                result.problem == MISSING_BOTH
                and not reminder["Texto"]
                and proposed == STATE_WAITING
            )
            parms["Estado"] = STATE_WAITING if nothing_yet else STATE_CAPTURE
            if not (nothing_yet and self.chatGPTResponse["Message_text"]):
                self.set_message(result.reason)
            return

        # "Unchanged" = the user saw this exact summary and answered it.
        current_key = (result.scheduled_at, reminder["Texto"], reminder["Tono"])
        previous_key = reminder_key(previous_parms.get("Reminder"), self.now())
        unchanged = previous_parms.get("Estado") == STATE_CONFIRM and previous_key == current_key

        if proposed == STATE_CREATE and unchanged:
            self._set_state(STATE_CREATE, validated="Si")
            self._create_authorized = True
        elif proposed == STATE_CAPTURE and unchanged:
            # Summary rejected without a new value.
            parms["Estado"] = STATE_CAPTURE
            if not self.chatGPTResponse["Message_text"]:
                self.set_message(messages.ASK_CHANGE)
        else:
            self._set_state(STATE_CONFIRM, validated="Si")
            self._show_summary(check_duplicate=True)

    # ------------------------------------------------------------------
    # processResponse: side effects
    # ------------------------------------------------------------------
    def processResponse(self):
        state = self._parms()["Estado"]

        if state in EXIT_STATES:
            self.end_conversation()
            self.set_message(messages.GOODBYE)
        elif state in INFO_STATES:
            self.handle_info_state()
        elif state == STATE_CANCEL:
            self.handle_cancel_state()
        elif state == STATE_RESCHEDULE:
            self.handle_reschedule_state()
        elif state == STATE_CREATE:
            self._create_confirmed_reminder()

    def _create_confirmed_reminder(self):
        parms = self._parms()
        reminder = parms["Reminder"]

        # Only validateResponse may authorize a creation (user confirmed this exact summary).
        if not (self._create_authorized and parms["Validado"] == "Si"):
            self._set_state(STATE_CONFIRM, validated="Si")
            self._show_summary()
            return

        try:
            created = self.createReminder(reminder)
        except Exception:
            self._log_error("Could not create the reminder")
            self._set_state(STATE_CONFIRM)
            self.set_message(*messages.CREATE_FAILED)
            return

        self._finish_task(*messages.created(reminder, self.now().date()), reset=False)
        if self.should_end_conversation_after_create(created):
            self.end_conversation()

    def createReminder(self, reminder):
        result = self.validateReminder(reminder)
        if not result.ok:
            raise ValueError(result.reason)

        response = self.brain_api["create_reminder"](
            text=reminder["Texto"],
            scheduled_at=result.scheduled_at,
            tone=reminder["Tono"],
        )
        created = (response or {}).get("reminder")
        if not isinstance(created, dict) or not created.get("reminder_id"):
            raise ValueError("Brain did not return the created reminder")
        reminder["ReminderId"] = str(created["reminder_id"])
        return response

    # ------------------------------------------------------------------
    # Optional: list reminders
    # ------------------------------------------------------------------
    def handle_info_state(self):
        try:
            items = queries.fetch_active(self.brain_api, MAX_LISTED)
        except Exception:
            self._log_error("Could not list reminders")
            self._finish_task(messages.LIST_FAILED, reset=False)
            return

        if not items:
            self._finish_task(messages.NO_REMINDERS, reset=False)
            return
        shown = queries.numbered(items[:MAX_LISTED])
        self._finish_task(*messages.listing(len(items), shown), reset=False)
