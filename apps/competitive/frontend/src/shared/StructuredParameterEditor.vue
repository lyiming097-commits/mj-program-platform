<script setup>
import { computed, nextTick, ref, shallowRef, watch } from "vue";
import { ArrowDown, ArrowUp, Plus, Trash2 } from "lucide-vue-next";

import {
  parameterItems,
  parameterItemText,
} from "@/features/competitorParameters";
import ParameterTextEditor from "./ParameterTextEditor.vue";

const props = defineProps({
  modelValue: { type: [String, Array], default: "" },
  sourceValue: { type: String, default: "" },
  sourceLabel: { type: String, default: "" },
  rows: { type: Number, default: 7 },
});
const emit = defineEmits(["update:modelValue"]);

const mode = shallowRef("items");
const itemRows = ref([]);
const sourceDraft = ref(props.sourceValue);
let rowSequence = 0;

function createRow(text = "") {
  rowSequence += 1;
  return { id: `parameter-row-${rowSequence}`, text };
}

function sourceItems() {
  if (Array.isArray(props.modelValue)) {
    return props.modelValue.map((item) => (
      typeof item === "string" ? item : parameterItemText(item)
    ));
  }
  return parameterItems(props.modelValue);
}

function rowsMatch(items) {
  return itemRows.value.length === items.length
    && itemRows.value.every((row, index) => row.text === items[index]);
}

function resetRows() {
  const items = sourceItems();
  if (rowsMatch(items)) return;
  itemRows.value = (items.length ? items : [""]).map(createRow);
}

function selectMode(value) {
  if (value === "source" && !props.sourceValue) return;
  mode.value = value;
  if (value === "items") resetRows();
}

function updateSource(value) {
  sourceDraft.value = value;
  emit("update:modelValue", value);
}

function commitItems() {
  emit("update:modelValue", itemRows.value.map((row) => row.text));
}

function updateItem(index, value) {
  itemRows.value[index].text = String(value || "").replace(/[\r\n]+/g, " ");
  commitItems();
}

async function insertItem(index = itemRows.value.length) {
  if (itemRows.value.length >= 100) return;
  const row = createRow();
  itemRows.value.splice(index, 0, row);
  commitItems();
  await nextTick();
  document.getElementById(row.id)?.focus();
}

function removeItem(index) {
  if (itemRows.value.length === 1) itemRows.value = [createRow()];
  else itemRows.value.splice(index, 1);
  commitItems();
}

function moveItem(index, offset) {
  const target = index + offset;
  if (target < 0 || target >= itemRows.value.length) return;
  const [row] = itemRows.value.splice(index, 1);
  itemRows.value.splice(target, 0, row);
  commitItems();
  nextTick(() => document.getElementById(row.id)?.focus());
}

function handleItemKeydown(event, index) {
  if (event.key !== "Enter" || event.shiftKey || event.isComposing) return;
  event.preventDefault();
  insertItem(index + 1);
}

const itemCount = computed(() => itemRows.value.filter((row) => row.text.trim()).length);

watch(
  () => props.modelValue,
  () => {
    if (mode.value === "items") resetRows();
  },
  { immediate: true, deep: true },
);
watch(
  () => props.sourceValue,
  (value) => { sourceDraft.value = value; },
);
</script>

<template>
  <div class="structured-parameter-editor">
    <div class="parameter-toolbar">
      <div class="mode-switch" role="group" aria-label="参数编辑方式">
        <button
          type="button"
          :class="{ active: mode === 'items' }"
          data-testid="formal-parameter-mode-items"
          @click="selectMode('items')"
        >分割后编辑</button>
        <button
          type="button"
          :class="{ active: mode === 'source' }"
          :disabled="!sourceValue"
          :title="sourceValue ? '查看采集时保存的参数原文' : '暂无关联采集原文'"
          data-testid="formal-parameter-mode-source"
          @click="selectMode('source')"
        >原始文本</button>
      </div>
      <span>{{ mode === "items" ? `${itemCount} 项参数` : (sourceLabel || "采集参数原文") }}</span>
    </div>

    <template v-if="mode === 'items'">
      <div class="parameter-item-list" data-testid="formal-parameter-items">
        <div v-for="(row, index) in itemRows" :key="row.id" class="parameter-item-row">
          <label :for="row.id" class="parameter-number">{{ index + 1 }}</label>
          <textarea
            :id="row.id"
            :value="row.text"
            class="control parameter-item-input"
            rows="2"
            maxlength="2000"
            :aria-label="`第 ${index + 1} 条竞品参数`"
            placeholder="输入一条参数"
            @input="updateItem(index, $event.target.value)"
            @keydown="handleItemKeydown($event, index)"
          />
          <div class="parameter-row-actions">
            <button type="button" :disabled="index === 0" :title="`上移第 ${index + 1} 条参数`" :aria-label="`上移第 ${index + 1} 条参数`" @click="moveItem(index, -1)"><ArrowUp :size="15" /></button>
            <button type="button" :disabled="index === itemRows.length - 1" :title="`下移第 ${index + 1} 条参数`" :aria-label="`下移第 ${index + 1} 条参数`" @click="moveItem(index, 1)"><ArrowDown :size="15" /></button>
            <button type="button" class="remove" :title="`删除第 ${index + 1} 条参数`" :aria-label="`删除第 ${index + 1} 条参数`" @click="removeItem(index)"><Trash2 :size="15" /></button>
          </div>
        </div>
      </div>
      <button
        type="button"
        class="add-parameter"
        data-testid="formal-parameter-add"
        :disabled="itemRows.length >= 100"
        @click="insertItem()"
      ><Plus :size="15" />增加一条</button>
      <p class="parameter-note">这里每个输入框就是一条最终参数；按 Enter 可在下方新增一条。自动解析只按换行、数字前缀和“参数 N：”编号拆分，不会按“/”拆分。</p>
    </template>

    <ParameterTextEditor
      v-else
      :model-value="sourceDraft"
      :rows="rows"
      @update:model-value="updateSource"
    />
  </div>
</template>

<style scoped>
.structured-parameter-editor{display:grid;gap:10px}.parameter-toolbar{display:flex;min-height:34px;align-items:center;justify-content:space-between;gap:10px}.parameter-toolbar>span{color:#71839a;font-size:10px}.mode-switch{display:inline-grid;grid-template-columns:1fr 1fr;border:1px solid #d9e1ea;border-radius:7px;background:#f1f5f9;padding:2px}.mode-switch button{min-width:92px;height:28px;border:0;border-radius:5px;background:transparent;padding:0 10px;color:#64748b;font-size:10px;font-weight:700}.mode-switch button.active{background:#fff;color:#1d4ed8;box-shadow:0 1px 2px rgba(15,23,42,.12)}.mode-switch button:disabled{cursor:not-allowed;opacity:.45}.parameter-item-list{display:grid;gap:7px}.parameter-item-row{display:grid;grid-template-columns:26px minmax(0,1fr) 32px;align-items:start;gap:8px;border:1px solid #e4eaf1;border-radius:7px;background:#f8fafc;padding:8px}.parameter-number{display:grid;width:24px;height:24px;place-items:center;border-radius:50%;background:#e3edf9;color:#245a9e;font-size:10px;font-weight:800}.parameter-item-input{min-height:52px!important;background:#fff!important;padding:7px 9px!important;font-size:11px!important;line-height:1.55!important}.parameter-row-actions{display:grid;gap:3px}.parameter-row-actions button{display:grid;width:30px;height:28px;place-items:center;border:0;border-radius:5px;background:transparent;color:#64748b}.parameter-row-actions button:hover:not(:disabled){background:#e8eef6;color:#1d4ed8}.parameter-row-actions button.remove:hover{background:#fff1f2;color:#dc2626}.parameter-row-actions button:disabled{cursor:not-allowed;opacity:.3}.add-parameter{display:inline-flex;width:max-content;min-height:34px;align-items:center;gap:6px;border:1px solid #bfdbfe;border-radius:6px;background:#fff;padding:0 11px;color:#1d4ed8;font-size:10px;font-weight:700}.add-parameter:hover:not(:disabled){background:#eff6ff}.add-parameter:disabled{cursor:not-allowed;opacity:.5}.parameter-note{margin:0;color:#71839a;font-size:10px;line-height:1.55}
@media(max-width:767px){.parameter-toolbar{align-items:flex-start;flex-direction:column}.mode-switch{width:100%}.mode-switch button{min-width:0;height:40px}.parameter-toolbar>span{align-self:flex-end}.parameter-item-row{grid-template-columns:24px minmax(0,1fr);gap:7px;padding:7px}.parameter-row-actions{display:flex;grid-column:2;justify-content:flex-end}.parameter-row-actions button{width:40px;height:40px}.parameter-item-input{font-size:13px!important}.add-parameter{width:100%;min-height:40px;justify-content:center;font-size:12px}.parameter-note{font-size:11px}}
</style>
