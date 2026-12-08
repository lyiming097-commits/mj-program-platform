import assert from "node:assert/strict";
import test from "node:test";
import { pinIncomingFallbackLast } from "./taskPersonalTreeOrder.js";

test("generated inbox stays last among mixed siblings without reordering its contents", () => {
  const task = { id: "task", kind: "task", sortOrder: 90 };
  const inbox = { id: "inbox", title: "改过名的收纳", timelineDefaultRole: "incoming",
    sortOrder: -100, children: [{ id: "second" }, { id: "first" }] };
  const namedLabel = { id: "ordinary", title: "他人交办我的" };
  const draft = { id: "draft", quickCreate: true };
  const root = { children: [inbox, namedLabel, task, draft] };
  pinIncomingFallbackLast(root);
  assert.deepEqual(root.children, [namedLabel, task, draft, inbox]);
  assert.deepEqual(inbox.children.map((row) => row.id), ["second", "first"]);
  assert.equal(inbox.sortOrder, -100, "rendering does not rewrite persisted sort values");
  pinIncomingFallbackLast(root);
  assert.deepEqual(root.children, [namedLabel, task, draft, inbox]);
});

test("nested inbox stays under its existing parent and converted task is not pinned", () => {
  const inbox = { id: "nested", timelineDefaultRole: "incoming" };
  const ordinary = { id: "normal" };
  const converted = { id: "converted", timelineDefaultRole: "incoming", timelineContentTaskId: "42" };
  const parent = { id: "parent", children: [inbox, ordinary] };
  const root = { children: [converted, parent] };
  pinIncomingFallbackLast(root);
  assert.deepEqual(root.children, [converted, parent]);
  assert.deepEqual(parent.children, [ordinary, inbox]);
});

test("external-created fallback follows ordinary nodes while incoming remains last", () => {
  const external = { id: "external", timelineDefaultRole: "external-created", title: "改名收纳" };
  const incoming = { id: "incoming", timelineDefaultRole: "incoming" };
  const ordinary = { id: "ordinary", title: "其他视图（我创建的）" };
  const converted = { id: "converted", timelineDefaultRole: "external-created", timelineContentTaskId: "9" };
  const root = { children: [incoming, external, ordinary, converted] };
  pinIncomingFallbackLast(root);
  assert.deepEqual(root.children, [ordinary, converted, external, incoming]);
});
