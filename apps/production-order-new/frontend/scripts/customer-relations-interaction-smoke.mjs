import assert from "node:assert/strict";

import { chromium } from "playwright";

import { installPlatformApiMocks } from "./browser-test-helpers.mjs";
import {
  installProductionOrderMocks,
  SMOKE_ORDER,
  smokeData,
} from "./production-order-smoke-mocks.mjs";

const baseUrl = process.env.BROWSER_BASE_URL || "http://127.0.0.1:4182/production-order-new/";
const executablePath = process.env.CHROMIUM_PATH || undefined;
const browser = await chromium.launch({ headless: true, executablePath });

let detailMode = "delay";
let releaseDetail;
const detailGate = new Promise((resolve) => { releaseDetail = resolve; });
const salesContractShipment = {
  id: "49b585b5-e094-4458-829e-86c334619667",
  shipmentId: "49b585b5-e094-4458-829e-86c334619667",
  shipmentNo: "49b585b5-e094-4458-829e-86c334619667",
  recordSource: "sales",
  salesContractId: "b0d18d81-5fb0-49f8-9946-30237017c62d",
  contractId: "b0d18d81-5fb0-49f8-9946-30237017c62d",
  contractNo: "HT-SALES-RELATION-001",
  projectName: "新版销售合同项目",
  hasContract: true,
  isContractShipment: true,
  orderNo: "",
  kindLabel: "合同发货",
  customer: "新版合同客户",
  customerName: "新版合同客户",
  crmCustomerId: "CRM-SALES-RELATION-001",
  owner: "新版业务员",
  carrier: "新版合同物流",
  trackingNo: "TRACK-SALES-CONTRACT-001",
  shippedAt: "2099-02-03",
  shipmentDate: "2099-02-03",
  receivedAt: "",
  status: "有效",
  statusLabel: "有效",
  items: [{ productName: "新版合同产品", shippedQuantity: 2.5, quantity: 2.5, unit: "台" }],
};
const salesContractlessShipment = {
  id: "83b5bbcf-b387-4fd7-8f73-8d7fa454824e",
  shipmentId: "83b5bbcf-b387-4fd7-8f73-8d7fa454824e",
  shipmentNo: "83b5bbcf-b387-4fd7-8f73-8d7fa454824e",
  recordSource: "sales",
  salesContractId: "",
  contractId: "",
  contractNo: "",
  projectName: "",
  hasContract: false,
  isContractShipment: false,
  orderNo: "",
  kindLabel: "无合同发货",
  customer: "新版无合同客户",
  customerName: "新版无合同客户",
  crmCustomerId: "CRM-SALES-NO-CONTRACT-001",
  owner: "新版业务员",
  carrier: "新版无合同物流",
  trackingNo: "TRACK-SALES-NO-CONTRACT-001",
  shippedAt: "2099-02-04",
  shipmentDate: "2099-02-04",
  receivedAt: "",
  status: "有效",
  statusLabel: "有效",
  items: [{ productName: "新版无合同产品", shippedQuantity: 1, quantity: 1, unit: "件" }],
};

function clone(value) {
  return structuredClone(value);
}

async function json(route, body, status = 200) {
  await route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
}

try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  const problems = [];
  let legacyOrderDetailRequests = 0;
  await installProductionOrderMocks(page);
  await installPlatformApiMocks(page);

  await page.route("**/api/production-order-new/customer-relations**", async (route) => {
    await json(route, {
      ok: true,
      filters: { customers: [SMOKE_ORDER.customer], sales: [SMOKE_ORDER.sales] },
      summary: { orderCount: 1, orderAmount: SMOKE_ORDER.totalAmount },
      orders: [clone(SMOKE_ORDER)],
      subjects: {
        contracts: [{ ...clone(smokeData.crmContract), orderNo: SMOKE_ORDER.orderNo }],
        shipments: [
          clone(smokeData.shipment),
          clone(salesContractShipment),
          clone(salesContractlessShipment),
        ],
        invoices: [clone(smokeData.financeTask)],
        payments: [],
        expenses: [{
          ...clone(smokeData.expense),
          orderNo: SMOKE_ORDER.orderNo,
          productNo: SMOKE_ORDER.products[0].productNo,
        }],
        urges: [clone(smokeData.urge)],
      },
    });
  });

  await page.route(`**/api/production-order-new/orders/${SMOKE_ORDER.orderNo}`, async (route) => {
    if (route.request().method() !== "GET") return route.fallback();
    if (detailMode === "delay") await detailGate;
    if (detailMode === "fail") {
      await json(route, { ok: false, error: "专项订单详情失败" }, 500);
      return;
    }
    await json(route, { ok: true, item: clone(SMOKE_ORDER) });
  });

  page.on("console", (message) => {
    if (["warning", "error"].includes(message.type())) problems.push(`console: ${message.text()}`);
  });
  page.on("request", (request) => {
    const path = new URL(request.url()).pathname.replace(/\/+$/, "");
    if (request.method() === "GET" && /^\/api\/production-order-new\/orders\/[^/]+$/.test(path)) {
      legacyOrderDetailRequests += 1;
    }
  });
  page.on("pageerror", (error) => problems.push(`pageerror: ${error.message}`));
  page.on("requestfailed", (request) => problems.push(`requestfailed: ${request.url()}`));

  await page.goto(`${baseUrl}#/relations`, { waitUntil: "load" });
  await page.locator(".app-state[role='status']").waitFor({ state: "detached" });

  const tabs = page.getByRole("tablist", { name: "客户往来工作区", exact: true });
  await tabs.waitFor();

  await tabs.getByRole("tab", { name: "物流", exact: true }).click();
  assert.equal(new URL(page.url()).searchParams.get("relations-subject"), "shipments");
  const shipmentRow = page.getByRole("row", {
    name: `打开物流记录 ${smokeData.shipment.shipmentNo} 的订单 ${SMOKE_ORDER.orderNo}`,
    exact: true,
  });
  await shipmentRow.focus();
  await shipmentRow.press("Enter");
  await page.getByRole("status", { name: "" }).filter({ hasText: "正在读取订单详情" }).waitFor();
  releaseDetail();
  detailMode = "success";
  let drawer = page.getByRole("dialog", { name: SMOKE_ORDER.projectName, exact: true });
  await drawer.waitFor();
  await drawer.getByTitle("关闭详情", { exact: true }).click();
  await drawer.waitFor({ state: "detached" });
  assert.equal(await shipmentRow.evaluate((row) => document.activeElement === row), true, "closing detail must restore the shipment row focus");

  await tabs.getByRole("tab", { name: "合同", exact: true }).click();
  const contractRow = page.getByRole("row", {
    name: `打开合同 ${smokeData.crmContract.contractNo || smokeData.crmContract.id} 的订单 ${SMOKE_ORDER.orderNo}`,
    exact: true,
  });
  await contractRow.press("Space");
  drawer = page.getByRole("dialog", { name: SMOKE_ORDER.projectName, exact: true });
  await drawer.waitFor();
  await drawer.getByTitle("关闭详情", { exact: true }).click();

  await tabs.getByRole("tab", { name: "开票", exact: true }).click();
  const invoiceRow = page.getByRole("row", {
    name: `打开开票记录 ${smokeData.financeTask.taskNo} 的订单 ${SMOKE_ORDER.orderNo}`,
    exact: true,
  });
  assert.match(await invoiceRow.textContent(), new RegExp(SMOKE_ORDER.orderNo));
  await invoiceRow.press("Space");
  drawer = page.getByRole("dialog", { name: SMOKE_ORDER.projectName, exact: true });
  await drawer.waitFor();
  await drawer.getByTitle("关闭详情", { exact: true }).click();

  await tabs.getByRole("tab", { name: "费用", exact: true }).click();
  const expenseRow = page.getByRole("row", {
    name: `打开费用记录 ${smokeData.expense.expenseNo} 的订单 ${SMOKE_ORDER.orderNo}`,
    exact: true,
  });
  await expenseRow.click();
  drawer = page.getByRole("dialog", { name: SMOKE_ORDER.projectName, exact: true });
  await drawer.waitFor();
  await drawer.getByTitle("关闭详情", { exact: true }).click();

  await tabs.getByRole("tab", { name: "催办", exact: true }).click();
  const urgeRow = page.getByRole("button", {
    name: `打开催办 ${smokeData.urge.ticketNo} 的订单 ${SMOKE_ORDER.orderNo}`,
    exact: true,
  });
  await urgeRow.press("Enter");
  drawer = page.getByRole("dialog", { name: SMOKE_ORDER.projectName, exact: true });
  await drawer.waitFor();
  await drawer.getByTitle("关闭详情", { exact: true }).click();

  await tabs.getByRole("tab", { name: "物流", exact: true }).click();
  const salesContractRow = page.getByRole("row", {
    name: `打开新版发货流水 ${salesContractShipment.shipmentNo}，${salesContractShipment.contractNo}`,
    exact: true,
  });
  await salesContractRow.waitFor();
  assert.match(await salesContractRow.textContent(), /HT-SALES-RELATION-001/);
  assert.match(await salesContractRow.textContent(), /新版合同产品 2\.5台/);
  const requestsBeforeSalesContractOpen = legacyOrderDetailRequests;
  await salesContractRow.press("Enter");
  await page.waitForFunction(() => window.location.hash === "#/shipping");
  await page.locator('[data-crm-parity-page="shipping"]').waitFor();
  let destination = new URL(page.url());
  assert.equal(destination.searchParams.get("shipping-view"), "ledger");
  assert.equal(destination.searchParams.get("shipping-order-no"), salesContractShipment.contractNo);
  assert.equal(destination.searchParams.get("shipping-q"), null);
  assert.equal(
    legacyOrderDetailRequests,
    requestsBeforeSalesContractOpen,
    "a SalesShipmentRecord contract must never be loaded through the legacy order drawer",
  );

  await page.goBack({ waitUntil: "load" });
  await page.waitForFunction(() => window.location.hash === "#/relations");
  const restoredTabs = page.getByRole("tablist", { name: "客户往来工作区", exact: true });
  await restoredTabs.waitFor();
  assert.equal(new URL(page.url()).searchParams.get("relations-subject"), "shipments");
  const salesContractlessRow = page.getByRole("row", {
    name: `打开新版发货流水 ${salesContractlessShipment.shipmentNo}，无合同`,
    exact: true,
  });
  await salesContractlessRow.waitFor();
  assert.match(await salesContractlessRow.textContent(), /无合同/);
  assert.match(await salesContractlessRow.textContent(), /新版无合同产品 1件/);
  const requestsBeforeContractlessOpen = legacyOrderDetailRequests;
  await salesContractlessRow.click();
  await page.waitForFunction(() => window.location.hash === "#/shipping");
  await page.locator('[data-crm-parity-page="shipping"]').waitFor();
  destination = new URL(page.url());
  assert.equal(destination.searchParams.get("shipping-view"), "ledger");
  assert.equal(destination.searchParams.get("shipping-order-no"), null);
  assert.equal(destination.searchParams.get("shipping-crm-customer"), salesContractlessShipment.crmCustomerId);
  assert.equal(destination.searchParams.get("shipping-q"), salesContractlessShipment.trackingNo);
  assert.equal(
    legacyOrderDetailRequests,
    requestsBeforeContractlessOpen,
    "a contractless SalesShipmentRecord must never be loaded through the legacy order drawer",
  );

  await page.goBack({ waitUntil: "load" });
  await page.waitForFunction(() => window.location.hash === "#/relations");
  const finalTabs = page.getByRole("tablist", { name: "客户往来工作区", exact: true });
  await finalTabs.waitFor();

  detailMode = "fail";
  await finalTabs.getByRole("tab", { name: "物流", exact: true }).click();
  const restoredShipmentRow = page.getByRole("row", {
    name: `打开物流记录 ${smokeData.shipment.shipmentNo} 的订单 ${SMOKE_ORDER.orderNo}`,
    exact: true,
  });
  await restoredShipmentRow.click();
  await page.getByRole("alert").filter({ hasText: "专项订单详情失败" }).waitFor();
  assert.equal(await page.getByRole("dialog", { name: SMOKE_ORDER.projectName, exact: true }).count(), 0);
  assert.equal(await page.evaluate(() => window.scrollY), 0, "related-record navigation must not scroll the page");

  const expectedFailureLogs = problems.filter((item) => item.includes("Failed to load resource") && item.includes("500"));
  const unexpectedProblems = problems.filter((item) => !expectedFailureLogs.includes(item));
  assert.equal(expectedFailureLogs.length, 1);
  assert.deepEqual(unexpectedProblems, []);

  console.log(JSON.stringify({
    ok: true,
    linkedRecords: ["contract", "shipment", "invoice", "expense", "urge"],
    salesShipmentDestinations: ["contract", "contractless"],
    detailLoading: true,
    keyboard: true,
    focusRestore: true,
    inlineError: true,
    urlState: true,
  }));
} finally {
  releaseDetail?.();
  await browser.close();
}
