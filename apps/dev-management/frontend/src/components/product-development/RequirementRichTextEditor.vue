<script setup>
import { computed } from "vue";
import { PlatformRichTextEditor, sanitizeRichHtml } from "@platform-ui";
import { requirementRichTextForEditor } from "./requirement-rich-text.js";

const props = defineProps({
  modelValue: { type: String, default: "" },
  ariaLabel: { type: String, required: true },
  placeholder: { type: String, default: "请输入内容" },
  disabled: { type: Boolean, default: false },
  editorId: { type: String, default: "" },
});

const emit = defineEmits(["update:modelValue"]);
const editorValue = computed(() => requirementRichTextForEditor(props.modelValue, sanitizeRichHtml));
</script>

<template>
  <PlatformRichTextEditor
    :model-value="editorValue"
    :editor-id="editorId"
    :aria-label="ariaLabel"
    :placeholder="placeholder"
    :disabled="disabled"
    compact
    @update:model-value="emit('update:modelValue', $event)"
  />
</template>
