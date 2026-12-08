import assert from 'node:assert/strict'
import { mkdir, writeFile } from 'node:fs/promises'
import { join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright')
const root = process.env.MALL_FRONTEND_ROOT || fileURLToPath(new URL('../', import.meta.url))
const output = resolve(process.env.MALL_TEST_OUTPUT || 'apps/maijie-mall/docs/verification/a1-permissions')
await mkdir(output, { recursive: true })
const server = process.env.MALL_FRONTEND_ORIGIN ? null : await createServer({
  root, cacheDir: join(output, 'vite-cache'), server: { host: '127.0.0.1', port: 0, hmr: false, watch: null },
})
await server?.listen()
const origin = process.env.MALL_FRONTEND_ORIGIN || `http://127.0.0.1:${server.httpServer.address().port}`
const browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH || undefined })
const results = []
let active

async function open(role, width = 1440, routePath = '/opportunity/1/solution/1') {
  const context = await browser.newContext({ viewport: { width, height: width === 390 ? 844 : 960 } })
  const page = await context.newPage()
  page.setDefaultTimeout(15000)
  const errors = [], writes = []
  page.on('pageerror', error => errors.push(error.message))
  page.on('console', message => { if (message.type() === 'error') console.error(message.text()) })
  page.on('requestfailed', request => console.error('Request failed', request.url(), request.failure()))
  const items = [{ id: 1, product_id: 1, product_name: '核价测试设备', lineage_key: '00000000-0000-4000-8000-000000000001',
    quantity: 1, classroom_type: '教室一', a1_unit_price: 50, cost_price: 50, unit_price: 100,
    dealer_unit_price: 100, actual_factory_unit_price: 100, bid_unit_price: 100, discount: 1,
    dealer_margin_rate: 0, budget_audit_margin_rate: 0, snapshot_json: { name: '核价测试设备', model: 'TEST', unit: '台' } },
    { id: 2, product_id: null, product_name: '待核价设备', lineage_key: '00000000-0000-4000-8000-000000000002',
      quantity: 1, classroom_type: '教室一', a1_unit_price: null, cost_price: null, unit_price: 100,
      dealer_unit_price: 100, actual_factory_unit_price: 100, bid_unit_price: 100, discount: 1,
      dealer_margin_rate: 0, budget_audit_margin_rate: 0, snapshot_json: { name: '待核价设备', model: 'MANUAL', unit: '台', manual_pricing: true } }]
  const solution = { id: 1, name: 'A1 权限隔离测试', version_no: 0, review_status: 'draft', created_by_id: 1,
    opportunity_id: 1, opportunity_order_type: '产品销售', items, discount: 1, quote_units: [], classroom_configs: {},
    public_auxiliary_fees: { revision: 1, auxiliary_fees: { items: [] } } }
  let draft = null, revision = 0, rules = [], roleRevision = 1
  const roles = [{ id: 1, code: 'salesperson', name: '业务员', note: '查看 A1，编辑报价和数量。' },
    { id: 2, code: 'a1_price_editor', name: 'A1 核价员', note: '在已有业务范围内维护 A1；不授予 A0/BOM 和权限管理能力。商城管理员默认拥有。' }]
  await page.route('**/*', request => new URL(request.request().url()).origin === origin ? request.continue() : request.abort())
  await page.route('**/api/**', async request => {
    const path = new URL(request.request().url()).pathname
    if (!path.startsWith('/api/')) return request.continue()
    if (path === '/api/auth/session/validate') return request.fulfill({ json: { userId: 'a1-test', name: '隔离测试', sessionId: 'isolated', canUseSystemAdmin: false } })
    if (!path.startsWith('/api/maijie-mall')) return request.fulfill({ json: { success: true, data: [] } })
    const endpoint = path.replace('/api/maijie-mall', '')
    let data = []
    if (endpoint === '/auth/me') data = { id: 1, user_id: 'a1-test', name: '隔离测试', roles: role === 'admin' ? ['admin'] : ['salesperson', ...(role === 'editor' ? ['a1_price_editor'] : [])],
      permissions: role === 'admin' ? ['*'] : ['mall.menu', 'opportunity.menu', 'solution.edit', 'temp_product.edit', ...(role === 'editor' ? ['solution.a1.edit'] : [])] }
    else if (endpoint === '/opportunities/1') data = { id: 1, name: '隔离测试项目', order_type: '产品销售', owner_id: 1 }
    else if (endpoint === '/solutions/1') data = solution
    else if (endpoint === '/solutions/1/auxiliary-fees') data = solution.public_auxiliary_fees
    else if (endpoint === '/solutions/1/working-draft') {
      if (request.request().method() === 'PUT') { draft = request.request().postDataJSON(); revision++; writes.push(structuredClone(draft)) }
      data = draft ? { payload: draft, revision: String(revision) } : null
    } else if (endpoint === '/roles/assignments') {
      if (request.request().method() === 'PUT') {
        const payload = request.request().postDataJSON(); assert.equal(payload.orgRevision, 4)
        assert.equal(payload.revision, roleRevision); rules = payload.items; roleRevision++; writes.push(payload)
      }
      data = { roles, items: rules, revision: roleRevision, orgRevision: 4, configured: true }
    } else if (endpoint === '/roles/assignments/directory') data = {
      orgRevision: 4, departments: [{ deptId: 'finance', name: '核价测试部门', children: [] }],
      employees: [{ userId: 'test-person', name: '核价测试人员', departments: [{ deptId: 'finance', name: '核价测试部门' }] }],
    }
    return request.fulfill({ json: { success: true, data } })
  })
  await page.goto(`${origin}/maijie-mall/#${routePath}`)
  return { page, context, errors, writes }
}

try {
  for (const [role, width] of [['sales', 1440], ['sales', 1024], ['sales', 390], ['editor', 1440], ['admin', 1440]]) {
    const x = await open(role, width)
    active = x
    console.log(`Checking ${role} ${width}`)
    await x.page.locator('.working-draft-status').getByText('工作草稿已保存', { exact: true }).waitFor()
    const table = x.page.locator('.solution-table')
    const lock = table.getByRole('button', { name: '解锁 A1 单价进行编辑', exact: true })
    if (role === 'sales') {
      assert.equal(await lock.count(), 0)
      assert.equal(await table.locator('input[aria-label$=" A1 单价"]').count(), 0)
      if (width > 768) await table.getByText('待核价', { exact: true }).first().waitFor()
    } else {
      await lock.click()
      const input = table.getByRole('spinbutton', { name: '核价测试设备 A1 单价', exact: true })
      await input.fill('73'); await input.press('Enter'); await input.press('Tab')
      await x.page.waitForTimeout(800)
      assert.equal(x.writes.at(-1)?.items.find(row => row.id === 1).a1_unit_price, 73)
    }
    await x.page.getByText('产品汇总', { exact: true }).click()
    const summary = x.page.locator('.summary-table')
    if (role === 'sales') {
      assert.equal(await summary.getByRole('button', { name: '解锁 A1 单价进行编辑', exact: true }).count(), 0)
      assert.equal(await summary.locator('input[aria-label$=" A1 单价"]').count(), 0)
      await summary.getByRole('button', { name: '解锁实际出厂价进行编辑', exact: true }).click()
      assert.ok(await summary.locator('input').count() > 1, 'sales retains quote editing')
    } else {
      assert.ok(await summary.locator('input[aria-label$=" A1 单价"]').count() > 0)
    }
    await x.page.screenshot({ path: join(output, `a1-${role}-${width}.png`), fullPage: true })
    assert.deepEqual(x.errors, [])
    results.push({ role, width, status: 'passed' }); await x.context.close()
  }
  const x = await open('admin', 1440, '/system/roles?role=a1_price_editor')
  active = x
  await x.page.getByRole('button', { name: /A1 核价员/ }).click()
  await x.page.getByRole('button', { name: '添加', exact: true }).nth(1).click()
  await x.page.getByRole('dialog').getByRole('checkbox', { name: /核价测试人员/ }).check()
  await x.page.getByRole('dialog').getByRole('button', { name: '关闭', exact: true }).click()
  await x.page.getByRole('button', { name: '保存', exact: true }).click()
  await x.page.getByRole('button', { name: '已保存', exact: true }).waitFor()
  assert.equal(x.writes.at(-1).items[0].roleCode, 'a1_price_editor')
  await x.page.getByRole('button', { name: '添加', exact: true }).first().click()
  await x.page.getByRole('dialog').getByRole('checkbox').first().check()
  await x.page.getByRole('dialog').getByRole('button', { name: '关闭', exact: true }).click()
  await x.page.getByRole('button', { name: '踢掉', exact: true }).click()
  await x.page.getByRole('button', { name: '保存', exact: true }).click()
  await x.page.getByRole('button', { name: '已保存', exact: true }).waitFor()
  assert.ok(x.writes.at(-1).items.some(rule => rule.scopeType === 'excludedEmployee'))
  await x.page.getByRole('button', { name: '恢复', exact: true }).click()
  await x.page.getByRole('button', { name: '保存', exact: true }).click()
  await x.page.getByRole('button', { name: '已保存', exact: true }).waitFor()
  assert.ok(!x.writes.at(-1).items.some(rule => rule.scopeType === 'excludedEmployee'))
  await x.page.screenshot({ path: join(output, 'a1-role-assignment-1440.png'), fullPage: true })
  assert.deepEqual(x.errors, [])
  results.push({ scenario: 'role assignment and exclusion', status: 'passed' }); await x.context.close()
  await writeFile(join(output, 'result.json'), JSON.stringify(results, null, 2))
  console.log(JSON.stringify({ output, results }, null, 2))
} catch (error) {
  console.error(active?.errors)
  if (active && !active.page.isClosed()) {
    console.error(await active.page.locator('body').innerText())
    await active.page.screenshot({ path: join(output, 'failure.png'), fullPage: true })
  }
  throw error
} finally { await browser.close(); await server?.close() }
