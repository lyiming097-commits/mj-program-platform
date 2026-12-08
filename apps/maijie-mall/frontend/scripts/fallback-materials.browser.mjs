import assert from 'node:assert/strict'
import { mkdir, mkdtemp, rm, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright')
const root = fileURLToPath(new URL('../', import.meta.url))
const cacheDir = await mkdtemp(join(tmpdir(), 'fallback-browser-'))
const output = process.env.SCREENSHOT_DIR || await mkdtemp(join(tmpdir(), 'fallback-evidence-'))
await mkdir(output, { recursive: true })
const server = await createServer({ root, cacheDir, server: { host: '127.0.0.1', port: 0, hmr: false, watch: null } })
let browser
const findings = []
const priceFields = [{ key: 'a1_price', label: 'A1' }, { key: 'a0_price', label: '含税A0' }, { key: 'tax_cost', label: '含税成本' }]
try {
  await server.listen()
  const origin = `http://127.0.0.1:${server.httpServer.address().port}`
  browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH || undefined })
  async function open(width = 1440, options = {}) {
    const state = { fail: false, saveFail: false, conflict: false, manage: true, denied: false, holdSave: false, writes: [], ...options }
    state.rows = Array.from({ length: 28 }, (_, i) => ({ id: i + 1, batch_id: 1, revision: 0,
      kingdee_code: `001.${String(i + 1).padStart(3, '0')}`, name: `隔离测试物料 ${i + 1}`, model: `TEST-${i + 1}`, unit: '台', material_attribute: '外购物料',
      prices: { a1_price: i ? '0' : null, a0_price: '0', tax_cost: '688.1234567890123' },
      conflicts: i ? {} : { a1_price: [{ row: 2, value: '722.4' }, { row: 3, value: '724.210526315789' }] },
      source_rows: [i + 2], updated_by: '', updated_at: null,
    }))
    const expose = row => state.manage ? structuredClone(row) : { ...row, prices: { a1_price: row.prices.a1_price }, conflicts: { ...row.conflicts } }
    const page = await browser.newPage({ viewport: { width, height: width === 1024 ? 768 : width === 390 ? 844 : 960 } })
    page.setDefaultTimeout(15000)
    const errors = []
    page.on('pageerror', error => errors.push(error.message))
    await page.route('**/*', route => new URL(route.request().url()).origin === origin ? route.continue() : route.abort())
    await page.route('**/api/**', async route => {
      const req = route.request(), url = new URL(req.url()), path = url.pathname
      if (!path.startsWith('/api/')) return route.continue()
      const success = data => route.fulfill({ json: { success: true, data } })
      const failure = (status, message, code) => route.fulfill({ status, json: { success: false, message, code } })
      if (path === '/api/auth/session/validate') return route.fulfill({ json: { userId: 'fallback-browser', name: '隔离测试用户', sessionId: 'test', canUseSystemAdmin: false } })
      if (path === '/api/maijie-mall/auth/me') return success({ id: 1, name: '隔离测试用户', permissions: state.denied ? ['mall.menu'] : ['system.menu', 'mall.menu', 'fallback_price.view', ...(state.manage ? ['fallback_price.manage'] : [])], roles: [] })
      if (path === '/api/maijie-mall/roles/assignments') return success({ roles: [{ code: 'fallback_price_maintainer', name: '兜底库维护员', note: '维护全部兜底物料' }], items: [], revision: 0, configured: true })
      if (path === '/api/maijie-mall/roles/assignments/directory') return success({ departments: [], employees: [], orgRevision: 1 })
      if (path.startsWith('/api/maijie-mall/fallback-materials')) {
        if (state.denied) return failure(403, '无权限')
        if (state.fail) return failure(state.missing ? 404 : 503, '隔离测试：服务暂不可用')
        const id = Number(path.split('/').at(-1)), row = state.rows.find(item => item.id === id)
        if (req.method() === 'GET') {
          if (id) return row ? success(expose(row)) : failure(404, '物料不存在')
          const params = url.searchParams
          const filtered = state.rows.filter(row => (!params.get('q') || `${row.kingdee_code} ${row.name} ${row.model}`.includes(params.get('q')))
            && (!params.get('state') || (params.get('state') === 'conflict' ? Object.keys(row.conflicts).length : row.prices.a1_price == null)))
          const current = Number(params.get('page') || 1), size = Number(params.get('page_size') || 25)
          return success({ items: filtered.slice((current - 1) * size, current * size).map(expose), total: filtered.length, can_manage: state.manage,
            price_fields: state.manage ? priceFields : priceFields.slice(0, 1), batch: { id: 1, source_file: '隔离测试.xlsx', source_row_count: 29 } })
        }
        const payload = req.postDataJSON()
        state.writes.push({ method: req.method(), id, payload })
        const save = async () => {
          if (state.saveFail) return failure(503, '隔离测试：保存失败')
          if (state.conflict) return failure(409, '物料已被其他人修改，请重新读取', 'FALLBACK_REVISION_CONFLICT')
          if (req.method() === 'DELETE') { state.rows = state.rows.filter(item => item.id !== id); return success(row) }
          let next = row
          if (req.method() === 'POST') { next = { id: 100, revision: 0, source_rows: [], conflicts: {}, prices: {} }; state.rows.push(next) }
          Object.assign(next, Object.fromEntries(Object.entries(payload).filter(([key]) => !['prices', 'revision'].includes(key))))
          Object.assign(next.prices, payload.prices)
          for (const key of Object.keys(payload.prices)) delete next.conflicts[key]
          next.revision++; next.updated_by = '隔离测试维护员'; next.updated_at = '2026-11-13T06:00:00Z'
          return success(expose(next))
        }
        if (state.holdSave) { state.pendingSave = save; return }
        return save()
      }
      return success([])
    })
    await page.goto(`${origin}/maijie-mall/#/fallback-materials`)
    return { page, state, errors }
  }
  for (const width of [1440, 1024]) {
    const { page, state, errors } = await open(width)
    try { await page.getByText('共 28 条物料', { exact: true }).waitFor() }
    catch (error) { console.error(JSON.stringify({ url: page.url(), errors, body: await page.locator('body').innerText() })); await page.screenshot({ path: join(output, 'failure.png') }); throw error }
    assert.equal(await page.locator('tbody tr').count(), 25)
    assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth))
    // The edit action stays reachable before and after horizontal scrolling.
    const list = page.getByRole('region', { name: '兜底物料列表', exact: true })
    const editRow = page.getByRole('button', { name: '编辑物料 001.002', exact: true })
    assert.equal(await page.getByRole('button', { name: /^编辑物料 / }).count(), 25)
    for (const scrollToEnd of [false, true]) {
      await list.evaluate((el, end) => { el.scrollLeft = end ? el.scrollWidth : 0 }, scrollToEnd)
      const listBox = await list.boundingBox(), actionBox = await editRow.boundingBox()
      assert.ok(actionBox.x >= listBox.x && actionBox.x + actionBox.width <= listBox.x + listBox.width + 1)
    }
    await list.evaluate(el => { el.scrollLeft = 0 })
    await page.screenshot({ path: join(output, `fallback-${width}.png`), fullPage: true })
    // Opening from the row reads the latest version, then edits all business fields.
    state.rows[1].unit = '套'; state.rows[1].revision = 7
    await editRow.focus(); await page.keyboard.press('Enter')
    await page.getByRole('dialog', { name: '编辑兜底物料', exact: true }).waitFor()
    assert.equal(await page.getByLabel('单位', { exact: true }).inputValue(), '套')
    await page.getByLabel('单位', { exact: true }).fill('件')
    await page.getByLabel('物料属性', { exact: true }).fill('自制物料')
    await page.getByLabel('A1', { exact: true }).fill('12.1234567890123')
    await page.getByLabel('含税A0', { exact: true }).fill('0')
    await page.getByLabel('含税成本', { exact: true }).fill('')
    await page.locator('.platform-detail-drawer-panel').evaluate(async el => { await Promise.all(el.getAnimations().map(animation => animation.finished)) })
    await page.screenshot({ path: join(output, `fallback-row-edit-${width}.png`), fullPage: true })
    await page.getByRole('button', { name: '保存', exact: true }).click()
    await page.getByRole('dialog', { name: '兜底物料详情', exact: true }).waitFor()
    assert.deepEqual(state.writes.at(-1), { method: 'PATCH', id: 2, payload: {
      batch_id: 1, revision: 7, unit: '件', material_attribute: '自制物料', prices: { a1_price: '12.1234567890123', tax_cost: null },
    } })
    await page.getByRole('button', { name: '关闭', exact: true }).click()
    await page.getByRole('dialog').waitFor({ state: 'hidden' })
    assert.equal(await editRow.evaluate(el => document.activeElement === el), true)
    await editRow.click()
    await page.getByRole('dialog', { name: '编辑兜底物料', exact: true }).waitFor()
    assert.equal(await page.getByLabel('A1', { exact: true }).inputValue(), '12.1234567890123')
    assert.equal(await page.getByLabel('含税成本', { exact: true }).inputValue(), '')
    await page.getByRole('button', { name: '取消', exact: true }).click()
    assert.equal(state.writes.length, 1)
    await page.getByRole('button', { name: '下一页', exact: true }).click()
    await page.getByText('第 2 / 2 页', { exact: true }).waitFor()
    await page.getByLabel('搜索物料', { exact: true }).fill('TEST-1')
    await page.getByRole('button', { name: '查询', exact: true }).click()
    await page.waitForURL(/q=TEST-1/)
    assert.ok(!page.url().includes('page=2'))
    await page.getByRole('button', { name: '重置', exact: true }).click()
    await page.getByRole('button', { name: '查看物料 001.001', exact: true }).click()
    await page.getByRole('button', { name: '编辑', exact: true }).waitFor()
    await page.locator('.platform-detail-drawer-panel').evaluate(async el => { await Promise.all(el.getAnimations().map(animation => animation.finished)) })
    const drawerBox = await page.locator('.platform-detail-drawer-panel').boundingBox()
    assert.ok(Math.abs(drawerBox.width - width / 2) < 1 && drawerBox.x + drawerBox.width <= width + 1)
    await page.screenshot({ path: join(output, `fallback-conflict-${width}.png`), fullPage: true })
    await page.getByRole('button', { name: '编辑', exact: true }).click()
    await page.getByLabel('产品名称', { exact: true }).fill('修改未保存')
    // A pointer crossing the backdrop must not close the drawer.
    const panel = await page.locator('.fallback-group').first().boundingBox()
    await page.mouse.move(panel.x + 30, panel.y + 30); await page.mouse.down(); await page.mouse.move(20, 200); await page.mouse.up()
    assert.equal(await page.getByRole('dialog').count(), 1)
    await page.getByRole('button', { name: '关闭兜底物料详情' }).click()
    await page.getByText('是否放弃修改', { exact: true }).waitFor()
    await page.getByRole('button', { name: '继续编辑', exact: true }).click()
    assert.equal(await page.getByLabel('产品名称', { exact: true }).inputValue(), '修改未保存')
    state.saveFail = true
    await page.getByRole('button', { name: '保存', exact: true }).click()
    await page.locator('.fallback-operation-error').getByText('隔离测试：保存失败', { exact: false }).waitFor()
    assert.equal(await page.getByLabel('产品名称', { exact: true }).inputValue(), '修改未保存')
    state.saveFail = false
    state.conflict = true
    await page.getByRole('button', { name: '保存', exact: true }).click()
    await page.locator('.fallback-operation-error').getByText('物料已被其他人修改，请重新读取', { exact: false }).waitFor()
    assert.equal(await page.getByRole('button', { name: '保存', exact: true }).isDisabled(), true)
    state.conflict = false
    await page.getByRole('button', { name: '重新读取', exact: true }).click()
    await page.getByRole('button', { name: '确认放弃', exact: true }).click()
    await page.getByRole('button', { name: '编辑', exact: true }).click()
    await page.getByLabel('A1', { exact: true }).fill('0')
    state.holdSave = true
    await page.getByRole('button', { name: '保存', exact: true }).click()
    await page.waitForFunction(() => document.querySelector('.fallback-close')?.disabled)
    await page.keyboard.press('Escape')
    assert.equal(await page.getByRole('dialog').count(), 1)
    state.holdSave = false; await state.pendingSave()
    await page.getByRole('button', { name: '编辑', exact: true }).waitFor()
    assert.deepEqual(state.writes.at(-1).payload.prices, { a1_price: '0' })
    assert.equal(state.rows[0].prices.tax_cost, '688.1234567890123')
    assert.deepEqual(state.rows[0].conflicts, {})
    await page.locator('.el-message').first().waitFor({ state: 'hidden' })
    await page.screenshot({ path: join(output, `fallback-detail-${width}.png`), fullPage: true })
    await page.getByRole('button', { name: '删除', exact: true }).click()
    await page.getByRole('button', { name: '取消', exact: true }).click()
    assert.equal(state.rows.length, 28)
    await page.getByRole('button', { name: '删除', exact: true }).click()
    await page.getByRole('button', { name: '确认删除', exact: true }).click()
    await page.getByText('共 27 条物料', { exact: true }).waitFor()
    await page.getByRole('button', { name: '新增物料', exact: true }).click()
    await page.getByLabel('金蝶代码', { exact: true }).fill('000.NEW')
    await page.getByLabel('产品名称', { exact: true }).fill('隔离新物料')
    await page.getByLabel('A1', { exact: true }).fill('0')
    await page.getByLabel('含税A0', { exact: true }).fill('12.1234567890123')
    await page.getByRole('button', { name: '保存', exact: true }).click()
    await page.getByRole('button', { name: '编辑', exact: true }).waitFor()
    assert.equal(state.writes.at(-1).payload.prices.a0_price, '12.1234567890123')
    await page.getByRole('button', { name: '关闭', exact: true }).click()
    // Parent navigation guards preserve drafts even when navigation is programmatic.
    await page.getByRole('button', { name: '新增物料', exact: true }).click()
    await page.getByLabel('产品名称', { exact: true }).fill('路由保护草稿')
    await page.evaluate(() => { window.location.hash = '#/system/roles?role=fallback_price_maintainer' })
    await page.getByText('是否放弃修改', { exact: true }).waitFor()
    await page.getByRole('button', { name: '继续编辑', exact: true }).click()
    assert.equal(await page.getByLabel('产品名称', { exact: true }).inputValue(), '路由保护草稿')
    await page.getByRole('button', { name: '取消', exact: true }).click()
    await page.getByRole('button', { name: '确认放弃', exact: true }).click()
    await page.getByRole('button', { name: '配置维护对象', exact: true }).click()
    await page.waitForURL(/role=fallback_price_maintainer/)
    await page.getByText('维护全部兜底物料', { exact: true }).waitFor()
    assert.deepEqual(errors, [])
    findings.push({ width, passed: 'visible sticky row edit, keyboard/focus return, latest revision, field save/reopen, list, URL search/pagination, CRUD, conflict, zero, precision, failed save, dirty/backdrop/busy protection, permissions link' })
    await page.close()
  }
  for (const mode of ['readonly', 'denied', 'missing', 'empty', 'mobile']) {
    const { page, state, errors } = await open(mode === 'mobile' ? 390 : 1440, { manage: mode !== 'readonly', denied: mode === 'denied', fail: mode === 'missing', missing: mode === 'missing' })
    if (mode === 'denied') { await page.waitForURL(/access-denied/); assert.equal(state.writes.length, 0) }
    else if (mode === 'missing') { await page.getByText('兜底库管理接口尚未上线，当前预览暂不能读取或维护正式数据。', { exact: true }).waitFor(); assert.equal(await page.getByRole('button', { name: '新增物料' }).count(), 0) }
    else if (mode === 'mobile') { await page.getByText('请在电脑端查看和维护兜底库。', { exact: true }).waitFor(); assert.equal(await page.getByRole('button', { name: '新增物料' }).isVisible(), false); await page.screenshot({ path: join(output, 'fallback-mobile.png') }) }
    else {
      await page.getByText('共 28 条物料', { exact: true }).waitFor()
      if (mode === 'readonly') {
        assert.equal(await page.getByRole('columnheader', { name: '含税A0' }).count(), 0)
        assert.equal(await page.getByRole('columnheader', { name: '操作', exact: true }).count(), 0)
        assert.equal(await page.getByRole('button', { name: /^编辑物料 / }).count(), 0)
        assert.equal(await page.getByRole('button', { name: '新增物料' }).count(), 0)
        await page.getByRole('button', { name: '查看物料 001.001', exact: true }).click()
        assert.equal(await page.getByRole('button', { name: '编辑', exact: true }).count(), 0)
      } else {
        state.rows = []; await page.getByRole('button', { name: '刷新', exact: true }).click()
        await page.getByText('暂无兜底物料，可新增物料', { exact: true }).waitFor()
        state.fail = true; await page.getByRole('button', { name: '刷新', exact: true }).click()
        await page.locator('.fallback-state').getByText('隔离测试：服务暂不可用', { exact: true }).waitFor()
        state.fail = false; await page.getByRole('button', { name: '重新加载', exact: true }).click()
        await page.getByText('暂无兜底物料，可新增物料', { exact: true }).waitFor()
      }
    }
    assert.deepEqual(errors, []); findings.push({ mode, passed: true }); await page.close()
  }
  await writeFile(join(output, 'summary.json'), JSON.stringify(findings, null, 2))
  console.log(JSON.stringify({ passed: true, findings, output }, null, 2))
} finally { await browser?.close(); await server.close(); await rm(cacheDir, { recursive: true, force: true }) }
