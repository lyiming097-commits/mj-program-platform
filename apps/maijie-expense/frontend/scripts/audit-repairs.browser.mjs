import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { readFile } from "node:fs/promises";
import { EXPENSE_CATEGORY_DEFINITIONS, INVOICE_TITLES } from "../src/data/expenseSeed.js";

const require = createRequire(import.meta.url);
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || "playwright");
const origin = process.env.EXPENSE_TEST_ORIGIN || "https://oa.hzmaijie.com:4433";
const assetBase = process.env.EXPENSE_TEST_ASSET_BASE;
const session = { sessionId: "expense-repair-fixture", userId: "audit-user", name: "隔离验证员", canUseSystemAdmin: true, canManageApp: true };
const workflow = [
  { id: "apply", name: "报销申请", type: "start", required: true },
  { id: "department", name: "部门负责人审批", type: "approval", owner: "审批人", mode: "或签" },
  { id: "finance", name: "财务审核", type: "approval", owner: "财务", mode: "或签" },
  { id: "payment", name: "付款确认", type: "approval", owner: "财务", mode: "或签" },
  { id: "archive", name: "完成", type: "end", required: true },
];
const departments = [{ deptId: "fixture", name: "验证组" }, { deptId: "product", name: "产品组" }, { deptId: "finance", name: "财务组" }];
const employees = [
  { userId: session.userId, name: session.name, departments: [departments[0]] },
  { userId: "same-product", name: "张伟", departments: [departments[1]], pinyin: "zhangwei", pinyinInitials: "zw" },
  { userId: "same-finance", name: "张伟", departments: [departments[2]], pinyin: "zhangwei", pinyinInitials: "zw" },
];
const fixtureClaim = { id: "fixture-draft", recordId: 111, reason: "=1+1", note: " \t=2+2", company: INVOICE_TITLES[0].name,
  companyId: INVOICE_TITLES[0].id, applicant: session.name, applicantId: session.userId, department: "验证组", bearer: session.name,
  bearerId: session.userId, bearerDepartment: "验证组", bearerDepartmentId: "fixture", recipient: session.name, recipientId: session.userId,
  date: "2026-10-10", submittedAt: "2026-10-10T02:00:00Z", updatedAt: "2026-10-10T02:00:00Z", revision: 1,
  claimNumber: "ISOLATED-111", status: "approving", amount: 10, items: [{ id: "line-1", category: "交通费", date: "2026-10-10", amount: 10,
    invoiceAmount: 10, invoiceNo: "@SUM(A1)", receiptFiles: [], supplementFiles: [], routeFiles: [] }] };
const browser = await chromium.launch({ headless: true, args: ["--no-proxy-server"] });
const errors = [];
async function waitForPending(pending) {
  const deadline = Date.now() + 5000;
  while (!pending.length && Date.now() < deadline) await new Promise((resolve) => setTimeout(resolve, 25));
  assert.ok(pending.length, "expected an isolated pending write");
}

async function fixture({ mobile = false } = {}) {
  const context = await browser.newContext({ viewport: mobile ? { width: 390, height: 844 } : { width: 1440, height: 960 }, acceptDownloads: true });
  await context.addInitScript((data) => sessionStorage.setItem("mj_program_login_session", JSON.stringify(data)), session);
  if (assetBase) await context.route("**/maijie-expense/**", async (route) => {
    const url = new URL(route.request().url());
    await route.fulfill({ response: await route.fetch({ url: assetBase + url.pathname + url.search }) });
  });
  const writes = [];
  const pending = [];
  await context.route("**/api/**", async (route) => {
    const request = route.request();
    const path = new URL(request.url()).pathname;
    if (!["GET", "HEAD"].includes(request.method())) writes.push(path);
    if (path.endsWith("/claims/save")) {
      const payload = JSON.parse(request.postData().match(/name="payload"\r\n\r\n([\s\S]*?)\r\n--/)[1]);
      pending.push({ route, payload }); return;
    }
    if (path.endsWith("/workflow") && request.method() === "PUT") { pending.push({ route, payload: request.postDataJSON() }); return; }
    let data = { ok: true, items: [], data: [], total: 0, count: 0 };
    if (["/api/auth/session/validate", "/api/maijie-expense/session/"].includes(path)) data = { ok: true, ...session };
    if (path.endsWith("/directory")) data = { ok: true, employees, departments, orgRevision: 1 };
    if (path.endsWith("/expense-categories")) data = { ok: true, data: EXPENSE_CATEGORY_DEFINITIONS, revision: 1 };
    if (path.endsWith("/invoice-titles")) data = { ok: true, data: INVOICE_TITLES, revision: 1 };
    if (path.endsWith("/workflow")) data = { ok: true, data: workflow, revision: 1 };
    if (path.endsWith("/settings/roles")) data = { ok: true, roles: [{ code: "admin", name: "管理员", note: "隔离测试" }], items: [], revision: 0 };
    if (path.endsWith("/reports/claims")) data = { ok: true, items: [fixtureClaim], count: 1, allowedScopes: ["personal", "department", "company"] };
    await route.fulfill({ json: data });
  });
  const page = await context.newPage();
  page.on("pageerror", (error) => errors.push(error.message));
  await page.goto(`${origin}/maijie-expense/`);
  await page.getByRole("button", { name: "确认申请信息，开始上传", exact: true }).waitFor();
  await page.waitForFunction(() => !document.querySelector('[aria-label="费用承担人"]')?.disabled);
  const navigate = async (name) => {
    if (mobile) await page.getByRole("button", { name: "打开导航菜单", exact: true }).click();
    await page.getByRole("button", { name, exact: true }).filter({ visible: true }).click();
  };
  return { context, page, pending, writes, navigate };
}

try {
  {
    const { context, page, pending, navigate } = await fixture();
    await navigate("审批设置");
    await page.getByRole("tab", { name: "审批流程", exact: true }).click();
    const nodes = page.getByRole("list", { name: "报销审批流程", exact: true }).locator("h3");
    await page.getByRole("button", { name: "下移部门负责人审批", exact: true }).click();
    const edited = await nodes.allTextContents();
    await page.getByRole("tab", { name: "信息管理", exact: true }).click();
    let dialog = page.getByRole("alertdialog", { name: "是否放弃修改", exact: true });
    await dialog.waitFor();
    await dialog.getByRole("button", { name: "继续编辑", exact: true }).click();
    assert.deepEqual(await nodes.allTextContents(), edited);
    await navigate("我的单据");
    await dialog.waitFor(); await dialog.getByRole("button", { name: "继续编辑", exact: true }).click();
    assert.deepEqual(await nodes.allTextContents(), edited);
    await page.getByRole("button", { name: "保存流程", exact: true }).click();
    await waitForPending(pending);
    await page.waitForFunction(() => document.querySelector('[role="tab"]')?.disabled);
    assert.ok(pending.length === 1);
    await navigate("我的单据");
    assert.ok(new URL(page.url()).pathname.endsWith("/settings/"));
    assert.ok(await page.locator('ol[aria-label="报销审批流程"]').isVisible());
    await pending.shift().route.fulfill({ status: 409, json: { error: "隔离验证：版本冲突" } });
    await page.getByRole("button", { name: "保存流程", exact: true }).waitFor();
    await page.getByText("隔离验证：版本冲突", { exact: true }).first().waitFor();
    assert.deepEqual(await nodes.allTextContents(), edited);
    assert.ok(await page.locator(".expense-toast-warning").count());
    await page.getByRole("tab", { name: "管理员权限", exact: true }).click();
    await dialog.getByRole("button", { name: "确认放弃", exact: true }).click();
    await page.getByRole("button", { name: "添加", exact: true }).nth(1).click();
    const picker = page.getByRole("dialog", { name: "添加人员", exact: true });
    await picker.getByRole("checkbox", { name: "选择隔离验证员", exact: true }).check();
    await picker.getByRole("button", { name: "关闭", exact: true }).click();
    await page.getByRole("button", { name: "刷新", exact: true }).click();
    await dialog.waitFor(); await page.keyboard.press("Escape");
    assert.ok(await page.getByRole("button", { name: "保存", exact: true }).isEnabled());
    await page.getByRole("tab", { name: "信息管理", exact: true }).click();
    await dialog.getByRole("button", { name: "确认放弃", exact: true }).click();
    await page.getByRole("button", { name: "添加分类", exact: true }).click();
    const editor = page.getByRole("dialog", { name: "费用分类编辑", exact: true });
    await editor.getByRole("textbox", { name: "分类名称", exact: true }).fill("未保存分类");
    const box = await editor.boundingBox();
    await page.mouse.move(box.x + 30, box.y + 30); await page.mouse.down();
    await page.mouse.move(5, 5); await page.mouse.up();
    assert.ok(await editor.isVisible(), "dragging from content to backdrop must preserve the editor");
    assert.equal(await page.getByRole("alertdialog").count(), 0);
    await page.mouse.click(5, 5);
    await dialog.waitFor(); await page.keyboard.press("Escape");
    assert.equal(await editor.getByRole("textbox", { name: "分类名称", exact: true }).inputValue(), "未保存分类");
    await editor.getByRole("button", { name: "取消", exact: true }).click();
    await dialog.waitFor(); await page.keyboard.press("Escape");
    assert.equal(await editor.getByRole("textbox", { name: "分类名称", exact: true }).inputValue(), "未保存分类");
    await editor.getByRole("button", { name: "取消", exact: true }).click();
    await dialog.getByRole("button", { name: "确认放弃", exact: true }).click();
    console.log("PASS settings: tabs, sidebar, refresh, saving, conflict, editor cancellation retain drafts.");
    await context.close();
  }
  for (const mobile of [false, true]) {
    const { context, page, pending, navigate } = await fixture({ mobile });
    const reason = page.getByRole("textbox", { name: /报销事由/, includeHidden: true });
    await reason.fill("待保存内容");
    await page.getByRole("button", { name: "费用承担人", exact: true }).click();
    {
      const picker = page.getByRole("dialog", { name: "选择费用承担人", exact: true });
      await picker.getByRole("searchbox", { name: "搜索费用承担人", exact: true }).fill("ZW");
      await picker.getByRole("button", { name: "选择张伟（财务组）", exact: true }).click();
    }
    await page.getByRole("button", { name: "保存草稿", exact: true }).click();
    await waitForPending(pending);
    await page.waitForFunction(() => document.querySelector('[aria-label="费用承担人"]')?.closest('[inert]'));
    assert.equal(pending.length, 1);
    const save = pending.shift();
    assert.equal(save.payload.bearerId, "same-finance");
    assert.equal(save.payload.bearerDepartmentId, "finance");
    assert.equal(save.payload.companyId, INVOICE_TITLES[0].id);
    await navigate("我的单据");
    assert.equal(await page.getByRole("alertdialog").count(), 0);
    assert.equal(await reason.inputValue(), "待保存内容");
    await save.route.fulfill({ json: { ok: true, item: { ...fixtureClaim, ...save.payload, status: "draft", revision: 2, updatedAt: "2026-10-10T04:00:00Z" } } });
    await page.waitForFunction(() => !document.querySelector('[aria-label="费用承担人"]')?.closest('[inert]'));
    await navigate("我的单据");
    await page.getByRole("heading", { name: "我的报销单", exact: true }).waitFor();
    await navigate("我要报销");
    await page.getByRole("button", { name: "退出编辑", exact: true }).click();
    await reason.fill("新的报销内容");
    assert.equal(await reason.inputValue(), "新的报销内容");
    console.log(`PASS ${mobile ? "mobile" : "desktop"}: stable identity payload and busy navigation protection.`);
    await context.close();
  }
  {
    const { context, page, navigate } = await fixture();
    await navigate("查询报表");
    await page.getByRole("button", { name: "费用台账", exact: true }).click();
    const download = page.waitForEvent("download");
    await page.getByRole("button", { name: "导出筛选数据", exact: true }).click();
    const csv = await readFile(await (await download).path(), "utf8");
    assert.ok(csv.includes('"\'=1+1"'));
    assert.ok(csv.includes('"\' \t=2+2"'));
    assert.ok(!csv.includes('"=1+1"'));
    console.log("PASS report export: spreadsheet formulas are neutralized.");
    await context.close();
  }
  assert.deepEqual(errors, []);
  console.log("All authentication and business APIs mocked; no production data reads or writes.");
} finally { await browser.close(); }
