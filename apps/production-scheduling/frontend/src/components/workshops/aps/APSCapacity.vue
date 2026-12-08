<script setup>
import {computed,ref} from 'vue';
import APSMetricStrip from './APSMetricStrip.vue';
import {shops,hours,weekLoad,loadRate} from './aps-domain.js';
const props=defineProps({result:Object});const emit=defineEmits(['action']);const weekly=ref(false);
const rows=computed(()=>weekly.value?weekLoad(props.result.items||[]):props.result.items||[]);
const dates=computed(()=>[...new Set(rows.value.map(x=>x.date))]);
const totals=computed(()=>{const values=props.result.items||[];return {available:values.reduce((n,x)=>n+(x.confirmed?Number(x.available):0),0),used:values.reduce((n,x)=>n+Number(x.used),0),over:values.filter(x=>x.confirmed&&x.overloaded).length,unknown:values.reduce((n,x)=>n+Number(x.unknown),0)};});
const metrics=computed(()=>[
 {label:'窗口可用产能',value:hours(totals.value.available),unit:'人时',icon:'hours',note:'仅已确认产能，含覆盖及借调'},
 {label:'全部任务占用',value:hours(totals.value.used),unit:'人时',icon:'load',tone:'green',note:'包含当前筛选之外的任务'},
 {label:'超载车间日',value:totals.value.over,icon:'risk',tone:'red',note:'占用人时超过当日可用产能'},
 {label:'未计量任务日',value:totals.value.unknown,icon:'calendar',tone:'amber',note:'按每天计数，不视作零工时'}
]);
const ranking=computed(()=>Object.entries(shops).map(([code,name])=>{const rs=(props.result.items||[]).filter(x=>x.workshop===code);const used=rs.reduce((n,x)=>n+Number(x.used),0),available=rs.reduce((n,x)=>n+Number(x.available),0);const confirmed=rs.length>0&&rs.every(x=>x.confirmed);return {code,name,used,available,confirmed,rate:confirmed?loadRate(used,available):null};}).sort((a,b)=>(b.rate??Infinity)-(a.rate??Infinity)||a.code.localeCompare(b.code)));
function cell(code,date){return rows.value.find(x=>x.workshop===code&&x.date===date);}
function tone(value){if(!value||!value.confirmed)return 'is-unknown';if(value.overloaded)return 'is-over';const rate=loadRate(value.used,value.available);return !Number(value.used)?'is-idle':rate>=60?'is-high':'is-normal';}
const percent=value=>value===null?'无可用产能':value+'%';
</script>
<template>
 <div class="aps-view-body aps-view-scroll">
  <APSMetricStrip :items="metrics"/>
  <div class="aps-capacity-layout">
   <section class="aps-panel aps-capacity-matrix"><header class="aps-panel-head"><div><h2>车间产能负荷热力图</h2><p>人时占用／可用；筛选只改变选中任务占用。</p></div><div class="aps-segmented" aria-label="负荷汇总粒度"><button type="button" :aria-pressed="!weekly" @click="weekly=false">日</button><button type="button" :aria-pressed="weekly" @click="weekly=true">周</button></div></header>
    <div class="aps-scroll" tabindex="0" aria-label="产能负荷矩阵"><table class="aps-table aps-load-table"><thead><tr><th>实体车间</th><th v-for="date in dates" :key="date">{{date.slice(5)}}{{weekly?' 当周':''}}</th></tr></thead><tbody><tr v-for="(name,code) in shops" :key="code"><th>{{name}}</th><td v-for="date in dates" :key="date" :class="tone(cell(code,date))"><button class="aps-load-cell" :aria-label="`${name} ${date}，占用 ${hours(cell(code,date)?.used)}，可用 ${cell(code,date)?.confirmed?hours(cell(code,date)?.available)+' 人时':'未配置，无法评估'}，定位甘特`" @click="emit('action','capacity-locate',{workshop:code,date})"><strong>{{cell(code,date)?.confirmed?percent(loadRate(cell(code,date)?.used,cell(code,date)?.available)):'未配置'}}</strong><span>{{hours(cell(code,date)?.used)}} / {{cell(code,date)?.confirmed?hours(cell(code,date)?.available):'—'}}</span><small>{{cell(code,date)?.confirmed&&cell(code,date)?.overloaded?'超载 · ':''}}选中 {{hours(cell(code,date)?.selected)}}</small><small>未计量 {{cell(code,date)?.unknown||0}}{{weekly?' 任务日':' 条'}}</small></button></td></tr></tbody></table></div>
    <footer class="aps-legend aps-panel-foot"><span><i class="is-normal"></i>低负荷</span><span><i class="is-high"></i>中高负荷 ≥60%</span><span><i class="is-over"></i>超载</span><span><i class="is-idle"></i>空闲</span><span>未配置产能不评估负荷</span></footer>
   </section>
   <aside class="aps-panel aps-capacity-ranking" aria-label="资源占用排行"><header class="aps-panel-head"><h2>资源占用排行</h2><span class="aps-tag aps-tag-amber">窗口占用</span></header><div class="aps-panel-content"><div v-for="r in ranking" :key="r.code" class="aps-workload"><div class="aps-section-actions"><strong>{{r.name}}</strong><span>{{r.confirmed?percent(r.rate):'未配置，无法评估'}}</span></div><div class="aps-progress" :class="{'is-over':r.confirmed&&(r.rate===null||r.rate>100),'is-high':r.confirmed&&r.rate>=60}"><span :style="{width:(r.confirmed?Math.min(100,r.rate??100):0)+'%'}"></span></div><p>{{hours(r.used)}} / {{r.confirmed?hours(r.available):'—'}} 人时</p></div><p class="aps-notice">周期负荷率 = 窗口总占用 ÷ 窗口可用产能。未计量任务另列；点击热力格可定位相关任务。</p><div class="aps-actions"><button class="pm-button pm-small" @click="emit('action','navigate-view','allocation')">资源调配</button><button class="pm-button pm-small" @click="emit('action','navigate-view','gantt')">查看甘特图</button></div></div></aside>
  </div>
 </div>
</template>
