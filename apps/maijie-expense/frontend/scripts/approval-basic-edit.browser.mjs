import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { mkdir } from 'node:fs/promises';
import { EXPENSE_CATEGORY_DEFINITIONS, INVOICE_TITLES } from '../src/data/expenseSeed.js';

const { chromium } = createRequire(import.meta.url)(process.env.PLAYWRIGHT_MODULE || 'playwright');
const origin = process.env.EXPENSE_TEST_ORIGIN || 'http://127.0.0.1:22871';
const artifacts = process.env.EXPENSE_TEST_ARTIFACT_DIR;
if (artifacts) await mkdir(artifacts, { recursive: true });
const session = { sessionId: 'basic-test', userId: 'reviewer', name: '隔离审核员', canUseSystemAdmin: true, canManageApp: true };
const company = INVOICE_TITLES[0];
const department = { deptId: 'product', name: '产品部', managerUserIds: ['reviewer'] };
const employees = [{ userId: 'applicant', name: '申请人', departments: [department] },
  { userId: 'reviewer', name: '隔离审核员', departments: [department] }];
const base = { id: 'basic-test', recordId: 991, revision: 1, claimNumber: 'BASIC-TEST', company: company.name, companyId: String(company.id),
  applicant: '申请人', applicantId: 'applicant', department: '产品部', departmentId: 'product', bearer: '隔离审核员', bearerDepartment: '产品部',
  recipients: [{ id: 'applicant', name: '申请人' }], expenseStartDate: '2026-11-16', expenseEndDate: '2026-11-18', travelDays: 3,
  reason: '基本信息编辑验证', note: '原始备注', date: '2026-11-18', amount: 10, status: 'finance', currentNode: '财务初审', currentNodeId: 'finance',
  submissionRound: 1, canApprove: true, comments: [], timeline: [{ id: 'finance', label: '财务初审', type: 'approval', owner: '隔离审核员', state: 'current' }], matterGroups: [], approvalBasicEditVersion: 1,
  approvalItemEditSupported: true, approvalFinanceEditVersion: 1, expenseAccountingDepartmentVersion: 1,
  itemReviewSupported: true, itemReviewBatchSupported: true,
  items: [{ id: '1', stableId: 'item-1', category: '其他', requiresInvoice: false, description: '隔离费用', date: '2026-11-18',
    amount: 10, invoiceAmount: 0, deductibleTax: 0, cashSubject: 'cash', expenseAttribution: 'department', receiptFiles: [], supplementFiles: [], routeFiles: [],
    reviewItemVersion: 'v1', review: { reviewed: true, version: 1 } }] };
const errors = [];
const browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH,
  args: ['--no-proxy-server', '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'] });
let lastPage;
try {
  for (const width of [2560, 1920, 1440, 1024, 390]) {
    let stored = structuredClone(base), fail = true, held = null, holdNext = false, itemFailure = 0;
    const writes = [];
    const context = await browser.newContext({ viewport: { width, height: width === 390 ? 844 : 960 }, locale: 'zh-CN' });
    await context.addInitScript(value => sessionStorage.setItem('mj_program_login_session', JSON.stringify(value)), session);
    await context.route('**/api/**', async route => {
      const request = route.request(), path = new URL(request.url()).pathname;
      let data = { ok: true, items: [], data: [], count: 0 };
      if (!['GET', 'HEAD'].includes(request.method()) && !path.includes('/session')) {
        if (path === '/api/maijie-expense/approvals/991/items/1/amend') {
          const body = JSON.parse(request.postData().match(/name="payload"\r?\n\r?\n([\s\S]*?)\r?\n--/)[1]);
          writes.push(body);
          if (itemFailure) return route.fulfill({ status: itemFailure, json: { error: itemFailure === 409 ? '单据版本已变化，请重新核对' : '模拟费用保存失败' } });
          assert.equal(body.revision, stored.revision);
          stored = { ...stored, revision: stored.revision + 1,
            matterGroups: body.newMatterGroup ? [...stored.matterGroups, body.newMatterGroup] : stored.matterGroups,
            items: stored.items.map(item => String(item.id) === String(body.items[0].id)
              ? { ...item, ...body.items[0], reviewItemVersion: `v${stored.revision + 1}` } : item) };
          return route.fulfill({ json: { ok: true, item: stored } });
        }
        assert.equal(path, '/api/maijie-expense/approvals/991/basic/amend', 'no real writes or approval actions');
        const body = request.postDataJSON(); writes.push(body);
        if (holdNext) { await new Promise(resolve => { held = resolve; }); holdNext = false; }
        if (fail) return route.fulfill({ status: 500, json: { error: '模拟保存失败，输入已保留' } });
        assert.equal(body.revision, stored.revision);
        stored = { ...stored, ...body.basic, revision: stored.revision + 1,
          travelDays: (Date.parse(body.basic.expenseEndDate) - Date.parse(body.basic.expenseStartDate)) / 86400000 + 1,
          items: stored.items.map(item => ({ ...item, cashSubject: body.basic.cashSubject, review: { reviewed: false, version: 1 } })),
          comments: [{ role: '财务初审', author: '隔离审核员', time: '2026-11-20T06:00:00Z', type: '修改基本信息', text: '修改报销基本信息',
            changes: { fields: [{ field: 'note', label: '申报备注', before: '原始备注', after: body.basic.note }] } }] };
        return route.fulfill({ json: { ok: true, item: stored } });
      }
      if (path.includes('/session')) data = { ok: true, ...session };
      else if (path.endsWith('/directory')) data = { ok: true, departments: [department], employees, orgRevision: 1 };
      else if (path.endsWith('/expense-categories')) data = { ok: true, data: EXPENSE_CATEGORY_DEFINITIONS, expenseCategoryCatalogVersion: 1 };
      else if (path.endsWith('/invoice-titles')) data = { ok: true, data: INVOICE_TITLES };
      else if (path.endsWith('/opportunities')) data = { ok: true, items: [{ id: 'project-test', name: '隔离测试项目' }], total: 1, hasNext: false };
      else if (path.endsWith('/approvals')) data = { ok: true, items: [stored], count: 1 };
      else if (path.endsWith('/claims/991')) data = { ok: true, item: stored };
      await route.fulfill({ json: data });
    });
    const page = await context.newPage(); lastPage = page;
    page.setDefaultTimeout(12000);
    page.on('pageerror', error => errors.push(error.message));
    page.on('console', msg => { if (msg.type() === 'warning' && /was accessed during render|Runtime directive used/.test(msg.text())) errors.push(msg.text()); });
    const open = async () => {
      await page.goto(origin + '/maijie-expense/approvals/');
      await page.getByRole('button', { name: '打开BASIC-TEST审批详情', exact: true }).click();
      await page.getByRole('heading', { name: width < 768 ? '报销基本信息' : '报销基础信息', exact: true }).waitFor();
    };
    await open();
    if (width === 390) {
      assert.equal(await page.getByRole('button', {name: '修改备注说明', exact: true}).count(), 0);
      assert.match(await page.locator('.expense-detail-facts').innerText(), /费用承担人/);
      if (artifacts) await page.screenshot({path: `${artifacts}/mobile-${width}.png`});
      await context.close(); continue;
    }
    const facts = page.locator('.expense-basic-readonly');
    const originalFacts = await facts.innerText();
    const layout = await facts.evaluate(grid => {
      const bounds = grid.getBoundingClientRect();
      const cells = [...grid.querySelectorAll('[data-field]')];
      return {
        labels: cells.map(cell => cell.querySelector('dt').textContent),
        bordered: cells.every(cell => getComputedStyle(cell.querySelector('dd')).borderTopWidth === '1px'),
        fits: cells.every(cell => cell.getBoundingClientRect().right <= bounds.right && cell.scrollWidth <= cell.clientWidth + 1),
        firstRow: cells.slice(1, 3).every(cell => Math.abs(cell.getBoundingClientRect().top - cells[0].getBoundingClientRect().top) < 1),
      };
    });
    assert.deepEqual(layout, { labels: ['报销事由', '现金科目', '公司抬头', '所在部门', '申报人', '收款人', '费用开始日期', '费用结束日期', '出差天数', '备注说明（选填）'], bordered: true, fits: true, firstRow: true });
    assert.equal(await facts.locator('input,textarea,[role="combobox"]').count(), 0, 'approval starts in submitted view style');
    assert.equal(await page.getByRole('button', {name: '保存基本信息', exact: true}).count(), 0);
    assert.equal(await page.getByRole('button', {name: '保存修改', exact: true}).count(), 0);
    assert.equal(await page.getByRole('textbox', {name: '第1条费用的费用说明', exact: true}).count(), 0);
    if (artifacts) await page.locator('.expense-basic-info').screenshot({path: `${artifacts}/readonly-${width}.png`});
    const openBasic = async label => {
      await page.getByRole('button', {name: `修改${label}`, exact: true}).click();
      const dialog = page.getByRole('dialog', {name: `修改${label}`, exact: true});
      await dialog.waitFor(); return dialog;
    };
    let dialog = await openBasic('备注说明');
    if (width === 1440) {
      const bounds = await dialog.boundingBox(), inside = [bounds.x + 30, bounds.y + 20], outside = [5, 5];
      for (const [start, end] of [[inside, outside], [outside, inside]]) {
        await page.mouse.move(...start); await page.mouse.down(); await page.mouse.move(...end, { steps: 4 }); await page.mouse.up();
        assert.equal(await dialog.isVisible(), true, 'cross-boundary drag preserves field dialog');
      }
      const closeField = dialog.getByRole('button', { name: '关闭备注说明编辑', exact: true });
      await closeField.focus(); await page.keyboard.press('Shift+Tab');
      assert.equal(await dialog.getByRole('button', { name: '取消', exact: true }).evaluate(el => el === document.activeElement), true);
      await page.keyboard.press('Tab'); assert.equal(await closeField.evaluate(el => el === document.activeElement), true);
      await page.mouse.click(...outside); await dialog.waitFor({ state: 'detached' });
      dialog = await openBasic('备注说明');
    }
    await dialog.getByRole('textbox', {name: '备注说明', exact: true}).fill('未保存的新备注');
    await dialog.getByText('是否保存对“备注说明”的修改？', {exact: true}).waitFor();
    assert.equal(writes.length, 0, 'change does not write before confirmation');
    assert.equal(await page.locator('.expense-detail-drawer').getAttribute('inert'), '');
    assert.equal(await page.evaluate(() => !window.dispatchEvent(new Event('beforeunload', {cancelable: true}))), true);
    await dialog.getByRole('button', {name: '不保存', exact: true}).click();
    await dialog.waitFor({state: 'detached'});
    assert.equal(await facts.innerText(), originalFacts);
    assert.equal(writes.length, 0);
    assert.equal(await page.getByRole('button', {name: '修改备注说明', exact: true}).evaluate(el => el === document.activeElement), true);
    dialog = await openBasic('备注说明');
    await dialog.getByRole('textbox', {name: '备注说明', exact: true}).fill('审核补充备注');
    await dialog.getByRole('button', {name: '保存此项', exact: true}).click();
    await dialog.getByRole('alert').filter({hasText:'模拟保存失败'}).waitFor();
    assert.equal(await dialog.getByRole('textbox', {name:'备注说明', exact:true}).inputValue(), '审核补充备注');
    const firstKey=writes[0].operationKey;
    fail=false; holdNext=true;
    await dialog.getByRole('button', {name:'保存此项', exact:true}).click();
    await dialog.getByRole('button', {name:'保存中…', exact:true}).waitFor();
    assert.equal(await dialog.getByRole('button', {name:'不保存', exact:true}).isDisabled(), true);
    assert.equal(writes[1].operationKey, firstKey);
    held(); await dialog.waitFor({state:'detached'});
    assert.equal(stored.note, '审核补充备注');
    assert.equal(stored.reason, base.reason, 'saving one field preserves other values');
    assert.equal(stored.revision, 2);
    dialog = await openBasic('费用结束日期');
    await dialog.getByLabel('费用结束日期', {exact:true}).fill('2026-11-20');
    await dialog.getByText('出差天数：5', {exact:true}).waitFor();
    await dialog.getByRole('button', {name:'保存此项', exact:true}).click();
    await dialog.waitFor({state:'detached'});
    assert.equal(stored.travelDays, 5); assert.equal(stored.revision, 3);
    dialog = await openBasic('现金科目');
    await dialog.getByRole('button', {name:'现金科目', exact:true}).click();
    await page.getByRole('option', {name:'CMB', exact:true}).click();
    await dialog.getByRole('button', {name:'保存此项', exact:true}).click();
    await dialog.waitFor({state:'detached'}); assert.equal(stored.cashSubject, 'mj-cmb');
    dialog = await openBasic('收款人');
    await dialog.getByRole('button', {name:'收款人', exact:true}).click();
    const picker=page.getByRole('dialog', {name:'选择收款人',exact:true});
    await picker.getByRole('button', {name:/选择隔离审核员/}).click();
    await picker.waitFor({state:'detached'});
    await dialog.getByRole('button', {name:'保存此项', exact:true}).click();
    await dialog.waitFor({state:'detached'}); assert.deepEqual(stored.recipients.map(x=>x.id), ['reviewer']);
    dialog = await openBasic('报销事由');
    await dialog.getByRole('textbox', {name:'报销事由',exact:true}).fill('尚未保存');
    await dialog.getByRole('textbox', {name:'报销事由',exact:true}).press('Escape');
    await page.getByRole('button', {name:'继续编辑',exact:true}).click();
    assert.equal(await dialog.getByRole('textbox', {name:'报销事由',exact:true}).inputValue(), '尚未保存');
    await dialog.getByRole('button', {name:'不保存',exact:true}).click();
    await dialog.waitFor({state:'detached'});
    await page.getByRole('button', {name:'修改第1条费用的费用说明',exact:true}).click();
    dialog=page.getByRole('dialog',{name:'修改费用说明',exact:true});
    await dialog.getByRole('textbox',{name:'费用说明',exact:true}).fill('逐项保存的费用');
    const beforeItemRevision=stored.revision;
    if (artifacts) await dialog.screenshot({path:`${artifacts}/confirm-field-${width}.png`});
    await dialog.getByRole('button',{name:'保存此项',exact:true}).click();
    await dialog.waitFor({state:'detached'});
    assert.equal(stored.items[0].description,'逐项保存的费用');
    assert.equal(stored.revision,beforeItemRevision+1);
    assert.equal(writes.at(-1).items.length,1);
    await page.getByRole('button',{name:'查看第1条费用详情',exact:true}).click();
    const detail=page.getByRole('dialog',{name:'费用明细详情',exact:true});
    await detail.waitFor();
    const expenseInfo = detail.getByRole('region', {name:'费用信息',exact:true});
    const grid = expenseInfo.locator('.expense-section-fields');
    const detailLayout = await grid.evaluate(root => {
      const bounds = root.getBoundingClientRect();
      const rows = new Map();
      const fields = [...root.children];
      for (const cell of fields) {
        const {top, left, right} = cell.getBoundingClientRect();
        const key = Math.round(top);
        const row = rows.get(key) || {left, right};
        row.left = Math.min(row.left, left);
        row.right = Math.max(row.right, right);
        rows.set(key, row);
      }
      const description = root.querySelector('.expense-description-detail').getBoundingClientRect();
      return {
        bordered: fields.length >= 4 && fields.every(cell => getComputedStyle(cell).borderTopWidth === '1px'),
        filled: [...rows.values()].every(row => Math.abs(row.left - bounds.left) < 2 && Math.abs(row.right - bounds.right) < 2),
        descriptionFullWidth: Math.abs(description.width - bounds.width) < 2,
      };
    });
    assert.deepEqual(detailLayout, {bordered:true, filled:true, descriptionFullWidth:true}, 'approval expense fields fit in bordered rows');
    if (artifacts) await expenseInfo.screenshot({path: artifacts + '/expense-info-' + width + '.png'});
    assert.equal(await detail.getByRole('button',{name:'保存修改',exact:true}).count(),0);
    await detail.getByRole('button',{name:'修改费用说明',exact:true}).click();
    dialog=page.getByRole('dialog',{name:'修改费用说明',exact:true});
    await dialog.getByRole('textbox',{name:'费用说明',exact:true}).fill('详情逐项修改');
    await dialog.getByRole('button',{name:'保存此项',exact:true}).click();
    await dialog.waitFor({state:'detached'});
    assert.equal(stored.items[0].description,'详情逐项修改');
    await detail.getByRole('button',{name:'关闭费用明细详情',exact:true}).click();
    await detail.waitFor({state:'detached'});
    await page.getByRole('button',{name:'关闭详情',exact:true}).click();
    stored={...stored,canApprove:false,canAmend:true,alreadyHandledByMe:true};
    await open();
    dialog=await openBasic('备注说明');
    await dialog.getByRole('textbox',{name:'备注说明',exact:true}).fill('管理员逐项修改');
    await dialog.getByRole('button',{name:'保存此项',exact:true}).click();
    await dialog.waitFor({state:'detached'}); assert.equal(stored.note,'管理员逐项修改');
    await page.getByRole('button',{name:'关闭详情',exact:true}).click();
    if (width === 1440) {
      stored = { ...stored, approvalItemMatterGroupCreateSupported: true, items: [
        { ...stored.items[0], requiresInvoice: true, invoiceType: '增值税普通发票', invoiceAmount: 10, amountWithoutTax: 9, taxAmount: 1 },
        { ...structuredClone(base.items[0]), id: '2', stableId: 'item-2', description: '保持原样的第二行' },
      ] };
      const unchanged = structuredClone(stored.items[1]);
      await open();
      const openItem = async label => {
        await page.getByRole('button', { name: `修改第1条费用的${label}`, exact: true }).click();
        const field = page.getByRole('dialog', { name: `修改${label}`, exact: true });
        await field.waitFor(); return field;
      };
      dialog = await openItem('抵扣税额');
      await dialog.getByRole('spinbutton', { name: '抵扣税额', exact: true }).fill('0.65');
      itemFailure = 500;
      await dialog.getByRole('button', { name: '保存此项', exact: true }).click();
      await dialog.getByRole('alert').filter({ hasText: '模拟费用保存失败' }).waitFor();
      const itemKey = writes.at(-1).operationKey;
      itemFailure = 0;
      await dialog.getByRole('button', { name: '保存此项', exact: true }).click();
      await dialog.waitFor({ state: 'detached' });
      assert.equal(writes.at(-1).operationKey, itemKey);
      assert.equal(stored.items[0].approvalAmounts.deductibleTax, 0.65);
      assert.deepEqual(stored.items[1], unchanged, 'saving one row never overwrites another row');

      dialog = await openItem('财务核算部门');
      await dialog.getByRole('combobox', { name: '财务核算部门', exact: true }).click();
      await page.getByRole('option', { name: '项目费用', exact: true }).click();
      await dialog.getByRole('combobox', { name: '工程项目', exact: true }).click();
      await page.getByRole('option', { name: /隔离测试项目/ }).click();
      const beforeDepartmentSave = writes.length;
      assert.equal(stored.items[0].expenseAttribution, 'department');
      await dialog.getByRole('button', { name: '保存此项', exact: true }).click();
      await dialog.waitFor({ state: 'detached' });
      assert.equal(writes.length, beforeDepartmentSave + 1, 'dependent attribution and project save together');
      assert.equal(stored.items[0].expenseAttribution, 'project');
      assert.equal(stored.items[0].projectId, 'project-test');

      for (const saveGroup of [false, true]) {
        dialog = await openItem('事项分组');
        await dialog.getByRole('button', { name: '事项分组', exact: true }).click();
        await page.getByRole('option', { name: '新建分组', exact: true }).click();
        const group = page.getByRole('dialog', { name: '创建事项分组', exact: true });
        await group.getByRole('textbox', { name: '事项名称', exact: true }).fill(saveGroup ? '已保存事项' : '放弃的事项');
        await group.getByRole('button', { name: '创建事项', exact: true }).click();
        await group.waitFor({ state: 'detached' });
        assert.equal(stored.matterGroups.length, 0, 'creating a group remains local until the field is confirmed');
        await dialog.getByRole('button', { name: saveGroup ? '保存此项' : '不保存', exact: true }).click();
        await dialog.waitFor({ state: 'detached' });
        assert.equal(stored.matterGroups.length, saveGroup ? 1 : 0);
      }
      assert.equal(stored.matterGroups[0].name, '已保存事项');
      assert.equal(stored.items[0].matterGroupId, stored.matterGroups[0].id);
      assert.deepEqual(stored.items[1], unchanged);
      dialog = await openItem('费用说明');
      await dialog.getByRole('textbox', { name: '费用说明', exact: true }).fill('版本冲突也保留输入');
      itemFailure = 409;
      await dialog.getByRole('button', { name: '保存此项', exact: true }).click();
      await dialog.getByRole('alert').filter({ hasText: '单据版本已变化' }).waitFor();
      assert.equal(await dialog.getByRole('textbox', { name: '费用说明', exact: true }).inputValue(), '版本冲突也保留输入');
      await dialog.getByRole('button', { name: '不保存', exact: true }).click();
      await dialog.waitFor({ state: 'detached' });
      itemFailure = 0;
      await page.getByRole('button', { name: '关闭详情', exact: true }).click();
    }
    stored.canAmend=false; await open();
    assert.equal(await page.getByRole('button',{name:'修改备注说明',exact:true}).count(),0);
    assert.equal(await page.getByRole('button',{name:'修改第1条费用的费用说明',exact:true}).count(),0);
    assert.equal(await facts.locator('input,textarea').count(),0);
    await context.close();
  }
  assert.deepEqual(errors,[]);
  console.log('Per-field approval editing passed: 2560/1920/1440/1024 and mobile390; view-first, explicit per-field save/cancel, retries, current revisions, menus, detail editing, permissions, focus and dirty protection.');
} catch(error) {
  if(artifacts && lastPage && !lastPage.isClosed()) await lastPage.screenshot({path:`${artifacts}/failure.png`,fullPage:true});
  throw error;
} finally { await browser.close(); }
