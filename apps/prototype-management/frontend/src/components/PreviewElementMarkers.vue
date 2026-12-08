<script setup>
import { computed, onMounted, onBeforeUnmount, ref, watch, nextTick } from 'vue';
import { validMarkerColor } from '../ui/preview-marker-authors.js';
const props=defineProps({positions:Array,surface:Function,locked:Boolean});
const emit=defineEmits(['activate','dismiss']);
const bounds=ref(null),root=ref(null),portal=ref(null);
let observer,raf=0,dismissClick=false;
function update(){
  raf=0;const element=props.surface?.();
  if(!element?.isConnected){bounds.value=null;return;}
  portal.value=element.closest('.prototype-preview-content');
  const r=element.getBoundingClientRect(),sx=r.width/(element.offsetWidth||1),sy=r.height/(element.offsetHeight||1);
  const clip=element.closest('.prototype-preview-content')?.getBoundingClientRect()||r;
  bounds.value={x:r.x+element.clientLeft*sx,y:r.y+element.clientTop*sy,width:element.clientWidth*sx,height:element.clientHeight*sy,sx,sy,clip};
}
function schedule(){if(!raf)raf=requestAnimationFrame(update);}
const style=computed(()=>{
  const b=bounds.value;if(!b)return {};
  return {left:`${b.x}px`,top:`${b.y}px`,width:`${b.width}px`,height:`${b.height}px`,clipPath:`inset(${Math.max(0,b.clip.top-b.y)}px ${Math.max(0,b.x+b.width-b.clip.right)}px ${Math.max(0,b.y+b.height-b.clip.bottom)}px ${Math.max(0,b.clip.left-b.x)}px)`};
});
function pinStyle(item){
  const b=bounds.value,r=item.rect,c=item.clip;
  return {left:`${r.x*b.sx}px`,top:`${r.y*b.sy}px`,width:`${r.width*b.sx}px`,height:`${r.height*b.sy}px`,clipPath:`inset(${Math.max(0,c.y-r.y)*b.sy}px ${Math.max(0,r.x+r.width-c.x-c.width)*b.sx}px ${Math.max(0,r.y+r.height-c.y-c.height)*b.sy}px ${Math.max(0,c.x-r.x)*b.sx}px)`,background:validMarkerColor(item.marker.color)};
}
function focus(id){const button=[...(root.value?.querySelectorAll('button')||[])].find(node=>!id||node.dataset.markerId===id);button?.focus({preventScroll:true});return !!button;}
function activate(item){if(dismissClick||props.locked)emit('dismiss');else emit('activate',item);dismissClick=false;}
watch(()=>props.positions,async()=>{await nextTick();update();});
onMounted(()=>{observer=new ResizeObserver(schedule);const element=props.surface?.();if(element)observer.observe(element);if(element?.parentElement)observer.observe(element.parentElement);window.addEventListener('prototype-preview-viewport-change',schedule);window.addEventListener('resize',schedule);window.addEventListener('scroll',schedule,true);update();});
onBeforeUnmount(()=>{observer?.disconnect();cancelAnimationFrame(raf);window.removeEventListener('prototype-preview-viewport-change',schedule);window.removeEventListener('resize',schedule);window.removeEventListener('scroll',schedule,true);});
defineExpose({focus});
</script>
<template>
  <Teleport :to="portal || 'body'" :disabled="!portal">
  <div v-if="bounds" ref="root" class="preview-element-markers" :style="style" aria-label="原型标注">
    <button v-for="item in positions" :key="item.id" type="button" class="preview-element-pin" :class="{submitted:item.marker.submitted}" :style="pinStyle(item)" :data-marker-id="item.id"
      :aria-label="item.marker.label || `查看标注 ${item.marker.number}`" :title="item.marker.label || `查看标注 ${item.marker.number}`"
      :aria-disabled="locked" :tabindex="locked ? -1 : 0" @pointerdown.stop="dismissClick=locked" @pointerup.stop @click.stop="activate(item)"
      @keydown="($event.key!=='Escape') && $event.stopPropagation()">{{item.marker.number}}</button>
  </div>
  </Teleport>
</template>
<style scoped>
.preview-element-markers{position:fixed;z-index:var(--mj-layer-preview-markers,155);pointer-events:none;overflow:hidden}
.preview-element-pin{position:absolute;display:flex;align-items:center;justify-content:center;box-sizing:border-box;padding:0;border:0;border-radius:50%;background:var(--mj-primary,#2563eb);color:white;font:600 12px/18px sans-serif;pointer-events:auto;cursor:pointer}
.preview-element-pin.submitted{background:#cbd5e1;color:#0f172a}
.preview-element-pin:hover{filter:brightness(.9)}.preview-element-pin:focus-visible{outline:2px solid currentColor;outline-offset:-3px}.preview-element-pin[aria-disabled="true"]{cursor:default}
</style>
