// Run against an already started local Studio. Playwright is a test-only dependency.
const assert = require("node:assert/strict");
const { chromium, firefox, webkit } = require("playwright");

async function main() {
  const root = new URL(process.argv[2]);
  assert.equal(root.protocol, "http:");
  assert.equal(root.hostname, "127.0.0.1");
  const engine = process.env.STUDIO_BROWSER || "chromium";
  const browserType = {chromium, firefox, webkit}[engine];
  assert.ok([chromium, firefox, webkit].includes(browserType), "Unknown STUDIO_BROWSER");
  const browser = await browserType.launch(
    engine === "chromium" ? {executablePath: process.env.CHROMIUM_PATH} : {}
  );
  try {
    const page = await browser.newPage();
    page.setDefaultTimeout(120000);
    const errors = [];
    page.on("pageerror", error => errors.push(error.message));
    await page.route("**/*", route =>
      new URL(route.request().url()).origin === root.origin ? route.continue() : route.abort());
    await page.goto(root.href, {waitUntil:"domcontentloaded"});
    await page.waitForLoadState("networkidle", {timeout:12000}).catch(() => {});
    for (const width of [1280, 900, 800, 768, 420, 390, 360, 320]) {
      await page.setViewportSize({width, height: 800});
      await page.waitForFunction(w => window.innerWidth === w, width);
      await page.evaluate(() => new Promise(resolve =>
        requestAnimationFrame(() => requestAnimationFrame(resolve))));
      const layout = await page.evaluate(() => {
        const controls = Array.from(document.querySelectorAll("button,select,input,textarea"))
          .filter(item => item.offsetWidth && item.offsetHeight);
        return {
          page: document.documentElement.scrollWidth,
          count: controls.length,
          outside: controls.filter(item => {
            const box = item.getBoundingClientRect();
            return box.left < -1 || box.right > window.innerWidth + 1;
          }).map(item => item.id || item.textContent.trim().slice(0, 40))
        };
      });
      assert.ok(layout.count > 0, "No controls rendered");
      assert.equal(layout.page, width, "Unexpected horizontal page scroll at " + width);
      assert.deepEqual(layout.outside, [], "Offscreen controls at " + width);
    }
    const unlabelled = await page.locator("input,select,textarea").evaluateAll(fields =>
      fields.filter(field => field.type !== "hidden" && !field.labels?.length &&
        !field.getAttribute("aria-label") && !field.getAttribute("aria-labelledby"))
        .map(field => field.id || field.tagName));
    assert.deepEqual(unlabelled, [], "Missing label");
    // With guides enabled the download must be the exact clean PNG returned
    // with this preview. Saving must work even if Studio goes offline.
    const waitReady = () => page.waitForFunction(() =>
      !document.getElementById("download").disabled, null, {timeout: 120000});
    const download = page.locator("#download");
    await waitReady();
    const rendered = page.waitForResponse(r =>
      r.url().endsWith("/api/render") && r.request().postDataJSON().safe_zones,
      {timeout: 120000});
    await page.locator("#safe").check();
    assert.equal(await download.isDisabled(), true);
    const data = await (await rendered).json();
    assert.notEqual(data.clean, data.image);
    await waitReady();
    assert.equal(await page.locator("#preview").getAttribute("src"), data.image);
    let attempts = 0;
    await page.route("**/api/render", route => { attempts++; return route.abort(); });
    const nextFile = page.waitForEvent("download", {timeout: 10000});
    await download.click();
    const file = await nextFile;
    const bytes = await require("node:fs/promises").readFile(await file.path());
    assert.deepEqual(bytes, Buffer.from(data.clean.split(",")[1], "base64"));
    assert.equal(attempts, 0);
    await page.locator("#title").fill("Revised title");
    assert.equal(await download.isDisabled(), true);
    await page.locator("#retry").waitFor({state:"visible"});
    assert.equal(attempts, 1);
    assert.equal(await download.isDisabled(), true);
    await page.unroute("**/api/render");
    await page.locator("#retry").click();
    await waitReady();
    assert.notEqual(await page.locator("#preview").getAttribute("src"), data.image);
    assert.equal(await page.locator("#retry").isVisible(), false);

    // Hold an earlier response until a newer edit is pending.
    let release;
    const gate = new Promise(resolve => { release = resolve; });
    const requests = [];
    await page.route("**/api/render", async route => {
      const title = route.request().postDataJSON().title;
      requests.push(title);
      if (title === "Old") await gate;
      const analysis = {...data.analysis, verdict: title};
      await route.fulfill({json:{...data, analysis}});
    });
    const started = page.waitForRequest(r => r.url().endsWith("/api/render"));
    await page.locator("#title").fill("Old");
    await started;
    await page.locator("#title").fill("New");
    release();
    await waitReady();
    assert.deepEqual(requests, ["Old", "New"]);
    assert.match(await page.locator("#verdict").textContent(), /New/);
    assert.deepEqual(errors, []);
    console.log("Studio passed at eight widths");
  } finally {
    await browser.close();
  }
}

main().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
