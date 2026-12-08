import assert from "node:assert/strict";
import test from "node:test";
import { taskDeadlineBadge } from "./taskDeadlineBadge.js";

const badge = (date, today) => taskDeadlineBadge(date, "processing", today);

test("countdown preserves literal years 0001 through 0099 and the century boundary", () => {
  for (const [date, today, label] of [
    ["0001-01-02", "0001-01-01", "-1"],
    ["0099-12-31", "0099-12-30", "-1"],
    ["0100-01-01", "0099-12-31", "-1"],
    ["0099-12-31", "0100-01-01", "+1"],
    ["0001-01-01", "0001-01-01", "0"],
  ]) assert.equal(badge(date, today)?.label, label, `${today} → ${date}`);
});

test("countdown includes valid leap days in early years and leap centuries", () => {
  for (const year of ["0004", "0096", "0400", "2000", "2024"]) {
    assert.equal(badge(`${year}-02-29`, `${year}-02-28`)?.label, "-1", `${year} leap day`);
    assert.equal(badge(`${year}-03-01`, `${year}-02-28`)?.label, "-2", `${year} leap span`);
  }
});

test("countdown rejects invalid calendar dates in both date operands", () => {
  for (const invalid of ["0000-01-01", "0001-02-29", "0099-02-29", "0100-02-29", "1900-02-29", "2100-02-29",
    "2026-04-31", "2026-00-10", "2026-13-01", "2026-01-00"]) {
    assert.equal(badge(invalid, "2026-11-25"), null, `invalid deadline ${invalid}`);
    assert.equal(badge("2026-11-25", invalid), null, `invalid current day ${invalid}`);
  }
});

test("current-year countdown labels and warning boundaries retain their meaning", () => {
  for (const [date, label, tone] of [
    ["2026-11-30", "-5", "upcoming"],
    ["2026-11-28", "-3", "warning"],
    ["2026-11-25", "0", "warning"],
    ["2026-11-23", "+2", "overdue"],
  ]) {
    const result = badge(date, "2026-11-25");
    assert.equal(result?.label, label);
    assert.equal(result?.tone, tone);
  }
});
