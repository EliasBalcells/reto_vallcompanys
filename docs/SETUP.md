# Arrencar el Flask local, ngrok i `config.py`

Passos de la plantilla, en català. La guia oficial (`GUIA_PARTICIPANTES.md`, seccions «Configuración mínima» i «Ngrok») està escrita per a PowerShell i Windows. Aquí es repeteix aquell camí i, a sota de cada pas que depèn del sistema, l'alternativa per a macOS i Linux.

El binari que ve al repo, `ngrok.exe`, és un executable de Windows (PE32+, x86-64). A macOS i Linux no s'ha d'executar. No el substituïu dins del repo per un binari d'un altre sistema, i no hi pugueu el token d'ngrok ni una `config.py` amb el `DEVICE_ID` real o l'URL pública.

`.gitignore` no ignora `config.py`. El fitxer ha de continuar al repo amb els valors de plantilla. Els canvis locals es queden sense commit.

## 1. Què diu `config.py`

Obriu `config.py` a l'arrel. Només es toquen les variables que la guia marca com a modificables.

| Variable | Què fer |
| --- | --- |
| `BRAIN_BASE_URL` | No modificar. |
| `BRAIN_TOKEN` | No modificar. No el copieu a un altre fitxer, a la documentació ni a un missatge de commit. |
| `DEVICE_ID` | Obligatori. El valor de l'adhesiu del darrere del rellotge, amb la forma `ratonX`. |
| `LOCAL_PORT` | `5000` per defecte. Canvieu-lo només si aquest port està ocupat, i useu el mateix port a ngrok. |
| `PUBLIC_ENDPOINT_URL` | Obligatori. L'URL `https` que mostra ngrok, acabada en `/agent`, sense barra final de més. |
| `AUTO_REGISTER_ON_STARTUP` | No modificar. Amb `True`, en arrencar es registra l'URL a Brain. |
| `HTTP_TIMEOUT_SECONDS` | `30`. El comentari del fitxer permet pujar-lo només si les crides a Brain fan timeout. |

Exemple de les dues línies que sí canvieu, amb el número de l'adhesiu i una URL fictícia com la de la guia:

```python
DEVICE_ID = "raton4"
PUBLIC_ENDPOINT_URL = "https://abc123.ngrok-free.app/agent"
```

Substituïu el valor sencer de `PUBLIC_ENDPOINT_URL`. El de la plantilla és el text `<<URL PUBLICA GENERADA POR NGROK>>/agent`. Si arrenqueu `app.py` sense canviar-lo, el registre enviarà aquest text a Brain.

L'URL d'ngrok es coneix després del pas 4. Podeu deixar `DEVICE_ID` llest abans, i `PUBLIC_ENDPOINT_URL` just abans d'arrencar Flask.

## 2. Python i dependències

La plantilla exigeix Python 3.8 o superior i recomana Python 3.11 o 3.12 de 64 bits. No serveix Python 2 ni cap versió anterior a la 3.8.

`requirements.txt` fixa `Flask==3.0.3` i `requests==2.32.3`. No cal cap altra llibreria per arrencar la plantilla. `jellyfish`, que la guia de PedidoPienso esmenta com a tècnica possible de matching, no hi és: si l'useu, serà una dependència nova vostra.

### Windows (tal com la guia)

Comproveu l'intèrpret:

```powershell
python --version
```

Si no existeix o és massa antic, instal·leu Python 3.11 o 3.12 des de [python.org](https://www.python.org/downloads/) i marqueu **Add python.exe to PATH**. Tanqueu la terminal i obriu-ne una de nova.

Des de la carpeta que conté `requirements.txt`:

```powershell
python -m pip install -r requirements.txt
```

### macOS i Linux

El comandament de la guia és `python`. En molts sistemes aquest nom no existeix i l'intèrpret és `python3`. Useu el que respongui amb 3.11 o 3.12 (3.8 o superior també compleix el mínim de la guia):

```bash
python3 --version
python3 -m pip install -r requirements.txt
```

Instal·leu les dependències amb el mateix intèrpret amb què arrencareu `app.py`. La plantilla no demana un entorn virtual. Si `pip` es nega perquè l'intèrpret del sistema és «externally managed», creeu-ne un, activeu-lo i instal·leu-hi els requisits; arrenqueu `app.py` amb aquell mateix intèrpret.

A la resta d'aquesta guia, on Windows diu `python`, a macOS i Linux llegiu `python3` si `python` no és la versió bona.

## 3. Compte i token d'ngrok (un sol cop)

1. Registreu-vos a [ngrok](https://ngrok.com/) i copieu el token personal del tauler.
2. El token es desa a la configuració local d'ngrok, no al repo. No el poseu a `config.py` ni el commiteu.
3. Un sol túnel cap al port de Flask, i una sola instància de Flask amb el `DEVICE_ID` de l'equip. Si dues persones registren el mateix `DEVICE_ID`, l'última escriptura és la que Brain farà servir.

### Windows

Obriu una terminal a la carpeta on hi ha `app.py` i `ngrok.exe`:

```powershell
.\ngrok.exe config add-authtoken TU_TOKEN_DE_NGROK
```

Si no arrenca:

```powershell
.\ngrok.exe update
.\ngrok.exe version
```

### macOS

No useu `ngrok.exe`. La pàgina oficial ([ngrok.com/download/mac-os](https://ngrok.com/download/mac-os)) instal·la el binari natiu. Amb Homebrew:

```bash
brew install ngrok
ngrok config add-authtoken TU_TOKEN_DE_NGROK
```

Si no useu Homebrew, baixeu el zip de la vostra arquitectura (Apple Silicon o Intel) des d'aquella pàgina, descomprimiu-lo i feu servir el mateix `ngrok config add-authtoken`.

### Linux

No useu `ngrok.exe`. Seguiu [ngrok.com/download/linux](https://ngrok.com/download/linux) per a la vostra arquitectura. La pàgina mostra instal·lació per apt, per snap i un tarball. Després:

```bash
ngrok config add-authtoken TU_TOKEN_DE_NGROK
```

`ngrok update` és l'equivalent de `.\ngrok.exe update`. `ngrok config check` mostra on ha quedat el token, fora del repo.

## 4. Arrencar ngrok

Feu-ho abans d'`app.py`. Brain no arriba al port local; ngrok li dona una URL pública que ha d'apuntar al mateix port que `LOCAL_PORT`.

### Windows, port 5000

```powershell
.\ngrok.exe http 5000
```

Si heu posat `LOCAL_PORT = 5050`:

```powershell
.\ngrok.exe http 5050
```

### macOS i Linux

El mateix, amb el binari natiu i el port que tingueu a `config.py`:

```bash
ngrok http 5000
```

Deixeu aquesta terminal oberta. A la línia `Forwarding`, copieu l'URL `https` (la forma habitual del pla gratuït és `https://alguna-cosa.ngrok-free.app`). No copieu l'adreça `http://127.0.0.1:5000`.

## 5. Desar l'URL i arrencar Flask

1. Enganxeu l'URL a `PUBLIC_ENDPOINT_URL` i afegiu-hi `/agent` al final, com a l'exemple del pas 1.
2. En una altra terminal, a la mateixa carpeta, arrenqueu la plantilla.

Windows:

```powershell
python app.py
```

macOS i Linux, si `python` no és l'intèrpret del pas 2:

```bash
python3 app.py
```

`app.py` escolta a `0.0.0.0` al `LOCAL_PORT`, amb `debug=False` i `use_reloader=False`. Desar un `.py` no recarrega el servidor: després de cada canvi de codi cal aturar-lo i tornar-lo a arrencar. Les dues terminals (ngrok i Flask) s'han de quedar obertes.

En arrencar, si `AUTO_REGISTER_ON_STARTUP` segueix a `True`, es fa un `POST` a Brain (`/register_endpoint`) amb el `DEVICE_ID` i l'URL. No cal un registre manual si aquest pas va bé.

## 6. Comprovar que ha quedat bé

`GET /health` només diu que Flask respon. El registre a Brain és una altra cosa: si falla, el procés continua igualment.

Al log de Flask ha d'aparèixer `URL publica registrada en brain`. Si apareix `Fallo el auto-registro al arrancar`, el servidor és viu però Brain no té l'URL. Reviseu el token d'ngrok, que l'URL acabi en `/agent` i que ngrok segueixi obert; corregiu `config.py` i reinicieu `app.py`.

Comprovació local:

```bash
curl -s http://127.0.0.1:5000/health
```

La resposta és un JSON amb `ok`, `device_id`, `public_endpoint_url` i `implemented_agents` (`PedidoPienso` i `Recordatorios`). `public_endpoint_url` ha de ser exactament el valor de `config.py` i ha d'acabar en `/agent`. `device_id` ha de ser el de l'adhesiu, no `ratonX`.

La plantilla sense implementar no falla a `/health`. Un `POST /agent` amb text sí que crida el LLM de Brain i, si la crida funciona, a continuació `validateResponse()` llança `NotImplementedError`. L'excepció no tomba Flask: `/agent` respon HTTP 200 i el text de l'error dins de `reply`. Si Brain no és accessible, el `reply` serà l'error de la crida, no el `NotImplementedError`.

## 7. Si l'URL d'ngrok canvia

Cada vegada que tanqueu ngrok i el torneu a obrir, l'URL pública pot canviar.

1. Mireu la URL nova.
2. Si ha canviat, actualitzeu `PUBLIC_ENDPOINT_URL`.
3. Reinicieu `app.py`.

El comentari de `config.py` diu que cal tornar a executar `/register`. Aquest camí existeix: `POST http://127.0.0.1:5000/register` torna a cridar el mateix registre. Envia l'URL que el procés ja té a memòria, no rellegeix `config.py`. Si heu editat el fitxer, reiniciar `app.py` és el que fa servir el valor nou. La guia de participants descriu aquest reinici, no la crida manual.

No feu commit de l'URL nova.

## 8. Rellotge, sense flashejar

Per comprovar el flux real no cal tocar el firmware ni la Wi-Fi. El mòbil de l'equip comparteix les dades amb el rellotge: deixeu enceses les dades mòbils i la zona Wi-Fi. Els controls són a `GUIA_RELOJ.md`.

L'SSID del codi (`HackEPSX` a `watch_chatbot/watch_app.cpp`) i el de `GUIA_RELOJ.md` (`hackEPS5` per a `raton5`) no coincideixen en majúscules. Per al mínim no recompileu. El detall és a [REGLES.md](REGLES.md), secció del rellotge.

L'ordinador que executa `app.py` ha d'estar en hora d'Espanya. El prompt rep `datetime.now()` sense conversió de zona, i les regles de «quedar en el futur» i de la data d'entrega opcional depenen d'aquesta hora.
