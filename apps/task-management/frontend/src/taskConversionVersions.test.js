import assert from "node:assert/strict";
import test from "node:test";
import { taskConversionVersions } from "./taskConversionVersions.js";

test("conversion guards use content identity rather than occurrence or date IDs", () => {
  const tasks = new Map([["1", { version: 8 }], ["2", { version: 3 }]]);
  assert.deepEqual(taskConversionVersions([
    { kind: "task", nodeId: "99", taskId: "1", nodeVersion: 4 },
    { kind: "task", taskId: "1", nodeId: "100" },
    { kind: "category", timelineContentTaskId: "2" },
    { kind: "category", entityId: "300" },
  ], tasks), { 1: 8, 2: 3 });
});

test("pure date labels have no task guard; missing task records fail closed", () => {
  assert.deepEqual(taskConversionVersions([{ kind: "category", entityId: "300" }], new Map()), {});
  for (const node of [{ kind: "task" }, { kind: "task", taskId: "1" },
    { kind: "category", timelineContentTaskId: "1" }]) {
    assert.throws(() => taskConversionVersions([node], new Map()), /尚未同步/);
  }
  assert.throws(() => taskConversionVersions([{ kind: "task", taskId: "1" }],
    new Map([["1", { version: 0 }]])), /尚未同步/);
});
