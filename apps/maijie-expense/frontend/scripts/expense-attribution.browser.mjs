import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { mkdir } from 'node:fs/promises';
import { resolve } from 'node:path';
import { EXPENSE_CATEGORY_DEFINITIONS, INVOICE_TITLES } from '../src/data/expenseSeed.js';
const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT_MODULE || 'playwright');
const origin = process.env.EXPENSE_TEST_ORIGIN || 'http://127.0.0.1:17912';
const artifacts = process.env.EXPENSE_TEST_ARTIFACT_DIR;
assert.ok(process.env.EXPENSE_TEST_PDF, 'Use an isolated upload fixture');
const browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH, args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'] });
const errors = [];
try {
  if (artifacts) await mkdir(artifacts, { recursive: true });
  for (const [width, version] of [[1440, 1], [1024, 1], [390, 1], [1440, 0]]) {
    const session = { userId: 'attribution-user', name: '费用验证员', canUseSystemAdmin: true, canManageApp: true, invoiceTaxRulesVersion: 2, expenseAttributionVersion: version };
    const department = { deptId: 'attribution-dept', name: '验证组' };
    const context = await browser.newContext({ viewport: { width, height: width < 768 ? 844 : 960 } });
    await context.addInitScript(value => sessionStorage.setItem('mj_program_login_session', JSON.stringify(value)), session);
    let savedPayload, savedClaim, failProjects = true;
    const queries = [];
    await context.route('**/api/**', async route => {
      const url = new URL(route.request().url()), path = url.pathname;
      let data = { ok: true, items: [], data: [], count: 0, total: 0, unreadCount: 0 };
      if (['/api/auth/session/validate', '/api/maijie-expense/session/'].includes(path)) data = { ok: true, ...session };
      if (path.endsWith('/directory')) data = { ok: true, employees: [{ userId: session.userId, name: session.name, departments: [department] }], departments: [department], orgRevision: 1 };
      if (path.endsWith('/expense-categories')) data = { ok: true, data: EXPENSE_CATEGORY_DEFINITIONS, revision: 1 };
      if (path.endsWith('/invoice-titles')) data = { ok: true, data: INVOICE_TITLES, revision: 1 };
      if (path.endsWith('/ocr/recognize')) data = { ok: true, status: 'recognized', warnings: [], missingFields: [], fields: { invoiceDate: '2026-11-12', category: '办公费', invoiceType: '增值税电子普通发票', invoiceNo: 'ATTRIBUTION-ISOLATED', invoiceAmount: 100, taxAmount: 0, amountWithoutTax: 100 } };
      if (path === '/api/crm/opportunities') {
        const q = url.searchParams.get('q'), page = Number(url.searchParams.get('page'));
        queries.push({ q, page });
        assert.equal(url.searchParams.get('view'), 'list-lite');
        assert.equal(url.searchParams.has('userId'), false);
        assert.equal(url.searchParams.has('includeDeleted'), false);
        if (failProjects) return route.fulfill({ status: 403, json: { error: '当前账号无权访问 CRM 项目' } });
        if (q === '慢请求') await new Promise(done => setTimeout(done, 650));
        data = q === '无匹配' ? { items: [], total: 0, hasNext: false }
          : { items: [{ id: page === 2 ? 'CRM-2' : 'CRM-1', name: q === '慢请求' ? '过期搜索结果' : page === 2 ? '第二页项目' : '教学设备项目' }], total: 51, hasNext: page === 1 };
      }
      if (path === '/api/maijie-expense/claims') data = { ok: true, items: savedClaim ? [savedClaim] : [], count: savedClaim ? 1 : 0 };
      if (path === '/api/maijie-expense/claims/993') data = { ok: true, item: savedClaim };
      if (path.endsWith('/claims/save')) {
        savedPayload = JSON.parse(route.request().postData().match(/name="payload"\r?\n\r?\n([\s\S]*?)\r?\n--/)[1]);
        savedClaim = { ...savedPayload, recordId: 993, revision: 1, status: 'draft', claimNumber: 'ISOLATED-ATTRIBUTION', applicantId: session.userId, amount: 100, date: '2026-11-13', updatedAt: '2026-11-13T00:00:00Z', items: savedPayload.items };
        data = { ok: true, item: savedClaim };
      }
      await route.fulfill({ json: data });
    });
    const page = await context.newPage();
    page.setDefaultTimeout(12000);
    page.on('pageerror', error => errors.push(error.message));
    await page.goto(origin + '/maijie-expense/');
    await page.getByRole('textbox', { name: /报销事由/ }).fill('费用归属验证');
    await page.getByRole('spinbutton', { name: /出差天数/ }).fill('1');
    await page.waitForFunction(() => !document.querySelector('[aria-label="费用承担人"]')?.disabled);
    await page.getByRole('button', { name: '确认申请信息，开始上传', exact: true }).click();
    await page.locator('input[type="file"][accept=".pdf,.ofd,.jpg,.jpeg,.png,.xlsx"]').setInputFiles(resolve(process.env.EXPENSE_TEST_PDF));
    const row = page.getByRole('table', { name: '费用明细列表', exact: true }).getByRole('row').filter({ hasText: 'ATTRIBUTION-ISOLATED' });
    await row.click();
    const editor = page.getByRole('dialog', { name: '费用明细详情', exact: true });
    await editor.getByLabel(/费用发生日期/).fill('2026-11-12');
    await editor.getByRole('textbox', { name: /费用说明/ }).fill('教学设备项目办公支出');
    const chooseAttribution = async name => {
      await editor.getByRole('combobox', { name: '费用归属', exact: true }).click();
      assert.deepEqual((await page.getByRole('listbox', { name: '费用归属', exact: true }).getByRole('option').allTextContents()).slice(0, 3), ['部门费用 · 验证组', '售后费用', '项目费用']);
      await page.getByRole('option', { name: name === '部门费用' ? '部门费用 · 验证组' : name, exact: true }).click();
    };
    if (width >= 768) {
      await chooseAttribution('部门费用');
      const combined = editor.getByRole('combobox', { name: '费用归属', exact: true });
      assert.equal(await combined.count(), 1);
      assert.equal((await combined.textContent()).trim(), '部门费用 · 验证组');
      assert.equal(await combined.evaluate(element => element.tagName), 'BUTTON', 'department is selected from the applicant, never editable');
      assert.equal(await editor.getByLabel('部门名称', { exact: true }).count(), 0);
      assert.equal(await editor.getByLabel('项目名称', { exact: true }).count(), 0);
      await editor.locator('.expense-item-platform-body').evaluate(element => { element.scrollTop = 0; });
      if (artifacts) await page.screenshot({ path: resolve(artifacts, `department-${width}.png`) });
      await chooseAttribution('售后费用');
      await chooseAttribution('项目费用');
      assert.equal((await combined.textContent()).trim(), '项目费用');
      const picker = editor.getByRole('combobox', { name: '项目名称', exact: true });
      assert.equal(await picker.count(), 1);
      assert.equal(queries.length, 0, 'only the independent project field initiates CRM search');
      const attributionBox = await combined.boundingBox(), projectBox = await picker.boundingBox();
      assert.ok(Math.abs(attributionBox.y - projectBox.y) < 2 && projectBox.x > attributionBox.x, 'project attribution and project name share a row');
      await picker.click();
      await page.getByRole('alert').filter({ hasText: '当前账号无权访问 CRM 项目' }).waitFor();
      failProjects = false;
      await page.getByRole('button', { name: '重试', exact: true }).click();
      await page.getByRole('option', { name: /教学设备项目/ }).waitFor();
      assert.equal(await page.getByRole('listbox', { name: '项目名称', exact: true }).getByRole('option', { name: '售后费用', exact: true }).count(), 0);
      await picker.fill('无匹配');
      await page.getByText('没有可选择的 CRM 项目', { exact: true }).waitFor();
      const slowRequest = page.waitForRequest(request => request.url().includes('/api/crm/opportunities') && new URL(request.url()).searchParams.get('q') === '慢请求');
      await picker.fill('慢请求'); await slowRequest;
      const slowResponse = page.waitForResponse(response => response.url().includes('/api/crm/opportunities') && new URL(response.url()).searchParams.get('q') === '慢请求');
      await picker.fill('教学');
      await page.getByRole('option', { name: /教学设备项目/ }).waitFor();
      await slowResponse;
      assert.equal(await page.getByRole('option', { name: /过期搜索结果/ }).count(), 0);
      await page.getByRole('button', { name: '加载更多', exact: true }).click();
      await page.getByRole('option', { name: /第二页项目/ }).waitFor();
      await picker.press('End'); await picker.press('Enter');
      assert.equal(await picker.inputValue(), '第二页项目');
      await editor.getByRole('button', { name: '清空项目名称', exact: true }).click();
      assert.equal(await picker.inputValue(), '');
      assert.equal((await combined.textContent()).trim(), '项目费用', 'clearing the project retains the attribution');
      await picker.click();
      await page.getByRole('option', { name: /教学设备项目/ }).click();
      await chooseAttribution('部门费用');
      assert.equal(await picker.count(), 0);
      await chooseAttribution('项目费用');
      assert.equal(await picker.inputValue(), '', 'switching attribution removes the previous project');
      await picker.click(); await page.getByRole('option', { name: /教学设备项目/ }).click();
      assert.equal(await editor.getByRole('combobox', { name: '费用归属', exact: true }).count(), 1);
      assert.equal(await editor.getByRole('combobox', { name: '项目名称', exact: true }).count(), 1);
      await chooseAttribution('项目费用');
      await picker.click();
      await picker.press('Escape');
      assert.equal(await editor.isVisible(), true, 'Escape closes the picker without closing the expense drawer');
      assert.equal(await picker.getAttribute('aria-expanded'), 'false');
      assert.equal(await picker.inputValue(), '教学设备项目', 'reopening the project category preserves the selected project');
      assert.equal(await picker.evaluate(element => document.activeElement === element), true);
      await editor.locator('.expense-item-platform-body').evaluate(element => { element.scrollTop = 0; });
      if (artifacts) await page.screenshot({ path: resolve(artifacts, `editor-${width}-v${version}.png`) });
      await editor.getByRole('separator', { name: '调整费用明细抽屉宽度' }).press('Home');
      assert.equal(await editor.evaluate(element => [...element.querySelectorAll('.expense-field-section')].some(section => section.scrollWidth > section.clientWidth)), false);
      if (artifacts) await page.screenshot({ path: resolve(artifacts, `narrow-${width}-v${version}.png`) });
      await editor.getByRole('separator', { name: '调整费用明细抽屉宽度' }).press('Enter');
      assert.ok(queries.some(query => query.q === '教学' && query.page === 2));
    } else {
      assert.equal(await editor.getByRole('combobox', { name: '费用归属', exact: true }).count(), 0);
      assert.equal(queries.length, 0);
    }
    await page.getByRole('button', { name: '关闭费用明细详情', exact: true }).click();
    if (!version) {
      await page.getByRole('button', { name: '保存草稿', exact: true }).click();
      await page.getByText(/费用归属目前仅供预览/).waitFor();
      assert.equal(savedPayload, undefined);
    } else {
      const saving = page.waitForResponse(response => response.url().includes('/claims/save'));
      await page.getByRole('button', { name: '保存草稿', exact: true }).click(); await saving;
      assert.equal(savedPayload.items[0].expenseAttribution, width >= 768 ? 'project' : '');
      if (width >= 768) {
        assert.equal(savedPayload.items[0].projectId, 'CRM-1');
        assert.equal(savedPayload.items[0].projectName, '教学设备项目');
        await row.getByText('项目费用 · 教学设备项目', { exact: true }).waitFor();
        await row.click();
        assert.equal((await editor.getByRole('combobox', { name: '费用归属', exact: true }).textContent()).trim(), '项目费用');
        assert.equal(await editor.getByRole('combobox', { name: '项目名称', exact: true }).inputValue(), '教学设备项目');
        await editor.getByRole('button', { name: '清空项目名称', exact: true }).click();
        await page.getByRole('button', { name: '关闭费用明细详情', exact: true }).click();
        await page.getByRole('button', { name: '提交审批', exact: true }).click();
        await editor.getByText('请选择项目名称', { exact: true }).waitFor();
        assert.equal(await editor.getByRole('combobox', { name: '项目名称', exact: true }).getAttribute('aria-invalid'), 'true');
        assert.notEqual(await editor.getByRole('combobox', { name: '费用归属', exact: true }).getAttribute('aria-invalid'), 'true');
      }
      if (width < 768) Object.assign(savedClaim.items[0], { expenseAttribution: 'project', projectId: 'CRM-1', projectName: '教学设备项目' });
      // Reload the saved draft from the API, including a desktop association edited on mobile.
      savedClaim.canEdit = true;
      const openSaved = async () => {
        await page.reload();
        if (width < 768) await page.getByRole('button', { name: '打开导航菜单', exact: true }).click();
        await page.getByRole('navigation', { name: '主导航', exact: true }).getByRole('button', { name: /^我的单据/ }).filter({ visible: true }).click();
        await page.getByRole('button', { name: '打开ISOLATED-ATTRIBUTION详情', exact: true }).click();
      };
      await openSaved();
      await row.click();
      if (width >= 768) assert.equal(await editor.getByRole('combobox', { name: '项目名称', exact: true }).inputValue(), '教学设备项目');
      else assert.equal(await editor.getByRole('combobox', { name: '费用归属', exact: true }).count(), 0);
      await editor.getByRole('textbox', { name: /费用说明/ }).fill('修改说明保留项目关联');
      await page.getByRole('button', { name: '关闭费用明细详情', exact: true }).click();
      const resaving = page.waitForResponse(response => response.url().includes('/claims/save'));
      await page.getByRole('button', { name: '保存草稿', exact: true }).click(); await resaving;
      assert.equal(savedPayload.items[0].expenseAttribution, 'project');
      assert.equal(savedPayload.items[0].projectId, 'CRM-1');
      assert.equal(savedPayload.items[0].projectName, '教学设备项目');
      // The independently saved response also drives approval display.
      savedClaim.status = 'completed';
      savedClaim.canEdit = false;
      await page.reload();
      if (width < 768) await page.getByRole('button', { name: '打开导航菜单', exact: true }).click();
      await page.getByRole('navigation', { name: '主导航', exact: true }).getByRole('button', { name: /^我的单据/ }).filter({ visible: true }).click();
      await page.getByRole('button', { name: '打开ISOLATED-ATTRIBUTION详情', exact: true }).click();
      const detail = page.getByRole('table', { name: '费用与发票明细', exact: true });
      if (width >= 768) await detail.getByText('项目费用 · 教学设备项目', { exact: true }).waitFor();
      else assert.equal(await detail.getByText('项目费用 · 教学设备项目', { exact: true }).count(), 0);
      if (artifacts) await page.screenshot({ path: resolve(artifacts, `detail-${width}.png`) });
      if (width >= 768) {
        const previousQueries = queries.length;
        await detail.locator('tbody tr').first().locator('td').nth(1).click();
        await editor.getByRole('textbox', { name: '项目名称', exact: true }).waitFor();
        assert.equal(await editor.getByRole('textbox', { name: '费用归属', exact: true }).inputValue(), '项目费用');
        assert.equal(await editor.getByRole('textbox', { name: '项目名称', exact: true }).inputValue(), '教学设备项目');
        assert.equal(await editor.getByRole('textbox', { name: '项目名称', exact: true }).getAttribute('readonly'), '');
        assert.equal(await editor.getByRole('combobox', { name: '项目名称', exact: true }).count(), 0);
        assert.equal(queries.length, previousQueries, 'read-only detail uses the saved project without querying CRM');
        if (artifacts) await page.screenshot({ path: resolve(artifacts, `readonly-project-${width}.png`) });
      }
    }
    console.log(`PASS ${width} / capability ${version}: attribution, CRM permission/search/paging/stale results, keyboard, switching/clear, save payload, submit validation, detail and mobile isolation.`);
    await context.close();
  }
  assert.deepEqual(errors, []);
} finally { await browser.close(); }
console.log('All session/business APIs mocked; no production data accessed.');
