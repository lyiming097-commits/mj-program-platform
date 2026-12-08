<script setup>
import { computed, onMounted, ref, shallowRef } from "vue";
import { ArrowDown, ArrowUp, BellRing, GitBranch, LoaderCircle, Pencil, Plus, Save, Send, Trash2, UserCheck } from "lucide-vue-next";

import { apiGet } from "@/api";
import { useExpenseConfiguration } from "@/composables/useExpenseConfiguration";
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import WorkflowNodeDialog from "@/components/expense/settings/WorkflowNodeDialog.vue";
import ExpenseConfirmDialog from "@/components/expense/ExpenseConfirmDialog.vue";
import { useExpenseLeaveGuard } from "@/composables/useExpenseLeaveGuard";
import { useExpenseSettingsState } from "@/composables/useExpenseSettingsState";

const emit = defineEmits(["saved", "error", "dirty-change", "busy-change"]);
const fallbackWorkflow = [
  { id: "apply", name: "报销申请", owner: "申请人", type: "start", description: "提交报销单", required: true, assigneeIds: [], assigneeNames: [] },
  { id: "department", name: "部门负责人审批", owner: "审批人", type: "approval", mode: "或签", description: "审批人审核", required: false, assigneeIds: [], assigneeNames: [] },
  { id: "finance", name: "财务审核", owner: "财务", type: "approval", mode: "或签", description: "财务审核", required: false, assigneeIds: [], assigneeNames: [] },
  { id: "payment", name: "付款确认", owner: "财务", type: "approval", mode: "或签", description: "财务付款确认", required: false, assigneeIds: [], assigneeNames: [] },
  { id: "result-cc", name: "审批结果抄送", owner: "抄送人", type: "cc", description: "审批完成后只读接收结果", required: false, assigneeIds: [], assigneeNames: [] },
  { id: "archive", name: "完成", owner: "系统", type: "end", description: "审批完成", required: true, assigneeIds: [], assigneeNames: [] },
];
const { data: workflow, dirty: workflowDirty, loaded, loading, saving, error, load, save: persistWorkflow } = useExpenseConfiguration("workflow", fallbackWorkflow);
const people = ref([]);
const directoryLoading = ref(false);
const directoryError = ref("");
const editorOpen = shallowRef(false);
const editingIndex = shallowRef(-1);
const insertionIndex = shallowRef(-1);
const editorNode = shallowRef(null);
const validationError = shallowRef("");
const removeNodeIndex = shallowRef(-1);
const editorDirty = shallowRef(false);
const dirty = computed(() => workflowDirty.value || editorDirty.value);
const busy = computed(() => loading.value || saving.value);
useExpenseSettingsState(emit, dirty, busy);
const { confirmOpen, requestLeave, cancelLeave, discardLeave } = useExpenseLeaveGuard(editorDirty, busy);
function closeEditor() { requestLeave(() => { editorOpen.value = false; editorDirty.value = false; }); }

const nodeIcons = { start: Send, approval: UserCheck, condition: GitBranch, cc: BellRing, end: Send };
const nodeTypeLabels = { start: "开始", approval: "审批节点", condition: "条件分支", cc: "抄送节点", end: "结束" };
const conditionFieldLabels = { amount: "报销金额", company: "公司抬头", department: "所在部门", bearerDepartment: "承担部门", documentType: "单据类型", category: "费用类型" };
const conditionOperatorLabels = { eq: "等于", neq: "不等于", contains: "包含", gt: "大于", gte: "大于等于", lt: "小于", lte: "小于等于" };
const editableNodes = computed(() => workflow.value.filter((node) => !node.required).length);

function employeeDepartment(employee) {
  const department = Array.isArray(employee.departments) ? employee.departments.find((item) => item && typeof item === "object") : null;
  return String(department?.name || employee.departmentName || "未分配部门");
}

async function loadDirectory() {
  if (directoryLoading.value) return;
  directoryLoading.value = true;
  directoryError.value = "";
  try {
    const response = await apiGet("/api/maijie-expense/directory");
    people.value = (response.employees || []).map((employee) => ({
      id: String(employee.userId ?? employee.id ?? "").trim(),
      name: String(employee.name ?? employee.rawName ?? employee.userId ?? ""),
      department: employeeDepartment(employee),
      pinyin: String(employee.pinyin || ""),
      pinyinInitials: String(employee.pinyinInitials || ""),
    })).filter((person) => person.id);
  } catch (reason) {
    people.value = [];
    directoryError.value = reason instanceof Error ? reason.message : "人员目录加载失败，请重试。";
  } finally {
    directoryLoading.value = false;
  }
}

function nodeSummary(node) {
  if (node.assignmentRule === "departmentManager") return "对应部门主管 · 子组未配置时沿上级查找";
  if (node.assignmentRule === "company") return "按公司分配付款确认人";
  if (node.type === "condition") {
    const condition = node.condition || {};
    return `若${conditionFieldLabels[condition.field] || condition.field || "字段"}${conditionOperatorLabels[condition.operator] || condition.operator || "判断"}${condition.value || "未填写"}，则执行下一节点`;
  }
  const assignees = node.assigneeNames?.join("、") || node.owner || "未设置";
  if (node.type === "cc") {
    const source = node.assigneeNames?.length ? assignees : `系统身份：${node.owner || "抄送人"}`;
    return `${source} · 审批完成后只读接收结果`;
  }
  return node.type === "approval" ? `${assignees} · ${node.mode || "或签"}` : assignees;
}

function openEditor(index = -1, type = "approval", afterIndex = -1) {
  if (busy.value || !loaded.value) return;
  editingIndex.value = index;
  insertionIndex.value = afterIndex >= 0 ? afterIndex + 1 : Math.max(workflow.value.length - 1, 1);
  editorNode.value = index >= 0 ? { ...workflow.value[index] } : { type };
  editorOpen.value = true;
}

function saveNode(node) {
  const next = { ...node, id: node.id || `workflow-${Date.now()}-${Math.random().toString(16).slice(2, 8)}` };
  if (editingIndex.value >= 0) workflow.value.splice(editingIndex.value, 1, next);
  else workflow.value.splice(insertionIndex.value, 0, next);
  editorOpen.value = false;
  validationError.value = "";
}

function moveNode(index, direction) {
  const target = index + direction;
  if (index <= 0 || index >= workflow.value.length - 1 || target <= 0 || target >= workflow.value.length - 1) return;
  const [node] = workflow.value.splice(index, 1);
  workflow.value.splice(target, 0, node);
  validationError.value = "";
}

function removeNode(index) {
  if (workflow.value[index]?.required) return;
  workflow.value.splice(index, 1);
  validationError.value = "";
}

function requestRemoveNode(index) {
  if (workflow.value[index]?.required) return;
  removeNodeIndex.value = index;
}

function cancelRemoveNode() { removeNodeIndex.value = -1; }
function confirmRemoveNode() {
  const index = removeNodeIndex.value;
  removeNodeIndex.value = -1;
  if (index >= 0) removeNode(index);
}

function validateWorkflow() {
  if (workflow.value[0]?.type !== "start" || workflow.value.at(-1)?.type !== "end") return "流程必须以报销申请开头、完成节点结尾。";
  if (!workflow.value.some((node) => node.type === "approval")) return "至少保留一个审批节点。";
  const invalidCondition = workflow.value.findIndex((node, index) => node.type === "condition" && !["approval", "cc"].includes(workflow.value[index + 1]?.type));
  if (invalidCondition >= 0) return `第 ${invalidCondition + 1} 个条件节点后必须紧跟审批或抄送节点。`;
  return "";
}

async function saveFlow() {
  if (busy.value || !loaded.value || editorOpen.value) return;
  validationError.value = validateWorkflow();
  if (validationError.value) return;
  try {
    await persistWorkflow();
    emit("saved", "审批流程已保存，新提交的单据将使用新流程");
  } catch (reason) {
    emit("error", reason instanceof Error ? reason.message : "审批流程保存失败");
  }
}

onMounted(loadDirectory);
</script>

<template>
  <div class="min-h-[560px] bg-slate-50">
    <header class="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 bg-white px-5 py-4">
      <div><p class="text-xs font-semibold text-blue-600">当前生效流程</p><h2 class="mt-1 text-lg font-bold text-slate-950">报销审批流程</h2><p class="mt-1 text-xs text-slate-400">{{ editableNodes }} 个可配置节点 · 已提交单据继续使用原流程快照</p></div>
      <div class="flex gap-2"><button type="button" class="expense-button-secondary" :disabled="loading || saving || !loaded" @click="openEditor()"><Plus class="h-4 w-4" />添加流程节点</button><button type="button" class="expense-button-primary" :disabled="loading || saving || !loaded" @click="saveFlow"><Save class="h-4 w-4" />{{ saving ? "保存中..." : "保存流程" }}</button></div>
    </header>

    <button v-if="!loading && !loaded" type="button" class="expense-button-secondary m-5" @click="load">重新加载流程</button>
    <div v-if="loading" class="flex min-h-[380px] items-center justify-center gap-2 text-sm text-slate-400"><LoaderCircle class="h-4 w-4 animate-spin" />正在读取流程配置...</div>
    <div v-else :inert="saving || !loaded" class="mx-auto max-w-[920px] p-5">
      <p v-if="error || validationError" class="mb-4 rounded-lg border border-rose-200 bg-rose-50 px-4 py-3 text-sm text-rose-700" role="alert">{{ validationError || error }}</p>
      <ol class="space-y-3" aria-label="报销审批流程">
        <li v-for="(node, index) in workflow" :key="node.id" class="rounded-lg border border-slate-200 bg-white shadow-sm">
          <div class="flex items-center gap-4 p-4">
            <span class="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-blue-50 text-blue-700"><component :is="nodeIcons[node.type]" class="h-5 w-5" /></span>
            <div class="min-w-0 flex-1"><span class="text-[11px] font-semibold text-slate-400">{{ String(index + 1).padStart(2, "0") }} · {{ nodeTypeLabels[node.type] }}</span><h3 class="mt-0.5 text-sm font-bold text-slate-900">{{ node.name }}</h3><p class="mt-1 text-xs text-slate-500">{{ nodeSummary(node) }}<span v-if="node.description"> · {{ node.description }}</span></p></div>
            <span v-if="node.required" class="rounded-md bg-slate-100 px-2.5 py-1 text-xs font-semibold text-slate-500">系统节点</span>
            <div v-else class="flex shrink-0 items-center gap-1">
              <button type="button" class="expense-icon-button" :disabled="index <= 1" :aria-label="`上移${node.name}`" :title="`上移${node.name}`" @click="moveNode(index, -1)"><ArrowUp class="h-4 w-4" /></button>
              <button type="button" class="expense-icon-button" :disabled="index >= workflow.length - 2" :aria-label="`下移${node.name}`" :title="`下移${node.name}`" @click="moveNode(index, 1)"><ArrowDown class="h-4 w-4" /></button>
              <button type="button" class="expense-icon-button" :aria-label="`编辑${node.name}`" :title="`编辑${node.name}`" @click="openEditor(index)"><Pencil class="h-4 w-4" /></button>
              <button type="button" class="expense-icon-button text-rose-600" :aria-label="`删除${node.name}`" :title="`删除${node.name}`" @click="requestRemoveNode(index)"><Trash2 class="h-4 w-4" /></button>
            </div>
          </div>
          <div v-if="node.type !== 'end'" class="flex flex-wrap items-center gap-2 border-t border-slate-100 bg-slate-50 px-4 py-2 text-xs text-slate-500"><span>在此后添加</span><button type="button" class="expense-button-secondary h-7 min-h-7 px-2 text-xs" @click="openEditor(-1, 'approval', index)">审批</button><button type="button" class="expense-button-secondary h-7 min-h-7 px-2 text-xs" @click="openEditor(-1, 'condition', index)">条件</button><button type="button" class="expense-button-secondary h-7 min-h-7 px-2 text-xs" @click="openEditor(-1, 'cc', index)">抄送</button></div>
        </li>
      </ol>
    </div>

    <WorkflowNodeDialog :open="editorOpen" :node="editorNode" :people="people" :directory-loading="directoryLoading" :directory-error="directoryError" @retry-directory="loadDirectory" @dirty-change="editorDirty = $event" @close="closeEditor" @save="saveNode" />
    <Teleport to="body"><div v-if="removeNodeIndex >= 0" class="fixed inset-0 z-[205] flex items-center justify-center bg-slate-950/35 p-4" v-backdrop-dismiss="cancelRemoveNode"><section class="w-full max-w-sm rounded-lg bg-white p-5 shadow-xl" role="dialog" aria-modal="true" aria-label="确认删除流程节点" @click.stop><h2 class="text-base font-bold text-slate-900">删除这个流程节点？</h2><p class="mt-2 text-sm text-slate-500">{{ workflow[removeNodeIndex]?.name }}。删除后需保存流程才会生效。</p><footer class="mt-5 flex justify-end gap-2"><button type="button" class="expense-button-secondary" @click="cancelRemoveNode">取消</button><button type="button" class="expense-button-warning" @click="confirmRemoveNode">确认删除</button></footer></section></div></Teleport>
    <ExpenseConfirmDialog :open="confirmOpen" @cancel="cancelLeave" @confirm="discardLeave" />
  </div>
</template>
