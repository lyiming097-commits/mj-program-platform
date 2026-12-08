import assert from 'node:assert/strict'
import { mkdtemp, mkdir, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright')
const output = process.env.MALL_TEST_OUTPUT ? resolve(process.env.MALL_TEST_OUTPUT) : await mkdtemp(join(tmpdir(), 'mall-reorder-'))
await mkdir(output, { recursive: true })
const server = process.env.MALL_FRONTEND_ORIGIN ? null : await createServer({
  root: process.env.MALL_FRONTEND_ROOT || fileURLToPath(new URL('../', import.meta.url)),
  cacheDir: join(output, 'vite-cache'), server: { host: '127.0.0.1', port: 0, hmr: false, watch: null },
})
await server?.listen()
const origin = process.env.MALL_FRONTEND_ORIGIN || `http://127.0.0.1:${server.httpServer.address().port}`
const browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH || undefined })
const results = []
const category = (child = 'display') => ({ group_key: 'equipment', group_name: '设备', child_key: child, child_name: child === 'display' ? '显示设备' : child === 'network' ? '网络设备' : '' })
const itemKey = id => `item:${id}`
const field = '_solution_manual_order'
function fixture(project) {
  const rows = Array.from({ length: 31 }, (_, i) => ({
    id: i + 1, product_id: 100 + i, lineage_key: `00000000-0000-4000-8000-${String(i + 1).padStart(12, '0')}`,
    product_name: `设备 ${String(i + 1).padStart(2, '0')}`, quantity: 1,
    classroom_type: project ? '教室一' : '', a1_unit_price: 100, cost_price: 100, unit_price: 200,
    actual_factory_unit_price: 200, dealer_unit_price: 200, bid_unit_price: 200,
    dealer_margin_rate: 0, budget_audit_margin_rate: 0, discount: 1, bid_adjustment: 0,
    snapshot_json: { name: `设备 ${String(i + 1).padStart(2, '0')}`, model: `MODEL-${i + 1}`, brand: '迈杰', unit: '台',
      category_path: ['自有产品', '设备', '显示产品'], classroom_category: category(i < 10 ? 'display' : 'network') },
  }))
  rows[2].snapshot_json = { ...rows[2].snapshot_json, name: '设备 02', model: 'MODEL-2', temp_product_id: 9003 }
  rows[2].product_id = null
  rows[4].snapshot_json = { ...rows[4].snapshot_json, option_parent: true, option_bundle_key: 'bundle-5' }
  rows[5].snapshot_json = { ...rows[5].snapshot_json, option_component: true, option_bundle_key: 'bundle-5', option_component_quantity: 1 }
  if (project) {
    for (const [id, key] of [[32, 'wiring-accessories'], [33, 'installation-debugging']]) {
      rows.push({ ...structuredClone(rows[0]), id, product_id: null, lineage_key: `00000000-0000-4000-8000-${String(id).padStart(12, '0')}`,
        snapshot_json: { name: key === 'wiring-accessories' ? '线材附件' : '安装调试', model: '定制', unit: '项', classroom_fixed_item: key,
          classroom_category: { group_key: 'system-integration', group_name: '系统集成', child_key: '', child_name: '' } } })
    }
    rows.push({ ...structuredClone(rows[0]), id: 101, lineage_key: '00000000-0000-4000-8000-000000000101', classroom_type: '教室二', snapshot_json: { ...rows[0].snapshot_json, name: '另一教室产品' } })
  }
  return rows
}

async function open({ project = false, template = false, scope = 'company', readOnly = false, pending = false, mobile = false, customItems = null, categoryConfigs = {} } = {}) {
  const context = await browser.newContext({ viewport: mobile ? { width: 390, height: 844 } : { width: 1440, height: 960 } })
  const page = await context.newPage()
  page.setDefaultTimeout(12000)
  const errors = [], writes = [], versions = [], exports = []
  page.on('pageerror', error => errors.push(error.message))
  page.on('console', msg => {if(msg.type()==='error') console.error('browser console',msg.text())})
  page.on('requestfailed', req => console.error('request failed',req.url(),req.failure()?.errorText))
  const initial = customItems || fixture(project)
  let draft = null, revision = 0, conflict = false, failSave = false
  let payload = { name: '产品排序隔离验收', items: structuredClone(initial), roomCounts: project ? { 教室一: 1, 教室二: 1 } : {},
    roomNumbers: {}, roomDiscounts: {}, roomCategoryConfigs: categoryConfigs, extraClassrooms: [], proposalDiscountPercent: 100,
    auxiliaryFees: { mode: 'manual', items: [] }, quoteTargets: {}, quoteUnits: [] }
  let solution = { id: 1, name: payload.name, version_no: 0, review_status: pending ? 'pending' : 'draft', created_by_id: 1,
    opportunity_id: 1, opportunity_order_type: project ? '项目销售' : '产品销售', discount: 1,
    items: structuredClone(initial), classroom_configs: project ? { 教室一: { count: 1, categories: categoryConfigs.教室一 }, 教室二: { count: 1 } } : {},
    public_auxiliary_fees: { revision: 1, auxiliary_fees: payload.auxiliaryFees } }
  const templateData = () => ({ id: 1, name: payload.name, scope, can_edit: !readOnly, business_type: project ? 'project' : 'product', payload })
  await page.route('**/*', route => new URL(route.request().url()).origin === origin ? route.continue() : route.abort())
  await page.route('**/api/**', async route => {
    const req = route.request(), path = new URL(req.url()).pathname
    if (!path.startsWith('/api/')) return route.continue()
    if (path === '/api/auth/session/validate') return route.fulfill({ json: { userId: 'reorder-test', name: '隔离验收', sessionId: 'isolated', canUseSystemAdmin: false } })
    const endpoint = path.replace('/api/maijie-mall', '')
    let data = []
    if (endpoint === '/auth/me') data = { id: 1, name: '隔离验收', roles: readOnly ? [] : ['admin'], permissions: readOnly ? ['opportunity.menu', 'solution.view'] : ['*'] }
    else if (endpoint === '/opportunities/1') data = { id: 1, name: '排序验收项目', order_type: solution.opportunity_order_type, owner_id: 1 }
    else if (/^\/solutions\/\d+$/.test(endpoint)) data = solution
    else if (endpoint === '/solution-templates/1') {
      if (req.method() === 'PUT') { payload = structuredClone(req.postDataJSON().payload); draft = null; revision++ }
      data = templateData()
    } else if (endpoint.endsWith('/working-draft')) {
      if (req.method() === 'PUT') {
        if (conflict || failSave) return route.fulfill({ status: conflict ? 409 : 503, json: { success: false, code: conflict ? 'WORKING_DRAFT_CONFLICT' : 'NETWORK_ERROR', message: '模拟保存失败' } })
        draft = structuredClone(req.postDataJSON()); revision++; writes.push(structuredClone(draft))
      }
      data = draft ? { payload: draft, revision: String(revision) } : template ? { payload: null, revision: String(revision) } : null
    } else if (endpoint.endsWith('/auxiliary-fees')) data = solution.public_auxiliary_fees
    else if (endpoint.endsWith('/versions') && req.method() === 'POST') {
      const body = req.postDataJSON(); versions.push(structuredClone(body))
      solution = { ...solution, ...body, id: 2, version_no: 1, items: body.items.map((row, i) => ({ ...row, id: i + 201 })) }
      draft = null; revision++; data = solution
    } else if (/^\/exports\/(solutions|solution-templates)\/\d+$/.test(endpoint)) {
      const templateExport = endpoint.startsWith('/exports/solution-templates/')
      if (templateExport !== template) return route.fulfill({ status: 404, json: { success: false, code: 'NOT_FOUND', message: '导出对象类型错误' } })
      if (new URL(req.url()).searchParams.get('_draft_revision') !== String(revision)) return route.fulfill({ status: 409, json: { success: false, code: 'WORKING_DRAFT_CONFLICT', message: '导出草稿版本不匹配' } })
      exports.push({ url: req.url(), items: structuredClone(draft?.items || payload.items) })
      return route.fulfill({ headers: { 'content-type': 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet', 'content-disposition': 'attachment; filename="order-test.xlsx"' }, body: 'isolated export contract' })
    }
    return route.fulfill({ json: { success: true, data } })
  })
  await page.goto(`${origin}/maijie-mall/#${template ? `/solution-templates/1/edit?tab=${scope}` : '/opportunity/1/solution/1'}`)
  const ready = async () => {
    await page.locator('.working-draft-status').getByText('工作草稿已保存', { exact: true }).waitFor({ timeout: 60000 })
    if (project && !await page.locator('.solution-table').count()) await page.locator('.classroom-overview-table').getByText('教室一', { exact: true }).click()
    await page.locator('.solution-table').waitFor()
  }
  try { await ready() } catch (error) { console.error({errors, body:(await page.locator('body').innerText()).slice(0,1800)}); await page.screenshot({path:join(output,`open-${scope}-${project}.png`)}); await context.close(); throw error }
  return { page, context, project, template, scope, errors, initial, writes, versions, exports, ready,
    draft: () => draft, payload: () => payload, conflict: value => { conflict = value }, failSave: value => { failSave = value } }
}
const rows = x => x.page.locator('.solution-table .el-table__body tr:not(.solution-category-row)')
const product = (x, id) => x.page.locator(`.solution-table .item-product[data-solution-sort-key="${itemKey(id)}"]`)
const handle = (x, id) => product(x, id).getByRole('button', { name: /^移动产品：/ })
const title = (x, text) => x.page.locator('.solution-table .classroom-inline-category-row').filter({ hasText: text }).first()
const order = x => rows(x).locator('.item-product').evaluateAll(nodes => nodes.map(node => node.dataset.solutionSortKey))
const sortButton = x => x.page.getByRole('button', { name: /^(排序|完成排序)$/ })
async function fullOrder(x) {
  const pager = x.page.locator('.solution-table-pagination .el-pager li.number')
  if (!await pager.count()) return order(x)
  const current = await pager.evaluateAll(nodes => nodes.findIndex(node => node.classList.contains('is-active')))
  const pageCount = await pager.count()
  const ordered = []
  for (let index = 0; index < pageCount; index++) {
    await pager.nth(index).click()
    ordered.push(...await order(x))
  }
  await pager.nth(current).click()
  return ordered
}
async function alignEditor(x) {
  await x.page.locator('.classroom-detail-panel').evaluate(panel => {
    const wrap = panel.closest('.el-drawer__body')
    wrap.scrollTop += panel.getBoundingClientRect().top - wrap.getBoundingClientRect().top
  })
}
async function poll(check, message) {
  for (let i = 0; i < 100; i++) { if (await check()) return; await new Promise(resolve => setTimeout(resolve, 50)) }
  throw new Error(message)
}
async function saved(x, condition = () => true) {
  await poll(() => x.draft() && condition(x.draft()), '工作草稿未保存预期顺序')
  await x.page.locator('.working-draft-status').getByText('工作草稿已保存', { exact: true }).waitFor()
}
async function drag(x, id, target, position = 'after', physical = false) {
  const source = handle(x, id)
  if (physical) {
    if (process.env.MALL_REORDER_DEBUG) await x.page.evaluate(() => {
      window.reorderEvents = []
      for (const type of ['dragstart', 'dragover', 'drop', 'dragend']) document.addEventListener(type, event => {
        const key = event.target.closest('tr')?.querySelector('[data-solution-sort-key]')?.dataset.solutionSortKey
        window.reorderEvents.push({ type, key, x: event.clientX, y: event.clientY })
      }, true)
    })
    await target.scrollIntoViewIfNeeded()
    if (process.env.MALL_REORDER_DEBUG) {
      await source.scrollIntoViewIfNeeded()
      console.log('source', await source.evaluate(node => {
        const box=node.getBoundingClientRect()
        return {html:node.outerHTML, box:box.toJSON(), hit:document.elementFromPoint(box.x+box.width/2,box.y+box.height/2)?.outerHTML.slice(0,600)}
      }))
      await x.page.screenshot({path:join(output, 'before-drag.png')})
    }
    const box = await target.boundingBox()
    await source.dragTo(target, { targetPosition: { x: Math.min(60, box.width / 2), y: position === 'before' ? 2 : box.height - 2 } })
    if (process.env.MALL_REORDER_DEBUG) console.log(await x.page.evaluate(() => window.reorderEvents))
    return
  }
  const dataTransfer = await x.page.evaluateHandle(() => new DataTransfer())
  await source.dispatchEvent('dragstart', { dataTransfer })
  await target.scrollIntoViewIfNeeded()
  const box = await target.boundingBox()
  const event = { dataTransfer, clientX: box.x + Math.min(60, box.width / 2), clientY: box.y + (position === 'before' ? 2 : box.height - 2) }
  await target.dispatchEvent('dragover', event)
  await target.dispatchEvent('drop', event)
  await source.dispatchEvent('dragend', { dataTransfer })
  await dataTransfer.dispose()
}
async function run(name, options, check) {
  if (process.env.MALL_REORDER_ONLY && !process.env.MALL_REORDER_ONLY.split(',').includes(name)) return
  let x
  try {
    x = await open(options); await check(x); assert.deepEqual(x.errors, [])
    results.push({ name, status: 'passed' })
  } catch (error) {
    if (x) await x.page.screenshot({ path: join(output, `${name}-failure.png`) })
    results.push({ name, status: 'failed', error: error.stack })
  } finally {
    await x?.context.close()
    await writeFile(join(output, 'results.json'), JSON.stringify(results, null, 2))
    console.log(JSON.stringify(results.at(-1)))
  }
}

try {
  const legacyChildren = ['display', 'console-control', 'sound-reinforcement', 'recording', 'network', 'special-equipment', 'special-equipment', 'standardized-exam', 'computer']
  const legacyNames = ['显示屏', '讲台', '音响', '录播主机', '交换机', '班牌屏', '门禁终端', '标考终端', '旧电脑']
  const legacyItems = legacyNames.map((name, index) => {
    const row = structuredClone(fixture(true)[0])
    return { ...row, id: index + 1, lineage_key: `taxonomy-${index}`, product_name: name,
      snapshot_json: { ...row.snapshot_json, name, model: `TAX-${index}`, [field]: index,
        classroom_category: category(legacyChildren[index]) } }
  })
  const categoryConfigs = { 教室一: [{ key: 'equipment', name: '设备', children: [
    { key: 'computer', name: '电脑设备' }, { key: 'special-equipment', name: '专用设备（班牌、门禁等）' },
    { key: 'standardized-exam', name: '标考系统' },
  ] }] }
  const fixed = fixture(true).filter(row => row.id >= 32).map(row => row.id === 101 ? row : ({
    ...row, a1_unit_price: 0, cost_price: 0, unit_price: 0, actual_factory_unit_price: 0, dealer_unit_price: 0, bid_unit_price: 0,
    snapshot_json: { ...row.snapshot_json, brand: '定制' },
  }))
  for (const options of [{ template: true, scope: 'company' }, { template: true, scope: 'personal' }, { template: false, scope: 'ordinary' }]) {
    await run(`taxonomy-${options.scope}`, { ...options, project: true, customItems: [...legacyItems, ...fixed], categoryConfigs }, async x => {
      const { page } = x
      for (const viewport of [{ width: 1440, height: 960 }, { width: 1920, height: 1080 }, { width: 1024, height: 768 }]) {
        await page.setViewportSize(viewport)
        await alignEditor(x)
        const labels = await page.locator('.solution-table .classroom-inline-category-row strong').allTextContents()
        assert.deepEqual(labels, ['通用设备', '未分类', '显示设备', '集控设备', '扩声设备', '录播设备', '网络设备', '专用设备', '班牌设备', '门禁设备', '标考设备', '系统集成', '家具', '环境建设'])
        const actual = await order(x)
        assert.equal(new Set(actual).size, 11, '旧分类产品、固定费用不漏行、不重复')
        assert.equal(actual.length, 11)
        for (const [id, label] of [[6, '班牌设备'], [7, '门禁设备'], [8, '标考设备'], [9, '未分类']]) {
          const previous = await product(x, id).locator('xpath=ancestor::tr/preceding-sibling::tr[contains(@class,"solution-category-row")][1]').innerText()
          assert.ok(previous.includes(label), `${id} 应归入 ${label}`)
        }
        await page.screenshot({ path: join(output, `taxonomy-${x.template ? x.scope : 'ordinary'}-${viewport.width}.png`) })
      }
      await page.setViewportSize({ width: 1440, height: 960 })
      await drag(x, 6, title(x, '门禁设备'))
      await saved(x, draft => draft.items.find(item => item.id === 6)?.snapshot_json.classroom_category.child_key === 'access-control')
      await page.reload(); await x.ready()
      assert.equal((await order(x)).length, 11)
      assert.equal(x.draft().items.find(item => item.id === 6).quantity, 1)
      await page.setViewportSize({ width: 390, height: 844 })
      await page.waitForFunction(() => document.querySelectorAll('.solution-item-drag-handle').length === 0)
      assert.equal(await page.locator('.solution-item-drag-handle').count(), 0)
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth))
      await page.screenshot({ path: join(output, `taxonomy-${x.template ? x.scope : 'ordinary'}-mobile.png`), fullPage: true })
    })
  }
  await run('taxonomy-empty-template', { template: true, project: true, customItems: fixed }, async x => {
    await x.page.setViewportSize({ width: 1920, height: 1080 }); await alignEditor(x)
    assert.equal((await order(x)).length, 2)
    await x.page.screenshot({ path: join(output, 'taxonomy-empty-template-1920.png') })
  })
  const scopes = [
    { template: true, scope: 'company', project: true }, { template: true, scope: 'company', project: false },
    { template: true, scope: 'personal', project: true }, { template: true, scope: 'personal', project: false },
    { template: false, project: true }, { template: false, project: false },
  ]
  for (const options of scopes.filter(value => !process.env.MALL_REORDER_SCOPE || `${value.template ? value.scope : 'ordinary'}-${value.project ? 'project' : 'product'}` === process.env.MALL_REORDER_SCOPE)) await run(`${options.template ? options.scope : 'ordinary'}-${options.project ? 'project' : 'product'}`, options, async x => {
    const { page } = x
    if (!x.project) assert.equal(await rows(x).count(), 20)
    assert.equal(await sortButton(x).count(), 0, '工具栏不保留排序／完成排序按钮')
    await handle(x, 1).waitFor({ state: 'visible' })
    assert.equal(await handle(x, 1).isEnabled(), true, '无需进入排序模式即可拖动')
    assert.ok(await handle(x, 1).getAttribute('aria-describedby'))
    await alignEditor(x)
    await page.screenshot({ path: join(output, `${options.template ? options.scope : 'ordinary'}-${x.project ? 'project' : 'product'}-default-handles.png`) })
    assert.equal(await handle(x, 6).count(), 0, '选配组件不能单独拖动')
    if (x.project) assert.equal(await handle(x, 32).count(), 0, '固定费用不能拖动')
    const beforeOther = structuredClone(x.initial.find(item => item.id === 101))
    await drag(x, 1, product(x, 3), 'after', true)
    await saved(x, draft => draft.items.find(item => item.id === 1)?.snapshot_json[field] > draft.items.find(item => item.id === 3)?.snapshot_json[field])
    const after = await order(x)
    assert.ok(after.indexOf(itemKey(1)) > after.indexOf(itemKey(3)))
    await handle(x, 2).focus(); await page.keyboard.press('Space'); await page.keyboard.press('ArrowDown'); await page.keyboard.press('Enter')
    await saved(x, draft => draft.items.find(item => item.id === 2)?.snapshot_json[field] > draft.items.find(item => item.id === 3)?.snapshot_json[field])
    assert.equal(await page.evaluate(() => document.activeElement?.dataset.solutionSortKey), itemKey(2), '键盘放置后恢复手柄焦点')
    assert.ok((await page.locator('.solution-sort-announcement').textContent()).includes('已移动'))
    if (x.project) {
      await drag(x, 5, title(x, '网络设备'))
      await saved(x, draft => draft.items.find(item => item.id === 5)?.snapshot_json.classroom_category.child_key === 'network')
      const draft = x.draft()
      assert.equal(draft.items.find(item => item.id === 6).snapshot_json.classroom_category.child_key, 'network')
      assert.equal(draft.items.findIndex(item => item.id === 6), draft.items.findIndex(item => item.id === 5) + 1)
      const other = draft.items.find(item => item.id === 101)
      assert.deepEqual(other.snapshot_json, beforeOther.snapshot_json)
      assert.equal(other.quantity, beforeOther.quantity)
      assert.equal(other.a1_unit_price, beforeOther.a1_unit_price)
      await drag(x, 3, title(x, '家具'))
      await saved(x, draft => draft.items.find(item => item.id === 3)?.snapshot_json.classroom_category.group_key === 'furniture')
      await drag(x, 3, title(x, '通用设备'))
      await saved(x, draft => draft.items.find(item => item.id === 3)?.snapshot_json.classroom_category.child_key === '')
      assert.ok(await title(x, '未分类').count())
    }
    assert.equal(await sortButton(x).count(), 0)
    const expected = await fullOrder(x)
    if (!x.project) assert.equal(await rows(x).count(), 20)
    await page.reload(); await x.ready()
    assert.deepEqual(await fullOrder(x), expected, '刷新保留完整明细顺序')
    for (const item of x.draft().items) {
      const original = x.initial.find(row => row.id === item.id)
      if (!original) continue // Existing editor may restore missing fixed fee rows.
      assert.equal(item.quantity, original.quantity, '排序不修改数量')
      assert.equal(item.a1_unit_price, original.a1_unit_price, '排序不修改价格')
      assert.deepEqual(item.snapshot_json.category_path, original.snapshot_json.category_path, '排序不修改商品档案分类')
    }
    for (const [width, height] of [[1440,960],[1920,1080],[1024,768]]) {
      await page.setViewportSize({ width, height })
      const footer = await page.locator('.summary-actions').boundingBox()
      assert.ok(Math.abs(footer.y + footer.height - height) < 2)
      assert.ok((await page.locator('.solution-table').boundingBox()).height >= 240)
    }
    await page.setViewportSize({ width: 1440, height: 960 })
    await page.locator('.classroom-detail-panel').evaluate(panel => {
      const wrap = panel.closest('.el-drawer__body'); wrap.scrollTop += panel.getBoundingClientRect().top - wrap.getBoundingClientRect().top
    })
    await page.locator('.solution-table .el-table__body-wrapper .el-scrollbar__wrap').evaluate(node => { node.scrollTop = 0; node.scrollLeft = 0 })
    await page.screenshot({ path: join(output, `${options.template ? options.scope : 'ordinary'}-${x.project ? 'project' : 'product'}-desktop.png`) })
    await page.setViewportSize({ width: 390, height: 844 })
    await sortButton(x).waitFor({ state: 'hidden' })
    assert.equal(await page.locator('.solution-item-drag-handle').count(), 0)
    await page.screenshot({ path: join(output, `${options.template ? options.scope : 'ordinary'}-${x.project ? 'project' : 'product'}-mobile.png`) })
    await page.setViewportSize({ width: 1440, height: 960 })
    const expectedRanks = x.draft().items.map(row => row.snapshot_json[field])
    await page.getByRole('button', { name: '导出 Excel', exact: true }).click()
    const exportDialog = page.getByRole('dialog', { name: '导出方案 Excel', exact: true })
    const download = page.waitForEvent('download')
    await exportDialog.getByRole('button', { name: '导出', exact: true }).click()
    await download
    assert.equal(x.exports.length, 1)
    const exportUrl = new URL(x.exports[0].url)
    assert.equal(exportUrl.pathname, `/api/maijie-mall/exports/${x.template ? 'solution-templates' : 'solutions'}/1`)
    assert.equal(exportUrl.searchParams.get('use_working_draft'), '1')
    assert.ok(exportUrl.searchParams.has('_draft_revision'))
    assert.deepEqual(x.exports[0].items.map(row => row.snapshot_json[field]), expectedRanks, '模板与方案均导出当前工作草稿顺序')
    assert.equal(x.versions.length, 0, '导出不生成方案版本')
    await page.locator('.summary-actions .btn-save').click()
    if (x.template) {
      await poll(() => x.draft() === null, '模板保存未清理草稿')
      assert.deepEqual(x.payload().items.map(row => row.snapshot_json[field]), expectedRanks)
    } else {
      const dialog = page.getByRole('dialog', { name: '保存新版本', exact: true })
      await dialog.getByRole('textbox').fill('验证手工产品顺序')
      await dialog.getByRole('button', { name: '生成版本', exact: true }).click()
      await poll(() => x.versions.length === 1, '未生成方案版本')
      assert.deepEqual(x.versions[0].items.map(row => row.snapshot_json[field]), expectedRanks)
    }
  })

  if (!process.env.MALL_REORDER_SCOPE) {
    await run('direct-page-two-filter-keyboard-cancel', {}, async x => {
      const { page } = x
      const search = page.getByPlaceholder('搜索商品、型号、品牌或备注')
      const pageOne = await order(x)
      const secondPage = page.locator('.solution-table-pagination .el-pager li').filter({ hasText: /^2$/ })
      await secondPage.click()
      const pageTwo = await order(x)
      const fullOrder = [...pageOne, ...pageTwo]
      const sourceId = Number(pageTwo[0].slice(5)), targetId = Number(pageTwo[1].slice(5))
      await handle(x, sourceId).focus()
      await page.keyboard.press('Space'); await page.keyboard.press('ArrowDown')
      assert.equal(await page.locator('.solution-sort-after').count(), 1, '默认模式支持键盘插入线')
      await page.keyboard.press('Enter')
      const expected = [...fullOrder]
      expected.splice(expected.indexOf(itemKey(sourceId)), 1)
      expected.splice(expected.indexOf(itemKey(targetId)) + 1, 0, itemKey(sourceId))
      const savedOrder = () => [...x.draft().items].sort((a, b) => a.snapshot_json[field] - b.snapshot_json[field]).map(row => itemKey(row.id))
      await saved(x, draft => draft.items.find(row => row.id === sourceId)?.snapshot_json[field] > draft.items.find(row => row.id === targetId)?.snapshot_json[field])
      assert.deepEqual(savedOrder(), expected, '第二页键盘移动使用当前页落点，保留第一页顺序')
      assert.deepEqual(await order(x), expected.slice(20))
      assert.ok((await secondPage.getAttribute('class')).includes('is-active'))
      assert.equal(await search.inputValue(), '')
      assert.equal(await page.evaluate(() => document.activeElement?.dataset.solutionSortKey), itemKey(sourceId))
      await search.fill('MODEL-2')
      const visible = await order(x)
      const filteredSource = Number(visible[0].slice(5)), filteredTarget = Number(visible.at(-1).slice(5))
      const hiddenBefore = expected.filter(key => !visible.includes(key))
      await drag(x, filteredSource, product(x, filteredTarget), 'after')
      expected.splice(expected.indexOf(itemKey(filteredSource)), 1)
      expected.splice(expected.indexOf(itemKey(filteredTarget)) + 1, 0, itemKey(filteredSource))
      await saved(x, draft => draft.items.find(row => row.id === filteredSource)?.snapshot_json[field] > draft.items.find(row => row.id === filteredTarget)?.snapshot_json[field])
      assert.deepEqual(savedOrder(), expected, '筛选时按目标真实位置插入')
      assert.deepEqual(savedOrder().filter(key => !visible.includes(key)), hiddenBefore, '未显示产品的相对顺序不变')
      assert.equal(await search.inputValue(), 'MODEL-2')
      assert.equal(await search.isEnabled(), true)
      assert.equal(await sortButton(x).count(), 0)
      const beforeCancel = await order(x), writeCount = x.writes.length
      await handle(x, filteredTarget).focus(); await page.keyboard.press('Space'); await page.keyboard.press('ArrowUp'); await page.keyboard.press('Escape')
      assert.deepEqual(await order(x), beforeCancel)
      assert.equal(await page.locator('.solution-sort-source, .solution-sort-before, .solution-sort-after').count(), 0)
      assert.equal(x.writes.length, writeCount, '默认模式取消移动不保存')
      await search.fill('')
      await handle(x, Number(expected[0].slice(5))).focus(); await page.keyboard.press('Space'); await page.keyboard.press('ArrowDown')
      await secondPage.click()
      assert.equal(await page.locator('.solution-sort-source, .solution-sort-before, .solution-sort-after').count(), 0, '翻页清理默认模式中的移动状态')
    })
    await run('search-pagination-cancel-autoscroll', {}, async x => {
      const { page } = x
      const search = page.getByPlaceholder('搜索商品、型号、品牌或备注')
      await search.fill('设备')
      await page.locator('.solution-table-pagination .el-pager li').filter({ hasText: /^2$/ }).click()
      const pageTwo = await order(x)
      await page.locator('.solution-table-pagination .el-pager li.number').first().click()
      await alignEditor(x)
      assert.equal(await search.inputValue(), '设备')
      assert.equal(await search.isEnabled(), true)
      const before = await order(x)
      await handle(x, 1).focus(); await page.keyboard.press('Space'); await page.keyboard.press('ArrowDown')
      assert.equal(await page.locator('.solution-sort-after').count(), 1)
      assert.notEqual(await page.locator('.solution-sort-after > td').first().evaluate(node => getComputedStyle(node).boxShadow), 'none')
      await page.screenshot({ path: join(output, 'keyboard-insertion-line.png') })
      await page.keyboard.press('End')
      await page.keyboard.press('Escape')
      assert.equal(await page.evaluate(() => document.activeElement?.dataset.solutionSortKey), itemKey(1))
      assert.deepEqual(await order(x), before)
      assert.equal(x.writes.length, 0)
      const transfer = await page.evaluateHandle(() => new DataTransfer())
      await handle(x, 1).dispatchEvent('dragstart', { dataTransfer: transfer })
      const wrap = page.locator('.solution-table .el-table__body-wrapper .el-scrollbar__wrap')
      const bounds = await wrap.boundingBox()
      const hit = await page.evaluateHandle(({ x, y }) => document.elementFromPoint(x, y), { x: bounds.x + 150, y: bounds.y + bounds.height - 8 })
      await hit.asElement().dispatchEvent('dragover', { dataTransfer: transfer, clientX: bounds.x + 150, clientY: bounds.y + bounds.height - 8 })
      await poll(() => wrap.evaluate(node => node.scrollTop > 120), '靠近表格边缘未自动滚动')
      await page.locator('.summary-actions').dispatchEvent('dragover', { dataTransfer: transfer })
      await page.locator('.summary-actions').dispatchEvent('drop', { dataTransfer: transfer })
      await handle(x, 1).dispatchEvent('dragend', { dataTransfer: transfer })
      await transfer.dispose(); await hit.dispose()
      assert.deepEqual(await order(x), before, '表外放下不修改内容')
      assert.equal(x.writes.length, 0)
      assert.equal(await search.inputValue(), '设备')
      assert.equal(await search.isDisabled(), false)
      await page.locator('.solution-table-pagination .el-pager li').filter({ hasText: /^2$/ }).click()
      assert.deepEqual(await order(x), pageTwo, '取消移动不影响其他页顺序')
      assert.equal(x.versions.length, 0, '取消排序不生成版本')
    })
    await run('frozen-horizontal-price-preview-export', {}, async x => {
      const { page } = x
      await alignEditor(x)
      await page.getByRole('button', { name: '冻结产品列', exact: true }).click()
      await page.locator('.solution-table .el-table__body-wrapper .el-scrollbar__wrap').evaluate(node => { node.scrollLeft = 400 })
      await drag(x, 3, product(x, 1), 'before', true)
      await saved(x)
      const expected = await fullOrder(x)
      await page.locator('.solution-table .el-table__body-wrapper .el-scrollbar__wrap').evaluate(node => { node.scrollLeft = 0 })
      const row = product(x, 1).locator('xpath=ancestor::tr')
      const quantity = row.locator('input[role="spinbutton"]').first()
      await quantity.fill('3'); await quantity.press('Enter'); await quantity.blur()
      await saved(x, draft => draft.items.find(row => row.id === 1).quantity === 3)
      assert.deepEqual(await fullOrder(x), expected, '数量编辑不打乱顺序')
      await page.locator('.preview-selector .el-checkbox').filter({ hasText: '报价清单' }).click()
      const previewModels = await page.locator('.quote-sheet .quote-row').evaluateAll(nodes => nodes.map(node => node.textContent))
      assert.ok(previewModels[0]?.includes('MODEL-2'), '报价预览跟随排序')
      await page.getByRole('button', { name: '导出 Excel', exact: true }).click()
      const dialog = page.getByRole('dialog', { name: '导出方案 Excel', exact: true })
      const download = page.waitForEvent('download')
      await dialog.getByRole('button', { name: '导出', exact: true }).click()
      await download
      assert.equal(x.exports.length, 1)
      assert.ok(x.exports[0].url.includes('use_working_draft=1'))
      assert.deepEqual(x.exports[0].items.map(row => itemKey(row.id)), expected)
    })
    await run('save-failure-conflict-local-state', { template: true }, async x => {
      const { page } = x
      x.failSave(true)
      await drag(x, 3, product(x, 1), 'before')
      await page.getByRole('button', { name: '重试保存', exact: true }).waitFor()
      const local = await order(x)
      assert.equal(local[0], itemKey(3), '保存失败保留本地顺序')
      x.failSave(false)
      await page.getByRole('button', { name: '重试保存', exact: true }).click(); await saved(x)
      x.conflict(true)
      await drag(x, 1, product(x, 2), 'after')
      await page.getByRole('button', { name: '重新读取草稿', exact: true }).waitFor()
      assert.ok(await page.locator('.solution-item-drag-handle').count() > 0, '草稿冲突仍保留常驻手柄')
      assert.equal(await page.locator('.solution-item-drag-handle:enabled').count(), 0, '草稿冲突禁止继续拖动')
      assert.equal(await page.locator('.solution-sort-source, .solution-sort-before, .solution-sort-after').count(), 0)
      assert.equal(await sortButton(x).count(), 0)
    })
    for (const options of [{ template: true, readOnly: true }, { readOnly: true }, { pending: true }, { mobile: true }]) {
      await run(`restricted-${options.template ? 'template' : options.mobile ? 'mobile' : options.pending ? 'pending' : 'solution'}`, options, async x => {
        assert.equal(await sortButton(x).count(), 0)
        assert.equal(await x.page.locator('.solution-item-drag-handle').count(), 0)
        assert.equal(x.writes.length, 0)
      })
    }
    await run('classroom-copy-switch-cleanup', { project: true }, async x => {
      const { page } = x
      await alignEditor(x); await drag(x, 3, product(x, 1), 'before'); await saved(x)
      const names = x.draft().items.filter(row => row.classroom_type === '教室一').map(row => row.snapshot_json.model)
      const overviewRow = page.locator('.classroom-overview-room-row').filter({ hasText: '教室一' })
      await overviewRow.getByRole('button', { name: '复制教室', exact: true }).click()
      const dialog = page.getByRole('dialog', { name: '复制教室', exact: true })
      await dialog.getByRole('textbox').first().fill('复制教室验收')
      await dialog.getByRole('button', { name: '确认复制', exact: true }).click()
      await saved(x, draft => draft.items.some(row => row.classroom_type === '复制教室验收'))
      assert.deepEqual(x.draft().items.filter(row => row.classroom_type === '复制教室验收').map(row => row.snapshot_json.model), names)
      assert.equal(await sortButton(x).count(), 0)
      assert.equal(await page.locator('.solution-sort-source, .solution-sort-before, .solution-sort-after').count(), 0)
      assert.ok(await page.locator('.solution-item-drag-handle:enabled').count() > 0, '新教室保留常驻手柄')
      const firstHandle = page.locator('.solution-item-drag-handle:enabled').first()
      await firstHandle.focus(); await page.keyboard.press('Space'); await page.keyboard.press('ArrowDown')
      await page.locator('.classroom-overview-room-row.active').getByRole('button', { name: '收起', exact: true }).click()
      await page.locator('.classroom-overview-room-row').filter({ hasText: '教室二' }).getByText('教室二', { exact: true }).click()
      assert.equal(await page.locator('.solution-sort-source, .solution-sort-before, .solution-sort-after').count(), 0, '直接排序时切换教室也清理拖动状态')
    })
  }
} finally {
  await browser.close(); await server?.close()
}
assert.ok(results.every(result => result.status === 'passed'), `排序浏览器回归失败：${output}`)
console.log(`排序浏览器回归通过：${output}`)
