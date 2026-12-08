import assert from "node:assert/strict";
import test from "node:test";

import {
  addDevelopmentMonths,
  buildDevelopmentPeriodOptions,
  buildRequirementDevelopmentPeriodOptions,
  buildRequirementMonthGroups,
  buildScheduleDevelopmentPeriodOptions,
  currentDevelopmentPeriod,
  developmentPeriodFromParts,
  developmentPeriodParts,
  developmentPeriodPayload,
  formatDevelopmentPeriod,
  isSelectableDevelopmentPeriod,
  isSelectableRequirementDevelopmentPeriod,
  UNPLANNED_DEVELOPMENT_PERIOD,
} from "./requirement-development-period.js";

test("development periods normalize API parts and display zero-padded Chinese labels", () => {
  assert.equal(developmentPeriodFromParts(2026, "9月"), "2026-09");
  assert.equal(developmentPeriodFromParts(2026, "13月"), "");
  assert.deepEqual(developmentPeriodParts("2027-01"), {
    year: 2027, month: 1, devYear: 2027, devMonth: "1月",
  });
  assert.equal(formatDevelopmentPeriod("2026-09"), "2026年09月");
  assert.equal(currentDevelopmentPeriod(new Date("2026-09-30T16:30:00Z")), "2026-10");
});

test("rolling options contain exactly twelve consecutive periods across years", () => {
  const options = buildDevelopmentPeriodOptions("2026-09");
  assert.equal(options.length, 12);
  assert.deepEqual(options[0], { value: "2026-09", label: "2026年09月" });
  assert.deepEqual(options.at(-1), { value: "2027-08", label: "2027年08月" });
  assert.equal(addDevelopmentMonths("2026-12", 1), "2027-01");
  assert.equal(isSelectableDevelopmentPeriod("2027-08", "2026-09"), true);
  assert.equal(isSelectableDevelopmentPeriod("2026-08", "2026-09"), false);
});

test("historical groups retain only unfinished cards and precede the rolling window", () => {
  const items = [
    { id: 1, targetMonth: "2026-07", terminal: false },
    { id: 2, targetMonth: "2026-07", terminal: true },
    { id: 3, targetMonth: "2026-08", terminal: true },
    { id: 4, targetMonth: "2026-09", terminal: true },
  ];
  const groups = buildRequirementMonthGroups(items, {
    currentPeriod: "2026-09",
    isTerminal: (item) => item.terminal,
  });
  assert.equal(groups.length, 14);
  assert.deepEqual(groups.slice(0, 4).map((group) => group.key), [UNPLANNED_DEVELOPMENT_PERIOD, "2026-07", "2026-09", "2026-10"]);
  assert.deepEqual(groups[0].items, []);
  assert.deepEqual(groups[1].items.map((item) => item.id), [1]);
  assert.equal(groups.some((group) => group.key === "2026-08"), false);
  assert.deepEqual(groups[2].items.map((item) => item.id), [4]);
});

test("month lane totals include unplanned records and stay stable after scheduling", () => {
  const items = [
    { id: 1, targetMonth: "2026-08", terminal: true },
    { id: 2, targetMonth: "2026-08", terminal: false },
    { id: 3, targetMonth: "", terminal: false },
    { id: 4, targetMonth: "2027-09", terminal: false },
    { id: 5, targetMonth: "2026-09", terminal: false },
  ];
  const visibleTotal = () => buildRequirementMonthGroups(items, {
    currentPeriod: "2026-09",
    isTerminal: (item) => item.terminal,
  }).reduce((sum, group) => sum + group.items.length, 0);

  assert.equal(visibleTotal(), 3);
  items[2].targetMonth = "2026-10";
  assert.equal(visibleTotal(), 3);
  items.splice(1, 1);
  assert.equal(visibleTotal(), 2);
});

test("unplanned is the first choice and group, and serializes only as a null pair", () => {
  const options = buildRequirementDevelopmentPeriodOptions("2026-12");
  assert.equal(options.length, 13);
  assert.deepEqual(options[0], { value: UNPLANNED_DEVELOPMENT_PERIOD, label: "待规划" });
  assert.equal(options[1].value, "2026-12");
  assert.equal(options.at(-1).value, "2027-11");
  for (const period of [null, "", UNPLANNED_DEVELOPMENT_PERIOD]) {
    assert.equal(formatDevelopmentPeriod(period), "待规划");
    assert.equal(isSelectableRequirementDevelopmentPeriod(period, "2026-12"), true);
    assert.deepEqual(developmentPeriodPayload(period), { devYear: null, devMonth: null });
  }
  assert.deepEqual(developmentPeriodPayload("2027-01"), { devYear: 2027, devMonth: "1月" });
  assert.throws(() => developmentPeriodPayload("待规划"), TypeError);
  const items = [{ id: 1, targetMonth: "" }, { id: 2, targetMonth: null }, { id: 3, targetMonth: UNPLANNED_DEVELOPMENT_PERIOD, terminal: true }];
  const groups = buildRequirementMonthGroups(items, { currentPeriod: "2026-12" });
  assert.deepEqual(groups[0].items.map((item) => item.id), [1, 2, 3]);
  assert.deepEqual(buildScheduleDevelopmentPeriodOptions(items), [
    { value: "全部月份", label: "全部月份" }, { value: UNPLANNED_DEVELOPMENT_PERIOD, label: "待规划" },
  ]);
});

test("schedule options distinguish the same month in different years", () => {
  assert.deepEqual(buildScheduleDevelopmentPeriodOptions([
    { targetMonth: "2027-01" },
    { targetMonth: "2026-01" },
    { targetMonth: "2027-01" },
  ]), [
    { value: "全部月份", label: "全部月份" },
    { value: "2026-01", label: "2026年01月" },
    { value: "2027-01", label: "2027年01月" },
  ]);
});
