import { cp, mkdir, rm, writeFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import { dirname, join } from "node:path";

const root = fileURLToPath(new URL("../../", import.meta.url));
const site = fileURLToPath(new URL("./dist-pages/", import.meta.url));
await rm(site, { recursive: true, force: true });
await mkdir(site, { recursive: true });
for (const name of ["index.html", "LICENSE.txt", "NOTICE.txt"]) {
  await cp(join(root, name), join(site, name));
}
await cp(new URL("./dist/", import.meta.url), join(site, "explorer"), { recursive: true });

function redirect(href) {
  return `<!doctype html>
<html lang="en">
<meta charset="utf-8">
<title>OpenTravel Model Explorer</title>
<script>location.replace("${href}" + location.search + location.hash);</script>
<a href="${href}">Open the Object Model Explorer</a>
</html>
`;
}
const previousRoutes = [
  ["explorer/browse.html", "explore.html"],
  ["apps/object-model-explorer/frontend/explore.html", "../../../explorer/explore.html"],
  ["apps/object-model-explorer/frontend/browse.html", "../../../explorer/explore.html"],
];
for (const [path, href] of previousRoutes) {
  const output = join(site, path);
  await mkdir(dirname(output), { recursive: true });
  await writeFile(output, redirect(href));
}
