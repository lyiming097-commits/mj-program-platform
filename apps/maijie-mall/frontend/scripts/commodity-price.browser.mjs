import assert from 'node:assert/strict'
import { mkdir, mkdtemp, rm, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright')
const root = fileURLToPath(new URL('../', import.meta.url))
const frontendOrigin = process.env.MALL_FRONTEND_ORIGIN?.replace(/\/$/, '')
const cacheDir = await mkdtemp(join(tmpdir(), 'mall-commodity-price-cache-'))
const output = process.env.SCREENSHOT_DIR
  ? resolve(process.env.SCREENSHOT_DIR)
  : await mkdtemp(join(tmpdir(), 'mall-commodity-price-'))
await mkdir(output, { recursive: true })

const fixture = `
import { createApp, h } from 'vue';
import { createPinia } from 'pinia';
import { createRouter, createWebHashHistory, RouterView, useRoute } from 'vue-router';
import ElementPlus from 'element-plus';
import * as icons from '@element-plus/icons-vue';
import 'element-plus/dist/index.css';
import '/src/styles.css';
import MallHome from '/src/pages/MallHome.vue';
import Picker from '/src/components/solution/SolutionMallPickerDrawer.vue';
import ProductDetail from '/src/pages/ProductDetail.vue';
import { useAuthStore } from '/src/stores/auth';
const Detail = { setup() { const route = useRoute(); return () => h(ProductDetail, {
  productId: Number(route.params.id), embedded: true,
}); }};
const router = createRouter({ history: createWebHashHistory(), routes: [
  { path: '/mall', component: MallHome },
  { path: '/picker', component: { render: () => h(Picker, { active: true }) } },
  { path: '/detail/:id', component: Detail },
] });
const pinia = createPinia();
useAuthStore(pinia).user = { id: 1, roles: ['admin'], permissions: ['*'] };
const app = createApp({ render: () => h(RouterView) });
app.use(pinia).use(router).use(ElementPlus);
for (const [name, icon] of Object.entries(icons)) app.component(name, icon);
app.mount('#app');
`

const categoryName = '讲台系列产品'
const commodity = { id: 68, name: '乐享款讲台-007', shortName: '乐享款讲台-007', representativeProductId: 304 }
const base = {
  full_name: '多功能电子讲台', status: 'active', unit: '台', lifecycle: '成熟产品',
  category_id: 3, category_name: categoryName,
  category_path: ['自制设备', '智能讲台系列产品', categoryName],
  brand: '迈杰', model: 'ELCP-I2S', is_commodity: true, commodity,
  display_price_label: '媒体价格', media: [],
}
// Mirrors the production response: the 1.4m member makes the old aggregate 0,
// even though the 1.6m member has a positive price in the very same response.
const members = [
  { ...base, id: 1204, product_archive_id: 304, name: '乐享款讲台-007（1.6米）', guide_price: 7500, display_price: 7500 },
  { ...base, id: 1554, product_archive_id: 1161, name: '乐享款讲台-007（1.4米）', guide_price: 0, display_price: 0 },
]
const cards = [
  { ...members[0], name: commodity.name, brand: '', model: '', guide_price: 0, display_price: 0, commodity_products: members },
  { ...base, id: 2001, name: '全零价回归商品', guide_price: 0, display_price: 0, commodity_products: [{ display_price: 0 }, { display_price: null }] },
  { ...base, id: 2002, name: '指定档位回归商品', guide_price: 100, display_price: 0, display_price_label: '经销商价', commodity_products: [
    { display_price: null, guide_price: 100 }, { display_price: 2800, guide_price: 7500 }, { display_price: 3100, guide_price: 6800 },
  ] },
]

const server = frontendOrigin ? null : await createServer({
  root, cacheDir, base: '/',
  server: { host: '127.0.0.1', port: 0, hmr: false, watch: null },
  plugins: [{
    name: 'commodity-price-fixture',
    resolveId: id => id === '/__commodity-price.js' ? id : null,
    load: id => id === '/__commodity-price.js' ? fixture : null,
    configureServer(vite) {
      vite.middlewares.use((request, response, next) => {
        if (request.url !== '/__commodity-price') return next()
        response.setHeader('Content-Type', 'text/html')
        response.end('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><div id="app"></div><script type="module" src="/__commodity-price.js"></script></html>')
      })
    },
  }],
})

let browser
const results = []
try {
  await server?.listen()
  const origin = frontendOrigin || `http://127.0.0.1:${server.httpServer.address().port}`
  browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH || undefined })

  async function open(path, width) {
    const page = await browser.newPage({ viewport: { width, height: width === 390 ? 844 : 960 } })
    page.setDefaultTimeout(30000)
    const errors = []
    page.on('pageerror', error => errors.push(error.message))
    await page.route('**/*', route => new URL(route.request().url()).origin === origin ? route.continue() : route.abort())
    await page.route('**/api/**', async route => {
      const request = route.request()
      const url = new URL(request.url())
      if (!url.pathname.startsWith('/api/')) return route.continue()
      if (url.pathname === '/api/auth/session/validate') {
        return route.fulfill({ json: { userId: 'isolated-price-regression', name: '隔离测试', sessionId: 'isolated', canUseSystemAdmin: false } })
      }
      const endpoint = url.pathname.replace('/api/maijie-mall', '')
      let data = { items: [] }
      if (endpoint === '/auth/me') data = { id: 1, name: '隔离测试', roles: ['admin'], permissions: ['*'] }
      else if (endpoint === '/opportunities/1') data = { id: 1, name: '价格回归项目', order_type: '产品销售', owner_id: 1 }
      else if (endpoint === '/solutions/1') data = { id: 1, name: '价格回归方案', version_no: 0, review_status: 'draft', opportunity_id: 1, opportunity_order_type: '产品销售', created_by_id: 1, discount: 1, items: [], quote_units: [], classroom_configs: {}, public_auxiliary_fees: { revision: 1, auxiliary_fees: { items: [] } } }
      else if (endpoint === '/solutions/1/working-draft') data = null
      else if (endpoint === '/solutions/1/auxiliary-fees') data = { revision: 1, auxiliary_fees: { items: [] } }
      else if (endpoint === '/categories') data = [{ id: 1, name: '自制设备', children: [{ id: 2, name: '智能讲台系列产品', children: [{ id: 3, name: categoryName }] }] }]
      else if (endpoint === '/mall-price-preference') data = { price_type: 'market_reference', price_label: '媒体价格' }
      else if (endpoint === '/products') data = { items: cards, total: cards.length }
      else if (/^\/products\/\d+$/.test(endpoint)) data = { ...members.find(row => row.id === Number(endpoint.split('/').at(-1))), commodity_products: members }
      else if (endpoint.includes('/product-archive-products/')) {
        const id = Number(endpoint.match(/product-archive-products\/(\d+)/)?.[1])
        data = { id, name: members.find(row => row.product_archive_id === id)?.name,
          productDomain: '自制设备', levelTwo: '智能讲台系列产品', category: categoryName,
          commodity, commodityFields: [], optionalGroups: [], parameterRows: [] }
      }
      await route.fulfill({ json: { success: true, data } })
    })
    const target = path === '/picker' ? '/opportunity/1/solution/1' : path.replace('/detail/', '/product/')
    await page.goto(frontendOrigin ? `${origin}/maijie-mall/#${target}` : `${origin}/__commodity-price#${path}`)
    if (frontendOrigin && path === '/picker') await page.getByRole('button', { name: '添加产品', exact: true }).first().click()
    return { page, errors }
  }

  for (const path of ['/mall', '/picker']) {
    for (const width of [1440, 1024, 390]) {
      const { page, errors } = await open(path, width)
      const selector = path === '/mall' ? '.prod-card' : '.product-card'
      const mainCard = page.locator(selector).filter({ has: page.getByText('乐享款讲台-007', { exact: true }) })
      await mainCard.getByText(path === '/mall' ? '¥7,500.00起' : '¥7,500.00', { exact: true }).waitFor().catch(async error => {
        console.error({ path, width, errors, body: await page.locator('body').innerText() })
        await page.screenshot({ path: join(output, 'failure.png'), fullPage: true })
        throw error
      })
      assert.equal(await mainCard.getByText('暂无标价', { exact: true }).count(), 0)
      await page.locator(selector).filter({ hasText: '全零价回归商品' }).getByText('暂无标价', { exact: true }).waitFor()
      await page.locator(selector).filter({ hasText: '指定档位回归商品' }).getByText(path === '/mall' ? '¥2,800.00起' : '¥2,800.00', { exact: true }).waitFor()
      assert.deepEqual(errors, [])
      await page.screenshot({ path: join(output, `${path.slice(1)}-${width}.png`), fullPage: true })
      console.log(`通过：${path} ${width}px，最低正价和全零价`)
      results.push({ path, width, passed: true })
      await page.close()
    }
  }

  for (const [id, expected] of [[1204, '¥7,500.00'], [1554, '暂无标价']]) {
    const { page, errors } = await open(`/detail/${id}`, 1440)
    await page.locator('.detail-info-top-price').getByText(expected, { exact: true }).waitFor()
    assert.deepEqual(errors, [])
    await page.screenshot({ path: join(output, `detail-${id}.png`), fullPage: true })
    console.log(`通过：具体款式 ${id} ${expected}`)
    results.push({ productId: id, expected, passed: true })
    await page.close()
  }
  console.log(`商品最低正价回归通过：商城、方案选品 1440/1024/390，以及具体款式详情。截图：${output}`)
  await writeFile(join(output, 'result.json'), JSON.stringify({ origin, mockedApi: true, results }, null, 2))
} finally {
  await browser?.close()
  await server?.close()
  await rm(cacheDir, { recursive: true, force: true })
}
