import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// The UI calls the API under /api; in development Vite forwards it to the local
// FastAPI server (`make run`), so no CORS setup is needed.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    // Vite only answers known hosts (DNS-rebinding protection). Also allow OrbStack's
    // container domains, e.g. http://web.multi-agent-bank-assistant.orb.local (dev stack).
    allowedHosts: [".orb.local"],
    proxy: {
      "/api": {
        target: process.env.API_URL ?? "http://localhost:8000",
        changeOrigin: true,
      },
    },
  },
});
