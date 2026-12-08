import assert from "node:assert/strict";

import { chromium } from "playwright";

import {
  installPlatformApiMocks,
  orderStageTab,
  selectOrderStage,
} from "./browser-test-helpers.mjs";
import {
  installProductionOrderMocks,
  smokeData,
  smokeOrders,
} from "./production-order-smoke-mocks.mjs";

const baseUrl = process.env.BROWSER_BASE_URL || "http://127.0.0.1:4182/production-order-new/";
const executablePath = process.env.CHROMIUM_PATH || undefined;
const orderNo = smokeOrders.contractOrder.orderNo;
const browser = await chromium.launch({
  headless: true,
  ...(executablePath ? { executablePath } : {}),
  args: ["--no-sandbox"],
});

try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  const problems = [];
  const { telemetry } = await installProductionOrderMocks(page, { includeWorkspace: false });
  await installPlatformApiMocks(page);
  await page.route(`**/api/production-order-new/orders/${orderNo}`, async (route) => {
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({
        ok: true,
        item: {
          ...smokeOrders.contractOrder,
          contract: {
            ...smokeData.crmContract,
            status: "draft",
            statusLabel: "草稿",
            signingUnit: smokeData.crmCompanyEntityA.companyName,
            signingDate: "2099-01-01",
            lines: smokeOrders.contractOrder.products,
          },
        },
      }),
    });
  });

  page.on("console", (message) => {
    if (["warning", "error"].includes(message.type())) problems.push(`console: ${message.text()}`);
  });
  page.on("pageerror", (error) => problems.push(`pageerror: ${error.message}`));
  page.on("requestfailed", (request) => problems.push(`requestfailed: ${request.method()} ${request.url()}`));

  await page.goto(`${baseUrl}#/orders`, { waitUntil: "load" });
  await page.locator(".app-state[role='status']").waitFor({ state: "detached" });
  await page.getByRole("button", { name: `查看订单 ${orderNo} 合同扫描件`, exact: true }).click();
  const scanViewer = page.getByRole("dialog", { name: "合同扫描件", exact: true });
  await scanViewer.waitFor();
  assert.equal(await page.locator(".order-detail-layer").count(), 0, "opening a scan should not also open the order drawer");
  await scanViewer.getByRole("button", { name: "关闭合同扫描件", exact: true }).click();
  await scanViewer.waitFor({ state: "detached" });
  await page.getByRole("button", { name: `打开 ${orderNo} 详情`, exact: true }).click();

  let drawer = page.locator(".order-detail-layer");
  await drawer.waitFor();

  // Contract edits must survive a rejected navigation and only disappear
  // after the operator explicitly confirms that they should be discarded.
  await drawer.getByRole("button", { name: "查看合同表单", exact: true }).click();
  const contractWorkflow = drawer.locator('[data-ai-component="contract-workflow"]');
  await contractWorkflow.waitFor();
  const editBusinessInfo = contractWorkflow.getByRole("button", { name: "编辑客户工商信息", exact: true });
  await editBusinessInfo.waitFor();
  await editBusinessInfo.click();
  const customerFullName = contractWorkflow.getByLabel("客户全称", { exact: true });
  const originalCustomerFullName = await customerFullName.inputValue();
  await customerFullName.fill(`${originalCustomerFullName} 未保存`);
  await selectOrderStage(drawer, "接单");
  let discard = page.getByRole("alertdialog", { name: "是否放弃修改", exact: true });
  await discard.waitFor();
  assert.equal(await orderStageTab(drawer, "合同").getAttribute("aria-selected"), "true", "CRM business draft edits must keep the contract stage selected");
  await discard.getByRole("button", { name: "继续编辑", exact: true }).click();
  assert.equal(await customerFullName.inputValue(), `${originalCustomerFullName} 未保存`, "CRM business draft edits must survive a rejected stage change");
  await contractWorkflow.getByRole("button", { name: "取消编辑客户工商信息", exact: true }).click();

  const contractProject = contractWorkflow.getByLabel("项目名称", { exact: true });
  await contractProject.waitFor();
  await page.waitForTimeout(100);
  const originalContractProject = await contractProject.inputValue();
  await contractProject.fill(`${originalContractProject} 未保存`);
  await selectOrderStage(drawer, "接单");

  discard = page.getByRole("alertdialog", { name: "是否放弃修改", exact: true });
  await discard.waitFor();
  assert.equal(await orderStageTab(drawer, "合同").getAttribute("aria-selected"), "true");
  assert.equal(await contractProject.inputValue(), `${originalContractProject} 未保存`);
  await discard.getByRole("button", { name: "继续编辑", exact: true }).click();
  await discard.waitFor({ state: "detached" });
  assert.equal(await contractWorkflow.isVisible(), true);

  await selectOrderStage(drawer, "接单");
  discard = page.getByRole("alertdialog", { name: "是否放弃修改", exact: true });
  await discard.getByRole("button", { name: "确认放弃", exact: true }).click();
  await orderStageTab(drawer, "接单").waitFor();
  assert.equal(await orderStageTab(drawer, "接单").getAttribute("aria-selected"), "true");
  await drawer.getByRole("heading", { name: "基础信息", exact: true }).waitFor();

  // Basic order edits use the same guard for the footer cancel action.
  await drawer.getByRole("button", { name: "编辑资料", exact: true }).first().click();
  const basicProject = drawer.locator(".detail-edit-grid").getByText("项目名称", { exact: true }).locator("..").locator("input");
  await basicProject.waitFor();
  const originalBasicProject = await basicProject.inputValue();
  await basicProject.fill(`${originalBasicProject} 未保存`);
  await drawer.locator(".detail-footer").getByRole("button", { name: "取消", exact: true }).click();
  discard = page.getByRole("alertdialog", { name: "是否放弃修改", exact: true });
  await discard.waitFor();
  await discard.getByRole("button", { name: "继续编辑", exact: true }).click();
  assert.equal(await basicProject.inputValue(), `${originalBasicProject} 未保存`);
  await drawer.locator(".detail-footer").getByRole("button", { name: "取消", exact: true }).click();
  await page.getByRole("alertdialog", { name: "是否放弃修改", exact: true }).getByRole("button", { name: "确认放弃", exact: true }).click();
  await drawer.locator(".detail-edit-grid").waitFor({ state: "detached" });

  const handoffs = [
    {
      stage: "出库",
      button: "进入发货工作台",
      module: "shipping",
      expected: { "shipping-view": "pending", "shipping-order-no": orderNo },
      consumed: ["shipping-order"],
    },
    {
      stage: "开票",
      button: "进入开票工作台",
      module: "invoice",
      expected: { "invoice-q": orderNo, "invoice-order-no": orderNo },
    },
    {
      stage: "收款",
      button: "进入收款工作台",
      module: "payment",
      expected: { "payment-q": orderNo, "payment-order-no": orderNo },
    },
    {
      stage: "费用",
      button: "进入费用工作台",
      module: "expense",
      expected: { "expense-order-no": orderNo },
    },
  ];

  for (const handoff of handoffs) {
    await selectOrderStage(drawer, handoff.stage);
    await drawer.getByRole("button", { name: handoff.button, exact: true }).click();
    await page.waitForFunction((module) => window.location.hash === `#/${module}`, handoff.module);
    const params = new URLSearchParams(await page.evaluate(() => window.location.search));
    for (const [key, value] of Object.entries(handoff.expected)) {
      assert.equal(params.get(key), value, `${handoff.module} should receive exact ${key} context`);
    }
    for (const key of handoff.consumed || []) {
      assert.equal(params.has(key), false, `${handoff.module} should consume the ${key} handoff alias`);
    }
    assert.equal(params.has("orderNo"), false, `${handoff.module} should consume the generic order alias`);

    await page.goBack();
    await page.waitForFunction(() => window.location.hash === "#/orders");
    drawer = page.locator(".order-detail-layer");
    await drawer.waitFor();
    await drawer.getByText(orderNo, { exact: true }).first().waitFor();
  }

  assert.equal(
    telemetry.requests.filter((request) => request.method !== "GET").length,
    0,
    "navigation and discard checks must not write order data",
  );
  assert.deepEqual(problems, [], "operation flow should not emit browser errors or failed requests");

  console.log(JSON.stringify({
    ok: true,
    viewport: { width: 1440, height: 900 },
    guardedEditors: 2,
    exactHandoffs: handoffs.length,
    mutationRequests: 0,
  }));
} finally {
  await browser.close();
}
