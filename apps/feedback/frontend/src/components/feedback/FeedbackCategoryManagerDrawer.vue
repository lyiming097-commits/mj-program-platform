<script setup>
import { computed, nextTick, ref, watch } from "vue";
import {
  ArrowDown,
  ArrowUp,
  Check,
  FolderTree,
  LoaderCircle,
  Pencil,
  Plus,
  Search,
  Trash2,
  X,
} from "@lucide/vue";
import { PlatformDetailDrawer } from "@platform-ui";

import { apiDelete, apiGet, apiPatch, apiPost } from "@/api";
import ConfirmDialog from "@/components/feedback/ConfirmDialog.vue";
import { normalizeFeedbackCategory } from "@/lib/feedback";

const props = defineProps({
  open: { type: Boolean, default: false },
  canManage: { type: Boolean, default: false },
});

const emit = defineEmits(["close", "changed"]);
const rows = ref([]);
const loading = ref(false);
const saving = ref(false);
const errorMessage = ref("");
const actionError = ref("");
const keyword = ref("");
const draftName = ref("");
const editingId = ref("");
const editingName = ref("");
const deleteTarget = ref(null);
const movingId = ref("");
const movingDirection = ref("");
let requestSequence = 0;

const filteredRows = computed(() => {
  const query = keyword.value.trim().toLocaleLowerCase();
  if (!query) return rows.value;
  return rows.value.filter((item) => item.name.toLocaleLowerCase().includes(query));
});

async function loadCategories() {
  const sequence = ++requestSequence;
  loading.value = true;
  errorMessage.value = "";
  try {
    const data = await apiGet("/api/feedback/categories");
    if (sequence !== requestSequence) return;
    rows.value = (Array.isArray(data?.items) ? data.items : [])
      .map(normalizeFeedbackCategory)
      .filter((item) => item.id && item.name);
  } catch (error) {
    if (sequence !== requestSequence) return;
    rows.value = [];
    errorMessage.value = error instanceof Error ? error.message : "分类加载失败";
  } finally {
    if (sequence === requestSequence) loading.value = false;
  }
}

async function createCategory() {
  const name = draftName.value.trim();
  if (!props.canManage || !name || saving.value) return;
  saving.value = true;
  actionError.value = "";
  try {
    const data = await apiPost("/api/feedback/categories", { name });
    const category = normalizeFeedbackCategory(data?.item || {});
    if (!category.id) throw new Error("新增分类结果格式错误");
    rows.value = [...rows.value, category];
    draftName.value = "";
    emit("changed");
  } catch (error) {
    actionError.value = error instanceof Error ? error.message : "新增分类失败";
  } finally {
    saving.value = false;
  }
}

function beginEdit(item) {
  if (!props.canManage || saving.value) return;
  actionError.value = "";
  editingId.value = String(item.id);
  editingName.value = item.name;
  nextTick(() => document.getElementById(`feedback-category-edit-${item.id}`)?.focus?.());
}

function cancelEdit() {
  editingId.value = "";
  editingName.value = "";
}

async function saveEdit(item) {
  const name = editingName.value.trim();
  if (!props.canManage || !name || saving.value || String(item.id) !== editingId.value) return;
  if (name === item.name) {
    cancelEdit();
    return;
  }
  saving.value = true;
  actionError.value = "";
  try {
    const data = await apiPatch(`/api/feedback/categories/${item.id}`, { name });
    const updated = normalizeFeedbackCategory(data?.item || {});
    rows.value = rows.value.map((row) => row.id === item.id ? updated : row);
    cancelEdit();
    emit("changed");
  } catch (error) {
    actionError.value = error instanceof Error ? error.message : "分类重命名失败";
  } finally {
    saving.value = false;
  }
}

function rowOrder(item) {
  const index = rows.value.findIndex((row) => row.id === item.id);
  return index >= 0 ? index + 1 : "-";
}

function canMove(item, direction) {
  const index = rows.value.findIndex((row) => row.id === item.id);
  if (index < 0) return false;
  return direction === "up" ? index > 0 : index < rows.value.length - 1;
}

async function moveCategory(item, direction) {
  if (
    !props.canManage
    || saving.value
    || !canMove(item, direction)
    || !["up", "down"].includes(direction)
  ) return;
  saving.value = true;
  movingId.value = String(item.id);
  movingDirection.value = direction;
  actionError.value = "";
  try {
    const data = await apiPost(`/api/feedback/categories/${item.id}/move`, { direction });
    const nextRows = (Array.isArray(data?.items) ? data.items : [])
      .map(normalizeFeedbackCategory)
      .filter((category) => category.id && category.name);
    if (nextRows.length !== rows.value.length) throw new Error("分类排序结果格式错误");
    rows.value = nextRows;
    emit("changed");
  } catch (error) {
    actionError.value = error instanceof Error ? error.message : "分类排序失败";
  } finally {
    movingId.value = "";
    movingDirection.value = "";
    saving.value = false;
  }
}

function requestDelete(item) {
  if (!props.canManage || saving.value) return;
  actionError.value = "";
  deleteTarget.value = item;
}

async function confirmDelete() {
  if (!deleteTarget.value?.id || saving.value) return;
  saving.value = true;
  actionError.value = "";
  try {
    await apiDelete(`/api/feedback/categories/${deleteTarget.value.id}`);
    rows.value = rows.value.filter((item) => item.id !== deleteTarget.value.id);
    deleteTarget.value = null;
    movingId.value = "";
    movingDirection.value = "";
    emit("changed");
  } catch (error) {
    actionError.value = error instanceof Error ? error.message : "分类删除失败";
  } finally {
    saving.value = false;
  }
}

function closeDrawer() {
  if (saving.value || deleteTarget.value) return;
  emit("close");
}

watch(() => props.open, (open) => {
  if (!open) {
    requestSequence += 1;
    keyword.value = "";
    draftName.value = "";
    actionError.value = "";
    cancelEdit();
    deleteTarget.value = null;
    movingId.value = "";
    movingDirection.value = "";
    return;
  }
  loadCategories();
});
</script>

<template>
  <PlatformDetailDrawer :open="open" labelled-by="feedback-category-manager-title" :suspended="Boolean(deleteTarget)" @close="closeDrawer">
    <header class="flex shrink-0 items-center justify-between gap-4 border-b border-slate-200 bg-white px-6 py-5">
      <div class="flex min-w-0 items-center gap-3">
        <span class="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-blue-50 text-blue-600"><FolderTree class="h-5 w-5" /></span>
        <div class="min-w-0">
          <h2 id="feedback-category-manager-title" class="text-base font-bold text-slate-900">分类管理</h2>
          <p class="mt-1 text-xs text-slate-500">一级分类 · 共 {{ rows.length }} 类</p>
        </div>
      </div>
      <button type="button" class="inline-flex h-9 w-9 items-center justify-center rounded-md text-slate-400 hover:bg-slate-100 hover:text-slate-700" aria-label="关闭分类管理" title="关闭" @click="closeDrawer"><X class="h-5 w-5" /></button>
    </header>

    <div class="flex min-h-0 flex-1 flex-col gap-3 overflow-hidden bg-slate-50 p-4 sm:p-6">
      <div class="flex shrink-0 flex-col gap-2 sm:flex-row">
        <label class="relative min-w-0 flex-1">
          <span class="sr-only">搜索分类</span>
          <Search class="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
          <input v-model="keyword" type="search" maxlength="80" class="h-9 w-full rounded-md border border-slate-200 bg-white pl-9 pr-3 text-sm text-slate-800 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" placeholder="搜索分类" />
        </label>
        <form v-if="canManage" class="flex min-w-0 flex-1 items-center gap-2" @submit.prevent="createCategory">
          <input v-model="draftName" type="text" maxlength="80" class="h-9 min-w-0 flex-1 rounded-md border border-slate-200 bg-white px-3 text-sm text-slate-800 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100" placeholder="新增一级分类" :disabled="saving" />
          <button type="submit" class="inline-flex h-9 shrink-0 items-center gap-1.5 rounded-md bg-blue-600 px-3 text-sm font-semibold text-white hover:bg-blue-700 disabled:cursor-not-allowed disabled:bg-slate-300" :disabled="saving || !draftName.trim()"><LoaderCircle v-if="saving && !editingId && !deleteTarget && !movingId" class="h-4 w-4 animate-spin" /><Plus v-else class="h-4 w-4" />新增</button>
        </form>
      </div>

      <div v-if="actionError" class="shrink-0 rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-700" role="alert">{{ actionError }}</div>

      <section class="min-h-0 flex-1 overflow-auto rounded-lg border border-slate-200 bg-white shadow-sm">
        <table class="w-full min-w-[640px] table-fixed border-separate border-spacing-0 text-sm">
          <caption class="sr-only">提议一级分类列表</caption>
          <colgroup><col class="w-16" /><col /><col class="w-28" /><col class="w-40" /></colgroup>
          <thead class="sticky top-0 z-10 bg-slate-50 text-center text-xs font-semibold text-slate-500">
            <tr><th scope="col" class="border-b border-r border-slate-100 px-2 py-2">顺序</th><th scope="col" class="border-b border-r border-slate-100 px-3 py-2">分类名称</th><th scope="col" class="border-b border-r border-slate-100 px-3 py-2">使用数量</th><th scope="col" class="border-b border-slate-100 px-3 py-2">操作</th></tr>
          </thead>
          <tbody>
            <tr v-if="loading"><td colspan="4" class="h-56 text-center text-slate-400"><span class="inline-flex items-center gap-2"><LoaderCircle class="h-4 w-4 animate-spin text-blue-600" />正在加载...</span></td></tr>
            <tr v-else-if="errorMessage"><td colspan="4" class="h-56 px-4 text-center"><div class="inline-flex flex-col items-center gap-3 text-sm text-red-700"><span>{{ errorMessage }}</span><button type="button" class="h-8 rounded-md border border-red-200 bg-white px-3 font-semibold hover:bg-red-50" @click="loadCategories">重试</button></div></td></tr>
            <tr v-else-if="!filteredRows.length"><td colspan="4" class="h-56 text-center text-sm text-slate-400">{{ keyword.trim() ? "暂无匹配分类" : "暂无分类" }}</td></tr>
            <tr v-for="item in filteredRows" v-else :key="item.id" class="text-slate-700 hover:bg-blue-50/40">
              <td class="border-b border-r border-slate-100 px-2 py-2.5 text-center text-xs text-slate-400">{{ rowOrder(item) }}</td>
              <td class="border-b border-r border-slate-100 px-3 py-2.5">
                <input v-if="editingId === String(item.id)" :id="`feedback-category-edit-${item.id}`" v-model="editingName" type="text" maxlength="80" class="h-8 w-full rounded-md border border-blue-300 bg-white px-2 text-sm font-semibold outline-none ring-2 ring-blue-100" :disabled="saving" @keydown.enter.prevent="saveEdit(item)" @keydown.esc.prevent="cancelEdit" />
                <span v-else class="block truncate font-semibold text-slate-800" :title="item.name">{{ item.name }}</span>
              </td>
              <td class="border-b border-r border-slate-100 px-3 py-2.5 text-center font-mono text-xs text-slate-600">{{ item.usageCount }}</td>
              <td class="border-b border-slate-100 px-2 py-2 text-center">
                <div v-if="canManage" class="flex items-center justify-center gap-1">
                  <template v-if="editingId === String(item.id)"><button type="button" class="inline-flex h-8 w-8 items-center justify-center rounded-md bg-blue-600 text-white hover:bg-blue-700 disabled:opacity-50" title="保存名称" aria-label="保存名称" :disabled="saving || !editingName.trim()" @click="saveEdit(item)"><Check class="h-4 w-4" /></button><button type="button" class="inline-flex h-8 w-8 items-center justify-center rounded-md bg-slate-100 text-slate-600 hover:bg-slate-200" title="取消编辑" aria-label="取消编辑" :disabled="saving" @click="cancelEdit"><X class="h-4 w-4" /></button></template>
                  <template v-else>
                    <button type="button" class="inline-flex h-8 w-8 items-center justify-center rounded-md text-slate-400 hover:bg-blue-50 hover:text-blue-600 disabled:cursor-not-allowed disabled:opacity-30" title="上移" :aria-label="`上移${item.name}`" :disabled="saving || !canMove(item, 'up')" @click="moveCategory(item, 'up')"><LoaderCircle v-if="movingId === String(item.id) && movingDirection === 'up'" class="h-4 w-4 animate-spin" /><ArrowUp v-else class="h-4 w-4" /></button>
                    <button type="button" class="inline-flex h-8 w-8 items-center justify-center rounded-md text-slate-400 hover:bg-blue-50 hover:text-blue-600 disabled:cursor-not-allowed disabled:opacity-30" title="下移" :aria-label="`下移${item.name}`" :disabled="saving || !canMove(item, 'down')" @click="moveCategory(item, 'down')"><LoaderCircle v-if="movingId === String(item.id) && movingDirection === 'down'" class="h-4 w-4 animate-spin" /><ArrowDown v-else class="h-4 w-4" /></button>
                    <button type="button" class="inline-flex h-8 w-8 items-center justify-center rounded-md text-slate-400 hover:bg-blue-50 hover:text-blue-600" title="重命名" :aria-label="`重命名${item.name}`" :disabled="saving" @click="beginEdit(item)"><Pencil class="h-4 w-4" /></button>
                    <button type="button" class="inline-flex h-8 w-8 items-center justify-center rounded-md text-slate-400 hover:bg-red-50 hover:text-red-600" title="删除分类" :aria-label="`删除${item.name}`" :disabled="saving" @click="requestDelete(item)"><Trash2 class="h-4 w-4" /></button>
                  </template>
                </div>
                <span v-else class="text-xs text-slate-400">只读</span>
              </td>
            </tr>
          </tbody>
        </table>
      </section>
    </div>

    <ConfirmDialog :open="Boolean(deleteTarget)" title="删除这个分类？" :message="deleteTarget ? `“${deleteTarget.name}”删除后无法恢复；已被提议使用的分类不能删除。` : ''" confirm-text="确认删除" :busy="saving" :error="actionError" @cancel="deleteTarget = null; actionError = ''" @confirm="confirmDelete" />
  </PlatformDetailDrawer>
</template>
