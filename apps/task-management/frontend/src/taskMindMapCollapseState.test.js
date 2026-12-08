import assert from "node:assert/strict";
import test from "node:test";
import {
  captureTaskMindMapCollapseState,
  loadPersonalWorkCollapseState,
  loadTaskMindMapCollapseState,
  restoreTaskMindMapCollapsedIds,
  saveTaskMindMapCollapseState,
} from "./taskMindMapCollapseState.js";
import { initialCollapsedTreeNodeIds } from "./treeLayout.js";

const tree = {
  id: "scope-root:personal", fixedRoot: true,
  children: [{
    id: "category:1",
    children: [{
      id: "task:position-1", taskId: "shared-task",
      children: [{ id: "category:2", children: [{ id: "task:child" }] }],
    }, {
      id: "task:position-2", taskId: "shared-task",
      children: [{ id: "task:other-child" }],
    }],
  }],
};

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

test("first entry uses the existing one-level defaults", () => {
  const initial = initialCollapsedTreeNodeIds(tree);
  assert.deepEqual([...restoreTaskMindMapCollapsedIds(tree, initial, null)], initial);
  assert.equal(initial.includes("scope-root:personal"), false);
});

test("restores hidden descendants and treats linked task occurrences independently", () => {
  const collapsed = new Set(["category:1", "task:position-2"]);
  const saved = captureTaskMindMapCollapseState(tree, collapsed);
  assert.deepEqual(new Set(saved.expandedNodeIds), new Set(["scope-root:personal", "task:position-1", "category:2"]));
  assert.deepEqual(restoreTaskMindMapCollapsedIds(tree, initialCollapsedTreeNodeIds(tree), saved), collapsed);
});

test("remembers a collapsed root and defaults new branches without restoring deleted IDs", () => {
  const saved = captureTaskMindMapCollapseState(tree, new Set(["scope-root:personal", "task:position-2"]));
  const updated = structuredClone(tree);
  updated.children[0].children.pop();
  updated.children.push({ id: "category:new", children: [{ id: "task:new" }] });
  const restored = restoreTaskMindMapCollapsedIds(updated, initialCollapsedTreeNodeIds(updated), saved);
  assert.equal(restored.has("scope-root:personal"), true);
  assert.equal(restored.has("category:new"), true);
  assert.equal(restored.has("category:1"), false);
  assert.equal(restored.has("task:position-2"), false);
});

test("does not persist temporary editors or the invisible forest container", () => {
  const saved = captureTaskMindMapCollapseState({
    id: "forest", hidden: true,
    children: [tree, { id: "temporary-parent", children: [{ id: "draft", quickCreate: true }] }],
  }, new Set());
  assert.equal(saved.expandedNodeIds.includes("forest"), false);
  assert.equal(saved.expandedNodeIds.includes("temporary-parent"), false);
  assert.equal(saved.expandedNodeIds.includes("draft"), false);
});

test("persists by user and exact view projection, including empty states", (t) => {
  installStorage(t);
  const saved = captureTaskMindMapCollapseState(tree, new Set(["category:1"]));
  saved.timelineMonth = "2026-10";
  saved.timelineWeek = "2026-W41";
  saved.timelineDay = "2026-10-09";
  saved.calendarStart = "2026-11-02";
  saved.personalTaskMode = "incoming";
  assert.equal(saveTaskMindMapCollapseState("user-1", "personal:user-1", saved), true);
  assert.deepEqual(loadTaskMindMapCollapseState("user-1", "personal:user-1"), saved);
  assert.equal(loadTaskMindMapCollapseState("user-2", "personal:user-1"), null);
  assert.equal(loadTaskMindMapCollapseState("user-1", "custom:20:user-1"), null);
  assert.equal(loadTaskMindMapCollapseState("user-1", "company"), null);
  const empty = { expandedNodeIds: [], collapsedNodeIds: [] };
  saveTaskMindMapCollapseState("user-1", "custom:20:user-1", empty);
  assert.deepEqual(loadTaskMindMapCollapseState("user-1", "custom:20:user-1"), empty);
  assert.deepEqual(loadTaskMindMapCollapseState("user-1", "personal:user-1"), saved);
  saveTaskMindMapCollapseState("user-1", "personal:user-1:task-groups:all", empty);
  saveTaskMindMapCollapseState("user-1", "personal:user-1:task-groups:incoming", saved);
  assert.deepEqual(loadTaskMindMapCollapseState("user-1", "personal:user-1:task-groups:all"), empty);
  assert.deepEqual(loadTaskMindMapCollapseState("user-1", "personal:user-1:task-groups:incoming"), saved);
  saveTaskMindMapCollapseState("user-1", "personal:user-1", { ...saved, personalTaskMode: "long" });
  assert.equal(loadTaskMindMapCollapseState("user-1", "personal:user-1").personalTaskMode, "long");
  saveTaskMindMapCollapseState("user-1", "personal:user-1", { ...saved, personalTaskMode: "memo", memoSelected: true });
  assert.equal(loadTaskMindMapCollapseState("user-1", "personal:user-1").personalTaskMode, "memo");
  assert.equal(loadTaskMindMapCollapseState("user-1", "personal:user-1").memoSelected, true);
});

test("restores outgoing and archive entry selection with independent folding", (t) => {
  installStorage(t);
  const outgoing = { expandedNodeIds: ["outgoing:person:other"], collapsedNodeIds: ["outgoing:person:unassigned"] };
  const archived = { expandedNodeIds: [], collapsedNodeIds: ["archived:root"] };
  saveTaskMindMapCollapseState("me", "personal:me:task-groups:outgoing", outgoing);
  saveTaskMindMapCollapseState("me", "personal:me:task-groups:archived", archived);
  for (const personalTaskMode of ["outgoing", "archived"]) {
    const saved = { expandedNodeIds: ["todo-timeline:root"], collapsedNodeIds: [], personalTaskMode };
    saveTaskMindMapCollapseState("me", "personal:me", saved);
    assert.deepEqual(loadPersonalWorkCollapseState("me", "personal:me"), saved);
  }
  assert.deepEqual(loadTaskMindMapCollapseState("me", "personal:me:task-groups:outgoing"), outgoing);
  assert.deepEqual(loadTaskMindMapCollapseState("me", "personal:me:task-groups:archived"), archived);
  assert.equal(loadPersonalWorkCollapseState("other", "personal:me"), null);
});

test("ignores malformed or incompatible storage records", (t) => {
  const entries = installStorage(t);
  const key = "mj-program-platform:page-state:v1:task-management:mind-map-collapse:user:company";
  for (const value of ["{", "null", JSON.stringify({ schemaVersion: 2 }), JSON.stringify({
    schemaVersion: 1, expandedNodeIds: [123], collapsedNodeIds: [],
  })]) {
    entries.set(key, value);
    assert.equal(loadTaskMindMapCollapseState("user", "company"), null);
  }
});

test("retired toolbar preferences do not filter the restored mind map", (t) => {
  installStorage(t);
  saveTaskMindMapCollapseState("user", "personal:user", { expandedNodeIds: [], collapsedNodeIds: ["branch"],
    personalTaskMode: "all", personalTaskFilters: { status: "archived", creatorId: "other" },
    personalTaskFilterModes: { all: { horizon: "long", creatorId: "other" } } });
  assert.deepEqual(loadTaskMindMapCollapseState("user", "personal:user"), {
    expandedNodeIds: [], collapsedNodeIds: ["branch"], personalTaskMode: "all",
  });
});

test("unavailable storage does not interrupt folding or initialization", (t) => {
  installStorage(t);
  Object.defineProperty(globalThis.window, "localStorage", {
    get: () => { throw new Error("Storage denied"); },
  });
  assert.equal(loadTaskMindMapCollapseState("user", "company"), null);
  assert.equal(saveTaskMindMapCollapseState("user", "company", {}), false);
  assert.equal(saveTaskMindMapCollapseState("", "company", {}), false);
});

test("merges the three legacy folding states once without confusing the two personal roots", (t) => {
  installStorage(t);
  saveTaskMindMapCollapseState("me", "personal:me", {
    expandedNodeIds: ["scope-root:personal", "task:1"], collapsedNodeIds: ["task:2"],
  });
  saveTaskMindMapCollapseState("me", "others", {
    expandedNodeIds: ["person-projection:colleague"], collapsedNodeIds: ["scope-root:personal", "task:3"],
  });
  saveTaskMindMapCollapseState("me", "todo_timeline", {
    expandedNodeIds: ["todo-timeline:root", "todo-timeline:year:2025"], collapsedNodeIds: ["todo-timeline:year:2026"],
    timelineMonth: "2025-09", timelineWeek: "2025-W37",
  });
  const merged = loadPersonalWorkCollapseState("me", "personal:me");
  assert.deepEqual(merged, {
    expandedNodeIds: ["scope-root:personal", "task:1", "person-projection:colleague", "todo-timeline:root", "todo-timeline:year:2025"],
    collapsedNodeIds: ["task:2", "scope-root:others", "task:3", "todo-timeline:year:2026"],
    timelineMonth: "2025-09", timelineWeek: "2025-W37",
  });
  const latest = { expandedNodeIds: ["scope-root:others"], collapsedNodeIds: ["todo-timeline:root"] };
  saveTaskMindMapCollapseState("me", "personal:me", latest);
  assert.deepEqual(loadPersonalWorkCollapseState("me", "personal:me"), latest);
  assert.equal(loadPersonalWorkCollapseState("someone-else", "personal:someone-else"), null);
});
