# Guía para participantes de HackEPS

## Caso práctico

Imaginad que sois un granjero y lleváis un reloj desde el que podéis hablar con un
asistente. Queréis pedir pienso para vuestras granjas sin usar el móvil,
indicando la granja, el pienso, los kilos y los silos. El asistente debe comprobar
que el pedido cumple las reglas antes de registrarlo.

También queréis crear recordatorios o alarmas que aparezcan y suenen en el reloj a
la hora indicada. El reto consiste en desarrollar los dos agentes que permiten estas
tareas mediante una conversación. El reloj y la infraestructura de comunicación ya
están preparados.

## Antes de empezar

En este reto vais a completar dos agentes conversacionales que se usan desde un reloj. El usuario habla al reloj y el reloj le responde con texto y voz. Vuestro trabajo no es programar el reloj: es implementar la lógica de los agentes que atienden esas conversaciones.

La plantilla contiene los dos agentes que debéis desarrollar:

- `PedidoPienso`: permite consultar y crear pedidos de pienso para una granja.
- `Recordatorios`: permite crear alarmas y recordatorios que aparecerán y sonarán en el reloj.

Leed primero esta guía completa. Después, antes de programar cada agente, leed su guía y sus reglas:

- `PedidoPienso/GUIA_PEDIDO_PIENSO.md`
- `PedidoPienso/REGLAS_RETO_PEDIDO_PIENSO.md`
- `Recordatorios/GUIA_RECORDATORIOS.md`
- `Recordatorios/REGLAS_RETO_RECORDATORIOS.md`

Las guías de cada agente explican los datos y los endpoints disponibles. Sus archivos de reglas indican exactamente qué comportamiento es obligatorio y qué mejoras son opcionales.

Para aprender a grabar, cancelar audios y usar los controles del reloj, consultad [GUIA_RELOJ.md](GUIA_RELOJ.md).

La organización proporciona el reloj asignado, su cable USB, un móvil con acceso de
pruebas a VallChat y `ngrok.exe`. Ese mismo móvil comparte la conexión de datos con el
reloj: mantened activados sus datos móviles y su zona Wi-Fi mientras usáis el reloj.
No necesitáis configurar la Wi-Fi ni cargar firmware para completar el reto obligatorio.
Consultad [GUIA_VALLCHAT_MOVIL.md](GUIA_VALLCHAT_MOVIL.md) para probar VallChat.

## Uso de herramientas de IA

Está permitido utilizar herramientas de IA para implementar, revisar o resolver dudas
del reto. Durante la demostración final, el equipo deberá poder explicar qué hace su
solución y las decisiones tomadas.

## Trabajo y entrega en GitHub

Este repositorio público es la plantilla inicial. Cada equipo debe crear un **fork**:
una copia del repositorio en su propia cuenta de GitHub. No intentéis subir cambios al
repositorio original.

1. Un miembro del equipo crea el fork desde GitHub.
2. Clonad el fork en el ordenador donde trabajaréis.
3. Cread una rama con el `DEVICE_ID` de vuestro reloj, por ejemplo `raton4`.
4. Implementad el reto y subid los cambios a esa rama.
5. Entregad la URL de vuestro fork indicando la rama del reloj asignado.

Ejemplo de comandos, después de clonar vuestro fork:

```powershell
cd reto_vallcompanys
git switch -c raton4
# Trabajad en la solución.
git add .
git commit -m "Entrega reto raton4"
git push -u origin raton4
```

Si el comando `git` no está disponible, instalad Git para Windows antes de clonar el
repositorio. Un representante del equipo puede encargarse de crear la rama y subir la
entrega.

## Cómo funciona el sistema

Estas son las piezas del sistema:

- **Reloj**: graba el audio del usuario, lo envía y muestra o reproduce la respuesta. Ya está programado para completar el reto obligatorio.
- **Brain**: es el backend central con URL pública. Transcribe el audio, identifica el agente adecuado, guarda el estado de la conversación, proporciona acceso a los datos de la BBDD y convierte `voice_reply` en audio. Ya está programado y no se modifica.
- **Backend del grupo**: es esta plantilla. Es una aplicación Python construida con **Flask**, una librería que permite recibir peticiones HTTP. Vuestro `app.py` ya expone el endpoint `/agent`; vosotros desarrolláis la lógica de los agentes en sus carpetas.
- **ngrok**: proporciona una URL pública temporal para que Brain pueda llamar al `app.py` que está ejecutándose en vuestro ordenador.

El flujo de una conversación es siempre este:

```text
Reloj -> Brain -> backend Flask de vuestro grupo -> Brain -> misma respuesta HTTP -> reloj
```

Brain entrega a la plantilla el mensaje transcrito y el estado anterior. Vuestro agente
prepara la respuesta y ejecuta las acciones necesarias; Brain guarda el nuevo estado
y devuelve el texto y la voz al reloj dentro de la misma petición.

No tenéis que comunicaros directamente con el reloj, conectaros a la BBDD ni gestionar claves de OpenAI. Todo eso lo resuelve Brain.

## Conversación y cambio de agente

Una conversación es el conjunto de mensajes que el usuario intercambia con el reloj para
completar una misma tarea. En este reto solo hay dos tareas posibles y, por tanto, dos
agentes:

- `PedidoPienso`: crear o consultar pedidos de pienso.
- `Recordatorios`: crear, consultar o cancelar recordatorios.

Cuando el usuario inicia una conversación, Brain escoge el agente adecuado según su
primer mensaje. Por ejemplo, «quiero pedir pienso para una granja» inicia una
conversación con `PedidoPienso`; «avísame dentro de diez minutos» inicia una con
`Recordatorios`.

Mientras la conversación siga abierta, los mensajes posteriores se envían siempre al
mismo agente. Por ejemplo, si el usuario está indicando los kilos y el silo de un pedido
de pienso, Brain seguirá enviando sus respuestas a `PedidoPienso`. No cambia
automáticamente a `Recordatorios`, aunque el usuario mencione una alarma.

Para empezar una tarea distinta, primero se debe cerrar la conversación actual. Vuestro
agente debe detectar peticiones como «salir», «cancelar» o «terminar» y llamar a
`self.end_conversation()`. En el siguiente mensaje del usuario, Brain volverá a escoger
entre `PedidoPienso` y `Recordatorios`.

Ejemplo: el usuario está en `PedidoPienso`, dice «salir» y el agente cierra la
conversación. Si después dice «avísame en diez minutos», Brain podrá dirigir el nuevo
mensaje a `Recordatorios`. El cierre se explica también en
[Cierre de conversación](#cierre-de-conversación) y en las guías de cada agente.

La conversación también caduca automáticamente tras más de dos horas sin interacción.

## Qué programáis vosotros

Vosotros no tocáis:

- el firmware del reloj durante la implementación obligatoria
- `brain`
- acceso directo a la BBDD
- OpenAI API key
- transcripción de audio
- text-to-speech

Vosotros sí desarrolláis:

- el prompt del agente
- la máquina de estados del agente
- la validación de la salida del LLM
- la lógica de negocio del agente
- el `reply` final y `agent_state`

## Estructura de la plantilla

- `app.py`
- `call_LLM.py`
- `config.py`
- `PedidoPienso/`
- `Recordatorios/`
- `watch_chatbot/` (firmware disponible solo para la mejora opcional de interfaz)

## Qué tenéis ya resuelto

En `app.py` ya están resueltos:

- `POST /agent`
- `POST /register`
- `GET /health`
- registro automático contra `brain`
- llamada al LLM vía `brain`
- carga de `previous_state`
- devolución de `agent_state`
- helpers HTTP hacia endpoints de negocio de `brain`

`app.py` es el archivo que debéis ejecutar con `python app.py`. Arranca el servidor
Flask del grupo y escucha, por defecto, en el puerto local `5000`. Brain no puede
acceder directamente a ese puerto de vuestro ordenador, por lo que ngrok debe apuntar
a ese mismo puerto con `ngrok http 5000`.

De este modo, ngrok genera una URL pública y la redirige a vuestro servidor local:

```text
https://URL-DE-NGROK/agent -> http://127.0.0.1:5000/agent
```

Esa URL pública terminada en `/agent` es la que debéis indicar en
`PUBLIC_ENDPOINT_URL`. Al arrancar `app.py`, la plantilla la registra automáticamente
en Brain para el `DEVICE_ID` configurado.

Cada reloj tiene un identificador único, llamado `DEVICE_ID`, ya configurado en su
firmware. Está escrito en una pegatina en la parte trasera del reloj con formato
`ratonX`, donde `X` es el número asignado a ese reloj.

Debéis indicar en `config.py` el identificador del reloj asignado a vuestro grupo.
Sustituid únicamente la `X` por el número de vuestra etiqueta. Por ejemplo, si la
pegatina indica `raton4`:

```python
DEVICE_ID = "raton4"
```

No inventéis ni reutilicéis el identificador de otro reloj.

En principio no debéis modificar `app.py`: ya contiene el servidor Flask, el registro,
la llamada al LLM y los helpers de Brain. El trabajo del reto debe hacerse dentro de
las carpetas de cada agente y sus prompts.

Las clases base de los agentes ya incluyen la entrada, el estado inicial, la salida y
`end_conversation()`. La lógica interna del agente se deja intencionadamente sin
implementar: cada grupo debe diseñar sus validaciones, estados auxiliares y helpers.

La plantilla ya llama al LLM (modelo de lenguaje) con vuestro prompt, el estado
anterior y el nuevo mensaje del usuario. El LLM interpreta lo que ha dicho el usuario
y devuelve el JSON definido en el prompt, rellenando o actualizando sus campos.
Lo recibís como un diccionario de Python en `self.chatGPTResponse`.

Debéis desarrollar el prompt y validar esa propuesta: comprobar datos con Brain,
decidir el estado, pedir aclaraciones si hace falta y ejecutar acciones solo después
de validar y recibir confirmación. **El LLM no garantiza que un dato exista ni que el
pedido o recordatorio sea válido**, aunque devuelva `Validado = "Si"`.

En cada petición, `app.py` hace siempre este ciclo:

1. crea el agente con el `previous_state` recibido
2. llama al LLM y entrega su JSON al agente
3. llama a `validateResponse()`
4. llama a `processResponse()`
5. devuelve `build_result()` a Brain

Por tanto, debéis implementar al menos `validateResponse()` y `processResponse()`
en cada agente, manteniendo el contrato de entrada y salida descrito en esta guía.

Desde un método del agente, podéis acceder a los datos y preparar la respuesta así:

```python
model_parms = self.chatGPTResponse["ModelParms"]
estado = model_parms["Estado"]
self.set_message("¿Qué dato quieres indicar?", "Indica el dato.")
```

`set_message(texto, voz)` rellena `Message_text` y `Message_voice`; `build_result()`
los convierte automáticamente en `reply` y `voice_reply`. Usad una voz breve.
Los ejemplos de las guías ilustran el acceso a los datos, no sustituyen las validaciones.

## Mejora opcional: interfaz del reloj

Cuando los dos agentes obligatorios funcionen correctamente, podéis mejorar la interfaz
del reloj como posible criterio de desempate. Esta parte es opcional: no compensa que
fallen pedidos de pienso o recordatorios.

El código del firmware está en `watch_chatbot/`. Consultad
[GUIA_PERSONALIZACION_RELOJ.md](watch_chatbot/GUIA_PERSONALIZACION_RELOJ.md) antes de
modificarlo. Las mejoras deben conservar la grabación y envío de audio, las respuestas
de voz, los recordatorios, los controles físicos y la conexión del reloj.

## Mejoras libres de agentes

Cuando hayáis completado todas las reglas obligatorias y, si lo deseáis, la mejora visual
del reloj, podéis añadir funcionalidades propias a `PedidoPienso` o `Recordatorios`.
Las mejoras útiles y bien integradas que respeten los contratos existentes contarán como
criterio de desempate.

## Configuración mínima

En `config.py`:

- `BRAIN_BASE_URL` no modificar esta variable
- `BRAIN_TOKEN` no modificar esta variable
- `DEVICE_ID` obligatorio: sustituid `ratonX` por el identificador escrito en la pegatina trasera de vuestro reloj
- `LOCAL_PORT` modificadlo solo si el puerto predefinido está ocupado en vuestro ordenador
- `PUBLIC_ENDPOINT_URL` obligatorio: indicad vuestra URL pública de ngrok terminada en `/agent`

La organización proporciona los valores de Brain y configura el modelo de IA de forma centralizada.
Debéis configurar
`DEVICE_ID` con el de vuestro reloj y `PUBLIC_ENDPOINT_URL` con vuestra URL de ngrok.
Solo modificad `LOCAL_PORT` si el puerto `5000` está ocupado.

## Ngrok

`brain` necesita una URL pública para llamar a vuestro `POST /agent`.

Por eso necesitáis `ngrok`.

### Primer uso

Necesitáis tener Python instalado en el ordenador. La plantilla requiere Python 3.8
o superior; para el reto recomendamos Python 3.11 o 3.12 de 64 bits. No sirven
Python 2 ni versiones anteriores a Python 3.8.

Comprobadlo desde una terminal:

```powershell
python --version
```

Si el comando no existe o muestra una versión anterior, instalad Python 3.11 o 3.12
desde [python.org](https://www.python.org/downloads/). Durante la instalación en
Windows, marcad la opción **Add python.exe to PATH**. Cerrad y abrid de nuevo la
terminal antes de continuar.

Antes de ejecutar `app.py` por primera vez, instalad las dependencias desde la
carpeta que contiene `requirements.txt`. Debéis hacerlo también si actualizáis ese
archivo o si cambiáis de entorno de Python.

```powershell
python -m pip install -r requirements.txt
```

El archivo fija las versiones de `Flask` y `requests` que necesita la plantilla.
El comando usa el mismo intérprete `python` con el que arrancaréis el servidor,
evitando instalar las librerías en otro entorno por error. No necesitáis instalar
ninguna librería adicional para ejecutar la plantilla inicial.

`ngrok.exe` ya está incluido en esta carpeta; no necesitáis descargarlo.

1. registraros en la web de ngrok
2. copiar vuestro token personal
3. abrir una terminal en la carpeta que contiene `app.py` y `ngrok.exe`
4. ejecutar:

```powershell
.\ngrok.exe config add-authtoken TU_TOKEN_DE_NGROK
```

Si `ngrok` no arranca o muestra un error, actualizadlo y comprobad la versión:

```powershell
.\ngrok.exe update
.\ngrok.exe version
```

### Arranque normal

1. Abrir una terminal en la carpeta de `app.py` y arrancar ngrok. Si el puerto
   `5000` está ocupado en vuestro ordenador, elegid un puerto libre, actualizad
   `LOCAL_PORT` en `config.py` y usad ese mismo puerto al arrancar ngrok:

```powershell
.\ngrok.exe http 5000
```

Por ejemplo, si configuráis `LOCAL_PORT = 5050`, ejecutad:

```powershell
.\ngrok.exe http 5050
```

2. Copiar la URL pública y guardarla en `config.py`, en `PUBLIC_ENDPOINT_URL`, terminada en `/agent`.

Ejemplo:

```python
PUBLIC_ENDPOINT_URL = "https://abc123.ngrok-free.app/agent"
```

3. Abrir otra terminal en la misma carpeta y arrancar Flask:

```powershell
python app.py
```

Mantened ambas terminales abiertas. Al arrancar, `app.py` registra la URL en Brain;
no hace falta ejecutar ningún registro manual. Si ya estaba arrancado, reiniciadlo.
La plantilla sin completar dará errores `NotImplementedError` al atender al usuario;
debéis implementar los métodos de cada agente para probar su conversación.

### Importante

Si cerráis `ngrok` y lo volvéis a abrir:

1. Comprobad la URL, porque puede cambiar.
2. Si cambia, actualizad `PUBLIC_ENDPOINT_URL`.
3. Reiniciad `app.py` para que registre el nuevo valor.

## Contrato de entrada

Esta es la parte relevante de la petición que recibe `app.py` desde Brain.
No es el JSON del LLM: la plantilla lo usa para inicializar el agente y realizar la llamada.

```json
{
  "device_id": "raton1",
  "agent": "NOMBRE_DEL_AGENTE",
  "selected_agent": "NOMBRE_DEL_AGENTE",
  "user_text": "Mensaje del usuario",
  "previous_state": {
    "ModelName": "NOMBRE_DEL_AGENTE",
    "ModelParms": {},
    "Message_text": "",
    "Message_voice": ""
  }
}
```

En el agente, el texto está en `self.userMessageText`, el estado anterior en
`self.prevState` y la nueva propuesta del LLM en `self.chatGPTResponse`.

## Contrato de salida

`build_result()` ya construye esta salida a partir de vuestro `self.chatGPTResponse`;
no debéis enviarla manualmente al reloj:

```json
{
  "reply": "Texto para el reloj",
  "voice_reply": "Texto para voz",
  "delete_conversation": false,
  "agent_state": {
    "ModelName": "NOMBRE_DEL_AGENTE",
    "ModelParms": {},
    "Message_text": "Texto para el reloj",
    "Message_voice": "Texto para voz"
  }
}
```

## Cierre de conversación

Para cerrar la conversación desde un agente, llamad a `self.end_conversation()`.
La plantilla convertirá esa intención en `delete_conversation: true`; no debéis borrar
registros ni acceder directamente a la BBDD desde vuestro agente.
