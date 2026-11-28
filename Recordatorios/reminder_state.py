"""Builders and normalizers for the agent state (the JSON exchanged with the LLM)."""
from .constants import AGENT_NAME, DEFAULT_TONE, STATE_CAPTURE, STATE_WAITING, VALID_STATES
from .text_utils import as_text


def default_reminder():
    return {"ReminderId": "", "Texto": "", "Fecha": "", "Hora": "", "Tono": DEFAULT_TONE}


def default_target():
    """Criteria describing an existing reminder (used when moving one)."""
    return {"Texto": "", "Fecha": "", "Hora": ""}


def default_state(greeting):
    return {
        "ModelName": AGENT_NAME,
        "ModelParms": {
            "Estado": STATE_WAITING,
            "Validado": "No",
            "Reminder": default_reminder(),
            "Target": default_target(),
        },
        "Message_text": greeting,
        "Message_voice": greeting,
    }


def _merge_fields(defaults, *sources):
    """Overlay the known keys of each dict source onto `defaults`, as clean text."""
    fields = dict(defaults)
    for source in sources:
        if isinstance(source, dict):
            fields.update({key: source[key] for key in fields if key in source})
    return {key: as_text(value) for key, value in fields.items()}


def normalize_response(response, previous):
    """Return a well-formed state from a possibly broken LLM response.

    Reminder/Target fields missing from the response fall back to the previous
    state. `Validado` is always reset: only our own code may set it.
    """
    response = response if isinstance(response, dict) else {}
    model_parms = response.get("ModelParms")
    model_parms = model_parms if isinstance(model_parms, dict) else {}
    previous_parms = previous.get("ModelParms") if isinstance(previous, dict) else None
    previous_parms = previous_parms if isinstance(previous_parms, dict) else {}

    estado = as_text(model_parms.get("Estado"))
    return {
        "ModelName": AGENT_NAME,
        "ModelParms": {
            "Estado": estado if estado in VALID_STATES else STATE_CAPTURE,
            "Validado": "No",
            "Reminder": _merge_fields(
                default_reminder(), previous_parms.get("Reminder"), model_parms.get("Reminder")
            ),
            "Target": _merge_fields(
                default_target(), previous_parms.get("Target"), model_parms.get("Target")
            ),
        },
        "Message_text": as_text(response.get("Message_text")),
        "Message_voice": as_text(response.get("Message_voice")),
    }
