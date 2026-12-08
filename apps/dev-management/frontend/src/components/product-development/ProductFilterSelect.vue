<script setup>
import { computed, nextTick, onBeforeUnmount, ref, useId, watch } from "vue";
import { Check, ChevronDown, X } from "@lucide/vue";
import { matchesDirectorySearchKeyword } from "@platform-ui/directory-search.js";
import DevManagementLayerTransition from "@/components/DevManagementLayerTransition.vue";
import FilterCountBadge from "./FilterCountBadge.vue";

const props = defineProps({
  modelValue: { type: [String, Number, Array], default: "" },
  multiple: { type: Boolean, default: false },
  showCounts: { type: Boolean, default: false },
  resultCount: { type: Number, default: null },
  countUnit: { type: String, default: "个任务" },
  resultDescription: { type: String, default: "" },
  countsLoading: Boolean,
  countsError: Boolean,
  options: { type: Array, default: () => [] },
  optionMatcher: { type: Function, default: null },
  label: { type: String, default: "" },
  placeholder: { type: String, default: "全部" },
  searchPlaceholder: { type: String, default: "输入关键词搜索" },
  ariaLabel: { type: String, default: "筛选" },
  disabled: { type: Boolean, default: false },
  clearable: { type: Boolean, default: true },
  clearValue: { type: [String, Number], default: "" },
  searchable: { type: Boolean, default: true },
  alignRight: { type: Boolean, default: false },
  teleportMenu: { type: Boolean, default: false },
  menuWidth: { type: String, default: "240px" },
  controlHeight: { type: String, default: "34px" },
  loading: { type: Boolean, default: false },
  error: { type: String, default: "" },
  ariaInvalid: { type: [Boolean, String], default: false },
  ariaDescribedby: { type: String, default: "" },
});

const emit = defineEmits(["change", "open", "retry", "search", "update:modelValue"]);

const rootRef = ref(null);
const inputRef = ref(null);
const menuRef = ref(null);
const open = ref(false);
const query = ref("");
const activeIndex = ref(0);
const menuPosition = ref(null);
const controlId = useId();
const listboxId = `${controlId}-listbox`;
const selectionDescriptionId = `${controlId}-selection`;
const teleportedThemeVariables = [
  "--pd-filter-menu-z-index",
  "--pd-filter-focus-border",
  "--pd-filter-focus-ring",
  "--pd-filter-focus-outline",
  "--pd-filter-highlighted-surface",
  "--pd-filter-selected-surface",
  "--pd-filter-selected-text",
];
const teleportedThemeStyle = ref({});

const normalizedOptions = computed(() => props.options.map((option, index) => {
  if (option && typeof option === "object") {
    const value = String(option.value ?? "");
    const label = String(option.label ?? value).trim() || value;
    return {
      value,
      label,
      selectedLabel: String(option.selectedLabel ?? label).trim() || label,
      keywords: String(option.keywords ?? ""),
      directorySearch: option.directorySearch || null,
      highlightedSurface: String(option.highlightedSurface ?? "").trim(),
      disabled: Boolean(option.disabled),
      selectAll: option.selectAll === true,
      count: props.showCounts && Number.isSafeInteger(option.count) && option.count >= 0 ? option.count : null,
      countDescription: option.countDescription || "",
      key: `${value}:${index}`,
    };
  }
  const value = String(option ?? "");
  return { value, label: value, selectedLabel: value, keywords: "", key: `${value}:${index}` };
}));

const selectedValue = computed(() => props.multiple ? "" : String(props.modelValue ?? ""));
const normalizedClearValue = computed(() => String(props.clearValue ?? ""));
const selectedValues = computed(() => props.multiple && Array.isArray(props.modelValue)
  ? [...new Set(props.modelValue.map(String).filter((value) => value && value !== normalizedClearValue.value))]
  : []);
const canClear = computed(() => (
  props.clearable && !props.disabled && (props.multiple
    ? selectedValues.value.length > 0 : selectedValue.value !== normalizedClearValue.value)
));
const selectedOption = computed(() => (
  normalizedOptions.value.find((option) => option.value === selectedValue.value)
));
const selectedLabels = computed(() => selectedValues.value.map((value) => (
  normalizedOptions.value.find((option) => option.value === value)?.selectedLabel || value
)));
const selectAllOption = computed(() => normalizedOptions.value.find((option) => option.selectAll));
const selectAllValues = computed(() => normalizedOptions.value
  .filter((option) => !option.selectAll && !option.disabled)
  .map((option) => option.value));
const allOptionsSelected = computed(() => selectAllValues.value.length > 0
  && selectAllValues.value.every((value) => selectedValues.value.includes(value)));
const selectedLabel = computed(() => {
  if (!props.multiple) return selectedOption.value?.selectedLabel || selectedValue.value || props.placeholder;
  if (selectAllOption.value && allOptionsSelected.value) return selectAllOption.value.selectedLabel;
  if (!selectedLabels.value.length) return props.placeholder;
  if (selectedLabels.value.length === 1) return selectedLabels.value[0];
  return `已选 ${selectedLabels.value.length} 项`;
});
const selectionDescription = computed(() => selectedLabels.value.length
  ? `已选择：${selectedLabels.value.join("、")}` : props.placeholder);
const inputDescription = computed(() => [
  props.ariaDescribedby, props.multiple ? selectionDescriptionId : "",
  props.showCounts ? `${controlId}-result-count` : "",
].filter(Boolean).join(" ") || undefined);
const inputValue = computed(() => (
  props.searchable && open.value ? query.value : selectedLabel.value
));
const filteredOptions = computed(() => {
  if (!props.searchable) return normalizedOptions.value;
  const keyword = query.value.trim().toLocaleLowerCase("zh-CN");
  if (!keyword) return normalizedOptions.value;
  if (props.optionMatcher) return normalizedOptions.value.filter((option) => props.optionMatcher(option, query.value));
  return normalizedOptions.value.filter((option) => option.directorySearch
    ? matchesDirectorySearchKeyword(query.value, option.directorySearch)
    : `${option.label} ${option.value} ${option.keywords}`.toLocaleLowerCase("zh-CN").includes(keyword));
});
const activeOptionId = computed(() => (
  open.value && filteredOptions.value[activeIndex.value]
    ? `${controlId}-option-${activeIndex.value}`
    : undefined
));
const menuStyle = computed(() => ({
  "--pd-filter-menu-width": props.menuWidth,
  ...teleportedThemeStyle.value,
  ...(props.teleportMenu && menuPosition.value ? menuPosition.value : {}),
}));

function syncTeleportedMenuTheme() {
  if (!props.teleportMenu || !rootRef.value || typeof window === "undefined") {
    teleportedThemeStyle.value = {};
    return;
  }
  const styles = window.getComputedStyle(rootRef.value);
  teleportedThemeStyle.value = Object.fromEntries(
    teleportedThemeVariables
      .map((name) => [name, styles.getPropertyValue(name).trim()])
      .filter(([, value]) => value),
  );
}

function updateTeleportedMenuPosition() {
  if (!props.teleportMenu || !open.value || !rootRef.value || !menuRef.value) return;
  const rect = rootRef.value.getBoundingClientRect();
  const configuredWidth = String(props.menuWidth).match(/^(\d+(?:\.\d+)?)px$/);
  const width = Math.min(
    window.innerWidth - 16,
    Math.max(rect.width, configuredWidth ? Number(configuredWidth[1]) : rect.width),
  );
  const preferredLeft = props.alignRight ? rect.right - width : rect.left;
  const left = Math.min(Math.max(preferredLeft, 8), Math.max(8, window.innerWidth - width - 8));
  const menuHeight = menuRef.value.getBoundingClientRect().height;
  const spaceBelow = window.innerHeight - rect.bottom - 8;
  const spaceAbove = rect.top - 8;
  const openAbove = spaceBelow < Math.min(menuHeight, 180) && spaceAbove > spaceBelow;
  const top = openAbove
    ? Math.max(8, rect.top - menuHeight - 6)
    : Math.min(rect.bottom + 6, Math.max(8, window.innerHeight - menuHeight - 8));
  menuPosition.value = {
    top: `${Math.round(top)}px`,
    left: `${Math.round(left)}px`,
    width: `${Math.round(width)}px`,
  };
}

function addOpenMenuListeners() {
  document.addEventListener("pointerdown", handleDocumentPointerDown, true);
  document.addEventListener("focusin", handleDocumentFocusIn, true);
  if (props.teleportMenu) {
    window.addEventListener("resize", updateTeleportedMenuPosition);
    window.addEventListener("scroll", updateTeleportedMenuPosition, true);
  }
}

function removeOpenMenuListeners() {
  document.removeEventListener("pointerdown", handleDocumentPointerDown, true);
  document.removeEventListener("focusin", handleDocumentFocusIn, true);
  window.removeEventListener("resize", updateTeleportedMenuPosition);
  window.removeEventListener("scroll", updateTeleportedMenuPosition, true);
}

async function openMenu() {
  if (props.disabled || open.value) return;
  query.value = "";
  const selectedIndex = normalizedOptions.value.findIndex(isOptionSelected);
  activeIndex.value = Math.max(0, selectedIndex);
  syncTeleportedMenuTheme();
  open.value = true;
  emit("open");
  addOpenMenuListeners();
  await nextTick();
  inputRef.value?.focus();
  updateTeleportedMenuPosition();
}

function closeMenu({ restoreFocus = false } = {}) {
  if (!open.value) return;
  open.value = false;
  query.value = "";
  activeIndex.value = 0;
  menuPosition.value = null;
  removeOpenMenuListeners();
  if (restoreFocus) nextTick(() => inputRef.value?.focus());
}

function toggleMenu() {
  if (open.value) closeMenu();
  else openMenu();
}

function selectOption(option) {
  if (props.disabled || option.disabled) return;
  if (props.multiple) {
    if (option.selectAll) {
      const next = allOptionsSelected.value ? [] : selectAllValues.value;
      emit("update:modelValue", next);
      emit("change", next);
      nextTick(() => inputRef.value?.focus({ preventScroll: true }));
      return;
    }
    const values = new Set(selectedValues.value);
    if (option.value === normalizedClearValue.value || option.value === "") values.clear();
    else if (values.has(option.value)) values.delete(option.value);
    else values.add(option.value);
    const next = [...values];
    emit("update:modelValue", next);
    emit("change", next);
    nextTick(() => inputRef.value?.focus({ preventScroll: true }));
    return;
  }
  emit("update:modelValue", option.value);
  emit("change", option.value);
  closeMenu({ restoreFocus: true });
}

function isOptionSelected(option) {
  if (!props.multiple) return selectedValue.value === option.value;
  if (option.selectAll) return allOptionsSelected.value;
  return option.value === normalizedClearValue.value || option.value === ""
    ? selectedValues.value.length === 0 : selectedValues.value.includes(option.value);
}

function clearSelection() {
  if (!canClear.value) return;
  const next = props.multiple ? [] : props.clearValue;
  emit("update:modelValue", next);
  emit("change", next);
  query.value = "";
  activeIndex.value = 0;
  if (open.value) {
    closeMenu({ restoreFocus: true });
    return;
  }
  nextTick(() => inputRef.value?.focus?.({ preventScroll: true }));
}

function handleInput(event) {
  if (!props.searchable) return;
  if (!open.value) openMenu();
  query.value = event.target.value;
  emit("search", query.value);
}

function moveActive(offset) {
  if (!filteredOptions.value.length) return;
  let nextIndex = activeIndex.value;
  for (let attempt = 0; attempt < filteredOptions.value.length; attempt += 1) {
    nextIndex = (nextIndex + offset + filteredOptions.value.length) % filteredOptions.value.length;
    if (!filteredOptions.value[nextIndex]?.disabled) break;
  }
  activeIndex.value = nextIndex;
}

function handleKeydown(event) {
  if (event.key === "Escape") {
    event.preventDefault();
    closeMenu({ restoreFocus: true });
    return;
  }
  if (event.key === "ArrowDown") {
    event.preventDefault();
    if (!open.value) openMenu();
    else moveActive(1);
    return;
  }
  if (event.key === "ArrowUp") {
    event.preventDefault();
    if (!open.value) openMenu();
    else moveActive(-1);
    return;
  }
  if (open.value && ["Home", "End"].includes(event.key)) {
    event.preventDefault();
    const indices = filteredOptions.value.map((option, index) => option.disabled ? -1 : index).filter((index) => index >= 0);
    activeIndex.value = (event.key === "Home" ? indices[0] : indices.at(-1)) ?? 0;
    return;
  }
  if (!props.searchable && ["Enter", " "].includes(event.key) && !open.value) {
    event.preventDefault();
    openMenu();
    return;
  }
  if (
    (event.key === "Enter" || (!props.searchable && event.key === " "))
    && open.value
    && filteredOptions.value[activeIndex.value]
  ) {
    event.preventDefault();
    selectOption(filteredOptions.value[activeIndex.value]);
  }
}

function handleDocumentPointerDown(event) {
  if (
    open.value
    && !rootRef.value?.contains(event.target)
    && !menuRef.value?.contains(event.target)
  ) closeMenu();
}

function handleDocumentFocusIn(event) {
  if (
    open.value
    && !rootRef.value?.contains(event.target)
    && !menuRef.value?.contains(event.target)
  ) closeMenu();
}

watch(query, () => {
  activeIndex.value = 0;
});

watch(filteredOptions, (options) => {
  if (activeIndex.value >= options.length) activeIndex.value = Math.max(0, options.length - 1);
  if (props.teleportMenu && open.value) nextTick(updateTeleportedMenuPosition);
});

watch(() => props.disabled, (disabled) => {
  if (disabled) closeMenu();
});
watch(() => props.multiple, () => closeMenu({ restoreFocus: true }));
watch(activeIndex, () => {
  if (open.value) nextTick(() => (
    menuRef.value?.querySelector('[aria-selected].is-highlighted')?.scrollIntoView({ block: "nearest" })
  ));
});

onBeforeUnmount(() => {
  removeOpenMenuListeners();
});

defineExpose({ openMenu });
</script>

<template>
  <div
    ref="rootRef"
    class="pd-searchable-filter"
    :class="{ 'is-open': open, 'is-disabled': disabled, 'is-searchable': searchable, 'is-multiple': multiple, 'has-clear': canClear }"
    :style="{ '--pd-filter-menu-width': menuWidth, '--pd-filter-control-height': controlHeight }"
  >
    <div class="pd-searchable-filter-control" @click="toggleMenu">
      <span v-if="label" class="pd-searchable-filter-label">{{ label }}</span>
      <input
        ref="inputRef"
        :type="searchable ? 'search' : 'text'"
        role="combobox"
        autocomplete="off"
        :value="inputValue"
        :placeholder="searchable && open ? searchPlaceholder : placeholder"
        :aria-label="ariaLabel"
        :aria-expanded="open"
        :aria-controls="listboxId"
        :aria-activedescendant="activeOptionId"
        :aria-autocomplete="searchable ? 'list' : 'none'"
        :aria-invalid="ariaInvalid || undefined"
        :aria-describedby="inputDescription"
        :title="multiple ? selectionDescription : undefined"
        :disabled="disabled"
        :readonly="!searchable"
        @input="handleInput"
        @keydown="handleKeydown"
      />
      <FilterCountBadge v-if="showCounts" :count="resultCount" :unit="countUnit" :description="resultDescription" :loading="countsLoading" :error="countsError" :description-id="`${controlId}-result-count`" />
      <button
        v-if="canClear"
        type="button"
        class="pd-searchable-filter-clear"
        :title="`清除${ariaLabel}`"
        :aria-label="`清除${ariaLabel}`"
        @mousedown.prevent.stop
        @click.stop="clearSelection"
      >
        <X :size="13" aria-hidden="true" />
      </button>
      <ChevronDown class="pd-searchable-filter-chevron" :size="14" aria-hidden="true" />
    </div>
    <span v-if="multiple" :id="selectionDescriptionId" class="pd-filter-selection-description">{{ selectionDescription }}</span>

    <Teleport to="body" :disabled="!teleportMenu">
      <DevManagementLayerTransition kind="popover">
        <div
        v-if="open"
        :id="listboxId"
        ref="menuRef"
        class="pd-searchable-filter-menu"
        :class="{ 'is-right-aligned': alignRight, 'is-teleported': teleportMenu, 'is-multiple': multiple }"
        :style="menuStyle"
        role="listbox"
        :aria-multiselectable="multiple || undefined"
        :aria-label="ariaLabel"
      >
        <button
          v-for="(option, index) in filteredOptions"
          :id="`${controlId}-option-${index}`"
          :key="option.key"
          type="button"
          class="pd-searchable-filter-option"
          :class="{
            'is-selected': isOptionSelected(option),
            'is-highlighted': activeIndex === index,
            'is-disabled': option.disabled,
            'has-count': option.count !== null && option.count !== undefined,
          }"
          :style="option.highlightedSurface ? { '--pd-filter-option-highlighted-surface': option.highlightedSurface } : undefined"
          role="option"
          :aria-selected="isOptionSelected(option)"
          :aria-disabled="option.disabled"
          :aria-describedby="showCounts ? `${controlId}-count-${index}` : undefined"
          :disabled="option.disabled"
          @mouseenter="!option.disabled && (activeIndex = index)"
          @mousedown.prevent
          @click="selectOption(option)"
        >
          <span v-if="multiple" class="pd-filter-option-checkbox" aria-hidden="true"><Check v-if="isOptionSelected(option)" :size="12" /></span>
          <span class="pd-filter-option-label" :title="option.label">{{ option.label }}</span>
          <FilterCountBadge v-if="showCounts" :count="option.count" :unit="countUnit" :description="option.countDescription" :loading="countsLoading" :error="countsError" :description-id="`${controlId}-count-${index}`" />
          <Check v-if="!multiple && isOptionSelected(option)" :size="14" aria-hidden="true" />
        </button>
        <div v-if="loading" class="pd-searchable-filter-state" role="status">正在读取产品目录...</div>
        <div v-else-if="error" class="pd-searchable-filter-state is-error" role="alert">
          <span>{{ error }}</span>
          <button type="button" @mousedown.prevent @click="emit('retry', query)">重试</button>
        </div>
        <div v-else-if="!filteredOptions.length" class="pd-searchable-filter-empty">无匹配选项</div>
        </div>
      </DevManagementLayerTransition>
    </Teleport>
  </div>
</template>

<style scoped>
.pd-filter-selection-description { position: absolute; width: 1px; height: 1px; padding: 0; overflow: hidden; clip-path: inset(50%); white-space: nowrap; }
.pd-filter-option-checkbox { display: grid; place-items: center; flex: 0 0 16px; width: 16px; height: 16px; border: 1px solid #cfd8e3; border-radius: 3px; background: #fff; }
.is-selected .pd-filter-option-checkbox { border-color: var(--pd-filter-selected-text, #246bfe); background: var(--pd-filter-selected-surface, #eef4ff); }
.is-multiple .pd-searchable-filter-option { justify-content: flex-start; }
.pd-searchable-filter {
  position: relative;
  min-width: 0;
  color: #334155;
}

.pd-searchable-filter-control {
  display: flex;
  width: 100%;
  height: var(--pd-filter-control-height);
  min-width: 0;
  align-items: center;
  gap: 7px;
  border: 1px solid #cfd8e3;
  border-radius: 7px;
  background: #fff;
  padding: 0 8px 0 10px;
  cursor: pointer;
  transition: border-color 120ms ease, box-shadow 120ms ease;
}

.pd-searchable-filter.is-open .pd-searchable-filter-control,
.pd-searchable-filter-control:focus-within {
  border-color: var(--pd-filter-focus-border, #246bfe);
  box-shadow: var(--pd-filter-focus-ring, 0 0 0 3px rgb(36 107 254 / 12%));
}

.pd-searchable-filter-label {
  flex: 0 0 auto;
  color: #64748b;
  font-size: 12px;
  white-space: nowrap;
}

.pd-searchable-filter input {
  flex: 1 1 auto;
  width: 0;
  min-width: 0;
  height: 100%;
  border: 0;
  outline: 0;
  background: transparent;
  color: #334155;
  font: inherit;
  font-size: 13px;
  cursor: pointer;
  text-overflow: ellipsis;
}

.pd-searchable-filter.is-searchable input { cursor: text; }
.pd-searchable-filter input::placeholder { color: #94a3b8; }
.pd-searchable-filter input::-webkit-search-cancel-button { display: none; }
.pd-searchable-filter-clear {
  display: inline-flex;
  flex: 0 0 22px;
  width: 22px;
  height: 22px;
  align-items: center;
  justify-content: center;
  border: 0;
  border-radius: 4px;
  background: transparent;
  padding: 0;
  color: #94a3b8;
  cursor: pointer;
}
.pd-searchable-filter-clear:hover,
.pd-searchable-filter-clear:focus-visible { background: #eef2f6; color: #475569; }
.pd-searchable-filter-clear:focus-visible { outline: 2px solid var(--pd-filter-focus-outline, rgb(36 107 254 / 35%)); outline-offset: 1px; }
.pd-searchable-filter-chevron { flex: 0 0 auto; color: #64748b; pointer-events: none; transition: transform 120ms ease; }
.pd-searchable-filter.is-open .pd-searchable-filter-chevron { transform: rotate(180deg); }
.pd-searchable-filter.is-disabled { opacity: .72; }
.pd-searchable-filter.is-disabled .pd-searchable-filter-control,
.pd-searchable-filter.is-disabled input { cursor: not-allowed; }

.pd-searchable-filter-menu {
  position: absolute;
  top: calc(100% + 6px);
  left: 0;
  z-index: 100;
  width: var(--pd-filter-menu-width);
  min-width: 100%;
  max-width: calc(100vw - 32px);
  max-height: 280px;
  overflow-y: auto;
  border: 1px solid #d8e0ea;
  border-radius: 8px;
  background: #fff;
  padding: 6px;
  box-shadow: 0 12px 28px rgb(15 23 42 / 14%);
}
.pd-searchable-filter-state { display: flex; min-height: 42px; align-items: center; justify-content: space-between; gap: 8px; padding: 8px 10px; color: #64748b; font-size: 11px; }
.pd-searchable-filter-state.is-error { color: #9f2936; }
.pd-searchable-filter-state button { min-height: 28px; border: 1px solid #e9b8be; border-radius: 4px; background: #fff; padding: 0 8px; color: #8f2632; cursor: pointer; }

.pd-searchable-filter-menu.is-right-aligned {
  right: 0;
  left: auto;
}

.pd-searchable-filter-menu.is-teleported {
  position: fixed;
  right: auto;
  z-index: var(--pd-filter-menu-z-index, 1600);
  min-width: 0;
  max-width: calc(100vw - 16px);
  max-height: min(280px, calc(100dvh - 16px));
}

.pd-searchable-filter-option {
  display: flex;
  width: 100%;
  min-height: 32px;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  border: 0;
  border-radius: 6px;
  background: transparent;
  padding: 6px 9px;
  color: #334155;
  cursor: pointer;
  font-size: 13px;
  text-align: left;
}

.pd-searchable-filter-option > .pd-filter-option-label {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}

.pd-searchable-filter-option.has-count > .pd-filter-option-label { flex: 1; }

.pd-searchable-filter-option svg { flex: 0 0 auto; color: var(--pd-filter-selected-text, #246bfe); }
.pd-searchable-filter-option.is-highlighted,
.pd-searchable-filter-option:hover { background: var(--pd-filter-option-highlighted-surface, var(--pd-filter-highlighted-surface, #f3f6fa)); }
.pd-searchable-filter-option.is-selected { background: var(--pd-filter-selected-surface, #eef4ff); color: var(--pd-filter-selected-text, #246bfe); font-weight: 700; }
.pd-searchable-filter-option.is-selected.is-highlighted,
.pd-searchable-filter-option.is-selected:hover { background: var(--pd-filter-option-highlighted-surface, var(--pd-filter-selected-surface, #eef4ff)); }
.pd-searchable-filter-option.is-disabled { color: #94a3b8; cursor: not-allowed; }
.pd-searchable-filter-option.is-disabled:hover { background: transparent; }
.pd-searchable-filter-empty { padding: 22px 10px; color: #94a3b8; font-size: 12px; text-align: center; }
</style>
