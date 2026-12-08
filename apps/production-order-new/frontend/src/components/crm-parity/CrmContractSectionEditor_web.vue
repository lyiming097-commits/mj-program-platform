<script setup>
import { nextTick, onMounted, ref, watch } from 'vue';

const props = defineProps({
  modelValue: { type: String, default: undefined },
  defaultValue: { type: String, default: '' },
  fields: { type: Array, default: () => [] },
  placeholder: { type: String, default: '请输入本条合同内容' },
  ariaLabel: { type: String, default: '' },
});

const emit = defineEmits(['update:modelValue', 'reset']);
const editor = ref(null);
const selectedFieldKey = ref('');
let savedRange = null;

function escapeHtml(value) {
  return String(value ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function activeText() {
  return props.modelValue === undefined || props.modelValue === null
    ? props.defaultValue
    : props.modelValue;
}

function renderHtml(value) {
  let html = escapeHtml(value).replace(/\r?\n/g, '<br>');
  props.fields.forEach((field) => {
    const key = escapeHtml(field.key);
    const label = escapeHtml(field.label);
    const chip = `<span data-contract-field="${key}" contenteditable="false" class="contract-field-chip">${label}</span>`;
    html = html
      .replaceAll(`〔${key}〕`, chip)
      .replaceAll(`{{${key}}}`, chip);
  });
  return html || '<br>';
}

function textFromNode(node) {
  if (node.nodeType === Node.TEXT_NODE) return node.nodeValue || '';
  if (node.nodeType !== Node.ELEMENT_NODE) return '';
  if (node.dataset?.contractField) return `〔${node.dataset.contractField}〕`;
  if (node.tagName === 'BR') return '\n';
  let value = Array.from(node.childNodes).map(textFromNode).join('');
  if (['DIV', 'P', 'LI'].includes(node.tagName)) value += '\n';
  return value;
}

function canonicalText() {
  if (!editor.value) return '';
  return textFromNode(editor.value)
    .replace(/\u00a0/g, ' ')
    .replace(/\n{3,}/g, '\n\n')
    .replace(/\n+$/, '');
}

function syncEditor() {
  if (!editor.value) return;
  editor.value.innerHTML = renderHtml(activeText());
}

function rememberSelection() {
  const selection = window.getSelection();
  if (!selection?.rangeCount || !editor.value) return;
  const range = selection.getRangeAt(0);
  if (editor.value.contains(range.commonAncestorContainer)) savedRange = range.cloneRange();
}

function insertField(field) {
  if (!editor.value || !field?.key) return;
  editor.value.focus();
  const selection = window.getSelection();
  const range = savedRange && editor.value.contains(savedRange.commonAncestorContainer)
    ? savedRange
    : document.createRange();
  if (!savedRange || !editor.value.contains(savedRange.commonAncestorContainer)) {
    range.selectNodeContents(editor.value);
    range.collapse(false);
  }
  range.deleteContents();
  const chip = document.createElement('span');
  chip.dataset.contractField = field.key;
  chip.contentEditable = 'false';
  chip.className = 'contract-field-chip';
  chip.textContent = field.label;
  range.insertNode(chip);
  range.setStartAfter(chip);
  range.collapse(true);
  selection?.removeAllRanges();
  selection?.addRange(range);
  savedRange = range.cloneRange();
  emit('update:modelValue', canonicalText());
}

function insertSelectedField() {
  const field = props.fields.find(item => item.key === selectedFieldKey.value);
  if (!field) return;
  insertField(field);
  selectedFieldKey.value = '';
}

function onInput() {
  emit('update:modelValue', canonicalText());
  rememberSelection();
}

function reset() {
  emit('reset');
  nextTick(syncEditor);
}

watch(
  () => [props.modelValue, props.defaultValue],
  () => {
    if (!editor.value || document.activeElement === editor.value) return;
    syncEditor();
  },
);

onMounted(syncEditor);
</script>

<template>
  <div class="rounded-md border border-gray-200 bg-white">
    <div class="border-b border-gray-100 bg-gray-50/70 px-3 py-2">
      <div class="flex items-center justify-between gap-2">
        <span class="text-[11px] font-semibold text-gray-500">插入字段</span>
        <div class="flex items-center gap-2">
          <select
            v-model="selectedFieldKey"
            class="h-7 min-w-32 rounded-md border border-blue-200 bg-white px-2 text-[11px] font-semibold text-blue-700 outline-none focus:border-blue-400 focus:ring-2 focus:ring-blue-100"
            aria-label="选择要插入的字段"
            @change="insertSelectedField"
          >
            <option value="">选择字段</option>
            <option v-for="field in fields" :key="field.key" :value="field.key">{{ field.label }}</option>
          </select>
          <button type="button" class="inline-flex h-7 shrink-0 items-center rounded-md border border-gray-200 bg-white px-2 text-[11px] font-semibold text-gray-600 hover:border-blue-200 hover:bg-blue-50 hover:text-blue-700" title="恢复本条款默认内容" @click="reset">恢复默认</button>
        </div>
      </div>
    </div>
    <div
      ref="editor"
      class="contract-section-editor min-h-[132px] max-h-[300px] overflow-y-auto whitespace-pre-wrap px-3 py-3 text-sm leading-6 text-gray-800 outline-none focus:ring-2 focus:ring-inset focus:ring-blue-100 empty:before:text-gray-300 empty:before:content-[attr(data-placeholder)]"
      contenteditable="true"
      role="textbox"
      aria-multiline="true"
      :aria-label="ariaLabel || placeholder"
      :data-placeholder="placeholder"
      spellcheck="false"
      @input="onInput"
      @keyup="rememberSelection"
      @mouseup="rememberSelection"
      @blur="rememberSelection"
    />
  </div>
</template>

<style scoped>
:deep(.contract-field-chip) {
  display: inline-flex;
  align-items: center;
  min-height: 1.4em;
  margin: 0 2px;
  padding: 0 6px;
  border: 1px solid #bfdbfe;
  border-radius: 9999px;
  background: #eff6ff;
  color: #1d4ed8;
  font-size: 0.85em;
  font-weight: 600;
  line-height: 1.5;
  vertical-align: baseline;
  user-select: none;
}
</style>
