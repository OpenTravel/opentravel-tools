import { expect, test } from "@playwright/test";
import { execFileSync } from "node:child_process";
import { mkdir, readFile, writeFile } from "node:fs/promises";
import { join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const app = fileURLToPath(new URL("../", import.meta.url));
const release = "OTA2.0_2020A_ObjectSuite";
const earlierRelease = "OTA2.0_2018A_ObjectSuite";
const legacyRelease = "OTA2017B";
const earlierLegacyRelease = "OTA2001A";
const repository = "OpenTravel/opentravel-specifications";
const api = "https://api.github.com/repos/" + repository;
const releasePath = "object-model/OTA2.0/releases";
const archive = "28dcc880acf2d22a8a5e93d20174971080b6846c";
const github = "https://github.com/" + repository + "/tree/" + archive + "/OTA2.0/" + release;
const xsd = '<xs:schema xmlns:xs="http://www.w3.org/2001/XMLSchema"><xs:element name="Room" type="xs:string"/></xs:schema>';
const names = ["Room", "Rate", "Arrival", "Departure", "Reservation", "Guest", "Card", "Payment"];
const otm = '<Library xmlns="urn:otm"><Namespace>http://www.opentravel.org/OTM/Common/v1</Namespace>' +
  '<Name>Common</Name><Status>Final</Status>' + names.map((name) => '<BusinessObject name="' + name + '"/>').join("") + '</Library>';

async function mockRelease(page, { failFirstReleaseLoad = false } = {}) {
  const responses = new Map([
    ["/commits/main", { sha: "revision", commit: { tree: { sha: "root" } } }],
    ["/git/trees/root", { tree: [{ path: "object-model", type: "tree", sha: "object-model" }] }],
    ["/git/trees/object-model", { tree: [
      { path: "OTA1.0", type: "tree", sha: "ota1" },
      { path: "OTA2.0", type: "tree", sha: "ota2" },
    ] }],
    ["/git/trees/ota1", { tree: [{ path: "releases", type: "tree", sha: "legacy-releases" }] }],
    ["/git/trees/legacy-releases", { tree: [
      { path: earlierLegacyRelease, type: "tree", sha: "earlier-legacy-release" },
      { path: legacyRelease, type: "tree", sha: "legacy-release" },
    ] }],
    ["/git/trees/ota2", { tree: [
      { path: "releases", type: "tree", sha: "releases" },
      { path: "source", type: "tree", sha: "source" },
    ] }],
    ["/git/trees/releases", { tree: [
      { path: release, type: "tree", sha: "release" },
      { path: earlierRelease, type: "tree", sha: "earlier-release" },
    ] }],
    ["/commits/" + archive, { sha: archive, commit: { tree: { sha: "archive-root" } } }],
    ["/git/trees/archive-root", { tree: [{ path: "OTA2.0", type: "tree", sha: "archive-ota2" }] }],
    ["/git/trees/archive-ota2", { tree: [{ path: release, type: "tree", sha: "release" }] }],
    ["/git/trees/release?recursive=1", { tree: [{ path: "schemas/Room_1_0_0.xsd", type: "blob", mode: "100644" }] }],
    ["/git/trees/legacy-release?recursive=1", { tree: [
      { path: "OpenTravel_2017B_XML/OTA_HotelResRQ.xsd", type: "blob", mode: "100644" },
    ] }],
  ]);
  await page.route(api + "/**", async (route) => {
    const path = route.request().url().slice(api.length);
    const headers = { "access-control-allow-origin": "*" };
    if (failFirstReleaseLoad && path === "/git/trees/release?recursive=1") {
      failFirstReleaseLoad = false;
      await route.fulfill({ status: 503, headers });
      return;
    }
    const json = responses.get(path);
    await route.fulfill({ status: json ? 200 : 404, json: json || {}, headers });
  });
  const publishedFiles = new Set([
    `/revision/${releasePath}/${release}/schemas/Room_1_0_0.xsd`,
    `/revision/object-model/OTA1.0/releases/${legacyRelease}/OpenTravel_2017B_XML/OTA_HotelResRQ.xsd`,
    `/${archive}/OTA2.0/${release}/schemas/Room_1_0_0.xsd`,
  ]);
  const raw = "https://raw.githubusercontent.com/" + repository;
  await page.route(raw + "/**", (route) => {
    const exists = publishedFiles.has(route.request().url().slice(raw.length));
    return route.fulfill({ status: exists ? 200 : 404, body: exists ? xsd : "", headers: { "access-control-allow-origin": "*" } });
  });
}

async function localSnapshot(root) {
  const folder = join(root, "OTM", "Common");
  await mkdir(folder, { recursive: true });
  await writeFile(join(folder, "Common_1_0_0.otm"), otm);
}

test("passes the existing model and source adapter checks", async ({ page }) => {
  await page.goto("/tests/model.html");
  await expect(page.locator("body")).toHaveAttribute("data-test-result", "pass");
});

test("static Pages build retries a release and refresh opens the picker", async ({ page }) => {
  await mockRelease(page, { failFirstReleaseLoad: true });
  await page.goto("http://127.0.0.1:4174/explorer/");
  await expect(page.locator(".brand-name")).toHaveText("Object Model Explorer");
  await expect(page.getByRole("heading", { name: "Model source" })).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Namespaces" })).toBeHidden();
  await page.getByRole("radio", { name: "OpenTravel", exact: true }).check();
  const releases = page.getByRole("combobox", { name: "Release folder" });
  await expect(releases.getByRole("option")).toHaveText([
    `OTA 2.0 · ${release}`, `OTA 1.0 · ${legacyRelease}`, earlierRelease, earlierLegacyRelease,
  ]);
  await expect(releases).toHaveValue("");
  await releases.selectOption(release);
  await expect(page.locator("#source-status")).toContainText("GitHub returned HTTP 503");
  await expect(releases).toHaveValue("");
  await releases.selectOption(release);
  await expect(page.getByRole("button", { name: "Change model source" })).toBeVisible();
  const viewport = page.viewportSize();
  await page.setViewportSize({ width: 320, height: 760 });
  await expect(page.locator(".brand-name")).toBeVisible();
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBe(320);
  await page.setViewportSize(viewport);
  const main = page.getByRole("main");
  await main.getByRole("link", { name: "schemas", exact: true }).click();
  await main.getByRole("link", { name: "Room", exact: true }).click();
  await expect(main.getByRole("heading", { name: "Schema declarations" })).toBeVisible();
  await main.locator("summary", { hasText: "Room" }).click();
  await expect(main.locator(".schema-entry code")).toContainText('name="Room"');
  await main.getByRole("link", { name: "Raw Content" }).click();
  const downloaded = page.waitForEvent("download");
  await main.getByRole("link", { name: "Download file" }).click();
  expect((await downloaded).suggestedFilename()).toBe("Room_1_0_0.xsd");

  await page.reload();
  await expect(page.getByRole("heading", { name: "Model source" })).toBeVisible();
  await expect(page.getByRole("navigation", { name: "Namespaces" })).toBeHidden();
  await expect(page.locator("#snapshot-label")).toBeHidden();
  await expect(page.locator('input[name="source-mode"]:checked')).toHaveCount(0);
});

test("retains the launcher and old direct paths with custom GitHub sources", async ({ page }) => {
  await mockRelease(page);
  const site = "http://127.0.0.1:4174";
  const old = "/apps/object-model-explorer/frontend/browse.html";
  await page.goto(site + old + "?source=" + encodeURIComponent(github) + "#/browse.html");
  await expect(page).toHaveURL(new RegExp("/explorer/explore[.]html[?]"));
  await expect(page.getByRole("navigation", { name: "Namespaces" })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Root namespaces" })).toBeVisible();
  const license = await page.request.get(site + "/explorer/LICENSE.txt");
  expect(await license.body()).toEqual(await readFile(join(app, "../../LICENSE.txt")));
  const notice = await page.request.get(site + "/explorer/NOTICE.txt");
  expect(await notice.body()).toEqual(await readFile(join(app, "NOTICE.txt")));
  expect((await page.request.get(site + "/NOTICE.txt")).status()).toBe(404);
  const link = page.getByRole("contentinfo").getByRole("link", { name: "Changelog" });
  const popup = page.waitForEvent("popup");
  await link.click();
  const changelog = await popup;
  await expect(changelog).toHaveURL(site + "/explorer/CHANGELOG.txt");
  await expect(changelog.locator("body")).toContainText("OpenTravel OTM Library Repository");
  const document = await page.request.get(changelog.url());
  expect(await document.body()).toEqual(await readFile(join(app, "../../CHANGELOG.md")));
  const vendors = await page.request.get(site + "/explorer/THIRD-PARTY-LICENSES.txt");
  expect(await vendors.text()).toContain("scheduler\nMIT License");
});

test("keeps the bookmarked route and restores releases from both series on Back and Forward", async ({ page }) => {
  await mockRelease(page);
  await page.goto("http://127.0.0.1:4174/explorer/browse.html#/libraryDictionary.html?path=schemas%2FRoom_1_0_0.xsd");
  const openTravel = page.getByRole("radio", { name: "OpenTravel", exact: true });
  await openTravel.check();
  const folders = page.getByRole("combobox", { name: "Release folder" });
  await folders.selectOption(release);
  const main = page.getByRole("main");
  await expect(main.getByRole("heading", { name: "Room", exact: true })).toBeVisible();
  await main.getByRole("link", { name: "Raw Content" }).click();

  await page.getByRole("button", { name: "Change model source" }).click();
  await expect(openTravel).toBeFocused();
  await folders.selectOption(legacyRelease);
  await expect(page.locator("#snapshot-label")).toHaveText(legacyRelease);
  await expect(page).toHaveURL(new RegExp(`[?]release=${legacyRelease}#`));
  await main.getByRole("link", { name: "OpenTravel_2017B_XML", exact: true }).click();
  await expect(main.getByRole("link", { name: "OTA_HotelResRQ", exact: true })).toBeVisible();
  await page.goBack();
  await page.goBack();
  await expect(page.locator("#snapshot-label")).toHaveText(release);
  await expect(main.getByRole("heading", { name: "Room", exact: true })).toBeVisible();
  await expect(main.locator(".raw-content")).toContainText('name="Room"');
  await page.goForward();
  await expect(page.locator("#snapshot-label")).toHaveText(legacyRelease);
  await expect(main.getByRole("heading", { name: "Root namespaces" })).toBeVisible();
});

test("opens and filters authored libraries through the local picker", async ({ page }, info) => {
  await mockRelease(page);
  const repository = info.outputPath("model");
  await localSnapshot(repository);
  await page.goto("/");
  await page.getByRole("radio", { name: "Local folder", exact: true }).check();
  await page.locator("#local-folder").setInputFiles(repository);
  const main = page.getByRole("main");
  await main.getByRole("link", { name: "OTM", exact: true }).click();
  await main.getByRole("link", { name: "Common", exact: true }).click();
  await main.getByRole("link", { name: "Common", exact: true }).click();
  const search = main.getByRole("searchbox", { name: "Filter entities" });
  await search.fill("room");
  await expect(main.getByRole("link", { name: "Guest", exact: true })).toBeHidden();
  await main.getByRole("link", { name: "Room", exact: true }).click();
  await expect(main.getByRole("heading", { name: "Room", exact: true })).toBeVisible();
  await page.getByRole("button", { name: "Change model source" }).click();
  await expect(page.getByRole("heading", { name: "Model source" })).toBeVisible();
  await expect(page.getByRole("radio", { name: "Local folder" })).toBeFocused();
  await expect(page.locator("#snapshot-label")).toBeHidden();
  await page.getByRole("radio", { name: "OpenTravel", exact: true }).check();
  await page.getByRole("combobox", { name: "Release folder" }).selectOption(release);
  await expect(page.locator("#snapshot-label")).toHaveText(release);
  await page.goBack();
  await expect(page.getByRole("heading", { name: "Model source" })).toBeVisible();
  await expect(page.locator("#source-status")).toContainText("Choose the local folder again");
  await expect(page.locator("#snapshot-label")).toBeHidden();
  await page.locator("#local-folder").setInputFiles(repository);
  await expect(main.getByRole("heading", { name: "Room", exact: true })).toBeVisible();
});

test("opens the Python offline export directly from disk", async ({ page }, info) => {
  const repository = info.outputPath("offline");
  await localSnapshot(repository);
  execFileSync("python3", [join(app, "build.py"), "--repository", repository]);
  await page.goto(pathToFileURL(join(repository, "index.html")).href);
  await expect(page.locator("#snapshot-label")).toHaveText("Local snapshot");
  const popup = page.waitForEvent("popup");
  await page.getByRole("contentinfo").getByRole("link", { name: "Changelog" }).click();
  const changelog = await popup;
  await expect(changelog.locator("body")).toContainText("OpenTravel OTM Library Repository");
  await expect(page.getByRole("navigation", { name: "Namespaces" })).toBeVisible();
  await page.reload();
  await expect(page.getByRole("heading", { name: "Model source" })).toBeVisible();
  await page.getByRole("radio", { name: "Local folder" }).check();
  await page.getByRole("button", { name: "Open offline snapshot" }).click();
  await expect(page.locator("#snapshot-label")).toHaveText("Local snapshot");
  await expect(page.getByRole("navigation", { name: "Namespaces" })).toBeVisible();
});
