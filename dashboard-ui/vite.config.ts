import path from 'node:path'
import react from '@vitejs/plugin-react'
import tailwindcss from '@tailwindcss/vite'
import { defineConfig } from 'vite'

// Flask sirve el resultado compilado en /dashboard/glass/ (ver dashboard/web.py).
export default defineConfig({
  base: '/dashboard/glass/',
  plugins: [react(), tailwindcss()],
  resolve: { alias: { '@': path.resolve(__dirname, './src') } },
  build: { outDir: '../dashboard/static/glass', emptyOutDir: true },
  // PANEL_API: otro backend (p. ej. uno con la copia local de Brain si Brain no responde).
  server: { proxy: { '/dashboard/api': process.env.PANEL_API ?? 'http://127.0.0.1:5000' } },
})
