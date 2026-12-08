<script setup>
import ExpenseSelect from "@/components/expense/ExpenseSelect.vue";
const model = defineModel({ type: Object, required: true });
defineProps({ disabled: Boolean });
const emit = defineEmits(["proof"]);
const methods = [{ value: "personal", label: "个人" }, { value: "corporate", label: "对公" }];
</script>

<template>
  <fieldset class="mt-3 grid grid-cols-2 gap-3 rounded-lg border border-slate-200 bg-slate-50 p-3" :disabled="disabled">
    <legend class="text-xs font-semibold text-slate-700">确认实际付款</legend>
    <label class="text-xs text-slate-600">付款金额 *<input v-model="model.amount" class="expense-input mt-1" type="number" min="0.01" step="0.01" /></label>
    <label class="text-xs text-slate-600">付款日期 *<input v-model="model.date" class="expense-input mt-1" type="date" /></label>
    <label class="col-span-2 text-xs text-slate-600">付款流水号 *<input v-model.trim="model.reference" class="expense-input mt-1" maxlength="128" /></label>
    <label class="text-xs text-slate-600">结算方式 *<ExpenseSelect v-model="model.settlementMethod" :options="methods" aria-label="付款结算方式" /></label>
    <label class="col-span-2 text-xs text-slate-600">付款凭证 *<input type="file" accept=".pdf,.png,.jpg,.jpeg" class="mt-1 block w-full text-xs" @change="emit('proof', $event.target.files?.[0] || null)" /></label>
    <p class="col-span-2 text-xs text-slate-500">实际转账完成后填写以上信息并确认，付款记录将随单据保存。</p>
  </fieldset>
</template>
