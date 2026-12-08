import assert from "node:assert/strict";
import test from "node:test";
import { projectRequirementDefaultMonth, requirementCreateErrors } from "./requirement-create.js";
import { UNPLANNED_DEVELOPMENT_PERIOD } from "./requirement-development-period.js";

const options = { typeOptions: ["产品优化"], currentPeriod: "2026-11" };
const draft = { title: "新增能力", requirementType: "产品优化", targetMonth: UNPLANNED_DEVELOPMENT_PERIOD };

test("project creation uses the current month for started and overdue projects", () => {
  for (const status of ["进行中", "暂停", "已完成"]) {
    assert.equal(projectRequirementDefaultMonth({ start: "2025-01-01", due: "2026-10-31", status }, "2026-11"), "2026-11");
    assert.equal(projectRequirementDefaultMonth({ start: "2026-11-30", status }, "2026-11"), "2026-11");
  }
});

test("project creation uses a future start month, including a new year", () => {
  assert.equal(projectRequirementDefaultMonth({ start: "2026-12-15" }, "2026-11"), "2026-12");
  assert.equal(projectRequirementDefaultMonth({ start: "2027-01-01" }, "2026-11"), "2027-01");
  assert.equal(projectRequirementDefaultMonth({ start: "2028-02-29" }, "2028-01"), "2028-02");
});

test("project creation falls back to the current month for missing and invalid starts", () => {
  for (const start of [null, undefined, "", "invalid", "2027-02-29", "2026-13-01", "2027-01-32"]) {
    assert.equal(projectRequirementDefaultMonth({ start }, "2026-11"), "2026-11");
  }
  assert.equal(projectRequirementDefaultMonth(null, "2026-11"), "2026-11");
});

test("shared creation accepts unplanned and the rolling execution months", () => {
  for (const targetMonth of [UNPLANNED_DEVELOPMENT_PERIOD, "2026-11", "2027-10"]) {
    assert.deepEqual(requirementCreateErrors({ ...draft, targetMonth }, options), {});
  }
});

test("shared creation rejects unknown types, blank titles and months outside the allowed window", () => {
  const errors = requirementCreateErrors({ title: "  ", requirementType: "未知类型", targetMonth: "2026-10" }, options);
  assert.deepEqual(Object.keys(errors), ["title", "requirementType", "targetMonth"]);
  for (const targetMonth of ["2027-11", "2026-13", "无效月份"]) {
    assert.equal(requirementCreateErrors({ ...draft, targetMonth }, options).targetMonth, "请选择执行月份");
  }
  assert.equal(requirementCreateErrors({ ...draft, title: "" }, { ...options, kind: "software" }).title, "请先填写软件需求名称");
});
