<script setup>
import { useListValueRangeSelection } from '../../composables/useListRangeSelection.js';
import AttachmentUploadButton from './AttachmentUploadButton.vue';
import {computed} from 'vue';
import {PlatformSearchSelect} from '@platform-ui';
import FormField from './FormField.vue';
import TaskStockPreparationHistory from './TaskStockPreparationHistory.vue';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
import { formatStockQuantity } from '../../domain/stock-quantity.js';
const props=defineProps({ui:Object,task:Object});
const emit=defineEmits(['action']);
const draft=computed(()=>props.ui.draft);
const preview=computed(()=>props.ui.reservation.preview);
const selection = useListValueRangeSelection(() => preview.value?.positions || [], {
  key: position => position.warehouseId,
  values: () => draft.value.warehouseIds || [],
  setValues: ids => { draft.value.warehouseIds = ids; },
  eligible: position => position.allocatable,
  scope: () => draft.value,
});
</script>
<template>
  <section class="pm-info-section" aria-label="库存备料预留">
    <div class="pm-section-heading"><h3>实时仓储可分配库存</h3><ProcurementDisabledHint :disabled="ui.busy||ui.reservation.uncertain" :reason="ui.reservation.uncertain?'请先核对原预留请求，不能改变已提交范围。':'正在读取或提交，请稍候。'"><button type="button" class="pm-button" :disabled="ui.busy||ui.reservation.uncertain" @click="ui.reservation.refresh">刷新库存</button></ProcurementDisabledHint></div>
    <p class="pm-muted">预览不占库存；确认后预留并生成待审核领用单。审核不扣库存，实际出库后才计为已领用。</p>
    <p v-if="!preview" role="status">{{ui.busy?'正在读取允许仓库及实时库存…':'尚未成功读取库存，请刷新后再确认。'}}</p>
    <template v-else>
      <p>所选仓库可分配 {{formatStockQuantity(preview.availableQuantity)}} {{preview.unit}} · {{preview.checkedAt}}</p>
      <div class="pm-toolbar"><ProcurementDisabledHint v-for="position in preview.positions" :key="position.warehouseId" :disabled="!position.allocatable" reason="该公司、仓库或库存当前不可作业。"><label><input type="checkbox" :disabled="!position.allocatable" :checked="(draft.warehouseIds||[]).includes(position.warehouseId)" v-bind="selection.bind(position)"/>{{position.companyName}} / {{position.warehouseName}} · 可分配 {{formatStockQuantity(position.availableQuantity)}} {{preview.unit}}</label></ProcurementDisabledHint></div>
      <p v-if="ui.reservation.selectionChanged" class="pm-inline-warning" role="status">仓库选择已变化，请刷新库存后重新核对；不会自动修改本次数量。</p>
    </template>
    <div class="pm-form-grid">
      <FormField label="本次预留数量" required><input v-validation-field="{ key: 'quantity', value: draft.quantity }" v-model="draft.quantity" type="number" min="0.000001" step="0.000001" aria-label="本次预留数量" required/></FormField>
      <FormField label="备料日期" required><input v-validation-field="{ key: 'date', value: draft.date }" v-model="draft.date" type="date" required/></FormField>
      <FormField label="备料经办人" required><PlatformSearchSelect v-validation-field="{ key: 'handlerUserId', value: draft.handlerUserId }" v-model="draft.handlerUserId" :options="ui.people" aria-label="备料经办人" :menu-z-index="180" required/></FormField>
    </div>
    <FormField label="备料说明"><textarea v-validation-field="{ key: 'note', value: draft.note }" v-model="draft.note" rows="2"/></FormField>
    <FormField label="附件"><AttachmentUploadButton><input type="file" aria-label="附件" multiple @change="ui.fileList=[...$event.target.files]"/></AttachmentUploadButton></FormField>
    <p v-if="ui.reservation.uncertain" class="pm-inline-warning" role="status">结果尚未确认，表单已锁定。请使用原请求重试，后台也会恢复该命令；不会另建预留。</p>
  </section>
  <TaskStockPreparationHistory :ui="ui" :task="task" @action="(kind,payload)=>emit('action',kind,payload)" />
</template>
