import assert from 'node:assert/strict'
import { fileURLToPath } from 'node:url'
import { mkdtemp, mkdir, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { createServer } from 'vite'

const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright')
const root = fileURLToPath(new URL('../', import.meta.url))
const fixtureId = '/__multiple-products.js'
const fixture = `
import {createApp} from 'vue';import {createPinia} from 'pinia';
import {createRouter,createMemoryHistory} from 'vue-router';
import ElementPlus from 'element-plus';import 'element-plus/dist/index.css';import '/src/styles.css';
import SolutionDetail from '/src/pages/SolutionDetail.vue';import api from '/src/api/index.js';
import {useAuthStore} from '/src/stores/auth.js';
const business=window.__business||'项目销售';const room='录播教室';
const products=[
 {id:101,product_archive_id:1001,name:'学生摄像机',full_name:'高清录播学生摄像机',brand:'迈杰',model:'HCRB-DSF',guide_price:6800,a1_price:4000,cost_price:4000,salesperson_price:5000,dealer_price:6800},
 {id:102,product_archive_id:1002,name:'教师摄像机',full_name:'高清录播教师摄像机',brand:'迈杰',model:'HCRB-DTF',guide_price:4600,a1_price:2500,cost_price:2500,salesperson_price:3000,dealer_price:4600},
];
function product(id){return {...products.find(p=>p.id===id),status:'active',unit:'台',category_path:['自制设备','录播设备'],commodity_name:'录播摄像机',commodity_products:products.map(p=>({...p})),commodity_representative_product_id:101};}
const accessory={id:201,product_archive_id:2001,name:'摄像机支架',brand:'迈杰',model:'ZJ-1',unit:'个',status:'active',guide_price:100,a1_price:50};
const card={...product(101),name:'录播摄像机'};
function archive(id){return id===2001 ? {id,shortName:'摄像机支架',name:'摄像机支架',parameterRows:[{scheme:'材质：钢制'}]} : {
 id,shortName:products.find(p=>p.product_archive_id===id)?.name,
 name:products.find(p=>p.product_archive_id===id)?.full_name,
 brand:'迈杰',model:products.find(p=>p.product_archive_id===id)?.model,
 parameterRows:[{scheme:'分辨率：1080P',tender:'分辨率：不低于1080P',bid:'分辨率：1080P'}],
 optionalGroups:[{id:1,name:'配件',required:false,selectionType:'single',items:[{productId:2001,shortName:'摄像机支架',quantity:2}]}],
};}
window.__requests=[];window.__archiveFixture=archive;
api.get=async(path,options={})=>{
 if(path==='/opportunities/1')return {data:{id:1,name:'多产品测试',order_type:business,owner_id:1}};
 if(path==='/solutions/1')return {data:{id:1,name:'摄像机方案',version_no:0,review_status:'draft',opportunity_id:1,opportunity_order_type:business,created_by_id:1,discount:1,classroom_configs:business==='产品销售'?{}:{[room]:{count:1}},items:[]}};
 if(path.endsWith('/working-draft'))return {data:JSON.parse(localStorage.getItem('picker-draft')||'null')};
 if(path==='/categories')return {data:[{id:1,name:'自制设备',children:[]}]};
 if(path==='/products')return {data:{items:options.params?.product_archive_id?[accessory]:[card],total:1}};
 if(path.startsWith('/products/'))return {data:product(Number(path.split('/').at(-1)))};
 if(path.startsWith('/product-archive-products/'))return {data:archive(Number(path.split('/').at(-1)))};
 if(path==='/mall-price-preference')return {data:{price_label:'媒体价格'}};
 return {data:[]};
};
api.put=async(path,payload)=>{window.__requests.push({path,payload:JSON.parse(JSON.stringify(payload))});
 if(path.endsWith('/working-draft'))localStorage.setItem('picker-draft',JSON.stringify({payload}));return {data:{}}};
api.post=async(path,payload)=>{window.__requests.push({path,payload:JSON.parse(JSON.stringify(payload))});
 if(path.endsWith('/versions'))window.__savedVersion=JSON.parse(JSON.stringify(payload));return {data:{id:1,version_no:1}}};
const router=createRouter({history:createMemoryHistory(),routes:[{path:'/opportunity/:opportunityId/solution/:solutionId',component:SolutionDetail},{path:'/projects',component:{template:'<div>项目</div>'}}]});
const pinia=createPinia();useAuthStore(pinia).user={id:1,name:'测试用户',roles:['admin'],permissions:['*']};
await router.push('/opportunity/1/solution/1');await router.isReady();
const app=createApp(SolutionDetail).use(ElementPlus).use(pinia).use(router);app.mount('#app');window.__state=app._instance.setupState;
`
const cache = await mkdtemp(join(tmpdir(), 'mall-multiple-products-'))
const server = await createServer({ root, cacheDir: cache, base: '/', server: { host: '127.0.0.1', port: 0, hmr: false, watch: null }, plugins: [{
  name: 'multiple-products-fixture', resolveId: id => id === fixtureId ? id : null, load: id => id === fixtureId ? fixture : null,
  configureServer(vite) { vite.middlewares.use((req, res, next) => {
    if (req.url !== '/__multiple-products') return next()
    res.setHeader('Content-Type', 'text/html')
    res.end('<div id="app" style="padding:16px"></div><script type="module" src="' + fixtureId + '"></script>')
  }) },
}] })

let browser
try {
  await server.listen()
  browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH || undefined })
  const url = `http://127.0.0.1:${server.httpServer.address().port}/__multiple-products`
  async function open(business, width = 1440) {
    const page = await browser.newPage({ viewport: { width, height: width < 768 ? 844 : 960 } })
    const errors = []
    page.on('pageerror', error => errors.push(error.message))
    await page.addInitScript(business => { window.__business = business }, business)
    await page.route('**/api/maijie-mall/**', async route => {
      const path = new URL(route.request().url()).pathname
      const id = Number(path.match(/product-archive-products\/(\d+)/)?.[1])
      const data = id ? await page.evaluate(id => window.__archiveFixture(id), id) : []
      await route.fulfill({ contentType: 'application/json', body: JSON.stringify({ success: true, data, message: '' }) })
    })
    await page.goto(url)
    try { await page.waitForFunction(() => window.__state?.draftReady, null, { timeout: 10000 }) }
    catch (error) { console.error('加载诊断', errors, await page.locator('body').innerText()); throw error }
    await page.evaluate(() => window.__state.openProductPicker('录播教室', { group_key: 'equipment', child_key: 'recording' }))
    await page.locator('.product-card').waitFor()
    return { page, errors }
  }
  const selections = page => page.evaluate(() => JSON.parse(JSON.stringify(window.__state.pickerSelections.mall)))
  const items = page => page.evaluate(() => JSON.parse(JSON.stringify(window.__state.items)))
  function selectedRow(page, model) { return page.getByRole('group', { name: new RegExp(`已选择产品：.*${model}`) }) }
  async function configure(page, { model, quantity, accessory = false, edit = false }) {
    if (edit) await selectedRow(page, model).getByRole('button', { name: '调整选配', exact: true }).click()
    else await page.locator('.product-card').getByRole('button', { name: /^(选择|继续选择)$/ }).click()
    await page.locator('.detail-page .option-group').filter({ has: page.getByRole('heading', { name: '产品', exact: true }) }).waitFor()
    const group = page.locator('.detail-page .option-group').filter({ has: page.getByRole('heading', { name: '产品', exact: true }) })
    const variant = group.getByRole('button', { name: model === 'HCRB-DSF' ? '学生摄像机' : '教师摄像机', exact: true })
    await variant.locator('.option-choice-label').click()
    await page.waitForFunction(model => {
      const node = document.querySelector('.detail-page')
      const state = node?.__vueParentComponent?.setupState
      return state?.optionsReady && state.product?.model === model
    }, model)
    if (accessory) {
      const accessoryChoice = page.locator('.detail-page .option-group')
        .filter({ has: page.getByRole('heading', { name: '配件', exact: true }) })
        .getByRole('button', { name: /摄像机支架/ })
      await accessoryChoice.scrollIntoViewIfNeeded()
      await accessoryChoice.press('Enter')
    }
    if (quantity !== undefined) {
      const input = page.locator('.detail-page .qty-input input')
      await input.fill(String(quantity)); await input.press('Tab')
    }
    await page.getByRole('button', { name: '完成选配', exact: true }).click()
    await page.waitForFunction(() => !window.__state.pickerProductDetailVisible)
  }
  async function customize(page, model, content = null, index = 0) {
    await selectedRow(page, model).nth(index).getByRole('button', { name: /^(定制|已定制)$/ }).click()
    const dialog = page.getByRole('dialog', { name: /定制内容 -/ })
    if (content === null) await dialog.getByRole('button', { name: '取消定制', exact: true }).click()
    else {
      await dialog.locator('textarea').fill(content)
      await dialog.getByRole('button', { name: '保存并选择商品', exact: true }).click()
    }
    await dialog.waitFor({ state: 'hidden' })
  }
  for (const business of ['产品销售', '项目销售']) {
    const { page, errors } = await open(business)
    try {
      await configure(page, { model: 'HCRB-DSF', quantity: 2, accessory: true })
      await configure(page, { model: 'HCRB-DTF', quantity: 3 })
      let rows = await selections(page)
      assert.deepEqual(rows.map(row => row.id), [101, 102])
      assert.deepEqual(rows.map(row => row._solution_option_config.quantity), [2, 3])
      assert.deepEqual(rows.map(row => row._solution_option_config.unitPrice), [7000, 4600])
      assert.notEqual(rows[0]._solution_picker_key, rows[1]._solution_picker_key)
      await customize(page, 'HCRB-DSF', '学生摄像机机身定制蓝色')
      await configure(page, { model: 'HCRB-DSF', quantity: 4, edit: true })
      rows = await selections(page)
      assert.equal(rows.length, 2)
      assert.equal(rows[0]._solution_option_config.quantity, 4)
      assert.equal(rows[0].quote_customization.content, '学生摄像机机身定制蓝色')
      assert.equal(rows[1]._solution_option_config.quantity, 3)
      assert.equal(rows[1].quote_customization, undefined)
      await customize(page, 'HCRB-DSF')
      rows = await selections(page)
      assert.equal(rows[0].quote_customization, undefined)
      assert.equal(rows[0]._solution_option_config.snapshot.quote_customization, undefined)
      assert.equal(rows[0]._solution_option_config.unitPrice, 7000)
      await customize(page, 'HCRB-DTF', '教师摄像机机身定制白色')
      await selectedRow(page, 'HCRB-DSF').getByRole('button', { name: '移除', exact: true }).click()
      rows = await selections(page)
      assert.equal(rows.length, 1); assert.equal(rows[0].id, 102)
      assert.equal(rows[0].quote_customization.content, '教师摄像机机身定制白色')
      await configure(page, { model: 'HCRB-DSF', quantity: 2, accessory: true })
      rows = await selections(page)
      assert.equal(rows[1].quote_customization, undefined)
      assert.equal(await page.locator('.configured-selection').count(), 2)
      await mkdir('/tmp/mall-multiple-products', { recursive: true })
      await page.screenshot({ path: `/tmp/mall-multiple-products/${business}.png`, animations: 'disabled' })
      await page.locator('.unified-picker-footer button').click()
      await page.waitForFunction(() => !window.__state.productPickerVisible)
      let saved = await items(page)
      const student = saved.find(row => row.product_id === 101)
      const teacher = saved.find(row => row.product_id === 102)
      const support = saved.find(row => row.snapshot_json.option_component)
      assert.equal(student.quantity, 2); assert.equal(student.unit_price, 6800)
      assert.equal(teacher.quantity, 3); assert.equal(teacher.unit_price, 4600)
      assert.equal(teacher.snapshot_json.quote_customization.content, '教师摄像机机身定制白色')
      assert.equal(support.product_id, 201); assert.equal(support.quantity, 4)
      assert.equal(support.snapshot_json.option_parent_lineage, student.lineage_key)
      assert.equal(saved.some(row => Object.keys(row.snapshot_json).some(key => key.startsWith('_solution_picker'))), false)
      await page.evaluate(() => window.__state.persistWorkingDraft())
      await page.reload(); await page.waitForFunction(() => window.__state?.draftReady)
      saved = await items(page)
      assert.equal(saved.find(row => row.product_id === 101).quantity, 2)
      assert.equal(saved.find(row => row.product_id === 102).snapshot_json.quote_customization.content, '教师摄像机机身定制白色')
      // Explicitly editing an existing scheme row remains a single-row replacement.
      const beforeReplacementCount = saved.length
      await page.evaluate(() => window.__state.openProductReplacement(window.__state.items.find(row => row.product_id === 102)))
      await configure(page, { model: 'HCRB-DSF', quantity: 9 })
      saved = await items(page)
      assert.equal(saved.length, beforeReplacementCount)
      assert.equal(saved.filter(row => row.product_id === 101).length, 2)
      assert.equal(saved.find(row => row.snapshot_json.quote_customization?.enabled), undefined)
      await page.evaluate(() => { window.__state.saveAll() })
      const versionDialog = page.getByRole('dialog', { name: '保存新版本', exact: true })
      await versionDialog.locator('input').fill('同时加入学生和教师摄像机回归')
      await versionDialog.getByRole('button', { name: '生成版本', exact: true }).click()
      await page.waitForFunction(() => window.__savedVersion)
      const version = await page.evaluate(() => window.__savedVersion)
      assert.deepEqual(version.items.map(row => row.product_id), saved.map(row => row.product_id))
      assert.deepEqual(version.items.map(row => row.snapshot_json), saved.map(row => row.snapshot_json))
      assert.deepEqual(errors, [])
      console.log(`${business}：同商品多产品、数量/选配/定制独立、调整/移除、配件拆行、草稿恢复、单行替换和版本保存通过。`)
    } catch (error) {
      console.error(business, errors, await page.evaluate(() => ({ text: document.body.innerText, selected: window.__state?.pickerSelections.mall, items: window.__state?.items })))
      throw error
    } finally { await page.close() }
  }
  for (const business of ['产品销售', '项目销售']) {
    const { page, errors } = await open(business)
    await configure(page, { model: 'HCRB-DSF', quantity: 2, accessory: true })
    await customize(page, 'HCRB-DSF', '机身蓝色')
    await configure(page, { model: 'HCRB-DSF', quantity: 3, accessory: true })
    await customize(page, 'HCRB-DSF', '机身白色', 1)
    await page.locator('.unified-picker-footer button').click()
    let saved = await items(page)
    let parents = saved.filter(row => row.product_id === 101)
    assert.equal(parents.length, 2)
    assert.equal(saved.filter(row => row.snapshot_json.option_component).length, 2)
    assert.notEqual(parents[0].snapshot_json.option_bundle_key, parents[1].snapshot_json.option_bundle_key)
    await page.evaluate(() => {
      const parent = window.__state.items.find(row => row.snapshot_json.quote_customization?.content === '机身蓝色')
      parent.quantity = 4; window.__state.onQuantityChange(parent)
    })
    saved = await items(page)
    parents = saved.filter(row => row.product_id === 101)
    for (const parent of parents) {
      const child = saved.find(row => row.snapshot_json.option_component && row.snapshot_json.option_bundle_key === parent.snapshot_json.option_bundle_key)
      assert.equal(child.quantity, parent.quantity * 2)
    }
    await page.evaluate(() => window.__state.deleteItem(window.__state.items.find(row => row.snapshot_json.quote_customization?.content === '机身蓝色')))
    saved = await items(page)
    assert.equal(saved.filter(row => row.product_id === 101).length, 1)
    assert.equal(saved.find(row => row.snapshot_json.option_component).quantity, 6)
    if (business === '项目销售') {
      await page.evaluate(() => window.__state.openProductPicker('另一间教室', { group_key: 'equipment', child_key: 'recording' }))
      await configure(page, { model: 'HCRB-DSF', quantity: 1, accessory: true })
      await customize(page, 'HCRB-DSF', '机身白色')
      await page.locator('.unified-picker-footer button').click()
      saved = await items(page)
      assert.equal(saved.filter(row => row.snapshot_json.option_component).length, 2)
      await page.evaluate(() => {
        const parent = window.__state.items.find(row => row.product_id === 101 && row.classroom_type === '录播教室')
        parent.quantity = 2; window.__state.onQuantityChange(parent)
      })
      saved = await items(page)
      assert.equal(saved.find(row => row.snapshot_json.option_component && row.classroom_type === '录播教室').quantity, 4)
      assert.equal(saved.find(row => row.snapshot_json.option_component && row.classroom_type === '另一间教室').quantity, 2)
      await page.evaluate(() => window.__state.deleteItem(window.__state.items.find(row => row.product_id === 101 && row.classroom_type === '录播教室')))
      assert.equal((await items(page)).filter(row => row.snapshot_json.option_component).length, 1)
    }
    assert.deepEqual(errors, [])
    await page.close()
    console.log(`${business}：同款产品不同定制的配件数量和删除独立通过。`)
  }
  // The same SKU can be selected with different configurations. Identical
  // configurations continue to merge quantities when added to the scheme.
  const { page, errors } = await open('产品销售', 1024)
  await configure(page, { model: 'HCRB-DSF', quantity: 2 })
  await configure(page, { model: 'HCRB-DSF', quantity: 3 })
  await configure(page, { model: 'HCRB-DSF', quantity: 1, accessory: true })
  await configure(page, { model: 'HCRB-DSF', quantity: 2, accessory: true })
  assert.equal((await selections(page)).length, 4)
  const layout = await page.locator('.configured-selection').evaluateAll(nodes => nodes.map(node => ({ width: node.clientWidth, scrollWidth: node.scrollWidth })))
  assert.ok(layout.every(row => row.scrollWidth <= row.width + 1))
  await page.screenshot({ path: '/tmp/mall-multiple-products/1024.png', animations: 'disabled' })
  await page.locator('.unified-picker-footer button').click()
  const saved = await items(page)
  assert.deepEqual(saved.filter(row => row.product_id === 101).map(row => row.quantity).sort(), [3, 5])
  assert.equal(saved.filter(row => row.snapshot_json.option_component).length, 1)
  assert.equal(saved.find(row => row.snapshot_json.option_component).quantity, 6)
  assert.deepEqual(errors, []); await page.close()
  const mobile = await open('项目销售', 390)
  await configure(mobile.page, { model: 'HCRB-DSF', quantity: 1 })
  await configure(mobile.page, { model: 'HCRB-DTF', quantity: 1 })
  assert.equal((await selections(mobile.page)).length, 2)
  assert.deepEqual(mobile.errors, []); await mobile.page.close()
  console.log('同 SKU 不同选配分别保留，相同选配合并数量；1024px 新列表无溢出，手机多产品选择回归通过。')
} finally {
  await browser?.close(); await server.close(); await rm(cache, { recursive: true, force: true })
}
