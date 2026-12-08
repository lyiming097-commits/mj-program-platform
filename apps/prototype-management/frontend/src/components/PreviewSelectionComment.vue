<script setup>
import { computed,nextTick,onBeforeUnmount,onMounted,ref,watch } from 'vue';
import { Check } from '@lucide/vue';
import VoiceProposalEditor from '../school/VoiceProposalEditor.vue';
import AnnotationSceneSupplement from './AnnotationSceneSupplement.vue';
const props=defineProps({selection:Object,projectId:String,disabled:Boolean,beforeEscape:Function});
const emit=defineEmits(['request-screenshot']);
const confirmationLabel=computed(()=>props.selection.isLocal?.value?'加入待发送标注':props.selection.uncertain.value?'重试提交当前提议':'提交当前提议');
const upload=ref(null);
function supplementalFile(event){const file=event.target.files?.[0];event.target.value='';if(file){props.selection.supplementBusy.value=true;props.selection.supplementFile.value=file;}}
function supplementDone(value){props.selection.supplementBusy.value=false;props.selection.supplementFile.value=null;if(value)void props.selection.prepareScene(value);}
function supplementError(message){props.selection.sceneError.value=message;supplementDone(null);}
const root=ref(null),voice=ref(null),controls=ref(null),position=ref({}),voiceBusy=ref(false),finishing=ref(false),epoch=ref(0);
let observer,unregister,disposed=false,closing=null,composing=false,pendingClose=null,blockedPointer=null,blockedTimer;
function updateBusy(){props.selection.commentBusy.value=voiceBusy.value||finishing.value||props.selection.supplementBusy?.value;}
function place(){
  const el=root.value;if(!el)return;
  const anchor=props.selection.selected.value?.position||{x:innerWidth/2-210,y:innerHeight*.3};
  const bounds=el.getBoundingClientRect();
  position.value={left:`${Math.max(12,Math.min(innerWidth-bounds.width-12,anchor.x))}px`,top:`${Math.max(12,Math.min(innerHeight-bounds.height-12,anchor.y))}px`};
}
function finish(options={}){
  if(!props.selection.selected.value)return true;
  if(closing)return closing;
  if(props.selection.busy.value||props.selection.supplementBusy?.value)return false;
  if(disposed||props.disabled)return false;
  if(composing){pendingClose=options;return false;}
  const complete=()=>props.selection.sendCurrent(options);
  const ticket=epoch.value;
  finishing.value=true;updateBusy();
  closing=(async()=>{
    try{
      if(voice.value?.hasPendingInput()&&!await voice.value.finishInput())return false;
      await nextTick();
      if(disposed||ticket!==epoch.value||props.disabled)return false;
      return await complete();
    }catch{if(!disposed&&ticket===epoch.value)props.selection.commentError.value='语音处理失败，内容已保留，请重试。';return false;}
    finally{if(ticket===epoch.value){finishing.value=false;closing=null;updateBusy();}}
  })();
  return closing;
}
function keyboard(event){
  if(event.isComposing||event.keyCode===229||composing)return;
  event.preventDefault();event.stopPropagation();
  if(event.key==='Escape'||!event.repeat)void finish({focus:true});
}
async function compositionEnd(){composing=false;await nextTick();if(pendingClose){const options=pendingClose;pendingClose=null;void finish(options);}}
function globalKeyboard(event){
  if(!props.selection.selected.value||event.key!=='Escape'||event.defaultPrevented)return;
  if(props.beforeEscape?.()){
    event.preventDefault();
    event.stopImmediatePropagation();
    return;
  }
  keyboard(event);
}
function block(event){
  event.preventDefault();event.stopImmediatePropagation();blockedPointer=event.pointerId;
  clearTimeout(blockedTimer);blockedTimer=setTimeout(()=>blockedPointer=null,1200);
}
function outside(event){
  if(props.selection.isLocal?.value&&event.target.closest?.('[data-edit-send],[data-edit-annotation-remove],[data-edit-session-controls]'))return;
  if(event.target.closest?.('[data-preview-display-toggle]'))return;
  if(!props.selection.selected.value||props.selection.supplementBusy?.value||root.value?.contains(event.target)||event.button!==0)return;
  // Workspace navigation waits for the comment in its current mode.
  if(event.target.closest?.('[role=tablist],[data-preview-mode-toggle],.preview-proposal-error'))return;
  // The first click in a preview surface dismisses only this comment.
  if(voiceBusy.value||finishing.value||event.target.closest?.('.prototype-preview-content,.preview-region-picker'))block(event);
  void finish({focus:false});
}
function tail(event){if(blockedPointer!==null&&(event.type==='click'||event.pointerId===blockedPointer)){event.preventDefault();event.stopImmediatePropagation();if(event.type==='click'||event.type==='pointercancel'){blockedPointer=null;clearTimeout(blockedTimer);}}}
watch(()=>props.selection.selected.value,async value=>{
  epoch.value++;closing=null;composing=false;pendingClose=null;voiceBusy.value=false;finishing.value=false;updateBusy();
  if(value){await nextTick();place();voice.value?.focus();}
},{immediate:true,flush:'sync'});
watch(root,el=>{observer?.disconnect();if(el){observer?.observe(el);place();}});
watch(voiceBusy,updateBusy,{flush:'sync'});
watch(()=>props.selection.supplementBusy?.value,updateBusy,{flush:'sync'});
onMounted(()=>{
  unregister=props.selection.setCommentCloser(finish);
  observer=new ResizeObserver(place);if(root.value)observer.observe(root.value);
  window.addEventListener('keydown',globalKeyboard,true);window.addEventListener('pointerdown',outside,true);window.addEventListener('pointerup',tail,true);window.addEventListener('pointercancel',tail,true);window.addEventListener('click',tail,true);window.addEventListener('resize',place);
});
onBeforeUnmount(()=>{
  disposed=true;epoch.value++;unregister?.();observer?.disconnect();clearTimeout(blockedTimer);props.selection.commentBusy.value=false;
  window.removeEventListener('keydown',globalKeyboard,true);window.removeEventListener('pointerdown',outside,true);window.removeEventListener('pointerup',tail,true);window.removeEventListener('pointercancel',tail,true);window.removeEventListener('click',tail,true);window.removeEventListener('resize',place);
});
defineExpose({finish});
</script>
<template>
<div v-if="selection.selected.value" ref="root" class="preview-selection-comment" data-mj-field-surface :style="position" role="region" aria-label="元素评论" :aria-busy="finishing || selection.busy.value" @keydown.esc="keyboard" @compositionstart="composing=true" @compositionend="compositionEnd">
  <div class="selection-comment-row">
    <VoiceProposalEditor :key="epoch" ref="voice" v-model="selection.description.value" plain auto-resize compact :project-id="projectId" :controls-target="controls" :disabled="disabled || selection.busy.value || selection.uncertain.value" aria-label="文字描述" placeholder="添加评论…" maxlength="4000" @keydown.enter.exact="keyboard" @busy-change="voiceBusy=$event"/>
    <div ref="controls" class="selection-comment-controls"/>
    <button type="button" class="selection-comment-confirm" :class="{'has-content':!!selection.description.value.trim() || voiceBusy}" :aria-label="confirmationLabel" :title="selection.uncertain.value ? confirmationLabel : `${confirmationLabel}（Enter，Shift + Enter 换行）`" :disabled="finishing || disabled || selection.busy.value" @click="finish({focus:true})"><Check :size="21" aria-hidden="true"/></button>
  </div>
  <p v-if="selection.commentError.value" class="selection-comment-error" role="alert">{{selection.commentError.value}}</p>
  <p v-if="selection.sceneState?.value==='capturing'" class="selection-scene-status" role="status">正在保存标注画面…</p>
  <div v-if="selection.sceneState?.value==='failed' && !selection.uncertain.value" class="selection-scene-status">
    <p role="alert">{{selection.sceneError.value}}</p>
    <button type="button" class="text-button" :disabled="selection.busy.value||selection.supplementBusy.value" @click="selection.prepareScene()">重试保存画面</button>
    <button type="button" class="text-button" :disabled="selection.busy.value||selection.supplementBusy.value" @click="emit('request-screenshot',$event.currentTarget)">补充截图</button>
    <button type="button" class="text-button" :disabled="selection.busy.value||selection.supplementBusy.value" @click="upload.click()">上传截图</button>
    <input ref="upload" type="file" accept="image/png,image/jpeg,image/webp" aria-label="上传标注截图" hidden @change="supplementalFile"/>
  </div>
  <AnnotationSceneSupplement v-if="selection.supplementFile?.value" :file="selection.supplementFile.value" @complete="supplementDone" @error="supplementError"/>
</div>
</template>
<style>
.preview-selection-comment{--selection-comment-width:420px;--selection-comment-control:36px;--voice-input-min-height:24px;--voice-input-max-height:96px;position:fixed;box-sizing:border-box;width:var(--selection-comment-width);max-width:calc(var(--prototype-desktop-width) - 24px);padding:10px 12px 10px 18px;background:var(--mj-surface,#fff);border:1px solid var(--mj-border,#e2e8f0);border-radius:28px;box-shadow:0 4px 18px #0f172a12;z-index:170;font-size:14px;color:var(--mj-text,#334155)}
.preview-selection-comment:focus-within{border-color:var(--mj-primary,#2563eb)}
.selection-comment-row{display:flex;align-items:center;gap:8px;min-height:var(--selection-comment-control)}
.selection-comment-row>.voice-proposal-editor{flex:1;min-width:0}
.preview-selection-comment .voice-proposal-editor>textarea{padding:0;border:0;outline:none;box-shadow:none;line-height:24px;background:transparent;color:inherit;font:inherit;font-size:14px;line-height:24px}
.preview-selection-comment .voice-proposal-editor>textarea:focus{border:0;outline:none;box-shadow:none}
.selection-comment-controls{display:flex;align-items:center;flex-shrink:0}
.preview-selection-comment .voice-editor-button,.selection-comment-confirm{display:inline-flex;align-items:center;justify-content:center;flex-shrink:0;width:var(--selection-comment-control);height:var(--selection-comment-control);padding:0;border:0;border-radius:50%;font:inherit;cursor:pointer}
.selection-comment-confirm{background:var(--mj-muted,#64748b);color:white}
.selection-comment-confirm.has-content{background:var(--mj-primary,#2563eb)}
.selection-comment-confirm:disabled{opacity:.45;cursor:not-allowed}
.selection-comment-confirm:focus-visible{outline:2px solid var(--mj-primary,#2563eb);outline-offset:2px}
.selection-comment-error{margin:6px 0 0;color:var(--mj-danger,#dc2626);font-size:12px;line-height:1.5}
.selection-scene-status{margin:6px 0 0;color:var(--mj-muted,#64748b);font-size:var(--mj-caption-size,12px);line-height:1.5}.selection-scene-status p{margin:0;color:var(--mj-danger,#dc2626)}.selection-scene-status button{margin-right:10px}
</style>
