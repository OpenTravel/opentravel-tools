import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const here = (relative) => fileURLToPath(new URL(relative, import.meta.url));
const documents = ["LICENSE.txt", "NOTICE.txt"];

function releaseFiles(offline) {
  return {
    name: "explorer-release-files",
    configureServer(server) {
      server.middlewares.use((request, response, next) => {
        const name = request.url?.split("?")[0].slice(1);
        if (!documents.includes(name)) return next();
        response.setHeader("Content-Type", "text/plain; charset=utf-8");
        response.end(readFileSync(here("../../" + name)));
      });
    },
    generateBundle() {
      for (const name of documents) {
        this.emitFile({ type: "asset", fileName: name, source: readFileSync(here("../../" + name)) });
      }
      if (offline) {
        this.emitFile({ type: "asset", fileName: "favicon.svg", source: readFileSync(here("./frontend/favicon.svg")) });
      }
    },
  };
}

export default defineConfig(({ mode }) => {
  const offline = mode === "offline";
  return {
    base: "./",
    define: offline ? { "process.env.NODE_ENV": JSON.stringify("production") } : {},
    plugins: [react(), releaseFiles(offline)],
    build: offline ? {
      outDir: "dist-offline",
      lib: { entry: here("./frontend/main.jsx"), name: "OpenTravelExplorer", formats: ["iife"],
        fileName: () => "explorer.js", cssFileName: "browser" },
    } : {
      rolldownOptions: { input: { launcher: here("./index.html"), explorer: here("./explore.html") } },
    },
  };
});
