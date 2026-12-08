<script setup>
import { computed, nextTick, onBeforeUnmount, ref, useId, watch } from "vue";
import { Loader2, X } from "@lucide/vue";
import { backdropDismiss as vBackdropDismiss } from "@platform-ui/backdrop-dismiss.js";
import { createManualQrPng, manualQrUrl } from "./manualQrImage.js";

const props = defineProps({ url: { type: String, default: "" }, label: { type: String, default: "说明书" } });
const id = useId();
const dialog = ref(null);
const closeButton = ref(null);
const open = ref(false);
const imageUrl = ref("");
const generating = ref(false);
const copyState = ref("");
const error = ref("");
const source = computed(() => manualQrUrl(props.url));
const title = computed(() => `${props.label}二维码`);
let sequence = 0;
let blob = null;
let returnFocus = null;

function releaseImage() {
  if (imageUrl.value) URL.revokeObjectURL(imageUrl.value);
  imageUrl.value = "";
  blob = null;
}

function close(restoreFocus = true) {
  ++sequence;
  const trigger = returnFocus;
  returnFocus = null;
  dialog.value?.close();
  open.value = false;
  generating.value = false;
  copyState.value = "";
  error.value = "";
  releaseImage();
  if (restoreFocus && trigger?.isConnected) nextTick(() => trigger.focus({ preventScroll: true }));
}

function copyImage(imagePromise, requestId = sequence) {
  copyState.value = "copying";
  error.value = "";
  const failed = () => {
    if (requestId !== sequence || !open.value) return;
    if (!generating.value && !imageUrl.value) return;
    copyState.value = "failed";
    error.value = "二维码复制失败，请点击“复制二维码”重试，或下载图片。";
  };
  try {
    if (!navigator.clipboard?.write || typeof ClipboardItem === "undefined") {
      failed();
      return;
    }
    // Keep this call in the original click event, including when PNG encoding
    // is still pending, so browsers retain the user's clipboard activation.
    const write = navigator.clipboard.write([new ClipboardItem({ "image/png": imagePromise })]);
    Promise.resolve(write).then(() => {
      if (requestId === sequence && open.value) copyState.value = "copied";
    }, failed);
  } catch { failed(); }
}

function generateAndCopy() {
  const requestId = ++sequence;
  const url = source.value;
  releaseImage();
  generating.value = true;
  const imagePromise = createManualQrPng(url).then(image => {
    if (requestId !== sequence || !open.value || url !== source.value) throw new DOMException("二维码已关闭", "AbortError");
    blob = image;
    imageUrl.value = URL.createObjectURL(image);
    generating.value = false;
    return image;
  });
  void imagePromise.catch(() => {
    if (requestId !== sequence || !open.value) return;
    generating.value = false;
    copyState.value = "failed";
    error.value = "二维码生成失败，请重试。";
  });
  copyImage(imagePromise, requestId);
}

function openQr() {
  if (!source.value || open.value) return;
  returnFocus = document.activeElement;
  open.value = true;
  generateAndCopy();
  const requestId = sequence;
  nextTick(() => {
    if (requestId !== sequence || !open.value) return;
    dialog.value?.showModal();
    closeButton.value?.focus({ preventScroll: true });
  });
}

function retryCopy() {
  if (!blob || copyState.value === "copying") return;
  copyImage(blob);
}

function download() {
  if (!imageUrl.value) return;
  const link = document.createElement("a");
  link.href = imageUrl.value;
  link.download = `${props.label.replace(/[\\/:*?"<>|]/g, "_")}二维码.png`;
  link.click();
}

function keydown(event) {
  if (event.key !== "Escape") return;
  event.preventDefault();
  event.stopPropagation();
  close();
}

watch(() => props.url, () => close());
onBeforeUnmount(() => close(false));
</script>

<template>
  <button type="button" :aria-label="title" aria-haspopup="dialog" :disabled="!source"
    class="inline-flex h-7 shrink-0 items-center rounded-md border border-blue-100 bg-blue-50 px-2 text-xs font-semibold text-blue-600 hover:bg-blue-100 disabled:cursor-not-allowed disabled:opacity-40"
    @click.stop="openQr">二维码</button>
  <Teleport to="body">
    <dialog v-if="open" ref="dialog" v-backdrop-dismiss="close" class="manual-qr-dialog bg-slate-900/25 p-4"
      :aria-labelledby="`${id}-title`" :aria-describedby="`${id}-status`" @cancel.prevent.stop="close()" @keydown="keydown">
      <section class="flex max-h-full w-[420px] max-w-full flex-col overflow-y-auto rounded-xl border border-slate-200 bg-white p-5 shadow-xl" @click.stop>
        <header class="flex items-center justify-between gap-3">
          <h2 :id="`${id}-title`" class="text-base font-semibold text-slate-900">{{ title }}</h2>
          <button ref="closeButton" type="button" aria-label="关闭二维码" class="rounded-md p-1 text-slate-500 hover:bg-slate-100" @click="close()"><X class="h-4 w-4" aria-hidden="true" /></button>
        </header>
        <div class="flex min-h-64 items-center justify-center py-4" :aria-busy="generating">
          <img v-if="imageUrl" :src="imageUrl" :alt="title" width="512" height="512" class="h-auto w-72 max-w-full" />
          <Loader2 v-else-if="generating" class="h-6 w-6 animate-spin text-blue-600" aria-hidden="true" />
        </div>
        <p :id="`${id}-status`" role="status" class="text-center text-xs leading-5 text-slate-600">
          {{ generating ? '正在生成并复制二维码…' : copyState === 'copying' ? '正在复制二维码…' : copyState === 'copied' ? '二维码图片已复制' : imageUrl ? '可扫描或下载二维码图片' : '' }}
        </p>
        <p v-if="error" role="alert" class="mt-2 text-xs leading-5 text-red-600">{{ error }}</p>
        <footer class="mt-4 flex justify-end gap-2">
          <button v-if="!imageUrl && !generating" type="button" class="h-8 rounded-md bg-blue-600 px-3 text-xs font-semibold text-white hover:bg-blue-700" @click="generateAndCopy">重新生成</button>
          <template v-else>
            <button type="button" :disabled="!imageUrl" class="h-8 rounded-md border border-slate-200 px-3 text-xs font-semibold text-slate-600 hover:bg-slate-50 disabled:opacity-40" @click="download">下载二维码</button>
            <button type="button" :disabled="!imageUrl || copyState === 'copying'" class="h-8 rounded-md bg-blue-600 px-3 text-xs font-semibold text-white hover:bg-blue-700 disabled:opacity-40" @click="retryCopy">复制二维码</button>
          </template>
        </footer>
      </section>
    </dialog>
  </Teleport>
</template>

<style scoped>
.manual-qr-dialog {
  position: fixed;
  inset: 0;
  margin: 0;
  width: 100vw;
  height: 100dvh;
  max-width: none;
  max-height: none;
  border: 0;
}
.manual-qr-dialog[open] { display: flex; align-items: center; justify-content: center; }
.manual-qr-dialog::backdrop { background: transparent; }
</style>
