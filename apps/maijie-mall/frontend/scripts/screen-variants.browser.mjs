import assert from 'node:assert/strict'
import { mkdir, mkdtemp } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright')
const root = process.env.MALL_FRONTEND_ROOT || fileURLToPath(new URL('../', import.meta.url))
const output = process.env.MALL_TEST_OUTPUT || '/tmp/mall-screen-variants'
await mkdir(output, { recursive: true })
const fixture = `
import { createApp, h, ref, onMounted } from 'vue';
import { createPinia } from 'pinia';
import { createRouter, createWebHashHistory, RouterView } from 'vue-router';
import ElementPlus from 'element-plus';
import * as icons from '@element-plus/icons-vue';
import 'element-plus/dist/index.css'; import '/src/styles.css';
import MallHome from '/src/pages/MallHome.vue';
import Picker from '/src/components/solution/SolutionMallPickerDrawer.vue';
import ProductDetail from '/src/pages/ProductDetail.vue';
import SolutionDetail from '/src/pages/SolutionDetail.vue';
import { useAuthStore } from '/src/stores/auth';
const Harness = {setup() {
  const picker = ref(); const source = ref(null); const active = ref(false);
  onMounted(()=>{active.value=true});
  return () => h('main', [h(Picker, {ref:picker,active:active.value,
    onOpenOptions:row=>{source.value=row;window.__opened=row},
    onSelectionChange:rows=>window.__selections=rows}),
    source.value ? h('section', {'aria-label':'所选型号配置'}, [h(ProductDetail, {
      key:source.value.id, productId:source.value.id, embedded:true, selectionMode:'solution',
      onSelectOption:value=>{window.__result=value;picker.value.setConfiguredSelection(source.value,value);source.value=null},
    })]) : null]);
}};
const router=createRouter({history:createWebHashHistory(),routes:[{path:'/picker',component:Harness},{path:'/mall',component:MallHome},{path:'/opportunity/:opportunityId/solution/:solutionId',component:SolutionDetail}]});
await router.push(window.location.hash.slice(1) || '/picker');await router.isReady();
const pinia=createPinia();useAuthStore(pinia).user={id:1,roles:['admin'],permissions:['*']};
const app=createApp({render:()=>h(RouterView)}); app.use(pinia).use(router).use(ElementPlus,{zIndex:3000});
for(const [name,icon] of Object.entries(icons)) app.component(name,icon);app.mount('#app');
`
const category = '讲台显示器系列产品'
const groups = [
  { name: '21.5寸单屏', models: ['IWCP-B21CD', 'IWCP-B21MD'] },
  { name: '23.8寸单屏', models: ['IWCP-B23CD', 'IWCP-B23MD'] },
  { name: '21.5寸双屏', models: ['IWCP-C21CD', 'IWCP-C21MD'] },
]
const members = groups.flatMap((group, index) => group.models.map((model, variant) => ({
  id: 100 + index * 2 + variant, product_archive_id: 1000 + index * 2 + variant,
  name: group.name.replace('单屏', '').replace('双屏', '双') + (variant ? '电磁电容屏' : '电容屏'),
  full_name: '交互式智能书写屏', model, brand: '迈杰', category_name: category,
  category_id: 3, category_path: ['自制设备', '智能讲台系列产品', category], status: 'active', unit: '台',
  lifecycle: index === 0 ? '待开发' : '成熟产品',
  guide_price: 2900 + index * 1000 + variant * 500,
  display_price: 2900 + index * 1000 + variant * 500,
  salesperson_price: 2900 + index * 1000 + variant * 500,
  display_price_label: '媒体价格', is_commodity: true,
  commodity_values: { touch: variant ? 'emcap' : 'cap' },
  commodity: { id: index + 1, name: group.name, shortName: group.name,
    fields: [{ name: '触控规格', value: variant ? '电磁电容' : '电容' }] },
})))
const cards = groups.map((group, index) => ({ ...members[index * 2], name: group.name, model: '', brand: '',
  commodity_products: members.slice(index * 2, index * 2 + 2) }))
// Exercise the preview/rolling-deployment fallback against an older list API.
cards.forEach(card => { delete card.lifecycle })
const cacheDir = await mkdtemp(join(tmpdir(), 'mall-screen-variants-'))
const server = await createServer({ root, cacheDir, base: '/', server: { host: '127.0.0.1', port: 0, hmr: false, watch: null }, plugins: [{
  name: 'screen-variants-fixture', resolveId: id => id === '/__screen.js' ? id : null,
  load: id => id === '/__screen.js' ? fixture : null,
  configureServer(v) { v.middlewares.use((req, res, next) => {
    if (req.url !== '/__screen') return next()
    res.setHeader('Content-Type', 'text/html')
    res.end('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><div id="app"></div><script type="module" src="/__screen.js"></script></html>')
  }) },
}] })
let browser
try {
  await server.listen()
  const origin = `http://127.0.0.1:${server.httpServer.address().port}`
  browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH || undefined })
  async function open(path, width) {
    const page = await browser.newPage({ viewport: { width, height: 960 } })
    page.setDefaultTimeout(30000)
    const errors = [], writes = []
    page.on('pageerror', error => errors.push(error.message))
    page.on('console', message => { if (['error', 'warning'].includes(message.type())) console.log(message.text()) })
    page.on('requestfailed', request => console.log('request failed', request.url(), request.failure()))
    await page.route('**/*', route => new URL(route.request().url()).origin === origin ? route.continue() : route.abort())
    await page.route('**/api/**', async route => {
      const request = route.request(), url = new URL(request.url())
      if (!url.pathname.startsWith('/api/')) return route.continue()
      const endpoint = url.pathname.replace('/api/maijie-mall', '')
      let data = { items: [] }
      if (request.method() !== 'GET') writes.push({ endpoint, body: request.postDataJSON() })
      if (endpoint === '/categories') data = [{ id: 1, name: '自制设备', children: [{ id: 2, name: '智能讲台系列产品', children: [{ id: 3, name: category }] }] }]
      else if (endpoint === '/opportunities/1') data = { id: 1, name: '入口隔离测试', order_type: '产品销售', owner_id: 1 }
      else if (endpoint === '/solutions/1') data = { id: 1, name: '屏幕选品入口隔离测试', version_no: 0, review_status: 'draft', opportunity_id: 1, opportunity_order_type: '产品销售', created_by_id: 1, discount: 1, items: [], quote_units: [], classroom_configs: {}, public_auxiliary_fees: { revision: 1, auxiliary_fees: { items: [] } } }
      else if (endpoint === '/solutions/1/working-draft') data = null
      else if (endpoint === '/solutions/1/auxiliary-fees') data = { revision: 1, auxiliary_fees: { items: [] } }
      else if (endpoint === '/products') data = { items: cards, total: 3 }
      else if (/^\/products\/\d+$/.test(endpoint)) {
        const member = members.find(row => row.id === Number(endpoint.split('/').at(-1)))
        data = { ...member, commodity_products: cards.find(card => card.commodity.id === member.commodity.id).commodity_products }
      } else if (endpoint.includes('/product-archive-products/')) {
        const id = Number(endpoint.match(/product-archive-products\/(\d+)/)?.[1])
        const member = members.find(row => row.product_archive_id === id)
        data = { id, model: member.model, shortName: member.name, parameterRows: [], optionalGroups: [],
          commodityFields: [{ key: 'touch', name: '触控规格', required: true, valueOptionKey: member.commodity_values.touch,
            options: [{ key: 'cap', value: '电容' }, { key: 'emcap', value: '电磁电容' }] }] }
      } else if (endpoint === '/mall-price-preference') data = { price_label: '媒体价格' }
      else if (endpoint === '/cart-items') data = { items: [], total_count: 0, selected_count: 0, selected_amount: 0 }
      await route.fulfill({ json: { success: true, data } })
    })
    await page.goto(origin + '/__screen#' + path)
    try {
      if (path.startsWith('/opportunity/')) await page.getByRole('button', { name: '添加产品', exact: true }).waitFor()
      else await page.getByText('21.5寸单屏', { exact: true }).first().waitFor()
    }
    catch (error) { console.log({ errors, url:page.url(), html:await page.content() }); throw error }
    return { page, errors, writes }
  }
  for (const width of [1440, 1024]) {
    const { page, errors, writes } = await open('/picker', width)
    for (const member of members) {
      assert.equal(await page.getByRole('button', { name: `选择：${member.id % 2 ? '电磁电容屏' : '电容屏'} ${member.model}`, exact: true }).isVisible(), true)
    }
    assert.equal(await page.locator('.screen-variant-row').evaluateAll(rows => rows.every(row => row.scrollWidth <= row.clientWidth + 1)), true)
    await page.screenshot({ path: join(output, `picker-${width}.png`), fullPage: true })
    const choice = page.getByRole('button', { name: '选择：电磁电容屏 IWCP-B21MD', exact: true })
    if (width === 1440) { await choice.focus(); await choice.press('Enter') }
    else await choice.click()
    const config = page.getByRole('region', { name: '所选型号配置' })
    await config.getByRole('button', { name: '完成选配', exact: true }).waitFor()
    assert.equal(await page.evaluate(() => window.__opened.id), 101)
    await config.getByRole('button', { name: '完成选配', exact: true }).click()
    await page.waitForFunction(() => window.__selections?.length === 1)
    const selection = await page.evaluate(() => window.__selections[0])
    assert.equal(selection.id, 101)
    assert.equal(selection.model, 'IWCP-B21MD')
    assert.equal(selection._solution_picker_source_id, 100)
    assert.equal(selection._solution_option_config.snapshot.model, 'IWCP-B21MD')
    assert.equal(selection._solution_option_config.unitPrice, 3400)
    assert.equal(selection._solution_option_config.snapshot.option_summary.includes('电磁电容'), true)
    await page.getByRole('button', { name: '选择：电容屏 IWCP-B21CD', exact: true }).click()
    await config.getByRole('button', { name: '完成选配', exact: true }).click()
    await page.waitForFunction(() => window.__selections?.length === 2)
    assert.deepEqual(await page.evaluate(() => window.__selections.map(row => row.id)), [101, 100])
    assert.deepEqual(errors, [])
    assert.deepEqual(writes.filter(row => /^\/(cart-items|solutions|solution-items)(\/|$)/.test(row.endpoint)), [], '选择型号本身不会写入购物车或方案')
    await page.close()
  }
  const mobile = await open('/picker', 390)
  assert.equal(await mobile.page.getByRole('button', { name: '选择：电磁电容屏 IWCP-B21MD', exact: true }).isVisible(), false)
  assert.equal(await mobile.page.getByRole('button', { name: '选择', exact: true }).first().isVisible(), true)
  assert.deepEqual(mobile.errors, [])
  await mobile.page.close()
  const entry = await open('/opportunity/1/solution/1', 1440)
  await entry.page.getByRole('button', { name: '添加产品', exact: true }).click()
  const drawer = entry.page.locator('.solution-product-picker-drawer')
  await drawer.getByText('商城选品', { exact: true }).waitFor()
  await drawer.getByText('产品清单', { exact: true }).waitFor()
  await drawer.getByRole('button', { name: '选择：电磁电容屏 IWCP-B21MD', exact: true }).waitFor()
  const categories = drawer.getByRole('combobox')
  await categories.nth(1).click()
  await entry.page.getByRole('option', { name: '智能讲台系列产品', exact: true }).click()
  await categories.nth(2).click()
  await entry.page.getByRole('option', { name: category, exact: true }).click()
  await entry.page.screenshot({ path: join(output, 'solution-entry-1440.png'), fullPage: true })
  assert.deepEqual(entry.errors, [])
  assert.deepEqual(entry.writes.filter(row => /^\/(cart-items|solutions|solution-items)(\/|$)/.test(row.endpoint)), [], '只浏览方案选品入口不能写入业务数据')
  await entry.page.close()
  for (const width of [1440, 1024]) {
    const mall = await open('/mall', width)
    await mall.page.screenshot({ path: join(output, `mall-${width}.png`), fullPage: true })
    assert.equal(await mall.page.locator('.prod-lifecycle-tag').count(), 1, '只有待开发产品显示生命周期角标')
    assert.equal(await mall.page.locator('.prod-lifecycle-tag').textContent(), '开发中')
    assert.equal(await mall.page.locator('.prod-card').first().locator('.prod-lifecycle-tag').isVisible(), true)
    assert.equal(await mall.page.locator('.prod-card').evaluateAll(cards => cards.every(card => card.scrollHeight <= card.clientHeight + 1)), true, '屏幕型号不能被卡片固定高度裁切')
    assert.equal(await mall.page.locator('.screen-variant-row').evaluateAll(rows => rows.every(row => row.scrollWidth <= row.clientWidth + 1)), true, '型号和选购按钮不能横向溢出')
    await mall.page.getByRole('button', { name: '选购：电磁电容屏 IWCP-B21MD', exact: true }).click()
    await mall.page.getByRole('dialog').getByText('IWCP-B21MD', { exact: true }).first().waitFor()
    assert.deepEqual(mall.errors, [])
    await mall.page.close()
  }
  console.log('方案页添加产品及分类入口、桌面 1440/1024px 六型号与价格、非代表型号选择及方案快照、商城入口、手机入口保留通过；接口全部为隔离 mock。')
} finally {
  await browser?.close()
  await server.close()
}
