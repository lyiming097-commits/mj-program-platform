import assert from 'node:assert/strict'
import { fileURLToPath } from 'node:url'
import { mkdir } from 'node:fs/promises'
import { createServer } from 'vite'

const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright')
const root = fileURLToPath(new URL('../', import.meta.url))
const screenshotDir = process.env.SCREENSHOT_DIR || fileURLToPath(new URL('../.runtime/anomaly-review-browser/', import.meta.url))
await mkdir(screenshotDir, { recursive: true })
const fixtureId = '/__anomaly-review.js'
const fixture = `
import { createApp, h } from 'vue';
import { createPinia } from 'pinia';
import { createRouter, createMemoryHistory, RouterView } from 'vue-router';
import ElementPlus from 'element-plus';
import 'element-plus/dist/index.css';
import '/src/styles.css';
import ReviewPage from '/src/pages/SolutionAnomalyReviews.vue';
import ProjectTabs from '/src/components/ProjectWorkspaceTabs.vue';
import ReviewAction from '/src/components/solution/SolutionAnomalyReviewAction.vue';
import { useAuthStore } from '/src/stores/auth.js';
import api from '/src/api/index.js';

let record = null;
const history = [];
window.__posts = [];
window.__postPaths = [];
const roleLabels={sales_manager:'销售经理',sales_supervisor:'销售主管',business:'商务',finance:'财务'};
const anomalies = [{itemId:1,productName:'浏览器测试产品',classroomType:'教室一',totalQuantity:'12.500',a1UnitPrice:'60',quoteUnitPrice:'100',quoteTotal:'1250.00',grossMarginRate:40,codes:['GROSS_MARGIN_ABNORMAL'],reasons:['毛利异常']}];
const data = () => ({ solutionId:1,projectId:1,solutionName:'浏览器测试方案',projectName:'浏览器测试项目',customerName:'测试客户',versionNo:1,
ownerName:'测试负责人',contentRevision:(window.__contentRevision || 'a').repeat(64),supportsHistoricalRoleNotes:true,supportsIndependentRoleNotes:!window.__legacy,isCurrent:true,status:record?(record.revokedAt?'revoked':!record.versionMatches?'invalidated':record.effective?'confirmed_normal':'pending'):'pending',canConfirm:!record || Boolean(record.revokedAt) || !record.effective,
canEdit:Boolean(record && Object.keys(record.roleNotes).length),canRevoke:Boolean(record?.versionMatches && !record.revokedAt),
canWriteNoteRoles:Object.fromEntries(Object.keys(roleLabels).map(role=>[role,!window.__financeOnly || role==='finance'])),
rawAnomalyCodes:window.__normal?[]:['GROSS_MARGIN_ABNORMAL'],rawAnomalyReasons:window.__normal?[]:['毛利异常'],anomalyItemCount:window.__normal?0:1,anomalies:window.__normal?[]:anomalies,review:record,history });
window.__reviewState = data;
window.__invalidate = () => { record={...record,invalidatedAt:'2026-11-12T08:00:00Z',versionMatches:false,effective:false,revision:record.revision+1}; window.__contentRevision=(window.__contentRevision==='b'?'c':'b'); };
api.get = async path => {
 if (path === '/solution-anomaly-reviews') return {data:{items:[data()],total:1}};
 if (path === '/solutions/1/anomaly-review') return {data:data()};
 throw Error('Unexpected GET '+path);
};
api.post = async (path,payload) => {
 if (!['confirm','edit','revoke'].some(action=>path==='/solutions/1/anomaly-review/'+action)) throw Error('Unexpected POST '+path);
 window.__posts.push(payload);
 window.__postPaths.push(path);
 if (window.__fail) throw Object.assign(Error('网络暂不可用'),{response:{status:503,data:{message:'网络暂不可用'}}});
 if (window.__conflict) throw Object.assign(Error('方案已变化，请刷新后重新查看'),{response:{status:409,data:{message:'方案已变化，请刷新后重新查看'}}});
 if (window.__hold) await new Promise(resolve=>{window.__release=resolve});
 const action=path.split('/').at(-1);
 const previousReason=record?.reason || '';
 const revision=(record?.revision || 0)+1;
 if(action==='revoke') record={...record,revokedAt:'2026-10-08T09:00:00Z',effective:false,versionMatches:false,revision};
 else {
   const historical={};
   const notes={...(record?.historicalRoleNotes || {}),...(record?.roleNotes || {})};
   notes[payload.noteRole]={content:payload.reason,userId:'reviewer',userName:'测试审核员',writtenAt:'2026-10-08T09:00:00Z'};
   record={id:1,reason:Object.entries(notes).map(([role,note])=>roleLabels[role]+'：'+note.content).join('；'),roleNotes:notes,historicalRoleNotes:historical,contentRevision:payload.contentRevision,
     versionMatches:true,reviewerName:'测试审核员',reviewerUserId:'reviewer',reviewedAt:'2026-09-29T09:00:00Z',sourceService:'maijie-mall',effective:Object.keys(notes).length===4,anomalies,revision,revokedAt:null};
 }
 history.unshift({id:history.length+1,action:{edit:'edit_anomaly_review',revoke:'revoke_anomaly_review',confirm:'confirm_non_anomalous'}[action],label:{edit:'修改审核说明',revoke:'撤销审核',confirm:'确认非异常'}[action],operatorName:'测试审核员',previousReason,reason:payload.reason,createdAt:'2026-10-08T09:00:00Z',sourceService:'maijie-mall'});
 return {data:data()};
};
const router = createRouter({ history:createMemoryHistory(),routes:[
 {path:'/projects/anomaly-reviews',component:ReviewPage},
 {path:'/projects',component:{render:()=>h('div',[h(ProjectTabs),h('h1','项目列表'),h(ReviewAction,{solutionId:1,dirty:Boolean(window.__dirty)})])}},
]});
window.__navigate = path=>router.push(path);
const pinia=createPinia();
useAuthStore(pinia).user={roles:['project_manager'],permissions:['opportunity.menu','solution.anomaly.review']};
router.push(window.__start || '/projects/anomaly-reviews');
await router.isReady();
createApp({render:()=>h(RouterView)}).use(ElementPlus).use(pinia).use(router).mount('#app');
`
const server = await createServer({root, base:'/', server:{host:'127.0.0.1',port:0},plugins:[{
  name:'anomaly-review-fixture',resolveId:id=>id===fixtureId?id:null,load:id=>id===fixtureId?fixture:null,
  configureServer(vite) { vite.middlewares.use((req,res,next)=>{
    if (req.url !== '/__anomaly-review') return next()
    res.setHeader('Content-Type','text/html')
    res.end('<div id="app" style="padding:16px;height:100%;overflow:auto"></div><script type="module" src="'+fixtureId+'"></script>')
  }) },
}]})
let browser
try {
  await server.listen()
  browser=await chromium.launch({headless:true,executablePath:process.env.CHROMIUM_PATH || undefined})
  const url=`http://127.0.0.1:${server.httpServer.address().port}/__anomaly-review`
  for (const width of [1440,1024]) {
    const page=await browser.newPage({viewport:{width,height:960}})
    const errors=[]
    page.on('pageerror',e=>errors.push(e.message))
    await page.goto(url)
    await page.getByRole('heading',{name:'异常审核',exact:true}).waitFor()
    await page.getByRole('button',{name:'浏览器测试项目 V1 填写说明',exact:true}).click()
    const dialog=page.getByRole('dialog',{name:'方案异常审核',exact:true})
    await dialog.getByRole('columnheader',{name:'总数量',exact:true}).waitFor()
    await dialog.getByRole('columnheader',{name:'业务员报价单价',exact:true}).waitFor()
    await dialog.getByRole('columnheader',{name:'业务员报价金额',exact:true}).waitFor()
    await dialog.getByRole('cell',{name:'12.5',exact:true}).waitFor()
    await dialog.getByRole('cell',{name:'1,250.00',exact:true}).waitFor()
    assert.ok(await dialog.evaluate(node=>node.getBoundingClientRect().right <= window.innerWidth))
    if(width===1440){await page.screenshot({path:screenshotDir+'/review-amounts.png',animations:'disabled'})}
    await dialog.getByRole('button',{name:'填写财务说明',exact:true}).click()
    await dialog.getByRole('button',{name:'保存说明',exact:true}).click()
    await dialog.getByRole('alert').getByText('请填写财务异常说明').waitFor()
    assert.equal(await page.evaluate(()=>window.__posts.length),0)
    const reason=dialog.getByLabel('财务异常说明',{exact:false})
    await reason.fill('已核实本版本报价合理')
    await dialog.getByRole('button',{name:'关闭',exact:true}).click()
    const discard=page.getByRole('dialog',{name:'是否放弃修改',exact:true})
    await discard.getByRole('button',{name:'继续编辑',exact:true}).click()
    await discard.waitFor({state:'hidden'})
    assert.equal(await reason.inputValue(),'已核实本版本报价合理')

    // A programmatic route transition uses the same dirty guard as sidebar tabs.
    await page.evaluate(()=>{window.__navigate('/projects')})
    await discard.getByRole('button',{name:'继续编辑',exact:true}).click()
    await discard.waitFor({state:'hidden'})
    assert.equal(await reason.inputValue(),'已核实本版本报价合理')

    await page.evaluate(()=>{window.__fail=true})
    await dialog.getByRole('button',{name:'保存说明',exact:true}).click()
    await dialog.getByRole('alert').getByText('网络暂不可用').waitFor()
    assert.equal(await reason.inputValue(),'已核实本版本报价合理')
    await page.evaluate(()=>{window.__fail=false;window.__hold=true})
    await dialog.getByRole('button',{name:'保存说明',exact:true}).click()
    await page.waitForFunction(()=>Boolean(window.__release))
    assert.equal(await dialog.getByRole('button',{name:'保存说明',exact:true}).isDisabled(),true)
    assert.equal(await dialog.getByRole('button',{name:'关闭',exact:true}).isDisabled(),true)
    await page.keyboard.press('Escape')
    assert.equal(await dialog.isVisible(),true)
    await page.evaluate(()=>{window.__hold=false;window.__release()})
    await dialog.getByRole('heading',{name:'异常说明 · 已填写 1/4',exact:true}).waitFor()
    assert.equal(await dialog.getByRole('button',{name:'已确认非异常',exact:true}).count(),0)
    await dialog.getByRole('region',{name:'财务说明',exact:true}).getByText('已核实本版本报价合理',{exact:true}).waitFor()
    const posts=await page.evaluate(()=>window.__posts)
    assert.equal(posts.length,2)
    assert.equal(posts[0].requestKey,posts[1].requestKey)
    assert.equal(posts[1].contentRevision,'a'.repeat(64))
    assert.equal(posts[1].reviewRevision,0)
    await dialog.getByRole('button',{name:'修改财务说明',exact:true}).click()
    assert.equal(await reason.inputValue(),'已核实本版本报价合理')
    assert.equal(await dialog.getByRole('button',{name:'保存修改',exact:true}).isDisabled(),true)
    await reason.fill('财务补充：已核对价格和成本')
    await dialog.getByRole('button',{name:'取消',exact:true}).click()
    await discard.getByRole('button',{name:'继续编辑',exact:true}).click()
    await discard.waitFor({state:'hidden'})
    assert.equal(await reason.inputValue(),'财务补充：已核对价格和成本')
    await dialog.getByRole('button',{name:'保存修改',exact:true}).click()
    await dialog.getByRole('region',{name:'财务说明',exact:true}).getByText('财务补充：已核对价格和成本',{exact:true}).waitFor()
    await dialog.getByRole('region',{name:'操作历史'}).getByText('修改前：财务：已核实本版本报价合理',{exact:true}).waitFor()
    assert.equal(await page.evaluate(()=>window.__posts.at(-1).reviewRevision),1)
    await dialog.getByRole('button',{name:'撤销审核',exact:true}).click()
    const revokeReason=dialog.getByLabel('撤销原因',{exact:false})
    await revokeReason.fill('商务要求重新核实')
    await dialog.getByRole('button',{name:'确认撤销',exact:true}).click()
    const revokeConfirm=page.getByRole('dialog',{name:'确认撤销审核',exact:true})
    await revokeConfirm.getByRole('button',{name:'取消',exact:true}).click()
    await revokeConfirm.waitFor({state:'hidden'})
    assert.equal(await revokeReason.inputValue(),'商务要求重新核实')
    await dialog.getByRole('button',{name:'确认撤销',exact:true}).click()
    await revokeConfirm.getByRole('button',{name:'确认撤销',exact:true}).click()
    await revokeConfirm.waitFor({state:'hidden'})
    await dialog.getByText('已撤销',{exact:true}).waitFor()
    await dialog.getByRole('button',{name:'修改财务说明',exact:true}).click()
    await dialog.getByLabel('财务异常说明',{exact:false}).fill('销售和财务重新核实完成')
    await dialog.getByRole('button',{name:'保存修改',exact:true}).click()
    await dialog.getByRole('region',{name:'财务说明',exact:true}).getByText('销售和财务重新核实完成',{exact:true}).waitFor()
    assert.equal(await page.evaluate(()=>window.__posts.at(-1).reviewRevision),3)
    assert.equal(await dialog.getByRole('region',{name:'操作历史'}).getByRole('listitem').count(),4)
    for (const [index,label] of ['销售经理','销售主管','商务'].entries()) {
      await dialog.getByRole('button',{name:'填写'+label+'说明',exact:true}).click()
      await dialog.getByLabel(label+'异常说明',{exact:false}).fill(label+'已核实')
      await dialog.getByRole('button',{name:'保存说明',exact:true}).click()
      await dialog.getByRole('heading',{name:'异常说明 · 已填写 '+(index+2)+'/4',exact:true}).waitFor()
      assert.equal(await dialog.getByRole('button',{name:'已确认非异常',exact:true}).count(),index===2?1:0)
    }
    assert.equal(await dialog.getByRole('button',{name:'已确认非异常',exact:true}).isDisabled(),true)
    assert.equal(await dialog.getByRole('region',{name:'操作历史'}).getByRole('listitem').count(),7)
    assert.ok(await dialog.evaluate(node=>node.getBoundingClientRect().right <= window.innerWidth))
    if(width===1440){await page.screenshot({path:screenshotDir+'/review-dialog.png',animations:'disabled'})}
    await dialog.getByRole('button',{name:'关闭',exact:true}).click()
    await dialog.waitFor({state:'hidden'})
    await page.getByRole('button',{name:'浏览器测试项目 V1 查看说明',exact:true}).waitFor()
    const overflow=await page.evaluate(()=>document.documentElement.scrollWidth>window.innerWidth)
    assert.equal(overflow,false)
    if(width===1440){await page.screenshot({path:screenshotDir+'/review-page.png',fullPage:true,animations:'disabled'})}

    // The saved review stays editable with a working draft, including when
    // the current pricing rules no longer flag the unchanged saved version.
    const savedNotes=await page.evaluate(()=>window.__reviewState().review.roleNotes)
    const postsBefore=await page.evaluate(()=>window.__posts.length)
    await page.evaluate(()=>{window.__dirty=true;window.__normal=true;window.__financeOnly=true;return window.__navigate('/projects')})
    const reviewAction=page.getByTitle('查看或修改已保存版本的异常说明，无需新建版本').getByRole('button',{name:'异常审核',exact:true})
    assert.equal(await reviewAction.isEnabled(),true)
    await reviewAction.click()
    await dialog.getByText('当前存在方案工作草稿。本次审核对应已保存的 V1，草稿内容不参与审核。',{exact:true}).waitFor()
    await dialog.getByText('当前版本没有检测到异常产品',{exact:true}).waitFor()
    for (const label of ['销售经理','销售主管','商务']) {
      assert.equal(await dialog.getByRole('button',{name:'修改'+label+'说明',exact:true}).count(),0)
    }
    await dialog.getByRole('button',{name:'修改财务说明',exact:true}).click()
    await dialog.getByLabel('财务异常说明',{exact:false}).fill('财务修订：直接保存当前版本')
    if(width===1440){
      await page.locator('.el-message').last().waitFor({state:'hidden'})
      await dialog.locator('.el-dialog__body').evaluate(node=>{node.scrollTop=0})
      await page.screenshot({path:screenshotDir+'/edit-with-working-draft.png',animations:'disabled'})
    }
    await dialog.getByRole('button',{name:'保存修改',exact:true}).click()
    await dialog.getByRole('region',{name:'财务说明',exact:true}).getByText('财务修订：直接保存当前版本',{exact:true}).waitFor()
    const savedState=await page.evaluate(()=>window.__reviewState())
    assert.equal(savedState.versionNo,1)
    assert.equal(savedState.status,'confirmed_normal')
    for (const role of ['sales_manager','sales_supervisor','business']) {
      assert.deepEqual(savedState.review.roleNotes[role],savedNotes[role])
    }
    assert.equal(await page.evaluate(()=>window.__posts.length),postsBefore+1)
    assert.equal(await page.evaluate(()=>window.__postPaths.at(-1)),'/solutions/1/anomaly-review/edit')
    assert.equal(await page.evaluate(()=>window.__dirty),true)
    await dialog.getByRole('button',{name:'关闭',exact:true}).click()
    await dialog.waitFor({state:'hidden'})
    await reviewAction.click()
    await dialog.getByRole('region',{name:'财务说明',exact:true}).getByText('财务修订：直接保存当前版本',{exact:true}).waitFor()
    await dialog.getByRole('button',{name:'修改财务说明',exact:true}).click()
    assert.equal(await dialog.getByLabel('财务异常说明',{exact:false}).inputValue(),'财务修订：直接保存当前版本')
    assert.deepEqual(errors,[])
    await page.close()
  }
  // Regression for the reported incident: finance -> price change -> business.
  // Explanations survive invalidation, subsequent roles, and repeated edits.
  for (const width of [1440,1024]) {
    const page=await browser.newPage({viewport:{width,height:960}})
    await page.addInitScript(()=>{window.__start='/projects'})
    const errors=[]
    page.on('pageerror',e=>errors.push(e.message))
    await page.goto(url)
    const action=page.getByTitle('查看或修改已保存版本的异常说明，无需新建版本').getByRole('button',{name:'异常审核',exact:true})
    const dialog=page.getByRole('dialog',{name:'方案异常审核',exact:true})
    const region=role=>dialog.getByRole('region',{name:role+'说明',exact:true})
    const close=async()=>{await dialog.getByRole('button',{name:'关闭',exact:true}).click();await dialog.waitFor({state:'hidden'})}
    await action.click()
    await dialog.getByRole('button',{name:'填写财务说明',exact:true}).click()
    await dialog.getByLabel('财务异常说明',{exact:false}).fill('财务原始正文，跨审核状态保留\n保留第二行')
    await dialog.getByRole('button',{name:'保存说明',exact:true}).click()
    await dialog.getByRole('heading',{name:'异常说明 · 已填写 1/4',exact:true}).waitFor()
    const original=await page.evaluate(()=>window.__reviewState().review.roleNotes.finance)
    const metadata=await region('财务').locator('.review-hint').last().textContent()
    await close()
    await page.evaluate(()=>window.__invalidate())
    await action.click()
    await dialog.getByRole('heading',{name:'异常说明 · 已填写 1/4',exact:true}).waitFor()
    await region('财务').getByText(original.content,{exact:true}).waitFor()
    await region('财务').getByText('已填写',{exact:true}).waitFor()
    assert.equal(await region('财务').locator('.review-hint').last().textContent(),metadata)
    assert.equal(await dialog.getByRole('button',{name:/重新确认.*说明/}).count(),0)
    await dialog.getByRole('button',{name:'填写商务说明',exact:true}).click()
    await dialog.getByLabel('商务异常说明',{exact:false}).fill('商务新报价说明')
    await dialog.getByRole('button',{name:'保存说明',exact:true}).click()
    await dialog.getByRole('heading',{name:'异常说明 · 已填写 2/4',exact:true}).waitFor()
    await region('财务').getByText(original.content,{exact:true}).waitFor()
    assert.equal(await region('财务').locator('.review-hint').last().textContent(),metadata)
    assert.deepEqual(await page.evaluate(()=>window.__reviewState().review.roleNotes.finance),original)
    await page.screenshot({path:screenshotDir+'/independent-after-business-'+width+'.png',animations:'disabled'})
    await close()
    await action.click()
    await region('财务').getByText(original.content,{exact:true}).waitFor()
    const business=await page.evaluate(()=>window.__reviewState().review.roleNotes.business)
    // A further scheme change and business edit still touch only business.
    await close()
    await page.evaluate(()=>window.__invalidate())
    await action.click()
    await dialog.getByRole('heading',{name:'异常说明 · 已填写 2/4',exact:true}).waitFor()
    await dialog.getByRole('button',{name:'修改商务说明',exact:true}).click()
    assert.equal(await dialog.getByLabel('商务异常说明',{exact:false}).inputValue(),business.content)
    await dialog.getByLabel('商务异常说明',{exact:false}).fill('商务再次补充，不影响财务')
    await dialog.getByRole('button',{name:'保存修改',exact:true}).click()
    await dialog.getByRole('heading',{name:'异常说明 · 已填写 2/4',exact:true}).waitFor()
    assert.deepEqual(await page.evaluate(()=>window.__reviewState().review.roleNotes.finance),original)
    for(const [index,role] of ['销售经理','销售主管'].entries()) {
      await dialog.getByRole('button',{name:'填写'+role+'说明',exact:true}).click()
      await dialog.getByLabel(role+'异常说明',{exact:false}).fill(role+'独立说明')
      await dialog.getByRole('button',{name:'保存说明',exact:true}).click()
      await dialog.getByRole('heading',{name:'异常说明 · 已填写 '+(index+3)+'/4',exact:true}).waitFor()
    }
    await dialog.getByRole('button',{name:'已确认非异常',exact:true}).waitFor()
    assert.deepEqual(await page.evaluate(()=>window.__reviewState().review.roleNotes.finance),original)
    assert.deepEqual(errors,[])
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth),false)
    await close()
    // Old production API must not silently run the previous destructive path.
    await page.evaluate(()=>{window.__invalidate();window.__legacy=true})
    await action.click()
    await dialog.getByText('当前仅可查看说明，请待功能发布后再编辑。',{exact:true}).waitFor()
    await region('财务').getByText(original.content,{exact:true}).waitFor()
    assert.equal(await dialog.getByRole('button',{name:/^(填写|修改).*说明$/}).count(),0)
    await page.close()
  }
  const conflict=await browser.newPage({viewport:{width:1440,height:960}})
  await conflict.goto(url)
  await conflict.getByRole('button',{name:'浏览器测试项目 V1 填写说明',exact:true}).click()
  const dialog=conflict.getByRole('dialog',{name:'方案异常审核',exact:true})
  await dialog.getByRole('button',{name:'填写财务说明',exact:true}).click()
  await dialog.getByLabel('财务异常说明',{exact:false}).fill('原因草稿')
  await conflict.evaluate(()=>{window.__conflict=true})
  await dialog.getByRole('button',{name:'保存说明',exact:true}).click()
  await dialog.getByRole('alert').getByText('方案已变化，请刷新后重新查看').waitFor()
  assert.equal(await dialog.getByRole('button',{name:'保存说明',exact:true}).count(),0)
  assert.equal(await dialog.getByLabel('财务异常说明',{exact:false}).inputValue(),'原因草稿')
  await dialog.getByRole('button',{name:'关闭',exact:true}).click()
  await conflict.getByRole('button',{name:'确认放弃',exact:true}).click()
  await dialog.waitFor({state:'hidden'})
  await conflict.close()
  const phone=await browser.newPage({viewport:{width:390,height:844}})
  await phone.addInitScript(()=>{window.__start='/projects'})
  await phone.goto(url)
  await phone.getByRole('heading',{name:'项目列表'}).waitFor()
  assert.equal(await phone.getByRole('button',{name:'异常审核',exact:true}).count(),0)
  await phone.close()
  console.log('方案异常审核：失效后各岗位正文/作者/时间与完成数保留、商务填写或修改不影响财务、多轮失效无需重新确认、旧 API 写保护、工作草稿下直接修改当前版本、无系统异常时修改已有说明、保留其他岗位、权限隔离、四栏填写、撤销、历史、离开保护、失败重试、提交保护、版本冲突及手机入口隔离通过。')
} finally { await browser?.close();await server.close() }
