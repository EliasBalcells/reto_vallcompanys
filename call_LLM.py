import json
import os
import re

import requests

# LLM_PROVIDER=anthropic: se llama a Claude directamente (clave en ANTHROPIC_API_KEY) en vez
# del LLM de Brain. Misma entrada y misma salida: el JSON del agente. Sin la variable, Brain.
MODELO_POR_DEFECTO = "claude-opus-5-5"

_INSTRUCCION_JSON = (
    "\n\nFormato de respuesta: devuelve ÚNICAMENTE el objeto JSON del estado actualizado, "
    "sin texto antes ni después y sin bloques de código."
)


def _extraer_json(texto):
    """Primer objeto JSON del texto (tolera bloques ```json por si acaso)."""
    texto = texto.strip()
    texto = re.sub(r"^```(?:json)?\s*|\s*```$", "", texto)
    inicio = texto.find("{")
    if inicio < 0:
        raise ValueError("el LLM no devolvió JSON")
    objeto, _ = json.JSONDecoder().raw_decode(texto[inicio:])
    if not isinstance(objeto, dict):
        raise ValueError("el LLM no devolvió un objeto JSON")
    return objeto


def _call_anthropic(prompt_text, previous_state, user_text, timeout_seconds, logger=None):
    import anthropic  # solo si se usa este proveedor

    client = anthropic.Anthropic(timeout=timeout_seconds)  # ANTHROPIC_API_KEY del entorno
    contenido = (
        "Estado previo (JSON):\n"
        + json.dumps(previous_state or {}, ensure_ascii=False)
        + "\n\nMensaje del usuario:\n"
        + (user_text or "")
    )
    # Claude Opus 5.5 con esfuerzo bajo: es una actualización de JSON, no un razonamiento largo.
    # fallbacks="default": si un clasificador de seguridad rechaza la petición, la API la
    # reintenta sola con el modelo de respaldo adecuado (beta server-side-fallback).
    response = client.beta.messages.create(
        model=os.environ.get("LLM_MODEL", MODELO_POR_DEFECTO),
        max_tokens=16000,
        system=prompt_text + _INSTRUCCION_JSON,
        messages=[{"role": "user", "content": contenido}],
        output_config={"effort": os.environ.get("LLM_EFFORT", "low")},
        betas=["server-side-fallback-2026-07-01"],
        extra_body={"fallbacks": "default"},
    )
    if response.stop_reason == "refusal":
        raise ValueError("el LLM ha rechazado la petición")
    texto = "".join(b.text for b in response.content if b.type == "text")
    if logger:
        logger.info("LLM Anthropic | modelo=%s | tokens_salida=%s", response.model, response.usage.output_tokens)
    return _extraer_json(texto)


def call_llm_json(brain_base_url, brain_token, device_id, prompt_text, previous_state, user_text, timeout_seconds, logger=None):
    if os.environ.get("LLM_PROVIDER", "").lower() == "anthropic":
        if logger:
            logger.info("Llamando al LLM del participante via Anthropic (Brain no disponible)")
        return _call_anthropic(prompt_text, previous_state, user_text, timeout_seconds, logger)

    payload = {
        "device_id": device_id,
        "prompt_text": prompt_text,
        "previous_state": previous_state,
        "user_text": user_text,
    }

    if logger:
        logger.info("Llamando al LLM del participante via brain")

    response = requests.post(
        brain_base_url.rstrip("/") + "/participant_api/llm",
        headers={
            "X-Brain-Participant-Token": brain_token,
            "X-Brain-Register-Token": brain_token,
            "X-Device-Id": device_id,
            "Content-Type": "application/json",
        },
        json=payload,
        timeout=timeout_seconds,
    )
    response.raise_for_status()
    body = response.json()
    llm_json = body.get("llm_json")
    if not isinstance(llm_json, dict):
        raise ValueError("brain no devolvio un llm_json valido")
    return llm_json
