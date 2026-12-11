import { defineConfig } from "@playwright/test";

export default defineConfig({
  testDir: "./tests",
  workers: 1,
  use: {
    baseURL: "http://127.0.0.1:18765",
    viewport: { width: 1440, height: 900 },
    launchOptions: process.env.MODELER_TEST_CHROMIUM
      ? { executablePath: process.env.MODELER_TEST_CHROMIUM } : {},
  },
  webServer: {
    command: "PYTHONPATH=. python -B tests/serve_fixture.py",
    url: "http://127.0.0.1:18765",
    timeout: 30_000,
    gracefulShutdown: { signal: "SIGTERM", timeout: 1_000 },
  },
});
