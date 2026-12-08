<script setup>
import {computed,nextTick,onBeforeUnmount,ref,shallowRef,watch} from 'vue';
import AnnotationLocationBubble from './AnnotationLocationBubble.vue';
import {locationClip} from '../ui/annotation-location.js';
import {sceneValue} from '../ui/annotation-scenes.js';
const props=defineProps({record:Object,previewComponent:Object,metadata:Function,scenes:Object,suspended:Boolean,monochrome:Boolean,scope:String});
const emit=defineEmits(['close','invalidated','bubble-close']);
const bubbleOpen=ref(false),sceneImage=ref(null);
function dismissBubble(options={}){if(!bubbleOpen.value)return false;bubbleOpen.value=false;preview.value?.clearLocation();emit('bubble-close',options);return true;}
function invalidBubble(message){dismissBubble();error.value=message;}
function geometry(){
 if(phase.value!=='scene')return preview.value?.locationGeometry();
 const el=sceneImage.value,r=scene.value?.context?.rect;if(!el?.isConnected||!r)return null;
 const b=el.getBoundingClientRect();return {rect:{x:b.x+r.x*b.width,y:b.y+r.y*b.height,width:r.width*b.width,height:r.height*b.height},clip:locationClip(el)};
}
function escape(){if(!dismissBubble({keyboard:true}))close();}
const preview=ref(null),target=shallowRef(null),phase=ref('loading'),error=ref(''),scene=shallowRef(null),image=ref(''),mark=ref(null),returnButton=ref(null);
let generation=0,controller,timer,disposed=false;
const anchor=computed(()=>props.record?.previewAnchor??props.record?.preview_anchor);
const savedScene=computed(()=>sceneValue(props.record?.annotationScene??props.record?.annotation_scene));
const rectStyle=computed(()=>{const r=scene.value?.context?.rect;return r?{left:`${r.x*100}%`,top:`${r.y*100}%`,width:`${r.width*100}%`,height:`${r.height*100}%`}:{};});
function release(){clearTimeout(timer);controller?.abort();if(image.value)URL.revokeObjectURL(image.value);image.value='';}
function valid(token){return !disposed&&token===generation;}
function denied(reason){return [401,403].includes(Number(reason.status||reason.code));}
async function fallback(token,reason){
 if(!valid(token)||phase.value==='scene-loading'||phase.value==='scene')return;
 clearTimeout(timer);controller?.abort();target.value=null;
 if(denied(reason)){phase.value='error';error.value=reason.message||'当前无权限查看原标记。';emit('invalidated');return;}
 if(!savedScene.value?.id){phase.value='error';error.value='该历史提议未保存标注时画面，原位置目前无法恢复。';return;}
 phase.value='scene-loading';controller=new AbortController();const signal=controller.signal;
 try{
  const state=sceneValue(await props.scenes.status(savedScene.value.id,signal,props.scope));
  if(!valid(token))return;
  if(state.status!=='ready')throw new Error(state.error||'标注时画面尚未就绪。');
  const blob=await props.scenes.content(state.id,signal,props.scope);signal.throwIfAborted();if(!valid(token))return;
  scene.value=state;image.value=URL.createObjectURL(blob);phase.value='scene';bubbleOpen.value=true;
 }catch(e){if(!valid(token)||signal.aborted)return;phase.value='error';error.value=e.message||'标注时画面读取失败，请重试。';if(denied(e))emit('invalidated');}
}
async function run(deadline){
 release();bubbleOpen.value=false;const token=++generation;phase.value='loading';error.value='';scene.value=null;target.value=null;
 controller=new AbortController();const signal=controller.signal;
 timer=setTimeout(()=>{if(valid(token))void fallback(token,new Error('实时定位超时。'));},Math.max(0,deadline-Date.now()));
 try{
  const meta=await props.metadata(anchor.value.attachmentId,signal);signal.throwIfAborted();if(!valid(token))return;
  const signature=meta.sourceSignature??meta.source_signature;
  if(savedScene.value?.sourceSignature&&signature!==savedScene.value.sourceSignature){await fallback(token,new Error('来源已变化。'));return;}
  const version=props.record.versionId??props.record.version_id;
  if((meta.ownerType??meta.owner_type)!=='version'||(meta.ownerId??meta.owner_id)!==version)throw new Error('标记附件与原版本不一致。');
  target.value=meta;await nextTick();
  while(valid(token)&&!signal.aborted&&!preview.value?.ready?.())await new Promise(resolve=>setTimeout(resolve,50));
  signal.throwIfAborted();if(!valid(token))return;
  if(savedScene.value?.sourceSignature&&preview.value.sourceSignature()!==savedScene.value.sourceSignature){await fallback(token,new Error('来源已变化。'));return;}
  await preview.value.locate(anchor.value,{signal,context:savedScene.value?.context,persistent:true});
  signal.throwIfAborted();if(!valid(token))return;clearTimeout(timer);phase.value='live';bubbleOpen.value=true;
 }catch(e){if(!valid(token)||signal.aborted)return;await fallback(token,e);}
}
function close(){release();generation++;emit('close');}
function focus(){returnButton.value?.focus({preventScroll:true});}
function imageReady(){sceneImage.value?.parentElement?.querySelector('.annotation-location-mark')?.scrollIntoView({block:'center',inline:'center'});}
const retry=()=>run(Date.now()+12000);
watch(()=>props.record,record=>run(record.locatingDeadline||Date.now()+12000),{immediate:true});
onBeforeUnmount(()=>{disposed=true;generation++;release();});
defineExpose({close,focus,dismissBubble});
</script>
<template>
 <section class="annotation-location" :class="{'is-monochrome':monochrome}" role="region" aria-label="标注定位视图" :aria-busy="['loading','scene-loading'].includes(phase)" @keydown.esc.stop.prevent="escape">
  <header class="annotation-location-toolbar"><button ref="returnButton" type="button" class="button" @click="close">返回当前原型</button><span>{{phase==='scene'?'标注时画面':'定位视图'}}</span><button v-if="phase==='error'" type="button" class="text-button" @click="retry">重新定位</button></header>
  <p v-if="phase==='loading'||phase==='scene-loading'" class="annotation-location-message" role="status">{{phase==='loading'?'正在恢复标注位置…':'正在读取标注时画面…'}}</p>
  <p v-if="phase==='error'" class="annotation-location-message error" role="alert">{{error}}</p>
  <component :is="previewComponent" v-if="target" ref="preview" embedded :fixed-viewport="savedScene?.context?.viewport" :monochrome="monochrome" :file="target" :suspended="suspended" @close="escape" @selection-escape="escape" @location-dismiss="dismissBubble"/>
  <div v-if="phase==='scene'" class="annotation-location-scene" tabindex="0" aria-label="标注时画面，只读">
   <figure><img ref="sceneImage" :src="image" alt="标注时保存的原型画面" @load="imageReady"/><span v-if="bubbleOpen" ref="mark" class="annotation-location-mark" :style="rectStyle" role="img" aria-label="原标记位置"/></figure>
  </div>
  <AnnotationLocationBubble v-if="bubbleOpen && !suspended && ['live','scene'].includes(phase)" :record="record" :geometry="geometry" @close="dismissBubble" @invalidated="invalidBubble"/>
  <p v-if="error && phase!=='error'" class="annotation-location-message error" role="alert">{{error}}</p>
 </section>
</template>
<style scoped>
.annotation-location{--location-toolbar-height:46px;display:flex;flex:1;flex-direction:column;min-height:0;min-width:0;background:var(--mj-surface,#fff);overflow:hidden}.annotation-location-toolbar{height:var(--location-toolbar-height);box-sizing:border-box;display:flex;align-items:center;gap:12px;padding:0 12px;flex-shrink:0;border-bottom:1px solid var(--mj-border,#e2e8f0);font-size:var(--mj-caption-size,12px);color:var(--mj-muted,#64748b)}.annotation-location-message{margin:0;padding:12px;color:var(--mj-muted,#64748b);font-size:var(--mj-caption-size,12px)}.annotation-location-message.error{color:var(--mj-danger,#dc2626)}.annotation-location-scene{flex:1;min-height:0;overflow:auto;padding:12px;background:var(--mj-workspace,#f8fafc)}.annotation-location-scene figure{position:relative;width:fit-content;max-width:100%;margin:0 auto}.annotation-location-scene img{display:block;max-width:100%;height:auto}.annotation-location-mark{position:absolute;pointer-events:none}
.is-monochrome .annotation-location-scene figure{filter:grayscale(1)}
</style>
