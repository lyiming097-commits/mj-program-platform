<script setup>
import { computed } from "vue";

import { normalizeParameterText, parameterItems } from "@/features/competitorParameters";

const props = defineProps({
  modelValue: { type: [String, Array], default: "" },
  readonly: Boolean,
  rows: { type: Number, default: 7 },
  placeholder: {
    type: String,
    default: "每条参数单独一行；也可粘贴 1. 参数、2. 参数或参数 3：内容",
  },
});
const emit = defineEmits(["update:modelValue"]);
const text = computed(() => normalizeParameterText(props.modelValue));
const items = computed(() => parameterItems(props.modelValue));
</script>

<template>
  <textarea
    v-if="!readonly"
    class="control parameter-textarea"
    :value="text"
    :rows="rows"
    :placeholder="placeholder"
    spellcheck="false"
    @input="emit('update:modelValue', $event.target.value)"
  />
  <p v-if="!readonly" class="parameter-format-note">格式：每条参数单独一行，或使用“1. 参数”“（2）参数”“参数 3：内容”等明确编号。系统只按换行和这些编号自动拆分；颜色、比例及 mm/s、QB/T 等“/”内容会完整保留。</p>
  <ol v-else-if="items.length" class="parameter-preview">
    <li v-for="(item, index) in items" :key="`${item}-${index}`">{{ item }}</li>
  </ol>
  <p v-else class="parameter-empty">暂无参数</p>
</template>

<style scoped>
.parameter-textarea {
  display: block;
  width: 100%;
  min-height: 168px;
  resize: vertical;
  line-height: 1.65;
}

.parameter-format-note {
  margin: 7px 0 0;
  color: #71839a;
  font-size: 11px;
  line-height: 1.55;
}

.parameter-preview {
  display: grid;
  gap: 8px;
  margin: 0;
  padding: 0;
  list-style: none;
  counter-reset: parameter;
}

.parameter-preview li {
  position: relative;
  min-width: 0;
  border-bottom: 1px solid #edf1f5;
  padding: 0 0 8px 28px;
  color: #385373;
  font-size: 11px;
  line-height: 1.6;
  overflow-wrap: anywhere;
  counter-increment: parameter;
}

.parameter-preview li::before {
  position: absolute;
  top: 0;
  left: 0;
  display: grid;
  width: 20px;
  height: 20px;
  place-items: center;
  border-radius: 50%;
  background: #e8f0fb;
  color: #245a9e;
  content: counter(parameter);
  font-size: 9px;
  font-weight: 800;
}

.parameter-preview li:last-child {
  border-bottom: 0;
  padding-bottom: 0;
}

.parameter-empty {
  margin: 0;
  color: #94a3b8;
  font-size: 11px;
}
</style>
