<script setup>
import { Check, ChevronDown, Search, X } from "@lucide/vue";
import { computed, nextTick, onBeforeUnmount, onMounted, ref, useId, watch } from "vue";

import { productionOrderApi } from "@/api/productionOrderApi";

const props = defineProps({
  modelValue: { type: Object, default: null },
  disabled: { type: Boolean, default: false },
  required: { type: Boolean, default: false },
  label: { type: String, default: "客户名称" },
  placeholder: { type: String, default: "搜索 CRM 客户名称、简称或编号" },
});

const optionsId = `crm-customer-options-${useId()}`;

const emit = defineEmits(["update:modelValue", "select", "error"]);

const root = ref(null);
const input = ref(null);
const options = ref(null);
const query = ref("");
const rows = ref([]);
const open = ref(false);
const loading = ref(false);
const error = ref("");
const highlightedIndex = ref(0);
const optionsStyle = ref({});
const requestSequence = ref(0);
let searchTimer = 0;

const selectedId = computed(() => String(props.modelValue?.id || props.modelValue?.customerId || "").trim());
const selectedName = computed(() => String(
  props.modelValue?.name || props.modelValue?.fullName || props.modelValue?.shortName || "",
).trim());

function customerId(row) {
  return String(row?.id || row?.customerId || "").trim();
}

function customerName(row) {
  return String(row?.name || row?.fullName || row?.shortName || customerId(row) || "未命名客户").trim();
}

function customerMeta(row) {
  return [
    row?.shortName && row.shortName !== row.name ? row.shortName : "",
    row?.province || row?.city ? [row.province, row.city].filter(Boolean).join(" ") : "",
    row?.owner ? `负责人：${row.owner}` : "",
  ].filter(Boolean);
}

function syncQueryFromModel() {
  if (selectedId.value) query.value = selectedName.value;
  else if (!open.value) query.value = "";
}

watch(() => props.modelValue, syncQueryFromModel, { immediate: true, deep: true });

function positionOptions() {
  if (!open.value || !root.value?.getBoundingClientRect) return;
  const rect = root.value.getBoundingClientRect();
  const viewportWidth = Math.max(320, window.innerWidth || 320);
  const width = Math.min(Math.max(280, rect.width), viewportWidth - 16);
  const left = Math.min(Math.max(8, rect.left), viewportWidth - width - 8);
  const measuredHeight = options.value?.getBoundingClientRect?.().height || 280;
  const below = rect.bottom + 5;
  const above = rect.top - Math.min(360, measuredHeight) - 5;
  const top = below + Math.min(360, measuredHeight) > window.innerHeight - 8 && above >= 8 ? above : below;
  optionsStyle.value = {
    top: `${Math.round(Math.max(8, top))}px`,
    left: `${Math.round(left)}px`,
    width: `${Math.round(width)}px`,
  };
}

function openPicker() {
  if (props.disabled) return;
  open.value = true;
  error.value = "";
  if (!rows.value.length && !loading.value) loadCustomers();
  nextTick(positionOptions);
}

async function closePicker({ restoreFocus = false } = {}) {
  open.value = false;
  optionsStyle.value = {};
  highlightedIndex.value = 0;
  if (restoreFocus && !props.disabled) {
    await nextTick();
    input.value?.focus?.({ preventScroll: true });
  }
}

function clearSelection() {
  query.value = "";
  rows.value = [];
  emit("update:modelValue", null);
  emit("select", null);
  openPicker();
  nextTick(() => input.value?.focus?.({ preventScroll: true }));
}

function handleInput(event) {
  const value = String(event.target.value || "");
  query.value = value;
  if (selectedId.value) {
    emit("update:modelValue", null);
    emit("select", null);
  }
  open.value = true;
  highlightedIndex.value = 0;
  window.clearTimeout(searchTimer);
  searchTimer = window.setTimeout(loadCustomers, 220);
  nextTick(positionOptions);
}

async function loadCustomers() {
  const sequence = ++requestSequence.value;
  const search = query.value.trim();
  loading.value = true;
  error.value = "";
  try {
    const response = await productionOrderApi.crmCustomers({
      q: search,
      page: 1,
      pageSize: 30,
      includeMeta: 0,
    });
    if (sequence !== requestSequence.value || query.value.trim() !== search) return;
    rows.value = Array.isArray(response?.items) ? response.items : [];
    highlightedIndex.value = Math.min(highlightedIndex.value, Math.max(0, rows.value.length - 1));
    nextTick(positionOptions);
  } catch (reason) {
    if (sequence !== requestSequence.value) return;
    error.value = reason instanceof Error ? reason.message : "CRM客户读取失败";
    rows.value = [];
    emit("error", error.value);
  } finally {
    if (sequence === requestSequence.value) loading.value = false;
  }
}

function choose(row) {
  const id = customerId(row);
  if (!id) return;
  query.value = customerName(row);
  emit("update:modelValue", row);
  emit("select", row);
  closePicker();
}

function handleKeydown(event) {
  if (event.key === "Escape" && open.value) {
    event.preventDefault();
    event.stopPropagation();
    closePicker({ restoreFocus: true });
    return;
  }
  if (!open.value) {
    if (event.key === "ArrowDown" || event.key === "Enter") {
      event.preventDefault();
      openPicker();
    }
    return;
  }
  if (event.key === "ArrowDown" && rows.value.length) {
    event.preventDefault();
    highlightedIndex.value = (highlightedIndex.value + 1) % rows.value.length;
  } else if (event.key === "ArrowUp" && rows.value.length) {
    event.preventDefault();
    highlightedIndex.value = (highlightedIndex.value - 1 + rows.value.length) % rows.value.length;
  } else if (event.key === "Enter" && rows.value.length) {
    event.preventDefault();
    choose(rows.value[highlightedIndex.value]);
  }
}

function handlePickerKeydown(event) {
  if (event.key !== "Escape" || !open.value) return;
  event.preventDefault();
  event.stopPropagation();
  closePicker({ restoreFocus: true });
}

function handleOptionsScroll(event) {
  // The CRM reference endpoint is intentionally bounded to 30 rows.  Keep the
  // scroll handler as a stable extension point for server pagination without
  // pretending the current picker has an unbounded client-side list.
  if (event.currentTarget.scrollTop < 0) event.currentTarget.scrollTop = 0;
}

function handlePointerDown(event) {
  if (!open.value) return;
  if (root.value?.contains(event.target) || options.value?.contains(event.target)) return;
  closePicker();
}

onMounted(() => {
  document.addEventListener("pointerdown", handlePointerDown, true);
  window.addEventListener("resize", positionOptions);
  window.addEventListener("scroll", positionOptions, true);
});

onBeforeUnmount(() => {
  window.clearTimeout(searchTimer);
  requestSequence.value += 1;
  document.removeEventListener("pointerdown", handlePointerDown, true);
  window.removeEventListener("resize", positionOptions);
  window.removeEventListener("scroll", positionOptions, true);
});
</script>

<template>
  <div ref="root" class="crm-customer-picker" :class="{ open, selected: selectedId, invalid: props.required && !selectedId }" data-ai-component="crm-customer-picker" @keydown.capture="handlePickerKeydown">
    <span class="crm-customer-label">{{ label }}<b v-if="required" aria-hidden="true"> *</b></span>
    <div class="crm-customer-combobox">
      <Search class="crm-customer-search-icon" aria-hidden="true" />
      <input
        ref="input"
        :value="query"
        type="search"
        role="combobox"
        :aria-label="`${label}（CRM）`"
        :aria-required="required"
        :aria-invalid="required && !selectedId"
        aria-autocomplete="list"
        :aria-controls="optionsId"
        :aria-expanded="open"
        :aria-activedescendant="open && rows.length ? `${optionsId}-option-${highlightedIndex}` : undefined"
        :placeholder="placeholder"
        autocomplete="off"
        :disabled="disabled"
        data-ai-field="crm-customer-search"
        @focus="openPicker"
        @click="openPicker"
        @input="handleInput"
        @keydown="handleKeydown"
      />
      <button v-if="selectedId" class="crm-customer-clear" type="button" title="清除客户" aria-label="清除已选CRM客户" :disabled="disabled" @click="clearSelection"><X /></button>
      <button class="crm-customer-toggle" type="button" :title="open ? '收起客户列表' : '展开客户列表'" :aria-label="open ? '收起客户列表' : '展开客户列表'" :disabled="disabled" @click="open ? closePicker() : openPicker()"><ChevronDown /></button>
    </div>
    <div v-if="selectedId" class="crm-customer-bound" data-ai-state="crm-customer-selected">
      <span class="crm-customer-bound-dot" aria-hidden="true" />
      <span>已绑定 CRM 客户</span>
      <code>{{ selectedId }}</code>
    </div>
    <small v-if="error" class="crm-customer-feedback is-error" role="alert">{{ error }}</small>
    <small v-else-if="loading" class="crm-customer-feedback">正在读取 CRM 客户...</small>
    <small v-else-if="!selectedId" class="crm-customer-feedback">{{ required ? "必须选择 CRM 客户，保存时会写入客户编号和快照。" : "可从 CRM 选择客户；选择后会保存客户编号和快照。" }}</small>

    <Teleport to="body">
      <div
        v-if="open && optionsStyle.top"
        ref="options"
        :id="optionsId"
        class="crm-customer-options"
        :style="optionsStyle"
        role="listbox"
        :aria-label="`${label} CRM 客户选项`"
        data-ai-list="crm-customers"
        @scroll.passive="handleOptionsScroll"
        @pointerdown.stop
      >
        <button
          v-for="(row, index) in rows"
          :key="customerId(row) || `crm-customer-${index}`"
          :id="`${optionsId}-option-${index}`"
          type="button"
          role="option"
          :aria-selected="customerId(row) === selectedId"
          :class="{ highlighted: index === highlightedIndex, selected: customerId(row) === selectedId }"
          @mouseenter="highlightedIndex = index"
          @mousedown.prevent
          @click="choose(row)"
        >
          <span class="crm-customer-option-copy">
            <strong>{{ customerName(row) }}</strong>
            <span>{{ customerMeta(row).join(" · ") || "CRM客户" }}</span>
          </span>
          <Check v-if="customerId(row) === selectedId" aria-hidden="true" />
        </button>
        <p v-if="!rows.length" class="crm-customer-empty">{{ loading ? "正在读取 CRM 客户..." : "没有匹配的 CRM 客户" }}</p>
      </div>
    </Teleport>
  </div>
</template>

<style scoped>
.crm-customer-picker { display: grid; min-width: 0; gap: 5px; }
.crm-customer-label { color: #475569; font-size: 12px; font-weight: 700; }
.crm-customer-label b { color: #dc2626; }
.crm-customer-combobox { position: relative; min-width: 0; }
.crm-customer-combobox > input { width: 100%; height: 38px; border: 1px solid #cbd5e1; border-radius: 7px; background: #fff; color: #0f172a; padding: 0 62px 0 34px; outline: 0; }
.crm-customer-combobox > input:focus { border-color: #60a5fa; box-shadow: 0 0 0 2px rgb(59 130 246 / 14%); }
.crm-customer-combobox > input::placeholder { color: #94a3b8; }
.crm-customer-picker.selected .crm-customer-combobox > input { border-color: #93c5fd; background: #f8fbff; color: #1e3a8a; font-weight: 700; }
.crm-customer-picker.invalid:not(.selected) .crm-customer-combobox > input { border-color: #fca5a5; }
.crm-customer-search-icon { position: absolute; top: 11px; left: 10px; z-index: 1; width: 15px; height: 15px; color: #94a3b8; pointer-events: none; }
.crm-customer-clear, .crm-customer-toggle { position: absolute; top: 4px; z-index: 2; display: grid; width: 29px; height: 29px; place-items: center; border: 0; background: transparent; color: #64748b; padding: 0; }
.crm-customer-clear { right: 31px; }
.crm-customer-toggle { right: 2px; }
.crm-customer-clear:hover, .crm-customer-toggle:hover { color: #1d4ed8; }
.crm-customer-clear svg, .crm-customer-toggle svg { width: 14px; height: 14px; }
.crm-customer-picker.open .crm-customer-toggle svg { transform: rotate(180deg); }
.crm-customer-bound { display: flex; min-width: 0; align-items: center; gap: 6px; color: #2563eb; font-size: 10px; line-height: 1.3; }
.crm-customer-bound-dot { width: 6px; height: 6px; flex: 0 0 6px; border-radius: 50%; background: #2563eb; }
.crm-customer-bound code { overflow: hidden; color: #64748b; text-overflow: ellipsis; white-space: nowrap; }
.crm-customer-feedback { color: #64748b; font-size: 10px; line-height: 1.4; }
.crm-customer-feedback.is-error { color: #b91c1c; }
.crm-customer-options { position: fixed; z-index: var(--layer-popover, 1500); max-height: 320px; overflow: auto; border: 1px solid #cbd5e1; border-radius: 8px; background: #fff; box-shadow: 0 12px 32px rgb(15 23 42 / 18%); padding: 4px; }
.crm-customer-options > button { display: flex; width: 100%; min-height: 58px; align-items: center; justify-content: space-between; gap: 12px; border: 0; border-radius: 6px; background: transparent; color: #475569; padding: 8px 10px; text-align: left; }
.crm-customer-options > button:hover, .crm-customer-options > button.highlighted { background: #eff6ff; }
.crm-customer-options > button.selected { color: #1d4ed8; }
.crm-customer-options > button > svg { width: 15px; height: 15px; flex: 0 0 15px; color: #2563eb; }
.crm-customer-option-copy { display: grid; min-width: 0; gap: 3px; }
.crm-customer-option-copy strong, .crm-customer-option-copy span { overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.crm-customer-option-copy strong { color: #0f172a; font-size: 12px; }
.crm-customer-option-copy span { color: #64748b; font-size: 10px; }
.crm-customer-empty { margin: 0; color: #94a3b8; padding: 18px 10px; font-size: 11px; text-align: center; }
</style>
