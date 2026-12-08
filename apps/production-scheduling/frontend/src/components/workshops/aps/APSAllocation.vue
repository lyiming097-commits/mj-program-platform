<script setup>
import {computed} from 'vue';
import {ArrowRight} from '@lucide/vue';
import WorkbenchPagination from '../../procurement/WorkbenchPagination.vue';
import APSMetricStrip from './APSMetricStrip.vue';
import {hours} from './aps-domain.js';
const props=defineProps({context:Object,result:Object,loading:Boolean});const emit=defineEmits(['action','page']);
const resourceName=id=>props.context.resources.find(r=>r.id===id)?.name||'—';
const metrics=computed(()=>[
 {label:'借调记录',value:props.result.total||0,icon:'plans',note:'全部借调及撤销记录'},
 {label:'本页生效记录',value:props.result.items.filter(x=>!x.cancelled).length,icon:'check',tone:'green',note:'按各自日期范围调整产能'},
 {label:'本页已撤销',value:props.result.items.filter(x=>x.cancelled).length,icon:'calendar',tone:'amber',note:'保留原记录，不再计入产能'},
 {label:'共享实体车间',value:props.context.resources.length,icon:'people',note:'双方等额增减借调人时'}
]);
</script>
<template>
 <div class="aps-view-body">
  <APSMetricStrip :items="metrics"/>
  <section class="aps-panel aps-table-area" aria-label="车间借调记录">
   <header class="aps-panel-head"><div><h2>跨车间资源调配</h2><p>借调双方增减相同人时；不能超额借出，也不能再次转借借入人数。</p></div><div class="aps-actions"><slot name="actions"/><button class="pm-button pm-primary" @click="emit('action','transfer',null)">新增借调</button></div></header>
   <div class="aps-scroll" tabindex="0" aria-label="跨车间借调表"><table class="aps-table aps-allocation-table"><thead><tr><th>调出车间</th><th>调入车间</th><th>借调日期</th><th>人数／每日工时</th><th>每日调配人时</th><th>原因</th><th>状态</th><th>操作</th></tr></thead><tbody><tr v-for="x in result.items" :key="x.id"><td><strong>{{resourceName(x.sourceId)}}</strong></td><td><span class="aps-transfer-target"><ArrowRight :size="14"/>{{resourceName(x.targetId)}}</span></td><td class="aps-nowrap">{{x.start}}<small>至 {{x.end}}</small></td><td>{{x.staff}} 人 × {{hours(x.dailyHours)}} 小时</td><td class="aps-number">{{hours(Number(x.staff)*Number(x.dailyHours))}}</td><td>{{x.reason}}</td><td><span class="aps-tag" :class="x.cancelled?'aps-tag-gray':'aps-tag-green'">{{x.cancelled?'已撤销':'生效'}}</span></td><td><button class="pm-button pm-small" @click="emit('action','transfer',x)">修改／撤销</button></td></tr></tbody></table><p v-if="!result.items?.length" class="aps-empty">暂无借调记录。</p></div>
   <p class="aps-panel-foot">保存前可预览双方可用人时和超载影响；保存时重新校验人数、日历及版本。</p>
   <WorkbenchPagination :result="result" :loading="loading" @change="emit('page',$event)"/>
  </section>
 </div>
</template>
