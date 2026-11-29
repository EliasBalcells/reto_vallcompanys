"""Speech to text with local Whisper (faster-whisper). The model loads once, on first use."""
import io
import os
import re
import threading

_modelo = None
_lock = threading.Lock()

# "base" (~150 MB) is fast on a laptop CPU; WHISPER_MODEL=small is more accurate but slower.
_PROMPT = "Granja, pienso, silo, lote, kilos, toneladas, pedido, recordatorio, Los Almendros, El Robledal."


def _cargar():
    global _modelo
    with _lock:
        if _modelo is None:
            from faster_whisper import WhisperModel

            _modelo = WhisperModel(os.environ.get("WHISPER_MODEL", "base"), device="cpu", compute_type="int8")
    return _modelo


# Words Whisper tends to confuse in this domain ("silo uno" -> "siglo I").
_CORRECCIONES = [
    (re.compile(r"\bsiglos?\s+(I{1,3}|IV|V)\b"), lambda m: "silo " + str(["I", "II", "III", "IV", "V"].index(m.group(1)) + 1)),
    (re.compile(r"\bsiglo(s?)\b", re.IGNORECASE), lambda m: "silo" + m.group(1)),
]


def corregir(texto):
    for patron, sustituto in _CORRECCIONES:
        texto = patron.sub(sustituto, texto)
    return texto


def transcribir(wav_bytes):
    segmentos, _ = _cargar().transcribe(
        io.BytesIO(wav_bytes), language="es", beam_size=1, vad_filter=True, initial_prompt=_PROMPT
    )
    return corregir(" ".join(s.text.strip() for s in segmentos).strip())
