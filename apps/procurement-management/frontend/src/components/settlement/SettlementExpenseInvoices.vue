<script setup>
import { useListRangeSelection } from '../../composables/useListRangeSelection.js';
import { subtractMoney, sumMoney } from '../../domain/money.js';
import ProcurementFilterControl from '../procurement/ProcurementFilterControl.vue';
import { computed, ref } from 'vue';
import ProcurementDisabledHint from '../procurement/ProcurementDisabledHint.vue';
import TaskFlowFiles from '../procurement/TaskFlowFiles.vue';
import { money, label, searchRows } from '../../domain/settlement-presentation.js';

const props = defineProps({ form: Object, draft: Object });
const emit = defineEmits(['create']);
const query = ref('');
const candidates = computed(() => props.form.invoices.filter(invoice => invoice.status !== 'void'
  && invoice.issuerName === props.form.target.issuerName && invoice.purpose !== 'goods'));
const visible = computed(() => searchRows(candidates.value, query.value, ['invoiceNumber', 'issuerName', 'note']));
const selected = invoice => props.draft.items.find(item => item.invoiceId === invoice.id);
const remaining = invoice => subtractMoney(invoice.totalAmount, sumMoney((invoice.allocations || []).filter(link => link.expenseId !== props.form.target.id).map(link => link.amount)));
function toggle(invoice, checked) {
  if (checked) props.draft.items.push({ invoiceId: invoice.id, expectedVersion: Number(invoice.version), amount: '' });
  else props.draft.items.splice(props.draft.items.indexOf(selected(invoice)), 1);
}
defineExpose({ reveal: () => { query.value = ''; } });
const selection = useListRangeSelection(() => visible.value, {
  selected: invoice => Boolean(selected(invoice)),
  eligible: invoice => !invoice.usedForPayment,
  update: toggle,
  scope: () => [props.draft, query.value],
});
</script>

<template>
  <section class="pm-info-section pm-field-wide">
    <h3>从发票库选择</h3>
    <p>{{ form.target.category }} · {{ form.target.issuerName }} · {{ money(form.target.amount) }}</p>
    <p class="pm-muted">从发票库选择同一开票方的辅费发票，填写本费用分摊金额。更改关联后需重新核验。</p>
    <ProcurementFilterControl inline v-validation-field="{ key: 'query', value: query }" v-model="query" type="search" aria-label="搜索可关联辅费发票" placeholder="搜索发票号、开票方" />
    <div v-for="invoice in visible" :key="invoice.id" class="pm-settlement-pick">
      <label>
        <ProcurementDisabledHint :disabled="invoice.usedForPayment" reason="已用于付款的发票关联已锁定，原关联继续保留。">
          <input type="checkbox" :checked="Boolean(selected(invoice))" :disabled="invoice.usedForPayment"
            :aria-label="`关联已有发票${invoice.invoiceNumber}`" v-bind="selection.bind(invoice)" />
        </ProcurementDisabledHint>
        {{ invoice.invoiceNumber }} · {{ money(invoice.totalAmount) }}
        <small>{{ label(invoice.status) }} · 可分摊至本辅费 {{ money(remaining(invoice)) }}</small>
      </label>
      <label v-if="selected(invoice)" class="pm-field">发票分摊至本辅费金额
        <ProcurementDisabledHint :disabled="invoice.usedForPayment" reason="已用于付款的发票分摊金额已锁定，原关联继续保留。">
          <input data-money="true" v-validation-field="{ key: ['items',draft.items.indexOf(selected(invoice)),'amount'].join('.'), value: selected(invoice).amount, identity: selected(invoice) }" v-model="selected(invoice).amount" type="text" inputmode="decimal" min="0.000001" step="0.000001" :max="remaining(invoice)"
            :readonly="invoice.usedForPayment" required />
        </ProcurementDisabledHint>
      </label>
      <TaskFlowFiles :files="invoice.files" />
    </div>
    <p v-if="!visible.length" class="pm-muted">{{ candidates.length ? '没有符合搜索条件的发票。' : '该服务商暂无辅费发票。' }}</p>
    <button type="button" class="pm-button secondary" @click="emit('create')">新增发票</button>
  </section>
</template>
