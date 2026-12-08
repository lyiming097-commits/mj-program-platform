import assert from "node:assert/strict";
import test from "node:test";
import { countPersonalTaskHorizons, filterPersonalTasksByHorizon } from "./taskPersonalHorizonGroups.js";
const task = (id, horizon, children = []) => ({ id, taskId: id, kind: "task", planningHorizon: horizon, isOriginal: true, children });
const label = (id, children = []) => ({ id, kind: "category", children });
const root = children => ({ id: "root", children });
const ids = node => [node.id, ...(node.children || []).flatMap(ids)];

test("cycle filters keep complete descendants and ancestor paths without adding virtual nodes or changing identities", () => {
  const tree = root([label("parent", [task("long", "long", [task("short", "short"), label("child-note")]),
    task("other-long", "long"), label("sibling-note")])]);
  const before = structuredClone(tree);
  assert.deepEqual(ids(filterPersonalTasksByHorizon(tree, "short")), ["root", "parent", "long", "short"]);
  assert.deepEqual(ids(filterPersonalTasksByHorizon(tree, "long")), ["root", "parent", "long", "short", "child-note", "other-long"]);
  assert.equal(filterPersonalTasksByHorizon(tree, "all"), tree);
  assert.deepEqual(tree, before);
});

test("free text labels do not classify tasks, missing cycle defaults short and pure notes remain accessible", () => {
  const tree = root([{ ...task("short", "short"), taskLabels: ["长期"] }, task("long", "long"), task("legacy"),
    label("notes", [label("note-child")])]);
  assert.deepEqual(ids(filterPersonalTasksByHorizon(tree)), ["root", "short", "legacy", "notes", "note-child"]);
  assert.deepEqual(ids(filterPersonalTasksByHorizon(tree, "long")), ["root", "long"]);
});

test("redacted tasks cannot actively seed a cycle projection", () => {
  const tree = root([{ ...task("secret", "long"), canViewDetails: false }]);
  assert.equal(filterPersonalTasksByHorizon(tree, "long").children.length, 0);
});

test("an unsaved inline task and its parent path remain available in either cycle filter", () => {
  const draft = { id: "draft", kind: "task", quickCreate: true, children: [] };
  const tree = root([label("parent", [draft])]);
  for (const horizon of ["short", "long"]) {
    assert.deepEqual(ids(filterPersonalTasksByHorizon(tree, horizon)), ["root", "parent", "draft"]);
  }
});

test("cycle totals deduplicate task identities and count own cycles without carried context, labels or redacted content", () => {
  const tree = root([task("long", "long", [task("short", "short")]),
    { ...task("reference", "long"), taskId: "long", isReference: true },
    { ...task("legacy"), taskLabels: ["长期"], workflowStage: "completed" },
    { ...task("same-title", "short"), title: "同名任务" },
    label("note"), { ...task("draft", "short"), quickCreate: true },
    { ...task("hidden", "long"), canViewDetails: false },
    { ...task("redacted", "long"), detailsRedacted: true },
    { ...task("path", "long"), isProjectionContext: true }]);
  assert.deepEqual(countPersonalTaskHorizons(tree), { all: 4, short: 3, long: 1 });
  assert.ok(ids(filterPersonalTasksByHorizon(tree, "short")).includes("long"),
    "the long parent is carried but must not increase the short count");
  tree.children[0].children[0].planningHorizon = "long";
  assert.deepEqual(countPersonalTaskHorizons(tree), { all: 4, short: 2, long: 2 });
  assert.deepEqual(countPersonalTaskHorizons(root([])), { all: 0, short: 0, long: 0 });
});
