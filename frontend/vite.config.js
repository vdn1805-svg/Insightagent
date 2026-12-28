import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const backend = process.env.BACKEND_URL ?? "http://127.0.0.1:8000";
const routes = ["/info", "/auth", "/history", "/tables", "/eda", "/upload", "/ask"];

export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    strictPort: true,
    // The browser sees one address for the page and the backend, as in the Docker
    // image. So the login cookie works, and other websites cannot use the backend.
    proxy: Object.fromEntries(routes.map((route) => [route, backend])),
  },
});
