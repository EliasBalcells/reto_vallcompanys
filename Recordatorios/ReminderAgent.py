"""Conversational agent that creates, lists and cancels watch reminders.

The LLM only interprets what the user says. This code decides the next
state and whether anything is created or cancelled.
"""
import copy
from datetime import datetime

from . import messages, reminder_queries as queries
from .constants import (
    AGENT_NAME,
    DEFAULT_TONE,
    EXIT_PHRASES,
    EXIT_STATES,
    AFFIRMATIVE,
    FETCH_LIMIT,
    INFO_STATES,
    KEY_CANCEL_CANDIDATES,
    KEY_CANCEL_TARGET,
    MAX_LISTED,
    NEGATIVE,
    STATE_CANCEL,
    STATE_CAPTURE,
    STATE_CONFIRM,
    STATE_CREATE,
    STATE_EXIT,
    STATE_WAITING,
    VALID_STATES,
    VALID_TONES,
)
from .reminder_state import default_reminder, default_state, normalize_response
from .text_utils import normalize_phrase
from .validation import MISSING_BOTH, reminder_key, validate_reminder

GREETING = "Hola. Dime que recordatorio quieres crear o consultar."


class ReminderAgent:
    AGENT_NAME = AGENT_NAME
    EXIT_STATES = EXIT_STATES
    INFO_STATES = INFO_STATES
    VALID_STATES = VALID_STATES
    VALID_TONES = VALID_TONES
    DEFAULT_TONE = DEFAULT_TONE

    def __init__(self, payload, brain_api, logger=None):
        self.payload = payload or {}
        self.brain_api = brain_api
        self.logger = logger

        self.userMessageText = (self.payload.get("user_text") or "").strip()
        self.prevState = self.load_previous_state()
        self.chatGPTResponse = self.prevState
        self.delete_conversation_requested = False
        self._create_authorized = False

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

    def _finish_task(self, message, voice=None):
        self._set_state(STATE_WAITING)
        self.set_message(message, voice)

    def _show_summary(self):
        self.set_message(*messages.summary(self._parms()["Reminder"]))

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
        in_cancel_flow = previous_parms.get("Estado") == STATE_CANCEL and bool(
            previous_parms.get(KEY_CANCEL_TARGET) or previous_parms.get(KEY_CANCEL_CANDIDATES)
        )

        # During a cancellation a plain "no" is answered by the code, not the LLM.
        if self._user_wants_exit() or (proposed in EXIT_STATES and not in_cancel_flow):
            parms["Estado"] = STATE_EXIT
        elif in_cancel_flow:
            parms["Estado"] = STATE_CANCEL
        elif proposed in INFO_STATES or proposed == STATE_CANCEL:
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
            self._show_summary()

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

        self._finish_task(*messages.created(reminder))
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
            self._finish_task(messages.LIST_FAILED)
            return

        if not items:
            self._finish_task(messages.NO_REMINDERS)
            return
        shown = queries.numbered(items[:MAX_LISTED])
        self._finish_task(*messages.listing(len(items), shown))

    # ------------------------------------------------------------------
    # Optional: cancel a reminder (find it, confirm, cancel)
    # ------------------------------------------------------------------
    def handle_cancel_state(self):
        previous = self._previous_parms()
        pending = previous.get(KEY_CANCEL_TARGET)
        if isinstance(pending, dict) and pending.get("id"):
            self._answer_cancel_confirmation(pending)
        else:
            self._find_reminder_to_cancel(previous.get(KEY_CANCEL_CANDIDATES) or [])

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

    def _find_reminder_to_cancel(self, previous_candidates):
        try:
            items = queries.fetch_active(self.brain_api, FETCH_LIMIT)
        except Exception:
            self._log_error("Could not list reminders")
            self._finish_task(messages.LIST_FAILED)
            return
        if not items:
            self._finish_task(messages.NO_REMINDERS)
            return

        target, matches, candidates = None, None, items
        if previous_candidates:
            # The user saw a numbered list: "the second one" refers to it.
            by_id = {str(r.get("reminder_id")): r for r in items}
            listed = [by_id[c["id"]] for c in previous_candidates if c.get("id") in by_id]
            target = queries.pick_by_ordinal(self.userMessageText, listed)
            candidates = listed or items

        if target is None:
            matches = queries.filter_by_fields(candidates, self._parms()["Reminder"])
            if matches is not None and len(matches) == 1:
                target = matches[0]
            elif matches is None and len(candidates) == 1:
                target = candidates[0]

        if target is not None:
            self._ask_cancel_confirmation(
                {"id": str(target.get("reminder_id")), "label": queries.label(target)}
            )
        elif matches:
            self._ask_which_to_cancel(matches, messages.INTRO_MANY_MATCHES)
        elif matches is not None:
            self._ask_which_to_cancel(items, messages.INTRO_NO_MATCH)
        else:
            self._ask_which_to_cancel(items, messages.INTRO_ALL)

    def _ask_which_to_cancel(self, items, intro):
        self._set_state(STATE_CANCEL)
        self._parms()[KEY_CANCEL_CANDIDATES] = queries.candidate_refs(items)
        self.set_message(*messages.ask_which(intro, queries.numbered(items[:MAX_LISTED])))

    def _ask_cancel_confirmation(self, pending, prefix=""):
        self._set_state(STATE_CANCEL)
        self._parms()[KEY_CANCEL_TARGET] = pending
        self.set_message(*messages.confirm_cancel(pending["label"], prefix))
