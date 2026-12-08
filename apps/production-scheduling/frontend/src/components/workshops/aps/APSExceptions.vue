<script setup>
import {computed} from 'vue';
import {TriangleAlert} from '@lucide/vue';
import ProcurementDisabledHint from '../../procurement/ProcurementDisabledHint.vue';
import WorkbenchPagination from '../../procurement/WorkbenchPagination.vue';
import APSMetricStrip from './APSMetricStrip.vue';
import {shops,hours} from './aps-domain.js';
const props=defineProps({result:Object,loading:Boolean,context:Object});const emit=defineEmits(['page','action']);
const metrics=computed(()=>[
 {label:'人工异常',value:props.result.total||0,icon:'plans',note:'当前查询范围的全部人工记录'},
 {label:'本页待处理',value:props.result.items.filter(x=>x.status!=='closed').length,icon:'hours',tone:'amber',note:'包含待处理与处理中'},
 {label:'当前任务页风险',value:props.result.detected?.length||0,icon:'risk',tone:'red',note:'系统风险随真实生产事实更新'},
 {label:'窗口超载车间日',value:props.result.capacity?.length||0,icon:'load',tone:'red',note:'共享产能占用超出可用人时'}
]);
const kinds={production:'生产反馈',material:'材料',delivery:'交期',capacity:'产能',quality:'质量',staff:'人员'};
</script>
<template>
 <div class="aps-view-body aps-view-scroll">
  <APSMetricStrip :items="metrics"/>
  <div class="aps-two-columns aps-risk-columns">
   <section class="aps-panel" aria-label="任务风险预警"><header class="aps-panel-head"><div><h2>任务风险预警</h2><p>当前任务页 · {{result.taskPage?.page||1}} / {{result.taskPage?.totalPages||1}}</p></div><span class="aps-tag aps-tag-amber">{{result.detected?.length||0}} 项风险</span></header><div class="aps-risk-feed"><article v-for="x in result.detected" :key="x.id" class="aps-risk-item"><span class="aps-risk-icon"><TriangleAlert :size="16"/></span><strong>{{x.title}}</strong><button class="pm-button pm-small" @click="emit('action','risk-detail',x)">查看任务</button></article><p v-if="!result.detected?.length" class="aps-empty">当前任务页未发现上述风险。</p></div><div class="aps-risk-pagination"><span>系统风险按任务页独立浏览</span><div class="aps-actions"><ProcurementDisabledHint :disabled="result.taskPage?.page<=1" reason="已到当前任务分页边界，请选择其他任务页。"><button class="pm-button pm-small" :disabled="result.taskPage?.page<=1" @click="emit('action','risk-page',{page:result.taskPage.page-1})">上一任务页</button></ProcurementDisabledHint><ProcurementDisabledHint :disabled="result.taskPage?.page>=result.taskPage?.totalPages" reason="已到当前任务分页边界，请选择其他任务页。"><button class="pm-button pm-small" :disabled="result.taskPage?.page>=result.taskPage?.totalPages" @click="emit('action','risk-page',{page:result.taskPage.page+1})">下一任务页</button></ProcurementDisabledHint></div></div></section>
   <section class="aps-panel" aria-label="时间窗内超载"><header class="aps-panel-head"><div><h2>时间窗内超载</h2><p>全部任务共同占用实体产能。</p></div><span class="aps-tag aps-tag-red">{{result.capacity?.length||0}} 车间日</span></header><div class="aps-risk-feed"><article v-for="x in result.capacity" :key="x.workshop+x.date" class="aps-risk-item"><span class="aps-risk-icon"><TriangleAlert :size="16"/></span><div><strong>{{shops[x.workshop]}}</strong><small>{{x.date}} · {{hours(x.used)}} / {{hours(x.available)}} 人时</small></div><button class="pm-button pm-small" @click="emit('action','capacity-locate',x)">查看排程</button></article><p v-if="!result.capacity?.length" class="aps-empty">当前时间窗没有已知工时超载。</p></div></section>
  </div>
  <section class="aps-panel" aria-label="人工异常记录"><header class="aps-panel-head"><div><h2>人工异常记录</h2><p>保留负责人、每次处理说明及关闭原因。</p></div><button class="pm-button pm-primary" @click="emit('action','exception',null)">登记异常</button></header><div class="aps-scroll" tabindex="0" aria-label="人工生产异常表"><table class="aps-table aps-exceptions-table"><thead><tr><th>异常信息</th><th>类型</th><th>关联车间</th><th>负责人</th><th>状态</th><th>最新处理</th><th>操作</th></tr></thead><tbody><tr v-for="x in result.items" :key="x.id"><td><strong>{{x.title}}</strong></td><td>{{kinds[x.kind]||x.kind}}</td><td>{{context.resources.find(r=>r.id===x.resourceId)?.name||'—'}}</td><td>{{x.ownerName||'未指派'}}</td><td><span class="aps-tag" :class="x.status==='closed'?'aps-tag-green':x.status==='processing'?'aps-tag-blue':'aps-tag-amber'">{{({open:'待处理',processing:'处理中',closed:'已关闭'})[x.status]}}</span></td><td>{{x.notes?.at(-1)?.note||'—'}}</td><td><button class="pm-button pm-small" @click="emit('action','exception',x)">处理／查看历史</button></td></tr></tbody></table><p v-if="!result.items?.length" class="aps-empty">暂无人工异常。</p></div><WorkbenchPagination :result="result" :loading="loading" @change="emit('page',$event)"/></section>
  <p class="aps-notice">关闭人工异常不会修改任务或产能事实。请在对应业务入口完成处理，再核对相关排程。</p>
 </div>
</template>
