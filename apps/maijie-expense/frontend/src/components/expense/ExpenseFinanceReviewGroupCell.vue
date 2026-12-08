<script setup>
import { computed, ref, watch } from "vue";
import ExpenseMatterGroupLabel from "./ExpenseMatterGroupLabel.vue";
import ExpenseItemFileLink from "./ExpenseItemFileLink.vue";
import { accountingBearerLabels, expenseOwnershipLabel, selectedAccountingDepartments } from "@/utils/accountingDepartment";
import { expenseAccountingSubject } from "@/utils/expenseItemTable";

const props = defineProps({
  entries: { type: Array, required: true }, column: { type: Object, required: true },
  category: String, employees: { type: Array, default: () => [] },
  editable: Boolean, editDisabled: Boolean, editLabel: String,
});
const emit = defineEmits(["preview", "edit"]);
const expanded = ref(false);
const files = computed(() => ["receipts", "attachments"].includes(props.column.key));
const values = computed(() => {
  const grouped = new Map();
  for (const entry of props.entries) {
    const { item, matterGroup } = entry;
    const field = props.column.key;
    let text, identity;
    if (files.value) {
      const attachments = field === "receipts" ? item.receiptFiles || [] : [...(item.routeFiles || []), ...(item.supplementFiles || [])];
      if (!attachments.length) continue;
      identity = item.id;
    } else if (field === "matterGroup") {
      identity = matterGroup?.id || item.matterGroupId || "";
    } else if (field === "accountingSubject") {
      text = expenseAccountingSubject(item) || "未填写";
    } else if (field === "accountingDepartment") {
      text = expenseOwnershipLabel(item, props.employees) || "未填写";
      identity = [item.expenseAttribution, selectedAccountingDepartments(item, props.employees).map(row => row.id)];
    } else if (field === "accountingBearers") {
      text = accountingBearerLabels(item, props.employees, true).join("\n");
      // Keep people, departments and original per-invoice allocations distinct,
      // including people who have the same name. Never infer new allocations.
      identity = [item.expenseAttribution, item.projectId, item.projectBearers, item.accountingDepartment];
    } else if (field === "project") {
      text = item.expenseAttribution === "project" ? item.projectName || item.projectId || "未填写" : "—";
      identity = [item.expenseAttribution === "project", item.projectId];
    } else {
      text = item[field] || "未填写";
    }
    const key = JSON.stringify([identity, text]);
    if (!grouped.has(key)) grouped.set(key, { key, entry, text, indexes: [] });
    grouped.get(key).indexes.push(entry.index + 1);
  }
  return [...grouped.values()];
});
const shown = computed(() => expanded.value ? values.value : values.value.slice(0, 2));
watch(() => props.entries, () => { expanded.value = false; });
</script>

<template>
  <div class="expense-review-group-values">
    <div v-for="value in shown" :key="value.key" :title="`对应第 ${value.indexes.join('、')} 笔费用`">
      <small v-if="files || column.key === 'accountingBearers'" class="block text-xs text-slate-500">
        {{ value.indexes.length > 1 ? `每笔（共 ${value.indexes.length} 笔）` : `第 ${value.indexes[0]} 笔` }}
      </small>
      <ExpenseItemFileLink v-if="files" :item="value.entry.item" :index="value.entry.index" :kind="column.key" @preview="emit('preview', $event)" />
      <button v-else-if="editable" type="button" class="expense-editable-value whitespace-pre-line text-left" :disabled="editDisabled"
        :aria-label="editLabel || `修改${category}的${column.label}：${value.text}`" aria-haspopup="dialog" @click.stop="emit('edit', $event)"><ExpenseMatterGroupLabel v-if="column.key === 'matterGroup'" :group="value.entry.matterGroup" /><template v-else>{{ value.text }}</template></button>
      <ExpenseMatterGroupLabel v-else-if="column.key === 'matterGroup'" :group="value.entry.matterGroup" />
      <span v-else class="whitespace-pre-line">{{ value.text }}</span>
    </div>
    <span v-if="!values.length" class="text-xs text-slate-500">无</span>
    <button v-if="values.length > 2" type="button" class="text-left text-xs text-blue-600 hover:underline"
      :aria-label="`${expanded ? '收起' : '展开'}${category}的全部${column.label}`" :aria-expanded="expanded" @click="expanded = !expanded">
      {{ expanded ? '收起' : `另 ${values.length - 2} 项` }}
    </button>
  </div>
</template>

<style scoped>
.expense-review-group-values { display: flex; flex-direction: column; gap: 6px; overflow-wrap: anywhere; }
</style>
