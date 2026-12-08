import assert from 'node:assert/strict'
import { fileURLToPath } from 'node:url'
import { mkdtemp, mkdir, rm } from 'node:fs/promises'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { createServer } from 'vite'

const { chromium } = await import(process.env.PLAYWRIGHT_MODULE || 'playwright')
const root = fileURLToPath(new URL('../', import.meta.url))
const fixtureId = '/__manual-fees.js'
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
const draftKey = window.__viewer ? 'peer-fee-draft' : 'fee-draft';
const row = {id:1,lineage_key:'aa111111-1111-4111-8111-111111111111',product_id:1,quantity:3,
 product_name:'费用测试产品',a1_unit_price:10,cost_price:10,unit_price:100,dealer_unit_price:100,
 actual_factory_unit_price:100,bid_unit_price:100,discount:1,dealer_margin_rate:0,budget_audit_margin_rate:0,
 classroom_type:'教室一',snapshot_json:{name:'费用测试产品',brand:'迈杰',unit:'台',installation_fee:1000,
 classroom_category:{group_key:'equipment',group_name:'设备',child_key:'display',child_name:'显示设备'}}};
window.__requests=[];
api.get=async path=>{
 if(path==='/opportunities/1')return {data:{id:1,name:'测试项目',order_type:business,owner_id:1}};
 if(path==='/opportunities/1/solution-auxiliary-fees')return {data:[{repository_id:'public-fee-repository',...JSON.parse(localStorage.getItem('public-fees') || '{"auxiliary_fees":{},"revision":0}')}]};
 if(path==='/solutions/1')return {data:{id:1,name:'费用测试方案',version_no:window.__viewer?1:0,review_status:window.__viewer?'approved':'draft',
  opportunity_order_type:business,created_by_id:1,opportunity_id:1,discount:1,quote_units:[],
  auxiliary_fees:window.__legacy?{distanceKm:10,freightUnitPrice:2,items:[{key:'freight',responsibility:'solution'}]}:{},
  classroom_configs:{'教室一':{count:3}},items:[structuredClone(row)]}};
 if(path.endsWith('/working-draft'))return {data:JSON.parse(localStorage.getItem(draftKey) || 'null')};
 if(path.endsWith('/auxiliary-fees'))return {data:JSON.parse(localStorage.getItem('public-fees') || '{"auxiliary_fees":{},"revision":0}')};
 return {data:[]};
};
api.put=async(path,payload)=>{
 window.__requests.push({path,payload:structuredClone(payload)});
 if(path.endsWith('/auxiliary-fees')){
   if(window.__feeNetworkError){window.__feeNetworkError=false;throw new Error('网络连接失败')}
   const previous=JSON.parse(localStorage.getItem('public-fees') || '{"revision":0}');
   if(payload.revision!==previous.revision)throw {response:{status:409,data:{code:'AUXILIARY_FEES_CONFLICT'}}};
   if(window.__feeDelay)await new Promise(resolve=>setTimeout(resolve,150));
   const data={auxiliary_fees:structuredClone(payload.auxiliary_fees),revision:payload.revision+1};
   localStorage.setItem('public-fees',JSON.stringify(data));return {data};
 }
 localStorage.setItem(draftKey,JSON.stringify({payload}));return {data:{}};
};
api.post=async(path,payload)=>{window.__requests.push({path,payload:JSON.parse(JSON.stringify(payload))});return {data:{id:1,version_no:1}};};
const router=createRouter({history:createMemoryHistory(),routes:[{path:'/opportunity/:opportunityId/solution/:solutionId?',component:SolutionDetail}]});
const pinia=createPinia();
useAuthStore(pinia).user={id:window.__viewer?2:1,roles:window.__viewer||window.__admin===false?[]:['admin'],permissions:window.__viewer?['solution.view']:['solution.edit','solution.export']};
await router.push(window.__emptyWorkspace?'/opportunity/1/solution':'/opportunity/1/solution/1');await router.isReady();
const app=createApp(SolutionDetail).use(ElementPlus).use(pinia).use(router);
app.mount('#app');window.__state=app._instance.setupState;
`
const testCache = await mkdtemp(join(tmpdir(), 'mall-fee-browser-'))
const server = await createServer({root,cacheDir:testCache,base:'/',server:{host:'127.0.0.1',port:0,hmr:false,watch:null},plugins:[{
  name:'manual-fees-fixture',resolveId:id=>id===fixtureId?id:null,load:id=>id===fixtureId?fixture:null,
  configureServer(vite){vite.middlewares.use((req,res,next)=>{
    if(req.url!=='/__manual-fees')return next()
    res.setHeader('Content-Type','text/html')
    res.end('<div id="app" style="padding:16px;min-height:100vh"></div><script type="module" src="'+fixtureId+'"></script>')
  })},
}]})
let browser
try {
  await server.listen()
  browser=await chromium.launch({headless:true,executablePath:process.env.CHROMIUM_PATH || undefined})
  const url=`http://127.0.0.1:${server.httpServer.address().port}/__manual-fees`
  for(const business of ['产品销售','项目销售']) for(const width of [1440,1024]){
    const page=await browser.newPage({viewport:{width,height:width===1024?768:960}})
    await page.addInitScript(value=>{window.__business=value},business)
    const errors=[]
    page.on('pageerror',error=>errors.push(error.message))
    page.on('console',message=>{if(message.type()==='error')console.log(message.text())})
    await page.goto(url)
    try { await page.waitForFunction(()=>window.__state?.draftReady) }
    catch(error){
      console.log({errors,state:await page.evaluate(()=>({mounted:Boolean(window.__state),text:document.body.innerText}))})
      await page.screenshot({path:'/tmp/mall-manual-fees-failure.png'})
      throw error
    }
    const panel=page.getByRole('region',{name:'辅助费用',exact:true})
    const productCosts=()=>page.evaluate(()=>window.__state.items.filter(row=>row.product_id===1).map(row=>({
      auxiliary:window.__state.productAuxiliaryFeeUnit(row),
      cost:window.__state.productCostSubtotalUnit(row),
      margin:window.__state.productSalesMarginRate(row),
    })))
    const originalProductCosts=await productCosts()
    const initialDirty=await page.evaluate(()=>window.__state.hasDirty)
    assert.deepEqual(originalProductCosts,[{auxiliary:0,cost:10,margin:90}])
    await panel.getByRole('button',{name:'添加费用',exact:true}).click()
    const firstAmount=panel.getByRole('spinbutton',{name:'第1项费用金额',exact:true})
    await firstAmount.fill('60.1');await firstAmount.press('Tab')
    await panel.getByRole('button',{name:'添加费用',exact:true}).click()
    const originalNameBox=await panel.locator('.auxiliary-fees-name').nth(1).boundingBox()
    await panel.getByRole('combobox',{name:'第2项费用名称',exact:true}).focus()
    await page.keyboard.press('ArrowDown')
    await page.getByRole('option',{name:'其它',exact:true}).click()
    await panel.getByText('请填写费用名称',{exact:true}).waitFor()
    const customName=panel.getByRole('textbox',{name:'第2项自定义费用名称',exact:true})
    assert.equal(await customName.evaluate(input=>input===document.activeElement),true)
    await customName.fill('保险费')
    const customNameBox=await panel.locator('.auxiliary-fees-name').nth(1).boundingBox()
    assert.equal(customNameBox.x,originalNameBox.x)
    assert.equal(customNameBox.width,originalNameBox.width)
    assert.equal(await panel.getByRole('combobox',{name:'第2项费用名称',exact:true}).count(),0)
    await panel.getByRole('button',{name:'选择第2项费用类型',exact:true}).click()
    await page.getByRole('menuitem',{name:'其它',exact:true}).click()
    assert.equal(await customName.inputValue(),'保险费')
    const secondAmount=panel.getByRole('spinbutton',{name:'第2项费用金额',exact:true})
    await secondAmount.fill('40.2');await secondAmount.press('Tab')
    await panel.getByText('¥100.30',{exact:true}).first().waitFor()
    const totals=await page.evaluate(()=>({fee:window.__state.auxiliarySolutionTotal,cost:window.__state.a1QuoteTotal,dirty:window.__state.hasDirty}))
    const expectedCost=business==='产品销售'?130.3:190.3
    assert.deepEqual(totals,{fee:100.3,cost:expectedCost,dirty:initialDirty})
    const plan=await page.evaluate(()=>window.__state.planPricingGroups.find(group=>group.key==='salesperson').metrics)
    const actual=business==='产品销售'?300:900
    assert.equal(plan.find(metric=>metric.key==='costAmount').value,business==='产品销售'?30:90)
    assert.equal(plan.find(metric=>metric.key==='auxiliaryAmount').value,100.3)
    assert.equal(plan.find(metric=>metric.key==='profit').value,actual-expectedCost)
    assert.equal(plan.find(metric=>metric.key==='margin').value,(actual-expectedCost)/actual*100)
    if(business==='项目销售'){
      const overview=page.getByRole('table',{name:'全部教室报价汇总',exact:true})
      const targetFee=overview.getByRole('spinbutton',{name:'目标辅助费用',exact:true})
      assert.equal(await targetFee.inputValue(),'')
      assert.equal(await page.evaluate(()=>window.__state.targetMetricValue('salesperson','costAmount')),0)
      assert.equal(await page.evaluate(()=>window.__state.targetMetricValue('salesperson','auxiliaryAmount')),0)
      const headers=overview.locator('.classroom-overview-metric-header > .classroom-room-group').first()
      const labels=await headers.locator('.classroom-metric-header-label').allTextContents()
      assert.equal(labels.indexOf('辅助费用'),labels.indexOf('成本金额')+1)
      const costIndex=labels.indexOf('成本金额')
      const feeIndex=labels.indexOf('辅助费用')
      const totalCells=overview.locator('.classroom-overview-total-row > .classroom-room-group').first().locator('.classroom-room-metric')
      assert.equal(await totalCells.nth(costIndex).innerText(),'¥90.00')
      assert.equal(await totalCells.nth(feeIndex).innerText(),'¥100.30')
      const roomCells=overview.locator('.classroom-overview-room-row > .classroom-room-group').first().locator('.classroom-room-metric')
      assert.equal(await roomCells.nth(costIndex).innerText(),'¥90.00')
      assert.equal(await roomCells.nth(feeIndex).innerText(),'—')
      await page.evaluate(()=>{window.__state.bidPriceInput=1000;window.__state.quoteTargets.salesperson.margin=20;window.__state.quoteTargets.dealer.margin=10})
      await targetFee.fill('40');await targetFee.press('Tab')
      const readTarget=()=>page.evaluate(()=>({cost:window.__state.targetMetricValue('salesperson','costAmount'),fee:window.__state.targetMetricValue('salesperson','auxiliaryAmount'),profit:window.__state.targetMetricValue('salesperson','profit'),amount:window.__state.targetMetricValue('salesperson','shipmentAmount')}))
      const target=await readTarget()
      assert.deepEqual(target,{cost:680,fee:40,profit:180,amount:900})
      assert.equal(target.cost+target.fee+target.profit,target.amount)
      assert.equal(await page.evaluate(()=>window.__state.a1QuoteTotal),190.3)
      await firstAmount.fill('11111');await firstAmount.press('Tab')
      assert.deepEqual(await readTarget(),target)
      assert.equal(await page.evaluate(()=>window.__state.auxiliarySolutionTotal),11151.2)
      await firstAmount.fill('60.1');await firstAmount.press('Tab')
      await targetFee.fill('0');await targetFee.press('Tab')
      assert.deepEqual(await readTarget(),{cost:720,fee:0,profit:180,amount:900})
      await targetFee.fill('');await targetFee.press('Tab')
      assert.equal(await targetFee.inputValue(),'')
      assert.deepEqual(await readTarget(),{cost:720,fee:0,profit:180,amount:900})
      await targetFee.fill('40');await targetFee.press('Tab')
      const groupWidths=await overview.locator('.classroom-overview-row > .classroom-room-group:nth-child(2)').evaluateAll(groups=>groups.map(group=>getComputedStyle(group).gridTemplateColumns.split(' ').length))
      assert.deepEqual(groupWidths,Array(groupWidths.length).fill(labels.length))
      if(width===1440){
        await mkdir('/tmp/mall-manual-fees',{recursive:true})
        await overview.screenshot({path:'/tmp/mall-manual-fees/project-separate-costs.png',animations:'disabled'})
      }
    }
    assert.deepEqual(await productCosts(),originalProductCosts)
    await panel.getByRole('button',{name:'选择第2项费用类型',exact:true}).click()
    await page.getByRole('menuitem',{name:'卸货费',exact:true}).click()
    assert.equal(await customName.count(),0)
    assert.equal(await page.evaluate(()=>window.__state.auxiliarySolutionTotal),100.3)
    await panel.getByRole('combobox',{name:'第2项费用名称',exact:true}).focus()
    await page.keyboard.press('ArrowDown')
    await page.getByRole('option',{name:'其它',exact:true}).click()
    await customName.fill('保险费')
    await page.evaluate(()=>{window.__state.items[0].quantity=10;window.__state.markDirtyItem(window.__state.items[0])})
    assert.equal(await page.evaluate(()=>window.__state.auxiliarySolutionTotal),100.3)
    assert.deepEqual(await productCosts(),originalProductCosts)
    await page.evaluate(()=>window.__state.persistWorkingDraft())
    await page.evaluate(()=>window.__state.publicFees.flush())
    const draft=await page.evaluate(()=>window.__requests.filter(request=>request.path.endsWith('/working-draft')).at(-1).payload)
    assert.equal('auxiliaryFees' in draft,false)
    if(business==='项目销售')assert.equal(draft.quoteTargets.salesperson.auxiliary_amount,40)
    const savedFees=await page.evaluate(()=>JSON.parse(localStorage.getItem('public-fees')).auxiliary_fees)
    assert.equal(savedFees.mode,'manual')
    assert.equal(savedFees.items[1].name,'保险费')
    assert.equal(savedFees.items[1].amount,40.2)
    await page.getByText('产品汇总',{exact:true}).click()
    const readonly=page.getByRole('region',{name:'辅助费用',exact:true})
    assert.equal(await readonly.getByRole('button',{name:'添加费用'}).count(),0)
    await readonly.getByRole('button',{name:/辅助费用/}).click()
    await readonly.getByText('保险费',{exact:true}).waitFor()
    await page.getByText('方案详情',{exact:true}).click()
    await page.reload()
    await page.waitForFunction(()=>window.__state?.draftReady && window.__state.auxiliarySolutionTotal===100.3)
    if(business==='项目销售'){
      assert.equal(await page.getByRole('spinbutton',{name:'目标辅助费用',exact:true}).inputValue(),'40.00')
      assert.equal(await page.evaluate(()=>window.__state.targetMetricValue('salesperson','costAmount')),680)
    }
    assert.deepEqual(await productCosts(),originalProductCosts)
    await panel.getByRole('button',{name:/辅助费用/}).click()
    await panel.getByRole('textbox',{name:'第2项自定义费用名称',exact:true}).waitFor()
    if(width===1440){
      await mkdir('/tmp/mall-manual-fees',{recursive:true})
      await panel.screenshot({path:'/tmp/mall-manual-fees/'+business+'-fee-subform.png',animations:'disabled'})
    }
    await panel.getByRole('button',{name:'删除第2项费用',exact:true}).click()
    assert.equal(await page.evaluate(()=>window.__state.auxiliarySolutionTotal),60.1)
    await panel.getByRole('button',{name:'删除第1项费用',exact:true}).click()
    assert.equal(await page.evaluate(()=>window.__state.auxiliarySolutionTotal),0)
    if(business==='项目销售')assert.equal(await page.evaluate(()=>window.__state.targetMetricValue('salesperson','costAmount')),680)
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth>window.innerWidth),false)
    assert.deepEqual(errors,[])
    await page.close()
  }
  const page=await browser.newPage({viewport:{width:1024,height:768}})
  await page.addInitScript(()=>{window.__business='项目销售';window.__admin=false})
  await page.goto(url)
  await page.waitForFunction(()=>window.__state?.draftReady)
  const ordinaryHeaders=await page.locator('.classroom-overview-metric-header > .classroom-room-group').first().locator('.classroom-metric-header-label').allTextContents()
  assert.equal(ordinaryHeaders.includes('A0金额'),false)
  assert.equal(ordinaryHeaders.includes('辅助费用'),true)
  assert.equal(ordinaryHeaders.length,8)
  const panel=page.getByRole('region',{name:'辅助费用',exact:true})
  await panel.getByRole('button',{name:'添加费用',exact:true}).click()
  await panel.getByRole('spinbutton',{name:'第1项费用金额',exact:true}).fill('25')
  await panel.getByRole('spinbutton',{name:'第1项费用金额',exact:true}).press('Tab')
  await page.evaluate(()=>window.__state.publicFees.flush())
  assert.equal(await page.evaluate(()=>window.__requests.some(request=>request.path.endsWith('/versions'))),false)
  await page.evaluate(()=>window.__state.markDirty('remark'))
  await page.getByRole('spinbutton',{name:'目标辅助费用',exact:true}).fill('12.34')
  await page.getByRole('spinbutton',{name:'目标辅助费用',exact:true}).press('Tab')
  await page.evaluate(()=>{void window.__state.saveAll()})
  const versionDialog=page.getByRole('dialog',{name:'保存新版本',exact:true})
  await versionDialog.getByRole('textbox').fill('项目辅助费用')
  await versionDialog.getByRole('button',{name:'生成版本',exact:true}).click()
  try { await page.waitForFunction(()=>window.__requests.some(request=>request.path.endsWith('/versions'))) }
  catch(error){
    console.log(await page.evaluate(()=>({requests:window.__requests,text:document.body.innerText,saving:window.__state.saving})))
    throw error
  }
  const version=await page.evaluate(()=>window.__requests.find(request=>request.path.endsWith('/versions')).payload)
  assert.equal(version.auxiliary_fees.mode,'manual')
  assert.equal(version.auxiliary_fees.items[0].amount,25)
  assert.equal(version.quote_targets.salesperson.auxiliary_amount,12.34)
  await page.close()
  const collaborationContext=await browser.newContext({viewport:{width:1440,height:960}})
  const owner=await collaborationContext.newPage()
  const ownerErrors=[]
  owner.on('pageerror',error=>ownerErrors.push(error.message))
  await owner.goto(url)
  try { await owner.waitForFunction(()=>window.__state?.draftReady) }
  catch(error){
    console.log({errors:ownerErrors,state:await owner.evaluate(()=>({mounted:Boolean(window.__state),text:document.body.innerText,requests:window.__requests}))})
    throw error
  }
  const ownerPanel=owner.getByRole('region',{name:'辅助费用',exact:true})
  await owner.evaluate(()=>{
    window.__state.items[0].snapshot_json.import_unmatched=true;
    window.__state.items[0].quantity=99;
    window.__state.markDirtyItem(window.__state.items[0]);
  })
  await ownerPanel.getByRole('button',{name:'添加费用',exact:true}).click()
  const amount=ownerPanel.getByRole('spinbutton',{name:'第1项费用金额',exact:true})
  await amount.fill('75');await amount.press('Tab')
  await owner.waitForFunction(()=>window.__state.publicFeeState==='saved' && JSON.parse(localStorage.getItem('public-fees')||'null')?.auxiliary_fees.items[0].amount===75)
  assert.equal(await owner.evaluate(()=>window.__requests.some(request=>request.path.endsWith('/versions'))),false)
  await owner.evaluate(()=>window.__state.persistWorkingDraft())
  const peer=await owner.context().newPage()
  await peer.addInitScript(()=>{window.__viewer=true})
  await peer.goto(url)
  await peer.waitForFunction(()=>window.__state?.draftReady && window.__state.auxiliarySolutionTotal===75)
  assert.equal(await peer.evaluate(()=>window.__state.items[0].quantity),3)
  assert.equal(await peer.getByRole('button',{name:'添加费用',exact:true}).count(),0)
  await owner.evaluate(()=>{
    const draft=JSON.parse(localStorage.getItem('fee-draft'));
    draft.payload.auxiliaryFees={mode:'manual',items:[{key:'freight',amount:999}]};
    localStorage.setItem('fee-draft',JSON.stringify(draft));
  })
  await owner.reload()
  await owner.waitForFunction(()=>window.__state?.draftReady && window.__state.auxiliarySolutionTotal===75)
  await ownerPanel.getByRole('button',{name:/辅助费用/}).click()
  await amount.fill('80');await amount.press('Tab')
  await owner.waitForFunction(()=>window.__state.publicFeeState==='saved' && window.__state.publicFees.revision.value===2)
  await peer.evaluate(()=>window.__state.publicFees.refresh())
  assert.equal(await peer.evaluate(()=>window.__state.auxiliarySolutionTotal),80)
  // Another editor wins; the stale page keeps its input and requires reload.
  await owner.evaluate(()=>{
    const fees=JSON.parse(localStorage.getItem('public-fees'));
    fees.auxiliary_fees.items[0].amount=100;fees.revision++;
    localStorage.setItem('public-fees',JSON.stringify(fees));
  })
  await amount.fill('90');await amount.press('Tab')
  await ownerPanel.getByRole('button',{name:'重新读取',exact:true}).waitFor()
  assert.equal(await amount.inputValue(),'90.00')
  assert.equal(await owner.evaluate(()=>JSON.parse(localStorage.getItem('public-fees')).auxiliary_fees.items[0].amount),100)
  await ownerPanel.getByRole('button',{name:'重新读取',exact:true}).click()
  await owner.getByRole('dialog',{name:'读取公共辅助费用',exact:true}).getByRole('button',{name:'重新读取',exact:true}).click()
  await owner.waitForFunction(()=>window.__state.auxiliarySolutionTotal===100)
  await owner.evaluate(()=>{window.__feeNetworkError=true})
  await amount.fill('110');await amount.press('Tab')
  await ownerPanel.getByRole('button',{name:'重试保存',exact:true}).waitFor()
  assert.equal(await owner.evaluate(()=>JSON.parse(localStorage.getItem('public-fees')).auxiliary_fees.items[0].amount),100)
  await ownerPanel.getByRole('button',{name:'重试保存',exact:true}).click()
  await owner.waitForFunction(()=>window.__state.publicFeeState==='saved' && JSON.parse(localStorage.getItem('public-fees')).auxiliary_fees.items[0].amount===110)
  // An edit during a request is queued and saved with the returned revision.
  await owner.evaluate(()=>{window.__feeDelay=true})
  await amount.fill('120');await amount.press('Tab')
  const savingFees=owner.evaluate(()=>window.__state.publicFees.flush())
  await owner.waitForFunction(()=>window.__state.publicFeeState==='saving')
  await amount.fill('130');await amount.press('Tab')
  await savingFees
  assert.equal(await owner.evaluate(()=>JSON.parse(localStorage.getItem('public-fees')).auxiliary_fees.items[0].amount),130)
  const emptyWorkspace=await owner.context().newPage()
  await emptyWorkspace.addInitScript(()=>{window.__viewer=true;window.__emptyWorkspace=true})
  await emptyWorkspace.goto(url)
  await emptyWorkspace.getByText('尚未创建方案',{exact:true}).waitFor()
  const publicOnlyPanel=emptyWorkspace.getByRole('region',{name:'辅助费用',exact:true})
  await publicOnlyPanel.getByText('¥130.00',{exact:true}).first().waitFor()
  assert.equal(await emptyWorkspace.getByText('费用测试产品',{exact:true}).count(),0)
  assert.equal(await publicOnlyPanel.getByRole('button',{name:'添加费用',exact:true}).count(),0)
  await emptyWorkspace.close()
  await peer.close();await owner.close();await collaborationContext.close()
  const mobile=await browser.newPage({viewport:{width:390,height:844}})
  await mobile.addInitScript(()=>{window.__business='项目销售'})
  await mobile.goto(url)
  await mobile.waitForFunction(()=>window.__state?.draftReady)
  assert.equal(await mobile.evaluate(()=>window.__state.isDesktopPriceView),false)
  const mobileHeaders=await mobile.locator('.classroom-overview-metric-header > .classroom-room-group').first().locator('.classroom-metric-header-label').allTextContents()
  assert.equal(mobileHeaders.length,7)
  assert.equal(mobileHeaders.includes('辅助费用'),false)
  assert.equal(await mobile.getByRole('region',{name:'辅助费用',exact:true}).count(),0)
  await mobile.close()
  console.log('辅助费用子表单：产品/项目销售、独立公共自动保存、私人草稿不含费用、两种桌面尺寸、成本/费用分列、目标合计、数量变更、恢复、只读汇总、项目版本保存和手机端原布局通过。')
} finally {
  await browser?.close();await server.close();await rm(testCache,{recursive:true,force:true})
}
