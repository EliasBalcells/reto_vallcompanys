import { createContext, useContext, useEffect, useId, useMemo, useRef, useState, type KeyboardEvent, type ReactNode } from "react";

import { ArrowRight, Search, X } from "lucide-react";

import { Badge, Panel, dayFmt, kg, nivelLabel, nivelTone, type DashboardData, type Hallazgo } from "./glassy-dashboard";

/** Buscador del panel y recomendaciones de cada vista.
 * Las recomendaciones son las mismas que da el reloj («¿qué me recomiendas?»): salen de
 * /dashboard/api/recomendaciones y del plan de silos; aquí solo se ordenan y se filtran. */

export type Vista = "command" | "trends" | "farms" | "silos" | "operations";
type Tono = "teal" | "coral" | "ink";

const ORDEN_NIVEL: Record<string, number> = { critico: 0, revisar: 1, puede_avanzar: 2, bloqueada: 3, al_dia: 4 };
const norm = (texto: string) => texto.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
const fechaCorta = (iso: string) => {
  const d = new Date(iso.length === 10 ? `${iso}T12:00:00` : iso.replace(" ", "T"));
  return Number.isNaN(d.getTime()) ? iso : dayFmt.format(d);
};

/** Pasos de una granja; si el backend es anterior y no manda «pasos», las acciones solas. */
const pasosDe = (h: Hallazgo) => h.pasos ?? h.acciones.map(accion => ({ accion, razon: null }));

/** Los datos de una sola granja: todas las vistas se filtran igual. */
export function filtrarPorGranja(data: DashboardData, granja: string): DashboardData {
  return {
    ...data,
    pedidos: data.pedidos.filter(p => p.granja === granja),
    granjas: data.granjas.filter(g => g.granja === granja),
    sanidad: data.sanidad?.filter(g => g.granja === granja),
    tiempo: data.tiempo?.filter(g => g.granja === granja),
    consumo: data.consumo?.filter(g => g.granja === granja),
    recomendaciones: data.recomendaciones?.filter(g => g.granja === granja),
    programados: data.programados?.filter(p => p.granja === granja),
    silos: data.silos?.filter(g => g.granja === granja),
    presentes: data.presentes?.filter(p => p.granja === granja),
    mensajes: data.mensajes?.filter(m => m.granja === granja),
  };
}

/* ---------- Índice del buscador ---------- */

type Tipo = "Recomendación" | "Granja" | "Silo" | "Sanidad" | "Pedido" | "Recordatorio" | "Persona" | "Mensaje";
const ORDEN_TIPO: Tipo[] = ["Recomendación", "Granja", "Silo", "Sanidad", "Pedido", "Recordatorio", "Persona", "Mensaje"];

export type Resultado = {
  id: string; tipo: Tipo; titulo: string; detalle: string; recomendacion?: string;
  etiqueta?: string; tono?: Tono; vista: Vista; granja?: string; urgencia: number; texto: string;
};

function indice(data: DashboardData): Resultado[] {
  const nombre = (codigo: string | null | undefined) => (codigo && data.granjas.find(g => g.granja === codigo)?.nombre) || codigo || "";
  const hallazgo = (codigo: string) => data.recomendaciones?.find(h => h.granja === codigo);
  const out: Resultado[] = [];
  const add = (r: Omit<Resultado, "texto">, ...extra: (string | null | undefined)[]) =>
    out.push({ ...r, texto: norm([r.tipo, r.titulo, r.detalle, r.recomendacion, r.etiqueta, ...extra].filter(Boolean).join(" ")) });

  for (const h of data.recomendaciones ?? []) {
    pasosDe(h).forEach((p, i) => add({
      id: `rec-${h.granja}-${i}`, tipo: "Recomendación", titulo: `${h.nombre}: ${p.accion}`,
      detalle: p.razon ? `Porque ${p.razon}` : h.motivos[i] ?? "", etiqueta: nivelLabel[h.nivel] ?? h.nivel,
      tono: nivelTone(h.nivel), vista: "command", granja: h.granja, urgencia: ORDEN_NIVEL[h.nivel] ?? 5,
    }, "recomendacion que hacer", h.granja, ...h.motivos));
  }
  for (const g of data.granjas) {
    const h = hallazgo(g.granja);
    const paso = h ? pasosDe(h)[0] : undefined;
    const piensos = [...g.etapas.flatMap(e => e.piensos), ...g.silos.map(s => s.pienso ?? "")];
    add({
      id: `granja-${g.granja}`, tipo: "Granja", titulo: g.nombre,
      detalle: `${g.granja} · ${g.tipo === "MADRES" ? "Madres" : "Engorde"} · ${g.localidad}${h?.motivos[0] ? ` · ${h.motivos[0]}` : ""}`,
      recomendacion: paso ? `${paso.accion}${paso.razon ? `, porque ${paso.razon}` : ""}` : h ? "Nada que hacer: está al día" : undefined,
      etiqueta: h ? nivelLabel[h.nivel] ?? h.nivel : undefined, tono: h ? nivelTone(h.nivel) : undefined,
      vista: "farms", granja: g.granja, urgencia: h ? ORDEN_NIVEL[h.nivel] ?? 5 : 5,
    }, ...piensos, ...(h?.motivos ?? []), ...(h?.notas ?? []));
  }
  for (const plan of data.silos ?? []) for (const x of plan.silos) {
    const sug = x.sugerencia;
    add({
      id: `silo-${plan.granja}-${x.silo}`, tipo: "Silo", titulo: `Silo ${x.silo} de ${plan.nombre}`,
      detalle: `${Math.round(x.pct)} % · ${kg(x.kg)} de ${kg(x.capacidad)}${x.pienso ? ` · ${x.pienso}` : ""}${x.fecha_vacio ? ` · se vacía el ${fechaCorta(x.fecha_vacio)}` : ""}`,
      recomendacion: x.entregas.length ? `Entrega programada de ${kg(x.entregas[0].kilos)} el ${fechaCorta(x.entregas[0].fecha)}`
        : sug ? `Pide ${kg(sug.kilos)}${sug.pienso ? ` de ${sug.pienso}` : ""} antes del ${fechaCorta(sug.antes_de)}` : "Sin necesidad de pedir",
      etiqueta: x.estado === "critico" ? "Crítico" : x.estado === "revisar" ? "Revisar" : "Bien",
      tono: x.estado === "critico" ? "coral" : x.estado === "revisar" ? "ink" : "teal",
      vista: "silos", granja: plan.granja, urgencia: x.estado === "critico" ? 0 : x.estado === "revisar" ? 1 : 4,
    }, x.estado !== "ok" ? "se vacia pronto stock bajo" : "", plan.granja);
  }
  for (const g of data.sanidad ?? []) {
    for (const i of g.incidencias) add({
      id: `inc-${i.id}`, tipo: "Sanidad", titulo: `${g.nombre}: ${i.sintomas || i.descripcion}`,
      detalle: `${i.afectados ?? "?"} afectados · ${i.fecha}${i.sospecha ? ` · podría ser ${i.sospecha}` : ""}`,
      recomendacion: "Revisa los animales con el veterinario", etiqueta: "Incidencia", tono: "coral",
      vista: "farms", granja: g.granja, urgencia: 1,
    }, "sanidad incidencia enfermedad", i.descripcion);
    if (g.alerta) add({
      id: `bajas-${g.granja}`, tipo: "Sanidad", titulo: `${g.nombre}: bajas altas`,
      detalle: `${g.bajas ?? 0} bajas en el lote ${g.lote ?? ""}`, recomendacion: "Avisa al veterinario por las bajas",
      etiqueta: "Bajas", tono: "coral", vista: "farms", granja: g.granja, urgencia: 0,
    }, "sanidad bajas muertes");
  }
  for (const p of data.pedidos) add({
    id: `pedido-${p.pedido_id}`, tipo: "Pedido", titulo: `Pedido ${p.pedido_id} · ${nombre(p.granja)}`,
    detalle: `${kg(p.kilos_totales)} · ${p.lineas.map(l => `${l.pienso} silo ${l.silo}`).join(", ")} · creado ${fechaCorta(p.creado.slice(0, 10))}`,
    vista: "command", granja: p.granja, urgencia: 5,
  }, p.observaciones, p.granja);
  for (const r of data.recordatorios) add({
    id: `rec-reloj-${r.reminder_id}`, tipo: "Recordatorio", titulo: r.text || "Recordatorio sin texto",
    detalle: `${r.scheduled_at.replace("T", " ").slice(0, 16)} · ${r.tone}`, vista: "operations", urgencia: 4,
  }, "alarma reloj recordatorio");
  for (const p of data.presentes ?? []) add({
    id: `persona-${p.id}`, tipo: "Persona", titulo: p.nombre, detalle: `${p.puesto} · ${nombre(p.granja)} · desde ${p.desde.slice(11, 16)}`,
    vista: "farms", granja: p.granja, urgencia: 5,
  }, "personal fichado");
  for (const m of data.mensajes ?? []) add({
    id: `msg-${m.id}`, tipo: "Mensaje", titulo: `Para ${m.destinatario}: «${m.texto}»`,
    detalle: `${m.estado === "entregado" ? "Entregado" : "Pendiente"} · ${nombre(m.granja)}`, vista: "operations", urgencia: 5,
  }, "mensaje");
  return out;
}

function buscar(todos: Resultado[], consulta: string): Resultado[] {
  const terminos = norm(consulta).split(/\s+/).filter(Boolean);
  if (!terminos.length) return [];
  return todos
    .filter(r => terminos.every(t => r.texto.includes(t)))
    .map(r => {
      const titulo = norm(r.titulo);
      const puntos = terminos.reduce((n, t) => n + (titulo.startsWith(t) ? 3 : titulo.includes(t) ? 2 : 0), 0);
      return { r, puntos };
    })
    .sort((a, b) => ORDEN_TIPO.indexOf(a.r.tipo) - ORDEN_TIPO.indexOf(b.r.tipo) || b.puntos - a.puntos || a.r.urgencia - b.r.urgencia)
    .map(x => x.r);
}

const ATAJOS = [
  { label: "Críticas", consulta: "critico" },
  { label: "A revisar", consulta: "revisar" },
  { label: "Silos que se vacían", consulta: "silo se vacia" },
  { label: "Sanidad", consulta: "sanidad" },
  { label: "Pedidos", consulta: "pedido" },
];

/* ---------- Buscador ---------- */

export function Buscador({ data, abrir }: { data: DashboardData; abrir: (r: Resultado) => void }) {
  const [consulta, setConsulta] = useState("");
  const [abierto, setAbierto] = useState(false);
  const [activo, setActivo] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  const caja = useRef<HTMLDivElement>(null);
  const lista = useId();
  const todos = useMemo(() => indice(data), [data]);
  const resultados = consulta.trim() ? buscar(todos, consulta).slice(0, 24)
    : todos.filter(r => r.tipo === "Recomendación").sort((a, b) => a.urgencia - b.urgencia).slice(0, 5);

  // Ctrl+K o «/» desde cualquier parte del panel.
  useEffect(() => {
    const atajo = (e: globalThis.KeyboardEvent) => {
      const escribiendo = e.target instanceof HTMLElement && e.target.closest("input, textarea, select");
      if ((e.key === "k" && (e.ctrlKey || e.metaKey)) || (e.key === "/" && !escribiendo)) {
        e.preventDefault();
        input.current?.focus();
        setAbierto(true);
      }
    };
    addEventListener("keydown", atajo);
    return () => removeEventListener("keydown", atajo);
  }, []);
  useEffect(() => {
    const fuera = (e: MouseEvent) => { if (!caja.current?.contains(e.target as Node)) setAbierto(false); };
    addEventListener("mousedown", fuera);
    return () => removeEventListener("mousedown", fuera);
  }, []);
  useEffect(() => setActivo(0), [consulta]);

  const elegir = (r: Resultado) => { abrir(r); setAbierto(false); setConsulta(""); input.current?.blur(); };
  const teclas = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "ArrowDown") { e.preventDefault(); setAbierto(true); setActivo(i => Math.min(i + 1, resultados.length - 1)); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setActivo(i => Math.max(i - 1, 0)); }
    else if (e.key === "Enter" && resultados[activo]) { e.preventDefault(); elegir(resultados[activo]); }
    else if (e.key === "Escape") { setAbierto(false); input.current?.blur(); }
  };

  let grupo: Tipo | null = null;
  return <div className="gd-buscador" ref={caja}>
    <label className="gd-buscador-campo">
      <Search aria-hidden="true" />
      <input ref={input} type="text" role="combobox" aria-expanded={abierto} aria-controls={lista} aria-autocomplete="list"
        aria-activedescendant={abierto && resultados[activo] ? `${lista}-${activo}` : undefined}
        aria-label="Buscar granjas, silos, piensos, pedidos y recomendaciones"
        placeholder="Busca granja, silo, pienso, pedido o qué hacer…"
        value={consulta} onChange={e => { setConsulta(e.target.value); setAbierto(true); }}
        onFocus={() => setAbierto(true)} onKeyDown={teclas} />
      {consulta ? <button type="button" className="gd-buscador-limpiar" aria-label="Borrar la búsqueda" onClick={() => { setConsulta(""); input.current?.focus(); }}><X aria-hidden="true" /></button>
        : <kbd aria-hidden="true">Ctrl K</kbd>}
    </label>
    {abierto && <div className="gd-buscador-panel">
      {!consulta.trim() && <div className="gd-buscador-atajos" role="group" aria-label="Búsquedas rápidas">
        {ATAJOS.map(a => <button type="button" key={a.label} onClick={() => { setConsulta(a.consulta); input.current?.focus(); }}>{a.label}</button>)}
      </div>}
      <ul id={lista} role="listbox" aria-label={consulta.trim() ? "Resultados" : "Recomendado ahora"}>
        {!consulta.trim() && resultados.length > 0 && <li role="presentation" className="gd-buscador-grupo">Recomendado ahora</li>}
        {resultados.map((r, i) => {
          const cabecera = consulta.trim() && r.tipo !== grupo ? r.tipo : null;
          grupo = r.tipo;
          return [
            cabecera && <li role="presentation" className="gd-buscador-grupo" key={`g-${r.id}`}>{cabecera === "Recomendación" ? "Recomendaciones" : `${cabecera}s`}</li>,
            <li key={r.id} id={`${lista}-${i}`} role="option" aria-selected={i === activo} className="gd-buscador-item"
              onMouseEnter={() => setActivo(i)} onMouseDown={e => { e.preventDefault(); elegir(r); }}>
              <div className="gd-buscador-linea"><strong>{r.titulo}</strong>{r.etiqueta && <Badge label={r.etiqueta} tone={r.tono ?? "ink"} />}</div>
              {r.detalle && <small>{r.detalle}</small>}
              {r.recomendacion && <span className="gd-buscador-rec"><ArrowRight aria-hidden="true" />{r.recomendacion}</span>}
            </li>,
          ];
        })}
      </ul>
      {consulta.trim() && resultados.length === 0 && <p className="gd-empty" role="status">Nada coincide con «{consulta}». Prueba con el nombre de una granja, un pienso (CC-31) o «crítico».</p>}
      {!consulta.trim() && resultados.length === 0 && <p className="gd-empty" role="status">Sin recomendaciones: todas las granjas están al día.</p>}
    </div>}
  </div>;
}

/* ---------- Foco en una granja ---------- */

/** Cualquier nombre de granja del panel lleva a ella (filtra todas las vistas). */
export const FocoContext = createContext<((granja: string) => void) | null>(null);

export function GranjaLink({ granja, children }: { granja: string; children: ReactNode }) {
  const enfocar = useContext(FocoContext);
  if (!enfocar) return <>{children}</>;
  return <button type="button" className="gd-granja-link" title="Ver solo esta granja" onClick={() => enfocar(granja)}>{children}</button>;
}

export function FocoGranja({ data, granja, quitar }: { data: DashboardData; granja: string; quitar: () => void }) {
  const g = data.granjas.find(x => x.granja === granja);
  const h = data.recomendaciones?.find(x => x.granja === granja);
  const paso = h ? pasosDe(h)[0] : undefined;
  return <div className="gd-foco" role="status">
    <span>Viendo solo <strong>{g?.nombre ?? h?.nombre ?? granja}</strong></span>
    {h && <Badge label={nivelLabel[h.nivel] ?? h.nivel} tone={nivelTone(h.nivel)} />}
    {paso && <span className="gd-foco-rec">{paso.accion}{paso.razon ? `, porque ${paso.razon}` : ""}</span>}
    <button type="button" className="gd-secondary" onClick={quitar}>Ver todas las granjas <X aria-hidden="true" /></button>
  </div>;
}

/* ---------- Recomendaciones de cada vista ---------- */

type Fila = { id: string; granja: string; nombre: string; nivel: string; etiqueta: string; tono: Tono; accion: string; razon: string | null; vista: Vista };

const filaDe = (h: Hallazgo, p: { accion: string; razon: string | null }, i: number, vista: Vista): Fila => ({
  id: `${h.granja}-${i}`, granja: h.granja, nombre: h.nombre, nivel: h.nivel, etiqueta: nivelLabel[h.nivel] ?? h.nivel,
  tono: nivelTone(h.nivel), accion: p.accion, razon: p.razon, vista,
});
const porUrgencia = (a: Fila, b: Fila) => (ORDEN_NIVEL[a.nivel] ?? 5) - (ORDEN_NIVEL[b.nivel] ?? 5) || a.nombre.localeCompare(b.nombre);
const esStock = (texto: string | null) => !!texto && /stock/.test(texto);

function filasDe(data: DashboardData, vista: Vista): { titulo: string; subtitulo: string; filas: Fila[]; vacio: string } {
  const hallazgos = data.recomendaciones ?? [];
  const todas = (destino: Vista) => hallazgos.flatMap(h => pasosDe(h).map((p, i) => filaDe(h, p, i, destino)));
  switch (vista) {
    case "trends": {
      const pedidos = hallazgos.filter(h => h.pedido).map(h => filaDe(h, pasosDe(h)[0], 0, "silos")).sort(porUrgencia);
      const total = hallazgos.reduce((t, h) => t + (h.pedido?.kilos ?? 0), 0);
      return { titulo: "Pedidos que conviene hacer", subtitulo: pedidos.length ? `${pedidos.length} pedidos sugeridos, ${kg(total)} en total, ya validados con las reglas del reto` : "Según el stock de los silos",
        filas: pedidos, vacio: "No hace falta pedir: ninguna granja se queda corta de pienso." };
    }
    case "farms":
      return { titulo: "Qué revisar en las granjas", subtitulo: "Sanidad, cambios de etapa y granjas sin lote activo",
        filas: [...todas("farms").filter(f => !esStock(f.razon)),
          ...hallazgos.filter(h => h.nivel === "bloqueada").map(h => filaDe(h, { accion: "no se puede pedir", razon: "no tiene lote activo" }, 0, "farms"))].sort(porUrgencia),
        vacio: "Ninguna granja tiene incidencias, bajas ni cambios de etapa pendientes." };
    case "silos": {
      const filas: Fila[] = (data.silos ?? []).flatMap(g => g.silos.filter(x => x.sugerencia && x.entregas.length === 0).map(x => ({
        id: `${g.granja}-${x.silo}`, granja: g.granja, nombre: `${g.nombre} · silo ${x.silo}`, nivel: x.estado === "critico" ? "critico" : x.estado === "revisar" ? "revisar" : "al_dia",
        etiqueta: x.estado === "critico" ? "Crítico" : x.estado === "revisar" ? "Revisar" : "Bien", tono: (x.estado === "critico" ? "coral" : x.estado === "revisar" ? "ink" : "teal") as Tono,
        accion: `pide ${kg(x.sugerencia!.kilos)}${x.sugerencia!.pienso ? ` de ${x.sugerencia!.pienso}` : ""} antes del ${fechaCorta(x.sugerencia!.antes_de)}`,
        razon: x.fecha_vacio ? `se vacía el ${fechaCorta(x.fecha_vacio)} (${Math.round(x.pct)} % ahora)` : `está al ${Math.round(x.pct)} %`, vista: "silos" as Vista,
      })));
      return { titulo: "Qué pedir y antes de cuándo", subtitulo: "Por silo, con el stock simulado y las entregas ya programadas",
        filas: filas.sort(porUrgencia), vacio: "Ningún silo necesita pienso en los próximos días." };
    }
    case "operations":
      return { titulo: "Alertas y qué hacer", subtitulo: "Lo mismo que responde el reloj a «¿qué alertas hay?» y «¿qué me recomiendas?»",
        filas: todas("command").sort(porUrgencia), vacio: "Sin alertas: todas las granjas están al día." };
    default:
      return { titulo: "Qué hacer hoy", subtitulo: "Por orden de urgencia, con el porqué. Lo mismo que responde el reloj a «¿qué me recomiendas?»",
        filas: todas("farms").sort(porUrgencia), vacio: "Nada que hacer hoy: todas las granjas están al día." };
  }
}

const MAX_FILAS = 5;

export function Recomendaciones({ data, vista, abrir }: { data: DashboardData; vista: Vista; abrir: (granja: string, vista: Vista) => void }) {
  const [todas, setTodas] = useState(false);
  const { titulo, subtitulo, filas, vacio } = filasDe(data, vista);
  const cargando = data.recomendaciones === undefined && data.silos === undefined;
  const visibles = todas ? filas : filas.slice(0, MAX_FILAS);
  return <Panel title={titulo} subtitle={subtitulo} className="gd-recos"
    action={filas.length > MAX_FILAS ? <button type="button" className="gd-secondary" onClick={() => setTodas(!todas)}>
      {todas ? "Ver menos" : `Ver las ${filas.length}`}</button> : undefined}>
    {cargando ? <p className="gd-empty" role="status">Preparando las recomendaciones…</p>
      : filas.length === 0 ? <p className="gd-empty" role="status">{vacio}</p>
        : <ol className="gd-recos-lista">{visibles.map(f => <li key={f.id}>
          <Badge label={f.etiqueta} tone={f.tono} />
          <div><strong>{f.nombre}</strong><span>{f.accion.charAt(0).toUpperCase() + f.accion.slice(1)}{f.razon ? <small>, porque {f.razon}</small> : null}</span></div>
          <button type="button" className="gd-icon-button" aria-label={`Ver ${f.nombre}`} title={`Ver ${f.nombre}`} onClick={() => abrir(f.granja, f.vista)}><ArrowRight aria-hidden="true" /></button>
        </li>)}</ol>}
  </Panel>;
}

export const asistenteStyles = `
.gd-buscador { position: relative; margin-block-end: 14px; }
.gd-buscador-campo { display: flex; align-items: center; gap: 10px; min-block-size: 44px; padding: 0 12px;
  background: var(--gd-card); border: 1px solid var(--gd-line); border-radius: 8px; color: var(--gd-muted); }
.gd-buscador-campo:focus-within { border-color: var(--gd-focus); box-shadow: 0 0 0 3px color-mix(in srgb, var(--gd-focus) 18%, transparent); }
.gd-buscador-campo svg { inline-size: 17px; block-size: 17px; flex: none; }
.gd-buscador-campo input { flex: 1; min-inline-size: 0; border: 0; outline: 0; background: transparent; color: var(--gd-ink); font: inherit; font-size: 14.5px; }
.gd-buscador-campo input:focus, .gd-buscador-campo input:focus-visible { outline: none; box-shadow: none; }
.gd-buscador-campo input::placeholder { color: var(--gd-muted); }
.gd-buscador-campo kbd { font: inherit; font-size: 11.5px; color: var(--gd-muted); padding: 2px 6px; border-radius: 4px; background: var(--gd-inner); }
.gd-buscador-limpiar { display: grid; place-items: center; inline-size: 28px; block-size: 28px; border: 0; border-radius: 6px; background: transparent; color: var(--gd-muted); cursor: pointer; }
.gd-buscador-limpiar:hover { background: var(--gd-inner); color: var(--gd-ink); }
.gd-buscador-panel { position: absolute; z-index: 40; inset-inline: 0; inset-block-start: calc(100% + 6px); max-block-size: min(70vh, 560px); overflow-y: auto;
  background: var(--gd-card); border: 1px solid var(--gd-line); border-radius: 8px; box-shadow: 0 12px 32px rgb(0 0 0 / 14%); padding: 6px; }
.gd-buscador-panel ul { list-style: none; margin: 0; padding: 0; }
.gd-buscador-atajos { display: flex; flex-wrap: wrap; gap: 6px; padding: 6px 6px 10px; }
.gd-buscador-atajos button { border: 1px solid var(--gd-line); background: transparent; color: var(--gd-ink); border-radius: 6px; padding: 5px 10px; font: inherit; font-size: 12.5px; cursor: pointer; }
.gd-buscador-atajos button:hover, .gd-buscador-atajos button:focus-visible { background: var(--gd-inner); }
.gd-buscador-grupo { padding: 10px 8px 4px; font-size: 12px; font-weight: 600; color: var(--gd-muted); }
.gd-buscador-item { display: grid; gap: 2px; padding: 8px 10px; border-radius: 6px; cursor: pointer; }
.gd-buscador-item[aria-selected="true"] { background: var(--gd-inner); }
.gd-buscador-linea { display: flex; align-items: center; justify-content: space-between; gap: 10px; }
.gd-buscador-linea strong { font-weight: 600; color: var(--gd-ink); font-size: 13.5px; }
.gd-buscador-item small { color: var(--gd-muted); font-size: 12.5px; }
.gd-buscador-rec { display: flex; align-items: baseline; gap: 6px; color: var(--gd-ink); font-size: 13px; }
.gd-buscador-rec svg { inline-size: 13px; block-size: 13px; flex: none; color: var(--gd-teal); translate: 0 2px; }
.gd-granja-link { border: 0; padding: 0; background: none; font: inherit; color: inherit; font-weight: 600; cursor: pointer; text-align: start;
  text-decoration: underline; text-decoration-color: var(--gd-line); text-underline-offset: 3px; }
.gd-granja-link:hover, .gd-granja-link:focus-visible { text-decoration-color: currentColor; }
.gd-foco { display: flex; flex-wrap: wrap; align-items: center; gap: 10px; margin-block-end: 14px; padding: 10px 12px;
  background: var(--gd-inner); border-radius: 8px; color: var(--gd-ink); font-size: 13.5px; }
.gd-foco-rec { color: var(--gd-muted); flex: 1; min-inline-size: 200px; }
.gd-foco .gd-secondary { display: inline-flex; align-items: center; gap: 6px; min-block-size: 32px; padding: 0 10px; margin-inline-start: auto; }
.gd-foco .gd-secondary svg { inline-size: 14px; block-size: 14px; }
.gd-recos .gd-secondary { min-block-size: 32px; padding: 0 12px; }
.gd-recos-lista { list-style: none; margin: 0; padding: 0; display: grid; }
.gd-recos-lista li { display: grid; grid-template-columns: 112px minmax(0, 1fr) auto; align-items: center; gap: 12px; padding: 10px 0; border-block-start: 1px solid var(--gd-line); }
.gd-recos-lista li:first-child { border-block-start: 0; }
.gd-recos-lista li > div { display: grid; gap: 2px; min-inline-size: 0; }
.gd-recos-lista strong { font-weight: 600; font-size: 13.5px; color: var(--gd-ink); }
.gd-recos-lista span { color: var(--gd-ink); font-size: 13.5px; }
.gd-recos-lista small { color: var(--gd-muted); font-size: 13px; }
.gd-recos-lista .gd-status { justify-self: start; }
@media (max-width: 640px) {
  .gd-recos-lista li { grid-template-columns: minmax(0, 1fr) auto; }
  .gd-recos-lista li > .gd-status { grid-column: 1 / -1; }
  .gd-buscador-campo kbd { display: none; }
  /* Navegación en el móvil: nombres cortos en una fila que se desliza, sin solaparse. */
  .gd-sobrio .gd-dock-top { grid-column: 1 / -1; justify-self: stretch; }
  .gd-sobrio .gd-dock-top a { inline-size: auto; min-inline-size: 0; flex: none; white-space: nowrap; padding: 0 10px; }
  .gd-sobrio .gd-dock-top .gd-dock-text { display: none; }
  .gd-sobrio .gd-dock-top .gd-dock-short { display: inline; }
}
`;
