import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// The UI calls the API under /api; in development Vite forwards it to the local
// FastAPI server (`make run`), so no CORS setup is needed.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": {
        target: process.env.API_URL ?? "http://localhost:8000",
        changeOrigin: true,
      },
    },
  },
});
