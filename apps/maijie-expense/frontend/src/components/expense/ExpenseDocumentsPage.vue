<script setup>
import { computed, onBeforeUnmount, shallowRef, useTemplateRef, watch } from "vue";
import { Search, Trash2, TriangleAlert } from "lucide-vue-next";
import PlatformConfirmDialog from "@platform-ui/PlatformConfirmDialog.vue";

import ExpenseDateRangePicker from "@/components/expense/ExpenseDateRangePicker.vue";
import ExpenseDetailDrawer from "@/components/expense/ExpenseDetailDrawer.vue";
import { apiGet } from "@/api";
import ExpensePagination from "@/components/expense/ExpensePagination.vue";
import ExpenseSelect from "@/components/expense/ExpenseSelect.vue";
import ExpenseStatusBadge from "@/components/expense/ExpenseStatusBadge.vue";
import { formatCurrency } from "@/utils/formatters";
import { documentStatusLabel } from "@/utils/expenseStatuses";
import { claimReturnNotice } from "@/utils/expenseReturnNotice";
import { useRemoteExpenseList } from "@/composables/useRemoteExpenseList";

const props = defineProps({
  claims: { type: Array, default: () => [] },
  openClaim: { type: Object, default: null },
  pageTitle: { type: String, default: "我的报销单" },
  readOnlyApproval: { type: Boolean, default: false },
  returnedCount: { type: Number, default: 0 },
  returnNoticeError: { type: String, default: "" },
});

const emit = defineEmits(["edit", "withdraw", "read-cc", "delete", "refresh-return-notice", "dirty-change", "busy-change"]);

const query = shallowRef("");
const status = shallowRef("all");
const documentType = shallowRef("all");
const currentNode = shallowRef("all");
const startDate = shallowRef("");
const endDate = shallowRef("");
const selectedClaim = shallowRef(null);
const deleteTarget = shallowRef(null);
const deleting = shallowRef(false);
const deleteError = shallowRef("");
const desktopMedia = window.matchMedia("(min-width: 768px)");
const desktop = shallowRef(desktopMedia.matches);
const canDeleteFromList = computed(() => desktop.value && !props.readOnlyApproval);
const showReturnNotices = computed(() => desktop.value && !props.readOnlyApproval);
const returnNotices = computed(() => new Map(pagedClaims.value.map(claim => [claim.id, claimReturnNotice(claim)])));
function updateDesktop(event) { desktop.value = event.matches; }
desktopMedia.addEventListener("change", updateDesktop);
let disposed = false;
let detailRequestId = 0;
const tableScroll = useTemplateRef("tableScroll");
const scrollbar = useTemplateRef("scrollbar");
let scrollFrame = 0;
const statusOptions = [
  { value: "all", label: "全部" },
  { value: "draft", label: "待提交" },
  { value: "submitted", label: "已提交" },
  { value: "returned", label: "已退回" },
  { value: "completed", label: "已完成" },
];
const documentTypeFilterOptions = computed(() => [
  { value: "all", label: "全部类型" },
  ...["普通报销单", "专用报销单"].map((item) => ({ value: item, label: item })),
]);
const currentNodeFilterOptions = computed(() => [
  { value: "all", label: "全部节点" },
  ...(listOptions.value.nodes || []).filter(Boolean).map((item) => ({ value: item, label: item })),
]);

const visibleClaims = computed(() => {
  const keyword = query.value.trim().toLowerCase();
  return pagedClaims.value.filter((claim) => {
    const matchesStatus = status.value === "all"
      || (status.value === "submitted" && !["draft", "returned"].includes(claim.status))
      || (status.value === "completed" && ["paid", "completed"].includes(claim.status))
      || claim.status === status.value;
    const matchesKeyword = !keyword || [claim.claimNumber, claim.reason, claim.applicant]
      .join(" ").toLowerCase().includes(keyword);
    const matchesStart = !startDate.value || claim.date >= startDate.value;
    const matchesEnd = !endDate.value || claim.date <= endDate.value;
    const matchesDocumentType = documentType.value === "all" || claim.documentType === documentType.value;
    const matchesCurrentNode = currentNode.value === "all" || claim.currentNode === currentNode.value;
    return matchesStatus && matchesKeyword && matchesStart && matchesEnd && matchesDocumentType && matchesCurrentNode;
  });
});
const { page, pages, rows: pagedClaims, total, error: listError, options: listOptions, setPage, refresh: refreshList } = useRemoteExpenseList(
  props.readOnlyApproval ? "/api/maijie-expense/cc" : "/api/maijie-expense/claims",
  () => ({ query: query.value, status: status.value, documentType: documentType.value, node: currentNode.value, startDate: startDate.value, endDate: endDate.value }),
  () => props.claims,
);

async function openClaim(claim) {
  if (deleteTarget.value) return;
  const requestId = ++detailRequestId;
  try { if (claim.recordId) claim = { ...claim, ...(await apiGet(`/api/maijie-expense/claims/${claim.recordId}`)).item }; }
  catch (reason) { listError.value = reason?.message || "单据详情加载失败"; return; }
  if (requestId !== detailRequestId) return;
  if (!props.readOnlyApproval && claim.canEdit) {
    emit("edit", claim);
    return;
  }
  if (props.readOnlyApproval && claim.ccRecordId && !claim.ccReadAt) emit("read-cc", claim.ccRecordId);
  selectedClaim.value = claim;
}

function showReturnedClaims() {
  query.value = "";
  documentType.value = "all";
  currentNode.value = "all";
  startDate.value = "";
  endDate.value = "";
  status.value = "returned";
  setPage(1);
}

function requestDelete(claim) {
  if (!canDeleteFromList.value || claim.status !== "draft" || claim.canDelete !== true || deleting.value) return;
  ++detailRequestId;
  deleteError.value = "";
  deleteTarget.value = claim;
}
function cancelDelete() {
  if (deleting.value) return;
  deleteTarget.value = null;
  deleteError.value = "";
}
function confirmDelete() {
  if (!deleteTarget.value || deleting.value) return;
  deleting.value = true;
  deleteError.value = "";
  const target = deleteTarget.value;
  emit("delete", target, async result => {
    if (disposed) return;
    deleting.value = false;
    if (!result?.ok) { deleteError.value = result?.error || "删除失败，请重试"; return; }
    deleteTarget.value = null;
    await refreshList();
    tableScroll.value?.focus();
  });
}

function withdraw(payload, complete) {
  emit("withdraw", payload, result => {
    if (disposed) return;
    complete?.(result);
    if (result?.ok) {
      selectedClaim.value = result.item.status === "draft" ? null : result.item;
      void refreshList();
    }
  });
}

function syncScroll() {
  if (scrollFrame) return;
  scrollFrame = window.requestAnimationFrame(() => {
    scrollFrame = 0;
    if (tableScroll.value && scrollbar.value) tableScroll.value.scrollLeft = scrollbar.value.scrollLeft;
  });
}

watch(() => props.openClaim, (claim) => {
  if (claim) openClaim(claim);
}, { immediate: true, deep: true });

onBeforeUnmount(() => { disposed = true; ++detailRequestId; window.cancelAnimationFrame(scrollFrame); desktopMedia.removeEventListener("change", updateDesktop); });
</script>

<template>
  <div class="expense-page expense-documents-page flex min-h-0 flex-1 flex-col">
    <section class="expense-table-panel flex min-h-0 flex-1 flex-col overflow-hidden rounded-lg border border-slate-200 bg-white shadow-sm" :inert="Boolean(deleteTarget)">
      <div class="expense-table-toolbar flex shrink-0 flex-wrap items-center justify-between gap-3 border-b border-slate-200 px-3 py-2">
        <div class="flex min-w-0 items-center gap-2"><h1 class="truncate text-sm font-semibold text-slate-800">{{ pageTitle }}</h1><span class="text-xs text-slate-400">{{ total }} 条</span></div>
        <div class="ml-auto flex flex-nowrap items-center justify-end gap-2 max-sm:w-full">
          <ExpenseDateRangePicker v-model:start="startDate" v-model:end="endDate" aria-label="筛选报销单日期范围" />
        </div>
      </div>

      <div v-if="showReturnNotices && returnedCount" class="flex shrink-0 items-center gap-2 border-b border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-800" role="status">
        <TriangleAlert class="h-4 w-4 shrink-0" aria-hidden="true" />
        <span class="min-w-0 flex-1">有 <strong>{{ returnedCount }}</strong> 笔报销单被退回，请按退回意见修改后重新提交。</span>
        <button type="button" class="shrink-0 rounded px-2 py-1 font-semibold underline underline-offset-2 hover:bg-amber-100 focus-visible:outline focus-visible:outline-2 focus-visible:outline-amber-700" @click="showReturnedClaims">查看待修改</button>
      </div>
      <p v-if="showReturnNotices && returnNoticeError" class="shrink-0 px-3 py-2 text-xs text-rose-600" role="alert">{{ returnNoticeError }}<button type="button" class="ml-2 text-blue-700 underline" @click="emit('refresh-return-notice')">重试退回提醒</button></p>
      <p v-if="listError" class="px-3 py-2 text-xs text-rose-600" role="alert">{{ listError }}<button type="button" class="ml-2 text-blue-700" @click="refreshList">重试</button></p>
      <div ref="tableScroll" class="expense-table-scroll min-h-0 flex-1 overflow-x-hidden overflow-y-auto" :tabindex="canDeleteFromList ? -1 : undefined">
        <table class="expense-table expense-grid-table min-w-[1160px] table-fixed border-separate border-spacing-0">
          <caption class="sr-only">{{ pageTitle }}</caption>
          <colgroup><col class="w-[190px]" /><col class="w-[150px]" /><col class="w-[250px]" /><col class="w-[140px]" /><col class="w-[140px]" /><col class="w-[170px]" /><col class="w-[120px]" /></colgroup>
          <thead class="sticky top-0 z-30 bg-white">
            <tr class="expense-table-heading-row"><th>报销单号</th><th>申请人</th><th>报销事由</th><th>单据类型</th><th class="text-right">金额</th><th>当前节点</th><th>状态</th></tr>
            <tr class="expense-table-filter-row">
              <th colspan="3"><label class="expense-table-search"><Search class="h-3.5 w-3.5" /><input v-model.trim="query" type="search" placeholder="单号、事由或申请人" aria-label="搜索我的报销单" /></label></th>
              <th><ExpenseSelect v-model="documentType" :options="documentTypeFilterOptions" variant="table" aria-label="筛选单据类型" :min-menu-width="150" /></th>
              <th></th>
              <th><ExpenseSelect v-model="currentNode" :options="currentNodeFilterOptions" variant="table" aria-label="筛选当前节点" :min-menu-width="160" /></th>
              <th><ExpenseSelect v-model="status" :options="statusOptions" variant="table" aria-label="筛选状态" /></th>
            </tr>
          </thead>
          <tbody>
            <tr v-for="claim in pagedClaims" :key="claim.id" class="cursor-pointer focus-visible:outline focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-blue-500" tabindex="0" @click="openClaim(claim)" @keydown.enter.self="openClaim(claim)" @keydown.space.prevent.self="openClaim(claim)">
              <td><button type="button" class="block w-full text-left" :aria-label="`打开${claim.claimNumber}详情`" @click.stop="openClaim(claim)"><strong class="text-slate-900">{{ claim.claimNumber }}</strong><small>{{ claim.date }}</small></button></td>
              <td><strong>{{ claim.applicant }}</strong><small>{{ claim.department }}</small></td>
              <td class="max-w-[310px]"><strong class="block truncate" :title="claim.reason">{{ claim.reason }}</strong><div v-if="showReturnNotices && returnNotices.get(claim.id)" class="mt-1 line-clamp-2 break-words text-xs text-amber-700" :title="`退回意见：${returnNotices.get(claim.id).message}`">退回意见：{{ returnNotices.get(claim.id).message }}</div></td>
              <td><span class="expense-soft-badge">{{ claim.documentType }}</span></td>
              <td class="text-right"><strong class="text-slate-950">{{ formatCurrency(claim.amount) }}</strong><small>{{ claim.invoiceCount }} 张票据</small></td>
              <td><strong>{{ claim.currentNode }}</strong><small>{{ claim.nodeHint }}</small></td>
              <td :class="{ 'expense-document-status-actions': canDeleteFromList }"><div class="flex items-center justify-between gap-1"><ExpenseStatusBadge :class="canDeleteFromList ? 'shrink-0 whitespace-nowrap' : ''" :status="showReturnNotices && returnNotices.get(claim.id) ? 'returned' : claim.status" :desktop-label="showReturnNotices && returnNotices.get(claim.id) ? returnNotices.get(claim.id).label : documentStatusLabel(claim, status)" /><button v-if="canDeleteFromList && claim.status === 'draft'" type="button" class="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded text-rose-600 hover:bg-rose-50 disabled:cursor-not-allowed disabled:text-slate-400 disabled:hover:bg-transparent" :disabled="claim.canDelete !== true" :title="claim.deleteBlockedReason || '删除单据及其附件'" :aria-label="`删除报销单 ${claim.claimNumber}`" @click.stop="requestDelete(claim)"><Trash2 class="h-3.5 w-3.5" /></button></div><small v-if="claim.status === 'returned' && claim.returnItems?.length" class="mt-1 block text-[11px] font-semibold text-amber-600">需修改 {{ claim.returnItems.length }} 项</small></td>
            </tr>
            <tr v-if="!visibleClaims.length"><td colspan="7" class="h-52 text-center text-sm text-slate-400">没有符合条件的报销单</td></tr>
          </tbody>
        </table>
      </div>
      <div ref="scrollbar" class="expense-table-horizontal-scroll h-4 shrink-0 overflow-x-scroll overflow-y-hidden border-t border-slate-200 bg-slate-50" role="region" aria-label="横向滚动我的报销单" tabindex="0" @scroll="syncScroll"><div class="h-px w-[1160px]" /></div>

      <ExpensePagination :page="page" :pages="pages" :total="total" :aria-label="`${pageTitle}分页`" @change="setPage" />
    </section>

    <ExpenseDetailDrawer :claim="selectedClaim" :readonly-approval="readOnlyApproval" @close="selectedClaim = null" @withdraw="withdraw" @dirty-change="emit('dirty-change', $event)" @busy-change="emit('busy-change', $event)" />
    <PlatformConfirmDialog :open="Boolean(deleteTarget)" title="删除这张报销单？" :message="`报销单 ${deleteTarget?.claimNumber || ''} 及其费用明细、附件将一并删除，删除后无法恢复。`" :busy="deleting" :error="deleteError" @cancel="cancelDelete" @confirm="confirmDelete" />
  </div>
</template>

<style>
/* Canonical confirmation tokens, confined to this desktop document page. */
@media (min-width: 768px) {
  .expense-documents-page .expense-table td.expense-document-status-actions { padding-right: 12px; padding-left: 12px; }
  :root:has(.expense-documents-page) .platform-confirm-backdrop {
    --mj-layer-confirm: 220;
    --mj-space: 12px;
    --mj-border: #e2e8f0;
    --mj-control-radius: 8px;
    --mj-surface: #fff;
    --mj-text-size: 14px;
    --mj-font: "Microsoft YaHei UI", "PingFang SC", "Microsoft YaHei", sans-serif;
    --mj-body: #475569;
    --mj-text: #0f172a;
    --mj-muted: #64748b;
    --mj-danger: #dc2626;
    --mj-primary: #2563eb;
    --mj-control-height: 36px;
  }
}
</style>
