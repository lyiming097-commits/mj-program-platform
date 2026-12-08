import assert from 'node:assert/strict'
import { mkdtemp, mkdir, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright')
const root = process.env.MALL_FRONTEND_ROOT || fileURLToPath(new URL('../', import.meta.url))
const output = process.env.MALL_TEST_OUTPUT
  ? resolve(process.env.MALL_TEST_OUTPUT) : await mkdtemp(join(tmpdir(), 'mall-row-edit-'))
await mkdir(output, { recursive: true })
const server = process.env.MALL_FRONTEND_ORIGIN ? null : await createServer({
  root, cacheDir: join(output, 'vite-cache'),
  server: { host: '127.0.0.1', port: 0, hmr: false, watch: null },
})
await server?.listen()
const origin = process.env.MALL_FRONTEND_ORIGIN || `http://127.0.0.1:${server.httpServer.address().port}`
const browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH || undefined })
const results = []

function fixtureItems() {
  // Same names/models/codes, distinct lines and temporary products, as in the report.
  return [[1, 240, 243.6], [2, 178, 183.75], [3, 36, 183.75], [4, 2, 319], [5, 8, 183.75]]
    .map(([id, quantity, price]) => ({
      id, lineage_key: `00000000-0000-4000-8000-${String(id).padStart(12, '0')}`,
      product_id: null, product_name: '椅子', quantity, classroom_type: '教室一',
      a1_unit_price: price, cost_price: 271.95, unit_price: 350, discount: 1,
      dealer_unit_price: 350, actual_factory_unit_price: 350, bid_unit_price: 350,
      dealer_margin_rate: 0, budget_audit_margin_rate: 0, bid_adjustment: 0,
      snapshot_json: {
        name: '椅子', model: '定制', brand: '', unit: '张', temp_product_id: 2000 + id,
        kingdee_code: '9.3.01.0374', category_path: ['合作家具', '常规教室家具'],
        classroom_category: { group_key: 'equipment', group_name: '设备', child_key: 'display', child_name: '显示设备' },
      },
    }))
}

async function openScenario({ project = false, pending = false, mobile = false } = {}) {
  const context = await browser.newContext({ viewport: mobile ? { width: 390, height: 844 } : { width: 1700, height: 1000 } })
  const page = await context.newPage()
  page.setDefaultTimeout(15000)
  const errors = []
  page.on('pageerror', error => errors.push(error.message))
  let draft = null
  let revision = 0
  const items = fixtureItems()
  if (pending) {
    items[2].id = 'pending-item-regression'
    delete items[2].lineage_key
  }
  const orderType = project ? '项目销售' : '产品销售'
  const opportunity = { id: 1, name: '行编辑隔离测试', order_type: orderType, owner_id: 1 }
  const solution = {
    id: 1, name: '同名产品价格隔离测试', version_no: 0, review_status: 'draft',
    opportunity_id: 1, opportunity_order_type: orderType, created_by_id: 1,
    discount: 1, items, quote_units: [], classroom_configs: project ? { 教室一: { count: 1 } } : {},
    public_auxiliary_fees: { revision: 1, auxiliary_fees: { items: [] } },
  }
  await page.route('**/*', route => new URL(route.request().url()).origin === origin ? route.continue() : route.abort())
  await page.route('**/api/**', async route => {
    const request = route.request()
    const path = new URL(request.url()).pathname
    if (!path.startsWith('/api/')) return route.continue()
    let data = []
    if (path === '/api/auth/session/validate') return route.fulfill({ json: {
      userId: 'row-edit-test', name: '隔离测试', sessionId: 'isolated', canUseSystemAdmin: false,
    } })
    const endpoint = path.replace('/api/maijie-mall', '')
    if (endpoint === '/auth/me') data = { id: 1, name: '隔离测试', roles: ['admin'], permissions: ['*'] }
    else if (endpoint === '/opportunities/1') data = opportunity
    else if (endpoint === '/solutions/1') data = solution
    else if (endpoint === '/solutions/1/auxiliary-fees') data = solution.public_auxiliary_fees
    else if (endpoint === '/solutions/1/working-draft') {
      if (request.method() === 'PUT') {
        draft = structuredClone(request.postDataJSON())
        revision += 1
      }
      data = draft ? { payload: draft, revision: String(revision) } : null
    }
    return route.fulfill({ json: { success: true, data } })
  })
  await page.goto(`${origin}/maijie-mall/#/opportunity/1/solution/1`)
  await page.locator('.working-draft-status').getByText('工作草稿已保存', { exact: true }).waitFor()
  if (project) await page.locator('.classroom-overview-table').getByText('教室一', { exact: true }).click()
  return { page, context, errors, items, project, draft: () => draft }
}

async function openA1(page, summary = false) {
  const table = page.locator(summary ? '.summary-table' : '.solution-table')
  const unlock = table.getByRole('button', { name: '解锁 A1 单价进行编辑', exact: true })
  if (await unlock.count()) await unlock.click()
  return table
}

async function priceInput(table, quantity, summary = false) {
  const rows = table.locator('.el-table__body tbody tr')
  for (let index = 0; index < await rows.count(); index += 1) {
    const row = rows.nth(index)
    const cell = row.locator('.summary-quantity-column').first()
    if (!await cell.count()) continue
    const input = cell.getByRole('spinbutton')
    const actual = await input.count() ? await input.inputValue() : await cell.innerText()
    if (Number(actual.trim()) === quantity) {
      return row.locator(summary ? '.summary-pricing-input' : '.pricing-number-input').getByRole('spinbutton')
    }
  }
  throw new Error(`Missing quantity ${quantity}`)
}

async function saved(x, changes) {
  await x.page.waitForFunction(() => document.querySelector('.working-draft-status')?.textContent.includes('工作草稿已保存'))
  const expected = x.items.map(item => [item.quantity, changes[item.quantity] ?? item.a1_unit_price])
  const itemIds = new Set(x.items.map(item => item.id))
  assert.deepEqual(x.draft()?.items.filter(item => itemIds.has(item.id)).map(item => [item.quantity, item.a1_unit_price]), expected)
  // Reload uses the actual serialized draft, catching display-only fixes.
  await x.page.reload()
  await x.page.locator('.working-draft-status').getByText('工作草稿已保存', { exact: true }).waitFor()
  if (x.project) await x.page.locator('.classroom-overview-table').getByText('教室一', { exact: true }).click()
  const table = await openA1(x.page)
  for (const [quantity, price] of expected) {
    assert.equal(Number(await (await priceInput(table, quantity)).inputValue()), price)
  }
}

async function run(name, options, check) {
  let x
  try {
    x = await openScenario(options)
    await check(x)
    assert.deepEqual(x.errors, [])
    results.push({ name, status: 'passed' })
  } catch (error) {
    await x?.page.screenshot({ path: join(output, `${name}-failure.png`), fullPage: true })
    results.push({ name, status: 'failed', error: error.stack })
  } finally {
    await x?.context.close()
    console.log(JSON.stringify(results.at(-1)))
    await writeFile(join(output, 'results.json'), JSON.stringify(results, null, 2))
  }
}

try {
  await run('paste-and-blur', {}, async x => {
    const table = await openA1(x.page)
    const input = await priceInput(table, 36)
    await input.fill('183.70')
    assert.equal(await (await priceInput(table, 8)).inputValue(), '183.75')
    await input.press('Tab')
    assert.equal(await (await priceInput(table, 8)).inputValue(), '183.75')
    await saved(x, { 36: 183.7 })
  })
  await run('typing-enter-zero-and-pending-row', { pending: true }, async x => {
    const table = await openA1(x.page)
    let input = await priceInput(table, 36)
    await input.fill('')
    await input.pressSequentially('400.12', { delay: 90 })
    assert.equal(await input.inputValue(), '400.12')
    assert.equal(await (await priceInput(table, 178)).inputValue(), '183.75')
    await input.press('Enter')
    await x.page.waitForFunction(() => document.querySelector('.working-draft-status')?.textContent.includes('工作草稿已保存'))
    assert.equal(x.draft()?.items.find(item => item.quantity === 36)?.a1_unit_price, 400.12)
    await x.page.keyboard.press('Tab')
    input = await priceInput(table, 8)
    await input.fill('0')
    await input.press('Tab')
    await saved(x, { 36: 400.12, 8: 0 })
  })
  await run('project-category-rows', { project: true }, async x => {
    const table = await openA1(x.page)
    const input = await priceInput(table, 36)
    await input.fill('')
    await input.pressSequentially('183.70', { delay: 90 })
    await input.press('Tab')
    await saved(x, { 36: 183.7 })
  })
  await run('summary-regroup-and-reorder', {}, async x => {
    await x.page.getByText('产品汇总', { exact: true }).click()
    const table = await openA1(x.page, true)
    // The three 183.75 rows merge to 222; editing 243.60 to the same price
    // must merge only after commit, without applying it to the 319 row.
    const input = await priceInput(table, 240, true)
    await input.fill('')
    await input.pressSequentially('183.75', { delay: 90 })
    assert.equal(await input.inputValue(), '183.75')
    await input.press('Tab')
    assert.equal(await (await priceInput(table, 462, true)).inputValue(), '183.75')
    assert.equal(await (await priceInput(table, 2, true)).inputValue(), '319.00')
    await saved(x, { 240: 183.75 })
  })
  await run('mobile-detail-smoke', { mobile: true }, async x => {
    const table = await openA1(x.page)
    const input = await priceInput(table, 36)
    await input.fill('183.70')
    await input.press('Tab')
    await saved(x, { 36: 183.7 })
  })
} finally {
  await browser.close()
  await server?.close()
}
console.log(`Browser evidence: ${output}`)
assert.ok(results.every(result => result.status === 'passed'), 'Row editing regression failed')
