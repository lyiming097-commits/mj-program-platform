import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { mkdir } from 'node:fs/promises';
import { EXPENSE_CATEGORY_DEFINITIONS, INVOICE_TITLES } from '../src/data/expenseSeed.js';
import { evaluateInvoiceDeduction } from '../src/utils/invoiceTax.js';

const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT_MODULE || 'playwright');
const origin = process.env.EXPENSE_TEST_ORIGIN || 'http://127.0.0.1:22002';
const artifacts = process.env.EXPENSE_TEST_ARTIFACT_DIR;
if (artifacts) await mkdir(artifacts, { recursive: true });
const company = INVOICE_TITLES[0].name;
const session = { sessionId: 'unified-items-test', userId: 'unified-user', name: '隔离验证员', canUseSystemAdmin: true, canManageApp: true,
  expenseDateRangeVersion: 1, expenseRecipientsVersion: 1, expenseAttributionVersion: 1, invoiceTaxRulesVersion: 3, expenseMatterGroupsVersion: 1, expenseAccountingSubjectVersion: 2, expenseCashSubjectVersion: 1, expenseAccountingDepartmentVersion: 1 };
const department = { deptId: 'unified-dept', name: '隔离验证部门 / 华东业务中心 / 客户技术服务支持组', managerUserIds: [session.userId] };
const otherDepartment = { deptId: 'other-dept', name: '研发部', pinyin: 'yanfabu', pinyinInitials: 'yfb', managerUserIds: ['other-manager'] };
const afterSales = { deptId: 'after-sales', name: '售后部', managerUserIds: ['after-manager'] };
const employees = [{ userId: session.userId, name: session.name, departments: [department] },
  { userId: 'other-manager', name: '研发主管', departments: [otherDepartment] }, { userId: 'after-manager', name: '售后主管', departments: [afterSales] }];
const editedDescription = '行内修改后完整保留的费用说明\n第二行：客户现场支持与交通费用';
const fallbackSizing = process.env.EXPENSE_TEST_FALLBACK_SIZING === '1';
const makeItem = (id, extra) => {
  const item = { id, stableId: id, category: '办公费', description: `费用-${id}`, date: '2026-11-18', invoiceDate: '2026-11-20',
    amount: 53, invoiceAmount: 106, amountWithoutTax: 100, taxAmount: 6, invoiceNo: '12345678901234567890', invoiceType: '增值税专用发票',
    requiresInvoice: true, buyerName: company, expenseAttribution: 'department', receiptFiles: [], routeFiles: [], supplementFiles: [],
    recognitionStatus: 'recognized', ...extra };
  const tax = evaluateInvoiceDeduction(item, { company });
  return { ...item, deductibleTax: tax.deductibleTax, deductionStatus: tax.status, deductionStatusCode: tax.statusCode, deductionReason: tax.reason };
};
const items = [
  makeItem('1', { description: '客户现场技术服务与出差交通费用，含往返交通及项目沟通说明，需要保留完整内容供详细核对。'.repeat(3), matterGroupId: 'trip-1', receiptFiles: [{ id: 999, name: '隔离原件.png', type: 'image/png', url: '/api/maijie-expense/attachments/999/download' }] }),
  makeItem('2', { expenseAttribution: 'project', projectName: '隔离项目完整名称 / 华东客户现场服务及设备安装项目', projectId: 'project-1', date: '2026-11-16', invoiceAmount: '', taxAmount: null, amountWithoutTax: null, invoiceNo: '', recognitionStatus: 'partial' }),
  makeItem('3', { date: '', invoiceAmount: 0, taxAmount: 0, amountWithoutTax: 0 }),
  makeItem('4', { category: '自驾油费补贴', requiresInvoice: false, invoiceType: '', invoiceNo: '', invoiceAmount: 0, date: '2026-11-17' }),
];
const base = { id: 'unified-claim', recordId: 991, revision: 1, updatedAt: '2026-11-18T00:00:00Z', claimNumber: 'UNIFIED-TEST',
  reason: '申请与审批费用明细一致性验证', company, companyId: String(INVOICE_TITLES[0].id), applicant: session.name, applicantId: session.userId,
  bearer: session.name, bearerId: session.userId, department: department.name, bearerDepartment: department.name, bearerDepartmentId: department.deptId,
  recipient: session.name, recipientId: session.userId, expenseStartDate: '2026-11-16', expenseEndDate: '2026-11-18', travelDays: 3,
  date: '2026-11-18', amount: 212, items, matterGroups: [{ id: 'trip-1', name: '客户现场支持（第二阶段）', color: 'blue' }],
  currentNode: '财务初审', currentNodeId: 'finance-first', submissionRound: 1, comments: [], timeline: [] };

const errors = [];
const browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH,
  args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'] });
let currentPage;
try {
  for (const width of [1440, 1024, 390]) {
    let approval = false, failSave = true, financeSupport = true, allowApproval = true, paymentStage = false, paymentProofRequired = false;
    const writes = [];
    let stored = structuredClone(base);
    stored.items = stored.items.slice(0, 2).map(item => ({ ...item, date: '2026-11-18', invoiceAmount: 106,
      amountWithoutTax: 100, taxAmount: 6, reviewItemVersion: 'v1', review: { reviewed: false, version: 0 } }));
    const claim = () => ({ ...stored, status: paymentStage ? 'payment' : approval ? 'finance' : 'draft', canEdit: !approval, canApprove: approval && allowApproval,
      approvalItemEditSupported: true, expenseAccountingDepartmentVersion: 1, approvalFinanceEditVersion: financeSupport ? 1 : 0, approvalItemMatterGroupCreateSupported: true,
      itemReviewSupported: true, itemReviewBatchSupported: true,
      ...(paymentStage ? { currentNode: '付款确认', currentNodeId: 'payment', paymentProofRequired,
        timeline: [{ id: 'payment', label: '付款确认', owner: '李璟、杨伟华', mode: '会签', type: 'approval', state: 'current' }] } : {}) });
    const context = await browser.newContext({ locale: 'zh-CN', viewport: { width, height: width === 390 ? 844 : 960 } });
    await context.addInitScript(value => sessionStorage.setItem('mj_program_login_session', JSON.stringify(value)), session);
    await context.route('**/api/**', async route => {
      const request = route.request(), path = new URL(request.url()).pathname;
      if (!['GET', 'HEAD'].includes(request.method()) && !path.includes('/session')) {
        assert.ok(path === '/api/maijie-expense/claims/save' || /items\/[^/]+\/amend$/.test(path), path);
        const form = await new Response(request.postDataBuffer(), { headers: { 'content-type': request.headers()['content-type'] } }).formData();
        const payload = JSON.parse(form.get('payload')); writes.push(payload);
        if (failSave || !approval) return route.fulfill({ status: 500, json: { error: '隔离模拟保存失败，请重试' } });
        const updated = payload.items[0];
        stored.items = stored.items.map(item => item.id === updated.id ? { ...updated, reviewItemVersion: 'v' + (stored.revision + 1) } : item);
        stored.revision++;
        return route.fulfill({ json: { ok: true, item: claim() } });
      }
      let data = { ok: true, items: [], data: [], count: 0, total: 0, unreadCount: 0 };
      if (path.includes('/session')) data = { ok: true, ...session };
      else if (path.endsWith('/directory')) data = { ok: true, employees, departments: [department, otherDepartment, afterSales], orgRevision: 1 };
      else if (path === '/api/crm/opportunities') data = { items: [{ id: 'inline-project', name: '行内选择项目' }], total: 1, hasNext: false };
      else if (path.endsWith('/expense-categories')) data = { ok: true, data: EXPENSE_CATEGORY_DEFINITIONS, revision: 1 };
      else if (path.endsWith('/invoice-titles')) data = { ok: true, data: INVOICE_TITLES, revision: 1 };
      else if (['/api/maijie-expense/claims', '/api/maijie-expense/approvals'].includes(path)) data = { ok: true, items: [claim()], count: 1 };
      else if (path.endsWith('/claims/991')) data = { ok: true, item: claim() };
      await route.fulfill({ json: data });
    });
    const page = await context.newPage(); currentPage = page;
    page.setDefaultTimeout(20000); page.on('pageerror', error => errors.push(error.message));
    page.on('console', msg => { if (msg.type() === 'warning' && msg.text().includes('was accessed during render')) errors.push(msg.text()); });
    page.on('dialog', dialog => dialog.accept());
    await page.goto(origin + '/maijie-expense/documents/');
    await page.getByRole('button', { name: '打开UNIFIED-TEST详情', exact: true }).click();
    const table = page.getByRole('table', { name: '费用明细列表', exact: true });
    await table.waitFor();
    if (width >= 768) {
      const basic = page.getByRole('region', { name: '报销基础信息', exact: true });
      assert.equal(await basic.getByRole('combobox', { name: '承担部门', exact: true }).count(), 0);
      assert.equal(await basic.getByRole('button', { name: '费用承担人', exact: true }).count(), 0);
      const cashSubject = basic.getByRole('button', { name: '现金科目', exact: true });
      const beforeSubmit = writes.length;
      await page.getByRole('button', { name: '提交审批', exact: true }).click();
      assert.equal(await cashSubject.getAttribute('aria-invalid'), 'true');
      assert.match(await basic.locator('#expense-cash-subject-hint').innerText(), /请选择现金科目/);
      assert.equal(writes.length, beforeSubmit, 'missing cash subject blocks submission');
      await cashSubject.click();
      assert.deepEqual(await page.getByRole('listbox', { name: '现金科目', exact: true }).getByRole('option').allTextContents().then(values => values.map(value => value.trim())), ['现金', 'CMB']);
      await page.getByRole('option', { name: '现金', exact: true }).click();
      assert.equal(await cashSubject.getAttribute('aria-invalid'), null);
      await cashSubject.click();
      await page.getByRole('option', { name: 'CMB', exact: true }).click();
      if (artifacts) await basic.screenshot({ path: `${artifacts}/basic-info-${width}.png`, animations: 'disabled' });
      assert.deepEqual(await table.locator('thead tr').first().locator('th').allTextContents().then(values => values.map(value => value.replace('*', '').trim())),
        ['费用说明', '费用类型', '财务核算科目', '不含税价', '抵扣税额', '价税合计', '工程项目', '财务核算部门', '详情']);
      await page.getByRole('button', { name: '现金科目', exact: true }).waitFor();
      const row = table.locator('tbody tr').first();
      assert.equal(await row.getAttribute('data-matter-color'), null);
      await row.getByRole('combobox', { name: '第1条费用的财务核算部门', exact: true }).click();
      await page.getByRole('option', { name: '部门费用', exact: true }).click();
      await page.getByPlaceholder('搜索部门、ID、拼音或承担人', { exact: true }).fill('yfb');
      await page.getByRole('option', { name: /研发部 · 承担人：研发主管/ }).click();
      assert.equal(await row.getByRole('combobox', { name: '第1条费用的财务核算部门', exact: true }).inputValue(), '研发部 · 承担人：研发主管');
      assert.equal(await row.getByRole('button', { name: /清除.*财务核算部门/ }).count(), 0);
      assert.equal(await row.locator('.expense-department-picker .platform-picker-chevron').count(), 1);
      const description = row.getByRole('textbox', { name: '第1条费用的费用说明', exact: true });
      assert.equal(await description.evaluate(el => el.scrollHeight <= el.clientHeight + 1), true);
      await row.getByRole('combobox', { name: '第1条费用的工程项目', exact: true }).click();
      await page.getByRole('option', { name: /行内选择项目/ }).click();
      await description.fill(editedDescription);
      await row.getByRole('combobox', { name: '第1条费用的财务核算科目', exact: true }).click();
      await page.getByRole('option', { name: '差旅费', exact: true }).click();
      await page.getByRole('option', { name: '差旅费-跨区交通费', exact: true }).click();
      await row.getByRole('button', { name: '编辑第1条费用', exact: true }).click();
      const editor = page.getByRole('dialog', { name: '费用明细详情', exact: true });
      await editor.waitFor();
      assert.equal(await editor.getByRole('textbox', { name: '费用说明', exact: true }).inputValue(), editedDescription);
      assert.match(await editor.getByRole('combobox', { name: '工程项目', exact: true }).evaluate(el => el.value || el.textContent), /行内选择项目/);
      await editor.getByRole('combobox', { name: '财务核算部门', exact: true }).click();
      await page.getByRole('option', { name: '售后费用', exact: true }).click();
      await editor.getByRole('button', { name: '关闭费用明细详情', exact: true }).click();
      await editor.waitFor({ state: 'detached' });
      assert.equal(await row.getByRole('combobox', { name: '第1条费用的财务核算部门', exact: true }).inputValue(), '售后费用');
      assert.equal(await row.locator('.expense-department-picker > p').count(), 0);
      if (artifacts) await row.locator('.expense-accounting-department').screenshot({ path: `${artifacts}/department-inline-${width}.png`, animations: 'disabled' });
      await page.getByRole('button', { name: '保存草稿', exact: true }).click();
      await page.getByText('隔离模拟保存失败，请重试', { exact: true }).waitFor();
      assert.equal(writes.at(-1).bearerDepartmentId, department.deptId);
      assert.equal(writes.at(-1).bearerId, session.userId);
      assert.equal(writes.at(-1).department, department.name);
      assert.equal(writes.at(-1).cashSubject, 'mj-cmb');
      assert.ok(writes.at(-1).items.every(item => item.cashSubject === 'mj-cmb'));
      assert.match(await cashSubject.innerText(), /CMB/, 'failed save retains the cash subject');
      stored.items = stored.items.map(item => ({ ...item, cashSubject: 'mj-cmb' }));
      assert.equal(writes.at(-1).items[0].accountingSubject, '差旅费-跨区交通费');
      assert.equal(writes.at(-1).items[0].expenseAttribution, 'after_sales');
      assert.equal(writes.at(-1).items[0].accountingDepartment.id, 'after-sales');
      assert.equal(writes.at(-1).items[0].accountingDepartment.managerName, '售后主管');
      assert.equal(writes.at(-1).items[0].projectId, '');
      if (artifacts) await page.screenshot({ path: `${artifacts}/application-${width}.png`, animations: 'disabled' });
    } else {
      assert.equal(await table.locator('tbody tr').first().locator('td').count(), 7);
      assert.equal(await page.getByRole('button', { name: '现金科目', exact: true }).count(), 0);
      assert.equal(await page.getByRole('button', { name: '承担部门', exact: true }).count(), 1);
    }
    approval = true;
    stored.items[0].category = "交通费";
    stored.items[0].accountingSubject = "差旅费-本地交通费";
    await page.goto(origin + '/maijie-expense/approvals/');
    await page.getByRole('button', { name: '打开UNIFIED-TEST审批详情', exact: true }).click();
    const review = page.getByRole('table', { name: '费用与发票明细', exact: true }); await review.waitFor();
    if (width >= 768) {
      const facts = page.getByRole('form', { name: '编辑报销基本信息', exact: true });
      assert.equal(await facts.getByText('承担部门', { exact: true }).count(), 0);
      assert.equal(await facts.getByText('费用承担人', { exact: true }).count(), 0);
      assert.equal(await facts.getByText('CMB', { exact: true }).count(), 1);
      const row = review.locator('tbody tr').first();
      assert.equal(await row.getAttribute('data-matter-color'), null);
      await row.getByRole('combobox', { name: '第1条费用的财务核算部门', exact: true }).click();
      await page.getByRole('option', { name: '部门费用', exact: true }).click();
      await page.getByRole('option', { name: /研发部 · 承担人：研发主管/ }).click();
      assert.equal(await row.locator('td').count(), 11);
      const description = row.getByRole('textbox', { name: '第1条费用的费用说明', exact: true });
      await description.fill('审核修订');
      await row.getByRole('spinbutton', { name: '第1条费用的抵扣税额', exact: true }).fill('5');
      await row.getByRole('button', { name: '查看第1条费用详情', exact: true }).click();
      const editor = page.getByRole('dialog', { name: '费用明细详情', exact: true }); await editor.waitFor();
      await page.waitForTimeout(250);
      const box = await editor.locator(".platform-detail-drawer-panel").boundingBox(); assert.ok(Math.abs(box.width - width / 2) < 2, `half-width ${box.width}`);
      assert.equal(await editor.getByRole('textbox', { name: '费用说明', exact: true }).inputValue(), '审核修订');
      await editor.getByLabel('抵扣税额（元）', { exact: true }).fill('4');
      await editor.getByRole('button', { name: '保存修改', exact: true }).click();
      await editor.getByRole('alert').filter({ hasText: '隔离模拟保存失败' }).waitFor();
      const failed = writes.at(-1); assert.equal(failed.items[0].approvalAmounts.deductibleTax, 4);
      assert.equal(failed.items[0].accountingDepartment.id, 'other-dept');
      assert.equal(failed.items[0].accountingDepartment.managerName, '研发主管');
      assert.equal(failed.items[0].taxAmount, 6);
      failSave = false;
      await editor.getByRole('button', { name: '保存修改', exact: true }).click();
      await editor.waitFor({ state: 'detached' });
      assert.equal(writes.at(-1).operationKey, failed.operationKey);
      assert.equal(await description.inputValue(), '审核修订');
      assert.equal(await row.getByRole('spinbutton', { name: '第1条费用的抵扣税额', exact: true }).inputValue(), '4');
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), true);
      if (artifacts) await page.screenshot({ path: `${artifacts}/approval-${width}.png`, animations: 'disabled' });
      await row.getByRole('button', { name: '第1条费用的费用类型', exact: true }).click();
      await page.getByRole('option', { name: '办公费', exact: true }).click();
      assert.doesNotMatch(await row.getByRole('combobox', { name: '第1条费用的财务核算科目', exact: true }).evaluate(el => el.value || el.textContent), /差旅费-本地交通费/);
      await row.getByRole('button', { name: '第1条费用的费用类型', exact: true }).click();
      await page.getByRole('option', { name: '交通费', exact: true }).click();
      assert.match(await row.getByRole('combobox', { name: '第1条费用的财务核算科目', exact: true }).evaluate(el => el.value || el.textContent), /差旅费-本地交通费/);
      financeSupport = false;
      await page.reload();
      await page.getByRole('button', { name: '打开UNIFIED-TEST审批详情', exact: true }).click();
      await review.getByRole('spinbutton', { name: '第1条费用的抵扣税额', exact: true }).fill('3');
      await page.getByText('核算金额、科目或部门修改需发布配套后端后保存，当前修改已保留。', { exact: true }).waitFor();
      assert.equal(await page.getByRole('button', { name: '保存修改', exact: true }).isDisabled(), true);
      allowApproval = false;
      await page.reload();
      await page.getByRole('button', { name: '打开UNIFIED-TEST审批详情', exact: true }).click();
      await review.waitFor();
      assert.equal(await review.locator('textarea, input[type="number"]').count(), 0, 'read-only approvals have no edit controls');
      allowApproval = true; paymentStage = true;
      await page.reload();
      await page.getByRole('button', { name: '打开UNIFIED-TEST审批详情', exact: true }).click();
      await page.getByText('付款确认需两位指定人员全部会签，最后一位确认人填写付款信息并上传凭证。', { exact: true }).waitFor();
      assert.equal(await page.getByRole('group', { name: '确认实际付款', exact: true }).count(), 0);
      assert.match(await page.getByRole('region', { name: '单据状态流转', exact: true }).innerText(), /李璟、杨伟华/);
      paymentProofRequired = true;
      await page.reload();
      await page.getByRole('button', { name: '打开UNIFIED-TEST审批详情', exact: true }).click();
      await page.getByRole('group', { name: '确认实际付款', exact: true }).waitFor();
      if (artifacts) await page.screenshot({ path: artifacts + '/payment-' + width + '.png', animations: 'disabled' });


    } else {
      assert.equal(await review.locator('tbody tr').first().locator('td').count(), 8);
      assert.equal(await review.locator('textarea').count(), 0);
    }
    if (width >= 768) {
      await page.goto(origin + '/maijie-expense/');
      const basic = page.getByRole('region', { name: '报销基础信息', exact: true });
      await basic.getByRole('textbox', { name: /报销事由/ }).fill('现金科目必填验证');
      await basic.getByRole('button', { name: '公司抬头', exact: true }).click();
      await page.getByRole('option', { name: company, exact: true }).click();
      await basic.getByLabel('费用开始日期', { exact: false }).fill('2026-11-20');
      await basic.getByLabel('费用结束日期', { exact: false }).fill('2026-11-20');
      await basic.getByRole('button', { name: '确认申请信息，开始上传', exact: true }).click();
      assert.equal(await basic.getByRole('button', { name: '现金科目', exact: true }).getAttribute('aria-invalid'), 'true');
      assert.equal(await page.getByRole('region', { name: '票据上传与费用明细', exact: true }).isVisible(), false);
      await basic.getByRole('button', { name: '现金科目', exact: true }).click();
      await page.getByRole('option', { name: '现金', exact: true }).click();
      if (artifacts) await basic.screenshot({ path: `${artifacts}/new-basic-info-${width}.png`, animations: 'disabled' });
      await basic.getByRole('button', { name: '确认申请信息，开始上传', exact: true }).click();
      await page.getByRole('region', { name: '票据上传与费用明细', exact: true }).waitFor();
    }
    assert.deepEqual(errors, []);
    await context.close();
  }
  console.log('PASS: required cash/CMB selection, removed desktop bearer fields, preserved routing and mobile; 1440/1024 desktop finance columns, grouped subjects, project/department linking, shared detail edits, preserved failures/idempotent retry; 390 mobile tables; no runtime errors.');
} catch (error) {
  if (artifacts && currentPage && !currentPage.isClosed()) await currentPage.screenshot({ path: `${artifacts}/failure.png`, fullPage: true });
  console.error(errors); throw error;
} finally { await browser.close(); }
