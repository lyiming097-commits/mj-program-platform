import assert from "node:assert/strict";
import { after, before, test } from "node:test";
import { fileURLToPath } from "node:url";
import vue from "@vitejs/plugin-vue";
import { createServer } from "vite";
import { createSSRApp } from "vue";
import { renderToString } from "vue/server-renderer";

let server;
let component;
const company = "杭州迈杰教育科技有限公司";

before(async () => {
  server = await createServer({
    configFile: false,
    root: fileURLToPath(new URL("../../../", import.meta.url)),
    plugins: [vue()],
    resolve: {
      alias: {
        "@": fileURLToPath(new URL("../../", import.meta.url)),
        "@platform-ui": fileURLToPath(new URL("../../../../../../packages/platform-ui/src", import.meta.url)),
        "@lucide/vue": fileURLToPath(new URL("../../../node_modules/@lucide/vue/dist/esm/lucide-vue.mjs", import.meta.url)),
        "lucide-vue-next": fileURLToPath(new URL("../../../node_modules/lucide-vue-next/dist/esm/lucide-vue-next.js", import.meta.url)),
      },
      dedupe: ["vue", "lucide-vue-next"],
    },
    define: { "import.meta.env.VITE_API_BASE_URL": '"http://localhost:8080"' },
    optimizeDeps: { noDiscovery: true, include: [] },
    server: { middlewareMode: true, hmr: false },
    appType: "custom",
    logLevel: "error",
  });
  component = (await server.ssrLoadModule("/src/components/expense/ExpenseApplicationPage.vue")).default;
});

after(async () => server?.close());

async function bearerForm(desktop = true) {
  let state;
  await renderToString(createSSRApp({
    ...component,
    setup(props, context) { state = component.setup(props, context); return state; },
  }, { session: { userId: "applicant", name: "申报人" } }));
  state.tableDesktop.value = desktop;
  state.employees.value = [
    { id: "applicant", name: "申报人", department: "本组", departmentId: "own" },
    { id: "manager", name: "部门主管", department: "兼任组", departmentId: "other" },
    { id: "alternate", name: "第二主管", department: "其他组", departmentId: "another" },
  ];
  state.departments.value = state.flattenDepartments([
    { deptId: "own", name: "本组", managerUserIds: ["manager", "alternate"] },
    { deptId: "other", name: "兼任组", managerUserId: "manager", children: [
      { deptId: "inherited", name: "未配主管组", managerUserIds: [], children: [
        { deptId: "leaf", name: "下属小组", managerUserIds: [] },
      ] },
      { deptId: "stale", name: "主管已停用组", managerUserIds: ["unavailable"] },
    ] },
    { deptId: "self", name: "本人主管组", managerUserIds: ["applicant"] },
    { deptId: "missing", name: "未设置主管部门", managerUserIds: [] },
  ]);
  state.referencesReady.value = true;
  return state;
}

test("desktop defaults follow the applicant department and its manager without changing recipient", async () => {
  const state = await bearerForm();
  await state.resetForm();
  assert.equal(state.form.bearerId, "manager");
  assert.equal(state.form.bearerDepartmentId, "own", "a manager's other department cannot replace the expense department");
  assert.equal(state.form.recipientId, "applicant");
  state.changeExpenseDate("expenseStartDate", "2026-11-16");
  state.changeExpenseDate("expenseEndDate", "2026-11-16");
  state.form.reason = "差旅报销";
  state.form.company = company;
  assert.match(state.validateBaseInfo(), /请选择现金科目/);
  for (const value of ["cash", "mj-cmb"]) {
    state.form.cashSubject = value;
    assert.equal(state.validateBaseInfo(), "");
  }
  assert.equal(state.payload().bearerId, "manager");
  assert.equal(state.payload().bearerDepartmentId, "own");
});

test("desktop department changes resolve the supervisor and save both identities without changing the applicant", async () => {
  const state = await bearerForm();
  await state.resetForm();
  state.departmentSelection.value = "self";
  assert.equal(state.form.bearerId, "applicant");
  state.departmentSelection.value = "leaf";
  assert.equal(state.form.bearerId, "manager");
  state.bearerEmployeeId.value = "manager";
  assert.equal(state.form.bearerDepartmentId, "leaf", "reselecting an inherited manager preserves the chosen child department");
  assert.equal(state.payload().bearerDepartment, "下属小组");
  assert.equal(state.payload().bearerId, "manager");
  assert.equal(state.form.department, "本组");
  assert.equal(state.form.recipientId, "applicant");
  state.bearerEmployeeId.value = "applicant";
  assert.equal(state.form.bearerDepartmentId, "own", "choosing a different employee follows their department");
  state.bearerEmployeeId.value = "alternate";
  assert.equal(state.form.bearerDepartmentId, "own", "a second manager must not move expenses to their other department");
});

test("selecting a department without an available supervisor clears the previous bearer", async () => {
  const state = await bearerForm();
  await state.resetForm();
  state.form.reason = "跨部门报销";
  state.form.company = company;
  for (const id of ["missing", "stale"]) {
    state.departmentSelection.value = "own";
    assert.equal(state.form.bearerId, "manager");
    state.departmentSelection.value = id;
    assert.equal(state.payload().bearerId, "");
    assert.equal(state.payload().bearer, "");
    assert.equal(state.form.bearerDepartmentId, id);
  }
});

test("date range calculates inclusive days and blocks reversed dates and unsupported saves", async () => {
  const state = await bearerForm();
  state.changeExpenseDate('expenseStartDate', '2028-02-28');
  assert.equal(state.rangeDays.value, null);
  state.changeExpenseDate('expenseEndDate', '2028-03-01');
  assert.equal(state.rangeDays.value, 3);
  assert.equal(state.payload().travelDays, 3);
  assert.match(state.dateRangeCompatibilityError(), /配套后端发布后可保存/);
  state.changeExpenseDate('expenseEndDate', '2028-02-27');
  assert.match(state.rangeError.value, /不能早于/);
  assert.equal(state.form.travelDays, '');
  await state.resetForm();
  assert.equal(state.form.expenseStartDate, '');
  assert.equal(state.form.expenseEndDate, '');
});

test("opening a saved range preserves dates and legacy claims do not invent dates", async () => {
  const state = await bearerForm();
  await state.loadClaim({ id: 'range', travelDays: 3, expenseStartDate: '2026-12-31', expenseEndDate: '2027-01-02', items: [] });
  assert.equal(state.rangeDays.value, 3);
  assert.equal(state.payload().expenseEndDate, '2027-01-02');
  await state.loadClaim({ id: 'legacy', travelDays: 5, items: [] });
  assert.equal(state.form.travelDays, 5);
  assert.equal(state.form.expenseStartDate, '');
  assert.equal(state.rangeDays.value, null);
});

test("unconfigured departments inherit the nearest configured manager and retain their own department", async () => {
  const state = await bearerForm();
  state.departments.value.find((item) => item.id === "other").parentId = "self";
  for (const id of ["inherited", "leaf"]) {
    state.applyApplicantExpenseDefaults({ department: "下属小组", departmentId: id });
    assert.equal(state.form.bearerId, "manager", "nearest configured manager takes precedence over higher ancestors");
    assert.equal(state.form.bearerDepartmentId, id);
  }
  state.applyApplicantExpenseDefaults({ department: "本人主管组", departmentId: "self" });
  assert.equal(state.form.bearerId, "applicant");
});

test("desktop falls back to the applicant in departments without an available manager", async () => {
  const state = await bearerForm();
  const applicant = state.employees.value[0];
  for (const id of ["missing", "stale"]) {
    const department = state.departments.value.find((item) => item.id === id);
    state.applyApplicantExpenseDefaults({ ...applicant, department: department.name, departmentId: id });
    assert.equal(state.payload().bearerId, applicant.id);
    assert.equal(state.payload().bearerDepartmentId, id);
    assert.equal(state.payload().recipientId, applicant.id);
  }
});

test("broken parent chains terminate and use the applicant as desktop bearer", async () => {
  const state = await bearerForm();
  state.departments.value = state.flattenDepartments([
    { deptId: "a", name: "甲", parentDeptId: "b" },
    { deptId: "b", name: "乙", parentDeptId: "a" },
    { deptId: "orphan", name: "缺失上级", parentDeptId: "removed" },
  ]);
  for (const id of ["a", "orphan"]) {
    const applicant = { ...state.employees.value[0], departmentId: id };
    state.applyApplicantExpenseDefaults(applicant);
    assert.equal(state.payload().bearerId, applicant.id);
    assert.equal(state.payload().bearerDepartmentId, id);
  }
});

test("desktop fills an unset saved department while retaining historical bearer identity", async () => {
  const state = await bearerForm();
  await state.loadClaim({
    id: "draft-incomplete",
    company,
    bearer: "第二主管",
    bearerId: "alternate",
    items: [],
  });
  assert.equal(state.payload().bearerId, "alternate");
  assert.equal(state.payload().bearerDepartmentId, "own");
});

test("mobile retains its applicant default and person-to-department selection", async () => {
  const state = await bearerForm(false);
  await state.resetForm();
  assert.equal(state.form.bearerId, "applicant");
  state.departmentSelection.value = "other";
  assert.equal(state.form.bearerId, "applicant");
  state.bearerEmployeeId.value = "alternate";
  assert.equal(state.form.bearerDepartmentId, "another");
});

test("selecting a recipient replaces the previous one and preserves the expense bearer", async () => {
  const state = await bearerForm();
  await state.resetForm();
  assert.equal(state.recipientSelection.value, 'applicant');
  state.recipientSelection.value = 'alternate';
  assert.deepEqual(state.payload().recipients, [{ id: 'alternate', name: '第二主管' }]);
  assert.equal(state.payload().recipientId, 'alternate');
  assert.equal(state.form.bearerId, 'manager');
  assert.equal(state.form.bearerDepartmentId, 'own');
  await state.resetForm();
  assert.equal(state.recipientSelection.value, 'applicant');
});

test("a legacy draft requires a single selection before resubmission", async () => {
  const state = await bearerForm();
  const recipients = [{ id: 'applicant', name: '申报人' }, { id: 'alternate', name: '第二主管' }];
  await state.loadClaim({ id: 'legacy-recipients', company, reason: '历史草稿', recipients, items: [] });
  assert.deepEqual(state.payload().recipients, recipients);
  assert.equal(state.recipientSelection.value, '');
  assert.match(state.validateBaseInfo(), /请选择一位收款人/);
  state.recipientSelection.value = 'applicant';
  assert.deepEqual(state.payload().recipients, [recipients[0]]);
});

test("legacy identity resolution waits for authoritative configuration and retains historical labels", async () => {
  let bindings;
  const wrapped = { ...component, setup(props, context) { bindings = component.setup(props, context); return bindings; } };
  const html = await renderToString(createSSRApp(wrapped, { claim: {
    id: "history", updatedAt: "2026-10-10", company, bearer: "历史成员", bearerId: "departed-id",
    bearerDepartment: "历史部门", bearerDepartmentId: "removed-dept-id", items: [],
  } }));
  assert.equal(bindings.form.companyId, "", "local fallback titles cannot supply an authoritative ID");
  assert.match(html, /历史部门（请重新选择）/);
  assert.doesNotMatch(html, />removed-dept-id</);
  bindings.invoiceTitles.value = [{ id: "real-title-id", name: company }];
  bindings.referencesReady.value = true;
  bindings.resolveLegacyIdentities();
  assert.equal(bindings.form.companyId, "real-title-id");
  assert.equal(bindings.form.bearerId, "departed-id");
  assert.equal(bindings.form.bearer, "历史成员");
});

test("failed configuration saves retain drafts and revisions and block overlapping writes", async () => {
  const { useExpenseConfiguration } = await server.ssrLoadModule("/src/composables/useExpenseConfiguration.js");
  let state, finish, reject, calls = 0;
  await renderToString(createSSRApp({ setup() {
    state = useExpenseConfiguration("workflow", [], {
      get: async () => ({ data: [{ id: "original" }], revision: 4 }),
      put: () => { calls++; return new Promise((resolve, fail) => { finish = resolve; reject = fail; }); },
    });
    return () => "";
  } }));
  await state.load();
  state.data.value.push({ id: "new" });
  assert.equal(state.dirty.value, true);
  const failed = state.save();
  assert.equal(state.saving.value, true);
  await assert.rejects(state.save(), /尚未就绪/);
  assert.equal(await state.load(), false);
  assert.equal(calls, 1);
  reject(new Error("配置版本冲突"));
  await assert.rejects(failed, /版本冲突/);
  assert.equal(state.revision.value, 4);
  assert.equal(state.dirty.value, true);
  assert.deepEqual(state.data.value.map((row) => row.id), ["original", "new"]);
  assert.equal(state.saving.value, false);
  const saved = state.save();
  finish({ data: [{ id: "original" }, { id: "new" }], revision: 5 });
  await saved;
  assert.equal(state.dirty.value, false);
  assert.equal(state.revision.value, 5);
});

test("failed configuration loads cannot save fallback data over the real settings", async () => {
  const { useExpenseConfiguration } = await server.ssrLoadModule("/src/composables/useExpenseConfiguration.js");
  let state, writes = 0;
  await renderToString(createSSRApp({ setup() {
    state = useExpenseConfiguration("workflow", [{ id: "fallback" }], {
      get: async () => { throw new Error("目录不可用"); }, put: async () => { writes++; },
    });
    return () => "";
  } }));
  await state.load();
  await assert.rejects(state.save(), /尚未就绪/);
  assert.equal(state.loaded.value, false);
  assert.equal(writes, 0);
});

test("parent blocks navigation during writes and ignores responses from a replaced editor", async () => {
  const previousWindow = globalThis.window;
  const location = { pathname: "/maijie-expense/", search: "?preview=1", origin: "http://localhost:8080" };
  globalThis.window = { location, history: { pushState: (_state, _title, path) => { location.pathname = path; } },
    scrollTo() {}, addEventListener() {}, removeEventListener() {}, setTimeout() {}, clearTimeout() {} };
  try {
    const appComponent = (await server.ssrLoadModule("/src/App.vue")).default;
    let bindings;
    await renderToString(createSSRApp({ ...appComponent,
      setup(props, context) { bindings = appComponent.setup(props, context); return bindings; },
      ssrRender(_context, push) { push("<div></div>"); },
    }));
    for (const submit of [false, true]) {
      bindings.performInternalNavigation("application");
      bindings.editingClaim.value = null;
      bindings.pageDirty.value = true;
      let finish;
      bindings.workspace.saveClaim = () => new Promise((resolve) => { finish = resolve; });
      let completed = false;
      const pending = (submit ? bindings.handleSubmit : bindings.handleSave)({ id: "old-draft" }, () => { completed = true; });
      assert.equal(bindings.pageBusy.value, true);
      const resetKey = bindings.applicationResetKey.value;
      bindings.startNewClaim();
      bindings.navigate({ path: "/maijie-expense/documents/" });
      assert.equal(bindings.currentPage.value, "application");
      assert.equal(bindings.applicationResetKey.value, resetKey);
      assert.equal(bindings.discardConfirmOpen.value, false);
      const unload = { prevented: false, preventDefault() { this.prevented = true; } };
      bindings.handleBeforeUnload(unload);
      assert.equal(unload.prevented, true);
      // A lifecycle replacement (e.g. changed session) can still occur outside
      // ordinary navigation. Its late response must not overwrite the next editor.
      bindings.performInternalNavigation("documents");
      bindings.performInternalNavigation("application");
      bindings.pageDirty.value = true;
      finish({ id: "old-draft", reason: "旧内容" });
      await pending;
      assert.equal(bindings.currentPage.value, "application");
      assert.equal(bindings.editingClaim.value, null);
      assert.equal(bindings.pageDirty.value, true);
      assert.equal(completed, false);
      assert.equal(bindings.pageBusy.value, false);
    }
    bindings.workspace.saveClaim = async () => { throw new Error("保存失败"); };
    let result;
    await bindings.handleSave({ id: "current-draft" }, (value) => { result = value; });
    assert.equal(result.ok, false);
    assert.equal(bindings.pageDirty.value, true);
    assert.equal(bindings.pageBusy.value, false);
  } finally { if (previousWindow === undefined) delete globalThis.window; else globalThis.window = previousWindow; }
});

test("application table distinguishes OCR success, normal non-deduction, and incorrect invoice titles", async () => {
  const base = { category: "办公费", date: "2026-10-09", invoiceDate: "2026-10-08", invoiceNo: "12345678", invoiceType: "增值税专用发票", amount: 106, invoiceAmount: 106, amountWithoutTax: 100, taxAmount: 6, buyerName: company, recognitionStatus: "recognized" };
  const html = await renderToString(createSSRApp(component, {
    session: { userId: "test", name: "测试成员" },
    claim: {
      id: "test-claim", updatedAt: "2026-10-09T12:00:00Z", company,
      items: [
        { ...base, id: "deductible" },
        { ...base, id: "normal-non-deductible", category: "餐费" },
        { ...base, id: "wrong-buyer", buyerName: "其他公司" },
        { ...base, id: "manually-completed", recognitionStatus: "manual" },
        { ...base, id: "manually-incomplete", recognitionStatus: "manual", invoiceNo: "" },
      ],
    },
  }));
  assert.ok(/<th\b[^>]*>识别状态<\/th><th\b[^>]*>抵扣状态<\/th>/.test(html), "recognition and deduction should have separate columns");
  assert.match(html, /aria-label="筛选抵扣状态"/);
  const heading = html.match(/<tr\b[^>]*class="expense-table-heading-row"[^>]*>([\s\S]*?)<\/tr>/)[1];
  assert.deepEqual([...heading.matchAll(/<th\b[^>]*>([\s\S]*?)<\/th>/g)].map((match) => match[1].replace(/<[^>]*>/g, "").trim()), ["费用类型", "报销金额", "票据信息", "识别状态", "抵扣状态", "费用发生日期", "附件"]);
  const body = html.match(/<tbody\b[^>]*>([\s\S]*?)<\/tbody>/)[1];
  const cells = [...body.matchAll(/<tr\b[^>]*>([\s\S]*?)<\/tr>/g)].map((row) => [...row[1].matchAll(/<td\b[^>]*>([\s\S]*?)<\/td>/g)].map((cell) => cell[1]));
  assert.equal(cells.length, 5);
  assert.ok(cells.every((row) => row.length === 7));
  assert.match(cells[0][3], /识别完成/);
  assert.match(cells[0][4], /可抵扣/);
  assert.match(cells[1][4], /不可抵扣/);
  assert.match(cells[1][4], /bg-slate-50/);
  assert.doesNotMatch(cells[1][4], /text-amber/);
  assert.match(cells[2][3], /识别完成/);
  assert.match(cells[2][4], /不可抵扣/);
  assert.match(cells[2][4], /text-amber-700/);
  assert.match(cells[2][4], /购买方名称与报销公司抬头不一致/);
  assert.match(cells[3][3], /票据信息已填写/);
  assert.match(cells[4][3], /待补充/);
  assert.match(cells[4][4], /请填写发票号码/);
  assert.match(cells[0][5], /2026-10-09/);
  assert.match(cells[0][6], /0 个/);
  const summary = html.match(/<section\b[^>]*aria-label="票据信息汇总"[^>]*>([\s\S]*?)<\/section>/)?.[1];
  assert.ok(summary, "invoice summary should explicitly label each count");
  assert.ok(/已齐全[\s\S]*?<strong\b[^>]*>4<\/strong>/.test(summary), "manual completion should count as complete too");
  assert.ok(/待补录[\s\S]*?<strong\b[^>]*>1<\/strong>/.test(summary));
  assert.doesNotMatch(summary, /自动识别|识别中/);
});

test("invoice summary includes all pages and separates ongoing recognition from missing information", async () => {
  const completed = { category: "办公费", date: "2026-10-09", invoiceDate: "2026-10-08", invoiceType: "增值税电子普通发票", invoiceNo: "12345678", amount: 100, invoiceAmount: 100, recognitionStatus: "manual" };
  const html = await renderToString(createSSRApp(component, {
    claim: {
      id: "summary-test", updatedAt: "2026-10-09T12:00:00Z", company,
      items: [
        ...Array.from({ length: 20 }, (_, index) => ({ id: `partial-${index}`, recognitionStatus: "partial" })),
        { ...completed, id: "manual" },
        { ...completed, id: "ocr", recognitionStatus: "recognized" },
        { id: "in-progress", recognitionStatus: "recognizing" },
        ...Array.from({ length: 99 }, (_, index) => ({ id: `queued-${index}`, recognitionStatus: "queued" })),
        { id: "failed", recognitionStatus: "failed" },
        { id: "invoice-free", requiresInvoice: false },
      ],
    },
  }));
  const summary = html.match(/<section\b[^>]*aria-label="票据信息汇总"[^>]*>([\s\S]*?)<\/section>/)?.[1];
  assert.ok(summary);
  assert.ok(/已齐全[\s\S]*?<strong\b[^>]*>2<\/strong>/.test(summary));
  assert.ok(/待补录[\s\S]*?<strong\b[^>]*>21<\/strong>/.test(summary), "queued, in-progress and invoice-free rows should not count as incomplete");
  assert.ok(/识别中[\s\S]*?<strong\b[^>]*>1<\/strong>/.test(summary));
});

test("every application exposes an exit button in the footer", async () => {
  for (const status of ["draft", "returned"]) {
    const claim = { id: `editing-${status}`, status, updatedAt: "2026-10-09T12:00:00Z", reason: "原报销事由", company, items: [] };
    const snapshot = JSON.stringify(claim);
    const html = await renderToString(createSSRApp(component, { claim }));
    const footer = html.match(/<footer\b[^>]*class="expense-panel\b[^>]*>([\s\S]*?)<\/footer>/)[1];
    assert.match(footer, /退出编辑/);
    assert.doesNotMatch(footer, /退出编辑，新建报销/);
    assert.match(footer, /保存草稿/);
    assert.match(footer, /提交审批/);
    assert.equal(JSON.stringify(claim), snapshot, "opening an old claim must not modify the saved object");
  }
  const fresh = await renderToString(createSSRApp(component));
  assert.match(fresh, /退出编辑/);
});

test("the new-application exit is disabled while receipt recognition is running", async () => {
  const html = await renderToString(createSSRApp(component, {
    claim: { id: "editing-busy", updatedAt: "2026-10-09T12:00:00Z", company, items: [{ recognitionStatus: "recognizing" }] },
  }));
  const exit = [...html.matchAll(/<button\b([^>]*)>([\s\S]*?)<\/button>/g)].find((match) => match[2].includes("退出编辑"));
  assert.ok(exit);
  assert.match(exit[1], /disabled/);
});

test("starting another application clears old fields, receipt rows, and the old draft identifier", async () => {
  let bindings;
  const wrapped = {
    ...component,
    setup(props, context) {
      bindings = component.setup(props, context);
      return bindings;
    },
  };
  const claim = {
    id: "old-claim", updatedAt: "2026-10-09T12:00:00Z", status: "returned", reason: "原单据事由", company,
    note: "旧备注", travelDays: 3,
    items: [{ id: "old-line", amount: 50, category: "办公费", receiptFiles: [{ id: 7, name: "old.pdf" }] }],
  };
  await renderToString(createSSRApp(wrapped, { claim, session: { userId: "current", name: "当前申请人" } }));
  assert.equal(bindings.currentDraftId.value, "old-claim");
  assert.equal(bindings.form.items.length, 1);
  bindings.expenseDetailIndex.value = 0;
  bindings.expenseCategoryFilter.value = "办公费";
  await bindings.resetForm();
  assert.equal(bindings.form.items.length, 0);
  assert.equal(bindings.form.reason, "");
  assert.equal(bindings.form.note, "");
  assert.equal(bindings.form.travelDays, "");
  assert.equal(bindings.form.applicant, "当前申请人");
  assert.equal(bindings.confirmed.value, false);
  assert.notEqual(bindings.currentDraftId.value, claim.id);
  assert.match(bindings.currentDraftId.value, /^draft-/);
  assert.equal(bindings.expenseDetailIndex.value, -1);
  assert.equal(bindings.expenseCategoryFilter.value, "all");
  assert.equal(claim.items.length, 1, "the saved claim is retained");
  assert.equal(claim.reason, "原单据事由");
});

test("exit-editing flow preserves changes on cancel and starts fresh only after confirmation", async () => {
  const previousWindow = globalThis.window;
  const location = { pathname: "/maijie-expense/documents/", search: "?preview=1", origin: "http://localhost:8080" };
  globalThis.window = {
    location,
    history: { pushState: (_state, _title, path) => { location.pathname = path; } },
    scrollTo() {}, addEventListener() {}, removeEventListener() {},
  };
  try {
    const appComponent = (await server.ssrLoadModule("/src/App.vue")).default;
    let bindings;
    await renderToString(createSSRApp({
      ...appComponent,
      setup(props, context) {
        bindings = appComponent.setup(props, context);
        return bindings;
      },
      ssrRender(_context, push) { push("<div></div>"); },
    }));
    for (const status of ["draft", "returned"]) {
      const claim = { id: `old-${status}`, status, reason: "已保存的报销", items: [{ amount: 50 }] };
      const snapshot = JSON.stringify(claim);
      bindings.editClaim(claim);
      bindings.pageDirty.value = true;
      const oldResetKey = bindings.applicationResetKey.value;
      bindings.startNewClaim();
      assert.equal(bindings.discardConfirmOpen.value, true);
      assert.equal(bindings.editingClaim.value, claim);
      assert.equal(bindings.applicationResetKey.value, oldResetKey);
      bindings.continueEditing();
      assert.equal(bindings.discardConfirmOpen.value, false);
      assert.equal(bindings.pageDirty.value, true);
      assert.equal(bindings.editingClaim.value, claim);
      bindings.startNewClaim();
      bindings.discardAndContinue();
      assert.equal(bindings.editingClaim.value, null);
      assert.equal(bindings.pageDirty.value, false);
      assert.equal(bindings.applicationResetKey.value, oldResetKey + 1);
      assert.equal(JSON.stringify(claim), snapshot);

      bindings.editClaim(claim);
      bindings.startNewClaim();
      assert.equal(bindings.discardConfirmOpen.value, false, "unchanged claims do not need a discard prompt");
      assert.equal(bindings.editingClaim.value, null);
      assert.equal(bindings.applicationResetKey.value, oldResetKey + 2);
      assert.equal(bindings.currentPage.value, "application");
    }
    const freshResetKey = bindings.applicationResetKey.value;
    bindings.pageDirty.value = true;
    bindings.startNewClaim();
    assert.equal(bindings.discardConfirmOpen.value, true, "new unsaved applications also need confirmation");
    assert.equal(bindings.editingClaim.value, null);
    assert.equal(bindings.applicationResetKey.value, freshResetKey);
    bindings.continueEditing();
    assert.equal(bindings.pageDirty.value, true);
    assert.equal(bindings.applicationResetKey.value, freshResetKey);
    bindings.startNewClaim();
    bindings.discardAndContinue();
    assert.equal(bindings.discardConfirmOpen.value, false);
    assert.equal(bindings.pageDirty.value, false);
    assert.equal(bindings.applicationResetKey.value, freshResetKey + 1);
    assert.equal(bindings.currentPage.value, "application");
  } finally {
    if (previousWindow === undefined) delete globalThis.window;
    else globalThis.window = previousWindow;
  }
});

test("creating matters groups all unassigned expenses and switches only future additions", async () => {
  const state = await bearerForm();
  state.confirmed.value = true;
  for (let index = 0; index < 24; index++) state.addLine({ description: `已有费用 ${index}` });
  state.setExpensePage(2);
  state.openMatterDialog();
  state.confirmMatterGroup('第一次出差');
  const first = state.currentMatterGroup.value.id;
  assert.ok(state.form.items.every(item => item.matterGroupId === first));
  assert.equal(state.addLine().matterGroupId, first);
  state.openMatterDialog();
  state.confirmMatterGroup('第二次出差');
  const second = state.currentMatterGroup.value.id;
  assert.notEqual(first, second);
  assert.ok(state.form.items.every(item => item.matterGroupId === first), 'previously grouped expenses keep their group');
  assert.equal(state.addLine({ description: '导入的费用' }).matterGroupId, second);
  state.addMileageLine();
  assert.equal(state.form.items.at(-1).matterGroupId, second);
  assert.equal(state.payload().matterGroups.length, 2);
});

test("loaded groups preserve existing assignments and use the latest group until a new draft", async () => {
  const state = await bearerForm();
  await state.loadClaim({ id: 'matter-reopen', company, matterGroups: [{ id: 'first', name: '第一组' }, { id: 'latest', name: '第二组' }],
    items: [{ id: 'a', matterGroupId: 'first' }, { id: 'b', matterGroupId: '' }] });
  assert.equal(state.form.items[1].matterGroupId, '', 'loading cannot silently reassign historical expenses');
  assert.equal(state.addLine().matterGroupId, 'latest');
  await state.resetForm();
  state.confirmed.value = true;
  assert.equal(state.addLine().matterGroupId, '');
});

test("matter creation respects busy state, duplicate names, the limit and mobile defaults", async () => {
  const state = await bearerForm();
  state.confirmed.value = true;
  state.saving.value = true;
  state.openMatterDialog();
  assert.equal(state.matterDialog.value, null);
  state.saving.value = false;
  state.importBusy.value = true;
  state.openMatterDialog();
  assert.equal(state.matterDialog.value, null);
  state.importBusy.value = false;
  state.openMatterDialog();
  state.confirmMatterGroup('第一次出差');
  state.openMatterDialog();
  state.confirmMatterGroup('第一次出差');
  assert.equal(state.form.matterGroups.length, 1);
  state.matterDialog.value = null;
  state.form.matterGroups = Array.from({ length: 50 }, (_, i) => ({ id: `group-${i}`, name: `事项${i}` }));
  state.openMatterDialog();
  assert.equal(state.matterDialog.value, null);
  state.tableDesktop.value = false;
  assert.equal(state.addLine().matterGroupId, '', 'mobile retains its existing default');
  assert.equal(state.form.matterGroups.length, 50, 'mobile preserves saved metadata');
});

test("new expenses use the latest created matter after saving and reopening", async () => {
  const state = await bearerForm();
  const claim = { id: 'latest-default', matterGroups: [{ id: 'first', name: '第一组' }, { id: 'second', name: '第二组' }], items: [{ id: 'original', matterGroupId: 'first' }] };
  await state.loadClaim(claim);
  assert.equal(state.addLine().matterGroupId, 'second');
  await state.loadClaim({ ...claim, items: state.payload().items });
  assert.equal(state.addLine().matterGroupId, 'second');
  assert.equal(state.form.items[0].matterGroupId, 'first');
  state.openMatterDialog(); state.confirmMatterGroup('第三组');
  assert.equal(state.addLine().matterGroupId, state.form.matterGroups[2].id);
  await state.resetForm();
  assert.equal(state.currentMatterGroup.value, undefined);
});

test("grouped display preserves attachments and original input order", async () => {
  const state = await bearerForm();
  await state.loadClaim({ id: 'grouped-order', matterGroups: [{ id: 'a' }, { id: 'b' }], items: [
    { id: 'one', matterGroupId: 'a', receiptFiles: [{ id: 81, name: '原件.pdf' }] },
    { id: 'two', matterGroupId: 'b' }, { id: 'three', matterGroupId: 'a' },
  ] });
  assert.deepEqual(state.visibleExpenseItems.value.map(row => row.item.id), ['one', 'three', 'two']);
  assert.deepEqual(state.payload().items.map(item => item.id), ['one', 'two', 'three']);
  assert.deepEqual(state.payload().items[0].receiptFiles, [{ id: 81, name: '原件.pdf' }]);
});

test("new expenses inherit only the preceding expense attribution and project", async () => {
  const state = await bearerForm();
  state.confirmed.value = true;
  const first = state.addLine();
  assert.equal(first.expenseAttribution, '', 'the first expense has no prior attribution');
  Object.assign(first, { expenseAttribution: 'department', amount: 350, description: '原费用', invoiceNo: 'ORIGINAL', date: '2026-11-17' });
  const second = state.addLine();
  assert.equal(second.expenseAttribution, 'department');
  assert.equal(second.amount, '');
  assert.equal(second.description, '');
  assert.equal(second.invoiceNo, '');
  assert.equal(second.date, '');
  second.expenseAttribution = 'after_sales';
  const third = state.addLine();
  assert.equal(third.expenseAttribution, '', 'unassigned legacy after-sales rows do not become new ownership choices');
  Object.assign(third, { expenseAttribution: 'project', projectId: 'project-a', projectName: '测试项目' });
  const fourth = state.addLine({ description: '导入费用' });
  assert.equal(fourth.expenseAttribution, 'project');
  assert.equal(fourth.projectId, 'project-a');
  assert.equal(fourth.projectName, '测试项目');
  const explicit = state.addLine({ expenseAttribution: 'after_sales' });
  assert.equal(explicit.expenseAttribution, 'after_sales');
  assert.equal(explicit.projectId, '');
  assert.equal(explicit.projectName, '');
  state.form.items.pop();
  state.addMileageLine();
  assert.equal(state.form.items.at(-1).projectId, 'project-a', 'mileage additions share the same default path');
  state.tableDesktop.value = false;
  assert.equal(state.addLine().expenseAttribution, '', 'mobile retains its prior default');
  await state.loadClaim({ id: 'historical', items: [{ expenseAttribution: 'project', projectId: 'project-a' }, {}] });
  assert.equal(state.form.items[1].expenseAttribution, '', 'loading never fills historical unassigned expenses');
});


test("new expenses reveal the latest group's page without changing inheritance", async () => {
  const state = await bearerForm();
  await state.loadClaim({ id: 'group-pages', matterGroups: [{ id: 'first', name: '第一次' }, { id: 'second', name: '第二次' }],
    items: Array.from({ length: 24 }, (_, index) => ({ id: `row-${index}`, matterGroupId: index === 0 ? 'first' : 'second', expenseAttribution: 'department' })) });
  const added = state.addLine();
  assert.equal(state.expensePage.value, 2);
  assert.equal(state.pagedExpenseItems.value.at(-1).item, added);
  assert.equal(added.matterGroupId, 'second');
  assert.equal(added.expenseAttribution, 'department');
  assert.equal(state.form.items.at(-1), added);
});


test("category selections preserve all other entered fields and computed financial context", async () => {
  const state = await bearerForm();
  const { CATALOG_CATEGORY_DEFINITIONS } = await server.ssrLoadModule("/src/utils/expenseCategories.js");
  const { evaluateInvoiceDeduction } = await server.ssrLoadModule("/src/utils/invoiceTax.js");
  const item = state.createExpenseItem({ category: "火车", amount: 123.45, invoiceAmount: 200, taxAmount: 10,
    amountWithoutTax: 190, invoiceType: "铁路电子客票", invoiceNo: "KEEP", buyerName: company,
    accountingSubject: "保留科目", date: "2026-11-23", description: "保留说明", requiresInvoice: true });
  const before = structuredClone(item), deduction = evaluateInvoiceDeduction(item, { company });
  for (const category of [...CATALOG_CATEGORY_DEFINITIONS.map(row => row.name), "自驾油费补贴", "自定义分类"]) {
    state.selectExpenseCategory(item, category);
    assert.deepEqual({ ...item, category: before.category }, before);
    assert.deepEqual(evaluateInvoiceDeduction(item, { company }), deduction, category);
    assert.equal(state.effectiveAccountingSubject(item), "保留科目");
  }
});
