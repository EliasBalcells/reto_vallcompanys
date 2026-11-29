"""Local copy of Brain's data (farms, lots, silos, programs and feeds).

Comes from a read-only dump of Brain's API (brain_local/dump/, 2026-11-28 17:54,
device raton13). It is used to:

- build new features with their own tables next to Brain's data
  (the official notice allows local databases with invented data);
- test offline: `api()` returns the same read helpers as
  `build_pedido_pienso_brain_api()` in app.py, with the same reply shape.

It does not replace Brain in the challenge: real orders and reminders are always
created in Brain. The data is a snapshot: the program's `Real` is not updated.

    from brain_local import db
    db.construir()                       # (re)crea brain_local/brain_local.sqlite3
    db.get_farm_lots("0001")["lots"]     # misma forma que Brain
"""
