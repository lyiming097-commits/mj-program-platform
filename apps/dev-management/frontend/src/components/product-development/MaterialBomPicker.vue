<script setup>
import { nextTick, onBeforeUnmount, ref, useId, watch } from "vue";
import { LoaderCircle, Search, X } from "@lucide/vue";
import { PlatformPickerFrame } from "@platform-ui";
import { apiGet } from "@/api";
import DevManagementDetailDrawer from "@/components/DevManagementDetailDrawer.vue";
import { isRetiredBomMaterial } from "./material-bom-draft.js";

const props = defineProps({ open: Boolean, child: Boolean, restoreFocus: { type: Boolean, default: true } });
const emit = defineEmits(["close", "select"]);
const titleId = useId();
const searchInput = ref(null);
const keyword = ref("");
const rows = ref([]);
const page = ref(1);
const total = ref(0);
const totalPages = ref(1);
const loading = ref(false);
const error = ref("");
let timer;
let reader;

function stopReading() {
  window.clearTimeout(timer);
  reader?.abort();
  reader = null;
}

async function load() {
  if (!props.open) return;
  stopReading();
  const request = new AbortController();
  reader = request;
  loading.value = true;
  error.value = "";
  try {
    const data = await apiGet("/api/material-management/base-bom/", {
      q: keyword.value.trim(), page: page.value, pageSize: 20, materialStatus: "启用",
    }, { signal: request.signal, overallTimeoutMs: 20000 });
    if (reader !== request) return;
    if (data?.ok !== true || !Array.isArray(data.items)) throw new Error("物料列表数据不可用");
    rows.value = data.items.filter(row => !isRetiredBomMaterial(row));
    page.value = Number(data.page) || 1;
    totalPages.value = Number(data.totalPages) || 1;
    total.value = Number(data.total) || 0;
  } catch (reason) {
    if (reader === request) error.value = reason.message || "物料加载失败，请重试";
  } finally {
    if (reader === request) {
      reader = null;
      loading.value = false;
    }
  }
}

function search(value) {
  stopReading();
  keyword.value = value;
  page.value = 1;
  rows.value = [];
  loading.value = true;
  error.value = "";
  timer = window.setTimeout(load, 220);
}

function changePage(target) {
  page.value = target;
  void load();
}

function selectFirst(event) {
  if (event.isComposing) return;
  event.preventDefault();
  if (!loading.value && !error.value && rows.value.length) emit("select", rows.value[0]);
}

watch(() => props.open, async open => {
  stopReading();
  rows.value = [];
  keyword.value = "";
  page.value = 1;
  total.value = 0;
  totalPages.value = 1;
  loading.value = false;
  error.value = "";
  if (!open) return;
  void load();
  await nextTick();
  if (props.open) searchInput.value?.focus();
}, { flush: "post" });
onBeforeUnmount(stopReading);
</script>

<template>
  <DevManagementDetailDrawer :open="open" presentation="dialog" :z-index="170" :labelled-by="titleId"
    :restore-focus="restoreFocus" @close="emit('close')">
    <section class="flex h-[min(680px,84vh)] max-h-full w-[860px] max-w-full flex-col overflow-hidden rounded-lg border border-slate-200 bg-white text-slate-700 shadow-2xl"
      tabindex="-1" data-dev-management-layer-panel>
      <header class="flex shrink-0 items-center justify-between gap-3 border-b border-slate-200 px-5 py-4">
        <div>
          <h2 :id="titleId" class="text-base font-bold text-slate-900">选择BOM物料</h2>
          <p class="mt-0.5 text-xs text-slate-500">{{ child ? "添加为当前节点的下级" : "添加为产品顶层节点" }}</p>
        </div>
        <button type="button" class="grid size-8 place-items-center rounded-md hover:bg-slate-100" aria-label="关闭物料选择" @click="emit('close')">
          <X :size="18" aria-hidden="true" />
        </button>
      </header>
      <div class="shrink-0 border-b border-slate-100 p-4">
        <PlatformPickerFrame class="gap-2 px-3">
          <Search :size="16" class="shrink-0 text-slate-400" aria-hidden="true" />
          <input ref="searchInput" :value="keyword" type="search" class="min-w-0 flex-1 border-0 bg-transparent text-sm outline-none"
            aria-label="搜索物料代码、图号、名称或规格" placeholder="搜索物料代码、图号、名称或规格"
            @input="search($event.target.value)" @keydown.enter="selectFirst" />
        </PlatformPickerFrame>
      </div>
      <div class="min-h-0 flex-1 overflow-auto p-3 [scrollbar-width:thin]" :aria-busy="loading">
        <p v-if="loading" class="flex h-full items-center justify-center gap-2 text-sm text-slate-500" role="status">
          <LoaderCircle :size="16" class="animate-spin text-blue-600" aria-hidden="true" />正在加载物料
        </p>
        <div v-else-if="error" class="flex h-full flex-col items-center justify-center gap-3 text-sm text-red-700" role="alert">
          <span>{{ error }}</span>
          <button type="button" class="rounded-md border border-slate-300 px-3 py-1.5 text-blue-700 hover:bg-blue-50" @click="load">重试</button>
        </div>
        <p v-else-if="!rows.length" class="py-16 text-center text-sm text-slate-500" role="status">暂无匹配物料</p>
        <ul v-else class="divide-y divide-slate-100">
          <li v-for="row in rows" :key="row.id">
            <button type="button"
              class="grid w-full grid-cols-[170px_minmax(0,1fr)_130px_90px] items-center gap-3 px-3 py-2.5 text-left hover:bg-blue-50 focus-visible:outline-offset-[-2px]"
              :aria-label="`选择 ${row.materialName}（${row.materialCode}）`" @click="emit('select', row)">
              <span class="min-w-0">
                <span class="block truncate font-mono text-xs font-semibold text-blue-700" :title="row.drawingNumber || row.materialCode">
                  {{ row.drawingNumber || row.materialCode }}
                </span>
                <span v-if="row.drawingNumber" class="mt-0.5 block truncate font-mono text-[11px] text-slate-500" :title="row.materialCode">{{ row.materialCode }}</span>
              </span>
              <span class="min-w-0">
                <span class="block truncate text-[13px] font-semibold text-slate-800" :title="row.materialName">{{ row.materialName }}</span>
                <span class="mt-0.5 block truncate text-xs text-slate-500" :title="row.materialSpec">{{ row.materialSpec || "-" }}</span>
              </span>
              <span class="truncate text-xs text-slate-500" :title="row.materialCategory">{{ row.materialCategory || "-" }}</span>
              <span class="truncate text-center text-xs font-semibold" :class="row.supplyType === '外购' ? 'text-amber-600' : 'text-blue-600'"
                :title="row.supplyType">{{ row.supplyType || "-" }}</span>
            </button>
          </li>
        </ul>
      </div>
      <footer class="flex shrink-0 items-center justify-between gap-3 border-t border-slate-200 px-4 py-3 text-xs text-slate-600">
        <span aria-live="polite">第 {{ page }} / {{ totalPages }} 页 · {{ total }} 项</span>
        <div class="flex gap-2">
          <button type="button" class="rounded-md border border-slate-200 px-3 py-1.5 hover:bg-slate-50 disabled:opacity-50"
            :disabled="loading || page <= 1" @click="changePage(page - 1)">上一页</button>
          <button type="button" class="rounded-md border border-slate-200 px-3 py-1.5 hover:bg-slate-50 disabled:opacity-50"
            :disabled="loading || page >= totalPages" @click="changePage(page + 1)">下一页</button>
        </div>
      </footer>
    </section>
  </DevManagementDetailDrawer>
</template>
