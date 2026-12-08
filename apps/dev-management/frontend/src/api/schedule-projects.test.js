import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

// Load the real mapper and pagination with only the transport substituted.
const stub = `export const apiGet = (...args) => globalThis.__scheduleApiGet(...args);
export const apiDelete = () => {}; export const apiFetchRaw = () => {};
export const apiPatch = (...args) => globalThis.__scheduleApiPatch(...args); export const apiPost = (...args) => globalThis.__scheduleApiPost(...args); export const apiUploadWithProgress = () => {};`;
const transport = `data:text/javascript;base64,${Buffer.from(stub).toString("base64")}`;
const source = readFileSync(new URL("./dev-management.js", import.meta.url), "utf8")
  .replace(/from "@\/api"/g, `from "${transport}"`)
  .replace(/from "@\/([^\"]+)"/g, (_, path) => `from "${new URL(`../${path.endsWith(".js") ? path : `${path}.js`}`, import.meta.url).href}"`);
const { mapTask, reorderProjectStageTasks, mapProject, templatePayload, listScheduleProjects, listProjectCards, listProjectTemplateSummaries, listTasks, getTask, projectPayload, updateProject, updateProjectProducts, previewProjectTemplateSync, syncProjectTemplate, listEmployeeDirectory } = await import(`data:text/javascript;base64,${Buffer.from(source).toString("base64")}`);

test("employee directory opts into a single department snapshot without changing legacy requests", async () => {
  const calls = [];
  const snapshot = { items: [{ userId: "a", departments: [{ deptId: 1 }] }], departments: [{ deptId: 1, name: "研发部", children: [] }], orgRevision: 33 };
  globalThis.__scheduleApiGet = async (path, params) => { calls.push({ path, params }); return snapshot; };
  try {
    const legacy = await listEmployeeDirectory();
    assert.equal("departments" in legacy, false);
    const extended = await listEmployeeDirectory({ includeExternal: true, includeDepartments: true });
    assert.deepEqual(extended, { items: snapshot.items, orgRevision: 33, departments: snapshot.departments });
    assert.deepEqual(calls.map((call) => call.params), [{}, { includeExternal: true, includeDepartments: true }]);
  } finally { delete globalThis.__scheduleApiGet; }
});

test("task mapping preserves the full completion instant independently of the Beijing display date", () => {
  const raw = { id: 1, completedAt: "2026-10-22T16:30:45Z", completedSortOrder: 0 };
  const task = mapTask(raw);
  assert.equal(task.completedAt, "2026-10-23");
  assert.equal(task.completedTimestamp, raw.completedAt);
  assert.equal(task.completedSortOrder, 0);
});

test("linked project requirements normalize saved details without replacing explicit empty descriptions", () => {
  const requirements = [
    { id: 1, summary: "后盖需要支持开启。\n保留多行详情", isConversion: true },
    { id: 2, description: "当前详情", summary: "旧字段内容" },
    { id: 3, description: null, summary: "兼容服务端详情" },
    { id: 4, description: "", summary: "不能覆盖显式空值" },
    { id: 5 },
  ];
  const original = structuredClone(requirements);
  const mapped = mapProject({ id: 1, requirements }).requirements;
  assert.deepEqual(mapped.map((item) => item.description), [
    "后盖需要支持开启。\n保留多行详情", "当前详情", "兼容服务端详情", "", "",
  ]);
  assert.equal(mapped[0].isConversion, true);
  assert.deepEqual(requirements, original);
});

test("task ordering adds completed IDs only for completion-aware callers", async () => {
  const calls = [];
  globalThis.__scheduleApiPost = async (path, body) => {
    calls.push({ path, body });
    return { taskLayoutVersion: "latest-layout", items: body.taskIds.map((id) => ({ id, completedSortOrder: body.completedTaskIds?.indexOf(id) ?? null })) };
  };
  try {
    await reorderProjectStageTasks(1, 11, ["2", "1"]);
    const saved = await reorderProjectStageTasks(1, 11, ["2", "1"], [], ["1"]);
    await reorderProjectStageTasks(1, 11, [2, 1], [], []);
    assert.deepEqual(calls.map((call) => call.body), [
      { taskIds: [2, 1] }, { taskIds: [2, 1], completedTaskIds: [1] }, { taskIds: [2, 1], completedTaskIds: [] },
    ]);
    assert.equal(saved[1].completedSortOrder, 0);
    assert.equal(saved[1].taskLayoutVersion, "latest-layout");
  } finally { delete globalThis.__scheduleApiPost; }
});

test("new template tasks and outputs never reuse a retained item's positional key", () => {
  const stages = [{ stageKey: "original", name: "节点", tasks: [
    { name: "新增首项" }, { taskKey: "task-1-1", name: "原首项" },
    { taskKey: "task-1-1-1", name: "保留其他任务" }, { name: "新增末项" },
  ], outputs: [
    { name: "新增成果" }, { outputKey: "output-1-1", name: "原成果" },
  ] }];
  const before = structuredClone(stages);
  const saved = templatePayload({ stages }).stages[0];
  assert.equal(new Set(saved.tasks.map((item) => item.taskKey)).size, 4);
  assert.equal(new Set(saved.outputs.map((item) => item.outputKey)).size, 2);
  assert.deepEqual(saved.tasks.slice(1, 3).map((item) => item.taskKey), ["task-1-1", "task-1-1-1"]);
  assert.equal(saved.outputs[1].outputKey, "output-1-1");
  assert.deepEqual(stages, before);
});

test("template task and output identities survive deletion, reordering and repeated saves", () => {
  for (const [field, key] of [["tasks", "taskKey"], ["outputs", "outputKey"]]) {
    const first = templatePayload({ stages: [{ name: "节点", [field]: [{ name: "首项" }, { name: "保留项" }] }] });
    const retained = first.stages[0][field][1];
    first.stages[0][field] = [retained, { name: "新增项" }];
    const second = templatePayload(first);
    const items = second.stages[0][field];
    assert.equal(items[0][key], retained[key]);
    assert.notEqual(items[1][key], retained[key]);
    const reversedKeys = [items[1][key], items[0][key]];
    second.stages[0][field].reverse();
    assert.deepEqual(templatePayload(second).stages[0][field].map((item) => item[key]), reversedKeys);
  }
});

test("template synchronization posts only the preview contract to projects and maps saved execution data", async () => {
  const calls = [];
  const preview = { templateVersion: "source-version", previewToken: "signed-preview", conflicts: ["成果受保护"], canSync: true,
    skippedChanges: [{ kind: "output", path: "验证 / 报告", action: "remove", reason: "成果受保护" }], outcome: "partial" };
  globalThis.__scheduleApiPost = async (path, body) => {
    calls.push({ path, body });
    return path.endsWith("/preview") ? preview : { ...preview, project: {
      id: 7, projectType: "硬件修复", currentStageId: 12,
      stages: [{ id: 12, tasks: [{ id: 20, name: "保留任务", status: "完成", progress: "已有执行数据" }],
        outputs: [{ id: 31, name: "成果一", sortOrder: 0 }, { id: 30, name: "成果二", sortOrder: 1 }] }],
    } };
  };
  try {
    assert.deepEqual(await previewProjectTemplateSync(7, "2"), preview);
    await previewProjectTemplateSync(8, "2", preview.templateVersion);
    const saved = await syncProjectTemplate(7, 2, preview.previewToken, preview.templateVersion);
    assert.deepEqual(calls, [
      { path: "/api/dev-management/projects/7/template-sync/preview", body: { templateId: 2 } },
      { path: "/api/dev-management/projects/8/template-sync/preview", body: { templateId: 2, templateVersion: "source-version" } },
      { path: "/api/dev-management/projects/7/template-sync", body: { templateId: 2, previewToken: "signed-preview", templateVersion: "source-version" } },
    ]);
    assert.equal(saved.project.tasks[0].status, "完成");
    assert.equal(saved.outcome, "partial");
    assert.deepEqual(saved.skippedChanges, preview.skippedChanges);
    assert.equal(saved.project.tasks[0].progressText, "已有执行数据");
    assert.deepEqual(saved.project.stages[0].outputs.map((output) => [output.id, output.sortOrder]), [[31, 0], [30, 1]]);
  } finally { delete globalThis.__scheduleApiPost; }
});

test("project mapper preserves the authoritative collection and ordinary updates omit product writes", async () => {
  const products = [{ productSource: "archive", productArchiveId: 101 }, { productSource: "custom", customProductId: 202, customTreeId: 2 }];
  const project = mapProject({ id: 1, name: "项目", productSource: "archive", productArchiveId: 101, products });
  assert.equal(project.products.length, 2);
  assert.deepEqual(mapProject({ ...project, products: [] }).products, []);
  assert.deepEqual(projectPayload(project).products, products.map(({ customTreeId, ...product }) => product));
  const calls = [];
  globalThis.__scheduleApiPatch = async (path, body) => { calls.push({ path, body }); return { ...project, ...body }; };
  try {
    await updateProject(1, { ...project, name: "改名" });
    for (const field of ["products", "productSource", "productArchiveId", "customProductId"]) assert.equal(field in calls[0].body, false, field);
    await updateProjectProducts(1, []);
    assert.deepEqual(calls[1].body, { products: [] });
  } finally { delete globalThis.__scheduleApiPatch; }
});

test("lightweight projects preserve complete association IDs and full detail arrays remain authoritative", () => {
  const raw = { id: 1, requirementIds: [10, 20], softwareDefectIds: [30, 40] };
  const result = mapProject(raw);
  assert.deepEqual(result.requirementIds, [10, 20]);
  assert.deepEqual(result.softwareDefectIds, [30, 40]);
  result.requirementIds.push(50);
  assert.deepEqual(raw.requirementIds, [10, 20]);
  const full = mapProject({ ...raw, requirements: [{ id: 99 }], softwareDefects: [] });
  assert.deepEqual(full.requirementIds, [99]);
  assert.deepEqual(full.softwareDefectIds, []);
});

test("schedule projects fetch every page with schedule mode and retain unlinked projects", async () => {
  const calls = [];
  globalThis.__scheduleApiGet = async (path, params) => {
    calls.push({ path, params });
    const id = params.page || 1;
    return { totalPages: 3, items: [{ id, requirementIds: id === 3 ? [] : [id + 10], softwareDefectIds: [id + 20] }] };
  };
  try {
    const items = await listScheduleProjects({ pageSize: 2 });
    assert.deepEqual(items.map((item) => item.id), [1, 2, 3]);
    assert.deepEqual(items[2].requirementIds, []);
    assert.deepEqual(items[2].softwareDefectIds, [23]);
    assert.ok(items.every((item) => item._scheduleSummary));
    assert.deepEqual(calls.map(({ path, params }) => [path, params.include, params.page || 1]), [
      ["/api/dev-management/projects", "schedule", 1],
      ["/api/dev-management/projects", "schedule", 2],
      ["/api/dev-management/projects", "schedule", 3],
    ]);
  } finally { delete globalThis.__scheduleApiGet; }
});

test("project cards fetch all pages and preserve priority, current node and associations without tags", async () => {
  const calls = [];
  globalThis.__scheduleApiGet = async (path, params) => {
    calls.push({ path, params });
    return { totalPages: 2, items: [{
      id: params.page || 1, priority: "P1", customer: "客户甲", currentStageId: 12,
      access: { canManage: true, canEdit: true, canManageLifecycle: false },
      requirementIds: [21, 22], softwareDefectIds: [31],
      stages: [{ id: 11, name: "规划", sequenceNo: 1 }, {
        id: 12, name: "设计", sequenceNo: 2, lifecyclePeriod: "middle",
        plannedDue: "2026-10-20", actualEnd: "2026-10-19",
      }],
    }] };
  };
  try {
    const cards = await listProjectCards();
    assert.deepEqual(cards.map((item) => item.id), [1, 2]);
    assert.ok(calls.every(({ params }) => params.include === "cards"));
    assert.equal(cards[0].stageIndex, 1);
    assert.equal(cards[0].priority, "P1");
    assert.equal(cards[0].access.canEdit, true);
    assert.equal(cards[0].access.canManageLifecycle, false);
    assert.equal(cards[0].access.canManage, true);
    assert.equal("tagName" in cards[0].stages[1], false);
    assert.equal("tagId" in cards[0].stages[1], false);
    assert.deepEqual(cards[0].requirementIds, [21, 22]);
    assert.deepEqual(cards[0].softwareDefectIds, [31]);
    assert.ok(cards.every((item) => item._cardSummary));
    calls.length = 0;
    await listProjectTemplateSummaries({ active: "true" });
    assert.ok(calls.every(({ path, params }) => path.endsWith("/templates") && params.include === "summary" && params.active === "true"));
  } finally { delete globalThis.__scheduleApiGet; }
});

test("task list reads all pages and marks omitted attachments separately from a loaded empty detail", async () => {
  const calls = [];
  globalThis.__scheduleApiGet = async (path, params = {}) => {
    calls.push({ path, params });
    if (path.endsWith("/tasks/1")) return { id: 1, projectId: 2, attachments: [] };
    return { totalPages: 3, items: [{ id: params.page || 1, projectId: 2, stageId: 5, detail: "任务详情", progress: "任务进展" }] };
  };
  try {
    const tasks = await listTasks();
    assert.deepEqual(tasks.map((item) => item.id), [1, 2, 3]);
    assert.ok(tasks.every((item) => item._attachmentsLoaded === false));
    assert.equal(tasks[0].detail, "任务详情");
    assert.equal(tasks[0].progressText, "任务进展");
    assert.deepEqual(calls.map(({ params }) => params.page || 1), [1, 2, 3]);
    const detail = await getTask(1);
    assert.equal(detail._attachmentsLoaded, true);
    assert.deepEqual(detail.attachments, []);
  } finally { delete globalThis.__scheduleApiGet; }
});
