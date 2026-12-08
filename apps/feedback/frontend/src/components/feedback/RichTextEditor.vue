<script setup>
import { ref } from "vue";

import { PlatformRichTextEditor } from "@platform-ui";

const props = defineProps({
  modelValue: { type: String, default: "" },
  editorId: { type: String, default: "" },
  showToolbar: { type: Boolean, default: false },
  showPasteButton: { type: Boolean, default: true },
  disabled: { type: Boolean, default: false },
  invalid: { type: Boolean, default: false },
  placeholder: { type: String, default: "请输入详情" },
  ariaLabel: { type: String, default: "详情" },
  ariaDescribedby: { type: String, default: "" },
  compact: { type: Boolean, default: false },
  fillHeight: { type: Boolean, default: false },
});

const emit = defineEmits(["blur", "update:modelValue"]);
const editorRef = ref(null);

function focus() {
  editorRef.value?.focus?.();
}

defineExpose({ focus });
</script>

<template>
  <div
    class="feedback-rich-editor"
    :class="{
      'feedback-rich-editor-paste-only': !props.showToolbar && props.showPasteButton,
      'feedback-rich-editor-fill-height': props.fillHeight,
    }"
  >
    <PlatformRichTextEditor
      ref="editorRef"
      :model-value="props.modelValue"
      :editor-id="props.editorId"
      :show-toolbar="props.showToolbar"
      :show-paste-button="props.showPasteButton"
      :disabled="props.disabled"
      :invalid="props.invalid"
      :placeholder="props.placeholder"
      :aria-label="props.ariaLabel"
      :aria-describedby="props.ariaDescribedby"
      :compact="props.compact"
      @blur="emit('blur', $event)"
      @update:model-value="emit('update:modelValue', $event)"
    />
  </div>
</template>

<style scoped>
.feedback-rich-editor-paste-only :deep(.platform-rich-editor-toolbar) {
  justify-content: flex-end;
}

@media (min-width: 768px) {
  .feedback-rich-editor-fill-height,
  .feedback-rich-editor-fill-height :deep(.platform-rich-editor) {
    display: flex;
    min-height: 0;
    flex: 1;
    flex-direction: column;
  }

  .feedback-rich-editor-fill-height :deep(.platform-rich-editor-content) {
    min-height: 0;
    max-height: none;
    flex: 1;
  }
}
</style>
