<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from "vue";
import { Check, X } from "@lucide/vue";

const props = defineProps({
  modelValue: { type: [String, Array], default: "" },
  options: { type: Array, default: () => [] },
  placeholder: { type: String, default: "请选择" },
  searchPlaceholder: { type: String, default: "输入搜索" },
  emptyText: { type: String, default: "无匹配选项" },
  searchable: { type: Boolean, default: true },
  multiple: { type: Boolean, default: false },
  menuWidthClass: { type: String, default: "w-48" },
  alignRight: { type: Boolean, default: false },
  ariaLabel: { type: String, default: "详情字段选择" },
  required: { type: Boolean, default: false },
  invalid: { type: Boolean, default: false },
  describedBy: { type: String, default: "" },
  disabled: { type: Boolean, default: false },
});

const emit = defineEmits(["change", "update:modelValue"]);

const rootRef = ref(null);
const menuRef = ref(null);
const singleInputRef = ref(null);
const multiInputRef = ref(null);
const open = ref(false);
const query = ref("");
const menuStyle = ref({});
const controlId = useId();
const menuId = `${controlId}-detail-menu`;
const activeIndex = ref(0);
const optionId = (index) => `${controlId}-detail-option-${index}`;
let restoringFocus = false;

const normalizedOptions = computed(() => props.options.map((option) => {
  if (option && typeof option === "object") {
    const value = String(option.value ?? "").trim();
    return { value, label: String(option.label ?? value).trim() || value };
  }
  const value = String(option ?? "").trim();
  return { value, label: value };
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

const singleInputValue = computed(() => (
  open.value ? query.value : selectedLabel.value
));

const singlePlaceholder = computed(() => (
  open.value && selectedLabel.value ? selectedLabel.value : props.placeholder
));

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

async function openMenu() {
  if (props.disabled || restoringFocus) return;
  if (!open.value) {
    query.value = "";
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
  const openAbove = spaceBelow < 160 && spaceAbove > spaceBelow;
  const availableSpace = openAbove ? spaceAbove : spaceBelow;
  const maxHeight = Math.max(0, Math.min(preferredHeight, availableSpace - gap));
  const width = Math.min(props.menuWidthClass.split(/\s+/).includes("w-full") ? anchor.width : (menuRef.value?.offsetWidth || 192), window.innerWidth - viewportPadding * 2);
  const style = {
    top: openAbove ? "auto" : `${Math.max(viewportPadding, anchor.bottom + gap)}px`,
    bottom: openAbove ? `${window.innerHeight - anchor.top + gap}px` : "auto",
    maxHeight: `${maxHeight}px`,
    left: `${Math.max(viewportPadding, Math.min(props.alignRight ? anchor.right - width : anchor.left, window.innerWidth - width - viewportPadding))}px`,
    width: `${width}px`,
    zIndex: rootRef.value.closest('[aria-modal="true"]') ? "var(--mj-layer-dialog-menu)" : "var(--mj-layer-menu)",
  };

  if (props.menuWidthClass.split(/\s+/).includes("w-full")) {
    style.width = `${Math.min(anchor.width, window.innerWidth - viewportPadding * 2)}px`;
  }
  menuStyle.value = style;
}

function isSelected(value) {
  return props.multiple
    ? selectedValues.value.includes(value)
    : selectedValue.value === value;
}

function selectOption(option) {
  if (!option?.value || props.disabled) return;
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
  nextTick(() => multiInputRef.value?.focus?.());
}

function removeChoice(value) {
  if (props.disabled) return;
  emitValue(selectedValues.value.filter((item) => item !== value));
  nextTick(() => multiInputRef.value?.focus?.());
}

function clearSingleChoice() {
  if (props.disabled) return;
  emitValue("");
}

function handleSingleInput(event) {
  query.value = event.target.value;
  if (!open.value) open.value = true;
}

function handleMultiInput(event) {
  query.value = event.target.value;
  if (!open.value) open.value = true;
}

function handleDocumentPointerDown(event) {
  if (
    open.value
    && !rootRef.value?.contains(event.target)
    && !menuRef.value?.contains(event.target)
  ) closeMenu();
}

function handleDocumentKeydown(event) {
  if (!open.value || (!rootRef.value?.contains(event.target) && !menuRef.value?.contains(event.target))) return;
  if (event.key === "Escape") {
    event.preventDefault();
    event.stopImmediatePropagation();
    closeMenu();
    restoringFocus = true;
    if (props.multiple) multiInputRef.value?.focus?.();
    else singleInputRef.value?.focus?.();
    restoringFocus = false;
    return;
  }
  if (!["ArrowDown", "ArrowUp", "Home", "End", "Enter"].includes(event.key)) return;
  event.preventDefault();
  event.stopPropagation();
  const count = filteredOptions.value.length;
  if (!count) return;
  if (event.key === "Enter") selectOption(filteredOptions.value[activeIndex.value]);
  else if (event.key === "Home") activeIndex.value = 0;
  else if (event.key === "End") activeIndex.value = count - 1;
  else activeIndex.value = (activeIndex.value + (event.key === "ArrowDown" ? 1 : -1) + count) % count;
}

watch(query, () => { activeIndex.value = 0; });
watch(activeIndex, async () => { await nextTick(); document.getElementById(optionId(activeIndex.value))?.scrollIntoView({ block: "nearest" }); });
watch(() => props.disabled, (disabled) => { if (disabled) closeMenu(); });

onMounted(() => {
  document.addEventListener("pointerdown", handleDocumentPointerDown, true);
  document.addEventListener("keydown", handleDocumentKeydown, true);
  document.addEventListener("focusin", handleDocumentPointerDown, true);
  window.addEventListener("resize", updateMenuPosition);
  window.addEventListener("scroll", updateMenuPosition, true);
});

onBeforeUnmount(() => {
  document.removeEventListener("pointerdown", handleDocumentPointerDown, true);
  document.removeEventListener("keydown", handleDocumentKeydown, true);
  document.removeEventListener("focusin", handleDocumentPointerDown, true);
  window.removeEventListener("resize", updateMenuPosition);
  window.removeEventListener("scroll", updateMenuPosition, true);
});
</script>

<template>
  <div ref="rootRef" class="app-detail-picker relative min-w-0" @mousedown.stop @click.stop>
    <div
      v-if="!multiple"
      class="app-detail-combo h-8 w-full"
      :class="{ 'is-active': selectedValue, 'is-open': open, 'is-invalid': invalid }"
      :aria-expanded="open"
      aria-haspopup="listbox"
      :aria-controls="menuId"
    >
      <input
        ref="singleInputRef"
        :value="singleInputValue"
        class="app-detail-combo-input"
        :placeholder="singlePlaceholder"
        :aria-label="ariaLabel"
        role="combobox"
        :aria-expanded="open"
        :aria-controls="menuId"
        :aria-activedescendant="open && filteredOptions.length ? optionId(activeIndex) : undefined"
        aria-autocomplete="list"
        :disabled="disabled"
        :required="required"
        :aria-required="required"
        :aria-invalid="invalid"
        :aria-describedby="describedBy || undefined"
        autocomplete="off"
        @focus="openMenu"
        @click="openMenu"
        @keydown.down.prevent="openMenu"
        @input="handleSingleInput"
      />
      <button
        v-if="selectedValue"
        type="button"
        class="app-detail-combo-clear"
        :aria-label="`清空${ariaLabel}`"
        :disabled="disabled"
        @mousedown.prevent
        @click.stop="clearSingleChoice"
      >
        <X class="h-3.5 w-3.5" />
      </button>
    </div>

    <div
      v-else
      class="app-detail-multi-trigger min-h-[34px] w-full"
      :class="{ 'is-active': selectedValues.length, 'is-open': open, 'is-invalid': invalid }"
      role="group"
      :aria-expanded="open"
      aria-haspopup="listbox"
      :aria-controls="menuId"
      :aria-label="ariaLabel"
      :aria-required="required"
      :aria-invalid="invalid"
      :aria-describedby="describedBy || undefined"
      @click="openMenu"
    >
      <span
        v-for="value in selectedValues"
        :key="value"
        class="app-detail-chip"
      >
        <span class="truncate">{{ optionLabel(value) }}</span>
        <button
          type="button"
          class="app-detail-chip-remove"
          :aria-label="`移除${optionLabel(value)}`"
          :disabled="disabled"
          @click.stop="removeChoice(value)"
        >
          <X class="h-3 w-3" />
        </button>
      </span>
      <input
        ref="multiInputRef"
        :value="query"
        class="app-detail-multi-search"
        :placeholder="selectedValues.length ? searchPlaceholder : placeholder"
        :aria-label="searchPlaceholder"
        role="combobox"
        :aria-expanded="open"
        :aria-controls="menuId"
        :aria-activedescendant="open && filteredOptions.length ? optionId(activeIndex) : undefined"
        aria-autocomplete="list"
        :disabled="disabled"
        :aria-required="required"
        :aria-invalid="invalid"
        :aria-describedby="describedBy || undefined"
        autocomplete="off"
        @focus="openMenu"
        @input="handleMultiInput"
        @click.stop="openMenu"
        @keydown.down.prevent="openMenu"
      />
    </div>

    <Teleport to="body">
      <div
        v-if="open"
        ref="menuRef"
        :id="menuId"
        class="app-detail-select-menu"
        :class="menuWidthClass"
        :style="menuStyle"
        role="listbox"
        :aria-label="ariaLabel"
        :aria-multiselectable="multiple ? 'true' : undefined"
      >
        <button
          v-for="(option, index) in filteredOptions"
          :key="option.value"
          type="button"
          class="app-detail-select-option justify-start"
          :class="{ 'is-selected': isSelected(option.value), 'is-highlighted': activeIndex === index }"
          :id="optionId(index)"
          tabindex="-1"
          role="option"
          :aria-selected="isSelected(option.value)"
          @mousedown.prevent
          @click="selectOption(option)"
        >
          <span v-if="multiple" class="app-detail-option-check" :class="{ 'is-checked': isSelected(option.value) }">
            <Check class="h-3 w-3" />
          </span>
          <span class="min-w-0 flex-1 truncate text-left">{{ option.label }}</span>
        </button>
        <div v-if="!filteredOptions.length" class="app-detail-select-empty">
          {{ emptyText }}
        </div>
      </div>
    </Teleport>
  </div>
</template>
