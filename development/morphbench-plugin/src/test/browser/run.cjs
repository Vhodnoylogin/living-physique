/* Actual Chromium + installed Morphbench plugin integration, without Skyrim.
 * Uses only DOM controls and the public MorphbenchAddon SDK in the real frame.
 * This isolated browser has its own profile and never attaches to user tabs.
 */
"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const crypto = require("node:crypto");

const root = path.resolve(__dirname, "../../..");
const args = {};
for (let i = 2; i < process.argv.length; i += 2) {
  assert.ok(process.argv[i].startsWith("--") && process.argv[i + 1], "Use --name value pairs");
  args[process.argv[i].slice(2)] = process.argv[i + 1];
}
const host = args.url || "http://127.0.0.1:55572";
assert.match(host, /^http:\/\/127\.0\.0\.1:\d+\/?$/, "Only an explicit private loopback host is allowed");
const archive = path.resolve(args.zip || path.join(root, require("./paths.cjs").archive));
const output = path.resolve(args.output || "target/evidence/results");
require("./paths.cjs").checkEvidence(output);

const playwright = require(args.playwright || process.env.LP_PLAYWRIGHT ||
  "playwright");
const chrome = args.chrome || process.env.LP_CHROME;
const sha = data => crypto.createHash("sha256").update(data).digest("hex");
const write = (filename, value) => fs.writeFileSync(path.join(output, filename), JSON.stringify(value, null, 2) + "\n");
fs.mkdirSync(output, {recursive: true});
const report = {
  schema: 1, kind: "actual-browser-morphbench-integration", started: new Date().toISOString(),
  host, archive, archiveSha256: sha(fs.readFileSync(archive)),
  actualBrowserExecuted: false, gameLaunched: false, mo2FilesWritten: false,
  tests: [], profiles: [], console: [], pageErrors: [], failedRequests: [], failedResponses: [],
};

async function http(route, body, raw = false) {
  const response = await fetch(host + route, body === undefined ? {} : {
    method: "POST", headers: {"Content-Type": raw ? "application/zip" : "application/json"},
    body: raw ? body : JSON.stringify(body),
  });
  const result = await response.json();
  assert.ok(response.ok, `${route}: ${response.status} ${JSON.stringify(result)}`);
  return result;
}

async function run() {
  const registry = await http("/api/addons");
  const current = registry.addons.find(item => item.id === "living-physique");
  if (current) {
    await http("/api/addons/enabled", {id: current.id, enabled: false});
    await http("/api/addons/update", fs.readFileSync(archive), true);
    await http("/api/addons/enabled", {id: current.id, enabled: true});
  } else {
    await http("/api/addons/load", {path: archive});
  }
  const installed = (await http("/api/addons")).addons.find(item => item.id === "living-physique");
  assert.ok(installed?.enabled && installed.compatible);
  report.plugin = installed;
  const buildPath = path.join(path.dirname(archive), "build-report.json");
  if (fs.existsSync(buildPath)) {
    const build = JSON.parse(fs.readFileSync(buildPath));
    assert.equal(build.archiveSha256, report.archiveSha256);
    report.source = build.source;
    report.wasm = build.wasm || build.compiler;
    report.assets = build.assets || build.files;
  }
  const context = await playwright.chromium.launchPersistentContext(path.join(output, "chromium-profile"), {
    executablePath: chrome, headless: true, viewport: {width: 1920, height: 1080},
    args: ["--enable-unsafe-swiftshader"],
  });
  try {
    report.browser = context.browser()?.version() || "Chromium persistent context";
    const page = context.pages()[0] || await context.newPage();
    page.on("console", message => report.console.push({type: message.type(), text: message.text()}));
    page.on("pageerror", error => report.pageErrors.push(error.stack || String(error)));
    page.on("requestfailed", request => report.failedRequests.push({url: request.url(), error: request.failure()?.errorText}));
    page.on("response", response => {if(response.status() >= 400)report.failedResponses.push({url: response.url(), status: response.status()});});
    await page.goto(host + "/", {waitUntil: "networkidle"});
    await page.locator("#addon-tab-living-physique").click();
    const iframe = page.locator("iframe.addon-frame");
    await iframe.waitFor({state: "visible"});
    const frame = await (await iframe.elementHandle()).contentFrame();
    await frame.waitForFunction(() => document.getElementById("status")?.textContent.includes("WebAssembly готово"), null, {timeout: 30000});
    report.actualBrowserExecuted = true;
    report.frameSandbox = await iframe.getAttribute("sandbox");
    assert.equal(report.frameSandbox, "allow-scripts");
    report.frameUrl = frame.url();
    const asset = await fetch(frame.url());
    report.frameCsp = asset.headers.get("content-security-policy");
    assert.ok(report.frameCsp.includes("'wasm-unsafe-eval'") && report.frameCsp.includes("connect-src 'none'"));
    assert.ok(!report.frameCsp.includes("'unsafe-eval'"));
    const sdk = (method, params = {}) => frame.evaluate(async ({method, params}) => MorphbenchAddon.request(method, params), {method, params});
    report.hostInfo = await sdk("host.info");
    const mainBefore = {scene: await sdk("scene.get"), morphs: await sdk("morphs.get")};
    async function idle(allowError = false) {
      await frame.waitForFunction(() => {
        const status = document.getElementById("status"), open = document.getElementById("open");
        return status && open && !open.disabled && !status.textContent.startsWith("Выполняется");
      }, null, {timeout: 30000});
      const status = await frame.locator("#status").textContent();
      if (!allowError) assert.equal(await frame.locator("#status").evaluate(item => item.classList.contains("error")), false, status);
      return status;
    }
    async function click(id, allowError = false) {await frame.locator("#" + id).click(); return idle(allowError);}
    async function select(id, value) {await frame.locator("#" + id).selectOption(value); await idle();}
    async function snapshot(filename) {
      await click("export");
      const data = JSON.parse(await frame.locator("#report").inputValue());
      write(filename, data); return data;
    }
    async function geometrySignature(preview) {
      return frame.evaluate(async preview => {
        const scene = await MorphbenchAddon.request("previews.scene.get", {preview});
        const signatures = [];
        for (const shape of scene.shapes) {
          const data = await MorphbenchAddon.request("previews.geometry", {preview, shape: shape.name});
          let sum = 0, squareSum = 0, maxFromRest = 0;
          for (let i = 0; i < data.vertices.length; i++) {
            sum += data.vertices[i]; squareSum += data.vertices[i] * data.vertices[i];
            maxFromRest = Math.max(maxFromRest, Math.abs(data.vertices[i] - data.baseVertices[i]));
          }
          signatures.push({name: shape.name, coordinates: data.vertices.length, sum, squareSum, maxFromRest});
        }
        return signatures;
      }, preview);
    }
    const models = [
      ["himbo", "HIMBO-5.8/malebody_1.nif"], ["cbbe", "CBBE-2.0.3/femalebody_1.nif"],
      ["3ba", "3BA-2.48/femalebody_1.nif"], ["bhunp", "BHUNP-3.34-NeverNude/femalebody_1.nif"],
    ];
    for (const [profile, model] of models) {
      await select("profile", profile); await select("model", model); await click("reset");
      await click("open");
      const previews = (await sdk("previews.list")).previews;
      assert.equal(previews.length, 2);
      const left = previews[0].preview, right = previews[1].preview;
      const baselineBefore = await geometrySignature(left);
      assert.ok(baselineBefore.every(shape => shape.maxFromRest === 0));
      await frame.locator("#activity").selectOption("swim");
      await frame.locator("#units").fill("600"); await frame.locator("#trainingDays").fill("30");
      await click("repeat");
      await click("geometry");
      const trained = await snapshot(profile + "-trained.json");
      assert.equal(trained.model, model);
      assert.equal(trained.geometry.resource, model);
      assert.ok(Object.values(trained.result.regions).every(region => region.condition > 0 && region.condition <= 1));
      assert.ok(Object.values(trained.result.regions).every(region => region.dailyLoad >= 0 && region.dailyLoad <= 1));
      assert.ok(Object.values(trained.result.morphs).some(value => value > 0));
      const definition = trained.config.profiles.find(item => item.id === profile);
      const rules = definition.schema === 2 ? definition.outputs : definition.morphs;
      for (const [name, value] of Object.entries(trained.result.morphs)) {
        const rule = rules.find(item => item.name === name);
        // The kernel clamps against the authored bounds before returning a float.
        assert.ok(rule && Number.isFinite(value) && value === Math.fround(value) &&
          value >= Math.fround(rule.minimum) && value <= Math.fround(rule.maximum),
          `${profile}/${name} returned ${value} outside its float bounds`);
      }
      assert.ok(trained.geometry.shapes.some(shape => shape.changed > 0 && shape.maxDisplacement > 0));
      assert.deepEqual((await sdk("previews.morphs.get", {preview: left})).values, {});
      assert.deepEqual(await geometrySignature(left), baselineBefore);
      const actualRight = (await sdk("previews.morphs.get", {preview: right})).values;
      for (const [name, value] of Object.entries(trained.result.morphs)) assert.equal(actualRight[name] || 0, value);
      await page.screenshot({path: path.join(output, profile + "-trained.png"), fullPage: false});
      await click("roundtrip");
      const roundtrip = await snapshot(profile + "-roundtrip.json");
      assert.deepEqual(roundtrip.state, trained.state);
      await frame.locator("#restDays").fill("60"); await click("rest"); await click("geometry");
      const rested = await snapshot(profile + "-rested.json");
      assert.equal(rested.model, model);
      assert.equal(rested.geometry.resource, model);
      assert.ok(Object.values(rested.result.regions).every(region => region.condition < 0 && region.condition >= -1));
      assert.ok(Object.values(rested.result.morphs).some(value => value < 0));
      assert.ok(rested.geometry.shapes.some(shape => shape.changed > 0 && shape.maxDisplacement > 0));
      assert.deepEqual((await sdk("previews.morphs.get", {preview: left})).values, {});
      assert.deepEqual(await geometrySignature(left), baselineBefore);
      await page.screenshot({path: path.join(output, profile + "-rested.png"), fullPage: false});
      await click("close"); assert.deepEqual((await sdk("previews.list")).previews, []);
      const closed = await snapshot(profile + "-closed.json");
      assert.equal(closed.geometry, null);
      assert.equal(closed.model, null);
      assert.equal(closed.previewApplied, null);
      report.profiles.push({profile, model, passed: true,
        trainingDay: trained.result.day, restDay: rested.result.day,
        trainedConditions: Object.fromEntries(Object.entries(trained.result.regions).map(([k,v]) => [k,v.condition])),
        restedConditions: Object.fromEntries(Object.entries(rested.result.regions).map(([k,v]) => [k,v.condition])),
        trainedGeometry: trained.geometry, restedGeometry: rested.geometry,
        baselineUnchanged: true, stateRoundtripExact: true, stateBytes: trained.state.length});
      process.stdout.write(profile + ": trained, geometry, unchanged baseline, exact state roundtrip, below-baseline rest, closed\n");
    }
    await select("profile", "himbo"); await select("model", "HIMBO-5.8/malebody_1.nif");
    await click("open"); await click("geometry");
    const previousGeometry = await snapshot("geometry-before-model-change.json");
    assert.equal(previousGeometry.geometry.resource, "HIMBO-5.8/malebody_1.nif");
    await select("model", "CBBE-2.0.3/femalebody_1.nif");
    const changedModel = await snapshot("geometry-after-model-change.json");
    assert.equal(changedModel.geometry, null); assert.equal(changedModel.model, null);
    assert.equal(changedModel.selectedModel, "CBBE-2.0.3/femalebody_1.nif");
    await select("model", "HIMBO-5.8/malebody_1.nif"); await click("open");
    const reopened = await snapshot("geometry-after-reopen.json");
    assert.equal(reopened.geometry, null); assert.equal(reopened.model, "HIMBO-5.8/malebody_1.nif");
    await click("geometry");
    const fresh = await snapshot("geometry-fresh-after-reopen.json");
    assert.equal(fresh.geometry.resource, "HIMBO-5.8/malebody_1.nif");
    assert.notEqual(fresh.geometry.epoch, previousGeometry.geometry.epoch);
    await click("close");
    const closedAgain = await snapshot("geometry-after-close.json");
    assert.equal(closedAgain.geometry, null); assert.equal(closedAgain.model, null);
    report.tests.push({name: "geometry export invalidated after close, model change and reopen; fresh measurement bound to new epoch", passed: true});
    await select("model", "CBBE-2.0.3/femalebody_1.nif");
    const rejected = await click("open", true);
    assert.match(rejected, /нет морфов/);
    assert.deepEqual((await sdk("previews.list")).previews, []);
    report.tests.push({name: "wrong-family model rejected before morph writes; staged previews cleaned", passed: true, status: rejected});
    const mainAfter = {scene: await sdk("scene.get"), morphs: await sdk("morphs.get")};
    assert.deepEqual(mainAfter, mainBefore);
    report.tests.push({name: "main model and morphs unchanged", passed: true});
    assert.deepEqual(report.pageErrors, []);
    const fatal = report.console.filter(item => item.type === "error" && /WebAssembly|wasm|CompileError|LinkError|RuntimeError|Content Security|Refused to/i.test(item.text));
    assert.deepEqual(fatal, []);
    assert.deepEqual(report.failedRequests, []);
    assert.deepEqual(report.failedResponses, []);
    report.tests.push({name: "real browser CSP allows embedded WASM with opaque sandbox and no network failures", passed: true});
    report.passed = true;
  } finally {
    await context.close();
  }
}
run().catch(error => {report.passed = false; report.error = error.stack || String(error); process.exitCode = 1;})
  .finally(() => {
    report.finished = new Date().toISOString(); write("browser.json", report);
    const target = path.join(root, "target/test-results"); fs.mkdirSync(target, {recursive: true});
    fs.writeFileSync(path.join(target, "browser.json"), JSON.stringify(report, null, 2) + "\n");
    process.stdout.write(JSON.stringify({passed: report.passed, profiles: report.profiles.length, report: path.join(output, "browser.json"), error: report.error || null}, null, 2) + "\n");
  });
