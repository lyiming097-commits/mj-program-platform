<script setup>
import {computed} from 'vue';
import {Layers, ArrowRight} from '@lucide/vue';
import ProcurementDisabledHint from '../../procurement/ProcurementDisabledHint.vue';
import WorkbenchPagination from '../../procurement/WorkbenchPagination.vue';
import APSMetricStrip from './APSMetricStrip.vue';
const props=defineProps({result:Object,loading:Boolean,plan:Object,context:Object});const emit=defineEmits(['page','action']);
const metrics=computed(()=>[
 {label:'排程方案',value:props.result.total||0,icon:'plans',note:'全部草案及发布记录'},
 {label:'当前方案状态',value:props.plan?(props.plan.status==='draft'?'草案':'已发布'):'生效计划',icon:'calendar',tone:'green',note:props.plan?.name||'选择方案查看变更'},
 {label:'当前方案任务',value:props.plan?.items.length??'—',icon:'tasks',note:'仅统计选中方案的条目'},
 {label:'本页已发布',value:props.result.items.filter(x=>x.status!=='draft').length,icon:'check',tone:'amber',note:'发布历史保留，不直接覆盖'}
]);
const steps=[['创建草案','确定方案名称和日期范围。'],['人工安排','在甘特排程逐项加入任务，安排日期并核对风险。'],['发布生效','确认后一次提交计划日期，保留发布记录与操作审计。']];
</script>
<template>
 <div class="aps-view-body aps-view-scroll">
  <APSMetricStrip :items="metrics"/>
  <div class="aps-two-columns aps-plans-layout">
   <section class="aps-panel aps-plan-list" aria-label="排程版本列表"><header class="aps-panel-head"><div><h2>排程版本列表</h2><p>选择方案查看日期变化，任务请在甘特排程逐项加入。</p></div><slot name="actions"/></header><div class="aps-panel-content"><article v-for="x in result.items" :key="x.id" class="aps-version-card" :class="{'is-selected':plan?.id===x.id}"><div class="aps-version-heading"><span class="aps-version-icon"><Layers :size="18"/></span><div><button class="pm-link aps-task-name" :aria-current="plan?.id===x.id?'true':undefined" @click="emit('action','select-plan',x)">{{x.name}}</button><p>{{x.start}} — {{x.end}}</p></div><span class="aps-tag" :class="x.status==='draft'?'aps-tag-amber':'aps-tag-green'">{{x.status==='draft'?'草案':'已发布'}}</span></div><p class="aps-caption">创建人 {{x.createdBy||'—'}}{{x.publishedAt?' · 发布于 '+x.publishedAt:''}}</p><p v-if="x.overrideReason" class="aps-caption">发布说明：{{x.overrideReason}}</p><div class="aps-actions"><button class="pm-button pm-small" @click="emit('action','select-plan',x)">查看／比较<ArrowRight :size="13"/></button></div></article><p v-if="!result.items?.length" class="aps-empty">暂无排程方案，请先创建草案。</p></div><WorkbenchPagination :result="result" :loading="loading" @change="emit('page',$event)"/></section>
   <section class="aps-panel" aria-label="方案发布流程"><header class="aps-panel-head"><h2>方案发布流程</h2><span class="aps-tag aps-tag-green">草案先行</span></header><div class="aps-panel-content"><ol class="aps-publish-flow"><li v-for="([title,note],i) in steps" :key="title"><span>{{i+1}}</span><div><h3>{{title}}</h3><p>{{note}}</p></div></li></ol><p v-if="context?.scheduling?.automaticEnabled!==true" class="aps-caption">自动排程暂时停用。请在甘特排程手动安排日期，确认后发布生效。</p><p class="aps-notice">草案不影响执行。已发布历史不可修改；查看历史不会改变报工、交接或库存事实。</p><div class="aps-actions"><ProcurementDisabledHint v-if="context?.scheduling?.automaticEnabled===true" :disabled="!plan||plan.status!=='draft'" reason="请先选择一个草案。"><button class="pm-button" :disabled="!plan||plan.status!=='draft'" @click="emit('action','auto')">自动补排当前方案</button></ProcurementDisabledHint><button class="pm-button" @click="emit('action','navigate-view','gantt')">前往甘特排程</button></div></div></section>
  </div>
  <section v-if="plan" aria-label="方案比较" class="aps-panel aps-comparison"><header class="aps-panel-head"><div><h2>{{plan.name}} · {{plan.status==='draft'?'草案':'已发布'}}</h2><p>共 {{plan.items.length}} 条任务，日期变化如下。</p></div><span class="aps-tag aps-tag-blue">方案比较</span></header><div class="aps-scroll" tabindex="0" aria-label="方案日期变化表"><table class="aps-table"><thead><tr><th>任务</th><th>原日期</th><th>方案日期</th><th>优先级／锁定</th></tr></thead><tbody><tr v-for="item in plan.items" :key="item.taskId"><td><strong>{{item.before?.name||item.before?.taskName||'任务 '+item.taskId.slice(0,8)}}</strong></td><td>{{item.before?.start||'—'}} 至 {{item.before?.end||'—'}}</td><td>{{item.start||'—'}} 至 {{item.end||'—'}}</td><td><span class="aps-tag" :class="item.priority===2?'aps-tag-red':'aps-tag-blue'">{{['普通','优先','紧急'][item.priority]}}</span><small>{{item.locked?'锁定':'未锁定'}}</small></td></tr></tbody></table><p v-if="!plan.items.length" class="aps-empty">此方案尚未加入任务。</p></div></section>
 </div>
</template>
