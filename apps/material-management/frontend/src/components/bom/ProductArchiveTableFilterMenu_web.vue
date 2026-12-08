<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from "vue";
import { X } from "@lucide/vue";

const props = defineProps({
  modelValue: { type: String, default: "" },
  options: { type: Array, default: () => [] },
  placeholder: { type: String, default: "全部" },
  searchPlaceholder: { type: String, default: "搜索选项" },
  searchable: { type: Boolean, default: false },
  menuWidthClass: { type: String, default: "w-[150px]" },
  alignRight: { type: Boolean, default: false },
  clearable: { type: Boolean, default: true },
  commitOnSelect: { type: Boolean, default: true },
  disabled: { type: Boolean, default: false },
  ariaLabel: { type: String, default: "表格筛选" },
});

const emit = defineEmits(["change", "update:modelValue"]);

const rootRef = ref(null);
const triggerRef = ref(null);
const searchInputRef = ref(null);
const open = ref(false);
const query = ref("");
const draftValue = ref("");
const activeIndex = ref(0);
const controlId = useId();
const menuId = `${controlId}-menu`;

const normalizedOptions = computed(() => props.options.map((option) => {
  if (option && typeof option === "object") {
    const value = String(option.value ?? "").trim();
    return { value, label: String(option.label ?? value).trim() || value };
  }
  const value = String(option ?? "").trim();
  return { value, label: value };
}).filter((option) => option.value));

const selectedValue = computed(() => String(props.modelValue || "").trim());
const hasValue = computed(() => Boolean(selectedValue.value));
const selectedLabel = computed(() => (
  normalizedOptions.value.find((option) => option.value === selectedValue.value)?.label
  || selectedValue.value
));
const triggerLabel = computed(() => selectedLabel.value || props.placeholder);
const filteredOptions = computed(() => {
  const keyword = query.value.trim().toLowerCase();
  if (!props.searchable || !keyword) return normalizedOptions.value;
  return normalizedOptions.value.filter((option) => (
    option.label.toLowerCase().includes(keyword)
    || option.value.toLowerCase().includes(keyword)
  ));
});

function emitValue(value) {
  emit("update:modelValue", value);
  emit("change", value);
}

function resetDraft() {
  draftValue.value = selectedValue.value;
}

async function openMenu() {
  if (props.disabled) return;
  resetDraft();
  query.value = "";
  activeIndex.value = 0;
  open.value = true;
  await nextTick();
  if (props.searchable) searchInputRef.value?.focus?.();
  else triggerRef.value?.focus?.();
}

async function closeMenu({ restoreFocus = false, apply = false } = {}) {
  if (!open.value) return;
  if (apply && draftValue.value !== selectedValue.value) emitValue(draftValue.value);
  else resetDraft();
  open.value = false;
  query.value = "";
  activeIndex.value = 0;
  if (restoreFocus) {
    await nextTick();
    triggerRef.value?.focus?.();
  }
}

function toggleMenu() {
  if (props.disabled) return;
  if (open.value) closeMenu({ apply: true });
  else openMenu();
}

function selectDraftValue(value) {
  draftValue.value = value;
  if (props.commitOnSelect) {
    emitValue(value);
    open.value = false;
    query.value = "";
    activeIndex.value = 0;
  }
}

function clearValue() {
  if (props.disabled) return;
  emitValue("");
  closeMenu({ restoreFocus: true });
}

function moveActiveIndex(offset) {
  const optionCount = filteredOptions.value.length;
  if (!optionCount) return;
  activeIndex.value = (activeIndex.value + offset + optionCount) % optionCount;
}

function activateCurrentOption() {
  const option = filteredOptions.value[activeIndex.value];
  if (option) selectDraftValue(option.value);
}

function handleDocumentPointerDown(event) {
  if (open.value && !rootRef.value?.contains(event.target)) {
    closeMenu({ apply: true });
  }
}

function handleDocumentFocusIn(event) {
  if (open.value && !rootRef.value?.contains(event.target)) {
    closeMenu({ apply: true });
  }
}

function handleDocumentKeydown(event) {
  if (!open.value) return;
  if (event.key === "Escape") {
    event.preventDefault();
    closeMenu({ restoreFocus: true });
    return;
  }
  if (event.key === "ArrowDown") {
    event.preventDefault();
    moveActiveIndex(1);
    return;
  }
  if (event.key === "ArrowUp") {
    event.preventDefault();
    moveActiveIndex(-1);
    return;
  }
  if (event.key === "Home") {
    event.preventDefault();
    activeIndex.value = 0;
    return;
  }
  if (event.key === "End") {
    event.preventDefault();
    activeIndex.value = Math.max(0, filteredOptions.value.length - 1);
    return;
  }
  if (event.key === "Enter" && filteredOptions.value.length) {
    event.preventDefault();
    activateCurrentOption();
  }
}

watch(query, () => {
  activeIndex.value = 0;
});

watch(filteredOptions, (options) => {
  if (activeIndex.value >= options.length) activeIndex.value = Math.max(0, options.length - 1);
});

watch(() => props.modelValue, () => {
  if (!open.value) resetDraft();
});

onMounted(() => {
  document.addEventListener("pointerdown", handleDocumentPointerDown, true);
  document.addEventListener("focusin", handleDocumentFocusIn, true);
  document.addEventListener("keydown", handleDocumentKeydown);
});

onBeforeUnmount(() => {
  document.removeEventListener("pointerdown", handleDocumentPointerDown, true);
  document.removeEventListener("focusin", handleDocumentFocusIn, true);
  document.removeEventListener("keydown", handleDocumentKeydown);
});
</script>

<template>
  <div ref="rootRef" class="product-archive-filter relative min-w-0">
    <button
      ref="triggerRef"
      type="button"
      class="product-archive-filter-trigger h-[30px] w-full px-2 text-xs"
      :class="{ 'is-active': hasValue, 'is-open': open, 'pr-7': clearable && hasValue }"
      :aria-expanded="open"
      aria-haspopup="dialog"
      :aria-controls="menuId"
      :aria-label="ariaLabel"
      :disabled="disabled"
      @click="toggleMenu"
    >
      <span class="product-archive-filter-value">{{ triggerLabel }}</span>
    </button>
    <button
      v-if="clearable && hasValue"
      type="button"
      class="product-archive-filter-clear absolute right-1.5 top-1/2 -translate-y-1/2"
      :title="`清除${ariaLabel}`"
      :aria-label="`清除${ariaLabel}`"
      @click.stop="clearValue"
    >
      <X class="h-3 w-3" />
    </button>

    <div
      v-if="open"
      :id="menuId"
      class="product-archive-filter-menu text-left"
      :class="[menuWidthClass, alignRight ? 'right-0' : 'left-0']"
      role="dialog"
      :aria-label="ariaLabel"
    >
      <div v-if="searchable" class="product-archive-filter-search-wrap">
        <input
          ref="searchInputRef"
          v-model.trim="query"
          type="search"
          class="product-archive-filter-search"
          :placeholder="searchPlaceholder"
          :aria-label="searchPlaceholder"
        />
      </div>

      <div class="max-h-56 overflow-y-auto" role="listbox" :aria-label="ariaLabel">
        <button
          v-for="(option, index) in filteredOptions"
          :key="option.value"
          type="button"
          class="product-archive-filter-option cursor-pointer"
          :class="{
            'is-selected': draftValue === option.value,
            'is-highlighted': activeIndex === index,
          }"
          role="option"
          :aria-selected="draftValue === option.value"
          @focus="activeIndex = index"
          @mouseenter="activeIndex = index"
          @click="selectDraftValue(option.value)"
        >
          <span class="min-w-0 flex-1 truncate">{{ option.label }}</span>
        </button>
        <div v-if="!filteredOptions.length" class="product-archive-filter-empty">
          无匹配选项
        </div>
      </div>
    </div>
  </div>
</template>

<style>
.product-archive-filter-trigger {
  display: inline-flex;
  min-width: 0;
  align-items: center;
  justify-content: center;
  overflow: hidden;
  appearance: none;
  border: 1px solid #d8e2ee;
  border-radius: 8px;
  background: linear-gradient(180deg, rgb(255 255 255 / 98%) 0%, rgb(248 250 252 / 98%) 100%);
  color: #475569;
  box-shadow: inset 0 1px 0 rgb(255 255 255 / 90%), 0 1px 2px rgb(15 23 42 / 4%);
  font-weight: 700;
  line-height: 1;
  text-align: center;
  transition: border-color 160ms ease, background-color 160ms ease, color 160ms ease, box-shadow 160ms ease;
}

.product-archive-filter-trigger:hover:not(:disabled) {
  border-color: #93c5fd;
  background: #ffffff;
  color: #1e40af;
  box-shadow: 0 0 0 2px rgb(147 197 253 / 16%), 0 4px 12px rgb(15 23 42 / 8%);
}

.product-archive-filter-trigger:disabled {
  cursor: not-allowed;
  border-color: #e2e8f0;
  background: #f8fafc;
  color: #cbd5e1;
  box-shadow: none;
}

.product-archive-filter-trigger:focus,
.product-archive-filter-trigger.is-open {
  border-color: #3b82f6;
  background: #ffffff;
  color: #1d4ed8;
  box-shadow: 0 0 0 2px rgb(59 130 246 / 18%), 0 6px 16px rgb(37 99 235 / 10%);
}

.product-archive-filter-trigger.is-active {
  border-color: #60a5fa;
  background: linear-gradient(180deg, #eff6ff 0%, #dbeafe 100%);
  color: #1d4ed8;
}

.product-archive-filter-value {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.product-archive-filter-clear {
  display: inline-flex;
  width: 18px;
  height: 18px;
  align-items: center;
  justify-content: center;
  border-radius: 4px;
  color: #60a5fa;
}

.product-archive-filter-clear:hover {
  background-color: #dbeafe;
  color: #1d4ed8;
}

.product-archive-filter-menu {
  position: absolute;
  top: calc(100% + 5px);
  z-index: 90;
  max-width: calc(100vw - 32px);
  max-height: 252px;
  overflow-y: auto;
  border: 1px solid rgb(203 213 225 / 95%);
  border-radius: 10px;
  background: rgb(255 255 255 / 98%);
  padding: 6px;
  box-shadow: 0 16px 34px rgb(15 23 42 / 16%), 0 3px 10px rgb(37 99 235 / 8%);
  backdrop-filter: blur(8px);
}

.product-archive-filter-search-wrap {
  position: sticky;
  top: 0;
  z-index: 1;
  margin: -1px -1px 4px;
  background: rgb(255 255 255 / 98%);
  padding: 1px 1px 4px;
}

.product-archive-filter-search {
  width: 100%;
  height: 30px;
  border: 1px solid #cbd5e1;
  border-radius: 8px;
  background-color: #ffffff;
  padding: 0 8px;
  color: #334155;
  font-size: 12px;
  font-weight: 600;
  outline: none;
}

.product-archive-filter-search:focus {
  border-color: #60a5fa;
  box-shadow: 0 0 0 2px rgb(96 165 250 / 14%);
}

.product-archive-filter-option {
  display: flex;
  width: 100%;
  min-width: 0;
  align-items: center;
  justify-content: center;
  border-radius: 7px;
  padding: 7px 9px;
  color: #475569;
  font-size: 12px;
  font-weight: 600;
  line-height: 1.15;
  transition: background-color 140ms ease, color 140ms ease;
}

.product-archive-filter-option:hover {
  background-color: #eff6ff;
  color: #1d4ed8;
}

.product-archive-filter-option.is-selected {
  background-color: #2563eb;
  color: #ffffff;
  box-shadow: 0 4px 10px rgb(37 99 235 / 22%);
}

.product-archive-filter-option.is-highlighted:not(.is-selected) {
  background-color: #eff6ff;
  color: #1d4ed8;
  box-shadow: inset 0 0 0 1px #bfdbfe;
}

.product-archive-filter-empty {
  padding: 10px 4px 8px;
  text-align: center;
  color: #94a3b8;
  font-size: 12px;
  font-weight: 600;
}
</style>
