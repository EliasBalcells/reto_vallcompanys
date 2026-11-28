# Recordatorios: resum del que s'ha fet

Agent de recordatoris del rellotge (reto HackEPS). Treball fet a les branques `feat/recordatorios` (PR #3, ja fusionat) i `feat/recordatorios-extras` (extres).

## Cronologia

1. **Anàlisi i repartiment de feina** entre 4 persones (PedidoPienso conversa, validacions, Recordatorios, integració/demo).
2. **Entorn:** entorn virtual `.venv` (Flask 3.0.3, requests 2.32.3). `config.py` local amb `DEVICE_ID = "raton13"` i la URL d'ngrok (no es commita).
3. **Pla** a `PLAN_IMPLEMENTACION.md`.
4. **Fase obligatòria** (PR #3): crear, validar, confirmar, sortir.
5. **Opcionals** (PR #3): consultar i cancel·lar.
6. **Refactor modular** + comentaris en anglès + tests (PR #3).
7. **Extres** (aquesta branca): reprogramar, avís de duplicats, veu natural.

## Què fa l'agent

| Funció | Detall |
|---|---|
| Crear | Data + hora (text opcional → alarma). Format enviat a Brain: `YYYY-MM-DD HH:MM` |
| Validar | Data/hora reals, sempre futur; tons `tono1..3` (per defecte `tono1`) |
| Confirmar | Resum abans de crear; només es crea si l'usuari ha confirmat **exactament** l'últim resum |
| Sortir | «salir», «cancelar», «terminar»… tanquen la conversa en qualsevol moment |
| Naturals | «dentro de 10 minutos», «mañana a las 9» (els resol l'LLM, el codi els valida) |
| Consultar | Llista fins a 5 recordatoris actius |
| Cancel·lar | Per hora, text o ordinal («el segundo»), amb confirmació |
| **Reprogramar** (extra) | «mueve el de las 10 a las 11»: crea el nou i després cancel·la l'antic; confirma abans; si només dius l'hora/data conserva l'altra |
| **Avís de duplicat** (extra) | Si ja tens una alarma a la mateixa hora, ho avisa (es pot crear igualment) |
| **Veu natural** (extra) | Veu: «mañana a las 10:00», «el 20 de agosto»; pantalla: format compacte `DD-MM-YYYY HH:MM` |

**Principi de disseny:** l'LLM només interpreta; el codi decideix estat i efectes. `Validado` de l'LLM no es fa servir.

## Mòduls (`Recordatorios/`)

| Fitxer | Responsabilitat |
|---|---|
| `ReminderAgent.py` | Orquestració: màquina d'estats i creació |
| `cancel_flow.py` | Flux de cancel·lació (mixin) |
| `reschedule_flow.py` | Flux de reprogramació (mixin) |
| `flow_common.py` | Cerca/tria del recordatori (comú a cancel·lar i reprogramar) |
| `reminder_queries.py` | Llistar, etiquetes, ordinals, filtres, duplicats |
| `validation.py` | `validate_reminder`, `reminder_key` |
| `reminder_state.py` | Estat per defecte i normalització de la resposta de l'LLM |
| `constants.py` | Estats, tons, frases de sortida/confirmació, límits |
| `messages.py` | Missatges d'usuari (castellà) |
| `datetime_utils.py`, `text_utils.py` | Utilitats pures |
| `ReminderPrompt.py` | Prompt de l'LLM (format, exemples, estats) |
| `tests/` | Tests unitaris sense xarxa |

Codi i comentaris en anglès; només missatges d'usuari i prompt en castellà.

## Com provar-ho

```bash
.venv/bin/python -m unittest discover -s Recordatorios/tests -t .
```

Prova real: `ngrok http 5000` → URL a `config.py` (`PUBLIC_ENDPOINT_URL`, amb `/agent`) → `.venv/bin/python app.py`. Servidor registrat a Brain com `raton13`.

## A tenir en compte

- **Falta provar-ho amb el rellotge físic** (que l'alarma soni).
- Només un servidor pot estar registrat per `DEVICE_ID`: coordinar-se amb l'equip.
- L'hora «actual» és la de l'ordinador; ha de ser hora d'Espanya.
- «cancelar» sol surt de l'agent (així ho demana la guia); per cancel·lar un recordatori: «cancela el de las 10».
- La reprogramació no és atòmica (Brain no té endpoint d'edició): si falla l'últim pas es dirà que l'antic continua actiu.
- `config.py` no s'ha de commitar (valors locals).
- Pendent opcional: interfície del rellotge (`watch_chatbot/`).
