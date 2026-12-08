import assert from "node:assert/strict";

import { chromium } from "playwright";

import { installPlatformApiMocks } from "./browser-test-helpers.mjs";
import {
  installProductionOrderMocks,
  SMOKE_CUSTOMER,
  SMOKE_ORDER,
  smokeData,
} from "./production-order-smoke-mocks.mjs";

const baseUrl =
  process.env.BROWSER_BASE_URL || "http://127.0.0.1:4182/production-order-new/";
const executablePath = process.env.CHROMIUM_PATH || undefined;
const viewport = { width: 1440, height: 900 };
const browser = await chromium.launch({
  headless: true,
  ...(executablePath ? { executablePath } : {}),
  args: ["--no-sandbox"],
});

function clone(value) {
  return structuredClone(value);
}

function suffix(index) {
  return String(index + 1).padStart(3, "0");
}

function auditOrder(index) {
  const id = suffix(index);
  return {
    ...clone(SMOKE_ORDER),
    orderNo: `LIST-ORDER-${id}`,
    title: `列表审计订单 ${id}`,
    projectName: `列表审计项目 ${id}`,
    customer: `列表审计客户 ${id}`,
    customerName: `列表审计客户 ${id}`,
    products: clone(SMOKE_ORDER.products).map((product) => ({
      ...product,
      productNo: `LIST-PRODUCT-${id}`,
    })),
  };
}

const orders = Array.from({ length: 45 }, (_, index) => auditOrder(index));
const orderByNo = new Map(orders.map((order) => [order.orderNo, order]));
const shipmentOrders = orders.map((order, index) => ({
  id: order.orderNo,
  orderNo: order.orderNo,
  contractId: order.orderNo,
  name: order.projectName,
  projectName: order.projectName,
  customer: order.customer,
  customerName: order.customerName,
  crmCustomerId: SMOKE_CUSTOMER.id,
  owner: order.owner,
  sales: order.sales,
  businessUserName: order.owner,
  signingDate: `2099-01-${String((index % 28) + 1).padStart(2, "0")}`,
  shipmentStatus: "待发货",
  hasProducts: true,
  fullyShipped: false,
  canShip: true,
  totalProductQuantity: 2,
  shippedProductQuantity: 0,
  remainingProductQuantity: 2,
  shipmentCount: 0,
  lastShipmentDate: "",
  contractDetails: { delivery: { address: `列表审计地址 ${index + 1}` } },
  shipmentProducts: [
    {
      productLineId: `LIST-PRODUCT-${suffix(index)}`,
      productNo: `LIST-PRODUCT-${suffix(index)}`,
      productName: `列表审计产品 ${suffix(index)}`,
      kingdeeCode: `LIST-K3-${suffix(index)}`,
      specModel: `LIST-${suffix(index)}`,
      unit: "件",
      currentStep: "warehouse",
      currentStepLabel: "入库",
      contractQuantity: 2,
      shippedQuantity: 0,
      remainingQuantity: 2,
      fullyShipped: false,
    },
  ],
}));
const shipments = orders.map((order, index) => ({
  ...clone(smokeData.shipment),
  id: `LIST-SHIPMENT-${suffix(index)}`,
  shipmentNo: `LIST-SHIPMENT-${suffix(index)}`,
  orderNo: order.orderNo,
  contractId: order.orderNo,
  projectName: order.projectName,
  customer: order.customer,
  customerName: order.customerName,
  trackingNo: `LIST-TRACK-${suffix(index)}`,
  items: clone(smokeData.shipment.items || []).map((item) => ({
    ...item,
    productNo: `LIST-PRODUCT-${suffix(index)}`,
    productLineId: `LIST-PRODUCT-${suffix(index)}`,
  })),
}));
const expenses = orders.map((order, index) => ({
  ...clone(smokeData.expense),
  expenseNo: `LIST-EXPENSE-${suffix(index)}`,
  name: `列表审计费用 ${suffix(index)}`,
  customer: order.customer,
  amount: index + 1,
  remainingAmount: index + 1,
}));
const invoiceTasks = orders.map((order, index) => ({
  ...clone(smokeData.financeTask),
  taskNo: `LIST-INVOICE-${suffix(index)}`,
  customer: order.customer,
  amount: 120,
  items: [{ orderNo: order.orderNo, amount: 120, completedAmount: 0 }],
}));
const paymentTasks = invoiceTasks.map((task, index) => ({
  ...task,
  taskNo: `LIST-PAYMENT-${suffix(index)}`,
  kind: "payment",
  kindLabel: "收款",
}));
const bonusOrders = orders.slice(0, 30).map((order, index) => ({
  ...order,
  stage: index % 3 === 0 ? "running" : "done",
  stageLabel: index % 3 === 0 ? "执行中" : "已归档",
  status: index % 3 === 0 ? "running" : "done",
  statusLabel: index % 3 === 0 ? "执行中" : "已归档",
  completedAt: "2099-01-01T09:00:00+08:00",
  amount: 240,
  salesAmount: 240,
  costAmount: 140,
  grossProfitAmount: 100,
  netProfitAmount: 80,
  salesBonus: 2,
  ownFactoryAmount: 0,
  ownProductBonus: 0,
  expenseAmount: 20,
  netProfitBonus: 4,
  totalBonus: 6,
}));
const urges = orders.slice(0, 30).map((order, index) => ({
  ...clone(smokeData.urge),
  ticketNo: `LIST-URGE-${suffix(index)}`,
  orderNo: order.orderNo,
  orderTitle: order.title,
  content: `列表审计催办 ${suffix(index)}`,
}));
const workshopTasks = orders.slice(0, 30).map((order, index) => ({
  ...clone(smokeData.workshopTask),
  taskNo: `LIST-WORKSHOP-${suffix(index)}`,
  orderNo: order.orderNo,
  productNo: `LIST-PRODUCT-${suffix(index)}`,
  productName: `列表审计产品 ${suffix(index)}`,
  status:
    index % 3 === 0 ? "completed" : index % 3 === 1 ? "queued" : "in_progress",
  statusLabel:
    index % 3 === 0 ? "已完成" : index % 3 === 1 ? "待排产" : "生产中",
  completedAt: index % 3 === 0 ? "2099-01-02T17:00:00+08:00" : "",
  completedBy: index % 3 === 0 ? "自动化验收用户" : "",
  productionTaskSheet: {
    customerName: order.customer,
    projectName: order.projectName,
    products: [],
  },
}));

const endpointControls = new Map();

function control(path, values) {
  endpointControls.set(path, {
    ...(endpointControls.get(path) || {}),
    ...values,
  });
}

async function applyEndpointControl(route, path) {
  const state = endpointControls.get(path);
  if (!state) return false;
  if (state.delay) {
    const delay = state.delay;
    state.delay = 0;
    await new Promise((resolve) => setTimeout(resolve, delay));
  }
  if (state.fail) {
    state.fail = false;
    await route.fulfill({
      status: 500,
      contentType: "application/json",
      body: JSON.stringify({
        ok: false,
        error: state.message || "列表审计模拟失败",
      }),
    });
    return true;
  }
  return false;
}

function json(route, body) {
  return route.fulfill({
    status: 200,
    contentType: "application/json",
    body: JSON.stringify(body),
  });
}

function collection(items, pageSize = 100) {
  return {
    ok: true,
    items: clone(items),
    total: items.length,
    page: 1,
    pageSize,
    totalPages: 1,
  };
}

async function installListAuditRoutes(page) {
  await page.route(
    (url) => url.pathname.startsWith("/api/production-order-new/"),
    async (route) => {
      const request = route.request();
      const url = new URL(request.url());
      const path = url.pathname.replace(/\/+$/, "");
      if (request.method() !== "GET") return route.fallback();
      if (await applyEndpointControl(route, path)) return;

      if (path === "/api/production-order-new/orders") {
        let rows = orders;
        const query = String(url.searchParams.get("q") || "").toLowerCase();
        const stage = url.searchParams.get("stage") || "";
        const step = url.searchParams.get("step") || "";
        if (query) {
          rows = rows.filter((item) =>
            [item.orderNo, item.title, item.customer].some((value) =>
              String(value).toLowerCase().includes(query),
            ),
          );
        }
        if (stage === "contract" || step === "contract") {
          rows = rows.slice(0, 1).map((item) => ({
            ...item,
            stage: "contract",
            stageLabel: "合同中",
            currentStep: "contract",
            currentStepLabel: "合同",
          }));
        } else if (stage || step) {
          rows = rows.filter(
            (item) =>
              (!stage || item.stage === stage) &&
              (!step || item.currentStep === step),
          );
        }
        return json(route, collection(rows));
      }
      if (path.startsWith("/api/production-order-new/orders/")) {
        const orderNo = decodeURIComponent(path.split("/").at(-1));
        const item = orderByNo.get(orderNo) || SMOKE_ORDER;
        return json(route, { ok: true, item: clone(item) });
      }
      if (path === "/api/production-order-new/shipment-orders") {
        return json(route, collection(shipmentOrders));
      }
      if (path === "/api/production-order-new/shipments") {
        return json(route, {
          ...collection(shipments),
          statistics: { byCustomer: [], totalFreight: 900 },
        });
      }
      if (path.startsWith("/api/production-order-new/shipments/")) {
        const shipmentNo = decodeURIComponent(path.split("/").at(-1));
        return json(route, {
          ok: true,
          item: clone(
            shipments.find((item) => item.shipmentNo === shipmentNo) ||
              shipments[0],
          ),
        });
      }
      if (path === "/api/production-order-new/finance/invoice/tasks") {
        return json(route, {
          ...collection(invoiceTasks),
          statistics: { byCustomer: [], taskCount: invoiceTasks.length },
        });
      }
      if (path === "/api/production-order-new/finance/payment/tasks") {
        return json(route, {
          ...collection(paymentTasks),
          statistics: { byCustomer: [], taskCount: paymentTasks.length },
        });
      }
      if (path === "/api/production-order-new/expenses") {
        return json(route, {
          ...collection(expenses),
          statistics: { byCategory: [], totalAmount: 1035, allocationCount: 0 },
        });
      }
      if (path === "/api/production-order-new/bonuses") {
        const eligibleOrders = bonusOrders.filter(
          (item) => item.stage === "done",
        );
        return json(route, {
          ok: true,
          summary: {
            orderCount: bonusOrders.length,
            allOrders: clone(bonusOrders),
            unreachedOrders: clone(
              bonusOrders.filter((item) => item.stage !== "done"),
            ),
            eligibleOrders: clone(eligibleOrders),
            expenseEntries: [],
            salesAmount: 7200,
            ownFactoryAmount: 0,
            expenseAmount: 600,
            totalBonus: eligibleOrders.length * 6,
            rates: { salesRate: 1, ownRate: 1, profitRate: 5 },
          },
          history: [],
        });
      }
      if (path === "/api/production-order-new/urge-tasks") {
        const query = String(url.searchParams.get("q") || "").toLowerCase();
        const rows = query
          ? urges.filter((item) =>
              [item.ticketNo, item.orderNo, item.orderTitle, item.content].some(
                (value) => String(value).toLowerCase().includes(query),
              ),
            )
          : urges;
        return json(route, collection(rows, 300));
      }
      if (path === "/api/production-order-new/workshop-tasks") {
        return json(route, collection(workshopTasks, 500));
      }
      return route.fallback();
    },
  );
}

async function waitForApp(page) {
  await page
    .locator(".app-state[role='status']")
    .waitFor({ state: "detached" });
  await page.locator(".production-order-main").waitFor();
}

async function navigate(page, label, id) {
  const sidebar = page.locator(".platform-sidebar.is-fixed");
  const button = sidebar.getByRole("button", {
    name: new RegExp(`^${label}(?:$|\\s)`),
  });
  await button.click();
  await page.waitForFunction(
    (moduleId) => window.location.hash === `#/${moduleId}`,
    id,
  );
  return button;
}

async function expectUrlParam(page, key, value) {
  await page.waitForFunction(
    ({ urlKey, expected }) =>
      new URLSearchParams(window.location.search).get(urlKey) === expected,
    { urlKey: key, expected: value },
  );
}

async function expectNoUrlParam(page, key) {
  await page.waitForFunction(
    (urlKey) => !new URLSearchParams(window.location.search).has(urlKey),
    key,
  );
}

async function expectFocus(locator, message) {
  assert.equal(
    await locator.evaluate((element) => document.activeElement === element),
    true,
    message,
  );
}

async function scrollToBottom(locator) {
  return locator.evaluate((element) => {
    element.scrollTop = element.scrollHeight;
    return element.scrollTop;
  });
}

async function assertInternalPaginationReset({ page, scroll, next, urlKey }) {
  const before = await scrollToBottom(scroll);
  assert.ok(before > 0, `${urlKey} test data must overflow vertically`);
  await next.click();
  await expectUrlParam(page, urlKey, "2");
  assert.equal(
    await scroll.evaluate((element) => element.scrollTop),
    0,
    `${urlKey} pagination must start the new page at the first row`,
  );
  assert.equal(await page.evaluate(() => window.scrollY), 0);
}

const problems = [];

try {
  const context = await browser.newContext({ viewport });
  const page = await context.newPage();
  await installProductionOrderMocks(page, { includeWorkspace: false });
  await installPlatformApiMocks(page);
  await installListAuditRoutes(page);
  page.on("console", (message) => {
    if (["warning", "error"].includes(message.type())) {
      problems.push(`console: ${message.text()}`);
    }
  });
  page.on("pageerror", (error) => problems.push(`pageerror: ${error.message}`));
  page.on("requestfailed", (request) =>
    problems.push(`requestfailed: ${request.method()} ${request.url()}`),
  );

  await page.goto(`${baseUrl}#/orders`, { waitUntil: "load" });
  await waitForApp(page);
  const orderRows = page.locator("[data-ai-action='orders.open']");
  await orderRows.first().waitFor();
  assert.equal(await orderRows.count(), 45);

  const orderSearch = page.getByRole("searchbox", {
    name: "搜索订单编号、客户或产品",
  });
  await orderSearch.fill("LIST-ORDER-032");
  await expectUrlParam(page, "orders-q", "LIST-ORDER-032");
  await page.waitForFunction(
    () =>
      document.querySelectorAll("[data-ai-action='orders.open']").length === 1,
  );
  await page.getByRole("button", { name: "清除筛选", exact: true }).click();
  await expectNoUrlParam(page, "orders-q");
  await page.waitForFunction(
    () =>
      document.querySelectorAll("[data-ai-action='orders.open']").length === 45,
  );

  const orderStages = page.getByRole("tablist", { name: "订单执行阶段" });
  await orderStages.getByRole("tab", { name: "合同中", exact: true }).click();
  await expectUrlParam(page, "orders-stage", "contract");
  await orderStages
    .getByRole("tab", { name: "全部执行中", exact: true })
    .click();
  await expectNoUrlParam(page, "orders-stage");
  const orderRow = orderRows.nth(20);
  await orderRow.focus();
  const orderScroll = page.locator(".order-table-wrap");
  const orderScrollBefore = await orderScroll.evaluate(
    (element) => element.scrollTop,
  );
  await orderRow.press("Enter");
  const orderDrawer = page.locator(".order-detail-drawer");
  await orderDrawer.waitFor();
  await page.keyboard.press("Escape");
  await orderDrawer.waitFor({ state: "detached" });
  await expectFocus(orderRow, "order detail must return focus to its row");
  assert.equal(
    await orderScroll.evaluate((element) => element.scrollTop),
    orderScrollBefore,
  );

  await navigate(page, "发货", "shipping");
  const shippingRows = page.locator(".shipment-table-row");
  await shippingRows.first().waitFor();
  assert.equal(await shippingRows.count(), 20);
  const shippingScroll = page.locator(".crm-shipment-table-scroll");
  await assertInternalPaginationReset({
    page,
    scroll: shippingScroll,
    next: page.getByRole("button", { name: "下一页", exact: true }),
    urlKey: "shipping-page",
  });
  await page
    .getByRole("tablist", { name: "发货数据视图" })
    .getByRole("tab", { name: "发货流水", exact: true })
    .click();
  await expectUrlParam(page, "shipping-view", "ledger");
  await expectNoUrlParam(page, "shipping-page");
  const shippingSearch = page.getByRole("searchbox", { name: "搜索发货数据" });
  await shippingSearch.fill("不存在的发货记录");
  await expectUrlParam(page, "shipping-q", "不存在的发货记录");
  await page.getByText("暂无发货流水", { exact: true }).waitFor();
  await page.getByRole("button", { name: "清除发货搜索" }).click();
  await expectNoUrlParam(page, "shipping-q");
  const shipmentRow = page.locator(".shipment-table-row").first();
  await shipmentRow.focus();
  await shipmentRow.press("Enter");
  const shipmentDrawer = page
    .getByRole("dialog")
    .filter({ has: page.getByText("LIST-SHIPMENT-001") });
  await shipmentDrawer.waitFor();
  await page.keyboard.press("Escape");
  await shipmentDrawer.waitFor({ state: "detached" });
  await expectFocus(
    shipmentRow,
    "shipment detail must return focus to its row",
  );

  await navigate(page, "开票", "invoice");
  const invoiceRows = page.locator(".crm-finance-order-row");
  await invoiceRows.first().waitFor();
  const invoiceScroll = page.locator(".crm-finance-list-scroll");
  await assertInternalPaginationReset({
    page,
    scroll: invoiceScroll,
    next: page
      .getByRole("navigation", { name: "列表分页" })
      .getByRole("button", { name: "下一页", exact: true }),
    urlKey: "invoice-list-page",
  });
  await page.reload({ waitUntil: "load" });
  await waitForApp(page);
  await invoiceRows.first().waitFor();
  await expectUrlParam(page, "invoice-list-page", "2");
  assert.equal(
    await page
      .getByRole("navigation", { name: "列表分页" })
      .getByRole("button", { name: "2", exact: true })
      .getAttribute("aria-current"),
    "page",
    "refreshing finance page two must preserve the current page",
  );
  assert.equal(
    (await invoiceRows.first().locator("td").first().innerText()).trim(),
    "21",
    "finance page two must resume at row 21 after refresh",
  );
  const invoiceCustomerFilter = page.getByRole("searchbox", {
    name: "搜索客户名称",
  });
  await invoiceCustomerFilter.fill("列表审计客户 032");
  await expectUrlParam(page, "invoice-list-customer", "列表审计客户 032");
  await page.getByRole("button", { name: "重置", exact: true }).click();
  await expectNoUrlParam(page, "invoice-list-customer");
  await page
    .getByRole("tablist", { name: "开票管理视图" })
    .getByRole("tab", { name: "开票流水", exact: true })
    .click();
  const issueButton = page
    .locator('[data-ai-action="invoice.record.issue"]')
    .filter({ hasText: "去开票" })
    .first();
  await issueButton.focus();
  await issueButton.press("Enter");
  const issueDialog = page.getByRole("dialog", { name: /开票登记$/ });
  await issueDialog.waitFor();
  assert.equal(
    await issueDialog.getByRole("heading", { name: "开票登记", exact: true }).count(),
    1,
    "Enter on the inline issue action must open issue mode instead of row detail",
  );
  assert.equal(
    await issueDialog.getByRole("heading", { name: "开票信息", exact: true }).count(),
    0,
    "inline issue action must not fall through to ordinary invoice detail",
  );
  await page.keyboard.press("Escape");
  await issueDialog.waitFor({ state: "detached" });
  await expectFocus(issueButton, "closing invoice issue mode must return focus to its inline action");
  const invoiceLedgerRow = page.locator(".crm-finance-data-row").first();
  await invoiceLedgerRow.focus();
  await invoiceLedgerRow.press("Enter");
  const financeDialog = page.locator(".modal-dialog[role='dialog']");
  try {
    await financeDialog.waitFor({ timeout: 1000 });
  } catch (reason) {
    const dragged = await invoiceLedgerRow.evaluate((element) =>
      element.closest(".crm-finance-list-scroll")?.dataset.dragged || "",
    );
    await invoiceLedgerRow.click();
    await page.waitForTimeout(100);
    const state = await page.evaluate(() => ({
      activeTag: document.activeElement?.tagName || "",
      activeLabel: document.activeElement?.getAttribute?.("aria-label") || "",
      financeRows: document.querySelectorAll(".crm-finance-data-row").length,
      dialogs: document.querySelectorAll("[role='dialog']").length,
      url: `${window.location.pathname}${window.location.search}${window.location.hash}`,
    }));
    throw new Error(`invoice detail did not open: ${JSON.stringify({ state, dragged, problems })}`, { cause: reason });
  }
  await page.keyboard.press("Escape");
  await financeDialog.waitFor({ state: "detached" });
  await expectFocus(
    invoiceLedgerRow,
    "invoice detail must return focus to its row",
  );

  await navigate(page, "收款", "payment");
  await page.locator(".crm-finance-order-row").first().waitFor();
  await page
    .getByRole("tablist", { name: "收款管理视图" })
    .getByRole("tab", { name: "收款流水", exact: true })
    .click();
  await expectUrlParam(page, "payment-view", "ledger");
  const paymentFilter = page.getByRole("searchbox", {
    name: "搜索凭证号或登记时间",
  });
  await paymentFilter.fill("不存在的凭证");
  await page.getByText("暂无收款流水记录", { exact: true }).waitFor();
  await page.getByRole("button", { name: "重置", exact: true }).click();
  await expectNoUrlParam(page, "payment-list-reference");

  await navigate(page, "费用", "expense");
  const expenseRows = page.locator(".expense-table tbody tr[tabindex='0']");
  await expenseRows.first().waitFor();
  assert.equal(await expenseRows.count(), 20);
  const expenseScroll = page.locator(".expense-list-scroll");
  await assertInternalPaginationReset({
    page,
    scroll: expenseScroll,
    next: page.getByRole("button", { name: "费用列表下一页" }),
    urlKey: "expense-page",
  });
  const expenseSearch = page.getByRole("searchbox", { name: "搜索费用" });
  await expenseSearch.fill("不存在的费用");
  await expectUrlParam(page, "expense-q", "不存在的费用");
  await page.getByText("暂无费用记录", { exact: true }).waitFor();
  await page.getByRole("button", { name: "清除费用搜索" }).click();
  await expectNoUrlParam(page, "expense-q");
  const expenseRow = page
    .locator(".expense-table tbody tr[tabindex='0']")
    .first();
  await expenseRow.focus();
  await expenseRow.press("Enter");
  const expenseDrawer = page.getByRole("dialog", { name: /列表审计费用 001/ });
  await expenseDrawer.waitFor();
  await page.keyboard.press("Escape");
  await expenseDrawer.waitFor({ state: "detached" });
  await expectFocus(expenseRow, "expense detail must return focus to its row");

  await navigate(page, "提成管理", "bonus");
  const bonusTabs = page.getByRole("tablist", { name: "提成结算工作区" });
  await bonusTabs.getByRole("tab", { name: "全部", exact: true }).click();
  await expectUrlParam(page, "bonus-view", "all");
  const bonusRows = page.locator("[data-ai-action='bonus.order.select']");
  await bonusRows.first().waitFor();
  const bonusRow = bonusRows.nth(20);
  await bonusRow.focus();
  const bonusScrollBefore = await page
    .locator(".module-content")
    .evaluate((element) => element.scrollTop);
  const bonusOrderNo = await bonusRow
    .locator("td")
    .nth(2)
    .locator("strong")
    .innerText();
  await bonusRow.press("Enter");
  await page.waitForFunction(() => window.location.hash === "#/orders");
  await page.goBack();
  await page.waitForFunction(() => window.location.hash === "#/bonus");
  await page.locator("[data-ai-action='bonus.order.select']").first().waitFor();
  await expectUrlParam(page, "bonus-view", "all");
  const restoredBonusRow = page
    .locator("[data-ai-action='bonus.order.select']")
    .filter({ hasText: bonusOrderNo })
    .first();
  await expectFocus(
    restoredBonusRow,
    "returning from an order must restore the bonus row focus",
  );
  assert.equal(
    await page
      .locator(".module-content")
      .evaluate((element) => element.scrollTop),
    bonusScrollBefore,
    "returning from an order must restore the bonus list position",
  );

  await navigate(page, "任务系统", "tasks");
  const taskSearch = page.getByRole("textbox", {
    name: "搜索任务、订单、客户或催办内容",
  });
  await taskSearch.fill("不存在的催办");
  await taskSearch.press("Enter");
  await expectUrlParam(page, "tasks-q", "不存在的催办");
  await page.getByText("当前筛选条件下没有催办任务", { exact: true }).waitFor();
  await page.getByRole("button", { name: /清空筛选/ }).click();
  await expectNoUrlParam(page, "tasks-q");
  await page
    .getByRole("tablist", { name: "催办任务工作区" })
    .getByRole("tab", { name: "我催办的", exact: true })
    .click();
  await expectUrlParam(page, "tasks-view", "sent");
  const taskOrderButtons = page.getByRole("button", {
    name: "订单详情",
    exact: true,
  });
  const taskOrderButton = taskOrderButtons.nth(20);
  await taskOrderButton.focus();
  const taskScrollBefore = await page
    .locator(".module-content")
    .evaluate((element) => element.scrollTop);
  await taskOrderButton.click();
  await page.waitForFunction(() => window.location.hash === "#/orders");
  await page.goBack();
  await page.waitForFunction(() => window.location.hash === "#/tasks");
  await page
    .getByRole("button", { name: "订单详情", exact: true })
    .first()
    .waitFor();
  await expectUrlParam(page, "tasks-view", "sent");
  const restoredTaskButton = page
    .getByRole("button", { name: "订单详情", exact: true })
    .nth(20);
  await expectFocus(
    restoredTaskButton,
    "returning from an order must restore the task action focus",
  );
  assert.equal(
    await page
      .locator(".module-content")
      .evaluate((element) => element.scrollTop),
    taskScrollBefore,
    "returning from an order must restore the task list position",
  );

  await navigate(page, "车间排单", "workshop");
  const workshopRows = page.locator(
    ".production-task-table tbody tr[data-task-no]",
  );
  await workshopRows.first().waitFor();
  const workshopSearch = page.getByRole("searchbox", { name: "搜索" });
  await workshopSearch.fill("LIST-WORKSHOP-030");
  await expectUrlParam(page, "workshop-q", "LIST-WORKSHOP-030");
  assert.equal(await workshopRows.count(), 1);
  await page.getByRole("button", { name: "清除筛选", exact: true }).click();
  await expectNoUrlParam(page, "workshop-q");

  const reservationButton = page
    .getByRole("button", { name: "预约资源", exact: true })
    .first();
  await reservationButton.focus();
  await reservationButton.press("Enter");
  const reservationDialog = page.getByRole("dialog", {
    name: "预约车间资源",
    exact: true,
  });
  await reservationDialog.waitFor();
  assert.equal(
    await page.locator(".production-task-drawer[role='dialog']").count(),
    0,
    "Enter on the inline reservation action must not open task detail",
  );
  await page.keyboard.press("Escape");
  await reservationDialog.waitFor({ state: "detached" });
  await expectFocus(
    reservationButton,
    "closing resource reservation must return focus to its inline action",
  );

  control("/api/production-order-new/workshop-tasks", { delay: 300 });
  await page.getByRole("button", { name: "刷新", exact: true }).click();
  await page.getByRole("status").filter({ hasText: "正在加载车间" }).waitFor();
  await page.waitForFunction(
    () =>
      !document
        .querySelector(".production-workshop-page")
        ?.getAttribute("aria-busy"),
  );
  control("/api/production-order-new/workshop-tasks", {
    fail: true,
    message: "车间列表读取失败",
  });
  await page.getByRole("button", { name: "刷新", exact: true }).click();
  await page
    .getByRole("alert")
    .filter({ hasText: "车间列表读取失败" })
    .waitFor();
  assert.equal(
    await page.getByText("暂无生产任务单，点击右上角新建。", { exact: true }).count(),
    0,
    "a workshop load failure must not be presented as an empty task list",
  );
  const expectedFailureIndex = problems.findIndex((message) =>
    message.includes("Failed to load resource") && message.includes("500"),
  );
  assert.ok(expectedFailureIndex >= 0, "the intentional workshop 500 should reach the browser");
  problems.splice(expectedFailureIndex, 1);
  const workshopAlert = page
    .getByRole("alert")
    .filter({ hasText: "车间列表读取失败" });
  await workshopAlert.getByRole("button", { name: "重试", exact: true }).click();
  await workshopAlert.waitFor({ state: "detached" });
  await workshopRows.first().waitFor();

  const workshopViewTabs = page.getByRole("tablist", { name: "车间数据视图" });
  const taskViewTab = workshopViewTabs.getByRole("tab", {
    name: "任务单视图",
    exact: true,
  });
  const completedViewTab = workshopViewTabs.getByRole("tab", {
    name: "完成查询",
    exact: true,
  });
  const scheduleViewTab = workshopViewTabs.getByRole("tab", {
    name: "排产看板",
    exact: true,
  });
  await taskViewTab.focus();
  await taskViewTab.press("ArrowRight");
  assert.equal(
    await completedViewTab.getAttribute("aria-selected"),
    "true",
    "workshop ArrowRight must activate the next data view",
  );
  await expectFocus(
    completedViewTab,
    "workshop view selection and focus must move together",
  );
  await expectUrlParam(page, "workshop-view", "completed");
  const completedRow = page
    .locator(".production-completed-table tbody tr")
    .first();
  assert.equal(await completedRow.getAttribute("tabindex"), "0");
  await completedRow.focus();
  await completedRow.press("Enter");
  const workshopDrawer = page.locator(".production-task-drawer[role='dialog']");
  await workshopDrawer.waitFor();
  await page.keyboard.press("Escape");
  await workshopDrawer.waitFor({ state: "detached" });
  await expectFocus(completedRow, "completed workshop row must regain focus");

  await completedViewTab.press("ArrowRight");
  assert.equal(
    await scheduleViewTab.getAttribute("aria-selected"),
    "true",
    "workshop ArrowRight must continue to the schedule view",
  );
  await expectUrlParam(page, "workshop-view", "schedule");
  const sheetAxisTabs = page.getByRole("tablist", {
    name: "钣金生产工序",
  });
  const sheetOrderTab = sheetAxisTabs.getByRole("tab", { name: /^订单，/ });
  const sheetCuttingTab = sheetAxisTabs.getByRole("tab", { name: /^下料，/ });
  const sheetCompleteTab = sheetAxisTabs.getByRole("tab", { name: /^完成，/ });
  await sheetOrderTab.focus();
  await sheetOrderTab.press("ArrowRight");
  assert.equal(
    await sheetCuttingTab.getAttribute("aria-selected"),
    "true",
    "sheet process ArrowRight must activate the next process",
  );
  await expectUrlParam(page, "workshop-sheet-node", "下料");
  await sheetCuttingTab.press("End");
  assert.equal(
    await sheetCompleteTab.getAttribute("aria-selected"),
    "true",
    "sheet process End must activate the final process",
  );
  await sheetCompleteTab.press("ArrowRight");
  assert.equal(
    await sheetOrderTab.getAttribute("aria-selected"),
    "true",
    "sheet process ArrowRight must wrap to the order node",
  );
  await expectNoUrlParam(page, "workshop-sheet-node");
  const scheduleRow = page
    .locator(".production-schedule-table-scroll tbody tr.clickable-row")
    .first();
  assert.equal(await scheduleRow.getAttribute("tabindex"), "0");
  await scheduleRow.focus();
  await scheduleRow.press("Enter");
  await workshopDrawer.waitFor();
  await page.keyboard.press("Escape");
  await workshopDrawer.waitFor({ state: "detached" });
  await expectFocus(scheduleRow, "schedule workshop row must regain focus");

  assert.equal(await page.evaluate(() => window.scrollY), 0);
  assert.deepEqual(problems, []);
  console.log(
    JSON.stringify({
      ok: true,
      viewport,
      pages: [
        "orders",
        "shipping",
        "invoice",
        "payment",
        "expense",
        "bonus",
        "tasks",
        "workshop",
      ],
      pagination: ["shipping", "invoice", "expense"],
      rowFocusReturn: [
        "orders",
        "shipping",
        "invoice",
        "expense",
        "bonus",
        "tasks",
        "workshop",
      ],
      urlState: true,
      loadingEmptyError: true,
      keyboardTabs: ["workshop-views", "sheet-process"],
      inlineActionKeyboard: ["invoice-issue", "workshop-reservation"],
      refreshPreservesPage: ["invoice"],
      inlineRetry: ["workshop"],
    }),
  );
} finally {
  await browser.close();
}
