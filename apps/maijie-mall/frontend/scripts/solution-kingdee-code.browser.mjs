import assert from 'node:assert/strict'
import { fileURLToPath } from 'node:url'
import { mkdtemp, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { createServer } from 'vite'

const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright')
const root = fileURLToPath(new URL('../', import.meta.url))
const cacheDir = await mkdtemp(join(tmpdir(), 'mall-kingdee-code-'))
const fixtureId = '/__kingdee-code.js'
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
const business = window.__business
const items = ['代码测试产品', '没有代码的产品'].map((name, index) => ({
  id:index + 1, product_id:index === 0 ? 1 : null, quantity:2.5,
  product_name:name, a1_unit_price:10, cost_price:10, unit_price:15,
  dealer_unit_price:12, actual_factory_unit_price:15, bid_unit_price:15,
  discount:1, dealer_margin_rate:0, budget_audit_margin_rate:0, bid_adjustment:0,
  classroom_type:'教室一', snapshot_json:{ name, model:'CODE-' + index, brand:'迈杰', unit:'台',
    kingdee_code:index === 0 ? '001.02.003' : '',
    classroom_category:{group_key:'equipment',group_name:'设备',child_key:'display',child_name:'显示设备'} },
}))
api.get = async path => {
  if (path === '/opportunities/1') return { data:{ id:1, name:'代码隔离测试项目', order_type:business, owner_id:1 } }
  if (path === '/solutions/1') return { data:{ id:1, name:'金蝶代码测试方案', version_no:1,
    review_status:'approved', opportunity_order_type:business, created_by_id:1, opportunity_id:1,
    discount:1, quote_units:[], classroom_configs:{'教室一':{count:2}}, items } }
  if (path.endsWith('/working-draft')) return { data:null }
  return { data:[] }
}
api.put = async () => ({data:{}})
const router = createRouter({history:createMemoryHistory(),routes:[
  {path:'/opportunity/:opportunityId/solution/:solutionId',component:SolutionDetail},
]})
const pinia = createPinia()
useAuthStore(pinia).user = {id:1,roles:[],permissions:['solution.view','solution.edit','solution.export']}
await router.push('/opportunity/1/solution/1'); await router.isReady()
const app = createApp(SolutionDetail).use(ElementPlus).use(pinia).use(router)
app.mount('#app'); window.__state = app._instance.setupState
`
const server = await createServer({
  root, cacheDir, base:'/', server:{host:'127.0.0.1',port:0,hmr:false,watch:null},
  plugins:[{
    name:'kingdee-code-fixture', resolveId:id => id === fixtureId ? id : null,
    load:id => id === fixtureId ? fixture : null,
    configureServer(vite) { vite.middlewares.use((req,res,next) => {
      if (req.url !== '/__kingdee-code') return next()
      res.setHeader('Content-Type','text/html')
      res.end('<div id="app" style="padding:16px"></div><script type="module" src="' + fixtureId + '"></script>')
    }) },
  }],
})
let browser, page
try {
  await server.listen()
  browser = await chromium.launch({headless:true,executablePath:process.env.CHROMIUM_PATH || undefined})
  const origin = `http://127.0.0.1:${server.httpServer.address().port}`
  for (const business of ['产品销售','项目销售']) for (const width of [1440,1024]) {
    page = await browser.newPage({viewport:{width,height:960}})
    await page.addInitScript(business => {
      window.__business = business
      localStorage.setItem('maijie-mall:solution-columns:v2:1', JSON.stringify({
        order:['index','product','parameter','model','quantity','brand'],
        visibility:{brand:false}, adminPriceOrderVersion:1,
      }))
    }, business)
    const errors = []
    page.on('pageerror', error => errors.push(error.message))
    await page.route('**/*', route => new URL(route.request().url()).origin === origin ? route.continue() : route.abort())
    await page.route('**/api/**', route => new URL(route.request().url()).pathname.startsWith('/api/')
      ? route.fulfill({json:{success:true,data:[],items:[],total:0}}) : route.continue())
    await page.goto(origin + '/__kingdee-code')
    await page.waitForFunction(() => window.__state?.draftReady)
    if (business === '项目销售') {
      await page.locator('.classroom-overview-table').getByText('教室一',{exact:true}).click()
    }
    async function checkCodes(table) {
      await table.waitFor()
      const headers = await table.locator('thead th').allTextContents()
      const codeIndex = headers.findIndex(text => text.includes('金蝶代码'))
      assert.ok(codeIndex >= 0, business + '应显示金蝶代码')
      assert.equal(codeIndex, headers.findIndex(text => text.includes('型号')) + 1)
      for (const [name, expected] of [['代码测试产品','001.02.003'], ['没有代码的产品','--']]) {
        const row = table.locator('.el-table__body tbody tr').filter({hasText:name}).first()
        assert.equal((await row.locator('td').nth(codeIndex).innerText()).trim(),expected)
      }
    }
    const table = page.locator('.solution-table')
    await checkCodes(table)
    assert.ok((await page.evaluate(() => window.__state.solutionColumnOrder)).includes('kingdeeCode'))
    assert.equal(await page.evaluate(() => window.__state.solutionColumnVisibility.brand), false,
      '新增列不能重置用户已有的隐藏列设置')
    await table.locator('.el-table__body-wrapper .el-scrollbar__wrap').evaluate(element => { element.scrollLeft = 300 })
    await page.screenshot({path:join(cacheDir, `${business}-${width}.png`),animations:'disabled'})
    await page.getByText('产品汇总',{exact:true}).click()
    await checkCodes(page.locator('.summary-table'))
    assert.deepEqual(errors, [])
    await page.close()
  }
  console.log('金蝶代码通过：产品/项目销售清单及产品汇总、普通用户、旧列设置迁移、缺少代码和两种屏幕宽度。')
  if (process.env.KEEP_SCREENSHOTS) console.log('截图：' + cacheDir)
} catch (error) {
  await page?.screenshot({path:join(cacheDir,'failure.png'),animations:'disabled'})
  throw error
} finally {
  await browser?.close(); await server.close()
  if (!process.env.KEEP_SCREENSHOTS) await rm(cacheDir,{recursive:true,force:true})
}
