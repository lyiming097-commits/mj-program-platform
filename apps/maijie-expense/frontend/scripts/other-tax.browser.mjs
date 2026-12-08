import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { mkdir } from 'node:fs/promises';
import { EXPENSE_CATEGORY_DEFINITIONS, INVOICE_TITLES } from '../src/data/expenseSeed.js';
import { BRIDGE_TOLL, ROAD_WATER, AIR } from '../src/utils/otherInvoiceTax.js';

const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT_MODULE || 'playwright');
const origin = process.env.EXPENSE_TEST_ORIGIN || 'http://127.0.0.1:22878';
const artifacts = process.env.EXPENSE_TEST_ARTIFACT_DIR;
if (artifacts) await mkdir(artifacts, { recursive: true });

const rail = '铁路电子客票';
const vat = '增值税专用发票';
const company = INVOICE_TITLES[0];
const department = { deptId: 'tax-test', name: '隔离验证部门' };

const cases = [
  { category: '火车', type: rail, gross: 109, tax: 9, net: 100, basis: true },
  { category: '飞机', type: AIR, gross: 470, tax: 34.68, net: 435.32, basis: true,
    evidence: { airTaxableNet: '385.32', airNonTaxable: '50', rate: '9', airElectronicConfirmed: true, domesticBusinessConfirmed: true } },
  { category: '长途汽车', type: ROAD_WATER, gross: 103, evidence: { namedPassengerConfirmed: true, domesticBusinessConfirmed: true }, deductionCheck: true },
  { category: '过路费', type: BRIDGE_TOLL, gross: 105, evidence: { bridgeTollConfirmed: true }, deductionCheck: true },
  { category: '办公用品', type: vat, gross: 106, tax: 6, net: 100, evidence: { rate: '6', rateSource: 'printed' } },
  { category: '住宿', type: rail, gross: 109 },
];

const browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH,
  args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'] });
let page;
try {
  for (const width of [1440, 1024]) {
    for (const [index, fixture] of cases.entries()) {
      const { category, type, gross, tax, net, basis, evidence, deductionCheck } = fixture;
      const version = width === 1024 && type === BRIDGE_TOLL ? 3 : 4;
      const session = { sessionId: 'isolated-tax-rules', userId: 'tax-test', name: '隔离核算员',
        canUseSystemAdmin: true, canManageApp: true, invoiceTaxRulesVersion: version, expenseCashSubjectVersion: 1,
        expenseDateRangeVersion: 1, expenseRecipientsVersion: 1, expenseCategoryAmountVersion: 1, expenseCategoryEditVersion: 1 };
      const item = { id: '1', stableId: 'tax-row', category, calculationCategory: category, expenseAttribution: 'department',
        description: '隔离核算规则', date: '2026-11-18', invoiceDate: '2026-11-18', invoiceNo: 'TAX-SCOPE',
        invoiceType: type, requiresInvoice: true, invoiceAmount: gross, amount: gross, taxAmount: '', amountWithoutTax: '',
        buyerName: company.name, cashSubject: 'cash', receiptFiles: [], supplementFiles: [], routeFiles: [],
        invoiceTaxMeta: { travelDate: '2026-11-18', ...(evidence ? { otherTax: { invoiceType: type, ...evidence } } : {}) } };
      const draft = { id: 'tax-scope', claimNumber: 'TAX-SCOPE', recordId: 922, revision: 1, status: 'draft', canEdit: true,
        reason: '隔离核算规则验证', company: company.name, companyId: String(company.id), applicant: session.name,
        applicantId: session.userId, bearer: session.name, bearerDepartment: department.name,
        department: department.name, departmentId: department.deptId, date: '2026-11-18', cashSubject: 'cash',
        expenseStartDate: '2026-11-18', expenseEndDate: '2026-11-18', travelDays: 1,
        recipients: [{ id: session.userId, name: session.name }], matterGroups: [], items: [item] };
      let savedPayload;
      const context = await browser.newContext({ viewport: { width, height: 920 }, locale: 'zh-CN' });
      await context.addInitScript(value => sessionStorage.setItem('mj_program_login_session', JSON.stringify(value)), session);
      await context.route('**/api/**', async route => {
        const request = route.request();
        const path = new URL(request.url()).pathname;
        let data = { ok: true, items: [], data: [], count: 0, total: 0 };
        if (path.includes('/session')) data = { ok: true, ...session };
        else if (path.endsWith('/directory')) data = { ok: true, departments: [department], employees: [{ userId: session.userId, name: session.name, departments: [department] }], orgRevision: 1 };
        else if (path.endsWith('/expense-categories')) data = { ok: true, data: EXPENSE_CATEGORY_DEFINITIONS, expenseCategoryCatalogVersion: 1 };
        else if (path.endsWith('/invoice-titles')) data = { ok: true, data: INVOICE_TITLES };
        else if (path.endsWith('/claims/922')) data = { ok: true, item: draft };
        else if (path.endsWith('/claims')) data = { ok: true, items: [draft], count: 1 };
        else if (path.endsWith('/claims/save')) {
          savedPayload = JSON.parse(request.postData().match(/name="payload"\r\n\r\n([^\r\n]+)\r\n/)[1]);
          return route.fulfill({ status: 500, json: { error: '隔离测试保留编辑状态' } });
        } else assert.ok(['HEAD', 'GET'].includes(request.method()), 'unexpected business write: ' + path);
        await route.fulfill({ json: data });
      });
      page = await context.newPage();
      const errors = [];
      page.on('pageerror', error => errors.push(error.message));
      page.setDefaultTimeout(12000);
      await page.goto(origin + '/maijie-expense/documents/');
      await page.getByRole('button', { name: '打开TAX-SCOPE详情', exact: true }).click();
      await page.getByRole('button', { name: '编辑第1条费用', exact: true }).click();
      const detail = page.getByRole('dialog', { name: '费用明细详情', exact: true });
      const amount = detail.getByLabel(/^发票税额/), untaxed = detail.getByLabel(/^发票不含税金额/);
      await amount.waitFor();
      assert.equal(await amount.inputValue(), String(tax ?? ''));
      assert.equal(await untaxed.inputValue(), String(net ?? ''));
      assert.equal(await detail.getByRole('region', { name: '税额计算依据', exact: true }).count(), Number(Boolean(basis)));
      assert.equal(await detail.getByRole('region', { name: '抵扣核对', exact: true }).count(), Number(Boolean(deductionCheck)));
      assert.equal(await detail.getByRole('button', { name: '票面税率／征收率', exact: true }).count(), Number(type === vat));
      if (artifacts && width === 1440) await detail.screenshot({ path: artifacts + '/tax-' + index + '.png' });
      await detail.getByRole('button', { name: '关闭费用明细详情', exact: true }).click();
      await detail.waitFor({ state: 'detached' });
      const save = page.getByRole('button', { name: '保存草稿', exact: true });
      if (version === 3) {
        const notice = page.getByText(/新版规则保留票面金额/).waitFor();
        await save.click();
        await notice;
        assert.equal(savedPayload, undefined);
      } else {
        const response = page.waitForResponse(res => new URL(res.url()).pathname.endsWith('/claims/save'));
        await save.click();
        await response;
        assert.ok(savedPayload);
        assert.equal(String(savedPayload.items[0].taxAmount ?? ''), String(tax ?? ''));
        assert.equal(String(savedPayload.items[0].amountWithoutTax ?? ''), String(net ?? ''));
      }
      assert.deepEqual(errors, []);
      await context.close();
      console.log('PASS ' + width + ' ' + category + ' ' + type + ' backend v' + version);
    }
  }
} catch (error) {
  if (artifacts && page && !page.isClosed()) await page.screenshot({ path: artifacts + '/failure.png' });
  throw error;
} finally {
  await browser.close();
}
