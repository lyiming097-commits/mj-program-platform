import assert from "node:assert/strict";
import test from "node:test";
import { calendarDays, calendarHeadingMonth, calendarMonthStart, calendarWeekStart, shiftCalendarDate } from "./taskCalendar.js";
import { buildTaskTodoTimelineProjection } from "./taskTodoTimelineProjection.js";

test("six complete Monday-first rows retain partial months and leap days", () => {
  const dates = calendarDays(calendarMonthStart("2024-02"));
  assert.equal(dates.length, 42);
  assert.equal(dates[0], "2024-01-29");
  assert.equal(dates.at(-1), "2024-03-10");
  assert.ok(dates.includes("2024-02-29"));
  assert.equal(calendarWeekStart("2026-11-01"), "2026-10-26");
});

test("header follows the most visible dates rather than the first day of a month", () => {
  assert.equal(calendarHeadingMonth("2026-09-28"), "2026-10");
  assert.equal(calendarHeadingMonth("2026-10-05"), "2026-10", "27 October dates beat 15 November dates without October 1");
  assert.equal(calendarHeadingMonth("2026-10-12"), "2026-11", "22 November dates beat 20 October dates");
  assert.equal(calendarHeadingMonth("2026-12-28"), "2027-01");
  assert.equal(calendarHeadingMonth("2024-02-12"), "2024-03", "leap February contributes 18 dates, March 24");
  assert.equal(calendarHeadingMonth("2026-05-11"), "2026-05", "21/21 tie keeps the earlier month");
  assert.equal(calendarHeadingMonth("2023-12-11"), "2023-12", "year boundary tie keeps December");
  assert.equal(shiftCalendarDate("2026-12-28", 7), "2027-01-04");
  assert.equal(calendarHeadingMonth(calendarMonthStart("2027-01")), "2027-01");
  for (const year of [2024, 2026, 2027]) {
    for (let month = 1; month <= 12; month++) {
      const key = `${year}-${String(month).padStart(2, "0")}`;
      assert.equal(calendarHeadingMonth(calendarMonthStart(key)), key, "explicit month selection remains stable");
    }
  }
});

test("a scoped work plan builds only its active month for the task tree", () => {
  const projection = buildTaskTodoTimelineProjection([], "2026-12-07",
    { activeMonth: "2026-12", activeMonthOnly: true });
  assert.deepEqual(projection.years.flatMap((year) => year.months.map((month) => month.key)), ["2026-12"]);
});

test("visible-day counts match the real date projection, including neighbouring months and carried branches", () => {
  const tasks = [
    { id: "1", content: "跨月任务", startDate: "2026-10-30", estimatedCompletionDate: "2026-11-03", workflowStage: "processing" },
    { id: "2", content: "无日期任务", workflowStage: "processing" },
    { id: "3", content: "完成任务", startDate: "2026-10-19", estimatedCompletionDate: "2026-10-19", timelineEndDate: "2026-10-28", workflowStage: "completed" },
  ];
  const options = { categories: [{ id: "c", name: "工作", parentId: "" }], assignments: [{ taskId: "1", categoryId: "c" }] };
  const range = { start: "2026-10-19", end: "2026-11-29" };
  const calendar = buildTaskTodoTimelineProjection(tasks, "2026-10-19", { ...options, activeMonth: "", calendarRange: range });
  const days = calendar.years.flatMap((year) => year.months.flatMap((month) => month.weeks.flatMap((week) => week.days)));
  assert.equal(days.length, 42);
  assert.deepEqual(calendarDays(range.start), days.map((day) => day.date));
  for (const month of ["2026-10", "2026-11"]) {
    const projection = buildTaskTodoTimelineProjection(tasks, "2026-10-19", { ...options, activeMonth: month });
    const actual = projection.years.flatMap((year) => year.months).find((row) => row.key === month);
    for (const day of actual.weeks.flatMap((week) => week.days).filter((day) => day.inMonth && day.date >= range.start && day.date <= range.end)) {
      assert.equal(days.find((row) => row.date === day.date).taskCount, day.taskCount, day.date);
    }
  }
  const future = buildTaskTodoTimelineProjection([], "2026-10-19", { activeMonth: "2028-02" });
  assert.ok(future.years.find((year) => year.year === 2028).months.find((month) => month.key === "2028-02"));
});
