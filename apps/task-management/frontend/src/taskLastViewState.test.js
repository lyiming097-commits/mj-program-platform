import assert from "node:assert/strict";
import test from "node:test";
import { loadTaskLastView, saveTaskLastView } from "./taskLastViewState.js";

function installStorage(t) {
  const previousWindow = globalThis.window;
  const entries = new Map();
  globalThis.window = { localStorage: {
    getItem: (key) => entries.get(key) ?? null,
    setItem: (key, value) => entries.set(key, value),
  } };
  t.after(() => {
    if (previousWindow === undefined) delete globalThis.window;
    else globalThis.window = previousWindow;
  });
  return entries;
}

test("remembers the last fixed or custom view independently for each user", (t) => {
  installStorage(t);
  assert.equal(loadTaskLastView("new-user"), null);
  for (const view of ["personal", "archive", "department", "company", "others", "todo_timeline", "custom:20"]) {
    assert.equal(saveTaskLastView("user-1", view), true);
    assert.equal(loadTaskLastView("user-1"), ["others", "todo_timeline"].includes(view) ? "personal" : view);
    assert.equal(loadTaskLastView("user-2"), null);
  }
  saveTaskLastView("user-2", "personal");
  assert.equal(loadTaskLastView("user-1"), "custom:20");
  assert.equal(loadTaskLastView("user-2"), "personal");
});

test("ignores invalid records and refuses invalid views or missing identities", (t) => {
  const entries = installStorage(t);
  const key = "mj-program-platform:page-state:v1:task-management:last-view:user";
  for (const value of ["{", "null", JSON.stringify({ schemaVersion: 2, view: "personal" }), JSON.stringify({
    schemaVersion: 1, view: "custom:invalid",
  })]) {
    entries.set(key, value);
    assert.equal(loadTaskLastView("user"), null);
  }
  assert.equal(saveTaskLastView("", "personal"), false);
  assert.equal(saveTaskLastView("user", "invalid"), false);
});

test("storage failures leave the existing entry behavior available", (t) => {
  installStorage(t);
  Object.defineProperty(globalThis.window, "localStorage", {
    get: () => { throw new Error("Storage blocked"); },
  });
  assert.equal(loadTaskLastView("user"), null);
  assert.equal(saveTaskLastView("user", "personal"), false);
});
