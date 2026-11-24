# Guía rápida del reloj

El reloj ya está programado: podéis hablar con el bot, leer sus respuestas y recibir alarmas. **BOOT es el botón de arriba** (grabar / subir volumen) y **PWR es el botón de abajo** (cancelar / bajar volumen).

Antes de configurar el backend, mirad la pegatina de la parte trasera del reloj. El
valor `ratonX` que aparece es su `DEVICE_ID`; debéis copiarlo en `config.py` de
vuestra plantilla.

## Hablar con el bot

Cada grupo recibe un móvil con la zona Wi-Fi ya configurada para su reloj. Mantened
activados los datos móviles y la zona Wi-Fi del móvil mientras usáis el reloj. No debéis
configurar redes ni cargar firmware para empezar a trabajar.

Para un reloj con `DEVICE_ID = "raton5"`, la red asignada es `hackEPS5` y la contraseña
es `reto.vallcompanys5`. Solo si recompiláis el firmware, sustituid la `X` por vuestro
número en `DEVICE_ID`, `DEFAULT_WIFI_SSID` y `DEFAULT_WIFI_PASS`.

1. Pulsad brevemente **BOOT** y soltadlo. Esperad a que aparezca «Grabando...» y hablad cerca del reloj.
2. Pulsad otra vez **BOOT** y soltadlo para terminar la grabación y enviar el audio.
3. Esperad la respuesta: aparecerá en el chat y, si incluye voz, se reproducirá automáticamente.

No hace falta mantener BOOT pulsado mientras habláis.

## Controles rápidos

| Acción | Cómo hacerlo |
| --- | --- |
| Cancelar la grabación sin enviarla | Pulsad brevemente **PWR** mientras aparece «Grabando...». |
| Detener la voz de una respuesta | Pulsad brevemente **PWR** mientras suena. El texto sigue en el chat. |
| Subir el volumen | Mantened **BOOT** pulsado aproximadamente un segundo. Seguirá subiendo mientras lo mantengáis. |
| Bajar el volumen | Mantened **PWR** pulsado aproximadamente un segundo. Seguirá bajando mientras lo mantengáis. |
| Limpiar los mensajes mostrados | Pulsad **BOOT** y **PWR** a la vez en la pantalla de chat. Solo borra los bocadillos guardados en el reloj. |
| Ver mensajes anteriores o posteriores | Deslizad el dedo hacia arriba o abajo en el chat cuando el reloj esté en reposo. |
| Despertar la pantalla | Tocad la pantalla o pulsad un botón. Después, pulsad BOOT de nuevo si queréis grabar. |
| Cerrar una alarma o recordatorio | Pulsad brevemente **PWR**. Se cierra el aviso y deja de sonar. |

La cancelación descarta el audio **durante la grabación**. Una vez aparece «Enviando audio...», el envío ya no se puede cancelar desde el reloj.

Ajustad el volumen cuando no estéis grabando; también podéis hacerlo mientras se reproduce una respuesta. Una pulsación corta de PWR detiene la voz y una larga baja el volumen.

## Consejos

- Hablad con claridad y esperad la respuesta antes de grabar otro mensaje.
- La pantalla se atenúa y se apaga tras un tiempo sin uso; el chat se conserva.
- Las alarmas suenan en bucle, con una pausa entre repeticiones, hasta que las cerráis.
- Para cambiar de agente, decid «salir» y, en el siguiente mensaje, pedid la nueva tarea. Esto requiere que el grupo haya implementado la salida del agente.
