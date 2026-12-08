import assert from 'node:assert/strict';
import { mkdir, writeFile } from 'node:fs/promises';
import { browser, open } from './finance-review-groups.browser.mjs';

const artifacts = process.env.EXPENSE_TEST_ARTIFACT_DIR;
if (artifacts) await mkdir(artifacts, { recursive: true });
const results = []; let lastPage;
const directory = { employees: [
  { userId: 'reviewer', name: '隔离复审员', departments: [{ deptId: 'd1', name: '产品部' }] },
  { userId: 'colleague', name: '隔离同事', departments: [{ deptId: 'd1', name: '产品部' }] },
] };
const project = { id: 'p2', name: '安装项目', bearers: [{ id: 'colleague', name: '隔离同事' }] };
async function amend({ body, item }) {
  if (body.editField === 'project') {
    assert.deepEqual(body.items[0], { projectId: 'p2' });
    Object.assign(item, { projectId: project.id, projectName: project.name, projectBearers: project.bearers });
  } else {
    assert.equal(body.editField, 'accountingBearers');
    assert.deepEqual(Object.keys(body.items[0]), ['accountingDepartment']);
    item.accountingDepartment = { ...item.accountingDepartment, ...body.items[0].accountingDepartment };
  }
}
try {
  const seed = await open(1440); const items = structuredClone(seed.stored.items); await seed.context.close();
  items[0].accountingDepartment.bearers = [
    { id: 'reviewer', name: '隔离复审员', departmentId: 'd1', departmentName: '产品部', amount: 60 },
    { id: 'colleague', name: '隔离同事', departmentId: 'd1', departmentName: '产品部', amount: 40 },
  ];
  Object.assign(items[2], { expenseAttribution: 'project', projectId: 'p1', projectName: '海安项目',
    projectBearers: [{ id: 'reviewer', name: '隔离复审员' }] });
  for (const [width, node, status, label] of [[1440, 'finance-review', 'finance', '财务复审'],
    [1024, 'finance', 'finance', '财务初审'], [1440, 'payment', 'payment', '付款确认']]) {
    const env = await open(width, node, status, true, 'standard', { claim: { items: structuredClone(items) }, directory, amend });
    const { page } = env; lastPage = page;
    await page.route('**/api/maijie-expense/projects?**', route => route.fulfill({ json: { items: [project], total: 1, hasNext: false } }));
    const before = structuredClone(env.stored.items);
    const table = page.getByRole('table', { name: `${label}费用类型汇总`, exact: true });
    const trigger = table.getByRole('button', { name: '修改高铁票的费用承担人', exact: true });
    await trigger.focus(); await trigger.press('Enter');
    const list = page.getByRole('dialog', { name: '高铁票 · 费用承担人', exact: true }); await list.waitFor();
    assert.equal(await list.locator('tbody tr').count(), 20);
    await list.getByRole('button', { name: '修改第1条费用的费用承担人', exact: true }).click();
    const editor = page.getByRole('dialog', { name: '修改费用承担人', exact: true }); await editor.waitFor();
    assert.equal(await editor.getByRole('combobox', { name: '产品部承担人隔离同事', exact: true }).count(), 1);
    await editor.getByRole('spinbutton', { name: '隔离复审员的承担金额', exact: true }).fill('70');
    assert.equal(await editor.getByRole('button', { name: '保存此项', exact: true }).isDisabled(), true);
    assert.equal(env.writes.length, 0, 'Reject allocations that do not match the reimbursement');
    await editor.getByRole('spinbutton', { name: '隔离同事的承担金额', exact: true }).fill('30');
    await editor.press('Escape');
    await page.getByRole('alertdialog', { name: '是否放弃修改', exact: true }).getByRole('button', { name: '继续编辑', exact: true }).click();
    assert.equal(await editor.getByRole('spinbutton', { name: '隔离同事的承担金额', exact: true }).inputValue(), '30');
    env.failNext(); await editor.getByRole('button', { name: '保存此项', exact: true }).click();
    await editor.getByText(/隔离保存失败/).waitFor();
    assert.equal(await editor.getByRole('spinbutton', { name: '隔离复审员的承担金额', exact: true }).inputValue(), '70');
    await editor.getByRole('button', { name: '保存此项', exact: true }).click(); await editor.waitFor({ state: 'hidden' });
    assert.match(await list.getByRole('row', { name: '第1条费用', exact: true }).innerText(), /隔离复审员 ¥70.00[\s\S]*隔离同事 ¥30.00/);
    await list.getByRole('button', { name: '修改第3条费用的费用承担人', exact: true }).click();
    const projectEditor = page.getByRole('dialog', { name: '修改工程项目', exact: true }); await projectEditor.waitFor();
    await projectEditor.getByRole('combobox', { name: '工程项目', exact: true }).click();
    await page.getByRole('option', { name: /安装项目/ }).click();
    await projectEditor.getByRole('button', { name: '保存此项', exact: true }).click(); await projectEditor.waitFor({ state: 'hidden' });
    assert.match(await list.getByRole('row', { name: '第3条费用', exact: true }).innerText(), /安装项目 · 隔离同事 ¥100.00/);
    await list.getByRole('navigation', { name: '汇总字段明细分页', exact: true }).getByRole('button', { name: '下一页', exact: true }).click();
    await list.getByRole('button', { name: '修改第22条费用的费用承担人', exact: true }).click();
    await editor.waitFor(); await editor.getByRole('button', { name: '取消', exact: true }).click();
    await list.getByRole('button', { name: '关闭汇总字段编辑', exact: true }).click(); await list.waitFor({ state: 'hidden' });
    await page.waitForFunction(el => document.activeElement === el, await trigger.elementHandle());
    assert.match(await trigger.innerText(), /安装项目 · 隔离同事\s+¥100.00/);
    assert.match(await trigger.innerText(), /产品部 · 隔离同事\s+¥30.00/);
    for (const key of ['amount', 'invoiceAmount', 'accountingSubject', 'category', 'date']) assert.equal(env.stored.items[0][key], before[0][key]);
    for (let index = 0; index < before.length; index++) if (![0, 2].includes(index)) assert.deepEqual(env.stored.items[index], before[index]);
    assert.equal(env.writes.length, 3); assert.deepEqual(env.errors, []);
    if (artifacts) await page.screenshot({ path: `${artifacts}/${node}-${width}.png` });
    results.push({ width, node, independentSave: true, allocationValidation: true, projectMapping: true, dirtyAndFailure: true, paginationAndFocus: true });
    await env.context.close();
  }
  for (const [width, editable] of [[1440, false], [390, true]]) {
    const env = await open(width, 'finance-review', 'finance', editable, 'standard', { claim: { items: structuredClone(items) }, directory });
    lastPage = env.page;
    assert.equal(await env.page.getByRole('button', { name: '修改高铁票的费用承担人', exact: true }).count(), 0);
    assert.deepEqual(env.errors, []); assert.equal(env.writes.length, 0);
    results.push({ width, editable, readOnlyOrMobileUnchanged: true }); await env.context.close();
  }
  console.log(JSON.stringify(results));
  if (artifacts) await writeFile(`${artifacts}/results.json`, JSON.stringify(results, null, 2));
} catch (error) {
  if (artifacts && lastPage && !lastPage.isClosed()) {
    await lastPage.screenshot({ path: `${artifacts}/failure.png` }); await writeFile(`${artifacts}/failure.html`, await lastPage.content());
  }
  throw error;
} finally { await browser.close(); }
