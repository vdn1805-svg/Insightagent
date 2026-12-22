import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

export default defineConfig({
  plugins: [react()],
  // The backend only accepts pages from port 5173, so never switch ports.
  server: { port: 5173, strictPort: true },
});
