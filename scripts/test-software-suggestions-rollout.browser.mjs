import assert from 'node:assert/strict';
import { fileURLToPath } from 'node:url';
import { createRequire } from 'node:module';
import { mkdir, readFile, writeFile } from 'node:fs/promises';
import { createServer as createHttpServer } from 'node:http';
import path from 'node:path';
const root=fileURLToPath(new URL('../',import.meta.url));
const require=createRequire(path.join(root,'.codex-artifacts/package.json'));
const { chromium }=require('playwright');
const { expect: baseExpect }=require('@playwright/test');
const expect=baseExpect.configure({timeout:15000});
const apps=(process.env.ROLLOUT_APPS||'after-sales,cable-mall,competitive,crm,dev-management,feedback,help,maijie-mall,procurement-intelligence,product-archive,production-order-new,prototype-management,reward,task-management').split(',');
const artifacts=path.join(root,'.codex-artifacts/software-suggestions/rollout');
await mkdir(artifacts,{recursive:true});
const browser=await chromium.launch({headless:true});
const results=[];
const session={sessionId:'suggestions-rollout-mock',userId:'test-admin',name:'测试管理员',canManageApp:true,canUseApp:true,canUseSystemAdmin:true,canAccessCrm:true,canManageCrm:true,canAccessCableMall:true,canManageCableMall:true,canAccess:true,canCollect:true,canReview:true,canManage:true,permission:'admin',appPermission:'admin',businessRoles:['manager'],appCapabilities:['business.access','permission.manage','audit.view','configuration.manage'],permissions:['*']};
async function run(app){
 let server;
 const frontend=createRequire(path.join(root,`apps/${app}/frontend/package.json`));
 if(!process.env.WORKSPACE_TEST_BASE_URL && process.env.ROLLOUT_BUILT==='1'){
  const dist=app==='dev-management'?path.join(root,'.runtime/suggestions-dev-dist'):path.join(root,`apps/${app}/frontend/dist`);
  const httpServer=createHttpServer(async (req,res)=>{
   try {
    const pathname=new URL(req.url,'http://localhost').pathname;
    const relative=pathname.startsWith(`/${app}/`)?pathname.slice(app.length+2):pathname.slice(1);
    const target=path.join(dist,relative.includes('.')?relative:'index.html');
    const body=await readFile(target);
    res.setHeader('Content-Type',target.endsWith('.js')?'text/javascript':target.endsWith('.css')?'text/css':target.endsWith('.svg')?'image/svg+xml':target.endsWith('.png')?'image/png':'text/html');res.end(body);
   }catch{res.statusCode=404;res.end('Missing asset');}
  });
  await new Promise(resolve=>httpServer.listen(0,'127.0.0.1',resolve));
  server={httpServer,close:()=>new Promise(resolve=>httpServer.close(resolve))};
 }else if(!process.env.WORKSPACE_TEST_BASE_URL){
  const {createServer}=await import(frontend.resolve('vite'));
  server=await createServer({root:path.join(root,`apps/${app}/frontend`),configFile:path.join(root,`apps/${app}/frontend/vite.config.ts`),server:{host:'127.0.0.1',port:42000+Math.floor(Math.random()*10000),strictPort:false}});
  await server.listen();
 }
 const base=process.env.WORKSPACE_TEST_BASE_URL||`http://127.0.0.1:${server.httpServer.address().port}`;
 const context=await browser.newContext({viewport:{width:1440,height:960}});
 const page=await context.newPage();page.setDefaultTimeout(12000);
 const errors=[],network=[];page.on('pageerror',e=>errors.push(e.message));page.on('requestfailed',r=>network.push(r.url()+': '+r.failure()?.errorText));page.on('console',msg=>{if(msg.type()==='error')network.push(msg.text())});
 let holdComment=null,releaseComment;
 const requests=[],items=[];const endpoint=`/api/feedback/apps/${app}/suggestions`;
 await context.addInitScript(value=>sessionStorage.setItem('mj_program_login_session',JSON.stringify(value)),session);
 await context.route('**/api/**',async route=>{
  const req=route.request(),url=new URL(req.url()),p=url.pathname;
  const json=body=>route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(body)});
  if(p.includes('/session/')||p.endsWith('/permissions/current'))return json(session);
  if(p.endsWith('/auth/me'))return json({data:{...session,roles:['admin']}});
  if(p.endsWith('/directory/employees'))return json({orgRevision:'7',items:[{userId:'owner',name:'执行人',departments:[{name:'研发'}]}]});
  if(p.startsWith('/api/feedback/apps/')&&p.includes('/suggestions')){
   requests.push({path:p,method:req.method()});
   assert.ok(p.startsWith(endpoint),`Wrong app ID: ${p}`);
   if(p===endpoint){
    if(req.method()==='POST'){
     const body=req.postDataJSON();items.unshift({id:1,appId:app,number:1,code:`${app}-0001`,title:body.title,detailHtml:body.detailHtml,detail:body.detail,isFollowed:true,followUnread:false,activityVersion:'1',attachments:[],commentCount:0,attachmentCount:0,creatorName:'测试管理员',revision:'1',state:'discussion',stateLabel:'待讨论',canEdit:true,canConvert:true,canDelete:true,task:null,comments:[],createdAt:'2026-10-08T01:00:00Z'});
     return json({item:items[0]});
    }
    return json({items:items.filter(x=>!x.deletedAt),total:items.filter(x=>!x.deletedAt).length,totalPages:1,page:1,unreadCount:0});
   }
   if(p.endsWith('/summary'))return json({items:[],unreadCount:0});
   const item=items[0];
   if(p.endsWith('/comments')){if(holdComment)await holdComment;item.comments.push({id:1,creatorName:'测试管理员',contentHtml:req.postDataJSON().contentHtml,createdAt:'2026-10-08T02:00:00Z'});item.commentCount++;}
   if(p.endsWith('/attachments')){item.attachments=[{id:1,originalName:'测试视频.mp4',mimeType:'video/mp4',size:5,url:'/api/feedback/mock-video',canDelete:true}];item.attachmentCount=1;item.revision='2';}
   if(req.method()==='DELETE'&&!p.endsWith('/attachments')){item.deletedAt='2026-10-08T03:00:00Z';return json({ok:true,deleted:true,id:1});}
   if(req.method()==='PATCH')Object.assign(item,req.postDataJSON());
   return json({item});
  }
  if(p.startsWith('/api/cable-mall/')&&req.method()==='POST')return json({item:{id:777,name:'浏览器测试项目'}});
  if(p.endsWith('/bootstrap/'))return json({products:[],parameters:[],certificates:[],settings:{},permissions:{canManage:true}});
  return json({ok:true,items:[],total:0,totalPages:1,pages:1,count:0,results:[],categories:[],templates:[],orders:[],projects:[],roles:[],departments:[],employees:[],settings:[],filterOptions:{},upcomingCount:0,expiredCount:0,tasks:[],data:{items:[],total:0}});
 });
 await page.route('**/rollout-fixture',route=>route.fulfill({contentType:'text/html',body:`<script>window.contexts=[];addEventListener('message',e=>{if(e.data?.type==='mj.portal.suggestions.context')contexts.push(e.data)})</script><iframe title="工作台" src="/${app}/suggestions/" style="position:absolute;inset:0;width:100%;height:100%;border:0"></iframe>`}));
 try{
  await page.goto(`${base}/rollout-fixture`);
  const frame=page.frameLocator('iframe');
  const workspace=frame.locator('.suggestions-workspace');
  await expect(workspace).toBeVisible();
  await expect(frame.getByRole('columnheader',{name:'状态',exact:true})).toBeVisible();
  await expect(frame.getByRole('button',{name:'本软件优化建议',exact:true})).toBeVisible();
  const contextMessage=await page.waitForFunction(id=>contexts.some(x=>x.appId===id&&x.path===`/${id}/suggestions/`),app);
  await contextMessage.dispose();
  for(const width of [1440,1024]){
   await page.setViewportSize({width,height:width===1440?960:768});
   const bounds=await workspace.boundingBox();
   assert.ok(bounds.height>450,`${app}: short workspace ${JSON.stringify(bounds)}`);
   assert.ok(bounds.y+bounds.height<=(width===1440?960:768)+2,`${app}: clipped workspace ${JSON.stringify(bounds)}`);
   assert.equal(await workspace.evaluate(el=>getComputedStyle(el).getPropertyValue('--mj-primary').trim()),'#2563eb');
   await page.screenshot({path:path.join(artifacts,`${app}-${width}.png`)});
  }
  await page.setViewportSize({width:1440,height:960});
  const nav=frame.getByRole('navigation',{name:'主导航'}).getByRole('button').filter({hasNotText:'本软件优化建议'}).first();
  await nav.click();await expect(workspace).toHaveCount(0);
  await frame.getByRole('button',{name:'本软件优化建议',exact:true}).click();await expect(workspace).toBeVisible();
  await frame.getByRole('button',{name:'新增建议',exact:true}).click();
  await frame.getByLabel('建议标题',{exact:false}).fill(`浏览器测试：${app} 优化`);
  await frame.getByRole('textbox',{name:'建议说明',exact:true}).fill('验证推广后建议独立隔离、附件和草稿保护。');
  await frame.getByRole('button',{name:'保存建议',exact:true}).click();
  const detail=frame.getByRole('dialog',{name:'建议详情',exact:true});await expect(detail).toBeVisible();
  await detail.getByRole('button',{name:'发表意见',exact:true}).click();
  const comment=frame.getByRole('dialog',{name:'发表意见',exact:true});
  await comment.getByRole('textbox',{name:'讨论意见',exact:true}).fill('跨应用意见草稿');
  await page.keyboard.press('Escape');await expect(comment).toHaveCount(0);
  await nav.evaluate(el=>el.click());
  const discard=frame.getByText('是否放弃修改',{exact:true});await expect(discard).toBeVisible();
  if(['crm','cable-mall','product-archive','competitive','reward','maijie-mall'].includes(app)){
   const confirmation=frame.getByRole('alertdialog',{name:'是否放弃修改',exact:true});
   await expect(confirmation.getByRole('button',{name:'继续编辑',exact:true})).toBeFocused();
   await page.keyboard.press('Shift+Tab');await expect(confirmation.getByRole('button',{name:'确认放弃',exact:true})).toBeFocused();
   await page.keyboard.press('Tab');await expect(confirmation.getByRole('button',{name:'继续编辑',exact:true})).toBeFocused();
   const bounds=await confirmation.boundingBox();
   await page.mouse.move(bounds.x+20,bounds.y+20);await page.mouse.down();await page.mouse.move(5,5);await page.mouse.up();await expect(confirmation).toBeVisible();
   await page.mouse.click(5,5);await expect(confirmation).toHaveCount(0);await expect(detail).toBeVisible();
   await nav.evaluate(el=>el.click());await expect(confirmation).toBeVisible();
   await page.keyboard.press('Escape');await expect(confirmation).toHaveCount(0);await expect(detail).toBeVisible();
   await nav.evaluate(el=>el.click());await expect(confirmation).toBeVisible();
  }
  await frame.getByRole('button',{name:'继续编辑',exact:true}).click();
  await expect(detail).toBeVisible();
  await detail.getByRole('button',{name:'发表意见',exact:true}).click();await expect(comment.getByRole('textbox',{name:'讨论意见',exact:true})).toHaveText('跨应用意见草稿');
  holdComment=new Promise(resolve=>releaseComment=resolve);
  const submit=comment.locator('button[type=submit]');
  await submit.click();await expect(submit).toBeDisabled();
  await nav.evaluate(el=>el.click());
  await expect(workspace).toBeVisible();await expect(discard).toHaveCount(0);
  assert.equal(await frame.locator('body').evaluate(()=>{const event=new Event('beforeunload',{cancelable:true});dispatchEvent(event);return event.defaultPrevented;}),true,`${app}: busy unload protection`);
  releaseComment();holdComment=null;await expect(comment).toHaveCount(0);
  await expect(detail.getByText('跨应用意见草稿',{exact:true})).toBeVisible();
  // Native video input exercises each host's actual API upload binding.
  await detail.getByRole('button',{name:'编辑',exact:true}).click();
  await frame.locator('.suggestions-workspace input[type=file], [role=dialog] input[type=file]').setInputFiles({name:'测试视频.mp4',mimeType:'video/mp4',buffer:Buffer.from('video')});
  await frame.getByRole('button',{name:'保存建议',exact:true}).click();
  await expect(detail.getByText('测试视频.mp4 · 下载',{exact:true}).first()).toBeVisible();
  assert.ok(requests.some(x=>x.path.endsWith('/attachments')&&x.method==='POST'));
  // Browser Back while dirty restores the current suggestion URL, then supports discard.
  await detail.getByRole('button',{name:'发表意见',exact:true}).click();
  await comment.getByRole('textbox',{name:'讨论意见',exact:true}).fill('返回保护草稿');await page.keyboard.press('Escape');
  await frame.locator('body').evaluate(()=>history.back());
  await expect(discard).toBeVisible();
  await frame.getByRole('button',{name:'继续编辑',exact:true}).click();
  assert.ok(await frame.locator('body').evaluate((_,id)=>location.pathname===`/${id}/suggestions/`,app));
  await nav.evaluate(el=>el.click());await expect(discard).toBeVisible();
  await frame.getByRole('button',{name:'确认放弃',exact:true}).click();await expect(workspace).toHaveCount(0);
  // Parent reminder opens the same suggestion in the active app.
  await page.evaluate(id=>document.querySelector('iframe').contentWindow.postMessage({type:'mj.portal.suggestions.navigate',path:`/${id}/suggestions/?suggestion=1`},location.origin),app);
  await expect(workspace).toBeVisible();await expect(detail).toBeVisible();
  await detail.getByRole('button',{name:'删除',exact:true}).click();
  await frame.getByRole('alertdialog').getByRole('button',{name:'确认删除',exact:true}).click();await expect(detail).toHaveCount(0);
  assert.ok(requests.some(x=>x.method==='DELETE'&&x.path.endsWith('/1')));
  assert.equal(items.length,1);assert.ok(items[0].deletedAt);
  assert.deepEqual(errors,[],`${app}: browser errors`);
  const result={app,status:'passed',checks:['1440/1024 layout','app isolation','Portal context/deep link','create/comment/upload/soft-delete','sidebar draft cancel/discard','Back draft restore','busy navigation/unload protection']};results.push(result);console.log(JSON.stringify(result));
 }catch(e){
  await page.screenshot({path:path.join(artifacts,`${app}-failure.png`)}).catch(()=>{});
  const result={app,status:'failed',error:e.message,errors,network,url:await page.frames().at(-1)?.url(),body:(await page.frames().at(-1)?.locator('body').innerText().catch(()=>''))?.slice(0,1600)};results.push(result);console.log(JSON.stringify(result));
 }finally{await context.close();await server?.close();}
}
try{for(const app of apps)await run(app);}finally{await browser.close();await writeFile(path.join(artifacts,process.env.WORKSPACE_TEST_BASE_URL?'live-results.json':'results.json'),JSON.stringify(results,null,2));}
if(results.some(x=>x.status==='failed'))process.exitCode=1;
