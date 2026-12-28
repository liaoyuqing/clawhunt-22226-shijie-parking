import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

const apiOrigin = process.env.SHIJIE_API_ORIGIN;

export default defineConfig({
  plugins: [react()],
  server: apiOrigin
    ? {
        proxy: {
          "/api": {
            target: apiOrigin,
            changeOrigin: true,
          },
        },
      }
    : {},
});
