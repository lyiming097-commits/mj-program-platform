<script setup>
import { computed } from "vue";
import ExpenseTaxCalculationHelp from "./ExpenseTaxCalculationHelp.vue";
import { formatCurrency } from "@/utils/formatters";

const props = defineProps({ item: { type: Object, required: true }, index: { type: Number, required: true } });
const emit = defineEmits(["preview"]);
const attachmentCount = computed(() => ["receiptFiles", "routeFiles", "supplementFiles"]
  .reduce((total, key) => total + (props.item[key]?.length || 0), 0));
const invoiceAmount = computed(() => {
  if (props.item.requiresInvoice === false) return "无需发票";
  const value = props.item.invoiceAmount;
  return value === null || value === undefined || value === "" ? "未填写" : formatCurrency(value);
});
</script>

<template>
  <td class="text-right">{{ invoiceAmount }}</td>
  <td class="text-right"><div class="flex items-center justify-end gap-1 whitespace-nowrap tabular-nums"><span>{{ formatCurrency(item.deductibleTax) }}</span><ExpenseTaxCalculationHelp :item="item" :index="index" /></div></td>
  <td class="expense-invoice-summary">
    <strong>{{ item.requiresInvoice === false ? '无需发票' : item.invoiceType || '票种待补充' }}</strong>
    <template v-if="item.requiresInvoice !== false">
      <small :title="item.invoiceNo">{{ item.invoiceNo || '号码待补充' }}</small>
      <small>开票日期：{{ item.invoiceDate || '未填写' }}</small>
    </template>
  </td>
  <td><button v-if="attachmentCount" type="button" class="whitespace-nowrap text-xs font-semibold text-blue-600" :aria-label="`查看 ${attachmentCount} 个附件`" @click.stop="emit('preview')" @keydown.stop>{{ attachmentCount }} 个附件</button><span v-else class="text-xs text-slate-400">无附件</span></td>
</template>

<style scoped>
.expense-invoice-summary { white-space: normal; overflow-wrap: anywhere; }
</style>
