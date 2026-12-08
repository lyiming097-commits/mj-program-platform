<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from "vue";
import { Check, LoaderCircle, X } from "@lucide/vue";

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
const searchInputRef = ref(null);
const menuRef = ref(null);
const menuStyle = ref({});
let positionFrame = 0;
const open = ref(false);
const query = ref("");
const draftValue = ref("");
const draftValues = ref([]);
const activeIndex = ref(0);
const controlId = useId();
const menuId = `${controlId}-menu`;
const listId = `${controlId}-list`;
const optionId = (index) => `${controlId}-option-${index}`;
const activeOptionId = computed(() => optionId(activeIndex.value));

// Desktop multi-select follows the template's viewport-bound floating menu.
function updateMenuPosition() {
  if (!props.multiple || !open.value || !triggerRef.value || !menuRef.value) return;
  const anchor = triggerRef.value.getBoundingClientRect();
  const viewport = window.visualViewport;
  const leftEdge = (viewport?.offsetLeft || 0) + 8;
  const topEdge = (viewport?.offsetTop || 0) + 8;
  const rightEdge = leftEdge + (viewport?.width || window.innerWidth) - 16;
  const bottomEdge = topEdge + (viewport?.height || window.innerHeight) - 16;
  const width = Math.min(menuRef.value.offsetWidth, rightEdge - leftEdge);
  const below = Math.max(0, bottomEdge - anchor.bottom - 5);
  const above = Math.max(0, anchor.top - topEdge - 5);
  const upwards = below < 280 && above > below;
  menuStyle.value = {
    position: "fixed",
    left: `${Math.max(leftEdge, Math.min(props.alignRight ? anchor.right - width : anchor.left, rightEdge - width))}px`,
    right: "auto",
    top: upwards ? "auto" : `${Math.max(topEdge, anchor.bottom + 5)}px`,
    bottom: upwards ? `${window.innerHeight - anchor.top + 5}px` : "auto",
    maxWidth: `${rightEdge - leftEdge}px`,
    maxHeight: `${Math.min(360, upwards ? above : below)}px`,
  };
}

function schedulePosition(event) {
  if (!props.multiple || !open.value) return;
  if (event?.target instanceof Node && menuRef.value?.contains(event.target)) return;
  cancelAnimationFrame(positionFrame);
  positionFrame = requestAnimationFrame(updateMenuPosition);
}

function containsTarget(target) {
  return target instanceof Node && (rootRef.value?.contains(target) || menuRef.value?.contains(target));
}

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
const selectedOption = computed(() => {
  if (!props.selectedOption || typeof props.selectedOption !== "object") return null;
  const value = String(props.selectedOption.value ?? "").trim();
  const label = String(props.selectedOption.label ?? value).trim();
  return value && label ? { value, label } : null;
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
  || (selectedOption.value?.value === selectedValue.value ? selectedOption.value.label : "")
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
  if (props.remoteSearch || !props.searchable || !keyword) return normalizedOptions.value;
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

async function openMenu(options = {}) {
  if (props.disabled || open.value) return;
  const initialQuery = typeof options?.initialQuery === "string" ? options.initialQuery : "";
  resetDraft();
  query.value = initialQuery;
  activeIndex.value = 0;
  open.value = true;
  if (props.remoteSearch) emit("search", initialQuery, { immediate: options?.immediate !== false });
  await nextTick();
  updateMenuPosition();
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
  if (props.disabled || props.loading || props.errorText) return;
  const next = new Set(draftValues.value);
  if (next.has(value)) next.delete(value);
  else next.add(value);
  draftValues.value = normalizedOptions.value
    .map((option) => option.value)
    .filter((optionValue) => next.has(optionValue));
  if (props.commitOnSelect) emitValue([...draftValues.value]);
}

function toggleAllDraftValues() {
  if (props.disabled || props.loading || props.errorText) return;
  draftValues.value = allDraftSelected.value
    ? []
    : normalizedOptions.value.map((option) => option.value);
  if (props.commitOnSelect) emitValue([...draftValues.value]);
}

function moveActiveIndex(offset) {
  if (props.loading || props.errorText) return;
  const optionCount = filteredOptions.value.length + (props.multiple ? 1 : 0);
  if (!optionCount) return;
  activeIndex.value = (activeIndex.value + offset + optionCount) % optionCount;
}

function activateCurrentOption() {
  if (props.loading || props.errorText) return;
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
  const nextQuery = event.target.value;
  if (!open.value) {
    openMenu({ initialQuery: nextQuery, immediate: false });
    return;
  }
  query.value = nextQuery;
  if (props.remoteSearch) emit("search", query.value);
}

function handleMultipleSearch(event) {
  query.value = event.target.value;
  if (props.remoteSearch) emit("search", query.value);
}

function handleDocumentPointerDown(event) {
  if (open.value && !containsTarget(event.target)) closeMenu({ apply: true });
}

function handleDocumentFocusIn(event) {
  if (open.value && !containsTarget(event.target)) closeMenu({ apply: true });
}

function handleDocumentKeydown(event) {
  if (!open.value) return;
  if (props.multiple && !containsTarget(event.target)) return;
  if (event.key === "Escape") {
    event.preventDefault();
    if (props.multiple) event.stopImmediatePropagation();
    closeMenu({ restoreFocus: props.multiple });
    return;
  }
  if (event.target?.closest?.(".feedback-table-filter-footer")) return;
  if (!props.multiple && event.target?.closest?.(".feedback-table-filter-menu button")) return;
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
watch(activeIndex, async () => {
  if (!props.multiple || !open.value) return;
  await nextTick();
  const option = document.getElementById(optionId(activeIndex.value));
  option?.scrollIntoView({ block: "nearest" });
  if (document.activeElement?.getAttribute("role") === "option") option?.focus();
});
watch(() => props.disabled, (disabled) => { if (disabled) closeMenu(); });
watch(filteredOptions, (options) => {
  const optionCount = options.length + (props.multiple ? 1 : 0);
  if (activeIndex.value >= optionCount) activeIndex.value = Math.max(0, optionCount - 1);
});
watch(() => props.modelValue, () => {
  if (open.value && props.remoteSearch) {
    closeMenu();
    return;
  }
  resetDraft();
});

onMounted(() => {
  document.addEventListener("pointerdown", handleDocumentPointerDown, true);
  document.addEventListener("focusin", handleDocumentFocusIn, true);
  document.addEventListener("keydown", handleDocumentKeydown);
  window.addEventListener("resize", schedulePosition);
  window.addEventListener("scroll", schedulePosition, true);
  window.visualViewport?.addEventListener("resize", schedulePosition);
});

onBeforeUnmount(() => {
  document.removeEventListener("pointerdown", handleDocumentPointerDown, true);
  document.removeEventListener("focusin", handleDocumentFocusIn, true);
  document.removeEventListener("keydown", handleDocumentKeydown);
  window.removeEventListener("resize", schedulePosition);
  window.removeEventListener("scroll", schedulePosition, true);
  window.visualViewport?.removeEventListener("resize", schedulePosition);
  cancelAnimationFrame(positionFrame);
});
</script>

<template>
  <div ref="rootRef" class="feedback-table-filter relative min-w-0">
    <div v-if="!usesButtonTrigger" class="relative">
      <input
        ref="triggerRef"
        type="search"
        class="feedback-table-filter-trigger feedback-table-filter-single-input h-[30px] w-full px-2 text-xs"
        :class="{ 'is-active': hasValue, 'is-open': open, 'pr-7': clearable && hasValue }"
        :value="singleInputValue"
        :placeholder="singleInputPlaceholder"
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
      <button v-if="clearable && hasValue" type="button" class="feedback-table-filter-clear absolute right-1.5 top-1/2 -translate-y-1/2" :title="`清除${ariaLabel}`" :aria-label="`清除${ariaLabel}`" :disabled="disabled" @click.stop="clearValue"><X class="h-3 w-3" /></button>
    </div>
    <button
      v-else
      ref="triggerRef"
      type="button"
      class="feedback-table-filter-trigger h-[30px] w-full px-2 text-xs"
      :class="{ 'is-active': hasValue, 'is-open': open, 'pr-7': clearable && hasValue }"
      :aria-expanded="open"
      :aria-haspopup="multiple ? 'dialog' : 'listbox'"
      :aria-controls="menuId"
      :aria-label="ariaLabel"
      :disabled="disabled"
      @click="toggleMenu"
    >
      <span class="feedback-table-filter-value">{{ multiple ? triggerLabel : (selectedLabel || placeholder) }}</span>
    </button>
    <button v-if="usesButtonTrigger && clearable && hasValue" type="button" class="feedback-table-filter-clear absolute right-1.5 top-1/2 -translate-y-1/2" :title="`清除${ariaLabel}`" :aria-label="`清除${ariaLabel}`" :disabled="disabled" @click.stop="clearValue"><X class="h-3 w-3" /></button>

    <Teleport to="body" :disabled="!multiple">
    <div v-if="open" ref="menuRef" :id="menuId" class="feedback-table-filter-menu text-left" :class="[menuWidthClass, alignRight ? 'right-0' : 'left-0', { 'feedback-table-filter-menu--no-scrollbar': hideScrollbar, 'feedback-table-filter-menu--multiple': multiple }]" :style="multiple ? menuStyle : undefined" :role="multiple ? 'dialog' : undefined" :aria-label="ariaLabel">
      <div v-if="multiple && searchable" class="feedback-table-filter-search-wrap">
        <input ref="searchInputRef" :value="query" role="combobox" aria-expanded="true" aria-autocomplete="list" :aria-controls="listId" :aria-activedescendant="activeOptionId" type="search" class="feedback-table-filter-search" :placeholder="searchPlaceholder" :aria-label="searchPlaceholder" :aria-busy="loading ? 'true' : undefined" :maxlength="remoteSearch ? 100 : undefined" @input="handleMultipleSearch" />
      </div>
      <div :id="listId" class="min-h-0 max-h-56 flex-1 overflow-y-auto" role="listbox" :aria-label="ariaLabel" :aria-busy="loading ? 'true' : undefined" :aria-multiselectable="multiple ? 'true' : undefined">
        <div v-if="loading" class="feedback-table-filter-empty" role="status">
          <span class="inline-flex items-center gap-1.5"><LoaderCircle class="h-3.5 w-3.5 animate-spin text-blue-600" aria-hidden="true" />正在搜索...</span>
        </div>
        <div v-else-if="errorText" class="feedback-table-filter-empty text-red-600" role="alert">{{ errorText }}</div>
        <template v-else-if="multiple">
          <button :id="optionId(0)" tabindex="-1" type="button" class="feedback-table-filter-option feedback-table-filter-all-option cursor-pointer" :class="{ 'is-selected': allDraftSelected, 'is-highlighted': activeIndex === 0 }" role="option" :aria-selected="allDraftSelected" @focus="activeIndex = 0" @mouseenter="activeIndex = 0" @click="toggleAllDraftValues">
            <span class="min-w-0 flex-1 truncate">全部</span>
          </button>
          <button v-for="(option, index) in filteredOptions" :key="option.value" :id="optionId(index + 1)" tabindex="-1" type="button" class="feedback-table-filter-option feedback-table-filter-option--checkable cursor-pointer" :class="{ 'is-selected': draftValues.includes(option.value), 'is-highlighted': activeIndex === index + 1 }" role="option" :aria-selected="draftValues.includes(option.value)" @focus="activeIndex = index + 1" @mouseenter="activeIndex = index + 1" @click="toggleDraftValue(option.value)">
            <span class="feedback-table-filter-checkbox" :class="{ 'is-checked': draftValues.includes(option.value) }" aria-hidden="true"><Check class="h-3 w-3" /></span>
            <span class="min-w-0 truncate text-center">{{ option.label }}</span>
            <span class="feedback-table-filter-checkbox-spacer" aria-hidden="true"></span>
          </button>
        </template>
        <template v-else>
          <template v-if="buttonTrigger">
            <button v-for="(option, index) in filteredOptions" :key="option.value" type="button" class="feedback-table-filter-option feedback-table-filter-option--checkable cursor-pointer" :class="{ 'is-selected': draftValue === option.value, 'is-highlighted': activeIndex === index }" role="option" :aria-selected="draftValue === option.value" @focus="activeIndex = index" @mouseenter="activeIndex = index" @click="selectDraftValue(option.value)">
              <span class="feedback-table-filter-checkbox" :class="{ 'is-checked': draftValue === option.value }" aria-hidden="true"><Check class="h-3 w-3" /></span>
              <span class="min-w-0 truncate text-center">{{ option.label }}</span>
              <span class="feedback-table-filter-checkbox-spacer" aria-hidden="true"></span>
            </button>
          </template>
          <template v-else>
            <button v-for="(option, index) in filteredOptions" :key="option.value" type="button" class="feedback-table-filter-option cursor-pointer" :class="{ 'is-selected': draftValue === option.value, 'is-highlighted': activeIndex === index }" role="option" :aria-selected="draftValue === option.value" @focus="activeIndex = index" @mouseenter="activeIndex = index" @click="selectDraftValue(option.value)">
              <span class="min-w-0 flex-1 truncate">{{ option.label }}</span>
            </button>
          </template>
        </template>
        <div v-if="!loading && !errorText && !filteredOptions.length" class="feedback-table-filter-empty">{{ emptyText }}</div>
      </div>
      <div v-if="multiple" class="feedback-table-filter-footer mt-1.5 flex shrink-0 justify-end gap-2 border-t border-slate-200 pt-1.5">
        <button type="button" class="h-9 rounded-lg px-2.5 text-xs text-slate-600 hover:bg-slate-100" @click="closeMenu({ restoreFocus: true })">{{ commitOnSelect ? '关闭' : '取消' }}</button>
        <button v-if="!commitOnSelect" type="button" class="h-9 rounded-lg bg-blue-600 px-2.5 text-xs text-white hover:bg-blue-700" @click="closeMenu({ restoreFocus: true, apply: true })">完成</button>
      </div>
    </div>
    </Teleport>
  </div>
</template>
