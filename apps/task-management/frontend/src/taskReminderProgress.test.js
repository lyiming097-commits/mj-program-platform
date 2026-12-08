import assert from "node:assert/strict";
import test from "node:test";
import { reminderRequiresProgress, reminderTriggerDays } from "./taskReminderProgress.js";

test("all positive ten-day milestones require content, including legacy deadline events", () => {
  for (const remainingDays of [10, 20, 30, 50, "100"]) {
    assert.equal(reminderRequiresProgress({ remainingDays, kind: "deadline", requiresProgress: false }), true);
  }
  for (const remainingDays of [7, 5, 3, 2, 1, 0, -10]) {
    assert.equal(reminderRequiresProgress({ remainingDays, requiresProgress: true }), false);
  }
});

test("changing the live deadline cannot downgrade or upgrade a fired reminder", () => {
  assert.equal(reminderRequiresProgress({ milestoneDate: "2026-11-24", dueDate: "2026-12-24",
    task: { estimatedCompletionDate: "2026-12-28" } }), true);
  assert.equal(reminderRequiresProgress({ milestoneDate: "2026-11-24", dueDate: "2026-12-01",
    task: { estimatedCompletionDate: "2026-12-24" } }), false);
});

test("missing or malformed snapshots use only the explicit requirement, never the current task date", () => {
  assert.equal(reminderTriggerDays({ remainingDays: null }), null);
  assert.equal(reminderTriggerDays({ dueDate: "2026-02-30", milestoneDate: "2026-02-20" }), null);
  assert.equal(reminderRequiresProgress({ requiresProgress: true }), true);
  assert.equal(reminderRequiresProgress({ task: { estimatedCompletionDate: "2026-12-24" } }), false);
});
