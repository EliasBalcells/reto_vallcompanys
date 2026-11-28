"""
Proves del backend Flask sense rellotge (Persona 4).

Simula Brain: fa POST a /agent amb `selected_agent`, `user_text` i el
`previous_state` que va tornant l'agent, de manera que la conversa continua
com al rellotge real.

IMPORTANT: el cicle real crida el LLM de Brain abans de validateResponse(),
aixi que cal `app.py` en marxa (i DEVICE_ID correcte a config.py).

Usos (des de l'arrel del repo, amb l'interpret on heu instal.lat requirements):

    python scripts/prova_agent.py health
    python scripts/prova_agent.py smoke
    python scripts/prova_agent.py chat PedidoPienso
    python scripts/prova_agent.py chat Recordatorios
    python scripts/prova_agent.py guio scripts/guions/pinso_basic.json
    python scripts/prova_agent.py farms            # granges reals per a la demo

Opcions: --url http://127.0.0.1:5000  (per defecte, el LOCAL_PORT de config.py)
         --device ratonX              (per defecte, el DEVICE_ID de config.py)

Format d'un guio JSON:
    {"agent": "PedidoPienso", "torns": ["quiero un pedido", "salir"]}
"""

import argparse
import json
import os
import sys

import requests

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

import config  # noqa: E402  (despres d'afegir ROOT al path)

AGENTS = ("PedidoPienso", "Recordatorios")


def post_agent(base_url, device_id, agent, user_text, previous_state):
    payload = {
        "device_id": device_id,
        "agent": agent,
        "selected_agent": agent,
        "user_text": user_text,
        "previous_state": previous_state,
    }
    response = requests.post(
        base_url.rstrip("/") + "/agent",
        json=payload,
        timeout=config.HTTP_TIMEOUT_SECONDS + 15,
    )
    try:
        body = response.json()
    except ValueError:
        body = {"reply": f"(resposta no JSON) {response.text[:300]}"}
    return response.status_code, body


def print_turn(user_text, status, body):
    print(f"\n> TU:    {user_text}")
    print(f"< AGENT: {body.get('reply')}   [HTTP {status}]")
    state = body.get("agent_state") or {}
    parms = state.get("ModelParms") or {}
    if parms:
        print(f"  estat={parms.get('Estado')} validat={parms.get('Validado')}")
    if body.get("delete_conversation"):
        print("  (delete_conversation = True: l'agent ha tancat)")


def run_turns(base_url, device_id, agent, turns, interactive):
    previous_state = None
    index = 0
    while True:
        if interactive:
            try:
                user_text = input("\n> TU: ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                return 0
            if not user_text:
                continue
        else:
            if index >= len(turns):
                return 0
            user_text = turns[index]
            index += 1

        status, body = post_agent(base_url, device_id, agent, user_text, previous_state)
        if not interactive:
            print_turn(user_text, status, body)
        else:
            print(f"< AGENT: {body.get('reply')}   [HTTP {status}]")
            state = (body.get("agent_state") or {}).get("ModelParms") or {}
            if state:
                print(f"  estat={state.get('Estado')} validat={state.get('Validado')}")

        if status >= 500:
            print("  !! HTTP 5xx: mira el log de Flask")
        previous_state = body.get("agent_state") or previous_state
        if body.get("delete_conversation"):
            previous_state = None
            print("  (conversa tancada; el pròxim torn comença de zero)")


def cmd_health(args):
    response = requests.get(args.url.rstrip("/") + "/health", timeout=10)
    data = response.json()
    print(json.dumps(data, indent=2, ensure_ascii=False))
    problems = []
    if data.get("device_id") == "ratonX":
        problems.append("device_id encara és 'ratonX' (posa el de l'adhesiu)")
    if "<<" in str(data.get("public_endpoint_url")) or not str(
        data.get("public_endpoint_url")
    ).endswith("/agent"):
        problems.append("public_endpoint_url no és una URL d'ngrok acabada en /agent")
    for problem in problems:
        print("AVÍS:", problem)
    return 1 if problems else 0


def cmd_smoke(args):
    """Casos que no arriben al LLM ni a validateResponse: comproven el cablejat."""
    failures = 0

    def check(name, cond, detail=""):
        nonlocal failures
        print(("OK   " if cond else "FALLA"), name, detail)
        failures += 0 if cond else 1

    base = args.url.rstrip("/")
    health = requests.get(base + "/health", timeout=10)
    check("GET /health respon 200", health.status_code == 200)

    r = requests.post(base + "/agent", json={"selected_agent": "PedidoPienso"}, timeout=10)
    check("sense user_text", "No he recibido texto" in r.text, r.text[:80])

    r = requests.post(base + "/agent", json={"user_text": "hola"}, timeout=10)
    check("sense selected_agent", "No he recibido selected_agent" in r.text, r.text[:80])

    r = requests.post(
        base + "/agent",
        json={"selected_agent": "Inventat", "user_text": "hola"},
        timeout=10,
    )
    body = r.json()
    check(
        "agent desconegut tanca la conversa",
        body.get("delete_conversation") is True,
        body.get("reply", "")[:80],
    )
    print("\nSmoke:", "tot OK" if not failures else f"{failures} fallades")
    return 1 if failures else 0


def cmd_chat(args):
    print(f"Xat amb {args.agent} via {args.url} (Ctrl+C per sortir)")
    return run_turns(args.url, args.device, args.agent, None, interactive=True)


def cmd_guio(args):
    with open(args.fitxer, encoding="utf-8") as handle:
        script = json.load(handle)
    print(f"Guió {args.fitxer} -> {script['agent']}")
    return run_turns(args.url, args.device, script["agent"], script["torns"], False)


def cmd_farms(args):
    """Llista granges (inclou no vigents) directament de l'API de participant."""
    headers = {
        "X-Brain-Participant-Token": config.BRAIN_TOKEN,
        "X-Brain-Register-Token": config.BRAIN_TOKEN,
        "X-Device-Id": args.device,
    }
    url = config.BRAIN_BASE_URL.rstrip("/") + "/participant_api/farms"
    response = requests.get(
        url,
        params={"device_id": args.device, "vigente_only": 0},
        headers=headers,
        timeout=config.HTTP_TIMEOUT_SECONDS,
    )
    response.raise_for_status()
    farms = response.json()
    if isinstance(farms, dict):
        farms = farms.get("farms") or farms.get("items") or farms.get("data") or farms
    print(json.dumps(farms, indent=2, ensure_ascii=False))
    return 0


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--url", default=f"http://127.0.0.1:{config.LOCAL_PORT}")
    parser.add_argument("--device", default=config.DEVICE_ID)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("health").set_defaults(func=cmd_health)
    sub.add_parser("smoke").set_defaults(func=cmd_smoke)
    chat = sub.add_parser("chat")
    chat.add_argument("agent", choices=AGENTS)
    chat.set_defaults(func=cmd_chat)
    guio = sub.add_parser("guio")
    guio.add_argument("fitxer")
    guio.set_defaults(func=cmd_guio)
    sub.add_parser("farms").set_defaults(func=cmd_farms)

    args = parser.parse_args()
    try:
        sys.exit(args.func(args))
    except requests.ConnectionError:
        print("No puc connectar amb", args.url, "- està arrencat app.py?")
        sys.exit(2)


if __name__ == "__main__":
    main()
