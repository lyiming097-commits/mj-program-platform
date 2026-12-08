<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from "vue";
import { Check, LoaderCircle, X } from "@lucide/vue";

const props = defineProps({
  modelValue: { type: String, default: "" },
  options: { type: Array, default: () => [] },
  placeholder: { type: String, default: "" },
  searchPlaceholder: { type: String, default: "搜索选项" },
  searchable: { type: Boolean, default: false },
  buttonTrigger: { type: Boolean, default: false },
  menuWidthClass: { type: String, default: "w-[220px]" },
  alignRight: { type: Boolean, default: false },
  clearable: { type: Boolean, default: true },
  disabled: { type: Boolean, default: false },
  remoteSearch: { type: Boolean, default: false },
  loading: { type: Boolean, default: false },
  errorText: { type: String, default: "" },
  emptyText: { type: String, default: "无匹配选项" },
  selectedOption: { type: Object, default: null },
  ariaLabel: { type: String, default: "表格筛选" },
});

const emit = defineEmits(["change", "search", "update:modelValue"]);
const rootRef = ref(null);
const triggerRef = ref(null);
const open = ref(false);
const query = ref("");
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
const selectedOption = computed(() => {
  if (!props.selectedOption || typeof props.selectedOption !== "object") return null;
  const value = String(props.selectedOption.value ?? "").trim();
  const label = String(props.selectedOption.label ?? value).trim();
  return value && label ? { value, label } : null;
});
const selectedLabel = computed(() => (
  normalizedOptions.value.find((option) => option.value === selectedValue.value)?.label
  || (selectedOption.value?.value === selectedValue.value ? selectedOption.value.label : "")
  || selectedValue.value
));
const hasValue = computed(() => Boolean(selectedValue.value));
const filteredOptions = computed(() => {
  const keyword = query.value.trim().toLowerCase();
  if (props.remoteSearch || !props.searchable || !keyword) return normalizedOptions.value;
  return normalizedOptions.value.filter((option) => (
    option.label.toLowerCase().includes(keyword)
    || option.value.toLowerCase().includes(keyword)
  ));
});
const singleInputValue = computed(() => (open.value ? query.value : selectedLabel.value));

function emitValue(value) {
  emit("update:modelValue", value);
  emit("change", value);
}

async function openMenu(options = {}) {
  if (props.disabled || open.value) return;
  const initialQuery = typeof options?.initialQuery === "string" ? options.initialQuery : "";
  query.value = initialQuery;
  activeIndex.value = Math.max(0, normalizedOptions.value.findIndex((option) => option.value === selectedValue.value));
  open.value = true;
  if (props.remoteSearch) emit("search", initialQuery, { immediate: options?.immediate !== false });
  await nextTick();
}

async function closeMenu({ restoreFocus = false } = {}) {
  if (!open.value) return;
  open.value = false;
  query.value = "";
  activeIndex.value = 0;
  if (restoreFocus) {
    await nextTick();
    triggerRef.value?.focus?.();
  }
}

function toggleMenu() {
  if (open.value) closeMenu();
  else openMenu();
}

function selectValue(value) {
  emitValue(value);
  closeMenu({ restoreFocus: true });
}

function clearValue() {
  if (props.disabled) return;
  emitValue("");
  closeMenu({ restoreFocus: true });
}

function handleSingleInput(event) {
  if (props.disabled) return;
  const nextQuery = event.target.value;
  if (!open.value) {
    openMenu({ initialQuery: nextQuery, immediate: false });
    return;
  }
  query.value = nextQuery;
  if (props.remoteSearch) emit("search", query.value);
}

function moveActiveIndex(offset) {
  if (props.loading || props.errorText) return;
  if (!filteredOptions.value.length) return;
  activeIndex.value = (activeIndex.value + offset + filteredOptions.value.length) % filteredOptions.value.length;
}

function handleDocumentPointerDown(event) {
  if (open.value && !rootRef.value?.contains(event.target)) closeMenu();
}

function handleDocumentFocusIn(event) {
  if (open.value && !rootRef.value?.contains(event.target)) closeMenu();
}

function handleDocumentKeydown(event) {
  if (!open.value) return;
  if (event.key === "Escape") {
    event.preventDefault();
    closeMenu({ restoreFocus: true });
    return;
  }
  if (event.target?.closest?.(".reward-table-filter-menu button")) return;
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
    activeIndex.value = Math.max(0, filteredOptions.value.length - 1);
  } else if (event.key === "Enter" && !props.loading && !props.errorText && filteredOptions.value.length) {
    event.preventDefault();
    selectValue(filteredOptions.value[activeIndex.value].value);
  }
}

watch(query, () => {
  activeIndex.value = 0;
});
watch(filteredOptions, (options) => {
  if (activeIndex.value >= options.length) activeIndex.value = Math.max(0, options.length - 1);
});
watch(() => props.modelValue, () => {
  if (open.value && props.remoteSearch) closeMenu();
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
  <div ref="rootRef" class="reward-table-filter relative min-w-0">
    <div v-if="!buttonTrigger" class="relative">
      <input
        ref="triggerRef"
        type="search"
        class="reward-table-filter-trigger reward-table-filter-single-input h-[30px] w-full px-2 text-xs"
        :class="{ 'is-active': hasValue, 'is-open': open, 'pr-7': clearable && hasValue }"
        :value="singleInputValue"
        :placeholder="open ? searchPlaceholder : placeholder"
        role="combobox"
        aria-autocomplete="list"
        :aria-expanded="open"
        aria-haspopup="listbox"
        :aria-controls="menuId"
        :aria-label="ariaLabel"
        :aria-busy="loading ? 'true' : undefined"
        :disabled="disabled"
        :maxlength="remoteSearch ? 100 : undefined"
        autocomplete="off"
        @focus="openMenu"
        @input="handleSingleInput"
      />
      <button v-if="clearable && hasValue" type="button" class="reward-table-filter-clear absolute right-1.5 top-1/2 -translate-y-1/2" :title="`清除${ariaLabel}`" :aria-label="`清除${ariaLabel}`" @click.stop="clearValue"><X class="h-3 w-3" /></button>
    </div>
    <button
      v-else
      ref="triggerRef"
      type="button"
      class="reward-table-filter-trigger h-[30px] w-full px-2 text-xs"
      :class="{ 'is-active': hasValue, 'is-open': open, 'pr-7': clearable && hasValue }"
      :aria-expanded="open"
      aria-haspopup="listbox"
      :aria-controls="menuId"
      :aria-label="ariaLabel"
      :disabled="disabled"
      @click="toggleMenu"
    >
      <span class="reward-table-filter-value">{{ selectedLabel || placeholder }}</span>
    </button>
    <button v-if="buttonTrigger && clearable && hasValue" type="button" class="reward-table-filter-clear absolute right-1.5 top-1/2 -translate-y-1/2" :title="`清除${ariaLabel}`" :aria-label="`清除${ariaLabel}`" @click.stop="clearValue"><X class="h-3 w-3" /></button>

    <div v-if="open" :id="menuId" class="reward-table-filter-menu text-left" :class="[menuWidthClass, alignRight ? 'right-0' : 'left-0']">
      <div class="max-h-56 overflow-y-auto" role="listbox" :aria-label="ariaLabel" :aria-busy="loading ? 'true' : undefined">
        <div v-if="loading" class="reward-table-filter-empty" role="status"><span class="inline-flex items-center gap-1.5"><LoaderCircle class="h-3.5 w-3.5 animate-spin text-blue-600" aria-hidden="true" />正在搜索...</span></div>
        <div v-else-if="errorText" class="reward-table-filter-empty text-red-600" role="alert">{{ errorText }}</div>
        <button
          v-for="(option, index) in loading || errorText ? [] : filteredOptions"
          :key="option.value"
          type="button"
          class="reward-table-filter-option reward-table-filter-option--checkable cursor-pointer"
          :class="{ 'is-selected': selectedValue === option.value, 'is-highlighted': activeIndex === index }"
          role="option"
          :aria-selected="selectedValue === option.value"
          @focus="activeIndex = index"
          @mouseenter="activeIndex = index"
          @click="selectValue(option.value)"
        >
          <span class="reward-table-filter-checkbox" :class="{ 'is-checked': selectedValue === option.value }" aria-hidden="true"><Check class="h-3 w-3" /></span>
          <span class="min-w-0 truncate text-center">{{ option.label }}</span>
          <span class="reward-table-filter-checkbox-spacer" aria-hidden="true" />
        </button>
        <div v-if="!loading && !errorText && !filteredOptions.length" class="reward-table-filter-empty">{{ emptyText }}</div>
      </div>
    </div>
  </div>
</template>
