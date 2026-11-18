import requests


def call_llm_json(brain_base_url, brain_token, device_id, prompt_text, previous_state, user_text, model_name, timeout_seconds, logger=None):
    payload = {
        "device_id": device_id,
        "prompt_text": prompt_text,
        "previous_state": previous_state,
        "user_text": user_text,
        "model_name": model_name,
    }

    if logger:
        logger.info("Llamando al LLM del participante via brain | model=%s", model_name)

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
