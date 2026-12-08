<script setup>
import { computed } from "vue";
import { sanitizeRichHtml } from "@platform-ui";
import { requirementRichTextHtml } from "./requirement-rich-text.js";

const props = defineProps({
  content: { type: String, default: "" },
  emptyText: { type: String, default: "暂无内容" },
});

const safeHtml = computed(() => requirementRichTextHtml(props.content, sanitizeRichHtml));
const hasContent = computed(() => Boolean(String(props.content ?? "").trim() && safeHtml.value));
</script>

<template>
  <div v-if="hasContent" class="pd-requirement-rich-text" v-html="safeHtml" />
  <p v-else class="pd-requirement-rich-text-empty">{{ emptyText }}</p>
</template>

<style scoped>
.pd-requirement-rich-text,
.pd-requirement-rich-text-empty {
  min-width: 0;
  margin: 8px 0 0;
  overflow-wrap: anywhere;
  color: #475569;
  font-size: 13px;
  line-height: 22px;
}

.pd-requirement-rich-text :deep(p),
.pd-requirement-rich-text :deep(div),
.pd-requirement-rich-text :deep(blockquote),
.pd-requirement-rich-text :deep(pre) {
  margin: 0 0 8px;
}

.pd-requirement-rich-text :deep(p:last-child),
.pd-requirement-rich-text :deep(div:last-child),
.pd-requirement-rich-text :deep(blockquote:last-child),
.pd-requirement-rich-text :deep(pre:last-child) {
  margin-bottom: 0;
}

.pd-requirement-rich-text :deep(ul),
.pd-requirement-rich-text :deep(ol) {
  margin: 6px 0 8px;
  padding-left: 22px;
}

.pd-requirement-rich-text :deep(ul) { list-style: disc; }
.pd-requirement-rich-text :deep(ol) { list-style: decimal; }
.pd-requirement-rich-text :deep(a) { color: #2563eb; text-decoration: underline; text-underline-offset: 2px; }
.pd-requirement-rich-text :deep(img) { display: block; max-width: min(100%, 640px); height: auto; margin: 8px 0; border: 1px solid #e2e8f0; border-radius: 6px; }
.pd-requirement-rich-text-empty { color: #94a3b8; }
</style>
