import assert from "node:assert/strict";

import { chromium } from "playwright";

import { installPlatformApiMocks } from "./browser-test-helpers.mjs";
import {
  installProductionOrderMocks,
  SMOKE_CUSTOMER,
  SMOKE_PRODUCT,
  smokeData,
  smokeOrders,
} from "./production-order-smoke-mocks.mjs";

const baseUrl = process.env.BROWSER_BASE_URL || "http://127.0.0.1:4182/production-order-new/";
const executablePath = process.env.CHROMIUM_PATH || undefined;
const viewport = { width: 1440, height: 900 };
const orderNo = smokeOrders.contractOrder.orderNo;
const projectName = smokeOrders.contractOrder.projectName;
const contractPath = `/api/production-order-new/crm-parity/contracts/${orderNo}`;

const listItem = {
  id: orderNo,
  contractId: orderNo,
  opportunityId: smokeData.crmProject.id,
  opportunityName: smokeData.crmProject.name,
  name: projectName,
  buyerName: SMOKE_CUSTOMER.fullName,
  owner: smokeOrders.contractOrder.owner,
  ownerUserId: "smoke-user",
  businessUserName: "自动化商务",
  businessUserId: "smoke-business-user",
  contractNo: orderNo,
  contractType: "标准合同",
  signingDate: "2099-01-01",
  contractAmount: 240,
  productCount: 1,
  totalProductQuantity: 2,
  shippedProductQuantity: 0,
  remainingProductQuantity: 2,
  shipmentCount: 0,
  invoiceCompletedAmount: 0,
  paymentCompletedAmount: 0,
  expenseCompletedAmount: 0,
  contractLocked: false,
  splitLocked: false,
  archived: false,
  canEdit: true,
  canArchive: true,
  canUnarchive: false,
  updatedAt: "2099-01-01T09:00:00+08:00",
};

const detailItem = {
  ...structuredClone(listItem),
  customerId: SMOKE_CUSTOMER.id,
  customerBusinessInfo: {},
  sellerName: smokeData.crmCompanyEntityA.companyName,
  signingCompany: smokeData.crmCompanyEntityA.companyName,
  companyEntityId: smokeData.crmCompanyEntityA.id,
  companyBusinessInfo: structuredClone(smokeData.crmCompanyEntityA),
  productLines: [{
    id: "contract-line-1",
    productId: SMOKE_PRODUCT.id,
    name: SMOKE_PRODUCT.name,
    productName: SMOKE_PRODUCT.name,
    kingdeeCode: SMOKE_PRODUCT.kingdeeCode,
    specification: SMOKE_PRODUCT.specification,
    brand: SMOKE_PRODUCT.brand,
    unit: SMOKE_PRODUCT.unit,
    quantity: 2,
    unitPrice: 120,
    amount: 240,
  }],
  splitProductLines: [],
  contractAttachment: [],
  auxiliaryExpenses: [],
  contractDetails: {
    buyerName: SMOKE_CUSTOMER.fullName,
    contractNo: orderNo,
    productLines: [],
    attachments: [],
  },
};

const browser = await chromium.launch({
  headless: true,
  ...(executablePath ? { executablePath } : {}),
  args: ["--no-sandbox"],
});

try {
  const page = await browser.newPage({ viewport });
  const problems = [];
  let listRequests = 0;
  let detailRequests = 0;

  const { telemetry } = await installProductionOrderMocks(page, { includeWorkspace: false });
  await installPlatformApiMocks(page);

  await page.route((url) => url.pathname === "/api/production-order-new/crm-parity/contracts", async (route) => {
    if (route.request().method() !== "GET") return route.fallback();
    listRequests += 1;
    await fulfillJson(route, {
      ok: true,
      items: [structuredClone(listItem)],
      total: 1,
      page: 1,
      pageSize: 20,
      totalPages: 1,
    });
  });

  await page.route((url) => url.pathname === contractPath, async (route) => {
    if (route.request().method() !== "GET") return route.fallback();
    detailRequests += 1;
    await fulfillJson(route, { ok: true, item: structuredClone(detailItem) });
  });

  page.on("console", (message) => {
    if (["warning", "error"].includes(message.type())) problems.push(`console: ${message.text()}`);
  });
  page.on("pageerror", (error) => problems.push(`pageerror: ${error.message}`));
  page.on("requestfailed", (request) => problems.push(`requestfailed: ${request.method()} ${request.url()}`));

  await page.goto(orderUrl({ "order-core-marker": "keep" }), { waitUntil: "load" });
  const ordersPage = await waitUntilReady(page);
  const row = ordersPage.getByRole("row", { name: `打开订单 ${projectName} 详情`, exact: true });
  await row.waitFor();
  assert.match(await row.textContent(), new RegExp(escapeRegex(SMOKE_CUSTOMER.fullName)));

  await row.press("Enter");
  let drawer = orderDrawer(page);
  await drawer.waitFor();
  assert.equal(searchParam(await currentLocation(page), "orders-open"), orderNo);
  assert.equal(searchParam(await currentLocation(page), "order-core-marker"), "keep");

  const workflow = drawer.getByRole("tablist", { name: "订单业务入口", exact: true });
  const paymentTab = workflow.getByRole("tab", { name: "收款", exact: true });
  await paymentTab.click();
  await waitForSelected(paymentTab);
  assert.equal(searchParam(await currentLocation(page), "orders-detail-view"), "payment");

  await drawer.getByRole("button", { name: "关闭订单详情", exact: true }).click();
  await drawer.waitFor({ state: "detached" });
  assert.equal(searchParam(await currentLocation(page), "orders-open"), null);
  assert.equal(searchParam(await currentLocation(page), "orders-detail-view"), null);
  assert.equal(await row.evaluate((element) => document.activeElement === element), true);

  await page.goto(orderUrl({
    "order-core-marker": "keep",
    "orders-open": orderNo,
    "orders-detail-view": "payment",
  }), { waitUntil: "load" });
  await waitUntilReady(page);
  drawer = orderDrawer(page);
  await drawer.waitFor();
  const restoredPaymentTab = drawer
    .getByRole("tablist", { name: "订单业务入口", exact: true })
    .getByRole("tab", { name: "收款", exact: true });
  await waitForSelected(restoredPaymentTab);
  assert.equal(searchParam(await currentLocation(page), "orders-open"), orderNo);
  assert.equal(searchParam(await currentLocation(page), "orders-detail-view"), "payment");

  const contractTab = drawer.locator('[data-workflow-stage="contract"] button[role="tab"]');
  await contractTab.click();
  await waitForSelected(contractTab);
  assert.equal(searchParam(await currentLocation(page), "orders-detail-view"), null);

  await drawer.getByRole("button", { name: "编辑", exact: true }).click();
  await drawer.getByRole("button", { name: "保存", exact: true }).waitFor();
  await drawer.getByRole("button", { name: "锁定", exact: true }).waitFor();
  // This legacy fixture lacks delivery, payment and party defaults. Entering
  // edit mode initializes those draft fields, so cancellation must guard them.
  const delivery = drawer.getByRole("textbox", { name: "发货日期", exact: true });
  await delivery.waitFor();
  const initializedDelivery = await delivery.inputValue();
  assert.equal(initializedDelivery, "发货日期：客户进行预付款后25天内完成发货。");
  await drawer.getByRole("button", { name: "取消", exact: true }).click();
  const discard = page.getByRole("dialog", { name: "是否放弃修改", exact: true });
  await discard.waitFor();
  await discard.getByRole("button", { name: "继续编辑", exact: true }).click();
  await discard.waitFor({ state: "detached" });
  assert.equal(await delivery.inputValue(), initializedDelivery, "declining discard must preserve initialized legacy-order defaults");
  await drawer.getByRole("button", { name: "取消", exact: true }).click();
  await discard.getByRole("button", { name: "确认放弃", exact: true }).click();
  await drawer.getByRole("button", { name: "编辑", exact: true }).waitFor();

  assert.ok(listRequests >= 2, "initial and deep-linked visits must each load the current contract list");
  assert.ok(detailRequests >= 2, "row open and deep-link restore must use the current contract detail API");
  assert.equal(telemetry.requests.filter((request) => request.method !== "GET").length, 0, "navigation and explicit draft discard must not save business data");
  assert.deepEqual(problems, []);

  console.log(JSON.stringify({
    ok: true,
    viewport,
    api: "crm-parity/contracts",
    listRequests,
    detailRequests,
    verified: [
      "semantic-order-list-ready",
      "whole-row-keyboard-open",
      "orders-open-url-state",
      "orders-detail-view-url-state",
      "deep-link-restore",
      "detail-focus-restore",
      "current-edit-save-lock-controls",
      "initialized-legacy-defaults-discard-guard",
    ],
  }));
} finally {
  await browser.close();
}

function orderUrl(params = {}) {
  const url = new URL(baseUrl);
  url.search = "";
  for (const [key, value] of Object.entries(params)) url.searchParams.set(key, value);
  url.hash = "/orders";
  return url.toString();
}

function currentLocation(page) {
  return page.evaluate(() => `${window.location.pathname}${window.location.search}${window.location.hash}`);
}

function searchParam(location, key) {
  return new URL(location, "http://production-order.test").searchParams.get(key);
}

function orderDrawer(page) {
  return page.locator("aside[role='dialog'][aria-labelledby='order-drawer-title']");
}

async function waitUntilReady(page) {
  await page.locator(".app-state[role='status']").waitFor({ state: "detached" });
  const ordersPage = page.locator('[data-crm-parity-page="orders"]');
  await ordersPage.getByRole("heading", { name: "订单列表", exact: true }).waitFor();
  await ordersPage.locator(".order-list-table").waitFor();
  return ordersPage;
}

async function waitForSelected(tab) {
  await tab.waitFor();
  await tab.evaluate(async (element) => {
    for (let attempt = 0; attempt < 30 && element.getAttribute("aria-selected") !== "true"; attempt += 1) {
      await new Promise((resolve) => requestAnimationFrame(resolve));
    }
  });
  assert.equal(await tab.getAttribute("aria-selected"), "true");
}

function escapeRegex(value) {
  return String(value).replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

async function fulfillJson(route, body, status = 200) {
  await route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
}
