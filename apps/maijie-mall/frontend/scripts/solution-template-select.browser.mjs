import assert from 'node:assert/strict'
import { fileURLToPath } from 'node:url'
import { mkdtemp, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { createServer } from 'vite'

const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright')
const root = fileURLToPath(new URL('../', import.meta.url))
const fixtureId = '/__solution-template-select.js'
const fixture = `
import { createApp } from 'vue';
import { createPinia } from 'pinia';
import { createRouter, createMemoryHistory } from 'vue-router';
import ElementPlus from 'element-plus';
import 'element-plus/dist/index.css';
import '/src/styles.css';
import MySolutions from '/src/pages/MySolutions.vue';
import SolutionDetail from '/src/pages/SolutionDetail.vue';
import { useAuthStore } from '/src/stores/auth.js';
import api from '/src/api/index.js';
const business = window.__business;
const opportunity = {id:1,name:'模板复用测试',order_type:business === 'product'?'产品销售':'项目销售',owner_id:1,solution_count:0};
const templates = [
 {id:7,name:'公司产品模板',scope:'company',business_type:'product',business_type_label:'产品销售',item_count:3},
 {id:8,name:'个人产品模板',scope:'personal',business_type:'product',business_type_label:'产品销售',item_count:2},
 {id:9,name:'公司教室模板',scope:'company',business_type:'project',business_type_label:'项目销售',item_count:5},
 {id:10,name:'个人教室模板',scope:'personal',business_type:'project',business_type_label:'项目销售',item_count:4},
];
window.__requests=[];
api.get=async(path,options)=>{
 if(path==='/opportunities')return {data:{items:[opportunity],total:1}};
 if(path==='/opportunities/1')return {data:opportunity};
 if(path==='/solution-templates')return {data:templates.filter(item=>item.scope===options.params.scope && item.business_type===options.params.business_type)};
 if(path.endsWith('/working-draft'))return {data:null};
 if(path==='/solutions/123')return {data:{id:123,name:'模板复用测试方案',opportunity_id:1,opportunity_order_type:opportunity.order_type,review_status:'draft',version_no:0,items:[],classroom_configs:{},discount:1}};
 return {data:[]};
};
api.post=async(path,payload)=>{window.__requests.push({path,payload:structuredClone(payload)});return {data:{id:123,opportunity_id:1}}};
api.put=async()=>({data:{}});
const router=createRouter({history:createMemoryHistory(),routes:[
 {path:'/projects',component:MySolutions},
 {path:'/opportunity/:opportunityId',component:SolutionDetail},
 {path:'/opportunity/:opportunityId/solution/:solutionId',component:SolutionDetail},
]});
const pinia=createPinia();useAuthStore(pinia).user={id:1,name:'测试用户',roles:['admin'],permissions:['*']};
await router.push(window.__surface==='projects'?'/projects':'/opportunity/1');await router.isReady();
const app=createApp(window.__surface==='projects'?MySolutions:SolutionDetail).use(ElementPlus).use(pinia).use(router);
app.mount('#app');window.__state=app._instance.setupState;
`
const cache = await mkdtemp(join(tmpdir(), 'mall-template-select-'))
const server = await createServer({
  root, cacheDir: cache, base: '/', server: { host: '127.0.0.1', port: 0, hmr: false, watch: null },
  plugins: [{
    name: 'solution-template-select-fixture',
    resolveId: id => id === fixtureId ? id : null,
    load: id => id === fixtureId ? fixture : null,
    configureServer(vite) {
      vite.middlewares.use((req, res, next) => {
        if (req.url !== '/__solution-template-select') return next()
        res.setHeader('Content-Type', 'text/html')
        res.end('<div id="app"></div><script type="module" src="' + fixtureId + '"></script>')
      })
    },
  }],
})
let browser
try {
  await server.listen()
  browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH || undefined })
  const url = `http://127.0.0.1:${server.httpServer.address().port}/__solution-template-select`
  for (const surface of ['projects', 'detail']) {
    for (const business of ['product', 'project']) {
      for (const width of [1440, 390]) {
        const page = await browser.newPage({ viewport: { width, height: 960 } })
        page.setDefaultTimeout(15000)
        const errors = []
        page.on('pageerror', error => errors.push(error.message))
        await page.addInitScript(values => {
          window.__surface = values.surface; window.__business = values.business
        }, { surface, business })
        await page.goto(url)
        await page.waitForFunction(surface => surface === 'projects'
          ? window.__state?.opportunities?.length === 1 && !window.__state.oppLoading
          : window.__state?.opportunity?.id === 1 && !window.__state.loading, surface)
        await page.evaluate(async surface => {
          if (surface === 'projects') {
            window.__state.selectedOppId = 1
            await window.__state.openCreateSol()
          } else await window.__state.createProjectSolution()
        }, surface)
        const dialog = page.getByRole('dialog', { name: surface === 'projects' ? '新建方案' : '创建方案', exact: true })
        await dialog.getByText('从方案模板导入', { exact: true }).click()
        const nameInput = dialog.getByRole('textbox', { name: surface === 'projects' ? '设计名称' : '方案名称' })
        await nameInput.fill('模板复用测试方案')
        const select = dialog.getByRole('combobox', { name: '方案模板' })
        await select.click()
        const options = page.locator('.el-select-dropdown:visible')
        await options.getByText('公司模板', { exact: true }).waitFor()
        await options.getByText('我的模板', { exact: true }).waitFor()
        const companyName = business === 'product' ? '公司产品模板' : '公司教室模板'
        const personalName = business === 'product' ? '个人产品模板' : '个人教室模板'
        assert.equal(await options.getByRole('option').count(), 2)
        await options.getByRole('option', { name: new RegExp(companyName) }).waitFor()
        await select.fill('个人')
        await options.getByRole('option', { name: new RegExp(personalName) }).click()
        const expectedId = business === 'product' ? 8 : 10
        assert.equal(await page.evaluate(surface => surface === 'projects'
          ? window.__state.solForm.template_id : window.__state.projectCreateForm.templateId, surface), expectedId)
        assert.ok(await dialog.evaluate(node => node.getBoundingClientRect().right <= window.innerWidth + 1))
        await dialog.getByRole('button', { name: /^(创建方案|创建)$/ }).click()
        await page.waitForFunction(() => window.__requests.length > 0)
        assert.deepEqual(await page.evaluate(() => window.__requests[0]), {
          path: `/solution-templates/${expectedId}/instantiate`,
          payload: { opportunity_id: 1, name: '模板复用测试方案' },
        })
        assert.deepEqual(errors, [])
        await page.close()
      }
    }
  }
  console.log('共享模板选择器：我的项目/方案详情新建方案，产品/项目销售，搜索分组、筛选、选择及提交，1440/390 回归通过。')
} finally {
  await browser?.close()
  await server.close()
  await rm(cache, { recursive: true, force: true })
}
