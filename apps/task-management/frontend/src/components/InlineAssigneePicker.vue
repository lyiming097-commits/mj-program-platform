<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from "vue";
import { Building2, UserRound } from "@lucide/vue";
import { useTaskDirectorySearch } from "@/useTaskDirectorySearch";

const props = defineProps({
  options: { type: Array, default: () => [] },
  currentValue: { type: String, default: "" },
  currentLabel: { type: String, default: "待分配" },
  saving: { type: Boolean, default: false },
  error: { type: String, default: "" },
  inputId: { type: String, default: "" },
  maxVisibleOptions: { type: Number, default: 5 },
  menuWidth: { type: Number, default: 148 },
  menuOnly: { type: Boolean, default: false },
  externalQuery: { type: String, default: null },
  anchorElement: { default: null },
  ariaLabel: { type: String, default: "分配对象" },
  stableMenuHeight: { type: Boolean, default: false },
});

const emit = defineEmits(["active-change", "cancel", "select"]);

const OPTION_HEIGHT = 28;
const GROUP_LABEL_HEIGHT = 20;
const MENU_CHROME_HEIGHT = 10;
const MENU_GAP = 4;
const VIEWPORT_GUTTER = 8;

const rootRef = ref(null);
const inputRef = ref(null);
const menuRef = ref(null);
const query = ref("");
const activeIndex = ref(-1);
const menuStyle = ref({});
const menuPositioned = ref(false);
const instanceId = useId();
const listboxId = `${instanceId}-assignee-listbox`;
let composing = false;

const effectiveQuery = computed(() => (
  props.externalQuery === null ? query.value : String(props.externalQuery || "")
));

const normalizedOptions = computed(() => props.options
  .map((option) => ({
  ...option,
  value: String(option?.value ?? "").trim(),
  label: String(option?.label ?? option?.value ?? "").trim(),
  type: option.type === "department" ? "department" : "employee",
  groupKey: String(option?.groupKey ?? option?.type ?? "employee").trim() || "employee",
  groupLabel: String(option?.groupLabel ?? "人员").trim(),
  searchText: String(option?.searchText ?? "").trim(),
})).filter((option) => option.value && option.label));

const { filteredOptions, loading: searching, error: searchError, retry: retrySearch } = useTaskDirectorySearch({
  options: normalizedOptions,
  query: effectiveQuery,
});

const filteredGroups = computed(() => {
  const groups = [];
  const byKey = new Map();
  filteredOptions.value.forEach((option, flatIndex) => {
    let group = byKey.get(option.groupKey);
    if (!group) {
      group = {
        key: option.groupKey,
        label: option.groupLabel,
        options: [],
      };
      byKey.set(option.groupKey, group);
      groups.push(group);
    }
    group.options.push({ ...option, flatIndex });
  });
  return groups;
});

const visibleRowCount = computed(() => Math.max(1, Math.floor(Number(props.maxVisibleOptions) || 5)));
const visibleGroupCount = computed(() => new Set(
  filteredOptions.value
    .slice(0, visibleRowCount.value)
    .map((option) => option.groupKey),
).size);
const menuMaxHeight = computed(() => {
  if (!filteredOptions.value.length) return 50;
  return (
    Math.min(visibleRowCount.value, filteredOptions.value.length) * OPTION_HEIGHT
    + visibleGroupCount.value * GROUP_LABEL_HEIGHT
    + MENU_CHROME_HEIGHT
  );
});
const stableMenuMaxHeight = computed(() => {
  if (!normalizedOptions.value.length) return 50;
  const options = normalizedOptions.value.slice(0, visibleRowCount.value);
  const groupCount = new Set(options.map((option) => option.groupKey)).size;
  return (
    Math.min(visibleRowCount.value, normalizedOptions.value.length) * OPTION_HEIGHT
    + groupCount * GROUP_LABEL_HEIGHT
    + MENU_CHROME_HEIGHT
  );
});
const activeOptionId = computed(() => (
  activeIndex.value >= 0 && filteredOptions.value[activeIndex.value]
    ? `${listboxId}-option-${activeIndex.value}`
    : undefined
));

function updateMenuPosition() {
  const anchor = props.anchorElement?.getBoundingClientRect?.()
    || rootRef.value?.getBoundingClientRect?.();
  if (!anchor) return;
  const viewportWidth = window.innerWidth;
  const viewportHeight = window.innerHeight;
  const width = Math.min(
    Math.max(120, Number(props.menuWidth) || 148),
    Math.max(120, viewportWidth - VIEWPORT_GUTTER * 2),
  );
  const estimatedHeight = props.stableMenuHeight
    ? stableMenuMaxHeight.value
    : menuMaxHeight.value;
  const left = Math.min(
    Math.max(VIEWPORT_GUTTER, anchor.right - width),
    Math.max(VIEWPORT_GUTTER, viewportWidth - width - VIEWPORT_GUTTER),
  );
  const below = anchor.bottom + MENU_GAP;
  const above = anchor.top - estimatedHeight - MENU_GAP;
  const top = below + estimatedHeight <= viewportHeight - VIEWPORT_GUTTER || above < VIEWPORT_GUTTER
    ? below
    : above;
  menuStyle.value = {
    left: `${left}px`,
    top: `${Math.max(VIEWPORT_GUTTER, top)}px`,
    width: `${width}px`,
    height: props.stableMenuHeight ? `${estimatedHeight}px` : undefined,
    maxHeight: `${estimatedHeight}px`,
  };
  menuPositioned.value = true;
}

function optionElement(index) {
  return menuRef.value?.querySelector?.(`[data-option-index="${index}"]`);
}

function revealActiveOption() {
  nextTick(() => optionElement(activeIndex.value)?.scrollIntoView?.({ block: "nearest" }));
}

function resetActiveOption() {
  activeIndex.value = filteredOptions.value.length ? 0 : -1;
  revealActiveOption();
}

function moveActiveOption(offset) {
  const count = filteredOptions.value.length;
  if (!count) {
    activeIndex.value = -1;
    return;
  }
  const current = activeIndex.value < 0 ? 0 : activeIndex.value;
  activeIndex.value = (current + offset + count) % count;
  revealActiveOption();
}

function chooseOption(option) {
  if (props.saving || searching.value || searchError.value || !option?.value) return;
  emit("select", option.value);
}

function handleInput(event) {
  if (props.saving) return;
  query.value = event.target.value;
  resetActiveOption();
  nextTick(updateMenuPosition);
}

function handlePickerKeydown(event, { stopPropagation = true } = {}) {
  if (stopPropagation) event.stopPropagation();
  if (composing || event.isComposing || event.keyCode === 229) return;
  if (event.key === "ArrowDown") {
    event.preventDefault();
    moveActiveOption(1);
    return true;
  }
  if (event.key === "ArrowUp") {
    event.preventDefault();
    moveActiveOption(-1);
    return true;
  }
  if (event.key === "Home" || event.key === "End") {
    event.preventDefault();
    const count = filteredOptions.value.length;
    activeIndex.value = count ? (event.key === "Home" ? 0 : count - 1) : -1;
    revealActiveOption();
    return true;
  }
  if (event.key === "Enter") {
    event.preventDefault();
    const option = filteredOptions.value[activeIndex.value < 0 ? 0 : activeIndex.value];
    if (option) chooseOption(option);
    return true;
  }
  if (event.key === "Escape") {
    event.preventDefault();
    emit("cancel", { restoreFocus: true });
    return true;
  }
  if (event.key === "Tab") {
    if (!props.menuOnly) return false;
    event.preventDefault();
    emit("cancel", { restoreFocus: true });
    return true;
  }
  return false;
}

function handleKeydown(event) {
  handlePickerKeydown(event);
}

function handleExternalKeydown(event) {
  return handlePickerKeydown(event, { stopPropagation: false });
}

function handleCompositionStart() {
  composing = true;
}

function handleCompositionEnd() {
  composing = false;
}

function handleFocusOut() {
  queueMicrotask(() => {
    const activeElement = document.activeElement;
    if (
      props.saving
      || rootRef.value?.contains(activeElement)
      || menuRef.value?.contains(activeElement)
    ) return;
    emit("cancel", { restoreFocus: false });
  });
}

function handleDocumentPointerDown(event) {
  if (
    rootRef.value?.contains(event.target)
    || menuRef.value?.contains(event.target)
    || props.anchorElement?.contains?.(event.target)
  ) return;
  emit("cancel", { restoreFocus: false });
}

function focusInput({ select = false } = {}) {
  nextTick(() => {
    inputRef.value?.focus?.({ preventScroll: true });
    if (select) inputRef.value?.select?.();
    updateMenuPosition();
  });
}

watch(filteredOptions, () => {
  resetActiveOption();
  nextTick(updateMenuPosition);
}, { flush: "post" });

watch(activeOptionId, (id) => {
  emit("active-change", { activeId: id || "", listboxId });
}, { immediate: true });

watch(() => props.anchorElement, () => {
  nextTick(updateMenuPosition);
});

watch(() => props.error, (error) => {
  if (error && !props.saving) focusInput({ select: true });
});

onMounted(() => {
  document.addEventListener("pointerdown", handleDocumentPointerDown, true);
  window.addEventListener("resize", updateMenuPosition);
  window.addEventListener("scroll", updateMenuPosition, true);
  resetActiveOption();
  if (props.menuOnly) nextTick(updateMenuPosition);
  else focusInput();
});

onBeforeUnmount(() => {
  document.removeEventListener("pointerdown", handleDocumentPointerDown, true);
  window.removeEventListener("resize", updateMenuPosition);
  window.removeEventListener("scroll", updateMenuPosition, true);
});

defineExpose({
  handleExternalKeydown,
  listboxId,
  updateMenuPosition,
});
</script>

<template>
  <div
    ref="rootRef"
    class="task-inline-assignee-picker"
    :class="{ 'is-menu-only': menuOnly }"
    data-inline-assignee-editor
    :aria-busy="saving ? 'true' : undefined"
    @pointerdown.stop
    @click.stop
    @contextmenu.stop
    @wheel.stop
    @focusout="handleFocusOut"
  >
    <input
      v-if="!menuOnly"
      :id="inputId || undefined"
      ref="inputRef"
      :value="query"
      class="task-inline-assignee-input"
      type="text"
      name="taskInlineAssigneeSearch"
      role="combobox"
      aria-autocomplete="list"
      aria-haspopup="listbox"
      aria-expanded="true"
      :aria-controls="listboxId"
      :aria-activedescendant="activeOptionId"
      :aria-describedby="error ? `${instanceId}-assignee-error` : undefined"
      :aria-invalid="error ? 'true' : undefined"
      :aria-label="ariaLabel"
      :placeholder="currentLabel || '待分配'"
      :readonly="saving"
      autocomplete="off"
      spellcheck="false"
      @input="handleInput"
      @keydown="handleKeydown"
      @compositionstart="handleCompositionStart"
      @compositionend="handleCompositionEnd"
    />

    <Teleport to="body">
      <div
        :id="listboxId"
        ref="menuRef"
        class="task-inline-assignee-menu"
        :class="{ 'is-positioned': menuPositioned }"
        :style="menuStyle"
        role="listbox"
        :aria-label="ariaLabel"
        :aria-busy="searching"
        @pointerdown.stop
        @click.stop
        @wheel.stop
      >
        <div v-if="error" :id="`${instanceId}-assignee-error`" class="task-inline-assignee-empty is-error" role="alert">{{ error }}</div>
        <div
          v-for="(group, groupIndex) in filteredGroups"
          :key="group.key"
          class="task-inline-assignee-group"
          role="group"
          :aria-labelledby="`${listboxId}-group-${groupIndex}`"
        >
          <div
            :id="`${listboxId}-group-${groupIndex}`"
            class="task-inline-assignee-group-label"
          >
            {{ group.label }}
          </div>
          <button
            v-for="option in group.options"
            :id="`${listboxId}-option-${option.flatIndex}`"
            :key="option.value"
            type="button"
            class="task-inline-assignee-option"
            :class="{ 'is-active': option.flatIndex === activeIndex }"
            role="option"
            tabindex="-1"
            :aria-selected="option.value === currentValue"
            :data-option-index="option.flatIndex"
            :disabled="saving"
            @mouseenter="activeIndex = option.flatIndex"
            @mousedown.prevent
            @click="chooseOption(option)"
          >
            <Building2 v-if="option.type === 'department'" :size="12" aria-hidden="true" />
            <UserRound v-else :size="12" aria-hidden="true" />
            <span>{{ option.label }}</span>
          </button>
        </div>
        <div v-if="searching" class="task-inline-assignee-empty" role="status">搜索中…</div>
        <button v-else-if="searchError" type="button" class="task-inline-assignee-option" @mousedown.prevent @click="retrySearch">{{ searchError }}</button>
        <div v-else-if="!filteredOptions.length" class="task-inline-assignee-empty" role="status">
          暂无匹配的分配对象
        </div>
      </div>
    </Teleport>
  </div>
</template>

<style scoped>
.task-inline-assignee-picker {
  width: 100%;
  min-width: 0;
}

.task-inline-assignee-picker.is-menu-only {
  position: absolute;
  width: 0;
  height: 0;
  overflow: visible;
}

.task-inline-assignee-input {
  display: block;
  width: 100%;
  min-width: 0;
  height: 16px;
  border: 0;
  outline: 0;
  background: transparent;
  padding: 0;
  color: #64748b;
  font: inherit;
  font-size: 10px;
  font-weight: 500;
  letter-spacing: 0;
  line-height: 16px;
  text-align: left;
  text-overflow: ellipsis;
}

.task-inline-assignee-input::placeholder {
  color: #94a3b8;
  opacity: 1;
}

.task-inline-assignee-input[readonly] {
  cursor: progress;
  opacity: .66;
}

.task-inline-assignee-menu {
  position: fixed;
  z-index: 130;
  box-sizing: border-box;
  overflow-x: hidden;
  overflow-y: auto;
  overscroll-behavior: contain;
  border: 1px solid #e2e8f0;
  border-radius: 6px;
  background: #fff;
  padding: 4px;
  box-shadow: 0 10px 24px rgb(15 23 42 / 16%), 0 2px 7px rgb(15 23 42 / 7%);
  visibility: hidden;
}

.task-inline-assignee-menu.is-positioned {
  visibility: visible;
}

.task-inline-assignee-option {
  display: flex;
  width: 100%;
  height: 28px;
  min-height: 28px;
  align-items: center;
  overflow: hidden;
  border: 0;
  border-radius: 4px;
  background: transparent;
  padding: 0 8px;
  color: #475569;
  font-size: 12px;
  font-weight: 600;
  letter-spacing: 0;
  line-height: 28px;
  text-align: left;
  white-space: nowrap;
}

.task-inline-assignee-group-label {
  height: 20px;
  padding: 0 8px;
  color: #94a3b8;
  font-size: 10px;
  font-weight: 500;
  letter-spacing: 0;
  line-height: 20px;
}

.task-inline-assignee-option > svg {
  flex: 0 0 auto;
  margin-right: 5px;
}

.task-inline-assignee-option > span {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
}

.task-inline-assignee-option:hover:not(:disabled),
.task-inline-assignee-option.is-active {
  background: #2563eb;
  color: #fff;
}

.task-inline-assignee-option:disabled {
  cursor: progress;
  opacity: .58;
}

.task-inline-assignee-empty {
  display: flex;
  height: 40px;
  align-items: center;
  justify-content: center;
  color: #94a3b8;
  font-size: 12px;
  font-weight: 500;
}
.task-inline-assignee-empty.is-error {
  height: auto;
  min-height: 40px;
  padding: 6px 8px;
  color: var(--task-danger, #dc2626);
  white-space: normal;
}
</style>
