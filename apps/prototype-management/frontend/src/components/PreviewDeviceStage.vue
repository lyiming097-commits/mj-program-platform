<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue';
import { deviceViewport, validSavedViewport } from '../ui/preview-device.js';
const props=defineProps({settings:{type:Object,required:true},fixedViewport:Object});
const emit=defineEmits(['metrics']);
const root=ref(null),available=ref({width:0,height:0});
// Keep presentation metrics together; iframe layout sizes never include the frame.
const metrics={inset:16,frame:10};
const layout=computed(()=>{
  const fixed=validSavedViewport(props.fixedViewport),preset=fixed?props.fixedViewport:deviceViewport(props.settings);
  const mobile=!fixed&&props.settings.mode==='mobile',padding=preset?metrics.inset:0,frame=mobile?metrics.frame:0;
  const width=preset?.width||available.value.width,height=preset?.height||available.value.height;
  const outerWidth=width+frame*2,outerHeight=height+frame*2;
  const fit=fixed||props.settings.scaleMode!=='actual';
  const scale=preset&&fit?Math.max(.001,Math.min(1,(available.value.width-padding*2)/outerWidth,(available.value.height-padding*2)/outerHeight)):1;
  const scaledWidth=outerWidth*scale,scaledHeight=outerHeight*scale;
  return {width,height,scale,mobile,frame,spaceWidth:Math.max(available.value.width,scaledWidth+padding*2),spaceHeight:Math.max(available.value.height,scaledHeight+padding*2),x:Math.max(padding,(available.value.width-scaledWidth)/2),y:Math.max(padding,(available.value.height-scaledHeight)/2)};
});
let observer,raf;
watch(root,element=>{
  observer?.disconnect();if(!element)return;
  observer=new ResizeObserver(()=>{const width=element.clientWidth,height=element.clientHeight;if(width>0&&height>0)available.value={width,height};});observer.observe(element);
},{flush:'post'});
watch(layout,async value=>{
  emit('metrics',{width:value.width,height:value.height,scale:value.scale});
  await nextTick();cancelAnimationFrame(raf);
  raf=requestAnimationFrame(()=>window.dispatchEvent(new Event('prototype-preview-viewport-change')));
},{immediate:true});
onBeforeUnmount(()=>{observer?.disconnect();cancelAnimationFrame(raf);});
</script>
<template>
  <div ref="root" class="preview-device-stage" :class="{'is-fixed':fixedViewport}" :style="{background:settings.background}" data-preview-device-stage>
    <div class="preview-device-space" :style="{width:`${layout.spaceWidth}px`,height:`${layout.spaceHeight}px`}">
      <div class="preview-device-frame" :class="[layout.mobile?'is-mobile':'is-desktop',`frame-${settings.frameColor}`]" :style="{left:`${layout.x}px`,top:`${layout.y}px`,width:`${layout.width}px`,height:`${layout.height}px`,padding:`${layout.frame}px`,transform:`scale(${layout.scale})`}">
        <div class="preview-device-viewport" data-preview-capture-surface :style="{width:`${layout.width}px`,height:`${layout.height}px`}"><slot/></div>
      </div>
    </div>
  </div>
</template>
<style scoped>
.preview-device-stage{position:absolute;inset:0;overflow:auto;overscroll-behavior:contain;min-width:0;min-height:0}
.preview-device-space{position:relative;overflow:hidden;min-width:100%;min-height:100%}
.preview-device-frame{position:absolute;box-sizing:content-box;transform-origin:top left}
.preview-device-frame.is-mobile{border-radius:28px;background:var(--device-frame-color);box-shadow:0 0 0 1px #0f172a26,0 8px 24px #0f172a1a}
.frame-black{--device-frame-color:#171717}.frame-white{--device-frame-color:#fff}.frame-silver{--device-frame-color:#cbd5e1}
.preview-device-viewport{position:relative;overflow:hidden;background:var(--mj-surface,#fff)}
.preview-device-viewport :deep(iframe){display:block;width:100%;height:100%;border:0;background:var(--mj-surface,#fff)}
</style>
