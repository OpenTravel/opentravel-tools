import { defineConfig } from "@playwright/test";

const host = "127.0.0.1";
export default defineConfig({
  testDir: "./tests",
  use: {
    baseURL: "http://" + host + ":4173",
    launchOptions: { executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH },
  },
  webServer: [
    { command: "npm run dev -- --host " + host + " --port 4173 --strictPort", url: "http://" + host + ":4173" },
    { command: "python3 -m http.server 4174 --bind " + host + " --directory dist-pages", url: "http://" + host + ":4174" },
  ],
});
