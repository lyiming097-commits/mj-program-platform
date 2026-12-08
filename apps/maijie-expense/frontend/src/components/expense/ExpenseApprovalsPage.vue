<script setup>
import { computed, onBeforeUnmount, onMounted, ref, shallowRef, useTemplateRef, watch } from "vue";
import { Search } from "lucide-vue-next";

import ExpenseDateRangePicker from "@/components/expense/ExpenseDateRangePicker.vue";
import ExpenseDetailDrawer from "@/components/expense/ExpenseDetailDrawer.vue";
import ExpensePagination from "@/components/expense/ExpensePagination.vue";
import ExpenseSelect from "@/components/expense/ExpenseSelect.vue";
import ExpenseStatusBadge from "@/components/expense/ExpenseStatusBadge.vue";
import { formatCurrency } from "@/utils/formatters";
import { approvalAssigneeLabel, approvalStatusLabel } from "@/utils/expenseStatuses";
import { useExpenseWorkspace } from "@/composables/useExpenseWorkspace";
import { apiGet } from "@/api";
import { useRemoteExpenseList } from "@/composables/useRemoteExpenseList";

const props = defineProps({
  claims: { type: Array, default: () => [] },
  accountingSubjectDefaults: { type: Object, default: null },
  accountingSubjects: { type: Array, default: null },
});

const emit = defineEmits(["add-approver", "decide", "withdraw", "dirty-change", "busy-change"]);

const query = shallowRef("");
const status = shallowRef("all");
const department = shallowRef("all");
const node = shallowRef("all");
const desktopMedia = window.matchMedia("(min-width: 768px)");
const desktop = shallowRef(desktopMedia.matches);
function updateDesktop(event) { desktop.value = event.matches; }
desktopMedia.addEventListener("change", updateDesktop);
const activeNode = computed(() => desktop.value ? "all" : node.value);
const columnWidths = { document: 280, node: 150, applicant: 170, amount: 130, summary: 190, time: 150, status: 140 };
const tableColumns = computed(() => Object.entries(columnWidths).filter(([key]) => key !== "node" || !desktop.value));
const tableMinWidth = computed(() => tableColumns.value.reduce((total, [, width]) => total + width, 0));
const startDate = shallowRef("");
const endDate = shallowRef("");
const selectedClaim = shallowRef(null);
watch(() => selectedClaim.value?.recordId, async (recordId, _previous, onCleanup) => {
  if (!recordId) return;
  let stale = false; onCleanup(() => { stale = true; });
  try {
    const response = await apiGet(`/api/maijie-expense/claims/${recordId}`);
    if (!stale) selectedClaim.value = response.item;
  } catch { if (!stale) selectedClaim.value = null; }
});
const directoryPeople = ref([]);
const directoryDepartments = ref([]);
const directoryLoading = ref(false);
const directoryError = ref("");
const tableScroll = useTemplateRef("tableScroll");
const scrollbar = useTemplateRef("scrollbar");
let scrollFrame = 0;
const departmentOptions = computed(() => (listOptions.value.departments || []).filter(Boolean));
const nodeOptions = computed(() => (listOptions.value.nodes || []).filter(Boolean));
const departmentFilterOptions = computed(() => [{ value: "all", label: "全部部门" }, ...departmentOptions.value.map((item) => ({ value: item, label: item }))]);
const nodeFilterOptions = computed(() => [{ value: "all", label: "全部节点" }, ...nodeOptions.value.map((item) => ({ value: item, label: item }))]);
const statusOptions = [
  { value: "all", label: "全部状态" },
  { value: "pending", label: "待处理" },
  { value: "returned", label: "已退回" },
  { value: "completed", label: "已完成" },
];
const visibleClaims = computed(() => {
  const keyword = query.value.trim().toLowerCase();
  return pagedClaims.value.filter((claim) => {
    const matchesKeyword = !keyword || [claim.claimNumber, claim.reason, claim.applicant]
      .join(" ").toLowerCase().includes(keyword);
    const matchesStatus = status.value === "all"
      || (status.value === "pending" && claim.canApprove)
      || (status.value === "completed" && ["paid", "completed"].includes(claim.status))
      || claim.status === status.value;
    const matchesDepartment = department.value === "all" || claim.department === department.value;
    const matchesNode = activeNode.value === "all" || claim.currentNode === activeNode.value;
    const matchesStart = !startDate.value || claim.date >= startDate.value;
    const matchesEnd = !endDate.value || claim.date <= endDate.value;
    return matchesKeyword && matchesStatus && matchesDepartment && matchesNode && matchesStart && matchesEnd;
  });
});
const { page, pages, rows: pagedClaims, total, options: listOptions, error: listError, setPage, refresh: refreshList } = useRemoteExpenseList(
  "/api/maijie-expense/approvals",
  () => ({ query: query.value, status: status.value, department: department.value, node: activeNode.value, startDate: startDate.value, endDate: endDate.value }),
  () => props.claims,
);

function amendedClaim(claim) {
  selectedClaim.value = claim;
  useExpenseWorkspace().acceptAmendedClaim(claim);
  void refreshList();
}

function withdraw(payload, complete) {
  emit("withdraw", payload, result => {
    complete?.(result);
    if (result?.ok) {
      selectedClaim.value = result.item.status === "draft" ? null : result.item;
      void refreshList();
    }
  });
}

function decide(payload, decision, complete) {
  emit("decide", { ...payload, claimId: payload.claim.recordId, decision, nodeId: payload.claim.currentNodeId, submissionRound: payload.claim.submissionRound, revision: payload.claim.revision }, (result) => {
    complete?.(result);
    if (result?.ok) selectedClaim.value = null;
  });
}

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
    directoryDepartments.value = Array.isArray(response.departments) ? response.departments : [];
    directoryPeople.value = (response.employees || []).map((employee) => ({
      id: String(employee.userId ?? employee.id ?? "").trim(),
      name: String(employee.name ?? employee.rawName ?? employee.userId ?? ""),
      department: employeeDepartment(employee),
      departmentId: String(employee.departments?.[0]?.deptId || employee.departments?.[0]?.id || ""),
      pinyin: String(employee.pinyin || ""),
      pinyinInitials: String(employee.pinyinInitials || ""),
    })).filter((person) => person.id);
  } catch (reason) {
    directoryPeople.value = [];
    directoryDepartments.value = [];
    directoryError.value = reason instanceof Error ? reason.message : "人员目录加载失败，请重试。";
  } finally {
    directoryLoading.value = false;
  }
}

function addApprover(payload, complete) {
  emit("add-approver", payload, (result) => {
    if (result?.ok && result.item) selectedClaim.value = result.item;
    complete?.(result);
  });
}

function syncScroll() {
  if (scrollFrame) return;
  scrollFrame = window.requestAnimationFrame(() => {
    scrollFrame = 0;
    if (tableScroll.value && scrollbar.value) tableScroll.value.scrollLeft = scrollbar.value.scrollLeft;
  });
}

onMounted(loadDirectory);
onBeforeUnmount(() => {
  window.cancelAnimationFrame(scrollFrame);
  desktopMedia.removeEventListener("change", updateDesktop);
});
</script>

<template>
  <div class="expense-page flex min-h-0 flex-1 flex-col">
    <section class="expense-table-panel flex min-h-0 flex-1 flex-col overflow-hidden rounded-lg border border-slate-200 bg-white shadow-sm">
      <div class="expense-table-toolbar flex shrink-0 flex-wrap items-center justify-between gap-3 border-b border-slate-200 px-3 py-2">
        <h1 class="text-sm font-semibold text-slate-800">审批任务</h1>
        <div class="ml-auto flex flex-nowrap items-center justify-end gap-2 max-sm:w-full">
          <ExpenseDateRangePicker v-model:start="startDate" v-model:end="endDate" aria-label="筛选审批日期范围" />
        </div>
      </div>

      <p v-if="listError" class="px-3 py-2 text-xs text-rose-600" role="alert">{{ listError }}<button type="button" class="ml-2 text-blue-700" @click="refreshList">重试</button></p>
      <div ref="tableScroll" class="expense-table-scroll min-h-0 flex-1 overflow-x-hidden overflow-y-auto">
        <table class="expense-table expense-grid-table table-fixed border-separate border-spacing-0" :style="{ minWidth: `${tableMinWidth}px` }">
          <caption class="sr-only">审批任务</caption>
          <colgroup><col v-for="[key, width] in tableColumns" :key="key" :style="{ width: `${width}px` }" /></colgroup>
          <thead class="sticky top-0 z-30 bg-white">
            <tr class="expense-table-heading-row"><th>报销单</th><th v-if="!desktop">当前节点</th><th>申报人</th><th class="text-right">金额</th><th>核对摘要</th><th>处理时间</th><th>审核状态</th></tr>
            <tr class="expense-table-filter-row">
              <th><label class="expense-table-search"><Search class="h-3.5 w-3.5" /><input v-model.trim="query" type="search" placeholder="单号、事由或申请人" aria-label="搜索待审批报销单" /></label></th>
              <th v-if="!desktop"><ExpenseSelect v-model="node" :options="nodeFilterOptions" variant="table" aria-label="筛选节点" /></th>
              <th><ExpenseSelect v-model="department" :options="departmentFilterOptions" variant="table" aria-label="筛选部门" /></th>
              <th></th>
              <th colspan="2"></th>
              <th><ExpenseSelect v-model="status" :options="statusOptions" variant="table" aria-label="筛选审批状态" /></th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="claim in pagedClaims" :key="claim.id" class="cursor-pointer focus-visible:outline focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-blue-500" tabindex="0" @click="selectedClaim = claim" @keydown.enter.self="selectedClaim = claim" @keydown.space.prevent.self="selectedClaim = claim">
              <td class="max-w-[310px]"><button type="button" class="block w-full text-left" :aria-label="`打开${claim.claimNumber}审批详情`" @click.stop="selectedClaim = claim"><strong class="block truncate text-slate-900" :title="claim.reason">{{ claim.reason }}</strong><small>{{ claim.claimNumber }}</small></button></td>
              <td v-if="!desktop"><span class="expense-soft-badge">{{ claim.currentNode }}</span></td>
              <td><strong>{{ claim.applicant }}</strong><small>{{ claim.department }}</small></td>
              <td class="text-right"><strong class="text-slate-950">{{ formatCurrency(claim.amount) }}</strong></td>
              <td>{{ claim.auditSummary }}</td>
              <td>{{ claim.waitDuration }}</td>
              <td>
                <ExpenseStatusBadge class="h-auto! min-h-6 max-w-full py-0.5 wrap-anywhere" :status="claim.status"
                  :label="approvalStatusLabel(claim)" :desktop-label="approvalStatusLabel(claim)" />
                <small class="wrap-anywhere empty:hidden">{{ approvalAssigneeLabel(claim) }}</small>
              </td>
            </tr>
            <tr v-if="!visibleClaims.length"><td :colspan="tableColumns.length" class="h-52 text-center text-sm text-slate-400">没有符合条件的审批任务</td></tr>
          </tbody>
        </table>
      </div>
      <div ref="scrollbar" class="expense-table-horizontal-scroll h-4 shrink-0 overflow-x-scroll overflow-y-hidden border-t border-slate-200 bg-slate-50" role="region" aria-label="横向滚动审批任务" tabindex="0" @scroll="syncScroll"><div class="h-px" :style="{ width: `${tableMinWidth}px` }" /></div>
      <ExpensePagination :page="page" :pages="pages" :total="total" aria-label="待我审批分页" @change="setPage" />
    </section>

    <ExpenseDetailDrawer
      :claim="selectedClaim"
      approval-mode
      :accounting-subject-defaults="accountingSubjectDefaults" :accounting-subjects="accountingSubjects"
      :approver-people="directoryPeople"
      :organization-departments="directoryDepartments"
      :directory-loading="directoryLoading"
      :directory-error="directoryError"
      @retry-directory="loadDirectory"
      @claim-updated="amendedClaim"
      @close="selectedClaim = null"
      @dirty-change="emit('dirty-change', $event)"
      @busy-change="emit('busy-change', $event)"
      @add-approver="addApprover"
      @withdraw="withdraw"
      @approve="(payload, complete) => decide(payload, 'approve', complete)"
      @return="(payload, complete) => decide(payload, 'return', complete)"
    />
  </div>
</template>
