import assert from "node:assert/strict";
import test from "node:test";
import { transferDestinationVersions, isTransferContextConflict } from "./taskTransferContext.js";

test("root drop has an explicit empty guard; relative drop guards parent and anchor", () => {
  const nodes = new Map([["10", { nodeVersion: 2 }], ["20", { nodeVersion: 7 }]]);
  const find = (id) => nodes.get(id);
  assert.deepEqual(transferDestinationVersions({}, find), { destinationNodeVersions: {} });
  assert.deepEqual(transferDestinationVersions({ parentNodeId: "10", targetType: "task", targetId: "20" }, find),
    { destinationNodeVersions: { "10": 2, "20": 7 } });
  assert.deepEqual(transferDestinationVersions({ parentNodeId: "10", targetNodeId: "10" }, find),
    { destinationNodeVersions: { "10": 2 } });
});

test("legacy or incomplete destinations cannot opt into scoped concurrency", () => {
  assert.deepEqual(transferDestinationVersions({ targetType: "category", targetId: "1" }, () => null), {});
  assert.deepEqual(transferDestinationVersions({ categoryId: "1", parentNodeId: "2" }, () => ({ nodeVersion: 1 })), {});
  assert.deepEqual(transferDestinationVersions({ targetNodeId: "1" }, () => null), {});
  assert.deepEqual(transferDestinationVersions({ targetNodeId: "1" }, () => ({ version: 99 })), {},
    "task content versions must never substitute for node versions");
});

test("only definite context errors request a canvas refresh", () => {
  assert.equal(isTransferContextConflict({ code: "TRANSFER_TARGET_CONFLICT" }), true);
  assert.equal(isTransferContextConflict({ code: "TASK_NODE_MOVE_FORBIDDEN" }), true);
  assert.equal(isTransferContextConflict({ code: "ORG_REVISION_CONFLICT" }), true);
  assert.equal(isTransferContextConflict({ code: "NETWORK_ERROR" }), false);
});
