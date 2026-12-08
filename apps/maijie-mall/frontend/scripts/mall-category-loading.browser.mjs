import assert from 'node:assert/strict'
import { mkdtemp, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'

const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright')
const root = fileURLToPath(new URL('../', import.meta.url))
const fixtureId = '/__mall-category-loading.js'
const fixture = `
import { createApp, h, ref } from 'vue';
import ElementPlus from 'element-plus';
import { Refresh, Delete } from '@element-plus/icons-vue';
import 'element-plus/dist/index.css';
import '/src/styles.css';
import MallCategoryManage from '/src/pages/MallCategoryManage.vue';
import api from '/src/api/index.js';
const makeLeaf = (id, name) => ({id, name, is_source:true, status:'active', product_count:2, children:[]});
const originalTree = [{id:1,name:'自制设备',is_source:true,status:'active',children:[
 {id:2,name:'讲台系列',is_source:true,status:'active',children:[makeLeaf(3,'讲台产品')]},
 {id:4,name:'书写板系列',is_source:true,status:'active',children:[{...makeLeaf(5,'书写板产品'), children:[makeLeaf(7,'移动板')]}]},
]}];
let tree = window.__empty ? [] : structuredClone(originalTree);
window.__requests = [];
window.__refreshes = [];
window.__writes = [];
window.__show = ref(true);
const findNode = (id, nodes=tree) => {
 for(const item of nodes){if(item.id===id)return item;const found=findNode(id,item.children);if(found)return found;}
};
api.get = async(path, options) => {
 window.__requests.push({path,params:structuredClone(options?.params)});
 if(path!=='/categories')throw Error('Unexpected GET '+path);
 if(options?.params?.refresh){
  const staleTree = structuredClone(tree);
  return new Promise((resolve,reject)=>window.__refreshes.push({
   finish(addLeaf=false){
    if(!tree.length)tree=structuredClone(originalTree);
    if(addLeaf&&!findNode(6))tree[0].children[1].children.push(makeLeaf(6,'新同步分类'));
    resolve({data:staleTree});
   },
   fail(){reject(Error('模拟产品档案暂不可用'));},
  }));
 }
 return {data:structuredClone(tree)};
};
api.put = async(path,payload) => {
 window.__writes.push({path,payload:structuredClone(payload)});
 const row=findNode(Number(path.split('/').at(-1)));Object.assign(row,payload);
 return {data:structuredClone(row)};
};
const app=createApp({render:()=>window.__show.value?h(MallCategoryManage):h('p','已经离开类目页')});
app.use(ElementPlus).component('Refresh',Refresh).component('Delete',Delete).mount('#app');
`

const cacheDir = await mkdtemp(join(tmpdir(), 'mall-category-loading-'))
const server = await createServer({
  root, cacheDir, base: '/',
  server: { host: '127.0.0.1', port: 0, hmr: false, watch: null },
  plugins: [{
    name: 'mall-category-loading-fixture',
    resolveId: id => id === fixtureId ? id : null,
    load: id => id === fixtureId ? fixture : null,
    configureServer(vite) {
      vite.middlewares.use((req, res, next) => {
        if (req.url !== '/__mall-category-loading') return next()
        res.setHeader('Content-Type', 'text/html')
        res.end('<div id="app" style="padding:16px"></div><script type="module" src="' + fixtureId + '"></script>')
      })
    },
  }],
})
let browser
try {
  await server.listen()
  browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH || undefined })
  const url = `http://127.0.0.1:${server.httpServer.address().port}/__mall-category-loading`

  for (const width of [1440, 1024]) {
    const page = await browser.newPage({ viewport: { width, height: 960 } })
    const errors = []
    page.on('pageerror', error => errors.push(error.message))
    await page.goto(url)
    await page.waitForFunction(() => window.__refreshes?.length === 1)
    // The archive request deliberately remains unresolved while the local
    // tree is already visible, selectable and editable.
    await page.getByRole('button', { name: /^讲台产品/ }).waitFor()
    await page.locator('.category-manager .el-loading-mask').waitFor({ state: 'hidden' })
    assert.equal(await page.locator('.category-manager .el-loading-mask:visible').count(), 0)
    const refresh = page.getByRole('button', { name: '刷新产品分类' })
    assert.equal(await refresh.getAttribute('aria-busy'), 'true')
    const local = await page.evaluate(() => window.__requests[0].params)
    assert.deepEqual(local, { include_inactive: true, local_only: true })

    await page.getByRole('button').filter({ hasText: '书写板系列' }).click()
    const fourthColumn = page.locator('.category-column').filter({ has: page.getByText('子分类', { exact: true }) })
    await fourthColumn.getByRole('button', { name: /移动板/ }).waitFor()
    const leaf = page.getByRole('button').filter({ hasText: '书写板产品' })
    // Element Plus exposes the hidden input as a switch; its parent is the
    // visible pointer target used by the existing settings page.
    await leaf.getByRole('switch').locator('..').click()
    await page.waitForFunction(() => window.__writes.length === 1 && window.__requests.length === 3)
    assert.equal(await leaf.getByRole('switch').getAttribute('aria-checked'), 'false')
    assert.equal(await page.locator('.category-manager .el-loading-mask:visible').count(), 0)

    await page.evaluate(() => window.__refreshes[0].finish(true))
    await page.getByText('新同步分类', { exact: true }).waitFor()
    await page.waitForFunction(() => document.querySelector('.head-actions .el-button')?.getAttribute('aria-busy') === 'false')
    assert.equal(await leaf.getByRole('switch').getAttribute('aria-checked'), 'false')
    assert.equal(await page.getByRole('button').filter({ hasText: '书写板系列' }).evaluate(element => element.classList.contains('selected')), true)

    // Manual refresh remains available; failure keeps the last usable tree.
    await refresh.click()
    await page.waitForFunction(() => window.__refreshes.length === 2)
    await page.evaluate(() => window.__refreshes[1].fail())
    await page.waitForFunction(() => document.querySelector('.head-actions .el-button')?.getAttribute('aria-busy') === 'false')
    await page.getByText('新同步分类', { exact: true }).waitFor()
    assert.deepEqual(errors, [])
    await page.close()
  }

  const page = await browser.newPage()
  const errors = []
  page.on('pageerror', error => errors.push(error.message))
  await page.addInitScript(() => { window.__empty = true })
  await page.goto(url)
  await page.waitForFunction(() => window.__refreshes?.length === 1)
  await page.evaluate(() => window.__refreshes[0].finish())
  await page.getByRole('button', { name: /^讲台产品/ }).waitFor()
  await page.getByRole('button', { name: '刷新产品分类' }).click()
  await page.waitForFunction(() => window.__refreshes.length === 2)
  const beforeLeaving = await page.evaluate(() => window.__requests.length)
  await page.evaluate(() => { window.__show.value = false })
  await page.getByText('已经离开类目页', { exact: true }).waitFor()
  await page.evaluate(() => window.__refreshes[1].finish(true))
  await page.waitForTimeout(50)
  assert.equal(await page.evaluate(() => window.__requests.length), beforeLeaving)
  assert.deepEqual(errors, [])
  await page.close()
  console.log('商城类目：慢同步不阻塞、编辑与选择保留、手动刷新、失败保留、空快照恢复和离开页面检查通过')
} finally {
  await browser?.close()
  await server.close()
  await rm(cacheDir, { recursive: true, force: true })
}
