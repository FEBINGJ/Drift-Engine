import path from "node:path";
import { fileURLToPath } from "node:url";
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const here = path.dirname(fileURLToPath(import.meta.url));
const api = process.env.DRIFT_API ?? "http://127.0.0.1:8000";

// The browser talks to /api on this same address; Vite forwards it to the Drift Mining server. That avoids CORS in development.
const proxy = { "/api": { target: api, changeOrigin: true, rewrite: (p: string) => p.replace(/^\/api/, "") } };

export default defineConfig({
  plugins: [react(), tailwindcss()],
  resolve: { alias: { "@": path.resolve(here, "src") } },
  server: { port: 5173, proxy },
  preview: { port: 5173, proxy },
});
