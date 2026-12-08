import assert from "node:assert/strict";
import test from "node:test";

import { canContainKind, normalizeTaskTitle } from "./taskData.js";

test("task titles are preserved without client-side truncation", () => {
  for (const character of ["任", "1"]) {
    const title = character.repeat(12_000);
    assert.equal(normalizeTaskTitle(title), title);
  }
});

test("task nodes can contain both text and task nodes", () => {
  assert.equal(canContainKind("task", "category"), true);
  assert.equal(canContainKind("task", "task"), true);
});
