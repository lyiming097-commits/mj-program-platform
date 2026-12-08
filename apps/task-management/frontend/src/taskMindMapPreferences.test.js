import assert from "node:assert/strict";
import test from "node:test";

import {
  loadTaskMindMapPreferences,
  saveTaskMindMapPreferences,
  subscribeTaskMindMapPreferences,
} from "./taskMindMapPreferences.js";

const storageKey = (owner) => `mj-program-platform:page-state:v1:task-management:mind-map:${encodeURIComponent(owner)}`;
const defaultWorkflowFilterStates = ["unassigned", "pending_acceptance", "not_started", "processing", "completion_confirmation", "termination_confirmation", "leader_intervention"];

function installStorage(t) {
  const previousWindow = globalThis.window;
  const entries = new Map();
  globalThis.window = {
    localStorage: {
      getItem: (key) => entries.get(key) ?? null,
      setItem: (key, value) => entries.set(key, value),
      removeItem: (key) => entries.delete(key),
    },
  };
  t.after(() => {
    if (previousWindow === undefined) delete globalThis.window;
    else globalThis.window = previousWindow;
  });
  return entries;
}

test("legacy shortcut preferences are ignored while supported settings are retained", (t) => {
  const entries = installStorage(t);
  entries.set(storageKey("existing-user"), JSON.stringify({
    schemaVersion: 2,
    categoryShortcutTaskOptOut: true,
    focusMode: true,
    showTaskAssignee: false,
  }));
  assert.deepEqual(loadTaskMindMapPreferences("existing-user"), {
    focusMode: true,
    showGlobalMinimap: false,
    taskMode: false,
    showTaskWorkflowState: true,
    showTaskPlanningHorizon: true,
    showTaskSource: true,
    showTaskAssignee: false,
    showTaskEstimatedCompletionDate: true,
    workflowFilterStates: defaultWorkflowFilterStates,
  });
});

test("mind-map preferences persist only current schema fields", (t) => {
  const entries = installStorage(t);

  assert.equal(loadTaskMindMapPreferences("new-user"), null);
  assert.equal(saveTaskMindMapPreferences("existing-user", {
    categoryShortcutCreatesTask: true,
    focusMode: true,
    showGlobalMinimap: true,
    showTaskWorkflowState: false,
    showTaskPlanningHorizon: false,
    showTaskSource: false,
    showTaskAssignee: false,
    showTaskEstimatedCompletionDate: false,
  }), true);
  assert.deepEqual(JSON.parse(entries.get(storageKey("existing-user"))), {
    schemaVersion: 8,
    focusMode: true,
    showGlobalMinimap: true,
    showTaskWorkflowState: false,
    showTaskPlanningHorizon: false,
    showTaskSource: false,
    showTaskAssignee: false,
    showTaskEstimatedCompletionDate: false,
  });
  assert.deepEqual(loadTaskMindMapPreferences("existing-user"), {
    focusMode: true,
    showGlobalMinimap: true,
    taskMode: false,
    showTaskWorkflowState: false,
    showTaskPlanningHorizon: false,
    showTaskSource: false,
    showTaskAssignee: false,
    showTaskEstimatedCompletionDate: false,
    workflowFilterStates: defaultWorkflowFilterStates,
  });

  assert.equal(saveTaskMindMapPreferences("existing-user", {}), true);
  assert.equal(entries.has(storageKey("existing-user")), false);
});

test("task mode is off for existing users and is remembered separately for each account", (t) => {
  const entries = installStorage(t);
  entries.set(storageKey("user-a"), JSON.stringify({ schemaVersion: 3, showTaskAssignee: false }));
  assert.equal(loadTaskMindMapPreferences("user-a").taskMode, false);
  saveTaskMindMapPreferences("user-a", { taskMode: true, showTaskAssignee: false });
  assert.equal(loadTaskMindMapPreferences("user-a").taskMode, true);
  assert.equal(loadTaskMindMapPreferences("user-a").showTaskAssignee, false);
  assert.equal(loadTaskMindMapPreferences("user-b"), null);
  saveTaskMindMapPreferences("user-a", { taskMode: false, showTaskAssignee: false });
  assert.equal(loadTaskMindMapPreferences("user-a").taskMode, false);
  assert.equal(loadTaskMindMapPreferences("user-a").showTaskAssignee, false);
});

test("each view retains its own complete preference set across switches and accounts", (t) => {
  installStorage(t);
  const hidden = { focusMode: true, showGlobalMinimap: true, taskMode: true,
    showTaskWorkflowState: false, showTaskAssignee: false, showTaskEstimatedCompletionDate: false };
  for (const view of ["company", "department", "personal", "custom:1", "custom:2"]) {
    saveTaskMindMapPreferences("user-a", hidden, view);
    assert.equal(loadTaskMindMapPreferences("user-b", view), null);
  }
  saveTaskMindMapPreferences("user-a", {}, "company");
  saveTaskMindMapPreferences("user-a", { taskMode: true }, "custom:1");
  assert.equal(loadTaskMindMapPreferences("user-a", "company").taskMode, false);
  assert.equal(loadTaskMindMapPreferences("user-a", "custom:1").showTaskAssignee, true);
  for (const view of ["department", "personal", "custom:2"]) {
    assert.deepEqual(loadTaskMindMapPreferences("user-a", view), {
      ...hidden, showTaskPlanningHorizon: true, showTaskSource: true, workflowFilterStates: defaultWorkflowFilterStates,
    });
  }
});

test("legacy preferences seed each view once and explicit defaults do not revive old hidden fields", (t) => {
  const entries = installStorage(t);
  const legacy = { schemaVersion: 3, taskMode: true, showTaskAssignee: false };
  entries.set(storageKey("user-a"), JSON.stringify(legacy));
  assert.equal(loadTaskMindMapPreferences("user-a", "company").showTaskAssignee, false);
  saveTaskMindMapPreferences("user-a", {}, "company");
  assert.equal(loadTaskMindMapPreferences("user-a", "company").showTaskAssignee, true);
  assert.equal(loadTaskMindMapPreferences("user-a", "department").showTaskAssignee, false);
  saveTaskMindMapPreferences("user-a", {}, "department");
  assert.equal(loadTaskMindMapPreferences("user-a", "company").taskMode, false);
  assert.equal(loadTaskMindMapPreferences("user-a", "department").taskMode, false);
  assert.equal(loadTaskMindMapPreferences("user-a", "custom:2").taskMode, true);
  assert.deepEqual(JSON.parse(entries.get(storageKey("user-a"))), legacy);
});

test("cycle and source visibility default on and remain independent of status, account and view", (t) => {
  const entries = installStorage(t);
  entries.set(`${storageKey("user-a")}:view:company`, JSON.stringify({
    schemaVersion: 5, showTaskWorkflowState: false,
  }));
  let preferences = loadTaskMindMapPreferences("user-a", "company");
  assert.equal(preferences.showTaskPlanningHorizon, true);
  assert.equal(preferences.showTaskSource, true);
  saveTaskMindMapPreferences("user-a", {
    ...preferences, showTaskPlanningHorizon: false, showTaskSource: false,
  }, "company");
  preferences = loadTaskMindMapPreferences("user-a", "company");
  assert.equal(preferences.showTaskPlanningHorizon, false);
  assert.equal(preferences.showTaskSource, false);
  assert.equal(preferences.showTaskWorkflowState, false);
  saveTaskMindMapPreferences("user-a", {}, "department");
  saveTaskMindMapPreferences("user-b", {}, "company");
  assert.equal(loadTaskMindMapPreferences("user-a", "department").showTaskSource, true);
  assert.equal(loadTaskMindMapPreferences("user-b", "company").showTaskPlanningHorizon, true);
  saveTaskMindMapPreferences("user-a", { ...preferences, showTaskSource: true }, "company");
  assert.equal(loadTaskMindMapPreferences("user-a", "company").showTaskPlanningHorizon, false);
  assert.equal(loadTaskMindMapPreferences("user-a", "company").showTaskSource, true);
});

test("parallel panes can subscribe by owner and view without retaining unmounted listeners", (t) => {
  installStorage(t);
  const events = [];
  const stop = subscribeTaskMindMapPreferences(event => events.push(event));
  t.after(stop);
  saveTaskMindMapPreferences("user-a", { taskMode: true }, "custom:1");
  assert.deepEqual(events, [{ owner: "user-a", viewId: "custom:1", preferences: { taskMode: true } }]);
  stop();
  saveTaskMindMapPreferences("user-a", {}, "company");
  assert.equal(events.length, 1);
});

test("a visited default view is not changed by an older client's global preferences", (t) => {
  installStorage(t);
  assert.equal(loadTaskMindMapPreferences("user-a", "company"), null);
  saveTaskMindMapPreferences("user-a", { showTaskAssignee: false, taskMode: true });
  assert.equal(loadTaskMindMapPreferences("user-a", "company").showTaskAssignee, true);
  assert.equal(loadTaskMindMapPreferences("user-a", "company").taskMode, false);
});

test("malformed scoped preferences and blocked storage do not prevent entering a view", (t) => {
  const entries = installStorage(t);
  entries.set(`${storageKey("user-a")}:view:company`, "{");
  assert.equal(loadTaskMindMapPreferences("user-a", "company"), null);
  Object.defineProperty(window, "localStorage", { get() { throw new Error("blocked"); } });
  assert.equal(loadTaskMindMapPreferences("user-a", "department"), null);
  assert.equal(saveTaskMindMapPreferences("user-a", {}, "department"), false);
});

test("existing users initialize with terminal states unchecked without resetting other settings", (t) => {
  const entries = installStorage(t);
  for (const version of [1, 2, 3, 4]) {
    const owner = `existing-v${version}`;
    entries.set(`${storageKey(owner)}:view:personal`, JSON.stringify({
      schemaVersion: version, showTaskAssignee: false, taskMode: true,
    }));
    const preferences = loadTaskMindMapPreferences(owner, "personal");
    assert.deepEqual(preferences.workflowFilterStates, defaultWorkflowFilterStates);
    assert.equal(preferences.showTaskAssignee, false);
    assert.equal(preferences.taskMode, true);
    saveTaskMindMapPreferences(owner, { ...preferences, workflowFilterStates: ["completed"] }, "personal");
    assert.deepEqual(loadTaskMindMapPreferences(owner, "personal").workflowFilterStates, ["completed"]);
    assert.deepEqual(loadTaskMindMapPreferences(owner, "personal").workflowFilterStates, ["completed"]);
  }
});

test("workflow choices remember all and none and remain private to each user and view", (t) => {
  installStorage(t);
  const all = [...defaultWorkflowFilterStates, "completed", "terminated"];
  saveTaskMindMapPreferences("user-a", { workflowFilterStates: all }, "personal");
  saveTaskMindMapPreferences("user-a", { workflowFilterStates: [] }, "company");
  saveTaskMindMapPreferences("user-b", { workflowFilterStates: ["terminated"] }, "personal");
  assert.deepEqual(loadTaskMindMapPreferences("user-a", "personal").workflowFilterStates, all);
  assert.deepEqual(loadTaskMindMapPreferences("user-a", "company").workflowFilterStates, []);
  assert.deepEqual(loadTaskMindMapPreferences("user-b", "personal").workflowFilterStates, ["terminated"]);
  loadTaskMindMapPreferences("user-a", "custom:1");
  assert.deepEqual(loadTaskMindMapPreferences("user-a", "custom:1").workflowFilterStates, defaultWorkflowFilterStates);
  const preferences = loadTaskMindMapPreferences("user-a", "personal");
  saveTaskMindMapPreferences("user-a", { ...preferences, showGlobalMinimap: true }, "personal");
  assert.deepEqual(loadTaskMindMapPreferences("user-a", "personal").workflowFilterStates, all);
});

test("workflow memory validates values and publishes changes to matching panes", (t) => {
  const entries = installStorage(t);
  entries.set(`${storageKey("user-a")}:view:personal`, JSON.stringify({
    schemaVersion: 4, workflowFilterStates: "all",
  }));
  assert.deepEqual(loadTaskMindMapPreferences("user-a", "personal").workflowFilterStates, defaultWorkflowFilterStates);
  const updates = [];
  const stop = subscribeTaskMindMapPreferences(value => updates.push(value));
  t.after(stop);
  const preferences = { workflowFilterStates: ["terminated", "completed", "completed", "invalid"] };
  saveTaskMindMapPreferences("user-a", preferences, "personal");
  assert.deepEqual(loadTaskMindMapPreferences("user-a", "personal").workflowFilterStates, ["completed", "terminated"]);
  assert.deepEqual(updates, [{ owner: "user-a", viewId: "personal", preferences }]);
  saveTaskMindMapPreferences("user-a", { workflowFilterStates: [] });
  assert.ok(entries.has(storageKey("user-a")), "an explicit empty selection must not be discarded as defaults");
  assert.deepEqual(loadTaskMindMapPreferences("user-a").workflowFilterStates, []);
});

test("old active filters include new acceptance states without resetting explicit new choices", (t) => {
  const entries = installStorage(t);
  for (const states of [["processing"], ["not_started"], [], ["completed"]]) {
    entries.set(storageKey("upgrade"), JSON.stringify({ schemaVersion: 4, workflowFilterStates: states }));
    const expected = states.some(state => ["processing", "not_started"].includes(state))
      ? ["unassigned", "pending_acceptance", ...states, "leader_intervention"] : states;
    assert.deepEqual(loadTaskMindMapPreferences("upgrade").workflowFilterStates, expected);
  }
  saveTaskMindMapPreferences("upgrade", { workflowFilterStates: ["processing"] });
  assert.deepEqual(loadTaskMindMapPreferences("upgrade").workflowFilterStates, ["processing"]);
});

test("intervention defaults upgrade existing active filters once while respecting closed-only and current explicit choices", t => {
  const entries = installStorage(t);
  for (const states of [["processing"], ["pending_confirmation"], [], ["completed", "terminated"]]) {
    entries.set(storageKey("upgrade-intervention"), JSON.stringify({ schemaVersion: 5, workflowFilterStates: states }));
    const expected = states.some(state => ["processing", "pending_confirmation"].includes(state))
      ? [...states, "leader_intervention"] : states;
    assert.deepEqual(loadTaskMindMapPreferences("upgrade-intervention").workflowFilterStates,
      expected.flatMap(state => state === "pending_confirmation" ? ["completion_confirmation", "termination_confirmation"] : [state]));
  }
  saveTaskMindMapPreferences("upgrade-intervention", { workflowFilterStates: ["processing"] });
  assert.equal(JSON.parse(entries.get(storageKey("upgrade-intervention"))).schemaVersion, 8);
  assert.deepEqual(loadTaskMindMapPreferences("upgrade-intervention").workflowFilterStates, ["processing"]);
  saveTaskMindMapPreferences("upgrade-intervention", { workflowFilterStates: ["leader_intervention"] });
  assert.deepEqual(loadTaskMindMapPreferences("upgrade-intervention").workflowFilterStates, ["leader_intervention"]);
});

test("legacy confirmation selection splits once and each new choice persists independently", t => {
  const entries = installStorage(t);
  for (const values of [["pending_confirmation"], [], ["completed"]]) {
    entries.set(storageKey("split"), JSON.stringify({ schemaVersion: 6, workflowFilterStates: values }));
    assert.deepEqual(loadTaskMindMapPreferences("split").workflowFilterStates,
      values.flatMap(value => value === "pending_confirmation" ? ["completion_confirmation", "termination_confirmation"] : [value]));
  }
  for (const value of ["completion_confirmation", "termination_confirmation"]) {
    saveTaskMindMapPreferences("split", { workflowFilterStates: [value] });
    assert.deepEqual(loadTaskMindMapPreferences("split").workflowFilterStates, [value]);
  }
});
