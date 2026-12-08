<script setup>
import { computed,nextTick,onBeforeUnmount,onMounted,ref,watch } from 'vue';
import { locationClip } from '../ui/annotation-location.js';
import { validMarkerColor } from '../ui/preview-marker-authors.js';
const props=defineProps({enabled:Boolean,locked:Boolean,monochrome:Boolean,surface:Function,context:Function,markers:Array});
const emit=defineEmits(['selected','escape','marker-edit']);
const bounds=ref(null),rect=ref(null),locationRect=ref(null),overlay=ref(null),message=ref('');
let drag=null,observer,highlightTimer,persistentLocation=false;
function locationGeometry(){
 const surface=props.surface?.(),r=locationRect.value;if(!r)return null;
 if(!surface?.isConnected)return {error:'原标注内容已失效，请重新定位。'};
 const b=surface.getBoundingClientRect();
 return {rect:{x:b.x+r.x*b.width,y:b.y+r.y*b.height,width:r.width*b.width,height:r.height*b.height},clip:locationClip(surface)};
}
function update(){const el=props.surface?.();if(!el||!el.isConnected){bounds.value=null;return;}const r=el.getBoundingClientRect();bounds.value={x:r.x,y:r.y,width:r.width,height:r.height};}
const style=computed(()=>{if(!bounds.value)return {};const b=bounds.value,c=props.surface?.()?.closest('.prototype-preview-content')?.getBoundingClientRect();return {left:b.x+'px',top:b.y+'px',width:b.width+'px',height:b.height+'px',clipPath:c?`inset(${Math.max(0,c.top-b.y)}px ${Math.max(0,b.x+b.width-c.right)}px ${Math.max(0,b.y+b.height-c.bottom)}px ${Math.max(0,c.left-b.x)}px)`:undefined};});
const regionStyle=r=>r?{left:r.x*100+'%',top:r.y*100+'%',width:r.width*100+'%',height:r.height*100+'%'}:{};
const boxStyle=computed(()=>regionStyle(locationRect.value || rect.value));
const visibleMarkers=computed(()=>{bounds.value;const ctx=props.context?.()||{},groups=new Map();return (props.markers||[]).filter(m=>m.kind==='region'&&m.format===ctx.format&&(ctx.format!=='pdf'||m.pageNumber===ctx.pageNumber)&&(ctx.format!=='spreadsheet'||m.sheetIndex===ctx.sheetIndex)&&(ctx.format!=='video'||Math.abs((m.time||0)-(ctx.time||0))<.25)).map(m=>{const key=JSON.stringify(m.rect),offset=groups.get(key)||0;groups.set(key,offset+1);return {...m,pinOffset:offset};});});
function editMarker(marker){if(props.locked||!bounds.value)return;const b=bounds.value,r=marker.rect;emit('marker-edit',{id:marker.id,position:{x:b.x+(r.x+r.width)*b.width+8,y:b.y+r.y*b.height}});}
function intersect(a,b){return a.right>b.left&&a.left<b.right&&a.bottom>b.top&&a.top<b.bottom;}
function textRangeAt(x,y){const pos=document.caretPositionFromPoint?.(x,y);if(pos){const r=document.createRange();r.setStart(pos.offsetNode,pos.offset);r.collapse(true);return r;}return document.caretRangeFromPoint?.(x,y);}
function nearbyText(surface,region){
 const b=surface.getBoundingClientRect(),area={left:b.x+region.x*b.width,top:b.y+region.y*b.height,right:b.x+(region.x+region.width)*b.width,bottom:b.y+(region.y+region.height)*b.height};
 const old=overlay.value?.style.visibility;if(overlay.value)overlay.value.style.visibility='hidden';let text='';
 try{const caret=textRangeAt(Math.max(1,Math.min(innerWidth-2,area.left+2)),Math.max(1,Math.min(innerHeight-2,area.top+2)));if(caret&&surface.contains(caret.startContainer)&&caret.startContainer.nodeType===Node.TEXT_NODE){const offset=Math.max(0,caret.startOffset-32);text=caret.startContainer.textContent.slice(offset,offset+200);}}finally{if(overlay.value)overlay.value.style.visibility=old||'';}
 if(!text.trim()){const walker=document.createTreeWalker(surface,NodeFilter.SHOW_TEXT);let node;while((node=walker.nextNode())&&text.length<200){const range=document.createRange();range.selectNodeContents(node);if(intersect(range.getBoundingClientRect(),area))text+=' '+node.textContent;}}
 return text.replace(/\s+/g,' ').trim().slice(0,200);
}
function locateText(surface,text){
 // Resolve the exact saved snippet only; ambiguous or absent text is never guessed.
 const walker=document.createTreeWalker(surface,NodeFilter.SHOW_TEXT);const segments=[];let value='',node;
 while((node=walker.nextNode())){if(value.length>2000000)throw new Error('文档过长，无法可靠定位文本，请对照描述查看。');const raw=node.textContent;let normalized='',offsets=[];for(let i=0;i<raw.length;i++){const char=raw[i];if(/\s/.test(char)){if(normalized.endsWith(' '))continue;normalized+=' ';}else normalized+=char;offsets.push(i);}if(!normalized.trim())continue;segments.push({node,start:value.length,end:value.length+normalized.length,offsets});value+=normalized+' ';}
 const index=value.indexOf(text);if(index<0||value.indexOf(text,index+1)!==-1)throw new Error('原文本已不存在或不能唯一定位，请对照提议描述查看。');
 const first=segments.find(s=>index>=s.start&&index<s.end),end=index+text.length-1,last=segments.find(s=>end>=s.start&&end<s.end);if(!first||!last)throw new Error('无法可靠定位原文本。');const range=document.createRange();range.setStart(first.node,first.offsets[index-first.start]);range.setEnd(last.node,last.offsets[end-last.start]+1);return range.getBoundingClientRect();
}
function cellsRect(surface,cells){const {startRow,startColumn,endRow,endColumn}=cells;const first=surface.rows[startRow]?.cells[startColumn],last=surface.rows[endRow]?.cells[endColumn];if(!first||!last)throw new Error('原表格行列已不存在。');const a=first.getBoundingClientRect(),b=last.getBoundingClientRect();return {left:a.left,top:a.top,right:b.right,bottom:b.bottom};}
function relativeBox(surface,b){const a=surface.getBoundingClientRect();return {x:Math.max(0,(b.left-a.left)/a.width),y:Math.max(0,(b.top-a.top)/a.height),width:Math.min(1,(b.right-b.left)/a.width),height:Math.min(1,(b.bottom-b.top)/a.height)};}

function point(e){const b=bounds.value;return {x:Math.max(0,Math.min(1,(e.clientX-b.x)/b.width)),y:Math.max(0,Math.min(1,(e.clientY-b.y)/b.height))};}
function down(event,handle='new'){
  if(!props.enabled||props.locked||!bounds.value)return;event.preventDefault();event.stopPropagation();clearLocation();
  const p=point(event);drag={p,handle,rect:rect.value?{...rect.value}:null};if(handle==='new')rect.value={x:p.x,y:p.y,width:.001,height:.001};overlay.value?.setPointerCapture(event.pointerId);
}
function move(event){if(!drag)return;const p=point(event),{handle,rect:r}=drag;
  if(handle==='move'&&r){rect.value={...r,x:Math.max(0,Math.min(1-r.width,r.x+p.x-drag.p.x)),y:Math.max(0,Math.min(1-r.height,r.y+p.y-drag.p.y))};return;}
  const origin=handle==='new'?drag.p:{x:handle.includes('w')?r.x+r.width:r.x,y:handle.includes('n')?r.y+r.height:r.y};
  rect.value={x:Math.min(.999,p.x,origin.x),y:Math.min(.999,p.y,origin.y),width:Math.max(.001,Math.abs(p.x-origin.x)),height:Math.max(.001,Math.abs(p.y-origin.y))};
}
function numeric(key,value){if(!rect.value)return;const n=Number(value)/100;if(!Number.isFinite(n))return;clearLocation();rect.value={...rect.value,[key]:Math.max(0,Math.min(key==='x'||key==='y'? .999:1,n))};rect.value.width=Math.max(.001,Math.min(rect.value.width,1-rect.value.x));rect.value.height=Math.max(.001,Math.min(rect.value.height,1-rect.value.y));}
function key(event){if(event.key==='Escape'){event.preventDefault();event.stopPropagation();emit('escape');return;}if(!rect.value||!event.key.startsWith('Arrow'))return;event.preventDefault();const step=(event.shiftKey?10:1)/Math.max(1,event.key==='ArrowLeft'||event.key==='ArrowRight'?bounds.value.width:bounds.value.height);const field=event.shiftKey?(event.key==='ArrowLeft'||event.key==='ArrowRight'?'width':'height'):(event.key==='ArrowLeft'||event.key==='ArrowRight'?'x':'y');numeric(field,(rect.value[field]+(event.key==='ArrowLeft'||event.key==='ArrowUp'?-step:step))*100);}
function confirm(){if(!rect.value||props.locked)return;const ctx=props.context(),surface=props.surface();let extra={};
  if(ctx.format==='text'||ctx.format==='docx')extra.text=nearbyText(surface,rect.value);
  if(ctx.format==='spreadsheet'){const area=surface.getBoundingClientRect(),r=rect.value,cells=[...surface.querySelectorAll('td')].filter(cell=>{const b=cell.getBoundingClientRect();return b.right>area.x+r.x*area.width&&b.left<area.x+(r.x+r.width)*area.width&&b.bottom>area.y+r.y*area.height&&b.top<area.y+(r.y+r.height)*area.height;});if(cells.length){const first=cells[0],last=cells.at(-1);extra.cells={startRow:first.parentElement.rowIndex,startColumn:first.cellIndex,endRow:last.parentElement.rowIndex,endColumn:last.cellIndex};}}
  emit('selected',{anchor:{schema:1,...ctx,kind:'region',rect:{...rect.value},...extra},position:{x:bounds.value.x+rect.value.x*bounds.value.width,y:bounds.value.y+rect.value.y*bounds.value.height}});
}
function clearLocation() {
  clearTimeout(highlightTimer);
  locationRect.value = null;persistentLocation=false;
}
async function locate(anchor,{signal,persistent=false}={}){
 await nextTick();signal?.throwIfAborted();update();if(!bounds.value)throw new Error('当前内容尚未就绪。');const surface=props.surface();let area=anchor.rect;
 if(anchor.text)area=relativeBox(surface,locateText(surface,anchor.text));
 if(anchor.cells)area=relativeBox(surface,cellsRect(surface,anchor.cells));
 clearLocation();persistentLocation=persistent;locationRect.value={...area};
 const parent=surface.closest('.prototype-preview-content'),b=surface.getBoundingClientRect();
 if(parent){const c=parent.getBoundingClientRect();parent.scrollBy({left:b.left+area.x*b.width-c.left-c.width/2,top:b.top+area.y*b.height-c.top-c.height/2,behavior:'instant'});}
 update();if(!persistent)highlightTimer=setTimeout(clearLocation,6000);
}
watch(()=>props.enabled,async value=>{clearLocation();if(value){await nextTick();update();props.surface?.()?.pause?.();rect.value={x:.1,y:.1,width:.5,height:.4};await nextTick();if(!props.locked)overlay.value?.focus();}else if(!props.locked)rect.value=null;},{immediate:true});
watch(()=>{const c=props.context?.()||{};return `${c.pageNumber}:${c.sheetIndex}`;},async()=>{clearLocation();await nextTick();update();const surface=props.surface?.();if(surface)observer?.observe(surface);});
watch(()=>props.markers,async()=>{await nextTick();update();},{deep:true});
onMounted(()=>{window.addEventListener('scroll',update,true);window.addEventListener('resize',update);document.addEventListener('timeupdate',update,true);observer=new ResizeObserver(update);if(props.surface?.()){observer.observe(props.surface());const container=props.surface().closest('.prototype-preview-content');if(container)observer.observe(container);}});
onBeforeUnmount(()=>{window.removeEventListener('scroll',update,true);window.removeEventListener('resize',update);document.removeEventListener('timeupdate',update,true);observer?.disconnect();clearTimeout(highlightTimer);});
defineExpose({locate,clearLocation,locationGeometry,focus:id=>{if(id){[...(overlay.value?.querySelectorAll('[data-marker-id]')||[])].find(button=>button.dataset.markerId===id)?.focus({preventScroll:true});}else if(props.enabled)overlay.value?.focus();}});
</script>
<template><Teleport to="body"><div v-if="bounds&&(enabled||rect||locationRect||visibleMarkers.length)" ref="overlay" class="preview-region-picker" :class="{'is-selecting':enabled&&!locked,'is-monochrome':monochrome}" :style="style" role="region" aria-label="选择原型区域" :tabindex="enabled?0:-1" @pointerdown="down($event)" @pointermove="move" @pointerup="drag=null" @pointercancel="drag=null" @keydown="key"><div v-for="marker in visibleMarkers" :key="marker.id" class="preview-region-marker" :style="[regionStyle(marker.rect),{'--preview-marker-color':validMarkerColor(marker.color)}]"><button type="button" class="preview-region-pin" :class="{submitted:marker.submitted}" :data-marker-id="marker.id" :style="{right:`${(marker.pinOffset%6)*28}px`,top:`${Math.floor(marker.pinOffset/6)*28}px`}" :aria-label="marker.label || `编辑注释 ${marker.number}`" :title="marker.label || `编辑注释 ${marker.number}`" :disabled="locked" @pointerdown.stop @pointerup.stop @keydown="($event.key!=='Escape') && $event.stopPropagation()" @click.stop="editMarker(marker)">{{marker.number}}</button></div><div v-if="locationRect&&!persistentLocation || !locationRect&&rect" class="preview-region-box" :class="{'is-location': locationRect}" :style="boxStyle" @pointerdown.stop="down($event,'move')"><button v-for="handle in ['nw','ne','sw','se']" v-if="enabled&&!locked&&!locationRect" :key="handle" type="button" class="preview-region-handle" :class="handle" :aria-label="`调整选区${handle}`" @pointerdown.stop="down($event,handle)"/></div></div><div v-if="enabled&&!locked&&bounds" class="preview-region-controls" aria-label="选区坐标"><span>拖动框选，方向键微调，Shift 调整大小</span><label v-for="(label,key) in {x:'左',y:'上',width:'宽',height:'高'}" :key="key">{{label}}%<input type="number" min="0" max="100" step="0.1" :value="((rect?.[key]||0)*100).toFixed(1)" @input="numeric(key,$event.target.value)"/></label><button type="button" @click="emit('escape')">取消</button><button type="button" :disabled="!rect?.width||!rect?.height" @click="confirm">确认区域</button><p v-if="message" role="alert">{{message}}</p></div></Teleport></template>
<style>
.preview-region-marker{position:absolute;box-sizing:border-box;border:1px solid var(--preview-marker-color,var(--mj-primary,#2563eb));pointer-events:none;z-index:2}.preview-region-pin{--preview-marker-size:24px;position:absolute;top:0;right:0;display:flex;align-items:center;justify-content:center;width:var(--preview-marker-size);height:var(--preview-marker-size);border:0;border-radius:50%;background:var(--mj-primary,#2563eb);color:white;padding:0;font:600 12px/18px sans-serif;pointer-events:auto;cursor:pointer}.preview-region-pin.submitted{background:var(--preview-marker-color,#cbd5e1);color:#0f172a}.preview-region-pin:hover{filter:brightness(.9)}.preview-region-pin:focus-visible{outline:2px solid currentColor;outline-offset:-3px}.preview-region-pin:disabled{cursor:default}.preview-region-picker{position:fixed;z-index:155;pointer-events:none;overflow:hidden}.preview-region-picker.is-selecting{pointer-events:auto;cursor:crosshair;background:#0f172a15}.preview-region-box{position:absolute;box-sizing:border-box;border:2px solid #2563eb;background:#2563eb12;pointer-events:none}.is-selecting .preview-region-box:not(.is-location){pointer-events:auto;cursor:move}.preview-region-handle{position:absolute;width:12px;height:12px;background:white;border:2px solid #2563eb;padding:0}.preview-region-handle.nw{left:-6px;top:-6px;cursor:nw-resize}.preview-region-handle.ne{right:-6px;top:-6px;cursor:ne-resize}.preview-region-handle.sw{left:-6px;bottom:-6px;cursor:sw-resize}.preview-region-handle.se{right:-6px;bottom:-6px;cursor:se-resize}.preview-region-controls{position:fixed;left:12px;bottom:18px;z-index:160;display:flex;align-items:center;flex-wrap:wrap;gap:8px;max-width:calc(var(--prototype-desktop-width) - 400px);background:white;border:1px solid #cbd5e1;border-radius:8px;padding:10px;box-shadow:0 4px 18px #0f172a25;font-size:12px}.preview-region-controls label{display:flex;align-items:center;gap:4px}.preview-region-controls input{width:58px;font:inherit}.preview-region-controls button{font:inherit;cursor:pointer}
.preview-region-picker.is-monochrome.is-selecting{background:#17171715}.preview-region-picker.is-monochrome .preview-region-marker{border-color:#666}.preview-region-picker.is-monochrome .preview-region-box{border-color:#666;background:#66666612}.preview-region-picker.is-monochrome .preview-region-handle{border-color:#666}
</style>
