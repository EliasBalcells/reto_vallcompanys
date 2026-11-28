import copy
import re
import unicodedata
from datetime import datetime

from .datetime_utils import (
    build_scheduled_at,
    format_date,
    format_time,
    parse_date,
    parse_time,
)


class ReminderAgent:
    AGENT_NAME = "Recordatorios"
    EXIT_STATES = {"REM_EXIT"}
    INFO_STATES = {"REM_INFO_LIST"}
    VALID_STATES = {
        "REM_WAITING_REQUEST",
        "REM_CAPTURE",
        "REM_CONFIRM",
        "REM_CREATE",
        "REM_INFO_LIST",
        "REM_CANCEL",
        "REM_EXIT",
    }
    VALID_TONES = {"tono1", "tono2", "tono3"}
    DEFAULT_TONE = "tono1"
    EXIT_PHRASES = {
        "salir", "salgo", "terminar", "termino", "cancelar", "cancela",
        "quiero salir", "quiero terminar", "quiero cancelar", "cancelar todo",
        "adios", "hasta luego", "nada", "olvidalo", "dejalo",
    }

    def __init__(self, payload, brain_api, logger=None):
        self.payload = payload or {}
        self.brain_api = brain_api
        self.logger = logger

        self.userMessageText = (self.payload.get("user_text") or "").strip()
        self.prevState = self.load_previous_state()
        self.chatGPTResponse = self.prevState
        self.delete_conversation_requested = False

    def end_conversation(self):
        """Solicita a Brain que elimine el contexto al terminar esta respuesta."""
        self.delete_conversation_requested = True

    def build_default_reminder(self):
        return {
            "ReminderId": "",
            "Texto": "",
            "Fecha": "",
            "Hora": "",
            "Tono": "tono1",
        }

    def build_default_state(self):
        return {
            "ModelName": self.AGENT_NAME,
            "ModelParms": {
                "Estado": "REM_WAITING_REQUEST",
                "Validado": "No",
                "Reminder": self.build_default_reminder(),
            },
            "Message_text": "Hola. Dime que recordatorio quieres crear o consultar.",
            "Message_voice": "Hola. Dime que recordatorio quieres crear o consultar.",
        }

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

    # ------------------------------------------------------------------
    # Normalizacion de la respuesta del LLM
    # ------------------------------------------------------------------
    @staticmethod
    def _as_text(value):
        return "" if value is None else str(value).strip()

    @staticmethod
    def _normalize_phrase(text):
        text = unicodedata.normalize("NFD", (text or "").lower())
        text = "".join(c for c in text if unicodedata.category(c) != "Mn")
        return re.sub(r"[^a-z0-9 ]", "", text).strip()

    def _user_wants_exit(self):
        return self._normalize_phrase(self.userMessageText) in self.EXIT_PHRASES

    def _ensure_structure(self, previous):
        """Deja `chatGPTResponse` con la estructura esperada, aunque el LLM falle."""
        response = self.chatGPTResponse
        if not isinstance(response, dict):
            response = {}

        model_parms = response.get("ModelParms")
        if not isinstance(model_parms, dict):
            model_parms = {}

        base = self.build_default_reminder()
        previous_reminder = (previous.get("ModelParms") or {}).get("Reminder")
        if isinstance(previous_reminder, dict):
            base.update({k: previous_reminder[k] for k in base if k in previous_reminder})
        llm_reminder = model_parms.get("Reminder")
        if isinstance(llm_reminder, dict):
            base.update({k: llm_reminder[k] for k in base if k in llm_reminder})
        reminder = {k: self._as_text(v) for k, v in base.items()}

        estado = self._as_text(model_parms.get("Estado"))
        if estado not in self.VALID_STATES:
            estado = "REM_CAPTURE"

        self.chatGPTResponse = {
            "ModelName": self.AGENT_NAME,
            "ModelParms": {
                "Estado": estado,
                "Validado": "No",
                "Reminder": reminder,
            },
            "Message_text": self._as_text(response.get("Message_text")),
            "Message_voice": self._as_text(response.get("Message_voice")),
        }
        return self.chatGPTResponse["ModelParms"]

    # ------------------------------------------------------------------
    # Validacion del recordatorio
    # ------------------------------------------------------------------
    def validateReminder(self, reminder):
        """Valida y normaliza `reminder` in situ.

        Devuelve {"ok", "scheduled_at", "problem", "reason"}. `problem` es
        "fecha", "hora", "ambos" o "pasado" cuando ok es False.
        """
        tone = self._as_text(reminder.get("Tono")).lower()
        reminder["Tono"] = tone if tone in self.VALID_TONES else self.DEFAULT_TONE
        reminder["Texto"] = self._as_text(reminder.get("Texto"))

        raw_date = self._as_text(reminder.get("Fecha"))
        raw_time = self._as_text(reminder.get("Hora"))
        if not raw_date and not raw_time:
            return self._invalid("ambos", "Dime la fecha y la hora.")

        date_value = parse_date(raw_date) if raw_date else None
        time_value = parse_time(raw_time) if raw_time else None

        if raw_date and date_value is None:
            return self._invalid(
                "fecha", "No entiendo la fecha. Dímela así: 20-08-2026."
            )
        if raw_time and time_value is None:
            return self._invalid("hora", "No entiendo la hora. Dímela así: 15:00.")
        if date_value is None:
            return self._invalid("fecha", "¿Qué día?")
        if time_value is None:
            return self._invalid("hora", "¿A qué hora?")

        reminder["Fecha"] = format_date(date_value)
        reminder["Hora"] = format_time(time_value)

        if datetime.combine(date_value, time_value) <= self.now():
            return self._invalid(
                "pasado", "Esa fecha y hora ya han pasado. ¿Para cuándo lo programo?"
            )

        return {
            "ok": True,
            "scheduled_at": build_scheduled_at(date_value, time_value),
            "problem": "",
            "reason": "",
        }

    @staticmethod
    def _invalid(problem, reason):
        return {"ok": False, "scheduled_at": "", "problem": problem, "reason": reason}

    def _reminder_key(self, reminder_data):
        """Clave comparable (instante, texto, tono) de un recordatorio valido."""
        if not isinstance(reminder_data, dict):
            return None
        probe = {k: self._as_text(reminder_data.get(k)) for k in self.build_default_reminder()}
        result = self.validateReminder(probe)
        if not result["ok"]:
            return None
        return (result["scheduled_at"], probe["Texto"], probe["Tono"])

    def _summary(self, reminder):
        when = f"{reminder['Fecha']} {reminder['Hora']}"
        if reminder["Texto"]:
            return (
                f'{when}: "{reminder["Texto"]}" ({reminder["Tono"]}). ¿Lo creo?',
                f'Recordatorio el {reminder["Fecha"]} a las {reminder["Hora"]}: '
                f'{reminder["Texto"]}. ¿Lo creo?',
            )
        return (
            f"Alarma {when} ({reminder['Tono']}). ¿La creo?",
            f'Alarma el {reminder["Fecha"]} a las {reminder["Hora"]}. ¿La creo?',
        )

    # ------------------------------------------------------------------
    # Maquina de estados (decide el codigo, no el LLM)
    # ------------------------------------------------------------------
    def validateResponse(self):
        self._create_authorized = False
        previous = copy.deepcopy(self.prevState) if isinstance(self.prevState, dict) else {}
        model_parms = self._ensure_structure(previous)
        reminder = model_parms["Reminder"]
        proposed = model_parms["Estado"]

        previous_parms = previous.get("ModelParms") or {}
        in_cancel_flow = previous_parms.get("Estado") == "REM_CANCEL" and bool(
            previous_parms.get("CancelTarget") or previous_parms.get("CancelCandidates")
        )

        # Dentro de una cancelacion, un "no" lo interpreta el codigo, no el LLM.
        wants_exit = self._user_wants_exit() or (
            proposed in self.EXIT_STATES and not in_cancel_flow
        )
        if wants_exit:
            model_parms["Estado"] = "REM_EXIT"
            return

        if in_cancel_flow:
            model_parms["Estado"] = "REM_CANCEL"
            return

        if proposed in self.INFO_STATES or proposed == "REM_CANCEL":
            return


        previous_state = previous_parms.get("Estado")
        previous_key = self._reminder_key(previous_parms.get("Reminder"))

        result = self.validateReminder(reminder)

        if not result["ok"]:
            nothing_yet = (
                result["problem"] == "ambos"
                and not reminder["Texto"]
                and proposed == "REM_WAITING_REQUEST"
            )
            model_parms["Estado"] = "REM_WAITING_REQUEST" if nothing_yet else "REM_CAPTURE"
            if nothing_yet and self.chatGPTResponse["Message_text"]:
                return
            self.set_message(result["reason"])
            return

        current_key = (result["scheduled_at"], reminder["Texto"], reminder["Tono"])
        unchanged = previous_state == "REM_CONFIRM" and previous_key == current_key

        if proposed == "REM_CREATE" and unchanged:
            model_parms["Estado"] = "REM_CREATE"
            model_parms["Validado"] = "Si"
            self._create_authorized = True
            return

        if proposed == "REM_CAPTURE" and unchanged:
            # El usuario ha rechazado el resumen sin dar un dato nuevo.
            model_parms["Estado"] = "REM_CAPTURE"
            if not self.chatGPTResponse["Message_text"]:
                self.set_message("¿Qué quieres cambiar?")
            return

        model_parms["Estado"] = "REM_CONFIRM"
        model_parms["Validado"] = "Si"
        text, voice = self._summary(reminder)
        self.set_message(text, voice)

    def processResponse(self):
        model_parms = self.chatGPTResponse["ModelParms"]
        estado = model_parms["Estado"]

        if estado in self.EXIT_STATES:
            self.end_conversation()
            self.set_message("Hasta luego.")
            return

        if estado in self.INFO_STATES:
            self.handle_info_state()
            return

        if estado == "REM_CANCEL":
            self.handle_cancel_state()
            return

        if estado != "REM_CREATE":
            return

        reminder = model_parms["Reminder"]
        if not (getattr(self, "_create_authorized", False) and model_parms["Validado"] == "Si"):
            model_parms["Estado"] = "REM_CONFIRM"
            text, voice = self._summary(reminder)
            self.set_message(text, voice)
            return

        try:
            created = self.createReminder(reminder)
        except Exception:
            if self.logger:
                self.logger.exception("No se pudo crear el recordatorio")
            model_parms["Estado"] = "REM_CONFIRM"
            model_parms["Validado"] = "No"
            self.set_message(
                "No he podido crear el recordatorio. ¿Lo intento de nuevo?",
                "No he podido crearlo. ¿Lo intento de nuevo?",
            )
            return

        self.set_message(
            f"Recordatorio creado para el {reminder['Fecha']} {reminder['Hora']}.",
            f"Listo. Te avisaré el {reminder['Fecha']} a las {reminder['Hora']}.",
        )
        model_parms["Estado"] = "REM_WAITING_REQUEST"
        model_parms["Validado"] = "No"
        if self.should_end_conversation_after_create(created):
            self.end_conversation()

    def createReminder(self, reminder):
        result = self.validateReminder(reminder)
        if not result["ok"]:
            raise ValueError(result["reason"])

        response = self.brain_api["create_reminder"](
            text=reminder["Texto"],
            scheduled_at=result["scheduled_at"],
            tone=reminder["Tono"],
        )
        created = (response or {}).get("reminder")
        if not isinstance(created, dict) or not created.get("reminder_id"):
            raise ValueError("Brain no devolvio el recordatorio creado")
        reminder["ReminderId"] = str(created["reminder_id"])
        return response

    # ------------------------------------------------------------------
    # Consultar y cancelar (opcionales)
    # ------------------------------------------------------------------
    AFFIRMATIVE = {"si", "vale", "ok", "okey", "confirmo", "claro", "adelante", "hazlo",
                   "cancelalo", "cancelalo ya", "si cancelalo", "si por favor", "de acuerdo"}
    NEGATIVE = {"no", "no gracias", "mejor no", "dejalo", "olvidalo", "no lo canceles"}
    ORDINALS = {
        "primero": 1, "primer": 1, "primera": 1, "uno": 1,
        "segundo": 2, "segunda": 2, "dos": 2,
        "tercero": 3, "tercer": 3, "tercera": 3, "tres": 3,
        "cuarto": 4, "cuarta": 4, "cuatro": 4,
        "quinto": 5, "quinta": 5, "cinco": 5,
        "ultimo": -1, "ultima": -1,
    }
    MAX_LISTED = 5

    def _fetch_active(self, limit):
        response = self.brain_api["list_reminders"](include_closed=False, limit=limit)
        items = [r for r in (response or {}).get("reminders", []) if isinstance(r, dict)]
        items.sort(key=lambda r: str(r.get("scheduled_at") or ""))
        return items

    @staticmethod
    def _split_scheduled(value):
        """'2026-08-20T15:00:00' -> ('20-08-2026', '15:00'); si no parsea, (texto, '')."""
        try:
            parsed = datetime.fromisoformat(str(value))
            return format_date(parsed), format_time(parsed)
        except ValueError:
            return str(value or ""), ""

    def _label(self, item):
        date_text, time_text = self._split_scheduled(item.get("scheduled_at"))
        when = f"{date_text} {time_text}".strip()
        text = self._as_text(item.get("text"))
        return f"{when} {text}".strip() if text else f"{when} (alarma)"

    def _numbered(self, items):
        return "; ".join(f"{i}) {self._label(r)}" for i, r in enumerate(items, 1))

    def _finish_task(self, message, voice=None):
        model_parms = self.chatGPTResponse["ModelParms"]
        model_parms["Estado"] = "REM_WAITING_REQUEST"
        model_parms["Validado"] = "No"
        self.set_message(message, voice)

    def handle_info_state(self):
        try:
            items = self._fetch_active(limit=self.MAX_LISTED)
        except Exception:
            if self.logger:
                self.logger.exception("No se pudieron consultar los recordatorios")
            self._finish_task("No he podido consultar tus recordatorios.")
            return

        if not items:
            self._finish_task("No tienes recordatorios pendientes.")
            return
        listing = self._numbered(items[: self.MAX_LISTED])
        self._finish_task(f"Tienes {len(items)}: {listing}.", f"Tienes {len(items)} recordatorios.")

    def _pick_by_ordinal(self, text, candidates):
        words = self._normalize_phrase(text).split()
        if not words or len(words) > 4:
            return None
        for word in words:
            number = self.ORDINALS.get(word) or (int(word) if word.isdigit() else None)
            if number == -1:
                return candidates[-1] if candidates else None
            if number and 1 <= number <= len(candidates):
                return candidates[number - 1]
        return None

    def _filter_by_reminder_fields(self, candidates, reminder):
        date_value = parse_date(reminder.get("Fecha"))
        time_value = parse_time(reminder.get("Hora"))
        wanted_text = self._normalize_phrase(reminder.get("Texto"))
        if not (date_value or time_value or wanted_text):
            return None

        matches = []
        for item in candidates:
            item_date, item_time = self._split_scheduled(item.get("scheduled_at"))
            if date_value and item_date != format_date(date_value):
                continue
            if time_value and item_time != format_time(time_value):
                continue
            if wanted_text and wanted_text not in self._normalize_phrase(item.get("text")):
                continue
            matches.append(item)
        return matches

    def _ask_which(self, model_parms, items, intro):
        shown = items[: self.MAX_LISTED]
        model_parms["Estado"] = "REM_CANCEL"
        model_parms["Validado"] = "No"
        model_parms["CancelCandidates"] = [
            {"id": str(r.get("reminder_id")), "label": self._label(r)} for r in shown
        ]
        self.set_message(f"{intro} {self._numbered(shown)}. ¿Cuál?", f"{intro} ¿Cuál cancelo?")

    def handle_cancel_state(self):
        model_parms = self.chatGPTResponse["ModelParms"]
        previous_parms = (self.prevState or {}).get("ModelParms") if isinstance(self.prevState, dict) else {}
        previous_parms = previous_parms if isinstance(previous_parms, dict) else {}
        pending = previous_parms.get("CancelTarget")
        previous_candidates = previous_parms.get("CancelCandidates") or []
        answer = self._normalize_phrase(self.userMessageText)

        # 1) Esperando confirmacion del recordatorio a cancelar.
        if isinstance(pending, dict) and pending.get("id"):
            if answer in self.NEGATIVE:
                self._finish_task("Vale, no lo cancelo.")
                return
            if answer not in self.AFFIRMATIVE:
                self._ask_confirm(model_parms, pending)
                return
            try:
                response = self.brain_api["cancel_reminder"](pending["id"])
                if not (response or {}).get("updated", True):
                    raise ValueError("Brain no actualizo el recordatorio")
            except Exception:
                if self.logger:
                    self.logger.exception("No se pudo cancelar el recordatorio")
                self._ask_confirm(model_parms, pending, "No he podido cancelarlo. ")
                return
            self._finish_task("Recordatorio cancelado.")
            self.end_conversation()
            return

        # 2) Buscar cual quiere cancelar.
        try:
            items = self._fetch_active(limit=10)
        except Exception:
            if self.logger:
                self.logger.exception("No se pudieron consultar los recordatorios")
            self._finish_task("No he podido consultar tus recordatorios.")
            return
        if not items:
            self._finish_task("No tienes recordatorios pendientes.")
            return

        target = None
        by_id = {str(r.get("reminder_id")): r for r in items}
        if previous_candidates:
            listed = [by_id[c["id"]] for c in previous_candidates if c.get("id") in by_id]
            target = self._pick_by_ordinal(self.userMessageText, listed)
            candidates = listed or items
        else:
            candidates = items

        matches = None
        if target is None:
            matches = self._filter_by_reminder_fields(candidates, model_parms["Reminder"])
            if matches is not None and len(matches) == 1:
                target = matches[0]
            elif matches is None and len(candidates) == 1:
                target = candidates[0]

        if target is not None:
            pending = {"id": str(target.get("reminder_id")), "label": self._label(target)}
            self._ask_confirm(model_parms, pending)
            return

        if matches:
            self._ask_which(model_parms, matches, "Varios coinciden:")
        elif matches is not None:
            self._ask_which(model_parms, items, "No encuentro ese. Tienes:")
        else:
            self._ask_which(model_parms, items, "Tienes:")

    def _ask_confirm(self, model_parms, pending, prefix=""):
        model_parms["Estado"] = "REM_CANCEL"
        model_parms["Validado"] = "No"
        model_parms["CancelTarget"] = pending
        self.set_message(
            f"{prefix}¿Cancelo {pending['label']}?", f"{prefix}¿Lo cancelo?"
        )

    def should_end_conversation_after_create(self, created_result):
        return True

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
