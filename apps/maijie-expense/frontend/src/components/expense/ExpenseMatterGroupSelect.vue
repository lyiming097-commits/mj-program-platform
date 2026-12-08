<script setup>
import { computed, nextTick } from "vue";
import { Plus } from "@lucide/vue";
import ExpenseSelect from "./ExpenseSelect.vue";
import ExpenseMatterGroupLabel from "./ExpenseMatterGroupLabel.vue";

const props = defineProps({
  groups: { type: Array, required: true },
  filter: { type: Boolean, default: false },
  disabled: Boolean,
  createDisabled: { type: Boolean, default: false },
  allowCreate: { type: Boolean, default: true },
});
const model = defineModel({ type: String, default: "" });
const emit = defineEmits(["create"]);
const createAction = Symbol("create");
const options = computed(() => [
  ...(props.allowCreate ? [{ value: createAction, label: "新建分组", disabled: props.createDisabled || props.groups.length >= 50 }] : []),
  ...(props.filter ? [{ value: "all", label: "全部事项" }] : []),
  ...props.groups.map(group => ({ value: group.id, label: group.name })),
  { value: props.filter ? "unassigned" : "", label: "未分组" },
]);
function select(value) {
  if (value === createAction) {
    if (props.createDisabled || props.groups.length >= 50) return;
    // Let the menu restore focus to its trigger before mounting the dialog.
    nextTick(() => nextTick(() => emit("create")));
  } else {
    model.value = value;
  }
}
</script>

<template>
  <ExpenseSelect :model-value="model" :options="options" :disabled="disabled" variant="table" wrap-label @update:model-value="select">
    <template #selected><span v-if="model == null">请选择事项分组</span><span v-else-if="filter && model === 'all'">全部事项</span><ExpenseMatterGroupLabel v-else :group="groups.find(group => group.id === model)" /></template>
    <template #option="{ option }">
      <span v-if="option.value === createAction" class="inline-flex items-center gap-1 text-blue-600"><Plus class="size-3.5" aria-hidden="true" />新建分组</span>
      <span v-else-if="filter && option.value === 'all'">全部事项</span>
      <ExpenseMatterGroupLabel v-else :group="groups.find(group => group.id === option.value)" />
    </template>
  </ExpenseSelect>
</template>
