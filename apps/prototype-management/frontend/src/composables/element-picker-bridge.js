import { onBeforeUnmount, shallowRef, watch } from 'vue';
import { intersectLocation, locationClip, validLocationRect } from '../ui/annotation-location.js';
import { createPreviewChannel } from '@/prototypePreview';

export function useElementPickerBridge({state,mode,emit,navigate}) {
  let pageToken='',revision=-1,boot='',lastPage={pagePath:'',route:''},pending=null,disposed=false;
  const waiting=new Map();
  let locationId='',locationData=null;
  function locationGeometry(){
    if(locationData?.error)return locationData;
    const s=state();if(!locationId||!locationData?.rect||!s.element?.isConnected)return null;
    const rect=frameRect(s.element,locationData.rect);
    const clip=intersectLocation(intersectLocation(frameRect(s.element,locationData.clip),s.element.getBoundingClientRect()),locationClip(s.element));
    return clip?{rect,clip}:null;
  }
  const positions=shallowRef([]);
  let modeRevision=0;
  const validRect=r=>r&&['x','y','width','height'].every(k=>Number.isFinite(r[k])&&Math.abs(r[k])<1e7)&&r.width>0&&r.height>0;
  function reset(){if(locationId)locationData={error:'原型页面已变化，请重新定位。'};positions.value=[];pageToken='';revision=-1;boot='';modeRevision++;}
  watch(()=>{const s=state();return [s.target,s.channel,s.boot,s.revision,s.file?.id];},()=>{positions.value=[];},{flush:'sync'});
  function frameRect(element,rect){
    const bounds=element.getBoundingClientRect(),sx=bounds.width/(element.offsetWidth||bounds.width||1),sy=bounds.height/(element.offsetHeight||bounds.height||1);
    return {x:bounds.x+(element.clientLeft+rect.x)*sx,y:bounds.y+(element.clientTop+rect.y)*sy,width:rect.width*sx,height:rect.height*sy};
  }
  function post(value){const s=state();if(!s.target||!pageToken)return;s.target.postMessage({type:'preview-pick-command',channel:s.channel,bootId:s.boot,documentRevision:s.revision,pageToken,...JSON.parse(JSON.stringify(value))},'*');}
  function sync(){const m=mode();positions.value=[];modeRevision++;post({action:'mode',enabled:!!m.enabled,locked:!!m.locked,markers:m.markers||[],externalMarkers:!!m.externalMarkers,modeRevision});}
  function activateMarker(item){
    const m=mode();
    if(m.locked){if(m.enabled)emit('selection-dismiss');return;}
    if(!m.externalMarkers||!positions.value.includes(item)||!m.markers?.some(marker=>marker.id===item.id))return;
    const s=state();if(!s.element||boot!==s.boot||revision!==s.revision)return;
    const mapped=frameRect(s.element,item.targetRect);
    emit('selection-edit',{id:item.id,position:{x:mapped.x+mapped.width+8,y:mapped.y}});
  }
  function receive(event){
    const s=state(),data=event.data;
    if(disposed||event.source!==s.target||event.origin!=='null'||data?.type!=='preview-selection'||data.channel!==s.channel||data.bootId!==s.boot||data.documentRevision!==s.revision)return;
    if(data.action==='picker-ready'){
      if(!/^[a-f0-9]{32}$/.test(data.pageToken||''))return;
      pageToken=data.pageToken;revision=s.revision;boot=s.boot;lastPage={pagePath:data.pagePath||'',route:data.route||''};sync();
      if(pending){const job=pending;pending=null;post(job);}return;
    }
    if(data.pageToken!==pageToken||revision!==s.revision||boot!==s.boot)return;
    if(data.action==='location-position'){
      if(data.requestId!==locationId)return;
      if(data.error){locationData={error:String(data.error).slice(0,300)};return;}
      if(data.hidden){locationData=null;return;}
      if(validLocationRect(data.rect)&&validLocationRect(data.clip))locationData={rect:data.rect,clip:data.clip};
      return;
    }
    if(data.action==='location-dismiss'&&data.requestId===locationId){emit('location-dismiss',{keyboard:!!data.keyboard});return;}
    if(data.action==='marker-positions'){
      const m=mode(),allowed=new Map((m.markers||[]).map(marker=>[marker.id,marker])),seen=new Set();
      if(!m.externalMarkers||data.modeRevision!==modeRevision||!Array.isArray(data.positions)||data.positions.length>allowed.size)return;
      for(const item of data.positions){
        if(!item||!allowed.has(item.id)||seen.has(item.id)||!['rect','targetRect','clip'].every(key=>validRect(item[key])))return;
        seen.add(item.id);
      }
      const rect=value=>({x:value.x,y:value.y,width:value.width,height:value.height});
      positions.value=data.positions.map(item=>({id:item.id,rect:rect(item.rect),targetRect:rect(item.targetRect),clip:rect(item.clip),marker:allowed.get(item.id)}));return;
    }
    const page={pagePath:data.pagePath||'',route:data.route||''};
    if(page.pagePath!==lastPage.pagePath||page.route!==lastPage.route)positions.value=[];
    lastPage=page;
    if(data.action==='selected'){
      const rect=data.rect;if(!rect||![rect.x,rect.y,rect.width,rect.height].every(Number.isFinite)||!data.target||JSON.stringify(data).length>16384)return;
      const mapped=frameRect(s.element,rect);
      emit('selected',{anchor:{schema:1,attachmentId:s.file.id,kind:'element',format:s.folder?'folder':'html',...lastPage,framePath:data.framePath||[],target:data.target},position:{x:mapped.x+mapped.width+8,y:mapped.y},viewport:{width:s.element.clientWidth,height:s.element.clientHeight}});
    }else if(data.action==='marker-edit'&&!mode().locked&&mode().markers?.some(marker=>marker.id===data.id)){
      const rect=data.rect;if(!rect||![rect.x,rect.y,rect.width,rect.height].every(Number.isFinite))return;
      const mapped=frameRect(s.element,rect);
      emit('selection-edit',{id:data.id,position:{x:mapped.x+mapped.width+8,y:mapped.y}});
    }else if(data.action==='scene-captured'){
      const job=waiting.get(data.requestId);if(job?.capture&&JSON.stringify(data).length<=20*1024*1024)job.finish(data.error?new Error(data.error):null,data.scene);
    }else if(data.action==='escape')emit('selection-escape');
    else if(data.action==='comment-dismiss'&&mode().enabled&&mode().locked)emit('selection-dismiss');
    else if(data.action==='located'){
      const job=waiting.get(data.requestId);if(!job)return;job.finish(data.error?new Error(data.error):null);
    }
  }
  function clearLocation() {
    post({action:'clear-location'});
    locationId='';locationData=null;pending=null;
    for (const job of waiting.values()) {
      if (!job.capture) job.finish(new DOMException('定位已取消。', 'AbortError'));
    }
  }
  function locate(anchor,{signal,context,currentOnly=false,persistent=false,exact=false}={}){
    signal?.throwIfAborted();
    const s=state();if(anchor.attachmentId!==s.file?.id)throw new Error('请先打开提议对应的原附件。');
    if(!s.target||!pageToken||boot!==s.boot||revision!==s.revision)throw new Error('原型尚未就绪，请稍后重试。');
    if(currentOnly&&wouldNavigate(anchor))throw new Error('需要在独立定位视图中恢复页面。');
    clearLocation();
    const requestId=createPreviewChannel();
    locationId=persistent?requestId:'';locationData=null;
    const promise=new Promise((resolve,reject)=>{
      const finish=error=>{
        const job=waiting.get(requestId);if(!job)return;
        waiting.delete(requestId);clearTimeout(job.timer);signal?.removeEventListener('abort',abort);
        if(pending?.requestId===requestId)pending=null;
        if(error&&locationId===requestId){locationId='';locationData=null;}
        if(!error&&locationData?.error)locationData=null;
        error?reject(error):resolve();
      };
      const abort=()=>{post({action:'cancel-locate',requestId});finish(signal.reason||new DOMException('定位已取消','AbortError'));};
      waiting.set(requestId,{finish,timer:setTimeout(()=>{post({action:'cancel-locate',requestId});finish(new Error('定位超时，原元素可能尚未出现，请重新定位。'));},12000)});
      signal?.addEventListener('abort',abort,{once:true});
    });
    const command={action:'locate',anchor,requestId,context,currentOnly,persistent,exact};
    if(navigate&&(anchor.pagePath||'')!==lastPage.pagePath){
      pending=command;
      Promise.resolve().then(()=>{signal?.throwIfAborted();return navigate(anchor,{signal});}).catch(error=>waiting.get(requestId)?.finish(error));
    }else post(command);
    return promise;
  }
  function wouldNavigate(anchor){return (anchor.pagePath||'')!==lastPage.pagePath||(anchor.route||'')!==lastPage.route;}
  function capture(anchor,{signal}={}){
    signal?.throwIfAborted();const s=state();
    if(!pageToken||!s.target||boot!==s.boot||revision!==s.revision)throw new Error('原型尚未就绪，请稍后重试。');
    const requestId=createPreviewChannel();
    return new Promise((resolve,reject)=>{
      const abort=()=>finish(signal.reason||new DOMException('捕获已取消','AbortError'));
      const finish=(error,value)=>{const job=waiting.get(requestId);if(!job)return;waiting.delete(requestId);clearTimeout(job.timer);signal?.removeEventListener('abort',abort);error?reject(error):resolve(value);};
      waiting.set(requestId,{capture:true,finish,timer:setTimeout(()=>finish(new Error('自动捕获画面超时，请补充截图。')),15000)});
      signal?.addEventListener('abort',abort,{once:true});post({action:'capture-scene',anchor,requestId});
    });
  }
  window.addEventListener('message',receive);
  onBeforeUnmount(()=>{disposed=true;positions.value=[];window.removeEventListener('message',receive);for(const job of [...waiting.values()])job.finish(new DOMException('预览已关闭。','AbortError'));pending=null;});
  return {sync,reset,positions,activateMarker,locate,clearLocation,locationGeometry,capture,focusMarker:id=>post({action:'focus-marker',id}),wouldNavigate};
}
