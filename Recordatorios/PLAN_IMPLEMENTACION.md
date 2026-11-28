# Pla d'implementació: agent Recordatorios

Branca: `feat/recordatorios`. Fitxers que toquem: `Recordatorios/ReminderAgent.py`, `Recordatorios/ReminderPrompt.py` i fitxers nous dins `Recordatorios/` (mai `app.py`).

## Estructura de mòduls

| Fitxer | Responsabilitat |
|---|---|
| `ReminderAgent.py` | Orquestració: màquina d'estats, efectes (crear, llistar, cancel·lar) |
| `constants.py` | Estats, tons, frases de sortida/confirmació, límits |
| `validation.py` | `validate_reminder` (data, hora, futur, to) i `reminder_key` |
| `reminder_state.py` | Estat per defecte i normalització de la resposta de l'LLM |
| `reminder_queries.py` | Llistar actius, etiquetes, ordinals, filtres i detecció de duplicats |
| `cancel_flow.py` | Flux de cancel·lació (mixin) |
| `reschedule_flow.py` | Flux de reprogramació (mixin) |
| `flow_common.py` | Cerca/tria del recordatori, comú a cancel·lar i reprogramar |
| `datetime_utils.py`, `text_utils.py` | Utilitats pures de data/hora i text |
| `messages.py` | Missatges d'usuari (castellà) |
| `tests/` | Tests unitaris sense xarxa (`unittest`) |

Codi i comentaris en anglès; només els missatges per a l'usuari i el prompt són en castellà.

## Principi de disseny

L'LLM només **interpreta** el que diu l'usuari (extreu text, data, hora, to, intenció). El **codi decideix**:
estat següent, si es crea o no, i què es mostra. No ens fiem de `Validado` ni de l'estat que proposa l'LLM.

Cicle per petició (ja el fa `app.py`): `set_llm_response` → `validateResponse()` → `processResponse()` → `build_result()`.

## Contracte intern

- `self.prevState`: estat anterior (no es modifica; és la nostra font de veritat per saber si ja s'havia mostrat la confirmació).
- `self.chatGPTResponse`: proposta de l'LLM; la normalitzem i la modifiquem.
- `Reminder`: `{ReminderId, Texto, Fecha, Hora, Tono}`.
- Format intern després de validar: `scheduled_at = "YYYY-MM-DD HH:MM"`.

## Fase 1: obligatori (regles 1–6)

### 1.1 Normalització de la resposta (`validateResponse`)
- Si falta estructura (`ModelParms`, `Reminder`, etc.) o no és un `dict`: reconstruir des de `build_default_state()` conservant el que es pugui del `prevState`.
- Forçar `ModelName = "Recordatorios"`.
- `Estado` fora de `VALID_STATES` → tornar a `REM_CAPTURE`.
- Camps de `Reminder` sempre `str`; `Texto` pot ser `""`.
- Tono: si no és `tono1/2/3` → `tono1` (regla 4).

### 1.2 Validació (`validateReminder`)
Retorna `(ok, scheduled_at, motiu)`.
- **Data**: acceptar `DD-MM-YYYY`, `YYYY-MM-DD`, `DD/MM/YYYY`; comprovar que existeix de debò (`datetime.strptime`, no regex; rebutja 31-02).
- **Hora**: acceptar `HH:MM`, `H:MM`, `HH:MM:SS`; rang real.
- **Futur**: `scheduled_at > ara` (regla 3). Si és passat: motiu clar i es manté `REM_CAPTURE`.
- Falta data o hora → demanar només el que falta. Text buit **no** és dada que falti.

### 1.3 Màquina d'estats (decidida pel codi)

| Estat proposat per LLM | Condició | Estat resultant |
|---|---|---|
| `REM_EXIT` (o paraula clau salir/terminar/cancelar sol) | sempre | `REM_EXIT` |
| `REM_CAPTURE` / `WAITING` | dades incompletes o invàlides | `REM_CAPTURE` + pregunta |
| qualsevol amb dades vàlides | no s'havia confirmat | `REM_CONFIRM` + resum |
| `REM_CREATE` | `prevState` era `REM_CONFIRM` **amb les mateixes dades** | `REM_CREATE` |
| `REM_CREATE` | no venia de confirmació o l'usuari ha canviat una dada | `REM_CONFIRM` (torna a demanar) |

Punt crític: el LLM pot saltar-se la confirmació. Comparem `prevState` vs resposta; només creem si venia de `REM_CONFIRM` i data/hora/text/to no han canviat (regla 5).

### 1.4 Creació (`processResponse` + `createReminder`)
- `REM_CREATE`: tornar a validar, construir `scheduled_at`, cridar `brain_api["create_reminder"](text, scheduled_at, tone)`.
- Guardar `ReminderId` de `resultado["reminder"]["reminder_id"]`.
- Missatge final curt i `end_conversation()` (`should_end_conversation_after_create` ja retorna `True`).
- Si Brain falla (excepció): **no** dir que s'ha creat; tornar a `REM_CONFIRM` amb missatge d'error i deixar reintentar.
- `REM_EXIT`: `end_conversation()`. En captura/confirmació/error mai es crea res.

### 1.5 Prompt (`ReminderPrompt.py`)
- Exemples curts (few-shot) de data+hora concretes, sense text, to explícit, correcció d'una dada, confirmació «sí/vale/confirmo», sortida.
- Instruir: format de sortida `Fecha = DD-MM-YYYY`, `Hora = HH:MM` (24 h).
- Que l'LLM no posi `REM_CREATE` si l'usuari no ha confirmat el resum (tot i que el codi ho protegeix).
- Missatges curts per a la pantalla del rellotge.

### 1.6 Missatges
Frases breus (`Message_text`) i veu encara més curta (`Message_voice`). Resum tipus: «20-08-2026 15:00, "Reunión", tono1. ¿Lo creo?».

## Fase 2: opcionals

1. **Expressions naturals** («en 10 minutos», «mañana a las 9», «esta tarde»). L'LLM ja rep data/hora actuals (`app.py`), així que les resol i torna `Fecha`/`Hora` concretes; el codi igualment les valida. Cal definir al prompt convencions: «esta tarde» → 17:00 si no hi ha hora, «mañana a las 9» → 09:00, hores 1–7 sense matís → pm.
2. **Consultar** (`REM_INFO_LIST`, `handle_info_state`): `list_reminders(limit=5)`, resumir 3–5 línies amb data/hora i text. Si no hi ha cap: dir-ho. Després tornar a `REM_WAITING_REQUEST`.
3. **Cancel·lar** (`REM_CANCEL`, `handle_cancel_state`): llistar actius, resoldre quin (ordinal «el segundo», hora o text), **demanar confirmació abans de cancel·lar**, cridar `cancel_reminder(reminder_id)`. L'LLM no coneix els IDs, així que el codi recupera la llista (no fiem de l'estat que retorna l'LLM per guardar candidats).

## Fase 3: proves (sense rellotge)

`Recordatorios/tests/test_reminder_agent.py` amb `unittest` (sense dependències noves):
- `brain_api` fals (guarda crides a `create_reminder`) i respostes LLM simulades (dicts).
- Casos: data vàlida/ inexistent (31-02) / passada / hora 25:00; sense text; tono invàlid → tono1; LLM proposa `REM_CREATE` sense confirmació → no crea; confirmació correcta → crea 1 vegada amb `YYYY-MM-DD HH:MM`; canvi de dada després del resum → torna a confirmar; Brain llança excepció → no anuncia creació; sortir → `delete_conversation = True`; estructura trencada de l'LLM no peta.
- Prova de punta a punta opcional: `curl` a `localhost:5000/agent` (necessita Brain per l'LLM) i després prova real amb el rellotge un cop `DEVICE_ID` i ngrok estiguin configurats.

## Ordre de treball

1. `validateReminder` + helpers de parsing/format (pur, testejable).
2. `validateResponse` (normalització + màquina d'estats).
3. `processResponse` + `createReminder`.
4. Prompt amb exemples.
5. Tests unitaris i repàs de les 6 regles obligatòries.
6. Commit i PR a `main`.
7. Opcionals: naturals → consulta → cancel·lació.

## Fase 4: extres (fets)

- **Reprogramar** (`REM_RESCHEDULE`): crea el nou i després cancel·la l'antic, amb confirmació.
- **Avís de duplicat**: avisa si ja hi ha una alarma a la mateixa hora.
- **Veu natural**: la veu diu «mañana a las 10:00»; la pantalla manté el format compacte.

Resum complet del treball: [RESUM_TREBALL.md](RESUM_TREBALL.md).

## Checklist regles obligatòries

- [x] 1. Crear amb data+hora, text opcional (alarma sense text)
- [x] 2. Data i hora vàlides, format `YYYY-MM-DD HH:MM`
- [x] 3. Mai al passat
- [x] 4. Tons `tono1/2/3`, per defecte `tono1`
- [x] 5. Resum + confirmació abans de crear
- [x] 6. Sortir en qualsevol moment (`end_conversation()`)

## Riscos coneguts

- L'hora «actual» és la de l'ordinador (`datetime.now()` a `app.py`); si la màquina no és en hora d'Espanya, els relatius i el «futur» es desviaran.
- Només un servidor pot estar registrat per `DEVICE_ID`: provar en local amb tests/`curl` i fer servir el rellotge per torns amb l'equip.
- No fer commit de `config.py` amb la URL d'ngrok personal.
