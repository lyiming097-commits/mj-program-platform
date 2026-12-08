import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import {
  plainTextToRichHtml,
  sanitizeTaskDetailHtml,
  sanitizeTaskProgressHtml,
  taskDetailPreview,
  taskProgressPreview,
  taskProgressSanitizerConfig,
} from "./task-detail-preview.js";
import { taskRiskHighlightedSurface, taskRiskToneClass } from "./task-risk-tone.js";
import { taskStatusHighlightedSurface } from "./task-status-tone.js";

const projects = readFileSync(new URL("./ProjectsBoard.vue", import.meta.url), "utf8");
const tasks = readFileSync(new URL("./TasksBoard.vue", import.meta.url), "utf8");
const taskTable = readFileSync(new URL("./TaskManagementTable.vue", import.meta.url), "utf8");
const filterSelect = readFileSync(new URL("./ProductFilterSelect.vue", import.meta.url), "utf8");
const selection = readFileSync(new URL("./rich-text-editor-selection.js", import.meta.url), "utf8");

test("task progress normalizes plain text and keeps safe text formatting", () => {
  assert.equal(plainTextToRichHtml("  第一行\n第二行  "), "第一行<br>第二行");
  assert.equal(
    sanitizeTaskProgressHtml("<p><strong>完成联调</strong></p><ul><li>等待验收</li></ul>", { documentRef: null }),
    "<p><strong>完成联调</strong></p><ul><li>等待验收</li></ul>",
  );
  assert.deepEqual(taskProgressPreview("<p>第一段</p><p>第二段</p>"), {
    text: "第一段 第二段",
    fullText: "第一段 第二段",
    hasContent: true,
  });
  const longText = "完整进展".repeat(200);
  assert.equal(taskProgressPreview(longText).fullText, longText);
});

test("tagless HTML entities stay stable through repeated cleaning, editing and summaries", () => {
  for (const sanitize of [sanitizeTaskProgressHtml, sanitizeTaskDetailHtml]) {
    for (const input of [
      "test&nbsp;ji", "test&nbsp; &nbsp;ji", "A &amp; B", "&lt;b&gt;文字&lt;/b&gt;",
      "<p>test&nbsp;ji &amp; 文字</p>", "历史&amp;amp;nbsp;原文",
    ]) {
      let value = input;
      for (let pass = 0; pass < 6; pass += 1) {
        value = sanitize(value, { documentRef: null });
        assert.equal(value, input);
      }
      assert.equal(sanitize(input, { inputFormat: "html", documentRef: null }), input);
    }
    assert.equal(sanitize("A & B\n第二行", { documentRef: null }), "A &amp; B<br>第二行");
  }
  assert.equal(taskProgressPreview("test&nbsp;ji &amp; 文字").fullText, "test ji & 文字");
  assert.equal(taskDetailPreview("test&nbsp;ji &amp; 文字").fullText, "test ji & 文字");
  assert.equal(taskProgressPreview("&amp;nbsp;").fullText, "&nbsp;");
});

test("plain-text clipboard content is escaped once without interpreting literal tags or entities", () => {
  for (const sanitize of [sanitizeTaskProgressHtml, sanitizeTaskDetailHtml]) {
    const encoded = sanitize('<b>文字</b> &nbsp; &amp;\n第二行', { inputFormat: "text", documentRef: null });
    assert.equal(encoded, "&lt;b&gt;文字&lt;/b&gt; &amp;nbsp; &amp;amp;<br>第二行");
    assert.equal(sanitize(encoded, { inputFormat: "html", documentRef: null }), encoded);
    assert.equal(sanitize(encoded, { documentRef: null }), encoded);
    assert.equal(sanitize("&lt;script&gt;alert(1)&lt;/script&gt;", { inputFormat: "html", documentRef: null }), "&lt;script&gt;alert(1)&lt;/script&gt;");
  }
});

test("task progress uses the browser DOMPurify sanitize method", () => {
  let factoryCalled = false;
  let sanitizeCall = null;
  const browserPurifier = () => {
    factoryCalled = true;
    return () => "wrong result";
  };
  browserPurifier.sanitize = (source, config) => {
    sanitizeCall = { source, config };
    return "<p>已保存进展</p>";
  };

  assert.equal(
    sanitizeTaskProgressHtml("待净化进展", { documentRef: null, sanitizer: browserPurifier }),
    "<p>已保存进展</p>",
  );
  assert.equal(factoryCalled, false);
  assert.equal(sanitizeCall.source, "待净化进展");
  assert.ok(sanitizeCall.config.ALLOWED_TAGS.includes("p"));
  assert.equal(
    sanitizeTaskProgressHtml("纯函数净化器", {
      documentRef: null,
      sanitizer: (source) => `<p>${source}</p>`,
    }),
    "<p>纯函数净化器</p>",
  );
});

test("task progress removes active content, dangerous attributes and every media node", () => {
  const source = [
    '<p onclick="steal()">安全文字<a href="javascript:steal()">链接</a></p>',
    "<script>steal()</script><style>body{display:none}</style>",
    '<img src="x"><video><source src="x"></video><audio src="x"></audio>',
    "<picture><img src=\"x\"></picture><svg><text>媒体文字</text></svg>",
    "<canvas>媒体回退</canvas><figure><figcaption>图片说明</figcaption></figure>",
    "<iframe>嵌入内容</iframe><object>对象内容</object><embed src=\"x\">",
  ].join("");
  const sanitized = sanitizeTaskProgressHtml(source, { documentRef: null });

  assert.equal(sanitized, "<p>安全文字<a>链接</a></p>");
  assert.doesNotMatch(sanitized, /script|style|onclick|javascript:|img|video|audio|svg|canvas|figure|iframe|object|embed/iu);
  assert.equal(sanitizeTaskProgressHtml('<figure><img src="x"></figure>', { documentRef: null }), "");
  assert.equal(taskProgressPreview("<p><br></p>").hasContent, false);

  const config = taskProgressSanitizerConfig();
  assert.ok(config.ALLOWED_TAGS.includes("strong"));
  assert.ok(config.ALLOWED_TAGS.includes("ul"));
  for (const tag of ["img", "video", "audio", "iframe", "object", "embed", "svg", "canvas", "figure"]) {
    assert.ok(config.FORBID_TAGS.includes(tag), `${tag} must be forbidden`);
  }
});

test("project task progress uses an accessible summary trigger and a progress-only dialog mode", () => {
  const table = projects.match(/<table class="pd-task-table">[\s\S]*?<\/table>/)?.[0] || "";
  const dialog = projects.match(/<section class="pd-modal pd-task-modal"[\s\S]*?<\/section>/)?.[0] || "";
  const save = projects.match(/async function saveTask\(\) \{[\s\S]*?\n}\n/)?.[0] || "";

  assert.match(table, /class="pd-task-detail-trigger pd-task-progress-trigger"/);
  assert.match(table, /aria-haspopup="dialog" aria-keyshortcuts="Enter Space"/);
  assert.match(table, /@pointerdown="rememberTaskProgressPointer"/);
  assert.match(table, /@click="openTaskProgressFromClick\(task, \$event\)"/);
  assert.match(table, /@dblclick\.prevent="openTaskProgressFromDoubleClick\(task, \$event\)"/);
  assert.match(dialog, /taskModalMode === 'progress'/);
  assert.match(dialog, /class="pd-rich-editor pd-rich-editor--text-only"/);
  assert.doesNotMatch(dialog, /v-html="taskProgressHtml/);
  assert.match(projects, /function syncTaskEditorContent\(\{ preserveSelection = false \} = \{\}\)[\s\S]*syncRichTextEditorHtml\(editor, html, \{ preserveSelection \}\)/);
  assert.match(dialog, /v-if="taskModalMode === 'detail'" class="pd-task-attachments"/);
  assert.match(save, /updateTaskExecution\(task\.id, \{ progress: nextProgress \}/);
  assert.doesNotMatch(save.match(/if \(taskModalMode\.value === "progress"\)[\s\S]*?return;/)?.[0] || "", /updateTask\(|updateTaskDetail\(/);
});

test("standalone task lists share progress triggers and isolate progress saves", () => {
  assert.equal((tasks.match(/<TaskProjectGroups/g) || []).length, 2);
  assert.equal((taskTable.match(/class="pd-task-detail-trigger pd-task-progress-trigger"/g) || []).length, 1);
  assert.match(taskTable, /@dblclick\.prevent="openProgressFromDoubleClick\(task, \$event\)"/);
  assert.doesNotMatch(taskTable, /class="pd-task-progress-input"/);
  assert.match(tasks, /const taskModalMode = ref\("detail"\)/);
  assert.doesNotMatch(tasks, /taskDraft\.(assigneeUserId|owner|due|status|risk)/);
  assert.match(tasks, /ref="taskEditorRef" class="pd-rich-editor pd-rich-editor--text-only"/);
  assert.doesNotMatch(tasks, /v-html="taskProgressHtml/);
  assert.match(tasks, /function syncTaskEditor\(\{ preserveSelection = false \} = \{\}\)[\s\S]*syncRichTextEditorHtml\(editor, html, \{ preserveSelection \}\)/);
  assert.match(tasks, /<template v-if="taskModalMode === 'detail'">[\s\S]*class="pd-task-attachments"/);
  assert.match(tasks, /updateTaskExecution\(selectedTask\.value\.id, \{ progress: nextProgress \}/);
  assert.match(tasks, /updateTaskDetail\([\s\S]*selectedTask\.value\.id,[\s\S]*nextDetail/);
  assert.match(tasks, /taskModalError\.value = toErrorMessage\(error, "任务进展保存失败"\)/);
  assert.match(tasks, /requestId !== taskOpenRequestId[\s\S]*!taskModalOpen\.value/);
  assert.match(tasks, /trigger\?\.isConnected[\s\S]*trigger\.focus/);
});

test("editable task dialogs keep their backdrops inert while read-only dialogs may close", () => {
  assert.match(projects, /function handleTaskBackdropClick\(\) \{\s*if \(taskModalEditable\.value\) return;\s*requestCloseTask\(\);\s*}/);
  assert.match(tasks, /function handleTaskBackdropClick\(\) \{\s*if \(taskModalEditable\.value\) return;\s*requestCloseTask\(\);\s*}/);
});

test("task management title, detail and progress dialogs share the project dialog layout", () => {
  const dialog = tasks.match(/<DevManagementLayerTransition kind="dialog">\s*<div v-if="taskModalOpen"[\s\S]*?<\/DevManagementLayerTransition>/)?.[0] || "";
  const projectDialog = projects.match(/<DevManagementLayerTransition kind="dialog">\s*<div v-if="taskModalOpen"[\s\S]*?<\/DevManagementLayerTransition>/)?.[0] || "";
  assert.ok(projectDialog);
  assert.match(dialog, /<section class="pd-modal pd-task-modal" role="dialog" aria-modal="true"/);
  assert.match(dialog, /<h2>\{\{ taskModalText\.title }}<\/h2><p>\{\{ selectedProject\?\.name }} · \{\{ selectedTask\?\.name }}<\/p>/);
  assert.match(dialog, /taskModalMode === 'title'[\s\S]*taskModalMode === 'progress'[\s\S]*taskModalMode === 'detail'/);
  for (const source of [dialog, projectDialog]) {
    assert.match(source, /<footer class="pd-modal-foot">[\s\S]*v-if="!taskModalEditable" class="pd-modal-foot-hint"[\s\S]*<div class="pd-task-detail-actions">[\s\S]*关闭[\s\S]*v-if="taskModalEditable"[\s\S]*@click="saveTask"/);
  }
  assert.match(tasks, /\.pd-modal-layer \{[^}]*z-index: 1100;/);
  assert.match(tasks, /\.pd-task-modal \{ width: min\(760px, calc\(var\(--platform-layout-width, 100vw\) - 32px\)\); \}/);
  assert.match(tasks, /\.pd-modal-body \{[^}]*flex-direction: column; gap: 17px; overflow-y: auto;/);
  assert.match(tasks, /\.pd-modal-foot \{[^}]*justify-content: flex-end;/);
  assert.match(tasks, /\.pd-modal-foot-hint \{ margin-right: auto;/);
  assert.match(tasks, /\.pd-task-detail-actions \{[^}]*gap: 8px;/);

  assert.match(tasks, /confirmTitle: "保存任务修改？"/);
});

test("task management detail attachments match the project dialog's multi-file behavior", () => {
  const dialog = tasks.match(/<DevManagementLayerTransition kind="dialog">\s*<div v-if="taskModalOpen"[\s\S]*?<\/DevManagementLayerTransition>/)?.[0] || "";
  const upload = tasks.match(/function uploadTaskAttachment\(event\) \{[\s\S]*?\n}/)?.[0] || "";
  assert.match(dialog, /taskModalMode === 'detail'[\s\S]*ProductAttachmentPicker v-if="canManageTask\(selectedTask\)"[^>]*multiple/);
  assert.match(dialog, /:disabled="selectedTaskAttachmentBusy"/);
  assert.match(dialog, /v-if="canManageTask\(selectedTask\)" type="button" class="pd-icon-button pd-icon-button--danger"/);
  assert.match(upload, /Array\.from\(event\.target\.files \|\| \[\]\)/);
  assert.match(upload, /acceptedAttachmentFiles\(files, notify\)/);
  assert.match(upload, /if \(!validFiles\.length\) return;/);
  assert.match(upload, /attachmentUploadQueue\.enqueueMany\(validFiles/);
  assert.match(upload, /validFiles\.length > 1 \? `[\s\S]*个任务附件已加入上传队列` : "任务附件已加入上传队列"/);
});

test("task status filter options use semantic hover and keyboard highlight surfaces", () => {
  for (const [status, surface] of Object.entries({
    未开始: "#eef2f6",
    进行中: "#e9f0ff",
    完成: "#e3f7ef",
    待评审: "#fff3d8",
    阻塞: "#fff0ef",
  })) {
    assert.equal(taskStatusHighlightedSurface(status), surface);
  }
  assert.equal(taskStatusHighlightedSurface("全部状态"), "");
  assert.equal(taskStatusHighlightedSurface("历史状态"), "");
  assert.match(
    tasks,
    /const taskStatusFilterOptions = computed\([\s\S]*highlightedSurface: taskStatusHighlightedSurface\(status\)/,
  );
  assert.match(tasks, /:options="taskStatusFilterOptions"[\s\S]*aria-label="任务状态筛选"/);

  assert.match(filterSelect, /highlightedSurface: String\(option\.highlightedSurface \?\? ""\)\.trim\(\)/);
  assert.match(filterSelect, /'--pd-filter-option-highlighted-surface': option\.highlightedSurface/);
  assert.match(
    filterSelect,
    /\.pd-searchable-filter-option\.is-highlighted,[\s\S]*\.pd-searchable-filter-option:hover \{ background: var\(--pd-filter-option-highlighted-surface, var\(--pd-filter-highlighted-surface, #f3f6fa\)\); \}/,
  );
  assert.match(
    filterSelect,
    /\.pd-searchable-filter-option\.is-selected\.is-highlighted,[\s\S]*var\(--pd-filter-option-highlighted-surface, var\(--pd-filter-selected-surface, #eef4ff\)\)/,
  );
  assert.match(filterSelect, /\.pd-searchable-filter-option\.is-disabled:hover \{ background: transparent; \}/);
});

test("project node task status choices reuse semantic option surfaces", () => {
  assert.match(
    projects,
    /const taskStatusSelectOptions = computed\([\s\S]*highlightedSurface: taskStatusHighlightedSurface\(status\)/,
  );
  assert.match(
    projects,
    /class="pd-table-select-control pd-task-status-select pd-task-tone-control"[\s\S]*:options="taskStatusSelectOptions"[\s\S]*aria-label="选择任务状态"/,
  );
});

test("project node task risk choices use semantic control, hover and selected surfaces", () => {
  for (const [risk, expected] of Object.entries({
    正常: { className: "pd-task-risk-tone--normal", surface: "#e3f7ef" },
    关注: { className: "pd-task-risk-tone--attention", surface: "#fff3d8" },
    风险: { className: "pd-task-risk-tone--danger", surface: "#fff0ef" },
    历史风险: { className: "pd-task-risk-tone--neutral", surface: "#eef2f6" },
  })) {
    assert.equal(taskRiskToneClass(risk), expected.className);
    assert.equal(taskRiskHighlightedSurface(risk), expected.surface);
  }
  assert.equal(taskRiskToneClass(""), "pd-task-risk-tone--neutral");
  assert.equal(taskRiskHighlightedSurface(""), "#eef2f6");
  assert.match(
    projects,
    /const taskRiskSelectOptions = computed\([\s\S]*highlightedSurface: taskRiskHighlightedSurface\(risk\)/,
  );
  assert.match(
    projects,
    /class="pd-table-select-control pd-task-tone-control" :class="taskRiskToneClass\(task\.risk \|\| defaults\.task\.risk\)" :options="taskRiskSelectOptions"[\s\S]*aria-label="选择任务风险"/,
  );
  assert.match(projects, /--pd-filter-selected-surface: var\(--pd-task-tone-surface\)/);
  assert.match(projects, /--pd-filter-selected-text: var\(--pd-task-tone-text\)/);
  assert.match(projects, /\.pd-task-status-tone--done,[\s\S]*\.pd-task-risk-tone--normal/);
  assert.match(projects, /\.pd-task-status-tone--review,[\s\S]*\.pd-task-risk-tone--attention/);
  assert.match(projects, /\.pd-task-status-tone--blocked,[\s\S]*\.pd-task-risk-tone--danger/);
});

test("rich text editors preserve the caret across focus, sanitization and async hydration", () => {
  assert.match(selection, /export function captureRichTextSelection/);
  assert.match(selection, /atEnd: range\.collapsed && end >= total/);
  assert.match(selection, /export function placeRichTextCaretAtEnd/);
  assert.match(selection, /export function restoreRichTextSelection/);
  assert.match(selection, /export function syncRichTextEditorHtml[\s\S]*captureRichTextSelection[\s\S]*restoreRichTextSelection/);
  assert.match(selection, /export function insertRichTextHtmlAtSelection/);

  for (const source of [projects, tasks]) {
    assert.match(source, /placeRichTextCaretAtEnd\(initialFocus\)/);
    assert.match(source, /syncRichTextEditorHtml\(editor, sanitized, \{ preserveSelection: true \}\)/);
    assert.match(source, /syncTask(?:EditorContent|Editor)\(\{ preserveSelection: true \}\)/);
    assert.match(source, /@compositionstart=/);
    assert.match(source, /@compositionend=/);
    assert.match(source, /@paste="pasteTaskProgress"/);
    assert.match(source, /@drop\.prevent/);
    assert.doesNotMatch(source, /editor\.innerHTML = sanitized/);
  }
});
