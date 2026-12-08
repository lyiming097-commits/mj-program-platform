<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from "vue";
import { PlatformImagePreviewDialog, sanitizeRichHtml } from "@platform-ui";

const props = defineProps({ record: { type: Object, required: true } });
const emit = defineEmits(["preview-change"]);
const root = ref(null);
const previewSource = ref("");
const html = computed(() => sanitizeRichHtml(props.record?.contentHtml || ""));
let previousFocus = null;

watch(html, async () => {
  await nextTick();
  root.value?.querySelectorAll("img").forEach((image) => {
    image.tabIndex = 0;
    image.setAttribute("role", "button");
    image.setAttribute("aria-label", "查看图片原图");
    image.setAttribute("title", "点击查看大图");
  });
}, { immediate: true, flush: "post" });

function preview(event) {
  if (event.type === "keydown" && !["Enter", " "].includes(event.key)) return;
  const image = event.target?.closest?.("img");
  if (!image || !root.value?.contains(image)) return;
  event.preventDefault();
  previousFocus = image;
  previewSource.value = image.getAttribute("src") || "";
  emit("preview-change", Boolean(previewSource.value));
}

async function closePreview() {
  previewSource.value = "";
  // Let the nested dialog consume Escape before the parent drawer handles it.
  await nextTick();
  emit("preview-change", false);
  // The parent removes its inert state in response to preview-change.
  await nextTick();
  if (previousFocus?.isConnected && !previousFocus.closest("[inert]")) previousFocus.focus({ preventScroll: true });
  previousFocus = null;
}
onBeforeUnmount(() => emit("preview-change", false));
</script>

<template>
  <div ref="root" class="task-record-content" @click="preview" @keydown="preview">
    <div v-if="html" class="task-record-content__rich" v-html="html" />
    <p v-else-if="record.contentText" class="task-record-content__text">{{ record.contentText }}</p>
  </div>
  <PlatformImagePreviewDialog :open="Boolean(previewSource)" :source="previewSource" @close="closePreview" />
</template>

<style scoped>
.task-record-content { color: #475569; font-size: 13px; line-height: 22px; overflow-wrap: anywhere; }
.task-record-content__text { margin: 8px 0 0; white-space: pre-wrap; }
.task-record-content__rich { margin-top: 8px; }
.task-record-content__rich :deep(p) { margin: 0 0 6px; }
.task-record-content__rich :deep(p:last-child) { margin-bottom: 0; }
.task-record-content__rich :deep(img) { display: block; max-width: 100%; max-height: 220px; margin-top: 8px; border: 1px solid #e2e8f0; border-radius: 6px; cursor: zoom-in; object-fit: contain; }
.task-record-content__rich :deep(img:focus-visible) { outline: 2px solid #60a5fa; outline-offset: 2px; }
</style>
