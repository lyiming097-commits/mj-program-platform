import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { mkdir, readFile } from "node:fs/promises";
import { resolve } from "node:path";
import { EXPENSE_CATEGORY_DEFINITIONS, INVOICE_TITLES } from "../src/data/expenseSeed.js";

const require = createRequire(import.meta.url);
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || "playwright");
const origin = process.env.EXPENSE_TEST_ORIGIN || "http://127.0.0.1:17903";
const entry = process.env.EXPENSE_TEST_ENTRY || "/maijie-expense/release-20261012-rail-refund/";
const fixtureDirectory = resolve(process.env.EXPENSE_TEST_FIXTURE_DIR || ".codex-artifacts/expense-rail-refund-20261012");
const artifacts = process.env.EXPENSE_TEST_ARTIFACT_DIR;
const results = JSON.parse(await readFile(resolve(fixtureDirectory, "ocr-pipeline-results.json"), "utf8"));
const session = { sessionId: "isolated-refund-session", userId: "isolated-refund-user", name: "隔离验证员", canUseSystemAdmin: true, canManageApp: true };
const department = { deptId: "isolated-refund-dept", name: "隔离验证组" };
const errors = [];
const browser = await chromium.launch({ headless: true, args: ["--no-proxy-server"] });

try {
  if (artifacts) await mkdir(artifacts, { recursive: true });
  for (const [width, extension] of [[1440, ".pdf"], [1024, ".png"], [390, ".pdf"]]) {
    const context = await browser.newContext({ viewport: { width, height: width < 768 ? 844 : 960 } });
    await context.addInitScript(session => {
      sessionStorage.setItem("mj_program_login_session", JSON.stringify(session));
      window.__refundSave = null;
      const originalFetch = window.fetch.bind(window);
      window.fetch = (input, options) => {
        const url = typeof input === "string" ? input : input.url;
        if (url.includes("/api/maijie-expense/claims/save") && options?.body instanceof FormData) {
          window.__refundSave = JSON.parse(options.body.get("payload"));
        }
        return originalFetch(input, options);
      };
    }, session);
    let page;
    await context.route("**/api/**", async route => {
      const path = new URL(route.request().url()).pathname;
      let data = { ok: true, items: [], data: [], total: 0, count: 0, page: 1, pages: 1, canView: true, unreadCount: 0 };
      if (["/api/auth/session/validate", "/api/maijie-expense/session/"].includes(path)) data = { ok: true, ...session };
      if (path.endsWith("/directory")) data = { ok: true, employees: [{ userId: session.userId, name: session.name, departments: [department] }], departments: [department], orgRevision: 1 };
      if (path.endsWith("/expense-categories")) data = { ok: true, data: EXPENSE_CATEGORY_DEFINITIONS, revision: 1 };
      if (path.endsWith("/invoice-titles")) data = { ok: true, data: INVOICE_TITLES, revision: 1 };
      if (path.endsWith("/reports/claims")) data.allowedScopes = ["personal", "department", "company"];
      if (path.endsWith("/ocr/recognize")) data = { ok: true, ...results[extension] };
      if (path.endsWith("/claims/save")) {
        const payload = await page.evaluate(() => window.__refundSave);
        assert.ok(payload);
        data = { ok: true, item: { ...payload, recordId: 100, revision: 1, status: "draft", claimNumber: "ISOLATED-REFUND", amount: 37.5,
          items: payload.items.map(item => ({ ...item, receiptFiles: [{ id: 1000, name: "isolated-rail-refund" + extension, available: true }] })) } };
      }
      await route.fulfill({ json: data });
    });
    page = await context.newPage();
    page.on("pageerror", error => errors.push(error.message));
    page.setDefaultTimeout(15000);
    await page.goto(origin + entry);
    await page.getByRole("button", { name: "确认申请信息，开始上传", exact: true }).waitFor();
    await page.waitForFunction(() => !document.querySelector('[aria-label="费用承担人"]')?.disabled);
    await page.getByRole("textbox", { name: /报销事由/ }).fill("隔离退票费验证");
    await page.getByRole("spinbutton", { name: /出差天数/ }).fill("1");
    await page.getByRole("button", { name: "确认申请信息，开始上传", exact: true }).click();
    await page.locator('input[type="file"][accept=".pdf,.ofd,.jpg,.jpeg,.png,.xlsx"]').setInputFiles(resolve(fixtureDirectory, "isolated-rail-refund" + extension));
    await page.getByRole("table", { name: "费用明细列表", exact: true }).getByRole("row").filter({ hasText: results[extension].fields.invoiceNo }).click();
    const editor = page.getByRole("dialog", { name: "费用明细详情", exact: true });
    await editor.waitFor();
    assert.equal(await editor.getByRole("spinbutton", { name: /报销金额/ }).inputValue(), "37.5");
    assert.equal(await editor.getByRole("spinbutton", { name: /发票价税合计/ }).inputValue(), "37.5");
    assert.equal(await editor.getByRole("textbox", { name: /费用说明/ }).inputValue(), "铁路退票费");
    assert.equal(await editor.getByText("铁路电子客票（退票费）", { exact: true }).isVisible(), true);
    assert.equal(await editor.getByText("不可抵扣", { exact: true }).isVisible(), true);
    assert.equal(await editor.getByText("预计可抵扣 0.00 元", { exact: true }).isVisible(), true);
    assert.equal(await editor.getByText(/发票税额需大于0|抵扣信息待补充|请核对并补充/).count(), 0);
    if (artifacts) await page.screenshot({ path: resolve(artifacts, `refund-${width}.png`) });
    await page.getByRole("button", { name: "关闭费用明细详情", exact: true }).click();
    await page.getByRole("button", { name: "保存草稿", exact: true }).click();
    await page.getByText("草稿已保存", { exact: true }).first().waitFor();
    const saved = await page.evaluate(() => window.__refundSave);
    assert.equal(saved.items[0].amount, 37.5);
    assert.equal(saved.items[0].invoiceAmount, 37.5);
    assert.equal(saved.items[0].invoiceType, "铁路电子客票（退票费）");
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), "page stays within viewport");
    console.log(`PASS ${width}px ${extension}: upload fills 37.50 reimbursement/total, preserves refund type, removes inappropriate tax prompt and saves the complete values`);
    await context.close();
  }
  assert.deepEqual(errors, []);
  console.log("All business APIs mocked using real isolated OCR pipeline results; no production business data read or written. No browser runtime errors.");
} finally {
  await browser.close();
}
