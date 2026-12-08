<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from "vue";
import { Building2, Check, ChevronDown, UserRound, X } from "@lucide/vue";
import { useTaskDirectorySearch } from "@/useTaskDirectorySearch";

const props = defineProps({
  modelValue: { type: [String, Array], default: "" },
  options: { type: Array, default: () => [] },
  placeholder: { type: String, default: "请选择" },
  searchPlaceholder: { type: String, default: "输入搜索" },
  emptyText: { type: String, default: "无匹配选项" },
  searchable: { type: Boolean, default: true },
  clearable: { type: Boolean, default: true },
  optionColumns: { type: Number, default: 1 },
  menuTitle: { type: String, default: "" },
  textTrigger: { type: Boolean, default: false },
  showArrow: { type: Boolean, default: true },
  borderless: { type: Boolean, default: false },
  multiple: { type: Boolean, default: false },
  lockedValues: { type: Array, default: () => [] },
  lockedFirst: { type: Boolean, default: false },
  splitSelectedTypes: { type: Boolean, default: false },
  hierarchical: { type: Boolean, default: false },
  compact: { type: Boolean, default: false },
  disabled: { type: Boolean, default: false },
  readOnly: { type: Boolean, default: false },
  readOnlyEmptyText: { type: String, default: "暂无" },
  inputId: { type: String, default: "" },
  menuWidthClass: { type: String, default: "w-48" },
  menuLayer: { type: Number, default: 120 },
  alignRight: { type: Boolean, default: false },
  preferAbove: { type: Boolean, default: false },
  ariaLabel: { type: String, default: "详情字段选择" },
});

const emit = defineEmits(["change", "update:modelValue", "toggle-option"]);

const rootRef = ref(null);
const menuRef = ref(null);
const singleInputRef = ref(null);
const multiInputRef = ref(null);
const open = ref(false);
const query = ref("");
const activeIndex = ref(-1);
const menuStyle = ref({});
const collapsedOptions = ref(new Set());
const popupRole = computed(() => props.hierarchical ? "grid" : "listbox");
const controlId = useId();
const menuId = `${controlId}-detail-menu`;
let composing = false;

const normalizedOptions = computed(() => props.options.map((option) => {
  if (option && typeof option === "object") {
    const value = String(option.value ?? "").trim();
    const type = option.type === "department"
      ? "department"
      : option.type === "employee" ? "employee" : "";
    return {
      ...option,
      value,
      label: String(option.label ?? value).trim() || value,
      choiceLabel: String(option.choiceLabel ?? "").trim(),
      suffixLabel: String(option.suffixLabel ?? "").trim(),
      type,
      groupKey: String(option.groupKey ?? "").trim(),
      groupLabel: String(option.groupLabel ?? "").trim(),
      searchText: String(option.searchText ?? "").trim(),
      disabled: option.disabled === true || props.lockedValues.includes(value),
    };
  }
  const value = String(option ?? "").trim();
  return { value, label: value, type: "", groupKey: "", groupLabel: "", searchText: "" };
}).filter((option) => option.value));

const selectedValue = computed(() => (
  props.multiple ? "" : String(props.modelValue || "").trim()
));

const selectedValues = computed(() => (
  props.multiple
    ? [...new Set((Array.isArray(props.modelValue) ? props.modelValue : [])
      .map((value) => String(value || "").trim()).filter(Boolean))]
    : []
));

const selectedLabel = computed(() => (
  normalizedOptions.value.find((option) => option.value === selectedValue.value)?.label
  || selectedValue.value
));

function optionLabel(value) {
  const normalizedValue = String(value || "").trim();
  return normalizedOptions.value.find((option) => option.value === normalizedValue)?.label
    || normalizedValue;
}

function optionType(value) {
  const normalizedValue = String(value || "").trim();
  return normalizedOptions.value.find((option) => option.value === normalizedValue)?.type || "";
}

const displayedSelectedValues = computed(() => {
  if (!props.splitSelectedTypes) return selectedValues.value;
  const typeOrder = { department: 0, employee: 1 };
  return [...selectedValues.value].sort((left, right) => (
    (props.lockedFirst ? Number(props.lockedValues.includes(right)) - Number(props.lockedValues.includes(left)) : 0)
    || (typeOrder[optionType(left)] ?? 2) - (typeOrder[optionType(right)] ?? 2)
  ));
});

function startsEmployeeSelectionRow(value, index) {
  return props.splitSelectedTypes
    && index > 0
    && ((props.lockedFirst && props.lockedValues.includes(displayedSelectedValues.value[index - 1]) && !props.lockedValues.includes(value))
      || (optionType(value) === "employee" && optionType(displayedSelectedValues.value[index - 1]) !== "employee"));
}

const singleInputValue = computed(() => (
  open.value && props.searchable ? query.value : selectedLabel.value
));

const singlePlaceholder = computed(() => (
  open.value && selectedLabel.value ? selectedLabel.value : props.placeholder
));

const { filteredOptions: matchedOptions, loading: searching, error: searchError, retry: retrySearch } = useTaskDirectorySearch({
  options: normalizedOptions,
  query: () => props.searchable ? query.value : "",
  enabled: () => open.value && !props.disabled,
});

const filteredOptions = computed(() => {
  if (!props.hierarchical) return matchedOptions.value;
  const byKey = new Map(normalizedOptions.value.map((option) => [option.value, option]));
  const parents = (option) => {
    const result = [];
    let parent = option.parentValue;
    while (byKey.has(parent) && !result.includes(parent) && parent !== option.value) {
      result.push(parent);
      parent = byKey.get(parent).parentValue;
    }
    return result;
  };
  const visible = new Set(matchedOptions.value.flatMap((option) => [option.value, ...parents(option)]));
  const childParents = new Set(normalizedOptions.value.map((option) => option.parentValue).filter(Boolean));
  return normalizedOptions.value.filter((option) => visible.has(option.value)
    && (query.value.trim() || !parents(option).some((key) => collapsedOptions.value.has(key))))
    .map((option) => ({ ...option, depth: parents(option).length,
      hasChildren: childParents.has(option.value), expanded: Boolean(query.value.trim()) || !collapsedOptions.value.has(option.value) }));
});

function toggleOptionBranch(option) {
  if (query.value.trim()) return;
  const next = new Set(collapsedOptions.value);
  if (next.has(option.value)) next.delete(option.value);
  else next.add(option.value);
  collapsedOptions.value = next;
}

function toggleOptionScope(option) {
  if (props.disabled || option.disabled || searching.value || searchError.value) return;
  emit("toggle-option", option.value);
}

const filteredOptionGroups = computed(() => {
  const groups = [];
  const byKey = new Map();
  filteredOptions.value.forEach((option, flatIndex) => {
    const key = option.groupKey || "options";
    let group = byKey.get(key);
    if (!group) {
      group = { key, label: option.groupLabel, options: [] };
      byKey.set(key, group);
      groups.push(group);
    }
    group.options.push({ ...option, flatIndex });
  });
  return groups;
});

const activeOptionId = computed(() => (
  activeIndex.value >= 0 && filteredOptions.value[activeIndex.value]
    ? `${menuId}-option-${activeIndex.value}`
    : undefined
));

function emitValue(value) {
  emit("update:modelValue", value);
  emit("change", value);
}

async function openMenu() {
  if (props.disabled) return;
  if (!open.value) {
    query.value = "";
    resetActiveOption();
    open.value = true;
  }
  await nextTick();
  if (props.multiple) multiInputRef.value?.focus?.();
  else singleInputRef.value?.focus?.();
  updateMenuPosition();
}

function closeMenu() {
  open.value = false;
  query.value = "";
  activeIndex.value = -1;
  menuStyle.value = {};
}

function updateMenuPosition() {
  if (!open.value || !rootRef.value) return;
  const anchor = rootRef.value.getBoundingClientRect();
  const gap = 5;
  const viewportPadding = 8;
  const preferredHeight = 252;
  const spaceBelow = window.innerHeight - anchor.bottom - viewportPadding;
  const spaceAbove = anchor.top - viewportPadding;
  const openAbove = (props.preferAbove && spaceAbove > 160)
    || (spaceBelow < 160 && spaceAbove > spaceBelow);
  const availableSpace = openAbove ? spaceAbove : spaceBelow;
  const maxHeight = Math.max(100, Math.min(preferredHeight, availableSpace - gap));
  const compactTextMenu = props.textTrigger || props.optionColumns > 1;
  const menuHeight = compactTextMenu
    ? Math.min(maxHeight, menuRef.value?.scrollHeight || maxHeight) : maxHeight;
  const style = {
    zIndex: props.menuLayer,
    top: `${Math.max(viewportPadding, openAbove ? anchor.top - menuHeight - gap : anchor.bottom + gap)}px`,
    maxHeight: `${maxHeight}px`,
  };

  if (props.alignRight) {
    style.right = `${Math.max(viewportPadding, window.innerWidth - anchor.right)}px`;
  } else {
    const left = compactTextMenu
      ? Math.min(anchor.left, window.innerWidth - (menuRef.value?.offsetWidth || anchor.width) - viewportPadding)
      : anchor.left;
    style.left = `${Math.max(viewportPadding, left)}px`;
  }
  if (props.menuWidthClass.split(/\s+/).includes("w-full")) {
    style.width = `${Math.min(anchor.width, window.innerWidth - viewportPadding * 2)}px`;
  }
  menuStyle.value = style;
}

function isSelected(value) {
  if (props.hierarchical && normalizedOptions.value.find((option) => option.value === value)?.inherited) return true;
  return props.multiple
    ? selectedValues.value.includes(value)
    : selectedValue.value === value;
}

function optionElement(index) {
  return menuRef.value?.querySelector?.(`[data-option-index="${index}"]`);
}

function revealActiveOption() {
  nextTick(() => optionElement(activeIndex.value)?.scrollIntoView?.({ block: "nearest" }));
}

function resetActiveOption() {
  const selectedIndex = !props.searchable && !props.multiple
    ? filteredOptions.value.findIndex((option) => !option.disabled && isSelected(option.value)) : -1;
  activeIndex.value = selectedIndex >= 0 ? selectedIndex
    : filteredOptions.value.findIndex((option) => !option.disabled);
  revealActiveOption();
}

function moveActiveOption(offset) {
  const count = filteredOptions.value.length;
  if (!count) {
    activeIndex.value = -1;
    return;
  }
  const current = activeIndex.value < 0 ? 0 : activeIndex.value;
  const candidate = ((current + offset) % count + count) % count;
  activeIndex.value = -1;
  for (let step = 0; step < count; step += 1) {
    const index = ((candidate + step * Math.sign(offset)) % count + count) % count;
    if (!filteredOptions.value[index].disabled) {
      activeIndex.value = index;
      break;
    }
  }
  revealActiveOption();
}

function selectOption(option) {
  if (props.disabled || searching.value || searchError.value || !option?.value || option.disabled) return;
  if (!props.multiple) {
    emitValue(option.value);
    closeMenu();
    return;
  }

  const next = new Set(selectedValues.value);
  if (next.has(option.value)) next.delete(option.value);
  else next.add(option.value);
  emitValue([...next]);
  query.value = "";
  resetActiveOption();
  nextTick(() => multiInputRef.value?.focus?.());
}

function removeChoice(value) {
  if (props.disabled || props.lockedValues.includes(value)) return;
  emitValue(selectedValues.value.filter((item) => item !== value));
  nextTick(() => multiInputRef.value?.focus?.());
}

function clearSingleChoice() {
  if (props.disabled) return;
  emitValue("");
}

function handleSingleInput(event) {
  if (props.disabled) return;
  query.value = event.target.value;
  if (!open.value) {
    open.value = true;
    nextTick(updateMenuPosition);
  }
  resetActiveOption();
}

function handleMultiInput(event) {
  if (props.disabled) return;
  query.value = event.target.value;
  if (!open.value) {
    open.value = true;
    nextTick(updateMenuPosition);
  }
  resetActiveOption();
}

function handlePickerKeydown(event) {
  // Once the menu has closed, let Escape reach the owning dialog and its
  // unsaved-change guard instead of trapping the user in this input.
  if (event.key === "Escape" && !open.value) return;
  event.stopPropagation();
  if (composing || event.isComposing || event.keyCode === 229) return;

  if (!open.value) {
    if (["Enter", "ArrowDown", "ArrowUp", "Home", "End"].includes(event.key) || (props.textTrigger && event.key === " ")) {
      event.preventDefault();
      openMenu();
    }
    return;
  }

  if (event.key === "ArrowDown") {
    event.preventDefault();
    moveActiveOption(props.optionColumns);
    return;
  }
  if (event.key === "ArrowUp") {
    event.preventDefault();
    moveActiveOption(-props.optionColumns);
    return;
  }
  if (props.optionColumns > 1 && ["ArrowLeft", "ArrowRight"].includes(event.key)) {
    event.preventDefault();
    moveActiveOption(event.key === "ArrowRight" ? 1 : -1);
    return;
  }
  if (event.key === "Home" || event.key === "End") {
    event.preventDefault();
    activeIndex.value = event.key === "Home"
      ? filteredOptions.value.findIndex((option) => !option.disabled)
      : filteredOptions.value.findLastIndex((option) => !option.disabled);
    revealActiveOption();
    return;
  }
  if (event.key === "Enter" || (props.textTrigger && event.key === " ")) {
    event.preventDefault();
    const option = filteredOptions.value[activeIndex.value];
    if (option) selectOption(option);
    return;
  }
  if (event.key === "Escape") {
    event.preventDefault();
    closeMenu();
  }
}

function handleCompositionStart() {
  composing = true;
}

function handleCompositionEnd() {
  composing = false;
}

function handleDocumentPointerDown(event) {
  if (
    open.value
    && !rootRef.value?.contains(event.target)
    && !menuRef.value?.contains(event.target)
  ) closeMenu();
}

function handlePermissionFocus(event) {
  if (props.hierarchical) handleDocumentPointerDown(event);
}

function handleMenuKeydown(event) {
  if (!props.hierarchical || event.key !== "Tab") return;
  const controls = [...menuRef.value.querySelectorAll('button:not([disabled]), input:not([disabled])')]
    .filter((element) => element.getClientRects().length);
  if ((!event.shiftKey && event.target === controls.at(-1)) || (event.shiftKey && event.target === controls[0])) {
    event.preventDefault();
    (props.multiple ? multiInputRef.value : singleInputRef.value)?.focus();
  }
}

function handleDocumentKeydown(event) {
  if (!open.value) return;
  if (event.key === "Escape") {
    event.preventDefault();
    // The picker is often rendered inside PlatformDetailDrawer. Consume the
    // first Escape here so it closes only the open listbox; a later Escape can
    // still reach the drawer once the picker menu is closed.
    event.stopPropagation();
    if (props.multiple) multiInputRef.value?.focus?.();
    else singleInputRef.value?.focus?.();
    closeMenu();
  }
}

onMounted(() => {
  document.addEventListener("pointerdown", handleDocumentPointerDown, true);
  document.addEventListener("focusin", handlePermissionFocus);
  document.addEventListener("keydown", handleDocumentKeydown);
  window.addEventListener("resize", updateMenuPosition);
  window.addEventListener("scroll", updateMenuPosition, true);
});

onBeforeUnmount(() => {
  document.removeEventListener("pointerdown", handleDocumentPointerDown, true);
  document.removeEventListener("focusin", handlePermissionFocus);
  document.removeEventListener("keydown", handleDocumentKeydown);
  window.removeEventListener("resize", updateMenuPosition);
  window.removeEventListener("scroll", updateMenuPosition, true);
});

watch(() => props.disabled, (disabled) => {
  if (disabled) closeMenu();
});

watch(() => props.readOnly, (readOnly) => {
  if (readOnly) closeMenu();
});

watch(filteredOptions, () => {
  if (open.value) resetActiveOption();
});

defineExpose({ close: closeMenu, open: openMenu });
</script>

<template>
  <div
    ref="rootRef"
    class="starter-detail-picker relative min-w-0"
    :class="{ 'is-disabled': disabled, 'is-compact': compact, 'is-read-only': readOnly, 'is-borderless': borderless }"
    @mousedown.stop
    @click.stop
  >
    <div
      v-if="readOnly"
      class="starter-detail-read-only min-h-[34px] w-full"
      :class="{ 'has-split-selected-types': multiple && splitSelectedTypes }"
      role="group"
      :aria-label="ariaLabel"
    >
      <template v-if="multiple">
        <template v-for="(value, index) in displayedSelectedValues" :key="value">
          <span v-if="startsEmployeeSelectionRow(value, index)" class="starter-detail-chip-row-break" aria-hidden="true" />
          <span
            class="starter-detail-chip"
            :class="optionType(value) ? `is-${optionType(value)}` : undefined"
            :aria-label="`${optionType(value) === 'department' ? '部门' : optionType(value) === 'employee' ? '人员' : '选项'}：${optionLabel(value)}`"
          >
            <Building2 v-if="optionType(value) === 'department'" class="starter-detail-chip-type-icon" :size="12" aria-hidden="true" />
            <UserRound v-else-if="optionType(value) === 'employee'" class="starter-detail-chip-type-icon" :size="12" aria-hidden="true" />
            <span class="truncate">{{ optionLabel(value) }}</span>
          </span>
        </template>
        <span v-if="!displayedSelectedValues.length" class="starter-detail-read-only-empty">{{ readOnlyEmptyText }}</span>
      </template>
      <span v-else :class="{ 'starter-detail-read-only-empty': !selectedLabel }">{{ selectedLabel || readOnlyEmptyText }}</span>
    </div>

    <template v-else>
    <div
      v-if="!multiple"
      class="starter-detail-combo h-8 w-full"
      :class="{ 'is-active': selectedValue, 'is-open': open }"
      :aria-expanded="open"
      :aria-haspopup="popupRole"
      :aria-controls="menuId"
    >
      <button
        v-if="textTrigger"
        ref="singleInputRef"
        type="button"
        class="starter-detail-text-trigger"
        role="combobox"
        aria-autocomplete="none"
        :aria-label="ariaLabel"
        :disabled="disabled"
        :aria-haspopup="popupRole"
        :aria-expanded="open"
        :aria-controls="menuId"
        :aria-activedescendant="activeOptionId"
        @click="openMenu"
        @keydown="handlePickerKeydown"
      >{{ selectedLabel || placeholder }}</button>
      <input
        v-else
        ref="singleInputRef"
        :id="inputId || undefined"
        :value="singleInputValue"
        class="starter-detail-combo-input"
        :placeholder="singlePlaceholder"
        :aria-label="ariaLabel"
        :disabled="disabled"
        :readonly="!searchable"
        role="combobox"
        :aria-autocomplete="searchable ? 'list' : 'none'"
        :aria-haspopup="popupRole"
        :aria-expanded="open"
        :aria-controls="menuId"
        :aria-activedescendant="activeOptionId"
        autocomplete="off"
        @focus="openMenu"
        @input="handleSingleInput"
        @click="openMenu"
        @keydown="handlePickerKeydown"
        @compositionstart="handleCompositionStart"
        @compositionend="handleCompositionEnd"
      />
      <button
        v-if="selectedValue && clearable"
        type="button"
        class="starter-detail-combo-clear"
        :aria-label="`清空${ariaLabel}`"
        :disabled="disabled"
        @mousedown.prevent
        @click.stop="clearSingleChoice"
      >
        <X class="h-3.5 w-3.5" />
      </button>
      <ChevronDown v-if="!clearable && showArrow" class="starter-detail-combo-arrow" :size="14" aria-hidden="true" />
    </div>

    <div
      v-else
      class="starter-detail-multi-trigger min-h-[34px] w-full"
      :class="{ 'is-active': selectedValues.length, 'is-open': open, 'is-empty': !selectedValues.length, 'has-split-selected-types': splitSelectedTypes }"
      role="button"
      :tabindex="disabled ? -1 : 0"
      :aria-expanded="open"
      :aria-disabled="disabled ? 'true' : undefined"
      :aria-haspopup="popupRole"
      :aria-controls="menuId"
      :aria-label="ariaLabel"
      @click="openMenu"
      @keydown.enter.self.prevent="openMenu"
      @keydown.space.self.prevent="openMenu"
    >
      <template v-for="(value, index) in displayedSelectedValues" :key="value">
        <span v-if="startsEmployeeSelectionRow(value, index)" class="starter-detail-chip-row-break" aria-hidden="true" />
        <span
          class="starter-detail-chip"
          :class="optionType(value) ? `is-${optionType(value)}` : undefined"
        >
          <Building2 v-if="optionType(value) === 'department'" class="starter-detail-chip-type-icon" :size="12" aria-hidden="true" />
          <UserRound v-else-if="optionType(value) === 'employee'" class="starter-detail-chip-type-icon" :size="12" aria-hidden="true" />
          <span class="truncate">{{ optionLabel(value) }}</span>
          <button
            v-if="!lockedValues.includes(value)"
            type="button"
            class="starter-detail-chip-remove"
            :aria-label="`移除${optionType(value) === 'department' ? '部门' : optionType(value) === 'employee' ? '人员' : ''}${optionLabel(value)}`"
            :disabled="disabled"
            @click.stop="removeChoice(value)"
          >
            <X class="h-3 w-3" />
          </button>
        </span>
      </template>
      <input
        ref="multiInputRef"
        :id="inputId || undefined"
        :value="query"
        class="starter-detail-multi-search"
        :placeholder="selectedValues.length ? searchPlaceholder : placeholder"
        :aria-label="searchPlaceholder"
        :disabled="disabled"
        role="combobox"
        aria-autocomplete="list"
        :aria-haspopup="popupRole"
        :aria-expanded="open"
        :aria-controls="menuId"
        :aria-activedescendant="activeOptionId"
        autocomplete="off"
        @focus="openMenu"
        @input="handleMultiInput"
        @click.stop="openMenu"
        @keydown="handlePickerKeydown"
        @compositionstart="handleCompositionStart"
        @compositionend="handleCompositionEnd"
      />
    </div>

    <Teleport to="body">
      <div
        v-if="open"
        ref="menuRef"
        class="starter-detail-select-menu"
        :class="[menuWidthClass, { 'is-grid': optionColumns > 1 }]"
        :style="[menuStyle, { '--picker-option-columns': optionColumns }]"
        @keydown="handleMenuKeydown"
      >
        <div v-if="menuTitle" class="starter-detail-select-heading">{{ menuTitle }}</div>
        <div :id="menuId" :role="popupRole" :aria-label="ariaLabel" :aria-busy="searching" :aria-multiselectable="multiple ? 'true' : undefined">
        <div
          v-for="(group, groupIndex) in filteredOptionGroups"
          :key="group.key"
          class="starter-detail-select-group"
          :role="hierarchical ? 'rowgroup' : 'group'"
          :aria-labelledby="group.label ? `${menuId}-group-${groupIndex}` : undefined"
        >
          <div
            v-if="group.label"
            :id="`${menuId}-group-${groupIndex}`"
            class="starter-detail-select-group-label"
            :role="hierarchical ? 'row' : undefined"
          ><span :role="hierarchical ? 'columnheader' : undefined">{{ group.label }}</span></div>
          <div v-for="option in group.options" :key="option.value"
            :role="hierarchical ? 'row' : 'presentation'"
            :class="hierarchical ? 'starter-detail-option-row' : 'contents'"
            :aria-selected="hierarchical ? isSelected(option.value) : undefined"
            :style="hierarchical ? { paddingLeft: `${option.depth * 12}px` } : undefined">
          <span v-if="hierarchical && option.type === 'department'" role="gridcell" class="starter-detail-branch-cell">
            <button v-if="option.hasChildren" type="button" class="starter-detail-branch-toggle"
              :aria-label="`${option.expanded ? '收起' : '展开'}${option.choiceLabel || option.label}`"
              :aria-expanded="option.expanded" :disabled="Boolean(query.trim())"
              @mousedown.prevent @click="toggleOptionBranch(option)">
              <ChevronDown :size="12" :style="{ transform: option.expanded ? undefined : 'rotate(-90deg)' }" />
            </button>
          </span>
          <button
            :id="`${menuId}-option-${option.flatIndex}`"
            :key="option.value"
            type="button"
            class="starter-detail-select-option justify-start"
            :class="{
              'is-selected': isSelected(option.value),
              'is-highlighted': option.flatIndex === activeIndex,
              'is-department': option.type === 'department',
              'is-employee': option.type === 'employee',
              'is-disabled': option.disabled,
            }"
            :role="hierarchical ? 'gridcell' : 'option'"
            :aria-label="hierarchical ? option.choiceLabel || option.label : undefined"
            :tabindex="hierarchical ? 0 : -1"
            :aria-selected="isSelected(option.value)"
            :disabled="option.disabled"
            :aria-disabled="option.disabled ? 'true' : undefined"
            :data-option-index="option.flatIndex"
            :data-option-type="option.type || undefined"
            @mouseenter="!option.disabled && (activeIndex = option.flatIndex)"
            @mousedown.prevent
            @click="selectOption(option)"
          >
            <span v-if="multiple" class="starter-detail-option-check" :class="{ 'is-checked': isSelected(option.value) }">
              <Check class="h-3 w-3" />
            </span>
            <Building2 v-if="option.type === 'department'" class="starter-detail-option-type-icon" :size="13" aria-hidden="true" />
            <UserRound v-else-if="option.type === 'employee'" class="starter-detail-option-type-icon" :size="13" aria-hidden="true" />
            <span class="min-w-0 flex-1 truncate text-left">{{ option.choiceLabel || option.label }}</span>
            <span v-if="option.suffixLabel" class="starter-detail-option-suffix">{{ option.suffixLabel }}</span>
          </button>
          <label v-if="hierarchical && option.toggleLabel" role="gridcell" class="starter-detail-scope-toggle"
            :class="{ 'is-disabled': option.disabled }">
            <input type="checkbox" :checked="option.toggleChecked" :disabled="disabled || option.disabled"
              :aria-label="`${option.choiceLabel || option.label}：${option.toggleLabel}`"
              @change="toggleOptionScope(option)" />
            <span>{{ option.toggleLabel }}</span>
          </label>
          </div>
        </div>
        <div v-if="searching" class="starter-detail-select-empty" role="status">搜索中…</div>
        <button v-else-if="searchError" type="button" class="starter-detail-select-option" @mousedown.prevent @click="retrySearch">{{ searchError }}</button>
        <div v-else-if="!filteredOptions.length" class="starter-detail-select-empty" role="status">
          {{ emptyText }}
        </div>
        </div>
      </div>
    </Teleport>
    </template>
  </div>
</template>

<style scoped>
.starter-detail-option-row { display: flex; align-items: center; min-width: 0; }
.starter-detail-option-row > .starter-detail-select-option { flex: 1; min-width: 0; width: auto; }
.starter-detail-branch-cell { display: flex; width: 18px; flex: 0 0 18px; }
.starter-detail-branch-toggle { display: inline-flex; align-items: center; justify-content: center; width: 18px; height: 28px; border: 0; background: transparent; color: #64748b; cursor: pointer; }
.starter-detail-scope-toggle { display: inline-flex; align-items: center; gap: 4px; flex-shrink: 0; padding: 6px; color: #64748b; font-size: 12px; cursor: pointer; white-space: nowrap; }
.starter-detail-scope-toggle input { margin: 0; width: 13px; height: 13px; accent-color: #2563eb; }
.starter-detail-scope-toggle.is-disabled { opacity: .55; cursor: default; }
.starter-detail-option-row:has(.is-selected) { background: #eff6ff; }
.starter-detail-option-row :focus-visible { outline: 2px solid #93c5fd; outline-offset: -2px; }
.starter-detail-combo,
.starter-detail-multi-trigger {
  appearance: none;
  border: 1px solid #e5e7eb;
  border-radius: 6px;
  background-color: #ffffff;
  color: #334155;
  box-shadow: inset 0 1px 2px rgb(15 23 42 / 3%);
  transition: border-color 160ms ease, background-color 160ms ease, color 160ms ease, box-shadow 160ms ease;
}

.starter-detail-combo {
  display: flex;
  min-width: 0;
  align-items: center;
  overflow: visible;
}

.starter-detail-multi-trigger {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 6px;
  background-color: #ffffff;
  padding: 4px 8px;
  cursor: pointer;
}

.starter-detail-read-only {
  display: flex;
  min-width: 0;
  align-items: center;
  gap: 6px;
  border: 1px solid #e5e7eb;
  border-radius: 6px;
  background-color: #ffffff;
  padding: 4px 8px;
  color: #334155;
}

.starter-detail-read-only.has-split-selected-types {
  flex-wrap: wrap;
  align-content: center;
  column-gap: 6px;
  row-gap: 0;
}

.starter-detail-read-only-empty {
  color: #94a3b8;
  font-size: 12px;
  font-weight: 600;
  line-height: 24px;
}

.starter-detail-multi-trigger.has-split-selected-types {
  flex-wrap: wrap;
  align-content: center;
  column-gap: 6px;
  row-gap: 0;
}

.starter-detail-chip-row-break {
  width: 0;
  height: 0;
  flex: 0 0 100%;
}

.starter-detail-chip-row-break ~ .starter-detail-chip,
.starter-detail-chip-row-break ~ .starter-detail-multi-search,
.starter-detail-chip-row-break ~ .starter-detail-read-only-empty {
  margin-top: 4px;
}

.starter-detail-picker.is-compact .starter-detail-multi-trigger {
  box-sizing: border-box;
  height: 32px;
  min-height: 32px;
  flex-wrap: nowrap;
  gap: 4px;
  overflow-x: auto;
  overflow-y: hidden;
  padding: 3px 7px;
  scrollbar-width: none;
}

.starter-detail-picker.is-compact .starter-detail-multi-trigger::-webkit-scrollbar {
  display: none;
}

.starter-detail-combo-input,
.starter-detail-multi-search {
  min-width: 0;
  flex: 1;
  border: 0;
  background: transparent;
  color: #0f172a;
  font-size: 13px;
  font-weight: 700;
  outline: none;
}

.starter-detail-combo-input {
  height: 100%;
  padding: 0 6px 0 10px;
  text-align: left;
}

.starter-detail-multi-search {
  width: 8rem;
  height: 24px;
  padding: 0 2px;
}

.starter-detail-picker.is-compact .starter-detail-multi-search {
  width: 72px;
  height: 22px;
  flex: 0 0 72px;
}

.starter-detail-picker.is-compact .starter-detail-multi-trigger.is-empty .starter-detail-multi-search {
  width: auto;
  flex: 1;
}

.starter-detail-combo-input::placeholder,
.starter-detail-multi-search::placeholder {
  color: #94a3b8;
  font-weight: 600;
}

.starter-detail-combo-clear {
  display: inline-flex;
  width: 24px;
  height: 100%;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  border-radius: 5px;
  color: #94a3b8;
  transition: background-color 140ms ease, color 140ms ease;
}

.starter-detail-combo-clear:hover {
  background-color: #fef2f2;
  color: #ef4444;
}

.starter-detail-combo:hover,
.starter-detail-multi-trigger:hover {
  border-color: #bfdbfe;
  background-color: #ffffff;
  box-shadow: 0 1px 4px rgb(15 23 42 / 6%);
}

.starter-detail-combo:focus-within,
.starter-detail-combo.is-open,
.starter-detail-multi-trigger:focus,
.starter-detail-multi-trigger.is-open {
  border-color: #60a5fa;
  background-color: #ffffff;
  box-shadow: 0 0 0 2px rgb(96 165 250 / 16%);
  outline: none;
}

.starter-detail-combo.is-active,
.starter-detail-multi-trigger.is-active {
  border-color: #bfdbfe;
  background-color: #ffffff;
  color: #2563eb;
  font-weight: 700;
}

.starter-detail-combo.is-active .starter-detail-combo-input {
  color: #2563eb;
}

.starter-detail-picker.is-borderless .starter-detail-combo {
  border: 0;
  background: transparent;
  box-shadow: none;
}

.starter-detail-text-trigger {
  height: 100%;
  border-radius: 4px;
  padding: 0 6px;
  color: var(--task-primary);
  cursor: pointer;
}

.starter-detail-text-trigger:hover,
.starter-detail-text-trigger[aria-expanded="true"] {
  background: var(--task-primary-soft);
}

.starter-detail-text-trigger:focus-visible {
  outline: 2px solid var(--task-primary);
  outline-offset: 2px;
}

.starter-detail-select-menu.is-grid {
  --picker-option-gap: 4px;
  --picker-option-height: 32px;
  padding: 6px;
}

.is-grid .starter-detail-select-group {
  display: grid;
  grid-template-columns: repeat(var(--picker-option-columns), minmax(0, 1fr));
  gap: var(--picker-option-gap);
}

.is-grid .starter-detail-select-option {
  min-height: var(--picker-option-height);
  margin: 0;
  font-size: 13px;
  font-weight: 500;
}

.is-grid .starter-detail-select-option span {
  text-align: center;
}

.starter-detail-select-heading {
  display: flex;
  align-items: center;
  min-height: 30px;
  margin-bottom: 6px;
  padding: 0 4px 6px;
  border-bottom: 1px solid var(--task-border);
  color: var(--task-muted);
  font-size: 12px;
  font-weight: 500;
}

.starter-detail-picker.is-disabled {
  opacity: 0.52;
}

.starter-detail-picker.is-disabled .starter-detail-combo,
.starter-detail-picker.is-disabled .starter-detail-multi-trigger {
  cursor: not-allowed;
  pointer-events: none;
}

.starter-detail-field-label {
  color: #94a3b8;
  font-size: 12px;
  font-weight: 600;
  line-height: 16px;
}

.starter-detail-bubble-row {
  display: flex;
  min-width: 0;
  flex-direction: column;
  align-items: flex-start;
  gap: 4px;
}

.starter-detail-bubble-label {
  display: block;
  flex-shrink: 0;
  padding-top: 0;
  white-space: nowrap;
}

.starter-detail-bubble-list {
  display: flex;
  min-width: 0;
  width: 100%;
  flex: none;
  flex-wrap: wrap;
  gap: 5px;
  max-height: 26px;
  overflow-x: auto;
  overflow-y: hidden;
  padding: 1px 0;
  scrollbar-width: thin;
}

.starter-detail-bubble-list.is-multiple {
  max-height: 72px;
  overflow-y: auto;
}

.starter-detail-bubble {
  display: inline-flex;
  min-height: 24px;
  flex-shrink: 0;
  align-items: center;
  border: 1px solid #dbeafe;
  border-radius: 5px;
  background: #eff6ff;
  padding: 2px 8px;
  color: #2563eb;
  font-size: 11px;
  font-weight: 700;
  line-height: 16px;
  white-space: nowrap;
  transition: border-color 140ms ease, background-color 140ms ease, color 140ms ease, box-shadow 140ms ease;
}

.starter-detail-bubble:not(.is-selected) {
  border-color: #e2e8f0;
  background: #ffffff;
  color: #64748b;
}

.starter-detail-bubble:hover {
  border-color: #93c5fd;
  background: #dbeafe;
  color: #1d4ed8;
}

.starter-detail-bubble.is-selected {
  border-color: #2563eb;
  background: #2563eb;
  color: #ffffff;
  box-shadow: 0 2px 6px rgb(37 99 235 / 18%);
}

.starter-detail-select-menu {
  position: fixed;
  z-index: 120;
  max-height: 252px;
  max-width: calc(100vw - 16px);
  overflow-y: auto;
  border: 1px solid rgb(226 232 240 / 95%);
  border-radius: 8px;
  background: rgb(255 255 255 / 98%);
  padding: 4px;
  box-shadow: 0 12px 30px rgb(15 23 42 / 16%), 0 2px 8px rgb(15 23 42 / 6%);
  backdrop-filter: blur(8px);
}

.starter-detail-select-group + .starter-detail-select-group {
  margin-top: 3px;
  border-top: 1px solid #f1f5f9;
  padding-top: 3px;
}

.starter-detail-select-group-label {
  padding: 3px 8px 2px;
  color: #94a3b8;
  font-size: 10px;
  font-weight: 600;
  line-height: 16px;
}

.starter-detail-select-option {
  display: flex;
  width: 100%;
  min-width: 0;
  align-items: center;
  gap: 7px;
  border-radius: 5px;
  padding: 6px 8px;
  color: #475569;
  font-size: 12px;
  font-weight: 600;
  line-height: 1.15;
  transition: background-color 140ms ease, color 140ms ease;
}

.starter-detail-option-suffix {
  flex-shrink: 0;
  margin-left: auto;
  font-weight: 400;
  font-variant-numeric: tabular-nums;
  text-align: right;
  white-space: nowrap;
}

.starter-detail-select-option:hover {
  background-color: #eff6ff;
  color: #1d4ed8;
}

.starter-detail-select-option.is-highlighted:not(.is-selected) {
  background-color: #eff6ff;
  color: #1d4ed8;
  box-shadow: inset 0 0 0 1px #bfdbfe;
}

.starter-detail-select-option.is-selected {
  background-color: #2563eb;
  color: #ffffff;
  box-shadow: 0 4px 10px rgb(37 99 235 / 22%);
}

.starter-detail-select-option.is-disabled {
  background: transparent;
  color: var(--task-muted);
  opacity: 0.45;
  box-shadow: none;
  cursor: default;
}

.starter-detail-option-type-icon {
  flex: 0 0 auto;
  color: #2563eb;
}

.starter-detail-select-option.is-department:not(.is-selected) .starter-detail-option-type-icon {
  color: #c2410c;
}

.starter-detail-select-option.is-selected .starter-detail-option-type-icon {
  color: currentColor;
}

.starter-detail-select-option.is-selected.is-department {
  background-color: #f97316;
  box-shadow: 0 4px 10px rgb(249 115 22 / 20%);
}

.starter-detail-option-check {
  display: inline-flex;
  width: 15px;
  height: 15px;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  border: 1px solid #cbd5e1;
  border-radius: 4px;
  background-color: #ffffff;
  color: transparent;
}

.starter-detail-option-check.is-checked {
  border-color: #2563eb;
  background-color: #2563eb;
  color: #ffffff;
}

.starter-detail-select-option.is-selected .starter-detail-option-check.is-checked {
  border-color: #ffffff;
  background-color: rgb(255 255 255 / 14%);
}

.starter-detail-chip {
  display: inline-flex;
  max-width: 100%;
  align-items: center;
  gap: 4px;
  border: 1px solid #dbeafe;
  border-radius: 6px;
  background-color: #eff6ff;
  padding: 2px 6px;
  color: #2563eb;
  font-size: 12px;
  font-weight: 700;
  line-height: 18px;
}

.starter-detail-chip.is-department {
  border-color: #fed7aa;
  background-color: #fff7ed;
  color: #c2410c;
}

.starter-detail-chip-type-icon {
  flex: 0 0 auto;
}

.starter-detail-chip.is-department .starter-detail-chip-remove {
  color: #fb923c;
}

.starter-detail-chip.is-department .starter-detail-chip-remove:hover {
  background-color: #ffedd5;
  color: #c2410c;
}

.starter-detail-picker.is-compact .starter-detail-chip {
  max-width: 9rem;
  flex: 0 0 auto;
  padding: 1px 5px;
  line-height: 16px;
}

.starter-detail-chip-remove {
  display: inline-flex;
  width: 16px;
  height: 16px;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  border-radius: 4px;
  color: #60a5fa;
}

.starter-detail-chip-remove:hover {
  background-color: #dbeafe;
  color: #1d4ed8;
}

.starter-detail-select-empty {
  padding: 10px 4px 8px;
  color: #94a3b8;
  text-align: center;
  font-size: 12px;
  font-weight: 600;
}
</style>
