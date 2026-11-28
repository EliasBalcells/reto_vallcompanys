"""Copia local de los datos de Brain (granjas, lotes, silos, programas y piensos).

Sale de un volcado de solo lectura de la API de Brain (brain_local/dump/, 28/11/2026
17:54, device raton13). Sirve para:

- construir funcionalidades nuevas con tablas propias junto a los datos de Brain
  (el comunicado oficial permite bases de datos locales con datos inventados);
- probar sin conexión: `api()` devuelve los mismos helpers de lectura que
  `build_pedido_pienso_brain_api()` de app.py, con la misma forma de respuesta.

No sustituye a Brain en el reto: los pedidos y recordatorios reales se crean siempre
en Brain. Los datos son una foto fija: `Real` del programa no se actualiza.

    from brain_local import db
    db.construir()                       # (re)crea brain_local/brain_local.sqlite3
    db.get_farm_lots("0001")["lots"]     # misma forma que Brain
"""
