import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const here = (relative) => fileURLToPath(new URL(relative, import.meta.url));
const require = createRequire(import.meta.url);
const documents = ["LICENSE.txt", "NOTICE.txt", "CHANGELOG.txt", "THIRD-PARTY-LICENSES.txt"];

function readDocument(name) {
  if (name === "CHANGELOG.txt") return readFileSync(here("../../CHANGELOG.md"));
  if (name === "NOTICE.txt") return readFileSync(here("./NOTICE.txt"));
  if (name !== "THIRD-PARTY-LICENSES.txt") return readFileSync(here("../../" + name));
  return ["react", "react-dom", "scheduler"].map((packageName) => {
    const metadata = require.resolve(packageName + "/package.json");
    return packageName + "\n" + readFileSync(join(dirname(metadata), "LICENSE"), "utf8").trimEnd();
  }).join("\n\n") + "\n";
}

function releaseFiles(offline) {
  return {
    name: "explorer-release-files",
    configureServer(server) {
      server.middlewares.use((request, response, next) => {
        const name = request.url?.split("?")[0].slice(1);
        if (!documents.includes(name)) return next();
        response.setHeader("Content-Type", "text/plain; charset=utf-8");
        response.end(readDocument(name));
      });
    },
    generateBundle() {
      for (const name of documents) {
        this.emitFile({ type: "asset", fileName: name, source: readDocument(name) });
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
      modulePreload: { polyfill: false },
      rolldownOptions: { input: { launcher: here("./index.html"), explorer: here("./explore.html") } },
    },
  };
});
