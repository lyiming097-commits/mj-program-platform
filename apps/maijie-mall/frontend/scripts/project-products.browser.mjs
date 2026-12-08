import assert from 'node:assert/strict'
import { mkdir, mkdtemp, rm, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright')
const root = fileURLToPath(new URL('../', import.meta.url))
const cacheDir = await mkdtemp(join(tmpdir(), 'mall-project-products-'))
const output = process.env.SCREENSHOT_DIR || await mkdtemp(join(tmpdir(), 'mall-project-products-evidence-'))
await mkdir(output, { recursive: true })
const server = await createServer({ root, cacheDir, server: { host: '127.0.0.1', port: 0, hmr: false, watch: null } })
const projects = ['测试学校智慧教室', '测试职教实训中心', '测试中学扩声改造', '测试小学数字课堂'].map((name, i) => ({ value: String(i + 1), label: name }))
const fields = [{ key: 'quote_unit_price', label: '报价单价' }, { key: 'a1_unit_price', label: 'A1 成本单价' }, { key: 'a0_unit_price', label: 'A0 单价' }, { key: 'bom_unit_price', label: 'BOM 单价' }]
const stageValues = ['方案渗透', 'contract_signed', '', '自定义阶段']
const stageLabels = ['方案渗透', '合同签订', '未设置', '自定义阶段']
const rows = Array.from({ length: 28 }, (_, index) => ({
  id: index + 1, key: `product-${index % 3}`, name: ['测试多媒体讲台', '测试交互显示屏', '测试无线麦克风'][index % 3],
  model: ['MJ-T01', 'MJ-D86', 'MJ-M02'][index % 3], source: 'product', unit: ['套', '台', '套'][index % 3],
  kingdee_code: ['001.023.0007', '', '003.042.0021'][index % 3],
  project_id: index % 4 + 1, project_name: projects[index % 4].label, customer_name: '隔离测试客户', owner_name: '测试负责人',
  stage: stageValues[index % 4], stage_label: stageLabels[index % 4],
  status: index % 4 === 3 ? '已完成' : '进行中', solution_id: index % 4 + 10, solution_name: '测试建设方案', version_no: 2,
  revision: `initial-${index}`, quote_unit_price: index % 4 === 0 ? null : '100.00', a1_unit_price: index % 5 === 0 ? null : '60.00', a0_unit_price: '0.00', bom_unit_price: '35.00', remark: '', solution_state: 'current',
  classroom: '标准教室', item_quantity: '2', classroom_count: 3, quantity: '6', unit_price: '100.00', amount: '600.00',
}))
function exposed(row, state) {
  const value = { ...row, price_lookup: Boolean(state.priceLookup && !state.readonly), editable_fields: state.readonly ? [] : [...fields.filter(f => state.admin || !['a0_unit_price', 'bom_unit_price'].includes(f.key)).map(f => f.key), 'item_quantity', 'remark'] }
  value.reference_price_fields = state.readonly ? [] : ['a1_unit_price']
  if (!state.admin) { delete value.a0_unit_price; delete value.bom_unit_price }
  if (state.oldStages) { delete value.stage; delete value.stage_label }
  return value
}
function response(params, state) {
  const stageFiltering = !state.oldStages && !state.oldStageFilter
  const visibleFields = fields.filter(f => state.admin || !['a0_unit_price', 'bom_unit_price'].includes(f.key))
  const filtered = rows.filter(row => (!params.get('projects') || params.get('projects').split(',').includes(String(row.project_id)))
    && (!params.get('q') || `${row.name} ${row.model}`.includes(params.get('q')))
    && (!params.get('product_key') || row.key === params.get('product_key'))
    && (!params.get('project_q') || row.project_name.includes(params.get('project_q')))
    && (!stageFiltering || !params.get('stages') || params.get('stages').split(',').includes(row.stage_label))
    && (!params.get('missing') || visibleFields.some(f => row[f.key] == null))
    && visibleFields.every(f => !params.get(f.key) || (params.get(f.key) === 'missing' ? row[f.key] == null : params.get(f.key) === 'zero' ? row[f.key] != null && Number(row[f.key]) === 0 : row[f.key] != null)))
  const groups = new Map()
  for (const row of filtered) {
    const group = groups.get(row.key) || { ...exposed(row, state), quantity: 0, amount: 0, projects: [], price_ranges: Object.fromEntries(visibleFields.map(f => [f.key, { values: [], missing_count: 0, distinct_count: 0 }])) }
    group.quantity += Number(row.quantity); group.amount += Number(row.amount)
    const project = group.projects.find(p => p.id === row.project_id) || { id: row.project_id, name: row.project_name, quantity: 0, amount: 0 }
    if (!group.projects.includes(project)) group.projects.push(project)
    project.quantity += Number(row.quantity); project.amount += Number(row.amount)
    for (const field of visibleFields) {
      const range = group.price_ranges[field.key]
      if (row[field.key] == null) range.missing_count++
      else if (!range.values.includes(row[field.key])) range.values.push(row[field.key])
      range.distinct_count = range.values.length
    }
    group.project_count = group.projects.length; groups.set(row.key, group)
  }
  const data = params.get('view') === 'products' ? [...groups.values()] : filtered.map(row => exposed(row, state))
  const page = Number(params.get('page') || 1), size = Number(params.get('page_size') || 25)
  return { items: data.slice((page - 1) * size, page * size), total: data.length, page, page_size: size,
    price_fields: visibleFields, row_editing: !state.legacy, stage_filtering: stageFiltering,
    summary: { project_count: new Set(filtered.map(r => r.project_id)).size, solution_count: new Set(filtered.map(r => r.solution_id)).size,
      missing_count: filtered.filter(r => visibleFields.some(f => r[f.key] == null)).length,
      product_count: groups.size, line_count: filtered.length, amount: filtered.reduce((s, r) => s + Number(r.amount), 0) },
    options: { projects, ...(stageFiltering ? { stages: (state.stageChoices || stageLabels).map(label => ({ value: label, label })) } : {}), owners: [{ value: '1', label: '测试负责人' }], statuses: [{ value: 'active', label: '进行中' }, { value: 'completed', label: '已完成' }],
      solutions: projects.map(p => ({ value: String(Number(p.value) + 9), project_id: p.value, label: `${p.label} / 测试建设方案 · V2` })) }, crm_syncing: false }
}
let browser
let activePage
const findings = []
try {
  await server.listen()
  const origin = `http://127.0.0.1:${server.httpServer.address().port}`
  browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH || undefined })
  async function open(width, denied = false, overrides = {}) {
    const page = await browser.newPage({ viewport: { width, height: width === 1024 ? 768 : width === 390 ? 844 : 960 } })
    activePage = page
    page.setDefaultTimeout(20000)
    const errors = [], requests = [], state = { fail: false, missing: false, hold: false, pending: null, admin: true, readonly: false, saves: [], saveFail: false, conflict: false, saveHold: false, pendingSave: null, legacy: false }
    Object.assign(state, { stageRequests: 0, stageFail: false, a1Allowed: true }, overrides)
    page.on('pageerror', error => errors.push(error.message))
    page.on('console', message => { if (message.type() === 'error') console.error(message.text()) })
    await page.route('**/*', route => new URL(route.request().url()).origin === origin ? route.continue() : route.abort())
    await page.route('**/api/**', async route => {
      const url = new URL(route.request().url())
      if (!url.pathname.startsWith('/api/')) return route.continue()
      if (url.pathname === '/api/maijie-mall/opportunities') {
        state.stageRequests++
        assert.equal(url.searchParams.get('view'), 'summary')
        if (state.stageFail) return route.fulfill({ status: 503, json: { success: false, message: '隔离测试：项目摘要暂不可用' } })
        return route.fulfill({ json: { success: true, data: { items: projects.map((p, i) => ({ id: p.value, stage: stageValues[i] })) } } })
      }
      if (url.pathname === '/api/maijie-mall/opportunities/stages') return route.fulfill({ json: { success: true, data: [{ value: 'contract_signed', label: '合同签订' }] } })
      if (url.pathname === '/api/auth/session/validate') return route.fulfill({ json: { userId: 'statistics-test', name: '隔离测试用户', sessionId: 'isolated', canUseSystemAdmin: false } })
      if (url.pathname === '/api/maijie-mall/auth/me') return route.fulfill({ json: { success: true, data: {
        id: 1, name: '隔离测试用户', permissions: denied ? ['mall.menu'] : ['opportunity.menu', 'solution.edit', 'temp_product.edit', 'system.menu', 'mall.menu', ...(state.a1Allowed ? ['solution.a1.edit'] : [])], roles: [],
      } } })
      if (/\/project-products\/items\/\d+$/.test(url.pathname)) {
        const row = rows.find(r => r.id === Number(url.pathname.split('/').at(-1)))
        if (route.request().method() === 'GET') {
          const data = exposed(row, state)
          if (url.searchParams.get('lookup_prices') === '1') {
            if (state.lookupFail) return route.fulfill({ status: 502, json: { success: false, message: '隔离测试：产品档案取价失败' } })
            data.price_completion = { status: state.lookupStatus || 'fallback', token: 'isolated-preview-token',
              changes: state.lookupChanges || { a1_unit_price: '12.35' }, conflicts: state.lookupConflicts || [] }
          }
          return route.fulfill({ json: { success: true, data } })
        }
        const payload = route.request().postDataJSON()
        state.saves.push({ id: row.id, ...payload })
        const save = () => {
          if (state.saveFail || state.conflict || payload.revision !== row.revision) return route.fulfill({ status: state.saveFail ? 503 : 409, json: { success: false, message: state.saveFail ? '隔离测试：保存失败' : '此行已更新，请重新读取后再编辑' } })
          Object.assign(row, payload.changes, { revision: `saved-${state.saves.length}` })
          row.quantity = String(Number(row.item_quantity) * row.classroom_count)
          row.amount = String(Number(row.quote_unit_price || 0) * Number(row.quantity))
          return route.fulfill({ json: { success: true, data: exposed(row, state) } })
        }
        if (state.saveHold) { state.pendingSave = save; state.saveHold = false; return }
        return save()
      }
      if (url.pathname === '/api/maijie-mall/project-products') {
        requests.push(Object.fromEntries(url.searchParams))
        const fulfill = () => route.fulfill(state.missing ? { status: 404, json: { success: false, message: 'Not Found' } }
          : state.fail ? { status: 503, json: { success: false, message: '隔离测试：统计服务暂不可用' } }
          : { json: { success: true, data: response(url.searchParams, state) } }).catch(() => {})
        if (state.hold) { state.pending = fulfill; state.hold = false; return }
        return fulfill()
      }
      return route.fulfill({ json: { success: true, data: [] } })
    })
    await page.goto(`${origin}/maijie-mall/#/project-products`)
    return { page, errors, requests, state }
  }
  for (const width of [1440, 1024]) {
    const { page, errors, requests, state } = await open(width)
    await page.getByText('共 28 条 · 每页 25 条', { exact: true }).waitFor()
    const scroll = page.getByRole('region', { name: '项目产品明细表格，可横向滚动', exact: true })
    await scroll.focus()
    await page.keyboard.press('ArrowRight')
    await page.waitForFunction(() => document.querySelector('.statistics-table-scroll').scrollLeft > 0)
    await scroll.evaluate(element => { element.scrollLeft = 0 })
    const nav = await page.locator('.platform-sidebar-nav').innerText()
    assert.ok(nav.indexOf('项目产品统计') > nav.indexOf('我的临时商品'))
    assert.ok(nav.indexOf('项目产品统计') < nav.indexOf('设置'))
    assert.equal(await page.locator('.details-table tbody tr').count(), 25)
    assert.deepEqual((await page.locator('.details-table > thead th').allTextContents()).slice(0, 5), ['序号', '阶段', '项目 / 客户', '金蝶代码', '产品'])
    assert.deepEqual((await page.locator('.details-table tbody tr td:nth-child(4)').allTextContents()).slice(0, 2), ['001.023.0007', '—'])
    assert.deepEqual((await page.locator('.details-table .stage-text').allTextContents()).slice(0, 4), stageLabels)
    assert.equal(state.stageRequests, 0, 'new API must not trigger redundant project reads')
    await scroll.evaluate(element => { element.scrollTop = 180 })
    await page.getByRole('button', { name: '下一页', exact: true }).click()
    await page.getByText('第 2 / 2 页', { exact: true }).waitFor()
    assert.equal(await page.locator('.details-table tbody tr').count(), 3)
    assert.equal(await scroll.evaluate(element => element.scrollTop), 0)
    await page.getByLabel('产品 / 型号', { exact: true }).fill('MJ-T01')
    await page.getByLabel('产品 / 型号', { exact: true }).press('Enter')
    await page.getByText('共 10 条 · 每页 25 条', { exact: true }).waitFor()
    assert.doesNotMatch(page.url(), /page=2/)
    await page.goBack()
    await page.getByText('第 2 / 2 页', { exact: true }).waitFor()
    assert.equal(await page.getByLabel('产品 / 型号', { exact: true }).inputValue(), '')
    await page.getByRole('button', { name: '上一页', exact: true }).click()
    await page.getByText('共 28 条 · 每页 25 条', { exact: true }).waitFor()
    const layout = await page.evaluate(() => {
      const scroll = document.querySelector('.statistics-table-scroll')
      const panel = document.querySelector('.statistics-panel')
      const pagination = document.querySelector('.statistics-pagination')
      return { scrollHeight: scroll.clientHeight, panelBottom: panel.getBoundingClientRect().bottom,
        paginationBottom: pagination.getBoundingClientRect().bottom, viewportHeight: innerHeight,
        bodyHeight: document.documentElement.scrollHeight, rowHeight: document.querySelector('.statistics-data-row').getBoundingClientRect().height,
        filterInHeader: Boolean(document.querySelector('thead [aria-label="筛选项目"]')) }
    })
    assert.ok(layout.scrollHeight >= layout.viewportHeight * .65, JSON.stringify(layout))
    assert.ok(layout.paginationBottom <= layout.viewportHeight, JSON.stringify(layout))
    assert.ok(layout.bodyHeight <= layout.viewportHeight, JSON.stringify(layout))
    assert.ok(layout.rowHeight >= 40 && layout.rowHeight <= 52, JSON.stringify(layout))
    assert.ok(layout.filterInHeader)
    await page.getByRole('button', { name: '统计口径', exact: true }).click()
    await page.getByText('数量与产品归并', { exact: true }).waitFor()
    await page.getByRole('button', { name: '统计口径', exact: true }).click()
    await page.getByText('数量与产品归并', { exact: true }).waitFor({ state: 'hidden' })
    // Header remains pinned while the list scrolls; dragging cannot open a source.
    await scroll.evaluate(element => { element.scrollTop = 180 })
    const headerTop = await page.locator('.statistics-table > thead').evaluate(element => element.getBoundingClientRect().top)
    const scrollTop = await scroll.evaluate(element => element.getBoundingClientRect().top)
    assert.ok(Math.abs(headerTop - scrollTop) < 2)
    await scroll.evaluate(element => { element.scrollTop = 0 })
    const bounds = await scroll.boundingBox()
    await page.mouse.move(bounds.x + bounds.width - 30, bounds.y + 15)
    await page.mouse.down()
    await page.mouse.move(bounds.x + bounds.width - 220, bounds.y + 15, { steps: 12 })
    await page.mouse.up()
    assert.ok(await scroll.evaluate(element => element.scrollLeft > 0))
    const fixed = await page.locator('.details-table').evaluate(table => {
      const cells = [...table.querySelector('tbody tr').children].slice(0, 3).map(cell => cell.getBoundingClientRect())
      const heads = [...table.querySelector('thead tr').children].slice(0, 3).map(cell => cell.getBoundingClientRect())
      return cells.every((cell, i) => Math.abs(cell.left - heads[i].left) < 1) && cells.every((cell, i) => !i || Math.abs(cell.left - cells[i - 1].right) < 1)
    })
    assert.ok(fixed, 'index, stage and project must stay aligned while scrolling')
    assert.doesNotMatch(page.url(), /opportunity/)
    await scroll.evaluate(element => { element.scrollLeft = 0 })
    await page.screenshot({ path: join(output, `details-${width}.png`), fullPage: true })
    findings.push({ viewport: width, layout })
    const detailsTab = page.getByRole('tab', { name: '项目产品明细', exact: true })
    await detailsTab.focus(); await page.keyboard.press('ArrowRight')
    await page.getByText('共 3 条 · 每页 25 条', { exact: true }).waitFor()
    assert.match(page.url(), /view=products/)
    const row = page.locator('.products-table > tbody > tr').first()
    assert.equal(await row.locator('.project-tag').count(), 3)
    await row.getByRole('button', { name: '查看 测试多媒体讲台 的全部来源明细' }).click()
    await page.locator('.source-table-scroll .statistics-data-row').first().waitFor()
    assert.equal(await page.locator('.source-table-scroll .stage-text').first().innerText(), stageLabels[0])
    await page.getByLabel('搜索 测试多媒体讲台 的关联项目').fill('小学')
    await page.waitForFunction(() => document.querySelectorAll('.source-table-scroll .statistics-data-row').length === 3)
    assert.ok(requests.some(r => r.project_q === '小学'))
    await page.getByLabel('搜索 测试多媒体讲台 的关联项目').fill('')
    await page.waitForFunction(() => document.querySelectorAll('.source-table-scroll .statistics-data-row').length === 10)
    await row.getByRole('button', { name: '查看 测试多媒体讲台 的全部来源明细' }).click()
    await row.getByRole('button', { name: `查看 测试多媒体讲台 在 ${projects[0].label} 的明细` }).click()
    await page.getByText('正在查看：测试多媒体讲台的来源明细', { exact: true }).waitFor()
    assert.match(page.url(), /projects=1/)
    await page.getByRole('button', { name: '返回产品汇总', exact: true }).click()
    await page.getByText('共 3 条 · 每页 25 条', { exact: true }).waitFor()
    assert.doesNotMatch(page.url(), /projects=/)
    await page.screenshot({ path: join(output, `products-${width}.png`), fullPage: true })
    await page.getByRole('combobox', { name: '筛选项目', exact: true }).click()
    await page.getByRole('option', { name: projects[0].label, exact: true }).click()
    await page.getByRole('option', { name: projects[1].label, exact: true }).click()
    const filteredResponse = page.waitForResponse(r => r.url().includes('/project-products?') && new URL(r.url()).searchParams.get('projects') === '1,2')
    await page.getByRole('button', { name: '完成', exact: true }).click()
    await filteredResponse
    await page.waitForURL(/projects=1(?:%2C|,)2/)
    assert.equal(await page.getByRole('combobox', { name: '筛选项目', exact: true }).innerText(), '已选 2 项')
    // Shared multi-select supports cancel and restores keyboard focus.
    const projectFilter = page.getByRole('combobox', { name: '筛选项目', exact: true })
    await projectFilter.click()
    await page.getByRole('option', { name: projects[2].label, exact: true }).click()
    await page.getByRole('button', { name: '取消', exact: true }).click()
    assert.equal(await projectFilter.innerText(), '已选 2 项')
    assert.equal(await projectFilter.evaluate(element => element === document.activeElement), true)
    await projectFilter.press('ArrowDown')
    await page.getByRole('option', { name: projects[0].label, exact: true }).waitFor()
    await page.keyboard.press('Escape')
    assert.equal(await projectFilter.getAttribute('aria-expanded'), 'false')
    // Summary-only filters use the same shared picker controls in a compact disclosure.
    await page.getByRole('button', { name: '更多筛选', exact: true }).click()
    await page.getByRole('combobox', { name: '筛选负责人', exact: true }).click()
    await page.getByRole('option', { name: '测试负责人', exact: true }).click()
    await page.waitForURL(/owner=1/)
    await page.getByRole('combobox', { name: '筛选项目状态', exact: true }).click()
    await page.getByRole('option', { name: '进行中', exact: true }).click()
    await page.waitForURL(/status=active/)
    await page.getByRole('combobox', { name: '筛选方案', exact: true }).click()
    await page.getByRole('option', { name: `${projects[0].label} / 测试建设方案 · V2`, exact: true }).click()
    await page.getByRole('button', { name: '完成', exact: true }).click()
    await page.waitForURL(/solutions=10/)
    await page.getByRole('button', { name: /^更多筛选/ }).click()
    await page.getByRole('combobox', { name: '筛选项目状态', exact: true }).waitFor({ state: 'hidden' })
    assert.equal(requests.at(-1).owner, '1')
    assert.equal(requests.at(-1).status, 'active')
    assert.equal(requests.at(-1).solutions, '10')
    state.fail = true
    await page.getByRole('button', { name: '刷新', exact: true }).click()
    await page.getByRole('alert').getByText('隔离测试：统计服务暂不可用', { exact: true }).waitFor()
    assert.equal(await page.locator('.products-table > tbody > tr').count(), 0)
    state.fail = false
    await page.getByRole('button', { name: '重试', exact: true }).click()
    await page.locator('.products-table .statistics-data-row').first().waitFor()
    state.hold = true
    await page.getByRole('button', { name: '刷新', exact: true }).click()
    await page.getByRole('status').getByText('正在汇总项目产品…', { exact: true }).waitFor()
    await page.getByRole('tab', { name: '项目产品明细', exact: true }).click()
    await page.locator('.details-table .statistics-data-row').first().waitFor()
    await state.pending()
    assert.equal(await page.locator('.products-table').count(), 0)
    await page.getByLabel('产品 / 型号', { exact: true }).fill('不存在的产品')
    await page.getByLabel('产品 / 型号', { exact: true }).press('Enter')
    await page.getByText('没有符合条件的项目产品，请调整筛选条件。', { exact: true }).waitFor()
    state.missing = true
    await page.getByRole('button', { name: '刷新', exact: true }).click()
    await page.getByRole('alert').getByText('当前服务尚未提供项目产品统计接口，正式发布后可读取项目数据。', { exact: true }).waitFor()
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true)
    assert.deepEqual(errors, [])
    findings.push({ viewport: width, passed: true, requests: requests.length })
    await page.close()
  }
  for (const oldStageFilter of [false, true]) {
    const { page, state, errors, requests } = await open(1440, false, { oldStageFilter })
    await page.getByText('共 28 条 · 每页 25 条', { exact: true }).waitFor()
    const filter = page.getByRole('combobox', { name: '筛选阶段', exact: true })
    await page.getByRole('button', { name: '下一页', exact: true }).click()
    await page.getByText('第 2 / 2 页', { exact: true }).waitFor()
    await filter.click()
    await page.getByRole('option', { name: '方案渗透', exact: true }).click()
    await page.getByText('共 7 条 · 每页 25 条', { exact: true }).waitFor()
    assert.equal(await filter.getAttribute('aria-expanded'), 'true', 'selection keeps the menu open while results refresh')
    await page.getByRole('option', { name: '合同签订', exact: true }).click()
    assert.equal(await page.getByRole('searchbox', { name: '搜索筛选阶段', exact: true }).count(), 0)
    assert.equal(await page.getByRole('button', { name: '完成', exact: true }).count(), 0)
    assert.equal(await page.getByRole('button', { name: '取消', exact: true }).count(), 0)
    await page.screenshot({ path: join(output, `stage-multiselect-${oldStageFilter ? 'legacy' : 'current'}.png`), fullPage: true })
    await page.getByText('共 14 条 · 每页 25 条', { exact: true }).waitFor()
    assert.equal(new URL(page.url()).hash.includes('page=2'), false)
    assert.equal(await filter.innerText(), '已选 2 项')
    assert.ok((await page.locator('.stage-text').allTextContents()).every(label => ['方案渗透', '合同签订'].includes(label)))
    await page.locator('.pagination-amount').getByText('8,400.00', { exact: false }).waitFor()
    assert.equal(requests.at(-1).stages, '方案渗透,合同签订')
    assert.equal(state.stageRequests, oldStageFilter ? 4 : 0)
    if (oldStageFilter) assert.equal(requests.at(-1).projects, '1,2')
    // Escape closes the menu without reverting an already applied selection.
    await page.getByRole('option', { name: '未设置', exact: true }).click()
    await page.getByText('共 21 条 · 每页 25 条', { exact: true }).waitFor()
    await page.keyboard.press('Escape')
    assert.equal(await filter.innerText(), '已选 3 项')
    assert.equal(await filter.evaluate(el => el === document.activeElement), true)
    await filter.click()
    await page.getByRole('option', { name: '未设置', exact: true }).click()
    await page.getByText('共 14 条 · 每页 25 条', { exact: true }).waitFor()
    await page.keyboard.press('Escape')
    await page.reload()
    await page.getByText('共 14 条 · 每页 25 条', { exact: true }).waitFor()
    assert.equal(await filter.innerText(), '已选 2 项')
    // Other project filters intersect stages instead of being replaced by them.
    await page.getByRole('combobox', { name: '筛选项目', exact: true }).click()
    await page.getByRole('option', { name: projects[2].label, exact: true }).click()
    await page.getByRole('button', { name: '完成', exact: true }).click()
    await page.getByText('没有符合条件的项目产品，请调整筛选条件。', { exact: true }).waitFor()
    await page.getByText('共 0 条 · 每页 25 条', { exact: true }).waitFor()
    await page.getByRole('button', { name: '重置', exact: true }).click()
    await page.getByText('共 28 条 · 每页 25 条', { exact: true }).waitFor()
    await filter.click()
    await page.getByRole('option', { name: '未设置', exact: true }).click()
    await page.keyboard.press('Escape')
    await page.getByText('共 7 条 · 每页 25 条', { exact: true }).waitFor()
    await page.getByRole('tab', { name: '按产品汇总', exact: true }).click()
    await page.getByText('共 3 条 · 每页 25 条', { exact: true }).waitFor()
    await page.getByRole('button', { name: /^更多筛选/ }).click()
    assert.equal(await page.getByRole('combobox', { name: '筛选阶段', exact: true }).innerText(), '已选 1 项')
    await page.getByRole('button', { name: '查看 测试多媒体讲台 的全部来源明细', exact: true }).click()
    await page.locator('.source-table-scroll .stage-text').first().waitFor()
    assert.ok((await page.locator('.source-table-scroll .stage-text').allTextContents()).every(label => label === '未设置'))
    assert.deepEqual(errors, [])
    findings.push({ stageMultiselect: oldStageFilter ? 'existing API project intersection' : 'server stages', passed: true })
    await page.close()
  }
  // Long lists retain bulk actions at the top and tolerate overlapping requests.
  for (const width of [1440, 1024]) {
    const choices = [...stageLabels, ...Array.from({ length: 60 }, (_, i) => `合成阶段 ${i + 1}`)]
    const { page, state, errors } = await open(width, false, { stageChoices: choices })
    await page.getByText('共 28 条 · 每页 25 条', { exact: true }).waitFor()
    const filter = page.getByRole('combobox', { name: '筛选阶段', exact: true })
    await filter.click()
    const shortcuts = page.getByRole('group', { name: '阶段批量选择', exact: true })
    await shortcuts.getByRole('button', { name: '全选', exact: true }).click()
    await page.waitForFunction(() => new URLSearchParams(location.hash.split('?')[1]).get('stages')?.split(',').includes('合成阶段 60'))
    assert.equal(await filter.innerText(), '已选 64 项')
    const menu = page.locator('.mall-stage-filter-menu')
    await menu.evaluate(el => { el.scrollTop = el.scrollHeight })
    const bounds = await menu.boundingBox(), bulkBounds = await shortcuts.boundingBox()
    assert.ok(bulkBounds.y >= bounds.y && bulkBounds.y + bulkBounds.height < bounds.y + bounds.height, 'bulk actions stay visible at the end of a long list')
    await page.screenshot({ path: join(output, `stage-long-list-${width}.png`), fullPage: true })
    await shortcuts.getByRole('button', { name: '反选', exact: true }).click()
    await page.waitForFunction(() => !location.hash.includes('stages='))
    assert.equal(await filter.innerText(), '全部阶段', 'empty selection retains the existing unfiltered contract')
    await menu.evaluate(el => { el.scrollTop = 0 })
    state.hold = true
    await page.getByRole('option', { name: '方案渗透', exact: true }).click()
    await page.getByRole('option', { name: '合同签订', exact: true }).click()
    await page.getByText('共 14 条 · 每页 25 条', { exact: true }).waitFor()
    assert.ok(state.pending, 'first response is deliberately held')
    await state.pending()
    assert.equal(await page.getByText('共 14 条 · 每页 25 条', { exact: true }).isVisible(), true, 'stale response cannot replace the latest selection')
    await shortcuts.getByRole('button', { name: '反选', exact: true }).click()
    await page.waitForFunction(() => document.querySelector('[aria-label="筛选阶段"][role="combobox"]').textContent.includes('62'))
    await page.getByText('共 14 条 · 每页 25 条', { exact: true }).waitFor()
    assert.ok((await page.locator('.stage-text').allTextContents()).every(label => ['未设置', '自定义阶段'].includes(label)))
    await filter.focus()
    await page.keyboard.press('Alt+a')
    await page.waitForFunction(() => document.querySelector('[aria-label="筛选阶段"][role="combobox"]').textContent.includes('64'))
    await page.keyboard.press('Alt+i')
    await page.waitForFunction(() => !location.hash.includes('stages='))
    await page.keyboard.press('Escape')
    assert.equal(await filter.getAttribute('aria-expanded'), 'false')
    assert.equal(await filter.evaluate(el => el === document.activeElement), true)
    assert.deepEqual(errors, [])
    findings.push({ stageQuickSelection: true, viewport: width, options: 64, bulkActionsSticky: true, overlappingRequests: true, keyboard: true, passed: true })
    await page.close()
  }
  // Exercise the actual row editor and shell guards using isolated persistent API fixtures.
  const editing = await open(1440)
  {
    const { page, state, errors } = editing
    await page.getByRole('button', { name: '编辑第 1 行', exact: true }).click()
    const quote = page.getByRole('textbox', { name: '第 1 行报价单价', exact: true })
    const cost = page.getByRole('textbox', { name: '第 1 行A1 成本单价', exact: true })
    await quote.waitFor()
    assert.equal(await quote.evaluate(el => el === document.activeElement), true)
    assert.equal(await page.getByRole('button', { name: '保存第 1 行', exact: true }).isDisabled(), true)
    await quote.fill('-1')
    await page.getByRole('button', { name: '保存第 1 行', exact: true }).click()
    assert.equal(await quote.getAttribute('aria-invalid'), 'true')
    assert.equal(state.saves.length, 0)
    await quote.fill('125.50'); await cost.fill('70')
    await page.getByRole('button', { name: '刷新', exact: true }).click()
    await page.getByRole('alertdialog', { name: '是否放弃修改' }).waitFor()
    await page.getByRole('button', { name: '继续编辑', exact: true }).click()
    assert.equal(await quote.inputValue(), '125.50')
    await page.getByRole('tab', { name: '按产品汇总', exact: true }).click()
    await page.getByRole('button', { name: '继续编辑', exact: true }).click()
    assert.doesNotMatch(page.url(), /view=products/)
    await page.locator('.platform-sidebar-nav').getByText('迈杰商城', { exact: true }).click()
    await page.getByRole('button', { name: '继续编辑', exact: true }).click()
    assert.match(page.url(), /project-products/)
    await page.getByRole('textbox', { name: '第 1 行单间数量', exact: true }).fill('3')
    await page.getByRole('textbox', { name: '第 1 行备注', exact: true }).fill('隔离测试：财务补录')
    await page.locator('.statistics-table-scroll').evaluate(el => { el.scrollLeft = 0 })
    await page.screenshot({ path: join(output, 'row-edit-1440.png'), fullPage: true })
    state.saveFail = true
    await page.getByRole('button', { name: '保存第 1 行', exact: true }).click()
    await page.getByRole('alert').getByText('隔离测试：保存失败', { exact: true }).waitFor()
    assert.equal(await quote.inputValue(), '125.50')
    state.saveFail = false; state.saveHold = true
    await page.getByRole('button', { name: '保存第 1 行', exact: true }).click()
    await page.getByRole('button', { name: '保存第 1 行', exact: true }).filter({ hasText: '保存中' }).waitFor()
    assert.equal(await page.getByRole('button', { name: '取消编辑第 1 行' }).isDisabled(), true)
    assert.equal(await page.getByRole('tab', { name: '按产品汇总' }).isDisabled(), true)
    for (let i = 0; i < 100 && !state.pendingSave; i++) await new Promise(resolve => setTimeout(resolve, 20))
    assert.ok(state.pendingSave); await state.pendingSave()
    await page.getByRole('status').getByText(/已保存 .* 的 测试多媒体讲台/).waitFor()
    await page.getByRole('button', { name: '编辑第 1 行', exact: true }).waitFor()
    assert.deepEqual(state.saves.at(-1).changes, { quote_unit_price: '125.50', a1_unit_price: '70', item_quantity: '3', remark: '隔离测试：财务补录' })
    assert.equal(rows[0].amount, '1129.5')
    assert.equal(rows[1].quote_unit_price, '100.00')
    await page.getByRole('button', { name: '编辑第 1 行', exact: true }).click()
    await cost.fill('72')
    state.conflict = true
    await page.getByRole('button', { name: '保存第 1 行', exact: true }).click()
    await page.getByRole('button', { name: '重新读取此行' }).waitFor()
    assert.equal(await cost.inputValue(), '72')
    await page.getByRole('button', { name: '重新读取此行' }).click()
    await page.getByRole('button', { name: '继续编辑', exact: true }).click()
    assert.equal(await cost.inputValue(), '72')
    state.conflict = false
    await page.getByRole('button', { name: '重新读取此行' }).click()
    await page.getByRole('button', { name: '确认放弃', exact: true }).click()
    await page.waitForFunction(() => document.querySelector('[aria-label="第 1 行A1 成本单价"]')?.value === '70')
    await page.getByRole('button', { name: '取消编辑第 1 行' }).click()
    await page.getByRole('button', { name: '编辑第 1 行', exact: true }).waitFor()
    await page.getByRole('button', { name: '仅看缺价', exact: true }).click()
    await page.waitForURL(/missing=1/)
    await page.getByRole('button', { name: '编辑第 1 行', exact: true }).waitFor()
    assert.ok(await page.locator('.missing-price').count() > 0)
    await page.getByRole('button', { name: '重置', exact: true }).click()
    await page.getByRole('combobox', { name: '筛选报价单价', exact: true }).click()
    await page.getByRole('option', { name: '未填写', exact: true }).click()
    await page.waitForURL(/quote_unit_price=missing/)
    await page.getByRole('button', { name: '重置', exact: true }).click()
    // Group rows remain independently editable; sources paginate on the server.
    rows.push(...Array.from({ length: 4 }, (_, i) => ({ ...rows[0], id: 100 + i, revision: `extra-${i}` })))
    await page.getByRole('tab', { name: '按产品汇总', exact: true }).click()
    await page.getByRole('button', { name: '查看 测试多媒体讲台 的全部来源明细' }).click()
    await page.getByRole('button', { name: '下一页明细', exact: true }).click()
    await page.getByRole('button', { name: '编辑第 11 行', exact: true }).click()
    await page.getByRole('textbox', { name: '第 11 行报价单价', exact: true }).fill('0')
    await page.getByRole('button', { name: '保存第 11 行', exact: true }).click()
    await page.getByRole('button', { name: '编辑第 11 行', exact: true }).waitFor()
    assert.equal(rows.find(r => r.id === state.saves.at(-1).id).quote_unit_price, '0')
    await page.locator('.statistics-table-scroll').evaluate(el => { el.scrollLeft = 0 })
    await page.screenshot({ path: join(output, 'product-source-edit-1440.png'), fullPage: true })
    await page.getByRole('button', { name: '编辑第 11 行', exact: true }).click()
    await page.getByRole('textbox', { name: '第 11 行报价单价', exact: true }).fill('')
    await page.getByRole('button', { name: '保存第 11 行', exact: true }).click()
    await page.getByRole('button', { name: '编辑第 11 行', exact: true }).waitFor()
    assert.equal(state.saves.at(-1).changes.quote_unit_price, null)
    await page.getByRole('tab', { name: '项目产品明细', exact: true }).click()
    state.admin = false
    await page.getByRole('button', { name: '刷新', exact: true }).click()
    await page.waitForFunction(() => !document.querySelector('[aria-label="筛选A0 单价"]'))
    assert.equal(await page.getByRole('columnheader', { name: 'BOM 单价', exact: true }).count(), 0)
    state.readonly = true
    await page.getByRole('button', { name: '刷新', exact: true }).click()
    await page.waitForFunction(() => document.querySelector('[aria-label="编辑第 1 行"]')?.disabled)
    state.legacy = true
    await page.getByRole('button', { name: '刷新', exact: true }).click()
    await page.getByText('当前服务仅支持查看，行补录功能待接口发布后开放。', { exact: true }).waitFor()
    assert.equal(await page.getByRole('button', { name: '仅看缺价', exact: true }).isDisabled(), true)
    assert.deepEqual(errors, [])
    findings.push({ rowEditing: 'save/cancel, draft guards, failures, 409, busy lock, missing/zero, permissions, paged source rows, old API compatibility', passed: true })
    await page.close()
  }
  for (const width of [1440, 1024]) {
    const original = { ...rows[0] }
    Object.assign(rows[0], { a1_unit_price: null, quote_unit_price: '100.00', a0_unit_price: '0.00', bom_unit_price: null })
    const { page, state, errors } = await open(width, false, { priceLookup: true })
    await page.getByRole('button', { name: '编辑第 1 行', exact: true }).click()
    const fill = page.getByRole('button', { name: '补齐第 1 行参考价', exact: true })
    await fill.click()
    assert.equal(await page.getByRole('textbox', { name: '第 1 行A1 成本单价', exact: true }).inputValue(), '12.35')
    assert.equal(await page.getByRole('textbox', { name: '第 1 行A0 单价', exact: true }).inputValue(), '0.00')
    assert.equal(await page.getByRole('textbox', { name: '第 1 行BOM 单价', exact: true }).inputValue(), '')
    assert.equal(state.saves.length, 0, 'price preview must not save')
    await page.getByRole('status').getByText('已从兜底库补齐 1 项参考价，点击“保存”后生效。', { exact: true }).waitFor()
    await page.getByRole('textbox', { name: '第 1 行A1 成本单价', exact: true }).fill('33')
    await fill.click()
    assert.equal(await page.getByRole('textbox', { name: '第 1 行A1 成本单价', exact: true }).inputValue(), '33', 'preserve unsaved manual price')
    state.lookupFail = true
    await fill.click()
    await page.getByRole('alert').getByText('隔离测试：产品档案取价失败', { exact: true }).waitFor()
    assert.equal(await page.getByRole('textbox', { name: '第 1 行A1 成本单价', exact: true }).inputValue(), '33')
    state.lookupFail = false
    await page.getByRole('textbox', { name: '第 1 行A1 成本单价', exact: true }).fill('')
    await fill.click()
    await page.getByRole('textbox', { name: '第 1 行A1 成本单价', exact: true }).scrollIntoViewIfNeeded()
    await page.screenshot({ path: join(output, `price-completion-${width}.png`), fullPage: true })
    await page.getByRole('button', { name: '保存第 1 行', exact: true }).click()
    await page.getByRole('button', { name: '编辑第 1 行', exact: true }).waitFor()
    assert.equal(state.saves.at(-1).price_lookup_token, 'isolated-preview-token')
    assert.deepEqual(state.saves.at(-1).changes, { a1_unit_price: '12.35' })
    assert.deepEqual(errors, [])
    await page.close(); Object.assign(rows[0], original)
  }
  findings.push({ priceCompletion: 'preview does not write, fills blanks only, preserves manual values and zero, retains input on failure, explicit save carries source token', passed: true })
  {
    const original = { ...rows[0] }
    Object.assign(rows[0], { a1_unit_price: null, quote_unit_price: '100.00' })
    const { page, state, errors } = await open(1440, false, { admin: false, a1Allowed: false, priceLookup: true })
    await page.getByRole('button', { name: '编辑第 1 行', exact: true }).click()
    assert.equal(await page.getByRole('textbox', { name: '第 1 行A1 成本单价', exact: true }).count(), 0, 'sales cannot manually edit even with old API editable_fields')
    await page.getByRole('textbox', { name: '第 1 行报价单价', exact: true }).fill('126')
    await page.getByRole('button', { name: '补齐第 1 行参考价', exact: true }).click()
    await page.getByText('参考价 · 保存后生效', { exact: true }).waitFor()
    assert.equal(state.saves.length, 0)
    await page.screenshot({ path: join(output, 'sales-reference-price.png'), fullPage: true })
    await page.getByRole('button', { name: '保存第 1 行', exact: true }).click()
    await page.getByRole('button', { name: '编辑第 1 行', exact: true }).waitFor()
    assert.deepEqual(state.saves.at(-1).changes, { quote_unit_price: '126', a1_unit_price: '12.35' })
    assert.equal(state.saves.at(-1).price_lookup_token, 'isolated-preview-token')
    assert.deepEqual(errors, [])
    await page.close(); Object.assign(rows[0], original)
    findings.push({ a1Permission: 'sales can edit quote and accept signed missing reference price without manual A1 input', passed: true })
  }
  const compatibility = await open(1440, false, { oldStages: true, stageFail: true })
  {
    const { page, state, errors } = compatibility
    await page.getByRole('alert').getByText(/项目阶段读取失败/).waitFor()
    state.stageFail = false
    await page.getByRole('button', { name: '重试', exact: true }).click()
    await page.locator('.stage-text').first().waitFor()
    assert.deepEqual((await page.locator('.stage-text').allTextContents()).slice(0, 4), stageLabels)
    assert.equal(state.stageRequests, 2, 'one summary request per load, including failed attempt')
    await page.getByRole('button', { name: '编辑第 1 行', exact: true }).click()
    await page.getByRole('textbox', { name: '第 1 行报价单价', exact: true }).waitFor()
    assert.equal(await page.locator('.stage-text').first().innerText(), stageLabels[0])
    assert.equal(state.stageRequests, 2, 'editing reuses the same project summary')
    await page.getByRole('button', { name: '取消编辑第 1 行', exact: true }).click()
    stageValues[0] = 'project_signed'
    await page.getByRole('button', { name: '刷新', exact: true }).click()
    await page.locator('.stage-text').first().getByText('项目签订', { exact: true }).waitFor()
    await page.screenshot({ path: join(output, 'stage-production-api-compatibility.png'), fullPage: true })
    assert.equal(state.stageRequests, 3, 'refresh reloads CRM project stages')
    stageValues[0] = '方案渗透'
    assert.deepEqual(errors, [])
    findings.push({ stages: 'current CRM snapshot, labels, distinct status, fixed columns, source rows, old API summary, retry and refresh', passed: true })
    await page.close()
  }
  const denied = await open(1440, true)
  await denied.page.waitForURL(/access-denied/)
  assert.equal(denied.requests.length, 0)
  assert.equal(await denied.page.locator('.platform-sidebar-nav').getByText('项目产品统计', { exact: true }).count(), 0)
  await denied.page.close()
  const mobile = await open(390)
  await mobile.page.getByText('请在电脑端查看项目产品统计。', { exact: true }).waitFor()
  assert.equal(await mobile.page.locator('.desktop-statistics').isVisible(), false)
  assert.equal(await mobile.page.locator('.mobile-nav-panel').getByText('项目产品统计', { exact: true }).count(), 0)
  assert.deepEqual(mobile.errors, [])
  await mobile.page.close()
  findings.push({ permissions: 'denied route and menu', mobile: 'desktop content hidden', passed: true })
  await writeFile(join(output, 'browser-results.json'), JSON.stringify(findings, null, 2))
  console.log(JSON.stringify({ passed: true, findings, screenshots: output }))
} catch (error) {
  if (activePage && !activePage.isClosed()) {
    console.error(await activePage.locator('body').innerText())
    await activePage.screenshot({ path: join(output, 'failure.png'), fullPage: true })
  }
  throw error
} finally {
  await browser?.close()
  await server.close()
  await rm(cacheDir, { recursive: true, force: true })
}
