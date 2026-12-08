<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from "vue";
import { Check, X } from "@lucide/vue";

const props = defineProps({
  modelValue: { type: [String, Array], default: "" },
  options: { type: Array, default: () => [] },
  placeholder: { type: String, default: "全部" },
  searchPlaceholder: { type: String, default: "搜索选项" },
  searchable: { type: Boolean, default: false },
  multiple: { type: Boolean, default: false },
  buttonTrigger: { type: Boolean, default: false },
  menuWidthClass: { type: String, default: "w-[220px]" },
  alignRight: { type: Boolean, default: false },
  clearable: { type: Boolean, default: true },
  commitOnSelect: { type: Boolean, default: false },
  hideScrollbar: { type: Boolean, default: false },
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
const draftValues = ref([]);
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

const selectedValues = computed(() => (
  props.multiple
    ? [...new Set((Array.isArray(props.modelValue) ? props.modelValue : [])
      .map((value) => String(value || "").trim()).filter(Boolean))]
    : []
));
const selectedValue = computed(() => {
  if (props.multiple) return "";
  const rawValue = Array.isArray(props.modelValue) ? props.modelValue[0] : props.modelValue;
  return String(rawValue || "").trim();
});
const hasValue = computed(() => (props.multiple ? selectedValues.value.length > 0 : Boolean(selectedValue.value)));
const allDraftSelected = computed(() => (
  props.multiple
  && normalizedOptions.value.length > 0
  && normalizedOptions.value.every((option) => draftValues.value.includes(option.value))
));
const allSelected = computed(() => (
  props.multiple
  && normalizedOptions.value.length > 0
  && normalizedOptions.value.every((option) => selectedValues.value.includes(option.value))
));
const usesButtonTrigger = computed(() => props.multiple || props.buttonTrigger);
const selectedLabel = computed(() => (
  normalizedOptions.value.find((option) => option.value === selectedValue.value)?.label
  || selectedValue.value
));
const singleInputValue = computed(() => (open.value ? query.value : selectedLabel.value));
const singleInputPlaceholder = computed(() => (open.value ? props.searchPlaceholder : props.placeholder));
const triggerLabel = computed(() => {
  if (!selectedValues.value.length) return props.placeholder;
  if (allSelected.value) return "全部";
  if (selectedValues.value.length === 1) {
    return normalizedOptions.value.find((option) => option.value === selectedValues.value[0])?.label
      || selectedValues.value[0];
  }
  return `已选 ${selectedValues.value.length} 项`;
});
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
  draftValues.value = [...selectedValues.value];
}

function sameValues(left, right) {
  if (left.length !== right.length) return false;
  const rightValues = new Set(right);
  return left.every((value) => rightValues.has(value));
}

function commitDraft() {
  if (props.multiple) {
    if (!sameValues(draftValues.value, selectedValues.value)) emitValue([...draftValues.value]);
    return;
  }
  if (draftValue.value !== selectedValue.value) emitValue(draftValue.value);
}

async function openMenu() {
  if (props.disabled || open.value) return;
  resetDraft();
  query.value = "";
  activeIndex.value = 0;
  open.value = true;
  await nextTick();
  if (props.multiple && props.searchable) searchInputRef.value?.focus?.();
}

async function closeMenu({ restoreFocus = false, apply = false } = {}) {
  if (!open.value) return;
  if (apply) commitDraft();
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
  query.value = normalizedOptions.value.find((option) => option.value === value)?.label || value;
  if (props.commitOnSelect) {
    emitValue(value);
    closeMenu();
  }
}

function toggleDraftValue(value) {
  const next = new Set(draftValues.value);
  if (next.has(value)) next.delete(value);
  else next.add(value);
  draftValues.value = normalizedOptions.value
    .map((option) => option.value)
    .filter((optionValue) => next.has(optionValue));
  if (props.commitOnSelect) emitValue([...draftValues.value]);
}

function toggleAllDraftValues() {
  draftValues.value = allDraftSelected.value
    ? []
    : normalizedOptions.value.map((option) => option.value);
  if (props.commitOnSelect) emitValue([...draftValues.value]);
}

function moveActiveIndex(offset) {
  const optionCount = filteredOptions.value.length + (props.multiple ? 1 : 0);
  if (!optionCount) return;
  activeIndex.value = (activeIndex.value + offset + optionCount) % optionCount;
}

function activateCurrentOption() {
  if (props.multiple && activeIndex.value === 0) {
    toggleAllDraftValues();
    return;
  }
  const option = filteredOptions.value[activeIndex.value - (props.multiple ? 1 : 0)];
  if (!option) return;
  if (props.multiple) toggleDraftValue(option.value);
  else selectDraftValue(option.value);
}

function clearValue() {
  if (props.disabled) return;
  emitValue(props.multiple ? [] : "");
  closeMenu({ restoreFocus: props.multiple });
}

function handleSingleInput(event) {
  if (props.disabled) return;
  query.value = event.target.value;
  if (!open.value) openMenu();
}

function handleDocumentPointerDown(event) {
  if (open.value && !rootRef.value?.contains(event.target)) closeMenu({ apply: true });
}

function handleDocumentFocusIn(event) {
  if (open.value && !rootRef.value?.contains(event.target)) closeMenu({ apply: true });
}

function handleDocumentKeydown(event) {
  if (!open.value) return;
  if (event.key === "Escape") {
    event.preventDefault();
    closeMenu({ restoreFocus: props.multiple });
    return;
  }
  if (event.target?.closest?.(".help-table-filter-menu button")) return;
  if (event.key === "ArrowDown") {
    event.preventDefault();
    moveActiveIndex(1);
  } else if (event.key === "ArrowUp") {
    event.preventDefault();
    moveActiveIndex(-1);
  } else if (event.key === "Home") {
    event.preventDefault();
    activeIndex.value = 0;
  } else if (event.key === "End") {
    event.preventDefault();
    activeIndex.value = Math.max(0, filteredOptions.value.length + (props.multiple ? 1 : 0) - 1);
  } else if (event.key === "Enter" && filteredOptions.value.length + (props.multiple ? 1 : 0)) {
    event.preventDefault();
    activateCurrentOption();
  }
}

watch(query, () => {
  activeIndex.value = 0;
});
watch(filteredOptions, (options) => {
  const optionCount = options.length + (props.multiple ? 1 : 0);
  if (activeIndex.value >= optionCount) activeIndex.value = Math.max(0, optionCount - 1);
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
  <div ref="rootRef" class="help-table-filter relative min-w-0">
    <div v-if="!usesButtonTrigger" class="relative">
      <input
        ref="triggerRef"
        type="search"
        class="help-table-filter-trigger help-table-filter-single-input h-[30px] w-full px-2 text-xs"
        :class="{ 'is-active': hasValue, 'is-open': open, 'pr-7': clearable && hasValue }"
        :value="singleInputValue"
        :placeholder="singleInputPlaceholder"
        role="combobox"
        aria-autocomplete="list"
        :aria-expanded="open"
        aria-haspopup="listbox"
        :aria-controls="menuId"
        :aria-label="ariaLabel"
        :disabled="disabled"
        autocomplete="off"
        @focus="openMenu"
        @input="handleSingleInput"
      />
      <button v-if="clearable && hasValue" type="button" class="help-table-filter-clear absolute right-1.5 top-1/2 -translate-y-1/2" :title="`清除${ariaLabel}`" :aria-label="`清除${ariaLabel}`" @click.stop="clearValue"><X class="h-3 w-3" /></button>
    </div>
    <button
      v-else
      ref="triggerRef"
      type="button"
      class="help-table-filter-trigger h-[30px] w-full px-2 text-xs"
      :class="{ 'is-active': hasValue, 'is-open': open, 'pr-7': clearable && hasValue }"
      :aria-expanded="open"
      :aria-haspopup="multiple ? 'dialog' : 'listbox'"
      :aria-controls="menuId"
      :aria-label="ariaLabel"
      :disabled="disabled"
      @click="toggleMenu"
    >
      <span class="help-table-filter-value">{{ multiple ? triggerLabel : (selectedLabel || placeholder) }}</span>
    </button>
    <button v-if="usesButtonTrigger && clearable && hasValue" type="button" class="help-table-filter-clear absolute right-1.5 top-1/2 -translate-y-1/2" :title="`清除${ariaLabel}`" :aria-label="`清除${ariaLabel}`" @click.stop="clearValue"><X class="h-3 w-3" /></button>

    <div v-if="open" :id="menuId" class="help-table-filter-menu text-left" :class="[menuWidthClass, alignRight ? 'right-0' : 'left-0', { 'help-table-filter-menu--no-scrollbar': hideScrollbar }]" :role="multiple ? 'dialog' : undefined" :aria-label="ariaLabel">
      <div v-if="multiple && searchable" class="help-table-filter-search-wrap">
        <input ref="searchInputRef" v-model.trim="query" type="search" class="help-table-filter-search" :placeholder="searchPlaceholder" :aria-label="searchPlaceholder" />
      </div>
      <div class="max-h-56 overflow-y-auto" role="listbox" :aria-label="ariaLabel" :aria-multiselectable="multiple ? 'true' : undefined">
        <template v-if="multiple">
          <button type="button" class="help-table-filter-option help-table-filter-all-option cursor-pointer" :class="{ 'is-selected': allDraftSelected, 'is-highlighted': activeIndex === 0 }" role="option" :aria-selected="allDraftSelected" @focus="activeIndex = 0" @mouseenter="activeIndex = 0" @click="toggleAllDraftValues">
            <span class="min-w-0 flex-1 truncate">全部</span>
          </button>
          <button v-for="(option, index) in filteredOptions" :key="option.value" type="button" class="help-table-filter-option help-table-filter-option--checkable cursor-pointer" :class="{ 'is-selected': draftValues.includes(option.value), 'is-highlighted': activeIndex === index + 1 }" role="option" :aria-selected="draftValues.includes(option.value)" @focus="activeIndex = index + 1" @mouseenter="activeIndex = index + 1" @click="toggleDraftValue(option.value)">
            <span class="help-table-filter-checkbox" :class="{ 'is-checked': draftValues.includes(option.value) }" aria-hidden="true"><Check class="h-3 w-3" /></span>
            <span class="min-w-0 truncate text-center">{{ option.label }}</span>
            <span class="help-table-filter-checkbox-spacer" aria-hidden="true"></span>
          </button>
        </template>
        <template v-else>
          <template v-if="buttonTrigger">
            <button v-for="(option, index) in filteredOptions" :key="option.value" type="button" class="help-table-filter-option help-table-filter-option--checkable cursor-pointer" :class="{ 'is-selected': draftValue === option.value, 'is-highlighted': activeIndex === index }" role="option" :aria-selected="draftValue === option.value" @focus="activeIndex = index" @mouseenter="activeIndex = index" @click="selectDraftValue(option.value)">
              <span class="help-table-filter-checkbox" :class="{ 'is-checked': draftValue === option.value }" aria-hidden="true"><Check class="h-3 w-3" /></span>
              <span class="min-w-0 truncate text-center">{{ option.label }}</span>
              <span class="help-table-filter-checkbox-spacer" aria-hidden="true"></span>
            </button>
          </template>
          <template v-else>
            <button v-for="(option, index) in filteredOptions" :key="option.value" type="button" class="help-table-filter-option cursor-pointer" :class="{ 'is-selected': draftValue === option.value, 'is-highlighted': activeIndex === index }" role="option" :aria-selected="draftValue === option.value" @focus="activeIndex = index" @mouseenter="activeIndex = index" @click="selectDraftValue(option.value)">
              <span class="min-w-0 flex-1 truncate">{{ option.label }}</span>
            </button>
          </template>
        </template>
        <div v-if="!filteredOptions.length" class="help-table-filter-empty">无匹配选项</div>
      </div>
    </div>
  </div>
</template>
