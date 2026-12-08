import assert from 'node:assert/strict'
import { mkdir, mkdtemp, rm, writeFile } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'
const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright')
const root = fileURLToPath(new URL('../', import.meta.url))
const cacheDir = await mkdtemp(join(tmpdir(), 'mall-series-vite-'))
const output = process.env.SCREENSHOT_DIR
assert.ok(output, 'SCREENSHOT_DIR must point to the approved backup storage')
await mkdir(output, { recursive: true })
const products = Array.from({ length: 11 }, (_, i) => ({ id: i + 1, product_archive_id: i + 1182,
  name: `设备${i + 1}`, short_name: `设备${i + 1}`, brand: 'ITC', model: `TP-${i + 1}`,
  category_id: 3, category_name: '阶梯教室', category_path: ['合作设备', '音频类', '阶梯教室'],
  guide_price: (i + 1) * 100, display_price: (i + 1) * 100, display_price_label: '媒体价格',
  bom_price: (i + 1) * 30, lifecycle: '成熟产品', status: 'active', unit: '台', media: [],
}))
const fixture = `
import { createApp, h } from 'vue';
import { createPinia } from 'pinia';
import { createRouter, createWebHashHistory, RouterView } from 'vue-router';
import ElementPlus from 'element-plus';
import * as icons from '@element-plus/icons-vue';
import 'element-plus/dist/index.css'; import '/src/styles.css';
import MallHome from '/src/pages/MallHome.vue';
import Picker from '/src/components/solution/SolutionMallPickerDrawer.vue';
import BrandSeriesPicker from '/src/components/BrandSeriesPicker.vue';
import { groupBrandSeries } from '/src/utils/brandSeries.js';
import { useAuthStore } from '/src/stores/auth';
window.selection = []; window.attempts = [];
const rows = ${JSON.stringify(products)};
const router = createRouter({ history: createWebHashHistory(), routes: [
 { path: '/mall', component: MallHome },
 { path: '/picker', component: { render: () => h(Picker, {active:true, onSelectionChange: rows => window.selection = rows}) } },
 { path: '/retry', component: { render: () => h(BrandSeriesPicker, {series:groupBrandSeries(rows)[0],
   submitProduct: async row => { window.attempts.push(row.product.id); if(window.attempts.length === 2) throw new Error('模拟第二项失败'); }}) } },
] });
const pinia = createPinia(); useAuthStore(pinia).user = { id:1, roles:['admin'], permissions:['*'] };
const app = createApp({render: () => h(RouterView)}); app.use(pinia).use(router).use(ElementPlus);
for(const [name,icon] of Object.entries(icons)) app.component(name,icon);
app.mount('#app');
`
const server = await createServer({ root, cacheDir, base:'/', server: {host:'127.0.0.1',port:0,hmr:false,watch:null}, plugins:[{
 name:'brand-series-fixture', resolveId:id => id === '/__series.js' ? id : null,
 load:id => id === '/__series.js' ? fixture : null,
 configureServer(vite) { vite.middlewares.use((req,res,next) => {
  if(req.url !== '/__series') return next(); res.setHeader('Content-Type','text/html');
  res.end('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><div id="app"></div><script type="module" src="/__series.js"></script></html>');
 }) },
}] })
let browser
const results = []
try {
 await server.listen()
 const origin = `http://127.0.0.1:${server.httpServer.address().port}`
 browser = await chromium.launch({ headless:true, executablePath:process.env.CHROMIUM_PATH })
 async function open(path,width=1440) {
  const page = await browser.newPage({viewport:{width,height:width===390?844:960}})
  const errors=[],writes=[];page.on('pageerror',e=>errors.push(e.message));page.setDefaultTimeout(20000)
  page.on('console',message=>{ if(message.type()==='error') console.error(message.text()) })
  await page.route('**/*',route=>new URL(route.request().url()).origin===origin?route.continue():route.abort())
  await page.route('**/api/**',async route=>{
   const req=route.request(),url=new URL(req.url()),endpoint=url.pathname.replace('/api/maijie-mall','')
   if(!url.pathname.startsWith('/api/')) return route.continue()
   if(req.method()!=='GET') writes.push({endpoint,body:req.postDataJSON()})
   let data={items:[]}
   if(url.pathname==='/api/auth/session/validate') return route.fulfill({json:{userId:'mock',name:'隔离测试',sessionId:'mock'}})
   if(endpoint==='/auth/me') data={id:1,name:'隔离测试',roles:['admin'],permissions:['*']}
   else if(endpoint==='/categories') data=[{id:1,name:'合作设备',children:[{id:2,name:'音频类',children:[{id:3,name:'阶梯教室'}]}]}]
   else if(endpoint==='/mall-price-preference') data={price_type:'market_reference',price_label:'媒体价格'}
   else if(endpoint==='/products') {
    const keyword=(url.searchParams.get('keyword')||'').toLowerCase()
    const rows=products.filter(p=>`${p.name} ${p.brand} ${p.model}`.toLowerCase().includes(keyword))
    data={items:rows,total:rows.length}
   } else if(/^\/products\/\d+$/.test(endpoint)) data=products.find(p=>p.id===Number(endpoint.split('/').at(-1)))
   else if(endpoint.includes('/product-archive-products/')) data={id:Number(endpoint.match(/product-archive-products\/(\d+)/)?.[1]),name:'设备资料',optionalGroups:[],parameterRows:[]}
   else if(endpoint==='/cart-items'&&req.method()==='POST') data={id:writes.length}
   await route.fulfill({json:{success:true,data}})
  })
  await page.goto(`${origin}/__series#${path}`)
  return {page,errors,writes}
 }
 const picker = page=>page.locator('.brand-series-picker')
 const choose = async(page,index,value=true)=>{
  const field=picker(page).locator('fieldset').nth(index)
  await field.locator('.el-radio-button').nth(value?1:0).click()
  assert.equal(await field.getByRole('radio').nth(value?1:0).isChecked(),true)
 }
 for(const width of [1440,1024,390]) {
  const {page,errors,writes}=await open('/mall',width)
  await page.locator('.prod-card').first().waitFor().catch(async error=>{ console.error({url:page.url(),errors,body:await page.content()}); throw error })
  if(width===390) {
   assert.equal(await page.locator('.prod-card').count(),11)
   assert.equal(await page.locator('.prod-card').filter({hasText:'itc系列'}).count(),0)
  } else {
   assert.equal(await page.locator('.prod-card').count(),1)
   await page.locator('.prod-card').getByText('itc系列',{exact:true}).click()
   await picker(page).waitFor()
   assert.equal(await picker(page).locator('fieldset').count(),11)
   assert.equal(await picker(page).getByRole('radio',{checked:true}).count(),11)
   if(width===1440) {
    await picker(page).getByRole('button',{name:'查看设备1 TP-1资料',exact:true}).click()
    const detail=page.locator('.is-third-level-drawer')
    await detail.locator('.detail-page').waitFor()
    assert.equal(await detail.locator('.btn-add').count(),0)
    await detail.locator('.drawer-close').click()
   }
   await choose(page,0);await choose(page,1);await choose(page,0,false)
   await picker(page).getByText('合计 ¥200.00',{exact:true}).waitFor()
   if(width===1440) {
    await page.locator('.el-drawer').filter({has:picker(page)}).getByRole('button',{name:'关闭',exact:true}).click()
    await page.getByRole('button',{name:'继续编辑',exact:true}).click()
    await picker(page).getByText('已选 1 项',{exact:true}).waitFor()
   }
   assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=window.innerWidth),true)
   await page.screenshot({path:join(output,`series-${width}.png`),fullPage:true})
   await picker(page).getByRole('button',{name:'加入购物车',exact:true}).click()
   await picker(page).waitFor({state:'hidden'})
   assert.deepEqual(writes.filter(w=>w.endpoint==='/cart-items').map(w=>[w.body.product_id,w.body.quantity]),[[2,1]])
   assert.equal(writes.find(w=>w.endpoint==='/cart-items').body.snapshot_json.brand_series.name,'itc系列')
  }
  assert.deepEqual(errors,[]);results.push({path:'/mall',width,passed:true});await page.close()
 }
 {
  const {page,errors}=await open('/picker')
  await page.locator('.product-card .screen-general-select').click()
  await choose(page,0);await choose(page,1)
  await picker(page).getByRole('button',{name:'选择设备',exact:true}).click()
  await picker(page).waitFor({state:'hidden'})
  assert.equal(await page.evaluate(()=>window.selection.length),2)
  await page.locator('.product-card .screen-general-select').click()
  await choose(page,0,false);await choose(page,1,false)
  await picker(page).getByRole('button',{name:'选择设备',exact:true}).click()
  await picker(page).waitFor({state:'hidden'})
  assert.equal(await page.evaluate(()=>window.selection.length),0)
  assert.deepEqual(errors,[]);results.push({path:'/picker',editAndClear:true,passed:true});await page.close()
 }
 {
  const {page,errors}=await open('/retry')
  await choose(page,0);await choose(page,1)
  await picker(page).getByRole('button',{name:'选择设备',exact:true}).click()
  await picker(page).getByRole('alert').filter({hasText:'模拟第二项失败'}).waitFor()
  assert.deepEqual(await page.evaluate(()=>window.attempts),[1,2])
  await picker(page).getByRole('button',{name:'选择设备',exact:true}).click()
  await picker(page).waitFor({state:'hidden'})
  assert.deepEqual(await page.evaluate(()=>window.attempts),[1,2,2])
  assert.deepEqual(errors,[]);results.push({path:'/retry',passed:true});await page.close()
 }
 await writeFile(join(output,'browser-results.json'),JSON.stringify(results,null,2))
 console.log(JSON.stringify(results))
} finally { await browser?.close();await server.close();await rm(cacheDir,{recursive:true,force:true}) }
