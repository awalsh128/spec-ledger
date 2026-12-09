import { defineConfig } from "vitest/config";

export default defineConfig({
  test: {
    environment: "node",
    include: ["test/**/*.test.ts"],
    coverage: {
      provider: "v8",
      reporter: ["text"],
      include: ["src/**/*.ts"],
      // The activation glue needs a running editor; it is covered by the integration tests.
      exclude: ["src/extension.ts"],
    },
  },
});
