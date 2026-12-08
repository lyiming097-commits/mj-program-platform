<script setup>
import { formatDecimal } from '../../domain/stock-quantity.js';
import AttachmentUploadButton from './AttachmentUploadButton.vue';
import { computed } from 'vue';
import { PlatformSearchSelect } from '@platform-ui';
import FormField from './FormField.vue';
import TaskStockPreparationHistory from './TaskStockPreparationHistory.vue';
import FinishedInboundWarehouseFields from './FinishedInboundWarehouseFields.vue';
import { scaled } from '../../data/server/decimals.js';
import { warehouseDifference, warehouseSum } from '../../data/server/warehouse-decimals.js';
import '../../styles/stock-call-form.css';

const props = defineProps({ ui: Object, task: Object });
const emit = defineEmits(['action']);
const draft = computed(() => props.ui.draft);
const row = computed(() => props.ui.form.row);
const editing = computed(() => Boolean(props.ui.form.registrationId));
const format = value => formatDecimal(value, '0', { grouped: true });
const available = computed(() => row.value.remainingQuantity ?? warehouseDifference(row.value.quantity,
  warehouseSum(props.ui.registrations.filter(record => record.action === 'stock').map(record => record.quantity))));
function quantityError(value) {
  if (editing.value || value === '') return '';
  try {
    const amount = scaled(value);
    if (amount > 0n && amount <= scaled(available.value)) return '';
  } catch { /* Preserve invalid input until the user corrects it. */ }
  return `请输入大于 0、不超过 ${format(available.value)} 的数量，最多六位小数`;
}
const remaining = computed(() => {
  if (editing.value) return available.value;
  try { return warehouseDifference(available.value, draft.value.quantity); }
  catch { return available.value; }
});

function selectFiles(event) {
  props.ui.fileList = [...event.target.files];
  event.target.value = '';
}
</script>

<template>
  <div class="pm-stock-call-form">
    <section class="pm-stock-call-card" aria-label="成品入库数量摘要">
      <div class="pm-stock-call-heading"><h3>数量概览</h3><span>{{ row.code }}</span></div>
      <dl class="pm-stock-call-summary">
        <div><dt>产品数量</dt><dd>{{ format(row.quantity) }} <small>{{ row.unit }}</small></dd></div>
        <div><dt>已累计登记</dt><dd>{{ format(ui.calls) }} <small>{{ row.unit }}</small></dd></div>
        <div class="pm-stock-call-remaining"><dt>当前未登记数量</dt><dd>{{ format(remaining) }} <small>{{ row.unit }}</small></dd></div>
      </dl>
    </section>

    <section class="pm-stock-call-card" aria-label="成品入库登记信息">
      <div class="pm-stock-call-heading"><h3>{{ editing ? '编辑执行登记' : '待入库成品登记' }}</h3><span>仓库检验合格入库后方可发货</span></div>
      <div class="pm-form-grid pm-stock-call-grid">
        <div v-if="editing" class="pm-field"><span>已登记数量</span><output class="pm-stock-call-registered">{{ format(draft.quantity) }} {{ row.unit }}</output></div>
        <FormField v-else label="本次成品入库数量" required>
          <input v-validation-field="{ key: 'quantity', value: draft.quantity, validate: quantityError }" v-model="draft.quantity" aria-label="本次成品入库数量" type="number" min="0.000001" :max="available" step="0.000001" required />
        </FormField>
        <FormField label="登记日期" required>
          <input v-validation-field="{ key: 'date', value: draft.date }" v-model="draft.date" aria-label="登记日期" type="date" required />
        </FormField>
        <div v-if="editing" class="pm-field"><span>成品入库经办人</span><output class="pm-stock-call-registered">{{ ui.people.find(person => person.value === draft.handlerUserId)?.label || '—' }}</output></div>
        <FormField v-else label="成品入库经办人" required>
          <PlatformSearchSelect v-validation-field="{ key: 'handlerUserId', value: draft.handlerUserId }" v-model="draft.handlerUserId" :options="ui.people" aria-label="成品入库经办人" :menu-z-index="180" required />
        </FormField>
      </div>
      <FormField class="pm-stock-call-note" label="成品入库说明"><textarea v-validation-field="{ key: 'note', value: draft.note }" v-model="draft.note" rows="2" /></FormField>
      <div class="pm-stock-call-attachments">
        <span>附件</span>
        <div>
          <div class="pm-stock-call-file-toolbar">
            <AttachmentUploadButton><input type="file" multiple aria-label="附件" @change="selectFiles" /></AttachmentUploadButton>
            <span class="pm-muted">{{ ui.fileList.length ? `已选择 ${ui.fileList.length} 个文件，保存时上传` : '未选择附件' }}</span>
          </div>
          <ul v-if="ui.fileList.length" class="pm-stock-call-file-list">
            <li v-for="(file, index) in ui.fileList" :key="`${file.name}-${index}`"><span>{{ file.name }}</span><button type="button" class="pm-link" :aria-label="`移除附件 ${file.name}`" @click="ui.fileList.splice(index, 1)">移除</button></li>
          </ul>
        </div>
      </div>
      <p v-if="editing" class="pm-stock-call-help">编辑登记说明不改变已下推的仓储单据；下推状态可在历史执行登记中查看。</p>
    </section>

    <FinishedInboundWarehouseFields v-if="!editing && ui.finishedInbound" :ui="ui" />
    <TaskStockPreparationHistory :ui="ui" :task="task" @action="(kind,payload)=>emit('action',kind,payload)" />
  </div>
</template>
