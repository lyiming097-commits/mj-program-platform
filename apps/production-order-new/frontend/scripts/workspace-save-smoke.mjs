import assert from "node:assert/strict";

import { chromium } from "playwright";

import { installPlatformApiMocks } from "./browser-test-helpers.mjs";

// The Vue rewrite persists settings through their domain endpoint. This test
// keeps that contract independent from the retired workspace JSON document.
const baseUrl = process.env.BROWSER_BASE_URL || "http://127.0.0.1:4181/production-order-new/";
const executablePath = process.env.CHROMIUM_PATH || undefined;
const browser = await chromium.launch({ headless: true, executablePath });

const initialTemplate = {
  version: "v1.0",
  templateName: "销售合同标准模板",
  templateBody: "",
  externalSections: [],
  internalSections: [],
  clauses: {},
  sectionTemplates: {
    section2: "第二条标准内容",
    section3: "第三条标准内容",
    section4: "第四条标准内容〔deliveryAddress〕",
    section5: "第五条标准内容",
    section6: "第六条标准内容",
    section7: "第七条标准内容",
  },
};
const settingsState = [{
  key: "contract_template",
  group: "contract",
  label: "合同模板",
  valueType: "object",
  value: structuredClone(initialTemplate),
  description: "订单合同使用的标准模板。",
  sortOrder: 10,
}];

try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  const problems = [];
  const requests = [];
  const settingsGets = [];
  const settingsPuts = [];
  const legacyBootstrapRequests = [];
  const legacyWorkspaceRequests = [];

  page.on("console", (message) => {
    if (["warning", "error"].includes(message.type())) problems.push(`console: ${message.text()}`);
  });
  page.on("pageerror", (error) => problems.push(`pageerror: ${error.message}`));
  page.on("requestfailed", (request) => problems.push(`requestfailed: ${request.url()}`));

  await page.route("**/api/production-order-new/**", async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    const path = url.pathname.replace(/\/+$/, "");
    const method = request.method();
    requests.push({ method, path });

    if (path.endsWith("/bootstrap")) {
      legacyBootstrapRequests.push({ method, path });
      await json(route, { ok: false, code: "LEGACY_WORKSPACE_REMOVED" }, 404);
      return;
    }
    if (path.endsWith("/workspace")) {
      legacyWorkspaceRequests.push({ method, path });
      await json(route, { ok: false, code: "LEGACY_WORKSPACE_REMOVED" }, 404);
      return;
    }
    if (path === "/api/production-order-new/dashboard" && method === "GET") {
      await json(route, { ok: true, totalOrders: 0, stageCounts: {}, stepCounts: {}, overdueCount: 0, openUrges: 0, activeWorkshopTasks: 0, amountSummary: 0, filters: { sales: [], owners: [], customers: [] } });
      return;
    }
    if (path === "/api/production-order-new/orders" && method === "GET") {
      await json(route, { ok: true, items: [], total: 0, page: 1, pageSize: 100 });
      return;
    }
    if (path === "/api/production-order-new/business-settings" && method === "GET") {
      settingsGets.push({ url: url.toString() });
      await json(route, { ok: true, items: structuredClone(settingsState) });
      return;
    }
    if (path.startsWith("/api/production-order-new/business-settings/") && method === "PUT") {
      const key = decodeURIComponent(path.split("/").at(-1));
      const payload = request.postDataJSON() || {};
      const item = settingsState.find((entry) => entry.key === key);
      assert.ok(item, `settings PUT should target a known key: ${key}`);
      assert.ok(Object.prototype.hasOwnProperty.call(payload, "value"), "settings PUT should include value");
      item.value = structuredClone(payload.value);
      settingsPuts.push({ key, value: structuredClone(payload.value) });
      await json(route, { ok: true, item: structuredClone(item) });
      return;
    }
    if (path === "/api/production-order-new/permissions" && method === "GET") {
      await json(route, { ok: true, items: [], revision: "permission-r1" });
      return;
    }
    if (path === "/api/production-order-new/permissions/directory" && method === "GET") {
      await json(route, { ok: true, departments: [], roles: [], employees: [], orgRevision: "org-r1" });
      return;
    }
    if (path === "/api/production-order-new/contract-approval/directory" && method === "GET") {
      await json(route, { ok: true, items: [] });
      return;
    }
    await json(route, { ok: true, items: [], total: 0 });
  });
  await installPlatformApiMocks(page);

  await page.goto(`${baseUrl}?settings-view=contract-template#/settings`, { waitUntil: "load" });
  await page.locator(".app-state[role='status']").waitFor({ state: "detached" });
  await page.locator(".production-order-main").waitFor();

  await page.waitForFunction(() => window.location.hash === "#/settings");

  const settingsPage = page.locator(".settings-page");
  const settingsTabs = page.getByRole("tablist", { name: "设置页面", exact: true });
  const contractSettingsTab = settingsTabs.getByRole("tab", { name: "合同设置", exact: true });
  await contractSettingsTab.waitFor();
  await page.waitForFunction(() => new URLSearchParams(window.location.search).get("settings-view") === "contract-settings");

  assert.equal(await contractSettingsTab.getAttribute("aria-selected"), "true", "the settings URL must restore the contract settings page");
  assert.equal(new URL(page.url()).searchParams.get("settings-view"), "contract-settings", "the legacy contract-template URL must normalize to the canonical contract-settings value");
  const contractSettingsPanel = settingsPage.getByRole("tabpanel", { name: "合同设置", exact: true });
  const contractCategoryTabs = contractSettingsPanel.getByRole("tablist", { name: "合同设置分类", exact: true });
  const templateCategoryTab = contractCategoryTabs.getByRole("tab", { name: "合同模板设置", exact: true });
  const templatePanel = contractSettingsPanel.getByRole("tabpanel", { name: "合同模板设置", exact: true });
  const structureTabs = templatePanel.getByRole("tablist", { name: "合同模板编辑区", exact: true });
  const section2Tab = structureTabs.getByRole("tab", { name: /第二条/ });
  const section2Editor = templatePanel.getByRole("textbox", { name: "第二条质量与技术标准内容", exact: true });
  const save = contractSettingsPanel.locator('[data-ai-action="production-order.settings.contract-template.save"]');
  await section2Editor.waitFor();

  assert.equal(await contractCategoryTabs.getAttribute("aria-orientation"), "vertical", "contract settings must restore its vertical category rail");
  assert.equal(await templateCategoryTab.getAttribute("aria-selected"), "true", "the only contract category must be selected by default");
  assert.equal(new URL(page.url()).searchParams.has("contract-settings-category"), false, "the default contract category must not add a URL parameter");

  assert.equal(settingsPuts.length, 0, "initial template loading must not write a setting");
  assert.equal(legacyBootstrapRequests.length, 0, "the settings page must not call legacy bootstrap");
  assert.equal(legacyWorkspaceRequests.length, 0, "the settings page must not call legacy workspace");
  assert.equal(await section2Tab.getAttribute("aria-selected"), "true", "the second clause must be selected by default");
  assert.equal(await templatePanel.getByRole("textbox", { name: "模板名称", exact: true }).count(), 0);
  assert.equal(await templatePanel.getByRole("textbox", { name: "模板版本", exact: true }).count(), 0);
  assert.equal(await section2Editor.textContent(), initialTemplate.sectionTemplates.section2);

  const savedSection2 = "第二条自动化保存验收内容";
  await section2Editor.fill(savedSection2);
  const firstSaveResponse = page.waitForResponse((response) => (
    response.request().method() === "PUT"
      && response.url().includes("/api/production-order-new/business-settings/contract_template")
  ));
  await save.click();
  await firstSaveResponse;
  await contractSettingsPanel.getByRole("button", { name: "已保存", exact: true }).waitFor();

  assert.equal(settingsPuts.length, 1, "one explicit template save should issue one domain PUT");
  assert.equal(settingsPuts[0].key, "contract_template");
  assert.equal(settingsPuts[0].value.templateName, initialTemplate.templateName, "saving a clause must preserve the stored template name");
  assert.equal(settingsPuts[0].value.version, initialTemplate.version, "saving a clause must preserve the stored template version");
  assert.equal(settingsPuts[0].value.sectionTemplates.section2, savedSection2);
  for (const key of ["section3", "section4", "section5", "section6", "section7"]) {
    assert.equal(settingsPuts[0].value.sectionTemplates[key], initialTemplate.sectionTemplates[key], `${key} must be preserved`);
  }

  const readsBeforeRefresh = settingsGets.length;
  await contractSettingsPanel.getByRole("button", { name: "刷新合同模板", exact: true }).click();
  await waitForCount(() => settingsGets.length, readsBeforeRefresh + 1);
  await section2Editor.waitFor();
  assert.equal(await section2Editor.textContent(), savedSection2, "refresh must re-read the clause returned by the domain API");

  const savedSection2Again = "第二条自动化复核保存内容";
  await section2Editor.fill(savedSection2Again);
  const secondSaveResponse = page.waitForResponse((response) => (
    response.request().method() === "PUT"
      && response.url().includes("/api/production-order-new/business-settings/contract_template")
  ));
  await save.click();
  await secondSaveResponse;
  await contractSettingsPanel.getByRole("button", { name: "已保存", exact: true }).waitFor();

  assert.equal(settingsPuts.length, 2, "each explicit template save should issue one domain PUT");
  assert.equal(settingsPuts.at(-1).value.templateName, initialTemplate.templateName);
  assert.equal(settingsPuts.at(-1).value.version, initialTemplate.version);
  assert.equal(settingsPuts.at(-1).value.sectionTemplates.section2, savedSection2Again);
  assert.equal(legacyBootstrapRequests.length, 0, "template saves must stay independent of bootstrap");
  assert.equal(legacyWorkspaceRequests.length, 0, "template saves must stay independent of workspace writes");
  assert.deepEqual(problems, []);

  console.log(JSON.stringify({
    ok: true,
    settingsReads: settingsGets.length,
    settingsWrites: settingsPuts.length,
    savedKey: settingsPuts[0].key,
    savedTemplate: { templateName: initialTemplate.templateName, version: initialTemplate.version, section2: savedSection2Again },
    legacyBootstrapRequests: legacyBootstrapRequests.length,
    legacyWorkspaceRequests: legacyWorkspaceRequests.length,
    apiRequests: requests.length,
  }));
} finally {
  await browser.close();
}

async function waitForCount(read, expected) {
  const deadline = Date.now() + 3000;
  while (Date.now() < deadline) {
    if (read() >= expected) return;
    await new Promise((resolve) => setTimeout(resolve, 20));
  }
  assert.ok(read() >= expected);
}

async function json(route, body, status = 200) {
  await route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
}
