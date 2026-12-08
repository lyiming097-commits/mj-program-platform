<script setup>
import { computed, reactive, shallowRef, watch } from "vue";
import { X } from "lucide-vue-next";

import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import ExpenseSelect from "@/components/expense/ExpenseSelect.vue";
import ExpenseEmployeePicker from "@/components/expense/ExpenseEmployeePicker.vue";

const props = defineProps({
  open: { type: Boolean, default: false },
  node: { type: Object, default: null },
  people: { type: Array, default: () => [] },
  directoryLoading: { type: Boolean, default: false },
  directoryError: { type: String, default: "" },
});
const emit = defineEmits(["close", "save", "dirty-change", "retry-directory"]);
const snapshot = shallowRef("");
const personPickerOpen = shallowRef(false);
const assignmentRule = computed(() => props.node?.assignmentRule || "");

const draft = reactive({
  id: "",
  name: "",
  type: "approval",
  ownerKind: "role",
  ownerRole: "审批人",
  personId: "",
  mode: "或签",
  description: "",
  conditionField: "amount",
  conditionOperator: "gte",
  conditionValue: "",
});

const nodeTypeOptions = [
  { value: "approval", label: "审批节点" },
  { value: "condition", label: "条件分支" },
  { value: "cc", label: "抄送节点" },
];
const ownerKindOptions = [{ value: "role", label: "按系统身份" }, { value: "person", label: "指定人员" }];
const ownerRoleOptions = [{ value: "审批人", label: "审批人" }, { value: "财务", label: "财务" }, { value: "抄送人", label: "抄送人" }];
const modeOptions = [{ value: "或签", label: "任一人通过" }, { value: "会签", label: "全部人员通过" }];
const conditionFieldOptions = [
  { value: "amount", label: "报销金额" },
  { value: "company", label: "公司抬头" },
  { value: "department", label: "所在部门" },
  { value: "bearerDepartment", label: "承担部门" },
  { value: "documentType", label: "单据类型" },
  { value: "category", label: "费用类型" },
];
const conditionOperatorOptions = [
  { value: "eq", label: "等于" },
  { value: "neq", label: "不等于" },
  { value: "contains", label: "包含" },
  { value: "gt", label: "大于" },
  { value: "gte", label: "大于等于" },
  { value: "lt", label: "小于" },
  { value: "lte", label: "小于等于" },
];
const canSave = computed(() => {
  if (!draft.name.trim()) return false;
  if (draft.type === "condition") return Boolean(draft.conditionField && draft.conditionOperator && draft.conditionValue.trim());
  if (draft.type === "cc") return true;
  if (assignmentRule.value) return true;
  if (draft.ownerKind === "person") return Boolean(draft.personId);
  return Boolean(draft.ownerRole);
});

watch(() => [props.open, props.node], () => {
  if (!props.open) return;
  const node = props.node || {};
  const personId = node.assigneeIds?.[0] || "";
  Object.assign(draft, {
    id: node.id || "",
    name: node.name || (node.type === "condition" ? "条件分支" : node.type === "cc" ? "结果抄送" : "审批节点"),
    type: node.type || "approval",
    ownerKind: personId ? "person" : "role",
    ownerRole: personId ? "审批人" : node.owner || (node.type === "cc" ? "抄送人" : "审批人"),
    personId,
    mode: node.mode || "或签",
    description: node.description || "",
    conditionField: node.condition?.field || "amount",
    conditionOperator: node.condition?.operator || "gte",
    conditionValue: String(node.condition?.value || ""),
  });
  snapshot.value = JSON.stringify(draft);
}, { immediate: true, deep: true });
watch(() => props.open && JSON.stringify(draft) !== snapshot.value, (dirty) => emit("dirty-change", dirty), { flush: "sync" });

function save() {
  if (!canSave.value) return;
  if (draft.type === "condition") {
    emit("save", {
      id: draft.id,
      name: draft.name.trim(),
      owner: "系统",
      type: "condition",
      description: draft.description.trim(),
      required: false,
      assigneeIds: [],
      assigneeNames: [],
      condition: { field: draft.conditionField, operator: draft.conditionOperator, value: draft.conditionValue.trim() },
    });
    return;
  }
  const person = props.people.find((item) => item.id === draft.personId);
  const isPerson = draft.type !== "cc" && draft.ownerKind === "person" && person;
  emit("save", {
    ...(assignmentRule.value ? { assignmentRule: assignmentRule.value, companyAssignees: props.node.companyAssignees } : {}),
    id: draft.id,
    name: draft.name.trim(),
    owner: assignmentRule.value ? props.node.owner : draft.type === "cc" ? "抄送人" : isPerson ? person.name : draft.ownerRole,
    type: draft.type,
    mode: draft.type === "approval" ? draft.mode : "",
    description: draft.description.trim(),
    required: props.node?.required || false,
    assigneeIds: isPerson ? [person.id] : [],
    assigneeNames: isPerson ? [person.name] : [],
  });
}
</script>

<template>
  <Teleport to="body">
    <div v-if="open" class="fixed inset-0 z-[210] flex items-center justify-center bg-slate-950/35 p-4" v-backdrop-dismiss="() => emit('close')">
      <section class="w-full max-w-xl rounded-lg bg-white p-5 shadow-xl" :inert="personPickerOpen || undefined" role="dialog" @keydown.esc.stop="emit('close')" aria-modal="true" :aria-label="node?.id ? '编辑流程节点' : '添加流程节点'" @click.stop>
        <header class="flex items-center justify-between gap-3"><div><h2 class="text-base font-bold text-slate-900">{{ node?.id ? "编辑流程节点" : "添加流程节点" }}</h2><p class="mt-1 text-xs text-slate-400">条件控制紧随其后的节点；抄送人员可在待我审批中只读查看</p></div><button type="button" class="expense-icon-button" aria-label="关闭流程节点编辑" @click="emit('close')"><X class="h-4 w-4" /></button></header>
        <div class="mt-5 grid gap-4 sm:grid-cols-2">
          <label class="expense-field"><span>节点类型</span><ExpenseSelect v-model="draft.type" :disabled="Boolean(assignmentRule)" :options="nodeTypeOptions" aria-label="节点类型" /></label>
          <label class="expense-field"><span>节点名称</span><input v-model.trim="draft.name" class="expense-input" maxlength="64" /></label>
          <template v-if="draft.type === 'condition'">
            <label class="expense-field"><span>判断字段</span><ExpenseSelect v-model="draft.conditionField" :options="conditionFieldOptions" aria-label="判断字段" /></label>
            <label class="expense-field"><span>判断方式</span><ExpenseSelect v-model="draft.conditionOperator" :options="conditionOperatorOptions" aria-label="判断方式" /></label>
            <label class="expense-field sm:col-span-2"><span>条件值</span><input v-model.trim="draft.conditionValue" class="expense-input" maxlength="128" placeholder="例如：5000、专用报销单或某个部门" /></label>
          </template>
          <template v-else>
            <p v-if="draft.type === 'cc'" class="sm:col-span-2 rounded-md border border-teal-100 bg-teal-50 px-3 py-2 text-xs leading-5 text-teal-800">该节点固定使用权限设置中的“抄送人”身份。请到“审批设置 → 权限分配 → 抄送人”添加收件人，流程通过后会自动出现在他们的“抄送给我”列表。</p>
            <p v-else-if="assignmentRule" class="sm:col-span-2 text-sm text-slate-600">{{ assignmentRule === 'departmentManager' ? '按报销人所在部门主管分配；子组未设置主管时沿组织上级查找。' : '付款确认按公司分配，沿用已保存的公司与人员对应关系。' }}</p>
            <template v-else>
              <label class="expense-field"><span>负责人来源</span><ExpenseSelect v-model="draft.ownerKind" :options="ownerKindOptions" aria-label="负责人来源" /></label>
              <label v-if="draft.ownerKind === 'role'" class="expense-field"><span>系统身份</span><ExpenseSelect v-model="draft.ownerRole" :options="ownerRoleOptions" aria-label="节点系统身份" /></label>
              <label v-else class="expense-field"><span>指定人员</span><ExpenseEmployeePicker v-model="draft.personId" :employees="people" label="节点指定人员" description="按姓名、人员 ID、拼音或部门搜索，选择此节点的审批人。" :loading="directoryLoading" :error="directoryError" @open-change="personPickerOpen = $event" @retry="emit('retry-directory')" /></label>
              <label v-if="draft.type === 'approval'" class="expense-field"><span>审批方式</span><ExpenseSelect v-model="draft.mode" :options="modeOptions" aria-label="审批方式" /></label>
            </template>
          </template>
          <label class="expense-field sm:col-span-2"><span>节点说明</span><textarea v-model.trim="draft.description" class="expense-input min-h-[86px] resize-none py-2" maxlength="500" placeholder="说明该节点的处理要求" /></label>
        </div>
        <footer class="mt-5 flex justify-end gap-2"><button type="button" class="expense-button-secondary" @click="emit('close')">取消</button><button type="button" class="expense-button-primary" :disabled="!canSave" @click="save">保存节点</button></footer>
      </section>
    </div>
  </Teleport>
</template>
