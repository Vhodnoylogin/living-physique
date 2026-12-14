/* Replay retained native numerical receipts through the packaged public Kernel API. */
"use strict";
const assert = require("node:assert/strict");
const crypto = require("node:crypto");
const fs = require("node:fs");
const path = require("node:path");
const [plugin, inputs, expected, reportPath] = process.argv.slice(2).map(value => path.resolve(value));
if (!reportPath) throw new Error("Usage: node projection-regression.cjs <plugin> <requests.jsonl> <native-replies.jsonl> <report.json>");
const hash = filename => crypto.createHash("sha256").update(fs.readFileSync(filename)).digest("hex");
const rows = filename => fs.readFileSync(filename, "utf8").trim().split(/\r?\n/).map(line => JSON.parse(line));
const bits = value => { const bytes = Buffer.alloc(4); bytes.writeFloatLE(value); return bytes.readUInt32LE(); };

(async () => {
  const requests = rows(inputs), replies = rows(expected);
  assert.equal(requests.length, replies.length);
  const { Kernel } = require(path.join(plugin, "workbench.js"));
  const kernel = await Kernel.create(require(path.join(plugin, "kernel.js")));
  let values = 0;
  for (let index = 0; index < requests.length; ++index) {
    const actual = kernel.request(requests[index]);
    assert.equal(replies[index].ok, true, `reference ${index} failed`);
    assert.deepEqual(Object.keys(actual.morphs).sort(), Object.keys(replies[index].morphs).sort());
    for (const [name, value] of Object.entries(replies[index].morphs)) {
      assert.ok(Number.isFinite(actual.morphs[name]) && Number.isFinite(value), `request ${index}, ${name} is nonfinite`);
      assert.equal(bits(actual.morphs[name]), bits(value), `request ${index}, ${name}`);
      ++values;
    }
  }
  const report = { schema: 1, passed: true, requests: requests.length, float32Values: values,
    bitEqual: true, inputs, inputsSha256: hash(inputs), reference: expected, referenceSha256: hash(expected),
    kernelSha256: hash(path.join(plugin, "kernel.js")), source: JSON.parse(fs.readFileSync(path.join(plugin, "source.json"), "utf8")),
    scope: "Packaged public Kernel.request numerical replay; no browser, engine, game or provider calls." };
  fs.mkdirSync(path.dirname(reportPath), { recursive: true });
  fs.writeFileSync(reportPath, JSON.stringify(report, null, 2) + "\n");
  console.log(JSON.stringify({ passed: true, requests: requests.length, float32Values: values, bitEqual: true, report: reportPath }));
})().catch(error => { console.error(error.stack); process.exitCode = 1; });
