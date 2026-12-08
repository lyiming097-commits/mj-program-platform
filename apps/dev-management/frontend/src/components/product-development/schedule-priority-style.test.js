import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

const requirements = readFileSync(new URL("./RequirementsBoard.vue", import.meta.url), "utf8");
const schedule = readFileSync(new URL("./ScheduleRecordCard.vue", import.meta.url), "utf8");

function cssRule(source, selector) {
  const escapedSelector = selector.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const match = source.match(new RegExp(`${escapedSelector}\\s*\\{([^}]*)\\}`));
  assert.ok(match, `Missing CSS rule: ${selector}`);
  return match[1];
}

function assertPalette(rule, background, color) {
  assert.match(rule, new RegExp(`background:\\s*${background}`));
  assert.match(rule, new RegExp(`color:\\s*${color}`));
}

test("schedule P2 badge matches requirement management without changing its compact metrics", () => {
  const expectedBackground = "#e9f0ff";
  const expectedColor = "#1f57c9";

  assertPalette(cssRule(requirements, ".product-mini-tag.is-p2"), expectedBackground, expectedColor);
  assertPalette(cssRule(requirements, ".product-priority-mark.is-p2"), expectedBackground, expectedColor);
  assertPalette(cssRule(schedule, ".pd-priority--p2"), expectedBackground, expectedColor);

  const scheduleBadge = cssRule(schedule, ".pd-priority");
  assert.match(scheduleBadge, /min-width:\s*24px/);
  assert.match(scheduleBadge, /height:\s*18px/);
  assert.match(scheduleBadge, /border-radius:\s*3px/);
  assert.match(scheduleBadge, /font-size:\s*9px/);

  assertPalette(cssRule(schedule, ".pd-priority--p0"), "#fef2f2", "#dc2626");
  assertPalette(cssRule(schedule, ".pd-priority--p1"), "#fff7ed", "#ea580c");
  assertPalette(cssRule(schedule, ".pd-priority--p3"), "#f1f5f9", "#64748b");
});
