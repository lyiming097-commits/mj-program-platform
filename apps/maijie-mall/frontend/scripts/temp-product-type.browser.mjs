import assert from 'node:assert/strict'
import { fileURLToPath } from 'node:url'
import { mkdtemp, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { createServer } from 'vite'

const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright')
const root = fileURLToPath(new URL('../', import.meta.url))
const fixtureId = '/__temp-product-type.js'
const fixture = `
import { createApp, h } from 'vue';
import { createPinia } from 'pinia';
import { createRouter, createMemoryHistory, RouterView } from 'vue-router';
import ElementPlus from 'element-plus';
import 'element-plus/dist/index.css';
import '/src/styles.css';
import TempProducts from '/src/pages/TempProducts.vue';
import TempProductEdit from '/src/pages/TempProductEdit.vue';
import TempProductDetail from '/src/pages/TempProductDetail.vue';
import { useAuthStore } from '/src/stores/auth.js';
import api from '/src/api/index.js';
const product={id:7,name:'临时配件',product_type:'外贸产品',model:'A-1',unit:'个',brand:'迈杰',
 category:'',category_path:[],target_category_id:null,target_mall_catalog_id:null,
 conversion_status:'temp',converted:false,image_url:'[]',guide_price:10,cost_price:5,archive_parameters:[]};
window.__writes=[];
api.get=async(path)=>{
 if(path==='/temp-products/7')return {data:structuredClone(product)};
 if(path==='/temp-products')return {data:{items:[structuredClone(product)],total:1,category_paths:[]}};
 if(path==='/products')return {data:{items:[],total:0}};
 if(['/categories','/product-catalogs'].includes(path))return {data:[]};
 throw Error('Unexpected GET '+path);
};
api.put=async(path,payload)=>{window.__writes.push({path,payload:structuredClone(payload)});Object.assign(product,payload);return {data:structuredClone(product)}};
const router=createRouter({history:createMemoryHistory(),routes:[
 {path:'/temp-products',component:TempProducts},
 {path:'/temp-products/edit/:id',component:TempProductEdit},
 {path:'/temp-products/:id',component:TempProductDetail},
]});
const pinia=createPinia();
useAuthStore(pinia).user={id:1,can_use_system_admin:true,roles:['admin'],permissions:['temp_product.edit','product.admin']};
await router.push('/temp-products/edit/7');await router.isReady();window.__router=router;
createApp({render:()=>h(RouterView)}).use(ElementPlus).use(pinia).use(router).mount('#app');
`
const cacheDir = await mkdtemp(join(tmpdir(), 'mall-temp-type-'))
const server = await createServer({
  root, cacheDir, base: '/', server: { host: '127.0.0.1', port: 0, hmr: false, watch: null },
  optimizeDeps: { include: ['vue', 'pinia', 'vue-router', 'element-plus', 'lucide-vue-next', '@element-plus/icons-vue', 'axios'] },
  plugins: [{
    name: 'temp-product-type-fixture',
    resolveId: id => id === fixtureId ? id : null,
    load: id => id === fixtureId ? fixture : null,
    configureServer(vite) {
      vite.middlewares.use((req, res, next) => {
        if (req.url !== '/__temp-product-type') return next()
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
  const url = `http://127.0.0.1:${server.httpServer.address().port}/__temp-product-type`
  for (const width of [1440, 1024, 390]) {
    const page = await browser.newPage({ viewport: { width, height: 960 } })
    const errors = []
    page.on('pageerror', error => errors.push(error.message))
    page.on('console', message => { if (message.type() === 'error') console.log(message.text()) })
    await page.goto(url)
    await page.waitForTimeout(1500)
    await page.reload()
    await page.getByText('编辑临时商品', { exact: true }).waitFor()
    const field = page.getByRole('textbox', { name: '产品类型（临时）', exact: true })
    if (width === 390) {
      assert.equal(await field.count(), 0)
    } else {
      await field.waitFor()
      assert.equal(await field.inputValue(), '外贸产品')
      await field.fill('加工业务（优学-加工）')
      assert.equal(await page.evaluate(() => {
        const event = new Event('beforeunload', { cancelable: true }); window.dispatchEvent(event); return event.defaultPrevented
      }), true)
      await page.getByRole('button', { name: '保存', exact: true }).click()
      await page.waitForFunction(() => window.__writes.length > 0)
      await page.waitForFunction(() => window.__router.currentRoute.value.path === '/temp-products')
      await page.getByText('产品类型（临时）', {exact:true}).waitFor()
      await page.getByRole('columnheader', { name: '产品类型（临时）', exact: true }).waitFor()
      await page.getByRole('cell', { name: '加工业务（优学-加工）', exact: true }).waitFor()
      await page.locator('.el-loading-mask').waitFor({state:'hidden'})
      await page.screenshot({path:`/tmp/mall-type-list-${width}.png`,fullPage:true})
      const request = await page.evaluate(() => window.__writes.at(-1))
      assert.equal(request.payload.product_type, '加工业务（优学-加工）')
      assert.equal(request.payload.target_category_id, null)
      await page.evaluate(() => window.__router.push('/temp-products/7'))
      await page.getByText('产品类型（临时）', { exact: true }).waitFor()
      await page.getByText('加工业务（优学-加工）', { exact: true }).waitFor()
    }
    assert.deepEqual(errors, [])
    await page.close()
  }
  console.log('Temporary product type: desktop edit/save/list/detail and mobile visibility passed')
} finally {
  await browser?.close()
  await server.close()
  await rm(cacheDir, { recursive: true, force: true })
}
