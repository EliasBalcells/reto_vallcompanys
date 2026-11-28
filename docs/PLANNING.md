# Planning HackEPS — Repte Vall Companys (4 persones)

Document intern per dividir la feina. Revisat contra aquest repo, que és el fork públic [EliasBalcells/reto_vallcompanys](https://github.com/EliasBalcells/reto_vallcompanys) de la plantilla [Vallcompanys-IA/reto_vallcompanys](https://github.com/Vallcompanys-IA/reto_vallcompanys) (branca `main`). L'esborrany parlava d'[EliasBalcells/Hackeps-vallchat](https://github.com/EliasBalcells/Hackeps-vallchat): aquest repo no existeix. L'URL que s'entrega és la d'aquest fork, que ja és públic.

Les regles, amb la cita i el checkbox de seguiment, són a [REGLES.md](REGLES.md). Com arrencar Flask, ngrok i `config.py` és a [SETUP.md](SETUP.md).

**Prioritat absoluta:** les regles obligatòries dels dos agents. El firmware del rellotge ja funciona per al mínim; la interfície visual és només desempat i no compensa un agent que falli.

**Idioma del producte:** castellà (veu, text a pantalla i respostes). Aquest planning va en català.

---

## 1. Què diu realment la base (resum)

Peça que ja ve feta i **no s'ha de tocar** per al mínim obligatori:

- **Rellotge** (firmware ESP32-S3 a `watch_chatbot/`): grava àudio, l'envia, mostra i reprodueix la resposta, sona alarmes. Controls: BOOT (adalt) grava / puja volum; PWR (abaix) cancel·la / baixa volum / tanca alarma.
- **Brain** (`https://informaticaia.vallcompanys.es`, valor de `BRAIN_BASE_URL`): transcriu, tria l'agent, desa l'estat, accedeix a la BBDD, fa TTS i crida el LLM. No es modifica. No hi ha accés directe a la BBDD ni a la clau d'OpenAI.
- **Plantilla Flask** (`app.py`, `call_LLM.py`, helpers de Brain): endpoint `POST /agent`, registre automàtic en arrencar, cicle LLM → `validateResponse()` → `processResponse()` → `build_result()`. La guia diu que en principi no s'edita `app.py`.
- **ngrok**: URL pública perquè Brain arribi al Flask local (port `5000` per defecte, `LOCAL_PORT`). `ngrok.exe` és un binari de Windows. La guia només mostra PowerShell. A macOS i Linux cal el binari del sistema; els passos són a [SETUP.md](SETUP.md).

El que **sí** programem, a les carpetes dels agents:

- el prompt, la màquina d'estats, la validació de la sortida del LLM i la lògica de negoci
- `reply` / `voice_reply` (via `set_message`) i `agent_state`
- crides a Brain només amb els helpers `self.brain_api[...]` ja preparats. Cada agent en té els seus: PedidoPienso no rep els de recordatoris, ni a l'inrevés (`app.py`, `build_pedido_pienso_brain_api` i `build_recordatorios_brain_api`)

Flux: `Rellotge → Brain → el nostre Flask → Brain (mateixa resposta HTTP) → rellotge`.

**Lliurament oficial:** aquest fork públic. No pujar res a `Vallcompanys-IA/reto_vallcompanys`. L'empresa hi ha de poder accedir; el repo ja ho és.

No hi ha dataset local: les granjes, lots, sitges, programes i piensos es consulten a Brain en calent. El mòbil amb VallChat és només referència funcional (no forma part de la solució ni substitueix les regles). La granja `34300 - Lleixa Colomé` surt a `GUIA_VALLCHAT_MOVIL.md`, no a l'API de participant.

`app.py` escolta amb `use_reloader=False`. Un canvi de codi no es recarrega sol: cal reiniciar el procés.

---

## 2. Rols (Persona 1–4)

Un sol propietari per peça, però PedidoPienso és clarament més pesat que Recordatorios i el rellotge no és necessari per al mínim. Per això la Persona 3, fins que els dos agents obligatoris funcionin, treballa la validació de negoci de pinso amb la Persona 1.

| Persona | Rol | Propietat principal | Fitxers |
| --- | --- | --- | --- |
| **Persona 1** | Agent PedidoPienso (owner) | Prompt, estats, flux conversa, matching, creació | `PedidoPienso/PedidoPiensoPrompt.py`, `PedidoPienso/PedidoPiensoAgent.py` (`validateResponse`, `processResponse`, `createPedido`) |
| **Persona 2** | Agent Recordatorios (owner) | Agent sencer (més petit) | `Recordatorios/ReminderPrompt.py`, `Recordatorios/ReminderAgent.py` (`validateResponse`, `validateReminder`, `processResponse`, `createReminder`) |
| **Persona 3** | Validació de pinso + rellotge | `validatePedido()` i regles de negoci pesades; després UI opcional del rellotge; custòdia del hardware | `PedidoPiensoAgent.py` (`validatePedido` i helpers); més tard `watch_chatbot/watch_ui.cpp` i les constants visuals `CHAT_*` de `watch_app.cpp` |
| **Persona 4** | Integració, tests, demo i presentació | Setup, contractes, proves, guió de demo, repo públic | `config.py` (només `DEVICE_ID` i `PUBLIC_ENDPOINT_URL`, en local; `LOCAL_PORT` només si el 5000 està ocupat), scripts de prova, material de demo |

`createPedido` i `createReminder` són els mètodes de l'agent, i encara llancen `NotImplementedError`. Per dins han de cridar `self.brain_api["create_pedido"]` i `self.brain_api["create_reminder"]`. Ni `app.py` ni aquests mètodes es criden sols: els ha de cridar el `processResponse()` que escrigueu.

Tothom llegeix, abans de programar: `GUIA_PARTICIPANTES.md`, la guia i les regles del seu agent, i `GUIA_RELOJ.md`.

---

## 3. Mapa de regles → propietari

El text complet, amb la cita, és a [REGLES.md](REGLES.md). Aquí només hi ha el repartiment.

### PedidoPienso — obligatòries (`REGLAS_RETO_PEDIDO_PIENSO.md`)

| # | Regla | Owner | Notes |
| --- | --- | --- | --- |
| O1 | Una sola granja per pedido | Persona 1 | Rebutjar si es barregen granjes. |
| O2 | Diversos piensos i sitges | Persona 1 | Estructura `Lineas` / `LineasPienso`; un pienso es pot repartir en diversos silos. |
| O3 | Granja existent i vigent | Persona 3 | `get_farm` / `get_farms`. `Vigente` ha de ser cert. `get_farms()` per defecte porta `vigente_only=True` i no mostra les no vigents: per al cas «granja no vigent» cal `get_farm` o `get_farms(vigente_only=False)`. |
| O4 | Lot actiu | Persona 3 | `get_farm_lots`; `Estado` cert vol dir actiu. Si no n'hi ha, rebutjar; si n'hi ha diversos, preguntar (no triar sol). |
| O5 | Sitges i capacitats | Persona 3 | El silo existeix, és de la granja i no supera `Capacidad`. Si diverses línies van al mateix silo, sumar-les. L'objecte de silo només té `Granja`, `Silo` i `Capacidad`; no hi ha estoc actual. `Silo` i `Capacidad` arriben com a `int`. A `create_pedido`, `silo` admet `str` o `int`. |
| O6 | Programa segons tipus de granja | Persona 3 | `MADRES`: pienso permès al silo del programa; sense etapes. `ENGORDE`: etapa actual = la més alta amb `Real > 0` (si totes són 0, etapa 1). Mínim per passar = `Prevista * (1 - DesvioInf / 100)`; màxim = `Prevista * (1 + Desvio / 100)`. Aplicar-ho a `Real + kilos del pedido` d'aquella etapa. Si no s'arriba al mínim, no es pot passar a l'etapa següent; si se supera el màxim, rebutjar aquell pienso i demanar-ne un de vàlid de la següent, sense substituir-lo sol. A l'última etapa, cap pienso `Medicado`. No aplicar etapes a MADRES ni acceptar un pienso de l'altre circuit. Al catàleg, `Etapa` informada = ENGORDE i `Etapa` null = MADRES. La divisió ha de ser real (`/` a Python 3, no `//`). |
| O7 | Matching de granja, pienso i silo | Persona 1 | Del text de veu als codis oficials. 1 coincidència clara → usar-la; 0 o diverses → demanar aclariment. Mai triar a l'atzar. Consultar `get_farms`, `get_piensos`, `get_farm_silos`. `jellyfish` surt a la guia com a opció i no és a `requirements.txt`. |
| O8 | Entre 5000 i 27000 kg, tots dos inclosos; línies amb quantitat positiva | Persona 3 | Si no es compleix, rebutjar i demanar correcció. Dividir en diversos pedidos és P2. El TODO de `validatePedido()` no esmenta el mínim de 5000 ni les quantitats positives: no el seguiu com si fos la regla. |
| O9 | Confirmació abans de crear | Persona 1 | Només `PP_CREATE` + `createPedido` després del resum confirmat. Si es corregeix, revalidar i nou resum. El prompt demana al LLM que posi `PP_CREATE` en confirmar; `validateResponse()` no ha de crear res només per aquest camp. |
| O10 | Poder sortir | Persona 1 | Detectar «salir» / «cancelar» / «terminar» → estat `PP_EXIT` → `self.end_conversation()`. |

Davant d'un rebuig (totes): explicar el motiu, demanar la dada a corregir, **no tancar** l'agent ni crear el pedido. Owner de to de missatges: Persona 1, amb Persona 4 vetllant que siguin curts per a la pantalla.

### PedidoPienso — opcionals (només després del mínim)

| # | Regla | Owner | Prioritat de demo |
| --- | --- | --- | --- |
| P1 | Consultes informatives (granjes, piensos, silos, programes) | Persona 1 | Mitjana. Estats reals de la classe: `PP_INFO_FARMS`, `PP_INFO_SILOS`, `PP_INFO_PROGRAM`, `PP_INFO_PEDIDO`. No hi ha `PP_INFO_PIENSOS`. `handle_info_state(estado)` no el crida ningú i, tal com ve, força `PP_CAPTURE`. |
| P2 | Divisió automàtica > 27000 kg | Persona 3 | Baixa/mitjana (més difícil; cada pedido fill ha de complir totes les obligatòries, mínim inclòs). |
| P3 | Missatges més naturals i curts per al rellotge | Persona 1 + Persona 4 | Alta (es nota a la demo). |
| P4 | Piensos secundaris d'ENGORDE (no a MADRES); quantitat vs `Prevista - Real` de l'etapa | Persona 3 | Mitjana. |
| P5 | Després de validar la granja: etapa, pienso principal i pendent | Persona 3 (dada) + Persona 1 (missatge) | Alta. Mostrar-ho és opcional; calcular l'etapa per validar, no. La regla parla d'etapa i de `Prevista - Real`, camps que la guia diu que no apliquen a MADRES. |
| P6 | Càlcul de `FechaPedido` (hora d'Espanya, tall 13:00, caps de setmana, excepció del divendres, format `YYYYMMDD`) | Persona 3 | Mitjana. El bàsic pot usar la data actual o la que indiqui l'usuari. `create_pedido` igualment exigeix `fecha_pedido` en `YYYYMMDD`. |

### Recordatorios — obligatòries (`REGLAS_RETO_RECORDATORIOS.md`)

| # | Regla | Owner |
| --- | --- | --- |
| R1 | Crear recordatori amb data i hora (text opcional; alarma sense text vàlida, p. ex. «avísame el 20-08-2027 a las 10:00») | Persona 2 |
| R2 | Data/hora reals i format estable cap a Brain: `YYYY-MM-DD HH:MM` (o amb segons). L'exemple d'estructura `20-08-2026` de la guia no és un instant futur després d'aquell dia | Persona 2 |
| R3 | Ha de quedar en el futur, respecte de `datetime.now()` de la màquina d'`app.py` | Persona 2 |
| R4 | Tons només `tono1`, `tono2`, `tono3`; si no n'hi ha o no és vàlid → `tono1` | Persona 2 |
| R5 | Resum + confirmació abans de `createReminder` / `create_reminder` | Persona 2 |
| R6 | Sortir en qualsevol moment → `REM_EXIT` → `self.end_conversation()` | Persona 2 |

Mínim vàlid segons l'avaluació oficial: construeix amb data i hora (amb o sense text), valida, usa tons vàlids, l'alarma sona al rellotge, demana confirmació i permet sortir. L'agent no envia l'alarma al rellotge: ho fan Brain i el firmware.

### Recordatorios — opcionals

| # | Regla | Owner | Prioritat de demo |
| --- | --- | --- | --- |
| S1 | Llistar recordatoris actius del `device_id` (`list_reminders`, `REM_INFO_LIST`). `handle_info_state()` no té arguments, no el crida ningú i torna a `REM_CAPTURE` | Persona 2 | Mitjana. |
| S2 | Cancel·lar per `ReminderId` (`cancel_reminder`, `REM_CANCEL`). `handle_cancel_state()` tampoc el crida ningú | Persona 2 | Mitjana. |
| S3 | Matching natural («mañana a las 9», «esta tarde», «en 10 minutos») | Persona 2 | **Alta** si la voleu a la demo. La guia de participants usa «avísame dentro de diez minutos» per explicar com Brain tria l'agent. Les regles classifiquen aquestes expressions com a opcionals. El mínim demana data i hora concretes. |

### Rellotge (opcional, desempat)

| Tasca | Owner |
| --- | --- |
| No tocar firmware per al mínim. Custodiar rellotge, cable, `DEVICE_ID` de l'adhesiu i mòbil (dades + zona Wi-Fi enceses). | Persona 3, amb Persona 4 al setup |
| UI opcional: colors, tipografies, bocadillos. Fitxer recomanat: `watch_ui.cpp`. Constants visuals `CHAT_*` a `watch_app.cpp` (mida de text, marges, alçada de línia, espaiat). `CHAT_PREF_NAMESPACE`, `CHAT_PREF_KEY` i `CHAT_HISTORY_MAX` no són les constants visuals que la guia posa d'exemple. | Persona 3, **només** quan els dos agents obligatoris funcionin |
| No modificar: `pin_config.h`, `watch_audio.cpp`, `watch_network.cpp`, `watch_hardware.cpp`, `watch_runtime.cpp`, còdecs `es7210*` / `es8311*`. Conservar les constants de xarxa, recordatoris, àudio i pins que enumera `GUIA_PERSONALIZACION_RELOJ.md`. | Persona 3 |
| Compilar només si es prova la UI: Arduino IDE 2, placa `ESP32S3 Dev Module`, libs `ArduinoJson` + `Arduino GFX Library`. Abans de flashejar, `DEVICE_ID` / SSID / password han de coincidir amb l'etiqueta (`ratonX`). Al codi, l'exemple és `ratonX`, `HackEPSX`, `reto.vallcompanysX`. | Persona 3 |

**Inconsistència de la documentació (no inventar el valor):** a `GUIA_RELOJ.md` l'exemple de xarxa per a `raton5` és `hackEPS5`; a `GUIA_PERSONALIZACION_RELOJ.md` és `HackEPS5`. El codi d'aquesta plantilla (`watch_app.cpp`) té `HackEPSX`. La contrasenya sí que coincideix: `reto.vallcompanysX`. El rellotge ja ve configurat; **no recompileu** per al mínim. Si algun dia cal flashejar, confirmeu l'SSID real amb l'organització o mirant la zona del mòbil, no assumiu la capitalització de cap de les dues grafies.

La guia diu que el volum puja o baixa en mantenir el botó «aproximadament un segon». Al firmware, `BUTTON_VOLUME_HOLD_START_MS` és 650. Per usar el rellotge, seguiu la guia.

### Integració, tests i demo

| Tasca | Owner |
| --- | --- |
| Python 3.8 o superior; la guia recomana 3.11 o 3.12 de 64 bits. `pip install -r requirements.txt` (`Flask==3.0.3`, `requests==2.32.3`) | Persona 4 |
| Compte ngrok, token fora del repo, un sol túnel cap al port de Flask; actualitzar `PUBLIC_ENDPOINT_URL` (acaba en `/agent`) i reiniciar `app.py` si la URL canvia. Detall a [SETUP.md](SETUP.md) | Persona 4 |
| `DEVICE_ID` exacte de l'adhesiu (`ratonX`) a `config.py`. No tocar `BRAIN_BASE_URL`, `BRAIN_TOKEN` ni `AUTO_REGISTER_ON_STARTUP`. `HTTP_TIMEOUT_SECONDS` només si els 30 segons fan timeout. No reutilitzar l'id d'un altre equip. | Persona 4 |
| Una sola instància de Flask+ngrok a la vegada (un sol `DEVICE_ID`) | Persona 4 coordina |
| Proves sense rellotge (POST local a `/agent` amb el payload de contracte; el cicle real crida el LLM de Brain abans de `validateResponse`) i proves e2e al rellotge | Persona 4, amb l'owner de cada agent |
| Repo públic, branques, revisions, guió de demo i presentació (l'equip ha de poder explicar la solució) | Persona 4 |

`GET /health` pot respondre `ok` encara que el registre a Brain hagi fallat: l'excepció es registra (`Fallo el auto-registro al arrancar`) i Flask arrenca igual. El senyal bo al log és `URL publica registrada en brain`.

---

## 4. Contractes i dependències (acordar a la primera hora, abans de programar)

### 4.1 Què no es toca

- `BRAIN_BASE_URL`, `BRAIN_TOKEN`, `AUTO_REGISTER_ON_STARTUP`.
- `app.py` i `call_LLM.py`. La guia diu que en principi no es modifiquen: el cicle i els helpers de Brain ja hi són.
- Firmware, tret de la UI opcional i només als fitxers que la guia de personalització deixa tocar.
- No comunicar-se directament amb el rellotge ni amb la BBDD.

### 4.2 Contracte d'entrada (Brain → `app.py`)

Camps rellevants: `device_id`, `agent` / `selected_agent` (`PedidoPienso` o `Recordatorios`), `user_text`, `previous_state` (`ModelName`, `ModelParms`, `Message_text`, `Message_voice`).

El routing mira `selected_agent`, no `agent`. Sense text, la resposta és «No he recibido texto del usuario.» Sense `selected_agent`, «No he recibido selected_agent desde brain.» Cap dels dos casos arriba a `validateResponse()`.

En l'agent: text a `self.userMessageText`, estat previ a `self.prevState`, proposta del LLM a `self.chatGPTResponse`. **No us fideu de `Validado = "Si"` que torni el LLM, ni d'un `PP_CREATE` / `REM_CREATE` que hagi posat ell.**

### 4.3 Contracte de sortida

`build_result()` ja muntes `reply`, `voice_reply`, `delete_conversation` i `agent_state`. Feu servir `set_message(texto, voz)` (veu més curta que el text). Si no passeu veu, els dos agents copien el text. Per tancar: `self.end_conversation()` (mai esborrar converses a mà).

Si `reply` queda buit, `/agent` respon «El agente no devolvio respuesta valida.» Una excepció dins de l'agent no tomba el procés: també és HTTP 200, amb l'error dins de `reply`.

### 4.4 JSON de PedidoPienso (estructura oficial, no canviar-la)

`ModelParms.Pedido` és una **llista de pedidos** (al cas bàsic, un de sol). Diversos piensos van dins `Lineas`, no en pedidos separats.

```json
{
  "Granja": "",
  "FechaPedido": "",
  "LoteGranja": "",
  "Lineas": [
    { "Pienso": "", "LineasPienso": [{ "Kilos": "", "Silo": "" }] }
  ],
  "Observaciones": ""
}
```

`FechaPedido`, si es completa, en `YYYYMMDD`. L'exemple `20260819` de la guia il·lustra l'estructura; no és una data de prova vigent. A `create_pedido`, `lines` és una llista plana: `{ "pienso", "kilos", "silo" }` amb kilos numèrics, `silo` `str` o `int`, i **codis oficials**. El lot de l'API es diu `Lote`; al pedido el camp és `LoteGranja`.

Estats reals de `VALID_STATES`: `PP_WAITING_REQUEST`, `PP_CAPTURE`, `PP_CONFIRM`, `PP_CREATE`, `PP_INFO_FARMS`, `PP_INFO_SILOS`, `PP_INFO_PROGRAM`, `PP_INFO_PEDIDO`, `PP_EXIT`. No passar a `PP_CREATE` sense pedido vàlid i confirmat. No crear en captura, confirmació, error o consulta.

### 4.5 JSON de Recordatorios (estructura oficial, no canviar-la)

```json
{
  "ReminderId": "",
  "Texto": "",
  "Fecha": "20-08-2026",
  "Hora": "15:00",
  "Tono": "tono1"
}
```

És l'exemple d'estructura de la guia. `20-08-2026` no compleix «ha de quedar en el futur» si ja ha passat aquest dia. L'exemple d'alarma sense text de les regles és `20-08-2027`.

Normalitzar `Fecha` + `Hora` a `scheduled_at` = `YYYY-MM-DD HH:MM` abans de `create_reminder`. `Texto` pot ser `""`. `ReminderId` el torna Brain després de crear (`reminder_id`).

Estats reals de `VALID_STATES`: `REM_WAITING_REQUEST`, `REM_CAPTURE`, `REM_CONFIRM`, `REM_CREATE`, `REM_INFO_LIST`, `REM_CANCEL`, `REM_EXIT`. Text buit no és una dada que falti. No crear en captura, confirmació o error.

### 4.6 Missatges i tancament (acord compartit)

- Castellà, frases curtes, una pregunta per torn. `Message_voice` encara més breu.
- «salir» / «cancelar» / «terminar» tanquen l'agent; el canvi d'agent el fa Brain al missatge següent. La conversa també caduca als **> 2 hores** sense interacció.
- Després de crear amb èxit, la plantilla deixa preparat `should_end_conversation_after_create`: torna `True` a Recordatorios i `False` a PedidoPienso. **`app.py` no el crida.** `processResponse()` ha de decidir si crida `end_conversation()`, i la demo ha de ser consistent amb aquesta decisió. El `True` de Recordatorios no tanca res fins que el vostre codi el faci servir.
- Zona horària: Espanya (`Europe/Madrid`). `run_llm_agent` a `app.py` prefixa el prompt amb `datetime.now()` sense zona (`Fecha y hora actual: YYYY-MM-DD HH:MM:SS`). El rellotge, en canvi, configura `SPAIN_TZ` al firmware. La màquina d'`app.py` ha d'estar en hora d'Espanya, si no R3 i P6 fallen.

### 4.7 Dependències entre persones

```text
Tothom llegeix docs i acorda aquests contractes
        │
        ├── Persona 4: repo + Python + ngrok + DEVICE_ID + Flask en marxa
        │
        ├── Persona 1 ↔ Persona 3: signatura de validatePedido()
        │         (què retorna, com indica error vs OK, sense crear res)
        │
        ├── Persona 2: pot avançar en paral·lel (Brain API pròpia)
        │
        └── Integració e2e al rellotge (Persona 4 + owner) quan cada agent
            passi els casos obligatoris en local
```

Persona 1 i Persona 3 han d'acordar **abans de picar** què retorna `validatePedido(pedido)` (p. ex. ok / llista d'errors / dada a demanar) i que `validateResponse()` decideix l'estat, mentre `validatePedido()` no crea pedidos.

Un sol Flask+ngrok registrat: si dues persones arranquen `app.py` amb el mateix `DEVICE_ID`, es trepitgen.

---

## 5. Cronograma (fases de hackathon)

Horaris orientatius; ajusteu-los a l'agenda real de HackEPS. L'ordre de les fases no es salta.

### Fase 0 — Setup i lectura (primeres 1–2 h)

- Tot l'equip: `GUIA_PARTICIPANTES.md` + guia i regles del seu agent + `GUIA_RELOJ.md`.
- Persona 4: el repo de treball és aquest fork. Python 3.8 o superior (recomanat 3.11 o 3.12, 64 bits) i dependències. Compte ngrok. A Linux o macOS, no useu `ngrok.exe`; seguiu [SETUP.md](SETUP.md).
- Copiar `DEVICE_ID` de l'adhesiu del rellotge a `config.py`. No pujar a git l'URL d'ngrok ni canvis locals de `config.py`. `.gitignore` no els exclou.
- Primer ngrok, després escriure `PUBLIC_ENDPOINT_URL`, després `python app.py` (o `python3`). Comprovar el log de registre i `GET /health`. Un `POST /agent` a la plantilla buida crida Brain abans de caure a `NotImplementedError`.
- Persona 3+4: comprovar que el rellotge parla amb la zona Wi-Fi del mòbil (dades + tethering encesos). No cal configurar Wi-Fi ni flashejar per començar.
- Acordar els contractes del §4 (15 min, tot l'equip). Obrir branques (vegeu §6).

### Fase 1 — Regles obligatòries (el gruix)

- Persona 1: prompt + `validateResponse` / `processResponse` / matching (O1, O2, O7, O9, O10) i `createPedido`.
- Persona 3: `validatePedido` (O3–O6, O8), amb la fórmula d'etapes d'ENGORDE tal com està a la guia (no reinventar-la).
- Persona 2: agent Recordatorios complet (R1–R6), primer amb data i hora explícites.
- Persona 4: casos de prova del checklist oficial (a sota). Revisar PRs. Recordar que cada canvi de codi exigeix reiniciar `app.py`.
- No començar opcionals ni UI del rellotge fins que el camí feliç obligatori de cada agent funcioni.

### Fase 2 — Integració al rellotge real

- Provar els dos agents amb veu, en aquest ordre: sortida (`salir`) i canvi d'agent; pedido de pinso vàlid amb resum i confirmació; recordatori amb data i hora concretes properes i comprovar que **sona** i es tanca amb PWR. Si S3 ja hi és, es pot fer servir una expressió relativa.
- Passar els 6 casos obligatoris de pinso i el mínim de recordatoris (vegeu §7).
- Corregir matching de veu (transcripció imperfecta) i missatges massa llargs.

### Fase 3 — Opcionals (per ordre de valor a la demo)

1. Recordatorios S3 (expressions relatives: «en 10 minutos») — Persona 2.
2. PedidoPienso P3 + P5 (missatges curts + info de granja) — Persona 1 i 3.
3. Recordatorios S1 i S2 (llistar / cancel·lar) — Persona 2.
4. PedidoPienso P6 (data d'entrega) i P1 (consultes) — Persona 3 i 1.
5. PedidoPienso P4 (secundaris) i P2 (divisió > 27000) si hi ha temps — Persona 3.
6. UI del rellotge, sense trencar gravació, veu, alarmes ni botons — Persona 3.

### Fase 4 — Preparació de la demo (últimes hores: no afegir features)

- Guió curtet en castellà, amb un camí feliç de cada agent i 1–2 rebuigs (granja no vigent, kilos de menys, data al passat).
- Repo públic actualitzat a `main` d'aquest fork.
- Assaig amb el rellotge (volum, mòbil amb dades, ngrok estable, `app.py` en marxa).
- Tot l'equip ha de poder explicar validacions i decisions (les eines d'IA són permeses; no saber explicar-ho, no).

---

## 6. Flux de Git

- Treball en aquest fork, branca `main` com a línia entregable. No pujar a `Vallcompanys-IA/reto_vallcompanys`.
- Una branca per funcionalitat, amb PR cap a `main`. Proposta:

  - `feat/pedido-flux` — Persona 1 (prompt, estats, matching, crear)
  - `feat/pedido-validacio` — Persona 3 (`validatePedido`)
  - `feat/recordatorios-core` — Persona 2 (obligatòries)
  - `feat/recordatorios-opcional` — Persona 2 (S1–S3)
  - `feat/rellotge-ui` — Persona 3 (només a la fase 3)

- Integrar `feat/pedido-validacio` a `feat/pedido-flux` (o al revés) aviat per no divergir massa; Persona 4 ajuda a resoldre conflictes a `PedidoPiensoAgent.py`.
- Cada PR: descripció curta, regla que cobreix, com s'ha provat. Almenys **una revisió** abans de fusionar:
  - PRs de Persona 1 ↔ revisa Persona 3 (i a l'inrevés)
  - PRs de Persona 2 ↔ revisa Persona 4
  - Persona 4 fa una passada final a tot el que entra a `main`
- No fer push directe a `main`. No commitejar `__pycache__`, binaris de build d'Arduino, ni `PUBLIC_ENDPOINT_URL` real, ni el `DEVICE_ID` de l'adhesiu si substituïu el `ratonX` de la plantilla al fitxer compartit.
- Conveni de missatges: `feat(pedido): matching de granja`, `fix(recordatorios): rebutja dates passades`, etc.

---

## 7. Checklist de demo

### Abans de sortir a escena

- [ ] `main` públic a [EliasBalcells/reto_vallcompanys](https://github.com/EliasBalcells/reto_vallcompanys), amb la plantilla i la vostra implementació
- [ ] `DEVICE_ID` correcte; ngrok obert; `PUBLIC_ENDPOINT_URL` acaba en `/agent`; al log hi ha el registre correcte (reiniciat si ngrok ha canviat d'URL o si heu canviat codi)
- [ ] Mòbil: dades i zona Wi-Fi enceses; rellotge connectat; volum comprovat
- [ ] Ordinador en hora d'Espanya
- [ ] Assaig complet almenys un cop (pinso + recordatori + sortir i canviar d'agent)

### PedidoPienso (checklist oficial de la guia, 6 casos)

- [ ] Granja no vigent → es rebutja i no es crea res
- [ ] Granja amb diversos lots actius → els mostra i en demana un; no en tria un sol
- [ ] Més kilos que la capacitat d'un silo → demana corregir quantitat o silo
- [ ] ENGORDE: pienso d'una etapa no permesa → rebutja i es queda en captura
- [ ] Confirmar un pedido de menys de 5000 kg → el rebutja i no el crea
- [ ] Pedido vàlid: resum, confirmació, es creen exactament les línies, silos, kilos i observacions

Altres rebuigs que la guia vol clars: granja inexistent, sense lot actiu, silo d'una altra granja, pienso del circuit incorrecte, kilos ≤ 0, total > 27000 si no hi ha divisió, barrejar granjes.

### Recordatorios (mínim d'avaluació + rellotge)

- [ ] Crear amb data i hora concretes, **amb** text
- [ ] Crear alarma **sense** text (l'exemple de les regles: «avísame el 20-08-2027 a las 10:00»)
- [ ] Rebutjar data/hora invàlida i un instant al passat, sense crear
- [ ] To per defecte `tono1` si no s'indica o no és vàlid
- [ ] Resum + confirmació abans de crear
- [ ] «Salir» tanca l'agent; després es pot obrir PedidoPienso
- [ ] L'alarma **apareix i sona** al rellotge; PWR la tanca
- [ ] Si hi ha S3: una de les expressions de les regles («mañana a las 9», «esta tarde», «en 10 minutos»)

### Guió suggerit (curt)

1. Dir «salir» si hi ha conversa prèvia.
2. Pedido de pinso (una granja real de `get_farms`, per nom o per codi) → resum → confirmar → ID creat.
3. Mostrar un rebuig ràpid (p. ex. menys de 5000 kg o pienso d'etapa incorrecta).
4. «Salir». Crear un recordatori que soni durant la demo, amb data i hora concretes si S3 encara no hi és.
5. Si hi ha temps: consulta o cancel·lació, o un detall visual del rellotge.

**No està clar a la plantilla** quines granjes de prova tindreu a l'API de participant. `34300 - Lleixa Colomé` és l'exemple de VallChat al mòbil (22 granjes assignades al telèfon) i la guia diu que VallChat no substitueix les regles. Persona 4, a la fase 0–1, ha de llistar granjes amb `get_farms` i preparar 1 MADRES i 1 ENGORDE reals per a la demo. El cas «no vigent» no sortirà a la llista per defecte.

---

## 8. Notes, correccions i punts ambigus

### Què s'ha corregit respecte de l'esborrany

- El repo de l'equip és aquest fork, no `Hackeps-vallchat`.
- Python: mínim 3.8, recomanats 3.11 o 3.12 de 64 bits.
- `should_end_conversation_after_create` no el crida `app.py`. `createPedido`, `createReminder`, `handle_info_state` i `handle_cancel_state` tampoc.
- Els estats d'info són els quatre noms de `VALID_STATES`, no un comodí, i no hi ha estat de consulta de piensos.
- 5000 i 27000 van inclosos. El TODO de `validatePedido` és més curt que la regla 8.
- `get_farms()` amaga les granjes no vigents.
- `GET /health` no demostra el registre. Canviar codi també obliga a reiniciar.
- Treta la frase de demo «vaciar la cuadra», que no surt enlloc de la plantilla. Els exemples de data queden distingits: estructura `20-08-2026`, alarma de les regles `20-08-2027`.
- L'hora del prompt és `datetime.now()` naïf a `app.py`, no un rellotge d'`Europe/Madrid`.
- S'ha precisat que `jellyfish` no és una dependència, que `.gitignore` no cobreix `config.py`, i que `silo` admet `str` o `int`.

### Punts on la plantilla no tanca la decisió

1. **SSID.** `GUIA_RELOJ.md` escriu `hackEPS5`; `GUIA_PERSONALIZACION_RELOJ.md` i `watch_app.cpp` escriuen `HackEPSX`. La contrasenya `reto.vallcompanysX` sí que coincideix. El rellotge físic pot no coincidir amb cap de les dues grafies. No recompileu per esbrinar-ho.
2. **Registre en canviar ngrok.** La guia diu reiniciar `app.py`. El comentari de `config.py` diu tornar a executar `/register`. `POST /register` reenvia l'URL ja carregada en memòria; no rellegeix el fitxer. Després d'editar `config.py` cal reiniciar.
3. **Què és «cancelar».** La guia de participants el posa al costat de «salir» i «terminar» com a petició per tancar l'agent. El prompt de Recordatorios també té `REM_CANCEL` per cancel·lar un recordatori ja creat. La mateixa paraula pot voler dir les dues coses; la plantilla no dóna un criteri per desfer l'ambigüitat a mitja conversa.
4. **Quines paraules confirmen.** Les guies diuen que cal un resum i una confirmació, i el prompt demana al LLM l'estat de creació. No hi ha una llista de frases que comptin com a «sí».
5. **Última etapa d'ENGORDE.** La regla prohibeix el pienso medicat a l'última etapa, i l'etapa actual és la més alta amb `Real > 0`. No diu com s'identifica l'última etapa del programa (el número d'`Etapa` més alt n'és una lectura possible, no una definició escrita).
6. **P5 a MADRES.** La millora opcional demana mostrar etapa, pienso principal i `Prevista - Real`. La guia diu que aquests camps no apliquen a MADRES i no descriu què mostrar en aquest circuit.
7. **Data al camí bàsic.** P6 és opcional i el bàsic «pot usar la data actual o la que indiqui l'usuari». No diu què fer si la data indicada cau en cap de setmana o al passat quan P6 no està implementat. `create_pedido` sí que exigeix un `fecha_pedido` en `YYYYMMDD`.
8. **Consulta de piensos.** La regla opcional 1 inclou els piensos. Els estats de la classe no tenen `PP_INFO_PIENSOS`. `PP_INFO_PEDIDO` és a la classe, al prompt i a la guia d'estats, i no surt a la llista de la regla opcional (que parla de granjes, piensos, silos i programes).
9. **Granjes de prova.** No hi ha llista al repo. VallChat i Brain poden no compartir el mateix conjunt. `get_farms()` no serveix per trobar una granja no vigent.
10. **Fitxers del rellotge que no són ni a la llista permesa ni a la prohibida.** La guia deixa `watch_ui.cpp` i les constants visuals `CHAT_*`, i prohibeix una llista concreta. No declara què fer amb `watch_power_button.cpp`, `watch_chatbot.ino`, `watch_app.h` o `FreeSansBold10pt7b.h`. No els tracteu com a permesos.
11. **Avís d'ngrok.** La guia no diu res d'una pàgina intermèdia del pla gratuït. Si Brain rep HTML en lloc de JSON, el símptoma no està documentat a la plantilla; mireu el tauler d'ngrok abans de canviar codi.
12. **Volum.** «Aproximadament un segon» a la guia, 650 ms a `BUTTON_VOLUME_HOLD_START_MS`. No afecta els agents.

Les dades de prova viuen a Brain, no al repo. Els endpoints són els helpers de `app.py`. Si una regla o un camp no quadra en proves, pregunteu a l'equip de Vall Companys; no inventeu codis de granja, pienso o silo.

Millores lliures extra dels agents només després de totes les obligatòries (i, si es vol, de la UI); també compten com a desempat si respecten els contractes (`GUIA_PARTICIPANTES.md`, «Mejoras libres de agentes»).
