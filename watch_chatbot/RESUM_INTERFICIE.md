# Interfície del rellotge: resum

Disseny «Nit blava», amb els colors de Vall Companys (extrets del logo i de la web): blau corporatiu `#00406E`, blau clar `#93B3D4` i blau viu `#1B78E2` sobre un fons blau gairebé negre (`#06121C`). Cap color fora de la marca. Només es toca `watch_ui.cpp` (i dues línies de `watch_app.h`/`watch_app.cpp`, vegeu avall); no s'ha tocat cap fitxer prohibit per la guia.

## Pantalles

| Pantalla | Què mostra |
|---|---|
| Inici | Logo de Vall Companys sobre el blau de marca, barra de càrrega i estat (en arrencar i en connectar la WiFi) |
| Menú | Data, hora gran i dues accions (*Pedir pienso* en blau de marca, *Recordatorio* en blau clar); es veu en arrencar i després de 90 s sense activitat |
| Grabando | Quadrat blau que parpelleja, cronòmetre en viu, **barres que reaccionen al volum de la veu** i «BOOT enviar / PWR cancelar» |
| Pensando | La paraula centrada a la pantalla i una ona de 5 barres que puja i baixa en cadena mentre l'agent respon |
| Xat | Missatges propis en blau clar a la dreta, respostes en blau fosc a l'esquerra |
| Alarma | Camp blau viu a pantalla completa, hora enorme, missatge i «PWR cerrar» sobre una franja fosca |

Lliscar al menú obre el xat. **Lliscar amunt dos cops des del missatge més recent torna al menú sense esborrar res** (el primer només avisa: «Arriba otra vez: menú»; lliscar cap avall mostra missatges més antics). BOOT + PWR esborra el xat (i torna al menú).

## Decisions de disseny
- Plans de color sense vores, ombres ni píndoles; la separació és un petit canvi de to.
- Mides enteres de la font bitmap (2, 3, 4, 7, 8, 10, 11, 14): no hi ha tipografies lliures.
- Elements de les cantonades a ~40 px de la vora per la pantalla arrodonida.
- Sense icones decoratives ni animacions que no serveixin: el quadrat i el cronòmetre de «Grabando», les barres de veu i l'ona de «Pensando».

## Canvis fora de `watch_ui.cpp`
- `watch_app.h`: dues funcions de color (`uiColorInk`, `uiColorOnInk`).
- `watch_app.cpp`: `DEVICE_ID = "raton13"` i la WiFi `HackEPS13` / `reto.vallcompanys13` (només la `X` → `13`, com permet la guia).

## Barres de veu
Mentre grava, es llegeix (només lectura) el buffer d'àudio `audioScratch` que el firmware ja declara compartit a `watch_app.h`: es calcula el pic de volum de cada ~100 ms i es dibuixen 15 barres, la més recent a la dreta. No es modifica `watch_audio.cpp` ni cap constant d'àudio. Totes les mides i posicions són parelles, com demana la pantalla AMOLED.

## Arranjament important: tocs perduts sense PC
Sense cap ordinador llegint el port sèrie, una escriptura de log pot quedar bloquejada i el bucle principal perd els tocs breus a BOOT. El firmware ara fa `USBSerial.setTxTimeoutMs(0)` a `loadWiFiCredentials()` (que s'executa a totes les rutes d'arrencada).

## Logo
El logo és un bitmap de 4 nivells (entre el blau de marca i el blanc) comprimit per ratxes (~7 KB en lloc de 19 KB), a `watch_chatbot/watch_logo.h`, generat amb:

```bash
python3 scripts/logo_a_bitmap.py logo.png 330 --preview vista.png
```

L'script detecta el color de fons, retalla el logo, comprova que la descompressió dona exactament la imatge i exigeix alçada múltiple de 6 i amplada parella (la pantalla només accepta finestres de dibuix alineades). Per canviar-lo, regenera el fitxer i torna a compilar.

## Compilar i carregar

```bash
arduino-cli compile --upload -p /dev/ttyACM0 --fqbn esp32:esp32:esp32s3 watch_chatbot
```

Cal `arduino-cli`, `esp32:esp32` i les biblioteques `ArduinoJson` i `GFX Library for Arduino`. Tingueu en compte que carregar el firmware deixa el rellotge fora de joc uns minuts.

## Límits coneguts
- El firmware ocupa el 96% de l'espai de programa (la plantilla original ja n'ocupava el 95%; el logo en pren uns 7 KB): qualsevol funció gran nova exigiria canviar l'esquema de particions, que no s'ha tocat perquè la guia indica compilar amb la configuració per defecte.
- Els colors s'han de validar al rellotge real (les línies fines mostren bandes).
- El resum del *pedido* en targeta de la maqueta no s'ha implementat (requereix dades estructurades de l'agent).
