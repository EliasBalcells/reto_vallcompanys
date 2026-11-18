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

    def validateResponse(self):
        raise NotImplementedError(
            "Implementa validateResponse para validar datos y estados."
        )

    def processResponse(self):
        raise NotImplementedError(
            "Implementa processResponse para procesar datos."
        )

    def validateReminder(self, reminder):
        # TODO participantes:
        # 1. Validar que la fecha tenga formato correcto.
        # 2. Validar que la hora tenga formato correcto.
        # 3. Validar que el recordatorio quede en el futuro.
        # 4. Ajustar y normalizar el tono si hace falta.
        # 5. Permitir consulta o cancelacion por criterios mas naturales.
        # 6. Ajustar mensajes pensando en la pantalla pequena del reloj.
        raise NotImplementedError(
            "Implementa validateReminder para validar los datos del recordatorio."
        )

    def handle_info_state(self):
        model_parms = self.chatGPTResponse["ModelParms"]
        model_parms["Validado"] = "No"
        model_parms["Estado"] = "REM_CAPTURE"

        # TODO participantes:
        # Implementar aqui la consulta opcional de recordatorios existentes.
        # Podeis apoyaros en brain_api["list_reminders"](...).
        self.set_message(
            "Consulta de recordatorios no implementada todavia."
        )

    def createReminder(self, reminder):
        # TODO participantes:
        # 1. Convertir Fecha + Hora al formato final esperado por brain:
        #    YYYY-MM-DD HH:MM
        # 2. Llamar a brain_api["create_reminder"](...)
        raise NotImplementedError(
            "Implementa createReminder() para crear el recordatorio real en brain."
        )

    def handle_cancel_state(self):
        model_parms = self.chatGPTResponse["ModelParms"]
        model_parms["Validado"] = "No"
        model_parms["Estado"] = "REM_CAPTURE"

        # TODO participantes:
        # Implementar aqui la cancelacion opcional de recordatorios.
        # Podeis apoyaros en brain_api["cancel_reminder"](...).
        self.set_message(
            "Cancelacion de recordatorios no implementada todavia."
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
