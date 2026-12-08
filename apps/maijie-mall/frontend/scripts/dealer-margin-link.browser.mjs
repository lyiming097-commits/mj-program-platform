import assert from 'node:assert/strict'
import { fileURLToPath } from 'node:url'
import { mkdtemp, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { createServer } from 'vite'

const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright')
const root = fileURLToPath(new URL('../', import.meta.url))
const cacheDir = await mkdtemp(join(tmpdir(), 'mall-dealer-margin-'))
const fixtureId = '/__dealer-margin.js'
const fixture = `
import { createApp } from 'vue'
import { createPinia } from 'pinia'
import { createMemoryHistory, createRouter } from 'vue-router'
import ElementPlus from 'element-plus'
import 'element-plus/dist/index.css'
import '/src/styles.css'
import SolutionDetail from '/src/pages/SolutionDetail.vue'
import { useAuthStore } from '/src/stores/auth.js'
import api from '/src/api/index.js'
const item = { id:1, lineage_key:'aa111111-1111-4111-8111-111111111111', product_id:1,
  quantity:2, product_name:'毛利联动测试产品', a1_unit_price:8500, cost_price:8500,
  unit_price:14000, dealer_unit_price:14000, actual_factory_unit_price:9500,
  bid_unit_price:9500, discount:1, dealer_margin_rate:0, budget_audit_margin_rate:0,
  bid_adjustment:0, classroom_type:'教室一', snapshot_json:{ name:'毛利联动测试产品',
    brand:'迈杰', model:'TEST', unit:'台', classroom_category:{ group_key:'equipment',
      group_name:'设备', child_key:'display', child_name:'显示设备' } } }
window.__requests = []
window.__solutionItems = [item]
api.get = async path => {
  if (path === '/opportunities/1') return { data:{ id:1, name:'隔离测试项目', order_type:'项目销售', owner_id:1 } }
  if (path === '/solutions/1') return { data:{ id:1, name:'经销商毛利联动测试', version_no:0,
    review_status:'draft', opportunity_order_type:'项目销售', created_by_id:1, opportunity_id:1,
    discount:1, quote_units:[], classroom_configs:{'教室一':{count:3}}, items:structuredClone(window.__solutionItems) } }
  if (path.endsWith('/working-draft')) return { data:null }
  return { data:[] }
}
api.put = async (path, payload) => {
  window.__requests.push({ path, payload:JSON.parse(JSON.stringify(payload)) }); return { data:{} }
}
const router = createRouter({ history:createMemoryHistory(), routes:[
  { path:'/opportunity/:opportunityId/solution/:solutionId', component:SolutionDetail },
] })
const pinia = createPinia()
useAuthStore(pinia).user = { id:1, roles:['admin'], permissions:['solution.edit'] }
await router.push('/opportunity/1/solution/1'); await router.isReady()
const app = createApp(SolutionDetail).use(ElementPlus).use(pinia).use(router)
app.mount('#app'); window.__state = app._instance.setupState
`
const server = await createServer({
  root, cacheDir, base:'/', server:{ host:'127.0.0.1', port:0, hmr:false, watch:null },
  plugins:[{
    name:'dealer-margin-fixture', resolveId:id => id === fixtureId ? id : null,
    load:id => id === fixtureId ? fixture : null,
    configureServer(vite) { vite.middlewares.use((req, res, next) => {
      if (req.url !== '/__dealer-margin') return next()
      res.setHeader('Content-Type', 'text/html')
      res.end('<div id="app" style="padding:16px"></div><script type="module" src="' + fixtureId + '"></script>')
    }) },
  }],
})
let browser, page
try {
  await server.listen()
  browser = await chromium.launch({ headless:true, executablePath:process.env.CHROMIUM_PATH || undefined })
  page = await browser.newPage({ viewport:{ width:1440, height:960 } })
  const errors = []
  page.on('pageerror', error => errors.push(error.message))
  await page.route('**/*', route => new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort())
  await page.route('**/api/**', route => new URL(route.request().url()).pathname.startsWith('/api/')
    ? route.fulfill({ json:{ success:true, data:[], items:[], total:0 } }) : route.continue())
  await page.goto(`http://127.0.0.1:${server.httpServer.address().port}/__dealer-margin`)
  await page.getByRole('heading', { name:/经销商毛利联动测试/ }).waitFor()
  await page.waitForFunction(() => window.__state?.draftReady)
  await page.locator('.classroom-overview-table').getByText('教室一', { exact:true }).click()
  const table = page.locator('.solution-table')
  const productRow = surface => surface.locator('.el-table__body tbody tr').filter({ hasText:'毛利联动测试产品' }).first()
  await table.getByRole('button', { name:'解锁经销商拟中标价', exact:true }).click()
  const bidInput = productRow(table).locator('.pricing-number-input').getByRole('spinbutton')
  const rowState = () => page.evaluate(() => JSON.parse(JSON.stringify(window.__state.items[0])))
  async function checkMargin(price, expectedRate, surface = table) {
    const row = await rowState()
    assert.equal(row.actual_factory_unit_price, 9500, '改拟中标价后业务员报价应保持不变')
    assert.equal(row.a1_unit_price, 8500)
    assert.equal(row.dealer_unit_price, 14000)
    assert.equal(row.snapshot_json.pricing_overrides.proposed_bid_unit_price, price)
    assert.ok(Math.abs(row.dealer_margin_rate - expectedRate) < 0.00011,
      `拟中标价 ${price} 对应毛利率应为 ${expectedRate}%，实际为 ${row.dealer_margin_rate}%`)
    const headers = await surface.locator('thead th').allTextContents()
    const column = headers.findIndex(text => text.includes('经销商毛利率'))
    assert.ok(column >= 0)
    assert.equal((await productRow(surface).locator('td').nth(column).innerText()).trim(), expectedRate.toFixed(2) + '%')
  }
  async function editBid(price) {
    await bidInput.fill(String(price)); await bidInput.press('Tab')
    await page.waitForFunction(value => window.__state.items[0].snapshot_json?.pricing_overrides?.proposed_bid_unit_price === value, price)
  }
  await editBid(10000); await checkMargin(10000, 5)
  await page.screenshot({ path:join(cacheDir, 'forward-dealer-margin.png'), animations:'disabled' })
  await editBid(12000); await checkMargin(12000, 20.8333)
  await editBid(9000); await checkMargin(9000, -5.5556)
  await editBid(0); await checkMargin(0, 0)
  await editBid(10000)

  await page.getByText('产品汇总', { exact:true }).click()
  const summary = page.locator('.summary-table')
  await checkMargin(10000, 5, summary)
  const summaryInput = productRow(summary).locator('.summary-pricing-input').getByRole('spinbutton')
  await summaryInput.fill('12000'); await summaryInput.press('Tab')
  await page.waitForFunction(() => window.__state.items[0].dealer_margin_rate === 20.8333)
  await checkMargin(12000, 20.8333, summary)
  await page.getByText('方案详情', { exact:true }).click()
  await page.getByText('反向', { exact:true }).first().click()
  await editBid(10000); await checkMargin(10000, 5)
  await page.evaluate(() => window.__state.persistWorkingDraft())
  const saved = await page.evaluate(() => window.__requests.at(-1).payload.items[0])
  assert.equal(saved.dealer_margin_rate, 5)
  assert.equal(saved.snapshot_json.pricing_overrides.proposed_bid_unit_price, 10000)

  // Changing the bid through the budget controls uses the same anchor and must
  // also keep the dealer margin consistent with its two actual source prices.
  await page.getByText('正向', { exact:true }).first().click()
  await table.getByRole('button', { name:'解锁拟预算价', exact:true }).click()
  await productRow(table).locator('.pricing-number-input').getByRole('spinbutton').fill('14000')
  await productRow(table).locator('.pricing-number-input').getByRole('spinbutton').press('Tab')
  const changed = await rowState()
  const nextBid = changed.snapshot_json.pricing_overrides.proposed_bid_unit_price
  assert.notEqual(nextBid, 10000)
  assert.ok(Math.abs(changed.dealer_margin_rate - (nextBid - 9500) / nextBid * 100) < 0.001)

  // Imported rows must use the same available price in their locked text and
  // unlocked input, without turning a missing price into an invented zero.
  const importedItem = (id, name, actual, overrides = {}, extra = {}) => ({
    id, product_id:id, quantity:2, product_name:name, a1_unit_price:actual,
    cost_price:actual, unit_price:actual, dealer_unit_price:actual,
    actual_factory_unit_price:actual, dealer_margin_rate:0, budget_audit_margin_rate:0,
    bid_unit_price:null, discount:1, bid_adjustment:0, classroom_type:'教室一',
    ...extra,
    snapshot_json:{
      name, brand:'迈杰', model:'TEST-' + id, unit:'台', import_source:'excel',
      classroom_category:{group_key:'equipment',group_name:'设备',child_key:'display',child_name:'显示设备'},
      _excel_import:{provided_fields:[],catalogue_price_source:'temp_product'},
      pricing_overrides:overrides,
    },
  })
  const importedItems = [
    importedItem(11, '已有拟中标价130', 130, {proposed_bid_unit_price:130,proposed_budget_unit_price:0}),
    importedItem(12, '临时产品报价5500', 5500, {proposed_budget_unit_price:5500}),
    importedItem(13, '有效零价', 0),
    importedItem(14, '真正缺失价格', null),
    importedItem(15, '已保存手工报价', 9500,
      {proposed_bid_unit_price:10000,proposed_budget_unit_price:10000}, {dealer_margin_rate:5}),
    importedItem(16, '只有预算价格', null, {proposed_budget_unit_price:5500}),
    importedItem(17, '只有拟中标价', null, {proposed_bid_unit_price:130}),
    importedItem(18, '已有价格缺原始标记', 1200,
      {proposed_bid_unit_price:1500,proposed_budget_unit_price:3000}),
  ]
  async function reloadImported(items) {
    await page.evaluate(async rows => {
      window.__solutionItems = rows
      await window.__state.loadSolution()
    }, items)
    await page.waitForFunction(() => window.__state.draftReady)
    await page.locator('.classroom-overview-table').getByText('教室一', {exact:true}).click()
  }
  await reloadImported(importedItems)
  const importedRow = name => table.locator('.el-table__body tbody tr').filter({hasText:name}).first()
  const importedHeaders = await table.locator('thead th').allTextContents()
  const pricingCell = (name, label) => importedRow(name).locator('td')
    .nth(importedHeaders.findIndex(text => text.includes(label)))
  const expectedBid = ['130.00','5500.00','0.00',null,'10000.00',null,'130.00','1500.00']
  const expectedBudget = ['0.00','5500.00','0.00',null,'10000.00','5500.00','130.00','3000.00']
  const expectedDealerRate = ['0.00','0.00','0.00',null,'5.00',null,null,'20.00']
  const expectedBudgetRate = ['0.00','0.00','0.00',null,'0.00',null,'0.00','50.00']
  const beforeLocks = await page.evaluate(() => JSON.stringify(window.__state.items))
  for (const [label, expected, isRate] of [
    ['经销商拟中标价', expectedBid, false], ['拟预算价', expectedBudget, false],
    ['经销商毛利率', expectedDealerRate, true], ['预算审计余量', expectedBudgetRate, true],
  ]) {
    async function checkLocked() {
      for (const [index, item] of importedItems.entries()) {
        const value = expected[index]
        const text = value === null ? '--'
          : isRate ? value + '%' : '¥' + Number(value).toLocaleString('zh-CN', {minimumFractionDigits:2,maximumFractionDigits:2})
        assert.equal((await pricingCell(item.product_name, label).innerText()).trim(), text, item.product_name + label)
      }
    }
    await checkLocked()
    await table.getByRole('button', {name:'解锁' + label,exact:true}).click()
    for (const [index, item] of importedItems.entries()) {
      assert.equal(await pricingCell(item.product_name, label).getByRole('spinbutton').inputValue(),
        expected[index] ?? '', item.product_name + label + '解锁后应显示同一价格或留空')
    }
    await table.getByRole('button', {name:'锁定' + label,exact:true}).click()
    await checkLocked()
  }
  assert.equal(await page.evaluate(() => JSON.stringify(window.__state.items)), beforeLocks,
    '只切换锁状态不能改变商品价格、数量或导入信息')
  await table.locator('.el-table__body-wrapper .el-scrollbar__wrap').evaluate(element => {
    element.scrollLeft = element.scrollWidth - element.clientWidth
  })
  await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))))
  await page.screenshot({path:join(cacheDir, 'imported-pricing-locked.png'),animations:'disabled'})

  await table.getByRole('button', {name:'解锁经销商拟中标价',exact:true}).click()
  const importedBidInput = pricingCell('已有拟中标价130', '经销商拟中标价').getByRole('spinbutton')
  await importedBidInput.fill('240'); await importedBidInput.press('Tab')
  await table.getByRole('button', {name:'锁定经销商拟中标价',exact:true}).click()
  assert.equal((await pricingCell('已有拟中标价130', '经销商拟中标价').innerText()).trim(), '¥240.00')
  assert.equal((await pricingCell('已有拟中标价130', '经销商毛利率').innerText()).trim(), '45.83%')
  await page.evaluate(() => window.__state.persistWorkingDraft())
  const importedSaved = await page.evaluate(() => window.__requests.at(-1).payload.items)
  assert.equal(importedSaved[0].snapshot_json.pricing_overrides.proposed_bid_unit_price, 240)
  assert.ok(importedSaved[0].snapshot_json._excel_import.provided_fields.includes('dealer_bid'))
  await reloadImported(importedSaved)
  assert.equal((await pricingCell('已有拟中标价130', '经销商拟中标价').innerText()).trim(), '¥240.00')
  assert.equal((await pricingCell('已有拟中标价130', '经销商毛利率').innerText()).trim(), '45.83%')

  await table.getByRole('button', {name:'解锁经销商毛利率',exact:true}).click()
  const missingRateInput = pricingCell('真正缺失价格', '经销商毛利率').getByRole('spinbutton')
  await missingRateInput.fill('25'); await missingRateInput.press('Tab')
  await table.getByRole('button', {name:'锁定经销商毛利率',exact:true}).click()
  assert.equal((await pricingCell('真正缺失价格', '经销商毛利率').innerText()).trim(), '25.00%')
  assert.equal((await pricingCell('真正缺失价格', '经销商拟中标价').innerText()).trim(), '--')
  await page.evaluate(() => window.__state.persistWorkingDraft())
  await reloadImported(await page.evaluate(() => window.__requests.at(-1).payload.items))
  assert.equal((await pricingCell('真正缺失价格', '经销商毛利率').innerText()).trim(), '25.00%')
  assert.equal((await pricingCell('真正缺失价格', '经销商拟中标价').innerText()).trim(), '--')
  assert.deepEqual(errors, [])
  console.log('经销商毛利联动通过：正向、反向、详情/汇总编辑、涨价/亏损/零价、草稿保存和预算联动。')
  console.log('导入价格显示通过：锁定/解锁一致、临时产品、有效零价、真正缺失、草稿保存与重新加载。')
  if (process.env.KEEP_SCREENSHOTS) console.log('截图：' + join(cacheDir, 'forward-dealer-margin.png') + '，' + join(cacheDir, 'imported-pricing-locked.png'))
} catch (error) {
  await page?.screenshot({ path:join(cacheDir, 'failure.png'), animations:'disabled' })
  throw error
} finally {
  await browser?.close(); await server.close()
  if (!process.env.KEEP_SCREENSHOTS) await rm(cacheDir, { recursive:true, force:true })
}
