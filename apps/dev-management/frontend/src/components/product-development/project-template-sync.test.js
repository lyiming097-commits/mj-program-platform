import assert from "node:assert/strict";
import test from "node:test";
import { syncTemplateProjects, templateSyncBatchCompletion, templateSyncCandidates, templateSyncPreviewForDisplay, templateSyncReady } from "./project-template-sync.js";

test("candidate filtering preserves server order and project identity without mutating input", () => {
  const projects = [{ id: 1, type: "硬件修复" }, { id: 2, type: "软件修复" }, { id: 3, type: "硬件修复" }];
  const before = structuredClone(projects);
  assert.deepEqual(templateSyncCandidates(projects, "硬件修复").map((p) => p.id), [1, 3]);
  assert.deepEqual(projects, before);
});

test("only fresh, actionable previews can be submitted", () => {
  const entry = { preview: { canSync: true, noChanges: false } };
  assert.equal(templateSyncReady(entry), true);
  for (const values of [{ loading: true }, { stale: true }, { status: "success" }, { status: "saving" },
    { preview: { canSync: false } }, { preview: { canSync: true, noChanges: true } }]) {
    assert.equal(templateSyncReady({ ...entry, ...values }), false);
  }
  assert.equal(templateSyncReady(null), false);
});

test("batch completion requires every captured selection to be fully saved or freshly unchanged", () => {
  const ready = { id: 1, preview: { canSync: true, noChanges: false }, status: "pending" };
  const unchanged = { id: 2, preview: { noChanges: true, conflicts: [], skippedChanges: [] }, status: "noop" };
  const result = { results: [{ id: 1, success: true, outcome: "complete" }], sourceChanged: false };
  assert.deepEqual(templateSyncBatchCompletion([ready, unchanged], result), { syncedCount: 1, unchangedCount: 1 });
  assert.deepEqual(templateSyncBatchCompletion([ready], result), { syncedCount: 1, unchangedCount: 0 });
  for (const patch of [{ stale: true }, { loading: true }, { error: "预览失败" },
    { preview: null }, { preview: { noChanges: false } }, { preview: { noChanges: true, conflicts: ["冲突"] } },
    { preview: { noChanges: true, skippedChanges: [{}] } }]) {
    assert.equal(templateSyncBatchCompletion([ready, { ...unchanged, ...patch }], result), null);
  }
  for (const outcome of ["partial", "no_changes"]) {
    assert.equal(templateSyncBatchCompletion([ready, unchanged], { results: [{ id: 1, success: true, outcome }] }), null);
  }
  assert.equal(templateSyncBatchCompletion([ready], { ...result, sourceChanged: true }), null);
  assert.equal(templateSyncBatchCompletion([ready], { results: [{ id: 1, success: false }] }), null);
  assert.equal(templateSyncBatchCompletion([ready, { ...ready, id: 3 }], result), null);
  assert.equal(templateSyncBatchCompletion([unchanged], { results: [] }), null);
  assert.equal(templateSyncBatchCompletion([ready], { results: [...result.results, { id: 3, success: true, outcome: "complete" }] }), null);
});

test("matching-only updates are hidden and do not count as content edits or prevent saving", () => {
  const preview = {
    changes: [
      { kind: "stage", action: "skip", name: "已完成节点", fields: [] },
      { kind: "stage", action: "update", name: "节点", fields: ["stage_key"] },
      { kind: "task", action: "update", name: "任务", fields: ["template_key"] },
      { kind: "output", action: "update", name: "成果", fields: ["output_key"] },
    ],
    counts: { skip: 1, update: 3 }, noChanges: false, canSync: true, conflicts: [],
    previewToken: "server-preview-token", templateVersion: "version-1",
  };
  const before = structuredClone(preview);
  const display = templateSyncPreviewForDisplay(preview);
  assert.deepEqual(display.changes, [preview.changes[0]]);
  assert.deepEqual(display.counts, { skip: 1, completedSkip: 1, conflictSkip: 0 });
  assert.equal(display.contentUnchanged, true);
  assert.equal(display.noChanges, false);
  assert.equal(display.previewToken, preview.previewToken);
  assert.equal(display.templateVersion, preview.templateVersion);
  assert.equal(templateSyncReady({ preview: display }), true);
  assert.deepEqual(preview, before);
  assert.equal(templateSyncReady({ preview: templateSyncPreviewForDisplay({ ...preview, canSync: false, conflicts: ["存在冲突"] }) }), false);
  assert.equal(templateSyncReady({ preview: templateSyncPreviewForDisplay({ ...preview, noChanges: true }) }), false);
});

test("mixed previews retain real field changes and structural changes with accurate counts", () => {
  const changes = [
    { kind: "stage", action: "update", fields: ["stage_key", "name", "sequence_no"] },
    { kind: "task", action: "update", fields: ["template_key", "is_fixed"] },
    { kind: "output", action: "update", fields: ["output_key"] },
    { kind: "output", action: "add", fields: ["output_key"] },
    { kind: "task", action: "remove", fields: [] },
    { kind: "stage", action: "skip", fields: [] },
  ];
  const display = templateSyncPreviewForDisplay({ changes, counts: { update: 3 } });
  assert.deepEqual(display.changes, [
    { ...changes[0], fields: ["name", "sequence_no"] },
    { ...changes[1], fields: ["is_fixed"] },
    { ...changes[3], fields: [] }, changes[4], changes[5],
  ]);
  assert.deepEqual(display.counts, { update: 2, add: 1, remove: 1, skip: 1, completedSkip: 1, conflictSkip: 0 });
  assert.equal(display.contentUnchanged, false);
});

test("projects submit sequentially, preserve successes, and continue after a project conflict", async () => {
  const order = [], updates = [], saved = [];
  let active = 0;
  const result = await syncTemplateProjects([{ id: 1 }, { id: 2 }, { id: 3 }], {
    async submit(entry) {
      assert.equal(active++, 0);
      order.push(entry.id);
      await Promise.resolve();
      active--;
      if (entry.id === 2) throw Object.assign(new Error("项目已变化"), { code: "TEMPLATE_SYNC_STALE", status: 409 });
      return { project: { id: entry.id } };
    },
    onUpdate: (id, values) => updates.push([id, values.status]),
    onSaved: (project) => saved.push(project.id),
  });
  assert.deepEqual(order, [1, 2, 3]);
  assert.deepEqual(saved, [1, 3]);
  assert.deepEqual(updates, [[1, "saving"], [1, "success"], [2, "saving"], [2, "failed"], [3, "saving"], [3, "success"]]);
  assert.deepEqual(result.results.map((r) => r.success), [true, false, true]);
  assert.equal(result.sourceChanged, false);
});

test("a changed template stops later requests without undoing prior success", async () => {
  const called = [], updates = [], saved = [];
  const result = await syncTemplateProjects([{ id: 1 }, { id: 2 }, { id: 3 }], {
    async submit(entry) {
      called.push(entry.id);
      if (entry.id === 2) throw Object.assign(new Error("模板变化"), { code: "TEMPLATE_SYNC_SOURCE_CHANGED" });
      return { project: { id: entry.id } };
    },
    onUpdate: (id, values) => updates.push([id, values]),
    onSaved: (project) => saved.push(project.id),
  });
  assert.deepEqual(called, [1, 2]);
  assert.deepEqual(saved, [1]);
  assert.equal(result.sourceChanged, true);
  assert.deepEqual(updates.at(-1), [3, { status: "pending", stale: true, error: "来源模板已变化，请刷新全部预览后重试。" }]);
});

test("network failure is not automatically retried", async () => {
  let called = 0;
  const result = await syncTemplateProjects([{ id: 1 }], {
    async submit() { called++; throw new TypeError("Failed to fetch"); }, onUpdate() {}, onSaved() { assert.fail(); },
  });
  assert.equal(called, 1);
  assert.equal(result.results[0].success, false);
});

test("partial results keep conflict details and require a fresh preview; later projects still save", async () => {
  const skippedChanges = [{ kind: "task", path: "当前节点 / 已执行任务", action: "remove", reason: "包含执行数据" }];
  const updates = [], saved = [];
  const result = await syncTemplateProjects([{ id: 1 }, { id: 2 }, { id: 3 }], {
    async submit(entry) {
      return { project: { id: entry.id }, outcome: entry.id === 1 ? "partial" : entry.id === 3 ? "no_changes" : "complete",
        conflicts: entry.id === 1 ? ["包含执行数据"] : [], skippedChanges: entry.id === 1 ? skippedChanges : [] };
    },
    onUpdate: (id, values) => { if (values.result) updates.push([id, values]); },
    onSaved: (project) => saved.push(project.id),
  });
  assert.deepEqual(result.results.map((item) => item.outcome), ["partial", "complete", "no_changes"]);
  assert.deepEqual(saved, [1, 2]);
  assert.equal(updates[0][1].status, "partial");
  assert.equal(updates[0][1].stale, true);
  assert.deepEqual(updates[0][1].result.skippedChanges, skippedChanges);
  assert.equal(templateSyncReady({ preview: { canSync: true, noChanges: false }, ...updates[0][1] }), false);
  const display = templateSyncPreviewForDisplay({ changes: [], skippedChanges, conflicts: ["包含执行数据"], canSync: false, noChanges: false });
  assert.equal(display.contentUnchanged, false);
  assert.equal(display.counts.conflictSkip, 1);
});
