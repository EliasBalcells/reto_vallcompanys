import { useCallback, useEffect, useState } from "react";
import GlassyDashboard, { type DashboardData } from "@/components/ui/glassy-dashboard";

const API = `${import.meta.env.BASE_URL.replace(/glass\/$/, "")}api/`;
const REFRESH_MS = 30_000;

const empty: DashboardData = { pedidos: [], granjas: [], recordatorios: [], copiloto: [], actualizado: null };

async function load(path: string, signal: AbortSignal) {
  const response = await fetch(API + path, { signal });
  if (!response.ok) throw new Error(`${path} respondió ${response.status}`);
  return response.json();
}

/** Sigue el tema de la página (clase `dark`, data-theme o preferencia del sistema). */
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
        granjas: granjas.status === "fulfilled" ? granjas.value.granjas ?? [] : previous.granjas,
        recordatorios: recordatorios.status === "fulfilled" ? recordatorios.value.recordatorios ?? [] : previous.recordatorios,
        actualizado: failures.length < 3 ? new Date() : previous.actualizado,
      }));
      setError(failures.length ? failures.join("; ") : null);
      // El copiloto valida pedidos contra las reglas y tarda más: no hace esperar al resto del panel.
      void load("copiloto", controller.signal)
        .then(copiloto => setData(previous => ({ ...previous, copiloto: copiloto.hallazgos ?? [] })))
        .catch(() => undefined);
    } finally {
      signal?.removeEventListener("abort", abort);
      setLoading(false);
    }
  }, []);

  /** Programa en el reloj la alarma del copiloto. Solo se llama al pulsar el botón del panel. */
  const programar = useCallback(async (granja: string) => {
    try {
      const response = await fetch(`${API}copiloto/${encodeURIComponent(granja)}/recordatorio`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ confirmar: true }),
      });
      if (!response.ok) return "error" as const;
      const resultado = await response.json();
      void refresh();
      return resultado.ya_programado ? "ya" as const : "creado" as const;
    } catch {
      return "error" as const;
    }
  }, [refresh]);

  useEffect(() => {
    const controller = new AbortController();
    void refresh(controller.signal);
    const timer = setInterval(() => void refresh(controller.signal), REFRESH_MS);
    return () => { controller.abort(); clearInterval(timer); };
  }, [refresh]);

  return <GlassyDashboard data={data} loading={loading} error={error} onRefresh={() => void refresh()} onProgramar={programar}
    workspaceName="VALL COMPANYS" panelFrost={12} initialTheme={dark ? "dark" : "light"} />;
}
