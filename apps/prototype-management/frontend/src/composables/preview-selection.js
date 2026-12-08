import { computed, nextTick, onBeforeUnmount, ref, shallowRef, watch } from 'vue';
import { createPreviewChannel } from '@/prototypePreview';

export function usePreviewSelection({ context, file, preview, identity, enabled, submit, refresh, saved, active, scenes, localSession, local=()=>false, localSource=()=>null, canStashLocal=enabled, confirmNavigate=async()=>true, persistedMarkers=ref([]), markersVisible=ref(true) }) {
  const picking=ref(false),selected=shallowRef(null),description=ref(''),busy=ref(false),error=ref(''),uncertain=ref(false),commentBusy=ref(false),commentError=ref('');
  const drafts = computed({
    get: () => localSession.state.value.annotations,
    set: items => { localSession.state.value.annotations = items; },
  });
  const localVisible = computed({
    get: () => localSession.state.value.markersVisible,
    set: visible => { localSession.state.value.markersVisible = visible; },
  });
  let selectedLocal=false,editingId='',commentTrigger=null,reselection=null;
  const dirty=computed(()=>!!selected.value && (!!description.value.trim() || commentBusy.value || uncertain.value));
  const targetsCurrent=item=>item.preview_anchor?.attachmentId===(localSource()?.id || file()?.id);
  const localAnnotations=() => drafts.value.map((item,index) => ({item,index})).filter(({item})=>targetsCurrent(item) && !item.reselectReason);
  const locked=computed(()=>!!selected.value || busy.value);
  const markers=computed(()=>local() ? (localVisible.value ? localAnnotations().map(({item,index})=>({...item.preview_anchor,id:item.id,number:index+1,description:item.description,label:`编辑标注 ${index+1}：${item.description}`,submitted:false})) : []) : markersVisible.value ? persistedMarkers.value : []);
  let requestId='',generation=0,controller,pendingSubmission,commentCloser;
  const sceneState=ref('idle'),sceneError=ref(''),supplementBusy=ref(false),supplementFile=shallowRef(null);
  let scene,scenePromise,sceneController,sceneGeneration=0;
  function resetScene(submitted=false){sceneGeneration++;sceneController?.abort();if(scene&&!submitted)void scenes?.abandon(scene.id);scene=null;scenePromise=null;sceneState.value='idle';sceneError.value='';supplementBusy.value=false;supplementFile.value=null;}
  function prepareScene(extra={}){
    if(selectedLocal)return Promise.resolve(null);
    if(!scenes||!selected.value)return Promise.resolve(null);
    resetScene();sceneState.value='capturing';const current=sceneGeneration,anchor=JSON.parse(JSON.stringify(selected.value.anchor));sceneController=new AbortController();
    scenePromise=scenes.prepare(anchor,{...extra,signal:sceneController.signal}).then(value=>{if(current!==sceneGeneration){if(value)void scenes.abandon(value.id);return null;}scene=value;sceneState.value='ready';return value;}).catch(reason=>{if(current===sceneGeneration){sceneState.value='failed';sceneError.value=[404,405].includes(Number(reason.status||reason.code))?'标注画面保存能力尚未部署，当前文字已保留。':reason.message||'画面保存失败，请补充截图后发送。';}return null;});
    return scenePromise;
  }

  function resetSubmission(){requestId='';pendingSubmission=null;}
  function setCommentCloser(close){commentCloser=close;return ()=>{if(commentCloser===close)commentCloser=null;};}
  function dismiss(options={}){return commentCloser ? commentCloser(options) : sendCurrent(options);}
  function mode(){preview.value?.selectionMode(picking.value&&enabled()&&active(),locked.value||!active(),markers.value);}
  watch([preview,picking,locked,markers,()=>enabled(),()=>active()],mode,{deep:true,flush:'post'});
  function toggle(){if(!enabled()||!active()||busy.value||uncertain.value)return;picking.value=!picking.value;if(!picking.value)reselection=null;if(picking.value)(local()?localVisible:markersVisible).value=true;mode();}
  function selectedTarget(value) {
    if(!picking.value||locked.value||!enabled()||!active())return;
    selectedLocal=local();
    const source=selectedLocal ? localSource() : null;
    if (source && value.anchor.attachmentId!==source.id) return;
    editingId=reselection?.item.id || '';
    commentTrigger=reselection?.trigger || null;
    description.value=reselection?.item.description || '';
    const viewport=value.viewport;
    const fits=viewport?.width>0 && viewport.height>0 && viewport.width<=8192 && viewport.height<=8192 && viewport.width*viewport.height<=16*1024*1024;
    selected.value={...value,...(source?{source:{...source,...(fits?{viewport}:{})}}:{})};
    reselection=null;commentError.value='';void prepareScene();
  }
  function reselectDraft(item,trigger) {
    if (!local()||!enabled()||!active()||selected.value||busy.value) return false;
    reselection={item,trigger};picking.value=true;localVisible.value=true;mode();return true;
  }
  function clearComment(submitted=false){resetScene(submitted);selected.value=null;description.value='';editingId='';commentTrigger=null;selectedLocal=false;commentError.value='';mode();}
  function focusAfterComment(trigger,markerId){
    const current=generation;
    nextTick(()=>{
      if(current!==generation||!active()||selected.value)return;
      if(trigger?.isConnected&&!trigger.closest('[inert]'))trigger.focus({preventScroll:true});
      else preview.value?.selectionFocus?.(markerId);
    });
  }
  function editDraft(id,position,trigger){
    if(!local()||!enabled()||!active()||selected.value||busy.value)return false;
    const item=drafts.value.find(item=>item.id===id);if(!item||!targetsCurrent(item)||item.reselectReason)return false;
    picking.value=true;localVisible.value=true;selectedLocal=true;editingId=id;commentTrigger=trigger||null;
    description.value=item.description;commentError.value='';selected.value={anchor:JSON.parse(JSON.stringify(item.preview_anchor)),source:item.source,...(position?{position}:{})};mode();return true;
  }
  function removeDraft(id){
    if(!local()||busy.value||commentBusy.value||id===editingId)return false;
    drafts.value=drafts.value.filter(item=>item.id!==id);
    if(selectedLocal&&drafts.value.length<20&&commentError.value.startsWith('每批最多'))commentError.value='';
    return true;
  }

  async function locate(anchor,{signal,beforeLocate,throwOnError=false,exact=false}={}){
    try{
      signal?.throwIfAborted();error.value='';
      if(preview.value?.wouldNavigate?.(anchor)&&!await confirmNavigate())return false;
      signal?.throwIfAborted();beforeLocate?.();await nextTick();signal?.throwIfAborted();
      if(!preview.value?.locate)throw new Error('原型尚未就绪，请稍后重试。');
      await preview.value.locate(anchor,{signal,exact});signal?.throwIfAborted();return true;
    }catch(e){if(throwOnError||signal?.aborted)throw e;error.value=e.message;return false;}
  }
  function escape(){if(selected.value){void dismiss({focus:true});return true;}if(picking.value){picking.value=false;reselection=null;return true;}return false;}
  function discard(){reselection=null;resetScene();generation++;controller?.abort();commentBusy.value=false;commentError.value='';picking.value=false;selected.value=null;description.value='';editingId='';commentTrigger=null;selectedLocal=false;error.value='';uncertain.value=false;busy.value=false;resetSubmission();mode();}

  async function sendCurrent({focus=false}={}){
    if(!selected.value)return true;
    if(busy.value||supplementBusy.value)return false;
    const text=description.value.trim();
    if(!uncertain.value&&!text){const trigger=commentTrigger,markerId=editingId;clearComment();if(focus)focusAfterComment(trigger,markerId);return true;}
    if(!(selectedLocal ? canStashLocal() : enabled())){commentError.value='当前项目、版本或权限不允许发送，注释内容已保留。';return false;}
    if(selectedLocal){
      const source=selected.value.source, currentSource=localSource();
      if(!local()||!context.value||context.value.recycled||
        (source ? source.id!==currentSource?.id || source.digest!==currentSource.digest : selected.value.anchor.attachmentId!==file()?.id)){commentError.value='当前原型上下文已变化，标注内容已保留。';return false;}
      if(Array.from(text).length>4000){commentError.value='每条注释最多 4,000 字，请精简后再暂存。';return false;}
      const index=drafts.value.findIndex(item=>item.id===editingId);
      if(index<0&&drafts.value.length>=20){commentError.value='每批最多 20 条标注，请先发送或删除部分标注。';return false;}
      const item={
        id:editingId||`edit-${createPreviewChannel()}`,description:text,
        project_id:context.value.projectId,project_name:context.value.projectName,
        version_id:source?.kind==='artifact' ? localSession.state.value.base?.version_id || '' : context.value.versionId || '',
        version_label:localSession.state.value.base?.version_label || context.value.versionLabel || '',
        attachment_id:source?.id || file()?.id,attachment_name:source?.kind==='artifact' ? localSession.candidate.value?.name || '候选原型' : file()?.name,
        preview_anchor:JSON.parse(JSON.stringify(selected.value.anchor)),
        ...(source?{source}: {}),
      };
      if(index<0)drafts.value.push(item);else drafts.value.splice(index,1,item);
      const trigger=commentTrigger,markerId=editingId;
      localVisible.value=true;clearComment();if(focus)focusAfterComment(trigger,markerId);return true;
    }
    if(!uncertain.value&&text.length>4000){commentError.value='每条注释最多 4,000 字，请精简后再提交。';return false;}
    busy.value=true;error.value='';commentError.value='';
    const current=++generation,wasUncertain=uncertain.value;
    controller=new AbortController();requestId ||= createPreviewChannel();let writeStarted=false;
    try{
      if(scenes&&!uncertain.value){
        const capture=await scenePromise;
        if(current!==generation)return false;
        if(!capture||sceneState.value!=='ready')throw Object.assign(new Error(sceneError.value||'标注画面尚未就绪，请稍后重试。'),{status:400});
      }
      // Keep the exact request after an uncertain response so retries cannot create duplicates.
      pendingSubmission ||= {request_id:requestId,project_id:context.value?.projectId,version_id:context.value?.versionId,items:[{client_id:createPreviewChannel(),description:text,anchor:JSON.parse(JSON.stringify(selected.value.anchor)),...(scene?{scene_id:scene.id}:{})}]};
      const ctx=await refresh();if(current!==generation)return false;
      if(!ctx?.canCreate)throw Object.assign(new Error('当前版本或权限已变化，不能提交，注释内容已保留。'),{status:400});
      if(ctx.projectId!==pendingSubmission.project_id||ctx.versionId!==pendingSubmission.version_id)throw new Error('预览所属项目或版本已变化，请重新核对。');
      if(ctx.submissionError)throw Object.assign(new Error(ctx.submissionError),{status:400});
      writeStarted=true;await submit(pendingSubmission,controller.signal);
      if(current!==generation)return false;
      uncertain.value=false;resetSubmission();clearComment(true);
      try{await saved();}catch{if(current===generation)error.value='提议已发送，列表刷新失败，请手动刷新列表。';}
      if(current!==generation)return false;
      if(focus)nextTick(()=>{if(current===generation)preview.value?.selectionFocus?.();});
      return true;
    }catch(e){
      if(current!==generation)return false;
      const status=Number(e.status||e.code||0);
      uncertain.value=wasUncertain||status===409||writeStarted&&(!status||status>=500);
      if(!uncertain.value)resetSubmission();
      const message=e.message||'发送失败，请重试。';
      commentError.value=status===409?'该注释与已有提交记录冲突，请先在提议列表核对结果，当前输入及原请求已保留。':uncertain.value?'发送结果待核对。请点击勾选重试当前注释，系统会防止重复创建。':message+(message.includes('已保留')?'':' 当前文字和标注已保留。');
      return false;
    }finally{if(current===generation){busy.value=false;mode();}}
  }
  // A failed context/permission check retains the comment until an explicit discard
  // or a change of effective identity/file, preventing a failed send from losing input.
  watch([identity,()=>file()?.id],discard,{flush:'sync'});
  watch(picking,value=>{if(!value)reselection=null;},{flush:'sync'});
  watch(()=>enabled(),value=>{if(!value){picking.value=false;mode();}});
  onBeforeUnmount(discard);
  return {picking,selected,description,busy,error,uncertain,dirty,markers,drafts,localVisible,isLocal:computed(()=>!!selected.value&&selectedLocal),editDraft,reselectDraft,removeDraft,locked,commentBusy,commentError,sceneState,sceneError,supplementBusy,supplementFile,prepareScene,setCommentCloser,dismiss,sendCurrent,toggle,selectedTarget,locate,escape,discard,mode};
}
