import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

const TABLE_FILES = [
  "ExpenseDocumentsPage.vue",
  "ExpenseApprovalsPage.vue",
  "ExpenseReportsPage.vue",
  "ExpenseDetailDrawer.vue",
];

test("all expense tables use the starter-app grid table structure", async () => {
  for (const filename of TABLE_FILES) {
    const source = await readFile(new URL(filename, import.meta.url), "utf8");
    const tableClasses = [...source.matchAll(/<table\b[^>]*?\sclass="([^"]+)"/g)].map((match) => match[1]);
    assert.ok(tableClasses.length > 0, `${filename} should contain a table`);
    tableClasses.forEach((className) => assert.match(className, /expense-grid-table/, `${filename} has a non-standard table`));
  }
});

test("searchable table pages place filters inside the table header", async () => {
  for (const filename of ["ExpenseDocumentsPage.vue", "ExpenseApprovalsPage.vue", "ExpenseReportsPage.vue"]) {
    const source = await readFile(new URL(filename, import.meta.url), "utf8");
    assert.match(source, /<thead[\s\S]*expense-table-filter-row[\s\S]*<\/thead>/, `${filename} is missing its table filter row`);
  }
});

test("document and approval lists do not duplicate filters outside the table", async () => {
  for (const filename of ["ExpenseDocumentsPage.vue", "ExpenseApprovalsPage.vue"]) {
    const source = await readFile(new URL(filename, import.meta.url), "utf8");
    assert.doesNotMatch(source, /\bexpense-tab\b/, `${filename} still has an external status filter`);
  }
});

test("document and approval lists expose reliable detail links and bottom scrollbars", async () => {
  for (const filename of ["ExpenseDocumentsPage.vue", "ExpenseApprovalsPage.vue"]) {
    const source = await readFile(new URL(filename, import.meta.url), "utf8");
    assert.match(source, /expense-table-horizontal-scroll/, `${filename} is missing its bottom scrollbar`);
    assert.match(source, /:aria-label="`打开\$\{claim\.claimNumber\}[^`]*详情`"/, `${filename} is missing an explicit detail trigger`);
  }
});

test("detached horizontal scrollbars span every explicit table column", async () => {
  const targets = [
    ["ExpenseDocumentsPage.vue", "tableScroll", "scrollbar"],
    ["ExpenseReportsPage.vue", "ledgerTableScroll", "ledgerScrollbar"],
    ["ExpenseReportsPage.vue", "invoiceTableScroll", "invoiceScrollbar"],
    // Detail columns are derived metrics with a flexible description column;
    // item-reviews.browser.mjs checks the rendered widths and both scroll directions.
    // Approval columns vary by viewport; withdrawals.browser.mjs checks the rendered
    // column count, status information and scrollbar reach on desktop and mobile.
  ];

  for (const [filename, viewportRef, scrollbarRef] of targets) {
    const source = await readFile(new URL(filename, import.meta.url), "utf8");
    const viewportStart = source.indexOf(`ref="${viewportRef}"`);
    const scrollbarStart = source.indexOf(`ref="${scrollbarRef}"`, viewportStart);
    assert.ok(viewportStart >= 0 && scrollbarStart > viewportStart, `${filename} should keep its scrollbar after the table viewport`);

    const tableBlock = source.slice(viewportStart, scrollbarStart);
    const scrollbarBlock = source.slice(scrollbarStart, source.indexOf("</div>", scrollbarStart) + 6);
    const tableWidth = Number(tableBlock.match(/min-w-\[(\d+)px\]/)?.[1]);
    const columnWidths = [...tableBlock.matchAll(/<col\b[^>]*\sclass="w-\[(\d+)px\]"/g)].map((match) => Number(match[1]));
    const scrollbarWidth = Number(scrollbarBlock.match(/(?:^|[ '"])w-\[(\d+)px\]/)?.[1]);
    const columnsWidth = columnWidths.reduce((sum, width) => sum + width, 0);

    assert.ok(columnWidths.length > 0, `${filename} should expose explicit column widths`);
    assert.equal(tableWidth, columnsWidth, `${filename} table width should equal the sum of its columns`);
    assert.equal(scrollbarWidth, columnsWidth, `${filename} scrollbar should reach the final column`);
  }
});

test("document and approval rows open details from the full row", async () => {
  for (const filename of ["ExpenseDocumentsPage.vue", "ExpenseApprovalsPage.vue"]) {
    const source = await readFile(new URL(filename, import.meta.url), "utf8");
    const row = source.split("\n").find((line) => line.includes('<tr v-for="claim in pagedClaims"')) || "";
    assert.match(row, /cursor-pointer/, `${filename} row should communicate that it is clickable`);
    assert.match(row, /@click=/, `${filename} row should open its detail view on click`);
    assert.match(row, /@keydown\.enter\.self=/, `${filename} row should support keyboard opening`);
    assert.match(row, /@keydown\.space\.prevent\.self=/, `${filename} row should support Space`);
  }
});

test("detail drawer follows the mall resizable drawer pattern", async () => {
  const drawer = await readFile(new URL("ExpenseDetailDrawer.vue", import.meta.url), "utf8");
  assert.match(drawer, /<Transition name="expense-detail" @after-leave="finishClose">/);
  assert.match(drawer, /drawerVisible\.value = false/);
  assert.match(drawer, /function finishClose\(\)/);
  assert.match(drawer, /260ms cubic-bezier\(0\.16, 1, 0\.3, 1\)/);
  assert.match(drawer, /expense-detail-leave-to \.expense-detail-drawer/);
  assert.match(drawer, /prefers-reduced-motion: reduce/);
  assert.match(drawer, /role="separator"/);
  assert.match(drawer, /调整详情宽度/);
  assert.match(drawer, /startResize/);
  assert.match(drawer, /drawerStyle/);
  assert.match(drawer, /expense-detail-resize-handle/);
  assert.match(drawer, /expense-detail-horizontal-scroll/);
  assert.ok(drawer.indexOf('ref="detailTableViewport"') < drawer.indexOf('ref="detailTableScrollbar"'), "detail scrollbar should follow the expense table");
});

test("document printing uses a dedicated reimbursement voucher instead of the drawer page", async () => {
  const drawer = await readFile(new URL("ExpenseDetailDrawer.vue", import.meta.url), "utf8");
  const printView = await readFile(new URL("ExpenseClaimPrint.vue", import.meta.url), "utf8");
  assert.doesNotMatch(drawer, /window\.print\(\)/);
  assert.match(drawer, /<ExpenseClaimPrint ref="claimPrint" :claim="claim"/);
  assert.match(printView, /费用类型（共/);
  assert.match(printView, /凭证编号/);
  assert.match(printView, /expense-printing-claim/);
  assert.match(printView, /@page expense-voucher \{\s*size: A4 portrait/);
  assert.match(printView, /renderExpenseAttachmentPdf/);
  assert.match(printView, /window\.print\(\)/);
});

test("approval drawer starts its main review sections expanded", async () => {
  const drawer = await readFile(new URL("ExpenseDetailDrawer.vue", import.meta.url), "utf8");
  assert.match(drawer, /:is="showApprovalFlow \? 'details' : 'section'"[^>]*:open="showApprovalFlow \|\| undefined"/);
  assert.match(drawer, /<details v-if="!detailDesktop && isPendingApproval"[^>]*expense-detail-collapsible" open>/);
  assert.match(drawer, /"报销基本信息"/);
  assert.match(drawer, /"费用明细"/);
  assert.match(drawer, />审批人信息核对</);
  assert.match(drawer, /expense-detail-collapsible\[open\]/);
});

test("completed approval records do not expose editable reviewer checkboxes", async () => {
  const drawer = await readFile(new URL("ExpenseDetailDrawer.vue", import.meta.url), "utf8");
  assert.match(drawer, /const isPendingApproval = computed/);
  assert.match(drawer, /<div v-if="detailDesktop && isPendingApproval"[^>]*ref="checklistFooter"/);
  assert.match(drawer, /<details v-if="!detailDesktop && isPendingApproval"/);
  assert.doesNotMatch(drawer, /<details v-if="approvalMode"[^>]*审批人信息核对/);
});

test("approval drawer keeps one flow panel and uses stage-specific review checks", async () => {
  const drawer = await readFile(new URL("ExpenseDetailDrawer.vue", import.meta.url), "utf8");
  for (const label of ["业务真实性", "预算合理性", "发票真实性", "开票信息", "费用标准", "前序审批", "付款金额", "付款风险"]) {
    assert.match(drawer, new RegExp(label));
  }
  assert.match(drawer, /APPROVAL_CHECKLISTS/);
  assert.match(drawer, /expense-detail-approval-flow/);
  assert.match(drawer, /v-for="item in workflowTimeline"/);
  assert.match(drawer, /item\.label === claim\.currentNode/);
  assert.doesNotMatch(drawer, /expense-detail-action-panel/);
});

test("return issue selection uses expense table actions and a focused reason modal", async () => {
  const drawer = await readFile(new URL("ExpenseDetailDrawer.vue", import.meta.url), "utf8");
  assert.match(drawer, /expense-return-modal/);
  assert.match(drawer, /selectedReturnIssue/);
  assert.match(drawer, /returnReason/);
  assert.match(drawer, /@click\.stop="openReturnModal/);
  assert.match(drawer, /scope="col" class="expense-detail-item-actions"/);
  assert.match(drawer, /EXPENSE_DETAILS_COLUMN.label/);
  assert.match(drawer, /标记问题/);
  assert.match(drawer, /@click="[^"]*saveReturnIssue/);
  assert.match(drawer, /@click="returnClaim"/);
  assert.match(drawer, /填写审批意见（退回时必填）/);
  assert.doesNotMatch(drawer, /expense-return-drawer/);
});

test("cc inbox is read-only and marks records as read", async () => {
  const app = await readFile(new URL("../../App.vue", import.meta.url), "utf8");
  const workspace = await readFile(new URL("../../composables/useExpenseWorkspace.js", import.meta.url), "utf8");
  const documents = await readFile(new URL("ExpenseDocumentsPage.vue", import.meta.url), "utf8");
  const drawer = await readFile(new URL("ExpenseDetailDrawer.vue", import.meta.url), "utf8");
  assert.match(app, /抄送给我/);
  assert.match(workspace, /apiGet\("\/api\/maijie-expense\/cc"\)/);
  assert.match(workspace, /cc\/\$\{recordId\}\/read/);
  assert.match(documents, /readonly-approval/);
  assert.match(documents, /"read-cc"/);
  assert.match(drawer, /readonlyApproval/);
  assert.match(drawer, /readonlyApproval \? ['"]抄送给我 · 单据详情['"]/);
  assert.match(drawer, /item\.owner === "未设置抄送人" \? "未配置抄送人" : "待抄送"/);
  assert.match(drawer, /v-if="isPendingApproval && item\.label === claim\.currentNode"/);
});

test("document list shows document type and both workflow lists omit operation columns", async () => {
  const documents = await readFile(new URL("ExpenseDocumentsPage.vue", import.meta.url), "utf8");
  const approvals = await readFile(new URL("ExpenseApprovalsPage.vue", import.meta.url), "utf8");
  assert.match(documents, /<th>单据类型<\/th>/);
  assert.doesNotMatch(documents, /<th[^>]*>操作<\/th>/);
  assert.doesNotMatch(approvals, /<th[^>]*>操作<\/th>/);
  assert.match(documents, /v-model="documentType"/);
  assert.match(documents, /v-model="currentNode"/);
  assert.match(documents, /documentTypeFilterOptions/);
  assert.match(documents, /currentNodeFilterOptions/);
});

test("document and approval toolbars omit redundant right-side actions", async () => {
  const documents = await readFile(new URL("ExpenseDocumentsPage.vue", import.meta.url), "utf8");
  const approvals = await readFile(new URL("ExpenseApprovalsPage.vue", import.meta.url), "utf8");
  assert.doesNotMatch(documents, /新建报销单|new-claim/);
  assert.doesNotMatch(approvals, /条待处理/);
});

test("document and approval date ranges sit above the table without reset buttons", async () => {
  for (const filename of ["ExpenseDocumentsPage.vue", "ExpenseApprovalsPage.vue"]) {
    const source = await readFile(new URL(filename, import.meta.url), "utf8");
    assert.ok(source.indexOf("ExpenseDateRangePicker") < source.indexOf("<table"), `${filename} date range should be above the table`);
    assert.doesNotMatch(source, /expense-table-date/);
    assert.doesNotMatch(source, /重置筛选|RotateCcw|resetFilters/);
  }
});

test("report tables expose the intended controls and constrain claim numbers", async () => {
  const source = await readFile(new URL("ExpenseReportsPage.vue", import.meta.url), "utf8");
  const styles = await readFile(new URL("../../styles.css", import.meta.url), "utf8");
  const monthly = source.slice(source.indexOf("activeReport === 'monthly'"), source.indexOf("activeReport === 'ledger'"));
  const ledgerStart = source.indexOf("activeReport === 'ledger'");
  const ledger = source.slice(ledgerStart, source.indexOf("<section v-else class", ledgerStart));
  assert.doesNotMatch(monthly, /重置筛选|@click="resetFilters"/);
  assert.doesNotMatch(ledger, /重置筛选|@click="resetFilters"/);
  assert.match(ledger, /expense-table-horizontal-scroll/);
  assert.ok(ledger.indexOf('ref="ledgerTableScroll"') < ledger.indexOf('ref="ledgerScrollbar"'), "ledger scrollbar should follow the table");
  assert.match(source, /requestAnimationFrame/);
  assert.match(source, /source === "table"/);
  assert.match(ledger, /expense-ledger-panel/);
  assert.match(ledger, /w-\[3650px\]/);
  assert.match(styles, /expense-ledger-panel[\s\S]*nth-child\(9\)[\s\S]*width: 170px/);
  assert.match(styles, /expense-ledger-panel[\s\S]*nth-child\(13\)[\s\S]*width: 220px/);
  assert.match(ledger, /:title="claim\.claimNumber"[^>]*truncate/);
});

test("analysis report provides real personal, department, and company views", async () => {
  const page = await readFile(new URL("ExpenseReportsPage.vue", import.meta.url), "utf8");
  const analysis = await readFile(new URL("ExpenseAnalysisView.vue", import.meta.url), "utf8");
  assert.match(page, /session: \{ type: Object, default: \(\) => \(\{\}\) \}/);
  assert.match(page, /<ExpenseAnalysisView[^>]*:session="session"/);
  assert.match(page, /个人报表/);
  assert.match(page, /部门报表/);
  assert.match(page, /公司报表/);
  assert.match(page, /ExpenseAnalysisView/);
  assert.match(analysis, /报销概览/);
  assert.doesNotMatch(analysis, /查看单据|view-documents/);
  assert.doesNotMatch(analysis, /数据截止|dataCutoff/);
  assert.match(analysis, /费用构成/);
  assert.match(analysis, /月度报销趋势/);
  assert.match(analysis, /平均到账周期/);
  assert.match(analysis, /monthlyBenchmarks/);
  assert.match(analysis, /benchmarkLabel/);
  assert.ok(analysis.indexOf(':points="actualPoints"') < analysis.indexOf(':points="benchmarkPoints"'), "visible dashed baseline should render above the actual line");
});

test("expense composition chart links donut segments, legend rows, and center details", async () => {
  const analysis = await readFile(new URL("ExpenseAnalysisView.vue", import.meta.url), "utf8");
  assert.match(analysis, /hoveredCategory/);
  assert.match(analysis, /activeDistributionRow/);
  assert.match(analysis, /expense-donut-segment/);
  assert.match(analysis, /@mouseenter="hoveredCategory = index"/);
  assert.match(analysis, /@focus="hoveredCategory = index"/);
  assert.doesNotMatch(analysis, /conic-gradient/);
});

test("date filters use one shared dual-month range picker", async () => {
  for (const filename of ["ExpenseDocumentsPage.vue", "ExpenseApprovalsPage.vue", "ExpenseAnalysisView.vue"]) {
    const source = await readFile(new URL(filename, import.meta.url), "utf8");
    assert.match(source, /ExpenseDateRangePicker/);
    assert.match(source, /v-model:start="startDate"/);
    assert.match(source, /v-model:end="endDate"/);
    assert.doesNotMatch(source, /type="date"/);
  }
  const picker = await readFile(new URL("ExpenseDateRangePicker.vue", import.meta.url), "utf8");
  assert.match(picker, /双月日期范围/);
  assert.match(picker, /leftCalendar/);
  assert.match(picker, /rightCalendar/);
});

test("multiline inputs use comfortable vertical padding", async () => {
  const styles = await readFile(new URL("../../styles.css", import.meta.url), "utf8");
  assert.match(styles, /textarea\.expense-input\s*\{[^}]*padding:\s*12px 11px/);
});

test("monthly report includes page totals and company subtotal rows", async () => {
  const source = await readFile(new URL("ExpenseReportsPage.vue", import.meta.url), "utf8");
  assert.match(source, /ExpenseDateRangePicker/);
  assert.match(source, /monthlyBearerDepartmentFilter/);
  assert.match(source, /claimInReportDateRange/);
  assert.match(source, /expense-table-toolbar flex shrink-0 flex-nowrap/);
  assert.match(source, /ml-auto flex shrink-0 flex-nowrap[^>]*>[\s\S]*导出 CSV/);
  assert.match(source, /monthlySummary/);
  assert.match(source, /发票数量/);
  assert.match(source, /未税费用金额/);
  assert.match(source, /发票税额合计/);
  assert.match(source, /费用总金额/);
  assert.match(source, /可抵扣税额/);
  assert.doesNotMatch(source, /当前页面模板|默认汇总月报|公司费用汇总 · 5 列/);
  assert.match(source, /rowType: "subtotal"/);
  assert.match(source, /expense-monthly-subtotal/);
  assert.match(source, /monthlyDrilldown/);
  assert.match(source, /承担人明细/);
});

test("expense ledger matches the prototype fields and summary metrics", async () => {
  const source = await readFile(new URL("ExpenseReportsPage.vue", import.meta.url), "utf8");
  const ledgerStart = source.indexOf("activeReport === 'ledger'");
  const ledger = source.slice(ledgerStart, source.indexOf("<section v-else class", ledgerStart));
  const heading = ledger.match(/expense-table-heading-row">([\s\S]*?)<\/tr>/)?.[1] || "";
  const labels = [...heading.matchAll(/<th[^>]*>([^<]+)<\/th>/g)].map((match) => match[1]);
  assert.deepEqual(labels, ["费用类型", "付款金额", "业务场景", "费用金额", "费用状态", "结算方式", "费用来源", "报销人", "所在部门", "承担人", "承担部门", "关联报销单", "公司抬头", "责任人", "发票数量", "税率", "发票不含税金额合计", "发票税额合计", "发票价税合计", "可抵扣税额", "创建日期", "费用发生日期", "开票日期", "费用备注"]);
  assert.match(source, /ledgerSummary/);
  assert.match(ledger, /费用总金额/);
  assert.match(ledger, /未报销费用总金额/);
  assert.match(ledger, /报销中费用总金额/);
  assert.match(source, /expenseLedgerRows/);
  assert.match(ledger, /v-model="settlementFilter"/);
  assert.match(ledger, /v-model="expenseSourceFilter"/);
  assert.match(ledger, /v-model="ledgerBearerDepartmentFilter"/);
});

test("invoice ledger matches the prototype fields and summary metrics", async () => {
  const source = await readFile(new URL("ExpenseReportsPage.vue", import.meta.url), "utf8");
  const ledgerStart = source.indexOf("activeReport === 'ledger'");
  const invoiceStart = source.indexOf("<section v-else class", ledgerStart);
  const invoice = source.slice(invoiceStart, source.indexOf("</template>", invoiceStart));
  const heading = invoice.match(/expense-table-heading-row">([\s\S]*?)<\/tr>/)?.[1] || "";
  const labels = [...heading.matchAll(/<th[^>]*>([^<]+)<\/th>/g)].map((match) => match[1]);
  assert.deepEqual(labels, ["提交月份", "公司", "发票号码", "流程状态", "票种", "报销人", "所在部门", "承担人", "承担部门", "费用类型", "税率", "发票不含税金额", "发票税额", "发票价税合计", "可抵扣税额", "抵扣状态", "开票日期", "关联报销单"]);
  assert.match(source, /invoiceSummary/);
  assert.match(source, /item\.deductionStatus/);
  assert.match(source, /item\.deductibleTax/);
  assert.doesNotMatch(source, /deductibleStatus:\s*taxAmount\s*>\s*0/);
  assert.match(invoice, /发票数量/);
  assert.match(invoice, /发票不含税金额合计/);
  assert.match(invoice, /发票税额合计/);
  assert.match(invoice, /发票价税合计/);
  assert.match(invoice, /可抵扣税额/);
  assert.doesNotMatch(invoice, /<th[^>]*>操作<\/th>/);
  assert.doesNotMatch(invoice, /重置筛选|RotateCcw|resetFilters/);
  assert.match(source, /invoiceNo: String\(item\.invoiceNo \|\| ""\)\.trim\(\) \|\| "待补充"/);
  assert.match(invoice, /expense-table-horizontal-scroll/);
  assert.ok(invoice.indexOf('ref="invoiceTableScroll"') < invoice.indexOf('ref="invoiceScrollbar"'), "invoice scrollbar should follow the table");
  assert.match(source, /syncInvoiceScroll/);
  assert.match(invoice, /v-model="invoiceTypeFilter"/);
  assert.match(invoice, /v-model="invoiceBearerDepartmentFilter"/);
  assert.match(invoice, /v-model="categoryFilter"/);
  assert.match(invoice, /v-model="deductibleStatusFilter"/);
});

test("invoice tax details are collected, persisted, and shown in document details", async () => {
  const application = await readFile(new URL("ExpenseApplicationPage.vue", import.meta.url), "utf8");
  const lineItem = await readFile(new URL("ExpenseLineItem.vue", import.meta.url), "utf8");
  const drawer = await readFile(new URL("ExpenseDetailDrawer.vue", import.meta.url), "utf8");
  assert.match(application, /invoiceType:/);
  assert.match(application, /invoiceAmount:/);
  assert.match(application, /amountWithoutTax:/);
  assert.match(application, /evaluateInvoiceDeduction/);
  assert.match(lineItem, /INVOICE_TYPE_OPTIONS/);
  assert.match(lineItem, /发票价税合计/);
  assert.match(lineItem, /发票不含税金额/);
  assert.match(drawer, /item\.deductibleTax/);
  assert.match(drawer, /item\.deductionStatus/);
});

test("invoice numbers remain editable while report status is display-only", async () => {
  const lineItem = await readFile(new URL("ExpenseLineItem.vue", import.meta.url), "utf8");
  const reports = await readFile(new URL("ExpenseReportsPage.vue", import.meta.url), "utf8");
  assert.match(lineItem, /v-model\.trim="item\.invoiceNo"/);
  assert.match(lineItem, /识别失败时可手工填写/);
  assert.doesNotMatch(reports, /invoiceSupplement|openInvoiceSupplement|supplement-invoice|补充发票信息/);
  assert.match(reports, /<a v-if="row\.fileUrl"/);
  assert.match(reports, /:title="row\.deductionReason">{{ row\.deductibleStatus }}<\/span>/);
});

test("ledger claim numbers request the exact linked document", async () => {
  const reports = await readFile(new URL("ExpenseReportsPage.vue", import.meta.url), "utf8");
  assert.match(reports, /emit\(['"]view-document['"], claim\.claimNumber\)/);
  assert.match(reports, /emit\(['"]view-document['"], row\.claimNumber\)/);
});

test("uploaded tickets call the real OCR API and expose recognition state", async () => {
  const application = await readFile(new URL("ExpenseApplicationPage.vue", import.meta.url), "utf8");
  const lineItem = await readFile(new URL("ExpenseLineItem.vue", import.meta.url), "utf8");
  const ocr = await readFile(new URL("../../composables/useInvoiceOcr.js", import.meta.url), "utf8");
  assert.match(ocr, /apiUpload\("\/api\/maijie-expense\/ocr\/recognize"/);
  assert.match(application, /recognizeInvoice/);
  assert.match(application, /mergeInvoiceRecognition/);
  assert.match(lineItem, /recognitionStatus/);
  assert.match(lineItem, /expenseRecognitionState\(item\.value\)/);
  assert.match(application, /invoiceSummary/);
  assert.match(application, /票据信息汇总/);
});



test("application expense details use a table and a dedicated edit drawer", async () => {
  const application = await readFile(new URL("ExpenseApplicationPage.vue", import.meta.url), "utf8");
  const itemDrawer = await readFile(new URL("ExpenseItemDrawer.vue", import.meta.url), "utf8");
  assert.match(application, /费用明细列表/);
  assert.match(application, /openExpenseDetail\(index\)/);
  assert.match(application, /ExpenseItemDrawer/);
  assert.match(application, /@keydown\.enter\.self/);
  assert.match(application, /expenseAttachmentCount/);
  assert.match(application, /expenseCategoryFilter/);
  assert.match(application, /expenseRecognitionFilter/);
  assert.match(application, /expense-table-filter-row/);
  assert.match(application, /whitespace-nowrap text-xs text-slate-700/);
  assert.match(application, /expenseRecognitionClass/);
  assert.match(application, /expenseTableScrollbar/);
  assert.match(application, /createHorizontalScrollSync\(viewport, scrollbar\)/);
  assert.match(application, /scrollSync\.dispose\(\)/);
  assert.doesNotMatch(application, /@scroll="syncExpenseTableScroll/);
  assert.match(application, /确认删除费用/);
  assert.match(application, /@remove="requestRemoveLine/);
  assert.match(itemDrawer, /费用明细详情/);
  assert.match(itemDrawer, /<ExpenseLineItem\b[^>]*\bv-model="item"/);
  assert.match(itemDrawer, /expense-item-detail-leave-to/);
  assert.doesNotMatch(itemDrawer, /Eye|预览凭证/);
  const attachment = await readFile(new URL("ExpenseAttachmentField.vue", import.meta.url), "utf8");
  assert.match(attachment, /确认移除附件/);
  assert.match(attachment, /requestRemove/);
  const workflow = await readFile(new URL("settings/SettingsWorkflow.vue", import.meta.url), "utf8");
  assert.match(workflow, /requestRemoveNode/);
  assert.match(workflow, /确认删除流程节点/);
  const roles = await readFile(new URL("settings/SettingsAdminRoles.vue", import.meta.url), "utf8");
  assert.match(roles, /requestRemoveRule/);
  assert.match(roles, /确认移除权限/);
});

test("workflow settings provide persisted node editing instead of a static list", async () => {
  const workflow = await readFile(new URL("settings/SettingsWorkflow.vue", import.meta.url), "utf8");
  const nodeDialog = await readFile(new URL("settings/WorkflowNodeDialog.vue", import.meta.url), "utf8");
  assert.match(workflow, /useExpenseConfiguration\("workflow"/);
  assert.match(workflow, /添加流程节点/);
  assert.match(workflow, /保存流程/);
  assert.match(workflow, /moveNode/);
  assert.match(workflow, /condition/);
  assert.match(workflow, /WorkflowNodeDialog/);
  assert.match(workflow, /result-cc/);
  assert.match(nodeDialog, /固定使用权限设置/);
  assert.match(nodeDialog, /权限分配/);
});

test("settings use top tabs instead of a settings sidebar", async () => {
  const settings = await readFile(new URL("ExpenseSettingsPage.vue", import.meta.url), "utf8");
  assert.doesNotMatch(settings, /<aside\b/);
  assert.match(settings, /role="tablist"/);
  assert.match(settings, /role="tab"/);
  assert.match(settings, /aria-selected/);
  assert.ok(settings.indexOf('role="tablist"') < settings.indexOf("<SettingsAdminRoles"));
});

test("invoice settings use one full-width list without a duplicate title selector", async () => {
  const invoices = await readFile(new URL("settings/SettingsInvoiceRules.vue", import.meta.url), "utf8");
  assert.doesNotMatch(invoices, /selectedId|lg:grid-cols-\[350px/);
  assert.match(invoices, /维护报销人可选择的开票主体资料/);
  assert.match(invoices, /抬头要求/);
  assert.match(invoices, /添加抬头/);
});

test("mobile expense information settings retain the existing full-width list", async () => {
  const information = await readFile(new URL("settings/SettingsExpenseInfoMobile.vue", import.meta.url), "utf8");
  assert.doesNotMatch(information, /selectedId|lg:grid-cols-\[350px/);
  assert.match(information, /维护报销填写时可选择的费用类型及票据要求/);
  assert.match(information, /item\.requiresInvoice/);
  assert.match(information, /v-model="item\.enabled"/);
  assert.match(information, /添加分类/);
});

test("admin roles follow the mall permission assignment layout", async () => {
  const roles = await readFile(new URL("settings/SettingsAdminRoles.vue", import.meta.url), "utf8");
  assert.match(roles, /权限角色/);
  assert.match(roles, /activeRoleCode/);
  assert.match(roles, /dirty/);
  assert.match(roles, /刷新/);
  assert.match(roles, /保存/);
  assert.match(roles, /添加人员/);
  assert.match(roles, /权限来源/);
  assert.match(roles, /sourceGroups/);
  assert.match(roles, /departmentSub/);
  assert.match(roles, /excludedEmployee/);
  assert.match(roles, /包含子部门/);
  assert.match(roles, /已排除/);
  assert.match(roles, /个来源/);
});

test("mobile menu button gets an accessible label", async () => {
  const app = await readFile(new URL("../../App.vue", import.meta.url), "utf8");
  assert.match(app, /打开导航菜单/);
  assert.match(app, /ref="topbar"/);
});

test("expense shell includes the shared software suggestions workspace", async () => {
  const app = await readFile(new URL("../../App.vue", import.meta.url), "utf8");
  assert.match(app, /PlatformSoftwareSuggestions/);
  assert.match(app, /label: "本软件优化建议"/);
  assert.match(app, /suggestions: `\$\{APP_PATH\}suggestions\//);
  assert.match(app, /app-id="maijie-expense"/);
  assert.match(app, /suggestion-app-id="maijie-expense"/);
  assert.match(app, /useSoftwareSuggestionsContext\("maijie-expense"/);
  assert.match(app, /@request-leave="requestLeave\(\$event\)"/);
});

test("all personnel assignment entry points use the searchable personnel picker", async () => {
  const application = await readFile(new URL("ExpenseApplicationPage.vue", import.meta.url), "utf8");
  const drawer = await readFile(new URL("ExpenseDetailDrawer.vue", import.meta.url), "utf8");
  const workflow = await readFile(new URL("settings/WorkflowNodeDialog.vue", import.meta.url), "utf8");
  const picker = await readFile(new URL("ExpenseEmployeePicker.vue", import.meta.url), "utf8");
  assert.match(application, /<ExpenseEmployeePicker\s+v-model="bearerEmployeeId"/);
  assert.match(drawer, /<ExpenseEmployeePicker\s+v-model="addedApprover"/);
  assert.match(workflow, /<ExpenseEmployeePicker\s+v-model="draft\.personId"/);
  assert.doesNotMatch(application, /ExpenseSelect[^\n]*v-model="bearerEmployeeId"/);
  assert.doesNotMatch(drawer, /ExpenseSelect[^\n]*v-model="addedApprover"/);
  assert.doesNotMatch(workflow, /ExpenseSelect[^\n]*v-model="draft\.personId"/);
  assert.match(picker, /matchesDirectorySearchKeyword/);
  assert.match(picker, /人员分页/);
});

test("OCR updates the reactive expense row instead of the raw inserted object", async () => {
  const application = await readFile(new URL("ExpenseApplicationPage.vue", import.meta.url), "utf8");
  const addLine = application.slice(application.indexOf("function addLine"), application.indexOf("function addMileageLine"));
  assert.match(addLine, /return form\.items\[form\.items\.length - 1\]/);
  assert.doesNotMatch(addLine, /return item;/);
});
