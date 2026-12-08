<script setup>
import { computed, onBeforeUnmount, onMounted, ref, shallowRef, watch } from "vue";
import { Building2, RefreshCw, Search } from "lucide-vue-next";
import { apiGet, apiPut } from "@/api";
import { matchesDirectorySearchKeyword } from "@platform-ui/directory-search.js";
import ExpenseSelect from "../ExpenseSelect.vue";
import ExpenseConfirmDialog from "../ExpenseConfirmDialog.vue";
import { flattenExpenseDepartments, expenseDepartmentManager } from "@/utils/expenseAttribution";
import { useExpenseSettingsState } from "@/composables/useExpenseSettingsState";
import { useExpenseLeaveGuard } from "@/composables/useExpenseLeaveGuard";

const emit = defineEmits(["saved", "error", "dirty-change", "busy-change"]);
const rows = ref([]), baseline = shallowRef(new Map());
const loading = shallowRef(false), saving = shallowRef(false), loaded = shallowRef(false), supported = shallowRef(false);
const error = shallowRef(""), savedMessage = shallowRef(""), conflict = shallowRef(false);
const revision = shallowRef(0), orgRevision = shallowRef(0);
const initialQuery = new URLSearchParams(window.location.search);
const query = ref(initialQuery.get("departmentSearch") || "");
const status = ref(["enabled", "disabled"].includes(initialQuery.get("departmentStatus")) ? initialQuery.get("departmentStatus") : "all");
const statusOptions = [{ value: "all", label: "全部状态" }, { value: "enabled", label: "已启用" }, { value: "disabled", label: "已停用" }];
const changes = computed(() => rows.value.filter(row => row.enabled !== baseline.value.get(row.id)).map(row => ({ id: row.id, enabled: row.enabled })));
const dirty = computed(() => changes.value.length > 0);
const busy = computed(() => loading.value || saving.value);
useExpenseSettingsState(emit, dirty, busy);
const { confirmOpen, requestLeave, cancelLeave, discardLeave } = useExpenseLeaveGuard(dirty, busy);
const enabledCount = computed(() => rows.value.filter(row => row.enabled).length);
const filteredRows = computed(() => rows.value.filter(row => (status.value === "all" || row.enabled === (status.value === "enabled"))
  && matchesDirectorySearchKeyword(query.value, { names: [row.name, row.path], ids: [row.id], pinyin: [row.pinyin], pinyinInitials: [row.pinyinInitials] })));
let generation = 0, disposed = false;
watch([query, status], () => {
  const url = new URL(window.location.href);
  for (const [key, value] of [["departmentSearch", query.value], ["departmentStatus", status.value === "all" ? "" : status.value]]) {
    if (value) url.searchParams.set(key, value); else url.searchParams.delete(key);
  }
  window.history.replaceState(window.history.state, "", url);
});
function accept(data) {
  if (!Array.isArray(data?.items)) throw new Error("部门列表格式异常，请重新加载");
  rows.value = data.items;
  baseline.value = new Map(data.items.map(row => [row.id, row.enabled]));
  revision.value = data.revision || 0; orgRevision.value = data.orgRevision || 0;
  supported.value = data.departmentStatusVersion >= 1;
  loaded.value = true; conflict.value = false;
}
async function load() {
  if (busy.value || disposed) return;
  const request = ++generation;
  loading.value = true; error.value = ""; savedMessage.value = "";
  try {
    let data;
    try { data = await apiGet("/api/maijie-expense/settings/departments"); }
    catch (reason) {
      if (reason?.status !== 404) throw reason;
      // Read the existing authorized directory for a preview against the older API.
      const directory = await apiGet("/api/maijie-expense/directory");
      const departments = flattenExpenseDepartments(directory.departments || []);
      const people = (directory.employees || []).map(row => ({ ...row, id: String(row.userId || row.id) }));
      data = { departmentStatusVersion: 0, orgRevision: directory.orgRevision, items: departments.map(row => ({ ...row,
        parentPath: row.path.split(" / ").slice(0, -1).join(" / "), enabled: row.expenseEnabled,
        managerNames: [expenseDepartmentManager(departments, people, row.id)?.name].filter(Boolean) })) };
    }
    if (disposed || request !== generation) return;
    accept(data);
  } catch (reason) {
    if (!disposed && request === generation) error.value = reason?.message || "部门加载失败，请重试";
  } finally { if (!disposed && request === generation) loading.value = false; }
}
async function save() {
  if (busy.value || !loaded.value || !supported.value || !dirty.value || conflict.value) return;
  saving.value = true; error.value = ""; savedMessage.value = "";
  try {
    const data = await apiPut("/api/maijie-expense/settings/departments", { changes: changes.value, revision: revision.value, orgRevision: orgRevision.value });
    if (disposed) return;
    accept(data);
    savedMessage.value = "部门启停设置已保存";
    emit("saved", savedMessage.value);
  } catch (reason) {
    if (disposed) return;
    conflict.value = reason?.status === 409;
    error.value = reason?.message || "保存失败，修改已保留，请重试";
  } finally { if (!disposed) saving.value = false; }
}
function reload() { requestLeave(() => void load()); }
function reset() {
  requestLeave(() => { rows.value.forEach(row => { row.enabled = baseline.value.get(row.id); }); error.value = ""; savedMessage.value = ""; });
}
onMounted(load);
onBeforeUnmount(() => { disposed = true; generation += 1; });
</script>

<template>
  <section class="expense-panel flex min-h-0 flex-col overflow-hidden" aria-label="部门管理" :aria-busy="busy">
    <header class="flex flex-wrap items-center justify-between gap-3 border-b border-slate-200 px-5 py-4">
      <div class="min-w-0">
        <h2 class="flex items-center gap-2 text-base font-bold text-slate-900"><Building2 class="h-4 w-4 text-blue-600" />部门管理</h2>
        <p class="mt-1 text-xs leading-5 text-slate-500">停用后不能再选为费用核算部门；历史单据保留。各部门独立启停，下级部门不联动。</p>
      </div>
      <div class="flex flex-wrap items-center gap-2">
        <button type="button" class="expense-button-secondary" :disabled="busy" @click="reload"><RefreshCw class="h-3.5 w-3.5" />重新加载</button>
        <button type="button" class="expense-button-secondary" :disabled="busy || !dirty" @click="reset">放弃修改</button>
        <button type="button" class="expense-button-primary" :disabled="busy || !loaded || !supported || !dirty || conflict" @click="save">{{ saving ? '保存中…' : '保存设置' }}</button>
      </div>
    </header>
    <div class="flex flex-wrap items-center gap-3 border-b border-slate-200 bg-slate-50 px-5 py-3">
      <label class="expense-table-search w-64 max-w-full"><Search class="h-3.5 w-3.5" /><input v-model="query" type="search" placeholder="搜索部门名称、编号或拼音" aria-label="搜索部门" /></label>
      <div class="w-32"><ExpenseSelect v-model="status" :options="statusOptions" variant="table" aria-label="筛选部门状态" /></div>
      <p class="text-xs text-slate-500" aria-live="polite">共 {{ rows.length }} 个部门 · 已启用 {{ enabledCount }} · 已停用 {{ rows.length - enabledCount }}<span v-if="dirty" class="ml-2 font-semibold text-amber-700">{{ changes.length }} 项未保存</span></p>
    </div>
    <p v-if="loading" class="px-5 py-3 text-sm text-slate-500" role="status">正在加载部门…</p>
    <p v-if="error" class="border-b border-rose-100 bg-rose-50 px-5 py-3 text-sm text-rose-700" role="alert">{{ error }}</p>
    <p v-if="savedMessage && !dirty" class="border-b border-blue-100 bg-blue-50 px-5 py-3 text-sm text-blue-700" role="status">{{ savedMessage }}</p>
    <p v-if="loaded && !supported" class="border-b border-amber-100 bg-amber-50 px-5 py-3 text-sm text-amber-800" role="status">部门启停正在预览，配套后端发布后可保存。</p>
    <div class="min-h-0 overflow-auto">
      <table class="expense-table w-full table-fixed">
        <caption class="sr-only">公司部门及财务报销启停状态</caption>
        <colgroup><col class="w-[28%]" /><col class="w-[34%]" /><col class="w-[20%]" /><col class="w-[18%]" /></colgroup>
        <thead class="bg-slate-50"><tr><th scope="col">部门名称</th><th scope="col">上级部门</th><th scope="col">承担人</th><th scope="col">启停状态</th></tr></thead>
        <tbody>
          <tr v-for="row in filteredRows" :key="row.id">
            <td><strong class="block whitespace-normal wrap-anywhere text-slate-900">{{ row.name }}</strong><small>编号 {{ row.id }}</small></td>
            <td><span class="block whitespace-normal wrap-anywhere">{{ row.parentPath || '顶级部门' }}</span></td>
            <td><span class="block whitespace-normal wrap-anywhere">{{ row.managerNames.join('、') || '未设置' }}</span></td>
            <td><label class="inline-flex cursor-pointer items-center gap-2 text-xs" :class="busy ? 'cursor-wait text-slate-400' : row.enabled ? 'text-blue-700' : 'text-slate-500'">
              <span class="expense-switch" :class="row.enabled ? 'expense-switch-on' : ''"><input v-model="row.enabled" class="peer sr-only" type="checkbox" role="switch" :aria-label="`${row.name}（${row.id}）启用状态`" :disabled="busy || !loaded" /><i class="peer-focus-visible:outline peer-focus-visible:outline-2 peer-focus-visible:outline-offset-4 peer-focus-visible:outline-blue-500" /></span>
              {{ row.enabled ? '已启用' : '已停用' }}
            </label></td>
          </tr>
          <tr v-if="loaded && !filteredRows.length"><td colspan="4" class="h-48 text-center text-sm text-slate-500">{{ rows.length ? '没有符合条件的部门' : '当前组织目录暂无部门' }}</td></tr>
        </tbody>
      </table>
    </div>
    <ExpenseConfirmDialog :open="confirmOpen" @cancel="cancelLeave" @confirm="discardLeave" />
  </section>
</template>
