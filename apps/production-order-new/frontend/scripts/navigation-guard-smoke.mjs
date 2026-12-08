import assert from "node:assert/strict";

import { chromium } from "playwright";

import { installPlatformApiMocks } from "./browser-test-helpers.mjs";
import { installProductionOrderMocks } from "./production-order-smoke-mocks.mjs";

const baseUrl = process.env.BROWSER_BASE_URL || "http://127.0.0.1:4182/production-order-new/";
const executablePath = process.env.CHROMIUM_PATH || undefined;
const browser = await chromium.launch({ headless: true, executablePath });
const settingsState = [{
  key: "contract_template",
  group: "contract",
  label: "合同模板",
  valueType: "object",
  value: {
    templateName: "导航保护合同模板",
    version: "v1.0",
    templateBody: "",
    externalSections: [],
    internalSections: [],
    clauses: {},
    sectionTemplates: {
      section2: "第二条导航保护模板内容",
      section3: "第三条导航保护模板内容",
      section4: "第四条导航保护模板内容",
      section5: "第五条导航保护模板内容",
      section6: "第六条导航保护模板内容",
      section7: "第七条导航保护模板内容",
    },
  },
  description: "订单合同使用的标准模板。",
  sortOrder: 10,
}];
let settingsGate = null;
let settingPuts = 0;

function pageLocation(page) {
  return page.evaluate(() => `${window.location.pathname}${window.location.search}${window.location.hash}`);
}

try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
  const problems = [];
  await installProductionOrderMocks(page);
  await installPlatformApiMocks(page);
  await page.route((url) => url.pathname.startsWith("/api/production-order-new/business-settings"), async (route) => {
    const request = route.request();
    const url = new URL(request.url());
    if (url.pathname === "/api/production-order-new/business-settings" && request.method() === "GET") {
      await json(route, { ok: true, items: structuredClone(settingsState) });
      return;
    }
    if (request.method() === "PUT") {
      settingPuts += 1;
      if (settingsGate) await settingsGate.promise;
      const key = decodeURIComponent(url.pathname.split("/").at(-1));
      const item = settingsState.find((entry) => entry.key === key);
      if (item) item.value = structuredClone(request.postDataJSON().value);
      await json(route, { ok: true, item: structuredClone(item) });
      return;
    }
    await route.fallback();
  });
  page.on("console", (message) => {
    if (["warning", "error"].includes(message.type())) problems.push(`console: ${message.text()}`);
  });
  page.on("pageerror", (error) => problems.push(`pageerror: ${error.message}`));
  page.on("requestfailed", (request) => problems.push(`requestfailed: ${request.url()}`));

  await page.goto(`${baseUrl}#/shipping`, { waitUntil: "load" });
  await page.locator(".app-state[role='status']").waitFor({ state: "detached" });
  const sidebar = page.locator(".production-order-shell > .platform-sidebar.is-fixed");
  const ordersNavigation = sidebar.getByRole("button", { name: /^订单管理(?:$|\s)/ });
  const shippingNavigation = sidebar.getByRole("button", { name: /^发货(?:$|\s)/ });
  await ordersNavigation.click();
  await page.waitForFunction(() => window.location.hash === "#/orders");

  const createButton = page.getByRole("button", { name: "新增订单", exact: true });
  await createButton.click();
  const createDialog = page.getByRole("dialog").filter({ hasText: "新增销售订单" }).last();
  await createDialog.waitFor();
  const projectName = createDialog.getByPlaceholder("请输入项目名称", { exact: true });
  await projectName.fill("导航保护中的订单草稿");
  const ordersUrl = await pageLocation(page);

  // Sidebar navigation is guarded even if an integration invokes the action
  // while a full-screen drawer is open.
  await shippingNavigation.evaluate((element) => element.click());
  let confirm = page.getByRole("alertdialog", { name: "是否离开当前操作", exact: true });
  await confirm.waitFor();
  assert.equal(await pageLocation(page), ordersUrl, "blocked sidebar navigation must keep the exact URL");
  assert.equal(await createDialog.count(), 1, "blocked sidebar navigation must keep the draft mounted");
  assert.equal(await projectName.inputValue(), "导航保护中的订单草稿");
  assert.equal(await documentScrollState(page), "hidden:hidden", "nested confirmation must retain the drawer scroll lock");
  await confirm.getByRole("button", { name: "继续编辑", exact: true }).click();
  await confirm.waitFor({ state: "detached" });
  assert.equal(await projectName.evaluate((element) => document.activeElement === element), true, "cancel must restore focus to the draft field");

  // A browser Back first restores the dirty workspace. Confirming then applies
  // the captured history target exactly once.
  await page.evaluate(() => window.history.back());
  confirm = page.getByRole("alertdialog", { name: "是否离开当前操作", exact: true });
  await confirm.waitFor();
  assert.equal(await pageLocation(page), ordersUrl, "Back cancellation surface must restore the dirty workspace URL");
  assert.equal(await projectName.inputValue(), "导航保护中的订单草稿");
  await confirm.getByRole("button", { name: "继续编辑", exact: true }).click();
  await confirm.waitFor({ state: "detached" });
  assert.equal(await pageLocation(page), ordersUrl);

  await page.evaluate(() => window.history.back());
  confirm = page.getByRole("alertdialog", { name: "是否离开当前操作", exact: true });
  await confirm.waitFor();
  await confirm.getByRole("button", { name: "放弃并离开", exact: true }).click();
  await page.waitForFunction(() => window.location.hash === "#/shipping");
  await createDialog.waitFor({ state: "detached" });
  assert.equal(await documentScrollState(page), ":", "confirmed navigation must release all document scroll locks");

  // Direct hash changes use the same guard instead of bypassing the sidebar.
  await ordersNavigation.click();
  await page.waitForFunction(() => window.location.hash === "#/orders");
  await createButton.click();
  await createDialog.waitFor();
  await projectName.fill("直接地址变更保护草稿");
  const directChangeUrl = await pageLocation(page);
  await page.evaluate(() => { window.location.hash = "/payment"; });
  confirm = page.getByRole("alertdialog", { name: "是否离开当前操作", exact: true });
  await confirm.waitFor();
  assert.equal(await pageLocation(page), directChangeUrl, "direct hash changes must restore the dirty workspace URL");
  assert.equal(await projectName.inputValue(), "直接地址变更保护草稿");
  await confirm.getByRole("button", { name: "继续编辑", exact: true }).click();
  await confirm.waitFor({ state: "detached" });

  await page.evaluate(() => { window.location.hash = "/payment"; });
  await confirm.waitFor();
  await confirm.getByRole("button", { name: "放弃并离开", exact: true }).click();
  await page.waitForFunction(() => window.location.hash === "#/payment");
  await createDialog.waitFor({ state: "detached" });

  // While the contract-template PUT is unresolved, the shared navigation confirmation
  // must remain a wait/cancel surface. It cannot discard the mounted page and
  // leave the server outcome unknown.
  const settingsNavigation = sidebar.getByRole("button", { name: /^设置(?:$|\s)/ });
  await settingsNavigation.click();
  await page.waitForFunction(() => window.location.hash === "#/settings");
  const settingsPage = page.locator(".settings-page");
  const settingsTabs = page.getByRole("tablist", { name: "设置页面", exact: true });
  const contractSettingsTab = settingsTabs.getByRole("tab", { name: "合同设置", exact: true });
  await waitUntilEnabled(contractSettingsTab);
  await contractSettingsTab.click();
  const contractSettingsPanel = settingsPage.getByRole("tabpanel", { name: "合同设置", exact: true });
  const templatePanel = contractSettingsPanel.getByRole("tabpanel", { name: "合同模板设置", exact: true });
  const section2Editor = templatePanel.getByRole("textbox", { name: "第二条质量与技术标准内容", exact: true });
  const templateSave = contractSettingsPanel.locator('[data-ai-action="production-order.settings.contract-template.save"]');
  await section2Editor.waitFor();
  await section2Editor.fill("第二条侧栏保存阻塞内容");
  settingsGate = deferred();
  const putsBeforeSidebar = settingPuts;
  await templateSave.click();
  await expectCount(() => settingPuts, putsBeforeSidebar + 1);

  await ordersNavigation.click();
  confirm = page.getByRole("alertdialog", { name: "是否离开当前操作", exact: true });
  await confirm.waitFor();
  let blockedConfirm = confirm.getByRole("button", { name: "提交中，请稍候", exact: true });
  assert.equal(await blockedConfirm.isDisabled(), true, "sidebar navigation cannot discard an unresolved write");
  assert.equal(await confirm.getAttribute("aria-busy"), "true");
  await page.keyboard.press("Escape");
  await confirm.waitFor({ state: "detached" });
  assert.equal(await settingsPage.count(), 1, "Escape must continue editing while a write is pending");

  await ordersNavigation.click();
  await confirm.waitFor();
  await page.locator(".unsaved-changes-dialog-backdrop").click({ position: { x: 8, y: 8 } });
  await confirm.waitFor({ state: "detached" });
  assert.equal(await settingsPage.count(), 1, "backdrop click must continue editing while a write is pending");

  await ordersNavigation.click();
  await confirm.waitFor();
  settingsGate.resolve();
  settingsGate = null;
  const unblockedConfirm = confirm.getByRole("button", { name: "放弃并离开", exact: true });
  await unblockedConfirm.waitFor();
  assert.equal(await unblockedConfirm.isEnabled(), true, "finishing the write must automatically unblock confirmation");
  await unblockedConfirm.click();
  await page.waitForFunction(() => window.location.hash === "#/orders");

  // Browser Back follows the same rule. App restores the dirty settings URL,
  // then replays the captured history entry only after the write has settled.
  await settingsNavigation.click();
  await page.waitForFunction(() => window.location.hash === "#/settings");
  await section2Editor.waitFor();
  await section2Editor.fill("第二条后退保存阻塞专项内容");
  settingsGate = deferred();
  const putsBeforeBack = settingPuts;
  await templateSave.click();
  await expectCount(() => settingPuts, putsBeforeBack + 1);
  const settingsUrl = await pageLocation(page);

  await page.evaluate(() => window.history.back());
  await confirm.waitFor();
  blockedConfirm = confirm.getByRole("button", { name: "提交中，请稍候", exact: true });
  assert.equal(await blockedConfirm.isDisabled(), true, "Browser Back cannot discard an unresolved write");
  await blockedConfirm.evaluate((button) => button.click());
  assert.equal(await pageLocation(page), settingsUrl, "a disabled confirmation must keep the restored settings URL");
  assert.equal(await settingsPage.count(), 1, "a disabled confirmation must keep the saving page mounted");

  settingsGate.resolve();
  settingsGate = null;
  await unblockedConfirm.waitFor();
  assert.equal(await unblockedConfirm.isEnabled(), true);
  await unblockedConfirm.click();
  await page.waitForFunction(() => window.location.hash === "#/orders");
  await settingsPage.waitFor({ state: "detached" });
  assert.deepEqual(problems, []);
  console.log(JSON.stringify({ ok: true, sidebarGuard: true, browserBackGuard: true, directHashGuard: true, pendingWriteGuard: true, pendingWriteBackGuard: true, urlRestore: true, scrollStable: true }));
} finally {
  settingsGate?.resolve?.();
  await browser.close();
}

async function documentScrollState(page) {
  return page.evaluate(() => `${document.documentElement.style.overflow}:${document.body.style.overflow}`);
}

async function waitUntilEnabled(locator) {
  const deadline = Date.now() + 3000;
  while (Date.now() < deadline) {
    if (await locator.isEnabled()) return;
    await new Promise((resolve) => setTimeout(resolve, 20));
  }
  assert.equal(await locator.isEnabled(), true);
}

async function expectCount(read, expected) {
  const deadline = Date.now() + 3_000;
  while (Date.now() < deadline) {
    if (read() === expected) return;
    await new Promise((resolve) => setTimeout(resolve, 20));
  }
  assert.equal(read(), expected);
}

function deferred() {
  let resolve;
  const promise = new Promise((done) => { resolve = done; });
  return { promise, resolve };
}

async function json(route, body, status = 200) {
  await route.fulfill({ status, contentType: "application/json", body: JSON.stringify(body) });
}
