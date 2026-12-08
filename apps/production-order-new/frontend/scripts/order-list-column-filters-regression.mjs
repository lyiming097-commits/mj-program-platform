import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";

import { chromium } from "playwright";

import { installPlatformApiMocks } from "./browser-test-helpers.mjs";
import { installProductionOrderMocks } from "./production-order-smoke-mocks.mjs";

const baseUrl = process.env.BROWSER_BASE_URL || "http://127.0.0.1:4188/production-order-new/";
const executablePath = process.env.CHROMIUM_PATH || undefined;
const workflowScreenshotPath = process.env.ORDER_WORKFLOW_SCREENSHOT_PATH || "";
const viewport = { width: 1440, height: 900 };
const PAGE_SIZE = 20;

const expectedColumns = [
  "序号",
  "项目名称",
  "签订单位",
  "业务员",
  "商务",
  "订单编号",
  "签订日期",
  "合同金额",
  "产品数量",
  "发货情况",
  "开票金额",
  "收款金额",
  "费用金额",
];

const expectedTableMinWidth = "1940px";

const retiredColumns = ["客户名称", "经销商用户", "合同种类", "我方公司", "项目总金额", "阶段", "合同状态"];
const retiredFilterKeys = ["customerName", "dealerCustomerName", "contractType", "sellerName", "projectTotalAmount", "workflowStage", "status"];

const specialOrder = {
  id: "ORDER-FILTER-SPECIAL",
  contractId: "ORDER-FILTER-SPECIAL",
  opportunityId: "OPPORTUNITY-FILTER-SPECIAL",
  name: "专项组合项目-甲",
  customerName: "专项组合客户-甲",
  dealerCustomerName: "专项唯一经销商",
  buyerName: "专项唯一甲方工商全称有限公司",
  contractNo: "HT-FILTER-UNIQUE-001",
  contractType: "非标合同",
  sellerName: "专项唯一乙方有限公司",
  signingCompany: "专项唯一乙方有限公司",
  signingDate: "2099-12-31",
  contractAmount: 912345.67,
  projectTotalAmount: 987654.32,
  productCount: 37,
  totalProductQuantity: 10,
  shippedProductQuantity: 12,
  remainingProductQuantity: 0,
  shipmentProgressPercent: 120,
  invoiceCompletedAmount: 1140432.0875,
  invoiceProgressPercent: 125,
  paymentCompletedAmount: 912345.67,
  paymentProgressPercent: 100,
  expenseCompletedAmount: 4567.89,
  expenseProgressPercent: 0.5,
  owner: "专项唯一业务员",
  businessUserName: "专项唯一商务",
  contractWorkflowStage: "拆单",
  status: "已作废",
  canEdit: true,
  contractDetails: {
    buyerName: "专项唯一甲方工商全称有限公司",
    buyerBusinessInfo: { fullName: "专项唯一甲方工商全称有限公司" },
    productLines: [],
  },
  splitProductLines: [],
};

const filterCases = [
  { key: "projectName", column: "项目名称", apiKey: "projectName", urlKey: "orders-project", value: specialOrder.name },
  { key: "buyerName", column: "签订单位", apiKey: "buyerName", urlKey: "orders-buyer", value: specialOrder.buyerName },
  { key: "owner", column: "业务员", apiKey: "owner", urlKey: "orders-owner", value: specialOrder.owner },
  { key: "businessUser", column: "商务", apiKey: "businessUser", urlKey: "orders-business", value: specialOrder.businessUserName },
  { key: "contractNo", column: "订单编号", apiKey: "contractNo", urlKey: "orders-contract-no", value: specialOrder.contractNo },
  { key: "signingDate", column: "签订日期", apiKey: "signingDate", urlKey: "orders-signing-date", value: specialOrder.signingDate },
  { key: "contractAmount", column: "合同金额", apiKey: "contractAmount", urlKey: "orders-contract-amount", value: String(specialOrder.contractAmount), numeric: true },
  { key: "productCount", column: "产品数量", apiKey: "productCount", urlKey: "orders-product-count", value: String(specialOrder.productCount), numeric: true },
  { key: "shipmentProgress", column: "发货情况", apiKey: "shipmentProgress", urlKey: "orders-shipment-progress", value: "completed", optionLabel: "已完成", custom: true },
  { key: "invoiceProgress", column: "开票金额", apiKey: "invoiceProgress", urlKey: "orders-invoice-progress", value: "completed", optionLabel: "已完成", custom: true },
  { key: "paymentProgress", column: "收款金额", apiKey: "paymentProgress", urlKey: "orders-payment-progress", value: "completed", optionLabel: "已完成", custom: true },
  { key: "expensePresence", column: "费用金额", apiKey: "expensePresence", urlKey: "orders-expense-presence", value: "present", optionLabel: "有费用", custom: true },
];

const genericOrders = Array.from({ length: 204 }, (_, index) => {
  const number = String(index + 1).padStart(3, "0");
  return {
    id: `ORDER-FILTER-${number}`,
    contractId: `ORDER-FILTER-${number}`,
    opportunityId: `OPPORTUNITY-FILTER-${number}`,
    name: index === 0 ? "专项组合项目-乙" : `常规项目 ${number}`,
    customerName: index === 0 ? "专项组合客户-乙" : `常规客户 ${number}`,
    dealerCustomerName: `常规经销商 ${number}`,
    buyerName: index === 0 ? "专项组合甲方工商全称-乙" : `常规甲方工商全称 ${number}`,
    contractNo: `HT-FILTER-${number}`,
    contractType: "标准合同",
    sellerName: "常规乙方有限公司",
    signingCompany: "常规乙方有限公司",
    signingDate: `2098-${String((index % 12) + 1).padStart(2, "0")}-${String((index % 28) + 1).padStart(2, "0")}`,
    contractAmount: index === 1 ? 0 : 10000 + index,
    projectTotalAmount: 20000 + index,
    productCount: (index % 8) + 1,
    owner: index === 0 ? "专项组合业务员-乙" : `常规业务员 ${index % 5}`,
    businessUserName: `常规商务 ${index % 4}`,
    totalProductQuantity: 10,
    shippedProductQuantity: index === 0 ? 4 : 0,
    remainingProductQuantity: index === 0 ? 6 : 10,
    shipmentProgressPercent: index === 0 ? 40 : 0,
    invoiceCompletedAmount: index === 0 ? 2500 : index === 1 ? 10 : 0,
    invoiceProgressPercent: index === 0 ? 25 : 0,
    paymentCompletedAmount: index === 0 ? 4000 : 0,
    paymentProgressPercent: index === 0 ? 40 : 0,
    expenseCompletedAmount: 0,
    expenseProgressPercent: 0,
    contractWorkflowStage: "合同",
    status: "待审核",
    canEdit: true,
    contractDetails: {
      buyerName: index === 0 ? "专项组合甲方工商全称-乙" : `常规甲方工商全称 ${number}`,
      buyerBusinessInfo: { fullName: index === 0 ? "专项组合甲方工商全称-乙" : `常规甲方工商全称 ${number}` },
      productLines: [],
    },
    splitProductLines: [],
  };
});
const orders = [genericOrders[0], specialOrder, ...genericOrders.slice(1)];
const orderById = new Map(orders.map((order) => [order.id, order]));
const workflowInProgressCounts = Object.freeze({
  contract: orders.length,
  split: 0,
  production: 0,
  shipping: 1,
  invoice: 2,
  payment: 1,
  expense: 1,
  archive: 0,
});

const browser = await chromium.launch({
  headless: true,
  ...(executablePath ? { executablePath } : {}),
  args: ["--no-sandbox"],
});
const problems = [];
const contractRequests = [];
const writeRequests = [];
let workflowCountsAvailable = true;

try {
  const page = await browser.newPage({ viewport });
  await installProductionOrderMocks(page, { includeWorkspace: false });
  await installPlatformApiMocks(page);
  await page.route("**/api/feedback/task-summary", (route) => route.fulfill({
    status: 200,
    contentType: "application/json",
    body: JSON.stringify({ ok: true, pendingCount: 0 }),
  }));
  await installOrderListRoutes(page);

  page.on("console", (message) => {
    if (["warning", "error"].includes(message.type())) problems.push(`console: ${message.text()}`);
  });
  page.on("pageerror", (error) => problems.push(`pageerror: ${error.message}`));
  page.on("requestfailed", (request) => problems.push(`requestfailed: ${request.method()} ${request.url()}`));
  page.on("request", (request) => {
    const url = new URL(request.url());
    if (url.pathname.startsWith("/api/") && !["GET", "HEAD", "OPTIONS"].includes(request.method())) {
      writeRequests.push(`${request.method()} ${url.pathname}${url.search}`);
    }
  });

  await page.goto(orderUrl(), { waitUntil: "load" });
  await waitUntilReady(page);
  const root = page.locator('[data-crm-parity-page="orders"]');
  const scroll = root.locator(".crm-contract-table-scroll");
  const table = scroll.locator("table");
  const rows = table.locator("tbody tr[data-ai-action='orders.open']");
  await rows.first().waitFor();
  writeRequests.length = 0;

  await assertWorkflowOverview(page);
  await assertHeaderContract(table);
  await assertBuyerColumnUsesContractParty(table);
  await assertProgressColumns(table);
  await assertOrderExport(page);
  await assertCrmTableLayout(page, scroll, table);
  await assertNumericPagination(page, root, rows);
  await assertAllFieldFilters(page, root, table, rows);
  await assertCombinedFilters(page, root, table, rows);
  await assertUrlRestoreAndReset(page);
  await assertWorkflowOverviewInteraction(page);
  await assertWorkflowOverview(page);
  await assertWorkflowOverviewUnavailable(page);

  assert.deepEqual(writeRequests, [], "filtering, pagination, URL restore, and reset must not issue writes");
  assert.ok(contractRequests.length >= filterCases.length * 2, "the regression must exercise every server-side filter and clear path");
  assert.equal(contractRequests.every((entry) => entry.method === "GET"), true, "the contract list endpoint must remain read-only");
  assert.equal(
    contractRequests.every(({ search }) => retiredFilterKeys.every((key) => !(key in search))),
    true,
    "retired order-list filters must never reach the list endpoint",
  );
  assert.equal(
    contractRequests.every(({ search }) => search.includeWorkflowOverview === "1"),
    true,
    "every order-list read must request the global workflow overview",
  );
  assert.deepEqual(problems, []);

  console.log(JSON.stringify({
    ok: true,
    viewport,
    columns: expectedColumns.length,
    filters: filterCases.map(({ key }) => key),
    pages: Math.ceil(orders.length / PAGE_SIZE),
    contractReads: contractRequests.length,
    writes: writeRequests.length,
    verified: [
      "double-header",
      "all-column-filters",
      "contract-buyer-only-column",
      "four-progress-columns",
      "progress-boundaries-and-tones",
      "expense-without-progress-element",
      "visible-columns-only-csv-export",
      "column-filters-without-leading-icons",
      "shared-search-fields",
      "combined-server-filtering",
      "frozen-leading-columns",
      "full-row-hover",
      "56px-data-rows",
      "visible-horizontal-scrollbar",
      "numbered-pagination",
      "url-restore-and-reset",
      "filter-click-does-not-open-detail",
      "interactive-workflow-overview",
      "workflow-stage-url-restore",
      "workflow-stage-filter-reset",
      "workflow-stage-empty-state",
      "read-only-filtering",
    ],
  }));
} finally {
  await browser.close();
}

async function installOrderListRoutes(page) {
  await page.route("**/api/production-order-new/crm-parity/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const resource = url.pathname.split("/crm-parity/")[1] || "";
    const method = request.method();
    const response = (body, status = 200) => route.fulfill({
      status,
      contentType: "application/json",
      body: JSON.stringify(body),
    });

    if (method !== "GET") return response({ ok: false, error: "专项回归不允许写操作" }, 405);
    if (resource === "permissions/current") {
      return response({ ok: true, canAccessCrm: true, canManageCrm: true, permission: "admin" });
    }
    if (resource === "products") {
      return response({
        ok: true,
        items: [],
        total: 0,
        page: 1,
        pageSize: 12,
        totalPages: 1,
        categoriesA: [],
        categoriesB: [],
        productDomains: [],
      });
    }
    if (resource === "contracts") {
      const search = Object.fromEntries(url.searchParams);
      contractRequests.push({ method, search });
      const filtered = filterOrders(orders, url.searchParams);
      const pageSize = Math.max(1, Number(url.searchParams.get("pageSize") || PAGE_SIZE));
      const totalPages = Math.max(1, Math.ceil(filtered.length / pageSize));
      const requestedPage = Math.max(1, Number(url.searchParams.get("page") || 1));
      const currentPage = Math.min(requestedPage, totalPages);
      const items = filtered.slice((currentPage - 1) * pageSize, currentPage * pageSize);
      return response({
        ok: true,
        items,
        total: filtered.length,
        page: currentPage,
        pageSize,
        totalPages,
        ...(workflowCountsAvailable ? { workflowInProgressCounts } : {}),
      });
    }
    if (resource.startsWith("contracts/")) {
      const id = decodeURIComponent(resource.slice("contracts/".length));
      return response({ ok: true, item: orderById.get(id) || null });
    }
    return response({ ok: true, items: [], total: 0, page: 1, pageSize: PAGE_SIZE, totalPages: 1 });
  });
}

function filterOrders(items, params) {
  const q = normalized(params.get("q"));
  const workflowInProgressStage = String(params.get("workflowInProgressStage") || "").trim();
  const textFields = [
    ["projectName", (row) => row.name],
    ["buyerName", (row) => row.buyerName],
    ["contractNo", (row) => row.contractNo],
    ["signingDate", (row) => row.signingDate],
    ["owner", (row) => row.owner],
    ["businessUser", (row) => row.businessUserName],
  ];
  const numericFields = [
    ["contractAmount", (row) => row.contractAmount],
    ["productCount", (row) => row.productCount],
  ];
  const categoricalFields = [
    ["shipmentProgress", (row) => completionProgressState(row.shippedProductQuantity, row.totalProductQuantity)],
    ["invoiceProgress", (row) => completionProgressState(row.invoiceCompletedAmount, row.contractAmount)],
    ["paymentProgress", (row) => completionProgressState(row.paymentCompletedAmount, row.contractAmount)],
    ["expensePresence", (row) => Number(row.expenseCompletedAmount || 0) > 0 ? "present" : "none"],
  ];

  return items.filter((row) => {
    if (workflowInProgressStage && !matchesWorkflowInProgressStage(row, workflowInProgressStage)) return false;
    if (q) {
      const searchable = [
        row.name,
        row.buyerName,
        row.contractNo,
      ];
      if (!searchable.some((value) => normalized(value).includes(q))) return false;
    }
    for (const [key, read] of textFields) {
      const expected = normalized(params.get(key));
      if (expected && !normalized(read(row)).includes(expected)) return false;
    }
    for (const [key, read] of numericFields) {
      const rawExpected = String(params.get(key) || "").trim();
      if (rawExpected && Number(read(row)) !== Number(rawExpected)) return false;
    }
    for (const [key, read] of categoricalFields) {
      const expected = String(params.get(key) || "").trim();
      if (expected && read(row) !== expected) return false;
    }
    return true;
  });
}

function matchesWorkflowInProgressStage(row, stage) {
  if (stage === "contract") return true;
  if (stage === "shipping") {
    return completionProgressState(row.shippedProductQuantity, row.totalProductQuantity) === "in_progress";
  }
  if (stage === "invoice") {
    return completionProgressState(row.invoiceCompletedAmount, row.contractAmount) === "in_progress";
  }
  if (stage === "payment") {
    return completionProgressState(row.paymentCompletedAmount, row.contractAmount) === "in_progress";
  }
  if (stage === "expense") return Number(row.expenseCompletedAmount || 0) > 0;
  return false;
}

function completionProgressState(completedValue, totalValue) {
  const completed = Number(completedValue || 0);
  const total = Number(totalValue || 0);
  if (completed <= 0) return "not_started";
  if (total > 0 && completed >= total) return "completed";
  return "in_progress";
}

async function waitUntilReady(page, heading = "订单列表") {
  await page.locator(".app-state[role='status']").waitFor({ state: "detached" });
  await page.getByRole("heading", { name: heading, exact: true }).waitFor();
}

async function assertWorkflowOverview(page) {
  const host = page.locator("#production-order-tabs-host");
  const overview = host.getByRole("region", { name: "订单阶段进行中概览", exact: true });
  await overview.waitFor();
  const items = overview.getByRole("listitem");
  const buttons = overview.getByRole("button");
  assert.equal(await items.count(), 8, "the workflow overview must expose the eight order stages");
  assert.equal(await buttons.count(), 8, "every workflow stage must be a native button");
  assert.deepEqual(
    await items.evaluateAll((elements) => elements.map((element) => ({
      stage: element.dataset.workflowStage,
      count: Number(element.dataset.inProgressCount),
      tag: element.querySelector("button")?.tagName,
      label: element.querySelector("button")?.getAttribute("aria-label"),
      pressed: element.querySelector("button")?.getAttribute("aria-pressed"),
    }))),
    [
      ["contract", "合同"],
      ["split", "拆单"],
      ["production", "生产"],
      ["shipping", "发货"],
      ["invoice", "开票"],
      ["payment", "收款"],
      ["expense", "费用"],
      ["archive", "归档"],
    ].map(([stage, label]) => ({
      stage,
      count: workflowInProgressCounts[stage],
      tag: "BUTTON",
      label: `查看${label}进行中的 ${workflowInProgressCounts[stage]} 个项目`,
      pressed: "false",
    })),
    "the workflow overview must preserve detail-stage order and global in-progress counts",
  );
  assert.equal(await overview.getByRole("tab").count(), 0, "the workflow overview is not a category tablist");
  assert.equal(await overview.getAttribute("aria-busy"), null, "loaded workflow counts must not remain busy");
  assert.ok(workflowInProgressCounts.contract > PAGE_SIZE, "the fixture must prove counts are not derived from the current page");

  const hostBox = await host.boundingBox();
  const overviewBox = await overview.boundingBox();
  const pageBox = await page.locator('[data-crm-parity-page="orders"]').boundingBox();
  assert.ok(hostBox && overviewBox && pageBox, "the workflow overview must have stable desktop geometry");
  assert.ok(Math.abs(hostBox.height - 48) <= 1, `the top overview host must stay 48px high (received ${hostBox.height}px)`);
  assert.ok(Math.abs(overviewBox.height - hostBox.height) <= 1, "the overview must fill the shared top host");
  assert.ok(overviewBox.y + overviewBox.height <= pageBox.y + 1, "the overview must remain above the order list");
}

async function assertWorkflowOverviewInteraction(page) {
  const staleFilters = [filterCase("projectName"), filterCase("owner")];
  await page.goto(orderUrl(Object.fromEntries(staleFilters.map((item) => [item.urlKey, item.value]))), { waitUntil: "load" });
  await waitUntilReady(page);

  let root = page.locator('[data-crm-parity-page="orders"]');
  let table = root.locator(".crm-contract-table-scroll table");
  let rows = table.locator("tbody tr[data-ai-action='orders.open']");
  await waitForOnlySpecialRow(page, rows);
  for (const item of staleFilters) {
    assert.equal(await filterInput(table, item.key).inputValue(), item.value, `${item.column} must start as an active stale column filter`);
  }

  let overview = page
    .locator("#production-order-tabs-host")
    .getByRole("region", { name: "订单阶段进行中概览", exact: true });
  const shippingButton = overview.getByRole("button", { name: "查看发货进行中的 1 个项目", exact: true });
  assert.equal(await shippingButton.getAttribute("aria-pressed"), "false");

  const shippingRequest = waitForContractRequest(page, (url) => (
    url.searchParams.get("workflowInProgressStage") === "shipping"
    && url.searchParams.get("page") === "1"
    && staleFilters.every((item) => !url.searchParams.has(item.apiKey))
  ));
  await shippingButton.click();
  await shippingRequest;
  await waitForUrlParam(page, "orders-workflow-stage", "shipping");
  await page.getByRole("heading", { name: "发货进行中订单", exact: true }).waitFor();
  await page.getByText("共 1 个销售订单", { exact: true }).waitFor();
  await page.waitForFunction((contractNo) => {
    const rendered = [...document.querySelectorAll("tbody tr[data-ai-action='orders.open']")];
    return rendered.length === 1 && rendered[0].textContent.includes(contractNo);
  }, genericOrders[0].contractNo);

  const selectedShippingButton = overview.getByRole("button", { name: "取消筛选发货进行中的 1 个项目", exact: true });
  assert.equal(await selectedShippingButton.getAttribute("aria-pressed"), "true");
  assert.equal(
    await overview.getByRole("button").evaluateAll((elements) => elements.filter((element) => element.getAttribute("aria-pressed") === "true").length),
    1,
    "only the selected workflow stage may expose aria-pressed=true",
  );
  for (const item of staleFilters) {
    await waitForNoUrlParam(page, item.urlKey);
    assert.equal(await filterInput(table, item.key).inputValue(), "", `${item.column} must clear when a workflow stage is selected`);
  }
  assert.equal(new URL(page.url()).searchParams.has("orders-page"), false, "workflow selection must reset pagination");
  if (workflowScreenshotPath) await page.screenshot({ path: workflowScreenshotPath, fullPage: false });

  const restoreRequest = waitForContractRequest(page, (url) => url.searchParams.get("workflowInProgressStage") === "shipping");
  await page.reload({ waitUntil: "load" });
  await restoreRequest;
  await waitUntilReady(page, "发货进行中订单");
  overview = page
    .locator("#production-order-tabs-host")
    .getByRole("region", { name: "订单阶段进行中概览", exact: true });
  assert.equal(
    await overview.getByRole("button", { name: "取消筛选发货进行中的 1 个项目", exact: true }).getAttribute("aria-pressed"),
    "true",
    "the workflow stage must restore from the URL after refresh",
  );
  await page.getByText("共 1 个销售订单", { exact: true }).waitFor();

  const cancelRequest = waitForContractRequest(page, (url) => !url.searchParams.has("workflowInProgressStage"));
  await overview.getByRole("button", { name: "取消筛选发货进行中的 1 个项目", exact: true }).click();
  await cancelRequest;
  await waitForNoUrlParam(page, "orders-workflow-stage");
  await page.getByRole("heading", { name: "订单列表", exact: true }).waitFor();
  await waitForRowCount(page, PAGE_SIZE);
  assert.equal(
    await overview.getByRole("button").evaluateAll((elements) => elements.every((element) => element.getAttribute("aria-pressed") === "false")),
    true,
    "clicking the selected workflow stage must clear the pressed state",
  );

  const emptyRequest = waitForContractRequest(page, (url) => url.searchParams.get("workflowInProgressStage") === "production");
  await overview.getByRole("button", { name: "查看生产进行中的 0 个项目", exact: true }).click();
  await emptyRequest;
  await waitForUrlParam(page, "orders-workflow-stage", "production");
  await page.getByRole("heading", { name: "生产进行中订单", exact: true }).waitFor();
  await page.getByText("共 0 个销售订单", { exact: true }).waitFor();
  await page.getByText("暂无生产进行中的订单", { exact: true }).waitFor();
  assert.equal(await page.locator("tbody tr[data-ai-action='orders.open']").count(), 0, "a zero-count workflow stage must render no order rows");
  assert.equal(
    await overview.getByRole("button", { name: "取消筛选生产进行中的 0 个项目", exact: true }).getAttribute("aria-pressed"),
    "true",
  );

  const clearEmptyRequest = waitForContractRequest(page, (url) => !url.searchParams.has("workflowInProgressStage"));
  await overview.getByRole("button", { name: "取消筛选生产进行中的 0 个项目", exact: true }).click();
  await clearEmptyRequest;
  await waitForNoUrlParam(page, "orders-workflow-stage");
  await page.getByRole("heading", { name: "订单列表", exact: true }).waitFor();
  await waitForRowCount(page, PAGE_SIZE);
}

async function assertWorkflowOverviewUnavailable(page) {
  workflowCountsAvailable = false;
  await page.reload({ waitUntil: "load" });
  await waitUntilReady(page);

  const overview = page
    .locator("#production-order-tabs-host")
    .getByRole("region", { name: "订单阶段进行中概览", exact: true });
  await overview.waitFor();
  const items = overview.getByRole("listitem");
  assert.equal(await items.count(), 8, "an unavailable overview must preserve the eight-stage layout");
  assert.equal(await overview.getByRole("button").count(), 8, "unavailable counts must not remove stage actions");
  assert.deepEqual(
    await items.evaluateAll((elements) => elements.map((element) => ({
      count: element.getAttribute("data-in-progress-count"),
      label: element.querySelector("button")?.getAttribute("aria-label"),
      pressed: element.querySelector("button")?.getAttribute("aria-pressed"),
      text: element.querySelector("strong")?.textContent?.trim(),
    }))),
    ["合同", "拆单", "生产", "发货", "开票", "收款", "费用", "归档"].map((label) => ({
      count: null,
      label: `查看${label}进行中的项目，数量暂不可用`,
      pressed: "false",
      text: "-",
    })),
    "a missing overview response must not be presented as eight trusted zero counts",
  );
  assert.match(
    await overview.locator(".sr-only").innerText(),
    /暂不可用/,
    "the unavailable state must remain readable to assistive technology and automation",
  );
}

async function assertHeaderContract(table) {
  const headerRows = table.locator("thead tr");
  assert.equal(await headerRows.count(), 2, "the order table must use the CRM two-level header");
  assert.deepEqual(
    (await headerRows.first().getByRole("columnheader").allTextContents()).map((value) => value.trim()),
    expectedColumns,
  );
  assert.equal(await headerRows.nth(1).locator(":scope > th").count(), expectedColumns.length);

  const filterKeys = await table.locator("thead [data-ai-filter]").evaluateAll((elements) => (
    [...new Set(elements.map((element) => element.getAttribute("data-ai-filter")))]
  ));
  assert.deepEqual(filterKeys.sort(), filterCases.map(({ key }) => key).sort(), "every business column must expose one stable filter hook");
  assert.equal(await table.locator("thead select").count(), 0, "column filters must not use native select controls");
  for (const column of retiredColumns) {
    assert.equal(
      await headerRows.first().getByRole("columnheader", { name: column, exact: true }).count(),
      0,
      `${column} is not a real order-list field and must stay removed`,
    );
  }
  for (const key of retiredFilterKeys) {
    assert.equal(
      await table.locator(`thead [data-ai-filter="${key}"]`).count(),
      0,
      `${key} must not remain as a hidden order-list filter`,
    );
  }

  const textFilterFields = table.locator("thead .order-list-filter-field");
  assert.equal(await textFilterFields.count(), filterCases.filter(({ custom }) => !custom).length, "all text filters must use the shared CRM field");
  assert.equal(await textFilterFields.locator(":scope > svg").count(), 0, "column filter fields must not render leading icons over their placeholder text");

  for (const item of filterCases) {
    const input = filterInput(table, item.key);
    assert.equal(await input.count(), 1, `${item.column} must expose one filter input`);
    assert.equal(await input.getAttribute("type"), "search", `${item.column} filter must use searchable CRM control semantics`);
    const accessibleName = normalizeLabel(await input.getAttribute("aria-label"));
    assert.ok(accessibleName.includes(normalizeLabel(item.column)), `${item.column} filter needs an accessible name`);
    if (item.custom) assert.equal(await input.getAttribute("aria-haspopup"), "dialog", `${item.column} must use the custom searchable menu`);
  }
}

async function assertBuyerColumnUsesContractParty(table) {
  const firstRow = table.locator("tbody tr[data-ai-action='orders.open']").first();
  assert.equal(await firstRow.locator("td").count(), expectedColumns.length, "each order row must match the retained columns");
  assert.equal((await firstRow.locator("td").nth(2).innerText()).trim(), genericOrders[0].buyerName, "甲方 must display the contract buyerName");
  const visibleText = await firstRow.innerText();
  assert.equal(visibleText.includes(genericOrders[0].customerName), false, "the CRM customer snapshot must not leak into the order list");
  assert.equal(visibleText.includes(genericOrders[0].dealerCustomerName), false, "the CRM dealer snapshot must not leak into the order list");
  assert.equal(visibleText.includes(genericOrders[0].contractType), false, "contract type must not remain in the order list");
  assert.equal(visibleText.includes(genericOrders[0].sellerName), false, "seller must not remain in the order list");
}

async function assertProgressColumns(table) {
  const rows = table.locator("tbody tr[data-ai-action='orders.open']");
  const partialRow = rows.first();
  const overageRow = rows.nth(1);
  const fieldSelectors = {
    shipping: "[data-ai-field='orders.list.shipping-progress']",
    invoice: "[data-ai-field='orders.list.invoice-progress']",
    payment: "[data-ai-field='orders.list.payment-progress']",
    expense: "[data-ai-field='orders.list.expense-progress']",
  };

  assert.equal(await partialRow.locator("td").count(), expectedColumns.length, "each order row must render all 13 columns");
  assert.equal(await partialRow.locator(fieldSelectors.shipping).getAttribute("aria-label"), "已发 4 / 未发 6（40%）");
  assert.equal(await partialRow.locator(fieldSelectors.invoice).getAttribute("aria-label"), "开票金额 ¥2,500.00 / ¥10,000.00（25%）");
  assert.equal(await partialRow.locator(fieldSelectors.payment).getAttribute("aria-label"), "收款金额 ¥4,000.00 / ¥10,000.00（40%）");
  assert.equal(await partialRow.locator(fieldSelectors.expense).getAttribute("aria-label"), "费用金额 ¥0.00（占合同额 0%）");
  for (const key of ["shipping", "invoice", "payment"]) {
    assert.equal(await partialRow.locator(fieldSelectors[key]).locator("progress").count(), 1, `${key} must expose one compact progress bar`);
    assert.equal(await partialRow.locator(fieldSelectors[key]).evaluate((element) => element.classList.contains("is-active")), true, `${key} partial state must use the active tone`);
  }
  assert.equal(await partialRow.locator(fieldSelectors.expense).locator("progress").count(), 0, "expense amount must not render a progress bar");
  assert.equal(await partialRow.locator(fieldSelectors.expense).evaluate((element) => element.classList.contains("is-zero")), true, "zero expense must use the neutral tone");

  assert.equal(await overageRow.locator(fieldSelectors.shipping).getAttribute("aria-label"), "已发 12 / 未发 0（120%）");
  assert.equal(await overageRow.locator(fieldSelectors.invoice).getAttribute("aria-label"), "开票金额 ¥1,140,432.09 / ¥912,345.67（125%）");
  assert.equal(await overageRow.locator(fieldSelectors.payment).getAttribute("aria-label"), "收款金额 ¥912,345.67 / ¥912,345.67（100%）");
  assert.equal(await overageRow.locator(fieldSelectors.expense).getAttribute("aria-label"), "费用金额 ¥4,567.89（占合同额 0.5%）");
  assert.equal(await overageRow.locator(fieldSelectors.shipping).evaluate((element) => element.classList.contains("is-over")), true, "over-shipment must use the warning tone");
  assert.equal(await overageRow.locator(fieldSelectors.invoice).evaluate((element) => element.classList.contains("is-over")), true, "over-invoicing must use the warning tone");
  assert.equal(await overageRow.locator(fieldSelectors.payment).evaluate((element) => element.classList.contains("is-complete")), true, "100% payment must use the completed tone");
  assert.equal(await overageRow.locator(fieldSelectors.expense).evaluate((element) => element.classList.contains("is-active")), true, "nonzero expense must use the active tone");

  const tones = await overageRow.evaluate((element) => {
    const read = (selector) => getComputedStyle(element.querySelector(selector)).getPropertyValue("--order-list-progress-color").trim();
    return {
      shipment: read("[data-ai-field='orders.list.shipping-progress']"),
      invoice: read("[data-ai-field='orders.list.invoice-progress']"),
      payment: read("[data-ai-field='orders.list.payment-progress']"),
      expense: read("[data-ai-field='orders.list.expense-progress']"),
    };
  });
  assert.deepEqual(tones, {
    shipment: "#ea580c",
    invoice: "#ea580c",
    payment: "#16a34a",
    expense: "#2563eb",
  }, "progress states must keep distinct warning, complete, and active colors");

  for (const key of ["shipping", "invoice"]) {
    assert.equal(await overageRow.locator(fieldSelectors[key]).locator("progress").evaluate((element) => element.value), 100, `${key} bar must clamp at 100 while its text preserves the overage`);
  }

  const zeroContractAmountRow = rows.nth(2);
  assert.equal(
    await zeroContractAmountRow.locator(fieldSelectors.invoice).getAttribute("aria-label"),
    "开票金额 ¥10.00 / ¥0.00（0%）",
    "zero contract amount must stay finite even when completed invoice data exists",
  );
  assert.equal(
    await zeroContractAmountRow.locator(fieldSelectors.invoice).evaluate((element) => element.classList.contains("is-zero")),
    true,
    "a zero denominator must use the neutral percentage tone",
  );
}

async function assertOrderExport(page) {
  const downloadEvent = page.waitForEvent("download");
  await page.getByRole("button", { name: "导出当前订单列表", exact: true }).click();
  const download = await downloadEvent;
  const csv = await readFile(await download.path(), "utf8");
  const [header, firstRow = "", overageRow = ""] = csv.replace(/^\ufeff/, "").split(/\r?\n/);
  assert.equal(header, expectedColumns.map((column) => `"${column}"`).join(","), "the CSV export must match the visible order columns");
  assert.ok(firstRow.includes(genericOrders[0].buyerName), "the CSV export must include the contract buyerName");
  assert.equal(firstRow.includes(genericOrders[0].customerName), false, "the CSV export must exclude the CRM customer snapshot");
  assert.equal(firstRow.includes(genericOrders[0].dealerCustomerName), false, "the CSV export must exclude the CRM dealer snapshot");
  assert.equal(firstRow.includes(genericOrders[0].contractType), false, "the CSV export must exclude contract type");
  assert.equal(firstRow.includes(genericOrders[0].sellerName), false, "the CSV export must exclude seller");
  assert.ok(firstRow.includes("已发 4 / 未发 6（40%）"), "the CSV export must include the visible shipment summary");
  assert.ok(firstRow.includes("¥2,500.00 / ¥10,000.00（25%）"), "the CSV export must include the visible invoice summary");
  assert.ok(firstRow.includes("¥4,000.00 / ¥10,000.00（40%）"), "the CSV export must include the visible payment summary");
  assert.ok(firstRow.includes("¥0.00（占合同额 0%）"), "the CSV export must include the visible expense amount");
  assert.ok(overageRow.includes("已发 12 / 未发 0（120%）"), "the CSV export must preserve shipment percentages over 100%");
  assert.ok(overageRow.includes("¥1,140,432.09 / ¥912,345.67（125%）"), "the CSV export must preserve invoice percentages over 100%");
}

async function assertCrmTableLayout(page, scroll, table) {
  const metrics = await table.evaluate((element) => {
    const scroller = element.closest(".crm-contract-table-scroll");
    const heading = element.querySelector("thead tr:first-child th");
    const filter = element.querySelector("thead tr:nth-child(2) [data-ai-filter='projectName'] input");
    const projectName = element.querySelector("tbody tr[data-ai-action='orders.open'] td:nth-child(2) strong");
    const headingStyle = getComputedStyle(heading);
    const filterStyle = getComputedStyle(filter);
    const projectNameStyle = getComputedStyle(projectName);
    const buyerHeading = element.querySelector("thead tr:first-child th:nth-child(3)");
    const headingCells = element.querySelectorAll("thead tr:first-child th");
    const firstDataRow = element.querySelector("tbody tr[data-ai-action='orders.open']");
    return {
      tableLayout: getComputedStyle(element).tableLayout,
      tableMinWidth: getComputedStyle(element).minWidth,
      buyerColumnWidth: buyerHeading.getBoundingClientRect().width,
      shipmentColumnWidth: headingCells[9].getBoundingClientRect().width,
      invoiceColumnWidth: headingCells[10].getBoundingClientRect().width,
      paymentColumnWidth: headingCells[11].getBoundingClientRect().width,
      expenseColumnWidth: headingCells[12].getBoundingClientRect().width,
      dataRowHeight: firstDataRow.getBoundingClientRect().height,
      clientWidth: scroller.clientWidth,
      scrollWidth: scroller.scrollWidth,
      clientHeight: scroller.clientHeight,
      scrollHeight: scroller.scrollHeight,
      theadPosition: getComputedStyle(element.tHead).position,
      theadTop: getComputedStyle(element.tHead).top,
      headingFontSize: headingStyle.fontSize,
      headingFontWeight: headingStyle.fontWeight,
      filterHeight: filterStyle.height,
      filterRadius: filterStyle.borderRadius,
      filterPaddingLeft: filterStyle.paddingLeft,
      projectLineClamp: projectNameStyle.webkitLineClamp,
      scrollbarWidth: getComputedStyle(scroller).scrollbarWidth,
      webkitScrollbarHeight: getComputedStyle(scroller, "::-webkit-scrollbar").height,
    };
  });
  assert.equal(metrics.tableLayout, "fixed", "CRM-style order columns must retain fixed widths");
  assert.equal(metrics.tableMinWidth, expectedTableMinWidth, "the 13 retained columns must use their exact combined table width");
  assert.ok(metrics.buyerColumnWidth >= 199 && metrics.buyerColumnWidth <= 230, "the contract buyer column must stay near its 200px metric");
  assert.ok(Math.abs(metrics.shipmentColumnWidth - 180) <= 1, "shipment progress must retain its 180px column metric");
  assert.ok(Math.abs(metrics.invoiceColumnWidth - 200) <= 1, "invoice progress must retain its 200px column metric");
  assert.ok(Math.abs(metrics.paymentColumnWidth - 200) <= 1, "payment progress must retain its 200px column metric");
  assert.ok(Math.abs(metrics.expenseColumnWidth - 184) <= 1, "expense amount must retain its 184px column metric");
  assert.ok(Math.abs(metrics.dataRowHeight - 56) <= 1, "order data rows must remain 56px high");
  assert.ok(metrics.scrollWidth > metrics.clientWidth, "the 1940px table must scroll horizontally inside its workspace");
  assert.ok(metrics.scrollHeight > metrics.clientHeight, "paged rows must scroll inside the table viewport");
  assert.notEqual(metrics.scrollbarWidth, "none", "the horizontal scrollbar must remain discoverable");
  assert.equal(metrics.webkitScrollbarHeight, "8px", "the visible horizontal scrollbar must remain 8px high");
  assert.equal(metrics.theadPosition, "sticky");
  assert.equal(metrics.theadTop, "0px");
  assert.equal(metrics.headingFontSize, "13px", "the order heading must match the CRM customer table type scale");
  assert.equal(metrics.headingFontWeight, "800", "the order heading must match the CRM customer table emphasis");
  assert.equal(metrics.filterHeight, "30px", "field filters must match the CRM customer table control height");
  assert.equal(metrics.filterRadius, "8px", "field filters must match the CRM customer table control radius");
  assert.equal(metrics.filterPaddingLeft, "8px", "field filter text must use the space released by the removed search icon");
  assert.equal(metrics.projectLineClamp, "3", "project names must use the CRM customer table wrapping treatment");

  const zebraRow = table.locator("tbody tr[data-ai-action='orders.open']").nth(1);
  await zebraRow.hover();
  const hoverBackgrounds = await zebraRow.locator("td").evaluateAll((cells) => (
    cells.map((cell) => getComputedStyle(cell).backgroundColor)
  ));
  assert.deepEqual(
    hoverBackgrounds.slice(0, 2),
    ["rgb(234, 243, 255)", "rgb(234, 243, 255)"],
    "the frozen cells must retain the CRM raised hover treatment",
  );
  assert.equal(
    hoverBackgrounds.slice(2).every((color) => color === "rgb(239, 246, 255)"),
    true,
    "every non-frozen cell must receive the full-row CRM hover treatment",
  );

  const documentMetrics = await page.evaluate(() => ({
    clientWidth: document.documentElement.clientWidth,
    scrollWidth: document.documentElement.scrollWidth,
    windowY: window.scrollY,
  }));
  assert.equal(documentMetrics.scrollWidth, documentMetrics.clientWidth, "the table must not create page-level horizontal overflow");
  assert.equal(documentMetrics.windowY, 0, "the desktop page must not scroll outside its table workspace");

  await page.setViewportSize({ width: 1180, height: viewport.height });
  await page.waitForFunction(() => {
    const element = document.querySelector(".crm-contract-table-scroll");
    return element && element.scrollWidth > element.clientWidth;
  });
  await scroll.evaluate((element) => {
    element.scrollLeft = element.scrollWidth;
    element.scrollTop = element.scrollHeight;
  });
  await page.waitForFunction(() => {
    const element = document.querySelector(".crm-contract-table-scroll");
    return element && element.scrollLeft > 0 && element.scrollTop > 0;
  });

  const frozen = await table.evaluate((element) => {
    const scroller = element.closest(".crm-contract-table-scroll");
    const scrollBox = scroller.getBoundingClientRect();
    const selectors = [
      "thead tr:nth-child(1) th:nth-child(1)",
      "thead tr:nth-child(1) th:nth-child(2)",
      "thead tr:nth-child(2) th:nth-child(1)",
      "thead tr:nth-child(2) th:nth-child(2)",
      "tbody tr[data-ai-action='orders.open'] td:nth-child(1)",
      "tbody tr[data-ai-action='orders.open'] td:nth-child(2)",
    ];
    return {
      scrollLeft: scroller.scrollLeft,
      scrollTop: scroller.scrollTop,
      scrollLeftEdge: scrollBox.left,
      scrollTopEdge: scrollBox.top,
      cells: selectors.map((selector) => {
        const cell = element.querySelector(selector);
        const box = cell.getBoundingClientRect();
        const style = getComputedStyle(cell);
        return { selector, position: style.position, left: style.left, x: box.x, width: box.width, top: box.top };
      }),
    };
  });
  assert.ok(frozen.scrollLeft > 0 && frozen.scrollTop > 0);
  for (const [index, cell] of frozen.cells.entries()) {
    assert.equal(cell.position, "sticky", `${cell.selector} must be frozen`);
    const isLeading = index % 2 === 0;
    assert.equal(cell.left, isLeading ? "0px" : "48px", `${cell.selector} must use the CRM leading-column offset`);
    assert.ok(Math.abs(cell.x - (frozen.scrollLeftEdge + (isLeading ? 0 : 48))) <= 2, `${cell.selector} moved outside its frozen position`);
  }
  assert.ok(frozen.cells[0].width >= 47 && frozen.cells[0].width <= 49, "the CRM index column must remain 48px wide");
  assert.ok(frozen.cells[0].top >= frozen.scrollTopEdge - 2, "the header must stay visible after vertical scrolling");

  await scroll.evaluate((element) => {
    element.scrollLeft = 0;
    element.scrollTop = 0;
  });
  await page.setViewportSize(viewport);
}

async function assertNumericPagination(page, root, rows) {
  assert.equal(await rows.count(), PAGE_SIZE);
  const pageTwo = root.getByRole("button", { name: "第 2 页", exact: true });
  const lastPage = root.getByRole("button", { name: "第 11 页", exact: true });
  assert.equal(await pageTwo.count(), 1, "numbered pagination must expose page 2");
  assert.equal(await lastPage.count(), 1, "numbered pagination must expose the last page");

  const pageRequest = waitForContractRequest(page, (url) => url.searchParams.get("page") === "2");
  await pageTwo.click();
  await pageRequest;
  await waitForUrlParam(page, "orders-page", "2");
  await page.waitForFunction(() => document.querySelector("tbody tr[data-ai-action='orders.open'] td")?.textContent?.trim() === "21");
  assert.equal((await rows.first().locator("td").first().textContent()).trim(), "21");

  await page.reload({ waitUntil: "load" });
  await waitUntilReady(page);
  const restoredRows = page.locator(".crm-contract-table-scroll tbody tr[data-ai-action='orders.open']");
  await restoredRows.first().waitFor();
  assert.equal((await restoredRows.first().locator("td").first().textContent()).trim(), "21", "page number must restore from the URL");
}

async function assertAllFieldFilters(page, root, table, rows) {
  for (const item of filterCases) {
    const requestPromise = waitForContractRequest(page, (url) => url.searchParams.get(item.apiKey) === item.value && url.searchParams.get("page") === "1");
    await setFilter(page, table, item, item.value);
    await requestPromise;
    await waitForUrlParam(page, item.urlKey, item.value);
    await waitForOnlySpecialRow(page, rows);
    assert.equal(new URL(page.url()).searchParams.has("orders-page"), false, `${item.column} must reset pagination`);
    assert.equal(await page.getByRole("dialog", { name: /订单/ }).count(), 0, `${item.column} filtering must not open order details`);

    const clear = filterInput(table, item.key).locator("xpath=..").getByRole("button", { name: /^清除/ });
    assert.equal(await clear.count(), 1, `${item.column} must expose an explicit clear action`);
    const clearRequest = waitForContractRequest(page, (url) => !url.searchParams.has(item.apiKey));
    await clear.click();
    await clearRequest;
    await waitForNoUrlParam(page, item.urlKey);
    await waitForRowCount(page, PAGE_SIZE);
    assert.equal(await filterInput(table, item.key).inputValue(), "", `${item.column} clear action must empty its control`);
  }

  assert.equal(await root.getByRole("button", { name: /重置/ }).count(), 0, "reset should stay hidden when no filter is active");
}

async function assertCombinedFilters(page, root, table, rows) {
  let requestPromise = waitForContractRequest(page, (url) => url.searchParams.get("projectName") === "专项组合项目");
  await setFilter(page, table, filterCase("projectName"), "专项组合项目");
  await requestPromise;
  await page.waitForFunction(() => document.querySelectorAll("tbody tr[data-ai-action='orders.open']").length === 2);

  requestPromise = waitForContractRequest(page, (url) => (
    url.searchParams.get("projectName") === "专项组合项目"
    && url.searchParams.get("buyerName") === specialOrder.buyerName
  ));
  await setFilter(page, table, filterCase("buyerName"), specialOrder.buyerName);
  await requestPromise;
  await waitForOnlySpecialRow(page, rows);

  requestPromise = waitForContractRequest(page, (url) => (
    url.searchParams.get("projectName") === "专项组合项目"
    && url.searchParams.get("buyerName") === specialOrder.buyerName
    && url.searchParams.get("owner") === specialOrder.owner
  ));
  await setFilter(page, table, filterCase("owner"), specialOrder.owner);
  await requestPromise;
  await waitForOnlySpecialRow(page, rows);

  requestPromise = waitForContractRequest(page, (url) => (
    url.searchParams.get("projectName") === "专项组合项目"
    && url.searchParams.get("buyerName") === specialOrder.buyerName
    && url.searchParams.get("owner") === specialOrder.owner
    && url.searchParams.get("shipmentProgress") === "completed"
  ));
  await setFilter(page, table, filterCase("shipmentProgress"), "completed");
  await requestPromise;
  await waitForOnlySpecialRow(page, rows);

  const reset = root.getByRole("button", { name: /重置/ });
  assert.equal(await reset.count(), 1, "combined filters must expose the CRM reset action");
  const resetRequest = waitForContractRequest(page, (url) => (
    !url.searchParams.has("projectName")
    && !url.searchParams.has("buyerName")
    && !url.searchParams.has("owner")
    && !url.searchParams.has("shipmentProgress")
  ));
  await reset.click();
  await resetRequest;
  await waitForRowCount(page, PAGE_SIZE);
}

async function assertUrlRestoreAndReset(page) {
  const restoredFilters = [
    filterCase("projectName"),
    filterCase("owner"),
    filterCase("contractAmount"),
    filterCase("shipmentProgress"),
    filterCase("invoiceProgress"),
    filterCase("paymentProgress"),
    filterCase("expensePresence"),
  ];
  const params = {
    ...Object.fromEntries(restoredFilters.map((item) => [item.urlKey, item.value])),
    "orders-q": "专项组合",
    "orders-contract-type": specialOrder.contractType,
    "orders-seller": specialOrder.sellerName,
  };
  await page.goto(orderUrl(params), { waitUntil: "load" });
  await waitUntilReady(page);
  let table = page.locator(".crm-contract-table-scroll table");
  let rows = table.locator("tbody tr[data-ai-action='orders.open']");
  await waitForOnlySpecialRow(page, rows);
  assert.equal(await page.getByRole("searchbox", { name: "搜索项目、客户或订单编号", exact: true }).inputValue(), "专项组合");
  assert.equal(new URL(page.url()).searchParams.has("orders-contract-type"), false, "retired contract type URL state must be discarded");
  assert.equal(new URL(page.url()).searchParams.has("orders-seller"), false, "retired seller URL state must be discarded");
  for (const item of restoredFilters) {
    assert.equal(await filterInput(table, item.key).inputValue(), filterDisplayValue(item), `${item.column} must restore from a deep link`);
  }

  await page.reload({ waitUntil: "load" });
  await waitUntilReady(page);
  table = page.locator(".crm-contract-table-scroll table");
  rows = table.locator("tbody tr[data-ai-action='orders.open']");
  await waitForOnlySpecialRow(page, rows);
  assert.equal(await page.getByRole("searchbox", { name: "搜索项目、客户或订单编号", exact: true }).inputValue(), "专项组合");
  for (const item of restoredFilters) {
    assert.equal(await filterInput(table, item.key).inputValue(), filterDisplayValue(item), `${item.column} must survive reload`);
  }

  const reset = page.locator('[data-crm-parity-page="orders"]').getByRole("button", { name: /重置/ });
  const resetRequest = waitForContractRequest(page, (url) => filterCases.every((item) => !url.searchParams.has(item.apiKey)));
  await reset.click();
  await resetRequest;
  await waitForRowCount(page, PAGE_SIZE);
  for (const item of filterCases) {
    assert.equal(new URL(page.url()).searchParams.has(item.urlKey), false, `${item.urlKey} must be removed by reset`);
    assert.equal(await filterInput(table, item.key).inputValue(), "", `${item.column} must be empty after reset`);
  }
  assert.equal(new URL(page.url()).searchParams.has("orders-page"), false);
  assert.equal(new URL(page.url()).searchParams.has("orders-q"), false);
}

async function setFilter(page, table, item, value) {
  const input = filterInput(table, item.key);
  await input.scrollIntoViewIfNeeded();
  await input.click();
  if (!item.custom) {
    await input.fill(value);
    return;
  }
  const label = await input.getAttribute("aria-label");
  const listbox = page.getByRole("listbox", { name: label, exact: true });
  await listbox.waitFor();
  await listbox.getByRole("option", { name: item.optionLabel || value, exact: true }).click();
}

function filterDisplayValue(item) {
  return item.optionLabel || item.value;
}

function filterInput(table, key) {
  return table.locator(`thead [data-ai-filter="${key}"] input, thead input[data-ai-filter="${key}"]`).first();
}

function filterCase(key) {
  const item = filterCases.find((candidate) => candidate.key === key);
  assert.ok(item, `missing filter case for ${key}`);
  return item;
}

function waitForContractRequest(page, predicate) {
  return page.waitForRequest((request) => {
    const url = new URL(request.url());
    return request.method() === "GET"
      && url.pathname.endsWith("/crm-parity/contracts")
      && predicate(url);
  });
}

async function waitForOnlySpecialRow(page, rows) {
  await page.waitForFunction((contractNo) => {
    const rendered = [...document.querySelectorAll("tbody tr[data-ai-action='orders.open']")];
    return rendered.length === 1 && rendered[0].textContent.includes(contractNo);
  }, specialOrder.contractNo);
  assert.equal(await rows.count(), 1);
}

async function waitForRowCount(page, expected) {
  await page.waitForFunction((count) => document.querySelectorAll("tbody tr[data-ai-action='orders.open']").length === count, expected);
}

async function waitForUrlParam(page, key, expected) {
  await page.waitForFunction(
    ({ key: paramKey, expected: paramValue }) => new URL(window.location.href).searchParams.get(paramKey) === paramValue,
    { key, expected },
  );
}

async function waitForNoUrlParam(page, key) {
  await page.waitForFunction((paramKey) => !new URL(window.location.href).searchParams.has(paramKey), key);
}

function orderUrl(params = {}) {
  const url = new URL(baseUrl);
  url.search = "";
  for (const [key, value] of Object.entries(params)) url.searchParams.set(key, value);
  url.hash = "/orders";
  return url.toString();
}

function normalized(value) {
  return String(value || "").trim().toLowerCase();
}

function normalizeLabel(value) {
  return String(value || "").replace(/[^\p{L}\p{N}]/gu, "");
}
