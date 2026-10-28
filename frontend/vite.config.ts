import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Dev: the dashboard runs on :5173 and forwards /api to the backend, so no CORS setup is needed.
export default defineConfig({
  plugins: [react()],
  server: { port: 5173, proxy: { "/api": { target: "http://127.0.0.1:8000", changeOrigin: true } } },
});
