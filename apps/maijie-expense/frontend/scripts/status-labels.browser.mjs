import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { mkdir, readFile } from "node:fs/promises";
import { resolve } from "node:path";
import { EXPENSE_CATEGORY_DEFINITIONS, INVOICE_TITLES } from "../src/data/expenseSeed.js";

const require = createRequire(import.meta.url);
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || "playwright");
const origin = process.env.EXPENSE_TEST_ORIGIN || "http://127.0.0.1:17902";
const assetBase = process.env.EXPENSE_TEST_ASSET_BASE;
const artifacts = process.env.EXPENSE_TEST_ARTIFACT_DIR;
const entry = process.env.EXPENSE_TEST_ENTRY || "/maijie-expense/release-20261012-status/";
const session = { sessionId: "isolated-status-session", userId: "isolated-status-user", name: "隔离验证员", canUseSystemAdmin: true, canManageApp: true };
// Independent expectations: do not derive labels from the implementation under test.
const stages = [["draft", "待提交"], ["approving", "审批中"], ["finance", "财务审核中"], ["payment", "付款确认中"], ["returned", "已退回"], ["completed", "已完成"], ["paid", "已付款"]];
const returnNote = "隔离验证：金额与发票不一致，请核对";
const department = { deptId: "isolated-status-dept", name: "隔离验证组" };
const claims = stages.map(([status, label], index) => ({
  id: `isolated-${status}`, recordId: index + 100, claimNumber: `ISOLATED-${status}`,
  reason: `状态回归 ${label}`, note: "隔离测试", status, applicant: session.name, applicantId: session.userId,
  department: department.name, bearer: session.name, bearerDepartment: department.name, recipient: session.name,
  company: INVOICE_TITLES[0].name, date: "2026-10-12", submittedAt: "2026-10-12T01:00:00Z", updatedAt: "2026-10-12T01:00:00Z",
  amount: 106, documentType: "普通报销单", invoiceCount: 1, currentNode: label,
  nodeHint: status === "returned" ? `第1条费用明细 · 办公费 · ${returnNote}` : `节点提示 ${label}`,
  canEdit: false, canApprove: ["approving", "finance", "payment"].includes(status), canWithdraw: false,
  returnItems: status === "returned" ? [{ id: "item:1", label: "第1条费用明细 · 办公费", note: returnNote }] : [],
  comments: [], timeline: [], auditSummary: "隔离核对", waitDuration: "1分钟", ccRecordId: index + 200, ccReadAt: "2026-10-12T01:00:00Z",
  items: [{ id: `item-${status}`, category: "办公费", date: "2026-10-12", amount: 106, invoiceAmount: 106,
    invoiceNo: `ISOLATED-INVOICE-${status}`, amountWithoutTax: 100, taxAmount: 6, taxRate: 0.06, deductibleTax: 6,
    deductionStatus: "可抵扣", invoiceType: "增值税电子普通发票", receiptFiles: [], supplementFiles: [], routeFiles: [] }],
}));
const approvalClaims = [...claims.filter(claim => claim.status !== "draft"),
  { ...claims[1], id: "waiting", recordId: 500, claimNumber: "ISOLATED-waiting", canApprove: false, alreadyHandledByMe: false },
  { ...claims[2], id: "handled", recordId: 501, claimNumber: "ISOLATED-handled", canApprove: false, alreadyHandledByMe: true }];
const errors = [];
const writes = [];
const browser = await chromium.launch({ headless: true, args: ["--no-proxy-server"] });

function selectedClaims(source, status) {
  if (!status || status === "all") return source;
  if (status === "submitted") return source.filter(claim => !["draft", "returned"].includes(claim.status));
  if (status === "completed") return source.filter(claim => ["completed", "paid"].includes(claim.status));
  if (status === "pending") return source.filter(claim => claim.canApprove);
  return source.filter(claim => claim.status === status);
}

function parseCsv(csv) {
  const rows = []; let row = [], cell = "", quoted = false;
  for (let index = 0; index < csv.length; index++) {
    const char = csv[index];
    if (char === '"') {
      if (quoted && csv[index + 1] === '"') { cell += '"'; index++; }
      else quoted = !quoted;
    } else if (char === "," && !quoted) { row.push(cell); cell = ""; }
    else if (char === "\n" && !quoted) { row.push(cell.replace(/\r$/, "")); rows.push(row); row = []; cell = ""; }
    else cell += char;
  }
  if (row.length || cell) { row.push(cell.replace(/\r$/, "")); rows.push(row); }
  return rows;
}

async function fixture(width) {
  const context = await browser.newContext({ viewport: { width, height: width < 768 ? 844 : 960 }, acceptDownloads: true });
  await context.addInitScript(data => sessionStorage.setItem("mj_program_login_session", JSON.stringify(data)), session);
  if (assetBase) await context.route("**/maijie-expense/**", async route => {
    const url = new URL(route.request().url());
    await route.fulfill({ response: await route.fetch({ url: assetBase + url.pathname + url.search }) });
  });
  await context.route("**/api/**", async route => {
    const request = route.request(), url = new URL(request.url()), path = url.pathname;
    if (request.method() !== "GET") writes.push({ path, method: request.method() });
    let data = { ok: true, items: [], data: [], total: 0, count: 0, page: 1, pages: 1 };
    if (["/api/auth/session/validate", "/api/maijie-expense/session/"].includes(path)) data = { ok: true, ...session };
    if (path.endsWith("/directory")) data = { ok: true, employees: [{ userId: session.userId, name: session.name, departments: [department] }], departments: [department], orgRevision: 1 };
    if (path.endsWith("/expense-categories")) data = { ok: true, data: EXPENSE_CATEGORY_DEFINITIONS, revision: 1 };
    if (path.endsWith("/invoice-titles")) data = { ok: true, data: INVOICE_TITLES, revision: 1 };
    if (path.endsWith("/reports/claims")) data = { ok: true, items: claims, allowedScopes: ["personal", "department", "company"] };
    else if (["/api/maijie-expense/claims", "/api/maijie-expense/cc", "/api/maijie-expense/approvals"].includes(path)) {
      const items = selectedClaims(path.endsWith("/approvals") ? approvalClaims : claims, url.searchParams.get("status"));
      data = { ...data, items, count: items.length, pendingCount: 3, canView: true, unreadCount: 0,
        filterOptions: { nodes: stages.map(([, label]) => label), departments: [department.name] } };
    } else if (/\/claims\/\d+$/.test(path)) data = { ok: true, item: [...claims, ...approvalClaims].find(claim => claim.recordId === Number(path.split("/").at(-1))) };
    await route.fulfill({ json: data });
  });
  const page = await context.newPage();
  page.on("pageerror", error => errors.push(error.message));
  await page.goto(origin + entry);
  await page.getByRole("button", { name: "确认申请信息，开始上传", exact: true }).waitFor();
  await page.waitForFunction(() => !document.querySelector('[aria-label="费用承担人"]')?.disabled);
  const navigate = async name => {
    if (width < 768) await page.getByRole("button", { name: "打开导航菜单", exact: true }).click();
    await page.getByRole("navigation", { name: "主导航", exact: true }).getByRole("button", { name: new RegExp(`^${name}`) }).filter({ visible: true }).click();
  };
  return { context, page, navigate };
}

async function select(page, name, label) {
  await page.getByRole("button", { name, exact: true }).click();
  await page.getByRole("option", { name: label, exact: true }).click();
}

async function rowValues(table, column, badge = false) {
  return table.locator("tbody tr").evaluateAll((rows, { column, badge }) => rows.filter(row => row.querySelector("td")?.colSpan === 1)
    .map(row => (badge ? row.cells[column].querySelector(":scope > span") : row.cells[column]).innerText.trim()), { column, badge });
}

async function assertRows(table, column, expected, badge = false) {
  const deadline = Date.now() + 5000;
  let actual;
  do {
    actual = await rowValues(table, column, badge);
    if (JSON.stringify(actual) === JSON.stringify(expected)) return;
    await new Promise(resolve => setTimeout(resolve, 30));
  } while (Date.now() < deadline);
  assert.deepEqual(actual, expected);
}

async function assertExport(page, button, expectedColumn, expectedLabel) {
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: button, exact: true }).click();
  const rows = parseCsv(await readFile(await (await download).path(), "utf8"));
  assert.equal(rows.length, 2, "export must contain exactly the selected record");
  assert.equal(rows[1][expectedColumn], expectedLabel);
  assert.ok(!rows[1].includes(returnNote), "return reason must not replace the exported status");
}

try {
  if (artifacts) await mkdir(artifacts, { recursive: true });
  for (const width of [1440, 1024]) {
    const { context, page, navigate } = await fixture(width);
    await navigate("查询报表");
    for (const [tab, column, exportButton] of [["发票抵扣台账", 3, "导出 CSV"], ["费用台账", 4, "导出筛选数据"]]) {
      await page.getByRole("button", { name: tab, exact: true }).click();
      const table = page.getByRole("table", { name: tab, exact: true });
      for (const [, label] of stages) {
        await select(page, "筛选状态", label);
        await assertRows(table, column, [label]);
        if (width === 1440) await assertExport(page, exportButton, column, label);
        if (label === "已退回" && artifacts) await page.screenshot({ path: resolve(artifacts, `${tab}-${width}-returned.png`) });
      }
      await select(page, "筛选状态", "全部状态");
      await assertRows(table, column, stages.map(([, label]) => label));
    }
    for (const nav of ["我的单据", "抄送给我"]) {
      await navigate(nav);
      const table = page.getByRole("table").first();
      for (const [label, count] of [["已提交", 5], ["已完成", 2], ["已退回", 1], ["待提交", 1]]) {
        await select(page, "筛选状态", label);
        await assertRows(table, 6, Array(count).fill(label), true);
      }
      await select(page, "筛选状态", "已退回");
      await table.getByRole("button", { name: "打开ISOLATED-returned详情", exact: true }).click();
      await page.getByRole("heading", { name: "待修改项", exact: true }).waitFor();
      assert.ok(await page.getByText(returnNote, { exact: true }).isVisible(), "return reason stays in the detail");
      await page.getByRole("button", { name: "关闭详情", exact: true }).click();
    }
    await navigate("待我审批");
    const table = page.getByRole("table", { name: "审批任务", exact: true });
    for (const [label, count] of [["待处理", 3], ["已退回", 1], ["已完成", 2]]) {
      await select(page, "筛选审批状态", label);
      await assertRows(table, 6, Array(count).fill(label), true);
    }
    await select(page, "筛选审批状态", "全部状态");
    await assertRows(table, 6, ["待处理", "待处理", "待处理", "已退回", "已完成", "已完成", "等待他人", "已处理·等待他人"], true);
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), "page width must remain contained");
    console.log(`PASS ${width}px: seven report statuses, grouped documents/CC, approval eligibility and return details${width === 1440 ? ", fourteen filtered CSV exports" : ""}.`);
    await context.close();
  }
  {
    const { context, page, navigate } = await fixture(390);
    await navigate("查询报表");
    await page.getByRole("button", { name: "发票抵扣台账", exact: true }).click();
    await select(page, "筛选状态", "已退回");
    await assertRows(page.getByRole("table", { name: "发票抵扣台账", exact: true }), 3, [claims[4].nodeHint]);
    await page.getByRole("button", { name: "费用台账", exact: true }).click();
    await select(page, "筛选状态", "已完成");
    await assertRows(page.getByRole("table", { name: "费用台账", exact: true }), 4, ["已报销"]);
    await navigate("我的单据");
    await select(page, "筛选状态", "已退回");
    await assertRows(page.getByRole("table").first(), 6, ["退回待修改"], true);
    await navigate("待我审批");
    await select(page, "筛选审批状态", "待处理");
    await assertRows(page.getByRole("table", { name: "审批任务", exact: true }), 6, ["待审批", "待审核", "待付款确认"], true);
    if (artifacts) await page.screenshot({ path: resolve(artifacts, "mobile-preserved.png") });
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    console.log("PASS 390px: existing mobile text, navigation and layout preserved.");
    await context.close();
  }
  assert.deepEqual(errors, []);
  assert.deepEqual(writes, []);
  console.log("All APIs mocked; no production records read or written. No browser runtime errors.");
} finally { await browser.close(); }
