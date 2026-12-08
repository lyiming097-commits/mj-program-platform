import assert from "node:assert/strict";

import { chromium } from "playwright";

import { installPlatformApiMocks, TEST_PLATFORM_SESSION } from "./browser-test-helpers.mjs";

const baseUrl = process.env.BROWSER_BASE_URL || "http://127.0.0.1:4184/production-order-new/";
const executablePath = process.env.CHROMIUM_PATH || undefined;
const browser = await chromium.launch({ headless: true, executablePath });

try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  const problems = [];
  const workspacePuts = [];
  await installEmptyApiMocks(page, workspacePuts);
  await installPlatformApiMocks(page);
  page.on("console", (message) => {
    if (["warning", "error"].includes(message.type())) problems.push(`console: ${message.text()}`);
  });
  page.on("pageerror", (error) => problems.push(`pageerror: ${error.message}`));
  page.on("requestfailed", (request) => problems.push(`requestfailed: ${request.url()}`));

  await page.goto(baseUrl, { waitUntil: "load" });
  await page.locator(".app-state[role='status']").waitFor({ state: "detached" });
  await page.locator(".production-order-main").waitFor();
  const sidebar = page.locator(".production-order-shell > .platform-sidebar.is-fixed");
  await sidebar.waitFor();
  await sidebar.getByRole("button", { name: /^订单管理(?:$|\\s)/ }).click();
  await page.waitForFunction(() => window.location.hash === "#/orders");

  const topTabs = page.locator("#production-order-tabs-host").getByRole("tablist", { name: "订单数据视图", exact: true });
  await topTabs.waitFor();
  assert.equal(await topTabs.getByRole("tab", { name: "订单列表", exact: true }).getAttribute("aria-selected"), "true", "order list should be the selected first-level page");
  assert.equal(await topTabs.getByRole("tab", { name: "CRM项目", exact: true }).count(), 1, "CRM project should remain a first-level page");
  assert.equal(await page.locator("#production-order-tabs-host").getByRole("tablist", { name: "订单执行阶段", exact: true }).count(), 0, "order stages must not render in the first-level host");

  const pageTabs = page.locator(".orders-page").getByRole("tablist", { name: "订单执行阶段", exact: true });
  await pageTabs.waitFor();
  const counts = await pageTabs.locator("button strong").allTextContents();
  assert.equal(counts.length, 8, "the second level should expose only the currently supported order stages when empty");
  assert.ok(counts.every((value) => value.trim() === "0"), "empty order stage counts should all be zero");
  for (const hiddenStage of ["备料", "装配", "检验", "入库"]) {
    assert.equal(
      await pageTabs.getByRole("tab", { name: hiddenStage, exact: true }).count(),
      0,
      `${hiddenStage} should remain hidden until its order-facing workflow is enabled`,
    );
  }

  const orderPage = page.locator(".orders-page");
  await orderPage.waitFor();
  assert.equal(await orderPage.locator(".order-table tbody tr").count(), 0, "empty workspace should render no order rows");
  assert.equal(await orderPage.locator(".order-empty-state").count(), 1, "empty workspace should render the explicit order empty state");
  assert.match((await orderPage.locator(".order-empty-state").innerText()).trim(), /暂无生产订单/);
  assert.equal(await page.getByLabel("销售筛选").locator("option").count(), 1, "empty sales filter should only contain the all option");
  assert.equal(await page.getByLabel("经办筛选").locator("option").count(), 1, "empty owner filter should only contain the all option");
  assert.equal(await orderPage.locator("[aria-label='订单统计概览']").count(), 0, "order statistics strip should be removed");
  assert.equal(await orderPage.locator(".list-toolbar-title").count(), 0, "order toolbar title should be removed");
  const toolbarActionLabels = (await orderPage.locator(".toolbar-actions > button").allTextContents()).map((value) => value.trim());
  assert.deepEqual(toolbarActionLabels, ["回收站", "新增"], "order toolbar actions should place create after recycle bin");

  await page.getByRole("button", { name: "新增", exact: true }).click();
  const dialog = page.getByRole("dialog", { name: "创建生产订单", exact: true });
  await dialog.waitFor();
  const sourceTabs = dialog.getByRole("tablist", { name: "订单类型", exact: true });
  assert.deepEqual(
    (await sourceTabs.getByRole("tab").allTextContents()).map((value) => value.trim()),
    ["销售订单", "内部需求"],
    "an empty workspace should still expose the two supported order sources",
  );
  assert.equal(await sourceTabs.getByRole("tab", { name: "销售订单", exact: true }).getAttribute("aria-selected"), "true", "new orders should default to sales orders");
  assert.equal(await sourceTabs.getByRole("tab", { name: "手工订单", exact: true }).count(), 0);
  assert.equal(await sourceTabs.getByRole("tab", { name: "CRM订单", exact: true }).count(), 0);
  const opportunityBinding = dialog.getByRole("checkbox", { name: "是否绑定商机", exact: true });
  assert.equal(await opportunityBinding.count(), 1, "sales orders should expose one native opportunity-binding checkbox");
  assert.equal(await opportunityBinding.isChecked(), false, "opportunity binding should default to off");
  assert.equal(await dialog.getByRole("combobox", { name: "筛选并选择CRM商机", exact: true }).count(), 0, "the opportunity picker should be absent until binding is enabled");
  const customer = dialog.getByRole("combobox", { name: "客户名称（CRM）", exact: true });
  assert.equal(await customer.inputValue(), "", "new order should not contain a demo customer");
  const productRows = dialog.locator("[data-ai-row^='external-product-']");
  assert.equal(await productRows.count(), 0, "new order should not contain a synthetic empty product row");
  await dialog.getByRole("button", { name: "新增产品", exact: true }).click();
  const productLibrary = page.getByRole("dialog", { name: "选择产品", exact: true });
  await productLibrary.waitFor();
  assert.equal(await productRows.count(), 0, "opening an empty product library must not append a product row");
  await productLibrary.getByText("暂无符合条件的产品", { exact: true }).waitFor();
  await productLibrary.getByRole("button", { name: "关闭产品库", exact: true }).click();
  await productLibrary.waitFor({ state: "detached" });
  await page.waitForTimeout(350);
  assert.equal(workspacePuts.length, 0, "opening a form must not persist defaults to the workspace");
  await dialog.locator("button[title='关闭']").click();
  await dialog.waitFor({ state: "detached" });
  assert.deepEqual(problems, []);
  console.log(JSON.stringify({ ok: true, stageTabs: counts.length, emptyRows: 0, workspacePuts: workspacePuts.length, actor: TEST_PLATFORM_SESSION.actorName }));
} finally {
  await browser.close();
}

async function installEmptyApiMocks(page, workspacePuts) {
  await page.route("**/api/production-order-new/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname.replace(/\/+$/, "");
    const method = request.method();
    if (method === "PUT" && path.endsWith("/workspace")) {
      workspacePuts.push(request.postDataJSON() || {});
      return fulfill(route, { ok: true, revision: String(workspacePuts.length), data: {} });
    }
    if (method === "GET" && path.endsWith("/dashboard")) {
      return fulfill(route, {
        ok: true,
        totalOrders: 0,
        stageCounts: {},
        stepCounts: {},
        overdueCount: 0,
        openUrges: 0,
        activeWorkshopTasks: 0,
        amountSummary: 0,
        filters: { sales: [], owners: [], customers: [] },
      });
    }
    if (method === "GET" && path.endsWith("/orders")) {
      return fulfill(route, { ok: true, items: [], total: 0, page: 1, pageSize: 100 });
    }
    if (method === "GET" && path.endsWith("/business-settings")) {
      return fulfill(route, { ok: true, items: [], values: {} });
    }
    if (method === "GET" && path.endsWith("/approval-directory")) {
      return fulfill(route, { ok: true, items: [] });
    }
    if (method === "GET" && path.endsWith("/business-roles")) {
      return fulfill(route, { ok: true, items: [] });
    }
    if (method === "GET" && path.endsWith("/crm-customers")) {
      return fulfill(route, { ok: true, items: [], total: 0, page: 1, pageSize: 30 });
    }
    // All module list endpoints use the same empty collection contract. This
    // keeps navigation deterministic while exercising every page's loader.
    if (method === "GET") return fulfill(route, { ok: true, items: [], total: 0, page: 1, pageSize: 100, statistics: {}, summary: {}, history: [], filters: { sales: [], owners: [], customers: [] }, subjects: { contracts: [], shipments: [], invoices: [], payments: [], expenses: [], urges: [] }, orders: [] });
    return fulfill(route, { ok: true, item: {}, items: [] });
  });
}

async function fulfill(route, body, status = 200) {
  await route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
}
