import assert from 'node:assert/strict'
import { mkdtemp, rm, mkdir } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright')
const root = fileURLToPath(new URL('../', import.meta.url))
const fixtureId = '/__product-proposals.js'
const fixture = `
import { createApp, h, KeepAlive } from 'vue';
import { createRouter, createWebHashHistory, RouterView } from 'vue-router';
import ElementPlus from 'element-plus';
import 'element-plus/dist/index.css';
import '/src/styles.css';
import Page from '/src/pages/ProductProposals.vue';
import Sidebar from '/src/components/MallSidebarNavigation.vue';
import { Store, MessageSquareText } from '@lucide/vue';
const router = createRouter({history:createWebHashHistory(),routes:[
 {path:'/',redirect:'/product-proposals'}, {path:'/product-proposals',component:Page},
 {path:'/mall',component:{render:()=>h('p','商城商品列表')}}
]});
const items=[{id:'mall',label:'迈杰商城',path:'/mall',icon:Store},
 {id:'product-proposals',label:'产品提议',path:'/product-proposals',icon:MessageSquareText,desktopOnly:true}];
const app=createApp({render:()=>h('div',{style:'display:flex;height:100vh;min-width:0'},[
 h(Sidebar,{items,activeItemId:'product-proposals',mobileOpen:window.innerWidth<768,onNavigate:item=>router.push(item.path)}),
 h('main',{style:'flex:1;min-width:0;padding:16px'},h(RouterView,{}, {default:({Component})=>h(KeepAlive,{},()=>h(Component))}))
])});
app.use(router).use(ElementPlus).mount('#app'); window.__router=router;
`
const items = Array.from({ length: 28 }, (_, i) => ({
  requirementId: i + 1, requirementNo: `R-${i + 1}`, productArchiveId: i % 2 ? 102 : 101,
  mallProductName: i % 2 ? '测试书写板' : '测试讲台', mallProductModel: 'TEST',
  title: `测试提议 ${i + 1}`, description: `测试需求描述 ${i + 1}`, expectedOutcome: '测试预期结果',
  stage: i === 0 ? '已完成' : '待审核', createdByName: i % 2 ? '测试乙' : '测试甲', createdByUserId: i % 2 ? 'u2' : 'u1',
  createdAt: '2026-10-22T01:00:00Z', updatedAt: '2026-10-22T02:00:00Z', attachments: [],
}))
const cacheDir = await mkdtemp(join(tmpdir(), 'mall-proposals-test-'))
const server = await createServer({ root, cacheDir, base: '/', server: { host: '127.0.0.1', port: 0, hmr: false, watch: null },
  plugins: [{ name: 'product-proposals-fixture', resolveId: id => id === fixtureId ? id : null, load: id => id === fixtureId ? fixture : null,
    configureServer(vite) { vite.middlewares.use((req, res, next) => {
      if (req.url !== '/__product-proposals') return next()
      res.setHeader('Content-Type', 'text/html')
      res.end('<div id="app"></div><script type="module" src="' + fixtureId + '"></script>')
    }) },
  }],
})
let browser
try {
  await server.listen()
  browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH || undefined })
  const url = `http://127.0.0.1:${server.httpServer.address().port}/__product-proposals`
  for (const width of [1440, 1024]) {
    const page = await browser.newPage({ viewport: { width, height: 960 } })
    const errors = []
    page.on('pageerror', e => errors.push(e.message))
    let fail = false
    let hold = null
    let pending = null
    let requests = 0
    await page.route('**/api/maijie-mall/product-requirements/overview*', async route => {
      requests += 1
      const scope = new URL(route.request().url()).searchParams.get('scope')
      const rows = scope === 'mine' ? [{ ...items[0], stage: '已驳回', rejectionReason: '测试驳回原因' }] : items
      const response = () => route.fulfill({ status: fail ? 503 : 200, contentType: 'application/json', body: JSON.stringify(
        fail ? { success: false, message: '测试服务暂不可用' } : { success: true, data: { items: rows, total: rows.length } },
      ) })
      if (hold === scope) { pending = response; return }
      await response()
    })
    await page.goto(url)
    await page.getByText('共 28 条提议', { exact: true }).waitFor()
    assert.equal(await page.getByRole('button', { name: /查看提议：/ }).count(), 25)
    await page.getByRole('button', { name: '下一页', exact: true }).click()
    await page.getByText('第 2 / 2 页', { exact: true }).waitFor()
    assert.match(page.url(), /page=2/)
    assert.equal(await page.getByRole('button', { name: /查看提议：/ }).count(), 3)
    await page.getByLabel('产品 / 系列', { exact: true }).fill('讲台')
    await page.getByRole('button', { name: '查询', exact: true }).click()
    await page.getByText('共 14 条提议', { exact: true }).waitFor()
    assert.doesNotMatch(page.url(), /page=2/)
    await page.getByLabel('提交人', { exact: true }).fill('测试乙')
    await page.getByRole('button', { name: '查询', exact: true }).click()
    await page.getByText('没有符合筛选条件的产品提议', { exact: true }).waitFor()
    await page.goBack()
    await page.getByText('共 14 条提议', { exact: true }).waitFor()
    assert.equal(await page.getByLabel('提交人', { exact: true }).inputValue(), '')
    await page.getByRole('button', { name: '重置', exact: true }).click()
    await page.getByLabel('状态', { exact: true }).selectOption('已完成')
    await page.getByText('共 1 条提议', { exact: true }).waitFor()
    const opener = page.getByRole('button', { name: /查看提议：/ }).first()
    await opener.focus()
    await page.keyboard.press('Enter')
    const dialog = page.getByRole('dialog')
    await dialog.getByText('测试预期结果', { exact: true }).waitFor()
    const panel = page.locator('.platform-detail-drawer-panel')
    const rect = await panel.boundingBox()
    await page.mouse.move(rect.x + 50, rect.y + 100)
    await page.mouse.down()
    await page.mouse.move(20, 300)
    await page.mouse.up()
    assert.equal(await dialog.isVisible(), true)
    await page.keyboard.press('Escape')
    await dialog.waitFor({ state: 'hidden' })
    await page.waitForFunction(() => document.activeElement?.getAttribute('aria-label')?.startsWith('查看提议：'))
    await page.getByRole('button', { name: '我的提议', exact: true }).click()
    await page.getByText('已驳回', { exact: true }).last().waitFor()
    await page.getByRole('button', { name: /查看提议：/ }).click()
    await dialog.getByText('测试驳回原因', { exact: true }).waitFor()
    await page.getByRole('button', { name: '关闭产品提议详情' }).click()
    fail = true
    await page.getByRole('button', { name: '刷新', exact: true }).click()
    await page.getByRole('alert').getByText('测试服务暂不可用').waitFor()
    assert.equal(await page.getByRole('button', { name: /查看提议：/ }).count(), 0)
    fail = false
    await page.getByRole('button', { name: '重新加载' }).click()
    await page.getByText('共 1 条提议', { exact: true }).waitFor()
    // A slow response from the previous tab cannot overwrite the active tab.
    hold = 'all'
    await page.getByRole('button', { name: '全部提议', exact: true }).click()
    await page.getByText('正在加载产品提议…', { exact: true }).waitFor()
    await page.getByRole('button', { name: '我的提议', exact: true }).click()
    await page.getByText('共 1 条提议', { exact: true }).waitFor()
    while (!pending) await new Promise(resolve => setTimeout(resolve, 20))
    await pending()
    hold = null
    await page.waitForTimeout(80)
    assert.equal(await page.getByRole('button', { name: /查看提议：/ }).count(), 1)
    await page.getByRole('button', { name: '全部提议', exact: true }).click()
    await page.getByText('共 28 条提议', { exact: true }).waitFor()
    assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth), false)
    if (process.env.SCREENSHOT_DIR) {
      await page.waitForFunction(() => document.querySelector('.proposals-table .el-tag')?.getBoundingClientRect().width > 40)
      await mkdir(process.env.SCREENSHOT_DIR, { recursive: true })
      await page.screenshot({ path: join(process.env.SCREENSHOT_DIR, `product-proposals-${width}.png`), fullPage: true })
    }
    const before = requests
    await page.evaluate(() => window.__router.push('/mall'))
    await page.getByText('商城商品列表', { exact: true }).waitFor()
    await page.evaluate(() => window.__router.push('/product-proposals'))
    await page.getByText('共 28 条提议', { exact: true }).waitFor()
    assert.ok(requests > before, 'returning to the kept-alive page refreshes records')
    assert.deepEqual(errors, [])
    await page.close()
  }
  const mobile = await browser.newPage({ viewport: { width: 390, height: 844 } })
  await mobile.route('**/api/maijie-mall/product-requirements/overview*', route => route.fulfill({ contentType: 'application/json', body: JSON.stringify({ success: true, data: { items: [], total: 0 } }) }))
  await mobile.goto(url)
  const navigation = mobile.getByRole('complementary', { name: '商城导航' })
  await navigation.getByRole('button', { name: '迈杰商城', exact: true }).waitFor()
  assert.equal(await navigation.getByRole('button', { name: '产品提议', exact: true }).count(), 0)
  await mobile.close()
  console.log('产品提议：桌面汇总、筛选、分页、历史恢复、详情键盘与遮罩、失败重试、过期响应、返回刷新和手机菜单检查通过')
} finally {
  await browser?.close()
  await server.close()
  await rm(cacheDir, { recursive: true, force: true })
}
