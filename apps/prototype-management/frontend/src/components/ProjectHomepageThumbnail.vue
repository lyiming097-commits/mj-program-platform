<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue';
import { Image, RotateCcw } from '@lucide/vue';
import { thumbnailRequest } from '../ui/thumbnail-requests.js';
const props = defineProps({ metadata: Object, hasPrototype: Boolean, name: String, api: Object, identityKey: String, suspended: Boolean });
const emit = defineEmits(['open', 'invalidated']);
const root = ref(null), visible = ref(false), state = ref(''), error = ref(''), image = ref(''), waiting = ref(false), paused = ref(false);
let observer, controller, timer, epoch = 0, started = 0;
const messages = { missing:'正在准备首页缩略图…', queued:'首页缩略图排队中…', rendering:'正在生成首页缩略图…', unavailable:'缩略图后端尚未部署', unsupported:'此格式暂无首页缩略图', failed:'首页缩略图生成失败', denied:'当前无权读取首页缩略图' };
const message = computed(() => !props.hasPrototype ? '暂无已发布原型' : messages[state.value] || '正在读取首页缩略图…');
function release() { epoch++; clearTimeout(timer); controller?.abort(); if(image.value) URL.revokeObjectURL(image.value); image.value=''; waiting.value=false; paused.value=false; }
function active() { return visible.value && !document.hidden && !props.suspended; }
async function load(retry = false) {
  if (!props.hasPrototype || !props.metadata || !active()) return;
  clearTimeout(timer); paused.value=false; controller?.abort(); controller = new AbortController(); const signal=controller.signal, current=++epoch;
  let statusAvailable=false;
  try {
    waiting.value=true;
    const id=props.metadata.attachmentId;
    const next=await thumbnailRequest(() => retry ? props.api.retry(id, signal) : props.api.status(id, signal), signal);
    if (current!==epoch || signal.aborted) return;
    statusAvailable=true;
    state.value=next.status; error.value=next.error || '';
    if (next.status==='ready') {
      const blob=await thumbnailRequest(() => props.api.content(id, next.signature, signal), signal);
      if (current!==epoch || signal.aborted) return;
      if (blob.type !== 'image/webp') throw new Error('缩略图响应格式无效，请重试。');
      if(image.value) URL.revokeObjectURL(image.value); image.value=URL.createObjectURL(blob);
    } else if (['missing','queued','rendering'].includes(next.status) && Date.now()-started<90000) timer=setTimeout(() => {if(active())void load();},3000);
    else if(['missing','queued','rendering'].includes(next.status))paused.value=true;
  } catch (cause) {
    if (current!==epoch || signal.aborted) return;
    const status=Number(cause.status || cause.code);
    state.value=[401,403].includes(status)?'denied':!statusAvailable && [404,405,501].includes(status)?'unavailable':'failed';
    error.value=state.value==='failed'?(cause.message || '缩略图加载失败，请重试。'):'';
    if(image.value) URL.revokeObjectURL(image.value);image.value='';
    if(state.value==='denied')emit('invalidated');
  } finally { if(current===epoch)waiting.value=false; }
}
function restart(retry=false) { started=Date.now(); void load(retry); }
function resume() { if(active() && !image.value && !['unavailable','unsupported','denied'].includes(state.value))restart(); else if(!active()){clearTimeout(timer);controller?.abort();} }
watch(() => [props.identityKey,props.metadata?.attachmentId,props.metadata?.signature,props.metadata?.status,props.hasPrototype], () => {
  release();state.value=props.metadata?.status || 'unavailable';error.value=props.metadata?.error || '';started=Date.now();
  if(!['unavailable','unsupported'].includes(state.value))void load();
}, { immediate:true });
watch([visible,()=>props.suspended],resume);
onMounted(() => {
  observer=new IntersectionObserver(entries=>{visible.value=entries.some(entry=>entry.isIntersecting);},{rootMargin:'160px'});observer.observe(root.value);
  document.addEventListener('visibilitychange',resume);
});
onBeforeUnmount(()=>{release();observer?.disconnect();document.removeEventListener('visibilitychange',resume);});
</script>
<template>
  <div ref="root" class="project-homepage" :aria-busy="waiting">
    <button type="button" class="project-homepage-open" :aria-label="`预览 ${name}`" :disabled="suspended" @click="emit('open')">
      <img v-if="image" :src="image" :alt="`${name} 的首页缩略图`" width="720" height="450" @error="release();state='failed';error='缩略图图片无法显示，请重试。'"/>
      <span v-else class="project-homepage-placeholder"><Image :size="30" aria-hidden="true"/><span>{{ message }}</span></span>
    </button>
    <span v-if="error" class="project-homepage-error" :title="error">{{ error }}</span>
    <button v-if="hasPrototype && (state==='failed' || ['missing','queued','rendering'].includes(state) && !waiting && paused)" type="button" class="project-homepage-retry" :disabled="waiting || suspended" @click.stop="restart(state==='failed')"><RotateCcw :size="13" aria-hidden="true"/>{{ state==='failed'?'重试缩略图':'检查生成状态' }}</button>
  </div>
</template>
<style scoped>
.project-homepage{position:relative;aspect-ratio:8/5;background:var(--mj-surface-weak,#f8fafc);border-bottom:1px solid var(--mj-border,#e2e8f0);overflow:hidden}
.project-homepage-open{display:block;width:100%;height:100%;padding:0;border:0;background:none;cursor:pointer;color:var(--mj-muted,#64748b)}
.project-homepage-open:focus-visible{outline:2px solid var(--mj-primary,#2563eb);outline-offset:-3px}
.project-homepage img{display:block;width:100%;height:100%;object-fit:contain;background:white}
.project-homepage-placeholder{display:flex;flex-direction:column;align-items:center;justify-content:center;gap:12px;height:100%;font-size:12px}
.project-homepage-error{position:absolute;bottom:40px;left:12px;right:12px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;font-size:12px;color:var(--mj-danger,#dc2626);background:var(--mj-surface,#fff)}
.project-homepage-retry{position:absolute;bottom:10px;left:50%;transform:translateX(-50%);display:flex;align-items:center;gap:5px;white-space:nowrap;border:1px solid var(--mj-border,#e2e8f0);border-radius:6px;background:var(--mj-surface,#fff);color:var(--mj-primary,#2563eb);padding:5px 9px;font-size:12px;cursor:pointer}
</style>
