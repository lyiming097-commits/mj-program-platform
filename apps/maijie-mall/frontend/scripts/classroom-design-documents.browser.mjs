import assert from 'node:assert/strict'
import { fileURLToPath } from 'node:url'
import { createServer } from 'vite'
import { mkdtemp, mkdir, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'

const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright')
const root = fileURLToPath(new URL('../', import.meta.url))
const fixtureId = '/__classroom-designs.js'
const png = Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jT1kAAAAASUVORK5CYII=', 'base64')
const fixture = `
import {createApp} from 'vue';import {createPinia} from 'pinia';
import {createRouter,createMemoryHistory} from 'vue-router';
import ElementPlus from 'element-plus';import 'element-plus/dist/index.css';import '/src/styles.css';
import SolutionDetail from '/src/pages/SolutionDetail.vue';import api from '/src/api/index.js';
import {useAuthStore} from '/src/stores/auth.js';
const room='单班教室';const business=window.__business||'项目销售';
const row={id:1,product_id:null,quantity:1,classroom_type:room,unit_price:100,a1_unit_price:50,
 actual_factory_unit_price:100,dealer_unit_price:100,bid_unit_price:100,discount:1,
 snapshot_json:{name:'讲台',brand:'迈杰',classroom_category:{group_key:'equipment',child_key:'display'}}};
window.__requests=[];window.__version=null;
api.get=async path=>{
 if(path==='/opportunities/1')return {data:{id:1,name:'测试项目',order_type:business,owner_id:1}};
 if(path==='/solutions/1')return {data:window.__version||{id:1,name:room,version_no:0,review_status:'draft',
  opportunity_id:1,opportunity_order_type:business,created_by_id:1,discount:1,
  classroom_configs:{[room]:{count:1}},items:[structuredClone(row)]}};
 if(path.endsWith('/working-draft'))return {data:JSON.parse(localStorage.getItem('design-draft')||'null')};
 return {data:[]};
};
api.put=async(path,payload)=>{window.__requests.push({path,payload:JSON.parse(JSON.stringify(payload))});
 localStorage.setItem('design-draft',JSON.stringify({payload}));return {data:{}}};
api.post=async(path,payload)=>{
 if(path==='/upload/product-file'){
  const image=payload.get('file');window.__requests.push({path,file:image.name});
  if(window.__delayUpload)await new Promise(resolve=>window.__releaseUpload=resolve);
  if(window.__failUpload)throw Error('测试上传失败');
  return {data:{filename:image.name,url:'/__uploaded.png?name='+encodeURIComponent(image.name),size:image.size}};
 }
 window.__requests.push({path,payload:JSON.parse(JSON.stringify(payload))});
 if(path.endsWith('/versions'))window.__savedVersion=JSON.parse(JSON.stringify(payload));
 return {data:{id:1,version_no:1}};
};
api.delete=async path=>{window.__requests.push({path,method:'DELETE'});return {data:{}}};
const router=createRouter({history:createMemoryHistory(),routes:[
 {path:'/opportunity/:opportunityId/solution/:solutionId',component:SolutionDetail},
 {path:'/projects',component:{template:'<div>项目</div>'}}
]});const pinia=createPinia();
useAuthStore(pinia).user={id:1,roles:['admin'],permissions:['*']};
await router.push('/opportunity/1/solution/1');await router.isReady();
const app=createApp(SolutionDetail).use(ElementPlus).use(pinia).use(router);app.mount('#app');
window.__state=app._instance.setupState;
`
const cache = await mkdtemp(join(tmpdir(), 'mall-design-browser-'))
const server = await createServer({root,cacheDir:cache,base:'/',server:{host:'127.0.0.1',port:0,hmr:false,watch:null},plugins:[{
  name:'classroom-design-fixture',resolveId:id=>id===fixtureId?id:null,load:id=>id===fixtureId?fixture:null,
  configureServer(vite){vite.middlewares.use((req,res,next)=>{
    if(req.url.startsWith('/__uploaded.png')){res.setHeader('Content-Type','image/png');res.end(png);return}
    if(req.url!=='/__classroom-designs')return next();res.setHeader('Content-Type','text/html');
    res.end('<div id="app" style="padding:16px"></div><script type="module" src="'+fixtureId+'"></script>');
  })}
}]})
let browser
try {
  await server.listen()
  browser=await chromium.launch({headless:true,executablePath:process.env.CHROMIUM_PATH||undefined})
  const url=`http://127.0.0.1:${server.httpServer.address().port}/__classroom-designs`
  for(const width of [1440,1024]){
    const page=await browser.newPage({viewport:{width,height:width===1440?960:640}})
    const errors=[];page.on('pageerror',error=>errors.push(error.message));await page.goto(url)
    await page.waitForFunction(()=>window.__state?.draftReady)
    const buttons=page.getByRole('group',{name:'教室图纸'})
    assert.deepEqual((await buttons.locator('button').allTextContents()).map(text=>text.trim()),['效果图','系统拓扑','强电接线图','弱电接线图'])
    await buttons.getByRole('button',{name:'效果图',exact:true}).click()
    const dialog=page.getByRole('dialog',{name:'单班教室 · 效果图',exact:true})
    const upload=dialog.locator('input[type="file"]')
    await upload.setInputFiles([{name:'效果一.png',mimeType:'image/png',buffer:png},{name:'效果二.png',mimeType:'image/png',buffer:png}])
    await dialog.locator('figure').nth(1).waitFor();assert.equal(await dialog.locator('figure').count(),2)
    await dialog.locator('figure img').first().click()
    await page.locator('.el-image-viewer__wrapper').waitFor()
    await page.keyboard.press('Escape');await page.locator('.el-image-viewer__wrapper').waitFor({state:'hidden'})
    assert.equal(await dialog.isVisible(),true)
    await page.evaluate(()=>window.__state.persistWorkingDraft())
    assert.equal(await page.evaluate(()=>JSON.parse(localStorage.getItem('design-draft')).payload.roomDesignDocuments.单班教室.rendering.length),2)
    const box=await dialog.boundingBox();assert.ok(box.y>=0&&box.y+box.height<=page.viewportSize().height)
    if(width===1440){await mkdir('/tmp/mall-classroom-designs',{recursive:true});await page.screenshot({path:'/tmp/mall-classroom-designs/upload-preview.png'})}
    await dialog.getByRole('button',{name:'关闭',exact:true}).click()
    await page.reload();await page.waitForFunction(()=>window.__state?.draftReady)
    await buttons.getByRole('button',{name:'效果图',exact:true}).click();await dialog.locator('figure').nth(1).waitFor()
    await dialog.getByRole('button',{name:'移除效果一.png',exact:true}).click()
    const confirm=page.getByRole('dialog',{name:'移除图片',exact:true});await confirm.getByRole('button',{name:'移除',exact:true}).click()
    await page.waitForFunction(()=>window.__state.roomDesignDocuments.单班教室.rendering.length===1)
    assert.equal(await page.evaluate(()=>window.__requests.some(r=>r.method==='DELETE')),false)
    await dialog.getByRole('button',{name:'关闭',exact:true}).click()
    await buttons.getByRole('button',{name:'系统拓扑',exact:true}).click()
    const topology=page.getByRole('dialog',{name:'单班教室 · 系统拓扑',exact:true})
    await page.evaluate(()=>{window.__delayUpload=true})
    await topology.locator('input[type="file"]').setInputFiles({name:'拓扑.png',mimeType:'image/png',buffer:png})
    await topology.getByRole('status').waitFor()
    assert.equal(await page.evaluate(()=>window.__state.persistUnsavedWorkingDraft()),false)
    assert.equal(await topology.getByRole('button',{name:'关闭',exact:true}).isDisabled(),true)
    await page.evaluate(()=>{window.__delayUpload=false;window.__releaseUpload()})
    await topology.locator('figure').waitFor();await topology.getByRole('button',{name:'关闭',exact:true}).click()
    await page.evaluate(()=>{window.__state.openRenameClassroom('单班教室');window.__state.classroomForm.name='智慧教室';window.__state.confirmRenameClassroom()})
    assert.equal(await page.evaluate(()=>window.__state.roomDesignDocuments.智慧教室.rendering.length),1)
    assert.equal(await page.evaluate(()=>window.__state.roomDesignDocuments.单班教室),undefined)
    await page.evaluate(()=>{window.__state.openCopyClassroom('智慧教室');window.__state.classroomForm.name='副本教室';window.__state.confirmCopyClassroom()})
    assert.equal(await page.evaluate(()=>window.__state.roomDesignDocuments.副本教室.topology.length),1)
    await page.evaluate(()=>{void window.__state.saveAll()}) // opens the version-description prompt
    const save=page.getByRole('dialog',{name:'保存新版本',exact:true})
    await save.locator('input').fill('添加教室图纸');await save.getByRole('button',{name:'生成版本',exact:true}).click()
    try {
      await page.waitForFunction(()=>Boolean(window.__savedVersion), null, {timeout:10000})
    } catch (error) {
      console.error(await page.evaluate(()=>({requests:window.__requests, messages:[...document.querySelectorAll('.el-message')].map(el=>el.textContent), saving:window.__state.saving})))
      throw error
    }
    const saved=await page.evaluate(()=>window.__savedVersion.classroom_configs)
    assert.equal(saved.智慧教室.design_documents.rendering.length,1)
    assert.equal(saved.副本教室.design_documents.topology.length,1)
    assert.deepEqual(errors,[]);await page.close()
    console.log(`桌面 ${width}px：上传、预览、草稿恢复及版本保存通过`)
  }
  for(const scenario of ['mobile','product']){
    const page=await browser.newPage({viewport:{width:scenario==='mobile'?390:1440,height:844}})
    const errors=[];page.on('pageerror',error=>errors.push(error.message))
    if(scenario==='product')await page.addInitScript(()=>window.__business='产品销售')
    await page.goto(url)
    try {
      await page.waitForFunction(()=>window.__state?.draftReady,null,{timeout:10000})
    } catch (error) {
      console.error(scenario,errors,await page.evaluate(()=>({ready:window.__state?.draftReady,loading:window.__state?.loading,solution:window.__state?.sol})))
      throw error
    }
    assert.equal(await page.getByRole('group',{name:'教室图纸'}).count(),0);await page.close()
  }
  console.log('教室图纸：桌面四入口、多图上传/大图预览、草稿恢复、移除不删除原图、上传离开保护、改名/复制和版本保存、手机与产品销售回归通过。')
}finally{await browser?.close();await server.close();await rm(cache,{recursive:true,force:true})}
