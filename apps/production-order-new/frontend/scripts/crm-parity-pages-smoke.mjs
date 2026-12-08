import assert from "node:assert/strict";
import { mkdir, readFile } from "node:fs/promises";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "playwright";

import { installPlatformApiMocks, TEST_PLATFORM_SESSION } from "./browser-test-helpers.mjs";
import { installProductionOrderMocks } from "./production-order-smoke-mocks.mjs";

const baseUrl = process.env.BROWSER_BASE_URL || "http://127.0.0.1:4188/production-order-new/";
const screenshotDir = process.env.CRM_PARITY_SCREENSHOT_DIR || "/tmp/production-order-crm-parity";
const executablePath = process.env.CHROMIUM_PATH || undefined;
const scriptDir = dirname(fileURLToPath(import.meta.url));
const frontendRoot = resolve(scriptDir, "..");
const repoRoot = resolve(frontendRoot, "../../..");
// The order copies of CrmContractReviewForm, CrmContractSectionEditor,
// CrmSearchableSelect, and contract validation intentionally add order-specific
// behavior and accessible names covered by tests below.
const unchangedCrmSourceFiles = [
  "CrmContractStageBar_web.vue",
];
const customizedCrmSourceFiles = {
  "CrmContractSectionEditor_web.vue": [
    "contenteditable=\"true\"",
    "role=\"textbox\"",
    "ariaLabel: { type: String, default: '' }",
    ":aria-label=\"ariaLabel || placeholder\"",
  ],
};

await assertUnchangedCrmSourcesMatch();
await mkdir(screenshotDir, { recursive: true });

const browser = await chromium.launch({ headless: true, executablePath });
const problems = [];
const requests = [];
const crmParityWrites = [];

const customer = {
  id: "CRM-CUSTOMER-PARITY-001",
  customerId: "CRM-CUSTOMER-PARITY-001",
  name: "CRM 对齐客户",
  shortName: "对齐客户",
  fullName: "CRM 对齐客户有限公司",
  taxNumber: "91330100PARITY001",
  bankName: "对齐银行",
  bankAccount: "6222000000000001",
  businessAddress: "杭州市对齐路 1 号",
  businessPhone: "0571-88000001",
  owner: "自动化验收用户",
  canEdit: true,
};
const editedCustomerFullName = "CRM 对齐客户（更新工商全称）有限公司";
let persistedCustomer = { ...customer };
const customerUpdates = [];
const company = {
  id: 101,
  companyName: "迈杰教育科技有限公司",
  taxNumber: "91330100PARITY002",
  bankName: "对齐银行杭州分行",
  bankAccount: "6222000000000002",
  address: "杭州市对齐路 2 号",
  phone: "0571-88000002",
};
const productLine = {
  id: "CRM-LINE-PARITY-001",
  productLineId: "CRM-LINE-PARITY-001",
  productId: "CRM-PRODUCT-PARITY-001",
  productName: "CRM 对齐产品",
  label: "CRM 对齐产品",
  kingdeeCode: "KD-PARITY-001",
  specModel: "PARITY-01",
  brandModel: "迈杰",
  unit: "套",
  quantity: 2,
  unitPrice: 50000,
  contractQuantity: 2,
  shippedQuantity: 0,
  remainingQuantity: 2,
};
const contract = {
  id: "CRM-CONTRACT-PARITY-001",
  contractId: "CRM-CONTRACT-PARITY-001",
  opportunityId: "CRM-OPPORTUNITY-PARITY-001",
  opportunityName: "CRM 对齐销售项目",
  name: "CRM 对齐销售项目",
  customerId: customer.id,
  customerName: customer.name,
  customerFullName: customer.fullName,
  customerBusinessInfo: customer,
  dealerCustomerName: "对齐经销商",
  contractNo: "HT-PARITY-001",
  contractType: "标准合同",
  signingCompany: company.companyName,
  sellerName: company.companyName,
  buyerName: customer.fullName,
  signingDate: "2099-01-01",
  contractAmount: 100000,
  projectTotalAmount: 100000,
  productCount: 1,
  owner: "自动化销售",
  ownerUserId: "sales-parity",
  businessUserName: "自动化商务",
  businessUserId: "business-parity",
  contractWorkflowStage: "合同",
  contractLocked: false,
  status: "已签订",
  canEdit: true,
  products: [productLine],
  shipmentProducts: [productLine],
  contractDetails: {
    productLines: [productLine],
    delivery: { address: "杭州市对齐交付路 1 号" },
    finance: { invoices: [], payments: [] },
  },
  auxiliaryExpenses: [],
  splitProductLines: [],
};
const completedContract = {
  ...contract,
  id: "CRM-CONTRACT-PARITY-COMPLETED-001",
  contractId: "CRM-CONTRACT-PARITY-COMPLETED-001",
  opportunityId: "CRM-OPPORTUNITY-PARITY-COMPLETED-001",
  opportunityName: "CRM 已完成财务项目",
  name: "CRM 已完成财务项目",
  contractNo: "HT-PARITY-COMPLETED-001",
  contractAmount: 30000,
  projectTotalAmount: 30000,
};
const shipment = {
  id: "CRM-SHIPMENT-PARITY-001",
  shipmentId: "CRM-SHIPMENT-PARITY-001",
  contractId: contract.id,
  contractNo: contract.contractNo,
  projectName: contract.name,
  customerName: customer.name,
  shipmentDate: "2099-01-02",
  logisticsCompany: "对齐物流",
  trackingNo: "TRACK-PARITY-001",
  actualFreight: 8.5,
  registrar: "既有发货登记人",
  deliveryAddress: "杭州市对齐交付路 1 号",
  totalQuantity: 1,
  status: "运输中",
  createdByName: "自动化验收用户",
  canEdit: true,
  attachments: [],
  items: [{ ...productLine, shippedQuantity: 1, quantity: 1 }],
};
const shipmentCreates = [];
let persistedShipments = [shipment];
const invoice = {
  id: "CRM-INVOICE-PARITY-001",
  customerId: customer.id,
  customerName: customer.name,
  customerFullName: customer.fullName,
  companyEntityId: company.id,
  companyName: company.companyName,
  contractItems: [{ contractId: contract.id, contractNo: contract.contractNo, amount: 20000 }],
  amount: 20000,
  invoiceDate: "2099-01-03",
  invoiceNumber: "INV-PARITY-001",
  recordType: "电子发票",
  status: "已开票",
  canEdit: true,
};
const completedInvoice = {
  ...invoice,
  id: "CRM-INVOICE-PARITY-COMPLETED-001",
  contractItems: [{ contractId: completedContract.id, contractNo: completedContract.contractNo, amount: 30000 }],
  amount: 30000,
  invoiceNumber: "INV-PARITY-COMPLETED-001",
};
const payment = {
  id: "CRM-PAYMENT-PARITY-001",
  customerId: customer.id,
  customerName: customer.name,
  customerFullName: customer.fullName,
  companyEntityId: company.id,
  companyName: company.companyName,
  contractItems: [{ contractId: contract.id, contractNo: contract.contractNo, amount: 10000 }],
  amount: 10000,
  paymentDate: "2099-01-04",
  paymentNumber: "PAY-PARITY-001",
  recordType: "银行转账",
  status: "已收款",
  canEdit: true,
};
const completedPayment = {
  ...payment,
  id: "CRM-PAYMENT-PARITY-COMPLETED-001",
  contractItems: [{ contractId: completedContract.id, contractNo: completedContract.contractNo, amount: 30000 }],
  amount: 30000,
  paymentNumber: "PAY-PARITY-COMPLETED-001",
};
const expense = {
  id: "CRM-EXPENSE-PARITY-001",
  name: "CRM 对齐运输费用",
  expenseType: "运输费",
  expenseDate: "2099-01-05",
  companyEntityId: company.id,
  companyName: company.companyName,
  totalAmount: 5000,
  status: "待分摊",
  createdByName: "自动化验收用户",
  note: "页面对齐验收",
  allocations: [],
  attachments: [],
  canEdit: true,
};

try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  await installProductionOrderMocks(page, { includeWorkspace: false });
  await installPlatformApiMocks(page);
  await page.route("**/api/feedback/task-summary", (route) => route.fulfill({
    status: 200,
    contentType: "application/json",
    body: JSON.stringify({ ok: true, pendingCount: 0 }),
  }));
  await installCrmParityMocks(page);

  page.on("console", (message) => {
    if (["warning", "error"].includes(message.type())) problems.push(`console: ${message.text()}`);
  });
  page.on("pageerror", (error) => problems.push(`pageerror: ${error.message}`));
  page.on("requestfailed", (request) => problems.push(`requestfailed: ${request.method()} ${request.url()}`));
  page.on("response", (response) => {
    if (response.status() >= 400) problems.push(`response: ${response.status()} ${response.url()}`);
  });

  await page.goto(`${baseUrl}#/orders`, { waitUntil: "load" });
  await waitUntilReady(page);
  const sidebar = page.locator(".production-order-shell > .platform-sidebar.is-fixed");
  await assertSidebarOrder(sidebar);
  const workflowOverview = page
    .locator("#production-order-tabs-host")
    .getByRole("region", { name: "订单阶段进行中概览", exact: true });
  await workflowOverview.waitFor();
  assert.equal(await workflowOverview.getByRole("listitem").count(), 8, "the order page must expose all workflow stages in the top overview");
  assert.equal(await workflowOverview.getByRole("tab").count(), 0, "the workflow overview must not recreate category tabs");
  assert.equal(await page.getByText("我司主体", { exact: true }).count(), 0, "company entities must not become a page entry");

  const cases = [
    { id: "orders", nav: "订单管理", ready: page.getByRole("heading", { name: "订单列表", exact: true }) },
    { id: "shipping", nav: "发货", ready: page.getByRole("tablist", { name: "发货管理视图", exact: true }), tabs: ["待发货合同", "已发货合同", "发货流水"] },
    { id: "payment", nav: "收款", ready: page.getByRole("tablist", { name: "收款管理视图", exact: true }), tabs: ["待收款", "已收款", "收款流水"] },
    { id: "invoice", nav: "开票", ready: page.getByRole("tablist", { name: "开票管理视图", exact: true }), tabs: ["待开票", "已开票", "开票流水"] },
    { id: "expense", nav: "费用", ready: page.getByRole("tablist", { name: "费用归集状态", exact: true }), tabs: ["全部", "待分摊", "分摊中", "已归集"] },
  ];

  for (const item of cases) {
    await sidebar.getByRole("button", { name: new RegExp(`^${item.nav}(?:$|\\s)`) }).click();
    await page.waitForFunction((id) => window.location.hash === `#/${id}`, item.id);
    await item.ready.waitFor();
    const root = page.locator(`[data-crm-parity-page="${item.id}"]`);
    const box = await root.boundingBox();
    assert.ok(box && box.width > 1000 && box.height > 700, `${item.nav} must fill the desktop workspace`);
    if (item.tabs) {
      const tablist = item.ready;
      assert.equal(await tablist.getByRole("tab").count(), item.tabs.length, `${item.nav} must retain every CRM inner view`);
      for (const label of item.tabs) {
        assert.equal(await tablist.getByRole("tab", { name: new RegExp(`^${label}(?:\\s|$)`) }).count(), 1, `${item.nav} missing ${label}`);
      }
    }
    await page.screenshot({ path: resolve(screenshotDir, `${item.id}-1440x900.png`), fullPage: false });

    if (item.id === "orders") {
      const createTrigger = page.getByRole("button", { name: "新增订单", exact: true });
      const scrollBefore = await documentScrollSnapshot(page);
      await createTrigger.click();
      const drawer = page.getByRole("dialog").filter({
        has: page.getByRole("button", { name: "关闭订单详情", exact: true }),
      });
      await drawer.waitFor();
      await waitForElementAnimations(drawer);
      await assertDrawerScrollLocked(page, scrollBefore, "order create drawer");
      assert.equal(
        await drawer.getByRole("tablist", { name: "订单业务入口", exact: true }).count(),
        0,
        "a new order must not display the existing-contract workflow",
      );
      const signingDateField = drawer.locator('[data-field="contractSigningDate"]');
      await signingDateField.waitFor();
      assert.match(
        String(await signingDateField.locator("p").first().textContent()).trim(),
        /^签订日期(?:\s|$)/,
        "the contract signing date field must use its business-specific label",
      );
      await assertOpportunityBindingChoices(drawer);
      await assertBuyerSelectorBehavior(page, drawer);
      await page.screenshot({ path: resolve(screenshotDir, "orders-create-drawer-1440x900.png"), fullPage: false });
      await assertAuxiliaryExpensePayerControls(page, drawer);
      await page.screenshot({ path: resolve(screenshotDir, "orders-create-fees-1440x900.png"), fullPage: false });
      await drawer.getByRole("button", { name: "关闭订单详情", exact: true }).click();
      const discardDialog = page.getByRole("dialog", { name: "是否放弃修改", exact: true });
      const closeResult = await Promise.race([
        drawer.waitFor({ state: "detached" }).then(() => "closed"),
        discardDialog.waitFor().then(() => "confirm"),
      ]);
      if (closeResult === "confirm") {
        await discardDialog.getByRole("button", { name: "确认放弃", exact: true }).click();
      }
      await drawer.waitFor({ state: "detached" });
      await assertDrawerClosed(page, createTrigger, scrollBefore, "order create drawer");
    }
    if (item.id === "shipping") {
      const { createTrigger, drawer, scrollBefore } = await assertShipmentContractRowInteractions(page);
      await assertShipmentInformationFields(drawer);

      const contractSelect = drawer.getByRole("combobox", { name: "绑定合同（选填）", exact: true });
      assert.equal(
        await contractSelect.inputValue(),
        `${contract.name} · ${contract.contractNo}`,
        "the row-level shipment action must preselect its own contract",
      );

      await drawer.getByLabel("物流公司", { exact: true }).fill("新建对齐物流");
      await drawer.getByLabel("物流单号", { exact: true }).fill("TRACK-PARITY-CREATED");
      const actualFreight = drawer.getByRole("spinbutton", { name: "实际运费", exact: true });
      await actualFreight.fill("-0.01");
      await drawer.getByRole("button", { name: "保存", exact: true }).click();
      await drawer.getByRole("alert").getByText(/实际运费必须为大于等于0/).waitFor();
      assert.equal(shipmentCreates.length, 0, "a negative actual freight must block shipment creation");

      await actualFreight.fill("18.75");
      await drawer.getByRole("checkbox", { name: `选择${productLine.productName}发货`, exact: true }).check();
      const shipmentCreateRequest = page.waitForRequest((request) => {
        const url = new URL(request.url());
        return request.method() === "POST" && url.pathname.endsWith("/crm-parity/shipments");
      });
      await drawer.getByRole("button", { name: "保存", exact: true }).click();
      await shipmentCreateRequest;
      await drawer.getByRole("button", { name: "编辑", exact: true }).waitFor();

      assert.equal(shipmentCreates.length, 1, "saving a shipment must issue one create request");
      assert.equal(shipmentCreates[0].actualFreight, 18.75, "the shipment POST must contain actualFreight as a number");
      assert.equal(shipmentCreates[0].registrar, TEST_PLATFORM_SESSION.actorName, "the shipment POST must contain the current signed-in user as registrar");
      assert.deepEqual(shipmentCreates[0].items, [{ productLineId: productLine.productLineId, quantity: 2 }]);
      assert.equal(await drawer.getByLabel("实际运费", { exact: true }).inputValue(), "18.75");
      assert.equal(await drawer.getByLabel("实际运费", { exact: true }).getAttribute("readonly"), "");
      assert.equal(await drawer.getByLabel("登记人", { exact: true }).inputValue(), TEST_PLATFORM_SESSION.actorName);
      assert.equal(await drawer.getByLabel("登记人", { exact: true }).getAttribute("readonly"), "");

      await drawer.getByRole("button", { name: "关闭发货详情", exact: true }).click();
      await drawer.waitFor({ state: "detached" });
      await assertDrawerClosed(page, createTrigger, scrollBefore, "shipment create drawer");

      const ledgerTab = page.getByRole("tablist", { name: "发货管理视图", exact: true })
        .getByRole("tab", { name: /^发货流水(?:\s|$)/ });
      await ledgerTab.click();
      await assertShipmentLedgerFields(page);
    }
    if (item.id === "payment" || item.id === "invoice") {
      await assertFinanceContractRowInteractions(page, item.id, item.nav);
    }
    if (item.id === "expense") {
      const createTrigger = page.getByRole("button", { name: "新增费用", exact: true });
      const scrollBefore = await documentScrollSnapshot(page);
      await createTrigger.click();
      const drawer = page.getByRole("dialog", { name: "新增费用", exact: true });
      await drawer.waitFor();
      await assertDrawerScrollLocked(page, scrollBefore, "expense create drawer");
      await drawer.getByRole("button", { name: "关闭费用详情", exact: true }).click();
      await drawer.waitFor({ state: "detached" });
      await assertDrawerClosed(page, createTrigger, scrollBefore, "expense create drawer");
    }
  }

  await assertWorkspaceUrlStatePersistence(page, sidebar);

  await sidebar.getByRole("button", { name: /^订单管理(?:$|\s)/ }).click();
  await page.getByText(contract.name, { exact: true }).first().click();
  const contractDrawer = page.locator("aside").filter({ hasText: contract.name }).last();
  await contractDrawer.waitFor();
  await assertContractWorkflowLayout(contractDrawer);
  await contractDrawer.getByRole("button", { name: "关闭订单详情", exact: true }).click();

  const requiredResources = [
    "permissions/current",
    "contracts",
    "shipment-contracts",
    "shipments",
    "payment-records",
    "invoice-applications",
    "expense-records",
    "company-entities",
    "directory/employees",
    "customers",
  ];
  for (const resource of requiredResources) {
    assert.ok(requests.some((path) => path === resource || path.startsWith(`${resource}?`)), `missing CRM parity request: ${resource}`);
  }
  assert.deepEqual(problems, []);
  console.log(JSON.stringify({ ok: true, pages: cases.length, unchangedCrmSourceFiles: unchangedCrmSourceFiles.length, customizedCrmSourceFiles: Object.keys(customizedCrmSourceFiles).length, requests: requests.length, screenshotDir }));
} finally {
  await browser.close();
}

async function assertUnchangedCrmSourcesMatch() {
  for (const file of unchangedCrmSourceFiles) {
    const source = await readFile(resolve(repoRoot, "apps/crm/frontend/src/components/crm", file));
    const copy = await readFile(resolve(frontendRoot, "src/components/crm-parity", file));
    assert.equal(Buffer.compare(source, copy), 0, `${file} drifted from the current CRM source`);
  }
  for (const [file, requiredSnippets] of Object.entries(customizedCrmSourceFiles)) {
    const copy = await readFile(resolve(frontendRoot, "src/components/crm-parity", file), "utf8");
    for (const snippet of requiredSnippets) {
      assert.ok(copy.includes(snippet), `${file} is missing its required order-specific structure: ${snippet}`);
    }
  }
}

async function installCrmParityMocks(page) {
  await page.route("**/api/production-order-new/crm-parity/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const resource = url.pathname.split("/crm-parity/")[1] || "";
    requests.push(`${resource}${url.search}`);
    const method = request.method();
    if (method !== "GET") crmParityWrites.push({ method, resource });
    const response = (body, status = 200) => route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
    const paged = (items) => ({ ok: true, items, total: items.length, page: 1, pageSize: Number(url.searchParams.get("pageSize") || 20), totalPages: 1 });

    if (resource === "permissions/current" && method === "GET") return response({
      ok: true,
      canAccessCrm: true,
      canManageCrm: true,
      permission: "admin",
    });
    if (resource === "contracts" && method === "GET") return response({
      ...paged([contract, completedContract]),
      workflowInProgressCounts: {
        contract: 2,
        split: 0,
        production: 0,
        shipping: 0,
        invoice: 0,
        payment: 0,
        expense: 0,
        archive: 0,
      },
    });
    if (resource === `contracts/${contract.id}` && method === "GET") return response({ ok: true, item: contract });
    if (resource === `contracts/${completedContract.id}` && method === "GET") return response({ ok: true, item: completedContract });
    if (resource === "shipment-contracts" && method === "GET") return response(paged([{ ...contract, canShip: true, fullyShipped: false, shipmentProducts: [productLine] }]));
    if (resource === "shipments" && method === "GET") return response(paged(persistedShipments));
    if (resource === "shipments" && method === "POST") {
      const payload = request.postDataJSON() || {};
      shipmentCreates.push(payload);
      const created = {
        id: `CRM-SHIPMENT-PARITY-CREATED-${shipmentCreates.length}`,
        shipmentId: `CRM-SHIPMENT-PARITY-CREATED-${shipmentCreates.length}`,
        contractId: contract.id,
        contractNo: contract.contractNo,
        projectName: contract.name,
        customerName: customer.name,
        status: "有效",
        createdByName: TEST_PLATFORM_SESSION.actorName,
        canEdit: true,
        attachments: [],
        updatedAt: "2099-01-06T08:00:00Z",
        ...payload,
        totalQuantity: (payload.items || []).reduce((total, item) => total + Number(item.quantity || 0), 0),
        items: (payload.items || []).map(item => ({
          ...productLine,
          productLineId: item.productLineId,
          quantity: Number(item.quantity || 0),
          shippedQuantity: Number(item.quantity || 0),
        })),
      };
      persistedShipments = [created, ...persistedShipments];
      return response({ ok: true, item: created }, 201);
    }
    if (resource === "invoice-applications" && method === "GET") return response(paged([invoice, completedInvoice]));
    if (resource === "payment-records" && method === "GET") return response(paged([payment, completedPayment]));
    if (resource === "expense-records" && method === "GET") return response(paged([expense]));
    if (resource === "company-entities" && method === "GET") return response({ ok: true, items: [company] });
    if (resource === "directory/employees" && method === "GET") return response({ ok: true, items: [{ userId: "sales-parity", name: "自动化销售", departments: [] }] });
    if (resource === "customers" && method === "GET") {
      const query = String(url.searchParams.get("q") || "").trim().toLowerCase();
      const searchText = [persistedCustomer.fullName, persistedCustomer.shortName, persistedCustomer.owner]
        .filter(Boolean)
        .join(" ")
        .toLowerCase();
      return response({ ...paged(!query || searchText.includes(query) ? [persistedCustomer] : []), filterOptions: {} });
    }
    if (resource === `customers/${customer.id}` && method === "GET") return response({ ok: true, item: persistedCustomer });
    if (resource === `customers/${customer.id}` && method === "POST") {
      const payload = request.postDataJSON() || {};
      customerUpdates.push(payload);
      persistedCustomer = { ...persistedCustomer, ...payload, id: customer.id, customerId: customer.id };
      return response({ ok: true, item: persistedCustomer });
    }
    if (resource === "products" && method === "GET") return response({ ...paged([productLine]), categoriesA: [], categoriesB: [], productDomains: [] });
    if (resource === "opportunities" && method === "GET") return response(paged([{ id: contract.opportunityId, name: contract.opportunityName, customerId: customer.id, customerName: customer.name }]));
    if (resource === "dealers" && method === "GET") return response({ ok: true, items: [] });
    return response({ ok: true, item: null, items: [], total: 0 });
  });
}

async function waitUntilReady(page) {
  await page.locator(".app-state[role='status']").waitFor({ state: "detached" });
  await page.locator(".production-order-main").waitFor();
}

async function assertOpportunityBindingChoices(drawer) {
  const group = drawer.getByRole("radiogroup", { name: "是否绑定商机", exact: true });
  await group.waitFor();
  assert.equal(await group.getAttribute("aria-required"), "true");
  for (const name of ["否", "是"]) {
    const radio = group.getByRole("radio", { name, exact: true });
    await radio.check();
    assert.equal(await radio.isChecked(), true);
    assert.equal(await group.getByRole("radio", { name: name === "是" ? "否" : "是", exact: true }).isChecked(), false);
    const bubbles = await group.locator("label").evaluateAll(labels => labels.map(label => {
      const box = label.getBoundingClientRect();
      return { x: box.x, y: box.y, width: box.width, height: box.height };
    }));
    assert.equal(bubbles.length, 2);
    assert.ok(bubbles.every(box => box.width > 24 && Math.abs(box.height - 26) <= 1), "bubble targets must follow the desktop template size");
    assert.ok(Math.abs(bubbles[0].y - bubbles[1].y) <= 1, "yes and no must stay on the same line");
    assert.ok(bubbles[1].x >= bubbles[0].x + bubbles[0].width, "bubble options must not overlap");
  }
}

async function assertAuxiliaryExpensePayerControls(page, drawer) {
  const table = drawer.getByRole("table", { name: "订单辅助费用", exact: true });
  await table.scrollIntoViewIfNeeded();
  const rows = table.getByRole("row");
  assert.equal(await rows.count(), 6, "the auxiliary-expense table must keep five fixed rows");

  const controlMetrics = [];
  for (let index = 0; index < 5; index += 1) {
    const row = rows.nth(index + 1);
    const payerCell = row.getByRole("cell").nth(1);
    const accessibleName = `第 ${index + 1} 行费用承担方`;
    const combobox = payerCell.getByRole("combobox", { name: accessibleName, exact: true });
    assert.equal(await combobox.count(), 1, `${accessibleName} must expose one accessible combobox`);
    assert.equal(await combobox.evaluate(element => element.tagName), "INPUT", `${accessibleName} must use the scaffold custom selector`);
    assert.equal(await combobox.getAttribute("type"), "search", `${accessibleName} must remain searchable`);
    assert.equal(await combobox.getAttribute("aria-autocomplete"), "list", `${accessibleName} must expose list autocomplete semantics`);
    assert.equal(await combobox.getAttribute("aria-haspopup"), "listbox", `${accessibleName} must identify its popup as a listbox`);
    assert.ok(await combobox.getAttribute("aria-controls"), `${accessibleName} must identify its popup with aria-controls`);

    const metrics = await payerCell.evaluate((cell) => {
      const root = cell.querySelector(".crm-searchable-select");
      const control = cell.querySelector(".crm-searchable-select__control");
      if (!root || !control) return null;
      const cellBox = cell.getBoundingClientRect();
      const rootBox = root.getBoundingClientRect();
      const controlBox = control.getBoundingClientRect();
      const cellStyle = getComputedStyle(cell);
      const paddingLeft = Number.parseFloat(cellStyle.paddingLeft) || 0;
      const paddingRight = Number.parseFloat(cellStyle.paddingRight) || 0;
      return {
        cellContentX: cellBox.x + paddingLeft,
        cellContentWidth: cellBox.width - paddingLeft - paddingRight,
        rootX: rootBox.x,
        rootWidth: rootBox.width,
        controlX: controlBox.x,
        controlWidth: controlBox.width,
        controlHeight: controlBox.height,
        rowHeight: cell.closest("tr")?.getBoundingClientRect().height || 0,
      };
    });
    assert.ok(metrics, `${accessibleName} must render the shared custom-selector surface`);
    assert.ok(Math.abs(metrics.controlHeight - 36) <= 1, `${accessibleName} must keep the scaffold's 36px large-control height`);
    assert.ok(Math.abs(metrics.rootX - metrics.cellContentX) <= 1, `${accessibleName} must start at the cell content edge`);
    assert.ok(Math.abs(metrics.rootWidth - metrics.cellContentWidth) <= 1, `${accessibleName} must fill the cell content width`);
    assert.ok(Math.abs(metrics.controlX - metrics.rootX) <= 0.5, `${accessibleName} control and wrapper must share the same left edge`);
    assert.ok(Math.abs(metrics.controlWidth - metrics.rootWidth) <= 0.5, `${accessibleName} control must fill its custom-selector wrapper`);
    controlMetrics.push(metrics);
  }

  const expectedMetrics = controlMetrics[0];
  for (const [index, metrics] of controlMetrics.entries()) {
    assert.ok(Math.abs(metrics.rootX - expectedMetrics.rootX) <= 1, `row ${index + 1} payer selector must align with the other rows`);
    assert.ok(Math.abs(metrics.rootWidth - expectedMetrics.rootWidth) <= 1, `row ${index + 1} payer selector must use the same width as the other rows`);
    assert.ok(Math.abs(metrics.controlHeight - expectedMetrics.controlHeight) <= 1, `row ${index + 1} payer selector must use the same height as the other rows`);
    assert.ok(Math.abs(metrics.rowHeight - expectedMetrics.rowHeight) <= 1, `row ${index + 1} must keep the same height as the other fixed fee rows`);
  }

  const firstAccessibleName = "第 1 行费用承担方";
  const firstCombobox = rows.nth(1).getByRole("cell").nth(1)
    .getByRole("combobox", { name: firstAccessibleName, exact: true });
  await firstCombobox.click();
  const listbox = page.getByRole("listbox", { name: firstAccessibleName, exact: true });
  await listbox.waitFor();
  const options = listbox.getByRole("option");
  assert.deepEqual(
    (await options.allTextContents()).map(value => value.trim()),
    ["客户承担", "我方承担"],
    "the first payer selector must expose both complete options",
  );
  const optionMetrics = await options.evaluateAll(elements => elements.map((element) => {
    const label = element.querySelector("span") || element;
    const box = label.getBoundingClientRect();
    const style = getComputedStyle(label);
    return {
      height: box.height,
      clientWidth: label.clientWidth,
      scrollWidth: label.scrollWidth,
      whiteSpace: style.whiteSpace,
    };
  }));
  for (const metric of optionMetrics) {
    assert.equal(metric.whiteSpace, "nowrap", "payer option labels must remain on one line");
    assert.ok(metric.scrollWidth <= metric.clientWidth + 1, "payer option labels must fit without clipping");
    assert.ok(metric.height > 0 && metric.height <= 18, "payer option labels must occupy one text line");
  }

  await firstCombobox.fill("我方");
  assert.deepEqual(
    (await listbox.getByRole("option").allTextContents()).map(value => value.trim()),
    ["我方承担"],
    "typing in the payer combobox must filter its options",
  );
  await listbox.getByRole("option", { name: "我方承担", exact: true }).click();
  await listbox.waitFor({ state: "detached" });
  assert.equal(await firstCombobox.inputValue(), "我方承担", "selecting a payer option must update the row value");
  assert.equal(await firstCombobox.getAttribute("aria-expanded"), "false", "selecting a payer option must close its listbox");
}

async function assertBuyerSelectorBehavior(page, drawer) {
  const buyerField = drawer.locator('[data-field="buyerName"]');
  const buyerCombobox = buyerField.getByRole("combobox", { name: "签订单位", exact: true });
  await buyerCombobox.click();
  const buyerListbox = buyerField.getByRole("listbox");
  await buyerListbox.waitFor();

  await searchBuyer(page, buyerField, buyerCombobox, customer.shortName);
  let buyerOption = buyerListbox.getByRole("option").filter({ hasText: customer.fullName });
  await buyerOption.waitFor();
  assert.equal(await buyerOption.count(), 1, "searching the buyer short name must return the CRM customer");
  await assertBuyerIdentityLayout(buyerOption, customer.fullName, customer.shortName, customer.owner, "buyer search result");

  await searchBuyer(page, buyerField, buyerCombobox, customer.owner);
  buyerOption = buyerListbox.getByRole("option").filter({ hasText: customer.fullName });
  await buyerOption.waitFor();
  assert.equal(await buyerOption.count(), 1, "searching the buyer owner must return the CRM customer");
  await assertBuyerIdentityLayout(buyerOption, customer.fullName, customer.shortName, customer.owner, "buyer owner search result");
  await buyerOption.click();

  const selectedBuyer = buyerField.getByRole("combobox", { name: "签订单位", exact: true });
  await assertBuyerIdentityLayout(selectedBuyer, customer.fullName, customer.shortName, customer.owner, "selected buyer");

  await buyerField.getByRole("button", { name: "编辑", exact: true }).click();
  const businessFullName = buyerField.locator('[data-field="buyerBusinessInfo.fullName"] input');
  await businessFullName.fill(editedCustomerFullName);
  await buyerField.getByRole("button", { name: "保存", exact: true }).click();
  await buyerField.locator('[data-field="buyerBusinessInfo.fullName"]').getByText(editedCustomerFullName, { exact: true }).waitFor();

  assert.equal(customerUpdates.length, 1, "editing buyer business information must persist once");
  assert.equal(customerUpdates[0].fullName, editedCustomerFullName, "the updated CRM legal name must be persisted");
  assert.equal(persistedCustomer.shortName, customer.shortName, "editing the legal name must not overwrite the CRM short name");
  await assertBuyerIdentityLayout(selectedBuyer, editedCustomerFullName, customer.shortName, customer.owner, "selected buyer after legal-name edit");
}

async function searchBuyer(page, buyerField, combobox, query) {
  const customerResponsePromise = page.waitForResponse((response) => {
    const url = new URL(response.url());
    return url.pathname.endsWith("/crm-parity/customers") && url.searchParams.get("q") === query;
  });
  const dealerResponsePromise = page.waitForResponse((response) => {
    const url = new URL(response.url());
    return url.pathname.endsWith("/crm-parity/dealers") && url.searchParams.get("q") === query;
  });
  await combobox.fill(query);
  const responses = await Promise.all([customerResponsePromise, dealerResponsePromise]);
  assert.equal(responses.every(response => response.ok()), true, `buyer search for ${query} must succeed`);
  await buyerField.getByText("搜索中...", { exact: true }).waitFor({ state: "detached" });
}

async function assertBuyerIdentityLayout(scope, fullName, shortName, owner, label) {
  const fullNameText = scope.getByText(fullName, { exact: true });
  const shortNameText = scope.getByText(shortName, { exact: true });
  const ownerText = scope.getByText(owner, { exact: true });
  await fullNameText.waitFor();
  assert.equal(await fullNameText.count(), 1, `${label} must display the legal full name once`);
  assert.equal(await shortNameText.count(), 1, `${label} must display the short name once`);
  assert.equal(await ownerText.count(), 1, `${label} must display the owner once`);

  const [fullNameStyle, shortNameStyle, ownerStyle, shortNameBox, ownerBox] = await Promise.all([
    fullNameText.evaluate((element) => ({ fontSize: Number.parseFloat(getComputedStyle(element).fontSize) })),
    shortNameText.evaluate((element) => ({ fontSize: Number.parseFloat(getComputedStyle(element).fontSize), color: getComputedStyle(element).color })),
    ownerText.evaluate((element) => ({ fontSize: Number.parseFloat(getComputedStyle(element).fontSize), color: getComputedStyle(element).color })),
    shortNameText.boundingBox(),
    ownerText.boundingBox(),
  ]);
  assert.ok(fullNameStyle.fontSize > shortNameStyle.fontSize, `${label} full name must be visually larger than the short name`);
  assert.deepEqual(ownerStyle, shortNameStyle, `${label} owner and short name must share secondary typography`);
  assert.ok(isMutedGray(shortNameStyle.color), `${label} short name and owner must use a muted gray color`);
  assert.ok(shortNameBox && ownerBox && ownerBox.x > shortNameBox.x, `${label} owner must render to the right of the short name`);
}

function isMutedGray(color) {
  const oklch = /^oklch\(\s*([\d.]+)(%)?\s+([\d.]+)/i.exec(color);
  if (oklch) {
    const lightness = Number(oklch[1]) / (oklch[2] ? 100 : 1);
    const chroma = Number(oklch[3]);
    return lightness >= 0.25 && lightness <= 0.85 && chroma <= 0.12;
  }
  const rgb = (color.match(/[\d.]+/g) || []).slice(0, 3).map(Number);
  if (rgb.length !== 3) return false;
  const average = rgb.reduce((total, channel) => total + channel, 0) / 3;
  return Math.max(...rgb) - Math.min(...rgb) <= 70 && average >= 60 && average <= 210;
}

async function assertGlobalRegistrationEntry({
  root,
  panelHeader,
  tablistName,
  viewLabels,
  actionName,
  actionId,
  refreshName,
  searchName = "",
}) {
  const tablist = root.getByRole("tablist", { name: tablistName, exact: true });
  const trigger = panelHeader.getByRole("button", { name: actionName, exact: true });

  for (const viewLabel of viewLabels) {
    const tab = tablist.getByRole("tab", { name: new RegExp(`^${viewLabel}(?:\\s|$)`) });
    await tab.click();
    await pageWaitForAttribute(tab, "aria-selected", "true");
    assert.equal(
      await trigger.count(),
      1,
      `${actionName} must remain available in the ${viewLabel} view`,
    );
    assert.equal(await trigger.isEnabled(), true, `${actionName} must be enabled in the ${viewLabel} view`);
  }

  const firstTab = tablist.getByRole("tab", { name: new RegExp(`^${viewLabels[0]}(?:\\s|$)`) });
  await firstTab.click();
  await pageWaitForAttribute(firstTab, "aria-selected", "true");

  assert.equal(await trigger.getAttribute("data-ai-action"), actionId);
  assert.equal(
    await trigger.evaluate((element) => {
      const visibleSiblings = [...element.parentElement.children].filter((sibling) => {
        const style = getComputedStyle(sibling);
        return style.display !== "none" && style.visibility !== "hidden";
      });
      return visibleSiblings.at(-1) === element;
    }),
    true,
    `${actionName} must be the last action in the top-right toolbar`,
  );

  const refresh = panelHeader.getByRole("button", { name: refreshName, exact: true });
  const [triggerBox, refreshBox] = await Promise.all([trigger.boundingBox(), refresh.boundingBox()]);
  assert.ok(triggerBox && refreshBox, `${actionName} and its refresh control must be measurable`);
  assert.ok(
    triggerBox.x >= refreshBox.x + refreshBox.width - 1,
    `${actionName} must render to the right of the refresh control`,
  );
  assert.ok(
    Math.abs(triggerBox.y + triggerBox.height / 2 - refreshBox.y - refreshBox.height / 2) <= 1.5,
    `${actionName} and its refresh control must be vertically aligned`,
  );

  if (searchName) {
    const search = panelHeader.getByRole("searchbox", { name: searchName, exact: true });
    const searchBox = await search.boundingBox();
    assert.ok(searchBox, `${actionName} search control must be measurable`);
    assert.ok(
      triggerBox.x >= searchBox.x + searchBox.width - 1,
      `${actionName} must render to the right of the search control`,
    );
  }

  return trigger;
}

async function pageWaitForAttribute(locator, attribute, expected) {
  await locator.evaluate(async (element, state) => {
    for (let frame = 0; frame < 120; frame += 1) {
      if (element.getAttribute(state.attribute) === state.expected) return;
      await new Promise(resolveFrame => requestAnimationFrame(resolveFrame));
    }
    throw new Error(`Timed out waiting for ${state.attribute}=${state.expected}`);
  }, { attribute, expected });
}

async function assertShipmentContractRowInteractions(page) {
  const root = page.locator('[data-crm-parity-page="shipping"]');
  const table = root.getByRole("table", { name: "待发货合同列表", exact: true });
  await table.waitFor();

  const panelHeader = root.locator("#shipment-view-panel > section > header");
  const globalCreateTrigger = await assertGlobalRegistrationEntry({
    root,
    panelHeader,
    tablistName: "发货管理视图",
    viewLabels: ["待发货合同", "已发货合同", "发货流水"],
    actionName: "登记发货",
    actionId: "shipment.record.create-global",
    refreshName: "刷新发货数据",
    searchName: "搜索发货数据",
  });

  const globalWriteCount = crmParityWrites.length;
  const globalScrollBefore = await documentScrollSnapshot(page);
  await globalCreateTrigger.click();
  const globalDrawer = page.getByRole("dialog", { name: "新增发货", exact: true });
  await globalDrawer.waitFor();
  await assertDrawerScrollLocked(page, globalScrollBefore, "global shipment create drawer");
  assert.equal(
    await globalDrawer.getByRole("combobox", { name: "绑定合同（选填）", exact: true }).inputValue(),
    "",
    "the global shipment action must default to contractless mode",
  );
  assert.equal(await globalDrawer.getByLabel("选择发货客户", { exact: true }).count(), 1);
  assert.equal(await globalDrawer.getByLabel("第1行产品名称", { exact: true }).count(), 1);
  assert.equal(await globalDrawer.getByText("请先选择合同", { exact: true }).count(), 0);
  await globalDrawer.getByRole("button", { name: "取消", exact: true }).click();
  await globalDrawer.waitFor({ state: "detached" });
  assert.equal(crmParityWrites.length, globalWriteCount, "cancelling global shipment creation must not issue a write request");
  await assertDrawerClosed(page, globalCreateTrigger, globalScrollBefore, "global shipment create drawer");

  const headers = table.getByRole("columnheader");
  assert.equal((await headers.last().textContent())?.trim(), "操作", "the frozen operation column must be the final column");
  const operationHeader = table.locator('thead [data-ai-column="shipment-operation"]');
  assert.equal(await operationHeader.count(), 1, "the shipment contract table must expose one operation header");

  const row = table.locator('tbody tr[data-ai-action="shipment.contract.open"]').filter({ hasText: contract.name });
  assert.equal(await row.count(), 1, "the pending shipment contract fixture must render once");
  assert.equal(
    await row.getAttribute("aria-label"),
    `查看合同详情：${contract.name}`,
    "the shipment contract row must announce that it opens contract details",
  );

  const operationCell = row.locator('[data-ai-column="shipment-operation"]');
  assert.equal(await operationCell.count(), 1, "each shipment contract row must contain one operation cell");
  const createTrigger = operationCell.getByRole("button", { name: `登记发货：${contract.name}`, exact: true });
  assert.equal(await createTrigger.count(), 1, "each shippable contract row must expose its own shipment action");
  assert.equal(await createTrigger.isEnabled(), true, "the shipment action must be available for a shippable contract");

  await assertStickyRightColumn(table, operationHeader, operationCell);

  const contractScrollBefore = await documentScrollSnapshot(page);
  await row.focus();
  await row.locator("td").nth(1).click();
  const contractDrawer = page.getByRole("dialog").filter({
    has: page.getByRole("button", { name: "关闭订单详情", exact: true }),
  });
  await contractDrawer.waitFor();
  await assertDrawerScrollLocked(page, contractScrollBefore, "shipment contract detail drawer");
  await assertContractWorkflowLayout(contractDrawer);
  assert.equal(
    await contractDrawer.getByRole("combobox", { name: "绑定合同（选填）", exact: true }).count(),
    0,
    "clicking a shipment contract row must not open the shipment registration form",
  );
  assert.equal(shipmentCreates.length, 0, "opening contract details must not create a shipment");
  await page.screenshot({
    path: resolve(screenshotDir, "shipping-contract-detail-1440x900.png"),
    fullPage: false,
  });
  await contractDrawer.getByRole("button", { name: "关闭订单详情", exact: true }).click();
  await contractDrawer.waitFor({ state: "detached" });
  await assertDrawerClosed(page, row, contractScrollBefore, "shipment contract detail drawer");

  const scrollBefore = await documentScrollSnapshot(page);
  await createTrigger.click();
  const drawer = page.getByRole("dialog").filter({
    has: page.getByRole("combobox", { name: "绑定合同（选填）", exact: true }),
  });
  await drawer.waitFor();
  await assertDrawerScrollLocked(page, scrollBefore, "shipment create drawer");
  assert.equal(
    await page.getByRole("dialog").filter({
      has: page.getByRole("button", { name: "关闭订单详情", exact: true }),
    }).count(),
    0,
    "the row-level shipment action must stop propagation and must not open contract details",
  );

  return { createTrigger, drawer, scrollBefore };
}

async function assertFinanceContractRowInteractions(page, financeKind, financeNoun) {
  const root = page.locator(`[data-crm-parity-page="${financeKind}"]`);
  const table = root.getByRole("table", { name: `待${financeNoun}列表`, exact: true });
  await table.waitFor();

  const panelHeader = root.locator(".customer-list-toolbar");
  const globalCreateTrigger = await assertGlobalRegistrationEntry({
    root,
    panelHeader,
    tablistName: `${financeNoun}管理视图`,
    viewLabels: financeKind === "payment"
      ? ["待收款", "已收款", "收款流水"]
      : ["待开票", "已开票", "开票流水"],
    actionName: `登记${financeNoun}`,
    actionId: `${financeKind}.record.create-global`,
    refreshName: "刷新",
  });

  const globalWriteCount = crmParityWrites.length;
  const globalScrollBefore = await documentScrollSnapshot(page);
  await globalCreateTrigger.click();
  const globalDrawer = page.getByRole("dialog", { name: `新增${financeNoun}`, exact: true });
  await globalDrawer.waitFor();
  await waitForElementAnimations(globalDrawer);
  await assertDrawerScrollLocked(page, globalScrollBefore, `global ${financeKind} create drawer`);
  assert.equal(
    await globalDrawer.getByLabel("选择客户", { exact: true }).inputValue(),
    "",
    `the global ${financeNoun} action must open without a preselected customer`,
  );
  assert.equal(
    await globalDrawer.getByText("0 份", { exact: true }).count(),
    1,
    `the global ${financeNoun} action must open without a preselected contract`,
  );
  await globalDrawer.getByRole("button", { name: "取消", exact: true }).click();
  await globalDrawer.waitFor({ state: "detached" });
  assert.equal(crmParityWrites.length, globalWriteCount, `cancelling global ${financeNoun} creation must not issue a write request`);
  await assertDrawerClosed(page, globalCreateTrigger, globalScrollBefore, `global ${financeKind} create drawer`);

  const headers = table.locator("thead tr").first().getByRole("columnheader");
  assert.equal((await headers.last().textContent())?.trim(), "操作", `the ${financeNoun} operation column must be final`);
  const operationHeader = table.locator("thead tr").first().locator(`[data-ai-column="${financeKind}-operation"]`);
  assert.equal(await operationHeader.count(), 1, `the ${financeNoun} contract table must expose one operation header`);

  const row = table.locator(`tbody tr[data-ai-action="${financeKind}.contract.open"]`).filter({ hasText: contract.name });
  assert.equal(await row.count(), 1, `the pending ${financeNoun} contract fixture must render once`);
  assert.equal(
    await row.getAttribute("aria-label"),
    `查看合同详情：${contract.name}`,
    `the ${financeNoun} contract row must announce that it opens contract details`,
  );

  const operationCell = row.locator(`[data-ai-column="${financeKind}-operation"]`);
  assert.equal(await operationCell.count(), 1, `each ${financeNoun} contract row must contain one operation cell`);
  const createTrigger = operationCell.getByRole("button", { name: `登记${financeNoun}：${contract.name}`, exact: true });
  assert.equal(await createTrigger.count(), 1, `each eligible contract must expose its own ${financeNoun} action`);
  assert.equal(await createTrigger.isEnabled(), true, `the ${financeNoun} action must be enabled for an eligible contract`);
  assert.equal(await createTrigger.getAttribute("data-ai-action"), `${financeKind}.record.create`);
  assert.equal(await createTrigger.getAttribute("data-contract-id"), contract.id);

  await assertStickyRightColumn(table, operationHeader, operationCell);

  const contractScrollBefore = await documentScrollSnapshot(page);
  await row.focus();
  await row.locator("td").nth(1).click();
  const contractDrawer = page.getByRole("dialog").filter({
    has: page.getByRole("button", { name: "关闭订单详情", exact: true }),
  });
  await contractDrawer.waitFor();
  await assertDrawerScrollLocked(page, contractScrollBefore, `${financeKind} contract detail drawer`);
  await assertContractWorkflowLayout(contractDrawer);
  assert.equal(
    await page.getByRole("dialog").filter({ has: page.getByText("已绑定合同", { exact: true }) }).count(),
    0,
    `clicking a ${financeNoun} contract row must not open the registration form`,
  );
  await page.screenshot({
    path: resolve(screenshotDir, `${financeKind}-contract-detail-1440x900.png`),
    fullPage: false,
  });
  await contractDrawer.getByRole("button", { name: "关闭订单详情", exact: true }).click();
  await contractDrawer.waitFor({ state: "detached" });
  await assertDrawerClosed(page, row, contractScrollBefore, `${financeKind} contract detail drawer`);

  const createScrollBefore = await documentScrollSnapshot(page);
  if (financeKind === "invoice") {
    await createTrigger.focus();
    await createTrigger.press("Enter");
  } else {
    await createTrigger.click();
  }
  const drawer = page.getByRole("dialog").filter({ has: page.getByText("已绑定合同", { exact: true }) });
  await drawer.waitFor();
  await waitForElementAnimations(drawer);
  await assertDrawerScrollLocked(page, createScrollBefore, `${financeKind} create drawer`);
  assert.equal(
    await page.getByRole("dialog").filter({
      has: page.getByRole("button", { name: "关闭订单详情", exact: true }),
    }).count(),
    0,
    `the row-level ${financeNoun} action must stop propagation and must not open contract details`,
  );
  assert.equal(
    await drawer.getByLabel("选择客户", { exact: true }).inputValue(),
    contract.customerName,
    `the row-level ${financeNoun} action must default to the contract customer`,
  );
  assert.equal(
    await drawer.getByText("1 份", { exact: true }).count(),
    1,
    `the row-level ${financeNoun} action must bind exactly one contract by default`,
  );
  assert.equal(
    await drawer.getByRole("spinbutton", { name: `${contract.name}本次${financeNoun}金额`, exact: true }).count(),
    1,
    `the row-level ${financeNoun} action must bind the selected contract`,
  );
  assert.equal(await drawer.getByText(contract.contractNo, { exact: true }).count(), 1, `the bound ${financeNoun} contract number must be visible`);

  await page.screenshot({
    path: resolve(screenshotDir, `${financeKind}-contract-create-1440x900.png`),
    fullPage: false,
  });
  await drawer.getByRole("button", { name: "关闭", exact: true }).click();
  await drawer.waitFor({ state: "detached" });
  await assertDrawerClosed(page, createTrigger, createScrollBefore, `${financeKind} create drawer`);

  const completedViewLabel = financeKind === "payment" ? "已收款" : "已开票";
  await root.getByRole("tablist", { name: `${financeNoun}管理视图`, exact: true })
    .getByRole("tab", { name: new RegExp(`^${completedViewLabel}(?:\\s|$)`) })
    .click();
  const completedTable = root.getByRole("table", { name: `${completedViewLabel}列表`, exact: true });
  await completedTable.waitFor();
  const completedOperationHeader = completedTable.locator("thead tr").first().locator(`[data-ai-column="${financeKind}-operation"]`);
  assert.equal(await completedOperationHeader.count(), 1, `the completed ${financeNoun} table must retain its operation column`);
  const completedRow = completedTable.locator(`tbody tr[data-ai-action="${financeKind}.contract.open"]`).filter({ hasText: completedContract.name });
  assert.equal(await completedRow.count(), 1, `the completed ${financeNoun} contract fixture must render once`);
  assert.equal(
    await completedRow.getAttribute("aria-label"),
    `查看合同详情：${completedContract.name}`,
    `the completed ${financeNoun} row must still announce contract details`,
  );
  const completedOperationCell = completedRow.locator(`[data-ai-column="${financeKind}-operation"]`);
  const disabledCreateTrigger = completedOperationCell.getByRole("button", {
    name: `登记${financeNoun}：${completedContract.name}`,
    exact: true,
  });
  assert.equal(await disabledCreateTrigger.count(), 1, `a completed contract must keep its ${financeNoun} action in the same column`);
  assert.equal(await disabledCreateTrigger.isDisabled(), true, `a completed contract must disable further ${financeNoun} registration`);
  assert.equal(await disabledCreateTrigger.getAttribute("data-ai-action"), `${financeKind}.record.create`);
  assert.equal(await disabledCreateTrigger.getAttribute("data-contract-id"), completedContract.id);
  await assertStickyRightColumn(completedTable, completedOperationHeader, completedOperationCell);

  const completedScrollBefore = await documentScrollSnapshot(page);
  await completedRow.focus();
  await completedRow.locator("td").nth(1).click();
  const completedContractDrawer = page.getByRole("dialog").filter({
    has: page.getByRole("button", { name: "关闭订单详情", exact: true }),
  });
  await completedContractDrawer.waitFor();
  await assertDrawerScrollLocked(page, completedScrollBefore, `${financeKind} completed contract detail drawer`);
  await assertContractWorkflowLayout(completedContractDrawer);
  assert.equal(
    await page.getByRole("dialog").filter({ has: page.getByText("已绑定合同", { exact: true }) }).count(),
    0,
    `clicking a completed ${financeNoun} contract row must not open the registration form`,
  );
  await completedContractDrawer.getByRole("button", { name: "关闭订单详情", exact: true }).click();
  await completedContractDrawer.waitFor({ state: "detached" });
  await assertDrawerClosed(
    page,
    completedRow,
    completedScrollBefore,
    `${financeKind} completed contract detail drawer`,
  );
}

async function assertStickyRightColumn(table, operationHeader, operationCell) {
  const scrollContainer = table.locator("xpath=..");
  await scrollContainer.evaluate((element) => { element.scrollLeft = 0; });

  const [headerStyle, cellStyle, containerBox, headerBox, cellBox] = await Promise.all([
    operationHeader.evaluate((element) => {
      const style = getComputedStyle(element);
      return { position: style.position, right: style.right };
    }),
    operationCell.evaluate((element) => {
      const style = getComputedStyle(element);
      return { position: style.position, right: style.right };
    }),
    scrollContainer.boundingBox(),
    operationHeader.boundingBox(),
    operationCell.boundingBox(),
  ]);
  assert.deepEqual(headerStyle, { position: "sticky", right: "0px" }, "the operation header must be frozen to the right");
  assert.deepEqual(cellStyle, { position: "sticky", right: "0px" }, "the row operation cell must be frozen to the right");
  assert.ok(containerBox && headerBox && cellBox, "the frozen operation column must be measurable");

  const containerRight = containerBox.x + containerBox.width;
  const headerRight = headerBox.x + headerBox.width;
  const cellRight = cellBox.x + cellBox.width;
  assert.ok(Math.abs(containerRight - headerRight) <= 3, "the operation header must stay at the scroll viewport's right edge");
  assert.ok(Math.abs(containerRight - cellRight) <= 3, "the row operation cell must stay at the scroll viewport's right edge");

  const rightBeforeScroll = { header: headerRight, cell: cellRight };
  await scrollContainer.evaluate(async (element) => {
    element.scrollLeft = element.scrollWidth;
    await new Promise(resolveFrame => requestAnimationFrame(() => requestAnimationFrame(resolveFrame)));
  });
  const [headerAfterScroll, cellAfterScroll] = await Promise.all([
    operationHeader.boundingBox(),
    operationCell.boundingBox(),
  ]);
  assert.ok(headerAfterScroll && cellAfterScroll, "the operation column must remain measurable after horizontal scrolling");
  assert.ok(
    Math.abs(headerAfterScroll.x + headerAfterScroll.width - rightBeforeScroll.header) <= 1,
    "the operation header must remain frozen while the table scrolls horizontally",
  );
  assert.ok(
    Math.abs(cellAfterScroll.x + cellAfterScroll.width - rightBeforeScroll.cell) <= 1,
    "the row operation cell must remain frozen while the table scrolls horizontally",
  );
  await scrollContainer.evaluate((element) => { element.scrollLeft = 0; });
}

async function assertShipmentInformationFields(drawer) {
  const fields = {
    logisticsCompany: drawer.getByLabel("物流公司", { exact: true }),
    trackingNo: drawer.getByLabel("物流单号", { exact: true }),
    actualFreight: drawer.getByLabel("实际运费", { exact: true }),
    shipmentDate: drawer.getByLabel("发货日期", { exact: true }),
    registrar: drawer.getByLabel("登记人", { exact: true }),
  };
  for (const field of Object.values(fields)) await field.waitFor();

  assert.equal(await fields.actualFreight.getAttribute("type"), "number");
  assert.equal(await fields.actualFreight.getAttribute("min"), "0");
  assert.equal(await fields.actualFreight.getAttribute("step"), "0.01");
  assert.equal(
    await fields.registrar.inputValue(),
    TEST_PLATFORM_SESSION.actorName,
    "the shipment registrar must default to the current signed-in user",
  );

  const boxes = Object.fromEntries(await Promise.all(Object.entries(fields).map(async ([key, field]) => [
    key,
    await field.boundingBox(),
  ])));
  for (const [key, box] of Object.entries(boxes)) assert.ok(box, `${key} must be measurable`);
  const sameRow = (left, right) => Math.abs(boxes[left].y - boxes[right].y) <= 1.5;
  assert.ok(
    sameRow("logisticsCompany", "trackingNo") && sameRow("trackingNo", "actualFreight"),
    "物流公司、物流单号、实际运费必须严格位于第一行",
  );
  assert.ok(
    boxes.logisticsCompany.x < boxes.trackingNo.x && boxes.trackingNo.x < boxes.actualFreight.x,
    "第一行字段顺序必须为物流公司、物流单号、实际运费",
  );
  assert.ok(sameRow("shipmentDate", "registrar"), "发货日期、登记人必须严格位于第二行");
  assert.ok(boxes.shipmentDate.x < boxes.registrar.x, "第二行字段顺序必须为发货日期、登记人");
  assert.ok(
    boxes.shipmentDate.y >= boxes.logisticsCompany.y + boxes.logisticsCompany.height,
    "第二行必须完整位于第一行下方",
  );

  const deliveryAddressBox = await drawer.getByLabel("收货地址", { exact: true }).boundingBox();
  assert.ok(deliveryAddressBox, "the delivery address must be measurable");
  assert.ok(
    deliveryAddressBox.y >= boxes.shipmentDate.y + boxes.shipmentDate.height,
    "the requested two-row shipment fields must finish before the delivery address",
  );
}

async function assertShipmentLedgerFields(page) {
  const table = page.getByRole("table", { name: "发货流水列表", exact: true });
  await table.waitFor();
  const headers = await table.getByRole("columnheader").allTextContents();
  assert.deepEqual(
    headers.slice(7, 11).map(label => label.trim()),
    ["物流公司", "物流单号", "实际运费", "登记人"],
    "the shipment ledger must display actual freight and registrar after the logistics fields",
  );

  const existingRow = table.locator("tbody tr").filter({ hasText: shipment.trackingNo });
  assert.equal(await existingRow.count(), 1, "the existing shipment fixture must render once in the ledger");
  assert.equal(await existingRow.getByText("¥8.50", { exact: true }).count(), 1, "the existing actual freight must render as currency");
  assert.equal(await existingRow.getByText(shipment.registrar, { exact: true }).count(), 1, "the existing registrar must render in the ledger");

  const createdRow = table.locator("tbody tr").filter({ hasText: "TRACK-PARITY-CREATED" });
  assert.equal(await createdRow.count(), 1, "the newly created shipment must render once in the ledger");
  assert.equal(await createdRow.getByText("¥18.75", { exact: true }).count(), 1, "the saved actual freight must render in the ledger");
  assert.equal(await createdRow.getByText(TEST_PLATFORM_SESSION.actorName, { exact: true }).count(), 1, "the saved registrar must render in the ledger");
}

async function assertContractWorkflowLayout(drawer) {
  await waitForElementAnimations(drawer);
  const workflow = drawer.getByRole("tablist", { name: "订单业务入口", exact: true });
  await workflow.waitFor();
  assert.equal(await workflow.count(), 1, "an existing order must display one contract workflow");
  const expectedStages = ["合同", "拆单", "生产", "发货", "开票", "收款", "费用"];
  assert.deepEqual(
    await workflow.locator(".contract-workflow__label").allTextContents().then((items) => items.map((item) => item.trim())),
    expectedStages,
    "the existing order workflow must expose all seven stages in business order",
  );
  const drawerBox = await drawer.boundingBox();
  const workflowBox = await workflow.boundingBox();
  const stageBoxes = await workflow.getByRole("tab").evaluateAll((tabs) => tabs.map((tab) => {
    const box = tab.getBoundingClientRect();
    return { left: box.left, right: box.right, width: box.width };
  }));
  assert.equal(stageBoxes.length, 7, "the existing order workflow must render seven stages");
  assert.ok(drawerBox && workflowBox, "the existing order workflow and drawer must be measurable");
  assert.equal(
    await workflow.evaluate((element) => element.scrollWidth <= element.clientWidth + 1),
    true,
    "the existing order workflow must not create horizontal overflow",
  );
  stageBoxes.forEach((box, index) => {
    assert.ok(
      box.left >= drawerBox.x - 1 && box.right <= drawerBox.x + drawerBox.width + 1,
      `existing order workflow stage ${index + 1} must remain inside the drawer: ${JSON.stringify({ drawerBox, workflowBox, box })}`,
    );
  });

  assert.deepEqual(
    await workflow.locator(".contract-workflow__node").allTextContents().then((items) => items.map((item) => item.trim())),
    ["1", "2", "3", "4", "5", "6", "7"],
    "an unlocked order must number all seven workflow nodes in visible order",
  );
  const productionStage = workflow.locator('[data-workflow-stage="production"]');
  const productionTab = productionStage.getByRole("tab", { name: "生产", exact: true });
  assert.equal(await productionTab.isEnabled(), true, "the empty production environment stage must remain directly available");
  assert.equal(await productionTab.getAttribute("aria-disabled"), "false", "the available production environment stage must expose its enabled state");
  assert.equal(await productionStage.locator(".contract-workflow__status").count(), 0, "the production environment stage must not fabricate a status label");
  assert.equal(await productionStage.locator(".contract-workflow__status-placeholder").count(), 1, "the production environment stage must preserve an empty status slot");

  const [lineBox, nodeBoxes] = await Promise.all([
    drawer.locator(".contract-workflow__line").boundingBox(),
    drawer.locator(".contract-workflow__node").evaluateAll((nodes) => nodes.map((node) => {
      const box = node.getBoundingClientRect();
      return { left: box.left, width: box.width };
    })),
  ]);
  assert.ok(lineBox && nodeBoxes.length === 8, "the workflow rail and all seven business stages plus archive must be measurable");
  const firstNodeCenter = nodeBoxes[0].left + nodeBoxes[0].width / 2;
  const lastNodeCenter = nodeBoxes.at(-1).left + nodeBoxes.at(-1).width / 2;
  assert.ok(Math.abs(lineBox.x - firstNodeCenter) <= 1, "the workflow rail must start at the first node center");
  assert.ok(Math.abs(lineBox.x + lineBox.width - lastNodeCenter) <= 1, "the workflow rail must end at the archive node center");

  const contractStage = workflow.locator('[data-workflow-stage="contract"]');
  const contractTab = contractStage.getByRole("tab");
  const contractFlags = contractStage.getByLabel("合同状态", { exact: true });
  assert.deepEqual(
    await contractFlags.locator(".contract-workflow__flag").allTextContents(),
    ["未锁定", "待上传合同"],
    "the existing contract stage must expose its lock and upload states",
  );
  const contractTabBox = await contractTab.boundingBox();
  const contractFlagBoxes = await contractFlags.locator(".contract-workflow__flag").evaluateAll((flags) => flags.map((flag) => {
    const box = flag.getBoundingClientRect();
    return { left: box.left, top: box.top, width: box.width, height: box.height };
  }));
  assert.ok(contractTabBox && contractFlagBoxes.length === 2, "the existing contract stage and both states must be measurable");
  for (const flagBox of contractFlagBoxes) {
    const tabCenter = contractTabBox.x + contractTabBox.width / 2;
    const flagCenter = flagBox.left + flagBox.width / 2;
    assert.ok(flagBox.top >= contractTabBox.y + contractTabBox.height - 1, "contract states must render below the contract stage");
    assert.ok(
      Math.abs(flagCenter - tabCenter) <= 1,
      `contract states must stay centered under the contract stage: ${JSON.stringify({ tabCenter, flagCenter, delta: flagCenter - tabCenter })}`,
    );
  }
}

async function waitForElementAnimations(locator) {
  await locator.evaluate(async (element) => {
    const animations = element.getAnimations();
    await Promise.all(animations.map((animation) => animation.finished.catch(() => undefined)));
  });
}

async function documentScrollSnapshot(page) {
  return page.evaluate(() => ({
    x: window.scrollX,
    y: window.scrollY,
    htmlOverflow: document.documentElement.style.overflow,
    bodyOverflow: document.body.style.overflow,
  }));
}

async function assertDrawerScrollLocked(page, before, label) {
  const current = await documentScrollSnapshot(page);
  assert.deepEqual([current.x, current.y], [before.x, before.y], `${label} must not move the document`);
  assert.deepEqual(
    [current.htmlOverflow, current.bodyOverflow],
    ["hidden", "hidden"],
    `${label} must lock background scrolling`,
  );
}

async function assertDrawerClosed(page, trigger, before, label) {
  await page.waitForFunction(() => document.documentElement.style.overflow !== "hidden" && document.body.style.overflow !== "hidden");
  const triggerHandle = await trigger.elementHandle();
  if (triggerHandle) {
    await page.waitForFunction(
      (element) => document.activeElement === element,
      triggerHandle,
      { timeout: 1000 },
    ).catch(() => undefined);
  }
  const focusState = await trigger.evaluate((element) => {
    const active = document.activeElement;
    return {
      restored: active === element,
      triggerConnected: element.isConnected,
      activeTag: active?.tagName || "",
      activeLabel: active?.getAttribute?.("aria-label") || active?.textContent?.trim?.() || "",
    };
  });
  assert.equal(
    focusState.restored,
    true,
    `${label} must restore focus to its trigger: ${JSON.stringify(focusState)}`,
  );
  assert.deepEqual(await documentScrollSnapshot(page), before, `${label} must restore document scrolling without moving it`);
}

async function assertWorkspaceUrlStatePersistence(page, sidebar) {
  await sidebar.getByRole("button", { name: /^发货(?:$|\s)/ }).click();
  const shippingTabs = page.getByRole("tablist", { name: "发货管理视图", exact: true });
  await shippingTabs.getByRole("tab", { name: /^发货流水(?:\s|$)/ }).click();
  const shippingSearch = page.getByRole("searchbox", { name: "搜索发货数据", exact: true });
  await shippingSearch.fill("TRACK-PARITY");
  await page.waitForFunction(() => new URL(window.location.href).searchParams.get("shipping-q") === "TRACK-PARITY");

  await sidebar.getByRole("button", { name: /^开票(?:$|\s)/ }).click();
  const invoiceTabs = page.getByRole("tablist", { name: "开票管理视图", exact: true });
  await invoiceTabs.getByRole("tab", { name: /^开票流水(?:\s|$)/ }).click();

  await sidebar.getByRole("button", { name: /^收款(?:$|\s)/ }).click();
  const paymentTabs = page.getByRole("tablist", { name: "收款管理视图", exact: true });
  await paymentTabs.getByRole("tab", { name: /^已收款(?:\s|$)/ }).click();

  await sidebar.getByRole("button", { name: /^费用(?:$|\s)/ }).click();
  const expenseTabs = page.getByRole("tablist", { name: "费用归集状态", exact: true });
  await expenseTabs.getByRole("tab", { name: /^待分摊(?:\s|$)/ }).click();
  const expenseSearch = page.getByRole("searchbox", { name: "搜索费用", exact: true });
  await expenseSearch.fill("运输费");
  await page.waitForFunction(() => new URL(window.location.href).searchParams.get("expense-q") === "运输费");

  const params = new URL(page.url()).searchParams;
  assert.equal(params.get("shipping-view"), "ledger");
  assert.equal(params.get("invoice-view"), "ledger");
  assert.equal(params.get("payment-view"), "completed");
  assert.equal(params.get("expense-stage"), "待分摊");

  await sidebar.getByRole("button", { name: /^发货(?:$|\s)/ }).click();
  await shippingTabs.getByRole("tab", { name: /^发货流水(?:\s|$)/ }).waitFor();
  assert.equal(await shippingTabs.getByRole("tab", { name: /^发货流水(?:\s|$)/ }).getAttribute("aria-selected"), "true");
  const restoredShippingSearch = page.getByRole("searchbox", { name: "搜索发货数据", exact: true });
  assert.equal(
    await restoredShippingSearch.count(),
    1,
    `shipping search must render after returning to its module: ${JSON.stringify({
      url: page.url(),
      searchInputs: await page.locator("input[type='search']").evaluateAll((inputs) => inputs.map((input) => ({
        ariaLabel: input.getAttribute("aria-label"),
        placeholder: input.getAttribute("placeholder"),
        value: input.value,
      }))),
    })}`,
  );
  assert.equal(await restoredShippingSearch.inputValue(), "TRACK-PARITY");

  await sidebar.getByRole("button", { name: /^开票(?:$|\s)/ }).click();
  assert.equal(await page.getByRole("tab", { name: /^开票流水(?:\s|$)/ }).getAttribute("aria-selected"), "true");
  await sidebar.getByRole("button", { name: /^收款(?:$|\s)/ }).click();
  assert.equal(await page.getByRole("tab", { name: /^已收款(?:\s|$)/ }).getAttribute("aria-selected"), "true");
  await sidebar.getByRole("button", { name: /^费用(?:$|\s)/ }).click();
  assert.equal(await page.getByRole("tab", { name: /^待分摊(?:\s|$)/ }).getAttribute("aria-selected"), "true");
  assert.equal(await page.getByRole("searchbox", { name: "搜索费用", exact: true }).inputValue(), "运输费");
}

async function assertSidebarOrder(sidebar) {
  const labels = ["订单管理", "发货", "收款", "开票", "费用"];
  const boxes = [];
  for (const label of labels) {
    const button = sidebar.getByRole("button", { name: new RegExp(`^${label}(?:$|\\s)`) });
    assert.equal(await button.count(), 1, `${label} must be a single first-level sidebar item`);
    boxes.push(await button.boundingBox());
  }
  boxes.forEach((box, index) => assert.ok(box && (index === 0 || box.y > boxes[index - 1].y), `${labels[index]} sidebar order is incorrect`));
}
