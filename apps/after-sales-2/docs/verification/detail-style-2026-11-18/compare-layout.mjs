import assert from 'node:assert/strict';
import {createRequire} from 'node:module';
import {mkdir,readFile} from 'node:fs/promises';
import {fileURLToPath} from 'node:url';
import path from 'node:path';
import test from 'node:test';
const require=createRequire(new URL('../../../frontend/package.json',import.meta.url));
const {createServer:httpServer}=await import('node:http');
const {stat}=await import('node:fs/promises');
async function createServer(){
 const http=httpServer(async(req,res)=>{try{
  const url=new URL(req.url,'http://localhost');
  const relative=url.pathname.replace(/^\/after-sales-2\//,'');
  let file=path.resolve(process.env.AS2_COMPARE_DIST,relative);
  if(!file.startsWith(path.resolve(process.env.AS2_COMPARE_DIST)+'/'))file=path.join(process.env.AS2_COMPARE_DIST,'index.html');
  if(!path.extname(file))file=path.join(process.env.AS2_COMPARE_DIST,'index.html');
  res.setHeader('Content-Type',({'.html':'text/html','.js':'text/javascript','.css':'text/css','.png':'image/png','.svg':'image/svg+xml'})[path.extname(file)]||'application/octet-stream');
  res.end(await readFile(file));
 }catch(error){res.statusCode=404;res.end('Missing asset');}});
 return {httpServer:http,listen:()=>new Promise(resolve=>http.listen(0,'127.0.0.1',resolve)),close:()=>new Promise(resolve=>http.close(resolve))};
}
const {chromium}=createRequire(new URL('../../../../../.codex-artifacts/package.json',import.meta.url))('playwright');
const root=process.env.AS2_COMPARE_SOURCE, artifacts=process.env.AS2_COMPARE_OUTPUT;
const nodeKeys=['early-approval','early-plan','budget-match','project-filing','early-plan-result','late-approval','late-plan','device-plan','budget','device-budget','cost-control','device-cost-control','rendering','tender-plan','layout','bid-prep','construction-result','construction','project-end'];
const nodeNames=['前期立项','前期方案','预算匹配','项目申报','前期结果','后期立项','后期方案','设备方案','工程预算','设备预算','工程成本管控','设备成本管控','效果图','招标方案','平面设计','投标准备','结项结果','施工图','售前项目结束'];
const facilities=['totalArea','designArea','projectLevel','urgency','expectedBidAt','buildingName','classroomCount','spaceCount'];
const choose=async(page,name,label)=>{await page.getByRole('combobox',{name,exact:true}).click();await page.getByRole('option',{name:label,exact:true}).click();};

await test('project management screenshot alignment', {timeout:480000},async t=>{
 const server=await createServer({root,configFile:path.join(root,'vite.config.ts'),cacheDir:path.join(root,'node_modules/.vite-project-management-test'),server:{host:'127.0.0.1',port:0,hmr:false}});
 await server.listen();const browser=await chromium.launch({headless:true});await mkdir(artifacts,{recursive:true});
 const base=`http://127.0.0.1:${server.httpServer.address().port}/after-sales-2/presales-platform/`;
 async function fixture(run,settings={}){
  const context=await browser.newContext({viewport:{width:1440,height:960},acceptDownloads:true,timezoneId:'America/Los_Angeles'});
  await context.addInitScript(()=>sessionStorage.setItem('mj_program_login_session',JSON.stringify({sessionId:'project-ui',userId:'ui-admin',name:'界面测试',loginType:'scan'})));
  const page=await context.newPage(),errors=[],writes=[],requests=[];
  const project={id:1,code:'PROJECT-TEST',name:'校园智慧教室与多媒体设备建设项目（长名称测试）',customer:'测试学校',serviceType:'presales',serviceTypeLabel:'售前服务',sourceCrmId:'crm-ui',crmProjectTime:'2026-12',crmStage:'方案渗透',status:'in_progress',statusLabel:'进行中',draftVersion:'v1',ownerName:'测试销售',actualStartDate:'2026-11-01',createdAt:'2026-11-01T00:00:00Z',summary:'智慧教室、讲台与设备布局的空间方案设计。此处为模拟接口验证数据。',permissions:{canManage:true},businessData:{projectInfo:{totalArea:'0',designArea:null,buildingName:'实验教学楼',classroomCount:0,spaceCount:0,projectLevel:'常规，金额小',urgency:'非常紧急'}},projectLeads:{design:{userId:'designer',name:'测试设计'},solution:{userId:'solution',name:'测试方案'}},supportedPresalesPersonnelRoles:['design','solution','tender','commercial'],presalesPersonnelVersion:'p1',supportedPresalesProjectInfoFields:facilities,events:[],nodes:nodeKeys.map((key,i)=>({id:i+11,nodeKey:key,name:nodeNames[i],sequence:i+1,enabled:true,status:i===0?'completed':[1,2].includes(i)?'active':'pending',actualStartAt:i<3?'2026-11-01T00:00:00+08:00':null,actualEndAt:i===0?'2026-11-02T00:00:00+08:00':null,businessData:{}}))};
  const tasks=Array.from({length:26},(_,i)=>({id:i+1,code:`TASK-${i+1}`,projectId:1,projectName:project.name,title:`任务${i+1}`,description:'完成设备布局、方案与图纸校核，成果需包含修改说明。',category:'方案设计',priority:'normal',priorityLabel:'一般',urgency:'一般',status:['in_progress','in_progress','pending_review','completed','paused','cancelled','not_started'][i%7],reviewStatus:i===1?'rejected':'not_required',statusLabel:['进行中','进行中','待审核','已完成','已暂停','已取消','未开始'][i%7],assigneeUserId:'designer',assigneeName:'测试设计',reviewerUserId:'ui-admin',reviewerName:'界面测试',requiresReview:i===2,nodeId:12,actualHours:'0',revision:1,currentReviewId:i===2?31:null,plannedStartDate:'2026-11-05',plannedEndDate:'2026-11-25',createdAt:'2026-11-01T00:00:00Z',abilities:{canEdit:![2,3,5].includes(i%7),canTransition:true}}));
  const state={project,tasks,conflict:false,uploadFail:false,old:false,readonly:false,...settings};
  if(state.old){delete project.supportedPresalesProjectInfoFields;delete project.supportedPresalesPersonnelRoles;}
  if(state.readonly)project.permissions.canManage=false;
  const options={supportedFilters:['urgencyLevel'],supportedFields:['urgencyLevel'],writableFields:['urgencyLevel'],urgencyLevels:[['一般','一般'],['紧急','紧急'],['非常紧急','非常紧急']],projects:[{id:1,name:project.name}],nodes:project.nodes.map(n=>({id:n.id,title:n.name,rounds:[]})),tasks:[],priorities:[['critical','重要且紧急'],['urgent','紧急'],['normal','一般'],['low','低']],urgencies:[['一般','一般'],['紧急','紧急']],categories:[],statuses:[]};
  page.on('pageerror',e=>errors.push(e.message));
  state.resourceErrors=[];page.on('response',r=>{if(r.status()>=400)state.resourceErrors.push({status:r.status(),url:r.url()});});
  page.on('console',m=>{if(m.type()==='error')state.resourceErrors.push(m.text());});
  await page.route('**/api/**',async route=>{
   const request=route.request(),url=new URL(request.url()),p=url.pathname,q=url.searchParams;
   const payload=request.method()==='GET'?null:request.headers()['content-type']?.includes('application/json')?request.postDataJSON():{};
   requests.push(p+url.search);if(request.method()!=='GET')writes.push({path:p,method:request.method(),body:payload});
   let body={items:[]},status=200;
   if(p==='/api/auth/session/validate')body={sessionId:'project-ui',userId:'ui-admin',name:'界面测试',loginType:'scan'};
   else if(p==='/api/after-sales-2/session/')body={canManageApp:true,canManageSettings:true,appPermission:'admin'};
   else if(p==='/api/after-sales-2/projects/1'){
    if(payload?.presalesProjectInfo && state.holdSave)await state.holdSave;
    if(payload?.presalesProjectPersonnel){if(state.personnelConflict || payload.expectedPersonnelVersion!==project.presalesPersonnelVersion){status=409;body={error:'项目人员已变化，当前选择已保留'};}else{for(const [role,userId] of Object.entries(payload.presalesProjectPersonnel))project.projectLeads[role]={userId,name:{designer:'测试设计',solution:'测试方案','ui-admin':'界面测试'}[userId]||''};project.presalesPersonnelVersion+='x';body={item:project};}}else if(payload){if(state.saveFail){status=503;body={error:'模拟保存失败，填写已保留'};}else if(state.conflict || payload.expectedDraftVersion!==project.draftVersion){status=409;body={error:'项目资料已变化，填写已保留',code:'PROJECT_CONFLICT'};}else{Object.assign(project.businessData.projectInfo,payload.presalesProjectInfo);project.draftVersion+='x';project.events.push({id:project.events.length+1,title:'更新项目资料',createdAt:new Date().toISOString(),actorName:'界面测试'});body={item:project};}}
    else body={item:project};
   }
   else if(p==='/api/crm/opportunities/crm-ui')body={item:{id:'crm-ui',amount:'0',stage:'方案渗透',integrationWorkTypes:state.crmTypes || ['设备','布线','设备']}};
   else if(p==='/api/crm/opportunities/mall-amounts')body={items:[{opportunityId:'crm-ui',salespersonQuoteTotal:null,a1Total:'0'}]};
   else if(p.endsWith('/presales/project-query')){
    if(q.get('export')){await route.fulfill({contentType:'text/csv',body:'项目名称,金额\n模拟项目,0'});return;}
    const rows=Array.from({length:24},(_,i)=>({id:i+1,name:i?`模拟项目${i+1}`:project.name,customer:project.customer,natures:['布线','设备'],...(state.oldQuery?{}:{crmSalesContent:'布线+设备',crmProjectTime:'2026-12'}),crmStage:'方案渗透',latestStage:'前期方案、预算匹配',startedAt:'2026-11-01',ownerName:'测试销售',designOwners:[{name:'测试设计'}],solutionOwners:[{name:'测试方案'}],projectLevel:'常规，金额小',urgency:'非常紧急',amount:'0',taskCount:26,completedTaskCount:4,...state.queryRows?.[i]})).filter(r=>r.name.includes(q.get('nameSearch')||'') && (!q.get('nature') || r.natures.includes(q.get('nature'))) && (!q.get('crmStage') || r.crmStage===q.get('crmStage')) && (!q.get('crmSalesContent') || (q.get('crmSalesContentMatch')==='item' ? r.crmSalesContent?.split('+').includes(q.get('crmSalesContent')) : r.crmSalesContent===q.get('crmSalesContent'))));
    const mode=q.get('groupBy')||'all',pageNo=Number(q.get('page'))||1,size=Number(q.get('pageSize'))||20,items=rows.slice((pageNo-1)*size,pageNo*size),groupKey=mode+':设备';
    body={items:mode==='all'?items:[],total:rows.length,page:pageNo,pageSize:size,totalPages:Math.max(1,Math.ceil(rows.length/size)),summary:{count:rows.length,amount:'0'},groupBy:mode,groups:mode==='all'?[]:[{key:groupKey,label:state.emptyGroups?({nature:'未填写性质',stage:'未关联 CRM 阶段',sales:'未分派销售',design:'未分派设计负责人'})[mode]:'设备',items,total:rows.length,amount:'0',page:pageNo,totalPages:2}],groupTotalPages:1,groupPage:1,supportedFilters:['projectLevel','urgency',...(state.oldQuery?[]:['crmSalesContent',...(state.oldItemQuery?[]:['crmSalesContentMatch'])])],options:{...(state.oldItemQuery?{}:{crmSalesContentItems:['工程','家具','设备','布线','集成']}),crmSalesContents:['布线+设备','工程+设备'],natures:['设备','工程','布线'],nodes:[{value:'early-plan',label:'前期方案'}],crmStages:['方案渗透'],projectLevels:['常规，金额小'],urgencies:['一般','非常紧急'],taskStatuses:[]}};
    body.crmSyncing=Boolean(state.syncing);body.crmSyncError=state.syncError || '';
    if(state.pagedGroups && mode!=='all'){
     const groupPage=Number(q.get('groupPage'))||1;
     body.groups=Array.from({length:12},(_,i)=>({key:mode+':g'+i,label:'分组'+(i+1),items:rows.slice(i,i+1),total:1,amount:'0',page:1,totalPages:1})).slice((groupPage-1)*10,groupPage*10);
     body.groupTotalPages=2;body.groupTotal=12;body.groupPage=groupPage;
     if(state.flatGroups && q.get('flatGroups')==='1'){body.groups=Array.from({length:12},(_,i)=>({key:mode+':g'+i,label:'分组'+(i+1),items:rows.slice(i,i+1),total:1,amount:'0',page:1,totalPages:1}));body.groupTotalPages=1;body.groupPage=1;body.supportsFlatGroups=true;}
    }
   }
   else if(p.endsWith('/presales/tasks/options'))body=state.oldUrgency?{...options,supportedFilters:[],supportedFields:[],writableFields:[]}:options;
   else if(p.endsWith('/employees/directory'))body={items:[{userId:'designer',name:'测试设计'},{userId:'ui-admin',name:'界面测试'},{userId:'solution',name:'测试方案'}]};
   else if(p.endsWith('/presales/tasks')){
    if(payload){const row={...tasks[0],...payload,id:tasks.length+1,status:'not_started',statusLabel:'未开始'};tasks.push(row);body={item:row};status=201;}
    else{const size=Number(q.get('pageSize'))||20,pageNo=Number(q.get('page'))||1;body={items:tasks.slice((pageNo-1)*size,pageNo*size),total:tasks.length,page:pageNo,pageSize:size};}
   }
   else if(/\/presales\/tasks\/\d+\/draft$/.test(p)){state.draft??={text:'',revision:0};if(payload)state.draft={text:payload.text,revision:state.draft.revision+1};body={item:state.draft,abilities:{canWrite:true}};}
   else if(/\/presales\/tasks\/\d+\/comments$/.test(p))body={items:[{id:1,authorName:'测试设计',kind:'reply',text:'已完成初稿校核。',createdAt:'2026-11-06T00:00:00Z'}],total:1,page:1,pageSize:30,abilities:{canWrite:true}};
   else if(/\/presales\/tasks\/\d+\/reminder$/.test(p))body={recipientName:'测试设计',notificationStatus:'accepted'};
   else if(/\/presales\/tasks\/\d+$/.test(p)){const row=tasks.find(r=>r.id===Number(p.split('/').at(-1)));if(payload){if(state.taskConflict){await route.fulfill({status:409,json:{error:'任务版本已变化，填写已保留',code:'REVISION_CONFLICT'}});return;}Object.assign(row,payload,{revision:row.revision+1});if(payload.urgencyLevel)Object.assign(row,{priority:({'一般':'normal','紧急':'urgent','非常紧急':'critical'})[payload.urgencyLevel],urgency:payload.urgencyLevel});}body={item:row,workLogs:[],reviews:row.id===3?[{id:31,attempt:1,result:'pending',submittedAt:'2026-11-06T00:00:00Z',submittedName:'测试设计',reviewerName:'界面测试',snapshot:{archiveIds:[],workLogIds:[]}}]:[],collaboration:{enabled:true}};}
   else if(p.endsWith('/attachments') && request.method()==='POST'){if(state.uploadFail){status=503;body={error:'模拟附件上传失败'};}else body={item:{id:88,name:'成果.pdf'}};}
   else if(p.endsWith('/accounting')){body={item:{projectId:1,revision:0,designFee:null,grossProfit:null,owners:{},items:[],confirmations:[],abilities:{canWrite:false}}};}
   await route.fulfill({status,json:body});
  });
  try{await run({page,state,writes,requests,base});assert.deepEqual(errors,[]);}catch(error){console.error(JSON.stringify({page:await page.locator('body').innerText().catch(()=>''),errors,requests,resourceErrors:state.resourceErrors,url:page.url()}));throw error;}finally{await context.close();}
 }
 async function shot(page,name,width=1440){await page.setViewportSize({width,height:width===1440?960:768});await page.waitForLoadState('networkidle');if(name==='task-detail')await page.getByRole('heading',{name:'任务1',exact:true,level:1}).waitFor();if((name.startsWith('project-')&&!name.startsWith('project-list')) || name==='feedback-flow')await page.locator('.as-project-read-title h1').waitFor();if(name==='feedback-flow')await page.locator(".as-project-read-page[aria-busy='false']").waitFor();await page.evaluate(()=>scrollTo(0,0));assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));await page.screenshot({path:path.join(artifacts,`${name}-${width}.png`),fullPage:!['project-flow','feedback-flow','task-create'].includes(name)});}
 try {await fixture(async({page,base,writes,state})=>{
 const geometry={};
 const matrix=async(name)=>{if(process.env.AS2_CAPTURE_MATRIX==='0')return;for(const width of [1920,1440,1024])for(const zoom of [.8,1,1.25]){const cssWidth=Math.round(width/zoom);if(cssWidth<841)continue;await page.setViewportSize({width:cssWidth,height:Math.round(960/zoom)});await page.waitForLoadState('networkidle');assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));await page.screenshot({path:path.join(artifacts,`${name}-${width}-zoom-${zoom}.png`),fullPage:true});}await page.setViewportSize({width:1440,height:960});await page.waitForLoadState('networkidle');};
 await page.goto(base+'?tab=projects');await page.getByRole('region',{name:'项目列表',exact:true}).waitFor();
 const picker=page.getByRole('combobox',{name:'项目类型',exact:true});await picker.click();assert.equal(await picker.getAttribute('aria-expanded'),'true');await picker.click();assert.equal(await picker.getAttribute('aria-expanded'),'false');
 await page.screenshot({path:path.join(artifacts,'projects.png'),fullPage:true});
 await page.locator('.as-presales-query-table tbody tr').first().getByRole('button').first().click();await page.locator('.as-project-read-title h1').waitFor();
 const flow=page.getByRole('region',{name:'并行售前流程图，可横向滚动',exact:true});await flow.waitFor();
 geometry.flow=await flow.locator('.as-real-flow-canvas').evaluate(el=>({width:el.clientWidth,height:el.clientHeight,nodes:[...el.querySelectorAll('[data-node-key]')].map(n=>({key:n.dataset.nodeKey,x:n.offsetLeft,y:n.offsetTop,width:n.offsetWidth,height:n.offsetHeight}))}));
 geometry.detailOrder=await page.locator('.as-project-read-page').evaluate(el=>[...el.children].map(n=>({tag:n.tagName,class:n.className})).filter(n=>!n.class.includes('loading')));
 if(process.env.AS2_COMPARE_AFTER==='1'){
  const second=flow.getByRole('button',{name:'2. 前期方案',exact:true});await second.focus();await page.keyboard.press('Enter');assert.equal(await second.getAttribute('aria-pressed'),'true');assert.equal(await second.evaluate(n=>document.activeElement===n),true);
  geometry.dependencies=await flow.locator('path[data-dependency]').evaluateAll(paths=>paths.map(p=>({key:p.dataset.dependency,d:p.getAttribute('d')})));assert.equal(geometry.dependencies.length,20);
  for(const edge of geometry.dependencies){const from=[...geometry.flow.nodes].sort((a,b)=>b.key.length-a.key.length).find(n=>edge.key.startsWith(n.key+'-'))?.key;const to=edge.key.slice((from||'').length+1);const match=edge.d.match(/^M([\d.]+),([\d.]+) H([\d.]+) V([\d.]+) H([\d.]+)$/);assert.ok(match);const src=geometry.flow.nodes.find(n=>n.key===from),target=geometry.flow.nodes.find(n=>n.key===to);assert.ok(src&&target);assert.equal(Number(match[1]),src.x+src.width);assert.equal(Number(match[2]),src.y+src.height/2);assert.equal(Number(match[4]),target.y+target.height/2);assert.equal(Number(match[5]),target.x);}
  await matrix('flow');
 }
 await page.screenshot({path:path.join(artifacts,'flow.png'),fullPage:true});
 await page.getByRole('tab',{name:'项目信息',exact:true}).click();await page.getByRole('region',{name:'基本信息',exact:true}).waitFor();await page.waitForLoadState('networkidle');
 await page.locator('.as-project-read-page[aria-busy="false"]').waitFor();await page.locator('.as-project-overview-actions button:not(:disabled)').waitFor();
 await page.screenshot({path:path.join(artifacts,'info.png'),fullPage:true});
 await page.locator('.as-project-overview-more summary').click();await page.locator('.as-project-overview-more[open] .as-project-overview-more-fields').waitFor({state:'visible'});
 await page.getByRole('region',{name:'基本信息',exact:true}).screenshot({path:path.join(artifacts,'info-more.png')});assert.equal(await page.locator('.as-project-overview-more').getAttribute('open'),'');if(process.env.AS2_COMPARE_AFTER==='1')await matrix('info');
 await page.goto(base+'?tab=projects&overviewProjectId=1&presalesTaskId=1');
 await page.getByRole('heading',{name:'任务1',exact:true,level:1}).waitFor();await page.getByText('已完成初稿校核。',{exact:true}).waitFor();
 await page.screenshot({path:path.join(artifacts,'task-detail.png'),fullPage:true});if(process.env.AS2_COMPARE_AFTER==='1')await matrix('task-detail');
 if(process.env.AS2_COMPARE_AFTER==='1'){
  await page.getByRole('heading',{name:'任务1',exact:true,level:1}).waitFor();await page.getByText('已完成初稿校核。',{exact:true}).waitFor();
  assert.equal(await page.locator('.as-presales-project-tag[data-kind="urgency"]').count(),1);
  await page.getByRole('button',{name:'返回项目详情',exact:true}).click();
  await page.getByRole('button',{name:'编辑人员',exact:true}).click();await page.getByRole('combobox',{name:'设计负责人',exact:true}).waitFor();await page.waitForLoadState('networkidle');
  await page.keyboard.press('Escape');await page.screenshot({path:path.join(artifacts,'personnel-edit.png'),fullPage:true});
  await choose(page,'商务负责人','测试设计');await page.getByRole('button',{name:'保存人员',exact:true}).click();await page.getByText('人员已保存',{exact:true}).waitFor();
  assert.deepEqual(writes.at(-1).body,{presalesProjectPersonnel:{commercial:'designer'},expectedPersonnelVersion:'p1'});assert.equal(state.project.projectLeads.solution.userId,'solution');
  await page.getByRole('tab',{name:'项目信息',exact:true}).click();await page.getByRole('button',{name:'编辑资料',exact:true}).click();await page.getByRole('textbox',{name:'教学楼',exact:true}).fill('构建产物模拟保存');await page.getByRole('button',{name:'保存资料',exact:true}).click();await page.getByText('资料已保存',{exact:true}).waitFor();assert.equal(state.project.businessData.projectInfo.buildingName,'构建产物模拟保存');
 }
 await import('node:fs/promises').then(fs=>fs.writeFile(path.join(artifacts,'geometry.json'),JSON.stringify(geometry,null,2)));
 });}finally{await browser.close();await server.close();}
});
