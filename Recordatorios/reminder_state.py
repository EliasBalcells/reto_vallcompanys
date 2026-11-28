"""Builders and normalizers for the agent state (the JSON exchanged with the LLM)."""
from .constants import AGENT_NAME, DEFAULT_TONE, STATE_CAPTURE, STATE_WAITING, VALID_STATES
from .text_utils import as_text


def default_reminder():
    return {"ReminderId": "", "Texto": "", "Fecha": "", "Hora": "", "Tono": DEFAULT_TONE}


def default_state(greeting):
    return {
        "ModelName": AGENT_NAME,
        "ModelParms": {
            "Estado": STATE_WAITING,
            "Validado": "No",
            "Reminder": default_reminder(),
        },
        "Message_text": greeting,
        "Message_voice": greeting,
    }


def normalize_response(response, previous):
    """Return a well-formed state from a possibly broken LLM response.

    Reminder fields missing from the response fall back to the previous state.
    `Validado` is always reset: only our own code may set it.
    """
    response = response if isinstance(response, dict) else {}
    model_parms = response.get("ModelParms")
    model_parms = model_parms if isinstance(model_parms, dict) else {}

    fields = default_reminder()
    previous_parms = previous.get("ModelParms") if isinstance(previous, dict) else None
    sources = (
        (previous_parms or {}).get("Reminder") if isinstance(previous_parms, dict) else None,
        model_parms.get("Reminder"),
    )
    for source in sources:
        if isinstance(source, dict):
            fields.update({key: source[key] for key in fields if key in source})

    estado = as_text(model_parms.get("Estado"))
    return {
        "ModelName": AGENT_NAME,
        "ModelParms": {
            "Estado": estado if estado in VALID_STATES else STATE_CAPTURE,
            "Validado": "No",
            "Reminder": {key: as_text(value) for key, value in fields.items()},
        },
        "Message_text": as_text(response.get("Message_text")),
        "Message_voice": as_text(response.get("Message_voice")),
    }
