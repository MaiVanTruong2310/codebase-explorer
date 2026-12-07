import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Dev: /api được chuyển tới backend để giống production (cùng domain).
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": { target: "http://localhost:8000", changeOrigin: true },
      // Metadata OAuth của MCP connector (backend/src/explorer/connector/oauth_routes.py).
      "/.well-known": { target: "http://localhost:8000", changeOrigin: true },
    },
  },
});
