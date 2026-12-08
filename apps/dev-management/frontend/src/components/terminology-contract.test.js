import assert from "node:assert/strict";
import { readdir, readFile } from "node:fs/promises";
import test from "node:test";
import { fileURLToPath } from "node:url";

const sourceRoot = fileURLToPath(new URL("../", import.meta.url));
const legacyBusinessTerms = ["需求管理", "软件缺陷", "缺陷类型", "缺陷阶段"];

async function runtimeSourceFiles(directory) {
  const entries = await readdir(directory, { withFileTypes: true });
  const nestedFiles = await Promise.all(entries.map(async (entry) => {
    const path = `${directory}/${entry.name}`;
    if (entry.isDirectory()) return runtimeSourceFiles(path);
    if (!/\.(?:js|vue)$/.test(entry.name) || entry.name.endsWith(".test.js")) return [];
    return [path];
  }));
  return nestedFiles.flat();
}

test("runtime UI source uses hardware and software requirement terminology", async () => {
  const violations = [];
  for (const path of await runtimeSourceFiles(sourceRoot)) {
    const source = await readFile(path, "utf8");
    for (const term of legacyBusinessTerms) {
      if (source.includes(term)) violations.push(`${path.slice(sourceRoot.length + 1)}: ${term}`);
    }
  }

  assert.deepEqual(violations, []);
});
