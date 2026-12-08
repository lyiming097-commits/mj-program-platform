<script setup>
import { computed, defineAsyncComponent, onBeforeUnmount, ref, shallowRef, watch } from "vue";
import { Download, FileText, Minus, Plus, RefreshCw } from "@lucide/vue";
import { isImageAttachment, isPdfAttachment } from "@/utils/attachmentFiles";
import { formatCurrency } from "@/utils/formatters";
import { readAttachmentBlob } from "@/utils/readAttachmentBlob";

const ExpensePdfPreview = defineAsyncComponent(() => import("./ExpensePdfPreview.vue"));
const props = defineProps({ title: String, standalone: Boolean, emptyHint: { type: String, default: "无法对比这一侧的文件" }, files: { type: Array, default: () => [] }, fields: Object, note: String, status: String, differences: { type: Array, default: () => [] } });
const emit = defineEmits(["selected-file"]);
const selectedIndex = ref(0);
const selected = computed(() => props.files[selectedIndex.value] || null);
const blob = shallowRef(null);
const objectUrl = ref("");
const loading = ref(false);
const error = ref("");
const imageZoom = ref(1);
let controller;
let sequence = 0;

function releaseFile() {
  controller?.abort();
  if (objectUrl.value) URL.revokeObjectURL(objectUrl.value);
  objectUrl.value = "";
  blob.value = null;
}
async function load() {
  const current = ++sequence;
  releaseFile();
  error.value = "";
  loading.value = false;
  imageZoom.value = 1;
  const file = selected.value;
  if (!file || file.available === false) return;
  controller = new AbortController();
  loading.value = true;
  try {
    const data = await readAttachmentBlob(file, controller.signal);
    if (current !== sequence) return;
    blob.value = data;
    objectUrl.value = URL.createObjectURL(data);
  } catch (reason) {
    if (current === sequence) error.value = reason.message || "附件读取失败，请重试";
  } finally { if (current === sequence) loading.value = false; }
}
watch(() => props.files, () => { selectedIndex.value = 0; }, { flush: "sync" });
watch(selected, load, { immediate: true });
watch(selected, file => emit("selected-file", file), { immediate: true });
onBeforeUnmount(() => { sequence += 1; releaseFile(); });
</script>

<template>
  <section class="compare-pane flex min-h-0 min-w-0 flex-col overflow-hidden rounded-lg border border-slate-200 bg-white" :class="{ 'compare-pane-standalone': standalone }" :aria-label="title">
    <header class="shrink-0 border-b border-slate-200 p-3">
      <div class="flex items-center justify-between gap-2"><h3 class="text-sm font-bold text-slate-800">{{ title }}</h3><span v-if="status" class="rounded bg-slate-100 px-2 py-0.5 text-xs text-slate-600">{{ status }}</span></div>
      <div class="mt-2 flex items-center gap-2"><FileText class="h-4 w-4 shrink-0 text-slate-400" /><strong class="min-w-0 flex-1 truncate text-xs font-medium text-slate-700" :title="selected?.path || selected?.name">{{ selected?.name || '暂无原件' }}</strong><a v-if="objectUrl" :href="objectUrl" :download="selected.name" class="expense-icon-button shrink-0" :aria-label="`下载${title}：${selected.name}`" title="下载原件"><Download class="h-4 w-4" /></a></div>
      <p v-if="note" class="mt-1 text-xs text-slate-500">{{ note }}</p>
      <dl v-if="fields" class="mt-2 grid min-w-0 grid-cols-[auto_minmax(0,1fr)] gap-x-2 gap-y-1 text-xs"><dt class="text-slate-500">发票号码</dt><dd class="truncate tabular-nums text-slate-800" :title="fields.invoiceNo">{{ fields.invoiceNo || '未识别' }}</dd><dt class="text-slate-500">开票日期 / 价税合计</dt><dd class="text-slate-800"><span :class="{ 'compare-field-different': differences.includes('invoiceDate') }">{{ fields.invoiceDate || '未识别' }}</span><span class="px-2 text-slate-300">/</span><span :class="{ 'compare-field-different': differences.includes('invoiceAmount') }">{{ fields.invoiceAmount !== '' && fields.invoiceAmount != null ? formatCurrency(fields.invoiceAmount) : '未识别' }}</span></dd></dl>
      <div v-if="files.length > 1" class="mt-2 flex gap-1 overflow-x-auto" aria-label="选择已保留原件"><button v-for="(file, index) in files" :key="index" type="button" class="shrink-0 rounded border px-2 py-1 text-xs" :class="index === selectedIndex ? 'border-blue-200 bg-blue-50 text-blue-700' : 'border-slate-200 text-slate-500'" :aria-label="`查看原件 ${index + 1}：${file.name}`" :aria-pressed="index === selectedIndex" :title="file.name" @click="selectedIndex = index">原件 {{ index + 1 }}</button></div>
    </header>
    <div class="relative flex min-h-0 min-w-0 flex-1 flex-col bg-slate-800" :aria-busy="loading">
      <div v-if="loading" class="compare-pane-status" role="status">正在读取原件…</div>
      <div v-else-if="error" class="compare-pane-status" role="alert"><strong>原件读取失败</strong><span>{{ error }}</span><button type="button" class="expense-button-secondary" @click="load"><RefreshCw class="h-4 w-4" />重新加载</button></div>
      <div v-else-if="!selected || selected.available === false" class="compare-pane-status"><FileText class="h-10 w-10 text-slate-500" /><strong>{{ selected ? '原件已缺失' : '该费用暂无原件' }}</strong><span>{{ emptyHint }}</span></div>
      <ExpensePdfPreview v-else-if="blob && isPdfAttachment(selected)" :blob="blob" :name="selected.name" zoom-enabled />
      <template v-else-if="objectUrl && isImageAttachment(selected)">
        <div class="flex h-[46px] shrink-0 items-center justify-center gap-2 border-b border-slate-200 bg-white"><button type="button" class="expense-icon-button" aria-label="缩小图片" :disabled="imageZoom <= 1" @click="imageZoom = Math.max(1, imageZoom - .5)"><Minus class="h-4 w-4" /></button><button type="button" class="px-2 text-xs text-slate-700" @click="imageZoom = 1">适应窗口</button><button type="button" class="expense-icon-button" aria-label="放大图片" :disabled="imageZoom >= 3" @click="imageZoom = Math.min(3, imageZoom + .5)"><Plus class="h-4 w-4" /></button></div>
        <div class="compare-image-viewport min-h-0 flex-1 overflow-auto p-4" tabindex="0" aria-label="图片原件，可滚动查看放大内容"><div class="flex h-full min-h-0 items-start justify-start"><img class="compare-image" :class="{ 'compare-image--fit': imageZoom === 1 }" :style="imageZoom > 1 ? { width: `${imageZoom * 100}%` } : null" :src="objectUrl" :alt="selected.name" @error="error = '图片无法显示，请下载原件查看'" /></div></div>
      </template>
      <div v-else class="compare-pane-status"><FileText class="h-10 w-10 text-slate-500" /><strong>此文件格式暂不支持在线预览</strong><span>可通过上方下载按钮查看原件</span></div>
    </div>
  </section>
</template>

<style scoped>
.compare-pane { display: grid; grid-template-rows: subgrid; grid-row: span 2; row-gap: 0; }
.compare-pane-standalone { display: flex; grid-row: auto; }
.compare-field-different { border-radius: 4px; background: #fffbeb; color: #b45309; padding: 2px 4px; font-weight: 600; }
.compare-pane-status { display: flex; flex: 1; flex-direction: column; justify-content: center; align-items: center; gap: 12px; padding: 24px; color: #e2e8f0; font-size: 13px; text-align: center; }
.compare-image { flex: 0 0 auto; max-width: none; }
.compare-image--fit { width: 100%; height: 100%; object-fit: contain; }
</style>
