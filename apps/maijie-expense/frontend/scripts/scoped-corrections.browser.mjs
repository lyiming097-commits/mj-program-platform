import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { mkdir, writeFile } from 'node:fs/promises';
import { EXPENSE_CATEGORY_DEFINITIONS, INVOICE_TITLES } from '../src/data/expenseSeed.js';

const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT_MODULE || 'playwright');
const origin = process.env.EXPENSE_TEST_ORIGIN || 'http://127.0.0.1:22005';
assert.ok(/^http:\/\/127\.0\.0\.1:\d+$/.test(origin), 'Use a local preview/build with all APIs mocked');
const artifacts = process.env.EXPENSE_TEST_ARTIFACT_DIR;
if (artifacts) await mkdir(artifacts, { recursive: true });
const session = { sessionId: 'independent-fields-isolated', userId: 'tester', name: '隔离验证员', canUseSystemAdmin: true, canManageApp: true,
  expenseDateRangeVersion: 1, expenseRecipientsVersion: 1, expenseAccountingDepartmentVersion: 3, expenseCashSubjectVersion: 1,
  expenseAttributionVersion: 1, invoiceTaxRulesVersion: 4, expenseMatterGroupsVersion: 1, expenseAccountingSubjectVersion: 2,
  expenseItemFieldEditVersion: 2, expenseDraftValidationVersion: 2, expenseOwnershipEditVersion: 1, expenseCategoryEditVersion: 1, expenseCategoryAmountVersion: 1, expenseAccountingAmountsVersion: 1 };
const departments = [{ deptId: 'own', name: '业务部', managerUserIds: ['tester'] }, { deptId: 'other', name: '研发部', managerUserIds: ['other-person'], pinyin: 'yanfabu', pinyinInitials: 'yfb' }];
const employees = [{ userId: 'tester', name: session.name, departments: [departments[0]] }, { userId: 'other-person', name: '研发承担人', departments: [departments[1]] }];
const project = { id: 'p1', name: '配置工程项目', bearers: [{ id: 'tester', name: session.name }, { id: 'other-person', name: '研发承担人' }] };
const makeClaim = () => ({ id: 'bulk-claim', recordId: 991, revision: 1, updatedAt: 'v1', claimNumber: 'FIELDS-TEST',
  company: INVOICE_TITLES[0].name, companyId: String(INVOICE_TITLES[0].id), applicant: session.name, applicantId: session.userId,
  department: '业务部', departmentId: 'own', bearer: session.name, bearerId: session.userId, bearerDepartment: '业务部', bearerDepartmentId: 'own',
  recipients: [{ id: session.userId, name: session.name }], reason: '费用批量设置隔离验证', cashSubject: 'cash',
  expenseStartDate: '2026-11-24', expenseEndDate: '2026-11-24', travelDays: 1, date: '2026-11-24', amount: 246.9,
  currentNode: '财务初审', currentNodeId: 'finance', submissionRound: 1, comments: [], timeline: [], matterGroups: [{ id: 'group-old', name: '原事项', color: 'blue' }, { id: 'group-other', name: '已有事项', color: 'teal' }],
  approvalItemEditSupported: true, approvalItemDeleteSupported: true, approvalItemMatterGroupCreateSupported: true, approvalFinanceEditVersion: 1, expenseAccountingDepartmentVersion: 3,
  expenseItemFieldEditVersion: 2, expenseDraftValidationVersion: 2, expenseOwnershipEditVersion: 1, expenseCategoryEditVersion: 1, expenseCategoryAmountVersion: 1, invoiceTaxRulesVersion: 4,
  items: Array.from({ length: 17 }, (_, i) => ({ id: String(i + 1), stableId: 'line-' + (i + 1), category: '办公用品', calculationCategory: '办公用品',
    matterGroupId: 'group-old', description: '原费用说明 ' + (i + 1), date: '2026-11-24', requiresInvoice: false, amount: 123.45, invoiceAmount: 0,
    amountWithoutTax: 123.45, deductibleTax: 0, expenseAttribution: 'department', accountingDepartment: { id: 'own', name: '业务部', managerId: 'tester', managerName: session.name,
      bearers: [{ id: 'tester', name: session.name, amount: 10 }] },
    receiptFiles: [], routeFiles: [], supplementFiles: [{ id: 1000 + i, name: '原附件.png', type: 'image/png' }],
    reviewItemVersion: 'v1-' + i, review: { reviewed: true, version: 1 } })) });
const browser = await chromium.launch({ headless: true, args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'] });
const results = []; let lastPage;
try {
  for (const width of [1440, 1024]) {
    let stored = makeClaim(), mode = 'approval', fail = false;
    stored.approvalBasicEditVersion = 2;
    stored.expenseStartDate = '';
    stored.items[16] = { ...stored.items[16], requiresInvoice: true, amount: 106, invoiceAmount: 106,
      amountWithoutTax: 100, taxAmount: 6, deductibleTax: 6, accountingDepartment: null,
      invoiceType: '增值税专用发票', invoiceNo: 'ISOLATED-17', buyerName: stored.company,
      receiptFiles: [{ id: 17, name: '原发票.pdf', type: 'application/pdf' }] };
    const claim = () => ({ ...stored, status: mode === 'draft' ? 'draft' : 'finance', canEdit: mode === 'draft', canAmend: mode === 'approval', canApprove: mode === 'approval' });
    const writes = [], errors = [];
    const context = await browser.newContext({ viewport: { width, height: 960 }, locale: 'zh-CN', reducedMotion: 'reduce' });
    await context.routeWebSocket('**', socket => socket.send(JSON.stringify({ type: 'connected' })));
    await context.addInitScript(value => sessionStorage.setItem('mj_program_login_session', JSON.stringify(value)), session);
    await context.route('**/api/**', async route => {
      const request = route.request(), url = new URL(request.url()), path = url.pathname;
      let data = { ok: true, items: [], data: [], count: 0, total: 0 };
      if (!['GET', 'HEAD'].includes(request.method()) && !path.includes('/session')) {
        let body, form;
        if (path.endsWith('/basic/amend')) body = request.postDataJSON();
        else {
          form = await new Response(request.postDataBuffer(), { headers: { 'content-type': request.headers()['content-type'] } }).formData();
          body = JSON.parse(form.get('payload'));
        }
        writes.push({ path, body });
        if (fail) return route.fulfill({ status: 503, json: { error: '隔离保存失败，输入已保留' } });
        if (path.endsWith('/basic/amend')) {
          assert.deepEqual(body.basic, { note: '只修改备注' }); assert.equal(body.editField, 'note');
          stored = { ...stored, ...body.basic, revision: stored.revision + 1 };
        } else if (path.endsWith('/claims/save')) {
          assert.equal(url.searchParams.get('submit'), null, 'incomplete claims must not be submitted');
          assert.equal(body.recipients.length, 0); assert.equal(body.items[16].amount, 0);
          assert.equal(body.items[16].accountingSubject, '');
          stored = { ...stored, ...body, revision: stored.revision + 1 };
        } else {
          assert.match(path, /items\/17\/amend$/);
          const field = body.editField, raw = body.items[0], old = stored.items[16];
          assert.equal(body.revision, stored.revision); assert.equal(body.itemVersion, old.reviewItemVersion);
          const keys = { amount: 'amount', originalInvoiceAmount: 'invoiceAmount', amountWithoutTax: 'amountWithoutTax', deductibleTax: 'deductibleTax', net: 'amountWithoutTax', tax: 'deductibleTax', files: 'supplementFiles', accountingBearers: 'accountingDepartment', project: 'projectId' };
          assert.deepEqual(Object.keys(raw), [keys[field]]);
          const next = { ...old, reviewItemVersion: 'v' + (stored.revision + 1) };
          if (field === 'files') {
            const uploads = JSON.parse(form.get('attachments'));
            assert.equal(uploads.length, 1); assert.equal(uploads[0].kind, 'supplement');
            next.supplementFiles = [...raw.supplementFiles, { id: 9991, name: form.get(uploads[0].field).name, type: 'image/png' }];
          } else if (field === 'project') Object.assign(next, raw, { projectName: project.name, projectBearers: project.bearers });
          else if (['amountWithoutTax', 'deductibleTax', 'net', 'tax'].includes(field)) next.approvalAmounts = { ...old.approvalAmounts, ...raw };
          else Object.assign(next, raw);
          stored.items[16] = next; stored.revision++;
        }
        return route.fulfill({ json: { ok: true, item: claim() } });
      }
      if (path.includes('/session')) data = { ok: true, ...session };
      else if (path.endsWith('/directory')) data = { departments, employees, orgRevision: 1 };
      else if (path.endsWith('/expense-categories')) data = { data: EXPENSE_CATEGORY_DEFINITIONS, expenseCategoryCatalogVersion: 1 };
      else if (path.endsWith('/projects')) data = { items: [project], total: 1, hasNext: false };
      else if (path.endsWith('/invoice-titles')) data = { data: INVOICE_TITLES };
      else if (path.endsWith('/claims') || path.endsWith('/approvals') || path.endsWith('/claims/991')) data = { items: [claim()], item: claim(), count: 1, page: 1, pages: 1 };
      await route.fulfill({ json: data });
    });
    const page = await context.newPage(); lastPage = page; page.setDefaultTimeout(15000);
    page.on('pageerror', error => { errors.push(error.message); console.error(error.message); });
    page.on('dialog', dialog => dialog.accept());
    await page.goto(origin + '/maijie-expense/approvals/');
    await page.getByRole('button', { name: '打开FIELDS-TEST审批详情', exact: true }).click();
    for (const [label, value] of [['报销金额', '105'], ['发票金额', '107'], ['抵扣税额', '5']]) {
      await page.getByRole('button', { name: `修改第17条费用的${label}`, exact: true }).click();
      const dialog = page.getByRole('dialog', { name: `修改${label}`, exact: true });
      const input = dialog.getByRole('spinbutton', { name: label, exact: true });
      await input.fill(value);
      if (label === '报销金额') {
        fail = true;
        await dialog.getByRole('button', { name: '保存此项', exact: true }).click();
        await dialog.getByRole('alert').filter({ hasText: '隔离保存失败' }).waitFor();
        assert.equal(await input.inputValue(), value); fail = false;
      }
      await dialog.getByRole('button', { name: '保存此项', exact: true }).click();
      await dialog.waitFor({ state: 'hidden' });
      assert.equal(stored.items[16].accountingDepartment, null);
      results.push({ width, field: label, independent: true });
    }
    assert.equal(await page.getByRole('button', { name: '修改第17条费用的不含税价', exact: true }).count(), 0);
    assert.equal(writes[0].body.operationKey, writes[1].body.operationKey);
    await page.getByRole('button', { name: '修改备注说明', exact: true }).click();
    let dialog = page.getByRole('dialog', { name: '修改备注说明', exact: true });
    await dialog.getByRole('textbox', { name: '备注说明', exact: true }).fill('只修改备注');
    await dialog.getByRole('button', { name: '保存此项', exact: true }).click();
    await dialog.waitFor({ state: 'hidden' }); assert.equal(stored.expenseStartDate, '');
    results.push({ width, field: '备注', independent: true });
    await page.getByRole('button', { name: '查看第17条费用详情', exact: true }).click();
    dialog = page.getByRole('dialog', { name: '费用明细详情', exact: true });
    await dialog.getByRole('region', { name: '补充附件', exact: true }).locator('input[type="file"]').setInputFiles({
      name: 'proof.png', mimeType: 'image/png', buffer: Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a9WQAAAAASUVORK5CYII=', 'base64') });
    const saveFiles = dialog.getByRole('button', { name: '保存票证和附件', exact: true });
    await saveFiles.click(); await saveFiles.waitFor({ state: 'detached' });
    assert.equal(stored.items[16].receiptFiles[0].id, 17); assert.equal(stored.items[16].accountingDepartment, null);
    results.push({ width, field: '补充附件', independent: true });
    if (artifacts) await page.screenshot({ path: `${artifacts}/saved-files-${width}.png` });
    stored.items[16].description = ''; stored.items[16].date = ''; stored.items[16].amount = 0;
    await page.goto(origin + '/maijie-expense/approvals/');
    await page.getByRole('button', { name: '打开FIELDS-TEST审批详情', exact: true }).click();
    await page.getByRole('button', { name: '修改第17条费用的费用承担人', exact: true }).click();
    dialog = page.getByRole('dialog', { name: '修改费用承担人', exact: true });
    const dept = dialog.getByRole('combobox', { name: '选择承担部门', exact: true });
    if (await dept.count()) {
      if (await dept.getAttribute('aria-expanded') !== 'true') await dept.click();
      await page.getByRole('option', { name: /^业务部/ }).click();
    }
    const people = dialog.getByRole('combobox', { name: '选择费用承担人', exact: true });
    if (await people.count()) {
      if (await people.getAttribute('aria-expanded') !== 'true') await people.click();
      await page.getByRole('option', { name: /隔离验证员/ }).click();
      if (await page.getByRole('option', { name: /隔离验证员/ }).isVisible()) await page.keyboard.press('Escape');
    }
    await dialog.getByRole('spinbutton', { name: '隔离验证员的承担金额', exact: true }).waitFor();
    await dialog.getByRole('button', { name: '保存此项', exact: true }).click();
    await dialog.waitFor({ state: 'hidden' });
    assert.equal(stored.items[16].amount, 0); assert.equal(stored.items[16].description, '');
    results.push({ width, field: '费用承担人', independent: true });
    stored.items[16].expenseAttribution = 'project'; stored.items[16].projectId = ''; stored.items[16].projectBearers = [];
    await page.goto(origin + '/maijie-expense/approvals/');
    await page.getByRole('button', { name: '打开FIELDS-TEST审批详情', exact: true }).click();
    await page.getByRole('button', { name: '修改第17条费用的工程项目', exact: true }).click();
    dialog = page.getByRole('dialog', { name: '修改工程项目', exact: true });
    await dialog.getByRole('combobox', { name: '工程项目', exact: true }).click();
    await page.getByRole('option', { name: '配置工程项目', exact: true }).click();
    await dialog.getByRole('button', { name: '保存此项', exact: true }).click();
    await dialog.waitFor({ state: 'hidden' });
    assert.equal(stored.items[16].projectId, 'p1'); assert.equal(stored.items[16].date, ''); assert.equal(stored.items[16].amount, 0);
    results.push({ width, field: '工程项目', independent: true });
    mode = 'draft'; stored.recipients = []; stored.items[16].amount = 0; stored.items[16].accountingSubject = '';
    stored.items[16].approvalAmounts = { amountWithoutTax: 500, deductibleTax: 9 };
    await page.goto(origin + '/maijie-expense/documents/');
    await page.getByRole('button', { name: '打开FIELDS-TEST详情', exact: true }).click();
    const saved = page.waitForResponse(r => r.url().includes('/claims/save'));
    await page.getByRole('button', { name: '保存草稿', exact: true }).click(); await saved;
    await page.getByText('草稿已保存', { exact: true }).waitFor();
    const count = writes.length;
    await page.getByRole('button', { name: '提交审批', exact: true }).click();
    await page.getByRole('alert').filter({ hasText: /收款人|费用开始日期/ }).first().waitFor();
    assert.equal(writes.length, count, 'mandatory fields block submission');
    results.push({ width, field: '申报草稿及提交必填', savedIncompleteDraft: true, submitBlocked: true });
    if (artifacts) await page.screenshot({ path: `${artifacts}/draft-required-${width}.png` });
    if (width === 1440) {
      mode = 'approval'; stored.expenseItemFieldEditVersion = 1; stored.approvalBasicEditVersion = 1;
      await page.goto(origin + '/maijie-expense/approvals/');
      await page.getByRole('button', { name: '打开FIELDS-TEST审批详情', exact: true }).click();
      await page.getByRole('button', { name: '修改第17条费用的报销金额', exact: true }).click();
      dialog = page.getByRole('dialog', { name: '修改报销金额', exact: true });
      await dialog.getByRole('spinbutton', { name: '报销金额', exact: true }).fill('80');
      await dialog.getByText(/单项修改需发布配套后端后保存/).waitFor();
      assert.equal(await dialog.getByRole('button', { name: '保存此项', exact: true }).isDisabled(), true);
      await dialog.getByRole('button', { name: '不保存', exact: true }).click();
      await page.getByRole('button', { name: '查看第17条费用详情', exact: true }).click();
      dialog = page.getByRole('dialog', { name: '费用明细详情', exact: true });
      await dialog.getByRole('region', { name: '补充附件', exact: true }).locator('input[type="file"]').setInputFiles({
        name: 'old-backend-proof.png', mimeType: 'image/png', buffer: Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a9WQAAAAASUVORK5CYII=', 'base64') });
      await dialog.getByRole('alert').filter({ hasText: '单项修改需发布配套后端' }).waitFor();
      assert.equal(await dialog.getByRole('button', { name: '保存票证和附件', exact: true }).isDisabled(), true);
      assert.equal(writes.length, count);
      results.push({ width, oldBackendGuard: true, inputAndAttachmentRetained: true });
    }
    assert.deepEqual(errors, []); await context.close();
  }
  if (artifacts) await writeFile(`${artifacts}/results.json`, JSON.stringify(results, null, 2));
  console.log(JSON.stringify(results));
} catch (error) {
  if (artifacts && lastPage && !lastPage.isClosed()) { await lastPage.screenshot({ path: `${artifacts}/failure.png` }); await writeFile(`${artifacts}/failure.html`, await lastPage.content()); }
  throw error;
} finally { await browser.close(); }
