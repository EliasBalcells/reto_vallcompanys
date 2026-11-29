# Reloj + agentes: PedidoPienso y Recordatorios

Solución del reto HackEPS de Vall Companys. Un granjero habla al reloj y dos agentes conversacionales atienden la petición:

- **PedidoPienso**: crea pedidos de pienso validando granja, lote, silos, programa de alimentación y kilos.
- **Recordatorios**: crea, consulta, cancela y reprograma alarmas que suenan en el reloj.

El enunciado y las reglas están en [GUIA_PARTICIPANTES.md](GUIA_PARTICIPANTES.md). El reloj ya estaba programado: nuestro trabajo es la lógica de los agentes y, como mejora opcional, la interfaz del reloj.

## Cómo funciona

```mermaid
flowchart LR
  W[Reloj] -->|audio| B[Brain]
  B -->|texto + estado| F["Backend Flask (este repo)"]
  F -->|prompt + estado| B
  F -->|granjas, silos, pedidos, recordatorios| B
  F -->|reply + voice_reply + estado| B
  B -->|texto y voz| W
```

Principio de diseño: **el LLM solo interpreta lo que dice el usuario; el código decide**. No nos fiamos de `Validado` ni del estado que propone el LLM. Cada agente normaliza la respuesta, valida los datos contra Brain y solo ejecuta una acción (crear pedido, crear o cancelar recordatorio) cuando el usuario ha confirmado exactamente el último resumen.

## Qué hace cada parte

**Recordatorios** ([`Recordatorios/`](Recordatorios), resumen en [RESUM_TREBALL.md](Recordatorios/RESUM_TREBALL.md))
- Crear con fecha y hora (con o sin texto), tonos `tono1..3`, siempre en el futuro, con confirmación y salida en cualquier momento.
- Expresiones naturales («dentro de 10 minutos», «mañana a las 9»), consultar y cancelar.
- Extras: **reprogramar** («mueve el de las 10 a las 11»), **aviso de duplicados** y **voz natural** («mañana a las 10:00»).

**PedidoPienso** ([`PedidoPienso/`](PedidoPienso))
- Reglas obligatorias: una granja por pedido, lote activo, silos y capacidades, programa MADRES/ENGORDE, matching de granja, pienso y silo por voz, entre 5.000 y 27.000 kg, confirmación antes de crear y salida.
- Opcionales: división de pedidos de más de 27.000 kg, fecha de entrega con corte a las 13:00, piensos secundarios por etapa, mensaje informativo de la granja, sugerencias al rechazar y consultas informativas (granjas, silos, piensos y programas).

**Reloj** ([`watch_chatbot/`](watch_chatbot), resumen en [RESUM_INTERFICIE.md](watch_chatbot/RESUM_INTERFICIE.md))
- Interfaz «Nit azul» con los colores de Vall Companys: inicio con el logo, menú, grabación con cronómetro y barras que reaccionan a la voz, «Pensando» animado y alarma a pantalla completa.
- Solo se toca `watch_ui.cpp` (más los cambios permitidos por la guía).

## Puesta en marcha

Requisitos: Python 3.8 o superior y [ngrok](https://ngrok.com).

```bash
python -m venv .venv
source .venv/bin/activate          # en Windows: .venv\Scripts\activate
python -m pip install -r requirements.txt
```

1. `DEVICE_ID` en [`config.py`](config.py) ya es el de nuestro reloj (`raton13`).
2. Arranca ngrok: `ngrok http 5000` (en Windows, `.\ngrok.exe http 5000`).
3. Copia la URL pública, terminada en `/agent`, en `PUBLIC_ENDPOINT_URL` de `config.py`. **No la subas al repo**: cambia en cada arranque.
4. `python app.py`. Al arrancar se registra solo en Brain.

Para el móvil que da conexión al reloj: datos móviles y zona Wi-Fi activados.

## Pruebas

Los tests no necesitan red ni reloj:

```bash
python -m unittest discover -s Recordatorios/tests -t .
python -m unittest discover -s PedidoPienso -t .
python -m unittest discover -s tests -t .
```

Para probar el backend completo sin reloj (con `app.py` en marcha):

```bash
python scripts/prova_agent.py chat Recordatorios
python scripts/prova_agent.py guio scripts/guions/recordatori_valid.json
python scripts/prova_agent.py farms        # granjas reales de este reloj
```

La integración continua ejecuta los tests en Python 3.8 y 3.12 ([`.github/workflows/tests.yml`](.github/workflows/tests.yml)).

## Rendimiento (el «pensando»)

La espera se reparte entre el LLM de Brain (~3 s, no es nuestro), la transcripción y la voz (de Brain) y las lecturas de datos a Brain (~0,45 s cada una). PedidoPienso hacía 5 o 6 seguidas.

[`common/brain_cache.py`](common/brain_cache.py) reduce la parte nuestra sin tocar `app.py`:
- **Precarga**: mientras el LLM piensa, el agente ya pide a Brain, en paralelo, las granjas, los piensos y los datos de la granja del turno.
- **Caché de 30 s** para esas lecturas; cualquier escritura (crear pedido o recordatorio, cancelar) la vacía, así que una lectura nunca es anterior al último cambio de este backend.
- Los fallos nunca se cachean: si la precarga falla, el agente repite la lectura y ve el error como antes.

Medido contra el Brain real (mediana de 3 ejecuciones):

| | Antes | Después |
|---|---|---|
| PedidoPienso, primer turno | 5,2 s | 3,0 s |
| PedidoPienso, segundo turno | 5,2 s | 4,0 s |
| Recordatorios, confirmar | 3,3 s | 2,9 s |

Se desactiva con la variable de entorno `BRAIN_PREFETCH=0`. Los tests de `tests/` y de la validación de PedidoPienso la desactivan, porque comprueban cada lectura contra un Brain falso; la caché tiene sus propios tests (`tests/test_brain_cache.py`).

## Pedidos programados

«Ocho mil de CC-31 en el silo 1 para Los Almendros, **créalo mañana a las 8**». El pedido se valida y se confirma ahora («Lo crearé el dom 29/11 a las 08:00. ¿Lo programo?»), y `app.py` lo crea solo a esa hora.

- A la hora programada se **vuelve a validar**. Si ya no cumple las reglas, no se crea y queda como «No creado» con el motivo.
- Si el usuario no dio fecha de entrega, se calcula desde el momento de creación (corte de las 13:00).
- Por voz: «¿qué pedidos tengo programados?», «cancela el programado de Los Almendros» o «cancela el programado número 2».
- Brain no avisa al reloj cuando se crea. El resultado se ve en el panel (`/dashboard`, sección «Programados») y al preguntarlo por voz.
- El planificador solo corre con `python app.py`, y los programados se guardan en `dashboard/data/programados.sqlite3` de **ese** ordenador. Si el servidor está apagado a la hora programada, el pedido se crea en cuanto vuelva a arrancar.

## Libro sanitario y previsión de consumo (funcionalidad adicional)

Dentro de PedidoPienso, sin tocar el pedido en curso:

| Di al reloj | Responde |
|---|---|
| «En Los Almendros hay seis cerdos que tosen y tienen fiebre» | «Apuntado en Los Almendros: 6 con tos, fiebre (0,4 % del lote). Podría ser gripe porcina o neumonía por App. Aísla los afectados… Orientativo: confírmalo con el veterinario.» |
| «Hoy se han muerto dos en Can Rovira» | «Apuntadas 2 bajas en Can Rovira. El lote 04 lleva 2 (0,3 % de 760). Dentro de lo normal.» |
| «¿Hay algún problema sanitario?» / «Los de Los Almendros ya están curados» | Incidencias abiertas por granja / cierra las incidencias |
| «¿Cuánto come cada cerdo en Los Almendros?» | «1420 animales, 131 días… 10,2 kg por animal. Etapa 2: faltan 2900 kg, unos 26 días a este ritmo; después toca CC-31.» |

- El catálogo de enfermedades es inventado y simplificado (`PedidoPienso/sanidad.py`). Las respuestas siempre remiten al veterinario, y la peste porcina africana se avisa como de declaración obligatoria.
- Las incidencias y bajas se guardan en la base local (`brain_local`). El consumo usa los datos reales de Brain y descuenta las bajas apuntadas.
- Panel: `/dashboard/api/sanidad` y `/dashboard/api/consumo`.

## Alertas de tiempo e informe de las granjas (funcionalidad adicional)

| Di al reloj | Responde |
|---|---|
| «¿Hay riesgo de heladas en las granjas esta semana?» | «Hoy frío en Los Almendros (Lleida), Can Rovira (Girona): evita corrientes y revisa la calefacción. …» |
| «¿Qué tiempo hará en El Encinar?» | «El Encinar (Segovia): mañana entre 4 y 11 °C. Sin riesgo de calor ni de frío en los próximos 3 días.» |
| «Hazme un informe de las granjas» | «Informe de las granjas. Sanidad: 1 incidencia abierta (Los Almendros). Tiempo: … Hoy se ha creado 1 pedido (8000 kg).» |

- Previsión **real** de [Open-Meteo](https://open-meteo.com/) (gratis, sin clave) para la provincia de cada granja (`Localidad` de Brain), en una sola llamada para todas y con caché de 30 min.
- Calor: índice THI con la máxima y la humedad (riesgo moderado ≥ 72, alto ≥ 78). Frío: mínima ≤ 2 °C. Helada: mínima < 0 °C (bebederos). Umbrales orientativos.
- El informe junta incidencias y bajas del libro sanitario, el tiempo de hoy y mañana, los pedidos programados y los creados hoy.
- Panel: `/dashboard/api/tiempo` y `/dashboard/api/parte`.

## Recomendaciones y alertas (funcionalidad adicional)

Dentro de PedidoPienso, tres consultas sobre las mismas granjas. Solo informan y sugieren: nunca crean nada.

| Di al reloj | Responde |
|---|---|
| «¿Qué alertas hay?» | Solo el estado de cada granja: «Crítico: Can Rovira. Revisar: El Encinar, El Robledal y Los Almendros. Puede avanzar: Los Olivos. Bloqueada: La Pradera. Al día: …» |
| «¿Qué alerta hay en Can Rovira?» | El estado y la descripción: «Can Rovira: crítico. Stock para unos 3 días: quedan 6.475 de 30.000 kg (22 %) y consume unos 2.280 kg al día.» (y el tiempo) |
| «¿Qué me recomiendas?» | Qué hacer y por qué. Justo después de la alerta de una granja, de esa granja: «Can Rovira: pide 11.000 kg de CM-40 al silo 3, porque solo queda stock para unos 3 días.» Si no, de todas, por orden |

| Nivel | Cuándo |
|---|---|
| crítico | stock para 3 días o menos, o bajas por encima de lo normal |
| revisar | stock para 6 días o menos, o incidencia sanitaria abierta |
| puede avanzar | la etapa actual está completa y toca el pienso siguiente |
| bloqueada | sin lote activo: no se puede pedir |
| al día | no se menciona |

- Lo decide el código (`PedidoPienso/recomendaciones.py`); el LLM solo interpreta la pregunta. El pedido sugerido pasa por `validatePedido`, así que cumple las mismas reglas que uno dictado.
- **Stock simulado** (`PedidoPienso/stock.py`): Brain no da el nivel de los silos, así que se inventa en la base local (`brain_local`). Cada silo arranca con un nivel repetible y baja cada día según los animales vivos (2,4 kg por animal de engorde, 3,0 de madres). Las respuestas lo dicen: «Stock simulado».
- **Escritura doble:** al crear un pedido, primero se crea en Brain y solo si Brain lo acepta se apunta la entrega en el stock local. Si falla lo local, el pedido ya está creado y solo queda un aviso en el log.
- Di «alertas», no «avisos»: «aviso» también es un recordatorio y Brain puede mandar la frase a Recordatorios.
- Panel: `/dashboard/api/recomendaciones` (hallazgos, `avisos` (las alertas) y `texto` con las recomendaciones).
- «¿Cómo va todo?» como primera frase la responde Brain (no sabe a qué agente mandarla): usad «hazme un informe de las granjas».

## Personas presentes (fichajes Tempo, simulados)

En Vall Companys el personal ficha en terminales **Tempo**. Sin acceso a esa base, se replica en la base local (`brain_local`) con **datos simulados y personas ficticias** (`PedidoPienso/presencia.py`): empleados, terminales (un **fichador maestro** de entrada por granja) y marcajes de entrada y salida.

- **Presentes:** quien tiene como **último marcaje en el fichador maestro** una **entrada** en las últimas 16 h. Es la misma lógica que la consulta a Tempo, y así cuenta el turno de noche.
- **Simulación** repetible según el día y la hora: turnos de mañana y tarde, noche en las granjas de madres y visitas del servicio veterinario.

| Di al reloj | Responde (a las 23:00) |
|---|---|
| «¿Quién está ahora en Can Rovira?» | «En Can Rovira hay 1 persona: David Prat (turno de noche, desde las 22:12).» |
| «¿Cuánta gente hay en las granjas?» | «Ahora hay 4 personas en 4 granjas: Can Rovira 1, Mas del Sol 1, …» |

También sale en el informe («Personal: …»), en `/dashboard/api/presentes` y en la columna «Personal» del panel.

## Mensajes a otros trabajadores (simulado)

Brain solo admite nuestro reloj, así que la mensajería es **simulada**: los mensajes se guardan en la base local y los destinatarios son las personas ficticias de la réplica de Tempo (`PedidoPienso/mensajes.py`).

- **A quién:** por nombre («dile a Marta Ribes…»), a quien esté presente («avisa al que esté en Can Rovira…»; si no hay nadie, al responsable), al responsable de una granja o al servicio veterinario.
- **Entrega:** al momento si la persona ha fichado y está presente; si no, **cuando fiche la entrada** en el fichador maestro.

| Di al reloj | Responde |
|---|---|
| «Dile a Marta Ribes que revise el silo 2 mañana a primera hora» | «Enviado a Marta Ribes: «revise el silo 2 mañana a primera hora». No ha fichado; se lo entregaré cuando entre.» |
| «Avisa al que esté en Can Rovira de que llega el camión a las 10» | «Enviado a David Prat: «llega el camión a las 10». Ya lo tiene: está en Can Rovira desde las 22:12.» |
| «¿Ha recibido Marta el mensaje?» | «Aún no: Marta Ribes no ha fichado desde que se lo enviaste…» |

Funciona también si Brain manda la frase a Recordatorios. En el panel: «Recordatorios y avisos» → «Mensajes al personal» (`/dashboard/api/mensajes`).

## El reloj sabe dónde estás (fichajes Tempo, simulados)

Cada reloj está asociado a una persona de la réplica de Tempo (por defecto `raton13` = Marta Ribes, responsable de Los Almendros; se cambia con `RELOJ_EMPLEADO_ID` o `presencia.asignar_reloj()`). Su **ubicación** es la granja donde tiene como último marcaje una **entrada en el fichador maestro**.

- **Pedido sin granja:** «Quiero hacer un pedido de pienso» → «Granja: Los Almendros, donde has fichado a las 8:14. …». Si dice otra granja, manda lo que dice.
- **Consultas sin granja:** «¿qué tiempo hará mañana?», «¿cómo están los silos?», «¿quién está?» se refieren a su granja. Con «las granjas» o «todas», se responde de todas.
- **Fichar por voz:** «ficha mi entrada en Can Rovira», «he llegado a Los Almendros», «ficha mi salida», «¿dónde estoy?».
- Si no ha fichado la entrada, se pregunta la granja como siempre.

## Estructura del código

```
app.py                      Flask: /agent, /register, /health (de la plantilla; solo unas líneas añadidas)
PedidoPienso/
  PedidoPiensoAgent.py      Agente: máquina de estados, validación de las reglas y contrato con el LLM
  intenciones.py            Detectores de frases (salir, informe, alertas, presencia, mensajes, fichar)
  numeros.py · fechas.py    Kilos hablados y parseo; fecha de entrega y días laborables
  reglas.py                 Resultados de rechazo y límites de etapa
  *_flow.py                 Funcionalidades opcionales como mixins del agente:
                            programados, sanidad, tiempo (informe), recomendaciones, presencia/mensajes
  desvio.py                 Frases que Brain manda a Recordatorios y responde PedidoPienso
  sanidad · consumo · stock · tiempo · presencia · mensajes · programados · planificacion_silos
                            Datos y lógica de cada funcionalidad (sin dependencia del agente)
Recordatorios/              Agente de recordatorios (flujos de crear, cancelar y mover por separado)
brain_local/                Copia local de Brain en SQLite + tablas propias con datos simulados
common/brain_cache.py       Caché y precarga de las lecturas a Brain
dashboard/ · dashboard-ui/  Backend del panel y su interfaz React
tests/                      Tests de PedidoPienso, dashboard y funcionalidades
```

Reglas del código: los comentarios y docstrings van en inglés, breves, y dicen el porqué; los textos que ve o
escucha el usuario van en castellano. Cada funcionalidad nueva vive en su módulo y se enchufa al agente con un
mixin, sin crecer `PedidoPiensoAgent.py`.

## Datos de demostración y modo local

- **Llenar el panel:** `python scripts/sembrar_datos_demo.py` siembra en las bases **locales** (no en Brain) 60 días de pedidos coherentes con cada granja, incidencias y bajas (El Robledal por encima del umbral), pedidos programados en varios estados y mensajes. Es repetible (semilla fija), cada ejecución sustituye la demo anterior, y `--limpiar` la borra. Los pedidos de demo tienen ids desde 5000.
- **Brain caído:** `BRAIN_FUENTE=local python app.py` lee granjas, lotes, silos, programa y piensos de la copia local (`brain_local`). Sirve para ver el panel; no crea pedidos y no hay recordatorios (viven en Brain). El reloj sigue necesitando el LLM de Brain.

## Panel web de pedidos

Con `app.py` en marcha, abre **http://127.0.0.1:5000/dashboard** (o la URL de ngrok + `/dashboard`).

- **Pedidos**: los que crea el agente aparecen al momento (refresca cada 3 s), con líneas por pienso y silo.
- **Granjas vigentes**: lote (animales y días), etapa actual con mínimo y máximo, y silos con lo que llevó el último pedido.

**Panel «glassy»** (React + shadcn, de [docs/dashboardstyle.md](docs/dashboardstyle.md)): **http://127.0.0.1:5000/dashboard/glass/**. Cuatro vistas (centro de mando, tendencias, granjas, recordatorios y avisos) con tema claro y oscuro, que se actualizan solas cada 30 s. Está compilado en `dashboard/static/glass/`, así que no hace falta Node para usarlo; cómo modificarlo, en [dashboard-ui/README.md](dashboard-ui/README.md).

Brain no permite listar pedidos, así que el panel solo muestra los creados por este servidor desde que existe el panel. Se guardan en `dashboard/data/pedidos.sqlite3`, que no se sube a git. Si la demo se hace desde otro ordenador, el panel empieza vacío.

## Guion de demo (5 minutos)

1. **Recordatorio**: BOOT, «avísame dentro de dos minutos», BOOT; confirmar con «sí». A los dos minutos suena la alarma; PWR la cierra.
2. **Cambios**: «mueve el de las 10 a las 11», «cancela el de las 10», «qué recordatorios tengo».
3. **Pedido**: «pedir pienso para Los Almendros» y contestar kilos y silo. Probar un pedido de menos de 5.000 kg para ver el rechazo y la sugerencia.
4. Decir «salir» para cambiar de agente.

Las granjas dependen del reloj (`python scripts/prova_agent.py farms`).

## Mapa del repositorio

| Ruta | Contenido |
|---|---|
| `app.py`, `call_LLM.py`, `config.py` | Servidor Flask y configuración (plantilla) |
| `Recordatorios/` | Agente, validación, flujos de cancelar y reprogramar, tests |
| `PedidoPienso/` | Agente, matching y validaciones de negocio |
| `common/` | Caché y precarga de las lecturas a Brain |
| `tests/` | Tests de flujo, matching, fecha de entrega, división, piensos secundarios y caché |
| `scripts/` | Pruebas contra el backend sin reloj y guiones de conversación |
| `watch_chatbot/` | Firmware del reloj (interfaz opcional) |

## Limitaciones conocidas

- El firmware del reloj ocupa el 96 % del espacio de programa (la plantilla original ya ocupaba el 95 %), con poco margen para funciones grandes.

## Mini-Brain (si Brain está caído)

Con `BRAIN_FUENTE=local` y `LLM_PROVIDER=anthropic` en `.env.local`, `app.py` también sirve al reloj:
`/ask` (audio WAV → Whisper local → agente → `{"reply", "user_text"}`) y `/watch/reminders/*`.

1. `.venv/bin/pip install -r requirements-mini-brain.txt` (Whisper; el modelo se descarga la primera vez).
2. `.venv/bin/python app.py` y, en otra terminal, `cloudflared tunnel --url http://localhost:5000`.
3. Poner `https://<url-del-tunel>/ask` en `SERVER_URL` (`watch_chatbot/watch_app.cpp`) y flashear el reloj.
   No subas esa URL a git: cambia cada vez que se abre el túnel.
