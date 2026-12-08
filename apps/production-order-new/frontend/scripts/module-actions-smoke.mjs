import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";

import { chromium } from "playwright";

import { installPlatformApiMocks } from "./browser-test-helpers.mjs";
import { installProductionOrderMocks, smokeData } from "./production-order-smoke-mocks.mjs";

const baseUrl = process.env.BROWSER_BASE_URL || "http://127.0.0.1:4183/production-order-new/";
const executablePath = process.env.CHROMIUM_PATH || undefined;
const browser = await chromium.launch({ headless: true, executablePath });
const removedCrmWorkspaceTabs = ["合同清单", "客户列表", "我司主体"];
const orderExportFilename = `合同清单_${new Date().toISOString().slice(0, 10)}.csv`;

// Keep this list aligned with constants.js. The test uses labels rendered by
// PlatformSidebar instead of selectors from the retired HTML implementation.
const modules = [
  { id: "orders", nav: "订单管理", evidence: "订单列表", exportName: "导出当前订单列表", filename: orderExportFilename, header: "项目名称", createName: "新增订单", dialogEvidence: "新增销售订单", closeName: "关闭订单详情" },
  { id: "shipping", nav: "发货", evidence: "待发货合同" },
  { id: "invoice", nav: "开票", evidence: "待开票" },
  { id: "payment", nav: "收款", evidence: "待收款" },
  { id: "expense", nav: "费用", evidence: "费用列表", createName: "新增费用", dialogName: "新增费用", closeName: "关闭费用详情" },
  { id: "settings", nav: "设置", evidence: "权限分配" },
];

try {
  const page = await browser.newPage({ viewport: { width: 1440, height: 900 }, acceptDownloads: true });
  const problems = [];
  const { telemetry } = await installProductionOrderMocks(page);
  await installPlatformApiMocks(page);
  await page.route((url) => url.pathname === "/api/production-order-new/crm-parity/contracts", async (route) => {
    if (route.request().method() !== "GET") {
      await route.fallback();
      return;
    }
    await route.fulfill({
      status: 200,
      contentType: "application/json",
      body: JSON.stringify({ ok: true, items: [structuredClone(smokeData.crmContract)], total: 1, page: 1, pageSize: 20, totalPages: 1 }),
    });
  });
  page.on("console", (message) => {
    if (["warning", "error"].includes(message.type())) problems.push(`console: ${message.text()}`);
  });
  page.on("pageerror", (error) => problems.push(`pageerror: ${error.message}`));
  page.on("requestfailed", (request) => problems.push(`requestfailed: ${request.url()}`));

  await page.goto(baseUrl, { waitUntil: "load" });
  await waitUntilReady(page);
  const sidebar = page.locator(".production-order-shell > .platform-sidebar.is-fixed");
  await sidebar.waitFor();
  assert.equal(await sidebar.getByRole("button", { name: "返回平台首页", exact: true }).count(), 0);
  assert.equal(await page.getByText("当前用户与权限", { exact: true }).count(), 0);
  assert.equal(await page.getByLabel("选择当前角色", { exact: true }).count(), 0);
  assert.equal(await sidebar.getByRole("button", { name: /^CRM合同(?:$|\s)/ }).count(), 0, "removed CRM contracts workspace must not remain in the sidebar");
  assert.equal(await sidebar.getByRole("button", { name: /^完成订单(?:$|\s)/ }).count(), 0, "completed orders must not remain as a standalone module");

  await page.goto(`${baseUrl}#/completed`, { waitUntil: "load" });
  await waitUntilReady(page);
  await page.waitForFunction(() => window.location.hash === "#/orders");

  await page.goto(`${baseUrl}#/crm-contracts`, { waitUntil: "load" });
  await waitUntilReady(page);
  await page.waitForFunction(() => window.location.hash === "#/orders");
  for (const label of removedCrmWorkspaceTabs) {
    assert.equal(await page.getByRole("tab", { name: label, exact: true }).count(), 0, `${label} must not remain as a top-level CRM workspace tab`);
  }

  let downloads = 0;
  let creates = 0;
  for (const item of modules) {
    const nav = sidebar.getByRole("button", { name: new RegExp(`^${escapeRegex(item.nav)}(?:$|\\s)`) });
    assert.equal(await nav.count(), 1, `${item.nav} should be present once`);
    await nav.click();
    await page.waitForFunction((id) => window.location.hash === `#/${id}`, item.id);
    // WorkspaceTabs is deliberately teleported into the shell's top host so
    // every module keeps the same CRM-style navigation rail.  Evidence may
    // therefore live outside `.module-content`; scope the assertion to the
    // rendered workspace while still excluding the fixed platform chrome.
    const workspace = page.locator(".production-order-main");
    await workspace.getByText(item.evidence, { exact: false }).first().waitFor();

    if (item.exportAction || item.exportName) {
      const exportButton = item.exportAction
        ? page.locator(`button[data-ai-action="${item.exportAction}"]`).first()
        : page.getByRole("button", { name: item.exportName, exact: true }).first();
      await exportButton.waitFor();
      assert.equal(await exportButton.isDisabled(), false, `${item.nav} export should be enabled with fixture data`);
      const downloadEvent = page.waitForEvent("download");
      await exportButton.click();
      const download = await downloadEvent;
      const body = await readFile(await download.path(), "utf8");
      assert.match(body.split("\n", 1)[0], new RegExp(escapeRegex(item.header)), `${item.nav} export header`);
      assert.equal(download.suggestedFilename(), item.filename, `${item.nav} export filename`);
      downloads += 1;
    }

    if (item.detailName) {
      if (item.id === "shipping") {
        await page.getByRole("tab", { name: "发货流水", exact: true }).click();
        const detailRow = page.getByRole("row", { name: /^查看发货记录/ }).first();
        await detailRow.waitFor();
        await detailRow.press("Enter");
      } else {
        const detailButton = page.getByRole("button", { name: "查看详情", exact: true }).first();
        await detailButton.waitFor();
        await detailButton.click();
      }
      const detailDialog = page.getByRole("dialog", { name: item.detailName, exact: true });
      await detailDialog.waitFor();
      if (item.id === "shipping") {
        const trackingField = detailDialog.getByLabel("物流单号", { exact: true });
        await trackingField.waitFor();
        assert.equal(await trackingField.inputValue(), "SMOKE-TRACK-001");
      } else {
        await detailDialog.getByText("SMOKE-TRACK-001", { exact: true }).waitFor();
      }
      await detailDialog.getByRole("button", { name: item.detailCloseName || "关闭", exact: true }).click();
      await detailDialog.waitFor({ state: "detached" });
    }

    if (item.createName) {
      const createButton = page.getByRole("button", { name: item.createName, exact: true }).last();
      await createButton.waitFor();
      await createButton.click();
      if (item.id === "workshop") {
        const drawer = page.getByRole("dialog").filter({ hasText: "新建生产任务单" }).first();
        await drawer.waitFor();
        await drawer.getByTitle("关闭").click();
      } else {
        const dialog = item.dialogEvidence
          ? page.getByRole("dialog").filter({ hasText: item.dialogEvidence }).last()
          : page.getByRole("dialog", { name: item.dialogName, exact: true });
        await dialog.waitFor();
        await dialog.getByRole("button", { name: item.closeName || "关闭", exact: true }).click();
        await dialog.waitFor({ state: "detached" });
      }
      creates += 1;
    }
  }

  assert.equal(telemetry.workspacePuts.length, 0, "navigation and exports must not write the legacy workspace");
  assert.deepEqual(problems, []);
  console.log(JSON.stringify({ ok: true, modules: modules.length, verifiedDownloads: downloads, verifiedCreates: creates }));
} finally {
  await browser.close();
}

async function waitUntilReady(page) {
  await page.locator(".app-state[role='status']").waitFor({ state: "detached" });
  await page.locator(".production-order-main").waitFor();
}

function escapeRegex(value) {
  return String(value).replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
}
