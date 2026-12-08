<script setup>
import {
  computed,
  nextTick,
  onBeforeUnmount,
  onMounted,
  ref,
  shallowRef,
  useId,
  watch,
} from "vue";
import { Check, ChevronDown, Search, X } from "lucide-vue-next";

import { matchesSearch } from "@/features/search";

const props = defineProps({
  modelValue: { type: [String, Number], default: "" },
  options: { type: Array, default: () => [] },
  optionLabel: { type: String, default: "label" },
  optionValue: { type: String, default: "label" },
  placeholder: { type: String, default: "请选择" },
  searchPlaceholder: { type: String, default: "搜索选项" },
  ariaLabel: { type: String, default: "" },
  disabled: { type: Boolean, default: false },
  searchable: { type: Boolean, default: true },
});
defineOptions({ inheritAttrs: false });
const emit = defineEmits(["update:modelValue"]);
const root = shallowRef(null);
const trigger = shallowRef(null);
const searchInput = shallowRef(null);
const open = shallowRef(false);
const query = shallowRef("");
const activeIndex = shallowRef(0);
const popover = shallowRef(null);
const position = ref({});
const listboxId = `searchable-select-${useId().replaceAll(":", "")}`;

const normalizedOptions = computed(() => props.options.map((option, index) => {
  if (option && typeof option === "object") {
    const value = option[props.optionValue] ?? option[props.optionLabel] ?? "";
    return {
      key: option.id ?? `${value}-${index}`,
      label: String(option[props.optionLabel] ?? value),
      value,
      disabled: Boolean(option.disabled),
    };
  }
  return { key: `${option}-${index}`, label: String(option ?? ""), value: option };
}));
const filteredOptions = computed(() => normalizedOptions.value.filter((option) =>
  matchesSearch(query.value, [option.label, option.value]),
));
const selectedLabel = computed(() => {
  const selected = normalizedOptions.value.find(
    (option) => String(option.value) === String(props.modelValue),
  );
  return selected?.label || String(props.modelValue ?? "");
});

function openMenu() {
  if (props.disabled) return;
  open.value = true;
  query.value = "";
  activeIndex.value = Math.max(0, normalizedOptions.value.findIndex(
    (option) => String(option.value) === String(props.modelValue),
  ));
  if (normalizedOptions.value[activeIndex.value]?.disabled) activeIndex.value = nextEnabledIndex(-1, 1);
  nextTick(() => {
    updatePosition();
    (props.searchable ? searchInput.value : popover.value?.querySelector('[role="option"].active'))?.focus();
    scrollActiveIntoView();
  });
}

function closeMenu({ returnFocus = false } = {}) {
  if (!open.value) return;
  open.value = false;
  query.value = "";
  if (returnFocus) nextTick(() => trigger.value?.focus());
}

function toggleMenu() {
  if (open.value) closeMenu();
  else openMenu();
}

function selectOption(option) {
  if (option.disabled) return;
  emit("update:modelValue", option.value);
  closeMenu({ returnFocus: true });
}

function updatePosition() {
  if (!open.value || !trigger.value) return;
  const rect = trigger.value.getBoundingClientRect();
  if (rect.bottom <= 0 || rect.top >= window.innerHeight || rect.right <= 0 || rect.left >= window.innerWidth) {
    closeMenu();
    return;
  }
  const margin = 8;
  const width = Math.min(Math.max(rect.width, props.searchable ? 260 : 180), window.innerWidth - margin * 2);
  const height = popover.value?.offsetHeight || 0;
  const below = window.innerHeight - rect.bottom;
  const above = rect.top;
  const showAbove = below < Math.min(height, 180) && above > below;
  position.value = {
    width: `${width}px`,
    left: `${Math.max(margin, Math.min(rect.left, window.innerWidth - width - margin))}px`,
    top: `${Math.max(margin, showAbove ? rect.top - height - 5 : rect.bottom + 5)}px`,
    maxHeight: `${Math.max(90, (showAbove ? above : below) - margin - 5)}px`,
  };
}

function scrollActiveIntoView() {
  popover.value?.querySelector('[role="option"].active')?.scrollIntoView({ block: "nearest" });
}

function setActive(index) {
  activeIndex.value = index;
  nextTick(() => {
    if (!props.searchable) popover.value?.querySelector('[role="option"].active')?.focus();
    scrollActiveIntoView();
  });
}

function nextEnabledIndex(from, direction) {
  for (let index = from + direction; index >= 0 && index < filteredOptions.value.length; index += direction) {
    if (!filteredOptions.value[index].disabled) return index;
  }
  return from;
}

function handleSearchKeydown(event) {
  if (["ArrowDown", "ArrowUp", "Enter"].includes(event.key) && !filteredOptions.value.length) {
    event.preventDefault();
    return;
  }
  if (event.key === "ArrowDown") {
    event.preventDefault();
    setActive(nextEnabledIndex(activeIndex.value, 1));
  } else if (event.key === "ArrowUp") {
    event.preventDefault();
    setActive(nextEnabledIndex(activeIndex.value, -1));
  } else if (event.key === "Home") {
    event.preventDefault();
    setActive(nextEnabledIndex(-1, 1));
  } else if (event.key === "End") {
    event.preventDefault();
    setActive(nextEnabledIndex(filteredOptions.value.length, -1));
  } else if (event.key === "Enter") {
    event.preventDefault();
    const option = filteredOptions.value[activeIndex.value];
    if (option) selectOption(option);
  } else if (event.key === "Escape") {
    event.preventDefault();
    closeMenu({ returnFocus: true });
  }
}

function handleOutside(event) {
  if (open.value && !root.value?.contains(event.target) && !popover.value?.contains(event.target)) closeMenu();
}

function handleScroll(event) {
  if (open.value && !popover.value?.contains(event.target)) updatePosition();
}

watch(query, () => { activeIndex.value = 0; });
watch(() => props.disabled, (disabled) => { if (disabled) closeMenu(); });
onMounted(() => document.addEventListener("pointerdown", handleOutside));
onMounted(() => {
  window.addEventListener("resize", updatePosition);
  document.addEventListener("scroll", handleScroll, true);
});
onBeforeUnmount(() => {
  document.removeEventListener("pointerdown", handleOutside);
  document.removeEventListener("scroll", handleScroll, true);
  window.removeEventListener("resize", updatePosition);
});
</script>

<template>
  <div ref="root" class="searchable-select" :class="{ open, disabled }">
    <button
      ref="trigger"
      type="button"
      class="control searchable-select-trigger"
      v-bind="$attrs"
      :disabled="disabled"
      :aria-label="ariaLabel || undefined"
      aria-haspopup="listbox"
      :aria-expanded="open"
      :aria-controls="open ? listboxId : undefined"
      @click="toggleMenu"
      @keydown.down.prevent="openMenu"
      @keydown.up.prevent="openMenu"
      @keydown.esc.prevent="closeMenu"
    >
      <span :class="{ placeholder: !selectedLabel }">{{ selectedLabel || placeholder }}</span>
      <ChevronDown :size="16" aria-hidden="true" />
    </button>

    <Teleport to="body">
    <div v-if="open" ref="popover" class="searchable-select-popover" :style="position" @keydown="!searchable && handleSearchKeydown($event)" @keydown.tab="closeMenu">
      <label v-if="searchable" class="searchable-select-search">
        <span class="sr-only">{{ searchPlaceholder }}</span>
        <Search :size="15" aria-hidden="true" />
        <input
          ref="searchInput"
          v-model="query"
          type="search"
          :placeholder="searchPlaceholder"
          :aria-label="searchPlaceholder"
          role="combobox"
          aria-autocomplete="list"
          aria-expanded="true"
          :aria-controls="listboxId"
          :aria-activedescendant="filteredOptions[activeIndex] ? `${listboxId}-option-${activeIndex}` : undefined"
          autocomplete="off"
          @keydown="handleSearchKeydown"
          @keydown.tab="closeMenu"
        />
        <button v-if="query" type="button" aria-label="清除搜索" @click="query = ''; searchInput?.focus()">
          <X :size="14" aria-hidden="true" />
        </button>
      </label>
      <div :id="listboxId" class="searchable-select-options" role="listbox" :aria-label="ariaLabel || undefined">
        <button
          v-for="(option, index) in filteredOptions"
          :key="option.key"
          :id="`${listboxId}-option-${index}`"
          type="button"
          role="option"
          :aria-selected="String(option.value) === String(modelValue)"
          :aria-disabled="option.disabled || undefined"
          :disabled="option.disabled"
          :class="{
            active: index === activeIndex,
            selected: String(option.value) === String(modelValue),
          }"
          @mouseenter="activeIndex = index"
          @click="selectOption(option)"
        >
          <span>{{ option.label }}</span>
          <Check v-if="String(option.value) === String(modelValue)" :size="15" aria-hidden="true" />
        </button>
        <p v-if="!filteredOptions.length" role="status">未找到匹配选项</p>
      </div>
    </div>
    </Teleport>
  </div>
</template>

<style scoped>
.searchable-select { position: relative; width: 100%; min-width: 0; }
.searchable-select-trigger { display: flex; align-items: center; justify-content: space-between; gap: 8px; text-align: left; }
.searchable-select-trigger > span { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.searchable-select-trigger .placeholder { color: #94a3b8; }
.searchable-select-trigger:disabled { border-color: transparent; background: transparent; color: #334155; opacity: 1; }
.searchable-select-trigger svg { flex: 0 0 auto; color: #64748b; transition: transform .15s ease; }
.searchable-select.open .searchable-select-trigger svg { transform: rotate(180deg); }
.searchable-select.disabled { pointer-events: none; }
.searchable-select-popover { position: fixed; z-index: 180; display: flex; flex-direction: column; overflow: hidden; border: 1px solid #cbd5e1; border-radius: 8px; background: #fff; box-shadow: 0 12px 32px rgba(15, 23, 42, .14); }
.searchable-select-search { position: relative; display: flex; height: 42px; align-items: center; border-bottom: 1px solid #e2e8f0; padding: 5px 7px; }
.searchable-select-search > svg { position: absolute; left: 17px; color: #94a3b8; pointer-events: none; }
.searchable-select-search input { width: 100%; height: 32px; border: 1px solid #dbe3ec; border-radius: 6px; outline: none; padding: 0 34px; color: #1e293b; font-size: 12px; }
.searchable-select-search input:focus { border-color: #2563eb; box-shadow: 0 0 0 2px #dbeafe; }
.searchable-select-search input::-webkit-search-cancel-button { display: none; }
.searchable-select-search button { position: absolute; right: 10px; display: grid; width: 28px; height: 28px; place-items: center; border: 0; border-radius: 5px; background: transparent; color: #64748b; }
.searchable-select-search button:hover { background: #f1f5f9; color: #0f172a; }
.searchable-select-options { min-height: 0; max-height: 238px; overflow-y: auto; padding: 4px; }
.searchable-select-options > button { display: flex; width: 100%; min-height: 36px; align-items: center; justify-content: space-between; gap: 8px; border: 0; border-radius: 5px; background: #fff; padding: 7px 10px; color: #334155; font-size: 12px; text-align: left; }
.searchable-select-options > button > span { min-width: 0; overflow-wrap: anywhere; }
.searchable-select-options > button:focus-visible { outline: 2px solid #2563eb; outline-offset: -2px; }
.searchable-select-options > button.active { background: #eff6ff; color: #1d4ed8; }
.searchable-select-options > button.selected { color: #1d4ed8; font-weight: 700; }
.searchable-select-options > p { margin: 0; padding: 22px 10px; color: #94a3b8; font-size: 12px; text-align: center; }
.sr-only { position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0, 0, 0, 0); white-space: nowrap; clip-path: inset(50%); }
@media (max-width: 767px) {
  .searchable-select-trigger { height: 42px; font-size: 14px; }
  .searchable-select-search { height: 50px; padding: 6px 8px; }
  .searchable-select-search > svg { left: 19px; }
  .searchable-select-search input { height: 38px; padding-left: 36px; font-size: 14px; }
  .searchable-select-options { max-height: min(280px, 40dvh); }
  .searchable-select-options > button { min-height: 44px; font-size: 14px; }
}
</style>
