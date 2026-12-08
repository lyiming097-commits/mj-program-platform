<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from "vue";
import { LoaderCircle, X } from "@lucide/vue";

const props = defineProps({
  modelValue: { type: String, default: "" },
  employees: { type: Array, default: () => [] },
  selectedEmployee: { type: Object, default: null },
  loading: { type: Boolean, default: false },
  disabled: { type: Boolean, default: false },
  invalid: { type: Boolean, default: false },
  inputId: { type: String, default: "" },
});

const emit = defineEmits(["search", "update:modelValue"]);
const rootRef = ref(null);
const triggerRef = ref(null);
const inputRef = ref(null);
const open = ref(false);
const query = ref("");
const activeIndex = ref(0);
const queryPending = ref(false);
const pickerId = useId();
const listboxId = `${pickerId}-listbox`;
let focusOutTimer = null;
let restoringFocus = false;

const selected = computed(() => (
  props.employees.find((employee) => employee.userId === props.modelValue)
  || (props.selectedEmployee?.userId === props.modelValue ? props.selectedEmployee : null)
));
const visibleEmployees = computed(() => props.employees);
const activeOptionId = computed(() => (
  open.value && !queryPending.value && visibleEmployees.value[activeIndex.value]
    ? optionId(activeIndex.value)
    : undefined
));

function optionId(index) {
  return `${pickerId}-option-${index}`;
}

async function scrollActiveOptionIntoView() {
  await nextTick();
  if (!activeOptionId.value) return;
  document.getElementById(activeOptionId.value)?.scrollIntoView?.({ block: "nearest" });
}

async function openMenu() {
  if (props.disabled || restoringFocus) return;
  window.clearTimeout(focusOutTimer);
  if (!open.value) {
    query.value = "";
    activeIndex.value = 0;
    open.value = true;
    queryPending.value = true;
    emit("search", "", { immediate: true });
  }
  await nextTick();
  inputRef.value?.focus?.();
}

async function closeMenu({ restoreFocus = false } = {}) {
  if (!open.value) return;
  window.clearTimeout(focusOutTimer);
  focusOutTimer = null;
  open.value = false;
  query.value = "";
  queryPending.value = false;
  if (restoreFocus && !props.disabled) {
    await nextTick();
    if (!open.value && !props.disabled) {
      restoringFocus = true;
      triggerRef.value?.focus?.();
      restoringFocus = false;
    }
  }
}

function selectEmployee(employee) {
  if (props.disabled || queryPending.value || !employee?.userId) return;
  emit("update:modelValue", employee.userId);
  closeMenu({ restoreFocus: true });
}

function clearSelection() {
  if (props.disabled) return;
  emit("update:modelValue", "");
  openMenu();
}

function handleInput() {
  activeIndex.value = 0;
  queryPending.value = true;
  emit("search", query.value.trim());
}

function handleKeydown(event) {
  if (event.key === "ArrowDown") {
    event.preventDefault();
    activeIndex.value = Math.max(0, Math.min(visibleEmployees.value.length - 1, activeIndex.value + 1));
    scrollActiveOptionIntoView();
  } else if (event.key === "ArrowUp") {
    event.preventDefault();
    activeIndex.value = Math.max(0, activeIndex.value - 1);
    scrollActiveOptionIntoView();
  } else if (event.key === "Enter") {
    event.preventDefault();
    if (!queryPending.value && visibleEmployees.value[activeIndex.value]) {
      selectEmployee(visibleEmployees.value[activeIndex.value]);
    }
  }
}

function handleRootEscape(event) {
  if (!open.value) return;
  event.preventDefault();
  event.stopPropagation();
  closeMenu({ restoreFocus: true });
}

function handleDocumentPointerDown(event) {
  if (open.value && !rootRef.value?.contains(event.target)) closeMenu();
}

function handleFocusOut() {
  window.clearTimeout(focusOutTimer);
  focusOutTimer = window.setTimeout(() => {
    focusOutTimer = null;
    if (open.value && !rootRef.value?.contains(document.activeElement)) closeMenu();
  }, 0);
}

watch(() => props.employees, () => {
  activeIndex.value = Math.min(activeIndex.value, Math.max(0, visibleEmployees.value.length - 1));
  queryPending.value = false;
  scrollActiveOptionIntoView();
});
watch(() => props.loading, (loading, wasLoading) => {
  if (wasLoading && !loading) {
    queryPending.value = false;
    activeIndex.value = Math.min(activeIndex.value, Math.max(0, visibleEmployees.value.length - 1));
    scrollActiveOptionIntoView();
  }
});
watch(() => props.disabled, (disabled) => {
  if (disabled) closeMenu();
});

onMounted(() => document.addEventListener("pointerdown", handleDocumentPointerDown, true));
onBeforeUnmount(() => {
  window.clearTimeout(focusOutTimer);
  document.removeEventListener("pointerdown", handleDocumentPointerDown, true);
});
</script>

<template>
  <div ref="rootRef" class="platform-feedback-employee-picker" @click.stop @focusout="handleFocusOut" @keydown.esc="handleRootEscape">
    <div v-if="!open" class="platform-feedback-employee-control" :class="{ 'is-invalid': invalid, 'is-disabled': disabled }">
      <input
        :id="inputId || undefined"
        ref="triggerRef"
        type="text"
        readonly
        :value="selected?.name || ''"
        class="platform-feedback-employee-input"
        placeholder="请选择负责人"
        autocomplete="off"
        role="combobox"
        aria-label="负责人"
        aria-haspopup="listbox"
        :aria-expanded="open"
        :aria-controls="listboxId"
        :aria-invalid="invalid || undefined"
        :disabled="disabled"
        @focus="openMenu"
        @click="openMenu"
        @keydown.enter.prevent="openMenu"
        @keydown.space.prevent="openMenu"
      />
      <button v-if="selected && !disabled" type="button" class="platform-feedback-employee-clear" aria-label="清除负责人" @click.stop="clearSelection">
        <X :size="14" aria-hidden="true" />
      </button>
    </div>

    <div v-else class="platform-feedback-employee-control is-open">
      <input
        :id="inputId || undefined"
        ref="inputRef"
        v-model="query"
        class="platform-feedback-employee-input"
        placeholder="搜索姓名、ID或拼音"
        maxlength="100"
        autocomplete="off"
        role="combobox"
        aria-label="负责人"
        aria-autocomplete="list"
        aria-haspopup="listbox"
        :aria-expanded="open"
        :aria-controls="listboxId"
        :aria-activedescendant="activeOptionId"
        :aria-invalid="invalid || undefined"
        :disabled="disabled"
        @input="handleInput"
        @keydown="handleKeydown"
      />
      <LoaderCircle v-if="loading" :size="16" class="platform-feedback-employee-spin" aria-hidden="true" />
    </div>

    <div v-if="open" :id="listboxId" class="platform-feedback-employee-options" role="listbox" aria-label="公司人员">
      <template v-if="!queryPending">
        <button
          v-for="(employee, index) in visibleEmployees"
          :id="optionId(index)"
          :key="employee.userId"
          type="button"
          tabindex="-1"
          class="platform-feedback-employee-option"
          :class="{ 'is-active': activeIndex === index, 'is-selected': employee.userId === modelValue }"
          role="option"
          :aria-selected="employee.userId === modelValue"
          :disabled="disabled"
          @mousedown.prevent
          @mouseenter="activeIndex = index"
          @click="selectEmployee(employee)"
        >
          <span class="platform-feedback-employee-option-name" :title="employee.name">{{ employee.name }}</span>
          <span class="platform-feedback-employee-option-department" :title="employee.departmentText">{{ employee.departmentText }}</span>
        </button>
      </template>
      <div v-if="!queryPending && !visibleEmployees.length && !loading" class="platform-feedback-employee-empty">无匹配人员</div>
      <div v-if="queryPending || (loading && !visibleEmployees.length)" class="platform-feedback-employee-loading">
        <LoaderCircle :size="16" class="platform-feedback-employee-spin" aria-hidden="true" />
        正在加载人员...
      </div>
    </div>
  </div>
</template>

<style scoped>
.platform-feedback-employee-picker { position: relative; width: 100%; }

.platform-feedback-employee-control {
  box-sizing: border-box;
  display: flex;
  width: 100%;
  height: 44px;
  align-items: center;
  overflow: hidden;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #fff;
  transition: border-color 160ms ease, box-shadow 160ms ease;
}

.platform-feedback-employee-control:hover:not(.is-disabled) { border-color: #93c5fd; }
.platform-feedback-employee-control:focus-within,
.platform-feedback-employee-control.is-open { border-color: #60a5fa; box-shadow: 0 0 0 3px rgba(147, 197, 253, 0.35); }
.platform-feedback-employee-control.is-invalid { border-color: #f87171; box-shadow: 0 0 0 3px rgba(252, 165, 165, 0.22); }
.platform-feedback-employee-control.is-disabled { cursor: not-allowed; background: #f8fafc; opacity: 0.7; }

.platform-feedback-employee-input {
  box-sizing: border-box;
  width: 100%;
  min-width: 0;
  height: 100%;
  flex: 1;
  border: 0;
  background: transparent;
  color: #0f172a;
  cursor: text;
  font: inherit;
  font-size: 14px;
  outline: 0;
  padding: 0 12px;
}

.platform-feedback-employee-input[readonly] { cursor: pointer; }
.platform-feedback-employee-input::placeholder { color: #94a3b8; }
.platform-feedback-employee-input:disabled { cursor: not-allowed; }

.platform-feedback-employee-clear {
  display: inline-flex;
  width: 28px;
  height: 28px;
  flex-shrink: 0;
  align-items: center;
  justify-content: center;
  margin-right: 8px;
  border: 0;
  border-radius: 6px;
  background: transparent;
  color: #94a3b8;
  cursor: pointer;
}

.platform-feedback-employee-clear:hover,
.platform-feedback-employee-clear:focus-visible { background: #f1f5f9; color: #334155; }

.platform-feedback-employee-spin {
  flex-shrink: 0;
  margin-right: 12px;
  color: #2563eb;
  animation: platform-feedback-employee-spin 900ms linear infinite;
}

.platform-feedback-employee-options {
  position: absolute;
  z-index: 130;
  top: calc(100% + 6px);
  right: 0;
  left: 0;
  max-height: 234px;
  overflow-y: auto;
  border: 1px solid #e2e8f0;
  border-radius: 8px;
  background: #fff;
  box-shadow: 0 18px 40px rgba(15, 23, 42, 0.16);
  padding: 6px;
  scrollbar-width: none;
}

.platform-feedback-employee-options::-webkit-scrollbar { display: none; }

.platform-feedback-employee-option {
  box-sizing: border-box;
  display: grid;
  width: 100%;
  height: 44px;
  min-width: 0;
  grid-template-columns: minmax(0, 1fr) minmax(76px, 0.9fr);
  align-items: center;
  gap: 12px;
  border: 0;
  border-radius: 6px;
  background: transparent;
  color: #334155;
  cursor: pointer;
  font: inherit;
  padding: 0 12px;
  text-align: left;
  transition: background-color 140ms ease, color 140ms ease, box-shadow 140ms ease;
}

.platform-feedback-employee-option:hover,
.platform-feedback-employee-option.is-active { background: #eff6ff; color: #1d4ed8; box-shadow: inset 0 0 0 1px #bfdbfe; }
.platform-feedback-employee-option.is-selected:not(.is-active) { background: #f8fafc; color: #1d4ed8; }
.platform-feedback-employee-option:disabled { cursor: not-allowed; opacity: 0.55; }

.platform-feedback-employee-option-name,
.platform-feedback-employee-option-department { min-width: 0; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.platform-feedback-employee-option-name { color: #0f172a; font-size: 14px; font-weight: 650; }
.platform-feedback-employee-option-department { color: #64748b; font-size: 12px; text-align: right; }

.platform-feedback-employee-empty,
.platform-feedback-employee-loading { padding: 32px 12px; color: #94a3b8; font-size: 14px; text-align: center; }
.platform-feedback-employee-loading { display: flex; align-items: center; justify-content: center; gap: 8px; }
.platform-feedback-employee-loading .platform-feedback-employee-spin { margin-right: 0; }

@keyframes platform-feedback-employee-spin { to { transform: rotate(360deg); } }
</style>
