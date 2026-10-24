import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// In development, the Vite server proxies API calls to the FastAPI backend.
export default defineConfig({
  plugins: [react()],
  server: {
    proxy: {
      "/api": "http://localhost:8000",
      "/health": "http://localhost:8000",
    },
  },
});
