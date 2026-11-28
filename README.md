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

## Copiloto de reposición («Qué hacer hoy»)

Una vista nueva arriba del Centro de mando del panel (**/dashboard/glass/**) que convierte los datos de Brain en acciones, ordenadas por urgencia y con el porqué de cada una. Se recalcula sola con el resto del panel.

| Etiqueta | Qué significa | Ejemplo con los datos de este reloj |
|---|---|---|
| **Crítico** | Consumo por animal y día ≥ 2× la mediana, o la etapa está a ≤ 10 % de su máximo | Los Olivos: 3,3× la mediana y 33.000 kg de 25.000 previstos |
| **Bloqueada** | No se pueden crear pedidos hasta corregir un dato (regla 4: lote activo) | La Pradera: 60.250 kg consumidos y ningún lote activo |
| **Puede avanzar** | La etapa ya alcanzó su mínimo: se puede pedir el pienso de la siguiente | Los Almendros: 9.100 kg frente a un mínimo de 9.000 |
| **Revisar** | Dato dudoso que no impide pedir (varios lotes activos, lote muy antiguo) | El Robledal: lote 02 de 442 días y lote 03 de 163 |
| **Al día** | Dentro de lo previsto | El Encinar |

- **El pedido sugerido pasa por el `validatePedido` del agente**: solo se ofrece uno que el propio agente aceptaría (kilos entre 5.000 y 27.000, capacidad del silo, mínimos y máximos de etapa), con la fecha de entrega del corte de las 13:00. Con datos dudosos (Revisar) no se sugiere pedido.
- **Botón «Recordármelo en el reloj»**: programa una alarma que suena en el reloj con la pantalla de alarma de siempre (no cambia el firmware). Es lo único que escribe el copiloto y solo si se pulsa: el servidor exige la confirmación, calcula él mismo el texto y la hora (nunca los toma del navegador) y no duplica una alarma que ya existe. Las de pedido se programan a las 12:30, antes del corte, y las de revisión a las 10:00, en día laborable.
- **Límites**: el consumo es un **promedio** del lote activo (Brain no da histórico), no se conoce el stock actual de los silos, y los umbrales (2×, 10 %…) son una propuesta que conviene validar.
- Código: [`dashboard/copiloto.py`](dashboard/copiloto.py) (motor puro, sin Brain, probado con los datos reales de las 9 granjas en [`tests/test_copiloto.py`](tests/test_copiloto.py)), rutas `/dashboard/api/copiloto` en [`dashboard/web.py`](dashboard/web.py) y [`tests/test_copiloto_web.py`](tests/test_copiloto_web.py). No toca `app.py`.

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
