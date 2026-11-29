"""Llena las bases LOCALES con un mes de actividad de demostración para el panel.

    python scripts/sembrar_datos_demo.py            # (re)siembra: borra la demo anterior y la vuelve a crear
    python scripts/sembrar_datos_demo.py --limpiar  # solo borra lo sembrado

Qué crea (todo inventado, repetible con semilla fija, coherente con los datos de Brain
de la copia local brain_local):
- pedidos de los últimos 60 días (registro del panel), con el pienso de la etapa o del
  silo y kilos que caben en los silos; ids desde 5000 para no chocar con los reales;
- incidencias sanitarias (abiertas y cerradas) y bajas por lote, una granja por
  encima del umbral;
- pedidos programados en varios estados; mensajes al personal.

No toca Brain: escribe en dashboard/data/*.sqlite3 y brain_local/brain_local.sqlite3
(fuera de git). Lo sembrado se apunta en la tabla demo_sembrado para poder borrarlo.
"""
import json
import os
import random
import sys
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from brain_local import db  # noqa: E402
from dashboard import store  # noqa: E402
from PedidoPienso import mensajes, presencia, programados, sanidad  # noqa: E402

ID_PEDIDO_DEMO = 5000
# 60 días: así la comparación «frente al periodo anterior» del panel es creíble.
DIAS_PEDIDOS = 60
SEMILLA = 2026


def _demo_conn():
    conn = db.conectar()
    conn.execute("CREATE TABLE IF NOT EXISTS demo_sembrado (tabla TEXT, id INTEGER)")
    return conn


def _apuntar(tabla, ids):
    conn = _demo_conn()
    try:
        conn.executemany("INSERT INTO demo_sembrado VALUES (?, ?)", [(tabla, i) for i in ids])
        conn.commit()
    finally:
        conn.close()


def limpiar():
    conn = _demo_conn()
    try:
        sanidad._conn().close()  # asegura que existen las tablas
        mensajes._conn().close()
        for tabla in ("incidencias", "bajas", "mensajes"):
            conn.execute(f"DELETE FROM {tabla} WHERE id IN (SELECT id FROM demo_sembrado WHERE tabla = ?)", (tabla,))
        ids_prog = [r[0] for r in conn.execute("SELECT id FROM demo_sembrado WHERE tabla = 'programados'")]
        conn.execute("DELETE FROM demo_sembrado")
        conn.commit()
    finally:
        conn.close()
    if ids_prog:
        c = programados._connect()
        try:
            c.executemany("DELETE FROM programados WHERE id = ?", [(i,) for i in ids_prog])
            c.commit()
        finally:
            c.close()
    c = store._connect()
    try:
        borrados = c.execute("DELETE FROM pedidos WHERE pedido_id >= ? AND pedido_id < ?", (ID_PEDIDO_DEMO, ID_PEDIDO_DEMO + 5000)).rowcount
        c.commit()
    finally:
        c.close()
    return borrados


def _siguiente_laborable(dia):
    dia += timedelta(days=1)
    while dia.weekday() >= 5:
        dia += timedelta(days=1)
    return dia


def _pienso_engorde(api, granja, rnd):
    rows = api["get_farm_program"](granja)["program"]["rows"]
    por_etapa = {}
    for r in rows:
        por_etapa.setdefault(int(r["Etapa"]), []).append(r)
    con_real = [e for e, fs in por_etapa.items() if any((f.get("Real") or 0) > 0 for f in fs)]
    actual = max(con_real) if con_real else min(por_etapa)
    etapa = actual + 1 if (actual + 1 in por_etapa and rnd.random() < 0.3) else actual
    return por_etapa[etapa][0]["Pienso"]


def sembrar_pedidos(api, farms, ahora, rnd):
    silos_madres = {}
    filas = []
    pid = ID_PEDIDO_DEMO
    for dias_atras in range(DIAS_PEDIDOS, 0, -1):
        dia = ahora - timedelta(days=dias_atras)
        for farm in farms:
            g = farm["Granja"]
            lotes = [l for l in api["get_farm_lots"](g)["lots"] if l["Estado"]]
            if not lotes or rnd.random() > 0.22:
                continue
            silos = api["get_farm_silos"](g)["silos"]
            if farm["TipoGranja"] == "MADRES":
                if g not in silos_madres:
                    silos_madres[g] = {str(r["Silo"]): r["Pienso"] for r in api["get_farm_program"](g)["program"]["rows"]}
                elegidos = rnd.sample(silos, k=min(len(silos), rnd.choice([1, 1, 2])))
                lineas = [{"pienso": silos_madres[g].get(str(s["Silo"]), "CM-30"), "silo": str(s["Silo"]),
                           "kilos": float(min(s["Capacidad"], rnd.randrange(4000, 11001, 500)))} for s in elegidos]
            else:
                pienso = _pienso_engorde(api, g, rnd)
                elegidos = rnd.sample(silos, k=min(len(silos), rnd.choice([1, 2, 2])))
                lineas = [{"pienso": pienso, "silo": str(s["Silo"]),
                           "kilos": float(min(s["Capacidad"], rnd.randrange(3000, 12001, 500)))} for s in elegidos]
            total = sum(l["kilos"] for l in lineas)
            if total < 5000:
                lineas[0]["kilos"] += 5000 - total
                total = 5000.0
            creado = dia.replace(hour=rnd.randint(7, 13), minute=rnd.randint(0, 59), second=0, microsecond=0)
            obs = rnd.choices(["", "urgente", "llamar antes de descargar"], weights=[80, 14, 6])[0]
            filas.append((pid, creado.isoformat(timespec="seconds"), g, _siguiente_laborable(creado).strftime("%Y%m%d"),
                          lotes[0]["Lote"], obs, total, json.dumps(lineas, ensure_ascii=False)))
            pid += 1
    conn = store._connect()
    try:
        conn.executemany("INSERT OR REPLACE INTO pedidos VALUES (?, ?, ?, ?, ?, ?, ?, ?)", filas)
        conn.commit()
    finally:
        conn.close()
    return len(filas)


def sembrar_sanidad(api, ahora, rnd):
    casos = [  # (granja, hace días, afectados, descripción, ¿abierta?)
        ("0001", 2, 6, "tosen y tienen fiebre", True),
        ("0003", 1, 3, "cojean y tienen fiebre", True),
        ("0006", 3, 2, "abortos y fiebre en dos cerdas", True),
        ("0002", 9, 4, "diarrea con sangre", False),
        ("0005", 14, 5, "estornudos y no comen", False),
    ]
    ids_inc = []
    conn = sanidad._conn()
    try:
        for g, dias_atras, afectados, desc, abierta in casos:
            lote = next((l["Lote"] for l in api["get_farm_lots"](g)["lots"] if l["Estado"]), "")
            sintomas = sanidad.detectar_sintomas(desc)
            sospecha = ",".join(e["nombre"] for e in sanidad.posibles_enfermedades(sintomas))
            fecha = (ahora - timedelta(days=dias_atras)).replace(hour=rnd.randint(7, 12), minute=rnd.randint(0, 59))
            cur = conn.execute(
                "INSERT INTO incidencias (fecha, granja, lote, descripcion, sintomas, afectados, sospecha, estado)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (fecha.strftime("%Y-%m-%d %H:%M"), g, lote, desc, ",".join(sintomas), afectados, sospecha,
                 "abierta" if abierta else "cerrada"))
            ids_inc.append(cur.lastrowid)
        # Bajas de las últimas 3 semanas; El Robledal (0002) por encima de lo normal esta semana.
        ids_baj = []
        for farm in api["get_farms"]()["farms"]:
            g = farm["Granja"]
            lote = next((l for l in api["get_farm_lots"](g)["lots"] if l["Estado"]), None)
            if not lote:
                continue
            for dias_atras in range(21, 0, -1):
                n = 0
                if g == "0002" and dias_atras <= 6:
                    n = rnd.choice([2, 3, 3, 4])
                elif rnd.random() < 0.18:
                    n = rnd.choice([1, 1, 2])
                if n:
                    fecha = (ahora - timedelta(days=dias_atras)).replace(hour=rnd.randint(7, 18), minute=rnd.randint(0, 59))
                    cur = conn.execute("INSERT INTO bajas (fecha, granja, lote, cantidad, causa) VALUES (?, ?, ?, ?, ?)",
                                       (fecha.strftime("%Y-%m-%d %H:%M"), g, lote["Lote"], n, ""))
                    ids_baj.append(cur.lastrowid)
        conn.commit()
    finally:
        conn.close()
    _apuntar("incidencias", ids_inc)
    _apuntar("bajas", ids_baj)
    return len(ids_inc), len(ids_baj)


def sembrar_programados(ahora):
    def pedido(g, pienso, silo, kilos):
        return [{"Granja": g, "FechaPedido": "", "LoteGranja": "", "Observaciones": "",
                 "Lineas": [{"Pienso": pienso, "LineasPienso": [{"Kilos": str(kilos), "Silo": silo}]}]}]
    manana = (ahora + timedelta(days=1)).replace(hour=8, minute=0, second=0, microsecond=0)
    ids = [
        programados.programar(pedido("0001", "CC-21", "1", 6000), manana, True),
        programados.programar(pedido("0003", "CM-40", "3", 11000), manana.replace(hour=7, minute=30), True),
        programados.programar(pedido("0005", "CC-21", "2", 8000), manana + timedelta(days=1), True),
    ]
    hechos = [
        (pedido("0002", "CC-31", "2", 9000), ahora - timedelta(days=1, hours=2), "creado", "5099"),
        (pedido("0004", "CC-41", "1", 7000), ahora - timedelta(hours=5), "fallido", "Esta granja no tiene ningún lote activo."),
    ]
    for ped, cuando, estado, resultado in hechos:
        pid = programados.programar(ped, ahora + timedelta(days=1), True)
        c = programados._connect()
        try:
            c.execute("UPDATE programados SET ejecutar = ?, estado = ?, resultado = ?, ejecutado = ? WHERE id = ?",
                      (cuando.strftime(programados.FORMATO), estado, resultado, cuando.strftime(programados.FORMATO), pid))
            c.commit()
        finally:
            c.close()
        ids.append(pid)
    _apuntar("programados", ids)
    return len(ids)


def sembrar_mensajes(farms, ahora, rnd):
    textos = [
        ("revisa el bebedero de la nave 2", True), ("mañana viene el camión de pienso a las 8", True),
        ("baja la ventilación esta noche, hará frío", True), ("aparta los dos que cojean", False),
        ("llama al veterinario si sigue la fiebre", True), ("trae guantes nuevos del almacén", False),
    ]
    empleados = [e for e in mensajes._empleados(farms) if e["granja_base"]]
    ids = []
    conn = mensajes._conn()
    try:
        for i, (texto, entregado) in enumerate(textos):
            e = rnd.choice(empleados)
            creado = (ahora - timedelta(days=rnd.randint(0, 4), hours=rnd.randint(1, 6))).replace(second=0, microsecond=0)
            if creado > ahora:
                creado = ahora - timedelta(hours=1)
            entrega = (creado + timedelta(minutes=rnd.randint(0, 240))) if entregado else None
            cur = conn.execute(
                "INSERT INTO mensajes (creado, remitente, destinatario_id, destinatario, granja, texto, estado, entregado, via)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (creado.strftime(presencia.FORMATO), mensajes.REMITENTE, e["id"], e["nombre"], e["granja_base"], texto,
                 "entregado" if entregado else "pendiente",
                 entrega.strftime(presencia.FORMATO) if entrega else None,
                 ("al fichar" if i % 2 else "presente") if entregado else None))
            ids.append(cur.lastrowid)
        conn.commit()
    finally:
        conn.close()
    _apuntar("mensajes", ids)
    return len(ids)


def main():
    borrados = limpiar()
    if "--limpiar" in sys.argv:
        print(f"Demo borrada ({borrados} pedidos de demo y el resto de lo sembrado).")
        return
    rnd = random.Random(SEMILLA)
    ahora = datetime.now().replace(second=0, microsecond=0)
    api = db.api()
    farms = api["get_farms"]()["farms"]
    presencia.sincronizar(farms, ahora)
    n_ped = sembrar_pedidos(api, farms, ahora, rnd)
    n_inc, n_baj = sembrar_sanidad(api, ahora, rnd)
    n_prog = sembrar_programados(ahora)
    n_msj = sembrar_mensajes(farms, ahora, rnd)
    print(f"Sembrado: {n_ped} pedidos, {n_inc} incidencias, {n_baj} registros de bajas, "
          f"{n_prog} programados y {n_msj} mensajes.")


if __name__ == "__main__":
    main()
