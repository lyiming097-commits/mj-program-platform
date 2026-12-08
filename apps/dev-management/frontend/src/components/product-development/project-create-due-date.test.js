import assert from "node:assert/strict";
import test from "node:test";
import { projectTemplateDueDate } from "./project-create-due-date.js";

const template = (...days) => ({ id: 1, stages: days.map((dueDays) => ({ dueDays })) });

test("template duration excludes the start, includes Saturdays and skips Sundays", () => {
  assert.equal(projectTemplateDueDate("2026-10-16", template(1)), "2026-10-17");
  assert.equal(projectTemplateDueDate("2026-10-16", template(2)), "2026-10-19");
  assert.equal(projectTemplateDueDate("2026-10-17", template(1)), "2026-10-19");
  assert.equal(projectTemplateDueDate("2026-10-18", template(1)), "2026-10-19");
  assert.equal(projectTemplateDueDate("2026-10-19", template(2, 0, 4)), "2026-10-26");
});

test("calendar dates remain correct across months, years and leap days", () => {
  assert.equal(projectTemplateDueDate("2026-10-31", template(1)), "2026-11-02");
  assert.equal(projectTemplateDueDate("2026-12-31", template(3)), "2027-01-04");
  assert.equal(projectTemplateDueDate("2028-02-28", template(1)), "2028-02-29");
  assert.equal(projectTemplateDueDate("2028-02-28", template(2)), "2028-03-01");
  assert.equal(projectTemplateDueDate("2027-02-28", template(1)), "2027-03-01");
  assert.equal(projectTemplateDueDate("0099-12-31", template(1)), "0100-01-01");
});

test("all cloned nodes contribute, with normalized and API duration fields supported", () => {
  assert.equal(projectTemplateDueDate("2026-10-19", {
    id: 1, stages: [{ estimatedDays: 2 }, { dueDays: 3, estimatedDays: 99 }, { dueDays: 1, isActive: false }],
  }), "2026-10-26");
});

test("incomplete or invalid inputs never produce a guessed date", () => {
  for (const start of ["", null, "2026-2-01", "2026-02-29", "2026-04-31", "0000-01-01", "2026-13-01", "invalid"]) {
    assert.equal(projectTemplateDueDate(start, template(1)), "");
  }
  for (const unavailable of [null, {}, { stages: [{ dueDays: 1 }] }, { id: 1 }, { id: 1, stages: [] }, { ...template(1), isActive: false }]) {
    assert.equal(projectTemplateDueDate("2026-10-19", unavailable), "");
  }
  for (const days of [0, null, undefined, "", "2", true, -1, 1.5, NaN, Infinity, Number.MAX_SAFE_INTEGER + 1]) {
    assert.equal(projectTemplateDueDate("2026-10-19", template(days)), "");
  }
  assert.equal(projectTemplateDueDate("2026-10-19", template(2, undefined)), "");
  assert.equal(projectTemplateDueDate("9999-12-31", template(1)), "");
  assert.equal(projectTemplateDueDate("2026-10-19", template(Number.MAX_SAFE_INTEGER)), "");
});

test("working-date calculation agrees with counting dates for all weekdays and multiple weeks", () => {
  for (let day = 12; day <= 18; day += 1) {
    for (const count of [1, 2, 5, 6, 7, 12, 15, 100]) {
      const start = `2026-10-${day}`;
      const expected = new Date(`${start}T00:00:00Z`);
      let counted = 0;
      while (counted < count) {
        expected.setUTCDate(expected.getUTCDate() + 1);
        if (expected.getUTCDay() !== 0) counted += 1;
      }
      assert.equal(projectTemplateDueDate(start, template(count)), expected.toISOString().slice(0, 10));
    }
  }
});
