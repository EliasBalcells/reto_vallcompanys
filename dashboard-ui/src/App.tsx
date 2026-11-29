import { useCallback, useEffect, useState } from "react";
import GlassyDashboard, { type DashboardData } from "@/components/ui/glassy-dashboard";

const API = `${import.meta.env.BASE_URL.replace(/glass\/$/, "")}api/`;
const REFRESH_MS = 30_000;
// New orders (from the watch) show up within a few seconds: a tiny version check, full reload only on change.
const NEW_ORDER_CHECK_MS = 3_000;

const empty: DashboardData = { pedidos: [], granjas: [], recordatorios: [], actualizado: null };

async function load(path: string, signal: AbortSignal) {
  const response = await fetch(API + path, { signal });
  if (!response.ok) throw new Error(`${path} respondió ${response.status}`);
  return response.json();
}

/** Follows the page theme (`dark` class, data-theme or the system preference). */
function useWorkspaceTheme() {
  const [dark, setDark] = useState(false);
  useEffect(() => {
    const html = document.documentElement;
    const preferred = matchMedia("(prefers-color-scheme: dark)");
    const update = () => {
      if (html.classList.contains("dark") || html.dataset.theme === "dark") setDark(true);
      else if (html.classList.contains("light") || html.dataset.theme === "light") setDark(false);
      else setDark(preferred.matches);
    };
    const changes = new MutationObserver(update);
    changes.observe(html, { attributes: true, attributeFilter: ["class", "data-theme"] });
    preferred.addEventListener("change", update);
    update();
    return () => { changes.disconnect(); preferred.removeEventListener("change", update); };
  }, []);
  return dark;
}

export default function App() {
  const dark = useWorkspaceTheme();
  const [data, setData] = useState<DashboardData>(empty);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async (signal?: AbortSignal) => {
    const controller = new AbortController();
    const abort = () => controller.abort();
    signal?.addEventListener("abort", abort);
    setLoading(true);
    try {
      const [pedidos, granjas, recordatorios] = await Promise.allSettled([
        load("pedidos", controller.signal), load("granjas", controller.signal), load("recordatorios", controller.signal),
      ]);
      const failures = [pedidos, granjas, recordatorios].flatMap(r => r.status === "rejected" ? [String(r.reason?.message ?? r.reason)] : []);
      setData(previous => ({
        ...previous,
        pedidos: pedidos.status === "fulfilled" ? pedidos.value.pedidos ?? [] : previous.pedidos,
        programados: pedidos.status === "fulfilled" ? pedidos.value.programados ?? [] : previous.programados,
        granjas: granjas.status === "fulfilled" ? granjas.value.granjas ?? [] : previous.granjas,
        recordatorios: recordatorios.status === "fulfilled" ? recordatorios.value.recordatorios ?? [] : previous.recordatorios,
        actualizado: failures.length < 3 ? new Date() : previous.actualizado,
      }));
      setError(failures.length ? failures.join("; ") : null);
      // Health book, weather, consumption, report and recommendations: secondary.
      // They arrive later and, if one fails, the rest of the panel carries on.
      const [sanidad, tiempo, consumo, parte, recomendaciones, silos, presentes, mensajes] = await Promise.allSettled([
        load("sanidad", controller.signal), load("tiempo", controller.signal), load("consumo", controller.signal),
        load("parte", controller.signal), load("recomendaciones", controller.signal), load("silos", controller.signal),
        load("presentes", controller.signal), load("mensajes", controller.signal),
      ]);
      setData(previous => ({
        ...previous,
        sanidad: sanidad.status === "fulfilled" ? sanidad.value.granjas ?? [] : previous.sanidad,
        tiempo: tiempo.status === "fulfilled" ? tiempo.value.granjas ?? [] : previous.tiempo,
        consumo: consumo.status === "fulfilled" ? consumo.value.granjas ?? [] : previous.consumo,
        informe: parte.status === "fulfilled" ? parte.value.texto ?? null : previous.informe,
        recomendaciones: recomendaciones.status === "fulfilled" ? recomendaciones.value.hallazgos ?? [] : previous.recomendaciones,
        silos: silos.status === "fulfilled" ? silos.value.granjas ?? [] : previous.silos,
        presentes: presentes.status === "fulfilled" ? presentes.value.presentes ?? [] : previous.presentes,
        mensajes: mensajes.status === "fulfilled" ? mensajes.value.mensajes ?? [] : previous.mensajes,
      }));
    } finally {
      signal?.removeEventListener("abort", abort);
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    void refresh(controller.signal);
    const timer = setInterval(() => void refresh(controller.signal), REFRESH_MS);
    return () => { controller.abort(); clearInterval(timer); };
  }, [refresh]);

  useEffect(() => {
    const controller = new AbortController();
    let last: string | null = null;
    const check = async () => {
      try {
        const { version } = await load("pedidos/version", controller.signal);
        if (last !== null && version !== last) void refresh(controller.signal);
        last = version;
      } catch { /* the 30 s refresh reports errors */ }
    };
    void check();
    const timer = setInterval(() => void check(), NEW_ORDER_CHECK_MS);
    return () => { controller.abort(); clearInterval(timer); };
  }, [refresh]);

  return <GlassyDashboard data={data} loading={loading} error={error} onRefresh={() => void refresh()}
    workspaceName="VALL COMPANYS" panelFrost={12} initialTheme={dark ? "dark" : "light"} />;
}
