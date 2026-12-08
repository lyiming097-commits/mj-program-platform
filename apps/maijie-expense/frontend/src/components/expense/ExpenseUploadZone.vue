<script setup>
import { onBeforeUnmount, onMounted, shallowRef, useTemplateRef, watch } from "vue";
import { Download, FolderUp, UploadCloud } from "lucide-vue-next";

const props = defineProps({
  confirmed: { type: Boolean, default: false },
  templateReady: { type: Boolean, default: false },
  busy: { type: Boolean, default: false },
});

const emit = defineEmits(["blocked", "download", "files"]);
const invoiceInput = useTemplateRef("invoiceInput");
const folderInput = useTemplateRef("folderInput");
const pasteZone = useTemplateRef("pasteZone");
const dragging = shallowRef(false);
const selected = shallowRef(false);
const desktop = shallowRef(false);
const pasteHint = shallowRef("");
let desktopMedia;

function syncDesktop() {
  desktop.value = desktopMedia.matches;
  selected.value = false;
  pasteHint.value = "";
}

onMounted(() => {
  desktopMedia = window.matchMedia("(min-width: 768px)");
  syncDesktop();
  desktopMedia.addEventListener("change", syncDesktop);
});
onBeforeUnmount(() => desktopMedia?.removeEventListener("change", syncDesktop));
watch(() => props.confirmed, value => {
  if (!value) selected.value = false;
});

function selectZone(event) {
  if (!desktop.value) { openPicker("invoice"); return; }
  if (props.busy) return;
  if (!props.confirmed) { emit("blocked"); return; }
  event.currentTarget.focus();
  selected.value = true;
  pasteHint.value = "";
}

function handlePaste(event) {
  if (!desktop.value || !selected.value || props.busy || !props.confirmed) return;
  const items = Array.from(event.clipboardData?.items || []);
  const images = items.length
    ? items.filter(item => item.kind === "file" && item.type.startsWith("image/")).map(item => item.getAsFile()).filter(Boolean)
    : Array.from(event.clipboardData?.files || []).filter(file => file.type.startsWith("image/"));
  if (!images.length) {
    pasteHint.value = "剪贴板中没有图片，请复制图片后重试";
    return;
  }
  event.preventDefault();
  const supported = images.filter(file => ["image/png", "image/jpeg"].includes(file.type));
  const stamp = Date.now();
  const files = supported.map((file, index) => new File([file],
    `剪贴板图片-${stamp}-${index + 1}.${file.type === "image/jpeg" ? "jpg" : "png"}`, { type: file.type }));
  pasteHint.value = supported.length !== images.length ? "部分图片格式不支持，请使用 PNG 或 JPG 图片" : "";
  emitFiles(files);
}

function openPicker(kind) {
  if (props.busy) return;
  if (!props.confirmed) {
    emit("blocked");
    return;
  }
  (kind === "folder" ? folderInput : invoiceInput).value?.click();
}

function emitFiles(files) {
  const selected = Array.from(files || []);
  if (selected.length) emit("files", selected);
}

function handleDrop(event) {
  dragging.value = false;
  if (props.busy) return;
  if (!props.confirmed) {
    emit("blocked");
    return;
  }
  emitFiles(event.dataTransfer?.files);
}
</script>

<template>
  <div>
    <div class="flex flex-wrap gap-2">
      <button type="button" class="expense-button-secondary" :disabled="!confirmed || busy" @click="openPicker('invoice')"><UploadCloud class="h-4 w-4" />{{ busy ? "识别中..." : "上传票据/excel" }}</button>
      <button type="button" class="expense-button-secondary" :disabled="!confirmed || busy" @click="openPicker('folder')"><FolderUp class="h-4 w-4" />上传文件夹</button>
      <button type="button" class="expense-button-secondary" :disabled="!templateReady" @click="emit('download')"><Download class="h-4 w-4" />下载 Excel 模板</button>
    </div>

    <input ref="invoiceInput" class="hidden" type="file" accept=".pdf,.ofd,.jpg,.jpeg,.png,.xlsx" multiple @change="emitFiles($event.target.files); $event.target.value = ''" />
    <input ref="folderInput" class="hidden" type="file" multiple webkitdirectory @change="emitFiles($event.target.files); $event.target.value = ''" />

    <div
      class="mt-3 flex min-h-[118px] w-full items-center justify-center gap-4 rounded-lg border border-dashed px-5 text-left transition-colors"
      :class="[
        selected && confirmed ? 'border-blue-600 bg-blue-50 ring-2 ring-blue-500 ring-offset-2' : dragging ? 'border-blue-500 bg-blue-50' : confirmed && !busy ? 'border-blue-300 bg-blue-50/30 hover:bg-blue-50' : 'cursor-not-allowed border-slate-300 bg-slate-50',
      ]"
      @click.self="pasteZone?.click()"
      @dragenter.prevent="dragging = true"
      @dragover.prevent="dragging = true"
      @dragleave.prevent="dragging = false"
      @drop.prevent="handleDrop"
    >
      <button
        ref="pasteZone"
        type="button"
        class="flex min-h-[118px] min-w-0 flex-1 items-center justify-center gap-4 text-left"
        :class="desktop ? 'py-4 outline-none' : ''"
        aria-label="票据上传区域"
        :aria-pressed="desktop ? selected : undefined"
        :aria-disabled="!confirmed || busy"
        :aria-busy="busy"
        @click="selectZone"
        @focus="selected = desktop && confirmed && !busy"
        @blur="selected = false; pasteHint = ''"
        @keydown.esc="desktop && $event.currentTarget.blur()"
        @paste="handlePaste"
      >
        <span class="flex h-12 w-12 shrink-0 items-center justify-center rounded-lg bg-white text-blue-600 shadow-sm"><UploadCloud class="h-6 w-6" /></span>
        <span v-if="confirmed" class="min-w-0">
          <strong class="block text-sm text-slate-800">{{ busy ? "正在识别票据，请稍候" : "拖拽电子票据到这里，系统将识别并生成费用明细" }}</strong>
          <span v-if="desktop" class="mt-1 block text-xs font-medium text-blue-600">{{ selected ? '已选中，按 Ctrl+V 粘贴图片（Mac：⌘V）' : '点击选中此区域，可按 Ctrl+V 粘贴剪贴板图片' }}</span>
          <small class="mt-1 block text-xs leading-5 text-slate-400">同一批只上传一种票证，例如飞机票和高铁票请分批上传。支持 PDF、OFD、JPG、PNG 和 XLSX。</small>
        </span>
        <span v-else class="min-w-0">
          <strong class="block text-sm text-slate-700">请先完成并确认申请信息</strong>
          <small class="mt-1 block text-xs leading-5 text-slate-400">核对公司抬头后，第二步上传票据将解锁</small>
        </span>
      </button>
      <button v-if="desktop" type="button" class="expense-button-primary shrink-0" :disabled="!confirmed || busy" @click="openPicker('invoice')"><FolderUp class="h-4 w-4" aria-hidden="true" />从本地上传</button>
    </div>
    <p v-if="desktop && pasteHint" role="status" class="mt-2 text-xs text-amber-700">{{ pasteHint }}</p>
  </div>
</template>
