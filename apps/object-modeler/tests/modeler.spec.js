import { expect, test } from "@playwright/test";

const library = "OTM/example/ExampleLibrary_1_0_0.otm";
const description = "Identifies this example record.";
const issue = "https://example.org/issues/1";
const select = (page, name) =>
  page.getByRole("complementary", { name: "Model catalog" }).getByRole("button", { name, exact: true });
const open = (page, name) => page.getByRole("button", { name, exact: true }).click();

test("opens the branded workspace at desktop and mobile sizes", async ({ page, request }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Object Modeler", exact: true })).toBeVisible();
  await expect(select(page, "ExampleLibrary 1.0.0")).toBeVisible();
  const meta = await page.locator('meta[name="description"]').getAttribute("content");
  expect(meta.length).toBeGreaterThanOrEqual(140);
  expect(meta.length).toBeLessThanOrEqual(155);

  for (const [label, route] of [["License", "/LICENSE.txt"], ["Notice", "/NOTICE.txt"], ["Changelog", "/CHANGELOG.md"]]) {
    await expect(page.getByRole("link", { name: label, exact: true })).toHaveAttribute("href", route);
    expect((await request.get(route)).ok()).toBe(true);
  }
  expect((await request.get("/modeler/model.py")).status()).toBe(404);
  const invalidOrigin = await request.post("/api/validate", {
    data: { library }, headers: { Origin: "https://example.org" },
  });
  expect(invalidOrigin.status()).toBe(403);

  await page.setViewportSize({ width: 390, height: 844 });
  await select(page, "ExampleLibrary 1.0.0").click();
  const selectedLibrary = page.waitForResponse((response) => {
    const url = new URL(response.url());
    return url.pathname === "/api/library" && url.searchParams.get("entity") === "CoreObject:SampleObject";
  });
  await select(page, "SampleObject").click();
  await expect(page.getByRole("heading", { name: "SampleObject", exact: true })).toBeVisible();
  const selected = await (await selectedLibrary).json();
  expect(selected.item.digest).toBe(selected.digest);
  const overflows = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
  expect(overflows).toBe(false);
});

test("edits, reviews, validates and exports through Python", async ({ page, request }) => {
  const errors = [];
  page.on("pageerror", (error) => errors.push(error.message));
  await page.goto("/");
  await page.getByRole("searchbox").fill("SampleObject");
  await select(page, "SampleObject").click();
  await expect(page.getByRole("heading", { name: "SampleObject", exact: true })).toBeVisible();
  await open(page, "Identifier");
  await open(page, "Edit description");
  await page.getByLabel("Description", { exact: true }).fill(description);
  await page.getByLabel("References", { exact: true }).fill(issue);
  await open(page, "Save annotation");
  await expect(page.getByRole("status")).toContainText("Description saved");

  await open(page, "Log release note…");
  await page.getByLabel("Change title").fill("Connect an identifier");
  await page.getByLabel("Use case", { exact: true }).fill("Identify a synthetic example in a message.");
  await expect(page.getByLabel("Issue or use-case links")).toHaveValue(issue);
  await page.getByLabel("Examples as JSON (optional)").fill('[{"name":"sample","value":{"Identifier":"example"}}]');
  await open(page, "Save release note");
  await expect(page.getByRole("status")).toContainText("Release note saved");

  await open(page, "Review");
  await expect(page.getByRole("heading", { name: "Connect an identifier" })).toBeVisible();
  const downloadPromise = page.waitForEvent("download");
  await page.getByRole("link", { name: "Download Git patch" }).click();
  expect((await downloadPromise).suggestedFilename()).toBe("model-review.patch");
  const patch = await request.get("/api/review.patch");
  expect(await patch.text()).toContain("diff --git a/" + library);

  await open(page, "Model");
  await open(page, "Where used");
  await expect(page.getByRole("table")).toContainText("LinkingObject");
  await open(page, "Compare versions…");
  await open(page, "Compare");
  await expect(page.getByRole("dialog")).toContainText(description);
  await page.keyboard.press("Escape");

  await open(page, "Source XML");
  const source = page.getByLabel("OTM member XML");
  const original = await source.inputValue();
  await source.fill("<invalid");
  await open(page, "Validate and save XML");
  await expect(page.getByRole("alert")).toContainText("malformed");
  await source.fill(original);
  await open(page, "Validate and save XML");
  await expect(page.getByRole("status")).toContainText("Model saved and validated");

  await open(page, "Export…");
  await page.getByLabel("New output folder name").fill("browser-preview");
  await open(page, "Export");
  await expect(page.getByRole("dialog")).toContainText("Export written to");
  await expect(page.getByRole("dialog")).toContainText("Designated examples · 1 checked, 0 failed");
  await open(page, "Cancel");

  await open(page, "Create version…");
  await page.getByLabel("Version", { exact: true }).fill("1.1.0");
  await open(page, "Create version");
  await expect(page.getByRole("status")).toContainText("Draft version created");
  await expect(page.getByRole("complementary", { name: "Library and selection details" })).toContainText("1.1.0");
  await open(page, "Validate library");
  await expect(page.getByRole("status")).toContainText("passes its OTM LibraryModel schema");

  await page.getByRole("searchbox").fill("");
  await open(page, "New library");
  await page.getByLabel("Library path").fill("OTM/example/OtherLibrary_1_0_0.otm");
  await page.getByLabel("Namespace", { exact: true }).fill("https://example.org/model/other/v1");
  await page.getByLabel("Prefix", { exact: true }).fill("other-0100");
  await page.getByLabel("First core object").fill("AnotherObject");
  await open(page, "Create library");
  await expect(page.getByRole("heading", { name: "AnotherObject", exact: true })).toBeVisible();
  await open(page, "Summary");
  await open(page, "Add child…");
  await page.getByLabel("Name or literal").fill("SampleField");
  await open(page, "Validate and add");
  await expect(page.getByRole("table")).toContainText("SampleField");
  await open(page, "New object");
  await page.getByLabel("Name", { exact: true }).fill("NewType");
  await page.getByRole("combobox", { name: "Kind", exact: true }).selectOption("Simple");
  await open(page, "Create object");
  await expect(page.getByRole("heading", { name: "NewType", exact: true })).toBeVisible();
  expect(errors).toEqual([]);
});
