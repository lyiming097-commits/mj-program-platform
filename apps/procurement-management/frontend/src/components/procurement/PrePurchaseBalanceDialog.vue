<script setup>
import { formatDecimal } from '../../domain/stock-quantity.js';
import {computed} from 'vue';
import BusinessDialog from './BusinessDialog.vue';
import FormField from './FormField.vue';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';

import '../../styles/intake-dialog.css';
import '../../styles/intake-compact.css';
import '../../styles/prepurchase-review-dialog.css';

const props=defineProps({row:{type:Object,required:true},draft:{type:Object,required:true},outsourcing:Boolean,busy:Boolean,suspended:Boolean,error:String});
const emit=defineEmits(['close','submit']);

const title=computed(()=>props.outsourcing?'调整委外剩余余额':'调整预采购剩余余额');
</script>
<template>
 <BusinessDialog open :title="title" :subtitle="(`${row.ledgerName||'—'} · ${row.orderNumber}`)" :panel-class="('pm-intake-dialog pm-intake-compact-dialog pm-prepurchase-review-dialog')" :busy="busy" :suspended="suspended" @close="emit('close')">
  <template  #title-extra><strong class="pm-intake-status-badge">{{draft.cancel?'取消未制单余额':'调整未制单余额'}}</strong></template>
  <div class="pm-dialog-body" :class="{'pm-intake-body pm-prepurchase-review-body':true}">
   <section  class="pm-intake-card" aria-label="余额来源信息">
    <header class="pm-intake-card-heading"><h3>来源信息</h3><span>已制单数量保留</span></header>
    <dl class="pm-intake-meta pm-prepurchase-review-meta">
     <div><dt>公司账套</dt><dd>{{row.ledgerName||'—'}}</dd></div>
     <div><dt>来源订单</dt><dd>{{row.orderNumber||'—'}}</dd></div>
     <div><dt>产品</dt><dd>{{row.productName||'—'}}</dd></div>
     <div><dt>来源路径</dt><dd>{{row.sourcePath||'—'}}</dd></div>
     <div><dt>物料</dt><dd>{{row.itemSnapshot.itemName}}</dd></div>
     <div><dt>物料编码</dt><dd>{{row.itemSnapshot.itemCode}}</dd></div>
     <div><dt>规格</dt><dd>{{row.itemSnapshot.model||'—'}}</dd></div>
     <div><dt>单位</dt><dd>{{row.itemSnapshot.unit}}</dd></div>
    </dl>
   </section>
   
   <section  class="pm-intake-card" aria-label="当前登记数量">
    <header class="pm-intake-card-heading"><h3>当前数量</h3><span>单位：{{row.itemSnapshot.unit}}</span></header>
    <dl class="pm-intake-meta pm-prepurchase-balance-totals">
     <div><dt>登记数量</dt><dd>{{ formatDecimal(row.registeredQuantity) }}</dd></div>
     <div><dt>已制单数量</dt><dd>{{ formatDecimal(row.orderedQuantity) }}</dd></div>
     <div><dt>剩余未制单数量</dt><dd>{{ formatDecimal(row.remainingQuantity) }}</dd></div>
    </dl>
   </section>
   <section :class="('pm-intake-card')" aria-label="余额调整">
    <header  class="pm-intake-card-heading"><h3>余额调整</h3><span>填写调整后的登记总数量</span></header>
    <p :class="{'pm-intake-help':true}">已制单数量保留，只能减少未制单余额；新增需求请回备料核对。</p>
    <div :class="('pm-form-grid')">
     <FormField label="任务登记总数量"><ProcurementDisabledHint :disabled="(busy)" reason="正在提交调整，请稍候。"><input v-model="draft.taskQuantity" type="number" aria-label="任务登记总数量" :min="row.orderedTaskQuantity" :max="row.taskQuantity" step="0.000001" :disabled="(busy)"/></ProcurementDisabledHint><small  class="pm-muted">已制单 {{ formatDecimal(row.orderedTaskQuantity ?? '0') }}，当前登记 {{ formatDecimal(row.taskQuantity) }} {{row.itemSnapshot.unit}}</small></FormField>
     <FormField label="额外备库登记总数量"><ProcurementDisabledHint :disabled="(busy)" reason="正在提交调整，请稍候。"><input v-model="draft.extraQuantity" type="number" aria-label="额外备库登记总数量" :min="row.orderedExtraQuantity" :max="row.extraQuantity" step="0.000001" :disabled="(busy)"/></ProcurementDisabledHint><small  class="pm-muted">已制单 {{ formatDecimal(row.orderedExtraQuantity ?? '0') }}，当前登记 {{ formatDecimal(row.extraQuantity) }} {{row.itemSnapshot.unit}}</small></FormField>
    </div>
    <label :class="{'pm-prepurchase-cancel-balance':true}"><ProcurementDisabledHint :disabled="(busy)" reason="正在提交调整，请稍候。"><input v-model="draft.cancel" type="checkbox" aria-label="取消全部未制单余额" :disabled="(busy)"/></ProcurementDisabledHint><span>取消全部未制单余额<small >仅取消尚未制单的部分，已有采购单及其来源分配保留。</small></span></label>
    <FormField label="调整原因" required><ProcurementDisabledHint :disabled="(busy)" reason="正在提交调整，请稍候。"><textarea v-model="draft.note" required :rows="(3)" :disabled="(busy)"/></ProcurementDisabledHint></FormField>
    <p v-if="error&&false" role="alert" class="pm-error">{{error}}</p>
   </section>
  </div>
  <div v-if="(error)" class="pm-form-error" role="alert">{{error}}</div>
  <footer class="pm-dialog-footer">
   <ProcurementDisabledHint :disabled="busy" reason="正在处理操作，请稍候。"><button type="button" class="pm-button" :disabled="busy" @click="emit('close')">取消</button></ProcurementDisabledHint>
   <ProcurementDisabledHint :disabled="busy||!draft.note?.trim()" reason="请填写调整原因，提交期间请稍候。"><button type="button" class="pm-button pm-primary" :disabled="busy||!draft.note?.trim()" @click="emit('submit')">{{(busy)?'正在提交…':'确认调整'}}</button></ProcurementDisabledHint>
  </footer>
 </BusinessDialog>
</template>
