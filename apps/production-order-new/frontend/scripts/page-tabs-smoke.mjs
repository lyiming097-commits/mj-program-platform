import assert from "node:assert/strict";

import { chromium } from "playwright";

import { installPlatformApiMocks } from "./browser-test-helpers.mjs";
import { installProductionOrderMocks } from "./production-order-smoke-mocks.mjs";

const baseUrl = process.env.BROWSER_BASE_URL || "http://127.0.0.1:4185/production-order-new/";
const executablePath = process.env.CHROMIUM_PATH || undefined;
const screenshotDir = process.env.PAGE_TABS_SCREENSHOT_DIR || "";
const retiredModules = [
  { id: "opportunity-followup", label: "商机下单" },
  { id: "bonus", label: "提成管理" },
  { id: "workshop", label: "车间排单" },
  { id: "tasks", label: "任务系统" },
  { id: "relations", label: "客户往来" },
];
const removedCrmWorkspaceTabs = ["合同清单", "客户列表", "我司主体"];
const legacyCrmModuleRoutes = [
  { route: "crm-contract-shipment", module: "shipping" },
  { route: "crm-contract-invoice", module: "invoice" },
  { route: "crm-contract-payment", module: "payment" },
  { route: "crm-contract-expense", module: "expense" },
];

// Public navigation and tab labels rendered by the Vue workspace.
const pageCases = [
  { id: "orders", nav: "订单管理", crmParity: true, heading: "订单列表" },
  { id: "shipping", nav: "发货", crmParity: true, ariaLabel: "发货管理视图", defaultTab: "待发货合同", alternateTab: "已发货合同", alternateValue: "completed", requiredTabs: ["待发货合同", "已发货合同", "发货流水"], urlKey: "shipping-view", panelId: "shipment-view-panel" },
  { id: "invoice", nav: "开票", crmParity: true, ariaLabel: "开票管理视图", defaultTab: "待开票", alternateTab: "已开票", alternateValue: "completed", requiredTabs: ["待开票", "已开票", "开票流水"], urlKey: "invoice-view", panelId: "invoice-view-panel" },
  { id: "payment", nav: "收款", crmParity: true, ariaLabel: "收款管理视图", defaultTab: "待收款", alternateTab: "已收款", alternateValue: "completed", requiredTabs: ["待收款", "已收款", "收款流水"], urlKey: "payment-view", panelId: "payment-view-panel" },
  { id: "expense", nav: "费用", crmParity: true, ariaLabel: "费用归集状态", defaultTab: "全部", alternateTab: "已归集", alternateValue: "已归集", requiredTabs: ["全部", "待分摊", "分摊中", "已归集"], urlKey: "expense-stage", panelId: "expense-stage-panel" },
  { id: "settings", nav: "设置", ariaLabel: "设置页面", defaultTab: "权限分配", alternateTab: "合同设置", alternateValue: "contract-settings", requiredTabs: ["权限分配", "合同设置"], urlKey: "settings-view" },
];

const browser = await chromium.launch({ headless: true, executablePath });
const problems = [];

try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  const retiredRequests = [];
  page.on("request", (request) => {
    if (/\/api\/production-order-new\/(bonuses|urge-tasks|workshop-[^/?]+|customer-relations)(?:[/?]|$)/.test(request.url())) {
      retiredRequests.push(request.url());
    }
  });
  const { telemetry } = await installProductionOrderMocks(page, { includeWorkspace: false });
  await installPlatformApiMocks(page);
  await page.route("**/api/production-order-new/business-settings**", async (route) => {
    const requestUrl = new URL(route.request().url());
    if (route.request().method() !== "GET" || requestUrl.pathname.replace(/\/+$/, "") !== "/api/production-order-new/business-settings") {
      await route.fallback();
      return;
    }
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ ok: true, items: [{ key: "contract_template", value: {} }] }),
    });
  });
  page.on("console", (message) => {
    if (["warning", "error"].includes(message.type())) problems.push(`console: ${message.text()}`);
  });
  page.on("pageerror", (error) => problems.push(`pageerror: ${error.message}`));
  page.on("requestfailed", (request) => problems.push(`requestfailed: ${request.url()}`));

  await page.goto(baseUrl, { waitUntil: "load" });
  await waitUntilReady(page);
  const shell = page.locator(".production-order-shell");
  const sidebar = shell.locator(":scope > .platform-sidebar.is-fixed");
  const main = page.locator(".production-order-main");
  const host = page.locator("#production-order-tabs-host");
  await sidebar.waitFor();
  await main.waitFor();
  await host.waitFor({ state: "attached" });
  assertBox(await shell.boundingBox(), "desktop shell");
  assertBox(await main.boundingBox(), "desktop main");
  const defaultOrderOverview = host.getByRole("region", { name: "订单阶段进行中概览", exact: true });
  await defaultOrderOverview.waitFor();
  assert.equal(await page.locator("#production-order-tabs-host:visible").count(), 1, "the order workflow overview should fill the top host");
  assert.equal(await defaultOrderOverview.getByRole("tab").count(), 0, "the order workflow drilldown is not a category tabpanel");
  assert.equal(await defaultOrderOverview.getByRole("button").count(), 8, "every order workflow stage must be clickable");
  assert.equal(await sidebar.getByRole("button", { name: "返回平台首页", exact: true }).count(), 0);
  assert.equal(await page.getByText("当前用户与权限", { exact: true }).count(), 0);
  assert.equal(await sidebar.getByRole("button", { name: /^CRM合同(?:$|\s)/ }).count(), 0, "removed CRM contracts workspace must not remain in the sidebar");
  assert.equal(await sidebar.getByRole("button", { name: /^完成订单(?:$|\s)/ }).count(), 0, "completed orders must not remain as a standalone module");

  await page.goto(`${baseUrl}#/completed`, { waitUntil: "load" });
  await waitUntilReady(page);
  await page.waitForFunction(() => window.location.hash === "#/orders");
  assert.equal(windowHash(await page.url()), "#/orders", "retired completed route should redirect to orders");

  await page.goto(`${baseUrl}#/crm-contracts`, { waitUntil: "load" });
  await waitUntilReady(page);
  await page.waitForFunction(() => window.location.hash === "#/orders");
  assert.equal(windowHash(await page.url()), "#/orders", "legacy CRM contracts route should redirect to orders");
  for (const label of removedCrmWorkspaceTabs) {
    assert.equal(await host.getByRole("tab", { name: label, exact: true }).count(), 0, `${label} must not remain as a top-level CRM workspace tab`);
  }

  for (const item of retiredModules) {
    assert.equal(await sidebar.getByRole("button", { name: item.label, exact: true }).count(), 0, `${item.label} must be removed from navigation`);
    await page.goto(`${baseUrl}#/${item.id}`, { waitUntil: "load" });
    await waitUntilReady(page);
    await page.waitForFunction(() => window.location.hash === "#/orders");
    await page.getByRole("heading", { name: "订单列表", exact: true }).waitFor();

    await sidebar.getByRole("button", { name: "费用", exact: true }).click();
    await page.waitForFunction(() => window.location.hash === "#/expense");
    await page.evaluate((id) => { window.location.hash = `/${id}`; }, item.id);
    await page.waitForFunction(() => window.location.hash === "#/orders");
    await page.getByRole("heading", { name: "订单列表", exact: true }).waitFor();
    await page.goBack();
    await page.waitForFunction(() => window.location.hash === "#/expense");
    await page.goForward();
    await page.waitForFunction(() => window.location.hash === "#/orders");
    await page.getByRole("heading", { name: "订单列表", exact: true }).waitFor();
  }
  assert.deepEqual(retiredRequests, [], "removed modules must not request their business APIs");
  if (screenshotDir) await page.screenshot({ path: `${screenshotDir}/removed-modules.png` });

  for (const item of legacyCrmModuleRoutes) {
    await page.goto(`${baseUrl}#/${item.route}`, { waitUntil: "load" });
    await waitUntilReady(page);
    await page.waitForFunction((module) => window.location.hash === `#/${module}`, item.module);
    assert.equal(windowHash(await page.url()), `#/${item.module}`, `${item.route} should redirect to ${item.module}`);
  }

  for (const item of pageCases) {
    const nav = sidebar.getByRole("button", { name: new RegExp(`^${escapeRegex(item.nav)}(?:$|\\s)`) });
    assert.equal(await nav.count(), 1, `${item.nav} should have one sidebar item`);
    await nav.click();
    await page.waitForFunction((id) => window.location.hash === `#/${id}`, item.id);

    const content = page.locator(".module-content");
    await content.waitFor();
    assert.ok((await content.innerText()).trim().length > 0, `${item.nav} should render module content`);
    let tablist = null;
    let panel = null;

    if (item.crmParity) {
      const pageRoot = content.locator(`[data-crm-parity-page="${item.id}"]`);
      await pageRoot.waitFor();
      assertBox(await pageRoot.boundingBox(), `${item.nav} CRM parity page`);
      if (item.id === "orders") {
        const overview = host.getByRole("region", { name: "订单阶段进行中概览", exact: true });
        await overview.waitFor();
        assert.equal(await overview.getByRole("listitem").count(), 8, "订单管理 should show all workflow overview items");
      } else {
        assert.equal(await page.locator("#production-order-tabs-host:visible").count(), 0, `${item.nav} must keep the unused top host hidden`);
      }

      if (item.ariaLabel) {
        tablist = pageRoot.getByRole("tablist", { name: item.ariaLabel, exact: true });
        await tablist.waitFor();
        await assertTabOrder(tablist, item.requiredTabs, item.nav);
        const defaultTab = tabByText(tablist, item.defaultTab);
        assert.equal(await defaultTab.count(), 1, `${item.nav} should expose ${item.defaultTab}`);
        await expectSelected(tablist, defaultTab, `${item.nav} default tab`);
        assert.equal(new URL(page.url()).searchParams.has(item.urlKey), false, `${item.nav} default tab should be omitted from the URL`);

        panel = pageRoot.locator(`#${item.panelId}`);
        await panel.waitFor();
        await assertTabPanelLink(defaultTab, panel, `${item.nav} default tab`);
        const tablistBox = await tablist.boundingBox();
        const panelBox = await panel.boundingBox();
        assertBox(tablistBox, `${item.nav} inline tabs`);
        assertBox(panelBox, `${item.nav} tab panel`);
        assert.ok(tablistBox.y + tablistBox.height <= panelBox.y + 1, `${item.nav} tabs should stay above their panel`);
      } else {
        await pageRoot.getByRole("heading", { name: item.heading, exact: true }).waitFor();
        for (const retiredLabel of ["订单数据视图", "订单执行阶段"]) {
          assert.equal(
            await pageRoot.getByRole("tablist", { name: retiredLabel, exact: true }).count(),
            0,
            `${item.nav} should not recreate the retired ${retiredLabel} tabs`,
          );
        }
      }
    } else {
      tablist = host.getByRole("tablist", { name: item.ariaLabel, exact: true });
      await tablist.waitFor();
      if (item.requiredTabs) await assertTabOrder(tablist, item.requiredTabs, item.nav);
      const defaultTab = tabByText(tablist, item.defaultTab);
      assert.equal(await defaultTab.count(), 1, `${item.nav} should expose ${item.defaultTab}`);
      await expectSelected(tablist, defaultTab, `${item.nav} default tab`);
      if (item.urlKey) {
        assert.equal(new URL(page.url()).searchParams.has(item.urlKey), false, `${item.nav} default tab should be omitted from the URL`);
      }
      assert.equal(
        await content.getByRole("tablist", { name: item.ariaLabel, exact: true }).count(),
        0,
        `${item.nav} first-level tabs must render only in the top host`,
      );
      assertBox(await host.boundingBox(), `${item.nav} tabs host`);
    }

    if (item.id === "orders") await assertOrderToolbarLayout(page, "desktop");

    if (item.alternateTab) {
      const alternateTab = tabByText(tablist, item.alternateTab);
      assert.equal(await alternateTab.count(), 1, `${item.nav} should expose ${item.alternateTab}`);
      await waitUntilEnabled(alternateTab);
      await alternateTab.click();
      await expectSelected(tablist, alternateTab, `${item.nav} alternate tab`);
      assert.equal(await tablist.locator("[role='tab'][aria-selected='true']").count(), 1);
      if (item.urlKey) {
        await page.waitForFunction(
          ({ key, value }) => new URLSearchParams(window.location.search).get(key) === value,
          { key: item.urlKey, value: item.alternateValue },
        );
        assert.equal(new URL(page.url()).searchParams.get(item.urlKey), item.alternateValue, `${item.nav} alternate tab should be shareable in the URL`);
      }
      if (panel) {
        await assertTabPanelLink(alternateTab, panel, `${item.nav} alternate tab`);
      }
    }
    if (item.id === "settings") await assertContractSettingsCategories(content, tablist);
    if (screenshotDir) await page.screenshot({ path: `${screenshotDir}/${item.id}.png` });
  }

  assert.equal(telemetry.workspacePuts.length, 0, "navigation and tab changes must not write the legacy workspace");
  assert.deepEqual(problems, []);
  console.log(JSON.stringify({ ok: true, retiredModules: retiredModules.length, retiredRequests: retiredRequests.length, pages: pageCases.length, desktopTabSwitches: pageCases.filter((item) => item.alternateTab).length, workspacePuts: telemetry.workspacePuts.length }));
} finally {
  await browser.close();
}

async function waitUntilReady(page) {
  await page.locator(".app-state[role='status']").waitFor({ state: "detached" });
  await page.locator(".production-order-main").waitFor();
}

async function waitUntilEnabled(locator) {
  const deadline = Date.now() + 3000;
  while (Date.now() < deadline) {
    if (await locator.isEnabled()) return;
    await new Promise((resolve) => setTimeout(resolve, 20));
  }
  assert.equal(await locator.isEnabled(), true);
}

function tabByText(tablist, label) {
  return tablist.locator("[role='tab']").filter({
    hasText: new RegExp(`^\\s*${escapeRegex(label)}(?:\\s*\\d+)?(?:\\s*共\\s*\\d+\\s*条)?\\s*$`),
  });
}

async function expectSelected(tablist, tab, label) {
  await tab.waitFor();
  assert.equal(await tab.getAttribute("aria-selected"), "true", `${label} should be selected`);
  assert.equal(await tablist.locator("[role='tab'][aria-selected='true']").count(), 1, `${label} should have one selected tab`);
}

async function assertTabOrder(tablist, expectedLabels, label) {
  const tabs = tablist.getByRole("tab");
  assert.equal(await tabs.count(), expectedLabels.length, `${label} should expose the complete view set`);
  for (let index = 0; index < expectedLabels.length; index += 1) {
    const tab = tabs.nth(index);
    const accessibleLabel = await tab.getAttribute("aria-label");
    const text = accessibleLabel || (await tab.innerText()).replace(/\s+/g, " ").trim();
    assert.match(text, new RegExp(`^${escapeRegex(expectedLabels[index])}(?:\\s+\\d+)?(?:\\s+共\\s*\\d+\\s*条)?$`), `${label} tab ${index + 1} should be ${expectedLabels[index]}`);
  }
}

async function assertTabPanelLink(tab, panel, label) {
  const tabId = await tab.getAttribute("id");
  const panelId = await panel.getAttribute("id");
  assert.ok(tabId, `${label} should expose a stable id`);
  assert.ok(panelId, `${label} panel should expose a stable id`);
  assert.equal(await panel.getAttribute("role"), "tabpanel", `${label} content should retain its tabpanel role`);
  assert.equal(await tab.getAttribute("aria-controls"), panelId, `${label} should control its tab panel`);
  assert.equal(await panel.getAttribute("aria-labelledby"), tabId, `${label} should label its tab panel`);
}

async function assertContractSettingsCategories(content, settingsTabs) {
  assert.equal(
    await settingsTabs.getByRole("tab", { name: "合同模板设置", exact: true }).count(),
    0,
    "contract templates must move out of the first-level settings tabs",
  );
  const contractSettingsPanel = content.getByRole("tabpanel", { name: "合同设置", exact: true });
  const categoryTabs = contractSettingsPanel.getByRole("tablist", { name: "合同设置分类", exact: true });
  const templateTab = categoryTabs.getByRole("tab", { name: "合同模板设置", exact: true });
  const templatePanel = contractSettingsPanel.getByRole("tabpanel", { name: "合同模板设置", exact: true });
  const structureTabs = templatePanel.getByRole("tablist", { name: "合同模板编辑区", exact: true });
  const categoryRail = contractSettingsPanel.locator(".contract-settings-category-rail");
  await categoryTabs.waitFor();
  await templatePanel.waitFor();
  await structureTabs.waitFor();

  assert.equal(await categoryTabs.getAttribute("aria-orientation"), "vertical", "contract settings categories must use a vertical tab rail");
  assert.equal(await categoryTabs.getByRole("tab").count(), 1, "contract settings should currently expose only the template category");
  await expectSelected(categoryTabs, templateTab, "contract template category");
  await assertTabPanelLink(templateTab, templatePanel, "contract template category");
  assert.equal(new URL(await content.page().url()).searchParams.has("contract-settings-category"), false, "the default contract category should be omitted from the URL");
  assert.equal(await structureTabs.getByRole("tab").count(), 6, "contract structure must contain clauses 2 through 7 only");
  assert.deepEqual(
    (await structureTabs.getByRole("tab").allInnerTexts()).map((value) => value.replace(/\s+/g, " ").trim().split(" ")[0]),
    ["02", "03", "04", "05", "06", "07"],
    "contract structure must keep clauses 2 through 7 in order",
  );
  await expectSelected(structureTabs, structureTabs.getByRole("tab", { name: /第二条/ }), "second contract clause");
  assert.equal(await structureTabs.getByRole("tab", { name: /基础信息/ }).count(), 0, "basic information must not be a contract structure tab");
  assert.equal(await templatePanel.getByRole("textbox", { name: "模板名称", exact: true }).count(), 0, "template name must not be editable here");
  assert.equal(await templatePanel.getByRole("textbox", { name: "模板版本", exact: true }).count(), 0, "template version must not be editable here");

  const categoryBox = await categoryTabs.boundingBox();
  const categoryRailBox = await categoryRail.boundingBox();
  const categoryTabBox = await templateTab.boundingBox();
  const structureBox = await structureTabs.boundingBox();
  assertBox(categoryBox, "contract settings category rail");
  assertBox(categoryRailBox, "contract settings category column");
  assertBox(categoryTabBox, "contract template category tab");
  assertBox(structureBox, "contract template structure rail");
  assert.ok(Math.abs(categoryRailBox.width - 220) <= 1, `contract settings category column must stay 220px wide (received ${categoryRailBox.width}px)`);
  assert.ok(Math.abs(categoryTabBox.height - 36) <= 1, `contract settings category buttons must stay 36px high (received ${categoryTabBox.height}px)`);
  assert.ok(categoryBox.x + categoryBox.width <= structureBox.x + 1, "contract settings categories must render to the left of the contract structure");
}

function escapeRegex(value) {
  return String(value).replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}

function windowHash(url) {
  return new URL(url).hash;
}

function assertBox(box, label) {
  assert.ok(box, `${label} should have a rendered bounding box`);
  assert.ok(box.width > 0, `${label} should have positive width`);
  assert.ok(box.height > 0, `${label} should have positive height`);
}

async function assertOrderToolbarLayout(page, viewportLabel) {
  const orderPage = page.locator('[data-crm-parity-page="orders"]');
  const heading = orderPage.getByRole("heading", { name: "订单列表", exact: true });
  const exportButton = orderPage.getByRole("button", { name: "导出当前订单列表", exact: true });
  const createButton = orderPage.getByRole("button", { name: "新增订单", exact: true });
  await heading.waitFor();
  assert.equal(await orderPage.getByRole("searchbox", { name: "搜索项目、客户或订单编号", exact: true }).count(), 1, `${viewportLabel} order toolbar should retain search`);
  const orderTable = orderPage.locator(".order-list-table");
  assert.equal(await orderTable.locator("thead tr").count(), 2, `${viewportLabel} order list should use the CRM double header`);
  assert.deepEqual(
    (await orderTable.locator("thead tr").first().getByRole("columnheader").allTextContents()).map((value) => value.trim()),
    ["序号", "项目名称", "签订单位", "业务员", "商务", "订单编号", "签订日期", "合同金额", "产品数量", "发货情况", "开票金额", "收款金额", "费用金额"],
    `${viewportLabel} order list should expose only actionable business columns`,
  );
  assert.equal(await orderTable.locator("thead [data-ai-filter]").count(), 12, `${viewportLabel} order list should expose one filter for every retained business column`);
  assert.equal(await orderTable.locator("thead select").count(), 0, `${viewportLabel} order column filters should not use native selects`);
  for (const key of ["shipmentProgress", "invoiceProgress", "paymentProgress", "expensePresence"]) {
    const filter = orderTable.locator(`thead [data-ai-filter="${key}"] input`);
    assert.equal(await filter.count(), 1, `${viewportLabel} ${key} should use the shared searchable filter control`);
    assert.equal(await filter.getAttribute("type"), "search", `${viewportLabel} ${key} should not fall back to a native select`);
    assert.equal(await filter.getAttribute("aria-haspopup"), "dialog", `${viewportLabel} ${key} should expose its searchable menu semantics`);
  }
  for (const retiredColumn of ["客户名称", "经销商用户", "合同种类", "我方公司", "项目总金额", "阶段", "合同状态"]) {
    assert.equal(
      await orderTable.getByRole("columnheader", { name: retiredColumn, exact: true }).count(),
      0,
      `${viewportLabel} ${retiredColumn} column should stay removed`,
    );
  }
  for (const retiredFilter of ["customerName", "dealerCustomerName", "contractType", "sellerName", "projectTotalAmount", "workflowStage", "status"]) {
    assert.equal(
      await orderTable.locator(`thead [data-ai-filter="${retiredFilter}"]`).count(),
      0,
      `${viewportLabel} ${retiredFilter} filter should stay removed`,
    );
  }
  assert.equal(await orderPage.getByRole("button", { name: "刷新订单列表", exact: true }).count(), 1, `${viewportLabel} order toolbar should retain refresh`);
  assert.equal(await orderPage.getByRole("button", { name: "回收站", exact: true }).count(), 0, `${viewportLabel} retired recycle action should stay removed`);
  assert.equal(await createButton.getAttribute("data-ai-action"), "orders.create", `${viewportLabel} create action should keep its stable locator`);

  const exportBox = await exportButton.boundingBox();
  const createBox = await createButton.boundingBox();
  assertBox(exportBox, `${viewportLabel} export button`);
  assertBox(createBox, `${viewportLabel} create button`);
  assert.ok(createBox.x >= exportBox.x + exportBox.width - 1, `${viewportLabel} create button should render to the right of export`);
  assert.ok(createBox.y < exportBox.y + exportBox.height && createBox.y + createBox.height > exportBox.y, `${viewportLabel} toolbar actions should remain on the same row`);
}
