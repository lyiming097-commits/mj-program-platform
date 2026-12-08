<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from "vue";
import { Check, X } from "@lucide/vue";
import { PlatformTableFilterMenu as SharedTableFilterMenu } from '@platform-ui';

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
  ariaLabel: { type: String, default: "表格筛选" },
  loading: { type: Boolean, default: false },
  error: { type: String, default: "" },
  fetchOptions: { type: Function, default: null },
  fetchKey: { type: String, default: '' },
  freeValue: Boolean,
  optionDisabled: { type: Function, default: null },
});

const emit = defineEmits(["change", "update:modelValue", "retry"]);

const rootRef = ref(null);
const triggerRef = ref(null);
const searchInputRef = ref(null);
const menuRef = ref(null);
const menuStyle = ref({});
let positionFrame = 0;
let restoringFocus = false;
const open = ref(false);
const query = ref("");
const draftValue = ref("");
const draftValues = ref([]);
const activeIndex = ref(0);
const controlId = useId();
const menuId = `${controlId}-menu`;
const listId = `${controlId}-list`;
const optionId = (index) => `${controlId}-option-${index}`;
const activeOptionId = computed(() => filteredOptions.value.length || props.multiple ? optionId(activeIndex.value) : undefined);

function updateMenuPosition() {
  if (!open.value || !triggerRef.value || !menuRef.value) return;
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
  const height = Math.min(360, upwards ? above : below);
  const inDialog = triggerRef.value.closest('[aria-modal="true"]');
  menuStyle.value = {
    left: `${Math.max(leftEdge, Math.min(props.alignRight ? anchor.right - width : anchor.left, rightEdge - width))}px`,
    top: upwards ? "auto" : `${Math.max(topEdge, anchor.bottom + 5)}px`,
    bottom: upwards ? `${window.innerHeight - anchor.top + 5}px` : "auto",
    maxWidth: `${rightEdge - leftEdge}px`,
    maxHeight: `${height}px`,
    zIndex: inDialog ? "var(--mj-layer-dialog-menu)" : "var(--mj-layer-menu)",
  };
}

function schedulePosition(event) {
  if (!open.value || menuRef.value?.contains(event?.target)) return;
  cancelAnimationFrame(positionFrame);
  positionFrame = requestAnimationFrame(updateMenuPosition);
}

function containsTarget(target) {
  return rootRef.value?.contains(target) || menuRef.value?.contains(target);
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
    if (selectedValues.value.length === 1) return normalizedOptions.value.find((option) => option.value === selectedValues.value[0])?.label || selectedValues.value[0];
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
  if (props.disabled || open.value || restoringFocus) return;
  resetDraft();
  query.value = "";
  activeIndex.value = 0;
  open.value = true;
  await nextTick();
  updateMenuPosition();
  if (!props.multiple) {
    triggerRef.value?.focus?.();
    return;
  }
  if (props.searchable) {
    searchInputRef.value?.focus?.();
  } else {
    menuRef.value?.querySelector('[role="option"]')?.focus();
  }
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
    restoringFocus = true;
    triggerRef.value?.focus?.();
    restoringFocus = false;
  }
}

function toggleMenu() {
  if (props.disabled) return;
  if (open.value) closeMenu({ apply: true });
  else openMenu();
}

async function selectDraftValue(value) {
  if (props.disabled || props.loading || props.error) return;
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
  if (props.disabled || props.loading || props.error) return;
  const next = new Set(draftValues.value);
  if (next.has(value)) next.delete(value);
  else next.add(value);
  draftValues.value = [...next];
  if (props.commitOnSelect) {
    emitValue([...draftValues.value]);
  }
}

function toggleAllDraftValues() {
  if (props.disabled || props.loading || props.error) return;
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

function handleDocumentPointerDown(event) {
  if (open.value && !containsTarget(event.target)) {
    closeMenu({ apply: true });
  }
}

function handleDocumentFocusIn(event) {
  if (open.value && !containsTarget(event.target)) {
    closeMenu({ apply: true });
  }
}

function handleDocumentKeydown(event) {
  if (!open.value || !containsTarget(event.target)) return;
  if (event.key === "Escape") {
    event.preventDefault();
    event.stopImmediatePropagation();
    closeMenu({ restoreFocus: props.multiple });
    return;
  }
  if (event.target?.closest?.(".example-filter-footer")) return;
  if (["ArrowDown", "ArrowUp", "Enter"].includes(event.key)) event.stopPropagation();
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

watch(activeIndex, async () => {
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
  if (!open.value) resetDraft();
});

onMounted(() => {
  document.addEventListener("pointerdown", handleDocumentPointerDown, true);
  document.addEventListener("focusin", handleDocumentFocusIn, true);
  document.addEventListener("keydown", handleDocumentKeydown, true);
  window.addEventListener("resize", schedulePosition);
  window.addEventListener("scroll", schedulePosition, true);
  window.visualViewport?.addEventListener("resize", schedulePosition);
});

onBeforeUnmount(() => {
  document.removeEventListener("pointerdown", handleDocumentPointerDown, true);
  document.removeEventListener("focusin", handleDocumentFocusIn, true);
  document.removeEventListener("keydown", handleDocumentKeydown, true);
  window.removeEventListener("resize", schedulePosition);
  window.removeEventListener("scroll", schedulePosition, true);
  window.visualViewport?.removeEventListener("resize", schedulePosition);
  cancelAnimationFrame(positionFrame);
});
</script>

<template>
  <SharedTableFilterMenu v-if="fetchOptions" v-bind="props" @update:model-value="emit('update:modelValue', $event)" @change="emit('change', $event)" @retry="emit('retry')" />
  <div v-else ref="rootRef" class="example-filter relative min-w-0">
    <div v-if="!multiple" class="relative">
      <input
        ref="triggerRef"
        type="search"
        class="example-filter-trigger example-filter-single-input h-[30px] w-full px-2 text-xs"
        :class="{ 'is-active': hasValue, 'is-open': open, 'pr-7': clearable && hasValue }"
        :value="singleInputValue"
        :placeholder="singleInputPlaceholder"
        :aria-expanded="open"
        role="combobox"
        aria-haspopup="listbox"
        aria-autocomplete="list"
        :aria-activedescendant="open ? activeOptionId : undefined"
        :aria-controls="listId"
        :aria-label="ariaLabel"
        :disabled="disabled"
        autocomplete="off"
        @focus="openMenu"
        @click="openMenu"
        @keydown.down.prevent="openMenu"
        @input="handleSingleInput"
      />
      <button
        v-if="clearable && hasValue"
        type="button"
        class="example-filter-clear absolute right-1.5 top-1/2 -translate-y-1/2"
        :title="`清除${ariaLabel}`"
        :aria-label="`清除${ariaLabel}`"
        :disabled="disabled"
        @click.stop="clearValue"
      >
        <X class="h-3 w-3" />
      </button>
    </div>
    <button
      v-else
      ref="triggerRef"
      type="button"
      class="example-filter-trigger h-[30px] w-full px-2 text-xs"
      :class="{ 'is-active': hasValue, 'is-open': open, 'pr-7': clearable && hasValue }"
      :aria-expanded="open"
      aria-haspopup="dialog"
      :aria-controls="menuId"
      :aria-label="ariaLabel"
      :disabled="disabled"
      @click="toggleMenu"
    >
      <span class="example-filter-value">{{ triggerLabel }}</span>
    </button>
    <button
      v-if="multiple && clearable && hasValue"
      type="button"
      class="example-filter-clear absolute right-1.5 top-1/2 -translate-y-1/2"
      :title="`清除${ariaLabel}`"
      :aria-label="`清除${ariaLabel}`"
      :disabled="disabled"
      @click.stop="clearValue"
    >
      <X class="h-3 w-3" />
    </button>

    <Teleport to="body">
    <div
      v-if="open"
      ref="menuRef"
      :id="menuId"
      class="example-filter-menu text-left"
      :class="menuWidthClass"
      :style="menuStyle"
      :role="multiple ? 'dialog' : undefined"
      :aria-label="ariaLabel"
    >
      <div v-if="multiple && searchable" class="example-filter-search-wrap">
        <div>
          <input
            ref="searchInputRef"
            v-model.trim="query"
            type="search"
            class="example-filter-search"
            :placeholder="searchPlaceholder"
            :aria-label="searchPlaceholder"
            role="combobox"
            aria-expanded="true"
            aria-autocomplete="list"
            :aria-controls="listId"
            :aria-activedescendant="activeOptionId"
          />
        </div>
      </div>

      <div v-if="loading" class="example-filter-empty" role="status">正在加载选项…</div>
      <div v-else-if="error" class="example-filter-empty" role="alert">
        {{ error }} <button type="button" @click="emit('retry')">重试</button>
      </div>
      <div
        v-show="!loading && !error"
        :id="listId"
        class="example-filter-options"
        role="listbox"
        :aria-label="ariaLabel"
        :aria-multiselectable="multiple ? 'true' : undefined"
      >
        <template v-if="multiple">
          <button
            type="button"
            :id="optionId(0)"
            tabindex="-1"
            class="example-filter-option example-filter-all-option cursor-pointer"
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
            :id="optionId(index + 1)"
            tabindex="-1"
            class="example-filter-option example-filter-option--checkable cursor-pointer"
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
            :id="optionId(index)"
            tabindex="-1"
            class="example-filter-option cursor-pointer"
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
        <div v-if="!filteredOptions.length" class="example-filter-empty" role="status">
          无匹配选项
        </div>
      </div>

      <div class="example-filter-footer">
        <button type="button" @click="closeMenu({ restoreFocus: true })">{{ commitOnSelect ? '关闭' : '取消' }}</button>
        <button v-if="!commitOnSelect" type="button" @click="closeMenu({ restoreFocus: true, apply: true })">完成</button>
      </div>
    </div>
    </Teleport>
  </div>
</template>
