import path from "node:path";
import { defineConfig } from "vitest/config";

export default defineConfig({
  resolve: {
    alias: {
      // `server-only` throws outside a React server environment; tests run in plain Node.
      "server-only": path.resolve(import.meta.dirname, "src/test/empty.ts"),
      "@": path.resolve(import.meta.dirname, "src"),
    },
  },
  test: { environment: "node", include: ["src/**/*.test.ts"] },
});
