import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  // During development the page comes from Vite, and API calls go to the local gateway.
  server: { port: 5173, proxy: { "/api": "http://localhost:8080" } },
});
