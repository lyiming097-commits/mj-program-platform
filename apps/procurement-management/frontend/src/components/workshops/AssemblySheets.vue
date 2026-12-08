<script setup>
import ProcurementDisabledHint from '../procurement/ProcurementDisabledHint.vue';
import PlatformDetailDrawer from '../common/ValidatedDetailDrawer.vue';
import { computed,ref } from 'vue';
import { FileText,X } from '@lucide/vue';
import AssemblyOrderSheetList from './AssemblyOrderSheetList.vue';
import AssemblyTaskSheetPreview from './AssemblyTaskSheetPreview.vue';
import ProductionDispatchState from './ProductionDispatchState.vue';
import { pendingAssemblyLines,taskSheetStatus } from '../../domain/task-sheet-presentation.js';
import '../../styles/production-task-sheets.css';
import '../../styles/production-sheet-groups.css';
const props=defineProps({sheets:Array,order:Object,selected:Object,canEdit:Boolean,busy:Boolean,suspended:Boolean,prototypeLayout:Boolean,error:String,ledgerName:String,sourceOrderNumber:String,customer:String});
const emit=defineEmits(['action','open','back','close','dispatch-update','busy-change','dirty-change']);
const covered=ref(false);
const pending=computed(()=>pendingAssemblyLines(props.selected));
function dispatch(lineIds){emit('action','dispatch',{sheet:props.selected,lineIds});}
</script>
<template>
 <PlatformDetailDrawer :open="Boolean(selected||order)" labelled-by="assembly-preview-title" :suspended="suspended||covered||busy" @close="emit('close')">
  <div v-if="selected||order" class="ws-task-sheet-surface ws-assembly-view">
   <header class="pm-drawer-header ws-document-header"><span class="pm-drawer-icon"><FileText :size="21"/></span><div><div class="ws-task-sheet-title"><h2 id="assembly-preview-title">装配任务单</h2><span v-if="selected" class="ws-task-sheet-status">{{taskSheetStatus(selected)}}</span></div><p>{{selected?.number||order?.number}}</p></div><ProcurementDisabledHint :disabled="busy||covered" reason="正在办理操作，请稍候。"><button class="pm-icon-button" type="button" aria-label="关闭装配任务单" :disabled="busy||covered" @click="emit('close')"><X :size="19"/></button></ProcurementDisabledHint></header>
   <div v-if="selected" class="ws-document-navigation"><span class="pm-muted">接收车间：装配车间</span><div class="ws-document-tools" role="group" aria-label="装配任务单操作">
    <ProcurementDisabledHint v-if="canEdit&&selected.status==='draft'&&!selected.dispatchLocked" :disabled="busy" reason="正在办理操作，请稍候。"><button class="pm-button" type="button" :disabled="busy" @click="emit('action','assembly',{sheet:selected})">编辑</button></ProcurementDisabledHint>
    <ProcurementDisabledHint :disabled="busy" reason="正在办理操作，请稍候。"><button class="pm-button" type="button" :disabled="busy" @click="emit('action','print',{sheet:selected})">打印</button></ProcurementDisabledHint>
    <ProcurementDisabledHint :disabled="busy" reason="正在办理操作，请稍候。"><button class="pm-button" type="button" :disabled="busy" @click="emit('action','export-assembly',{sheet:selected})">导出 Excel</button></ProcurementDisabledHint>
   </div></div>
   <div class="pm-drawer-body ws-document-body">
    <AssemblyOrderSheetList v-if="!selected" :order="order" :sheets="sheets" :can-edit="canEdit" :busy="busy" @open="emit('open',$event)" @action="(kind,context)=>emit('action',kind,context)"/>
    <template v-else>
     <p v-if="selected.dispatchLocked" class="pm-muted ws-document-freeze">任务单已冻结，全部有效下发撤回后方可编辑。</p>
     <div class="ws-document-order-context" aria-label="装配来源信息"><span v-if="ledgerName">公司账套：{{ledgerName}}</span><span v-if="sourceOrderNumber||order?.number">来源订单：{{sourceOrderNumber||order.number}}</span><span v-if="customer">客户：{{customer}}</span></div>
     <AssemblyTaskSheetPreview :sheet="selected" :can-issue="canEdit" :busy="busy" @dispatch="dispatch"/>
     <ProductionDispatchState :key="selected.id" kind="assembly" :sheet="selected" :can-edit="canEdit" :suspended="suspended" @update="emit('dispatch-update',$event)" @busy-change="emit('busy-change',$event)" @dirty-change="emit('dirty-change',$event)" @covered-change="covered=$event"/>
    </template>
   </div>
   <p v-if="error" class="ws-document-error" role="alert">{{error}}</p>
   <footer class="pm-drawer-footer ws-document-footer">
    <ProcurementDisabledHint v-if="selected&&order" :disabled="busy" reason="正在办理操作，请稍候。"><button class="pm-button" type="button" :disabled="busy" @click="emit('back')">返回任务单列表</button></ProcurementDisabledHint>
    <ProcurementDisabledHint :disabled="busy||covered" reason="正在办理操作，请稍候。"><button class="pm-button" type="button" :disabled="busy||covered" @click="emit('close')">关闭</button></ProcurementDisabledHint>
    <ProcurementDisabledHint v-if="selected&&canEdit&&pending.length" :disabled="busy" reason="正在办理装配任务，请稍候。"><button class="pm-button pm-primary" type="button" :disabled="busy" @click="dispatch(pending.map(line=>line.id))">下发本单</button></ProcurementDisabledHint>
    <ProcurementDisabledHint v-else-if="!selected&&canEdit" :disabled="busy" reason="正在办理操作，请稍候。"><button class="pm-button pm-primary" type="button" :disabled="busy" @click="emit('action','assembly',{order})">编制装配任务单</button></ProcurementDisabledHint>
   </footer>
  </div>
 </PlatformDetailDrawer>
</template>
