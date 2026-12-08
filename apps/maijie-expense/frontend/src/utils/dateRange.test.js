import assert from "node:assert/strict";
import test from "node:test";

import { calendarDays, formatLocalDate, orderedRange, parseLocalDate } from "./dateRange.js";

test("calendar grid contains six complete weeks and marks adjacent months", () => {
  const days = calendarDays(new Date(2026, 8, 1));
  assert.equal(days.length, 42);
  assert.equal(days[0].iso, "2026-08-30");
  assert.equal(days[2].iso, "2026-09-01");
  assert.equal(days[41].iso, "2026-10-10");
  assert.equal(days[2].currentMonth, true);
  assert.equal(days[0].currentMonth, false);
});

test("date range helpers preserve local dates and order reverse selections", () => {
  assert.equal(formatLocalDate(parseLocalDate("2026-09-24")), "2026-09-24");
  assert.deepEqual(orderedRange("2026-09-24", "2026-09-01"), ["2026-09-01", "2026-09-24"]);
});
