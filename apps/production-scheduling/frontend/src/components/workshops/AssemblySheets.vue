<script setup>
import ProcurementDisabledHint from '../procurement/ProcurementDisabledHint.vue';

import PlatformDetailDrawer from '../common/ValidatedDetailDrawer.vue';
import { computed } from 'vue';
import { FileText,X } from '@lucide/vue';
import {quantity} from '../../data/workshop-presentation.js';
import { useFilterDesktop } from '../../composables/useTableFilterDefinitions.js';
import AssemblyOrderSheetList from './AssemblyOrderSheetList.vue';
import AssemblyTaskSheetPreview from './AssemblyTaskSheetPreview.vue';
const props=defineProps({sheets:Array,order:Object,selected:Object,canEdit:Boolean,busy:Boolean,suspended:Boolean,prototypeLayout:Boolean,error:String});
const desktop=useFilterDesktop();
const compactPreview=computed(()=>desktop.value&&Boolean(props.selected));
const emit=defineEmits(['action','open','back','close']);
</script>
<template>
 <PlatformDetailDrawer :open="Boolean(selected||order)" labelled-by="assembly-preview-title" :suspended="suspended||busy" @close="emit('close')">
  <template v-if="selected||order">
   <header class="pm-drawer-header" :class="{'ws-assembly-preview-header':compactPreview}"><span class="pm-drawer-icon"><FileText :size="21"/></span><div><div v-if="compactPreview" class="ws-assembly-preview-title"><h2 id="assembly-preview-title">装配任务单预览</h2><span class="ws-assembly-document-state" :class="{'is-issued':selected.status==='issued'}">{{selected.status==='issued'?'已下发':'草稿'}}</span></div><h2 v-else id="assembly-preview-title">{{selected?'装配任务单预览':'装配任务单'}}</h2><p>{{compactPreview?selected.number:selected?selected.number+' · '+(selected.status==='issued'?'已下发':'草稿'):order.number}}</p></div><ProcurementDisabledHint :disabled="busy" reason="正在办理操作，请稍候再试。"><button class="pm-icon-button" type="button" aria-label="关闭装配任务单" :disabled="busy" @click="emit('close')"><X :size="19"/></button></ProcurementDisabledHint></header>
   <div class="pm-drawer-body" :class="{'ws-assembly-document ws-assembly-preview-body':compactPreview}">
    <AssemblyOrderSheetList v-if="!selected" :order="order" :sheets="sheets" :can-edit="canEdit" :busy="busy" @open="emit('open',$event)" @action="(kind,context)=>emit('action',kind,context)"/>
    <AssemblyTaskSheetPreview v-else-if="compactPreview" :sheet="selected"/>
    <template v-else>
     <section class="pm-info-section"><h3>任务信息</h3><dl class="pm-fields-grid"><div v-for="[label,value] in [['制单日期',selected.documentDate],['合同名称',selected.contractName],['订单编号',selected.orderNumber],['任务类型',({standard:'标准',custom:'定制',sample:'样品'})[selected.taskType]],['生产用途',selected.purposes.join('、')],['装配小组',selected.groupName],['组长',selected.leaderName],['编制人',selected.compilerName],...(prototypeLayout?[['总体备注',selected.notes||'未填写']]:[])]" :key="label"><dt>{{label}}</dt><dd>{{value}}</dd></div></dl></section>
     <section class="pm-info-section"><h3>产品明细</h3><ul class="ws-records"><li v-for="line in selected.lines" :key="line.id"><strong>{{line.specificationSnapshot.name}} · {{line.specificationSnapshot.code}}</strong><span>{{line.specificationSnapshot.model}} · {{prototypeLayout?quantity(line.quantity):line.quantity}} {{line.specificationSnapshot.unit}} · 纳期 {{line.dueDate}}</span><span v-if="prototypeLayout">层次 {{line.levelPath||'未填写'}} · 到货日期 {{line.arrivalDate||'未填写'}} · 生产任务号 {{line.productionNumber||'未填写'}} · 备注 {{line.remark||'未填写'}}</span></li></ul></section>
    </template>
   </div>
   <p v-if="error" class="ws-assembly-preview-error" role="alert">{{error}}</p>
   <footer class="pm-drawer-footer" :class="{'ws-assembly-preview-footer':compactPreview}">
    <ProcurementDisabledHint v-if="selected&&order" :disabled="busy" reason="正在办理操作，请稍候再试。"><button class="pm-button" type="button" :disabled="busy" @click="emit('back')">返回任务单列表</button></ProcurementDisabledHint>
    <template v-if="selected"><ProcurementDisabledHint v-if="desktop||prototypeLayout" :disabled="busy" reason="正在办理操作，请稍候再试。"><button class="pm-button" type="button" :disabled="busy" @click="emit('action','export-assembly',{sheet:selected})">导出 Excel</button></ProcurementDisabledHint><ProcurementDisabledHint :disabled="busy" reason="正在办理操作，请稍候再试。"><button class="pm-button" type="button" :disabled="busy" @click="emit('action','print',{sheet:selected})">打印</button></ProcurementDisabledHint><ProcurementDisabledHint v-if="canEdit&&selected.status==='draft'" :disabled="busy" reason="正在办理操作，请稍候再试。"><button class="pm-button pm-primary" type="button" :disabled="busy" @click="emit('action','dispatch',{sheet:selected})">确认下发</button></ProcurementDisabledHint></template>
    <template v-else><ProcurementDisabledHint v-if="canEdit" :disabled="busy" reason="正在办理操作，请稍候再试。"><button class="pm-button pm-primary" type="button" :disabled="busy" @click="emit('action','assembly',{order})">编制生产任务单</button></ProcurementDisabledHint><ProcurementDisabledHint :disabled="busy" reason="正在办理操作，请稍候再试。"><button class="pm-button" type="button" :disabled="busy" @click="emit('close')">关闭</button></ProcurementDisabledHint></template>
   </footer>
  </template>
 </PlatformDetailDrawer>
</template>
