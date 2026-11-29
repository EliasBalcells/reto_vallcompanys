"use client";

import { useEffect, useId, useRef, useState, type CSSProperties, type MouseEvent, type ReactNode } from "react";

import {
  ArrowDownToLine, ArrowRight, ArrowUpRight, ArrowDownRight, Bell, BriefcaseBusiness, ChevronRight,
  CircleDollarSign, Clock3, Download, Ellipsis, Filter, LayoutDashboard, ListChecks, Moon, PiggyBank,
  RefreshCw, Search, ShieldCheck, Sprout, Sun, TrendingUp, TriangleAlert, Warehouse, Wheat, X, Zap, Sheet,
  CalendarClock, HeartPulse, Snowflake, ThermometerSun,
} from "lucide-react";

import { useGSAP } from "@gsap/react";

import { gsap } from "gsap";

import "@fontsource-variable/manrope";

import { Buscador, FocoContext, FocoGranja, GranjaLink, Recomendaciones, asistenteStyles, filtrarPorGranja, type Resultado } from "./asistente";

/** Panel de Vall Companys con cuatro vistas y datos reales del backend (pedidos, granjas y recordatorios).
 * Estilo «glassy dashboard» del prompt de docs/dashboardstyle.md. Todo el cálculo ocurre en el navegador. */

export type Pedido = {
  pedido_id: number;
  creado: string;
  granja: string;
  fecha_pedido: string;
  lote_granja: string;
  observaciones: string;
  kilos_totales: number;
  lineas: { pienso: string; kilos: number; silo: string }[];
};

export type Granja = {
  granja: string;
  nombre: string;
  localidad: string;
  tipo: string;
  lotes: { lote: string; animales: number | null; entrada: string; dias: number | null }[];
  silos: { silo: string; capacidad: number; pienso: string | null }[];
  etapas: { etapa: number; piensos: string[]; prevista: number | null; real: number | null; minimo: number | null; maximo: number | null }[];
  etapa_actual: number | null;
  error: string | null;
};

export type Recordatorio = { reminder_id: string; scheduled_at: string; status: string; text: string; tone: string };

export type Incidencia = { id: number; fecha: string; granja: string; lote: string; descripcion: string; sintomas: string; afectados: number | null; sospecha: string; estado: string };
export type SanidadGranja = {
  granja: string; nombre: string; incidencias: Incidencia[];
  lote?: string; animales?: number | null; bajas?: number; bajas_pct?: number; bajas_semana?: number; alerta?: boolean;
};
export type DiaTiempo = { fecha: string; tmax: number; tmin: number; humedad: number | null };
export type AlertaTiempo = { fecha: string; cuando: string; tipo: "calor" | "frio" | "helada"; nivel: string; tmax: number; tmin: number; thi: number };
export type TiempoGranja = { granja: string; nombre: string; localidad: string; prevision: DiaTiempo[]; alertas: AlertaTiempo[] };
export type ConsumoGranja = {
  granja: string; nombre: string; tipo?: string; vivos?: number; dias?: number | null; bajas?: number;
  kg_animal?: number; kg_animal_dia?: number; etapa?: number; pendiente_etapa?: number; dias_etapa?: number | null;
  pienso_siguiente?: string | null; error?: string;
};
export type Hallazgo = {
  granja: string; nombre: string; tipo: string; nivel: "critico" | "revisar" | "puede_avanzar" | "bloqueada" | "al_dia" | string;
  motivos: string[]; acciones: string[]; notas: string[];
  pasos?: { accion: string; razon: string | null }[];
  pedido?: { granja: string; pienso: string; kilos: number; silo: string } | null;
};
export type PlanSilo = {
  silo: string; capacidad: number; kg: number; pct: number; pienso: string | null; consumo_dia: number;
  dias_hasta_vacio: number | null; fecha_vacio: string | null; libre: number; libre_en: Record<string, number>;
  entregas: { fecha: string; kilos: number; programado: number; pienso: string | null }[];
  proyeccion: { fecha: string; kg: number }[];
  sugerencia: { kilos: number; pienso: string | null; antes_de: string } | null;
  estado: "ok" | "revisar" | "critico";
};
export type PlanGranja = {
  granja: string; nombre: string; localidad?: string; tipo?: string; consumo_dia?: number; total?: number;
  capacidad?: number; dias?: number | null; silos: PlanSilo[]; error?: string;
};
export type Mensaje = {
  id: number; creado: string; remitente: string; destinatario: string; granja: string | null;
  texto: string; estado: "pendiente" | "entregado" | string; entregado: string | null; via: string | null;
};
export type Presente = { id: number; nombre: string; puesto: string; granja: string; desde: string };
export type Programado = { id: number; ejecutar: string; granja: string; kilos: number; estado: string; resultado: string };

export interface DashboardData {
  pedidos: Pedido[];
  granjas: Granja[];
  recordatorios: Recordatorio[];
  actualizado: Date | null;
  informe?: string | null;
  sanidad?: SanidadGranja[];
  tiempo?: TiempoGranja[];
  consumo?: ConsumoGranja[];
  recomendaciones?: Hallazgo[];
  programados?: Programado[];
  silos?: PlanGranja[];
  presentes?: Presente[];
  mensajes?: Mensaje[];
}

export interface GlassyDashboardProps {
  data: DashboardData;
  loading?: boolean;
  error?: string | null;
  onRefresh?: () => void;
  backgroundImage?: string;
  backgroundCredit?: { label: string; href: string };
  workspaceName?: string;
  panelFrost?: number;
  initialTheme?: "light" | "dark";
}


type ChartTone = "coral" | "ink" | "teal" | "ochre";
type CountFormat = "number" | "kg" | "tons" | "percent";

const nf = new Intl.NumberFormat("es-ES");
const nf1 = new Intl.NumberFormat("es-ES", { maximumFractionDigits: 1 });
const kg = (value: number) => `${nf.format(Math.round(value))} kg`;
const tons = (value: number) => `${nf1.format(value / 1000)} t`;

const formatCount: Record<CountFormat, (value: number) => string> = {
  number: value => nf.format(Math.round(value)),
  kg,
  tons,
  percent: value => `${nf1.format(value)} %`,
};

const dayFmt = new Intl.DateTimeFormat("es-ES", { day: "numeric", month: "short" });
const weekdayFmt = new Intl.DateTimeFormat("es-ES", { weekday: "short" });
const timeFmt = new Intl.DateTimeFormat("es-ES", { hour: "2-digit", minute: "2-digit" });

const dashboardStyles = `
.gd-app {
  --gd-ink: #25201e;
  --gd-muted: #423731;
  --gd-line: rgb(74 49 33 / 15%);
  --gd-grid: rgb(74 49 33 / 19%);
  --gd-rim: rgb(255 253 246 / 51%);
  --gd-edge-light: rgb(255 254 247 / 84%);
  --gd-edge-shade: rgb(57 40 28 / 19%);
  --gd-gloss: rgb(255 251 242 / 45%);
  --gd-frame: rgb(247 234 219 / 23%);
  --gd-rail: rgb(241 222 206 / 48%);
  --gd-card: rgb(250 242 232 / 46%);
  --gd-card-light: rgb(255 251 245 / 34%);
  --gd-raised: rgb(255 249 243 / 81%);
  --gd-inner: rgb(255 250 245 / 37%);
  --gd-surface: #f6ece2;
  --gd-track: rgb(81 49 32 / 14%);
  --gd-primary: #261e1b;
  --gd-primary-ink: #fffaf5;
  --gd-pick: #fff9f3;
  --gd-pick-ink: #241b17;
  --gd-coral: #a43c27;
  --gd-teal: #09644f;
  --gd-ochre: #996300;
  --gd-graph-ink: #40332d;
  --gd-focus: #194b48;
  --gd-dark-shadow: 35 21 14;
  inline-size: 100%;
  min-inline-size: 0;
  flex: 1 1 100%;
  position: relative;
  isolation: isolate;
  min-block-size: 100svh;
  background: #ab8e76;
  color: var(--gd-ink);
  color-scheme: light;
  font-family: "Manrope Variable", Manrope, system-ui, sans-serif;
  font-size: 13px;
  font-weight: 550;
  font-variant-numeric: tabular-nums;
}
.gd-app[data-theme="dark"] {
  --gd-ink: #fff6e9;
  --gd-muted: #e5d5c7;
  --gd-line: rgb(243 221 198 / 19%);
  --gd-grid: rgb(243 221 198 / 19%);
  --gd-rim: rgb(255 236 212 / 31%);
  --gd-edge-light: rgb(255 242 225 / 49%);
  --gd-edge-shade: rgb(11 6 5 / 30%);
  --gd-gloss: rgb(255 237 213 / 13%);
  --gd-frame: rgb(42 31 29 / 52%);
  --gd-rail: rgb(45 32 30 / 59%);
  --gd-card: rgb(47 36 34 / 53%);
  --gd-card-light: rgb(106 88 81 / 30%);
  --gd-raised: rgb(80 67 61 / 82%);
  --gd-inner: rgb(78 61 56 / 49%);
  --gd-surface: #3b302c;
  --gd-track: rgb(245 226 212 / 16%);
  --gd-primary: #f3ddca;
  --gd-primary-ink: #231a16;
  --gd-pick: #f9eee0;
  --gd-pick-ink: #241b17;
  --gd-coral: #ff9177;
  --gd-teal: #75dac0;
  --gd-ochre: #f1be58;
  --gd-graph-ink: #e7d9cd;
  --gd-focus: #f9bf9b;
  --gd-dark-shadow: 10 4 3;
  background: #40322b;
  color-scheme: dark;
}

.gd-app *, .gd-app *::before, .gd-app *::after { box-sizing: border-box; }
.gd-app :where(button, input, select) { color: inherit; font: inherit; }
.gd-app :where(button, a, input, select):focus-visible { outline: 2px solid var(--gd-focus); outline-offset: 3px; }
.gd-app a { color: inherit; text-decoration: none; }
.gd-app button { cursor: pointer; }
.gd-app :where(h1, h2, h3, p, figure) { margin: 0; }
.gd-app svg { flex: none; }
.gd-sr { position: absolute; inline-size: 1px; block-size: 1px; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }

.gd-background, .gd-app::before {
  position: fixed;
  z-index: -2;
  inset: 0;
  inline-size: 100%;
  block-size: 100%;
  pointer-events: none;
}
.gd-background {
  object-fit: cover;
  object-position: center 60%;
  filter: sepia(.22) saturate(.78) brightness(.86);
}
.gd-app::before {
  content: "";
  z-index: -1;
  background: linear-gradient(116deg, rgb(73 48 37 / 35%), transparent 43%, rgb(162 101 63 / 24%) 76%, transparent 100%),
    linear-gradient(0deg, rgb(53 33 25 / 34%), transparent 58%);
}
.gd-app[data-theme="dark"] .gd-background { filter: sepia(.15) saturate(.75) brightness(.61); }
.gd-surround {
  inline-size: min(calc(100% - 100px), 1380px);
  margin-inline: auto;
  padding-block: 24px 8px;
}
.gd-top, .gd-dock {
  border: 1px solid var(--gd-rim);
  background: linear-gradient(165deg, var(--gd-gloss), transparent 32% 73%, var(--gd-gloss)), var(--gd-rail);
  box-shadow: inset 1px 1px 1px var(--gd-edge-light), inset -1px -1px 1px var(--gd-edge-shade),
    inset 0 -2px 5px var(--gd-gloss), 0 7px 20px rgb(var(--gd-dark-shadow) / 17%);
  backdrop-filter: blur(15px) saturate(1.35);
  -webkit-backdrop-filter: blur(15px) saturate(1.35);
}
.gd-top {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(240px, 400px) minmax(0, 1fr);
  align-items: center;
  gap: 12px;
  min-block-size: 60px;
  border-radius: 999px;
  padding: 6px 9px 6px 13px;
}
.gd-brand { display: flex; align-items: center; gap: 10px; min-inline-size: 0; padding-inline-start: 3px; }
.gd-logo {
  inline-size: 35px; block-size: 35px; display: grid; place-items: center;
  border-radius: 50%; background: var(--gd-pick); color: var(--gd-pick-ink);
  box-shadow: inset 0 0 0 1px var(--gd-gloss), 0 2px 7px rgb(var(--gd-dark-shadow) / 12%);
}
.gd-logo svg { width: 22px; height: 22px; }
.gd-brand strong { display: block; font-size: 12px; letter-spacing: .17em; line-height: 1.1; font-weight: 850; }
.gd-brand small { display: block; margin-block-start: 3px; font-size: 10px; color: var(--gd-muted); }
.gd-ask {
  position: relative;
  display: flex;
  align-items: center;
  gap: 10px;
  min-block-size: 43px;
  max-inline-size: 100%;
  border: 1px solid var(--gd-line);
  border-radius: 999px;
  background: var(--gd-inner);
  box-shadow: inset 0 1px 0 var(--gd-gloss);
  padding: 4px 13px 4px 9px;
  text-align: start;
}
.gd-ask:hover, .gd-icon-button:hover { background: var(--gd-raised); }
.gd-orb {
  flex: none;
  inline-size: 25px;
  block-size: 25px;
  border-radius: 50%;
  background:
    radial-gradient(ellipse at 32% 24%, #faf7fe 5%, #72ecf1 25%, transparent 58%),
    radial-gradient(ellipse at 67% 54%, #e1b7f9, #815add 55%, #353467 79%);
  box-shadow: inset 0 0 0 .75px rgb(246 245 255 / 75%), inset 0 -2px 5px #604db4, 0 0 0 3px rgb(91 70 115 / 13%), 0 2px 8px rgb(71 46 113 / 35%);
}
.gd-prompt {
  overflow: hidden; white-space: nowrap; text-overflow: ellipsis;
  font-size: 12px; font-weight: 750;
  animation: gd-prompt-in .74s steps(28, end) both;
}
@keyframes gd-prompt-in { from { clip-path: inset(0 100% 0 0); } }
.gd-ask-search { margin-inline-start: auto; width: 15px; height: 15px; color: var(--gd-muted); }
.gd-top-actions { display: flex; justify-content: flex-end; gap: 6px; }
.gd-icon-button {
  position: relative; min-inline-size: 44px; min-block-size: 44px; display: inline-grid; place-items: center;
  border-radius: 999px; border: 1px solid var(--gd-line); padding: 0; background: var(--gd-inner);
}
.gd-icon-button svg { width: 17px; height: 17px; stroke-width: 1.75; }
.gd-notices { background: var(--gd-raised); }
.gd-notices i {
  position: absolute; block-size: 6px; inline-size: 6px; inset: 9px 9px auto auto; border-radius: 50%;
  background: var(--gd-coral); box-shadow: 0 0 0 2px var(--gd-surface);
}

.gd-stage-wrap { position: relative; margin-block: 11px 0; }
.gd-stage {
  color: var(--gd-ink);
  border: 1px solid var(--gd-rim);
  border-radius: 34px;
  background:
    linear-gradient(148deg, var(--gd-gloss), transparent 19% 77%, color-mix(in srgb, var(--gd-gloss) 48%, transparent)),
    var(--gd-frame);
  box-shadow: inset 1px 1px 1px var(--gd-edge-light), inset -1px -1px 1px var(--gd-edge-shade),
    inset 0 0 7px var(--gd-gloss),
    0 1px 3px rgb(var(--gd-dark-shadow) / 17%), 0 22px 72px rgb(var(--gd-dark-shadow) / 22%);
  backdrop-filter: blur(var(--gd-panel-frost, 12px)) saturate(1.24);
  -webkit-backdrop-filter: blur(var(--gd-panel-frost, 12px)) saturate(1.24);
}
.gd-stage-scroll {
  block-size: max(605px, min(865px, calc(100svh - 165px)));
  overflow: auto;
  overscroll-behavior: contain;
  scrollbar-width: thin;
  scrollbar-color: var(--gd-line) transparent;
  border-radius: inherit;
  padding: clamp(19px, 2.15vw, 35px) clamp(25px, 3.2vw, 49px) 41px;
}
.gd-view-head {
  display: flex; align-items: flex-end; justify-content: space-between; gap: 12px 22px;
  margin-block-end: 19px;
}
.gd-view-head h1 {
  font-size: clamp(29px, 3.35vw, 49px);
  font-weight: 760;
  line-height: 1.03;
  letter-spacing: -.062em;
}
.gd-view-head p { color: var(--gd-muted); font-size: 13px; margin-block-start: 8px; }
.gd-view-actions { display: flex; align-items: center; flex-wrap: wrap; justify-content: flex-end; gap: 7px; }
.gd-period {
  display: inline-flex; align-items: center; padding: 3px; border-radius: 999px;
  border: 1px solid var(--gd-rim); background: var(--gd-inner);
  box-shadow: inset 0 1px 0 var(--gd-gloss);
}
.gd-period button {
  min-block-size: 35px; min-inline-size: 56px; border: 0; border-radius: 999px; background: transparent;
  padding: 0 11px; font-size: 11px; font-weight: 750; white-space: nowrap;
}
.gd-period button[aria-pressed="true"] { background: var(--gd-primary); color: var(--gd-primary-ink); }
.gd-period button[aria-pressed="false"]:hover { background: var(--gd-inner); }

.gd-primary, .gd-secondary {
  display: inline-flex; justify-content: center; align-items: center; gap: 7px;
  min-block-size: 40px; padding: 7px 12px;
  font-size: 11.5px; font-weight: 790; line-height: 1.2; border-radius: 999px;
  border: 1px solid transparent;
}
.gd-primary { background: var(--gd-primary); color: var(--gd-primary-ink); }
.gd-secondary { background: var(--gd-raised); border-color: var(--gd-rim); color: var(--gd-ink); }
.gd-primary:hover { filter: brightness(1.17); }
.gd-secondary:hover { background: var(--gd-surface); }
.gd-primary svg, .gd-secondary svg { width: 14px; height: 14px; }
.gd-export { white-space: nowrap; }
.gd-content { min-inline-size: 0; }
.gd-analytics, .gd-command-grid, .gd-command-side, .gd-summary, .gd-metric-grid, .gd-analytics-grid { display: grid; gap: 12px; }
.gd-command-grid { grid-template-columns: minmax(0, 1.05fr) minmax(0, 1fr) minmax(0, 1.05fr); align-items: stretch; }
.gd-command-side { grid-column: 1; align-content: start; }
.gd-command-grid > .gd-activity { grid-column: 2 / -1; }
.gd-summary { grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 7px; padding: 6px; }
.gd-analytics-grid { grid-template-columns: minmax(0, 1.75fr) minmax(0, 1fr); }
.gd-metric-grid { grid-template-columns: repeat(4, minmax(0, 1fr)); }

.gd-panel, .gd-metric, .gd-summary {
  min-inline-size: 0;
  border: 1px solid var(--gd-rim);
  border-radius: 20px;
  background: linear-gradient(144deg, var(--gd-card-light), transparent 66%), var(--gd-card);
  box-shadow: inset 0 1px 1px var(--gd-edge-light), inset 0 -1px 1px var(--gd-edge-shade), 0 6px 18px rgb(var(--gd-dark-shadow) / 9%);
}
.gd-summary { border-radius: 20px; background: var(--gd-inner); }
.gd-summary .gd-metric { border-radius: 15px; }
.gd-panel { padding: 15px 16px; }
.gd-panel-head {
  display: flex; flex-wrap: wrap; justify-content: space-between; align-items: flex-start;
  gap: 7px 12px; margin-block-end: 12px;
}
.gd-panel-head h2 { font-size: 14px; font-weight: 810; letter-spacing: -.024em; }
.gd-panel-head p { font-size: 11px; color: var(--gd-muted); margin-block-start: 3px; }
.gd-metric { display: flex; flex-direction: column; justify-content: space-between; min-block-size: 112px; padding: 11px 12px; }
.gd-metric[data-tone="teal"] {
  --gd-coral: #ffc8b8;
  --gd-teal: #b8f1dd;
  --gd-muted: #e4f5ef;
  color: #fff;
  border-color: rgb(196 248 231 / 55%);
  background: radial-gradient(ellipse at 5% -20%, #3a9381, transparent 68%), linear-gradient(145deg, #1e7461, #08443a);
  box-shadow: inset 0 1px 2px rgb(214 252 240 / 45%), 0 6px 14px rgb(19 78 64 / 17%);
}
.gd-metric-head { display: flex; justify-content: space-between; align-items: center; gap: 4px; min-inline-size: 0; font-size: 11px; font-weight: 740; }
.gd-metric-icon, .gd-list-icon {
  display: grid; place-items: center; flex: none; color: inherit;
  inline-size: 28px; block-size: 28px; border-radius: 10px;
  background: var(--gd-inner); box-shadow: inset 0 1px 0 var(--gd-gloss);
}
.gd-metric-icon svg, .gd-list-icon svg { width: 14px; height: 14px; }
.gd-metric[data-tone="teal"] .gd-metric-icon { background: rgb(235 255 247 / 16%); }
.gd-metric-value { display: block; font-size: clamp(22px, 2.35vw, 35px); line-height: 1.05; margin-block: 3px 7px; letter-spacing: -.052em; font-weight: 815; }
.gd-summary .gd-metric-value { font-size: clamp(20px, 2vw, 31px); }
.gd-metric-caption, .gd-balance-change { display: flex; flex-wrap: wrap; align-items: center; gap: 4px; color: var(--gd-muted); font-size: 10px; font-weight: 680; }
.gd-delta {
  display: inline-flex; align-items: center; gap: 2px; color: var(--gd-teal); font-weight: 850;
  border-radius: 6px; padding: 2px 4px;
  background: color-mix(in srgb, var(--gd-teal) 12%, transparent);
}
.gd-delta[data-attention="true"] { color: var(--gd-coral); background: color-mix(in srgb, var(--gd-coral) 11%, transparent); }
.gd-delta svg { width: 11px; height: 11px; stroke-width: 2.4; }

.gd-balance .gd-panel-head { align-items: center; margin-block-end: 9px; }
.gd-unit { border-radius: 6px; padding: 4px 6px; background: var(--gd-raised); font-size: 10px; font-weight: 810; }
.gd-balance-number { font-size: clamp(28px, 3.85vw, 57px); font-weight: 820; letter-spacing: -.077em; line-height: 1.02; }
.gd-balance-change { margin-block-start: 7px; }
.gd-balance-actions { display: grid; grid-template-columns: 1fr 1fr; gap: 6px; margin-block: 13px 12px; }
.gd-streams { display: flex; border-radius: 12px; background: var(--gd-inner); padding: 8px 2px; }
.gd-streams div { flex: 1; min-inline-size: 0; padding: 0 7px; }
.gd-streams div + div { border-inline-start: 1px solid var(--gd-line); }
.gd-streams span, .gd-streams strong { display: block; }
.gd-streams span { font-size: 9px; color: var(--gd-muted); }
.gd-streams strong { font-size: 11px; font-weight: 810; margin-block-start: 4px; }
.gd-capacity .gd-panel-head, .gd-approvals .gd-panel-head { margin-block-end: 10px; }
.gd-capacity-track, .gd-mix-track { display: block; height: 7px; border-radius: 999px; overflow: hidden; background: var(--gd-track); }
.gd-capacity-track .gd-fill { display: block; block-size: 100%; border-radius: inherit; background: var(--gd-teal); transform-origin: left center; }
.gd-capacity-label { display: flex; justify-content: space-between; flex-wrap: wrap; gap: 4px; color: var(--gd-muted); font-size: 10px; margin-top: 8px; }
.gd-capacity-label strong { color: var(--gd-ink); }
.gd-approval-content { display: flex; align-items: center; gap: 9px; min-inline-size: 0; }
.gd-approval-content .gd-list-icon { inline-size: 37px; block-size: 37px; color: var(--gd-teal); background: color-mix(in srgb, var(--gd-teal) 12%, var(--gd-inner)); }
.gd-approval-content div { flex: 1; min-inline-size: 0; }
.gd-approval-content strong, .gd-approval-content small { display: block; }
.gd-approval-content strong { font-size: 12px; font-weight: 810; }
.gd-approval-content small { margin-top: 4px; font-size: 10px; color: var(--gd-muted); }
.gd-statement .gd-panel-head { margin-block-end: 8px; }

.gd-table-tools { display: flex; flex-wrap: wrap; align-items: center; gap: 7px; max-inline-size: 100%; }
.gd-search, .gd-filter {
  display: inline-flex; align-items: center; gap: 6px; border: 1px solid var(--gd-line); border-radius: 10px;
  background: var(--gd-inner); min-block-size: 35px; padding: 0 8px;
}
.gd-search svg, .gd-filter svg { width: 13px; height: 13px; color: var(--gd-muted); }
.gd-search input { width: 105px; flex: 1; min-inline-size: 0; border: 0; background: transparent; min-block-size: 33px; }
.gd-search input::placeholder { color: var(--gd-muted); opacity: 1; }
.gd-search input, .gd-filter select { font-size: 11px; }
.gd-filter select { border: 0; background: transparent; padding: 5px 0; min-inline-size: 0; }
.gd-filter select option { color: var(--gd-ink); background: var(--gd-surface); }
.gd-search:focus-within, .gd-filter:focus-within { outline: 2px solid var(--gd-focus); }
.gd-app .gd-search input:focus-visible, .gd-app .gd-filter select:focus-visible { outline: none; }
.gd-table-scroll { max-inline-size: 100%; overflow: auto; scrollbar-width: thin; }
.gd-table-scroll table { inline-size: 100%; border-spacing: 0; text-align: start; }
.gd-table-scroll th, .gd-table-scroll td { padding: 9px 10px; text-align: start; }
.gd-table-scroll th { background: var(--gd-inner); font-size: 10px; color: var(--gd-muted); font-weight: 800; }
.gd-table-scroll th:first-child { border-radius: 8px 0 0 8px; }
.gd-table-scroll th:last-child { border-radius: 0 8px 8px 0; }
.gd-table-scroll td { white-space: nowrap; font-size: 11px; }
.gd-table-scroll td:first-child { font-weight: 750; }
.gd-table-scroll tr + tr td { border-top: 1px solid var(--gd-line); }
.gd-status {
  --gd-status-color: var(--gd-graph-ink);
  display: inline-flex; align-items: center; gap: 5px;
  padding: 4px 6px; border-radius: 999px; font-size: 10px; font-weight: 790;
  background: color-mix(in srgb, var(--gd-status-color) 11%, var(--gd-inner));
  color: var(--gd-status-color); white-space: nowrap;
}
.gd-status[data-state="teal"] { --gd-status-color: var(--gd-teal); }
.gd-status[data-state="coral"] { --gd-status-color: var(--gd-coral); }
.gd-status i { inline-size: 5px; block-size: 5px; border-radius: 50%; background: currentColor; }
.gd-informe-text { font-size: 13px; line-height: 1.55; font-weight: 600; max-inline-size: 110ch; }
.gd-alertas { display: flex; flex-wrap: wrap; gap: 6px; margin-block-start: 11px; }
.gd-alertas .gd-status { white-space: normal; }
.gd-tiempo { display: grid; gap: 3px; }
.gd-tiempo span { display: inline-flex; align-items: center; gap: 5px; white-space: nowrap; }
.gd-tiempo small { min-inline-size: 44px; color: var(--gd-muted); }
.gd-tiempo svg { width: 12px; height: 12px; }
.gd-tiempo [data-alerta="helada"], .gd-tiempo [data-alerta="calor"] { color: var(--gd-coral); font-weight: 800; }
.gd-tiempo [data-alerta="frio"] { color: var(--gd-ochre); font-weight: 800; }
.gd-proyeccion { display: block; inline-size: 150px; block-size: 34px; overflow: visible; }
.gd-proyeccion-linea { fill: none; stroke: var(--gd-teal); stroke-width: 1.8; vector-effect: non-scaling-stroke; }
.gd-proyeccion-area { fill: var(--gd-teal); opacity: .12; }
.gd-proyeccion-linea[data-estado="critico"] { stroke: var(--gd-coral); }
.gd-proyeccion-area[data-estado="critico"] { fill: var(--gd-coral); }
.gd-proyeccion-linea[data-estado="revisar"] { stroke: var(--gd-ochre); }
.gd-proyeccion-area[data-estado="revisar"] { fill: var(--gd-ochre); }
.gd-proyeccion-umbral { stroke: var(--gd-grid); stroke-dasharray: 3 3; vector-effect: non-scaling-stroke; }
.gd-fill[data-estado="critico"] { background: var(--gd-coral); }
.gd-fill[data-estado="revisar"] { background: var(--gd-ochre); }
.gd-plan { display: block; font-size: 11px; white-space: normal; max-inline-size: 26ch; }
.gd-plan[data-sugerencia="si"] { font-weight: 800; color: var(--gd-coral); }
.gd-check { gap: 7px; font-size: 11px; cursor: pointer; }
.gd-check input { accent-color: var(--gd-teal); }
.gd-nota { margin-block-start: 10px; font-size: 10.5px; color: var(--gd-muted); }
tr[data-primera] td { border-top-width: 2px; }
.gd-personal { display: grid; gap: 2px; }
.gd-personal small { white-space: nowrap; color: var(--gd-muted); }
.gd-mensaje-texto { white-space: normal !important; max-inline-size: 42ch; }
.gd-empty { padding: 12px 3px; color: var(--gd-muted); font-size: 12px; }

.gd-app [data-tone="ink"] { --gd-series: var(--gd-graph-ink); }
.gd-app [data-tone="coral"] { --gd-series: var(--gd-coral); }
.gd-app [data-tone="teal"] { --gd-series: var(--gd-teal); }
.gd-app [data-tone="ochre"] { --gd-series: var(--gd-ochre); }
.gd-legend { display: inline-flex; flex-wrap: wrap; align-items: center; gap: 6px 12px; color: var(--gd-muted); }
.gd-legend span, .gd-device-list button span:first-child { display: inline-flex; align-items: center; gap: 5px; font-size: 10px; font-weight: 740; }
.gd-legend i, .gd-device-list button span:first-child i { inline-size: 7px; block-size: 7px; border-radius: 50%; background: var(--gd-series); }
.gd-stack-meta { display: flex; justify-content: space-between; align-items: center; height: 20px; gap: 4px; }
.gd-chart-readout { font-size: 10px; font-weight: 830; white-space: nowrap; }
.gd-stack-plot { display: grid; grid-template-columns: repeat(var(--gd-series-count), minmax(0, 1fr)); gap: 4px; block-size: 194px; margin-top: 5px; }
.gd-command-chart .gd-stack-plot { block-size: 141px; }
.gd-stack-column { display: flex; flex-direction: column; align-items: center; min-inline-size: 0; border: 0; border-radius: 8px; background: transparent; padding: 3px 0 0; }
.gd-stack-column:is(:focus-visible, :hover, [aria-pressed="true"]) { background: var(--gd-inner); }
.gd-stack-track { display: flex; justify-content: center; align-items: end; flex: 1; inline-size: 100%; border-bottom: 1px solid var(--gd-line); }
.gd-stack-bar {
  display: flex; flex-direction: column; transform-origin: center bottom;
  inline-size: min(65%, 40px); min-inline-size: 6px; border-radius: 6px 6px 3px 3px; overflow: hidden;
}
.gd-stack-bar i { display: block; flex-basis: 0; background: var(--gd-series); min-block-size: 2px; }
.gd-stack-bar i:first-child { background: repeating-linear-gradient(138deg, var(--gd-series) 0 4px, color-mix(in srgb, var(--gd-series) 76%, white) 4px 6px); }
.gd-stack-label { font-size: 9px; color: var(--gd-muted); margin-top: 7px; white-space: nowrap; }
.gd-revenue-main { display: grid; grid-template-columns: 38px minmax(0, 1fr); }
.gd-chart-y { display: flex; flex-direction: column; justify-content: space-between; padding-block: 0; font-size: 10px; color: var(--gd-muted); }
.gd-line-plot { position: relative; min-inline-size: 0; block-size: 208px; }
.gd-line-plot svg { display: block; width: 100%; height: 100%; overflow: visible; }
.gd-grid-line { stroke: var(--gd-grid); stroke-dasharray: 3 4; vector-effect: non-scaling-stroke; }
.gd-chart-path { fill: none; stroke: var(--gd-series); stroke-width: 2.5; stroke-linecap: round; vector-effect: non-scaling-stroke; }
.gd-line-cursor { stroke: var(--gd-muted); stroke-dasharray: 2 4; vector-effect: non-scaling-stroke; }
.gd-chart-zones { position: absolute; inset: 0; display: flex; align-items: stretch; }
.gd-chart-zones button { flex: 1; min-inline-size: 0; border: 0; background: transparent; padding: 0; border-radius: 2px; }
.gd-line-tooltip {
  pointer-events: none; position: absolute; top: 6px; left: clamp(70px, var(--gd-tooltip-x), calc(100% - 70px)); translate: -50% 0;
  display: grid; gap: 2px; min-inline-size: 132px; padding: 7px 8px; background: var(--gd-surface);
  border: 1px solid var(--gd-line); border-radius: 9px; font-size: 10px; box-shadow: 0 4px 10px rgb(var(--gd-dark-shadow) / 15%);
}
.gd-line-tooltip span { display: flex; justify-content: space-between; gap: 10px; }
.gd-chart-axis { display: flex; justify-content: space-between; margin: 9px 0 0 38px; font-size: 9px; color: var(--gd-muted); }
.gd-device { display: grid; gap: 8px; justify-items: stretch; }
.gd-device-ring { position: relative; inline-size: min(100%, 150px); aspect-ratio: 1; justify-self: center; }
.gd-device-ring svg { display: block; inline-size: 100%; block-size: 100%; }
.gd-device-segment { stroke: var(--gd-series); transition: opacity .2s ease; }
.gd-device-segment[data-muted="true"] { opacity: .29; }
.gd-device-total { position: absolute; inset: 0; display: flex; flex-direction: column; justify-content: center; align-items: center; pointer-events: none; }
.gd-device-total strong { font-size: 23px; line-height: 1.05; letter-spacing: -.05em; font-weight: 850; }
.gd-device-total > span { font-size: 10px; margin-top: 5px; color: var(--gd-muted); }
.gd-device-list { display: grid; gap: 2px; }
.gd-device-list button {
  display: grid; grid-template-columns: 66px minmax(0, 1fr) 34px; gap: 7px; align-items: center;
  min-block-size: 32px; text-align: start; background: transparent; border: 0; border-radius: 8px; padding: 3px 6px;
}
.gd-device-list button:is(:hover, [aria-pressed="true"]) { background: var(--gd-inner); }
.gd-device-list button strong { text-align: end; font-weight: 850; font-size: 11px; }
.gd-mix-track { height: 4px; }
.gd-mix-track .gd-fill { display: block; block-size: 100%; border-radius: inherit; background: var(--gd-series); transform-origin: left center; }

.gd-lanes { display: grid; grid-template-columns: repeat(4, minmax(0, 1fr)); gap: 9px; }
.gd-lanes[data-filtered="true"] { grid-template-columns: minmax(0, 1fr); }
.gd-lane { min-inline-size: 0; border: 1px solid var(--gd-line); background: var(--gd-inner); padding: 7px; border-radius: 14px; }
.gd-lane header { display: flex; align-items: center; gap: 5px; padding: 3px 4px 8px; }
.gd-lane header i { display: inline-grid; place-items: center; border-radius: 7px; width: 23px; height: 23px; color: var(--gd-series); background: color-mix(in srgb, var(--gd-series) 13%, transparent); }
.gd-lane header svg { width: 13px; height: 13px; }
.gd-lane header h3 { min-inline-size: 0; font-size: 11px; font-weight: 840; }
.gd-lane header span { margin-inline-start: auto; color: var(--gd-muted); font-size: 10px; }
.gd-work-item {
  display: grid; gap: 5px; width: 100%; text-align: start; border-radius: 11px; padding: 9px;
  border: 1px solid var(--gd-rim); background: var(--gd-card);
  box-shadow: inset 0 1px 0 var(--gd-gloss);
}
.gd-work-item + .gd-work-item { margin-top: 6px; }
.gd-work-item:hover { background: var(--gd-raised); }
.gd-work-titlerow, .gd-work-meta { display: flex; align-items: flex-start; justify-content: space-between; gap: 6px; }
.gd-work-titlerow strong { font-size: 11.5px; font-weight: 820; }
.gd-work-titlerow svg { width: 14px; height: 14px; }
.gd-work-detail { font-size: 10.5px; line-height: 1.42; color: var(--gd-muted); }
.gd-work-meta { font-size: 9.5px; font-weight: 750; margin-top: 2px; color: var(--gd-muted); }

.gd-dock {
  position: absolute; z-index: 3;
  display: flex; align-items: center; gap: 3px; padding: 4px; border-radius: 999px;
}
.gd-dock-side { flex-direction: column; left: -24px; top: clamp(66px, 16vh, 153px); }
.gd-dock-bottom { left: 50%; bottom: -24px; translate: -50% 0; }
.gd-dock a {
  z-index: 1; position: relative; display: flex; gap: 6px; justify-content: center; align-items: center;
  min-inline-size: 44px; min-block-size: 44px; padding: 0 13px; border-radius: 999px;
  font-size: 11px; font-weight: 800; white-space: nowrap;
}
.gd-dock-side a { padding: 0; }
.gd-dock a svg { width: 16px; height: 16px; stroke-width: 1.9; }
.gd-dock a[aria-current="page"] { color: var(--gd-pick-ink); }
.gd-dock a:not([aria-current="page"]):hover { background: var(--gd-inner); }
.gd-dock-indicator {
  position: absolute; inset: 0 auto auto 0; pointer-events: none; visibility: hidden;
  border-radius: 999px; background: var(--gd-pick); box-shadow: inset 0 1px 0 white, 0 2px 7px rgb(var(--gd-dark-shadow) / 16%);
}
.gd-dock-indicator[data-ready="true"] { visibility: visible; transition: transform .36s cubic-bezier(.24, .89, .26, 1), width .36s cubic-bezier(.24, .89, .26, 1), height .36s cubic-bezier(.24, .89, .26, 1); }
.gd-dock-side .gd-dock-text, .gd-dock-short { display: none; }
.gd-dock-tip {
  display: none; position: absolute; left: calc(100% + 7px); z-index: 1; pointer-events: none;
  color: var(--gd-ink); background: var(--gd-surface); padding: 6px 9px; border: 1px solid var(--gd-rim);
  border-radius: 7px; box-shadow: 0 3px 8px rgb(var(--gd-dark-shadow) / 17%);
}
.gd-dock-side a:is(:hover, :focus-visible) .gd-dock-tip { display: inline; }
.gd-footer { padding: 33px 3px 1px; display: flex; justify-content: space-between; align-items: center; gap: 10px; }
.gd-footer > * {
  border-radius: 999px; padding: 5px 8px; color: var(--gd-ink); font-size: 10px; font-weight: 740;
  background: var(--gd-raised); min-block-size: 24px; display: flex; align-items: center; gap: 4px;
}
.gd-footer a:hover { text-decoration: underline; }
.gd-footer a svg { width: 10px; height: 10px; }

.gd-dialog {
  max-inline-size: min(calc(100% - 26px), 485px); inline-size: 100%;
  border-radius: 23px; border: 1px solid var(--gd-rim); color: var(--gd-ink); padding: 0;
  background: var(--gd-surface); box-shadow: 0 20px 80px rgb(var(--gd-dark-shadow) / 38%);
}
.gd-dialog::backdrop { background: rgb(30 21 17 / 43%); backdrop-filter: blur(5px); }
.gd-dialog-inner { padding: 18px; }
.gd-dialog-inner > header { display: flex; gap: 10px; align-items: center; justify-content: space-between; margin-bottom: 13px; }
.gd-dialog-inner h2 { font-size: 24px; font-weight: 830; letter-spacing: -.045em; }
.gd-command-input { inline-size: 100%; padding-inline: 10px; margin-bottom: 8px; min-block-size: 44px; }
.gd-command-input input { min-block-size: 42px; font-size: 14px; }
.gd-quick-list { display: grid; gap: 5px; }
.gd-quick-list button {
  display: flex; align-items: center; gap: 9px; width: 100%; padding: 9px;
  text-align: start; border: 1px solid var(--gd-line); border-radius: 10px; background: var(--gd-inner);
}
.gd-quick-list button:hover { background: var(--gd-raised); }
.gd-quick-list button svg { width: 16px; height: 16px; color: var(--gd-muted); }
.gd-quick-list button div { flex: 1; }
.gd-quick-list strong, .gd-quick-list small { display: block; }
.gd-quick-list small { color: var(--gd-muted); margin-top: 2px; font-size: 11px; }
.gd-work-dialog-description { margin: 12px 0; }
.gd-work-facts { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 6px; }
.gd-work-facts div { border: 1px solid var(--gd-line); border-radius: 9px; padding: 8px; }
.gd-work-facts dt { font-size: 11px; color: var(--gd-muted); }
.gd-work-facts dd { margin: 4px 0 0; font-weight: 790; }

@media (max-width: 1060px) {
  .gd-surround { inline-size: calc(100% - 74px); }
  .gd-stage-scroll { padding-inline: 29px; }
  .gd-command-grid { grid-template-columns: minmax(0, 1fr) minmax(0, 1fr); }
  .gd-command-grid > .gd-command-chart { grid-column: 1; }
  .gd-command-side { grid-column: 2; }
  .gd-command-grid > .gd-activity { grid-column: 1 / -1; }
}
@media (max-width: 760px) {
  .gd-surround { padding-top: 11px; padding-bottom: calc(73px + env(safe-area-inset-bottom)); inline-size: calc(100% - 24px); }
  .gd-top { grid-template-columns: minmax(0, 1fr) auto; padding: 7px 9px; gap: 6px 12px; border-radius: 21px; }
  .gd-brand { padding-inline-start: 3px; }
  .gd-ask { grid-area: 2 / 1 / 3 / -1; min-block-size: 41px; }
  .gd-top-actions { grid-area: 1 / 2; }
  .gd-top-actions .gd-icon-button { width: 41px; min-inline-size: 41px; min-block-size: 41px; }
  .gd-stage { border-radius: 23px; }
  .gd-stage-scroll { block-size: auto; padding: 15px 13px 17px; overflow: visible; }
  .gd-view-head { align-items: flex-start; flex-direction: column; gap: 10px; margin-bottom: 14px; }
  .gd-view-head p { font-size: 12px; margin-top: 6px; }
  .gd-view-actions { justify-content: flex-start; }
  .gd-command-grid, .gd-analytics-grid { grid-template-columns: minmax(0, 1fr); }
  .gd-command-side, .gd-command-grid > .gd-activity { grid-column: 1; }
  .gd-metric-grid, .gd-lanes { grid-template-columns: repeat(2, minmax(0, 1fr)); }
  .gd-dock-side { display: none; }
  .gd-dock-bottom { position: fixed; inset: auto 11px calc(9px + env(safe-area-inset-bottom)); translate: none; justify-content: space-between; }
  .gd-dock-bottom a { flex: 1; flex-direction: column; gap: 2px; padding: 3px 5px; min-block-size: 47px; line-height: 1.2; font-size: 9.5px; }
  .gd-dock-bottom a svg { width: 15px; height: 15px; }
  .gd-dock-bottom .gd-dock-text { display: none; }
  .gd-dock-bottom .gd-dock-short { display: inline; }
  .gd-footer { padding-top: 9px; }
  .gd-period button { min-block-size: 41px; }
  .gd-primary, .gd-secondary { min-block-size: 44px; }
}
@media (max-width: 420px) {
  .gd-panel { padding: 12px; }
  .gd-metric { padding: 9px; }
  .gd-summary { gap: 5px; padding: 5px; }
  .gd-chart-axis span:nth-child(even) { visibility: hidden; }
  .gd-chart-y { font-size: 9px; }
  .gd-stack-label { font-size: 8px; }
  .gd-lanes { grid-template-columns: 1fr; }
  .gd-table-scroll table { min-inline-size: 278px; }
  .gd-table-scroll th, .gd-table-scroll td { padding-inline: 6px; }
  .gd-table-scroll td { font-size: 10px; }
}
@media (prefers-reduced-motion: reduce) {
  .gd-app *, .gd-app *::before, .gd-app *::after { animation-duration: .01ms !important; transition-duration: .01ms !important; }
}
@media (prefers-reduced-transparency: reduce), (prefers-contrast: more), (forced-colors: active) {
  .gd-top, .gd-stage, .gd-dock, .gd-panel, .gd-metric, .gd-summary { background: var(--gd-surface); backdrop-filter: none; -webkit-backdrop-filter: none; }
  .gd-metric[data-tone="teal"] { background: var(--gd-surface); color: var(--gd-ink); --gd-muted: var(--gd-ink); --gd-teal: var(--gd-ink); }
}
@media (forced-colors: active) {
  .gd-app { --gd-ink: CanvasText; --gd-muted: CanvasText; --gd-focus: Highlight; --gd-coral: LinkText; --gd-teal: Highlight; --gd-graph-ink: CanvasText; --gd-surface: Canvas; }
  .gd-app :is(.gd-metric, .gd-panel, .gd-lane, .gd-dock, button, .gd-stage) { border: 1px solid CanvasText; }
  .gd-dock a[aria-current="page"] { border: 2px solid Highlight; }
}
`;

function Counter({ value, format = "number" }: { value: number; format?: CountFormat }) {
  const text = formatCount[format](value);
  return <>
    <span data-gd-count={value} data-format={format} aria-hidden="true">{text}</span>
    <span className="gd-sr">{text}</span>
  </>;
}

function Legend({ entries }: { entries: { label: string; tone: ChartTone }[] }) {
  return <div className="gd-legend">{entries.map(({ label, tone }) => (
    <span key={label}><i data-tone={tone} aria-hidden="true" />{label}</span>
  ))}</div>;
}

type Stack = { label: string; lower: number; upper: number };

function StackChart({ items, labels, tones, format, title }: {
  items: Stack[];
  labels: [string, string];
  tones: [ChartTone, ChartTone];
  format: (value: number) => string;
  title: string;
}) {
  const [active, setActive] = useState< number | null>(null);
  const max = Math.max(1, ...items.map(item => item.lower + item.upper)) * 1.11;
  const selected = active === null ? undefined : items[active];

  return <figure className="gd-stack" aria-label={title}>
    <div className="gd-stack-meta">
      <Legend entries={labels.map((label, index) => ({ label, tone: tones[index] }))} />
      {selected && <span className="gd-chart-readout">{selected.label} · {format(selected.lower + selected.upper)}</span>}
    </div>
    <div className="gd-stack-plot" style={{ "--gd-series-count": items.length } as CSSProperties} onMouseLeave={() => setActive(null)}>
      {items.map((item, index) => (
        <button type="button" className="gd-stack-column" key={item.label}
          aria-label={`${item.label}: ${format(item.lower)} ${labels[0]}, ${format(item.upper)} ${labels[1]}`}
          aria-pressed={active === index}
          onFocus={() => setActive(index)} onBlur={() => setActive(null)}
          onMouseEnter={() => setActive(index)} onClick={() => setActive(index)}>
          <span className="gd-stack-track" aria-hidden="true">
            <span className="gd-stack-bar" style={{ height: `${(item.lower + item.upper) / max * 100}%` }}>
              <i data-tone={tones[1]} style={{ flexGrow: item.upper }} />
              <i data-tone={tones[0]} style={{ flexGrow: item.lower }} />
            </span>
          </span>
          <span className="gd-stack-label" aria-hidden="true">{item.label}</span>
        </button>
      ))}
    </div>
  </figure>;
}

type Point = [number, number];

function curve(points: Point[]) {
  return points.reduce((path, [x, y], index) => {
    if (index === 0) return `M ${x} ${y}`;
    const [previousX, previousY] = points[index - 1];
    const midpoint = (x + previousX) / 2;
    return `${path} C ${midpoint} ${previousY}, ${midpoint} ${y}, ${x} ${y}`;
  }, "");
}

function Panel({ title, subtitle, action, className = "", children }: {
  title: string;
  subtitle?: string;
  action?: ReactNode;
  className?: string;
  children: ReactNode;
}) {
  return <section className={`gd-panel ${className}`} data-gd-enter>
    <header className="gd-panel-head">
      <div><h2>{title}</h2>{subtitle && <p>{subtitle}</p>}</div>
      {action}
    </header>
    {children}
  </section>;
}

function useNavigationReducedMotion(motion: boolean) {
  const [reduced, setReduced] = useState(() =>
    typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches
  );
  useEffect(() => {
    const media = window.matchMedia("(prefers-reduced-motion: reduce)");
    const update = () => setReduced(media.matches);
    media.addEventListener("change", update);
    update();
    return () => media.removeEventListener("change", update);
  }, []);
  return reduced || !motion;
}

function Dock({ active, side = false, top = false, select }: {
  active: View;
  side?: boolean;
  top?: boolean;
  select: (view: View) => void;
}) {
  const nav = useRef< HTMLElement>(null);
  const marker = useRef< HTMLSpanElement>(null);

  useEffect(() => {
    const container = nav.current;
    const indicator = marker.current;
    if (!container || !indicator) return;
    const adjust = () => {
      const current = container.querySelector< HTMLElement>('[aria-current="page"]');
      if (!current) return;
      indicator.style.width = `${current.offsetWidth}px`;
      indicator.style.height = `${current.offsetHeight}px`;
      indicator.style.transform = `translate(${current.offsetLeft}px, ${current.offsetTop}px)`;
      indicator.dataset.ready = "true";
    };
    const observer = new ResizeObserver(adjust);
    observer.observe(container);
    container.querySelectorAll("a").forEach(link => observer.observe(link));
    adjust();
    return () => observer.disconnect();
  }, [active]);

  const onSelect = (event: MouseEvent< HTMLAnchorElement>, id: View) => {
    if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;
    event.preventDefault();
    select(id);
  };

  return <nav ref={nav} className={top ? "gd-dock gd-dock-top" : side ? "gd-dock gd-dock-side" : "gd-dock gd-dock-bottom"}
    aria-label="Vistas del panel">
    <span ref={marker} className="gd-dock-indicator" aria-hidden="true" />
    {views.map(({ id, label, short, icon: Icon }) => (
      <a href={`#${id}`} key={id} aria-label={label} aria-current={active === id ? "page" : undefined} onClick={event => onSelect(event, id)}>
        <Icon aria-hidden="true" />
        <span className="gd-dock-text" aria-hidden="true">{label}</span>
        <span className="gd-dock-short" aria-hidden="true">{short}</span>
        {side && <span className="gd-dock-tip" aria-hidden="true">{label}</span>}
      </a>
    ))}
  </nav>;
}


/* ---------- Estilo sobrio: superficies lisas, sin cristal ni efectos ---------- */
const sobrioStyles = `
.gd-app.gd-sobrio {
  --gd-ink: #1f2328; --gd-muted: #5f6670; --gd-line: #e2e0db; --gd-grid: #e7e5e0; --gd-rim: #e2e0db;
  --gd-edge-light: transparent; --gd-edge-shade: transparent; --gd-gloss: transparent; --gd-frame: transparent;
  --gd-rail: #ffffff; --gd-card: #ffffff; --gd-card-light: transparent; --gd-raised: #ffffff; --gd-inner: #f6f5f2;
  --gd-surface: #ffffff; --gd-track: #ebe9e4; --gd-primary: #1f2328; --gd-primary-ink: #ffffff;
  --gd-pick: #1f2328; --gd-pick-ink: #ffffff; --gd-coral: #b3401f; --gd-teal: #1f6f50; --gd-ochre: #9a6400;
  --gd-graph-ink: #4b525b; --gd-focus: #1f6f50; --gd-dark-shadow: 0 0 0;
  background: #f4f3ef; font-family: "Geist Variable", system-ui, -apple-system, "Segoe UI", sans-serif;
  font-weight: 450; font-size: 13.5px;
}
.gd-app.gd-sobrio[data-theme="dark"] {
  --gd-ink: #e8e6e1; --gd-muted: #a19d95; --gd-line: #33363b; --gd-grid: #2c2f33; --gd-rim: #33363b;
  --gd-rail: #1d1f22; --gd-card: #1d1f22; --gd-raised: #1d1f22; --gd-inner: #25282c; --gd-surface: #1d1f22;
  --gd-track: #2f3236; --gd-primary: #e8e6e1; --gd-primary-ink: #16181a; --gd-pick: #e8e6e1; --gd-pick-ink: #16181a;
  --gd-coral: #ec8b6b; --gd-teal: #6cc59e; --gd-ochre: #e0b05a; --gd-graph-ink: #c9c5bd; --gd-focus: #6cc59e;
  background: #16181a;
}
.gd-sobrio::before, .gd-sobrio .gd-background, .gd-sobrio .gd-orb, .gd-sobrio .gd-ask, .gd-sobrio .gd-logo,
.gd-sobrio .gd-dock-side, .gd-sobrio .gd-dock-bottom, .gd-sobrio .gd-metric-icon { display: none; }
.gd-sobrio .gd-surround { inline-size: min(calc(100% - 40px), 1320px); padding-block: 14px 20px; }
.gd-sobrio .gd-top, .gd-sobrio .gd-stage, .gd-sobrio .gd-panel, .gd-sobrio .gd-metric, .gd-sobrio .gd-summary,
.gd-sobrio .gd-dialog, .gd-sobrio .gd-lane, .gd-sobrio .gd-work-item {
  backdrop-filter: none; -webkit-backdrop-filter: none; box-shadow: none; background: var(--gd-card);
  border: 1px solid var(--gd-line);
}
.gd-sobrio .gd-top { grid-template-columns: auto minmax(0, 1fr) auto; border-radius: 8px; min-block-size: 52px; padding: 6px 8px 6px 16px; }
.gd-sobrio .gd-brand strong { font-size: 14px; letter-spacing: 0; font-weight: 650; }
.gd-sobrio .gd-brand small { font-size: 11.5px; }
.gd-sobrio .gd-stage { background: transparent; border: 0; border-radius: 0; }
.gd-sobrio .gd-stage-wrap { margin-block-start: 0; }
.gd-sobrio .gd-stage-scroll { block-size: auto; overflow: visible; padding: 22px 0 8px; }
.gd-sobrio .gd-view-head { margin-block-end: 14px; }
.gd-sobrio .gd-view-head h1 { font-size: 21px; font-weight: 650; letter-spacing: -0.01em; line-height: 1.2; }
.gd-sobrio .gd-view-head p { font-size: 13px; margin-block-start: 3px; }
.gd-sobrio .gd-panel, .gd-sobrio .gd-metric, .gd-sobrio .gd-summary { border-radius: 8px; }
.gd-sobrio .gd-summary { background: transparent; border: 0; padding: 0; gap: 12px; }
.gd-sobrio .gd-panel-head h2 { font-size: 13.5px; font-weight: 650; letter-spacing: 0; }
.gd-sobrio .gd-metric { min-block-size: 0; gap: 4px; }
.gd-sobrio .gd-metric-head { font-size: 12px; font-weight: 500; color: var(--gd-muted); }
.gd-sobrio .gd-metric-value, .gd-sobrio .gd-balance-number { letter-spacing: -0.02em; font-weight: 650; }
.gd-sobrio .gd-metric-value { font-size: 24px; }
.gd-sobrio .gd-balance-number { font-size: 34px; }
.gd-sobrio .gd-metric[data-tone="teal"] { background: var(--gd-card); color: var(--gd-ink); border-color: var(--gd-line); --gd-muted: #5f6670; --gd-teal: #1f6f50; --gd-coral: #b3401f; }
.gd-sobrio[data-theme="dark"] .gd-metric[data-tone="teal"] { --gd-muted: #a19d95; --gd-teal: #6cc59e; --gd-coral: #ec8b6b; }
.gd-sobrio .gd-primary, .gd-sobrio .gd-secondary, .gd-sobrio .gd-period, .gd-sobrio .gd-period button,
.gd-sobrio .gd-icon-button, .gd-sobrio .gd-search, .gd-sobrio .gd-filter, .gd-sobrio .gd-status, .gd-sobrio .gd-unit { border-radius: 6px; }
.gd-sobrio .gd-icon-button { min-inline-size: 36px; min-block-size: 36px; background: transparent; }
.gd-sobrio .gd-dock-top {
  position: static; translate: none; display: flex; gap: 2px; padding: 0; background: transparent; border: 0;
  box-shadow: none; backdrop-filter: none; -webkit-backdrop-filter: none; justify-self: center; overflow-x: auto; max-inline-size: 100%;
}
.gd-sobrio .gd-dock-top a { min-block-size: 36px; padding: 0 12px; border-radius: 6px; font-weight: 550; font-size: 12.5px; color: var(--gd-muted); }
.gd-sobrio .gd-dock-top a svg { display: none; }
.gd-sobrio .gd-dock-top .gd-dock-text { display: inline; }
.gd-sobrio .gd-dock-top .gd-dock-short { display: none; }
.gd-sobrio .gd-dock-top a[aria-current="page"] { color: var(--gd-ink); }
.gd-sobrio .gd-dock-top a:not([aria-current="page"]):hover { background: var(--gd-inner); color: var(--gd-ink); }
.gd-sobrio .gd-dock-top .gd-dock-indicator { background: var(--gd-inner); box-shadow: none; border-radius: 6px; }
.gd-sobrio .gd-footer { padding: 18px 2px 0; }
.gd-sobrio .gd-footer > * { background: none; padding: 0; color: var(--gd-muted); font-weight: 500; font-size: 11.5px; }
.gd-sobrio .gd-table-scroll th { background: var(--gd-inner); font-weight: 600; font-size: 12px; padding: 10px 12px; }
.gd-sobrio .gd-table-scroll td { font-size: 13.5px; padding: 11px 12px; line-height: 1.45; }
.gd-sobrio .gd-table-scroll td small { font-size: 12px; }
.gd-sobrio .gd-table-scroll .gd-status { font-size: 11.5px; }
.gd-sobrio .gd-plan { font-size: 12.5px; }
.gd-sobrio .gd-tiempo small, .gd-sobrio .gd-personal small { font-size: 12px; }
.gd-sobrio .gd-work-titlerow strong { font-size: 13.5px; }
.gd-sobrio .gd-work-detail { font-size: 12.5px; }
.gd-sobrio .gd-work-meta { font-size: 11.5px; }
.gd-sobrio .gd-lane header h3 { font-size: 13px; }
.gd-sobrio .gd-search input, .gd-sobrio .gd-filter select, .gd-sobrio .gd-check { font-size: 13px; }
.gd-sobrio .gd-search input { width: 190px; }
.gd-sobrio .gd-streams, .gd-sobrio .gd-lane { background: var(--gd-inner); }
.gd-sobrio .gd-stack-bar i:first-child { background: var(--gd-series); }
@media (max-width: 760px) {
  .gd-sobrio .gd-top { grid-template-columns: 1fr; }
  .gd-sobrio .gd-dock-top { justify-self: start; }
}
`;

function Dialog({ title, children, close }: { title: string; children: ReactNode; close: () => void }) {
  const ref = useRef< HTMLDialogElement>(null);
  const label = useId();
  useEffect(() => {
    const dialog = ref.current;
    dialog?.showModal();
    dialog?.querySelector("input")?.focus();
  }, []);
  return <dialog className="gd-dialog" ref={ref} aria-labelledby={label} onClose={close}
    onClick={event => { if (event.target === event.currentTarget) event.currentTarget.close(); }}>
    <section className="gd-dialog-inner">
      <header><h2 id={label}>{title}</h2><button type="button" className="gd-icon-button" aria-label="Close dialog" onClick={() => ref.current?.close()}><X aria-hidden="true" /></button></header>
      {children}
    </section>
  </dialog>;
}

const extraStyles = `
.gd-notice {
  margin-block: 0 12px; padding: 9px 12px; border-radius: 12px;
  border: 1px solid var(--gd-line); background: var(--gd-inner); color: var(--gd-muted); font-size: 11.5px;
}
.gd-notice[data-tone="coral"] { color: var(--gd-coral); }
.gd-etapa { display: grid; gap: 5px; min-inline-size: 104px; }
.gd-etapa .gd-capacity-track { height: 5px; }
.gd-etapa small { font-size: 10px; color: var(--gd-muted); }
.gd-top-actions .gd-spin svg { animation: gd-spin 1s linear infinite; }
@keyframes gd-spin { to { transform: rotate(360deg); } }
.gd-footer span[data-live="true"]::before {
  content: ""; inline-size: 6px; block-size: 6px; border-radius: 50%; background: var(--gd-teal); display: inline-block;
}
`;

const periods = [
  { id: "7", label: "7 días", days: 7 },
  { id: "30", label: "30 días", days: 30 },
  { id: "90", label: "90 días", days: 90 },
] as const;
type PeriodId = typeof periods[number]["id"];

type Tipo = "ENGORDE" | "MADRES" | "OTRAS";
const tipoLabel: Record<Tipo, string> = { ENGORDE: "Engorde", MADRES: "Madres", OTRAS: "Otras" };
const tipoTone: Record<Tipo, "teal" | "coral" | "ink"> = { ENGORDE: "teal", MADRES: "coral", OTRAS: "ink" };

const DAY = 86_400_000;
const BUCKETS = 7;

function startOfDay(date: Date) {
  const copy = new Date(date);
  copy.setHours(0, 0, 0, 0);
  return copy;
}

function parseDate(text: string) {
  const date = new Date(text);
  return Number.isNaN(date.getTime()) ? null : date;
}

function whenLabel(date: Date, now: Date) {
  return startOfDay(date).getTime() === startOfDay(now).getTime()
    ? timeFmt.format(date)
    : `${dayFmt.format(date)} ${timeFmt.format(date)}`;
}

type Row = { p: Pedido; age: number; tipo: Tipo; nombre: string; when: Date };

interface Model {
  rows: Row[];
  kilos: number;
  pedidos: number;
  change?: string;
  kilosMedios: number;
  mayor: number;
  porTipo: Record<Tipo, number>;
  axis: string[];
  engorde: number[];
  madres: number[];
  daily: { label: string; lower: number; upper: number }[];
  porGranja: { label: string; lower: number; upper: number }[];
  vigentes: number;
  lotesActivos: number;
  animales: number;
  silos: number;
  capacidad: number;
  capacidadPorTipo: Record<Tipo, number>;
}

function percentChange(current: number, previous: number) {
  if (previous <= 0) return undefined;
  const value = (current - previous) / previous * 100;
  return `${value >= 0 ? "+" : "−"}${nf1.format(Math.abs(value))} %`;
}

function buildModel(data: DashboardData, days: number, now: Date): Model {
  const today = startOfDay(now);
  const tipoDe = new Map<string, Tipo>(data.granjas.map(g => [g.granja, g.tipo === "MADRES" ? "MADRES" : g.tipo === "ENGORDE" ? "ENGORDE" : "OTRAS"]));
  const nombreDe = new Map(data.granjas.map(g => [g.granja, g.nombre]));
  const all: Row[] = data.pedidos.flatMap(p => {
    const when = parseDate(p.creado);
    if (!when) return [];
    return [{ p, when, age: Math.floor((today.getTime() - startOfDay(when).getTime()) / DAY), tipo: tipoDe.get(p.granja) ?? "OTRAS", nombre: nombreDe.get(p.granja) ?? `Granja ${p.granja}` }];
  });
  const rows = all.filter(row => row.age >= 0 && row.age < days);
  const previous = all.filter(row => row.age >= days && row.age < days * 2);
  const sum = (list: Row[]) => list.reduce((total, row) => total + row.p.kilos_totales, 0);
  const kilos = sum(rows);

  const porTipo: Record<Tipo, number> = { ENGORDE: 0, MADRES: 0, OTRAS: 0 };
  rows.forEach(row => { porTipo[row.tipo] += row.p.kilos_totales; });

  const size = days / BUCKETS;
  const bucketOf = (age: number) => BUCKETS - 1 - Math.min(BUCKETS - 1, Math.floor(age / size));
  const axis = Array.from({ length: BUCKETS }, (_, index) => {
    const date = new Date(today.getTime() - Math.round((BUCKETS - 1 - index) * size) * DAY);
    return days === 7 ? weekdayFmt.format(date) : dayFmt.format(date);
  });
  const engorde = Array<number>(BUCKETS).fill(0);
  const madres = Array<number>(BUCKETS).fill(0);
  rows.forEach(row => {
    const index = bucketOf(row.age);
    if (row.tipo === "ENGORDE") engorde[index] += row.p.kilos_totales / 1000;
    if (row.tipo === "MADRES") madres[index] += row.p.kilos_totales / 1000;
  });

  const daily = Array.from({ length: BUCKETS }, (_, index) => {
    const age = BUCKETS - 1 - index;
    const date = new Date(today.getTime() - age * DAY);
    const day = all.filter(row => row.age === age);
    return {
      label: weekdayFmt.format(date),
      lower: day.filter(row => row.tipo === "ENGORDE").reduce((t, row) => t + row.p.kilos_totales, 0),
      upper: day.filter(row => row.tipo === "MADRES").reduce((t, row) => t + row.p.kilos_totales, 0),
    };
  });

  const porGranja = [...data.granjas].sort((a, b) => a.granja.localeCompare(b.granja)).map(g => {
    const total = rows.filter(row => row.p.granja === g.granja).reduce((t, row) => t + row.p.kilos_totales, 0);
    return { label: g.granja, lower: g.tipo === "MADRES" ? 0 : total, upper: g.tipo === "MADRES" ? total : 0 };
  });

  const capacidadPorTipo: Record<Tipo, number> = { ENGORDE: 0, MADRES: 0, OTRAS: 0 };
  data.granjas.forEach(g => {
    capacidadPorTipo[g.tipo === "MADRES" ? "MADRES" : g.tipo === "ENGORDE" ? "ENGORDE" : "OTRAS"] += g.silos.reduce((t, s) => t + s.capacidad, 0);
  });

  return {
    rows, kilos, pedidos: rows.length, change: percentChange(kilos, sum(previous)),
    kilosMedios: rows.length ? kilos / rows.length : 0,
    mayor: rows.reduce((max, row) => Math.max(max, row.p.kilos_totales), 0),
    porTipo, axis, engorde, madres, daily, porGranja,
    vigentes: data.granjas.length,
    lotesActivos: data.granjas.reduce((t, g) => t + g.lotes.length, 0),
    animales: data.granjas.reduce((t, g) => t + g.lotes.reduce((n, l) => n + (l.animales ?? 0), 0), 0),
    silos: data.granjas.reduce((t, g) => t + g.silos.length, 0),
    capacidad: data.granjas.reduce((t, g) => t + g.silos.reduce((n, s) => n + s.capacidad, 0), 0),
    capacidadPorTipo,
  };
}

/* ---------- Cola de trabajo: recordatorios, pedidos recientes y avisos ---------- */

const workStatuses = ["Cambio de etapa", "Recordatorios", "Pedidos recientes", "Avisos", "Programados", "Sanidad"] as const;
type WorkStatus = typeof workStatuses[number];

type WorkItem = {
  id: string;
  name: string;
  description: string;
  tool: string;
  owner: string;
  status: WorkStatus;
  timestamp: string;
};

function buildWork(data: DashboardData, now: Date): WorkItem[] {
  const items: WorkItem[] = [];

  data.granjas.forEach(g => {
    if (g.error) {
      items.push({ id: `AV-${g.granja}-e`, name: `${g.nombre}: sin datos`, description: `No se han podido leer los datos de la granja ${g.granja} en Brain.`, tool: "Brain", owner: g.nombre, status: "Avisos", timestamp: "ahora" });
      return;
    }
    if (g.lotes.length === 0) {
      items.push({ id: `AV-${g.granja}-l0`, name: `${g.nombre}: sin lote activo`, description: "Es una granja vigente, pero no tiene ningún lote activo. No se pueden crear pedidos.", tool: "Brain", owner: g.nombre, status: "Avisos", timestamp: "ahora" });
    } else if (g.lotes.length > 1) {
      items.push({ id: `AV-${g.granja}-l2`, name: `${g.nombre}: varios lotes`, description: `Hay ${g.lotes.length} lotes activos (${g.lotes.map(l => l.lote).join(", ")}). Al pedir hay que elegir uno.`, tool: "Brain", owner: g.nombre, status: "Avisos", timestamp: "ahora" });
    }
    const actual = g.etapas.find(e => e.etapa === g.etapa_actual);
    const siguiente = g.etapas.find(e => e.etapa === (g.etapa_actual ?? -1) + 1);
    if (actual && siguiente && actual.minimo != null && (actual.real ?? 0) >= actual.minimo) {
      items.push({
        id: `ET-${g.granja}`, name: `${g.nombre}: puede pasar a la etapa ${siguiente.etapa}`,
        description: `Lleva ${kg(actual.real ?? 0)} de ${kg(actual.minimo)} mínimos de la etapa ${actual.etapa}. Siguiente pienso: ${siguiente.piensos.join(", ") || "sin definir"}.`,
        tool: "Programa", owner: g.nombre, status: "Cambio de etapa", timestamp: `etapa ${actual.etapa}`,
      });
    }
  });

  data.recordatorios
    .flatMap(r => { const date = parseDate(r.scheduled_at); return date ? [{ r, date }] : []; })
    .sort((a, b) => a.date.getTime() - b.date.getTime())
    .forEach(({ r, date }) => items.push({
      id: `REC-${r.reminder_id}`, name: r.text.trim() || "Alarma sin texto",
      description: `Suena en el reloj el ${dayFmt.format(date)} a las ${timeFmt.format(date)} con ${r.tone}.`,
      tool: "Recordatorios", owner: "Reloj", status: "Recordatorios", timestamp: whenLabel(date, now),
    }));

  const nombreDe = (codigo: string) => data.granjas.find(g => g.granja === codigo)?.nombre ?? `Granja ${codigo}`;

  (data.programados ?? []).forEach(p => {
    const when = parseDate(p.ejecutar.replace(" ", "T"));
    const estado: Record<string, string> = { pendiente: "Pendiente", ejecutando: "Creándose", creado: `Creado: pedido ${p.resultado}`, fallido: "No creado", cancelado: "Cancelado" };
    items.push({
      id: `PRO-${p.id}`, name: `${nombreDe(p.granja)} · ${kg(p.kilos)}`,
      description: `${estado[p.estado] ?? p.estado}${p.estado === "fallido" && p.resultado ? `: ${p.resultado}` : ""}. Programado n.º ${p.id} para el ${when ? `${dayFmt.format(when)} a las ${timeFmt.format(when)}` : p.ejecutar}.`,
      tool: "Planificador", owner: nombreDe(p.granja), status: "Programados", timestamp: when ? whenLabel(when, now) : p.ejecutar,
    });
  });

  (data.sanidad ?? []).forEach(g => {
    g.incidencias.forEach(i => items.push({
      id: `SAN-${i.id}`, name: `${g.nombre}: ${i.afectados ? `${i.afectados} animales` : "incidencia"}`,
      description: `${i.descripcion}.${i.sospecha ? ` Podría ser ${i.sospecha.split(",").join(" o ")}.` : ""} Orientativo: confírmalo con el veterinario.`,
      tool: "Libro sanitario", owner: g.nombre, status: "Sanidad", timestamp: i.fecha.slice(5, 16).replace("-", "/"),
    }));
    if (g.alerta) items.push({
      id: `BAJ-${g.granja}`, name: `${g.nombre}: bajas por encima de lo normal`,
      description: `El lote ${g.lote} lleva ${g.bajas} bajas apuntadas (${pctFmt(g.bajas_pct ?? 0)}), ${g.bajas_semana} esta semana. Avisa al veterinario.`,
      tool: "Libro sanitario", owner: g.nombre, status: "Sanidad", timestamp: `lote ${g.lote}`,
    });
  });

  (data.recomendaciones ?? []).filter(h => h.nivel === "critico").forEach(h => items.push({
    id: `REC-CRIT-${h.granja}`, name: `${h.nombre}: crítico`,
    description: `${h.motivos.join("; ")}.${h.acciones.length ? ` Recomendación: ${h.acciones.join("; ")}.` : ""}`,
    tool: "Recomendaciones", owner: h.nombre, status: "Avisos", timestamp: "hoy",
  }));

  data.pedidos.slice(0, 6).forEach(p => {
    const when = parseDate(p.creado);
    const piensos = [...new Set(p.lineas.map(l => l.pienso))].join(", ");
    const nombre = data.granjas.find(g => g.granja === p.granja)?.nombre ?? `Granja ${p.granja}`;
    items.push({
      id: `PED-${p.pedido_id}`, name: `Pedido ${p.pedido_id} · ${nombre}`,
      description: `${kg(p.kilos_totales)} en ${p.lineas.length} ${p.lineas.length === 1 ? "línea" : "líneas"}: ${piensos || "sin detalle"}.`,
      tool: "Brain", owner: nombre, status: "Pedidos recientes", timestamp: when ? whenLabel(when, now) : "",
    });
  });
  return items;
}

const statusStyle: Record<WorkStatus, { icon: ReactNode; tone: "teal" | "coral" | "ochre" | "ink" }> = {
  "Cambio de etapa": { icon: <ListChecks />, tone: "coral" },
  "Recordatorios": { icon: <Clock3 />, tone: "ochre" },
  "Pedidos recientes": { icon: <Zap />, tone: "teal" },
  "Avisos": { icon: <TriangleAlert />, tone: "ink" },
  "Programados": { icon: <CalendarClock />, tone: "teal" },
  "Sanidad": { icon: <HeartPulse />, tone: "coral" },
};

/* ---------- Gráficos adaptados del componente original ---------- */

function LineChart({ labels, a, b, nameA, nameB, title }: {
  labels: string[]; a: number[]; b: number[]; nameA: string; nameB: string; title: string;
}) {
  const fillId = `line-fill-${useId().replace(/[^a-zA-Z0-9_-]/g, "")}`;
  const [active, setActive] = useState<number | null>(null);
  const plotHeight = 204;
  const width = 600;
  const max = Math.max(2.5, Math.ceil(Math.max(...a, ...b) * 1.14 / 2.5) * 2.5);
  const points = (values: number[]): Point[] => values.map((value, index) => [
    index * width / Math.max(1, values.length - 1),
    plotHeight - value / max * plotHeight,
  ]);
  const pointsA = points(a);
  const pointsB = points(b);
  const lineA = curve(pointsA);
  const last = (pointsA.length - 1) * width / Math.max(1, pointsA.length - 1);
  const point = active === null ? undefined : pointsA[active];
  const pointB = active === null ? undefined : pointsB[active];
  const ticks = [max, max * .75, max * .5, max * .25, 0];

  return <figure className="gd-revenue-chart" aria-label={title}>
    <div className="gd-revenue-main">
      <div className="gd-chart-y" aria-hidden="true">{ticks.map(value => <span key={value}>{value === 0 ? "0" : `${nf1.format(value)} t`}</span>)}</div>
      <div className="gd-line-plot" onMouseLeave={() => setActive(null)}>
        <svg viewBox={`0 0 ${width} ${plotHeight}`} preserveAspectRatio="none" aria-hidden="true">
          <defs>
            <linearGradient id={fillId} x1="0" x2="0" y1="0" y2="1" gradientUnits="objectBoundingBox">
              <stop offset="0" stopColor="var(--gd-teal)" stopOpacity=".30" />
              <stop offset="1" stopColor="var(--gd-teal)" stopOpacity=".025" />
            </linearGradient>
          </defs>
          {ticks.map((tick, index) => <line className="gd-grid-line" key={tick} x1="0" x2={width} y1={plotHeight * index / 4} y2={plotHeight * index / 4} />)}
          <g className="gd-line-reveal">
            <path d={`${lineA} L ${last} ${plotHeight} H 0 Z`} fill={`url(#${fillId})`} />
            <path className="gd-chart-path" data-tone="teal" d={lineA} />
            <path className="gd-chart-path" data-tone="coral" d={curve(pointsB)} />
          </g>
          {point && pointB && <g>
            <line className="gd-line-cursor" x1={point[0]} x2={point[0]} y1="0" y2={plotHeight} />
            <circle cx={point[0]} cy={point[1]} r="4" fill="var(--gd-teal)" />
            <circle cx={pointB[0]} cy={pointB[1]} r="4" fill="var(--gd-coral)" />
          </g>}
        </svg>
        <div className="gd-chart-zones">
          {labels.map((label, index) => <button type="button" key={`${label}-${index}`}
            aria-label={`${label}, ${nameA} ${tons(a[index] * 1000)}, ${nameB} ${tons(b[index] * 1000)}`}
            aria-pressed={active === index}
            onFocus={() => setActive(index)} onBlur={() => setActive(null)}
            onMouseEnter={() => setActive(index)} onClick={() => setActive(index)} />)}
        </div>
        {active !== null && <div className="gd-line-tooltip" style={{ "--gd-tooltip-x": `${active / (labels.length - 1) * 100}%` } as CSSProperties}>
          <strong>{labels[active]}</strong>
          <span>{nameA} <b>{tons(a[active] * 1000)}</b></span>
          <span>{nameB} <b>{tons(b[active] * 1000)}</b></span>
        </div>}
      </div>
    </div>
    <div className="gd-chart-axis" aria-hidden="true">{labels.map((label, index) => <span key={`${label}-${index}`}>{label}</span>)}</div>
  </figure>;
}

type MixItem = { label: string; value: number; tone: ChartTone };

function MixChart({ items, totalLabel }: { items: MixItem[]; totalLabel: string }) {
  const maskId = `gd-ring-${useId().replace(/[^a-zA-Z0-9_-]/g, "")}`;
  const [active, setActive] = useState<number | null>(null);
  const total = items.reduce((sum, item) => sum + item.value, 0);
  const mix = items.map(item => total > 0 ? item.value / total * 100 : 0);
  return <div className="gd-device" aria-label={totalLabel}>
    <div className="gd-device-ring">
      <svg viewBox="0 0 124 124" aria-hidden="true">
        <defs>
          <mask id={maskId}>
            <circle className="gd-donut-draw" cx="62" cy="62" r="47" fill="none" stroke="white" strokeWidth="15"
              pathLength="100" strokeDasharray="100 0" transform="rotate(-90 62 62)" />
          </mask>
        </defs>
        <circle cx="62" cy="62" r="47" fill="none" stroke="var(--gd-track)" strokeWidth="14" />
        <g mask={`url(#${maskId})`} transform="rotate(-90 62 62)">
          {mix.map((ratio, index) => <circle key={items[index].label} cx="62" cy="62" r="47" pathLength="100"
            fill="none" strokeWidth="14" data-tone={items[index].tone} className="gd-device-segment"
            data-muted={active !== null && index !== active}
            strokeDasharray={`${Math.max(0, ratio - 1.1)} 100`}
            strokeDashoffset={-mix.slice(0, index).reduce((sum, value) => sum + value, 0)} />)}
        </g>
      </svg>
      <div className="gd-device-total">
        <strong>{active === null ? <Counter value={total} format="tons" /> : tons(items[active].value)}</strong>
        <span>{active === null ? totalLabel : items[active].label}</span>
      </div>
    </div>
    <div className="gd-device-list">
      {items.map((item, index) => (
        <button type="button" key={item.label} aria-pressed={active === index}
          aria-label={`${item.label}, ${nf1.format(mix[index])} %`}
          onClick={() => setActive(active === index ? null : index)}>
          <span><i data-tone={item.tone} aria-hidden="true" />{item.label}</span>
          <span className="gd-mix-track" aria-hidden="true"><i className="gd-fill" data-tone={item.tone} style={{ width: `${mix[index]}%` }} /></span>
          <strong>{Math.round(mix[index])}%</strong>
        </button>
      ))}
    </div>
  </div>;
}

type View = "command" | "trends" | "farms" | "silos" | "operations";

type MetricProps = {
  title: string;
  icon: ReactNode;
  value: number;
  format?: CountFormat;
  change?: string;
  detail?: string;
  tone?: "teal" | "coral";
};

function Metric({ title, icon, value, format, change, detail, tone }: MetricProps) {
  return <article className="gd-metric" data-tone={tone} data-gd-enter>
    <div className="gd-metric-head"><span>{title}</span><span className="gd-metric-icon" aria-hidden="true">{icon}</span></div>
    <strong className="gd-metric-value"><Counter value={value} format={format} /></strong>
    <div className="gd-metric-caption">
      {change && <span className="gd-delta" data-attention={change.startsWith("−")}>
        {change.startsWith("−") ? <ArrowDownRight aria-hidden="true" /> : <ArrowUpRight aria-hidden="true" />}{change}
      </span>}
      <span>{detail ?? "frente al periodo anterior"}</span>
    </div>
  </article>;
}

function Badge({ label, tone }: { label: string; tone: "teal" | "coral" | "ink" }) {
  return <span className="gd-status" data-state={tone}><i aria-hidden="true" />{label}</span>;
}

const badgeTone = (tone: "teal" | "coral" | "ochre" | "ink"): "teal" | "coral" | "ink" => tone === "ochre" ? "ink" : tone;

const NO_ORDERS = "Aún no hay pedidos en este periodo. El panel muestra los que crea el agente desde que existe.";

/** Texto comparable: minúsculas y sin acentos («Lérida» encuentra «Lleida» si se escribe sin tilde). */
const plano = (texto: unknown) => String(texto ?? "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
/** true si todas las palabras buscadas aparecen en alguno de los textos. */
function coincide(query: string, ...textos: unknown[]) {
  const palabras = plano(query).split(/\s+/).filter(Boolean);
  if (!palabras.length) return true;
  const todo = plano(textos.join(" "));
  return palabras.every(p => todo.includes(p));
}

function SearchBox({ value, onChange, placeholder }: { value: string; onChange: (valor: string) => void; placeholder: string }) {
  return <label className="gd-search"><Search aria-hidden="true" />
    <input type="search" placeholder={placeholder} aria-label={placeholder} value={value} onChange={event => onChange(event.target.value)} />
  </label>;
}

function Activity({ rows, now }: { rows: Row[]; now: Date }) {
  const [query, setQuery] = useState("");
  const [tipo, setTipo] = useState("Todos los tipos");
  const show = rows.filter(row => {
    return coincide(query, row.p.pedido_id, row.nombre, row.p.granja, row.p.observaciones, ...row.p.lineas.map(l => `${l.pienso} silo ${l.silo}`))
      && (tipo === "Todos los tipos" || tipoLabel[row.tipo] === tipo);
  });

  return <Panel title="Pedidos recientes" className="gd-activity" action={
    <div className="gd-table-tools">
      <label className="gd-search"><Search aria-hidden="true" /><input type="search" placeholder="Buscar pedido" aria-label="Buscar pedido" value={query} onChange={event => setQuery(event.target.value)} /></label>
      <label className="gd-filter"><Filter aria-hidden="true" /><select aria-label="Filtrar por tipo de granja" value={tipo} onChange={event => setTipo(event.target.value)}>
        {["Todos los tipos", "Engorde", "Madres"].map(item => <option key={item}>{item}</option>)}
      </select></label>
    </div>
  }>
    <div className="gd-table-scroll">
      <table><thead><tr><th scope="col">Pedido</th><th scope="col">Granja</th><th scope="col">Pienso</th><th scope="col">Kilos</th><th scope="col">Cuándo</th></tr></thead>
        <tbody>{show.slice(0, 40).map(row => <tr key={row.p.pedido_id}>
          <td>#{row.p.pedido_id}</td>
          <td>{row.nombre} <Badge label={tipoLabel[row.tipo]} tone={tipoTone[row.tipo]} /></td>
          <td>{[...new Set(row.p.lineas.map(l => l.pienso))].join(", ") || "—"}</td>
          <td>{kg(row.p.kilos_totales)}</td>
          <td>{whenLabel(row.when, now)}</td>
        </tr>)}</tbody>
      </table>
    </div>
    {show.length === 0 && <p className="gd-empty" role="status">{rows.length === 0 ? NO_ORDERS : "Ningún pedido coincide."}</p>}
  </Panel>;
}

function etapaDe(g: Granja) {
  const etapa = g.etapas.find(e => e.etapa === g.etapa_actual);
  if (!etapa) return null;
  const pct = etapa.prevista ? Math.min(100, (etapa.real ?? 0) / etapa.prevista * 100) : null;
  return { etapa: etapa.etapa, pct, real: etapa.real ?? 0, prevista: etapa.prevista };
}

function FarmTable({ granjas }: { granjas: Granja[] }) {
  const [query, setQuery] = useState("");
  const [tipo, setTipo] = useState("Todos los tipos");
  const show = granjas.filter(g =>
    coincide(query, g.granja, g.nombre, g.localidad, ...g.lotes.map(l => `lote ${l.lote}`), ...g.etapas.flatMap(e => e.piensos))
    && (tipo === "Todos los tipos" || (g.tipo === "MADRES" ? "Madres" : "Engorde") === tipo));
  return <Panel title="Granjas vigentes" subtitle="Lotes activos, silos y avance de la etapa actual" className="gd-activity" action={
    <div className="gd-table-tools">
      <label className="gd-search"><Search aria-hidden="true" /><input type="search" placeholder="Buscar granja" aria-label="Buscar granja" value={query} onChange={event => setQuery(event.target.value)} /></label>
      <label className="gd-filter"><Filter aria-hidden="true" /><select aria-label="Filtrar granjas por tipo" value={tipo} onChange={event => setTipo(event.target.value)}>
        {["Todos los tipos", "Engorde", "Madres"].map(item => <option key={item}>{item}</option>)}
      </select></label>
    </div>
  }>
    <div className="gd-table-scroll">
      <table><thead><tr><th scope="col">Granja</th><th scope="col">Lotes activos</th><th scope="col">Silos</th><th scope="col">Etapa actual</th></tr></thead>
        <tbody>{show.map(g => {
          const etapa = etapaDe(g);
          const tone = g.tipo === "MADRES" ? "coral" : "teal";
          return <tr key={g.granja}>
            <td>{g.granja} <GranjaLink granja={g.granja}>{g.nombre}</GranjaLink> <Badge label={g.tipo === "MADRES" ? "Madres" : "Engorde"} tone={tone} /><br /><small>{g.localidad}</small></td>
            <td>{g.lotes.length === 0 ? "Ninguno" : g.lotes.map(l => `${l.lote} · ${l.animales != null ? nf.format(l.animales) : "?"} animales`).join(", ")}</td>
            <td>{g.silos.length} · {kg(g.silos.reduce((t, s) => t + s.capacidad, 0))}</td>
            <td>{etapa ? <span className="gd-etapa">
              <span>Etapa {etapa.etapa}{etapa.pct != null && ` · ${Math.round(etapa.pct)} %`}</span>
              {etapa.pct != null && <span className="gd-capacity-track" role="meter" aria-label={`Avance de la etapa ${etapa.etapa} de ${g.nombre}`}
                aria-valuenow={Math.round(etapa.pct)} aria-valuemin={0} aria-valuemax={100}><span className="gd-fill" style={{ width: `${etapa.pct}%` }} /></span>}
              {etapa.prevista != null && <small>{kg(etapa.real)} de {kg(etapa.prevista)} previstos</small>}
            </span> : g.tipo === "MADRES" ? "Programa por silo" : "—"}</td>
          </tr>;
        })}</tbody>
      </table>
    </div>
    {show.length === 0 && <p className="gd-empty" role="status">{granjas.length === 0 ? "No hay datos de granjas todavía." : "Ninguna granja coincide."}</p>}
  </Panel>;
}


/* ---------- Informe del día, alertas y estado de cada granja ---------- */

const pctFmt = (valor: number) => `${valor.toLocaleString("es-ES", { maximumFractionDigits: 1 })} %`;
const nivelLabel: Record<string, string> = { critico: "Crítico", revisar: "Revisar", puede_avanzar: "Puede avanzar", bloqueada: "Sin lote", al_dia: "Al día" };
const nivelTone = (nivel: string): "teal" | "coral" | "ink" => nivel === "critico" ? "coral" : nivel === "al_dia" || nivel === "puede_avanzar" ? "teal" : "ink";

type Alerta = { id: string; tone: "teal" | "coral" | "ink"; texto: string };

function alertasDe(data: DashboardData): Alerta[] {
  const alertas: Alerta[] = [];
  (data.sanidad ?? []).forEach(g => {
    if (g.alerta) alertas.push({ id: `b-${g.granja}`, tone: "coral", texto: `${g.nombre}: bajas altas (${pctFmt(g.bajas_pct ?? 0)})` });
    if (g.incidencias.length) alertas.push({ id: `i-${g.granja}`, tone: "coral", texto: `${g.nombre}: ${g.incidencias.length} incidencia${g.incidencias.length > 1 ? "s" : ""} sanitaria${g.incidencias.length > 1 ? "s" : ""}` });
  });
  (data.tiempo ?? []).forEach(g => {
    g.alertas.filter(a => a.cuando === "hoy" || a.cuando === "mañana").slice(0, 1).forEach(a => alertas.push({
      id: `t-${g.granja}`, tone: a.tipo === "frio" ? "ink" : "coral",
      texto: `${g.nombre}: ${a.tipo === "calor" ? `calor ${a.nivel}` : a.tipo === "helada" ? "helada" : "frío"} ${a.cuando} (${Math.round(a.tipo === "calor" ? a.tmax : a.tmin)} °C)`,
    }));
  });
  (data.recomendaciones ?? []).filter(h => h.nivel === "critico").forEach(h =>
    alertas.push({ id: `r-${h.granja}`, tone: "coral", texto: `${h.nombre}: ${h.motivos[0] ?? "crítico"}` }));
  // Silos: una sola alerta con el total, el detalle está en la vista «Silos».
  const criticos = (data.silos ?? []).flatMap(g => g.silos.filter(x => x.estado === "critico").map(() => g.nombre));
  if (criticos.length) {
    const granjasCrit = [...new Set(criticos)];
    alertas.push({ id: "silos", tone: "coral", texto: `${criticos.length} silo${criticos.length > 1 ? "s" : ""} se vacía${criticos.length > 1 ? "n" : ""} en 2 días o menos (${granjasCrit.slice(0, 3).join(", ")}${granjasCrit.length > 3 ? "…" : ""})` });
  }
  (data.programados ?? []).filter(p => p.estado === "fallido").forEach(p =>
    alertas.push({ id: `p-${p.id}`, tone: "coral", texto: `Programado n.º ${p.id} no creado` }));
  return alertas;
}

function InformePanel({ data }: { data: DashboardData }) {
  const alertas = alertasDe(data);
  const texto = (data.informe ?? "").replace(/^Informe de las granjas\.\s*/, "");
  return <Panel title="Informe del día" subtitle="Lo mismo que responde el reloj a «hazme un informe de las granjas»" className="gd-informe"
    action={<span className="gd-unit">{alertas.length ? `${alertas.length} alerta${alertas.length > 1 ? "s" : ""}` : "sin alertas"}</span>}>
    <p className="gd-informe-text">{texto || "Preparando el informe…"}</p>
    {alertas.length > 0 && <div className="gd-alertas" aria-label="Alertas">
      {alertas.map(a => <Badge key={a.id} label={a.texto} tone={a.tone} />)}
    </div>}
  </Panel>;
}

function TiempoCelda({ t }: { t?: TiempoGranja }) {
  if (!t || t.prevision.length === 0) return <>—</>;
  const dias = ["hoy", "mañana", "pasado"];
  return <span className="gd-tiempo">{t.prevision.slice(0, 3).map((d, i) => {
    const alerta = t.alertas.find(a => a.fecha === d.fecha);
    const icono = alerta?.tipo === "calor" ? <ThermometerSun aria-hidden="true" /> : alerta ? <Snowflake aria-hidden="true" /> : null;
    return <span key={d.fecha} data-alerta={alerta ? alerta.tipo : undefined} title={alerta ? `${alerta.tipo} ${alerta.nivel}` : "sin riesgo"}>
      {icono}<small>{dias[i]}</small> {Math.round(d.tmin)}–{Math.round(d.tmax)} °C</span>;
  })}</span>;
}

/** Quién ha fichado entrada en el fichador maestro (réplica simulada de Tempo). */
function Personal({ gente }: { gente: Presente[] }) {
  if (gente.length === 0) return <small>Nadie fichado</small>;
  return <span className="gd-personal">
    <strong>{gente.length} {gente.length === 1 ? "persona" : "personas"}</strong>
    {gente.map(p => <small key={p.id} title={p.puesto}>{p.nombre} · {p.puesto.split(" (")[0].toLowerCase()} · desde {p.desde.slice(11, 16)}</small>)}
  </span>;
}

function EstadoGranjas({ data }: { data: DashboardData }) {
  const [query, setQuery] = useState("");
  const granjas = data.granjas.filter(g => coincide(query,
    g.granja, g.nombre, g.localidad,
    ...(data.sanidad?.find(x => x.granja === g.granja)?.incidencias ?? []).map(i => `${i.descripcion} ${i.sospecha}`),
    ...(data.presentes ?? []).filter(p => p.granja === g.granja).map(p => `${p.nombre} ${p.puesto}`),
    ...(data.recomendaciones?.find(x => x.granja === g.granja)?.acciones ?? []),
    nivelLabel[data.recomendaciones?.find(x => x.granja === g.granja)?.nivel ?? ""] ?? ""));
  return <Panel title="Salud, tiempo, consumo y personal" subtitle="Libro sanitario, previsión real de Open-Meteo, consumo por animal, quién ha fichado (Tempo, datos simulados) y recomendación de hoy" className="gd-activity"
    action={<div className="gd-table-tools"><SearchBox value={query} onChange={setQuery} placeholder="Buscar granja o persona" /></div>}>
    <div className="gd-table-scroll">
      <table><thead><tr><th scope="col">Granja</th><th scope="col">Salud</th><th scope="col">Tiempo (3 días)</th><th scope="col">Consumo</th><th scope="col">Personal</th><th scope="col">Hoy</th></tr></thead>
        <tbody>{granjas.map(g => {
          const san = data.sanidad?.find(x => x.granja === g.granja);
          const tie = data.tiempo?.find(x => x.granja === g.granja);
          const con = data.consumo?.find(x => x.granja === g.granja);
          const rec = data.recomendaciones?.find(x => x.granja === g.granja);
          return <tr key={g.granja}>
            <td><GranjaLink granja={g.granja}>{g.nombre}</GranjaLink><br /><small>{g.localidad}</small></td>
            <td>{!san ? "—" : <>
              {san.incidencias.length ? <Badge label={`${san.incidencias.length} incidencia${san.incidencias.length > 1 ? "s" : ""}`} tone="coral" /> : <Badge label="Sin incidencias" tone="teal" />}
              {san.lote && <><br /><small>{san.bajas ?? 0} bajas · {pctFmt(san.bajas_pct ?? 0)}{san.alerta ? " · alta" : ""}</small></>}
            </>}</td>
            <td><TiempoCelda t={tie} /></td>
            <td>{con?.kg_animal != null ? <>
              {con.kg_animal.toLocaleString("es-ES", { maximumFractionDigits: 1 })} kg/animal
              <br /><small>etapa {con.etapa}: ~{con.dias_etapa} días{con.pienso_siguiente ? ` → ${con.pienso_siguiente}` : ""}</small>
            </> : con?.vivos != null ? <><small>{nf.format(con.vivos)} {con.tipo === "MADRES" ? "madres" : "animales"}</small></> : "—"}</td>
            <td><Personal gente={(data.presentes ?? []).filter(p => p.granja === g.granja)} /></td>
            <td>{rec ? <><Badge label={nivelLabel[rec.nivel] ?? rec.nivel} tone={nivelTone(rec.nivel)} />
              {rec.acciones[0] && <><br /><small>{rec.acciones[0]}</small></>}</> : "—"}</td>
          </tr>;
        })}</tbody>
      </table>
    </div>
    {granjas.length === 0 && <p className="gd-empty" role="status">{data.granjas.length === 0 ? "No hay datos de granjas todavía." : "Ninguna granja coincide con la búsqueda."}</p>}
  </Panel>;
}


/* ---------- Silos: nivel, previsión y espacio libre ---------- */

const fechaCorta = (iso: string) => { const d = parseDate(iso.length === 10 ? `${iso}T12:00:00` : iso.replace(" ", "T")); return d ? dayFmt.format(d) : iso; };
const estadoSilo: Record<string, { label: string; tone: "teal" | "coral" | "ink" }> = {
  ok: { label: "Bien", tone: "teal" }, revisar: { label: "Revisar", tone: "ink" }, critico: { label: "Crítico", tone: "coral" },
};

/** «hoy (28 nov)», «mañana (29 nov)» o «en 6 días (4 dic)», según la fecha de vaciado. */
function cuandoSeVacia(x: PlanSilo, now: Date) {
  if (!x.fecha_vacio) return x.dias_hasta_vacio == null ? "" : `en ${Math.round(x.dias_hasta_vacio)} días`;
  const fecha = parseDate(`${x.fecha_vacio}T12:00:00`);
  if (!fecha) return x.fecha_vacio;
  const dias = Math.round((startOfDay(fecha).getTime() - startOfDay(now).getTime()) / 86_400_000);
  const cuando = dias <= 0 ? "hoy" : dias === 1 ? "mañana" : `en ${dias} días`;
  return `${cuando} (${dayFmt.format(fecha)})`;
}

function Proyeccion({ s }: { s: PlanSilo }) {
  const w = 150, h = 34, pts = s.proyeccion;
  if (pts.length < 2) return null;
  const x = (i: number) => (i / (pts.length - 1)) * w;
  const y = (kg: number) => h - (kg / Math.max(1, s.capacidad)) * (h - 2) - 1;
  const linea = pts.map((p, i) => `${i ? "L" : "M"}${x(i).toFixed(1)} ${y(p.kg).toFixed(1)}`).join(" ");
  return <svg className="gd-proyeccion" viewBox={`0 0 ${w} ${h}`} role="img"
    aria-label={`Proyección de ${pts.length - 1} días del silo ${s.silo}: de ${kg(pts[0].kg)} a ${kg(pts[pts.length - 1].kg)}`}>
    <line x1="0" x2={w} y1={y(s.capacidad * 0.2)} y2={y(s.capacidad * 0.2)} className="gd-proyeccion-umbral" />
    <path d={`${linea} L${w} ${h} L0 ${h} Z`} className="gd-proyeccion-area" data-estado={s.estado} />
    <path d={linea} className="gd-proyeccion-linea" data-estado={s.estado} />
  </svg>;
}

function SilosView({ data, now }: { data: DashboardData; now: Date }) {
  const [granja, setGranja] = useState("Todas las granjas");
  const [soloAlertas, setSoloAlertas] = useState(false);
  const [query, setQuery] = useState("");
  const planes = data.silos ?? [];
  const todos = planes.flatMap(g => g.silos);
  const kgTotal = todos.reduce((t, x) => t + x.kg, 0);
  const capTotal = todos.reduce((t, x) => t + x.capacidad, 0);
  const pronto = todos.filter(x => x.estado !== "ok").length;
  const libre7 = todos.reduce((t, x) => t + (x.libre_en["7"] ?? x.libre), 0);
  const visibles = planes
    .filter(g => granja === "Todas las granjas" || g.nombre === granja)
    .map(g => ({ ...g, silos: g.silos.filter(x => (!soloAlertas || x.estado !== "ok")
      && coincide(query, g.nombre, g.localidad, `silo ${x.silo}`, x.pienso, estadoSilo[x.estado]?.label)) }))
    .filter(g => g.silos.length > 0);
  return <div className="gd-analytics">
    <div className="gd-metric-grid">
      <Metric title="Pienso en silos" icon={<Warehouse />} value={kgTotal} format="tons" tone="teal" detail={`de ${kg(capTotal)} de capacidad`} />
      <Metric title="Llenado medio" icon={<ShieldCheck />} value={capTotal ? kgTotal / capTotal * 100 : 0} format="percent" detail={`${todos.length} silos`} />
      <Metric title="Se vacían pronto" icon={<TriangleAlert />} value={pronto} detail="en 5 días o menos, sin entrega" />
      <Metric title="Espacio libre en 7 días" icon={<CalendarClock />} value={libre7} format="tons" detail="previsto, contando entregas" />
    </div>
    <Panel title="Planificación por silo" subtitle="Nivel actual, cuándo se vacía a este ritmo, espacio libre previsto y qué pedir. Estimación con stock simulado: Brain no da el nivel real."
      className="gd-activity" action={<div className="gd-table-tools">
        <SearchBox value={query} onChange={setQuery} placeholder="Buscar granja, silo o pienso" />
        <label className="gd-filter"><Filter aria-hidden="true" /><select aria-label="Filtrar por granja" value={granja} onChange={e => setGranja(e.target.value)}>
          {["Todas las granjas", ...planes.map(g => g.nombre)].map(n => <option key={n}>{n}</option>)}
        </select></label>
        <label className="gd-filter gd-check"><input type="checkbox" checked={soloAlertas} onChange={e => setSoloAlertas(e.target.checked)} /> Solo los que piden atención</label>
      </div>}>
      <div className="gd-table-scroll">
        <table><thead><tr><th scope="col">Silo</th><th scope="col">Nivel</th><th scope="col">Se vacía</th><th scope="col">Espacio libre</th><th scope="col">Próximos 14 días</th><th scope="col">Plan</th></tr></thead>
          <tbody>{visibles.flatMap(g => g.silos.map((x, i) => <tr key={`${g.granja}-${x.silo}`} data-primera={i === 0 ? "si" : undefined}>
            <td>{i === 0 && <><GranjaLink granja={g.granja}><strong>{g.nombre}</strong></GranjaLink><br /></>}Silo {x.silo}{x.pienso && <small> · {x.pienso}</small>}</td>
            <td><span className="gd-etapa">
              <span>{kg(x.kg)} <small>/ {kg(x.capacidad)}</small></span>
              <span className="gd-capacity-track" role="meter" aria-label={`Nivel del silo ${x.silo} de ${g.nombre}`} aria-valuenow={Math.round(x.pct)} aria-valuemin={0} aria-valuemax={100}>
                <span className="gd-fill" data-estado={x.estado} style={{ width: `${Math.min(100, x.pct)}%` }} /></span>
              <small>{Math.round(x.pct)} % · {kg(x.consumo_dia)}/día</small>
            </span></td>
            <td>{x.dias_hasta_vacio == null ? "—" : <>
              <Badge label={estadoSilo[x.estado].label} tone={estadoSilo[x.estado].tone} />
              <br /><small>{cuandoSeVacia(x, now)}</small>
            </>}</td>
            <td>{kg(x.libre)} ahora<br /><small>{kg(x.libre_en["3"] ?? 0)} en 3 días · {kg(x.libre_en["7"] ?? 0)} en 7</small></td>
            <td><Proyeccion s={x} /></td>
            <td>{x.entregas.length > 0
              ? x.entregas.map(e => <span key={`${e.programado}-${e.fecha}`} className="gd-plan">Entrega programada n.º {e.programado}: {kg(e.kilos)} el {fechaCorta(e.fecha)}</span>)
              : x.sugerencia
                ? <span className="gd-plan" data-sugerencia="si">Pedir {kg(x.sugerencia.kilos)}{x.sugerencia.pienso ? ` de ${x.sugerencia.pienso}` : ""} antes del {fechaCorta(x.sugerencia.antes_de)}</span>
                : <small>Sin necesidad de pedir</small>}</td>
          </tr>))}</tbody>
        </table>
      </div>
      {visibles.length === 0 && <p className="gd-empty" role="status">{planes.length === 0 ? "Cargando la planificación de silos…" : "Ningún silo pide atención."}</p>}
      <p className="gd-nota">Actualizado {timeFmt.format(now)}. El nivel de los silos es simulado: baja cada día según los animales y sube con cada pedido creado.</p>
    </Panel>
  </div>;
}

function CommandView({ model, data, work, now, open }: { model: Model; data: DashboardData; work: WorkItem[]; now: Date; open: (view: View) => void }) {
  const next = work.find(item => item.status === "Recordatorios");
  const streams = [
    { label: "Engorde", text: kg(model.porTipo.ENGORDE) },
    { label: "Madres", text: kg(model.porTipo.MADRES) },
    { label: "Pedidos", text: nf.format(model.pedidos) },
  ];
  return <div className="gd-analytics">
    <InformePanel data={data} />
    <div className="gd-command-grid">
    <Panel title="Kilos pedidos" className="gd-balance" action={<span className="gd-unit">kg</span>}>
      <div className="gd-balance-number"><Counter value={model.kilos} format="kg" /></div>
      <div className="gd-balance-change">
        {model.change && <span className="gd-delta" data-attention={model.change.startsWith("−")}>
          {model.change.startsWith("−") ? <ArrowDownRight aria-hidden="true" /> : <ArrowUpRight aria-hidden="true" />}{model.change}</span>}
        <span>{model.change ? "frente al periodo anterior" : "sin pedidos en el periodo anterior"}</span>
      </div>
      <div className="gd-balance-actions">
        <button type="button" className="gd-primary" onClick={() => open("trends")}>Ver tendencias <ArrowUpRight aria-hidden="true" /></button>
        <button type="button" className="gd-secondary" onClick={() => open("farms")}>Ver granjas <ArrowRight aria-hidden="true" /></button>
      </div>
      <div className="gd-streams" aria-label="Kilos por tipo de granja">{streams.map(item => (
        <div key={item.label}><span>{item.label}</span><strong>{item.text}</strong></div>
      ))}</div>
    </Panel>
    <div className="gd-summary">
      <Metric title="Pedidos creados" icon={<Wheat />} value={model.pedidos} change={model.change} tone="teal" detail="en el periodo" />
      <Metric title="Granjas vigentes" icon={<Sprout />} value={model.vigentes} detail={`${model.lotesActivos} lotes activos`} />
      <Metric title="Animales en lotes" icon={<PiggyBank />} value={model.animales} detail="en lotes activos" />
      <Metric title="Recordatorios" icon={<Clock3 />} value={data.recordatorios.length} detail="pendientes en el reloj" />
    </div>
    <Panel title="Pedidos por día" subtitle="Kilos de engorde y de madres · últimos 7 días" className="gd-command-chart">
      <StackChart items={model.daily} labels={["Engorde", "Madres"]} tones={["teal", "coral"]} format={kg} title="Kilos pedidos por día" />
    </Panel>
    <div className="gd-command-side">
      <Panel title="Pedido frente a capacidad" subtitle="Referencia: capacidad total de los silos" className="gd-capacity">
        <div className="gd-capacity-track" role="meter" aria-label="Kilos pedidos frente a la capacidad total de silos"
          aria-valuenow={Math.round(model.kilos)} aria-valuemin={0} aria-valuemax={Math.max(1, model.capacidad)}>
          <span className="gd-fill" style={{ width: `${Math.min(100, model.kilos / Math.max(1, model.capacidad) * 100)}%` }} />
        </div>
        <div className="gd-capacity-label"><span><strong>{kg(model.kilos)}</strong> pedidos</span><span>{kg(model.capacidad)} en {model.silos} silos</span></div>
      </Panel>
      <Panel title="Próximo recordatorio" subtitle="La alarma que sonará en el reloj" className="gd-approvals">
        <div className="gd-approval-content"><span className="gd-list-icon"><Clock3 aria-hidden="true" /></span>
          <div><strong>{next ? next.name : "Ninguno pendiente"}</strong><small>{next ? `${next.timestamp} · ${next.description.split(" con ")[1]?.replace(".", "") ?? ""}` : "Se crean hablando con el reloj"}</small></div>
          <button type="button" className="gd-icon-button" aria-label="Abrir recordatorios y avisos" onClick={() => open("operations")}><ArrowUpRight aria-hidden="true" /></button></div>
      </Panel>
    </div>
    <Activity rows={model.rows} now={now} />
    </div>
  </div>;
}

function TrendsView({ model, download }: { model: Model; download: () => void }) {
  const mix: MixItem[] = [
    { label: "Engorde", value: model.porTipo.ENGORDE, tone: "teal" },
    { label: "Madres", value: model.porTipo.MADRES, tone: "coral" },
    ...(model.porTipo.OTRAS > 0 ? [{ label: "Otras", value: model.porTipo.OTRAS, tone: "ink" as const }] : []),
  ];
  return <div className="gd-analytics">
    <div className="gd-metric-grid">
      <Metric title="Kilos pedidos" icon={<Wheat />} value={model.kilos} format="tons" change={model.change} tone="teal" />
      <Metric title="Pedidos" icon={<ListChecks />} value={model.pedidos} detail="en el periodo" />
      <Metric title="Kilos por pedido" icon={<CircleDollarSign />} value={model.kilosMedios} format="tons" detail="media" />
      <Metric title="Pedido mayor" icon={<TrendingUp />} value={model.mayor} format="tons" detail="del periodo" />
    </div>
    <div className="gd-analytics-grid">
      <Panel title="Kilos pedidos por tipo" subtitle="Engorde frente a madres en el periodo seleccionado"
        action={<Legend entries={[{ label: "Engorde", tone: "teal" }, { label: "Madres", tone: "coral" }]} />}>
        <LineChart labels={model.axis} a={model.engorde} b={model.madres} nameA="Engorde" nameB="Madres" title="Toneladas pedidas por tipo de granja" />
        {model.pedidos === 0 && <p className="gd-empty" role="status">{NO_ORDERS}</p>}
      </Panel>
      <Panel title="Reparto por tipo" className="gd-device-panel">
        <MixChart items={mix} totalLabel="Pedido" />
      </Panel>
    </div>
    <Panel title="Informe del periodo" className="gd-statement">
      <div className="gd-approval-content"><span className="gd-list-icon"><Sheet aria-hidden="true" /></span>
        <div><strong>Pedidos del periodo en CSV</strong><small>{model.pedidos} pedidos · {kg(model.kilos)}</small></div>
        <button type="button" className="gd-icon-button" aria-label="Descargar pedidos en CSV" onClick={download}><Download aria-hidden="true" /></button>
      </div>
    </Panel>
  </div>;
}

function FarmsView({ model, data }: { model: Model; data: DashboardData }) {
  const mix: MixItem[] = [
    { label: "Engorde", value: model.capacidadPorTipo.ENGORDE, tone: "teal" },
    { label: "Madres", value: model.capacidadPorTipo.MADRES, tone: "coral" },
  ];
  return <div className="gd-analytics">
    <div className="gd-metric-grid">
      <Metric title="Granjas vigentes" icon={<Sprout />} value={model.vigentes} tone="teal" detail={`${model.lotesActivos} lotes activos`} />
      <Metric title="Animales" icon={<PiggyBank />} value={model.animales} detail="en lotes activos" />
      <Metric title="Silos" icon={<Warehouse />} value={model.silos} detail="en todas las granjas" />
      <Metric title="Capacidad" icon={<ShieldCheck />} value={model.capacidad} format="tons" detail="suma de los silos" />
    </div>
    <div className="gd-analytics-grid">
      <Panel title="Kilos pedidos por granja" subtitle="Total del periodo seleccionado">
        <StackChart items={model.porGranja} labels={["Engorde", "Madres"]} tones={["teal", "coral"]} format={kg} title="Kilos pedidos por granja" />
      </Panel>
      <Panel title="Capacidad de silos" className="gd-device-panel">
        <MixChart items={mix} totalLabel="Capacidad" />
      </Panel>
    </div>
    <EstadoGranjas data={data} />
    <FarmTable granjas={data.granjas} />
  </div>;
}

function MensajesPanel({ data }: { data: DashboardData }) {
  const [query, setQuery] = useState("");
  const nombre = (codigo: string | null) => codigo ? data.granjas.find(g => g.granja === codigo)?.nombre ?? codigo : "—";
  const todos = data.mensajes ?? [];
  const lista = todos.filter(m => coincide(query, m.destinatario, m.texto, nombre(m.granja), m.estado));
  return <Panel title="Mensajes al personal" subtitle="Enviados por voz desde el reloj. Se entregan al momento si la persona ha fichado, o cuando fiche la entrada. Mensajería simulada." className="gd-activity"
    action={<div className="gd-table-tools"><SearchBox value={query} onChange={setQuery} placeholder="Buscar persona o mensaje" /></div>}>
    <div className="gd-table-scroll">
      <table><thead><tr><th scope="col">Enviado</th><th scope="col">Para</th><th scope="col">Granja</th><th scope="col">Mensaje</th><th scope="col">Estado</th></tr></thead>
        <tbody>{lista.map(m => <tr key={m.id}>
          <td>{m.creado.slice(11, 16)}<br /><small>{m.creado.slice(8, 10)}/{m.creado.slice(5, 7)}</small></td>
          <td>{m.destinatario}</td>
          <td>{nombre(m.granja)}</td>
          <td className="gd-mensaje-texto">«{m.texto}»</td>
          <td>{m.estado === "entregado"
            ? <><Badge label="Entregado" tone="teal" /><br /><small>{m.entregado?.slice(11, 16)}{m.via === "al fichar" ? " · al fichar" : ""}</small></>
            : <><Badge label="Pendiente" tone="ink" /><br /><small>se entrega al fichar</small></>}</td>
        </tr>)}</tbody>
      </table>
    </div>
    {lista.length === 0 && todos.length > 0 && <p className="gd-empty" role="status">Ningún mensaje coincide con la búsqueda.</p>}
    {todos.length === 0 && <p className="gd-empty" role="status">Aún no se ha enviado ningún mensaje. Prueba con el reloj: «Dile a Marta Ribes que revise el silo 2».</p>}
  </Panel>;
}

function OperationsView({ work, inspect, data }: { work: WorkItem[]; inspect: (item: WorkItem) => void; data: DashboardData }) {
  const [filter, setFilter] = useState<WorkStatus | "Todas las columnas">("Todas las columnas");
  const [query, setQuery] = useState("");
  const count = (status: WorkStatus) => work.filter(item => item.status === status).length;
  const lanes = filter === "Todas las columnas" ? workStatuses : [filter];
  return <div className="gd-analytics">
    <div className="gd-metric-grid">
      <Metric title="Recordatorios" icon={<Clock3 />} value={count("Recordatorios")} tone="teal" detail="pendientes en el reloj" />
      <Metric title="Cambios de etapa" icon={<ListChecks />} value={count("Cambio de etapa")} detail="granjas listas para avanzar" />
      <Metric title="Avisos" icon={<TriangleAlert />} value={count("Avisos")} detail="lotes y datos por revisar" />
      <Metric title="Pedidos recientes" icon={<Zap />} value={count("Pedidos recientes")} detail="últimos creados" />
    </div>
    <Panel title="Panel de trabajo" subtitle="Alarmas programadas, pedidos recientes y granjas que piden atención."
      className="gd-board" action={<div className="gd-table-tools">
        <SearchBox value={query} onChange={setQuery} placeholder="Buscar en avisos" />
        <label className="gd-filter"><Filter aria-hidden="true" />
        <select aria-label="Filtrar columnas" value={filter} onChange={event => setFilter(event.target.value as WorkStatus | "Todas las columnas")}>
          {["Todas las columnas", ...workStatuses].map(status => <option key={status}>{status}</option>)}
        </select></label></div>}>
      <div className="gd-lanes" data-filtered={filter !== "Todas las columnas"}>
        {lanes.map(lane => {
          const items = work.filter(item => item.status === lane && coincide(query, item.name, item.description, item.owner, item.tool));
          return <section className="gd-lane" key={lane} aria-label={lane}>
            <header><i data-tone={statusStyle[lane].tone} aria-hidden="true">{statusStyle[lane].icon}</i><h3>{lane}</h3><span>{items.length}</span></header>
            {items.map(item => <button className="gd-work-item" type="button" onClick={() => inspect(item)} key={item.id}>
              <span className="gd-work-titlerow"><strong>{item.name}</strong><Ellipsis aria-hidden="true" /></span>
              <span className="gd-work-detail">{item.description}</span>
              <span className="gd-work-meta"><span>{item.tool}</span><span>{item.timestamp}</span></span>
            </button>)}
            {items.length === 0 && <p className="gd-empty">Nada pendiente.</p>}
          </section>;
        })}
      </div>
    </Panel>
    <MensajesPanel data={data} />
  </div>;
}

gsap.registerPlugin(useGSAP);

const views = [
  { id: "command", label: "Resumen", short: "Resumen", icon: LayoutDashboard, description: "Informe del día, kilos pedidos, recordatorios y lo que necesita atención.", prompt: "Enséñame lo que necesita atención." },
  { id: "trends", label: "Tendencias", short: "Tendencias", icon: TrendingUp, description: "Cuántos kilos se piden y de qué tipo de granja.", prompt: "¿Cómo van los pedidos este mes?" },
  { id: "farms", label: "Granjas", short: "Granjas", icon: Sprout, description: "Lotes, silos y etapa de cada granja vigente.", prompt: "¿En qué etapa va cada granja?" },
  { id: "silos", label: "Silos", short: "Silos", icon: Warehouse, description: "Nivel de cada silo, cuándo se vacía, espacio libre previsto y qué pedir.", prompt: "¿Qué silos se quedan sin pienso?" },
  { id: "operations", label: "Recordatorios y avisos", short: "Avisos", icon: BriefcaseBusiness, description: "Alarmas del reloj, pedidos recientes y granjas que piden atención.", prompt: "¿Qué alarmas están programadas?" },
] as const;

const routeOrder: View[] = views.map(view => view.id);

function routeFromHash(): View {
  if (typeof location === "undefined") return "command";
  const id = location.hash.slice(1);
  return routeOrder.find(view => view === id) ?? "command";
}

function saveCsv(filename: string, rows: (string | number)[][]) {
  const csv = rows.map(row => row.map(cell => `"${String(cell).replaceAll('"', '""')}"`).join(",")).join("\r\n");
  const url = URL.createObjectURL(new Blob(["﻿" + csv], { type: "text/csv;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 0);
}

function QuickActions({ workspaceName, select, close }: { workspaceName: string; select: (view: View) => void; close: () => void }) {
  const [query, setQuery] = useState("");
  const terms = query.toLowerCase().trim().split(/\s+/).filter(Boolean);
  const results = views.filter(view => terms.every(term =>
    `${view.label} ${view.description} ${view.prompt}`.toLowerCase().includes(term)));
  return <Dialog title={"Buscar en " + workspaceName} close={close}>
    <label className="gd-search gd-command-input"><Search aria-hidden="true" />
      <input type="search" aria-label="Buscar una vista" placeholder="Busca una vista o un informe" value={query} onChange={event => setQuery(event.target.value)} />
    </label>
    <div className="gd-quick-list">
      {results.map(({ label, id, description, icon: Icon }) => <button key={id} type="button" onClick={() => { close(); select(id); }}>
        <Icon aria-hidden="true" /><div><strong>{label}</strong><small>{description}</small></div><ChevronRight aria-hidden="true" />
      </button>)}
      {results.length === 0 && <p className="gd-empty" role="status">No hay vistas que coincidan.</p>}
    </div>
  </Dialog>;
}

type Modal = "search" | "notifications" | { itemId: string } | null;

function GlassyDashboard({
  data,
  loading = false,
  error = null,
  onRefresh,
  workspaceName = "VALL COMPANYS",
  panelFrost = 12,
  initialTheme = "light",
}: GlassyDashboardProps) {
  const [view, setView] = useState<View>(routeFromHash);
  const [active, setActive] = useState(view);
  const [period, setPeriod] = useState<PeriodId>("30");
  const [theme, setTheme] = useState(initialTheme);
  useEffect(() => setTheme(initialTheme), [initialTheme]);
  const [modal, setModal] = useState<Modal>(null);
  const [readNotices, setReadNotices] = useState(false);
  // Granja elegida en el buscador o en una recomendación: todas las vistas se filtran a ella.
  const [foco, setFoco] = useState<string | null>(null);
  const full = data;
  data = foco ? filtrarPorGranja(full, foco) : full;
  const root = useRef<HTMLDivElement>(null);
  const scrollArea = useRef<HTMLDivElement>(null);
  const content = useRef<HTMLDivElement>(null);
  const pending = useRef<View>(view);
  const exit = useRef<gsap.core.Tween | null>(null);
  const reduced = useNavigationReducedMotion(true);
  const { contextSafe } = useGSAP({ scope: root });

  const now = data.actualizado ?? new Date();
  const days = periods.find(item => item.id === period)!.days;
  const model = buildModel(data, days, now);
  const work = buildWork(data, now);
  const signature = `${foco}:${data.pedidos.length}:${model.kilos}:${data.recordatorios.length}:${data.granjas.length}:${work.length}`;

  const changeView = contextSafe((next: View) => {
    if (pending.current === next) return;
    pending.current = next;
    setActive(next);
    exit.current?.kill();
    if (reduced || !content.current) {
      setView(next);
      return;
    }
    if (next === view) {
      exit.current = gsap.to(content.current, { opacity: 1, filter: "blur(0px)", duration: .18, clearProps: "opacity,filter" });
      return;
    }
    exit.current = gsap.to(content.current, { opacity: 0, filter: "blur(8px)", duration: .14, ease: "power1.in", onComplete: () => setView(next) });
  });

  function selectView(next: View) {
    if (location.hash !== `#${next}`) history.pushState(null, "", `#${next}`);
    changeView(next);
  }

  useEffect(() => {
    const restore = () => changeView(routeFromHash());
    addEventListener("popstate", restore);
    addEventListener("hashchange", restore);
    return () => {
      removeEventListener("popstate", restore);
      removeEventListener("hashchange", restore);
    };
  }, [changeView]);

  useEffect(() => {
    scrollArea.current?.scrollTo({ top: 0 });
    if (root.current && root.current.getBoundingClientRect().top < -20) root.current.scrollIntoView({ block: "start" });
  }, [view]);

  useGSAP(() => {
    const layer = content.current;
    if (!layer) return;
    const counts = layer.querySelectorAll<HTMLElement>("[data-gd-count]");
    gsap.set(layer, { clearProps: "opacity,filter" });
    if (reduced) {
      counts.forEach(el => { el.textContent = formatCount[el.dataset.format as CountFormat](Number(el.dataset.gdCount)); });
      return;
    }
    const animate = gsap.timeline({ defaults: { ease: "power3.out" } });
    animate.fromTo(layer, { opacity: .55, filter: "blur(5px)" }, { opacity: 1, filter: "blur(0px)", clearProps: "opacity,filter", duration: .32 }, 0);
    animate.from("[data-gd-enter]", { y: 18, opacity: 0, stagger: .045, duration: .50, clearProps: "transform,opacity" }, .035);
    const bars = layer.querySelectorAll(".gd-stack-bar");
    const line = layer.querySelector(".gd-line-reveal");
    const ring = layer.querySelector(".gd-donut-draw");
    const meters = layer.querySelectorAll(".gd-fill");
    if (bars.length) animate.from(bars, { scaleY: 0, stagger: .034, duration: .46, clearProps: "transform" }, .17);
    if (line) animate.fromTo(line, { clipPath: "inset(0 100% 0 0)" }, { clipPath: "inset(0 0% 0 0)", duration: .74, clearProps: "clipPath" }, .14);
    if (ring) animate.fromTo(ring, { attr: { "stroke-dasharray": "0 100" } },
      { attr: { "stroke-dasharray": "100 0" }, duration: .76 }, .16);
    if (meters.length) animate.from(meters, { scaleX: 0, duration: .58, stagger: .045, clearProps: "transform" }, .18);
    counts.forEach((el, index) => {
      const value = Number(el.dataset.gdCount);
      const format = formatCount[el.dataset.format as CountFormat];
      const counter = { value: 0 };
      animate.to(counter, { value, duration: .75, onUpdate: () => { el.textContent = format(counter.value); } }, .09 + index * .02);
    });
  }, { scope: content, dependencies: [view, period, reduced, signature], revertOnUpdate: true });

  const current = views.find(item => item.id === view)!;
  const abrirGranja = (granja: string | undefined, destino: View) => { if (granja) setFoco(granja); selectView(destino); };
  const abrirResultado = (r: Resultado) => abrirGranja(r.granja, r.vista);
  const workItem = typeof modal === "object" && modal ? work.find(item => item.id === modal.itemId) : undefined;
  const attention = work.filter(item => item.status === "Avisos" || item.status === "Cambio de etapa");
  const close = () => setModal(null);
  const inspect = (item: WorkItem) => setModal({ itemId: item.id });
  const downloadReport = () => saveCsv(`pedidos-${days}-dias.csv`, [
    ["Pedido", "Creado", "Granja", "Nombre", "Tipo", "Lote", "Entrega", "Kilos", "Líneas (pienso:kilos:silo)"],
    ...model.rows.map(row => [row.p.pedido_id, row.p.creado, row.p.granja, row.nombre, tipoLabel[row.tipo], row.p.lote_granja, row.p.fecha_pedido, row.p.kilos_totales,
      row.p.lineas.map(l => `${l.pienso}:${l.kilos}:${l.silo}`).join(" | ")]),
  ]);
  const downloadWork = () => saveCsv("recordatorios-y-avisos.csv", [
    ["ID", "Elemento", "Origen", "Responsable", "Columna", "Cuándo"],
    ...work.map(item => [item.id, item.name, item.tool, item.owner, item.status, item.timestamp]),
  ]);

  return <FocoContext.Provider value={granja => abrirGranja(granja, view)}><div className="gd-app gd-sobrio" data-theme={theme} ref={root} style={{ "--gd-panel-frost": Math.max(0, Math.min(36, panelFrost)) + "px" } as CSSProperties}>
    <style>{dashboardStyles}{extraStyles}{sobrioStyles}{asistenteStyles}</style>
    <div className="gd-surround">
      <header className="gd-top">
        <div className="gd-brand"><div><strong>Granjas</strong><small>Seguimiento de pedidos y explotaciones</small></div></div>
        <Dock active={active} top select={selectView} />
        <div className="gd-top-actions">
          {onRefresh && <button type="button" className={"gd-icon-button" + (loading ? " gd-spin" : "")} title="Actualizar datos" aria-label="Actualizar datos" onClick={onRefresh}>
            <RefreshCw aria-hidden="true" />
          </button>}
          <button title={theme === "light" ? "Cambiar a tema oscuro" : "Cambiar a tema claro"} type="button" className="gd-icon-button"
            aria-label={theme === "light" ? "Cambiar a tema oscuro" : "Cambiar a tema claro"} onClick={() => setTheme(theme === "light" ? "dark" : "light")}>
            {theme === "light" ? <Moon aria-hidden="true" /> : <Sun aria-hidden="true" />}
          </button>
          <button type="button" className="gd-icon-button gd-notices" aria-label="Avisos" onClick={() => { setReadNotices(true); setModal("notifications"); }}>
            <Bell aria-hidden="true" />{!readNotices && attention.length > 0 && <i aria-hidden="true" />}
          </button>
        </div>
      </header>

      <div className="gd-stage-wrap">
        <main className="gd-stage">
          <div className="gd-stage-scroll" ref={scrollArea}>
            <header className="gd-view-head">
              <div>
                <h1>{current.label}</h1>
                <p>{current.description}</p>
              </div>
              <div className="gd-view-actions">
                {view !== "operations" && view !== "silos" && <div className="gd-period" role="group" aria-label="Periodo">
                  {periods.map(item => <button type="button" key={item.id} aria-pressed={item.id === period} onClick={() => setPeriod(item.id)}>{item.label}</button>)}
                </div>}
                {(view === "operations" || view === "trends") && <button type="button" className="gd-primary gd-export" onClick={view === "operations" ? downloadWork : downloadReport}>
                  <ArrowDownToLine aria-hidden="true" />Exportar CSV
                </button>}
              </div>
            </header>
            <Buscador data={full} abrir={abrirResultado} />
            {foco && <FocoGranja data={full} granja={foco} quitar={() => setFoco(null)} />}
            {error && <p className="gd-notice" data-tone="coral" role="alert">{/50[234]/.test(error)
              ? "Brain no responde ahora mismo. Se muestran los últimos datos que llegaron; el panel lo vuelve a intentar cada 30 s."
              : `No se han podido actualizar los datos: ${error}. Se muestran los últimos que llegaron.`}</p>}
            {!error && loading && !data.actualizado && <p className="gd-notice" role="status">Cargando datos de Brain…</p>}
            <div className="gd-content" ref={content} key={view} data-view={view}>
              <Recomendaciones data={data} vista={view} abrir={abrirGranja} />
              {view === "command" && <CommandView model={model} data={data} work={work} now={now} open={selectView} />}
              {view === "trends" && <TrendsView model={model} download={downloadReport} />}
              {view === "farms" && <FarmsView model={model} data={data} />}
              {view === "silos" && <SilosView data={data} now={now} />}
              {view === "operations" && <OperationsView work={work} inspect={inspect} data={data} />}
            </div>
          </div>
        </main>
      </div>
      <footer className="gd-footer"><span data-live="true">{data.actualizado ? `Datos de Brain actualizados a las ${timeFmt.format(data.actualizado)}` : "Sin datos todavía"}</span>
        <span>Stock de silos y fichajes: datos simulados</span>
      </footer>
    </div>

    {modal === "search" && <QuickActions workspaceName={workspaceName} select={selectView} close={close} />}
    {modal === "notifications" && <Dialog title="Avisos" close={close}>
      <div className="gd-quick-list">
        {attention.map(item => <button type="button" key={item.id}
          onClick={() => { selectView("operations"); inspect(item); }}>
          <Bell aria-hidden="true" /><div><strong>{item.name}</strong><small>{item.description}</small></div><ArrowRight aria-hidden="true" />
        </button>)}
        {attention.length === 0 && <p className="gd-empty">Todo en orden.</p>}
      </div>
    </Dialog>}
    {workItem && <Dialog key={workItem.id} title={workItem.name} close={close}>
      <Badge label={workItem.status} tone={badgeTone(statusStyle[workItem.status].tone)} />
      <p className="gd-work-dialog-description">{workItem.description}</p>
      <dl className="gd-work-facts">
        <div><dt>Origen</dt><dd>{workItem.tool}</dd></div>
        <div><dt>Responsable</dt><dd>{workItem.owner}</dd></div>
        <div><dt>Referencia</dt><dd>{workItem.id}</dd></div>
      </dl>
    </Dialog>}
  </div></FocoContext.Provider>;
}

export { GlassyDashboard, Panel, Badge, kg, dayFmt, nivelLabel, nivelTone };

export default GlassyDashboard;
