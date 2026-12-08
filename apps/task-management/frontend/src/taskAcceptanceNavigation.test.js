import assert from "node:assert/strict";
import test from "node:test";
import { taskAcceptanceLocation } from "./taskAcceptanceNavigation.js";

const task = { id: "1", assigneeUserId: "me", originalNodeId: "elsewhere" };
const placement = { mapId: "receiver-map", nodeIds: ["receiver-node"], changed: true };

test("acceptance targets the saved receiver position for new and reused references", () => {
  for (const changed of [true, false]) {
    const target = taskAcceptanceLocation(task, { ...placement, changed });
    assert.equal(target.nodeId, "map:receiver-map:receiver-node");
    assert.equal(target.targetProjectionKey, "personal:me");
    assert.equal(target.master, true);
    assert.deepEqual(target.acceptancePosition, { mapId: "receiver-map", nodeId: "receiver-node" });
  }
});

test("a reused dated position opens its saved date instead of the collection", () => {
  const target = taskAcceptanceLocation(task, { ...placement, changed: false,
    mapContext: { scope: "person", ownerUserId: "me", kind: "daily", effectiveDate: "2026-12-05" } });
  assert.equal(target.timeline, true);
  assert.equal(target.timelineDate, "2026-12-05");
  assert.equal(target.timelineMonthKey, "2026-12");
  assert.equal(target.master, false);
});

test("department acceptance uses the authorized placement context", () => {
  const target = taskAcceptanceLocation({ ...task, assigneeDepartmentId: "7" }, { ...placement,
    mapContext: { scope: "department", departmentId: "7", kind: "tree" } });
  assert.equal(target.targetView, "department");
  assert.equal(target.treeDepartmentId, "7");
  assert.equal(target.treeUserId, "");
  assert.equal(target.master, false);
  assert.equal(target.timeline, undefined);
});

test("missing placement never guesses another reference or original position", () => {
  for (const value of [null, {}, { mapId: "map", nodeIds: [] }, { mapId: "map", nodeIds: "node" }]) {
    assert.equal(taskAcceptanceLocation(task, value), null);
  }
});
