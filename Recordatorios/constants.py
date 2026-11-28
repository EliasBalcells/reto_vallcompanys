"""Constants shared by the Recordatorios agent."""

AGENT_NAME = "Recordatorios"

STATE_WAITING = "REM_WAITING_REQUEST"
STATE_CAPTURE = "REM_CAPTURE"
STATE_CONFIRM = "REM_CONFIRM"
STATE_CREATE = "REM_CREATE"
STATE_INFO_LIST = "REM_INFO_LIST"
STATE_CANCEL = "REM_CANCEL"
STATE_RESCHEDULE = "REM_RESCHEDULE"
STATE_EXIT = "REM_EXIT"

VALID_STATES = frozenset({
    STATE_WAITING, STATE_CAPTURE, STATE_CONFIRM, STATE_CREATE,
    STATE_INFO_LIST, STATE_CANCEL, STATE_RESCHEDULE, STATE_EXIT,
})
EXIT_STATES = frozenset({STATE_EXIT})
INFO_STATES = frozenset({STATE_INFO_LIST})

VALID_TONES = frozenset({"tono1", "tono2", "tono3"})
DEFAULT_TONE = "tono1"

# Extra keys kept in ModelParms during the cancel flow (read from the previous state).
KEY_CANCEL_TARGET = "CancelTarget"
KEY_CANCEL_CANDIDATES = "CancelCandidates"
KEY_RESCHEDULE_TARGET = "RescheduleTarget"  # reminder being moved
KEY_RESCHEDULE_CANDIDATES = "RescheduleCandidates"
KEY_RESCHEDULE_WHEN = "RescheduleWhen"  # proposed "YYYY-MM-DD HH:MM", awaiting confirmation

# state -> keys that mean "a multi-turn flow is in progress"
FLOW_KEYS = {
    STATE_CANCEL: (KEY_CANCEL_TARGET, KEY_CANCEL_CANDIDATES),
    STATE_RESCHEDULE: (KEY_RESCHEDULE_TARGET, KEY_RESCHEDULE_CANDIDATES),
}

MAX_LISTED = 5  # reminders shown on the small watch screen
FETCH_LIMIT = 10  # reminders fetched when searching for one to cancel

# Spoken user input is Spanish; phrases are accent-free and lowercase.
EXIT_PHRASES = frozenset({
    "salir", "salgo", "terminar", "termino", "cancelar", "cancela",
    "quiero salir", "quiero terminar", "quiero cancelar", "cancelar todo",
    "adios", "hasta luego", "nada", "olvidalo", "dejalo",
})
AFFIRMATIVE = frozenset({
    "si", "vale", "ok", "okey", "confirmo", "claro", "adelante", "hazlo",
    "cancelalo", "cancelalo ya", "si cancelalo", "si por favor", "de acuerdo",
})
NEGATIVE = frozenset({
    "no", "no gracias", "mejor no", "dejalo", "olvidalo", "no lo canceles",
})
ORDINALS = {
    "primero": 1, "primer": 1, "primera": 1, "uno": 1,
    "segundo": 2, "segunda": 2, "dos": 2,
    "tercero": 3, "tercer": 3, "tercera": 3, "tres": 3,
    "cuarto": 4, "cuarta": 4, "cuatro": 4,
    "quinto": 5, "quinta": 5, "cinco": 5,
    "ultimo": -1, "ultima": -1,  # -1 means "the last one"
}
