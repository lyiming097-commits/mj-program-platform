import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import { compileScript, parse } from "@vue/compiler-sfc";
import * as Vue from "vue";
import * as formatters from "../../utils/formatters.js";
import * as pagination from "../../composables/useExpensePagination.js";
import * as attribution from "../../utils/expenseAttribution.js";
import * as tableWidth from "../../composables/useExpenseTableWidth.js";
const subjectCatalog = JSON.parse(await readFile(new URL("../../data/expenseAccountingSubjects.json", import.meta.url), "utf8"));
import * as itemTable from "../../utils/expenseItemTable.js";
import * as matterGroups from "../../utils/expenseMatterGroups.js";
import * as informationCatalogs from "../../utils/informationCatalogs.js";
import * as expenseCategories from "../../utils/expenseCategories.js";
import * as approvalEditAccess from "../../utils/approvalEditAccess.js";
import * as expenseCommentGroups from "../../utils/expenseCommentGroups.js";

// Execute the actual script setup with Vue's renderer; no browser or extra DOM dependency is required.
async function mountReview() {
  const source = await readFile(new URL("ExpenseDetailDrawer.vue", import.meta.url), "utf8");
  const { descriptor } = parse(source);
  const compiled = compileScript(descriptor, { id: "expense-return-test" });
  const imports = Object.entries(compiled.imports);
  const dependencies = imports.map(([, entry]) => entry.source === "vue" ? Vue[entry.imported]
    : entry.source === "@/utils/formatters" ? formatters[entry.imported]
      : entry.source === "@/composables/useExpensePagination" ? pagination[entry.imported]
        : entry.source === "@/utils/expenseAttribution" ? attribution[entry.imported]
          : entry.source === "@/composables/useExpenseTableWidth" ? tableWidth[entry.imported]
          : entry.source === "@/utils/expenseItemTable" ? itemTable[entry.imported]
          : entry.source === "@/utils/expenseMatterGroups" ? matterGroups[entry.imported]
          : entry.source === "@/utils/informationCatalogs" ? informationCatalogs[entry.imported]
          : entry.source === "@/utils/expenseCategories" ? expenseCategories[entry.imported]
          : entry.source === "@/utils/approvalEditAccess" ? approvalEditAccess[entry.imported]
          : entry.source === "@/utils/expenseCommentGroups" ? expenseCommentGroups[entry.imported]
          : entry.source === "@/data/expenseAccountingSubjects.json" ? subjectCatalog
          : entry.source === "@/composables/useInvoiceOcr" ? () => ({})
          : entry.source === "@/composables/useApprovalBulkDeletion" ? () => ({
            open: Vue.ref(false), busy: Vue.ref(false), error: Vue.ref(""), message: Vue.ref(""),
            total: Vue.ref(0), done: Vue.ref(0), start() {}, cancel() {}, confirm() {},
          })
          : entry.source === "@/composables/useExpenseBulkSelection" ? () => ({
            active: Vue.ref(false), selected: Vue.ref([]), hiddenCount: Vue.ref(0),
            allPageSelected: Vue.ref(false), somePageSelected: Vue.ref(false),
            isSelected: () => false, toggle() {}, togglePage() {}, clear() {}, finish() {},
          })
          : entry.source === "@/composables/useApprovalItemDrafts" ? (claim) => ({
            items: Vue.computed(() => claim.value?.items || []), groups: Vue.computed(() => claim.value?.matterGroups || []), groupSaveBlocked: Vue.ref(false), financeSaveBlocked: Vue.ref(false),
            dirty: Vue.ref(false), saving: Vue.ref(false), categories: Vue.ref([]),
          }) : {});
  const component = new Function(...imports.map(([name]) => name), "window", "document",
    compiled.content.replace(/^import[\s\S]*?from\s+["'][^"']+["'];?\s*$/gm, "").replace("export default", "return"))(
    ...dependencies, { innerWidth: 1440, cancelAnimationFrame() {}, addEventListener() {}, removeEventListener() {},
      matchMedia: () => ({ matches: true, addEventListener() {}, removeEventListener() {} }),
    }, { body: { style: {} } },
  );
  let instance;
  const renderer = Vue.createRenderer({
    createComment: () => ({}), insert() {}, remove() {}, parentNode: () => null, nextSibling: () => null,
  });
  component.render = function () { instance = Vue.getCurrentInstance(); return null; };
  const events = [];
  const claim = Vue.reactive({
    id: "review-claim", recordId: 1, status: "approving", currentNode: "部门审核", canApprove: true,
    items: [{ id: "101", category: "交通费", date: "2026-10-08", amount: 100 },
      { id: "102", category: "住宿费", date: "2026-10-08", amount: 200 }],
  });
  const app = renderer.createApp(component, { claim, approvalMode: true,
    onReturn: (...args) => events.push(["return", ...args]),
    onApprove: (...args) => events.push(["approve", ...args]),
  });
  app.mount({});
  await Vue.nextTick();
  return { state: instance.setupState, events, claim, unmount: () => app.unmount() };
}

test("marking several expenses only submits when the outer return action is clicked", async (t) => {
  const { state, events, unmount } = await mountReview();
  t.after(unmount);
  state.openReturnModal(null, 0);
  state.opinion = "请核对报销说明";
  state.returnReason = "请补充交通费用票据";
  state.saveReturnIssue();
  assert.equal(events.length, 0, "saving a problem must not emit an approval decision");
  state.openReturnModal(null, 1);
  state.opinion = "请核对报销说明";
  state.returnReason = "住宿金额与发票不符";
  state.saveReturnIssue();
  assert.equal(events.length, 0);
  state.returnClaim();
  assert.equal(events.length, 1);
  assert.equal(events[0][0], "return");
  assert.deepEqual(events[0][1].returnItems.map(({ id, note }) => ({ id, note })), [
    { id: "item:1", note: "请补充交通费用票据" }, { id: "item:2", note: "住宿金额与发票不符" },
  ]);
});

test("editing and cancelling a problem preserves its saved reason and allows removing a mark", async (t) => {
  const { state, events, unmount } = await mountReview();
  t.after(unmount);
  state.openReturnModal(null, 0);
  state.opinion = "请核对报销说明";
  state.returnReason = "原问题";
  state.saveReturnIssue();
  state.openReturnModal(null, 0);
  assert.equal(state.returnReason, "原问题");
  state.opinion = "请核对报销说明";
  state.returnReason = "未保存的新问题";
  state.closeReturnModal();
  state.openReturnModal(null, 0);
  assert.equal(state.returnReason, "原问题");
  state.opinion = "请核对报销说明";
  state.returnReason = "修改后的问题";
  state.saveReturnIssue();
  assert.equal(state.markedReturnItems.length, 1);
  assert.equal(state.markedReturnItems[0].note, "修改后的问题");
  state.openReturnModal(null, 0);
  state.removeReturnIssue();
  assert.equal(state.markedReturnItems.length, 0);
  state.opinion = "";
  state.returnClaim();
  assert.equal(events.length, 0);
});

test("blank reasons are rejected and failed submission retains all marked problems", async (t) => {
  const { state, events, unmount } = await mountReview();
  t.after(unmount);
  state.openReturnModal(null, 0);
  state.opinion = "请核对报销说明";
  state.returnReason = "   ";
  state.saveReturnIssue();
  assert.equal(state.markedReturnItems.length, 0);
  assert.ok(state.actionError);
  state.opinion = "请核对报销说明";
  state.returnReason = "请重新上传发票";
  state.saveReturnIssue();
  state.toggleAll();
  state.approve();
  assert.equal(events.length, 0, "marked issues must be resolved or returned before approval");
  state.returnClaim();
  state.returnClaim();
  assert.equal(events.length, 1, "submission should be protected from double clicks");
  events[0][2]({ ok: false, error: "提交失败，请重试" });
  assert.equal(state.markedReturnItems.length, 1);
  assert.equal(state.deciding, false);
  assert.equal(state.actionError, "提交失败，请重试");
});

test("changing a claim clears draft marks and approval retains its own opinion", async (t) => {
  const { state, events, claim, unmount } = await mountReview();
  t.after(unmount);
  state.openReturnModal(null, 0);
  state.opinion = "请核对报销说明";
  state.returnReason = "旧报销单的问题";
  state.saveReturnIssue();
  claim.id = "different-claim";
  await Vue.nextTick();
  assert.equal(state.markedReturnItems.length, 0);
  assert.equal(state.returnModalOpen, false);
  state.opinion = "业务属实，同意报销";
  state.toggleAll();
  state.approve();
  assert.equal(events[0][0], "approve");
  assert.equal(events[0][1].note, "业务属实，同意报销");
  assert.equal(events[0][1].returnItems, undefined);
});

test("problems marked on different expense pages retain their original line numbers", async (t) => {
  const { state, events, claim, unmount } = await mountReview();
  t.after(unmount);
  claim.items = Array.from({ length: 42 }, (_, index) => ({ id: String(index + 1), category: "交通费", date: "2026-10-08", amount: 100 }));
  await Vue.nextTick();
  state.openReturnModal(null, 0);
  state.opinion = "请核对报销说明";
  state.returnReason = "第1条需要补充发票";
  state.saveReturnIssue();
  state.setDetailPage(2);
  const entry = state.pagedExpenseItems[0];
  assert.equal(entry.index, 20);
  state.openReturnModal(null, entry.index);
  state.opinion = "请核对报销说明";
  state.returnReason = "第21条金额需要核对";
  state.saveReturnIssue();
  state.setDetailPage(1);
  state.returnClaim();
  assert.deepEqual(events[0][1].returnItems.map(({ id, note }) => ({ id, note })), [
    { id: "item:1", note: "第1条需要补充发票" }, { id: "item:21", note: "第21条金额需要核对" },
  ]);
});

test("return requires a separate trimmed opinion and accepts no marked expenses on both devices", async (t) => {
  for (const desktop of [true, false]) {
    const { state, events, unmount } = await mountReview();
    t.after(unmount);
    state.detailDesktop = desktop;
    for (const opinion of ["", "   "]) {
      state.opinion = opinion;
      state.returnClaim();
      assert.equal(state.returnOpinionMissing, true);
      assert.equal(state.returnModalOpen, false);
      assert.equal(events.length, 0);
    }
    state.opinion = "  请核对费用所属部门  ";
    state.returnClaim();
    assert.equal(state.returnOpinionMissing, false);
    assert.equal(events.length, 1);
    assert.equal(events[0][1].note, "请核对费用所属部门");
    assert.deepEqual(events[0][1].returnItems, []);
    events[0][2]({ ok: false, error: "提交失败" });
    assert.equal(state.opinion.trim(), "请核对费用所属部门");
    const key = events[0][1].operationKey;
    state.returnClaim();
    assert.equal(events[1][1].operationKey, key);
  }
});

test("an expense problem cannot substitute for the required approval opinion", async (t) => {
  const { state, events, unmount } = await mountReview();
  t.after(unmount);
  state.openReturnModal(null, 0);
  state.returnReason = "票据需要核对";
  state.saveReturnIssue();
  state.returnClaim();
  assert.equal(events.length, 0);
  assert.equal(state.returnOpinionMissing, true);
  state.opinion = "请补齐整体报销说明";
  state.returnClaim();
  assert.equal(events[0][1].note, "请补齐整体报销说明");
  assert.equal(events[0][1].returnItems[0].note, "票据需要核对");
});

test("marked return retains saved issues and its operation key after failure", async (t) => {
  const { state, events, unmount } = await mountReview();
  t.after(unmount);
  state.openReturnModal(null, 0);
  state.opinion = "请核对报销说明";
  state.returnReason = "请补充票据";
  state.saveReturnIssue();
  state.returnClaim();
  state.returnClaim();
  assert.equal(events.length, 1);
  const key = events[0][1].operationKey;
  events[0][2]({ ok: false, error: "退回失败，请重试" });
  assert.equal(state.markedReturnItems[0].note, "请补充票据");
  assert.equal(state.actionError, "退回失败，请重试");
  state.returnClaim();
  assert.equal(events[1][1].operationKey, key);
});

test("return cannot submit when approval permission is absent", async (t) => {
  const { state, events, claim, unmount } = await mountReview();
  t.after(unmount);
  claim.canApprove = false;
  state.returnClaim();
  assert.equal(state.returnModalOpen, false);
  assert.equal(events.length, 0);
});

test("legacy returned claims show the applicant as the receiving step without changing history or permissions", async (t) => {
  const { state, claim, unmount } = await mountReview();
  t.after(unmount);
  Object.assign(claim, {
    status: "returned", currentNode: "申请人补充材料", currentNodeId: "finance", canApprove: false,
    timeline: [
      { id: "apply", type: "start", label: "报销申请", owner: "申请人", state: "done" },
      { id: "department", label: "部门审核", owner: "主管", state: "done" },
      { id: "finance", label: "财务初审", owner: "财务", state: "returned" },
    ],
    comments: [{ role: "财务初审", author: "财务", time: "2026-11-17T01:00:00Z", type: "退回", text: "补充票据" }],
  });
  await Vue.nextTick();
  assert.deepEqual(state.workflowTimeline.map(node => node.state), ["returned", "waiting", "waiting"]);
  assert.equal(state.timelineNodeStatus(state.workflowTimeline[0]), "待修改");
  assert.equal(state.timelineNodeMeta(state.workflowTimeline[0]), "申请人 · 待修改");
  assert.equal(state.commentsForNode("财务初审")[0].text, "补充票据");
  assert.equal(state.isPendingApproval, false);
  assert.equal(claim.currentNodeId, "finance");
  assert.equal(claim.timeline[2].state, "returned", "the display must not rewrite the API response");
  state.detailDesktop = false;
  assert.deepEqual(state.workflowTimeline.map(node => node.state), ["done", "done", "returned"], "mobile presentation is preserved");
});

test("return to a prior approver highlights its new work instead of the old approval time", async (t) => {
  const { state, claim, unmount } = await mountReview();
  t.after(unmount);
  Object.assign(claim, {
    returnFromNode: "财务初审", submissionRound: 2,
    timeline: [
      { id: "apply", type: "start", label: "报销申请", owner: "申请人", state: "done" },
      { id: "department", label: "部门审核", owner: "主管", state: "current", processedAt: "", actor: "" },
      { id: "finance", label: "财务初审", owner: "财务", state: "waiting" },
    ],
    comments: [{ role: "部门审核", author: "主管", time: "2026-11-16T01:00:00Z", submissionRound: 2, type: "通过", text: "上次通过" }],
  });
  await Vue.nextTick();
  assert.equal(state.timelineNodeStatus(state.workflowTimeline[1]), "待重新审批");
  assert.equal(state.timelineNodeMeta(state.workflowTimeline[1]), "主管 · 待重新审批");
  assert.equal(state.timelineNodeStatus(state.workflowTimeline[2]), "待流转");
  assert.equal(state.commentsForNode("部门审核")[0].text, "上次通过");
  claim.returnFromNode = "";
  assert.equal(state.timelineNodeStatus(state.workflowTimeline[1]), "处理中");
});

test("desktop groups current and prior-round edits by person and updates the same record after another save", async (t) => {
  const { state, claim, unmount } = await mountReview();
  t.after(unmount);
  const edit = (time, round = 2) => ({ role: "部门审核", nodeId: "department", author: "审核人", action: "edit_item", type: "修改费用",
    text: "修改第 1 条费用", submissionRound: round, time, changes: { actorId: "reviewer", itemId: "101", fields: [{ field: "amount", before: 10, after: 20 }] } });
  claim.submissionRound = 2;
  claim.comments = [edit("2026-11-22T01:00:00Z", 1), edit("2026-11-22T02:00:00Z", 1), edit("2026-11-23T01:00:00Z"), edit("2026-11-23T02:00:00Z")];
  assert.equal(state.commentsForNode("部门审核").length, 1);
  assert.equal(state.previousComments.length, 1);
  assert.equal(state.displayedComments.length, 2);
  const key = state.commentsForNode("部门审核")[0].displayKey;
  claim.comments.push(edit("2026-11-23T03:00:00Z"));
  assert.equal(state.commentsForNode("部门审核")[0].displayKey, key);
  assert.equal(state.commentsForNode("部门审核")[0].changeEntries.length, 3);
  assert.equal(state.commentsForNode("部门审核")[0].time, "2026-11-23T03:00:00Z");
  state.detailDesktop = false;
  assert.equal(state.commentsForNode("部门审核").length, 3);
  assert.equal(state.previousComments.length, 2);
  assert.equal(state.displayedComments.length, 5);
  assert.equal(claim.comments.length, 5);
});
