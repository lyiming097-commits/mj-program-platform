import assert from "node:assert/strict";
import test from "node:test";
import { normalizeTaskLabels, draftTaskLabels } from "./taskLabels.js";
import { taskMatchesMindMapSearch } from "./taskMindMapSearch.js";

test("free text labels preserve punctuation, spaces, unicode and order, without duplicates", () => {
  assert.deepEqual(normalizeTaskLabels([" 客户 A/B ", "客户 A/B", "研发,验收", "🚀", "", "  "]),
    ["客户 A/B", "研发,验收", "🚀"]);
  assert.deepEqual(draftTaskLabels({ taskLabels: ["已添加"], taskLabelText: " 尚未回车 " }), ["已添加", "尚未回车"]);
  assert.deepEqual(draftTaskLabels({ taskLabels: [], taskLabelText: "" }), []);
  assert.deepEqual(draftTaskLabels({ taskLabels: [], taskLabelText: " 长期 " }), ["长期"]);
  assert.deepEqual(draftTaskLabels({ taskLabels: ["长期", "短期", "长期"] }), ["长期", "短期"]);
});
test("task labels participate in existing search but never leak through redacted context", () => {
  const task = { content: "任务 A", taskLabels: ["等待客户 确认", "重要"] };
  assert.equal(taskMatchesMindMapSearch(task, "客户 重要"), true);
  assert.equal(taskMatchesMindMapSearch({ ...task, detailsRedacted: true }, "重要"), false);
});
