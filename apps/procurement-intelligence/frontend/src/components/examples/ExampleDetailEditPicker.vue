<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId } from "vue";
import { Check, ChevronDown, X } from "@lucide/vue";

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
});

const emit = defineEmits(["change", "update:modelValue"]);

const rootRef = ref(null);
const singleInputRef = ref(null);
const multiInputRef = ref(null);
const open = ref(false);
const query = ref("");
const controlId = useId();
const menuId = `${controlId}-detail-menu`;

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
  if (!open.value) {
    query.value = "";
    open.value = true;
  }
  await nextTick();
  if (props.multiple) multiInputRef.value?.focus?.();
  else singleInputRef.value?.focus?.();
}

function closeMenu() {
  open.value = false;
  query.value = "";
}

function toggleMenu() {
  if (open.value) closeMenu();
  else openMenu();
}

function isSelected(value) {
  return props.multiple
    ? selectedValues.value.includes(value)
    : selectedValue.value === value;
}

function selectOption(option) {
  if (!option?.value) return;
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
  emitValue(selectedValues.value.filter((item) => item !== value));
  nextTick(() => multiInputRef.value?.focus?.());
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
  if (open.value && !rootRef.value?.contains(event.target)) closeMenu();
}

function handleDocumentKeydown(event) {
  if (!open.value) return;
  if (event.key === "Escape") {
    event.preventDefault();
    closeMenu();
    if (props.multiple) multiInputRef.value?.focus?.();
    else singleInputRef.value?.focus?.();
  }
}

onMounted(() => {
  document.addEventListener("pointerdown", handleDocumentPointerDown, true);
  document.addEventListener("keydown", handleDocumentKeydown);
});

onBeforeUnmount(() => {
  document.removeEventListener("pointerdown", handleDocumentPointerDown, true);
  document.removeEventListener("keydown", handleDocumentKeydown);
});
</script>

<template>
  <div ref="rootRef" class="app-detail-picker relative min-w-0" @mousedown.stop @click.stop>
    <div
      v-if="!multiple"
      class="app-detail-combo h-8 w-full"
      :class="{ 'is-active': selectedValue, 'is-open': open }"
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
        autocomplete="off"
        @focus="openMenu"
        @input="handleSingleInput"
      />
      <button
        type="button"
        class="app-detail-combo-arrow"
        :aria-label="open ? '收起选项' : '展开选项'"
        @mousedown.prevent
        @click="toggleMenu"
      >
        <ChevronDown class="h-3.5 w-3.5 text-gray-400" />
      </button>
    </div>

    <div
      v-else
      class="app-detail-multi-trigger min-h-[34px] w-full"
      :class="{ 'is-active': selectedValues.length, 'is-open': open }"
      role="button"
      tabindex="0"
      :aria-expanded="open"
      aria-haspopup="listbox"
      :aria-controls="menuId"
      :aria-label="ariaLabel"
      @click="openMenu"
      @keydown.enter.prevent="openMenu"
      @keydown.space.prevent="openMenu"
    >
      <span
        v-for="value in selectedValues"
        :key="value"
        class="app-detail-chip"
      >
        <span class="truncate">{{ value }}</span>
        <button
          type="button"
          class="app-detail-chip-remove"
          :aria-label="`移除${value}`"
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
        autocomplete="off"
        @focus="openMenu"
        @input="handleMultiInput"
        @click.stop
      />
      <button
        type="button"
        class="app-detail-combo-arrow ml-auto"
        :aria-label="open ? '收起选项' : '展开选项'"
        @mousedown.prevent
        @click.stop="toggleMenu"
      >
        <ChevronDown class="h-3.5 w-3.5 text-gray-400" />
      </button>
    </div>

    <div
      v-if="open"
      :id="menuId"
      class="app-detail-select-menu"
      :class="[menuWidthClass, alignRight ? 'right-0' : 'left-0']"
      role="listbox"
      :aria-label="ariaLabel"
      :aria-multiselectable="multiple ? 'true' : undefined"
    >
      <button
        v-for="option in filteredOptions"
        :key="option.value"
        type="button"
        class="app-detail-select-option justify-start"
        :class="{ 'is-selected': isSelected(option.value) }"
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
  </div>
</template>
