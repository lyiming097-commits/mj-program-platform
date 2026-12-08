import assert from 'node:assert/strict'
import { fileURLToPath } from 'node:url'
import { mkdir, mkdtemp, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { createServer } from 'vite'

const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright')
const root = fileURLToPath(new URL('../', import.meta.url))
const fixtureId = '/__admin-prices.js'
const fixture = `
import { createApp } from 'vue';
import { createPinia } from 'pinia';
import { createRouter, createMemoryHistory } from 'vue-router';
import ElementPlus from 'element-plus';
import 'element-plus/dist/index.css';
import '/src/styles.css';
import SolutionDetail from '/src/pages/SolutionDetail.vue';
import { useAuthStore } from '/src/stores/auth.js';
import api from '/src/api/index.js';

const business = window.__business || '产品销售';
const row = {id:1,lineage_key:'aa111111-1111-4111-8111-111111111111',product_id:1,quantity:1.5,
  product_name:'成本测试产品',a0_unit_price:20,bom_unit_price:10,a1_unit_price:50,cost_price:50,
  unit_price:100,dealer_unit_price:100,actual_factory_unit_price:100,bid_unit_price:100,
  discount:1,dealer_margin_rate:0,budget_audit_margin_rate:0,bid_adjustment:0,
  classroom_type:'教室一',snapshot_json:{name:'成本测试产品',brand:'迈杰',model:'TEST',unit:'台',
    classroom_category:{group_key:'equipment',group_name:'设备',child_key:'display',child_name:'显示设备'}}};
if (!window.__admin) {delete row.a0_unit_price;delete row.bom_unit_price;}
window.__requests=[];
api.get = async path => {
  if(path==='/opportunities/1')return {data:{id:1,name:'测试项目',order_type:business,owner_id:1}};
  if(path==='/solutions/1')return {data:{id:1,name:'成本测试方案',version_no:0,review_status:'draft',
    opportunity_order_type:business,created_by_id:1,opportunity_id:1,discount:1,quote_units:[],
    classroom_configs:{'教室一':{count:3}},items:[structuredClone(row)]}};
  if(path.endsWith('/working-draft'))return {data:null};
  return {data:[]};
};
api.put=async(path,payload)=>{window.__requests.push({path,payload:structuredClone(payload)});return {data:{}};};
const router=createRouter({history:createMemoryHistory(),routes:[
  {path:'/opportunity/:opportunityId/solution/:solutionId',component:SolutionDetail},
]});
const pinia=createPinia();
useAuthStore(pinia).user={id:1,roles:window.__admin?['admin']:['salesperson'],permissions:['solution.edit']};
await router.push('/opportunity/1/solution/1');await router.isReady();
const app=createApp(SolutionDetail).use(ElementPlus).use(pinia).use(router);
app.mount('#app');window.__state=app._instance.setupState;
`
const testCache = await mkdtemp(join(tmpdir(), 'mall-admin-price-cache-'))
const server = await createServer({root, cacheDir:testCache, base:'/', server:{host:'127.0.0.1',port:0,hmr:false,watch:null},plugins:[{
  name:'solution-admin-prices-fixture',resolveId:id=>id===fixtureId?id:null,load:id=>id===fixtureId?fixture:null,
  configureServer(vite) { vite.middlewares.use((req,res,next)=>{
    if(req.url!=='/__admin-prices')return next()
    res.setHeader('Content-Type','text/html')
    res.end('<div id="app" style="padding:16px;min-height:100vh;box-sizing:border-box"></div><script type="module" src="'+fixtureId+'"></script>')
  }) },
}]})
let browser
try {
  await server.listen()
  browser=await chromium.launch({headless:true,executablePath:process.env.CHROMIUM_PATH || undefined})
  const url=`http://127.0.0.1:${server.httpServer.address().port}/__admin-prices`
  for(const business of ['产品销售','项目销售']) {
    for(const admin of [true,false]) {
      for(const width of [1440,1024,390]) {
        const page=await browser.newPage({viewport:{width,height:width===390?844:width===1024?768:960}})
        const errors=[]
        page.on('pageerror',error=>errors.push(error.message))
        page.on('console',message=>{if(message.type()==='error')console.log(message.text())})
        await page.addInitScript(({admin,business})=>{window.__admin=admin;window.__business=business;},{admin,business})
        // Network interface changes on the shared host can abort module loads.
        // Retry only a blank fixture without any application exception.
        for(let attempt=0;attempt<3;attempt++) {
          await page.goto(url)
          try {
            await page.getByRole('heading',{name:/成本测试方案/}).waitFor({timeout:15000})
            break
          } catch(error) {
            const blank=await page.evaluate(()=>!window.__state)
            if(!blank || errors.length || attempt===2) {
              console.log({business,admin,width,errors})
              await page.screenshot({path:'/tmp/mall-admin-price-failure.png'})
              throw error
            }
          }
        }
        await page.waitForFunction(()=>window.__state?.draftReady)
        if(business==='项目销售') await page.locator('.classroom-overview-table').getByText('教室一',{exact:true}).click()
        const table=page.locator('.solution-table')
        await table.getByText('A1单价',{exact:true}).waitFor()
        if(admin && width>=768) {
          await table.getByText('A0单价',{exact:true}).waitFor()
          const headings=await table.locator('thead th').allTextContents()
          const bomIndex=headings.findIndex(text=>text.includes('BOM价'))
          assert.ok(bomIndex>=0)
          assert.ok(headings[bomIndex+1].includes('A0单价'))
          assert.ok(headings[bomIndex+2].includes('A1单价'))
          await table.getByRole('button',{name:'解锁 A0单价',exact:true}).click()
          const input=table.getByRole('spinbutton',{name:'成本测试产品A0单价',exact:true})
          await input.fill('30')
          await input.press('Tab')
          await page.waitForFunction(()=>window.__state.items[0].a0_unit_price===30)
          if(business==='项目销售') {
            // Totals are also checked from the rendered table summary below.
            assert.ok(await page.locator('.classroom-overview-table').getByText('A0金额',{exact:true}).count())
          }
          await page.getByText('产品汇总',{exact:true}).click()
          const summary=page.locator('.summary-table')
          await summary.getByRole('button',{name:'解锁 BOM价',exact:true}).click()
          const bom=summary.getByRole('spinbutton',{name:'成本测试产品BOM价',exact:true})
          await bom.fill('7')
          await bom.press('Tab')
          await page.waitForFunction(()=>window.__state.items[0].bom_unit_price===7)
          await page.evaluate(()=>window.__state.persistWorkingDraft())
          const saved=await page.evaluate(()=>window.__requests.at(-1).payload.items[0])
          assert.equal(saved.a0_unit_price,30)
          assert.equal(saved.bom_unit_price,7)
          await page.getByText('方案详情',{exact:true}).click()
          const footerText=await table.locator('.el-table__footer-wrapper').innerText()
          const multiplier=business==='项目销售'?4.5:1.5
          assert.ok(footerText.includes((30*multiplier).toFixed(2)))
          assert.ok(footerText.includes((7*multiplier).toFixed(2)))
          if(width===1440) {
            await mkdir('/tmp/mall-admin-prices',{recursive:true})
            await page.screenshot({path:'/tmp/mall-admin-prices/'+(business==='产品销售'?'product':'project')+'.png',animations:'disabled'})
          }
        } else {
          assert.equal(await table.getByText('A0单价',{exact:true}).count(),0)
          assert.equal(await table.getByText('BOM价',{exact:true}).count(),0)
          await page.getByText('产品汇总',{exact:true}).click()
          assert.equal(await page.locator('.summary-table').getByText('A0单价',{exact:true}).count(),0)
          assert.equal(await page.locator('.summary-table').getByText('BOM价',{exact:true}).count(),0)
        }
        assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>window.innerWidth),false)
        assert.deepEqual(errors,[])
        await page.close()
      }
    }
  }
  console.log('A0/BOM：两种销售、管理员与普通用户、列顺序、编辑、草稿、汇总和桌面布局通过。')
} finally {await browser?.close();await server.close();await rm(testCache,{recursive:true,force:true})}
