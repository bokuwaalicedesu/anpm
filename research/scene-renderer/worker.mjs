// Trusted controller. sandbox.py runs this program once inside an ephemeral OS jail.
// Model source is an opaque string here. Only Chromium's dedicated worker imports it.
import { readFile } from "node:fs/promises";
import { performance } from "node:perf_hooks";
import { chromium } from "playwright";
import { PNG } from "pngjs";

const ORIGIN = "https://anpm-render.invalid";
const MAX_SOURCE = 128 * 1024;
const MAX_PIXELS = 2_097_152;
const html = '<!doctype html><meta charset="utf-8"><style>html,body{margin:0}canvas{display:block}</style><canvas></canvas><script type="module" src="/viewer.mjs"></script>';
const csp = "default-src 'none'; script-src 'self'; worker-src 'self'; style-src 'unsafe-inline'; connect-src 'none'; img-src 'none'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'";

function validate(job) {
  if (!job || typeof job !== "object") throw new Error("Missing render job");
  const { width = 1024, height = 768, backend = "software", probe = false, source } = job;
  if (![width, height].every(n => Number.isInteger(n) && n > 0 && n <= 2048) || width * height > MAX_PIXELS) {
    throw new Error("Invalid render dimensions");
  }
  if (!["software", "hardware"].includes(backend) || typeof probe !== "boolean") throw new Error("Invalid render mode");
  if (!probe && (typeof source !== "string" || !source.trim() || Buffer.byteLength(source) > MAX_SOURCE)) {
    throw new Error("Missing or oversized module source");
  }
  if (probe && source) throw new Error("Capability probes do not load scene code");
  return { width, height, backend, probe, source: source ?? "" };
}

function pixels(buffer, width, height) {
  const png = PNG.sync.read(buffer, { checkCRC: true });
  if (png.width !== width || png.height !== height || png.data.length !== width * height * 4) {
    throw new Error("Capture dimensions differ from requested canvas");
  }
  const first = [...png.data.subarray(0, 4)];
  const min = [...first], max = [...first];
  let changed = 0, visible = 0;
  for (let i = 0; i < png.data.length; i += 4) {
    let same = true;
    for (let c = 0; c < 4; c++) {
      const value = png.data[i+c];
      min[c] = Math.min(min[c], value);
      max[c] = Math.max(max[c], value);
      if (value !== first[c]) same = false;
    }
    if (!same) changed++;
    if (png.data[i+3]) visible++;
  }
  return { uniform: changed === 0, fully_transparent: visible === 0,
           pixels_different_from_corner: changed, total: width * height, min_rgba: min, max_rgba: max };
}

async function readJob() {
  const parts = [];
  let total = 0;
  for await (const chunk of process.stdin) {
    total += chunk.length;
    // Escaping all UTF-8 as JSON unicode literals can expand the wire representation.
    if (total > MAX_SOURCE * 6 + 2048) throw new Error("Job exceeds input limit");
    parts.push(chunk);
  }
  return validate(JSON.parse(Buffer.concat(parts).toString("utf8")));
}

function take(list, message) {
  if (list.length < 16) list.push(String(message).slice(0, 2048));
}

async function run(job) {
  const {width, height, backend, probe} = job;
  const consoleErrors = [], warnings = [], pageErrors = [], blocked = [];
  const report = { status: "browser_launch", requested_backend: backend, width, height, probe,
                   console_errors: consoleErrors, console_warnings: warnings, page_errors: pageErrors,
                   blocked_requests: blocked, timing_ms: {} };
  const then = performance.now();
  const elapsed = start => Math.round((performance.now() - start) * 1000) / 1000;
  let browser;
  try {
    if (process.env.ANPM_SCENE_JAIL !== "1" || !process.env.CHROMIUM_PATH) throw new Error("Use sandbox.py to launch the renderer");
    const flags = ["--disable-background-networking", "--disable-extensions", "--disable-sync",
                   "--js-flags=--max-old-space-size=192"];
    if (backend === "software") flags.push("--use-gl=angle", "--use-angle=swiftshader", "--enable-unsafe-swiftshader");
    browser = await chromium.launch({
      headless: true, executablePath: process.env.CHROMIUM_PATH, timeout: 8000, args: flags,
      chromiumSandbox: process.env.ANPM_BROWSER_SANDBOX !== "outer",
    });
    report.chromium = browser.version();
    report.timing_ms.browser_start = elapsed(then);
    const context = await browser.newContext({ viewport: {width, height}, deviceScaleFactor: 1,
      acceptDownloads: false, serviceWorkers: "block", permissions: [] });
    const [viewer, engine] = await Promise.all(["viewer", "engine"].map(name =>
      readFile(new URL("./dist/" + name + ".mjs", import.meta.url))));
    const resources = new Map([
      [ORIGIN + "/", ["text/html; charset=utf-8", html]],
      [ORIGIN + "/viewer.mjs", ["text/javascript; charset=utf-8", viewer]],
      [ORIGIN + "/engine.mjs", ["text/javascript; charset=utf-8", engine]],
    ]);
    if (!probe) resources.set(ORIGIN + "/generated.mjs", ["text/javascript; charset=utf-8", job.source]);
    await context.route("**/*", async route => {
      const req = route.request();
      const asset = req.method() === "GET" && resources.get(req.url());
      if (!asset) {
        take(blocked, req.url());
        return route.abort("blockedbyclient").catch(() => {});
      }
      return route.fulfill({status: 200, headers: { "content-type": asset[0],
        "content-security-policy": csp, "cache-control": "no-store", "x-content-type-options": "nosniff" },
        body: asset[1]}).catch(() => {});
    });
    const page = await context.newPage();
    page.on("pageerror", e => take(pageErrors, e.message));
    page.on("console", msg => {
      if (msg.type() === "error") take(consoleErrors, msg.text());
      if (msg.type() === "warning") take(warnings, msg.text());
    });
    report.status = "viewer_load";
    await page.goto(ORIGIN + "/", { waitUntil: "load", timeout: 5000 });
    const startScene = performance.now();
    report.status = "scene_execution";
    let timer;
    const timeout = new Promise((_, reject) => {
      timer = setTimeout(() => reject(new Error("Scene execution timed out")), 8500);
    });
    let result;
    try {
      result = await Promise.race([page.evaluate(job => window.startSceneJob(job), {width, height, probe}), timeout]);
    } finally {
      clearTimeout(timer);
    }
    Object.assign(report, result.report);
    report.timing_ms.scene = elapsed(startScene);
    if (!result.ok) return {ok: false, report};
    if (backend === "software" && report.backend !== "software") throw new Error("Software backend could not be verified");
    if (pageErrors.length || consoleErrors.length || blocked.length) {
      report.status = "browser_error";
      throw new Error("Page reported an error or requested a blocked resource");
    }
    if (probe) return {ok: true, report};
    const capture = performance.now();
    report.status = "canvas_capture";
    const png = await page.locator("canvas").screenshot({type: "png", timeout: 4000, omitBackground: true});
    report.pixels = pixels(png, width, height);
    report.png_bytes = png.length;
    report.timing_ms.capture_and_pixel_check = elapsed(capture);
    const blank = report.pixels.uniform || report.pixels.fully_transparent;
    report.status = blank ? "uniform_image" : "rendered";
    return {ok: !blank, report, png_base64: png.toString("base64")};
  } catch (error) {
    report.error = String(error?.message ?? error).slice(0, 2048);
    if (report.status === "scene_execution" && report.error === "Scene execution timed out") report.status = "timeout";
    return {ok: false, report};
  } finally {
    await browser?.close().catch(() => {});
    report.timing_ms.total = elapsed(then);
  }
}

try {
  const result = await run(await readJob());
  process.exitCode = result.ok ? 0 : 1;
  process.stdout.write(JSON.stringify(result) + "\n");
} catch (error) {
  process.exitCode = 1;
  process.stdout.write(JSON.stringify({ok: false, report: {status: "invalid_job", error: String(error.message).slice(0, 2048)}}) + "\n");
}
