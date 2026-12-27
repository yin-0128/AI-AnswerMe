import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

const APP = "http://127.0.0.1:8502";

export default defineConfig({
  plugins: [react()],
  build: {
    assetsInlineLimit: 0, // the page's security policy allows files from the app, not data: URLs
    chunkSizeWarningLimit: 900,
  },
  // `npm run dev` only: pass API calls to the running app, which refuses other origins.
  server: {
    host: "127.0.0.1",
    proxy: {
      "/api": {
        target: APP,
        changeOrigin: true,
        headers: { origin: APP, "sec-fetch-site": "same-origin" },
      },
    },
  },
  test: { environment: "jsdom", globals: true, setupFiles: "./src/test-setup.ts", css: false },
});
