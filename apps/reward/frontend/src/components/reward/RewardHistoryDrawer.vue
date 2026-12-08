<script setup>
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { computed, nextTick, onBeforeUnmount, ref, watch } from "vue";
import { Clock3, LoaderCircle, Pencil, Plus, RotateCcw, Trash2, X } from "@lucide/vue";

import { apiGet } from "@/api";
import { formatDateTime } from "@/lib/reward";

const props = defineProps({
  open: { type: Boolean, default: false },
  applicationId: { type: [String, Number], default: "" },
  title: { type: String, default: "奖励申请" },
});
const emit = defineEmits(["close"]);
const panelRef = ref(null);
const closeButtonRef = ref(null);
const rows = ref([]);
const loading = ref(false);
const errorMessage = ref("");
const drawerTitle = computed(() => props.title || "奖励申请");
let previousFocus = null;

function actionMeta(action) {
  if (action === "create") return { label: "新增", icon: Plus, className: "border-blue-100 bg-blue-50 text-blue-600" };
  if (action === "delete") return { label: "删除", icon: Trash2, className: "border-red-100 bg-red-50 text-red-600" };
  if (action === "restore") return { label: "恢复", icon: RotateCcw, className: "border-emerald-100 bg-emerald-50 text-emerald-700" };
  return { label: "编辑", icon: Pencil, className: "border-blue-100 bg-blue-50 text-blue-700" };
}

async function loadHistory() {
  if (!props.open || !props.applicationId) return;
  loading.value = true;
  errorMessage.value = "";
  try {
    const data = await apiGet(`/api/reward/applications/${props.applicationId}/history`, { pageSize: 100 });
    rows.value = Array.isArray(data?.items) ? data.items : [];
  } catch (error) {
    rows.value = [];
    errorMessage.value = error instanceof Error ? error.message : "历史记录加载失败";
  } finally {
    loading.value = false;
  }
}

function close() {
  emit("close");
}

function focusableElements() {
  return [...(panelRef.value?.querySelectorAll("button:not([disabled]), a[href], [tabindex]:not([tabindex='-1'])") || [])]
    .filter((element) => element.getClientRects().length > 0);
}

function handleKeydown(event) {
  if (!props.open) return;
  if (event.key === "Escape") {
    event.preventDefault();
    event.stopImmediatePropagation();
    close();
    return;
  }
  if (event.key !== "Tab") return;
  const focusable = focusableElements();
  if (!focusable.length) return;
  const first = focusable[0];
  const last = focusable.at(-1);
  if (event.shiftKey && (document.activeElement === first || !panelRef.value?.contains(document.activeElement))) {
    event.preventDefault();
    last.focus();
  } else if (!event.shiftKey && (document.activeElement === last || !panelRef.value?.contains(document.activeElement))) {
    event.preventDefault();
    first.focus();
  }
}

watch(() => [props.open, props.applicationId], async ([open]) => {
  if (open) {
    previousFocus = document.activeElement;
    window.addEventListener("keydown", handleKeydown, true);
    loadHistory();
    await nextTick();
    closeButtonRef.value?.focus?.();
  } else {
    window.removeEventListener("keydown", handleKeydown, true);
    await nextTick();
    previousFocus?.isConnected && previousFocus.focus?.();
    previousFocus = null;
  }
}, { immediate: true });

onBeforeUnmount(() => window.removeEventListener("keydown", handleKeydown, true));
</script>

<template>
  <Teleport to="body">
    <div v-if="open" class="fixed inset-0 z-[380] flex justify-end" role="dialog" aria-modal="true" aria-labelledby="reward-history-title">
      <div class="absolute inset-0 bg-black/30" aria-hidden="true" v-backdrop-dismiss="close" />
      <aside ref="panelRef" class="app-drawer-slide-in relative flex h-full w-full max-w-[430px] flex-col bg-white shadow-2xl" tabindex="-1" @click.stop>
        <header class="flex shrink-0 items-center justify-between border-b border-slate-100 bg-white px-5 py-4"><div class="min-w-0"><div class="text-xs font-semibold text-slate-400">历史记录</div><h2 id="reward-history-title" class="mt-1 truncate text-sm font-bold text-slate-900">{{ drawerTitle }}</h2></div><button ref="closeButtonRef" type="button" class="inline-flex h-8 w-8 items-center justify-center rounded-md text-slate-400 hover:bg-slate-100 hover:text-slate-700" aria-label="关闭历史记录" @click="close"><X class="h-4 w-4" /></button></header>
        <div class="flex items-center justify-between border-b border-slate-100 bg-white px-5 py-3"><span class="text-xs font-medium text-slate-500">最近操作</span><button type="button" class="inline-flex h-8 items-center gap-1.5 rounded-md border border-slate-200 px-3 text-xs font-medium text-slate-600 hover:bg-slate-50 disabled:opacity-50" :disabled="loading" @click="loadHistory"><RotateCcw class="h-3.5 w-3.5" />刷新</button></div>
        <div class="min-h-0 flex-1 overflow-y-auto bg-slate-50 p-5">
          <div v-if="loading" class="flex h-36 items-center justify-center gap-2 text-sm text-slate-400" role="status"><LoaderCircle class="h-4 w-4 animate-spin" />加载中...</div>
          <div v-else-if="errorMessage" class="rounded-md border border-red-100 bg-red-50 px-4 py-3 text-sm text-red-600" role="alert">{{ errorMessage }}</div>
          <div v-else-if="!rows.length" class="rounded-md border border-slate-200 bg-white px-4 py-10 text-center text-sm text-slate-400">暂无历史记录</div>
          <div v-else class="space-y-3">
            <article v-for="row in rows" :key="row.id" class="rounded-md border border-slate-200 bg-white p-4 shadow-sm"><div class="flex items-start justify-between gap-3"><div class="min-w-0 flex-1"><div class="flex items-center gap-2"><span class="inline-flex h-6 items-center gap-1.5 rounded-md border px-2 text-xs font-semibold" :class="actionMeta(row.action).className"><component :is="actionMeta(row.action).icon" class="h-3.5 w-3.5" />{{ actionMeta(row.action).label }}</span><span class="truncate text-sm font-semibold text-slate-900">{{ drawerTitle }}</span></div><div class="mt-1 text-xs text-slate-400">{{ row.actorName || row.actorUserId || "系统" }}</div></div><div class="flex shrink-0 items-center gap-1 text-xs text-slate-400"><Clock3 class="h-3.5 w-3.5" />{{ formatDateTime(row.createdAt) }}</div></div><div v-if="row.changes?.length" class="mt-3 space-y-1.5"><div v-for="change in row.changes" :key="`${row.id}-${change.field}`" class="rounded-md border border-slate-100 bg-slate-50 px-3 py-2 text-xs leading-5 text-slate-600"><span class="font-semibold text-slate-800">{{ change.label }}</span><span class="mx-1 text-slate-300">从</span><span class="text-slate-500">{{ change.before }}</span><span class="mx-1 text-slate-300">改为</span><span class="font-medium text-slate-800">{{ change.after }}</span></div></div><p v-else class="mt-3 rounded-md border border-slate-100 bg-slate-50 px-3 py-2 text-xs text-slate-500">{{ row.action === "delete" ? "该记录已移入回收站" : row.action === "restore" ? "该记录已从回收站恢复" : row.action === "create" ? "该奖励申请已创建" : "该奖励申请已更新" }}</p></article>
          </div>
        </div>
      </aside>
    </div>
  </Teleport>
</template>
