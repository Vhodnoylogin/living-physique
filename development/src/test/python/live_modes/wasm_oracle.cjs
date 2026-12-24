// JSON transport only; the pinned packaged C++/WASM Kernel performs evaluation.
"use strict";
const path = require("node:path");
const readline = require("node:readline");
(async () => {
  const plugin = process.argv[2];
  if (!plugin) throw new Error("Pinned plugin directory required");
  const { Kernel } = require(path.join(plugin, "workbench.js"));
  const kernel = await Kernel.create(require(path.join(plugin, "kernel.js")));
  for await (const line of readline.createInterface({ input: process.stdin })) {
    if (!line.trim()) continue;
    if (Buffer.byteLength(line) > 1048576) throw new Error("Request exceeds native bound");
    process.stdout.write(JSON.stringify(kernel.request(JSON.parse(line))) + "\n");
  }
})().catch(error => { console.error(error.stack); process.exitCode = 1; });
