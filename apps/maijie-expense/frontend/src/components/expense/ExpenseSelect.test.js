import assert from "node:assert/strict";
import { readdir, readFile } from "node:fs/promises";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

const expenseDirectory = fileURLToPath(new URL(".", import.meta.url));

async function vueFiles(directory) {
  const entries = await readdir(directory, { withFileTypes: true });
  const nested = await Promise.all(entries.map((entry) => {
    const target = path.join(directory, entry.name);
    if (entry.isDirectory()) return vueFiles(target);
    return entry.name.endsWith(".vue") ? [target] : [];
  }));
  return nested.flat();
}

test("all expense dropdowns use the shared custom select", async () => {
  for (const filename of await vueFiles(expenseDirectory)) {
    const source = await readFile(filename, "utf8");
    assert.doesNotMatch(source, /<select\b/i, `${path.basename(filename)} still contains a native select`);
  }
});

test("custom select supports an accessible teleported listbox and keyboard navigation", async () => {
  const source = await readFile(new URL("ExpenseSelect.vue", import.meta.url), "utf8");
  assert.match(source, /<Teleport to="body"[^>]*>/);
  assert.match(source, /role="listbox"/);
  assert.match(source, /role="option"/);
  assert.match(source, /ArrowDown/);
  assert.match(source, /ArrowUp/);
  assert.match(source, /Escape/);
  assert.match(source, /aria-expanded/);
});
