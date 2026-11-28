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
- Opcionales: división de pedidos de más de 27.000 kg, fecha de entrega con corte a las 13:00, piensos secundarios por etapa, mensaje informativo de la granja y sugerencias al rechazar.

**Reloj** ([`watch_chatbot/`](watch_chatbot), resumen en [RESUM_INTERFICIE.md](watch_chatbot/RESUM_INTERFICIE.md))
- Interfaz «Nit»: inicio con la marca, menú, pantalla de grabación con cronómetro, «Pensando» animado y alarma a pantalla completa.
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
| `tests/` | Tests de flujo, matching, fecha de entrega, división y piensos secundarios |
| `scripts/` | Pruebas contra el backend sin reloj y guiones de conversación |
| `watch_chatbot/` | Firmware del reloj (interfaz opcional) |

## Limitaciones conocidas

- Las consultas informativas de PedidoPienso (listar granjas, silos, piensos y programas) quedan pendientes.
- El firmware del reloj ocupa el 95 % del espacio de programa, sin margen para funciones grandes.
- El logo de la pantalla de inicio es el nombre en texto, a la espera del logo oficial.
