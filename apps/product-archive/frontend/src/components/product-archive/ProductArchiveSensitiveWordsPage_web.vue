<script>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from "vue";
import {
  Edit3,
  Loader2,
  Plus,
  Save,
  Search,
  Trash2,
  X,
} from "@lucide/vue";
import { useProductArchiveWorkspaceContext } from "./ProductArchiveWorkspaceContext_web";

export default {
  name: "ProductArchiveSensitiveWordsPage",
  components: {
    Edit3,
    Loader2,
    Plus,
    Save,
    Search,
    Trash2,
    X,
  },
  setup() {
    const context = useProductArchiveWorkspaceContext();
    const draftOpen = ref(false);
    const draftMode = ref("create");
    const draftId = ref("");
    const draftWord = ref("");
    const draftInitialWord = ref("");
    const draftInputRef = ref(null);
    const editingRow = computed(() => context.sensitiveWords.value.find(item => item.id === draftId.value) || null);
    const tableColspan = computed(() => context.canManageParameterManagement.value ? 4 : 3);

    const focusDraftInput = () => {
      nextTick(() => {
        const input = Array.isArray(draftInputRef.value) ? draftInputRef.value.find(Boolean) : draftInputRef.value;
        input?.focus?.();
      });
    };
    const closeDraft = () => {
      draftOpen.value = false;
      draftMode.value = "create";
      draftId.value = "";
      draftWord.value = "";
      draftInitialWord.value = "";
      context.setSensitiveWordDraftDirty(false);
    };
    const startCreate = () => {
      if (!context.canManageParameterManagement.value) {
        context.notify("当前账号没有参数管理权限");
        return;
      }
      draftOpen.value = true;
      draftMode.value = "create";
      draftId.value = "";
      draftWord.value = "";
      draftInitialWord.value = "";
      focusDraftInput();
    };
    const startEdit = row => {
      if (!context.canManageParameterManagement.value) {
        context.notify("当前账号没有参数管理权限");
        return;
      }
      draftOpen.value = true;
      draftMode.value = "edit";
      draftId.value = row.id;
      draftWord.value = row.word;
      draftInitialWord.value = row.word;
      focusDraftInput();
    };
    const saveDraft = async () => {
      const saved = await context.saveSensitiveWord(draftMode.value === "edit" ? editingRow.value : null, draftWord.value);
      if (saved) closeDraft();
    };
    const deleteRow = row => {
      if (draftId.value === row.id) closeDraft();
      context.requestDeleteSensitiveWord(row);
    };
    const sensitiveWordTimeText = value => {
      const text = String(value || "").trim();
      if (!text) return "-";
      return text.replace("T", " ").slice(0, 16);
    };

    onMounted(() => {
      context.loadSensitiveWords();
    });

    watch([draftOpen, draftWord], () => {
      context.setSensitiveWordDraftDirty(Boolean(
        draftOpen.value && String(draftWord.value || "").trim() !== String(draftInitialWord.value || "").trim()
      ));
    });

    onBeforeUnmount(() => {
      context.setSensitiveWordDraftDirty(false);
    });

    return {
      ...context,
      Edit3,
      Loader2,
      Plus,
      Save,
      Search,
      Trash2,
      X,
      draftOpen,
      draftMode,
      draftId,
      draftWord,
      draftInputRef,
      tableColspan,
      startCreate,
      startEdit,
      saveDraft,
      closeDraft,
      deleteRow,
      sensitiveWordTimeText,
    };
  },
};
</script>

<template>
  <div class="min-h-0 flex flex-1 flex-col bg-white">
    <div class="shrink-0 border-b border-slate-100 px-3 py-2">
      <div class="flex flex-wrap items-center justify-between gap-2">
        <div class="flex h-8 min-w-[240px] flex-1 items-center gap-2 rounded-md border border-slate-200 bg-slate-50 px-2.5 text-xs transition-colors" :class="{ 'border-blue-200 bg-blue-50/50': sensitiveWordFilters.keyword }">
          <Search class="h-3.5 w-3.5 shrink-0 text-slate-400" />
          <input
            v-model.trim="sensitiveWordFilters.keyword"
            class="min-w-0 flex-1 bg-transparent font-medium text-slate-700 outline-none placeholder:text-slate-400"
            placeholder="搜索敏感词"
          />
          <button
            v-if="sensitiveWordFilters.keyword"
            type="button"
            class="rounded p-0.5 text-slate-400 transition-colors hover:bg-white hover:text-slate-700"
            @click="clearSensitiveWordFilter"
          >
            <X class="h-3.5 w-3.5" />
          </button>
        </div>
        <button
          v-if="canManageParameterManagement"
          type="button"
          class="inline-flex h-8 shrink-0 items-center gap-1.5 rounded-md bg-blue-600 px-3 text-xs font-semibold text-white transition-colors hover:bg-blue-700 disabled:cursor-wait disabled:bg-blue-400"
          :disabled="sensitiveWordsSaving"
          @click="startCreate"
        >
          <Plus class="h-3.5 w-3.5" />
          新增敏感词
        </button>
      </div>
    </div>

    <div v-if="sensitiveWordsError" class="shrink-0 border-b border-red-100 bg-red-50 px-3 py-2 text-xs font-semibold text-red-600">
      {{ sensitiveWordsError }}
    </div>

    <div
      class="crm-data-scroll product-table-drag-scroll min-h-0 flex-1 cursor-grab overflow-auto active:cursor-grabbing"
      @pointerdown="startTableLongDrag"
      @click.capture="captureTableLongDragClick"
    >
      <table class="visit-grid-table customer-list-table w-full table-fixed border-separate border-spacing-0 select-none text-sm" style="min-width:760px">
        <colgroup>
          <col style="width:58px" />
          <col />
          <col style="width:180px" />
          <col v-if="canManageParameterManagement" style="width:180px" />
        </colgroup>
        <thead class="sticky top-0 z-20 bg-white">
          <tr>
            <th class="border-b border-r border-gray-100 bg-gray-50 px-2 py-2 text-center font-semibold text-slate-600">序号</th>
            <th class="border-b border-r border-gray-100 bg-gray-50 px-3 py-2 text-left font-semibold text-slate-600">敏感词</th>
            <th class="border-b border-r border-gray-100 bg-gray-50 px-3 py-2 text-left font-semibold text-slate-600">更新时间</th>
            <th v-if="canManageParameterManagement" class="border-b border-gray-100 bg-gray-50 px-3 py-2 text-center font-semibold text-slate-600">操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-if="draftOpen && draftMode === 'create'" class="bg-blue-50/40">
            <td class="border-b border-r border-blue-100 px-2 py-2 text-center text-[11px] font-semibold text-blue-500">新增</td>
            <td class="border-b border-r border-blue-100 px-3 py-2">
              <input
                ref="draftInputRef"
                v-model.trim="draftWord"
                class="h-8 w-full rounded-md border border-blue-200 bg-white px-2.5 text-sm font-semibold text-slate-900 outline-none transition-colors focus:border-blue-500 focus:ring-2 focus:ring-blue-100"
                placeholder="输入敏感词"
                :disabled="sensitiveWordsSaving"
                @keydown.enter.prevent="saveDraft"
                @keydown.esc.prevent="closeDraft"
              />
            </td>
            <td class="border-b border-r border-blue-100 px-3 py-2 text-xs font-medium text-slate-400">-</td>
            <td class="border-b border-blue-100 px-3 py-2">
              <div class="flex items-center justify-center gap-1.5">
                <button type="button" class="inline-flex h-7 items-center gap-1 rounded-md bg-blue-600 px-2.5 text-xs font-semibold text-white transition-colors hover:bg-blue-700 disabled:cursor-wait disabled:bg-blue-400" :disabled="sensitiveWordsSaving" @click="saveDraft">
                  <Loader2 v-if="sensitiveWordsSaving" class="h-3.5 w-3.5 animate-spin" />
                  <Save v-else class="h-3.5 w-3.5" />
                  保存
                </button>
                <button type="button" class="inline-flex h-7 items-center gap-1 rounded-md border border-slate-200 bg-white px-2.5 text-xs font-semibold text-slate-600 transition-colors hover:bg-slate-50" :disabled="sensitiveWordsSaving" @click="closeDraft">
                  <X class="h-3.5 w-3.5" />
                  取消
                </button>
              </div>
            </td>
          </tr>

          <tr
            v-for="(row, index) in filteredSensitiveWords"
            :key="row.id"
            class="customer-list-row group transition-colors hover:bg-blue-50/40"
          >
            <td class="border-b border-r border-gray-50 px-2 py-2 text-center text-[11px] font-semibold text-slate-400">{{ index + 1 }}</td>
            <td class="border-b border-r border-gray-50 px-3 py-2">
              <input
                v-if="draftOpen && draftMode === 'edit' && draftId === row.id"
                ref="draftInputRef"
                v-model.trim="draftWord"
                class="h-8 w-full rounded-md border border-blue-200 bg-white px-2.5 text-sm font-semibold text-slate-900 outline-none transition-colors focus:border-blue-500 focus:ring-2 focus:ring-blue-100"
                :disabled="sensitiveWordsSaving"
                @keydown.enter.prevent="saveDraft"
                @keydown.esc.prevent="closeDraft"
              />
              <div v-else class="truncate font-semibold text-slate-700" :title="row.word">{{ row.word || '-' }}</div>
            </td>
            <td class="border-b border-r border-gray-50 px-3 py-2 text-xs font-medium text-slate-500">{{ sensitiveWordTimeText(row.updatedAt) }}</td>
            <td v-if="canManageParameterManagement" class="border-b border-gray-50 px-3 py-2">
              <div v-if="draftOpen && draftMode === 'edit' && draftId === row.id" class="flex items-center justify-center gap-1.5">
                <button type="button" class="inline-flex h-7 items-center gap-1 rounded-md bg-blue-600 px-2.5 text-xs font-semibold text-white transition-colors hover:bg-blue-700 disabled:cursor-wait disabled:bg-blue-400" :disabled="sensitiveWordsSaving" @click.stop="saveDraft">
                  <Loader2 v-if="sensitiveWordsSaving" class="h-3.5 w-3.5 animate-spin" />
                  <Save v-else class="h-3.5 w-3.5" />
                  保存
                </button>
                <button type="button" class="inline-flex h-7 items-center gap-1 rounded-md border border-slate-200 bg-white px-2.5 text-xs font-semibold text-slate-600 transition-colors hover:bg-slate-50" :disabled="sensitiveWordsSaving" @click.stop="closeDraft">
                  <X class="h-3.5 w-3.5" />
                  取消
                </button>
              </div>
              <div v-else class="flex items-center justify-center gap-1.5">
                <button type="button" class="inline-flex h-7 items-center gap-1 rounded-md border border-blue-100 bg-blue-50 px-2.5 text-xs font-semibold text-blue-700 transition-colors hover:bg-blue-100" @click.stop="startEdit(row)">
                  <Edit3 class="h-3.5 w-3.5" />
                  编辑
                </button>
                <button type="button" class="inline-flex h-7 items-center gap-1 rounded-md border border-red-100 bg-red-50 px-2.5 text-xs font-semibold text-red-600 transition-colors hover:bg-red-100 disabled:cursor-wait disabled:opacity-70" :disabled="sensitiveWordDeletingId === row.id" @click.stop="deleteRow(row)">
                  <Loader2 v-if="sensitiveWordDeletingId === row.id" class="h-3.5 w-3.5 animate-spin" />
                  <Trash2 v-else class="h-3.5 w-3.5" />
                  删除
                </button>
              </div>
            </td>
          </tr>

          <tr v-if="!filteredSensitiveWords.length && !(draftOpen && draftMode === 'create')">
            <td :colspan="tableColspan" class="px-4 py-16 text-center text-sm font-medium text-slate-400">
              <span v-if="sensitiveWordsLoading" class="inline-flex items-center gap-2"><Loader2 class="h-4 w-4 animate-spin" />正在加载敏感词...</span>
              <span v-else>{{ sensitiveWordFilters.keyword ? '没有匹配的敏感词' : '暂无敏感词' }}</span>
            </td>
          </tr>
        </tbody>
      </table>
    </div>

    <div class="flex shrink-0 items-center justify-between border-t border-gray-100 bg-white px-4 py-2 text-xs text-gray-500">
      <span>共 <span class="font-medium text-gray-700">{{ filteredSensitiveWords.length }}</span> 条</span>
      <button
        type="button"
        class="inline-flex h-7 items-center gap-1 rounded-md border border-slate-200 bg-white px-2.5 font-semibold text-slate-600 transition-colors hover:bg-slate-50 disabled:cursor-wait disabled:opacity-60"
        :disabled="sensitiveWordsLoading"
        @click="loadSensitiveWords(true)"
      >
        <Loader2 v-if="sensitiveWordsLoading" class="h-3.5 w-3.5 animate-spin" />
        <span>刷新</span>
      </button>
    </div>
  </div>
</template>
