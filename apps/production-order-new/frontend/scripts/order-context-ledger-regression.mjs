import assert from "node:assert/strict";

import { chromium } from "playwright";

import { installPlatformApiMocks } from "./browser-test-helpers.mjs";
import { installProductionOrderMocks } from "./production-order-smoke-mocks.mjs";

const baseUrl = process.env.BROWSER_BASE_URL || "http://127.0.0.1:4188/production-order-new/";
const executablePath = process.env.CHROMIUM_PATH || undefined;
const attachmentConfirmScreenshotPath = process.env.ATTACHMENT_CONFIRM_SCREENSHOT_PATH || "/tmp/production-order-attachment-delete-confirm.png";
const contractBasicScreenshotPath = process.env.CONTRACT_BASIC_SCREENSHOT_PATH || "";
const contractAttachmentsScreenshotPath = process.env.CONTRACT_ATTACHMENTS_SCREENSHOT_PATH || "";
const viewport = { width: 1440, height: 900 };

const customer = {
  id: "CRM-CUSTOMER-LEDGER-SHARED",
  customerId: "CRM-CUSTOMER-LEDGER-SHARED",
  name: "流水隔离验收客户",
  fullName: "流水隔离验收客户有限公司",
  taxNumber: "91330100LEDGER001",
  bankName: "流水验收银行",
  bankAccount: "6222000000009001",
  businessAddress: "杭州市流水验收路 1 号",
  businessPhone: "0571-88009001",
  canEdit: true,
};

const company = {
  id: 901,
  companyName: "迈杰流水验收主体有限公司",
  taxNumber: "91330100LEDGER002",
  bankName: "流水验收银行杭州分行",
  bankAccount: "6222000000009002",
  address: "杭州市流水验收路 2 号",
  phone: "0571-88009002",
};

const contractProduct = {
  id: "CRM-LINE-LEDGER-A",
  productLineId: "CRM-LINE-LEDGER-A",
  productId: "CRM-PRODUCT-LEDGER-A",
  productName: "流水隔离验收产品",
  label: "流水隔离验收产品",
  kingdeeCode: "KD-LEDGER-A",
  specModel: "LEDGER-A",
  brandModel: "迈杰",
  unit: "套",
  quantity: 2,
  contractQuantity: 2,
  salePrice: 50000,
  unitPrice: 50000,
  taxRate: 13,
  amount: 100000,
};

const attachmentToDelete = {
  id: "ATT-DELETE-001",
  name: "待删除盖章合同.pdf",
  path: "/mock/待删除盖章合同.pdf",
  size: 2048,
  uploadedAt: "2099-01-01 09:00",
  uploadedBy: "自动化验收用户",
};
const attachmentToKeep = {
  id: "ATT-KEEP-001",
  name: "保留附件.pdf",
  path: "/mock/保留附件.pdf",
  size: 4096,
  uploadedAt: "2099-01-01 09:05",
  uploadedBy: "自动化验收用户",
};

const selectedContract = makeContract({
  id: "CRM-CONTRACT-LEDGER-A",
  name: "流水隔离验收订单 A",
  contractNo: "HT-LEDGER-A",
  attachments: [attachmentToDelete, attachmentToKeep],
});
const otherContract = makeContract({
  id: "CRM-CONTRACT-LEDGER-B",
  name: "流水隔离验收订单 B",
  contractNo: "HT-LEDGER-B",
});
const editableAttachmentContract = {
  ...makeContract({
    id: "CRM-CONTRACT-ATTACHMENT-EDITABLE",
    name: "合同附件编辑页签验收订单",
    contractNo: "HT-ATTACHMENT-EDITABLE",
    attachments: [attachmentToKeep],
  }),
  contractLocked: false,
  contractWorkflowStage: "合同",
  status: "待签订",
};
const readOnlyContract = {
  ...makeContract({
    id: "CRM-CONTRACT-LEDGER-READONLY",
    name: "流水隔离只读订单",
    contractNo: "HT-LEDGER-READONLY",
  }),
  canEdit: false,
};

const shipments = [
  makeShipment(selectedContract, "CRM-SHIPMENT-LEDGER-A", "TRACK-LEDGER-MATCH"),
  makeShipment(otherContract, "CRM-SHIPMENT-LEDGER-B", "TRACK-LEDGER-OTHER"),
];
const invoices = [
  makeFinanceRecord(selectedContract, "CRM-INVOICE-LEDGER-A", "INV-LEDGER-MATCH", "invoice"),
  {
    ...makeFinanceRecord(selectedContract, "CRM-INVOICE-LEDGER-VOID", "INV-LEDGER-VOID", "invoice"),
    contractItems: [{ contractId: selectedContract.id, contractNo: selectedContract.contractNo, amount: 60000 }],
    totalAmount: 60000,
    amount: 60000,
    status: "已作废",
  },
  makeFinanceRecord(otherContract, "CRM-INVOICE-LEDGER-B", "INV-LEDGER-OTHER", "invoice"),
];
const payments = [
  makeFinanceRecord(selectedContract, "CRM-PAYMENT-LEDGER-A", "PAY-LEDGER-MATCH", "payment"),
  {
    ...makeFinanceRecord(selectedContract, "CRM-PAYMENT-LEDGER-ZERO", "PAY-LEDGER-ZERO", "payment"),
    contractItems: [{ contractId: selectedContract.id, contractNo: selectedContract.contractNo, amount: 0 }],
    nonContractAmount: 40000,
    totalAmount: 40000,
    amount: 40000,
  },
  {
    ...makeFinanceRecord(selectedContract, "CRM-PAYMENT-LEDGER-VOID", "PAY-LEDGER-VOID", "payment"),
    contractItems: [{ contractId: selectedContract.id, contractNo: selectedContract.contractNo, amount: 70000 }],
    totalAmount: 70000,
    amount: 70000,
    status: "已作废",
  },
  makeFinanceRecord(otherContract, "CRM-PAYMENT-LEDGER-B", "PAY-LEDGER-OTHER", "payment"),
];
const expenses = [
  makeExpense(selectedContract, "CRM-EXPENSE-LEDGER-A", "费用流水-匹配订单"),
  {
    ...makeExpense(selectedContract, "CRM-EXPENSE-LEDGER-VOID", "费用流水-已作废"),
    totalAmount: 7000,
    allocatedAmount: 7000,
    status: "已作废",
    allocations: [{
      id: "CRM-EXPENSE-LEDGER-VOID-ALLOCATION",
      targetLevel: "contract",
      targetId: selectedContract.id,
      contractId: selectedContract.id,
      contractNo: selectedContract.contractNo,
      projectName: selectedContract.name,
      amount: 7000,
    }],
  },
  {
    ...makeExpense(selectedContract, "CRM-EXPENSE-LEDGER-ZERO", "费用流水-零分摊"),
    totalAmount: 5000,
    allocatedAmount: 0,
    status: "待分摊",
    allocations: [{
      id: "CRM-EXPENSE-LEDGER-ZERO-ALLOCATION",
      targetLevel: "contract",
      targetId: selectedContract.id,
      contractId: selectedContract.id,
      contractNo: selectedContract.contractNo,
      projectName: selectedContract.name,
      amount: 0,
    }],
  },
  makeExpense(otherContract, "CRM-EXPENSE-LEDGER-B", "费用流水-其他订单"),
];

const requestLog = [];
const attachmentWrites = [];
const contractNumberWrites = [];
const editableContractWrites = [];
const financeCreates = { invoice: [], payment: [] };
const financeUpdates = { payment: [] };
const expenseCreates = [];
const expenseUpdates = [];
const expenseDeletes = [];
const archiveWrites = [];
const archiveFailedWrites = [];
const expectedArchiveFailureResponses = [];
const expectedArchiveFailureConsoleMessages = [];
let archiveFailureConsoleExpected = false;
const focusRestorationFailures = [];
const browser = await chromium.launch({
  headless: true,
  ...(executablePath ? { executablePath } : {}),
  args: ["--no-sandbox"],
});

try {
  const page = await browser.newPage({ viewport });
  const problems = [];

  await installProductionOrderMocks(page, { includeWorkspace: false });
  await installPlatformApiMocks(page);
  await installCrmLedgerMocks(page);

  page.on("console", (message) => {
    if (!["warning", "error"].includes(message.type())) return;
    if (archiveFailureConsoleExpected && message.type() === "error" && message.text().includes("status of 409 (Conflict)")) {
      expectedArchiveFailureConsoleMessages.push(message.text());
      return;
    }
    problems.push(`console: ${message.text()}`);
  });
  page.on("pageerror", (error) => problems.push(`pageerror: ${error.message}`));
  page.on("requestfailed", (request) => problems.push(`requestfailed: ${request.method()} ${request.url()}`));
  page.on("response", (response) => {
    if (response.status() < 400) return;
    const payload = response.request().postDataJSON?.() || {};
    const expectedArchiveFailure = response.request().method() === "PUT"
      && response.url().includes(`/crm-parity/contracts/${otherContract.id}`)
      && payload.action === "archive_contract";
    if (expectedArchiveFailure) {
      expectedArchiveFailureResponses.push({ action: payload.action, status: response.status() });
      return;
    }
    problems.push(`response: ${response.status()} ${response.url()}`);
  });

  await page.goto(`${baseUrl}#/orders`, { waitUntil: "load" });
  await page.locator(".app-state[role='status']").waitFor({ state: "detached" });
  const orderPage = page.locator('[data-crm-parity-page="orders"]');
  await orderPage.getByRole("heading", { name: "订单列表", exact: true }).waitFor();
  assert.equal(
    await orderPage.getByRole("button", { name: "新增订单", exact: true }).count(),
    1,
    "the order list must keep one clearly named create action",
  );

  const orderRow = orderPage.getByRole("row", {
    name: `打开订单 ${selectedContract.name} 详情`,
    exact: true,
  });
  await orderRow.waitFor();
  const documentScrollBefore = await documentScrollState(page);
  await orderRow.click();

  const drawer = page.getByRole("dialog", { name: selectedContract.name, exact: true });
  await drawer.waitFor();
  await assertContractWorkspaceTabs(page, drawer);
  await assertDocumentLockedWithoutScroll(page, documentScrollBefore, "opening the order drawer");

  const workflow = drawer.getByRole("region", { name: "订单业务状态", exact: true });
  const stageList = workflow.getByRole("tablist", { name: "订单业务入口", exact: true });
  await stageList.waitFor();
  const expectedStages = ["合同", "拆单", "生产", "发货", "开票", "收款", "费用", "归档"];
  assert.deepEqual(
    await workflow.locator(".contract-workflow__label").allTextContents().then((items) => items.map((item) => item.trim())),
    expectedStages,
    "the order drawer must expose the complete eight-stage workflow in order",
  );
  assert.equal(await stageList.getByRole("tab").count(), 7, "the seven detail views must remain semantic tabs");
  const archiveStage = workflow.locator('[data-workflow-stage="archive"]');
  assert.equal(await archiveStage.getByRole("tab").count(), 0, "archive is an action and must not masquerade as a detail tab");
  assert.equal(
    await archiveStage.locator(".contract-workflow__node").textContent().then((value) => value.trim()),
    "8",
    "archive must be the eighth workflow node after expense",
  );

  const productionStage = stageList.locator('[data-workflow-stage="production"]');
  const productionTab = productionStage.getByRole("tab", { name: "生产", exact: true });
  assert.equal(await productionStage.locator(".contract-workflow__node").textContent().then((value) => value.trim()), "3", "production environment must be the third workflow node");
  assert.equal(await productionStage.locator(".contract-workflow__status").count(), 0, "production environment must not expose a fabricated workflow status");
  assert.equal(await productionStage.locator(".contract-workflow__status-placeholder").count(), 1, "production environment must retain an empty status slot");
  assert.equal(await productionTab.isEnabled(), true, "production environment must remain directly available while its page is empty");
  assert.equal(await productionTab.getAttribute("aria-disabled"), "false", "production environment must expose its available state");

  await assertWorkflowFinanceProgress(stageList, {
    kind: "invoice",
    label: "开票",
    completedLabel: "已开票",
    completedAmount: "¥10,000.00",
    totalAmount: "¥100,000.00",
    percentage: "10.00%",
    reason: "the initial invoice workflow summary must exclude void records",
  });
  await assertWorkflowFinanceProgress(stageList, {
    kind: "payment",
    label: "收款",
    completedLabel: "已收款",
    completedAmount: "¥10,000.00",
    totalAmount: "¥100,000.00",
    percentage: "10.00%",
    reason: "the initial payment workflow summary must exclude zero allocations and void records",
  });
  await assertExpenseWorkflowAmount(stageList, "¥3,000.00", "the initial expense workflow amount must exclude void and zero allocations");

  await assertLockedContractNumberEditing(page, drawer, orderRow, stageList, documentScrollBefore);
  await assertAttachmentDeleteConfirmation(page, drawer, stageList, documentScrollBefore);

  const stageChecks = [
    {
      label: "合同",
      ready: () => drawer.getByRole("heading", { name: "合同信息", exact: true }).first(),
    },
    {
      label: "拆单",
      ready: () => drawer.getByRole("heading", { name: "合同产品", exact: true }).first(),
      splitWorkspace: true,
    },
    {
      label: "生产",
      ready: () => drawer.getByRole("heading", { name: "生产", exact: true }),
      empty: "当前订单暂无生产信息",
    },
    {
      label: "发货",
      shippingView: "发货流水",
      table: "当前订单发货流水",
      visible: "TRACK-LEDGER-MATCH",
      hidden: "TRACK-LEDGER-OTHER",
    },
    {
      label: "开票",
      financeView: "开票流水",
      table: "当前订单开票流水",
      visible: "INV-LEDGER-MATCH",
      hidden: "INV-LEDGER-OTHER",
    },
    {
      label: "收款",
      financeView: "收款流水",
      table: "当前订单收款流水",
      visible: "PAY-LEDGER-MATCH",
      hidden: "PAY-LEDGER-OTHER",
    },
    {
      label: "费用",
      expenseView: "费用流水",
      table: "当前订单费用流水",
      visible: "费用流水-匹配订单",
      hidden: "费用流水-其他订单",
    },
  ];

  for (const stage of stageChecks) {
    const tab = stageList.getByRole("tab", { name: new RegExp(`${stage.label}$`) });
    await tab.click();
    await assertSelectedTab(stageList, tab, stage.label);
    if (stage.ready) await stage.ready().waitFor();
    if (stage.splitWorkspace) await assertSplitWorkspaceTabs(page, drawer);
    if (stage.empty) await drawer.getByText(stage.empty, { exact: true }).waitFor();
    if (stage.shippingView) {
      const shippingViewList = drawer.getByRole("tablist", { name: "发货视图", exact: true });
      await shippingViewList.waitFor();
      const allShippingTab = shippingViewList.getByRole("tab", { name: "全部", exact: true });
      assert.equal(await allShippingTab.getAttribute("aria-selected"), "true", "shipping must open on the default all-products view");
      const shippingLedgerTab = shippingViewList.getByRole("tab", { name: stage.shippingView, exact: true });
      await shippingLedgerTab.click();
      await assertSelectedTab(shippingViewList, shippingLedgerTab, stage.shippingView);
    }
    if (stage.financeView) {
      const noun = stage.label;
      const financeViewList = drawer.getByRole("tablist", { name: `${noun}视图`, exact: true });
      await financeViewList.waitFor();
      const pendingFinanceTab = financeViewList.getByRole("tab", { name: `待${noun}`, exact: true });
      assert.equal(
        await pendingFinanceTab.getAttribute("aria-selected"),
        "true",
        `${noun} must open on its pending order view`,
      );
      const financeLedgerTab = financeViewList.getByRole("tab", { name: stage.financeView, exact: true });
      await financeLedgerTab.click();
      await assertSelectedTab(financeViewList, financeLedgerTab, stage.financeView);
    }
    if (stage.expenseView) {
      const expenseViewList = drawer.getByRole("tablist", { name: "费用视图", exact: true });
      await expenseViewList.waitFor();
      const pendingExpenseTab = expenseViewList.getByRole("tab", { name: "待登记", exact: true });
      assert.equal(
        await pendingExpenseTab.getAttribute("aria-selected"),
        "true",
        "expense must open on its pending registration view",
      );
      const expenseLedgerTab = expenseViewList.getByRole("tab", { name: stage.expenseView, exact: true });
      await expenseLedgerTab.click();
      await assertSelectedTab(expenseViewList, expenseLedgerTab, stage.expenseView);
    }
    if (stage.table) {
      const table = drawer.getByRole("table", { name: stage.table, exact: true });
      await table.waitFor();
      await table.getByText(stage.visible, { exact: true }).waitFor();
      assert.equal(
        await table.getByText(stage.hidden, { exact: true }).count(),
        0,
        `${stage.label} must not expose a record allocated to another contract`,
      );
    }
    await assertDocumentLockedWithoutScroll(page, documentScrollBefore, `switching to ${stage.label}`);
  }

  await assertOrderFinanceActions(page, drawer, stageList, documentScrollBefore);
  await assertOrderExpenseActions(page, drawer, stageList, documentScrollBefore);
  await assertArchiveLifecycle(page, drawer, stageList, documentScrollBefore);

  assertLedgerRequest("shipments", "contractId", selectedContract.id);
  assertLedgerRequest("invoice-applications", "contractId", selectedContract.id);
  assertLedgerRequest("invoice-applications", "customerId", customer.id);
  assertLedgerRequest("payment-records", "contractId", selectedContract.id);
  assertLedgerRequest("payment-records", "customerId", customer.id);
  assert.ok(countScopedFinanceGets("invoice-applications") > 0, "invoice ledger GET must combine contractId and customerId");
  assert.ok(countScopedFinanceGets("payment-records") > 0, "payment ledger GET must combine contractId and customerId");
  assertLedgerRequest("expense-records", "contractId", selectedContract.id);
  assert.ok(
    requestLog.some((entry) => (
      entry.resource === "expense-records"
      && entry.method === "GET"
      && entry.search.contractId === selectedContract.id
      && !("q" in entry.search)
    )),
    "the order expense ledger must use an exact contractId scope without a fuzzy q filter",
  );
  assert.equal(
    requestLog.some((entry) => entry.resource === "expense-records" && entry.method === "GET" && !entry.search.contractId),
    false,
    "opening and saving the order expense drawer must never trigger an unscoped full expense collection request",
  );

  await drawer.getByRole("button", { name: "关闭订单详情", exact: true }).click();
  await drawer.waitFor({ state: "detached" });
  await page.waitForFunction(
    (label) => document.activeElement?.getAttribute("aria-label") === label,
    `打开订单 ${selectedContract.name} 详情`,
  );
  assert.equal(
    await orderRow.evaluate((element) => document.activeElement === element),
    true,
    "closing the order drawer must restore focus to the order row that opened it",
  );
  await assertArchiveFailure(page, orderPage, documentScrollBefore);
  await assertReadOnlyLockedContractNumber(page, orderPage, documentScrollBefore);
  await assertEditableContractAttachmentTab(page, orderPage, documentScrollBefore);
  assert.deepEqual(
    await page.evaluate(() => [document.documentElement.style.overflow, document.body.style.overflow]),
    ["", ""],
    "closing the order drawer must release the document scroll lock",
  );
  assert.deepEqual(focusRestorationFailures, [], "finance drawers must restore focus to their order-detail triggers");
  assert.deepEqual(problems, [], "the order context flow must not emit browser errors or failed requests");

  console.log(JSON.stringify({
    ok: true,
    viewport,
    stages: expectedStages,
    isolatedLedgers: ["shipping", "invoice", "payment", "expense"],
    financeActions: {
      invoiceCreated: financeCreates.invoice.length,
      paymentCreated: financeCreates.payment.length,
      paymentVoided: financeUpdates.payment.length,
      zeroPaymentAllocationExcludedFromSummary: true,
      voidPaymentExcludedFromSummary: true,
      detailOpened: true,
      focusRestored: true,
    },
    financeViewTabs: {
      invoice: ["待开票", "已开票", "开票流水"],
      payment: ["待收款", "已收款", "收款流水"],
      expense: ["待登记", "已登记", "费用流水"],
      countsVerified: true,
      keyboardScrollStable: true,
    },
    expenseViews: {
      effectiveAllocationAmount: 3000,
      created: expenseCreates.length,
      updated: expenseUpdates.length,
      deleted: expenseDeletes.length,
      completedExcludesVoidAndZero: true,
      ledgerRetainsVoidAndZero: true,
      detailOpened: true,
      createDefaultsToOrder: true,
    },
    contractWorkspaceTabs: true,
    editableContractAttachmentTab: true,
    lockedContractNumberEditing: true,
    lockedContractNumberDraftGuard: true,
    readOnlyContractNumberGuard: true,
    splitWorkspaceTabs: true,
    attachmentDeleteConfirmation: true,
    archiveLifecycle: {
      cancelledWithoutWrite: true,
      archived: true,
      unarchived: true,
      failureStateReadable: true,
      writes: archiveWrites.map((payload) => payload.action),
    },
    focusRestored: true,
    documentScrollStable: true,
  }));
} finally {
  await browser.close();
}

function makeContract({ id, name, contractNo, attachments = [] }) {
  return {
    id,
    contractId: id,
    opportunityId: `CRM-OPPORTUNITY-${id}`,
    opportunityName: name,
    name,
    customerId: customer.id,
    customerName: customer.name,
    customerFullName: customer.fullName,
    customerBusinessInfo: customer,
    contractNo,
    contractType: "标准合同",
    signingCompany: company.companyName,
    sellerName: company.companyName,
    buyerName: customer.fullName,
    signingDate: "2099-01-01",
    contractAmount: 100000,
    projectTotalAmount: 100000,
    invoiceCompletedAmount: 10000,
    paymentCompletedAmount: 10000,
    expenseCompletedAmount: 3000,
    productCount: 1,
    owner: "流水验收销售",
    ownerUserId: "ledger-sales",
    businessUserName: "流水验收商务",
    businessUserId: "ledger-business",
    contractWorkflowStage: "拆单",
    contractLocked: true,
    status: "已签订",
    canEdit: true,
    canArchive: true,
    canUnarchive: true,
    products: [contractProduct],
    contractDetails: {
      contractNo,
      buyerName: customer.fullName,
      productLines: [contractProduct],
      delivery: { address: "杭州市流水验收交付路 1 号" },
      attachments: attachments.map((attachment) => ({ ...attachment })),
    },
    auxiliaryExpenses: [],
    splitProductLines: [],
    archived: false,
    archivedAt: null,
    archivedBy: "",
    archivedByName: "",
    updatedAt: "2099-01-01T09:00:00+08:00",
  };
}

function makeShipment(contract, id, trackingNo) {
  return {
    id,
    shipmentId: id,
    contractId: contract.id,
    contractNo: contract.contractNo,
    projectName: contract.name,
    customerName: customer.name,
    shipmentDate: "2099-02-01",
    logisticsCompany: "流水验收物流",
    trackingNo,
    totalQuantity: 1,
    status: "运输中",
    updatedAt: "2099-02-01T09:00:00+08:00",
    items: [{ ...contractProduct, shippedQuantity: 1 }],
  };
}

function makeFinanceRecord(contract, id, number, kind) {
  return {
    id,
    applicationId: kind === "invoice" ? id : undefined,
    recordId: kind === "payment" ? id : undefined,
    customerId: customer.id,
    customerName: customer.name,
    customerFullName: customer.fullName,
    customerBusinessInfo: { ...customer },
    companyEntityId: company.id,
    companyName: company.companyName,
    contractItems: [{ contractId: contract.id, contractNo: contract.contractNo, amount: 10000 }],
    totalAmount: 10000,
    amount: 10000,
    invoiceDate: kind === "invoice" ? "2099-02-02" : undefined,
    invoiceNumber: kind === "invoice" ? number : undefined,
    paymentDate: kind === "payment" ? "2099-02-03" : undefined,
    paymentNumber: kind === "payment" ? number : undefined,
    paymentMethod: kind === "payment" ? "银行转账" : undefined,
    status: kind === "invoice" ? "已开票" : "已收款",
    canEdit: true,
    createdAt: "2099-02-01T09:00:00+08:00",
    updatedAt: "2099-02-03T09:00:00+08:00",
  };
}

function makeExpense(contract, id, name) {
  return {
    id,
    expenseId: id,
    name,
    expenseType: "运输费",
    expenseDate: "2099-02-04",
    companyEntityId: company.id,
    companyName: company.companyName,
    totalAmount: 3000,
    allocatedAmount: 3000,
    remainingAmount: 0,
    status: "已归集",
    canEdit: true,
    createdByName: "流水验收财务",
    createdAt: "2099-02-04T08:30:00+08:00",
    updatedAt: "2099-02-04T09:00:00+08:00",
    allocations: [{
      id: `${id}-ALLOCATION`,
      targetLevel: "contract",
      targetId: contract.id,
      contractId: contract.id,
      contractNo: contract.contractNo,
      projectName: contract.name,
      customerName: contract.customerName,
      amount: 3000,
    }],
  };
}

async function installCrmLedgerMocks(page) {
  await page.route("**/api/production-order-new/crm-parity/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const resource = url.pathname.split("/crm-parity/")[1] || "";
    const method = request.method();
    requestLog.push({ resource, method, search: Object.fromEntries(url.searchParams) });
    const response = (body, status = 200) => route.fulfill({
      status,
      contentType: "application/json",
      body: JSON.stringify(body),
    });
    const paged = (items) => ({
      ok: true,
      items,
      total: items.length,
      page: Number(url.searchParams.get("page") || 1),
      pageSize: Number(url.searchParams.get("pageSize") || 20),
      totalPages: 1,
    });

    if (resource === "permissions/current" && method === "GET") {
      return response({ ok: true, canAccessCrm: true, canManageCrm: true, permission: "admin" });
    }
    if (resource === "contracts" && method === "GET") return response(paged([
      selectedContract,
      otherContract,
      editableAttachmentContract,
      readOnlyContract,
    ]));
    if (resource === `contracts/${selectedContract.id}` && method === "GET") return response({ ok: true, item: selectedContract });
    if (resource === `contracts/${selectedContract.id}` && method === "PUT") {
      const payload = request.postDataJSON() || {};
      if (payload.action === "save_contract_number") {
        contractNumberWrites.push(structuredClone(payload));
        selectedContract.contractNo = String(payload.contractNo || "");
        selectedContract.contractDetails = {
          ...selectedContract.contractDetails,
          contractNo: selectedContract.contractNo,
        };
        selectedContract.updatedAt = "2099-01-01T09:00:30+08:00";
      } else if (payload.action === "save_contract_attachments") {
        attachmentWrites.push(payload);
        selectedContract.contractDetails = {
          ...selectedContract.contractDetails,
          attachments: Array.isArray(payload.attachments)
            ? payload.attachments.map((attachment) => ({ ...attachment }))
            : [],
        };
        selectedContract.updatedAt = "2099-01-01T09:01:00+08:00";
      } else if (["archive_contract", "unarchive_contract"].includes(payload.action)) {
        const archivePayload = structuredClone(payload);
        archiveWrites.push(archivePayload);
        const archived = payload.action === "archive_contract";
        Object.assign(selectedContract, {
          archived,
          archivedAt: archived ? "2099-03-01T10:00:00+08:00" : null,
          archivedBy: archived ? "ledger-admin" : "",
          archivedByName: archived ? "流水验收管理员" : "",
          updatedAt: archived ? "2099-03-01T10:00:00+08:00" : "2099-03-01T10:05:00+08:00",
        });
      }
      return response({ ok: true, item: selectedContract });
    }
    if (resource === `contracts/${otherContract.id}` && method === "GET") return response({ ok: true, item: otherContract });
    if (resource === `contracts/${otherContract.id}` && method === "PUT") {
      const payload = request.postDataJSON() || {};
      if (payload.action === "archive_contract") {
        archiveFailedWrites.push(structuredClone(payload));
        return response({
          ok: false,
          error: "自动化归档失败",
          code: "CONTRACT_ARCHIVE_TEST_FAILURE",
        }, 409);
      }
    }
    if (resource === `contracts/${editableAttachmentContract.id}` && method === "GET") {
      return response({ ok: true, item: editableAttachmentContract });
    }
    if (resource === `contracts/${editableAttachmentContract.id}` && method === "PUT") {
      const payload = request.postDataJSON() || {};
      editableContractWrites.push(structuredClone(payload));
      Object.assign(editableAttachmentContract, payload, {
        id: editableAttachmentContract.id,
        contractId: editableAttachmentContract.id,
        contractLocked: false,
        canEdit: true,
        updatedAt: "2099-01-01T10:00:00+08:00",
      });
      return response({ ok: true, item: editableAttachmentContract });
    }
    if (resource === `contracts/${readOnlyContract.id}` && method === "GET") return response({ ok: true, item: readOnlyContract });
    if (resource === "shipments" && method === "GET") {
      const requestedContractId = url.searchParams.get("contractId") || "";
      return response(paged(shipments.filter((item) => item.contractId === requestedContractId)));
    }
    if (resource === "invoice-applications" && method === "GET") return response(paged(invoices));
    if (resource === "invoice-applications" && method === "POST") {
      const payload = request.postDataJSON() || {};
      financeCreates.invoice.push(structuredClone(payload));
      const id = `CRM-INVOICE-LEDGER-CREATED-${financeCreates.invoice.length}`;
      const item = makeCreatedFinanceRecord(payload, id, "invoice");
      invoices.unshift(item);
      return response({ ok: true, item }, 201);
    }
    if (resource === "payment-records" && method === "GET") return response(paged(payments));
    if (resource === "payment-records" && method === "POST") {
      const payload = request.postDataJSON() || {};
      financeCreates.payment.push(structuredClone(payload));
      const id = `CRM-PAYMENT-LEDGER-CREATED-${financeCreates.payment.length}`;
      const item = makeCreatedFinanceRecord(payload, id, "payment");
      payments.unshift(item);
      return response({ ok: true, item }, 201);
    }
    const paymentUpdate = resource.match(/^payment-records\/([^/]+)$/);
    if (paymentUpdate && method === "PUT") {
      const id = decodeURIComponent(paymentUpdate[1]);
      const payload = request.postDataJSON() || {};
      financeUpdates.payment.push({ id, payload: structuredClone(payload) });
      const index = payments.findIndex((item) => String(item.id) === id);
      assert.notEqual(index, -1, `payment update mock must find ${id}`);
      payments[index] = {
        ...payments[index],
        ...structuredClone(payload),
        updatedAt: "2099-02-06T09:00:00+08:00",
      };
      return response({ ok: true, item: payments[index] });
    }
    if (resource === "expense-records" && method === "GET") return response(paged(expenses));
    if (resource === "expense-records" && method === "POST") {
      const payload = request.postDataJSON() || {};
      expenseCreates.push(structuredClone(payload));
      const id = `CRM-EXPENSE-LEDGER-CREATED-${expenseCreates.length}`;
      const allocatedAmount = (payload.allocations || []).reduce((sum, row) => sum + Number(row.amount || 0), 0);
      const totalAmount = Number(payload.totalAmount || 0);
      const item = {
        ...structuredClone(payload),
        id,
        expenseId: id,
        companyName: company.companyName,
        totalAmount,
        allocatedAmount,
        remainingAmount: Math.max(0, totalAmount - allocatedAmount),
        status: allocatedAmount <= 0 ? "待分摊" : allocatedAmount < totalAmount ? "分摊中" : "已归集",
        canEdit: true,
        createdByName: "流水验收财务",
        createdAt: "2099-02-07T08:30:00+08:00",
        updatedAt: "2099-02-07T09:00:00+08:00",
        attachments: [],
      };
      expenses.unshift(item);
      return response({ ok: true, item }, 201);
    }
    const expenseItem = resource.match(/^expense-records\/([^/]+)$/);
    if (expenseItem && method === "GET") {
      const id = decodeURIComponent(expenseItem[1]);
      return response({ ok: true, item: expenses.find((row) => String(row.id) === id) || null });
    }
    if (expenseItem && method === "PUT") {
      const id = decodeURIComponent(expenseItem[1]);
      const payload = request.postDataJSON() || {};
      const index = expenses.findIndex((row) => String(row.id) === id);
      assert.notEqual(index, -1, `expense update mock must find ${id}`);
      expenseUpdates.push({ id, payload: structuredClone(payload) });
      const allocatedAmount = (payload.allocations || []).reduce((sum, row) => sum + Number(row.amount || 0), 0);
      const totalAmount = Number(payload.totalAmount || 0);
      expenses[index] = {
        ...expenses[index],
        ...structuredClone(payload),
        companyName: company.companyName,
        totalAmount,
        allocatedAmount,
        remainingAmount: Math.max(0, totalAmount - allocatedAmount),
        status: allocatedAmount <= 0 ? "待分摊" : allocatedAmount < totalAmount ? "分摊中" : "已归集",
        updatedAt: "2099-02-08T09:00:00+08:00",
      };
      return response({ ok: true, item: expenses[index] });
    }
    if (expenseItem && method === "DELETE") {
      const id = decodeURIComponent(expenseItem[1]);
      const index = expenses.findIndex((row) => String(row.id) === id);
      assert.notEqual(index, -1, `expense delete mock must find ${id}`);
      expenseDeletes.push(id);
      expenses.splice(index, 1);
      return response({ ok: true, deleted: true, id });
    }
    if (resource === "company-entities" && method === "GET") return response({ ok: true, items: [company] });
    if (resource === "directory/employees" && method === "GET") {
      return response({ ok: true, items: [{ userId: "ledger-sales", name: "流水验收销售", departments: [] }] });
    }
    if (resource === "customers" && method === "GET") return response({ ...paged([customer]), filterOptions: {} });
    if (resource === `customers/${customer.id}` && method === "GET") return response({ ok: true, item: customer });
    if (resource === "products" && method === "GET") {
      return response({ ...paged([contractProduct]), categoriesA: [], categoriesB: [], productDomains: [] });
    }
    if (resource === "dealers" && method === "GET") return response({ ok: true, items: [] });
    return response({ ok: true, item: null, items: [], total: 0, page: 1, pageSize: 20, totalPages: 1 });
  });
}

function makeCreatedFinanceRecord(payload, id, kind) {
  const contractAmount = (payload.contractItems || []).reduce(
    (sum, item) => sum + Number(item.amount || 0),
    0,
  );
  const totalAmount = contractAmount + Number(payload.nonContractAmount || 0);
  return {
    ...structuredClone(payload),
    id,
    applicationId: kind === "invoice" ? id : undefined,
    recordId: kind === "payment" ? id : undefined,
    totalAmount,
    amount: totalAmount,
    invoiceDate: kind === "invoice" ? payload.invoiceDate || "" : undefined,
    invoiceNumber: kind === "invoice" ? payload.invoiceNumber || "" : undefined,
    paymentDate: kind === "payment" ? payload.paymentDate || "2099-02-05" : undefined,
    paymentNumber: kind === "payment" ? payload.paymentNumber || id : undefined,
    paymentMethod: kind === "payment" ? payload.paymentMethod || "银行转账" : undefined,
    status: payload.status || (kind === "invoice" ? "申请开票" : "已收款"),
    canEdit: true,
    createdAt: "2099-02-05T09:00:00+08:00",
    updatedAt: "2099-02-05T09:00:00+08:00",
  };
}

async function assertOrderFinanceActions(page, drawer, stageList, expectedScroll) {
  const invoiceTab = stageList.getByRole("tab", { name: /开票$/ });
  await invoiceTab.click();
  await assertSelectedTab(stageList, invoiceTab, "开票");

  const invoiceViews = await assertFinanceViewTabs(page, drawer, "invoice", {
    pending: { count: 1, unit: "项" },
    completed: { count: 1, unit: "条" },
    ledger: { count: 2, unit: "条" },
  }, expectedScroll);
  const invoicePendingTable = drawer.getByRole("table", { name: "当前订单开票待办", exact: true });
  await assertTableCellByHeader(invoicePendingTable, "待开票金额", "¥90,000.00");
  await assertTableCellByHeader(invoicePendingTable, "可开票金额", "¥90,000.00");
  const invoiceSummary = drawer.locator('[data-ai-summary="orders.ledger.invoice.summary"]');
  const invoicePanel = invoiceSummary.locator("..");
  const invoiceCreate = drawer.locator('[data-ai-action="orders.ledger.invoice.create"]');
  await invoiceCreate.waitFor();
  assert.equal(await invoiceCreate.count(), 1, "the invoice stage must expose one top-right registration action");
  assert.equal(await invoiceCreate.innerText(), "登记开票");
  assert.equal(await invoiceCreate.isEnabled(), true, "invoice registration must be enabled while this order has balance");
  assert.equal(await invoicePanel.getByText(/^已发\s/, { exact: false }).count(), 0, "invoice header must not display shipment metrics");
  assert.equal(await invoicePanel.getByText(/^待发\s/, { exact: false }).count(), 0, "invoice header must not display shipment metrics");
  await assertFinanceSummary(invoiceSummary, {
    合同金额: "¥100,000.00",
    申请中: "¥0.00",
    已开票: "¥10,000.00",
    可开票: "¥90,000.00",
    已开比例: "10.00%",
  });

  await selectFinanceView(invoiceViews, "completed");
  const completedInvoiceTable = drawer.getByRole("table", { name: "当前订单已开票记录", exact: true });
  await completedInvoiceTable.waitFor();
  await completedInvoiceTable.getByText("INV-LEDGER-MATCH", { exact: true }).waitFor();
  assert.equal(await completedInvoiceTable.locator("tbody tr").count(), 1, "completed invoices must include only effective records for this order");
  assert.equal(await completedInvoiceTable.getByText("INV-LEDGER-VOID", { exact: true }).count(), 0, "void invoices must not appear in completed invoices");
  assert.equal(await completedInvoiceTable.getByText("INV-LEDGER-OTHER", { exact: true }).count(), 0, "another order must not leak into completed invoices");
  assert.equal(await invoiceCreate.count(), 0, "invoice registration must be hidden outside the pending view");

  await selectFinanceView(invoiceViews, "ledger");
  const invoiceTable = drawer.getByRole("table", { name: "当前订单开票流水", exact: true });
  await invoiceTable.waitFor();
  await invoiceTable.getByText("INV-LEDGER-MATCH", { exact: true }).waitFor();
  await invoiceTable.getByText("INV-LEDGER-VOID", { exact: true }).waitFor();
  assert.equal(await invoiceTable.locator("tbody tr").count(), 2, "invoice ledger must retain completed and void records for this order");
  assert.equal(await invoiceTable.getByText("INV-LEDGER-OTHER", { exact: true }).count(), 0, "another order must not leak into the invoice ledger");
  assert.equal(await invoiceCreate.count(), 0, "invoice registration must not appear in the ledger view");

  await selectFinanceView(invoiceViews, "pending");
  await invoiceCreate.waitFor();

  await invoiceCreate.click();
  let financeDrawer = page.getByRole("dialog", { name: `${customer.name} · 新增开票`, exact: true });
  await financeDrawer.waitFor();
  await financeDrawer.getByText("新增开票登记", { exact: true }).waitFor();
  await assertFinanceCreateDefaults(financeDrawer, "invoice");
  await assertDocumentLockedWithoutScroll(page, expectedScroll, "opening invoice registration from order detail");
  const financeClose = financeDrawer.getByRole("button", { name: "关闭", exact: true });
  await financeDrawer.getByLabel("说明", { exact: true }).fill("验证放弃修改焦点");
  await financeClose.click();
  let discardDialog = page.getByRole("alertdialog", { name: "是否放弃修改", exact: true });
  await discardDialog.waitFor();
  const continueEditing = discardDialog.getByRole("button", { name: "继续编辑", exact: true });
  const confirmDiscard = discardDialog.getByRole("button", { name: "确认放弃", exact: true });
  assert.equal(await continueEditing.evaluate((element) => document.activeElement === element), true, "discard confirmation must focus its safe action");
  await continueEditing.press("Shift+Tab");
  assert.equal(await confirmDiscard.evaluate((element) => document.activeElement === element), true, "Shift+Tab must wrap inside discard confirmation");
  await confirmDiscard.press("Tab");
  assert.equal(await continueEditing.evaluate((element) => document.activeElement === element), true, "Tab must wrap inside discard confirmation");
  await page.keyboard.press("Escape");
  await discardDialog.waitFor({ state: "detached" });
  await financeDrawer.waitFor();
  await assertFocusReturned(page, financeClose, "cancelling discard confirmation");
  await financeClose.click();
  discardDialog = page.getByRole("alertdialog", { name: "是否放弃修改", exact: true });
  await discardDialog.waitFor();
  await discardDialog.getByRole("button", { name: "确认放弃", exact: true }).click();
  await financeDrawer.waitFor({ state: "detached" });
  await assertFocusReturned(page, invoiceCreate, "discarding invoice registration");

  const scopedInvoiceGetsBeforeSave = countScopedFinanceGets("invoice-applications");
  await invoiceCreate.click();
  financeDrawer = page.getByRole("dialog", { name: `${customer.name} · 新增开票`, exact: true });
  await financeDrawer.waitFor();
  await financeDrawer.getByRole("spinbutton", {
    name: `${selectedContract.name}本次开票金额`,
    exact: true,
  }).fill("20000");
  const invoiceSaveResponse = page.waitForResponse((response) => {
    const url = new URL(response.url());
    return response.request().method() === "POST"
      && url.pathname.endsWith("/crm-parity/invoice-applications");
  });
  await financeDrawer.getByRole("button", { name: "保存开票申请", exact: true }).click();
  assert.equal((await invoiceSaveResponse).status(), 201, "invoice registration must persist successfully");
  await financeDrawer.waitFor({ state: "detached" });

  assert.equal(financeCreates.invoice.length, 1, "invoice registration must send exactly one create request");
  assert.equal(financeCreates.payment.length, 0, "invoice registration must not create a payment record");
  const invoicePayload = financeCreates.invoice[0];
  assert.equal(invoicePayload.customerId, customer.id, "invoice registration must keep the current order customer");
  assert.equal(String(invoicePayload.companyEntityId), String(company.id), "invoice registration must default the matching company entity");
  assert.deepEqual(
    invoicePayload.contractItems.map((item) => ({ contractId: item.contractId, amount: Number(item.amount) })),
    [{ contractId: selectedContract.id, amount: 20000 }],
    "invoice registration must bind only the current order",
  );

  assert.ok(
    countScopedFinanceGets("invoice-applications") > scopedInvoiceGetsBeforeSave,
    "saving an invoice must automatically reload the current order ledger",
  );
  await drawer.getByText("开票记录已保存", { exact: true }).waitFor();
  await assertFinanceSummary(invoiceSummary, {
    合同金额: "¥100,000.00",
    申请中: "¥20,000.00",
    已开票: "¥10,000.00",
    可开票: "¥70,000.00",
    已开比例: "10.00%",
  });
  await assertWorkflowFinanceProgress(stageList, {
    kind: "invoice",
    label: "开票",
    completedLabel: "已开票",
    completedAmount: "¥10,000.00",
    totalAmount: "¥100,000.00",
    percentage: "10.00%",
    reason: "a pending invoice application must not increase the issued amount in the workflow summary",
  });
  await assertTableCellByHeader(invoicePendingTable, "申请中金额", "¥20,000.00");
  await assertTableCellByHeader(invoicePendingTable, "待开票金额", "¥90,000.00");
  await assertTableCellByHeader(invoicePendingTable, "可开票金额", "¥70,000.00");
  await assertFinanceTabCounts(invoiceViews, {
    pending: { count: 1, unit: "项" },
    completed: { count: 1, unit: "条" },
    ledger: { count: 3, unit: "条" },
  });

  const createdInvoiceId = "CRM-INVOICE-LEDGER-CREATED-1";
  await selectFinanceView(invoiceViews, "completed");
  assert.equal(
    await completedInvoiceTable.getByText(createdInvoiceId, { exact: true }).count(),
    0,
    "a newly saved pending invoice application must not appear as an issued invoice",
  );
  assert.equal(await completedInvoiceTable.locator("tbody tr").count(), 1, "saving a pending application must not change completed invoice count");
  assert.equal(await invoiceCreate.count(), 0, "invoice registration must remain hidden in completed invoices");

  await selectFinanceView(invoiceViews, "ledger");
  const createdInvoiceRow = invoiceTable.getByRole("row", {
    name: `查看开票流水：${createdInvoiceId}`,
    exact: true,
  });
  await createdInvoiceRow.waitFor();
  assert.equal(await invoiceTable.locator("tbody tr").count(), 3, "invoice ledger must include the newly saved application");
  assert.equal(await invoiceCreate.count(), 0, "invoice registration must remain hidden in invoice ledger");

  await createdInvoiceRow.focus();
  await createdInvoiceRow.press("Enter");
  financeDrawer = page.getByRole("dialog", { name: `${customer.name} · 开票详情`, exact: true });
  await financeDrawer.waitFor();
  assert.equal(
    await financeDrawer.locator("form").evaluate((element) => element.inert),
    false,
    "saved invoice details must remain available to assistive technology",
  );
  await financeDrawer.getByRole("heading", { name: "记录信息", exact: true }).waitFor();
  assert.equal(
    await financeDrawer.getByRole("spinbutton", { name: `${selectedContract.name}本次开票金额`, exact: true }).inputValue(),
    "20000",
    "opening an invoice ledger row must show the saved order allocation",
  );
  await financeDrawer.getByRole("button", { name: "关闭", exact: true }).click();
  await financeDrawer.waitFor({ state: "detached" });
  await assertFocusReturned(page, createdInvoiceRow, "closing invoice ledger detail");

  const paymentTab = stageList.getByRole("tab", { name: /收款$/ });
  await paymentTab.click();
  await assertSelectedTab(stageList, paymentTab, "收款");
  const paymentViews = await assertFinanceViewTabs(page, drawer, "payment", {
    pending: { count: 1, unit: "项" },
    completed: { count: 1, unit: "条" },
    ledger: { count: 3, unit: "条" },
  }, expectedScroll);
  const paymentPendingTable = drawer.getByRole("table", { name: "当前订单收款待办", exact: true });
  await assertTableCellByHeader(paymentPendingTable, "待收款金额", "¥90,000.00");
  const paymentSummary = drawer.locator('[data-ai-summary="orders.ledger.payment.summary"]');
  const paymentPanel = paymentSummary.locator("..");
  const paymentCreate = drawer.locator('[data-ai-action="orders.ledger.payment.create"]');
  await paymentCreate.waitFor();
  assert.equal(await paymentCreate.count(), 1, "the payment stage must expose one top-right registration action");
  assert.equal(await paymentCreate.innerText(), "登记收款");
  assert.equal(await paymentCreate.isEnabled(), true, "payment registration must be enabled while this order has balance");
  assert.equal(await paymentPanel.getByText(/^已发\s/, { exact: false }).count(), 0, "payment header must not display shipment metrics");
  assert.equal(await paymentPanel.getByText(/^待发\s/, { exact: false }).count(), 0, "payment header must not display shipment metrics");
  await assertFinanceSummary(paymentSummary, {
    合同金额: "¥100,000.00",
    已收款: "¥10,000.00",
    待收款: "¥90,000.00",
    已收比例: "10.00%",
  });
  assert.equal(financeCreates.payment.length, 0, "switching to payment must not mirror the invoice write");

  await selectFinanceView(paymentViews, "completed");
  const completedPaymentTable = drawer.getByRole("table", { name: "当前订单已收款记录", exact: true });
  await completedPaymentTable.waitFor();
  await completedPaymentTable.getByText("PAY-LEDGER-MATCH", { exact: true }).waitFor();
  assert.equal(await completedPaymentTable.locator("tbody tr").count(), 1, "completed payments must include only effective allocations for this order");
  assert.equal(await completedPaymentTable.getByText("PAY-LEDGER-ZERO", { exact: true }).count(), 0, "zero order allocations must not appear as completed payments");
  assert.equal(await completedPaymentTable.getByText("PAY-LEDGER-VOID", { exact: true }).count(), 0, "void payments must not appear as completed payments");
  assert.equal(await completedPaymentTable.getByText("PAY-LEDGER-OTHER", { exact: true }).count(), 0, "another order must not leak into completed payments");
  assert.equal(await paymentCreate.count(), 0, "payment registration must be hidden outside the pending view");

  await selectFinanceView(paymentViews, "ledger");
  const paymentTable = drawer.getByRole("table", { name: "当前订单收款流水", exact: true });
  await paymentTable.waitFor();
  await paymentTable.getByText("PAY-LEDGER-MATCH", { exact: true }).waitFor();
  await paymentTable.getByText("PAY-LEDGER-ZERO", { exact: true }).waitFor();
  await paymentTable.getByText("PAY-LEDGER-VOID", { exact: true }).waitFor();
  assert.equal(await paymentTable.locator("tbody tr").count(), 3, "payment ledger must retain effective, zero-allocation, and void records for this order");
  assert.equal(await paymentTable.getByText("PAY-LEDGER-OTHER", { exact: true }).count(), 0, "another order must not leak into the payment ledger");
  assert.equal(await paymentCreate.count(), 0, "payment registration must not appear in the ledger view");

  await selectFinanceView(paymentViews, "pending");
  await paymentCreate.waitFor();

  await paymentCreate.click();
  financeDrawer = page.getByRole("dialog", { name: `${customer.name} · 新增收款`, exact: true });
  await financeDrawer.waitFor();
  await financeDrawer.getByText("新增收款登记", { exact: true }).waitFor();
  await assertFinanceCreateDefaults(financeDrawer, "payment");
  await financeDrawer.getByRole("button", { name: "关闭", exact: true }).click();
  await financeDrawer.waitFor({ state: "detached" });
  await assertFocusReturned(page, paymentCreate, "closing payment registration");

  const scopedPaymentGetsBeforeSave = countScopedFinanceGets("payment-records");
  await paymentCreate.click();
  financeDrawer = page.getByRole("dialog", { name: `${customer.name} · 新增收款`, exact: true });
  await financeDrawer.waitFor();
  await financeDrawer.getByRole("spinbutton", {
    name: `${selectedContract.name}本次收款金额`,
    exact: true,
  }).fill("25000");
  const paymentSaveResponse = page.waitForResponse((response) => {
    const url = new URL(response.url());
    return response.request().method() === "POST"
      && url.pathname.endsWith("/crm-parity/payment-records");
  });
  await financeDrawer.getByRole("button", { name: "保存收款", exact: true }).click();
  assert.equal((await paymentSaveResponse).status(), 201, "payment registration must persist successfully");
  await financeDrawer.waitFor({ state: "detached" });

  assert.equal(financeCreates.payment.length, 1, "payment registration must send exactly one create request");
  const paymentPayload = financeCreates.payment[0];
  assert.equal(paymentPayload.customerId, customer.id, "payment registration must keep the current order customer");
  assert.equal(String(paymentPayload.companyEntityId), String(company.id), "payment registration must default the matching company entity");
  assert.deepEqual(
    paymentPayload.contractItems.map((item) => ({ contractId: item.contractId, amount: Number(item.amount) })),
    [{ contractId: selectedContract.id, amount: 25000 }],
    "payment registration must bind only the current order",
  );

  assert.ok(
    countScopedFinanceGets("payment-records") > scopedPaymentGetsBeforeSave,
    "saving a payment must automatically reload the current order ledger with contractId and customerId",
  );
  await drawer.getByText(/的收款记录已保存$/, { exact: false }).waitFor();
  await assertFinanceSummary(paymentSummary, {
    合同金额: "¥100,000.00",
    已收款: "¥35,000.00",
    待收款: "¥65,000.00",
    已收比例: "35.00%",
  });
  await assertWorkflowFinanceProgress(stageList, {
    kind: "payment",
    label: "收款",
    completedLabel: "已收款",
    completedAmount: "¥35,000.00",
    totalAmount: "¥100,000.00",
    percentage: "35.00%",
    reason: "saving a ¥25,000.00 payment must raise the workflow summary from 10% to 35%",
  });
  await assertTableCellByHeader(paymentPendingTable, "待收款金额", "¥65,000.00");
  await assertFinanceTabCounts(paymentViews, {
    pending: { count: 1, unit: "项" },
    completed: { count: 2, unit: "条" },
    ledger: { count: 4, unit: "条" },
  });
  await assertFocusReturned(page, paymentCreate, "saving payment registration");

  const createdPaymentId = "CRM-PAYMENT-LEDGER-CREATED-1";
  await selectFinanceView(paymentViews, "completed");
  const createdCompletedPaymentRow = completedPaymentTable.getByRole("row", {
    name: `查看已收款记录：${createdPaymentId}`,
    exact: true,
  });
  await createdCompletedPaymentRow.waitFor();
  assert.equal(await completedPaymentTable.locator("tbody tr").count(), 2, "a newly saved payment must appear in completed payments");
  assert.equal(await completedPaymentTable.getByText("PAY-LEDGER-ZERO", { exact: true }).count(), 0, "zero allocations must remain excluded after another payment is saved");
  assert.equal(await completedPaymentTable.getByText("PAY-LEDGER-VOID", { exact: true }).count(), 0, "void records must remain excluded after another payment is saved");
  assert.equal(await paymentCreate.count(), 0, "payment registration must remain hidden in completed payments");

  await createdCompletedPaymentRow.focus();
  await createdCompletedPaymentRow.press("Enter");
  financeDrawer = page.getByRole("dialog", { name: `${customer.name} · 收款详情`, exact: true });
  await financeDrawer.waitFor();
  assert.equal(
    await financeDrawer.getByRole("spinbutton", { name: `${selectedContract.name}本次收款金额`, exact: true }).inputValue(),
    "25000",
    "opening the created payment must show its saved order allocation",
  );
  await financeDrawer.getByRole("button", { name: "关闭", exact: true }).click();
  await financeDrawer.waitFor({ state: "detached" });
  await assertFocusReturned(page, createdCompletedPaymentRow, "closing completed payment detail");

  await selectFinanceView(paymentViews, "ledger");
  const createdPaymentRow = paymentTable.getByRole("row", {
    name: `查看收款流水：${createdPaymentId}`,
    exact: true,
  });
  await createdPaymentRow.waitFor();
  assert.equal(await paymentTable.locator("tbody tr").count(), 4, "payment ledger must include the newly saved record");
  assert.equal(await paymentCreate.count(), 0, "payment registration must remain hidden in payment ledger");
  await createdPaymentRow.focus();
  await createdPaymentRow.press("Enter");
  financeDrawer = page.getByRole("dialog", { name: `${customer.name} · 收款详情`, exact: true });
  await financeDrawer.waitFor();
  const scopedPaymentGetsBeforeVoid = countScopedFinanceGets("payment-records");
  const voidPaymentTrigger = financeDrawer.getByRole("button", { name: "作废", exact: true });
  await voidPaymentTrigger.click();
  let paymentVoidConfirmation = page.getByRole("alertdialog", { name: "确认作废这条收款记录？", exact: true });
  await paymentVoidConfirmation.waitFor();
  const cancelVoidPayment = paymentVoidConfirmation.getByRole("button", { name: "取消", exact: true });
  const confirmVoidPayment = paymentVoidConfirmation.getByRole("button", { name: "确认作废", exact: true });
  assert.equal(await cancelVoidPayment.evaluate((element) => document.activeElement === element), true, "void confirmation must focus cancel first");
  await cancelVoidPayment.press("Shift+Tab");
  assert.equal(await confirmVoidPayment.evaluate((element) => document.activeElement === element), true, "void confirmation must trap backward Tab");
  await page.keyboard.press("Escape");
  await paymentVoidConfirmation.waitFor({ state: "detached" });
  await financeDrawer.waitFor();
  await assertFocusReturned(page, voidPaymentTrigger, "cancelling payment void confirmation");
  await voidPaymentTrigger.click();
  paymentVoidConfirmation = page.getByRole("alertdialog", { name: "确认作废这条收款记录？", exact: true });
  await paymentVoidConfirmation.waitFor();
  const paymentVoidResponse = page.waitForResponse((response) => {
    const url = new URL(response.url());
    return response.request().method() === "PUT"
      && url.pathname.endsWith(`/crm-parity/payment-records/${createdPaymentId}`);
  });
  await paymentVoidConfirmation.getByRole("button", { name: "确认作废", exact: true }).click();
  assert.equal((await paymentVoidResponse).status(), 200, "voiding a payment must persist successfully");
  await financeDrawer.waitFor({ state: "detached" });

  assert.deepEqual(
    financeUpdates.payment,
    [{ id: createdPaymentId, payload: { status: "已作废" } }],
    "voiding the created payment must update only that record",
  );
  await createdPaymentRow.waitFor();
  await createdPaymentRow.getByText("已作废", { exact: true }).waitFor();
  assert.equal(await paymentTable.locator("tbody tr").count(), 4, "voided payment must remain in the ledger");
  assert.ok(
    countScopedFinanceGets("payment-records") > scopedPaymentGetsBeforeVoid,
    "voiding a payment must automatically reload the current order ledger with contractId and customerId",
  );
  await assertFinanceSummary(paymentSummary, {
    合同金额: "¥100,000.00",
    已收款: "¥10,000.00",
    待收款: "¥90,000.00",
    已收比例: "10.00%",
  });
  await assertWorkflowFinanceProgress(stageList, {
    kind: "payment",
    label: "收款",
    completedLabel: "已收款",
    completedAmount: "¥10,000.00",
    totalAmount: "¥100,000.00",
    percentage: "10.00%",
    reason: "voiding the ¥25,000.00 payment must remove it from the workflow summary",
  });
  await assertFinanceTabCounts(paymentViews, {
    pending: { count: 1, unit: "项" },
    completed: { count: 1, unit: "条" },
    ledger: { count: 4, unit: "条" },
  });
  await assertFocusReturned(page, createdPaymentRow, "voiding created payment detail");

  await selectFinanceView(paymentViews, "completed");
  assert.equal(await completedPaymentTable.getByText(createdPaymentId, { exact: true }).count(), 0, "a voided payment must leave completed payments immediately");
  assert.equal(await completedPaymentTable.locator("tbody tr").count(), 1, "voiding a payment must restore the effective completed count");
  assert.equal(await paymentCreate.count(), 0, "payment registration must remain hidden in completed payments after a void");

  await selectFinanceView(paymentViews, "pending");
  await assertTableCellByHeader(paymentPendingTable, "待收款金额", "¥90,000.00");
  await paymentCreate.waitFor();
  await selectFinanceView(paymentViews, "ledger");

  const voidPaymentRow = paymentTable.getByRole("row", {
    name: "查看收款流水：PAY-LEDGER-VOID",
    exact: true,
  });
  await voidPaymentRow.focus();
  await voidPaymentRow.press(" ");
  financeDrawer = page.getByRole("dialog", { name: `${customer.name} · 收款详情`, exact: true });
  await financeDrawer.waitFor();
  await financeDrawer.getByText("已作废", { exact: true }).waitFor();
  await financeDrawer.getByRole("button", { name: "关闭", exact: true }).click();
  await financeDrawer.waitFor({ state: "detached" });
  await assertFocusReturned(page, voidPaymentRow, "closing void payment ledger detail");

  await invoiceTab.click();
  await assertSelectedTab(stageList, invoiceTab, "开票");
  await assertFinanceViewSelection(invoiceViews, "pending");
  await assertFinanceSummary(invoiceSummary, {
    申请中: "¥20,000.00",
    已开票: "¥10,000.00",
    可开票: "¥70,000.00",
  });
  await selectFinanceView(invoiceViews, "ledger");
  await createdInvoiceRow.waitFor();
  assert.equal(
    await invoiceTable.getByText("PAY-LEDGER-MATCH", { exact: true }).count(),
    0,
    "payment records must not leak into the invoice stage",
  );

  await assertDocumentLockedWithoutScroll(page, expectedScroll, "using order finance actions");
}

async function assertOrderExpenseActions(page, drawer, stageList, expectedScroll) {
  const expenseTab = stageList.getByRole("tab", { name: /费用$/ });
  await expenseTab.click();
  await assertSelectedTab(stageList, expenseTab, "费用");

  const expenseViews = await assertFinanceViewTabs(page, drawer, "expense", {
    pending: { count: 1, unit: "项" },
    completed: { count: 1, unit: "条" },
    ledger: { count: 3, unit: "条" },
  }, expectedScroll);
  const pendingTable = drawer.getByRole("table", { name: "当前订单费用待办", exact: true });
  await assertTableCellByHeader(pendingTable, "已登记费用", "¥3,000.00");

  const expenseSummary = drawer.locator('[data-ai-summary="orders.ledger.expense.summary"]');
  const expenseCreate = drawer.locator('[data-ai-action="orders.ledger.expense.create"]');
  await expenseCreate.waitFor();
  assert.equal(await expenseCreate.count(), 1, "the expense stage must expose one top-right registration action");
  assert.equal(await expenseCreate.innerText(), "登记费用");
  assert.equal(await expenseCreate.isEnabled(), true, "expense registration must be available from the pending view");
  await assertFinanceSummary(expenseSummary, {
    订单分摊: "¥3,000.00",
    已登记记录: "1 条",
    费用流水: "3 条",
  });

  await selectFinanceView(expenseViews, "completed");
  const completedTable = drawer.getByRole("table", { name: "当前订单已登记费用", exact: true });
  await completedTable.waitFor();
  await completedTable.getByText("费用流水-匹配订单", { exact: true }).waitFor();
  assert.equal(await completedTable.locator("tbody tr").count(), 1, "registered expenses must include only effective positive allocations for this order");
  assert.equal(await completedTable.getByText("费用流水-已作废", { exact: true }).count(), 0, "void expenses must not appear in registered expenses");
  assert.equal(await completedTable.getByText("费用流水-零分摊", { exact: true }).count(), 0, "zero order allocations must not appear as registered expenses");
  assert.equal(await completedTable.getByText("费用流水-其他订单", { exact: true }).count(), 0, "another order must not leak into registered expenses");
  assert.equal(await expenseCreate.count(), 0, "expense registration must be hidden outside the pending view");

  const completedRow = completedTable.getByRole("row", {
    name: "查看已登记费用：费用流水-匹配订单",
    exact: true,
  });
  await completedRow.focus();
  await completedRow.press("Enter");
  let expenseDrawer = page.getByRole("dialog", { name: "费用流水-匹配订单", exact: true });
  await expenseDrawer.waitFor();
  await expenseDrawer.getByRole("heading", { name: "费用信息", exact: true }).waitFor();
  assert.equal(
    await expenseDrawer.getByLabel("费用名称", { exact: true }).inputValue(),
    "费用流水-匹配订单",
    "opening a registered expense must show that exact record",
  );
  await expenseDrawer.getByRole("button", { name: "关闭费用详情", exact: true }).click();
  await expenseDrawer.waitFor({ state: "detached" });
  await assertFocusReturned(page, completedRow, "closing registered expense detail");

  await selectFinanceView(expenseViews, "ledger");
  const ledgerTable = drawer.getByRole("table", { name: "当前订单费用流水", exact: true });
  await ledgerTable.waitFor();
  await ledgerTable.getByText("费用流水-匹配订单", { exact: true }).waitFor();
  await ledgerTable.getByText("费用流水-已作废", { exact: true }).waitFor();
  await ledgerTable.getByText("费用流水-零分摊", { exact: true }).waitFor();
  assert.equal(await ledgerTable.locator("tbody tr").count(), 3, "expense ledger must retain effective, void, and zero-allocation records for this order");
  assert.equal(await ledgerTable.getByText("费用流水-其他订单", { exact: true }).count(), 0, "another order must not leak into the expense ledger");
  assert.equal(await expenseCreate.count(), 0, "expense registration must not appear in the ledger view");

  const voidExpenseRow = ledgerTable.getByRole("row", {
    name: "查看费用流水：费用流水-已作废",
    exact: true,
  });
  await voidExpenseRow.focus();
  await voidExpenseRow.press(" ");
  expenseDrawer = page.getByRole("dialog", { name: "费用流水-已作废", exact: true });
  await expenseDrawer.waitFor();
  await waitForExactText(expenseDrawer.locator('[data-ai-state="expense.record.status"]'), "已作废");
  await expenseDrawer.getByRole("button", { name: "关闭费用详情", exact: true }).click();
  await expenseDrawer.waitFor({ state: "detached" });
  await assertFocusReturned(page, voidExpenseRow, "closing void expense ledger detail");

  await selectFinanceView(expenseViews, "pending");
  await expenseCreate.waitFor();
  await expenseCreate.click();
  expenseDrawer = page.getByRole("dialog", { name: "新增费用", exact: true });
  await expenseDrawer.waitFor();
  assert.equal(
    await expenseDrawer.getByLabel("我司主体", { exact: true }).inputValue(),
    company.companyName,
    "expense registration must default to the current order company entity",
  );
  assert.equal(
    await expenseDrawer.getByLabel("第1条分摊精度", { exact: true }).inputValue(),
    "合同",
    "expense registration must default its allocation to contract level",
  );
  assert.match(
    await expenseDrawer.getByLabel("第1条分摊目标", { exact: true }).inputValue(),
    new RegExp(selectedContract.contractNo),
    "expense registration must bind the current order",
  );
  assert.equal(
    await expenseDrawer.getByText(otherContract.contractNo, { exact: true }).count(),
    0,
    "expense registration must not bind another order",
  );
  await assertDocumentLockedWithoutScroll(page, expectedScroll, "opening expense registration from order detail");
  await expenseDrawer.getByRole("textbox", { name: "费用名称", exact: true }).fill("费用流水-新登记");
  await expenseDrawer.getByRole("spinbutton", { name: "费用总金额（元）", exact: true }).fill("2000");
  await expenseDrawer.getByRole("spinbutton", { name: "第1条分摊金额", exact: true }).fill("2000");
  const scopedExpenseGetsBeforeCreate = countScopedExpenseGets();
  await expenseDrawer.getByRole("button", { name: "保存", exact: true }).click();
  await expenseDrawer.waitFor({ state: "detached" });
  await assertFocusReturned(page, expenseCreate, "closing expense registration");
  assert.equal(expenseCreates.length, 1, "expense registration must create exactly one local expense record");
  assert.ok(countScopedExpenseGets() > scopedExpenseGetsBeforeCreate, "saving an expense must refresh its order ledger with an exact contractId");
  await drawer.getByText(/的费用记录已保存$/, { exact: false }).waitFor();
  await assertExpenseWorkflowAmount(stageList, "¥5,000.00", "creating a ¥2,000.00 expense must update the workflow amount immediately");
  await assertFinanceSummary(expenseSummary, {
    订单分摊: "¥5,000.00",
    已登记记录: "2 条",
    费用流水: "4 条",
  });
  await assertFinanceTabCounts(expenseViews, {
    pending: { count: 1, unit: "项" },
    completed: { count: 2, unit: "条" },
    ledger: { count: 4, unit: "条" },
  });

  await selectFinanceView(expenseViews, "completed");
  const createdExpenseRow = completedTable.getByRole("row", {
    name: "查看已登记费用：费用流水-新登记",
    exact: true,
  });
  await createdExpenseRow.click();
  expenseDrawer = page.getByRole("dialog", { name: "费用流水-新登记", exact: true });
  await expenseDrawer.waitFor();
  await expenseDrawer.getByRole("button", { name: "编辑", exact: true }).click();
  await expenseDrawer.getByRole("spinbutton", { name: "费用总金额（元）", exact: true }).fill("2500");
  await expenseDrawer.getByRole("spinbutton", { name: "第1条分摊金额", exact: true }).fill("2500");
  const scopedExpenseGetsBeforeUpdate = countScopedExpenseGets();
  await expenseDrawer.getByRole("button", { name: "保存", exact: true }).click();
  await expenseDrawer.waitFor({ state: "detached" });
  assert.equal(expenseUpdates.length, 1, "editing a registered expense must update that exact record once");
  assert.ok(countScopedExpenseGets() > scopedExpenseGetsBeforeUpdate, "editing an expense must refresh the exact order ledger");
  await assertExpenseWorkflowAmount(stageList, "¥5,500.00", "editing the expense allocation to ¥2,500.00 must update the workflow amount immediately");

  const updatedExpenseRow = completedTable.getByRole("row", {
    name: "查看已登记费用：费用流水-新登记",
    exact: true,
  });
  await updatedExpenseRow.click();
  expenseDrawer = page.getByRole("dialog", { name: "费用流水-新登记", exact: true });
  await expenseDrawer.getByRole("button", { name: "删除", exact: true }).click();
  const deleteConfirmation = page.getByRole("alertdialog", { name: "确认删除这条费用记录？", exact: true });
  await deleteConfirmation.waitFor();
  const scopedExpenseGetsBeforeDelete = countScopedExpenseGets();
  await deleteConfirmation.getByRole("button", { name: "确认删除", exact: true }).click();
  await expenseDrawer.waitFor({ state: "detached" });
  assert.deepEqual(expenseDeletes, ["CRM-EXPENSE-LEDGER-CREATED-1"], "deleting must target the newly registered expense");
  assert.ok(countScopedExpenseGets() > scopedExpenseGetsBeforeDelete, "deleting an expense must refresh the exact order ledger");
  await assertExpenseWorkflowAmount(stageList, "¥3,000.00", "deleting the expense must remove its amount from the workflow immediately");
  await assertFinanceSummary(expenseSummary, {
    订单分摊: "¥3,000.00",
    已登记记录: "1 条",
    费用流水: "3 条",
  });
  await assertFinanceTabCounts(expenseViews, {
    pending: { count: 1, unit: "项" },
    completed: { count: 1, unit: "条" },
    ledger: { count: 3, unit: "条" },
  });

  await assertDocumentLockedWithoutScroll(page, expectedScroll, "using order expense actions");
}

function financeViewLocators(drawer, kind) {
  const viewMeta = {
    invoice: {
      noun: "开票",
      definitions: [
        { key: "pending", label: "待开票" },
        { key: "completed", label: "已开票" },
        { key: "ledger", label: "开票流水" },
      ],
    },
    payment: {
      noun: "收款",
      definitions: [
        { key: "pending", label: "待收款" },
        { key: "completed", label: "已收款" },
        { key: "ledger", label: "收款流水" },
      ],
    },
    expense: {
      noun: "费用",
      definitions: [
        { key: "pending", label: "待登记" },
        { key: "completed", label: "已登记" },
        { key: "ledger", label: "费用流水" },
      ],
    },
  }[kind];
  assert.ok(viewMeta, `unsupported business ledger kind: ${kind}`);
  const { noun, definitions } = viewMeta;
  const tablist = drawer.getByRole("tablist", { name: `${noun}视图`, exact: true });
  return {
    kind,
    noun,
    definitions,
    tablist,
    tabs: Object.fromEntries(definitions.map(({ key, label }) => [
      key,
      tablist.getByRole("tab", { name: label, exact: true }),
    ])),
    panel: drawer.locator(`#order-${kind}-view-panel`),
  };
}

async function assertFinanceViewTabs(page, drawer, kind, expectedCounts, expectedScroll) {
  const controls = financeViewLocators(drawer, kind);
  await controls.tablist.waitFor();
  await controls.panel.waitFor();
  assert.equal(await controls.tablist.getAttribute("aria-orientation"), "horizontal", `${controls.noun} views must use a horizontal tablist`);
  assert.deepEqual(
    await controls.tablist.getByRole("tab").evaluateAll((elements) => elements.map((element) => element.getAttribute("aria-label"))),
    controls.definitions.map((view) => view.label),
    `${controls.noun} views must expose pending, completed, and ledger tabs in order`,
  );
  assert.equal(await controls.panel.getAttribute("role"), "tabpanel", `${controls.noun} content must expose a tabpanel`);

  for (const { key } of controls.definitions) {
    const tab = controls.tabs[key];
    const expectedTabId = `order-${kind}-view-tab-${key}`;
    assert.equal(await tab.getAttribute("id"), expectedTabId, `${controls.noun} ${key} tab must keep its stable id`);
    assert.equal(await tab.getAttribute("aria-controls"), `order-${kind}-view-panel`, `${controls.noun} ${key} tab must control the shared panel`);
    assert.equal(await tab.getAttribute("data-ai-action"), `orders.ledger.${kind}.view.${key}`, `${controls.noun} ${key} tab must keep its business locator`);
  }

  await assertFinanceViewSelection(controls, "pending");
  await assertFinanceTabCounts(controls, expectedCounts);

  const stageBody = drawer.locator('[data-ai-component="sales-order-detail-stage-body"]');
  const originalStageScroll = await stageBody.evaluate((element) => element.scrollTop);
  await stageBody.evaluate((element) => {
    const maxScroll = Math.max(0, element.scrollHeight - element.clientHeight);
    element.scrollTop = Math.min(maxScroll, Math.max(element.scrollTop, 96));
  });
  await controls.tabs.pending.evaluate((element) => element.focus({ preventScroll: true }));
  const keyboardScroll = {
    document: await documentScrollState(page),
    drawer: await stageBody.evaluate((element) => element.scrollTop),
  };

  await page.keyboard.press("ArrowRight");
  await assertFinanceViewSelection(controls, "completed", true);
  await assertFinanceKeyboardScrollState(page, stageBody, keyboardScroll, `${controls.noun} ArrowRight`);
  await page.keyboard.press("End");
  await assertFinanceViewSelection(controls, "ledger", true);
  await assertFinanceKeyboardScrollState(page, stageBody, keyboardScroll, `${controls.noun} End`);
  await page.keyboard.press("Home");
  await assertFinanceViewSelection(controls, "pending", true);
  await assertFinanceKeyboardScrollState(page, stageBody, keyboardScroll, `${controls.noun} Home`);
  await page.keyboard.press("ArrowLeft");
  await assertFinanceViewSelection(controls, "ledger", true);
  await assertFinanceKeyboardScrollState(page, stageBody, keyboardScroll, `${controls.noun} ArrowLeft wrap`);
  await page.keyboard.press("ArrowRight");
  await assertFinanceViewSelection(controls, "pending", true);
  await assertFinanceKeyboardScrollState(page, stageBody, keyboardScroll, `${controls.noun} ArrowRight wrap`);

  await stageBody.evaluate((element, scrollTop) => {
    element.scrollTop = scrollTop;
  }, originalStageScroll);
  await assertDocumentLockedWithoutScroll(page, expectedScroll, `using ${controls.noun} view keyboard navigation`);
  return controls;
}

async function assertFinanceViewSelection(controls, selectedKey, expectFocus = false) {
  const selectedTab = controls.tabs[selectedKey];
  await selectedTab.evaluate(async (element) => {
    for (let attempt = 0; attempt < 30 && element.getAttribute("aria-selected") !== "true"; attempt += 1) {
      await new Promise((resolve) => requestAnimationFrame(resolve));
    }
  });
  for (const { key } of controls.definitions) {
    const selected = key === selectedKey;
    assert.equal(await controls.tabs[key].getAttribute("aria-selected"), String(selected), `${controls.noun} ${key} selection must be exposed`);
    assert.equal(await controls.tabs[key].getAttribute("tabindex"), selected ? "0" : "-1", `${controls.noun} ${key} tab must follow roving tabindex`);
  }
  assert.equal(await controls.tablist.locator('[role="tab"][aria-selected="true"]').count(), 1, `${controls.noun} views must have exactly one selected tab`);
  assert.equal(
    await controls.panel.getAttribute("aria-labelledby"),
    `order-${controls.kind}-view-tab-${selectedKey}`,
    `${controls.noun} panel must be labelled by its selected tab`,
  );
  if (expectFocus) {
    assert.equal(await selectedTab.evaluate((element) => document.activeElement === element), true, `${controls.noun} ${selectedKey} keyboard selection must retain focus`);
  }
}

async function selectFinanceView(controls, key) {
  await controls.tabs[key].click();
  await controls.tabs[key].evaluate(async (element) => {
    for (let attempt = 0; attempt < 30 && element.getAttribute("aria-selected") !== "true"; attempt += 1) {
      await new Promise((resolve) => requestAnimationFrame(resolve));
    }
  });
  for (const { key: candidateKey } of controls.definitions) {
    assert.equal(
      await controls.tabs[candidateKey].getAttribute("aria-selected"),
      String(candidateKey === key),
      `${controls.noun} ${key} click must leave exactly the requested view selected`,
    );
  }
  assert.equal(await controls.tablist.locator('[role="tab"][aria-selected="true"]').count(), 1, `${controls.noun} views must keep one selected tab after click`);
  assert.equal(await controls.panel.getAttribute("aria-labelledby"), `order-${controls.kind}-view-tab-${key}`);
}

async function assertFinanceTabCounts(controls, expectedCounts) {
  for (const { key } of controls.definitions) {
    const expected = expectedCounts[key];
    assert.ok(expected, `${controls.noun} ${key} count expectation is required`);
    const descriptionId = `order-${controls.kind}-view-count-${key}`;
    const tab = controls.tabs[key];
    assert.equal(await tab.getAttribute("aria-describedby"), descriptionId, `${controls.noun} ${key} count must be programmatically described`);
    const description = tab.locator(`#${descriptionId}`);
    const visibleCount = tab.locator('span[aria-hidden="true"]');
    await waitForExactText(description, `共 ${expected.count} ${expected.unit}`);
    await waitForExactText(visibleCount, String(expected.count));
    assert.equal(await visibleCount.count(), 1, `${controls.noun} ${key} must expose one visible count badge`);
  }
}

async function assertFinanceKeyboardScrollState(page, stageBody, expected, action) {
  assert.deepEqual(await documentScrollState(page), expected.document, `${action} must not move the document`);
  assert.equal(await stageBody.evaluate((element) => element.scrollTop), expected.drawer, `${action} must not move the order detail body`);
}

async function assertTableCellByHeader(table, headerName, expectedValue) {
  await table.waitFor();
  const headers = await table.getByRole("columnheader").allTextContents();
  const columnIndex = headers.findIndex((header) => header.trim() === headerName);
  assert.notEqual(columnIndex, -1, `${headerName} must remain a named table column`);
  const row = table.locator("tbody tr").first();
  await row.waitFor();
  const cell = row.getByRole("cell").nth(columnIndex);
  await waitForExactText(cell, expectedValue);
}

async function waitForExactText(locator, expectedValue) {
  await locator.waitFor();
  await locator.evaluate(async (element, expected) => {
    for (let attempt = 0; attempt < 60 && element.textContent.trim() !== expected; attempt += 1) {
      await new Promise((resolve) => requestAnimationFrame(resolve));
    }
  }, expectedValue);
  assert.equal((await locator.textContent()).trim(), expectedValue);
}

async function assertFinanceCreateDefaults(financeDrawer, kind) {
  const noun = kind === "payment" ? "收款" : "开票";
  assert.equal(
    await financeDrawer.getByLabel("选择客户", { exact: true }).inputValue(),
    customer.name,
    `${noun} registration must default to the current order customer`,
  );
  assert.equal(
    await financeDrawer.getByLabel("我方主体", { exact: true }).inputValue(),
    company.companyName,
    `${noun} registration must default to the current order company entity`,
  );
  assert.equal(await financeDrawer.getByText("1 份", { exact: true }).count(), 1, `${noun} registration must bind exactly one order`);
  assert.equal(await financeDrawer.getByText(selectedContract.contractNo, { exact: true }).count(), 1, `${noun} registration must display the current order number`);
  assert.equal(await financeDrawer.getByText(otherContract.contractNo, { exact: true }).count(), 0, `${noun} registration must not bind another customer order`);
  assert.equal(
    await financeDrawer.getByRole("spinbutton", { name: `${selectedContract.name}本次${noun}金额`, exact: true }).count(),
    1,
    `${noun} registration must expose an amount field for the current order`,
  );
}

async function assertFinanceSummary(summary, expectedMetrics) {
  await summary.waitFor();
  for (const [label, expectedValue] of Object.entries(expectedMetrics)) {
    const metric = summary.locator(":scope > div").filter({ hasText: label }).first();
    const value = metric.locator("dd");
    await value.waitFor();
    await value.evaluate(async (element, expected) => {
      for (let attempt = 0; attempt < 30 && element.textContent.trim() !== expected; attempt += 1) {
        await new Promise((resolve) => requestAnimationFrame(resolve));
      }
    }, expectedValue);
    assert.equal((await value.textContent()).trim(), expectedValue, `${label} summary must equal ${expectedValue}`);
  }
}

async function assertWorkflowFinanceProgress(stageList, {
  kind,
  label,
  completedLabel,
  completedAmount,
  totalAmount,
  percentage,
  status = "进行中",
  state = "current",
  reason,
}) {
  const stage = stageList.locator(`[data-workflow-stage="${kind}"]`);
  await assertWorkflowStageStatus(stage, label, status, state, reason);
  const region = stage.getByRole("region", { name: `订单${label}进度`, exact: true });
  const summary = region.locator(`[data-ai-field="orders.${kind}.progress-summary"]`);
  const primary = summary.locator(".contract-workflow__progress-primary");
  const percentageLine = summary.locator(".contract-workflow__progress-percentage");
  const expectedPrimary = `${completedAmount}/${totalAmount}`;
  const expectedPercentage = `（${percentage}）`;

  await summary.waitFor();
  await summary.evaluate(async (element, expected) => {
    for (let attempt = 0; attempt < 120; attempt += 1) {
      const primaryText = element.querySelector(".contract-workflow__progress-primary")?.textContent?.trim();
      const percentageText = element.querySelector(".contract-workflow__progress-percentage")?.textContent?.trim();
      if (primaryText === expected.primary && percentageText === expected.percentage) return;
      await new Promise((resolve) => requestAnimationFrame(resolve));
    }
  }, { primary: expectedPrimary, percentage: expectedPercentage });

  assert.equal((await primary.textContent()).trim(), expectedPrimary, reason);
  assert.equal((await percentageLine.textContent()).trim(), expectedPercentage, reason);
  const accessibleDescription = await summary.getAttribute("aria-label");
  for (const expectedPart of [completedLabel, completedAmount, "合同总金额", totalAmount, percentage]) {
    assert.ok(
      accessibleDescription?.includes(expectedPart),
      `${reason}; the accessible summary must include ${expectedPart}`,
    );
  }

  const layout = await summary.evaluate((element) => {
    const primaryBox = element.querySelector(".contract-workflow__progress-primary")?.getBoundingClientRect();
    const percentageBox = element.querySelector(".contract-workflow__progress-percentage")?.getBoundingClientRect();
    return {
      clientWidth: element.clientWidth,
      scrollWidth: element.scrollWidth,
      primary: primaryBox && { top: primaryBox.top, bottom: primaryBox.bottom },
      percentage: percentageBox && { top: percentageBox.top, bottom: percentageBox.bottom },
    };
  });
  assert.ok(layout.primary && layout.percentage, `${reason}; both workflow summary lines must be measurable`);
  assert.ok(
    layout.primary.bottom <= layout.percentage.top + 1,
    `${reason}; the amount ratio must be on the first line and the percentage on the second line`,
  );
  assert.ok(
    layout.scrollWidth <= layout.clientWidth + 1,
    `${reason}; the workflow summary must not overflow its one-seventh stage column`,
  );
}

async function assertExpenseWorkflowAmount(stageList, expectedAmount, reason) {
  const stage = stageList.locator('[data-workflow-stage="expense"]');
  await assertWorkflowStageStatus(stage, "费用", "进行中", "current", reason);
  const region = stage.getByRole("region", { name: "订单费用进度", exact: true });
  const summary = region.locator('[data-ai-field="orders.expense.amount-summary"]');
  const primary = summary.locator(".contract-workflow__progress-primary");
  await waitForExactText(primary, expectedAmount);
  assert.equal(await summary.locator(".contract-workflow__progress-percentage").count(), 0, `${reason}; expense amount must remain a single line`);
  assert.ok((await summary.getAttribute("aria-label"))?.includes(`费用金额 ${expectedAmount}`), `${reason}; the accessible label must include the amount`);
}

async function assertWorkflowStageStatus(stage, label, status, state, reason) {
  const tab = stage.getByRole("tab", { name: label, exact: true });
  const statusBadge = stage.locator(".contract-workflow__status");
  await waitForExactText(statusBadge, status);
  assert.equal(await tab.getAttribute("data-workflow-state"), state, `${reason}; ${label} must expose its ${state} state`);
  assert.equal(
    await tab.getAttribute("aria-describedby"),
    await statusBadge.getAttribute("id"),
    `${reason}; ${label} status must be associated with its tab`,
  );
}

function countScopedFinanceGets(resource) {
  return requestLog.filter((request) => (
    request.method === "GET"
    && request.resource === resource
    && request.search.contractId === selectedContract.id
    && request.search.customerId === customer.id
  )).length;
}

function countScopedExpenseGets() {
  return requestLog.filter((request) => (
    request.method === "GET"
    && request.resource === "expense-records"
    && request.search.contractId === selectedContract.id
  )).length;
}

async function assertFocusReturned(page, target, action) {
  const targetHandle = await target.elementHandle();
  assert.ok(targetHandle, `${action} target must remain mounted`);
  const restored = await page.waitForFunction(
    (element) => document.activeElement === element,
    targetHandle,
    { timeout: 1500 },
  ).then(() => true, () => false);
  if (restored) return;
  focusRestorationFailures.push(await page.evaluate((actionLabel) => {
    const active = document.activeElement;
    return {
      action: actionLabel,
      activeTag: active?.tagName || "",
      activeText: active?.textContent?.trim?.().slice(0, 120) || "",
      activeLabel: active?.getAttribute?.("aria-label") || "",
      activeAction: active?.getAttribute?.("data-ai-action") || "",
    };
  }, action));
}

async function assertSelectedTab(stageList, tab, label) {
  await tab.evaluate(async (element) => {
    for (let attempt = 0; attempt < 20 && element.getAttribute("aria-selected") !== "true"; attempt += 1) {
      await new Promise((resolve) => requestAnimationFrame(resolve));
    }
  });
  assert.equal(await tab.getAttribute("aria-selected"), "true", `${label} must become the selected order stage`);
  const selectedTabs = stageList.locator('[role="tab"][aria-selected="true"]');
  await selectedTabs.first().waitFor();
  assert.equal(
    await selectedTabs.count(),
    1,
    "exactly one order stage must be selected",
  );
}

async function assertArchiveLifecycle(page, drawer, stageList, expectedScroll) {
  const underlyingDrawer = page.locator('aside[aria-labelledby="order-drawer-title"]');
  const workflow = drawer.getByRole("region", { name: "订单业务状态", exact: true });
  const archiveStage = workflow.locator('[data-workflow-stage="archive"]');
  const archiveStatus = archiveStage.locator(".contract-workflow__status");
  const selectedStageBefore = await selectedWorkflowStageKey(stageList);
  const writesBefore = archiveWrites.length;

  await waitForExactText(archiveStatus, "未归档");
  let archiveAction = archiveStage.getByRole("button", { name: "归档当前订单", exact: true });
  await archiveAction.waitFor();
  assert.equal(await archiveAction.getAttribute("aria-pressed"), "false", "an active order must expose its unarchived state");
  assert.equal(await archiveAction.getAttribute("aria-disabled"), "false", "an editable order must allow opening archive confirmation");

  await archiveAction.click();
  let confirmDialog = page.getByRole("alertdialog", { name: "确认归档订单", exact: true });
  await confirmDialog.waitFor();
  assert.equal(await underlyingDrawer.getAttribute("inert"), "", "archive confirmation must make the underlying order drawer inert");
  await confirmDialog.getByText("归档后，订单将标记为已归档，已有业务数据仍会完整保留。", { exact: true }).waitFor();
  assert.equal(archiveWrites.length, writesBefore, "opening archive confirmation must not send a mutation");
  await confirmDialog.getByRole("button", { name: "取消", exact: true }).click();
  await confirmDialog.waitFor({ state: "detached" });
  assert.equal(await underlyingDrawer.getAttribute("inert"), null, "closing archive confirmation must reactivate the order drawer");
  assert.equal(archiveWrites.length, writesBefore, "cancelling archive confirmation must send zero mutations");
  await waitForExactText(archiveStatus, "未归档");
  assert.equal(await selectedWorkflowStageKey(stageList), selectedStageBefore, "cancelling archive must preserve the current business view");
  assert.equal(await archiveAction.evaluate((element) => document.activeElement === element), true, "cancelling archive must restore focus to its trigger");

  const archiveRevision = selectedContract.updatedAt;
  const archiveResponse = waitForContractWorkflowResponse(page, selectedContract.id, "archive_contract");
  await archiveAction.click();
  confirmDialog = page.getByRole("alertdialog", { name: "确认归档订单", exact: true });
  await confirmDialog.waitFor();
  await confirmDialog.getByRole("button", { name: "确认归档订单", exact: true }).click();
  assert.equal((await archiveResponse).ok(), true, "archive confirmation must receive a successful response");
  await confirmDialog.waitFor({ state: "detached" });
  assert.equal(archiveWrites.length, writesBefore + 1, "one archive confirmation must send exactly one mutation");
  assert.deepEqual(
    archiveWrites.at(-1),
    { updatedAt: archiveRevision, action: "archive_contract" },
    "archive must use the dedicated contract workflow action and current revision",
  );
  assert.equal(selectedContract.archived, true, "the archive response must mark the contract as archived");
  assert.equal(selectedContract.archivedAt, "2099-03-01T10:00:00+08:00", "the archive response must retain its archive timestamp");
  assert.equal(selectedContract.archivedBy, "ledger-admin", "the archive response must retain the actor id");
  assert.equal(selectedContract.archivedByName, "流水验收管理员", "the archive response must retain the readable actor name");
  await waitForExactText(archiveStatus, "已归档");
  const unarchiveAction = archiveStage.getByRole("button", { name: "取消归档当前订单", exact: true });
  await unarchiveAction.waitFor();
  assert.equal(await unarchiveAction.getAttribute("aria-pressed"), "true", "an archived order must expose its pressed state");
  assert.equal(await selectedWorkflowStageKey(stageList), selectedStageBefore, "archiving must not switch the current business view");
  await assertDocumentLockedWithoutScroll(page, expectedScroll, "archiving an order");

  const unarchiveRevision = selectedContract.updatedAt;
  const unarchiveResponse = waitForContractWorkflowResponse(page, selectedContract.id, "unarchive_contract");
  await unarchiveAction.click();
  confirmDialog = page.getByRole("alertdialog", { name: "确认取消归档", exact: true });
  await confirmDialog.waitFor();
  await confirmDialog.getByText("取消后，订单恢复为未归档状态，已有业务数据不会变化。", { exact: true }).waitFor();
  await confirmDialog.getByRole("button", { name: "确认取消归档", exact: true }).click();
  assert.equal((await unarchiveResponse).ok(), true, "unarchive confirmation must receive a successful response");
  await confirmDialog.waitFor({ state: "detached" });
  assert.equal(archiveWrites.length, writesBefore + 2, "one unarchive confirmation must send exactly one additional mutation");
  assert.deepEqual(
    archiveWrites.at(-1),
    { updatedAt: unarchiveRevision, action: "unarchive_contract" },
    "unarchive must use the dedicated contract workflow action and archived revision",
  );
  assert.equal(selectedContract.archived, false, "the unarchive response must restore the active contract state");
  assert.equal(selectedContract.archivedAt, null, "unarchiving must clear the archive timestamp");
  assert.equal(selectedContract.archivedBy, "", "unarchiving must clear the archive actor id");
  assert.equal(selectedContract.archivedByName, "", "unarchiving must clear the archive actor name");
  await waitForExactText(archiveStatus, "未归档");
  archiveAction = archiveStage.getByRole("button", { name: "归档当前订单", exact: true });
  await archiveAction.waitFor();
  assert.equal(await archiveAction.getAttribute("aria-pressed"), "false", "unarchiving must restore the unpressed state");
  assert.equal(await selectedWorkflowStageKey(stageList), selectedStageBefore, "unarchiving must not switch the current business view");
  assert.deepEqual(
    archiveWrites.slice(writesBefore).map((payload) => payload.action),
    ["archive_contract", "unarchive_contract"],
    "the successful lifecycle must send one archive and one unarchive action in order",
  );
  await assertDocumentLockedWithoutScroll(page, expectedScroll, "unarchiving an order");
}

async function assertArchiveFailure(page, orderPage, expectedScroll) {
  const failedWritesBefore = archiveFailedWrites.length;
  const failureResponsesBefore = expectedArchiveFailureResponses.length;
  const row = orderPage.getByRole("row", {
    name: `打开订单 ${otherContract.name} 详情`,
    exact: true,
  });
  await row.click();
  const drawer = page.getByRole("dialog", { name: otherContract.name, exact: true });
  await drawer.waitFor();
  const workflow = drawer.getByRole("region", { name: "订单业务状态", exact: true });
  const stageList = workflow.getByRole("tablist", { name: "订单业务入口", exact: true });
  const selectedStageBefore = await selectedWorkflowStageKey(stageList);
  const archiveStage = workflow.locator('[data-workflow-stage="archive"]');
  const archiveStatus = archiveStage.locator(".contract-workflow__status");
  const archiveAction = archiveStage.getByRole("button", { name: "归档当前订单", exact: true });
  await waitForExactText(archiveStatus, "未归档");

  const failedResponse = waitForContractWorkflowResponse(page, otherContract.id, "archive_contract");
  await archiveAction.click();
  const confirmDialog = page.getByRole("alertdialog", { name: "确认归档订单", exact: true });
  await confirmDialog.waitFor();
  archiveFailureConsoleExpected = true;
  await confirmDialog.getByRole("button", { name: "确认归档订单", exact: true }).click();
  const response = await failedResponse;
  assert.equal(response.status(), 409, "the regression mock must exercise a rejected archive response");
  const failureAlert = confirmDialog.getByRole("alert");
  await failureAlert.waitFor();
  assert.equal((await failureAlert.innerText()).trim(), "自动化归档失败", "archive failure must remain readable inside confirmation");
  assert.equal(archiveFailedWrites.length, failedWritesBefore + 1, "a failed archive confirmation must still send only one mutation");
  assert.deepEqual(
    archiveFailedWrites.at(-1),
    { updatedAt: otherContract.updatedAt, action: "archive_contract" },
    "the rejected archive attempt must keep the dedicated workflow contract",
  );
  assert.deepEqual(
    expectedArchiveFailureResponses.slice(failureResponsesBefore),
    [{ action: "archive_contract", status: 409 }],
    "the rejected archive response must be observed exactly once",
  );
  assert.equal(
    expectedArchiveFailureConsoleMessages.length,
    1,
    "the intentional 409 archive rejection must account for exactly one browser resource error",
  );
  archiveFailureConsoleExpected = false;
  assert.equal(otherContract.archived, false, "a rejected archive response must not mutate the contract state");
  assert.equal(await confirmDialog.getAttribute("aria-busy"), null, "the failed confirmation must return to an operable state");
  await assertDocumentLockedWithoutScroll(page, expectedScroll, "showing an archive failure");

  await confirmDialog.getByRole("button", { name: "取消", exact: true }).click();
  await confirmDialog.waitFor({ state: "detached" });
  await waitForExactText(archiveStatus, "未归档");
  assert.equal(await archiveAction.getAttribute("aria-pressed"), "false", "a rejected archive response must not show an archived state");
  assert.equal(await selectedWorkflowStageKey(stageList), selectedStageBefore, "a rejected archive response must not switch the current business view");
  await drawer.getByRole("button", { name: "关闭订单详情", exact: true }).click();
  await drawer.waitFor({ state: "detached" });
  await page.waitForFunction(
    (label) => document.activeElement?.getAttribute("aria-label") === label,
    `打开订单 ${otherContract.name} 详情`,
  );
  assert.equal(await row.evaluate((element) => document.activeElement === element), true, "closing after an archive failure must restore focus to its order row");
}

function waitForContractWorkflowResponse(page, contractId, action) {
  return page.waitForResponse((response) => {
    const url = new URL(response.url());
    return response.request().method() === "PUT"
      && url.pathname.endsWith(`/crm-parity/contracts/${contractId}`)
      && response.request().postDataJSON()?.action === action;
  });
}

async function selectedWorkflowStageKey(stageList) {
  const selectedTabs = stageList.locator('[role="tab"][aria-selected="true"]');
  await selectedTabs.first().waitFor();
  assert.equal(await selectedTabs.count(), 1, "the workflow must retain exactly one selected business view");
  return selectedTabs.first().evaluate((element) => element.closest("[data-workflow-stage]")?.dataset.workflowStage || "");
}

async function assertContractWorkspaceTabs(page, drawer) {
  const tablist = drawer.getByRole("tablist", { name: "合同信息页签", exact: true });
  const basicTab = tablist.getByRole("tab", { name: "基础信息", exact: true });
  const attachmentsTab = tablist.getByRole("tab", { name: "合同附件", exact: true });
  const basicPanel = drawer.locator('[data-ai-contract-workspace-panel="basic"]');
  const attachmentsPanel = drawer.locator('[data-ai-contract-workspace-panel="attachments"]');
  const writingSection = attachmentsPanel.locator('[data-ai-contract-section="writing"]');
  const attachmentSection = attachmentsPanel.locator('[data-ai-contract-section="attachments"]');
  const contractNoField = attachmentSection.locator('[data-field="contractNo"]');
  const attachmentDropzone = attachmentSection.locator('[data-ai-contract-attachment-dropzone]');
  await tablist.waitFor();

  assert.equal(await tablist.getAttribute("aria-orientation"), "horizontal");
  assert.equal(await tablist.getByRole("tab").count(), 2, "contract details must expose exactly two workspace tabs");
  await assertTabPanelRelationship(basicTab, basicPanel, "contract basic information");
  await assertTabPanelRelationship(attachmentsTab, attachmentsPanel, "contract attachments");
  await assertContractWorkspaceSelection(tablist, basicTab, attachmentsTab, basicPanel, attachmentsPanel, "basic");
  await drawer.getByRole("heading", { name: "合同信息", exact: true }).first().waitFor();
  assert.equal(await drawer.getByRole("heading", { name: "合同编写", exact: true }).count(), 0, "contract writing must be hidden from basic information");
  assert.equal(await drawer.getByRole("heading", { name: "合同附件", exact: true }).count(), 0, "contract attachments must be hidden from basic information");
  assert.equal(await basicPanel.locator('[data-field="contractNo"]').count(), 0, "contract number must not remain in basic information");
  assert.equal(await writingSection.locator('[data-field="contractNo"]').count(), 0, "contract number must not remain inside contract writing");
  assert.equal(await contractNoField.count(), 1, "contract number must belong to the contract attachment section");
  if (contractBasicScreenshotPath) await drawer.screenshot({ path: contractBasicScreenshotPath });

  await basicTab.focus();
  await page.keyboard.press("ArrowRight");
  await assertContractWorkspaceSelection(tablist, basicTab, attachmentsTab, basicPanel, attachmentsPanel, "attachments");
  assert.equal(await attachmentsTab.evaluate((element) => document.activeElement === element), true, "ArrowRight must focus contract attachments");
  await drawer.getByRole("heading", { name: "合同编写", exact: true }).waitFor();
  await drawer.getByRole("heading", { name: "合同附件", exact: true }).waitFor();
  const contractNoInput = contractNoField.getByLabel("合同编号", { exact: true });
  await contractNoInput.waitFor();
  assert.equal(await contractNoInput.isEnabled(), true, "a locked editable order must keep its contract-number input enabled");
  assert.equal(await contractNoInput.inputValue(), selectedContract.contractNo, "the locked contract-number input must show the persisted value");
  const [contractNoBox, dropzoneBox] = await Promise.all([
    contractNoField.boundingBox(),
    attachmentDropzone.boundingBox(),
  ]);
  assert.ok(contractNoBox && dropzoneBox, "contract number and attachment upload area must both have a desktop layout box");
  assert.ok(
    contractNoBox.y + contractNoBox.height <= dropzoneBox.y,
    "contract number must be positioned above the attachment upload area",
  );
  if (contractAttachmentsScreenshotPath) await drawer.screenshot({ path: contractAttachmentsScreenshotPath });

  await page.keyboard.press("Home");
  await assertContractWorkspaceSelection(tablist, basicTab, attachmentsTab, basicPanel, attachmentsPanel, "basic");
  assert.equal(await basicTab.evaluate((element) => document.activeElement === element), true, "Home must focus basic information");
  await page.keyboard.press("End");
  await assertContractWorkspaceSelection(tablist, basicTab, attachmentsTab, basicPanel, attachmentsPanel, "attachments");
  assert.equal(await attachmentsTab.evaluate((element) => document.activeElement === element), true, "End must focus contract attachments");
  await page.keyboard.press("ArrowLeft");
  await assertContractWorkspaceSelection(tablist, basicTab, attachmentsTab, basicPanel, attachmentsPanel, "basic");
  assert.equal(await basicTab.evaluate((element) => document.activeElement === element), true, "ArrowLeft must focus basic information");
}

async function assertLockedContractNumberEditing(page, drawer, orderRow, stageList, expectedScroll) {
  const previousContractNo = selectedContract.contractNo;
  const temporaryContractNo = "HT-LEDGER-A-UNSAVED-DRAFT";
  const nextContractNo = "HT-LEDGER-A-LOCKED-UPDATED";
  const previousUpdatedAt = selectedContract.updatedAt;
  const contractStage = stageList.locator('[data-workflow-stage="contract"]');
  const contractStageTab = contractStage.getByRole("tab", { name: /合同$/ });
  const splitStageTab = stageList.getByRole("tab", { name: /拆单$/ });
  const contractWorkspaceTabs = drawer.getByRole("tablist", { name: "合同信息页签", exact: true });
  const basicTab = contractWorkspaceTabs.getByRole("tab", { name: "基础信息", exact: true });
  const attachmentsTab = contractWorkspaceTabs.getByRole("tab", { name: "合同附件", exact: true });
  const basicPanel = drawer.locator('[data-ai-contract-workspace-panel="basic"]');
  const attachmentsPanel = drawer.locator('[data-ai-contract-workspace-panel="attachments"]');

  await basicTab.click();
  await assertContractWorkspaceSelection(contractWorkspaceTabs, basicTab, attachmentsTab, basicPanel, attachmentsPanel, "basic");
  assert.equal(await basicPanel.locator('[data-field="contractNo"]').count(), 0, "locked contract number must stay outside basic information");
  assert.equal(await basicPanel.getByLabel("项目名称", { exact: true }).count(), 0, "locked basic project information must remain read-only");
  assert.equal(await drawer.locator('[data-sales-order-detail-footer]').getByRole("button", { name: "编辑", exact: true }).count(), 0, "locking must keep the general contract editor unavailable");

  await attachmentsTab.click();
  await assertContractWorkspaceSelection(contractWorkspaceTabs, basicTab, attachmentsTab, basicPanel, attachmentsPanel, "attachments");
  const contractNoInput = attachmentsPanel.getByLabel("合同编号", { exact: true });
  const saveContractNo = attachmentsPanel.locator('[data-ai-action="contract.number.save"]');
  await contractNoInput.waitFor();
  await saveContractNo.waitFor();
  assert.equal(await contractNoInput.isEnabled(), true, "locked contract number must remain editable in the attachment workspace");
  assert.equal(await saveContractNo.getAttribute("type"), "button", "contract-number save must not submit the surrounding order form");
  assert.equal((await saveContractNo.innerText()).trim(), "保存合同编号", "the locked exception must expose an explicit save action");
  const attachmentSelect = attachmentsPanel.locator('[data-ai-action="contract.attachment.select"]');
  const attachmentDelete = attachmentsPanel.getByRole("button", {
    name: `删除附件：${attachmentToDelete.name}`,
    exact: true,
  });
  await attachmentSelect.waitFor();
  await attachmentDelete.waitFor();
  assert.equal(await attachmentSelect.isEnabled(), true, "attachment selection must start enabled before editing the locked contract number");
  assert.equal(await attachmentDelete.isEnabled(), true, "attachment deletion must start enabled before editing the locked contract number");

  await contractNoInput.fill(temporaryContractNo);
  assert.equal(await attachmentSelect.isDisabled(), true, "an unsaved locked contract-number draft must disable attachment selection");
  assert.equal(await attachmentDelete.isDisabled(), true, "an unsaved locked contract-number draft must disable attachment deletion");
  assert.equal(contractNumberWrites.length, 0, "typing a contract-number draft must not save it implicitly");
  assert.equal(attachmentWrites.length, 0, "typing a contract-number draft must not mutate attachments");

  await splitStageTab.click();
  await assertSelectedTab(stageList, contractStageTab, "合同");
  assert.equal(await splitStageTab.getAttribute("aria-selected"), "false", "an unsaved contract-number draft must block leaving for the split stage");
  assert.equal(await attachmentsTab.getAttribute("aria-selected"), "true", "blocked stage navigation must preserve the attachment workspace");
  await drawer.getByText("请先保存合同编号，或按 Esc 恢复原编号", { exact: true }).waitFor();
  assert.equal(contractNumberWrites.length, 0, "blocked stage navigation must not save the contract-number draft");

  await contractNoInput.press("Escape");
  await contractNoInput.evaluate(async (element, expectedValue) => {
    for (let attempt = 0; attempt < 20 && element.value !== expectedValue; attempt += 1) {
      await new Promise((resolve) => requestAnimationFrame(resolve));
    }
  }, previousContractNo);
  assert.equal(await contractNoInput.inputValue(), previousContractNo, "Escape must restore the persisted contract number");
  assert.equal(await saveContractNo.isDisabled(), true, "restoring the persisted number must disable the no-op save action");
  assert.equal(await attachmentSelect.isEnabled(), true, "restoring the contract number must re-enable attachment selection");
  assert.equal(await attachmentDelete.isEnabled(), true, "restoring the contract number must re-enable attachment deletion");
  assert.equal(contractNumberWrites.length, 0, "restoring the contract number must not send a save request");

  await contractNoInput.fill(nextContractNo);
  assert.equal(await saveContractNo.isEnabled(), true, "changing a locked contract number must enable its save action");

  const saveResponse = page.waitForResponse((response) => {
    const url = new URL(response.url());
    return response.request().method() === "PUT"
      && url.pathname.endsWith(`/crm-parity/contracts/${selectedContract.id}`)
      && response.request().postDataJSON()?.action === "save_contract_number";
  });
  await saveContractNo.click();
  assert.equal((await saveResponse).ok(), true, "saving a locked contract number must succeed");
  assert.equal(contractNumberWrites.length, 1, "saving a locked contract number must send exactly one mutation");
  assert.deepEqual(
    contractNumberWrites[0],
    {
      contractNo: nextContractNo,
      updatedAt: previousUpdatedAt,
      action: "save_contract_number",
    },
    "locked contract-number saving must send only its dedicated action, value, and revision",
  );
  assert.equal(selectedContract.contractLocked, true, "saving the contract number must not unlock the order");
  assert.equal(await contractStage.getByText("已锁定", { exact: true }).count(), 1, "the workflow must remain visibly locked after saving the number");
  assert.equal(await attachmentsTab.getAttribute("aria-selected"), "true", "saving the contract number must keep the attachment tab selected");
  assert.equal(await contractNoInput.inputValue(), nextContractNo, "the attachment workspace must refresh to the saved contract number");
  await drawer.getByText(`${nextContractNo} 销售订单`, { exact: true }).waitFor();
  await orderRow.getByText(nextContractNo, { exact: true }).waitFor();
  assert.equal(await orderRow.getByText(previousContractNo, { exact: true }).count(), 0, "the order list must stop displaying the previous contract number");
  await assertDocumentLockedWithoutScroll(page, expectedScroll, "saving a locked contract number");

  await drawer.getByRole("button", { name: "关闭订单详情", exact: true }).click();
  await drawer.waitFor({ state: "detached" });
  await orderRow.click();
  await drawer.waitFor();
  const reopenedTabs = drawer.getByRole("tablist", { name: "合同信息页签", exact: true });
  const reopenedAttachmentsTab = reopenedTabs.getByRole("tab", { name: "合同附件", exact: true });
  await reopenedAttachmentsTab.click();
  const reopenedInput = drawer.locator('[data-ai-contract-workspace-panel="attachments"]').getByLabel("合同编号", { exact: true });
  await reopenedInput.waitFor();
  assert.equal(await reopenedInput.inputValue(), nextContractNo, "closing and reopening must retain the saved locked contract number");
  await drawer.getByText(`${nextContractNo} 销售订单`, { exact: true }).waitFor();
  assert.equal(await contractStage.getByText("已锁定", { exact: true }).count(), 1, "reopening must retain the independent order lock");
  await assertDocumentLockedWithoutScroll(page, expectedScroll, "reopening after a locked contract-number save");
}

async function assertReadOnlyLockedContractNumber(page, orderPage, expectedScroll) {
  const writesBefore = contractNumberWrites.length;
  const readOnlyRow = orderPage.getByRole("row", {
    name: `打开订单 ${readOnlyContract.name} 详情`,
    exact: true,
  });
  await readOnlyRow.click();
  const readOnlyDrawer = page.getByRole("dialog", { name: readOnlyContract.name, exact: true });
  await readOnlyDrawer.waitFor();
  const tabs = readOnlyDrawer.getByRole("tablist", { name: "合同信息页签", exact: true });
  const attachmentsTab = tabs.getByRole("tab", { name: "合同附件", exact: true });
  await attachmentsTab.click();
  const attachmentsPanel = readOnlyDrawer.locator('[data-ai-contract-workspace-panel="attachments"]');
  await attachmentsPanel.getByText(readOnlyContract.contractNo, { exact: true }).waitFor();
  assert.equal(await attachmentsPanel.getByLabel("合同编号", { exact: true }).count(), 0, "a user without order edit permission must not receive a contract-number input");
  assert.equal(await attachmentsPanel.locator('[data-ai-action="contract.number.save"]').count(), 0, "a user without order edit permission must not receive the contract-number save action");
  assert.equal(await attachmentsPanel.locator('[data-ai-action="contract.attachment.select"]').count(), 0, "the same permission must continue to protect locked attachments");
  assert.equal(contractNumberWrites.length, writesBefore, "opening a read-only locked order must not mutate its contract number");
  await assertDocumentLockedWithoutScroll(page, expectedScroll, "viewing a read-only locked contract number");
  await readOnlyDrawer.getByRole("button", { name: "关闭订单详情", exact: true }).click();
  await readOnlyDrawer.waitFor({ state: "detached" });
  await page.waitForFunction(
    (label) => document.activeElement?.getAttribute("aria-label") === label,
    `打开订单 ${readOnlyContract.name} 详情`,
  );
  assert.equal(await readOnlyRow.evaluate((element) => document.activeElement === element), true, "closing a read-only order must restore focus to its row");
}

async function assertEditableContractAttachmentTab(page, orderPage, expectedScroll) {
  const originalContractNo = editableAttachmentContract.contractNo;
  const cancelledContractNo = "HT-ATTACHMENT-CANCELLED";
  const savedContractNo = "HT-ATTACHMENT-SAVED";
  const editableRow = orderPage.getByRole("row", {
    name: `打开订单 ${editableAttachmentContract.name} 详情`,
    exact: true,
  });
  await editableRow.click();

  const editableDrawer = page.getByRole("dialog", {
    name: editableAttachmentContract.name,
    exact: true,
  });
  await editableDrawer.waitFor();
  const workspaceTabs = editableDrawer.getByRole("tablist", { name: "合同信息页签", exact: true });
  const basicTab = workspaceTabs.getByRole("tab", { name: "基础信息", exact: true });
  const attachmentsTab = workspaceTabs.getByRole("tab", { name: "合同附件", exact: true });
  const basicPanel = editableDrawer.locator('[data-ai-contract-workspace-panel="basic"]');
  const attachmentsPanel = editableDrawer.locator('[data-ai-contract-workspace-panel="attachments"]');
  const detailFooter = editableDrawer.locator("[data-sales-order-detail-footer]");

  await attachmentsTab.click();
  await assertContractWorkspaceSelection(
    workspaceTabs,
    basicTab,
    attachmentsTab,
    basicPanel,
    attachmentsPanel,
    "attachments",
  );

  const beginEdit = () => detailFooter.getByRole("button", { name: /^(编辑|修改合同)$/ }).first();
  await beginEdit().waitFor();
  await beginEdit().click();
  await assertContractWorkspaceSelection(
    workspaceTabs,
    basicTab,
    attachmentsTab,
    basicPanel,
    attachmentsPanel,
    "attachments",
  );

  const contractNoInput = attachmentsPanel.getByLabel("合同编号", { exact: true });
  const attachmentSelect = attachmentsPanel.getByRole("button", { name: "选择附件", exact: true });
  const attachmentDelete = attachmentsPanel.getByRole("button", {
    name: `删除附件：${attachmentToKeep.name}`,
    exact: true,
  });
  await contractNoInput.waitFor();
  assert.equal(await contractNoInput.isEditable(), true, "editing from the attachment tab must expose an editable contract number");
  assert.equal(await attachmentSelect.isEnabled(), true, "editing from the attachment tab must keep attachment selection available");
  assert.equal(await attachmentDelete.isEnabled(), true, "editing from the attachment tab must keep attachment deletion available");

  assert.equal(await attachmentsPanel.getByRole("button", { name: "修改合同", exact: true }).count(), 0);
  assert.equal(await basicPanel.getByRole("textbox", { name: "质量与质保约定", exact: true }).count(), 1);
  assert.equal(await basicPanel.getByRole("textbox", { name: "付款约定", exact: true }).count(), 1);

  await contractNoInput.fill(cancelledContractNo);
  await detailFooter.getByRole("button", { name: "取消", exact: true }).click();
  const discardDialog = page.getByRole("dialog", { name: "是否放弃修改", exact: true });
  await discardDialog.waitFor();
  await discardDialog.getByRole("button", { name: "确认放弃", exact: true }).click();
  await discardDialog.waitFor({ state: "detached" });
  await assertContractWorkspaceSelection(
    workspaceTabs,
    basicTab,
    attachmentsTab,
    basicPanel,
    attachmentsPanel,
    "attachments",
  );
  await attachmentsPanel.getByText(originalContractNo, { exact: true }).waitFor();
  assert.equal(editableContractWrites.length, 0, "cancelling attachment-tab edits must not update the contract");

  await beginEdit().click();
  await assertContractWorkspaceSelection(
    workspaceTabs,
    basicTab,
    attachmentsTab,
    basicPanel,
    attachmentsPanel,
    "attachments",
  );
  await contractNoInput.fill(savedContractNo);
  const saveResponse = page.waitForResponse((response) => {
    const url = new URL(response.url());
    return response.request().method() === "PUT"
      && url.pathname.endsWith(`/crm-parity/contracts/${editableAttachmentContract.id}`);
  });
  await detailFooter.getByRole("button", { name: "保存", exact: true }).click();
  assert.equal((await saveResponse).ok(), true, "saving attachment-tab edits must succeed");
  assert.equal(editableContractWrites.length, 1, "saving attachment-tab edits must update the contract exactly once");
  assert.equal(
    editableContractWrites[0]?.contractNo,
    savedContractNo,
    "the saved contract payload must retain the contract number edited on the attachment tab",
  );
  await assertContractWorkspaceSelection(
    workspaceTabs,
    basicTab,
    attachmentsTab,
    basicPanel,
    attachmentsPanel,
    "attachments",
  );
  await attachmentsPanel.getByText(savedContractNo, { exact: true }).waitFor();
  await assertDocumentLockedWithoutScroll(page, expectedScroll, "editing and saving from the contract attachment tab");

  await editableDrawer.getByRole("button", { name: "关闭订单详情", exact: true }).click();
  await editableDrawer.waitFor({ state: "detached" });
  await page.waitForFunction(
    (label) => document.activeElement?.getAttribute("aria-label") === label,
    `打开订单 ${editableAttachmentContract.name} 详情`,
  );
  assert.equal(
    await editableRow.evaluate((element) => document.activeElement === element),
    true,
    "closing the editable attachment-tab order must restore focus to its row",
  );
}

async function assertContractWorkspaceSelection(tablist, basicTab, attachmentsTab, basicPanel, attachmentsPanel, selectedKey) {
  const basicSelected = selectedKey === "basic";
  await (basicSelected ? basicPanel : attachmentsPanel).waitFor();
  await (basicSelected ? attachmentsPanel : basicPanel).waitFor({ state: "hidden" });
  assert.equal(await basicTab.getAttribute("aria-selected"), String(basicSelected));
  assert.equal(await attachmentsTab.getAttribute("aria-selected"), String(!basicSelected));
  assert.equal(await basicTab.getAttribute("tabindex"), basicSelected ? "0" : "-1");
  assert.equal(await attachmentsTab.getAttribute("tabindex"), basicSelected ? "-1" : "0");
  assert.equal(await tablist.locator('[role="tab"][aria-selected="true"]').count(), 1, "exactly one contract workspace tab must be selected");
}

async function assertSplitWorkspaceTabs(page, drawer) {
  const tablist = drawer.getByRole("tablist", { name: "拆单视图", exact: true });
  const contractTab = tablist.getByRole("tab", { name: "合同产品", exact: true });
  const resultTab = tablist.getByRole("tab", { name: "拆单结果", exact: true });
  const contractPanel = drawer.locator('[data-ai-split-workspace-panel="contract-products"]');
  const resultPanel = drawer.locator('[data-ai-split-workspace-panel="split-results"]');
  await tablist.waitFor();

  assert.equal(await tablist.getAttribute("aria-orientation"), "horizontal");
  assert.equal(await tablist.getByRole("tab").count(), 2, "the split workspace must expose exactly two tabs");
  await assertTabPanelRelationship(contractTab, contractPanel, "contract products");
  await assertTabPanelRelationship(resultTab, resultPanel, "split results");
  await assertSplitWorkspaceSelection(tablist, contractTab, resultTab, contractPanel, resultPanel, "contract-products");
  await drawer.getByRole("table", { name: "合同产品", exact: true }).waitFor();
  assert.equal(await drawer.getByRole("table", { name: "拆单结果", exact: true }).count(), 0, "split results must be hidden by default");

  await contractTab.focus();
  await page.keyboard.press("ArrowRight");
  await assertSplitWorkspaceSelection(tablist, contractTab, resultTab, contractPanel, resultPanel, "split-results");
  assert.equal(await resultTab.evaluate((element) => document.activeElement === element), true, "ArrowRight must focus split results");
  const resultTable = drawer.getByRole("table", { name: "拆单结果", exact: true });
  await resultTable.waitFor();
  await resultTable.getByText(contractProduct.productName, { exact: true }).first().waitFor();

  await page.keyboard.press("ArrowLeft");
  await assertSplitWorkspaceSelection(tablist, contractTab, resultTab, contractPanel, resultPanel, "contract-products");
  assert.equal(await contractTab.evaluate((element) => document.activeElement === element), true, "ArrowLeft must focus contract products");
}

async function assertTabPanelRelationship(tab, panel, label) {
  const [tabId, panelId] = await Promise.all([tab.getAttribute("id"), panel.getAttribute("id")]);
  assert.ok(tabId, `${label} tab must have an id`);
  assert.ok(panelId, `${label} panel must have an id`);
  assert.equal(await tab.getAttribute("aria-controls"), panelId, `${label} tab must control its panel`);
  assert.equal(await panel.getAttribute("aria-labelledby"), tabId, `${label} panel must be labelled by its tab`);
}

async function assertSplitWorkspaceSelection(tablist, contractTab, resultTab, contractPanel, resultPanel, selectedKey) {
  const contractSelected = selectedKey === "contract-products";
  await (contractSelected ? contractPanel : resultPanel).waitFor();
  await (contractSelected ? resultPanel : contractPanel).waitFor({ state: "hidden" });
  assert.equal(await contractTab.getAttribute("aria-selected"), String(contractSelected));
  assert.equal(await resultTab.getAttribute("aria-selected"), String(!contractSelected));
  assert.equal(await contractTab.getAttribute("tabindex"), contractSelected ? "0" : "-1");
  assert.equal(await resultTab.getAttribute("tabindex"), contractSelected ? "-1" : "0");
  assert.equal(await tablist.locator('[role="tab"][aria-selected="true"]').count(), 1, "exactly one split workspace tab must be selected");
}

async function assertAttachmentDeleteConfirmation(page, drawer, stageList, expectedScroll) {
  const contractTab = stageList.getByRole("tab", { name: /合同$/ });
  await contractTab.click();
  await assertSelectedTab(stageList, contractTab, "合同");
  const contractWorkspaceTabs = drawer.getByRole("tablist", { name: "合同信息页签", exact: true });
  const attachmentsTab = contractWorkspaceTabs.getByRole("tab", { name: "合同附件", exact: true });
  await attachmentsTab.click();
  assert.equal(await attachmentsTab.getAttribute("aria-selected"), "true", "attachment operations must stay in the contract attachment workspace");
  await drawer.getByRole("heading", { name: "合同附件", exact: true }).waitFor();
  await drawer.getByText(attachmentToDelete.name, { exact: true }).waitFor();
  await drawer.getByText(attachmentToKeep.name, { exact: true }).waitFor();

  const deleteButton = drawer.getByRole("button", {
    name: `删除附件：${attachmentToDelete.name}`,
    exact: true,
  });
  await deleteButton.click();

  let confirmDialog = page.getByRole("alertdialog", { name: "确认删除附件？", exact: true });
  await confirmDialog.waitFor();
  await confirmDialog.getByText(attachmentToDelete.name, { exact: true }).waitFor();
  const accessibleDescription = await confirmDialog.evaluate((element) => (
    String(element.getAttribute("aria-describedby") || "")
      .split(/\s+/)
      .filter(Boolean)
      .map((id) => document.getElementById(id)?.textContent || "")
      .join(" ")
  ));
  assert.ok(
    accessibleDescription.includes(attachmentToDelete.name),
    "attachment delete confirmation must announce the target filename",
  );
  const cancelButton = confirmDialog.getByRole("button", { name: "取消", exact: true });
  const confirmButton = confirmDialog.getByRole("button", { name: "确认删除", exact: true });
  assert.equal(await cancelButton.evaluate((element) => document.activeElement === element), true, "attachment delete confirmation must initially focus cancel");
  await page.keyboard.press("Shift+Tab");
  assert.equal(await confirmButton.evaluate((element) => document.activeElement === element), true, "Shift+Tab must wrap focus to the confirm action");
  await page.keyboard.press("Tab");
  assert.equal(await cancelButton.evaluate((element) => document.activeElement === element), true, "Tab must keep focus inside the attachment confirmation");
  await page.screenshot({ path: attachmentConfirmScreenshotPath, fullPage: false });
  await cancelButton.click();
  await confirmDialog.waitFor({ state: "detached" });
  await page.waitForFunction(
    (label) => document.activeElement?.getAttribute("aria-label") === label,
    `删除附件：${attachmentToDelete.name}`,
  );
  assert.equal(attachmentWrites.length, 0, "canceling attachment deletion must not send a save request");
  await drawer.getByText(attachmentToDelete.name, { exact: true }).waitFor();

  await deleteButton.click();
  confirmDialog = page.getByRole("alertdialog", { name: "确认删除附件？", exact: true });
  await confirmDialog.waitFor();
  await page.keyboard.press("Escape");
  await confirmDialog.waitFor({ state: "detached" });
  assert.equal(await drawer.count(), 1, "Escape must close only the attachment confirmation");
  assert.equal(attachmentWrites.length, 0, "Escape must not send an attachment save request");
  await page.waitForFunction(
    (label) => document.activeElement?.getAttribute("aria-label") === label,
    `删除附件：${attachmentToDelete.name}`,
  );

  const attachmentSave = page.waitForResponse((response) => {
    const url = new URL(response.url());
    return response.request().method() === "PUT"
      && url.pathname.endsWith(`/crm-parity/contracts/${selectedContract.id}`);
  });
  await deleteButton.click();
  confirmDialog = page.getByRole("alertdialog", { name: "确认删除附件？", exact: true });
  await confirmDialog.getByRole("button", { name: "确认删除", exact: true }).click();
  assert.equal((await attachmentSave).ok(), true, "confirming attachment deletion must save successfully");
  await confirmDialog.waitFor({ state: "detached" });
  await drawer.getByText(attachmentToDelete.name, { exact: true }).waitFor({ state: "detached" });
  await drawer.getByText(attachmentToKeep.name, { exact: true }).waitFor();
  assert.equal(attachmentWrites.length, 1, "confirming attachment deletion must send exactly one save request");
  assert.equal(attachmentWrites[0].action, "save_contract_attachments");
  assert.deepEqual(
    attachmentWrites[0].attachments.map((attachment) => attachment.id),
    [attachmentToKeep.id],
    "attachment deletion must preserve every non-target attachment",
  );
  assert.equal(await attachmentsTab.getAttribute("aria-selected"), "true", "saving an attachment deletion must preserve the active workspace tab");
  await page.waitForFunction(() => document.activeElement?.getAttribute("data-ai-action") === "contract.attachment.select");
  await assertDocumentLockedWithoutScroll(page, expectedScroll, "using attachment delete confirmation");
}

async function documentScrollState(page) {
  return page.evaluate(() => ({
    windowY: window.scrollY,
    htmlTop: document.documentElement.scrollTop,
    bodyTop: document.body.scrollTop,
  }));
}

async function assertDocumentLockedWithoutScroll(page, expectedScroll, action) {
  assert.deepEqual(await documentScrollState(page), expectedScroll, `${action} must not scroll document or body`);
  assert.deepEqual(
    await page.evaluate(() => [document.documentElement.style.overflow, document.body.style.overflow]),
    ["hidden", "hidden"],
    `${action} must keep the background document scroll-locked`,
  );
}

function assertLedgerRequest(resource, key, expectedValue) {
  assert.ok(
    requestLog.some((request) => (
      request.method === "GET"
      && request.resource === resource
      && request.search[key] === expectedValue
    )),
    `${resource} must request records using ${key}=${expectedValue}`,
  );
}
