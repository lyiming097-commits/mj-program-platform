<script setup>
import { formatDecimal } from '../../domain/stock-quantity.js';
import ProcurementDisabledHint from '../procurement/ProcurementDisabledHint.vue';
import { computed } from 'vue';
import { PlatformSearchSelect } from '@platform-ui';
import BusinessDialog from '../procurement/BusinessDialog.vue';
import FormField from '../procurement/FormField.vue';
const props = defineProps({ preview:Object, receivers:Object, employees:Array, busy:Boolean, error:String });
defineEmits(['close','confirm','refresh']);
const options = row => (props.employees || []).filter(person => !row.allowedUserIds.length || row.allowedUserIds.includes(person.userId)).map(person => ({value:person.userId,label:person.name,description:person.userId,searchText:`${person.pinyin || ''} ${person.pinyinInitials || ''}`}));
const ready = computed(() => props.preview?.items.every(row => !row.requiresReceiver || props.receivers[row.itemId]));
</script>
<template>
  <BusinessDialog :open="Boolean(preview)" title="确认固定物料分工与余额改派" :busy="busy" @close="$emit('close')">
    <div class="pm-dialog-body">
      <p>涉及 {{preview?.recordCount || 0}} 条未制单记录。仅调整剩余余额，已制采购单及来源分配保留。</p>
      <section v-for="row in preview?.items || []" :key="row.itemId" class="pm-info-section">
        <h3>{{row.code}} · {{row.name}}</h3><p>{{row.model}} · {{row.recordCount}} 条记录 · 余额 {{ formatDecimal(row.remainingQuantity) }} {{row.unit}} · 需改派 {{row.reassignCount}} 条</p>
        <FormField v-if="row.requiresReceiver" :label="row.deleting?'登记人失效，选择有效接收人':'为该物料统一选择存量接收人'" required><ProcurementDisabledHint :disabled="busy" reason="请先完成选择及必填信息；保存或结果待确认期间请稍候。"><PlatformSearchSelect v-model="receivers[row.itemId]" :options="options(row)" :disabled="busy" :aria-label="`${row.name}存量接收人`" placeholder="请选择，不自动分派"/></ProcurementDisabledHint></FormField>
        <p v-else class="pm-muted">{{row.deleting?'恢复原登记人负责':'保留仍在名单内的负责人，其余自动分派至唯一允许人员'}}</p>
      </section>
      <p v-if="error" role="alert" class="pm-form-error">{{error}}</p>
    </div>
    <footer class="pm-dialog-footer"><ProcurementDisabledHint :disabled="busy" reason="请先完成选择及必填信息；保存或结果待确认期间请稍候。"><button type="button" class="pm-button" :disabled="busy" @click="$emit('close')">返回编辑</button></ProcurementDisabledHint><ProcurementDisabledHint :disabled="busy" reason="请先完成选择及必填信息；保存或结果待确认期间请稍候。"><button type="button" class="pm-button" :disabled="busy" @click="$emit('refresh')">重新预览</button></ProcurementDisabledHint><ProcurementDisabledHint :disabled="busy || !ready" reason="请先完成选择及必填信息；保存或结果待确认期间请稍候。"><button type="button" class="pm-button pm-primary" :disabled="busy || !ready" @click="$emit('confirm')">{{busy?'正在保存…':'确认保存与改派'}}</button></ProcurementDisabledHint></footer>
  </BusinessDialog>
</template>
