import assert from "node:assert/strict";
import test from "node:test";
import { isOriginalTimelineTask, personalTaskPositionCount } from "./taskReferenceIdentity.js";

test("references use stable original identity, never visible counts", () => {
  const task = { id: "1", personalWorkOwnerId: "me", originalNodeId: "10",
    originalTodoCategoryId: "20", canDeleteTask: true, canEditTask: true };
  assert.equal(isOriginalTimelineTask(task, "me", "20"), true);
  assert.equal(isOriginalTimelineTask(task, "me", "21"), false);
  assert.equal(isOriginalTimelineTask(task, "me", "20", true), false);
  assert.equal(isOriginalTimelineTask(task, "other", "20"), false);
});

test("rolling a primary personal task forward preserves its original identity", () => {
  const task = { personalWorkOwnerId: "me", originalTodoCategoryId: "", locationCount: 99 };
  assert.equal(isOriginalTimelineTask(task, "me"), true);
  assert.equal(isOriginalTimelineTask(task, "me", "5"), false);
  assert.equal(isOriginalTimelineTask({ ...task, personalWorkOwnerId: "" }, "me"), false);
});

test("other-created personal tasks stay references and counts ignore hidden placements", () => {
  assert.equal(isOriginalTimelineTask({ createdByUserId: "other", personalWorkOwnerId: "me" }, "me"), false);
  assert.equal(personalTaskPositionCount("1", { categories: [
    { id: "a", contentTaskId: "1", displayType: "task" },
    { id: "b", contentTaskId: "1", displayType: "label" },
  ], taskPlacements: [{ taskId: "1", hidden: true }] }), 1);
  assert.equal(personalTaskPositionCount("1", { categories: [
    { id: "a", contentTaskId: "1", displayType: "task" },
  ], taskPlacements: [{ taskId: "1", inDay: true }] }), 2);
});
