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
  expenseDateRangeVersion: 1, expenseRecipientsVersion: 1, expenseAttributionVersion: 1, invoiceTaxRulesVersion: 3, expenseMatterGroupsVersion: 1 };
const department = { deptId: 'unified-dept', name: '隔离验证部门 / 华东业务中心 / 客户技术服务支持组', managerUserIds: [session.userId] };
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
const labels = ['事项分组', '费用归属', '费用类型', '费用说明', '费用发生日期', '报销金额', '发票金额', '可抵扣税额', '发票信息', '对应附件'];
const errors = [], writes = [];
const browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH, args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'] });
let currentPage;
try {
  for (const width of (process.env.EXPENSE_TEST_WIDTHS || '2048,1440,1024,390').split(',').map(Number)) {
    let approval = false, emptyItems = false, releaseSave;
    const widthWrites = [];
    const claim = () => ({ ...base, ...(emptyItems ? { matterGroups: [], items: [1, 2].map(id => makeItem(`empty-${id}`, { category: '差旅费', description: '', date: '', amount: '', expenseAttribution: '', invoiceNo: '', invoiceAmount: '', recognitionStatus: 'idle' })) } : {}), status: approval ? 'finance' : 'draft', canEdit: !approval, canApprove: false });
    const context = await browser.newContext({ locale: process.env.EXPENSE_TEST_LOCALE || 'zh-CN', viewport: { width, height: width === 390 ? 844 : width === 1024 ? 768 : 960 } });
    await context.addInitScript(value => sessionStorage.setItem('mj_program_login_session', JSON.stringify(value)), session);
    if (fallbackSizing) await context.addInitScript(() => {
      const supports = CSS.supports.bind(CSS);
      CSS.supports = (...args) => args[0] === 'field-sizing' ? false : supports(...args);
    });
    await context.route('**/api/**', async route => {
      const path = new URL(route.request().url()).pathname;
      if (!['GET', 'HEAD'].includes(route.request().method()) && !path.includes('/session')) {
        const request = route.request();
        const formData = await new Response(request.postDataBuffer(), { headers: { 'content-type': request.headers()['content-type'] } }).formData();
        const body = JSON.parse(formData.get('payload')); writes.push({ path, body }); widthWrites.push(body);
        await new Promise(resolve => { releaseSave = resolve; });
        return route.fulfill({ status: 500, json: { error: '隔离模拟保存失败，请重试' } });
      }
      let data = { ok: true, items: [], data: [], count: 0, total: 0, unreadCount: 0 };
      if (['/api/auth/session/validate', '/api/maijie-expense/session/'].includes(path)) data = { ok: true, ...session };
      if (path.endsWith('/directory')) data = { ok: true, employees: [{ userId: session.userId, name: session.name, departments: [department] }], departments: [department], orgRevision: 1 };
      if (path === '/api/crm/opportunities') data = { items: [{ id: 'inline-project', name: '行内选择项目' }], total: 1, hasNext: false };
      if (path.endsWith('/expense-categories')) data = { ok: true, data: EXPENSE_CATEGORY_DEFINITIONS, revision: 1 };
      if (path.endsWith('/invoice-titles')) data = { ok: true, data: INVOICE_TITLES, revision: 1 };
      if (['/api/maijie-expense/claims', '/api/maijie-expense/approvals'].includes(path)) data = { ok: true, items: [claim()], count: 1 };
      if (path.endsWith('/claims/991')) data = { ok: true, item: claim() };
      if (path.endsWith('/attachments/999/download')) return route.fulfill({ contentType: 'image/png', body: Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a9WQAAAAASUVORK5CYII=', 'base64') });
      await route.fulfill({ json: data });
    });
    const page = await context.newPage(); currentPage = page; page.setDefaultTimeout(12000); page.on('pageerror', error => errors.push(error.message)); page.on('dialog', dialog => dialog.accept());
    const tables = {};
    for (const mode of ['application', 'approval']) {
      approval = mode === 'approval';
      await page.goto(origin + (approval ? '/maijie-expense/approvals/' : '/maijie-expense/documents/'));
      if (fallbackSizing) await page.addStyleTag({ content: '.expense-inline-textarea { field-sizing: fixed !important; }' });
      await page.getByRole('button', { name: `打开UNIFIED-TEST${approval ? '审批' : ''}详情`, exact: true }).click();
      const table = page.getByRole('table', { name: approval ? '费用与发票明细' : '费用明细列表', exact: true });
      await table.waitFor();
      if (width === 390) {
        assert.equal(await table.locator('tbody tr').first().locator('td').count(), approval ? 8 : 7);
        assert.equal(await table.getByRole('button', { name: /^费用发生日期：/ }).count(), 0);
        if (!approval) {
          assert.deepEqual(await table.locator('thead tr').first().locator('th').allTextContents(), ['费用类型', '报销金额', '票据信息', '识别状态', '抵扣状态', '费用发生日期', '附件']);
          assert.equal(await page.getByRole('button', { name: '筛选识别状态', exact: true }).count(), 1);
          assert.equal(await page.getByRole('button', { name: '筛选抵扣状态', exact: true }).count(), 1);
        }
        continue;
      }
      const headings = await table.locator('thead tr').first().locator('th').evaluateAll(cells => cells.slice(0, 10).map(cell => cell.cloneNode(true)).map(cell => {
        cell.querySelectorAll('[role="combobox"]').forEach(el => el.remove());
        return cell.textContent.replace('*', '').trim();
      }));
      assert.deepEqual(headings, labels);
      tables[mode] = await table.locator('tbody tr').evaluateAll(rows => rows.map(row => [...row.cells].slice(0, 10).map((cell, index) => {
        const input = cell.querySelector('input:not([type="checkbox"]), textarea');
        if (index === 0 && cell.querySelector('.expense-matter-create')) return '未分组';
        if (index === 1 && cell.querySelector('.expense-attribution-fields')) {
          const controls = [...cell.querySelectorAll('[role="combobox"]')];
          return controls.map(control => (control instanceof HTMLInputElement ? control.value : control.innerText).trim()).join(' · ');
        }
        if (input) return index === 5 ? `¥${Number(input.value).toFixed(2)}` : input.value || '未填写';
        return cell.innerText.trim();
      })));
      if (!approval) {
        assert.equal(await table.getByRole('combobox', { name: '项目名称', exact: true }).inputValue(), items[1].projectName, 'application still shows its separate project field');
        assert.ok(await table.locator('tbody .expense-select-value').evaluateAll(labels => labels.every(label => {
          const bounds = label.getBoundingClientRect(), control = label.closest('button').getBoundingClientRect();
          return bounds.top >= control.top - 1 && bounds.bottom <= control.bottom + 1;
        })), 'selected names stay inside their single-line controls');
        const action = await table.getByRole('button', { name: '编辑第1条费用', exact: true }).boundingBox();
        const viewport = await page.locator('.expense-invoice-scroll').boundingBox();
        assert.ok(action.x >= viewport.x && action.x + action.width <= viewport.x + viewport.width + 1, 'edit button stays visible in the pinned column');
      }
      const descriptionCell = table.locator('tbody tr').first().locator('td').nth(3);
      const columnWidths = await table.locator('tbody tr').first().locator('td').evaluateAll(cells => cells.slice(0, 10).map(cell => cell.getBoundingClientRect().width));
      assert.ok(columnWidths[0] >= 115 && columnWidths[1] >= 115 && columnWidths[1] > columnWidths[2], 'group and attribution names get balanced space');
      assert.ok(Math.abs(columnWidths[0] - columnWidths[1] - (approval ? 0 : 20)) <= 1, 'group and attribution share space equally, with room for the application drag handle');
      assert.ok(columnWidths[2] <= 92, 'category remains narrow on wide screens');
      assert.ok(columnWidths[3] >= 139, 'description gets more space even at the minimum table width');
      assert.ok(columnWidths[3] > columnWidths[4] && columnWidths[3] > columnWidths[7], 'description is wider than date and tax');
      assert.ok(columnWidths[4] <= 116 && columnWidths[5] <= 76 && columnWidths[6] <= 76 && columnWidths[7] <= 104, 'date and money columns remain compact on wide screens');
      assert.equal(await table.getByRole('button', { name: /^(展开|收起)第.+费用说明$/ }).count(), 0, 'description has no expand/collapse action');
      const initialDescription = descriptionCell.locator(approval ? '.expense-description-full' : 'textarea');
      assert.equal(approval ? await initialDescription.textContent() : await initialDescription.inputValue(), items[0].description);
      assert.ok(await initialDescription.evaluate(el => el.scrollHeight <= el.clientHeight + 1 && el.scrollWidth <= el.clientWidth + 1), 'the entire description remains visible');
      assert.ok((await initialDescription.boundingBox()).width >= columnWidths[3] - 20, 'description uses the full available column width');
      if (artifacts) await page.screenshot({ animations: 'disabled', path: `${artifacts}/${mode}-full-description-${width}.png` });
      if (approval) {
        const writesBeforeReading = widthWrites.length;
        for (const [index, type, fullName] of [[1, '部门', department.name], [2, '项目', items[1].projectName]]) {
          const cell = table.locator('tbody tr').nth(index - 1).locator('td').nth(1);
          assert.equal((await cell.innerText()).trim(), `${type}费用 · ${fullName}`);
          assert.equal(await cell.getByRole('combobox').count(), 0, 'reading attribution needs no dropdown');
          assert.equal(await cell.getByRole('button').count(), 0, 'attribution has no expand action');
          assert.ok(await cell.evaluate(el => {
            const range = document.createRange(); range.selectNodeContents(el);
            const text = range.getBoundingClientRect(), box = el.getBoundingClientRect();
            return text.left >= box.left && text.right <= box.right + 1 && text.bottom <= box.bottom + 1;
          }), 'full department/project wraps inside its column');
          await cell.click();
        }
        assert.equal(widthWrites.length, writesBeforeReading, 'reading attribution does not write data');
        const full = descriptionCell.locator('.expense-description-full');
        await full.focus();
        assert.equal(await full.textContent(), items[0].description);
        assert.equal(await descriptionCell.locator('textarea, input, [contenteditable="true"]').count(), 0, 'approval description remains readonly');
        await full.press('x'); await full.press('Escape');
        assert.equal(await full.textContent(), items[0].description, 'typing and Escape cannot change or collapse approval text');
        assert.ok(await full.isVisible());
        assert.equal(widthWrites.length, writesBeforeReading, 'reading does not write to any API');
        assert.equal(await page.getByRole('dialog', { name: '费用明细详情', exact: true }).count(), 0, 'reading inline does not open detail');
      }
      else {
        const attribution = table.locator('tbody tr').first().getByRole('combobox', { name: '费用归属', exact: true });
        assert.equal(await attribution.innerText(), `部门费用 · ${department.name}`, 'department is visible without expanding');
        assert.ok(await attribution.evaluate(el => el.scrollWidth <= el.clientWidth + 1 && el.scrollHeight <= el.clientHeight + 1), 'full department wraps inside the editable control');
        assert.equal(await table.locator('.expense-attribution-choice .platform-picker-chevron:visible').count(), 0, 'inline attribution has no viewing arrow');
        await attribution.focus(); await attribution.press('Enter');
        await page.getByRole('option', { name: `部门费用 · ${department.name}`, exact: true }).waitFor();
        await page.keyboard.press('Escape');
        assert.ok(await attribution.evaluate(el => el === document.activeElement), 'changing attribution retains keyboard focus');
        const expandedText = descriptionCell.locator('textarea');
        assert.equal(await expandedText.inputValue(), items[0].description);
        await expandedText.focus();
        assert.ok(await expandedText.evaluate(el => el.clientHeight > 30 && el.scrollHeight <= el.clientHeight + 1 && el.scrollWidth <= el.clientWidth + 1), 'expanded text wraps and fits vertically');
        assert.equal(await table.locator('textarea.expense-inline-textarea').count(), items.length, 'other cells remain expanded by default');
        if (width === 1440) {
          await page.setViewportSize({ width: 1200, height: 960 });
          await page.waitForFunction(() => [...document.querySelectorAll('.expense-inline-textarea')].every(el => el.scrollHeight <= el.clientHeight + 1));
          await page.setViewportSize({ width, height: 960 });
        }
        if (artifacts) {
          await expandedText.scrollIntoViewIfNeeded();
          await page.screenshot({ animations: 'disabled', path: `${artifacts}/expanded-fields-${width}.png` });
        }
        await expandedText.press('Escape');
        assert.ok(await expandedText.isVisible(), 'Escape never collapses the description');
        assert.equal(await expandedText.inputValue(), items[0].description);

      }
      assert.equal(tables[mode][0][5], '¥53.00'); assert.equal(tables[mode][0][6], '¥106.00'); assert.equal(tables[mode][0][7], '¥6.00');
      assert.equal(tables[mode][1][6], '未填写'); assert.equal(tables[mode][2][6], '¥0.00'); assert.equal(tables[mode][3][6], '无需发票');
      if (approval) assert.match(await page.locator('.expense-detail-section-header').filter({ hasText: '笔费用' }).innerText(), /发票金额合计 ¥106.00/);
      assert.equal(tables[mode][0][4], '2026-11-18'); assert.match(tables[mode][0][8], /开票日期：2026-11-20/);
      const descriptions = () => table.locator('tbody tr').evaluateAll(rows => rows.map(row => row.cells[3].querySelector('input, textarea')?.value ?? row.cells[3].innerText));
      const sort = table.getByRole('button', { name: /^费用发生日期：/ });
      await sort.click(); assert.deepEqual(await descriptions(), [items[0].description, items[1].description, items[3].description, items[2].description]);
      await sort.click(); assert.deepEqual(await descriptions(), [items[0].description, items[3].description, items[1].description, items[2].description]);
      await sort.click(); assert.deepEqual(await descriptions(), items.map(item => item.description));
      await table.getByRole('button', { name: '查看第1条费用的税额计算', exact: true }).click();
      const help = page.getByRole('dialog', { name: '税额计算', exact: true }); await help.waitFor();
      assert.match(await help.innerText(), /¥6.00/); assert.equal(await page.getByRole('dialog', { name: '费用明细详情', exact: true }).count(), 0);
      await help.getByRole('button', { name: '关闭税额计算', exact: true }).click();
      const attachment = table.getByRole('button', { name: /查看.*1 个附件/ });
      await attachment.focus(); await page.keyboard.press('Enter');
      await page.getByRole('button', { name: '关闭附件预览', exact: true }).click();
      assert.equal(await page.getByRole('dialog', { name: '费用明细详情', exact: true }).count(), 0);
      assert.equal(await attachment.evaluate(el => el === document.activeElement), true);
      await sort.click();
      const row = table.locator('tbody tr').filter({ has: page.getByRole('button', { name: approval ? '查看第2条费用详情' : '编辑第2条费用', exact: true }) });
      assert.equal(await row.getAttribute('tabindex'), null, 'desktop rows are not detail triggers');
      const blank = row.locator('td').nth(3);
      await blank.scrollIntoViewIfNeeded();
      const cellBox = await blank.boundingBox();
      await blank.click({ position: { x: 3, y: cellBox.height - 3 } });
      await row.dispatchEvent('keydown', { key: 'Enter' });
      await row.dispatchEvent('keydown', { key: ' ' });
      assert.equal(await page.getByRole('dialog', { name: '费用明细详情', exact: true }).count(), 0, 'blank space and row keys do not open details');
      const detailTrigger = row.getByRole('button', { name: approval ? '查看第2条费用详情' : '编辑第2条费用', exact: true });
      await detailTrigger.focus(); await detailTrigger.press('Enter');
      const detail = page.getByRole('dialog', { name: '费用明细详情', exact: true }); await detail.waitFor();
      assert.equal(await detail.getByLabel(/费用说明/).inputValue(), '费用-2', 'sorted rows open the original item');
      await detail.getByRole('button', { name: '关闭费用明细详情', exact: true }).click();
      await detail.waitFor({ state: 'hidden' });
      assert.equal(await detailTrigger.evaluate(el => el === document.activeElement), true, 'focus returns to the explicit detail trigger');
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1), 'page does not overflow horizontally');
      if (width >= 1440) {
        const viewport = page.locator(approval ? '.expense-detail-table-viewport' : '.expense-items-table-viewport');
        const minWidth = await table.evaluate(el => parseFloat(getComputedStyle(el).minWidth));
        assert.ok(await viewport.evaluate((el, minimum) => el.scrollWidth <= Math.max(el.clientWidth, minimum) + 1, minWidth), `${mode}: table fits available space or its minimum width, including the right approval panel`);
        assert.ok(await row.evaluate(row => [...row.cells].every(cell => cell.scrollWidth <= cell.clientWidth + 1)), `${mode}: content stays inside cells`);
      }
      await sort.click(); await sort.click();
      await table.locator('thead').scrollIntoViewIfNeeded();
      if (!approval) {
        const desc = table.getByRole('textbox', { name: '第2条费用的费用说明', exact: true });
        await sort.click();
        await desc.fill(items[0].description);
        const longHeight = (await desc.boundingBox()).height;
        await desc.fill('短说明');
        assert.ok((await desc.boundingBox()).height < longHeight, 'shortening text reduces its height');
        await desc.fill(editedDescription.split('\n')[0]);
        await desc.press('End'); await desc.press('Enter');
        assert.ok((await desc.inputValue()).endsWith('\n'), 'Enter preserves a trailing line break');
        await desc.pressSequentially(editedDescription.split('\n')[1]);
        assert.equal(await desc.inputValue(), editedDescription);
        await desc.evaluate(el => {
          el.dispatchEvent(new CompositionEvent('compositionstart', { bubbles: true }));
          el.value += '（输入法）';
          el.dispatchEvent(new InputEvent('input', { bubbles: true, isComposing: true, data: '（输入法）' }));
          el.dispatchEvent(new CompositionEvent('compositionend', { bubbles: true, data: '（输入法）' }));
        });
        await desc.press('Tab');
        assert.equal(await desc.inputValue(), editedDescription + '（输入法）', 'composition keeps multiline text intact');
        await desc.fill(editedDescription);
        await desc.press('Escape');
        assert.equal(await desc.inputValue(), editedDescription, 'multiline input stays expanded after Escape');
        assert.equal(await page.getByRole('dialog', { name: '费用明细详情', exact: true }).count(), 0);
        await table.getByLabel('第2条费用的费用发生日期', { exact: true }).fill('2026-11-15');
        await table.getByRole('spinbutton', { name: '第2条费用的报销金额', exact: true }).fill('78.25');
        const rowTwo = table.locator('tbody tr').filter({ has: page.getByRole('textbox', { name: '第2条费用的费用说明', exact: true }) });
        await rowTwo.getByRole('combobox', { name: '费用归属', exact: true }).click();
        await page.getByRole('option', { name: '售后费用', exact: true }).click();
        assert.equal(await rowTwo.getByRole('combobox', { name: '项目名称', exact: true }).count(), 0);
        await rowTwo.getByRole('combobox', { name: '费用归属', exact: true }).click();
        await page.getByRole('option', { name: '项目费用', exact: true }).click();
        await rowTwo.getByRole('combobox', { name: '项目名称', exact: true }).click();
        await page.getByRole('option', { name: /行内选择项目/ }).click();
        await table.getByRole('button', { name: '第2条费用的费用类型', exact: true }).click();
        await page.getByRole('option', { name: '住宿费', exact: true }).click();
        await table.getByRole('button', { name: '编辑第2条费用', exact: true }).click();
        const editor = page.getByRole('dialog', { name: '费用明细详情', exact: true });
        await editor.getByRole('button', { name: '事项分组', exact: true }).click();
        await page.getByRole('option', { name: '客户现场支持（第二阶段）', exact: true }).click();
        assert.equal(await editor.getByLabel('费用说明', { exact: false }).inputValue(), editedDescription);
        assert.equal(await editor.getByLabel('报销金额（元）', { exact: false }).inputValue(), '78.25');
        assert.equal(await editor.getByLabel('费用发生日期', { exact: false }).inputValue(), '2026-11-15');
        assert.match(await editor.getByRole('combobox', { name: '项目名称', exact: true }).inputValue(), /行内选择项目/);
        await editor.getByLabel('费用说明', { exact: false }).fill(editedDescription + '\n详情补充');
        await editor.getByRole('button', { name: '关闭费用明细详情', exact: true }).click();
        await editor.waitFor({ state: 'detached' });
        assert.equal(await desc.inputValue(), editedDescription + '\n详情补充', 'detail edits synchronize back to multiline cells');
        assert.ok(await desc.evaluate(el => el.scrollHeight <= el.clientHeight + 1), 'detail changes resize the inline field');
        await desc.fill(editedDescription);
        assert.equal(await table.getByRole('spinbutton', { name: '第4条费用的报销金额', exact: true }).getAttribute('readonly'), '');
        await table.getByRole('button', { name: '第3条费用的费用类型', exact: true }).click();
        await page.getByRole('option', { name: '自驾油费补贴', exact: true }).click();
        assert.equal(await table.getByRole('spinbutton', { name: '第3条费用的报销金额', exact: true }).inputValue(), '0');
        await page.getByRole('button', { name: '退出编辑', exact: true }).click();
        await page.getByText('是否放弃修改', { exact: true }).waitFor();
        await page.getByRole('button', { name: '继续编辑', exact: true }).click();
        assert.equal(await desc.inputValue(), editedDescription);
        await page.getByRole('button', { name: '保存草稿', exact: true }).click();
        await page.waitForFunction(() => document.querySelector('.expense-application-actions')?.innerText.includes('保存中'));
        assert.ok(await desc.isDisabled());
        assert.ok(await table.getByRole('button', { name: '编辑第2条费用', exact: true }).isDisabled());
        while (!releaseSave) await new Promise(resolve => setTimeout(resolve, 10));
        releaseSave();
        await page.getByText('隔离模拟保存失败，请重试', { exact: true }).waitFor();
        assert.equal(await desc.inputValue(), editedDescription);
        const saved = widthWrites.at(-1).items.find(item => item.description === editedDescription);
        assert.ok(saved); assert.equal(saved.date, '2026-11-15'); assert.equal(Number(saved.amount), 78.25);
        assert.equal(saved.category, '住宿费'); assert.equal(saved.projectId, 'inline-project'); assert.equal(saved.matterGroupId, 'trip-1');
      } else {
        const detailsButton = table.getByRole('button', { name: '查看第1条费用详情', exact: true });
        await detailsButton.click();
        const reader = page.getByRole('dialog', { name: '费用明细详情', exact: true }); await reader.waitFor();
        assert.equal(await reader.getByLabel('费用说明', { exact: false }).getAttribute('readonly'), '');
        assert.equal(await reader.getByLabel('费用说明', { exact: false }).inputValue(), items[0].description);
        await reader.getByRole('button', { name: '关闭费用明细详情', exact: true }).click();
        await reader.waitFor({ state: 'detached' });
        assert.equal(await detailsButton.evaluate(el => el === document.activeElement), true);
      }
      if (artifacts) await page.screenshot({ animations: 'disabled', path: `${artifacts}/${mode}-${width}.png` });
    }
    if (width >= 768) assert.deepEqual(tables.application, tables.approval, 'the same expense has identical public fields on both screens');
    if (width >= 768) {
      approval = false; emptyItems = true;
      await page.goto(origin + '/maijie-expense/documents/');
      await page.getByRole('button', { name: '打开UNIFIED-TEST详情', exact: true }).click();
      const emptyTable = page.getByRole('table', { name: '费用明细列表', exact: true });
      const create = emptyTable.getByRole('button', { name: '为第1条费用创建事项', exact: true });
      await create.scrollIntoViewIfNeeded();
      assert.equal(await emptyTable.locator('tbody tr').count(), 2);
      assert.ok(await emptyTable.locator('tbody tr').evaluateAll(rows => rows.every(row => {
        const cell = row.cells[0].getBoundingClientRect();
        const controls = [...row.cells[0].querySelectorAll('button')].map(button => button.getBoundingClientRect());
        return controls.every((box, index) => box.left >= cell.left && box.right <= cell.right - 1 && (!index || box.left >= controls[index - 1].right));
      })), 'empty-row create buttons and drag handles stay within the group column without overlapping attribution');
      assert.equal((await emptyTable.getByRole('button', { name: '筛选费用类型', exact: true }).innerText()).trim(), '全部');
      if (artifacts) await emptyTable.screenshot({ path: `${artifacts}/empty-rows-${width}.png` });
      const date = emptyTable.getByLabel('第1条费用的费用发生日期', { exact: true });
      await date.fill('2026-11-19');
      assert.equal(await date.inputValue(), '2026-11-19');
      await emptyTable.locator('tbody tr').first().getByRole('combobox', { name: '费用归属', exact: true }).click();
      await page.getByRole('option', { name: `部门费用 · ${department.name}`, exact: true }).click();
      await create.focus(); await create.press('Enter');
      const groupDialog = page.getByRole('dialog', { name: '创建事项分组', exact: true });
      await groupDialog.getByLabel('事项名称', { exact: true }).fill('新建事项布局验证');
      await groupDialog.getByRole('button', { name: '创建事项', exact: true }).click();
      await groupDialog.waitFor({ state: 'hidden' });
      assert.equal(await emptyTable.getByRole('button', { name: '第1条费用的事项分组', exact: true }).innerText(), '新建事项布局验证');
      assert.equal(await emptyTable.getByRole('button', { name: '第2条费用的事项分组', exact: true }).innerText(), '新建事项布局验证');
      assert.ok(await emptyTable.getByRole('button', { name: '第1条费用的事项分组', exact: true }).evaluate(el => el === document.activeElement));
    }
    await context.close();
    console.log(`PASS ${width}: permanent full descriptions, compact date/money columns, visible department/project names without expand controls, multiline input, ${fallbackSizing ? 'fallback' : 'native'} sizing, original row identity, empty-row control boundaries and group creation, failure retention, tax help, details and mobile compatibility`);
  }
  assert.deepEqual(errors, []); assert.ok(writes.length > 0, 'save requests were intercepted with a simulated failure');
} catch (error) {
  if (currentPage && !currentPage.isClosed() && artifacts) await currentPage.screenshot({ path: `${artifacts}/failure.png` });
  throw error;
} finally { await browser.close(); }
console.log('All APIs mocked; no production records read or changed.');
