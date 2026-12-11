import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// API_URL is the api container inside Compose; localhost when run on the host.
const api = process.env.API_URL ?? "http://localhost:8000";

export default defineConfig({
  plugins: [react()],
  server: { port: 5173, proxy: { "/api": api, "/files": api, "/ws": { target: api, ws: true } } },
});
