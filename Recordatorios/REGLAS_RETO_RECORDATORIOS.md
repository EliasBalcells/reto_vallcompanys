# Reglas del reto: agente Recordatorios

## Objetivo

Construir un agente `Recordatorios` que permita crear recordatorios para el reloj.

## Reglas obligatorias

### 1. Crear recordatorios válidos

Debe poder crear un recordatorio indicando como mínimo:

- fecha
- hora

El texto puede ser opcional.

Debe poder crearse también una alarma sin texto, por ejemplo:

- `avísame el 20-08-2027 a las 10:00`, sin mensaje adicional

En ese caso, lo obligatorio sigue siendo que llegue al reloj y suene.
Las expresiones relativas como «en 10 minutos» se contemplan en la mejora opcional
de matching más natural.

### 2. Fecha y hora válidas

El agente debe validar que la fecha y la hora tengan formato coherente y representen un instante válido.

Formato recomendado para enviar a `brain` y a la BBDD:

- `YYYY-MM-DD HH:MM`

También podéis normalizar a:

- `YYYY-MM-DD HH:MM:SS`

Lo importante es que antes de llamar al endpoint el agente convierta los datos a un formato estable y compatible con la BBDD.

### 3. El recordatorio debe quedar en el futuro

No se debe crear un recordatorio en el pasado.

### 4. Tono permitido

Los únicos tonos válidos son `tono1`, `tono2` y `tono3`. Si el usuario no indica
tono, o indica uno no válido, el agente debe usar `tono1`.

### 5. Confirmación antes de crear

Antes de crear el recordatorio, el agente debe mostrar un resumen y pedir confirmación.

### 6. Poder salir del agente

El usuario debe poder salir del agente en cualquier momento.

Cuando eso ocurra:

- llamad a `self.end_conversation()`
- `brain` borrará la conversación activa al terminar la petición

## Reglas opcionales

### 1. Consultar recordatorios existentes

El agente puede listar recordatorios activos para el `device_id`.

### 2. Cancelar recordatorios

El agente puede cancelar un recordatorio existente usando su `ReminderId`.

### 3. Matching más natural

El agente puede resolver expresiones como:

- "mañana a las 9"
- "esta tarde"
- "en 10 minutos"

## Resumen de evaluación

Se considerará una solución mínima válida si:

- construye un recordatorio con fecha y hora, con o sin texto
- valida fecha/hora
- usa tonos válidos
- crea una alarma que suena en el reloj
- pide confirmación antes de crear
- permite salir del agente
