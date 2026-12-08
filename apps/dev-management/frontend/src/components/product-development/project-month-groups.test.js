import assert from "node:assert/strict";
import test from "node:test";
import { createProjectMonthClock, groupProjectHierarchy, groupProjectMonths, groupProjectOwners, isProjectOverdue, projectDeadlineMonth, projectGroupingDay } from "./project-month-groups.js";

test("started projects include the full deadline day regardless of status", () => {
  for (const status of ["需求分析", "进行中", "暂停", "已完成"]) {
    const project = { start: "2024-01-01", due: "2026-10-31", status };
    assert.equal(projectDeadlineMonth(project, "2026-10-30").key, "2026-10");
    assert.equal(projectDeadlineMonth(project, "2026-10-31").key, "2026-10");
    assert.equal(projectDeadlineMonth(project, "2026-11-01").key, "2026-10");
    assert.equal(projectDeadlineMonth({ ...project, due: "2027-02-01" }, "2026-11-01").key, "2026-11");
  }
});

test("future starts stay in their start year-month until the start day, regardless of status or missing deadline", () => {
  for (const status of ["未开始", "需求分析", "进行中", "暂停", "已完成"]) {
    for (const due of ["2027-03-01", null, "", "invalid"]) {
      const project = { start: "2026-12-15", due, status };
      assert.equal(projectDeadlineMonth(project, "2026-10-31").key, "2026-12");
      assert.equal(projectDeadlineMonth(project, "2026-12-14").key, "2026-12");
      assert.equal(projectDeadlineMonth(project, "2026-12-15").key, "2026-12");
      assert.equal(projectDeadlineMonth(project, "2027-01-01").key, "2027-01");
    }
  }
  assert.equal(projectDeadlineMonth({ start: "2027-01-01" }, "2026-12-31").label, "2027年1月");
  assert.equal(projectDeadlineMonth({ start: "2024-02-29" }, "2024-01-31").key, "2024-02");
  // Invalid date ranges must not move already overdue records out of their deadline month.
  assert.equal(projectDeadlineMonth({ start: "2027-01-01", due: "2026-09-30" }, "2026-10-31").key, "2026-09");
});

test("missing or invalid starts retain deadline grouping without guessing a start month", () => {
  for (const start of [null, undefined, "", "bad", "2027-02-29", "2026-13-01", "2027-01-32", "0000-01-01"]) {
    assert.equal(projectDeadlineMonth({ start, due: "2027-03-01" }, "2026-11-01").key, "2026-11");
    assert.equal(projectDeadlineMonth({ start, due: "2026-10-31" }, "2026-11-01").key, "2026-10");
  }
});

test("missing and invalid deadlines follow today; real leap days and years remain separate", () => {
  for (const due of [null, undefined, "", "bad", "2026-02-29", "2024-02-30", "2026-13-01", "2026-00-01", "2026-10-00", "0000-01-01"]) {
    assert.equal(projectDeadlineMonth({ due }, "2026-11-01").key, "2026-11");
  }
  assert.equal(projectDeadlineMonth({ due: "2024-02-29" }, "2024-03-01").key, "2024-02");
  assert.equal(projectDeadlineMonth({ due: "2026-12-31" }, "2027-01-01").key, "2026-12");
  assert.equal(projectDeadlineMonth({ due: "2025-10-01" }, "2026-10-22").label, "2025年10月");
  assert.equal(projectDeadlineMonth({}, "2027-01-01").label, "2027年1月");
});

test("current calendar day is always Beijing time, including UTC midnight boundaries", () => {
  assert.equal(projectGroupingDay(new Date("2026-10-31T15:59:59Z")), "2026-10-31");
  assert.equal(projectGroupingDay(new Date("2026-10-31T16:00:00Z")), "2026-11-01");
  assert.equal(projectGroupingDay(new Date("2026-12-31T16:00:00Z")), "2027-01-01");
});

test("groups contain each matching project once, sort year-month then selected priority/start/name, and do not mutate data", () => {
  const projects = [
    { id: 1, due: "2026-12-01", priority: "P2", start: "2026-08-01", name: "甲" },
    { id: 2, due: "2025-10-01", priority: "P0" },
    { id: 3, due: "2026-10-01", priority: "P0" },
    { id: 4, due: "", priority: "P0", start: "2026-09-01", name: "乙" },
    { id: 5, due: "", priority: "P0", start: "2026-09-01", name: "甲" },
    { id: 6, due: null, priority: "P0", start: "2026-08-01", name: "丙" },
  ];
  const snapshot = structuredClone(projects);
  const groups = groupProjectMonths(projects, { today: "2026-11-01", priorityRank: (p) => Number(p.slice(1)), sortBy: "priority" });
  assert.deepEqual(groups.map((g) => g.key), ["2025-10", "2026-10", "2026-11"]);
  assert.deepEqual(groups[2].projects.map((p) => p.id), [6, 5, 4, 1]);
  assert.equal(new Set(groups.flatMap((g) => g.projects.map((p) => p.id))).size, projects.length);
  assert.deepEqual(projects, snapshot);
  assert.deepEqual(groupProjectMonths([], { today: "2026-11-01" }), []);
});

test("deadline sorting is ascending within each month, puts invalid deadlines last and uses priority for ties", () => {
  const projects = [
    { id: 1, due: "2026-11-20", start: "2026-09-01", priority: "P3", name: "中旬" },
    { id: 2, due: "2026-11-05", start: "2026-08-01", priority: "P1", name: "同日乙" },
    { id: 3, due: "2026-11-05", start: "2026-10-15", priority: "P0", name: "同日甲" },
    { id: 4, due: "invalid", start: "2026-10-01", priority: "P2", name: "无效日期" },
    { id: 5, due: "", start: "2026-10-20", priority: "P0", name: "无截止日期" },
  ];
  const priorityRank = (priority) => ({ P0: 0, P1: 1, P2: 2, P3: 3 }[priority] ?? 4);
  const groups = groupProjectMonths(projects, {
    today: "2026-11-01", priorityRank, sortBy: "deadline",
  });
  assert.deepEqual(groups.map((group) => group.key), ["2026-11"]);
  assert.deepEqual(groups[0].projects.map((project) => project.id), [3, 2, 1, 5, 4]);
});

test("priority sorting retains configured rank within groups and keeps month order independent", () => {
  const projects = [
    { id: 1, due: "2026-12-20", start: "2026-12-01", priority: "P2", name: "十二月低优先级" },
    { id: 2, due: "2026-11-20", start: "2026-10-02", priority: "P1", name: "十一月中优先级" },
    { id: 3, due: "2026-11-05", start: "2026-10-03", priority: "P0", name: "十一月高优先级" },
    { id: 4, due: "", start: "2026-10-01", priority: "P0", name: "十一月组缺截止" },
  ];
  const groups = groupProjectMonths(projects, {
    desktop: true,
    today: "2026-11-01",
    priorityRank: (priority) => ({ P0: 0, P1: 1, P2: 2 }[priority] ?? 3),
    sortBy: "priority",
  });
  assert.deepEqual(groups.map((group) => group.key), ["2026-11", "2026-12"]);
  assert.deepEqual(groups[0].projects.map((project) => project.id), [4, 3, 2]);
  assert.deepEqual(groups[1].projects.map((project) => project.id), [1]);
});

test("deadline groups use desktop rules without a viewport option", () => {
  const projects = [{id:1,due:"2027-01-01",start:"2025-09-01",priority:"P2"},{id:2,due:"2027-01-01",start:"2026-09-01",priority:"P0"}];
  const groups = groupProjectMonths(projects, {today:"2026-11-01",sortBy:"deadline",priorityRank:p=>({P0:0,P2:2}[p])});
  assert.deepEqual(groups.map(g=>g.label), ["2026年11月"]);
  assert.deepEqual(groups[0].projects.map(p=>p.id), [2,1]);
});

test("owner groups use stable IDs, separate duplicate names, group legacy snapshots and leave unassigned last", () => {
  const projects = [
    { id: 1, ownerUserId: "user-2", owner: "张三", due: "2026-11-20" },
    { id: 2, ownerUserId: "user-1", owner: "张三", due: "2026-11-10" },
    { id: 3, ownerUserId: "", owner: "李四", due: "2026-11-05" },
    { id: 4, ownerUserId: null, owner: "", due: "2026-11-01" },
    { id: 5, ownerUserId: "user-1", owner: "张三", due: "2026-11-01" },
    { id: 6, ownerUserId: undefined, owner: "李四", due: "2026-11-15" },
  ];
  const snapshot = structuredClone(projects);
  const groups = groupProjectOwners(projects, {
    priorityRank: (priority) => ({ P0: 0, P1: 1, P2: 2 }[priority] ?? 3),
  });

  assert.deepEqual(groups.map((group) => group.label), [
    "李四", "张三", "张三", "未指定负责人",
  ]);
  assert.deepEqual(groups.map((group) => group.projects.map((project) => project.id)), [
    [3, 6], [5, 2], [1], [4],
  ]);
  assert.deepEqual(groups.map((group) => group.key), [
    "owner:name:李四", "owner:id:user-1", "owner:id:user-2", "owner:unassigned",
  ]);
  assert.deepEqual(projects, snapshot);
});

test("owner groups preserve the configured project sort inside each group", () => {
  const projects = [
    { id: 1, ownerUserId: "user-1", owner: "张三", due: "2026-11-20", priority: "P0", start: "2026-08-01", name: "甲" },
    { id: 2, ownerUserId: "user-1", owner: "张三", due: "2026-11-05", priority: "P2", start: "2026-08-01", name: "乙" },
    { id: 3, ownerUserId: "user-1", owner: "张三", due: "2026-11-10", priority: "P1", start: "2026-08-01", name: "丙" },
  ];
  const priorityRank = (priority) => ({ P0: 0, P1: 1, P2: 2 }[priority] ?? 3);
  const deadlineGroups = groupProjectOwners(projects, { priorityRank, sortBy: "deadline" });
  const priorityGroups = groupProjectOwners(projects, { priorityRank, sortBy: "priority" });
  assert.deepEqual(deadlineGroups[0].projects.map((project) => project.id), [2, 3, 1]);
  assert.deepEqual(priorityGroups[0].projects.map((project) => project.id), [1, 3, 2]);
});

test("overdue projects are separated after their Beijing deadline day and grouped only by owner", () => {
  for (const status of ["进行中", "暂停", "已完成"]) {
    assert.equal(isProjectOverdue({ due: "2026-10-30", status }, "2026-10-31"), true);
    assert.equal(isProjectOverdue({ due: "2026-10-31", status }, "2026-10-31"), false);
  }
  for (const due of [null, "", "invalid", "2026-02-29"]) {
    assert.equal(isProjectOverdue({ due }, "2026-10-31"), false);
  }

  const projects = [
    { id: 1, ownerUserId: "user-1", owner: "甲负责人", due: "2026-10-30", priority: "P2" },
    { id: 2, ownerUserId: "user-1", owner: "甲负责人", due: "2026-10-31", priority: "P0" },
    { id: 3, ownerUserId: "user-2", owner: "乙负责人", due: "invalid", priority: "P1" },
    { id: 4, ownerUserId: "user-2", owner: "乙负责人", due: "2026-10-30", priority: "P3" },
    { id: 5, ownerUserId: "", owner: "", due: null, priority: "P1" },
  ];
  const priorityRank = (priority) => ({ P0: 0, P1: 1, P2: 2, P3: 3 }[priority] ?? 4);
  const groups = groupProjectHierarchy(projects, {
    today: "2026-10-31", priorityRank, sortBy: "priority", groupingMode: "owner-month",
  });

  assert.equal(groups[0].axis, "overdue");
  assert.equal(groups[0].label, "逾期项目");
  assert.equal(groups[0].projectCount, 2);
  assert.deepEqual(groups[0].children.map((group) => group.label), ["甲负责人", "乙负责人"]);
  assert.deepEqual(groups[0].children.map((group) => group.projects.map((project) => project.id)), [[1], [4]]);
  assert.equal(groups[0].children.every((group) => group.children === null), true);
  assert.deepEqual(groups.slice(1).map((group) => group.label), ["未指定负责人", "甲负责人", "乙负责人"]);
  assert.deepEqual(groups.slice(1).map((group) => group.children.map((month) => month.label)), [
    ["2026年10月"], ["2026年10月"], ["2026年10月"],
  ]);
  const ids = groups.flatMap((group) => group.children.flatMap((child) => (
    child.children ? child.children.flatMap((month) => month.projects.map((project) => project.id))
      : child.projects.map((project) => project.id)
  )));
  assert.deepEqual(ids.sort((left, right) => left - right), [1, 2, 3, 4, 5]);
});

test("owner-first hierarchy puts unassigned projects first when there is no overdue group", () => {
  const groups = groupProjectHierarchy([
    { id: 1, ownerUserId: "user-2", owner: "乙负责人", due: "2026-11-20", start: "2026-10-01" },
    { id: 2, ownerUserId: "", owner: "", due: "2026-11-10", start: "2026-10-01" },
    { id: 3, ownerUserId: "user-1", owner: "甲负责人", due: "2026-11-05", start: "2026-10-01" },
  ], { today: "2026-10-31", groupingMode: "owner-month" });

  assert.deepEqual(groups.map((group) => group.label), ["未指定负责人", "甲负责人", "乙负责人"]);
  assert.equal(groups.every((group) => group.axis === "owner"), true);
});

test("month-owner mode nests owners under months", () => {
  const projects = [
    { id: 1, ownerUserId: "user-1", owner: "甲负责人", due: "2026-10-30", start: "2026-09-01" },
    { id: 2, ownerUserId: "user-1", owner: "甲负责人", due: "2026-10-31", start: "2026-09-01" },
    { id: 3, ownerUserId: "user-2", owner: "乙负责人", due: "2026-10-31", start: "2026-08-01" },
    { id: 4, ownerUserId: "", owner: "", due: "2026-10-31", start: "2026-09-01" },
  ];
  const groups = groupProjectHierarchy(projects, {
    today: "2026-10-31", groupingMode: "month-owner",
  });
  assert.deepEqual(groups.map((group) => group.label), ["逾期项目", "2026年10月"]);
  assert.deepEqual(groups[0].children.map((group) => group.label), ["甲负责人"]);
  assert.deepEqual(groups[1].children.map((group) => group.label), ["甲负责人", "乙负责人", "未指定负责人"]);
  assert.deepEqual(groups[1].children.map((group) => group.projects.map((project) => project.id)), [[2], [3], [4]]);

});

test("month clock checks every minute, emits only changed days and stops in hidden/inactive layouts and on disposal", () => {
  let time = new Date("2026-10-31T15:59:30Z");
  let active = true;
  let callback = null;
  const changes = [];
  const listeners = new Set();
  const doc = { visibilityState: "visible", addEventListener: (_, fn) => listeners.add(fn), removeEventListener: (_, fn) => listeners.delete(fn) };
  const clock = createProjectMonthClock({
    isActive: () => active, now: () => time, documentRef: doc,
    onDayChange: (day) => changes.push(day),
    setTimer: (fn, delay) => { assert.equal(delay, 60_000); assert.equal(callback, null); callback = fn; return 1; },
    clearTimer: () => { callback = null; },
  });
  const tick = () => { const run = callback; callback = null; run(); };
  clock.start(); clock.start();
  assert.equal(listeners.size, 1);
  tick();
  assert.deepEqual(changes, ["2026-10-31"]);
  time = new Date("2026-10-31T16:00:30Z"); tick();
  assert.deepEqual(changes, ["2026-10-31", "2026-11-01"]);
  doc.visibilityState = "hidden"; listeners.forEach((fn) => fn());
  assert.equal(callback, null);
  time = new Date("2026-12-31T16:00:30Z");
  doc.visibilityState = "visible"; listeners.forEach((fn) => fn());
  assert.equal(changes.at(-1), "2027-01-01");
  active = false; clock.sync(); assert.equal(callback, null);
  time = new Date("2027-02-01T16:00:30Z");
  active = true; clock.sync(); assert.equal(changes.at(-1), "2027-02-02");
  clock.stop(); clock.sync();
  assert.equal(callback, null); assert.equal(listeners.size, 0);
});
