<script setup>
import { formatDecimal } from '../../domain/stock-quantity.js';
import AttachmentUploadButton from './AttachmentUploadButton.vue';
import { multiplyMoney, formatMoney } from '../../domain/money.js';
import { computed } from 'vue';
import { PlatformSearchSelect } from '@platform-ui';
import FormField from './FormField.vue';
import ProcurementDisabledHint from './ProcurementDisabledHint.vue';
import TaskFlowFiles from './TaskFlowFiles.vue';
import '../../styles/finished-purchase-form.css';

const props = defineProps({ ui: Object });
const draft = computed(() => props.ui.draft);
const row = computed(() => props.ui.form.row);
const arrival = computed(() => props.ui.purchaseFacts);
const format = value => formatDecimal(value, '0', { grouped: true });
const amount = computed(() => { try { return `¥ ${formatMoney(multiplyMoney(draft.value.quantity, draft.value.unitPrice))}`; } catch { return '—'; } });
const metrics = computed(() => [
  ['采购总数', Number(arrival.value.orderedQuantity) ? arrival.value.orderedQuantity : draft.value.quantity],
  ['已累计完成数', arrival.value.qualifiedQuantity],
  ['本次到货数量', arrival.value.records.at(-1)?.receivedQuantity],
  ['当前剩余数', Number(arrival.value.orderedQuantity) ? arrival.value.remainingQuantity : draft.value.quantity],
]);

function selectFiles(event) {
  props.ui.fileList = [...event.target.files];
  event.target.value = '';
}
</script>

<template>
  <div class="pm-finished-purchase-form">
    <section class="pm-finished-purchase-card" aria-label="采购信息">
      <div class="pm-finished-purchase-heading">
        <h3>采购信息</h3>
        <div class="pm-toolbar">
          <button class="pm-button" type="button" @click="ui.contract()">{{ ui.refs.some(item => item.type === 'purchase') ? '查看采购单' : '制作采购单' }}</button>
          <ProcurementDisabledHint :disabled="Boolean(ui.finishedDispatchReason)" :reason="ui.finishedDispatchReason">
            <button class="pm-button" type="button" :disabled="Boolean(ui.finishedDispatchReason)" @click="ui.dispatch()">下推到仓库</button>
          </ProcurementDisabledHint>
        </div>
      </div>
      <dl class="pm-finished-purchase-product">
        <div><dt>成品名称</dt><dd>{{ row.name }}</dd></div>
        <div><dt>产品编码</dt><dd>{{ row.code || '—' }}</dd></div>
      </dl>
      <div v-if="!ui.form.registrationId" class="pm-form-grid pm-finished-purchase-grid">
        <FormField label="采购单位" required><PlatformSearchSelect v-validation-field="{ key: 'supplierProfileId', value: draft.supplierProfileId }" :model-value="draft.supplierProfileId" @update:model-value="ui.supply.select(draft, $event)" :options="ui.suppliers" aria-label="采购单位" :menu-z-index="180" required /></FormField>
        <FormField label="采购数量" required><input v-validation-field="{ key: 'quantity', value: draft.quantity }" v-model="draft.quantity" type="number" min="0.0001" step="0.0001" required /></FormField>
        <FormField label="采购单价" required><input data-money="true" v-validation-field="{ key: 'unitPrice', value: draft.unitPrice }" v-model="draft.unitPrice" @input="ui.supply.priceChanged(draft)" type="text" inputmode="decimal" min="0" step="0.000001" required /></FormField>
        <FormField label="要求到货时间" required><input v-validation-field="{ key: 'requiredDate', value: draft.requiredDate }" v-model="draft.requiredDate" type="date" required /></FormField>
        <FormField label="采购经办人" required><PlatformSearchSelect v-validation-field="{ key: 'handlerUserId', value: draft.handlerUserId }" v-model="draft.handlerUserId" :options="ui.people" :menu-z-index="180" aria-label="采购经办人" required /></FormField>
        <div class="pm-field"><span>采购金额</span><output class="pm-finished-purchase-amount" aria-label="采购金额">{{ amount }}</output></div>
      </div>
      <template v-else>
        <dl class="pm-finished-purchase-product"><div><dt>已登记数量</dt><dd>{{ format(draft.quantity) }} {{ row.unit }}</dd></div></dl>
        <div class="pm-form-grid">
          <FormField label="采购经办人" required><PlatformSearchSelect v-validation-field="{ key: 'handlerUserId', value: draft.handlerUserId }" v-model="draft.handlerUserId" :options="ui.people" :menu-z-index="180" aria-label="采购经办人" required /></FormField>
          <FormField label="登记日期" required><input v-validation-field="{ key: 'date', value: draft.date }" v-model="draft.date" type="date" required /></FormField>
        </div>
        <p class="pm-finished-purchase-help">数量、价格及到货事实通过对应采购或生产记录办理。</p>
      </template>
      <p v-if="ui.supply.error" class="pm-error" role="alert">{{ ui.supply.error }} <button type="button" class="pm-link" @click="ui.supply.load()">重试</button></p>
      <p v-else-if="ui.supply.message()" class="pm-finished-purchase-help">{{ ui.supply.message() }}</p>
      <p v-if="ui.purchaseHint" class="pm-finished-purchase-help">{{ ui.purchaseHint.supplierName }} {{ ui.purchaseHint.priceLabel }} ¥ {{ formatMoney(ui.purchaseHint.unitPrice) }}，可以直接修改。</p>
    </section>

    <section class="pm-finished-purchase-card" aria-label="到货与入库">
      <div class="pm-finished-purchase-heading"><h3>到货与入库</h3><span>实际到货时间：{{ arrival.actualDate || '未回传' }}</span></div>
      <dl class="pm-finished-purchase-metrics">
        <div v-for="[label, value] in metrics" :key="label"><dt>{{ label }}</dt><dd>{{ value == null ? '未回传' : format(value) }}<small v-if="value != null"> {{ row.unit }}</small></dd></div>
      </dl>
      <div class="pm-finished-purchase-completion">
        <label><ProcurementDisabledHint :disabled="true" reason="该状态由实际执行及仓储回执自动计算，不能手动修改。"><input type="checkbox" :checked="arrival.arrivedComplete" disabled /></ProcurementDisabledHint>到货完成</label>
        <label><ProcurementDisabledHint :disabled="!arrival.qualifiedComplete" reason="仓储尚未回传足额合格入库，不能确认采购完成。"><input v-validation-field="{ key: 'completed', value: draft.completed }" v-model="draft.completed" type="checkbox" :disabled="!arrival.qualifiedComplete" /></ProcurementDisabledHint>成品采购完毕</label>
        <span class="pm-finished-purchase-help">到货与检验由仓库登记，收到全部合格入库回执后可确认采购完毕。</span>
      </div>
      <details v-if="arrival.records.length" class="pm-finished-purchase-records">
        <summary>到货记录 · {{ arrival.records.length }} 条</summary>
        <ol class="pm-activity"><li v-for="record in arrival.records" :key="record.id"><strong>{{ record.number }} · {{ record.date || '未回传时间' }}</strong><span>到货 {{ format(record.receivedQuantity) }} {{ row.unit }} · 合格入库 {{ format(record.qualifiedQuantity) }} {{ row.unit }}</span></li></ol>
      </details>
      <p v-else class="pm-finished-purchase-help">暂无到货记录。</p>
    </section>

    <section class="pm-finished-purchase-card" aria-label="备注与附件">
      <div class="pm-finished-purchase-heading">
        <h3>备注与附件</h3>
        <div class="pm-finished-purchase-attachments">
          <AttachmentUploadButton><input type="file" multiple aria-label="附件" @change="selectFiles" /></AttachmentUploadButton>
          <span>{{ ui.fileList.length ? `已选择 ${ui.fileList.length} 个文件` : '未选择附件' }}</span>
        </div>
      </div>
      <div class="pm-finished-purchase-notes">
        <FormField label="备注"><textarea v-validation-field="{ key: 'note', value: draft.note }" v-model="draft.note" rows="2" /></FormField>
      </div>
      <ul v-if="ui.fileList.length" class="pm-finished-purchase-file-list"><li v-for="(file, index) in ui.fileList" :key="index">{{ file.name }}</li></ul>
    </section>

    <details v-if="ui.records.length" class="pm-finished-purchase-card pm-finished-purchase-records">
      <summary>历史执行登记 · {{ ui.records.length }} 条</summary>
      <ol class="pm-activity"><li v-for="record in ui.records" :key="record.id"><div class="pm-finished-purchase-heading"><strong>{{ record.handlerName }} · {{ record.registeredDate }} · {{ format(record.quantity) }} {{ row.unit }}</strong><button class="pm-link" type="button" @click="ui.edit(record)">编辑执行登记</button></div><p>{{ record.note }}</p><TaskFlowFiles :files="record.files" /></li></ol>
    </details>
  </div>
</template>
