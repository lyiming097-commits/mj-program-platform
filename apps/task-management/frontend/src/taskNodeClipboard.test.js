import assert from "node:assert/strict";
import { after, before, test } from "node:test";

import {
  clearTaskNodeClipboard,
  loadTaskNodeClipboard,
  saveTaskNodeClipboard,
  taskNodeClipboardStorageKey,
} from "./taskNodeClipboard.js";

const previousWindow = globalThis.window;
const data = new Map();
const storage = {
  getItem(key) { return data.get(key) ?? null; },
  setItem(key, value) { data.set(key, value); },
  removeItem(key) { data.delete(key); },
};

before(() => { globalThis.window = { localStorage: storage }; });
after(() => { globalThis.window = previousWindow; });

test("dated clipboard survives page reload without being mistaken for canonical nodes", () => {
  const clipboard = { mode: "copy", domain: "timeline", kind: "task", sourceDate: "2026-10-12",
    sourceId: "task:todo-timeline:2026-10:2026-10-12:node:10", reference: { kind: "category", id: "10" },
    sourceDailyArrangement: true, sourceRevision: { baseEffectiveDate: "2026-10-12", baseVersion: 7 },
    copyBehavior: "reference", includeDescendants: true };
  assert.equal(saveTaskNodeClipboard("timeline-owner", clipboard), true);
  const restored = loadTaskNodeClipboard("timeline-owner");
  assert.equal(restored.domain, "timeline");
  assert.equal(restored.copyBehavior, "reference");
  assert.deepEqual(restored.reference, clipboard.reference);
  assert.equal(restored.sourceDailyArrangement, true);
  assert.deepEqual(restored.sourceRevision, clipboard.sourceRevision);
  assert.equal(loadTaskNodeClipboard("other-owner"), null);
});

test("incoming clipboard identity survives reload separately from the task's log position", () => {
  const clipboard = { mode: "copy", domain: "timeline", kind: "task", sourceDate: "2026-10-12",
    sourceId: "task:todo-timeline:2026-10:2026-10-12:1:other:1", reference: { kind: "task", id: "1", incomingEntry: true },
    copyBehavior: "reference", includeDescendants: true };
  saveTaskNodeClipboard("incoming-owner", clipboard);
  assert.deepEqual(loadTaskNodeClipboard("incoming-owner").reference, clipboard.reference);
});

test("category copies remain independent clipboard references scoped to their login session", () => {
  data.clear();
  const clipboard = {
    mode: "copy", kind: "category", entityId: "42", sourceId: "category:42",
    sourceTreeKey: "company", title: "计划", includeDescendants: true,
  };
  assert.equal(saveTaskNodeClipboard("session-one:user-one:direct", clipboard), true);
  const expectedSource = {
    mode: "copy", kind: "category", entityId: "42", sourceId: "category:42",
    sourceTreeKey: "company", sourceNodeId: "", sourceNodeVersion: null,
    taskId: "", title: "计划", projectionKey: "", includeDescendants: true, copyScope: "subtree", displayType: "label",
  };
  assert.deepEqual(loadTaskNodeClipboard("session-one:user-one:direct"), {
    ...expectedSource, copyBehavior: "independent", sources: [expectedSource],
  });
  assert.equal(loadTaskNodeClipboard("session-two:user-two:direct"), null);
  assert.equal(taskNodeClipboardStorageKey("signed-out"), "");
  assert.equal(taskNodeClipboardStorageKey("session-one:user-one:direct").includes("session-one"), false);
});

test("task copy keeps source identity and independent mode across page loads", () => {
  data.clear();
  const clipboard = {
    mode: "copy", kind: "task", entityId: "101", sourceNodeId: "101",
    sourceId: "task:101", taskId: "23", sourceNodeVersion: 3,
    sourceTreeKey: "person:user-one:view:7", title: "准备合同", copyScope: "current",
  };
  assert.equal(saveTaskNodeClipboard("session-one:user-one:direct", clipboard), true);
  const expectedSource = { ...clipboard, projectionKey: "", includeDescendants: false, displayType: "task" };
  assert.deepEqual(loadTaskNodeClipboard("session-one:user-one:direct"), {
    ...expectedSource, copyBehavior: "independent", sources: [expectedSource],
  });
  clearTaskNodeClipboard("session-one:user-one:direct");
  assert.equal(loadTaskNodeClipboard("session-one:user-one:direct"), null);
  assert.equal(saveTaskNodeClipboard("session-one:user-one:direct", { ...clipboard, mode: "cut" }), false);
});

test("expired or malformed copies cannot be restored", () => {
  data.clear();
  const key = taskNodeClipboardStorageKey("session-one:user-one:direct");
  data.set(key, JSON.stringify({ schemaVersion: 2, savedAt: Date.now() - 25 * 60 * 60 * 1000,
    clipboard: { mode: "copy", kind: "category", sourceId: "category:42", entityId: "42" } }));
  assert.equal(loadTaskNodeClipboard("session-one:user-one:direct"), null);
  assert.equal(data.has(key), false);
  data.set(key, JSON.stringify({ schemaVersion: 2, savedAt: Date.now(),
    clipboard: { mode: "copy", kind: "task", sourceId: "task:101", entityId: "101" } }));
  assert.equal(loadTaskNodeClipboard("session-one:user-one:direct"), null);
  assert.equal(data.has(key), false);
});

test("multi-branch reference preserves its scope and every source across pages", () => {
  data.clear();
  const sources = ["101", "102"].map((nodeId) => ({
    mode: "copy", kind: "task", entityId: nodeId, sourceNodeId: nodeId,
    sourceId: `task:${nodeId}`, taskId: "23", sourceNodeVersion: 3,
    sourceTreeKey: "company", copyScope: "subtree", displayType: nodeId === "101" ? "label" : "task",
  }));
  assert.equal(saveTaskNodeClipboard("owner", { ...sources[0], copyBehavior: "reference", sources }), true);
  const restored = loadTaskNodeClipboard("owner");
  assert.equal(restored.copyBehavior, "reference");
  assert.equal(restored.includeDescendants, true);
  assert.deepEqual(restored.sources.map((source) => source.sourceNodeId), ["101", "102"]);
  assert.equal(restored.sources[0].displayType, "label");
  assert.equal(saveTaskNodeClipboard("owner", { ...sources[0], sources: [sources[0], sources[0]] }), false);
});

test("old shallow multi-selection clipboards restore full branches for copies and references", () => {
  data.clear();
  const sources = ["101", "104"].map((nodeId) => ({
    mode: "copy", kind: "task", entityId: nodeId, sourceNodeId: nodeId,
    sourceId: `task:${nodeId}`, taskId: nodeId, sourceTreeKey: "company",
    copyScope: "current", includeDescendants: false,
  }));
  for (const copyBehavior of ["independent", "reference"]) {
    data.set(taskNodeClipboardStorageKey("owner"), JSON.stringify({
      schemaVersion: 2, savedAt: Date.now(),
      clipboard: { ...sources[0], copyBehavior, sources },
    }));
    const restored = loadTaskNodeClipboard("owner");
    assert.equal(restored.copyBehavior, copyBehavior);
    assert.equal(restored.copyScope, "subtree");
    assert.equal(restored.includeDescendants, true);
    assert.deepEqual(restored.sources.map((source) => source.sourceNodeId), ["101", "104"]);
    assert.ok(restored.sources.every((source) => source.copyScope === "subtree" && source.includeDescendants));
    assert.equal(saveTaskNodeClipboard("owner", { ...sources[0], copyBehavior, sources }), true);
    assert.equal(JSON.parse(data.get(taskNodeClipboardStorageKey("owner"))).clipboard.includeDescendants, true);
  }
});

test("document date copies survive reload with their occurrence identity and source versions", () => {
  const mapId = "11111111-1111-4111-8111-111111111111";
  const reference = { kind: "category", id: `map:${mapId}:task-position` };
  const clipboard = { mode: "copy", domain: "timeline", kind: "task", sourceDate: "2026-11-19",
    sourceId: `task:todo-timeline:2026-11:2026-11-19:node:${reference.id}`, reference,
    sourceMapVersions: { [mapId]: 8 }, sourceTaskVersions: { "12": 3 },
    sourceDailyArrangement: true, sourceRevision: { baseEffectiveDate: "2026-11-19", baseVersion: 8 },
    copyBehavior: "reference", includeDescendants: true };
  assert.equal(saveTaskNodeClipboard("document-owner", clipboard), true);
  const restored = loadTaskNodeClipboard("document-owner");
  assert.deepEqual(restored.reference, reference);
  assert.deepEqual(restored.sourceMapVersions, clipboard.sourceMapVersions);
  assert.deepEqual(restored.sources[0].sourceTaskVersions, clipboard.sourceTaskVersions);
});

test("ordinary document text copies preserve source version without requiring a business task row", () => {
  const mapId = "11111111-1111-4111-8111-111111111111";
  const nodeId = `map:${mapId}:text-position`;
  const clipboard = { mode: "copy", kind: "task", entityId: nodeId, sourceNodeId: nodeId,
    sourceId: `task:${nodeId}`, taskId: `text:${mapId}:text-position`, displayType: "label",
    sourceMapVersions: { [mapId]: 4 }, sourceTaskVersions: { "12": 3 }, sourceNodeVersion: 2 };
  assert.equal(saveTaskNodeClipboard("document-owner", clipboard), true);
  const restored = loadTaskNodeClipboard("document-owner");
  assert.equal(restored.taskId, clipboard.taskId);
  assert.deepEqual(restored.sourceMapVersions, clipboard.sourceMapVersions);
  assert.equal(restored.displayType, "label");
});
