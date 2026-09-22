import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react()],
  server: { proxy: { "/v1": "http://127.0.0.1:8000" } },
  // Inlined fonts would be blocked by the content security policy.
  build: { assetsInlineLimit: 0 },
  test: { environment: "jsdom" },
});
