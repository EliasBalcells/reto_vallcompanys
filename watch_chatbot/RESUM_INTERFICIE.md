# Interfície del rellotge: resum

Disseny «Nit»: fons negre càlid, tinta crema i un únic accent taronja. Només es toca `watch_ui.cpp` (i dues línies de `watch_app.h`/`watch_app.cpp`, vegeu avall); no s'ha tocat cap fitxer prohibit per la guia.

## Pantalles

| Pantalla | Què mostra |
|---|---|
| Inici | «Vall Companys» gran i una barra de càrrega (en arrencar i en connectar la WiFi) |
| Menú | Data, hora gran i dues accions (*Pedir pienso*, *Recordatorio*); es veu en arrencar i després de 90 s sense activitat |
| Grabando | Quadrat taronja, cronòmetre en viu i «BOOT enviar / PWR cancelar» |
| Pensando | Tres quadrats animats mentre l'agent respon |
| Xat | Missatges propis clars a la dreta, respostes grises a l'esquerra |
| Alarma | Camp taronja a pantalla completa, hora enorme, missatge i «PWR cerrar» |

Lliscar al menú obre el xat. **Lliscar amunt dos cops des del missatge més recent torna al menú sense esborrar res** (el primer només avisa: «Arriba otra vez: menú»; lliscar cap avall mostra missatges més antics). BOOT + PWR esborra el xat (i torna al menú).

## Decisions de disseny
- Plans de color sense vores, ombres ni píndoles; la separació és un petit canvi de to.
- Mides enteres de la font bitmap (2, 3, 4, 7, 8, 10, 11, 14): no hi ha tipografies lliures.
- Elements de les cantonades a ~40 px de la vora per la pantalla arrodonida.
- Sense icones decoratives ni animacions que no serveixin: només el cronòmetre i els quadrats de «Pensando».

## Canvis fora de `watch_ui.cpp`
- `watch_app.h`: dues funcions de color (`uiColorInk`, `uiColorOnInk`).
- `watch_app.cpp`: `DEVICE_ID = "raton13"` i la WiFi `HackEPS13` / `reto.vallcompanys13` (només la `X` → `13`, com permet la guia).

## Arranjament important: tocs perduts sense PC
Sense cap ordinador llegint el port sèrie, una escriptura de log pot quedar bloquejada i el bucle principal perd els tocs breus a BOOT. El firmware ara fa `USBSerial.setTxTimeoutMs(0)` a `loadWiFiCredentials()` (que s'executa a totes les rutes d'arrencada).

## Compilar i carregar

```bash
arduino-cli compile --upload -p /dev/ttyACM0 --fqbn esp32:esp32:esp32s3 watch_chatbot
```

Cal `arduino-cli`, `esp32:esp32` i les biblioteques `ArduinoJson` i `GFX Library for Arduino`. Tingueu en compte que carregar el firmware deixa el rellotge fora de joc uns minuts.

## Límits coneguts
- El firmware ocupa el 95% de l'espai de programa: qualsevol funció gran nova exigiria canviar l'esquema de particions.
- Els colors s'han de validar al rellotge real (les línies fines mostren bandes).
- El logo és el nom en text; pendent de substituir pel logo real.
- El resum del *pedido* en targeta de la maqueta no s'ha implementat (requereix dades estructurades de l'agent).
