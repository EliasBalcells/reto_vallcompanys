# Personalización opcional del reloj

Esta parte es opcional y se valorará solo como posible desempate cuando los agentes de
pedidos de pienso y recordatorios funcionen correctamente. El objetivo es mejorar la
interfaz del reloj sin romper sus funcionalidades.

## Qué podéis mejorar

Podéis modificar colores, tipografías, tamaños, márgenes, bocadillos del chat, pantallas
e iconos. El archivo recomendado para estos cambios es `watch_ui.cpp`.

También podéis ajustar las constantes visuales `CHAT_*` de `watch_app.cpp`, como tamaño
del texto, márgenes, altura de línea o espaciado de los bocadillos.

## Qué no debéis modificar

No modifiquéis estos archivos, porque contienen la configuración de hardware, red,
audio y ejecución del reloj:

- `pin_config.h`
- `watch_audio.cpp`
- `watch_network.cpp`
- `watch_hardware.cpp`
- `watch_runtime.cpp`
- `es7210.c`, `es7210.h`, `es8311.c`, `es8311.h` y `es8311_reg.h`

En `watch_app.cpp`, conservad estas constantes de conectividad y recordatorios:

- `DEFAULT_WIFI_SSID`
- `DEFAULT_WIFI_PASS`
- `SERVER_URL`
- `FIRMWARE_TAG`
- `SPAIN_TZ`
- `REMINDER_PENDING_PATH`
- `REMINDER_SHOWN_PATH`
- `REMINDER_DISMISS_PATH`
- `REMINDER_POLL_INTERVAL_MS`

La única modificación permitida en `DEVICE_ID`, `DEFAULT_WIFI_SSID` y
`DEFAULT_WIFI_PASS` es sustituir la `X` por el número de vuestra etiqueta. Por ejemplo,
para `raton5` deben quedar `raton5`, `HackEPS5` y `reto.vallcompanys5`.

También debéis conservar la configuración de audio, los pines I2S, las rutas de
archivos WAV y el directorio `/sounds/`.

En concreto, no modifiquéis `RECORD_BUTTON_PIN`, la lectura de PWR por el AXP2101, las constantes
`TOUCH_*`, `DISPLAY_*`, `AUDIO_I2S_*`, `AUDIO_ENABLE_PIN`, `AUDIO_I2C_PORT`,
`AUDIO_SAMPLE_RATE`, `AUDIO_BITS_PER_SAMPLE`, `AUDIO_CHUNK_BYTES`,
`RECORDING_FILE_PATH` ni `RESPONSE_AUDIO_FILE_PATH`.

La plantilla se entrega con estos valores de ejemplo:

```cpp
const char *const DEVICE_ID = "ratonX";
const char *const DEFAULT_WIFI_SSID = "HackEPSX";
const char *const DEFAULT_WIFI_PASS = "reto.vallcompanysX";
```

Antes de cargar firmware, sustituid la `X` de los tres valores por el número que aparece
en la pegatina de vuestro reloj. Por ejemplo, si la etiqueta indica `raton4`:

```cpp
const char *const DEVICE_ID = "raton4";
const char *const DEFAULT_WIFI_SSID = "HackEPS4";
const char *const DEFAULT_WIFI_PASS = "reto.vallcompanys4";
```

No renombréis ni eliminéis estas variables. Si cargáis valores incorrectos, el reloj no
podrá conectarse o enviará y recibirá la conversación de otro equipo.

Después de una modificación visual, el reloj debe seguir pudiendo grabar y enviar audio,
mostrar y reproducir respuestas, consultar recordatorios y cerrar una alarma con el
botón PWR.

## Compilar y cargar el firmware

No necesitáis hacer esto para completar el reto obligatorio. Solo es necesario si queréis
probar una mejora de interfaz. La organización proporciona el reloj y su cable USB.

1. Instalad [Arduino IDE 2](https://www.arduino.cc/en/software).
2. En el gestor de placas, instalad `esp32 by Espressif Systems`.
3. En el gestor de bibliotecas, instalad `ArduinoJson` y `Arduino GFX Library`.
4. Conectad el reloj al ordenador mediante el cable USB.
5. Abrid `watch_chatbot.ino` desde Arduino IDE.
6. Seleccionad la placa `ESP32S3 Dev Module` y el puerto COM correspondiente al reloj.
7. Comprobad el `DEVICE_ID`, compilad y cargad el firmware.

Todas las fuentes necesarias del sketch están en esta carpeta. Antes de cargarlo,
guardad una copia de vuestros cambios y comprobad que el reloj sigue funcionando con su
identificador asignado.
