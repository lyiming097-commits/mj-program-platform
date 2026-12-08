<script setup>
import { ref } from "vue";
import { Upload } from "@lucide/vue";

const props = defineProps({
  id: { type: String, default: "" },
  name: { type: String, default: "attachments" },
  accept: { type: String, default: "" },
  multiple: { type: Boolean, default: false },
  dropzone: { type: Boolean, default: false },
  disabled: { type: Boolean, default: false },
  pasteHint: { type: Boolean, default: false },
});

const emit = defineEmits(["change"]);
const fileInput = ref(null);
const dragActive = ref(false);
let dragDepth = 0;

function selectFiles() {
  if (!props.disabled) fileInput.value?.click();
}

function handleChange(event) {
  emit("change", event);
}

function enterDrag(event) {
  if (props.disabled || !Array.from(event.dataTransfer?.types || []).includes("Files")) return;
  dragDepth += 1;
  dragActive.value = true;
}

function leaveDrag() {
  dragDepth = Math.max(0, dragDepth - 1);
  if (!dragDepth) dragActive.value = false;
}

function dropFiles(event) {
  dragDepth = 0;
  dragActive.value = false;
  if (props.disabled) return;

  const incoming = Array.from(event.dataTransfer?.files || []);
  const files = props.multiple ? incoming : incoming.slice(0, 1);
  if (!files.length) return;
  emit("change", { target: { files, value: "" } });
}
</script>

<template>
  <div
    v-if="dropzone"
    class="flex min-h-24 w-full flex-col items-center justify-center gap-1.5 rounded-md border-2 border-dashed px-3 py-3 text-center transition-colors"
    :class="[
      dragActive
        ? 'border-blue-400 bg-blue-50 text-blue-700 ring-2 ring-blue-100'
        : 'border-slate-300 bg-slate-50/50 text-slate-500 hover:border-blue-400 hover:bg-blue-50 hover:text-blue-700',
      disabled ? 'cursor-not-allowed opacity-50' : 'cursor-pointer',
    ]"
    role="button"
    :tabindex="disabled ? -1 : 0"
    :aria-disabled="disabled"
    :aria-label="pasteHint ? '拖动附件到此处上传，也可点击添加文件，或使用 Ctrl+V / Cmd+V 粘贴附件' : '拖动附件到此处上传，也可点击此区域添加文件'"
    :aria-keyshortcuts="pasteHint ? 'Control+V Meta+V' : undefined"
    @click="selectFiles"
    @keydown.enter.prevent="selectFiles"
    @keydown.space.prevent="selectFiles"
    @dragenter.prevent="enterDrag"
    @dragover.prevent
    @dragleave.prevent="leaveDrag"
    @drop.prevent="dropFiles"
  >
    <Upload class="h-5 w-5" />
    <strong class="text-xs font-semibold">
      {{ dragActive ? "松开以上传附件" : "拖动附件到此处上传" }}
    </strong>
    <span class="text-[11px] font-medium text-slate-400">
      {{ pasteHint ? "也可点击添加文件，或使用 Ctrl+V / Cmd+V 粘贴附件" : "也可点击此区域添加文件" }}
    </span>
  </div>
  <button
    v-else
    type="button"
    class="inline-flex h-8 items-center gap-1.5 rounded-md border border-blue-200 bg-blue-50 px-3 text-xs font-semibold text-blue-700 transition-colors hover:border-blue-300 hover:bg-blue-100 disabled:cursor-not-allowed disabled:opacity-50"
    :disabled="disabled"
    @click="selectFiles"
  >
    <Upload class="h-3.5 w-3.5" />
    选择文件
  </button>
  <input
    :id="id"
    ref="fileInput"
    :name="name"
    :accept="accept || undefined"
    :multiple="multiple"
    type="file"
    class="sr-only"
    :disabled="disabled"
    @change="handleChange"
  />
</template>
