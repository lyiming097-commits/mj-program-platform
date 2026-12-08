import assert from "node:assert/strict";
import test from "node:test";
import { projectTaskPlanningChange as project } from "./taskPlanningHorizon.js";

const now = "2026-11-03T17:30:00Z"; // Shanghai is already November 4.
const base = { planningHorizon: "short", planningHorizonManual: true,
  planningHorizonAutoApplied: false, startDate: "2026-11-01", estimatedCompletionDate: "" };

test("near, far and repeatedly changed deadlines never select long automatically", () => {
  const near = project(base, { estimatedCompletionDate: "2026-11-19" }, now);
  assert.equal(near.planningHorizon, "short");
  assert.equal(near.planningHorizonAutoApplied, false);
  const far = project(near, { estimatedCompletionDate: "2026-11-20" }, now);
  assert.equal(far.planningHorizon, "short");
  assert.equal(far.planningHorizonAutoApplied, false);
  assert.equal(far.planningHorizonChangedAt, undefined);
  const short = project(far, { planningHorizon: "short" }, now);
  const cleared = project(short, { estimatedCompletionDate: "" }, now);
  assert.equal(project(cleared, { estimatedCompletionDate: "2027-01-01" }, now).planningHorizon, "short");
});

test("unrelated changes and resubmitting the same date never auto-convert old tasks", () => {
  const old = { ...base, estimatedCompletionDate: "2027-01-01", planningHorizonFirstDueChecked: true };
  for (const changes of [{ content: "new title" }, { planningHorizon: "short" }, { estimatedCompletionDate: "2027-01-01" }]) {
    assert.equal(project(old, changes, now).planningHorizon, "short");
  }
  assert.equal(project(old, { estimatedCompletionDate: "2027-01-02" }, now).planningHorizon, "short");
});

test("date normalization preserves the manual label and legacy metadata", () => {
  const invalid = project(base, { startDate: "2026-12-01", estimatedCompletionDate: "2026-11-30" }, now);
  assert.equal(invalid.estimatedCompletionDate, "");
  assert.equal(invalid.estimatedCompletionSetAt, "");
  assert.equal(invalid.planningHorizonAutoApplied, false);
  assert.equal(project(invalid, { estimatedCompletionDate: "2026-12-01" }, now).planningHorizon, "short");
});

test("explicit labels win regardless of deadline distance and old auto flags", () => {
  for (const planningHorizonAutoApplied of [undefined, false, true]) {
    for (const planningHorizon of ["short", "long"]) {
      const task = { ...base, planningHorizonAutoApplied };
      const changed = project(task, { planningHorizon, estimatedCompletionDate: "2027-12-01" }, now);
      assert.equal(changed.planningHorizon, planningHorizon);
      assert.equal(changed.planningHorizonAutoApplied, planningHorizonAutoApplied);
      assert.equal(project(changed, { estimatedCompletionDate: "" }, now).planningHorizon, planningHorizon);
    }
  }
});
