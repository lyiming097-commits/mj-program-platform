import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { mkdir } from 'node:fs/promises';
import { EXPENSE_CATEGORY_DEFINITIONS, INVOICE_TITLES } from '../src/data/expenseSeed.js';
const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT_MODULE || 'playwright');
const origin = process.env.EXPENSE_TEST_ORIGIN || 'http://127.0.0.1:22002';
const artifacts = process.env.EXPENSE_TEST_ARTIFACT_DIR;
if (artifacts) await mkdir(artifacts, { recursive: true });
const session = { sessionId: 'approval-amend-test', userId: 'reviewer', name: '隔离审核员', canUseSystemAdmin: true, canManageApp: true, invoiceTaxRulesVersion: 3 };
const company = INVOICE_TITLES[0].name;
const base = { id: 'amend-test', recordId: 992, claimNumber: 'AMEND-TEST', reason: '审批修改隔离验证', status: 'finance',
  company, applicant: '申请人', applicantId: 'applicant', department: '业务一组', bearer: '部门主管', bearerDepartment: '业务一组', recipient: '申请人',
  travelDays: 1, date: '2026-11-18', amount: 106, deductibleTax: 6, invoiceCount: 1, revision: 1, submissionRound: 1,
  currentNode: '财务初审', currentNodeId: 'finance-first', canApprove: true, approvalItemEditSupported: true, approvalItemMatterGroupCreateSupported: true,
  itemReviewSupported: true, itemReviewBatchSupported: true, comments: [],
  timeline: [{ id: 'finance-first', label: '财务初审', state: 'current', owner: session.name, type: 'approval' }],
  matterGroups: [{ id: 'trip-1', name: '浙江样本学院和杭州演示科技大学两地设备交付售后服务', color: 'blue' }, { id: 'trip-2', name: '上海出差', color: 'green' }],
  items: [{ id: '1', stableId: 'stable-1', matterGroupId: 'trip-1', expenseAttribution: 'department', category: '交通费',
    description: '原费用说明', date: '2026-11-18', invoiceDate: '2026-11-18', amount: 106, invoiceAmount: 106,
    amountWithoutTax: 100, taxAmount: 6, deductibleTax: 6, deductionStatusCode: 'deductible', deductionStatus: '可抵扣',
    invoiceType: '增值税专用发票', invoiceNo: 'AMEND-INVOICE-1', requiresInvoice: true, buyerName: company,
    invoiceTaxMeta: { taxSource: 'vat_rate_formula', netSource: 'vat_rate_formula', otherTax: { invoiceType: '增值税专用发票', rate: '6', rateSource: 'manual' } },
    receiptFiles: [{ id: 999, name: '原票.png', type: 'image/png', url: '/api/maijie-expense/attachments/999/download' }],
    supplementFiles: [], routeFiles: [], reviewItemVersion: 'version-1', review: { reviewed: true, version: 1, reviewer: session.name } }],
};
const browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH, args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'] });
const errors = [];
let currentPage;
try {
  for (const width of [1440, 1024, 390]) {
    let claim = structuredClone(base), mode = 'success', release, requests = [], ocrCalls = 0;
    const context = await browser.newContext({ locale: 'zh-CN', viewport: { width, height: 960 } });
    await context.addInitScript(value => sessionStorage.setItem('mj_program_login_session', JSON.stringify(value)), session);
    await context.route('**/api/**', async route => {
      const request = route.request(), path = new URL(request.url()).pathname;
      let data = { ok: true, items: [], count: 0, data: [], unreadCount: 0 };
      if (path.endsWith('/attachments/999/download')) return route.fulfill({ contentType: 'image/png', body: Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a9WQAAAAASUVORK5CYII=', 'base64') });
      if (path.includes('/session')) data = { ok: true, ...session };
      else if (path.endsWith('/expense-categories')) data = { ok: true, data: EXPENSE_CATEGORY_DEFINITIONS };
      else if (path.endsWith('/directory')) {
        const dept = { deptId: 'dept', name: '业务一组', managerUserIds: ['manager'] };
        data = { ok: true, departments: [dept], employees: [
          { userId: 'applicant', name: '申请人', departments: [dept] },
          { userId: 'manager', name: '部门主管', departments: [dept] },
          { userId: 'reviewer', name: session.name, departments: [] },
        ] };
      }
      else if (path === '/api/crm/opportunities') data = { items: [{ id: 'project-edit', name: '审核选定项目' }], total: 1 };
      else if (path.endsWith('/claims/992')) data = { ok: true, item: claim };
      else if (['/api/maijie-expense/claims', '/api/maijie-expense/approvals'].includes(path)) data = { ok: true, items: [claim], count: 1 };
      else if (path.endsWith('/amend')) {
        const form = await new Response(request.postDataBuffer(), { headers: { 'content-type': request.headers()['content-type'] } }).formData();
        const body = JSON.parse(form.get('payload')); requests.push(body);
        if (mode === 'hold') await new Promise(resolve => { release = resolve; });
        if (mode === 'conflict' || mode === 'hold' || mode === 'second-conflict' && body.items[0].id === '2') return route.fulfill({ status: 409, json: { ok: false, error: '费用已被其他人修改，本次未保存' } });
        const old = claim.items.find(item => item.id === body.items[0].id);
        assert.equal(body.revision, claim.revision);
        assert.equal(body.itemVersion, old.reviewItemVersion);
        const updatedItems = claim.items.map(item => item.id === old.id
          ? { ...body.items[0], review: { reviewed: false, version: 1 }, reviewItemVersion: `version-${claim.revision + 1}` } : item);
        claim = { ...claim, revision: claim.revision + 1, amount: updatedItems.reduce((total, item) => total + Number(item.amount), 0),
          matterGroups: body.newMatterGroup ? [...claim.matterGroups, body.newMatterGroup] : claim.matterGroups,
          items: updatedItems,
          comments: [{ role: '财务初审', submissionRound: 1, author: session.name, type: '修改费用', time: '2026-11-19T00:00:00Z',
            text: '修改第 1 条费用，已重新核算并恢复未阅', changes: { fields: [{ field: 'description', label: '费用说明', before: old.description, after: body.items[0].description }] } }] };
        data = { ok: true, item: claim };
      } else if (path.endsWith('/ocr/recognize')) {
        ocrCalls++;
        data = { ok: true, status: 'recognized', confidence: 100, fields: { invoiceNo: 'NEW-INVOICE', invoiceAmount: 212, buyerName: company,
          invoiceType: '增值税专用发票', invoiceTaxMeta: { otherTax: { invoiceType: '增值税专用发票', rate: '6', rateSource: 'printed' } } } };
      } else if (request.method() !== 'GET') throw new Error(`Unexpected write: ${path}`);
      await route.fulfill({ json: data });
    });
    const page = await context.newPage(); currentPage = page;
    page.on('pageerror', error => errors.push(error.message)); page.setDefaultTimeout(12000);
    async function open() {
      await page.goto(origin + '/maijie-expense/approvals/');
      await page.getByRole('button', { name: '打开AMEND-TEST审批详情', exact: true }).click();
      await page.getByRole('table', { name: '费用与发票明细', exact: true }).waitFor();
    }
    await open();
    if (width < 768) {
      assert.equal(await page.getByRole('button', { name: '查看第1条费用详情', exact: true }).count(), 0);
      assert.equal(await page.getByRole('table', { name: '费用与发票明细', exact: true }).locator('tbody tr').first().locator('td').count(), 8);
      await context.close(); continue;
    }
    const table = page.getByRole('table', { name: '费用与发票明细', exact: true });
    const row = table.locator('tbody tr').first();
    const editCategory = row.getByRole('button', { name: '第1条费用的费用类型', exact: true });
    const inlineAttribution = row.getByRole('combobox', { name: '费用归属', exact: true });
    const detailButton = page.getByRole('button', { name: '查看第1条费用详情', exact: true });
    await table.getByRole('columnheader', { name: '详情', exact: true }).waitFor();
    assert.equal(await detailButton.innerText(), '详情');
    await row.getByText('部门费用 · 业务一组 · 部门主管', { exact: true }).waitFor();
    const groupButton = row.getByRole('button', { name: '第1条费用的事项分组', exact: true });
    const fits = (control) => control.evaluate(button => {
      const label = button.querySelector('.expense-select-value');
      const rect = label.getBoundingClientRect();
      const border = button.getBoundingClientRect();
      return label.scrollHeight <= label.clientHeight + 1 && rect.top >= border.top && rect.bottom <= border.bottom + 1;
    });
    assert.equal(await fits(groupButton), true, 'long matter names wrap within the select');
    assert.equal(await fits(editCategory), true, 'category labels stay in the select');
    assert.equal(await editCategory.locator('.expense-select-value .expense-category-label > span:last-child')
      .evaluate(label => label.scrollWidth <= label.clientWidth + 1), true, 'short categories fit without clipping');
    async function createMatter(trigger, name) {
      await trigger.click();
      await page.getByRole('option', { name: '新建分组', exact: true }).click();
      const dialog = page.getByRole('dialog', { name: '创建事项分组', exact: true });
      await dialog.getByRole('textbox', { name: '事项名称', exact: true }).fill(name);
      await dialog.getByRole('button', { name: '创建事项', exact: true }).click();
      await dialog.waitFor({ state: 'detached' });
    }
    await createMatter(groupButton, '表格新建核验事项');
    assert.match(await groupButton.innerText(), /表格新建核验事项/);
    await editCategory.click();
    await page.getByRole('option', { name: '住宿费', exact: true }).click();
    await inlineAttribution.click();
    await page.getByRole('option', { name: '项目费用', exact: true }).click();
    await page.getByRole('option', { name: /审核选定项目/ }).click();
    await row.getByText('项目费用 · 审核选定项目', { exact: true }).waitFor();
    assert.equal(await row.getByRole('combobox', { name: '项目名称', exact: true }).count(), 0);
    await table.locator('tbody tr td').nth(3).click();
    assert.equal(await page.getByRole('dialog', { name: '费用明细详情', exact: true }).count(), 0);
    await page.getByRole('button', { name: '查看第1条费用详情', exact: true }).click();
    const editor = page.getByRole('dialog', { name: '费用明细详情', exact: true });
    await editor.waitFor();
    assert.ok(Math.abs((await editor.locator(".platform-detail-drawer-panel").boundingBox()).width - width / 2) <= 1, 'half-page editor');
    assert.equal(await editor.getByRole('button', { name: '删除费用', exact: true }).count(), 0);
    await editor.getByLabel('费用说明', { exact: false }).fill('审核后完整说明\n第二行');
    const editorGroup = editor.getByRole('button', { name: '事项分组', exact: true });
    assert.match(await editorGroup.innerText(), /表格新建核验事项/);
    await createMatter(editorGroup, '详情新建核验事项');
    assert.match(await editorGroup.innerText(), /详情新建核验事项/);
    assert.match(await editor.getByRole('button', { name: '费用类型', exact: true }).innerText(), /住宿费/);
    const detailAttribution = editor.getByRole('combobox', { name: '费用归属', exact: true });
    assert.equal(await detailAttribution.innerText(), '项目费用 · 审核选定项目');
    await detailAttribution.click();
    await page.getByRole('option', { name: /项目费用/ }).click();
    await editor.getByRole('combobox', { name: '项目名称', exact: true }).press('Escape');
    assert.equal(await detailAttribution.innerText(), '项目费用 · 审核选定项目');
    await editor.getByLabel('费用发生日期', { exact: false }).fill('2026-11-17');
    await editor.getByLabel('报销金额（元）', { exact: false }).fill('80');
    await editor.getByRole('button', { name: '返回明细', exact: true }).click();
    await editor.waitFor({ state: 'detached' });
    assert.equal(await row.getByRole('spinbutton', { name: '第1条费用的报销金额' }).inputValue(), '80');
    assert.equal(requests.length, 0);
    mode = 'hold';
    await page.getByRole('button', { name: '保存修改', exact: true }).click();
    while (!release) await page.waitForTimeout(20);
    assert.equal(await editCategory.isDisabled(), true);
    assert.equal(await detailButton.isDisabled(), true);
    release();
    await page.getByRole('alert').filter({ hasText: '费用已被其他人修改，本次未保存' }).waitFor();
    assert.equal(await row.getByRole('spinbutton', { name: '第1条费用的报销金额' }).inputValue(), '80');
    mode = 'success';
    await page.getByRole('button', { name: '保存修改', exact: true }).click();
    await page.getByText(/已保存 1 条费用修改/).waitFor();
    assert.equal(requests[0].operationKey, requests[1].operationKey, 'unchanged retry retains idempotency key');
    assert.equal(requests[1].revision, 1, 'never refresh revision to overwrite a conflict');
    assert.equal(requests[1].newMatterGroup.name, '详情新建核验事项');
    assert.equal(claim.items[0].matterGroupId, requests[1].newMatterGroup.id);
    assert.equal(claim.items[0].category, '住宿费');
    assert.deepEqual(claim.matterGroups.map(group => group.name), [...base.matterGroups.map(group => group.name), '详情新建核验事项']);
    assert.match(await groupButton.innerText(), /详情新建核验事项/);
    assert.equal(claim.items[0].projectId, 'project-edit');
    assert.equal(claim.items[0].date, '2026-11-17'); assert.equal(claim.amount, 80);
    await table.getByRole('button', { name: '标记第1条费用已阅', exact: true }).waitFor();
    await page.getByText('查看修改内容', { exact: true }).click();
    await page.getByText('原：原费用说明', { exact: true }).waitFor();
    if (artifacts) await page.screenshot({ path: `${artifacts}/approval-amended-${width}.png`, animations: 'disabled' });
    await page.getByRole('button', { name: '查看第1条费用详情', exact: true }).click();
    await editor.waitFor();
    await editor.getByLabel('费用说明', { exact: false }).fill('未保存内容');
    await page.keyboard.press('Escape');
    await editor.waitFor({ state: 'detached' });
    await page.getByRole('button', { name: '放弃费用修改', exact: true }).click();
    await page.getByRole('alertdialog', { name: '是否放弃修改', exact: true }).getByRole('button', { name: '继续编辑', exact: true }).click();
    assert.equal(await row.getByRole('textbox', { name: '第1条费用的费用说明', exact: true }).inputValue(), '未保存内容');
    await page.getByRole('button', { name: '放弃费用修改', exact: true }).click();
    await page.getByRole('alertdialog', { name: '是否放弃修改', exact: true }).getByRole('button', { name: '确认放弃', exact: true }).click();
    assert.equal(await row.getByRole('textbox', { name: '第1条费用的费用说明', exact: true }).inputValue(), '审核后完整说明\n第二行');
    await page.getByRole('button', { name: '查看第1条费用详情', exact: true }).click();
    await editor.getByRole('button', { name: '移除：原票.png', exact: true }).click();
    await page.getByRole('dialog', { name: '确认移除附件', exact: true }).getByRole('button', { name: '确认移除', exact: true }).click();
    assert.equal(await editor.getByLabel('发票号码', { exact: false }).inputValue(), '');
    assert.equal(await editor.getByLabel('发票价税合计（元）', { exact: false }).inputValue(), '');
    await editor.getByRole('region', { name: '原始票据', exact: true }).locator('input[type=file]').setInputFiles({ name: '新票.png', mimeType: 'image/png', buffer: Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a9WQAAAAASUVORK5CYII=', 'base64') });
    await editor.getByRole('button', { name: '识别发票', exact: true }).click();
    await page.waitForFunction(() => [...document.querySelectorAll('input')].some(input => input.value === 'NEW-INVOICE'));
    assert.equal(await editor.getByLabel('发票税额（元）', { exact: false }).inputValue(), '12');
    assert.equal(await editor.getByLabel('发票不含税金额（元）', { exact: false }).inputValue(), '200');
    await editor.getByRole('button', { name: '保存修改', exact: true }).click();
    await editor.waitFor({ state: 'detached' });
    assert.equal(claim.items[0].invoiceNo, 'NEW-INVOICE');
    assert.equal(requests.at(-1).revision, 2);
    assert.equal(ocrCalls, 1);
    // Two edited rows share the same draft. A later failure keeps only the
    // unsaved row pending, with its original data and a safe acknowledged version.
    claim.items.push({ ...structuredClone(base.items[0]), id: '2', stableId: 'stable-2', invoiceNo: 'AMEND-INVOICE-2',
      description: '第二条原说明', reviewItemVersion: 'second-version-1' });
    await open();
    const firstDescription = table.getByRole('textbox', { name: '第1条费用的费用说明', exact: true });
    const secondDescription = table.getByRole('textbox', { name: '第2条费用的费用说明', exact: true });
    await firstDescription.fill('第一条共同修改');
    await secondDescription.fill('第二条共同修改');
    const beforeSave = requests.length, beforeRevision = claim.revision;
    await table.getByRole('button', { name: '取消第2条费用已阅', exact: true }).click();
    await page.getByText('请先保存或放弃费用明细修改。', { exact: true }).waitFor();
    assert.equal(requests.length, beforeSave, 'dirty rows cannot confirm an old review');
    mode = 'second-conflict';
    await page.getByRole('button', { name: '保存修改', exact: true }).click();
    await page.getByRole('alert').filter({ hasText: '已保存 1 条，仍有 1 条未保存。' }).waitFor();
    assert.equal(claim.items[0].description, '第一条共同修改');
    assert.equal(claim.items[1].description, '第二条原说明');
    assert.equal(await secondDescription.inputValue(), '第二条共同修改');
    assert.equal(claim.revision, beforeRevision + 1);
    mode = 'success';
    await page.getByRole('button', { name: '保存修改', exact: true }).click();
    await page.getByText(/已保存 1 条费用修改/).waitFor();
    assert.equal(requests.length, beforeSave + 3, 'only the unsaved row is retried');
    assert.equal(requests.at(-1).operationKey, requests.at(-2).operationKey);
    assert.equal(requests.at(-1).revision, beforeRevision + 1);
    assert.equal(claim.items[1].description, '第二条共同修改');
    claim.approvalItemEditSupported = false;
    await open(); await page.getByRole('button', { name: '查看第1条费用详情', exact: true }).click();
    await editor.getByText('当前可预览编辑，配套后端发布后才能保存修改。', { exact: true }).waitFor();
    await editor.getByLabel('费用说明', { exact: false }).fill('预览暂存');
    assert.equal(await editor.getByRole('button', { name: '保存修改', exact: true }).isDisabled(), true);
    await editor.getByRole('button', { name: '返回明细', exact: true }).click();
    await editor.waitFor({ state: 'detached' });
    await page.getByRole('button', { name: '放弃费用修改', exact: true }).click();
    await page.getByRole('alertdialog', { name: '是否放弃修改', exact: true }).getByRole('button', { name: '确认放弃', exact: true }).click();
    claim.canApprove = false;
    await open();
    assert.equal(await editCategory.count(), 0);
    await detailButton.click();
    await editor.waitFor(); assert.equal(await editor.getByLabel('费用说明', { exact: false }).getAttribute('readonly'), '');
    assert.equal(ocrCalls, 1);
    await context.close();
  }
  assert.deepEqual(errors, []);
  console.log('Approval editing: save, conflict retention, retry, audit, review reset, half width, discard, capability, readonly and mobile passed');
} catch (error) {
  if (artifacts && currentPage && !currentPage.isClosed()) await currentPage.screenshot({ path: `${artifacts}/approval-edit-failure.png`, fullPage: true });
  throw error;
} finally { await browser.close(); }
