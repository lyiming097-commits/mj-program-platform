<script setup>
import { computed } from "vue";
import { workflowStatusLabel } from "@/utils/expenseStatuses";

const props = defineProps({
  status: { type: String, required: true },
  label: { type: String, default: "" },
  desktopLabel: { type: String, default: "" },
});

const statusMeta = computed(() => ({
  draft: { label: "待提交", className: "border-slate-200 bg-slate-100 text-slate-600" },
  approving: { label: "审批中", className: "border-sky-100 bg-sky-50 text-sky-700" },
  finance: { label: "财务审核中", className: "border-blue-100 bg-blue-50 text-blue-700" },
  payment: { label: "付款确认中", className: "border-indigo-100 bg-indigo-50 text-indigo-700" },
  returned: { label: "退回待修改", className: "border-amber-100 bg-amber-50 text-amber-700" },
  completed: { label: "已完成", className: "border-emerald-100 bg-emerald-50 text-emerald-700" },
  paid: { label: "已付款", className: "border-emerald-100 bg-emerald-50 text-emerald-700" },
}[props.status] || { label: props.status, className: "border-slate-200 bg-slate-50 text-slate-600" }));

const displayLabel = computed(() => props.label || statusMeta.value.label);
const desktopDisplayLabel = computed(() => props.desktopLabel || workflowStatusLabel(props.status));
</script>

<template>
  <span class="inline-flex h-6 items-center gap-1.5 rounded-md border px-2 text-xs font-semibold" :class="statusMeta.className">
    <span class="h-1.5 w-1.5 rounded-full bg-current" />
    <span class="hidden md:inline">{{ desktopDisplayLabel }}</span>
    <span class="md:hidden">{{ displayLabel }}</span>
  </span>
</template>
