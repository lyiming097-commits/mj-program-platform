<script setup>
import { computed } from 'vue';
import { Check } from '@lucide/vue';
import { nodeState, projectDate } from '@/presalesProjectDetail';
import { tableScrollEvents, tableClick } from '@/presalesTableScroll';
const props=defineProps({nodes:{type:Array,default:()=>[]},selectedKey:String,platformView:Boolean});
const emit=defineEmits(['select']);
// Compatibility topology for APIs predating dependsOn; matches workflow_rules.py.
const topology={
 'early-approval':[1,1,[]], 'early-plan':[2,0,['early-approval']], 'budget-match':[2,2,['early-approval']],
 'project-filing':[3,2,['budget-match']], 'early-plan-result':[4,1,['early-plan','project-filing']], 'late-approval':[5,1,['early-plan-result']],
 'late-plan':[6,0,['late-approval']], 'device-plan':[6,2,['late-approval']], 'budget':[7,0,['late-plan']], 'device-budget':[7,2,['device-plan']],
 'cost-control':[8,0,['budget']], 'device-cost-control':[8,2,['device-budget']], 'rendering':[9,0,['cost-control']], 'tender-plan':[9,2,['device-cost-control']],
 'layout':[10,0,['rendering']], 'bid-prep':[10,2,['tender-plan']], 'construction-result':[11,1,['layout','bid-prep']], 'construction':[12,1,['construction-result']], 'project-end':[13,1,['construction']]
};
const layout=computed(()=>props.platformView ? {column:132,lane:80,cardWidth:112,cardHeight:136} : {column:138,lane:60,cardWidth:114,cardHeight:84});
const canvas=computed(()=>({width:12*layout.value.column+layout.value.cardWidth+16,height:2*layout.value.lane+layout.value.cardHeight+24}));
const canvasStyle=computed(()=>({width:canvas.value.width+'px',height:canvas.value.height+'px','--flow-card-width':layout.value.cardWidth+'px','--flow-card-height':layout.value.cardHeight+'px'}));
const started=node=>projectDate(node.actualStartAt) || (node.status==='pending' ? '尚未开始' : '未记录');
const placed=computed(()=>props.nodes.filter(n=>topology[n.nodeKey]).map(node=>{const [column,lane,dependencies]=topology[node.nodeKey];return {node,key:node.nodeKey,x:(column-1)*layout.value.column+8,y:lane*layout.value.lane+12,deps:node.dependsOn || dependencies};}));
const other=computed(()=>props.nodes.filter(n=>!topology[n.nodeKey]));
const edges=computed(()=>placed.value.flatMap(to=>to.deps.map(key=>{const from=placed.value.find(n=>n.key===key);if(!from)return null;const center=layout.value.cardHeight/2;const x=from.x+layout.value.cardWidth,y=from.y+center,tx=to.x,ty=to.y+center,m=(x+tx)/2;return {key:`${key}-${to.key}`,path:`M${x},${y} H${m} V${ty} H${tx}`};}).filter(Boolean)));
</script>
<template>
 <div class="as-real-flow-scroll" :class="{'as-platform-flow':platformView}" role="region" aria-label="并行售前流程图，可横向滚动" tabindex="0" v-on="tableScrollEvents" @click.capture="platformView && tableClick($event)">
  <div v-if="placed.length" class="as-real-flow-canvas" :style="canvasStyle">
   <svg aria-hidden="true" :width="canvas.width" :height="canvas.height"><defs><marker id="as-presales-flow-arrow" markerWidth="6" markerHeight="6" refX="5" refY="3" orient="auto"><path d="M0,0 L6,3 L0,6" fill="#94a3b8" /></marker></defs><path v-for="edge in edges" :key="edge.key" :data-dependency="edge.key" :d="edge.path" fill="none" stroke="#cbd5e1" stroke-width="1.5" marker-end="url(#as-presales-flow-arrow)" /></svg>
   <button class="as-real-flow-node" v-for="item in placed" :key="item.key" type="button" :style="{left:item.x+'px',top:item.y+'px'}" :data-node-key="item.key" :data-status="item.node.enabled===false?'disabled':item.node.status" :aria-label="`${item.node.sequence}. ${item.node.name}`" :aria-pressed="selectedKey===item.key" @click="emit('select',item.node)"><span v-if="platformView" class="as-real-flow-node-heading"><small :class="{'is-complete':item.node.status==='completed' && item.node.enabled!==false}"><Check v-if="item.node.status==='completed' && item.node.enabled!==false" aria-hidden="true" /><template v-else>{{ item.node.sequence }}</template></small><strong :title="item.node.name"><span>{{ item.node.name }}</span></strong></span><template v-else><small>{{ item.node.sequence }}</small><strong>{{ item.node.name }}</strong></template><span v-if="platformView && item.node.taskCount!==undefined" class="as-node-task-count" :aria-label="`已完成 ${item.node.completedTaskCount} / ${item.node.taskCount} 项任务`">{{item.node.completedTaskCount}}/{{item.node.taskCount}} 任务</span><span class="as-real-flow-state">{{ nodeState(item.node) }}</span><template v-if="platformView"><time :datetime="item.node.actualStartAt || undefined">开始 {{ started(item.node) }}</time><time v-if="item.node.status==='completed' || item.node.actualEndAt" :datetime="item.node.actualEndAt || undefined">结束 {{ projectDate(item.node.actualEndAt) || '未记录' }}</time></template></button>
  </div>
  <div v-if="other.length" class="as-real-flow-other"><button v-for="node in other" :key="node.nodeKey" type="button" :aria-pressed="selectedKey===node.nodeKey" :aria-label="`${node.sequence}. ${node.name}`" @click="emit('select',node)">{{ node.sequence }}. {{ node.name }} · {{ nodeState(node) }}</button></div>
 </div>
 <p class="as-real-flow-caption">连线表示节点依赖；上下两路可并行推进。节点状态以系统记录为准。</p>
</template>
<style scoped>
.as-real-flow-scroll { max-width:100%; overflow:auto; scrollbar-width:thin; background:#f8fafc; border:1px solid var(--as-border); border-radius:6px; }
.as-real-flow-canvas { position:relative; width:1800px; height:230px; }
.as-real-flow-canvas svg { position:absolute; inset:0; pointer-events:none; }
.as-real-flow-canvas button { position:absolute; display:flex; flex-direction:column; gap:5px; width:var(--flow-card-width); height:var(--flow-card-height); padding:9px; border:1px solid #cbd5e1; border-radius:6px; background:white; text-align:left; color:var(--as-text); cursor:pointer; }
.as-real-flow-canvas strong { font-size:12px; font-weight:550; }.as-real-flow-canvas small,.as-real-flow-canvas span { font-size:11px; color:var(--as-muted); }
.as-real-flow-canvas [data-status="active"] { border-color:#93c5fd; background:#eff6ff; }.as-real-flow-canvas [data-status="active"] span { color:#2563eb; }
.as-real-flow-canvas [data-status="completed"] { border-color:#a7d8bc; background:#f0fdf4; }.as-real-flow-canvas [data-status="completed"] span { color:#15803d; }
.as-real-flow-canvas [data-status="disabled"] { background:#f1f5f9; color:#94a3b8; }
.as-real-flow-canvas [aria-pressed="true"] { outline:2px solid var(--as-primary); outline-offset:2px; }
.as-real-flow-other { display:flex; flex-wrap:wrap; gap:8px; padding:12px; }.as-real-flow-other button { border:1px solid var(--as-border); padding:10px; background:white; border-radius:6px; }
.as-real-flow-caption { margin:10px 0 0; color:var(--as-muted); font-size:12px; }
/* Desktop card metrics and content alignment share the same geometry as the dependency edges. */
.as-platform-flow { --flow-number-size:24px; --flow-content-gap:4px; --flow-success:#15803d; --flow-success-soft:#f0fdf4; --flow-success-border:#a7d8bc; }
.as-platform-flow .as-real-flow-canvas button { box-sizing:border-box; align-items:center; justify-content:center; gap:var(--flow-content-gap); padding:8px 6px; text-align:center; border-radius:8px; }
.as-platform-flow .as-real-flow-node-heading { display:flex; flex-direction:column; align-items:center; gap:var(--flow-content-gap); min-width:0; width:100%; }
.as-platform-flow .as-real-flow-node-heading small { display:grid; place-items:center; width:var(--flow-number-size); height:var(--flow-number-size); flex:none; border-radius:50%; font-size:11px; line-height:1; background:var(--as-soft); color:var(--as-muted); }
.as-platform-flow .as-real-flow-node-heading small.is-complete { background:var(--flow-success); color:white; }
.as-platform-flow .as-real-flow-node-heading small svg { position:static; width:16px; height:16px; }
.as-platform-flow .as-real-flow-node-heading strong { display:flex; align-items:center; justify-content:center; width:100%; min-height:32px; margin:0; font-size:12px; font-weight:600; line-height:16px; }
.as-platform-flow .as-real-flow-node-heading strong > span { display:-webkit-box; -webkit-box-orient:vertical; -webkit-line-clamp:2; overflow:hidden; max-width:100%; font:inherit; color:inherit; overflow-wrap:anywhere; }
.as-platform-flow .as-real-flow-state { padding:1px 6px; border:1px solid var(--as-border); border-radius:4px; font-size:11px; line-height:16px; max-width:100%; box-sizing:border-box; background:var(--as-soft); color:var(--as-muted); }
.as-platform-flow time { font-size:11px; line-height:14px; white-space:nowrap; color:var(--as-muted); }
.as-platform-flow [data-status="active"],.as-platform-flow [data-status="in_progress"] { border-color:#93c5fd; background:var(--ps-blue-soft); }
.as-platform-flow :is([data-status="active"],[data-status="in_progress"]) :is(.as-real-flow-state,.as-real-flow-node-heading small) { color:var(--as-primary); background:var(--ps-blue-soft); border-color:#bfdbfe; }
.as-platform-flow [data-status="completed"] { border-color:var(--flow-success-border); background:var(--flow-success-soft); }
.as-platform-flow [data-status="completed"] .as-real-flow-state { color:var(--flow-success); background:var(--flow-success-soft); border-color:var(--flow-success-border); }
.as-platform-flow [data-status="disabled"] { background:var(--as-soft); color:var(--as-muted); border-style:dashed; }
.as-platform-flow [data-status="disabled"] :is(strong,time,.as-real-flow-state) { color:var(--as-muted); }
.as-platform-flow [aria-pressed="true"] { border-color:var(--as-primary); outline:2px solid var(--as-primary); outline-offset:2px; }
.as-platform-flow .as-node-task-count{position:absolute;right:4px;top:-9px;font-size:10px;border:1px solid var(--as-border);border-radius:8px;background:white;padding:0 4px;line-height:14px;color:var(--as-primary)}
.as-platform-flow button:focus-visible { box-shadow:0 0 0 6px var(--ps-blue-soft); }
</style>
