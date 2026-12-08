import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { mkdir } from 'node:fs/promises';
import { EXPENSE_CATEGORY_DEFINITIONS, INVOICE_TITLES } from '../src/data/expenseSeed.js';

const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT_MODULE || 'playwright');
const origin = process.env.EXPENSE_TEST_ORIGIN || 'http://127.0.0.1:17914';
const artifacts = process.env.EXPENSE_TEST_ARTIFACT_DIR;
const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH, headless: true,
  args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'] });
const errors = [];
const own = { deptId: 'own', name: '隔离四组', managerUserIds: ['manager'] };
const other = { deptId: 'other', name: '隔离二组', managerUserId: 'manager' };
const self = { deptId: 'self', name: '本人主管组', managerUserIds: ['applicant'] };
const missing = { deptId: 'missing', name: '未设置主管组', managerUserIds: [] };
const productGroup = { deptId: 'product-group', name: '产品组', managerUserIds: [] };
const productDepartment = { deptId: 'product-department', name: '产品部', managerUserIds: ['manager'], children: [productGroup] };
const companyDepartment = { deptId: 'company', name: '杭州迈杰教育科技有限公司', managerUserIds: ['applicant'], children: [
  { deptId: 'center', name: '生产技术中心', children: [productDepartment] },
] };
const session = { userId: 'applicant', name: '隔离申报人', sessionId: 'bearer-fixture', canUseSystemAdmin: true,
  canManageApp: true, expenseDateRangeVersion: 1, invoiceTaxRulesVersion: 3, expenseAttributionVersion: 1 };

async function fixture(width, saved = false, mode = 'normal') {
  const context = await browser.newContext({ viewport: { width, height: 960 } });
  const identity = { ...session, expenseDateRangeVersion: mode === 'old' ? 0 : 1 };
  await context.addInitScript(value => sessionStorage.setItem('mj_program_login_session', JSON.stringify(value)), identity);
  const claim = { id: 'bearer-draft', recordId: 993, updatedAt: '2026-11-17T01:00:00Z', revision: 1,
    claimNumber: 'ISOLATED-BEARER', status: 'draft', canEdit: true, reason: '已保存分摊归属',
    company: INVOICE_TITLES[0].name, companyId: INVOICE_TITLES[0].id,
    applicant: session.name, applicantId: session.userId, department: own.name,
    bearer: '隔离申报人', bearerId: 'applicant', bearerDepartment: other.name, bearerDepartmentId: other.deptId,
    recipient: '隔离申报人', recipientId: 'applicant', travelDays: 1,
    items: mode === 'range' ? [{
      id: 'isolated-bearer-line', category: '自驾油费补贴', description: '隔离费用',
      date: '2026-11-17', amount: 4.5, requiresInvoice: false, receiptFiles: [],
      origin: '杭州', destination: '余杭', distance: 10,
    }] : [], ...(mode === 'range' ? { expenseStartDate: '2026-11-17', expenseEndDate: '2026-11-17' } : {}) };
  let payload;
  let releaseDirectory;
  const directoryGate = mode === 'delayed' ? new Promise(resolve => { releaseDirectory = resolve; }) : Promise.resolve();
  await context.route('**/api/**', async route => {
    const path = new URL(route.request().url()).pathname;
    let data = { ok: true, items: [], data: [], count: 0, total: 0, unreadCount: 0 };
    if (path.endsWith('/session/') || path.endsWith('/session/validate')) data = { ok: true, ...identity };
    if (path.endsWith('/directory')) {
      await directoryGate;
      const applicantDepartment = mode === 'missing' ? missing : mode === 'inherited' ? productGroup : own;
      data = { ok: true, orgRevision: 1, departments: [own, other, self, missing, companyDepartment], employees: [
        { userId: 'applicant', name: '隔离申报人', departments: [applicantDepartment] },
        { userId: 'manager', name: '隔离主管', departments: [other, own], pinyin: 'geliguan', pinyinInitials: 'glzg' },
      ] };
    }
    if (path.endsWith('/expense-categories')) data = { ok: true, data: EXPENSE_CATEGORY_DEFINITIONS, revision: 1 };
    if (path.endsWith('/invoice-titles')) data = { ok: true, data: INVOICE_TITLES, revision: 1 };
    if (path === '/api/maijie-expense/claims') data = { ok: true, items: saved ? [claim] : [], count: saved ? 1 : 0 };
    if (path.endsWith('/claims/993')) data = { ok: true, item: claim };
    if (path.endsWith('/claims/save')) {
      payload = JSON.parse(route.request().postData().match(/name="payload"\r?\n\r?\n([\s\S]*?)\r?\n--/)[1]);
      return route.fulfill({ status: 500, json: { error: '隔离保存测试' } });
    }
    await route.fulfill({ json: data });
  });
  const page = await context.newPage();
  page.setDefaultTimeout(15000);
  page.on('pageerror', error => errors.push(error.message));
  await page.goto(origin + (saved ? '/maijie-expense/documents/' : '/maijie-expense/'));
  if (saved) await page.getByRole('button', { name: '打开ISOLATED-BEARER详情', exact: true }).click();
  if (mode !== 'delayed') await waitForDirectory(page);
  return { page, context, payload: () => payload, releaseDirectory };
}

async function waitForDirectory(page) {
  await page.waitForFunction(() => document.querySelector('[aria-label="公司抬头"]')?.disabled === false);
}

async function assertDesktopFieldsHidden(page) {
  assert.equal(await page.getByRole('button', { name: '承担部门', exact: true }).count(), 0);
  assert.equal(await page.getByRole('button', { name: '费用承担人', exact: true }).count(), 0);
  assert.equal(await page.getByRole('button', { name: '收款人', exact: true }).count(), 1);
}

async function confirm(page) {
  await page.getByRole('textbox', { name: /报销事由/ }).fill('部门主管默认值验证');
  await page.getByLabel('费用开始日期', { exact: false }).fill('2026-11-16');
  await page.getByLabel('费用结束日期', { exact: false }).fill('2026-11-16');
  await page.getByRole('button', { name: '确认申请信息，开始上传', exact: true }).click();
}

try {
  for (const width of [1440, 1024]) {
    const { page, context, payload } = await fixture(width);
    await assertDesktopFieldsHidden(page);
    assert.equal(await page.getByRole('textbox', { name: '所在部门', exact: true }).inputValue(), own.name);
    if (artifacts) { await mkdir(artifacts, { recursive: true }); await page.screenshot({ path: `${artifacts}/defaults-${width}.png` }); }
    await confirm(page);
    assert.equal(await page.getByRole('textbox', { name: '出差天数', exact: true }).inputValue(), '1 天');
    await page.getByLabel('费用结束日期', { exact: false }).fill('2026-11-15');
    await page.getByRole('alert').getByText('费用结束日期不能早于开始日期。', { exact: true }).waitFor();
    assert.equal(await page.getByRole('textbox', { name: '出差天数', exact: true }).inputValue(), '待计算');
    await page.getByLabel('费用开始日期', { exact: false }).fill('2026-12-31');
    await page.getByLabel('费用结束日期', { exact: false }).fill('2027-01-02');
    assert.equal(await page.getByRole('textbox', { name: '出差天数', exact: true }).inputValue(), '3 天');
    await page.getByRole('button', { name: '保存草稿', exact: true }).click();
    await page.getByRole('alert').getByText('隔离保存测试', { exact: true }).waitFor();
    assert.equal(payload().expenseStartDate, '2026-12-31');
    assert.equal(payload().expenseEndDate, '2027-01-02');
    assert.equal(payload().travelDays, 3);
    assert.equal(payload().bearerId, 'manager');
    assert.equal(payload().bearerDepartmentId, 'own');
    assert.equal(payload().recipientId, 'applicant');
    await context.close();
    console.log(`PASS ${width}: hidden desktop fields, automatic department and manager, independent recipient and date controls.`);
  }
  for (const [mode, department, bearerId] of [
    ['inherited', productGroup, 'manager'],
    ['missing', missing, 'applicant'],
  ]) {
    const { page, context, payload } = await fixture(1440, false, mode);
    await assertDesktopFieldsHidden(page);
    await confirm(page);
    await page.getByRole('button', { name: '保存草稿', exact: true }).click();
    await page.getByRole('alert').getByText('隔离保存测试', { exact: true }).waitFor();
    assert.equal(payload().bearerId, bearerId);
    assert.equal(payload().bearerDepartmentId, department.deptId);
    assert.equal(payload().recipientId, 'applicant');
    await context.close();
    console.log(`PASS ${mode}: saved department and automatic bearer.`);
  }
  {
    const { page, context, payload } = await fixture(1440, true, 'range');
    await assertDesktopFieldsHidden(page);
    await page.getByRole('button', { name: '保存草稿', exact: true }).click();
    await page.getByRole('alert').getByText('隔离保存测试', { exact: true }).waitFor();
    assert.equal(payload().bearerId, 'applicant');
    assert.equal(payload().bearerDepartmentId, other.deptId);
    const submitted = page.waitForResponse(response => new URL(response.url()).searchParams.get('submit') === '1');
    await page.getByRole('button', { name: '提交审批', exact: true }).click();
    await submitted;
    assert.equal(payload().bearerId, 'applicant');
    assert.equal(payload().bearerDepartmentId, other.deptId);
    await context.close();
    console.log('PASS saved draft: reopening, saving and submitting preserve the stored bearer and department.');
  }
  {
    const { page, context, releaseDirectory } = await fixture(1440, false, 'delayed');
    await page.getByRole('textbox', { name: /报销事由/ }).fill('目录加载期间输入的内容');
    releaseDirectory();
    await waitForDirectory(page);
    assert.equal(await page.getByRole('textbox', { name: /报销事由/ }).inputValue(), '目录加载期间输入的内容');
    await assertDesktopFieldsHidden(page);
    await page.getByRole('button', { name: '我的单据', exact: true }).click();
    await page.getByRole('alertdialog', { name: '是否放弃修改', exact: true }).waitFor();
    await page.getByRole('button', { name: '继续编辑', exact: true }).click();
    await context.close();
    console.log('PASS delayed directory: defaults apply without losing typed content or dirty protection.');
  }
  {
    const { page, context } = await fixture(390);
    const bearer = page.getByRole('button', { name: '费用承担人', exact: true });
    assert.match(await bearer.innerText(), /隔离申报人/);
    await bearer.click();
    await page.getByRole('button', { name: '选择隔离主管（隔离二组）', exact: true }).click();
    assert.match(await page.getByRole('button', { name: '承担部门', exact: true }).innerText(), /隔离二组/);
    await context.close();
    console.log('PASS 390: existing mobile applicant default and person-to-department behavior preserved.');
  }
  {
    const { page, context, payload } = await fixture(1440, false, 'old');
    await confirm(page);
    await page.getByRole('button', { name: '保存草稿', exact: true }).click();
    await page.getByRole('alert').getByText(/费用日期范围正在预览/).waitFor();
    assert.equal(payload(), undefined, 'unsupported API must not silently discard dates');
    assert.equal(await page.getByLabel('费用开始日期', { exact: false }).inputValue(), '2026-11-16');
    await context.close(); console.log('PASS older backend: date changes remain on page and save is blocked.');
  }
  {
    const { page, context } = await fixture(1440, true, 'range');
    assert.equal(await page.getByLabel('费用开始日期', { exact: false }).inputValue(), '2026-11-17');
    assert.equal(await page.getByRole('textbox', { name: '出差天数', exact: true }).inputValue(), '1 天');
    await context.close(); console.log('PASS saved range: dates and calculated day count reopen correctly.');
  }
  assert.deepEqual(errors, []);
} finally { await browser.close(); }
