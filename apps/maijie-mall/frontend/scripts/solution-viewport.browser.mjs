import assert from 'node:assert/strict'
import { mkdtemp, mkdir, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright')
const root = process.env.MALL_FRONTEND_ROOT || fileURLToPath(new URL('../', import.meta.url))
const output = process.env.MALL_TEST_OUTPUT
  ? resolve(process.env.MALL_TEST_OUTPUT) : await mkdtemp(join(tmpdir(), 'mall-solution-viewport-'))
await mkdir(output, { recursive: true })
const server = process.env.MALL_FRONTEND_ORIGIN ? null : await createServer({
  root, cacheDir: join(output, 'vite-cache'),
  server: { host: '127.0.0.1', port: 0, hmr: false, watch: null },
})
await server?.listen()
const origin = process.env.MALL_FRONTEND_ORIGIN || `http://127.0.0.1:${server.httpServer.address().port}`
const results = []
let browser

function fixtureItems(project, count) {
  return Array.from({ length: count + (project ? 2 : 0) }, (_, index) => ({
    id: index + 1, lineage_key: `viewport-${index}`, product_id: null,
    product_name: `视口测试设备 ${index + 1}`, quantity: 1,
    classroom_type: project ? (index < count ? '教室一' : '教室二') : '',
    a1_unit_price: 100, cost_price: 100, unit_price: 200, discount: 1,
    dealer_unit_price: 200, actual_factory_unit_price: 200, bid_unit_price: 200,
    dealer_margin_rate: 0, budget_audit_margin_rate: 0, bid_adjustment: 0,
    snapshot_json: {
      name: `视口测试设备 ${index + 1}`, model: `VIEW-${index + 1}`, brand: '测试品牌', unit: '台',
      temp_product_id: index + 1000, category_path: ['视口测试'],
      classroom_category: { group_key: 'equipment', group_name: '设备', child_key: 'display', child_name: '显示设备' },
    },
  }))
}

async function openScenario(scenario) {
  const context = await browser.newContext({ viewport: { width: 1440, height: 960 } })
  const page = await context.newPage()
  page.setDefaultTimeout(15000)
  const errors = []
  const diagnostics = []
  const writes = []
  page.on('pageerror', error => errors.push(error.message))
  page.on('console', message => { if (message.type() === 'error') diagnostics.push(message.text()) })
  page.on('requestfailed', request => diagnostics.push(`${request.url()}: ${request.failure()?.errorText}`))
  const items = fixtureItems(scenario.project, scenario.count)
  const orderType = scenario.project ? '项目销售' : '产品销售'
  const payload = {
    name: '视口隔离测试', remark: '', items, extraClassrooms: [],
    roomDiscounts: {}, roomCounts: scenario.project ? { 教室一: 1, 教室二: 1 } : {},
    roomNumbers: {}, proposalDiscountPercent: 100, quoteTargets: {}, quoteUnits: [],
    auxiliaryFees: { mode: 'manual', items: [] },
  }
  const solution = {
    id: 1, name: payload.name, version_no: 0, review_status: 'draft', created_by_id: 1,
    opportunity_id: 1, opportunity_order_type: orderType, discount: 1, items,
    classroom_configs: scenario.project ? { 教室一: { count: 1 }, 教室二: { count: 1 } } : {},
    public_auxiliary_fees: { revision: 0, auxiliary_fees: payload.auxiliaryFees },
  }
  const template = {
    id: 1, name: payload.name, scope: scenario.scope || 'company', can_edit: true,
    business_type: scenario.project ? 'project' : 'product', payload,
  }
  let draft = null
  let revision = 0
  // Every API is isolated, including background pages and autosave requests.
  await page.route('**/*', route => new URL(route.request().url()).origin === origin ? route.continue() : route.abort())
  await page.route('**/api/**', async route => {
    const request = route.request()
    const path = new URL(request.url()).pathname
    if (!path.startsWith('/api/')) return route.continue()
    if (path === '/api/auth/session/validate') return route.fulfill({ json: {
      userId: 'viewport-test', name: '视口测试', sessionId: 'isolated', canUseSystemAdmin: false,
    } })
    const endpoint = path.replace('/api/maijie-mall', '')
    let data = []
    if (endpoint === '/auth/me') data = { id: 1, name: '视口测试', roles: ['admin'], permissions: ['*'] }
    else if (endpoint === '/opportunities/1') data = { id: 1, name: '视口测试项目', order_type: orderType, owner_id: 1 }
    else if (endpoint === '/solutions/1') data = solution
    else if (endpoint === '/solution-templates/1') data = template
    else if (endpoint === '/solutions/1/auxiliary-fees') data = solution.public_auxiliary_fees
    else if (endpoint.endsWith('/working-draft')) {
      if (request.method() === 'PUT') {
        draft = request.postDataJSON()
        writes.push(structuredClone(draft))
        revision += 1
      }
      data = draft ? { payload: draft, revision: String(revision) }
        : scenario.template ? { payload: null, revision: '0' } : null
    }
    return route.fulfill({ json: { success: true, data } })
  })
  const path = scenario.template
    ? `/solution-templates/1/edit?tab=${scenario.scope || 'company'}`
    : '/opportunity/1/solution/1'
  await page.goto(`${origin}/maijie-mall/#${path}`)
  try {
    await page.locator('.working-draft-status').getByText('工作草稿已保存', { exact: true }).waitFor()
  } catch (error) {
    await page.screenshot({ path: join(output, `${scenario.name}-load-failure.png`) })
    console.error({ scenario: scenario.name, errors, diagnostics, url: page.url(), text: await page.locator('body').innerText(), output })
    throw error
  }
  if (scenario.project) await page.locator('.classroom-overview-table').getByText('教室一', { exact: true }).click()
  await page.locator('.solution-table').waitFor()
  return { page, context, scenario, errors, writes }
}

async function alignEditor(page, product) {
  // Align the whole editing region, including the product-sales toolbar.
  await page.waitForFunction(productBusiness => {
    const panel = document.querySelector('.classroom-detail-panel')
    if (!panel) return false
    const scrollport = panel.closest('.el-drawer__body')
    const start = productBusiness ? document.querySelector('.classroom-toolbar') : panel
    const footer = document.querySelector('.summary-actions')
    scrollport.scrollTop += start.getBoundingClientRect().top - scrollport.getBoundingClientRect().top
    return Math.abs(start.getBoundingClientRect().top - scrollport.getBoundingClientRect().top) < 2
      && Math.abs(panel.getBoundingClientRect().bottom - footer.getBoundingClientRect().top) < 3
  }, product)
}

async function metrics(page) {
  return page.evaluate(() => {
    const table = document.querySelector('.solution-table')
    const panel = document.querySelector('.classroom-detail-panel')
    const footer = document.querySelector('.summary-actions')
    const scrollport = panel.closest('.el-drawer__body')
    const wrap = table.querySelector('.el-table__body-wrapper .el-scrollbar__wrap')
    return {
      tableHeight: table.getBoundingClientRect().height,
      panelBottom: panel.getBoundingClientRect().bottom,
      footerTop: footer.getBoundingClientRect().top,
      footerBottom: footer.getBoundingClientRect().bottom,
      scrollTop: scrollport.scrollTop, tableScrollTop: wrap.scrollTop,
      tableScrollLeft: wrap.scrollLeft, tableClientHeight: wrap.clientHeight,
      tableScrollHeight: wrap.scrollHeight, viewportHeight: window.innerHeight,
    }
  })
}

async function nextFrames(page) {
  await page.evaluate(() => new Promise(resolveFrame => requestAnimationFrame(() => requestAnimationFrame(resolveFrame))))
}

async function checkScrolling(x) {
  const { page } = x
  const before = await metrics(page)
  await page.locator('.solution-table .el-table__body-wrapper .el-scrollbar__wrap').evaluate(node => {
    node.scrollTop = 100
    node.scrollLeft = 220
  })
  await nextFrames(page)
  const inside = await metrics(page)
  assert.ok(inside.tableScrollLeft > 0, '宽表可横向滚动')
  if (x.scenario.count > 20) assert.ok(inside.tableScrollTop > 0, '长清单在表内滚动')
  assert.equal(inside.scrollTop, before.scrollTop, '表内滚动不移动外层工作区')
  await page.locator('.classroom-detail-panel').evaluate(node => { node.closest('.el-drawer__body').scrollTop += 80 })
  await nextFrames(page)
  const outside = await metrics(page)
  assert.equal(outside.tableHeight, before.tableHeight, '外层滚动不改变表格高度')
  assert.equal(outside.footerTop, before.footerTop, '底部操作栏始终固定')
  await page.getByRole('region', { name: '辅助费用', exact: true }).scrollIntoViewIfNeeded()
  await page.getByRole('region', { name: '清单预览设置' }).scrollIntoViewIfNeeded()
  await page.locator('.classroom-detail-panel').evaluate(node => {
    const scrollport = node.closest('.el-drawer__body')
    scrollport.scrollTop = scrollport.scrollHeight
  })
  const preview = await page.getByRole('region', { name: '清单预览设置' }).boundingBox()
  assert.ok(preview.y >= 0 && preview.y + preview.height <= outside.footerTop + 2, '下滚可完整查看预览入口')
}

try {
  browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH || undefined })
  const scenarios = [
    { name: 'template-project-company', template: true, project: true, count: 32 },
    { name: 'template-project-personal-sparse', template: true, project: true, scope: 'personal', count: 2 },
    { name: 'solution-project', project: true, count: 32 },
    { name: 'template-product-company', template: true, count: 32 },
    { name: 'template-product-personal-sparse', template: true, scope: 'personal', count: 2 },
    { name: 'solution-product', count: 32 },
    { name: 'solution-product-sparse', count: 2 },
  ]
  for (const scenario of scenarios) {
    const x = await openScenario(scenario)
    const { page } = x
    try {
      for (const [width, height] of [[1440, 960], [1920, 1080], [1024, 768]]) {
        await page.setViewportSize({ width, height })
        await alignEditor(page, !scenario.project)
        const current = await metrics(page)
        assert.ok(current.tableHeight >= 240)
        assert.ok(Math.abs(current.footerBottom - height) < 2, '操作栏位于浏览器底部')
        assert.ok(Math.abs(current.panelBottom - current.footerTop) < 3, '编辑区填满标题栏与操作栏之间的空间')
        if (height >= 960) assert.ok(current.tableHeight > 438, '高窗口利用原 438px 以外的空间')
        await checkScrolling(x)
        results.push({ scenario: scenario.name, width, height, tableHeight: current.tableHeight })
      }

      for (const [width, height] of [[1370, 900], [1250, 840], [1100, 760], [980, 680]]) {
        await page.setViewportSize({ width, height })
        await alignEditor(page, !scenario.project)
      }
      await page.setViewportSize({ width: 1440, height: 960 })
      await page.getByRole('region', { name: '清单预览设置' }).getByText('报价清单', { exact: true }).click()
      await page.locator('.solution-preview-pane').waitFor()
      await alignEditor(page, !scenario.project)
      if (scenario.name === 'template-project-company') {
        await page.screenshot({ path: join(output, `${scenario.name}-preview.png`) })
      }
      await page.getByRole('button', { name: '关闭预览', exact: true }).click()
      await alignEditor(page, !scenario.project)

      if (scenario.project) {
        await page.locator('.classroom-overview-table').getByText('教室一', { exact: true }).click()
        await page.locator('.classroom-overview-table').getByText('教室二', { exact: true }).click()
        await alignEditor(page, false)
        assert.ok((await metrics(page)).tableHeight > 438, '切换到少量数据教室仍撑满')
        await page.locator('.classroom-overview-table').getByText('教室二', { exact: true }).click()
        await page.locator('.classroom-overview-table').getByText('教室一', { exact: true }).click()
        await alignEditor(page, false)
      } else if (scenario.count > 20) {
        await page.locator('.solution-table-pagination .btn-next').click()
        await page.locator('.solution-table-pagination').getByText('21-32 / 32', { exact: true }).waitFor()
        await alignEditor(page, true)
      }

      // Changing input values still persists the same editable draft payload.
      const quantity = page.locator('.solution-table .el-table__body .summary-quantity-column input').first()
      const savedDraft = page.waitForResponse(response => response.request().method() === 'PUT'
        && new URL(response.url()).pathname.endsWith('/working-draft'))
      await quantity.fill('3')
      await quantity.press('Tab')
      await savedDraft
      await page.waitForFunction(() => document.querySelector('.working-draft-status')?.textContent.includes('工作草稿已保存'))
      await page.waitForFunction(() => !document.querySelector('.working-draft-status')?.textContent.includes('正在保存'))
      assert.ok(x.writes.some(payload => payload.items.some(item => item.quantity === 3)), '数量编辑写入模拟草稿')

      const table = page.locator('.solution-table')
      await table.getByRole('button', { name: '解锁 A1 单价进行编辑', exact: true }).click()
      const savedPrice = page.waitForResponse(response => response.request().method() === 'PUT'
        && new URL(response.url()).pathname.endsWith('/working-draft'))
      const price = table.locator('.pricing-number-input input').first()
      await price.fill('123.45')
      await price.press('Tab')
      await savedPrice
      await page.waitForFunction(() => document.querySelector('.working-draft-status')?.textContent.includes('工作草稿已保存'))
      assert.ok(x.writes.some(payload => payload.items.some(item => item.a1_unit_price === 123.45)), '价格编辑写入模拟草稿')

      await alignEditor(page, !scenario.project)
      await page.locator('.solution-table .el-table__body-wrapper .el-scrollbar__wrap').evaluate(node => {
        node.scrollLeft = 0
        node.scrollTop = 0
      })
      await nextFrames(page)
      await page.screenshot({ path: join(output, `${scenario.name}-desktop.png`) })
      await page.setViewportSize({ width: 1024, height: 360 })
      await page.waitForFunction(() => Number.parseFloat(document.querySelector('.solution-table').style.height) === 240)
      const short = await metrics(page)
      assert.equal(short.tableHeight, 240, '极矮窗口保留最小可操作高度')
      await page.getByRole('region', { name: '清单预览设置' }).scrollIntoViewIfNeeded()

      await page.setViewportSize({ width: 390, height: 844 })
      await page.waitForFunction(() => {
        const table = document.querySelector('.solution-table')
        return !table.style.height && table.style.maxHeight === '438px'
      })
      assert.ok((await metrics(page)).tableHeight <= 438, '手机沿用原高度上限')
      await page.locator('.classroom-detail-panel').evaluate(node => {
        const scrollport = node.closest('.el-drawer__body')
        scrollport.scrollTop += node.getBoundingClientRect().top - scrollport.getBoundingClientRect().top
      })
      await page.screenshot({ path: join(output, `${scenario.name}-mobile.png`) })
      await page.setViewportSize({ width: 1440, height: 960 })
      await alignEditor(page, !scenario.project)
      assert.deepEqual(x.errors, [], '页面无运行错误')
      console.log(`${scenario.name}: desktop resize, scrolling, preview, editing, short viewport, mobile passed`)
    } catch (error) {
      await page.screenshot({ path: join(output, `${scenario.name}-failure.png`) })
      console.error({ scenario: scenario.name, errors: x.errors, metrics: await metrics(page), output })
      throw error
    } finally {
      await x.context.close()
    }
  }
  await writeFile(join(output, 'results.json'), JSON.stringify(results, null, 2))
  console.log(`方案工作区视口回归通过；截图与结果：${output}`)
} finally {
  await browser?.close()
  await server?.close()
}
