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
  menuWidthClass: { type: String, default: "w-[220px]" },
  alignRight: { type: Boolean, default: false },
  clearable: { type: Boolean, default: true },
  commitOnSelect: { type: Boolean, default: false },
  disabled: { type: Boolean, default: false },
  portal: { type: Boolean, default: false },
  portalMinWidth: { type: Number, default: 0 },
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
const portalStyle = ref({});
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
const selectedValue = computed(() => (
  props.multiple ? "" : String(props.modelValue || "").trim()
));
const hasValue = computed(() => (
  props.multiple ? selectedValues.value.length > 0 : Boolean(selectedValue.value)
));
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
const selectedLabel = computed(() => (
  normalizedOptions.value.find((option) => option.value === selectedValue.value)?.label
  || selectedValue.value
));
const singleInputValue = computed(() => (
  open.value ? query.value : selectedLabel.value
));
const singleInputPlaceholder = computed(() => (
  open.value ? props.searchPlaceholder : props.placeholder
));
const triggerLabel = computed(() => {
  if (props.multiple) {
    if (!selectedValues.value.length) return props.placeholder;
    if (allSelected.value) return "全部";
    if (selectedValues.value.length === 1) return selectedValues.value[0];
    return `已选 ${selectedValues.value.length} 项`;
  }
  return normalizedOptions.value.find((option) => option.value === selectedValue.value)?.label
    || selectedValue.value
    || props.placeholder;
});
const filteredOptions = computed(() => {
  const keyword = query.value.trim().toLowerCase();
  if (!props.searchable || !keyword) return normalizedOptions.value;
  return normalizedOptions.value.filter((option) => (
    option.label.toLowerCase().includes(keyword)
    || option.value.toLowerCase().includes(keyword)
  ));
});

function exactQueryOption() {
  const keyword = query.value.trim().toLowerCase();
  if (!keyword || props.multiple) return null;
  return normalizedOptions.value.find((option) => (
    option.label.toLowerCase() === keyword || option.value.toLowerCase() === keyword
  )) || null;
}

function applyExactQuery() {
  const option = exactQueryOption();
  if (!option) return false;
  draftValue.value = option.value;
  if (props.commitOnSelect) {
    emitValue(option.value);
    open.value = false;
    query.value = "";
    activeIndex.value = 0;
    portalStyle.value = {};
  } else {
    query.value = option.label;
  }
  return true;
}

function updatePortalPosition() {
  if (!props.portal || !open.value || !triggerRef.value?.getBoundingClientRect) return;
  const rect = triggerRef.value.getBoundingClientRect();
  const viewportWidth = Math.max(320, window.innerWidth || 320);
  const width = Math.min(
    Math.max(Number(props.portalMinWidth) || 0, rect.width),
    viewportWidth - 16,
  );
  const left = Math.min(Math.max(8, rect.left), viewportWidth - width - 8);
  const estimatedHeight = Math.min(252, filteredOptions.value.length * 34 + 12);
  const belowTop = rect.bottom + 5;
  const aboveTop = rect.top - estimatedHeight - 5;
  const top = belowTop + estimatedHeight > (window.innerHeight || 640) - 8 && aboveTop >= 8
    ? aboveTop
    : belowTop;
  portalStyle.value = {
    top: `${Math.round(Math.max(8, top))}px`,
    left: `${Math.round(left)}px`,
    width: `${Math.round(width)}px`,
  };
}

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
    if (!sameValues(draftValues.value, selectedValues.value)) {
      emitValue([...draftValues.value]);
    }
    return;
  }
  if (draftValue.value !== selectedValue.value) emitValue(draftValue.value);
}

async function openMenu() {
  if (props.disabled) return;
  resetDraft();
  query.value = "";
  activeIndex.value = 0;
  open.value = true;
  await nextTick();
  updatePortalPosition();
  if (!props.multiple) {
    triggerRef.value?.focus?.();
    return;
  }
  if (props.searchable) {
    searchInputRef.value?.focus?.();
  }
}

async function closeMenu({ restoreFocus = false, apply = false } = {}) {
  if (!open.value) return;
  if (apply && !props.multiple) applyExactQuery();
  if (apply) commitDraft();
  else resetDraft();
  open.value = false;
  query.value = "";
  activeIndex.value = 0;
  portalStyle.value = {};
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

async function selectDraftValue(value) {
  draftValue.value = value;
  query.value = normalizedOptions.value.find((option) => option.value === value)?.label || value;
  if (props.commitOnSelect) {
    emitValue(value);
    open.value = false;
    query.value = "";
    activeIndex.value = 0;
    if (props.multiple) {
      await nextTick();
      triggerRef.value?.focus?.();
    }
  }
}

function toggleDraftValue(value) {
  const next = new Set(draftValues.value);
  if (next.has(value)) next.delete(value);
  else next.add(value);
  draftValues.value = [...next];
  if (props.commitOnSelect) {
    emitValue([...draftValues.value]);
  }
}

function toggleAllDraftValues() {
  draftValues.value = allDraftSelected.value
    ? []
    : normalizedOptions.value.map((option) => option.value);
  if (props.commitOnSelect) {
    emitValue([...draftValues.value]);
  }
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

function handleSingleInputBlur() {
  if (open.value) applyExactQuery();
}

function handleDocumentPointerDown(event) {
  if (open.value && !rootRef.value?.contains(event.target) && !event.target?.closest?.(`[data-filter-menu-id="${menuId}"]`)) {
    closeMenu({ apply: true });
  }
}

function handleDocumentFocusIn(event) {
  if (open.value && !rootRef.value?.contains(event.target) && !event.target?.closest?.(`[data-filter-menu-id="${menuId}"]`)) {
    closeMenu({ apply: true });
  }
}

function handleDocumentKeydown(event) {
  if (!open.value) return;
  if (event.key === "Escape") {
    event.preventDefault();
    closeMenu({ restoreFocus: props.multiple });
    return;
  }
  if (event.target?.closest?.(".example-filter-menu button")) return;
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
    activeIndex.value = Math.max(0, filteredOptions.value.length + (props.multiple ? 1 : 0) - 1);
    return;
  }
  if (event.key === "Enter" && filteredOptions.value.length + (props.multiple ? 1 : 0)) {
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
  window.addEventListener("resize", updatePortalPosition);
  window.addEventListener("scroll", updatePortalPosition, true);
});

onBeforeUnmount(() => {
  document.removeEventListener("pointerdown", handleDocumentPointerDown, true);
  document.removeEventListener("focusin", handleDocumentFocusIn, true);
  document.removeEventListener("keydown", handleDocumentKeydown);
  window.removeEventListener("resize", updatePortalPosition);
  window.removeEventListener("scroll", updatePortalPosition, true);
});
</script>

<template>
  <div ref="rootRef" class="example-filter relative min-w-0">
    <div v-if="!multiple" class="relative">
      <input
        ref="triggerRef"
        type="search"
        class="example-filter-trigger crm-filter-trigger example-filter-single-input h-[30px] w-full px-2 text-xs"
        :class="{ 'is-active': hasValue, 'is-open': open, 'pr-7': clearable && hasValue }"
        :value="singleInputValue"
        :placeholder="singleInputPlaceholder"
        :aria-expanded="open"
        aria-haspopup="dialog"
        :aria-controls="menuId"
        :aria-label="ariaLabel"
        :disabled="disabled"
        autocomplete="off"
        @focus="openMenu"
        @input="handleSingleInput"
        @blur="handleSingleInputBlur"
        @keydown.enter.prevent="applyExactQuery"
      />
      <button
        v-if="clearable && hasValue"
        type="button"
        class="example-filter-clear crm-filter-clear absolute right-1.5 top-1/2 -translate-y-1/2"
        :title="`清除${ariaLabel}`"
        :aria-label="`清除${ariaLabel}`"
        @click.stop="clearValue"
      >
        <X class="h-3 w-3" />
      </button>
    </div>
    <button
      v-else
      ref="triggerRef"
      type="button"
      class="example-filter-trigger crm-filter-trigger h-[30px] w-full px-2 text-xs"
      :class="{ 'is-active': hasValue, 'is-open': open, 'pr-7': clearable && hasValue }"
      :aria-expanded="open"
      aria-haspopup="dialog"
      :aria-controls="menuId"
      :aria-label="ariaLabel"
      :disabled="disabled"
      @click="toggleMenu"
    >
      <span class="example-filter-value crm-filter-value">{{ triggerLabel }}</span>
    </button>
    <button
      v-if="multiple && clearable && hasValue"
      type="button"
      class="example-filter-clear crm-filter-clear absolute right-1.5 top-1/2 -translate-y-1/2"
      :title="`清除${ariaLabel}`"
      :aria-label="`清除${ariaLabel}`"
      @click.stop="clearValue"
    >
      <X class="h-3 w-3" />
    </button>

    <Teleport to="body" :disabled="!portal">
      <div
        v-if="open"
        :id="menuId"
        :data-filter-menu-id="menuId"
        class="example-filter-menu crm-filter-menu text-left"
        :class="[menuWidthClass, alignRight ? 'right-0' : 'left-0', { 'example-filter-menu-portal': portal, 'crm-filter-menu-portal': portal }]"
        :style="portal ? portalStyle : undefined"
        role="dialog"
        :aria-label="ariaLabel"
        @mouseleave="applyExactQuery"
      >
      <div v-if="multiple && searchable" class="example-filter-search-wrap crm-filter-search-wrap">
        <div>
          <input
            ref="searchInputRef"
            v-model.trim="query"
            type="search"
            class="example-filter-search crm-filter-search"
            :placeholder="searchPlaceholder"
            :aria-label="searchPlaceholder"
          />
        </div>
      </div>

      <div
        class="max-h-56 overflow-y-auto"
        role="listbox"
        :aria-label="ariaLabel"
        :aria-multiselectable="multiple ? 'true' : undefined"
      >
        <template v-if="multiple">
          <button
            type="button"
            class="example-filter-option crm-filter-option example-filter-all-option cursor-pointer"
            :class="{
              'is-selected': allDraftSelected,
              'is-highlighted': activeIndex === 0,
            }"
            role="option"
            :aria-selected="allDraftSelected"
            @focus="activeIndex = 0"
            @mouseenter="activeIndex = 0"
            @click="toggleAllDraftValues"
          >
            <span class="min-w-0 flex-1 truncate">全部</span>
          </button>
          <button
            v-for="(option, index) in filteredOptions"
            :key="option.value"
            type="button"
            class="example-filter-option crm-filter-option example-filter-option--checkable cursor-pointer"
            :class="{
              'is-selected': draftValues.includes(option.value),
              'is-highlighted': activeIndex === index + 1,
            }"
            role="option"
            :aria-selected="draftValues.includes(option.value)"
            @focus="activeIndex = index + 1"
            @mouseenter="activeIndex = index + 1"
            @click="toggleDraftValue(option.value)"
          >
            <span
              class="example-filter-checkbox"
              :class="{ 'is-checked': draftValues.includes(option.value) }"
              aria-hidden="true"
            >
              <Check class="h-3 w-3" />
            </span>
            <span class="min-w-0 truncate text-center">{{ option.label }}</span>
            <span class="example-filter-checkbox-spacer" aria-hidden="true"></span>
          </button>
        </template>
        <template v-else>
          <button
            v-for="(option, index) in filteredOptions"
            :key="option.value"
            type="button"
            class="example-filter-option crm-filter-option cursor-pointer"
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
        </template>
        <div v-if="!filteredOptions.length" class="example-filter-empty crm-filter-empty">
          无匹配选项
        </div>
      </div>

      </div>
    </Teleport>
  </div>
</template>
