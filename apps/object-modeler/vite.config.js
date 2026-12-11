import { readFile } from "node:fs/promises";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const documents = {
  "LICENSE.txt": "../../LICENSE.txt",
  "NOTICE.txt": "./NOTICE.txt",
  "CHANGELOG.md": "../../CHANGELOG.md",
};

export default defineConfig({
  plugins: [
    react(),
    {
      name: "modeler-documents",
      async generateBundle() {
        for (const [fileName, path] of Object.entries(documents)) {
          const source = await readFile(new URL(path, import.meta.url), "utf8");
          this.emitFile({ type: "asset", fileName, source });
        }
      },
    },
  ],
});
