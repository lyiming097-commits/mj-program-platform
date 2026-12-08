import assert from "node:assert/strict";
import test from "node:test";
import { defaultProjectCycle, projectCycle } from "./project-cycle.js";
import { projectCardSummary } from "./project-loading.js";
import { scheduleProjectSummary } from "./schedule-loading.js";

test("project cycle handles detail and compact responses without classifying old projects", () => {
  for (const cycle of ["长周期", "短周期"]) {
    assert.equal(projectCycle({ cycle }), cycle);
    const project = { id: 1, extension: { cycle, priority: "P1", privateDetail: "detail only" } };
    const schedule = scheduleProjectSummary(project);
    const card = projectCardSummary(project);
    assert.equal(schedule.cycle, cycle);
    assert.equal(card.cycle, cycle);
    assert.equal(projectCardSummary(card).cycle, cycle);
    assert.equal(scheduleProjectSummary(card).cycle, cycle);
    assert.equal("extension" in card, false);
    assert.equal("extension" in schedule, false);
  }
  for (const cycle of [undefined, null, "", "中周期", 30, [], {}]) {
    assert.equal(projectCycle({ cycle }), "");
  }
  assert.equal(projectCycle({}), "");
  assert.equal(projectCycle({ cycle: "", extension: { cycle: "长周期" } }), "");
});

test("creation defaults use exact project types without replacing saved cycles", () => {
  for (const [type, expected] of [
    ["硬件新品开发", "长周期"], ["软件新品开发", "长周期"],
    ["硬件优化修复", "短周期"], ["软件需求迭代", "短周期"], ["软件缺陷修复", "短周期"],
  ]) {
    assert.equal(defaultProjectCycle(type), expected);
    assert.equal(projectCycle({ type, cycle: "" }), "");
    assert.equal(projectCycle({ type, cycle: expected === "长周期" ? "短周期" : "长周期" }), expected === "长周期" ? "短周期" : "长周期");
  }
  for (const type of [undefined, null, "", "硬件开发", "新品", "__proto__"]) assert.equal(defaultProjectCycle(type), "");
});
