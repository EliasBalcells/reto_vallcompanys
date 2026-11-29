"""Mini-Brain: replaces Brain for the watch while Brain is down (BRAIN_FUENTE=local).

The watch posts its recorded WAV to SERVER_URL (".../ask") and polls
/watch/reminders/* on the same host. Here we do what Brain does for it:
speech to text (local Whisper), pick the agent, keep each device's conversation
state and answer with {"reply", "user_text"}, which the watch shows on screen.
"""
from mini_brain.web import crear_blueprint  # noqa: F401
