# Panel «glassy» de Vall Companys

Panel web en React + TypeScript + Tailwind + shadcn. Muestra pedidos, granjas y recordatorios con datos reales.
Estilo del prompt de [docs/dashboardstyle.md](../docs/dashboardstyle.md). Flask lo sirve ya compilado en
**http://127.0.0.1:5000/dashboard/glass/** (o la URL de ngrok + `/dashboard/glass/`).

**Para usarlo no hace falta Node:** el resultado compilado está en `dashboard/static/glass/` y va en el repo.
Node solo se necesita para cambiar el panel.

## De dónde salen los datos

| API (Flask) | Contenido |
| --- | --- |
| `/dashboard/api/pedidos` | Pedidos creados por este backend (Brain no deja listarlos) |
| `/dashboard/api/granjas` | Granjas vigentes con lotes, silos y etapa, leídas de Brain |
| `/dashboard/api/recordatorios` | Alarmas pendientes de este reloj, leídas de Brain |

El panel se actualiza solo cada 30 s y tiene botón de refresco. Las cuatro vistas son *Centro de mando*,
*Tendencias*, *Granjas* y *Recordatorios y avisos*. Los pedidos se guardan en `dashboard/data/` desde que existe el panel.

## Cambiar el panel (necesita Node 20 o superior)

```bash
cd dashboard-ui
npm install
npm run dev      # http://localhost:5173/dashboard/glass/ ; reenvía /dashboard/api a Flask (puerto 5000)
npm run build    # compila en ../dashboard/static/glass/ (hay que subir esos ficheros)
```

## Cómo está montado (pasos del prompt)

1. Proyecto Vite `react-ts`, con Tailwind 4 (`@tailwindcss/vite`) y el alias `@` a `src/`.
2. `npx shadcn@latest init -d`: crea `components.json`, `src/lib/utils.ts` y la carpeta **`src/components/ui/`**.
   Esa carpeta es la ruta por defecto de shadcn: sus comandos (`shadcn add ...`) y los imports `@/components/ui/...`
   dependen de ella.
3. `npm install gsap @gsap/react lucide-react @fontsource-variable/manrope`.
4. `src/components/ui/glassy-dashboard.tsx`: el componente del prompt, con el CSS y los gráficos copiados tal cual.
   Se han cambiado los datos de ejemplo («ATLAS») por los de las APIs, y los textos están en castellano.
5. `src/App.tsx`: carga las tres APIs, refresca cada 30 s y sigue el tema claro/oscuro del sistema.
6. La imagen de fondo (`public/fondo-campo.jpg`) es de Unsplash y va en el repo para que funcione sin internet.

## Buscador y recomendaciones

- **Buscador** (arriba de cada vista, atajo `Ctrl K` o `/`): busca granjas, silos, piensos (`CC-21`), pedidos, sanidad, recordatorios, personal y mensajes. Sin escribir, propone lo recomendado ahora. Cada resultado trae su recomendación; al elegirlo, **todas las vistas se filtran a esa granja** hasta pulsar «Ver todas las granjas». Los nombres de granja de las tablas también filtran.
- **Recomendaciones en cada vista** («Qué hacer hoy», «Pedidos que conviene hacer», «Qué revisar en las granjas», «Qué pedir y antes de cuándo», «Alertas y qué hacer»): salen de `/dashboard/api/recomendaciones` y del plan de silos, las mismas que da el reloj.
- Código en `src/components/ui/asistente.tsx`.
- Si Brain no responde, para desarrollar con la copia local: `PANEL_API=http://127.0.0.1:5001 npm run dev` con un backend sobre `brain_local`.
