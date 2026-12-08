import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import vm from "node:vm";
import { isMapContextError } from "./taskMapDocument.js";

// Exercise the component's asynchronous guards in addition to the real UI
// flows in task-document-delete-recovery.browser.test.mjs.
const component = readFileSync(new URL("./components/TaskWorkspace.vue", import.meta.url), "utf8");
const functions = ["deletionContext", "deletionContextIsCurrent", "deletionRefreshHasDraft",
  "refreshTaskSurfaces", "reportDeletionError", "reportConversionError"].map(name => {
  const source = component.match(new RegExp(`(?:async )?function ${name}\\([^]*?\\n\\}`))?.[0];
  assert.ok(source, `${name} exists in the workspace`);
  return source;
}).join("\n");

function fixture() {
  const calls = [], notices = [], errors = [];
  const state = { disposed: false, props: { sessionReady: true, session: { key: "first" } },
    projection: "company", departmentViewId: { value: "" }, nodeMoveContextVersion: 1,
    contentTab: { value: "mindmap" },
    sessionContextKey: session => session.key, activeProjectionKey: () => state.projection,
    nodeDetailEditDirty: { value: false }, nodeRename: { value: { mode: "" } },
    selectionActionDirty: { value: false }, taskSavesPending: { value: false },
    editorOpen: { value: false }, categoryEditorOpen: { value: false },
    selectedTreeNodeIds: { value: ["a"] }, treeRoot: { value: {} }, findTreeBranch: () => ({}),
    isMapContextError, cancelDelete: () => {}, closeNodeContextMenu: () => {},
    showNotice: message => notices.push(message), reportError: reason => errors.push(reason),
  };
  const refresh = async options => { calls.push(options); return options.beforeApply(); };
  state.loadWorkspace = refresh; state.loadTaskCollection = refresh;
  vm.createContext(state); vm.runInContext(functions, state);
  return { state, calls, notices, errors };
}

for (const handler of ["reportDeletionError", "reportConversionError"]) {
  test(`${handler}: collection reconciliation guards both independently arriving snapshots`, async () => {
    const f = fixture(); f.state.contentTab.value = "collection";
    const pending = [];
    f.state.loadWorkspace = options => new Promise(resolve => pending.push({ surface: "map", options, resolve }));
    f.state.loadTaskCollection = options => new Promise(resolve => pending.push({ surface: "collection", options, resolve }));
    const result = f.state[handler]({ code: "MAP_REVISION_CONFLICT" }, "失败", f.state.deletionContext());
    assert.deepEqual(pending.map(item => item.surface), ["map", "collection"]);
    assert.equal(pending[0].options.beforeApply(), true);
    pending[0].resolve(true);
    f.state.nodeDetailEditDirty.value = true;
    assert.equal(pending[1].options.beforeApply(), false, "a late collection response must preserve a new draft");
    pending[1].resolve(false); await result;
    assert.ok(f.notices.every(message => !message.includes("数据已更新") && !message.includes("页面已更新")));
  });

  test(`${handler}: document conflicts preserve drafts and reject stale identities`, async () => {
    for (const draft of ["nodeDetailEditDirty", "selectionActionDirty", "taskSavesPending", "editorOpen", "categoryEditorOpen", "nodeRename"]) {
      const f = fixture(), context = f.state.deletionContext();
      f.state[draft].value = draft === "nodeRename" ? { mode: "rename" } : true;
      await f.state[handler]({ code: "MAP_REVISION_CONFLICT" }, "失败", context);
      assert.equal(f.calls.length, 0, `${draft} prevents automatic snapshot replacement`);
      assert.equal(f.notices.length, 1); assert.match(f.notices[0], /先保存或取消当前编辑/);
      assert.equal(f.errors.length, 0);
    }
    for (const invalidate of [state => { state.props.session.key = "second"; },
      state => { state.props.sessionReady = false; }, state => { state.projection = "personal"; },
      state => { state.departmentViewId.value = "another"; }, state => { state.nodeMoveContextVersion++; },
      state => { state.disposed = true; }]) {
      const f = fixture(), context = f.state.deletionContext();
      invalidate(f.state);
      await f.state[handler]({ code: "MAP_NODE_VERSION_CONFLICT" }, "失败", context);
      assert.equal(f.calls.length, 0); assert.equal(f.notices.length, 0); assert.equal(f.errors.length, 0);
    }
  });

  test(`${handler}: drafts or navigation arriving during refresh cannot apply the response`, async () => {
    for (const invalidate of [state => { state.nodeRename.value.mode = "rename"; },
      state => { state.props.session.key = "second"; }, state => { state.projection = "personal"; }]) {
      const f = fixture(); let finish, pendingOptions;
      const pending = options => { pendingOptions = options; return new Promise(resolve => { finish = resolve; }); };
      f.state.loadWorkspace = pending; f.state.refreshTaskSurfaces = pending;
      const result = f.state[handler]({ code: "MAP_REVISION_CONFLICT" }, "失败", f.state.deletionContext());
      assert.ok(pendingOptions, "a current conflict begins one refresh");
      invalidate(f.state);
      assert.equal(pendingOptions.beforeApply(), false, "the response must recheck draft and identity at commit time");
      finish(false); await result;
      assert.ok(f.notices.every(message => !message.includes("页面已更新") && !message.includes("数据已更新")));
    }
  });

  test(`${handler}: validation and operation-reuse failures retain their original messages`, async () => {
    for (const code of ["MAP_OPERATION_REUSED", "DOCUMENT_TOO_LARGE", "CATEGORY_CONFLICT"]) {
      const f = fixture(), reason = { code, message: "需要处理的业务问题" };
      await f.state[handler](reason, "失败", f.state.deletionContext());
      assert.equal(f.calls.length, 0); assert.deepEqual(f.errors, [reason]); assert.equal(f.notices.length, 0);
    }
  });
}
